import { snap, hits, inside, snapPoint } from "./snap.js?v=1.14";
import { clean, shrink, findFrame, findLines } from "./pixels.js?v=1.14";

const $ = (id) => document.getElementById(id);
const NS = "http://www.w3.org/2000/svg";
const svg = $("svg"), world = $("world");
const post = (m) => window.chrome?.webview
  ? window.chrome.webview.postMessage(JSON.stringify(m)) : console.log("post", JSON.stringify(m));

const DPI = 150;                 // the same one the export uses
let S = null;                    // last state sent by Python
let view = { x: 0, y: 0, k: 1 }; // px = mm * k + offset
let fitted = "";
let dividing = false, selLine = -1; // dividing lines [x, y, w, h], w or h = 0
let shaping = false, selDot = -1;   // outline editing
let drag = null;
const images = new Map();        // id -> {levels: [url], w, h}
let drawnK = 1;                  // zoom of the last drawing
const tables = new Map();        // id -> {cols, rows}
const refs = new Map();          // title block id -> reference lines in mm

// Texts sent by Python (scripts/lzs_lang.py): key -> text with {0}, {1}...
let texts = {};
const tr = (key, ...v) => (texts[key] ?? key).replace(/\{(\d)\}/g, (_, i) => v[i]);

const el = (tag, at = {}, parent = null) => {
  const e = document.createElementNS(NS, tag);
  for (const k in at) e.setAttribute(k, at[k]);
  if (parent) parent.appendChild(e);
  return e;
};
const H = () => S.frame[1];
const box = (e, r) => {          // rect in mm (Y up) -> SVG attributes
  e.setAttribute("x", r.x); e.setAttribute("y", H() - r.y - r.h);
  e.setAttribute("width", Math.max(r.w, 0)); e.setAttribute("height", Math.max(r.h, 0));
  return e;
};
const ends = (l) => [[l[0], l[1]], [l[0] + l[2], l[1] + l[3]]];
const drawLine = (l, cls) => el("line", { class: cls, x1: l[0], x2: l[0] + l[2], y1: H() - l[1], y2: H() - l[1] - l[3] }, world);
const bounds = () => ({ x0: S.bounds[0], y0: S.bounds[1], x1: S.bounds[2], y1: S.bounds[3] });

// ---------------------------------------------------------------- camera
function applyView() {
  world.setAttribute("transform", `translate(${view.x} ${view.y}) scale(${view.k})`);
}
function fit() {
  if (!S?.frame) return;
  const b = svg.getBoundingClientRect(), p = 16;
  if (b.width < 40 || b.height < 40) return;
  view.k = Math.min((b.width - 2 * p) / S.frame[0], (b.height - 2 * p) / S.frame[1]);
  view.x = (b.width - S.frame[0] * view.k) / 2;
  view.y = (b.height - S.frame[1] * view.k) / 2;
  applyView();
  if (!drag) draw();
}
function toMm(ev) {
  const b = svg.getBoundingClientRect();
  return { x: (ev.clientX - b.left - view.x) / view.k,
    y: H() - (ev.clientY - b.top - view.y) / view.k };
}

