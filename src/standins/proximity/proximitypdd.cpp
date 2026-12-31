// SPDX-License-Identifier: EPL-1.0
#include "prx.h"
#include "syborg.h"

// Bit 0 is the flip switch. Bit 1 is the virtual RM-559 IR sensor.
class DSybPrxSensor : public DPrxSensor
    {
public:
    virtual TInt Near() const { return (ReadReg(KHwBaseSensor, 6) >> 1) & 1; }
    };

class DPrxPdd : public DPhysicalDevice
    {
public:
    DPrxPdd() { iVersion=TVersion(2,9,0xffff); }
    virtual TInt Install() { _LIT(KName,"proximity.pdd"); return SetName(&KName); }
    virtual void GetCaps(TDes8&) const {}
    virtual TInt Validate(TInt unit, const TDesC8*, const TVersion&)
        { return unit == KNullUnit || unit == 0 ? KErrNone : KErrNotSupported; }
    virtual TInt Create(DBase*& obj, TInt, const TDesC8*, const TVersion&)
        {
        if (ReadReg(KHwBaseSensor,0) != 0xc51d0030) return KErrNotReady;
        obj = new DSybPrxSensor;
        return obj ? KErrNone : KErrNoMemory;
        }
    };
DECLARE_STANDARD_PDD() { return new DPrxPdd; }
