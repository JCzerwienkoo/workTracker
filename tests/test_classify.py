import unittest

from helpers import (CHROME_VIDEO, HTML_URL, PDF_PATH, chrome, chrome_no_url, claude_app, clf, finder,
                     intellij, preview, sample)

from classify import AWAY, SLACK, WORK


class TwoMonitorScenarios(unittest.TestCase):
    """Scenariusze ze specyfikacji."""

    def setUp(self):
        self.c = clf()

    def test_intellij_with_static_instagram_next_to_it(self):
        ig = chrome("https://www.instagram.com/explore/")
        s = sample(intellij(), 0, [[intellij()], [ig]])
        v = self.c.classify(3, s)
        self.assertEqual(v.category, WORK)
        self.assertEqual(v.label, "IntelliJ IDEA")
        self.assertEqual(v.side, "Instagram")  # rozpraszacz wisiał obok

    def test_intellij_with_youtube_playing_next_to_it(self):
        yt = chrome("https://www.youtube.com/watch?v=abc")
        s = sample(intellij(), 0, [[intellij()], [yt]], video=CHROME_VIDEO)
        v = self.c.classify(3, s)
        self.assertEqual(v.category, SLACK)
        self.assertEqual(v.label, "YouTube")
        self.assertEqual(v.reason, "video_side")

    def test_finder_focus_pdf_on_second_screen_with_cursor(self):
        pdf = preview(path=PDF_PATH, title="Debugger w IntelliJ IDEA.pdf")
        s = sample(finder(), 0, [[finder()], [pdf]], mouse=1)
        v = self.c.classify(10, s)
        self.assertEqual(v.category, WORK)
        self.assertEqual(v.reason, "cursor")
        self.assertEqual(v.label, "Preview: Debugger w IntelliJ IDEA.pdf")

    def test_reading_pdf_4_minutes_without_mouse(self):
        pdf = preview(path=PDF_PATH)
        s = sample(pdf, 1, [[intellij()], [pdf]], mouse=1)
        self.assertEqual(self.c.classify(240, s).category, WORK)   # 4 min < 5 min
        self.assertEqual(self.c.classify(299, s).category, WORK)
        self.assertEqual(self.c.classify(301, s).category, AWAY)   # > 5 min

    def test_reading_local_html_in_chrome_without_mouse(self):
        tab = chrome(HTML_URL, "Adnotacje, dynamic proxy i Lombok")
        s = sample(tab, 1, [[intellij()], [tab]], mouse=1)
        v = self.c.classify(200, s)
        self.assertEqual(v.category, WORK)
        self.assertEqual(v.label, "plik: Adnotacje, dynamic proxy i Lombok.html")


class ScrollWithoutClick(unittest.TestCase):
    """Fokus w IntelliJ, a myszka scrolluje Facebooka na drugim monitorze bez klikania."""

    def setUp(self):
        self.c = clf()
        self.fb = chrome("https://www.facebook.com/")

    def s(self, under, scroll, key):
        s = sample(intellij(), 0, [[intellij()], [under]], mouse=1)
        s["under"] = {k: v for k, v in under.items() if k != "frac"}
        s["input"] = {"scroll": scroll, "key": key}
        return s

    def test_scrolling_facebook_without_click_is_slacking(self):
        v = self.c.classify(1, self.s(self.fb, scroll=1, key=40))
        self.assertEqual((v.category, v.reason, v.label), (SLACK, "scroll", "Facebook"))

    def test_typing_in_intellij_with_cursor_parked_on_facebook_is_work(self):
        v = self.c.classify(1, self.s(self.fb, scroll=300, key=1))
        self.assertEqual(v.category, WORK)
        self.assertEqual(v.side, "Facebook")

    def test_scroll_and_type_together_is_work(self):
        self.assertEqual(self.c.classify(1, self.s(self.fb, scroll=2, key=3)).category, WORK)

    def test_scrolling_pdf_or_github_next_to_intellij_is_work(self):
        self.assertEqual(self.c.classify(1, self.s(preview(path=PDF_PATH), scroll=1, key=60)).category, WORK)
        gh = chrome("https://github.com/a/b/pull/1")
        self.assertEqual(self.c.classify(1, self.s(gh, scroll=1, key=60)).category, WORK)

    def test_old_samples_without_input_still_work(self):
        s = self.s(self.fb, 1, 40)
        del s["input"]
        self.assertEqual(self.c.classify(1, s).category, WORK)


