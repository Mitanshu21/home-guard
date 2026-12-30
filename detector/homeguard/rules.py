"""Pure event logic: zones + detections + time -> events. No I/O, so it is easy to test."""

from dataclasses import dataclass, field

Box = tuple[float, float, float, float]  # x1, y1, x2, y2 as fractions of width/height
DEFAULT_DWELL = {"furniture": 3.0, "surface": 1.0, "danger": 0.5}


@dataclass(frozen=True)
class Detection:
    subject: str  # "pet" or "baby"; "person" until people.py has looked
    box: Box
    conf: float = 1.0


@dataclass(frozen=True)
class Zone:
    id: str
    name: str
    kind: str  # "furniture" | "surface" | "danger"; "crying" for something heard, which has no place
    points: tuple[tuple[float, float], ...]
    subjects: frozenset[str] = frozenset({"pet", "baby"})
    dwell: float | None = None
    min_overlap: float = 0.3
    min_motion: float = 0.02
    cooldown: float = 60.0
    lost: bool = False  # it can't be found in the picture; `points` is where it was last seen
    drawn_at: float | None = None  # unix time of the still picture it was drawn on

    @property
    def dwell_s(self) -> float:
        return DEFAULT_DWELL[self.kind] if self.dwell is None else self.dwell


@dataclass(frozen=True)
class Event:
    zone: Zone
    subject: str
    box: Box
    conf: float
    t: float
    checked: bool = False  # a model has already looked at it, or it was heard
    note: str = ""
    alone: bool = False  # crying: a child is in view and no adult is

    @property
    def kind(self) -> str:
        return self.zone.kind

    @property
    def severity(self) -> str:
        if self.kind == "crying":
            return "critical" if self.alone else "warning"
        return "warning" if self.kind == "furniture" and self.subject != "baby" else "critical"

    @property
    def title(self) -> str:
        if self.kind == "crying":
            return f"{self.subject.capitalize()} crying"
        what = {"furniture": "chewing or damaging the", "surface": "climbing on the", "danger": "near the"}[self.kind]
        return f"{self.subject.capitalize()} {what} {self.zone.name}"


def in_polygon(x: float, y: float, pts) -> bool:
    inside, j = False, len(pts) - 1
    for i, (xi, yi) in enumerate(pts):
        xj, yj = pts[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def overlap(box: Box, pts, steps: int = 10) -> float:
    """Fraction of the box that lies inside the polygon (grid sampled)."""
    x1, y1, x2, y2 = box
    hits = sum(
        in_polygon(x1 + (x2 - x1) * (i + 0.5) / steps, y1 + (y2 - y1) * (j + 0.5) / steps, pts)
        for i in range(steps)
        for j in range(steps)
    )
    return hits / steps**2


def foot(box: Box) -> tuple[float, float]:
    return (box[0] + box[2]) / 2, box[3]


@dataclass
class _Track:
    first: float
    last: float


@dataclass
class RuleEngine:
    zones: tuple[Zone, ...]
    grace: float = 1.0
    _tracks: dict = field(default_factory=dict)
    _cooldown: dict = field(default_factory=dict)

    @staticmethod
    def _hit(zone: Zone, det: Detection, motion) -> bool:
        if zone.kind == "furniture":
            return overlap(det.box, zone.points) >= zone.min_overlap and motion(det.box) >= zone.min_motion
        return in_polygon(*foot(det.box), zone.points)  # surface / danger: where the feet are

    def update(self, t: float, detections: list[Detection], motion=lambda box: 1.0) -> list[Event]:
        """Feed one analysed frame. `motion(box)` returns the changed-pixel fraction in that box."""
        events = []
        for zone in self.zones:
            if zone.lost:
                continue  # nobody knows where it is now: an alert from its old place would be a guess
            for det in detections:
                if det.subject not in zone.subjects or not self._hit(zone, det, motion):
                    continue
                key = (zone.id, det.subject)
                track = self._tracks.setdefault(key, _Track(t, t))
                track.last = t
                if t - track.first >= zone.dwell_s and t >= self._cooldown.get(key, float("-inf")):
                    self._cooldown[key] = t + zone.cooldown
                    events.append(Event(zone, det.subject, det.box, det.conf, t))
        self._tracks = {k: v for k, v in self._tracks.items() if t - v.last <= self.grace}
        return events

    def snooze(self, event: Event, seconds: float) -> None:
        """Shorten the cooldown after a rejected check so a real event is not missed for long."""
        self._cooldown[(event.zone.id, event.subject)] = event.t + seconds
