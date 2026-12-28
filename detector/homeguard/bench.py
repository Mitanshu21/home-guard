"""Detector speed on this machine: latency per frame and how many cameras one process keeps up with.

Frames come from a real clip, resized to a camera sub-stream size, so preprocessing and decoding of the model output
are timed too. Video decoding is not, since go2rtc or the camera does most of it.
"""

import os
import platform
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from . import camera
from .detection import DETECTORS, configure
from .settings import Settings


def cpu_name() -> str:
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.lower().startswith(("model name", "hardware", "cpu model")):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or platform.machine()


def run(video: str, specs: list[str], base: Settings, frames: int, size: tuple[int, int], fps: float) -> dict[str, Any]:
    clip = [cv2.resize(f, size) for _, f in camera.frames(video, 5, live=False)]
    report: dict[str, Any] = {
        "machine": {"cpu": cpu_name(), "arch": platform.machine(), "cores": os.cpu_count(), "os": platform.system()},
        "frame": f"{size[0]}x{size[1]}",
        "camera_fps": fps,
        "detectors": {},
    }
    for spec in specs:
        s = configure(spec, base)
        detector = DETECTORS[s.detector](s)
        for f in clip[:10]:  # warm-up: first runs allocate and pick kernels
            detector(f)
        ms = []
        for i in range(frames):
            start = time.perf_counter()
            detector(clip[i % len(clip)])
            ms.append(1000 * (time.perf_counter() - start))
        p50, p95 = float(np.percentile(ms, 50)), float(np.percentile(ms, 95))
        report["detectors"][spec] = {
            "providers": getattr(detector, "providers", ["pytorch"]),
            "ms_p50": round(p50, 1),
            "ms_p95": round(p95, 1),
            "frames_per_s": round(1000 / p50, 1),
            "cameras": int(1000 / p95 // fps),  # cameras at `fps` that one process serves with p95 headroom
        }
    return report


def markdown(r: dict[str, Any]) -> str:
    m = r["machine"]
    lines = [
        f"{m['cpu']} ({m['arch']}, {m['cores']} cores), {r['frame']} frames, "
        f"cameras counted at {r['camera_fps']:g} fps each.",
        "",
        "| Detector | ms per frame, median | p95 | frames/s | cameras per process |",
        "|---|---|---|---|---|",
    ]
    for spec, d in r["detectors"].items():
        lines.append(f"| {spec} | {d['ms_p50']} | {d['ms_p95']} | {d['frames_per_s']} | {d['cameras']} |")
    return "\n".join(lines)
