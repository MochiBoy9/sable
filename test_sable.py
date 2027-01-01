"""Run with: python -m unittest. No internet, no graphics card and no window needed."""
import json
import os
import queue
import sqlite3
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from contextlib import closing
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

import agenda
import ai
import sable
import store
import system
import toasts
import updates
import weather

NOW = datetime(2027, 1, 1, 17, 36)  # a Friday


class Sentences(unittest.TestCase):
    def due(self, text, now=NOW):
        r = agenda.understand(text, now)
        self.assertEqual(r["do"], "reminder", text)
        return r["text"], r["due"] and datetime.fromtimestamp(r["due"]).strftime("%a %d %H:%M"), r["repeat"]

    def test_timers(self):
        for text, seconds, label in (("set a timer for 10 minutes", 600, ""), ("10 min pasta timer", 600, "Pasta"), ("timer 1h30 for laundry", 5400, "Laundry"),
                                     ("half an hour timer", 1800, ""), ("timer 90s", 90, ""), ("1 hour 30 timer", 5400, "")):
            self.assertEqual(agenda.understand(text, NOW), {"do": "timer", "seconds": seconds, "label": label}, text)

    def test_reminders(self):
        for text, want in (
                ("remind me to call mom at 7pm", ("Call mom", "Fri 01 19:00", "none")),
                ("remind me to call mom at 5pm", ("Call mom", "Sat 02 17:00", "none")),
                ("remind me at 7 to eat", ("Eat", "Fri 01 19:00", "none")),
                ("remind me in 20 minutes to check the oven", ("Check the oven", "Fri 01 17:56", "none")),
                ("remind me in two weeks to renew the pass", ("Renew the pass", "Fri 15 09:00", "none")),
                ("remind me to take out trash every monday at 8pm", ("Take out trash", "Mon 04 20:00", "weekly")),
                ("remind me tomorrow morning to email Sam", ("Email Sam", "Sat 02 09:00", "none")),
                ("remind me to pay rent on friday", ("Pay rent", "Fri 08 09:00", "none")),
                ("reminder: stand up every weekday at 10", ("Stand up", "Mon 04 10:00", "weekdays")),
                ("remind me to read chapter 3 tonight", ("Read chapter 3", "Fri 01 20:00", "none")),
                ("remind me to buy milk", ("Buy milk", None, "none"))):
            self.assertEqual(self.due(text), want, text)

    def test_questions_stay_questions(self):
        for text in ("why is the sky blue", "what is a timer of 5 minutes good for", "how do I set a timer for 5 minutes in Python"):
            self.assertEqual(agenda.understand(text, NOW)["do"], "ask", text)

    def test_repeats(self):
        at = lambda *a: datetime(*a).timestamp()
        self.assertEqual(agenda.following(at(2027, 1, 31, 9), "monthly", at(2027, 1, 31, 10)), at(2027, 2, 28, 9))
        self.assertEqual(agenda.following(at(2027, 1, 1, 9), "weekdays", at(2027, 1, 1, 10)), at(2027, 1, 4, 9))
        self.assertEqual(agenda.following(at(2027, 1, 1, 9), "daily", at(2027, 1, 5, 10)), at(2027, 1, 6, 9))


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.home = Path(t.name)
        self.hub = sable.Hub(self.home)
        self.addCleanup(self.hub.close)
        self.hub.host = mock.Mock(wraps=sable.Host(), popups=True)


