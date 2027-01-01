# Third-party components and licences

home-guard itself is AGPL-3.0, with a commercial licence for closed products ([README](README.md#licence)). This page
lists what a default build ships, so a company can check it against its licence policy. "Default" is
`docker compose up` with no extra settings.

**Compatibility with AGPL-3.0.** Every component below is under a licence that can be combined with AGPL-3.0:
MIT, BSD, ISC, Apache-2.0, MPL-2.0 (`certifi`), LGPL-3.0 (`psycopg`, `sharp`'s libvips), the PostgreSQL licence,
Unlicense, BlueOak-1.0.0, PSF and CC-BY-4.0 data (`caniuse-lite`). Checked on Dec 28, 2026 with `license-checker`
over the API's and dashboard's production npm packages and `pip-licenses` over the detector's default install.

## Default build

| Component | Used for | Licence |
|---|---|---|
| [D-FINE](https://github.com/Peterande/D-FINE) N and S COCO weights, exported to ONNX by `.github/workflows/export.yml` (models branch) | detecting pets and people (default: N) | Apache-2.0 |
| [YOLOX](https://github.com/Megvii-BaseDetection/YOLOX) nano, tiny, s weights (ONNX, release 0.1.1rc0) | finding furniture for automatic zones (tiny), optional live detector | Apache-2.0 |
| [SigLIP 2](https://huggingface.co/google/siglip2-base-patch16-224) base weights ([ONNX export](https://huggingface.co/onnx-community/siglip2-base-patch16-224-ONNX)) and phrases encoded with them (`child_text.npz`) | telling children from adults | Apache-2.0 |
| [YAMNet](https://github.com/tensorflow/models/tree/master/research/audioset/yamnet) weights ([ONNX export](https://huggingface.co/zeropointnine/yamnet-onnx)) | hearing crying | Apache-2.0 |
| [ONNX Runtime](https://github.com/microsoft/onnxruntime) | running the models | MIT |
| [YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) weights | face blur (off by default) | MIT |
| OpenCV (`opencv-python-headless`) | image processing, face detector, video decoding | Apache-2.0 (bundles LGPL FFmpeg libraries) |
| FFmpeg (Debian package in the detector image) | H.264 clips through `libx264` | GPL-2.0+ in Debian's build; run as a separate program, not linked |
| NumPy, pydantic, requests, cryptography, prometheus-client | detector service | BSD-3-Clause, MIT, Apache-2.0 |
| psycopg 3 | detector's PostgreSQL driver | LGPL-3.0 |
| Fastify, zod, jose, ws | API | MIT |
| postgres.js, bcryptjs, prom-client, Nodemailer | API | Unlicense, BSD-3-Clause, Apache-2.0, MIT-0 |
| Next.js, React, SWR, Tailwind CSS | dashboard | MIT |
| [go2rtc](https://github.com/AlexxIT/go2rtc) 1.11.0 | camera connections, restreaming, live view | MIT |
| Caddy 2 | reverse proxy, local HTTPS | Apache-2.0 |
| PostgreSQL 16 | storage | PostgreSQL licence |

No third-party AGPL or GPL code is linked into home-guard. For a closed product under the commercial licence, three
things still apply, because the commercial licence covers home-guard's own code only:
- **FFmpeg:** the Debian binary in the detector image is GPL. It runs as a separate program, so it doesn't affect
  home-guard's licence, but whoever redistributes the image must offer its source, or swap it for an LGPL build with
  OpenH264 or a hardware encoder.
- **psycopg** (LGPL-3.0) is used unmodified as a library; keep it replaceable and ship its licence.
- **Model weights** (D-FINE, YOLOX) are Apache-2.0: keep their notices. They were trained on COCO, whose annotations
  are CC-BY-4.0 and whose images come from Flickr under their own licences, as with nearly every public detector.

## Opt-in extras

Installed only when named in `DETECTOR_EXTRAS` or `pip install ".[…]"`.

| Extra | Component | Licence |
|---|---|---|
| `yolo` | Ultralytics YOLO26 and YOLO26-seg | **AGPL-3.0**: fine for the AGPL build, but home-guard's commercial licence does not cover it, so a closed product needs an Ultralytics Enterprise licence or must leave this extra out |
| `rfdetr` | RF-DETR Nano to Large, RF-DETR Seg | Apache-2.0 (weights downloaded from Roboflow) |
| `autozones` | Grounding DINO tiny through Hugging Face transformers, PyTorch | Apache-2.0, BSD-3-Clause |
| `mac` | [mlx-vlm](https://github.com/Blaizzy/mlx-vlm), MLX, Hugging Face transformers; Qwen3.5 weights downloaded from Hugging Face | MIT, Apache-2.0 |
| `claude` | Anthropic Python SDK; frames go to Anthropic's API | MIT; a paid API under Anthropic's terms |

## Media in this repository

| Files | Source | Licence |
|---|---|---|
| `docs/demo/pet-chewing-plant.gif`, `pet-biting-pumpkin.gif`, `child-window-sill.gif`, `child-crying.gif`, `child-stairs.gif` (all in `docs/demo`) | annotated from Pexels videos [8056263](https://www.pexels.com/video/a-pet-dog-chewing-on-plant-leaves-8056263/), [5430716](https://www.pexels.com/video/a-puppy-biting-and-licking-a-pumpkin-5430716/), [6952582](https://www.pexels.com/video/little-girl-playing-by-the-window-6952582/) (by Kampus Production, Polina Kovaleva and Artem Podrez), [4586690](https://www.pexels.com/video/a-crying-baby-4586690/) (by Paul Dominique Rimando) and [4555394](https://www.pexels.com/video/a-kid-running-upstairs-4555394/) | [Pexels licence](https://www.pexels.com/license/), not AGPL |
| `samples/demo-room.mp4` | drawn room with darknet's `data/dog.jpg` | dog photo public domain (darknet); the rest home-guard's |
| `docs/demo/*.png` | screenshots of home-guard | home-guard's |

The eval clips are downloaded at test time and never committed.

This list was written by hand from each project's licence file on Dec 28, 2026. It is not a generated SBOM.
