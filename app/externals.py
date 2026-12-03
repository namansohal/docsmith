"""Finds optional external programs. Tools that need a missing one are shown as disabled
in the UI with a hint on how to install it."""
from __future__ import annotations

import glob
import os
import shutil
import sys
from functools import lru_cache

WIN = sys.platform == "win32"
PF = [os.environ.get("ProgramFiles", r"C:\Program Files"),
      os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")]

HINTS = {
    "office": "Install LibreOffice (free, libreoffice.org) — or have Microsoft Office installed.",
    "tesseract": "Install Tesseract OCR (github.com/UB-Mannheim/tesseract/wiki) with the default options.",
    "ghostscript": "Install Ghostscript (ghostscript.com/releases/gsdnld.html).",
    "browser": "Needs Microsoft Edge or Google Chrome (Edge comes with Windows).",
}


def _first(paths):
    for p in paths:
        if p and os.path.isfile(p):
            return p
    return None


@lru_cache
def soffice() -> str | None:
    found = shutil.which("soffice") or shutil.which("libreoffice")
    if found:
        return found
    if WIN:
        return _first([os.path.join(p, "LibreOffice", "program", "soffice.exe") for p in PF])
    return _first(["/Applications/LibreOffice.app/Contents/MacOS/soffice"])


@lru_cache
def ms_office() -> bool:
    if not WIN:
        return False
    try:
        import win32com.client  # noqa: F401
        import winreg
        winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "Word.Application")
        return True
    except Exception:
        return False


@lru_cache
def tesseract() -> str | None:
    found = shutil.which("tesseract")
    if found:
        return found
    if WIN:
        return _first([os.path.join(p, "Tesseract-OCR", "tesseract.exe") for p in PF])
    return None


@lru_cache
def tessdata() -> str | None:
    """Folder with *.traineddata files (MuPDF's built-in OCR only needs this)."""
    cands = [os.environ.get("TESSDATA_PREFIX")]
    exe = tesseract()
    if exe:
        cands.append(os.path.join(os.path.dirname(exe), "tessdata"))
    cands += glob.glob("/usr/share/tesseract-ocr/*/tessdata") + glob.glob("/usr/share/tessdata") \
        + glob.glob("/opt/homebrew/share/tessdata") + glob.glob("/usr/local/share/tessdata")
    for c in cands:
        if c and glob.glob(os.path.join(c, "*.traineddata")):
            return c
    return None


@lru_cache
def ocr_languages() -> list[str]:
    d = tessdata()
    if not d:
        return []
    langs = sorted(os.path.basename(p)[:-12] for p in glob.glob(os.path.join(d, "*.traineddata")))
    return [l for l in langs if l != "osd"]


@lru_cache
def ghostscript() -> str | None:
    for name in ("gswin64c", "gswin32c", "gs"):
        if shutil.which(name):
            return shutil.which(name)
    if WIN:
        hits = []
        for p in PF:
            hits += glob.glob(os.path.join(p, "gs", "*", "bin", "gswin64c.exe"))
        return sorted(hits)[-1] if hits else None
    return None


@lru_cache
def browser() -> str | None:
    """Chromium-based browser for pixel-perfect HTML/URL -> PDF."""
    for name in ("msedge", "chrome", "google-chrome", "chromium", "chromium-browser"):
        if shutil.which(name):
            return shutil.which(name)
    if WIN:
        rel = [r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"]
        local = os.environ.get("LOCALAPPDATA", "")
        return _first([os.path.join(p, r) for p in PF + [local] for r in rel])
    return _first(["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                   "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"])


def available() -> dict[str, bool]:
    return {
        "office": bool(soffice() or ms_office()),
        "tesseract": bool(tessdata()),
        "ghostscript": bool(ghostscript()),
        "browser": bool(browser()),
    }
