// The widgets. Each has sizes in grid cells, its own options for the sidebar, and draw(body, w), which fills it and may return
// { tick } for something to do every second. `when` names the events that make it draw again.
import { S, h, icon, sky, act, call, time, hour, day, temp, wind, clockface, due, ago, span, set, link, on, toast } from "./core.js";
import { popover, menu } from "./home.js";

const now = () => Date.now() / 1000;
const head = (title, ...tools) => h("header", h("h2", title), h("span.tools", tools));
const tool = (name, label, f) => h("button.tool", { "aria-label": label, title: label, onclick: f }, icon(name));
const empty = (...t) => h("p.empty", t);
const ring = (part, size = 1) => h("span.ring", { style: { "--p": Math.max(0, Math.min(1, part)), "--s": size } });
const yes = (key, label) => ({ key, label, type: "switch" });
const pick = (key, label, choices) => ({ key, label, type: "choice", choices });

// -- clock --
const ZONES = [["", "None"], ["America/Los_Angeles", "Los Angeles"], ["America/Chicago", "Chicago"], ["America/New_York", "New York"], ["America/Sao_Paulo", "São Paulo"], ["Europe/London", "London"], ["Europe/Berlin", "Berlin"], ["Africa/Lagos", "Lagos"], ["Europe/Istanbul", "Istanbul"], ["Asia/Dubai", "Dubai"], ["Asia/Kolkata", "Delhi"], ["Asia/Singapore", "Singapore"], ["Asia/Tokyo", "Tokyo"], ["Australia/Sydney", "Sydney"]];
const clock = {
  name: "Clock", icon: "clock", text: "Digits or hands, with a second city", size: [4, 2], min: [2, 1], max: [10, 5], style: "bare",
  defaults: { face: "digits", weight: "light", seconds: false, date: true, zone: "" },
  options: [pick("face", "Face", [["digits", "Digits"], ["hands", "Hands"]]), pick("weight", "Weight", [["light", "Light"], ["regular", "Regular"], ["bold", "Bold"]]), yes("seconds", "Seconds"), yes("date", "Date"), { key: "zone", label: "Second city", type: "select", choices: ZONES }],
  draw(body, w, o) {
    const t = h("time.big." + o.weight), d = h("span.date"), z = h("span.zone");
    const hands = o.face === "hands" && h("div.dial", Array.from({ length: 12 }, (_, i) => h("i", { style: { "--a": i * 30 + "deg" } })), h("b.hh"), h("b.mm"), o.seconds && h("b.ss"));
    body.append(...[o.date && d, hands || t, o.zone && z].filter(Boolean));
    let shown = "";
    const tick = () => {
      const n = new Date(), text = time(n, o.seconds ? { second: "2-digit" } : {});
      if (hands) { const m = n.getMinutes() + (o.seconds ? n.getSeconds() / 60 : 0); hands.style.setProperty("--h", (n.getHours() % 12 * 30 + m / 2) + "deg"); hands.style.setProperty("--m", m * 6 + "deg"); hands.style.setProperty("--sec", n.getSeconds() * 6 + "deg"); }
      if (text === shown) return;
      shown = text;
      const [digits, half] = text.split(" ");
      t.replaceChildren(digits, half ? h("small", half) : ""); t.style.setProperty("--n", digits.length);
      d.textContent = day(n, { weekday: "long", month: "long", day: "numeric" });
      if (o.zone) z.textContent = `${ZONES.find(x => x[0] === o.zone)?.[1]} ${time(n, { timeZone: o.zone })}`;
    };
    tick();
    return { tick };
  },
};

