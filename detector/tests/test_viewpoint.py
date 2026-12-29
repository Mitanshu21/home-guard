import cv2
import numpy as np
import pytest

from homeguard import worker
from homeguard.rules import Zone
from homeguard.settings import Settings
from homeguard.store import CameraConfig
from homeguard.viewpoint import LOST_CHECKS, Viewpoint, shift

TABLE = ((0.45, 0.4), (0.65, 0.4), (0.65, 0.6), (0.45, 0.6))
W, H = 1280, 720


def room(seed: int = 1) -> np.ndarray:
    """A wall of random furniture-like shapes, larger than the picture so the camera can pan over it."""
    r = np.random.default_rng(seed)
    img = np.full((1400, 2400, 3), 170, np.uint8)
    for _ in range(500):
        x, y, w, h = int(r.integers(2400)), int(r.integers(1400)), int(r.integers(15, 160)), int(r.integers(15, 160))
        cv2.rectangle(img, (x, y), (x + w, y + h), r.integers(0, 255, 3).tolist(), -1 if r.random() < 0.6 else 3)
    return cv2.GaussianBlur(img, (5, 5), 0)


ROOM = room()


def look(x: int = 500, y: int = 300, angle: float = 0, zoom: float = 1, scene: np.ndarray = ROOM) -> np.ndarray:
    m = cv2.getRotationMatrix2D((x + W / 2, y + H / 2), angle, zoom)
    m[:, 2] -= (x, y)
    noise = np.random.default_rng(x + y).normal(0, 4, (H, W, 3))
    return np.clip(cv2.warpAffine(scene, m, (W, H)) + noise, 0, 255).astype(np.uint8)


def viewpoint(tmp_path, zones=None) -> Viewpoint:
    v = Viewpoint(tmp_path, "c1", zones or {"z": TABLE})
    if v._ref is None:
        assert v.check(look()) == "ok"  # the first picture becomes the reference
    return v


@pytest.mark.parametrize(
    ("view", "dx", "dy"),
    [({"x": 700}, -200 / W, 0), ({"x": 380, "y": 390}, 120 / W, -90 / H), ({"x": 1000}, -500 / W, 0)],
)
def test_zones_follow_a_panned_camera(tmp_path, view, dx, dy):
    v = viewpoint(tmp_path)
    assert v.check(look(**view)) is None  # it may still be moving
    m = v.check(look(**view))
    assert isinstance(m, np.ndarray)
    assert np.allclose(shift(m, TABLE), np.array(TABLE) + (dx, dy), atol=0.006)


def test_zones_follow_a_tilt_and_zoom(tmp_path):
    v = viewpoint(tmp_path)
    view = look(angle=12, zoom=1.15)
    v.check(view)
    m = v.check(view)
    a = cv2.getRotationMatrix2D((W / 2, H / 2), 12, 1.15)
    want = (np.c_[np.array(TABLE) * (W, H), np.ones(4)] @ a.T) / (W, H)
    assert isinstance(m, np.ndarray) and np.allclose(shift(m, TABLE), want, atol=0.008)


def test_nothing_moves_while_the_camera_is_still_moving(tmp_path):
    v = viewpoint(tmp_path)
    assert [v.check(look(x=500 + 60 * i)) for i in range(1, 6)] == [None] * 5


@pytest.mark.parametrize("change", ["person", "light", "nudge"])
def test_a_still_camera_keeps_its_zones(tmp_path, change):
    v = viewpoint(tmp_path)
    for i in range(6):
        view = look(x=505) if change == "nudge" else look()
        if change == "light":
            view = cv2.convertScaleAbs(view, alpha=0.55, beta=10)
        if change == "person":  # a textured body, a third of the picture, walking through and standing still
            x = min(100 + 200 * i, 700)
            view[60:720, x : x + 430] = room(7)[60:720, 100:530]
        assert v.check(view) == "ok"


def test_another_view_is_reported_and_clears_when_the_camera_is_put_back(tmp_path):
    v, other = viewpoint(tmp_path), look(scene=room(99))
    assert [v.check(other) for _ in range(LOST_CHECKS)] == [None] * (LOST_CHECKS - 1) + ["lost"]
    assert v.check(look()) == "ok"


def test_a_dark_picture_is_no_reference(tmp_path):
    v = Viewpoint(tmp_path, "c1", {"z": TABLE})
    assert v.check(np.zeros((H, W, 3), np.uint8)) is None
    assert not list(tmp_path.iterdir())


def test_a_move_while_the_detector_was_off_is_noticed(tmp_path):
    viewpoint(tmp_path)
    v = Viewpoint(tmp_path, "c1", {"z": TABLE})  # restarted: the reference comes from disk
    v.check(look(x=700))
    assert isinstance(v.check(look(x=700)), np.ndarray)


def test_worker_moves_the_zones_once_and_reports_a_lost_view(monkeypatch, tmp_path):
    calls = []

    class FakeStore:
        def move_zones(self, camera_id, move):
            calls.append(("move", move(TABLE)))
            return {"z": calls[-1][1]}

        def set_view_changed(self, camera_id, changed):
            calls.append(("lost", changed))

    def run(zone, views):
        monkeypatch.setattr(worker.camera, "frames", lambda *_a, **_k: ((100.0 + i, f) for i, f in enumerate(views)))
        cam = CameraConfig("c1", "Hall", "rtsp://x", 5, (Zone("z", "table", "surface", zone),))
        worker.CameraWorker(cam, Settings(media_dir=tmp_path), FakeStore(), lambda f: [], None, None).run()  # type: ignore[arg-type]

    panned = look(x=700)
    run(TABLE, [look()] + [panned] * 5)
    assert [c[0] for c in calls] == ["lost", "move"] and calls[0] == ("lost", False)
    moved = calls[1][1]
    assert np.allclose(moved, np.array(TABLE) - (200 / W, 0), atol=0.006)

    calls.clear()  # restarted with the moved zones: this view is now the right one, until the camera shows another
    run(moved, [panned] * 3 + [look(scene=room(99))] * (LOST_CHECKS + 3) + [panned])
    assert calls == [("lost", False), ("lost", True), ("lost", False)]
    assert len(list((tmp_path / "view").iterdir())) == 1
