"""Looks, several faces, sheets, names, collage, review, Photoshop files and the window."""

import io
import json
import threading
import time
import urllib.error
import urllib.request
from types import SimpleNamespace
from urllib.parse import quote

import numpy as np
import pytest
from PIL import Image, ImageFilter
from pypdf import PdfReader

from fotomarc import cli, psd
from fotomarc.app import Studio, make_server
from fotomarc.batch import Options, run
from fotomarc.collage import best_columns, collage
from fotomarc.compose import SHEETS, compose, sheet_places
from fotomarc.demo import player, write_photos
from fotomarc.faces import FaceFinder
from fotomarc.looks import LOOKS, apply_look
from fotomarc.names import fields_for, read_names
from fotomarc.raster import page_image
from fotomarc.review import review_photo
from fotomarc.template import TemplateError, load


def two_players():
    im = Image.new("RGB", (1600, 1200))
    for i in (0, 1):
        im.paste(player(i, (800, 1200))[0], (800 * i, 0))
    return im


# --- looks


@pytest.mark.parametrize("look", LOOKS)
def test_looks_keep_size_and_transparency(look):
    photo = player(0, (300, 450))[0].convert("RGBA")
    photo.putalpha(Image.linear_gradient("L").resize(photo.size))
    out = apply_look(photo, look)
    assert out.size == photo.size and out.mode == "RGBA"
    assert out.getchannel("A").tobytes() == photo.getchannel("A").tobytes()
    assert look == "none" or out.tobytes() != photo.tobytes()


def test_black_and_white_has_no_colour():
    out = np.asarray(apply_look(player(0, (300, 450))[0], "bw")).astype(int)
    assert abs(out[..., 0] - out[..., 2]).max() <= 1


# --- several people


def test_every_face_gives_a_page_each(tmp_path):
    two_players().save(tmp_path / "pair.jpg", quality=95)
    finder = FaceFinder()
    faces = finder.all(two_players())
    assert len(faces) == 2 and faces[0][0] < 800 < faces[1][0]
    options = Options(finder, dpi=50, every_face=True)
    result = run([tmp_path / "pair.jpg"], [load("poster")], {"team": "A", "year": "2027"}, tmp_path, options)
    assert len(PdfReader(result.pdfs[0]).pages) == 2
    pages = [np.asarray(page_image(result.pdfs[0], i, 40)).astype(int) for i in (0, 1)]
    assert abs(pages[0] - pages[1]).mean() > 3  # two different people


# --- sheets with cut marks


def test_prints_share_a_sheet_and_do_not_touch():
    size, places = sheet_places((100, 150), SHEETS["a3"])
    assert len(places) == 4
    for i, (x, y) in enumerate(places):
        assert 0 <= x <= size[0] - 100 and 0 <= y <= size[1] - 150
        for x2, y2 in places[:i]:
            assert abs(x - x2) >= 100 or abs(y - y2) >= 150


def test_sheet_too_small_says_so():
    with pytest.raises(TemplateError, match="does not fit"):
        sheet_places((297, 420), SHEETS["a4"])


def test_sheets_in_a_batch(tmp_path):
    photos = write_photos(tmp_path / "p", 5, (400, 600))
    options = Options(lambda im: None, dpi=50, sheet="a3")
    result = run(photos, [load("plain-10x15")], {"team": "A", "year": "2027"}, tmp_path, options)
    pages = PdfReader(result.pdfs[0]).pages
    assert len(pages) == 2
    assert sorted(float(v) / 72 * 25.4 for v in pages[0].mediabox[2:]) == pytest.approx([297, 420], abs=0.1)


# --- names


@pytest.mark.parametrize("encoding", ["utf-8-sig", "cp1252"])
@pytest.mark.parametrize("separator", [",", ";"])
def test_names_from_a_spreadsheet(tmp_path, encoding, separator):
    rows = [["Foto", "Nombre", "Dorsal"], ["IMG_1.JPG", "Núria Peña", "7"], ["img_2", "Ona", ""], []]
    path = tmp_path / "n.csv"
    path.write_bytes("\r\n".join(separator.join(r) for r in rows).encode(encoding))
    people = read_names(path)
    assert fields_for(people, tmp_path / "img_1.jpg") == {"name": "Núria Peña", "number": "7"}
    assert fields_for(people, tmp_path / "IMG_2.png") == {"name": "Ona"}
    assert fields_for(people, tmp_path / "other.jpg") == {}


