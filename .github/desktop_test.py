"""Installs the built Sable on a real Windows desktop and checks the promises that only hold there: it stays behind other windows,
survives 'Show desktop' and a restart of Explorer, and its alerts never take the keyboard away. Saves pictures in shots/."""
import ctypes
import json
import os
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from ctypes import wintypes as W
from pathlib import Path

from PIL import ImageGrab

u = ctypes.WinDLL("user32")
u.SetProcessDPIAware()
u.WindowFromPoint.restype, u.WindowFromPoint.argtypes = W.HWND, [W.POINT]
u.GetAncestor.restype, u.GetAncestor.argtypes = W.HWND, [W.HWND, W.UINT]
u.FindWindowW.restype, u.FindWindowW.argtypes = W.HWND, [W.LPCWSTR, W.LPCWSTR]
u.GetForegroundWindow.restype = W.HWND
u.SetWindowPos.argtypes = [W.HWND, W.HWND] + [ctypes.c_int] * 4 + [W.UINT]
u.GetWindowTextW.argtypes, u.GetClassNameW.argtypes = [W.HWND, W.LPWSTR, ctypes.c_int], [W.HWND, W.LPWSTR, ctypes.c_int]
u.SetForegroundWindow.argtypes = [W.HWND]
u.ShowWindowAsync.argtypes = [W.HWND, ctypes.c_int]
u.GetWindowLongPtrW.restype, u.GetWindowLongPtrW.argtypes = ctypes.c_ssize_t, [W.HWND, ctypes.c_int]

root = Path(__file__).resolve().parent.parent
shots = root / "shots"
shots.mkdir(exist_ok=True)
home = Path.home() / ".sable"
exe = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Sable" / "Sable.exe"
failed = []


def check(name, ok, more=""):
    print(("ok    " if ok else "FAIL  ") + name, more, flush=True)
    if not ok:
        failed.append(name)


def name(hwnd):
    t, c = ctypes.create_unicode_buffer(200), ctypes.create_unicode_buffer(200)
    u.GetWindowTextW(hwnd, t, 200)
    u.GetClassNameW(hwnd, c, 200)
    return f"{t.value or '-'} [{c.value}]"


def at(x, y):
    """Title and class of the top-level window that is seen at a point."""
    return name(u.GetAncestor(u.WindowFromPoint(W.POINT(x, y)), 2))


def shot(file):
    """Save a picture, and return how many different colors the screen shows. A blank window has a handful."""
    try:
        picture = ImageGrab.grab()
        picture.save(shots / f"{file}.png")
        return len(set(picture.resize((160, 120)).getdata()))
    except OSError as e:
        print("no picture:", e)
        return 0


def wait(what, seconds=40):
    end = time.time() + seconds
    while time.time() < end:
        try:
            if found := what():
                return found
        except (OSError, ValueError, KeyError):
            pass
        time.sleep(0.2)
    return None


def instance():
    d = json.loads((home / "instance.json").read_text("utf-8"))
    urllib.request.urlopen(f"http://127.0.0.1:{d['port']}/ping?t={d['token']}", timeout=2).close()
    return d


def call(method, **body):
    d = instance()
    r = urllib.request.Request(f"http://127.0.0.1:{d['port']}/api/{method}", json.dumps(body).encode(), {"X-Sable-Token": d["token"]})
    with urllib.request.urlopen(r, timeout=60) as f:
        return json.load(f)["result"]


def click(x, y):
    u.SetCursorPos(x, y)
    time.sleep(0.1)
    u.mouse_event(2, 0, 0, 0, 0)
    u.mouse_event(4, 0, 0, 0, 0)
    time.sleep(0.8)


def shown():
    return urllib.request.urlopen and any(c["name"] == "Sable" and "Ready 0.0" not in c["text"] for c in call("checkup")["checks"])