// ---------------------------------------------------------------- images
// White background, crop to the drawing and reduced copies (sharp when zoomed out).
async function loadImage(id, src) {
  const im = new Image();
  im.src = src;
  await im.decode();
  const canvas = (w, h) => Object.assign(document.createElement("canvas"), { width: w, height: h });
  const c = canvas(im.width, im.height), g = c.getContext("2d", { willReadFrequently: true });
  g.fillStyle = "#fff"; g.fillRect(0, 0, c.width, c.height);
  g.drawImage(im, 0, 0);
  const data = g.getImageData(0, 0, c.width, c.height);
  const crop = clean(data.data, c.width, c.height);
  if (!crop) return;              // empty image: the box stays
  g.putImageData(data, 0, 0);
  let lv = { d: g.getImageData(crop.x, crop.y, crop.w, crop.h).data, w: crop.w, h: crop.h };
  const levels = [];
  let half = null;
  for (;;) {
    const o = canvas(lv.w, lv.h);
    o.getContext("2d").putImageData(new ImageData(lv.d, lv.w, lv.h), 0, 0);
    levels.push(URL.createObjectURL(await new Promise((r) => o.toBlob(r))));
    if (Math.max(lv.w, lv.h) < 300) break;
    lv = shrink(lv.d, lv.w, lv.h);
    half = half || lv;
  }
  dropImage(id);
  images.set(id, { levels, w: crop.w, h: crop.h });
  draw();
  if (id[0] === "f") detectFrame(id, g.getImageData(crop.x, crop.y, crop.w, crop.h).data, crop, half || lv);
}
// Title block frame -> margins in mm (Python decides whether to use them).
function detectFrame(id, d, c, half) {
  if (!S?.frame || S.frameId !== id) return;
  const k = Math.min(S.frame[0] / c.w, S.frame[1] / c.h);
  const ox = (S.frame[0] - c.w * k) / 2, oy = (S.frame[1] - c.h * k) / 2;
  const m = k * c.w / half.w;      // mm per px of the reduced copy
  refs.set(id, findLines(half.d, half.w, half.h, 25 / m, 2 / m).map((l) => (l.dir === "v"
    ? { dir: "v", at: ox + l.at * m, a: H() - oy - l.b * m, b: H() - oy - l.a * m }
    : { dir: "h", at: H() - oy - l.at * m, a: ox + l.a * m, b: ox + l.b * m })));
  if (shaping || dividing) draw();
  const f = findFrame(d, c.w, c.h);
  if (!f) return;
  post({ type: "detected", id, margins: [ox + f.l * k, oy + f.t * k, ox + f.r * k, oy + f.b * k] });
}
function dropImage(id) {
  images.get(id)?.levels.forEach((u) => URL.revokeObjectURL(u));
  images.delete(id);
}
// Real size if it fits in its box; otherwise, the largest that fits.
function placeImage(im, r, parent, frame = false) {
  const mm = 25.4 / DPI;
  let w = im.w * mm, h = im.h * mm;
  if (frame || w > r.w * 1.03 || h > r.h * 1.03) {
    const k = Math.min(r.w / im.w, r.h / im.h);
    w = im.w * k; h = im.h * k;
  }
  const px = im.w / (w * view.k * devicePixelRatio);     // image px per screen px
  const lv = Math.max(0, Math.min(im.levels.length - 1, Math.floor(Math.log2(px) + 0.3)));
  const e = box(el("image", { href: im.levels[lv], preserveAspectRatio: "none" }, parent),
    { x: r.x + (r.w - w) / 2, y: r.y + (r.h - h) / 2, w, h });
  e.style.pointerEvents = "none";
}

// ---------------------------------------------------------------- drawing
function text(parent, s, x, yUp, size, anchor = "middle", weight = 400) {
  const t = el("text", { x, y: H() - yUp, "font-size": size, "text-anchor": anchor,
    "font-weight": weight, "font-family": "Arial, sans-serif" }, parent);
  t.textContent = s;
  return t;
}
const cut = (s, n) => (s.length > n ? s.slice(0, Math.max(1, n - 1)) + "…" : s);

function drawTable(t, r, g) {
  const tw = t.cols.reduce((a, b) => a + b, 0), th = t.rows.reduce((a, x) => a + x.h, 0);
  if (!(tw > 0 && th > 0)) return false;
  const kx = r.w / tw, ky = r.h / th;
  let y = r.y + r.h;
  for (const row of t.rows) {
    const h = row.h * ky;
    y -= h;
    for (const [c0, c1, s] of row.cells) {
      const x = r.x + t.cols.slice(0, c0).reduce((a, b) => a + b, 0) * kx;
      const w = t.cols.slice(c0, c1 + 1).reduce((a, b) => a + b, 0) * kx;
      box(el("rect", { class: "tb" }, g), { x, y, w, h });
      const fs = Math.min(h * 0.55, 5);
      if (s) text(g, cut(s, Math.floor(w / (fs * 0.55))), x + w / 2, y + h / 2 - fs * 0.35, fs);
    }
  }
  return true;
}