// -- weather --
export function placeSearch(done) {
  const list = h("div.found"), input = h("input", { placeholder: "City or town", "aria-label": "City or town", maxlength: 80 });
  let t, turn = 0;
  const look = async () => {
    const mine = ++turn, q = input.value.trim();
    if (q.length < 2) return list.replaceChildren();
    try {
      const found = await call("places", { q });
      if (mine === turn) list.replaceChildren(...(found.length ? found.map(p => h("button", { onclick: () => { set("home.place", { name: p.name, lat: p.lat, lon: p.lon }); done?.(); } }, h("b", p.name), h("small", p.area))) : [h("small", "No place with that name")]));
    } catch (e) { if (mine === turn) list.replaceChildren(h("small", e.message)); }
  };
  input.addEventListener("input", () => { clearTimeout(t); t = setTimeout(look, 300); });
  return h("div.search", input, list);
}
const weather = {
  name: "Weather", icon: "cloud", text: "Now, the next hours and the week", size: [4, 4], min: [2, 2], max: [8, 6], when: "weather config",
  defaults: { hours: true, days: true }, options: [yes("hours", "Next hours"), yes("days", "Next days")],
  draw(body, w, o) {
    const d = S.weather, place = S.config.home.place;
    if (!place) return void body.append(head("Weather"), h("p", "Which town should the weather be for?"), placeSearch());
    if (!d || d.place !== place.name) return void body.append(head(place.name), empty("Getting the weather"));
    const old = now() - d.at > 3 * 3600, lo = Math.min(...d.days.map(x => x.min)), hi = Math.max(...d.days.map(x => x.max)), all = hi - lo || 1;
    const note = old ? `Last updated ${ago(d.at)} ago` : d.soon ? `${d.soon.what} around ${hour(d.soon.at, d.offset)}` : `Feels like ${temp(d.feels)}, wind ${wind(d.wind)}`;
    body.append(h("div.now", h("div", h("h2", d.place), h("span.deg", temp(d.temp))), h("div.right", sky(d.code, d.day), h("b", d.sky), h("span", `${temp(d.days[0].max)} / ${temp(d.days[0].min)}`))), h("p.note", note));
    if (o.hours && w.h >= 3) body.append(h("div.hours", d.hours.slice(1, 1 + Math.min(12, Math.round(w.w * 1.5))).map(x => h("div", h("small", hour(x.at, d.offset)), sky(x.code, x.day), h("span", temp(x.temp))))));
    if (o.days && w.h >= 4) body.append(h("div.days", d.days.slice(1, 1 + (w.h - 3) * 3).map(x => h("div", h("span", day((x.at + d.offset) * 1000, { weekday: "short", timeZone: "UTC" })), sky(x.code, true), h("small", temp(x.min)),
      h("i.range", { style: { "--a": (x.min - lo) / all, "--b": (hi - x.max) / all } }), h("span", temp(x.max))))));
  },
};

// -- calendar --
const calendar = {
  name: "Calendar", icon: "cal", text: "The month, with your reminders marked", size: [3, 3], min: [3, 3], max: [6, 6], when: "agenda config",
  defaults: {}, options: [],
  draw(body, w, o, keep) {
    const today = new Date(), at = new Date(today.getFullYear(), today.getMonth() + (keep.off || 0), 1), first = S.config.home.monday ? 1 : 0;
    const go = n => { keep.off = n ? (keep.off || 0) + n : 0; w.redraw(); };
    const pad = (at.getDay() - first + 7) % 7, days = new Date(at.getFullYear(), at.getMonth() + 1, 0).getDate();
    const marks = {};
    for (const r of S.reminders) if (r.due && !r.done) (marks[new Date(r.due * 1000).toDateString()] ??= []).push(r);
    body.append(head(h("button.plain", { onclick: () => go(0), title: "Back to today" }, day(at, { month: "long", year: at.getFullYear() === today.getFullYear() ? undefined : "numeric" })), tool("back", "Month before", () => go(-1)), tool("next", "Month after", () => go(1))),
      h("div.month", Array.from({ length: 7 }, (_, i) => h("small", day(new Date(2023, 0, 1 + first + i), { weekday: "narrow" }))), Array.from({ length: pad }, () => h("i")), Array.from({ length: days }, (_, i) => {
        const d = new Date(at.getFullYear(), at.getMonth(), i + 1), m = marks[d.toDateString()];
        const open = e => popover(e.currentTarget, h("h3", day(d, { weekday: "long", month: "long", day: "numeric" })), m ? h("ul.plainlist", m.map(r => h("li", h("b", r.text), h("small", time(r.due * 1000))))) : "", h("button.btn", { onclick: () => editReminder(null, d.setHours(9, 0, 0, 0) / 1000) }, "Add a reminder"));
        return h("button", { class: (d.toDateString() === today.toDateString() ? "today " : "") + (m ? "marked" : ""), "aria-label": day(d, { month: "long", day: "numeric" }) + (m ? `, ${m.length} reminder${m.length > 1 ? "s" : ""}` : ""), onclick: open }, i + 1);
      })));
  },
};

