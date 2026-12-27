"""Pure event logic: zones + detections + time -> events. No I/O, so it is easy to test."""
from dataclasses import dataclass, field

Box = tuple[float, float, float, float]  # x1, y1, x2, y2 as fractions of width/height


@dataclass(frozen=True)
class Detection:
    subject: str  # "dog", "cat", "baby"
    box: Box
    conf: float = 1.0


@dataclass(frozen=True)
class Zone:
    name: str
    kind: str  # "furniture" | "surface" | "danger"
    points: tuple[tuple[float, float], ...]


@dataclass(frozen=True)
class Event:
    kind: str
    zone: str
    subject: str
    box: Box
    t: float


@dataclass
class _Track:
    first: float
    last: float
    box: Box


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
        for i in range(steps) for j in range(steps)
    )
    return hits / steps**2


def foot(box: Box) -> tuple[float, float]:
    return (box[0] + box[2]) / 2, box[3]


@dataclass
class RuleEngine:
    zones: list[Zone]
    rules: dict
    _tracks: dict = field(default_factory=dict)
    _cooldown: dict = field(default_factory=dict)

    def _hit(self, zone: Zone, det: Detection, motion) -> bool:
        if zone.kind == "furniture":
            r = self.rules["furniture"]
            return overlap(det.box, zone.points) >= r["min_overlap"] and motion(det.box) >= r["min_motion"]
        return in_polygon(*foot(det.box), zone.points)  # surface / danger: where the feet are

    def update(self, t: float, detections: list[Detection], motion=lambda box: 1.0) -> list[Event]:
        """Feed one analysed frame. `motion(box)` returns the changed-pixel fraction in that box."""
        events = []
        for zone in self.zones:
            rule = self.rules[zone.kind]
            for det in detections:
                if det.subject not in rule["subjects"] or not self._hit(zone, det, motion):
                    continue
                key = (zone.kind, zone.name, det.subject)
                track = self._tracks.get(key)
                if track is None:
                    track = self._tracks[key] = _Track(t, t, det.box)
                track.last, track.box = t, det.box
                if t - track.first >= rule["dwell"] and t >= self._cooldown.get(key, float("-inf")):
                    self._cooldown[key] = t + self.rules["cooldown"]
                    events.append(Event(zone.kind, zone.name, det.subject, det.box, t))
        grace = self.rules["grace"]
        self._tracks = {k: v for k, v in self._tracks.items() if t - v.last <= grace}
        return events

    def snooze(self, event: Event, seconds: float) -> None:
        """Shorten the cooldown after a rejected check so a real event is not missed for long."""
        self._cooldown[(event.kind, event.zone, event.subject)] = event.t + seconds
