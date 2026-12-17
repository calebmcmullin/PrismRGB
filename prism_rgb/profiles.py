"""Read and atomically save local Prism RGB preview presets."""

from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile


def normalize_color(value):
    if not isinstance(value, str) or not re.fullmatch(r"#?[0-9a-fA-F]{6}", value):
        raise ValueError("Enter a six-digit RGB hex color, such as #8B79FF.")
    return "#" + value.lstrip("#").upper()


@dataclass(frozen=True)
class Profile:
    color: str = "#9B82FF"
    brightness: int = 80
    enabled: bool = True

    def __post_init__(self):
        object.__setattr__(self, "color", normalize_color(self.color))
        if type(self.brightness) is not int or not 0 <= self.brightness <= 100:
            raise ValueError("Brightness must be a whole number from 0 to 100.")
        if type(self.enabled) is not bool:
            raise ValueError("The lighting setting must be on or off.")


def load_profile(path):
    with Path(path).open("rb") as file:
        raw = file.read(8193)
    if len(raw) > 8192:
        raise ValueError("This file is too large to be a Prism RGB preset.")
    values = json.loads(raw)
    if not isinstance(values, dict) or set(values) != {"version", "color", "brightness", "enabled"}:
        raise ValueError("This file is missing the Prism RGB preset fields.")
    version = values.pop("version")
    if type(version) is not int or version != 1:
        raise ValueError("This Prism RGB preset version is unsupported.")
    return Profile(**values)


def save_profile(path, profile):
    path = Path(path)
    temporary_path = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                prefix=".prism-", suffix=".tmp", delete=False) as file:
            temporary_path = Path(file.name)
            json.dump({"version": 1, **asdict(profile)}, file, indent=2)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
