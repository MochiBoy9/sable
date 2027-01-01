"""Sable: a home screen for Windows that lives on the desktop, behind every other window.

  Sable.exe                     take the place of the desktop (or: python sable.py)
  python sable.py --no-window   only run the local server and print its address, for working on the interface

The window talks to a small server on 127.0.0.1. Every request needs a secret that is made at start, because the server can open
files and programs.
"""
import time

LAUNCHED = time.perf_counter()

import argparse  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import platform  # noqa: E402
import queue  # noqa: E402
import secrets  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
import threading  # noqa: E402
import traceback  # noqa: E402
import urllib.request  # noqa: E402
import webbrowser  # noqa: E402
from datetime import datetime  # noqa: E402
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer  # noqa: E402
from pathlib import Path  # noqa: E402
from urllib.parse import parse_qs, urlsplit  # noqa: E402

import agenda  # noqa: E402
import system  # noqa: E402
import toasts  # noqa: E402
import updates  # noqa: E402
import weather  # noqa: E402
from ai import AI  # noqa: E402
from store import DEFAULTS, Store  # noqa: E402

HERE = Path(__file__).resolve().parent
CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
KINDS = {".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".html": "text/html"}
PICTURES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".bmp": "image/bmp", ".gif": "image/gif"}
# Windows' own pages for what a health check found. Only these can be opened by name.
FIXES = {"storage": "ms-settings:storagesense", "update": "ms-settings:windowsupdate", "network": "ms-settings:network-status",
         "startup": "ms-settings:startupapps", "quiet": "ms-settings:notifications", "tasks": "taskmgr.exe",
         "sound": "ms-settings:apps-volume"}


def desktop_folders():
    """The user's desktop folder, which may have moved into OneDrive, and the one shared by everyone."""
    if os.name != "nt":
        return [Path.home() / "Desktop"]
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            mine = Path(os.path.expandvars(winreg.QueryValueEx(k, "Desktop")[0]))
    except OSError:
        mine = Path.home() / "Desktop"
    return [mine, Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "Desktop"]


class Host:
    """What the window can do on the computer. desktop.py replaces this with the Windows versions."""
    popups = False  # whether urgent alerts get a window of their own

    def popup(self, alerts):
        pass

    def popup_height(self, height):
        pass

    def sound(self, kind, volume):
        pass

    def quiet(self):
        pass

    def icon(self, path):
        return None

    def wallpaper(self):
        return ""

    def front(self):
        """Title of the window the user is working in."""
        return ""

    def pick(self, what):
        raise ValueError("Choosing a file needs Sable's own window.")

    def reveal(self):
        pass

    def autostart(self, on=None):
        return False

    def quit(self):
        pass


