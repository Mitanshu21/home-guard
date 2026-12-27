import logging
import os
import threading
import time
from collections.abc import Iterator

import cv2
import numpy as np

os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")  # steadier RTSP over Wi-Fi
log = logging.getLogger(__name__)


def _source(src):
    return int(src) if str(src).isdigit() else src


def frames(source, fps: float) -> Iterator[tuple[float, np.ndarray]]:
    """Yield (seconds, frame) at about `fps`. Files run on video time; live feeds always give the newest frame."""
    src = _source(source)
    if isinstance(src, str) and os.path.isfile(src):
        yield from _file(src, fps)
    else:
        yield from _live(src, fps)


def _file(path: str, fps: float):
    cap = cv2.VideoCapture(path)
    video_fps = cap.get(cv2.CAP_PROP_FPS) or fps
    step, i = max(1, round(video_fps / fps)), 0
    while cap.grab():
        if i % step == 0:
            ok, frame = cap.retrieve()
            if ok:
                yield i / video_fps, frame
        i += 1
    cap.release()


def _live(src, fps: float):
    latest: list = [None]
    stop = threading.Event()

    def reader():
        while not stop.is_set():
            cap = cv2.VideoCapture(src)
            while not stop.is_set():
                ok, frame = cap.read()
                if not ok:
                    break
                latest[0] = frame
            cap.release()
            if not stop.is_set():
                log.warning("camera stream lost, reconnecting in 2 s")
                time.sleep(2)

    threading.Thread(target=reader, daemon=True).start()
    try:
        while True:
            time.sleep(1 / fps)
            frame, latest[0] = latest[0], None
            if frame is not None:
                yield time.monotonic(), frame
    finally:
        stop.set()
