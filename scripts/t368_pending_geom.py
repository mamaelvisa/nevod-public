# -*- coding: utf-8 -*-
"""T-368 branch 2, ADVERSARIAL CHECK: where is the addon's price relative to
the price the basket actually closes at?

WHAT IT REFUTES. scripts/t368_pending.py assigns every take-profit basket
deeper than the gate the FULL f*h*profit, on the argument: "a basket closed by
TP must have crossed its breakeven A, therefore an addon at 0 < f <= 1 fired
GUARANTEED - that is not an estimate, it is a property of the closure."

The step is false. The take sits tp above the breakeven AT CLOSING TIME; the
addon sits at the breakeven AT GATE TIME. They are the same price only while
the basket opens no further knee. Every knee opened after the gate drags the
breakeven (and with it the take) DOWN, and once the drop outruns tp the basket
closes BELOW the addon's entry: the addon either never fills, or fills on a
bounce and loses. It cannot gain there.

WHAT THIS INSTRUMENT COMPUTES. Per card, from that card's OWN geometry, the
fraction of h*profit an addon placed at the gate-time breakeven can actually
capture on a basket that opened k more knees after the gate:

    factor(n, k) = (X_n / X_(n+k)) * ((A_n - A_(n+k) + tp_(n+k)) / tp_(n+k))

    first term : the addon's lot is h*X_n (the lot AT THE GATE), while the
                 basket's profit is earned on the FINAL lot X_(n+k);
    second term: the addon travels C - S = A_n - A_(n+k) + tp_(n+k), not the
                 whole tp the basket's own profit is measured over.

Offsets are counted DOWNWARD from knee 1 in pips, so price = p1 - offset and a
larger A means a lower price. factor(n, 0) == 1 exactly: for a basket that
never deepened the original identity is right.

A negative factor means the close is below the addon's entry. It is clipped to
zero, which makes the total an UPPER bound: an addon that filled on a bounce
and then lost is counted as if it had never filled.

WHY THE BOUND ERRS ON THE GENEROUS SIDE. Three omissions all push A_n further
ABOVE the close, i.e. make the true capture smaller than this:
  * costs. The breakeven the operator names carries accrued swap and
    commission (take_profit.py::level_without_loss_price), which for a buy
    raises A_n. Ignored here - the ladder is cost-free.
  * slippage. The engine anchors the next knee on the ACTUAL fill of the
    previous one (tick_core.py:2569) and overshoot accumulates downward, so
    real knees sit deeper than the designed ladder and A_(n+k) is lower.
  * the gap ladder. op_stop rungs can land further apart than the design
    step; deeper again.

LIMIT OF THE CORPUS: this is geometry. Whether price actually returned to A_n
is a path question no card can answer (cycles[] carries no prices) - that
needs the open-basket touch journal the reviewed report itself asks for. This
instrument bounds the GAIN side; what the addon does inside a hanging basket
stays unmeasured.

Run:
    python -X utf8 scripts/t368_pending_geom.py --self-test
    python -X utf8 scripts/t368_pending_geom.py --report
"""
import argparse
import collections
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.catalog import cardfile          # noqa: E402
from python_bridge.config import SupervisorConfig   # noqa: E402
from python_bridge.engine import tiers              # noqa: E402

POOL = [
    "T274_POOL_SELL_AUDCAD_PAD0p30",
    "T274_POOL_BUY_NZDUSD_PAD0p30",
    "T274_POOL_SELL_GBPCHF_PAD0p30",
    "T274_POOL_BUY_EURGBP_PAD0p30",
    "T274_POOL_SELL_EURCHF_PAD0p30",
]
STOP = np.datetime64("2026-07-01T00:00:00")
GATES = [2, 3, 4, 5, 6, 7, 8]


def ladder(s, depth):
    """(breakeven offset in pips below knee 1, total lot) for a depth-`depth`
    basket of settings `s`. Mirrors _lot_for_level's cap and rounding."""
    base = s.lots
    lots, offs, off = [], [], 0.0
    for lvl in range(1, depth + 1):
        if lvl == 1:
            lot = base
        else:
            lot = base * tiers.lot_multiplier(s, lvl)
            if s.max_lot != 0.0:
                lot = min(lot, s.max_lot * base)
            lot = max(round(lot, 2), 0.01)
            off += tiers.grid_step_pips(s, lvl - 1)
        lots.append(lot)
        offs.append(off)
    x = sum(lots)
    return sum(l * o for l, o in zip(lots, offs)) / x, x


