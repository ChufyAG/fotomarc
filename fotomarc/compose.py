"""Put one photo into a template and write PDF pages."""

from __future__ import annotations

import io
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageOps
from reportlab.lib.colors import HexColor
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from .looks import apply_look
from .months import draw_calendar
from .template import FIELDS, Template, TemplateError, Text

LOW_DPI = 120
# Width and height in millimetres of the sheets that go in a printer.
SHEETS = {"a4": (210, 297), "a3": (297, 420), "sra3": (320, 450), "a3+": (329, 483)}
CUT_GAP = 6  # millimetres between prints, for the marks


@dataclass
class Page:
    jpeg: bytes
    fields: dict[str, str]
    notes: list[str] = field(default_factory=list)


def crop_box(size, aspect: float, face=None, above=0.5, below=2.0):
    """Return the crop with the given width/height ratio, as large as the photo allows.

    With a face, the crop goes from `above` face heights over it to `below` under
    it, is centred on it and never leaves the photo or cuts the face.
    """
    width, height = size
    if face is None:
        h = min(height, width / aspect)
        w = h * aspect
        left, top = (width - w) / 2, (height - h) * 0.2  # heads are rarely at the bottom
    else:
        fx, fy, fw, fh = face
        h = max(fh * (1 + above + below), fw * 1.2 / aspect)
        h = min(h, height, width / aspect)
        w = h * aspect
        left = min(max(0, fx + fw / 2 - w / 2), width - w)
        top = fy - min(fh * above, max(0, (h - fh) / 2))
        top = min(max(0, top), height - h)
    return tuple(round(v) for v in (left, top, left + w, top + h))


def open_photo(path: Path) -> Image.Image:
    if path.suffix.lower() in (".heic", ".heif"):
        try:
            from pillow_heif import register_heif_opener
        except ImportError as exc:
            raise TemplateError("to read iPhone photos:  pip install 'fotomarc[heic]'") from exc
        register_heif_opener()
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im)
        return im.convert("RGBA" if "A" in im.getbands() or "transparency" in im.info else "RGB")


