from __future__ import annotations

import pymupdf

from .. import externals
from ..registry import Ctx, choice, opt, tool
from .common import open_pdf, save_pdf

LEVELS = {  # dpi_threshold, dpi_target, jpeg quality
    "low": (200, 150, 82),
    "recommended": (150, 110, 68),
    "extreme": (96, 72, 45),
}


@tool("compress", "Compress PDF", "optimize", "Make the file smaller while keeping it readable.",
      icon="compress", chain=True,
      options=[choice("level", "Compression", [("recommended", "Recommended — good quality, small"),
                                               ("low", "Light — best quality"),
                                               ("extreme", "Extreme — smallest, lower quality")]),
               opt("grayscale", "Convert images to grayscale", "checkbox", False)])
def compress(c: Ctx):
    d = open_pdf(c.inputs[0])
    thr, tgt, q = LEVELS[c.opts["level"]]
    try:
        d.rewrite_images(dpi_threshold=thr, dpi_target=tgt, quality=q,
                         lossy=True, lossless=True, bitonal=True, color=True, gray=True,
                         set_to_gray=bool(c.opts["grayscale"]))
    except Exception:
        pass  # some PDFs have images MuPDF can't recode; still do the structural cleanup
    d.subset_fonts()
    out = c.out(f"{c.inputs[0].stem}_compressed.pdf")
    d.save(out, garbage=4, deflate=True, deflate_images=True, deflate_fonts=True,
           clean=True, use_objstms=1)
    d.close()
    return [out]


@tool("repair", "Repair PDF", "optimize", "Fix a damaged or corrupted PDF so it opens again.",
      icon="wrench", chain=True)
def repair(c: Ctx):
    d = pymupdf.open(c.inputs[0])  # MuPDF repairs broken xref tables on open
    out = c.out(f"{c.inputs[0].stem}_repaired.pdf")
    d.save(out, garbage=4, deflate=True, clean=True)
    d.close()
    return [out]


_langs = externals.ocr_languages() or ["eng"]


@tool("ocr", "OCR PDF", "optimize", "Make scanned PDFs searchable — you can select and copy the text afterwards.",
      icon="scan", chain=True, requires=["tesseract"], premium=True,
      options=[choice("lang", "Language", [(l, l) for l in _langs],
                      default="eng" if "eng" in _langs else _langs[0],
                      help="Add more languages by installing Tesseract language packs. Use eng+hin for both."),
               opt("lang_extra", "Extra languages (optional)", "text", "", help="e.g. hin  or  hin+fra"),
               choice("dpi", "Scan quality", [("300", "High (300 dpi)"), ("200", "Fast (200 dpi)"),
                                             ("400", "Very high (400 dpi)")]),
               opt("skip_text", "Skip pages that already have text", "checkbox", True)])
def ocr(c: Ctx):
    src = open_pdf(c.inputs[0])
    lang = c.opts["lang"] + (("+" + c.opts["lang_extra"].strip("+ ")) if c.opts.get("lang_extra") else "")
    dpi = int(c.opts["dpi"])
    tess = externals.tessdata()
    out = pymupdf.open()
    for i, page in enumerate(src):
        if c.opts["skip_text"] and page.get_text().strip():
            out.insert_pdf(src, from_page=i, to_page=i)
            continue
        pix = page.get_pixmap(dpi=dpi)
        one = pymupdf.open("pdf", pix.pdfocr_tobytes(language=lang, tessdata=tess))
        # keep the original page size
        np = out.new_page(width=page.rect.width, height=page.rect.height)
        np.show_pdf_page(np.rect, one, 0)
        one.close()
    return [save_pdf(out, c.out(f"{c.inputs[0].stem}_ocr.pdf"))]