def test_names_need_the_photo_column(tmp_path):
    (tmp_path / "n.csv").write_text("a,b\n1,2\n")
    with pytest.raises(TemplateError, match="photo"):
        read_names(tmp_path / "n.csv")


def test_names_reach_the_page(tmp_path):
    photos = write_photos(tmp_path / "p", 1, (400, 600))
    spec = {"slot": [0, 0, 1, 0.8], "texts": [{"text": "{number} {name}"}]}
    (tmp_path / "t.json").write_text(json.dumps(spec))
    options = Options(lambda im: None, dpi=50, people={"player_1.jpg": {"name": "Ona", "number": "9"}})
    result = run(photos, [load(tmp_path / "t.json")], {}, tmp_path, options)
    assert "9 Ona" in PdfReader(result.pdfs[0]).pages[0].extract_text()


# --- collage


@pytest.mark.parametrize("count", [1, 2, 7, 12, 61])
def test_collage_uses_every_photo(tmp_path, count):
    photo = write_photos(tmp_path / "p", 1, (200, 300))[0]
    told = []
    out = tmp_path / "c.pdf"
    errors = collage([photo] * count, out, lambda im: None, "Título {x}", names=True, dpi=40,
                     tell=lambda *a: told.append(a))  # fmt: skip
    pages = PdfReader(out).pages
    assert not errors and told[-1] == (count, count)
    assert len(pages) == (2 if count > 60 else 1)
    assert sum(p.extract_text().count("player 1") for p in pages) == count
    assert "Título {x}" in pages[0].extract_text()


def test_collage_goes_on_without_a_broken_photo(tmp_path):
    photos = write_photos(tmp_path / "p", 2, (200, 300))
    photos[0].write_bytes(b"no")
    errors = collage(photos, tmp_path / "c.pdf", lambda im: None, dpi=40)
    assert len(errors) == 1 and "player_1.jpg" in errors[0]


def test_collage_shape():
    assert best_columns(12, 420, 297) == 4
    assert best_columns(1, 420, 297) == 1


# --- review


def test_review_tells_good_photos_from_bad_ones():
    finder = FaceFinder()
    photo = player(0, (1600, 2400))[0]
    assert review_photo("a", photo, finder).faces == 1
    blurred = photo.filter(ImageFilter.GaussianBlur(24))
    assert "blurred" in review_photo("b", blurred, finder).remarks
    assert "dark" in review_photo("c", photo.point(lambda v: v * 0.12), finder).remarks
    assert "small" in review_photo("d", photo.resize((400, 600)), finder).remarks
    assert "no face" in review_photo("e", Image.new("RGB", (2000, 2000), "#808080"), finder).remarks


# --- Photoshop


def write_psd(path, photo_name="Foto"):
    from psd_tools import PSDImage

    doc = PSDImage.new("RGB", (400, 600))
    doc.create_pixel_layer(Image.new("RGB", (400, 600), "#204060"), name="back")
    hole = Image.new("RGBA", (200, 300), "#808080")
    hole.paste((0, 0, 0, 0), (0, 0, 60, 60))  # the photo takes the shape of the layer
    doc.create_pixel_layer(hole, name=photo_name, left=100, top=100)
    doc.create_pixel_layer(Image.new("RGB", (400, 40), "#ff8800"), name="band", left=0, top=350)
    doc.save(path)


