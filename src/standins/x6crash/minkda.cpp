// SPDX-License-Identifier: EPL-1.0
// RM-559 has two LDD entry points for the same logical device. Both
// register MINKDA. The second load must report KErrAlreadyExists.
// No crash RAM is exported by Syborg. Implement the no-record lifecycle
// without reading another thread's memory or returning bogus crash data.
#include <kernel/kern_priv.h>

class DX6CrashChannel : public DLogicalChannel
    {
    DThread* iOwner;
    TRequestStatus* iSubscription;
    void Cancel()
        {
        if (iSubscription) Kern::RequestComplete(iOwner,iSubscription,KErrCancel);
        }
public:
    DX6CrashChannel() : iOwner(&Kern::CurrentThread()), iSubscription(NULL)
        { iOwner->Open(); }
    ~DX6CrashChannel()
        {
        Cancel();
        Kern::SafeClose((DObject*&)iOwner,NULL);
        }
    TInt DoCreate(TInt, const TDesC8*, const TVersion&)
        {
        SetDfcQ(Kern::DfcQue0());
        iMsgQ.Receive();
        return KErrNone;
        }
    void HandleMsg(TMessageBase* message)
        {
        TThreadMessage& m=*static_cast<TThreadMessage*>(message);
        const TInt id=m.iValue;
        TInt rc=KErrNone;
        if (id==(TInt)ECloseMsg) Cancel();
        else if (id<0)
            {
            TRequestStatus* status=(TRequestStatus*)m.Ptr0();
            if (status) Kern::RequestComplete(m.Client(),status,KErrNotSupported);
            }
        else if (m.Client()!=iOwner) rc=KErrAccessDenied;
        else if (id==1 || id==KMaxTInt) Cancel();
        else if (!id)
            {
            // The ROM uses control 0 with a TRequestStatus*, not DoRequest.
            if (!m.Ptr0()) rc=KErrArgument;
            else if (iSubscription) rc=KErrInUse;
            else iSubscription=(TRequestStatus*)m.Ptr0();
            }
        else if (id==2) rc=KErrNotReady; // nothing to acknowledge
        else if (id>=3 && id<=6) rc=KErrNotFound;
        else rc=KErrNotSupported;
        m.Complete(rc,id!=(TInt)ECloseMsg);
        }
    };
class DX6CrashFactory : public DLogicalDevice
    {
public:
    DX6CrashFactory() { iVersion=TVersion(1,0,1); }
    TInt Install() { _LIT(KName,"MINKDA"); return SetName(&KName); }
    void GetCaps(TDes8& caps) const
        { TVersion v=iVersion; Kern::InfoCopy(caps,(TUint8*)&v,sizeof(v)); }
    TInt Create(DLogicalChannelBase*& c)
        { c=new DX6CrashChannel; return c ? KErrNone : KErrNoMemory; }
    };
DECLARE_STANDARD_LDD() { return new DX6CrashFactory; }
