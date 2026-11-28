import datetime as dt
import json
import os
import sqlite3
import tempfile
import unittest

import helpers  # noqa: F401

from classify import AWAY, SLACK, WORK, Verdict
from demo_data import generate
from notify import MorningReport, Nudger, nudge_command, nudge_verdict

S = Verdict(SLACK, "YouTube", "focus")
S2 = Verdict(SLACK, "Facebook", "focus")
W = Verdict(WORK, "IntelliJ IDEA", "focus")
A = Verdict(AWAY, "bezczynność", "idle")


def feed(nudger, seq, t0=1_000_000.0):
    """seq: lista (verdict, sekundy). Zwraca listę (czas od startu, komunikat)."""
    out, t = [], t0
    for v, secs in seq:
        for _ in range(int(secs // 5)):
            t += 5
            msg = nudger.update(t, 5, v)
            if msg:
                out.append((t - t0, msg))
    return out


class NudgerTest(unittest.TestCase):
    def test_nudge_after_5_minutes_then_every_5(self):
        msgs = feed(Nudger(300, 300), [(W, 60), (S, 12 * 60)])
        self.assertEqual([round(t) for t, _ in msgs], [60 + 300, 60 + 600])
        self.assertIn("5 min opierdalania (YouTube)", msgs[0][1])
        self.assertIn("10 min", msgs[1][1])

    def test_no_nudge_under_5_minutes(self):
        self.assertEqual(feed(Nudger(300, 300), [(S, 290), (W, 600), (S, 290)]), [])

    def test_short_work_blip_does_not_reset(self):
        # 3 min YouTube, 10 s IntelliJ (Cmd+Tab), 3 min Facebook = 6 min ciągłego opierdalania
        msgs = feed(Nudger(300, 300), [(S, 180), (W, 10), (S2, 180)])
        self.assertEqual(len(msgs), 1)

    def test_real_work_resets(self):
        self.assertEqual(feed(Nudger(300, 300), [(S, 240), (W, 60), (S, 240)]), [])

    def test_going_away_resets(self):
        self.assertEqual(feed(Nudger(300, 300), [(S, 240), (A, 120), (S, 240)]), [])

    def test_sleep_gap_resets(self):
        n = Nudger(300, 300)
        feed(n, [(S, 240)], t0=0)
        self.assertIsNone(n.update(240 + 3600, 5, S))       # po uśpieniu liczy od nowa
        msgs = feed(n, [(S, 200)], t0=240 + 3600)
        self.assertEqual(msgs, [])


class DiscordOpenTest(unittest.TestCase):
    def test_no_popup_while_discord_is_open(self):
        n = Nudger(120, 300)
        msgs, t = [], 1_000_000.0
        for _ in range(int(10 * 60 / 5)):                       # 10 min Instagrama z włączonym Discordem
            t += 5
            m = n.update(t, 5, nudge_verdict(S, {"discord_running": True}, {}))
            if m:
                msgs.append(m)
        self.assertEqual(msgs, [])

    def test_after_closing_discord_counting_starts_fresh(self):
        n = Nudger(120, 300)
        t = 1_000_000.0
        for _ in range(60):                                     # 5 min z włączonym Discordem
            t += 5
            n.update(t, 5, nudge_verdict(S, {"discord_running": True}, {}))
        msgs = feed(n, [(S, 115)], t0=t)                        # po zamknięciu < 2 min - jeszcze nic
        self.assertEqual(msgs, [])

    def test_can_be_disabled_and_other_categories_untouched(self):
        self.assertEqual(nudge_verdict(S, {"discord_running": True}, {"nudge_skip_when_discord_open": False}), S)
        self.assertEqual(nudge_verdict(W, {"discord_running": True}, {}), W)
        self.assertEqual(nudge_verdict(S, {}, {}), S)


class SnoozeTest(unittest.TestCase):
    """Kliknięte "Idę się opierdalać" -> następne okno za 8 min (zamiast 5)."""

    def test_snooze_8_minutes(self):
        t0 = 1_000_000.0
        snooze = {}
        n = Nudger(120, 300, snooze=lambda: snooze.get("v"))
        out = []
        t = t0
        for _ in range(int(20 * 60 / 5)):            # 20 min ciągłego opierdalania
            t += 5
            msg = n.update(t, 5, S)
            if msg:
                out.append(round((t - t0) / 60, 2))
                if len(out) == 1:                    # przy pierwszym oknie kliknął "Idę się opierdalać"
                    snooze["v"] = (t, t + 8 * 60)
        self.assertEqual(out, [2.0, 10.0, 15.0, 20.0])   # 2 min, potem +8 (drzemka), potem znowu co 5

    def test_snooze_from_old_episode_is_ignored(self):
        t0 = 1_000_000.0
        n = Nudger(120, 300, snooze=lambda: (t0 - 600, t0 + 3600))   # kliknięte przed tym ciągiem
        msgs = feed(n, [(S, 130)], t0=t0)
        self.assertEqual(len(msgs), 1)

    def test_snooze_file_roundtrip(self):
        from notify import read_snooze, write_snooze
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "s.json")
            self.assertIsNone(read_snooze(p))
            write_snooze(8, 1000.0, p)
            self.assertEqual(read_snooze(p), (1000.0, 1480.0))


class PopupTest(unittest.TestCase):
    def test_popup_is_default(self):
        cmd = nudge_command({}, "2 min opierdalania (YouTube).", "/py", "/wt")
        self.assertEqual(cmd, ["/py", "/wt/popup.py", "--sub", "2 min opierdalania (YouTube)."])

    def test_notification_style(self):
        self.assertIsNone(nudge_command({"nudge_style": "notification"}, "x", "/py", "/wt"))

    def test_cover_frame(self):
        from popup import cover_frame
        # obrazek 1000x1000 w oknie 760x460: skala 0.76, wycentrowany w pionie
        x, y, w, h = cover_frame(1000, 1000, 760, 460)
        self.assertEqual((x, w, h), (0, 760, 760))
        self.assertAlmostEqual(y, -150)
        self.assertEqual(cover_frame(0, 0, 760, 460), (0.0, 0.0, 760, 460))

    def test_image_path_relative_to_worktracker(self):
        import popup
        self.assertEqual(popup.resolve_image("motywacja.png"), os.path.join(popup.HERE, "motywacja.png"))
        self.assertEqual(popup.resolve_image("/x/y.jpg"), "/x/y.jpg")
        self.assertEqual(popup.resolve_image(""), "")

    def test_popup_settings_from_rules(self):
        from popup import load_settings
        st = load_settings(os.path.join(helpers.ROOT, "rules.example.json"))
        self.assertEqual(st["text"], "Wracasz do roboty?")
        self.assertEqual(st["reply_image"], "")
        self.assertEqual(st["snooze"], 8)


class MorningTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = os.path.join(self.tmp.name, "state.json")
        self.db = os.path.join(self.tmp.name, "a.db")
        generate(self.db, dt.date(2026, 11, 10), days=3)       # dane do wtorku 10.11
        self.con = sqlite3.connect(self.db)
        self.m = MorningReport(self.state, 4)

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def last_before(self, ts):
        return self.con.execute("SELECT MAX(ts) FROM samples WHERE ts < ? AND idle < 60", (ts,)).fetchone()[0]

    def at(self, y, mo, d, h, mi=0):
        return dt.datetime(y, mo, d, h, mi).timestamp()

    def test_first_activity_next_day_shows_yesterday_once(self):
        t = self.at(2026, 11, 11, 8, 30)
        self.assertEqual(self.m.check(t, 2, False, self.last_before), dt.date(2026, 11, 10))
        self.assertIsNone(self.m.check(t + 60, 2, False, self.last_before))      # tylko raz
        with open(self.state, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["morning_shown"], "2026-11-11")

    def test_waits_until_you_are_at_the_computer(self):
        t = self.at(2026, 11, 11, 7)
        self.assertIsNone(self.m.check(t, 600, False, self.last_before))         # Mac stoi, nikogo nie ma
        self.assertIsNone(self.m.check(t, 0, True, self.last_before))            # ekran zablokowany
        self.assertEqual(self.m.check(t + 10, 1, False, self.last_before), dt.date(2026, 11, 10))

    def test_before_4am_is_still_the_same_day(self):
        self.m.check(self.at(2026, 11, 11, 9), 1, False, self.last_before)       # pokazane 11.11
        self.assertIsNone(self.m.check(self.at(2026, 11, 12, 2), 1, False, self.last_before))

    def test_after_weekend_shows_last_day_with_data(self):
        t = self.at(2026, 11, 13, 9)                                              # piątek, przerwa 2 dni
        self.assertEqual(self.m.check(t, 1, False, self.last_before), dt.date(2026, 11, 10))

    def test_nothing_after_long_break(self):
        self.assertIsNone(self.m.check(self.at(2026, 12, 1, 9), 1, False, self.last_before))


if __name__ == "__main__":
    unittest.main()
