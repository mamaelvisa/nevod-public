#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-132: take/step ratio as the early-closure axis, on the T-102 population.

WHY. The knee-hazard census (22.08) showed early closure is SET by the
take/step ratio, for free - what was never measured is what the ratio does to
income per unit of capital. This sweep varies ONE axis: per side,
take = round(r * own grid step), r in RATIOS; everything else unchanged.

PATH AND REUSE. Runs go the INTERLEAVED path into the same runs.json files
the T-101 guard sweep wrote (run_catalog/T101_GUARD_*), after SEEDING those
rows: base_il and k13 are already computed there for every quarter by the
same engine on the same path, so this sweep pays only for its own arms
(5 x 18 x 10 = 900 runs instead of 1260). A pair (arm, window) already in
runs.json is skipped by config_ab's resume logic.

JUDGING (the task's accept): income per unit of capital
(median quarterly net_liq against own worst floating) and the share of
quarters with a hang, SIGN BY CONFIGS. Both numbers must be named; faster
turnover bought with worse income per capital is not an improvement. Check
separately whether the optimum sits at the edge of the search band
(FX take band 8-25) - a band edge is a fence, not a choice.

    python -X utf8 scripts/t132_ratio_sweep.py --plan
    python -X utf8 scripts/t132_ratio_sweep.py --mini      # judged mini-run first
    python -X utf8 scripts/t132_ratio_sweep.py
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = [sys.executable, "-X", "utf8"]
DEPOSIT = "10000"
VC0 = "vol_candle_max_size:0"

#: the ratio band. Champions of this ten sit at 0.53..2.0; the hazard census
#: put "early closers" at ~0.35 and "deep riders" at ~1.0-2.0.
RATIOS = [0.35, 0.5, 0.75, 1.0, 1.5]

#: floor for an overridden take: config validation clamps take >= 1, but the
#: tier-3 rule (config.py:1855) treats 3 pips as the smallest honest target.
MIN_TP = 3

# The same ten as T-102/T-101 - otherwise the answer arrives to a different
# question. Order interleaves symbols so a truncated sweep still covers both.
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


def out_dir(run_id: str) -> str:
    # SHARED with the T-101 guard sweep on purpose: same engine, same path,
    # same quarters -> base_il/k13 rows are reused instead of recomputed.
    return ("run_catalog/T101_GUARD_MINI" if run_id == "7c0a3368"
            else f"run_catalog/T101_GUARD_{run_id}")


def card_config(run_id: str, cat: str) -> dict | None:
    hits = glob.glob(os.path.join(ROOT, cat, f"*{run_id}*.json"))
    if not hits:
        return None
    with open(hits[0], encoding="utf-8") as fh:
        return json.load(fh).get("config") or {}


def ratio_arms(cfg: dict) -> list:
    """Arm specs for this config: take = round(r * own step), per side."""
    sb = int(cfg["grid_step_base_pips_buy"])
    ss = int(cfg["grid_step_base_pips_sell"])
    arms = []
    for r in RATIOS:
        tb = max(MIN_TP, round(r * sb))
        ts = max(MIN_TP, round(r * ss))
        name = f"tp_r{int(r * 100):03d}"
        arms.append(f"{name}=take_proffit_base_pips_buy:{tb},"
                    f"take_proffit_base_pips_sell:{ts},{VC0}")
    return arms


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
                    help="один конфиг, два квартала, одно плечо - и СУДИТЬ")
    ap.add_argument("--workers", default="2",
                    help="локальный пул; потолок здесь ДИСК, а не ядра")
    ap.add_argument("--remote", action="store_true",
                    help="через ферму (config_ab --remote): FARMNODE тянет из "
                         "общей очереди, местные слоты уступают (T-044)")
    a = ap.parse_args()
    remote_flag = ["--remote"] if a.remote else []

    if a.plan:
        need_total = 0
        for sym, rid, cat in CONFIGS:
            cfg = card_config(rid, cat)
            if cfg is None:
                print(f"  {sym} {rid}: КАРТОЧКИ НЕТ")
                continue
            cens_p = os.path.join(ROOT, "run_catalog",
                                  f"T4B_QUARTER_CENSUS_{rid}", "quarters.json")
            try:
                cens_rows = json.load(open(cens_p, encoding="utf-8"))["rows"]
                # GBPUSD's census carries 16 good quarters, not 18 - counting
                # against a hard-coded 18 invents phantom missing runs
                n_win = sum(1 for r in cens_rows if r.get("error") is None)
            except OSError:
                print(f"  {sym} {rid}: ПЕРЕПИСИ НЕТ")
                continue
            done = done_pairs(rid)
            arm_names = [s.split("=", 1)[0] for s in ratio_arms(cfg)]
            missing = {n: n_win - len(done.get(n, ())) for n in arm_names}
            base_missing = n_win - len(done.get("base_il", ()))
            need = sum(missing.values()) + base_missing
            need_total += need
            print(f"  {sym} {rid}: окон {n_win}, осталось {need} прогонов "
                  f"(base_il не хватает {base_missing}); "
                  f"плечи: {arm_names}")
        print(f"итого прогонов ~{need_total}; при 2 воркерах и ~110 с/прогон "
              f"это ~{need_total * 110 / 3600 / 2:.1f} ч")
        return 0

    if a.mini:
        # Two quarters of the first config, one ratio arm. The mini census
        # picks ONE quarter where the base hangs and one where it does not -
        # the arm must visibly move trades/net on both, otherwise it did not
        # fire and the long run would measure nothing (T76 lesson).
        sym, rid, cat = CONFIGS[0]
        cfg = card_config(rid, cat)
        cens_p = os.path.join(ROOT, "run_catalog",
                              f"T4B_QUARTER_CENSUS_{rid}", "quarters.json")
        cens = json.load(open(cens_p, encoding="utf-8"))
        base_rows = json.load(open(
            os.path.join(ROOT, out_dir(rid), "runs.json"), encoding="utf-8"))
        hang_w = {tuple(r["window"]) for r in base_rows
                  if r["arm"] == "base_il" and (r.get("hang") or 0) < -1}
        ok = [r for r in cens["rows"] if r.get("error") is None]
        pick = ([r for r in ok if tuple(r["window"]) in hang_w][:1]
                + [r for r in ok if tuple(r["window"]) not in hang_w][:1])
        mini_dir = os.path.join(ROOT, "run_catalog", "T132_MINI")
        os.makedirs(mini_dir, exist_ok=True)
        mini_cens = os.path.join(mini_dir, "census.json")
        json.dump({"rows": pick}, open(mini_cens, "w", encoding="utf-8"))
        arm = ratio_arms(cfg)[1]                         # r = 0.50
        print(f"МИНИ: {sym} {rid}, окна "
              f"{[r['window'] for r in pick]}, плечо {arm.split('=')[0]}")
        rc = subprocess.run(PY + ["scripts/config_ab.py", cat, rid, sym,
                                  "--deposit", DEPOSIT, "--workers",
                                  "0" if a.remote else "2",
                                  "--interleaved", "--census", mini_cens,
                                  "--arms", BASE_ARM, arm,
                                  "--out", "run_catalog/T132_MINI",
                                  *remote_flag],
                            cwd=ROOT).returncode
        if rc:
            return rc
        rows = json.load(open(os.path.join(mini_dir, "runs.json"),
                              encoding="utf-8"))
        by = {}
        for r in rows:
            by[(r["arm"], tuple(r["window"]))] = r
        verdict_ok = True
        for w in [tuple(r["window"]) for r in pick]:
            b = by.get(("base_il", w))
            t = by.get((arm.split("=")[0], w))
            if not b or not t:
                print(f"  {w}: НЕТ ПАРЫ - плечо не считалось")
                verdict_ok = False
                continue
            moved = (t["trades"] != b["trades"]
                     or abs((t["net_profit_liquidation"] or 0)
                            - (b["net_profit_liquidation"] or 0)) > 1)
            print(f"  {w}: base trades {b['trades']} net {b['net_profit_liquidation']:.0f} | "
                  f"плечо trades {t['trades']} net {t['net_profit_liquidation']:.0f} | "
                  f"{'СДВИНУЛО' if moved else 'НЕ СДВИНУЛО - ДЕФЕКТ'}")
            verdict_ok = verdict_ok and moved
        print("МИНИ-ПРИГОВОР:", "ПЛЕЧО СТРЕЛЯЕТ" if verdict_ok
              else "ПЛЕЧО НЕ СТРЕЛЯЕТ, ДЛИННЫЙ НЕ ЗАПУСКАТЬ")
        return 0 if verdict_ok else 3

    t0 = time.time()
    for i, (sym, rid, cat) in enumerate(CONFIGS, 1):
        cfg = card_config(rid, cat)
        if cfg is None:
            print(f"[{i}/{len(CONFIGS)}] {sym} {rid}: КАРТОЧКИ НЕТ, пропускаю",
                  flush=True)
            continue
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
                             "--arms", BASE_ARM, K13_ARM, *ratio_arms(cfg),
                             "--out", out_dir(rid), *remote_flag], cwd=ROOT)
    print(f"\nСВИП ЗАВЕРШЁН, всего {(time.time() - t0) / 3600:.1f} ч",
          flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
