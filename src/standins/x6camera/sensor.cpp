// SPDX-License-Identifier: EPL-1.0
#include "sensor.h"
#ifdef X6_SECONDARY_SENSOR
const TInt KIndex=1;
_LIT(KName,"camdrv.secondarypdd");
#else
const TInt KIndex=0;
_LIT(KName,"camdrv.pdd");
#endif

class DPattern : public DX6Sensor
    {
public:
    TInt Index() const { return KIndex; }
    void Draw(TUint16* pixels,TUint seq)
        {
        // RGB565 bars and a moving scan line. The front sensor is mirrored.
        const TUint16 bars[]={0xffff,0xffe0,0x07ff,0x07e0,0xf81f,0xf800,0x001f,0};
        for (TInt y=0;y<KTestHeight;++y)
            for (TInt x=0;x<KTestWidth;++x)
                {
                TInt col=KIndex ? KTestWidth-1-x : x;
                TUint16 color=bars[col/(KTestWidth/8)];
                *pixels++=TUint(y)==seq%KTestHeight ? TUint16(~color) : color;
                }
        }
    };
class DCamPhy : public DPhysicalDevice
    {
public:
    DCamPhy() { iVersion=TVersion(1,0,1); }
    TInt Install() { return SetName(&KName); }
    void GetCaps(TDes8& caps) const
        { TVersion v=iVersion; Kern::InfoCopy(caps,(TUint8*)&v,sizeof(v)); }
    TInt Validate(TInt unit,const TDesC8*,const TVersion& version)
        { return unit==KIndex && Kern::QueryVersionSupported(iVersion,version) ? KErrNone : KErrNotSupported; }
    TInt Create(DBase*& port,TInt unit,const TDesC8* info,const TVersion& version)
        {
        TInt r=Validate(unit,info,version);
        if (r) return r;
        port=new DPattern;
        return port ? KErrNone : KErrNoMemory;
        }
    };
DECLARE_STANDARD_PDD() { return new DCamPhy; }
