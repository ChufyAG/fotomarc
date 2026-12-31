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


class FaceFinder:
    def __init__(self):
        # From memory: OpenCV cannot open paths with accents on Windows.
        self._model = np.frombuffer(MODEL.read_bytes(), np.uint8)
        self._local = threading.local()  # a detector cannot be shared by threads

    def __call__(self, photo: Image.Image) -> tuple[float, float, float, float] | None:
        """Return the largest face as x, y, width and height, or None."""
        small = photo.convert("RGB")
        small.thumbnail((SIDE, SIDE))
        if not hasattr(self._local, "net"):
            self._local.net = cv2.FaceDetectorYN.create(
                "onnx", self._model, np.empty(0, np.uint8), small.size, MIN_SCORE
            )
        self._local.net.setInputSize(small.size)
        faces = self._local.net.detect(np.asarray(small)[..., ::-1].copy())[1]
        if faces is None:
            return None
        scale = photo.width / small.width
        return tuple(float(v) * scale for v in max(faces, key=lambda f: f[2] * f[3])[:4])
