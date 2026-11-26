#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-160 step A: cbm paired with the ladder stop and with the depth corr.

WHY. T-150 left cbm2 as the best SINGLE income-per-floor of everything
measured on this population (0.0664 median across the ten, hangs 73/170)
and bought it with turnover x2.7 (194 trades per quarter against the
base's 72 - an upper estimate, slippage not charged). Two questions the
single sweeps cannot answer, both of them the T-135 shape:

  * does cbm + k13 give a better "frequency + capital" frontier than
    k13 + corr-2 (the T-135 winner: income/floor 0.0850 over the nine
    complete configs, hangs 19/153)? k13 owns the CEILING event, cbm
    owns the deep-but-recoverable basket - different populations;
  * do cbm and corr-2 SATURATE? Both live in one coordinate, "a more
    modest target for a deep basket": corr-2 shrinks the tiered take as
    depth grows, cbm2 closes the basket on a coin of floating money.
    Whichever fires first makes the other moot.

THE corr TRAP, CHECKED BEFORE THE RUN (FINDINGS/journal 24.08,
logic/tiers.py): take_proffit_level1_corr_* is INERT while
take_proffit_level1_base_* is 0 - the corr arm would then return the
base to the cent and read as "no effect". All ten cards carry
take_proffit_level1_base_buy = take_proffit_level1_base_sell = 6
(verified by loading them, not by assuming), so corr -2 bites here,
from knee 7 onward. Same reason base_il is the corr = +1 point.

PREDICTION, WRITTEN BEFORE THE RUN (accept demands it; each pair is
judged against its BEST OWN COMPONENT, not only against the base).
Components already paid for, on this exact sample - median across the
ten configs of income/floor, hang quarters out of 170, median trades:

    base_il  116/170  0.0317  trades  72
    k13       30/170 -0.0099  trades 102
    cbm2      73/170  0.0664  trades 194
    cbm10     93/170  0.0547  trades  90
    corr_m2   91/170  0.0602  trades  90
    (T-135 reference pair k13_cm2: 19/153, 0.0850, trades 106)

  * cbm2k13 - the LEAST redundant pair, and the one I expect to win.
    k13 amputates at the ladder stop, cbm2 harvests the deep basket
    that would have recovered; cbm2 alone still leaves 73 hangs, so the
    ceiling event survives it in roughly 43 quarters and k13 has real
    work left. Numbers: hangs 25-35 of 170 (k13's neighbourhood, and it
    MUST beat cbm2's 73 by a wide margin, otherwise k13 is doing
    nothing inside the pair); income/floor 0.075-0.100, i.e. ABOVE
    cbm2's 0.0664 - beating its best component; median net_liq well
    below cbm2's 280.6, in the 30-120 band, because k13's amputation
    premium is paid in the typical quarter (the T-133 lesson: the two
    medians answer two questions); trades 200-230.
  * cbm10k13 - the same mechanism, a lazier harvester. Hangs also
    k13's (28-33): k13 owns the tail whichever cbm rides with it.
    Income/floor 0.060-0.090 but BELOW cbm2k13 - 2 dollars is reached
    earlier than 10, so more doomed baskets are harvested before the
    ceiling; median ABOVE cbm2k13 (60-160), because a basket not
    harvested early runs to its real take. So the ordering I commit to:
    income/floor cbm2k13 > cbm10k13, median cbm10k13 > cbm2k13.
  * cbm2corr - SATURATION, the nl8_cm2 shape of T-135 (that pair came
    back 0.0608 against noloss8's own 0.0610 - a component reproduced
    to the third digit). Expect hangs 65-80 (near cbm2's 73, NOT below
    60), income/floor 0.060-0.075 - inside noise of cbm2 alone, median
    250-310. If it beats cbm2 in NO coordinate by sign-by-configs of
    at least 7/10, it is declared REDUNDANT, not "weak".
  * The frontier question itself: I predict cbm2k13 TIES k13_cm2
    (0.0850) rather than opening a new frontier, and buys the tie at
    roughly twice the turnover (about 210 trades against 106). If so,
    the honest verdict is "same frontier, twice the turnover", and
    T-155's slippage is what decides between them - not this sweep.

PATH AND REUSE - same as T-131/T-132/T-133/T-135/T-150: interleaved,
written into the shared T101_GUARD_* runs.json rows, so base_il, k13,
cbm2, cbm10 and corr_m2 are read, not repaid. Only the three pairs are
paid for: 3 x 170 = 510 runs.

    python -X utf8 scripts/t160_cbm_combo_sweep.py --plan
    python -X utf8 scripts/t160_cbm_combo_sweep.py --mini      # judged first
    python -X utf8 scripts/t160_cbm_combo_sweep.py --remote
    python -X utf8 scripts/t160_cbm_combo_sweep.py --self-test
    python -X utf8 scripts/t13x_family_judge.py --arms cbm2k13 cbm10k13 cbm2corr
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

K13 = ("close_basket_at_level_base_buy:13,"
       "close_basket_at_level_base_sell:13")
CORR_M2 = ("take_proffit_level1_corr_base_buy:-2,"
           "take_proffit_level1_corr_base_sell:-2")


def cbm(threshold: int) -> str:
    """close_basket_at_floating_money on both sides, account currency."""
    return (f"close_basket_at_floating_money_base_buy:{threshold},"
            f"close_basket_at_floating_money_base_sell:{threshold}")


#: the three pairs of step A. Names are what t13x_family_judge is asked
#: for, so they must not drift from the docstring's --arms line.
COMBOS = {
    "cbm2k13": [cbm(2), K13],
    "cbm10k13": [cbm(10), K13],
    "cbm2corr": [cbm(2), CORR_M2],
}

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


def combo_arms(names=None) -> list:
    """['name=field:value,...' , ...] - the combat filter rides every arm."""
    return [f"{name}=" + ",".join(parts) + f",{VC0}"
            for name, parts in COMBOS.items()
            if not names or name in names]


def out_dir(run_id: str) -> str:
    # shared with T-101/131/132/133/135/150 on purpose: base_il, k13, cbm2,
    # cbm10 and corr_m2 already live there, so only the pairs are paid for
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


def plan() -> int:
    total = 0
    for sym, rid, _cat in CONFIGS:
        cens_p = os.path.join(ROOT, "run_catalog",
                              f"T4B_QUARTER_CENSUS_{rid}", "quarters.json")
        try:
            rows = json.load(open(cens_p, encoding="utf-8"))["rows"]
        except OSError:
            print(f"  {sym} {rid}: ПЕРЕПИСИ НЕТ")
            continue
        n_win = sum(1 for r in rows if r.get("error") is None)
        done = done_pairs(rid)
        need = sum(n_win - len(done.get(k, ())) for k in COMBOS)
        total += need
        print(f"  {sym} {rid}: окон {n_win}, осталось {need}")
    print(f"итого прогонов ~{total}; base_il/k13/cbm2/cbm10/corr_m2 "
          f"переиспользуются из T101_GUARD_*")
    return 0


def mini(remote: bool) -> int:
    """One config, one arm, on a quarter where the BASE hangs - and judged.

    A hang quarter is chosen on purpose: deep baskets are guaranteed there,
    so both halves of the pair have something to act on. A pair that returns
    the base to the cent on such a quarter is a defect (T-022: twelve runs
    once came back as the baseline because the card lacked the field), and
    the long sweep must not start on it.
    """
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
    mini_dir = os.path.join(ROOT, "run_catalog", "T160_MINI")
    os.makedirs(mini_dir, exist_ok=True)
    mini_cens = os.path.join(mini_dir, "census.json")
    json.dump({"rows": pick}, open(mini_cens, "w", encoding="utf-8"))
    arm = combo_arms(["cbm2k13"])[0]
    print(f"МИНИ: {sym} {rid}, окно {pick[0]['window']}, плечо cbm2k13")
    rc = subprocess.run(PY + ["scripts/config_ab.py", cat, rid, sym,
                              "--deposit", DEPOSIT,
                              "--workers", "0" if remote else "2",
                              "--interleaved", "--census", mini_cens,
                              "--arms", BASE_ARM, arm,
                              "--out", "run_catalog/T160_MINI"]
                        + (["--remote"] if remote else []), cwd=ROOT).returncode
    if rc:
        return rc
    rows = json.load(open(os.path.join(mini_dir, "runs.json"),
                          encoding="utf-8"))
    by = {(r["arm"], tuple(r["window"])): r for r in rows}
    w = tuple(pick[0]["window"])
    b, t = by.get(("base_il", w)), by.get(("cbm2k13", w))
    if not b or not t:
        print("МИНИ-ПРИГОВОР: НЕТ ПАРЫ - ДЕФЕКТ")
        return 3
    # "bit" = a number that could only appear if the arm actually fired
    moved = (t["trades"] != b["trades"]
             or abs((t["net_profit_liquidation"] or 0)
                    - (b["net_profit_liquidation"] or 0)) > 1
             or (t.get("hang") or 0) != (b.get("hang") or 0))
    for nm, r in (("base   ", b), ("cbm2k13", t)):
        print(f"  {nm}: сделок {r['trades']} нетликв "
              f"{r['net_profit_liquidation']:.0f} висяк {r.get('hang')} "
              f"худшая плавающая {r.get('worst_floating')}")
    print("МИНИ-ПРИГОВОР:", "ПЛЕЧО КУСАЕТ" if moved
          else "ПЛЕЧО НЕ КУСАЕТ НА КВАРТАЛЕ С ВИСЯКОМ - ДЕФЕКТ, "
               "ДЛИННЫЙ НЕ ЗАПУСКАТЬ")
    return 0 if moved else 3


def self_test() -> int:
    arms = combo_arms()
    assert len(arms) == len(COMBOS) == 3, arms
    names = [s.split("=", 1)[0] for s in arms]
    assert names == ["cbm2k13", "cbm10k13", "cbm2corr"], names
    spec = dict(s.split("=", 1) for s in arms)
    for name, body in spec.items():
        assert VC0 in body, f"{name}: боевой фильтр обязан ехать на каждом плече"
    for name, thr in (("cbm2k13", 2), ("cbm10k13", 10), ("cbm2corr", 2)):
        assert f"close_basket_at_floating_money_base_buy:{thr}" in spec[name]
        assert f"close_basket_at_floating_money_base_sell:{thr}" in spec[name]
    for name in ("cbm2k13", "cbm10k13"):
        assert "close_basket_at_level_base_buy:13" in spec[name]
        assert "close_basket_at_level_base_sell:13" in spec[name]
    assert "close_basket_at_level" not in spec["cbm2corr"]
    assert "take_proffit_level1_corr_base_buy:-2" in spec["cbm2corr"]
    assert "take_proffit_level1_corr_base_sell:-2" in spec["cbm2corr"]
    assert "take_proffit_level1_corr" not in spec["cbm2k13"]
    assert combo_arms(["cbm2corr"]) == [spec_line for spec_line in arms
                                        if spec_line.startswith("cbm2corr=")]
    assert out_dir("7c0a3368").endswith("T101_GUARD_MINI")
    assert out_dir("dbd3f158").endswith("T101_GUARD_dbd3f158")
    assert len(CONFIGS) == 10
    # the judge is asked for exactly these names - keep the two in step
    assert set(names) <= set(__doc__.split("--arms", 1)[1].split())
    print("самопроверка t160_cbm_combo_sweep: OK (три плеча собираются, "
          "фильтр 0 в каждом, k13 и corr там, где положено, каталоги семейные)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--mini", action="store_true",
                    help="один конфиг, квартал с висяком, одно плечо - и СУДИТЬ")
    ap.add_argument("--workers", default="2")
    ap.add_argument("--remote", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.plan:
        return plan()
    if a.mini:
        return mini(a.remote)

    remote_flag = ["--remote"] if a.remote else []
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
                             "--arms", *combo_arms(),
                             "--out", out_dir(rid), *remote_flag], cwd=ROOT)
    print(f"\nСВИП ЗАВЕРШЁН, всего {(time.time() - t0) / 3600:.1f} ч",
          flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
