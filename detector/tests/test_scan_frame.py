from pathlib import Path

import numpy as np
import pytest

from homeguard import evaluate
from homeguard.worker import SCAN_WAIT_S


@pytest.mark.parametrize(("busy_until", "expected"), [(0.0, 0.0), (3.0, 3.0), (1e9, SCAN_WAIT_S)])
def test_scan_frame_waits_for_an_empty_room(monkeypatch, busy_until, expected):
    """The eval scans the frame a live camera would: the first with nobody in view, at most SCAN_WAIT_S in."""
    frames = [(float(t), np.full((2, 2, 3), t, np.uint8)) for t in range(int(SCAN_WAIT_S) + 10)]
    monkeypatch.setattr(evaluate.camera, "frames", lambda *a, **k: iter(frames))
    frame = evaluate.scan_frame(Path("clip.mp4"), lambda f: ["pet"] if f[0, 0, 0] < busy_until else [])
    assert frame[0, 0, 0] == expected
