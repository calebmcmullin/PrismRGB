"""Volatile RGB frames for the wired Redragon Trundle K668WBO-RGB."""

import ctypes as ct
from ctypes import wintypes as wt
import time

from keyboard_rgb import HidAttributes, INVALID_HANDLE, WindowsDiscovery, bind
from prism_rgb.device import detect_keyboard
from prism_rgb.layout import ACTIVE_SLOTS
from prism_rgb.profiles import normalize_color


LIVE_HEADER = bytes.fromhex("08 0a 7a 01")
SLOT_COUNT = 126
REPORT_BYTES = len(LIVE_HEADER) + 3 * SLOT_COUNT
FRAME_INTERVAL_SECONDS = 0.13

_UNUSED_SLOTS = frozenset(range(SLOT_COUNT)) - ACTIVE_SLOTS


def encode_frame(slots):
    if not isinstance(slots, bytes) or len(slots) != 3 * SLOT_COUNT:
        raise ValueError("A live frame requires exactly 126 RGB triplets.")
    if any(any(slots[3 * index:3 * index + 3]) for index in _UNUSED_SLOTS):
        raise ValueError("Unused K668 LED slots must stay dark.")
    return LIVE_HEADER + slots


def solid_frame(color, brightness=100, enabled=True):
    if type(brightness) is not int or not 0 <= brightness <= 100:
        raise ValueError("Brightness must be an integer from 0 to 100.")
    if type(enabled) is not bool:
        raise ValueError("Enabled must be a boolean.")
    rgb = bytes.fromhex(normalize_color(color)[1:])
    if not enabled:
        brightness = 0
    scaled = bytes((channel * brightness + 50) // 100 for channel in rgb)
    slots = bytearray(3 * SLOT_COUNT)
    for index in ACTIVE_SLOTS:
        slots[3 * index:3 * index + 3] = scaled
    return encode_frame(bytes(slots))


class LiveKeyboard:
    """Own one checked Col08 handle for a lighting session."""

    def __init__(self, expected_path=None):
        self.discovery = None
        self.handle = None
        self._send = None
        self.expected_path = expected_path

    def __enter__(self):
        detection = detect_keyboard()
        if detection.live_path is None:
            raise OSError(f"{detection.title}. {detection.detail}")
        if self.expected_path is not None and detection.live_path != self.expected_path:
            raise OSError("The keyboard interface changed during connection.")
        self.discovery = WindowsDiscovery()
        handle = self.discovery.open(detection.live_path, 0xC0000000, 3, None, 3, 0, None)
        if handle == INVALID_HANDLE:
            raise ct.WinError(ct.get_last_error())
        self.handle = handle
        try:
            attributes = HidAttributes(size=ct.sizeof(HidAttributes))
            if not self.discovery.get_attributes(handle, ct.byref(attributes)):
                raise ct.WinError(ct.get_last_error())
            if (attributes.vendor_id, attributes.product_id, attributes.version) != (0x258A, 0x0049, 0x0105):
                raise OSError("The device changed during connection.")
            self._send = bind(ct.WinDLL("hid", use_last_error=True), "HidD_SetFeature",
                              ct.c_ubyte, wt.HANDLE, ct.c_void_p, wt.ULONG)
            return self
        except BaseException:
            self.__exit__()
            raise

    def send(self, report):
        if not isinstance(report, bytes) or len(report) != REPORT_BYTES or report[:4] != LIVE_HEADER:
            raise ValueError("Only the verified K668 live report format is accepted.")
        encode_frame(report[4:])
        if self.handle is None:
            raise OSError("The keyboard lighting handle is closed.")
        buffer = (ct.c_ubyte * REPORT_BYTES).from_buffer_copy(report)
        if not self._send(self.handle, buffer, REPORT_BYTES):
            raise ct.WinError(ct.get_last_error())

    def __exit__(self, *_):
        if self.handle is not None:
            self.discovery.close(self.handle)
            self.handle = None


def test_primary_colors():
    """Send three seconds of each color at the measured vendor frame interval."""
    with LiveKeyboard() as keyboard:
        for name, hex_color in (("Red", "#FF0000"), ("Green", "#00FF00"), ("Blue", "#0000FF")):
            print(name, flush=True)
            report = solid_frame(hex_color)
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                keyboard.send(report)
                time.sleep(FRAME_INTERVAL_SECONDS)


if __name__ == "__main__":
    test_primary_colors()
