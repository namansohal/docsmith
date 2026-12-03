from __future__ import annotations

import html
import io
import subprocess
import tempfile
import urllib.request
from pathlib import Path

import pymupdf
from PIL import Image, ImageOps

from .. import externals
from ..registry import Ctx, choice, opt, tool
from .common import ToolError, save_pdf

IMAGE_EXT = [".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff"]
OFFICE_EXT = [".doc", ".docx", ".odt", ".rtf", ".ppt", ".pptx", ".odp", ".xls", ".xlsx", ".ods", ".csv"]

PAPER = {"a4": pymupdf.paper_size("a4"), "letter": pymupdf.paper_size("letter"),
         "legal": pymupdf.paper_size("legal"), "a3": pymupdf.paper_size("a3")}


def _frames(path: Path):
    im = Image.open(path)
    for i in range(getattr(im, "n_frames", 1)):
        im.seek(i)
        fr = ImageOps.exif_transpose(im.copy())
        if fr.mode not in ("RGB", "L"):
            bg = Image.new("RGB", fr.size, "white")
            fr = fr.convert("RGBA")
            bg.paste(fr, mask=fr.split()[3])
            fr = bg
        yield fr
        if path.suffix.lower() == ".gif":
            break


@tool("images_to_pdf", "Images to PDF", "to_pdf", "Turn JPG, PNG, WEBP, TIFF and other images into a PDF.",
      icon="image", multi=True, accept=IMAGE_EXT,
      options=[choice("size", "Page size", [("fit", "Same as image"), ("a4", "A4"), ("letter", "US Letter")]),
               choice("orient", "Orientation", [("auto", "Auto"), ("portrait", "Portrait"), ("landscape", "Landscape")],
                      show_if={"size": ["a4", "letter"]}),
               choice("margin", "Margin", [("0", "None"), ("20", "Small"), ("40", "Big")],
                      show_if={"size": ["a4", "letter"]}),
               opt("separate", "One PDF per image (instead of one combined PDF)", "checkbox", False)])
def images_to_pdf(c: Ctx):
    def add(doc, fr):
        buf = io.BytesIO()
        fr.save(buf, "JPEG" if fr.mode == "RGB" else "PNG", quality=92)
        w, h = fr.size
        if c.opts["size"] == "fit":
            pg = doc.new_page(width=w * 72 / 96, height=h * 72 / 96)
            pg.insert_image(pg.rect, stream=buf.getvalue())
            return
        pw, ph = PAPER[c.opts["size"]]
        o = c.opts["orient"]
        if o == "landscape" or (o == "auto" and w > h):
            pw, ph = ph, pw
        pg = doc.new_page(width=pw, height=ph)
        m = float(c.opts["margin"])
        pg.insert_image(pymupdf.Rect(m, m, pw - m, ph - m), stream=buf.getvalue(), keep_proportion=True)

    outs = []
    if c.opts["separate"]:
        for p in c.inputs:
            d = pymupdf.open()
            for fr in _frames(p):
                add(d, fr)
            outs.append(save_pdf(d, c.out(f"{p.stem}.pdf")))
        return outs
    d = pymupdf.open()
    for p in c.inputs:
        for fr in _frames(p):
            add(d, fr)
    name = f"{c.inputs[0].stem}.pdf" if len(c.inputs) == 1 else "images.pdf"
    return [save_pdf(d, c.out(name))]


def _ms_office(src: Path, dst: Path):
    import pythoncom
    import win32com.client as w
    pythoncom.CoInitialize()
    ext = src.suffix.lower()
    try:
        if ext in (".doc", ".docx", ".odt", ".rtf"):
            app = w.DispatchEx("Word.Application")
            app.Visible = False
            doc = app.Documents.Open(str(src), ReadOnly=True)
            doc.ExportAsFixedFormat(str(dst), 17)
            doc.Close(False)
        elif ext in (".ppt", ".pptx", ".odp"):
            app = w.DispatchEx("PowerPoint.Application")
            pres = app.Presentations.Open(str(src), WithWindow=False)
            pres.SaveAs(str(dst), 32)
            pres.Close()
        else:
            app = w.DispatchEx("Excel.Application")
            app.Visible = False
            app.DisplayAlerts = False
            wb = app.Workbooks.Open(str(src), ReadOnly=True)
            wb.ExportAsFixedFormat(0, str(dst))
            wb.Close(False)
        app.Quit()
    finally:
        pythoncom.CoUninitialize()


@tool("office_to_pdf", "Office to PDF", "to_pdf", "Convert Word, PowerPoint and Excel files to PDF.",
      icon="office", accept=OFFICE_EXT, requires=["office"],
      options=[choice("engine", "Use", [("auto", "Auto (LibreOffice, else MS Office)"),
                                        ("libreoffice", "LibreOffice"), ("msoffice", "Microsoft Office")])])
