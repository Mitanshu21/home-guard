import threading
from dataclasses import replace

from homeguard import service
from homeguard.rules import Zone
from homeguard.settings import Settings
from homeguard.store import CameraConfig


def test_only_a_changed_stream_needs_a_new_connection():
    cam = CameraConfig("c1", "Hall", "rtsp://x", 5, (), any_zones=False)
    zone = Zone("z", "table", "surface", ((0.1, 0.1), (0.2, 0.1), (0.2, 0.2)))
    assert replace(cam, zones=(zone,), any_zones=True, scanned_at=1.0).same_stream(cam)
    assert not replace(cam, source="rtsp://y").same_stream(cam)
    assert not replace(cam, fps=10).same_stream(cam)


def test_a_dead_worker_is_stopped_before_it_is_replaced(monkeypatch):
    """Its stream reader only ends on `stop`: without it every crash leaks a thread that keeps decoding video."""
    made = []

    class Store:
        def __init__(self, *_):
            pass

        def revision(self):
            return 1

        def cameras(self):
            return [CameraConfig("c1", "Hall", "rtsp://x", 5, (), any_zones=False)]

    class DeadWorker:
        last_frame = 0.0

        def __init__(self, cam, *_):
            self.cam, self.stop = cam, threading.Event()
            made.append(self)

        def start(self):
            pass

        def is_alive(self):
            return False

    class Stopping(threading.Event):
        def wait(self, timeout=None):  # one pass of the supervisor loop
            self.set()
            return True

    monkeypatch.setattr(service, "Store", Store)
    monkeypatch.setattr(service, "CameraWorker", DeadWorker)
    monkeypatch.setitem(service.DETECTORS, "onnx", lambda s: None)
    monkeypatch.setattr(service, "make_confirmer", lambda s: None)
    monkeypatch.setattr(service.observability, "serve", lambda *_: None)
    monkeypatch.setattr(service.signal, "signal", lambda *_: None)
    stopping = Stopping()
    monkeypatch.setattr(service, "threading", type("T", (), {"Event": staticmethod(lambda: stopping)}))

    service.serve(Settings(auto_zones=False, child_check=False, cry_alerts=False))  # no models to download

    assert len(made) == 2
    assert made[0].stop.is_set()  # shutdown only stops the replacement, so this came from the restart
