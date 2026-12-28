# ADR 0004: YOLOX on ONNX Runtime as the default detector

**Status:** accepted, Dec 2026. Supersedes the YOLO26n default from ADR 0001.

**Context.** Ultralytics YOLO is AGPL-3.0. A camera maker or monitoring company cannot ship it, or run it as a
service, in a closed product without an Ultralytics Enterprise licence, so the default build failed the first check
any of them would make. The PyTorch runtime also made the image large and slow to start on ARM boxes.

**Options.** RF-DETR (Apache-2.0) was already an option, but 5 to 10 times slower on CPU and its weights come from
Roboflow's servers. D-FINE and DEIM (Apache-2.0) are more accurate per FLOP but publish PyTorch checkpoints only, so
they need an export step. YOLOX (Apache-2.0) publishes ready ONNX files on GitHub in three sizes.

**Decision.** Default to YOLOX through ONNX Runtime (MIT). Weights are downloaded from YOLOX's GitHub release, pinned
by SHA-256 and baked into the image. Ultralytics and RF-DETR stay available as opt-in extras for comparison. ONNX
Runtime picks TensorRT, CUDA, OpenVINO or Core ML when that build is installed, so one model file covers x86, ARM and
accelerators. Any YOLOX-format `.onnx` (for example one fine-tuned on a customer's footage) loads by path.

**Consequences.** No AGPL code in the default build and no PyTorch in the image. YOLOX-s is about as accurate on COCO
as YOLO26n (40.5 vs 40.9 mAP) but about 3.6 times slower on a 4-core CPU (60 vs 17 ms per frame on GitHub's
runner); YOLOX-tiny matches YOLO26n's speed at lower accuracy (32.8 mAP). Furniture for automatic zones is boxes
instead of outlines. A likely next step is an exported D-FINE-N (Apache-2.0, 42.8 mAP reported, 4M parameters),
which should be at least as accurate as YOLO26n at a similar size; not measured here yet.
