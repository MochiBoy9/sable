"""Timers and reminders: when they are due, and understanding them when they are typed as a sentence."""
import calendar
import re
import secrets
import threading
import time
from datetime import datetime, timedelta

REPEATS = ("none", "daily", "weekdays", "weekly", "monthly")
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
         "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30, "forty five": 45, "forty-five": 45, "sixty": 60, "half an": 0.5}
UNIT = r"(hours?|hrs?|hr|h|minutes?|mins?|min|m|seconds?|secs?|sec|s)"
AMOUNT = r"(\d+(?:\.\d+)?|" + "|".join(sorted(WORDS, key=len, reverse=True)) + ")"
SPAN = re.compile(rf"(?<![\w.]){AMOUNT}[\s-]*{UNIT}(?![a-z])(?:\s*(?:and\s+)?(\d+)\s*{UNIT}?(?!\w))?", re.I)
CLOCK = re.compile(r"\b(?:at|by|@)\s*(?:(noon|midday|midnight)|(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?)(?!\w)"
                   r"|\b(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm)\b|\b(\d{1,2}):(\d{2})\b", re.I)


def _seconds(n, unit):
    return n * {"h": 3600, "m": 60, "s": 1}[unit[0].lower()]


def span(text):
    """'1h 30', 'half an hour', '90 seconds' -> (seconds, start, end), or None."""
    m = SPAN.search(text)
    if not m:
        return None
    n = WORDS.get(m[1].lower())
    total = _seconds(float(m[1]) if n is None else n, m[2])
    if m[3]:  # '1 hour 30' without a second unit means the next smaller one
        total += _seconds(int(m[3]), m[4] or {"h": "m", "m": "s", "s": "s"}[m[2][0].lower()])
    return (int(total), m.start(), m.end()) if 0 < total <= 99 * 3600 else None


def _cut(text, a, b):
    return text[:a] + " " + text[b:]


def _tidy(text):
    text = re.sub(r"\s+", " ", text).strip(" ,.;:-")
    return re.sub(r"\s+(on|at|in|for|by)$", "", text, flags=re.I)


def when(text, now):
    """Find a moment in a sentence. Returns (datetime or None, repeat, the rest of the sentence)."""
    repeat, day, rest, named = "none", None, text, False
    if m := re.search(r"\bin\s+(?=" + AMOUNT + r"[\s-]*" + UNIT + r"\b)", rest, re.I):
        if s := span(rest[m.end():]):
            return now + timedelta(seconds=s[0]), "none", _tidy(rest[:m.start()] + " " + rest[m.end() + s[2]:])
    if m := re.search(r"\bin\s+" + AMOUNT + r"\s+(days?|weeks?)\b", rest, re.I):
        n = WORDS.get(m[1].lower()) or float(m[1])
        day, rest = now.date() + timedelta(days=int(n * (7 if m[2].lower().startswith("w") else 1))), _cut(rest, *m.span())
    if m := re.search(r"\b(every\s?day|daily|every\s+weekday|(?:on\s+)?weekdays|weekly|every\s+week|monthly|every\s+month)\b", rest, re.I):
        word = m[1].lower()
        repeat = "weekdays" if "weekday" in word else "monthly" if "month" in word else "weekly" if "week" in word else "daily"
        rest = _cut(rest, *m.span())
    if m := re.search(r"\b(?:(every|next|on|this)\s+)?(" + "|".join(DAYS) + r")s?\b", rest, re.I):
        named = True
        ahead = (DAYS.index(m[2].lower()) - now.weekday()) % 7
        day = now.date() + timedelta(days=ahead)
        if (m[1] or "").lower() == "every":
            repeat = "weekly"
        elif (m[1] or "").lower() == "next" and ahead == 0:
            day += timedelta(days=7)
        rest = _cut(rest, *m.span())
    hour = None
    if m := re.search(r"\b(day after tomorrow|tomorrow|today|tonight)\b", rest, re.I):
        word = m[1].lower()
        day = now.date() + timedelta(days={"tomorrow": 1, "day after tomorrow": 2}.get(word, 0))
        hour = (20, 0) if word == "tonight" else None
        rest = _cut(rest, *m.span())
    if m := re.search(r"\b(?:in the |this )?(morning|afternoon|evening)\b", rest, re.I):
        hour, rest = ({"morning": 9, "afternoon": 14, "evening": 19}[m[1].lower()], 0), _cut(rest, *m.span())
    if m := CLOCK.search(rest):
        if m[1]:
            at = (0 if m[1].lower() == "midnight" else 12, 0)
        else:
            h, mi, ap = int(m[2] or m[5] or m[8]), int(m[3] or m[6] or m[9] or 0), (m[4] or m[7] or "").lower()[:1]
            if ap and 1 <= h <= 12:
                h = h % 12 + (12 if ap == "p" else 0)
            elif not ap and 1 <= h <= 11 and not m[8]:  # a bare 'at 5' means the next five o'clock, or the afternoon
                soon = now.replace(hour=h, minute=min(mi, 59), second=0, microsecond=0)
                late = hour and hour[0] >= 14
                if late or h < 7 or (day in (None, now.date()) and repeat == "none" and soon <= now):
                    h += 12
            at = (h, mi)
        if at[0] < 24 and at[1] < 60:
            hour, rest = at, _cut(rest, *m.span())
    if day is None and hour is None and repeat == "none":
        return None, "none", _tidy(text)
    due = datetime.combine(day or now.date(), datetime.min.time()).replace(hour=(hour or (9, 0))[0], minute=(hour or (9, 0))[1])
    if due <= now:
        due += timedelta(days=7 if named else 1)
    if repeat == "weekdays":
        while due.weekday() > 4:
            due += timedelta(days=1)
    return due, repeat, _tidy(rest)


