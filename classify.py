"""Klasyfikacja jednej próbki z trackera: praca / opierdalanie / poza komputerem.

Czysty Python (bez pyobjc), więc działa wszędzie i da się go testować na sztucznych
próbkach. Format próbki (to, co zapisuje tracker.py w kolumnie `data`):

    {
      "locked": false,                       # ekran zablokowany
      "front":  {"app", "bundle", "title", "url", "path", "screen"},   # okno z fokusem
      "mouse":  1,                           # indeks monitora z kursorem
      "screens": [[okno, okno, ...], ...],   # na każdy monitor okna od najwyższego
      "video":  ["Google Chrome Helper"],    # procesy z PreventUserIdleDisplaySleep
      "err":    {"chrome": "..."}            # opcjonalnie: czego nie udało się odczytać
    }
    okno = {"app", "bundle", "title", "url", "path", "frac"}  # frac = część ekranu

Zasady (w tej kolejności):
  0. Trwa połączenie w Google Meet -> korki. Nic innego się wtedy nie liczy.
  1. Ekran zablokowany albo bezczynność >= próg  ->  poza komputerem.
     Próg: idle_seconds_reading (5 min), gdy na wierzchu któregoś monitora jest materiał
     do czytania, inaczej idle_seconds (2 min). Wyjątek: gra wideo z nie-pracowej
     strony/aplikacji widocznej na ekranie -> opierdalanie.
  2. Decyduje okno z fokusem.
  3. Fokus na czymś neutralnym (Finder, pulpit) -> jeśli na monitorze z kursorem na wierzchu
     jest praca, liczy się to okno. W przeciwnym razie Finder/pulpit liczy się jako praca
     (neutral_is_work: true; false = dawne zachowanie, czyli opierdalanie lub okno pod kursorem).
  4. Decyzja = praca, ale widać grające wideo z nie-pracowego źródła -> opierdalanie.
  5. Decyzja = praca, ale przed chwilą scrollowałeś (bez pisania) nie-pracowe okno pod
     kursorem (np. Facebook na drugim monitorze, bez klikania w niego) -> opierdalanie.
     Statyczny rozpraszacz na innym monitorze nie zmienia kategorii, tylko trafia
     do licznika "rozpraszacz obok".
"""
from __future__ import annotations

import fnmatch
import json
import os
from dataclasses import dataclass
from urllib.parse import unquote, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_RULES = os.path.join(HERE, "rules.json")           # Twoje ustawienia (nie idą do gita)
EXAMPLE_RULES = os.path.join(HERE, "rules.example.json")   # przykład z repo


def rules_path() -> str:
    """rules.json, a gdy go jeszcze nie ma - rules.example.json."""
    return DEFAULT_RULES if os.path.exists(DEFAULT_RULES) else EXAMPLE_RULES

WORK, KORKI, SLACK, AWAY = "work", "korki", "slack", "away"
CATEGORIES = [WORK, KORKI, SLACK, AWAY]
LABELS = {WORK: "Praca", KORKI: "Korki", SLACK: "Opierdalanie", AWAY: "Poza komputerem"}

REASONS = {
    "focus": "okno z fokusem",
    "cursor": "okno pod kursorem (fokus na Finderze/pulpicie)",
    "neutral": "Finder/pulpit",
    "video_side": "wideo obok pracy",
    "video_idle": "wideo bez ruchu myszą",
    "scroll": "scrollowanie bez klikania",
    "call": "trwające połączenie w Google Meet",
    "idle": "bezczynność",
    "locked": "ekran zablokowany",
    "sleep": "uśpienie / brak danych",
}

LOCK_APPS = {"loginwindow", "screensaverengine", "com.apple.loginwindow", "com.apple.screensaver.engine"}


def load_rules(path: str | None = None) -> dict:
    with open(path or rules_path(), encoding="utf-8") as f:
        return json.load(f)


# --------------------------------------------------------------------------- dopasowania

def host_of(url: str) -> str:
    if not url or url.startswith("file:"):
        return ""
    try:
        h = (urlparse(url).hostname or "").lower()
    except ValueError:
        return ""
    return h[4:] if h.startswith("www.") else h


def file_path_of(url: str) -> str:
    """Ścieżka lokalnego pliku z adresu file://..., inaczej ''."""
    if not url or not url.lower().startswith("file:"):
        return ""
    return unquote(urlparse(url).path)


def domain_match(host: str, pattern: str) -> bool:
    p = pattern.lower().strip()
    return bool(host) and (host == p or host.endswith("." + p))


def _looks_like_bundle(p: str) -> bool:
    return "." in p and " " not in p


