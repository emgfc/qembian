"""Check the Cocoa cursor default without requiring a GUI session."""
import unittest
from run import display_option


class Cursor(unittest.TestCase):
    def test_default_on_absolute_x6_display(self):
        self.assertEqual(display_option("nokia-x6-rm559", True, "cocoa"), "cocoa,show-cursor=on")

    def test_explicit_setting_wins(self):
        for setting in ("on", "off"):
            value = f"cocoa,show-cursor={setting}"
            self.assertEqual(display_option("nokia-x6-rm559", True, value), value)

    def test_no_setting_for_other_backends_models_or_headless_use(self):
        self.assertEqual(display_option("nokia-x6-rm559", True, "sdl"), "sdl")
        self.assertEqual(display_option("nokia-5800-rm356", True, "cocoa"), "cocoa")
        self.assertEqual(display_option("nokia-x6-rm559", False, "cocoa"), "none")


if __name__ == "__main__":
    unittest.main()
