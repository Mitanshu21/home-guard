import base64

import pytest
from cryptography.exceptions import InvalidTag

from homeguard.secrets import open_secret

KEY = base64.b64encode(bytes([1]) * 32).decode()  # TEST_SECRETS_KEY in api/test/setup.ts
# Encrypted by the API's SecretBox (api/test/secrets.test.ts opens the same value), so both sides must agree.
VECTOR = "enc:v1:tfGAazxAWMvGVv6pMVN7anpobyisLTnsHMgjSI4PMKxHl3+pR6j7RtiB6zgT3bs3otOLHLdy171lfOCXD8jtEBuWAw=="


def test_opens_what_the_api_sealed():
    assert open_secret(VECTOR, KEY) == "rtsp://tapo:s3cret@10.0.0.5:554/stream2"


def test_plain_values_pass_through():
    assert open_secret("/samples/demo-room.mp4", None) == "/samples/demo-room.mp4"


def test_needs_the_right_key():
    with pytest.raises(ValueError, match="SECRETS_KEY"):
        open_secret(VECTOR, None)
    with pytest.raises(InvalidTag):
        open_secret(VECTOR, base64.b64encode(bytes([2]) * 32).decode())
