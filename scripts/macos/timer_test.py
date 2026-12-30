#!/usr/bin/env python3
"""Test Syborg timer delivery with QEMU virtual time, without firmware."""

from pathlib import Path
import subprocess as sp
import select

ROOT = Path(__file__).resolve().parents[2]
QEMU = ROOT / "build/qemu-modern/install/bin/qemu-system-arm"
BASE = 0xC0002000


def check(enabled):
    cmd = [
        str(QEMU),
        "-M",
        "syborg",
        "-display",
        "none",
        "-nodefaults",
        "-accel",
        "qtest",
        "-qtest",
        "stdio",
        "-audiodev",
        "none,id=snd0",
        "-machine",
        "audiodev=snd0",
        "-nic",
        "none",
    ]
    if enabled:
        cmd.extend(["-global", "syborg-timer.catch-up-ticks=on"])
    with sp.Popen(cmd, stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.DEVNULL, text=True) as q:

        def ask(command):
            print(command, file=q.stdin, flush=True)
            if not select.select([q.stdout], [], [], 5)[0]:
                raise TimeoutError(command)
            result = q.stdout.readline().split()
            if not result or result[0] != "OK":
                raise RuntimeError((command, result))
            return int(result[1], 0) if len(result) > 1 else None

        def write(reg, value):
            ask(f"writel {BASE + reg * 4:#x} {value}")

        def drain(expected):
            for count in range(65):
                if not ask(f"readl {BASE + 24:#x}"):
                    if count != expected:
                        raise AssertionError((enabled, expected, count))
                    return
                write(6, 1)
            raise AssertionError("Timer IRQ stuck")

        try:
            write(3, 100)
            write(5, 1)
            write(1, 1)
            ask("clock_step 4000000")
            drain(4 if enabled else 1)
            ask("clock_step 80000000")
            drain(64 if enabled else 1)
            write(5, 0)
            ask("clock_step 6000000")
            write(5, 1)
            drain(1)
            write(1, 0)
            write(2, 1)
            write(3, 100)
            write(1, 1)
            ask("clock_step 4000000")
            drain(1)
        finally:
            q.terminate()
            try:
                q.wait(timeout=3)
            except sp.TimeoutExpired:
                q.kill()


if __name__ == "__main__":
    check(False)
    check(True)
    print("PASS timer acknowledgement, bounded backlog, masked and one-shot IRQ")
