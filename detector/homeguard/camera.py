import logging
import os
import socket
import threading
import time
from collections.abc import Iterator
from urllib.parse import urlsplit

import cv2
import numpy as np

os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")  # steadier RTSP over Wi-Fi
log = logging.getLogger(__name__)
Frames = Iterator[tuple[float, np.ndarray]]
RETRY_S, RETRY_MAX_S = 2.0, 30.0
ANSWER_S = 30.0  # go2rtc answers once it has reached the camera, which can take a while
OPEN_MS = 15_000  # waiting for a full picture can take 10 s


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
        wait = RETRY_S
        while not stop.is_set():
            try:
                line = _call(src)
            except OSError as e:
                log.warning("camera does not answer", extra={"source": _redact(src), "error": str(e)})
                stop.wait(RETRY_S)
                continue
            cap = _open(src)
            if line:
                line.close()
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
                # One that answers but sends no picture holds up the others each time: try it less and less often.
                wait = RETRY_S if before else min(wait * 2, RETRY_MAX_S)
                stop.wait(wait)

    threading.Thread(target=reader, daemon=True).start()
    due = 0.0
    while not stop.is_set():
        if not fresh.wait(0.5) or stop.wait(max(0.0, due - time.monotonic())):
            continue
        fresh.clear()
        due = max(due, time.monotonic() - 1 / fps) + 1 / fps  # keeps the average at `fps`, whatever the analysis takes
        yield latest[0]


def _call(src: str | int) -> socket.socket | None:
    """Ask an RTSP camera for its stream before OpenCV does, and raise OSError if it is not there.

    OpenCV opens one stream at a time, so waiting there for a camera that is off would keep all others from connecting.
    Keep the returned connection until the stream is open: go2rtc then stays connected to the camera in between.
    """
    url = urlsplit(str(src))
    if url.scheme != "rtsp" or not url.hostname:
        return None
    line = socket.create_connection((url.hostname, url.port or 554), timeout=ANSWER_S)
    try:
        address = url._replace(netloc=url.netloc.rpartition("@")[2]).geturl()
        line.sendall(f"DESCRIBE {address} RTSP/1.0\r\nCSeq: 1\r\nAccept: application/sdp\r\n\r\n".encode())
        status = line.recv(1024).split(b"\r\n")[0].decode(errors="replace")
        # Only these mean there is no picture. 401 asks for the password, which OpenCV sends.
        if not status or " 404 " in status or " 5" in status[:10]:
            raise ConnectionError(status or "closed the connection")
    except OSError:
        line.close()
        raise
    return line


def _open(src: str | int) -> cv2.VideoCapture:
    """One decoder thread: FFmpeg holds back a frame per thread, which on 15 cores puts a 5 fps phone 3 s behind."""
    if isinstance(src, int):
        return cv2.VideoCapture(src)
    return cv2.VideoCapture(src, cv2.CAP_FFMPEG, [cv2.CAP_PROP_N_THREADS, 1, cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, OPEN_MS])


def _redact(src: str | int) -> str:
    """Hide credentials in rtsp://user:pass@host URLs before logging."""
    s = str(src)
    return s.split("://")[0] + "://***@" + s.split("@", 1)[1] if "@" in s else s
