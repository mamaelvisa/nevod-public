# -*- coding: utf-8 -*-
"""T-664 stage 3c: the reader's three fixes (docs/reports/T664_reader_recount.txt), read from the cells of scripts/t664_replica.py.

  (1) window 1 with the swap held in PERCENT (model p) next to (c) swap points and (b) fair; cells pct_w1_* of US500, USTEC, XAUUSD, XAGUSD.
  (2) the metals with the Robo census spread (ask = bid + 0.06 / 0.001) beside the Dukascopy tape spread; cells cen_w1_*, cen_w2_*.
  (3) the window 2 end-date sensitivity: the cached hourly curves cut at three end dates.

    python -X utf8 scripts/t664_variants.py --self-test
    python -X utf8 scripts/t664_variants.py --report --now "<date>" --write docs/reports/T664_replica3.txt

table:ok - the run-result lines are medians of the verdict-table cells of scripts/t664_replica.py (control = (c)); the per-cell verdict tables stay
  in docs/reports/T664_replica2.txt; every line here carries trades.
rank:ok - nothing is selected: all 7 configs of every instrument are reported with their median.
leg:ok - the per-instrument word of scripts/leg_or_law.py is printed for the financing lever (p vs c, b vs p); reference only, the 7 configs share ONE path.
money:ok - every floor is t655.money (t508._row_of on the t268 machine, mode tp); the cut of a curve is a window end, not a second money rule.
"""
from __future__ import annotations

import argparse
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t664_replica as R  # noqa: E402

END_DATES = ("2026-02-27", "2026-04-30", "2026-07-15")
NS, DAY_NS, YEAR, LEGS = R.NS, R.DAY_NS, R.YEAR, R.LEGS


def cut_leg(lg: dict, cut_s: int) -> dict:
    """The leg cut at cut_s (seconds): hours and closed baskets up to the cut; the open basket is marked at the cut (the last hour's floating)."""
    return {"hours": [h for h in lg["hours"] if h[0] <= cut_s], "cycles": [c for c in lg["cycles"] if c[0] <= cut_s]}


