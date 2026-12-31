#!/usr/bin/env python3
"""Build ARM kernel extensions selected by the profile and the Syborg baseport."""

import concurrent.futures as futures
import json
import re
import subprocess as sp
import sys
import os
from pathlib import Path
from ekern import ROOT, SDK, EKA, INC, PORT, OUT, compiler
from arm_link import link

sys.path.insert(0, str(ROOT / "tools"))
import device


def projects(prof):
    for name, path in [
        ("kasyborg", "kasyborg"),
        ("ekeyb", "keyboard/keyboard"),
        ("euart1", "serial/serial"),
        ("mednvmemory", "mednvmemory/mednvmemory"),
    ]:
        if name == "mednvmemory" and any(s["name"] == "mednand" for s in device.standins_of(prof)):
            continue
        yield name, PORT / (path + ".mmp")
    for name in [
        "kernel/exstart",
        "drivers/locmedia/elocd",
        "drivers/medint/medint",
        "drivers/ecomm/ecomm",
        "kernel/exmoncommon",
        "kernel/exmondebug",
        "kernel/kdebug",
        "drivers/trace/btracex",
    ]:
        yield Path(name).name, EKA / (name + ".mmp")
    for path in device.standins_bldinf(prof):
        if path.endswith(".mmp"):
            yield Path(path).stem, ROOT / "src/standins" / path


def parse(path):
    text = re.sub(r"(?m)^\s*#\s*include[^\n]*", "", path.read_text())
    lines = sp.check_output(
        [
            "clang",
            "-E",
            "-P",
            "-x",
            "c",
            "-DMARM",
            "-DGCCE",
            "-DEABI",
            "-DSYBORG",
            "-DEPOC32",
            "-DMM_MULTIPLE",
            "-",
        ],
        input=text,
        text=True,
    )
    files, opts, uid, kind = [], [], [0, 0], None
    folder = path.parent
    for row in lines.splitlines():
        words = row.split()
        if not words:
            continue
        op = words.pop(0).lower()
        if op == "targettype":
            kind = words[0].lower()
        elif op == "uid":
            uid = [int(n, 0) for n in words]
        elif op == "macro":
            opts.extend("-D" + n for n in words)
        elif op == "sourcepath":
            rel = words[0].replace("\\", "/")
            if "/kernel/eka/" in rel:
                folder = EKA / rel.split("/kernel/eka/")[1]
            elif rel.startswith("../../fb"):
                folder = PORT / "fb"
            else:
                folder = (path.parent / rel).resolve()
        elif op == "source":
            files.extend(folder / n for n in words)
        elif op in ("userinclude", "systeminclude"):
            for w in words:
                f = (path.parent / w).resolve()
                if f.is_dir():
                    opts.append("-I" + str(f))
    if not files or kind not in ("var", "kext", "pdd", "ldd"):
        raise ValueError((path, files, kind))
    entry = {"var": "v", "kext": "x", "ldd": "d", "pdd": "d"}[kind]
    files.extend(EKA / f"kernel/arm/{entry}_entry.{suffix}" for suffix in ["cia", "cpp"])
    return files, opts, kind, uid