class Hub:
    def __init__(self, home=None):
        self.home = Path(home or Path.home())
        self.store = Store(self.home / ".sable")
        self.log = self.store.dir / "sable.log"
        self.listeners, self.lock, self.closed, self.host = [], threading.Lock(), threading.Event(), Host()
        self.ai, self.monitor, self.live = AI(self.home), system.Monitor(), None
        self.alerts, self.covered, self.ready_in, self.look_now = [], False, 0.0, threading.Event()
        self.low_battery = self.low_disk = False
        self.steps = []  # how the start went, for the log
        self.agenda = agenda.Agenda(self.store, self.agenda_changed, self.ring, self.hush)

    def step(self, name):
        if not self.ready_in:
            self.steps.append(f"{name} {time.perf_counter() - LAUNCHED:.2f}")

    # -- telling the window --
    def emit(self, event, /, **data):
        with self.lock:
            for q in self.listeners:
                q.put({"type": event, **data})

    def agenda_changed(self):
        self.emit("agenda", timers=self.store.data["timers"], reminders=self.store.data["reminders"])

    def notices_changed(self):
        self.store.save()
        self.emit("notices", notices=self.store.data["notices"])

    def notice(self, app, title, body="", urgent=False, at=None):
        """Put something in the notifications list on the home screen. Nothing pops up."""
        with self.store.lock:
            items = self.store.data["notices"]
            items.insert(0, {"id": secrets.token_hex(6), "app": app, "title": title, "body": body, "urgent": urgent, "at": at or time.time()})
            del items[80:]
        self.notices_changed()

    def alert(self, key, kind, title, body="", actions=(), repeat=False):
        """Something important: the one case in which Sable may appear above other windows."""
        with self.lock:
            self.alerts = [a for a in self.alerts if a["key"] != key] + \
                [{"key": key, "kind": kind, "title": title, "body": body, "at": time.time(), "actions": list(actions)}]
        self.emit("alerts", alerts=self.alerts)
        cfg = self.store.config["alerts"]
        if cfg["sound"]:
            self.host.sound("alarm" if repeat else "chime", cfg["volume"])
        self.host.popup(self.alerts)

    def hush(self, key):
        with self.lock:
            left = [a for a in self.alerts if a["key"] != key]
            if len(left) == len(self.alerts):
                return
            self.alerts = left
        self.emit("alerts", alerts=left)
        if not any(a["kind"] == "timer" for a in left):
            self.host.quiet()
        self.host.popup(left)

    def ring(self, kind, item):
        late = time.time() - (item.get("ends") or item.get("due") or 0) > 90
        then = datetime.fromtimestamp(item.get("ends") or item["due"])
        then = then.strftime("%H:%M" if self.store.config["home"]["clock24"] else "%I:%M %p").lstrip("0") or "0:00"
        if kind == "timer":
            title = item["label"] or "Timer"
            self.alert("timer:" + item["id"], "timer", title, f"Finished at {then}" if late else "Time is up",
                       [["remove", "Stop"], ["more", "1 more minute"]], repeat=not late)
            return self.notice("Timer", title, f"Finished at {then}", True)
        body = f"Was due at {then}" if late else "Now"
        if self.store.config["alerts"]["reminders"] == "all" or item["important"]:
            self.alert("reminder:" + item["id"], "reminder", item["text"], body, [["done", "Done"], ["snooze", "In 10 minutes"]])
        self.notice("Reminder", item["text"], f"Due at {then}", item["important"])

    # -- work in the background --
    def start(self):
        self.agenda.start()
        for f in (self.watch_system, self.watch_ai, self.watch_weather, self.watch_toasts, self.watch_updates):
            threading.Thread(target=self._keep, args=(f,), daemon=True).start()

    def _keep(self, step):
        """Run step() again and again, each time after as many seconds as it returns. An error is logged and tried again."""
        while not self.closed.is_set():
            try:
                rest = step()
            except Exception:  # noqa: BLE001 - one broken reading must not stop the home screen
                traceback.print_exc()
                rest = 60
            if step == self.watch_weather:
                self.look_now.wait(rest)
                self.look_now.clear()
            else:
                self.closed.wait(rest)

    def watch_system(self):
        self.live = self.monitor.read()
        self.emit("live", live=self.live)
        cfg, b = self.store.config["alerts"], self.live["battery"]
        low = bool(b and not b["charging"] and b["pct"] <= cfg["battery"])
        if low and not self.low_battery:
            self.alert("battery", "battery", f"Battery at {b['pct']}%", "Plug in soon so nothing is lost.", [["dismiss", "OK"]])
            self.notice("Battery", f"Battery at {b['pct']}%", "", True)
        elif not low:
            self.hush("battery")
        self.low_battery = low
        full = next((d for d in self.live["disks"] if 100 - d["pct"] < cfg["disk"]), None)
        if full and not self.low_disk:  # worth knowing, but it can wait, so it only goes into the list
            self.notice("Storage", f"Drive {full['name']} is almost full", f"{full['free']:g} GB left", True)
        self.low_disk = bool(full)
        return 20 if self.covered else 2

    def watch_ai(self):
        before, now = self.ai.state, self.ai.look()
        if now != before:
            self.emit("ai", ai=now)
        asked, asks = {w["id"] for w in before["hearth"]["waiting"]}, now["hearth"]["waiting"]
        for w in asks:
            if w["id"] not in asked and self.store.config["alerts"]["hearth"] and not self.host.front().startswith("Hearth"):
                self.alert("hearth:" + w["id"], "hearth", "Hearth needs an answer", w["title"], [["open", "Open Hearth"], ["dismiss", "Later"]])
        for key in asked - {w["id"] for w in asks}:
            self.hush("hearth:" + key)
        busy = {w["id"] for w in now["hearth"]["working"]}
        for w in before["hearth"]["working"]:
            if w["id"] not in busy and now["hearth"]["running"]:
                self.notice("Hearth", "Finished working", w["title"])
        return 30 if self.covered and not now["hearth"]["running"] else 4

    def watch_weather(self):
        place, have = self.store.config["home"]["place"], self.store.data["weather"]
        if not place:
            return 3600
        age = time.time() - have["at"] if have and have["place"] == place["name"] else 1e9
        if age > weather.EVERY - 5:
            try:
                found = weather.forecast(place)
            except (OSError, ValueError, KeyError):
                self.emit("weather", weather=have, error="Could not reach the weather service")
                return 120
            with self.store.lock:
                self.store.data["weather"] = found
                self.store.save()
            self.emit("weather", weather=found)
            return weather.EVERY
        return weather.EVERY - age

    def watch_toasts(self):
        if not self.store.config["alerts"]["windows"] or os.name != "nt":
            return 10
        last = self.store.data["seen_toast"]
        found, top = toasts.since(last)
        if top != last:
            with self.store.lock:
                self.store.data["seen_toast"] = top
                known = {(n["app"], n["title"], round(n["at"])) for n in self.store.data["notices"]}
                for t in found:
                    if (t["app"], t["title"], round(t["at"])) not in known:
                        self.store.data["notices"].append({"id": secrets.token_hex(6), **t})
                self.store.data["notices"].sort(key=lambda n: -n["at"])
                del self.store.data["notices"][80:]
            self.notices_changed()
        return 15 if self.covered else 4

    def watch_updates(self):
        have = self.store.data["updates"]
        if not have:
            self.closed.wait(20)  # leave the start of the computer alone
        elif (age := time.time() - have["at"]) < updates.EVERY:
            return updates.EVERY - age
        self.look_for_updates()
        return updates.EVERY

    def look_for_updates(self):
        found = updates.look(self.ai.state["hearth"]["version"])
        with self.store.lock:
            self.store.data["updates"] = found
            self.store.save()
        self.emit("updates", updates=found)

    def cover(self, covered):
        """The desktop is hidden behind a big window, so everything can slow down."""
        if covered != self.covered:
            self.covered = covered
            self.emit("covered", covered=covered)

    def files(self):
        """What lies on the desktop, which Sable covers, and the programs that were pinned."""
        out, seen = [], set()
        for folder in desktop_folders():
            try:
                items = sorted(folder.iterdir(), key=lambda p: p.name.lower())
            except OSError:
                continue
            for p in items:
                try:
                    hidden = p.name.startswith(".") or getattr(p.stat(), "st_file_attributes", 0) & 2
                except OSError:
                    hidden = False
                if not hidden and p.name.lower() != "desktop.ini":
                    out.append(p)
        pins = [Path(p) for p in self.store.config["pinned"]]
        result = []
        for p in [*pins, *out]:
            if str(p).lower() not in seen and p.exists():
                seen.add(str(p).lower())
                app = p.suffix.lower() in (".lnk", ".url", ".exe", ".appref-ms")
                result.append({"path": str(p), "name": p.stem if app else p.name, "kind": "app" if app else "folder" if p.is_dir() else "file",
                               "pinned": p in pins})
        return result

    def picture(self):
        """The file behind the home screen, or None when Sable draws the background itself."""
        look = self.store.config["look"]
        path = {"windows": self.host.wallpaper, "picture": lambda: look["picture"]}.get(look["wallpaper"], lambda: "")()
        return Path(path) if path and Path(path).is_file() else None

    def boot(self):
        d, pic = self.store.data, self.picture()
        return {"config": self.store.config, "timers": d["timers"], "reminders": d["reminders"], "notices": d["notices"],
                "weather": d["weather"], "updates": d["updates"], "live": self.live, "ai": self.ai.state, "alerts": self.alerts,
                "covered": self.covered, "popups": self.host.popups, "version": updates.VERSION, "picture": self.picture_key(pic),
                "defaults": DEFAULTS, "user": os.environ.get("USERNAME") or os.environ.get("USER") or "", "windows": os.name == "nt"}

    @staticmethod
    def picture_key(path):
        return f"{path.stat().st_mtime_ns:x}-{path.stat().st_size:x}" if path else ""

    def picture_changed(self):
        self.emit("picture", picture=self.picture_key(self.picture()))

    def close(self):
        self.closed.set()
        self.look_now.set()
        self.agenda.close()


