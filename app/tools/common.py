from __future__ import annotations

import re
from pathlib import Path

import pymupdf


class ToolError(Exception):
    """Raised for problems the user should see (bad password, bad page range...)."""


def open_pdf(path: Path, password: str | None = None) -> pymupdf.Document:
    try:
        doc = pymupdf.open(path)
    except Exception as e:
        raise ToolError(f"Could not open {path.name}: {e}")
    if doc.needs_pass:
        if not password or not doc.authenticate(password):
            raise ToolError(f"{path.name} is password protected. Use Unlock PDF first.")
    return doc


def parse_pages(spec: str | None, n: int) -> list[int]:
    """'1-3,5,8-' -> zero-based indices. Supports all, odd, even, last, and 'last-2'."""
    spec = (spec or "all").strip().lower().replace(" ", "")
    if spec in ("", "all", "*"):
        return list(range(n))
    if spec == "odd":
        return list(range(0, n, 2))
    if spec == "even":
        return list(range(1, n, 2))
    out: list[int] = []

    def num(tok: str) -> int:
        if tok == "last":
            return n
        m = re.fullmatch(r"last-(\d+)", tok)
        if m:
            return n - int(m.group(1))
        if not tok.isdigit():
            raise ToolError(f"Bad page number '{tok}'")
        return int(tok)

    for part in spec.split(","):
        if not part:
            continue
        if "-" in part and not part.startswith("last-"):
            a, b = part.split("-", 1)
            start = num(a) if a else 1
            end = num(b) if b else n
            step = 1 if end >= start else -1
            rng = range(start, end + step, step)
        else:
            rng = [num(part)]
        for p in rng:
            if not 1 <= p <= n:
                raise ToolError(f"Page {p} does not exist (document has {n} pages)")
            out.append(p - 1)
    if not out:
        raise ToolError("No pages selected")
    return out


def stem(p: Path) -> str:
    return p.stem


def save_pdf(doc: pymupdf.Document, path: Path, **kw) -> Path:
    doc.save(path, garbage=3, deflate=True, **kw)
    doc.close()
    return path


def hex_to_rgb(h: str) -> tuple[float, float, float]:
    h = (h or "#000000").lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


POSITIONS = [("bottom-center", "Bottom center"), ("bottom-right", "Bottom right"),
             ("bottom-left", "Bottom left"), ("top-center", "Top center"),
             ("top-right", "Top right"), ("top-left", "Top left")]


def place(rect: pymupdf.Rect, pos: str, w: float, h: float, margin: float) -> pymupdf.Rect:
    """Box of size w×h placed at pos inside rect."""
    v, hz = pos.split("-")
    x = {"left": rect.x0 + margin, "center": rect.x0 + (rect.width - w) / 2,
         "right": rect.x1 - margin - w}[hz]
    y = {"top": rect.y0 + margin, "middle": rect.y0 + (rect.height - h) / 2,
         "bottom": rect.y1 - margin - h}[v]
    return pymupdf.Rect(x, y, x + w, y + h)
