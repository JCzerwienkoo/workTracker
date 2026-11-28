"""Parsery z tracker.py (działają bez pyobjc)."""
import unittest

import helpers  # noqa: F401  (ustawia sys.path)

from tracker import (compact, is_meet_call, match_by_bounds, parse_lsappinfo, parse_pmset_call,
                     parse_pmset_video, screen_of_point)

PMSET = """\
Assertion status system-wide:
   BackgroundTask                 0
   PreventUserIdleDisplaySleep    1
Listed by owning process:
   pid 812(Google Chrome Helper (Renderer)): [0x0001a2b300019c41] 00:03:12 PreventUserIdleDisplaySleep named: "Video Wake Lock"
   pid 812(Google Chrome Helper (Renderer)): [0x0001a2b300019c42] 00:03:12 PreventUserIdleSystemSleep named: "Video Wake Lock"
   pid 640(Google Chrome): [0x0001a2b300019c43] 00:10:00 PreventUserIdleDisplaySleep named: "WebRTC has active PeerConnections"
   pid 120(coreaudiod): [0x0001a2b300019c44] 00:00:10 PreventUserIdleSystemSleep named: "com.apple.audio.context.preventuseridlesleep"
   pid 999(IINA): [0x0001a2b300019c45] 00:01:00 PreventUserIdleDisplaySleep named: "IINA is playing video"
Kernel Assertions: 0x4=USB
"""

LSAPPINFO = '''"IntelliJ IDEA" ASN:0x0-0x2e02e:
    bundleID="com.jetbrains.intellij"
    bundle path="/Applications/IntelliJ IDEA.app"
    executable path="/Applications/IntelliJ IDEA.app/Contents/MacOS/idea"
    pid = 1234 type="Foreground" flavor=3 Version="2025.2" fileType="APPL" creator="????" Arch=ARM64
'''


class Parsers(unittest.TestCase):
    def test_pmset_video(self):
        self.assertEqual(parse_pmset_video(PMSET), ["Google Chrome Helper (Renderer)", "IINA"])

    def test_pmset_call(self):
        self.assertEqual(parse_pmset_call(PMSET), ["Google Chrome"])
        self.assertEqual(parse_pmset_call(PMSET.replace("WebRTC has active PeerConnections", "Video Wake Lock")), [])

    def test_pmset_call_real_macos_format(self):
        # dokładnie tak, jak pokazał pmset na Macu podczas rozmowy w Meet
        out = ('   pid 2606(Google Chrome): [0x0003acde00018f0d] 00:01:47 NoIdleSleepAssertion '
               'named: "WebRTC has active PeerConnections"\n')
        self.assertEqual(parse_pmset_call(out), ["Google Chrome"])
        self.assertEqual(parse_pmset_video(out), [])          # rozmowa to nie "wideo"

    def test_meet_call_needs_chrome_call_and_meet_tab(self):
        self.assertTrue(is_meet_call(["Google Chrome"], True))
        self.assertFalse(is_meet_call(["Google Chrome"], False))          # rozmowa, ale nie w Meet
        self.assertFalse(is_meet_call([], True))                         # karta Meet, ale bez rozmowy
        self.assertFalse(is_meet_call(["Discord Helper"], True))          # rozmowa w innej aplikacji

    def test_pmset_empty(self):
        self.assertEqual(parse_pmset_video(""), [])

    def test_lsappinfo(self):
        self.assertEqual(parse_lsappinfo(LSAPPINFO),
                         {"app": "IntelliJ IDEA", "pid": 1234, "bundle": "com.jetbrains.intellij"})

    def test_screen_of_point_two_monitors(self):
        displays = [(0, 0, 1728, 1117), (1728, -200, 2560, 1440)]
        self.assertEqual(screen_of_point(100, 100, displays), 0)
        self.assertEqual(screen_of_point(2000, 500, displays), 1)
        self.assertEqual(screen_of_point(5000, 500, displays), 1)  # poza ekranami -> najbliższy

    def test_match_chrome_windows_by_bounds(self):
        cg = [{"x": 1728, "y": 0, "w": 1280, "h": 900}, {"x": 0, "y": 25, "w": 1728, "h": 1092}]
        js = [{"x": 0, "y": 25, "w": 1728, "h": 1092, "url": "https://claude.ai/"},
              {"x": 1728, "y": 0, "w": 1280, "h": 900, "url": "https://youtube.com/"},
              {"x": 0, "y": 0, "w": 800, "h": 600, "url": "https://x.com/", "min": True}]
        m = match_by_bounds(cg, js)
        self.assertEqual(m[0]["url"], "https://youtube.com/")
        self.assertEqual(m[1]["url"], "https://claude.ai/")

    def test_match_fallback_by_order_skips_minimized(self):
        cg = [{"x": 0, "y": 0, "w": 100, "h": 100}]
        js = [{"x": 9, "y": 9, "w": 9, "h": 9, "url": "a", "min": True}, {"x": 5, "y": 5, "w": 5, "h": 5, "url": "b"}]
        self.assertEqual(match_by_bounds(cg, js)[0]["url"], "b")

    def test_compact(self):
        self.assertEqual(compact({"a": "", "b": 0, "c": False, "d": "x"}), {"b": 0, "d": "x"})


if __name__ == "__main__":
    unittest.main()