// -- reminders --
const local = sec => { const d = new Date(sec * 1000); return new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 16); };
export function editReminder(r, when, near) {
  const text = h("input", { value: r?.text || "", placeholder: "What to remember", "aria-label": "Reminder", maxlength: 300 }), at = h("input", { type: "datetime-local", "aria-label": "When", value: r?.due || when ? local(r?.due || when) : "" });
  const rep = h("select", { "aria-label": "Repeat" }, [["none", "Does not repeat"], ["daily", "Every day"], ["weekdays", "Every weekday"], ["weekly", "Every week"], ["monthly", "Every month"]].map(([v, t]) => h("option", { value: v, selected: v === r?.repeat }, t)));
  const big = h("input", { type: "checkbox" }); big.checked = !!r?.important;
  const close = popover(near || document.activeElement, h("h3", r ? "Edit reminder" : "New reminder"), text, at, rep, h("label.check", big, "Important"),
    h("div.row", h("button.btn.main", { onclick: async () => { const b = { id: r?.id, text: text.value, due: at.value ? new Date(at.value) / 1000 : null, repeat: rep.value, important: big.checked }; try { await call(r ? "reminder_edit" : "reminder_add", b); close(); } catch (e) { toast(e.message); } } }, r ? "Save" : "Add"),
      r && h("button.btn", { onclick: () => { act("reminder", { id: r.id, do: "remove" }); close(); toast("Reminder deleted", "Undo", () => act("reminder_add", r)); } }, "Delete")));
  text.focus();
}
const REPEAT = { daily: "every day", weekdays: "weekdays", weekly: "every week", monthly: "every month" };
const reminders = {
  name: "Reminders", icon: "list", text: "Type them the way you would say them", size: [4, 4], min: [3, 2], max: [6, 9], when: "agenda config", typing: true,
  defaults: { done: true }, options: [yes("done", "Show finished ones for a day")],
  draw(body, w, o) {
    const input = h("input", { placeholder: "Call Sam tomorrow at 9", "aria-label": "New reminder", maxlength: 300, onkeydown: async e => { if (e.key === "Enter" && input.value.trim()) { const text = input.value; input.value = ""; try { await call("reminder_add", { text }); } catch (x) { input.value = text; toast(x.message); } } } });
    const list = h("div.list");
    body.append(head("Reminders", tool("plus", "New reminder with all details", e => editReminder(null, null, e.currentTarget))), list, h("label.add", icon("plus"), input));
    const fill = () => {
      const items = S.reminders.filter(r => !r.done || o.done).sort((a, b) => !!a.done - !!b.done || (a.due || 9e9) - (b.due || 9e9));
      list.replaceChildren(...(items.length ? items.map(r => h("div.item" + (r.done ? ".done" : ""), h("button.tick", { "aria-label": (r.done ? "Not done: " : "Done: ") + r.text, onclick: () => act("reminder", { id: r.id, do: "done" }) }, icon("check")),
        h("button.text", { onclick: e => editReminder(r, null, e.currentTarget) }, h("span", r.important && h("em", "Important "), r.text), r.due && h("small" + (r.due < now() && !r.done ? ".late" : ""), due(r.due) + (REPEAT[r.repeat] ? `, ${REPEAT[r.repeat]}` : "")))))
        : [empty("Nothing to remember. Add something below.")]));
    };
    fill();
    return { update: fill };
  },
};

