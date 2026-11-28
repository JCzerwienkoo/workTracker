"""take_sample() na atrapach macOS: sprawdza, że tracker składa próbkę, którą classify rozumie.
(Prawdziwe API Quartz/lsappinfo/osascript/pmset są tu podmienione.)"""
import json
import types
import unittest
from unittest import mock

from helpers import clf

import tracker
from classify import SLACK, WORK

DISPLAYS = [(0, 0, 1728, 1117), (1728, 0, 2560, 1440)]
CG_WINDOWS = [  # od najwyższego
    {"kCGWindowLayer": 0, "kCGWindowOwnerName": "IntelliJ IDEA", "kCGWindowOwnerPID": 100, "kCGWindowName": "",
     "kCGWindowBounds": {"X": 0, "Y": 25, "Width": 1728, "Height": 1092}},
    {"kCGWindowLayer": 0, "kCGWindowOwnerName": "Google Chrome", "kCGWindowOwnerPID": 200, "kCGWindowName": "",
     "kCGWindowBounds": {"X": 1728, "Y": 0, "Width": 2560, "Height": 1415}},
    {"kCGWindowLayer": 25, "kCGWindowOwnerName": "Dock", "kCGWindowOwnerPID": 50,
     "kCGWindowBounds": {"X": 0, "Y": 0, "Width": 1728, "Height": 80}},
]
BUNDLES = {100: "com.jetbrains.intellij", 200: "com.google.Chrome", 50: "com.apple.dock"}
MOUSE = [500, 500]
LSAPP = '"IntelliJ IDEA" ASN:0x0-0x1:\n    bundleID="com.jetbrains.intellij"\n    pid = 100 type="Foreground"\n'


def fake_run(url, video, meet=False):
    def run(cmd, **kw):
        out = ""
        if cmd[:2] == ["lsappinfo", "front"]:
            out = "ASN:0x0-0x1:"
        elif cmd[:2] == ["lsappinfo", "info"]:
            out = LSAPP
        elif cmd[0] == "osascript":
            res = {"chrome": [{"x": 1728, "y": 0, "w": 2560, "h": 1415, "url": url, "title": "t", "min": False}]}
            if meet and "meet" in cmd[-1]:
                res["meet"] = True
            out = json.dumps(res)
        elif cmd[0] == "pmset":
            out = ("   pid 300(Google Chrome Helper (Renderer)): [0x1] 00:00:10 PreventUserIdleDisplaySleep "
                   'named: "Video Wake Lock"\n') if video else ""
            if meet:
                out += ('   pid 301(Google Chrome): [0x2] 00:20:00 PreventUserIdleDisplaySleep '
                        'named: "WebRTC has active PeerConnections"\n')
        return types.SimpleNamespace(stdout=out, stderr="", returncode=0)
    return run


def fake_quartz():
    q = types.SimpleNamespace(
        kCGWindowListOptionOnScreenOnly=1, kCGWindowListExcludeDesktopElements=16, kCGNullWindowID=0,
        kCGEventSourceStateHIDSystemState=1, kCGAnyInputEventType=0xFFFFFFFF,
        kCGEventScrollWheel=22, kCGEventKeyDown=10,
        CGWindowListCopyWindowInfo=lambda o, w: CG_WINDOWS,
        CGEventSourceSecondsSinceLastEventType=lambda s, t: {22: 1.0, 10: 50.0}.get(t, 1.0),
        CGEventCreate=lambda x: None,
        CGEventGetLocation=lambda e: types.SimpleNamespace(x=MOUSE[0], y=MOUSE[1]),
        CGSessionCopyCurrentDictionary=lambda: {"kCGSSessionOnConsoleKey": 1},
    )
    return q


class TrackerSmoke(unittest.TestCase):
    def sample(self, url, video=False, meet=False):
        with mock.patch.object(tracker, "Quartz", fake_quartz()), \
                mock.patch.object(tracker, "get_displays", lambda: DISPLAYS), \
                mock.patch.object(tracker, "bundle_of_pid", lambda pid: BUNDLES.get(pid, "")), \
                mock.patch.object(tracker.subprocess, "run", fake_run(url, video, meet)):
            return tracker.take_sample()

    def test_intellij_with_instagram_next_to_it(self):
        idle, app, data = self.sample("https://www.instagram.com/")
        self.assertEqual(app, "IntelliJ IDEA")
        self.assertEqual(data["front"]["screen"], 0)
        self.assertEqual(data["screens"][1][0]["url"], "https://www.instagram.com/")
        self.assertEqual(len(data["screens"][0]), 1)      # Dock (warstwa 25) pominięty
        json.dumps(data)                                  # da się zapisać
        v = clf().classify(idle, data)
        self.assertEqual((v.category, v.side), (WORK, "Instagram"))

    def test_scrolling_instagram_under_cursor_without_click(self):
        MOUSE[:] = [2500, 600]                          # kursor na drugim monitorze
        try:
            idle, _, data = self.sample("https://www.instagram.com/")
        finally:
            MOUSE[:] = [500, 500]
        self.assertEqual(data["under"]["url"], "https://www.instagram.com/")
        self.assertEqual(data["input"], {"scroll": 1.0, "key": 50.0})
        v = clf().classify(idle, data)
        self.assertEqual((v.category, v.reason), (SLACK, "scroll"))

    def test_meet_call_in_background_is_korki(self):
        from classify import KORKI
        idle, _, data = self.sample("https://www.instagram.com/", meet=True)   # Meet w innej karcie
        self.assertTrue(data["meet_call"])
        self.assertEqual(clf().classify(idle, data).category, KORKI)

    def test_intellij_with_youtube_playing(self):
        idle, _, data = self.sample("https://www.youtube.com/watch?v=1", video=True)
        self.assertEqual(data["video"], ["Google Chrome Helper (Renderer)"])
        self.assertEqual(clf().classify(idle, data).category, SLACK)


if __name__ == "__main__":
    unittest.main()
