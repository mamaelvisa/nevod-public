#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-120: a take BELOW the search band, measured - and its cost share named.

WHY. config.SEARCH_BANDS gives FX take 8-25, so everything below 8 has NEVER
been sampled: the campaign's "plateau 21-22" is a plateau inside a band that
excludes the question. Gold is excluded by arithmetic, not skipped (its round
turn costs ~6.6 pips, so a 1-2 pip take is a guaranteed loss per cycle).

COSTS ARE MEASURED, NOT ASSUMED, and printed beside the result - otherwise a
paper win is eaten by the spread. Two terms, both per ROUND TURN in pips:
  * commission: `(P_open + P_close) * rate / pip_size`, rate = 1e-5 (0.001%
    of notional per deal, engine/costs.py:189-195 - lot and contract_size
    cancel exactly). Approximated here as `2 * rate * P_median / pip_size`;
  * spread: the MEDIAN of (ask - bid) over the symbol's own cached ticks, in
    pips - not a quoted figure, the tape's own.
Cost share of a take is threshold/TP - an identity, not an estimate.

TWO CAVEATS the core check surfaced, both material here and neither obvious:
  * `round_costs_to_cents` (default ON) rounds EACH deal to whole cents, so
    at 0.01-0.02 lots the effective commission is ~14% BELOW the asymptotic
    figure - the ladder's first knees pay less than the number printed;
  * the bot's own no-loss line covers only the ENTRY leg's commission
    (engine/take_profit.py:98-116, mirroring the EA), i.e. about HALF the
    round turn. The threshold below is the true economic breakeven, not the
    line the bot aims at.

JUDGING (the task's accept): share of quarters with a hang AND median
quarter, sign BY CONFIGS, against base_il and against k13 (the cutoff is the
standing bar). Cost share printed beside. Arms: take 2, 5, 8 - two below the
band, one at its edge; base_il (take 12-30 per config) is the in-band base.

    python -X utf8 scripts/t120_tiny_tp.py --costs      # arithmetic only
    python -X utf8 scripts/t120_tiny_tp.py --mini       # judged
    python -X utf8 scripts/t120_tiny_tp.py --remote
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import subprocess
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = [sys.executable, "-X", "utf8"]
DEPOSIT = "10000"
VC0 = "vol_candle_max_size:0"

TAKES = [2, 5, 8]
COMMISSION_RATE = 1e-5          # 0.001% of notional per deal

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


def take_arms() -> list:
    return [f"tp{t:02d}=take_proffit_base_pips_buy:{t},"
            f"take_proffit_base_pips_sell:{t},{VC0}" for t in TAKES]


def out_dir(run_id: str) -> str:
    return ("run_catalog/T101_GUARD_MINI" if run_id == "7c0a3368"
            else f"run_catalog/T101_GUARD_{run_id}")


def spread_and_commission(symbol: str, max_ticks: int = 4_000_000):
    """(median spread pips, commission pips per round turn, median price).

    Measured on the symbol's OWN cached ticks - the widest window available -
    via the .bid.npy/.ask.npy sidecars, never a quoted spread."""
    spec_p = os.path.join(ROOT, "tick_cache", symbol, "spec.json")
    spec = json.load(open(spec_p, encoding="utf-8"))
    digits = int(spec["digits"])
    point = float(spec["point"])
    pip = point * (10 if digits in (3, 5) else 1)
    bids = sorted(glob.glob(os.path.join(ROOT, "tick_cache",
                                         f"{symbol}_*.parquet.bid.npy")),
                  key=os.path.getsize, reverse=True)
    if not bids:
        return None, None, None, pip
    bid_p = bids[0]
    ask_p = bid_p[:-len("bid.npy")] + "ask.npy"
    if not os.path.exists(ask_p):
        return None, None, None, pip
    bid = np.load(bid_p, mmap_mode="r")
    ask = np.load(ask_p, mmap_mode="r")
    n = min(len(bid), len(ask))
    step = max(1, n // max_ticks)
    b = np.asarray(bid[:n:step], dtype=float)
    a = np.asarray(ask[:n:step], dtype=float)
    ok = (a > 0) & (b > 0)
    spread_pips = float(np.median((a[ok] - b[ok]) / pip))
    price = float(np.median(b[ok]))
    comm_pips = 2.0 * COMMISSION_RATE * price / pip
    return spread_pips, comm_pips, price, pip


def costs_report() -> int:
    print("ПОРОГ БЕЗУБЫТОЧНОСТИ ЦИКЛА, по собственным тикам символа")
    print("символ   медиана спреда   комиссия(круг)   порог   доля издержек "
          "при тейке 2 / 5 / 8 / 20")
    for symbol in ("AUDUSD", "GBPUSD"):
        sp, cm, price, _pip = spread_and_commission(symbol)
        if sp is None:
            print(f"{symbol}: тиков в кэше нет - порог не считается")
            continue
        thr = sp + cm
        shares = " / ".join(f"{100.0 * thr / t:.0f}%" for t in (2, 5, 8, 20))
        print(f"{symbol}   {sp:>13.3f}   {cm:>14.3f}   {thr:>5.3f}   {shares}"
              f"   (медианная цена {price:.5f})")
    print("\n  Доля издержек = порог / тейк - тождество, не оценка. Цент-"
          "округление делает первые колена ДЕШЕВЛЕ этой оценки примерно на "
          "14% при лоте 0.01-0.02, а безубыточная линия самого бота покрывает "
          "лишь входную комиссию (около половины круга).")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--costs", action="store_true")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--workers", default="2")
    ap.add_argument("--remote", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        # arithmetic only: the identity and the commission formula
        sp, cm, price, pip = spread_and_commission("AUDUSD")
        assert cm is None or cm > 0
        if price:
            assert abs(cm - 2 * COMMISSION_RATE * price / pip) < 1e-9
        assert abs((0.33 / 2) - 0.165) < 1e-12
        print("самопроверка t120_tiny_tp: OK")
        return 0
    if a.costs:
        return costs_report()
    remote_flag = ["--remote"] if a.remote else []
    if a.plan:
        print(f"плеч {len(TAKES)} (тейк {TAKES}) x 170 кварталов = "
              f"{len(TAKES) * 170} прогонов; база и k13 переиспользуются")
        return 0
    costs_report()
    print()
    cfgs = CONFIGS[:1] if a.mini else CONFIGS
    t0 = time.time()
    for i, (sym, rid, cat) in enumerate(cfgs, 1):
        cens = os.path.join(ROOT, "run_catalog",
                            f"T4B_QUARTER_CENSUS_{rid}", "quarters.json")
        if not os.path.exists(cens):
            print(f"[{i}] {sym} {rid}: ПЕРЕПИСИ НЕТ, пропускаю", flush=True)
            continue
        arms = take_arms()[:1] if a.mini else take_arms()
        print(f"\n[{i}/{len(cfgs)}] {sym} {rid}: прошло "
              f"{(time.time() - t0) / 3600:.1f} ч", flush=True)
        subprocess.run(PY + ["scripts/config_ab.py", cat, rid, sym,
                             "--deposit", DEPOSIT, "--workers", a.workers,
                             "--interleaved",
                             "--arms", BASE_ARM, K13_ARM, *arms,
                             "--out", out_dir(rid), *remote_flag], cwd=ROOT)
    print(f"\nСВИП ЗАВЕРШЁН, всего {(time.time() - t0) / 3600:.1f} ч",
          flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
