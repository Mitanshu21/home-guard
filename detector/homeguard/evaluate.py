"""Score detectors on labelled clips: how often an alert is right (precision) and a real event fires one (recall).

A clip lists its zones and `truth`: the spans when a subject really is doing the zone's behaviour. An alert is right
when it lands inside a span for the same zone and subject, allowing LATE_S for dwell and grace. A span counts as caught
when at least one alert lands in it, or when a right alert for the same zone and subject came less than the zone's
cooldown before it, since repeats are silenced on purpose. Zones with no span are negatives: any alert there is wrong.

With --auto-zones the zones come from the scanner instead, so alerts are matched to spans by alert type, not zone name.
"""

import json
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np

from . import camera, media
from .autozones import Scanner
from .detection import DETECTORS, Detector
from .pipeline import Pipeline
from .rules import Detection
from .settings import Settings

KINDS = {"furniture": "chewing", "surface": "climbing", "danger": "danger zone"}
LATE_S = 2.0


class Timed:
    def __init__(self, inner: Detector):
        self.inner, self.seconds, self.calls = inner, 0.0, 0

    def __call__(self, frame: np.ndarray) -> list[Detection]:
        start = time.perf_counter()
        found = self.inner(frame)
        self.seconds, self.calls = self.seconds + time.perf_counter() - start, self.calls + 1
        return found


def alerts(pipe: Pipeline, video: Path, fps: float) -> list[dict[str, Any]]:
    out = []
    for t, frame in camera.frames(str(video), fps, live=False):
        out += [
            {"t": round(t, 1), "zone": e.zone.name, "kind": e.kind, "subject": e.subject}
            for e in pipe.step(t, frame).events
        ]
    return out


def score(clip: dict, fired: list[dict], by_kind: bool = False) -> dict[str, dict[str, int]]:
    kind = {z["name"]: z["kind"] for z in clip["zones"]}
    cooldown = {z["name"]: z.get("cooldown_s", 60.0) for z in clip["zones"]}
    if by_kind:  # zones were found automatically: compare alert types, and use the default cooldown
        truth = [{**g, "zone": kind[g["zone"]]} for g in clip["truth"]]
        fired = [{**a, "zone": a["kind"]} for a in fired]
        kind, cooldown = {k: k for k in KINDS}, dict.fromkeys(KINDS, 60.0)
    else:
        truth = clip["truth"]
    caught, right = set(), []
    counts: dict[str, dict[str, int]] = defaultdict(lambda: {"alerts": 0, "correct": 0, "truth": 0, "caught": 0})
    for a in fired:
        c = counts[kind[a["zone"]]]
        c["alerts"] += 1
        hit = [
            i
            for i, g in enumerate(truth)
            if (g["zone"], g["subject"]) == (a["zone"], a["subject"]) and g["from"] <= a["t"] <= g["to"] + LATE_S
        ]
        c["correct"] += bool(hit)
        caught.update(hit)
        right += [a] if hit else []
    for i, g in enumerate(truth):
        if any(
            (a["zone"], a["subject"]) == (g["zone"], g["subject"]) and a["t"] < g["from"] < a["t"] + cooldown[a["zone"]]
            for a in right
        ):
            caught.add(i)
        counts[kind[g["zone"]]]["truth"] += 1
        counts[kind[g["zone"]]]["caught"] += i in caught
    return counts


def ratio(num: int, den: int) -> str:
    return f"{num / den:.0%} ({num}/{den})" if den else "n/a (0)"


def first_frame(video: Path) -> np.ndarray:
    return next(iter(camera.frames(str(video), 1, live=False)))[1]


def run(
    manifest: Path, clip_dir: Path, specs: list[str], fps: float, base: Settings, auto_zones: bool = False
) -> dict[str, Any]:
    labelled = [c for c in json.loads(manifest.read_text())["clips"] if c.get("truth") is not None]
    clips = [c for c in labelled if (clip_dir / f"{c['id']}.mp4").exists()]
    missing = [c["id"] for c in labelled if c not in clips]
    report: dict[str, Any] = {"clips": len(clips), "missing": missing, "fps": fps, "auto_zones": auto_zones}
    report["detectors"] = {}
    for spec in specs:
        name, _, variant = spec.partition(":")
        field = {"onnx": "onnx_model", "yolo": "model", "rfdetr": "rfdetr_size"}[name]
        s = base.model_copy(update={"detector": name, **({field: variant} if variant else {})})
        detector = Timed(DETECTORS[name](s))
        scan = Scanner(s) if auto_zones else None
        found: dict[str, list[dict]] = {}
        totals: dict[str, dict[str, int]] = defaultdict(lambda: {"alerts": 0, "correct": 0, "truth": 0, "caught": 0})
        per_clip = {}
        for clip in clips:
            video = clip_dir / f"{clip['id']}.mp4"
            zones = scan(first_frame(video)) if scan else clip["zones"]
            found[clip["id"]] = zones
            fired = alerts(Pipeline(media.zones_from_json(zones), detector, s.grace_s), video, fps)
            per_clip[clip["id"]] = fired
            for kind, c in score(clip, fired, by_kind=auto_zones).items():
                for k, v in c.items():
                    totals[kind][k] += v
        report["detectors"][spec] = {
            "ms_per_frame": round(1000 * detector.seconds / max(detector.calls, 1), 1),
            "totals": dict(totals),
            "alerts": per_clip,
            **({"zones": found} if auto_zones else {}),
        }
    return report


def markdown(report: dict[str, Any]) -> str:
    zones = "zones found automatically" if report.get("auto_zones") else "hand-drawn zones"
    lines = [
        f"{report['clips']} labelled clips at {report['fps']:g} fps, {zones}. "
        "Precision: share of alerts that were right. Recall: share of real events that raised an alert. "
        "Counts in brackets.",
        "",
        *([f"Not downloaded, so left out: {', '.join(report['missing'])}.", ""] if report["missing"] else []),
        "| Detector | Alert | Precision | Recall | ms/frame (CPU) |",
        "|---|---|---|---|---|",
    ]
    for spec, d in report["detectors"].items():
        for kind, label in KINDS.items():
            c = d["totals"].get(kind, {"alerts": 0, "correct": 0, "truth": 0, "caught": 0})
            lines.append(
                f"| {spec} | {label} | {ratio(c['correct'], c['alerts'])} | {ratio(c['caught'], c['truth'])} "
                f"| {d['ms_per_frame']} |"
            )
    return "\n".join(lines)
