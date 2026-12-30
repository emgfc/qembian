// SPDX-License-Identifier: EPL-1.0
// Local RM-559 OST transport. Only the opener can use its own bounded
// chunk. Neither other processes' traces nor the host console are tapped.
#include <kernel/kern_priv.h>
#include <platform.h>
#include <memmodel/epoc/platform.h>
class DOstChannel : public DLogicalChannel
    {
    DThread* iOwner;
    DChunk* iChunk;
    TUint8* iBytes;
    TInt iSize, iUsed, iWrap;
    TInt Allocate(TAny* out)
        {
        if (iChunk) return KErrInUse;
        TChunkCreateInfo info;
        info.iType=TChunkCreateInfo::ESharedKernelMultiple;
        info.iMaxSize=Kern::RoundToPageSize(iSize);
        info.iMapAttr=EMapAttrCachedMax;
        info.iOwnsMemory=ETrue;
        info.iDestroyedDfc=NULL;
        TLinAddr addr=0;
        TUint32 attr;
        NKern::ThreadEnterCS();
        TInt r=Kern::ChunkCreate(info,iChunk,addr,attr);
        if (!r) r=Kern::ChunkCommit(iChunk,0,info.iMaxSize);
        if (!r)
            {
            iBytes=(TUint8*)addr;
            memclr(iBytes,info.iMaxSize);
            TInt handle=Kern::MakeHandleAndOpen(iOwner,(DObject*)iChunk);
            if (handle<0) r=handle;
            else
                {
                r=Kern::ThreadRawWrite(iOwner,out,&handle,sizeof(handle));
                if (r) Kern::CloseHandle(iOwner,handle);
                }
            }
        if (r && iChunk)
            { Kern::ChunkClose(iChunk); iChunk=NULL; iBytes=NULL; }
        NKern::ThreadLeaveCS();
        return r;
        }
    TInt Control(TInt id,TAny* arg)
        {
        if (id==8)
            {
            if (iBytes) memclr(iBytes,iSize);
            iUsed=0;
            return KErrNone;
            }
        if (!arg) return KErrArgument;
        if (id==1) return Allocate(arg);
        if (id==2) return Kern::ThreadRawWrite(iOwner,arg,&iUsed,sizeof(iUsed));
        if (id==0)
            {
            if (!iChunk) return KErrNotReady;
            TBuf8<256> data;
            TInt rc=Kern::ThreadDesRead(iOwner,arg,data,0);
            if (rc) return rc;
            if (!data.Length()) return KErrArgument;
            if (data.Length()>iSize-iUsed)
                {
                if (!iWrap) return KErrOverflow;
                iUsed=0;
                }
            memcpy(iBytes+iUsed,data.Ptr(),data.Length());
            iUsed+=data.Length();
            return KErrNone;
            }
        if (id!=4 && id!=5) return KErrNotSupported;
        TInt v;
        TInt rc=Kern::ThreadRawRead(iOwner,arg,&v,sizeof(v));
        if (rc) return rc;
        if (id==4)
            {
            if (v!=0 && v!=1) return KErrArgument;
            iWrap=v;
            return KErrNone;
            }
        if (iChunk) return KErrInUse;
        if (v<1024 || v>256*1024) return KErrArgument;
        iSize=v;
        return KErrNone;
        }
public:
    DOstChannel() : iOwner(&Kern::CurrentThread()),iChunk(NULL),iBytes(NULL),
        iSize(4096),iUsed(0),iWrap(0) { iOwner->Open(); }
    ~DOstChannel()
        {
        if (iChunk) Kern::ChunkClose(iChunk);
        Kern::SafeClose((DObject*&)iOwner,NULL);
        }
    TInt DoCreate(TInt,const TDesC8*,const TVersion&)
        {
        SetDfcQ(Kern::DfcQue0());
        iMsgQ.Receive();
        return KErrNone;
        }
    void HandleMsg(TMessageBase* msg)
        {
        TThreadMessage& m=*static_cast<TThreadMessage*>(msg);
        TInt id=m.iValue,rc=KErrNone;
        if (id!=(TInt)ECloseMsg && id!=KMaxTInt)
            {
            if (id<0)
                {
                TRequestStatus* status=(TRequestStatus*)m.Ptr0();
                if (status) Kern::RequestComplete(m.Client(),status,KErrNotSupported);
                }
            else if (m.Client()!=iOwner) rc=KErrAccessDenied;
            else rc=Control(id,m.Ptr0());
            }
        m.Complete(rc,id!=(TInt)ECloseMsg);
        }
    };
class DOstFactory : public DLogicalDevice
    {
public:
    DOstFactory() { iVersion=TVersion(1,0,1); }
    TInt Install() { _LIT(KName,"TraceCoreOstLdd"); return SetName(&KName); }
    void GetCaps(TDes8& caps) const
        { TVersion v=iVersion; Kern::InfoCopy(caps,(TUint8*)&v,sizeof(v)); }
    TInt Create(DLogicalChannelBase*& c)
        { c=new DOstChannel; return c ? KErrNone : KErrNoMemory; }
    };
DECLARE_STANDARD_LDD() { return new DOstFactory; }
