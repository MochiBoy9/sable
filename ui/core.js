// What every part of the window shares: the state, the way to the server, and small helpers.
export const S = JSON.parse(document.getElementById("state").textContent);
const token = new URLSearchParams(location.search).get("t");
export const key = Math.random().toString(36).slice(2);  // tells this window's own changes apart
export const link = (path, q = {}) => path + "?" + new URLSearchParams({ t: token, ...q });
export const $ = id => document.getElementById(id);

export async function call(name, body = {}) {
  let r;
  try { r = await fetch("/api/" + name, { method: "POST", headers: { "X-Sable-Token": token }, body: JSON.stringify(body) }); }
  catch { throw new Error("Sable is not answering. Start it again from the Start menu."); }
  const d = await r.json();
  if (!r.ok) throw new Error(d.error);
  return d.result;
}
// The same, for buttons: a problem is shown instead of thrown
export const act = (name, body) => call(name, body).catch(e => { toast(e.message); });

// -- events --
const subs = {};
export const on = (kind, f) => { for (const k of kind.split(" ")) (subs[k] ??= new Set()).add(f); return () => kind.split(" ").forEach(k => subs[k].delete(f)); };
export const fire = (kind, e = {}) => { for (const f of subs[kind] || []) f(e); };
export function listen() {
  const es = new EventSource(link("/events"));
  let lost = false;
  es.onmessage = m => {
    for (const e of JSON.parse(m.data)) {
      if (e.type === "config" && e.by === key) continue;  // this window already has its own change
      for (const k of ["timers", "reminders", "notices", "weather", "updates", "live", "ai", "alerts", "covered", "config", "picture"]) if (k in e) S[k] = e[k];
      fire(e.type, e);
    }
  };
  es.onerror = () => { lost = true; };
  es.onopen = async () => { if (lost) { lost = false; Object.assign(S, await call("boot")); fire("all"); } };
}
// Change a setting here first, then on disk, so sliders feel immediate
const waiting = {};
export function set(path, value, later = 0) {
  const parts = path.split("."), last = parts.pop();
  parts.reduce((o, p) => o[p], S.config)[last] = value;
  fire("config", { by: key, key: path });
  clearTimeout(waiting[path]);
  waiting[path] = setTimeout(() => act("set", { key: path, value, by: key }), later);
}

