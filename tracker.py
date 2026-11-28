#!/usr/bin/env python3
"""
WorkTracker - co 5 sekund zapisuje surową próbkę tego, co dzieje się na ekranach Maca.

Próbka zawiera:
  - aplikację z fokusem (lsappinfo) i jej okno: monitor, tytuł, URL (Chrome) albo plik (Podgląd),
  - do 4 najwyższych okien na KAŻDYM monitorze (CGWindowList), z URL-ami kart Chrome
    i ścieżkami plików z Podglądu (JXA),
  - monitor z kursorem, sekundy od ostatniego ruchu myszą/klawiszem,
  - czy ekran jest zablokowany, które procesy trzymają blokadę wygaszania (wideo).

Nic nie jest klasyfikowane w momencie zapisu - robi to report.py, więc zmiana reguł
w rules.json działa też wstecz. Żadnych zrzutów ekranu, nic nie wychodzi z Maca.

  .venv/bin/python tracker.py        # praca w tle (tak uruchamia go launchd)
  .venv/bin/python tracker.py -v     # podgląd na żywo: co widzi i jak to klasyfikuje
"""
from __future__ import annotations

import ctypes
import fcntl
import json
import os
import plistlib
import re
import signal
import sqlite3
import subprocess
import sys
import time

INTERVAL = 5.0                 # co ile sekund próbka
MAX_GAP = 15.0                 # dłuższa przerwa = Mac spał; nie doliczamy jej
MAX_WINDOWS_PER_SCREEN = 4
MIN_WINDOW_FRACTION = 0.05     # mniejsze okna (dymki, palety) pomijamy
DATA_DIR = os.path.expanduser("~/.worktracker")
DB_PATH = os.path.join(DATA_DIR, "activity.db")
LOCK_PATH = os.path.join(DATA_DIR, "tracker.lock")

CHROME_BUNDLE = "com.google.Chrome"
PREVIEW_BUNDLE = "com.apple.Preview"

try:
    import objc
    import Quartz
except ImportError:  # pragma: no cover - Linux / brak pyobjc (testy i tak działają)
    objc = None
    Quartz = None


# =========================================================================== czyste funkcje
# (bez pyobjc - testowane w tests/test_tracker_parsers.py)

def screen_of_point(x: float, y: float, displays) -> int:
    for i, (dx, dy, dw, dh) in enumerate(displays):
        if dx <= x < dx + dw and dy <= y < dy + dh:
            return i
    best, best_d = 0, float("inf")
    for i, (dx, dy, dw, dh) in enumerate(displays):
        d = (dx + dw / 2 - x) ** 2 + (dy + dh / 2 - y) ** 2
        if d < best_d:
            best, best_d = i, d
    return best


_LSAPP_NAME = re.compile(r'^"(.+?)"\s+ASN:', re.M)
_LSAPP_PID = re.compile(r"\bpid\s*=\s*(\d+)")
_LSAPP_BUNDLE = re.compile(r'bundleID\s*=\s*"([^"]*)"')


def parse_lsappinfo(info: str) -> dict:
    name = _LSAPP_NAME.search(info)
    pid = _LSAPP_PID.search(info)
    bundle = _LSAPP_BUNDLE.search(info)
    return {
        "app": name.group(1) if name else "",
        "pid": int(pid.group(1)) if pid else 0,
        "bundle": bundle.group(1) if bundle else "",
    }


_ASSERT_LINE = re.compile(r"pid\s+\d+\((.*?)\):\s*\[.*?\]\s*(?:\S+\s+)?(\w+)\s+named:\s+\"([^\"]*)\"")


def parse_pmset_video(out: str) -> list[str]:
    """Procesy trzymające PreventUserIdleDisplaySleep (tak robi Chrome, gdy gra wideo).
    Rozmowy WebRTC (Meet itp.) pomijamy."""
    procs = set()
    for m in _ASSERT_LINE.finditer(out):
        proc, kind, name = m.groups()
        if kind != "PreventUserIdleDisplaySleep":
            continue
        if "webrtc" in name.lower() or "webrtc" in proc.lower():
            continue
        procs.add(proc)
    return sorted(procs)


