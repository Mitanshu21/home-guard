"""Look at what a pet or child is doing, anywhere in the picture: no zone needed.

While one is in view and moving, a local vision model gets a close-up about once a second: is the pet biting something,
is the child climbing? Two yes answers within a few seconds raise an alert that names the thing, such as "Pet chewing or
damaging the shoe".
"""

import json
import logging
import re
from collections.abc import Callable, Iterable
from concurrent.futures import Executor, Future, ThreadPoolExecutor

import cv2
import numpy as np

from .confirm import ask
from .rules import Box, Detection, Event, Zone
from .settings import Settings

log = logging.getLogger(__name__)
EVERY_S = 1.0
WITHIN_S = 6.0  # two yes answers this close together make an alert
LOST_S = 2.0  # keep looking at the same spot this long when the detector loses the pet or child
AWAKE_S = 3.0  # keep looking this long after the last movement
MOVES = 0.02  # changed pixels in the box, as a share
COOLDOWN_S = 60.0
WIDTH = 448
KIND = {"pet": "furniture", "baby": "surface"}  # chewing, climbing
QUESTIONS = {
    "pet": "This is from a home camera. Look at the mouth of the dog or cat. Answer only with JSON: "
    '{"thing": "the thing it is biting, in one or two words, or nothing", '
    '"alert": true if it is biting, chewing or tugging at a thing right now, else false}',
    "baby": "This is from a home camera. Look at what the baby or child is on. Sitting on a chair, sofa, bed or the "
    'floor is not climbing. Answer only with JSON: {"thing": "what it is climbing, in one or two words, or nothing", '
    '"alert": true if it is climbing, or standing up high, on something it could fall from, such as furniture, a '
    "railing, a window, stairs or shelves, else false}",
}
# Asked after a yes about a pet: the first question alone also says yes to a cat sniffing a book
REALLY = (
    "Is the {thing} in the mouth of the dog or cat, held or bitten with its teeth? Being near it, sniffing it, walking "
    "past it or standing on it is no. Answer only YES or NO."
)
MARGIN = {"pet": 0.35, "baby": 0.6}  # room around the box, as a share of its longer side
VAGUE = {"", "nothing", "none", "object", "thing", "dog", "cat", "puppy", "kitten", "pet", "baby", "child", "toddler"}
# Its own thread: questions from many cameras must not hold up the threads that send alerts
LOOKS = ThreadPoolExecutor(max_workers=1, thread_name_prefix="look")
Look = Callable[[str, np.ndarray], str | None]


def answer(text: str) -> str | None:
    """The thing from a yes answer, "object" if it has no useful name, or None for a no."""
    found = re.search(r"\{.*\}", text, re.S)
    try:
        data = json.loads(found.group()) if found else {}
    except json.JSONDecodeError:
        data = {}
    if not isinstance(data, dict) or data.get("alert") is not True:
        return None
    thing = re.sub(r"[^a-z ]", "", str(data.get("thing", "")).lower()).strip()[:30]
    return "object" if thing in VAGUE else thing


def make_look(s: Settings) -> Look | None:
    if s.watch == "none":
        return None
    model = s.watch_model or ("qwen3-vl" if s.watch == "ollama" else "")
    toys = tuple(w for w in (w.strip().lower() for w in s.pet_toys.split(",")) if w)

    def look(subject: str, crop: np.ndarray) -> str | None:
        thing = answer(ask(s.watch, model, QUESTIONS[subject], [crop], s))
        if thing is None or subject != "pet":
            return thing
        if any(w in thing for w in toys):
            return None
        really = ask(s.watch, model, REALLY.format(thing=thing), [crop], s)
        return thing if really.upper().startswith("YES") else None

    return look


class Watch:
    """One camera's lookout. `ok` is False while the model can't answer."""

    def __init__(self, look: Look, pool: Executor = LOOKS):
        self.look, self.pool, self.ok = look, pool, False
        self._asked: tuple[Detection, Future] | None = None
        self._due = 0.0
        self._moved: dict[str, float] = {}
        self._last: dict[str, float] = {}  # when each subject was last looked at, so they take turns
        self._yes: dict[str, float] = {}  # when the last yes was
        self._seen: dict[str, tuple[float, Detection]] = {}
        self._warned = False
        self._quiet: dict[str, float] = {}

    def quiet(self, subject: str, t: float) -> None:
        self._quiet[subject] = t + COOLDOWN_S

    def step(self, t: float, frame: np.ndarray, found: Iterable[Detection], motion) -> list[Event]:
        events = self._answers(t)
        self._seen |= {d.subject: (t, d) for d in sorted(found, key=lambda d: d.conf) if d.subject in KIND}
        best = {subject: d for subject, (seen, d) in self._seen.items() if t - seen <= LOST_S}
        for subject, d in best.items():
            if motion(d.box) >= MOVES:
                self._moved[subject] = t
        ready = [
            s
            for s in best
            if t - self._moved.get(s, float("-inf")) <= AWAKE_S and t >= self._quiet.get(s, float("-inf"))
        ]
        if ready and self._asked is None and t >= self._due:
            subject = min(ready, key=lambda s: self._last.get(s, float("-inf")))
            self._last[subject], self._due = t, t + EVERY_S
            crop = closeup(frame, best[subject].box, MARGIN[subject])
            self._asked = (best[subject], self.pool.submit(self.look, subject, crop))
        return events

    def _answers(self, t: float) -> list[Event]:
        if self._asked is None or not self._asked[1].done():
            return []
        (d, future), self._asked = self._asked, None
        try:
            thing = future.result()
            self.ok, self._warned = True, False
        except Exception as e:  # noqa: BLE001 - model not running, out of memory: the zones still work
            if not self._warned:
                log.warning("the vision model can't answer", extra={"error": str(e)})
            self.ok, self._warned, self._due = False, True, t + 10 * EVERY_S
            return []
        if thing is None:
            return []
        before, self._yes[d.subject] = self._yes.get(d.subject, float("-inf")), t
        if t - before > WITHIN_S:
            return []
        del self._yes[d.subject]
        self.quiet(d.subject, t)
        x1, y1, x2, y2 = d.box
        place = Zone("", thing, KIND[d.subject], ((x1, y1), (x2, y1), (x2, y2), (x1, y2)))
        return [Event(place, d.subject, d.box, d.conf, t, checked=True)]


def closeup(frame: np.ndarray, box: Box, margin: float) -> np.ndarray:
    h, w = frame.shape[:2]
    room = margin * max((box[2] - box[0]) * w, (box[3] - box[1]) * h)
    x1, y1 = int(max(0, box[0] * w - room)), int(max(0, box[1] * h - room))
    x2, y2 = int(min(w, box[2] * w + room)), int(min(h, box[3] * h + room))
    crop = frame[y1 : max(y2, y1 + 1), x1 : max(x2, x1 + 1)]
    scale = min(1.0, WIDTH / max(crop.shape[:2]))
    return cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else crop.copy()
