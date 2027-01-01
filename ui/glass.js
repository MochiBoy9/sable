// The material: what is behind the glass, how its edges bend light, and whether the text on it has to be light or dark.
import { S, $, link, h } from "./core.js";

// -- scenes, drawn by Sable: ridges behind ridges, with haze between them --
export const SCENES = {
  sable: { name: "Sable", sky: ["#0f1020", "#2b2440", "#7a4152", "#e08a4a", "#ffd08a"], hill: ["#8d5566", "#08080f"], glow: [.68, .6, "#ffcf87"], stars: 1 },
  fjord: { name: "Fjord", sky: ["#123a5e", "#3b7ea1", "#8fc4cf", "#d9ece4", "#f6f3dc"], hill: ["#86b6c2", "#0b2a3a"], glow: [.3, .5, "#fffbe6"], stars: 0 },
  heath: { name: "Heath", sky: ["#8fb8e8", "#bcd6f2", "#e6ecf3", "#fbeee0", "#fff4dc"], hill: ["#c9b4cf", "#4c6a45"], glow: [.72, .45, "#ffffff"], stars: 0 },
  aurora: { name: "Aurora", sky: ["#04060f", "#08192b", "#0c3a40", "#1c6a58", "#3c8f6c"], hill: ["#1d5a55", "#020509"], glow: [.4, .35, "#5ff0b0"], stars: 1, bands: 1 },
};
const mix = (a, b, t) => "#" + [1, 3, 5].map(i => Math.round(parseInt(a.slice(i, i + 2), 16) * (1 - t) + parseInt(b.slice(i, i + 2), 16) * t).toString(16).padStart(2, "0")).join("");
const random = seed => () => { seed = seed + 0x6D2B79F5 | 0; let t = Math.imul(seed ^ seed >>> 15, 1 | seed); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };

export function paint(canvas, name, W, H) {
  const s = SCENES[name] || SCENES.sable, c = canvas.getContext("2d"), r = random(name.length * 977 + 11);
  canvas.width = W; canvas.height = H;
  let g = c.createLinearGradient(0, 0, 0, H * .72);
  s.sky.forEach((x, i) => g.addColorStop(i / (s.sky.length - 1), x));
  c.fillStyle = g; c.fillRect(0, 0, W, H);
  if (s.stars) for (let i = 0; i < 260; i++) { const y = r() ** 1.6 * H * .5; c.globalAlpha = (1 - y / (H * .5)) * (.25 + r() * .75); c.fillStyle = "#fff"; const z = (r() < .08 ? 1.5 : .8) * W / 1900; c.beginPath(); c.arc(r() * W, y, z, 0, 7); c.fill(); }
  c.globalAlpha = 1;
  if (s.bands) {
    c.save(); c.globalCompositeOperation = "screen"; c.filter = `blur(${W / 110}px)`;
    for (let b = 0; b < 3; b++) for (let x = 0; x < W; x += W / 240) {
      const y = H * (.2 + b * .09) + Math.sin(x / W * (5 + b * 2) + b * 2) * H * .07 + Math.sin(x / W * 17 + b) * H * .015, tall = H * (.18 + .1 * Math.sin(x / W * 9 + b * 3));
      g = c.createLinearGradient(0, y - tall, 0, y + H * .03); g.addColorStop(0, "#7c5cff00"); g.addColorStop(.6, b === 1 ? "#37c8b033" : "#43f0a044"); g.addColorStop(1, "#8dffce00");
      c.fillStyle = g; c.fillRect(x, y - tall, W / 200, tall + H * .03);
    }
    c.restore();
  }
  const [gx, gy, gc] = s.glow;
  g = c.createRadialGradient(W * gx, H * gy, 0, W * gx, H * gy, H * .6);
  g.addColorStop(0, gc + (s.bands ? "22" : "d0")); g.addColorStop(.12, gc + (s.bands ? "18" : "66")); g.addColorStop(1, gc + "00");
  c.fillStyle = g; c.fillRect(0, 0, W, H);
  for (let L = 0, N = 7; L < N; L++) {
    const t = L / (N - 1), base = H * (.5 + t * .43), tall = H * (.13 - t * .035), ph = r() * 50, col = mix(s.hill[0], s.hill[1], t ** .8), step = Math.max(2, W / 900);
    const waves = Array.from({ length: 7 }, (_, i) => [1.3 * 1.95 ** i, r() * 7, .55 ** i]);
    c.beginPath(); c.moveTo(0, H);
    for (let x = 0; x <= W + step; x += step) { let y = 0; for (const [f, p, a] of waves) y += Math.abs(Math.sin(x / W * f * Math.PI + p + ph)) * a; c.lineTo(x, base - (y - .9) * tall); }
    c.lineTo(W, H); c.closePath();
    g = c.createLinearGradient(0, base - tall * 1.2, 0, base + H * .2); g.addColorStop(0, col); g.addColorStop(1, mix(col, s.sky[3], .32 * (1 - t)));
    c.fillStyle = g; c.fill();
  }
}

