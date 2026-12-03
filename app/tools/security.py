from __future__ import annotations

import base64
import datetime as dt
import difflib
import re

import pymupdf

from ..registry import Ctx, choice, opt, pages_opt, tool
from .common import POSITIONS, ToolError, open_pdf, parse_pages, place, save_pdf

MM = 72 / 25.4


@tool("protect", "Protect PDF", "security", "Lock a PDF with a password (AES-256) and choose what others can do.",
      icon="lock", chain=True,
      options=[opt("password", "Password to open", "password", ""),
               opt("owner", "Owner password (optional, for changing permissions)", "password", ""),
               opt("print", "Allow printing", "checkbox", True),
               opt("copy", "Allow copying text", "checkbox", True),
               opt("modify", "Allow editing", "checkbox", False),
               opt("annotate", "Allow comments & form filling", "checkbox", True)])
def protect(c: Ctx):
    o = c.opts
    if not o["password"] and not o["owner"]:
        raise ToolError("Enter a password")
    d = open_pdf(c.inputs[0])
    perm = 0
    for key, flag in (("print", pymupdf.PDF_PERM_PRINT | pymupdf.PDF_PERM_PRINT_HQ),
                      ("copy", pymupdf.PDF_PERM_COPY | pymupdf.PDF_PERM_ACCESSIBILITY),
                      ("modify", pymupdf.PDF_PERM_MODIFY | pymupdf.PDF_PERM_ASSEMBLE),
                      ("annotate", pymupdf.PDF_PERM_ANNOTATE | pymupdf.PDF_PERM_FORM)):
        if o[key]:
            perm |= flag
    return [save_pdf(d, c.out(f"{c.inputs[0].stem}_protected.pdf"), encryption=pymupdf.PDF_ENCRYPT_AES_256,
                     user_pw=o["password"], owner_pw=o["owner"] or o["password"], permissions=perm)]


@tool("unlock", "Unlock PDF", "security", "Remove the password and restrictions from a PDF you have the password for.",
      icon="unlock", chain=True,
      options=[opt("password", "Current password (leave empty if it only has restrictions)", "password", "")])
def unlock(c: Ctx):
    d = pymupdf.open(c.inputs[0])
    if d.needs_pass and not d.authenticate(c.opts["password"] or ""):
        raise ToolError("Wrong password")
    return [save_pdf(d, c.out(f"{c.inputs[0].stem}_unlocked.pdf"), encryption=pymupdf.PDF_ENCRYPT_NONE)]


PRESETS = {
    "emails": r"[\w.+-]+@[\w-]+\.[\w.-]+",
    "phones": r"(?:\+?\d{1,3}[\s-]?)?(?:\(?\d{2,5}\)?[\s-]?)?\d{3,5}[\s-]?\d{4,5}",
    "numbers": r"\b\d[\d\s-]{6,}\d\b",
    "urls": r"https?://\S+|www\.\S+",
    "dates": r"\b\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}\b",
}


@tool("redact", "Redact PDF", "security", "Permanently black out sensitive text — it is truly removed, not just covered.",
      icon="redact", chain=True, premium=True,
      options=[opt("terms", "Words or phrases to remove (one per line)", "textarea", ""),
               opt("emails", "All email addresses", "checkbox", False),
               opt("phones", "All phone numbers", "checkbox", False),
               opt("numbers", "All long numbers (IDs, account, Aadhaar…)", "checkbox", False),
               opt("urls", "All links / URLs", "checkbox", False),
               opt("dates", "All dates", "checkbox", False),
               opt("regex", "Custom pattern (regex, optional)", "text", ""),
               choice("fill", "Box color", [("0,0,0", "Black"), ("1,1,1", "White")]),
               opt("scrub", "Also remove hidden metadata", "checkbox", True), pages_opt()])
