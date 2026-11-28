#!/usr/bin/env python3
"""Generuje sztuczną bazę z 7 dniami pracy - do testu raportu i podglądu, jak wygląda.

  python3 tests/demo_data.py /tmp/demo.db
  python3 report.py 2026-11-10 --db /tmp/demo.db
"""
from __future__ import annotations

import datetime as dt
import json
import os
import random
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from helpers import (CHROME_VIDEO, HTML_URL, PDF_PATH, chrome, claude_app, finder, intellij,  # noqa: E402
                     preview, sample)

IJ = intellij()
SCENES = {
    "kod_github": (sample(IJ, 0, [[IJ], [chrome("https://github.com/jan/worktracker/pull/3")]]), True),
    "kod_claude": (sample(IJ, 0, [[IJ], [chrome("https://claude.ai/chat/42")]]), True),
    "claude_app": (sample(claude_app(), 1, [[IJ], [claude_app()]]), True),
    "kod_ig_obok": (sample(IJ, 0, [[IJ], [chrome("https://www.instagram.com/")]]), True),
    "pdf_finder": (sample(finder(), 0, [[finder()], [preview(path=PDF_PATH)]], mouse=1), False),
    "html_kurs": (sample(chrome(HTML_URL), 1, [[IJ], [chrome(HTML_URL)]]), False),
    "yt_obok": (sample(IJ, 0, [[IJ], [chrome("https://www.youtube.com/watch?v=x")]], video=CHROME_VIDEO), True),
    "instagram": (sample(chrome("https://www.instagram.com/"), 1, [[IJ], [chrome("https://www.instagram.com/")]]), True),
    "wykop": (sample(chrome("https://wykop.pl/"), 1, [[IJ], [chrome("https://wykop.pl/")]]), True),
    "slack": (sample({"app": "Slack", "bundle": "com.tinyspeck.slackmacgap"}, 0,
                     [[{"app": "Slack", "frac": 1}], [chrome("https://claude.ai/")]]), True),
    "yt_film": (sample(chrome("https://www.youtube.com/watch?v=film"), 1,
                       [[IJ], [chrome("https://www.youtube.com/watch?v=film")]], video=CHROME_VIDEO), False),
    "korki_meet": (dict(sample(chrome("https://meet.google.com/abc"), 1, [[IJ], [chrome("https://meet.google.com/abc")]]),
                        meet_call=True), False),
    "lunch": (sample(IJ, 0, [[IJ], [chrome("https://github.com/")]]), False),
}


def day_plan(rnd: random.Random):
    plan = []
    for _ in range(rnd.randint(16, 24)):
        r = rnd.random()
        if r < 0.45:
            plan.append((rnd.choice(["kod_github", "kod_claude", "claude_app", "kod_ig_obok"]), rnd.randint(8, 70)))
        elif r < 0.6:
            plan.append((rnd.choice(["pdf_finder", "html_kurs"]), rnd.randint(5, 30)))
        elif r < 0.85:
            plan.append((rnd.choice(["instagram", "wykop", "slack", "yt_obok"]), rnd.randint(1, 15)))
        elif r < 0.89:
            plan.append(("yt_film", rnd.randint(10, 40)))
        elif r < 0.94:
            plan.append(("korki_meet", rnd.randint(45, 60)))
        else:
            plan.append(("lunch", rnd.randint(20, 50)))
    return plan


def generate(db: str, last_day: dt.date, days: int = 7, seed: int = 3) -> None:
    if os.path.exists(db):
        os.remove(db)
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE samples (ts REAL NOT NULL, dur REAL NOT NULL, idle REAL NOT NULL, app TEXT, data TEXT NOT NULL)")
    rnd = random.Random(seed)
    for k in range(days):
        day = last_day - dt.timedelta(days=days - 1 - k)
        if day.weekday() == 6 and k != days - 1:
            continue  # niedziela wolna
        t = dt.datetime.combine(day, dt.time(8, rnd.randint(0, 50))).timestamp()
        last_input = t
        rows = []
        for name, minutes in day_plan(rnd):
            data, moving = SCENES[name]
            if name == "lunch":       # sen Maca w połowie
                t += minutes * 60
                last_input = t
                continue
            for _ in range(minutes * 12):
                t += 5
                if moving or rnd.random() < 0.02:
                    last_input = t
                rows.append((t, 5.0, t - last_input, data["front"].get("app", ""), json.dumps(data)))
        con.executemany("INSERT INTO samples VALUES (?,?,?,?,?)", rows)
    con.commit()
    con.close()


if __name__ == "__main__":
    generate(sys.argv[1] if len(sys.argv) > 1 else "/tmp/worktracker-demo.db", dt.date(2026, 11, 10))