def understand(text, now=None):
    """What a line typed into the Ask bar wants: a timer, a reminder, a note, or an answer from the model."""
    now, t = now or datetime.now(), " ".join(str(text).split())
    low = t.lower()
    if re.search(r"\btimer\b", low) and (s := span(t)) and len(t) < 120 and not low.startswith(("what", "how", "why", "when")):
        label = _tidy(re.sub(r"\b(please|set|start|make|create|a|an|the|timer|countdown|for|of)\b", " ", _cut(t, s[1], s[2]), flags=re.I))
        return {"do": "timer", "seconds": s[0], "label": label[:1].upper() + label[1:]}
    if m := re.match(r"(?:please\s+)?(?:remind me|set (?:a |an )?reminder|add (?:a |an )?reminder|reminder)\b[:,]?\s*", t, re.I):
        due, repeat, rest = when(t[m.end():], now)
        rest = _tidy(re.sub(r"^(?:to|that|about|for)\s+", "", rest, flags=re.I))
        if rest:
            return {"do": "reminder", "text": rest[:1].upper() + rest[1:], "due": due.timestamp() if due else None, "repeat": repeat}
    if m := re.match(r"(?:note|write down|jot down)\b(?:\s+that)?[:,]?\s+", t, re.I):
        return {"do": "note", "text": t[m.end():]}
    return {"do": "ask", "text": t}


def following(due, repeat, now):
    """The next time a repeating reminder is due after now."""
    d, n, first = datetime.fromtimestamp(due), datetime.fromtimestamp(now), datetime.fromtimestamp(due).day
    while d <= n:
        if repeat == "monthly":
            y, m = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
            d = d.replace(year=y, month=m, day=min(first, calendar.monthrange(y, m)[1]))
        else:
            d += timedelta(days=7 if repeat == "weekly" else 1)
            while repeat == "weekdays" and d.weekday() > 4:
                d += timedelta(days=1)
    return d.timestamp()


