# DocSmith

A fast, fully local PDF toolkit. It has the same kinds of tools as iLovePDF, including the ones iLovePDF charges for, but everything runs on your own computer.

- **Local:** your files never leave your machine.
- **No limits:** no file size limit, no daily task limit, and batch processing on every tool.
- **41 tools,** plus **Workflows** that chain tools together and can be saved.
- **Local site:** http://docsmith.localhost:7070
- **Theme:** Sandstone (from `../themes`)

## Run it (Windows)

1. Install **Python 3.10+** from python.org. Tick "Add to PATH" during setup.
2. Double-click **`start.bat`**.

The first run sets up a private `.venv` and installs the packages, which takes about a minute. After that it starts instantly and opens your browser. Close the black window to stop DocSmith.

On macOS or Linux, run `sh start.sh` instead.

### Optional programs (for 4 tools)

The rest of DocSmith works without these. The status button at the top right of the app shows which ones it found.

| Program | Unlocks | Get it |
|---|---|---|
| LibreOffice *or* Microsoft Office | Office → PDF | libreoffice.org |
| Tesseract OCR | OCR PDF | github.com/UB-Mannheim/tesseract/wiki |
| Ghostscript | PDF → PDF/A | ghostscript.com |
| Edge / Chrome | Pixel-perfect web page → PDF (has a basic fallback) | already on Windows |

## Tools

| Category | Tools |
|---|---|
| **Organize** | Merge · Split (ranges / every N / each page / equal parts) · Remove pages · Extract pages · Organize (visual drag, rotate and delete) · Reverse · Insert blank pages · Alternate & mix ★ |
| **Optimize** | Compress (3 levels + grayscale) · Repair · OCR ★ |
| **Convert to PDF** | Images (JPG/PNG/WEBP/TIFF/BMP/GIF) · Word/PowerPoint/Excel · HTML file or URL · Text/Markdown |
| **Convert from PDF** | JPG/PNG/WEBP · Extract images · Word · Excel (table detection) · PowerPoint · Text · Markdown · HTML · PDF/A ★ |
| **Edit** | Rotate · Page numbers · Header & footer · Watermark (text/image, tiled) · Crop (auto or manual) · Resize pages · Pages per sheet · Find & replace text ★ · Metadata · Flatten · Fill PDF form ★ |
| **Security** | Protect (AES-256 + permissions) · Unlock · Redact ★ (emails, phones, IDs, regex) · Sign (draw/type/upload) · Compare ★ · Remove hidden data |
| **Workflows** | Chain any PDF→PDF tools and run them on many files at once. Save as many workflows as you like ★ |

★ = paid on iLovePDF.

## Project structure

```
docsmith/
├─ start.bat / start.sh      launchers
├─ requirements.txt
├─ app/
│  ├─ main.py                FastAPI server + API (/api/tools, /api/run/{id}, /api/workflow, …)
│  ├─ registry.py            the tool registry (@tool decorator, option helpers)
│  ├─ externals.py           finds LibreOffice / Tesseract / Ghostscript / Edge
│  └─ tools/
│     ├─ common.py           shared helpers (page ranges, opening PDFs, positions)
│     ├─ organize.py         merge, split, organize…
│     ├─ optimize.py         compress, repair, OCR
│     ├─ convert_to.py       images/office/html/text → PDF
│     ├─ convert_from.py     PDF → images/word/excel/…
│     ├─ edit.py             rotate, numbers, watermark, crop, forms…
│     └─ security.py         protect, unlock, redact, sign, compare…
├─ web/                      the website (index.html, app.css, app.js, icons.js)
├─ tests/smoke_test.py       runs every tool once on generated files
└─ workspace/                temporary job files (auto-deleted after 1 hour, git-ignored)
```

### Adding a tool

Write one function in the matching `app/tools/*.py` file:

```python
@tool("my_tool", "My tool", "edit", "What it does.", icon="edit", chain=True,
      options=[opt("size", "Font size", "number", 12)])
def my_tool(c: Ctx):
    d = open_pdf(c.inputs[0])
    ...                                    # use c.opts["size"]
    return [save_pdf(d, c.out("result.pdf"))]
```

The website picks it up automatically: a tool card, a settings form, batch support, and Workflows if `chain=True`.

## License

DocSmith uses [PyMuPDF](https://pymupdf.readthedocs.io), which is AGPL-3.0, so this project is AGPL-3.0 too.
