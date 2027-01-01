// The sidebar: everything that can be changed, without leaving the home screen.
import { S, $, h, icon, call, act, on, set, toast, ago } from "./core.js";
import { KINDS, placeSearch } from "./widgets.js";
import { SCENES, paint } from "./glass.js";
import * as home from "./home.js";

const box = $("panel");
const TABS = { widgets: ["grid", "Widgets"], look: ["look", "Look"], alerts: ["bell", "Alerts"], health: ["health", "Health"], general: ["gear", "General"] };
let tab = "widgets", report = null, checking = false;

const get = path => path.split(".").reduce((o, k) => o[k], S.config);
const row = (label, control, hint) => h("div.row", h("div", h("span", label), hint && h("small", hint)), control);
function toggle(value, f, label) { const b = h("button.switch", { role: "switch", "aria-checked": String(!!value), "aria-label": label, onclick: () => { value = !value; b.setAttribute("aria-checked", String(value)); f(value); } }); return b; }
function choice(value, choices, f, label) { const g = h("div.seg", { role: "group", "aria-label": label }, choices.map(([v, t]) => h("button", { "aria-pressed": String(v === value), onclick: e => { g.querySelectorAll("button").forEach(x => x.setAttribute("aria-pressed", String(x === e.currentTarget))); f(v); } }, t))); return g; }
const sw = (path, label, hint) => row(label, toggle(get(path), v => set(path, v), label), hint);
const seg = (path, label, choices, hint) => h("div.row.tall", h("span", label), choice(get(path), choices, v => set(path, v), label), hint && h("small", hint));
function slide(path, label, min, max, [a, b], step = 1) {
  return h("div.row.tall", h("span", label), h("div.slide", h("small", a), h("input", { type: "range", min, max, step, value: get(path), "aria-label": label, oninput: e => set(path, +e.target.value, 250) }), h("small", b)));
}
function colors(path, label, list, none) {
  const custom = h("input", { type: "color", value: get(path) || "#8899aa", "aria-label": label + ", own color", oninput: e => { set(path, e.target.value, 200); mark(); } });
  const all = [none && h("button.none", { "data-c": "", title: none, "aria-label": none, onclick: () => pick("") }), ...list.map(([c, n]) => h("button", { "data-c": c, title: n, "aria-label": n, style: { "--c": c }, onclick: () => pick(c) }))].filter(Boolean);
  const mark = () => all.forEach(b => b.setAttribute("aria-pressed", String(b.dataset.c === get(path))));
  const pick = c => { set(path, c); mark(); };
  mark();
  return h("div.row.tall", h("span", label), h("div.swatches", all, h("label.own", { title: "Own color" }, icon("plus"), custom)));
}

