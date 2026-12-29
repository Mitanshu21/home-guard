from pathlib import Path

import cv2
import numpy as np
import pytest

from homeguard import camera, worker
from homeguard.follow import Follower, same_place, shrink
from homeguard.motion import Motion
from homeguard.pipeline import Pipeline
from homeguard.rules import Detection, Zone
from homeguard.settings import Settings
from homeguard.store import CameraConfig

W, H = 1280, 720
TABLE = np.array([(1000, 550), (1300, 560), (1290, 760), (990, 740)], float)  # in the room, larger than the picture
FPS = 10


def room(seed: int = 1) -> np.ndarray:
    """A wall of random furniture-like shapes, larger than the picture so the camera can pan over it."""
    r = np.random.default_rng(seed)
    img = np.full((1400, 2400, 3), 170, np.uint8)
    for _ in range(500):
        x, y, w, h = int(r.integers(2400)), int(r.integers(1400)), int(r.integers(15, 160)), int(r.integers(15, 160))
        cv2.rectangle(img, (x, y), (x + w, y + h), r.integers(0, 255, 3).tolist(), -1 if r.random() < 0.6 else 3)
    return cv2.GaussianBlur(img, (5, 5), 0)


ROOM = room()
PLAIN = cv2.fillPoly(ROOM.copy(), [np.int32(TABLE)], (235, 235, 235))
THING = room(5)[:200, :300]


def with_thing(x: int, y: int) -> np.ndarray:
    scene = ROOM.copy()
    scene[y : y + 200, x : x + 300] = THING
    return scene


def look(x=500, y=300, angle=0.0, zoom=1.0, scene=ROOM, light=1.0, seed=0) -> np.ndarray:
    m = cv2.getRotationMatrix2D((x + W / 2, y + H / 2), angle, zoom)
    m[:, 2] -= (x, y)
    noise = np.random.default_rng(seed).normal(0, 4, (H, W, 3))
    return np.clip(cv2.warpAffine(scene, m, (W, H)) * light + noise, 0, 255).astype(np.uint8)


def spot(points=TABLE, x=500, y=300, angle=0.0, zoom=1.0) -> tuple:
    """Where points of the room are in such a picture, as fractions."""
    m = cv2.getRotationMatrix2D((x + W / 2, y + H / 2), angle, zoom)
    m[:, 2] -= (x, y)
    return tuple(map(tuple, ((np.c_[points, np.ones(len(points))] @ m.T) / (W, H)).tolist()))


def zone(points=None, id_="z", **kw) -> Zone:
    return Zone(id_, "table", "surface", points or spot(), **kw)


def off(got: Zone, want: tuple) -> float:
    return float(np.abs(np.array(got.points) - np.array(want)).max())


class Run:
    def __init__(self, *zones: Zone, path=None):
        self.f, self.t, self.n = Follower(path), 100.0, 0
        self.f.set_zones(zones or (zone(),))

    def __call__(self, boxes=(), **view) -> Zone:
        self.n, self.t = self.n + 1, self.t + 1 / FPS
        return self.f.step(self.t, look(seed=self.n, **view), boxes)[0]


@pytest.mark.parametrize("scene", [ROOM, PLAIN], ids=["textured", "plain"])
def test_a_zone_stays_on_its_thing_in_every_frame_of_a_moving_camera(scene):
    run = Run()
    worst = 0.0
    for i in range(80):
        view = {"x": int(500 + 300 * np.sin(i / 12)), "y": int(300 + 90 * np.sin(i / 9)), "angle": 8 * np.sin(i / 10)}
        view["zoom"] = 1 + 0.15 * np.sin(i / 15)
        z = run(scene=scene, **view)
        assert not z.lost
        worst = max(worst, off(z, spot(**view)))
    assert worst < 0.015


def test_a_zone_follows_a_thing_that_is_moved_while_the_camera_stands_still():
    run = Run(zone(spot(np.array([(900, 500), (1200, 500), (1200, 700), (900, 700)]))))
    for i in range(50):
        x, y = 900 + 8 * min(i, 30), 500 + 5 * min(i, 30)
        z = run(scene=with_thing(x, y))
        assert off(z, spot(np.array([(x, y), (x + 300, y), (x + 300, y + 200), (x, y + 200)]))) < 0.02 and not z.lost


@pytest.mark.parametrize("scene", [ROOM, PLAIN], ids=["textured", "plain"])
def test_a_zone_never_drifts_under_a_still_camera(scene):
    run = Run()
    assert max(off(run(scene=scene), spot()) for _ in range(150)) < 0.004
    assert run.f.settled(run.t) == {}


