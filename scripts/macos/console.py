"""Interactive X6 console using an existing QMP pipe, with no network listener."""

import re
import time


def run(execute, folder, session=None):
    screen = folder / "live.ppm"

    def position(x, y):
        if not (0 <= x < 360 and 0 <= y < 640):
            raise ValueError("outside X6 display")
        return [
            {"type": "abs", "data": {"axis": a, "value": v * 32767 // end}}
            for a, v, end in [("x", x, 359), ("y", y, 639)]
        ]

    def pointer(x, y, down):
        events = position(x, y)
        if down is not None:
            events.append({"type": "btn", "data": {"button": "left", "down": down}})
        execute("input-send-event", events=events)

    print("Commands: screen, tap X Y, drag X Y X Y, key f8, pause, resume, regs, read HEX, status, quit")
    while True:
        try:
            words = input("X6> ").split()
            if not words:
                continue
            cmd, *args = words
            if cmd == "agent" and session:
                session.request(args)
                continue
            if cmd == "quit":
                return
            if cmd in ("pause", "resume", "status"):
                print(execute({"pause": "stop", "resume": "cont", "status": "query-status"}[cmd]))
                continue
            if cmd == "regs":
                print(execute("human-monitor-command", **{"command-line": "info registers"}))
                continue
            if cmd == "read" and len(args) == 1 and re.fullmatch(r"[0-9a-fA-F]{1,8}", args[0]):
                print(execute("human-monitor-command", **{"command-line": "x/8xw 0x" + args[0]}))
                continue
            if cmd == "key" and len(args) == 1:
                execute("send-key", keys=[{"type": "qcode", "data": args[0]}], **{"hold-time": 120})
            elif cmd in ("tap", "drag"):
                x, y, u, v = map(int, args * 2 if cmd == "tap" else args)
                position(u, v)
                pointer(x, y, True)
                try:
                    if cmd == "drag":
                        for i in range(1, 16):
                            time.sleep(0.025)
                            pointer(x + (u - x) * i // 15, y + (v - y) * i // 15, None)
                    time.sleep(0.12)
                finally:
                    pointer(u, v, False)
            elif cmd != "screen":
                print("Unknown command")
                continue
            if cmd != "screen":
                time.sleep(0.65)
            execute("screendump", filename=str(screen))
            print(screen.name)
        except EOFError:
            return
        except (RuntimeError, ValueError) as err:
            print(err)


def demo(execute, folder):
    """Capture a repeatable first boot on a disposable X6 clone with no network."""
    from datetime import datetime

    frames = folder / ("demo-" + datetime.now().strftime("%H%M%S"))
    frames.mkdir()
    print("Recording to", frames, flush=True)
    index = 0

    def capture(seconds):
        nonlocal index
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            before = time.monotonic()
            execute("screendump", filename=str(frames / f"{index:04}.ppm"))
            index += 1
            time.sleep(max(0, 0.2 + before - time.monotonic()))

    def tap(x, y):
        pos = [
            {"type": "abs", "data": {"axis": a, "value": v * 32767 // end}}
            for a, v, end in [("x", x, 359), ("y", y, 639)]
        ]
        for down in (True, False):
            execute(
                "input-send-event", events=pos + [{"type": "btn", "data": {"button": "left", "down": down}}]
            )
            capture(0.18 if down else 0.24)

    capture(26)
    # The unconfigured RM-559 firmware asks for region, date and time.
    tap(312, 611)
    capture(1)
    for digit in datetime.now().strftime("%d%m%Y"):
        key = 10 if digit == "0" else int(digit) - 1
        tap(63 + 116 * (key % 3), 372 + 73 * (key // 3))
    capture(1)
    tap(83, 291)
    capture(1)
    tap(83, 291)
    capture(10)
    print(index, "captured screens", flush=True)