class Labels(unittest.TestCase):
    def setUp(self):
        self.c = clf()

    def lbl(self, url):
        return self.c.label(chrome(url))

    def test_only_selected_sites_are_named(self):
        self.assertEqual(self.lbl("https://www.facebook.com/groups/1"), "Facebook")
        self.assertEqual(self.lbl("https://m.youtube.com/watch?v=1"), "YouTube")
        self.assertEqual(self.lbl("https://youtu.be/abc"), "YouTube")
        self.assertEqual(self.lbl("https://www.instagram.com/"), "Instagram")
        self.assertEqual(self.lbl("https://x.com/home"), "X")
        self.assertEqual(self.lbl("https://twitter.com/a"), "X")
        self.assertEqual(self.lbl("https://gemini.google.com/app"), "Gemini")
        self.assertEqual(self.lbl("https://chatgpt.com/c/1"), "ChatGPT")

    def test_everything_else_is_just_chrome(self):
        for url in ("https://claude.ai/new", "https://github.com/a", "https://wykop.pl/",
                    "https://www.google.com/search?q=x", "chrome://newtab/", "https://mail.google.com/"):
            self.assertEqual(self.lbl(url), "Chrome", url)

    def test_local_files_and_apps_keep_names(self):
        self.assertEqual(self.lbl(HTML_URL), "plik: Adnotacje, dynamic proxy i Lombok.html")
        self.assertEqual(self.c.label({"app": "Discord"}), "Discord")
        self.assertIn("brak URL", self.c.label(chrome_no_url()))

    def test_without_browser_labels_every_domain_is_shown(self):
        from classify import Classifier
        from helpers import rules
        r = rules()
        del r["browser_labels"]
        self.assertEqual(Classifier(r).label(chrome("https://www.wykop.pl/")), "wykop.pl")

    def test_labels_do_not_change_categories(self):
        gh = chrome("https://github.com/a")
        self.assertEqual(self.c.classify(1, sample(gh, 0, [[gh]])).category, WORK)

    def test_gemini_and_chatgpt_are_work(self):
        for url in ("https://gemini.google.com/app/1", "https://chatgpt.com/c/1", "https://chat.openai.com/"):
            t = chrome(url)
            self.assertEqual(self.c.classify(1, sample(t, 0, [[t]])).category, WORK, url)
        g = chrome("https://www.google.com/search?q=x")      # zwykłe Google to nie Gemini
        self.assertEqual(self.c.classify(1, sample(g, 0, [[g]])).category, SLACK)
        app = {"app": "ChatGPT", "bundle": "com.openai.chat"}
        self.assertEqual(self.c.classify(1, sample(app, 0, [[app]])).category, WORK)

    def test_discord_is_work(self):
        d = {"app": "Discord", "bundle": "com.hnc.Discord"}
        self.assertEqual(self.c.classify(1, sample(d, 0, [[d]])).category, WORK)
        dc = chrome("https://discord.com/channels/1/2")
        self.assertEqual(self.c.classify(1, sample(dc, 0, [[dc]])).category, WORK)


