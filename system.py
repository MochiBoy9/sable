"""How the computer is doing: live numbers for the System widget and the health checks in the sidebar.

The live numbers come straight from Windows through ctypes, so reading them costs next to nothing. On Linux the same numbers
come from /proc, which is only there so Sable can be worked on and tested without Windows.
"""
import csv
import ctypes
import io
import os
import shutil
import socket
import string
import subprocess
import threading
import time
from pathlib import Path

WINDOWS = os.name == "nt"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
GB = 1024 ** 3


def run(args, timeout=20):
    """Output of a program without a console window popping up, or '' if it did not work."""
    try:
        return subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                              stdin=subprocess.DEVNULL, creationflags=NO_WINDOW).stdout or ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def powershell(script, timeout=60):
    shell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    return run([str(shell), "-NoProfile", "-NonInteractive", "-Command",
                "[Console]::OutputEncoding=[Text.Encoding]::UTF8;" + script], timeout) if WINDOWS else ""


class _Memory(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("load", ctypes.c_uint32)] + \
               [(n, ctypes.c_uint64) for n in ("total", "free", "total_page", "free_page", "total_virtual", "free_virtual", "extra")]


class _Power(ctypes.Structure):
    _fields_ = [("ac", ctypes.c_ubyte), ("flag", ctypes.c_ubyte), ("percent", ctypes.c_ubyte), ("saver", ctypes.c_ubyte),
                ("seconds", ctypes.c_uint32), ("full", ctypes.c_uint32)]


def _cpu_times():
    """(idle, total) since start, in any unit."""
    if WINDOWS:
        idle, kernel, user = ctypes.c_uint64(), ctypes.c_uint64(), ctypes.c_uint64()
        ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user))
        return idle.value, kernel.value + user.value  # the kernel time includes the idle time
    n = [int(x) for x in Path("/proc/stat").read_text().split("\n", 1)[0].split()[1:9]]
    return n[3] + n[4], sum(n)


def memory():
    if WINDOWS:
        m = _Memory(ctypes.sizeof(_Memory))
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        total, free = m.total, m.free
    else:
        d = dict(line.split(":") for line in Path("/proc/meminfo").read_text().splitlines())
        total, free = (int(d[k].split()[0]) * 1024 for k in ("MemTotal", "MemAvailable"))
    return {"used": round((total - free) / GB, 1), "total": round(total / GB, 1), "pct": round(100 * (total - free) / total)}


def battery():
    """{pct, charging}, or None on a computer without a battery."""
    if not WINDOWS:
        return None
    p = _Power()
    if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(p)) or p.flag & 128 or p.percent > 100:
        return None
    return {"pct": p.percent, "charging": p.ac == 1}


def disks():
    out = []
    if WINDOWS:
        ctypes.windll.kernel32.GetDriveTypeW.argtypes = [ctypes.c_wchar_p]
        mask = ctypes.windll.kernel32.GetLogicalDrives()
        roots = [f"{c}:\\" for i, c in enumerate(string.ascii_uppercase) if mask >> i & 1]
        roots = [r for r in roots if ctypes.windll.kernel32.GetDriveTypeW(r) == 3]  # fixed drives, not USB sticks or the network
    else:
        roots = ["/"]
    for r in roots:
        try:
            u = shutil.disk_usage(r)
            if u.total:
                out.append({"name": r.rstrip("\\"), "free": round(u.free / GB, 1), "total": round(u.total / GB, 1),
                            "pct": round(100 * (u.total - u.free) / u.total)})
        except OSError:
            pass
    return out


def uptime():
    if WINDOWS:
        ctypes.windll.kernel32.GetTickCount64.restype = ctypes.c_uint64
        return ctypes.windll.kernel32.GetTickCount64() // 1000
    return int(float(Path("/proc/uptime").read_text().split()[0]))


