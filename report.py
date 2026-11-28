#!/usr/bin/env python3
"""
Raport dzienny WorkTrackera. Tylko biblioteka standardowa - działa ze zwykłym python3.

  python3 report.py              # dziś
  python3 report.py wczoraj
  python3 report.py 2026-11-10
  python3 report.py --no-open    # nie otwieraj HTML w przeglądarce

Dzień liczony od day_start_hour (domyślnie 4:00) do 4:00 następnego dnia.
Podsumowanie w terminalu + plik HTML w ~/.worktracker/reports/RRRR-MM-DD.html.
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import os
import sqlite3
import subprocess
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from analysis import analyze_day, day_bounds  # noqa: E402
import history  # noqa: E402
from classify import AWAY, CATEGORIES, KORKI, LABELS, REASONS, SLACK, WORK, Classifier, load_rules  # noqa: E402

DATA_DIR = os.path.expanduser("~/.worktracker")
DB_PATH = os.path.join(DATA_DIR, "activity.db")
DAY_NAMES = ["pon", "wt", "śr", "czw", "pt", "sob", "nd"]


# --------------------------------------------------------------------------- dane

# --------------------------------------------------------------------------- formatowanie

def fmt_dur(sec: float) -> str:
    m = int(round(sec / 60))
    return f"{m} min" if m < 60 else f"{m // 60}h {m % 60:02d}min"


def fmt_time(ts: float) -> str:
    return dt.datetime.fromtimestamp(ts).strftime("%H:%M")


def away_reasons(a: dict) -> Counter:
    return Counter({REASONS[r]: v for (c, r), v in a["reasons"].items() if c == AWAY})


def print_summary(day: dt.date, a: dict, rules: dict) -> None:
    print(f"\n=== {day.isoformat()} ({DAY_NAMES[day.weekday()]}) ===")
    if a["first"] is None:
        print("Brak aktywności w tym dniu.\n")
        return
    t = a["totals"]
    span = a["last"] - a["first"]
    print(f"Przy komputerze: {fmt_time(a['first'])}–{fmt_time(a['last'])}\n")
    width = 30
    for c in CATEGORIES:
        share = t[c] / span if span else 0
        bar = "█" * int(round(share * width))
        print(f"  {LABELS[c] + ':':<18}{fmt_dur(t[c]):>11}  {share * 100:4.0f}%  {bar}")
    total = sum(t.values())
    ok = "✓" if abs(total - span) < 1 else "✗ NIE ZGADZA SIĘ"
    print(f"  {'Razem:':<18}{fmt_dur(total):>11}  = {fmt_time(a['first'])}–{fmt_time(a['last'])} {ok}")

    print()
    longest = "–"
    if a["longest"]:
        s, e = a["longest"]
        longest = f"{fmt_dur(e - s)} ({fmt_time(s)}–{fmt_time(e)})"
    for name, val in (("Najdłuższy nieprzerwany blok pracy", longest),
                      (f"Bloki pracy ≥ {rules.get('focus_block_min_minutes', 25)} min", len(a["long_blocks"])),
                      ("Wejścia w opierdalanie", a["slack_entries"]),
                      ("Rozpraszacz wisiał obok pracy", fmt_dur(a["side_total"]))):
        print(f"  {name + ':':<37}{val}")

    def top(title, counter, n=5):
        items = [(k, v) for k, v in counter.most_common(n) if v >= 30]
        print(f"\n  {title}")
        if not items:
            print("    –")
        for k, v in items:
            print(f"    {fmt_dur(v):>10}  {k}")

    top("Top 5 miejsc pracy:", a["by_label"][WORK])
    if a["totals"].get(KORKI):
        top("Korki:", a["by_label"][KORKI], 3)
    top("Top 5 rozpraszaczy (dopisz do rules.json, jeśli to praca):", a["by_label"][SLACK])
    if a["side"]:
        top("Co wisiało obok, gdy pracowałeś:", a["side"], 3)
    top("Poza komputerem:", away_reasons(a), 3)

    print()


# --------------------------------------------------------------------------- HTML

VAR = {WORK: "--c-work", KORKI: "--c-korki", SLACK: "--c-slack", AWAY: "--c-away"}


def _side_segments(spans) -> list[dict]:
    out: list[dict] = []
    for s in spans:
        if not s.side:
            continue
        last = out[-1] if out else None
        if last and abs(last["end"] - s.start) < 1e-6:
            last["end"] = s.end
            last["labels"][s.side] += s.dur
        else:
            out.append({"start": s.start, "end": s.end, "labels": Counter({s.side: s.dur})})
    return out


CSS = r"""
.viz-root {
  color-scheme: dark;
  --page:#0d0d0d; --surface:#1a1a19; --ink:#f0efec; --ink2:#c3c2b7; --muted:#898781;
  --grid:#2c2c2a; --axis:#383835; --ring:rgba(255,255,255,.10);
  --c-work:#3987e5; --c-korki:#199e70; --c-slack:#d95926; --c-away:#383835; --c-side:#c98500; --c-blk:#f0efec;
  --warn-bg:#2b2112;
  --h1:#104281; --h2:#1c5cab; --h3:#2a78d6; --h4:#6da7ec; --h5:#b7d3f6;
}
html { background:#0d0d0d; }
* { box-sizing:border-box; }
body { margin:0; }
.viz-root { background:var(--page); color:var(--ink); min-height:100vh;
  font:14px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif; padding:32px 24px 64px; }
.wrap { max-width:1080px; margin:0 auto; }
header { display:flex; justify-content:space-between; align-items:flex-start; gap:16px; }
h1 { font-size:22px; margin:0 0 2px; font-weight:650; }
h2 { font-size:15px; margin:0 0 14px; font-weight:600; }
h3 { font-size:13px; margin:0 0 10px; font-weight:600; color:var(--ink2); }
.sub { color:var(--ink2); margin:0 0 24px; }
.muted { color:var(--muted); margin:0; }
.hint { color:var(--muted); font-size:12px; margin:-6px 0 8px; }
button.unused { background:var(--surface); color:var(--ink2); border:0; box-shadow:0 0 0 1px var(--ring);
  border-radius:8px; padding:6px 10px; font:inherit; font-size:12px; cursor:pointer; }
.warn { background:var(--warn-bg); border-radius:10px; padding:10px 14px; margin-bottom:16px; color:var(--ink); }
.tiles { display:grid; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:12px; margin-bottom:16px; }
.tile, .card, .panel { background:var(--surface); border-radius:12px; box-shadow:0 0 0 1px var(--ring); }
.tile { padding:14px 16px; }
.tile .k { color:var(--ink2); font-size:12px; display:flex; align-items:center; gap:6px; }
.tile .k i { width:10px; height:10px; border-radius:3px; display:inline-block; }
.tile .v { white-space:nowrap; font-size:26px; font-weight:650; margin-top:4px; letter-spacing:-.01em; font-variant-numeric:tabular-nums; }
.tile .s { color:var(--muted); font-size:12px; }
.panel { padding:18px 20px 20px; margin-bottom:16px; }
.legend { display:flex; flex-wrap:wrap; gap:6px 18px; margin:0 0 14px; color:var(--ink2); font-size:12px; }
.lg { display:inline-flex; align-items:center; gap:6px; }
.lg i { width:10px; height:10px; border-radius:3px; display:inline-block; }
.lg b { color:var(--ink); font-weight:600; }
.rowlbl { font-size:11px; color:var(--muted); margin:8px 0 2px; }
.tl { position:relative; height:44px; border-radius:6px; overflow:hidden; }
.tl .seg { position:absolute; top:0; bottom:0; box-shadow:inset -1px 0 0 var(--surface); }
.tl .seg:hover, .part:hover, .mark:hover { filter:brightness(1.12); }
.marks { position:relative; height:8px; }
.mark { position:absolute; top:1px; height:6px; border-radius:3px; }
.mark.side { background:var(--c-side); }
.mark.blk { background:var(--c-blk); opacity:.8; }
.axis { position:relative; height:22px; border-top:1px solid var(--axis); margin-top:8px; }
.tick { position:absolute; top:0; height:5px; border-left:1px solid var(--axis); }
.tick span { position:absolute; top:6px; transform:translateX(-50%); color:var(--muted); font-size:11px;
  font-variant-numeric:tabular-nums; white-space:nowrap; }
.note { color:var(--muted); font-size:12px; margin:8px 0 0; }
.week { position:relative; height:200px; display:flex; gap:14px; padding-left:34px; border-bottom:1px solid var(--axis); }
.xrow { display:flex; gap:14px; padding-left:34px; }
.gl { position:absolute; left:34px; right:0; border-top:1px solid var(--grid); }
.gl span { position:absolute; left:-34px; top:-8px; font-size:11px; color:var(--muted); font-variant-numeric:tabular-nums; }
.col { flex:1; display:flex; flex-direction:column; position:relative; z-index:1; }
.stack { flex:1; display:flex; flex-direction:column; justify-content:flex-end; align-items:center; }
.part { width:min(46px,70%); border-top:2px solid var(--surface); }
.stack .part:first-child { border-radius:4px 4px 0 0; border-top:0; }
.xl { flex:1; text-align:center; font-size:11px; color:var(--muted); margin-top:6px; line-height:1.35; }
.xl b { color:var(--ink2); font-weight:600; }
.xl.today { color:var(--ink); font-weight:600; }
details { margin-top:14px; color:var(--ink2); font-size:12px; }
details table { border-collapse:collapse; margin-top:8px; font-variant-numeric:tabular-nums; }
details td, details th { padding:3px 14px 3px 0; text-align:left; }
.cards { display:grid; grid-template-columns:repeat(auto-fit,minmax(320px,1fr)); gap:12px; }
.card { padding:16px 18px; }
table.top { width:100%; border-collapse:collapse; table-layout:fixed; }
table.top td { padding:4px 0; vertical-align:middle; }
table.top .lbl { width:52%; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; padding-right:10px; }
table.top .bar div { height:6px; border-radius:3px; background:var(--axis); }
table.top .num { width:96px; text-align:right; color:var(--ink2); font-variant-numeric:tabular-nums; white-space:nowrap; }
.week.dense, .xrow.dense { gap:2px; }
.week.dense .part { width:100%; border-radius:0; }
.week.dense .stack .part:first-child { border-radius:2px 2px 0 0; }
.xrow.dense .xl { font-size:10px; white-space:nowrap; overflow:visible; }
.nav { font-size:12px; color:var(--ink2); text-decoration:none; margin-right:8px; }
.nav:hover { text-decoration:underline; }
table.weeks { border-collapse:collapse; font-variant-numeric:tabular-nums; width:100%; }
table.weeks td, table.weeks th { padding:4px 14px 4px 0; text-align:left; border-bottom:1px solid var(--grid); }
table.weeks th { color:var(--ink2); font-weight:600; font-size:12px; }
.heatwrap { display:flex; gap:6px; overflow-x:auto; padding-bottom:4px; }
.hdays { display:grid; grid-template-rows:repeat(7,11px); gap:3px; margin-top:18px; font-size:10px; color:var(--muted); line-height:11px; }
.hmonths { display:grid; gap:3px; height:15px; font-size:10px; color:var(--muted); white-space:nowrap; margin-bottom:3px; }
.heat { display:grid; grid-auto-flow:column; grid-template-rows:repeat(7,11px); grid-auto-columns:11px; gap:3px; }
.hc { display:block; width:11px; height:11px; border-radius:2px; }
.hlegend { display:flex; align-items:center; gap:3px; font-size:11px; color:var(--muted); margin-top:10px; }
.hlegend .hc { margin:0 1px; }
.hc.off { background:transparent; }
.hc.l0 { background:var(--grid); }
.hc.l1 { background:var(--h1); } .hc.l2 { background:var(--h2); } .hc.l3 { background:var(--h3); }
.hc.l4 { background:var(--h4); } .hc.l5 { background:var(--h5); }
.hc:not(.off):hover { outline:1px solid var(--ink2); }
#tip { position:fixed; pointer-events:none; background:var(--ink); color:var(--surface); font-size:12px;
  padding:6px 9px; border-radius:6px; opacity:0; transition:opacity .08s; max-width:380px; z-index:10; white-space:pre-line; }
