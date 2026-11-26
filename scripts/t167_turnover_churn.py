#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-167: what 168 223 trades actually buy - costs, concentration, N_eff.

THE QUESTION, from the operator (26.08): "cbm 0.1 gave 168 223 trades, that
is a huge field of closed deals, statistically significant; can such a
performer really not be made profitable - maybe it is the settings and we
are missing something?"

Both adjectives in that question are checkable, and this instrument checks
them instead of arguing. The outcome of a grid decomposes into exactly three
terms - (many small wins) - (rare large losses) - (cost of turnover) - and
T-162 already ran the natural experiment on the third: turnover 38 439 ->
168 223 baskets (x4.4) while income per floor dollar fell 0.0136 -> 0.0067.
What T-162 did NOT record is gross-before-cost, the per-basket breakdown and
the number of INDEPENDENT bets, and without those three the address of the
problem cannot be named: "expensive turnover" (fixable by broker/symbol) and
"the shape of the task" (not fixable by settings) look identical in a card
that carries only net_profit and trades.

WHY A RE-RUN IS NEEDED AT ALL (checked by reading, before any compute).
The rows of run_catalog/T162_GOLD_CBM_LADDER/runs.json - and of every T-101
and T-102 family catalog - are built by scripts/config_ab.py:121 payload_row,
which keeps net_profit, net_profit_liquidation, hang, trades, open_baskets,
worst_floating, stopped_out and nothing else. It READS payload["cycles"] and
throws the list away, keeping one integer (the count of still-open baskets).
So per-basket P&L and cost are not recoverable from the finished cards in
principle. This driver re-runs the same 60 trials - same champion, same
window, same kwargs as t162_gold_cbm_ladder._one - and keeps the cycles.

TWO TRAPS IN THE COST TELEMETRY, both measured here rather than assumed:

  1. NEVOD_COST_STATS must be set BEFORE the engine is imported (the flag is
     read at import time), and the accumulator behind it is a module-level
     global with no reset - so a worker that runs two trials reports their
     SUM. Hence multiprocessing.Pool(maxtasksperchild=1): one trial per
     process, and cost_stats is that trial's.
  2. cost_stats["orders"] counts CALLS to the cost function, not orders. The
     money-take trigger solver calls it to price a hypothetical close, so on
     a cbm arm the counter - and the swap/commission totals with it - are
     inflated. Measured on fold0: ratio orders/levels is 1.00 on the base arm
     (clean) and 2.37 on cbm0.1 (polluted). Therefore every cost number here
     is printed WITH its pollution ratio, and the polluted arms additionally
     get a modelled-clean commission calibrated on the clean arm.

NAMING, because this project's vocabulary bites here: metrics["trades"] IS
len(payload["cycles"]) - the count of closed BASKETS, not of orders. The
order count is sum(levels) over the cycles and is a different, larger number.
The operator's "168 223 trades" are already baskets.

    python -X utf8 scripts/t167_turnover_churn.py --self-test
    python -X utf8 scripts/t167_turnover_churn.py --mini      # judged first
    python -X utf8 scripts/t167_turnover_churn.py --workers 2
    python -X utf8 scripts/t167_turnover_churn.py --judge
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

# the ONE quantile convention of this project - imported, not re-typed, so a
# fix there cannot silently disagree with the numbers printed here
from t156_bootstrap_floor import empirical_quantile        # noqa: E402
from t162_gold_cbm_ladder import (                         # noqa: E402
    DEPOSIT, DIRECTION, SYMBOL, THRESHOLDS, apply_arm, arm_name, fold_jobs)

OUT_DIR = os.path.join(ROOT, "run_catalog", "T167_TURNOVER_CHURN")
CYC_DIR = os.path.join(OUT_DIR, "cycles")
STATE = os.path.join(OUT_DIR, "rows.json")

BASE_ARM = "base"
MINI_FOLDS = ["fold0"]
MINI_ARMS = [None, 0.1]

#: XAUUSD spec constants (tick_cache/XAUUSD/spec.json), used ONLY by the
#: commission model that de-pollutes the cbm arms; the base arm's cost comes
#: from telemetry and is what calibrates the model.
CONTRACT = 100.0
COMMISSION_PCT = 0.001          # percent of notional, per DEAL
DEALS_PER_ORDER = 2             # entry and exit are charged separately

#: The four predictions, copied from docs/tasks.yaml T-167 where they were
#: written BEFORE the first run. They live in code so the instrument names its
#: own miss with a number instead of leaving that to whoever reads the report
#: - the half of the rule that keeps getting dropped (CLAUDE.md: "write the
#: prediction down BEFORE the run and name the miss with a number").
PREDICTIONS = {
    "1_cost_share_of_collapse_pct": 59.0,
    "1_cost_share_of_gross_base_pct": 9.5,
    "1_cost_share_of_gross_cbm01_pct": 54.0,
    "2_neg_top1_pct": 55.0,
    "2_neg_top10_pct": 88.0,
    "2_pos_top1_pct": 9.0,
    "2_pos_top10_pct": 25.0,
    "3_n_eff_max": 100.0,
    "3_widening_min": 30.0,
    "4_quarters_needed": 22.0,
    "4_quarters_needed_free": 19.9,
    "4_miss_factor": 2.2,
}

#: concentration is reported at these head shares, per side
HEAD_SHARES = (0.01, 0.05, 0.10)
#: block bootstrap
BOOT_PATHS = 2000
BOOT_SEED = 20260826
CI = 1.96


# ---------------------------------------------------------------------------
# stage 1: the runs (the only part that costs machine time)
# ---------------------------------------------------------------------------

def arms(mini: bool = False) -> list:
    """[(name, threshold_or_None)] - base first, then the T-162 ladder."""
    thrs = MINI_ARMS[1:] if mini else THRESHOLDS
    return [(BASE_ARM, None)] + [(arm_name(t), t) for t in thrs]


