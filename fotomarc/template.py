"""Templates: a page, a place for the photo and some text.

A template is a JSON file, an image with a pure green area, or both. The green
area marks where the photo goes, so it can be drawn in any image editor.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import NamedTuple

import cv2
import numpy as np
from PIL import Image, ImageColor, ImageOps

from .months import NAMES

BUILTIN = Path(__file__).parent / "templates"
A3 = (297.0, 420.0)
FITS = ("face", "cover", "contain")
IMAGE_FITS = ("contain", "cover", "stretch")
FIELDS = ("team", "category", "year", "name", "number", "position", "extra")
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg")
PHOTO_SUFFIXES = (*IMAGE_SUFFIXES, ".webp", ".tif", ".tiff", ".heic", ".heif")
# A3 at 700 dpi: more than that is a mistake, and would fill the memory.
MAX_TEMPLATE_PX = 12_000


class TemplateError(ValueError):
    """The template cannot be used; the message says why."""


class Layers(NamedTuple):
    page: Image.Image  # without the photo
    mask: Image.Image  # where the photo is seen
    box: tuple[int, int, int, int]
    over: Image.Image | None  # what is drawn over the photo


@dataclass
class Text:
    text: str
    x: float = 0.5
    y: float = 0.9
    size: float = 48
    color: str = "#000000"
    align: str = "center"
    font: str | None = None
    max_width: float = 0.9
    outline: str | None = None


@dataclass
class Calendar:
    box: tuple[float, float, float, float]
    language: str = "en"
    color: str = "#1c2430"
    accent: str = "#c0392b"
    background: str | None = None
    columns: int = 4
    holidays: list[str] = field(default_factory=list)


@dataclass
class Template:
    name: str
    page_mm: tuple[float, float] = A3
    image: Path | None = None
    image_fit: str = "contain"
    mask: Path | None = None
    overlay: Path | None = None
    background: str = "#ffffff"
    slot: tuple[float, float, float, float] | None = None
    fit: str = "face"
    cutout: bool = False
    face_above: float = 0.5
    face_below: float = 2.0
    texts: list[Text] = field(default_factory=list)
    calendar: Calendar | None = None

    def page_px(self, dpi: int) -> tuple[int, int]:
        return tuple(max(1, round(mm / 25.4 * dpi)) for mm in self.page_mm)

    @cached_property
    def _source(self) -> Image.Image | None:
        return self._open(self.image).convert("RGBA") if self.image else None

    @staticmethod
    def _open(path: Path) -> Image.Image:
        with Image.open(path) as im:
            if max(im.size) > MAX_TEMPLATE_PX:
                raise TemplateError(f"{path.name} is too large: {im.size[0]}x{im.size[1]} px")
            return ImageOps.exif_transpose(im)

    def layers(self, dpi: int) -> Layers:
        """Return the page without the green, the photo area and what goes over it."""
        over = None
        if self.overlay is not None:
            over = self._open(self.overlay).convert("RGBA")
            over = over.resize(self.page_px(dpi), Image.Resampling.LANCZOS)
        return Layers(*self._page_and_area(dpi), over)

    def _page_and_area(self, dpi: int):
        size = self.page_px(dpi)
        page = Image.new("RGB", size, self.background)
        if self._source is not None:
            art = self._source
            if self.image_fit == "stretch":
                art = art.resize(size, Image.Resampling.LANCZOS)
            elif self.image_fit == "cover":
                art = ImageOps.fit(art, size, Image.Resampling.LANCZOS)
            else:
                art = ImageOps.contain(art, size, Image.Resampling.LANCZOS)
            page.paste(art, ((size[0] - art.width) // 2, (size[1] - art.height) // 2), art)
        if self.mask is not None:
            mask = self._open(self.mask).convert("L").resize(size, Image.Resampling.LANCZOS)
            box = mask.point(lambda v: 255 if v > 8 else 0).getbbox()
            if box is None:
                raise TemplateError(f"{self.mask.name} is all black: the photo goes where it is white")
            return page, mask, box
        if self.slot is not None:
            x, y, w, h = self.slot
            box = (
                round(x * size[0]),
                round(y * size[1]),
                round((x + w) * size[0]),
                round((y + h) * size[1]),
            )
            mask = Image.new("L", size, 0)
            mask.paste(255, box)
            return page, mask, box
        return _green_area(page, self.background, self.name)


def _green_area(page: Image.Image, background: str, name: str):
    rgb = np.asarray(page).astype(np.int16)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    # Pure green only: grass and green shirts must not count as the photo area.
    green = ((g > 150) & (r < 110) & (b < 110) & (g - np.maximum(r, b) > 90)).astype(np.uint8)
    contours, _ = cv2.findContours(green, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    biggest = max(contours, key=cv2.contourArea, default=None)
    if biggest is None or cv2.contourArea(biggest) < green.size * 0.01:
        raise TemplateError(
            f"template '{name}' has no pure green (#00ff00) area for the photo; "
            'draw one or set "slot" in its JSON file'
        )
    area = np.zeros_like(green)
    cv2.drawContours(area, [biggest], -1, 1, cv2.FILLED)
    # Take the half-green pixels of the edge too, or they show as a green line.
    edge = max(1, round(min(page.size) / 1200))
    kernel = np.ones((2 * edge + 1, 2 * edge + 1), np.uint8)
    area = cv2.dilate(area, kernel)
    x, y, w, h = cv2.boundingRect(area)
    clean = np.asarray(page).copy()
    if green[area > 0].mean() > 0.5:
        clean[area > 0] = ImageColor.getrgb(background)[:3]
    else:  # only an outline was drawn: keep what is inside it
        line = cv2.dilate(green, kernel)
        clean = cv2.inpaint(clean, line, 3 * edge, cv2.INPAINT_TELEA)
    mask = cv2.GaussianBlur(area * 255, (2 * edge + 1, 2 * edge + 1), 0)
    return Image.fromarray(clean), Image.fromarray(mask), (x, y, x + w, y + h)


def builtin_names() -> list[str]:
    return sorted(p.stem for p in BUILTIN.glob("*.json"))


def load(ref: str | Path) -> Template:
    """Load a template by built-in name or by the path of its JSON or image."""
    path = Path(ref)
    if not path.exists():
        path = BUILTIN / f"{ref}.json"
        if not path.exists():
            raise TemplateError(f"no template '{ref}'; the built-in ones are: {', '.join(builtin_names())}")
    if path.suffix.lower() == ".psd":
        from .psd import import_psd

        return _from_json(import_psd(path, path.with_name(path.stem + "-template")))
    if path.suffix.lower() in IMAGE_SUFFIXES:
        side = path.with_suffix(".json")
        if side.exists():
            return _from_json(side)
        with Image.open(path) as im:
            portrait = im.height >= im.width
        return Template(path.stem, A3 if portrait else A3[::-1], image=path)
    if path.suffix.lower() != ".json":
        raise TemplateError(f"{path.name}: a template must be a .json, .png, .jpg or .psd file")
    return _from_json(path)


def _from_json(path: Path) -> Template:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        data.setdefault("name", path.stem)
        for key in ("image", "mask", "overlay"):
            if data.get(key):
                data[key] = path.parent / data[key]
                if not data[key].is_file():
                    raise TemplateError(f"{key} not found: {data[key].name}")
        data["texts"] = [Text(**t) for t in data.get("texts", [])]
        for text in data["texts"]:
            if text.font:
                text.font = str(path.parent / text.font)
        if data.get("calendar"):
            data["calendar"] = Calendar(**data["calendar"])
        template = Template(**data)
        if len(template.page_mm) != 2 or not all(10 <= mm <= 2000 for mm in template.page_mm):
            raise TemplateError('"page_mm" must be [width, height], from 10 to 2000')
        for box in (template.slot, template.calendar and template.calendar.box):
            if box is None:
                continue
            x, y, w, h = box
            if min(x, y) < 0 or min(w, h) <= 0 or max(x + w, y + h) > 1.0001:
                raise TemplateError("boxes are [x, y, width, height] as fractions of the page")
        if template.fit not in FITS or template.image_fit not in IMAGE_FITS:
            raise TemplateError(f'"fit" is one of {FITS} and "image_fit" one of {IMAGE_FITS}')
        colours = [template.background]
        for text in template.texts:
            colours += [text.color, text.outline or "#000000"]
            text.text.format_map(dict.fromkeys(FIELDS, ""))
            if text.align not in ("left", "center", "right"):
                raise TemplateError('"align" is left, center or right')
        if template.calendar:
            cal = template.calendar
            colours += [cal.color, cal.accent, cal.background or "#000000"]
            if cal.language not in NAMES or cal.columns not in (1, 2, 3, 4, 6):
                raise TemplateError(f"calendar: languages {', '.join(NAMES)}; columns 1, 2, 3, 4 or 6")
        for colour in colours:
            if not re.fullmatch(r"#[0-9a-fA-F]{6}", colour):
                raise TemplateError(f'colours are written like "#1a2b3c", not "{colour}"')
        if template.image is None and template.slot is None and template.mask is None:
            raise TemplateError('it needs an "image" with a green area, a "slot" or a "mask"')
        return template
    except KeyError as exc:
        known = ", ".join(f"{{{name}}}" for name in FIELDS)
        raise TemplateError(f"{path.name}: unknown field {exc} in a text; use {known}") from exc
    except (TypeError, ValueError, AttributeError, IndexError) as exc:
        raise TemplateError(f"{path.name}: {exc}") from exc
