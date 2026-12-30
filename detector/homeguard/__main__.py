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
    from .people import make_people
    from .pipeline import Pipeline
    from .privacy import FaceBlur

    zones = media.zones_from_json(json.loads(Path(zones_file).read_text()))
    pipe = Pipeline(zones, DETECTORS[s.detector](s), s.grace_s, people=make_people(s)())
    blur = FaceBlur(s) if s.blur_faces else None
    views, count = [], 0
    for t, frame in camera.frames(video, fps, live=False):
        frame = blur(frame) if blur else frame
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
    e = sub.add_parser("eval", help="precision and recall per alert type on labelled clips")
    e.add_argument("manifest", help="clips.json with zones and truth spans")
    e.add_argument("--clips", required=True, help="folder holding <id>.mp4 for each clip")
    e.add_argument(
        "--detectors",
        default="onnx:dfine-n",
        help="comma list: onnx[:yolox-nano|yolox-tiny|yolox-s|file.onnx], yolo[:file.pt], rfdetr[:nano|small|...]",
    )
    e.add_argument("--fps", type=float, default=5)
    e.add_argument("--json", help="also write the full report, with every alert, here")
    e.add_argument("--md", help="also write the summary table here")
    e.add_argument("--auto-zones", action="store_true", help="find zones automatically, not the drawn ones")
    b = sub.add_parser("bench", help="detector latency and cameras per process on this machine")
    b.add_argument("--video", default=str(Path(__file__).parents[2] / "samples" / "demo-room.mp4"))
    b.add_argument("--detectors", default="onnx:dfine-n,onnx:yolox-nano,onnx:yolox-tiny")
    b.add_argument("--frames", type=int, default=200)
    b.add_argument("--size", default="640x360", help="frame size, like a camera's sub-stream")
    b.add_argument("--fps", type=float, default=5, help="analysed frames per second per camera")
    b.add_argument("--json", help="also write the full report here")
    args = p.parse_args()
    s = Settings()
    setup_logging(s.log_level)
    if args.command == "replay":
        logging.getLogger().setLevel(logging.WARNING)
        replay(s, args.video, args.zones, args.out, args.fps)
        sys.exit(0)
    if args.command == "eval":
        from .evaluate import markdown, run

        logging.getLogger().setLevel(logging.WARNING)
        report = run(Path(args.manifest), Path(args.clips), args.detectors.split(","), args.fps, s, args.auto_zones)
        if args.json:
            Path(args.json).write_text(json.dumps(report, indent=2))
        if args.md:
            Path(args.md).write_text(markdown(report) + "\n")
        print(markdown(report))
        sys.exit(0)
    if args.command == "bench":
        from . import bench

        logging.getLogger().setLevel(logging.WARNING)
        w, h = (int(v) for v in args.size.split("x"))
        result = bench.run(args.video, args.detectors.split(","), s, args.frames, (w, h), args.fps)
        if args.json:
            Path(args.json).write_text(json.dumps(result, indent=2))
        print(bench.markdown(result))
        sys.exit(0)
    from .service import serve

    serve(s)


if __name__ == "__main__":
    main()
