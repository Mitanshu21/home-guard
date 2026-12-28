# ADR 0001: Two-stage detection (fast detector + optional vision-model check)

**Status:** accepted, Dec 2026

**Context.** Alerts must be quick, but a detector alone cannot tell "dog lying on the sofa" from "dog chewing the sofa", and a flat camera image cannot tell "on the table" from "behind the table".

**Decision.** A small detector runs on every analysed frame (YOLO26n at first, YOLOX on ONNX Runtime since [ADR 0004](0004-permissive-onnx-detector.md)). Zone rules (overlap, motion, feet position, dwell time, cooldown) turn detections into candidate events. A vision model is optional and only sees candidates: Ollama (local, footage stays home) or Claude (cloud). Detector and confirmer are both pluggable by name.

**Consequences.** Cost and privacy scale with candidates, not frames. The check adds latency to alerts that use it. A failed check never blocks an alert (fail open), because a missed baby alert is worse than a false one.
