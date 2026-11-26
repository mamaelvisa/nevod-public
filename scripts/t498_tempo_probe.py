# -*- coding: utf-8 -*-
"""T-498: does the TEMPO of a grid (closed cycles per month) carry money?

Operator, 29.09.2026: "can the tempo of earning be optimised - a target function of how often the balance changes?".
Measured where one leg has many configs on one tape: the 100 configs of each T-274 pool leg (same tape, same recipe, paid
cost book). Per config: cycles closed per month, income (the half's own floating included, so the halves add up to the
window), piggy capital and income per capital, from scripts/t354_short_ladder.half_row - on the whole window and on both
halves. Reported: the rank correlation of tempo with each money figure on the whole window and on A and B separately, and
the TRANSFER that matters if tempo were ever used to select: tempo in one half against income per capital in the other,
both directions. Descriptive and UNGATED: the pool is not the passport-gated set, so this says whether tempo carries money
in the pool, not which config a campaign would pick.

    python -X utf8 scripts/t498_tempo_probe.py [--out docs/reports/T498_tempo_probe]
    python -X utf8 scripts/t498_tempo_probe.py --self-test
"""
import argparse
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

LEGS = ("AUDCAD", "EURGBP", "GBPCHF", "NZDUSD", "EURCHF")
MONTH_S = 30.4375 * 86400.0
RHO_LINE = 0.4          # rank_signal.RHO_MIN: below it a ranking is not permitted


def months_of(lo, hi, first, last) -> float:
    """Length of [lo, hi) in months, open ends taken from the leg's first and last hour."""
    a = first if lo is None else lo
    b = last if hi is None else hi
    return max((b - a) / MONTH_S, 1e-9)


def tempo(trades: int, months: float) -> float:
    return trades / months


