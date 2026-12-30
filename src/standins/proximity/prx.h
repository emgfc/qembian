// SPDX-License-Identifier: EPL-1.0
#include <kernel/kern_priv.h>
class DPrxSensor : public DBase
    {
public:
    virtual TInt Near() const = 0;
    };
