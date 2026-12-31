"""The window: a small web server that only this computer can reach."""

from __future__ import annotations

import io
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

from PIL import Image

from . import __version__, printing
from .batch import Options, find_photos, run, safe_name, write_report
from .cli import background_remover
from .collage import collage
from .compose import SHEETS, PdfWriter, compose, open_photo
from .faces import FaceFinder
from .looks import LOOKS
from .months import NAMES
from .names import fields_for, read_names
from .raster import export_images, page_image
from .review import review_folder, write_review
from .template import FIELDS, IMAGE_SUFFIXES, PHOTO_SUFFIXES, TemplateError, builtin_names, load
from .watch import Watcher

PAGE = Path(__file__).parent / "web" / "index.html"
MAX_UPLOAD = 300 * 1024 * 1024
TEMPLATE_FILES = (*IMAGE_SUFFIXES, ".json", ".psd", ".ttf")


class Studio:
    """What the window can do. It keeps everything in one folder."""

    def __init__(self, folder: Path):
        self.folder = folder.expanduser().resolve()
        self.photos, self.templates = self.folder / "photos", self.folder / "templates"
        self.out, self.inbox = self.folder / "out", self.folder / "inbox"
        for path in (self.photos, self.templates, self.out, self.inbox):
            path.mkdir(parents=True, exist_ok=True)
        self.find_face = FaceFinder()
        self._cut = None
        self._lock = threading.Lock()
        self.job: dict = {"state": "idle"}
        self._stop = threading.Event()
        self._watch_stop: threading.Event | None = None
        self.watch_log: list[str] = []

    # --- what there is

    def state(self) -> dict:
        return {
            "version": __version__,
            "folder": str(self.folder),
            "sets": self.sets(),
            "templates": self.template_list(),
            "looks": LOOKS,
            "sheets": list(SHEETS),
            "job": self.job,
            "watching": self._watch_stop is not None,
            "watch_log": self.watch_log[-30:],
            "files": self.files(),
        }

    def sets(self) -> list[dict]:
        folders = sorted((p for p in self.photos.iterdir() if p.is_dir()), key=lambda p: p.name.lower())
        return [{"name": p.name, "count": len(find_photos(p)), "names": (p / "names.csv").exists()}
                for p in folders]  # fmt: skip

    def template_list(self) -> list[dict]:
        own = {p.stem: p for p in sorted(self.templates.iterdir()) if p.suffix.lower() in IMAGE_SUFFIXES}
        own = {k: p for k, p in own.items() if not re.search(r"-(below|above|mask)$", k)}
        own.update({p.stem: p for p in sorted(self.templates.glob("[!.]*.json"))})
        names = [(p.name, True) for p in own.values()] + [(name, False) for name in builtin_names()]
        rows = []
        for ref, mine in names:
            row = {"ref": ref, "name": Path(ref).stem if mine else ref, "own": mine}
            try:
                t = self.template(ref)
                row |= {"page": [round(v / 10, 1) for v in t.page_mm], "cutout": t.cutout,
                        "calendar": t.calendar is not None, "faces": t.fit == "face"}  # fmt: skip
            except TemplateError as exc:
                row["error"] = str(exc)
            rows.append(row)
        return rows

    def files(self) -> list[dict]:
        found = [p for p in self.out.rglob("*") if p.suffix.lower() in (".pdf", ".csv", ".jpg", ".png")
                 and "photos" not in p.relative_to(self.out).parts[:-1]]  # fmt: skip
        rows = []
        for path in found:
            try:
                stat = path.stat()
            except FileNotFoundError:  # replaced or removed at this moment
                continue
            name = path.relative_to(self.out).as_posix()
            rows.append((stat.st_mtime, {"path": name, "size": stat.st_size}))
        return [row for _, row in sorted(rows, key=lambda r: r[0], reverse=True)[:200]]

    def template(self, ref: str):
        if ref in builtin_names():
            return load(ref)
        return load(self._inside(self.templates, ref))

    def _in_language(self, ref: str, data: dict):
        """The built-in calendars follow the language of the window; the others keep their own."""
        template = self.template(ref)
        if template.calendar and ref in builtin_names() and data.get("language") in NAMES:
            template.calendar.language = data["language"]
        return template

    def _inside(self, folder: Path, name: str) -> Path:
        path = (folder / name).resolve()
        if not path.is_relative_to(folder.resolve()) or not path.exists():
            raise TemplateError(f"not found: {name}")
        return path

    def _set(self, data: dict) -> Path:
        path = self._inside(self.photos, str(data.get("set") or ""))
        if path == self.photos:
            raise TemplateError("choose the photos first")
        return path

    def _photos(self, data: dict) -> list[Path]:
        folder = self._set(data)
        chosen = set(data.get("photos") or [])
        photos = [p for p in find_photos(folder) if not chosen or p.name in chosen]
        if not photos:
            raise TemplateError("there are no photos in this group")
        return photos

    def _fields(self, data: dict) -> dict[str, str]:
        fields = {k: str((data.get("fields") or {}).get(k) or "").strip() for k in FIELDS}
        fields["year"] = fields["year"] or str(time.localtime().tm_year)
        if not re.fullmatch(r"\d{4}", fields["year"]) or int(fields["year"]) < 1583:
            raise TemplateError("the year has four digits")
        return {k: v for k, v in fields.items() if v or k in ("team", "category", "year")}

    def _options(self, data: dict, templates: list) -> Options:
        dpi = int(data.get("dpi") or 300)
        look, sheet = data.get("look") or "none", data.get("sheet") or None
        if not 36 <= dpi <= 600 or look not in LOOKS or (sheet and sheet not in SHEETS):
            raise TemplateError("an option is not valid")
        if any(t.cutout for t in templates) and self._cut is None:
            self._cut = background_remover(templates)
        options = Options(self.find_face, self._cut, dpi, bool(data.get("split")), look=look, sheet=sheet)
        options.every_face = bool(data.get("every_face"))
        if data.get("set"):
            people = self._set(data) / "names.csv"
            options.people = read_names(people) if people.exists() else {}
        return options

    # --- adding things

    def add_photo(self, group: str, name: str, body: bytes) -> dict:
        folder = self.photos / safe_name(group or "photos")
        folder.mkdir(exist_ok=True)
        suffix = Path(name).suffix.lower()
        if suffix == ".csv":
            target = folder / "names.csv"
            draft = folder / ".names.csv"
            draft.write_bytes(body)
            try:
                read_names(draft)
                draft.replace(target)
            finally:
                draft.unlink(missing_ok=True)
        elif suffix in PHOTO_SUFFIXES:
            (folder / safe_name(Path(name).name)).write_bytes(body)
        else:
            raise TemplateError(f"{name} is not a photo")
        return {"set": folder.name}

    def add_folder(self, data: dict) -> dict:
        source = Path(str(data.get("path") or "").strip().strip('"')).expanduser()
        if not source.is_absolute() or not source.is_dir():
            raise TemplateError(f"there is no folder {source}")
        photos = find_photos(source)
        if not photos:
            raise TemplateError(f"no photos in {source}")
        folder = self.photos / safe_name(data.get("set") or source.name)
        folder.mkdir(exist_ok=True)
        for photo in photos:
            shutil.copy2(photo, folder / photo.name)
        return {"set": folder.name, "count": len(photos)}

    def add_template(self, name: str, body: bytes) -> dict:
        name = safe_name(Path(name).name)
        suffix = Path(name).suffix.lower()
        if suffix not in TEMPLATE_FILES:
            raise TemplateError(f"{name}: a template is a .png, .jpg, .psd or .json file")
        target = self.templates / name
        target.write_bytes(body)
        if suffix == ".psd":
            from .psd import import_psd

            try:
                target = import_psd(target, self.templates)
            finally:
                (self.templates / name).unlink(missing_ok=True)
        return {"ref": target.name}

    def save_template(self, data: dict) -> dict:
        name = safe_name(str(data.get("name") or ""))
        if name in builtin_names():
            raise TemplateError(f"'{name}' is the name of a built-in template: use another one")
        path = self.templates / f"{name}.json"
        self._draft(data["template"], path)
        return {"ref": path.name}

    def _draft(self, spec: dict, path: Path):
        """Check a template before it takes the place of the good one."""
        for key in ("image", "mask", "overlay"):
            if spec.get(key):
                self._inside(self.templates, spec[key])
        draft = path.with_name(f".draft-{secrets.token_hex(4)}.json")
        try:
            draft.write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            template = load(draft)
            template.name = path.stem
            template.layers(50)
            if path.name != ".draft":
                draft.replace(path)
            return template
        finally:
            draft.unlink(missing_ok=True)

    def read_template(self, ref: str) -> dict:
        """The settings of a template, ready to be edited and saved under another name."""
        t = self.template(ref)
        source = self.templates / ref
        if source.suffix == ".json" and source.exists():
            spec = json.loads(source.read_text(encoding="utf-8-sig"))
            spec.pop("name", None)
            return {"name": t.name, "template": spec}
        if t.image and t.image.parent == self.templates:
            return {"name": t.name, "template": {"image": t.image.name, "page_mm": t.page_mm, "texts": []}}
        built = Path(__file__).parent / "templates" / f"{ref}.json"
        spec = json.loads(built.read_text(encoding="utf-8"))
        if t.image:  # its picture goes with the copy
            shutil.copy2(t.image, self.templates / f"{ref}-below.png")
            spec["image"] = f"{ref}-below.png"
        return {"name": f"{ref}-2", "template": spec}

    def delete(self, data: dict) -> dict:
        """Remove a group of photos or a template of the user, to the folder `removed`."""
        if data.get("set"):
            path = self._set(data)
        else:
            path = self._inside(self.templates, str(data.get("template") or ""))
            if path == self.templates:
                raise TemplateError("choose a template")
        bin_ = self.folder / "removed"
        bin_.mkdir(exist_ok=True)
        shutil.move(path, bin_ / f"{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(2)}-{path.name}")
        return {}

    # --- pictures

    def thumb(self, group: str, name: str, side: int = 320) -> bytes:
        return _jpeg(open_photo(self._inside(self._set({"set": group}), name)), side)

    def preview(self, data: dict) -> bytes:
        """One page as it will be printed, small."""
        if data.get("spec"):
            template = self._draft(data["spec"], self.templates / ".draft")
        else:
            template = self._in_language(str(data.get("template")), data)
        fields = self._fields(data)
        if data.get("set"):
            photos = self._photos({**data, "photos": [data["photo"]] if data.get("photo") else None})
            photo, options = open_photo(photos[0]), self._options(data, [template])
            fields["name"] = re.sub(r"[_\s]+", " ", photos[0].stem).strip()
            fields |= fields_for(options.people, photos[0])
        else:
            from .demo import player

            photo, face = player(1)
            options = Options(lambda im: face, lambda im: im.convert("RGBA"))
            options.look = data.get("look")
        if data.get("spec") or not data.get("set"):  # while editing, texts need something to show
            samples = ("Team", "Category", "2027", "Name", "10", "Position", "Text")
            fields = {**dict(zip(FIELDS, samples, strict=True)), **{k: v for k, v in fields.items() if v}}
        dpi = max(30, min(110, round(900 / max(template.page_mm) * 25.4)))
        page = compose(template, photo, fields, options.find_face, options.remove_background, dpi,
                       look=options.look)  # fmt: skip
        target = self.folder / f".preview-{secrets.token_hex(4)}.pdf"
        writer = PdfWriter(target, template)
        try:
            writer.add(page)
            writer.close()
            return _jpeg(page_image(target.read_bytes(), 0, dpi), 1000)
        finally:
            target.unlink(missing_ok=True)

    # --- work that takes a while

    def start(self, kind: str, data: dict) -> dict:
        work = {"make": self._make, "collage": self._collage, "review": self._review}[kind]
        with self._lock:
            if self.job["state"] == "working":
                raise TemplateError("something is still being made: wait or cancel it")
            self._stop.clear()
            self.job = {"state": "working", "kind": kind, "done": 0, "total": 0}
        threading.Thread(target=self._work, args=(work, data), daemon=True).start()
        return self.job

    def _work(self, work, data: dict) -> None:
        try:
            result = work(data)
            state = "cancelled" if self._stop.is_set() else "done"
            self.job = {**self.job, "state": state, **result}
        except (TemplateError, OSError) as exc:
            self.job = {**self.job, "state": "failed", "error": str(exc)}
        except Exception as exc:
            traceback.print_exc()
            self.job = {**self.job, "state": "failed", "error": f"{type(exc).__name__}: {exc}"}

    def _tell(self, done: int, total: int) -> None:
        self.job = {**self.job, "done": done, "total": total}

    def cancel(self) -> dict:
        self._stop.set()
        return {}

    def _make(self, data: dict) -> dict:
        photos = self._photos(data)
        templates = [self._in_language(ref, data) for ref in data.get("templates") or []]
        if not templates:
            raise TemplateError("choose a template")
        if len({t.name for t in templates}) < len(templates):
            raise TemplateError("two templates have the same name")
        fields, options = self._fields(data), self._options(data, templates)
        options.tell, options.stop = self._tell, self._stop.is_set
        fields["team"] = fields["team"] or self._set(data).name
        out = self.out / safe_name(" - ".join(v for v in (fields["team"], fields["category"]) if v))
        result = run(photos, templates, fields, out, options)
        write_report(result, out / "report.csv")
        files = list(result.pdfs)
        if data.get("images") in ("jpg", "png") and not self._stop.is_set():
            for pdf in result.pdfs:
                files += export_images(pdf, out / "images", data["images"], min(options.dpi, 200))
        return {"rows": result.rows, "files": self._names(files)}

    def _names(self, paths) -> list[str]:
        return [p.relative_to(self.out).as_posix() for p in paths]

    def _collage(self, data: dict) -> dict:
        photos = self._photos(data)
        group = self._set(data).name
        background = data.get("background") or "#ffffff"
        columns = int(data["columns"]) if data.get("columns") else None
        look, size = data.get("look") or "none", data.get("size") or "a3"
        if (not re.fullmatch(r"#[0-9a-fA-F]{6}", background) or look not in LOOKS or size not in SHEETS
                or (columns is not None and columns < 1)):  # fmt: skip
            raise TemplateError("an option is not valid")
        page = SHEETS[size] if data.get("portrait") else SHEETS[size][::-1]
        title = str(data.get("title") or "").strip()
        path = self.out / safe_name(group) / f"{safe_name(title or group)}_collage.pdf"
        errors = collage(photos, path, self.find_face, title, page, columns, bool(data.get("names")),
                         background, look, tell=self._tell)  # fmt: skip
        return {"rows": [[e.split(": ")[0], "collage", "failed", e] for e in errors],
                "files": self._names([path])}  # fmt: skip

    def _review(self, data: dict) -> dict:
        group = self._set(data).name
        rows = review_folder(self._photos(data), self.find_face, self._tell)
        path = self.out / safe_name(group) / "review.csv"
        write_review(rows, path)
        return {"review": [vars(r) for r in rows], "files": self._names([path])}

    # --- photos that arrive while the event goes on

    def watch(self, data: dict) -> dict:
        if data.get("stop"):
            if self._watch_stop:
                self._watch_stop.set()
                self._watch_stop = None
            return {}
        if self._watch_stop:
            raise TemplateError("it is already waiting for photos")
        templates = [self._in_language(ref, data) for ref in data.get("templates") or []]
        if not templates:
            raise TemplateError("choose a template")
        team = [self.template(data["team_template"])] if data.get("team_template") else []
        options = self._options({**data, "set": None}, templates + team)
        fields = self._fields(data)
        stop = self._watch_stop = threading.Event()
        self.watch_log.clear()
        printer = data.get("printer") or None
        send = (lambda pdf: printing.print_pdf(pdf, printer)) if printer else None
        watcher = Watcher(self.inbox, self.out, templates, {"year": fields["year"]}, options, send,
                          self.watch_log.append, team)  # fmt: skip
        if fields["team"]:
            batch = {"team": fields["team"], "category": fields["category"]}
            (self.inbox / "batch.json").write_text(json.dumps(batch), encoding="utf-8")

        def loop():
            try:
                watcher.run_forever(stop=stop.is_set)
            except Exception as exc:
                self.watch_log.append(f"stopped: {exc}")
                self._watch_stop = None

        threading.Thread(target=loop, daemon=True).start()
        return {}

    def print(self, data: dict) -> dict:
        printer = str(data.get("printer") or "")
        if printer not in printing.printers():
            raise TemplateError("choose a printer")
        try:
            printing.print_pdf(self._inside(self.out, str(data.get("path"))), printer)
        except printing.PrintError as exc:
            raise TemplateError(str(exc)) from exc
        return {}

    def open_folder(self, data: dict) -> dict:
        folder = {"out": self.out, "inbox": self.inbox, "templates": self.templates}[data.get("which", "out")]
        if sys.platform == "win32":
            os.startfile(folder)
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(folder)],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # fmt: skip
        return {}


