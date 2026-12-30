"""Optional second opinion from a vision model before an alert goes out. Add a provider = add one function."""

import base64
import io
import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import cache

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


MLX_MODEL = "mlx-community/Qwen3.5-9B-MLX-4bit"  # Apache 2.0, 6 GB
MLX_REVISION = "938d8919941c6e7efd3c7150eff7fe9d12afa631"
_mlx_thread = ThreadPoolExecutor(max_workers=1, thread_name_prefix="mlx")  # MLX wants every call from one thread


@cache
def _mlx_load(name: str) -> tuple:
    from mlx_vlm import load

    return load(name, revision=MLX_REVISION if name == MLX_MODEL else None)


def mlx_download(name: str) -> None:
    from huggingface_hub import snapshot_download

    name = name or MLX_MODEL
    snapshot_download(name, revision=MLX_REVISION if name == MLX_MODEL else None)


def _mlx(prompt: str, images: list[str], s: Settings) -> str:
    """Apple silicon only, through MLX: needs the `mac` extra."""

    def run() -> str:
        from mlx_vlm import generate
        from mlx_vlm.prompt_utils import apply_chat_template
        from PIL import Image

        model, processor = _mlx_load(s.confirm_model or MLX_MODEL)
        pictures = [Image.open(io.BytesIO(base64.b64decode(i))) for i in images]
        text = apply_chat_template(processor, model.config, prompt, num_images=len(pictures), enable_thinking=False)
        return str(generate(model, processor, text, image=pictures, max_tokens=60, temperature=0.0, verbose=False).text)

    return _mlx_thread.submit(run).result()


PROVIDERS: dict[str, Callable[[str, list[str], Settings], str]] = {"claude": _claude, "ollama": _ollama, "mlx": _mlx}


def ask(provider: str, model: str, prompt: str, crops: list[np.ndarray], s: Settings) -> str:
    jpegs = [base64.b64encode(cv2.imencode(".jpg", c)[1].tobytes()).decode() for c in crops if c.size]
    return PROVIDERS[provider](prompt, jpegs, s.model_copy(update={"confirm_model": model})).strip()


def make_confirmer(s: Settings) -> Confirmer:
    def confirm(kind: str, subject: str, crops: list[np.ndarray]) -> tuple[bool, str]:
        """Returns (send_alert, note). Fails open: if the check itself breaks, the alert still goes out."""
        if s.confirm_provider == "none":
            return True, ""
        prompt = f"{INSTRUCTION}\n{QUESTIONS[kind].format(subject=subject)}"
        try:
            answer = ask(s.confirm_provider, s.confirm_model, prompt, crops, s)
        except Exception as e:  # noqa: BLE001 - network, auth, refusal: a failed check must never swallow an alert
            log.warning("confirm check failed", extra={"error": str(e)})
            return True, "not double-checked"
        return answer.upper().startswith("YES"), answer

    return confirm
