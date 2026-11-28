"""Powiadomienia macOS i "inteligentne" przypomnienia (bez pyobjc - testowalne).

  - Nudger: przypomina, gdy opierdalanie trwa bez przerwy dłużej niż nudge_after_minutes.
  - MorningReport: przy pierwszej aktywności nowego dnia pokazuje raport z ostatniego
    dnia z danymi (zwykle wczoraj).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
from collections import Counter

from classify import SLACK

SNOOZE_PATH = os.path.expanduser("~/.worktracker/nudge_snooze.json")


def write_snooze(minutes: float, now: float, path: str = SNOOZE_PATH) -> None:
    """Kliknięte "Idę się opierdalać": następne okno dopiero za `minutes` minut."""
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"set_at": now, "until": now + minutes * 60}, f)
    except OSError:
        pass


def read_snooze(path: str = SNOOZE_PATH) -> tuple[float, float] | None:
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return float(d["set_at"]), float(d["until"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


_SCRIPT = ['on run argv',
           'display notification (item 2 of argv) with title (item 1 of argv) sound name "Glass"',
           'end run']


def notify(title: str, text: str) -> None:
    """Dymek w prawym górnym rogu ekranu (Centrum powiadomień)."""
    if sys.platform != "darwin":
        return
    args = ["osascript"]
    for line in _SCRIPT:
        args += ["-e", line]
    try:
        subprocess.Popen(args + [title, text], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


def fmt_short(sec: float) -> str:
    m = int(sec // 60)
    return f"{m} min" if m < 60 else f"{m // 60}h{m % 60:02d}"


def nudge_verdict(verdict, data: dict, rules: dict):
    """Gdy Discord jest włączony, okno z przypomnieniem się nie pokazuje (kategoria w raporcie bez zmian)."""
    if data.get("discord_running") and rules.get("nudge_skip_when_discord_open", True) and verdict.category == SLACK:
        return verdict.__class__("discord", verdict.label, "discord_open")
    return verdict


def nudge_command(rules: dict, msg: str, python: str, here: str) -> list[str] | None:
    """Polecenie okna na środku ekranu (nudge_style = "popup") albo None = zwykłe powiadomienie."""
    if rules.get("nudge_style", "popup") != "popup":
        return None
    return [python, os.path.join(here, "popup.py"), "--sub", msg]


def nudge(rules: dict, msg: str, python: str, here: str) -> None:
    cmd = nudge_command(rules, msg, python, here)
    if cmd is None or sys.platform != "darwin":
        notify("WorkTracker", msg)
        return
    try:
        subprocess.Popen(cmd, cwd=here, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        notify("WorkTracker", msg)


class Nudger:
    """Liczy ciągłe opierdalanie. Krótkie wtrącenia (< blip) go nie przerywają,
    przerwa w zapisie (uśpienie Maca) zaczyna liczenie od nowa."""

    def __init__(self, after_s: float = 300, repeat_s: float = 300, blip_s: float = 15, max_gap: float = 15,
                 snooze=None):
        self.after, self.repeat, self.blip, self.max_gap = after_s, repeat_s, blip_s, max_gap
        self.snooze = snooze      # funkcja -> (kiedy kliknięto, do kiedy cisza) albo None
        self.reset()

    def reset(self) -> None:
        self.start = None
        self.nonslack_since = None
        self.last_nudge = None
        self.last_ts = None
        self.labels: Counter = Counter()

    def update(self, ts: float, dur: float, verdict) -> str | None:
        if self.last_ts is not None and ts - self.last_ts > self.max_gap:
            self.reset()
        self.last_ts = ts
        if verdict.category == SLACK:
            self.nonslack_since = None
            if self.start is None:
                self.start, self.last_nudge, self.labels = ts - dur, None, Counter()
            self.labels[verdict.label] += dur
            length = ts - self.start
            if length >= self.after and (self.last_nudge is None or ts - self.last_nudge >= self.repeat):
                s = self.snooze() if self.snooze else None
                if s and s[0] >= self.start and ts < s[1]:
                    return None   # "Idę się opierdalać" w tym ciągu - czekamy do końca drzemki
                self.last_nudge = ts
                top = self.labels.most_common(1)[0][0]
                return f"{fmt_short(length)} opierdalania ({top}). Wracasz do roboty?"
            return None
        if self.start is not None:
            if self.nonslack_since is None:
                self.nonslack_since = ts - dur
            if ts - self.nonslack_since >= self.blip:
                self.reset()
                self.last_ts = ts
        return None


class MorningReport:
    """Raz dziennie, przy pierwszej aktywności (ruch myszą, ekran odblokowany) po day_start_hour,
    otwiera raport z ostatniego dnia z danymi - zwykle wczorajszego."""

    def __init__(self, state_path: str, day_start_hour: int = 4, max_days_back: int = 7):
        self.state_path = state_path
        self.start_hour = day_start_hour
        self.max_back = max_days_back

    def logical_day(self, ts: float) -> dt.date:
        return (dt.datetime.fromtimestamp(ts) - dt.timedelta(hours=self.start_hour)).date()

    def _load(self) -> dict:
        try:
            with open(self.state_path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def _save(self, state: dict) -> None:
        tmp = self.state_path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(state, f)
            os.replace(tmp, self.state_path)
        except OSError:
            pass

    def check(self, now: float, idle: float, locked: bool, last_data_before) -> dt.date | None:
        """last_data_before(ts) -> unix time ostatniej próbki przed ts albo None.
        Zwraca dzień do pokazania (raz na dzień) albo None."""
        if locked or idle > 60:
            return None
        today = self.logical_day(now)
        state = self._load()
        if state.get("morning_shown") == today.isoformat():
            return None
        state["morning_shown"] = today.isoformat()
        self._save(state)
        t0 = dt.datetime.combine(today, dt.time(self.start_hour)).timestamp()
        last = last_data_before(t0)
        if last is None:
            return None
        day = self.logical_day(last)
        if (today - day).days > self.max_back:
            return None
        return day
