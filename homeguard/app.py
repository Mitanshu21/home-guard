import logging
from collections import deque
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np

from . import alerts, camera
from .confirm import confirm
from .detector import Detector
from .motion import Motion
from .rules import Event, RuleEngine, Zone

log = logging.getLogger(__name__)
COLORS = {"furniture": (0, 165, 255), "surface": (255, 200, 0), "danger": (0, 0, 255)}


def _px(points, shape):
    h, w = shape[:2]
    return np.array([[x * w, y * h] for x, y in points], np.int32)


def draw(frame, zones, detections):
    out = frame.copy()
    for z in zones:
        cv2.polylines(out, [_px(z.points, out.shape)], True, COLORS[z.kind], 2)
        cv2.putText(out, z.name, tuple(_px(z.points, out.shape)[0]), cv2.FONT_HERSHEY_SIMPLEX, 0.6, COLORS[z.kind], 2)
    for d in detections:
        x1, y1, x2, y2 = _px([d.box[:2], d.box[2:]], out.shape).ravel()
        cv2.rectangle(out, (x1, y1), (x2, y2), (0, 255, 0), 2)
        cv2.putText(out, f"{d.subject} {d.conf:.2f}", (x1, y1 - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
    return out


def crop(frame, box, pad: float = 0.5):
    h, w = frame.shape[:2]
    bw, bh = box[2] - box[0], box[3] - box[1]
    x1, y1 = max(0, box[0] - bw * pad), max(0, box[1] - bh * pad)
    x2, y2 = min(1, box[2] + bw * pad), min(1, box[3] + bh * pad)
    return frame[int(y1 * h):int(y2 * h), int(x1 * w):int(x2 * w)]


def run(cfg: dict, source=None, show: bool = False) -> list[Event]:
    zones = [Zone(z["name"], z["kind"], tuple(map(tuple, z["points"]))) for z in cfg["zones"]]
    engine, motion = RuleEngine(zones, cfg["rules"]), Motion()
    detector = Detector(cfg["detector"], cfg["subjects"])
    recent: deque = deque(maxlen=3)  # last frames, so the checker sees movement rather than one still
    fired: list[Event] = []

    def handle(event: Event, snapshot, frames):
        ok, note = confirm(event.kind, event.subject, [crop(f, event.box) for f in frames], cfg["confirm"])
        if ok:
            alerts.send(event, snapshot, note, cfg["alerts"])
        else:
            log.info("check said no for %s %s on %s: %s", event.subject, event.kind, event.zone, note)
            engine.snooze(event, 10)

    with ThreadPoolExecutor(max_workers=2) as pool:  # checks and pushes never stall detection
        for t, frame in camera.frames(source if source is not None else cfg["camera"]["source"], cfg["camera"]["fps"]):
            motion.update(frame)
            recent.append(frame)
            detections = detector(frame)
            view = draw(frame, zones, detections)
            for event in engine.update(t, detections, motion):
                log.info("event %s: %s on %s at %.1fs", event.kind, event.subject, event.zone, t)
                fired.append(event)
                pool.submit(handle, event, view, list(recent))
            if show:
                cv2.imshow("home-guard", view)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
    if show:
        cv2.destroyAllWindows()
    return fired
