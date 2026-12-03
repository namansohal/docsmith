from __future__ import annotations

import datetime as dt
import io
import json

import pymupdf
from PIL import Image

from ..registry import Ctx, choice, opt, pages_opt, tool
from .common import POSITIONS, ToolError, hex_to_rgb, open_pdf, parse_pages, place, save_pdf

FONTS = [("helv", "Helvetica"), ("tiro", "Times"), ("cour", "Courier"), ("hebo", "Helvetica Bold")]
MM = 72 / 25.4


@tool("rotate", "Rotate PDF", "edit", "Turn pages the right way up.", icon="rotate", chain=True,
      options=[choice("angle", "Rotate by", [("90", "90° clockwise"), ("180", "180°"), ("270", "90° anti-clockwise")]),
               pages_opt()])
def rotate(c: Ctx):
    d = open_pdf(c.inputs[0])
    for i in parse_pages(c.opts["pages"], d.page_count):
        d[i].set_rotation((d[i].rotation + int(c.opts["angle"])) % 360)
    return [save_pdf(d, c.out(f"{c.inputs[0].stem}_rotated.pdf"))]


def _stamp(page: pymupdf.Page, text: str, pos: str, size: float, color, font: str, margin: float):
    w = pymupdf.get_text_length(text, fontname=font, fontsize=size)
    r = place(page.rect, pos, w + 2, size * 1.3, margin)
    # page.rect is in unrotated space only when rotation==0; handle rotation via derotation matrix
    page.insert_text((r.x0 + 1, r.y1 - size * 0.3), text, fontsize=size, fontname=font, color=color,
                     morph=None)


def _fill(tpl: str, n: int, total: int, fname: str) -> str:
    return (tpl.replace("{n}", str(n)).replace("{total}", str(total))
               .replace("{date}", dt.date.today().strftime("%d %b %Y")).replace("{file}", fname))


def _norm(page):
    """Write in the page's visual orientation even if it is rotated."""
    if page.rotation:
        page.remove_rotation()


@tool("page_numbers", "Add page numbers", "edit", "Number your pages, with the style and position you want.",
      icon="hash", chain=True,
      options=[choice("pos", "Position", POSITIONS),
               choice("fmt", "Format", [("{n}", "1"), ("Page {n}", "Page 1"), ("Page {n} of {total}", "Page 1 of 9"),
                                        ("{n} / {total}", "1 / 9"), ("- {n} -", "- 1 -")]),
               opt("start", "First number", "number", 1),
               pages_opt(label="Pages to number"),
               opt("size", "Font size", "number", 11, min=5, max=48),
               choice("font", "Font", FONTS), opt("color", "Color", "color", "#000000"),
               opt("margin", "Distance from edge (mm)", "number", 10, min=0)])
def page_numbers(c: Ctx):
    d = open_pdf(c.inputs[0])
    sel = parse_pages(c.opts["pages"], d.page_count)
    total = len(sel) + int(c.opts["start"]) - 1
    for k, i in enumerate(sel):
        pg = d[i]
        _norm(pg)
        txt = c.opts["fmt"].replace("{n}", str(k + int(c.opts["start"]))).replace("{total}", str(total))
        _stamp(pg, txt, c.opts["pos"], float(c.opts["size"]), hex_to_rgb(c.opts["color"]), c.opts["font"],
               float(c.opts["margin"]) * MM)
    return [save_pdf(d, c.out(f"{c.inputs[0].stem}_numbered.pdf"))]


@tool("header_footer", "Header & footer", "edit", "Add text at the top and/or bottom of pages. Supports {n}, {total}, {date}, {file}.",
      icon="header", chain=True,
      options=[opt("header", "Header text", "text", "", placeholder="e.g. {file}"),
               choice("header_align", "Header position", [("center", "Center"), ("left", "Left"), ("right", "Right")]),
               opt("footer", "Footer text", "text", "Page {n} of {total}"),
               choice("footer_align", "Footer position", [("center", "Center"), ("left", "Left"), ("right", "Right")]),
               pages_opt(), opt("size", "Font size", "number", 10, min=5, max=36),
               choice("font", "Font", FONTS), opt("color", "Color", "color", "#444444"),
               opt("margin", "Distance from edge (mm)", "number", 10, min=0)])
