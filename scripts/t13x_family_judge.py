# -*- coding: utf-8 -*-
"""Judge for the exit-rule family sweeps (T-132 / T-131 / T-133).

All three sweeps write into the shared T101_GUARD_* runs.json files (one per
config of the T-102 ten), so one judge serves them all. Per config and arm it
computes the three quantities the tasks' accept clauses name:

  * hang quarters (hang = liq - net < -1 USD, config_ab's own convention);
  * median quarterly net_liq - the price coordinate;
  * income_per_floor = median net_liq / |worst worst_floating over quarters| -
    income per unit of own capital (the floor is the config-arm's own, not a
    shared one: T-024's lesson about floors from someone else's sample).

The verdict is SIGN BY CONFIGS against base_il and against k13 - the sum at
alpha ~1.35 is one tail draw, not an estimator. A config-arm with missing
quarters relative to its census is skipped LOUDLY, never silently padded.

    python -X utf8 scripts/t13x_family_judge.py --arms tp_r035 tp_r050 tp_r075 tp_r100 tp_r150
    python -X utf8 scripts/t13x_family_judge.py --arms noloss8 noloss11 noloss14
    python -X utf8 scripts/t13x_family_judge.py --self-test
"""
from __future__ import annotations

import argparse
import json
import os
import statistics as st
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CONFIGS = [
    ("AUDUSD", "7c0a3368"), ("GBPUSD", "be76e259"),
    ("AUDUSD", "9dfdd010"), ("GBPUSD", "629814ed"),
    ("AUDUSD", "13e93eed"), ("GBPUSD", "dbd3f158"),
    ("AUDUSD", "2f43f7b2"), ("GBPUSD", "0359d09e"),
    ("AUDUSD", "e7410651"), ("GBPUSD", "0890be95"),
]
EXPECT = {"AUDUSD": 18, "GBPUSD": 16}


def out_dir(run_id: str) -> str:
    return ("run_catalog/T101_GUARD_MINI" if run_id == "7c0a3368"
            else f"run_catalog/T101_GUARD_{run_id}")


def arm_stats(rows: list, arm: str, n_expect: int):
    """(hangs, median net_liq, income_per_floor, n, trades_median, floor).

    `floor` is returned so the caller can SHOW both halves of income/floor:
    the ratio rises just as happily when the denominator shrinks, and a
    floor lever then reads as an income lever (CLAUDE.md, 2026-08-26)."""
    rs = [r for r in rows if r.get("arm") == arm and r.get("error") is None]
    if len(rs) < n_expect:
        return None
    nl = [r["net_profit_liquidation"] for r in rs]
    wf = [r["worst_floating"] for r in rs if r.get("worst_floating") is not None]
    hangs = sum(1 for r in rs if (r.get("hang") or 0) < -1)
    med = st.median(nl)
    floor = abs(min(wf)) if wf else None
    ipf = (med / floor) if floor else None
    tr = st.median([r["trades"] for r in rs if r.get("trades") is not None])
    return hangs, med, ipf, len(rs), tr, floor


def paired_counts(rows: list, arm: str, ref: str):
    """Window-by-window: (won, lost, tied, hang_lost, hang_gained, n).

    THE VERDICT COORDINATE. Unpaired medians and the paired sign can point
    opposite ways - a lever that loses small and wins big raises the median
    while losing most windows (measured on mts14400: median better in 9
    configs of 10, yet 71 windows won against 99 lost). Hangs are counted
    as DISCORDANT PAIRS, not as a difference of two totals, for the same
    reason: the totals hide how many hangs the arm created."""
    a = {tuple(r["window"]): r for r in rows
         if r.get("arm") == arm and r.get("error") is None}
    b = {tuple(r["window"]): r for r in rows
         if r.get("arm") == ref and r.get("error") is None}
    won = lost = tied = h_lost = h_gained = 0
    keys = sorted(set(a) & set(b))
    for k in keys:
        x, y = a[k]["net_profit_liquidation"], b[k]["net_profit_liquidation"]
        if x > y:
            won += 1
        elif x < y:
            lost += 1
        else:
            tied += 1
        hx = (a[k].get("hang") or 0) < -1
        hy = (b[k].get("hang") or 0) < -1
        if hy and not hx:
            h_lost += 1
        if hx and not hy:
            h_gained += 1
    return won, lost, tied, h_lost, h_gained, len(keys)