def app_match(view: dict, patterns: list[str]) -> bool:
    """Fragment nazwy aplikacji albo początek bundle ID (bez wielkości liter)."""
    name = (view.get("app") or "").lower()
    bundle = (view.get("bundle") or "").lower()
    for p in patterns:
        pl = p.lower()
        if not pl:
            continue
        if _looks_like_bundle(pl):
            if bundle and bundle.startswith(pl):
                return True
            if name == pl:
                return True
        elif pl in name:
            return True
    return False


def files_match(path: str, patterns: list[str]) -> bool:
    pl = path.lower()
    return any(fnmatch.fnmatch(pl, p.lower()) for p in patterns)


def _title_filename(title: str) -> str:
    """'Wykład.pdf – Strona 3 z 40' -> 'Wykład.pdf'."""
    for sep in (" – ", " — ", " - "):
        if sep in title:
            title = title.split(sep)[0]
    return title.strip()


def basename(path: str) -> str:
    return os.path.basename(path.rstrip("/")) or path


# --------------------------------------------------------------------------- wynik

@dataclass(frozen=True)
class Verdict:
    category: str           # work / slack / away
    label: str              # gdzie: domena, plik albo aplikacja
    reason: str             # klucz z REASONS
    side: str | None = None  # rozpraszacz widoczny obok pracy (tylko dla WORK)