def header_footer(c: Ctx):
    d = open_pdf(c.inputs[0])
    sel = parse_pages(c.opts["pages"], d.page_count)
    col, size, font = hex_to_rgb(c.opts["color"]), float(c.opts["size"]), c.opts["font"]
    m = float(c.opts["margin"]) * MM
    for k, i in enumerate(sel):
        pg = d[i]
        _norm(pg)
        for key, v in (("header", "top"), ("footer", "bottom")):
            if c.opts[key].strip():
                _stamp(pg, _fill(c.opts[key], k + 1, len(sel), c.inputs[0].stem),
                       f"{v}-{c.opts[key + '_align']}", size, col, font, m)
    return [save_pdf(d, c.out(f"{c.inputs[0].stem}_hf.pdf"))]


@tool("watermark", "Add watermark", "edit", "Stamp text or an image (like a logo) over your pages.",
      icon="drop", chain=True,
      options=[choice("kind", "Watermark type", [("text", "Text"), ("image", "Image")]),
               opt("text", "Text", "text", "CONFIDENTIAL", show_if={"kind": ["text"]}),
               opt("size", "Font size", "number", 60, min=6, max=300, show_if={"kind": ["text"]}),
               opt("color", "Color", "color", "#c2703d", show_if={"kind": ["text"]}),
               choice("font", "Font", FONTS[::-1], show_if={"kind": ["text"]}),
               opt("image", "Image (PNG/JPG)", "file", accept=[".png", ".jpg", ".jpeg", ".webp"], show_if={"kind": ["image"]}),
               opt("scale", "Image width (% of page)", "number", 40, min=5, max=100, show_if={"kind": ["image"]}),
               choice("pos", "Position", [("center", "Center"), ("tile", "Tiled across page")] + POSITIONS),
               choice("angle", "Angle", [("45", "45° diagonal"), ("0", "Straight"), ("90", "Vertical")]),
               opt("opacity", "Opacity (%)", "number", 25, min=1, max=100),
               opt("under", "Put it behind the content", "checkbox", False),
               pages_opt()])
def watermark(c: Ctx):
    d = open_pdf(c.inputs[0])
    o = c.opts
    op = float(o["opacity"]) / 100
    ang = float(o["angle"])
    img_bytes = None
    if o["kind"] == "image":
        if "image" not in c.files:
            raise ToolError("Choose an image for the watermark")
        im = Image.open(c.files["image"]).convert("RGBA")
        if ang:
            im = im.rotate(ang, expand=True)
        a = im.split()[3].point(lambda v: int(v * op))
        im.putalpha(a)
        buf = io.BytesIO()
        im.save(buf, "PNG")
        img_bytes, iw, ih = buf.getvalue(), im.width, im.height

    for i in parse_pages(o["pages"], d.page_count):
        pg = d[i]
        _norm(pg)
        R = pg.rect
        if img_bytes:
            w = R.width * float(o["scale"]) / 100
            h = w * ih / iw
            boxes = _boxes(R, o["pos"], w, h)
            for b in boxes:
                pg.insert_image(b, stream=img_bytes, overlay=not o["under"])
        else:
            text, size, font = o["text"], float(o["size"]), o["font"]
            tw = pymupdf.get_text_length(text, fontname=font, fontsize=size)
            for b in _boxes(R, o["pos"], tw, size):
                center = pymupdf.Point((b.x0 + b.x1) / 2, (b.y0 + b.y1) / 2)
                start = pymupdf.Point(center.x - tw / 2, center.y + size * 0.35)
                pg.insert_text(start, text, fontsize=size, fontname=font, color=hex_to_rgb(o["color"]),
                               fill_opacity=op, stroke_opacity=op, overlay=not o["under"],
                               morph=(center, pymupdf.Matrix(ang)))
    return [save_pdf(d, c.out(f"{c.inputs[0].stem}_watermarked.pdf"))]


