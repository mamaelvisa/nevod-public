#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-133: take scaling by depth as a BAND, not three points.

WHY. The tiered take grows with depth by `take_proffit_level1_corr` pips per
knee past tier 1 (knee 6 in all ten configs); the default +1 makes the MONEY
requirement (pips x growing lots) superlinear in depth, and nobody chose
that on purpose. T-121 took three points (corr +1 default, corr 0 flat,
breakeven tier 3) and found the default best on median while the others cut
hangs - three points are not a band, the optimum is almost surely inside.

AXIS, honestly stated. corr is an INT in the EA (any value incl. negative,
valid_tint - config.py:1825), so the band between +1 and 0 has no
intermediate points ON THIS AXIS; the sweep takes the full integer band the
schema allows: +2 (more superlinear), +1 (= base_il, already computed), 0
(linear money per lot unit), -1 and -2 (sublinear; the engine floors take
at 1 pip, so this is the maximum sublinearity expressible). All ten cards
carry corr = +1, so base_il IS the default point of the curve.

PATH AND REUSE - same as T-132/T-131: interleaved into the T101_GUARD_*
runs.json files, base_il and k13 reused; only 4 corr arms are paid for
(4 x 170 = 680 runs).

JUDGING (the task's accept): income_per_floor and share of hang quarters,
sign by configs, five points on one curve; T-121's paid points must lie on
it - if they do not, the instrument is the suspect, and that is examined
first (T-121 ran the PER-SIDE path, so exact equality is not expected -
direction and ordering are).

    python -X utf8 scripts/t133_corr_sweep.py --plan
    python -X utf8 scripts/t133_corr_sweep.py --mini      # judged first
    python -X utf8 scripts/t133_corr_sweep.py --remote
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

#: the integer corr band; +1 is the base point (all ten cards carry it)
CORRS = [2, 0, -1, -2]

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


def corr_arms() -> list:
    out = []
    for c in CORRS:
        name = f"corr_p{c}" if c >= 0 else f"corr_m{-c}"
        out.append(f"{name}=take_proffit_level1_corr_base_buy:{c},"
                   f"take_proffit_level1_corr_base_sell:{c},{VC0}")
    return out


def out_dir(run_id: str) -> str:
    # shared with T-101/T-132/T-131 on purpose: base_il/k13 reused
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
    ap.add_argument("--remote", action="store_true")
    a = ap.parse_args()
    remote_flag = ["--remote"] if a.remote else []
    arm_names = [s.split("=", 1)[0] for s in corr_arms()]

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
        # a quarter where the base HANGS: deep baskets are guaranteed, so a
        # corr arm MUST move numbers there (corr acts past knee 6)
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
        mini_dir = os.path.join(ROOT, "run_catalog", "T133_MINI")
        os.makedirs(mini_dir, exist_ok=True)
        mini_cens = os.path.join(mini_dir, "census.json")
        json.dump({"rows": pick}, open(mini_cens, "w", encoding="utf-8"))
        arm = corr_arms()[3]                              # corr_m2, крайний
        print(f"МИНИ: {sym} {rid}, окно {pick[0]['window']}, плечо corr_m2")
        rc = subprocess.run(PY + ["scripts/config_ab.py", cat, rid, sym,
                                  "--deposit", DEPOSIT, "--workers",
                                  "0" if a.remote else "2",
                                  "--interleaved", "--census", mini_cens,
                                  "--arms", BASE_ARM, arm,
                                  "--out", "run_catalog/T133_MINI",
                                  *remote_flag],
                            cwd=ROOT).returncode
        if rc:
            return rc
        rows = json.load(open(os.path.join(mini_dir, "runs.json"),
                              encoding="utf-8"))
        by = {(r["arm"], tuple(r["window"])): r for r in rows}
        w = tuple(pick[0]["window"])
        b, t = by.get(("base_il", w)), by.get(("corr_m2", w))
        if not b or not t:
            print("МИНИ-ПРИГОВОР: НЕТ ПАРЫ - ДЕФЕКТ")
            return 3
        moved = (t["trades"] != b["trades"]
                 or abs((t["net_profit_liquidation"] or 0)
                        - (b["net_profit_liquidation"] or 0)) > 1
                 or (t.get("hang") or 0) != (b.get("hang") or 0))
        print(f"  base:    trades {b['trades']} net {b['net_profit_liquidation']:.0f} "
              f"висяк {b.get('hang')}")
        print(f"  corr_m2: trades {t['trades']} net {t['net_profit_liquidation']:.0f} "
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
                             "--arms", BASE_ARM, K13_ARM, *corr_arms(),
                             "--out", out_dir(rid), *remote_flag], cwd=ROOT)
    print(f"\nСВИП ЗАВЕРШЁН, всего {(time.time() - t0) / 3600:.1f} ч",
          flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
