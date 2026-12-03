"""Runs every tool once on generated sample files.  python tests/smoke_test.py"""
import io
import json
import sys
from pathlib import Path

import pymupdf
from fastapi.testclient import TestClient
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.main import app  # noqa: E402

S = Path(__file__).parent / "_samples"
S.mkdir(exist_ok=True)


def make_samples():
    d = pymupdf.open()
    for i in range(1, 6):
        p = d.new_page()
        p.insert_text((72, 90), f"Chapter {i}: Sample heading", fontsize=20)
        p.insert_text((72, 130), f"Contact naman@example.com or +91 98765 43210. Invoice 2024-11-05.", fontsize=11)
        p.insert_text((72, 150), f"The quick brown fox jumps over the lazy dog on page {i}.", fontsize=11)
        y = 200
        for r in range(4):  # simple table
            for col in range(3):
                rect = pymupdf.Rect(72 + col * 120, y + r * 22, 192 + col * 120, y + (r + 1) * 22)
                p.draw_rect(rect, color=(0, 0, 0), width=0.7)
                p.insert_text((rect.x0 + 4, rect.y1 - 6), ["Item", "Qty", "Price"][col] if r == 0 else f"{r * (col + 1) * 7}", fontsize=10)
        im = Image.new("RGB", (400, 260), (194, 112, 61))
        b = io.BytesIO(); im.save(b, "JPEG"); p.insert_image(pymupdf.Rect(72, 330, 272, 460), stream=b.getvalue())
    d.save(S / "doc.pdf")
    d2 = pymupdf.open(S / "doc.pdf")
    pg = d2[1]
    for r in pg.search_for("quick brown"):
        pg.add_redact_annot(r, text="slow red", fill=(1, 1, 1))
    pg.apply_redactions()
    d2.save(S / "doc_v2.pdf")
    f = pymupdf.open(); pg = f.new_page()
    w = pymupdf.Widget(); w.field_name = "full_name"; w.field_label = "Full name"; w.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
    w.rect = pymupdf.Rect(72, 72, 300, 92); pg.add_widget(w)
    w = pymupdf.Widget(); w.field_name = "agree"; w.field_type = pymupdf.PDF_WIDGET_TYPE_CHECKBOX
    w.rect = pymupdf.Rect(72, 110, 86, 124); pg.add_widget(w)
    f.save(S / "form.pdf")
    Image.new("RGB", (800, 600), (74, 124, 89)).save(S / "a.png")
    Image.new("RGB", (600, 900), (226, 216, 198)).save(S / "b.jpg")
    (S / "notes.md").write_text("# Notes\n\nSome **bold** text.\n\n- one\n- two\n\n| a | b |\n|---|---|\n| 1 | 2 |\n")
    (S / "page.html").write_text("<h1>Hello</h1><p>HTML to PDF test</p>")
    from openpyxl import Workbook
    wb = Workbook(); wb.active.append(["a", "b"]); wb.active.append([1, 2]); wb.save(S / "sheet.xlsx")


def run(tool, files, opts=None, extra=None):
    fl = [("files", (Path(f).name, open(S / f, "rb"))) for f in files]
    for k, v in (extra or {}).items():
        fl.append((f"file_{k}", (v, open(S / v, "rb"))))
    r = client.post(f"/api/run/{tool}", files=fl, data={"opts": json.dumps(opts or {})})
    ok = r.status_code == 200
    info = json.loads(r.headers.get("X-Result-Info", "{}")) if ok else r.json()
    print(f"{'OK ' if ok else 'ERR'} {tool:16s} {info}")
    if ok:
        (S / "out").mkdir(exist_ok=True)
        name = r.headers["content-disposition"].split("filename=")[-1].strip('"')
        tag = "_".join(str(v) for v in (opts or {}).values() if isinstance(v, str) and len(v) < 12)[:20]
        (S / "out" / f"{tool}__{tag}__{name}").write_bytes(r.content)
    return ok


