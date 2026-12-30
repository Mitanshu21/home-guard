import shutil
from dataclasses import replace

import numpy as np
import pytest

from homeguard import camera, media
from homeguard.rules import Detection

SOFA = {"name": "sofa", "kind": "furniture", "points": [[0, 0.5], [0.5, 0.5], [0.5, 1], [0, 1]]}
ZONES = media.zones_from_json([SOFA])


def test_annotate_keeps_shape_and_draws():
    frame = np.zeros((360, 640, 3), np.uint8)
    out = media.annotate(frame, ZONES, [Detection("pet", (0.1, 0.6, 0.3, 0.9), 0.8)], ["Pet on sofa"])
    assert out.shape == frame.shape and out.any() and not frame.any()


def test_a_lost_zone_is_not_drawn():
    frame = np.zeros((360, 640, 3), np.uint8)
    assert media.annotate(frame, ZONES, [], []).any()
    assert not media.annotate(frame, [replace(ZONES[0], lost=True)], [], []).any()


def test_crop_clamps_to_frame():
    assert media.crop(np.zeros((100, 200, 3), np.uint8), (0.0, 0.0, 1.0, 1.0)).shape == (100, 200, 3)


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_clip_round_trip(tmp_path):
    frames = [np.full((120, 160, 3), i * 20, np.uint8) for i in range(10)]
    path = tmp_path / "clip.mp4"
    assert media.write_clip(path, frames, 5)
    assert len(list(camera.frames(str(path), 5, live=False))) == 10


def test_redact():
    assert camera._redact("rtsp://user:pass@10.0.0.2:554/stream2") == "rtsp://***@10.0.0.2:554/stream2"
