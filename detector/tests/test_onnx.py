import hashlib
from pathlib import Path

import pytest

from homeguard import camera, onnx
from homeguard.detection import OnnxDetector
from homeguard.settings import Settings

DEMO = Path(__file__).parents[2] / "samples" / "demo-room.mp4"


def test_requested_provider_falls_back_to_cpu_and_auto_picks_the_fastest_installed():
    assert onnx.providers("tensorrt", []) == ["TensorrtExecutionProvider", "CPUExecutionProvider"]
    assert onnx.providers("cpu", []) == ["CPUExecutionProvider"]
    installed = ["CPUExecutionProvider", "CoreMLExecutionProvider", "CUDAExecutionProvider"]
    assert onnx.providers(None, installed) == ["CUDAExecutionProvider", "CoreMLExecutionProvider", "CPUExecutionProvider"]


def test_weights_are_verified_before_use(tmp_path, monkeypatch):
    src = tmp_path / "model.onnx"
    src.write_bytes(b"weights")
    good = hashlib.sha256(b"weights").hexdigest()
    monkeypatch.setitem(onnx.MODELS, "good", (src.as_uri(), good))
    monkeypatch.setitem(onnx.MODELS, "bad", (src.as_uri(), "0" * 64))
    assert onnx.weights("good", tmp_path / "cache").read_bytes() == b"weights"
    with pytest.raises(RuntimeError, match="SHA-256"):
        onnx.weights("bad", tmp_path / "cache")
    assert not (tmp_path / "cache" / "bad.onnx").exists()
    assert onnx.weights("own.onnx", tmp_path) == Path("own.onnx")


def test_yolox_finds_the_dog_on_the_demo_table():
    frame = next(f for t, f in camera.frames(str(DEMO), 5, live=False) if t >= 3.0)
    found = OnnxDetector(Settings(onnx_model="yolox-nano"))(frame)
    assert [d.subject for d in found] == ["pet"]
    x1, y1, x2, y2 = found[0].box
    assert 0.55 < (x1 + x2) / 2 < 0.95 and y2 < 0.6  # standing on the table, top right of the room
