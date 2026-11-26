# -*- coding: utf-8 -*-
"""Fill a cross's tick hole from its two legs' REAL ticks.

USER DECISION 2026-08-09, on AUDNZD's missing Monday 2026-02-23: "этот день
неуловим, лучше сделаем заплатку сами чем её сделает ГСЧ тестера" - if the
day is going to be filled anyway, fill it with arithmetic on two live
streams rather than let the tester invent it from bars.

The hole is real and confirmed: a forced refetch from a second datacentre
came back "broker genuinely lacks the span", while M1 bars show 1993
minutes of trading that day and both legs kept full tick streams
(AUDUSD 78,072, NZDUSD 153,774). So the market traded; only the cross
QUOTE is missing from the archive - for this one symbol, on this one day.

WHY NOT patch_tick_gaps.py: that flow fills from OHLC-M1 at 4 ticks/bar and
refuses anything over 4h (_MAX_SYNTHETIC_PATCH_HOURS, set by the user on
2026-07-13). Its stated reason - "4 ticks/bar is a crude stand-in for real
intrabar movement" - does not describe this method, where the movement is
real. That cap is left untouched; this path carries a guard tied to the
data instead of to a clock (see _CROSS_MAX_STALENESS_SEC).

VALIDATED BEFORE USE against the adjacent Friday, where AUDNZD has 118,176
real ticks: median mid error 0.15 pips, 95th pct 0.55, correlation 0.99974,
synthesized spread 1.28x wider than the broker's own cross quote. The
spread bias is pessimistic, which is the only direction it may safely err.

The patched window stays visibly patched - synthetic_ticks_used=True,
method="cross:A/B" in synthetic_patches, a line in PATCH_LOG.md, and the
warning rides into every result card computed on it.

    python -X utf8 scripts/patch_cross_gap.py AUDNZD AUDUSD NZDUSD
    python -X utf8 scripts/patch_cross_gap.py AUDNZD AUDUSD NZDUSD --apply
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge import tick_cache  # noqa: E402

# FETCH PAD, and it is deliberately huge. MetaTrader5 interprets a naive
# datetime as SERVER time (GMT+3 here), while our gap timestamps are UTC.
# The first run used 10 minutes and came back 3 hours short on the right
# edge: the patch stopped at 2026-02-23T21:18 - exactly gap_end + 10min
# minus the server offset - and left a 2.8h tail that then read as a
# fresh "non-holiday hole". The ticks themselves were fine (their stamps
# come from the broker's own time_msc, not from this window), so nothing
# was corrupted; the fill was simply cut short.
#
# Fixed by padding past any plausible offset rather than by computing it:
# the offset moves with DST, and synthesize_cross_ticks clips strictly to
# the gap anyway, so surplus source data costs a little fetch time and
# cannot widen the patch by one tick.
PAD = timedelta(hours=12)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("symbol")
    ap.add_argument("leg_a")
    ap.add_argument("leg_b")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--approved-by", default="user")
    ap.add_argument("--redo", action="store_true",
                    help="снести прежнюю заплатку этой дыры и положить заново")
    a = ap.parse_args()

    # ЦЕЛЬ БЕРЁТСЯ У ДОКТОРА, А НЕ У scan_gap_reports. Тот пропускает окна с
    # уже стоящей отметкой verified - ровно тот способ ослепнуть, на котором
    # горел гейт в Т34 (отчёт по точному окну при фолдах из покрывающих).
    # tick_doctor переопределяет дыры по самим тикам и отметке не верит, так
    # что авторитетен именно его отчёт.
    import json as _json
    rep = os.path.join(ROOT, "run_catalog", "TICK_DOCTOR_REPORT.json")
    if not os.path.exists(rep):
        print("нет отчёта доктора - сначала scripts/tick_doctor.py --scan")
        return 1
    with open(rep, encoding="utf-8") as f:
        doc = _json.load(f)
    reports = []
    for r in doc.get("results", []):
        if r.get("symbol") != a.symbol or not r.get("still_open_detail"):
            continue
        df_, dt_ = r["window"].split("..")
        reports.append({"date_from": df_, "date_to": dt_,
                        "gaps": [{"start": g["start"], "end": g["end"],
                                  "duration_hours": g["hours"]}
                                 for g in r["still_open_detail"]]})
    if not reports:
        print(f"{a.symbol}: у доктора незакрытых дыр по этому символу нет")
        return 0

    import MetaTrader5 as mt5
    for q in reports:
        df_, dt_ = q["date_from"], q["date_to"]
        for gap in q["gaps"]:
            print(f"\n{a.symbol} {df_}..{dt_}")
            print(f"  дыра {gap['start']} .. {gap['end']}  ({gap['duration_hours']:.1f} ч)")
            lo = datetime.fromisoformat(str(gap["start"])[:19]) - PAD
            hi = datetime.fromisoformat(str(gap["end"])[:19]) + PAD

            if not mt5.initialize(path=tick_cache._TERMINAL_EXE
                                  if hasattr(tick_cache, "_TERMINAL_EXE")
                                  else r"<MT5_TESTER_HOME>\terminal64.exe", portable=True):
                print(f"  MT5 недоступен: {mt5.last_error()}")
                return 1
            legs = {}
            for name in (a.leg_a, a.leg_b):
                mt5.symbol_select(name, True)
                t = mt5.copy_ticks_range(name, lo, hi, mt5.COPY_TICKS_ALL)
                if t is None or len(t) == 0:
                    print(f"  нога {name}: тиков нет - заплатку строить НЕ из чего")
                    legs = None
                    break
                t = t[(t["bid"] > 0) & (t["ask"] > 0)]
                legs[name] = t
                print(f"  нога {name}: {len(t):,} настоящих тиков")
            if not legs:
                continue

            preview, stats = tick_cache.synthesize_cross_ticks(
                legs[a.leg_a], legs[a.leg_b],
                __import__("pandas").Timestamp(gap["start"]),
                __import__("pandas").Timestamp(gap["end"]))
            print(f"  собрано тиков: {stats['made']:,}; "
                  f"пропущено моментов (нога молчала): {stats['skipped_stale']:,}")
            if stats["made"] == 0:
                print("  строить нечего - дыра остаётся дырой")
                continue
            sp = ((preview["ask"] - preview["bid"]) * 10000).median()
            print(f"  медианный спред заплатки: {sp:.2f} пипса")

            if not a.apply:
                print("  ПОКАЗ. Повторить с --apply, чтобы применить.")
                continue
            st = tick_cache.apply_cross_patch(
                a.symbol,
                datetime.fromisoformat(df_), datetime.fromisoformat(dt_),
                gap, a.leg_a, a.leg_b, legs[a.leg_a], legs[a.leg_b],
                approved_by=a.approved_by, redo=a.redo)
            print(f"  ПРИМЕНЕНО: {st['made']:,} тиков; окно помечено "
                  f"synthetic_ticks_used, запись в PATCH_LOG.md")
    mt5.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
