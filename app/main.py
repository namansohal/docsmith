"""DocSmith — local PDF toolkit. Run with:  python -m app.main"""
from __future__ import annotations

import json
import os
import shutil
import time
import traceback
import uuid
import zipfile
from pathlib import Path

import pymupdf
from fastapi import FastAPI, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.concurrency import run_in_threadpool
from fastapi.staticfiles import StaticFiles

from . import externals
from . import tools as _tools  # noqa: F401  (registers all tools)
from .registry import CATEGORIES, TOOLS, Ctx
from .tools.common import ToolError, open_pdf
from .tools.edit import form_fields

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
WORK = ROOT / "workspace"
WORK.mkdir(exist_ok=True)
KEEP_SECONDS = 60 * 60  # results are deleted after an hour

app = FastAPI(title="DocSmith", docs_url="/api/docs")


# ---------------- helpers ----------------
def _cleanup():
    now = time.time()
    for d in WORK.iterdir():
        try:
            if now - d.stat().st_mtime > KEEP_SECONDS:
                shutil.rmtree(d, ignore_errors=True)
        except OSError:
            pass


def _safe_name(name: str) -> str:
    name = os.path.basename(name or "file").replace("\\", "_")
    return "".join(ch for ch in name if ch not in '<>:"/|?*') or "file"


async def _save_uploads(form, key: str, folder: Path) -> list[Path]:
    """Save uploaded files (keeping their order and real names)."""
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for f in form.getlist(key):
        if not hasattr(f, "filename") or not f.filename:
            continue
        name = _safe_name(f.filename)
        p, k = folder / name, 1
        while p.exists():
            p = folder / f"{Path(name).stem}_{k}{Path(name).suffix}"
            k += 1
        with p.open("wb") as out:
            shutil.copyfileobj(f.file, out)
        paths.append(p)
    return paths


def _coerce(tool, raw: dict) -> dict:
    vals = {}
    for o in tool.options:
        v = raw.get(o["name"], o.get("default"))
        t = o["type"]
        if t == "number":
            try:
                v = float(v)
                v = int(v) if v.is_integer() else v
            except (TypeError, ValueError):
                v = o.get("default") or 0
        elif t == "checkbox":
            v = v in (True, "true", "on", 1, "1")
        elif t == "json":
            if isinstance(v, str):
                try:
                    v = json.loads(v or "{}")
                except json.JSONDecodeError:
                    raise ToolError(f"Bad value for {o['label']}")
        elif t != "file":
            v = "" if v is None else str(v)
        vals[o["name"]] = v
    return vals


def _run_tool(tool, inputs: list[Path], raw_opts: dict, extra: dict[str, Path], outdir: Path) -> list[Path]:
    missing = [r for r in tool.requires if not externals.available().get(r)]
    if missing:
        raise ToolError(f"{tool.name} needs {', '.join(missing)}. " + " ".join(externals.HINTS[m] for m in missing))
    for p in inputs:
        if tool.accept and p.suffix.lower() not in tool.accept:
            raise ToolError(f"{p.name}: {tool.name} accepts {', '.join(tool.accept)}")
    opts = _coerce(tool, raw_opts)
    outdir.mkdir(parents=True, exist_ok=True)
    if tool.multi or len(inputs) <= 1:
        if len(inputs) < tool.min_files:
            raise ToolError(f"{tool.name} needs at least {tool.min_files} file(s)")
        if tool.max_files and len(inputs) > tool.max_files:
            raise ToolError(f"{tool.name} takes at most {tool.max_files} file(s)")
        return tool.handler(Ctx(inputs, opts, extra, outdir))
    # batch: run the tool once per file
    outs = []
    for k, p in enumerate(inputs):
        sub = outdir / f"_{k:03d}"
        sub.mkdir()
        outs += tool.handler(Ctx([p], opts, extra, sub))
    return outs


def _respond(outs: list[Path], job: Path, inputs: list[Path], zip_name: str):
    if not outs:
        raise ToolError("Nothing was produced")
    in_size = sum(p.stat().st_size for p in inputs)
    out_size = sum(p.stat().st_size for p in outs)
    info = {"files": len(outs), "in_size": in_size, "out_size": out_size, "names": [p.name for p in outs][:50]}
    if len(outs) == 1:
        target = outs[0]
    else:
        target = job / zip_name
        used = set()
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
            for p in outs:
                n = p.name
                k = 1
                while n in used:
                    n = f"{p.stem}_{k}{p.suffix}"
                    k += 1
                used.add(n)
                z.write(p, n)
    resp = FileResponse(target, filename=target.name)
    resp.headers["X-Result-Info"] = json.dumps(info)
    resp.headers["Access-Control-Expose-Headers"] = "X-Result-Info, Content-Disposition"
    return resp


