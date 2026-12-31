"""Turn a Photoshop file into a template. Photoshop is not needed."""

from __future__ import annotations

import json
import re
from pathlib import Path

from PIL import Image

from .template import FIELDS, TemplateError

PHOTO_LAYERS = ("photo", "foto", "image", "imagen", "player_photo", "player_image", "jugador_foto")
TEXT_LAYERS = {
    "name": ("name", "player_name", "nombre", "nom", "jugador"),
    "team": ("team", "team_name", "equipo", "equip"),
    "category": ("category", "categoria"),
    "year": ("year", "ano", "any"),
    "number": ("number", "numero", "dorsal"),
    "position": ("position", "posicion", "posicio"),
    "extra": ("extra",),
}


def _key(name: str) -> str:
    name = name.strip().lower().translate(str.maketrans("áàéèíïóòúüñ", "aaeeiioouun"))
    return re.sub(r"[\s-]+", "_", name)


def import_psd(path: Path, folder: Path) -> Path:
    """Write the template (a JSON file and its images) and return the JSON.

    The layer called "photo" marks the place of the photo. What is above it is
    drawn over the photo. Text layers called "name", "team", "category", "year",
    "number", "position" or "extra" are filled in for each photo.
    """
    try:
        from psd_tools import PSDImage
        from psd_tools.constants import Resource
    except ImportError as exc:
        raise TemplateError("to read .psd files:  pip install 'fotomarc[psd]'") from exc
    try:
        psd = PSDImage.open(path)
    except Exception as exc:
        raise TemplateError(f"{path.name} cannot be read: {exc}") from exc
    layers = [layer for layer in psd.descendants() if not layer.is_group()]
    photo = next((n for n in layers if _key(n.name) in PHOTO_LAYERS and n.kind != "type"), None)
    if photo is None:
        names = ", ".join(n.name for n in layers) or "none"
        raise TemplateError(f'{path.name} has no layer called "photo". Its layers: {names}')
    if min(photo.size) < 1:
        raise TemplateError(f'the layer "{photo.name}" is empty')
    info = psd.image_resources.get_data(Resource.RESOLUTION_INFO)
    dpi = info.horizontal / 65536 if info else 72
    dpi = dpi if 30 <= dpi <= 2400 else 72

    fillable = {}
    for layer in layers:
        if layer.kind == "type" and layer.is_visible():
            for field, words in TEXT_LAYERS.items():
                if _key(layer.name) in words:
                    fillable[id(layer)] = (field, layer)

    order = {id(layer): i for i, layer in enumerate(layers)}
    spot = order[id(photo)]

    def picture(keep) -> Image.Image:
        def chosen(layer):
            if layer.is_group():
                return layer.is_visible()
            i = order.get(id(layer))
            return i is not None and layer.is_visible() and id(layer) not in fillable and keep(i)

        im = psd.composite(viewport=(0, 0, *psd.size), force=True, alpha=0.0, layer_filter=chosen)
        return im.convert("RGBA")

    folder.mkdir(parents=True, exist_ok=True)
    stem = path.stem
    data = {"page_mm": [round(v / dpi * 25.4, 2) for v in psd.size], "image_fit": "stretch"}
    data["image"] = f"{stem}-below.png"
    picture(lambda i: i < spot).save(folder / data["image"])
    above = picture(lambda i: i > spot)
    if above.getchannel("A").getextrema()[1]:
        data["overlay"] = f"{stem}-above.png"
        above.save(folder / data["overlay"])
    shape = photo.composite(viewport=(0, 0, *psd.size), force=True)
    alpha = shape.convert("RGBA").getchannel("A") if shape else None
    if alpha is None or not alpha.getextrema()[1]:  # hidden layer, or one without pixels
        alpha = Image.new("L", psd.size, 0)
        alpha.paste(255, photo.bbox)
    data["mask"] = f"{stem}-mask.png"
    alpha.save(folder / data["mask"])
    data["texts"] = [_text(field, layer, psd.size, dpi) for field, layer in fillable.values()]
    target = folder / f"{stem}.json"
    target.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return target


def _text(field: str, layer, page, dpi: float) -> dict:
    assert field in FIELDS
    left, top, right, bottom = layer.bbox
    size, colour, align = (bottom - top) * 1.2, "#000000", "left"
    baseline = bottom
    try:
        style = layer.engine_dict["StyleRun"]["RunArray"][0]["StyleSheet"]["StyleSheetData"]
        scale = abs(layer.transform[3]) or 1
        size = float(style.get("FontSize", size / scale)) * scale
        values = [float(v) for v in (style.get("FillColor") or {}).get("Values", [])]
        if len(values) == 4:
            colour = "#" + "".join(f"{round(min(1, max(0, v)) * 255):02x}" for v in values[1:])
        rules = layer.engine_dict["ParagraphRun"]["RunArray"][0]["ParagraphSheet"]["Properties"]
        align = {0: "left", 1: "right", 2: "center"}.get(int(rules.get("Justification", 0)), "center")
        if top < layer.transform[5] <= bottom + size:  # point text: this is its baseline
            baseline = layer.transform[5]
    except (AttributeError, KeyError, IndexError, TypeError, ValueError):
        pass  # the position is right; the look can be corrected in the JSON
    x = {"left": left, "center": (left + right) / 2, "right": right}[align] / page[0]
    room = {"left": 1 - x, "center": 2 * min(x, 1 - x), "right": x}[align]
    return {
        "text": f"{{{field}}}",
        "x": round(x, 4),
        "y": round(baseline / page[1], 4),
        "size": round(size * 72 / dpi, 1),
        "color": colour,
        "align": align,
        "max_width": round(max(0.05, room * 0.95), 3),
    }