"""

JS = r"""
(function () {
  var tip = document.getElementById('tip');
  document.addEventListener('mousemove', function (ev) {
    var el = ev.target.closest('[data-tip]');
    if (!el) { tip.style.opacity = 0; return; }
    tip.textContent = el.getAttribute('data-tip');
    var x = ev.clientX + 14, y = ev.clientY + 14;
    if (x + tip.offsetWidth > innerWidth - 8) x = ev.clientX - tip.offsetWidth - 14;
    if (y + tip.offsetHeight > innerHeight - 8) y = ev.clientY - tip.offsetHeight - 14;
    tip.style.left = x + 'px'; tip.style.top = y + 'px'; tip.style.opacity = 1;
  });
})();
"""


def top_table(title, counter, empty, n=10, hint=""):
    e = html.escape
    items = [(k, v) for k, v in counter.most_common(n) if v >= 30]
    hint_html = f'<p class="hint">{e(hint)}</p>' if hint and items else ""
    if not items:
        return f'<div class="card"><h3>{e(title)}</h3><p class="muted">{e(empty)}</p></div>'
    mx = items[0][1]
    rows = "".join(f'<tr><td class="lbl" title="{e(k)}">{e(k)}</td><td class="bar"><div style="width:{v / mx * 100:.1f}%">'
                   f'</div></td><td class="num">{fmt_dur(v)}</td></tr>' for k, v in items)
    return f'<div class="card"><h3>{e(title)}</h3>{hint_html}<table class="top">{rows}</table></div>'


WEEK_CATS = [WORK, KORKI, SLACK]   # "Ostatnie 7 dni": bez "poza komputerem"


def stack_chart(cols: list[dict], dense: bool = False, cats: list[str] | None = None) -> str:
    """Słupki skumulowane praca/opierdalanie/poza komputerem.
    cols: [{"x": html etykiety, "tip": prefiks tooltipa, "totals": {...}, "current": bool}]"""
    e = html.escape
    cats = cats or CATEGORIES
    max_v = max([sum(c["totals"].get(k, 0) for k in cats) for c in cols] + [3600])
    max_h = max(1, int(max_v / 3600 + 0.999))
    bars, xl = [], []
    for c in cols:
        parts = []
        for k in cats:
            v = c["totals"].get(k, 0)
            if v < 60:
                continue
            parts.append(f'<div class="part" style="height:{v / (max_h * 3600) * 100:.3f}%;'
                         f'background:var({VAR[k]})" data-tip="{e(c["tip"])} · {LABELS[k]}: {fmt_dur(v)}"></div>')
        cls = " today" if c.get("current") else ""
        bars.append(f'<div class="col{cls}"><div class="stack">{"".join(reversed(parts))}</div></div>')
        xl.append(f'<div class="xl{cls}">{c["x"]}</div>')
    gstep = max(1, max_h // 4)
    grid = "".join(f'<div class="gl" style="bottom:{i / max_h * 100:.3f}%"><span>{i}h</span></div>'
                   for i in range(0, max_h + 1, gstep))
    d = " dense" if dense else ""
    return f'<div class="week{d}">{grid}{"".join(bars)}</div><div class="xrow{d}">{"".join(xl)}</div>'


def render_html(day: dt.date, a: dict, week: list[tuple[dt.date, dict]], rules: dict) -> str:
    e = html.escape
    t = a["totals"]
    day_start = int(rules.get("day_start_hour", 4))
    t0, _ = day_bounds(day, day_start)

    if a["first"] is not None:
        h0 = dt.datetime.fromtimestamp(a["first"]).replace(minute=0, second=0, microsecond=0)
        h1 = dt.datetime.fromtimestamp(a["last"]).replace(minute=0, second=0, microsecond=0) + dt.timedelta(hours=1)
    else:
        h0 = dt.datetime.fromtimestamp(t0) + dt.timedelta(hours=4)
        h1 = h0 + dt.timedelta(hours=10)
    span0, span1 = h0.timestamp(), h1.timestamp()
    span = max(span1 - span0, 1)
    pos = lambda ts: (ts - span0) / span * 100

    # oś dnia
    seg_html = []
    for s in a["segments"]:
        left, width = pos(s["start"]), max(pos(s["end"]) - pos(s["start"]), 0.06)
        top3 = ", ".join(f"{k} ({fmt_dur(v)})" for k, v in s["labels"].most_common(3))
        why = ""
        if s["category"] != WORK:
            why = " · " + ", ".join(REASONS[r] for r, _ in s["reasons"].most_common(2))
        tip = (f"{fmt_time(s['start'])}–{fmt_time(s['end'])} · {LABELS[s['category']]} "
               f"{fmt_dur(s['end'] - s['start'])}{why}\n{top3}")
        seg_html.append(f'<div class="seg" style="left:{left:.3f}%;width:{width:.3f}%;'
                        f'background:var({VAR[s["category"]]})" data-tip="{e(tip)}"></div>')

    side_html = []
    for s in _side_segments(a["spans"]):
        left, width = pos(s["start"]), max(pos(s["end"]) - pos(s["start"]), 0.06)
        tip = (f"{fmt_time(s['start'])}–{fmt_time(s['end'])} · rozpraszacz obok pracy: "
               + ", ".join(k for k, _ in s["labels"].most_common(3)))
        side_html.append(f'<div class="mark side" style="left:{left:.3f}%;width:{width:.3f}%" data-tip="{e(tip)}"></div>')

    block_html = []
    for s, en in a["long_blocks"]:
        block_html.append(f'<div class="mark blk" style="left:{pos(s):.3f}%;width:{pos(en) - pos(s):.3f}%" '
                          f'data-tip="Blok pracy {fmt_time(s)}–{fmt_time(en)} · {fmt_dur(en - s)}"></div>')

    ticks = []
    step = 1 if span / 3600 <= 12 else 2
    h = h0
    while h <= h1:
        ticks.append(f'<div class="tick" style="left:{pos(h.timestamp()):.3f}%"><span>{h.strftime("%H:%M")}</span></div>')
        h += dt.timedelta(hours=step)

    # 7 dni
    cols, week_rows = [], []
    for d, w in week:
        work = w["totals"].get(WORK, 0)
        cols.append({"x": f'{DAY_NAMES[d.weekday()]} {d.strftime("%d.%m")}<br><b>{fmt_dur(work) if work else "–"}</b>',
                     "tip": d.strftime("%d.%m"), "totals": w["totals"], "current": d == day})
        week_rows.append(f"<tr><td>{d.strftime('%d.%m')} {DAY_NAMES[d.weekday()]}</td>"
                         + "".join(f"<td>{fmt_dur(w['totals'].get(c, 0))}</td>" for c in WEEK_CATS)
                         + f"<td>{fmt_dur(w['side_total'])}</td></tr>")

    longest = a["longest"]
    longest_txt = fmt_dur(longest[1] - longest[0]) if longest else "–"
    longest_sub = f"{fmt_time(longest[0])}–{fmt_time(longest[1])}" if longest else ""
    present = f"{fmt_time(a['first'])}–{fmt_time(a['last'])}" if a["first"] else "brak danych"
    span_total = (a["last"] - a["first"]) if a["first"] else 0
    pct = lambda c: f"{t[c] / span_total * 100:.0f}% dnia" if span_total else ""
    legend = "".join(f'<span class="lg"><i style="background:var({VAR[c]})"></i>{LABELS[c]} <b>{fmt_dur(t[c])}</b></span>'
                     for c in CATEGORIES)
    block_min = rules.get("focus_block_min_minutes", 25)

    return f"""<!DOCTYPE html>
