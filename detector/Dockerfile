FROM python:3.12-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg curl \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --create-home --uid 1000 app

# The default image is Apache/MIT licensed end to end: YOLOX on ONNX Runtime, no PyTorch, amd64 and arm64.
# Add "yolo" (AGPL-3.0), "rfdetr" or "autozones" (stairs and stoves) to EXTRAS for the PyTorch options.
ARG EXTRAS=claude
ARG TORCH_INDEX=https://download.pytorch.org/whl/cpu
WORKDIR /app
COPY pyproject.toml ./
COPY homeguard ./homeguard
RUN case ",$EXTRAS," in *,yolo,*|*,rfdetr,*|*,autozones,*) \
      apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/* \
      && pip install --no-cache-dir --extra-index-url "$TORCH_INDEX" torch torchvision;; esac \
 && pip install --no-cache-dir ".[$EXTRAS]" \
 && mkdir -p /data/media \
 && chown -R app /app /data/media

USER app
ENV MEDIA_DIR=/data/media DETECTOR_MODELS_DIR=/app/models
# Bake and verify the ONNX weights so the first start needs no download.
RUN python -c "from pathlib import Path; from homeguard.onnx import MODELS, weights; [weights(m, Path('/app/models')) for m in MODELS]"

HEALTHCHECK --interval=15s --start-period=60s CMD curl -fsS http://127.0.0.1:9100/healthz || exit 1
CMD ["homeguard-detector", "serve"]
