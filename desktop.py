"""Sable's place on the Windows desktop.

The home screen is a window without a frame that belongs to the Windows desktop: it always sits below every other window, is not in
the taskbar or Alt+Tab, and stays when 'Show desktop' (Win+D) puts everything else away. Urgent alerts get a second, small window
that sits on top but never takes the keyboard away from what the user is doing.
"""
import ctypes
import math
import os
import queue
import struct
import subprocess
import sys
import threading
import time
import traceback
import wave
import winreg
import winsound
import zlib
from ctypes import wintypes as W
from pathlib import Path

import webview

user32, gdi32, shell32, ole32 = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32"), ctypes.WinDLL("shell32"), ctypes.WinDLL("ole32")
LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
ENUMPROC = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
for f, res, args in (
        (user32.SetWindowLongPtrW, LRESULT, [W.HWND, ctypes.c_int, LRESULT]), (user32.GetWindowLongPtrW, LRESULT, [W.HWND, ctypes.c_int]),
        (user32.CallWindowProcW, LRESULT, [LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM]), (user32.EnumWindows, W.BOOL, [ENUMPROC, W.LPARAM]),
        (user32.SetWindowPos, W.BOOL, [W.HWND, W.HWND] + [ctypes.c_int] * 4 + [W.UINT]), (user32.IsWindow, W.BOOL, [W.HWND]),
        (user32.FindWindowW, W.HWND, [W.LPCWSTR, W.LPCWSTR]), (user32.FindWindowExW, W.HWND, [W.HWND, W.HWND, W.LPCWSTR, W.LPCWSTR]),
        (user32.GetWindowRect, W.BOOL, [W.HWND, ctypes.POINTER(W.RECT)]), (user32.IsWindowVisible, W.BOOL, [W.HWND]),
        (user32.GetClassNameW, ctypes.c_int, [W.HWND, W.LPWSTR, ctypes.c_int]), (user32.IsIconic, W.BOOL, [W.HWND]),
        (user32.GetWindowTextW, ctypes.c_int, [W.HWND, W.LPWSTR, ctypes.c_int]), (user32.GetForegroundWindow, W.HWND, []),
        (user32.GetDpiForWindow, W.UINT, [W.HWND]), (user32.PostMessageW, W.BOOL, [W.HWND, W.UINT, W.WPARAM, W.LPARAM]),
        (user32.GetDC, W.HDC, [W.HWND]), (user32.ReleaseDC, ctypes.c_int, [W.HWND, W.HDC]), (gdi32.DeleteObject, W.BOOL, [W.HANDLE]),
        (gdi32.GetObjectW, ctypes.c_int, [W.HANDLE, ctypes.c_int, ctypes.c_void_p]),
        (gdi32.GetDIBits, ctypes.c_int, [W.HDC, W.HBITMAP, W.UINT, W.UINT, ctypes.c_void_p, ctypes.c_void_p, W.UINT])):
    f.restype, f.argtypes = res, args

GWL_EXSTYLE, GWLP_OWNER, GWLP_WNDPROC = -20, -8, -4
TOOLWINDOW, APPWINDOW, NOACTIVATE, LAYERED, CLICK_THROUGH = 0x80, 0x40000, 0x8000000, 0x80000, 0x20
NOSIZE, NOMOVE, NOZORDER, NOACTIVATE_POS = 1, 2, 4, 0x10
BOTTOM, TOPMOST = 1, -1
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


class WindowPos(ctypes.Structure):
    _fields_ = [("hwnd", W.HWND), ("after", W.HWND), ("x", ctypes.c_int), ("y", ctypes.c_int), ("cx", ctypes.c_int), ("cy", ctypes.c_int),
                ("flags", W.UINT)]


def desktop_window():
    """The Windows desktop: the window that holds the icons. Depending on the version that is Progman or one of several WorkerW."""
    found = []

    def look(hwnd, _):
        if user32.FindWindowExW(hwnd, None, "SHELLDLL_DefView", None):
            found.append(hwnd)
            return False
        return True
    user32.EnumWindows(ENUMPROC(look), 0)
    return found[0] if found else None