<html lang="pl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Praca {day.isoformat()}</title>
<style>
{CSS}
</style></head>
<body><div class="viz-root"><div class="wrap">
<header><div>
<h1>Ile realnie pracowałeś</h1>
<p class="sub">{day.strftime('%d.%m.%Y')} ({DAY_NAMES[day.weekday()]}) · przy komputerze {present} · dzień liczony od {day_start}:00</p>
</div><div><a class="nav" href="wszystko.html">Cała historia →</a></div></header>
<div class="tiles">
  <div class="tile"><div class="k"><i style="background:var(--c-work)"></i>Praca</div><div class="v">{fmt_dur(t[WORK])}</div><div class="s">{pct(WORK)}</div></div>
  <div class="tile"><div class="k"><i style="background:var(--c-korki)"></i>Korki</div><div class="v">{fmt_dur(t[KORKI])}</div><div class="s">{pct(KORKI)}</div></div>
  <div class="tile"><div class="k"><i style="background:var(--c-slack)"></i>Opierdalanie</div><div class="v">{fmt_dur(t[SLACK])}</div><div class="s">{a['slack_entries']} wejść</div></div>
  <div class="tile"><div class="k"><i style="background:var(--c-away)"></i>Poza komputerem</div><div class="v">{fmt_dur(t[AWAY])}</div><div class="s">{pct(AWAY)}</div></div>
  <div class="tile"><div class="k">Najdłuższy blok pracy</div><div class="v">{longest_txt}</div><div class="s">{longest_sub}{' · ' if longest_sub else ''}{len(a['long_blocks'])} bloków ≥ {block_min} min</div></div>
  <div class="tile"><div class="k"><i style="background:var(--c-side)"></i>Rozpraszacz obok</div><div class="v">{fmt_dur(a['side_total'])}</div><div class="s">praca z czymś obok</div></div>
