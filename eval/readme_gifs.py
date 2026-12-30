"""Make the README's GIFs: free stock clips through the real detector, on a Mac with the `mac` extra.

Usage: python eval/readme_gifs.py OUT_DIR [NAME...]

The vision model's answers are held back for as long as they really took, so an alert shows up when it would live.
"""

import json
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import cv2
import numpy as np
from homeguard.detection import DETECTORS
from homeguard.media import zones_from_json
from homeguard.people import make_people
from homeguard.pipeline import Pipeline
from homeguard.settings import Settings
from homeguard.sound import HOP, RATE, CrySound, Ears
from homeguard.watch import Watch, make_look

HERE = Path(__file__).parent
FPS = 10  # frames analysed per second of video, as in the app
STAIRS = next(c for c in json.loads((HERE / "clips.json").read_text())["clips"] if c["id"] == "pexels-4555394")["zones"]
# name: Pexels id, first and last second shown, GIF width, zones
DEMOS = {
    "pet-chewing-plant": (8056263, 2, 9, 320, []),
    "pet-biting-pumpkin": (5430716, 3, 10, 320, []),
    "child-window-sill": (6952582, 1, 8, 200, []),
    "child-crying": (4586690, 1, 8, 320, []),
    "child-stairs": (4555394, 0, 8, 320, STAIRS),
}


class Paced:
    """Runs a question at once, but its answer counts as ready only after that much video time."""

    now = 0.0

    def submit(self, fn, *args):
        start = time.perf_counter()
        self.answer = fn(*args)
        self.ready = self.now + time.perf_counter() - start
        return self

    def done(self) -> bool:
        return self.now >= self.ready

    def result(self):
        return self.answer


def fetch(clip: int) -> Path:
    path = HERE / ".cache" / f"demo-{clip}.mp4"
    if not path.exists():
        path.parent.mkdir(exist_ok=True)
        url = f"https://www.pexels.com/download/video/{clip}/"
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 home-guard-eval"})
        with (
            urllib.request.urlopen(request, timeout=300) as r,
            tempfile.NamedTemporaryFile(suffix=".mp4") as raw,
        ):
            raw.write(r.read())
            raw.flush()
            subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-y",
                    "-i",
                    raw.name,
                    "-t",
                    "30",
                    "-vf",
                    "scale=640:-2",
                    path,
                ],
                check=True,
            )
    return path


def sound(path: Path) -> np.ndarray:
    cmd = [
        "ffmpeg",
        "-v",
        "quiet",
        "-i",
        path,
        "-vn",
        "-ac",
        "1",
        "-ar",
        str(RATE),
        "-f",
        "s16le",
        "-",
    ]
    return np.frombuffer(subprocess.run(cmd, capture_output=True, check=False).stdout, np.int16)  # empty without sound


def main() -> None:
    out, names = Path(sys.argv[1]), sys.argv[2:] or list(DEMOS)
    out.mkdir(parents=True, exist_ok=True)
    s = Settings(device="coreml", watch="mlx")
    detector, people, look = DETECTORS[s.detector](s), make_people(s), make_look(s)
    assert look
    cry = CrySound(s)
    look("pet", cv2.imread(str(next((HERE.parent / "docs/demo").glob("*.png")))))  # load the model before timing it
    for name in names:
        clip, first, last, width, zones = DEMOS[name]
        pool = Paced()
        watch = Watch(look, pool)  # type: ignore[arg-type]
        pipe = Pipeline(zones_from_json(zones), detector, s.grace_s, people=people(), watch=watch)
        path = fetch(clip)
        video, samples, ears = (
            cv2.VideoCapture(str(path)),
            sound(path),
            Ears(cry, s.cry_score),
        )
        pipe.cry = ears.crying
        step = max(1, round(video.get(cv2.CAP_PROP_FPS) / FPS))
        with tempfile.TemporaryDirectory() as tmp:
            heard = 0
            for i in range(int(last * video.get(cv2.CAP_PROP_FPS))):
                ok, frame = video.read()
                if not ok:
                    break
                if i % step:
                    continue
                pool.now = t = i / video.get(cv2.CAP_PROP_FPS)
                while len(samples) >= HOP and heard + HOP <= t * RATE:
                    ears.hear(samples[:HOP])
                    samples, heard = samples[HOP:], heard + HOP
                seen = pipe.step(t, frame)
                for e in seen.events:
                    print(f"{name} {t:.1f}s {e.title}", flush=True)
                if t >= first and i // step % 2 == 0:
                    cv2.imwrite(f"{tmp}/{i:05d}.png", seen.view)
            look_at = f"fps=5,scale={width}:-2:flags=lanczos,split[a][b]"
            colours = "[a]palettegen=max_colors=64[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle"
            subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-y",
                    "-framerate",
                    "5",
                    "-pattern_type",
                    "glob",
                    "-i",
                    f"{tmp}/*.png",
                ]
                + ["-vf", f"{look_at};{colours}", out / f"{name}.gif"],
                check=True,
            )


if __name__ == "__main__":
    main()