def parse_pmset_call(out: str) -> list[str]:
    """Procesy z trwającą rozmową WebRTC (Meet, Messenger itp. w przeglądarce)."""
    procs = set()
    for m in _ASSERT_LINE.finditer(out):
        proc, kind, name = m.groups()
        # typ bywa różny (PreventUserIdle..., NoIdleSleepAssertion) - liczy się nazwa "WebRTC ..."
        if "webrtc" in name.lower() or "webrtc" in proc.lower():
            procs.add(proc)
    return sorted(procs)


def is_meet_call(call_procs: list[str], meet_tab_open: bool) -> bool:
    """Trwa połączenie w Google Meet: Chrome ma aktywną rozmowę WebRTC i otwartą kartę spotkania."""
    return meet_tab_open and any("chrome" in p.lower() for p in call_procs)


def match_by_bounds(cg_windows: list[dict], js_windows: list[dict], tol: float = 3.0) -> dict[int, dict]:
    """Łączy okna z CGWindowList (indeksy) z oknami z JXA po współrzędnych.
    Okna bez dopasowania dostają kolejne nieużyte okna JXA (obie listy są od najwyższego)."""
    result: dict[int, dict] = {}
    used: set[int] = set()
    for i, cw in enumerate(cg_windows):
        for j, jw in enumerate(js_windows):
            if j in used or jw.get("min"):
                continue
            if (abs(cw["x"] - jw.get("x", -1e9)) <= tol and abs(cw["y"] - jw.get("y", -1e9)) <= tol
                    and abs(cw["w"] - jw.get("w", -1e9)) <= tol and abs(cw["h"] - jw.get("h", -1e9)) <= tol):
                result[i] = jw
                used.add(j)
                break
    rest = [j for j, jw in enumerate(js_windows) if j not in used and not jw.get("min")]
    for i in range(len(cg_windows)):
        if i not in result and rest:
            result[i] = js_windows[rest.pop(0)]
    return result


def compact(d: dict) -> dict:
    """Bez pustych pól - mniejsza baza."""
    return {k: v for k, v in d.items() if not (v is None or v is False or (isinstance(v, (str, list, dict)) and not v))}


# =========================================================================== macOS

def get_displays() -> list[tuple[float, float, float, float]]:
    err, ids, count = Quartz.CGGetActiveDisplayList(16, None, None)
    rects = []
    for d in list(ids or [])[:count]:
        b = Quartz.CGDisplayBounds(d)
        rects.append((b.origin.x, b.origin.y, b.size.width, b.size.height))
    rects.sort(key=lambda r: (r[0], r[1]))
    return rects or [(0.0, 0.0, 1.0, 1.0)]


def mouse_point() -> tuple[float, float]:
    loc = Quartz.CGEventGetLocation(Quartz.CGEventCreate(None))
    return loc.x, loc.y


def idle_seconds() -> float:
    return float(Quartz.CGEventSourceSecondsSinceLastEventType(
        Quartz.kCGEventSourceStateHIDSystemState, Quartz.kCGAnyInputEventType))


def input_ages() -> dict:
    """Sekundy od ostatniego scrollowania i od ostatniego klawisza (osobno)."""
    src = Quartz.kCGEventSourceStateHIDSystemState
    return {
        "scroll": round(float(Quartz.CGEventSourceSecondsSinceLastEventType(src, Quartz.kCGEventScrollWheel)), 1),
        "key": round(float(Quartz.CGEventSourceSecondsSinceLastEventType(src, Quartz.kCGEventKeyDown)), 1),
    }


def window_at(x: float, y: float, windows: list[dict]) -> dict | None:
    """Najwyższe okno, nad którym stoi kursor."""
    for w in windows:
        if w["x"] <= x < w["x"] + w["w"] and w["y"] <= y < w["y"] + w["h"]:
            return w
    return None


def discord_running() -> bool:
    try:
        return subprocess.run(["pgrep", "-xq", "Discord"], timeout=2).returncode == 0
    except Exception:
        return False