</div>

<div class="panel">
  <h2>Przebieg dnia</h2>
  <div class="legend">{legend}</div>
  <div class="tl">{''.join(seg_html)}</div>
  <div class="rowlbl">Rozpraszacz wisiał obok</div><div class="marks">{''.join(side_html)}</div>
  <div class="rowlbl">Bloki pracy ≥ {block_min} min</div><div class="marks">{''.join(block_html)}</div>
  <div class="axis">{''.join(ticks)}</div>
  <p class="note">Najedź na odcinek, żeby zobaczyć, co to było. Krótkie wtrącenia (&lt; {rules.get('blip_seconds', 15)} s) nie przerywają bloku pracy.</p>
</div>

<div class="panel">
  <h2>Ostatnie 7 dni</h2>
  <div class="legend">
    <span class="lg"><i style="background:var(--c-work)"></i>Praca</span>
    <span class="lg"><i style="background:var(--c-korki)"></i>Korki</span>
    <span class="lg"><i style="background:var(--c-slack)"></i>Opierdalanie</span>
  </div>
  {stack_chart(cols, cats=WEEK_CATS)}
  <details><summary>Tabela</summary><table>
    <tr><th>Dzień</th><th>Praca</th><th>Korki</th><th>Opierdalanie</th><th>Rozpraszacz obok</th></tr>
    {''.join(week_rows)}</table></details>