def _one(job):
    """One trial in a FRESH process: env before import, then run, then keep
    the cycles that payload_row throws away."""
    os.environ["NEVOD_COST_STATS"] = "1"     # must precede the engine import
    from datetime import datetime
    fk, champ, cfg, w0, w1, wf_row, name, thr = job
    t0 = time.time()
    try:
        from python_bridge.loadtest.supervisor_worker import run_one_trial
        from run_payload import cycle_list
        res = run_one_trial(apply_arm(cfg, thr), SYMBOL,
                            datetime.fromisoformat(w0),
                            datetime.fromisoformat(w1),
                            direction=DIRECTION,
                            check_stop_out=True, truncate_at_stop_out=True,
                            use_ledger_sweep=True, enable_swap=True,
                            enable_commission=True, delay_min_ms=0,
                            delay_max_ms=0, account_leverage=500,
                            reference_deposit=DEPOSIT)
        m = res.get("metrics") or {}
        cyc = cycle_list(res)
        os.makedirs(CYC_DIR, exist_ok=True)
        cpath = os.path.join(CYC_DIR, f"{fk}_{name}.json")
        with open(cpath, "w", encoding="utf-8") as fh:
            json.dump(cyc, fh, ensure_ascii=False)
        row = {
            "fold": fk, "arm": name, "threshold": thr, "champion": champ,
            "window": [w0, w1],
            "net_profit": m.get("net_profit"),
            "net_profit_liquidation": m.get("net_profit_liquidation"),
            "trades": m.get("trades"),
            "baskets_closed": sum(1 for c in cyc if c.get("closed")),
            "baskets_open": sum(1 for c in cyc if not c.get("closed")),
            "orders": sum(int(c.get("levels") or 0) for c in cyc),
            "cost_stats": res.get("cost_stats"),
            "lots_base": cfg.get("lots_base_buy") or cfg.get("lots_base"),
            "lot_factor": (cfg.get("multi_lots_factor_base_buy")
                           or cfg.get("multi_lots_factor_base")),
            "lot_cap_raw": cfg.get("max_lot_base_buy") or cfg.get("max_lot_base"),
            "wf_net_liq": wf_row.get("oos_net_liq"),
            "cycles_path": os.path.relpath(cpath, ROOT),
            "seconds": round(time.time() - t0, 1), "error": None}
        return row
    except Exception as e:                                  # noqa: BLE001
        return {"fold": fk, "arm": name, "threshold": thr,
                "error": f"{type(e).__name__}: {str(e)[:200]}",
                "seconds": round(time.time() - t0, 1)}


def load_rows() -> list:
    if not os.path.exists(STATE):
        return []
    with open(STATE, encoding="utf-8") as fh:
        return json.load(fh)


def run(workers: int, mini: bool, folds) -> int:
    import multiprocessing as mp
    os.makedirs(CYC_DIR, exist_ok=True)
    if mini and not folds:
        folds = MINI_FOLDS
    base_jobs = fold_jobs(folds)
    plan = [tuple(j) + (n, t) for j in base_jobs for n, t in arms(mini)]
    rows = [r for r in load_rows() if not r.get("error")]
    done = {(r.get("fold"), r.get("arm")) for r in rows}
    todo = [j for j in plan if (j[0], j[6]) not in done]
    print(f"T-167 пересчёт лесенки с сохранением корзин: ног {len(base_jobs)}, "
          f"плеч {len(arms(mini))}, к счёту {len(todo)} из {len(plan)}, "
          f"воркеров {workers}, по одному прогону на процесс"
          + (" [МИНИ]" if mini else ""))
    t0 = time.time()
    # maxtasksperchild=1: cost_stats is a process-global accumulator with no
    # reset, so a reused worker would report the SUM of its trials
    with mp.Pool(processes=workers, maxtasksperchild=1) as pool:
        for row in pool.imap_unordered(_one, todo):
            rows.append(row)
            with open(STATE, "w", encoding="utf-8") as fh:
                json.dump(rows, fh, ensure_ascii=False, indent=1)
            if row.get("error"):
                tag = f"ОШИБКА {row['error'][:70]}"
            else:
                cs = row.get("cost_stats") or {}
                cost = (cs.get("swap") or 0.0) + (cs.get("commission") or 0.0)
                tag = (f"нетто {row['net_profit']:>10,.0f}  "
                       f"корзин {row['trades']}  ордеров {row['orders']}  "
                       f"издержки {cost:>9,.0f}")
            print(f"  [{row.get('fold')} {row.get('arm')}] {tag} "
                  f"({row.get('seconds', 0):.0f} с)", flush=True)
    print(f"прогоны заняли {(time.time() - t0) / 60:.1f} мин", flush=True)
    return judge_mini(folds) if mini else judge()


# ---------------------------------------------------------------------------
# cost arithmetic
# ---------------------------------------------------------------------------

def cost_of(row) -> float:
    """Total charged cost of a run, SIGNED as the engine signs it (negative
    is a payment). Straight from telemetry - polluted on cbm arms, and the
    pollution ratio beside it says by how much."""
    cs = row.get("cost_stats") or {}
    return float(cs.get("swap") or 0.0) + float(cs.get("commission") or 0.0)


def pollution(row) -> float:
    """cost_stats['orders'] / real order count. 1.0 = telemetry is clean."""
    cs = row.get("cost_stats") or {}
    o, lv = float(cs.get("orders") or 0.0), float(row.get("orders") or 0.0)
    return (o / lv) if lv else float("nan")


def order_hours(cycles: list) -> float:
    """Sum of levels x lifetime over the baskets - the driver of SWAP.

    Swap is charged per order per rollover night, so the quantity a run's swap
    bill is proportional to is (orders alive) x (time alive), not the order
    count. Using elapsed hours as the stand-in for counted trading midnights
    is only a proxy, but every use of it below is a RATIO against the base arm
    of the SAME fold, so the weekend/Wednesday weighting cancels."""
    return sum(int(c.get("levels") or 0) * float(c.get("lifetime_hours") or 0.0)
               for c in cycles)


def calibrated_costs(rows: list, cyc_of) -> dict:
    """{(fold, arm): cost} - telemetry where it is clean, calibrated elsewhere.

    WHY NOT TELEMETRY EVERYWHERE. cost_stats counts CALLS to the cost function
    and the money-take solver calls it to price a hypothetical close, so on a
    cbm arm the swap and commission totals are inflated. The inflation is
    demonstrable without any model: divide the arm's swap by its order-hours
    and you get the effective lot per order, which must be NO LARGER than the
    base arm's (same config, same ladder, and the cbm arms' baskets are
    strictly shallower) - yet telemetry reports it 2x to 8x larger.

    WHAT IS DONE INSTEAD. Per FOLD, two rates are read off the base arm, whose
    telemetry is clean (pollution ratio 1.00 measured):

        k = swap_base / order_hours_base        [per order-hour]
        j = commission_base / orders_base       [per order]

    and the arm's bill is k * order_hours_arm + j * orders_arm.

    DIRECTION OF THE ERROR, which is what makes the result usable: the cbm
    arms run SHALLOWER baskets, so their average lot per order is smaller than
    the base arm's, so these rates OVERSTATE their cost. Overstating cost
    overstates gross (gross = net - cost). So every gross figure derived here
    is an UPPER BOUND, and it is the reading most favourable to the "turnover
    costs are to blame" hypothesis - which is exactly the hypothesis under
    test."""
    base_rate = {}
    for r in rows:
        if r.get("arm") != BASE_ARM:
            continue
        cs = r.get("cost_stats") or {}
        oh = order_hours(cyc_of(r))
        base_rate[r["fold"]] = (
            float(cs.get("swap") or 0.0) / oh if oh else 0.0,
            float(cs.get("commission") or 0.0) / max(int(r["orders"] or 1), 1))
    out = {}
    for r in rows:
        key = (r["fold"], r["arm"])
        cs = r.get("cost_stats") or {}
        if r["arm"] == BASE_ARM or abs(pollution(r) - 1.0) < 0.02:
            out[key] = float(cs.get("swap") or 0.0) + \
                float(cs.get("commission") or 0.0)
            continue
        k, j = base_rate.get(r["fold"], (None, None))
        if k is None:
            out[key] = float(cs.get("swap") or 0.0) + \
                float(cs.get("commission") or 0.0)
            continue
        out[key] = k * order_hours(cyc_of(r)) + j * int(r["orders"] or 0)
    return out


