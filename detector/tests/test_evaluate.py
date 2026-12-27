import threading

import numpy as np

from homeguard.detection import RfdetrDetector
from homeguard.evaluate import score
from homeguard.settings import Settings

CLIP = {
    "zones": [{"name": "table", "kind": "surface", "points": []}, {"name": "sofa", "kind": "furniture", "points": []}],
    "truth": [{"zone": "table", "subject": "pet", "from": 2.0, "to": 6.0}],
}


def test_alert_inside_span_counts_once_and_negative_zone_is_false_alarm():
    fired = [
        {"t": 7.5, "zone": "table", "subject": "pet"},  # inside the late allowance
        {"t": 3.0, "zone": "sofa", "subject": "pet"},  # no truth for the sofa
    ]
    c = score(CLIP, fired)
    assert c["surface"] == {"alerts": 1, "correct": 1, "truth": 1, "caught": 1}
    assert c["furniture"] == {"alerts": 1, "correct": 0, "truth": 0, "caught": 0}


def test_missed_span_and_wrong_subject():
    c = score(CLIP, [{"t": 3.0, "zone": "table", "subject": "baby"}])
    assert c["surface"] == {"alerts": 1, "correct": 0, "truth": 1, "caught": 0}


class FakeDetections:
    class_id = np.array([18, 1, 1, 62])  # COCO ids: dog, person, person, chair
    confidence = np.array([0.9, 0.8, 0.7, 0.9])
    xyxy = np.array([[64, 48, 320, 240], [0, 0, 64, 120], [0, 0, 64, 400], [0, 0, 10, 10]], dtype=float)


def test_rfdetr_maps_coco_ids_and_normalises_boxes():
    det = RfdetrDetector.__new__(RfdetrDetector)
    det.model = type("M", (), {"predict": lambda self, img, threshold: FakeDetections()})()
    det.names = {1: "person", 18: "dog", 62: "chair"}
    det.s = Settings()
    det._lock = threading.Lock()
    found = det(np.zeros((480, 640, 3), np.uint8))
    assert [d.subject for d in found] == ["pet", "baby"]  # the tall person and the chair are dropped
    assert found[0].box == (0.1, 0.1, 0.5, 0.5)


def test_repeat_inside_cooldown_counts_as_caught():
    clip = {**CLIP, "truth": [*CLIP["truth"], {"zone": "table", "subject": "pet", "from": 12.0, "to": 20.0}]}
    c = score(clip, [{"t": 3.0, "zone": "table", "subject": "pet"}])
    assert c["surface"]["caught"] == 2
