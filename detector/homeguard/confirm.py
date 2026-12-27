"""Optional second opinion from a vision model before an alert goes out. Add a provider = add one function."""

import base64
import logging
from collections.abc import Callable

import cv2
import numpy as np
import requests

from .settings import Settings

log = logging.getLogger(__name__)
Confirmer = Callable[[str, str, list[np.ndarray]], tuple[bool, str]]

QUESTIONS = {
    "furniture": "Is the {subject} chewing, biting, scratching or otherwise damaging furniture or household items?",
    "surface": "Is the {subject} standing on or climbing onto a table, chair, counter or other furniture?",
    "danger": "Is the {subject} in a risky spot, such as near stairs, a stove, a balcony or an open window?",
}
INSTRUCTION = "These are consecutive frames from a home camera. Answer YES or NO first, then one short reason."


def _claude(prompt: str, images: list[str], s: Settings) -> str:
    import anthropic
    from anthropic.types import ImageBlockParam, TextBlockParam

    content: list[ImageBlockParam | TextBlockParam] = [
        {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": d}} for d in images
    ]
    content.append({"type": "text", "text": prompt})
    response = anthropic.Anthropic().messages.create(
        model=s.confirm_model or "claude-haiku-5-5",
        max_tokens=2000,
        output_config={"effort": "low"},
        messages=[{"role": "user", "content": content}],
    )
    if response.stop_reason == "refusal":
        raise RuntimeError("model declined to answer")
    return next((b.text for b in response.content if b.type == "text"), "")


def _ollama(prompt: str, images: list[str], s: Settings) -> str:
    r = requests.post(
        f"{s.ollama_url}/api/generate",
        json={"model": s.confirm_model or "moondream", "prompt": prompt, "images": images, "stream": False},
        timeout=60,
    )
    r.raise_for_status()
    return str(r.json()["response"])


PROVIDERS: dict[str, Callable[[str, list[str], Settings], str]] = {"claude": _claude, "ollama": _ollama}


def make_confirmer(s: Settings) -> Confirmer:
    provider = PROVIDERS.get(s.confirm_provider)

    def confirm(kind: str, subject: str, crops: list[np.ndarray]) -> tuple[bool, str]:
        """Returns (send_alert, note). Fails open: if the check itself breaks, the alert still goes out."""
        if provider is None:
            return True, ""
        jpegs = [base64.b64encode(cv2.imencode(".jpg", c)[1].tobytes()).decode() for c in crops if c.size]
        try:
            answer = provider(f"{INSTRUCTION}\n{QUESTIONS[kind].format(subject=subject)}", jpegs, s).strip()
        except Exception as e:  # noqa: BLE001 - network, auth, refusal: a failed check must never swallow an alert
            log.warning("confirm check failed", extra={"error": str(e)})
            return True, "not double-checked"
        return answer.upper().startswith("YES"), answer

    return confirm
