// The home screen: where widgets sit, how they are moved, and the one-second heartbeat they share.
import { S, $, h, icon, call, act, on, fire, listen, set, toast, alertCards } from "./core.js";
import { wall, tone, glaze } from "./glass.js";
import { KINDS } from "./widgets.js";

const home = $("home"), live = new Map();  // widget id -> what is on the screen
export const grid = { gap: 14, cols: 16, rows: 9, x: 0, y: 0, sx: 114, sy: 114 };
export let editing = false, chosen = null;
export let misfits = [];

// -- the grid. Widgets keep their distance to the left, middle or right, so a different monitor does not scatter them. --
function measure() {
  const s = S.config.look.scale / 100, W = innerWidth, H = innerHeight, pad = Math.max(14, Math.min(W, H) * .022);
  const pitch = Math.max(74, Math.min(138, (H - pad * 2) / 9, (W - pad * 2) / 16)) * s;
  const g = grid.gap = Math.round(pitch * .13);
  grid.cols = Math.max(4, Math.floor((W - pad * 2 + g) / pitch)); grid.rows = Math.max(3, Math.floor((H - pad * 2 + g) / pitch));
  grid.x = grid.y = pad; grid.sx = (W - pad * 2 + g) / grid.cols; grid.sy = (H - pad * 2 + g) / grid.rows;  // cells stretch a little, so the grid always reaches every edge
  document.documentElement.style.setProperty("--u", Math.max(.84, Math.min(1.3, pitch / 108)).toFixed(3));
}
const col = w => w.a === "l" ? w.x : w.a === "r" ? grid.cols - w.x - w.w : Math.round((grid.cols - w.w) / 2) + w.x;
function anchor(w, c) {  // the other way round: remember the nearest side
  const mid = c + w.w / 2, third = grid.cols / 3;
  w.a = mid < third ? "l" : mid > third * 2 ? "r" : "c";
  w.x = w.a === "l" ? c : w.a === "r" ? grid.cols - c - w.w : c - Math.round((grid.cols - w.w) / 2);
}
const box = p => ({ x: Math.round(grid.x + p.c * grid.sx), y: Math.round(grid.y + p.r * grid.sy), w: Math.round(p.w * grid.sx - grid.gap), h: Math.round(p.h * grid.sy - grid.gap) });
const clash = (a, b) => a.c < b.c + b.w && b.c < a.c + a.w && a.r < b.r + b.h && b.r < a.r + a.h;
const free = (p, taken) => p.c >= 0 && p.r >= 0 && p.c + p.w <= grid.cols && p.r + p.h <= grid.rows && !taken.some(t => clash(p, t));
export function nearest(want, taken) {
  let best = null, d = Infinity;
  for (let r = 0; r + want.h <= grid.rows; r++) for (let c = 0; c + want.w <= grid.cols; c++) {
    const p = { ...want, c, r }, far = (c - want.c) ** 2 + (r - want.r) ** 2 * 1.3;
    if (far < d && free(p, taken)) { best = p; d = far; }
  }
  return best;
}
export function arrange(skip) {
  const out = new Map(), taken = [];
  misfits = [];
  for (const w of S.config.widgets) {
    if (w.id === skip || !KINDS[w.type]) continue;
    const k = KINDS[w.type], want = { c: col(w), r: w.y, w: Math.min(w.w, grid.cols), h: Math.min(w.h, grid.rows) };
    let p = free(want, taken) ? want : null;
    // on a smaller screen a widget first moves, then shrinks, and only then waits for more room
    for (let hh = want.h; !p && hh >= k.min[1]; hh--) for (let ww = want.w; !p && ww >= k.min[0]; ww--) p = nearest({ ...want, w: ww, h: hh }, taken);
    if (p) { out.set(w.id, p); taken.push(p); } else misfits.push(w.id);
  }
  return out;
}

