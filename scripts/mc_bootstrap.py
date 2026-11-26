# -*- coding: utf-8 -*-
"""T4 of the robustness program (user 2026-08-04): Monte-Carlo block
bootstrap of the bankroll walk from ALREADY-COLLECTED epoch cards.

One historical trajectory is n=1: "reserve 468 buy-ins" or "0 ruins in 50
months" may be a property of the PATH, not the strategy. Resampling
epoch-blocks (preserving intra-block clustering: volatility regimes bunch
ruins together) gives the DISTRIBUTION of drawdown and of P(bankroll ruin
| reserve R).

Block = consecutive epochs spanning ~--block-days calendar days (circular
bootstrap: blocks drawn with replacement until the resample matches the
original epoch count). Cards with < 30 epochs are skipped (capped
finalists need cycle-level series - rerun them with the driver's
--dump-cycles when added).

  python -X utf8 scripts/mc_bootstrap.py --cards "st80_ml4_tp95_d*_w2507" \
      --reserves 10,20,50,100 --n 2000
"""
from __future__ import annotations

import argparse
import glob
import json
import os

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATALOG = os.path.join(ROOT, "run_catalog", "XAU_KAMIKAZE")


def load_card(path: str):
    """Event series for the bankroll walk. Prefers cycle-level granularity
    (cycles_dump, KMK_DUMP_CYCLES reruns): events = +cycle profit at close
    time, -deposit at each ruined epoch's end (unswept remainder ~0 under
    continuous kopilka sweep). Falls back to epoch-level nets."""
    card = json.load(open(path, encoding="utf-8"))
    eps = card.get("epochs") or []
    dep = float(card.get("deposit", 10_000.0))
    dump = card.get("cycles_dump")
    if dump:
        ev = [(t, float(p)) for t, p in dump]
        ev += [(e["end"][:19], -dep) for e in eps if e["so"]]
        ev.sort()
        net = np.array([p for _t, p in ev])
        t0 = np.datetime64(ev[0][0])
        tsec = np.array([(np.datetime64(t) - t0) / np.timedelta64(1, "s")
                         for t, _p in ev])
        days = np.diff(tsec, prepend=0.0) / 86400.0
        return card, dep, net, np.maximum(days, 1e-6)
    net = np.array([e["banked"] - dep +
                    (0.0 if e["so"] else e["active_left"]) for e in eps])
    days = np.array([max(e["hours"], 0.01) for e in eps]) / 24.0
    return card, dep, net, days


def make_blocks(net: np.ndarray, days: np.ndarray, block_days: float):
    blocks, cur, acc = [], [], 0.0
    for i in range(len(net)):
        cur.append(i)
        acc += days[i]
        if acc >= block_days:
            blocks.append(np.array(cur))
            cur, acc = [], 0.0
    if cur:
        blocks.append(np.array(cur))
    return blocks


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cards", required=True,
                    help="card glob under run_catalog/XAU_KAMIKAZE")
    ap.add_argument("--reserves", default="10,20,50,100,200",
                    help="reserve grid in BUY-INS for P(ruin)")
    ap.add_argument("--n", type=int, default=2000)
    ap.add_argument("--block-days", type=float, default=21.0)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    reserves = [float(x) for x in args.reserves.split(",")]
    rng = np.random.default_rng(args.seed)

    for path in sorted(glob.glob(os.path.join(CATALOG, args.cards + ".json"))):
        card, dep, net, days = load_card(path)
        name = os.path.basename(path)[:-5]
        if len(net) < 30:
            print(f"{name}: only {len(net)} epochs - skipped (needs "
                  f"cycle-level series)")
            continue
        blocks = make_blocks(net, days, args.block_days)
        n_target = len(net)
        hist_dd = np.empty(args.n)
        hist_term = np.empty(args.n)
        for k in range(args.n):
            idx = []
            while len(idx) < n_target:
                idx.extend(blocks[rng.integers(len(blocks))])
            take = np.array(idx[:n_target])
            walk = np.cumsum(net[take])
            hist_dd[k] = -min(0.0, float(np.min(walk - np.maximum.accumulate(
                np.concatenate(([0.0], walk[:-1]))))))
            hist_term[k] = walk[-1]
        dd_bi = hist_dd / dep
        print(f"\n{name}: {len(net)} epochs, {len(blocks)} blocks x "
              f"~{args.block_days:g}d, {args.n} resamples "
              f"(hist reserve={card.get('summary', {}).get('reserve_buyins', '?')} buy-ins)")
        print(f"  maxDD buy-ins: p50={np.percentile(dd_bi, 50):7.0f}  "
              f"p90={np.percentile(dd_bi, 90):7.0f}  "
              f"p99={np.percentile(dd_bi, 99):7.0f}")
        print(f"  terminal net $: p10={np.percentile(hist_term, 10) / 100:8.0f}  "
              f"p50={np.percentile(hist_term, 50) / 100:8.0f}  "
              f"p90={np.percentile(hist_term, 90) / 100:8.0f}  (real cents-$)")
        line = "  P(ruin|reserve): "
        for r in reserves:
            p = float(np.mean(dd_bi >= r))
            line += f"R={r:g}: {p * 100:5.1f}%  "
        print(line)


if __name__ == "__main__":
    main()
