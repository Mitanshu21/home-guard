import hashlib
import sys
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
    assert onnx.providers(None, installed) == installed[2:] + installed[1:2] + installed[:1]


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


@pytest.mark.parametrize("model", ["yolox-nano", "dfine-n"])  # one grid-decoded model, one DETR-style
def test_onnx_models_find_the_dog_on_the_demo_table(model):
    frame = next(f for t, f in camera.frames(str(DEMO), 5, live=False) if t >= 3.0)
    found = OnnxDetector(Settings(onnx_model=model))(frame)
    assert [d.subject for d in found] == ["pet"]
    x1, y1, x2, y2 = found[0].box
    assert 0.55 < (x1 + x2) / 2 < 0.95 and y2 < 0.6  # standing on the table, top right of the room


@pytest.mark.skipif(sys.platform != "darwin", reason="Core ML is only on macOS")
def test_core_ml_finds_the_same_dog_as_the_cpu():
    frame = next(f for t, f in camera.frames(str(DEMO), 5, live=False) if t >= 3.0)
    cpu, mac = (OnnxDetector(Settings(device=d)) for d in ("cpu", "coreml"))
    assert mac.providers[0] == "CoreMLExecutionProvider"
    (a,), (b,) = cpu(frame), mac(frame)
    assert (
        a.subject == b.subject and b.box == pytest.approx(a.box, abs=0.01) and b.conf == pytest.approx(a.conf, abs=0.1)
    )


def test_bench_reports_latency_and_cameras_per_process():
    from homeguard import bench

    r = bench.run(str(DEMO), ["onnx:yolox-nano"], Settings(device="cpu"), frames=5, size=(320, 180), fps=5)
    d = r["detectors"]["onnx:yolox-nano"]
    assert d["providers"] == ["CPUExecutionProvider"] and 0 < d["ms_p50"] <= d["ms_p95"]
    assert d["cameras"] == int(1000 / d["ms_p95"] // 5) and "| onnx:yolox-nano |" in bench.markdown(r)
