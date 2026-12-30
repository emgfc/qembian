"""Check the tone after the complete MMF, DSP ring and QEMU mixing path."""

from array import array
from math import cos, sin, pi
from sys import byteorder
import wave
import io
import struct
from pathlib import Path


def check(path, duration_ms=500):
    raw = bytearray(Path(path).read_bytes())
    # Some QEMU builds quit with placeholder chunk sizes on their streaming
    # WAV sink. Only accept the exact PCM layout, then measure payload bytes.
    if raw[:16] == b"RIFF" + bytes(4) + b"WAVEfmt " and raw[36:44] == b"data" + bytes(4):
        if len(raw) % 4 or raw[16:22] != struct.pack("<IH", 16, 1):
            raise ValueError("Invalid QEMU PCM stream")
        struct.pack_into("<I", raw, 4, len(raw) - 8)
        struct.pack_into("<I", raw, 40, len(raw) - 44)
    with wave.open(io.BytesIO(raw), "rb") as wav:
        if (wav.getframerate(), wav.getsampwidth(), wav.getnchannels()) != (48000, 2, 2):
            raise ValueError("Expected stereo signed 16-bit 48 kHz WAV")
        basis = [complex(cos(i * pi / 24), sin(i * pi / 24)) for i in range(48)]
        run = best = 0
        # Count consecutive 20 ms windows with at least 85% energy at 1 kHz.
        # Ignore unrelated boot sounds and allow for 2 partial end windows.
        while True:
            block = array("h", wav.readframes(960))
            if len(block) != 1920:
                break
            if byteorder != "little":
                block.byteswap()
            values = block[::2]
            energy = sum(x * x for x in values)
            power = abs(sum(x * basis[i % 48] for i, x in enumerate(values))) ** 2
            run = run + 1 if energy > 960 * 100**2 and 2 * power > 0.85 * 960 * energy else 0
            best = max(best, run)
    if not duration_ms - 60 <= 20 * best <= duration_ms + 20:
        raise ValueError(f"Unexpected duration of MMF test tone: {20 * best} ms")
    print(f"PASS 1 kHz guest PCM, {20 * best} ms of continuous tone in complete windows")


if __name__ == "__main__":
    import sys

    check(sys.argv[1])


def capture(serial):
    import re

    data = serial.read_bytes()
    crossings = re.search(rb"PCMTEST: positive crossings (\d+)", data)
    result = re.search(rb"PCMTEST: record done 0 bytes (\d+) peak (\d+)", data)
    if not result or not crossings or b"PCMTEST: record 500 ms 16000 Hz 1 ch" not in data:
        raise ValueError("Missing MMF recording result")
    n, peak = map(int, result.groups())
    cycles = int(crossings[1])
    if n != 16000 or not 435 <= cycles <= 465 or not 3000 <= peak <= 16000:
        raise ValueError(f"Unexpected recording {n} bytes, peak {peak}, {cycles} cycles")
    print(f"PASS guest capture 16 kHz, {n} bytes, {cycles} cycles at 900 Hz, peak {peak}")
