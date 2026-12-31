"""Standalone, offline physical I/O test. Retain only guest sample statistics."""

import re
import time


def exercise(session, serial, speakers, microphone):
    def run(command):
        start = serial.stat().st_size
        code = session.launch(r"C:\sys\bin\pcmtest.exe", command, timeout=35)
        if code:
            raise RuntimeError(f"Guest MMF test failed ({code})")
        time.sleep(0.4)
        return serial.read_bytes()[start:]

    if speakers:
        print("Playing a half-second 1 kHz test tone on the default output.", flush=True)
        log = run("play 500 16000 1")
        if not re.search(rb"PCMTEST: (?:explicit stop after|play done (?:0|-10) bytes) 16000\b", log):
            raise RuntimeError("Guest output did not drain 16,000 bytes")
        print("Guest playback completed. Confirm audibility at the Mac.")
    if microphone:
        print("Speak now for two seconds. No microphone audio file is saved.", flush=True)
        log = run("record 2000 16000")
        match = re.search(rb"PCMTEST: record done 0 bytes (\d+) peak (\d+) zero (\d+)", log)
        if not match:
            raise RuntimeError("Missing guest microphone result")
        n, peak, zeros = map(int, match.groups())
        print(f"Guest input received {n} bytes, peak {peak}, {zeros} zero samples")
        if n != 64000 or not 32 <= peak <= 32768 or not 0 <= zeros < 31000:
            raise RuntimeError("Incomplete or quiet input. Check the selected Mac microphone.")
        print("PASS non-silent Mac input delivered to the guest at 16 kHz")
