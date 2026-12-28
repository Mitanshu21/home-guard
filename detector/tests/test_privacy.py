import threading

import numpy as np

from homeguard.privacy import FaceBlur


class FakeNet:
    def __init__(self, faces):
        self.faces = faces

    def setInputSize(self, size):  # noqa: N802 - OpenCV's name
        pass

    def detect(self, frame):
        return 1, self.faces


def blur_with(faces) -> FaceBlur:
    b = FaceBlur.__new__(FaceBlur)
    b.net, b._lock = FakeNet(faces), threading.Lock()
    return b


def test_faces_are_pixelated_with_a_margin_and_the_rest_is_untouched():
    rng = np.random.default_rng(0)
    frame = rng.integers(0, 255, (200, 200, 3), dtype=np.uint8)
    out = blur_with(np.array([[80, 80, 40, 40, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0.9]], np.float32))(frame)
    assert (out[:70] == frame[:70]).all() and (out[131:] == frame[131:]).all()
    face = out[70:130, 70:130]
    assert len(np.unique(face.reshape(-1, 3), axis=0)) <= 36  # 6 x 6 blocks: no detail left
    assert out is not frame


def test_no_face_returns_the_frame_as_is():
    frame = np.zeros((10, 10, 3), np.uint8)
    assert blur_with(None)(frame) is frame