def redact(c: Ctx):
    o = c.opts
    terms = [t.strip() for t in (o["terms"] or "").splitlines() if t.strip()]
    pats = [PRESETS[k] for k in PRESETS if o.get(k)]
    if o["regex"]:
        try:
            re.compile(o["regex"])
        except re.error as e:
            raise ToolError(f"Bad pattern: {e}")
        pats.append(o["regex"])
    if not terms and not pats:
        raise ToolError("Enter words to redact or tick at least one option")
    fill = tuple(float(x) for x in o["fill"].split(","))
    d = open_pdf(c.inputs[0])
    hits = 0
    for i in parse_pages(o["pages"], d.page_count):
        pg = d[i]
        found = set(terms)
        text = pg.get_text()
        for p in pats:
            found |= {m.group(0).strip() for m in re.finditer(p, text) if m.group(0).strip()}
        for t in found:
            for r in pg.search_for(t):
                pg.add_redact_annot(r, fill=fill)
                hits += 1
        pg.apply_redactions()
    if not hits:
        raise ToolError("Nothing matching was found")
    if o["scrub"]:
        d.scrub(metadata=True, xml_metadata=True, attached_files=False, embedded_files=False,
                hidden_text=True, javascript=True, redactions=False, remove_links=False, reset_fields=False,
                reset_responses=False, thumbnails=True)
    return [save_pdf(d, c.out(f"{c.inputs[0].stem}_redacted.pdf"))]


@tool("sign", "Sign PDF", "security", "Draw, type or upload your signature and place it on the page.",
      icon="sign", chain=True,
      options=[choice("kind", "Signature", [("draw", "Draw it"), ("type", "Type my name"), ("upload", "Upload an image")]),
               opt("drawn", "Draw your signature", "signature", "", show_if={"kind": ["draw"]}),
               opt("name", "Your name", "text", "", show_if={"kind": ["type"]}),
               opt("image", "Signature image (transparent PNG works best)", "file", accept=[".png", ".jpg", ".jpeg"],
                   show_if={"kind": ["upload"]}),
               opt("pages", "Pages to sign", "text", "last", help="e.g. last  ·  1  ·  all"),
               choice("pos", "Position", [("bottom-right", "Bottom right")] + [p for p in POSITIONS if p[0] != "bottom-right"]),
               opt("width", "Signature width (mm)", "number", 45, min=10, max=150),
               opt("date", "Add today's date under it", "checkbox", True),
               opt("color", "Ink color (typed signature)", "color", "#1a3a8f", show_if={"kind": ["type"]})])
def sign(c: Ctx):
    o = c.opts
    img = None
    if o["kind"] == "draw":
        if not o["drawn"]:
            raise ToolError("Draw your signature first")
        img = base64.b64decode(o["drawn"].split(",", 1)[1])
    elif o["kind"] == "upload":
        if "image" not in c.files:
            raise ToolError("Upload your signature image")
        img = c.files["image"].read_bytes()
    elif not o["name"].strip():
        raise ToolError("Type your name")
    d = open_pdf(c.inputs[0])
    w = float(o["width"]) * MM
    for i in parse_pages(o["pages"], d.page_count):
        pg = d[i]
        if pg.rotation:
            pg.remove_rotation()
        if img:
            pix = pymupdf.Pixmap(img)
            h = w * pix.height / pix.width
            box = place(pg.rect, o["pos"], w, h + (12 if o["date"] else 0), 30)
            pg.insert_image(pymupdf.Rect(box.x0, box.y0, box.x1, box.y0 + h), stream=img)
        else:
            from .common import hex_to_rgb
            size = w / max(4, len(o["name"])) * 1.9
            h = size * 1.3
            box = place(pg.rect, o["pos"], w, h + (12 if o["date"] else 0), 30)
            pg.insert_text((box.x0, box.y0 + size), o["name"], fontsize=size, fontname="tiit",
                           color=hex_to_rgb(o["color"]))
            pg.draw_line((box.x0, box.y0 + h), (box.x1, box.y0 + h), color=(0.5, 0.5, 0.5), width=0.5)
        if o["date"]:
            pg.insert_text((box.x0, box.y1 - 2), dt.date.today().strftime("%d %b %Y"), fontsize=8,
                           color=(0.35, 0.35, 0.35))
    return [save_pdf(d, c.out(f"{c.inputs[0].stem}_signed.pdf"))]


@tool("compare", "Compare PDF", "security",
      "Spot every difference between two versions. Removed text is red on the left, added text green on the right.",
      icon="compare", multi=True, min_files=2, max_files=2, premium=True)
