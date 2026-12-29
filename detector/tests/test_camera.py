import threading
import time

import numpy as np

from homeguard import camera


class Capture:
    """A camera sending 50 pictures a second, each one numbered."""

    def __init__(self):
        self.n = 0

    def read(self):
        time.sleep(0.02)
        self.n += 1
        return True, np.full((2, 2), self.n)

    def release(self):
        pass


def test_a_stream_gives_the_newest_frame_with_its_arrival_time_at_the_asked_rate(monkeypatch):
    monkeypatch.setattr(camera, "_open", lambda src: Capture())
    stop, ages, numbers = threading.Event(), [], []
    start = time.monotonic()
    for t, frame in camera._stream("rtsp://x", 10, stop):
        ages.append(time.monotonic() - t)
        numbers.append(int(frame[0, 0]))
        time.sleep(0.05)  # the analysis must not lower the rate
        if len(numbers) == 10:
            break
    took = time.monotonic() - start
    stop.set()
    assert 0.8 < took < 1.3
    assert max(ages) < 0.1  # never a frame that waited in a queue
    assert numbers == sorted(set(numbers))


def test_no_frames_ends_when_stopped(monkeypatch):
    monkeypatch.setattr(
        camera, "_open", lambda src: type("Dead", (), {"read": lambda s: (False, None), "release": lambda s: 0})()
    )
    stop = threading.Event()
    threading.Timer(0.2, stop.set).start()
    assert list(camera._stream("rtsp://x", 5, stop)) == []