// -- the wallpaper behind everything --
let sample = null;  // the same picture, tiny, to read brightness from
export async function wall() {
  const look = S.config.look, box = $("wall"), W = innerWidth, H = innerHeight, own = look.wallpaper !== "scene" && S.picture;
  const tag = own ? S.picture : `${look.scene}:${W}x${H}:${devicePixelRatio}`;
  if (box.dataset.tag !== tag) {
    let pic;
    if (own) {
      pic = h("img", { src: link("/picture", { v: S.picture }), alt: "" });
      try { await pic.decode(); } catch { pic = null; }
    }
    if (!pic) { pic = document.createElement("canvas"); paint(pic, look.scene, Math.round(W * devicePixelRatio), Math.round(H * devicePixelRatio)); }
    const c = document.createElement("canvas"); c.width = 64; c.height = 36;
    const w = pic.naturalWidth || pic.width, hh = pic.naturalHeight || pic.height, k = Math.max(W / w, H / hh), sw = W / k, sh = H / k;
    const x = c.getContext("2d", { willReadFrequently: true }); x.drawImage(pic, (w - sw) / 2, (hh - sh) / 2, sw, sh, 0, 0, 64, 36);
    sample = x.getImageData(0, 0, 64, 36).data;
    box.replaceChildren(pic); box.dataset.tag = tag;
  }
  box.style.setProperty("--shade", look.dim / 100);
}
// Light glass or dark glass? In the automatic theme each widget decides by what lies behind it, as real glass would show.
export function tone(x, y, w, hh) {
  const look = S.config.look;
  if (look.theme !== "auto") return look.theme;
  if (!sample) return "dark";
  const a = Math.max(0, Math.floor(x / innerWidth * 64)), b = Math.min(64, Math.ceil((x + w) / innerWidth * 64)), c = Math.max(0, Math.floor(y / innerHeight * 36)), d = Math.min(36, Math.ceil((y + hh) / innerHeight * 36));
  let sum = 0, n = 0;
  for (let j = c; j < d; j++) for (let i = a; i < b; i++) { const p = (j * 64 + i) * 4; sum += .2126 * sample[p] + .7152 * sample[p + 1] + .0722 * sample[p + 2]; n++; }
  return n && sum / n / 255 * (1 - look.dim / 100) > .6 ? "light" : "dark";
}

// -- refraction: near its rim a thick pane shows what lies further in, squeezed. The map tells the filter how far to look. --
const made = new Map();
export function lens(w, hh, r) {
  w = Math.round(w); hh = Math.round(hh); r = Math.min(Math.round(r), w / 2, hh / 2);
  const id = `lens-${w}-${hh}-${Math.round(r)}`;
  if (made.has(id)) { const f = made.get(id); made.delete(id); made.set(id, f); return id; }
  const c = document.createElement("canvas"); c.width = w; c.height = hh;
  const x = c.getContext("2d"), img = x.createImageData(w, hh), d = img.data, rim = Math.max(14, Math.min(34, Math.min(w, hh) * .22));
  for (let j = 0; j < hh; j++) for (let i = 0; i < w; i++) {
    const px = i + .5 - w / 2, py = j + .5 - hh / 2, qx = Math.abs(px) - w / 2 + r, qy = Math.abs(py) - hh / 2 + r;
    const out = Math.hypot(Math.max(qx, 0), Math.max(qy, 0)), depth = r - out - Math.min(Math.max(qx, qy), 0);
    let nx = 0, ny = 0, p = (j * w + i) * 4;
    if (depth < rim) {
      if (qx > 0 && qy > 0) { nx = qx / (out || 1); ny = qy / (out || 1); } else if (qx > qy) nx = 1; else ny = 1;
      const m = (1 - Math.max(0, depth) / rim) ** 2.2; nx *= m * Math.sign(px); ny *= m * Math.sign(py);
    }
    d[p] = 128 - nx * 127; d[p + 1] = 128 - ny * 127; d[p + 2] = 128; d[p + 3] = 255;
  }
  x.putImageData(img, 0, 0);
  const NS = "http://www.w3.org/2000/svg", el = (n, a, ...k) => { const e = document.createElementNS(NS, n); for (const [p, v] of Object.entries(a)) e.setAttribute(p, v); e.append(...k); return e; };
  const f = el("filter", { id, x: 0, y: 0, width: w, height: hh, filterUnits: "userSpaceOnUse", primitiveUnits: "userSpaceOnUse", "color-interpolation-filters": "sRGB" },
    el("feImage", { href: c.toDataURL(), x: 0, y: 0, width: w, height: hh, preserveAspectRatio: "none", result: "map" }),
    el("feDisplacementMap", { in: "SourceGraphic", in2: "map", scale: rim * 2.1, xChannelSelector: "R", yChannelSelector: "G" }));
  $("lenses").append(f); made.set(id, f);
  if (made.size > 80) { const [old, e] = made.entries().next().value; e.remove(); made.delete(old); }
  return id;
}
// Put the glass on an element of a known size
export function glaze(e, w, hh, r, more = 0) {
  const look = S.config.look, g = Math.min(100, look.glass + more), blur = `blur(${(1 + g * .26).toFixed(1)}px)`, bend = look.refraction ? `url(#${lens(w, hh, r)}) ` : "";
  e.style.backdropFilter = `${blur} ${bend}saturate(${(1.25 + g * .006).toFixed(2)})`;
}
