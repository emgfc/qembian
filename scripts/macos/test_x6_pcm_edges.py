"""Checks for finite X6 MMF playback. No app, phone or recording required."""

import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from playback_check import envelope_ms


def tone(ms, hz=1000):
    return [int(8192 * math.sin(2 * math.pi * i * hz / 48000)) for i in range(48 * ms)]


class ToneEdges(unittest.TestCase):
    def test_alignment_and_drain(self):
        for offset in (0, 13, 127, 239):
            signal = [0] * offset + tone(500) + [0] * (48 * 100)
            self.assertAlmostEqual(envelope_ms(signal), 500, delta=0.1)

    def test_short_signal(self):
        self.assertAlmostEqual(envelope_ms(tone(480) + [0] * 960), 480, delta=0.1)

    def test_gap_is_not_contiguous(self):
        signal = tone(260) + [0] * 960 + tone(220)
        self.assertAlmostEqual(envelope_ms(signal), 260, delta=0.1)

    def test_wrong_frequency_and_silence(self):
        for data in ([], [0] * 12000, tone(500, 900)):
            self.assertEqual(envelope_ms(data), 0.0)


if __name__ == "__main__":
    unittest.main()
