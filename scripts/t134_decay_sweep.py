#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-134 step 2: age-decay of the take, A/B on the T-102 population.

The lever: once a basket's age reaches N hours, its required take shrinks to
(1 - frac) of the tier target (engine fields take_profit_decay_after_hours /
frac, nevod-only, three-engine parity proven by test_t134_decay_parity).

ARMS. Thresholds from step 1's own measurement: the closing intensity has
dropped 5-10x from its start by the 48-96h band, so decay48 and decay96 with
frac 0.5. The PREDICTION was written into the task BEFORE any run: decay
removes FEWER hangs than k13 (it does not touch the deep young basket that
falls faster than it ages) but pays LESS median (it cuts only the stuck).

PATH AND REUSE - same as T-131/132/133: interleaved into the shared
T101_GUARD_* runs.json files; base_il and k13 reused; only the decay arms
are paid for (2 x 170 = 340 runs).

    python -X utf8 scripts/t134_decay_sweep.py --plan
    python -X utf8 scripts/t134_decay_sweep.py --mini      # judged first
    python -X utf8 scripts/t134_decay_sweep.py --remote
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

HOURS = [48, 96]
FRAC = 0.5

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


def decay_arms(hours=None) -> list:
    return [f"decay{h}=take_profit_decay_after_hours_base_buy:{h},"
            f"take_profit_decay_after_hours_base_sell:{h},"
            f"take_profit_decay_frac_base_buy:{FRAC},"
            f"take_profit_decay_frac_base_sell:{FRAC},{VC0}"
            for h in (hours or HOURS)]


def out_dir(run_id: str) -> str:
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
    arm_names = [s.split("=", 1)[0] for s in decay_arms()]

    if a.plan:
        total = 0
        for sym, rid, _cat in CONFIGS:
            cens = os.path.join(ROOT, "run_catalog",
                                f"T4B_QUARTER_CENSUS_{rid}", "quarters.json")
            rows = json.load(open(cens, encoding="utf-8"))["rows"]
            n = sum(1 for r in rows if r.get("error") is None)
            done = done_pairs(rid)
            need = sum(n - len(done.get(k, ())) for k in arm_names)
            total += need
            print(f"  {sym} {rid}: окон {n}, осталось {need}")
        print(f"итого прогонов ~{total}")
        return 0

    if a.mini:
        # a quarter where the base HANGS: an old stuck basket is guaranteed,
        # so the decay arm MUST move numbers there (T76 lesson)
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
        mini_dir = os.path.join(ROOT, "run_catalog", "T134_MINI")
        os.makedirs(mini_dir, exist_ok=True)
        mini_cens = os.path.join(mini_dir, "census.json")
        json.dump({"rows": pick}, open(mini_cens, "w", encoding="utf-8"))
        arm = decay_arms([48])[0]
        print(f"МИНИ: {sym} {rid}, окно {pick[0]['window']}, плечо decay48")
        rc = subprocess.run(PY + ["scripts/config_ab.py", cat, rid, sym,
                                  "--deposit", DEPOSIT, "--workers",
                                  "0" if a.remote else "2",
                                  "--interleaved", "--census", mini_cens,
                                  "--arms", BASE_ARM, arm,
                                  "--out", "run_catalog/T134_MINI",
                                  *remote_flag],
                            cwd=ROOT).returncode
        if rc:
            return rc
        rows = json.load(open(os.path.join(mini_dir, "runs.json"),
                              encoding="utf-8"))
        by = {(r["arm"], tuple(r["window"])): r for r in rows
              if not r.get("error")}
        w = tuple(pick[0]["window"])
        b, t = by.get(("base_il", w)), by.get(("decay48", w))
        if not b or not t:
            print("МИНИ-ПРИГОВОР: НЕТ ПАРЫ - ДЕФЕКТ")
            return 3
        moved = (t["trades"] != b["trades"]
                 or abs((t["net_profit_liquidation"] or 0)
                        - (b["net_profit_liquidation"] or 0)) > 1
                 or (t.get("hang") or 0) != (b.get("hang") or 0))
        print(f"  base:    trades {b['trades']} net {b['net_profit_liquidation']:.0f} "
              f"висяк {b.get('hang')}")
        print(f"  decay48: trades {t['trades']} net {t['net_profit_liquidation']:.0f} "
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
                             "--arms", BASE_ARM, K13_ARM, *decay_arms(),
                             "--out", out_dir(rid), *remote_flag], cwd=ROOT)
    print(f"\nСВИП ЗАВЕРШЁН, всего {(time.time() - t0) / 3600:.1f} ч",
          flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
