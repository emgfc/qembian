"""Opt-in Mac microphone or a generated signal over an inherited socket pair."""

from contextlib import contextmanager
import socket
import subprocess as sp
from pathlib import Path
import select


@contextmanager
def source(out, mode):
    if not mode:
        yield None
        return
    root = Path(__file__).parent
    exe = out / "x6-microphone"
    inputs = [root / "microphone.m", root / "MicInfo.plist", Path(__file__)]
    if not exe.exists() or any(p.stat().st_mtime > exe.stat().st_mtime for p in inputs):
        sp.run(
            [
                "clang",
                "-Wall",
                "-O2",
                "-fobjc-arc",
                "-framework",
                "Foundation",
                "-framework",
                "AVFoundation",
                "-framework",
                "AudioToolbox",
                "-Wl,-sectcreate,__TEXT,__info_plist," + str(inputs[1]),
                inputs[0],
                "-o",
                exe,
            ],
            check=True,
        )
        sp.run(["codesign", "--force", "--sign", "-", exe], check=True)
    guest, child = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
    with guest, child:
        guest.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 8 * 960)
        with sp.Popen([exe, mode, str(child.fileno())], pass_fds=(child.fileno(),)) as proc:
            child.close()
            try:
                for _ in range(240):
                    if select.select([guest], [], [], 0.5)[0]:
                        if guest.recv(16) != b"ready":
                            raise RuntimeError("Microphone helper handshake failed")
                        break
                    if proc.poll() is not None:
                        raise RuntimeError("Microphone helper failed to start")
                else:
                    raise TimeoutError("Microphone authorization timed out")
                yield guest
            finally:
                try:
                    guest.send(b"Q", socket.MSG_DONTWAIT)
                except OSError:
                    pass
                try:
                    proc.wait(2)
                except sp.TimeoutExpired:
                    proc.kill()
            if proc.returncode:
                raise RuntimeError("Microphone helper exited with " + str(proc.returncode))
