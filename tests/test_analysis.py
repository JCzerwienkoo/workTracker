import datetime as dt
import random
import unittest

from helpers import CHROME_VIDEO, PDF_PATH, chrome, clf, finder, intellij, preview, rules, sample

from analysis import analyze, build_timeline, day_bounds
from classify import AWAY, SLACK, WORK

DAY = dt.date(2026, 11, 10)
T0, T1 = day_bounds(DAY, 4)
H = 3600


def at(hour, minute=0, second=0):
    """Czas w obrębie doby DAY (godziny 0-3 to już następny dzień kalendarzowy)."""
    d = DAY if hour >= 4 else DAY + dt.timedelta(days=1)
    return dt.datetime.combine(d, dt.time(hour, minute, second)).timestamp()


class Builder:
    """Generuje próbki co 5 s jak prawdziwy tracker."""

    def __init__(self, start):
        self.t = start
        self.samples = []
        self.last_input = start

    def run(self, seconds, data, moving=True, step=5.0):
        end = self.t + seconds
        while self.t + step <= end + 1e-9:
            self.t += step
            if moving:
                self.last_input = self.t
            self.samples.append((self.t, step, self.t - self.last_input, data))
        return self

    def sleep(self, seconds):
        self.t += seconds
        self.last_input = self.t
        return self

    def after_gap(self, data):
        """Pierwsza próbka po uśpieniu: tracker zapisuje dur=5."""
        self.t += 5
        self.samples.append((self.t, 5.0, 0.0, data))
        return self


def timeline(samples, r=None):
    r = r or rules()
    return build_timeline(sorted(samples, key=lambda s: s[0]), clf(), T0, T1, r), r


WORK_S = sample(intellij(), 0, [[intellij()], [chrome("https://github.com/x")]])
IG_SIDE = sample(intellij(), 0, [[intellij()], [chrome("https://instagram.com/")]])
SLACK_S = sample(chrome("https://instagram.com/"), 0, [[chrome("https://instagram.com/")]])
YT_PLAY = sample(intellij(), 0, [[intellij()], [chrome("https://youtube.com/watch?v=1")]], video=CHROME_VIDEO)
PDF_S = sample(finder(), 0, [[finder()], [preview(path=PDF_PATH)]], mouse=1)


class Invariant(unittest.TestCase):
    """Praca + opierdalanie + poza komputerem == od pierwszej do ostatniej aktywności."""

    def assert_partition(self, spans, a):
        self.assertTrue(spans)
        for x, y in zip(spans, spans[1:]):
            self.assertAlmostEqual(x.end, y.start, places=6, msg="dziura albo nakładanie")
            self.assertGreater(x.end, x.start)
        total = sum(a["totals"].values())
        self.assertAlmostEqual(total, a["last"] - a["first"], places=6)

    def test_realistic_day_with_two_monitors_sleep_and_idle(self):
        b = Builder(at(8, 30))
        b.run(40 * 60, WORK_S).run(10 * 60, IG_SIDE).run(5 * 60, YT_PLAY).run(3 * 60, SLACK_S)
        b.run(6 * 60, WORK_S, moving=False)          # wyszedł - po 2 min poza komputerem
        b.sleep(45 * 60).after_gap(WORK_S)            # Mac spał 45 min
        b.run(4 * 60, PDF_S, moving=False)            # czyta PDF 4 min bez myszy
        b.run(30 * 60, WORK_S)
        spans, r = timeline(b.samples)
        a = analyze(spans, r)
        self.assert_partition(spans, a)
        self.assertAlmostEqual(a["first"], at(8, 30))
        self.assertAlmostEqual(a["last"], b.t)
        self.assertAlmostEqual(a["side_total"], 10 * 60)
        self.assertAlmostEqual(a["reasons"][(AWAY, "sleep")], 45 * 60)
        self.assertAlmostEqual(a["reasons"][(SLACK, "video_side")], 5 * 60)
        # 40 + 10 + 4 (PDF) + 30 (+5 s pierwszej próbki po uśpieniu)
        self.assertAlmostEqual(a["totals"][WORK], (40 + 10 + 4 + 30) * 60 + 5)

    def test_random_day_never_double_counts(self):
        rnd = random.Random(7)
        states = [WORK_S, IG_SIDE, SLACK_S, YT_PLAY, PDF_S]
        for _ in range(20):
            b = Builder(at(rnd.randint(4, 10), rnd.randint(0, 59)))
            for _ in range(rnd.randint(5, 60)):
                kind = rnd.random()
                if kind < 0.1:
                    b.sleep(rnd.randint(20, 3000)).after_gap(rnd.choice(states))
                else:
                    b.run(rnd.randint(1, 120) * 5, rnd.choice(states), moving=rnd.random() > 0.3)
            # drugi tracker (np. -v obok autostartu) zapisujący co 5 s z przesunięciem 2 s
            dup = [(ts + 2, d, i, x) for ts, d, i, x in b.samples[::3]]
            spans, r = timeline(b.samples + dup)
            if not spans:
                continue
            a = analyze(spans, r)
            self.assert_partition(spans, a)
            self.assertLessEqual(a["last"] - a["first"], b.t + 2 - b.samples[0][0] + 5)

    def test_day_boundary_at_4am(self):
        b = Builder(T0 - 600)
        b.run(20 * 60, WORK_S)                       # 3:50 - 4:10 (poprzednia doba do 4:00)
        spans, r = timeline(b.samples)
        a = analyze(spans, r)
        self.assertAlmostEqual(a["first"], T0)       # liczy się od 4:00
        self.assertAlmostEqual(a["totals"][WORK], 10 * 60)

    def test_only_away_means_no_data(self):
        b = Builder(at(9)).run(600, WORK_S, moving=False)
        b.samples = [(t, d, 999, s) for t, d, _, s in b.samples]
        spans, _ = timeline(b.samples)
        self.assertEqual(spans, [])


