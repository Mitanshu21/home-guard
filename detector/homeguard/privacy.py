"""Blur faces before anything is stored, shown or sent: previews, snapshots, clips and the confirm model's crops."""

import threading

import cv2
import numpy as np

from .onnx import weights
from .settings import Settings

MARGIN = 0.25  # grow each face box so hair and chin are covered too


class FaceBlur:
    """OpenCV's YuNet face detector (MIT), then a pixelation strong enough that a face can't be recognised."""

    def __init__(self, s: Settings):
        self.net = cv2.FaceDetectorYN.create(str(weights("yunet", s.models_dir)), "", (320, 320), 0.5)
        self._lock = threading.Lock()

    def __call__(self, frame: np.ndarray) -> np.ndarray:
        h, w = frame.shape[:2]
        with self._lock:
            self.net.setInputSize((w, h))
            _, faces = self.net.detect(frame)
        if faces is None:
            return frame
        out = frame.copy()
        for x, y, fw, fh in faces[:, :4]:
            x1, y1 = max(int(x - MARGIN * fw), 0), max(int(y - MARGIN * fh), 0)
            x2, y2 = min(int(x + (1 + MARGIN) * fw), w), min(int(y + (1 + MARGIN) * fh), h)
            if x2 > x1 and y2 > y1:
                roi = out[y1:y2, x1:x2]
                small = cv2.resize(roi, (6, 6), interpolation=cv2.INTER_AREA)
                out[y1:y2, x1:x2] = cv2.resize(small, (x2 - x1, y2 - y1), interpolation=cv2.INTER_NEAREST)
        return out
