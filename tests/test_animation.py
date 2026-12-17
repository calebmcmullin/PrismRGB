import unittest

from prism_rgb.animation import Animation
from prism_rgb.layout import ACTIVE_SLOTS
from prism_rgb.live_rgb import LIVE_HEADER, SLOT_COUNT, solid_frame
from prism_rgb.profiles import Profile


def pixel(frame, slot):
    start = len(LIVE_HEADER) + slot * 3
    return frame[start:start + 3]


class AnimationTests(unittest.TestCase):
    def test_default_static_is_the_verified_encoder(self):
        profile = Profile("#9922DD", 57)
        animation = Animation(profile)
        self.assertIs(animation.frame(0), animation.frame(1))
        self.assertEqual(animation.frame(0), solid_frame(profile.color, profile.brightness))

    def test_breath_and_pulse_are_periodic_with_different_envelopes(self):
        breath = Animation(Profile("#FF0000", 100, effect="breathing", speed=1))
        pulse = Animation(Profile("#FF0000", 100, effect="pulse", speed=1))
        self.assertEqual(pixel(breath.frame(6), 0), bytes((255, 0, 0)))
        self.assertEqual(pixel(pulse.frame(1.44), 0), bytes((255, 0, 0)))
        self.assertLess(pixel(breath.frame(0), 0)[0], 30)
        for animation in (breath, pulse):
            self.assertEqual(animation.frame(0), animation.frame(12))

    def test_speed_and_brightness_for_rainbow(self):
        slow = Animation(Profile(effect="rainbow", speed=1, brightness=50))
        fast = Animation(Profile(effect="rainbow", speed=100, brightness=50))
        self.assertEqual(pixel(fast.frame(0.5), 0), bytes((0, 128, 0)))
        self.assertNotEqual(slow.frame(0.5), fast.frame(0.5))

    def test_wave_moves_across_physical_positions(self):
        wave = Animation(Profile(effect="wave", speed=1))
        first = wave.frame(0)
        self.assertNotEqual(pixel(first, 0), pixel(first, 124))
        self.assertNotEqual(pixel(first, 0), pixel(wave.frame(3), 0))
        self.assertEqual(wave.frame(12), first)

    def test_named_key_slots_use_distinct_override_colors_across_frames(self):
        profile = Profile("#000000", 100, effect="breathing",
                          key_colors=((0, "#FF0000"), (14, "#00FF00"), (124, "#0000FF")))
        animation = Animation(profile)
        for time in (0, 0.3, 12):
            frame = animation.frame(time)
            self.assertEqual(pixel(frame, 0), b"\xff\x00\x00")
            self.assertEqual(pixel(frame, 14), b"\x00\xff\x00")
            self.assertEqual(pixel(frame, 124), b"\x00\x00\xff")
            self.assertEqual(sum(any(pixel(frame, slot)) for slot in range(SLOT_COUNT)), 3)

    def test_off_and_reserved_slots_stay_dark(self):
        off = Animation(Profile(enabled=False, effect="wave", key_colors=((14, "#FFFFFF"),)))
        self.assertEqual(off.frame(5), LIVE_HEADER + bytes(SLOT_COUNT * 3))
        wave = Animation(Profile(effect="wave"))
        self.assertTrue(all(pixel(wave.frame(0), slot) == bytes(3)
                            for slot in set(range(SLOT_COUNT)) - ACTIVE_SLOTS))
