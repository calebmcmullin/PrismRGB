import hashlib
import json
from pathlib import Path
import unittest

from prism_rgb.live_rgb import LIVE_HEADER, REPORT_BYTES, encode_frame, solid_frame


class LiveFrameTests(unittest.TestCase):
    def test_reproduce_captured_vendor_frames(self):
        path = Path(__file__).with_name("fixtures") / "k668-live-frames.json"
        for fixture in json.loads(path.read_text(encoding="utf-8"))["frames"]:
            with self.subTest(utc=fixture["utc"]):
                captured = bytes.fromhex(fixture["hex"])
                self.assertEqual(len(captured), REPORT_BYTES)
                self.assertEqual(hashlib.sha256(captured).hexdigest(), fixture["sha256"])
                self.assertEqual(encode_frame(captured[4:]), captured)

    def test_static_primary_colors_use_all_108_led_slots(self):
        for color, rgb in (("#FF0000", b"\xff\x00\x00"), ("#00FF00", b"\x00\xff\x00"),
                           ("#0000FF", b"\x00\x00\xff")):
            with self.subTest(color=color):
                frame = solid_frame(color)
                pixels = [frame[i:i + 3] for i in range(4, len(frame), 3)]
                self.assertEqual(frame[:4], LIVE_HEADER)
                self.assertEqual(pixels.count(rgb), 108)
                self.assertEqual(pixels.count(bytes(3)), 18)

    def test_brightness_and_blackout(self):
        self.assertEqual(solid_frame("#FF0000", 50)[4:7], b"\x80\x00\x00")
        self.assertEqual(solid_frame("#FFFFFF", enabled=False), LIVE_HEADER + bytes(378))

    def test_rejects_invalid_frame_payload(self):
        with self.assertRaises(ValueError):
            encode_frame(bytes(377))
        invalid = bytearray(378)
        invalid[6 * 3] = 1
        with self.assertRaises(ValueError):
            encode_frame(bytes(invalid))
