// SPDX-License-Identifier: EPL-1.0
#include <e32base.h>
#include <e32debug.h>

class RProximity : public RBusLogicalChannel
    {
public:
    TInt Run()
        {
        _LIT(KDriver,"proximity.pdd");
        TInt rc=DoCreate(_L("proximity"),TVersion(1,0,1),KNullUnit,&KDriver,NULL,EOwnerThread);
        if (rc) return rc;
        TRequestStatus s;
        DoRequest(1,s);
        User::WaitForRequest(s);
        if (s.Int()) return s.Int();
        for (TInt i=0; i<3; ++i)
            {
            DoRequest(0,s);
            User::WaitForRequest(s);
            TInt value=-1;
            rc=DoControl(2,&value);
            RDebug::Printf("X6SENSOR: transition %d event %d read %d result %d",i,s.Int(),value,rc);
            if (rc || value!=(i&1) || s.Int()!=value) return KErrCorrupt;
            }
        DoRequest(0,s);
        DoCancel(1);
        User::WaitForRequest(s);
        if (s.Int()!=KErrCancel) return KErrGeneral;
        DoRequest(4,s);
        User::WaitForRequest(s);
        return s.Int();
        }
    };
GLDEF_C TInt E32Main()
    {
    TInt r=User::LoadPhysicalDevice(_L("proximitypdd.pdd"));
    if (r && r!=KErrAlreadyExists) return r;
    r=User::LoadLogicalDevice(_L("proximityldd.ldd"));
    if (r && r!=KErrAlreadyExists) return r;
    RProximity channel;
    r=channel.Run();
    channel.Close();
    RDebug::Printf("X6SENSOR: done %d",r);
    return r;
    }
