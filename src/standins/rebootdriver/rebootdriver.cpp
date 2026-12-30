// SPDX-License-Identifier: EPL-1.0
// RM-559 rebootdriver uses a 32-bit reason with controls 1 (restart)
// and 2 (query). Only the virtual board may be reset through this channel.
#include <kernel/kern_priv.h>
#include "syborg.h"

class DRestartChannel : public DLogicalChannelBase
    {
public:
    TInt DoCreate(TInt, const TDesC8*, const TVersion&) { return KErrNone; }
    TInt Request(TInt fn,TAny* arg,TAny*)
        {
        if (fn!=1 && fn!=2) return KErrNotSupported;
        if (!arg) return KErrArgument;
        DThread* client=&Kern::CurrentThread();
        if (fn==2)
            {
            TUint32 reason=ReadReg(KHwSVPPlatformDevice,4);
            return Kern::ThreadRawWrite(client,arg,&reason,sizeof(reason));
            }
        if (!Kern::CurrentThreadHasCapability(ECapabilityPowerMgmt,
              __PLATSEC_DIAGNOSTIC_STRING("rebootdriver"))) return KErrPermissionDenied;
        TUint32 reason=0;
        TInt r=Kern::ThreadRawRead(client,arg,&reason,sizeof(reason));
        if (r!=KErrNone) return r;
        if (reason<1 || reason>5) return KErrNotSupported;
        WriteReg(KHwSVPPlatformDevice,4,reason);
        WriteReg(KHwSVPPlatformDevice,2,2);
        return KErrNone;
        }
    };
class DRestartFactory : public DLogicalDevice
    {
public:
    DRestartFactory()
        {
        iVersion=TVersion(1,0,1);
        iParseMask=KDeviceAllowUnit;
        iUnitsMask=1;
        }
    TInt Install() { _LIT(KName,"rebootdriver"); return SetName(&KName); }
    void GetCaps(TDes8& caps) const
        { TVersion v=iVersion; Kern::InfoCopy(caps,(TUint8*)&v,sizeof(v)); }
    TInt Create(DLogicalChannelBase*& ch)
        { ch=new DRestartChannel; return ch ? KErrNone : KErrNoMemory; }
    };
DECLARE_STANDARD_LDD() { return new DRestartFactory; }
