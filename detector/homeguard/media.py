"""Snapshots, clips and the annotated overlay shared by alerts, previews and demos."""

import logging
import shutil
import subprocess
from pathlib import Path

import cv2
import numpy as np

from .rules import Detection, Zone

log = logging.getLogger(__name__)
COLORS = {"furniture": (0, 170, 255), "surface": (255, 200, 0), "danger": (60, 60, 255)}  # BGR
BOX = (120, 230, 80)
FONT = cv2.FONT_HERSHEY_SIMPLEX


def _px(points, shape) -> np.ndarray:
    h, w = shape[:2]
    return np.array([[x * w, y * h] for x, y in points], np.int32)


def _tag(img: np.ndarray, text: str, org: tuple[int, int], color, scale: float = 0.5) -> None:
    (tw, th), _ = cv2.getTextSize(text, FONT, scale, 1)
    x, y = max(0, org[0]), max(th + 8, org[1])
    cv2.rectangle(img, (x, y - th - 8), (x + tw + 10, y), color, -1)
    cv2.putText(img, text, (x + 5, y - 5), FONT, scale, (15, 15, 15), 1, cv2.LINE_AA)


def annotate(frame: np.ndarray, zones, detections: list[Detection], alerts: list[str] | None = None) -> np.ndarray:
    """Translucent zones, bracketed boxes with labels, and a red banner for active alerts."""
    out, fill = frame.copy(), frame.copy()
    zones = [z for z in zones if not z.lost]  # an outline of something out of view only confuses
    for z in zones:
        cv2.fillPoly(fill, [_px(z.points, out.shape)], COLORS[z.kind])
    out = cv2.addWeighted(fill, 0.18, out, 0.82, 0)
    for z in zones:
        pts = _px(z.points, out.shape)
        cv2.polylines(out, [pts], True, COLORS[z.kind], 2, cv2.LINE_AA)
        _tag(out, f"{z.name.upper()}  {z.kind}", (int(pts[:, 0].min()), int(pts[:, 1].min())), COLORS[z.kind])
    for d in detections:
        (x1, y1), (x2, y2) = _px([d.box[:2], d.box[2:]], out.shape)
        k = max(10, (x2 - x1) // 5)
        for (cx, cy), (dx, dy) in (((x1, y1), (1, 1)), ((x2, y1), (-1, 1)), ((x1, y2), (1, -1)), ((x2, y2), (-1, -1))):
            cv2.line(out, (cx, cy), (cx + dx * k, cy), BOX, 3, cv2.LINE_AA)
            cv2.line(out, (cx, cy), (cx, cy + dy * k), BOX, 3, cv2.LINE_AA)
        cv2.rectangle(out, (x1, y1), (x2, y2), BOX, 1, cv2.LINE_AA)
        _tag(out, f"{d.subject.upper()} {d.conf:.0%}", (x1, y1 - 2), BOX)
    for i, text in enumerate(alerts or []):
        _tag(out, f"ALERT  {text}", (12, 40 + i * 34), (60, 60, 255), 0.7)
    return out


def crop(frame: np.ndarray, box, pad: float = 0.5) -> np.ndarray:
    h, w = frame.shape[:2]
    bw, bh = box[2] - box[0], box[3] - box[1]
    x1, y1 = max(0.0, box[0] - bw * pad), max(0.0, box[1] - bh * pad)
    x2, y2 = min(1.0, box[2] + bw * pad), min(1.0, box[3] + bh * pad)
    return frame[int(y1 * h) : int(y2 * h), int(x1 * w) : int(x2 * w)]


def fit(img: np.ndarray, width: int) -> np.ndarray:
    """Shrink to at most `width` pixels wide, keeping the shape. Never enlarges."""
    h, w = img.shape[:2]
    return img if w <= width else cv2.resize(img, (width, round(h * width / w)), interpolation=cv2.INTER_AREA)


def write_jpeg(path: Path, img: np.ndarray, quality: int = 85) -> float:
    """Returns the file's modification time, which browsers get to see."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp.jpg")
    tmp.write_bytes(cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])[1].tobytes())
    written = tmp.stat().st_mtime
    tmp.replace(path)  # atomic, so the dashboard never reads half a file
    return written


def write_clip(path: Path, frames: list[np.ndarray], fps: float, sound: bytes = b"") -> bool:
    """H.264 MP4 that browsers can play. Needs ffmpeg on PATH; returns False without it.

    `sound` is 16-bit mono at 16 kHz that ends with the last frame.
    """
    if not frames or not shutil.which("ffmpeg"):
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    h, w = frames[0].shape[:2]
    pcm = path.with_suffix(".pcm")
    if sound:
        pcm.write_bytes(sound)
    cmd = [
        "ffmpeg",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgr24",
        "-s",
        f"{w}x{h}",
        "-r",
        str(fps),
        "-i",
        "-",
        *(["-f", "s16le", "-ar", "16000", "-ac", "1", "-i", str(pcm), "-c:a", "aac"] if sound else []),
        "-vf",
        "scale=trunc(iw/2)*2:trunc(ih/2)*2",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(path),
    ]
    proc = subprocess.run(
        cmd, input=b"".join(f.tobytes() for f in frames if f.shape[:2] == (h, w)), capture_output=True, check=False
    )
    pcm.unlink(missing_ok=True)
    if proc.returncode:
        log.error("clip encoding failed", extra={"error": proc.stderr.decode()[-300:]})
    return proc.returncode == 0


def zones_from_json(items: list[dict]) -> tuple[Zone, ...]:
    return tuple(
        Zone(
            str(z.get("id", z["name"])),
            z["name"],
            z["kind"],
            tuple(map(tuple, z["points"])),
            frozenset(z.get("subjects", ("pet", "baby"))),
            z.get("dwell_s"),
            z.get("min_overlap", 0.3),
            z.get("min_motion", 0.02),
            z.get("cooldown_s", 60.0),
            drawn_at=z.get("drawn_at"),
        )
        for z in items
    )