class Settings(Base):
    def test_kept_and_repaired(self):
        s = self.hub.store
        s.set("look.glass", 70)
        self.assertEqual(store.Store(s.dir).config["look"]["glass"], 70)
        (s.dir / "config.json").write_text('{"look": {"glass": "x", "scene": "fjord", "odd": 1}, "widgets": [{"id": 1}]}')
        again = store.Store(s.dir).config
        self.assertEqual((again["look"]["glass"], again["look"]["scene"], "odd" in again["look"]), (42, "fjord", False))
        self.assertEqual(again["widgets"], store.DEFAULTS["widgets"])
        (s.dir / "config.json").write_text("{half a fi")
        self.assertEqual(store.Store(s.dir).config, store.DEFAULTS)
        self.assertTrue((s.dir / "config.damaged").exists())

    def test_refuses_nonsense(self):
        for key, value in (("look.glass", "much"), ("look", {}), ("nope", 1), ("look.motion", 1), ("widgets", [{"type": "x"}]),
                           ("widgets", [dict(store.DEFAULTS["widgets"][0], type="evil")]), ("widgets", [store.DEFAULTS["widgets"][0]] * 2)):
            with self.assertRaises(ValueError, msg=key):
                self.hub.store.set(key, value)

    def test_original_layout_has_no_overlap(self):
        for cols in (16, 17, 18, 22):  # the same sums as col() in ui/home.js
            seen = {}
            for w in store.DEFAULTS["widgets"]:
                c = w["x"] if w["a"] == "l" else cols - w["x"] - w["w"] if w["a"] == "r" else int((cols - w["w"]) / 2 + .5) + w["x"]
                for x in range(c, c + w["w"]):
                    for y in range(w["y"], w["y"] + w["h"]):
                        self.assertNotIn((x, y), seen, f"{w['id']} on {seen.get((x, y))} with {cols} columns")
                        seen[x, y] = w["id"]


class Alerts(Base):
    def test_timer_rings_until_stopped(self):
        t = self.hub.agenda.add_timer(60, "Tea")
        self.hub.agenda.tick(time.time() + 61)
        self.assertEqual(self.hub.alerts[0]["title"], "Tea")
        self.hub.host.popup.assert_called()
        self.assertEqual(self.hub.host.sound.call_args[0][0], "alarm")
        sable.Api(self.hub).alert_action({"key": "timer:" + t["id"], "do": "more"})
        self.assertEqual((self.hub.alerts, self.hub.agenda.timers[0]["state"]), ([], "running"))
        sable.Api(self.hub).alert_action({"key": "timer:" + t["id"], "do": "remove"})
        self.assertEqual(self.hub.agenda.timers, [])

    def test_pause_keeps_the_rest(self):
        t = self.hub.agenda.add_timer(100)
        self.hub.agenda.timer(t["id"], "pause")
        self.hub.agenda.tick(time.time() + 500)
        self.assertEqual(self.hub.alerts, [])
        self.hub.agenda.timer(t["id"], "resume")
        self.assertAlmostEqual(t["ends"] - time.time(), 100, delta=1)

    def test_only_important_reminders_when_asked(self):
        self.hub.store.set("alerts.reminders", "important")
        a = self.hub.agenda
        a.add_reminder("Quiet", time.time() + 5)
        a.add_reminder("Loud", time.time() + 5, important=True)
        a.tick(time.time() + 6)
        self.assertEqual([x["title"] for x in self.hub.alerts], ["Loud"])
        self.assertEqual({n["title"] for n in self.hub.store.data["notices"]}, {"Quiet", "Loud"})
        a.tick(time.time() + 7)
        self.assertEqual(len(self.hub.alerts), 1)

    def test_repeating_reminder_moves_on(self):
        a = self.hub.agenda
        r = a.add_reminder("Pills", time.time() - 10, "daily")
        a.tick(time.time())
        a.reminder(r["id"], "done")
        self.assertGreater(r["due"], time.time() + 80000)
        self.assertEqual((r["done"], r["fired"], self.hub.alerts), (None, False, []))

    def test_ordinary_things_never_pop_up(self):
        self.hub.notice("Mail", "Hello")
        self.hub.host.popup.assert_not_called()
        self.assertEqual(self.hub.alerts, [])

    def test_low_battery_once(self):
        self.hub.monitor.read = lambda: {"battery": {"pct": 9, "charging": False}, "disks": []}
        self.hub.watch_system()
        self.hub.watch_system()
        self.assertEqual(len([n for n in self.hub.store.data["notices"] if n["app"] == "Battery"]), 1)
        self.hub.monitor.read = lambda: {"battery": {"pct": 10, "charging": True}, "disks": []}
        self.hub.watch_system()
        self.assertEqual(self.hub.alerts, [])


