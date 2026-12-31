"""One page with many photos, each cropped around its face."""

from __future__ import annotations

import io
import math
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image
from reportlab.lib.colors import HexColor
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from .compose import crop_box, draw_text, open_photo
from .looks import apply_look
from .template import TemplateError, Text

MAX_PER_PAGE = 60


def best_columns(count: int, width: float, height: float, wanted: float = 0.8) -> int:
    """The number of columns that makes the cells closest to width/height = wanted."""

    def miss(columns: int) -> float:
        rows = math.ceil(count / columns)
        empty = columns * rows - count
        return abs(math.log(width / columns / (height / rows) / wanted)) + empty * 1.5 / count

    return min(range(1, count + 1), key=miss)


def collage(
    photos: list[Path],
    path: Path,
    find_face: Callable,
    title: str = "",
    page_mm: tuple[float, float] = (420, 297),
    columns: int | None = None,
    names: bool = False,
    background: str = "#ffffff",
    look: str | None = None,
    dpi: int = 300,
    tell: Callable | None = None,
) -> list[str]:
    """Write the collage and return the photos that could not be used, with the reason."""
    if not photos:
        raise TemplateError("there are no photos for the collage")
    light = sum(int(background[i : i + 2], 16) for i in (1, 3, 5)) > 380
    ink = "#1c2430" if light else "#ffffff"
    width, height = page_mm
    margin, gap = min(page_mm) * 0.04, min(page_mm) * 0.012
    head = height * 0.09 if title else 0
    room = (width - 2 * margin + gap, height - 2 * margin - head + gap)
    pages = [photos[i : i + MAX_PER_PAGE] for i in range(0, len(photos), MAX_PER_PAGE)]
    columns = min(columns or best_columns(len(pages[0]), *room), len(pages[0]))
    rows = math.ceil(len(pages[0]) / columns)
    cell = (room[0] / columns - gap, room[1] / rows - gap)
    caption = min(cell[1] * 0.12, 9) if names else 0
    box = (cell[0], cell[1] - caption)
    if min(box) < 5:
        raise TemplateError("the photos would be under 5 mm: use other columns or a larger page")

    def load(photo: Path):
        try:
            im = open_photo(photo)
            rgb = Image.new("RGB", im.size, background)
            rgb.paste(im, mask=im if im.mode == "RGBA" else None)
            crop = crop_box(im.size, box[0] / box[1], find_face(rgb), 0.6, 1.4)
            size = tuple(max(1, min(round(v / 25.4 * dpi), c)) for v, c in
                         zip(box, (crop[2] - crop[0], crop[3] - crop[1]), strict=True))  # fmt: skip
            small = rgb.resize(size, Image.Resampling.LANCZOS, box=crop)
            out = io.BytesIO()
            apply_look(small, look).save(out, "JPEG", quality=92)
            return photo, out, None
        except Exception as exc:  # one bad photo must not stop the page
            return photo, None, f"{photo.name}: {type(exc).__name__}: {exc}"

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    size = (width * mm, height * mm)
    c = canvas.Canvas(str(tmp), pagesize=size)
    c.setTitle(title or path.stem)
    errors, done, used = [], 0, 0
    with ThreadPoolExecutor(4) as pool:
        for page in pages:
            c.setFillColor(HexColor(background))
            c.rect(0, 0, *size, stroke=0, fill=1)
            if title:
                spot = Text(title, y=(margin + head * 0.6) / height, size=head * 1.7, color=ink)
                draw_text(c, spot, {}, size, literal=True)
            place = 0
            for photo, jpeg, error in pool.map(load, page):
                done += 1
                if tell:
                    tell(done, len(photos))
                if error:
                    errors.append(error)
                    continue
                row, column = divmod(place, columns)
                place += 1
                used += 1
                short = columns - len(page) % columns if row == len(page) // columns else 0
                x = margin + (column + short / 2) * (cell[0] + gap)  # a short last row is centred
                top = margin + head + row * (cell[1] + gap)
                c.drawImage(ImageReader(jpeg), x * mm, (height - top - box[1]) * mm, box[0] * mm, box[1] * mm)
                if caption:
                    spot = Text(photo.stem.replace("_", " "), x=(x + cell[0] / 2) / width,
                                y=(top + cell[1] - caption * 0.25) / height, size=caption * 1.9,
                                color=ink, max_width=cell[0] / width)  # fmt: skip
                    draw_text(c, spot, {}, size, literal=True)
            c.showPage()
    if not used:
        raise TemplateError("no photo could be used: " + errors[0])
    c.save()
    tmp.replace(path)
    return errors
