"""Supervisor: keeps one worker per enabled camera in sync with the database, restarts dead workers."""

import logging
import signal
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from . import observability
from .autozones import Scanner
from .confirm import make_confirmer
from .detection import DETECTORS
from .people import make_people
from .privacy import FaceBlur
from .settings import Settings
from .sound import CrySound
from .store import Store
from .watch import make_look
from .worker import CameraWorker

log = logging.getLogger(__name__)


def serve(s: Settings) -> None:
    stopping = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stopping.set())
    store, detector, confirm = Store(s.database_url, s.secrets_key), DETECTORS[s.detector](s), make_confirmer(s)
    scanner = Scanner(s) if s.auto_zones else None
    blur = FaceBlur(s) if s.blur_faces else None
    people, look = make_people(s), make_look(s)
    cry = CrySound(s) if s.cry_alerts else None
    workers: dict[str, CameraWorker] = {}

    def health() -> dict:
        stale = [w.cam.name for w in workers.values() if time.time() - w.last_frame > s.stale_after_s]
        return {"ok": not stale and not stopping.is_set(), "cameras": len(workers), "stale": stale}

    observability.serve(s.metrics_port, health)
    model = {"onnx": s.onnx_model, "yolo": s.model, "rfdetr": s.rfdetr_size}[s.detector]
    log.info("detector ready", extra={"detector": s.detector, "model": model, "confirm": s.confirm_provider})
    revision = -1
    with ThreadPoolExecutor(max_workers=4, thread_name_prefix="io") as pool:
        while not stopping.is_set():
            if (current := store.revision()) != revision:
                revision, wanted = current, {c.id: c for c in store.cameras()}
                for cid, w in list(workers.items()):
                    if cid in wanted and wanted[cid].same_stream(w.cam):
                        w.cam = wanted[cid]  # at most the zones changed: the worker picks them up on its next frame
                    else:
                        workers.pop(cid).stop.set()  # removed, disabled or another address: reconnect
                for cid in wanted.keys() - workers.keys():
                    workers[cid] = CameraWorker(
                        wanted[cid], s, store, detector, confirm, pool, scanner, blur, people, look, cry
                    )
                    workers[cid].start()
            for cid, w in list(workers.items()):
                if not w.is_alive() and not w.stop.is_set():
                    log.error("camera worker died, restarting", extra={"camera": w.cam.name})
                    w.stop.set()  # ends its stream reader, which would otherwise keep decoding forever
                    workers[cid] = CameraWorker(
                        w.cam, s, store, detector, confirm, pool, scanner, blur, people, look, cry
                    )
                    workers[cid].start()
            stopping.wait(s.reload_interval_s)
        for w in workers.values():
            w.stop.set()
    log.info("detector stopped")