def work_area():
    """Left, top, width and height of the main screen without the taskbar, in pixels."""
    r = W.RECT()
    user32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0)
    w, h = r.right - r.left, r.bottom - r.top
    if w == user32.GetSystemMetrics(0) and h == user32.GetSystemMetrics(1):
        h -= 1  # a window over the whole screen counts as a game or film, and would keep a hidden taskbar from coming back
    return r.left, r.top, w, h


def relaunch():
    env = {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}
    subprocess.Popen(command(), env=env, close_fds=True)


def command():
    if getattr(sys, "frozen", False):
        return [sys.executable]
    python = Path(sys.executable)
    quiet = python.with_name("pythonw.exe")
    return [str(quiet if quiet.exists() else python), str(Path(__file__).resolve().with_name("sable.py"))]


class DesktopHost:
    popups = True

    def __init__(self, hub, url):
        self.hub, self.leaving, self.hwnd, self.old, self.owner = hub, False, 0, 0, 0
        self.alert_url = url.replace("/?", "/alert?")
        self.jobs, self.pop, self.pop_hwnd, self.height, self.icons = queue.Queue(), None, 0, 140, {}
        self.sounds, self.silence = hub.store.dir / "sounds", None
        x, y, w, h = work_area()
        scale = user32.GetDpiForSystem() / 96
        self.window = webview.create_window("Sable", url, x=int(x / scale), y=int(y / scale), width=int(w / scale), height=int(h / scale),
                                            frameless=True, easy_drag=False, resizable=False, shadow=False, background_color="#0f1020")
        self.window.events.before_show += self.attach

    # -- being the desktop --
    def attach(self):
        """Before the window is seen for the first time: give it to the desktop and keep it at the bottom from then on."""
        self.hub.step("window made")
        form = self.window.native
        self.hwnd = int(form.Handle.ToInt64())
        self._tool(self.hwnd)
        self.proc = WNDPROC(self.message)  # kept, because Windows calls it for as long as the window lives
        self.old = user32.SetWindowLongPtrW(self.hwnd, GWLP_WNDPROC, ctypes.cast(self.proc, ctypes.c_void_p).value)
        self.adopt()
        self.fit()
        form.FormClosing += self.closing

    @staticmethod
    def _tool(hwnd, more=0):
        style = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
        user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, style & ~APPWINDOW | TOOLWINDOW | more)

    def adopt(self):
        """A window that belongs to the desktop comes along when Windows shows the desktop."""
        if not self.owner or not user32.IsWindow(self.owner):
            self.owner = desktop_window()
            if self.owner:
                user32.SetWindowLongPtrW(self.hwnd, GWLP_OWNER, self.owner)

    def fit(self):
        user32.SetWindowPos(self.hwnd, BOTTOM, *work_area(), NOACTIVATE_POS)

    def message(self, hwnd, msg, wp, lp):
        try:
            if msg == 0x46:  # WM_WINDOWPOSCHANGING: a click would bring the window to the front
                pos = ctypes.cast(lp, ctypes.POINTER(WindowPos)).contents
                if not pos.flags & NOZORDER:
                    pos.after = BOTTOM
            elif msg == 0x112 and wp & 0xFFF0 in (0xF020, 0xF060):  # WM_SYSCOMMAND: minimise, or close with Alt+F4
                return 0
            elif msg in (0x7E, 0x1A, 0x2E0):  # the screen, the taskbar, the scaling or the wallpaper changed
                self.jobs.put(("screen", None))
        except Exception:  # noqa: BLE001 - nothing may escape into Windows
            traceback.print_exc()
        return user32.CallWindowProcW(self.old, hwnd, msg, wp, lp)

    def closing(self, sender, args):
        from System.Windows.Forms import CloseReason
        if not self.leaving and args.CloseReason == CloseReason.UserClosing:
            args.Cancel = True

    def hidden(self):
        """Whether one window covers the whole home screen. Games' overlays and the like are see-through and do not count."""
        mine, hit = W.RECT(), []
        user32.GetWindowRect(self.hwnd, ctypes.byref(mine))

        def look(hwnd, _):
            r = W.RECT()
            if hwnd in (self.hwnd, self.pop_hwnd) or not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
                return True
            user32.GetWindowRect(hwnd, ctypes.byref(r))
            if r.left > mine.left + 4 or r.top > mine.top + 4 or r.right < mine.right - 4 or r.bottom < mine.bottom - 4:
                return True
            if user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE) & (CLICK_THROUGH | LAYERED | TOOLWINDOW | NOACTIVATE):
                return True
            name, cloaked = ctypes.create_unicode_buffer(64), W.DWORD()
            user32.GetClassNameW(hwnd, name, 64)
            ctypes.windll.dwmapi.DwmGetWindowAttribute(W.HWND(hwnd), 14, ctypes.byref(cloaked), 4)
            if cloaked.value or name.value in ("Progman", "WorkerW"):
                return True
            hit.append(hwnd)
            return False
        user32.EnumWindows(ENUMPROC(look), 0)
        return bool(hit)

    def watch(self):
        """Once the window is there: notice when it is covered, when the screen changes, and when the desktop restarts."""
        lately = None
        while not self.hub.closed.is_set():
            try:
                job, data = self.jobs.get(timeout=0.5)
                if job == "popup":
                    self._popup(data)
                elif job == "screen":
                    time.sleep(0.4)  # several messages come at once
                    while not self.jobs.empty() and self.jobs.queue[0][0] == "screen":
                        self.jobs.get_nowait()
                    self.fit()
                    self.place()
                    self.hub.picture_changed()
                continue
            except queue.Empty:
                pass
            except Exception:  # noqa: BLE001
                traceback.print_exc()
                continue
            if self.leaving:
                return
            if not self.hwnd:
                continue
            if not user32.IsWindow(self.hwnd):  # Explorer restarted and took the windows that belong to it along
                (self.hub.store.dir / "instance.json").unlink(missing_ok=True)
                relaunch()
                os._exit(0)
            self.adopt()
            covered = self.hidden()
            if covered != lately:
                lately = covered
                self.hub.cover(covered)
                self.save_memory(covered)

    def save_memory(self, low):
        """Ask the browser part to give memory back while nobody can see it."""
        from Microsoft.Web.WebView2.Core import CoreWebView2MemoryUsageTargetLevel as Level
        from System import Action

        def change():
            core = self.window.native.webview.CoreWebView2
            if core:
                core.MemoryUsageTargetLevel = Level.Low if low else Level.Normal
        self.window.native.BeginInvoke(Action(change))

    def reveal(self):
        """Put every other window away, as the button at the end of the taskbar does."""
        tray = user32.FindWindowW("Shell_TrayWnd", None)
        if tray:
            user32.PostMessageW(tray, 0x111, 419, 0)

    def front(self):
        text = ctypes.create_unicode_buffer(200)
        user32.GetWindowTextW(user32.GetForegroundWindow(), text, 200)
        return text.value

    def quit(self):
        self.leaving = True
        self.quiet()
        for w in (self.pop, self.window):
            if w:
                w.destroy()

    # -- urgent alerts --
    def popup(self, alerts):
        self.jobs.put(("popup", bool(alerts)))

    def popup_height(self, height):
        self.height = max(60, min(900, height))
        self.place()

    def _popup(self, show):
        if show and not self.pop:
            self.pop = webview.create_window("Sable alert", self.alert_url, x=-9000, y=-9000, width=380, height=140, frameless=True,
                                             easy_drag=False, resizable=False, on_top=True, focus=False, background_color="#1c1e28")
            self.pop_hwnd = int(self.pop.native.Handle.ToInt64())
            self._tool(self.pop_hwnd, NOACTIVATE)
            round_corners = ctypes.c_int(2)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(W.HWND(self.pop_hwnd), 33, ctypes.byref(round_corners), 4)
        self.place()

    def place(self):
        """In the top right corner while there is something to say, and far outside the screen otherwise."""
        if not self.pop_hwnd:
            return
        x, y, w, _ = work_area()
        s = user32.GetDpiForWindow(self.pop_hwnd) / 96
        wide, high, gap = int(380 * s), int(self.height * s), int(16 * s)
        at = (x + w - wide - gap, y + gap) if self.hub.alerts else (-9000, -9000)
        user32.SetWindowPos(self.pop_hwnd, TOPMOST, *at, wide, high, NOACTIVATE_POS)

    def sound(self, kind, volume):
        path = self.sounds / f"{kind}-{volume}.wav"
        if not path.exists():
            self.sounds.mkdir(exist_ok=True)
            write_sound(path, kind, volume / 100)
        loop = winsound.SND_LOOP if kind == "alarm" else 0
        try:
            winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT | loop)
        except RuntimeError:
            return  # no speakers
        if self.silence:
            self.silence.cancel()
        if loop:  # the alert stays, but nobody wants to come home to an hour of ringing
            self.silence = threading.Timer(90, self.quiet)
            self.silence.daemon = True
            self.silence.start()

    def quiet(self):
        try:
            winsound.PlaySound(None, 0)
        except RuntimeError:
            pass

    # -- files, pictures and settings of Windows --
    def wallpaper(self):
        path = ctypes.create_unicode_buffer(600)
        user32.SystemParametersInfoW(0x73, 600, path, 0)
        if path.value and Path(path.value).is_file():
            return path.value
        copy = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Themes" / "TranscodedWallpaper"
        return str(copy) if path.value and copy.is_file() else ""

    def icon(self, path):
        try:
            key = path, os.stat(path).st_mtime_ns
            if key not in self.icons:
                self.icons[key] = shell_icon(path, 96)
            return self.icons[key]
        except (OSError, ValueError):
            return None

    def pick(self, what):
        kinds = ("Pictures (*.jpg;*.jpeg;*.png;*.webp;*.bmp)",) if what == "picture" else ("Programs (*.exe;*.lnk;*.url)", "All files (*.*)")
        start = Path.home() / "Pictures" if what == "picture" else \
            Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        picked = self.window.create_file_dialog(webview.FileDialog.OPEN, directory=str(start) if start.is_dir() else "", file_types=kinds)
        return os.path.abspath(picked[0]) if picked else ""

    def autostart(self, on=None):
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ | winreg.KEY_WRITE) as k:
            if on is True:
                winreg.SetValueEx(k, "Sable", 0, winreg.REG_SZ, subprocess.list2cmdline(command()))
            elif on is False:
                try:
                    winreg.DeleteValue(k, "Sable")
                except FileNotFoundError:
                    pass
            try:
                return bool(winreg.QueryValueEx(k, "Sable")[0])
            except FileNotFoundError:
                return False


