"""Read names, numbers and positions from a spreadsheet saved as CSV."""

from __future__ import annotations

import csv
from pathlib import Path

from .template import TemplateError

COLUMNS = {
    "photo": ("photo", "file", "foto", "archivo", "fitxer"),
    "name": ("name", "player", "nombre", "jugador", "nom"),
    "number": ("number", "no", "numero", "número", "dorsal"),
    "position": ("position", "posicion", "posición", "posicio", "posició"),
    "extra": ("extra", "text", "texto"),
    "team": ("team", "equipo", "equip"),
    "category": ("category", "categoria", "categoría"),
}


def read_names(path: Path) -> dict[str, dict[str, str]]:
    """Return the fields of each photo, by its file name in lower case."""
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:  # Excel on Windows
        text = raw.decode("cp1252", "replace")
    lines = text.splitlines()
    if not lines:
        raise TemplateError(f"{path.name} is empty")
    separator = max(";,\t", key=lines[0].count)
    rows = csv.reader(lines, delimiter=separator)
    head = [h.strip().lower() for h in next(rows)]
    where = {key: i for i, h in enumerate(head) for key, words in COLUMNS.items() if h in words}
    if "photo" not in where:
        raise TemplateError(f'{path.name} needs a column called "photo" with the name of each file')
    people = {}
    for row in rows:
        row = [cell.strip() for cell in row] + [""] * len(head)
        photo = row[where["photo"]]
        if photo:
            people[photo.lower()] = {k: row[i] for k, i in where.items() if k != "photo" and row[i]}
    return people


def fields_for(people: dict[str, dict[str, str]], photo: Path) -> dict[str, str]:
    return people.get(photo.name.lower()) or people.get(photo.stem.lower()) or {}