function drawItem(it) {
  const g = el("g", { class: "item" + (it.lock ? " lock" : "") + (it.err ? " err" : "") }, world);
  g.dataset.key = it.key;
  const b = { x: it.x + it.box[0], y: it.y + it.box[1], w: it.box[2], h: it.box[3] };
  const im = images.get("v" + it.vid), tb = tables.get("t" + it.key);
  if (im) placeImage(im, b, g);
  else if (!(tb && drawTable(tb, b, g))) {
    box(el("rect", { class: "ph" }, g), b);
    const fs = Math.max(2, Math.min(b.h * 0.2, b.w / (it.name.length * 0.6 + 1), 8));
    text(g, it.name, b.x + b.w / 2, b.y + b.h / 2, fs);
  }
  if (it.label) {
    const [lx, ly, lw, lh] = it.label;
    const fs = Math.max(1.5, Math.min(lh * 0.55, lw / (it.title.length * 0.58 + 0.5), 5));
    text(g, it.title, it.x + lx + lw / 2, it.y + ly + lh / 2 - fs * 0.35, fs, "middle", 700);
  }
  box(el("rect", { class: "hit" }, g), it);
  if (it.lock) text(g, "🔒", it.x + it.w - 1, it.y + it.h - 6, 6, "end");
}

function draw() {
  world.textContent = "";
  drawnK = view.k;
  if (!S?.frame) return;
  const page = { x: 0, y: 0, w: S.frame[0], h: S.frame[1] };
  box(el("rect", { class: "paper" }, world), page);
  const fr = images.get(S.frameId);
  if (fr) placeImage(fr, page, world, true);
  (S.sheets[S.cur]?.items || []).forEach(drawItem);
  drawOutline();
  if (dividing) (refs.get(S.frameId) || []).forEach((l, i) => {
    if (refLine(l)) drawLine(refLine(l), "pick").dataset.ref = i;
  });
  S.lines.forEach((l, i) => {
    drawLine(l, "div" + (i === selLine ? " sel" : ""));
    if (dividing) drawLine(l, "grab " + (l[2] ? "h" : "v")).dataset.line = i;
  });
}
// Title block line clipped to the usable area, or null if it is outside.
function refLine(l) {
  const b = bounds(), v = l.dir === "v";
  const a = Math.max(l.a, v ? b.y0 : b.x0), z = Math.min(l.b, v ? b.y1 : b.x1);
  if (z - a < 10 || l.at < (v ? b.x0 : b.y0) + 1 || l.at > (v ? b.x1 : b.y1) - 1) return null;
  const at = S.outline.map((p) => p[v ? 0 : 1]).find((c) => Math.abs(c - l.at) < 1.5) ?? l.at;   // the one of the outline
  return v ? [at, a, 0, z - a] : [a, at, z - a, 0];
}
// Vertical or horizontal depending on the drag; position and ends snap.
function newLine(p, q, ev) {
  const v = Math.abs(q.y - p.y) >= Math.abs(q.x - p.x);
  const a = snapDot([p.x, p.y], S.outline, ev).p, z = snapDot([q.x, q.y], S.outline, ev).p;
  const lo = Math.max(0, v ? Math.min(a[1], z[1]) : Math.min(a[0], z[0]));
  const hi = Math.min(S.frame[v ? 1 : 0], v ? Math.max(a[1], z[1]) : Math.max(a[0], z[0]));
  return v ? [a[0], lo, 0, hi - lo] : [lo, a[1], hi - lo, 0];
}
function removeLine(i) {
  selLine = -1;
  post({ type: "lines", lines: S.lines.filter((_, j) => j !== i) });
}

