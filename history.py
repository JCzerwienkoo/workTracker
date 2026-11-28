"""Statystyki z całej historii (all-time).

Każdy dzień jest liczony tak samo jak w raporcie dziennym (analysis.analyze_day), a jego
podsumowanie trafia do pamięci podręcznej obok bazy (activity.db.days-cache.json).
Zakończone dni bierzemy z cache'u, więc rok danych liczy się w sekundę. Cache jest
unieważniany automatycznie, gdy zmienisz rules.json - reguły dalej działają wstecz.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import time
from collections import Counter

from analysis import MAX_GAP, analyze_day, day_bounds
from classify import CATEGORIES, KORKI, SLACK, WORK

CACHE_VERSION = 2   # zwiększ, gdy zmienia się sposób liczenia dnia
TOP_N = 50


def summarize(day: dt.date, a: dict) -> dict:
    """Podsumowanie dnia, które da się zapisać jako JSON."""
    return {
        "day": day.isoformat(),
        "totals": {c: a["totals"].get(c, 0.0) for c in CATEGORIES},
        "work_labels": dict(a["by_label"][WORK].most_common(TOP_N)),
        "korki_labels": dict(a["by_label"][KORKI].most_common(TOP_N)),
        "slack_labels": dict(a["by_label"][SLACK].most_common(TOP_N)),
        "side": dict(a["side"].most_common(TOP_N)),
        "side_total": a["side_total"],
        "long_blocks": len(a["long_blocks"]),
        "longest": list(a["longest"]) if a["longest"] else None,
        "slack_entries": a["slack_entries"],
        "first": a["first"],
        "last": a["last"],
    }


def _rules_key(rules: dict) -> str:
    raw = json.dumps(rules, sort_keys=True, ensure_ascii=False) + f"|v{CACHE_VERSION}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def _load_cache(path: str, key: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if data.get("key") == key:
            return data.get("days", {})
    except (OSError, ValueError):
        pass
    return {}


def _save_cache(path: str, key: str, days: dict) -> None:
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"key": key, "days": days}, f, ensure_ascii=False)
        os.replace(tmp, path)
    except OSError:
        pass  # brak cache'u to tylko wolniejszy raport


def collect(con, clf, rules: dict, cache_path: str | None, now: float | None = None) -> list[dict]:
    """Podsumowania wszystkich dni z aktywnością, od najstarszego."""
    first_ts, last_ts = con.execute("SELECT MIN(ts), MAX(ts) FROM samples").fetchone()
    if first_ts is None:
        return []
    now = time.time() if now is None else now
    start_hour = int(rules.get("day_start_hour", 4))
    to_day = lambda ts: (dt.datetime.fromtimestamp(ts) - dt.timedelta(hours=start_hour)).date()

    key = _rules_key(rules)
    cache = _load_cache(cache_path, key) if cache_path else {}
    out: list[dict] = []
    d, last = to_day(first_ts), to_day(last_ts)
    while d <= last:
        _, t1 = day_bounds(d, start_hour)
        finished = t1 + MAX_GAP < now
        s = cache.get(d.isoformat()) if finished else None
        if s is None:
            s = summarize(d, analyze_day(con, d, clf, rules))
            if finished:
                cache[d.isoformat()] = s
        if s["first"] is not None:
            out.append(s)
        d += dt.timedelta(days=1)
    if cache_path:
        _save_cache(cache_path, key, cache)
    return out


def _streaks(days: list[dict], min_work: float) -> tuple[int, int, str | None]:
    """(obecna seria, najdłuższa seria, koniec najdłuższej) - kolejne dni kalendarzowe z pracą >= min_work."""
    good = sorted(dt.date.fromisoformat(s["day"]) for s in days if s["totals"][WORK] >= min_work)
    best = cur = 0
    best_end = None
    prev = None
    for d in good:
        cur = cur + 1 if prev is not None and (d - prev).days == 1 else 1
        if cur > best:
            best, best_end = cur, d.isoformat()
        prev = d
    # obecna seria liczy się tylko, jeśli ostatni dobry dzień to ostatni dzień w danych albo dzień przed nim
    last_day = dt.date.fromisoformat(days[-1]["day"]) if days else None
    current = cur if (prev and last_day and (last_day - prev).days <= 1) else 0
    return current, best, best_end


def aggregate(days: list[dict], rules: dict) -> dict:
    totals = Counter({c: 0.0 for c in CATEGORIES})
    work_labels, slack_labels, side, korki_labels = Counter(), Counter(), Counter(), Counter()
    weeks: dict[str, Counter] = {}
    longest = None  # (dur, day, start, end)
    for s in days:
        totals.update(s["totals"])
        work_labels.update(s["work_labels"])
        korki_labels.update(s.get("korki_labels", {}))
        slack_labels.update(s["slack_labels"])
        side.update(s["side"])
        y, w, _ = dt.date.fromisoformat(s["day"]).isocalendar()
        wk = weeks.setdefault(f"{y}-W{w:02d}", Counter())
        wk.update(s["totals"])
        wk["days"] += 1
        if s["longest"]:
            a, b = s["longest"]
            if longest is None or b - a > longest[0]:
                longest = (b - a, s["day"], a, b)

    n = len(days)
    best = max(days, key=lambda s: s["totals"][WORK], default=None)
    min_streak = float(rules.get("streak_min_work_minutes", 60)) * 60
    cur_streak, best_streak, best_streak_end = _streaks(days, min_streak)
    return {
        "days": days,
        "n_days": n,
        "from": days[0]["day"] if days else None,
        "to": days[-1]["day"] if days else None,
        "totals": dict(totals),
        "avg": {c: (totals[c] / n if n else 0.0) for c in CATEGORIES},
        "work_labels": work_labels,
        "korki_labels": korki_labels,
        "slack_labels": slack_labels,
        "side": side,
        "side_total": sum(s["side_total"] for s in days),
        "long_blocks": sum(s["long_blocks"] for s in days),
        "slack_entries": sum(s["slack_entries"] for s in days),
        "best_day": best,
        "longest": longest,
        "weeks": weeks,
        "streak_current": cur_streak,
        "streak_best": best_streak,
        "streak_best_end": best_streak_end,
        "streak_min": min_streak,
    }
