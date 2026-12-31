"""sydb agent over an inherited socket pair inside one local disposable QEMU session."""

from pathlib import Path
import sys
import time
import threading

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools/sydb"))
from daemon import AgentLink, AgentError, Session as BaseSession


class Session:
    stopping = False

    def __init__(self, host):
        self.events, self.ev_seq = [], 0
        self.ev_cv = threading.Condition()
        self.cv = threading.Condition()
        self.exits = {}
        start = time.monotonic()
        self.now = lambda: time.monotonic() - start
        self.link = AgentLink(self, None, connected_socket=host)
        until = self.now() + 8
        while not self.link.connected() and self.now() < until:
            time.sleep(0.02)
        _, hello = self.link.request("hello", timeout=45)
        if hello.get("version") != 7:
            raise RuntimeError("Unexpected sydb protocol")
        print("Guest handshake", hello, flush=True)

    def event(self, event, **fields):
        BaseSession.event(self, event, **fields)
        if event == "agent.exit":
            with self.cv:
                self.exits[fields["pid"]] = fields
                self.cv.notify_all()
        print(event, fields, flush=True)

    def launch(self, path, args="", timeout=0):
        _, status = self.link.request("run", [path], raw_args=args)
        pid = status["pid"]
        if not timeout:
            return pid
        with self.cv:
            if not self.cv.wait_for(lambda: pid in self.exits, timeout):
                raise TimeoutError(path)
            final = self.exits.pop(pid)
        if final["type"] != "kill":
            raise RuntimeError(final)
        return final["reason"]

    def request(self, words):
        if not words:
            print("agent hello, agent ls E:\\INSTALL\\, agent ps NAME, agent run PATH [ARGS]")
            return
        cmd, *args = words
        cmd = {"windows": "wg"}.get(cmd, cmd)
        if cmd not in (
            "ls",
            "ps",
            "hello",
            "threads",
            "run",
            "launch",
            "wg",
            "mem",
            "apps",
            "fg",
            "ui",
            "keylock",
            "keepawake",
            "pget",
        ):
            print("Unsupported console operation")
            return
        try:
            rows, status = self.link.request(cmd, args, timeout=12)
            for row in rows:
                print(row)
            print(status)
        except AgentError as err:
            print(err)

    def sensor(self, serial, execute):
        pid = self.launch(r"C:\sys\bin\x6sensor.exe")
        for index in range(3):
            deadline = time.monotonic() + 12
            while f"X6SENSOR: transition {index} ".encode() not in serial.read_bytes():
                if time.monotonic() > deadline or pid in self.exits:
                    raise RuntimeError(f"Missing sensor transition {index}, {self.exits.get(pid)}")
                time.sleep(0.1)
            if index < 2:
                execute("qom-set", path="/machine/sensor", property="switches", value=2 if not index else 0)
        with self.cv:
            if not self.cv.wait_for(lambda: pid in self.exits, 8):
                raise TimeoutError("Sensor cancellation")
            result = self.exits[pid]
        if result["type"] != "kill" or result["reason"]:
            raise RuntimeError(result)
        print("PASS X6 proximity far, near, far and cancellation")

    def restart(self, serial, idle=0):
        tool = r"C:\sys\bin\x6reset.exe"
        self.link.hello = None
        offset = serial.stat().st_size
        pid = self.launch(tool, "test")
        end = time.monotonic() + 55
        while time.monotonic() < end:
            if self.link.hello and b"EwSrv.exe::Wserv" in serial.read_bytes()[offset:]:
                break
            if pid in self.exits and self.exits[pid]["reason"]:
                raise RuntimeError(self.exits[pid])
            time.sleep(0.2)
        else:
            raise TimeoutError("No second boot and desktop after guest reset")
        self.exits.clear()
        if self.launch(tool, "verify", timeout=20):
            raise RuntimeError("Wrong restart reason or missing storage data")
        print("PASS C and E each retained 8857 bytes across the guest restart", flush=True)
        print("PASS X6 guest reset, new window server, serial agent and reason 4", flush=True)
        if idle:
            time.sleep(idle)
            _, hello = self.link.request("hello", timeout=45)
            if hello.get("version") != 7 or self.launch(tool, "check", timeout=15):
                raise RuntimeError("Guest stopped responding during idle time")
            data = serial.read_bytes()[offset:]
            for marker in (b"ESTART exit", b"EwSrv.exe::Wserv", b"SYBROFS: flash"):
                if marker not in data:
                    raise RuntimeError("Missing restart marker " + repr(marker))
            if data.count(b"BMEXEC92") != 1:
                raise RuntimeError("Unexpected guest reset count")
            print("PASS responsive after", idle, "seconds idle after reboot", flush=True)
