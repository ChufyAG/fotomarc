"""Ready-made corrections of light and colour."""

from __future__ import annotations

from PIL import Image, ImageEnhance, ImageFilter, ImageOps

# sharpness, contrast, colour, brightness
_STEPS = {
    "auto": (1.15, 1.03, 1.08, 1.0),
    "sport": (1.5, 1.12, 1.2, 1.0),
    "soft": (0.6, 0.97, 1.0, 1.05),
    "bw": (1.15, 1.1, 0.0, 1.0),
    "warm": (1.0, 1.02, 0.8, 1.02),
}
LOOKS = ("none", *_STEPS)


def apply_look(photo: Image.Image, look: str | None) -> Image.Image:
    if look in (None, "none"):
        return photo
    sharpness, contrast, colour, brightness = _STEPS[look]
    alpha = photo.getchannel("A") if photo.mode == "RGBA" else None
    im = photo.convert("RGB")
    if look == "auto":
        im = ImageOps.autocontrast(im, cutoff=0.4, preserve_tone=True)
    if look == "soft":
        im = Image.blend(im, im.filter(ImageFilter.GaussianBlur(max(im.size) / 700)), 0.35)
    for enhancer, amount in (
        (ImageEnhance.Contrast, contrast),
        (ImageEnhance.Color, colour),
        (ImageEnhance.Brightness, brightness),
        (ImageEnhance.Sharpness, sharpness),
    ):
        if amount != 1.0:
            im = enhancer(im).enhance(amount)
    if look == "warm":
        r, g, b = im.split()
        im = Image.merge("RGB", (r.point(lambda v: min(255, v * 1.07)), g, b.point(lambda v: v * 0.86)))
    if alpha is not None:
        im.putalpha(alpha)
    return im
