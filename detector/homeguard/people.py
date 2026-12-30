"""Tell children from everything else the detector calls a person: adults, legs, shoes, hands, sometimes a dog.

SigLIP 2 (Apache 2.0) compares each person's crop with phrases such as "a toddler", "a woman" or "a shoe". Only its
image half runs here; child_text.npz holds the phrases, already encoded as "this is a photo of ...". It takes about 30
ms on a CPU, so each person is checked a few times when they appear and once a second after that.
"""

import threading
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path

import cv2
import numpy as np

from .onnx import weights
from .rules import Box, Detection
from .settings import Settings

CHILD = 0.5
SAME = 0.3  # overlap from which a box is the same person as in the frame before
TWICE = 0.7  # overlap from which two boxes are the same person, found twice
FORGET_S = 1.0
RECHECK_S = 1.0
FIRST = 3  # checks right after someone appears
PER_FRAME = 2  # checks per frame at most, so a full room can't stall the camera
Check = Callable[[np.ndarray], float]


class ChildCheck:
    """How likely a picture of one person shows a child, 0 to 1. Shared by all cameras."""

    def __init__(self, s: Settings):
        import onnxruntime as ort

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = s.threads
        # On the CPU everywhere: Core ML can't load this model
        self.session = ort.InferenceSession(
            str(weights("siglip2", s.models_dir)), opts, providers=["CPUExecutionProvider"]
        )
        with np.load(Path(__file__).with_name("child_text.npz")) as data:
            self.text, self.child = data["text"].astype(np.float32), data["child"]
        self._lock = threading.Lock()

    def __call__(self, crop: np.ndarray) -> float:
        img = cv2.cvtColor(cv2.resize(crop, (224, 224), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
        blob = np.ascontiguousarray(img.transpose(2, 0, 1)[None], dtype=np.float32) / 127.5 - 1
        with self._lock:
            [found] = self.session.run(["pooler_output"], {"pixel_values": blob})
        scores = self.text @ (found[0] / np.linalg.norm(found[0]))
        share = np.exp(100 * (scores - scores.max()))
        return float(share[self.child].sum() / share.sum())


def _area(b: Box) -> float:
    return (b[2] - b[0]) * (b[3] - b[1])


def inside(a: Box, b: Box) -> float:
    """The share of `a` that lies in `b`."""
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    return max(0.0, w) * max(0.0, h) / (_area(a) or 1.0)


def iou(a: Box, b: Box) -> float:
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    both = w * h
    return both / (_area(a) + _area(b) - both)


@dataclass
class _Person:
    box: Box
    seen: float
    checked: float = float("-inf")
    checks: int = 0
    scores: deque[float] = field(default_factory=lambda: deque(maxlen=5))


class People:
    """One camera's people. Turns "person" detections into "baby" ones, and drops everyone else."""

    def __init__(self, check: Check):
        self.check = check
        self._people: list[_Person] = []

    def __call__(self, t: float, frame: np.ndarray, found: Iterable[Detection]) -> list[Detection]:
        self._people = [p for p in self._people if t - p.seen <= FORGET_S]
        free, out, left = list(self._people), list[Detection](), PER_FRAME
        found = list(found)
        boxes = [d.box for d in found if d.subject == "person"]
        for d in found:
            if d.subject != "person":
                out.append(d)
                continue
            person = max(free, key=lambda p: iou(p.box, d.box), default=None)
            if person is None or iou(person.box, d.box) < SAME:
                person = _Person(d.box, t)
                self._people.append(person)
            else:
                free.remove(person)
            person.box, person.seen = d.box, t
            if left and (person.checks < FIRST or t - person.checked >= RECHECK_S):
                left -= 1
                person.scores.append(self.check(alone(frame, d.box, boxes)))
                person.checks, person.checked = person.checks + 1, t
            if person.scores and np.mean(person.scores) >= CHILD:
                out.append(replace(d, subject="baby"))
        return out


class SmallPeople:
    """Without the check: any person who looks small counts as a child, and so does a shoe taken for a person."""

    def __init__(self, max_height: float):
        self.max_height = max_height

    def __call__(self, t: float, frame: np.ndarray, found: Iterable[Detection]) -> list[Detection]:
        out = [replace(d, subject="baby") if d.subject == "person" else d for d in found]
        return [d for d in out if d.subject != "baby" or d.box[3] - d.box[1] <= self.max_height]


def make_people(s: Settings) -> Callable[[], People | SmallPeople]:
    """Loads the model once; call the result for each camera."""
    if not s.child_check:
        return lambda: SmallPeople(s.baby_max_height)
    check = ChildCheck(s)
    return lambda: People(check)


def alone(frame: np.ndarray, box: Box, people: Iterable[Box], margin: float = 0.1) -> np.ndarray:
    """A picture of one person. Smaller people in it are painted grey: a parent holding a child is not a child."""
    h, w = frame.shape[:2]
    small = [p for p in people if _area(p) < _area(box) and 0 < iou(p, box) < TWICE]
    if small:
        frame = frame.copy()
        for p in small:
            frame[int(max(0.0, p[1]) * h) : int(p[3] * h), int(max(0.0, p[0]) * w) : int(p[2] * w)] = 127
    dx, dy = margin * (box[2] - box[0]), margin * (box[3] - box[1])
    x1, y1 = int(max(0.0, box[0] - dx) * w), int(max(0.0, box[1] - dy) * h)
    x2, y2 = int(min(1.0, box[2] + dx) * w), int(min(1.0, box[3] + dy) * h)
    return frame[y1 : max(y2, y1 + 1), x1 : max(x2, x1 + 1)]
