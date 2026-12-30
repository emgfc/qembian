// SPDX-License-Identifier: EPL-1.0
// Enumerate factories and exercise the Symbian loader on a disposable guest.
#include <e32base.h>
#include <e32debug.h>
#include <d32usbc.h>

static TInt UsbCheck()
    {
    RDevUsbcClient usb;
    TInt r=usb.Open(0);
    if (r) return r;
    TUsbDeviceCaps caps;
    TUsbcDeviceState state=EUsbcDeviceStateAttached;
    TBuf8<18> descriptor;
    TInt size=0;
    r=usb.DeviceCaps(caps);
    if (!r) r=usb.DeviceStatus(state);
    if (!r) r=usb.GetDeviceDescriptorSize(size);
    if (!r && size!=descriptor.MaxLength()) r=KErrCorrupt;
    if (!r) r=usb.GetDeviceDescriptor(descriptor);
    usb.Close();
    if (r) return r;
    RDebug::Printf("X6AUDIT: USB endpoints %d state %d descriptor %d",
                   caps().iTotalEndpoints,state,descriptor.Length());
    if (state!=EUsbcDeviceStateUndefined || caps().iTotalEndpoints<=0 ||
        descriptor.Length()!=18 || descriptor[0]!=18 || descriptor[1]!=1 ||
        descriptor[7]!=64 || descriptor[17]!=1) return KErrCorrupt;
    return KErrNone;
    }

template<class Finder> static TInt List(TInt kind)
    {
    Finder it(_L("*"));
    TFullName name;
    TInt rc;
    while ((rc=it.Next(name))==KErrNone)
        RDebug::Print(_L("X6AUDIT: factory %d %S"),kind,&name);
    return rc==KErrNotFound ? KErrNone : rc;
    }

class RX6Cam : public RBusLogicalChannel
    {
public:
    TInt Check(TInt unit,TDes8& frame)
        {
        _LIT(KMain,"camdrv.pdd");
        _LIT(KFront,"camdrv.secondarypdd");
        const TDesC* name=unit ? (const TDesC*)&KFront : (const TDesC*)&KMain;
        TInt r=DoCreate(_L("camdrv"),TVersion(1,0,1),unit,name,NULL,EOwnerThread);
        if (r) return r;
        TInt dims[4]={0};
        if (DoControl(0x5600,dims) || dims[0]!=160 || dims[1]!=120 ||
            dims[2]!=16 || dims[3]!=unit) return KErrCorrupt;
        TRequestStatus s;
        for (TInt n=0;n<3;++n)
            {
            if (n==2)
                {
                DoRequest(0x56,s,&frame);
                DoCancel(KMaxTInt);
                User::WaitForRequest(s);
                if (s.Int()!=KErrCancel) return KErrCorrupt;
                TBuf8<8> small;
                DoRequest(0x56,s,&small);
                User::WaitForRequest(s);
                if (s.Int()!=KErrOverflow) return KErrCorrupt;
                }
            frame.Zero();
            DoRequest(0x56,s,&frame);
            User::WaitForRequest(s);
            if (s.Int() || frame.Length()!=38400) return KErrCorrupt;
            const TUint16 bars[]={0xffff,0xffe0,0x07ff,0x07e0,0xf81f,0xf800,0x001f,0};
            for (TInt y=0;y<120;++y)
                for (TInt x=0;x<160;++x)
                    {
                    TInt p=2*(y*160+x);
                    TUint16 expected=bars[unit ? 7-x/20 : x/20];
                    if (y==n) expected=TUint16(~expected);
                    if ((frame[p]|(frame[p+1]<<8))!=expected) return KErrCorrupt;
                    }
            }
        RDebug::Printf("X6AUDIT: synthetic sensor %d frames 3 cancel overflow restart ok",unit);
        return KErrNone;
        }
    };

