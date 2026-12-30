// SPDX-License-Identifier: EPL-1.0
// X6 proximity channel. MMIO is only sampled while a notification is outstanding.
#include "prx.h"

class DPrxChannel : public DLogicalChannel
    {
    DThread* iClient;
    TRequestStatus* iPending;
    NTimer iTimer;
    TDfc iDfc;
    TInt iLast;
    TInt Near() const { return static_cast<DPrxSensor*>(iPdd)->Near(); }
    static void Tick(TAny* p) { static_cast<DPrxChannel*>(p)->iDfc.Add(); }
    static void Changed(TAny* p) { static_cast<DPrxChannel*>(p)->Sample(); }
    void Sample()
        {
        if (!iPending) return;
        TInt value=Near();
        if (value != iLast)
            {
            iLast=value;
            Kern::RequestComplete(iClient,iPending,value);
            }
        else iTimer.OneShot(NKern::TimerTicks(40));
        }
    void Cancel()
        {
        iTimer.Cancel();
        iDfc.Cancel();
        if (iPending) Kern::RequestComplete(iClient,iPending,KErrCancel);
        }
public:
    DPrxChannel() : iClient(&Kern::CurrentThread()), iPending(NULL),
        iTimer(Tick,this), iDfc(Changed,this,1), iLast(-1) { iClient->Open(); }
    virtual ~DPrxChannel()
        {
        Cancel();
        Kern::SafeClose((DObject*&)iClient,NULL);
        }
    virtual TInt DoCreate(TInt, const TDesC8*, const TVersion&)
        {
        if (!iPdd) return KErrNotReady;
        SetDfcQ(Kern::DfcQue0());
        iDfc.SetDfcQ(iDfcQ);
        iMsgQ.Receive();
        return KErrNone;
        }
    virtual void HandleMsg(TMessageBase* msg)
        {
        TThreadMessage& m=*static_cast<TThreadMessage*>(msg);
        const TInt id=m.iValue;
        TInt rc=KErrNone;
        if (id == (TInt)ECloseMsg || id == KMaxTInt || id == 0 || id == 3)
            Cancel();
        else if (id == 2)
            {
            TInt value=Near();
            rc=Kern::ThreadRawWrite(iClient,m.Ptr0(),&value,sizeof(value));
            }
        else if (id < 0)
            {
            TRequestStatus* s=(TRequestStatus*)m.Ptr0();
            switch (~id)
                {
                case 0:
                    if (iPending) rc=KErrInUse;
                    else { iPending=s; s=NULL; Sample(); }
                    break;
                case 1: iLast=-1; break;
                case 4: Cancel(); break;
                default: rc=KErrNotSupported;
                }
            if (s) Kern::RequestComplete(iClient,s,rc);
            rc=KErrNone;
            }
        else rc=KErrNotSupported;
        m.Complete(rc,id != (TInt)ECloseMsg);
        }
    };

class DPrxFactory : public DLogicalDevice
    {
public:
    DPrxFactory()
        {
        iVersion=TVersion(2,9,0xffff);
        iParseMask=KDeviceAllowUnit | KDeviceAllowPhysicalDevice;
        iUnitsMask=1;
        }
    virtual TInt Install() { _LIT(KName,"proximity"); return SetName(&KName); }
    virtual void GetCaps(TDes8& out) const
        { TVersion v=iVersion; Kern::InfoCopy(out,(TUint8*)&v,sizeof(v)); }
    virtual TInt Create(DLogicalChannelBase*& chan)
        { chan=new DPrxChannel; return chan ? KErrNone : KErrNoMemory; }
    };
DECLARE_STANDARD_LDD() { return new DPrxFactory; }