// -- drawing --
const options = w => ({ ...KINDS[w.type].defaults, ...w.opts });
function build(w) {
  const pane = h("div.glass"), body = h("div.body"), el = h("section.w." + w.type, { "data-id": w.id, "aria-label": KINDS[w.type].name }, pane, body);
  const d = { el, pane, body, keep: {}, now: {} };
  el.addEventListener("pointerdown", e => editing && drag(e, w.id));
  el.addEventListener("keydown", e => editing && keys(e, w.id));
  live.set(w.id, d); home.append(el);
  return d;
}
const radius = b => Math.min(S.config.look.radius * parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--u")), b.h / 2);
function dress(w, d, b) {
  const t = tone(b.x, b.y, b.w, b.h), r = radius(b);
  d.el.dataset.tone = t; d.el.dataset.look = w.style;
  d.el.style.setProperty("--r", r + "px");
  if (w.style === "bare" || w.style === "solid") d.pane.style.backdropFilter = "none"; else glaze(d.pane, b.w, b.h, r, w.style === "clear" ? -100 : 0);
}
function draw(w, d, p) {
  const k = KINDS[w.type], size = `${p.w}x${p.h}`;
  d.body.replaceChildren(); d.el.querySelectorAll(":scope > .sheet").forEach(x => x.remove());
  d.now = k.draw(d.body, { ...w, w: p.w, h: p.h, opts: w.opts, el: d.el, redraw: () => draw(w, d, p), dress: sheet }, options(w), d.keep) || {};
  d.size = size; d.seen = JSON.stringify([w.type, options(w)]);
}
function sheet(e) {  // an answer opens towards the middle of the screen
  const r = e.parentNode.getBoundingClientRect(), up = r.top > innerHeight / 2, room = (up ? r.top : innerHeight - r.bottom) - 30;
  e.classList.toggle("up", up); e.style.maxHeight = Math.min(room, innerHeight * .5) + "px";
  e.style.backdropFilter = `blur(${12 + S.config.look.glass * .3}px) saturate(1.5)`;
}
export function render() {
  measure(); wall().then(() => { for (const w of S.config.widgets) { const d = live.get(w.id); if (d?.box) dress(w, d, d.box); } });
  const look = S.config.look, root = document.documentElement;
  root.style.setProperty("--accent", look.accent); root.style.setProperty("--tint", look.tint || "transparent"); root.style.setProperty("--g", look.glass / 100);
  root.classList.toggle("still", !look.motion); root.dataset.theme = look.theme; document.body.dataset.side = S.config.side;
  const places = arrange(), known = new Set(S.config.widgets.map(w => w.id));
  for (const [id, d] of live) if (!known.has(id) || !places.has(id)) { d.keep.off?.(); d.el.remove(); live.delete(id); }
  for (const w of S.config.widgets) {
    const p = places.get(w.id); if (!p) continue;
    const d = live.get(w.id) || build(w), b = box(p);
    d.box = b; d.place = p; d.el.style.transform = `translate(${b.x}px,${b.y}px)`; d.el.style.width = b.w + "px"; d.el.style.height = b.h + "px";
    dress(w, d, b);
    d.el.classList.toggle("chosen", chosen === w.id);
    if (editing) d.el.tabIndex = 0; else d.el.removeAttribute("tabindex");
    d.body.inert = editing;
    if (d.size !== `${p.w}x${p.h}` || d.seen !== JSON.stringify([w.type, options(w)]) && !(w.type === "notes" && d.body.contains(document.activeElement))) draw(w, d, p);
  }
  fire("arranged");
}
const again = kind => () => {
  for (const w of S.config.widgets) {
    const d = live.get(w.id), k = KINDS[w.type];
    if (!d || kind !== "all" && !(k.when || "").split(" ").includes(kind)) continue;
    if (d.now.update && kind !== "all") d.now.update(); else draw(w, d, d.place);
  }
};
for (const kind of ["weather", "agenda", "notices", "ai", "live", "updates", "files"]) on(kind, again(kind));
let hadGpu;
on("live", () => { const g = !!S.live?.gpu + ":" + S.live?.disks.length; if (g !== hadGpu) { hadGpu = g; for (const w of S.config.widgets) if (w.type === "system" && live.get(w.id)) draw(w, live.get(w.id), live.get(w.id).place); } });
let lastHome = JSON.stringify(S.config.home);
on("config", () => { render(); const n = JSON.stringify(S.config.home); if (n !== lastHome) { lastHome = n; again("all")(); } });
on("picture", render);
on("all", () => { render(); again("all")(); });
on("alerts all", () => { if (!S.popups) alertCards($("alerts"), S.alerts); });

// -- every second, but only while somebody can see it --
let beat = 0;
function tick() {
  clearTimeout(tick.t); tick.t = setTimeout(tick, 1000 - Date.now() % 1000 + 5);
  if (S.covered || document.hidden) return;
  beat++;
  for (const d of live.values()) { d.now.tick?.(); if (beat % 20 === 0) d.now.slow?.(); }
}
on("covered", () => { document.documentElement.classList.toggle("covered", S.covered); if (!S.covered) { again("live")(); tick(); for (const d of live.values()) d.now.slow?.(); } });

// -- editing --
let zoom = 1;  // while editing, the whole home screen moves beside the sidebar, so nothing is hidden under it
export function edit(yes) {
  editing = yes; if (!yes) chosen = null;
  zoom = yes ? (innerWidth - 462) / innerWidth : 1;
  home.style.transformOrigin = S.config.side === "left" ? "100% 50%" : "0 50%"; home.style.transform = yes ? `scale(${zoom})` : "";
  document.body.classList.toggle("editing", yes); render();
}
export function choose(id) { chosen = id; for (const [k, d] of live) d.el.classList.toggle("chosen", k === id); fire("chosen"); }
export const save = () => set("widgets", S.config.widgets);
export function add(type) {
  const k = KINDS[type], id = S.config.widgets.some(w => w.id === type) ? `${type}-${Date.now().toString(36)}` : type;
  const taken = [...arrange().values()];
  let p = null;
  for (let hh = k.size[1]; !p && hh >= k.min[1]; hh--) p = nearest({ c: Math.floor(grid.cols / 2 - k.size[0] / 2), r: 1, w: k.size[0], h: hh }, taken);
  p ||= nearest({ c: 0, r: 0, w: k.min[0], h: k.min[1] }, taken);
  if (!p) return toast("There is no room left. Remove or shrink a widget first.");
  const w = { id, type, a: "l", x: 0, y: p.r, w: p.w, h: p.h, style: k.style || "glass", opts: {} };
  anchor(w, p.c); S.config.widgets.push(w); save(); choose(id);
  live.get(id)?.el.classList.add("new");
}
export function remove(id) {
  const at = S.config.widgets.findIndex(w => w.id === id), [w] = S.config.widgets.splice(at, 1);
  choose(null); save();
  toast(`${KINDS[w.type].name} removed`, "Undo", () => { S.config.widgets.splice(at, 0, w); save(); });
}
function put(w, p) { w.y = p.r; w.w = p.w; w.h = p.h; anchor(w, p.c); }
function settle() {  // after a change by hand, what is on the screen is what is remembered
  for (const w of S.config.widgets) { const d = live.get(w.id); if (d?.place) put(w, d.place); }
}
export function resize(id, ww, hh) {
  const w = S.config.widgets.find(x => x.id === id), k = KINDS[w.type], others = [...arrange(id).values()], now_ = live.get(id).place;
  const want = { ...now_, w: Math.max(k.min[0], Math.min(k.max[0], ww)), h: Math.max(k.min[1], Math.min(k.max[1], hh)) };
  const p = free(want, others) ? want : nearest(want, others);
  if (!p) return toast("There is no room for that size.");
  settle(); put(w, p); save();
}
function keys(e, id) {
  const step = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key], p = live.get(id).place;
  if (e.key === "Delete") return remove(id);
  if (e.key === "Enter" || e.key === " ") { e.preventDefault(); return choose(id); }
  if (!step) return;
  e.preventDefault();
  if (e.shiftKey) return resize(id, p.w + step[0], p.h + step[1]);
  const others = [...arrange(id).values()];
  let q = { ...p };
  do { q.c += step[0]; q.r += step[1]; } while (q.c >= 0 && q.r >= 0 && q.c + q.w <= grid.cols && q.r + q.h <= grid.rows && !free(q, others));  // jump over neighbours
  if (free(q, others)) { settle(); put(S.config.widgets.find(w => w.id === id), q); save(); }
}
function drag(e, id) {
  if (e.button) return;
  const d = live.get(id), w = S.config.widgets.find(x => x.id === id), sx = e.clientX, sy = e.clientY, b = d.box, k = KINDS[w.type];
  const edge = d.el.getBoundingClientRect(), grow = sx > edge.right - 28 && sy > edge.bottom - 28, others = [...arrange(id).values()];
  const ghost = h("div.ghost"); let to = d.place, moved = false;
  e.preventDefault(); d.el.focus({ preventScroll: true }); d.el.setPointerCapture(e.pointerId); choose(id);
  const show = p => { const g = box(p); ghost.style.transform = `translate(${g.x}px,${g.y}px)`; ghost.style.width = g.w + "px"; ghost.style.height = g.h + "px"; ghost.style.borderRadius = radius(g) + "px"; };
  const move = ev => {
    const dx = (ev.clientX - sx) / zoom, dy = (ev.clientY - sy) / zoom;
    if (!moved && Math.hypot(dx, dy) < 5) return;
    if (!moved) { moved = true; home.prepend(ghost); d.el.classList.add("moving"); show(to); }
    let want;
    if (grow) {
      want = { ...d.place, w: Math.max(k.min[0], Math.min(k.max[0], Math.round((b.w + dx + grid.gap) / grid.sx))), h: Math.max(k.min[1], Math.min(k.max[1], Math.round((b.h + dy + grid.gap) / grid.sy))) };
      if (free(want, others)) { to = want; show(to); }
      d.el.style.width = Math.max(60, b.w + dx) + "px"; d.el.style.height = Math.max(50, b.h + dy) + "px"; d.pane.style.backdropFilter = "blur(12px) saturate(1.4)";
    } else {
      const x = b.x + dx;
      want = { ...d.place, c: Math.round((x - grid.x) / grid.sx), r: Math.round((b.y + dy - grid.y) / grid.sy) };
      const p = nearest(want, others); if (p) { to = p; show(to); }
      d.el.style.transform = `translate(${x}px,${b.y + dy}px)`;
    }
  };
  const end = ev => {
    d.el.removeEventListener("pointermove", move); d.el.removeEventListener("pointerup", end); d.el.removeEventListener("pointercancel", end);
    ghost.remove(); d.el.classList.remove("moving");
    if (moved && ev.type === "pointerup") { settle(); put(w, to); save(); } else render();
  };
  d.el.addEventListener("pointermove", move); d.el.addEventListener("pointerup", end); d.el.addEventListener("pointercancel", end);
}

