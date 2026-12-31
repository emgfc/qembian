// SPDX-License-Identifier: EPL-1.0
#include "uart.h"
class DVirtualH4 : public DX6Uart
    {
    TUint iSignals;
public:
    DVirtualH4() : iSignals(1) {}
    void Reset() { iSignals=1; }
    TInt Signals(TUint set,TUint clear)
        {
        if ((set&clear) || ((set|clear)&~0x30u)) return KErrArgument;
        iSignals=(iSignals|set)&~clear;
        return iSignals;
        }
    TInt Command(const TDesC8& cmd,TDes8& event)
        {
        // H4 command, little endian opcode and bounded parameter count.
        if (cmd.Length()<4 || cmd[0]!=1 || cmd[3]!=cmd.Length()-4) return KErrArgument;
        TUint op=cmd[1]+(cmd[2]<<8);
        TUint8 reply[]={4,0x0e,4,1,cmd[1],cmd[2],0};
        event.Copy(reply,sizeof(reply));
        if (op==0x0c03 && !cmd[3]) Reset();
        else if (op==0x1003 && !cmd[3])
            {
            // Read Local Supported Features. The isolated controller has no radio features.
            event[2]+=8;
            for (TInt i=0;i<8;++i) event.Append(TUint8(0));
            }
        else event[6]=(op==0x0c03 || op==0x1003) ? 0x12 : 0x01;
        return KErrNone;
        }
    };
class DBtPhy : public DPhysicalDevice
    {
public:
    DBtPhy() { iVersion=TVersion(1,1,541); }
    TInt Install() { _LIT(KName,"BC02.Rap"); return SetName(&KName); }
    void GetCaps(TDes8& caps) const
        { TVersion v=iVersion; Kern::InfoCopy(caps,(TUint8*)&v,sizeof(v)); }
    TInt Validate(TInt unit,const TDesC8*,const TVersion& ver)
        { return unit==4 && Kern::QueryVersionSupported(iVersion,ver) ? KErrNone : KErrNotSupported; }
    TInt Create(DBase*& port,TInt unit,const TDesC8* info,const TVersion& ver)
        {
        TInt rc=Validate(unit,info,ver);
        if (rc) return rc;
        port=new DVirtualH4;
        return port ? KErrNone : KErrNoMemory;
        }
    };
DECLARE_STANDARD_PDD() { return new DBtPhy; }