// -- building the page. Text always goes in as text, never as HTML, because much of it comes from other programs. --
export function h(tag, props, ...kids) {
  const [name, ...cls] = tag.split("."), e = document.createElement(name || "div");
  if (cls.length) e.className = cls.join(" ");
  if (props instanceof Node || typeof props !== "object" || Array.isArray(props)) { kids.unshift(props); props = null; }
  for (const [k, v] of Object.entries(props || {})) {
    if (v === false || v == null) continue;
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "style") for (const [p, x] of Object.entries(v)) e.style.setProperty(p, x);
    else if (k === "value") e.value = v;
    else e.setAttribute(k, v === true ? "" : v);
  }
  e.append(...kids.flat(9).filter(k => k !== false && k != null && k !== ""));
  return e;
}
const P = {  // line icons on a 24 grid
  plus: "M12 5v14M5 12h14", cloud: "M7.200 18.500a4.200 4.200 0 0 1-.4-8.400 5.600 5.600 0 0 1 10.800 1.300 3.600 3.600 0 0 1-.3 7.100z", x: "M6 6l12 12M18 6 6 18", check: "M5 12.5l4.500 4.500L19 7", back: "M15 5l-7 7 7 7", next: "M9 5l7 7-7 7",
  up: "M12 19V5M6 11l6-6 6 6", stop: "M8 8h8v8H8z", pause: "M9 6v12M15 6v12", play: "M8 5.500v13l10.500-6.500z", trash: "M5 7h14M10 7V4.500h4V7M7 7l1 12.500h8L17 7",
  grid: "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z", look: "M12 3.500s6 6.600 6 10.700a6 6 0 0 1-12 0C6 10.100 12 3.500 12 3.500z", bell: "M6 17V11a6 6 0 0 1 12 0v6l1.500 1.500h-15zM10 21h4",
  health: "M3 12.500h4l2.500-6 4.500 11 2.500-5H21", gear: "M4 7.500h9M18 7.500h2M4 16.500h2M11 16.500h9M15.500 5v5M8.500 14v5", clock: "M12 7v5.500l3.500 2M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0z",
  timer: "M12 8.500V13M9.500 3h5M20 13.500a8 8 0 1 1-16 0 8 8 0 0 1 16 0z", list: "M10 7h10M10 12h10M10 17h10M4.500 7h1M4.500 12h1M4.500 17h1", cal: "M4 6h16v14H4zM4 10.500h16M8 3.500v4M16 3.500v4",
  spark: "M12 3.500l2.100 6.400 6.400 2.100-6.400 2.100L12 20.500l-2.100-6.400L3.500 12l6.400-2.100z", ask: "M4 5h16v11.500h-8L7.500 20v-3.500H4z", chip: "M7 7h10v10H7zM10 3.500V7M14 3.500V7M10 17v3.500M14 17v3.500M3.500 10H7M3.500 14H7M17 10h3.500M17 14h3.500",
  down: "M12 4v11M7 10.500l5 5 5-5M5 20h14", folder: "M3.500 6.500h6l2 2.500h9v10h-17z", file: "M6 3.500h8l4.500 4.500v12.500H6zM14 3.500V8h4.500", note: "M5 4.500h14v10l-5 5H5zM14 19.500v-5h5", sunrise: "M4 17h16M7 17a5 5 0 0 1 10 0M12 4v4M5 9.500l2 2M19 9.500l-2 2M8 20.500h8",
  pin: "M9 4h6l-1 6 3.500 3.500h-11L10 10zM12 13.500V20", power: "M12 4v8M7 6.800a7.500 7.500 0 1 0 10 0", flag: "M6 21V4.500h11l-2.500 4 2.500 4H6", flip: "M4 8h14l-4-4M20 16H6l4 4", search: "M16 16l4.500 4.500M18 11a7 7 0 1 1-14 0 7 7 0 0 1 14 0z",
};
const NS = "http://www.w3.org/2000/svg";
export function icon(name) {
  const s = document.createElementNS(NS, "svg"), p = document.createElementNS(NS, "path");
  s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("class", "i"); s.setAttribute("aria-hidden", "true"); p.setAttribute("d", P[name] || P.file); s.append(p);
  return s;
}
// -- weather pictures, drawn rather than downloaded --
const SUN = '<circle cx="12" cy="12" r="5.200" fill="#ffc53d"/><path stroke="#ffc53d" d="M12 2.500v2M12 19.500v2M2.500 12h2M19.500 12h2M5.300 5.300l1.400 1.400M17.300 17.300l1.400 1.400M18.700 5.300l-1.400 1.400M6.700 17.300l-1.400 1.400"/>';
const MOON = '<path fill="#f3e6c4" d="M19 14.800A7.800 7.800 0 0 1 9.200 5a7.800 7.800 0 1 0 9.800 9.800z"/>';
const cloud = (y = 0, fill = "#fff") => `<path fill="${fill}" transform="translate(0 ${y})" d="M7.200 18.500a4.200 4.200 0 0 1-.4-8.400 5.600 5.600 0 0 1 10.800 1.300 3.600 3.600 0 0 1-.3 7.100z"/>`;
const drops = (c, n) => Array.from({ length: n }, (_, i) => `<path stroke="${c}" d="M${8.5 + i * 3.6} 18.800l-1 2.700"/>`).join("");
export function sky(code, day) {
  const s = document.createElementNS(NS, "svg");
  s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("class", "sky"); s.setAttribute("aria-hidden", "true");
  const small = `<g transform="translate(${day ? "7.500 -1.500" : "8 -2"}) scale(.62)">${day ? SUN : MOON}</g>`;
  s.innerHTML = code === 0 ? (day ? SUN : MOON) : code <= 2 ? small + cloud() : code === 3 ? cloud(-1, "#dfe5ee")
    : code <= 48 ? cloud(-4, "#dfe5ee") + '<path stroke="#dfe5ee" d="M5 18h14M7.500 21h9"/>'
    : code >= 95 ? cloud(-3.500, "#c4cddb") + '<path fill="#ffc53d" d="M12.800 14.500l-3 4.300h2.400l-.9 3.700 3.700-4.900h-2.400l1.300-3.100z"/>'
    : code >= 71 && code <= 77 || code === 85 || code === 86 ? cloud(-3.500) + '<g fill="#fff"><circle cx="8.500" cy="18.500" r="1"/><circle cx="12" cy="21" r="1"/><circle cx="15.500" cy="18.500" r="1"/></g>'
    : cloud(-3.500, "#e9eef6") + drops("#6db6ff", code >= 63 && code !== 80 ? 3 : 2);
  return s;
}