def office_to_pdf(c: Ctx):
    src = c.inputs[0]
    dst = c.out(f"{src.stem}.pdf")
    eng = c.opts["engine"]
    so = externals.soffice()
    if eng == "msoffice" or (eng == "auto" and not so):
        if not externals.ms_office():
            raise ToolError("Microsoft Office was not found")
        _ms_office(src.resolve(), dst.resolve())
    else:
        if not so:
            raise ToolError("LibreOffice was not found")
        with tempfile.TemporaryDirectory() as prof:
            r = subprocess.run([so, f"-env:UserInstallation={Path(prof).as_uri()}", "--headless",
                                "--convert-to", "pdf", "--outdir", str(c.outdir), str(src)],
                               capture_output=True, text=True, timeout=300)
        if not dst.exists():
            raise ToolError("LibreOffice could not convert this file. " + (r.stderr or "")[-300:])
    return [dst]


def _browser_pdf(url: str, dst: Path):
    b = externals.browser()
    args = [b, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", "--run-all-compositor-stages-before-draw",
            "--virtual-time-budget=8000", f"--print-to-pdf={dst}", url]
    subprocess.run(args, capture_output=True, timeout=120)
    if not dst.exists() or dst.stat().st_size == 0:
        raise ToolError("The browser could not print this page")


def _story_pdf(body_html: str, dst: Path, css: str = "", paper="a4"):
    story = pymupdf.Story(html=body_html, user_css=css)
    w = pymupdf.DocumentWriter(str(dst))
    mediabox = pymupdf.paper_rect(paper)
    where = mediabox + (50, 50, -50, -50)
    more = True
    while more:
        dev = w.begin_page(mediabox)
        more, _ = story.place(where)
        story.draw(dev)
        w.end_page()
    w.close()


@tool("html_to_pdf", "HTML / Web page to PDF", "to_pdf",
      "Save a web page (paste a URL) or an .html file as a PDF.",
      icon="globe", accept=[".html", ".htm"], min_files=0, max_files=1,
      options=[opt("url", "Web page URL (or upload an .html file instead)", "text", "",
                   placeholder="https://example.com")])
def html_to_pdf(c: Ctx):
    url = (c.opts.get("url") or "").strip()
    if not c.inputs and not url:
        raise ToolError("Paste a URL or upload an .html file")
    if url and not url.startswith(("http://", "https://")):
        url = "https://" + url
    target = url or c.inputs[0].resolve().as_uri()
    name = (c.inputs[0].stem if c.inputs else url.split("//", 1)[1].split("/")[0]) + ".pdf"
    dst = c.out(name)
    if externals.browser():
        _browser_pdf(target, dst.resolve())
        return [dst]
    # fallback: MuPDF's own (basic) HTML engine
    if url:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=30) as r:
            text = r.read().decode("utf-8", "replace")
    else:
        text = c.inputs[0].read_text("utf-8", "replace")
    _story_pdf(text, dst)
    return [dst]


MD_CSS = """
body{font-family:sans-serif;font-size:11pt;line-height:1.45}
h1{font-size:22pt} h2{font-size:17pt} h3{font-size:14pt}
code,pre{font-family:monospace;font-size:9.5pt;background-color:#f2f2f2}
blockquote{color:#555;margin-left:12px}
table{border-collapse:collapse} td,th{border:1px solid #999;padding:3px}
"""


def _md_to_html(md: str) -> str:
    try:
        import markdown
        return markdown.markdown(md, extensions=["tables", "fenced_code"])
    except ImportError:
        return "<pre>" + html.escape(md) + "</pre>"


@tool("text_to_pdf", "Text / Markdown to PDF", "to_pdf", "Turn .txt and .md files into clean, readable PDFs.",
      icon="text", accept=[".txt", ".md", ".markdown"],
      options=[choice("paper", "Page size", [("a4", "A4"), ("letter", "US Letter")]),
               opt("font_size", "Font size", "number", 11, min=6, max=24)])
def text_to_pdf(c: Ctx):
    src = c.inputs[0]
    raw = src.read_text("utf-8", "replace")
    if src.suffix.lower() in (".md", ".markdown"):
        body = _md_to_html(raw)
    else:
        body = "<pre style='font-family:monospace;white-space:pre-wrap'>" + html.escape(raw) + "</pre>"
    css = MD_CSS.replace("font-size:11pt", f"font-size:{int(c.opts['font_size'])}pt")
    dst = c.out(f"{src.stem}.pdf")
    _story_pdf(body, dst, css, c.opts["paper"])
    return [dst]