def capture_factor(s, gate, k):
    """Fraction of h*profit an addon at the gate-time breakeven can capture on
    a basket that opened `k` more knees after the gate. Exactly 1.0 at k = 0."""
    if k == 0:
        return 1.0
    a1, x1 = ladder(s, gate)
    a2, x2 = ladder(s, gate + k)
    tpk = tiers.tp_pips(s, gate + k)
    if tpk <= 0:
        # the take sits ON the no-loss line: the basket's own profit is ~0 and
        # the addon stands above it
        return 0.0
    return (x1 / x2) * ((a1 - a2 + tpk) / tpk)


def collect(limit=None):
    rep = collections.defaultdict(float)
    hon = collections.defaultdict(float)
    cer = collections.defaultdict(float)
    fills_rep = collections.Counter()
    fills_hon = collections.Counter()
    per_leg = collections.defaultdict(lambda: collections.defaultdict(float))
    per_leg_rep = collections.defaultdict(lambda: collections.defaultdict(float))
    n_cards = 0
    for name in POOL:
        paths = cardfile.card_paths(os.path.join(ROOT, "run_catalog", name))
        if limit:
            paths = paths[:limit]
        for p in paths:
            doc = cardfile.read_json(p)
            pay = doc.get("payload") or doc
            if not pay.get("cycles"):
                continue
            n_cards += 1
            sc = SupervisorConfig(**doc["config"])
            fac = {}
            for side in ("buy", "sell"):
                s = sc.static_engine_settings(side, STOP)
                top = min(s.max_open_orders, 20)
                fac[side] = {(n, k): capture_factor(s, n, k)
                             for n in GATES for k in range(0, max(0, top - n) + 1)}
            for c in pay["cycles"]:
                if c.get("close_reason") != "tp":
                    continue
                lvl = c.get("levels") or 0
                pr = float(c.get("profit") or 0.0)
                side = "buy" if (c.get("direction") or 0) > 0 else "sell"
                for n in GATES:
                    if lvl < n:
                        continue
                    f = fac[side].get((n, lvl - n), 0.0)
                    rep[n] += pr
                    per_leg_rep[name][n] += pr
                    fills_rep[n] += 1
                    if lvl == n:
                        cer[n] += pr
                    if f > 0.0:
                        hon[n] += pr * f
                        per_leg[name][n] += pr * f
                        fills_hon[n] += 1
    return {"cards": n_cards, "rep": rep, "hon": hon, "cer": cer,
            "fills_rep": fills_rep, "fills_hon": fills_hon,
            "per_leg": per_leg, "per_leg_rep": per_leg_rep}


def report(d):
    L = []
    L.append("T-368 branch 2, adversarial check: the addon's entry vs the basket's close")
    L.append("=" * 100)
    L.append("cards read: %d" % d["cards"])
    L.append("")
    L.append("Money is summed the way the reviewed report sums it, to stay comparable;")
    L.append("both totals carry the same defect - five symbols and a hundred mutually")
    L.append("exclusive configs each are added up as though they were one account.")
    L.append("")
    L.append("%-6s %14s %14s %14s %9s %12s %12s" % (
        "gate", "report A, $", "geom cap, $", "k=0 only, $", "cap/rep",
        "fills report", "fills geom"))
    for n in GATES:
        r, h = d["rep"][n], d["hon"][n]
        L.append("%-6d %14.0f %14.0f %14.0f %9.2f %12d %12d" % (
            n, r, h, d["cer"][n], (h / r) if r else float("nan"),
            d["fills_rep"][n], d["fills_hon"][n]))
    L.append("")
    L.append("'fills geom' counts only baskets whose close is ABOVE the addon's entry.")
    L.append("Everywhere else the addon cannot gain: it either never fills, or fills on")
    L.append("a bounce and loses. The reviewed report counts all of them as gains.")
    L.append("")
    L.append("%-32s %12s %12s %12s %12s" % (
        "leg", "g2 report", "g2 geom", "g8 report", "g8 geom"))
    for name in POOL:
        L.append("%-32s %12.0f %12.0f %12.0f %12.0f" % (
            name, d["per_leg_rep"][name][2], d["per_leg"][name][2],
            d["per_leg_rep"][name][8], d["per_leg"][name][8]))
    L.append("")
    return "\n".join(L) + "\n"


def _synthetic(mult, step, tp, max_open=15, lots=0.01):
    from python_bridge.engine.settings import EngineSettings
    return EngineSettings(grid_step=step, take_proffit=tp, multi_lots_factor=mult,
                          lots=lots, max_open_orders=max_open)