def online():
    """Whether there is a way out to the internet. Asks Windows for a route, and sends nothing."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("1.1.1.1", 53))
            return not s.getsockname()[0].startswith(("127.", "169.254."))
    except OSError:
        return False


def gpu():
    """The busiest numbers of the first NVIDIA card, or None without one."""
    out = run(["nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu",
               "--format=csv,noheader,nounits"], 8).strip().splitlines()
    try:
        name, load, used, total, temp = [x.strip() for x in out[0].split(",")]
        return {"name": name.replace("NVIDIA ", "").replace("GeForce ", ""), "pct": int(load), "used": round(int(used) / 1024, 1),
                "total": round(int(total) / 1024, 1), "temp": int(temp)}
    except (IndexError, ValueError):
        return None


class Monitor:
    """Live numbers. The processor load is measured between two readings."""

    def __init__(self):
        self.last, self.cpu, self.card, self.has_gpu, self.turn = _cpu_times(), 0, None, True, 0

    def read(self):
        idle, total = _cpu_times()
        d = total - self.last[1]
        if d > 0:
            self.cpu = max(0, min(100, round(100 * (1 - (idle - self.last[0]) / d))))
        self.last = idle, total
        if self.has_gpu and self.turn % 3 == 0:  # starting nvidia-smi is the dear part, so do it less often
            self.card = gpu()
            self.has_gpu = self.card is not None
        self.turn += 1
        return {"cpu": self.cpu, "memory": memory(), "disks": disks(), "battery": battery(), "gpu": self.card, "uptime": uptime()}


def restart_needed():
    if not WINDOWS:
        return False
    import winreg
    for key in (r"SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired",
                r"SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending"):
        try:
            winreg.CloseKey(winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key))
            return True
        except OSError:
            pass
    return False


def startup_programs():
    """Names of the programs Windows starts at sign-in, leaving out the ones switched off in Task Manager."""
    if not WINDOWS:
        return []
    import winreg
    names = set()
    run_key = r"Software\Microsoft\Windows\CurrentVersion\Run"
    for root, where in ((winreg.HKEY_CURRENT_USER, "Run"), (winreg.HKEY_LOCAL_MACHINE, "Run")):
        off = set()
        try:
            with winreg.OpenKey(root, r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved" + "\\" + where) as k:
                for i in range(winreg.QueryInfoKey(k)[1]):
                    name, value, _ = winreg.EnumValue(k, i)
                    if isinstance(value, bytes) and value[:1] and value[0] & 1:
                        off.add(name)
        except OSError:
            pass
        try:
            with winreg.OpenKey(root, run_key) as k:
                names |= {winreg.EnumValue(k, i)[0] for i in range(winreg.QueryInfoKey(k)[1])} - off
        except OSError:
            pass
    return sorted(names, key=str.lower)


def heavy():
    """The five programs that use the most memory, with all their processes added up."""
    total = {}
    if WINDOWS:
        for row in csv.reader(io.StringIO(run(["tasklist", "/fo", "csv", "/nh"]))):
            if len(row) >= 5:
                size = int("".join(c for c in row[4] if c.isdigit()) or 0)
                total[row[0].removesuffix(".exe")] = total.get(row[0].removesuffix(".exe"), 0) + size * 1024
    else:
        for p in Path("/proc").glob("[0-9]*/statm"):
            try:
                name = (p.parent / "comm").read_text().strip()
                total[name] = total.get(name, 0) + int(p.read_text().split()[1]) * 4096
            except (OSError, ValueError, IndexError):
                pass
    total.pop("Memory Compression", None)
    return [{"name": k, "gb": round(v / GB, 2)} for k, v in sorted(total.items(), key=lambda kv: -kv[1])[:5]]


def drive_health():
    """[(name, 'Healthy')] from Windows' own storage monitoring."""
    out = powershell("Get-PhysicalDisk | ForEach-Object { $_.FriendlyName + '|' + $_.HealthStatus }", 30)
    return [tuple(x.strip() for x in line.rsplit("|", 1)) for line in out.splitlines() if "|" in line]


def checkup(live, ai, updates, started, log):
    """Every health check as {name, state: good | look | bad, text, fix}. 'fix' names a place the sidebar can open."""
    out = []

    def add(name, state, text, fix=""):
        out.append({"name": name, "state": state, "text": text, "fix": fix})

    results = {}
    jobs = [threading.Thread(target=lambda k=k, f=f: results.__setitem__(k, f()), daemon=True)
            for k, f in (("drives", drive_health), ("heavy", heavy), ("startup", startup_programs))]
    for j in jobs:
        j.start()
    for j in jobs:
        j.join(35)
    for d in live["disks"]:
        left = 100 - d["pct"]
        add(f"Storage {d['name']}", "bad" if left < 5 else "look" if left < 12 else "good",
            f"{d['free']:g} GB free of {d['total']:g} GB", "storage" if left < 12 else "")
    for name, health in results.get("drives") or []:
        add(name, "good" if health == "Healthy" else "bad", "The drive reports that it is healthy" if health == "Healthy"
            else f"The drive reports: {health}. Back up your files soon.")
    m = live["memory"]
    top = ", ".join(f"{h['name']} {h['gb']:g} GB" for h in (results.get("heavy") or [])[:3])
    add("Memory", "bad" if m["pct"] >= 95 else "look" if m["pct"] >= 85 else "good",
        f"{m['used']:g} of {m['total']:g} GB in use" + (f". Most: {top}" if top else ""), "tasks" if m["pct"] >= 85 else "")
    add("Processor", "look" if live["cpu"] >= 90 else "good", f"{live['cpu']}% busy", "tasks" if live["cpu"] >= 90 else "")
    if g := live["gpu"]:
        add(g["name"], "look" if g["temp"] >= 85 else "good", f"{g['temp']} °C, {g['used']:g} of {g['total']:g} GB in use")
    if b := live["battery"]:
        add("Battery", "look" if b["pct"] <= 20 and not b["charging"] else "good",
            f"{b['pct']}%, " + ("plugged in" if b["charging"] else "on battery"))
    days = live["uptime"] // 86400
    need = restart_needed()
    add("Restart", "look" if need or days >= 14 else "good", "Windows is waiting for a restart to finish an update" if need else
        f"Running for {days} days. A restart clears out what piled up." if days >= 14 else
        "Started today" if not days else f"Running for {days} day{'s' * (days > 1)}", "update" if need else "")
    add("Internet", "good" if online() else "bad", "Connected" if online() else "No connection", "" if online() else "network")
    start = results.get("startup") or []
    if WINDOWS:
        add("Starts with Windows", "look" if len(start) > 12 else "good",
            f"{len(start)} program{'s' * (len(start) != 1)}" + (": " + ", ".join(start[:8]) + ("…" if len(start) > 8 else "") if start else ""),
            "startup")
    if (w := (updates or {}).get("windows")) is not None:
        add("Windows Update", "look" if w else "good", f"{len(w)} waiting: {w[0]}" if w else "Up to date", "update" if w else "")
    engines = [e["label"] for e in ai["engines"] if e["ok"]]
    add("Local AI", "good" if engines else "look", f"{' and '.join(engines)} running" if engines else "Neither Ollama nor LM Studio is running")
    errors = log.read_text("utf-8", "replace").count("Traceback") if log and log.exists() else 0
    add("Sable", "look" if errors else "good", f"Ready {started:.1f} seconds after launch" + (f". {errors} errors in the log" if errors else ""),
        "log" if errors else "")
    return sorted(out, key=lambda c: ("bad", "look", "good").index(c["state"]))