def screen_locked() -> bool:
    try:
        d = Quartz.CGSessionCopyCurrentDictionary() or {}
        return bool(d.get("CGSSessionScreenIsLocked", 0)) or not bool(d.get("kCGSSessionOnConsoleKey", 1))
    except Exception:
        return False


_bundle_cache: dict[int, str] = {}
try:
    _libproc = ctypes.CDLL("/usr/lib/libproc.dylib")
except OSError:
    _libproc = None


def bundle_of_pid(pid: int) -> str:
    """Bundle ID procesu (z Info.plist jego .app). Bez run loopa, więc zawsze aktualne."""
    if pid in _bundle_cache:
        return _bundle_cache[pid]
    bundle = ""
    if _libproc is not None and pid > 0:
        buf = ctypes.create_string_buffer(4096)
        if _libproc.proc_pidpath(pid, buf, 4096) > 0:
            path = buf.value.decode("utf-8", "replace")
            k = path.find(".app/")
            if k > 0:
                try:
                    with open(path[:k + 4] + "/Contents/Info.plist", "rb") as f:
                        bundle = str(plistlib.load(f).get("CFBundleIdentifier", ""))
                except Exception:
                    pass
    if len(_bundle_cache) > 500:
        _bundle_cache.clear()
    _bundle_cache[pid] = bundle
    return bundle


def frontmost_app() -> dict:
    """Aplikacja z fokusem. lsappinfo - NSWorkspace bez run loopa zwraca stare dane."""
    try:
        asn = subprocess.run(["lsappinfo", "front"], capture_output=True, text=True, timeout=2).stdout.strip()
        if asn:
            info = subprocess.run(["lsappinfo", "info", asn], capture_output=True, text=True, timeout=2).stdout
            return parse_lsappinfo(info)
    except Exception:
        pass
    return {"app": "", "pid": 0, "bundle": ""}


def onscreen_windows(displays) -> list[dict]:
    """Zwykłe okna widoczne na ekranach, od najwyższego. Tytuły (kCGWindowName) tylko
    z uprawnieniem 'Nagrywanie ekranu' - bez niego zostaje nazwa aplikacji."""
    opts = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
    info = Quartz.CGWindowListCopyWindowInfo(opts, Quartz.kCGNullWindowID) or []
    out = []
    for w in info:
        if w.get("kCGWindowLayer", 0) != 0 or float(w.get("kCGWindowAlpha", 1.0)) < 0.1:
            continue
        b = w.get("kCGWindowBounds") or {}
        x, y = float(b.get("X", 0)), float(b.get("Y", 0))
        ww, hh = float(b.get("Width", 0)), float(b.get("Height", 0))
        if ww < 120 or hh < 80:
            continue
        scr = screen_of_point(x + ww / 2, y + hh / 2, displays)
        _, _, dw, dh = displays[scr]
        pid = int(w.get("kCGWindowOwnerPID") or 0)
        out.append({
            "app": str(w.get("kCGWindowOwnerName") or ""),
            "pid": pid,
            "bundle": bundle_of_pid(pid),
            "title": str(w.get("kCGWindowName") or ""),
            "x": x, "y": y, "w": ww, "h": hh,
            "screen": scr,
            "frac": round(min(1.0, ww * hh / max(dw * dh, 1.0)), 3),
        })
    return out