def test_psd_becomes_a_template(tmp_path):
    write_psd(tmp_path / "card.psd")
    t = load(psd.import_psd(tmp_path / "card.psd", tmp_path / "out"))
    page = compose(t, Image.new("RGB", (900, 900), "#c02020"), {}, lambda im: None, dpi=72)
    im = np.asarray(Image.open(io.BytesIO(page.jpeg)).convert("RGB")).astype(int)
    h, w = im.shape[:2]

    def at(x, y):
        return im[round(y / 600 * h), round(x / 400 * w)]

    assert at(20, 20) == pytest.approx([32, 64, 96], abs=8)  # below
    assert at(200, 200) == pytest.approx([192, 32, 32], abs=8)  # the photo
    assert at(200, 370) == pytest.approx([255, 136, 0], abs=8)  # above it
    assert at(120, 120) == pytest.approx([32, 64, 96], abs=8)  # outside the shape


def test_psd_without_photo_layer_names_the_ones_it_has(tmp_path):
    write_psd(tmp_path / "card.psd", "someone")
    with pytest.raises(TemplateError, match="back, someone, band"):
        psd.import_psd(tmp_path / "card.psd", tmp_path)


def test_psd_text_layer():
    style = {"FontSize": 30.0, "FillColor": {"Values": [1.0, 1.0, 0.0, 0.0]}}
    layer = SimpleNamespace(
        bbox=(100, 50, 300, 90),
        transform=(2.0, 0, 0, 2.0, 200, 88),
        engine_dict={
            "StyleRun": {"RunArray": [{"StyleSheet": {"StyleSheetData": style}}]},
            "ParagraphRun": {"RunArray": [{"ParagraphSheet": {"Properties": {"Justification": 2}}}]},
        },
    )
    text = psd._text("name", layer, (400, 600), 144)
    assert text == {"text": "{name}", "x": 0.5, "y": 0.1467, "size": 30.0, "color": "#ff0000",
                    "align": "center", "max_width": 0.95}  # fmt: skip


# --- command line


def test_cli_collage_review_and_images(tmp_path, capsys):
    write_photos(tmp_path / "Lions", 2, (400, 600))
    out = ["-o", str(tmp_path / "out")]
    assert cli.main(["collage", str(tmp_path / "Lions"), "--title", "Lions", *out]) == 0
    assert cli.main(["review", str(tmp_path / "Lions"), *out]) == 0
    assert "0 of 2" in capsys.readouterr().out  # both are small
    make = ["make", str(tmp_path / "Lions"), "-t", "plain-10x15", "--dpi", "50", "--images", "png",
            "--look", "bw", "--sheet", "a4", *out]  # fmt: skip
    assert cli.main(make) == 0
    assert list((tmp_path / "out" / "images").glob("*.png"))


# --- the window


@pytest.fixture
def window(tmp_path):
    studio = Studio(tmp_path / "work")
    server = make_server(studio, key="secret")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def call(path, data=None, key="secret", raw=False, host=None):
        body = data if raw or data is None else json.dumps(data).encode()
        request = urllib.request.Request(base + path, body, {"X-Key": key} | ({"Host": host} if host else {}))
        try:
            with urllib.request.urlopen(request, timeout=60) as r:
                content = r.read()
                return r.status, json.loads(content) if "json" in r.headers["Content-Type"] else content
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())

    call.studio = studio
    yield call
    studio.watch({"stop": True})
    server.shutdown()
    server.server_close()


def finish(window):
    for _ in range(600):
        job = window("/api/state")[1]["job"]
        if job["state"] != "working":
            return job
        time.sleep(0.05)
    raise AssertionError("it did not finish")


def add_photos(window, tmp_path, count=2):
    for photo in write_photos(tmp_path / "src", count, (400, 600)):
        path = f"/api/upload?set={quote('Lions - Under 12')}&name={photo.name}"
        assert window(path, photo.read_bytes(), raw=True)[0] == 200
    return {"set": "Lions - Under 12", "dpi": 50}


def test_window_is_closed_to_others(window):
    assert window("/", key="other")[0] == 403
    assert window("/api/state", key="")[0] == 403
    assert window("/api/state", host="evil.example")[0] == 403
    assert window("/")[0] == 200


