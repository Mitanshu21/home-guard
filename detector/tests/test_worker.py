import numpy as np
import pytest

from homeguard import worker
from homeguard.rules import Detection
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
