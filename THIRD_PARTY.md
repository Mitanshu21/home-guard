# Third-party components and licences

What a default build ships, so a company can check it against its licence policy. "Default" is `docker compose up`
with no extra settings.

## Default build

| Component | Used for | Licence |
|---|---|---|
| [D-FINE](https://github.com/Peterande/D-FINE) N and S COCO weights, exported to ONNX by `.github/workflows/export.yml` (models branch) | detecting pets and people (default: N) | Apache-2.0 |
| [YOLOX](https://github.com/Megvii-BaseDetection/YOLOX) nano, tiny, s weights (ONNX, release 0.1.1rc0) | finding furniture for automatic zones (tiny), optional live detector | Apache-2.0 |
| [ONNX Runtime](https://github.com/microsoft/onnxruntime) | running the models | MIT |
| [YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) weights | face blur (off by default) | MIT |
| OpenCV (`opencv-python-headless`) | image processing, face detector, video decoding | Apache-2.0 (bundles LGPL FFmpeg libraries) |
| FFmpeg (Debian package in the detector image) | H.264 clips through `libx264` | GPL-2.0+ in Debian's build; run as a separate program, not linked |
| NumPy, pydantic, requests, cryptography, prometheus-client | detector service | BSD-3-Clause, MIT, Apache-2.0 |
| psycopg 3 | detector's PostgreSQL driver | LGPL-3.0 |
| Fastify, zod, jose, ws | API | MIT |
| postgres.js, bcryptjs, prom-client | API | Unlicense, BSD-3-Clause, Apache-2.0 |
| Next.js, React, SWR, Tailwind CSS | dashboard | MIT |
| [go2rtc](https://github.com/AlexxIT/go2rtc) 1.11.0 | camera connections, restreaming, live view | MIT |
| Caddy 2 | reverse proxy, local HTTPS | Apache-2.0 |
| PostgreSQL 16 | storage | PostgreSQL licence |

No AGPL or GPL code is linked into home-guard. Two things to note for a closed product: the Debian FFmpeg binary is
GPL (swap it for an LGPL build with OpenH264 or a hardware encoder if you redistribute the image), and the stock
`psycopg` is LGPL-3.0 (used unmodified as a library).

## Opt-in extras

Installed only when named in `DETECTOR_EXTRAS` or `pip install ".[…]"`.

| Extra | Component | Licence |
|---|---|---|
| `yolo` | Ultralytics YOLO26 and YOLO26-seg | **AGPL-3.0**; a closed product needs an Ultralytics Enterprise licence |
| `rfdetr` | RF-DETR Nano to Large, RF-DETR Seg | Apache-2.0 (weights downloaded from Roboflow) |
| `autozones` | Grounding DINO tiny through Hugging Face transformers, PyTorch | Apache-2.0, BSD-3-Clause |
| `claude` | Anthropic Python SDK; frames go to Anthropic's API | MIT; a paid API under Anthropic's terms |

This list was written by hand from each project's licence file on Dec 28, 2026. It is not a generated SBOM.
