"""Object detectors. Add one by writing a class with `__call__(frame) -> list[Detection]` and registering it."""

import threading
from collections.abc import Callable
from typing import Any, Protocol

import numpy as np

from .rules import Detection
from .settings import Settings

PETS = {"dog", "cat"}  # merged: small models often mix them up at low resolution


def to_subject(label: str, box, baby_max_height: float) -> str | None:
    if label in PETS:
        return "pet"
    if label == "person" and box[3] - box[1] <= baby_max_height:
        return "baby"  # COCO has no baby class: a small person box is the best proxy
    return None


class Detector(Protocol):
    def __call__(self, frame: np.ndarray) -> list[Detection]: ...


class YoloDetector:
    """Ultralytics YOLO, shared by all camera workers behind a lock."""

    def __init__(self, s: Settings):
        from ultralytics import YOLO

        self.model, self.s, self._lock = YOLO(s.model), s, threading.Lock()
        self.classes = [i for i, n in self.model.names.items() if n in PETS | {"person"}]

    def __call__(self, frame: np.ndarray) -> list[Detection]:
        with self._lock:
            results: Any = self.model.predict(
                frame,
                conf=self.s.confidence,
                classes=self.classes,
                device=self.s.device,
                agnostic_nms=True,
                verbose=False,
            )
        boxes, out = results[0].boxes, list[Detection]()
        if boxes is None:
            return out
        for cls, conf, box in zip(boxes.cls.tolist(), boxes.conf.tolist(), boxes.xyxyn.tolist(), strict=True):
            if subject := to_subject(self.model.names[int(cls)], box, self.s.baby_max_height):
                out.append(Detection(subject, tuple(box), conf))
        return out


class RfdetrDetector:
    """Roboflow RF-DETR, Apache 2.0 for the Nano to Large sizes. A transformer, so no NMS step is needed."""

    def __init__(self, s: Settings):
        import rfdetr
        from rfdetr.assets.coco_classes import COCO_CLASSES

        self.model = getattr(rfdetr, f"RFDETR{s.rfdetr_size.capitalize()}")()
        self.names: dict[int, str] = COCO_CLASSES
        self.s, self._lock = s, threading.Lock()

    def __call__(self, frame: np.ndarray) -> list[Detection]:
        h, w = frame.shape[:2]
        with self._lock:
            found: Any = self.model.predict(np.ascontiguousarray(frame[:, :, ::-1]), threshold=self.s.confidence)
        out = list[Detection]()
        for cls, conf, (x1, y1, x2, y2) in zip(
            found.class_id.tolist(), found.confidence.tolist(), found.xyxy.tolist(), strict=True
        ):
            box = (x1 / w, y1 / h, x2 / w, y2 / h)
            if subject := to_subject(self.names.get(int(cls), ""), box, self.s.baby_max_height):
                out.append(Detection(subject, box, conf))
        return out


DETECTORS: dict[str, Callable[[Settings], Detector]] = {"yolo": YoloDetector, "rfdetr": RfdetrDetector}
