"""Measure continuity and duration of the 1 kHz guest PCM test on a 48 kHz stereo WAV."""

from array import array
import io
import math
import re
import struct
import sys
import wave

WINDOW = 5
N = 48 * WINDOW
BASIS = [complex(math.cos(i * math.pi / 24), math.sin(i * math.pi / 24)) for i in range(N)]


def classify(s):
    # Squared normalized projection, invariant to phase. Exclude DC.
    dc = sum(s) / N
    energy = sum((x - dc) ** 2 for x in s)
    if energy < N * 100**2:
        return "quiet"
    tone = abs(sum(x * b for x, b in zip(s, BASIS))) ** 2
    return "tone" if 2 * tone >= 0.85 * N * energy else "mixed"


def measure(data):
    labels = [classify(data[i : i + N]) for i in range(0, len(data) - N + 1, N)]
    hits = [i for i, label in enumerate(labels) if label == "tone"]
    # Boot audio precedes the test. Split at >=300 ms without a clean tone.
    groups = []
    for i in hits:
        if not groups or i - groups[-1][-1] > 300 // WINDOW:
            groups.append([])
        groups[-1].append(i)
    if not groups:
        return {"result": "no 1 kHz signal", "tone_ms": 0}
    g = max(groups, key=lambda group: (len(group), group[-1]))
    spans = labels[g[0] : g[-1] + 1]
    sequence = "".join({"tone": "T", "mixed": "M", "quiet": "Q"}[v] for v in spans)
    quiet = [len(m[0]) * WINDOW for m in re.finditer("Q+", sequence)]
    breaks = [(m.start() * WINDOW, len(m[0]) * WINDOW) for m in re.finditer("[MQ]+", sequence)]
    longest = max(len(m[0]) for m in re.finditer("T+", sequence)) * WINDOW
    return dict(
        result="measured",
        tone_ms=len(g) * WINDOW,
        span_ms=len(spans) * WINDOW,
        quiet_ms=sum(quiet),
        longest_quiet_ms=max(quiet, default=0),
        mixed_ms=spans.count("mixed") * WINDOW,
        longest_clean_ms=longest,
        interruptions_ms=breaks,
        other_tone_ms=(len(hits) - len(g)) * WINDOW,
    )


def envelope_ms(data):
    """Duration of the strongest sustained 1 kHz run at half amplitude.

    Use 5 ms tone classification to find the body. Resolve its two edges
    at sample spacing with a sliding 48-sample (one cycle) projection.
    Return the longest above-threshold interval, never sum separated runs.
    """
    from statistics import median

    hits = [i for i in range(0, len(data) - N + 1, N) if classify(data[i : i + N]) == "tone"]
    if not hits:
        return 0.0
    groups = []
    for pos in hits:
        if not groups or pos - groups[-1][-1] > N:
            groups.append([])
        groups[-1].append(pos)
    run = max(groups, key=lambda group: (len(group), group[-1]))
    amplitude = median(abs(sum(x * b for x, b in zip(data[i : i + N], BASIS))) / N for i in run)
    first = max(0, run[0] - 2 * N)
    last = min(len(data), run[-1] + 3 * N)
    signal = [0] * 48 + list(data[first:last]) + [0] * 48
    current = best = 0
    projection = 0j
    for i in range(48, len(signal)):
        projection += (signal[i] - signal[i - 48]) * BASIS[i % 48]
        current = current + 1 if abs(projection) >= 24 * amplitude else 0
        best = max(current, best)
    return round(best / 48, 3)


def analyze(path, *, edges=False):
    if path.stat().st_size > 64 * 1024 * 1024:
        raise ValueError("Unexpected size for the short diagnostic WAV")
    buf = bytearray(path.read_bytes())
    # QEMU can leave placeholder RIFF lengths in the WAV. Repair in memory.
    if buf[:16] == b"RIFF" + bytes(4) + b"WAVEfmt " and buf[36:44] == b"data" + bytes(4):
        if (len(buf) - 44) % 4 or buf[16:22] != struct.pack("<IH", 16, 1):
            raise ValueError("Unexpected incomplete WAV")
        struct.pack_into("<I", buf, 4, len(buf) - 8)
        struct.pack_into("<I", buf, 40, len(buf) - 44)
    with wave.open(io.BytesIO(buf), "rb") as wav:
        if wav.getparams()[:3] != (2, 2, 48000) or wav.getcomptype() != "NONE":
            raise ValueError("Expected stereo 48 kHz signed 16-bit PCM")
        samples = array("h", wav.readframes(wav.getnframes()))
        if len(samples) != 2 * wav.getnframes():
            raise ValueError("Truncated WAV")
        if sys.byteorder != "little":
            samples.byteswap()
    result = {}
    for i, name in enumerate(("left", "right")):
        data = samples[i::2]
        result[name] = measure(data)
        if edges:
            result[name]["envelope_ms"] = envelope_ms(data)
    return result


def self_test():
    def block(freq, phase=0):
        return [round(3000 * math.sin(2 * math.pi * freq * i / 48000 + phase)) for i in range(N)]

    good = block(1000, 0.43)
    clean = measure(good * 300)
    assert clean["longest_clean_ms"] == 1500 and clean["quiet_ms"] == 0
    x = measure(good * 50 + [0] * (4 * N) + block(900) * 2 + good * 244)
    assert x["tone_ms"] == 1470 and x["longest_quiet_ms"] == 20
    assert x["mixed_ms"] == 10 and x["interruptions_ms"] == [(250, 30)]
    assert measure(block(900) * 40)["tone_ms"] == 0
    assert measure([0] * (100 * N))["tone_ms"] == 0
    print("PASS generated clean, interrupted, off-frequency and silent signals")


if __name__ == "__main__":
    self_test()
