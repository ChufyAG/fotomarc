"""Watch a folder: each photo that arrives comes out as a PDF.

Photos go in a subfolder named "Team - Category", or loose in the inbox after
an `instrucciones.json` / `batch.json` file that names the team.
"""

from __future__ import annotations

import json
import re
import shutil
import time
from collections.abc import Callable
from pathlib import Path

from .batch import Options, find_photos, run, safe_name
from .template import Template

BATCH_FILES = ("batch.json", "instrucciones.json")
STATE = ".fotomarc-batch.json"
TEAM_PHOTO = re.compile(r"(?i)(team|equipo|equip|grupo|group)([\W_\d]|$)")


class Watcher:
    def __init__(
        self,
        inbox: Path,
        out: Path,
        templates: list[Template],
        fields: dict[str, str],
        options: Options,
        send_to_printer: Callable[[Path], None] | None = None,
        log: Callable[[str], None] = print,
        team_templates: list[Template] | None = None,
    ):
        self.inbox, self.out, self.templates = inbox, out, templates
        self.fields, self.options, self.log = fields, options, log
        self.send_to_printer = send_to_printer
        self.team_templates = team_templates or []  # for the photos called team*, equipo*...
        self._seen: dict[Path, tuple[int, int]] = {}
        self._told = False
        options.split = True
        inbox.mkdir(parents=True, exist_ok=True)

    def scan(self) -> int:
        """Handle every photo that has stopped growing since the last scan."""
        self._read_batch_file()
        jobs = [(p, self._current()) for p in self._settled(self.inbox)]
        for folder in sorted(p for p in self.inbox.iterdir() if p.is_dir()):
            team, _, category = folder.name.partition(" - ")
            batch = {"team": team.strip(), "category": category.strip()}
            jobs += [(p, batch) for p in self._settled(folder)]
        done = 0
        for photo, batch in jobs:
            if batch is None:
                if not self._told:
                    self.log(f"{photo.name}: waiting for {BATCH_FILES[0]} or a team folder")
                    self._told = True
                continue
            self._handle(photo, batch)
            done += 1
        return done

    def run_forever(self, every: float = 1.0, stop: Callable[[], bool] = lambda: False) -> None:
        while not stop():
            self.scan()
            time.sleep(every)

    def _settled(self, folder: Path) -> list[Path]:
        ready = []
        for photo in find_photos(folder):
            stat = photo.stat()
            now = (stat.st_size, stat.st_mtime_ns)
            if stat.st_size and self._seen.get(photo) == now:
                ready.append(photo)
            self._seen[photo] = now
        return ready

    def _current(self) -> dict | None:
        try:
            return json.loads((self.inbox / STATE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def _read_batch_file(self) -> None:
        for name in BATCH_FILES:
            path = self.inbox / name
            if not path.exists():
                continue
            try:
                data = json.loads(path.read_text(encoding="utf-8-sig"))
                batch = {
                    "team": str(data.get("team") or data.get("equipo") or "").strip(),
                    "category": str(data.get("category") or data.get("categoria") or "").strip(),
                    "print": bool(data.get("print", data.get("auto_imprimir", True))),
                }
                if not batch["team"]:
                    raise ValueError("it does not name the team")
            except (ValueError, AttributeError) as exc:
                if time.time() - path.stat().st_mtime < 5:
                    return  # it may still be being copied
                self._reject(path, f"{exc}")
                continue
            (self.inbox / STATE).write_text(json.dumps(batch), encoding="utf-8")
            path.unlink()
            self._told = False
            self.log(f"batch: {batch['team']} {batch['category']}".rstrip())

    def _handle(self, photo: Path, batch: dict) -> None:
        fields = {**self.fields, "team": batch["team"], "category": batch["category"]}
        name = safe_name(" - ".join(v for v in (batch["team"], batch["category"]) if v))
        originals = self.out / name / "photos"
        originals.mkdir(parents=True, exist_ok=True)
        number = 1 + max((int(p.name[1:4]) for p in originals.glob("P[0-9][0-9][0-9]_*")), default=0)
        prefix = f"P{number:03d}_{safe_name(photo.stem)}"
        self._seen.pop(photo, None)
        try:
            is_team = self.team_templates and TEAM_PHOTO.match(photo.name)
            templates = self.team_templates if is_team else self.templates
            result = run([photo], templates, fields, self.out / name, self.options, prefix)
        except Exception as exc:  # the next photos must still be handled
            self._reject(photo, f"{type(exc).__name__}: {exc}")
            return
        if result.failed:
            for pdf in result.pdfs:
                pdf.unlink()
            self._reject(photo, "\n".join(f"{t}: {note}" for _, t, _, note in result.failed))
            return
        shutil.move(photo, originals / f"P{number:03d}_{photo.name}")
        notes = "; ".join(dict.fromkeys(r[3] for r in result.rows if r[3]))
        self.log(f"{name}: {photo.name} -> P{number:03d}" + (f" ({notes})" if notes else ""))
        if self.send_to_printer and batch.get("print", True):
            for pdf in result.pdfs:
                try:
                    self.send_to_printer(pdf)
                except Exception as exc:
                    self.log(f"not printed: {pdf.name}: {exc}")

    def _reject(self, path: Path, reason: str) -> None:
        folder = self.out / "failed"
        folder.mkdir(parents=True, exist_ok=True)
        target, n = folder / path.name, 1
        while target.exists():
            target, n = folder / f"{path.stem}_{n}{path.suffix}", n + 1
        shutil.move(path, target)
        target.with_name(target.name + ".txt").write_text(reason + "\n", encoding="utf-8")
        self.log(f"failed: {path.name}: {reason}")