def self_test():
    bad = []

    # 1. k = 0 is the identity: an addon at the breakeven of a basket that
    #    never deepens captures h*profit exactly.
    s = _synthetic(mult=2.0, step=30, tp=10)
    for n in (2, 4, 8):
        if abs(capture_factor(s, n, 0) - 1.0) > 1e-12:
            bad.append("factor(n=%d, k=0) must be exactly 1.0, got %.12f"
                       % (n, capture_factor(s, n, 0)))

    # 2. Checked against a DIRECT price computation, not against the same
    #    formula: build the ladder in prices, put the addon at the gate
    #    breakeven, divide its money by the basket's.
    p1, pip = 1.20000, 0.0001
    for n, k in ((3, 1), (4, 2), (5, 3)):
        a1, x1 = ladder(s, n)
        a2, x2 = ladder(s, n + k)
        tpk = tiers.tp_pips(s, n + k)
        entry = p1 - a1 * pip                  # addon price = gate-time breakeven
        close = p1 - (a2 - tpk) * pip          # basket take after k more knees
        addon = x1 * (close - entry)           # addon carries the lot AT THE GATE
        basket = x2 * tpk * pip                # basket profit on the FINAL lot
        direct = addon / basket
        if abs(direct - capture_factor(s, n, k)) > 1e-9:
            bad.append("factor disagrees with a direct price computation at "
                       "n=%d k=%d: direct=%.9f factor=%.9f"
                       % (n, k, direct, capture_factor(s, n, k)))

    # 3. One extra knee already costs the addon part of the take, and on a
    #    2.0 martingale with a 30-pip step every depth past the gate puts the
    #    close BELOW the addon's entry - the capture is negative throughout.
    #    (It is NOT monotone in k: past k = 1 the lot ratio X_n/X_(n+k) falls
    #    faster than the price gap grows, so the ratio bends back up. Asserted
    #    as it measures, not as it feels - the first draft of this test
    #    asserted monotonicity and was wrong.)
    seq = [capture_factor(s, 4, k) for k in range(0, 5)]
    if not seq[1] < seq[0]:
        bad.append("one extra knee must cost the addon part of the take: "
                   "%.3f -> %.3f" % (seq[0], seq[1]))
    if not all(v < 0.0 for v in seq[1:]):
        bad.append("on a 2.0 martingale with a 30-pip step every depth past "
                   "the gate must close BELOW the addon's entry, got %s"
                   % ["%.3f" % v for v in seq])

    # 4. PLANTED BREAK - the exact error this check was written to catch, and
    #    the one its author made on the first pass: the travelled distance
    #    with its sign flipped (C - S read as S - C). It must move the numbers.
    real = globals()["capture_factor"]

    def flipped(s, gate, k):
        if k == 0:
            return 1.0
        a1, x1 = ladder(s, gate)
        a2, x2 = ladder(s, gate + k)
        tpk = tiers.tp_pips(s, gate + k)
        if tpk <= 0:
            return 0.0
        return (x1 / x2) * ((a2 - tpk - a1) / tpk)     # sign flipped

    globals()["capture_factor"] = flipped
    try:
        seq_bad = [capture_factor(s, 4, k) for k in range(0, 5)]
    finally:
        globals()["capture_factor"] = real
    if seq_bad[1:] == seq[1:]:
        bad.append("self-test is blind: the flipped-sign factor produced the "
                   "same numbers as the real one")

    # 5. THE MECHANISM: it is the race between the breakeven drop and the
    #    take. A step far smaller than tp leaves the addon in profit after a
    #    knee; a step far larger than tp buries it. Both on the same ladder
    #    shape, so only the step moves.
    tight = capture_factor(_synthetic(mult=1.0, step=2, tp=10), 4, 1)
    wide = capture_factor(_synthetic(mult=1.0, step=60, tp=10), 4, 1)
    if not tight > 0.0:
        bad.append("a 2-pip step against a 10-pip take must leave the addon "
                   "in profit after one knee, got %.3f" % tight)
    if not wide < 0.0:
        bad.append("a 60-pip step against a 10-pip take must bury the addon "
                   "after one knee, got %.3f" % wide)

    # 6. Cards are *.json.gz as often as *.json - a bare glob is the trap.
    probe = os.path.join(ROOT, "run_catalog", POOL[0])
    if os.path.isdir(probe) and len(cardfile.card_paths(probe)) == 0:
        bad.append("cardfile found no cards in %s" % probe)

    for b in bad:
        print("BAD: %s" % b)
    if not bad:
        print("[t368-geom] self-test passed: k=0 identity, agreement with a direct "
              "price computation, step-vs-take mechanism, planted sign flip caught")
    return 1 if bad else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    if getattr(a, "self_test"):
        return self_test()
    if a.report:
        print(report(collect(limit=(a.limit or None))))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