class Korki(unittest.TestCase):
    """Korki = wyłącznie trwające połączenie w Google Meet; wtedy nic innego się nie liczy."""

    def setUp(self):
        self.c = clf()
        self.meet = chrome("https://meet.google.com/abc-defg-hij")
        self.yt = chrome("https://youtube.com/watch?v=1")

    def k(self, s, idle=1):
        s["meet_call"] = True
        return self.c.classify(idle, s)

    def test_call_is_korki_whatever_is_on_screen(self):
        from classify import KORKI
        for s in (sample(self.meet, 0, [[self.meet]]),
                  sample(intellij(), 0, [[intellij()], [self.yt]], video=CHROME_VIDEO),   # YouTube obok
                  sample(self.yt, 0, [[self.yt]]),                                       # fokus na YouTube
                  sample(finder(), 0, [[finder()]])):
            v = self.k(s)
            self.assertEqual((v.category, v.label, v.reason), (KORKI, "Google Meet", "call"))

    def test_call_ignores_idle_and_lock(self):
        from classify import KORKI
        s = sample(self.meet, 0, [[self.meet]], locked=True)
        self.assertEqual(self.k(s, idle=90 * 60).category, KORKI)

    def test_meet_tab_without_call_is_just_a_website(self):
        v = self.c.classify(1, sample(self.meet, 0, [[self.meet]]))
        self.assertEqual((v.category, v.label), (SLACK, "Google Meet"))
        v = self.c.classify(1, sample(intellij(), 0, [[intellij()], [self.meet]]))
        self.assertEqual((v.category, v.side), (WORK, "Google Meet"))

    def test_canva_is_work_now(self):
        app = {"app": "Canva", "bundle": "com.canva.CanvaDesktop"}
        self.assertEqual(self.c.classify(1, sample(app, 0, [[app]])).category, WORK)
        web = chrome("https://www.canva.com/design/1/edit")
        self.assertEqual(self.c.classify(1, sample(web, 0, [[web]])).category, WORK)

    def test_korki_can_be_disabled(self):
        from classify import Classifier
        from helpers import rules
        r = rules()
        r["korki"] = {"meet_call": False}
        s = sample(self.meet, 0, [[self.meet]])
        s["meet_call"] = True
        self.assertEqual(Classifier(r).classify(1, s).category, SLACK)


class ReportFilesAreNotWork(unittest.TestCase):
    def test_own_report_is_not_work(self):
        c = clf()
        rep = chrome("file:///Users/jan/.worktracker/reports/2026-11-11.html")
        self.assertEqual(c.classify(1, sample(rep, 0, [[rep]])).category, SLACK)
        kurs = chrome("file:///Users/jan/Kurs/Lombok.html")
        self.assertEqual(c.classify(1, sample(kurs, 0, [[kurs]])).category, WORK)


class IdleAndVideo(unittest.TestCase):
    def setUp(self):
        self.c = clf()

    def test_intellij_idle_threshold_is_2_minutes(self):
        s = sample(intellij(), 0, [[intellij()], [chrome("https://allegro.pl/")]])
        self.assertEqual(self.c.classify(119, s).category, WORK)
        v = self.c.classify(121, s)
        self.assertEqual((v.category, v.reason), (AWAY, "idle"))

    def test_reading_material_on_other_screen_extends_threshold(self):
        # fokus w IntelliJ, czytam PDF obok bez ruszania myszą
        s = sample(intellij(), 0, [[intellij()], [preview(path=PDF_PATH)]])
        self.assertEqual(self.c.classify(240, s).category, WORK)

    def test_github_counts_as_reading(self):
        gh = chrome("https://github.com/spring-projects/spring-boot/pull/1")
        s = sample(gh, 0, [[gh]])
        self.assertEqual(self.c.classify(250, s).category, WORK)

    def test_youtube_video_without_mouse_is_slacking_not_away(self):
        yt = chrome("https://www.youtube.com/watch?v=abc")
        s = sample(yt, 0, [[yt]], video=CHROME_VIDEO)
        v = self.c.classify(1800, s)
        self.assertEqual((v.category, v.reason, v.label), (SLACK, "video_idle", "YouTube"))

    def test_video_on_second_screen_while_idle_in_intellij(self):
        yt = chrome("https://www.youtube.com/watch?v=abc")
        s = sample(intellij(), 0, [[intellij()], [yt]], video=CHROME_VIDEO)
        self.assertEqual(self.c.classify(900, s).category, SLACK)

    def test_idle_without_video_is_away(self):
        yt = chrome("https://www.youtube.com/watch?v=abc")
        s = sample(yt, 0, [[yt]])
        self.assertEqual(self.c.classify(200, s).category, AWAY)

    def test_video_from_work_tab_does_not_count(self):
        gh = chrome("https://github.com/x/y")
        s = sample(intellij(), 0, [[intellij()], [gh]], video=CHROME_VIDEO)
        v = self.c.classify(3, s)
        self.assertEqual(v.category, WORK)
        self.assertIsNone(v.side)

    def test_video_in_hidden_tab_does_not_count(self):
        # YouTube gra w schowanym oknie (np. muzyka), na ekranach tylko praca
        s = sample(intellij(), 0, [[intellij()], [chrome("https://claude.ai/chat/1")]], video=CHROME_VIDEO)
        self.assertEqual(self.c.classify(3, s).category, WORK)

    def test_webrtc_is_filtered_by_tracker_so_no_video(self):
        meet = chrome("https://meet.google.com/abc")
        s = sample(intellij(), 0, [[intellij()], [meet]], video=[])
        v = self.c.classify(3, s)
        self.assertEqual(v.category, WORK)
        self.assertEqual(v.side, "Google Meet")   # sama karta Meet bez połączenia to rozpraszacz

    def test_locked_screen_is_away_even_with_video(self):
        yt = chrome("https://www.youtube.com/watch?v=abc")
        s = sample(yt, 0, [[yt]], video=CHROME_VIDEO, locked=True)
        self.assertEqual(self.c.classify(0, s).reason, "locked")

    def test_loginwindow_is_away(self):
        s = sample({"app": "loginwindow", "bundle": "com.apple.loginwindow"}, 0, [[]])
        self.assertEqual(self.c.classify(0, s).category, AWAY)


