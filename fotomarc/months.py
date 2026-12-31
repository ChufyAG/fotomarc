"""Draw a year calendar as vector text, so the dates are always right."""

from __future__ import annotations

import calendar
import datetime as dt

from reportlab.lib.colors import HexColor

NAMES = {
    "ca": (
        "Gener Febrer Març Abril Maig Juny Juliol Agost Setembre Octubre Novembre Desembre",
        "DL DT DC DJ DV DS DG",
    ),
    "es": (
        "Enero Febrero Marzo Abril Mayo Junio Julio Agosto Septiembre Octubre Noviembre Diciembre",
        "L M X J V S D",
    ),
    "en": (
        "January February March April May June July August September October November December",
        "Mo Tu We Th Fr Sa Su",
    ),
}


def month_rows(year: int, month: int) -> list[list[int]]:
    """Weeks from Monday to Sunday; 0 where the day is of another month."""
    return calendar.Calendar(calendar.MONDAY).monthdayscalendar(year, month)


def is_red(year: int, month: int, day: int, holidays: list[str]) -> bool:
    """Sundays and holidays, given as MM-DD (every year) or YYYY-MM-DD."""
    date = dt.date(year, month, day)
    return date.weekday() == 6 or bool({date.isoformat(), f"{date:%m-%d}"} & set(holidays))


def draw_calendar(c, spec, year: int, page_size) -> None:
    months, weekdays = (part.split() for part in NAMES[spec.language])
    page_w, page_h = page_size
    x0, y0 = spec.box[0] * page_w, spec.box[1] * page_h
    width, height = spec.box[2] * page_w, spec.box[3] * page_h
    if spec.background:
        c.setFillColor(HexColor(spec.background))
        c.rect(x0, page_h - y0 - height, width, height, stroke=0, fill=1)
    rows = -(-12 // spec.columns)
    cell_w, cell_h = width / spec.columns, height / rows
    day_w = cell_w * 0.88 / 7
    line = cell_h / 9.2  # name, weekdays, six weeks and a gap
    size = min(line * 0.78, day_w * 0.72)
    dark, red = HexColor(spec.color), HexColor(spec.accent)
    for i, name in enumerate(months):
        left = x0 + (i % spec.columns) * cell_w + cell_w * 0.06
        y = page_h - y0 - (i // spec.columns) * cell_h - line
        c.setFillColor(dark)
        c.setFont("Helvetica-Bold", size * 1.25)
        c.drawCentredString(left + 3.5 * day_w, y, name.upper())
        y -= line * 1.1
        c.setFont("Helvetica", size * 0.8)
        for d, label in enumerate(weekdays):
            c.setFillColor(red if d == 6 else dark)
            c.drawCentredString(left + (d + 0.5) * day_w, y, label)
        c.setStrokeColor(dark)
        c.setLineWidth(size * 0.05)
        c.line(left, y - line * 0.25, left + 7 * day_w, y - line * 0.25)
        c.setFont("Helvetica", size)
        for week in month_rows(year, i + 1):
            y -= line
            for d, day in enumerate(week):
                if day:
                    c.setFillColor(red if is_red(year, i + 1, day, spec.holidays) else dark)
                    c.drawCentredString(left + (d + 0.5) * day_w, y, str(day))
