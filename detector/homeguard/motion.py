import cv2
import numpy as np


class Motion:
    """Changed-pixel fraction between consecutive analysed frames, so a sleeping pet is not 'chewing'.

    When the camera itself moves, `room` says how the room moved in the picture (a 3x3 matrix on 0..1 coordinates), and
    only movement beyond that counts.
    """

    def __init__(self, width: int = 320, threshold: int = 25):
        self.width, self.threshold = width, threshold
        self.prev: np.ndarray | None = None
        self.mask: np.ndarray | None = None

    def update(self, frame: np.ndarray, room: np.ndarray | None = None) -> None:
        h, w = frame.shape[:2]
        small = cv2.resize(frame, (self.width, round(h * self.width / w)))
        gray = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), (5, 5), 0)
        if self.prev is not None and self.prev.shape == gray.shape:
            if room is None or np.allclose(room, np.eye(3), atol=1e-4):
                self.mask = cv2.absdiff(gray, self.prev) > self.threshold
            else:
                self.mask = self._beyond(gray, self.prev, room)
        self.prev = gray

    def _beyond(self, gray: np.ndarray, prev: np.ndarray, room: np.ndarray) -> np.ndarray:
        h, w = gray.shape
        size = np.diag([w, h, 1.0])
        m = (size @ room @ np.linalg.inv(size))[:2]
        moved = cv2.warpAffine(prev, m, (w, h))
        seen = cv2.erode(cv2.warpAffine(np.full_like(prev, 255), m, (w, h)), np.ones((5, 5), np.uint8)) == 255
        # Sharp edges never line up exactly, so a pixel may match any neighbour within one pixel
        near = np.ones((3, 3), np.uint8)
        over, under = cv2.subtract(gray, cv2.dilate(moved, near)), cv2.subtract(cv2.erode(moved, near), gray)
        return (cv2.max(over, under) > self.threshold) & seen

    def __call__(self, box) -> float:
        if self.mask is None:
            return 0.0
        h, w = self.mask.shape
        x1, y1, x2, y2 = int(box[0] * w), int(box[1] * h), int(np.ceil(box[2] * w)), int(np.ceil(box[3] * h))
        region = self.mask[y1:y2, x1:x2]
        return float(region.mean()) if region.size else 0.0