def clear():
    """A fresh test machine shows the last page of Windows' own setup, or the Start menu, over everything."""
    subprocess.run(["powershell", "-Command", "Stop-Process -Name WWAHost,CloudExperienceHost,UserOOBEBroker,msoobe -Force -ErrorAction SilentlyContinue"])
    time.sleep(1)
    if "Windows.UI.Core.CoreWindow" in at(w // 2, h // 3):
        u.keybd_event(0x1B, 0, 0, 0)  # Esc
        u.keybd_event(0x1B, 0, 2, 0)
        time.sleep(1)


w, h = u.GetSystemMetrics(0), u.GetSystemMetrics(1)
print("Windows", sys.getwindowsversion(), f"{w}x{h}", "explorer:", bool(u.FindWindowW("Shell_TrayWnd", None)))
desktop = Path(os.environ["USERPROFILE"]) / "Desktop"
desktop.mkdir(exist_ok=True)
(desktop / "Shopping list.txt").write_text("milk")
home.mkdir(exist_ok=True)
(home / "config.json").write_text(json.dumps({"welcomed": True, "home": {"place": {"name": "Lisbon", "lat": 38.72, "lon": -9.13}}}))
clear()
subprocess.run(["powershell", "-Command", "(New-Object -ComObject Shell.Application).MinimizeAll()"])  # GitHub's own console
time.sleep(1)
shot("0-before")
print("in front at first:", at(w // 2, h // 3))

subprocess.run(["powershell", "-ExecutionPolicy", "Bypass", "-File", str(root / "dist" / "Sable" / "install.ps1"), "-NoStart"], check=True)
t = time.time()
subprocess.Popen([str(exe)])
d = wait(instance)
if not d:
    print((home / "sable.log").read_text("utf-8", "replace") if (home / "sable.log").exists() else "no log")
    sys.exit("Sable did not start.")
ready = wait(shown)
check("draws its first picture", bool(ready))
sable = u.FindWindowW(None, "Sable")
print("window", name(sable), "owner", name(u.GetWindowLongPtrW(sable, -8)))
print((home / "sable.log").read_text("utf-8", "replace"))
time.sleep(4)
colors = shot("1-home")
check("draws more than a blank page", colors > 500, f"{colors} colors")
mid = (w // 2, h // 3)
clear()
call("focus")  # what starting Sable a second time does: put other windows away
time.sleep(2)
check("comes into view when asked", at(*mid).startswith("Sable ["), at(*mid))
check("is not in Alt+Tab or the taskbar", bool(u.GetWindowLongPtrW(sable, -20) & 0x80))
check("starts at sign-in", call("autostart") is True)

pad = subprocess.Popen(["notepad.exe"])
note = wait(lambda: next((x for x in [u.FindWindowW("Notepad", None)] if x), None), 20)
if note:
    u.SetWindowPos(note, 0, w // 4, h // 4, w // 2, h // 2, 0x40)
    u.SetForegroundWindow(note)
    time.sleep(1.5)
    check("another window is above it", "Notepad" in at(*mid), at(*mid))
    click(w // 2, 12)
    check("stays behind after a click on it", "Notepad" in at(*mid), at(*mid))
    print("keyboard after the click:", name(u.GetForegroundWindow()))
    u.SetForegroundWindow(note)
    click(w // 2, h // 2)
    before = u.GetForegroundWindow()
    call("alert_try")
    pop = wait(lambda: u.FindWindowW(None, "Sable alert"), 15)
    t = time.time()
    up = wait(lambda: at(w - 200, 60).startswith("Sable alert"), 15)
    print(f"alert after {time.time() - t:.1f} s")
    r = W.RECT()
    u.GetWindowRect(W.HWND(pop or 0), ctypes.byref(r))
    time.sleep(1)
    shot("2-alert")
    check("an urgent alert shows above everything", up, f"{at(w - 200, 60)}, alert window at {r.left},{r.top},{r.right},{r.bottom}")
    check("the alert does not take the keyboard", u.GetForegroundWindow() == before, f"{name(before)} -> {name(u.GetForegroundWindow())}")
    call("alert_action", key="try", do="dismiss")
    time.sleep(1)
    check("the alert goes away", not at(w - 200, 60).startswith("Sable alert"), at(w - 200, 60))

subprocess.run(["powershell", "-Command", "(New-Object -ComObject Shell.Application).ToggleDesktop()"])
time.sleep(2)
shot("3-show-desktop")
check("stays when Windows shows the desktop", at(*mid).startswith("Sable ["), at(*mid))

files = call("files")
print([f["name"] for f in files])
check("lists the desktop files", any(f["name"] == "Shopping list.txt" for f in files))
ok = 0
for f in files:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{d['port']}/icon?" + urllib.parse.urlencode({"t": d["token"], "path": f["path"]})) as r:
            ok += r.read(4) == b"\x89PNG"
    except OSError as e:
        print("no icon for", f["name"], e)
check("has pictures for the files", ok == len(files), f"{ok} of {len(files)}")

toast = """[void][Windows.UI.Notifications.ToastNotificationManager,Windows.UI.Notifications,ContentType=WindowsRuntime]
$x=[Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent(2); $t=$x.GetElementsByTagName('text')
[void]$t.Item(0).AppendChild($x.CreateTextNode('Hello from Windows')); [void]$t.Item(1).AppendChild($x.CreateTextNode('A test'))
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe').Show([Windows.UI.Notifications.ToastNotification]::new($x))"""
r = subprocess.run(["powershell", "-Command", toast], capture_output=True, text=True)
got = wait(lambda: [n for n in call("boot")["notices"] if n["title"] == "Hello from Windows"], 25)
check("lists a notification from Windows", bool(got), str(got or r.stderr[:300]))

call("timer_add", seconds=2, label="Tea")
time.sleep(5)
shot("4-timer")
print("weather:", (call("boot")["weather"] or {}).get("sky"))
for c in call("checkup")["checks"]:
    print("  ", c)

subprocess.run(["powershell", "-Command", "Stop-Process -Name explorer -Force; Start-Sleep 3; if (-not (Get-Process explorer -ErrorAction SilentlyContinue)) { Start-Process explorer }"])
time.sleep(10)
clear()


def owner():
    return name(u.GetWindowLongPtrW(u.FindWindowW(None, "Sable"), -8))


def seen():
    """The test machine opens its own WSL console when Explorer starts, sooner or later. Put that one away, and nothing else."""
    top = u.GetAncestor(u.WindowFromPoint(W.POINT(*mid)), 2)
    if "wsl.exe [CASCADIA_HOSTING_WINDOW_CLASS]" in name(top):
        print("put away:", name(top))
        u.ShowWindowAsync(top, 6)
    return instance() and name(top).startswith("Sable [")


joined = wait(lambda: "[Progman]" in owner() or "[WorkerW]" in owner(), 40)
check("belongs to the new desktop after Explorer restarts", bool(joined), owner())
back = wait(seen, 40)
time.sleep(4)
shot("5-after-explorer")
check("comes back after Explorer restarts", bool(back), at(*mid))

def close():
    subprocess.run([str(exe), "--quit"], timeout=30)
    return wait(lambda: "Sable.exe" not in subprocess.run(["tasklist"], capture_output=True, text=True).stdout, 20)


check("closes when asked", bool(close()))
log = (home / "sable.log").read_text("utf-8", "replace")
for again in range(2):
    (home / "sable.log").unlink()
    t = time.time()
    subprocess.Popen([str(exe)])
    wait(lambda: "drawn" in (home / "sable.log").read_text("utf-8", "replace"))
    print(f"warm start {again + 1}: {time.time() - t:.1f} s from double-click to picture")
    time.sleep(2)
    log += (home / "sable.log").read_text("utf-8", "replace")
    close()
subprocess.run(["powershell", "-ExecutionPolicy", "Bypass", "-File", str(exe.parent / "uninstall.ps1")])
check("uninstalls", not exe.exists())
print("--- log ---\n" + log)
check("no errors in the log", "Traceback" not in log)
sys.exit(f"{len(failed)} failed: {', '.join(failed)}" if failed else 0)
