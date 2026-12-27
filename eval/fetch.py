"""Download the clips in clips.json into .cache/<id>.mp4, cut to MAX_S seconds and 640 px wide.

With --sheets DIR, also write a contact sheet per clip (one frame a second, time stamped) for labelling.
"""

import argparse
import json
import shutil
import subprocess
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent
MAX_S = 30


def ffmpeg(*args: str | Path) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, args)], check=True)


def fetch(clip: dict, cache: Path) -> Path:
    out = cache / f"{clip['id']}.mp4"
    if not out.exists():
        raw = out.with_suffix(".download")
        req = urllib.request.Request(
            clip["download"], headers={"User-Agent": "Mozilla/5.0 home-guard-eval"}
        )
        with urllib.request.urlopen(req, timeout=300) as r, raw.open("wb") as f:
            shutil.copyfileobj(r, f)
        ffmpeg(
            "-i",
            raw,
            "-t",
            MAX_S,
            "-vf",
            "scale=640:-2",
            "-an",
            "-c:v",
            "libx264",
            "-crf",
            "26",
            out,
        )
        raw.unlink()
    return out


def sheet(video: Path, out_dir: Path) -> None:
    stamp = "drawtext=text='%{pts\\:hms}':x=4:y=4:fontsize=18:fontcolor=yellow:box=1:boxcolor=black@0.6"
    ffmpeg(
        "-i",
        video,
        "-vf",
        f"fps=1,scale=256:-2,{stamp},tile=5x6",
        out_dir / f"{video.stem}-%d.jpg",
    )
    ffmpeg("-i", video, "-frames:v", 1, out_dir / f"{video.stem}-first.jpg")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--sheets", type=Path)
    args = p.parse_args()
    cache = HERE / ".cache"
    cache.mkdir(exist_ok=True)
    if args.sheets:
        args.sheets.mkdir(parents=True, exist_ok=True)
    for clip in json.loads((HERE / "clips.json").read_text())["clips"]:
        try:
            video = fetch(clip, cache)
        except Exception as e:  # noqa: BLE001 - one bad download should not stop the rest
            print(f"skip {clip['id']}: {e}")
            continue
        print(f"ok {clip['id']}")
        if args.sheets:
            sheet(video, args.sheets)


if __name__ == "__main__":
    main()
