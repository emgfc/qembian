// SPDX-License-Identifier: EPL-1.0
// RM-559 trace activation events. Scope the registry to a single channel
// so one user process cannot subscribe to another process's diagnostics.
#include <kernel/kern_priv.h>

struct TTraceKey { TUint32 component, group, active; };

class DTcChannel : public DLogicalChannel
    {
    DThread* iOwner;
    TRequestStatus* iPending;
    TAny* iOut;
    struct TFilter { TTraceKey key; TBool notify; };
    TFilter iFilters[16];
    void Finish(TInt code)
        {
        iOut=NULL;
        if (iPending) Kern::RequestComplete(iOwner,iPending,code);
        }
    TInt Change(TInt fn,TAny* arg)
        {
        if (fn>3) return KErrNotSupported;
        if (!arg) return KErrArgument;
        TTraceKey key;
        TInt rc=Kern::ThreadRawRead(iOwner,arg,&key,sizeof(key));
        if (rc) return rc;
        TFilter* slot=NULL;
        for (TUint n=0; n<sizeof(iFilters)/sizeof(iFilters[0]); ++n)
            {
            TFilter& f=iFilters[n];
            if (!f.notify && !f.key.active) { slot=&f; continue; }
            if (f.key.component==key.component && f.key.group==key.group)
                { slot=&f; break; }
            }
        if (!slot) return KErrOverflow;
        if (!slot->notify && !slot->key.active)
            {
            if (fn & 1) return KErrNotFound;
            slot->key=key;
            slot->key.active=0;
            }
        if (fn<2) { slot->notify=(fn==0); return KErrNone; }
        TUint32 active=(fn==2);
        if (active==slot->key.active) return KErrNone;
        slot->key.active=active;
        if (slot->notify && iPending)
            Finish(Kern::ThreadRawWrite(iOwner,iOut,&slot->key,sizeof(TTraceKey)));
        return KErrNone;
        }
public:
    DTcChannel() : iOwner(&Kern::CurrentThread()),iPending(NULL),iOut(NULL)
        { iOwner->Open(); memclr(iFilters,sizeof(iFilters)); }
    ~DTcChannel()
        {
        Finish(KErrCancel);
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
        if (id==(TInt)ECloseMsg) Finish(KErrCancel);
        else if (id<0)
            {
            TRequestStatus* status=(TRequestStatus*)m.Ptr0();
            if (m.Client()!=iOwner) rc=KErrAccessDenied;
            else if (~id!=0) rc=KErrNotSupported;
            else if (iPending) rc=KErrInUse;
            else if (!m.Ptr1() || !status) rc=KErrArgument;
            else { iPending=status; iOut=m.Ptr1(); }
            if (rc && status) Kern::RequestComplete(m.Client(),status,rc);
            rc=KErrNone;
            }
        else if (m.Client()!=iOwner) rc=KErrAccessDenied;
        else if (id==KMaxTInt) Finish(KErrCancel);
        else rc=Change(id,m.Ptr0());
        m.Complete(rc,id!=(TInt)ECloseMsg);
        }
    };
class DTcFactory : public DLogicalDevice
    {
public:
    DTcFactory() { iVersion=TVersion(1,0,1); }
    TInt Install() { _LIT(KName,"TcLdd"); return SetName(&KName); }
    void GetCaps(TDes8& caps) const
        { TVersion v=iVersion; Kern::InfoCopy(caps,(TUint8*)&v,sizeof(v)); }
    TInt Create(DLogicalChannelBase*& c)
        { c=new DTcChannel; return c ? KErrNone : KErrNoMemory; }
    };
DECLARE_STANDARD_LDD() { return new DTcFactory; }
