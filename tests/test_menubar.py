import datetime as dt
import json
import os
import sqlite3
import tempfile
import unittest

from helpers import CHROME_VIDEO, chrome, intellij, sample  # noqa: F401

from classify import AWAY, SLACK, WORK
from menubar import Model

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class MenubarModel(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "a.db")
        con = sqlite3.connect(self.db)
        con.execute("CREATE TABLE samples (ts REAL, dur REAL, idle REAL, app TEXT, data TEXT)")
        self.t0 = dt.datetime(2026, 11, 11, 10, 0).timestamp()
        work = sample(intellij(), 0, [[intellij()]])
        yt = sample(chrome("https://youtube.com/watch?v=1"), 0, [[chrome("https://youtube.com/watch?v=1")]])
        rows, t = [], self.t0
        for data, n in ((work, 12 * 75), (yt, 12 * 10)):          # 75 min pracy, potem 10 min YouTube
            for _ in range(n):
                t += 5
                rows.append((t, 5.0, 1.0, "", json.dumps(data)))
        con.executemany("INSERT INTO samples VALUES (?,?,?,?,?)", rows)
        con.commit()
        con.close()
        self.end = t
        self.m = Model(self.db, os.path.join(ROOT, "rules.example.json"))

    def tearDown(self):
        self.tmp.cleanup()

    def test_title_and_lines(self):
        self.m.refresh(now=self.end + 2)
        self.assertEqual(self.m.now_cat, SLACK)
        self.assertEqual(self.m.title(), "🔴 1h15")
        lines = self.m.lines()
        self.assertEqual(lines[0], "Teraz: opierdalanie (YouTube)")
        self.assertEqual(lines[1], "Praca dziś: 1h15")
        self.assertEqual(lines[2], "Korki: 0 min")
        self.assertEqual(lines[3], "Opierdalanie: 10 min")

    def test_stale_data_means_away(self):
        self.m.refresh(now=self.end + 600)                         # tracker nie pisze od 10 min
        self.assertEqual(self.m.now_cat, AWAY)
        self.assertEqual(self.m.title(), "1h15")                   # bez kółka

    def test_minutes_format(self):
        self.m.totals[WORK] = 42 * 60
        self.m.now_cat = WORK
        self.assertEqual(self.m.title(), "42m")                    # praca: sam czas, bez kółka
        self.m.now_cat = SLACK
        self.assertEqual(self.m.title(), "🔴 42m")


if __name__ == "__main__":
    unittest.main()