def sign_table(per_cfg: dict, arms: list, ref: str):
    """Sign counts of each arm against `ref` on the three coordinates."""
    out = {}
    for arm in arms:
        h = m = i = n = 0
        he = 0
        for stats in per_cfg.values():
            a, r = stats.get(arm), stats.get(ref)
            if a is None or r is None:
                continue
            n += 1
            if a[0] < r[0]:
                h += 1
            elif a[0] == r[0]:
                he += 1
            if a[1] > r[1]:
                m += 1
            if a[2] is not None and r[2] is not None and a[2] > r[2]:
                i += 1
        out[arm] = (h, he, m, i, n)
    return out


def report(arms: list) -> int:
    per_cfg = {}
    per_paired = {}
    all_arms = ["base_il", "k13"] + arms
    for sym, rid in CONFIGS:
        p = os.path.join(ROOT, out_dir(rid), "runs.json")
        try:
            rows = json.load(open(p, encoding="utf-8"))
        except OSError:
            print(f"{rid}: НЕТ runs.json - конфиг пропущен")
            continue
        stats = {}
        for arm in all_arms:
            s = arm_stats(rows, arm, EXPECT[sym])
            if s is None:
                print(f"{rid}: плечо {arm} НЕПОЛНОЕ - пара пропущена")
            stats[arm] = s
        per_cfg[rid] = stats
        per_paired[rid] = {a: paired_counts(rows, a, "base_il")
                           for a in all_arms if a != "base_il"}

    print("конфиг      плечо      висяк/кв   мед.нетликв        ПОЛ  "
          "доход/пол   мед.сделок")
    for rid, stats in per_cfg.items():
        for arm in all_arms:
            s = stats.get(arm)
            if s is None:
                continue
            hangs, med, ipf, n, tr, floor = s
            ipf_s = f"{ipf:9.4f}" if ipf is not None else "        -"
            fl_s = f"{floor:10.0f}" if floor is not None else "         -"
            print(f"{rid:<10}  {arm:<9} {hangs:>4}/{n:<3} {med:>12.1f} "
                  f"{fl_s} {ipf_s} {tr:>11.0f}")
        print()

    # THE VERDICT: paired, window against the same window of base_il.
    print("ПАРНЫЙ СЧЁТ против base_il (окно к окну - ЭТО ВЕРДИКТ):")
    print("  плечо      выиграно  проиграно  вничью   окон   висяк ушёл/появился")
    for arm in all_arms:
        if arm == "base_il":
            continue
        w = l = t = hl = hg = n = 0
        for cfg in per_paired.values():
            c = cfg.get(arm)
            if not c:
                continue
            w += c[0]; l += c[1]; t += c[2]; hl += c[3]; hg += c[4]; n += c[5]
        if not n:
            continue
        print(f"  {arm:<9} {w:>9} {l:>10} {t:>7} {n:>6}   "
              f"{hl:>6} / {hg}")
    print("  Парный счёт и медиана могут расходиться: рычаг, который")
    print("  проигрывает мелко и выигрывает крупно, поднимает медиану,")
    print("  теряя большинство окон. Вердикт - парный (CLAUDE.md 26.08).")
    print()

    n_cfg = len(per_cfg)
    for ref in ("base_il", "k13"):
        print(f"СПРАВОЧНО, знак по конфигам против {ref} (n={n_cfg}):")
        for arm, (h, he, m, i, n) in sign_table(per_cfg, arms, ref).items():
            print(f"  {arm:<9} висяков меньше {h}/{n} (равно {he}), "
                  f"медиана лучше {m}/{n}, доход/пол лучше {i}/{n}")
        print()
    print("Пол у каждой пары конфиг-плечо СВОЙ (|худшая плавающая|), и он")
    print("напечатан рядом с отношением: доход/пол растёт и от усохшего")
    print("ЗНАМЕНАТЕЛЯ - тогда это рычаг ПОЛА, а не дохода.")
    return 0


