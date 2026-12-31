import datetime as dt
import json
import os

import numpy as np
import pytest
from PIL import Image, ImageDraw
from pypdf import PdfReader

from fotomarc import cli, months, printing
from fotomarc.batch import Options, find_photos, run, safe_name
from fotomarc.compose import compose, crop_box
from fotomarc.demo import player, write_photos
from fotomarc.faces import FaceFinder
from fotomarc.template import TemplateError, builtin_names, load
from fotomarc.watch import Watcher

DPI = 72


def pixels(jpeg):
    import io

    return np.asarray(Image.open(io.BytesIO(jpeg)).convert("RGB")).astype(int)


def green_template(tmp_path, draw, size=(595, 842), **data):
    im = Image.new("RGB", size, "#ffffff")
    draw(ImageDraw.Draw(im))
    im.save(tmp_path / "t.png")
    (tmp_path / "t.json").write_text(json.dumps({"image": "t.png", "page_mm": [210, 297], **data}))
    return load(tmp_path / "t.json")


# --- the crop


@pytest.mark.parametrize("aspect", [0.4, 0.68, 1.0, 2.5])
@pytest.mark.parametrize(
    "face", [(700, 500, 200, 260), (0, 0, 200, 260), (1400, 2140, 200, 260), (500, 100, 900, 1200)]
)
def test_crop_keeps_shape_stays_inside_and_holds_the_face(aspect, face):
    left, top, right, bottom = crop_box((1600, 2400), aspect, face)
    assert 0 <= left < right <= 1600 and 0 <= top < bottom <= 2400
    assert (right - left) / (bottom - top) == pytest.approx(aspect, rel=0.01)
    assert top <= face[1] + 1 and bottom >= min(face[1] + face[3], 2400) - 1 or aspect > 1.3
    if face[2] < right - left:
        assert left <= face[0] + 1 and right >= face[0] + face[2] - 1


def test_crop_is_centred_on_the_face():
    left, _, right, _ = crop_box((4000, 3000), 0.7, (2500, 800, 300, 400))
    assert (left + right) / 2 == pytest.approx(2650, abs=2)


def test_crop_without_face_is_as_large_as_possible():
    assert crop_box((1000, 2000), 1.0) == (0, 200, 1000, 1200)


# --- the green area


def test_photo_fills_the_green_area_and_nothing_else(tmp_path):
    t = green_template(tmp_path, lambda d: d.rounded_rectangle((100, 100, 495, 600), 60, "#00ff00"))
    page = pixels(compose(t, Image.new("RGB", (900, 900), "#c02020"), {}, lambda im: None, dpi=DPI).jpeg)
    assert page[350, 300] == pytest.approx([192, 32, 32], abs=6)
    assert page[50, 50] == pytest.approx([255] * 3, abs=6)
    assert page[104, 104] == pytest.approx([255] * 3, abs=12)  # outside the round corner
    r, g, b = page[..., 0], page[..., 1], page[..., 2]
    assert not ((g - np.maximum(r, b)) > 40).any()  # no green line is left


def test_outline_keeps_the_background_for_cutouts(tmp_path):
    def draw(d):
        d.rectangle((0, 0, 595, 842), fill="#ffe0ec")
        d.rectangle((150, 100, 450, 600), outline="#00ff00", width=2)

    t = green_template(tmp_path, draw, cutout=True)
    clear = lambda im: Image.new("RGBA", im.size, (0, 0, 0, 0))  # noqa: E731
    page = pixels(compose(t, Image.new("RGB", (900, 900)), {}, lambda im: None, clear, DPI).jpeg)
    assert abs(page - [255, 224, 236]).max() < 30


def test_grass_is_not_the_photo_area(tmp_path):
    t = green_template(tmp_path, lambda d: d.rectangle((0, 0, 595, 842), fill="#5e8f4e"))
    with pytest.raises(TemplateError, match="green"):
        t.layers(DPI)