</div>

<h2>Gdzie poszedł czas</h2>
<div class="cards">
  {top_table('Praca', a['by_label'][WORK], 'Brak pracy w tym dniu.')}
  {top_table('Korki', a['by_label'][KORKI], 'Dziś bez korków.')}
  {top_table('Opierdalanie', a['by_label'][SLACK], 'Zero opierdalania.', hint='Jeśli coś tu to praca, dopisz to do rules.json - raport przeliczy się wstecz.')}
  {top_table('Rozpraszacz wisiał obok pracy', a['side'], 'Nic nie wisiało obok.')}
  {top_table('Poza komputerem', away_reasons(a), 'Ani minuty.')}
</div>
</div><div id="tip"></div></div>
<script>
{JS}
</script>
</body></html>"""


def _ddmm(iso: str) -> str:
    d = dt.date.fromisoformat(iso)
    return f"{d.strftime('%d.%m.%Y')} ({DAY_NAMES[d.weekday()]})"


def fmt_hours(sec: float) -> str:
    """3600 -> '1h', 5400 -> '1h 30min'."""
    m = int(round(sec / 60))
    return f"{m // 60}h" if m >= 60 and m % 60 == 0 else fmt_dur(sec)


def fmt_big(sec: float) -> str:
    """Do kafelków: od 100 h same godziny, żeby się mieściło."""
    return f"{int(round(sec / 3600))}h" if sec >= 100 * 3600 else fmt_dur(sec)


def print_all(h: dict, rules: dict) -> None:
    if not h["n_days"]:
        print("\nBrak danych. Najpierw niech tracker trochę popracuje.\n")
        return
    t, n = h["totals"], h["n_days"]
    print(f"\n=== Cała historia: {h['from']} – {h['to']}  ({dni(n)} z aktywnością) ===\n")
    span = sum(t.values())
    for c in CATEGORIES:
        share = t[c] / span if span else 0
        print(f"  {LABELS[c] + ':':<18}{fmt_dur(t[c]):>12}  {share * 100:4.0f}%  "
              f"śr. {fmt_dur(h['avg'][c])}/dzień")
    print()
    rows = []
    if h["best_day"]:
        b = h["best_day"]
        rows.append(("Najlepszy dzień", f"{_ddmm(b['day'])}: {fmt_dur(b['totals'][WORK])} pracy"))
    if h["longest"]:
        dur, day, a, b = h["longest"]
        rows.append(("Najdłuższy blok pracy w historii", f"{fmt_dur(dur)} – {_ddmm(day)}, {fmt_time(a)}–{fmt_time(b)}"))
    blk = rules.get("focus_block_min_minutes", 25)
    rows += [
        (f"Bloki pracy ≥ {blk} min", f"{h['long_blocks']}  (śr. {h['long_blocks'] / n:.1f}/dzień)"),
        ("Wejścia w opierdalanie", f"{h['slack_entries']}  (śr. {h['slack_entries'] / n:.1f}/dzień)"),
        ("Rozpraszacz wisiał obok pracy", fmt_dur(h["side_total"])),
        (f"Seria dni z ≥ {fmt_hours(h['streak_min'])} pracy",
         f"obecna {h['streak_current']}, rekord {h['streak_best']}"
         + (f" (do {h['streak_best_end']})" if h["streak_best_end"] else "")),
    ]
    for name, val in rows:
        print(f"  {name + ':':<37}{val}")

    def top(title, counter, n=10):
        items = [(k, v) for k, v in counter.most_common(n) if v >= 60]
        print(f"\n  {title}")
        for k, v in items or [("–", 0)]:
            print(f"    {fmt_dur(v) if v else '':>10}  {k}")

    top("Top 10 miejsc pracy:", h["work_labels"])
    if h["totals"].get(KORKI):
        top("Korki:", h["korki_labels"], 5)
    top("Top 10 rozpraszaczy:", h["slack_labels"])
    if h["side"]:
        top("Co najczęściej wisiało obok:", h["side"], 5)

    print("\n  Ostatnie tygodnie:          praca      korki   opierdalanie   dni")
    for wk, c in list(h["weeks"].items())[-8:]:
        print(f"    {wk:<22}{fmt_dur(c[WORK]):>10}{fmt_dur(c[KORKI]):>11}{fmt_dur(c[SLACK]):>15}{int(c['days']):>6}")
    print()


HEAT_LEVELS = [(0, "brak pracy"), (1, "do 1h"), (2, "1–2h"), (4, "2–4h"), (6, "4–6h"), (99, "6h i więcej")]


def heat_level(work_s: float) -> int:
    h = work_s / 3600
    if work_s < 60:
        return 0
    for i, (top, _) in enumerate(HEAT_LEVELS[1:], start=1):
        if h < top:
            return i
    return 5


def heatmap_html(h: dict) -> str:
    """Kalendarz jak na GitHubie: kolumny = tygodnie (od poniedziałku), wiersze = dni tygodnia."""
    e = html.escape
    if not h["days"]:
        return '<p class="muted">Brak danych.</p>'
    work = {s["day"]: s["totals"][WORK] for s in h["days"]}
    last = dt.date.fromisoformat(h["to"])
    first = dt.date.fromisoformat(h["from"])
    end = last + dt.timedelta(days=6 - last.weekday())            # niedziela ostatniego tygodnia
    start = first - dt.timedelta(days=first.weekday())             # poniedziałek pierwszego tygodnia
    start = max(start, end - dt.timedelta(weeks=53) + dt.timedelta(days=1))
    cells, months = [], []
    d, col = start, 0
    prev_month = None
    while d <= end:
        if d.weekday() == 0:
            col += 1
            if d.month != prev_month:
                months.append(f'<span style="grid-column:{col}">{MONTHS[d.month - 1]}</span>')
                prev_month = d.month
        if d > last:
            cells.append('<i class="hc off"></i>')
        else:
            w = work.get(d.isoformat(), 0.0)
            lvl = heat_level(w)
            tip = f"{_ddmm(d.isoformat())}: {fmt_dur(w) + ' pracy' if w >= 60 else 'brak pracy'}"
            cells.append(f'<i class="hc l{lvl}" data-tip="{e(tip)}"></i>')
        d += dt.timedelta(days=1)
    legend = "".join(f'<i class="hc l{i}" data-tip="{e(lbl)}"></i>' for i, (_, lbl) in enumerate(HEAT_LEVELS))
    return (f'<div class="heatwrap"><div class="hdays"><span>pon</span><span></span><span>śr</span><span></span>'
            f'<span>pt</span><span></span><span>nd</span></div><div>'
            f'<div class="hmonths" style="grid-template-columns:repeat({col},14px)">{"".join(months)}</div>'
            f'<div class="heat">{"".join(cells)}</div></div></div>'
            f'<div class="hlegend">mniej {legend} więcej</div>')


MONTHS = ["sty", "lut", "mar", "kwi", "maj", "cze", "lip", "sie", "wrz", "paź", "lis", "gru"]


def dni(n: int) -> str:
    return f"{n} dzień" if n == 1 else f"{n} dni"


def render_all_html(h: dict, rules: dict, back_day: dt.date | None = None) -> str:
    back_day = back_day or (dt.date.fromisoformat(h["to"]) if h["to"] else dt.date.today())
    back_href = f"{back_day.isoformat()}.html"
    back_label = f"{DAY_NAMES[back_day.weekday()]} {back_day.strftime('%d.%m')}"
    e = html.escape
    t, n = h["totals"], max(h["n_days"], 1)
    days = h["days"]
    # wykres: dni (do 92), dalej tygodnie
    by_day = {s["day"]: s for s in days}
    cal = []
    if days:
        d, end = dt.date.fromisoformat(h["from"]), dt.date.fromisoformat(h["to"])
        while d <= end:
            cal.append(d.isoformat())
            d += dt.timedelta(days=1)
    if len(cal) <= 92:
        step = max(1, len(cal) // 14)
        cols = [{"x": (dt.date.fromisoformat(k).strftime("%d.%m") if i % step == 0 or i == len(cal) - 1 else ""),
                 "tip": _ddmm(k), "totals": by_day[k]["totals"] if k in by_day else {}}
                for i, k in enumerate(cal)]
        chart_title = "Dzień po dniu"
    else:
        wk = list(h["weeks"].items())
        step = max(1, len(wk) // 14)
        cols = [{"x": (k if i % step == 0 else ""), "tip": f"Tydzień {k}", "totals": c} for i, (k, c) in enumerate(wk)]
        chart_title = "Tydzień po tygodniu"
    dense = len(cols) > 14

    week_rows = "".join(
        f"<tr><td>{e(k)}</td><td>{int(c['days'])}</td><td>{fmt_dur(c[WORK])}</td><td>{fmt_dur(c[KORKI])}</td>"
        f"<td>{fmt_dur(c[SLACK])}</td><td>{fmt_dur(c[AWAY])}</td><td>{fmt_dur(c[WORK] / max(c['days'], 1))}</td></tr>"
        for k, c in reversed(list(h["weeks"].items())))

    best = h["best_day"]
    best_v = fmt_dur(best["totals"][WORK]) if best else "–"
    best_s = _ddmm(best["day"]) if best else ""
    lg = h["longest"]
    lg_v = fmt_dur(lg[0]) if lg else "–"
    lg_s = f"{_ddmm(lg[1])}, {fmt_time(lg[2])}–{fmt_time(lg[3])}" if lg else ""
    blk = rules.get("focus_block_min_minutes", 25)
    legend = "".join(f'<span class="lg"><i style="background:var({VAR[c]})"></i>{LABELS[c]} <b>{fmt_dur(t[c])}</b></span>'
                     for c in CATEGORIES)
    period = f"{_ddmm(h['from'])} – {_ddmm(h['to'])}" if h["from"] else "brak danych"

    return f"""<!DOCTYPE html>