def compose(
    template: Template,
    photo: Image.Image,
    fields: dict[str, str],
    find_face: Callable,
    remove_background: Callable | None = None,
    dpi: int = 300,
    layers=None,
    look: str | None = None,
) -> Page:
    base, mask, box, over = layers or template.layers(dpi)
    page = base.copy()
    notes = []
    slot = (box[2] - box[0], box[3] - box[1])

    face = None
    if template.fit == "face":
        face = find_face(photo.convert("RGB"))
        if face is None:
            notes.append("no face found, check the crop")
    if template.cutout:
        if remove_background is None:
            raise TemplateError(
                f"template '{template.name}' removes the background: "
                "install it with  pip install 'fotomarc[cutout]'"
            )
        photo = remove_background(photo).convert("RGBA")

    if template.fit == "contain":
        source = photo.size
        photo = ImageOps.contain(photo, slot, Image.Resampling.LANCZOS)
    else:
        crop = crop_box(photo.size, slot[0] / slot[1], face, template.face_above, template.face_below)
        source = (crop[2] - crop[0], crop[3] - crop[1])
        photo = photo.resize(slot, Image.Resampling.LANCZOS, box=crop)
    photo = apply_look(photo, look)
    real = min(dpi, round(dpi * source[0] / photo.width))
    if real < LOW_DPI:
        notes.append(f"low resolution: {real} dpi")

    at = (box[0] + (slot[0] - photo.width) // 2, box[1] + (slot[1] - photo.height) // 2)
    layer = page.copy()
    layer.paste(photo, at, photo if photo.mode == "RGBA" else None)
    page.paste(layer, (0, 0), mask)
    if over is not None:
        page.paste(over, (0, 0), over)
    out = io.BytesIO()
    page.save(out, "JPEG", quality=93, subsampling=0, dpi=(dpi, dpi))
    return Page(out.getvalue(), fields, notes)


class PdfWriter:
    """Write composed pages to one PDF. The file only appears when it is complete."""

    def __init__(self, path: Path, template: Template, sheet: str | None = None):
        self.path, self.template = path, template
        self.places = [(0.0, 0.0)]
        page = template.page_mm
        if sheet:
            page, self.places = sheet_places(template.page_mm, SHEETS[sheet])
        self.size = tuple(v * mm for v in template.page_mm)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._tmp = path.with_name(path.name + ".part")
        self._canvas = canvas.Canvas(str(self._tmp), pagesize=tuple(v * mm for v in page))
        self._canvas.setTitle(path.stem)
        self.pages = 0

    def add(self, page: Page) -> None:
        width, height = self.size
        place = self.pages % len(self.places)
        if place == 0 and self.pages:
            self._canvas.showPage()
        self._canvas.saveState()
        self._canvas.translate(*(v * mm for v in self.places[place]))
        if len(self.places) > 1 or self.places[0] != (0, 0):
            _cut_marks(self._canvas, width, height)
        self._canvas.drawImage(ImageReader(io.BytesIO(page.jpeg)), 0, 0, width, height)
        if self.template.calendar:
            draw_calendar(self._canvas, self.template.calendar, int(page.fields["year"]), self.size)
        for text in self.template.texts:
            draw_text(self._canvas, text, page.fields, self.size)
        self._canvas.restoreState()
        self.pages += 1

    def close(self) -> Path | None:
        if not self.pages:
            return None
        self._canvas.save()
        self._tmp.replace(self.path)
        return self.path


def sheet_places(page, sheet):
    """Return the sheet, turned if more prints fit, and the corner of each print on it."""
    best = (0, None, None)
    for size in (sheet, sheet[::-1]):
        across, down = (int((size[i] + CUT_GAP) // (page[i] + CUT_GAP)) for i in (0, 1))
        if across * down > best[0]:
            best = (across * down, size, (across, down))
    count, size, grid = best
    if not count:
        raise TemplateError(
            f"{page[0]:g} x {page[1]:g} mm does not fit in a sheet of "
            f"{sheet[0]} x {sheet[1]} mm"
        )
    free = [size[i] - grid[i] * page[i] - (grid[i] - 1) * CUT_GAP for i in (0, 1)]
    return size, [
        (free[0] / 2 + i * (page[0] + CUT_GAP), size[1] - free[1] / 2 - page[1] - j * (page[1] + CUT_GAP))
        for j in range(grid[1])
        for i in range(grid[0])
    ]


def _cut_marks(c, width: float, height: float) -> None:
    c.setStrokeColor(HexColor("#000000"))
    c.setLineWidth(0.25)
    near, far = 0.8 * mm, 2.8 * mm
    for x, sx in ((0, -1), (width, 1)):
        for y, sy in ((0, -1), (height, 1)):
            c.line(x + sx * near, y, x + sx * far, y)
            c.line(x, y + sy * near, x, y + sy * far)


def draw_text(c, text: Text, fields: dict[str, str], page_size, literal: bool = False) -> None:
    content = text.text if literal else text.text.format_map({**dict.fromkeys(FIELDS, ""), **fields})
    content = content.strip(" -·|")
    if not content:
        return
    font = _font(text.font, content)
    width, height = page_size
    size = text.size
    room = text.max_width * width
    natural = pdfmetrics.stringWidth(content, font, size)
    if natural > room:
        size *= room / natural
        natural = room
    x = text.x * width - {"left": 0, "center": natural / 2, "right": natural}[text.align]
    y = height - text.y * height
    c.setFont(font, size)
    if text.outline:
        c.saveState()
        c.setStrokeColor(HexColor(text.outline))
        c.setLineWidth(size / 10)
        c.setLineJoin(1)
        c.drawString(x, y, content, mode=1)
        c.restoreState()
    c.setFillColor(HexColor(text.color))
    c.drawString(x, y, content)


def _font(path: str | None, content: str) -> str:
    if path is None:
        try:
            content.encode("cp1252")
        except UnicodeEncodeError as exc:
            raise TemplateError(
                f'"{content}" needs a font with those letters: set "font" in the template'
            ) from exc
        return "Helvetica-Bold"
    if path not in pdfmetrics.getRegisteredFontNames():
        try:
            pdfmetrics.registerFont(TTFont(path, path))
        except Exception as exc:
            raise TemplateError(f"cannot use the font {Path(path).name}: {exc}") from exc
    return path
