"""Permissively licensed detection with ONNX Runtime: YOLOX (Apache 2.0) weights, no PyTorch or Ultralytics.

ONNX Runtime (MIT) runs the same file on x86 and ARM CPUs and, where the matching build is installed, on CUDA,
TensorRT, OpenVINO or Core ML. Weights are downloaded once, checked against a SHA-256 and cached.
"""

import hashlib
import logging
import threading
import urllib.request
from pathlib import Path

import cv2
import numpy as np

from .settings import Settings

log = logging.getLogger(__name__)

_RELEASE = "https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0"
# D-FINE (Apache 2.0) exported by .github/workflows/export.yml to this repo's models branch, pinned by commit.
_EXPORTS = "https://raw.githubusercontent.com/Mitanshu21/home-guard/276ba4bfb47afb8c64eb9a8aacd5b27ecab22310"
MODELS = {  # name: (url, sha256). YOLOX COCO mAP 50:95 from its README: nano 25.8, tiny 32.8, s 40.5
    "yolox-nano": (f"{_RELEASE}/yolox_nano.onnx", "c789161ed43c8269fcd4e67c67eeeb4e80c622da2eb296a20bc6007bd18a0b7d"),
    "yolox-tiny": (f"{_RELEASE}/yolox_tiny.onnx", "427cc366d34e27ff7a03e2899b5e3671425c262ea2291f88bb942bc1cc70b0f7"),
    "yolox-s": (f"{_RELEASE}/yolox_s.onnx", "c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063"),
    # D-FINE COCO AP from its README: n 42.8, s 48.5
    "dfine-n": (f"{_EXPORTS}/dfine-n.onnx", "cdb53e030b64980076de64e708295b9000c198b8bbc8603fb0c4c5018000739d"),
    "dfine-s": (f"{_EXPORTS}/dfine-s.onnx", "efade42f6c00b9bfe498bce4c130ecd12ac852707ac71d3d15360d592d45dcdc"),
    "siglip2": (  # SigLIP 2 base (Apache 2.0), image half in half precision: tells children from adults
        "https://huggingface.co/onnx-community/siglip2-base-patch16-224-ONNX/resolve/"
        "dedd1e35000301332db9d8d769b3c0f9d5af72ad/onnx/vision_model_fp16.onnx",
        "a1959f7bd3993a607e48839f6d01e25b876fe76afda301b028b78eef68aabd95",
    ),
    "yamnet": (  # YAMNet (Apache 2.0): sounds, used to hear crying. Same output as Google's own TFLite file
        "https://huggingface.co/zeropointnine/yamnet-onnx/resolve/ac2ca3bd45d12ec1f19f1144205ea529b4e9dedf/yamnet.onnx",
        "1510041dce24a2e9e84ec546807ac408ae496da6d1ed41bc3ccba649623f8e19",
    ),
    "yunet": (  # OpenCV Zoo face detector (MIT), for blurring faces
        "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/"
        "face_detection_yunet_2023mar.onnx",
        "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
    ),
}
# The 80 COCO classes in model output order.
# fmt: off
COCO = (
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat", "traffic light",
    "fire hydrant", "stop sign", "parking meter", "bench", "bird", "cat", "dog", "horse", "sheep", "cow",
    "elephant", "bear", "zebra", "giraffe", "backpack", "umbrella", "handbag", "tie", "suitcase", "frisbee", "skis",
    "snowboard", "sports ball", "kite", "baseball bat", "baseball glove", "skateboard", "surfboard",
    "tennis racket", "bottle", "wine glass", "cup", "fork", "knife", "spoon", "bowl", "banana", "apple", "sandwich",
    "orange", "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair", "couch", "potted plant", "bed",
    "dining table", "toilet", "tv", "laptop", "mouse", "remote", "keyboard", "cell phone", "microwave", "oven",
    "toaster", "sink", "refrigerator", "book", "clock", "vase", "scissors", "teddy bear", "hair drier",
    "toothbrush",
)
# fmt: on
PROVIDERS = {  # DETECTOR_DEVICE -> ONNX Runtime execution provider
    "tensorrt": "TensorrtExecutionProvider",
    "cuda": "CUDAExecutionProvider",
    "openvino": "OpenVINOExecutionProvider",
    "coreml": "CoreMLExecutionProvider",
    "mps": "CoreMLExecutionProvider",
    "cpu": "CPUExecutionProvider",
}
# Core ML runs D-FINE slower than the CPU by default. As an ML Program with a fixed batch size it gets nearly the whole
# graph instead of dozens of small pieces. "ALL" lets macOS split the work between the GPU, Neural Engine and CPU.
COREML = {"ModelFormat": "MLProgram", "MLComputeUnits": "ALL"}
Object = tuple[str, tuple[float, float, float, float], float]  # label, normalised xyxy box, score


def weights(name: str, cache: Path) -> Path:
    """A local .onnx path as is, or a registered model name downloaded into the cache and verified."""
    if name not in MODELS:
        return Path(name)
    url, sha = MODELS[name]
    path = cache / f"{name}.onnx"
    if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != sha:
        cache.mkdir(parents=True, exist_ok=True)
        log.info("downloading model", extra={"model": name, "url": url})
        tmp = path.with_suffix(".part")
        urllib.request.urlretrieve(url, tmp)  # noqa: S310 - fixed https URL from MODELS
        if hashlib.sha256(tmp.read_bytes()).hexdigest() != sha:
            tmp.unlink()
            raise RuntimeError(f"{name}: downloaded file does not match its SHA-256")
        tmp.replace(path)
    return path