// -- timers --
const timers = {
  name: "Timers", icon: "timer", text: "Several at once. They ring over any window", size: [4, 3], min: [2, 2], max: [6, 6], when: "agenda", typing: true,
  defaults: { a: 5, b: 10, c: 25 }, options: [{ key: "a", label: "First button, minutes", type: "number" }, { key: "b", label: "Second button", type: "number" }, { key: "c", label: "Third button", type: "number" }],
  draw(body, w, o) {
    const list = h("div.list"), input = h("input", { placeholder: "12 min pasta", "aria-label": "New timer", maxlength: 80, onkeydown: async e => {
      if (e.key !== "Enter" || !input.value.trim()) return;
      const t = input.value.trim(), d = /^\d+([.:]\d+)?$/.test(t) ? t.includes(":") ? t.split(":")[0] * 60 + +t.split(":")[1] : t * 60 : null;
      try { if (d) await call("timer_add", { seconds: d }); else { const r = await call("line", { text: /timer/i.test(t) ? t : t + " timer" }); if (r.do !== "timer") { act("ask_stop"); throw new Error("Write it like 12 min pasta."); } } input.value = ""; } catch (x) { toast(x.message); }
    } });
    const left = t => t.state === "paused" ? t.left : t.state === "ringing" ? 0 : t.ends - now();
    let shown = [];
    const fill = () => {
      shown = [...S.timers].sort((a, b) => left(a) - left(b)).map(t => {
        const num = h("b.num"), circle = ring(1), b = (name, label, f) => tool(name, label, () => act("timer", { id: t.id, do: f }));
        const row = h("div.timer." + t.state, circle, h("div", num, h("small", t.label || span(t.seconds))), h("span.tools", t.state === "ringing" ? h("button.btn.main", { onclick: () => act("timer", { id: t.id, do: "remove" }) }, "Stop") : [b("plus", "One more minute", "more"), t.state === "paused" ? b("play", "Go on", "resume") : b("pause", "Pause", "pause"), b("x", "Remove", "remove")]));
        const tick = () => { const s = left(t); num.textContent = clockface(s); circle.style.setProperty("--p", Math.max(0, Math.min(1, s / t.seconds))); };
        tick();
        return { row, tick };
      });
      list.replaceChildren(...shown.map(s => s.row)); body.classList.toggle("has", !!shown.length);
    };
    body.append(head("Timers"), list, h("div.chips", [o.a, o.b, o.c].filter(Boolean).map(m => h("button.chip", { onclick: () => act("timer_add", { seconds: m * 60 }) }, h("b", m), " min"))), h("label.add", icon("plus"), input));
    fill();
    return { update: fill, tick: () => shown.forEach(s => s.tick()) };
  },
};

// -- notifications --
const notices = {
  name: "Notifications", icon: "bell", text: "From Windows, Hearth and Sable, in one quiet list", size: [4, 4], min: [3, 2], max: [6, 9], when: "notices config",
  defaults: {}, options: [],
  draw(body) {
    const items = S.notices;
    body.append(head("Notifications", items.length ? h("button.tool.word", { onclick: () => act("notices_clear") }, "Clear") : ""),
      h("div.list", items.length ? items.slice(0, 40).map(n => h("div.notice" + (n.urgent ? ".urgent" : ""), h("small", h("span", n.app), h("time", { "data-at": n.at }, ago(n.at))), h("b", n.title), n.body && h("p", n.body), tool("x", "Dismiss", () => act("notices_clear", { id: n.id })))) : empty("Nothing new. Only timers, reminders and urgent things will ever pop up over your work.")));
    return { slow: () => body.querySelectorAll("time").forEach(t => { t.textContent = ago(+t.dataset.at); }) };
  },
};

