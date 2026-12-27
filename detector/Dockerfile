FROM python:3.12-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg libgl1 libglib2.0-0 curl \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --create-home --uid 1000 app

# CPU-only PyTorch keeps the image small. Override for CUDA builds.
ARG TORCH_INDEX=https://download.pytorch.org/whl/cpu
WORKDIR /app
COPY pyproject.toml ./
COPY homeguard ./homeguard
RUN pip install --no-cache-dir --extra-index-url "$TORCH_INDEX" torch torchvision \
 && pip install --no-cache-dir ".[claude,rfdetr,autozones]" \
 && chown -R app /app

USER app
# Bake the model into the image so the first start needs no download.
RUN python -c "from ultralytics import YOLO; YOLO('yolo26n.pt'); YOLO('yolo26m-seg.pt')"

ENV MEDIA_DIR=/data/media DETECTOR_MODEL=/app/yolo26n.pt DETECTOR_AUTO_ZONES_MODEL=/app/yolo26m-seg.pt
HEALTHCHECK --interval=15s --start-period=60s CMD curl -fsS http://127.0.0.1:9100/healthz || exit 1
CMD ["homeguard-detector", "serve"]