def write_sound(path, kind, volume):
    """Soft bell notes, worked out here so that no sound files have to be shipped."""
    rate = 44100
    notes = ((0, 659.3), (.18, 880), (.36, 1318.5), (.9, 659.3), (1.08, 880), (1.26, 1318.5)) if kind == "alarm" else ((0, 880), (.16, 1318.5))
    size = int(rate * (2.6 if kind == "alarm" else 1.2))
    wavef = [0.0] * size
    for start, pitch in notes:
        for i in range(int(start * rate), size):
            t = i / rate - start
            wavef[i] += math.exp(-t * 5.5) * min(1, t * 400) * (math.sin(6.28318 * pitch * t) + .35 * math.sin(6.28318 * pitch * 2.76 * t) * math.exp(-t * 9))
    top = max(map(abs, wavef)) or 1
    with wave.open(str(path), "wb") as f:
        f.setparams((1, 2, rate, size, "NONE", ""))
        f.writeframes(struct.pack(f"<{size}h", *(int(x / top * 32000 * volume ** 1.6) for x in wavef)))


class Guid(ctypes.Structure):
    _fields_ = [("a", ctypes.c_uint32), ("b", ctypes.c_uint16), ("c", ctypes.c_uint16), ("d", ctypes.c_ubyte * 8)]


