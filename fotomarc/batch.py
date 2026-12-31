"""Run a folder of photos through one or more templates."""

from __future__ import annotations

import csv
import os
import re
from collections import deque
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from .compose import PdfWriter, compose, open_photo
from .names import fields_for
from .template import PHOTO_SUFFIXES, Template


@dataclass
class Options:
    find_face: Callable
    remove_background: Callable | None = None
    dpi: int = 300
    split: bool = False
    look: str | None = None
    every_face: bool = False  # one page for each person; find_face needs .all()
    sheet: str | None = None  # several prints on a sheet, with cut marks
    people: dict[str, dict[str, str]] = field(default_factory=dict)  # from names.read_names
    tell: Callable[[int, int], None] | None = None  # done, total
    stop: Callable[[], bool] = lambda: False
    workers: int = min(4, os.cpu_count() or 1)


@dataclass
class Result:
    pdfs: list[Path] = field(default_factory=list)
    rows: list[tuple[str, str, str, str]] = field(default_factory=list)  # photo template state note

    @property
    def failed(self) -> list[tuple[str, str, str, str]]:
        return [r for r in self.rows if r[2] == "failed"]


def natural_key(path: Path):
    """Sort photo2 before photo10."""
    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", path.name)]


def find_photos(folder: Path) -> list[Path]:
    return sorted(
        (p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in PHOTO_SUFFIXES
         and not p.name.startswith(".")),
        key=natural_key,
    )  # fmt: skip


def safe_name(text: str) -> str:
    """A file name that Windows, macOS and Linux accept."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", text).strip(" .")
    if re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)", name):
        name = f"_{name}"
    return name or "photos"


def _in_order(pool: ThreadPoolExecutor, job, items: Iterable, ahead: int) -> Iterator:
    """Like pool.map, but it never holds more than `ahead` finished pages."""
    pending = deque()
    for item in items:
        pending.append(pool.submit(job, item))
        if len(pending) >= ahead:
            yield pending.popleft().result()
    while pending:
        yield pending.popleft().result()


def run(
    photos: list[Path],
    templates: list[Template],
    fields: dict[str, str],
    out: Path,
    options: Options,
    prefix: str | None = None,
) -> Result:
    """One PDF per template, or one per photo and template with `split`.

    A photo that fails is noted and the others go on.
    """
    result = Result()
    done, total = 0, len(photos) * len(templates)
    title = safe_name(" - ".join(v for v in (fields.get("team"), fields.get("category")) if v))
    with ThreadPoolExecutor(options.workers) as pool:
        for template in templates:
            layers = template.layers(options.dpi)

            def job(photo: Path, template=template, layers=layers):
                try:
                    own = {**fields, "name": re.sub(r"[_\s]+", " ", photo.stem).strip()}
                    own.update(fields_for(options.people, photo))
                    im = open_photo(photo)
                    finders = [options.find_face]
                    if options.every_face and template.fit == "face":
                        faces = options.find_face.all(im.convert("RGB"))
                        finders = [lambda _, face=face: face for face in faces] or finders
                    return photo, [
                        compose(template, im, own, find, options.remove_background, options.dpi, layers,
                                options.look)
                        for find in finders
                    ], None  # fmt: skip
                except Exception as exc:  # one bad photo must not stop the batch
                    return photo, None, f"{type(exc).__name__}: {exc}"

            writer = None if options.split else PdfWriter(
                out / f"{title}_{template.name}.pdf", template, options.sheet
            )
            waiting = (p for p in photos if not options.stop())
            for photo, pages, error in _in_order(pool, job, waiting, options.workers * 2):
                done += 1
                if options.tell:
                    options.tell(done, total)
                if error:
                    result.rows.append((photo.name, template.name, "failed", error))
                    continue
                target = writer or PdfWriter(
                    out / f"{prefix or safe_name(photo.stem)}_{template.name}.pdf", template, options.sheet
                )
                for page in pages:
                    target.add(page)
                if options.split:
                    result.pdfs.append(target.close())
                notes = list(dict.fromkeys(note for page in pages for note in page.notes))
                result.rows.append((photo.name, template.name, "check" if notes else "ok", "; ".join(notes)))
            if writer and not options.stop() and writer.close():
                result.pdfs.append(writer.path)
    return result


def write_report(result: Result, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as f:  # Excel needs the mark
        csv.writer(f).writerows([("photo", "template", "state", "note"), *result.rows])
