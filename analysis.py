"""Z surowych próbek buduje ciągłą oś czasu dnia i liczy statystyki.

Gwarancja: każda sekunda między pierwszą a ostatnią aktywnością dnia należy do
DOKŁADNIE JEDNEGO przedziału (praca / opierdalanie / poza komputerem), więc

    praca + opierdalanie + poza komputerem == ostatnia_aktywność - pierwsza_aktywność

Zasady budowy osi:
  - próbka o czasie ts pokrywa odcinek (poprzednia próbka, ts], jeśli przerwa <= MAX_GAP;
  - po dłuższej przerwie (uśpienie Maca, wyłączony tracker) próbka pokrywa tylko
    ostatnie INTERVAL sekund, a sama przerwa to "poza komputerem (uśpienie)";
  - duplikaty i próbki z przeszłości (dwa trackery naraz) nie dokładają czasu;
  - karta Chrome bez URL (osascript nie zdążył odpowiedzieć) dziedziczy werdykt
    poprzedniej próbki, maksymalnie przez MISSING_URL_MAX_RUN sekund.
"""
from __future__ import annotations

import datetime as dt
import json
import sqlite3
from collections import Counter
from dataclasses import dataclass, replace

from classify import AWAY, CATEGORIES, SLACK, WORK, Classifier

INTERVAL = 5.0
MAX_GAP = 15.0
MISSING_URL_MAX_RUN = 60.0


@dataclass
class Span:
    start: float
    end: float
    category: str
    label: str
    reason: str
    side: str | None = None

    @property
    def dur(self) -> float:
        return self.end - self.start


def day_bounds(day: dt.date, start_hour: int) -> tuple[float, float]:
    start = dt.datetime.combine(day, dt.time(start_hour))
    return start.timestamp(), (start + dt.timedelta(days=1)).timestamp()


def build_timeline(samples, clf: Classifier, t0: float, t1: float, rules: dict | None = None,
                   interval: float = INTERVAL, max_gap: float = MAX_GAP) -> list[Span]:
    """samples: iterowalne (ts, dur, idle, data) posortowane po ts."""
    rules = rules or {}
    spans: list[Span] = []
    idles: list[float | None] = []
    prev = None
    for ts, dur, idle, data in samples:
        if prev is not None and ts <= prev:
            continue  # duplikat / drugi tracker
        if prev is not None and ts - prev <= max_gap:
            start = prev
        else:
            start = ts - min(dur or interval, interval)
            if prev is not None:
                start = max(start, prev)
                if start > prev:
                    spans.append(Span(prev, start, AWAY, "uśpienie / brak danych", "sleep"))
                    idles.append(None)
        v = clf.classify(idle, data)
        spans.append(Span(start, ts, v.category, v.label, v.reason, v.side))
        idles.append(idle)
        prev = ts

    _fill_missing_url(spans)

    if rules.get("idle_retroactive", True):
        _retroactive_idle(spans, idles)

    # przytnij do doby (od day_start_hour do day_start_hour)
    clipped = []
    for s in spans:
        a, b = max(s.start, t0), min(s.end, t1)
        if b > a:
            clipped.append(replace(s, start=a, end=b))

    # tylko od pierwszej do ostatniej aktywności
    active = [s for s in clipped if s.category != AWAY]
    if not active:
        return []
    first, last = active[0].start, active[-1].end
    return [s for s in clipped if s.start >= first and s.end <= last]


def _fill_missing_url(spans: list[Span], max_run: float = MISSING_URL_MAX_RUN) -> None:
    """Karta Chrome bez URL (timeout osascript) dziedziczy werdykt poprzedniej próbki.
    Tylko z pracy albo opierdalania (korki i poza komputerem zostają nietknięte) i tylko
    przez max_run sekund - dłuższy brak URL to prawdziwy problem z uprawnieniami."""
    run_start = None
    for k, s in enumerate(spans):
        if s.category != SLACK or "brak URL" not in s.label:
            run_start = None
            continue
        run_start = s.start if run_start is None else run_start
        p = spans[k - 1] if k else None
        if (p and p.category in (WORK, SLACK) and abs(p.end - s.start) < 1
                and s.end - run_start <= max_run):
            spans[k] = Span(s.start, s.end, p.category, p.label, p.reason, p.side)


