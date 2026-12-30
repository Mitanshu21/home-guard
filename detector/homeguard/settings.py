from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed config from environment variables (DETECTOR_*), validated at start-up."""

    model_config = SettingsConfigDict(env_prefix="DETECTOR_", env_file=".env", extra="ignore")

    database_url: str = Field("postgresql://homeguard:homeguard@localhost:5432/homeguard", alias="DATABASE_URL")
    media_dir: Path = Field(Path("data/media"), alias="MEDIA_DIR")
    secrets_key: str | None = Field(None, alias="SECRETS_KEY")  # same key as the API; decrypts camera sources
    detector: Literal["onnx", "yolo", "rfdetr"] = "onnx"  # onnx: YOLOX on ONNX Runtime, Apache 2.0 end to end
    onnx_model: str = "dfine-n"  # dfine-n | dfine-s | yolox-nano | yolox-tiny | yolox-s, or a path to such an .onnx
    models_dir: Path = Path.home() / ".cache" / "homeguard"
    threads: int = 4  # ONNX Runtime CPU threads: as fast as all 15 of a laptop, at a quarter of the CPU. 0 lets it pick
    model: str = "yolo26n.pt"  # YOLO weights file (detector=yolo, AGPL-3.0)
    rfdetr_size: Literal["nano", "small", "medium", "large"] = "nano"  # the RF-DETR sizes under Apache 2.0
    auto_zones: bool = True  # find sofas, chairs, tables (and stairs, stoves) on a camera with no zones
    auto_zones_model: str = "yolo26m-seg.pt"  # detector=yolo
    auto_zones_onnx_model: str = (
        "yolox-tiny"  # detector=onnx: found fewer false furniture boxes than D-FINE in the eval
    )
    auto_danger: bool = True  # needs the autozones extra (Grounding DINO); skipped with a warning without it
    auto_danger_model: str = "IDEA-Research/grounding-dino-tiny"
    rescan_hours: float = 24.0
    follow_view: bool = True  # keep zones on their things when the camera or the things move
    device: str | None = None  # cpu, cuda, tensorrt, openvino, coreml or mps; None picks the fastest installed
    confidence: float = 0.35
    child_check: bool = True  # tell children from adults, legs and shoes by their looks (SigLIP 2)
    baby_max_height: float = 0.45  # without child_check: a person shorter than this share of the frame is a baby
    watch: Literal["none", "mlx", "ollama"] = "none"  # local vision model that spots chewing and climbing anywhere
    watch_model: str = ""  # mlx: Qwen3.5 9B, ollama: qwen3-vl
    pet_toys: str = "ball,toy,bone,treat,food,bowl,stick,leash"  # things a pet may have in its mouth
    cry_alerts: bool = True  # listen for crying on cameras that send sound (YAMNet)
    cry_score: float = 0.2  # how much a second must sound like crying, 0 to 1
    blur_faces: bool = False  # pixelate faces in everything stored, shown or sent to a confirm model
    confirm_provider: Literal["none", "claude", "ollama", "mlx"] = "none"
    confirm_model: str = ""
    ollama_url: str = "http://localhost:11434"
    go2rtc_rtsp: str | None = None  # e.g. rtsp://go2rtc:8554: read go2rtc restreams, one camera connection total
    push_base_url: str = "http://localhost:4000"  # phone-browser cameras without go2rtc: read the API's MJPEG relay
    max_fps: float = 10.0  # frames analysed per second at most; the dashboard glides the boxes in between
    grace_s: float = 1.0
    clip_pre_s: float = 4.0
    clip_post_s: float = 4.0
    preview_interval_s: float = 1.0  # the zone editor's still picture; the AI view gets every analysed frame
    stale_after_s: float = 30.0
    reload_interval_s: float = 3.0
    metrics_port: int = 9100
    log_level: str = "INFO"
