"""Turn PDF pages into images, for previews and for sharing on a phone."""

from __future__ import annotations

import threading
from pathlib import Path

from PIL import Image

_LOCK = threading.Lock()  # PDFium works on one thread at a time


def page_image(pdf: Path | bytes, page: int = 0, dpi: int = 100) -> Image.Image:
    import pypdfium2

    with _LOCK:
        document = pypdfium2.PdfDocument(pdf)
        try:
            return document[page].render(scale=dpi / 72).to_pil().convert("RGB")
        finally:
            document.close()


def page_count(pdf: Path) -> int:
    import pypdfium2

    with _LOCK:
        document = pypdfium2.PdfDocument(pdf)
        try:
            return len(document)
        finally:
            document.close()


def export_images(pdf: Path, folder: Path, kind: str = "jpg", dpi: int = 200) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    count = page_count(pdf)
    paths = []
    for i in range(count):
        path = folder / (f"{pdf.stem}.{kind}" if count == 1 else f"{pdf.stem}_{i + 1:03d}.{kind}")
        page_image(pdf, i, dpi).save(path, dpi=(dpi, dpi), **({"quality": 92} if kind == "jpg" else {}))
        paths.append(path)
    return paths
