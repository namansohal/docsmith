from __future__ import annotations

import subprocess

import pymupdf

from .. import externals
from ..registry import Ctx, choice, opt, pages_opt, tool
from .common import ToolError, open_pdf, parse_pages


@tool("pdf_to_images", "PDF to JPG / PNG", "from_pdf", "Turn each page into an image.",
      icon="image",
      options=[choice("fmt", "Format", [("jpg", "JPG"), ("png", "PNG"), ("webp", "WEBP")]),
               choice("dpi", "Quality", [("150", "Normal (150 dpi)"), ("72", "Small (72 dpi)"),
                                        ("300", "High (300 dpi)"), ("600", "Print (600 dpi)")]),
               pages_opt()])
def pdf_to_images(c: Ctx):
    d = open_pdf(c.inputs[0])
    fmt, dpi = c.opts["fmt"], int(c.opts["dpi"])
    outs = []
    for i in parse_pages(c.opts["pages"], d.page_count):
        pix = d[i].get_pixmap(dpi=dpi, alpha=False)
        p = c.out(f"{c.inputs[0].stem}_page{i + 1:03d}.{fmt}")
        if fmt == "webp":
            pix.pil_save(p, format="WEBP", quality=85)
        elif fmt == "jpg":
            pix.save(p, jpg_quality=90)
        else:
            pix.save(p)
        outs.append(p)
    return outs


@tool("extract_images", "Extract images", "from_pdf", "Save every picture embedded in the PDF at its original quality.",
      icon="photos",
      options=[opt("min_px", "Ignore images smaller than (px)", "number", 50, min=0)])
def extract_images(c: Ctx):
    d = open_pdf(c.inputs[0])
    seen, outs = set(), []
    for pno in range(d.page_count):
        for img in d.get_page_images(pno):
            xref = img[0]
            if xref in seen:
                continue
            seen.add(xref)
            info = d.extract_image(xref)
            if not info or min(info["width"], info["height"]) < int(c.opts["min_px"]):
                continue
            p = c.out(f"{c.inputs[0].stem}_p{pno + 1}_img{len(outs) + 1}.{info['ext']}")
            p.write_bytes(info["image"])
            outs.append(p)
    if not outs:
        raise ToolError("No images found in this PDF")
    return outs


@tool("pdf_to_word", "PDF to Word", "from_pdf", "Convert a PDF into an editable Word (.docx) file.",
      icon="word", options=[pages_opt()])
def pdf_to_word(c: Ctx):
    from pdf2docx import Converter
    d = open_pdf(c.inputs[0])
    pages = parse_pages(c.opts["pages"], d.page_count)
    d.close()
    dst = c.out(f"{c.inputs[0].stem}.docx")
    cv = Converter(str(c.inputs[0]))
    try:
        cv.convert(str(dst), pages=pages)
    finally:
        cv.close()
    return [dst]


@tool("pdf_to_excel", "PDF to Excel", "from_pdf", "Pull tables out of a PDF into an Excel sheet.",
      icon="excel",
      options=[pages_opt(), choice("layout", "Put tables", [("sheets", "One sheet per table"), ("one", "All on one sheet")]),
               opt("text_fallback", "If no tables are found, export the text lines instead", "checkbox", True)])
def pdf_to_excel(c: Ctx):
    from openpyxl import Workbook
    from openpyxl.styles import Font
    d = open_pdf(c.inputs[0])
    wb = Workbook()
    wb.remove(wb.active)
    one = None
    row_ptr = 1
    found = 0
    for i in parse_pages(c.opts["pages"], d.page_count):
        for t in d[i].find_tables().tables:
            rows = t.extract()
            if not rows:
                continue
            found += 1
            if c.opts["layout"] == "sheets":
                ws = wb.create_sheet(f"P{i + 1} T{found}"[:31])
                start = 1
            else:
                one = one or wb.create_sheet("Tables")
                ws = one
                ws.cell(row_ptr, 1, f"Page {i + 1} — table {found}").font = Font(bold=True)
                start = row_ptr + 1
            for r, row in enumerate(rows):
                for col, val in enumerate(row, 1):
                    v = (val or "").replace("\n", " ").strip()
                    cell = ws.cell(start + r, col, _num(v))
                    if r == 0:
                        cell.font = Font(bold=True)
            row_ptr = start + len(rows) + 1
    if not found:
        if not c.opts["text_fallback"]:
            raise ToolError("No tables were found in this PDF")
        ws = wb.create_sheet("Text")
        r = 1
        for i in parse_pages(c.opts["pages"], d.page_count):
            for line in d[i].get_text().splitlines():
                if line.strip():
                    ws.cell(r, 1, i + 1)
                    ws.cell(r, 2, line.strip())
                    r += 1
    for ws in wb.worksheets:
        for col in ws.columns:
            width = max((len(str(x.value)) for x in col if x.value is not None), default=8)
            ws.column_dimensions[col[0].column_letter].width = min(60, max(8, width + 2))
    dst = c.out(f"{c.inputs[0].stem}.xlsx")
    wb.save(dst)
    return [dst]


def _num(v: str):
    s = v.replace(",", "")
    try:
        return int(s) if s.lstrip("-").isdigit() else float(s)
    except ValueError:
        return v