def _retroactive_idle(spans: list[Span], idles: list[float | None]) -> None:
    """Gdy bezczynność przekroczyła próg, cały okres od ostatniego ruchu = poza komputerem."""
    for k, s in enumerate(spans):
        if s.reason != "idle":
            continue
        last_input = s.end - (idles[k] or 0)
        j = k - 1
        while j >= 0:
            p = spans[j]
            if p.reason == "sleep" or p.start < last_input - 0.5:
                break
            if p.category != AWAY and p.reason != "video_idle":
                spans[j] = Span(p.start, p.end, AWAY, "bezczynność", "idle")
            j -= 1


def merge(spans: list[Span]) -> list[dict]:
    """Scala sąsiednie przedziały tej samej kategorii (do osi czasu w HTML)."""
    out: list[dict] = []
    for s in spans:
        last = out[-1] if out else None
        if last and last["category"] == s.category and abs(last["end"] - s.start) < 1e-6:
            last["end"] = s.end
            last["labels"][s.label] += s.dur
            last["reasons"][s.reason] += s.dur
        else:
            out.append({"start": s.start, "end": s.end, "category": s.category,
                        "labels": Counter({s.label: s.dur}), "reasons": Counter({s.reason: s.dur})})
    return out


def runs(segments: list[dict], category: str, blip: float) -> list[tuple[float, float]]:
    """Ciągi danej kategorii; wtrącenia innych kategorii krótsze niż `blip` ich nie przerywają.
    Zwraca tylko ciągi trwające co najmniej `blip`."""
    result: list[tuple[float, float]] = []
    cur: list[float] | None = None
    pending_gap = 0.0
    for seg in segments:
        d = seg["end"] - seg["start"]
        if seg["category"] == category:
            if cur is not None and pending_gap < blip:
                cur[1] = seg["end"]
            else:
                if cur is not None:
                    result.append((cur[0], cur[1]))
                cur = [seg["start"], seg["end"]]
            pending_gap = 0.0
        elif cur is not None:
            pending_gap += d
            if pending_gap >= blip:
                result.append((cur[0], cur[1]))
                cur = None
                pending_gap = 0.0
    if cur is not None:
        result.append((cur[0], cur[1]))
    return [r for r in result if r[1] - r[0] >= blip]


def analyze(spans: list[Span], rules: dict, samples_meta: dict | None = None) -> dict:
    totals = Counter({c: 0.0 for c in CATEGORIES})
    by_label = {c: Counter() for c in CATEGORIES}
    reasons = Counter()
    side = Counter()
    for s in spans:
        totals[s.category] += s.dur
        by_label[s.category][s.label] += s.dur
        reasons[(s.category, s.reason)] += s.dur
        if s.category == WORK and s.side:
            side[s.side] += s.dur

    segments = merge(spans)
    blip = float(rules.get("blip_seconds", 15))
    min_block = float(rules.get("focus_block_min_minutes", 25)) * 60
    work_blocks = runs(segments, WORK, blip)
    slack_runs = runs(segments, SLACK, blip)
    longest = max(work_blocks, key=lambda b: b[1] - b[0], default=None)

    return {
        "spans": spans,
        "segments": segments,
        "totals": dict(totals),
        "by_label": by_label,
        "reasons": reasons,
        "side": side,
        "side_total": sum(side.values()),
        "work_blocks": work_blocks,
        "long_blocks": [b for b in work_blocks if b[1] - b[0] >= min_block],
        "longest": longest,
        "slack_entries": len(slack_runs),
        "first": spans[0].start if spans else None,
        "last": spans[-1].end if spans else None,
        "meta": samples_meta or {},
    }


# --------------------------------------------------------------------------- baza

def load_samples(con: sqlite3.Connection, t0: float, t1: float):
    rows = con.execute("SELECT ts, dur, idle, data FROM samples WHERE ts > ? AND ts <= ? ORDER BY ts",
                       (t0, t1 + MAX_GAP)).fetchall()
    out = []
    for ts, dur, idle, data in rows:
        try:
            out.append((ts, dur, idle, json.loads(data)))
        except json.JSONDecodeError:
            continue
    return out


def analyze_day(con, day: dt.date, clf: Classifier, rules: dict) -> dict:
    t0, t1 = day_bounds(day, int(rules.get("day_start_hour", 4)))
    return analyze(build_timeline(load_samples(con, t0, t1), clf, t0, t1, rules), rules)