JXA = r"""
function run(argv) {
  const want = argv[0].split(",");
  const out = {};
  if (want.indexOf("chrome") >= 0) {
    try {
      const chrome = Application("Google Chrome");
      if (chrome.running()) {
        const list = [];
        const wins = chrome.windows();
        for (let i = 0; i < wins.length; i++) {
          try {
            const w = wins[i], b = w.bounds(), t = w.activeTab();
            list.push({x: b.x, y: b.y, w: b.width, h: b.height,
                       url: t.url() || "", title: t.title() || "", min: w.minimized()});
          } catch (e) {}
        }
        if (argv[0].indexOf("meet") >= 0) {   // tylko gdy Chrome ma rozmowę: szukamy karty spotkania Meet
          const code = /[a-z]{3}-[a-z]{4}-[a-z]{3}/;
          for (let i = 0; i < wins.length && !out.meet; i++) {
            let tabs = [];
            try { tabs = wins[i].tabs(); } catch (e) { out.meet_dbg = "tabs: " + e; }
            for (let k = 0; k < tabs.length; k++) {
              let u = "", ti = "";
              try { u = tabs[k].url() || ""; } catch (e) {}
              try { ti = tabs[k].title() || ""; } catch (e) {}
              if ((u.indexOf("meet.google.com/") >= 0 && code.test(u)) || (/^Meet\b/.test(ti) && code.test(ti))) {
                out.meet = true; break;
              }
            }
          }
        }
        out.chrome = list;
      }
    } catch (e) { out.chrome_err = String(e); }
  }
  if (want.indexOf("preview") >= 0) {
    try {
      const pv = Application("com.apple.Preview");
      if (pv.running()) {
        const list = [];
        const wins = pv.windows();
        for (let i = 0; i < wins.length; i++) {
          try {
            const w = wins[i], b = w.bounds();
            let path = "";
            try { path = w.document().path() || ""; } catch (e) {}
            list.push({x: b.x, y: b.y, w: b.width, h: b.height,
                       title: w.name() || "", path: path, min: w.miniaturized()});
          } catch (e) {}
        }
        out.preview = list;
      }
    } catch (e) { out.preview_err = String(e); }
  }
  return JSON.stringify(out);
}
"""


def query_jxa(chrome: bool, preview: bool, meet: bool = False) -> dict:
    """Jedno wywołanie osascript: aktywna karta każdego okna Chrome i pliki w Podglądzie.
    Pierwszy raz macOS zapyta o zgodę (Automatyzacja). Bez zgody - pole *_err."""
    want = ",".join(n for n, on in (("chrome", chrome or meet), ("preview", preview), ("meet", meet)) if on)
    if not want:
        return {}
    try:
        r = subprocess.run(["osascript", "-l", "JavaScript", "-e", JXA, want],
                           capture_output=True, text=True, timeout=4)
        out = r.stdout.strip()
        if not out:
            err = (r.stderr or "brak odpowiedzi").strip()[:200]
            return {f"{n}_err": err for n in want.split(",") if n != "meet"}
        return json.loads(out)
    except subprocess.TimeoutExpired:
        return {f"{n}_err": "timeout (czeka na zgodę w oknie macOS?)" for n in want.split(",") if n != "meet"}
    except Exception as e:
        return {f"{n}_err": str(e)[:200] for n in want.split(",") if n != "meet"}


def take_sample() -> tuple[float, str, dict]:
    displays = get_displays()
    windows = onscreen_windows(displays)
    front = frontmost_app()
    mx, my = mouse_point()

    is_chrome = lambda w: w["bundle"] == CHROME_BUNDLE or w["app"] == "Google Chrome"
    is_preview = lambda w: w["bundle"] == PREVIEW_BUNDLE
    front_is_chrome = front["bundle"] == CHROME_BUNDLE
    chrome_cg = [w for w in windows if is_chrome(w)]
    preview_cg = [w for w in windows if is_preview(w)]
    pm = _pmset()
    call_procs = parse_pmset_call(pm)
    chrome_call = any("chrome" in p.lower() for p in call_procs)
    js = query_jxa(chrome=bool(chrome_cg) or front_is_chrome, preview=bool(preview_cg), meet=chrome_call)

    # wzbogacenie okien o URL (Chrome) i ścieżkę pliku (Podgląd)
    for cg, key, flag in ((chrome_cg, "chrome", "browser"), (preview_cg, "preview", None)):
        matched = match_by_bounds(cg, js.get(key, []))
        for i, w in enumerate(cg):
            if flag:
                w[flag] = True
            jw = matched.get(i)
            if jw:
                w["url"] = jw.get("url", "")
                w["path"] = jw.get("path", "")
                w["title"] = jw.get("title") or w["title"]

    def view(w: dict, with_frac: bool = True) -> dict:
        v = {k: w.get(k, "") for k in ("app", "bundle", "title", "url", "path", "browser")}
        if with_frac:
            v["frac"] = w["frac"]
        return compact(v)

    screens: list[list[dict]] = [[] for _ in displays]
    for w in windows:
        lst = screens[w["screen"]]
        if len(lst) < MAX_WINDOWS_PER_SCREEN and w["frac"] >= MIN_WINDOW_FRACTION:
            lst.append(view(w))

    front_win = next((w for w in windows if w["pid"] == front["pid"]), None)
    if front_win:
        f = view(front_win, with_frac=False)
        f["app"] = front["app"] or f.get("app", "")
        f["screen"] = front_win["screen"]
    else:
        f = compact({"app": front["app"], "bundle": front["bundle"],
                     "browser": front_is_chrome})
        f["screen"] = screen_of_point(mx, my, displays)

    under = window_at(mx, my, windows)
    err = {k[:-4]: v for k, v in js.items() if k.endswith("_err")}
    idle = idle_seconds()
    data = compact({
        "locked": screen_locked(),
        "front": f,
        "mouse": screen_of_point(mx, my, displays),
        "screens": screens,
        "video": parse_pmset_video(pm),
        "meet_call": is_meet_call(call_procs, bool(js.get("meet"))),
        "discord_running": discord_running(),
        "input": input_ages(),
        "under": view(under, with_frac=False) if under else None,
        "err": err,
    })
    return idle, front["app"], data


