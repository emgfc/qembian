// SPDX-License-Identifier: EPL-1.0
#include <kernel/kern_priv.h>
// X6 virtual H4 UART. No physical radio, peer identifiers or host adapter.
class DX6Uart : public DBase
    {
public:
    virtual TInt Command(const TDesC8& cmd,TDes8& event)=0;
    virtual TInt Signals(TUint set,TUint clear)=0;
    virtual void Reset()=0;
    };