@pytest.mark.parametrize(
    "data",
    ['{"slot": [0, 0, 2, 1]}', '{"image": "no.png"}', "{}", '{"slot": [0,0,1,1], "fit": "x"}',
     '{"slot": [0,0,1,1], "colour": 1}', "not json", "[]", '{"slot": [0,0,1,1], "page_mm": [0, 9]}',
        '{"slot": [0,0,1,1], "texts": [{"text": "{player}"}]}', '{"slot": [0,0,1,1], "background": "red"}',
        '{"slot": [0,0,1,1], "texts": [{"text": "a", "align": "up"}]}',
        '{"slot": [0,0,1,1], "calendar": {"box": [0,0,1,1], "language": "fr"}}'],
)  # fmt: skip
def test_bad_templates_say_so(tmp_path, data):
    (tmp_path / "bad.json").write_text(data)
    with pytest.raises(TemplateError, match="bad.json"):
        load(tmp_path / "bad.json")


@pytest.mark.parametrize("name", builtin_names())
def test_builtin_templates_work(name, tmp_path):
    photo, face = player(1)
    photo.save(tmp_path / "Ana.jpg")
    fields = {"team": "Equip Únic", "category": "Aleví", "year": "2027"}
    options = Options(lambda im: face, lambda im: im.convert("RGBA"), DPI)
    t = load(name)
    result = run([tmp_path / "Ana.jpg"], [t], fields, tmp_path / "out", options)
    assert not result.failed, result.rows
    page = PdfReader(result.pdfs[0]).pages[0]
    assert [float(v) / 72 * 25.4 for v in page.mediabox[2:]] == pytest.approx(t.page_mm, abs=0.1)


# --- the calendar


@pytest.mark.parametrize("year", [2025, 2027, 2028])
def test_calendar_dates_are_right(year):
    for month in range(1, 13):
        days = {}
        for week in months.month_rows(year, month):
            for column, day in enumerate(week):
                if day:
                    days[day] = column
        first = dt.date(year, month, 1)
        length = ((first + dt.timedelta(31)).replace(day=1) - first).days
        assert days == {d: dt.date(year, month, d).weekday() for d in range(1, length + 1)}


def test_holidays():
    assert months.is_red(2027, 1, 6, ["01-06"]) and months.is_red(2027, 3, 26, ["2027-03-26"])
    assert not months.is_red(2028, 3, 28, ["2027-03-28"]) and months.is_red(2027, 1, 3, [])


# --- batches


def test_one_bad_photo_does_not_stop_the_others(tmp_path):
    photos = tmp_path / "photos"
    write_photos(photos, 2)
    (photos / "player_10.jpg").write_bytes(b"not a photo")
    out = tmp_path / "out"
    assert cli.main(["make", str(photos), "-t", "print-18x24", "-o", str(out), "--dpi", "72"]) == 1
    assert len(PdfReader(out / "photos_print-18x24.pdf").pages) == 2
    report = (out / "report.csv").read_text(encoding="utf-8-sig")
    assert "player_10.jpg,print-18x24,failed" in report
    assert not list(out.glob("*.part"))


def test_natural_order_and_safe_names(tmp_path):
    for n in ("p10.jpg", "p2.JPG", "p1.png", ".hidden.jpg", "x.txt"):
        (tmp_path / n).touch()
    assert [p.name for p in find_photos(tmp_path)] == ["p1.png", "p2.JPG", "p10.jpg"]
    assert safe_name('../a:b"') == "_a_b_" and safe_name("CON") == "_CON" and safe_name("..") == "photos"


def test_rotated_phone_photos_are_straightened(tmp_path):
    im = Image.new("RGB", (400, 200), "blue")
    im.paste("red", (0, 0, 200, 200))
    exif = im.getexif()
    exif[0x0112] = 6
    im.save(tmp_path / "a.jpg", exif=exif)
    from fotomarc.compose import open_photo

    straight = open_photo(tmp_path / "a.jpg")
    assert straight.size == (200, 400) and straight.getpixel((100, 50))[0] > 200


def test_low_resolution_is_reported():
    page = compose(
        load("print-30x45"), Image.new("RGB", (300, 450)), {}, lambda im: (90, 90, 60, 80), dpi=150
    )
    assert "low resolution" in page.notes[0]


def test_text_is_shrunk_to_fit_and_accents_survive(tmp_path):
    write_photos(tmp_path / "p", 1)
    team = "Associació Esportiva d'Equips Llarguíssims de la Comarca Sencera i Rodalies"
    out = tmp_path / "out"
    args = ["make", str(tmp_path / "p"), "-t", "poster", "--team", team, "-o", str(out), "--dpi", "72"]
    assert cli.main(args) == 0
    assert team in PdfReader(next(out.glob("*.pdf"))).pages[0].extract_text()


