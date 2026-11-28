import contextlib
import datetime as dt
import io
import os
import tempfile
import unittest

import helpers  # noqa: F401

import report
from demo_data import generate


class ReportEndToEnd(unittest.TestCase):
    def test_report_from_sqlite(self):
        with tempfile.TemporaryDirectory() as tmp:
            db, out = os.path.join(tmp, "a.db"), os.path.join(tmp, "r.html")
            generate(db, dt.date(2026, 11, 10))
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                report.main(["2026-11-10", "--db", db, "--out", out, "--no-open"])
            text = buf.getvalue()
            self.assertIn("Praca:", text)
            self.assertIn("Opierdalanie:", text)
            self.assertIn("Poza komputerem:", text)
            self.assertIn("✓", text)                 # suma == od pierwszej do ostatniej aktywności
            self.assertNotIn("NIE ZGADZA", text)
            self.assertIn("Najdłuższy nieprzerwany blok pracy", text)
            with open(out, encoding="utf-8") as f:
                page = f.read()
            self.assertIn("Ostatnie 7 dni", page)
            self.assertIn("color-scheme: dark", page)
            week = page[page.index("Ostatnie 7 dni"):page.index("Gdzie poszedł czas")]
            self.assertNotIn("Poza komputerem", week)                  # 7 dni: bez czasu poza komputerem
            self.assertIn("Poza komputerem", page[:page.index("Ostatnie 7 dni")])   # ale w dniu jest
            self.assertNotIn("Jasny / ciemny", page)
            with open(os.path.join(tmp, "wszystko.html"), encoding="utf-8") as f:
                self.assertIn('href="2026-11-10.html"', f.read())       # powrót do tego dnia
            # raport dzienny odświeża też całą historię (link "Cała historia")
            self.assertTrue(os.path.exists(os.path.join(tmp, "wszystko.html")))

    def test_all_time_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            db, out = os.path.join(tmp, "a.db"), os.path.join(tmp, "all.html")
            generate(db, dt.date(2026, 11, 10), days=10)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                report.main(["wszystko", "--db", db, "--out", out, "--no-open"])
            text = buf.getvalue()
            self.assertIn("Cała historia", text)
            self.assertIn("Najlepszy dzień", text)
            self.assertIn("Najdłuższy blok pracy w historii", text)
            with open(out, encoding="utf-8") as f:
                page = f.read()
            self.assertIn("Dzień po dniu", page)
            self.assertIn("Kalendarz pracy", page)
            self.assertIn('class="hc l', page)

    def test_heat_levels(self):
        self.assertEqual([report.heat_level(h * 3600) for h in (0, 0.5, 1.5, 3, 5, 7)], [0, 1, 2, 3, 4, 5])

    def test_parse_day(self):
        self.assertEqual(report.parse_day("2026-11-10", 4), dt.date(2026, 11, 10))
        today = report.parse_day("dziś", 4)
        self.assertEqual(report.parse_day("wczoraj", 4), today - dt.timedelta(days=1))


if __name__ == "__main__":
    unittest.main()