<html lang="pl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Praca - cała historia</title>
<style>
{CSS}
</style></head>
<body><div class="viz-root"><div class="wrap">
<header><div>
<h1>Cała historia</h1>
<p class="sub">{period} · {dni(h['n_days'])} z aktywnością</p>
</div><div><a class="nav" href="{back_href}">← Raport z {back_label}</a></div></header>

<div class="tiles">
  <div class="tile"><div class="k"><i style="background:var(--c-work)"></i>Praca łącznie</div><div class="v">{fmt_big(t[WORK])}</div><div class="s">śr. {fmt_dur(h['avg'][WORK])} na dzień</div></div>
  <div class="tile"><div class="k"><i style="background:var(--c-korki)"></i>Korki łącznie</div><div class="v">{fmt_big(t[KORKI])}</div><div class="s">śr. {fmt_dur(h['avg'][KORKI])} na dzień</div></div>
  <div class="tile"><div class="k"><i style="background:var(--c-slack)"></i>Opierdalanie łącznie</div><div class="v">{fmt_big(t[SLACK])}</div><div class="s">śr. {fmt_dur(h['avg'][SLACK])} · {h['slack_entries'] / n:.1f} wejść na dzień</div></div>
  <div class="tile"><div class="k">Najlepszy dzień</div><div class="v">{best_v}</div><div class="s">{best_s}</div></div>
  <div class="tile"><div class="k">Najdłuższy blok pracy</div><div class="v">{lg_v}</div><div class="s">{lg_s}</div></div>
  <div class="tile"><div class="k">Seria dni z ≥ {fmt_hours(h['streak_min'])} pracy</div><div class="v">{h['streak_current']}</div><div class="s">rekord: {dni(h['streak_best'])}</div></div>
  <div class="tile"><div class="k">Bloki pracy ≥ {blk} min</div><div class="v">{h['long_blocks']}</div><div class="s">śr. {h['long_blocks'] / n:.1f} na dzień</div></div>
