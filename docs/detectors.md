# Detectors, speed and confirm models

## Choosing a detector

All options detect the same COCO classes (people, cats, dogs, furniture); the zone rules are the same for each. The climbs column was measured before the [child check](accuracy.md) replaced the size rule for babies.

| Detector | Licence | COCO AP (published) | Climbs caught, 19-clip test | ms per frame, x86 / ARM |
|---|---|---|---|---|
| **D-FINE-N** (`dfine-n`, default) | Apache-2.0 | 42.8 | 8 of 11 | 30 / 61 |
| YOLOX-tiny (`yolox-tiny`) | Apache-2.0 | 32.8 | 7 of 11 | 15 / 44 |
| YOLOX-nano (`yolox-nano`) | Apache-2.0 | 25.8 | 7 of 11 | 4 / 13 |
| D-FINE-S (`dfine-s`) | Apache-2.0 | 48.5 | 8 of 11 | 72 / 170 |
| YOLO26n (`DETECTOR_DETECTOR=yolo`, opt-in) | **AGPL-3.0** | 40.9 | 8 of 11 | 15 / 68 |

D-FINE-N is the default because it caught as many real climbs as YOLO26n without the AGPL licence and is faster than it on ARM. The difference to YOLOX is one clip, so on a slow box YOLOX-nano is a fair trade: it is 8 times faster on x86 and serves about 48 cameras at 5 fps per 4-core process. Automatic zones use YOLOX-tiny for furniture whatever the live detector, because D-FINE found more false chairs and sofas in the test (`DETECTOR_AUTO_ZONES_ONNX_MODEL`).

Your own model: any YOLOX- or D-FINE-format `.onnx` file loads by path in `DETECTOR_ONNX_MODEL`, so a model fine-tuned on your footage drops in without code changes. D-FINE files come from [the export workflow](../.github/workflows/export.yml); YOLOX from its GitHub release. Every download is checked against a pinned SHA-256, and the Docker image ships them pre-loaded.

Ultralytics YOLO (AGPL-3.0) and RF-DETR (Apache-2.0, weights from Roboflow) remain available as opt-in extras for comparison (`DETECTOR_EXTRAS=claude,yolo,rfdetr`); a closed product needs an Ultralytics Enterprise licence for the first. Stairs and stoves for automatic danger zones come from [Grounding DINO](https://huggingface.co/IDEA-Research/grounding-dino-tiny) (Apache-2.0) with the `autozones` extra.

## Speed

`homeguard-detector bench` on GitHub's standard 4-core runners, Dec 28, 2026, CPU only, 640×360 frames from the demo clip. Cameras per process counts how many 5 fps cameras one detector process keeps up with at its 95th-percentile latency. The [bench workflow](../.github/workflows/bench.yml) reruns it on every detector change.

| Detector | x86 (AMD EPYC 9V45): ms median / p95 | cameras | ARM (Neoverse-V3): ms median / p95 | cameras |
|---|---|---|---|---|
| D-FINE-N | 29.6 / 30.1 | 6 | 60.7 / 63.9 | 3 |
| YOLOX-tiny | 14.8 / 14.9 | 13 | 44.5 / 47.4 | 4 |
| YOLOX-nano | 3.9 / 4.1 | 48 | 13.2 / 14.3 | 13 |
| D-FINE-S | 71.5 / 72.5 | 2 | 169.7 / 175.7 | 1 |
| YOLO26n (PyTorch) | 15.3 / 16.0 | 12 | 68.0 / 71.6 | 2 |

Inside the default Docker image the numbers match within a few percent; the image is 1.6 GB on x86 and 1.0 GB on ARM, most of it Debian's FFmpeg, measured before the child check added about 0.2 GB. The benchmark covers finding pets and people only: the child check takes about 30 ms more per person on an M5 Pro's CPU, a few times when someone appears and then once a second. Not measured yet: GPUs, Jetson, Raspberry Pi, Hailo or other NPUs, and more than one process per machine. ARM here is a server core; a Raspberry Pi 5 will be several times slower.

## Confirm models

| Provider | Footage leaves home? | Setup |
|---|---|---|
| `none` | no | - |
| `ollama` | no | `brew install ollama && ollama pull moondream`; the detector container reaches it at `host.docker.internal:11434` |
| `claude` | yes, 3 cropped frames per candidate | set `ANTHROPIC_API_KEY` (or `ant auth login` when running natively; ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart) |

Haiku 5.5 is the default because the check is a short yes or no on a few frames that runs on every alert, so speed and cost matter more than depth: it is $0.10 / $0.50 per million tokens against $4 / $20 for Opus 5.6. Its accuracy on this check has not been measured yet. Opus 5.6 needs your Anthropic organisation on 30-day data retention; under zero data retention use `claude-opus-5-5`. To add another detector or confirm model, register one function or class in `detector/homeguard/detection.py` or `confirm.py`.