// -- words and numbers --
const c24 = () => S.config.home.clock24;
export const time = (ms, o = {}) => new Intl.DateTimeFormat("en-US", { hour: "numeric", minute: "2-digit", hourCycle: c24() ? "h23" : "h12", ...o }).format(ms);
export const hour = (sec, offset) => { const d = new Date((sec + offset) * 1000).getUTCHours(); return c24() ? `${d}:00` : `${d % 12 || 12} ${d < 12 ? "AM" : "PM"}`; };
export const day = (ms, o) => new Intl.DateTimeFormat("en-US", o).format(ms);
export const temp = c => c == null ? "–" : Math.round(S.config.home.fahrenheit ? c * 9 / 5 + 32 : c) + "°";
export const wind = k => S.config.home.fahrenheit ? `${Math.round(k / 1.609)} mph` : `${Math.round(k)} km/h`;
export function clockface(sec) { sec = Math.max(0, Math.ceil(sec)); const p = n => String(n).padStart(2, "0"), hh = Math.floor(sec / 3600), m = Math.floor(sec / 60) % 60; return hh ? `${hh}:${p(m)}:${p(sec % 60)}` : `${m}:${p(sec % 60)}`; }
const midnight = ms => new Date(ms).setHours(0, 0, 0, 0);
export function due(sec) {
  const ms = sec * 1000, days = Math.round((midnight(ms) - midnight(Date.now())) / 864e5);
  const d = days === 0 ? "Today" : days === 1 ? "Tomorrow" : days === -1 ? "Yesterday" : day(ms, days > 1 && days < 7 ? { weekday: "long" } : { month: "short", day: "numeric" });
  return `${d}, ${time(ms)}`;
}
export function ago(sec) {
  const m = Math.floor((Date.now() / 1000 - sec) / 60);
  return m < 1 ? "now" : m < 60 ? `${m} min` : m < 1440 ? `${Math.floor(m / 60)} h` : day(sec * 1000, { month: "short", day: "numeric" });
}
export const span = sec => { if (sec < 60) return `${Math.round(sec)} s`; const d = Math.floor(sec / 86400), hh = Math.floor(sec / 3600) % 24; return d ? `${d} d ${hh} h` : hh ? `${hh} h ${Math.floor(sec / 60) % 60} min` : `${Math.floor(sec / 60)} min`; };

export function toast(text, label, f) {
  const t = $("toast"); if (!t) return;
  t.replaceChildren(h("span", text), label ? h("button", { onclick: () => { t.replaceChildren(); f(); } }, label) : "");
  clearTimeout(toast.t); toast.t = setTimeout(() => t.replaceChildren(), label ? 7000 : 4500);
}
export function alertCards(into, list) {
  into.replaceChildren(...list.map(a => h("section.alert", { "data-kind": a.kind },
    h("span.badge", icon({ timer: "timer", reminder: "bell", battery: "power", hearth: "spark" }[a.kind] || "bell")),
    h("div", h("b", a.title), a.body && h("p", a.body)),
    h("footer", a.actions.map(([id, label], i) => h("button.btn" + (i ? "" : ".main"), { onclick: () => act("alert_action", { key: a.key, do: id }) }, label))))));
}
