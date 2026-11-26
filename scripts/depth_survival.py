# -*- coding: utf-8 -*-
"""T67: the preflop table of the grid - P(close) and EV by ladder depth.

THE OPERATOR'S QUESTION (2026-08-12), and it is the right one to ask:
pocket aces win ~80% preflop and are therefore +EV; if a basket that
reached 3 knees closes by take-profit in 80% of cases, and a 4th knee
opens rarely, is that not an edge?

The analogy has one hidden feature that does not carry over. With aces you
win 80% of the time and, when you lose, you lose ONE BET - the loss is
bounded and comparable to the win. In a grid the win is a take-profit and
the loss is however far the ladder runs before it drowns: the typical
quarter of the frozen gold config earns 1 671 and the bad one takes 43 350
away, a ratio of 26 to 1. At that ratio 80% is not an edge, it is a
catastrophe: break-even needs p > 26/27 = 96.3%. And the grid ALREADY wins
more often than that - 47 271 cycles, 100% of closes by take-profit - while
summing to -39 491 over 17 real quarters. So a hit rate by depth cannot be
read on its own; it has to be multiplied by what is won and what is lost.

That multiplication is what this script does. Per depth k it reports:
  * how many baskets ever reached k, and P(reach k+1 | reached k) - the
    "a 4th knee opens rarely" number, measured;
  * P(closes by TP | reached k) - the operator's preflop odds;
  * the average take when it closes and the average carry when it does not;
  * EV per basket that reached k - the only column that decides anything.

Cycles come from saved catalog cards (config + cycles[] with levels,
closed, profit), so this costs no engine time. Cards of MANY configs of one
symbol are pooled deliberately: the question is structural - does depth
predict closure - not "how good is this config".

    python -X utf8 scripts/depth_survival.py run_catalog/T42_XAUUSD_1M
    python -X utf8 scripts/depth_survival.py run_catalog/T3_EURCAD --max-cards 150
"""
from __future__ import annotations

import argparse
import collections
import glob
import json
import os
import statistics as st
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def collect(paths, max_cards: int):
    """(cycles, cards_used) - every basket as (levels, closed, profit)."""
    out = []
    used = 0
    for p in paths:
        if used >= max_cards:
            break
        try:
            doc = json.load(open(p, encoding="utf-8"))
        except Exception:                                   # noqa: BLE001
            continue
        got = False
        for tr in (doc.get("test_runs") or []):
            m = tr.get("metrics", tr)
            for c in (m.get("cycles") or []):
                lv = c.get("levels")
                if lv is None:
                    continue
                out.append((int(lv), bool(c.get("closed")),
                            float(c.get("profit") or 0.0)))
                got = True
        if got:
            used += 1
    return out, used


def table(cycles):
    """P(close), P(deeper) and EV for every depth actually observed."""
    by_depth = collections.defaultdict(list)
    for lv, closed, profit in cycles:
        by_depth[lv].append((closed, profit))
    depths = sorted(by_depth)
    if not depths:
        return []
    top = depths[-1]
    rows = []
    for k in range(1, top + 1):
        reached = [(c, p) for lv in range(k, top + 1) for (c, p) in by_depth.get(lv, [])]
        if not reached:
            continue
        deeper = sum(len(by_depth.get(lv, [])) for lv in range(k + 1, top + 1))
        closed = [p for c, p in reached if c]
        hung = [p for c, p in reached if not c]
        n = len(reached)
        ev = (sum(closed) + sum(hung)) / n
        rows.append({
            "depth": k,
            "reached": n,
            "p_deeper": round(deeper / n, 4),
            "p_closed": round(len(closed) / n, 4),
            "avg_take": round(st.mean(closed), 2) if closed else 0.0,
            "avg_carry": round(st.mean(hung), 2) if hung else 0.0,
            "worst_carry": round(min(hung), 2) if hung else 0.0,
            "ev_per_basket": round(ev, 2),
        })
    return rows


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("catalog", nargs="+", help="каталог(и) с карточками")
    ap.add_argument("--max-cards", type=int, default=250)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()

    paths = []
    for cat in a.catalog:
        paths += sorted(glob.glob(os.path.join(cat, "*.json")))
        paths += sorted(glob.glob(os.path.join(cat, "*", "*.json")))
    paths = [p for p in paths if os.path.basename(p) not in
             ("wf_state.json", "quarters.json", "arms.json", "runs.json")]
    print(f"карточек найдено {len(paths)}, беру до {a.max_cards}", flush=True)
    cycles, used = collect(paths, a.max_cards)
    print(f"карточек с циклами {used}, корзин {len(cycles):,}", flush=True)
    if not cycles:
        print("циклов нет - нечего считать")
        return 2

    rows = table(cycles)
    lines = ["",
             "колено   дошло  P(глубже)  P(закр по TP)   средний тейк   средний висяк   худший висяк      EV",
             ]
    for r in rows:
        lines.append(
            f"{r['depth']:>6} {r['reached']:>7} {r['p_deeper']:>10.1%} "
            f"{r['p_closed']:>14.2%} {r['avg_take']:>14.2f} "
            f"{r['avg_carry']:>15.2f} {r['worst_carry']:>14.2f} {r['ev_per_basket']:>9.2f}")
    lines.append("")
    lines.append("КАК ЧИТАТЬ. P(закр по TP) - это и есть «префлоп-шансы» корзины,")
    lines.append("дошедшей до этого колена. Но ставку решает не она, а EV: тейк")
    lines.append("мал и ограничен, а висяк не ограничен ничем. Колено, на котором")
    lines.append("EV становится отрицательным, - это и есть место, где лестница")
    lines.append("перестаёт окупать собственную глубину.")
    text = "\n".join(lines)
    print(text, flush=True)

    out_dir = a.out or os.path.join(ROOT, "run_catalog", "T67_DEPTH_SURVIVAL")
    os.makedirs(out_dir, exist_ok=True)
    tag = os.path.basename(a.catalog[0].rstrip("/\\"))
    json.dump({"catalogs": a.catalog, "cards_used": used,
               "baskets": len(cycles), "rows": rows},
              open(os.path.join(out_dir, f"{tag}.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    with open(os.path.join(out_dir, f"report_{tag}.txt"), "w", encoding="utf-8") as f:
        f.write(text + "\n")
    print(f"-> {out_dir}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
