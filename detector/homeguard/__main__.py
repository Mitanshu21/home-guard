import argparse
import json
import logging
import sys
from pathlib import Path

from . import camera, media
from .observability import setup_logging
from .settings import Settings


def replay(s: Settings, video: str, zones_file: str, out: str | None, fps: float) -> int:
    """Run the real pipeline on a recorded clip without a database: print events, optionally save the overlay."""
    from .detection import DETECTORS
    from .pipeline import Pipeline

    zones = media.zones_from_json(json.loads(Path(zones_file).read_text()))
    pipe = Pipeline(zones, DETECTORS[s.detector](s), s.grace_s)
    views, count = [], 0
    for t, frame in camera.frames(video, fps, live=False):
        step = pipe.step(t, frame)
        views.append(step.view)
        for e in step.events:
            count += 1
            print(
                json.dumps(
                    {
                        "t": round(t, 1),
                        "kind": e.kind,
                        "subject": e.subject,
                        "zone": e.zone.name,
                        "severity": e.severity,
                        "confidence": round(e.conf, 2),
                    }
                )
            )
    if out:
        media.write_clip(Path(out), views, fps)
    return count


def main() -> None:
    p = argparse.ArgumentParser(prog="homeguard-detector")
    sub = p.add_subparsers(dest="command")
    sub.add_parser("serve", help="watch every enabled camera in the database (default)")
    r = sub.add_parser("replay", help="run detection on a video file, no database needed")
    r.add_argument("video")
    r.add_argument("--zones", required=True, help="JSON list of {name, kind, points}")
    r.add_argument("--out", help="write the annotated video here (.mp4)")
    r.add_argument("--fps", type=float, default=5)
    args = p.parse_args()
    s = Settings()
    setup_logging(s.log_level)
    if args.command == "replay":
        logging.getLogger().setLevel(logging.WARNING)
        replay(s, args.video, args.zones, args.out, args.fps)
        sys.exit(0)
    from .service import serve

    serve(s)


if __name__ == "__main__":
    main()