class Rules(unittest.TestCase):
    def setUp(self):
        self.c = clf()

    def cat(self, view, idle=1):
        return self.c.classify(idle, sample(view, 0, [[view]])).category

    def test_work_sources(self):
        self.assertEqual(self.cat(intellij()), WORK)
        self.assertEqual(self.cat({"app": "IntelliJ IDEA CE", "bundle": "com.jetbrains.intellij.ce"}), WORK)
        self.assertEqual(self.cat(claude_app()), WORK)
        self.assertEqual(self.cat(chrome("https://claude.ai/new")), WORK)
        self.assertEqual(self.cat(chrome("https://github.com/")), WORK)
        self.assertEqual(self.cat(chrome("https://gist.github.com/abc")), WORK)
        self.assertEqual(self.cat(chrome("file:///Users/jan/Kurs/Debugger%20w%20IntelliJ%20IDEA.pdf")), WORK)
        self.assertEqual(self.cat({"app": "Terminal", "bundle": "com.apple.Terminal"}), WORK)
        self.assertEqual(self.cat({"app": "Notatki", "bundle": "com.apple.Notes"}), WORK)   # polski macOS
        self.assertEqual(self.cat({"app": "Notes", "bundle": "com.apple.Notes"}), WORK)
        self.assertEqual(self.cat({"app": "Code", "bundle": "com.microsoft.VSCode"}), WORK)   # VS Code
        self.assertEqual(self.cat({"app": "Microsoft Teams", "bundle": "com.microsoft.teams2"}), WORK)  # nowe Teams
        self.assertEqual(self.cat({"app": "Microsoft Teams classic", "bundle": "com.microsoft.teams"}), WORK)
        self.assertEqual(self.cat(chrome("https://teams.microsoft.com/v2/")), WORK)
        self.assertEqual(self.cat({"app": "Xcode", "bundle": "com.apple.dt.Xcode"}), SLACK)  # nie łapie Xcode

    def test_everything_else_is_slacking(self):
        self.assertEqual(self.cat(chrome("https://notgithub.com/")), SLACK)
        self.assertEqual(self.cat(chrome("https://www.instagram.com/")), SLACK)
        self.assertEqual(self.cat(chrome("chrome://newtab/")), SLACK)
        self.assertEqual(self.cat(chrome("file:///Users/jan/zdjecie.png")), SLACK)
        self.assertEqual(self.cat({"app": "Slack", "bundle": "com.tinyspeck.slackmacgap"}), SLACK)

    def test_chrome_title_does_not_matter_only_url(self):
        # karta z tytułem "Claude" na obcej stronie to nadal opierdalanie
        self.assertEqual(self.cat(chrome("https://example.com/", title="Claude")), SLACK)

    def test_chrome_without_url_is_slacking_with_hint(self):
        v = self.c.classify(1, sample(chrome_no_url(), 0, [[chrome_no_url()]]))
        self.assertEqual(v.category, SLACK)
        self.assertIn("brak URL", v.label)

    def test_preview_only_pdfs(self):
        self.assertEqual(self.cat(preview(path=PDF_PATH)), WORK)
        self.assertEqual(self.cat(preview(path="/Users/jan/Desktop/screen.png")), SLACK)
        self.assertEqual(self.cat(preview(path=PDF_PATH, app="Podgląd")), WORK)  # polski macOS
        # bez ścieżki: po tytule
        self.assertEqual(self.cat(preview(title="Debugger w IntelliJ IDEA.pdf – Strona 3 z 40")), WORK)
        self.assertEqual(self.cat(preview(title="wakacje.jpg")), SLACK)
        # ukryte rozszerzenia / brak uprawnień: zakładamy dokument do nauki
        self.assertEqual(self.cat(preview(title="Debugger w IntelliJ IDEA")), WORK)
        self.assertEqual(self.cat(preview()), WORK)

    def test_finder_alone_is_work(self):
        v = self.c.classify(1, sample(finder(), 0, [[finder()]], mouse=0))
        self.assertEqual((v.category, v.reason, v.label), (WORK, "neutral", "Finder"))

    def test_desktop_alone_is_work(self):
        s = sample(None, 0, [[]], mouse=0)
        s["front"] = {"screen": 0}  # brak aplikacji z fokusem
        v = self.c.classify(1, s)
        self.assertEqual((v.category, v.label), (WORK, "pulpit"))

    def test_finder_over_static_instagram_is_work_with_side(self):
        ig = chrome("https://www.instagram.com/explore/")
        v = self.c.classify(1, sample(finder(), 0, [[finder(0.5), ig]], mouse=0))
        self.assertEqual((v.category, v.label), (WORK, "Finder"))

    def test_finder_with_youtube_playing_is_slacking(self):
        yt = chrome("https://www.youtube.com/watch?v=abc")
        v = self.c.classify(1, sample(finder(), 0, [[finder()], [yt]], mouse=0, video=CHROME_VIDEO))
        self.assertEqual((v.category, v.reason), (SLACK, "video_side"))

    def test_finder_alone_is_slacking_when_neutral_is_not_work(self):
        from classify import Classifier
        from helpers import rules
        c = Classifier(dict(rules(), neutral_is_work=False))
        v = c.classify(1, sample(finder(), 0, [[finder()]], mouse=0))
        self.assertEqual((v.category, v.reason), (SLACK, "neutral"))
        ig = chrome("https://instagram.com/")
        v = c.classify(1, sample(finder(), 0, [[finder(0.5), ig]], mouse=0))
        self.assertEqual((v.category, v.reason), (SLACK, "cursor"))

    def test_desktop_focus_cursor_on_intellij_screen(self):
        s = sample(None, 1, [[intellij()], []], mouse=0)
        v = self.c.classify(1, s)
        self.assertEqual((v.category, v.reason), (WORK, "cursor"))

    def test_neutral_windows_skipped_on_cursor_screen(self):
        # na monitorze z kursorem okno Findera przykrywa PDF - liczy się PDF
        s = sample(finder(), 0, [[finder(0.5), preview(path=PDF_PATH)]], mouse=0)
        self.assertEqual(self.c.classify(1, s).category, WORK)

    def test_focus_decides_over_cursor(self):
        # pisze w Chrome na Instagramie, kursor na monitorze z IntelliJ
        ig = chrome("https://instagram.com/")
        s = sample(ig, 1, [[intellij()], [ig]], mouse=0)
        self.assertEqual(self.c.classify(1, s).category, SLACK)

    def test_small_window_is_not_on_top(self):
        # malutkie okno Instagrama nad IntelliJ na drugim ekranie nie jest "na wierzchu"
        s = sample(intellij(), 0, [[intellij()], [chrome("https://instagram.com/", frac=0.05), intellij()]])
        self.assertIsNone(self.c.classify(1, s).side)

    def test_rules_are_editable(self):
        from classify import Classifier
        from helpers import rules
        r = rules()
        r["work"]["domains"].append("stackoverflow.com")
        c = Classifier(r)
        so = chrome("https://stackoverflow.com/questions/1")
        self.assertEqual(c.classify(1, sample(so, 0, [[so]])).category, WORK)


if __name__ == "__main__":
    unittest.main()
