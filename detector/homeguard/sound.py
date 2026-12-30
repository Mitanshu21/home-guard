"""Listen for a crying baby, next to the video and independent of it.

YAMNet (Google, Apache 2.0) scores about a second of sound at a time in a few milliseconds on a CPU. A camera without
sound works as before: its listener finds nothing, says so once and looks again now and then.
"""

import logging
import os
import subprocess
import threading
from collections import deque
from collections.abc import Callable

import numpy as np

from .onnx import weights
from .settings import Settings

log = logging.getLogger(__name__)
RATE = 16000
WINDOW = 15600  # samples YAMNet looks at
HOP = 7680  # samples between looks, 0.48 s
CRY = [19, 20]  # YAMNet's "Crying, sobbing" and "Baby cry, infant cry"
LOUD, LAST = 5, 10  # crying: this many of the last looks sound like it, so 2.4 of the last 4.8 s
KEEP_S = 30  # sound kept for a clip
RETRY_S, RETRY_MAX_S = 5.0, 300.0
Score = Callable[[np.ndarray], float]


class CrySound:
    """How much a second of sound is like crying, 0 to 1. Shared by all cameras."""

    def __init__(self, s: Settings):
        import onnxruntime as ort

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1
        self.session = ort.InferenceSession(
            str(weights("yamnet", s.models_dir)), opts, providers=["CPUExecutionProvider"]
        )

    def __call__(self, sound: np.ndarray) -> float:
        scores = self.session.run(None, {"waveform": sound.astype(np.float32) / 32768})[0]
        return float(scores[:, CRY].max())


class Ears:
    """One camera's sound: feed it 16-bit samples, ask it whether there is crying."""

    def __init__(self, score: Score, threshold: float):
        self.score, self.threshold = score, threshold
        self.reset()

    def reset(self) -> None:
        self._sound: deque[np.ndarray] = deque(maxlen=KEEP_S * RATE // HOP)
        self._scores: deque[float] = deque(maxlen=LAST)

    def hear(self, samples: np.ndarray) -> None:
        self._sound.append(samples)
        recent = np.concatenate(list(self._sound)[-3:])[-WINDOW:]
        if len(recent) == WINDOW:
            self._scores.append(self.score(recent))

    def crying(self) -> float | None:
        """How sure, or None when nobody is crying."""
        loud = [v for v in list(self._scores) if v >= self.threshold]
        return float(np.mean(loud)) if len(loud) >= LOUD else None

    def last(self, seconds: float) -> bytes:
        kept = list(self._sound)
        return np.concatenate(kept)[-int(seconds * RATE) :].tobytes() if kept else b""


class Listener(threading.Thread):
    """Reads one camera's sound with FFmpeg on a connection of its own, so the video never waits for it.

    `on` is None until known, then whether the camera sends sound. No sound counts only while there is video: a camera
    that is off says nothing about its microphone.
    """

    def __init__(self, source: str, ears: Ears, stop: threading.Event, video: Callable[[], bool]):
        super().__init__(name="listener", daemon=True)
        self.source, self.ears, self.stopped, self.video = source, ears, stop, video
        self.on: bool | None = None

    def run(self) -> None:
        wait = RETRY_S
        while not self.stopped.is_set():
            if not self.video():  # nothing to ask a camera that is off
                self.stopped.wait(1)
                continue
            try:
                heard = self._listen()
            except Exception:
                log.exception("listening failed")
                heard = False
            if heard:
                wait = RETRY_S
            elif self.video():
                self.on = False
            self.stopped.wait(wait)
            wait = min(wait * 2, RETRY_MAX_S) if self.on is False else RETRY_S

    def _listen(self) -> bool:
        """Returns when the sound ends, with whether there was any."""
        heard = False
        with subprocess.Popen(command(self.source), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as p:
            assert p.stdout
            while not self.stopped.is_set() and len(data := p.stdout.read(HOP * 2)) == HOP * 2:
                self.ears.hear(np.frombuffer(data, np.int16))
                heard = self.on = True
            p.kill()
        self.ears.reset()
        return heard


def command(source: str) -> list[str]:
    if os.path.isfile(source):
        read = ["-re", "-stream_loop", "-1"]
    elif source.startswith("rtsp"):  # give up after 10 s without data
        read = ["-rtsp_transport", "tcp", "-allowed_media_types", "audio", "-timeout", "10000000"]
    else:
        read = ["-rw_timeout", "10000000"]
    pcm = ["-vn", "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"]
    return ["ffmpeg", "-nostdin", "-loglevel", "quiet", *read, "-i", source, *pcm]
