import json

from homeguard.rules import Detection, Zone
from homeguard.store import Store


def test_zones_that_do_not_fit_one_notification_are_left_out():
    sent = []
    store = Store.__new__(Store)
    store._one = lambda sql, params=(): sent.append(params[0])  # type: ignore[method-assign,assignment]
    points = tuple((1.2345, -0.1234) for _ in range(50))
    zones = [Zone(f"{i:036d}", "z", "danger", points, lost=i == 0) for i in range(40)]
    store.publish_detections("c" * 36, 0.1, [Detection("pet", (0.1, 0.2, 0.3, 0.4))] * 40, ["é" * 200] * 9, zones)
    body = json.loads(sent[0][37:])
    assert len(sent[0].encode()) < 8000 and len(body["boxes"]) == 30
    assert 0 < len(body["zones"]) < 40 and body["zones"][0] == [zones[0].id, 1, [12345, -1234] * 50]
    store.publish_detections("c", 0.1, [], [])
    assert json.loads(sent[1][2:])["zones"] == []