def _boxes(R, pos, w, h):
    if pos == "center":
        return [pymupdf.Rect(R.x0 + (R.width - w) / 2, R.y0 + (R.height - h) / 2,
                             R.x0 + (R.width + w) / 2, R.y0 + (R.height + h) / 2)]
    if pos == "tile":
        gx, gy = w * 1.6, max(h * 3, w * 0.8)
        out, y, row = [], R.y0 + 20, 0
        while y < R.y1:
            x = R.x0 - (gx / 2 if row % 2 else 0)
            while x < R.x1:
                out.append(pymupdf.Rect(x, y, x + w, y + h))
                x += gx
            y += gy
            row += 1
        return out
    return [place(R, pos, w, h, 30)]


@tool("crop", "Crop PDF", "edit", "Trim margins off pages — by amount or automatically around the content.",
      icon="crop", chain=True,
      options=[choice("mode", "Crop", [("auto", "Automatically remove white margins"), ("manual", "By amount")]),
               opt("pad", "Keep extra space around content (mm)", "number", 5, min=0, show_if={"mode": ["auto"]}),
               opt("top", "Top (mm)", "number", 10, min=0, show_if={"mode": ["manual"]}),
               opt("bottom", "Bottom (mm)", "number", 10, min=0, show_if={"mode": ["manual"]}),
               opt("left", "Left (mm)", "number", 10, min=0, show_if={"mode": ["manual"]}),
               opt("right", "Right (mm)", "number", 10, min=0, show_if={"mode": ["manual"]}),
               pages_opt()])
def crop(c: Ctx):
    d = open_pdf(c.inputs[0])
    o = c.opts
    for i in parse_pages(o["pages"], d.page_count):
        pg = d[i]
        cb = pg.cropbox  # unrotated, in mediabox coordinates
        if o["mode"] == "manual":
            r = pymupdf.Rect(o["left"] * MM, o["top"] * MM,
                             cb.width - o["right"] * MM, cb.height - o["bottom"] * MM)
        else:
            boxes = [pymupdf.Rect(b[1]) for b in pg.get_bboxlog() if not pymupdf.Rect(b[1]).is_empty]
            if not boxes:
                continue
            r = boxes[0]
            for b in boxes[1:]:
                r |= b
            if pg.rotation:  # bboxlog is in rotated (visual) space
                r = r * pg.derotation_matrix
            p = float(o["pad"]) * MM
            r = (r + (-p, -p, p, p)) & pymupdf.Rect(0, 0, cb.width, cb.height)
        if r.is_empty or r.width < 10 or r.height < 10:
            raise ToolError(f"Crop too large for page {i + 1}")
        pg.set_cropbox(r + (cb.x0, cb.y0, cb.x0, cb.y0))
    return [save_pdf(d, c.out(f"{c.inputs[0].stem}_cropped.pdf"))]


SIZES = [("a4", "A4"), ("letter", "US Letter"), ("legal", "Legal"), ("a3", "A3"), ("a5", "A5")]


@tool("resize_pages", "Resize pages", "edit", "Change every page to A4, Letter, A3… with the content scaled to fit.",
      icon="resize", chain=True,
      options=[choice("size", "New size", SIZES),
               choice("orient", "Orientation", [("auto", "Same as each page"), ("portrait", "Portrait"),
                                                ("landscape", "Landscape")]),
               opt("margin", "Margin (mm)", "number", 0, min=0)])