function drawOutline() {
  if (shaping || dividing) for (const l of refs.get(S.frameId) || []) {
    el("line", l.dir === "v" ? { class: "ref", x1: l.at, x2: l.at, y1: H() - l.a, y2: H() - l.b }
      : { class: "ref", y1: H() - l.at, y2: H() - l.at, x1: l.a, x2: l.b }, world);
  }
  const pts = S.outline, at = ([x, y]) => `${x},${H() - y}`;
  el("polygon", { class: "area" + (S.own ? " own" : ""), points: pts.map(at).join(" ") }, world);
  if (!shaping) return;
  pts.forEach((p, i) => {
    const q = pts[(i + 1) % pts.length];
    el("line", { class: "edge", x1: p[0], y1: H() - p[1], x2: q[0], y2: H() - q[1] }, world).dataset.edge = i;
  });
  pts.forEach((p, i) => {
    el("circle", { class: "dot" + (i === selDot ? " sel" : ""), cx: p[0], cy: H() - p[1], r: 6 / view.k }, world).dataset.dot = i;
  });
}
function removeDot(i) {
  if (S.outline.length <= 3) return;
  selDot = -1;
  post({ type: "contour", pts: S.outline.filter((_, j) => j !== i) });
}

function chrome() {
  const n = S.sheets.length, sh = S.sheets[S.cur];
  $("title").textContent = n ? tr("sheet_of", S.cur + 1, n, sh.num) : tr("no_sheets");
  $("prev").disabled = !n || S.cur <= 0;
  $("next").disabled = !n || S.cur >= n - 1;
  $("undo").disabled = !S.undo; $("redo").disabled = !S.redo;
  $("unlock").disabled = !S.sheets.some((s) => s.items.some((i) => i.lock));
  $("divide").disabled = $("contour").disabled = $("fit").disabled = !S.frame;
  $("contour").classList.toggle("on", shaping);
  $("reset").style.display = shaping ? "inline-block" : "none";
  $("reset").disabled = !S.own;
  svg.classList.toggle("shaping", shaping);
  $("divide").classList.toggle("on", dividing);
  svg.classList.toggle("dividing", dividing);
  const bad = S.sheets.flatMap((s, i) => s.items.filter((t) => t.err).map((t) => tr("problem", t.name, i + 1, t.err)));
  $("hint").className = !dividing && !shaping && bad.length ? "err" : "";
  $("hint").textContent = shaping
    ? tr("hint_contour")
    : dividing
    ? tr("hint_divide")
    : bad.length ? bad[0] + (bad.length > 1 ? "  " + tr("more", bad.length - 1) : "")
      : tr("hint");
}

// ---------------------------------------------------------------- mouse
const itemAt = (t) => {
  const g = t.closest?.(".item");
  return g ? S.sheets[S.cur].items.find((i) => i.key === +g.dataset.key) : null;
};

svg.addEventListener("pointerdown", (ev) => {
  hideMenu();
  if (!S?.frame || drag) return;
  const p = toMm(ev);
  if (ev.button === 1) {
    ev.preventDefault();
    drag = { kind: "pan", cx: ev.clientX, cy: ev.clientY, vx: view.x, vy: view.y };
  } else if (ev.button !== 0) return;
  else if (shaping) {
    const { dot, edge } = ev.target.dataset || {};
    const old = S.outline;
    if (edge !== undefined) {       // new point, on the side itself
      const a = old[+edge], b = old[(+edge + 1) % old.length], vx = b[0] - a[0], vy = b[1] - a[1];
      const t = Math.min(1, Math.max(0, ((p.x - a[0]) * vx + (p.y - a[1]) * vy) / (vx * vx + vy * vy)));
      const q = snapDot([a[0] + vx * t, a[1] + vy * t], old, ev).p;
      S.outline = [...old.slice(0, +edge + 1), q, ...old.slice(+edge + 1)];
      selDot = +edge + 1;
    } else selDot = dot === undefined ? -1 : +dot;
    draw();
    if (selDot < 0) return;
    drag = { kind: "dot", p, i: selDot, p0: [...S.outline[selDot]], old, moved: false, added: edge !== undefined };
  } else if (dividing) {
    const { line: i, ref } = ev.target.dataset || {};
    selLine = i === undefined ? -1 : +i;
    drag = i === undefined ? { kind: "line", p, l: null, ref }
      : { kind: "lmove", p, i: +i, l0: [...S.lines[+i]], moved: false };
    draw();
  } else {
    const it = itemAt(ev.target);
    if (!it) return;
    drag = { kind: "item", it, p, x0: it.x, y0: it.y, moved: false };
  }
  svg.setPointerCapture(ev.pointerId);
  $("tip").style.display = "none";
});

