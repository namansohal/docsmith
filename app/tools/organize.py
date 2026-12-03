from __future__ import annotations

import pymupdf

from ..registry import Ctx, choice, opt, pages_opt, tool
from .common import ToolError, open_pdf, parse_pages, save_pdf


@tool("merge", "Merge PDF", "organize", "Combine several PDFs into one, in the order you choose.",
      icon="merge", multi=True, min_files=2,
      options=[opt("bookmarks", "Add a bookmark for each file", "checkbox", True)])
def merge(c: Ctx):
    out = pymupdf.open()
    toc = []
    for p in c.inputs:
        src = open_pdf(p)
        if c.opts["bookmarks"]:
            toc.append([1, p.stem, out.page_count + 1])
            toc += [[lvl + 1, t, pg + out.page_count] for lvl, t, pg in src.get_toc()]
        out.insert_pdf(src)
        src.close()
    if toc:
        out.set_toc(toc)
    return [save_pdf(out, c.out("merged.pdf"))]


@tool("split", "Split PDF", "organize", "Break a PDF into several files by ranges, every N pages, or one file per page.",
      icon="split",
      options=[choice("mode", "Split by", [("ranges", "Custom ranges"), ("every", "Every N pages"),
                                           ("each", "One file per page"), ("size", "Roughly equal parts")]),
               opt("ranges", "Ranges (one file per group)", "text", "1-3; 4-6",
                   help="Separate files with ;   e.g.  1-3; 4; 5-last", show_if={"mode": ["ranges"]}),
               opt("n", "Pages per file", "number", 2, min=1, show_if={"mode": ["every"]}),
               opt("parts", "Number of parts", "number", 2, min=2, show_if={"mode": ["size"]})])
def split(c: Ctx):
    src = open_pdf(c.inputs[0])
    n = src.page_count
    mode = c.opts["mode"]
    if mode == "ranges":
        groups = [parse_pages(g, n) for g in c.opts["ranges"].split(";") if g.strip()]
    elif mode == "every":
        k = max(1, int(c.opts["n"]))
        groups = [list(range(i, min(i + k, n))) for i in range(0, n, k)]
    elif mode == "size":
        parts = max(1, min(int(c.opts["parts"]), n))
        bounds = [round(i * n / parts) for i in range(parts + 1)]
        groups = [list(range(bounds[i], bounds[i + 1])) for i in range(parts)]
    else:
        groups = [[i] for i in range(n)]
    outs = []
    base = c.inputs[0].stem
    for gi, g in enumerate(groups, 1):
        d = pymupdf.open()
        for i in g:
            d.insert_pdf(src, from_page=i, to_page=i)
        label = f"p{g[0] + 1}" if len(g) == 1 else f"p{g[0] + 1}-{g[-1] + 1}"
        outs.append(save_pdf(d, c.out(f"{base}_{gi:02d}_{label}.pdf")))
    return outs


@tool("remove_pages", "Remove pages", "organize", "Delete the pages you don't need.",
      icon="trash", chain=True, options=[pages_opt(default="1", label="Pages to remove")])
def remove_pages(c: Ctx):
    d = open_pdf(c.inputs[0])
    drop = set(parse_pages(c.opts["pages"], d.page_count))
    if len(drop) >= d.page_count:
        raise ToolError("That would remove every page")
    d.delete_pages(sorted(drop))
    return [save_pdf(d, c.out(f"{c.inputs[0].stem}_removed.pdf"))]


@tool("extract_pages", "Extract pages", "organize", "Pull selected pages out into a new PDF.",
      icon="extract", chain=True, options=[pages_opt(default="1-2", label="Pages to keep")])
def extract_pages(c: Ctx):
    d = open_pdf(c.inputs[0])
    keep = parse_pages(c.opts["pages"], d.page_count)
    d.select(keep)
    return [save_pdf(d, c.out(f"{c.inputs[0].stem}_extract.pdf"))]


@tool("organize", "Organize PDF", "organize", "See every page, then drag to reorder, rotate or delete pages visually.",
      icon="grid", chain=True, ui="organizer", max_files=1,
      options=[opt("order", "Page order", "text", "", hidden=True,
                   help="Filled in by the page view. Format: 3,1:90,2  (page:rotation). Empty = unchanged.")])
def organize(c: Ctx):
    d = open_pdf(c.inputs[0])
    spec = (c.opts["order"] or "").strip()
    if spec:
        order, rots = [], []
        for tok in spec.split(","):
            tok = tok.strip()
            if not tok:
                continue
            pg, _, rot = tok.partition(":")
            i = int(pg) - 1
            if not 0 <= i < d.page_count:
                raise ToolError(f"Page {pg} does not exist")
            order.append(i)
            rots.append(int(rot or 0))
        out = pymupdf.open()
        for i, r in zip(order, rots):
            out.insert_pdf(d, from_page=i, to_page=i)
            pg = out[-1]
            pg.set_rotation((pg.rotation + r) % 360)
        d.close()
        d = out
    return [save_pdf(d, c.out(f"{c.inputs[0].stem}_organized.pdf"))]


@tool("reverse", "Reverse pages", "organize", "Flip the page order, last page first.",
      icon="reverse", chain=True)
def reverse(c: Ctx):
    d = open_pdf(c.inputs[0])
    d.select(list(range(d.page_count - 1, -1, -1)))
    return [save_pdf(d, c.out(f"{c.inputs[0].stem}_reversed.pdf"))]


@tool("insert_blank", "Insert blank pages", "organize", "Add empty pages after the pages you pick.",
      icon="plus", chain=True,
      options=[pages_opt(default="1", label="Insert after page(s)"),
               opt("count", "Blank pages each time", "number", 1, min=1),
               opt("start", "Also add at the very start", "checkbox", False)])
def insert_blank(c: Ctx):
    d = open_pdf(c.inputs[0])
    after = sorted(set(parse_pages(c.opts["pages"], d.page_count)), reverse=True)
    k = int(c.opts["count"])
    for i in after:
        r = d[i].rect
        for _ in range(k):
            d.new_page(i + 1, width=r.width, height=r.height)
    if c.opts["start"]:
        r = d[0].rect
        for _ in range(k):
            d.new_page(0, width=r.width, height=r.height)
    return [save_pdf(d, c.out(f"{c.inputs[0].stem}_blank.pdf"))]


@tool("alternate_mix", "Alternate & mix", "organize",
      "Interleave pages of two PDFs (A1, B1, A2, B2…). Perfect for front/back scans.",
      icon="shuffle", multi=True, min_files=2, max_files=2, premium=True,
      options=[opt("reverse_b", "Reverse the second file (back sides scanned in reverse)", "checkbox", True)])
def alternate_mix(c: Ctx):
    a, b = open_pdf(c.inputs[0]), open_pdf(c.inputs[1])
    bi = list(range(b.page_count))
    if c.opts["reverse_b"]:
        bi.reverse()
    out = pymupdf.open()
    for k in range(max(a.page_count, len(bi))):
        if k < a.page_count:
            out.insert_pdf(a, from_page=k, to_page=k)
        if k < len(bi):
            out.insert_pdf(b, from_page=bi[k], to_page=bi[k])
    return [save_pdf(out, c.out("mixed.pdf"))]