// -- local AI --
const ai = {
  name: "Local AI", icon: "spark", text: "What Hearth is doing and which model is loaded", size: [4, 2], min: [2, 2], max: [6, 4], when: "ai",
  defaults: {}, options: [],
  draw(body) {
    const { hearth, engines, loaded, model } = S.ai, up = engines.filter(e => e.ok), wait = hearth.waiting[0], work = hearth.working[0];
    const state = wait ? "wait" : work ? "work" : hearth.running || up.length ? "ready" : "off";
    const title = wait ? "Hearth needs an answer" : work ? "Hearth is working" : hearth.running ? "Hearth is ready" : up.length ? `${up.map(e => e.label).join(" and ")} ready` : "Local AI is off";
    const sub = wait ? wait.title : work ? work.title + (hearth.working.length > 1 ? ` and ${hearth.working.length - 1} more` : "") : hearth.running ? "Nothing running right now" : hearth.installed ? "Hearth is closed" : "Hearth is not installed";
    const m = loaded[0];
    body.append(h("div.agent", h("span.ember." + state), h("div", h("h2", title), h("p", sub)), hearth.installed ? h("button.btn", { onclick: () => act("hearth") }, wait ? "Answer" : "Open") : ""),
      h("div.model", m ? [h("b", m.name), h("small", m.gpu_pct == null ? "Loaded" : m.gpu_pct >= 99 ? `${m.gb} GB, on the graphics card` : `${m.gb} GB, ${m.gpu_pct}% on the graphics card`)]
        : up.length ? [h("b", model?.name || "No model loaded"), h("small", model ? "Loads when you ask something" : "Choose one in Hearth")] : [h("small", "Ollama is not running"), h("button.btn", { onclick: () => { act("engine_start"); toast("Starting Ollama"); } }, "Start")]));
  },
};
// One line for everything: a timer, a reminder, a note, or a question to the local model
const ask = {
  name: "Ask", icon: "ask", text: "Ask the local model, or type a timer or reminder", size: [4, 1], min: [3, 1], max: [8, 1], typing: true,
  defaults: {}, options: [],
  draw(body, w, o, keep) {
    const input = h("input", { placeholder: "Ask, or “remind me at 6 to…”", "aria-label": "Ask the local model, or type a timer or reminder", maxlength: 4000 }), go = h("button.go", { "aria-label": "Send" }, icon("up"));
    const say = h("div.say"), from = h("small"), sheet = h("div.sheet.glass", { hidden: true }, h("header", h("b.q"), tool("x", "Close", () => close())), say, h("footer", from, h("button.tool.word", { onclick: () => { act("ask_clear"); close(); input.focus(); } }, "Start over")));
    let busy = false;
    const close = () => { sheet.hidden = true; if (busy) act("ask_stop"); };
    const state = b => { busy = b; go.replaceChildren(icon(b ? "stop" : "up")); go.setAttribute("aria-label", b ? "Stop" : "Send"); sheet.classList.toggle("busy", b); };
    const send = async () => {
      if (busy) return act("ask_stop");
      const text = input.value.trim(); if (!text) return;
      try {
        const r = await call("line", { text });
        input.value = "";
        if (r.do === "timer") toast(`Timer set for ${span(r.seconds)}`);
        else if (r.do === "reminder") toast(r.due ? `I will remind you: ${due(r.due)}` : "Added to your reminders");
        else if (r.do === "note") { const n = S.config.widgets.find(x => x.type === "notes"); if (!n) { act("reminder_add", { text: r.text }); toast("Added to your reminders, because there is no Note widget"); } else { n.opts.text = [n.opts.text, r.text].filter(Boolean).join("\n"); set("widgets", S.config.widgets); toast("Noted"); } }
        else { say.replaceChildren(); from.textContent = ""; sheet.querySelector(".q").textContent = text; sheet.hidden = false; state(true); w.dress?.(sheet); }
      } catch (e) { toast(e.message); }
    };
    input.addEventListener("keydown", e => { if (e.key === "Enter") send(); if (e.key === "Escape") close(); });
    go.addEventListener("click", send);
    body.append(input, go); w.el.append(sheet);
    keep.off?.();
    keep.off = on("ask", e => {
      if (e.kind === "model") from.textContent = e.data;
      else if (e.kind === "text") { say.append(e.data); say.scrollTop = say.scrollHeight; }
      else { if (e.kind === "error") say.append(h("p.bad", e.data)); state(false); }
    });
  },
};

