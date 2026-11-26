# -*- coding: utf-8 -*-
"""T-536 STEP 1: THE MEDIAN DAILY RANGE OF EACH PAIR IN EACH ERA - DOES THE GEOMETRY IN PIPS MEAN THE SAME THING ON THE LONG HISTORY?

WHY. The champions' step, add and take-profit are PIPS fitted on our tape (2022-2026); static_mode switches the whole ATR layer off (docs/fields.yaml 210, 231, 446-453, 779), so on another era the same
pips are a different geometry in units of the market's own motion. The arm 'volnorm' of T-536 multiplies the steps by k_era = the era's median daily range over OUR tape's, per pair, in whole pips.
This table is its precondition (accept 1): if k_era is within 0.9-1.1 for most cells the experiment cannot fire and is not run.

DATA. H1 bars every history run built (Dukascopy for early 2010-05-20..2014-12-01 and mid 2015-01-20..2022-05-01 in D:\\Nevod_tick_cache_duka_hist; the broker tape for ours 2022-06-01..2026-07-15 in
D:\\Nevod_tick_cache). Daily range = the highest high minus the lowest low of the UTC day over the day's hourly bars, in pips (x100 for JPY pairs, x10000 otherwise); a day needs at least 12 hourly bars.

    python -X utf8 scripts/t536_range_table.py --report --write docs/reports/T536_range_table.txt
    python -X utf8 scripts/t536_range_table.py --self-test
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import io
import os
import statistics
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

LEGS7 = ("USDJPY", "NZDCHF", "GBPCAD", "EURCAD", "USDCAD", "NZDUSD", "GBPCHF")      # the seven legs of the lever tournament (scripts/t510_regime_markers.LEGS)
LEGS9 = LEGS7 + ("AUDCAD", "GBPNZD")
ERAS = {"early": ("2010-05-20", "2014-12-01", "duka"), "mid": ("2015-01-20", "2022-05-01", "duka"), "ours": ("2022-06-01", "2026-07-15", "broker")}
CACHES = {"duka": r"<DATA>\tick_cache_duka_hist", "broker": r"<DATA>\tick_cache"}
DAY = 86400
NEUTRAL = (0.9, 1.1)


def pip_of(sym: str) -> float:
    return 0.01 if sym.endswith("JPY") else 0.0001


def read_bars(sym: str, cache: str, a: int, b: int) -> dict:
    """{hour_epoch: (high, low)} of every saved H1 bar file of the symbol in the cache, restricted to [a, b)."""
    import pyarrow.parquet as pq
    out = {}
    for f in glob.glob(os.path.join(cache, "%s_H1_*_rates.parquet" % sym)):
        t = pq.read_table(f, columns=["time", "high", "low"])
        for tm, hi, lo in zip(t["time"].to_pylist(), t["high"].to_pylist(), t["low"].to_pylist()):
            if a <= tm < b:
                out[tm] = (hi, lo)
    return out


def daily_ranges(bars: dict, pip: float, min_bars: int = 12) -> list:
    """The range of every UTC day with at least `min_bars` hourly bars, in pips."""
    days = {}
    for tm, (hi, lo) in bars.items():
        d = days.setdefault(tm // DAY, [hi, lo, 0])
        d[0], d[1], d[2] = max(d[0], hi), min(d[1], lo), d[2] + 1
    return [(d[0] - d[1]) / pip for d in days.values() if d[2] >= min_bars]


def ep(s: str) -> int:
    return int(dt.datetime.strptime(s, "%Y-%m-%d").replace(tzinfo=dt.timezone.utc).timestamp())


def table(syms=LEGS9, loader=read_bars) -> dict:
    """{sym: {era: (median daily range in pips, days)}}"""
    out = {}
    for s in syms:
        out[s] = {}
        for era, (d0, d1, tape) in ERAS.items():
            r = daily_ranges(loader(s, CACHES[tape], ep(d0), ep(d1)), pip_of(s))
            out[s][era] = (statistics.median(r), len(r)) if len(r) >= 100 else (None, len(r))
    return out


def ks(tab: dict) -> dict:
    """{sym: {era: k}} with k = the era's median range over OUR tape's (None where either is missing)."""
    out = {}
    for s, e in tab.items():
        o = e.get("ours", (None, 0))[0]
        out[s] = {era: (e[era][0] / o if e[era][0] and o else None) for era in ("early", "mid")}
    return out


def verdict(k: dict, legs=LEGS7) -> tuple:
    """(cells outside 0.9-1.1, cells with a k, the share) over the legs of the tournament and the two long eras."""
    vals = [k[s][e] for s in legs if s in k for e in ("early", "mid") if k[s][e] is not None]
    out = sum(1 for v in vals if not (NEUTRAL[0] <= v <= NEUTRAL[1]))
    return out, len(vals), (out / float(len(vals)) if vals else None)


CACHE = os.path.join(ROOT, "logs", "t536", "ranges.json")


def save_cache(tab: dict, path: str = CACHE) -> None:
    import json
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with io.open(path, "w", encoding="utf-8") as f:
        json.dump({s: {e: list(v) for e, v in d.items()} for s, d in tab.items()}, f)


def k_of(sym: str, era: str, path: str = CACHE) -> float | None:
    """The cached k = median daily range of the era over OUR tape's for the pair (None when the table is not cached or a range is missing)."""
    import json
    try:
        with io.open(path, encoding="utf-8") as f:
            tab = json.load(f)
        o = tab[sym]["ours"][0]
        v = tab[sym][era][0]
        return v / o if v and o else None
    except (OSError, KeyError, ValueError):
        return None