class Agenda:
    """Sleeps until the next timer or reminder is due, instead of looking every second."""

    def __init__(self, store, changed, ring, hush):
        self.store, self.changed, self.ring, self.hush = store, changed, ring, hush
        self.wake, self.closed = threading.Condition(store.lock), False
        for t in self.timers:
            if t["state"] == "ringing":  # it was missed while Sable was closed, so let it ring now
                t["state"] = "running"

    timers = property(lambda self: self.store.data["timers"])
    reminders = property(lambda self: self.store.data["reminders"])

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def close(self):
        with self.wake:
            self.closed = True
            self.wake.notify_all()

    def _done(self):
        self.store.save()
        self.wake.notify_all()
        self.changed()

    def _run(self):
        with self.wake:
            while not self.closed:
                self.tick(time.time())
                dues = [t["ends"] for t in self.timers if t["state"] == "running"] + \
                       [r["due"] for r in self.reminders if r["due"] and not r["done"] and not r["fired"]]
                # never longer than 30 seconds, because the clock may be changed or the computer may have slept
                self.wake.wait(min([30.0, *[max(0.02, d - time.time()) for d in dues]]))

    def tick(self, now):
        fired = False
        for t in self.timers:
            if t["state"] == "running" and t["ends"] <= now:
                t["state"], fired = "ringing", True
                self.ring("timer", t)
        for r in self.reminders:
            if r["due"] and not r["done"] and not r["fired"] and r["due"] <= now:
                r["fired"], fired = True, True
                self.ring("reminder", r)
        if fired:
            self.store.save()
            self.changed()

    def _find(self, items, key):
        found = next((i for i in items if i["id"] == key), None)
        if not found:
            raise ValueError("That is not on the list any more.")
        return found

    # -- timers --
    def add_timer(self, seconds, label=""):
        seconds = int(seconds)
        if not 1 <= seconds <= 99 * 3600:
            raise ValueError("A timer can run from one second to 99 hours.")
        with self.wake:
            t = {"id": secrets.token_hex(6), "label": str(label)[:80], "seconds": seconds, "ends": time.time() + seconds,
                 "left": seconds, "state": "running"}
            self.timers.append(t)
            self._done()
        return t

    def timer(self, key, do):
        with self.wake:
            t, now = self._find(self.timers, key), time.time()
            if do == "pause" and t["state"] == "running":
                t.update(state="paused", left=max(1, t["ends"] - now))
            elif do == "resume" and t["state"] == "paused":
                t.update(state="running", ends=now + t["left"])
            elif do == "more":  # one more minute, also for a timer that is ringing
                if t["state"] == "paused":
                    t["left"] += 60
                else:
                    t.update(state="running", ends=max(now, t["ends"]) + 60)
                t["seconds"] = max(t["seconds"], int(t["left"] if t["state"] == "paused" else t["ends"] - now))
            elif do == "again":
                t.update(state="running", ends=now + t["seconds"], left=t["seconds"])
            elif do == "remove":
                self.timers.remove(t)
            self.hush("timer:" + key)
            self._done()

    # -- reminders --
    def add_reminder(self, text, due=None, repeat="none", important=False):
        text = str(text).strip()[:300]
        if not text:
            raise ValueError("Write what the reminder is for.")
        with self.wake:
            r = {"id": secrets.token_hex(6), "text": text, "due": float(due) if due else None,
                 "repeat": repeat if repeat in REPEATS and due else "none", "important": bool(important), "done": None, "fired": False}
            self.reminders.append(r)
            self._done()
        return r

    def edit_reminder(self, key, **new):
        with self.wake:
            r = self._find(self.reminders, key)
            if "text" in new and str(new["text"]).strip():
                r["text"] = str(new["text"]).strip()[:300]
            if "due" in new:
                r.update(due=float(new["due"]) if new["due"] else None, fired=False)
            if new.get("repeat") in REPEATS:
                r["repeat"] = new["repeat"] if r["due"] else "none"
            if "important" in new:
                r["important"] = bool(new["important"])
            self.hush("reminder:" + key)
            self._done()

    def reminder(self, key, do):
        with self.wake:
            r, now = self._find(self.reminders, key), time.time()
            if do == "done" and r["repeat"] != "none" and r["due"]:
                r.update(due=following(r["due"], r["repeat"], now), fired=False)
            elif do == "done":
                r["done"] = None if r["done"] else now
            elif do == "snooze":
                if r["repeat"] != "none":  # the series keeps its own rhythm, only this once comes back later
                    self.reminders.append({**r, "id": secrets.token_hex(6), "repeat": "none", "due": now + 600, "fired": False})
                    r.update(due=following(r["due"], r["repeat"], now), fired=False)
                else:
                    r.update(due=now + 600, fired=False)
            elif do == "remove":
                self.reminders.remove(r)
            # finished ones stay for a day, so a slip can be taken back
            self.reminders[:] = [x for x in self.reminders if not x["done"] or now - x["done"] < 86400]
            self.hush("reminder:" + key)
            self._done()
