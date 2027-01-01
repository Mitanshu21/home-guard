import socket
import threading
import time

import numpy as np
import pytest

from homeguard import camera


class Capture:
    """A camera sending 50 pictures a second, each one numbered."""

    def __init__(self):
        self.n = 0

    def read(self):
        time.sleep(0.02)
        self.n += 1
        return True, np.full((2, 2), self.n)

    def release(self):
        pass


def test_a_stream_gives_the_newest_frame_with_its_arrival_time_at_the_asked_rate(monkeypatch):
    monkeypatch.setattr(camera, "_open", lambda src: Capture())
    monkeypatch.setattr(camera, "_call", lambda src: None)
    stop, ages, numbers = threading.Event(), [], []
    start = time.monotonic()
    for t, frame in camera._stream("rtsp://x", 10, stop):
        ages.append(time.monotonic() - t)
        numbers.append(int(frame[0, 0]))
        time.sleep(0.05)  # the analysis must not lower the rate
        if len(numbers) == 10:
            break
    took = time.monotonic() - start
    stop.set()
    assert 0.8 < took < 1.3
    assert max(ages) < 0.1  # never a frame that waited in a queue
    assert numbers == sorted(set(numbers))


def test_no_frames_ends_when_stopped(monkeypatch):
    monkeypatch.setattr(
        camera, "_open", lambda src: type("Dead", (), {"read": lambda s: (False, None), "release": lambda s: 0})()
    )
    monkeypatch.setattr(camera, "_call", lambda src: None)
    stop = threading.Event()
    threading.Timer(0.2, stop.set).start()
    assert list(camera._stream("rtsp://x", 5, stop)) == []


@pytest.fixture
def server():
    """A camera that gives one fixed answer. Returns its address and what it was asked."""
    with socket.create_server(("127.0.0.1", 0)) as listening:
        asked: list[bytes] = []

        def start(answer: bytes) -> tuple[str, list[bytes]]:
            def serve() -> None:
                conn, _ = listening.accept()
                asked.append(conn.recv(1024))
                conn.sendall(answer)
                conn.close()

            threading.Thread(target=serve, daemon=True).start()
            return f"rtsp://user:secret@127.0.0.1:{listening.getsockname()[1]}/hall?video", asked

        yield start


@pytest.mark.parametrize("answer", [b"RTSP/1.0 404 Not Found\r\n\r\n", b"RTSP/1.0 503 Unavailable\r\n\r\n", b""])
def test_a_camera_that_is_off_never_reaches_opencv_which_opens_one_stream_at_a_time(server, monkeypatch, answer):
    opened = []
    monkeypatch.setattr(camera, "_open", opened.append)
    stop = threading.Event()
    threading.Timer(0.3, stop.set).start()
    assert list(camera._stream(server(answer)[0], 5, stop)) == []
    assert opened == []


@pytest.mark.parametrize("answer", [b"RTSP/1.0 200 OK\r\nCSeq: 1\r\n\r\n", b"RTSP/1.0 401 Unauthorized\r\n\r\n"])
def test_a_camera_that_answers_is_opened_and_the_first_question_has_no_password(server, answer):
    url, asked = server(answer)
    line = camera._call(url)
    assert line
    line.close()
    assert asked[0].startswith(b"DESCRIBE rtsp://127.0.0.1:") and b"/hall?video RTSP/1.0\r\n" in asked[0]
    assert b"secret" not in asked[0]


def test_other_sources_are_opened_without_asking():
    assert camera._call(0) is None and camera._call("http://phone:8080/video") is None
