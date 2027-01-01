"""Notifications that other programs sent to Windows, read from the database behind the Windows notification center.

Windows only lets packaged Store apps listen for notifications. The database is readable for the user it belongs to, so Sable
opens it read-only and never changes it. Microsoft does not document it, so anything unexpected counts as 'no notifications'.
"""
import os
import re
import sqlite3
import xml.etree.ElementTree as ET
from contextlib import closing
from pathlib import Path

EPOCH = 11644473600  # seconds between 1601, where Windows starts counting, and 1970
LOUD = {"alarm", "incomingcall", "urgent", "reminder"}
KNOWN = {"microsoft.windows.explorer": "File Explorer", "windows.systemtoast.securityandmaintenance": "Security",
         "windows.defender.securitycenter": "Windows Security", "msedge": "Microsoft Edge", "chrome": "Google Chrome",
         "microsoft.screensketch": "Snipping Tool", "microsoft.outlookforwindows": "Outlook", "windowsupdate": "Windows Update"}


def path():
    return Path(os.environ.get("LOCALAPPDATA") or ".") / "Microsoft" / "Windows" / "Notifications" / "wpndatabase.db"


def app_name(key):
    """A readable name for 'com.squirrel.Discord.Discord' or 'Microsoft.OutlookForWindows_8wekyb3d8bbwe!App'."""
    if os.name == "nt":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\AppUserModelId" + "\\" + key) as k:
                name = winreg.QueryValueEx(k, "DisplayName")[0]
                if name and not name.startswith(("@", "ms-resource")):
                    return name
        except OSError:
            pass
    for part, name in KNOWN.items():
        if part in key.lower():
            return name
    name = re.split(r"[\\/]", key)[-1].split("!")[0]
    name = re.sub(r"(_[a-z0-9]{13}|\.exe)$", "", name, flags=re.I).split(".")[-1]
    name = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name).strip()[:40]
    return name[:1].upper() + name[1:] or "Windows"


def read_xml(raw):
    """(title, body, is it urgent) from a toast, or None if it shows no text."""
    text = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw)
    if len(text) > 200_000 or "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():
        return None
    try:
        root = ET.fromstring(text.strip("\0\ufeff \r\n"))
    except ET.ParseError:
        return None
    lines = [" ".join((t.text or "").split()) for b in root.iter("binding") for t in b.findall(".//text")
             if t.get("placement") != "attribution"]
    lines = [t for t in lines if t]
    return (lines[0][:200], " ".join(lines[1:])[:500], root.get("scenario", "").lower() in LOUD) if lines else None


def since(last, db=None):
    """New notifications after the number `last`, oldest first. Returns (notifications, the newest number)."""
    db = Path(db or path())
    if not db.exists():
        return [], last
    out = []
    try:
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=1)) as c:
            top = c.execute("SELECT MAX(ArrivalTime) FROM Notification WHERE Type = 'toast'").fetchone()[0] or 0
            for at, payload, key in c.execute(
                    "SELECT n.ArrivalTime, n.Payload, h.PrimaryId FROM Notification n LEFT JOIN NotificationHandler h ON n.HandlerId = h.RecordId "
                    "WHERE n.Type = 'toast' AND n.ArrivalTime > ? ORDER BY n.ArrivalTime DESC LIMIT 20", (last,)):
                if found := read_xml(payload):
                    out.append({"app": app_name(str(key or "Windows")), "title": found[0], "body": found[1], "urgent": found[2],
                                "at": at / 10_000_000 - EPOCH})
            return out[::-1], max(top, last)
    except (sqlite3.Error, OSError, TypeError):
        return [], last
