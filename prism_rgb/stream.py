"""Run one user-owned lighting session across device disconnects."""

from time import monotonic

from prism_rgb.animation import Animation
from prism_rgb.live_rgb import FRAME_INTERVAL_SECONDS, LiveKeyboard


def stream_lighting(stop, current_path, current_profile, status, *, connect=LiveKeyboard,
                    clock=monotonic):
    start = clock()
    profile = None
    while not stop.is_set():
        path = current_path()
        if path is None:
            status("waiting", "")
            stop.wait(0.5)
            continue
        try:
            with connect(path) as keyboard:
                streaming = False
                while not stop.is_set() and path == current_path():
                    settings = current_profile()
                    if settings != profile:
                        profile = settings
                        animation = Animation(profile)
                    keyboard.send(animation.frame(clock() - start))
                    if not streaming:
                        status("active", "")
                        streaming = True
                    stop.wait(FRAME_INTERVAL_SECONDS)
            if not stop.is_set():
                status("waiting", "")
        except OSError as error:
            if not stop.is_set():
                status("waiting", str(error))
                stop.wait(1)
