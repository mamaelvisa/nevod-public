# -*- coding: utf-8 -*-
"""T-134, step 1 (free): closing hazard by basket AGE, from ready cards.

WHY. T-134 proposes cutting the required profit by TIME in market. The step-1
question named in the task's accept: is there a BREAK after which waiting
stops paying - i.e. does the conditional closing intensity FALL with the
basket's age? If the lifetime is memoryless (flat per-hour hazard), a
time-decayed take degenerates into "just a smaller take" and the task closes
into T-132 without a single run.

METHOD, and the three traps it dodges (two bought this same week, one caught
by this instrument's own first draft):
  * MIXTURE: an aggregate over a catalog flattens/bends hazard by construction
    (survivors are increasingly the slow configs). Everything here is computed
    PER CONFIG (per card); the report shows the median and the spread across
    configs, never just the pool.
  * CENSORING: a basket still open at the window end (closed=false) is not a
    slow closure, it is a censored observation. It contributes exposure up to
    its censor age and never an event.
  * BAND WIDTH: the age bands widen geometrically, so P(close in band) rises
    with age even for a memoryless process. The first draft printed exactly
    that and read as "hazard rises". The honest quantity is an
    occurrence/exposure RATE: events per basket-HOUR at risk inside the band.

What the cards CANNOT answer, said up front: they carry only the FINAL depth
of a basket, not its depth at age t. The depth-time link is approximated by
final-depth buckets; for the shallow bucket this is clean in one direction -
a basket whose FINAL level is <= 2 was at depth <= 2 its whole life - but the
risk set omits baskets that were shallow at age t and deepened later
(deepening time is not recorded), so the shallow-bucket rate is the closing
rate of never-deepeners, not of "currently shallow" baskets.

    python -X utf8 scripts/t134_lifetime_from_cards.py --self-test
    python -X utf8 scripts/t134_lifetime_from_cards.py --cards run_catalog/T58_EURCHF/fold8_IS
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import statistics as st
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)

#: age band edges, hours (last band open-ended)
BANDS = [0, 6, 12, 24, 48, 96, 192, 384, 768]

#: a config contributes to a band only with this many baskets at risk -
#: below that the per-config rate is noisier than any effect measured here
MIN_RISK = 20

#: "ancient" = lived at least a week; "shallow" = final depth <= 2 knees
ANCIENT_H = 168.0
SHALLOW_LVL = 2

#: final-depth buckets for the depth-conditioned view
DEPTH_BUCKETS = [(1, 2), (3, 7), (8, 99)]


def load_cards(cards_dir: str) -> list:
    """One record per card: [(lifetime_h, levels, profit, closed), ...]."""
    out = []
    for p in cardfile.card_paths(os.path.join(ROOT, cards_dir)) + cardfile.card_paths(os.path.join(ROOT, cards_dir, "*")):
        if os.path.basename(p).startswith("_"):
            continue
        try:
            doc = cardfile.read_json(p)
        except (OSError, ValueError):
            continue
        runs = doc.get("test_runs") or []
        if not runs:
            continue
        cyc = runs[0].get("cycles")
        if not isinstance(cyc, list) or not cyc:
            continue
        rows = []
        for c in cyc:
            if not isinstance(c, dict) or c.get("lifetime_hours") is None:
                continue
            rows.append((float(c["lifetime_hours"]),
                         int(c.get("levels") or 0),
                         float(c.get("profit") or 0.0),
                         bool(c.get("closed"))))
        if rows:
            out.append(rows)
    return out


def rates_per_config(rows: list) -> list:
    """Life table per band: (events, at_risk, exposure_h, rate_per_h|None)."""
    out = []
    for i, lo in enumerate(BANDS):
        hi = BANDS[i + 1] if i + 1 < len(BANDS) else float("inf")
        at_risk = 0
        exposure = 0.0
        events = 0
        for t, _l, _p, c in rows:
            if t < lo:
                continue
            at_risk += 1
            exposure += min(t, hi) - lo
            if c and t < hi:
                events += 1
        rate = (events / exposure) if (at_risk >= MIN_RISK and exposure > 0) \
            else None
        out.append((events, at_risk, exposure, rate))
    return out


def early_late_ratio(rows: list, early_hi: float = 24.0,
                     late_lo: float = 192.0):
    """(late_rate / early_rate) per config, exposure-based; None if thin."""
    e_ev = sum(1 for t, _l, _p, c in rows if c and t < early_hi)
    e_exp = sum(min(t, early_hi) for t, _l, _p, _c in rows)
    late = [(t, c) for t, _l, _p, c in rows if t >= late_lo]
    l_ev = sum(1 for t, c in late if c)
    l_exp = sum(t - late_lo for t, _c in late)
    if len(rows) < MIN_RISK or len(late) < MIN_RISK or not e_ev or l_exp <= 0:
        return None
    e_rate = e_ev / e_exp
    l_rate = l_ev / l_exp
    return l_rate / e_rate if e_rate else None


def _fmt_rate(r) -> str:
    return f"{100.0 * r:7.3f}" if r is not None else "      -"


def _band_label(i: int) -> str:
    hi = BANDS[i + 1] if i + 1 < len(BANDS) else None
    return f"{BANDS[i]:>4}..{hi}" if hi else f"{BANDS[i]:>4}+"


def report(cards_dir: str) -> int:
    cards = load_cards(cards_dir)
    if not cards:
        print(f"ОТКАЗ: в {cards_dir} нет карточек с lifetime_hours в cycles")
        return 2
    n_b = sum(len(r) for r in cards)
    n_cens = sum(1 for r in cards for row in r if not row[3])
    print("=" * 72)
    print(f"ВОЗРАСТНАЯ ИНТЕНСИВНОСТЬ ЗАКРЫТИЯ, {cards_dir}")
    print("=" * 72)
    print(f"карточек {len(cards)}, корзин {n_b}, из них цензурировано "
          f"(открыты на конце окна) {n_cens}")

    rates = [rates_per_config(r) for r in cards]
    print("\nЗакрытий на 100 корзино-часов экспозиции - ПО КОНФИГАМ:")
    print("  полоса, ч        конфигов   медиана   мин..макс")
    for i in range(len(BANDS)):
        vals = [rt[i][3] for rt in rates if rt[i][3] is not None]
        if not vals:
            continue
        print(f"  {_band_label(i):<14} {len(vals):>8}   "
              f"{_fmt_rate(st.median(vals))}   "
              f"{100 * min(vals):.3f}..{100 * max(vals):.3f}")

    ratios = [early_late_ratio(r) for r in cards]
    ratios = [x for x in ratios if x is not None]
    falls = sum(1 for x in ratios if x < 0.5)
    rises = sum(1 for x in ratios if x > 1.5)
    flats = len(ratios) - falls - rises
    print(f"\nИЗЛОМ ПО КОНФИГАМ (интенсивность после 192 ч против первых 24 ч, "
          f"на корзино-час):")
    med = st.median(ratios) if ratios else None
    print(f"  конфигов с достаточной выборкой {len(ratios)}: падает (< 0.5x) "
          f"у {falls}, плоско у {flats}, растёт (> 1.5x) у {rises}; "
          f"медиана отношения {med if med is None else round(med, 3)}")

    print("\nТА ЖЕ ИНТЕНСИВНОСТЬ ВНУТРИ ВЕДРА ФИНАЛЬНОЙ ГЛУБИНЫ "
          "(медиана по конфигам, закрытий на 100 корзино-часов):")
    print("  полоса, ч      " + "".join(f"  колен {lo}-{hi:<3}"
                                        for lo, hi in DEPTH_BUCKETS))
    for i in range(len(BANDS)):
        cells = []
        for lo_l, hi_l in DEPTH_BUCKETS:
            vals = []
            for r in cards:
                sub = [x for x in r if lo_l <= x[1] <= hi_l]
                rt = rates_per_config(sub)
                if rt[i][3] is not None:
                    vals.append(rt[i][3])
            cells.append(_fmt_rate(st.median(vals)) if vals else "      -")
        if all(c.strip() == "-" for c in cells):
            continue
        print(f"  {_band_label(i):<14}" + "   ".join(cells))

    print("\nВРЕМЯ ЖИЗНИ ПО ФИНАЛЬНОЙ ГЛУБИНЕ (медиана по конфигам медиан, ч):")
    buckets = [(1, 1), (2, 2), (3, 4), (5, 7), (8, 99)]
    for lo, hi in buckets:
        per_cfg, share = [], []
        for r in cards:
            ts = [t for t, l, _p, _c in r if lo <= l <= hi]
            if len(ts) >= 5:
                per_cfg.append(st.median(ts))
                share.append(len(ts) / len(r))
        if not per_cfg:
            continue
        lab = f"{lo}" if lo == hi else f"{lo}-{hi}"
        print(f"  колен {lab:<4} конфигов {len(per_cfg):>3}  медиана "
              f"{st.median(per_cfg):8.1f}  разброс {min(per_cfg):.1f}.."
              f"{max(per_cfg):.1f}  (доля корзин, медиана {st.median(share):.2f})")

    print(f"\nМЕЛКИЕ, НО ДРЕВНИЕ (колен <= {SHALLOW_LVL}, возраст >= "
          f"{ANCIENT_H:.0f} ч) - ПО КОНФИГАМ:")
    shares = []
    for r in cards:
        anc = [x for x in r if x[1] <= SHALLOW_LVL and x[0] >= ANCIENT_H]
        shares.append(len(anc) / len(r))
    print(f"  доля таких корзин: медиана {st.median(shares):.4f}, "
          f"разброс {min(shares):.4f}..{max(shares):.4f}")
    print("\n  Карточки несут ФИНАЛЬНУЮ глубину: 'мелкая и древняя' здесь - "
          "корзина, которая так и не углубилась.")
    return 0


def self_test() -> int:
    """Arithmetic of the exposure-based life table, not the engine."""
    rows = [(3, 1, 1.0, True), (3, 2, 1.0, True), (9, 1, 1.0, True),
            (30, 3, 5.0, True), (500, 2, -9.0, False)]
    rt = rates_per_config(rows)
    ev, rk, exp_h, rate = rt[0]                      # 0..6: exposure 3+3+6+6+6
    assert (ev, rk, exp_h) == (2, 5, 24.0), rt[0]
    assert rate is None, "MIN_RISK must suppress the thin rate"
    ev, rk, exp_h, _ = rt[1]                         # 6..12: t>=6 are 9,30,500
    assert (ev, rk, exp_h) == (1, 3, 15.0), rt[1]
    ev, rk, exp_h, _ = rt[7]                         # 384..768: censored only
    assert (ev, rk, exp_h) == (0, 1, 116.0), rt[7]
    assert sum(e for e, _r, _x, _h in rt) == 4       # censored is never an event
    # rate arithmetic without the MIN_RISK guard: 20+ identical baskets
    many = [(3, 1, 1.0, True)] * 30
    rt = rates_per_config(many)
    assert abs(rt[0][3] - 30 / 90.0) < 1e-12, rt[0]  # 30 events / 90 basket-h
    # early/late ratio: memoryless-ish synthetic stays near 1
    import random
    rnd = random.Random(7)
    mem = [(rnd.expovariate(1 / 100.0), 1, 1.0, True) for _ in range(4000)]
    r = early_late_ratio(mem)
    assert r is not None and 0.8 < r < 1.25, r
    print("самопроверка t134_lifetime_from_cards: OK")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cards", action="append",
                    default=None, help="каталог карточек; можно несколько раз")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    dirs = a.cards or ["run_catalog/T58_EURCHF/fold8_IS",
                       "run_catalog/T40A_EURCAD/fold6_IS"]
    rc = 0
    for d in dirs:
        rc = max(rc, report(d))
        print()
    return rc


if __name__ == "__main__":
    sys.exit(main())