def test_finds_the_face_where_it_is():
    photo, (x, y, w, h) = player(0, shift=-0.12)
    fx, fy, fw, fh = FaceFinder()(photo)
    assert x < fx + fw / 2 < x + w and y < fy + fh / 2 < y + h


def test_plain_background_has_no_face():
    assert FaceFinder()(Image.new("RGB", (800, 600), "#8899aa")) is None


def test_cutout_without_rembg_explains_itself(tmp_path, monkeypatch, capsys):
    import sys

    monkeypatch.setitem(sys.modules, "rembg", None)
    write_photos(tmp_path / "p", 1)
    assert cli.main(["make", str(tmp_path / "p"), "-t", "card", "-o", str(tmp_path / "o")]) == 2
    assert "fotomarc[cutout]" in capsys.readouterr().err


# --- the watched folder


def watcher(tmp_path, **kw):
    log = []
    options = Options(lambda im: None, dpi=DPI)
    w = Watcher(tmp_path / "in", tmp_path / "out", [load("print-18x24")], {"year": "2027"}, options,
                log=log.append, **kw)  # fmt: skip
    return w, log


def test_watch_team_folder(tmp_path):
    w, _ = watcher(tmp_path)
    write_photos(tmp_path / "in" / "Lions - Under 12", 2)
    assert w.scan() == 0  # still arriving
    assert w.scan() == 2 and w.scan() == 0
    out = tmp_path / "out" / "Lions - Under 12"
    assert sorted(p.name for p in out.glob("*.pdf")) == [
        "P001_player_1_print-18x24.pdf", "P002_player_2_print-18x24.pdf"]  # fmt: skip
    write_photos(tmp_path / "in" / "Lions - Under 12", 1)
    w.scan(), w.scan()
    assert (out / "photos" / "P003_player_1.jpg").exists()


def test_watch_batch_file_and_printing(tmp_path):
    printed = []
    w, log = watcher(tmp_path, send_to_printer=printed.append)
    write_photos(tmp_path / "in", 1)
    w.scan(), w.scan()
    assert "waiting" in log[-1] and not printed
    (tmp_path / "in" / "instrucciones.json").write_text(
        '{"equipo": "Óliba", "categoria": "Aleví"}', encoding="utf-8"
    )
    assert w.scan() == 1
    assert [p.parent.name for p in printed] == ["Óliba - Aleví"]
    write_photos(tmp_path / "in", 1)
    (tmp_path / "in" / "batch.json").write_text('{"team": "Two", "print": false}')
    w.scan(), w.scan()
    assert (tmp_path / "out" / "Two" / "photos" / "P001_player_1.jpg").exists() and len(printed) == 1


def test_watch_sets_bad_files_aside(tmp_path):
    w, _ = watcher(tmp_path)
    folder = tmp_path / "in" / "Lions"
    folder.mkdir()
    (folder / "bad.jpg").write_bytes(b"nope")
    (tmp_path / "in" / "batch.json").write_text("{")
    os.utime(tmp_path / "in" / "batch.json", (0, 0))
    w.scan(), w.scan()
    names = sorted(p.name for p in (tmp_path / "out" / "failed").iterdir())
    assert names == ["bad.jpg", "bad.jpg.txt", "batch.json", "batch.json.txt"]
    assert not (folder / "bad.jpg").exists()


# --- printing


def test_print_commands(tmp_path, monkeypatch):
    monkeypatch.setattr(printing.shutil, "which", lambda n: f"/bin/{n}")
    pdf = tmp_path / "a.pdf"
    assert printing.print_command(pdf, "Office", "linux") == [
        "lp", "-d", "Office", "-o", "print-scaling=none", "--", str(pdf)]  # fmt: skip
    assert "noscale" in printing.print_command(pdf, "Office", "win32")


def test_watch_survives_a_name_the_font_cannot_write(tmp_path):
    w, _ = watcher(tmp_path)
    w.templates = [load("poster")]
    write_photos(tmp_path / "in" / "東京", 1)
    w.scan(), w.scan()
    assert "needs a font" in (tmp_path / "out" / "failed" / "player_1.jpg.txt").read_text(encoding="utf-8")