@pytest.mark.parametrize("name", ["../../secret.pdf", "/etc/passwd", "..", "nothing.pdf"])
def test_window_only_gives_its_own_files(window, tmp_path, name):
    (tmp_path / "secret.pdf").write_text("x")
    assert window("/file?path=" + quote(name))[0] in (400, 404)
    assert window("/api/thumb?set=..&name=" + quote(name))[0] == 400


def test_window_makes_pdfs_collage_and_review(window, tmp_path):
    data = add_photos(window, tmp_path)
    window("/api/upload?set=Lions%20-%20Under%2012&name=n.csv", b"photo,name\nplayer_1,Ona\n", raw=True)
    status, picture = window("/api/preview", {**data, "template": "poster", "fields": {"team": "Lions"}})
    assert status == 200 and Image.open(io.BytesIO(picture)).height > 800
    window("/api/make", {**data, "templates": ["poster"], "fields": {"team": "Lions"}, "images": "jpg"})
    job = finish(window)
    assert job["state"] == "done" and job["done"] == 2 and len(job["files"]) == 3
    assert window("/file?path=" + quote(job["files"][0]))[1].startswith(b"%PDF")
    window("/api/collage", {**data, "title": "Lions"})
    assert finish(window)["files"] == ["Lions - Under 12/Lions_collage.pdf"]
    window("/api/review", data)
    assert len(finish(window)["review"]) == 2


def test_window_says_what_is_wrong(window, tmp_path):
    data = add_photos(window, tmp_path, 1)
    window("/api/make", {**data, "templates": []})
    assert finish(window)["error"] == "choose a template"
    assert "digits" in window("/api/preview", {"template": "poster", "fields": {"year": "x"}})[1]["error"]
    assert window("/api/print", {"path": "a.pdf", "printer": "no"})[0] == 400
    assert window("/api/upload?set=a&name=a.exe", b"x", raw=True)[0] == 400
    assert window("/api/nothing", {})[0] == 404


def test_window_edits_a_copy_of_a_template(window):
    copy = window("/api/template?ref=poster")[1]
    spec = copy["template"]
    spec["texts"].append({"text": "{number}", "x": 0.1, "y": 0.1, "size": 90, "color": "#ff0000"})
    assert window("/api/preview", {"spec": spec, "fields": {}})[0] == 200
    assert window("/api/save-template", {"name": "poster", "template": spec})[0] == 400
    assert window("/api/save-template", {"name": "mine", "template": spec})[1] == {"ref": "mine.json"}
    assert "error" in window("/api/save-template", {"name": "mine", "template": {"slot": [0, 0, 9, 9]}})[1]
    mine = [t for t in window("/api/state")[1]["templates"] if t["own"]]
    assert [t["name"] for t in mine] == ["mine"] and "error" not in mine[0]  # the bad one did not replace it
    window("/api/delete", {"template": "mine.json"})
    assert not [t for t in window("/api/state")[1]["templates"] if t["own"]]
    assert len(list((window.studio.folder / "removed").iterdir())) == 1


def test_window_takes_a_psd(window, tmp_path):
    write_psd(tmp_path / "card.psd")
    status, answer = window("/api/template?name=card.psd", (tmp_path / "card.psd").read_bytes(), raw=True)
    assert (status, answer) == (200, {"ref": "card.json"})
    assert window("/api/preview", {"template": "card.json"})[0] == 200


def test_window_makes_photos_as_they_arrive(window, tmp_path):
    data = {"templates": ["plain-10x15"], "team_template": "team", "fields": {"team": "Lions"}, "dpi": 50}
    assert window("/api/watch", data)[0] == 200
    photo = write_photos(tmp_path / "src", 1, (400, 600))[0]
    (window.studio.inbox / "a.jpg").write_bytes(photo.read_bytes())
    (window.studio.inbox / "team_1.jpg").write_bytes(photo.read_bytes())
    for _ in range(200):
        files = {f["path"] for f in window("/api/state")[1]["files"]}
        if len(files) == 2:
            break
        time.sleep(0.05)
    assert files == {"Lions/P001_a_plain-10x15.pdf", "Lions/P002_team_1_team.pdf"}
