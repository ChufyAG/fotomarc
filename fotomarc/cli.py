"""Command line."""

from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from pathlib import Path

from . import __version__
from .batch import Options, find_photos, run, safe_name, write_report
from .collage import collage
from .compose import SHEETS
from .faces import FaceFinder
from .looks import LOOKS
from .months import NAMES
from .names import read_names
from .printing import PrintError, print_pdf
from .raster import export_images
from .review import review_folder, write_review
from .template import TemplateError, builtin_names, load


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="fotomarc", description="Photos into templates.")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "-t",
        "--template",
        action="append",
        required=True,
        metavar="NAME|FILE",
        help="built-in name, or your .json/.png; can be repeated",
    )
    common.add_argument("-o", "--out", type=Path, default=Path("out"), help="output folder")
    common.add_argument("--year", type=int, default=dt.date.today().year)
    common.add_argument("--language", choices=NAMES, help="of the calendar; default: what the template says")
    common.add_argument("--dpi", type=int, default=300)
    common.add_argument("--look", choices=LOOKS, default="none", help="correct light and colour")
    common.add_argument("--every-face", action="store_true", help="one page for each person in a photo")
    common.add_argument("--sheet", choices=SHEETS, help="put several prints on a sheet, with cut marks")
    common.add_argument("--names", type=Path, metavar="CSV", help="names and numbers for each photo")
    common.add_argument("--print", dest="printer", metavar="PRINTER", help="also print there")

    make = sub.add_parser("make", parents=[common], help="turn a folder of photos into PDFs")
    make.add_argument("photos", type=Path)
    make.add_argument("--team", help="default: the name of the folder")
    make.add_argument("--category", default="")
    make.add_argument("--split", action="store_true", help="one PDF per photo")
    make.add_argument("--images", choices=("jpg", "png"), help="also save each page as an image")

    watch = sub.add_parser("watch", parents=[common], help="turn photos into PDFs as they arrive")
    watch.add_argument("inbox", type=Path)
    watch.add_argument("--team-template", metavar="NAME|FILE", help="for the photos called team*, equipo*...")

    page = sub.add_parser("collage", help="put a folder of photos on one page")
    page.add_argument("photos", type=Path)
    page.add_argument("-o", "--out", type=Path, default=Path("out"))
    page.add_argument("--title", default="")
    page.add_argument("--columns", type=int, help="default: what fits best")
    page.add_argument("--names", action="store_true", help="write the name of each photo under it")
    page.add_argument("--size", choices=SHEETS, default="a3")
    page.add_argument("--portrait", action="store_true")
    page.add_argument("--background", default="#ffffff", metavar="#RRGGBB")
    page.add_argument("--look", choices=LOOKS, default="none")

    review = sub.add_parser("review", help="look for blurred, dark or small photos")
    review.add_argument("photos", type=Path)
    review.add_argument("-o", "--out", type=Path, default=Path("out"))

    psd = sub.add_parser("import", help="turn a Photoshop .psd into a template")
    psd.add_argument("psd", type=Path)
    psd.add_argument("-o", "--out", type=Path, help="default: a folder beside the file")

    app = sub.add_parser("app", help="open the window with all of this")
    app.add_argument("--folder", type=Path, default=Path.home() / "fotomarc", help="where the work is kept")
    app.add_argument("--port", type=int, default=0)
    app.add_argument("--no-browser", action="store_true")

    check = sub.add_parser("check", help="say what a template does")
    check.add_argument("template")
    sub.add_parser("templates", help="list the built-in templates")
    demo = sub.add_parser("demo", help="make sample PDFs with invented photos")
    demo.add_argument("-o", "--out", type=Path, default=Path("demo"))
    return parser  # fmt: skip


def background_remover(templates):
    if not any(t.cutout for t in templates):
        return None
    try:
        from rembg import new_session, remove
    except ImportError as exc:
        raise TemplateError(
            "this template removes the background: install it with  pip install 'fotomarc[cutout]'"
        ) from exc
    # Not the default model of rembg: that one is 1 GB and its licence is not open.
    session = new_session("isnet-general-use")
    return lambda photo: remove(photo, session=session)


