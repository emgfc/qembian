#!/usr/bin/env python3
"""Darwin implementation of run-modern.sh with the same sydb arguments."""

import argparse
from contextlib import nullcontext
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import device


def display_option(model, gui, display):
    if not gui:
        return "none"
    # X6 touch input is absolute. The guest draws no mouse pointer.
    if model == "nokia-x6-rm559" and display.split(",")[0] == "cocoa":
        if not any(opt.split("=")[0] == "show-cursor" for opt in display.split(",")[1:]):
            display += ",show-cursor=on"
    return display


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("device", "dtb", "serial-log", "qmp", "name", "fb", "nvmem", "nvmem2"):
        p.add_argument("--" + key)
    p.add_argument("--timeout", type=float)
    for key in ("gui", "gdb", "gdb-wait", "packet-data"):
        p.add_argument("--" + key, action="store_true")
    p.add_argument("rom", type=Path)
    p.add_argument("extra", nargs=argparse.REMAINDER)
    a = p.parse_args()
    if not a.rom.is_file():
        p.error(f"ROM missing: {a.rom}")
    qemu = Path(os.environ.get("SYBORG_QEMU", ROOT / "build/qemu-modern/install/bin/qemu-system-arm"))
    if not qemu.is_file():
        p.error("Build native QEMU with scripts/macos/bootstrap.sh")
    profile = device.load(a.device)
    if a.packet_data:
        if profile["_id"] != "nokia-x6-rm559":
            p.error("Expected an X6 profile")
        profile["sim"].update(present=True, data="user,ipv6=off")
    if device.get(profile, "gl.impl", "none") != "none":
        p.error("This Darwin target currently supports framebuffer profiles only")
    args = [
        qemu,
        *device.qemu_args(profile, str(a.rom)),
        "-kernel",
        a.rom,
        "-display",
        display_option(profile["_id"], a.gui, os.environ.get("QEMU_DISPLAY", "cocoa")),
        "-serial",
        "file:" + a.serial_log if a.serial_log else "stdio",
        "-monitor",
        "none",
    ]
    if profile["_id"] == "nokia-x6-rm559":
        args.extend(["-global", "syborg-timer.catch-up-ticks=on", "-global", "syborg-audio.x6-audio=on"])
    if a.dtb:
        args.extend(["-dtb", a.dtb])
    if a.qmp:
        args.extend(["-qmp", f"unix:{a.qmp},server=on,wait=off"])
    if a.name:
        args.extend(["-name", a.name])
    if a.gdb or a.gdb_wait:
        args.extend(["-gdb", "tcp:127.0.0.1:1234"])
    if a.gdb_wait:
        args.append("-S")
    if a.fb:
        w, h = map(int, a.fb.split("x"))
        args.extend(["-global", f"syborg-fb.width={w}", "-global", f"syborg-fb.height={h}"])
    # The framebuffer target omits the optional GL device. Skip only its properties.
    extra = iter(a.extra)
    for arg in extra:
        if arg == "-global":
            value = next(extra, None)
            if not value:
                p.error("missing -global value")
            if not value.startswith("syborg-gl."):
                args.extend([arg, value])
        else:
            args.append(arg)
    persistent = a.nvmem and a.nvmem2
    with nullcontext() if persistent else tempfile.TemporaryDirectory() as tmp:
        for i, name in enumerate((a.nvmem, a.nvmem2)):
            kind = "nvmem2" if i else "nvmem"
            path = Path(name or Path(tmp) / (kind + ".img"))
            if not path.exists():
                size = os.environ.get(kind.upper() + "_SIZE")
                if size:
                    with path.open("xb") as f:
                        f.truncate(device.size_bytes(size))
                else:
                    device.drive_image(profile, kind, str(path))
            # QEMU obtains the exclusive writer lock at open time.
            args.extend(["-drive", f"if=mtd,index={i},format=raw,file={str(path).replace(',', ',,')}"])
        if persistent and not a.timeout:
            os.execv(qemu, args)
        try:
            return sp.run(args, timeout=a.timeout).returncode
        except sp.TimeoutExpired:
            return 124


if __name__ == "__main__":
    sys.exit(main())