@app.exception_handler(ToolError)
async def _tool_error(_, e: ToolError):
    return JSONResponse({"error": str(e)}, status_code=400)


@app.exception_handler(Exception)
async def _any_error(_, e: Exception):
    traceback.print_exc()
    return JSONResponse({"error": f"Something went wrong: {e}"}, status_code=500)


# ---------------- API ----------------
@app.get("/api/tools")
def list_tools():
    av = externals.available()
    return {"categories": [{"id": k, "name": n} for k, n in CATEGORIES],
            "tools": [t.meta(av) for t in TOOLS.values()],
            "externals": av, "hints": externals.HINTS}


@app.post("/api/run/{tool_id}")
async def run(tool_id: str, request: Request):
    tool = TOOLS.get(tool_id)
    if not tool:
        raise HTTPException(404, "Unknown tool")
    _cleanup()
    form = await request.form()
    job = WORK / uuid.uuid4().hex[:12]
    inputs = await _save_uploads(form, "files", job / "in")
    extra = {}
    for o in tool.options:
        if o["type"] == "file":
            got = await _save_uploads(form, f"file_{o['name']}", job / "extra" / o["name"])
            if got:
                extra[o["name"]] = got[0]
    opts = json.loads(form.get("opts") or "{}")
    outs = await run_in_threadpool(_run_tool, tool, inputs, opts, extra, job / "out")
    return _respond(outs, job, inputs, f"docsmith_{tool_id}.zip")


@app.post("/api/workflow")
async def workflow(request: Request):
    """Chain several PDF->PDF tools. Every uploaded file goes through all steps."""
    _cleanup()
    form = await request.form()
    steps = json.loads(form.get("steps") or "[]")
    if not steps:
        raise ToolError("Add at least one step")
    job = WORK / uuid.uuid4().hex[:12]
    inputs = await _save_uploads(form, "files", job / "in")
    if not inputs:
        raise ToolError("Add at least one PDF")
    extra_files = {}
    for k, st in enumerate(steps):
        tool = TOOLS.get(st.get("tool"))
        if not tool or not tool.chain:
            raise ToolError(f"Step {k + 1}: '{st.get('tool')}' can't be used in a workflow")
        for o in tool.options:
            if o["type"] == "file":
                got = await _save_uploads(form, f"step{k}_file_{o['name']}", job / f"extra{k}" / o["name"])
                if got:
                    extra_files.setdefault(k, {})[o["name"]] = got[0]
    finals = await run_in_threadpool(_run_steps, steps, inputs, extra_files, job)
    return _respond(finals, job, inputs, "docsmith_workflow.zip")


def _run_steps(steps, inputs, extra_files, job):
    finals = []
    for fi, path in enumerate(inputs):
        cur = path
        for k, st in enumerate(steps):
            tool = TOOLS[st["tool"]]
            res = _run_tool(tool, [cur], st.get("opts") or {}, extra_files.get(k, {}), job / f"f{fi}_s{k}")
            cur = res[0]
        final = job / "final" / f"{path.stem}_docsmith.pdf"
        final.parent.mkdir(exist_ok=True)
        shutil.copy(cur, final)
        finals.append(final)
    return finals


@app.post("/api/thumbs")
async def thumbs(request: Request):
    form = await request.form()
    job = WORK / ("t" + uuid.uuid4().hex[:11])
    p = (await _save_uploads(form, "file", job))[0]
    try:
        d = open_pdf(p)
        width = int(form.get("width") or 160)
        pages = []
        for pg in list(d)[:400]:
            z = width / pg.rect.width
            pix = pg.get_pixmap(matrix=pymupdf.Matrix(z, z), alpha=False)
            import base64
            pages.append("data:image/jpeg;base64," + base64.b64encode(pix.tobytes("jpeg", jpg_quality=70)).decode())
        return {"count": d.page_count, "pages": pages}
    finally:
        shutil.rmtree(job, ignore_errors=True)


@app.post("/api/fields")
async def fields(request: Request):
    form = await request.form()
    job = WORK / ("f" + uuid.uuid4().hex[:11])
    p = (await _save_uploads(form, "file", job))[0]
    try:
        return {"fields": form_fields(p)}
    finally:
        shutil.rmtree(job, ignore_errors=True)


@app.get("/")
def index():
    return FileResponse(WEB / "index.html")


app.mount("/", StaticFiles(directory=WEB), name="web")


def main():
    import uvicorn
    port = int(os.environ.get("DOCSMITH_PORT", "7070"))
    print(f"\n  DocSmith is running →  http://docsmith.localhost:{port}\n  (close this window to stop it)\n")
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
