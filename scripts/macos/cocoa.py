"""Apply the native display hooks to the verified QEMU tree, idempotently."""

import shutil
from pathlib import Path
import sys

src = Path(sys.argv[1])


def change(path, pairs):
    original = path.read_text()
    text = original
    for old, new in pairs:
        if new in text:
            continue
        if text.count(old) != 1:
            raise ValueError(f"Unexpected source layout in {path} for {old}")
        text = text.replace(old, new)
    if text != original:
        path.write_text(text)


change(
    src / "meson.build",
    [("['Cocoa', 'CoreVideo', 'QuartzCore']", "['Cocoa', 'CoreVideo', 'QuartzCore', 'Metal']")],
)
header = src / "ui/sg_metal.h"
local = Path(__file__).with_name("metal.h")
if not header.exists() or local.read_bytes() != header.read_bytes():
    shutil.copyfile(local, header)
change(
    src / "ui/cocoa.m",
    [
        ("@interface QemuCocoaView : NSView", '#include "sg_metal.h"\n@interface QemuCocoaView : NSView'),
        ("    CALayer *cursorLayer;", "    CALayer *cursorLayer;\n    SGMetalDisplay *sgDisplay;"),
        (
            "        [self setWantsLayer:YES];",
            """        [self setWantsLayer:YES];
        if (g_strcmp0(getenv("SYBORG_METAL"),"1") == 0) {
            sgDisplay = [[SGMetalDisplay alloc] initWithParent:self.layer];
            if (!sgDisplay) {
                fprintf(stderr,"Metal unavailable, using CoreGraphics\\n");
            }
        }""",
        ),
        ("    [cursorLayer release];", "    [sgDisplay release];\n    [cursorLayer release];"),
        (
            "    // get CoreGraphic context",
            "    if ([sgDisplay show:pixman_image]) { return; }\n    // get CoreGraphic context",
        ),
    ],
)

# A monitor screenshot reads guest memory even when the view never draws.
# Report real CoreGraphics submissions separately, once per resolution.
change(
    src / "ui/cocoa.m",
    [
        (
            "            CGImageRelease (clipImageRef);",
            """            static int sgLastWidth, sgLastHeight;
            if (viewContextRef && clipImageRef && (w != sgLastWidth || h != sgLastHeight)) {
                fprintf(stderr, "Syborg CoreGraphics draw %d x %d, %d bpp\\n", w, h, bitsPerPixel);
                sgLastWidth = w;
                sgLastHeight = h;
            }
            CGImageRelease (clipImageRef);""",
        )
    ],
)
