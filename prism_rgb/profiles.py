"""Read and atomically save local Prism RGB presets."""

from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

from prism_rgb.layout import ACTIVE_SLOTS


EFFECTS = (
    ("static", "Static color"),
    ("breathing", "Breathing"),
    ("rainbow", "Rainbow cycling"),
    ("wave", "Rainbow wave"),
    ("pulse", "Color pulse"),
)
_EFFECT_IDS = frozenset(effect for effect, _ in EFFECTS)
_V1_FIELDS = {"version", "color", "brightness", "enabled"}
_V2_FIELDS = _V1_FIELDS | {"effect", "speed", "key_colors"}

def normalize_color(value):
    if not isinstance(value, str) or not re.fullmatch(r"#?[0-9a-fA-F]{6}", value):
        raise ValueError("Enter a six-digit RGB hex color, such as #8B79FF.")
    return "#" + value.lstrip("#").upper()


@dataclass(frozen=True)
class Profile:
    color: str = "#9B82FF"
    brightness: int = 80
    enabled: bool = True
    effect: str = "static"
    speed: int = 50
    key_colors: tuple[tuple[int, str], ...] = ()

    def __post_init__(self):
        object.__setattr__(self, "color", normalize_color(self.color))
        if type(self.brightness) is not int or not 0 <= self.brightness <= 100:
            raise ValueError("Brightness must be a whole number from 0 to 100.")
        if type(self.enabled) is not bool:
            raise ValueError("The lighting setting must be on or off.")
        if not isinstance(self.effect, str) or self.effect not in _EFFECT_IDS:
            raise ValueError("This lighting effect is unsupported.")
        if type(self.speed) is not int or not 1 <= self.speed <= 100:
            raise ValueError("Speed must be a whole number from 1 to 100.")
        if not isinstance(self.key_colors, (list, tuple)) or len(self.key_colors) > len(ACTIVE_SLOTS):
            raise ValueError("Invalid individual key colors.")
        colors = {}
        for entry in self.key_colors:
            if not isinstance(entry, (list, tuple)) or len(entry) != 2:
                raise ValueError("Invalid individual key color.")
            slot, color = entry
            if type(slot) is not int or slot not in ACTIVE_SLOTS or slot in colors:
                raise ValueError("Invalid or repeated K668 key slot.")
            colors[slot] = normalize_color(color)
        object.__setattr__(self, "key_colors", tuple(sorted(colors.items())))


def load_profile(path):
    with Path(path).open("rb") as file:
        raw = file.read(8193)
    if len(raw) > 8192:
        raise ValueError("This file is too large to be a Prism RGB preset.")
    values = json.loads(raw)
    if not isinstance(values, dict) or "version" not in values:
        raise ValueError("This file is missing the Prism RGB preset fields.")
    version = values["version"]
    if type(version) is not int or version not in (1, 2):
        raise ValueError("This Prism RGB preset version is unsupported.")
    if set(values) != (_V1_FIELDS if version == 1 else _V2_FIELDS):
        raise ValueError("This file is missing the Prism RGB preset fields.")
    del values["version"]
    return Profile(**values)


def save_profile(path, profile):
    path = Path(path)
    temporary_path = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                prefix=".prism-", suffix=".tmp", delete=False) as file:
            temporary_path = Path(file.name)
            json.dump({"version": 2, **asdict(profile)}, file, indent=2)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
