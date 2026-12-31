"""Find the main face of a photo with YuNet, the face detector of OpenCV."""

from __future__ import annotations

import threading
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

MODEL = Path(__file__).parent / "models" / "face_detection_yunet_2023mar.onnx"
SIDE = 960  # enough for a face as small as 1/60 of the photo
MIN_SCORE = 0.7
BACKGROUND = 0.45  # faces under this part of the largest one are passers-by


if hasattr(cv2, "setLogLevel"):
    cv2.setLogLevel(2)  # errors only: OpenCV 5 warns on every photo


class FaceFinder:
    def __init__(self):
        # From memory: OpenCV cannot open paths with accents on Windows.
        self._model = np.frombuffer(MODEL.read_bytes(), np.uint8)
        self._local = threading.local()  # a detector cannot be shared by threads

    def __call__(self, photo: Image.Image) -> tuple[float, float, float, float] | None:
        """Return the largest face as x, y, width and height, or None."""
        return max(self._detect(photo), key=lambda f: f[2] * f[3], default=None)

    def all(self, photo: Image.Image) -> list[tuple[float, float, float, float]]:
        """Return the faces from left to right, without the small ones of the background."""
        faces = self._detect(photo)
        largest = max((f[3] for f in faces), default=0)
        return sorted(f for f in faces if f[3] >= largest * BACKGROUND)

    def _detect(self, photo: Image.Image) -> list[tuple[float, float, float, float]]:
        small = photo.convert("RGB")
        small.thumbnail((SIDE, SIDE))
        if not hasattr(self._local, "net"):
            self._local.net = cv2.FaceDetectorYN.create(
                "onnx", self._model, np.empty(0, np.uint8), small.size, MIN_SCORE
            )
        self._local.net.setInputSize(small.size)
        faces = self._local.net.detect(np.asarray(small)[..., ::-1].copy())[1]
        if faces is None:
            return []
        scale = photo.width / small.width
        return [tuple(float(v) * scale for v in face[:4]) for face in faces]
