// SPDX-License-Identifier: EPL-1.0
// BC02 signalling, config and H4 command transport. No RF or vendor firmware.
#include "uart.h"
class DX6Bt : public DLogicalChannel
    {
    DThread* iOwner;
    TBuf8<52> iConfig;
    TBuf8<16> iReply;
    TRequestStatus* iReceive;
    TAny* iDest;
    DX6Uart* Port() const { return static_cast<DX6Uart*>(iPdd); }
    void Complete(TInt rc)
        {
        if (!iReceive) return;
        if (!rc)
            {
            rc=Kern::ThreadDesWrite(iOwner,iDest,iReply,0);
            if (!rc) iReply.Zero();
            }
        iDest=NULL;
        Kern::RequestComplete(iOwner,iReceive,rc);
        }
    TInt Send(TAny* data,TAny* len)
        {
        if (!data || !len) return KErrArgument;
        if (iReply.Length()) return KErrNotReady;
        TInt n;
        TInt rc=Kern::ThreadRawRead(iOwner,len,&n,sizeof(n));
        if (rc) return rc;
        if (n<4 || n>259) return KErrArgument;
        TBuf8<259> packet;
        rc=Kern::ThreadDesRead(iOwner,data,packet,0);
        if (rc) return rc;
        if (n!=packet.Length()) return KErrArgument;
        rc=Port()->Command(packet,iReply);
        if (!rc) Complete(KErrNone);
        return rc;
        }
    TInt Control(TInt id,TAny* a,TAny* b)
        {
        switch (id)
            {
            case 0: return Kern::ThreadDesWrite(iOwner,a,iConfig,0);
            case 1:
                {
                TBuf8<52> c;
                TInt r=Kern::ThreadDesRead(iOwner,a,c,0);
                if (r) return r;
                if (c.Length()!=52) return KErrArgument;
                iConfig.Copy(c);
                return KErrNone;
                }
            case 3: return Port()->Signals(0,0);
            case 4:
                {
                TInt r=Port()->Signals((TUint)a,(TUint)b);
                return r<0 ? r : KErrNone;
                }
            case 9: Complete(KErrCancel); iReply.Zero(); Port()->Reset(); return KErrNone;
            case 11: if (!a) Complete(KErrCancel); return KErrNone;
            default: return KErrNotSupported;
            }
        }
public:
    DX6Bt():iOwner(&Kern::CurrentThread()),iReceive(NULL),iDest(NULL)
        { iOwner->Open(); iConfig.FillZ(52); }
    ~DX6Bt()
        { Complete(KErrCancel); Kern::SafeClose((DObject*&)iOwner,NULL); }
    TInt DoCreate(TInt,const TDesC8*,const TVersion&)
        {
        if (!iPdd) return KErrNotReady;
        SetDfcQ(Kern::DfcQue0());
        iMsgQ.Receive();
        return KErrNone;
        }
    void HandleMsg(TMessageBase* msg)
        {
        TThreadMessage& m=*static_cast<TThreadMessage*>(msg);
        TInt id=m.iValue,rc=KErrNone;
        if (id==(TInt)ECloseMsg) Complete(KErrCancel);
        else if (id<0)
            {
            TRequestStatus* s=(TRequestStatus*)m.Ptr0();
            if (m.Client()!=iOwner) rc=KErrAccessDenied;
            else if (~id==0)
                {
                if (iReceive) rc=KErrInUse;
                else if (!m.Ptr1()) rc=KErrArgument;
                else
                    {
                    iReceive=s; s=NULL; iDest=m.Ptr1();
                    if (iReply.Length()) Complete(KErrNone);
                    }
                }
            else if (~id==1) rc=Send(m.Ptr1(),m.Ptr2());
            else rc=KErrNotSupported;
            if (s) Kern::RequestComplete(m.Client(),s,rc);
            rc=KErrNone;
            }
        else if (m.Client()!=iOwner) rc=KErrAccessDenied;
        else if (id==KMaxTInt) { if (m.Int0()&1) Complete(KErrCancel); }
        else rc=Control(id,m.Ptr0(),m.Ptr1());
        m.Complete(rc,id!=(TInt)ECloseMsg);
        }
    };
class DX6BtFactory : public DLogicalDevice
    {
public:
    DX6BtFactory()
        {
        iVersion=TVersion(1,1,541);
        iParseMask=KDeviceAllowUnit|KDeviceAllowPhysicalDevice;
        iUnitsMask=1u<<4;
        }
    TInt Install() { _LIT(KName,"BC02"); return SetName(&KName); }
    void GetCaps(TDes8& caps) const
        { TVersion v=iVersion; Kern::InfoCopy(caps,(TUint8*)&v,sizeof(v)); }
    TInt Create(DLogicalChannelBase*& c)
        { c=new DX6Bt; return c ? KErrNone : KErrNoMemory; }
    };
DECLARE_STANDARD_LDD() { return new DX6BtFactory; }
