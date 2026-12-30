"""Exercise the ARM remote debugger over a pipe without a listener or host gdb."""

import os
import select
import struct
import subprocess as sp
import time
from boot import OUT, e32, romimg


def check(cmd, folder):
    r = romimg.Rom((folder / "candidate.img").read_bytes())
    kernel = r.image(r.u32(r.primary + 4))
    elf = e32.Elf(OUT / "ekern.elf")
    main = kernel["code"] + elf.symbols["KernelMain"] - e32.CODE
    with sp.Popen(cmd, stdin=sp.PIPE, stdout=sp.PIPE, bufsize=0) as p:

        def request(body):
            packet = body.encode("ascii")
            p.stdin.write(b"$" + packet + b"#" + b"%02x" % (sum(packet) & 255))
            deadline = time.monotonic() + 6

            def byte():
                if not select.select([p.stdout], [], [], max(0, deadline - time.monotonic()))[0]:
                    raise TimeoutError(body)
                b = os.read(p.stdout.fileno(), 1)
                if not b:
                    raise EOFError(body)
                return b

            if byte() != b"+" or byte() != b"$":
                raise ValueError("missing RSP response")
            reply = bytearray()
            while len(reply) < 65536:
                ch = byte()
                if ch == b"#":
                    break
                reply.extend(ch)
            if int(byte() + byte(), 16) != sum(reply) & 255:
                raise ValueError("bad RSP checksum")
            p.stdin.write(b"+")
            return reply.decode("ascii")

        try:
            if request("?")[:1] not in ("T", "S"):
                raise ValueError("missing initial debug stop")
            for target in (kernel["entry"], main):
                if request(f"Z1,{target:x},4") != "OK":
                    raise ValueError("cannot set ARM breakpoint")
                if request("c")[:3] not in ("T05", "S05"):
                    raise ValueError("expected SIGTRAP")
                regs = bytes.fromhex(request("g"))
                pc = struct.unpack_from("<I", regs, 60)[0]
                if pc != target:
                    raise ValueError(f"unexpected stop {pc:x}")
                if target == kernel["entry"] and struct.unpack_from("<II", regs) != (r.base, 0xC0000000):
                    raise ValueError("bad initial kernel arguments")
                if bytes.fromhex(request(f"m{target:x},10")) != r.d[target - r.base : target - r.base + 16]:
                    raise ValueError("guest code differs from ROM")
                if request(f"z1,{target:x},4") != "OK":
                    raise ValueError("failed to clear ARM breakpoint")
                print(f"PASS breakpoint, registers, virtual memory {pc:#x}")
            if request("D") != "OK":
                raise ValueError("debugger detach failed")
        finally:
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=3)
                except sp.TimeoutExpired:
                    p.kill()