// -- the computer --
const sys = {
  name: "System", icon: "chip", text: "Processor, memory, graphics and storage, live", size: [4, 2], min: [2, 2], max: [6, 4], when: "live",
  defaults: { gpu: true, disk: true }, options: [yes("gpu", "Graphics card"), yes("disk", "Storage")],
  draw(body, w, o) {
    const rows = {}, row = (key, name) => (rows[key] = { text: h("span"), bar: h("i") }, h("div.meter", h("b", name), h("span.track", rows[key].bar), rows[key].text));
    const foot = h("p.note"), L = S.live, show = (key, pct, text) => { const r = rows[key]; if (r) { r.bar.style.setProperty("--v", pct / 100); r.bar.classList.toggle("hot", pct >= 90); r.text.textContent = text; } };
    if (!L) return void body.append(head("System"), empty("Reading the first numbers"));
    body.append(h("div.meters", row("cpu", "Processor"), row("mem", "Memory"), o.gpu && L.gpu && [row("gpu", "Graphics"), row("vram", "Video memory")], o.disk && L.disks.slice(0, w.h > 2 ? 5 : L.gpu && o.gpu ? 1 : 2).map(d => row(d.name, L.disks.length > 1 ? `Storage ${d.name}` : "Storage"))), foot);
    const update = () => {
      const s = S.live;
      show("cpu", s.cpu, s.cpu + "%"); show("mem", s.memory.pct, `${s.memory.used} GB`);
      if (s.gpu) { show("gpu", s.gpu.pct, s.gpu.pct + "%"); show("vram", s.gpu.used / s.gpu.total * 100, `${s.gpu.used} GB`); }
      for (const d of s.disks) show(d.name, d.pct, `${d.free >= 1000 ? (d.free / 1024).toFixed(1) + " TB" : Math.round(d.free) + " GB"} free`);
      foot.textContent = [s.battery && `Battery ${s.battery.pct}%${s.battery.charging ? ", charging" : ""}`, s.gpu && `${s.gpu.temp} °C`, `On for ${span(s.uptime)}`].filter(Boolean).join("  ·  ");
    };
    update();
    return { update };
  },
};
const updates = {
  name: "Updates", icon: "down", text: "Windows, Hearth and Sable", size: [4, 2], min: [2, 2], max: [6, 4], when: "updates",
  defaults: {}, options: [],
  draw(body) {
    const u = S.updates, again = tool("flip", "Look again", async e => { const b = e.currentTarget; b.classList.add("spin"); await act("updates_check"); b.classList.remove("spin"); });
    if (!u) return void body.append(head("Updates", again), empty("Sable looks for updates a little after it starts."));
    const n = u.windows?.length, apps = u.apps.filter(a => a.latest);
    body.append(head("Updates", again), h("div.list", u.restart && h("button.update", { onclick: () => act("fix", { what: "update" }) }, h("b", "Restart to finish"), h("small", "Windows has installed an update")),
      n ? h("button.update", { onclick: () => act("fix", { what: "update" }) }, h("b", `${n} for Windows`), h("small", u.windows[0])) : "",
      apps.map(a => h("button.update", { onclick: () => act("page", { name: a.name }) }, h("b", `${a.name} ${a.latest}`), h("small", `You have ${a.version}`))),
      !u.restart && !n && !apps.length && h("p.fine", icon("check"), u.windows ? "Everything is up to date" : "Hearth and Sable are up to date"), h("small.faint", `Checked ${ago(u.at) === "now" ? "just now" : ago(u.at) + " ago"}`)));
  },
};

