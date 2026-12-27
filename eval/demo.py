"""Render labelled clips through the real pipeline as small GIFs for the README.

Usage: python eval/demo.py OUT_DIR ID[:SECONDS]...  (SECONDS keeps only the start of the clip)
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).parent


def main() -> None:
    out, ids = Path(sys.argv[1]), sys.argv[2:]
    out.mkdir(parents=True, exist_ok=True)
    clips = {c["id"]: c for c in json.loads((HERE / "clips.json").read_text())["clips"]}
    with tempfile.TemporaryDirectory() as tmp:
        for spec in ids:
            clip_id, _, seconds = spec.partition(":")
            zones, video = Path(tmp) / "zones.json", Path(tmp) / f"{clip_id}.mp4"
            zones.write_text(json.dumps(clips[clip_id]["zones"]))
            src = HERE / ".cache" / f"{clip_id}.mp4"
            subprocess.run(
                ["homeguard-detector", "replay", src, "--zones", zones, "--out", video],
                check=True,
            )
            trim = ["-t", seconds] if seconds else []
            gif = "fps=5,scale=360:-2:flags=lanczos,split[a][b];[a]palettegen=max_colors=96[p];[b][p]paletteuse=dither=bayer"
            ffmpeg = [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-i",
                video,
                *trim,
                "-vf",
                gif,
                out / f"{clip_id}.gif",
            ]
            subprocess.run(ffmpeg, check=True)


if __name__ == "__main__":
    main()
