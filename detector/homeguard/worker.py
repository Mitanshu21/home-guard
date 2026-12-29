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
from .observability import EVENTS, FRAMES, LAST_FRAME
from .pipeline import Pipeline
from .rules import Event
from .settings import Settings
from .store import CameraConfig, Store

log = logging.getLogger(__name__)
PREVIEW_WIDTH = 1280  # pixels; snapshots and clips keep the camera's full size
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
    stop: threading.Event = field(default_factory=threading.Event)
    last_frame: float = field(default_factory=time.time)  # start "fresh" so a slow first connect isn't stale

    def __post_init__(self) -> None:
        threading.Thread.__init__(self, name=f"camera-{self.cam.name}", daemon=True)

    def source(self) -> str:
        if self.s.go2rtc_rtsp:
            return f"{self.s.go2rtc_rtsp}/{self.cam.id}"
        if self.cam.source == "push":  # a phone browser pushes frames to the API
            return f"{self.s.push_base_url}/internal/push/{self.cam.id}.mjpeg"
        return self.cam.source

    def run(self) -> None:
        pipe = Pipeline(self.cam.zones, self.detector, self.s.grace_s)
        history: deque[np.ndarray] = deque(maxlen=max(1, int(self.s.clip_pre_s * self.cam.fps)))
        raw: deque[np.ndarray] = deque(maxlen=3)
        clips: list[_Clip] = []
        next_raw, scan_due, scan_by = 0.0, self._scan_due(), None
        log.info("camera started", extra={"camera": self.cam.name, "zones": len(self.cam.zones)})
        for t, frame in camera.frames(self.source(), self.cam.fps, live=True, stop=self.stop):
            self.last_frame = time.time()
            if self.blur:
                frame = self.blur(frame)
            FRAMES.labels(self.cam.name).inc()
            LAST_FRAME.labels(self.cam.name).set(self.last_frame)
            step = pipe.step(t, frame)
            # Once per start, on an empty room: a pet or child in view would be found as furniture. After
            # SCAN_WAIT_S scan anyway. The new zones restart this worker through the config revision.
            scan_by = scan_by if scan_by is not None else t + SCAN_WAIT_S  # t is a clock, not time since start
            if scan_due and (not step.detections or t >= scan_by):
                scan_due = False
                self.pool.submit(self._scan, frame)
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
                media.write_jpeg(self._path("live", f"{self.cam.id}.raw.jpg"), frame, 75)  # for the zone editor
        log.info("camera stopped", extra={"camera": self.cam.name})

    def _scan_due(self) -> bool:
        c = self.cam
        if self.scanner is None:
            return False
        if c.scan_requested or (c.scanned_at is None and not c.any_zones):
            return True
        return c.scanned_at is not None and time.time() - c.scanned_at > self.s.rescan_hours * 3600

    def _scan(self, frame: np.ndarray) -> None:
        assert self.scanner is not None
        try:
            added = self.store.replace_auto_zones(self.cam.id, self.scanner(frame))
            log.info("zones scanned", extra={"camera": self.cam.name, "added": added})
        except Exception:
            log.exception("zone scan failed", extra={"camera": self.cam.name})

    def _path(self, kind: str, name: str) -> Path:
        return self.s.media_dir / kind / name

    def _rel(self, path: Path) -> str:
        return path.relative_to(self.s.media_dir).as_posix()

    def _record(self, event: Event, view: np.ndarray, crops: list[np.ndarray], stamp: str) -> int:
        ok, note = self.confirm(event.kind, event.subject, crops)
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
        if media.write_clip(path, clip.frames, self.cam.fps):
            self.store.attach_clip(clip.event_id.result(), self._rel(path))