def rows_of_leg(sym: str) -> tuple:
    """([{whole, a, b}] per config, epoch bounds, skipped cards) for every card of the leg's pool."""
    import champion_judge as J
    import t354_short_ladder as S
    out, bad, bounds = [], 0, None
    for d in glob.glob(os.path.join(ROOT, "run_catalog", "T274_POOL_*_%s_PAD0p30" % sym)):
        for p in sorted(glob.glob(os.path.join(d, "*.json*"))):
            if os.path.basename(p).startswith("_"):
                continue
            try:
                leg = S.leg_of(J.load_card(p))
                ep = [h[0] for h in leg["hours"]]
                if bounds is None:
                    bounds = (ep[0], ep[-1], ep[0] + (ep[-1] - ep[0]) // 2)
                first, last, mid = bounds
                row = {}
                for name, lo, hi in (("whole", None, None), ("a", None, mid), ("b", mid, None)):
                    r = S.half_row(leg, lo, hi)
                    if not (r.get("capital") and r.get("trades")):
                        raise ValueError("no capital or no trades in %s" % name)
                    r["tempo"] = tempo(r["trades"], months_of(lo, hi, first, last))
                    row[name] = r
                out.append(row)
            except Exception:
                bad += 1
    return out, bounds, bad


def leg_summary(rows: list) -> dict:
    import rank_signal as RS
    res = {}
    for w in ("whole", "a", "b"):
        f = [r[w]["tempo"] for r in rows]
        res[w] = {"tempo_median": RS._median(f), "tempo_p10": RS._q(f, 0.1), "tempo_p90": RS._q(f, 0.9),
                  "rho_income": RS.spearman(f, [r[w]["income"] for r in rows]),
                  "rho_capital": RS.spearman(f, [r[w]["capital"] for r in rows]),
                  "rho_ipc": RS.spearman(f, [r[w]["ipc"] for r in rows])}
    res["transfer_a_to_b"] = RS.spearman([r["a"]["tempo"] for r in rows], [r["b"]["ipc"] for r in rows])
    res["transfer_b_to_a"] = RS.spearman([r["b"]["tempo"] for r in rows], [r["a"]["ipc"] for r in rows])
    res["tempo_stable"] = RS.spearman([r["a"]["tempo"] for r in rows], [r["b"]["tempo"] for r in rows])
    # the two ends of the pool: the tenth that turns over fastest against the tenth that earns most per capital
    n = max(5, len(rows) // 10)
    by_f = sorted(range(len(rows)), key=lambda i: -rows[i]["whole"]["tempo"])[:n]     # rank:ok - orders a description, selects nothing
    by_i = sorted(range(len(rows)), key=lambda i: -rows[i]["whole"]["ipc"])[:n]       # rank:ok - orders a description, selects nothing
    res["fastest_tenth"] = {"ipc_median": RS._median([rows[i]["whole"]["ipc"] for i in by_f]),
                            "capital_median": RS._median([rows[i]["whole"]["capital"] for i in by_f])}
    res["best_ipc_tenth"] = {"tempo_median": RS._median([rows[i]["whole"]["tempo"] for i in by_i]),
                             "capital_median": RS._median([rows[i]["whole"]["capital"] for i in by_i])}
    return res


def build(summ: dict, meta: dict) -> list:
    from provenance import stamp
    L = ["T-498: DOES THE TEMPO OF A GRID CARRY MONEY? (closed cycles per month across the configs of one leg)",
         stamp(profile="pool T-274 paid (PAD0p30), piggy capital", units={"legs": len(summ), "configs": sum(m["n"] for m in meta.values())},
               window="2022-06..2026-07 and both halves", source="run_catalog/T274_POOL_*, t354_short_ladder.half_row"),
         "descriptive and UNGATED: the whole pool of each leg, not the passport-gated set. rho = Spearman with average ranks (rank_signal).",
         "", "%-7s %5s %-27s | %-38s | %-22s | %s" % ("leg", "cfgs", "tempo/month med (p10..p90)", "rho tempo vs income, capital, inc/cap (whole)",
                                                     "inc/cap on A and B", "transfer A->B, B->A")]
    for sym, s in summ.items():
        w = s["whole"]
        L.append("%-7s %5d %8.1f (%5.1f..%6.1f)      | %+.2f      %+.2f      %+.2f            | %+.2f   %+.2f          | %+.2f   %+.2f" % (
            sym, meta[sym]["n"], w["tempo_median"], w["tempo_p10"], w["tempo_p90"], w["rho_income"], w["rho_capital"], w["rho_ipc"],
            s["a"]["rho_ipc"], s["b"]["rho_ipc"], s["transfer_a_to_b"], s["transfer_b_to_a"]))
    L += ["", "the two ends of each pool (tenth by tempo against tenth by income per capital, whole window):",
          "%-7s %-40s | %s" % ("leg", "fastest tenth: inc/cap median, capital", "best inc/cap tenth: tempo median, capital")]
    for sym, s in summ.items():
        L.append("%-7s %-40s | %.1f cycles/month, %.0f" % (
            sym, "%.2f, %.0f" % (s["fastest_tenth"]["ipc_median"], s["fastest_tenth"]["capital_median"]),
            s["best_ipc_tenth"]["tempo_median"], s["best_ipc_tenth"]["capital_median"]))
    whole = [s["whole"]["rho_ipc"] for s in summ.values()]
    both = [v for s in summ.values() for v in (s["a"]["rho_ipc"], s["b"]["rho_ipc"])]
    xfer = [v for s in summ.values() for v in (s["transfer_a_to_b"], s["transfer_b_to_a"])]
    L += ["", "READ: rho of tempo with income per capital on the whole window: %s (line %.1f); on the halves %d of %d below the line;"
          % (", ".join("%+.2f" % v for v in whole), RHO_LINE, sum(1 for v in both if v < RHO_LINE), len(both)),
          "  transfer of tempo to the OTHER half: %s - %d of %d below the line." % (
              ", ".join("%+.2f" % v for v in xfer), sum(1 for v in xfer if v < RHO_LINE), len(xfer)),
          "  A leg where tempo tracks income per capital is a leg where the fast configs happen to be the good ones; tempo is a symptom of the",
          "  geometry (a tight take turns over faster and earns less per cycle, T-275.1), not a knob that buys money.",
          "ГРАНИЦА КОРПУСА: five legs on one tape and one recipe; a config's tempo is set by its geometry, so this is a statement about the pool,",
          "  not a proof that no objective built on tempo could work on a differently generated set."]
    return L


def run(out: str = None) -> list:
    summ, meta = {}, {}
    for sym in LEGS:
        rows, bounds, bad = rows_of_leg(sym)
        if len(rows) < 20:
            continue
        summ[sym] = leg_summary(rows)
        meta[sym] = {"n": len(rows), "skipped": bad}
    lines = build(summ, meta)
    if out:
        io.open(out + ".txt", "w", encoding="utf-8", newline="\n").write("\n".join(lines) + "\n")
        io.open(out + ".json", "w", encoding="utf-8", newline="\n").write(json.dumps({"legs": summ, "meta": meta}, ensure_ascii=False, indent=1) + "\n")
    return lines


def self_test() -> int:
    import rank_signal as RS
    # 30.4375 days is one month; an open end is taken from the leg's own bounds
    assert abs(months_of(None, None, 0.0, 49 * MONTH_S) - 49.0) < 1e-9
    assert abs(months_of(10 * MONTH_S, None, 0.0, 49 * MONTH_S) - 39.0) < 1e-9
    assert abs(months_of(None, 5 * MONTH_S, 0.0, 49 * MONTH_S) - 5.0) < 1e-9
    assert tempo(120, 4.0) == 30.0
    # a monotone relation reads +1, a reversed one -1
    assert abs(RS.spearman([1, 2, 3, 4], [10, 20, 30, 40]) - 1.0) < 1e-12
    assert abs(RS.spearman([1, 2, 3, 4], [40, 30, 20, 10]) + 1.0) < 1e-12
    # a synthetic leg: tempo built to track income per capital reads a high rho on the whole window and in both transfers
    rows = []
    for k in range(30):
        base = 1.0 + k
        rows.append({w: {"tempo": base + (0.1 if w == "b" else 0.0), "income": base * 10, "capital": 100.0, "ipc": base / 10.0, "trades": 10}
                     for w in ("whole", "a", "b")})
    s = leg_summary(rows)
    assert s["whole"]["rho_ipc"] > 0.99 and s["transfer_a_to_b"] > 0.99 and s["transfer_b_to_a"] > 0.99 and s["tempo_stable"] > 0.99, s
    assert s["best_ipc_tenth"]["tempo_median"] > s["whole"]["tempo_median"], s
    # and where tempo runs AGAINST income per capital the same figures read negative, and the fastest tenth earns least
    for k, r in enumerate(rows):
        for w in ("whole", "a", "b"):
            r[w]["ipc"] = (30 - k) / 10.0
    s2 = leg_summary(rows)
    assert s2["whole"]["rho_ipc"] < -0.99 and s2["transfer_a_to_b"] < -0.99 and s2["transfer_b_to_a"] < -0.99, s2
    assert s2["fastest_tenth"]["ipc_median"] < s2["best_ipc_tenth"]["tempo_median"], s2
    print("self-test OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--out", default=None, help="path without extension: writes .txt and .json")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    print("\n".join(run(a.out)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
