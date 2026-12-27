"""Read camera sources that the API encrypted at rest (AES-256-GCM, see api/src/secrets.ts for the format)."""

import base64

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

PREFIX = "enc:v1:"
AAD = b"home-guard:camera-source"


def open_secret(value: str, key_b64: str | None) -> str:
    """Decrypt an "enc:v1:" value; plain values (rows from before encryption) pass through."""
    if not value.startswith(PREFIX):
        return value
    if not key_b64:
        raise ValueError("camera source is encrypted but SECRETS_KEY is not set")
    raw = base64.b64decode(value[len(PREFIX) :])
    return AESGCM(base64.b64decode(key_b64)).decrypt(raw[:12], raw[12:], AAD).decode()
