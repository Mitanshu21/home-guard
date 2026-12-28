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


class OnnxDetector:
    """YOLOX on ONNX Runtime (Apache 2.0 weights, MIT runtime): the default, and the one to ship in a product."""

    def __init__(self, s: Settings):
        from .onnx import OnnxModel

        self.model, self.s = OnnxModel(s), s
        self.providers: list[str] = self.model.session.get_providers()

    def __call__(self, frame: np.ndarray) -> list[Detection]:
        out = list[Detection]()
        for label, box, conf in self.model(frame, PETS | {"person"}, self.s.confidence, agnostic=True):
            if subject := to_subject(label, box, self.s.baby_max_height):
                out.append(Detection(subject, box, conf))
        return out


class YoloDetector:
    """Ultralytics YOLO (AGPL-3.0: a closed product needs an Ultralytics licence), shared behind a lock."""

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


def configure(spec: str, base: Settings) -> Settings:
    """Settings for a spec like onnx:yolox-tiny, yolo:yolo26s.pt or rfdetr:small (the part after : is optional)."""
    name, _, variant = spec.partition(":")
    field = {"onnx": "onnx_model", "yolo": "model", "rfdetr": "rfdetr_size"}[name]
    return base.model_copy(update={"detector": name, **({field: variant} if variant else {})})


DETECTORS: dict[str, Callable[[Settings], Detector]] = {
    "onnx": OnnxDetector,
    "yolo": YoloDetector,
    "rfdetr": RfdetrDetector,
}
