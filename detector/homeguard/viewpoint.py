"""Notice when a camera has been moved, and work out how its zones must move to stay on the furniture.

Zones are fractions of the picture, so they know nothing about the room. This keeps a small picture of the view the
zones belong to and matches its background to the current one (ORB features, RANSAC homography). People and pets
move on their own, so their boxes are left out, and a move counts only once the camera is still again.
"""

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from .rules import Box, Zone

WIDTH = 640
MIN_FEATURES = 80  # a view with fewer (dark, blank wall) can't be matched
MIN_INLIERS = 25
MIN_SPREAD = 0.1  # matched points must cover this much of the picture, so one moving thing can't pass for the room
MOVED = 0.02  # zone corners off by more than this fraction of the picture
STILL = 0.01  # two checks agreeing this closely mean the camera has stopped
LOST_CHECKS = 20

Points = tuple[tuple[float, float], ...]


def key(zones: dict[str, Points]) -> str:
    """Names the view a set of zones belongs to: changed zones start from a new reference picture."""
    return hashlib.sha256(repr(sorted(zones.items())).encode()).hexdigest()[:16]


def corners(zones: tuple[Zone, ...]) -> dict[str, Points]:
    return {z.id: tuple((float(x), float(y)) for x, y in z.points) for z in zones}


def shift(m: np.ndarray, points) -> Points | None:
    """Points (0..1) after homography `m`, or None if it throws them far away, which no real camera move does."""
    p = np.c_[np.asarray(points, float), np.ones(len(points))] @ m.T
    if (p[:, 2] < 0.2).any():
        return None
    xy = p[:, :2] / p[:, 2:]
    return None if (np.abs(xy - 0.5) > 2.5).any() else tuple((round(float(x), 4), round(float(y), 4)) for x, y in xy)


@dataclass
class Viewpoint:
    """Call `check` about once a second. It returns "ok", "lost", None (not sure yet) or the homography of a move."""

    folder: Path
    camera_id: str
    zones: dict[str, Points]
    _last: np.ndarray | None = None  # where the previous check put the zone corners
    _misses: int = 0
    _ref: tuple | None = field(default=None, init=False)

    def __post_init__(self) -> None:
        self._orb = cv2.ORB_create(1000)  # type: ignore[attr-defined]
        self._matcher = cv2.BFMatcher(cv2.NORM_HAMMING)
        saved = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE) if (path := self._path(self.zones)).is_file() else None
        if saved is not None:
            self._ref = self._features(saved, ())

    def _path(self, zones: dict[str, Points]) -> Path:
        return self.folder / f"{self.camera_id}-{key(zones)}.png"

    def remember(self, frame: np.ndarray, zones: dict[str, Points]) -> None:
        """Save this frame as the view that `zones` belong to, replacing the camera's older one."""
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self._path(zones)
        cv2.imwrite(str(path), self._small(frame))
        for old in self.folder.glob(f"{self.camera_id}-*.png"):
            if old != path:
                old.unlink(missing_ok=True)

    @staticmethod
    def _small(frame: np.ndarray) -> np.ndarray:
        h, w = frame.shape[:2]
        small = cv2.resize(frame, (WIDTH, round(h * WIDTH / w)), interpolation=cv2.INTER_AREA)
        return cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)

    def _features(self, gray: np.ndarray, boxes: tuple[Box, ...]) -> tuple | None:
        h, w = gray.shape
        mask = np.full((h, w), 255, np.uint8)
        for x1, y1, x2, y2 in boxes:
            mask[int(y1 * h) : int(np.ceil(y2 * h)), int(x1 * w) : int(np.ceil(x2 * w))] = 0
        points, desc = self._orb.detectAndCompute(gray, mask)
        if len(points) < MIN_FEATURES:
            return None
        return np.array([p.pt for p in points]) / (w, h), desc

    def _match(self, now: tuple) -> np.ndarray | None:
        """Homography from the reference view to this one, in 0..1 coordinates."""
        assert self._ref is not None
        pairs = [m for m in self._matcher.knnMatch(self._ref[1], now[1], k=2) if len(m) == 2]
        good = [a for a, b in pairs if a.distance < 0.75 * b.distance]
        if len(good) < MIN_INLIERS:
            return None
        src, dst = self._ref[0][[g.queryIdx for g in good]], now[0][[g.trainIdx for g in good]]
        m, ok = cv2.findHomography(src, dst, cv2.RANSAC, 4 / WIDTH)
        if m is None or ok.sum() < max(MIN_INLIERS, 0.4 * len(good)):
            return None
        spread = np.ptp(dst[ok.ravel() == 1], axis=0)
        return m if spread[0] * spread[1] >= MIN_SPREAD else None

    def check(self, frame: np.ndarray, boxes: tuple[Box, ...] = ()) -> np.ndarray | str | None:
        now = self._features(self._small(frame), boxes)
        if self._ref is None:
            if now is not None:
                self._ref = now
                self.remember(frame, self.zones)
                return "ok"
            return None
        m = self._match(now) if now is not None else None
        moved = [shift(m, p) for p in self.zones.values()] if m is not None else [None]
        if any(p is None for p in moved):
            self._last, self._misses = None, self._misses + 1
            return "lost" if self._misses >= LOST_CHECKS else None
        self._misses = 0
        at = np.concatenate([np.array(p) for p in moved])
        before, self._last = self._last, at
        if np.abs(at - np.concatenate([np.array(p) for p in self.zones.values()])).max() <= MOVED:
            return "ok"
        return m if before is not None and np.abs(at - before).max() <= STILL else None