def report(loader=read_bars) -> str:
    tab = table(loader=loader)
    if loader is read_bars:
        save_cache(tab)
    k = ks(tab)
    L = ["T-536 ШАГ 1: МЕДИАННЫЙ ДНЕВНОЙ РАЗМАХ ПАР ПО ЭПОХАМ (scripts/t536_range_table.py --report, %s)" % time.strftime("%Y-%m-%d %H:%M"),
         "ПРОИСХОЖДЕНИЕ: почасовые бары H1 (early и mid - Dukascopy, ours - лента Робо), размах дня = максимум high минус минимум low часов дня в пунктах (JPY x100, остальные x10000), день - не менее 12 часовых баров. "
         "k = размах эпохи / размах нашей ленты; рука volnorm умножает шаги и тейки чемпиона на k целыми пунктами.", ""]
    L.append("  %-8s %18s %18s %18s | %8s %8s" % ("пара", "early (дней)", "mid (дней)", "ours (дней)", "k early", "k mid"))
    for s in LEGS9:
        e = tab[s]
        f = lambda x: "-" if x[0] is None else "%7.1f (%4d)" % (x[0], x[1])                                   # noqa: E731
        kk = lambda v: "-" if v is None else "%.2f" % v                                                      # noqa: E731
        L.append("  %-8s %18s %18s %18s | %8s %8s" % (s, f(e["early"]), f(e["mid"]), f(e["ours"]), kk(k[s]["early"]), kk(k[s]["mid"])))
    out, n, share = verdict(k)
    L.append("")
    L.append("ЯЧЕЕК ВНЕ 0.9-1.1 (семь ног турнира x early, mid): %d из %d%s" % (out, n, "" if share is None else " (%.0f%%)" % (100 * share)))
    L.append("ЧИТАТЬ ТАК: опыт 'volnorm' МОЖЕТ сработать, если вне 0.9-1.1 не менее половины ячеек; иначе он не гонится (accept 1 T-536). Размах - ЕДИНСТВЕННАЯ мера волатильности здесь, без смены режима внутри эпохи.")
    return "\n".join(L) + "\n"


def self_test() -> int:
    # pips: JPY pairs by 0.01, the rest by 0.0001
    assert pip_of("USDJPY") == 0.01 and pip_of("EURCAD") == 0.0001
    # daily ranges: a day with enough bars is counted, the highest high minus the lowest low, in pips; a short day is dropped
    d0 = ep("2020-03-02")
    bars = {d0 + 3600 * h: (1.1000 + 0.0010 * h, 1.1000 - 0.0005 * h) for h in range(24)}              # day 1: high 1.1230, low 1.0885 -> 345 pips
    bars.update({d0 + DAY + 3600 * h: (1.2, 1.1) for h in range(5)})                                    # day 2: 5 bars only
    r = daily_ranges(bars, 0.0001)
    assert len(r) == 1 and abs(r[0] - 345.0) < 1e-6, r
    # table + k: era medians over ours; a missing era is None, not zero
    def fake(sym, cache, a, b):
        scale = {"duka": 2.0, "broker": 1.0}[[k for k, v in CACHES.items() if v == cache][0]]
        n = 200 if a < ep("2022-01-01") or sym != "XXXXXX" else 200
        return {a + DAY * i + 3600 * h: (1.0 + 0.001 * scale * (1 + h / 24.0), 1.0) for i in range(n) for h in range(24)}
    tab = table(("USDCAD",), loader=fake)
    kk = ks(tab)
    assert abs(kk["USDCAD"]["early"] - 2.0) < 1e-6 and abs(kk["USDCAD"]["mid"] - 2.0) < 1e-6, kk
    # the cache round trip: k_of reads what save_cache wrote; a missing file or pair is None
    import tempfile
    cp = os.path.join(tempfile.mkdtemp(prefix="t536_"), "ranges.json")
    save_cache({"USDCAD": {"early": (80.0, 200), "mid": (60.0, 200), "ours": (40.0, 200)}}, cp)
    assert abs(k_of("USDCAD", "early", cp) - 2.0) < 1e-12 and abs(k_of("USDCAD", "mid", cp) - 1.5) < 1e-12 and k_of("EURCAD", "mid", cp) is None and k_of("USDCAD", "mid", cp + ".none") is None
    # verdict: cells outside 0.9-1.1
    assert verdict({"A": {"early": 1.0, "mid": 2.0}, "B": {"early": 0.5, "mid": None}}, legs=("A", "B")) == (2, 3, 2 / 3.0)
    assert verdict({}, legs=("A",)) == (0, 0, None)
    print("t536_range_table self-test: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--write", default=None)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.report:
        text = report()
        if a.write:
            with io.open(a.write, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            print("отчёт: %s" % a.write)
        else:
            sys.stdout.write(text)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