@pytest.mark.parametrize("sway", [0, 60], ids=["still", "swaying"])
@pytest.mark.parametrize("boxed", [True, False], ids=["pet", "adult"])  # adults get no box from the detector
def test_someone_walking_past_does_not_carry_the_zone_away(boxed, sway):
    run, body = Run(), room(7)[:640, :430]
    for i in range(75):
        scene, at, cam = ROOM.copy(), 300 + 30 * i, int(500 + sway * np.sin(i / 3))
        scene[380:1020, at : at + 430] = body[:, : max(0, 2400 - at)]
        box = ((at - cam) / W, 80 / H, (at + 430 - cam) / W, 1.0)
        z = run([box] if boxed else [], scene=scene, x=cam)
        if boxed:
            assert off(z, spot(x=cam)) < 0.012 and not z.lost
        if at > 1500:  # gone past the table
            assert off(z, spot(x=cam)) < 0.012 and not z.lost


def test_a_patterned_shirt_does_not_pass_for_the_room():
    dull = cv2.convertScaleAbs(ROOM, alpha=0.25, beta=110)
    run, shirt = Run(), cv2.resize(room(7)[:900, :600], (440, 660))
    for i in range(75):
        scene, at, cam = dull.copy(), 500 + 20 * i, int(500 + 40 * np.sin(i / 4))
        scene[360:1020, at : at + 440] = shirt[:, : max(0, 2400 - at)]
        z = run(scene=scene, x=cam)
        assert z.lost or off(z, spot(x=cam)) < 0.02  # in front of the table it may be lost, never wrong
    assert not z.lost and off(z, spot(x=cam)) < 0.012


def test_a_thing_with_few_details_is_followed_by_its_outline():
    def at(x):
        return np.array([(x, 520), (x + 260, 540), (x + 250, 720), (x - 10, 700)], float)

    dull = cv2.convertScaleAbs(ROOM, alpha=0.3, beta=120)
    run = Run(zone(spot(at(900))))
    for i in range(60):  # a closed laptop pushed across a bed while the camera sways
        x, cam = 900 + 8 * min(max(i - 10, 0), 30), int(500 + 40 * np.sin(i / 5))
        z = run(scene=cv2.fillPoly(dull.copy(), [np.int32(at(x))], (45, 40, 40)), x=cam)
        assert not z.lost and off(z, spot(at(x), x=cam)) < 0.02


def test_a_pet_crossing_a_plain_sofa_does_not_push_its_zone():
    sofa = ((0.1, 0.45), (0.5, 0.45), (0.5, 0.9), (0.1, 0.9))  # few details: its zone goes by the outline
    clip = Path(__file__).parents[2] / "samples" / "demo-room.mp4"
    f = Follower()
    f.set_zones((zone(sofa),))
    empty = None
    for t, frame in camera.frames(str(clip), FPS, live=False):
        small = shrink(frame)
        empty = small if empty is None else empty
        # the dog is the only thing that differs from the empty room of the first picture
        changed = cv2.erode((cv2.absdiff(small, empty) > 25).astype(np.uint8), np.ones((3, 3), np.uint8))
        x, y, w, h = cv2.boundingRect(changed)
        box = (x / 640, y / 360, (x + w) / 640, (y + h) / 360)
        assert off(f.step(t, frame, [box] if w else [])[0], sofa) < 0.004


def test_a_zone_leaves_the_picture_and_comes_back_with_its_thing():
    run = Run()
    path = [*range(500, 1500, 40), *range(1500, 500, -40)]
    for x in path:
        z = run(x=min(x, 1100))
    for _ in range(6):
        z = run()
    assert not z.lost and off(z, spot()) < 0.006


def test_a_jump_to_another_view_is_lost_at_once_and_found_again_wherever_it_is():
    run = Run()
    run()
    for _ in range(12):
        z = run(scene=room(99))
    assert z.lost and off(z, spot()) < 0.01  # stays where it was last seen, and still alerts there
    assert run.f.lost(run.t, 1.0) == ["table"] and run.f.lost(run.t, 10.0) == []
    back = {"x": 640, "y": 250, "angle": 15.0}
    z = run(**back)
    assert not z.lost and off(z, spot(**back)) < 0.01 and run.f.lost(run.t, 0) == []


def test_blackout_and_a_light_switch():
    run = Run()
    run()
    z = run(light=0.0)
    assert z.lost and off(z, spot()) < 0.01
    assert not run().lost
    z = run(light=0.45)  # most of the light goes off: the same view, only darker
    assert not z.lost and off(z, spot()) < 0.01


def test_same_place_knows_a_change_of_light_from_a_change_of_view():
    a = shrink(look())
    assert same_place(a, 255 - shrink(look(light=0.6)))  # night vision can turn dark things bright
    assert not same_place(a, shrink(look(x=530))) and not same_place(a, shrink(look(scene=room(3))))