svg.addEventListener("pointermove", (ev) => {
  if (!S?.frame) return;
  if (!drag) return hover(ev);
  if (drag.kind === "pan") {
    view.x = drag.vx + ev.clientX - drag.cx; view.y = drag.vy + ev.clientY - drag.cy;
    return applyView();
  }
  const p = toMm(ev), dx = p.x - drag.p.x, dy = p.y - drag.p.y;
  if (!drag.moved && Math.hypot(dx, dy) * view.k < 3) return;
  drag.moved = true;
  if (drag.kind === "dot") {
    let q = [Math.min(S.frame[0], Math.max(0, drag.p0[0] + dx)), Math.min(S.frame[1], Math.max(0, drag.p0[1] + dy))];
    const s = snapDot(q, S.outline.filter((_, i) => i !== drag.i), ev);
    S.outline = S.outline.map((o, i) => (i === drag.i ? s.p : o));
    draw();
    guides(s);
    return;
  }
  if (drag.kind === "line") {
    drag.l = newLine(drag.p, p, ev);
    draw();
    return drawLine(drag.l, "div sel");
  }
  if (drag.kind === "lmove") {        // sideways only: keeps its length
    const [x, y, w, h] = drag.l0, v = !w;
    const q = snapDot(v ? [x + dx, y + h / 2] : [x + w / 2, y + dy], S.outline, ev).p;
    const at = Math.min(S.frame[v ? 0 : 1], Math.max(0, q[v ? 0 : 1]));
    S.lines[drag.i] = v ? [at, y, 0, h] : [x, at, w, 0];
    return draw();
  }
  const it = drag.it, others = S.sheets[S.cur].items.filter((o) => o !== it);
  const raw = { x: drag.x0 + dx, y: drag.y0 + dy, w: it.w, h: it.h };
  const s = ev.altKey ? { x: raw.x, y: raw.y, gx: null, gy: null }
    : snap(raw, others, bounds(), S.gap, 7 / view.k, [...S.outline, ...S.lines.flatMap(ends)]);
  it.x = s.x; it.y = s.y;
  it.err = !inside(it, S.outline) || others.some((o) => hits(it, o)) ? tr("no_room") : "";
  draw();
  guides(s);
});
const snapDot = (q, others, ev) =>
  (ev.altKey ? { p: q } : snapPoint(q, others, 8 / view.k, refs.get(S.frameId)));
function guides({ gx = null, gy = null }) {
  if (gx !== null) el("line", { class: "guide", x1: gx, x2: gx, y1: 0, y2: H() }, world);
  if (gy !== null) el("line", { class: "guide", x1: 0, x2: S.frame[0], y1: H() - gy, y2: H() - gy }, world);
}

function endDrag(cancel) {
  const d = drag;
  drag = null;
  if (!d || d.kind === "pan") return;
  if (cancel) {
    if (d.kind === "item") { d.it.x = d.x0; d.it.y = d.y0; d.it.err = ""; }
    if (d.kind === "lmove") S.lines[d.i] = d.l0;
    if (d.kind === "dot") { S.outline = d.old; selDot = -1; }
  } else if (d.kind === "item" && d.moved) post({ type: "move", key: d.it.key, x: d.it.x, y: d.it.y });
  else if (d.kind === "dot" && (d.moved || d.added)) post({ type: "contour", pts: S.outline });
  else if (d.kind === "lmove" && d.moved) post({ type: "lines", lines: S.lines });
  else if (d.kind === "line") {
    const l = d.l || (d.ref !== undefined ? refLine(refs.get(S.frameId)[+d.ref]) : null);
    if (l && l[2] + l[3] > 10) post({ type: "lines", lines: [...S.lines, l] });
  }
  draw();
}
svg.addEventListener("pointerup", () => endDrag(false));
svg.addEventListener("pointercancel", () => endDrag(true));

