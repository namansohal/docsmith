/* DocSmith front-end. Everything is built from /api/tools, so new backend tools appear automatically. */
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fmtSize = b => b < 1024 ? b + " B" : b < 1048576 ? (b / 1024).toFixed(1) + " KB" : (b / 1048576).toFixed(2) + " MB";
const ext = n => (n.match(/\.[^.]+$/) || [""])[0].toLowerCase();

const S = { tools: [], cats: [], byId: {}, ext: {}, hints: {}, filter: "all", carry: null };
const view = $("#view");

function toast(msg) { const t = $("#toast"); t.textContent = msg; t.classList.add("show"); clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove("show"), 2200); }

// ======================= boot =======================
async function boot() {
  const r = await fetch("/api/tools").then(r => r.json());
  S.tools = r.tools; S.cats = r.categories; S.ext = r.externals; S.hints = r.hints;
  S.tools.forEach(t => S.byId[t.id] = t);
  const missing = Object.values(S.ext).filter(v => !v).length;
  $("#status").classList.toggle("warn", missing > 0);
  $("#status span").textContent = missing ? `${missing} optional missing` : "All features ready";
  window.addEventListener("hashchange", route);
  route();
}

function route() {
  const h = location.hash.replace(/^#\/?/, "");
  $$(".top nav a").forEach(a => a.classList.toggle("on", (a.dataset.nav === "workflows") === h.startsWith("workflows")));
  window.scrollTo(0, 0);
  if (h.startsWith("t/") && S.byId[h.slice(2)]) return toolPage(S.byId[h.slice(2)]);
  if (h.startsWith("workflows")) return workflowsPage();
  home();
}

// ======================= home =======================
function card(t) {
  const off = t.missing.length > 0;
  const badge = off ? `<span class="badge need">Needs setup</span>` : t.premium ? `<span class="badge pro" title="Paid on iLovePDF — free here">PRO · FREE</span>` : "";
  return `<a class="card ${off ? "off" : ""}" href="#/t/${t.id}" style="--cat:var(--c-${t.category})">
    ${badge}<span class="tico">${icon(t.icon)}</span><b>${esc(t.name)}</b><p>${esc(t.desc)}</p></a>`;
}

function home() {
  const q = $("#search").value.trim().toLowerCase();
  const match = t => !q || (t.name + " " + t.desc + " " + t.id).toLowerCase().includes(q);
  const cats = S.cats.filter(c => S.filter === "all" || S.filter === c.id);
  const sections = cats.map(c => {
    const list = S.tools.filter(t => t.category === c.id && match(t));
    if (!list.length) return "";
    return `<section class="section"><div class="section-head"><h2>${esc(c.name)}</h2><span>${list.length} tools</span></div>
      <div class="grid">${list.map(card).join("")}</div></section>`;
  }).join("");
  view.innerHTML = `
    <div class="hero">
      <h1>Every PDF tool, <em>on your own laptop</em></h1>
      <p>${S.tools.length} tools · no uploads to anyone's server · no file limits · every “premium” feature free.</p>
      <div class="chips">${[{ id: "all", name: "All" }, ...S.cats].map(c => `<button class="chip ${S.filter === c.id ? "on" : ""}" data-f="${c.id}">${esc(c.name)}</button>`).join("")}
        <a class="chip" href="#/workflows">${"Workflows →"}</a></div>
    </div>
    ${sections || `<div class="empty">No tool matches “${esc(q)}”.</div>`}`;
  $$(".chip[data-f]").forEach(b => b.onclick = () => { S.filter = b.dataset.f; home(); });
}

$("#search").addEventListener("input", () => { if (location.hash && location.hash !== "#/") location.hash = "#/"; else home(); });
document.addEventListener("keydown", e => {
  if (e.key === "/" && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) { e.preventDefault(); $("#search").focus(); }
});

// ======================= options form (generic) =======================
// Renders tool.options into `box`. Returns a getter for current values.
function renderOptions(options, box, vals = {}, filesStore = {}) {
  const v = { ...Object.fromEntries(options.map(o => [o.name, o.default])), ...vals };
  const visible = o => !o.show_if || Object.entries(o.show_if).every(([k, allowed]) => allowed.map(String).includes(String(v[k])));
  function draw() {
    box.innerHTML = "";
    options.filter(o => o.type !== "json" && !o.hidden && visible(o)).forEach(o => {
      const f = document.createElement("div");
      f.className = "field";
      const help = o.help ? `<div class="help">${esc(o.help)}</div>` : "";
      if (o.type === "checkbox") {
        f.innerHTML = `<label class="check"><input type="checkbox" ${v[o.name] ? "checked" : ""}><span class="tg"></span><span>${esc(o.label)}</span></label>${help}`;
        $("input", f).onchange = e => { v[o.name] = e.target.checked; draw(); };
      } else if (o.type === "select") {
        const short = o.choices.length <= 3 && o.choices.every(c => c.label.length <= 12);
        if (short) {
          f.innerHTML = `<label class="lbl">${esc(o.label)}</label><div class="seg">${o.choices.map(c =>
            `<button type="button" data-v="${esc(c.value)}" class="${String(v[o.name]) === String(c.value) ? "on" : ""}">${esc(c.label)}</button>`).join("")}</div>${help}`;
          $$("button", f).forEach(b => b.onclick = () => { v[o.name] = b.dataset.v; draw(); });
        } else {
          f.innerHTML = `<label class="lbl">${esc(o.label)}</label><select class="inp">${o.choices.map(c =>
            `<option value="${esc(c.value)}" ${String(v[o.name]) === String(c.value) ? "selected" : ""}>${esc(c.label)}</option>`).join("")}</select>${help}`;
          $("select", f).onchange = e => { v[o.name] = e.target.value; draw(); };
        }
      } else if (o.type === "textarea") {
        f.innerHTML = `<label class="lbl">${esc(o.label)}</label><textarea class="inp">${esc(v[o.name])}</textarea>${help}`;
        $("textarea", f).oninput = e => v[o.name] = e.target.value;
      } else if (o.type === "color") {
        f.innerHTML = `<label class="lbl">${esc(o.label)}</label><div class="colorrow"><input type="color" value="${esc(v[o.name])}"><input class="inp" value="${esc(v[o.name])}"></div>`;
        const [c, t] = $$("input", f);
        c.oninput = () => { v[o.name] = t.value = c.value; };
        t.oninput = () => { v[o.name] = t.value; if (/^#[0-9a-f]{6}$/i.test(t.value)) c.value = t.value; };
      } else if (o.type === "file") {
        const cur = filesStore[o.name];
        f.innerHTML = `<label class="lbl">${esc(o.label)}</label>
          <label class="drop small"><input type="file" hidden accept="${(o.accept || []).join(",")}">${icon("upload")}
          <strong>${cur ? esc(cur.name) : "Choose file"}</strong><span>${cur ? fmtSize(cur.size) : (o.accept || []).join(" ")}</span></label>${help}`;
        $("input", f).onchange = e => { if (e.target.files[0]) { filesStore[o.name] = e.target.files[0]; draw(); } };
      } else if (o.type === "signature") {
        f.innerHTML = `<label class="lbl">${esc(o.label)}</label><canvas class="sigpad"></canvas>
          <div class="sigbar"><span>Use your mouse or touchpad</span><button type="button">Clear</button></div>`;
        sigPad($("canvas", f), d => v[o.name] = d, v[o.name]);
        $(".sigbar button", f).onclick = () => { v[o.name] = ""; draw(); };
      } else {
        const type = o.type === "number" ? "number" : o.type === "password" ? "password" : "text";
        f.innerHTML = `<label class="lbl">${esc(o.label)}</label><input class="inp" type="${type}" value="${esc(v[o.name])}"
          ${o.min != null ? `min="${o.min}"` : ""} ${o.max != null ? `max="${o.max}"` : ""} placeholder="${esc(o.placeholder || "")}">${help}`;
        $("input", f).oninput = e => v[o.name] = o.type === "number" ? Number(e.target.value) : e.target.value;
      }
      box.append(f);
    });
    if (!box.children.length) box.innerHTML = `<div class="muted" style="font-size:14px">No settings needed.</div>`;
  }
  draw();
  return { values: () => v, set: (k, val) => { v[k] = val; }, files: filesStore };
}

function sigPad(cv, onChange, existing) {
  const r = cv.getBoundingClientRect(), dpr = window.devicePixelRatio || 1;
  cv.width = r.width * dpr; cv.height = r.height * dpr;
  const ctx = cv.getContext("2d");
  ctx.scale(dpr, dpr); ctx.lineWidth = 2.4; ctx.lineCap = ctx.lineJoin = "round"; ctx.strokeStyle = "#1a3a8f";
  if (existing) { const im = new Image(); im.onload = () => ctx.drawImage(im, 0, 0, r.width, r.height); im.src = existing; }
  let down = false, last;
  const pt = e => { const b = cv.getBoundingClientRect(); return [e.clientX - b.left, e.clientY - b.top]; };
  cv.onpointerdown = e => { down = true; last = pt(e); cv.setPointerCapture(e.pointerId); };
  cv.onpointermove = e => { if (!down) return; const p = pt(e); ctx.beginPath(); ctx.moveTo(...last); ctx.lineTo(...p); ctx.stroke(); last = p; };
  cv.onpointerup = () => { down = false; onChange(trimCanvas(cv)); };
}
function trimCanvas(cv) {
  const ctx = cv.getContext("2d"), { width: w, height: h } = cv, d = ctx.getImageData(0, 0, w, h).data;
  let x0 = w, y0 = h, x1 = 0, y1 = 0;
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) if (d[(y * w + x) * 4 + 3]) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
  if (x1 <= x0) return "";
  const out = document.createElement("canvas"); out.width = x1 - x0 + 8; out.height = y1 - y0 + 8;
  out.getContext("2d").drawImage(cv, x0 - 4, y0 - 4, out.width, out.height, 0, 0, out.width, out.height);
  return out.toDataURL("image/png");
}

// ======================= file list =======================
function fileList(box, files, { reorder, onChange }) {
  function draw() {
    box.innerHTML = files.map((f, i) => `<div class="file" draggable="${reorder}" data-i="${i}">
      ${reorder ? `<span class="handle">${icon("drag")}</span><span class="idx">${i + 1}</span>` : ""}
      <span class="fi">${esc(ext(f.name).slice(1).toUpperCase() || "FILE")}</span>
      <span class="nm"><b>${esc(f.name)}</b><small>${fmtSize(f.size)}</small></span>
      <button class="iconbtn" data-rm="${i}" title="Remove">${icon("x")}</button></div>`).join("");
    $$("[data-rm]", box).forEach(b => b.onclick = () => { files.splice(+b.dataset.rm, 1); draw(); onChange(); });
    if (reorder) dragSort($$(".file", box), (a, b) => { const [m] = files.splice(a, 1); files.splice(b, 0, m); draw(); onChange(); });
  }
  draw();
  return draw;
}
function dragSort(items, move) {
  let from = null;
  items.forEach((el, i) => {
    el.ondragstart = e => { from = i; el.classList.add("dragging"); e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/x-sort", "1"); };
    el.ondragend = () => { el.classList.remove("dragging"); items.forEach(x => x.classList.remove("over")); };
    el.ondragover = e => { if (from === null) return; e.preventDefault(); e.stopPropagation(); el.classList.add("over"); };
    el.ondragleave = () => el.classList.remove("over");
    el.ondrop = e => { if (from === null) return; e.preventDefault(); e.stopPropagation(); const f = from; from = null; if (f !== i) move(f, i); };
  });
}

// global drag & drop of files from the desktop onto the page
let pageDrop = null, dragDepth = 0;
const isFileDrag = e => [...(e.dataTransfer?.types || [])].includes("Files");
window.addEventListener("dragenter", e => { if (pageDrop && isFileDrag(e)) { dragDepth++; $("#dropOverlay").classList.add("on"); } });
window.addEventListener("dragleave", e => { if (pageDrop && isFileDrag(e) && --dragDepth <= 0) { dragDepth = 0; $("#dropOverlay").classList.remove("on"); } });
window.addEventListener("dragover", e => { if (isFileDrag(e)) e.preventDefault(); });
window.addEventListener("drop", e => {
  if (!isFileDrag(e)) return;
  e.preventDefault(); dragDepth = 0; $("#dropOverlay").classList.remove("on");
  if (pageDrop) pageDrop([...e.dataTransfer.files]);
});

// ======================= running =======================
function send(url, fd, onProgress) {
  return new Promise((resolve, reject) => {
    const x = new XMLHttpRequest();
    x.open("POST", url); x.responseType = "blob";
    x.upload.onprogress = e => e.lengthComputable && onProgress(e.loaded / e.total);
    x.upload.onload = () => onProgress(1);
    x.onload = async () => {
      if (x.status !== 200) {
        let msg = `Error ${x.status}`;
        try { msg = JSON.parse(await x.response.text()).error || msg; } catch {}
        return reject(new Error(msg));
      }
      const cd = x.getResponseHeader("Content-Disposition") || "";
      const m = cd.match(/filename\*=utf-8''([^;]+)/i) || cd.match(/filename="?([^";]+)"?/i);
      let info = {}; try { info = JSON.parse(x.getResponseHeader("X-Result-Info") || "{}"); } catch {}
      resolve({ blob: x.response, name: m ? decodeURIComponent(m[1]) : "result", info });
    };
    x.onerror = () => reject(new Error("Could not reach DocSmith. Is the server window still open?"));
    x.send(fd);
  });
}

function runUI(box) {
  box.innerHTML = `<div class="progress"><i></i></div><div class="pmsg">Uploading…</div>`;
  const bar = $(".progress", box), msg = $(".pmsg", box);
  return p => {
    if (p < 1) { bar.firstElementChild.style.width = (p * 100) + "%"; msg.textContent = `Uploading… ${Math.round(p * 100)}%`; }
    else { bar.classList.add("busy"); msg.textContent = "Working on it…"; }
  };
}

function showResult(main, res, again) {
  const url = URL.createObjectURL(res.blob);
  const { in_size: a, out_size: b, files } = res.info;
  const saved = a && b && b < a * 0.95 && res.name.endsWith(".pdf") ? `<span class="saved">${fmtSize(a)} → ${fmtSize(b)} · ${Math.round((1 - b / a) * 100)}% smaller</span>` : "";
  const isPdf = res.name.toLowerCase().endsWith(".pdf");
  const nextTools = isPdf ? S.tools.filter(t => t.accept.includes(".pdf") && !t.missing.length && t.min_files <= 1) : [];
  main.innerHTML = `<div class="panel result">
    <div class="okc">${icon("check")}</div>
    <h2>Done!</h2>
    <p>${files > 1 ? `${files} files, zipped together` : esc(res.name)} · ${fmtSize(res.blob.size)}<br>${saved}</p>
    <div class="acts"><a class="btn" href="${url}" download="${esc(res.name)}">${icon("download")} Download</a>
      ${isPdf ? `<a class="btn ghost" href="${url}" target="_blank">Open</a>` : ""}
      <button class="btn ghost" id="again">Start over</button></div>
    ${nextTools.length ? `<div class="next"><h3>Keep working on this file</h3><div class="mini">${nextTools.map(t =>
      `<button data-t="${t.id}">${icon(t.icon)}${esc(t.name)}</button>`).join("")}</div></div>` : ""}
  </div>`;
  $("#again").onclick = again;
  $$(".mini button", main).forEach(b => b.onclick = () => {
    S.carry = new File([res.blob], res.name, { type: "application/pdf" });
    location.hash = "#/t/" + b.dataset.t;
  });
  const a2 = $(".acts a", main); a2.click();
}

// ======================= tool page =======================
function toolPage(t) {
  const files = [];
  if (S.carry) { files.push(S.carry); S.carry = null; }
  const extraFiles = {};
  const single = t.max_files === 1;
  view.innerHTML = `
    <a class="back" href="#/">${icon("back")} All tools</a>
    <div class="tool-head" style="--cat:var(--c-${t.category})"><span class="tico">${icon(t.icon)}</span>
      <div><h1>${esc(t.name)}</h1><p>${esc(t.desc)}</p></div></div>
    <div class="layout">
      <div id="mainCol">
        <label class="drop" id="drop"><input type="file" hidden ${single ? "" : "multiple"} accept="${t.accept.join(",")}">
          ${icon("upload")}<strong>Choose ${t.accept.includes(".pdf") ? "PDF" : ""} file${single ? "" : "s"} or drop ${single ? "it" : "them"} here</strong>
          <span>${t.multi ? (t.max_files === 2 ? "Exactly 2 files" : "Add as many as you like, drag to reorder") : single ? "One file" : "Add several files to process them all at once"} · ${t.accept.join(" ")}</span></label>
        <div class="files" id="files"></div>
        <div id="special"></div>
      </div>
      <aside class="side">
        <div class="panel"><h3 style="margin-bottom:14px">Settings</h3><div class="opts" id="opts"></div></div>
        <div id="runbox"></div>
        <button class="btn big" id="go">${esc(t.name)} ${icon("back", "flip")}</button>
        ${t.missing.length ? `<div class="notice"><b>Needs setup:</b> ${t.missing.map(m => esc(S.hints[m])).join(" ")}<br>Then restart DocSmith.</div>` : ""}
      </aside>
    </div>`;
  $("#go .ic").style.transform = "rotate(180deg)";
  const form = renderOptions(t.options, $("#opts"), {}, extraFiles);
  const special = $("#special");
  let organizer = null, fieldsUI = null;

  const add = list => {
    const ok = list.filter(f => t.accept.includes(ext(f.name)));
    if (ok.length < list.length) toast(`Skipped ${list.length - ok.length} file(s) — ${t.name} takes ${t.accept.join(", ")}`);
    if (single) files.splice(0, files.length, ...ok.slice(0, 1)); else files.push(...ok);
    redraw(); changed();
  };
  pageDrop = add;
  $("#drop input").onchange = e => { add([...e.target.files]); e.target.value = ""; };
  $("#drop").addEventListener("dragover", e => { e.preventDefault(); $("#drop").classList.add("over"); });
  $("#drop").addEventListener("dragleave", () => $("#drop").classList.remove("over"));
  const redraw = fileList($("#files"), files, { reorder: t.multi, onChange: changed });

  function changed() {
    const showOrganizer = t.ui === "organizer", showFields = t.ui === "fields";
    if ((showOrganizer || showFields) && files.length) {
      const f = files[0];
      if (showOrganizer && organizer?.file !== f) organizer = pageOrganizer(special, f);
      if (showFields && fieldsUI?.file !== f) fieldsUI = formFields(special, f);
    } else if (!files.length) { special.innerHTML = ""; organizer = fieldsUI = null; }
    $("#go").disabled = !!t.missing.length;
  }
  changed();

  $("#go").onclick = async () => {
    const need = t.min_files;
    if (files.length < need) return toast(need > 1 ? `Add at least ${need} files` : "Add a file first");
    const fd = new FormData();
    files.forEach(f => fd.append("files", f, f.name));
    const vals = form.values();
    if (organizer) vals.order = organizer.order();
    if (fieldsUI) vals.fields = fieldsUI.values();
    fd.append("opts", JSON.stringify(vals));
    Object.entries(extraFiles).forEach(([k, f]) => fd.append("file_" + k, f, f.name));
    $("#go").disabled = true;
    const prog = runUI($("#runbox"));
    try {
      const res = await send("/api/run/" + t.id, fd, prog);
      pageDrop = null;
      showResult($("#mainCol"), res, () => toolPage(t));
      $("#runbox").innerHTML = "";
    } catch (e) {
      $("#runbox").innerHTML = `<div class="notice err">${esc(e.message)}</div>`;
    } finally { $("#go").disabled = !!t.missing.length; }
  };
}

// ---------- visual page organizer ----------
function pageOrganizer(box, file) {
  let pages = [];
  box.innerHTML = `<div class="panel" style="margin-top:16px"><div class="progress busy"><i></i></div><div class="pmsg">Loading pages…</div></div>`;
  const fd = new FormData(); fd.append("file", file, file.name);
  fetch("/api/thumbs", { method: "POST", body: fd }).then(r => r.json()).then(r => {
    if (r.error) { box.innerHTML = `<div class="notice err" style="margin-top:16px">${esc(r.error)}</div>`; return; }
    pages = r.pages.map((src, i) => ({ n: i + 1, src, rot: 0, del: false }));
    draw();
  });
  function draw() {
    const kept = pages.filter(p => !p.del).length;
    box.innerHTML = `<div class="pg-tools">
        <button class="btn ghost sm" data-a="rotall">${icon("rotate")} Rotate all</button>
        <button class="btn ghost sm" data-a="rev">${icon("reverse")} Reverse</button>
        <button class="btn ghost sm" data-a="reset">Reset</button>
        <span>${kept} of ${pages.length} pages · drag to reorder</span></div>
      <div class="pages">${pages.map((p, i) => `<div class="pg ${p.del ? "del" : ""}" draggable="true">
        <div class="thumb"><img src="${p.src}" style="transform:rotate(${p.rot}deg) scale(${p.rot % 180 ? 0.72 : 1})"></div>
        <div class="pbar"><span>${p.n}</span><div>
          <button class="iconbtn" data-r="${i}" title="Rotate">${icon("rotate")}</button>
          <button class="iconbtn" data-d="${i}" title="${p.del ? "Keep" : "Delete"}">${icon(p.del ? "plus" : "trash")}</button></div></div></div>`).join("")}</div>`;
    $$("[data-r]", box).forEach(b => b.onclick = () => { pages[+b.dataset.r].rot = (pages[+b.dataset.r].rot + 90) % 360; draw(); });
    $$("[data-d]", box).forEach(b => b.onclick = () => { pages[+b.dataset.d].del = !pages[+b.dataset.d].del; draw(); });
    $("[data-a=rotall]", box).onclick = () => { pages.forEach(p => p.rot = (p.rot + 90) % 360); draw(); };
    $("[data-a=rev]", box).onclick = () => { pages.reverse(); draw(); };
    $("[data-a=reset]", box).onclick = () => { pages.sort((a, b) => a.n - b.n).forEach(p => { p.rot = 0; p.del = false; }); draw(); };
    dragSort($$(".pg", box), (a, b) => { const [m] = pages.splice(a, 1); pages.splice(b, 0, m); draw(); });
  }
  return { file, order: () => pages.filter(p => !p.del).map(p => p.rot ? `${p.n}:${p.rot}` : p.n).join(",") };
}

// ---------- PDF form fields ----------
function formFields(box, file) {
  let fields = [], vals = {};
  box.innerHTML = `<div class="panel" style="margin-top:16px"><div class="progress busy"><i></i></div><div class="pmsg">Reading form…</div></div>`;
  const fd = new FormData(); fd.append("file", file, file.name);
  fetch("/api/fields", { method: "POST", body: fd }).then(r => r.json()).then(r => {
    if (r.error) { box.innerHTML = `<div class="notice err" style="margin-top:16px">${esc(r.error)}</div>`; return; }
    fields = r.fields;
    if (!fields.length) { box.innerHTML = `<div class="notice" style="margin-top:16px">This PDF has no fillable fields.</div>`; return; }
    box.innerHTML = `<div class="panel" style="margin-top:16px"><h3 style="margin-bottom:14px">Form fields (${fields.length})</h3><div class="opts" id="ff"></div></div>`;
    const ff = $("#ff", box);
    fields.forEach(f => {
      vals[f.name] = f.type === "checkbox" ? (f.value && f.value !== "Off") : f.value;
      const d = document.createElement("div"); d.className = "field";
      const lbl = `${esc(f.label)} <span class="muted" style="font-weight:400">· page ${f.page}</span>`;
      if (f.type === "checkbox") d.innerHTML = `<label class="check"><input type="checkbox" ${vals[f.name] ? "checked" : ""}><span class="tg"></span><span>${lbl}</span></label>`;
      else if (f.type === "select" && f.choices.length) d.innerHTML = `<label class="lbl">${lbl}</label><select class="inp">${f.choices.map(c => `<option ${c === f.value ? "selected" : ""}>${esc(c)}</option>`).join("")}</select>`;
      else d.innerHTML = `<label class="lbl">${lbl}</label><input class="inp" value="${esc(f.value)}">`;
      const el = $("input,select", d);
      el.oninput = el.onchange = () => vals[f.name] = el.type === "checkbox" ? el.checked : el.value;
      ff.append(d);
    });
  });
  return { file, values: () => vals };
}

// ======================= workflows =======================
const WF_KEY = "docsmith.workflows";
const loadWF = () => { try { return JSON.parse(localStorage.getItem(WF_KEY)) || []; } catch { return []; } };
const saveWF = l => { try { localStorage.setItem(WF_KEY, JSON.stringify(l)); } catch {} };

function workflowsPage() {
  const chainTools = S.tools.filter(t => t.chain && !t.ui && !t.missing.length);
  let steps = [{ tool: "compress", opts: {} }];
  const files = [];
  view.innerHTML = `
    <a class="back" href="#/">${icon("back")} All tools</a>
    <div class="tool-head" style="--cat:var(--primary)"><span class="tico">${icon("flow")}</span>
      <div><h1>Workflows</h1><p>Chain tools together and run them on many PDFs in one click. Save as many as you want.</p></div></div>
    <div class="layout">
      <div id="mainCol">
        <label class="drop" id="drop"><input type="file" hidden multiple accept=".pdf">${icon("upload")}
          <strong>Choose PDFs or drop them here</strong><span>Every file goes through all the steps</span></label>
        <div class="files" id="files"></div>
        <h2 style="font-size:22px;margin:28px 0 12px">Steps</h2>
        <div class="steps" id="steps"></div>
        <button class="btn ghost" id="addStep" style="margin-top:12px">+ Add step</button>
      </div>
      <aside class="side">
        <div class="panel"><h3 style="margin-bottom:10px">Saved workflows</h3><div class="saved-list" id="savedList"></div>
          <div style="display:flex;gap:8px;margin-top:12px"><input class="inp" id="wfName" placeholder="Name this workflow"><button class="btn sm" id="saveWf">Save</button></div></div>
        <div id="runbox"></div>
        <button class="btn big" id="go">Run workflow</button>
      </aside>
    </div>`;
  const redraw = fileList($("#files"), files, { reorder: false, onChange() {} });
  const add = list => { files.push(...list.filter(f => ext(f.name) === ".pdf")); redraw(); };
  pageDrop = add;
  $("#drop input").onchange = e => { add([...e.target.files]); e.target.value = ""; };
  const forms = [];

  function drawSteps() {
    const box = $("#steps"); box.innerHTML = ""; forms.length = 0;
    steps.forEach((st, i) => {
      if (i) box.insertAdjacentHTML("beforeend", `<div class="arrow">${icon("down")}</div>`);
      const el = document.createElement("div"); el.className = "step";
      el.innerHTML = `<div class="step-h"><span class="n">${i + 1}</span>
        <select class="inp">${S.cats.map(c => `<optgroup label="${esc(c.name)}">${chainTools.filter(t => t.category === c.id).map(t =>
          `<option value="${t.id}" ${t.id === st.tool ? "selected" : ""}>${esc(t.name)}</option>`).join("")}</optgroup>`).join("")}</select>
        <button class="iconbtn" data-m="-1" title="Move up">${icon("up")}</button><button class="iconbtn" data-m="1" title="Move down">${icon("down")}</button>
        <button class="iconbtn" data-x title="Remove">${icon("x")}</button></div><div class="opts"></div>`;
      box.append(el);
      const tool = S.byId[st.tool];
      st.files = st.files || {};
      forms[i] = renderOptions(tool.options, $(".opts", el), st.opts, st.files);
      $("select", el).onchange = e => { sync(); steps[i] = { tool: e.target.value, opts: {} }; drawSteps(); };
      $$("[data-m]", el).forEach(b => b.onclick = () => { sync(); const j = i + +b.dataset.m; if (j < 0 || j >= steps.length) return; [steps[i], steps[j]] = [steps[j], steps[i]]; drawSteps(); });
      $("[data-x]", el).onclick = () => { sync(); steps.splice(i, 1); drawSteps(); };
    });
  }
  const sync = () => forms.forEach((f, i) => { if (steps[i]) steps[i].opts = f.values(); });
  $("#addStep").onclick = () => { sync(); steps.push({ tool: "page_numbers", opts: {} }); drawSteps(); };

  function drawSaved() {
    const l = loadWF();
    $("#savedList").innerHTML = l.length ? l.map((w, i) => `<div class="row"><b data-load="${i}">${esc(w.name)}</b><small>${w.steps.length} steps</small>
      <button class="iconbtn" data-del="${i}">${icon("x")}</button></div>`).join("") : `<div class="muted" style="font-size:13.5px">Nothing saved yet.</div>`;
    $$("[data-load]").forEach(b => b.onclick = () => { steps = JSON.parse(JSON.stringify(l[+b.dataset.load].steps)); $("#wfName").value = l[+b.dataset.load].name; drawSteps(); toast("Loaded"); });
    $$("[data-del]").forEach(b => b.onclick = () => { l.splice(+b.dataset.del, 1); saveWF(l); drawSaved(); });
  }
  $("#saveWf").onclick = () => {
    sync();
    const name = $("#wfName").value.trim() || `Workflow ${loadWF().length + 1}`;
    const l = loadWF().filter(w => w.name !== name);
    l.push({ name, steps: steps.map(s => ({ tool: s.tool, opts: s.opts })) }); saveWF(l); drawSaved(); toast(`Saved “${name}”`);
  };
  drawSteps(); drawSaved();

  $("#go").onclick = async () => {
    sync();
    if (!files.length) return toast("Add at least one PDF");
    if (!steps.length) return toast("Add a step");
    const fd = new FormData();
    files.forEach(f => fd.append("files", f, f.name));
    fd.append("steps", JSON.stringify(steps.map(s => ({ tool: s.tool, opts: s.opts }))));
    steps.forEach((s, k) => Object.entries(s.files || {}).forEach(([n, f]) => fd.append(`step${k}_file_${n}`, f, f.name)));
    $("#go").disabled = true;
    const prog = runUI($("#runbox"));
    try {
      const res = await send("/api/workflow", fd, prog);
      $("#runbox").innerHTML = "";
      pageDrop = null;
      showResult($("#mainCol"), res, workflowsPage);
    } catch (e) { $("#runbox").innerHTML = `<div class="notice err">${esc(e.message)}</div>`; }
    finally { $("#go").disabled = false; }
  };
}

// ======================= status popover =======================
$("#status").onclick = e => {
  e.stopPropagation();
  const old = $(".pop"); if (old) return old.remove();
  const names = { office: "Office conversion (LibreOffice / MS Office)", tesseract: "OCR (Tesseract)", ghostscript: "PDF/A (Ghostscript)", browser: "Web page → PDF (Edge / Chrome)" };
  const pop = document.createElement("div"); pop.className = "pop";
  pop.innerHTML = `<h3>Optional programs</h3><p class="muted" style="font-size:13px;margin:0 0 6px">Everything else works out of the box. Restart DocSmith after installing.</p>` +
    Object.entries(S.ext).map(([k, ok]) => `<div class="ext ${ok ? "" : "no"}"><i></i><div><b>${names[k] || k}</b><small>${ok ? "Found ✓" : esc(S.hints[k])}</small></div></div>`).join("");
  document.body.append(pop);
  setTimeout(() => document.addEventListener("click", function h(ev) { if (!pop.contains(ev.target)) { pop.remove(); document.removeEventListener("click", h); } }), 0);
};

boot();