class Api:
    """One method per action. Each gets the request body and returns something JSON can hold."""

    def __init__(self, hub):
        self.hub = hub

    def boot(self, b):
        return self.hub.boot()

    def shown(self, b):
        """The window has drawn its first picture."""
        if not self.hub.ready_in:
            self.hub.step("drawn")
            self.hub.ready_in = time.perf_counter() - LAUNCHED
            print("Start, in seconds:", ", ".join(self.hub.steps))

    def set(self, b):
        config = self.hub.store.set(b.get("key"), b.get("value"))
        self.hub.emit("config", config=config, by=b.get("by"))
        if b.get("key") == "home.place":
            self.hub.look_now.set()
        if str(b.get("key")).startswith("look."):
            self.hub.picture_changed()
        return config

    def places(self, b):
        return weather.places(b.get("q", ""))

    def refresh_weather(self, b):
        with self.hub.store.lock:
            if self.hub.store.data["weather"]:
                self.hub.store.data["weather"]["at"] = 0
        self.hub.look_now.set()

    # -- timers, reminders, and the line to type in --
    def line(self, b):
        text = str(b.get("text", "")).strip()[:4000]
        if not text:
            raise ValueError("Type something first.")
        want = agenda.understand(text)
        if want["do"] == "timer":
            self.hub.agenda.add_timer(want["seconds"], want["label"])
        elif want["do"] == "reminder":
            self.hub.agenda.add_reminder(want["text"], want["due"], want["repeat"])
        elif want["do"] == "ask":
            self.hub.ai.ask(text, self._about(), lambda kind, data: self.hub.emit("ask", kind=kind, data=data))
        return want

    def _about(self):
        now, cfg, d = datetime.now(), self.hub.store.config["home"], self.hub.store.data
        out = [f"It is {now:%A, %d %B %Y, %H:%M}."]
        if (w := d["weather"]) and time.time() - w["at"] < 3 * 3600:
            t = (lambda c: f"{c * 9 / 5 + 32:.0f} °F") if cfg["fahrenheit"] else (lambda c: f"{c:.0f} °C")
            out.append(f"Weather in {w['place']}: {w['sky']}, {t(w['temp'])}, today {t(w['days'][0]['min'])} to {t(w['days'][0]['max'])}.")
        open_ones = [r for r in d["reminders"] if not r["done"]]
        if open_ones:
            out.append("Open reminders: " + "; ".join(
                r["text"] + (f" (due {datetime.fromtimestamp(r['due']):%a %d %b %H:%M})" if r["due"] else "") for r in open_ones[:12]))
        return "\n".join(out)

    def ask_stop(self, b):
        self.hub.ai.stopped.set()

    def ask_clear(self, b):
        self.hub.ai.chat.clear()

    def timer_add(self, b):
        return self.hub.agenda.add_timer(b.get("seconds", 0), b.get("label", ""))

    def timer(self, b):
        self.hub.agenda.timer(b.get("id"), b.get("do"))

    def reminder_add(self, b):
        text = str(b.get("text", ""))
        if "due" in b:
            return self.hub.agenda.add_reminder(text, b["due"], b.get("repeat", "none"), b.get("important"))
        due, repeat, rest = agenda.when(text, datetime.now())  # 'call Sam tomorrow at 9' typed into the list
        return self.hub.agenda.add_reminder(rest or text, due.timestamp() if due else None, repeat, b.get("important"))

    def reminder_edit(self, b):
        self.hub.agenda.edit_reminder(b.get("id"), **{k: b[k] for k in ("text", "due", "repeat", "important") if k in b})

    def reminder(self, b):
        self.hub.agenda.reminder(b.get("id"), b.get("do"))

    # -- notifications --
    def notices_clear(self, b):
        with self.hub.store.lock:
            items, one = self.hub.store.data["notices"], b.get("id")
            items[:] = [n for n in items if n["id"] != one] if one else []
        self.hub.notices_changed()

    def alert_action(self, b):
        key, do = str(b.get("key")), b.get("do")
        kind, _, item = key.partition(":")
        try:
            if kind == "timer":
                self.hub.agenda.timer(item, do if do == "more" else "remove")
            elif kind == "reminder" and do in ("done", "snooze"):
                self.hub.agenda.reminder(item, do)
            elif kind == "hearth" and do == "open":
                self.hub.ai.open_hearth()
        finally:
            self.hub.hush(key)

    def alert_try(self, b):
        self.hub.alert("try", "reminder", "This is how an urgent alert looks", "It stays until you answer it, and never takes over your typing.",
                       [["dismiss", "Got it"]])

    # -- diagnostics, updates and the AI --
    def checkup(self, b):
        h = self.hub
        return {"checks": system.checkup(h.monitor.read(), h.ai.look(), h.store.data["updates"], h.ready_in, h.log), "at": time.time(),
                "about": f"Sable {updates.VERSION}, {platform.system()} {platform.release()} ({platform.version()}), {platform.machine()}"}

    def fix(self, b):
        what = b.get("what")
        if what == "log":
            return self._open(self.hub.log)
        if what not in FIXES:
            raise ValueError("Unknown page.")
        if os.name == "nt":
            os.startfile(FIXES[what])

    def updates_check(self, b):
        self.hub.look_for_updates()
        return self.hub.store.data["updates"]

    def page(self, b):
        """Open the release page of Sable or Hearth in the browser."""
        app = next((a for a in (self.hub.store.data["updates"] or {}).get("apps", []) if a["name"] == b.get("name") and a["page"]), None)
        if app:
            webbrowser.open(app["page"])

    def hearth(self, b):
        self.hub.ai.open_hearth()

    def engine_start(self, b):
        self.hub.ai.start_engine()

    # -- files and programs --
    def files(self, b):
        return self.hub.files()

    def _known(self, path):
        """Only what the Files widget shows can be opened."""
        if path not in {f["path"] for f in self.hub.files()}:
            raise ValueError("That is not on the desktop any more.")
        return Path(path)

    def _open(self, path):
        if os.name == "nt":
            os.startfile(path)
        else:
            subprocess.Popen(["xdg-open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def file_open(self, b):
        self._open(self._known(b.get("path")))

    def file_show(self, b):
        path = self._known(b.get("path"))
        if os.name == "nt":
            subprocess.Popen(f'explorer /select,"{path}"')
        else:
            self._open(path.parent)

    def pin(self, b):
        picked = self.hub.host.pick("program")
        if picked and picked not in self.hub.store.config["pinned"]:
            self.set({"key": "pinned", "value": [*self.hub.store.config["pinned"], picked]})
        return self.hub.files()

    def unpin(self, b):
        self.set({"key": "pinned", "value": [p for p in self.hub.store.config["pinned"] if p != b.get("path")]})
        return self.hub.files()

    def pick_picture(self, b):
        picked = self.hub.host.pick("picture")
        if picked:
            self.set({"key": "look.picture", "value": picked})
            self.set({"key": "look.wallpaper", "value": "picture"})
        return bool(picked)

    # -- Sable itself --
    def autostart(self, b):
        return self.hub.host.autostart(b.get("on"))

    def focus(self, b):
        self.hub.host.reveal()

    def popup_height(self, b):
        self.hub.host.popup_height(int(b.get("height", 0)))

    def quit(self, b):
        threading.Timer(0.2, self.hub.host.quit).start()  # so this answer still arrives


def make_server(hub, token, port=0):
    api = Api(hub)

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _reply(self, status, body, kind="application/json", keep=False):
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "private, max-age=86400" if keep else "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            if kind.startswith(("text/html", "image/svg")):
                self.send_header("Content-Security-Policy", CSP)
            self.end_headers()
            self.wfile.write(data)

        def _host_ok(self):
            # stops other websites from reaching this server through DNS tricks
            return self.headers.get("Host") in (f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}")

        def _allowed(self, given):
            return self._host_ok() and secrets.compare_digest(str(given or "").encode(), token.encode())

        def do_GET(self):
            u = urlsplit(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            if self._host_ok() and u.path.startswith("/ui/"):  # nothing secret in these
                f = HERE / "ui" / u.path.removeprefix("/ui/")
                if f.parent == HERE / "ui" and f.suffix in KINDS and f.is_file():
                    return self._reply(200, f.read_bytes(), KINDS[f.suffix] + "; charset=utf-8")
                return self._reply(404, {"error": "Not found"})
            if not self._allowed(q.get("t")):
                return self._reply(403, {"error": "Open Sable from its own window."})
            if u.path in ("/", "/alert"):
                hub.step("page asked for")
                # the state travels inside the page, so the first picture needs no second request
                page = (HERE / "ui" / ("index.html" if u.path == "/" else "alert.html")).read_text("utf-8")
                state = json.dumps(hub.boot()).replace("<", "\\u003c")
                return self._reply(200, page.replace("{{state}}", state, 1).encode(), "text/html; charset=utf-8")
            if u.path == "/ping":
                return self._reply(200, {"ok": True})
            if u.path == "/events":
                return self._events()
            if u.path == "/picture" and (f := hub.picture()):
                raw = f.read_bytes()
                return self._reply(200, raw, PICTURES.get(f.suffix.lower(), "image/png" if raw[:4] == b"\x89PNG" else "image/jpeg"), True)
            if u.path == "/icon" and any(x["path"] == q.get("path") for x in hub.files()):
                if png := hub.host.icon(q["path"]):
                    return self._reply(200, png, "image/png", True)
            self._reply(404, {"error": "Not found"})

        def _events(self):
            q = queue.Queue()
            with hub.lock:
                hub.listeners.append(q)
            try:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(b": hello\n\n")
                self.wfile.flush()
                while not hub.closed.is_set():
                    try:
                        batch = [q.get(timeout=10)]
                        time.sleep(0.02)
                        while not q.empty() and len(batch) < 100:
                            batch.append(q.get_nowait())
                        self.wfile.write(b"data: " + json.dumps(batch).encode() + b"\n\n")
                    except queue.Empty:
                        self.wfile.write(b": still here\n\n")
                    self.wfile.flush()
            except OSError:
                pass
            finally:
                self.close_connection = True
                with hub.lock:
                    hub.listeners.remove(q)

        def do_POST(self):
            size = int(self.headers.get("Content-Length") or 0)
            if not self._allowed(self.headers.get("X-Sable-Token")) or not 0 <= size <= 5_000_000:
                self.close_connection = True
                return self._reply(403, {"error": "Not allowed"})
            raw = self.rfile.read(size)
            name = urlsplit(self.path).path.removeprefix("/api/")
            fn = getattr(api, name, None) if not name.startswith("_") and name != "hub" else None
            if not callable(fn):
                return self._reply(404, {"error": "Not found"})
            try:
                body = json.loads(raw or b"{}")
                self._reply(200, {"ok": True, "result": fn(body if isinstance(body, dict) else {})})
            except (ValueError, TypeError) as e:
                self._reply(400, {"error": str(e)})
            except OSError as e:
                self._reply(500, {"error": e.strerror or str(e)})

    class Server(ThreadingHTTPServer):
        daemon_threads = True

        def handle_error(self, request, client_address):
            if not isinstance(sys.exc_info()[1], OSError):  # a closed window is not an error
                super().handle_error(request, client_address)

    server = Server(("127.0.0.1", port), Handler)
    server.api = api
    return server


def running_instance(path):
    try:
        d = json.loads(path.read_text("utf-8"))
        with urllib.request.urlopen(f"http://127.0.0.1:{int(d['port'])}/ping?t={d['token']}", timeout=2) as r:
            return d if json.load(r).get("ok") else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def call_instance(d, name):
    req = urllib.request.Request(f"http://127.0.0.1:{d['port']}/api/{name}", b"{}", {"X-Sable-Token": d["token"]})
    urllib.request.urlopen(req, timeout=5).close()


def main():
    ap = argparse.ArgumentParser(prog="sable", description="A home screen for Windows with local AI.")
    ap.add_argument("--no-window", action="store_true", help="print the address instead of opening the home screen")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--quit", action="store_true", help="close the running Sable")
    ap.add_argument("--version", action="version", version="Sable " + updates.VERSION)
    a = ap.parse_args()
    folder = Path.home() / ".sable"
    note = folder / "instance.json"
    other = None if a.no_window else running_instance(note)
    if other:  # already there, so bring the home screen into view, or end it
        call_instance(other, "quit" if a.quit else "focus")
        return 0
    if a.quit:
        return 0
    hub = Hub()
    if sys.stderr is None or getattr(sys, "frozen", False):  # the packaged app has no console, so errors go to a file
        sys.stdout = sys.stderr = open(hub.log, "w", encoding="utf-8", errors="replace", buffering=1)
    token = secrets.token_urlsafe(24)
    server = make_server(hub, token, a.port)
    url = f"http://127.0.0.1:{server.server_port}/?t={token}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        if a.no_window:
            hub.start()
            print(url, flush=True)
            threading.Event().wait()
        note.write_text(json.dumps({"port": server.server_port, "token": token}), "utf-8")
        hub.step("server")
        import desktop
        hub.step("window library")
        desktop.run(hub, url)
    except KeyboardInterrupt:
        pass
    finally:
        if not a.no_window:
            note.unlink(missing_ok=True)
        hub.close()
        server.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
