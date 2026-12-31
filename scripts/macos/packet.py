"""Activate the test SIM's IPv4 connection through the guest socket server."""

import re
import time


def connect(session, serial):
    tool = r"C:\sys\bin\netap.exe"

    def expect(pattern, pid=None):
        deadline = time.monotonic() + 35
        while time.monotonic() < deadline:
            result = re.search(pattern, serial.read_bytes())
            if result:
                return result
            if pid is not None and pid in session.exits:
                raise RuntimeError(session.exits[pid])
            time.sleep(0.2)
        raise TimeoutError("No guest network confirmation for " + repr(pattern))

    if session.launch(tool, "gprs", timeout=25):
        raise RuntimeError("Creating the X6 Internet access point failed")
    iap = int(expect(rb'NETAP: (?:created )?IAP (\d+) "Internet"')[1])
    print(f"Activating guest Internet IAP {iap}", flush=True)
    if session.launch(tool, f"ping {iap} 10.0.2.2 2", timeout=35):
        raise RuntimeError("Guest ping failed")
    expect(rb"NETAP: ping 10\.0\.2\.2: 2 of 2 answered")
    print("PASS X6 packet data to the virtual gateway, 2/2 replies", flush=True)
