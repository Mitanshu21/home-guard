from concurrent.futures import Future

import numpy as np
import pytest

from homeguard import watch
from homeguard.pipeline import Pipeline
from homeguard.rules import Detection, Event, Zone
from homeguard.settings import Settings
from homeguard.watch import Watch, answer, closeup, make_look

FRAME = np.zeros((100, 200, 3), np.uint8)
PET, BABY = Detection("pet", (0.2, 0.2, 0.6, 0.8), 0.9), Detection("baby", (0.6, 0.2, 0.8, 0.8), 0.9)


class Now:
    """Runs a job at once, like a very fast pool."""

    def submit(self, fn, *args):
        future: Future = Future()
        try:
            future.set_result(fn(*args))
        except Exception as e:  # noqa: BLE001
            future.set_exception(e)
        return future


def run(look, found, seconds, moving=1.0):
    w = Watch(look, Now())
    return [e for i in range(int(seconds * 10)) for e in w.step(i / 10, FRAME, found, lambda box: moving)], w


def test_a_chewing_pet_raises_one_alert_that_names_the_thing():
    events, _ = run(lambda subject, crop: "shoe", [PET], 30)
    assert [(e.kind, e.subject, e.zone.name, e.checked) for e in events] == [("furniture", "pet", "shoe", True)]
    assert "shoe" in events[0].title


def test_a_climbing_child_raises_an_alert():
    events, _ = run(lambda subject, crop: "railing" if subject == "baby" else None, [PET, BABY], 30)
    assert [(e.kind, e.subject, e.zone.name) for e in events] == [("surface", "baby", "railing")]


def test_one_yes_is_not_enough():
    answers = iter((["shoe"] + [None] * 7) * 10)  # one yes every 8 s
    assert run(lambda subject, crop: next(answers), [PET], 20)[0] == []


def test_a_no_in_between_and_a_pet_the_detector_loses_for_a_moment():
    answers = iter(["shoe", None, "shoe"])
    w = Watch(lambda subject, crop: next(answers), Now())
    events = [w.step(i / 10, FRAME, [PET] if i % 15 == 0 else [], lambda box: 1.0) for i in range(24)]
    assert [e.zone.name for step in events for e in step] == ["shoe"]


def test_a_still_pet_is_not_looked_at():
    looks = []
    run(lambda subject, crop: looks.append(1), [PET], 10, moving=0.0)
    assert looks == []


def test_a_broken_model_never_alerts():
    def look(subject, crop):
        raise OSError("not running")

    events, w = run(look, [PET], 20)
    assert events == [] and not w.ok


@pytest.mark.parametrize(
    ("text", "thing"),
    [
        ('{"thing": "Red Shoe", "alert": true}', "red shoe"),
        ('```json\n{"thing": "nothing", "alert": true}\n```', "object"),
        ('{"thing": "shoe", "alert": false}', None),
        ('{"thing": "shoe", "alert": "true"}', None),
        ("I can't tell", None),
        ('{"thing": }', None),
    ],
)
def test_answers(text, thing):
    assert answer(text) == thing


@pytest.mark.parametrize(("second", "thing"), [("YES", "book"), ("NO", None), ("", None)])
def test_a_pet_must_really_have_the_thing_in_its_mouth(monkeypatch, second, thing):
    replies = iter(['{"thing": "book", "alert": true}', second])
    monkeypatch.setattr(watch, "ask", lambda *a: next(replies))
    look = make_look(Settings(watch="ollama"))
    assert look and look("pet", FRAME) == thing


def test_a_pets_own_toys_are_fine(monkeypatch):
    monkeypatch.setattr(watch, "ask", lambda *a: '{"thing": "tennis ball", "alert": true}')
    look = make_look(Settings(watch="ollama"))
    assert look and look("pet", FRAME) is None and look("baby", FRAME) == "tennis ball"
    assert make_look(Settings(watch="none")) is None


def test_closeup_stays_inside_the_frame():
    assert closeup(FRAME, (0.0, 0.0, 1.0, 1.0), 0.35).shape == (100, 200, 3)
    assert max(closeup(np.zeros((2000, 3000, 3), np.uint8), (0, 0, 1, 1), 0.6).shape) == watch.WIDTH


def test_the_watch_replaces_the_furniture_rule_only_while_it_works():
    zone = Zone("z", "sofa", "furniture", ((0, 0), (1, 0), (1, 1), (0, 1)))
    rule = Event(zone, "pet", PET.box, 0.9, 1.0)
    pipe = Pipeline([zone], lambda frame: [])
    w = Watch(lambda subject, crop: None, Now())
    assert pipe._watch(w, 1.0, FRAME, [], [rule]) == [rule]
    w.ok = True
    assert pipe._watch(w, 2.0, FRAME, [], [rule]) == []
