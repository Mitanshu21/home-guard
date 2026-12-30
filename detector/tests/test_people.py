import numpy as np

from homeguard.people import People, SmallPeople, alone
from homeguard.rules import Detection

FRAME = np.zeros((100, 100, 3), np.uint8)
LEFT, RIGHT = (0.1, 0.1, 0.3, 0.9), (0.6, 0.1, 0.8, 0.9)


def person(box=LEFT):
    return Detection("person", box, 0.8)


def test_only_children_among_the_persons_stay():
    people = People(lambda crop: 0.9 if crop[0, 0, 0] else 0.1)
    frame = FRAME.copy()
    frame[:, 50:] = 255
    found = people(0, frame, [person(LEFT), person(RIGHT), Detection("pet", LEFT, 0.7)])
    assert [(d.subject, d.box) for d in found] == [("baby", RIGHT), ("pet", LEFT)]


def test_one_wrong_look_does_not_turn_a_shoe_into_a_baby():
    scores = iter([0.1, 0.1, 0.9, 0.1])
    people = People(lambda crop: next(scores))
    assert [people(t, FRAME, [person()]) for t in (0, 0.1, 0.2, 1.3)] == [[], [], [], []]


def test_a_known_person_is_checked_once_a_second():
    looks = []
    people = People(lambda crop: looks.append(1) or 0.9)
    for i in range(20):  # 2 s at 10 fps
        assert people(i / 10, FRAME, [person()])[0].subject == "baby"
    assert len(looks) == 4  # three at once, then one a second later


def test_a_full_room_is_checked_over_several_frames():
    looks = []
    people = People(lambda crop: looks.append(1) or 0.9)
    crowd = [person((i / 5, 0.1, i / 5 + 0.1, 0.9)) for i in range(5)]
    assert len(people(0, FRAME, crowd)) == len(looks) == 2


def test_a_parent_is_judged_without_the_child_in_front():
    frame = FRAME.copy()
    parent, child = (0.2, 0.0, 0.7, 1.0), (0.5, 0.4, 0.8, 1.0)
    assert (alone(frame, parent, [parent, child])[60:, 40:] == 127).all()
    assert not alone(frame, child, [parent, child]).any() and not frame.any()


def test_size_rule_without_the_check():
    found = SmallPeople(0.45)(0, FRAME, [person((0, 0.5, 0.2, 0.8)), person((0, 0.1, 0.2, 0.9))])
    assert [(d.subject, d.box) for d in found] == [("baby", (0, 0.5, 0.2, 0.8))]
