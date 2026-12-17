import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from prism_rgb.profiles import Profile, load_profile, save_profile


class ProfileTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "desk.json"

    def test_normalizes_and_round_trips_rgb(self):
        profile = Profile("90baf0", 25, False)
        save_profile(self.path, profile)
        self.assertEqual(load_profile(self.path), Profile("#90BAF0", 25, False))

    def test_replaces_previous_file_without_leaving_temporary_files(self):
        save_profile(self.path, Profile())
        save_profile(self.path, Profile("#000000", 0, False))
        self.assertEqual(load_profile(self.path), Profile("#000000", 0, False))
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_rejects_invalid_color_and_settings(self):
        for args in (("#ABC", 40, True), ("#FF0000", 101, True),
                     ("#FF0000", True, True), ("#FFFFFF", 10, 1)):
            with self.subTest(settings=args), self.assertRaises(ValueError):
                Profile(*args)

    def test_rejects_invalid_file_schema(self):
        files = (
            {"version": 2, "color": "#00FF00", "brightness": 32, "enabled": True},
            {"version": True, "color": "#00FF00", "brightness": 32, "enabled": True},
            {"version": 1, "color": "#00FF00"},
        )
        for settings in files:
            with self.subTest(file=settings), self.assertRaises(ValueError):
                self.path.write_text(json.dumps(settings), encoding="utf-8")
                load_profile(self.path)

    def test_rejects_oversized_profile(self):
        self.path.write_bytes(b" " * 8193)
        with self.assertRaisesRegex(ValueError, "too large"):
            load_profile(self.path)