const pages = {
  widgets() {
    const w = S.config.widgets.find(x => x.id === home.chosen);
    if (w) return one(w);
    const lost = home.misfits.map(id => KINDS[S.config.widgets.find(w => w.id === id)?.type]?.name).filter(Boolean);
    return [h("h1", "Widgets"), h("p", "Drag a widget to move it, or pull its lower right corner to resize it. Select one to change what it shows."),
      lost.length ? h("p.warn", `Waiting for more room: ${lost.join(", ")}.`) : "",
      h("div.gallery", Object.entries(KINDS).map(([type, k]) => {
        const there = S.config.widgets.filter(w => w.type === type).length;
        return h("div.offer", h("span.badge", icon(k.icon)), h("div", h("b", k.name), h("small", k.text)), there && !k.many && type !== "clock" ? h("button.btn", { onclick: () => home.choose(S.config.widgets.find(w => w.type === type).id) }, "Edit") : h("button.btn.main", { "aria-label": `Add ${k.name}`, onclick: () => home.add(type) }, "Add"));
      })),
      h("button.btn.wide", { onclick: () => { const old = S.config.widgets; set("widgets", structuredClone(S.defaults.widgets)); toast("Original layout restored", "Undo", () => set("widgets", old)); } }, "Restore the original layout")];
  },
  look() {
    const scenes = [S.windows && ["windows", "Windows wallpaper"], ...Object.entries(SCENES).map(([k, s]) => ["scene:" + k, s.name])].filter(Boolean), now = () => get("look.wallpaper") === "scene" ? "scene:" + get("look.scene") : get("look.wallpaper");
    const shots = h("div.shots", scenes.map(([id, name]) => {
      const pic = id === "windows" ? h("span.win", icon("grid")) : document.createElement("canvas");
      if (id !== "windows") paint(pic, id.slice(6), 220, 124);
      return h("button", { "data-id": id, onclick: () => { if (id === "windows") set("look.wallpaper", id); else { set("look.scene", id.slice(6)); set("look.wallpaper", "scene"); } mark(); } }, pic, h("span", name));
    }), h("button", { "data-id": "picture", onclick: () => call("pick_picture").then(mark, e => toast(e.message)) }, h("span.win", icon("plus")), h("span", "Own picture")));
    const mark = () => shots.querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.id === now())));
    mark();
    return [h("h1", "Look"), h("h2", "Background"), shots, slide("look.dim", "Darken the background", 0, 70, ["Off", "Dark"]),
      h("h2", "Glass"), seg("look.theme", "Brightness", [["auto", "Automatic"], ["light", "Light"], ["dark", "Dark"]], "Automatic picks light or dark for each widget, by what is behind it."),
      slide("look.glass", "Frost", 0, 100, ["Clear", "Frosted"]), sw("look.refraction", "Bend light at the edges", "Switch this off if the graphics card is busy with a model."),
      colors("look.tint", "Tint", [["#f0a53a", "Amber"], ["#e5566d", "Rose"], ["#8d6bf2", "Violet"], ["#3f8cff", "Blue"], ["#2fb59a", "Jade"]], "No tint"),
      h("h2", "Shape and color"), colors("look.accent", "Accent", [["#f0a53a", "Amber"], ["#ff7a6b", "Coral"], ["#c9a2ff", "Lilac"], ["#6db6ff", "Sky"], ["#5fd0a5", "Mint"], ["#e8e8ee", "Silver"]]),
      slide("look.radius", "Corners", 6, 48, ["Square", "Round"]), slide("look.scale", "Widget size", 80, 130, ["Small", "Large"], 5), sw("look.motion", "Movement")];
  },
  alerts: () => [h("h1", "Alerts"), h("p", "Everything stays on the home screen. Only these may pop up over other windows."),
    h("h2", "May pop up"), h("div.row", h("div", h("span", "Timers")), h("small", "Always")),
    seg("alerts.reminders", "Reminders", [["all", "All with a time"], ["important", "Only important"]]),
    sw("alerts.hearth", "Questions from Hearth", "When Hearth cannot go on without your answer."),
    slide("alerts.battery", "Low battery", 0, 40, ["Never", "40%"], 5),
    h("h2", "Sound"), sw("alerts.sound", "Play a sound"), slide("alerts.volume", "Volume", 5, 100, ["Soft", "Loud"], 5), h("button.btn.wide", { onclick: () => act("alert_try") }, "Show an example"),
    h("h2", "Windows"), sw("alerts.windows", "List notifications from Windows", "Sable reads them on this computer only. They never leave it."),
    h("p", "Windows still shows its own banners over your apps. Switch on Do not disturb to see them only here."), h("button.btn.wide", { onclick: () => act("fix", { what: "quiet" }) }, "Open Windows notification settings")],
  health() {
    const check = async () => { checking = true; draw(); try { report = await call("checkup"); } catch (e) { toast(e.message); } checking = false; if (tab === "health") draw(); };
    if (!report && !checking) setTimeout(check);
    const bad = report?.checks.filter(c => c.state !== "good").length, WORD = { good: "Good", look: "Worth a look", bad: "Needs attention" };
    return [h("h1", "Health"), h("p" + (checking ? ".busy" : ""), checking ? "Checking this computer" : report && (bad ? `${bad} of ${report.checks.length} checks need a look.` : "Everything looks good.")),
      report && h("ul.checks", report.checks.map(c => h("li." + c.state, h("i", { title: WORD[c.state] }, icon(c.state === "good" ? "check" : "flag")), h("div", h("b", c.name), h("small", c.text)), c.fix && h("button.btn", { onclick: () => act("fix", { what: c.fix }) }, "Open")))),
      report && !checking && h("div.pair", h("button.btn", { onclick: check }, "Check again"), h("button.btn", { onclick: () => navigator.clipboard.writeText([report.about, ...report.checks.map(c => `${WORD[c.state]}: ${c.name}. ${c.text}`)].join("\n")).then(() => toast("Report copied"), () => toast("Copying did not work")) }, "Copy report"))];
  },
  general() {
    const auto = toggle(false, v => act("autostart", { on: v }), "Start with Windows");
    call("autostart").then(v => auto.setAttribute("aria-checked", String(v)), () => {});
    return [h("h1", "General"), ...basics(), sw("home.monday", "Week starts on Monday"),
      h("h2", "Sable"), row("Start with Windows", auto), seg("side", "Sidebar side", [["left", "Left"], ["right", "Right"]]),
      h("p", `Version ${S.version}. Settings are in the .sable folder of your user.`), h("button.btn.wide", { onclick: () => act("quit") }, icon("power"), "Close Sable")];
  },
  welcome: () => [h("h1", "Welcome to Sable"), h("p", "This is your desktop now. It stays behind your windows, and your files are in the Desktop widget."), ...basics(),
    h("p", "You can come back here any time with the small handle at the edge of the screen, or with a right-click."),
    h("button.btn.main.wide", { onclick: () => { set("welcomed", true); shut(); } }, "Start"), h("button.btn.wide", { onclick: () => { set("welcomed", true); go("look"); } }, "Choose a look first")],
};
function basics() {
  const place = S.config.home.place, town = h("div.row.tall", h("span", "Weather for"), place ? h("div.picked", h("b", place.name), h("button.btn", { onclick: () => { town.replaceChildren(h("span", "Weather for"), placeSearch(draw)); town.querySelector("input").focus(); } }, "Change")) : placeSearch(draw), h("small", "Only the coordinates are sent, to open-meteo.com."));
  return [h("div.row.tall", h("span", "Your name"), h("input", { value: S.config.home.name, "aria-label": "Your name", placeholder: "For greetings, optional", maxlength: 40, oninput: e => set("home.name", e.target.value, 500) })), town,
    seg("home.fahrenheit", "Temperature", [[false, "Celsius"], [true, "Fahrenheit"]]), seg("home.clock24", "Clock", [[false, "5:30 PM"], [true, "17:30"]])];
}
function one(w) {
  const k = KINDS[w.type], o = { ...k.defaults, ...w.opts }, put = (key, v, later) => { w.opts = { ...w.opts, [key]: v }; set("widgets", S.config.widgets, later); };
  const size = (label, at, i) => h("div.row", h("span", label), h("div.step", h("button", { "aria-label": `${label} smaller`, disabled: w[at] <= k.min[i], onclick: () => { home.resize(w.id, w.w - !i, w.h - i); draw(); } }, "–"), h("b", w[at]), h("button", { "aria-label": `${label} larger`, disabled: w[at] >= k.max[i], onclick: () => { home.resize(w.id, w.w + !i, w.h + i); draw(); } }, "+")));
  return [h("button.backto", { onclick: () => home.choose(null) }, icon("back"), "All widgets"), h("h1", k.name), h("p", k.text + "."),
    k.options.length ? h("h2", "Shows") : "", k.options.map(x => x.type === "switch" ? row(x.label, toggle(o[x.key], v => put(x.key, v), x.label))
      : x.type === "choice" ? h("div.row.tall", h("span", x.label), choice(o[x.key], x.choices, v => put(x.key, v), x.label))
      : x.type === "select" ? row(x.label, h("select", { "aria-label": x.label, onchange: e => put(x.key, e.target.value) }, x.choices.map(([v, t]) => h("option", { value: v, selected: v === o[x.key] }, t))))
      : row(x.label, h("input", { type: x.type, value: o[x.key], min: 0, max: 600, "aria-label": x.label, oninput: e => put(x.key, x.type === "number" ? Math.max(0, Math.min(600, +e.target.value || 0)) : e.target.value.slice(0, 80), 400) }))),
    h("h2", "Glass"), choice(w.style, [["glass", "Glass"], ["clear", "Clear"], ["solid", "Solid"], ["bare", "None"]], v => { w.style = v; home.save(); }, "Material"),
    h("h2", "Size"), size("Width", "w", 0), size("Height", "h", 1),
    h("button.btn.wide.danger", { onclick: () => home.remove(w.id) }, icon("trash"), "Remove widget")];
}

