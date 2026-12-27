import os
from pathlib import Path

import yaml

DEFAULTS = {
    "camera": {"source": 0, "fps": 5},
    "detector": {"model": "yolo26n.pt", "confidence": 0.35, "device": None},
    "subjects": {
        "pet": {"classes": ["dog", "cat"]},
        "baby": {"classes": ["person"], "max_height": 0.45},
    },
    "zones": [],
    "rules": {
        "furniture": {"dwell": 3.0, "min_overlap": 0.3, "min_motion": 0.02, "subjects": ["pet", "baby"]},
        "surface": {"dwell": 1.0, "subjects": ["pet", "baby"]},
        "danger": {"dwell": 0.5, "subjects": ["baby", "pet"]},
        "grace": 1.0,
        "cooldown": 60.0,
    },
    "confirm": {"provider": "none", "model": "", "url": "http://localhost:11434"},
    "alerts": {
        "ntfy": {"server": "https://ntfy.sh", "topic": ""},
        "telegram": {"bot_token": "", "chat_id": ""},
        "save_dir": "events",
    },
}


def _merge(base, override):
    if isinstance(base, dict) and isinstance(override, dict):
        return {k: _merge(base.get(k), override.get(k)) for k in base | override}
    return base if override is None else override


def _expand(value):
    """Expand ${ENV_VARS} so secrets can stay out of the file."""
    if isinstance(value, str):
        return os.path.expandvars(value)
    if isinstance(value, dict):
        return {k: _expand(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_expand(v) for v in value]
    return value


def load(path: str | Path) -> dict:
    data = yaml.safe_load(Path(path).read_text()) or {}
    return _expand(_merge(DEFAULTS, data))