def end_sensitivity(inst: str, tag: str, model: str, ends=END_DATES, win: str = "w2") -> dict:
    """{end date: {med, all}}: buy-only yearly (model) of the 7 configs cut at the end of that day; the window start stays 2022-06-01."""
    a_ns = R._ns(R.WINDOWS[win][0])
    legs = {s: R.load_legs(inst, win, s, tag)["buy_%s" % model] for s in LEGS}
    out = {}
    for e in ends:
        cut = R._ns(e) + DAY_NS
        years = (cut - a_ns) / NS / YEAR
        ys = [R.L5.money(cut_leg(legs[s], cut // NS), years)["yearly"] for s in LEGS]
        out[e] = {"med": R._med(ys), "all": ys}
    return out


def _cnt(ws: dict) -> str:
    return "%d/%d/%d" % tuple(sum(1 for v in ws.values() if v == x) for x in ("won", "lost", "tie"))


def report(now: str) -> str:
    import leg_or_law as LL
    f = R._f
    fx = R.fx_w1()
    fxm = {m: R._med([fx[s][m]["yearly"] for s in LEGS]) for m in ("c", "b")}
    L = ["ПРОИСХОЖДЕНИЕ: scripts/t664_variants.py --report, %s (time by date); cells logs/t664/<inst>/pct_w1_* (same tape, models c / b / p / zero, p = PERCENT-HELD) "
         "and cen_w*_* (metals, ask = bid + the Robo census spread), the earlier cells w*_* for the tape reading; the reader's recount "
         "docs/reports/T664_reader_recount.txt; local only." % now, "",
         "T-664 STAGE 3c: THREE FIXES AFTER THE READER - PERCENT-HELD SWAP, CENSUS SPREAD, END-DATE SENSITIVITY", ""]
    L.append("(1) WINDOW 1 WITH THE SWAP HELD IN PERCENT (p): long -(r + markup_long), short +(r - markup_short), r = the policy rate of the night, the "
             "markups of the census 2026-11-04 (gold 1.52 / 2.17, silver 5.20 / 2.76, US500 and USTEC 4.72 / 5.67). (c) = today's swap POINTS "
             "(metals) or nominal percent (indices) on 2015-2022 prices. The re-booking is a re-run of the cell (the booking needs the baskets' lots, "
             "which the cached curves do not carry); the pin below shows the re-run reproduces the earlier c / b / zero.")
    L.append("   buy-only / both sides, median of 7 configs, yearly = liquidation income / piggy floor. FX mid legs median: (c) %.3f (b) %.3f" % (fxm["c"], fxm["b"]))
    L.append("   %-7s %-4s %8s %8s %8s %8s %8s | %-8s %-8s | %7s | %s" % ("inst", "arm", "(c)", "(p)", "(b)", "(zero)", "(a)", "p v c", "b v p", "trades", "word (p) vs (c) / (b) vs (p), w/l/t"))
    pins = []
    for inst in ("US500", "USTEC", "XAUUSD", "XAGUSD"):
        cells, old = R.load_cells(inst, "w1", "pct_"), R.load_cells(inst, "w1", "")
        if len(cells) < len(LEGS):
            L.append("   %-7s w1 not finished: %d of 7 cells" % (inst, len(cells)))
            continue
        for s in LEGS:
            for m in ("c", "b", "zero"):
                a_, b_ = cells[s]["m"]["buy_%s" % m], old[s]["m"]["buy_%s" % m]
                pins.append(abs(a_["income"] - b_["income"]) + abs(a_["floor"] - b_["floor"]) + abs(a_["trades"] - b_["trades"]))
        for arm in R.ARMS:
            g = lambda s, m: cells[s]["m"]["%s_%s" % (arm, m)]  # noqa: E731
            med = {m: R._med([g(s, m)["yearly"] for s in LEGS]) for m in ("c", "p", "b", "zero")}
            med_a = R._med([g(s, "a")["yearly"] for s in LEGS]) if "%s_a" % arm in cells[LEGS[0]]["m"] else None
            wpc = {s: R.word(g(s, "c"), g(s, "p")) for s in LEGS}
            wbp = {s: R.word(g(s, "p"), g(s, "b")) for s in LEGS}
            tr = sum(cells[s]["baskets"]["long"] + (cells[s]["baskets"]["short"] if arm == "two" else 0) for s in LEGS)
            v1 = LL.judge({s: g(s, "p")["yearly"] - g(s, "c")["yearly"] for s in LEGS}, material=R.MATERIAL, name="%s p vs c" % inst)["verdict"]
            v2 = LL.judge({s: g(s, "b")["yearly"] - g(s, "p")["yearly"] for s in LEGS}, material=R.MATERIAL, name="%s b vs p" % inst)["verdict"]
            L.append("   %-7s %-4s %8s %8s %8s %8s %8s | %-8s %-8s | %7d | %s / %s" % (
                inst, arm, f(med["c"]), f(med["p"]), f(med["b"]), f(med["zero"]), f(med_a), _cnt(wpc), _cnt(wbp), tr, v1, v2))
    L.append("   pin: the c / b / zero cells of this re-run against the earlier cells, largest sum of |d income| + |d floor| + |d trades|: %.2e" % (max(pins) if pins else float("nan")))
    L.append("   per config, buy-only yearly (c)/(p)/(b):")
    for inst in ("US500", "USTEC", "XAUUSD", "XAGUSD"):
        cells = R.load_cells(inst, "w1", "pct_")
        if len(cells) == len(LEGS):
            L.append("     %-7s %s" % (inst, "  ".join("%s %s/%s/%s" % (s, f(cells[s]["m"]["buy_c"]["yearly"], 2), f(cells[s]["m"]["buy_p"]["yearly"], 2),
                                                                    f(cells[s]["m"]["buy_b"]["yearly"], 2)) for s in LEGS)))
    L.append("")
    L.append("(2) METALS WITH THE ROBO CENSUS SPREAD (ask = bid + 0.06 gold / 0.001 silver, the quote of 2026-11-04) BESIDE THE DUKASCOPY TAPE SPREAD "
             "(median 0.302 gold / 0.030 silver in window 1). The path changes, so this is a real run. BOTH readings are shown: the census is one "
             "day's quote and implausibly small for silver, the tape is a wider market; the truth lies between.")
    L.append("   median of 7 configs; trades = baskets (long + short for 'two'); last columns: (b) vs (c) won/lost/tie, and census (b) vs tape (b) won/lost/tie")
    L.append("   %-7s %-3s %-6s %-4s %8s %8s %8s %8s | %7s | %s" % ("inst", "win", "spread", "arm", "(c)", "(p)", "(b)", "(zero)", "trades", "b v c   cen v tape"))
    for inst in ("XAUUSD", "XAGUSD"):
        for win in ("w1", "w2"):
            cen, tap = R.load_cells(inst, win, "cen_"), R.load_cells(inst, win, "")
            if len(cen) < len(LEGS) or len(tap) < len(LEGS):
                L.append("   %-7s %-3s census cells %d of 7" % (inst, win, len(cen)))
                continue
            for lab, cs in (("tape", tap), ("census", cen)):
                for arm in R.ARMS:
                    g = lambda s, m, cs=cs: cs[s]["m"]["%s_%s" % (arm, m)]  # noqa: E731
                    med = {m: R._med([g(s, m)["yearly"] for s in LEGS]) for m in (("c", "b", "zero") if lab == "tape" else ("c", "p", "b", "zero"))}
                    tr = sum(cs[s]["baskets"]["long"] + (cs[s]["baskets"]["short"] if arm == "two" else 0) for s in LEGS)
                    wbc = {s: R.word(g(s, "c"), g(s, "b")) for s in LEGS}
                    wt = {s: R.word(tap[s]["m"]["%s_b" % arm], cen[s]["m"]["%s_b" % arm]) for s in LEGS} if lab == "census" else None
                    L.append("   %-7s %-3s %-6s %-4s %8s %8s %8s %8s | %7d | %s  %s" % (inst, win, lab, arm, f(med["c"]), f(med.get("p")), f(med["b"]),
                                                                                        f(med["zero"]), tr, _cnt(wbc), _cnt(wt) if wt else "-"))
    L.append("   per config, buy-only (b) yearly, tape -> census:")
    for inst in ("XAUUSD", "XAGUSD"):
        for win in ("w1", "w2"):
            cen, tap = R.load_cells(inst, win, "cen_"), R.load_cells(inst, win, "")
            if len(cen) == len(LEGS) and len(tap) == len(LEGS):
                L.append("     %-7s %s  %s" % (inst, win, "  ".join("%s %s->%s" % (s, f(tap[s]["m"]["buy_b"]["yearly"], 2), f(cen[s]["m"]["buy_b"]["yearly"], 2))
                                                                   for s in LEGS)))
    L.append("")
    L.append("(3) WINDOW 2 END-DATE SENSITIVITY: the hourly curves cut at the END of the day named (window start 2022-06-01, the open basket marked at the "
             "cut as at the window end, the same piggy floor), median of 7 configs, buy-only yearly. The last column is the window end itself. Every "
             "metal cell's floor is the end mark of one basket opened in March 2026 (reader, section 2b), so the sign of window 2 is the END DATE.")
    L.append("   %-7s %-6s %-6s %s" % ("inst", "spread", "model", "  ".join("%10s" % ("end " + e[5:]) for e in END_DATES)))
    for inst in ("XAUUSD", "XAGUSD"):
        for lab, tag in (("tape", ""), ("census", "cen_")):
            for m in (("b", "zero") if lab == "tape" else ("b", "zero", "p")):
                try:
                    es = end_sensitivity(inst, tag, m)
                    L.append("   %-7s %-6s (%-4s) %s" % (inst, lab, m, "  ".join("%10s" % f(es[e]["med"]) for e in END_DATES)))
                except (OSError, KeyError):
                    L.append("   %-7s %-6s (%-4s) not finished" % (inst, lab, m))
    L.append("")
    return "\n".join(L) + "\n"


def self_test() -> int:
    fails = []

    def check(c, m):
        if not c:
            fails.append(m)

    lg = {"hours": [(100, 0.0, 1.0), (200, -5.0, 1.0), (300, -9.0, 1.0)], "cycles": [(150, 4.0), (250, 6.0)]}
    c = cut_leg(lg, 200)
    check(len(c["hours"]) == 2 and c["hours"][-1][1] == -5.0 and c["cycles"] == [(150, 4.0)], "the cut keeps hours and baskets up to the cut, marks the open basket at the last hour")
    check(len(cut_leg(lg, 10 ** 9)["hours"]) == 3, "a cut after the end keeps everything")
    check(_cnt({"a": "won", "b": "lost", "c": "won", "d": "tie"}) == "2/1/1", "w/l/t count")
    sp = {"markup_long": 1.5, "markup_short": 2.0, "ccy": "USD", "swap_mode": 1, "swap_long": -60.0, "swap_short": 19.0, "point": 0.01}
    Rr = __import__("numpy").array([R._ns("2020-03-10"), R._ns("2023-01-10")])
    rr = R.rate_at("USD", Rr)
    pl, ps = R.fin_pct(sp, "p", "long", Rr, [1, 1]), R.fin_pct(sp, "p", "short", Rr, [1, 1])
    check(abs(pl[1] + rr[1] + 1.5) < 1e-12 and abs(ps[1] - (rr[1] - 2.0)) < 1e-12, "(p) long -(r + markup_long), short r - markup_short")
    check(float(pl[0]) > R.fin_pct(sp, "c", "long", Rr, [1275.0, 1275.0])[0], "(p) is cheaper than the points reading at the 2015-22 gold price")
    print("self-test: %d failures" % len(fails))
    for m in fails:
        print("  FAIL", m)
    return 1 if fails else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--now", default="")
    ap.add_argument("--write", default=None)
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.report:
        txt = report(a.now)
        if a.write:
            with io.open(a.write, "w", encoding="utf-8") as fh:
                fh.write(txt)
        print(txt)
        return 0
    ap.error("one of --self-test, --report")


if __name__ == "__main__":
    raise SystemExit(main())