// -- small panes: details of a reminder, a right-click menu --
export function popover(near, ...kids) {
  const f = $("float"), r = near?.getBoundingClientRect?.() || near, e = h("div.pop", { role: "dialog" }, kids);
  const close = () => { e.remove(); removeEventListener("pointerdown", out, true); removeEventListener("keydown", esc, true); };
  const out = ev => { if (!e.contains(ev.target)) close(); }, esc = ev => { if (ev.key === "Escape") { close(); near?.focus?.(); } };
  f.replaceChildren(e);
  const w = e.offsetWidth, hh = e.offsetHeight;
  e.style.left = Math.max(10, Math.min(innerWidth - w - 10, r.right + w + 16 > innerWidth ? r.left - w - 8 : r.right + 8)) + "px";
  e.style.top = Math.max(10, Math.min(innerHeight - hh - 10, r.top)) + "px";
  setTimeout(() => { addEventListener("pointerdown", out, true); addEventListener("keydown", esc, true); });
  return close;
}
export function menu(e, items) {
  const close = popover({ left: e.clientX, right: e.clientX - 8, top: e.clientY }, h("div.menu", items.filter(Boolean).map(([t, f]) => h("button", { onclick: () => { close(); f(); } }, t))));
}

// -- start --
const panel = (tab, arg) => import("./panel.js").then(p => p.open(tab, arg));  // only loaded once it is needed
$("handle").append(icon("next"));
$("handle").addEventListener("click", () => panel());
document.addEventListener("contextmenu", e => {
  if (e.target.closest("input,textarea")) return;
  e.preventDefault();
  const id = e.target.closest(".w")?.dataset.id;
  menu(e, [id && ["Edit this widget", () => panel("widgets", id)], ["Add or move widgets", () => panel("widgets")], ["Change the look", () => panel("look")], ["Health check", () => panel("health")]]);
});
addEventListener("keydown", e => { if (e.ctrlKey && e.key === ",") { e.preventDefault(); panel(); } });
addEventListener("resize", () => { clearTimeout(render.t); render.t = setTimeout(() => editing ? edit(true) : render(), 60); });
render();
tick();
if (!S.popups) alertCards($("alerts"), S.alerts);
requestAnimationFrame(() => setTimeout(() => { act("shown"); document.body.classList.add("ready"); listen(); if (!S.config.welcomed) panel("welcome"); }));
// A home screen does not zoom, and a file dropped on it must not replace the page
addEventListener("wheel", e => { if (e.ctrlKey) e.preventDefault(); }, { passive: false });
for (const k of ["dragover", "drop"]) addEventListener(k, e => e.preventDefault());
