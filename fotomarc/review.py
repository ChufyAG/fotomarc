"""Look for photos that will not print well."""

from __future__ import annotations

import csv
from collections.abc import Callable
from dataclasses import astuple, dataclass, fields
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from .compose import open_photo

BLURRY, DARK, BRIGHT = 25, 55, 215


@dataclass
class Review:
    photo: str
    width: int
    height: int
    faces: int
    sharpness: int
    light: int
    largest_print_cm: str
    remarks: str

    @property
    def ok(self) -> bool:
        return not self.remarks


def review_photo(name: str, photo: Image.Image, find_face) -> Review:
    photo = photo.convert("RGB")
    faces = find_face.all(photo)
    grey = photo.convert("L")
    if faces:  # what matters is the face, not a blurred background
        x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
        grey = grey.crop((max(0, x), max(0, y), min(photo.width, x + w), min(photo.height, y + h)))
    # At one size, so that the numbers of different cameras can be compared.
    side = 200 if faces else 1000
    if grey.width > side:
        grey = grey.resize((side, max(1, round(grey.height * side / grey.width))), Image.Resampling.LANCZOS)
    pixels = np.asarray(grey)
    sharpness = cv2.Laplacian(pixels, cv2.CV_64F).var()
    light = pixels.mean()
    remarks = []
    if not faces:
        remarks.append("no face found")
    if sharpness < BLURRY:
        remarks.append("may be blurred")
    if light < DARK:
        remarks.append("dark")
    elif light > BRIGHT:
        remarks.append("too bright")
    if max(photo.size) < 1800:
        remarks.append("small: under 20 x 30 cm")
    at_150 = "x".join(f"{v / 150 * 2.54:.0f}" for v in photo.size)
    return Review(name, *photo.size, len(faces), round(sharpness), round(light), at_150, "; ".join(remarks))


def review_folder(photos: list[Path], find_face, tell: Callable | None = None) -> list[Review]:
    rows = []
    for i, path in enumerate(photos, 1):
        try:
            rows.append(review_photo(path.name, open_photo(path), find_face))
        except Exception as exc:  # a broken file is one more thing to report
            rows.append(Review(path.name, 0, 0, 0, 0, 0, "", f"cannot be opened: {exc}"))
        if tell:
            tell(i, len(photos))
    return rows


def write_review(rows: list[Review], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        csv.writer(f).writerows([[c.name for c in fields(Review)], *map(astuple, rows)])
