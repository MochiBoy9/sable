"""What Sable remembers, kept as readable JSON in the .sable folder of the user."""
import copy
import json
import os
import threading
from pathlib import Path

ANCHORS = ("l", "c", "r")  # which part of the screen a widget keeps its distance to
STYLES = ("glass", "clear", "solid", "bare")
TYPES = {"clock", "weather", "calendar", "reminders", "timers", "notices", "ai", "ask", "system", "updates", "files", "notes",
         "brief"}


def _w(kind, a, x, y, w, h, **more):
    return {"id": kind, "type": kind, "a": a, "x": x, "y": y, "w": w, "h": h, "style": more.pop("style", "glass"), "opts": more}


DEFAULTS = {
    "look": {"theme": "auto", "glass": 42, "refraction": True, "accent": "#f0a53a", "tint": "", "radius": 26, "scale": 100,
             "wallpaper": "windows", "scene": "sable", "picture": "", "dim": 0, "motion": True},
    "home": {"place": None, "fahrenheit": False, "clock24": False, "monday": False, "name": ""},
    "alerts": {"sound": True, "volume": 60, "reminders": "all", "battery": 15, "disk": 5, "hearth": True, "windows": True},
    "side": "left",
    "welcomed": False,
    "pinned": [],
    "widgets": [
        _w("clock", "l", 0, 0, 4, 2, style="bare"),
        _w("weather", "l", 0, 2, 4, 4),
        _w("timers", "l", 0, 6, 4, 3),
        _w("ask", "c", -2, 8, 4, 1),
        _w("ai", "r", 4, 0, 4, 2),
        _w("system", "r", 4, 2, 4, 3),
        _w("files", "r", 4, 5, 4, 4),
        _w("notices", "r", 0, 0, 4, 4),
        _w("reminders", "r", 0, 4, 4, 5),
    ],
}
DATA = {"reminders": [], "timers": [], "notices": [], "weather": None, "updates": None, "seen_toast": 0}


def merge(base, over):
    """The defaults, with saved values on top where they still have the right shape."""
    out = copy.deepcopy(base)
    for k, v in (over if isinstance(over, dict) else {}).items():
        if k not in base:
            continue
        if isinstance(base[k], dict):
            out[k] = merge(base[k], v) if isinstance(v, dict) else out[k]
        elif base[k] is None or _same(base[k], v):
            out[k] = v
    return out


def _same(a, b):
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool)
    return isinstance(a, (int, float)) and isinstance(b, (int, float)) or type(a) is type(b)


def check_widgets(items):
    """Widgets as the window sent them, or a ValueError. Nothing odd should reach the file."""
    out, ids = [], set()
    if not isinstance(items, list) or len(items) > 60:
        raise ValueError("That is not a list of widgets.")
    for w in items:
        try:
            d = {"id": str(w["id"])[:40], "type": w["type"], "a": w["a"], "style": w.get("style", "glass"),
                 **{k: int(w[k]) for k in ("x", "y", "w", "h")}, "opts": w.get("opts") or {}}
        except (TypeError, KeyError, ValueError) as e:
            raise ValueError("A widget is missing something.") from e
        if d["type"] not in TYPES or d["a"] not in ANCHORS or d["style"] not in STYLES or d["id"] in ids \
                or not isinstance(d["opts"], dict) or len(json.dumps(d["opts"])) > 50_000 \
                or not (1 <= d["w"] <= 12 and 1 <= d["h"] <= 12 and abs(d["x"]) < 200 and 0 <= d["y"] < 200):
            raise ValueError("A widget has a value Sable does not know.")
        ids.add(d["id"])
        out.append(d)
    return out


class Store:
    def __init__(self, folder):
        self.dir, self.lock = Path(folder), threading.RLock()
        self.dir.mkdir(parents=True, exist_ok=True)
        self.fresh = not (self.dir / "config.json").exists()
        self.config = merge(DEFAULTS, self._read("config"))
        try:
            self.config["widgets"] = check_widgets(self.config["widgets"])
        except ValueError:
            self.config["widgets"] = copy.deepcopy(DEFAULTS["widgets"])
        self.data = merge(DATA, self._read("data"))

    def _read(self, name):
        path = self.dir / f"{name}.json"
        try:
            return json.loads(path.read_text("utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):  # keep the damaged file, so nothing is lost for good
            try:
                os.replace(path, path.with_suffix(".damaged"))
            except OSError:
                pass
            return {}

    def save(self, name="data"):
        """Write next to the file and swap, so a power cut can never leave half a file."""
        with self.lock:
            tmp = self.dir / f"{name}.tmp"
            tmp.write_text(json.dumps(getattr(self, name), ensure_ascii=False, indent=1), "utf-8")
            os.replace(tmp, self.dir / f"{name}.json")

    def set(self, key, value):
        """Change one setting, such as look.glass."""
        *path, last = str(key).split(".")
        with self.lock:
            at, base = self.config, DEFAULTS
            for p in path:
                if not isinstance(base.get(p), dict):
                    raise ValueError("Unknown setting.")
                at, base = at[p], base[p]
            if last not in base or isinstance(base[last], dict):
                raise ValueError("Unknown setting.")
            if last == "widgets":
                value = check_widgets(value)
            elif key == "home.place":
                if value is not None:
                    value = {"name": str(value["name"])[:80], "lat": float(value["lat"]), "lon": float(value["lon"])}
            elif not _same(base[last], value) or len(json.dumps(value)) > 20_000:
                raise ValueError("That value does not fit this setting.")
            at[last] = value
            self.save("config")
        return self.config
