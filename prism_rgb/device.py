"""Identify the observed HID signature using collection metadata."""

from collections import defaultdict
from dataclasses import dataclass
import re

from keyboard_rgb import WindowsDiscovery


_COLLECTION_PATH = re.compile(
    r"^\\\\[?.]\\hid#vid_258a&pid_0049&mi_01&col([0-9a-f]{2})#([^#]+)&[0-9a-f]{4}#",
    re.IGNORECASE,
)
_FEATURE_REPORTS = {5: 6, 6: 1032, 8: 382}


@dataclass(frozen=True)
class Detection:
    state: str
    title: str
    detail: str
    live_path: str | None = None


def identify(collections):
    if not collections:
        return Detection("absent", "Keyboard disconnected", "Connect the keyboard by USB.")
    groups = defaultdict(list)
    for entry in collections:
        match = _COLLECTION_PATH.match(entry["path"])
        if match:
            groups[match[2].casefold()].append((int(match[1], 16), entry))
    if len(groups) > 1:
        return Detection("ambiguous", "Multiple matching keyboards", "Connect one 258A:0049 device at a time.")
    for group in groups.values():
        features = {
            number: entry for number, entry in group if number in _FEATURE_REPORTS
        }
        if len(features) == len(_FEATURE_REPORTS) and all(
            _matches_collection(features[number], number, size)
            for number, size in _FEATURE_REPORTS.items()
        ):
            return Detection("detected", "BY Tech Gaming Keyboard", "258A:0049 · Revision 1.05",
                             features[8]["path"])
    if any("error" in entry for entry in collections):
        return Detection("unreadable", "Keyboard metadata unavailable",
                         "Reconnect the keyboard or refresh detection.")
    return Detection("unsupported", "Unrecognized keyboard revision",
                     "The connected 258A:0049 device has different HID metadata.")


def _matches_collection(entry, number, size):
    feature = entry.get("reports", {}).get("feature", {})
    return (
        entry.get("vid") == "258a"
        and entry.get("pid") == "0049"
        and entry.get("revision") == "0105"
        and entry.get("manufacturer") == "BY Tech"
        and entry.get("product") == "Gaming Keyboard"
        and entry.get("usage_page") == "ff00"
        and entry.get("usage") == "0001"
        and feature.get("ids") == [number]
        and feature.get("max_windows_bytes") == size
    )


def detect_keyboard():
    return identify(list(WindowsDiscovery().collections()))
