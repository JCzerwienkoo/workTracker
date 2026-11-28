#!/usr/bin/env python3
"""
Licznik WorkTrackera w pasku menu (u góry ekranu, obok zegara):

    3h12      - dziś 3h12 pracy (pracujesz albo jesteś poza komputerem)
    🔴 3h12   - teraz się opierdalasz

Kliknięcie pokazuje szczegóły dnia i skróty do raportów. Czyta tylko bazę trackera
(~/.worktracker/activity.db) - sam niczego nie zapisuje i niczego nie śledzi.

  .venv/bin/python menubar.py      (autostart: ./install.sh --autostart)
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sqlite3
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from analysis import analyze_day  # noqa: E402
from classify import AWAY, CATEGORIES, KORKI, LABELS, SLACK, WORK, Classifier, load_rules  # noqa: E402
from notify import fmt_short  # noqa: E402

DB_PATH = os.path.expanduser("~/.worktracker/activity.db")
RULES_PATH = os.path.join(HERE, "rules.json")
if not os.path.exists(RULES_PATH):
    RULES_PATH = os.path.join(HERE, "rules.example.json")
STATE_ICON = {WORK: "", KORKI: "", SLACK: "🔴", AWAY: ""}    # kółko tylko przy opierdalaniu
FRESH_S = 20        # próbka starsza niż tyle sekund = tracker nie działa / Mac spał
TOTALS_EVERY_S = 60


class Model:
    """Logika licznika bez AppKit (testowalna)."""

    def __init__(self, db_path: str = DB_PATH, rules_path: str = RULES_PATH):
        self.db_path, self.rules_path = db_path, rules_path
        self._rules_mtime = None
        self.rules: dict = {}
        self.clf: Classifier | None = None
        self.totals = {c: 0.0 for c in CATEGORIES}
        self.longest = 0.0
        self.now_cat, self.now_label = AWAY, ""
        self._totals_at = 0.0

    def _reload_rules(self) -> None:
        try:
            m = os.path.getmtime(self.rules_path)
        except OSError:
            return
        if m != self._rules_mtime:
            self._rules_mtime = m
            self.rules = load_rules(self.rules_path)
            self.clf = Classifier(self.rules)
            self._totals_at = 0.0

    def refresh(self, now: float | None = None) -> None:
        now = time.time() if now is None else now
        self._reload_rules()
        if self.clf is None or not os.path.exists(self.db_path):
            return
        con = sqlite3.connect(self.db_path)
        try:
            row = con.execute("SELECT ts, idle, data FROM samples ORDER BY ts DESC LIMIT 1").fetchone()
            if row and now - row[0] <= FRESH_S:
                v = self.clf.classify(row[1], json.loads(row[2]))
                self.now_cat, self.now_label = v.category, v.label
            else:
                self.now_cat, self.now_label = AWAY, ""
            if now - self._totals_at >= TOTALS_EVERY_S:
                self._totals_at = now
                start_hour = int(self.rules.get("day_start_hour", 4))
                day = (dt.datetime.fromtimestamp(now) - dt.timedelta(hours=start_hour)).date()
                a = analyze_day(con, day, self.clf, self.rules)
                self.totals = {c: a["totals"].get(c, 0.0) for c in CATEGORIES}
                self.longest = (a["longest"][1] - a["longest"][0]) if a["longest"] else 0.0
        finally:
            con.close()

    def title(self) -> str:
        return f"{STATE_ICON[self.now_cat]} {fmt_short(self.totals[WORK]).replace(' min', 'm')}".strip()

    def lines(self) -> list[str]:
        now = f"Teraz: {LABELS[self.now_cat].lower()}" + (f" ({self.now_label})" if self.now_label else "")
        return [
            now,
            f"Praca dziś: {fmt_short(self.totals[WORK])}",
            f"Korki: {fmt_short(self.totals[KORKI])}",
            f"Opierdalanie: {fmt_short(self.totals[SLACK])}",
            f"Poza komputerem: {fmt_short(self.totals[AWAY])}",
            f"Najdłuższy blok: {fmt_short(self.longest)}",
        ]


def run_app() -> None:  # pragma: no cover - wymaga macOS
    import objc
    from AppKit import (NSApplication, NSApplicationActivationPolicyAccessory, NSMenu, NSMenuItem,
                        NSStatusBar, NSVariableStatusItemLength)
    from Foundation import NSObject, NSTimer

    model = Model()
    python = sys.executable

    class Delegate(NSObject):
        def applicationDidFinishLaunching_(self, _n):
            self.item = NSStatusBar.systemStatusBar().statusItemWithLength_(NSVariableStatusItemLength)
            self.item.button().setTitle_("⏱ …")
            self.menu = NSMenu.alloc().init()
            self.menu.setAutoenablesItems_(False)
            self.info = []
            for _ in range(6):
                it = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("", None, "")
                it.setEnabled_(False)
                self.menu.addItem_(it)
                self.info.append(it)
            self.menu.addItem_(NSMenuItem.separatorItem())
            for title, sel in (("Raport z dziś", "openToday:"), ("Raport z wczoraj", "openYesterday:"),
                               ("Cała historia", "openAll:")):
                it = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, sel, "")
                it.setTarget_(self)
                self.menu.addItem_(it)
            self.menu.addItem_(NSMenuItem.separatorItem())
            q = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("Ukryj licznik (do ponownego logowania)",
                                                                       "quit:", "")
            q.setTarget_(self)
            self.menu.addItem_(q)
            self.item.setMenu_(self.menu)
            self.timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
                10.0, self, "tick:", None, True)
            self.tick_(None)

        def tick_(self, _t):
            try:
                with objc.autorelease_pool():
                    model.refresh()
                    self.item.button().setTitle_(model.title())
                    for it, text in zip(self.info, model.lines()):
                        it.setTitle_(text)
            except Exception as e:
                print(f"[menubar] {e}", file=sys.stderr, flush=True)

        def _report(self, *args):
            subprocess.Popen([python, os.path.join(HERE, "report.py"), *args], cwd=HERE,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        def openToday_(self, _s):
            self._report()

        def openYesterday_(self, _s):
            self._report("wczoraj")

        def openAll_(self, _s):
            self._report("wszystko")

        def quit_(self, _s):
            NSApplication.sharedApplication().terminate_(self)

    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)   # bez ikony w Docku
    delegate = Delegate.alloc().init()
    app.setDelegate_(delegate)
    app.run()


if __name__ == "__main__":
    run_app()
