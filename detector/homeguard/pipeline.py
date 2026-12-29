"""One camera's perception loop step: detect, measure motion, apply rules, draw the overlay."""

import time
from dataclasses import dataclass, field

import numpy as np

from .detection import Detector
from .media import annotate
from .motion import Motion
from .observability import INFERENCE
from .rules import Detection, Event, RuleEngine, Zone


@dataclass
class Step:
    detections: list[Detection]
    events: list[Event]
    view: np.ndarray
    alerts: list[str] = field(default_factory=list)  # banners showing now


@dataclass
class Pipeline:
    zones: tuple[Zone, ...]
    detector: Detector
    grace: float = 1.0
    banner_s: float = 3.0
    motion: Motion = field(default_factory=Motion)
    _banners: list[tuple[float, str]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.engine = RuleEngine(self.zones, self.grace)

    def step(self, t: float, frame: np.ndarray) -> Step:
        self.motion.update(frame)
        start = time.perf_counter()
        detections = self.detector(frame)
        INFERENCE.observe(time.perf_counter() - start)
        events = self.engine.update(t, detections, self.motion)
        self._banners = [(until, text) for until, text in self._banners if until > t]
        self._banners += [(t + self.banner_s, e.title) for e in events]
        alerts = [text for _, text in self._banners]
        return Step(detections, events, annotate(frame, self.zones, detections, alerts), alerts)
