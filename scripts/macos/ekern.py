#!/usr/bin/env python3
"""Compile the Syborg multiple-memory-model kernel object set with Apple clang."""

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys
import struct
from arm_link import link

ROOT = Path(__file__).resolve().parents[2]
SF = ROOT / "build/epocroot/sf"
EKA = SF / "os/kernelhwsrv/kernel/eka"
PORT = SF / "adapt/qemu/baseport/syborg"
OUT = ROOT / "build/mac/eka"
SDK = Path(os.environ.get("SYMBIAN_INCLUDE", ROOT / "sdk/epoc32/include")).resolve()
INC = OUT / "include"


def dispatch():
    (INC / "kernel").mkdir(parents=True, exist_ok=True)
    (INC / "platform").mkdir(exist_ok=True)
    shutil.copyfile(EKA / "include/cpudefs.h", INC / "platform/cpudefs.h")
    shutil.copyfile(EKA / "include/heap_hybrid.h", INC / "kernel/heap_hybrid.h")
    gen = (EKA / "kernel/genexec.pl").read_text()
    script = OUT / "genexec.pl"
    script.write_text(gen.replace("cpp -I- -I. -lang-c++", "clang -E -I. -x c++"))
    sp.run(
        [
            "perl",
            script,
            "-i",
            "kernel/execs.txt",
            "-k",
            INC / "kernel/exec_kernel.h",
            "-e",
            INC / "exec_enum.h",
            "-u",
            INC / "exec_user.h",
        ],
        check=True,
        cwd=EKA,
    )
    if (INC / "exec_enum.h").stat().st_size < 8000:
        sys.exit("Incomplete dispatch table")


def inputs():
    sys.path.insert(0, str(ROOT / "tools"))
    import device

    profile = device.load(sys.argv[1] if len(sys.argv) > 1 else None)
    if device.get(profile, "kernel.baseport", "syborg") != "syborg":
        sys.exit("Only the Syborg multiple memory model is supported")
    device.write_kabi_mmh(profile, True)
    # Only take the Syborg ARM1136 multiple-memory-model configuration.
    variant = (PORT / "variant.mmh").read_text().split("#ifdef BUILD_TESTS")[0] + (
        PORT / "kabi.mmh"
    ).read_text()
    flags = ["-D" + m for m in re.findall(r"^macro\s+(\w+)", variant, re.M)]
    mmp = (EKA / "kernel/ekern.mmp").read_text().replace("#include <variant.mmh>", "")
    spec = sp.check_output(
        [
            "clang",
            "-x",
            "c",
            "-E",
            "-P",
            "-Ikernel",
            "-DMARM",
            "-DEABI",
            "-DEPOC32",
            "-DGCCE",
            "-DMM_MULTIPLE",
            "-",
        ],
        input=mmp,
        cwd=EKA,
        text=True,
    )
    (OUT / "ekern.txt").write_text(spec)
    files = []
    base = EKA / "kernel"
    here = base
    for line in spec.splitlines():
        words = line.split()
        if not words:
            continue
        key = words[0].lower()
        if key == "sourcepath":
            here = (base / words[1]).resolve()
        elif key == "source":
            files += [here / f for f in words[1:]]
        elif key == "macro":
            flags += ["-D" + m for m in words[1:]]
        elif key in ("userinclude", "systeminclude"):
            flags += ["-I" + str((base / p).resolve()) for p in words[1:]]
        elif key.startswith("symbian_base_systeminclude("):
            flags.append("-I" + str(EKA / "include" / key.partition("(")[2].rstrip(")")))
    return files, flags


def compiler():
    if not (SDK / "gcce/gcce.h").exists():
        sys.exit("Set SYMBIAN_INCLUDE to the Symbian SDK epoc32/include directory.")
    sp.run([sys.executable, ROOT / "scripts/macos/kernel.py"], cwd=ROOT, check=True)
    dispatch()
    files, flags = inputs()
    flags = [
        "clang",
        "--target=arm-none-eabi",
        "-march=armv5t",
        "-marm",
        "-mfloat-abi=soft",
        "-x",
        "c++",
        "-std=gnu++98",
        "-ffreestanding",
        "-frtti",
        "-fno-exceptions",
        "-ffile-prefix-map=" + str(ROOT) + "=.",
        "-fno-stack-protector",
        "-fshort-wchar",
        "-fdeclspec",
        "-fms-extensions",
        "-O1",
        "-Wno-ignored-attributes",
        "-Wno-unknown-pragmas",
        "-Wno-deprecated-register",
        "-include",
        str(SDK / "gcce/gcce.h"),
        "-D__PRODUCT_INCLUDE__=<variant/symbian_os.hrh>",
        "-D__SYMBIAN32__",
        "-D__EPOC32__",
        "-D__EABI__",
        "-D__GCCE__",
        "-D__MARM__",
        "-D__MARM_ARMV5__",
        "-D__MARM_INTERWORK__",
        "-D__SUPPORT_CPP_EXCEPTIONS__",
        "-D_UNICODE",
        "-D__OPERATOR_NEW_DECLARED__",
        "-include",
        str(ROOT / "tools/clang/clang_export.h"),
        "-fvisibility=hidden",
        "-fvisibility-inlines-hidden",
        "-Wno-invalid-offsetof",
        "-I" + str(INC),
        "-I" + str(PORT / "specific"),
        *flags,
        "-I" + str(SDK),
        "-I" + str(SDK / "platform"),
    ]
    return files, flags


