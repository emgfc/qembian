#!/usr/bin/env python3
"""Prepare pinned Symbian sources for an Apple clang build without Raptor or a VM."""

from pathlib import Path
import hashlib, subprocess, tempfile, sys, zipfile

root = Path(__file__).resolve().parents[2]
dest = root / "build/epocroot/sf"
dest.mkdir(parents=True, exist_ok=True)


def apply(name, target, directories):
    commit = next(
        x.split()[3]
        for x in (root / "sources.lock").read_text().splitlines()
        if x.startswith("git " + name + " ")
    )
    package = root / "downloads" / f"{name}-{commit}.zip"
    target = dest / target
    patches = sorted([p for d in directories for p in d.glob("*.patch")], key=lambda p: p.name)
    if name.endswith("kernelhwsrv"):
        patches += sorted((root / "patches/kernelhwsrv/clang").glob("*.patch"))
    tag = commit + " " + hashlib.sha256(b"".join(p.read_bytes() for p in patches)).hexdigest()
    stamp = target / ".mac-source"
    if target.exists():
        if not stamp.exists() or stamp.read_text() != tag:
            sys.exit(f"Existing source tree differs. Preserve or relocate {target} before rebuilding.")
        return
    with tempfile.TemporaryDirectory(dir=dest) as work:
        with zipfile.ZipFile(package) as z:
            if z.comment.decode().strip() != commit:
                sys.exit("Unexpected archive revision")
            z.extractall(work)
        tree = Path(work) / (name + "-" + commit)
        for p in patches:
            print("Applying", p.name, flush=True)
            subprocess.run(["patch", "-s", "-f", "-p1", "-i", str(p)], cwd=tree, check=True)
        target.parent.mkdir(parents=True, exist_ok=True)
        tree.rename(target)
        stamp.write_text(tag)


apply(
    "oss.FCL.sf.os.kernelhwsrv",
    "os/kernelhwsrv",
    [
        root / "patches/kernelhwsrv/platform",
        root / "patches/kernelhwsrv/policy",
        *(root / "personalities").glob("*/patches"),
    ],
)
apply("oss.FCL.sf.adapt.Qemu", "adapt/qemu", [root / "patches/qemu-baseport"])
k = dest / "os/kernelhwsrv/kernel/eka/kernel"
subprocess.run(
    [
        sys.executable,
        "-I",
        "tools/personality/gen_exec_map.py",
        k / "execs.txt",
        k / "execpers_map.h",
        *[
            f"{p.parent.name}={p.relative_to(root)}"
            for p in sorted((root / "personalities").glob("*/exec.map"))
        ],
    ],
    cwd=root,
    check=True,
)