@tool("pdf_to_pptx", "PDF to PowerPoint", "from_pdf", "Turn each page into a slide (great for presenting PDFs).",
      icon="slides",
      options=[choice("dpi", "Quality", [("200", "Normal"), ("300", "High"), ("120", "Small file")]), pages_opt()])
def pdf_to_pptx(c: Ctx):
    import io

    from pptx import Presentation
    from pptx.util import Emu
    d = open_pdf(c.inputs[0])
    pages = parse_pages(c.opts["pages"], d.page_count)
    first = d[pages[0]].rect
    prs = Presentation()
    prs.slide_width = Emu(int(first.width * 12700))
    prs.slide_height = Emu(int(first.height * 12700))
    blank = prs.slide_layouts[6]
    for i in pages:
        pix = d[i].get_pixmap(dpi=int(c.opts["dpi"]), alpha=False)
        s = prs.slides.add_slide(blank)
        s.shapes.add_picture(io.BytesIO(pix.tobytes("png")), 0, 0, prs.slide_width, prs.slide_height)
        notes = d[i].get_text().strip()
        if notes:
            s.notes_slide.notes_text_frame.text = notes[:5000]
    dst = c.out(f"{c.inputs[0].stem}.pptx")
    prs.save(dst)
    return [dst]


@tool("pdf_to_text", "PDF to Text", "from_pdf", "Get all the text out as a plain .txt file.",
      icon="text",
      options=[pages_opt(), opt("page_marks", "Mark where each page starts", "checkbox", True),
               opt("layout", "Keep the visual layout (columns, spacing)", "checkbox", False)])
def pdf_to_text(c: Ctx):
    d = open_pdf(c.inputs[0])
    parts = []
    for i in parse_pages(c.opts["pages"], d.page_count):
        txt = d[i].get_text("text", sort=True) if not c.opts["layout"] else _layout_text(d[i])
        parts.append((f"\n===== Page {i + 1} =====\n" if c.opts["page_marks"] else "\n") + txt)
    dst = c.out(f"{c.inputs[0].stem}.txt")
    dst.write_text("".join(parts).strip() + "\n", encoding="utf-8")
    return [dst]


def _layout_text(page) -> str:
    rows = {}
    for x0, y0, x1, y1, w, *_ in page.get_text("words", sort=True):
        rows.setdefault(round(y1 / 3), []).append((x0, w))
    lines = []
    for k in sorted(rows):
        line = ""
        for x, w in sorted(rows[k]):
            col = int(x / 5)
            line = line.ljust(col) + (" " if line and len(line) >= col else "") + w
        lines.append(line.rstrip())
    return "\n".join(lines)


@tool("pdf_to_markdown", "PDF to Markdown", "from_pdf",
      "Convert to Markdown with headings, lists and tables — ideal for notes or feeding into AI tools.",
      icon="markdown", options=[pages_opt()])
def pdf_to_markdown(c: Ctx):
    import pymupdf4llm
    d = open_pdf(c.inputs[0])
    md = pymupdf4llm.to_markdown(d, pages=parse_pages(c.opts["pages"], d.page_count), show_progress=False)
    dst = c.out(f"{c.inputs[0].stem}.md")
    dst.write_text(md, encoding="utf-8")
    return [dst]


@tool("pdf_to_html", "PDF to HTML", "from_pdf", "Make a single web page out of the PDF (text and images kept in place).",
      icon="globe", options=[pages_opt()])
def pdf_to_html(c: Ctx):
    d = open_pdf(c.inputs[0])
    body = "\n".join(f'<div class="page">{d[i].get_text("html")}</div>'
                     for i in parse_pages(c.opts["pages"], d.page_count))
    html = ("<!DOCTYPE html><html><head><meta charset='utf-8'><title>" + c.inputs[0].stem +
            "</title><style>body{background:#888;margin:0;padding:20px}"
            ".page{background:#fff;margin:0 auto 20px;box-shadow:0 2px 8px #0005;width:fit-content}</style>"
            "</head><body>" + body + "</body></html>")
    dst = c.out(f"{c.inputs[0].stem}.html")
    dst.write_text(html, encoding="utf-8")
    return [dst]


@tool("pdf_to_pdfa", "PDF to PDF/A", "from_pdf", "Convert to PDF/A, the archive format many offices and portals require.",
      icon="archive", chain=True, requires=["ghostscript"], premium=True,
      options=[choice("level", "PDF/A version", [("2", "PDF/A-2b (recommended)"), ("1", "PDF/A-1b"), ("3", "PDF/A-3b")])])
def pdf_to_pdfa(c: Ctx):
    dst = c.out(f"{c.inputs[0].stem}_pdfa.pdf")
    r = subprocess.run([externals.ghostscript(), f"-dPDFA={c.opts['level']}", "-dBATCH", "-dNOPAUSE", "-dNOOUTERSAVE",
                        "-sColorConversionStrategy=RGB", "-dPDFACompatibilityPolicy=1", "-sDEVICE=pdfwrite",
                        f"-sOutputFile={dst}", str(c.inputs[0])], capture_output=True, text=True, timeout=600)
    if not dst.exists():
        raise ToolError("Ghostscript failed: " + (r.stderr or r.stdout)[-300:])
    return [dst]
