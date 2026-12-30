import shutil
import subprocess
import threading
import time

import numpy as np
import pytest

from homeguard import media, sound, worker
from homeguard.pipeline import Pipeline
from homeguard.rules import Detection
from homeguard.settings import Settings
from homeguard.sound import HOP, RATE, Ears, Listener
from homeguard.store import CameraConfig

FRAME = np.zeros((90, 160, 3), np.uint8)
CHILD, ADULT = Detection("baby", (0.4, 0.4, 0.6, 0.9)), Detection("person", (0.0, 0.0, 0.3, 0.3))
ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")


def hear(ears: Ears, levels: list[int]) -> None:
    for level in levels:
        ears.hear(np.full(HOP, level, np.int16))


def test_crying_needs_most_of_the_last_seconds():
    ears = Ears(lambda s: s[-1] / 10, 0.2)
    hear(ears, [0] * 10 + [9] * 4)
    assert ears.crying() is None  # a yelp
    hear(ears, [0, 9])
    assert ears.crying() == pytest.approx(0.9)
    hear(ears, [0] * 10)
    assert ears.crying() is None


def test_keeps_only_the_latest_sound():
    ears = Ears(lambda s: 0.0, 0.2)
    hear(ears, [1] * 100 + [2])
    assert len(ears.last(1)) == RATE * 2
    assert np.frombuffer(ears.last(1), np.int16)[-HOP - 1 :].tolist() == [1] + [2] * HOP
    assert len(ears.last(1000)) <= sound.KEEP_S * RATE * 2


@pytest.mark.parametrize(
    ("seen", "severity", "note"),
    [
        ([CHILD], "critical", "Child in view, no adult."),
        ([CHILD, ADULT], "warning", "Child in view, and an adult."),
        ([ADULT], "warning", "No child in view, and an adult."),
        ([], "warning", "No child in view, no adult."),
    ],
)
def test_a_child_crying_alone_is_critical(seen, severity, note):
    raw = [Detection("person", d.box) for d in seen]
    judged = lambda t, frame, found: [CHILD] * (CHILD in seen)  # noqa: E731
    pipe = Pipeline((), lambda f: raw, people=judged, cry=lambda: 0.7)
    [event] = pipe.step(100.0, FRAME).events
    assert (event.kind, event.title, event.severity, event.note) == ("crying", "Baby crying", severity, note)
    assert event.checked
    assert not pipe.step(130.0, FRAME).events  # still crying: one alert a minute
    assert pipe.step(161.0, FRAME).events


def test_the_child_itself_is_not_the_adult():
    looks = iter([False, True, False])  # a child is not recognised on every frame
    judged = lambda t, frame, found: [CHILD] * next(looks)  # noqa: E731
    heard = iter([None, None, 0.7])
    pipe = Pipeline((), lambda f: [Detection("person", CHILD.box)], people=judged, cry=lambda: next(heard))
    assert [e.severity for t in range(3) for e in pipe.step(100.0 + t, FRAME).events] == ["critical"]


def clip(path, *extra):
    video = ["-f", "lavfi", "-i", "testsrc=size=160x90:rate=5:duration=3"]
    subprocess.run(["ffmpeg", "-loglevel", "error", *video, *extra, str(path)], check=True)
    return str(path)


def wait_for(check, seconds=15.0):
    end = time.time() + seconds
    while not check() and time.time() < end:
        time.sleep(0.05)
    return check()


@ffmpeg
def test_listens_to_video_with_sound_and_copes_without(monkeypatch, tmp_path):
    monkeypatch.setattr(sound, "RETRY_S", 0.05)
    loud = clip(tmp_path / "a.mp4", "-f", "lavfi", "-i", "sine=duration=3")
    mute = clip(tmp_path / "b.mp4")
    stop, video = threading.Event(), [False]
    a = Listener(loud, Ears(lambda s: float(np.abs(s).max() > 1000), 0.2), stop, lambda: True)
    asked: list[str] = []
    command = sound.command
    monkeypatch.setattr(sound, "command", lambda s: (asked.append(s) if s == mute else None, command(s))[1])
    b = Listener(mute, Ears(lambda s: 1.0, 0.2), stop, lambda: video[0])
    a.start()
    b.start()
    assert wait_for(lambda: a.on and a.ears.crying())
    assert b.on is None and not asked  # no picture either: the camera is off, which says nothing about its sound
    video[0] = True
    assert wait_for(lambda: b.on is False)
    assert b.ears.crying() is None
    stop.set()
    a.join(5)
    b.join(5)
    assert not a.is_alive() and not b.is_alive()


@ffmpeg
def test_crying_is_stored_with_its_sound(tmp_path):
    path = tmp_path / "c.mp4"
    assert media.write_clip(path, [FRAME] * 10, 5, np.zeros(2 * RATE, np.int16).tobytes())
    probe = ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(path)]
    assert subprocess.run(probe, capture_output=True, text=True, check=True).stdout.split() == ["video", "audio"]
    assert [p.name for p in tmp_path.iterdir()] == ["c.mp4"]


def test_a_camera_without_sound_still_alerts_and_says_so_once(monkeypatch, tmp_path):
    class Store:
        said: list = []

        def set_sound(self, camera_id, on):
            self.said.append((camera_id, on))

    class Pool:
        def submit(self, fn, *args):
            pass

    class Deaf(Listener):
        def start(self):
            self.on = False

    monkeypatch.setattr(worker, "Listener", Deaf)
    monkeypatch.setattr(worker.camera, "frames", lambda *_a, **_k: ((100.0 + i, FRAME) for i in range(5)))
    cam = CameraConfig("c1", "Hall", "rtsp://x", 5, (), any_zones=True)
    w = worker.CameraWorker(cam, Settings(media_dir=tmp_path), Store(), lambda f: [], None, Pool(), cry=lambda s: 0.0)  # type: ignore[arg-type]
    w.run()
    assert Store.said == [("c1", False)]
    assert (tmp_path / "live" / "c1.jpg").exists()