def test_a_dark_start_waits_for_light_without_calling_the_zone_lost():
    run = Run()
    assert not any(run(light=0.0).lost for _ in range(10))
    for _ in range(6):
        run()
    for i in range(20):
        z = run(x=500 + 10 * i)
    assert off(z, spot(x=690)) < 0.01


def test_a_restart_finds_zones_that_moved_meanwhile(tmp_path):
    path = tmp_path / "view" / "c.npz"
    Run(path=path)()
    z = Run(path=path)(x=700, angle=5)
    assert not z.lost and off(z, spot(x=700, angle=5)) < 0.01
    path.write_bytes(b"damaged")
    assert off(Run(path=path)(), spot()) < 0.001


def test_a_zone_drawn_on_an_older_picture_lands_on_its_thing():
    run = Run()
    run.f.add_still(1000, look())
    run(x=500)
    for i in range(30):
        run(x=500 + 10 * i)
    run.f.set_zones((zone(id_="new", drawn_at=1000.0),))  # drawn on the still while the camera moved on
    z = run(x=790)
    assert not z.lost and off(z, spot(x=790)) < 0.01


def test_a_settled_zone_is_stored_once_and_keeps_being_followed():
    run = Run()
    for i in range(20):
        run(x=500 + 10 * i)
        assert run.f.settled(run.t) == {}  # not while it moves
    for _ in range(25):
        run(x=690)
    ((id_, (before, now)),) = run.f.settled(run.t).items()
    assert id_ == "z" and before == spot() and off(zone(now), spot(x=690)) < 0.01
    run.f.stored({"z": now})
    assert run.f.settled(run.t) == {}
    run.f.set_zones((zone(now),))  # comes back from the database a moment later, when the camera moved on
    assert off(run(x=700), spot(x=700)) < 0.01
    edited = spot(TABLE + 60, x=700)
    run.f.set_zones((zone(edited),))
    assert off(run(x=700), edited) < 0.004  # the user's edit wins


def test_only_movement_beyond_the_cameras_own_counts_as_motion():
    pet = Detection("pet", spot(TABLE)[0] + spot(TABLE)[2])
    for follower, still in ((None, False), (Follower(), True)):
        pipe = Pipeline((zone(),), lambda f: [pet], follower=follower)
        if follower:
            follower.set_zones(pipe.zones)
        seen = []
        for i in range(12):
            pipe.step(i / 10, look(x=500 + 12 * i, seed=i))
            seen.append(pipe.motion(pet.box))
        assert (max(seen[2:]) < 0.02) == still
    motion, scene = Motion(), ROOM.copy()
    motion.update(look())
    cv2.rectangle(scene, (1050, 600), (1200, 700), (0, 0, 0), -1)
    shift = np.array([[1, 0, -20 / W], [0, 1, 0], [0, 0, 1]])
    motion.update(look(x=520, scene=scene), shift)
    assert motion(pet.box) > 0.1  # real movement still counts


def test_alerts_use_the_zone_where_it_is_now(monkeypatch, tmp_path):
    """The camera pans; the pet stands on the table's new place, which the drawn zone no longer covers."""
    fired = {}
    for follow in (True, False):
        events, sent, moved, changed = [], [], [], []

        class FakeStore:
            def publish_detections(self, *args):
                sent.append(args[4])  # noqa: B023

            def move_zones(self, camera_id, places):
                moved.append(places)  # noqa: B023
                return {k: new for k, (_, new) in places.items()}

            def set_view_changed(self, camera_id, lost):
                changed.append(lost)  # noqa: B023

        class Pool:
            def submit(self, fn, *args):
                if fn.__name__ == "_record":
                    events.append(args[0])  # noqa: B023

        xs = [500 + 15 * min(i, 30) for i in range(70)]
        frames = [(100 + i / FPS, look(x=x, seed=i)) for i, x in enumerate(xs)]
        monkeypatch.setattr(worker.camera, "frames", lambda *_a, f=frames, **_k: iter(f))
        (x1, y1), (x2, y2) = spot(x=950)[0], spot(x=950)[2]
        pet = Detection("pet", (x1, y1 - 0.1, x2, (y1 + y2) / 2))
        cam = CameraConfig("c1", "Hall", "rtsp://x", FPS, (zone(),), off=(zone(id_="off"),))
        s = Settings(media_dir=tmp_path / str(follow), follow_view=follow)
        worker.CameraWorker(cam, s, FakeStore(), lambda f, p=pet: [p], None, Pool()).run()  # type: ignore[arg-type]
        fired[follow] = len(events)
        assert [z.id for z in sent[-1]] == ["z"]  # switched-off zones are followed, not used
        if follow:
            assert off(sent[-1][0], spot(x=950)) < 0.01
            assert len(moved) == 1 and set(moved[0]) == {"z", "off"} and changed == [False]
    assert fired == {True: 1, False: 0}