svg.addEventListener("wheel", (ev) => {
  ev.preventDefault();
  const b = svg.getBoundingClientRect(), mx = ev.clientX - b.left, my = ev.clientY - b.top;
  const k = Math.min(60, Math.max(0.05, view.k * Math.exp(-ev.deltaY * 0.0015))), f = k / view.k;
  view = { x: mx - (mx - view.x) * f, y: my - (my - view.y) * f, k };
  applyView();
  if (!drag && (k > drawnK * 1.4 || k < drawnK / 1.4)) draw();   // another resolution
}, { passive: false });
svg.addEventListener("dblclick", (ev) => { if (!itemAt(ev.target)) fit(); });

function hover(ev) {
  const it = itemAt(ev.target), t = $("tip");
  if (!it) { t.style.display = "none"; return; }
  t.textContent = `${it.name} · ${it.w.toFixed(0)} × ${it.h.toFixed(0)} mm` +
    (it.scale ? ` · 1:${it.scale}` : "") + (it.err ? ` · ${it.err}` : "");
  t.style.display = "block";
  t.style.left = Math.min(ev.clientX + 14, innerWidth - t.offsetWidth - 4) + "px";
  t.style.top = Math.min(ev.clientY + 14, innerHeight - t.offsetHeight - 4) + "px";
}
svg.addEventListener("pointerleave", () => { $("tip").style.display = "none"; });

// ---------------------------------------------------------------- menu
function hideMenu() { $("menu").style.display = "none"; }
addEventListener("contextmenu", (ev) => {
  ev.preventDefault();
  hideMenu();
  if (shaping && !drag && ev.target.dataset?.dot !== undefined) return removeDot(+ev.target.dataset.dot);
  if (dividing && !drag && ev.target.dataset?.line !== undefined) return removeLine(+ev.target.dataset.line);
  if (drag || dividing || shaping || !S?.frame) return;
  const it = itemAt(ev.target);
  if (!it) return;
  const m = $("menu");
  m.textContent = "";
  const add = (label, msg) => {
    const b = document.createElement("button");
    b.textContent = label;
    b.onclick = () => { hideMenu(); post(msg); };
    m.appendChild(b);
  };
  const has = (s) => it.kind === "legend" && s.items.some((o) => o.vid === it.vid);
  if (it.kind === "legend" && !S.sheets.every(has)) {
    const ask = (label, same) => { add(label); m.lastChild.onclick = () => { hideMenu(); askSheets(it, same, has); }; };
    ask(tr("repeat_free"), false);
    ask(tr("repeat_same"), true);
  }
  S.sheets.forEach((s, i) => { if (i !== S.cur && !has(s)) add(tr("send", i + 1, s.num), { type: "send", key: it.key, sheet: i }); });
  add(tr("send_new"), { type: "send", key: it.key, sheet: -1 });
  if (it.lock) add(tr("release"), { type: "unlock", key: it.key });
  add(tr("remove"), { type: "remove", key: it.key });
  m.style.display = "block";
  m.style.left = Math.min(ev.clientX, innerWidth - m.offsetWidth - 4) + "px";
  m.style.top = Math.min(ev.clientY, innerHeight - m.offsetHeight - 4) + "px";
});
addEventListener("pointerdown", (ev) => { if (!ev.target.closest("#menu")) hideMenu(); });