def _jpeg(im: Image.Image, side: int) -> bytes:
    im.thumbnail((side, side))
    flat = Image.new("RGB", im.size, "#ffffff")
    flat.paste(im, mask=im if im.mode == "RGBA" else None)
    out = io.BytesIO()
    flat.save(out, "JPEG", quality=85)
    return out.getvalue()


TYPES = {
    ".pdf": "application/pdf",
    ".csv": "text/csv; charset=utf-8",
    ".jpg": "image/jpeg",
    ".png": "image/png",
}


def make_server(studio: Studio, port: int = 0, key: str | None = None) -> ThreadingHTTPServer:
    key = key or secrets.token_urlsafe(24)

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def _allowed(self, query) -> bool:
            # The name check stops other web pages from reaching this server by DNS tricks.
            port = self.server.server_address[1]
            if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
                return False
            given = self.headers.get("X-Key") or query.get("key", "")
            return secrets.compare_digest(given.encode(), key.encode())

        def _send(self, body, kind="application/json", code=200, name=None):
            if not isinstance(body, bytes):
                body = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            if name:
                self.send_header("Content-Disposition", f"inline; filename*=UTF-8''{quote(name)}")
            self.end_headers()
            self.wfile.write(body)

        def _handle(self, work):
            url = urlsplit(self.path)
            query = {k: v[0] for k, v in parse_qs(url.query).items()}
            size = int(self.headers.get("Content-Length") or 0)
            if not self._allowed(query) or size > MAX_UPLOAD:
                self.close_connection = True
                return self._send({"error": "open the address that fotomarc printed"}, code=403)
            body = self.rfile.read(size)
            try:
                work(url.path, query, body)
            except (TemplateError, OSError, Image.DecompressionBombError) as exc:
                self._send({"error": str(exc)}, code=400)
            except (KeyError, TypeError, ValueError, AttributeError) as exc:
                self._send({"error": f"not understood: {exc}"}, code=400)
            except Exception as exc:
                traceback.print_exc()
                self._send({"error": f"{type(exc).__name__}: {exc}"}, code=500)

        def do_GET(self):
            self._handle(self._get)

        def do_POST(self):
            self._handle(self._post)

        def _get(self, path, query, _):
            if path == "/":
                return self._send(PAGE.read_bytes(), "text/html; charset=utf-8")
            if path == "/api/state":
                return self._send(studio.state())
            if path == "/api/printers":
                return self._send(printing.printers())
            if path == "/api/photos":
                return self._send([p.name for p in find_photos(studio._set(query))])
            if path == "/api/thumb":
                return self._send(studio.thumb(query["set"], query["name"]), "image/jpeg")
            if path == "/api/template":
                return self._send(studio.read_template(query["ref"]))
            if path == "/file":
                file = studio._inside(studio.out, query["path"])
                kind = TYPES.get(file.suffix.lower())
                if kind and file.is_file():
                    return self._send(file.read_bytes(), kind, name=file.name)
            self._send({"error": "not found"}, code=404)

        def _post(self, path, query, body):
            if path == "/api/upload":
                return self._send(studio.add_photo(query.get("set", ""), query["name"], body))
            if path == "/api/template":
                return self._send(studio.add_template(query["name"], body))
            data = json.loads(body or b"{}")
            if path == "/api/preview":
                return self._send(studio.preview(data), "image/jpeg")
            kind = path.removeprefix("/api/")
            if kind in ("make", "collage", "review"):
                return self._send(studio.start(kind, data))
            actions = {"folder": studio.add_folder, "save-template": studio.save_template,
                       "watch": studio.watch, "print": studio.print, "open": studio.open_folder,
                       "delete": studio.delete,
                       "cancel": lambda _: studio.cancel()}  # fmt: skip
            if kind in actions:
                return self._send(actions[kind](data))
            self._send({"error": "not found"}, code=404)

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    server.key = key
    return server


def serve(folder: Path, port: int = 0, browser: bool = True) -> int:
    server = make_server(Studio(folder), port)
    address = f"http://127.0.0.1:{server.server_address[1]}/?key={server.key}"
    print(f"fotomarc is open at {address}\nLeave this open while you work; Ctrl+C closes it.", flush=True)
    if browser:
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