def main():
    _, flags = compiler()
    prof = device.load(sys.argv[1])
    dest = OUT.parent / "drivers" / prof["_id"]
    dest.mkdir(parents=True, exist_ok=True)
    (INC / "syborg_keyboard_map.h").write_text("\n".join(device.keymap_header(prof)) + "\n")
    flags = [f for f in flags if f not in ["-D__IN_KERNEL__", "-D__EXPORT_MEMCPY__"]]
    flags[1:1] = [
        "-D__WEAK__=__attribute__((weak))",
        "-I" + str(EKA.parents[1] / "halservices/hal/inc"),
        "-I" + str(EKA / "kernel"),
        "-I" + str(EKA / "kernel/zlib"),
        "-I" + str(PORT / "mednvmemory"),
    ]
    flags += [
        "-I" + str(p)
        for p in [
            EKA / "include/drivers",
            EKA / "include/kernel",
            PORT,
            ROOT / "src/standins/_shared",
            PORT / "fb",
            PORT / "serial",
            EKA / "drivers/xyin",
        ]
    ]

    def compile_project(project):
        name, path = project
        files, opts, kind, uid = parse(path)
        if name in ("usbcc", "eusbc"):
            # Keep the USB controller and client within the 46 MiB ROM budget.
            opts.append("-Oz")
        if name == "wlanldd" and prof["_id"] == "nokia-x6-rm559":
            opts.append("-DX6_WLAN_PHY")
        if name == "exmondebug":
            files.append(PORT / "monitor/monitor.cpp")
        objects = []
        mod = dest / name
        mod.mkdir(exist_ok=True)
        (mod / "module.o").unlink(missing_ok=True)
        errors = 0
        for i, src in enumerate(files):
            obj = mod / (src.name + ".o")
            if (
                src.name == "syborg_keyboard.cpp"
                and prof["_id"] == "nokia-x6-rm559"
                and os.environ.get("X6_KEY_PROBE") == "1"
            ):
                # Diagnostic images only. Report a single fixed test sequence
                # after delivery, without capturing or printing individual keys.
                tmp = mod / src.name
                opts += ["-I" + str(src.parent)]
                text = src.read_text()
                marker = "Kern::AddEvent(e);"
                if text.count(marker) != 1:
                    raise ValueError("Unexpected EKeyb source")
                tmp.write_text(
                    text.replace(
                        marker,
                        """const TInt accepted=Kern::AddEvent(e);
    static TInt step=0;
    const TInt scans[]={0xb4,0xa4,0xa5,0xe2,0xab};
    if (step<10) {
        if (accepted==KErrNone && code==scans[step/2] && dwn==1-step%2) {
            if (++step==10) Kern::Printf("X6KEYS: five pairs accepted");
        } else step=0;
    }""",
                    )
                )
                src = tmp
            if src.name == "locmedia.cpp":
                tmp = mod / src.name
                opts += ["-I" + str(src.parent)]
                text = src.read_text()
                for marker, log in [
                    (
                        "OstTraceFunctionEntry1( DLOCALDRIVE_DOCREATE_ENTRY, this );",
                        '"X6 drive open %d",aUnit',
                    ),
                    (
                        "OstTraceFunctionEntry0( LOCDRV_REGISTERMEDIADEVICE_ENTRY );",
                        '"X6 register %S %d count %d",&aName,*aDriveList,aDriveCount',
                    ),
                    ("r=iDrive->Connect(this);", '"X6 drive %d result %d",aUnit,r'),
                ]:
                    if text.count(marker) != 1:
                        raise ValueError(marker)
                    text = text.replace(marker, marker + "\n    Kern::Printf(" + log + ");")
                tmp.write_text(text)
                src = tmp
            if src.name == "mednvmem2.cpp":
                tmp = mod / src.name
                tmp.write_text(src.read_text().replace("../../mednvmemory/", "mednvmemory/"))
                src = tmp
            if src.name == "d_comm.cpp":
                # Same unsigned comparison as the original GCCE build.
                tmp = mod / src.name
                tmp.write_text(src.read_text().replace("if (a1<0)", "if ((TUint)a1<0u)"))
                opts += ["-I" + str(src.parent)]
                src = tmp
            res = sp.run([*flags, *opts, "-c", src, "-o", obj], capture_output=True, text=True)
            (mod / (src.name + ".log")).write_text(res.stderr)
            errors += int(res.returncode != 0)
            objects.append(obj)
        if errors:
            print(name, errors, "unit failures")
            return False
        link(["-r", "-o", mod / "module.o", *objects])
        # Leave cross-module imports for the E32 ordinal resolver.
        link(
            [
                "-shared",
                "-Bsymbolic",
                "-z",
                "notext",
                "--target1-abs",
                "--entry=_E32Dll",
                "-T",
                ROOT / "tools/clang/symbian.ld",
                "-o",
                mod / "module.elf",
                mod / "module.o",
                SDK.parent / "release/armv5/urel/usrt2_2.lib",
                Path(
                    os.environ.get(
                        "SYMBIAN_LIBGCC",
                        SDK.parents[3] / "tools/gcce4/lib/gcc/arm-none-symbianelf/4.4.1/libgcc.a",
                    )
                ),
            ]
        )
        (mod / "info.json").write_text(json.dumps(dict(name=name, kind=kind, uid=uid)))
        return True

    modules = list(projects(prof))
    with futures.ThreadPoolExecutor(6) as pool:
        complete = sum(pool.map(compile_project, modules))
    print(f"{complete}/{len(modules)} ARM driver modules compiled and linked to ARM ELF")
    if complete == len(modules):
        (dest / "modules.json").write_text(json.dumps([n for n, _ in modules]))
    return complete != len(modules)


if __name__ == "__main__":
    sys.exit(main())
