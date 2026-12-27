import cv2
import numpy as np


class Motion:
    """Changed-pixel fraction between consecutive analysed frames, so a sleeping pet is not 'chewing'."""

    def __init__(self, width: int = 320, threshold: int = 25):
        self.width, self.threshold = width, threshold
        self.prev: np.ndarray | None = None
        self.mask: np.ndarray | None = None

    def update(self, frame: np.ndarray) -> None:
        h, w = frame.shape[:2]
        small = cv2.resize(frame, (self.width, round(h * self.width / w)))
        gray = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), (5, 5), 0)
        if self.prev is not None and self.prev.shape == gray.shape:
            self.mask = cv2.absdiff(gray, self.prev) > self.threshold
        self.prev = gray

    def __call__(self, box) -> float:
        if self.mask is None:
            return 0.0
        h, w = self.mask.shape
        x1, y1, x2, y2 = int(box[0] * w), int(box[1] * h), int(np.ceil(box[2] * w)), int(np.ceil(box[3] * h))
        region = self.mask[y1:y2, x1:x2]
        return float(region.mean()) if region.size else 0.0
