"""Find zones without drawing: furniture from a segmentation model, danger areas from an open-vocabulary detector.

Sofas and beds become chewing zones. Chairs and tables become climbing strips: the upper part of the outline, where
a subject's feet are when it stands on top (the lower part is legs, where feet on the floor land). Chairs get no
chewing zone, since a pet sitting on one moves enough to look like chewing. COCO, which the segmentation models
know, has no stairs or stove, so those come from a detector that takes words; a find that is really a piece of
furniture the segmentation model already named is dropped, because that detector calls many things stairs.
"""

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np

from .settings import Settings

log = logging.getLogger(__name__)

Point = tuple[float, float]
CHEW = {"couch": "sofa", "bed": "bed"}
CLIMB = {"chair": "chair", "dining table": "table"}
DANGER = ("stairs", "stove")
TOP_SHARE = 0.65  # the climbing strip keeps this much of the outline's height, unless the frame cuts the legs off
MAX_POINTS = 50


@dataclass(frozen=True)
class Found:
    label: str
    polygon: list[Point]
    conf: float


def clip_above(poly: list[Point], y_max: float) -> list[Point]:
    """The part of a polygon above the line y = y_max (one Sutherland-Hodgman step)."""
    out: list[Point] = []
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1], strict=True):
        if y1 <= y_max:
            out.append((x1, y1))
        if (y1 <= y_max) != (y2 <= y_max):
            out.append((x1 + (x2 - x1) * (y_max - y1) / (y2 - y1), y_max))
    return out


def top_strip(poly: list[Point]) -> list[Point]:
    ys = [y for _, y in poly]
    top, bottom = min(ys), max(ys)
    return poly if bottom >= 0.98 else clip_above(poly, top + TOP_SHARE * (bottom - top))


def zones_from(found: list[Found]) -> list[dict]:
    zones: list[dict] = []
    seen: dict[str, int] = {}

    def add(name: str, kind: str, points: list[Point]) -> None:
        pts = [[round(x, 3), round(y, 3)] for x, y in points]
        if len(pts) >= 3:
            seen[name] = seen.get(name, 0) + 1
            # A baby wriggling on the bed is not chewing it, and the chewing rule can't tell
            subjects = ["pet"] if kind == "furniture" else ["pet", "baby"]
            name = f"{name} {seen[name]}" if seen[name] > 1 else name
            zones.append({"name": name, "kind": kind, "points": pts, "subjects": subjects})

    for f in sorted(found, key=lambda f: -f.conf):
        if f.label in CHEW:
            add(CHEW[f.label], "furniture", f.polygon)
        if f.label in CLIMB:
            add(f"{CLIMB[f.label]} top", "surface", top_strip(f.polygon))
        if f.label in DANGER:
            add(f.label, "danger", f.polygon)
    return zones


def box_iou(a: list, b: list) -> float:
    """Overlap of two polygons' bounding boxes."""
    ax, ay, bx, by = [p[0] for p in a], [p[1] for p in a], [p[0] for p in b], [p[1] for p in b]
    w = max(0.0, min(max(ax), max(bx)) - max(min(ax), min(bx)))
    inter = w * max(0.0, min(max(ay), max(by)) - max(min(ay), min(by)))
    union = (max(ax) - min(ax)) * (max(ay) - min(ay)) + (max(bx) - min(bx)) * (max(by) - min(by)) - inter
    return inter / union if union > 0 else 0.0


def mask_polygon(mask: np.ndarray) -> list[Point]:
    """Convex outline of a boolean mask, at most MAX_POINTS corners, in 0..1 fractions.

    Convex, because a pet sitting on the sofa cuts a hole in the sofa's mask exactly where its feet are.
    """
    h, w = mask.shape
    contours, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return []
    c = cv2.convexHull(np.vstack(contours))
    eps = 0.005 * cv2.arcLength(c, True)
    while len(approx := cv2.approxPolyDP(c, eps, True)) > MAX_POINTS:
        eps *= 1.5
    return [(float(x) / w, float(y) / h) for x, y in approx[:, 0]]


def box_polygon(x1: float, y1: float, x2: float, y2: float) -> list[Point]:
    return [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]


class OnnxBoxes:
    """Furniture boxes from the YOLOX ONNX model (Apache 2.0). Boxes, not outlines, so zones are rectangles."""

    def __init__(self, s: Settings):
        from .onnx import OnnxModel

        self.model = OnnxModel(s)

    def __call__(self, frame: np.ndarray) -> list[Found]:
        return [
            Found(label, box_polygon(*box), conf)
            for label, box, conf in self.model(frame, set(CHEW | CLIMB), 0.3, False)
        ]


