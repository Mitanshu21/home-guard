import time
from dataclasses import replace

import numpy as np
import pytest

from homeguard import worker
from homeguard.rules import Detection, Zone
from homeguard.settings import Settings
from homeguard.store import CameraConfig

FRAME = np.zeros((90, 160, 3), np.uint8)


class Pool:
    def __init__(self):
        self.scanned_at: list[float] = []

    def submit(self, fn, *args):
        if fn.__name__ == "_scan":
            self.scanned_at.append(self.t)


@pytest.mark.parametrize(
    ("pet_until", "expected"),
    [(0.0, 100.0), (5.0, 105.0), (1000.0, 160.0)],  # empty room at once, after the pet leaves, or after 60 s anyway
)
def test_zone_scan_waits_for_a_frame_without_pets_or_people(monkeypatch, tmp_path, pet_until, expected):
    pool, times = Pool(), [100.0 + i for i in range(70)]  # a live stream's clock, not seconds since start

    def frames(*_args, **_kwargs):
        for t in times:
            pool.t = t
            yield t, FRAME

    monkeypatch.setattr(worker.camera, "frames", frames)
    detector = lambda frame: [Detection("pet", (0.4, 0.4, 0.6, 0.9))] if pool.t < 100.0 + pet_until else []  # noqa: E731
    cam = CameraConfig("c1", "Hall", "rtsp://x", 5, (), any_zones=False)
    w = worker.CameraWorker(cam, Settings(media_dir=tmp_path), None, detector, None, pool, scanner=lambda f: [])  # type: ignore[arg-type]
    w.run()
    assert pool.scanned_at == [expected]


def test_ai_view_gets_every_frame_and_the_zone_picture_one_a_second(monkeypatch, tmp_path):
    big = np.zeros((1080, 1920, 3), np.uint8)
    monkeypatch.setattr(worker.camera, "frames", lambda *_a, **_k: ((100 + i / 5, big) for i in range(10)))
    written = []
    monkeypatch.setattr(worker.media, "write_jpeg", lambda path, img, *_: written.append((path.name, img.shape)) or 0.0)
    cam = CameraConfig("c1", "Hall", "rtsp://x", 5, (), any_zones=True)
    worker.CameraWorker(cam, Settings(media_dir=tmp_path), None, lambda f: [], None, Pool()).run()  # type: ignore[arg-type]
    assert written.count(("c1.jpg", (720, 1280, 3))) == 10  # 2 s at 5 fps, shrunk for the browser
    assert written.count(("c1.raw.jpg", big.shape)) == 2


def test_edited_zones_apply_without_reconnecting(monkeypatch, tmp_path):
    zone = Zone("z", "stairs", "danger", ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)), dwell=0.0)
    cam = CameraConfig("c1", "Hall", "rtsp://x", 5, (), any_zones=True)
    recorded: list[float] = []

    class Now:
        def submit(self, fn, *args):
            if fn.__name__ == "_record":
                recorded.append(clock[0])

    clock = [0.0]

    def frames(*_a, **_k):
        for i in range(6):
            if i == 3:  # the supervisor hands over the new zone while the stream runs
                w.cam = replace(cam, zones=(zone,))
            clock[0] = float(i)
            yield 100.0 + i, FRAME

    monkeypatch.setattr(worker.camera, "frames", frames)
    pet = lambda f: [Detection("pet", (0.4, 0.4, 0.6, 0.9))]  # noqa: E731
    w = worker.CameraWorker(cam, Settings(media_dir=tmp_path), None, pet, None, Now())  # type: ignore[arg-type]
    w.run()
    assert recorded == [3.0]


def test_every_frame_sends_its_boxes_to_the_dashboard(monkeypatch, tmp_path):
    monkeypatch.setattr(worker.camera, "frames", lambda *_a, **_k: ((time.monotonic() - 0.3, FRAME) for _ in range(3)))
    sent = []

    class FakeStore:
        def publish_detections(self, *args):
            sent.append(args)
            raise ConnectionError  # must not stop the camera

    cam = CameraConfig("c1", "Hall", "rtsp://x", 5, ())
    pet = Detection("pet", (0.4, 0.4, 0.6, 0.9))
    worker.CameraWorker(cam, Settings(media_dir=tmp_path), FakeStore(), lambda f: [pet], None, Pool()).run()  # type: ignore[arg-type]
    assert len(sent) == 3
    assert sent[0][0] == "c1" and 0.3 <= sent[0][1] < 0.5 and sent[0][2] == [pet]