def compare(c: Ctx):
    a, b = open_pdf(c.inputs[0]), open_pdf(c.inputs[1])

    def words(doc):
        return [(pno, pymupdf.Rect(w[:4]), w[4]) for pno in range(doc.page_count)
                for w in doc[pno].get_text("words", sort=True)]

    wa, wb = words(a), words(b)
    sm = difflib.SequenceMatcher(None, [w[2] for w in wa], [w[2] for w in wb], autojunk=False)
    removed = added = 0
    pa, pb = list(a), list(b)  # keep page objects alive while annotating
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag in ("delete", "replace"):
            for pno, r, _ in wa[i1:i2]:
                h = pa[pno].add_highlight_annot(r)
                h.set_colors(stroke=(1, 0.55, 0.55))
                h.update()
                removed += 1
        if tag in ("insert", "replace"):
            for pno, r, _ in wb[j1:j2]:
                h = pb[pno].add_highlight_annot(r)
                h.set_colors(stroke=(0.5, 0.9, 0.5))
                h.update()
                added += 1
    a.bake(annots=True, widgets=False)  # show_pdf_page ignores annotations, so burn them in
    b.bake(annots=True, widgets=False)
    a_bytes, b_bytes = a.tobytes(), b.tobytes()
    a, b = pymupdf.open("pdf", a_bytes), pymupdf.open("pdf", b_bytes)
    out = pymupdf.open()
    gap, head = 20, 34
    cover = out.new_page(width=842, height=595)
    cover.insert_text((40, 80), "DocSmith comparison report", fontsize=24, fontname="hebo")
    cover.insert_text((40, 120), f"Left:  {c.inputs[0].name}   ({a.page_count} pages)", fontsize=12)
    cover.insert_text((40, 140), f"Right: {c.inputs[1].name}   ({b.page_count} pages)", fontsize=12)
    cover.insert_text((40, 180), f"Words removed: {removed}", fontsize=13, color=(0.8, 0.1, 0.1))
    cover.insert_text((40, 200), f"Words added:   {added}", fontsize=13, color=(0.1, 0.55, 0.1))
    if not removed and not added:
        cover.insert_text((40, 240), "The text of both documents is identical.", fontsize=13)
    for k in range(max(a.page_count, b.page_count)):
        ra = a[k].rect if k < a.page_count else b[k].rect
        rb = b[k].rect if k < b.page_count else ra
        H = max(ra.height, rb.height) + head
        pg = out.new_page(width=ra.width + rb.width + gap * 3, height=H + gap)
        pg.insert_text((gap, 22), f"Page {k + 1} — original", fontsize=10, color=(0.6, 0.1, 0.1))
        pg.insert_text((ra.width + gap * 2, 22), f"Page {k + 1} — new", fontsize=10, color=(0.1, 0.5, 0.1))
        if k < a.page_count:
            r = pymupdf.Rect(gap, head, gap + ra.width, head + ra.height)
            pg.show_pdf_page(r, a, k)
            pg.draw_rect(r, color=(0.8, 0.8, 0.8), width=0.5)
        if k < b.page_count:
            r = pymupdf.Rect(ra.width + gap * 2, head, ra.width + gap * 2 + rb.width, head + rb.height)
            pg.show_pdf_page(r, b, k)
            pg.draw_rect(r, color=(0.8, 0.8, 0.8), width=0.5)
    return [save_pdf(out, c.out("comparison.pdf"))]


@tool("sanitize", "Remove hidden data", "security",
      "Strip metadata, hidden text, JavaScript, attachments and other things that could leak information.",
      icon="shield", chain=True,
      options=[opt("metadata", "Metadata (author, software, dates)", "checkbox", True),
               opt("javascript", "JavaScript", "checkbox", True),
               opt("files", "Attached / embedded files", "checkbox", True),
               opt("links", "Links", "checkbox", False),
               opt("hidden", "Hidden text", "checkbox", True)])
def sanitize(c: Ctx):
    o = c.opts
    d = open_pdf(c.inputs[0])
    d.scrub(metadata=o["metadata"], xml_metadata=o["metadata"], javascript=o["javascript"],
            attached_files=o["files"], embedded_files=o["files"], remove_links=o["links"],
            hidden_text=o["hidden"], redactions=False, reset_fields=False, reset_responses=False, thumbnails=True)
    return [save_pdf(d, c.out(f"{c.inputs[0].stem}_clean.pdf"))]
