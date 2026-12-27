import numpy as np

from .rules import Detection


def to_subject(label: str, box, subjects: dict) -> str | None:
    """Map a COCO label to a watched subject; `max_height` tells a small person (baby) from an adult."""
    height = box[3] - box[1]
    for name, spec in subjects.items():
        if label in spec["classes"] and spec.get("min_height", 0) <= height <= spec.get("max_height", 1):
            return name
    return None


class Detector:
    def __init__(self, cfg: dict, subjects: dict):
        from ultralytics import YOLO  # heavy import, kept out of the pure modules

        self.model = YOLO(cfg["model"])
        self.conf, self.device, self.subjects = cfg["confidence"], cfg["device"], subjects
        wanted = {c for s in subjects.values() for c in s["classes"]}
        self.classes = [i for i, n in self.model.names.items() if n in wanted]

    def __call__(self, frame: np.ndarray) -> list[Detection]:
        result = self.model.predict(
            frame, conf=self.conf, classes=self.classes, device=self.device, agnostic_nms=True, verbose=False
        )[0]  # agnostic NMS: one box per animal even when it scores as both dog and cat
        out = []
        for cls, conf, box in zip(result.boxes.cls.tolist(), result.boxes.conf.tolist(), result.boxes.xyxyn.tolist()):
            subject = to_subject(self.model.names[int(cls)], box, self.subjects)
            if subject:
                out.append(Detection(subject, tuple(box), conf))
        return out
