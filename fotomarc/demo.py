"""Invented photos for the demo and the tests: nobody real is in them."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageColor, ImageDraw, ImageFilter

SHIRTS = ("#2f6fde", "#e2574c", "#f0a830", "#3aa17e")
SKINS = ("#f1c9a5", "#8d5a3a", "#d9a67c", "#5c3a26")


def player(index: int = 0, size=(1600, 2400), shift: float = 0.0) -> tuple[Image.Image, tuple]:
    """Draw a figure on a field; return it with the box of its face."""
    w, h = size
    im = Image.new("RGB", size, "#9fc9e8")
    d = ImageDraw.Draw(im)
    d.rectangle((0, h * 0.62, w, h), fill="#5e8f4e")
    for i in range(0, 10, 2):
        d.rectangle((w * i / 10, h * 0.62, w * (i + 1) / 10, h), fill="#669a55")
    shirt, skin = SHIRTS[index % len(SHIRTS)], SKINS[index % len(SKINS)]
    cx, top = w * (0.5 + shift), h * 0.22
    fw, fh = w * 0.15, w * 0.2
    d.rounded_rectangle((cx - fw * 1.5, h * 0.36, cx + fw * 1.5, h * 0.7), fw * 0.6, fill=shirt)
    for side in (-1, 1):
        x = cx + side * fw * 1.75
        d.rounded_rectangle((x - fw * 0.3, h * 0.38, x + fw * 0.3, h * 0.64), fw * 0.3, fill=skin)
        x = cx + side * fw * 0.65
        d.rounded_rectangle((x - fw * 0.4, h * 0.68, x + fw * 0.4, h * 0.97), fw * 0.3, fill="#22303f")
    d.rectangle((cx - fw * 0.3, top + fh * 0.8, cx + fw * 0.3, h * 0.38), fill=skin)
    face = (cx - fw / 2, top, cx + fw / 2, top + fh)
    d.ellipse((face[0] - fw * 0.06, top - fh * 0.12, face[2] + fw * 0.06, top + fh * 0.7), fill="#33261d")
    d.ellipse((face[0], top + fh * 0.04, face[2], face[3]), fill=skin)
    dark = tuple(int(v * 0.72) for v in ImageColor.getrgb(skin))
    for side in (-1, 1):
        x, y = cx + side * fw * 0.21, top + fh * 0.46
        d.ellipse((x - fw * 0.11, y - fh * 0.04, x + fw * 0.11, y + fh * 0.04), fill="#f7f5f2")
        d.ellipse((x - fw * 0.05, y - fh * 0.04, x + fw * 0.05, y + fh * 0.04), fill="#2a211c")
        d.line((x - fw * 0.13, y - fh * 0.08, x + fw * 0.13, y - fh * 0.09), "#2a211c", round(fw * 0.04))
    d.line((cx, top + fh * 0.48, cx - fw * 0.03, top + fh * 0.62), dark, round(fw * 0.035))
    d.arc(
        (cx - fw * 0.09, top + fh * 0.58, cx + fw * 0.09, top + fh * 0.67), 10, 170, dark, round(fw * 0.035)
    )
    d.chord((cx - fw * 0.19, top + fh * 0.66, cx + fw * 0.19, top + fh * 0.83), 10, 170, fill="#a8443f")
    im = im.filter(ImageFilter.GaussianBlur(fw / 90))
    return im, (face[0], face[1], fw, fh)


def write_photos(folder: Path, count: int = 4, size=(1600, 2400)) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for i in range(count):
        path = folder / f"player_{i + 1}.jpg"
        player(i, size, shift=(-0.12, 0.1, 0.0, 0.15)[i % 4])[0].save(path, quality=92)
        paths.append(path)
    return paths