def _pmset() -> str:
    try:
        return subprocess.run(["pmset", "-g", "assertions"], capture_output=True, text=True, timeout=2).stdout
    except Exception:
        return ""


# =========================================================================== baza

def open_db(path: str = DB_PATH) -> sqlite3.Connection:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    con = sqlite3.connect(path)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute(
        """CREATE TABLE IF NOT EXISTS samples (
               ts    REAL NOT NULL,   -- unix time próbki
               dur   REAL NOT NULL,   -- ile sekund próbka reprezentuje (max INTERVAL po przerwie)
               idle  REAL NOT NULL,   -- sekundy od ostatniego ruchu myszą/klawiszem
               app   TEXT,            -- aplikacja z fokusem (do szybkich zapytań)
               data  TEXT NOT NULL    -- pełna surowa próbka (JSON)
           )""")
    con.execute("CREATE INDEX IF NOT EXISTS samples_ts ON samples(ts)")
    return con


# =========================================================================== pętla

def _live_line(idle: float, app: str, data: dict, clf) -> str:
    f = data.get("front", {})
    where = f.get("url") or f.get("path") or f.get("title") or ""
    out = [f"{time.strftime('%H:%M:%S')} idle={idle:4.0f}s mysz=ekran{data.get('mouse', 0)}",
           f"fokus: ekran{f.get('screen', '?')} {app} {where}"[:120]]
    for i, ws in enumerate(data.get("screens", [])):
        top = clf.top(ws) if clf else (ws[0] if ws else None)
        out.append(f"   ekran{i}: {clf.label(top) if (clf and top) else (top or {}).get('app', '-')}")
    inp, under = data.get("input") or {}, data.get("under")
    if under:
        lbl = clf.label(under) if clf else under.get("app", "")
        out.append(f"   pod kursorem: {lbl}  (scroll {inp.get('scroll', '?')}s temu, klawisz {inp.get('key', '?')}s temu)")
    if data.get("video"):
        out.append(f"   wideo: {', '.join(data['video'])}")
    if data.get("locked"):
        out.append("   EKRAN ZABLOKOWANY")
    if clf:
        from classify import LABELS, REASONS
        v = clf.classify(idle, data)
        extra = f" | obok: {v.side}" if v.side else ""
        out.insert(1, f"=> {LABELS[v.category].upper()}  ({v.label}; {REASONS.get(v.reason, v.reason)}){extra}")
    return "\n".join(out)


HERE = os.path.dirname(os.path.abspath(__file__))
RULES_PATH = os.path.join(HERE, "rules.json")
if not os.path.exists(RULES_PATH):     # pierwszy start bez install.sh - weź przykład
    RULES_PATH = os.path.join(HERE, "rules.example.json")
STATE_PATH = os.path.join(DATA_DIR, "state.json")


