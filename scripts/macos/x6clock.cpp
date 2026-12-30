// Disposable offline guest only. Report both the display and validation clocks.
#include <e32base.h>
#include <e32debug.h>
GLDEF_C TInt E32Main()
    {
    TTime utc;
    utc.UniversalTime();
    TDateTime d = utc.DateTime();
    RDebug::Print(_L("X6CLOCK: %d-%02d-%02d %02d:%02d UTC"),
        d.Year(),d.Month()+1,d.Day()+1,d.Hour(),d.Minute());
    TInt secure = utc.UniversalTimeSecure();
    d = utc.DateTime();
    RDebug::Print(_L("X6CLOCK: secure %d-%02d-%02d status %d"),
        d.Year(),d.Month()+1,d.Day()+1,secure);
    return KErrNone;
    }
