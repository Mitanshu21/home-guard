"""Keep zones on the things they were drawn on while the camera or the things themselves move.

Two trackers check each other on a small grey copy of every analysed frame:

* optical flow carries each zone from one frame to the next, from the points inside it. Where a zone is too plain for
  that (a white table) it moves with the rest of the room instead.
* a few times a second the zone's look from when it was drawn is searched in the whole frame (ORB features), or for
  things with few details, like a closed laptop, compared at the likely places. A match removes the drift flow collects
  and finds a zone again after it was hidden, out of the picture or lost.

A zone neither can place is `lost`: it stays where it was last seen, still alerting there, until its look is found.
Pet and child boxes are left out, because they move on their own.
"""

import logging
import math
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path

import cv2
import numpy as np

from .rules import Box, Zone

log = logging.getLogger(__name__)
WIDTH = 640
CHECK_EVERY = 5  # frames between searches for the zones' looks; every frame while one is lost
SEARCH_S = 10.0  # after this long lost, search at the normal pace again to save CPU
PLAIN = 5  # grey levels a zone and its outline must vary by, or it looks like any wall and can only move with the room
MIN_ROOM = 80  # a picture with fewer (dark, blank wall) can't be recognised later
STILL_PX = 0.3  # flow below this is noise, not movement
SNAP_PX = 2.0  # a search result this close to where the zone already is changes nothing
UNSEEN_S = 1.0  # a zone that moved through the room without its look being confirmed this long has strayed
ALIKE = 0.6  # correlation with its look from which a place counts as showing the zone
EDGE = 6  # pixels around a zone that belong to its look, so its outline counts
SURE = 0.8  # the same, where nothing else says that it moved
REACH = 16  # pixels around a likely place that are compared too
SETTLE_S = 2.0  # seconds without movement before a zone's new place is stored
SETTLED_PX = 4.0
STORE = 0.01  # stored places are updated when off by more than this fraction of the picture
NEW_LOOK_S = 60.0  # neither zone nor room recognised this long in a steady view (day to night): learn the new look
STILLS = 300  # the zone editor's pictures kept, one a second: a zone is drawn on a still, not on the current frame

Points = tuple[tuple[float, float], ...]
IDENTITY = np.eye(2, 3)


def shrink(frame: np.ndarray) -> np.ndarray:
    h, w = frame.shape[:2]
    small = cv2.resize(frame, (WIDTH, max(1, round(h * WIDTH / w))), interpolation=cv2.INTER_AREA)
    return cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)


def _apply(m: np.ndarray, at: np.ndarray) -> np.ndarray:
    return cv2.transform(at[None], m)[0]


def _off(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.abs(a - b).max())


