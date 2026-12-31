#!/usr/bin/env python3
"""Native Darwin X6 board runner. A probe is separate from booting Symbian."""

from pathlib import Path
import argparse, os, sys, subprocess as sp, struct

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "tools"))
import device as dev
import instance
from arm_link import link
from romcompose import rofs_partitions


def prepare():
    problems = dev.identity_problems(profile, dev.firmware_facts(ps["dir"]))
    if problems:
        sys.exit(str(problems))
    ram = profile["board"]["ram_mb"]
    if ram != 128 or profile["board"]["ram_mb_real"] != 128:
        sys.exit("Incorrect X6 RAM")
    dtb = root / "build/epocroot/sf/adapt/qemu/baseport/syborg/syborg.dtb"
    display = profile["board"]["display"]
    sp.run(
        [
            sys.executable,
            "tools/dtb_set.py",
            dtb,
            ps["dtb"],
            "framebuffer:width=%d" % display["width"],
            "framebuffer:height=%d" % display["height"],
        ],
        check=True,
    )
    if mode == "prepare":
        drives = Path(inst["_dir"]) / "drives"
        drives.mkdir(parents=True, exist_ok=True)
        for drive in profile["board"]["drives"]:
            if drive["kind"] in ("nvmem", "nvmem2"):
                path = drives / drive["image"]
                if not path.exists():
                    print(dev.drive_image(profile, drive["kind"], str(path)))
        return
    parts = rofs_partitions([(str(p), Path(p).read_bytes()) for p in ps["rofs"]])
    if len(parts) != 3:
        sys.exit("Expected 3 ROFS partitions")
    hdr = bytearray(4096)
    data = bytearray()
    for i, part in enumerate(parts):
        struct.pack_into("<III", hdr, 20 + 12 * i, 9 + i, len(data), len(part))
        data.extend(part)
        data.extend(b"\xff" * (-len(data) % 4096))
    if len(data) + 4096 > profile["board"]["flash"]["size_mb"] << 20:
        sys.exit("Flash overflow")
    struct.pack_into("<8sIII", hdr, 0, b"SYBROFS\0", len(data), 2, 3)
    with (out / "probe.elf.rofs").open("wb") as f:
        f.write(hdr)
        f.write(data)


def compile_probe():
    sp.run(
        [
            "clang",
            "--target=arm-none-eabi",
            "-mcpu=arm1136jf-s",
            "-c",
            "scripts/macos/probe.S",
            "-o",
            out / "probe.o",
        ],
        check=True,
    )
    link(["-Ttext=0x20000", "--entry=_start", out / "probe.o", "-o", out / "probe.elf"])


def main():
    if profile["_id"] != "nokia-x6-rm559":
        sys.exit("Use an X6 instance")
    if mode != "prepare" and inst.get("primary"):
        sys.exit("Use a separate test instance for probes or boots")
    if mode == "boot":
        rom = out.parent / "rom" / profile["_id"] / "boot.elf"
        if not rom.exists():
            sys.exit("Run scripts/macos/boot.py first")
        if args.metal:
            os.environ["SYBORG_METAL"] = "1"
        os.execv(
            sys.executable,
            [
                sys.executable,
                "tools/sydb/sydb.py",
                "--instance",
                inst["name"],
                "start",
                "--rom",
                str(rom),
                "--gui",
                "--audio",
                "host",
                "--gl",
                "soft",
            ],
        )
    prepare()
    if mode == "prepare":
        return
    compile_probe()
    # The test ROM is a trusted local assembly probe. Never enable semihosting on firmware.
    cmd = [
        "scripts/run-modern.sh",
        "--device",
        profile["_id"],
        "--dtb",
        ps["dtb"],
        "--nvmem",
        str(out / "scratch-c.img"),
        "--nvmem2",
        str(out / "scratch-e.img"),
        out / "probe.elf",
        "-nic",
        "none",
        "-snapshot",
        "-audiodev",
        "none,id=snd0",
        "-machine",
        "audiodev=snd0",
        "-semihosting-config",
        "enable=on,target=native",
    ]
    res = sp.run(cmd, timeout=10, stdout=sp.PIPE, check=True)
    print(res.stdout.decode(errors="replace").strip())
    if b"PASS Syborg ARM guest" not in res.stdout:
        sys.exit("No hardware probe success marker")


if __name__ == "__main__":
    os.chdir(root)
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=["prepare", "probe", "boot"])
    ap.add_argument("--instance", required=True)
    ap.add_argument("--metal", action="store_true", help="request Cocoa Metal presentation for boot")
    args = ap.parse_args()
    if args.metal and args.mode != "boot":
        ap.error("--metal is only valid for boot")
    mode = args.mode
    instance.valid_name(args.instance)
    inst = instance.read(args.instance)
    os.environ["SYBORG_INSTANCE"] = inst["_dir"]
    profile = instance.profile(inst)
    ps = dev.paths(profile)
    out = root / "build/mac" / inst["name"]
    out.mkdir(parents=True, exist_ok=True)
    main()