</div>

<div class="panel">
  <h2>Kalendarz pracy</h2>
  {heatmap_html(h)}
</div>

<div class="panel">
  <h2>{chart_title}</h2>
  <div class="legend">{legend}</div>
  {stack_chart(cols, dense=dense)}
</div>

<div class="panel">
  <h2>Tygodnie</h2>
  <table class="weeks"><tr><th>Tydzień</th><th>Dni</th><th>Praca</th><th>Korki</th><th>Opierdalanie</th><th>Poza komputerem</th><th>Praca śr./dzień</th></tr>
  {week_rows}</table>
</div>

<h2>Gdzie poszedł czas (od początku)</h2>
<div class="cards">
  {top_table('Praca', h['work_labels'], 'Brak pracy.', n=15)}
  {top_table('Korki', h['korki_labels'], 'Brak korków.')}
  {top_table('Opierdalanie', h['slack_labels'], 'Zero opierdalania.', n=15, hint='Jeśli coś tu to praca, dopisz to do rules.json - historia przeliczy się wstecz.')}
  {top_table('Rozpraszacz wisiał obok pracy', h['side'], 'Nic nie wisiało obok.')}
</div>
</div><div id="tip"></div></div>
<script>
{JS}
</script>
</body></html>"""


# --------------------------------------------------------------------------- main

def parse_day(s: str | None, day_start: int) -> dt.date:
    today = (dt.datetime.now() - dt.timedelta(hours=day_start)).date()
    if not s or s.lower() in ("dzis", "dziś", "today"):
        return today
    if s.lower() in ("wczoraj", "yesterday"):
        return today - dt.timedelta(days=1)
    return dt.date.fromisoformat(s)


def _write_and_open(path: str, content: str, open_it: bool) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    print(f"Raport HTML: {path}")
    if open_it and sys.platform == "darwin":
        subprocess.run(["open", path])


ALL_WORDS = ("wszystko", "all", "historia")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="Raport WorkTrackera")
    ap.add_argument("day", nargs="?", help="dziś / wczoraj / RRRR-MM-DD / wszystko")
    ap.add_argument("--all", action="store_true", help="statystyki z całej historii")
    ap.add_argument("--db", default=DB_PATH)
    ap.add_argument("--rules", default=None)
    ap.add_argument("--out", default=None, help="ścieżka pliku HTML")
    ap.add_argument("--no-open", action="store_true", help="nie otwieraj HTML")
    ap.add_argument("--notify", action="store_true", help="podsumowanie dnia także jako powiadomienie macOS")
    args = ap.parse_args(argv)

    rules = load_rules(args.rules)
    day_start = int(rules.get("day_start_hour", 4))
    all_mode = args.all or (args.day or "").lower() in ALL_WORDS
    day = None
    if not all_mode:
        try:
            day = parse_day(args.day, day_start)
        except ValueError:
            sys.exit("Podaj dzień jako: dziś, wczoraj, RRRR-MM-DD albo wszystko")
    if not os.path.exists(args.db):
        sys.exit(f"Brak bazy {args.db}. Najpierw uruchom tracker.py.")

    con = sqlite3.connect(args.db)
    clf = Classifier(rules)
    cache = args.db + ".days-cache.json"
    if all_mode:
        out = args.out or os.path.join(DATA_DIR, "reports", "wszystko.html")
    else:
        out = args.out or os.path.join(DATA_DIR, "reports", f"{day.isoformat()}.html")
    all_path = os.path.join(os.path.dirname(os.path.abspath(out)), "wszystko.html")

    # cała historia - zawsze odświeżana, żeby link z raportu dziennego działał (zakończone dni z cache'u)
    h = history.aggregate(history.collect(con, clf, rules, cache), rules)
    def daily(d: dt.date):
        a = analyze_day(con, d, clf, rules)
        week = [(x, a if x == d else analyze_day(con, x, clf, rules))
                for x in (d - dt.timedelta(days=i) for i in range(6, -1, -1))]
        return a, render_html(d, a, week, rules)

    if all_mode:
        # strona historii ma link "← Raport z dziś" - dzisiejszy raport musi istnieć obok
        today = parse_day(None, day_start)
        _, page = daily(today)
        with open(os.path.join(os.path.dirname(os.path.abspath(out)), f"{today.isoformat()}.html"), "w",
                  encoding="utf-8") as f:
            f.write(page)
        con.close()
        print_all(h, rules)
        _write_and_open(out, render_all_html(h, rules, back_day=today), not args.no_open)
        return

    a, page = daily(day)
    con.close()
    print_summary(day, a, rules)
    os.makedirs(os.path.dirname(all_path), exist_ok=True)
    with open(all_path, "w", encoding="utf-8") as f:          # "← Raport z" wraca do tego dnia
        f.write(render_all_html(h, rules, back_day=day))
    _write_and_open(out, page, not args.no_open)
    print("Cała historia:  python3 report.py wszystko")
    if args.notify and a["first"] is not None:
        from notify import notify
        today = parse_day(None, day_start)
        when = "Wczoraj" if day == today - dt.timedelta(days=1) else f"{DAY_NAMES[day.weekday()]} {day.strftime('%d.%m')}"
        t = a["totals"]
        longest = f" · najdłuższy blok {fmt_dur(a['longest'][1] - a['longest'][0])}" if a["longest"] else ""
        notify(f"{when}: {fmt_dur(t[WORK])} pracy",
               (f"Korki {fmt_dur(t[KORKI])} · " if t.get(KORKI, 0) >= 60 else "")
               + f"Opierdalanie {fmt_dur(t[SLACK])} · poza komputerem {fmt_dur(t[AWAY])}{longest}")


if __name__ == "__main__":
    main()