def lot_ladder(levels: int, base: float, factor: float, cap: float) -> float:
    """Sum of lots over one basket's levels: min(base * f^i, cap), i>=0.

    op_stop gap_control (all ten champions here) adds one order per level with
    the martingale lot; the cap is applied per order, as the engine does."""
    tot = 0.0
    for i in range(max(0, int(levels))):
        tot += min(base * (factor ** i), cap)
    return tot


def total_lots(cycles: list, base: float, factor: float, cap: float) -> float:
    return sum(lot_ladder(int(c.get("levels") or 0), base, factor, cap)
               for c in cycles)


def calibrate_price(comm_clean: float, lots: float) -> float:
    """Effective price implied by a CLEAN commission total.

    commission per deal = lot * contract * price * pct/100, charged twice per
    order, so comm = DEALS_PER_ORDER * (pct/100) * contract * sum(lot*price).
    Solving for price validates the lot model: if the answer is not a
    plausible gold price for the window, the model is wrong and says so."""
    k = DEALS_PER_ORDER * (COMMISSION_PCT / 100.0) * CONTRACT
    return abs(comm_clean) / (k * lots) if lots else float("nan")


def modelled_commission(lots: float, price: float) -> float:
    k = DEALS_PER_ORDER * (COMMISSION_PCT / 100.0) * CONTRACT
    return -k * lots * price


# ---------------------------------------------------------------------------
# stage 2: concentration
# ---------------------------------------------------------------------------

def concentration(values, shares=HEAD_SHARES) -> dict:
    """Share of one side's MASS carried by its largest 1/5/10 percent.

    Sides are split first, then each side is sorted by magnitude descending
    and the head share is mass(head) / mass(side). A side's share is always in
    [0, 1] and equals 1.0 when the head is the whole side, which is what makes
    the self-test's hand arithmetic possible."""
    v = np.asarray([float(x) for x in values], dtype=np.float64)
    out = {}
    for side, sel in (("pos", v > 0), ("neg", v < 0)):
        s = np.sort(np.abs(v[sel]))[::-1]
        n = len(s)
        mass = float(s.sum())
        d = {"n": n, "mass": mass if side == "pos" else -mass,
             "largest": (float(s[0]) if n else 0.0) * (1 if side == "pos" else -1)}
        for q in shares:
            # ceil, so a head is never empty while the side is not
            k = min(max(int(math.ceil(q * n)), 1), n) if n else 0
            d[q] = (float(s[:k].sum()) / mass) if mass > 0 else float("nan")
            d[f"n{q}"] = k
        out[side] = d
    return out


# ---------------------------------------------------------------------------
# stage 3: effective sample size
# ---------------------------------------------------------------------------

def block_bootstrap_mean(blocks: list, *, paths: int = BOOT_PATHS,
                         seed: int = BOOT_SEED) -> np.ndarray:
    """Mean per-basket P&L of `len(blocks)` blocks resampled WITH replacement.

    Same shape as t156_bootstrap_floor.bootstrap: draw indices, concatenate
    the drawn blocks whole, recompute the statistic on the pooled draw. A
    block is the unit that was actually OBSERVED together - here one OOS fold
    window, or one calendar week - so within-block dependence is preserved
    and only between-block dependence is cut."""
    if len(blocks) < 2:
        raise ValueError(
            f"t167: блоков {len(blocks)}, нужно минимум 2 - бутстреп по "
            f"одному блоку это точечная масса, а не распределение")
    rng = np.random.default_rng(seed)
    h = len(blocks)
    draws = rng.integers(0, h, size=(paths, h))
    sums = np.array([float(np.sum(b)) for b in blocks])
    cnts = np.array([len(b) for b in blocks], dtype=np.float64)
    tot_s = sums[draws].sum(axis=1)
    tot_n = cnts[draws].sum(axis=1)
    return tot_s / np.maximum(tot_n, 1.0)


def n_eff(values, blocks: list, *, paths: int = BOOT_PATHS,
          seed: int = BOOT_SEED) -> dict:
    """How many INDEPENDENT observations the sample is worth.

    Defined by equating confidence-interval widths: the naive interval treats
    all N baskets as independent draws, hw_iid = CI * sd / sqrt(N); the block
    interval is the spread of the block-bootstrap mean. N_eff is the N that
    would have produced the block interval under the naive formula:

        N_eff = (CI * sd / hw_block) ** 2

    The sd in the numerator is the SAMPLE sd, and at tail index alpha ~1.35
    the population variance does not exist - so this N_eff is itself an
    optimistic reading, and the caller is expected to print that."""
    v = np.asarray([float(x) for x in values], dtype=np.float64)
    n = len(v)
    sd = float(v.std(ddof=1)) if n > 1 else float("nan")
    hw_iid = CI * sd / math.sqrt(n) if n else float("nan")
    boot = block_bootstrap_mean(blocks, paths=paths, seed=seed)
    lo = empirical_quantile(np.sort(boot), 0.025)
    hi = empirical_quantile(np.sort(boot), 0.975)
    hw_block = (hi - lo) / 2.0
    ne = (CI * sd / hw_block) ** 2 if hw_block > 0 else float("inf")
    return {"n": n, "mean": float(v.mean()) if n else float("nan"), "sd": sd,
            "hw_iid": hw_iid, "ci_iid": (float(v.mean()) - hw_iid,
                                         float(v.mean()) + hw_iid),
            "hw_block": hw_block, "ci_block": (lo, hi),
            "n_blocks": len(blocks), "n_eff": ne,
            "widening": (hw_block / hw_iid) if hw_iid else float("nan")}


def week_blocks(cycles: list, key=lambda c: c.get("profit") or 0.0) -> list:
    """Baskets grouped by ISO calendar week of their OPEN time.

    A finer block than the fold: it keeps the run-of-the-mill serial
    dependence (a grid basket opens where the previous one closed) while
    giving the bootstrap enough blocks to have a shape."""
    buckets = {}
    for c in cycles:
        t = str(c.get("open_time") or "")[:10]
        if len(t) < 10:
            continue
        y, m, d = int(t[:4]), int(t[5:7]), int(t[8:10])
        import datetime as _dt
        iso = _dt.date(y, m, d).isocalendar()
        buckets.setdefault((iso[0], iso[1]), []).append(float(key(c)))
    return [np.asarray(v, dtype=np.float64)
            for _, v in sorted(buckets.items()) if len(v)]


# ---------------------------------------------------------------------------
# loading the saved cycles
# ---------------------------------------------------------------------------