if __name__ == "__main__":
    make_samples()
    client = TestClient(app, raise_server_exceptions=False)
    sig = "data:image/png;base64," + __import__("base64").b64encode(open(S / "a.png", "rb").read()).decode()
    cases = [
        ("merge", ["doc.pdf", "doc_v2.pdf"]), ("split", ["doc.pdf"], {"mode": "ranges", "ranges": "1-2; 3-last"}),
        ("remove_pages", ["doc.pdf"], {"pages": "2,4"}), ("extract_pages", ["doc.pdf"], {"pages": "odd"}),
        ("organize", ["doc.pdf"], {"order": "3,1:90,2"}), ("reverse", ["doc.pdf"]),
        ("insert_blank", ["doc.pdf"], {"pages": "1"}), ("alternate_mix", ["doc.pdf", "doc_v2.pdf"]),
        ("compress", ["doc.pdf"]), ("repair", ["doc.pdf"]), ("ocr", ["doc.pdf"], {"skip_text": False, "dpi": "200"}),
        ("images_to_pdf", ["a.png", "b.jpg"], {"size": "a4"}), ("office_to_pdf", ["sheet.xlsx"]),
        ("html_to_pdf", ["page.html"]), ("text_to_pdf", ["notes.md"]),
        ("pdf_to_images", ["doc.pdf"], {"pages": "1-2"}), ("extract_images", ["doc.pdf"]),
        ("pdf_to_word", ["doc.pdf"], {"pages": "1"}), ("pdf_to_excel", ["doc.pdf"]), ("pdf_to_pptx", ["doc.pdf"]),
        ("pdf_to_text", ["doc.pdf"]), ("pdf_to_markdown", ["doc.pdf"]), ("pdf_to_html", ["doc.pdf"]),
        ("pdf_to_pdfa", ["doc.pdf"]),
        ("rotate", ["doc.pdf"]), ("page_numbers", ["doc.pdf"], {"fmt": "Page {n} of {total}"}),
        ("header_footer", ["doc.pdf"], {"header": "{file} — {date}"}), ("watermark", ["doc.pdf"]),
        ("watermark", ["doc.pdf"], {"kind": "image", "pos": "tile"}, {"image": "a.png"}),
        ("crop", ["doc.pdf"]), ("resize_pages", ["doc.pdf"], {"size": "letter"}), ("n_up", ["doc.pdf"], {"n": "4"}),
        ("find_replace", ["doc.pdf"], {"find": "quick brown fox", "replace": "speedy red cat"}),
        ("metadata", ["doc.pdf"], {"title": "Test title"}), ("flatten", ["form.pdf"]),
        ("fill_form", ["form.pdf"], {"fields": {"full_name": "Naman", "agree": True}}),
        ("protect", ["doc.pdf"], {"password": "1234"}),
        ("redact", ["doc.pdf"], {"emails": True, "phones": True, "terms": "lazy dog"}),
        ("sign", ["doc.pdf"], {"kind": "type", "name": "Naman Sohal"}),
        ("sign", ["doc.pdf"], {"kind": "draw", "drawn": sig}),
        ("compare", ["doc.pdf", "doc_v2.pdf"]), ("sanitize", ["doc.pdf"]),
        ("compress", ["doc.pdf", "doc_v2.pdf"]),  # batch
    ]
    res = [run(*c) for c in cases]
    # unlock the protected file
    prot = sorted((S / "out").glob("protect__*"))[-1]
    (S / "locked.pdf").write_bytes(prot.read_bytes())
    res.append(run("unlock", ["locked.pdf"], {"password": "1234"}))
    r = client.post("/api/workflow", files=[("files", ("doc.pdf", open(S / "doc.pdf", "rb")))],
                    data={"steps": json.dumps([{"tool": "rotate", "opts": {"angle": "90"}},
                                               {"tool": "page_numbers", "opts": {}}, {"tool": "compress", "opts": {}}])})
    print("workflow", r.status_code, r.headers.get("X-Result-Info") or r.text[:200]); res.append(r.status_code == 200)
    r = client.post("/api/thumbs", files={"file": ("doc.pdf", open(S / "doc.pdf", "rb"))})
    print("thumbs", r.status_code, r.json().get("count")); res.append(r.status_code == 200)
    r = client.post("/api/fields", files={"file": ("form.pdf", open(S / "form.pdf", "rb"))})
    print("fields", r.status_code, r.json()); res.append(r.status_code == 200)
    print(f"\n{sum(res)}/{len(res)} passed")