def self_test() -> int:
    rows = [
        {"arm": "base_il", "window": ["a", "b"], "error": None,
         "net_profit_liquidation": 100.0, "hang": 0.0,
         "worst_floating": -500.0, "trades": 10},
        {"arm": "base_il", "window": ["c", "d"], "error": None,
         "net_profit_liquidation": -300.0, "hang": -250.0,
         "worst_floating": -1000.0, "trades": 12},
    ]
    s = arm_stats(rows, "base_il", 2)
    assert s is not None
    hangs, med, ipf, n, tr, floor = s
    assert hangs == 1 and med == -100.0 and n == 2 and tr == 11
    assert abs(ipf - (-100.0 / 1000.0)) < 1e-12, ipf
    assert floor == 1000.0, floor          # denominator is SHOWN, not hidden
    assert arm_stats(rows, "base_il", 3) is None      # incomplete -> refused
    assert arm_stats(rows, "ghost", 1) is None
    per = {"cfg": {"base_il": (2, 10.0, 0.1, 2, 5), "x": (1, 20.0, 0.2, 2, 6)}}
    t = sign_table(per, ["x"], "base_il")
    assert t["x"] == (1, 0, 1, 1, 1), t

    # paired verdict: the case that made the rule - an arm that LOSES most
    # windows while its median rises (loses small twice, wins big once)
    paired = rows + [
        {"arm": "big", "window": ["a", "b"], "error": None,
         "net_profit_liquidation": 90.0, "hang": 0.0,
         "worst_floating": -400.0, "trades": 10},
        {"arm": "big", "window": ["c", "d"], "error": None,
         "net_profit_liquidation": 900.0, "hang": 0.0,
         "worst_floating": -400.0, "trades": 12},
    ]
    w, l, tie, h_lost, h_gained, n = paired_counts(paired, "big", "base_il")
    assert (w, l, tie, n) == (1, 1, 0, 2), (w, l, tie, n)
    assert h_lost == 1 and h_gained == 0, (h_lost, h_gained)
    # median of the arm (495.0) beats base (-100.0) - the aggregate reads
    # as a win while the paired count is a draw. Both printed, paired rules.
    assert arm_stats(paired, "big", 2)[1] > arm_stats(paired, "base_il", 2)[1]
    # a hang the arm CREATED must not be netted away by one it removed
    made = paired + [
        {"arm": "bad", "window": ["a", "b"], "error": None,
         "net_profit_liquidation": 1.0, "hang": -900.0,
         "worst_floating": -900.0, "trades": 1},
        {"arm": "bad", "window": ["c", "d"], "error": None,
         "net_profit_liquidation": 1.0, "hang": 0.0,
         "worst_floating": -900.0, "trades": 1},
    ]
    _, _, _, hl2, hg2, _ = paired_counts(made, "bad", "base_il")
    assert (hl2, hg2) == (1, 1), (hl2, hg2)
    assert paired_counts(rows, "ghost", "base_il")[5] == 0
    print("самопроверка t13x_family_judge: OK "
          "(парный счёт, дискордантные висяки, знаменатель показан)")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--arms", nargs="+", help="плечи семейства для суда")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if not a.arms:
        raise SystemExit("нужны --arms (или --self-test)")
    return report(a.arms)


if __name__ == "__main__":
    sys.exit(main())