// -- files and programs --
const files = {
  name: "Desktop", icon: "folder", text: "Your desktop files and pinned programs", size: [4, 3], min: [2, 2], max: [10, 8], when: "files",
  defaults: { show: "all", names: true }, options: [pick("show", "Show", [["all", "Everything"], ["app", "Programs"], ["file", "Files"]]), yes("names", "Names")],
  draw(body, w, o) {
    const box = h("div.icons" + (o.names ? "" : ".bare"));
    body.append(head("Desktop", tool("pin", "Pin a program", () => call("pin").then(fill, e => toast(e.message)))), box);
    const fill = list => box.replaceChildren(...(list.filter(f => o.show === "all" || (f.kind === "app") === (o.show === "app")).map(f => {
      const pic = h("span.pic", icon(f.kind === "folder" ? "folder" : f.kind === "app" ? "grid" : "file")), img = new Image();
      img.alt = ""; img.loading = "lazy"; img.src = link("/icon", { path: f.path }); img.decode().then(() => pic.replaceChildren(img), () => {});
      return h("button", { title: f.name, "data-kind": f.kind, onclick: () => act("file_open", { path: f.path }), oncontextmenu: e => { e.preventDefault(); e.stopPropagation(); menu(e, [["Open", () => act("file_open", { path: f.path })], ["Show in folder", () => act("file_show", { path: f.path })], f.pinned && ["Unpin", () => call("unpin", { path: f.path }).then(fill)]]); } }, pic, h("span", f.name));
    })));
    const load = () => call("files").then(l => { if (!l.length) box.replaceChildren(empty("Your desktop is empty.")); else fill(l); }, () => {});
    load();
    return { slow: load };
  },
};
const notes = {
  name: "Note", icon: "note", text: "A page to write on", size: [3, 3], min: [2, 1], max: [8, 8], typing: true, many: true,
  defaults: { title: "", text: "", mono: false }, options: [{ key: "title", label: "Title", type: "text" }, yes("mono", "Fixed-width letters")],
  draw(body, w, o) {
    const t = h("textarea", { placeholder: "Write something", "aria-label": o.title || "Note", spellcheck: "false", value: o.text, class: o.mono ? "mono" : "", oninput: () => { S.config.widgets.find(x => x.id === w.id).opts.text = t.value; set("widgets", S.config.widgets, 600); } });
    if (o.title) body.append(head(o.title));
    body.append(t);
    return { update: () => { if (document.activeElement !== t && t.value !== (w.opts.text || "")) t.value = w.opts.text || ""; } };
  },
};
// The day in a few sentences, put together from what Sable already knows
const brief = {
  name: "Today", icon: "sunrise", text: "Your day in a few plain sentences", size: [4, 2], min: [3, 2], max: [8, 4], when: "agenda weather ai updates config",
  defaults: {}, options: [],
  draw(body) {
    const n = new Date(), hr = n.getHours(), end = new Date(n).setHours(24, 0, 0, 0) / 1000, open = S.reminders.filter(r => r.due && !r.done).sort((a, b) => a.due - b.due), today = open.filter(r => r.due < end);
    const d = S.weather, out = [], up = (S.updates?.windows?.length || 0) + (S.updates?.apps || []).filter(a => a.latest).length;
    if (d && now() - d.at < 3 * 3600) out.push(`${d.sky} and ${temp(d.temp)} in ${d.place}, up to ${temp(d.days[0].max)}.` + (d.soon ? ` ${d.soon.what} around ${hour(d.soon.at, d.offset)}.` : ""));
    out.push(today.length ? `${today.length === 1 ? "One reminder" : today.length + " reminders"} left today. Next: ${today[0].text}, ${time(today[0].due * 1000)}.` : open.length ? `Nothing more today. Next: ${open[0].text}, ${due(open[0].due)}.` : "Nothing planned.");
    if (S.ai.hearth.working.length) out.push(`Hearth is working on ${S.ai.hearth.working[0].title}.`);
    if (S.updates?.restart) out.push("Windows wants to restart when you have a moment."); else if (up) out.push(`${up} update${up > 1 ? "s" : ""} can wait until later.`);
    const name = S.config.home.name || "";
    body.append(h("h2.hello", `Good ${hr < 5 ? "night" : hr < 12 ? "morning" : hr < 18 ? "afternoon" : "evening"}${name && ", " + name}`), h("p", out.join(" ")));
  },
};
export const KINDS = { clock, weather, brief, reminders, timers, calendar, notices, ask, ai, system: sys, updates, files, notes };
