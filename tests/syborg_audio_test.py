#!/usr/bin/env python3
"""Exercise syborg-snd through its registers with virtual time and no guest firmware."""
import os
from pathlib import Path
import select
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / 'build/qemu-modern'
DEFAULT = BUILD / 'build/qemu-system-arm'
if not DEFAULT.is_file():
    DEFAULT = BUILD / 'install/bin/qemu-system-arm'
QEMU = os.environ.get('SYBORG_QEMU', DEFAULT)
SLOT = 0xc000e100
CTRL, FORMAT, RATE, CHANNELS, RING_ADDR, RING_SIZE, WRITE_POS, READ_POS = range(8)
STATUS, PLANAR = 11, 14
CHUNK = 240 * 2 * 4  # RAPIDO: 240 left and 240 right samples in 32-bit words


@unittest.skipUnless(os.path.isfile(QEMU), 'QEMU not built')
class SyborgAudio(unittest.TestCase):
    def setUp(self):
        self.proc = subprocess.Popen(
            [QEMU, '-M', 'syborg,audiodev=snd0', '-nodefaults', '-display', 'none',
             '-accel', 'qtest', '-qtest', 'stdio', '-qtest-log', os.devnull,
             '-audiodev', 'none,id=snd0,out.frequency=48000,timer-period=10000'],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.addCleanup(self.close)

    def close(self):
        self.proc.kill()
        self.proc.wait()
        self.proc.stdin.close()
        self.proc.stdout.close()

    def qt(self, command):
        print(command, file=self.proc.stdin, flush=True)
        self.assertTrue(select.select([self.proc.stdout], [], [], 5)[0], command)
        reply = self.proc.stdout.readline().split()
        self.assertEqual(reply[:1], ['OK'], (command, reply))
        if len(reply) > 1:
            return int(reply[1], 0)

    def write(self, reg, value):
        self.qt(f'writel {SLOT + 4 * reg:#x} {value:#x}')

    def read(self, reg):
        return self.qt(f'readl {SLOT + 4 * reg:#x}')

    def start(self, planar):
        # Zero-filled RAM is sufficient. Observe consumption, not sample values.
        for reg, value in [(FORMAT, 5), (RATE, 48000), (CHANNELS, 2), (RING_ADDR, 0x100000),
                           (RING_SIZE, 30720), (PLANAR, planar), (CTRL, 1)]:
            self.write(reg, value)
        self.assertEqual(self.read(STATUS) & 9, 1)  # running, no geometry error

    def advance(self):
        self.qt('clock_step 100000000')  # 100 ms, comfortably longer than the queued PCM

    def test_planar_chunk_split_across_callbacks(self):
        self.start(240)
        # The none backend takes 1024 frames first, 64 into the fifth chunk.
        # No EOS or second write to wake a voice that went idle too early.
        self.write(WRITE_POS, 5 * CHUNK)
        self.advance()
        self.assertEqual(self.read(READ_POS), 5 * CHUNK)

    def test_incomplete_planar_chunk_waits_for_right_channel(self):
        self.start(240)
        self.write(WRITE_POS, CHUNK - 4)
        self.advance()
        self.assertEqual(self.read(READ_POS), 0)
        self.write(WRITE_POS, CHUNK)
        self.advance()
        self.assertEqual(self.read(READ_POS), CHUNK)

    def test_interleaved_waits_for_whole_frame(self):
        self.start(0)
        self.write(WRITE_POS, 12)
        self.advance()
        self.assertEqual(self.read(READ_POS), 8)
        self.write(WRITE_POS, 16)
        self.advance()
        self.assertEqual(self.read(READ_POS), 16)


if __name__ == '__main__':
    unittest.main()
