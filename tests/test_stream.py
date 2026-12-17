from contextlib import contextmanager
from threading import Event
import unittest

from prism_rgb.live_rgb import solid_frame
from prism_rgb.profiles import Profile
from prism_rgb.stream import stream_lighting


class ScriptedStop(Event):
    def __init__(self, advance):
        super().__init__()
        self.advance = advance
        self.waits = 0

    def wait(self, timeout=None):
        self.waits += 1
        if self.waits > 20:
            raise AssertionError("The lighting session failed to stop.")
        self.advance(timeout)
        return self.is_set()


class StreamTests(unittest.TestCase):
    def test_reopens_after_write_failure_and_uses_current_profile(self):
        path = "first"
        profile = Profile("#FF0000", 100)
        reports, events, closed = [], [], []

        @contextmanager
        def connect(candidate):
            class Keyboard:
                def send(self, report):
                    if candidate == "first" and reports:
                        raise OSError("device removed")
                    reports.append((candidate, report))
            try:
                yield Keyboard()
            finally:
                closed.append(candidate)

        def advance(timeout):
            nonlocal path, profile
            if timeout == 1:
                path = None
            elif path is None:
                path = "reconnected"
                profile = Profile("#00FF00", 65)
            elif path == "reconnected":
                stop.set()

        stop = ScriptedStop(advance)
        stream_lighting(stop, lambda: path, lambda: profile,
                        lambda state, detail: events.append((state, detail)), connect=connect)
        self.assertEqual(closed, ["first", "reconnected"])
        self.assertEqual(reports, [("first", solid_frame("#FF0000")),
                                   ("reconnected", solid_frame("#00FF00", 65))])
        self.assertIn(("waiting", "device removed"), events)
        self.assertEqual([state for state, _ in events].count("active"), 2)

    def test_release_while_disconnected_prevents_reconnect(self):
        path = None
        attempts = []

        def advance(_):
            nonlocal path
            stop.set()
            path = "device reappeared"

        stop = ScriptedStop(advance)
        stream_lighting(stop, lambda: path, Profile, lambda *_: None, connect=attempts.append)
        self.assertEqual(attempts, [])

    def test_same_path_can_reopen_after_transient_error(self):
        attempts = 0

        @contextmanager
        def connect(path):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise OSError("not ready")

            class Keyboard:
                def send(self, report):
                    stop.set()

            yield Keyboard()

        stop = ScriptedStop(lambda _: None)
        stream_lighting(stop, lambda: "same", Profile, lambda *_: None, connect=connect)
        self.assertEqual(attempts, 2)
