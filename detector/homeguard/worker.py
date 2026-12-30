"""A thread per camera: run the pipeline, persist events with snapshot and clip, keep a live preview."""

import logging
import threading
import time
from collections import deque
from collections.abc import Callable
from concurrent.futures import Executor, Future
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import camera, media
from .confirm import Confirmer
from .detection import Detector
from .follow import Follower
from .observability import EVENTS, FRAMES, LAST_FRAME
from .people import People, SmallPeople
from .pipeline import Pipeline, Step
from .rules import Event
from .settings import Settings
from .store import CameraConfig, Store
from .watch import Look, Watch

log = logging.getLogger(__name__)
PREVIEW_WIDTH = 1280  # pixels; snapshots and clips keep the camera's full size
PLACES_S = 1.0  # how often to look for zones that came to rest in a new place
LOST_NOTICE_S = 10.0  # the dashboard warns about a zone lost for this long; the AI view shows it at once
SCAN_WAIT_S = 60.0  # how long a zone scan waits for a frame with no pet or person in it


@dataclass
class _Clip:
    until: float
    frames: list[np.ndarray]
    event_id: Future
    name: str


@dataclass(eq=False)
class CameraWorker(threading.Thread):
    cam: CameraConfig
    s: Settings
    store: Store
    detector: Detector
    confirm: Confirmer
    pool: Executor
    scanner: Callable[[np.ndarray], list[dict]] | None = None
    blur: Callable[[np.ndarray], np.ndarray] | None = None  # face blur, applied before anything else sees the frame
    people: Callable[[], People | SmallPeople] | None = None
    look: Look | None = None
    stop: threading.Event = field(default_factory=threading.Event)
    last_frame: float = field(default_factory=time.time)  # start "fresh" so a slow first connect isn't stale

    fps: float = 0.0  # set when it starts
    _zones_lost: bool | None = None  # None: whatever an earlier run left in the database

    def __post_init__(self) -> None:
        threading.Thread.__init__(self, name=f"camera-{self.cam.name}", daemon=True)

    def source(self) -> str:
        if self.s.go2rtc_rtsp:
            return f"{self.s.go2rtc_rtsp}/{self.cam.id}"
        if self.cam.source == "push":  # a phone browser pushes frames to the API
            return f"{self.s.push_base_url}/internal/push/{self.cam.id}.mjpeg"
        return self.cam.source

    def run(self) -> None:
        cam = self.cam
        fps = self.fps = min(cam.fps, self.s.max_fps)
        pipe = Pipeline(
            cam.zones,
            self.detector,
            self.s.grace_s,
            follower=self._follower(),
            people=self.people() if self.people else None,
            watch=Watch(self.look) if self.look else None,
        )
        follower = pipe.follower
        if follower:
            follower.set_zones(cam.zones + cam.off)
        history: deque[np.ndarray] = deque(maxlen=max(1, int(self.s.clip_pre_s * fps)))
        raw: deque[np.ndarray] = deque(maxlen=3)
        clips: list[_Clip] = []
        next_raw, scan_due, scan_by = 0.0, self._scan_due(), None
        next_places = 0.0
        log.info("camera started", extra={"camera": self.cam.name, "zones": len(self.cam.zones)})
        for t, frame in camera.frames(self.source(), fps, live=True, stop=self.stop):
            self.last_frame = time.time()
            if self.cam is not cam:  # zones edited, scanned or stored in a new place
                cam = self.cam
                pipe.zones = pipe.engine.zones = cam.zones
                scan_due, scan_by = self._scan_due(), None
                if follower:
                    follower.set_zones(cam.zones + cam.off)
            if self.blur:
                frame = self.blur(frame)
            FRAMES.labels(self.cam.name).inc()
            LAST_FRAME.labels(self.cam.name).set(self.last_frame)
            step = pipe.step(t, frame)
            self._publish(t, step)
            # Once per start, on an empty room: a pet or child in view would be found as furniture. After
            # SCAN_WAIT_S scan anyway. The new zones arrive through the config revision.
            scan_by = scan_by if scan_by is not None else t + SCAN_WAIT_S  # t is a clock, not time since start
            if scan_due and (not step.detections or t >= scan_by):
                scan_due = False
                seen = int(time.time())
                if follower:
                    follower.add_still(seen, frame)
                self.pool.submit(self._scan, frame, seen)
            if follower and t >= next_places:
                next_places = t + PLACES_S
                self._keep_places(follower, t)
            raw.append(frame)
            history.append(step.view)
            for clip in clips:
                clip.frames.append(step.view)
            for clip in [c for c in clips if t >= c.until]:
                clips.remove(clip)
                self.pool.submit(self._save_clip, clip)
            for event in step.events:
                stamp = f"{time.strftime('%Y%m%d-%H%M%S')}-{event.kind}-{event.subject}"
                crops = [media.crop(f, event.box) for f in raw]
                future = self.pool.submit(self._record, event, step.view, crops, stamp)
                clips.append(_Clip(t + self.s.clip_post_s, list(history), future, stamp))
            # Every analysed frame, or the AI view stutters; shrunk because it is written so often.
            media.write_jpeg(self._path("live", f"{self.cam.id}.jpg"), media.fit(step.view, PREVIEW_WIDTH), 75)
            if t >= next_raw:
                next_raw = t + self.s.preview_interval_s
                saved = media.write_jpeg(self._path("live", f"{self.cam.id}.raw.jpg"), frame, 75)  # for the zone editor
                if follower:
                    follower.add_still(int(saved), frame)
        log.info("camera stopped", extra={"camera": self.cam.name})

    def _publish(self, t: float, step: Step) -> None:
        try:
            self.store.publish_detections(self.cam.id, time.monotonic() - t, step.detections, step.alerts, step.zones)
        except Exception:  # only the dashboard's overlay misses a frame
            log.exception("sending boxes to the dashboard failed", extra={"camera": self.cam.name})

    def _follower(self) -> Follower | None:
        return Follower(self.s.media_dir / "view" / f"{self.cam.id}.npz") if self.s.follow_view else None

    def _keep_places(self, follower: Follower, t: float) -> None:
        """Store zones that came to rest somewhere else, and show or clear the notice about lost ones."""
        lost = follower.lost(t, LOST_NOTICE_S)
        try:
            if moved := follower.settled(t):
                follower.stored(self.store.move_zones(self.cam.id, moved))
                log.info("zones moved with their things", extra={"camera": self.cam.name, "zones": len(moved)})
            if bool(lost) != self._zones_lost:
                self.store.set_view_changed(self.cam.id, bool(lost))
                self._zones_lost = bool(lost)
                if lost:
                    log.warning("zones not found in the picture", extra={"camera": self.cam.name, "zones": lost})
        except Exception:
            log.exception("storing the zones' places failed", extra={"camera": self.cam.name})

    def _scan_due(self) -> bool:
        c = self.cam
        if self.scanner is None:
            return False
        if c.scan_requested or (c.scanned_at is None and not c.any_zones):
            return True
        return c.scanned_at is not None and time.time() - c.scanned_at > self.s.rescan_hours * 3600

    def _scan(self, frame: np.ndarray, seen: float) -> None:
        assert self.scanner is not None
        try:
            added = self.store.replace_auto_zones(self.cam.id, self.scanner(frame), seen)
            log.info("zones scanned", extra={"camera": self.cam.name, "added": added})
        except Exception:
            log.exception("zone scan failed", extra={"camera": self.cam.name})

    def _path(self, kind: str, name: str) -> Path:
        return self.s.media_dir / kind / name

    def _rel(self, path: Path) -> str:
        return path.relative_to(self.s.media_dir).as_posix()

    def _record(self, event: Event, view: np.ndarray, crops: list[np.ndarray], stamp: str) -> int:
        ok, note = (True, "") if event.checked else self.confirm(event.kind, event.subject, crops)
        snapshot = self._path("snapshots", f"{self.cam.id}/{stamp}.jpg")
        media.write_jpeg(snapshot, view)
        event_id = self.store.insert_event(self.cam.id, event, note, self._rel(snapshot), suppressed=not ok)
        EVENTS.labels(self.cam.name, event.kind, event.subject, "pending" if ok else "suppressed").inc()
        log.info(
            "event recorded",
            extra={
                "camera": self.cam.name,
                "event_id": event_id,
                "kind": event.kind,
                "subject": event.subject,
                "zone": event.zone.name,
                "confirmed": ok,
            },
        )
        return event_id

    def _save_clip(self, clip: _Clip) -> None:
        path = self._path("clips", f"{self.cam.id}/{clip.name}.mp4")
        if media.write_clip(path, clip.frames, self.fps):
            self.store.attach_clip(clip.event_id.result(), self._rel(path))
