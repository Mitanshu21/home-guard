#!/bin/bash
# Run home-guard with the detector on this Mac instead of in Docker, so it can use the GPU and Neural Engine (Core ML).
# Needs Docker Desktop, a filled-in .env and Python 3.11 or newer. Ctrl+C stops the detector, not the other services.
set -euo pipefail
cd "$(dirname "$0")/.."

set -a
# shellcheck disable=SC1091
. ./.env
set +a
unset ADMIN_EMAIL ADMIN_PASSWORD JWT_SECRET

mkdir -p data/media
compose=(docker compose -f docker-compose.yml -f docker-compose.mac.yml)
"${compose[@]}" --profile docker-detector stop detector # two detectors would raise every alert twice
"${compose[@]}" up -d --build --wait postgres go2rtc api web caddy

if [ ! -x detector/.venv/bin/homeguard-detector ]; then
  python=$(command -v python3.13 || command -v python3.12 || command -v python3.11) ||
    { echo "Python 3.11 or newer is needed: brew install python@3.12" >&2; exit 1; }
  "$python" -m venv detector/.venv
  detector/.venv/bin/pip install -q -e "detector[claude]"
fi

export DATABASE_URL="postgres://homeguard:$POSTGRES_PASSWORD@127.0.0.1:${DB_PORT:-5433}/homeguard"
export MEDIA_DIR="$PWD/data/media"
export DETECTOR_GO2RTC_RTSP="rtsp://127.0.0.1:${RTSP_PORT:-8554}"
export DETECTOR_DEVICE=coreml # .env holds the Docker setting, cpu
exec detector/.venv/bin/homeguard-detector serve
