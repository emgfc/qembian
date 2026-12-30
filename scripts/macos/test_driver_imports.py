"""ROM inventory tests with synthetic image metadata and ARM import veneers."""

import struct
import unittest

from driver_audit import stock_imports


class Imports(unittest.TestCase):
    def setUp(self):
        self.dll = dict(
            path="sys/bin/platform.dll", addr=8, image=dict(code=32, codesize=64, expdir=16, expcount=3)
        )
        self.client = dict(path="sys/bin/Client.PDD", addr=96, image=dict(code=112, codesize=32))
        self.core = dict(base=0, files=[self.dll, self.client])
        self.flat = bytearray(160)
        struct.pack_into("<3I", self.flat, 16, 32, 41, 96)

    def scan(self):
        return stock_imports(self.core, self.flat, self.dll)

    def test_unique_targets_and_case(self):
        for pos, address in [(112, 32), (120, 41), (128, 32), (136, 96)]:
            struct.pack_into("<II", self.flat, pos, 0xE51FF004, address)
        self.assertEqual(
            self.scan(), dict(stock_arm_importers={"client.pdd": 2}, distinct_referenced_code_targets=2)
        )

    def test_exclude_self_unaligned_literals_and_cross_image_matches(self):
        for pos in (56, 113, 140):
            struct.pack_into("<II", self.flat, pos, 0xE51FF004, 32)
        struct.pack_into("<I", self.flat, 128, 41)
        self.assertEqual(self.scan()["stock_arm_importers"], {})

    def test_invalid_directory(self):
        self.dll["image"]["expdir"] = len(self.flat) - 1
        with self.assertRaises(ValueError):
            self.scan()


if __name__ == "__main__":
    unittest.main()