def _similar(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """The move, turn and scaling that takes corners `a` closest to corners `b`, as a 2x3 matrix."""
    ca, cb = a.mean(0), b.mean(0)
    (x, y), (u, v) = (a - ca).T.astype(float), (b - cb).T.astype(float)
    size = max(1e-6, float((x * x + y * y).sum()))
    c, s = float((x * u + y * v).sum()) / size, float((x * v - y * u).sum()) / size
    turn = np.array([[c, -s], [s, c]])
    return np.c_[turn, cb - turn @ ca]


def _mask(shape: tuple[int, int], area: np.ndarray | None, boxes: Iterable[Box]) -> np.ndarray:
    h, w = shape
    mask = np.full((h, w), 255 if area is None else 0, np.uint8)
    if area is not None:
        cv2.fillPoly(mask, [np.int32(np.clip(area, -4 * WIDTH, 4 * WIDTH))], 255)  # type: ignore[list-item]
    for x1, y1, x2, y2 in boxes:
        mask[max(0, int(y1 * h)) : math.ceil(y2 * h), max(0, int(x1 * w)) : math.ceil(x2 * w)] = 0
    return mask


@dataclass(eq=False)
class Scene:
    """The current picture as zones' looks are compared with it: a little blurred, without the pets and children."""

    gray: np.ndarray
    clear: np.ndarray  # 255 where nothing is known to stand in front

    @classmethod
    def of(cls, gray: np.ndarray, boxes: Iterable[Box]) -> "Scene":
        return cls(cv2.GaussianBlur(gray, (5, 5), 0), _mask(gray.shape, None, boxes))  # type: ignore[arg-type]


def _corners(gray: np.ndarray, mask: np.ndarray, most: int) -> np.ndarray:
    found = cv2.goodFeaturesToTrack(gray, most, 0.01, 6, mask=mask)
    return np.empty((0, 1, 2), np.float32) if found is None else found


def _spread_corners(gray: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """Corners from every part of the picture, or a person in a patterned shirt has more of them than the room."""
    h, w = gray.shape
    rows = [slice(i * h // 3, (i + 1) * h // 3) for i in range(3)]
    tiles = [(row, slice(i * w // 5, (i + 1) * w // 5)) for row in rows for i in range(5)]
    return np.concatenate([_corners(gray[t], mask[t], 20) + np.float32([t[1].start, t[0].start]) for t in tiles])


def _edges(gray: np.ndarray) -> np.ndarray:
    g = cv2.GaussianBlur(gray, (5, 5), 0)
    e = cv2.magnitude(cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1))
    return np.minimum(e, 4 * e.mean() + 1)


def same_place(a: np.ndarray, b: np.ndarray) -> bool:
    """Whether two pictures show the same view though the light changed: their edges line up, and only unshifted."""
    if a.shape != b.shape:
        return False
    ea, eb = _edges(a), _edges(b)

    def alike(dx: int, dy: int) -> float:
        inner = ea[12:-12, 12:-12]
        other = eb[12 + dy : eb.shape[0] - 12 + dy, 12 + dx : eb.shape[1] - 12 + dx]
        return float(np.corrcoef(inner.ravel(), other.ravel())[0, 1]) if inner.std() and other.std() else 0.0

    here = alike(0, 0)
    return here > 0.35 and all(here > alike(*d) + 0.1 for d in ((8, 0), (-8, 0), (0, 8), (0, -8)))


@dataclass(eq=False)
class Picture:
    """A small grey frame and the features that recognise it."""

    gray: np.ndarray
    boxes: tuple[Box, ...] = ()
    points: np.ndarray = field(init=False)
    desc: np.ndarray | None = field(init=False)

    def __post_init__(self) -> None:
        self.points, self.desc = self.features(None)

    def features(self, area: np.ndarray | None) -> tuple[np.ndarray, np.ndarray | None]:
        orb = cv2.ORB_create(1500)  # type: ignore[attr-defined]
        found, desc = orb.detectAndCompute(self.gray, _mask(self.gray.shape, area, self.boxes))  # type: ignore[arg-type]
        return np.array([p.pt for p in found], np.float32).reshape(-1, 2), desc

    @property
    def clear(self) -> bool:
        return len(self.points) >= MIN_ROOM


def _pairs(points: np.ndarray, desc: np.ndarray | None, now: Picture) -> tuple[np.ndarray, np.ndarray]:
    """Matching points of a look and the current picture. Repeating patterns match twice and are dropped."""
    if desc is None or now.desc is None or len(desc) < 2 or len(now.desc) < 2:
        return np.empty((0, 2), np.float32), np.empty((0, 2), np.float32)
    near = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(desc, now.desc, k=2)
    good = [p[0] for p in near if len(p) == 2 and p[0].distance < 0.75 * p[1].distance]
    return points[[g.queryIdx for g in good]], now.points[[g.trainIdx for g in good]]


@dataclass(eq=False)
class Look:
    """What a zone looked like in one picture, and where it was there."""

    picture: Picture
    at: np.ndarray

    def __post_init__(self) -> None:
        self.points, self.desc = self.picture.features(self.at)
        x, y, w, h = cv2.boundingRect(self.at)
        side = max(w, h) + 2 * EDGE
        self._scale = min(1.0, 160 / side)
        size = (max(1, round((w + 2 * EDGE) * self._scale)), max(1, round((h + 2 * EDGE) * self._scale)))
        # small picture <- patch: the patch shows the zone and a little of what is around it, for its outline
        s = self._scale
        self._to_patch = np.array([[s, 0, -(x - EDGE) * s], [0, s, -(y - EDGE) * s]])
        corners = np.int32(_apply(self._to_patch, self.at))
        self._mask = cv2.fillPoly(np.zeros(size[::-1], np.uint8), [corners], 255)  # type: ignore[list-item]
        self._mask = cv2.dilate(self._mask, np.ones((3, 3), np.uint8), iterations=max(1, round(EDGE * self._scale)))
        shape = self.picture.gray.shape
        self._mask[self._warp(np.full(shape, 255, np.uint8), self._to_patch, size) < 255] = 0
        self._patch = self._warp(cv2.GaussianBlur(self.picture.gray, (5, 5), 0), self._to_patch, size)
        self.plain = not self._mask.any() or bool(self._patch[self._mask > 0].std() < PLAIN)

    @staticmethod
    def _warp(img: np.ndarray, m: np.ndarray, size: tuple[int, int]) -> np.ndarray:
        return cv2.warpAffine(img, m, size, flags=cv2.INTER_AREA)

    def compare(self, scene: Scene, at: np.ndarray) -> tuple[float, float, np.ndarray]:
        """How much the picture looks like the zone (-1..1) at this place, and at the best one within REACH pixels."""
        m = _similar(at, self.at)
        if not 0.3 < math.hypot(m[0, 0], m[1, 0]) < 3:
            return 0.0, 0.0, at
        r = max(1, round(REACH * self._scale))
        m = (np.vstack([self._to_patch, [0, 0, 1]]) @ np.vstack([m, [0, 0, 1]]))[:2] + [[0, 0, r], [0, 0, r]]
        h, w = self._patch.shape
        size = (w + 2 * r, h + 2 * r)
        there = self._warp(scene.clear, m, size)[r : r + h, r : r + w] == 255
        mask = np.where(there, self._mask, 0).astype(np.uint8)
        if mask.any() and (mask > 0).sum() >= 0.5 * max(1, (self._mask > 0).sum()):
            if self._patch[mask > 0].std() < PLAIN:  # the same grey everywhere would match any wall
                return 0.0, 0.0, at
            found = cv2.matchTemplate(self._warp(scene.gray, m, size), self._patch, cv2.TM_CCOEFF_NORMED, mask=mask)
            found = np.where(np.isfinite(found), found, 0)
            _, best, _, (bx, by) = cv2.minMaxLoc(found)
            here = float(found[r, r])
            if best < here + 0.05:  # someone in front of it changes the score a little everywhere
                return here, here, at
            back = cv2.invertAffineTransform(m)
            return here, float(best), (at + back[:, :2] @ (bx - r, by - r)).astype(np.float32)
        return 0.0, 0.0, at

    def align(self, scene: Scene, at: np.ndarray) -> np.ndarray:
        """The place turned and scaled to fit the look exactly: flow drifts in those too, a little every frame."""
        start = _similar(self.at, at) @ np.linalg.inv(np.vstack([self._to_patch, [0, 0, 1]]))
        stop = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 15, 1e-4)
        area = cv2.dilate(_mask(scene.gray.shape, at, ()), np.ones((2 * EDGE + 1,) * 2, np.uint8))  # type: ignore[arg-type]
        area = cv2.min(area, scene.clear)
        try:
            _, fit = cv2.findTransformECC(
                self._patch, scene.gray, start.astype(np.float32), cv2.MOTION_AFFINE, stop, area, 1
            )
        except cv2.error:  # it didn't converge
            return at
        exact = _apply(np.float64(fit), _apply(self._to_patch, self.at))
        exact = _apply(_similar(self.at, exact), self.at).astype(np.float32)  # a zone isn't squashed or slanted
        return exact if self.compare(scene, exact)[0] > self.compare(scene, at)[0] + 0.005 else at

    def find(self, now: Picture) -> np.ndarray | None:
        src, dst = _pairs(self.points, self.desc, now)
        if len(src) < 12:
            return None
        m, ok = cv2.estimateAffinePartial2D(src, dst, ransacReprojThreshold=4)
        if m is None or ok.sum() < max(12, 0.35 * len(src)) or not 0.3 < math.hypot(m[0, 0], m[1, 0]) < 3:
            return None
        # points along one line, or in one corner of a big zone, say too little about the rest of it
        if min(cv2.minAreaRect(src[ok.ravel() == 1])[1]) < 0.15 * min(cv2.minAreaRect(self.at)[1]):
            return None
        return _apply(m, self.at)

    def find_room(self, now: Picture) -> np.ndarray | None:
        """Where the zone is if it still stands where it stood in the room."""
        src, dst = _pairs(self.picture.points, self.picture.desc, now)
        if len(src) < 25:
            return None
        m, ok = cv2.findHomography(src, dst, cv2.RANSAC, 4)
        if m is None or ok.sum() < max(25, 0.4 * len(src)):
            return None
        spread = np.ptp(dst[ok.ravel() == 1], axis=0) / now.gray.shape[::-1]
        if spread[0] * spread[1] < 0.1:  # one moving thing can't pass for the room
            return None
        p = np.c_[self.at, np.ones(len(self.at))] @ m.T
        if (p[:, 2] < 0.2).any():
            return None
        at = (p[:, :2] / p[:, 2:]).astype(np.float32)
        return None if (np.abs(at) > 3 * WIDTH).any() else at


@dataclass(eq=False)
class _Track:
    zone: Zone
    at: np.ndarray  # corners now, in pixels of the small picture
    known: deque[Points]  # places this zone had in the database; anything else is an edit
    looks: list[Look] = field(default_factory=list)  # the first, and the latest
    lost: bool = False
    doubt: bool = False  # something moved over it, or it moved and no longer looks like itself
    strayed: bool = False  # lost, and only its own look can end that
    lost_at: float = 0.0
    seen: float = 0.0  # when its own look, or for a plain zone the room, was last found
    room_seen: float = 0.0
    in_room: np.ndarray = field(init=False)  # where it would be had it stood still in the room since `seen`
    jump: np.ndarray | None = None
    rest: np.ndarray = field(init=False)
    rest_at: float = 0.0

    def __post_init__(self) -> None:
        self.in_room = self.rest = self.at

    @property
    def plain(self) -> bool:
        return all(look.plain for look in self.looks)

    def lose(self, t: float) -> None:
        if not self.lost:
            self.lost, self.lost_at = True, t

    def put(self, at: np.ndarray, t: float) -> None:
        if self.lost or _off(at, self.at) > SNAP_PX:
            self.at = at
        self.in_room, self.seen, self.lost, self.jump = self.at, t, False, None
        self.doubt = self.strayed = False


class Follower:
    """Follows one camera's zones. `step` takes every analysed frame and returns the zones where they are now."""

    def __init__(self, path: Path | None = None):
        self.path = path  # the zones' looks are kept here, so a restart finds zones that moved meanwhile
        self.room: np.ndarray | None = None  # how the room moved since the last frame, 0..1; None: unknown
        self._tracks: dict[str, _Track] = {}
        self._new: list[tuple[Zone, float | None]] = []
        self._stills: deque[tuple[int, bytes]] = deque(maxlen=STILLS)
        self._gray: np.ndarray | None = None
        self._boxes: tuple[Box, ...] = ()
        self._now: Picture | None = None
        self._frame = 0
        self._saved = self._load()

    # Zones in and out

    def set_zones(self, zones: Iterable[Zone]) -> None:
        """The zones as stored. One whose place we stored ourselves keeps being followed; others start anew."""
        old, self._tracks, self._new = self._tracks, {}, []
        for z in zones:
            track = old.get(z.id)
            if track and z.points in track.known:
                track.zone = z
                self._tracks[z.id] = track
            else:
                self._new.append((z, z.drawn_at))

    def add_still(self, second: int, frame: np.ndarray) -> None:
        """Remember a picture zones may be drawn on, by the clock second it was saved in."""
        self._stills.append((second, cv2.imencode(".jpg", shrink(frame), [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tobytes()))

    def lost(self, t: float, seconds: float) -> list[str]:
        return [k.zone.name for k in self._tracks.values() if k.lost and t - k.lost_at >= seconds]

    def settled(self, t: float) -> dict[str, tuple[Points, Points]]:
        """Zones that came to rest away from their stored place, as {id: (stored, new)}. Call `stored` after saving."""
        moved = {}
        for id_, k in self._tracks.items():
            if k.lost or t - k.rest_at < SETTLE_S or t - max(k.seen, k.room_seen) > SETTLE_S:
                continue
            now, before = self._out(k.at), k.known[-1]
            if _off(np.array(now), np.array(before)) > STORE:
                moved[id_] = (before, now)
        return moved

    def stored(self, places: dict[str, Points]) -> None:
        for id_, points in places.items():
            if k := self._tracks.get(id_):
                k.known.append(points)
                if self._gray is not None and k.looks:
                    look = Look(self._picture(), k.at)  # also shows the room around the zone's new place
                    k.looks = [k.looks[0], look] if look.picture.clear else k.looks
        self._save()

    # Following

    def step(self, t: float, frame: np.ndarray, boxes: Iterable[Box] = ()) -> tuple[Zone, ...]:
        gray, boxes = shrink(frame), tuple(boxes)
        before, hidden = self._gray, self._boxes + boxes
        self._gray, self._boxes, self._now = gray, boxes, None
        if before is not None and before.shape != gray.shape:  # the camera changed its picture shape
            before = None
        self.room = None
        if self._tracks and before is not None:
            self._flow(t, before, gray, hidden)
        for zone, drawn_at in self._new:
            self._start(zone, drawn_at, t)
        self._new = []
        if self._tracks:
            self._frame += 1
            just_lost = any(k.lost and t - k.lost_at < SEARCH_S for k in self._tracks.values())
            if just_lost or self._frame % CHECK_EVERY == 0:
                self._search(t)
        for k in self._tracks.values():
            if _off(k.at, k.rest) > SETTLED_PX:
                k.rest, k.rest_at = k.at, t
        return tuple(replace(k.zone, points=self._out(k.at), lost=k.lost) for k in self._tracks.values())

    def _out(self, at: np.ndarray) -> Points:
        assert self._gray is not None
        h, w = self._gray.shape
        return tuple((round(float(x) / w, 4), round(float(y) / h, 4)) for x, y in at)

    def _picture(self) -> Picture:
        assert self._gray is not None
        if self._now is None:
            self._now = Picture(self._gray, self._boxes)
        return self._now

    def _start(self, zone: Zone, drawn_at: float | None, t: float) -> None:
        assert self._gray is not None
        h, w = self._gray.shape
        at = np.array(zone.points, np.float32) * (w, h)
        at = at.astype(np.float32)
        track = _Track(zone, at, deque([zone.points], maxlen=5), seen=t, rest_at=t)
        self._tracks[zone.id] = track
        saved = self._saved.pop(zone.id, None)
        if saved and saved[0] == zone.points:  # restarted: things may have moved meanwhile
            track.looks = [look for look in saved[1] if look.picture.gray.shape == self._gray.shape]
        elif drawn_at is not None and (still := self._still(int(drawn_at))) is not None:
            known = (look.picture for k in self._tracks.values() for look in k.looks)
            picture = next((p for p in known if np.array_equal(p.gray, still)), None) or Picture(still)
            track.looks = [Look(picture, at)] if picture.clear else []
        if track.looks:
            track.lose(t)  # until the search of this same step finds it
            self._save()
        else:
            self._learn(track)

    def _still(self, second: int) -> np.ndarray | None:
        assert self._gray is not None
        for s, data in reversed(self._stills):
            if s == second:
                still = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE)
                return still if still is not None and still.shape == self._gray.shape else None
        return None

    def _learn(self, track: _Track) -> None:
        if self._picture().clear:  # else try again later: nothing can be recognised in the dark
            track.looks = [*track.looks[:1], Look(self._picture(), track.at)]
            self._save()

    def _flow(self, t: float, before: np.ndarray, gray: np.ndarray, hidden: tuple[Box, ...]) -> None:
        tracks = list(self._tracks.values())
        starts = [_spread_corners(before, _mask(before.shape, None, hidden))]  # type: ignore[arg-type]
        for k in tracks:
            if not k.plain:
                starts.append(_corners(before, _mask(before.shape, k.at, hidden), 150))  # type: ignore[arg-type]
        a = np.concatenate(starts)
        ok, b = np.zeros(len(a), bool), a
        if len(a):
            lk = {"winSize": (21, 21), "maxLevel": 4}
            b, there, _ = cv2.calcOpticalFlowPyrLK(before, gray, a, None, **lk)  # type: ignore[call-overload]
            c, back, _ = cv2.calcOpticalFlowPyrLK(gray, before, b, None, **lk)  # type: ignore[call-overload]
            ok = (there.ravel() == 1) & (back.ravel() == 1) & (np.linalg.norm((a - c)[:, 0], axis=1) < 1)
        fits, i = [], 0
        for part in starts:
            use = slice(i, i + len(part))
            fits.append(self._fit(a[use][ok[use]], b[use][ok[use]], 25 if not i else 12))
            i += len(part)
        room = fits.pop(0)
        if room is None and same_place(before, gray):  # a light went on, or night vision
            room = IDENTITY
        if room is not None:
            h, w = gray.shape
            size = np.diag([w, h, 1.0])
            self.room = np.linalg.inv(size) @ np.vstack([room, [0, 0, 1]]) @ size
        scene = None
        for k in tracks:
            m = None if k.plain else fits.pop(0)
            looks = [look for look in k.looks if not look.plain]
            if m is None:
                m = room
                if room is not None and looks:  # too few points inside, like a closed laptop: go by its outline
                    scene = scene or Scene.of(gray, self._boxes)
                    _, score, at = max((x.compare(scene, _apply(room, k.at)) for x in looks), key=lambda f: f[1])
                    if score >= SURE:
                        k.at, k.in_room = at, _apply(room, k.in_room)
                        continue
            elif room is not None and _off(own := _apply(m, k.at), with_room := _apply(room, k.at)) > STILL_PX:
                # It moved through the room, or someone walks past it: which place still looks like it?
                scene = scene or Scene.of(gray, self._boxes)
                score = max(look.compare(scene, own)[0] for look in looks)
                if score < ALIKE or score < max(look.compare(scene, with_room)[0] for look in looks):
                    m, k.doubt = room, k.doubt or score < ALIKE
            if room is not None:
                k.in_room = _apply(room, k.in_room)
                k.jump = None if k.jump is None else _apply(room, k.jump)
            if m is not None:
                k.at = _apply(m, k.at)
                if room is None:
                    k.in_room = k.at
            elif k.looks:
                k.lose(t)

    @staticmethod
    def _fit(a: np.ndarray, b: np.ndarray, need: int) -> np.ndarray | None:
        if len(a) < need:
            return None
        if np.median(np.abs(b - a).max(axis=(1, 2))) < STILL_PX:
            return IDENTITY
        m, ok = cv2.estimateAffinePartial2D(a, b, ransacReprojThreshold=2)
        return m if m is not None and ok.sum() >= max(need, 0.5 * len(a)) else None

    def _search(self, t: float) -> None:
        now, rooms = self._picture(), {}
        scene = Scene.of(now.gray, self._boxes)

        def in_view(k: _Track) -> np.ndarray | None:
            """Where the zone's latest look puts it if it hasn't moved through the room."""
            look = k.looks[-1]
            if id(look) not in rooms:
                at = look.find_room(now)
                if at is None and k.lost and same_place(look.picture.gray, now.gray):
                    at = look.at
                rooms[id(look)] = at
            return rooms[id(look)]

        for k in self._tracks.values():
            if not k.looks:
                self._learn(k)
                continue
            own = next((at for look in k.looks if not look.plain and (at := look.find(now)) is not None), None)
            if own is not None:
                # A jump away from both the flow and the room must be seen twice, or one false match loses the zone
                expected = [k.at, k.in_room] + ([] if k.jump is None else [k.jump])
                sure = k.lost or any(_off(own, at) < 0.1 * WIDTH for at in expected)
                k.jump = own
                if sure:
                    k.put(own, t)
                continue
            unseen = k.lost or t - k.seen > UNSEEN_S
            if not k.plain:
                places = [k.at, k.in_room]
                if unseen and (at := in_view(k)) is not None:
                    places.append(at)
                looks = [look for look in k.looks if not look.plain]
                found = [(*look.compare(scene, at)[1:], look) for look in looks for at in places]
                score, at, look = max(found, key=lambda f: f[0])
                if score >= ALIKE:
                    k.put(look.align(scene, at), t)
                    continue
            if not k.plain and unseen and not k.lost and (k.doubt or _off(k.at, k.in_room) > 3 * SNAP_PX):
                # Something moved here but nothing looks like the zone: someone stands in front of it, or it was turned
                # round. Go back to where it stood; only its own look can clear this up.
                k.at, k.strayed = k.in_room, True
                k.lose(t)
            if not (k.plain or unseen) or k.strayed:
                continue
            at = in_view(k)
            if at is not None:
                k.room_seen = t
                if k.plain or k.lost:
                    k.put(at, t)
            elif not k.lost and t - max(k.seen, k.room_seen) > NEW_LOOK_S and t - k.rest_at > SETTLE_S:
                self._learn(k)
                k.seen = t

    # Looks on disk

    def _load(self) -> dict[str, tuple[Points, list[Look]]]:
        saved: dict[str, tuple[Points, list[Look]]] = {}
        if self.path is None or not self.path.is_file():
            return saved
        try:
            with np.load(self.path, allow_pickle=False) as data:
                pictures = [
                    Picture(np.array(data[f"picture{i}"]), tuple(map(tuple, data[f"boxes{i}"])))
                    for i in range(int(data["pictures"]))
                ]
                for i, id_ in enumerate(data["ids"]):
                    stored = tuple((float(x), float(y)) for x, y in data[f"stored{i}"])
                    looks = [Look(pictures[p], data[f"at{i}_{n}"]) for n, p in enumerate(data[f"looks{i}"])]
                    saved[str(id_)] = (stored, looks)
        except Exception:  # damaged or from another version: learn the zones' looks again
            log.exception("reading the zones' looks failed")
            return {}
        return saved

    def _save(self) -> None:
        if self.path is None:
            return
        tracks = [k for k in self._tracks.values() if k.looks]
        pictures = list({id(look.picture): look.picture for k in tracks for look in k.looks}.values())
        data: dict = {"pictures": len(pictures), "ids": np.array([k.zone.id for k in tracks], dtype=str)}
        for i, p in enumerate(pictures):
            data[f"picture{i}"] = p.gray
            data[f"boxes{i}"] = np.array(p.boxes, float).reshape(-1, 4)
        for i, k in enumerate(tracks):
            data[f"stored{i}"] = np.array(k.known[-1], float)
            data[f"looks{i}"] = np.array([next(n for n, p in enumerate(pictures) if p is x.picture) for x in k.looks])
            data |= {f"at{i}_{n}": look.at for n, look in enumerate(k.looks)}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp.npz")
        np.savez_compressed(tmp, **data)
        tmp.replace(self.path)