class Classifier:
    def __init__(self, rules: dict):
        self.rules = rules
        w = rules.get("work", {})
        self.work_apps = list(w.get("apps", []))
        self.work_domains = list(w.get("domains", []))
        self.work_files = list(w.get("local_files", []))
        self.exclude_files = list(w.get("local_files_exclude", []))
        self.doc_rules = []
        for d in w.get("documents_in_apps", []):
            self.doc_rules.append(([d.get("app", "")] + list(d.get("also", [])), list(d.get("files", []))))
        r = rules.get("reading", {})
        self.read_apps = list(r.get("apps", []))
        self.read_domains = list(r.get("domains", []))
        self.read_files = list(r.get("local_files", []))
        self.neutral_apps = list(rules.get("neutral_apps", []))
        self.neutral_is_work = bool(rules.get("neutral_is_work", True))
        self.idle_default = float(rules.get("idle_seconds", 120))
        self.idle_reading = float(rules.get("idle_seconds_reading", 300))
        self.korki_enabled = bool(rules.get("korki", {}).get("meet_call", True))
        self.min_frac = float(rules.get("min_window_fraction", 0.15))
        self.scroll_window = float(rules.get("scroll_seconds", 10))
        bl = rules.get("browser_labels")
        self.browser_labels = [(d.lower(), n) for d, n in bl.items()] if isinstance(bl, dict) else None
        self.browser_other = str(rules.get("browser_other_label", "Chrome"))
        self._cache: dict = {}

    # ---- pojedyncze okno

    @staticmethod
    def _key(v: dict) -> tuple:
        return (v.get("app") or "", v.get("bundle") or "", v.get("title") or "", v.get("url") or "", v.get("path") or "")

    def _cached(self, kind: str, v: dict, fn) -> bool:
        k = (kind,) + self._key(v)
        if k not in self._cache:
            self._cache[k] = fn(v)
        return self._cache[k]

    def is_work(self, v: dict | None) -> bool:
        return bool(v) and self._cached("work", v, self._is_work)

    def _is_work(self, v: dict) -> bool:
        url = v.get("url") or ""
        if url:
            host = host_of(url)
            if host and any(domain_match(host, d) for d in self.work_domains):
                return True
            fp = file_path_of(url)
            if fp and files_match(fp, self.work_files) and not files_match(fp, self.exclude_files):
                return True
            return False  # karta przeglądarki: decyduje wyłącznie adres
        for apps, files in self.doc_rules:
            if app_match(v, apps):
                return self._doc_is_work(v, files)
        return app_match(v, self.work_apps)

    @staticmethod
    def _doc_is_work(v: dict, files: list[str]) -> bool:
        path = v.get("path") or ""
        if path:
            return files_match(path, files)
        name = _title_filename(v.get("title") or "")
        if name:
            if files_match(name, files):
                return True
            ext = os.path.splitext(name)[1]
            if 2 <= len(ext) <= 6 and ext[1:].isalnum():
                return False  # znane, inne rozszerzenie (np. .png)
        # brak ścieżki i rozszerzenia (brak uprawnień albo ukryte rozszerzenia) -
        # zakładamy, że to dokument do nauki
        return True

    def is_reading(self, v: dict | None) -> bool:
        if not v or not self.is_work(v):
            return False
        url = v.get("url") or ""
        if url:
            host = host_of(url)
            if host and any(domain_match(host, d) for d in self.read_domains):
                return True
            fp = file_path_of(url)
            return bool(fp) and files_match(fp, self.read_files)
        return app_match(v, self.read_apps)

    def is_neutral(self, v: dict | None) -> bool:
        return bool(v) and app_match(v, self.neutral_apps)

    def label(self, v: dict | None) -> str:
        """Czytelna etykieta do zestawień: nazwa strony, plik albo nazwa aplikacji.
        Gdy rules.json ma "browser_labels", z nazwy pokazywane są tylko wymienione tam strony,
        a wszystkie inne jako "browser_other_label" (np. "Chrome")."""
        if not v:
            return "?"
        app = v.get("app") or "?"
        url = v.get("url") or ""
        if url:
            fp = file_path_of(url)
            if fp:
                return f"plik: {basename(fp)}"
            h = host_of(url)
            if self.browser_labels is not None:
                best = max(((len(d), name) for d, name in self.browser_labels if domain_match(h, d)), default=None)
                return best[1] if best else self.browser_other
            if h:
                return h
            return f"{app}: {url.split('?')[0][:50]}"
        if v.get("path"):
            return f"{app}: {basename(v['path'])}"
        if v.get("browser"):
            return f"{app} (brak URL - sprawdź uprawnienia)"
        return app

    # ---- okna na monitorach

    def top(self, windows: list[dict] | None, skip_neutral: bool = False) -> dict | None:
        """Najwyższe okno zajmujące sensowną część monitora."""
        for w in windows or []:
            if float(w.get("frac", 1.0)) < self.min_frac:
                continue
            if skip_neutral and self.is_neutral(w):
                continue
            return w
        return None

    @staticmethod
    def plays_video(v: dict, procs: list[str]) -> bool:
        app = (v.get("app") or "").lower()
        bundle = (v.get("bundle") or "").lower()
        for p in procs:
            pl = p.lower()
            if app and pl.startswith(app):
                return True
            if bundle and pl.startswith(bundle):
                return True
        return False

    # ---- cała próbka

    def classify(self, idle: float, data: dict) -> Verdict:
        # 0. trwa połączenie w Google Meet = korki, niezależnie od wszystkiego innego
        if self.korki_enabled and data.get("meet_call"):
            return Verdict(KORKI, "Google Meet", "call")

        front = data.get("front") or {}
        front_id = {(front.get("app") or "").lower(), (front.get("bundle") or "").lower()}
        if data.get("locked") or front_id & LOCK_APPS:
            return Verdict(AWAY, "ekran zablokowany", "locked")

        screens = data.get("screens") or []
        tops = [self.top(ws) for ws in screens]
        visible = ([front] if front.get("app") else []) + [t for t in tops if t]

        limit = self.idle_reading if any(self.is_reading(v) for v in visible) else self.idle_default

        procs = data.get("video") or []
        video = None
        if procs:
            video = next((v for v in visible
                          if self.plays_video(v, procs) and not self.is_work(v) and not self.is_neutral(v)), None)

        # 1. bezczynność
        if idle >= limit:
            if video:
                return Verdict(SLACK, self.label(video), "video_idle")
            return Verdict(AWAY, "bezczynność", "idle")

        # 2./3. co decyduje
        subj_screen = front.get("screen")
        neutral_label = None
        if not front.get("app") or self.is_neutral(front):
            ms = data.get("mouse")
            cand = None
            if isinstance(ms, int) and 0 <= ms < len(screens):
                cand = self.top(screens[ms], skip_neutral=True)
            if self.neutral_is_work and (cand is None or not self.is_work(cand)):
                # Finder/pulpit w trakcie pracy: liczy się jako praca (reguły 4 i 5 dalej działają)
                subject, reason = None, "neutral"
                neutral_label = front.get("app") or "pulpit"
            elif cand is None:
                return Verdict(SLACK, front.get("app") or "pulpit", "neutral")
            else:
                subject, subj_screen, reason = cand, ms, "cursor"
        else:
            subject, reason = front, "focus"

        if subject is not None and not self.is_work(subject):
            return Verdict(SLACK, self.label(subject), reason)

        # 4. praca, ale obok leci wideo z nie-pracowego źródła
        if video:
            return Verdict(SLACK, self.label(video), "video_side")

        # 5. scrollowanie nie-pracowego okna pod kursorem bez klikania w nie
        inp, under = data.get("input") or {}, data.get("under")
        if (under and "scroll" in inp and "key" in inp
                and inp["scroll"] <= self.scroll_window and inp["key"] > self.scroll_window
                and not self.is_work(under) and not self.is_neutral(under)):
            return Verdict(SLACK, self.label(under), "scroll")

        side = None
        for i, t in enumerate(tops):
            if i != subj_screen and t and not self.is_work(t) and not self.is_neutral(t):
                side = self.label(t)
                break
        return Verdict(WORK, neutral_label or self.label(subject), reason, side)
