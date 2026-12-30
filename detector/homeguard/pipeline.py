"""One camera's perception loop step: detect, measure motion, apply rules, draw the overlay."""

import time
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

from .detection import Detector
from .follow import Follower
from .media import annotate
from .motion import Motion
from .observability import INFERENCE
from .people import People, SmallPeople, inside
from .rules import Box, Detection, Event, RuleEngine, Zone
from .watch import KIND, Watch

NEARBY_S = 5.0  # someone seen this recently is still there
CRY_COOLDOWN_S = 60.0


@dataclass
class Step:
    detections: list[Detection]
    events: list[Event]
    view: np.ndarray
    zones: tuple[Zone, ...] = ()  # where they are in this frame
    alerts: list[str] = field(default_factory=list)  # banners showing now


@dataclass
class Pipeline:
    zones: tuple[Zone, ...]
    detector: Detector
    grace: float = 1.0
    banner_s: float = 3.0
    follower: Follower | None = None  # keeps the zones on their things; without it they stay where they are
    people: People | SmallPeople | None = None  # finds the children among the persons
    watch: Watch | None = None  # spots chewing and climbing outside the zones
    cry: Callable[[], float | None] | None = None  # how sure that someone is crying right now
    motion: Motion = field(default_factory=Motion)
    _banners: list[tuple[float, str]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.engine = RuleEngine(self.zones, self.grace)
        self._child: tuple[float, Detection] | None = None  # when a child was last in view
        self._others: list[tuple[float, Box]] = []  # people not judged a child, lately
        self._cry_quiet = float("-inf")

    def step(self, t: float, frame: np.ndarray) -> Step:
        start = time.perf_counter()
        detections = self.detector(frame)
        INFERENCE.observe(time.perf_counter() - start)
        everyone = [d.box for d in detections]
        if self.people:
            persons = {d.box for d in detections if d.subject == "person"}
            detections = self.people(t, frame, detections)
            persons -= {d.box for d in detections if d.subject == "baby"}
            self._others = [o for o in self._others if t - o[0] <= NEARBY_S] + [(t, b) for b in persons]
        room = None
        if self.follower:
            on = {z.id for z in self.zones}
            now = self.follower.step(t, frame, everyone)
            self.engine.zones = tuple(z for z in now if z.id in on)
            room = self.follower.room
        self.motion.update(frame, room)
        zones = self.engine.zones
        events = self.engine.update(t, detections, self.motion)
        if self.watch:
            events = self._watch(self.watch, t, frame, detections, events)
        events = events + self._heard(t, detections)
        self._banners = [(until, text) for until, text in self._banners if until > t]
        self._banners += [(t + self.banner_s, e.title) for e in events]
        alerts = [text for _, text in self._banners]
        return Step(detections, events, annotate(frame, zones, detections, alerts), zones, alerts)

    def _heard(self, t: float, found: list[Detection]) -> list[Event]:
        child = next((d for d in found if d.subject == "baby"), None)
        if child:
            self._child = (t, child)
        if not self.cry or t < self._cry_quiet or (sure := self.cry()) is None:
            return []
        self._cry_quiet = t + CRY_COOLDOWN_S
        child = self._child[1] if self._child and t - self._child[0] <= NEARBY_S else None
        # Not someone else: the child itself, on a frame where it did not look like one.
        adult = any(not child or inside(b, child.box) < 0.5 for _, b in self._others)
        seen = f"{'Child' if child else 'No child'} in view, {'and an adult' if adult else 'no adult'}."
        box = child.box if child else (0.0, 0.0, 1.0, 1.0)
        alone = child is not None and not adult
        return [Event(Zone("", "", "crying", ()), "baby", box, sure, t, checked=True, note=seen, alone=alone)]

    def _watch(self, watch: Watch, t: float, frame: np.ndarray, found: list[Detection], events: list[Event]):
        if watch.ok:  # it sees what the pet has in its mouth; the zone rule only sees a pet fidgeting on the sofa
            events = [e for e in events if (e.kind, e.subject) != ("furniture", "pet")]
        for e in events:
            if KIND.get(e.subject) == e.kind:
                watch.quiet(e.subject, t)
        return events + watch.step(t, frame, found, self.motion)