def _check(ref: str) -> None:
    template = load(ref)
    width, height = template.page_mm
    dpi = 100
    box = template.layers(dpi).box
    w, h = ((box[2] - box[0]) / dpi * 2.54, (box[3] - box[1]) / dpi * 2.54)
    print(f"{template.name}: page {width / 10:g} x {height / 10:g} cm, photo {w:.1f} x {h:.1f} cm")
    print(f"for 300 dpi the crop needs {round(w / 2.54 * 300)} x {round(h / 2.54 * 300)} px")
    for text in template.texts:
        print(f'text: "{text.text}"')


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "templates":
            print("\n".join(builtin_names()))
            return 0
        if args.command == "check":
            _check(args.template)
            return 0
        if args.command == "demo":
            from .demo import write_photos

            write_photos(args.out / "photos", size=(3200, 4800))
            return main(["make", str(args.out / "photos"), "-t", "poster", "-t", "calendar",
                         "-t", "team", "--team", "Demo Team", "--category", "Under 12",
                         "-o", str(args.out)])  # fmt: skip
        if args.command == "app":
            from .app import serve

            return serve(args.folder, args.port, not args.no_browser)
        if args.command == "import":
            from .psd import import_psd

            print(import_psd(args.psd, args.out or args.psd.with_name(args.psd.stem + "-template")))
            return 0
        if args.command == "review":
            return _review(args)
        if args.command == "collage":
            return _collage(args)
        if not 36 <= args.dpi <= 600:
            raise TemplateError("--dpi goes from 36 to 600")
        if not 1583 <= args.year <= 9999:
            raise TemplateError("--year goes from 1583 to 9999")
        templates = [load(ref) for ref in args.template]
        for template in templates:
            if template.calendar and args.language:
                template.calendar.language = args.language
        if len({t.name for t in templates}) < len(templates):
            raise TemplateError("two templates have the same name")
        team = [load(args.team_template)] if getattr(args, "team_template", None) else []
        options = Options(FaceFinder(), background_remover(templates + team), args.dpi)
        options.look, options.every_face, options.sheet = args.look, args.every_face, args.sheet
        if args.names:
            options.people = read_names(args.names)
        if args.command == "watch":
            from .watch import Watcher

            printer = args.printer and (lambda pdf: print_pdf(pdf, args.printer))
            print(f"watching {args.inbox} (Ctrl+C to stop)")
            fields = {"year": str(args.year)}
            Watcher(args.inbox, args.out, templates, fields, options, printer, print, team).run_forever()
        return _make(args, templates, options)
    except KeyboardInterrupt:
        return 0
    except (TemplateError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


def _photos(folder: Path) -> list[Path]:
    photos = find_photos(folder)
    if not photos:
        raise TemplateError(f"no photos in {folder}")
    return photos


def _review(args) -> int:
    rows = review_folder(_photos(args.photos), FaceFinder())
    write_review(rows, args.out / "review.csv")
    for row in rows:
        if not row.ok:
            print(f"{row.photo}: {row.remarks}")
    print(f"{sum(r.ok for r in rows)} of {len(rows)} photos look right; {args.out / 'review.csv'}")
    return 0


def _collage(args) -> int:
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", args.background):
        raise TemplateError('--background is written like "#1a2b3c"')
    if args.columns is not None and args.columns < 1:
        raise TemplateError("--columns must be 1 or more")
    size = SHEETS[args.size]
    path = args.out / f"{safe_name(args.title or args.photos.resolve().name)}_collage.pdf"
    errors = collage(_photos(args.photos), path, FaceFinder(), args.title,
                     size if args.portrait else size[::-1], args.columns, args.names,
                     args.background, args.look)  # fmt: skip
    for error in errors:
        print(f"failed: {error}")
    print(path)
    return 1 if errors else 0


def _make(args, templates, options: Options) -> int:
    photos = _photos(args.photos)
    options.split = args.split
    team = args.team if args.team is not None else args.photos.resolve().name
    fields = {"team": team, "category": args.category, "year": str(args.year)}
    result = run(photos, templates, fields, args.out, options)
    write_report(result, args.out / "report.csv")
    for photo, template, state, note in result.rows:
        if state != "ok":
            print(f"{state}: {photo} ({template}): {note}")
    for pdf in result.pdfs:
        print(pdf)
        if args.images:
            export_images(pdf, args.out / "images", args.images, min(args.dpi, 300))
    code = 1 if result.failed else 0
    if args.printer:
        for pdf in result.pdfs:
            try:
                print_pdf(pdf, args.printer)
            except PrintError as exc:
                print(f"error: not printed: {pdf.name}: {exc}", file=sys.stderr)
                code = 1
    return code
