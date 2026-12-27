import argparse
import logging

from . import config


def main() -> None:
    p = argparse.ArgumentParser(prog="homeguard", description="Live pet and baby safety alerts.")
    p.add_argument("command", nargs="?", default="run", choices=["run", "zones"])
    p.add_argument("-c", "--config", default="config.yaml")
    p.add_argument("-s", "--source", help="override camera.source (RTSP URL, video file or webcam index)")
    p.add_argument("--show", action="store_true", help="show the live view with zones and detections")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = config.load(args.config)
    source = args.source if args.source is not None else cfg["camera"]["source"]
    if args.command == "zones":
        from .zones_tool import draw_zones
        draw_zones(source)
    else:
        from .app import run
        run(cfg, source, args.show)


if __name__ == "__main__":
    main()
