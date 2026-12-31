// SPDX-License-Identifier: EPL-1.0
#include <e32base.h>
#include <e32debug.h>
class RX6TestChannel : public RBusLogicalChannel {
public:
    TInt Open() { return DoCreate(_L("Sound"),TVersion(1,0,1),KNullUnit,NULL,NULL,EOwnerThread); }
};
GLDEF_C TInt E32Main() {
    TBuf<48> args;
    User::CommandLine(args);
    if (args==_L("legacy")) {
        RX6TestChannel ch;
        TInt rc=ch.Open();
        RDebug::Printf("OEM: legacy open %d",rc);
        if (!rc) ch.Close();
        return rc;
    }
    TFileName path(_L("Z:\\sys\\bin\\"));
    path.Append(args);
    TInt rc=User::LoadLogicalDevice(path);
    RDebug::Print(_L("OEM: %S load %d"),&args,rc);
    if (rc && rc!=KErrAlreadyExists) return rc;
    TBuf<24> name;
    if (args==_L("esound.ldd")) name=_L("Sound");
    else if (args==_L("bc02.ldd")) name=_L("BC02");
    else if (args==_L("camldd.ldd")) name=_L("camdrv");
    else if (args==_L("aamdaifdriver.ldd")) name=_L("MdaifDriver");
    else return KErrArgument;
    RDevice d;
    rc=d.Open(name);
    RDebug::Print(_L("OEM: %S handle %d"),&name,rc);
    if (rc) return rc;
    TBuf8<256> caps;
    d.GetCaps(caps);
    TBool version=d.QueryVersionSupported(TVersion(1,0,1));
    RDebug::Print(_L("OEM: %S caps %d version1 %d"),&name,caps.Length(),version);
    d.Close();
    return 0;
}
