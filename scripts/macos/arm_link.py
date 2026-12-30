"""Link ARM EABI using an installed LLVM linker or the copy included with Rust."""

import os
from pathlib import Path
import shutil
import subprocess as sp


def link(arguments):
    env = os.environ.copy()
    linker = shutil.which("ld.lld")
    if not linker:
        sysroot = Path(sp.check_output(["rustc", "--print", "sysroot"], text=True).strip())
        linker = next((sysroot / "lib/rustlib").glob("*-apple-darwin/bin/rust-lld"))
        env["DYLD_LIBRARY_PATH"] = str(sysroot / "lib")
    sp.run([linker, "-flavor", "gnu", "-m", "armelf", *arguments], env=env, check=True)