def resize_pages(c: Ctx):
    src = open_pdf(c.inputs[0])
    w0, h0 = pymupdf.paper_size(c.opts["size"])
    m = float(c.opts["margin"]) * MM
    out = pymupdf.open()
    for i, pg in enumerate(src):
        w, h = w0, h0
        land = pg.rect.width > pg.rect.height if c.opts["orient"] == "auto" else c.opts["orient"] == "landscape"
        if land:
            w, h = h, w
        np = out.new_page(width=w, height=h)
        np.show_pdf_page(pymupdf.Rect(m, m, w - m, h - m), src, i)
    return [save_pdf(out, c.out(f"{c.inputs[0].stem}_{c.opts['size']}.pdf"))]


@tool("n_up", "Pages per sheet", "edit", "Put 2, 4, 6 or 9 pages on one sheet to save paper when printing.",
      icon="grid", chain=True,
      options=[choice("n", "Pages per sheet", [("2", "2"), ("4", "4"), ("6", "6"), ("9", "9")]),
               choice("size", "Sheet size", SIZES), opt("border", "Draw a thin border around each page", "checkbox", True)])
def n_up(c: Ctx):
    src = open_pdf(c.inputs[0])
    n = int(c.opts["n"])
    cols, rows = {2: (2, 1), 4: (2, 2), 6: (3, 2), 9: (3, 3)}[n]
    w, h = pymupdf.paper_size(c.opts["size"])
    if n in (2, 6):
        w, h = h, w
    out = pymupdf.open()
    gap = 8
    cw, ch = (w - gap * (cols + 1)) / cols, (h - gap * (rows + 1)) / rows
    for start in range(0, src.page_count, n):
        sheet = out.new_page(width=w, height=h)
        for k in range(min(n, src.page_count - start)):
            cx, cy = k % cols, k // cols
            cell = pymupdf.Rect(gap + cx * (cw + gap), gap + cy * (ch + gap), gap + cx * (cw + gap) + cw,
                                gap + cy * (ch + gap) + ch)
            sheet.show_pdf_page(cell, src, start + k)
            if c.opts["border"]:
                sheet.draw_rect(cell, color=(0.75, 0.75, 0.75), width=0.5)
    return [save_pdf(out, c.out(f"{c.inputs[0].stem}_{n}up.pdf"))]


@tool("find_replace", "Find & replace text", "edit",
      "Change existing text in the PDF — fix a typo, a name, a date or a number.",
      icon="edit", chain=True, premium=True,
      options=[opt("find", "Find", "text", "", placeholder="old text"),
               opt("replace", "Replace with", "text", "", placeholder="new text (empty = delete)"),
               opt("match_case", "Match case", "checkbox", True),
               choice("font", "Font for new text", FONTS), opt("color", "Text color", "color", "#000000"),
               pages_opt()])
def find_replace(c: Ctx):
    o = c.opts
    if not o["find"]:
        raise ToolError("Enter the text to find")
    d = open_pdf(c.inputs[0])
    hits = 0
    for i in parse_pages(o["pages"], d.page_count):
        pg = d[i]
        rects = pg.search_for(o["find"])
        if o["match_case"]:
            rects = [r for r in rects if o["find"] in pg.get_textbox(r + (-1, -1, 1, 1)) or
                     o["find"].lower() == pg.get_textbox(r).strip().lower() and o["find"] == pg.get_textbox(r).strip()]
        sizes = []
        for r in rects:
            size = _font_size_at(pg, r)
            sizes.append((r, size))
            # shrink slightly so neighbouring letters aren't caught by the redaction
            pg.add_redact_annot(r + (1, r.height * 0.2, -1, -r.height * 0.2), fill=False)
        if rects:
            pg.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=0)
            for r, size in sizes:
                if o["replace"]:
                    tw = pymupdf.get_text_length(o["replace"], fontname=o["font"], fontsize=size)
                    if tw > r.width * 1.15:  # shrink a little so it doesn't run into the next words
                        size = max(4, size * r.width * 1.15 / tw)
                    pg.insert_text((r.x0, r.y1 - size * 0.22), o["replace"], fontsize=size,
                                   fontname=o["font"], color=hex_to_rgb(o["color"]))
            hits += len(rects)
    if not hits:
        raise ToolError(f"“{o['find']}” was not found")
    return [save_pdf(d, c.out(f"{c.inputs[0].stem}_edited.pdf"))]


