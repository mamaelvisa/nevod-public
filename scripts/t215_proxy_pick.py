# -*- coding: utf-8 -*-
"""T-215 п.3, cheap form: pick catalog cards by a PASSPORT-FRIENDLY proxy on
their own five-month window, before spending farm hours on four years.

WHAT T-214 FOUND. The top-10 of every V9_*_CONS catalog by consistent_income
(2025-01..2025-06) refuses the passport on 2022-06..2026-07 to the last card:
no_dead_side for all 150, both_legs for 102. The 2025 objective never asked
whether a basket lives for months or whether a side trades at all.

WHAT THIS DOES. Scans every card of a catalog (2500 per symbol, ~1-2 min
each: the cards carry their cycles) and keeps only cards that on their OWN
window look passport-shaped: longest basket <= --max-days, both sides
traded, nothing open at the window's edge. Those are ranked by liquidation
income/floor and the top --top go to a JSON that scripts/t214_reselect.py
--candidates runs on four years and judges with the real passport.

PREDICTION, before the run (05.09): a five-month window cannot see the
2022 trend, so "friendly on 5 months" is necessary, not sufficient - of
75 candidates (15 x 5) I expect 0-3 passports on four years, and they will
be on symbols without a 2022 dollar trend (EUR crosses), not on USDCAD /
NZDUSD / USDCHF.

Usage:
    python -X utf8 scripts/t215_proxy_pick.py --max-days 60 --top 5
    python -X utf8 scripts/t215_proxy_pick.py --symbols EURGBP,EURUSD --top 5
"""
import argparse
import glob
import io
import json
import os
import statistics
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from edge_columns import card_cycles          # noqa: E402

ALL_SYMBOLS = "EURGBP,EURUSD,EURCHF,GBPCHF,GBPUSD,USDCAD,USDCHF,AUDCAD,NZDUSD,EURCAD,CADJPY,GBPJPY,AUDNZD,CADCHF,NZDCAD"


def scan(symbol: str) -> list:
    rows = []
    for p in glob.glob(os.path.join(ROOT, "run_catalog", "V9_%s_CONS" % symbol, "*.json")):
        if p.endswith(".cert.json"):
            continue
        try:
            d = json.load(io.open(p, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        tr = (d.get("test_runs") or [{}])[0]
        cyc = card_cycles(d)
        if not cyc or not tr:
            continue
        longest = max((float(c.get("lifetime_hours") or 0) / 24 for c in cyc), default=0.0)
        sides = {c.get("direction") for c in cyc if c.get("direction") in (1, -1)}
        inc = tr.get("net_profit_liquidation") or tr.get("net_profit") or 0.0
        fl = abs(tr.get("equity_max_drawdown") or 0.0) or 1.0
        open_n = sum(1 for c in cyc if not (c.get("closed") and c.get("close_time")))
        rows.append({"run_id": str(d.get("run_id", ""))[:8], "longest": longest, "sides": len(sides),
                     "ratio": inc / fl, "income": inc, "floor": fl, "cycles": len(cyc), "open": open_n})
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default=ALL_SYMBOLS)
    ap.add_argument("--max-days", type=float, default=60.0)
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--out", default=os.path.join("docs", "reports", "t215_proxy_pick.json"))
    a = ap.parse_args()
    picks, L = {}, ["ПРОКСИ ПАСПОРТА НА ОКНЕ КАТАЛОГА: корзина <= %.0f дн, обе стороны, ничего не висит на срезе; "
                    "ранг по доход/пол (ликвидация)" % a.max_days, ""]
    for sym in [s for s in a.symbols.split(",") if s]:
        t0 = time.time()
        rows = scan(sym)
        if not rows:
            L.append("%-7s карточек нет" % sym)
            continue
        friendly = [r for r in rows if r["longest"] <= a.max_days and r["sides"] == 2 and r["open"] == 0]
        top = sorted(friendly, key=lambda r: -r["ratio"])[:a.top] # rank:ok - верхушка это ОЧЕРЕДЬ на паспортный суд, а не вердикт; перенос этого ранга уже измерен (T-214: верхушка 150 из 150 паспорт не прошла) и на нём ничего не стоит
        picks[sym] = [[i + 1, r["run_id"], round(r["ratio"], 4)] for i, r in enumerate(top)]
        med = statistics.median(r["longest"] for r in rows)
        L.append("%-7s карточек %4d, медиана самой долгой корзины %3.0f дн, дружественных %4d (%.1f%%), взято %d; "
                 "лучший %s доход/пол %+.3f  [%.0f с]"
                 % (sym, len(rows), med, len(friendly), 100.0 * len(friendly) / len(rows), len(top),
                    top[0]["run_id"] if top else "-", top[0]["ratio"] if top else 0.0, time.time() - t0))
        print(L[-1], flush=True)
    out = a.out if os.path.isabs(a.out) else os.path.join(ROOT, a.out)
    io.open(out, "w", encoding="utf-8").write(json.dumps(picks, ensure_ascii=False, indent=1))
    L.append("")
    L.append("Кандидатов всего: %d -> %s" % (sum(len(v) for v in picks.values()), os.path.relpath(out, ROOT)))
    L.append("ЧИТАТЬ ТАК: «дружественный на 5 месяцах» - необходимое, не достаточное; паспорт")
    L.append("судит на 4 годах (t214_reselect --candidates). Предсказание: 0-3 паспорта из 75.")
    txt = "\n".join(L) + "\n"
    io.open(out[:-5] + ".txt", "w", encoding="utf-8", newline="\n").write(txt)
    print(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
