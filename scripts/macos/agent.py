#!/usr/bin/env python3
"""Build Qembian's on-device debug tools using Apple clang and SDK ordinal libraries."""

from pathlib import Path
import subprocess as sp
import struct
import sys
import os
from ekern import SDK, ROOT, OUT, EKA
from arm_link import link
from e32 import Elf, convert, read_def

SRC = ROOT / "src/n95apps/devagent"
C = ROOT / "tools/clang"
BUILD = OUT.parent / "agent"
LIB = SDK.parent / "release/armv5/lib"
ARM = ["clang", "--target=arm-none-eabi", "-march=armv5t", "-marm", "-mfloat-abi=soft", "-c"]
COMMON = "scppnwdl drtaeabi dfpaeabi"
APPS = {
    "x6audit": (0xE0001DF1, "euser"),
    "x6reset": (0xE0001DCA, "euser efsrv"),
    "x6sensor": (0xE0001DC9, "euser"),
    "netap": (0xE0001DC4, "euser esock insock commdb centralrepository connmon"),
    "pcmtest": (0xE0001DE9, "euser mediaclientaudiostream mediaclientaudioinputstream"),
    "x6clock": (0xE0001DBE, "euser"),
    "devagent": (0xE0001DB7, "euser efsrv ws32 apgrfx apparc avkon viewcli"),
    "dafs": (0xE0001DB8, "euser efsrv"),
    "boothook": (0xE0001DB9, "euser"),
    "sisinst": (0xE0001DBB, "euser efsrv"),
}


def providers(libs):
    result = {}
    for name in (libs + " " + COMMON).split():
        lib = LIB / (name + ".dso")
        if not lib.exists() and name == "viewcli":
            continue
        e = Elf(lib)
        dll = e.bytes(e.byname[".strtab"]).rstrip(b" \0").split(b"\0")[-1].decode()
        if not dll.lower().endswith(".dll"):
            raise ValueError(lib)
        table = e.bytes(e.byname["ER_RO"])
        for sym in e.dyn[1:]:
            (ordinal,) = struct.unpack_from("<I", table, sym.value)
            result.setdefault(sym.name, (dll, ordinal))
    return result


def main():
    os.chdir(ROOT)
    BUILD.mkdir(parents=True, exist_ok=True)
    # Reuse the project's clang SDK flags without invoking the Linux tool checks.
    shell = (C / "symbian-clang.sh").read_text()
    flags = shell[shell.index("sc_cxxflags() {") : shell.index("sc_cc() {")]
    args = (
        sp.check_output(
            [
                "bash",
                "-c",
                flags
                + """
SC_DIR="$1"; SC_EXCEPTIONS=1
sc_cxxflags "$2" symbian_os.hrh -D__EXE__
printf '%s\\0' "${SC_CXXFLAGS[@]}"
""",
                "agent",
                C,
                SDK.parent,
            ]
        )
        .decode()
        .rstrip("\0")
        .split("\0")
    )
    runtime = []
    for file in ["aeabi_rt.c", "ehabi.c", "abort.c", "exdesc.S"]:
        obj = BUILD / (file + ".o")
        sp.run(
            [
                *ARM,
                "-O2",
                "-ffreestanding",
                "-fno-builtin",
                "-fno-unwind-tables",
                "-fno-asynchronous-unwind-tables",
                C / "rt" / file,
                "-o",
                obj,
            ],
            check=True,
        )
        runtime.append(obj)
    sp.run([*ARM, SRC / "startup.s", "-o", BUILD / "startup.o"], check=True)
    versions = BUILD / "local.vers"
    versions.write_text("{ local: *; };\n")
    for name, (uid, libs) in APPS.items():
        obj = BUILD / (name + ".o")
        elf = BUILD / (name + ".elf")
        src = (Path(__file__).parent if name in ("x6audit", "x6clock", "x6reset", "x6sensor") else SRC) / (
            name + ".cpp"
        )
        if name == "x6audit" and BUILD.name == "factory-objects":
            src = Path(__file__).parent / "x6factory.cpp"
        if name == "netap":
            src = SRC.parent / "netap/netap.cpp"
        if name in ("x6audit", "x6clock", "x6reset", "x6sensor", "pcmtest"):
            if name == "pcmtest":
                src = SRC.parent / "pcmtest/pcmtest.cpp"
            glue = (SRC / "boothook.cpp").read_text()
            body = (
                ("#define X6_BOUNDED_PLAY 1\n" if name == "pcmtest" else "")
                + src.read_text()
                + "\n"
                + glue[glue.index("// Startup glue") :]
            )
            src = BUILD / (name + ".cpp")
            src.write_text(body)
        if name == "devagent" and not (LIB / "viewcli.dso").exists():
            # No viewcli ordinal map in this SDK. Keep all other commands available.
            source = src.read_text()
            a = source.index("\tCVwsSessionWrapper* vws =")
            b = source.index("\n\t}", a)
            src = BUILD / "devagent.cpp"
            src.write_text(
                source[:a] + '\tErr(aTag, KErrNotSupported, "SDK lacks viewcli.dso");' + source[b:]
            )
            print("view command unavailable: missing viewcli.dso")
        # The SDK omits the USB client headers. Search the matching EPL
        # kernel includes only after the SDK's user headers.
        extra = ["-idirafter", str(EKA / "include")] if name == "x6audit" else []
        sp.run(
            [
                "clang",
                "-c",
                *args,
                *extra,
                "-DX6_S60_SDK",
                "-fdeclspec",
                "-fms-extensions",
                "-O2",
                "-g",
                "-ffile-prefix-map=" + str(ROOT) + "=.",
                src,
                "-o",
                obj,
            ],
            check=True,
        )
        link(
            [
                "--target1-abs",
                "-shared",
                "-Bsymbolic",
                "-z",
                "notext",
                "--entry=_E32Startup",
                "--version-script",
                versions,
                "-T",
                C / "symbian.ld",
                BUILD / "startup.o",
                obj,
                *runtime,
                "-o",
                elf,
            ]
        )
        table = providers(libs)
        if name == "sisinst":
            for i, sym in enumerate(read_def(SRC / "sishelper.def"), 1):
                table[sym] = ("sishelper{000a0000}[101f7293].dll", i)
        meta = dict(
            kind="exe",
            app=True,
            uid=[0, uid],
            sid=0x10272C04 if name == "boothook" else uid,
            caps={"x6audit": 2, "x6reset": 4, "x6clock": 0, "pcmtest": 0x88008, "dafs": 0xFFFFF}.get(
                name, 0xFFFFE
            ),
        )
        code, n = convert(Elf(elf), meta, [], table)
        (BUILD / (name + ".exe")).write_bytes(code)
        print(name, len(code), n, "imports")


if __name__ == "__main__":
    if sys.argv[1:] == ["--original-factory"]:
        os.umask(0o077)
        APPS = {"x6audit": APPS["x6audit"]}
        BUILD = OUT.parent / "x6-original" / "factory-objects"
        main()
        (BUILD.parent / "factory.exe").write_bytes((BUILD / "x6audit.exe").read_bytes())
    else:
        main()
