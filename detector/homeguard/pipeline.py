"""One camera's perception loop step: detect, measure motion, apply rules, draw the overlay."""

import time
from dataclasses import dataclass, field

import numpy as np

from .detection import Detector
from .follow import Follower
from .media import annotate
from .motion import Motion
from .observability import INFERENCE
from .rules import Detection, Event, RuleEngine, Zone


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
    motion: Motion = field(default_factory=Motion)
    _banners: list[tuple[float, str]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.engine = RuleEngine(self.zones, self.grace)

    def step(self, t: float, frame: np.ndarray) -> Step:
        start = time.perf_counter()
        detections = self.detector(frame)
        INFERENCE.observe(time.perf_counter() - start)
        room = None
        if self.follower:
            on = {z.id for z in self.zones}
            now = self.follower.step(t, frame, [d.box for d in detections])
            self.engine.zones = tuple(z for z in now if z.id in on)
            room = self.follower.room
        self.motion.update(frame, room)
        zones = self.engine.zones
        events = self.engine.update(t, detections, self.motion)
        self._banners = [(until, text) for until, text in self._banners if until > t]
        self._banners += [(t + self.banner_s, e.title) for e in events]
        alerts = [text for _, text in self._banners]
        return Step(detections, events, annotate(frame, zones, detections, alerts), zones, alerts)
