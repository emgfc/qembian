"""Offline parser tests. Never open a microphone or speaker."""

import unittest
from pathlib import Path
import tempfile
from unittest.mock import patch
from physical_audio import exercise


class DeviceReport(unittest.TestCase):
    def setUp(self):
        # Mock successes must never appear as hardware results in verify.sh.
        messages = patch("physical_audio.print")
        messages.start()
        self.addCleanup(messages.stop)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.log = Path(folder.name) / "test.log"
        self.log.write_bytes(b"")
        self.output = b"PCMTEST: explicit stop after 16000 bytes, ms 875\r\n"
        self.input = b"PCMTEST: record done 0 bytes 64000 peak 2048 zero 640 ms 2095\r\n"
        self.actions = []
        sleep = patch("physical_audio.time.sleep")
        sleep.start()
        self.addCleanup(sleep.stop)

    def launch(self, tool, command, timeout):
        self.actions.append(command)
        with self.log.open("ab") as stream:
            stream.write(self.output if command.startswith("play") else self.input)
        return 0

    def test_no_implicit_devices(self):
        exercise(self, self.log, False, False)
        self.assertEqual(self.actions, [])
        exercise(self, self.log, True, False)
        self.assertEqual(self.actions, ["play 500 16000 1"])

    def test_duplex_components(self):
        exercise(self, self.log, True, True)
        self.assertEqual(self.actions, ["play 500 16000 1", "record 2000 16000"])

    def test_silent_and_stale_capture(self):
        self.log.write_bytes(self.input)
        for invalid in (
            b"",
            self.input.replace(b"64000", b"32000"),
            self.input.replace(b"2048", b"0"),
            self.input.replace(b"zero 640", b"zero 31999"),
        ):
            self.input = invalid
            with self.assertRaises(RuntimeError):
                exercise(self, self.log, False, True)

    def test_partial_playback(self):
        self.log.write_bytes(self.output)
        self.output = self.output.replace(b"16000", b"8000")
        with self.assertRaises(RuntimeError):
            exercise(self, self.log, True, False)


if __name__ == "__main__":
    unittest.main()
