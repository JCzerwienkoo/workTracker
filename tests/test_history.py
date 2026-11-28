import datetime as dt
import os
import sqlite3
import tempfile
import unittest
from unittest import mock

from helpers import clf, rules

import history
from analysis import analyze_day
from classify import AWAY, SLACK, WORK, Classifier
from demo_data import generate

LAST = dt.date(2026, 11, 10)


class History(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "a.db")
        self.cache = self.db + ".days-cache.json"
        generate(self.db, LAST, days=14)
        self.con = sqlite3.connect(self.db)
        self.now = dt.datetime(2026, 11, 12, 12).timestamp()   # wszystkie dni zakończone

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def collect(self, r=None):
        r = r or rules()
        return history.collect(self.con, Classifier(r), r, self.cache, now=self.now)

    def test_all_time_equals_sum_of_days(self):
        r = rules()
        h = history.aggregate(self.collect(r), r)
        c = clf()
        expected = {k: 0.0 for k in (WORK, SLACK, AWAY)}
        n = 0
        for i in range(14):
            a = analyze_day(self.con, LAST - dt.timedelta(days=i), c, r)
            if a["first"] is not None:
                n += 1
                # każdy dzień sam w sobie bez dublowania
                self.assertAlmostEqual(sum(a["totals"].values()), a["last"] - a["first"], places=4)
                for k in expected:
                    expected[k] += a["totals"][k]
        self.assertEqual(h["n_days"], n)
        for k in expected:
            self.assertAlmostEqual(h["totals"][k], expected[k], places=4)
        self.assertAlmostEqual(sum(h["work_labels"].values()), expected[WORK], places=4)
        self.assertGreater(h["longest"][0], 0)
        self.assertEqual(h["best_day"]["totals"][WORK], max(s["totals"][WORK] for s in h["days"]))

    def test_cache_is_used_and_invalidated_by_rule_change(self):
        first = self.collect()
        self.assertTrue(os.path.exists(self.cache))
        with mock.patch.object(history, "analyze_day", side_effect=AssertionError("nie powinno liczyć")):
            again = self.collect()          # wszystko z cache'u
        self.assertEqual(first, again)

        r = rules()
        r["work"]["domains"].append("youtube.com")   # zmiana reguł -> przeliczenie wstecz
        changed = history.aggregate(self.collect(r), r)
        before = history.aggregate(first, rules())
        self.assertGreater(changed["totals"][WORK], before["totals"][WORK])
        self.assertNotIn("YouTube", changed["slack_labels"])

    def test_today_is_never_cached(self):
        now = dt.datetime(2026, 11, 10, 18).timestamp()    # 10.11 trwa
        r = rules()
        history.collect(self.con, Classifier(r), r, self.cache, now=now)
        import json
        with open(self.cache, encoding="utf-8") as f:
            cached = json.load(f)["days"]
        self.assertNotIn("2026-11-10", cached)
        self.assertIn("2026-11-09", cached)

    def test_empty_db(self):
        con = sqlite3.connect(":memory:")
        con.execute("CREATE TABLE samples (ts REAL, dur REAL, idle REAL, app TEXT, data TEXT)")
        r = rules()
        self.assertEqual(history.collect(con, Classifier(r), r, None), [])
        self.assertEqual(history.aggregate([], r)["n_days"], 0)


class Streaks(unittest.TestCase):
    def day(self, iso, work_h):
        return {"day": iso, "totals": {WORK: work_h * 3600, SLACK: 0, AWAY: 0}}

    def test_streaks(self):
        days = [self.day("2026-11-01", 2), self.day("2026-11-02", 3), self.day("2026-11-03", 5),
                self.day("2026-11-04", 0.5),                      # za mało - przerywa
                self.day("2026-11-06", 4), self.day("2026-11-07", 4)]
        cur, best, end = history._streaks(days, 3600)
        self.assertEqual((cur, best, end), (2, 3, "2026-11-03"))


if __name__ == "__main__":
    unittest.main()