def arm_cycles(rows: list, arm: str) -> dict:
    """{fold: [cycles]} for one arm, read off disk."""
    out = {}
    for r in rows:
        if r.get("arm") != arm or r.get("error") or not r.get("cycles_path"):
            continue
        p = os.path.join(ROOT, r["cycles_path"])
        if not os.path.exists(p):
            continue
        with open(p, encoding="utf-8") as fh:
            out[r["fold"]] = json.load(fh)
    return out


def closed_profits(by_fold: dict) -> list:
    return [float(c.get("profit") or 0.0)
            for f in sorted(by_fold) for c in by_fold[f] if c.get("closed")]


# ---------------------------------------------------------------------------
# the mini
# ---------------------------------------------------------------------------

def judge_mini(folds) -> int:
    """The mini passes only if the NEW columns actually carry information."""
    rows = [r for r in load_rows() if not r.get("error")]
    if not rows:
        print(f"ОТКАЗ СУДИТЬ: нет {STATE} - прогоны ещё не шли")
        return 2
    ref = {}
    p = os.path.join(ROOT, "run_catalog", "T162_GOLD_CBM_LADDER", "runs.json")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as fh:
            for r in json.load(fh):
                if not r.get("error"):
                    ref[(r.get("fold"), r.get("arm"))] = r
    print("\nМИНИ-СУД T-167: новые колонки обязаны НЕСТИ ИНФОРМАЦИЮ,")
    print("а прогон - воспроизводить T-162 до цента (иначе это другой опыт)")
    ok = True
    for r in rows:
        fk, arm = r["fold"], r["arm"]
        cs = r.get("cost_stats") or {}
        cost = cost_of(r)
        by = arm_cycles([r], arm).get(fk) or []
        pr = [float(c.get("profit") or 0.0) for c in by if c.get("closed")]
        old = ref.get((fk, arm))
        repro = (old is None
                 or abs((r["net_profit"] or 0.0) - (old["net_profit"] or 0.0)) <= 0.01)
        print(f"\n  {fk} {arm}:")
        print(f"    нетто {r['net_profit']:>12,.2f}  T-162 говорит "
              f"{'-' if old is None else format(old['net_profit'], ',.2f'):>12}"
              f"  воспроизведение {'ДА' if repro else 'НЕТ'}")
        print(f"    корзин закрыто {r['baskets_closed']:>7}  открытыми "
              f"{r['baskets_open']}  ОРДЕРОВ {r['orders']:>7} "
              f"(корзина != ордер: {r['orders'] / max(r['trades'], 1):.2f} "
              f"ордера на корзину)")
        print(f"    издержки {cost:>12,.2f} = своп {cs.get('swap', 0):,.2f} + "
              f"комиссия {cs.get('commission', 0):,.2f}")
        print(f"    ВАЛОВОЕ (нетто минус издержки) "
              f"{(r['net_profit'] or 0.0) - cost:>12,.2f}")
        print(f"    загрязнение телеметрии orders/levels = "
              f"{pollution(r):.2f}"
              + ("  (чисто)" if abs(pollution(r) - 1.0) < 0.02
                 else "  (ЗАГРЯЗНЕНО - решатель порога тоже зовёт счётчик)"))
        print(f"    сохранено корзин на диск: {len(by)}, из них закрытых "
              f"{len(pr)}")
        # the assertions: an ENABLED feature must show a number that could
        # not exist if it had not fired
        if not repro:
            print("    [FAIL] нетто разошлось с T-162 - это другой опыт")
            ok = False
        if not cs:
            print("    [FAIL] cost_stats пуст - NEVOD_COST_STATS не доехал "
                  "до импорта движка")
            ok = False
        elif abs(cost) <= 0.0:
            print("    [FAIL] издержки ровно ноль при enable_swap/commission")
            ok = False
        if len(pr) != r["baskets_closed"] or not pr:
            print("    [FAIL] корзины не сохранились - мерить концентрацию "
                  "будет не на чем")
            ok = False
        if r["orders"] < r["trades"]:
            print("    [FAIL] ордеров меньше корзин - счётчик уровней сломан")
            ok = False
    # the two arms must DIFFER, or the ladder is a copy of the base
    base = next((r for r in rows if r["arm"] == BASE_ARM), None)
    other = next((r for r in rows if r["arm"] != BASE_ARM), None)
    if base and other:
        moved = [k for k in ("net_profit", "trades", "orders")
                 if base.get(k) != other.get(k)]
        cb, co = cost_of(base), cost_of(other)
        print(f"\n  ПЛЕЧО ПРОТИВ БАЗЫ: сдвинулось "
              f"{', '.join(moved) if moved else 'НИЧЕГО'}; "
              f"издержки {cb:,.0f} -> {co:,.0f}")
        if not moved:
            print("    [FAIL] плечо - копия базы")
            ok = False
    print(f"\nМИНИ {'ЗАСЧИТАН' if ok else 'ПРОВАЛЕН'} - "
          + ("валовое, издержки и корзины добыты, база воспроизводит T-162"
             if ok else "полный пересчёт не пускать"))
    return 0 if ok else 3


# ---------------------------------------------------------------------------
# the four measurements
# ---------------------------------------------------------------------------