def _font_size_at(pg, r) -> float:
    for b in pg.get_text("dict", clip=r)["blocks"]:
        for l in b.get("lines", []):
            for s in l["spans"]:
                return s["size"]
    return r.height * 0.8


@tool("metadata", "Edit metadata", "edit", "Change the title, author, subject and keywords stored inside the PDF.",
      icon="tag", chain=True,
      options=[opt("title", "Title", "text", ""), opt("author", "Author", "text", ""),
               opt("subject", "Subject", "text", ""), opt("keywords", "Keywords", "text", ""),
               opt("keep", "Keep existing values for empty fields", "checkbox", True)])
def metadata(c: Ctx):
    d = open_pdf(c.inputs[0])
    md = dict(d.metadata or {})
    for k in ("title", "author", "subject", "keywords"):
        if c.opts[k] or not c.opts["keep"]:
            md[k] = c.opts[k]
    md["producer"] = "DocSmith"
    d.set_metadata(md)
    return [save_pdf(d, c.out(f"{c.inputs[0].stem}.pdf"))]


@tool("flatten", "Flatten PDF", "edit",
      "Bake form fields, comments and annotations into the page so nobody can change them.",
      icon="layers", chain=True)
def flatten(c: Ctx):
    d = open_pdf(c.inputs[0])
    d.bake(annots=True, widgets=True)
    return [save_pdf(d, c.out(f"{c.inputs[0].stem}_flat.pdf"))]


@tool("fill_form", "Fill PDF form", "edit", "Fill in the form fields of a PDF form and save it.",
      icon="form", chain=True, ui="fields", premium=True, max_files=1,
      options=[opt("fields", "Field values", "json", "{}", help="Filled in by the form view."),
               opt("flatten", "Lock the answers (flatten after filling)", "checkbox", False)])
def fill_form(c: Ctx):
    d = open_pdf(c.inputs[0])
    vals = c.opts["fields"]
    if isinstance(vals, str):
        vals = json.loads(vals or "{}")
    n = 0
    for pg in d:
        for w in pg.widgets():
            if w.field_name in vals:
                v = vals[w.field_name]
                if w.field_type in (pymupdf.PDF_WIDGET_TYPE_CHECKBOX, pymupdf.PDF_WIDGET_TYPE_RADIOBUTTON):
                    w.field_value = w.on_state() if v in (True, "true", "on", "yes", 1) else "Off"
                else:
                    w.field_value = str(v)
                w.update()
                n += 1
    if not n and not any(True for p in d for _ in p.widgets()):
        raise ToolError("This PDF has no fillable form fields")
    if c.opts["flatten"]:
        d.bake(annots=False, widgets=True)
    return [save_pdf(d, c.out(f"{c.inputs[0].stem}_filled.pdf"))]


def form_fields(path) -> list[dict]:
    d = open_pdf(path)
    out, seen = [], set()
    names = {pymupdf.PDF_WIDGET_TYPE_TEXT: "text", pymupdf.PDF_WIDGET_TYPE_CHECKBOX: "checkbox",
             pymupdf.PDF_WIDGET_TYPE_RADIOBUTTON: "radio", pymupdf.PDF_WIDGET_TYPE_COMBOBOX: "select",
             pymupdf.PDF_WIDGET_TYPE_LISTBOX: "select"}
    for pg in d:
        for w in pg.widgets():
            if w.field_name in seen or w.field_type not in names:
                continue
            seen.add(w.field_name)
            out.append({"name": w.field_name, "label": w.field_label or w.field_name, "type": names[w.field_type],
                        "value": w.field_value, "choices": w.choice_values or [], "page": pg.number + 1})
    return out