function draw() {
  const top = box.querySelector(".page")?.scrollTop || 0, same = box.dataset.at === tab + home.chosen;
  const page = h("div.page", pages[tab]());
  box.replaceChildren(h("nav", { "aria-label": "Sidebar" }, Object.entries(TABS).map(([id, [pic, name]]) => h("button", { "aria-current": String(id === tab), onclick: () => go(id) }, icon(pic), h("span", name))), h("button.close", { onclick: shut }, icon("x"), h("span", "Close"))), page);
  box.dataset.at = tab + home.chosen; if (same) page.scrollTop = top;
}
function go(id) { tab = id; if (id === "health" && !checking) report = null; home.edit(id === "widgets"); draw(); }
export function open(id, arg) {
  box.hidden = false; $("handle").hidden = true;
  go(id || (tab === "welcome" ? "widgets" : tab)); if (arg) home.choose(arg);
  requestAnimationFrame(() => box.classList.add("in"));
}
function shut() { box.classList.remove("in"); home.edit(false); $("handle").hidden = false; setTimeout(() => { if (!box.classList.contains("in")) box.hidden = true; }, 220); $("handle").focus({ preventScroll: true }); }
on("chosen", () => { if (tab === "widgets" && !box.hidden) draw(); });
on("arranged", () => { if (tab === "widgets" && !box.hidden && !box.contains(document.activeElement)) draw(); });
addEventListener("keydown", e => { if (e.key === "Escape" && !box.hidden && !document.querySelector(".pop")) { if (home.chosen) home.choose(null); else if (tab !== "welcome") shut(); } });
