#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-131: breakeven exit at a toxic knee, on the T-102 population.

WHY. The only family with positive measurements is EXIT rules, and both
measured members cut at a LOSS (k13 books the ladder, the money guard books
the account). This arm closes the basket at BREAKEVEN once it reaches knee k:
tier 3 of the take ladder starts at k with the minimal fix (3 pips over
breakeven, the validation floor) - nothing is booked at a loss, the basket
just stops insisting on its full take. T-121 measured ONE point (k=8,
per-side path); this sweep takes three knees on the interleaved path where
the k13/base rows already live.

PATH AND REUSE - same as T-132 (scripts/t132_ratio_sweep.py): interleaved
into the T101_GUARD_* runs.json files, base_il and k13 reused, only the
noloss arms are paid for (3 x 170 = 510 runs). Validation bounds checked
against the cards: all ten carry take_proffit_level1 = 6 and ceiling 15,
so k in {8, 11, 14} is legal everywhere (config.py requires
level1 < k <= max_open_orders, fix >= 3).

JUDGING (the task's accept, three quantities, all named): share of quarters
with a hang (the cutoff's bar: 69.4% -> 18.2%), median quarter (the price -
the cutoff PAYS here, the candidate must show it pays less), and closed
baskets (the mechanism check: does it actually close earlier).

    python -X utf8 scripts/t131_noloss_sweep.py --plan
    python -X utf8 scripts/t131_noloss_sweep.py --mini      # judged first
    python -X utf8 scripts/t131_noloss_sweep.py --remote
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = [sys.executable, "-X", "utf8"]
DEPOSIT = "10000"
VC0 = "vol_candle_max_size:0"

#: tier-3 start knees. 8 = first knee past tier 1 (T-121's point, now on the
#: interleaved path); 11 = mid-depth; 14 = one short of the ceiling, "only
#: the basket that is about to hang".
KNEES = [8, 11, 14]

#: tier-3 fix over breakeven: 3 pips is the validation floor (config.py:1855)
FIX_PIPS = 3

CONFIGS = [
    ("AUDUSD", "7c0a3368", "run_catalog/T022_PICK_VC0"),
    ("GBPUSD", "be76e259", "run_catalog/T025_FX_VC0"),
    ("AUDUSD", "9dfdd010", "run_catalog/PARETO3_AUDUSD"),
    ("GBPUSD", "629814ed", "run_catalog/PARETO_SGB_GBPUSD"),
    ("AUDUSD", "13e93eed", "run_catalog/PARETO_AUDUSD_RECF_LIQ"),
    ("GBPUSD", "dbd3f158", "run_catalog/PARETO_SGB_GBPUSD"),
    ("AUDUSD", "2f43f7b2", "run_catalog/PARETO2_AUDUSD"),
    ("GBPUSD", "0359d09e", "run_catalog/PARETO_SGB_GBPUSD"),
    ("AUDUSD", "e7410651", "run_catalog/PARETO3_AUDUSD"),
    ("GBPUSD", "0890be95", "run_catalog/PARETO_SGB_GBPUSD"),
]

BASE_ARM = f"base_il={VC0}"
K13_ARM = ("k13=close_basket_at_level_base_buy:13,"
           f"close_basket_at_level_base_sell:13,{VC0}")


def noloss_arms() -> list:
    return [f"noloss{k}=take_proffit_level3_base_buy:{k},"
            f"take_proffit_level3_base_sell:{k},"
            f"take_proffit_level3_fix_pips_base_buy:{FIX_PIPS},"
            f"take_proffit_level3_fix_pips_base_sell:{FIX_PIPS},{VC0}"
            for k in KNEES]


def out_dir(run_id: str) -> str:
    # shared with T-101/T-132 on purpose: same engine, same path, same
    # quarters -> base_il/k13 reused instead of recomputed
    return ("run_catalog/T101_GUARD_MINI" if run_id == "7c0a3368"
            else f"run_catalog/T101_GUARD_{run_id}")


def done_pairs(run_id: str) -> dict:
    p = os.path.join(ROOT, out_dir(run_id), "runs.json")
    try:
        rows = json.load(open(p, encoding="utf-8"))
    except Exception:                                    # noqa: BLE001
        return {}
    out = {}
    for r in rows:
        out.setdefault(r.get("arm"), set()).add(tuple(r.get("window") or ()))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--mini", action="store_true",
                    help="один конфиг, квартал с висяком - и СУДИТЬ")
    ap.add_argument("--workers", default="2")
    ap.add_argument("--remote", action="store_true",
                    help="через ферму (config_ab --remote)")
    a = ap.parse_args()
    remote_flag = ["--remote"] if a.remote else []
    arm_names = [s.split("=", 1)[0] for s in noloss_arms()]

    if a.plan:
        need_total = 0
        for sym, rid, cat in CONFIGS:
            cens_p = os.path.join(ROOT, "run_catalog",
                                  f"T4B_QUARTER_CENSUS_{rid}", "quarters.json")
            try:
                rows = json.load(open(cens_p, encoding="utf-8"))["rows"]
                n_win = sum(1 for r in rows if r.get("error") is None)
            except OSError:
                print(f"  {sym} {rid}: ПЕРЕПИСИ НЕТ")
                continue
            done = done_pairs(rid)
            need = sum(n_win - len(done.get(n, ())) for n in arm_names)
            need += n_win - len(done.get("base_il", ()))
            need_total += need
            print(f"  {sym} {rid}: окон {n_win}, осталось {need}")
        print(f"итого прогонов ~{need_total}")
        return 0

    if a.mini:
        # One quarter where the base HANGS: a basket that reaches the knee is
        # guaranteed there, so the arm MUST move numbers. On a shallow quarter
        # an identical result would be correct behaviour - useless as a judge.
        sym, rid, cat = CONFIGS[0]
        base_rows = json.load(open(
            os.path.join(ROOT, out_dir(rid), "runs.json"), encoding="utf-8"))
        hang_w = sorted({tuple(r["window"]) for r in base_rows
                         if r["arm"] == "base_il" and (r.get("hang") or 0) < -1})
        cens_p = os.path.join(ROOT, "run_catalog",
                              f"T4B_QUARTER_CENSUS_{rid}", "quarters.json")
        cens = json.load(open(cens_p, encoding="utf-8"))
        pick = [r for r in cens["rows"] if r.get("error") is None
                and tuple(r["window"]) in set(hang_w)][:1]
        if not pick:
            print("МИНИ: у базы нет квартала с висяком - судить нечем")
            return 3
        mini_dir = os.path.join(ROOT, "run_catalog", "T131_MINI")
        os.makedirs(mini_dir, exist_ok=True)
        mini_cens = os.path.join(mini_dir, "census.json")
        json.dump({"rows": pick}, open(mini_cens, "w", encoding="utf-8"))
        arm = noloss_arms()[0]                            # noloss8
        print(f"МИНИ: {sym} {rid}, окно {pick[0]['window']}, плечо noloss8")
        rc = subprocess.run(PY + ["scripts/config_ab.py", cat, rid, sym,
                                  "--deposit", DEPOSIT, "--workers",
                                  "0" if a.remote else "2",
                                  "--interleaved", "--census", mini_cens,
                                  "--arms", BASE_ARM, arm,
                                  "--out", "run_catalog/T131_MINI",
                                  *remote_flag],
                            cwd=ROOT).returncode
        if rc:
            return rc
        rows = json.load(open(os.path.join(mini_dir, "runs.json"),
                              encoding="utf-8"))
        by = {(r["arm"], tuple(r["window"])): r for r in rows}
        w = tuple(pick[0]["window"])
        b, t = by.get(("base_il", w)), by.get(("noloss8", w))
        if not b or not t:
            print("МИНИ-ПРИГОВОР: НЕТ ПАРЫ - ДЕФЕКТ")
            return 3
        moved = (t["trades"] != b["trades"]
                 or abs((t["net_profit_liquidation"] or 0)
                        - (b["net_profit_liquidation"] or 0)) > 1
                 or (t.get("hang") or 0) != (b.get("hang") or 0))
        print(f"  base: trades {b['trades']} net {b['net_profit_liquidation']:.0f} "
              f"висяк {b.get('hang')}")
        print(f"  noloss8: trades {t['trades']} net {t['net_profit_liquidation']:.0f} "
              f"висяк {t.get('hang')}")
        print("МИНИ-ПРИГОВОР:", "ПЛЕЧО СТРЕЛЯЕТ" if moved
              else "ПЛЕЧО НЕ СТРЕЛЯЕТ НА КВАРТАЛЕ С ВИСЯКОМ - ДЕФЕКТ, "
                   "ДЛИННЫЙ НЕ ЗАПУСКАТЬ")
        return 0 if moved else 3

    t0 = time.time()
    for i, (sym, rid, cat) in enumerate(CONFIGS, 1):
        cens = os.path.join(ROOT, "run_catalog",
                            f"T4B_QUARTER_CENSUS_{rid}", "quarters.json")
        if not os.path.exists(cens):
            print(f"[{i}/{len(CONFIGS)}] {sym} {rid}: ПЕРЕПИСИ НЕТ, пропускаю",
                  flush=True)
            continue
        print(f"\n[{i}/{len(CONFIGS)}] {sym} {rid}: прошло "
              f"{(time.time() - t0) / 3600:.1f} ч", flush=True)
        subprocess.run(PY + ["scripts/config_ab.py", cat, rid, sym,
                             "--deposit", DEPOSIT, "--workers", a.workers,
                             "--interleaved",
                             "--arms", BASE_ARM, K13_ARM, *noloss_arms(),
                             "--out", out_dir(rid), *remote_flag], cwd=ROOT)
    print(f"\nСВИП ЗАВЕРШЁН, всего {(time.time() - t0) / 3600:.1f} ч",
          flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
