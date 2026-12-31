"""Send a PDF to a printer at its real size. Nothing is printed unless asked."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path


class PrintError(RuntimeError):
    pass


def print_command(pdf: Path, printer: str, platform: str = sys.platform) -> list[str]:
    if platform == "win32":
        places = [os.environ.get(v, "") for v in ("ProgramFiles", "LOCALAPPDATA", "ProgramFiles(x86)")]
        found = shutil.which("SumatraPDF") or next(
            (str(p) for d in places if d and (p := Path(d) / "SumatraPDF" / "SumatraPDF.exe").exists()),
            None,
        )
        if not found:
            raise PrintError("printing on Windows needs SumatraPDF (free): sumatrapdfreader.org")
        return [found, "-print-to", printer, "-print-settings", "noscale", "-silent", str(pdf)]
    if not shutil.which("lp"):
        raise PrintError("printing needs CUPS (the 'lp' command)")
    return ["lp", "-d", printer, "-o", "print-scaling=none", "--", str(pdf)]


def printers(platform: str = sys.platform) -> list[str]:
    """The names of the installed printers; empty when they cannot be known."""
    if platform == "win32":
        command = ["powershell", "-NoProfile", "-Command", "Get-Printer | ForEach-Object Name"]
    else:
        command = ["lpstat", "-e"]
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        return []
    return [line.strip() for line in done.stdout.splitlines() if line.strip()]


def print_pdf(pdf: Path, printer: str) -> None:
    done = subprocess.run(print_command(pdf, printer), capture_output=True, text=True, timeout=120)
    if done.returncode:
        raise PrintError(done.stderr.strip() or f"the printer command ended with {done.returncode}")
