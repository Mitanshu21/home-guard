import logging
import os
import threading
import time
from collections.abc import Iterator

import cv2
import numpy as np

os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")  # steadier RTSP over Wi-Fi
log = logging.getLogger(__name__)
Frames = Iterator[tuple[float, np.ndarray]]


def frames(source: str, fps: float, live: bool = True, stop: threading.Event | None = None) -> Frames:
    """Yield (seconds, frame) at about `fps`.

    Streams always give the newest frame, so a slow consumer never falls behind. Files either play at real
    time on a loop (`live=True`, for demo cameras) or as fast as possible on video time (`live=False`, for replays).
    """
    stop = stop or threading.Event()
    if os.path.isfile(source):
        return _file(source, fps, live, stop)
    return _stream(int(source) if source.isdigit() else source, fps, stop)


def _file(path: str, fps: float, live: bool, stop: threading.Event) -> Frames:
    cap = cv2.VideoCapture(path)
    video_fps = cap.get(cv2.CAP_PROP_FPS) or fps
    step, i, start = max(1, round(video_fps / fps)), 0, time.monotonic()
    while not stop.is_set():
        if not cap.grab():
            if not live:
                break
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            continue
        if i % step == 0:
            ok, frame = cap.retrieve()
            if ok:
                if live:
                    time.sleep(max(0.0, start + i / video_fps - time.monotonic()))
                yield (time.monotonic() if live else i / video_fps), frame
        i += 1
    cap.release()


def _stream(src: str | int, fps: float, stop: threading.Event) -> Frames:
    latest: list[np.ndarray | None] = [None]

    def reader() -> None:
        while not stop.is_set():
            cap = cv2.VideoCapture(src)
            while not stop.is_set():
                ok, frame = cap.read()
                if not ok:
                    break
                latest[0] = frame
            cap.release()
            if not stop.is_set():
                log.warning("camera stream lost, reconnecting", extra={"source": _redact(src)})
                stop.wait(2)

    threading.Thread(target=reader, daemon=True).start()
    while not stop.wait(1 / fps):
        frame, latest[0] = latest[0], None
        if frame is not None:
            yield time.monotonic(), frame


def _redact(src: str | int) -> str:
    """Hide credentials in rtsp://user:pass@host URLs before logging."""
    s = str(src)
    return s.split("://")[0] + "://***@" + s.split("@", 1)[1] if "@" in s else s
