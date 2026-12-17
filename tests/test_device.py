from copy import deepcopy
import json
from pathlib import Path
import unittest

from prism_rgb.device import identify


class DeviceDetectionTests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / "hardware-discovery.json"
        capture = json.loads(path.read_text(encoding="utf-8"))
        self.collections = capture["collections"]
        # HID attributes were added to live discovery after this snapshot.
        # Read the revision from the USB descriptor recorded in the same capture.
        descriptor = bytes.fromhex(capture["usb"]["device_descriptor_hex"])
        revision = int.from_bytes(descriptor[12:14], "little")
        for collection in self.collections:
            collection.update(vid=capture["vid"], pid=capture["pid"], revision=f"{revision:04x}")

    def test_detect_disconnect_and_reconnect(self):
        self.assertEqual(identify(self.collections).state, "detected")
        self.assertEqual(identify([]).state, "absent")
        self.assertEqual(identify(self.collections).state, "detected")

    def test_shared_usb_id_with_different_revision(self):
        for collection in self.collections:
            collection["revision"] = "0101"
        self.assertEqual(identify(self.collections).state, "unsupported")

    def test_mismatch_in_report_length(self):
        collection = next(c for c in self.collections if "&Col06" in c["path"])
        collection["reports"]["feature"]["max_windows_bytes"] = 65
        self.assertEqual(identify(self.collections).state, "unsupported")

    def test_partial_metadata_does_not_match(self):
        collection = next(c for c in self.collections if "&Col05" in c["path"])
        collection.pop("reports")
        collection["error"] = "Device removed"
        self.assertEqual(identify(self.collections).state, "unreadable")

    def test_two_devices_are_ambiguous(self):
        second = deepcopy(self.collections)
        for collection in second:
            collection["path"] = collection["path"].replace("1d6942aa", "99112233")
        self.assertEqual(identify(self.collections + second).state, "ambiguous")