def shell_icon(path, size):
    """The picture Explorer shows for a file, as PNG. For photos and documents that is a small preview of the file itself."""
    factory = ctypes.c_void_p()
    iid = Guid(0xBCC18B79, 0xBA16, 0x442F, (ctypes.c_ubyte * 8)(0x80, 0xC4, 0x8A, 0x59, 0xC3, 0x0C, 0x46, 0x3B))
    ole32.CoInitializeEx(None, 0)
    try:
        if shell32.SHCreateItemFromParsingName(ctypes.c_wchar_p(path), None, ctypes.byref(iid), ctypes.byref(factory)) < 0:
            raise ValueError("Windows has no icon for this file.")
        table = ctypes.cast(ctypes.cast(factory, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
        bitmap = W.HBITMAP()
        try:  # GetImage(size, flags: as big as asked or smaller, where the picture goes)
            get = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, W.SIZE, ctypes.c_int, ctypes.POINTER(W.HBITMAP))(table[3])
            if get(factory, W.SIZE(size, size), 0, ctypes.byref(bitmap)) < 0:
                raise ValueError("Windows has no icon for this file.")
        finally:
            ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[2])(factory)
        try:
            return bitmap_png(bitmap)
        finally:
            gdi32.DeleteObject(bitmap)
    finally:
        ole32.CoUninitialize()