class RX6Bt : public RBusLogicalChannel
    {
public:
    TInt Check()
        {
        _LIT(KPort,"BC02.Rap");
        TInt rc=DoCreate(_L("BC02"),TVersion(1,0,541),4,&KPort,NULL,EOwnerThread);
        if (rc) return rc;
        TBuf8<52> config;
        if (DoControl(0,&config) || config.Length()!=52) return KErrCorrupt;
        config[4]=7;
        if (DoControl(1,&config) || DoControl(4,(TAny*)16,NULL) ||
            DoControl(3)!=17 || DoControl(4,(TAny*)16,(TAny*)16)!=KErrArgument)
            return KErrCorrupt;
        config.Zero();
        if (DoControl(0,&config) || config.Length()!=52 || config[4]!=7) return KErrCorrupt;
        TRequestStatus rx,tx;
        TBuf8<16> event;
        const TUint8 command[]={1,3,12,0}, expected[]={4,14,4,1,3,12,0};
        TPtrC8 packet(command,sizeof(command)), reply(expected,sizeof(expected));
        TInt n=packet.Length();
        DoRequest(0,rx,&event);
        DoRequest(1,tx,&packet,&n);
        User::WaitForRequest(tx);
        if (tx.Int()) DoCancel(1);
        User::WaitForRequest(rx);
        if (rx.Int() || tx.Int() || event!=reply || DoControl(3)!=1) return KErrCorrupt;
        DoRequest(0,rx,&event);
        DoCancel(1);
        User::WaitForRequest(rx);
        if (rx.Int()!=KErrCancel || DoControl(9)) return KErrCorrupt;
        // A malformed command must neither queue a reply nor poison the next read.
        TBuf8<4> cmd;
        cmd.Copy(packet);
        cmd[3]=1;
        DoRequest(1,tx,&cmd,&n);
        User::WaitForRequest(tx);
        if (tx.Int()!=KErrArgument) return KErrCorrupt;
        cmd[3]=0;
        cmd[2]=0x10;
        DoRequest(1,tx,&cmd,&n);
        User::WaitForRequest(tx);
        if (tx.Int()) return tx.Int();
        event.Zero();
        DoRequest(0,rx,&event);
        User::WaitForRequest(rx);
        if (rx.Int() || event.Length()!=15 || event[0]!=4 || event[1]!=14 ||
            event[2]!=12 || event[3]!=1 || event[4]!=3 || event[5]!=0x10) return KErrCorrupt;
        for (TInt i=6;i<15;++i) if (event[i]) return KErrCorrupt;
        RDebug::Printf("X6AUDIT: BC02 config signals H4 reset cancel malformed features ok");
        return KErrNone;
        }
    };

class RX6Wlan : public RBusLogicalChannel
    {
public:
    TInt Open(TInt unit)
        {
        _LIT(KPhys,"wlan.phys");
        return DoCreate(_L("wlan"),TVersion(1,0,0),unit,&KPhys,NULL,EOwnerThread);
        }
    TInt Check()
        {
        TInt rc=Open(1);
        if (rc) return rc;
        TRequestStatus s,notice;
        DoRequest(4,s);
        User::WaitForRequest(s);
        if (s.Int()) return s.Int();
        TUint32 indication=0;
        TUint32 scan[41]={0x0c000002};
        DoRequest(0,notice,&indication);
        DoRequest(3,s,scan,NULL);
        User::WaitForRequest(s);
        if (s.Int()) DoCancel(1);
        User::WaitForRequest(notice);
        if (s.Int() || notice.Int() || indication!=11) return KErrCorrupt;
        DoRequest(5,s);
        User::WaitForRequest(s);
        if (s.Int()) return s.Int();
        RDebug::Printf("X6AUDIT: WLAN management scan completed");
        return KErrNone;
        }
    };

