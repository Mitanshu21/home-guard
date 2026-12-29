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
    latest: list[tuple[float, np.ndarray]] = []  # the newest frame and when it arrived
    fresh = threading.Event()

    def reader() -> None:
        while not stop.is_set():
            cap = _open(src)
            before = None
            while not stop.is_set():
                ok, frame = cap.read()
                if not ok:
                    break
                now = time.monotonic()
                # FFmpeg knows an RTSP picture is complete only when the next one starts, so this one came in back then.
                latest[:] = [(before if before and str(src).startswith("rtsp") else now, frame)]
                before = now
                fresh.set()
            cap.release()
            if not stop.is_set():
                log.warning("camera stream lost, reconnecting", extra={"source": _redact(src)})
                stop.wait(2)

    threading.Thread(target=reader, daemon=True).start()
    due = 0.0
    while not stop.is_set():
        if not fresh.wait(0.5) or stop.wait(max(0.0, due - time.monotonic())):
            continue
        fresh.clear()
        due = max(due, time.monotonic() - 1 / fps) + 1 / fps  # keeps the average at `fps`, whatever the analysis takes
        yield latest[0]


def _open(src: str | int) -> cv2.VideoCapture:
    """One decoder thread: FFmpeg holds back a frame per thread, which on 15 cores puts a 5 fps phone 3 s behind."""
    if isinstance(src, int):
        return cv2.VideoCapture(src)
    return cv2.VideoCapture(src, cv2.CAP_FFMPEG, [cv2.CAP_PROP_N_THREADS, 1])


def _redact(src: str | int) -> str:
    """Hide credentials in rtsp://user:pass@host URLs before logging."""
    s = str(src)
    return s.split("://")[0] + "://***@" + s.split("@", 1)[1] if "@" in s else s