class Weather(unittest.TestCase):
    def test_shape_and_next_change(self):
        t, n = 1_800_000_000, 30
        d = {"utc_offset_seconds": 3600, "current": {"temperature_2m": 5, "apparent_temperature": 2, "relative_humidity_2m": 80, "wind_speed_10m": 10, "weather_code": 3, "is_day": 1},
             "hourly": {"time": [t + i * 3600 for i in range(n)], "temperature_2m": [5] * n, "weather_code": [3, 3, 3, 61, 61] + [2] * 25, "precipitation_probability": [0, None, 10, 70, 80] + [0] * 25, "is_day": [1] * n},
             "daily": {k: [1] * 7 for k in ("time", "weather_code", "temperature_2m_max", "temperature_2m_min", "sunrise", "sunset", "uv_index_max", "precipitation_probability_max")}}
        w = weather.shape(d, {"name": "Oslo"}, now=t + 60)
        self.assertEqual((w["sky"], len(w["hours"]), len(w["days"])), ("Cloudy", 25, 7))
        self.assertEqual(w["soon"], {"what": "Rain", "at": t + 3 * 3600})
        self.assertEqual(weather.soon(w["hours"][3:])["what"], "Rain stops")
        self.assertIsNone(weather.soon(w["hours"][5:]))


class Toasts(unittest.TestCase):
    def test_reads_new_ones_only(self):
        with tempfile.TemporaryDirectory() as t:
            db = Path(t) / "wpn.db"
            toast = lambda title, more="": f'<toast {more}><visual><binding template="ToastGeneric"><text>{title}</text><text>Body</text><text placement="attribution">via</text></binding></visual></toast>'.encode()
            with closing(sqlite3.connect(db)) as c:
                c.execute('CREATE TABLE Notification("Order" INTEGER PRIMARY KEY, Id INTEGER, HandlerId INTEGER, Type TEXT, Payload BLOB, ArrivalTime INT64)')
                c.execute("CREATE TABLE NotificationHandler(RecordId INTEGER PRIMARY KEY, PrimaryId TEXT)")
                c.execute("INSERT INTO NotificationHandler VALUES (1, 'com.squirrel.Discord.Discord')")
                at = lambda s: int((s + toasts.EPOCH) * 10_000_000)
                c.executemany("INSERT INTO Notification(HandlerId, Type, Payload, ArrivalTime) VALUES (1, ?, ?, ?)", [
                    ("toast", toast("Old"), at(100)), ("tile", toast("Tile"), at(300)), ("toast", toast("New", 'scenario="alarm"'), at(200)),
                    ("toast", b"<broken", at(210)), ("toast", b'<!DOCTYPE x [<!ENTITY a "b">]><toast/>', at(220))])
                c.commit()
            found, top = toasts.since(at(150), db)
            self.assertEqual(found, [{"app": "Discord", "title": "New", "body": "Body", "urgent": True, "at": 200.0}])
            self.assertEqual(top, at(220))
            self.assertEqual(toasts.since(5, Path(t) / "none.db"), ([], 5))

    def test_names(self):
        self.assertEqual(toasts.app_name("Microsoft.OutlookForWindows_8wekyb3d8bbwe!App"), "Outlook")
        self.assertEqual(toasts.app_name(r"{6D809377}\Some Tool\SomeTool.exe"), "Some Tool")


