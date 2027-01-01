"""What is waiting to be updated: Windows itself, Hearth and Sable. Sable only tells. Installing stays with the user."""
import json
import re
import time
import urllib.error
import urllib.request

import system

VERSION = "0.1.0"  # a new number on the main branch makes GitHub publish a release
EVERY = 8 * 3600
# Online=$false looks at what Windows Update already found by itself, which is quick and downloads nothing
WAITING = ("$ErrorActionPreference='Stop'; $s=(New-Object -ComObject Microsoft.Update.Session).CreateUpdateSearcher(); $s.Online=$false; "
           "$r=$s.Search('IsInstalled=0 and IsHidden=0'); 'found'; $r.Updates | ForEach-Object { $_.Title }")


def number(text):
    m = re.fullmatch(r"v?(\d+(?:\.\d+){0,3})", str(text or "").strip())
    return tuple(([int(n) for n in m[1].split(".")] + [0, 0, 0])[:4]) if m else None


def latest(repo):
    """The newest release as (version, page), or None."""
    req = urllib.request.Request(f"https://api.github.com/repos/{repo}/releases/latest",
                                 headers={"User-Agent": "sable", "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            tag = json.load(r).get("tag_name")
        return (tag.lstrip("v"), f"https://github.com/{repo}/releases/latest") if number(tag) else None
    except (OSError, ValueError, AttributeError):
        return None


def windows():
    """Titles of the updates that wait, or None when Windows did not say."""
    lines = [x.strip() for x in system.powershell(WAITING, 180).splitlines() if x.strip()]
    return lines[1:21] if lines[:1] == ["found"] else None


def look(hearth_version):
    apps = []
    for name, repo, mine in (("Sable", "MochiBoy9/sable", VERSION), ("Hearth", "MochiBoy9/hearth", hearth_version)):
        new = latest(repo) if mine else None
        apps.append({"name": name, "version": mine, "latest": new[0] if new and number(new[0]) > (number(mine) or (0,)) else "",
                     "page": new[1] if new else ""})
    return {"at": time.time(), "windows": windows(), "restart": system.restart_needed(), "apps": apps}