def judge() -> int:
    rows = [r for r in load_rows() if not r.get("error")]
    if not rows:
        print(f"ОТКАЗ СУДИТЬ: нет {STATE} - прогоны ещё не шли")
        return 2
    names = [n for n, _ in arms()]
    names = [n for n in names if any(r["arm"] == n for r in rows)]
    if BASE_ARM not in names:
        print("ОТКАЗ СУДИТЬ: базовой руки нет, сравнивать не с чем")
        return 2

    L = []
    A = L.append
    A("")
    A("T-167 РАЗБОР ОБОРОТА: золото buy-only, фильтр 0, депозит "
      f"{DEPOSIT:,.0f}; лесенка T-162 пересчитана с сохранением корзин")
    A("")

    # ---- shared per-arm aggregation -------------------------------------
    _cache = {}

    def cyc_of(r):
        k = (r["fold"], r["arm"])
        if k not in _cache:
            p = os.path.join(ROOT, r.get("cycles_path") or "")
            with open(p, encoding="utf-8") as fh:
                _cache[k] = json.load(fh)
        return _cache[k]

    clean = calibrated_costs(rows, cyc_of)
    agg = {}
    for n in names:
        rs = [r for r in rows if r["arm"] == n]
        by = arm_cycles(rows, n)
        pr = closed_profits(by)
        cost = sum(clean[(r["fold"], r["arm"])] for r in rs)
        net = sum(float(r["net_profit"] or 0.0) for r in rs)
        netliq = sum(float(r["net_profit_liquidation"] or 0.0) for r in rs)
        agg[n] = {
            "rows": rs, "by_fold": by, "profits": pr, "n_legs": len(rs),
            "baskets": sum(int(r["trades"] or 0) for r in rs),
            "orders": sum(int(r["orders"] or 0) for r in rs),
            "open": sum(int(r["baskets_open"] or 0) for r in rs),
            "net": net, "netliq": netliq, "cost": cost,
            "gross": net - cost,
            "swap": sum(float((r.get("cost_stats") or {}).get("swap") or 0.0)
                        for r in rs),
            "comm": sum(float((r.get("cost_stats") or {}).get("commission")
                              or 0.0) for r in rs),
            "poll": (sum(float((r.get("cost_stats") or {}).get("orders") or 0.0)
                         for r in rs)
                     / max(sum(int(r["orders"] or 0) for r in rs), 1)),
            "oh": sum(order_hours(cyc_of(r)) for r in rs),
            "cost_tel": sum(cost_of(r) for r in rs),
        }

    # ---- 1. COST SHARE ---------------------------------------------------
    A("=" * 78)
    A("1. ДОЛЯ ИЗДЕРЖЕК: валовое до издержек против нетто")
    A("=" * 78)
    b = agg[BASE_ARM]
    A("  ТЕЛЕМЕТРИЯ ПЛЕЧ ЗАВЫШЕНА, и это доказывается БЕЗ МОДЕЛИ. Счётчик")
    A("  издержек считает ВЫЗОВЫ функции, а решатель денежного порога зовёт")
    A("  её, чтобы оценить гипотетическое закрытие. Улика - эффективный ЛОТ")
    A("  НА ОРДЕР (своп на ордер-час): конфиг лестницы у всех плеч один и")
    A("  тот же, а корзины плеч МЕЛЬЧЕ базовых, поэтому лот на ордер у плеча")
    A("  физически не может быть больше базового:")
    A("плечо       КОРЗИН  ордеров   ордер-часов  ордеров/корзину"
      "   лот/ордер(телем.)   против базы")
    for n in names:
        s = agg[n]
        eff = abs(s["swap"]) / max(s["oh"], 1e-9)
        eff_b = abs(b["swap"]) / max(b["oh"], 1e-9)
        A(f"{n:<9}{s['baskets']:>12,}{s['orders']:>9,}{s['oh']:>14,.0f}"
          f"{s['orders'] / max(s['baskets'], 1):>17.2f}{eff:>20.5f}"
          f"{eff / eff_b:>14.2f}x"
          + ("" if abs(s["poll"] - 1.0) < 0.02 else "  <- невозможно"))
    A("")
    A("  ПОЭТОМУ издержки плеч посчитаны по СТАВКАМ БАЗОВОЙ РУКИ ТОЙ ЖЕ НОГИ")
    A("  (её телеметрия чистая, загрязнение 1.00): своп по ставке на")
    A("  ОРДЕР-ЧАС, комиссия по ставке на ОРДЕР. Ставки базы ЗАВЫШАЮТ")
    A("  издержку плеча (у плеча корзины мельче, лоты не больше), а")
    A("  завышенная издержка даёт ЗАВЫШЕННОЕ валовое - то есть всё валовое")
    A("  ниже это ВЕРХНЯЯ ГРАНИЦА и самое благоприятное чтение для версии")
    A("  «виноват оборот». Именно эта версия и проверяется.")
    A("")
    A("плечо     ног  КОРЗИН(сделок)  ордеров  ВАЛОВОЕ(верх)      издержки"
      "       НЕТТО  изд/вал")
    for n in names:
        s = agg[n]
        share = abs(s["cost"]) / s["gross"] * 100 if s["gross"] > 0 \
            else float("nan")
        A(f"{n:<9}{s['n_legs']:>4}{s['baskets']:>16,}{s['orders']:>9,}"
          f"{s['gross']:>15,.0f}{s['cost']:>14,.0f}{s['net']:>12,.0f}"
          f"{share:>8.1f}%")
    A("")
    A("  РАЗЛОЖЕНИЕ ПАДЕНИЯ НЕТТО против базы: сколько съел ОБОРОТ, а")
    A("  сколько - потеря ВАЛОВОГО эджа (срезанные победители):")
    A("плечо       КОРЗИН  нетто минус базы   съели ИЗДЕРЖКИ   потеряно ВАЛОВОГО"
      "   доля издержек")
    for n in names:
        if n == BASE_ARM:
            continue
        s = agg[n]
        dn = s["net"] - b["net"]
        d_cost = s["cost"] - b["cost"]          # negative = paid more
        d_gross = s["gross"] - b["gross"]
        sh = abs(d_cost) / (abs(d_cost) + abs(d_gross)) * 100 \
            if (d_cost or d_gross) else float("nan")
        A(f"{n:<9}{s['baskets']:>12,}{dn:>18,.0f}{d_cost:>17,.0f}"
          f"{d_gross:>20,.0f}{sh:>15.1f}%")
    A("")
    per_b_base = b["gross"] / max(b["baskets"], 1)
    per_c_base = abs(b["cost"]) / max(b["baskets"], 1)
    A(f"  БАЗОВАЯ РУКА, числа ТОЧНЫЕ (телеметрия чистая, загрязнение "
      f"{b['poll']:.2f}):")
    A(f"    валовое на корзину {per_b_base:+,.4f}, издержка на корзину "
      f"{per_c_base:,.4f}, нетто на корзину "
      f"{b['net'] / max(b['baskets'], 1):+,.4f} на {b['baskets']:,} корзинах")
    if per_b_base > 0:
        be = b["gross"] / per_c_base
        A(f"    ОБОРОТ, ГДЕ ИЗДЕРЖКА СЪЕЛА БЫ ВЕСЬ ВАЛОВЫЙ ПЛЮС, ЕСЛИ БЫ "
          f"ВАЛОВОЕ НЕ МЕНЯЛОСЬ:")
        A(f"    {be:,.0f} корзин за те же {b['n_legs']} ног (наблюдается "
          f"{b['baskets']:,}, запас x{be / max(b['baskets'], 1):.2f}).")
        A("    Это КОНТРФАКТ: таблица выше показывает, что валовое как раз НЕ")
        A("    держится при росте оборота, поэтому настоящий предел ближе.")
    A("")

    # ---- 2. CONCENTRATION ------------------------------------------------
    A("=" * 78)
    A("2. КОНЦЕНТРАЦИЯ: закрытые КОРЗИНЫ, отсортированные по величине")
    A("=" * 78)
    A("  (доля МАССЫ своей стороны, которую несут крупнейшие 1/5/10 "
      "процентов)")
    A("плечо      КОРЗИН   плюс.корзин   верх1%   верх5%  верх10%"
      "   минус.корзин   верх1%   верх5%  верх10%")
    conc = {}
    for n in names:
        pr = agg[n]["profits"]
        c = concentration(pr)
        conc[n] = c
        p, q = c["pos"], c["neg"]
        A(f"{n:<9}{agg[n]['baskets']:>10,}{p['n']:>14,}"
          f"{p[0.01] * 100:>8.1f}%{p[0.05] * 100:>8.1f}%{p[0.10] * 100:>8.1f}%"
          f"{q['n']:>15,}"
          f"{q[0.01] * 100:>8.1f}%{q[0.05] * 100:>8.1f}%{q[0.10] * 100:>8.1f}%")
    A("")
    A("  КРУПНЕЙШИЕ ОДИНОЧНЫЕ СОБЫТИЯ против всего итога плеча:")
    A("плечо      КОРЗИН   крупнейший плюс   крупнейший минус"
      "   он же в долях НЕТТО   висяк(незакрытое)")
    for n in names:
        s, c = agg[n], conc[n]
        hang = s["netliq"] - s["net"]
        rel = abs(c["neg"]["largest"]) / abs(s["net"]) if s["net"] else float("nan")
        A(f"{n:<9}{s['baskets']:>10,}{c['pos']['largest']:>18,.0f}"
          f"{c['neg']['largest']:>19,.0f}{rel:>22.2f}{hang:>20,.0f}")
    A("")
    A("  ЧТО ЭТО ЗНАЧИТ ДЛЯ АРГУМЕНТА «МНОГО СДЕЛОК»: если верхний процент")
    A("  корзин несёт большую часть массы своей стороны, то размер выборки")
    A("  описывает не то событие, которое решает итог.")
    A("")

    # ---- 3. EFFECTIVE SAMPLE SIZE ----------------------------------------
    A("=" * 78)
    A("3. ЭФФЕКТИВНЫЙ РАЗМЕР ВЫБОРКИ: сколько здесь НЕЗАВИСИМЫХ ставок")
    A("=" * 78)
    A("  блок = наблюдённая вместе единица. Два разреза: НЕДЕЛЯ (мелкий,")
    A("  щадящий) и КВАРТАЛ-НОГА (честный: соседние корзины делят режим).")
    A("плечо      КОРЗИН    ордеров  среднее/корзину   ДИ(наивный,+-)"
      "   ДИ(блок-неделя,+-)  расширение      N_eff  сделок/N_eff")
    ne_all = {}
    for n in names:
        pr = agg[n]["profits"]
        if len(pr) < 50:
            A(f"{n:<9}  выборка мала ({len(pr)}), пропуск")
            continue
        wb = week_blocks([c for f in sorted(agg[n]["by_fold"])
                          for c in agg[n]["by_fold"][f] if c.get("closed")])
        try:
            d = n_eff(pr, wb)
        except ValueError as e:
            A(f"{n:<9}  {e}")
            continue
        ne_all[n] = d
        A(f"{n:<9}{agg[n]['baskets']:>10,}{agg[n]['orders']:>10,}"
          f"{d['mean']:>17.4f}{d['hw_iid']:>17.4f}{d['hw_block']:>21.4f}"
          f"{d['widening']:>12.1f}x{d['n_eff']:>11,.0f}"
          f"{agg[n]['baskets'] / max(d['n_eff'], 1e-9):>14.2f}"
          + ("" if d["widening"] >= 1.0 else "  <- блок УЖЕ наивного: "
             "зависимость этим разрезом не ловится"))
    A("")
    A("  ТО ЖЕ, НО БЛОК = НОГА (квартал). Блоков всего десять, поэтому это")
    A("  оценка с широким ДИ - и именно она соответствует тому, как эти")
    A("  данные РОЖДАЛИСЬ (один путь, десять кварталов):")
    A("плечо      КОРЗИН  среднее/корзину   ДИ(блок-квартал,+-)"
      "  расширение      N_eff  сделок/N_eff")
    for n in names:
        pr = agg[n]["profits"]
        fb = [np.asarray([float(c.get("profit") or 0.0)
                          for c in agg[n]["by_fold"][f] if c.get("closed")])
              for f in sorted(agg[n]["by_fold"])]
        fb = [x for x in fb if len(x)]
        if len(pr) < 50 or len(fb) < 2:
            continue
        d = n_eff(pr, fb)
        A(f"{n:<9}{agg[n]['baskets']:>10,}{d['mean']:>17.4f}"
          f"{d['hw_block']:>22.4f}{d['widening']:>12.1f}x{d['n_eff']:>11,.0f}"
          f"{agg[n]['baskets'] / max(d['n_eff'], 1e-9):>14.2f}"
          + ("" if d["widening"] >= 1.0 else "  <- блоков мало, разрешение "
             "исчерпано"))
    A("")
    A("  ГЛАВНОЕ. Всё выше - о среднем ЗАКРЫТОЙ корзины, и оно положительно")
    A("  у всех плеч. Но деньги считаются по НОГЕ, вместе с висяком, а ног")
    A("  ровно десять. Вот тот же бутстрэп по НОГАМ (блок = нога, величина -")
    A("  нетто с ликвидацией, то есть с висяком):")
    A("плечо      КОРЗИН  ног   медиана ноги    среднее ноги"
      "        ДИ95 среднего ноги      ноль внутри ДИ")
    for n in names:
        s = agg[n]
        legs = np.asarray([float(r["net_profit_liquidation"] or 0.0)
                           for r in s["rows"]], dtype=np.float64)
        if len(legs) < 2:
            continue
        blocks = [np.array([x]) for x in legs]
        boot = block_bootstrap_mean(blocks, paths=BOOT_PATHS, seed=BOOT_SEED)
        srt = np.sort(boot)
        lo = empirical_quantile(srt, 0.025)
        hi = empirical_quantile(srt, 0.975)
        zero_in = lo <= 0.0 <= hi
        A(f"{n:<9}{s['baskets']:>10,}{len(legs):>5}"
          f"{float(np.median(legs)):>15,.0f}{float(legs.mean()):>16,.0f}"
          f"{lo:>15,.0f} .. {hi:<12,.0f}"
          f"{'ДА - доходность НЕ ОТЛИЧИМА ОТ НУЛЯ' if zero_in else 'нет':>12}")
    A("")
    A("  Ширина этого ДИ - и есть ответ на «168 тысяч сделок это же много».")
    A("  Сделок много, а НОГ десять, и решает одна из них.")
    A("")
    A("  СХОДИМОСТЬ ПРИ alpha ~1.35 (индекс хвоста золотых экскурсий,")
    A("  память проекта). Дисперсии не существует, поэтому ДИ выше сам по")
    A("  себе оптимистичен: он посчитан через ВЫБОРОЧНОЕ sd, которое при")
    A("  alpha < 2 не сходится ни к чему. Точность растёт как N^(1-1/alpha)")
    A("  = N^0.26, а не N^0.5:")
    for mult, lbl in ((4.4, "оборот x4.4 (база -> cbm0.1)"),
                      (10.0, "оборот x10"), (100.0, "оборот x100")):
        A(f"    {lbl:<32} точность x{mult ** 0.26:>5.2f}, "
          f"издержки x{mult:<6.1f} - обмен "
          f"{'убыточный' if mult ** 0.26 < mult else '?'}")
    A(f"    чтобы удвоить точность, нужен оборот x{2 ** (1 / 0.26):,.0f} "
      f"(при N^0.5 хватило бы x4)")
    A("")

    # ---- 4. BREAK-EVEN ---------------------------------------------------
    A("=" * 78)
    A("4. ЧТО НУЖНО, ЧТОБЫ ВЫШЛО В ПЛЮС")
    A("=" * 78)
    for n in names:
        s, c = agg[n], conc[n]
        legs, net, gross = s["n_legs"], s["net"], s["gross"]
        hang = s["netliq"] - s["net"]
        pos, neg = c["pos"], c["neg"]
        A("")
        A(f"  ПЛЕЧО {n} - корзин {s['baskets']:,}, ордеров {s['orders']:,}, "
          f"ног {legs}")
        A(f"    средний выигрыш {pos['mass'] / max(pos['n'], 1):+.4f} на "
          f"{pos['n']:,} плюсовых корзинах")
        A(f"    средний проигрыш {neg['mass'] / max(neg['n'], 1):+.4f} на "
          f"{neg['n']:,} минусовых корзинах")
        A(f"    ХВОСТОВОЙ проигрыш (крупнейшая закрытая корзина) "
          f"{neg['largest']:+,.0f}")
        A(f"    издержка на корзину "
          f"{abs(s['cost']) / max(s['baskets'], 1):.4f}")
        A(f"    закрытый итог {net:+,.0f} за {legs} ног (кварталов) = "
          f"{net / max(legs, 1):+,.0f} за квартал")
        crash = abs(hang) if hang < -1.0 else abs(neg["largest"])
        what = "висяк (незакрытая корзина на конце)" if hang < -1.0 \
            else "крупнейшая закрытая корзина"
        A(f"    КРУПНЫЙ ПРОИГРЫШ, который решает итог: {crash:,.0f} "
          f"({what})")
        if net > 0 and crash > 0:
            q_needed = crash / (net / max(legs, 1))
            q_obs = float(legs)                 # exactly one such event seen
            A(f"    безубыток требует такого события не чаще, чем раз в "
              f"{q_needed:,.1f} квартала ({q_needed / 4:,.1f} года)")
            A(f"    наблюдается раз в {q_obs:,.1f} квартала "
              f"({q_obs / 4:,.1f} года) - промах в "
              f"x{q_needed / q_obs:,.2f}")
            g_free = s["gross"]
            if g_free > 0:
                q_free = crash / (g_free / max(legs, 1))
                A(f"    ПРИ НУЛЕВЫХ ИЗДЕРЖКАХ (валовое {g_free:+,.0f}, и это "
                  f"ВЕРХНЯЯ граница валового, то есть самое")
                A(f"    благоприятное чтение для версии «виноват оборот»): не "
                  f"чаще раза в {q_free:,.1f} квартала "
                  f"({q_free / 4:,.1f} года) - остаточный промах "
                  f"x{q_free / q_obs:,.2f}")
                A("    => торг за спред/комиссию/своп "
                  + ("НЕ закрывает разрыв: даже БЕСПЛАТНАЯ торговля "
                     "оставляет промах"
                     if q_free > q_obs else
                     "ЗАКРЫВАЕТ разрыв - адресат «стоимость оборота»"))
        else:
            A(f"    закрытый итог не положителен ({net:+,.0f}) - частота "
              f"крупного проигрыша не спасает при любой величине")
    A("")
    A("=" * 78)
    A("5. ПРЕДСКАЗАНИЯ ПРОТИВ ИЗМЕРЕННОГО - промах числом")
    A("=" * 78)
    A("  (записаны в docs/tasks.yaml T-167 ДО первого прогона)")
    worst = agg.get("cbm0.1") or agg[names[-1]]
    got = {}
    b = agg[BASE_ARM]
    d_cost = worst["cost"] - b["cost"]
    d_gross = worst["gross"] - b["gross"]
    got["1_cost_share_of_collapse_pct"] = (
        abs(d_cost) / (abs(d_cost) + abs(d_gross)) * 100
        if (d_cost or d_gross) else float("nan"))
    got["1_cost_share_of_gross_base_pct"] = (
        abs(b["cost"]) / b["gross"] * 100 if b["gross"] > 0 else float("nan"))
    got["1_cost_share_of_gross_cbm01_pct"] = (
        abs(worst["cost"]) / worst["gross"] * 100 if worst["gross"] > 0
        else float("nan"))
    cb = conc[BASE_ARM]
    got["2_neg_top1_pct"] = cb["neg"][0.01] * 100
    got["2_neg_top10_pct"] = cb["neg"][0.10] * 100
    got["2_pos_top1_pct"] = cb["pos"][0.01] * 100
    got["2_pos_top10_pct"] = cb["pos"][0.10] * 100
    if BASE_ARM in ne_all:
        got["3_n_eff_max"] = ne_all[BASE_ARM]["n_eff"]
        got["3_widening_min"] = ne_all[BASE_ARM]["widening"]
    bl = [float(r["net_profit_liquidation"] or 0.0) for r in b["rows"]]
    hang_b = b["netliq"] - b["net"]
    crash_b = abs(hang_b) if hang_b < -1.0 else abs(cb["neg"]["largest"])
    if b["net"] > 0 and crash_b > 0:
        got["4_quarters_needed"] = crash_b / (b["net"] / max(b["n_legs"], 1))
        got["4_miss_factor"] = got["4_quarters_needed"] / b["n_legs"]
    if b["gross"] > 0 and crash_b > 0:
        got["4_quarters_needed_free"] = crash_b / (b["gross"] / max(b["n_legs"], 1))
    A("величина                                    предсказано   измерено"
      "     промах")
    for k, want in PREDICTIONS.items():
        have = got.get(k)
        if have is None or (isinstance(have, float) and math.isnan(have)):
            A(f"{k:<44}{want:>12.1f}          -   не измерено")
            continue
        rel = (have / want) if want else float("inf")
        A(f"{k:<44}{want:>12.1f}{have:>11.1f}     x{rel:>6.2f}")
    A("")
    A("=" * 78)

    text = "\n".join(L)
    print(text, flush=True)
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, "report.txt"), "w", encoding="utf-8") as fh:
        fh.write(text + "\n")
    print(f"[written] {os.path.join(OUT_DIR, 'report.txt')}")
    return 0


