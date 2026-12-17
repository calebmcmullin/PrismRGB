"""Render software effects into the verified K668 live report."""

from colorsys import hsv_to_rgb
from math import cos, tau

from prism_rgb.layout import KEYS, LAYOUT_WIDTH
from prism_rgb.live_rgb import SLOT_COUNT, encode_frame, solid_frame


def _scale(rgb, brightness):
    return bytes((channel * brightness + 50) // 100 for channel in rgb)


def _rainbow(phase, brightness):
    return bytes(round(channel * 255 * brightness / 100)
                 for channel in hsv_to_rgb(phase % 1.0, 1.0, 1.0))


class Animation:
    def __init__(self, profile):
        self.profile = profile
        self.animated = profile.enabled and profile.brightness > 0 and profile.effect != "static"
        self.static_report = None
        self.rgb = bytes.fromhex(profile.color[1:])
        self.overrides = {slot: _scale(bytes.fromhex(color[1:]), profile.brightness)
                          for slot, color in profile.key_colors}
        if not self.animated:
            base = solid_frame(profile.color, profile.brightness, profile.enabled)
            if profile.enabled and self.overrides:
                slots = bytearray(base[4:])
                for slot, color in self.overrides.items():
                    slots[3 * slot:3 * slot + 3] = color
                base = encode_frame(bytes(slots))
            self.static_report = base

    def frame(self, elapsed):
        if not self.animated:
            return self.static_report
        profile = self.profile
        # Speed 1 is one cycle per 12 seconds. Speed 100 takes 1.5 seconds.
        period = 12 - (profile.speed - 1) * 10.5 / 99
        phase = (elapsed / period) % 1.0
        uniform = None
        if profile.effect == "breathing":
            envelope = 0.1 + 0.9 * (1 - cos(tau * phase)) / 2
            uniform = _scale(self.rgb, round(profile.brightness * envelope))
        elif profile.effect == "pulse":
            envelope = phase / 0.12 if phase < 0.12 else ((1 - phase) / 0.88) ** 2
            uniform = _scale(self.rgb, round(profile.brightness * envelope))
        elif profile.effect == "rainbow":
            uniform = _rainbow(phase, profile.brightness)

        slots = bytearray(3 * SLOT_COUNT)
        for key in KEYS:
            color = self.overrides.get(key.slot, uniform)
            if color is None:
                color = _rainbow(key.center_x / LAYOUT_WIDTH - phase, profile.brightness)
            slots[3 * key.slot:3 * key.slot + 3] = color
        return encode_frame(bytes(slots))