class YoloSegmenter:
    """Ultralytics YOLO segmentation (AGPL-3.0). A larger model than the live one is fine: it runs once a day."""

    def __init__(self, s: Settings):
        from ultralytics import YOLO

        self.model = YOLO(s.auto_zones_model)
        self.classes = [i for i, n in self.model.names.items() if n in CHEW | CLIMB]

    def __call__(self, frame: np.ndarray) -> list[Found]:
        results: Any = self.model.predict(frame, conf=0.25, classes=self.classes, retina_masks=True, verbose=False)
        r = results[0]
        if r.masks is None:
            return []
        return [
            Found(self.model.names[int(c)], mask_polygon(m.astype(bool)), float(p))
            for c, p, m in zip(r.boxes.cls.tolist(), r.boxes.conf.tolist(), r.masks.data.cpu().numpy(), strict=True)
        ]


class RfdetrSegmenter:
    """RF-DETR segmentation (Apache 2.0), for setups that avoid AGPL code."""

    def __init__(self, s: Settings):
        import rfdetr
        from rfdetr.assets.coco_classes import COCO_CLASSES

        self.model = getattr(rfdetr, f"RFDETRSeg{s.rfdetr_size.capitalize()}")()
        self.names: dict[int, str] = COCO_CLASSES

    def __call__(self, frame: np.ndarray) -> list[Found]:
        d: Any = self.model.predict(np.ascontiguousarray(frame[:, :, ::-1]), threshold=0.4)
        return [
            Found(label, mask_polygon(m), float(p))
            for c, p, m in zip(d.class_id.tolist(), d.confidence.tolist(), d.mask, strict=True)
            if (label := self.names.get(int(c), "")) in CHEW | CLIMB
        ]


class DangerFinder:
    """Grounding DINO (Apache 2.0) through Hugging Face transformers, prompted with the danger words."""

    def __init__(self, s: Settings):
        from transformers import AutoModelForZeroShotObjectDetection, AutoProcessor

        self.processor = AutoProcessor.from_pretrained(s.auto_danger_model)
        self.model = AutoModelForZeroShotObjectDetection.from_pretrained(s.auto_danger_model)
        self.prompt = ". ".join(DANGER) + "."

    def __call__(self, frame: np.ndarray) -> list[Found]:
        import torch

        h, w = frame.shape[:2]
        inputs = self.processor(images=frame[:, :, ::-1].copy(), text=self.prompt, return_tensors="pt")
        with torch.no_grad():
            outputs = self.model(**inputs)
        r = self.processor.post_process_grounded_object_detection(
            outputs, inputs.input_ids, threshold=0.4, text_threshold=0.35, target_sizes=[(h, w)]
        )[0]
        labels = r.get("text_labels", r.get("labels"))
        return [
            Found(label, box_polygon(x1 / w, y1 / h, x2 / w, y2 / h), float(p))
            for (x1, y1, x2, y2), p, label in zip(r["boxes"].tolist(), r["scores"].tolist(), labels, strict=True)
            if label in DANGER
        ]


SEGMENTERS: dict[str, Callable[[Settings], Callable[[np.ndarray], list[Found]]]] = {
    "onnx": OnnxBoxes,
    "yolo": YoloSegmenter,
    "rfdetr": RfdetrSegmenter,
}


class Scanner:
    """Loads its models on first use and is shared by all cameras behind a lock."""

    def __init__(self, s: Settings):
        self.s, self._lock = s, threading.Lock()
        self._segment: Callable[[np.ndarray], list[Found]] | None = None
        self._danger: Callable[[np.ndarray], list[Found]] | None = None
        self._danger_tried = False

    def __call__(self, frame: np.ndarray) -> list[dict]:
        with self._lock:
            if self._segment is None:
                self._segment = SEGMENTERS[self.s.detector](self.s)
            if self.s.auto_danger and not self._danger_tried:
                self._danger_tried = True
                try:
                    self._danger = DangerFinder(self.s)
                except Exception as e:  # noqa: BLE001 - optional: without it, danger zones are drawn by hand
                    log.warning("danger areas will not be found automatically", extra={"error": str(e)})
            furniture = self._segment(frame)
            danger = self._danger(frame) if self._danger else []
        danger = [d for d in danger if not any(box_iou(d.polygon, f.polygon) > 0.3 for f in furniture)]
        return zones_from(furniture + danger)