// ---------------------------------------------------------------- repeat legend
// List of sheets with checkboxes: tick several and copy in one go.
function askSheets(it, same, has) {
  const list = $("pickList"), ok = $("pickOk");
  let last = -1;
  $("pickTitle").textContent = tr(same ? "pick_same" : "pick_free", it.name);
  list.textContent = "";
  S.sheets.forEach((s, i) => {
    const row = document.createElement("label"), c = document.createElement("input");
    c.type = "checkbox"; c.value = i; c.disabled = has(s);
    c.onclick = (ev) => {             // Shift = the whole range
      if (ev.shiftKey && last >= 0) boxes().forEach((b) => {
        if (+b.value >= Math.min(last, i) && +b.value <= Math.max(last, i)) b.checked = c.checked;
      });
      last = i; count();
    };
    row.append(c, `${i + 1} · ${s.num}${s.name ? " · " + s.name : ""}${c.disabled ? " " + tr("pick_here") : ""}`);
    list.appendChild(row);
  });
  const boxes = () => [...list.querySelectorAll("input:enabled")];
  const chosen = () => boxes().filter((b) => b.checked).map((b) => +b.value);
  const count = () => { const n = chosen().length; ok.disabled = !n; ok.textContent = n ? tr("repeat_n", n) : tr("repeat"); };
  const all = (on) => { boxes().forEach((b) => { b.checked = on; }); count(); };
  $("pickAll").onclick = () => all(true);
  $("pickNone").onclick = () => all(false);
  ok.onclick = () => { const sheets = chosen(); hidePick(); post({ type: "repeat", key: it.key, sheets, same }); };
  count();
  $("pick").style.display = "flex";
}
function hidePick() { $("pick").style.display = "none"; }
$("pickNo").onclick = hidePick;
$("pick").addEventListener("pointerdown", (ev) => { if (ev.target === $("pick")) hidePick(); });

// ---------------------------------------------------------------- buttons
$("prev").onclick = () => post({ type: "sheet", i: S.cur - 1 });
$("next").onclick = () => post({ type: "sheet", i: S.cur + 1 });
$("undo").onclick = () => post({ type: "undo" });
$("redo").onclick = () => post({ type: "redo" });
$("unlock").onclick = () => post({ type: "unlock" });
$("fit").onclick = fit;
const setMode = (div, shape) => { dividing = div; shaping = shape; selLine = selDot = -1; chrome(); draw(); };
$("divide").onclick = () => setMode(!dividing, false);
$("contour").onclick = () => setMode(false, !shaping);
$("reset").onclick = () => { selDot = -1; post({ type: "contour", pts: null }); };

addEventListener("keydown", (ev) => {
  if (!S) return;
  const k = ev.key.toLowerCase();
  if ($("pick").style.display === "flex") { if (ev.key === "Escape") hidePick(); return; }
  if (ev.key === "Escape") {
    hideMenu();
    if (drag) endDrag(true);
    else if (dividing || shaping) setMode(false, false);
  } else if (drag) return;
  else if (ev.ctrlKey && k === "z") { ev.preventDefault(); if (S.undo) post({ type: "undo" }); }
  else if (ev.ctrlKey && k === "y") { ev.preventDefault(); if (S.redo) post({ type: "redo" }); }
  else if (ev.key === "Delete" && shaping && selDot >= 0) removeDot(selDot);
  else if (ev.key === "Delete" && dividing && selLine >= 0) removeLine(selLine);
});
new ResizeObserver(fit).observe(svg);

// ---------------------------------------------------------------- messages
function setLanguage(m) {
  texts = m.texts;
  document.documentElement.lang = m.code;
  document.querySelectorAll("[data-t]").forEach((e) => { e.textContent = tr(e.dataset.t); });
  document.querySelectorAll("[data-tip]").forEach((e) => { e.title = tr(e.dataset.tip); });
  hideMenu();
  hidePick();
  $("tip").style.display = "none";
  if (S) chrome();
  else $("title").textContent = tr("no_sheets");
}
function receive(m) {
  if (m.type === "lang") setLanguage(m);
  else if (m.type === "state") {
    if (drag) endDrag(true);
    S = m;
    hidePick();                     // the sheets may have changed
    if (selLine >= S.lines.length) selLine = -1;
    if (selDot >= S.outline.length) selDot = -1;
    chrome(); draw();
    const id = S.frame ? S.frame.join("x") : "";
    if (id !== fitted) { fitted = id; fit(); }
  } else if (m.type === "image") loadImage(m.id, m.src).catch((e) => console.warn(m.id, e));
  else if (m.type === "table") { tables.set(m.id, m.table); if (S) draw(); }
  else if (m.type === "forget") { [...images.keys()].forEach(dropImage); tables.clear(); if (S) draw(); }
}
window.chrome?.webview?.addEventListener("message", (e) => receive(e.data));
window.__receive = receive;      // browser tests
post({ type: "ready" });
