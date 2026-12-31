// SPDX-License-Identifier: EPL-1.0
// Legacy Sound output on a dedicated Syborg mixer slot. Guest MMF uses
// RAPIDO independently. Only expose PCM16 mono, without a capture path.
#include <kernel/kern_priv.h>
#include <platform.h>
#include <memmodel/epoc/platform.h>
#include "sybsnd.h"
using namespace SybSnd;

class DX6SoundChannel : public DLogicalChannel
    {
    enum { Slot=15, Size=16384 };
    DThread* iOwner;
    DChunk* iChunk;
    TLinAddr iBuffer;
    TUint32 iPhys, iTotal, iLength;
    // Private X6 streaming mode is exclusive with the legacy one-shot API.
    // iLength is a wrapping producer position, in bytes, like SReadPos.
    TBool iStream, iPriming;
    TUint32 iFirstTick, iLeadMs, iStarved;
    TUint8 iFrame[640];
    TRequestStatus* iPlay;
    NTimer iTimer;
    TDfc iDfc;
    TInt iRate, iVolume;
    static void Tick(TAny* ctx) { static_cast<DX6SoundChannel*>(ctx)->iDfc.Add(); }
    static void Poll(TAny* ctx)
        {
        DX6SoundChannel* c=static_cast<DX6SoundChannel*>(ctx);
        if (c->iStream)
            {
            if (c->iPriming) c->ResumeStream();
            return;
            }
        if (!c->iPlay) return;
        if (S(Slot,SReadPos)>=c->iLength && !(S(Slot,SStatus)&StRun)) c->Stop(KErrNone);
        else c->iTimer.OneShot(NKern::TimerTicks(10));
        }
    void Stop(TInt result)
        {
        iTimer.Cancel();
        iDfc.Cancel();
        if (iStream)
            {
            const TUint32 played=S(Slot,SReadPos);
            Kern::Printf("X6PCM: rate %d sent %u read %u startup_ms %u underruns %u",
                         iRate,iLength,played,iLeadMs,iStarved);
            iTotal+=played;
            S(Slot,SCtrl)=CStop;
            iStream=iPriming=EFalse;
            iRate=16000;
            return;
            }
        if (!iPlay) return;
        iTotal+=S(Slot,SReadPos);
        S(Slot,SCtrl)=CStop;
        Kern::RequestComplete(iOwner,iPlay,result);
        }
    TInt Play(TAny* src,TRequestStatus* status)
        {
        if (iPlay || iStream) return KErrInUse;
        if (!src || !status) return KErrArgument;
        TInt n=Kern::ThreadGetDesLength(iOwner,src);
        if (n<0) return n;
        if (n>Size) return KErrOverflow;
        if (!n || n%2) return KErrArgument;
        TPtr8 pcm((TUint8*)iBuffer,0,Size);
        TInt rc=Kern::ThreadDesRead(iOwner,src,pcm,0);
        if (rc) return rc;
        if (pcm.Length()!=n) return KErrArgument;
        rc=StartSlot();
        if (rc) return rc;
        iPlay=status;
        iLength=n;
        S(Slot,SWritePos)=n;
        S(Slot,SCtrl)=CEos;
        iTimer.OneShot(NKern::TimerTicks(10));
        return KErrNone;
        }
    TInt StartSlot()
        {
        S(Slot,SCtrl)=CStop;
        S(Slot,SFormat)=FS16;
        S(Slot,SRate)=iRate;
        S(Slot,SChannels)=1;
        S(Slot,SRingAddr)=iPhys;
        S(Slot,SRingSize)=Size;
        S(Slot,SPlanar)=0;
        S(Slot,SWatermark)=0;
        S(Slot,SGain)=iVolume;
        S(Slot,SCtrl)=CStart;
        if (!(S(Slot,SStatus)&StRun)) return KErrNotReady;
        return KErrNone;
        }
    void ResumeStream()
        {
        iLeadMs=(NKern::TickCount()-iFirstTick)*NKern::TickPeriod()/1000;
        iPriming=EFalse;
        S(Slot,SCtrl)=CResume;
        }
    TInt StreamFrame(TAny* src)
        {
        if (!iStream) return KErrNotReady;
        const TInt n=iRate/25; // 20 ms, mono S16
        if (!src || Kern::ThreadGetDesLength(iOwner,src)!=n) return KErrArgument;
        const TUint32 queued=iLength-S(Slot,SReadPos);
        if (queued>Size-(TUint)n || queued+n>12u*n) return KErrOverflow;
        TPtr8 frame(iFrame,0,n);
        TInt rc=Kern::ThreadDesRead(iOwner,src,frame,0);
        if (rc || frame.Length()!=n) return rc ? rc : KErrArgument;
        const TInt off=iLength%Size;
        const TInt first=Min(n,Size-off);
        memcpy((TUint8*)iBuffer+off,iFrame,first);
        if (first<n) memcpy((TUint8*)iBuffer,iFrame+first,n-first);
        // Publish only complete frames. Never reset the resampler between writes.
        // Inspect underruns only before a subsequent frame. Normal final
        // drain is not a gap. Reading the status clears the sticky bit.
        if (!iPriming && (S(Slot,SStatus)&StUnder) && iStarved<KMaxTInt) ++iStarved;
        iLength+=n;
        S(Slot,SWritePos)=iLength;
        if (iPriming)
            {
            if (iLength==(TUint)n)
                {
                iFirstTick=NKern::TickCount();
                iTimer.OneShot(NKern::TimerTicks(120));
                }
            if (iLength>=6u*n)
                {
                iTimer.Cancel();
                iDfc.Cancel();
                ResumeStream();
                }
            }
        return KErrNone;
        }
    TInt Control(TInt id,TAny* arg)
        {
        switch (id)
            {
            case 0x5836: // Qembian X6 streaming PCM v1
                if (iPlay || iStream) return KErrInUse;
                if ((TInt)arg!=8000 && (TInt)arg!=16000) return KErrArgument;
                iRate=(TInt)arg;
                if (StartSlot()) { iRate=16000; return KErrNotReady; }
                S(Slot,SCtrl)=CPause;
                iLength=iLeadMs=iStarved=0;
                iStream=iPriming=ETrue;
                return KErrNone;
            case 0x5837: return StreamFrame(arg);
            case 3: return iVolume;
            case 4:
                if ((TUint)arg>256) return KErrArgument;
                iVolume=(TInt)arg;
                if (iPlay || iStream) S(Slot,SGain)=iVolume;
                return KErrNone;
            case 10: Stop(KErrCancel); return KErrNone;
            case 12: return (iTotal+((iPlay || iStream) ? S(Slot,SReadPos) : 0))&KMaxTInt;
            case 13: iTotal=(iPlay || iStream) ? 0u-S(Slot,SReadPos) : 0; return KErrNone;
            case 14: case 15:
                if (!iPlay) return KErrNotReady;
                S(Slot,SCtrl)=id==14 ? CPause : CResume;
                return KErrNone;
            default: return KErrNotSupported;
            }
        }
public:
    DX6SoundChannel(): iOwner(&Kern::CurrentThread()), iChunk(NULL), iBuffer(0),
        iPhys(0),iTotal(0),iLength(0),iStream(EFalse),iPriming(EFalse),iPlay(NULL),iTimer(Tick,this),iDfc(Poll,this,1),
        iRate(16000),iVolume(128) { iOwner->Open(); }
    ~DX6SoundChannel()
        {
        Stop(KErrCancel);
        if (iChunk) Kern::ChunkClose(iChunk);
        Kern::SafeClose((DObject*&)iOwner,NULL);
        }
    TInt DoCreate(TInt,const TDesC8*,const TVersion&)
        {
        if (!Present()) return KErrNotSupported;
        TChunkCreateInfo info;
        info.iType=TChunkCreateInfo::ESharedKernelMultiple;
        info.iMapAttr=EMapAttrCachedMax;
        info.iOwnsMemory=ETrue;
        info.iMaxSize=Size;
        info.iDestroyedDfc=NULL;
        TUint32 attr;
        NKern::ThreadEnterCS();
        TInt rc=Kern::ChunkCreate(info,iChunk,iBuffer,attr);
        if (!rc) rc=Kern::ChunkCommitContiguous(iChunk,0,Size,iPhys);
        NKern::ThreadLeaveCS();
        if (rc) return rc;
        SetDfcQ(Kern::DfcQue0());
        iDfc.SetDfcQ(iDfcQ);
        iMsgQ.Receive();
        return KErrNone;
        }
    void HandleMsg(TMessageBase* msg)
        {
        TThreadMessage& m=*static_cast<TThreadMessage*>(msg);
        TInt id=m.iValue,rc=KErrNone;
        if (id==(TInt)ECloseMsg) Stop(KErrCancel);
        else if (id<0)
            {
            TRequestStatus* status=(TRequestStatus*)m.Ptr0();
            if (m.Client()!=iOwner) rc=KErrAccessDenied;
            else if (~id==0) rc=Play(m.Ptr1(),status);
            else rc=KErrNotSupported;
            if (rc && status) Kern::RequestComplete(m.Client(),status,rc);
            rc=KErrNone;
            }
        else if (m.Client()!=iOwner) rc=KErrAccessDenied;
        else if (id==KMaxTInt) Stop(KErrCancel);
        else rc=Control(id,m.Ptr0());
        m.Complete(rc,id!=(TInt)ECloseMsg);
        }
    };
class DX6SoundFactory : public DLogicalDevice
    {
public:
    DX6SoundFactory()
        { iVersion=TVersion(1,0,1); iParseMask=KDeviceAllowUnit; iUnitsMask=1; }
    TInt Install() { _LIT(KName,"Sound"); return SetName(&KName); }
    void GetCaps(TDes8& caps) const
        { TVersion v=iVersion; Kern::InfoCopy(caps,(TUint8*)&v,sizeof(v)); }
    TInt Create(DLogicalChannelBase*& c)
        {
        if (iOpenChannels) return KErrInUse;
        c=new DX6SoundChannel;
        return c ? KErrNone : KErrNoMemory;
        }
    };
DECLARE_STANDARD_LDD() { return new DX6SoundFactory; }
