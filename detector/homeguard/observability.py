"""JSON logs, Prometheus metrics and a /healthz endpoint."""

import json
import logging
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest

FRAMES = Counter("homeguard_frames_total", "Frames analysed", ["camera"])
INFERENCE = Histogram(
    "homeguard_inference_seconds", "Detector time per frame", buckets=(0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1)
)
EVENTS = Counter("homeguard_events_total", "Events recorded", ["camera", "kind", "subject", "status"])
LAST_FRAME = Gauge("homeguard_camera_last_frame_timestamp_seconds", "Unix time of the last frame", ["camera"])
_STD = set(vars(logging.makeLogRecord({})))


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        data = {
            "ts": round(record.created, 3),
            "level": record.levelname.lower(),
            "logger": record.name,
            "msg": record.getMessage(),
            **{k: v for k, v in vars(record).items() if k not in _STD},
        }
        if record.exc_info:
            data["exc"] = self.formatException(record.exc_info)
        return json.dumps(data, default=str)


def setup_logging(level: str) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=level.upper(), handlers=[handler], force=True)
    logging.getLogger("ultralytics").setLevel(logging.WARNING)


def serve(port: int, health: Callable[[], dict]) -> ThreadingHTTPServer:
    """`health()` returns {"ok": bool, ...}; /healthz answers 200 or 503 with it."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/metrics":
                body, ctype, code = generate_latest(), CONTENT_TYPE_LATEST, 200
            elif self.path == "/healthz":
                state = health()
                body, ctype, code = json.dumps(state).encode(), "application/json", 200 if state["ok"] else 503
            else:
                body, ctype, code = b"not found", "text/plain", 404
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args) -> None:
            pass

    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
