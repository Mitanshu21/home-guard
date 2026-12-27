import logging
import time
from pathlib import Path

import cv2
import requests

log = logging.getLogger(__name__)

TITLES = {"furniture": "{subject} chewing or damaging the {zone}", "surface": "{subject} climbing on the {zone}",
          "danger": "{subject} near the {zone}"}


def send(event, image, note: str, cfg: dict) -> Path:
    """Save the snapshot, then push it to every configured channel."""
    title = TITLES[event.kind].format(subject=event.subject.capitalize(), zone=event.zone)
    jpg = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes()
    path = Path(cfg["save_dir"]) / f"{time.strftime('%Y%m%d-%H%M%S')}-{event.kind}-{event.subject}.jpg"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(jpg)
    urgent = event.kind != "furniture" or event.subject == "baby"

    if topic := cfg["ntfy"]["topic"]:
        ascii_ = lambda s: s.encode("ascii", "ignore").decode()  # HTTP headers must be plain ASCII
        _try("ntfy", requests.put, f"{cfg['ntfy']['server']}/{topic}", data=jpg, timeout=15, headers={
            "Title": ascii_(title), "Message": ascii_(note[:200] or title), "Filename": path.name,
            "Priority": "urgent" if urgent else "high", "Tags": f"warning,{event.subject}"})
    if (token := cfg["telegram"]["bot_token"]) and cfg["telegram"]["chat_id"]:
        _try("telegram", requests.post, f"https://api.telegram.org/bot{token}/sendPhoto", timeout=15,
             data={"chat_id": cfg["telegram"]["chat_id"], "caption": f"{title}\n{note}".strip()},
             files={"photo": (path.name, jpg, "image/jpeg")})
    log.info("ALERT %s (%s) saved %s", title, note or "unchecked", path)
    return path


def _try(name, call, *args, **kwargs):
    try:
        call(*args, **kwargs).raise_for_status()
    except requests.RequestException as e:  # log the status only: the URL can hold a bot token
        log.error("%s alert failed: %s", name, getattr(e.response, "status_code", None) or type(e).__name__)