class Fake(HTTPServer):
    """Plays both Ollama and Hearth."""

    def __init__(self, answers):
        self.seen = []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                outer.seen.append((self.path, json.loads(body or b"{}"), self.headers.get("X-Hearth-Token")))
                status, out = answers(self.path, json.loads(body or b"{}"))
                self.send_response(status)
                self.end_headers()
                self.wfile.write(out if isinstance(out, bytes) else json.dumps(out).encode())
            do_POST = do_GET
        super().__init__(("127.0.0.1", 0), H)
        threading.Thread(target=self.serve_forever, daemon=True).start()


class LocalAI(Base):
    def serve(self, answers):
        s = Fake(answers)
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        a = self.hub.ai
        a.ollama, a.studio = f"http://127.0.0.1:{s.server_port}", "http://127.0.0.1:9"
        folder = self.home / ".hearth"
        folder.mkdir()
        (folder / "instance.json").write_text(json.dumps({"port": s.server_port, "token": "secret"}))
        (folder / "config.json").write_text(json.dumps({"model": {"provider": "ollama", "name": "qwen"}}))
        return s

    def test_hearth_needs_an_answer(self):
        pending = [{"id": "a1", "kind": "tool"}]
        s = self.serve(lambda path, b: (200, {
            "/api/ps": {"models": [{"name": "qwen", "size": 2 ** 33, "size_vram": 2 ** 32}]},
            "/api/sessions": {"result": [{"id": "s1", "title": "Fix it", "busy": True}, {"id": "s2", "title": "Old", "busy": False}]},
            "/api/open": {"result": {"pending": pending}}}.get(path, {})))
        self.hub.watch_ai()
        st = self.hub.ai.state
        self.assertEqual(st["loaded"], [{"name": "qwen", "gb": 8.0, "gpu_pct": 50}])
        self.assertEqual([w["title"] for w in st["hearth"]["working"]], ["Fix it"])
        self.assertEqual(self.hub.alerts[0]["title"], "Hearth needs an answer")
        self.assertIn("secret", [t for p, _, t in s.seen if p == "/api/sessions"])
        pending.clear()
        self.hub.watch_ai()
        self.assertEqual(self.hub.alerts, [])

    def test_nothing_running(self):
        self.hub.ai.ollama = self.hub.ai.studio = "http://127.0.0.1:9"
        self.assertFalse(any(e["ok"] for e in self.hub.ai.look()["engines"]))
        with self.assertRaises(ValueError):
            self.hub.ai.pick()

    def test_ask(self):
        def answers(path, b):
            if path == "/api/tags":
                return 200, {"models": [{"name": "small", "size": 1}, {"name": "qwen", "size": 9}]}
            if path == "/api/chat":
                return (400, {"error": "no think"}) if "think" in b else (200, b'{"message":{"content":"Hel"}}\n{"message":{"content":"lo"},"done":true}\n')
            return 200, {}
        s = self.serve(answers)
        self.hub.ai.look()
        told, done = [], threading.Event()
        self.hub.ai.ask("hi", "It is Friday.", lambda k, d: (told.append((k, d)), k in ("done", "error") and done.set()))
        self.assertTrue(done.wait(10))
        self.assertEqual(told, [("model", "qwen"), ("text", "Hel"), ("text", "lo"), ("done", "")])
        self.assertIn("It is Friday.", s.seen[-1][1]["messages"][0]["content"])

    def test_answer_reaches_the_window(self):
        self.serve(lambda path, b: (200, {"models": [{"name": "qwen"}]}) if path == "/api/tags" else (200, b'{"message":{"content":"Blue"}}\n'))
        q = queue.Queue()
        self.hub.listeners.append(q)
        self.assertEqual(sable.Api(self.hub).line({"text": "why is the sky blue"})["do"], "ask")
        got = [q.get(timeout=10) for _ in range(3)]
        self.assertEqual(got, [{"type": "ask", "kind": k, "data": d} for k, d in (("model", "qwen"), ("text", "Blue"), ("done", ""))])


