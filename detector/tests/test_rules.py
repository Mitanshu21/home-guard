from dataclasses import replace

from homeguard.detection import to_subject
from homeguard.rules import Detection, RuleEngine, Zone, in_polygon, overlap

SQUARE = ((0.0, 0.5), (0.5, 0.5), (0.5, 1.0), (0.0, 1.0))
INSIDE = Detection("pet", (0.1, 0.6, 0.3, 0.9))
ON_TOP = Detection("pet", (0.2, 0.3, 0.3, 0.6))  # feet at y=0.6, inside the square


def engine(kind, **kw):
    return RuleEngine((Zone("z1", "sofa", kind, SQUARE, **kw),), grace=1.0)


def feed(eng, det, seconds, step=0.2, start=0.0, motion=0.1):
    events, t = [], start
    while t <= start + seconds + 1e-9:
        events += eng.update(t, [det] if det else [], lambda box: motion)
        t = round(t + step, 6)
    return events


def test_geometry():
    assert in_polygon(0.25, 0.75, SQUARE) and not in_polygon(0.75, 0.25, SQUARE)
    assert overlap((0.0, 0.5, 0.5, 1.0), SQUARE) == 1.0
    assert overlap((0.25, 0.5, 0.75, 1.0), SQUARE) == 0.5


def test_chewing_needs_dwell_and_motion():
    assert feed(engine("furniture"), INSIDE, 2.8) == []  # too short
    assert feed(engine("furniture"), INSIDE, 5, motion=0.0) == []  # lying still
    [event] = feed(engine("furniture"), INSIDE, 5)
    assert (event.kind, event.subject, event.t, event.severity) == ("furniture", "pet", 3.0, "warning")
    assert event.title == "Pet chewing or damaging the sofa"


def test_per_zone_settings():
    assert len(feed(engine("furniture", dwell=1.0), INSIDE, 1.2)) == 1
    assert feed(engine("furniture", min_motion=0.5), INSIDE, 5) == []
    assert feed(engine("furniture", subjects=frozenset({"baby"})), INSIDE, 5) == []


def test_cooldown_and_grace():
    assert len(feed(engine("furniture"), INSIDE, 10)) == 1  # one alert, not one per frame
    assert len(feed(engine("furniture", cooldown=4), INSIDE, 10)) == 2
    eng = engine("furniture")
    feed(eng, INSIDE, 2)
    feed(eng, None, 0.6, start=2.2)  # brief dropout within grace keeps the timer
    assert len(feed(eng, INSIDE, 1.2, start=3.0)) == 1


def test_climbing_uses_feet():
    assert len(feed(engine("surface"), ON_TOP, 2)) == 1
    assert feed(engine("surface"), Detection("pet", (0.6, 0.3, 0.7, 0.9)), 2) == []


def test_danger_is_critical_and_fast():
    [event] = feed(engine("danger"), Detection("baby", (0.1, 0.6, 0.2, 0.9)), 1)
    assert event.severity == "critical" and event.t == 0.6


def test_snooze_after_rejected_check():
    eng = engine("surface")
    [event] = feed(eng, ON_TOP, 1.2)
    eng.snooze(event, 10)
    assert len(feed(eng, ON_TOP, 12, start=1.4)) == 1


def test_subject_mapping():
    assert to_subject("person", (0, 0.5, 0.2, 0.8), 0.45) == "baby"
    assert to_subject("person", (0, 0.1, 0.2, 0.9), 0.45) is None
    assert to_subject("cat", (0, 0.1, 0.2, 0.9), 0.45) == "pet"
    assert to_subject("horse", (0, 0.1, 0.2, 0.9), 0.45) is None


def test_a_lost_zone_raises_no_alert_until_it_is_found():
    zone = Zone("z", "stairs", "danger", ((0, 0), (1, 0), (1, 1), (0, 1)), dwell=0)
    engine, baby = RuleEngine((replace(zone, lost=True),)), [Detection("baby", (0.4, 0.4, 0.6, 0.6), 0.9)]
    assert not any(engine.update(t, baby) for t in range(5))
    engine.zones = (zone,)
    assert [e.zone.name for e in engine.update(5, baby)] == ["stairs"]