# ---------------------------------------------------------------------------
# self-test: synthetic data with a hand-computable answer
# ---------------------------------------------------------------------------

def self_test() -> int:
    fails = []

    def check(label, got, want, tol=1e-9):
        ok = abs(float(got) - float(want)) <= tol
        print(f"  [{'ok ' if ok else 'FAIL'}] {label}: получено {got}, "
              f"руками {want}")
        if not ok:
            fails.append(label)

    print("КОНЦЕНТРАЦИЯ на синтетике с известным ответом:")
    # 100 wins of exactly 1.0 -> perfectly flat: the top 1 of 100 carries
    # exactly 1/100 of the mass, the top 5 exactly 5/100, the top 10 10/100.
    # 100 losses: one of -900 and 99 of -1 -> negative mass 999; the top 1
    # (ceil(0.01*100) = 1 item) carries 900/999.
    vals = [1.0] * 100 + [-900.0] + [-1.0] * 99
    c = concentration(vals)
    check("плюс: доля верхнего 1 процента (плоская сторона)",
          c["pos"][0.01], 0.01)
    check("плюс: доля верхних 5 процентов", c["pos"][0.05], 0.05)
    check("плюс: доля верхних 10 процентов", c["pos"][0.10], 0.10)
    check("плюс: масса", c["pos"]["mass"], 100.0)
    check("минус: доля верхнего 1 процента (один гигант)",
          c["neg"][0.01], 900.0 / 999.0, 1e-12)
    check("минус: доля верхних 10 процентов",
          c["neg"][0.10], (900.0 + 9.0) / 999.0, 1e-12)
    check("минус: крупнейший", c["neg"]["largest"], -900.0)
    check("минус: масса", c["neg"]["mass"], -999.0)
    check("минус: размер головы в 1 процент от 100", c["neg"]["n0.01"], 1)
    # a head is never empty while the side is not: 1 percent of 10 is 0.1
    c2 = concentration([-5.0] * 10)
    check("голова не пуста при 1 проценте от 10 наблюдений",
          c2["neg"][0.01], 0.1)
    # a side that does not exist must be nan, not zero posing as a measurement
    c3 = concentration([1.0, 2.0])
    ok = math.isnan(c3["neg"][0.01]) and c3["neg"]["n"] == 0
    print(f"  [{'ok ' if ok else 'FAIL'}] пустая сторона даёт nan, а не ноль: "
          f"n={c3['neg']['n']}, доля={c3['neg'][0.01]}")
    if not ok:
        fails.append("пустая сторона")

    print("\nN_eff на синтетике с известным ответом:")
    # Perfectly DEPENDENT blocks: every block is a constant repeated m times,
    # so the block bootstrap sees exactly one number per block and the mean of
    # a resampled path is the mean of the drawn block constants. The sample
    # then carries as much information as `n_blocks` observations, not as much
    # as n_blocks*m. So N_eff must land near the BLOCK count, and the ratio
    # n/N_eff must land near m. That is the whole claim of this section, on
    # data where it is true by construction.
    rng = np.random.default_rng(7)
    m, k = 200, 40
    consts = rng.normal(0.0, 1.0, size=k)
    blocks = [np.full(m, c) for c in consts]
    vals = np.concatenate(blocks)
    d = n_eff(vals, blocks, paths=4000, seed=11)
    print(f"  наблюдений {d['n']}, блоков {d['n_blocks']} по {m} копий; "
          f"N_eff {d['n_eff']:.1f}, n/N_eff {d['n'] / d['n_eff']:.1f} "
          f"(руками: N_eff ~ {k}, n/N_eff ~ {m})")
    ok = 0.5 * k <= d["n_eff"] <= 2.0 * k
    print(f"  [{'ok ' if ok else 'FAIL'}] N_eff в пределах x2 от числа блоков "
          f"{k}")
    if not ok:
        fails.append("N_eff на зависимых блоках")
    ok = d["widening"] > 5.0
    print(f"  [{'ok ' if ok else 'FAIL'}] блочный ДИ шире наивного в "
          f"{d['widening']:.1f} раза (ждём заметно больше 1)")
    if not ok:
        fails.append("расширение ДИ")

    # INDEPENDENT data: blocks of length 1 carry no dependence, so N_eff must
    # come back to n itself - the instrument must not manufacture dependence
    # where there is none.
    iid = rng.normal(0.0, 1.0, size=2000)
    d2 = n_eff(iid, [np.array([x]) for x in iid], paths=4000, seed=13)
    ratio = d2["n_eff"] / d2["n"]
    ok = 0.5 <= ratio <= 2.0
    print(f"  [{'ok ' if ok else 'FAIL'}] на НЕЗАВИСИМЫХ данных N_eff "
          f"{d2['n_eff']:,.0f} против n {d2['n']:,} (отношение {ratio:.2f}, "
          f"ждём около 1)")
    if not ok:
        fails.append("N_eff на независимых данных")

    try:
        n_eff([1.0, 2.0], [np.array([1.0, 2.0])])
        print("  [FAIL] бутстреп по ОДНОМУ блоку не вызвал отказа")
        fails.append("отказ на одном блоке")
    except ValueError as e:
        print(f"  [ok ] бутстреп по одному блоку отвергнут: {str(e)[:60]}")

    print("\nМОДЕЛЬ ИЗДЕРЖЕК, обратимость калибровки:")
    # commission = 2 * (0.001/100) * 100 * lots * price = 0.002 * lots * price
    # 50 lots at 2000 -> 0.002 * 50 * 2000 = 200.0
    check("комиссия по модели", -modelled_commission(50.0, 2000.0), 200.0, 1e-9)
    check("калибровка возвращает цену", calibrate_price(-200.0, 50.0), 2000.0,
          1e-9)
    # lot ladder: base 0.02, f 2.0, cap 0.05 -> 0.02, 0.04, 0.05, 0.05
    check("лестница лота с потолком", lot_ladder(4, 0.02, 2.0, 0.05),
          0.02 + 0.04 + 0.05 + 0.05, 1e-12)
    check("лестница нулевой длины", lot_ladder(0, 0.02, 2.0, 0.05), 0.0)

    print("\nСБОРКА ПЛЕЧ И ОТКАЗЫ:")
    got = [n for n, _ in arms()]
    ok = got == ["base", "cbm2", "cbm1", "cbm0.5", "cbm0.3", "cbm0.1"]
    print(f"  [{'ok ' if ok else 'FAIL'}] плечи совпадают с лесенкой T-162: "
          f"{got}")
    if not ok:
        fails.append("состав плеч")
    global STATE
    keep = STATE
    try:
        STATE = os.path.join(OUT_DIR, "__no_such_rows__.json")
        ok = judge() == 2 and judge_mini(None) == 2
        print(f"  [{'ok ' if ok else 'FAIL'}] суд на пустом каталоге "
              f"ОТКАЗЫВАЕТ, а не печатает нули")
        if not ok:
            fails.append("отказ на пустом каталоге")
    finally:
        STATE = keep

    print("")
    print(f"самопроверка t167_turnover_churn: "
          f"{'ПРОЙДЕНА' if not fails else 'ПРОВАЛЕНА -> ' + ', '.join(fails)}")
    return 1 if fails else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--folds", default=None)
    ap.add_argument("--judge", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    folds = [x.strip() for x in a.folds.split(",")] if a.folds else None
    if a.self_test:
        return self_test()
    if a.judge:
        return judge()
    return run(a.workers, a.mini, folds)


if __name__ == "__main__":
    sys.exit(main())
