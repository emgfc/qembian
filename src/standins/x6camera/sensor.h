// SPDX-License-Identifier: EPL-1.0
#include <kernel/kern_priv.h>
// Synthetic board diagnostic ABI, isolated from the proprietary RCam
// operations. No physical camera access or user imagery.
enum { KTestWidth=160, KTestHeight=120, KTestBytes=KTestWidth*KTestHeight*2,
       KTestGeometry=0x5600, KTestFrame=0x56 };
class DX6Sensor : public DBase
    {
public:
    virtual TInt Index() const=0;
    virtual void Draw(TUint16* pixels,TUint seq)=0;
    };
