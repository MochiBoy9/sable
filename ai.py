"""Sable's view of the local AI: what Hearth is doing, which model is loaded, and quick answers for the Ask widget."""
import json
import os
import subprocess
import threading
import urllib.error
import urllib.request
from pathlib import Path

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _call(url, body=None, headers=None, timeout=2):
    data = None if body is None else json.dumps(body).encode()
    return urllib.request.urlopen(urllib.request.Request(url, data, {"Content-Type": "application/json", **(headers or {})}), timeout=timeout)


def _json(*a, **k):
    with _call(*a, **k) as r:
        return json.load(r)


def _read(path):
    try:
        return json.loads(Path(path).read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def _ollama_base():
    host = os.environ.get("OLLAMA_HOST") or "127.0.0.1:11434"
    host = host.split("://")[-1].rstrip("/")
    name, _, port = host.partition(":")
    return f"http://{'127.0.0.1' if name in ('', '0.0.0.0') else name}:{port or 11434}"


class AI:
    def __init__(self, home):
        self.hearth_dir = Path(home) / ".hearth"
        self.app = Path(os.environ.get("LOCALAPPDATA") or Path(home) / "AppData" / "Local") / "Programs" / "Hearth"
        self.ollama = _ollama_base()
        self.studio = (os.environ.get("LMSTUDIO_HOST") or "http://127.0.0.1:1234").rstrip("/")
        self.state, self.chat, self.stopped, self.busy = self._empty(), [], threading.Event(), threading.Lock()

    def _empty(self):
        return {"hearth": {"installed": (self.app / "Hearth.exe").exists(), "running": False, "working": [], "waiting": [], "version": ""},
                "engines": [{"id": "ollama", "label": "Ollama", "ok": False}, {"id": "lmstudio", "label": "LM Studio", "ok": False}],
                "loaded": [], "model": None}

    # -- status --
    def look(self):
        """A fresh status. Everything here is on this computer, so it is quick, and nothing running means nothing waits."""
        s = self._empty()
        try:
            s["hearth"]["version"] = (self.app / "version.txt").read_text("ascii").strip()
        except (OSError, ValueError):
            pass
        try:
            for m in _json(self.ollama + "/api/ps").get("models") or []:
                size = m.get("size") or 0
                s["loaded"].append({"name": m.get("name", ""), "gb": round(size / 1024 ** 3, 1),
                                    "gpu_pct": round(100 * (m.get("size_vram") or 0) / size) if size else None})
            s["engines"][0]["ok"] = True
        except (OSError, ValueError):
            pass
        try:
            for m in _json(self.studio + "/api/v0/models").get("data") or []:
                if m.get("state") == "loaded":
                    s["loaded"].append({"name": m.get("id", ""), "gb": None, "gpu_pct": None})
            s["engines"][1]["ok"] = True
        except (OSError, ValueError):
            pass
        self._hearth(s["hearth"])
        picked = _read(self.hearth_dir / "config.json").get("model")
        if isinstance(picked, dict) and picked.get("name"):
            s["model"] = {"provider": str(picked.get("provider")), "name": str(picked["name"])}
        self.state = s
        return s

    def _hearth(self, h):
        """Hearth notes its address while its window is open. Its own API then says what it is working on."""
        d = _read(self.hearth_dir / "instance.json")
        try:
            base, key = f"http://127.0.0.1:{int(d['port'])}", {"X-Hearth-Token": str(d["token"])}
            for one in _json(base + "/api/sessions", {}, key)["result"]:
                if one.get("busy"):
                    h["working"].append({"id": one["id"], "title": one["title"]})
            h["running"] = True
            for one in h["working"]:
                asks = _json(base + "/api/open", {"session": one["id"]}, key)["result"].get("pending") or []
                h["waiting"] += [{"id": str(a.get("id")), "title": one["title"]} for a in asks]
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def open_hearth(self):
        d = _read(self.hearth_dir / "instance.json")
        try:
            _call(f"http://127.0.0.1:{int(d['port'])}/api/focus", {}, {"X-Hearth-Token": str(d["token"])}, 5).close()
            return
        except (OSError, ValueError, KeyError, TypeError):
            pass
        exe = self.app / "Hearth.exe"
        if not exe.exists():
            raise ValueError("Hearth is not installed on this computer.")
        subprocess.Popen([str(exe)], cwd=str(self.app), close_fds=True, env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})

    def start_engine(self):
        exe = Path(os.environ.get("LOCALAPPDATA") or "") / "Programs" / "Ollama" / "ollama app.exe"
        if not exe.exists():
            raise ValueError("Ollama is not installed. Get it from ollama.com.")
        subprocess.Popen([str(exe)], creationflags=NO_WINDOW, close_fds=True)

    # -- quick answers --
    def pick(self):
        """The model Hearth is set to, then whatever is loaded, then the smallest one that can chat."""
        want, tags, studio = self.state["model"], [], []
        try:
            tags = [m for m in _json(self.ollama + "/api/tags", timeout=5).get("models") or [] if "embed" not in m.get("name", "")]
        except (OSError, ValueError):
            pass
        try:
            studio = [m for m in _json(self.studio + "/api/v0/models", timeout=5).get("data") or [] if m.get("type") != "embeddings"]
        except (OSError, ValueError):
            pass
        have = [("ollama", m["name"]) for m in sorted(tags, key=lambda m: m.get("size") or 0)] + [("lmstudio", m["id"]) for m in studio]
        if want and (want["provider"], want["name"]) in have:
            return want["provider"], want["name"]
        loaded = {m["name"] for m in self.state["loaded"]}
        found = next((m for m in have if m[1] in loaded), have[0] if have else None)
        if not found:
            raise ValueError("No local model is ready. Start Ollama or LM Studio, and get a model in Hearth.")
        return found

    def ask(self, text, about, tell):
        """Answer in the background. tell(kind, data) gets 'model', 'text', 'done' and 'error'."""
        if not self.busy.acquire(blocking=False):
            raise ValueError("The last question is still being answered.")
        self.stopped.clear()

        def work():
            said = ""
            try:
                provider, model = self.pick()
                tell("model", model)
                system = ("You are the quick answer bar of Sable, a home screen on the user's own computer. Answer in plain sentences, in at "
                          "most about 80 words unless asked for more. You cannot open programs, browse the web or change anything here; "
                          "for work on files, suggest Hearth.\n\n" + about)
                messages = [{"role": "system", "content": system}, *self.chat[-8:], {"role": "user", "content": text}]
                for part in (self._ollama if provider == "ollama" else self._studio)(model, messages):
                    if self.stopped.is_set():
                        break
                    said += part
                    tell("text", part)
                if said:
                    self.chat += [{"role": "user", "content": text}, {"role": "assistant", "content": said}]
                    tell("done", "")
                else:
                    tell("error", "Stopped." if self.stopped.is_set() else "The model ended without an answer.")
            except (OSError, ValueError, KeyError, IndexError) as e:
                tell("error", str(e) if isinstance(e, ValueError) and not isinstance(e, json.JSONDecodeError) else
                     f"The model stopped answering. {e}")
            finally:
                self.busy.release()
        threading.Thread(target=work, daemon=True).start()

    def _ollama(self, model, messages):
        body = {"model": model, "messages": messages, "stream": True, "think": False}
        try:
            r = _call(self.ollama + "/api/chat", body, timeout=300)
        except urllib.error.HTTPError as e:
            if e.code != 400:
                raise
            body.pop("think")  # some models cannot have their thinking switched off
            r = _call(self.ollama + "/api/chat", body, timeout=300)
        with r:
            for line in r:
                d = json.loads(line)
                if d.get("error"):
                    raise ValueError(str(d["error"]))
                if part := (d.get("message") or {}).get("content"):
                    yield part

    def _studio(self, model, messages):
        with _call(self.studio + "/v1/chat/completions", {"model": model, "messages": messages, "stream": True}, timeout=300) as r:
            for line in r:
                line = line.decode("utf-8", "replace").strip()
                if line.startswith("data:") and line != "data: [DONE]":
                    for c in json.loads(line[5:]).get("choices") or []:
                        if part := (c.get("delta") or {}).get("content"):
                            yield part
