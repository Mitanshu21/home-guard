import numpy as np

from homeguard.autozones import Found, Scanner, clip_above, mask_polygon, top_strip, zones_from
from homeguard.evaluate import score
from homeguard.settings import Settings

CHAIR = [(0.2, 0.2), (0.8, 0.2), (0.8, 0.9), (0.2, 0.9)]


def test_climbing_strip_drops_the_legs_unless_the_frame_cuts_them_off():
    assert max(y for _, y in top_strip(CHAIR)) == 0.2 + 0.65 * 0.7
    cut_off = [(0.2, 0.5), (0.8, 0.5), (0.8, 1.0), (0.2, 1.0)]
    assert top_strip(cut_off) == cut_off
    assert clip_above([(0, 0), (1, 0), (1, 1), (0, 1)], 0.5) == [(0, 0), (1, 0), (1, 0.5), (0, 0.5)]


def test_furniture_becomes_chewing_and_climbing_zones_with_unique_names():
    zones = zones_from([Found("chair", CHAIR, 0.9), Found("chair", CHAIR, 0.5), Found("couch", CHAIR, 0.8)])
    assert [(z["name"], z["kind"]) for z in zones] == [
        ("chair top", "surface"),
        ("sofa", "furniture"),
        ("chair top 2", "surface"),
    ]
    # a baby moving on a bed or sofa is not chewing it
    assert [z["subjects"] for z in zones] == [["pet", "baby"], ["pet"], ["pet", "baby"]]
    assert zones_from([Found("stairs", CHAIR, 0.6)])[0]["kind"] == "danger"


def test_mask_outline_is_convex_so_a_pet_on_the_sofa_does_not_cut_a_hole():
    mask = np.zeros((100, 100), bool)
    mask[20:80, 10:90] = True
    mask[20:60, 40:60] = False  # the pet
    xs, ys = zip(*mask_polygon(mask), strict=True)
    assert min(ys) == 0.2 and 0.79 <= max(ys) <= 0.8 and min(xs) == 0.1


def test_auto_zones_are_scored_by_alert_type():
    truth = [{"zone": "seat", "subject": "pet", "from": 0, "to": 5}]
    clip = {"zones": [{"name": "seat", "kind": "surface"}], "truth": truth}
    fired = [{"t": 1.0, "zone": "chair top", "kind": "surface", "subject": "pet"}]
    assert score(clip, fired, by_kind=True)["surface"] == {"alerts": 1, "correct": 1, "truth": 1, "caught": 1}


def test_a_danger_find_on_top_of_known_furniture_is_dropped():
    scan = Scanner(Settings())
    scan._danger_tried = True
    scan._segment = lambda frame: [Found("chair", CHAIR, 0.9)]
    scan._danger = lambda frame: [Found("stairs", CHAIR, 0.5), Found("stairs", [(0, 0), (0.1, 0), (0.1, 0.1)], 0.5)]
    assert [z["name"] for z in scan(np.zeros((4, 4, 3), np.uint8))] == ["chair top", "stairs"]