def bitmap_png(bitmap):
    info = (ctypes.c_long * 8)()  # BITMAP: type, width, height, ...
    gdi32.GetObjectW(bitmap, 32, info)
    w, h = info[1], abs(info[2])
    header = ctypes.create_string_buffer(struct.pack("<IiiHHIIiiII", 40, w, -h, 1, 32, 0, 0, 0, 0, 0, 0), 64)
    data = ctypes.create_string_buffer(w * h * 4)
    dc = user32.GetDC(None)
    try:
        if not gdi32.GetDIBits(dc, bitmap, 0, h, data, header, 0):
            raise ValueError("The icon could not be read.")
    finally:
        user32.ReleaseDC(None, dc)
    return png(w, h, bytearray(data.raw))


def png(w, h, px):
    """PNG from blue, green, red, alpha, where the colors were already multiplied by alpha."""
    solid = not any(px[3::4])
    for i in range(0, len(px), 4):
        b, g, r, a = px[i:i + 4]
        if solid:
            a = 255
        elif 0 < a < 255:
            r, g, b = min(255, r * 255 // a), min(255, g * 255 // a), min(255, b * 255 // a)
        px[i:i + 4] = bytes((r, g, b, a))
    rows = b"".join(b"\0" + px[y * w * 4:(y + 1) * w * 4] for y in range(h))
    part = lambda kind, d: struct.pack(">I", len(d)) + kind + d + struct.pack(">I", zlib.crc32(kind + d))
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)) + part(b"IDAT", zlib.compress(rows, 6)) + part(b"IEND", b"")


def run(hub, url):
    """Show the home screen. Returns when Sable is closed."""
    user32.SetProcessDPIAware()
    for _ in range(60):  # right after sign-in the Windows desktop may not be there yet
        if desktop_window():
            break
        time.sleep(0.25)
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
    webview.settings["ALLOW_DOWNLOADS"] = False
    host = hub.host = DesktopHost(hub, url)

    def ready():
        # the packaged app changes where Windows looks for DLLs, and programs started from here must not inherit that
        ctypes.windll.kernel32.SetDllDirectoryW(None)
        threading.Thread(target=host.watch, daemon=True).start()
        hub.start()

    webview.start(ready, gui="edgechromium", private_mode=False, storage_path=str(hub.store.dir / "webview"))
