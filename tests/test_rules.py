from homeguard.detector import to_subject
from homeguard.rules import Detection, RuleEngine, Zone, in_polygon, overlap

SQUARE = ((0.0, 0.5), (0.5, 0.5), (0.5, 1.0), (0.0, 1.0))
RULES = {
    "furniture": {"dwell": 3, "min_overlap": 0.3, "min_motion": 0.02, "subjects": ["pet", "baby"]},
    "surface": {"dwell": 1, "subjects": ["pet", "baby"]},
    "danger": {"dwell": 0.5, "subjects": ["baby"]},
    "grace": 1.0,
    "cooldown": 60,
}


def engine(kind):
    return RuleEngine([Zone("z", kind, SQUARE)], RULES)


def feed(eng, det, seconds, step=0.2, start=0.0, motion=0.1):
    events, t = [], start
    while t <= start + seconds + 1e-9:
        events += eng.update(t, [det] if det else [], lambda box: motion)
        t = round(t + step, 6)
    return events


INSIDE = Detection("pet", (0.1, 0.6, 0.3, 0.9))


def test_geometry():
    assert in_polygon(0.25, 0.75, SQUARE) and not in_polygon(0.75, 0.25, SQUARE)
    assert overlap((0.0, 0.5, 0.5, 1.0), SQUARE) == 1.0
    assert overlap((0.25, 0.5, 0.75, 1.0), SQUARE) == 0.5


def test_chewing_needs_dwell_and_motion():
    assert feed(engine("furniture"), INSIDE, 2.8) == []                      # too short
    assert feed(engine("furniture"), INSIDE, 5, motion=0.0) == []            # lying still
    events = feed(engine("furniture"), INSIDE, 5)
    assert [(e.kind, e.subject, e.t) for e in events] == [("furniture", "pet", 3.0)]


def test_cooldown_and_grace():
    eng = engine("furniture")
    assert len(feed(eng, INSIDE, 10)) == 1                                  # one alert, not one per frame
    eng2 = engine("furniture")
    feed(eng2, INSIDE, 2)
    feed(eng2, None, 0.6, start=2.2)                                       # brief dropout within grace
    assert len(feed(eng2, INSIDE, 1.2, start=3.0)) == 1


def test_climbing_uses_feet():
    standing_on = Detection("pet", (0.2, 0.3, 0.3, 0.6))                   # feet at y=0.6, inside zone
    beside = Detection("pet", (0.6, 0.3, 0.7, 0.9))
    assert len(feed(engine("surface"), standing_on, 2)) == 1
    assert feed(engine("surface"), beside, 2) == []


def test_danger_only_for_listed_subjects():
    assert len(feed(engine("danger"), Detection("baby", (0.1, 0.6, 0.2, 0.9)), 1)) == 1
    assert feed(engine("danger"), Detection("pet", (0.1, 0.6, 0.2, 0.9)), 1) == []


def test_snooze_after_rejected_check():
    eng = engine("surface")
    det = Detection("pet", (0.2, 0.3, 0.3, 0.6))
    [event] = feed(eng, det, 1.2)
    eng.snooze(event, 10)
    assert len(feed(eng, det, 12, start=1.4)) == 1


def test_baby_vs_adult():
    subjects = {"baby": {"classes": ["person"], "max_height": 0.45}, "pet": {"classes": ["dog", "cat"]}}
    assert to_subject("person", (0, 0.5, 0.2, 0.8), subjects) == "baby"
    assert to_subject("person", (0, 0.1, 0.2, 0.9), subjects) is None
    assert to_subject("cat", (0, 0.1, 0.2, 0.9), subjects) == "pet"
    assert to_subject("horse", (0, 0.1, 0.2, 0.9), subjects) is None
