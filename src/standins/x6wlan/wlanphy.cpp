// SPDX-License-Identifier: EPL-1.0
// RM-559 WLAN and production-test PDDs both register wlan.phys. Route
// the two valid units to the virtual WLAN service, never to physical RF.
#include <kernel/kernel.h>
#include "hostbridge_kern.h"

class DX6WlanPort : public DBase
    {
public:
    TInt iUnit;
    explicit DX6WlanPort(TInt unit) : iUnit(unit) {}
    };

class DX6WlanPhy : public DPhysicalDevice
    {
public:
    DX6WlanPhy() { iVersion=TVersion(1,0,0); }
    TInt Install() { _LIT(KName,"wlan.phys"); return SetName(&KName); }
    void GetCaps(TDes8& caps) const
        { TVersion v=iVersion; Kern::InfoCopy(caps,(TUint8*)&v,sizeof(v)); }
    TInt Validate(TInt unit,const TDesC8*,const TVersion& version)
        {
        if (unit!=0 && unit!=1) return KErrNotSupported;
        return Kern::QueryVersionSupported(iVersion,version) ? KErrNone : KErrNotSupported;
        }
    TInt Create(DBase*& port,TInt unit,const TDesC8* info,const TVersion& version)
        {
        TInt rc=Validate(unit,info,version);
        if (rc) return rc;
        port=new DX6WlanPort(unit);
        if (!port) return KErrNoMemory;
        Kern::Printf("X6WLAN: physical unit %d connected %d",unit,HbKern::State());
        return KErrNone;
        }
    };
DECLARE_STANDARD_PDD() { return new DX6WlanPhy; }