def providers(device: str | None, available: list[str]) -> list[str]:
    """The requested provider with CPU as fallback, or with no device the fastest one installed."""
    if device:
        return list(dict.fromkeys([PROVIDERS[device], "CPUExecutionProvider"]))
    return [p for p in dict.fromkeys(PROVIDERS.values()) if p in available] or ["CPUExecutionProvider"]


def _grid(h: int, w: int) -> tuple[np.ndarray, np.ndarray]:
    grids, strides = [], []
    for stride in (8, 16, 32):
        ys, xs = np.mgrid[: h // stride, : w // stride]
        grids.append(np.stack((xs, ys), -1).reshape(-1, 2))
        strides.append(np.full((grids[-1].shape[0], 1), stride))
    return np.concatenate(grids).astype(np.float32), np.concatenate(strides).astype(np.float32)


class OnnxModel:
    """A YOLOX or DETR-style (D-FINE, RT-DETR) ONNX model, shared by all camera workers behind a lock.

    The format is read from the graph: DETR exports take the frame size as a second input and return
    labels, boxes and scores; YOLOX returns raw grid predictions that are decoded and de-duplicated here.
    """

    def __init__(self, s: Settings, model: str | None = None):
        import onnxruntime as ort

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = s.threads
        chosen = providers(s.device, ort.get_available_providers())
        if "CoreMLExecutionProvider" in chosen:
            opts.add_free_dimension_override_by_name("N", 1)  # the batch size in D-FINE exports
            # Threads that wait by spinning burn a CPU core while the GPU works
            opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
        self.session = ort.InferenceSession(
            str(weights(model or s.onnx_model, s.models_dir)),
            opts,
            providers=chosen,
            provider_options=[COREML if p == "CoreMLExecutionProvider" else {} for p in chosen],
        )
        inputs = self.session.get_inputs()
        self.input, (self.h, self.w) = inputs[0].name, inputs[0].shape[2:]
        self.detr = len(inputs) == 2
        self.grid, self.stride = _grid(self.h, self.w)
        self._lock = threading.Lock()
        log.info("onnx model loaded", extra={"providers": self.session.get_providers(), "input": f"{self.w}x{self.h}"})

    def __call__(self, frame: np.ndarray, labels: set[str], conf: float, agnostic: bool) -> list[Object]:
        fh, fw = frame.shape[:2]
        names, rects, scores = self._detr(frame) if self.detr else self._yolox(frame)
        keep = [i for i, (n, sc) in enumerate(zip(names, scores, strict=True)) if sc >= conf and n in labels]
        if not keep:
            return []
        names, rects, scores = [names[i] for i in keep], [rects[i] for i in keep], [scores[i] for i in keep]
        if agnostic:  # one box per animal even when the model calls it both dog and cat
            order = cv2.dnn.NMSBoxes(rects, scores, conf, 0.45)
        else:
            order = cv2.dnn.NMSBoxesBatched(rects, scores, [COCO.index(n) for n in names], conf, 0.45)
        found = []
        for i in np.array(order).flatten():
            x, y, w, h = rects[i]
            box = (max(x / fw, 0.0), max(y / fh, 0.0), min((x + w) / fw, 1.0), min((y + h) / fh, 1.0))
            found.append((names[i], box, scores[i]))
        return found

    def _run(self, feeds: dict) -> list:
        with self._lock:
            return self.session.run(None, feeds)

    def _yolox(self, frame: np.ndarray) -> tuple[list[str], list[list[float]], list[float]]:
        """Letterbox to the input size (pad 114, BGR, 0-255), decode the grid, best class per anchor."""
        fh, fw = frame.shape[:2]
        r = min(self.h / fh, self.w / fw)
        nh, nw = int(fh * r), int(fw * r)
        img = np.full((self.h, self.w, 3), 114, np.uint8)
        img[:nh, :nw] = cv2.resize(frame, (nw, nh), interpolation=cv2.INTER_LINEAR)
        out = self._run({self.input: np.ascontiguousarray(img.transpose(2, 0, 1)[None], dtype=np.float32)})[0][0]
        xy = (out[:, :2] + self.grid) * self.stride / r
        wh = np.exp(out[:, 2:4]) * self.stride / r
        scores = out[:, 4:5] * out[:, 5:]
        cls = scores.argmax(1)
        best = scores[np.arange(len(cls)), cls]
        top = best >= 0.05  # skip the thousands of empty anchors before building Python lists
        rects = np.concatenate((xy - wh / 2, wh), 1)[top]
        return [COCO[c] for c in cls[top]], rects.tolist(), best[top].tolist()

    def _detr(self, frame: np.ndarray) -> tuple[list[str], list[list[float]], list[float]]:
        """Stretch to the input size (RGB, 0-1), as these models are trained; boxes come back in frame pixels."""
        fh, fw = frame.shape[:2]
        img = cv2.cvtColor(cv2.resize(frame, (self.w, self.h), interpolation=cv2.INTER_LINEAR), cv2.COLOR_BGR2RGB)
        blob = np.ascontiguousarray(img.transpose(2, 0, 1)[None], dtype=np.float32) / 255
        size = np.array([[fw, fh]], np.int64)
        labels, boxes, scores = (a[0] for a in self._run({self.input: blob, "orig_target_sizes": size}))
        names = [COCO[int(c)] if 0 <= int(c) < len(COCO) else "" for c in labels]  # contiguous 0-79, as exported
        rects = [[x1, y1, x2 - x1, y2 - y1] for x1, y1, x2, y2 in boxes.tolist()]
        return names, rects, scores.tolist()
