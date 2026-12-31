"""Command line."""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

from . import __version__
from .batch import Options, find_photos, run, write_report
from .faces import FaceFinder
from .printing import PrintError, print_pdf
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
    common.add_argument("--dpi", type=int, default=300)
    common.add_argument("--print", dest="printer", metavar="PRINTER", help="also print there")

    make = sub.add_parser("make", parents=[common], help="turn a folder of photos into PDFs")
    make.add_argument("photos", type=Path)
    make.add_argument("--team", help="default: the name of the folder")
    make.add_argument("--category", default="")
    make.add_argument("--split", action="store_true", help="one PDF per photo")

    watch = sub.add_parser("watch", parents=[common], help="turn photos into PDFs as they arrive")
    watch.add_argument("inbox", type=Path)

    check = sub.add_parser("check", help="say what a template does")
    check.add_argument("template")
    sub.add_parser("templates", help="list the built-in templates")
    demo = sub.add_parser("demo", help="make sample PDFs with invented photos")
    demo.add_argument("-o", "--out", type=Path, default=Path("demo"))
    return parser  # fmt: skip


def _background_remover(templates):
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
    _, _, box = template.layers(dpi)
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
        if not 36 <= args.dpi <= 600:
            raise TemplateError("--dpi goes from 36 to 600")
        if not 1583 <= args.year <= 9999:
            raise TemplateError("--year goes from 1583 to 9999")
        templates = [load(ref) for ref in args.template]
        if len({t.name for t in templates}) < len(templates):
            raise TemplateError("two templates have the same name")
        options = Options(FaceFinder(), _background_remover(templates), args.dpi)
        if args.command == "watch":
            from .watch import Watcher

            printer = args.printer and (lambda pdf: print_pdf(pdf, args.printer))
            print(f"watching {args.inbox} (Ctrl+C to stop)")
            Watcher(args.inbox, args.out, templates, {"year": str(args.year)}, options, printer).run_forever()
        return _make(args, templates, options)
    except KeyboardInterrupt:
        return 0
    except (TemplateError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


def _make(args, templates, options: Options) -> int:
    photos = find_photos(args.photos)
    if not photos:
        print(f"error: no .jpg or .png photos in {args.photos}", file=sys.stderr)
        return 2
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
    code = 1 if result.failed else 0
    if args.printer:
        for pdf in result.pdfs:
            try:
                print_pdf(pdf, args.printer)
            except PrintError as exc:
                print(f"error: not printed: {pdf.name}: {exc}", file=sys.stderr)
                code = 1
    return code
