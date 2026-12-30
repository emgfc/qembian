// SPDX-License-Identifier: EPL-1.0
#include <e32base.h>
#include <e32debug.h>
#include <f32file.h>

// Runs only on the private APFS + QEMU snapshots prepared for --restart-test.
// Exclusive creation rejects a stale file. Each drive has its own byte pattern.
static TInt CheckMedia(RFs& fs, TInt drive, TBool verify)
    {
    TDriveInfo info;
    TInt rc=fs.Drive(info,drive);
    if (rc) return rc;
    RDebug::Printf("X6RESET: drive %d attributes %x",drive,info.iDriveAtt);
    if (!(info.iDriveAtt & KDriveAttInternal) || (info.iDriveAtt & KDriveAttRemovable))
        return KErrCorrupt;
    rc=fs.CreatePrivatePath(drive);
    if (rc && rc!=KErrAlreadyExists) return rc;
    rc=fs.SetSessionToPrivate(drive);
    if (rc) return rc;
    _LIT(KFile,"reboot-storage.bin");
    RFile f;
    rc=verify ? f.Open(fs,KFile,EFileRead|EFileShareExclusive)
              : f.Create(fs,KFile,EFileWrite|EFileShareExclusive);
    if (rc) return rc;
    TBuf8<521> block;
    for (TInt i=0; !rc && i<17; ++i)
        {
        if (verify)
            {
            rc=f.Read(block);
            if (!rc && block.Length()!=block.MaxLength()) rc=KErrCorrupt;
            }
        else block.SetLength(block.MaxLength());
        for (TInt j=0; !rc && j<block.Length(); ++j)
            {
            TUint8 ch=TUint8(drive*13+i*19+j*37+(j>>3));
            if (!verify) block[j]=ch;
            else if (block[j]!=ch) rc=KErrCorrupt;
            }
        if (!verify && !rc) rc=f.Write(block);
        }
    if (!rc && !verify) rc=f.Flush();
    if (!rc && verify)
        {
        TInt size=0;
        rc=f.Size(size);
        if (!rc && size!=17*521) rc=KErrCorrupt;
        }
    f.Close();
    if (!rc && verify) rc=fs.Delete(KFile);
    RDebug::Printf("X6RESET: drive %d verify %d rc %d",drive,verify,rc);
    return rc;
    }
static TInt Media(TBool verify)
    {
    RFs fs;
    TInt rc=fs.Connect();
    if (!rc) rc=CheckMedia(fs,EDriveC,verify);
    if (!rc) rc=CheckMedia(fs,EDriveE,verify);
    fs.Close();
    return rc;
    }

class RRestart : public RBusLogicalChannel
    {
public:
    TInt Run()
        {
        TInt r=DoCreate(_L("rebootdriver"),TVersion(1,0,1),KNullUnit,NULL,NULL,EOwnerThread);
        if (r) return r;
        TInt reason=0;
        r=DoControl(2,&reason);
        RDebug::Printf("X6RESET: reason %d rc %d",reason,r);
        if (r) return r;
        TBuf<16> arg;
        User::CommandLine(arg);
        if (arg==_L("verify")) return reason==4 ? Media(ETrue) : KErrCorrupt;
        if (arg==_L("check")) return reason==4 ? KErrNone : KErrCorrupt;
        if (arg!=_L("test") || reason!=2) return KErrArgument;
        reason=0;
        if (DoControl(1,&reason)!=KErrNotSupported) return KErrCorrupt;
        r=Media(EFalse);
        if (r) return r;
        reason=4;
        RDebug::Printf("X6RESET: requesting warm restart");
        return DoControl(1,&reason);
        }
    };
GLDEF_C TInt E32Main()
    {
    TInt r=User::LoadLogicalDevice(_L("rebootdriver.ldd"));
    if (r && r!=KErrAlreadyExists) return r;
    RRestart ch;
    r=ch.Run();
    ch.Close();
    return r;
    }