class RX6Sound : public RBusLogicalChannel
    {
public:
    TInt Check()
        {
        TInt rc=DoCreate(_L("Sound"),TVersion(1,0,1),0,NULL,NULL,EOwnerThread);
        if (rc) return rc;
        if (DoControl(4,(TAny*)256) || DoControl(3)!=256) return KErrCorrupt;
        TBuf8<3200> data;
        const TInt16 wave[]={0,1531,2828,3696,4000,3696,2828,1531,
                             0,-1531,-2828,-3696,-4000,-3696,-2828,-1531};
        for (TInt i=0;i<100;++i) data.Append((const TUint8*)wave,sizeof(wave));
        TRequestStatus status;
        DoRequest(0,status,&data);
        User::WaitForRequest(status);
        if (status.Int()) return status.Int();
        if (DoControl(12)!=3200 || DoControl(13) || DoControl(12)) return KErrCorrupt;
        data.SetLength(3);
        DoRequest(0,status,&data);
        User::WaitForRequest(status);
        if (status.Int()!=KErrArgument) return KErrCorrupt;
        if (DoControl(0x5837,&data)!=KErrNotReady ||
            DoControl(0x5836,(TAny*)44100)!=KErrArgument) return KErrCorrupt;
        for (TInt rate=8000;rate<=16000;rate*=2)
            {
            if (DoControl(0x5836,(TAny*)rate) ||
                DoControl(0x5836,(TAny*)rate)!=KErrInUse ||
                DoControl(0x5837,&data)!=KErrArgument) return KErrCorrupt;
            data.FillZ(rate/25);
            if (DoControl(0x5837,&data)) return KErrGeneral;
            // A lone short burst must play even without a full startup queue.
            for (TInt i=0;i<80 && DoControl(12)<data.Length();++i) User::After(10000);
            if (DoControl(12)!=data.Length() || DoControl(10) || DoControl(13) ||
                DoControl(12)) return KErrCorrupt;
            data.SetLength(3);
            }
        RDebug::Printf("X6AUDIT: Sound 3200 bytes drained and odd length rejected, 8/16 kHz stream ok");
        return KErrNone;
        }
    };

class RX6Ost : public RBusLogicalChannel
    {
public:
    TInt Check()
        {
        TInt r=DoCreate(_L("TraceCoreOstLdd"),TVersion(1,0,1),KNullUnit,NULL,NULL,EOwnerThread);
        if (r) return r;
        TInt size=1024, handle=0, used=-1, wrap=1;
        if (DoControl(5,&size) || DoControl(1,&handle) || handle<=0) return KErrGeneral;
        RChunk chunk;
        chunk.SetHandle(handle);
        TBuf8<256> packet;
        packet.Fill(0x51,256);
        for (TInt i=0; !r && i<4; ++i) r=DoControl(0,&packet);
        if (!r && (DoControl(2,&used) || used!=size || chunk.Base()[1023]!=0x51 ||
                   DoControl(0,&packet)!=KErrOverflow)) r=KErrCorrupt;
        packet.Fill(0x62,32);
        if (!r && (DoControl(4,&wrap) || DoControl(0,&packet) || DoControl(2,&used) ||
                   used!=32 || chunk.Base()[31]!=0x62 || DoControl(8) ||
                   DoControl(2,&used) || used!=0 || chunk.Base()[31])) r=KErrCorrupt;
        chunk.Close();
        if (!r) RDebug::Printf("X6AUDIT: OST chunk copy overflow wrap clear ok");
        return r;
        }
    };

class RX6Trace : public RBusLogicalChannel
    {
public:
    TInt Check()
        {
        TInt r=DoCreate(_L("TcLdd"),TVersion(1,0,1),KNullUnit,NULL,NULL,EOwnerThread);
        if (r) return r;
        TUint32 key[]={0xe0001df1,17,0}, event[3]={0};
        TRequestStatus s;
        if (DoControl(0,key)) return KErrGeneral;
        for (TInt id=2; id<=3; ++id)
            {
            DoRequest(0,s,event);
            if (DoControl(id,key)) { DoCancel(1); User::WaitForRequest(s); return KErrGeneral; }
            User::WaitForRequest(s);
            if (s.Int() || event[0]!=key[0] || event[1]!=key[1] ||
                event[2]!=TUint32(id==2)) return KErrCorrupt;
            }
        if (DoControl(1,key)) return KErrGeneral;
        DoRequest(0,s,event);
        DoCancel(1);
        User::WaitForRequest(s);
        if (s.Int()!=KErrCancel) return KErrCorrupt;
        RDebug::Printf("X6AUDIT: trace activation deactivation cancel ok");
        return KErrNone;
        }
    };