def _load_rules_and_classifier():
    try:
        sys.path.insert(0, HERE)
        from classify import Classifier, load_rules
        rules = load_rules(RULES_PATH)
        return rules, Classifier(rules)
    except Exception as e:
        print(f"[uwaga] nie wczytano rules.json: {e}", file=sys.stderr)
        return {}, None


# =========================================================================== kopia na żywo

class Mirror:
    """Co `every_s` dopisuje nowe próbki do kopii bazy w `path` (domyślnie dane-live/ w folderze
    worktrackera). Kopia jest zwykłym plikiem SQLite bez WAL, więc da się ją skopiować w każdej
    chwili. Dopisuje tylko nowe wiersze (po rowid), więc kosztuje ułamek sekundy. Błąd kopii
    nigdy nie zatrzymuje trackera."""

    def __init__(self, path: str, every_s: float = 60.0):
        self.path = path
        self.every_s = every_s
        self.next_at = 0.0
        self.con = None
        self.last_err = 0.0

    def _open(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        con = sqlite3.connect(self.path)
        con.execute("PRAGMA journal_mode=DELETE")
        con.execute("CREATE TABLE IF NOT EXISTS samples (ts REAL NOT NULL, dur REAL NOT NULL, "
                    "idle REAL NOT NULL, app TEXT, data TEXT NOT NULL)")
        con.execute("CREATE INDEX IF NOT EXISTS samples_ts ON samples(ts)")
        return con

    def sync(self, src: sqlite3.Connection, now: float, force: bool = False) -> int:
        if not force and now < self.next_at:
            return 0
        self.next_at = now + self.every_s
        try:
            if self.con is None or not os.path.exists(self.path):
                if self.con is not None:
                    self.con.close()
                self.con = self._open()
            last = self.con.execute("SELECT COALESCE(MAX(rowid), 0) FROM samples").fetchone()[0]
            rows = src.execute("SELECT rowid, ts, dur, idle, app, data FROM samples WHERE rowid > ? "
                               "ORDER BY rowid", (last,)).fetchall()
            if rows:
                self.con.executemany("INSERT INTO samples (rowid, ts, dur, idle, app, data) "
                                     "VALUES (?, ?, ?, ?, ?, ?)", rows)
                self.con.commit()
            return len(rows)
        except Exception as e:
            if self.con is not None:
                try:
                    self.con.close()
                except Exception:
                    pass
            self.con = None
            if now - self.last_err > 600:
                self.last_err = now
                print(f"[uwaga] kopia do {self.path} nie wyszła: {e}\n"
                      f"        (jeśli to Biurko: Ustawienia systemowe > Prywatność i ochrona > "
                      f"Pliki i foldery > Python > Biurko)", file=sys.stderr, flush=True)
            return 0

    def close(self):
        if self.con is not None:
            self.con.close()
            self.con = None


def make_mirror(rules: dict):
    d = rules.get("mirror_dir", "dane-live")
    if not d:
        return None
    d = os.path.expanduser(d)
    if not os.path.isabs(d):
        d = os.path.join(HERE, d)
    return Mirror(os.path.join(d, "activity.db"), float(rules.get("mirror_minutes", 1)) * 60)


def _last_activity_before(con):
    def q(ts: float):
        row = con.execute("SELECT MAX(ts) FROM samples WHERE ts < ? AND idle < 60", (ts,)).fetchone()
        return row[0] if row else None
    return q


def main() -> None:
    if Quartz is None:
        sys.exit("Brak pyobjc. Uruchom ./install.sh (albo: pip install pyobjc-framework-Quartz pyobjc-framework-Cocoa)")
    verbose = "-v" in sys.argv

    os.makedirs(DATA_DIR, exist_ok=True)
    lock = open(LOCK_PATH, "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        writing = True
    except OSError:
        if not verbose:
            sys.exit("Tracker już działa (np. z autostartu). Podgląd: tracker.py -v")
        writing = False

    sys.path.insert(0, HERE)
    from notify import MorningReport, Nudger, nudge, nudge_verdict, read_snooze

    con = open_db() if writing else None
    rules, clf = _load_rules_and_classifier()
    try:
        rules_mtime = os.path.getmtime(RULES_PATH)
    except OSError:
        rules_mtime = 0

    def make_helpers(r: dict):
        nud = Nudger(after_s=float(r.get("nudge_after_minutes", 5)) * 60,
                     repeat_s=float(r.get("nudge_repeat_minutes", 5)) * 60,
                     blip_s=float(r.get("blip_seconds", 15)), max_gap=MAX_GAP, snooze=read_snooze)
        mor = MorningReport(STATE_PATH, int(r.get("day_start_hour", 4)))
        return nud, mor
    nudger, morning = make_helpers(rules)
    morning_checked_day = None
    mirror = make_mirror(rules) if writing else None

    print(f"WorkTracker działa. Dane: {DB_PATH}" if writing
          else "Tracker z autostartu już zapisuje dane - to tylko podgląd na żywo (bez zapisu).")
    print("Ctrl+C kończy.\n", flush=True)

    stop = {"now": False}
    signal.signal(signal.SIGTERM, lambda *_: stop.update(now=True))
    last = time.time()
    last_warn = 0.0
    try:
        while not stop["now"]:
            time.sleep(max(0.0, INTERVAL - (time.time() - last)))
            now = time.time()
            dur = now - last
            last = now
            if dur > MAX_GAP:           # Mac spał - przerwy nie doliczamy
                dur = INTERVAL
            try:
                with objc.autorelease_pool():
                    idle, app, data = take_sample()
            except Exception as e:      # pojedyncza nieudana próbka nie zabija trackera
                print(f"[błąd próbki] {e}", file=sys.stderr, flush=True)
                continue

            if con is not None:
                con.execute("INSERT INTO samples (ts, dur, idle, app, data) VALUES (?, ?, ?, ?, ?)",
                            (now, round(dur, 2), round(idle, 1), app,
                             json.dumps(data, ensure_ascii=False, separators=(",", ":"))))
                con.commit()
                if mirror is not None:
                    mirror.sync(con, now)

            # zmiana rules.json - wczytaj na nowo (bez restartu)
            try:
                m = os.path.getmtime(RULES_PATH)
                if m != rules_mtime:
                    rules_mtime = m
                    rules, clf = _load_rules_and_classifier()
                    nudger, morning = make_helpers(rules)
            except OSError:
                pass

            if writing and clf is not None:
                try:
                    # przypomnienie po X min ciągłego opierdalania
                    if rules.get("nudge_after_minutes", 5):
                        msg = nudger.update(now, dur, nudge_verdict(clf.classify(idle, data), data, rules))
                        if msg:
                            nudge(rules, msg, sys.executable, HERE)
                    # raport z wczoraj przy pierwszej aktywności nowego dnia
                    today = morning.logical_day(now)
                    if rules.get("morning_report", True) and morning_checked_day != today:
                        day = morning.check(now, idle, bool(data.get("locked")), _last_activity_before(con))
                        if idle <= 60 and not data.get("locked"):
                            morning_checked_day = today
                        if day is not None:
                            subprocess.Popen([sys.executable, os.path.join(HERE, "report.py"), day.isoformat(),
                                              "--notify"], cwd=HERE,
                                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except Exception as e:
                    print(f"[błąd przypomnień] {e}", file=sys.stderr, flush=True)

            if data.get("err") and now - last_warn > 300:
                last_warn = now
                for k, v in data["err"].items():
                    print(f"[UWAGA] Brak odczytu z {k}: {v}\n"
                          f"        Nadaj zgodę: Ustawienia systemowe > Prywatność i ochrona > Automatyzacja.\n"
                          f"        Do tego czasu karty Chrome bez URL liczą się jako opierdalanie.",
                          file=sys.stderr, flush=True)

            if verbose:
                print(_live_line(idle, app, data, clf) + "\n", flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        if mirror is not None and con is not None:
            mirror.sync(con, time.time(), force=True)
            mirror.close()
        if con is not None:
            con.close()
        print("\nZatrzymano.")


if __name__ == "__main__":
    main()
