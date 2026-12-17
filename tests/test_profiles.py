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

    def test_legacy_profile_loads_with_default_effect_and_no_key_overrides(self):
        self.path.write_text('{"version":1,"color":"#112233","brightness":49,"enabled":true}',
                             encoding="utf-8")
        self.assertEqual(load_profile(self.path), Profile("#112233", 49))

    def test_persist_animation_speed_and_all_key_overrides(self):
        from prism_rgb.layout import ACTIVE_SLOTS

        keys = tuple((slot, "#123456") for slot in sorted(ACTIVE_SLOTS, reverse=True))
        profile = Profile("#00AAFF", 40, True, "wave", 76, keys)
        save_profile(self.path, profile)
        self.assertEqual(load_profile(self.path), profile)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["version"], 2)

    def test_reject_unknown_effect_or_invalid_key_slots(self):
        for values in ({"effect": "unknown"}, {"speed": 0}, {"key_colors": ((6, "#FFFFFF"),)},
                       {"key_colors": ((0, "#FF0000"), (0, "#00FF00"))}):
            with self.subTest(values=values), self.assertRaises(ValueError):
                Profile(**values)
