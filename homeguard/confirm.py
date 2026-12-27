"""Optional second opinion from a vision model before an alert goes out. Add a provider = add one function."""
import base64
import logging

import cv2
import requests

log = logging.getLogger(__name__)

QUESTIONS = {
    "furniture": "Is the {subject} chewing, biting, scratching or otherwise damaging furniture or household items?",
    "surface": "Is the {subject} standing on or climbing onto a table, chair, counter or other furniture, not the floor?",
    "danger": "Is the {subject} in a risky spot, such as near stairs, a stove, a balcony, an open window or a high edge?",
}
INSTRUCTION = "These are consecutive frames from a home camera. Answer YES or NO as the first word, then one short reason."


def _jpegs(images) -> list[str]:
    return [base64.b64encode(cv2.imencode(".jpg", im)[1].tobytes()).decode() for im in images]


def _claude(prompt: str, images: list[str], cfg: dict) -> str:
    import anthropic

    content = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": d}} for d in images]
    response = anthropic.Anthropic().messages.create(
        model=cfg["model"] or "claude-opus-5-6",
        max_tokens=2000,
        output_config={"effort": "low"},
        messages=[{"role": "user", "content": [*content, {"type": "text", "text": prompt}]}],
    )
    if response.stop_reason == "refusal":
        raise RuntimeError("model declined to answer")
    return next((b.text for b in response.content if b.type == "text"), "")


def _ollama(prompt: str, images: list[str], cfg: dict) -> str:
    r = requests.post(
        f"{cfg['url']}/api/generate",
        json={"model": cfg["model"] or "moondream", "prompt": prompt, "images": images, "stream": False},
        timeout=60,
    )
    r.raise_for_status()
    return r.json()["response"]


PROVIDERS = {"claude": _claude, "ollama": _ollama}


def confirm(kind: str, subject: str, crops, cfg: dict) -> tuple[bool, str]:
    """Returns (send_alert, note). Fails open: if the check itself breaks, the alert still goes out."""
    provider = PROVIDERS.get(cfg["provider"])
    if provider is None:
        return True, ""
    prompt = f"{INSTRUCTION}\n{QUESTIONS[kind].format(subject=subject)}"
    try:
        answer = provider(prompt, _jpegs(crops), cfg).strip()
    except Exception as e:  # noqa: BLE001 - network, auth, refusal: a failed check must never swallow an alert
        log.warning("confirm check failed: %s", e)
        return True, "not double-checked"
    return answer.upper().startswith("YES"), answer