class Server(Base):
    def setUp(self):
        super().setUp()
        self.server = sable.make_server(self.hub, "tok")
        self.addCleanup(self.server.server_close)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def get(self, path, body=None, **headers):
        r = urllib.request.Request(self.base + path, None if body is None else json.dumps(body).encode(), headers)
        try:
            with urllib.request.urlopen(r, timeout=10) as f:
                return f.status, f.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def test_needs_the_secret(self):
        self.assertEqual(self.get("/")[0], 403)
        self.assertEqual(self.get("/?t=wrong")[0], 403)
        self.assertEqual(self.get("/api/boot", {})[0], 403)
        self.assertEqual(self.get("/?t=tok", Host="evil.example")[0], 403)
        self.assertEqual(self.get("/ui/../sable.py")[0], 404)
        self.assertEqual(self.get("/api/_open", {}, **{"X-Sable-Token": "tok"})[0], 404)
        self.assertEqual(self.get("/ui/home.js")[0], 200)

    def test_page_cannot_be_broken_out_of(self):
        self.hub.notice("Evil", "</script><script>alert(1)</script>")
        status, page = self.get("/?t=tok")
        self.assertEqual(status, 200)
        self.assertNotIn(b"</script><script>alert", page)
        state = page.split(b'id="state">')[1].split(b"</script>")[0]
        self.assertEqual(json.loads(state)["notices"][0]["title"], "</script><script>alert(1)</script>")

    def test_only_desktop_files_open(self):
        folder = self.home / "Desktop"
        folder.mkdir()
        (folder / "a.txt").write_text("x")
        with mock.patch.object(sable, "desktop_folders", lambda: [folder]), mock.patch.object(sable.Api, "_open") as opened:
            token = {"X-Sable-Token": "tok"}
            self.assertEqual([f["name"] for f in json.loads(self.get("/api/files", {}, **token)[1])["result"]], ["a.txt"])
            self.assertEqual(self.get("/api/file_open", {"path": os.path.abspath("sable.py")}, **token)[0], 400)
            opened.assert_not_called()
            self.assertEqual(self.get("/api/file_open", {"path": str(folder / "a.txt")}, **token)[0], 200)
            opened.assert_called_once()
            self.assertEqual(self.get("/api/fix", {"what": "cmd.exe"}, **token)[0], 400)

    def test_line(self):
        token = {"X-Sable-Token": "tok"}
        self.assertEqual(json.loads(self.get("/api/line", {"text": "timer 5 min"}, **token)[1])["result"]["do"], "timer")
        self.assertEqual(len(self.hub.agenda.timers), 1)


class Computer(unittest.TestCase):
    def test_checkup(self):
        live = system.Monitor().read()
        self.assertGreater(live["memory"]["total"], 0)
        live["disks"] = [{"name": "C:", "free": 2, "total": 100, "pct": 98}]
        empty = ai.AI(tempfile.gettempdir())._empty()
        with mock.patch.object(system, "drive_health", lambda: [("Disk", "Warning")]):
            checks = system.checkup(live, empty, {"windows": ["KB1"]}, 1.2, None)
        states = {c["name"]: c["state"] for c in checks}
        self.assertEqual((states["Storage C:"], states["Disk"], states["Windows Update"], states["Sable"]), ("bad", "bad", "look", "good"))
        self.assertEqual(checks[0]["state"], "bad")

    def test_versions(self):
        self.assertTrue(updates.number("v0.10.0") > updates.number("0.9"))
        self.assertIsNone(updates.number("beta"))
        with mock.patch.object(system, "powershell", lambda *a: "found\nKB1\n\nKB2\n"):
            self.assertEqual(updates.windows(), ["KB1", "KB2"])
        with mock.patch.object(system, "powershell", lambda *a: ""):
            self.assertIsNone(updates.windows())


if __name__ == "__main__":
    unittest.main()