class RX6Crash : public RBusLogicalChannel
    {
public:
    TInt Check()
        {
        TInt rc=DoCreate(_L("MINKDA"),TVersion(1,0,1),KNullUnit,NULL,NULL,EOwnerThread);
        if (rc) return rc;
        TRequestStatus status=KRequestPending;
        if (DoControl(0,NULL)!=KErrArgument || DoControl(0,&status)!=KErrNone ||
            DoControl(0,&status)!=KErrInUse || status.Int()!=KRequestPending ||
            DoControl(1)!=KErrNone) return KErrCorrupt;
        User::WaitForRequest(status);
        if (status.Int()!=KErrCancel || DoControl(1)!=KErrNone ||
            DoControl(2)!=KErrNotReady || DoControl(3)!=KErrNotFound)
            return KErrCorrupt;
        RDebug::Printf("X6AUDIT: MINKDA subscribe duplicate cancel empty ok");
        return KErrNone;
        }
    };

GLDEF_C TInt E32Main()
    {
    TBuf<240> args;
    if (User::CommandLineLength()>args.MaxLength()) return KErrTooBig;
    User::CommandLine(args);
    if (args==_L("usbcheck")) return UsbCheck();
    if (args==_L("list"))
        {
        TInt r=List<TFindLogicalDevice>(0);
        return r ? r : List<TFindPhysicalDevice>(1);
        }
    if (args==_L("camcheck"))
        {
        HBufC8* buf=HBufC8::New(38400);
        if (!buf) return KErrNoMemory;
        TPtr8 frame(buf->Des());
        TInt r=KErrNone;
        for (TInt unit=0; !r && unit<2; ++unit)
            {
            RX6Cam c;
            r=c.Check(unit,frame);
            c.Close();
            }
        delete buf;
        return r;
        }
    if (args==_L("btcheck"))
        {
        RX6Bt c;
        TInt r=c.Check();
        c.Close();
        return r;
        }
    if (args==_L("wlancheck"))
        {
        RX6Wlan c,d;
        TInt r=d.Open(0);
        if (!r) r=c.Check();
        c.Close();
        d.Close();
        return r;
        }
    if (args==_L("soundcheck"))
        {
        RX6Sound c;
        TInt r=c.Check();
        c.Close();
        return r;
        }
    if (args==_L("ostcheck"))
        {
        RX6Ost c;
        TInt r=c.Check();
        c.Close();
        return r;
        }
    if (args==_L("tccheck"))
        {
        RX6Trace c;
        TInt r=c.Check();
        c.Close();
        return r;
        }
    if (args==_L("crashcheck"))
        {
        RX6Crash c;
        TInt r=c.Check();
        c.Close();
        return r;
        }
    TLex tokens(args);
    while (!tokens.Eos())
        {
        TPtrC file=tokens.NextToken();
        if (file.Length()<5 || file.Length()>64 || file.Locate('\x5c')>=0 ||
            file.Locate('/')>=0 || file.Locate(':')>=0) return KErrArgument;
        TFileName path(_L("Z:\\sys\\bin\\"));
        path.Append(file);
        TInt rc;
        if (file.Right(4)==_L(".ldd")) rc=User::LoadLogicalDevice(path);
        else if (file.Right(4)==_L(".pdd")) rc=User::LoadPhysicalDevice(path);
        else return KErrArgument;
        RDebug::Print(_L("X6AUDIT: load %S %d"),&file,rc);
        tokens.SkipSpace();
        }
    return KErrNone;
    }