class IdleHandling(unittest.TestCase):
    def test_retroactive_idle_marks_whole_idle_period_away(self):
        b = Builder(at(10)).run(10 * 60, WORK_S).run(10 * 60, WORK_S, moving=False).run(60, WORK_S)
        spans, r = timeline(b.samples)
        a = analyze(spans, r)
        self.assertAlmostEqual(a["totals"][WORK], 11 * 60)
        self.assertAlmostEqual(a["totals"][AWAY], 10 * 60)

    def test_without_retroactive_first_2_minutes_count(self):
        r = rules()
        r["idle_retroactive"] = False
        only_ij = sample(intellij(), 0, [[intellij()]])
        b = Builder(at(10)).run(10 * 60, only_ij).run(10 * 60, only_ij, moving=False).run(60, only_ij)
        spans, _ = timeline(b.samples, r)
        a = analyze(spans, r)
        self.assertAlmostEqual(a["totals"][AWAY], 10 * 60 - 120 + 5, delta=5)

    def test_github_next_to_intellij_extends_threshold_to_5_min(self):
        r = rules()
        r["idle_retroactive"] = False
        b = Builder(at(10)).run(60, WORK_S).run(10 * 60, WORK_S, moving=False).run(60, WORK_S)
        spans, _ = timeline(b.samples, r)
        a = analyze(spans, r)
        self.assertAlmostEqual(a["totals"][AWAY], 10 * 60 - 300 + 5, delta=5)

    def test_pdf_reading_4_min_stays_work(self):
        b = Builder(at(10)).run(60, WORK_S).run(4 * 60, PDF_S, moving=False).run(60, WORK_S)
        spans, r = timeline(b.samples)
        a = analyze(spans, r)
        self.assertAlmostEqual(a["totals"][WORK], 6 * 60)
        self.assertEqual(a["totals"][AWAY], 0)

    def test_watching_video_idle_is_slacking(self):
        yt = sample(chrome("https://youtube.com/watch?v=1"), 0, [[chrome("https://youtube.com/watch?v=1")]],
                    video=CHROME_VIDEO)
        b = Builder(at(20)).run(60, WORK_S).run(30 * 60, yt, moving=False).run(60, WORK_S)
        spans, r = timeline(b.samples)
        a = analyze(spans, r)
        self.assertAlmostEqual(a["totals"][SLACK], 30 * 60)
        self.assertEqual(a["totals"][AWAY], 0)


class KorkiTotals(unittest.TestCase):
    def test_four_categories_still_add_up(self):
        from classify import KORKI
        meet = sample(chrome("https://meet.google.com/x"), 0, [[chrome("https://meet.google.com/x")]])
        meet["meet_call"] = True                                         # trwa lekcja przez Meet
        b = Builder(at(16)).run(30 * 60, WORK_S).run(60 * 60, meet, moving=False).run(10 * 60, SLACK_S)
        spans, r = timeline(b.samples)
        a = analyze(spans, r)
        self.assertAlmostEqual(a["totals"][KORKI], 60 * 60)            # godzina lekcji bez ruszania myszą
        self.assertAlmostEqual(sum(a["totals"].values()), a["last"] - a["first"])


class Metrics(unittest.TestCase):
    def test_blocks_and_slacking_entries(self):
        b = Builder(at(9))
        b.run(30 * 60, WORK_S).run(10, SLACK_S)          # 10 s wtrącenia - nie przerywa
        b.run(10 * 60, WORK_S).run(5 * 60, SLACK_S)      # 5 min opierdalania - przerywa
        b.run(20 * 60, WORK_S).run(60, SLACK_S).run(26 * 60, WORK_S)
        spans, r = timeline(b.samples)
        a = analyze(spans, r)
        lengths = sorted(round((e - s) / 60, 2) for s, e in a["work_blocks"])
        self.assertEqual(lengths, [20.0, 26.0, round(40 + 10 / 60, 2)])
        self.assertEqual(len(a["long_blocks"]), 2)     # >= 25 min
        self.assertAlmostEqual(a["longest"][1] - a["longest"][0], 40 * 60 + 10)
        self.assertEqual(a["slack_entries"], 2)        # 5 min i 1 min; 10 s się nie liczy

    def test_top_labels(self):
        b = Builder(at(9)).run(600, WORK_S).run(300, SLACK_S).run(120, PDF_S)
        spans, r = timeline(b.samples)
        a = analyze(spans, r)
        self.assertEqual(a["by_label"][WORK].most_common(1)[0][0], "IntelliJ IDEA")
        self.assertIn("Preview: Debugger w IntelliJ IDEA.pdf", a["by_label"][WORK])
        self.assertEqual(list(a["by_label"][SLACK]), ["Instagram"])


if __name__ == "__main__":
    unittest.main()