def main():
    files, flags = compiler()

    def build(src):
        name = str(src.relative_to(EKA)).replace("/", "_")
        obj = OUT / (name + ".o")
        if src.name == "sthread.cpp":
            # Keep the fault fatal. Print the thread name and original reason
            # before the top-level KERN 4 would hide the root cause.
            marker = "if (iExitType!=EExitKill && (iFlags & (KThreadFlagSystemPermanent|KThreadFlagSystemCritical)))"
            source = src.read_text()
            if source.count(marker) != 1:
                raise ValueError("unexpected thread panic path")
            src = OUT / "panic-log.cpp"
            src.write_text(
                source.replace(
                    marker,
                    marker
                    + '\n\t\tKern::Printf("Critical thread %O exit %S %d",this,&iExitCategory,iExitReason);\n\t'
                    + marker,
                )
            )
        if src.name == "scodeseg.cpp":
            source = src.read_text()
            src = OUT / "loader-log.cpp"
            # The two comparators use an odd address for a search key.
            # Clang infers alignment from the reference type and folds the
            # key test away unless the integer address is opaque to it.
            marker = "TLinAddr aa = (TLinAddr)&aA;"
            if source.count(marker) != 2:
                raise ValueError("unexpected loader comparator layout")
            source = source.replace(marker, marker + '\n\tasm volatile("" : "+r"(aa));')
            for func in ("ProcessCreate",):
                marker = (
                    '__KTRACE_OPT2(KEXEC,KDLL,Kern::Printf("Exec::'
                    + func
                    + ' %S ver %08x", &info.iFileName, info.iModuleVersion));'
                )
                source = source.replace(marker, 'Kern::Printf("X6 ' + func + ' %S",&info.iFileName);')
            src.write_text(source)
        obj.unlink(missing_ok=True)
        # ObjectId is defined inline only in object.cpp, but the compatibility
        # shim in sexecpers.cpp needs its out-of-line symbol too.
        extra = ["-fno-inline-functions"] if src.name == "object.cpp" else []
        result = sp.run([*flags, *extra, "-c", src, "-o", obj], stdout=sp.PIPE, stderr=sp.STDOUT, text=True)
        (OUT / (name + ".log")).write_text(result.stdout)
        return result.returncode == 0

    if len(files) != 115:
        sys.exit("Incomplete kernel source list")
    files.insert(0, EKA / "kernel/arm/k_entry.cia")
    with ThreadPoolExecutor(6) as pool:
        passed = sum(pool.map(build, files))
    print(f"Apple clang: {passed}/{len(files)} Syborg kernel objects")
    if passed != len(files):
        return 1
    runtime = SDK.parent / "release/armv5/urel/usrt2_2.lib"
    libgcc = Path(
        os.environ.get(
            "SYMBIAN_LIBGCC", SDK.parents[3] / "tools/gcce4/lib/gcc/arm-none-symbianelf/4.4.1/libgcc.a"
        )
    )
    objects = [OUT / (str(src.relative_to(EKA)).replace("/", "_") + ".o") for src in files]
    elf = OUT / "ekern.elf"
    elf.unlink(missing_ok=True)
    # Force extraction of ABI helpers exported for driver use even when the
    # optimised kernel itself does not reference them.
    exports = re.findall(r"^\s*(__aeabi_\w+)\s+@", (EKA / "eabi/ekernu.def").read_text(), re.M)
    link(
        [
            *["--undefined=" + sym for sym in exports],
            "-shared",
            "-z",
            "notext",
            "-Bsymbolic",
            "--target1-abs",
            "--entry=_E32Startup",
            "--no-undefined",
            "-T",
            ROOT / "tools/clang/symbian.ld",
            "-o",
            elf,
            *objects,
            runtime,
            libgcc,
        ]
    )
    data = elf.read_bytes()
    (machine,) = struct.unpack_from("<H", data, 18)
    (entry,) = struct.unpack_from("<I", data, 24)
    if data[:6] != bytes.fromhex("7f454c460101") or machine != 40 or not entry:
        sys.exit("Expected an ARM32 ELF with a startup address")
    print(f"ARM ELF entry {entry:#x}, {len(data)} bytes. Ready for E32 conversion.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
