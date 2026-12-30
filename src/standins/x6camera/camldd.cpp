// SPDX-License-Identifier: EPL-1.0
#include "sensor.h"
class DCamChannel : public DLogicalChannel
    {
    DThread* iOwner;
    TRequestStatus* iPending;
    TAny* iDest;
    TUint16* iPixels;
    NTimer iTimer;
    TDfc iDfc;
    TUint iSeq;
    DX6Sensor* Sensor() const { return static_cast<DX6Sensor*>(iPdd); }
    static void Tick(TAny* ctx) { static_cast<DCamChannel*>(ctx)->iDfc.Add(); }
    static void Frame(TAny* ctx) { static_cast<DCamChannel*>(ctx)->Capture(); }
    void Capture()
        {
        if (!iPending) return;
        Sensor()->Draw(iPixels,iSeq);
        TPtrC8 data((TUint8*)iPixels,KTestBytes);
        TInt r=Kern::ThreadDesWrite(iOwner,iDest,data,0);
        if (!r) ++iSeq;
        iDest=NULL;
        Kern::RequestComplete(iOwner,iPending,r);
        }
    void Cancel()
        {
        iTimer.Cancel();
        iDfc.Cancel();
        iDest=NULL;
        if (iPending) Kern::RequestComplete(iOwner,iPending,KErrCancel);
        }
public:
    DCamChannel(): iOwner(&Kern::CurrentThread()),iPending(NULL),iDest(NULL),
        iPixels(NULL),iTimer(Tick,this),iDfc(Frame,this,1),iSeq(0) { iOwner->Open(); }
    ~DCamChannel()
        {
        Cancel();
        if (iPixels) Kern::Free(iPixels);
        Kern::SafeClose((DObject*&)iOwner,NULL);
        }
    TInt DoCreate(TInt unit,const TDesC8*,const TVersion&)
        {
        if (!iPdd || Sensor()->Index()!=unit) return KErrNotReady;
        iPixels=(TUint16*)Kern::Alloc(KTestBytes);
        if (!iPixels) return KErrNoMemory;
        SetDfcQ(Kern::DfcQue0());
        iDfc.SetDfcQ(iDfcQ);
        iMsgQ.Receive();
        return KErrNone;
        }
    void HandleMsg(TMessageBase* msg)
        {
        TThreadMessage& m=*static_cast<TThreadMessage*>(msg);
        TInt id=m.iValue,rc=KErrNone;
        if (id==(TInt)ECloseMsg) Cancel();
        else if (id<0)
            {
            TRequestStatus* s=(TRequestStatus*)m.Ptr0();
            if (m.Client()!=iOwner) rc=KErrAccessDenied;
            else if (~id!=KTestFrame) rc=KErrNotSupported;
            else if (iPending) rc=KErrInUse;
            else if (!s || !m.Ptr1()) rc=KErrArgument;
            else
                {
                iPending=s; iDest=m.Ptr1(); s=NULL;
                iTimer.OneShot(NKern::TimerTicks(65));
                }
            if (s) Kern::RequestComplete(m.Client(),s,rc);
            rc=KErrNone;
            }
        else if (m.Client()!=iOwner) rc=KErrAccessDenied;
        else if (id==KMaxTInt) Cancel();
        else if (id==KTestGeometry)
            {
            const TInt dims[]={KTestWidth,KTestHeight,16,Sensor()->Index()};
            rc=Kern::ThreadRawWrite(iOwner,m.Ptr0(),dims,sizeof(dims));
            }
        else rc=KErrNotSupported;
        m.Complete(rc,id!=(TInt)ECloseMsg);
        }
    };
class DCamFactory : public DLogicalDevice
    {
public:
    DCamFactory()
        {
        iVersion=TVersion(1,0,1);
        iParseMask=KDeviceAllowUnit|KDeviceAllowPhysicalDevice;
        iUnitsMask=3;
        }
    TInt Install() { _LIT(KName,"camdrv"); return SetName(&KName); }
    void GetCaps(TDes8& caps) const
        { TVersion v=iVersion; Kern::InfoCopy(caps,(TUint8*)&v,sizeof(v)); }
    TInt Create(DLogicalChannelBase*& c)
        { c=new DCamChannel; return c ? KErrNone : KErrNoMemory; }
    };
DECLARE_STANDARD_LDD() { return new DCamFactory; }
