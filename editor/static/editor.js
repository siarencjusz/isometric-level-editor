"use strict";
// Isometric level editor. No dependencies, no build step.
// Level format and asset manifest are documented in README.md.

const $ = (id) => document.getElementById(id);
const EMPTY = ".";
const ENTITIES = "entities";
const RESERVED = new Set(["type", "x", "y"]);
// Characters usable in layer rows (no quotes/backslash/space, "." = empty).
const CHAR_POOL = "#abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789!$%&*+-/:;<=>?@^_~|()[]{}";
const MARGIN = 24;
const HEADROOM = 112; // room above the map for tall sprites

const S = {
  manifest: null, levels: [], images: {}, tw: 64, th: 32,
  level: null,           // {name, width, height, layers: {name: [[assetId|null]]}, entities: [], legend: {}}
  activeLayer: null, brush: {}, entityType: null, selected: null,
  hidden: new Set(), hover: null, painting: 0, dragging: null, pan: null, space: false,
  dirty: false, zoom: 2, grid: true, doorsOpen: false,
  layerDefs: [],         // [{name, edge?: "ne"|"nw"}] from the manifest
};
const canvas = $("canvas");
const ctx = canvas.getContext("2d");

// ---------------------------------------------------------------- server

async function api(method, url, body) {
  const r = await fetch(url, {
    method,
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || `${method} ${url}: ${r.status}`);
  return data;
}

function status(msg, cls = "") {
  const el = $("status");
  el.textContent = msg;
  el.className = cls;
}

function markDirty(d = true) {
  S.dirty = d;
  status(`${S.level.name}${d ? " — unsaved changes" : " — saved"}`, d ? "dirty" : "");
}

// ---------------------------------------------------------------- assets

function assetPaths() {
  const m = S.manifest;
  const files = new Set(Object.values(m.sheets || {}).map((s) => s.file));
  for (const a of Object.values(m.assets)) if (a.file) files.add(a.file);
  return [...files];
}

function loadImages() {
  return Promise.all(assetPaths().map((file) => new Promise((resolve) => {
    const img = new Image();
    img.onload = () => { S.images[file] = img; resolve(); };
    img.onerror = () => { console.warn("missing image", file); resolve(); };
    img.src = "/assets/" + file.split("/").map(encodeURIComponent).join("/");
  })));
}

// Which state of a multi-state asset (e.g. a door) to show.
function stateOf(a) {
  const names = Object.keys(a.states);
  return S.doorsOpen && names.includes("open") ? "open" : names[0];
}

// Resolve an asset id to {img, sx, sy, sw, sh, ax, ay} or null.
function frameOf(id) {
  let a = S.manifest.assets[id];
  if (!a) return null;
  if (a.states) a = { ...a, ...a.states[stateOf(a)] };
  let img, sx = 0, sy = 0, sw, sh;
  if (a.file) {
    img = S.images[a.file];
    if (!img) return null;
    [sw, sh] = [img.width, img.height];
  } else {
    const sheet = (S.manifest.sheets || {})[a.sheet];
    img = sheet && S.images[sheet.file];
    if (!img) return null;
    if (a.rect) [sx, sy, sw, sh] = a.rect;
    else {
      [sw, sh] = sheet.grid;
      [sx, sy] = [a.cell[0] * sw, a.cell[1] * sh];
    }
  }
  const [ax, ay] = a.anchor || [sw / 2, sh - S.th / 2];
  return { img, sx, sy, sw, sh, ax, ay };
}

// ---------------------------------------------------------------- format

function layerDef(name) {
  return S.layerDefs.find((l) => l.name === name) || { name };
}

function manifestLayers() {
  return S.layerDefs.map((l) => l.name);
}

function layerNames() {
  const names = manifestLayers();
  for (const n of Object.keys(S.level?.layers || {})) if (!names.includes(n)) names.push(n);
  return names;
}

function emptyGrid(w, h) {
  return Array.from({ length: h }, () => Array(w).fill(null));
}

function decode(data) {
  if (data.format !== 1) throw new Error(`unsupported level format: ${data.format}`);
  const [w, h] = data.size;
  const legend = data.legend || {};
  const names = [...new Set([...manifestLayers(), ...Object.keys(data.layers || {})])];
  const layers = {};
  for (const ln of names) {
    const rows = (data.layers || {})[ln] || [];
    layers[ln] = Array.from({ length: h }, (_, y) => Array.from({ length: w }, (_, x) => {
      const c = (rows[y] || "")[x];
      return !c || c === EMPTY ? null : (legend[c] ?? `unknown:${c}`);
    }));
  }
  return { name: data.name, width: w, height: h, layers, legend, entities: structuredClone(data.entities || []) };
}

function encode(lv) {
  const used = new Set();
  for (const grid of Object.values(lv.layers)) for (const row of grid) for (const id of row) if (id) used.add(id);

  // Keep characters stable across saves so diffs stay small.
  const charOf = {}, taken = new Set([EMPTY]);
  for (const [c, id] of Object.entries(lv.legend || {})) {
    if (used.has(id) && !(id in charOf) && !taken.has(c)) { charOf[id] = c; taken.add(c); }
  }
  for (const id of [...used].sort()) {
    if (id in charOf) continue;
    const c = [id[0], id[0].toUpperCase(), ...CHAR_POOL].find((c) => CHAR_POOL.includes(c) && !taken.has(c));
    if (!c) throw new Error(`too many distinct assets in one level (max ${CHAR_POOL.length})`);
    charOf[id] = c; taken.add(c);
  }
  const legend = Object.fromEntries(
    Object.entries(charOf).map(([id, c]) => [c, id]).sort((a, b) => (a[1] < b[1] ? -1 : 1))); // codepoint order, same as Python sorted()
  const layers = {};
  for (const [ln, grid] of Object.entries(lv.layers)) {
    layers[ln] = grid.map((row) => row.map((id) => (id ? charOf[id] : EMPTY)).join(""));
  }
  const entities = lv.entities.map(({ type, x, y, ...props }) => ({ type, x, y, ...props }));
  return { format: 1, name: lv.name, size: [lv.width, lv.height], legend, layers, entities };
}

// ---------------------------------------------------------------- geometry

function origin() {
  return { ox: MARGIN + S.level.height * S.tw / 2, oy: MARGIN + HEADROOM };
}

// Top vertex of the tile diamond.
function tileTop(x, y) {
  const { ox, oy } = origin();
  return [ox + (x - y) * S.tw / 2, oy + (x + y) * S.th / 2];
}

function pick(mx, my) {
  const { ox, oy } = origin();
  const u = (mx - ox) / (S.tw / 2), v = (my - oy) / (S.th / 2);
  const x = Math.floor((u + v) / 2), y = Math.floor((v - u) / 2);
  return x >= 0 && y >= 0 && x < S.level.width && y < S.level.height ? { x, y } : null;
}

function diamondPath(x, y, inset = 0) {
  const [tx, ty] = tileTop(x, y);
  const hw = S.tw / 2 - inset, hh = S.th / 2 - inset / 2, cy = ty + S.th / 2;
  ctx.beginPath();
  ctx.moveTo(tx, cy - hh); ctx.lineTo(tx + hw, cy); ctx.lineTo(tx, cy + hh); ctx.lineTo(tx - hw, cy);
  ctx.closePath();
}

// ---------------------------------------------------------------- render

function resizeCanvas() {
  const { width: w, height: h } = S.level;
  canvas.width = 2 * MARGIN + (w + h) * S.tw / 2;
  canvas.height = 2 * MARGIN + HEADROOM + (w + h) * S.th / 2;
  canvas.style.width = canvas.width * S.zoom + "px";
  canvas.style.height = canvas.height * S.zoom + "px";
}

function drawAsset(id, x, y, alpha = 1) {
  const f = frameOf(id);
  ctx.globalAlpha = alpha;
  if (!f) {
    diamondPath(x, y, 4);
    ctx.fillStyle = "#f0f";
    ctx.fill();
  } else {
    const [tx, ty] = tileTop(x, y);
    ctx.drawImage(f.img, f.sx, f.sy, f.sw, f.sh, tx - f.ax, ty + S.th / 2 - f.ay, f.sw, f.sh);
  }
  ctx.globalAlpha = 1;
}

function drawEntity(e) {
  const def = S.manifest.entities?.[e.type] || {};
  const [tx, ty] = tileTop(e.x, e.y);
  diamondPath(e.x, e.y, 8);
  ctx.globalAlpha = 0.75;
  ctx.fillStyle = def.color || "#888";
  ctx.fill();
  ctx.globalAlpha = 1;
  ctx.lineWidth = e === S.selected ? 2 : 1;
  ctx.strokeStyle = e === S.selected ? "#fff" : "#000";
  ctx.stroke();
  ctx.fillStyle = "#fff";
  ctx.font = "bold 10px system-ui";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  const extra = def.auto_increment && e[def.auto_increment] !== undefined ? e[def.auto_increment] : "";
  ctx.fillText((def.label || e.type[0].toUpperCase()) + extra, tx, ty + S.th / 2);
}

function draw() {
  if (!S.level) return;
  const lv = S.level;
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  ctx.imageSmoothingEnabled = false;

  // The first layer is the ground: drawn flat, before everything else.
  const [ground, ...rest] = layerNames();
  if (!S.hidden.has(ground)) {
    lv.layers[ground].forEach((row, y) => row.forEach((id, x) => id && drawAsset(id, x, y)));
  }
  if (S.grid) {
    ctx.strokeStyle = "rgba(255,255,255,0.12)";
    ctx.lineWidth = 1;
    for (let y = 0; y < lv.height; y++) for (let x = 0; x < lv.width; x++) { diamondPath(x, y); ctx.stroke(); }
  }

  // Everything else is depth-sorted (back to front by x+y).
  const items = [];
  rest.forEach((ln, li) => {
    if (S.hidden.has(ln)) return;
    const bias = layerDef(ln).edge ? -0.25 : 0; // walls on a tile's back edges sit behind its contents
    lv.layers[ln].forEach((row, y) => row.forEach((id, x) => {
      if (id) items.push({ d: x + y + bias, o: li, fn: () => drawAsset(id, x, y) });
    }));
  });
  if (!S.hidden.has(ENTITIES)) {
    for (const e of lv.entities) items.push({ d: e.x + e.y + 0.5, o: rest.length, fn: () => drawEntity(e) });
  }
  items.sort((a, b) => a.d - b.d || a.o - b.o).forEach((i) => i.fn());

  if (S.hover) {
    const { x, y } = S.hover;
    if (S.activeLayer !== ENTITIES && S.brush[S.activeLayer]) drawAsset(S.brush[S.activeLayer], x, y, 0.5);
    const edge = S.activeLayer !== ENTITIES && layerDef(S.activeLayer).edge;
    if (edge) {
      // highlight the tile's back edge the wall will sit on
      const [tx, ty] = tileTop(x, y);
      diamondPath(x, y);
      ctx.strokeStyle = "rgba(122,162,255,0.35)";
      ctx.lineWidth = 1;
      ctx.stroke();
      ctx.beginPath();
      ctx.moveTo(tx, ty);
      ctx.lineTo(tx + (edge === "ne" ? 1 : -1) * S.tw / 2, ty + S.th / 2);
      ctx.lineWidth = 3;
    } else diamondPath(x, y);
    ctx.strokeStyle = "#7aa2ff";
    ctx.lineWidth = edge ? 3 : 2;
    ctx.stroke();
  }
}

// ---------------------------------------------------------------- UI panels

function buildLayers() {
  const box = $("layers");
  box.innerHTML = "";
  [...layerNames(), ENTITIES].forEach((ln, i) => {
    const row = document.createElement("div");
    row.className = "layer" + (ln === S.activeLayer ? " active" : "");
    const eye = document.createElement("input");
    eye.type = "checkbox";
    eye.checked = !S.hidden.has(ln);
    eye.title = "visible";
    eye.onclick = (ev) => {
      ev.stopPropagation();
      eye.checked ? S.hidden.delete(ln) : S.hidden.add(ln);
      draw();
    };
    const name = document.createElement("span");
    name.className = "name";
    const edge = ln !== ENTITIES && layerDef(ln).edge;
    name.textContent = `${i + 1}. ${ln}${edge ? ` (${edge} edge)` : ""}`;
    row.append(eye, name);
    row.onclick = () => setLayer(ln);
    box.append(row);
  });
}

function setLayer(ln) {
  S.activeLayer = ln;
  buildLayers();
  buildPalette();
  draw();
}

function swatch(label, active, onclick, visual) {
  const el = document.createElement("div");
  el.className = "swatch" + (active ? " active" : "");
  el.title = label;
  el.append(visual, document.createTextNode(label));
  el.onclick = onclick;
  return el;
}

function thumb(id) {
  const c = document.createElement("canvas");
  c.width = c.height = 48;
  const f = frameOf(id);
  const g = c.getContext("2d");
  g.imageSmoothingEnabled = false;
  if (f) {
    const s = Math.min(48 / f.sw, 48 / f.sh, 1);
    g.drawImage(f.img, f.sx, f.sy, f.sw, f.sh, (48 - f.sw * s) / 2, 48 - f.sh * s, f.sw * s, f.sh * s);
  } else {
    g.fillStyle = "#f0f";
    g.fillRect(12, 12, 24, 24);
  }
  return c;
}

function buildPalette() {
  const box = $("palette");
  box.innerHTML = "";
  if (S.activeLayer === ENTITIES) {
    $("paletteTitle").textContent = "Entity types";
    for (const [type, def] of Object.entries(S.manifest.entities || {})) {
      const chip = document.createElement("div");
      chip.className = "chip";
      chip.style.background = def.color || "#888";
      chip.textContent = def.label || type[0].toUpperCase();
      box.append(swatch(type, type === S.entityType, () => { S.entityType = type; buildPalette(); }, chip));
    }
    return;
  }
  $("paletteTitle").textContent = `Assets — ${S.activeLayer}`;
  for (const [id, a] of Object.entries(S.manifest.assets)) {
    if (a.layer !== S.activeLayer) continue;
    box.append(swatch(id, id === S.brush[S.activeLayer], () => {
      S.brush[S.activeLayer] = id;
      buildPalette();
    }, thumb(id)));
  }
  if (!box.children.length) box.textContent = "No assets for this layer in assets.json.";
}

function buildEntityPanel() {
  const panel = $("entityPanel"), box = $("entityProps");
  const e = S.selected;
  panel.hidden = !e;
  box.innerHTML = "";
  if (!e) return;

  const field = (key, value, onchange) => {
    const label = document.createElement("label");
    const span = document.createElement("span");
    span.textContent = key;
    const input = document.createElement("input");
    if (typeof value === "boolean") { input.type = "checkbox"; input.checked = value; }
    else { input.type = typeof value === "number" ? "number" : "text"; input.value = value; }
    input.onchange = () => {
      const v = input.type === "checkbox" ? input.checked : input.type === "number" ? Number(input.value) : input.value;
      onchange(v);
      markDirty();
      draw();
    };
    label.append(span, input);
    box.append(label);
    return input;
  };

  const title = document.createElement("div");
  title.innerHTML = `<b>${e.type}</b>`;
  box.append(title);
  field("x", e.x, (v) => { e.x = clamp(v, 0, S.level.width - 1); buildEntityPanel(); });
  field("y", e.y, (v) => { e.y = clamp(v, 0, S.level.height - 1); buildEntityPanel(); });
  for (const key of Object.keys(e)) {
    if (!RESERVED.has(key)) field(key, e[key], (v) => { e[key] = v; });
  }

  const row = document.createElement("div");
  row.className = "row";
  const keyIn = document.createElement("input");
  keyIn.placeholder = "new property";
  keyIn.style.flex = "1";
  const add = document.createElement("button");
  add.textContent = "Add";
  add.onclick = () => {
    const k = keyIn.value.trim();
    if (!k || RESERVED.has(k) || k in e) return;
    e[k] = "";
    markDirty();
    buildEntityPanel();
  };
  const del = document.createElement("button");
  del.textContent = "Delete entity";
  del.onclick = deleteSelected;
  row.append(keyIn, add, del);
  box.append(row);
}

function clamp(v, lo, hi) {
  return Math.max(lo, Math.min(hi, Math.round(v) || 0));
}

function buildLevelSelect() {
  const sel = $("levelSelect");
  sel.innerHTML = "";
  const names = [...new Set([...S.levels, S.level?.name].filter(Boolean))].sort();
  for (const n of names) sel.append(new Option(n, n, false, n === S.level?.name));
}

function refreshAll() {
  $("wInput").value = S.level.width;
  $("hInput").value = S.level.height;
  S.selected = null;
  resizeCanvas();
  buildLevelSelect();
  buildLayers();
  buildPalette();
  buildEntityPanel();
  draw();
}

// ---------------------------------------------------------------- editing

function entityAt(x, y) {
  for (let i = S.level.entities.length - 1; i >= 0; i--) {
    const e = S.level.entities[i];
    if (e.x === x && e.y === y) return e;
  }
  return null;
}

function placeEntity(x, y) {
  const type = S.entityType;
  const def = S.manifest.entities?.[type];
  if (!def) return;
  const ents = S.level.entities;
  if (def.unique) {
    const existing = ents.find((e) => e.type === type);
    if (existing) { Object.assign(existing, { x, y }); return existing; }
  }
  const e = { type, x, y, ...structuredClone(def.props || {}) };
  const inc = def.auto_increment;
  if (inc) {
    const nums = ents.filter((o) => o.type === type && typeof o[inc] === "number").map((o) => o[inc]);
    e[inc] = nums.length ? Math.max(...nums) + 1 : (def.props?.[inc] ?? 1);
  }
  ents.push(e);
  return e;
}

function deleteSelected() {
  if (!S.selected) return;
  S.level.entities = S.level.entities.filter((e) => e !== S.selected);
  S.selected = null;
  buildEntityPanel();
  markDirty();
  draw();
}

function applyAt(tile, mode, isDown) {
  if (!tile) return;
  const { x, y } = tile;
  if (S.activeLayer === ENTITIES) {
    if (!isDown) {
      if (S.dragging && (S.dragging.x !== x || S.dragging.y !== y)) {
        Object.assign(S.dragging, { x, y });
        markDirty();
        buildEntityPanel();
      }
      return;
    }
    const hit = entityAt(x, y);
    if (mode === 2) {
      if (hit) { S.selected = hit; deleteSelected(); }
      return;
    }
    if (hit) S.selected = hit;
    else if (S.entityType) { S.selected = placeEntity(x, y); markDirty(); }
    else S.selected = null;
    S.dragging = S.selected;
    buildEntityPanel();
    return;
  }
  const grid = S.level.layers[S.activeLayer];
  const value = mode === 1 ? S.brush[S.activeLayer] || null : null;
  if (mode === 1 && !value) return status("Pick an asset from the palette first.", "error");
  if (grid[y][x] !== value) { grid[y][x] = value; markDirty(); }
}

function resizeLevel(w, h) {
  const lv = S.level;
  for (const ln of Object.keys(lv.layers)) {
    const old = lv.layers[ln];
    lv.layers[ln] = Array.from({ length: h }, (_, y) => Array.from({ length: w }, (_, x) => old[y]?.[x] ?? null));
  }
  lv.entities = lv.entities.filter((e) => e.x < w && e.y < h);
  lv.width = w;
  lv.height = h;
  refreshAll();
  markDirty();
}

// ---------------------------------------------------------------- level I/O

function confirmDiscard() {
  return !S.dirty || confirm("Discard unsaved changes?");
}

async function openLevel(name) {
  S.level = decode(await api("GET", `/api/levels/${encodeURIComponent(name)}`));
  S.level.name = name; // file name is the source of truth
  refreshAll();
  markDirty(false);
}

function newLevel(name, w, h) {
  const layers = {};
  for (const ln of manifestLayers()) layers[ln] = emptyGrid(w, h);
  S.level = { name, width: w, height: h, layers, legend: {}, entities: [] };
  refreshAll();
  markDirty(true);
}

async function save() {
  try {
    const data = encode(S.level);
    await api("PUT", `/api/levels/${encodeURIComponent(S.level.name)}`, data);
    S.level.legend = data.legend;
    if (!S.levels.includes(S.level.name)) S.levels.push(S.level.name);
    buildLevelSelect();
    markDirty(false);
  } catch (err) {
    status(`Save failed: ${err.message}`, "error");
  }
}

// ---------------------------------------------------------------- events

function canvasPoint(ev) {
  const r = canvas.getBoundingClientRect();
  return pick((ev.clientX - r.left) * canvas.width / r.width, (ev.clientY - r.top) * canvas.height / r.height);
}

function bindEvents() {
  canvas.addEventListener("contextmenu", (ev) => ev.preventDefault());
  const view = $("view");
  canvas.addEventListener("mousedown", (ev) => {
    if (ev.button === 1 || (ev.button === 0 && S.space)) {   // pan: middle drag or Space+drag
      ev.preventDefault();
      S.pan = { x: ev.clientX, y: ev.clientY, left: view.scrollLeft, top: view.scrollTop };
      canvas.style.cursor = "grabbing";
      return;
    }
    S.painting = ev.button === 2 ? 2 : ev.button === 0 ? 1 : 0;
    if (S.painting) applyAt(canvasPoint(ev), S.painting, true);
    draw();
  });
  canvas.addEventListener("mousemove", (ev) => {
    const t = canvasPoint(ev);
    const changed = (t?.x !== S.hover?.x) || (t?.y !== S.hover?.y);
    S.hover = t;
    if (S.painting && changed) applyAt(t, S.painting, false);
    if (changed) draw();
  });
  canvas.addEventListener("mouseleave", () => { S.hover = null; draw(); });
  window.addEventListener("mousemove", (ev) => {
    if (!S.pan) return;
    view.scrollLeft = S.pan.left - (ev.clientX - S.pan.x);
    view.scrollTop = S.pan.top - (ev.clientY - S.pan.y);
  });
  window.addEventListener("mouseup", () => {
    S.painting = 0;
    S.dragging = null;
    S.pan = null;
    canvas.style.cursor = S.space ? "grab" : "";
  });
  window.addEventListener("keyup", (ev) => {
    if (ev.code === "Space") { S.space = false; if (!S.pan) canvas.style.cursor = ""; }
  });

  window.addEventListener("keydown", (ev) => {
    if ((ev.ctrlKey || ev.metaKey) && ev.key === "s") { ev.preventDefault(); save(); return; }
    if (ev.target.matches("input, select, textarea")) return;
    if (ev.code === "Space") {
      ev.preventDefault();   // don't scroll the page
      S.space = true;
      if (!S.pan) canvas.style.cursor = "grab";
      return;
    }
    if (ev.key === "Delete" || ev.key === "Backspace") deleteSelected();
    const n = Number(ev.key);
    const all = [...layerNames(), ENTITIES];
    if (n >= 1 && n <= all.length) setLayer(all[n - 1]);
  });
  window.addEventListener("beforeunload", (ev) => { if (S.dirty) ev.preventDefault(); });

  $("saveBtn").onclick = save;
  $("newBtn").onclick = () => {
    if (!confirmDiscard()) return;
    const name = prompt("Level name (letters, digits, _ and -):", "level_" + String(S.levels.length + 1).padStart(2, "0"));
    if (!name) return;
    if (!/^[A-Za-z0-9_-]+$/.test(name)) return alert("Invalid name.");
    if (S.levels.includes(name)) return alert("A level with that name already exists.");
    newLevel(name, Number($("wInput").value) || 10, Number($("hInput").value) || 10);
  };
  $("levelSelect").onchange = async (ev) => {
    if (!confirmDiscard()) { ev.target.value = S.level.name; return; }
    try { await openLevel(ev.target.value); } catch (err) { status(err.message, "error"); }
  };
  $("resizeBtn").onclick = () => {
    const w = clamp(Number($("wInput").value), 1, 128), h = clamp(Number($("hInput").value), 1, 128);
    if (w < S.level.width || h < S.level.height) {
      if (!confirm("Shrinking crops tiles and entities outside the new size. Continue?")) return;
    }
    resizeLevel(w, h);
  };
  $("zoomSelect").onchange = (ev) => { S.zoom = Number(ev.target.value); resizeCanvas(); draw(); };
  $("gridToggle").onchange = (ev) => { S.grid = ev.target.checked; draw(); };
  $("doorsToggle").onchange = (ev) => { S.doorsOpen = ev.target.checked; buildPalette(); draw(); };
}

async function init() {
  try {
    const p = await api("GET", "/api/project");
    S.manifest = p.manifest;
    S.levels = p.levels;
    [S.tw, S.th] = S.manifest.tile || [64, 32];
    S.layerDefs = S.manifest.layers.map((l) => (typeof l === "string" ? { name: l } : l));
    await loadImages();
    S.activeLayer = manifestLayers()[0];
    S.entityType = Object.keys(S.manifest.entities || {})[0] || null;
    for (const ln of manifestLayers()) {
      S.brush[ln] = Object.keys(S.manifest.assets).find((id) => S.manifest.assets[id].layer === ln) || null;
    }
    bindEvents();
    if (S.levels.length) await openLevel(S.levels[0]);
    else newLevel("level_01", 10, 10);
  } catch (err) {
    status(err.message, "error");
    console.error(err);
  }
}

init();
