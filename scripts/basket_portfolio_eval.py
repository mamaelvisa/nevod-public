# -*- coding: utf-8 -*-
"""Joint-account evaluation of a multi-currency basket (project direction
2026-07-29: stable profit, MINIMAL BALANCE RISK, judged by the JOINT
drawdown - regimes correlate across pairs, Denya p.213, so per-leg DD lies).

FAST per-leg path: each leg is run once through the compiled engine
(supervisor_worker.run_one_trial, ~40s/6mo vs the interleaved
basket_seismo.run_portfolio's ~15min+ Python merged-event loop). The legs'
realized cycles are then merged onto ONE shared-account balance curve to
read the JOINT drawdown and the DD-episode concurrency (are the legs' dips
CONCURRENT = diversification failing, or staggered = working). This assumes
no shared-account margin stop-out couples the legs; each leg is checked for
its own stop-out and the run flags it if any leg breaches (then the summed
curve is a floor, not exact - re-run the slow true-joint path to confirm).

  - joint net_liq   = sum of per-leg net_profit_liquidation (close-now honest)
  - joint balance DD = deepest peak-to-trough of the summed realized curve
  - concurrent_dd_frac = share of days >=2 legs are simultaneously underwater

Optional --derisk SYM:SIDE:mult_delta:step_factor tightens one fragile side
(the per-side derisk that beat the account guard in task #14: lower the
losing side's mult_stop, widen its grid step) - to measure how much it cuts
the joint tail on a stress window (e.g. the fold1 2024-H2 regime).

    python -X utf8 scripts/basket_portfolio_eval.py \
        --configs run_catalog/_basket_tmp/USDCAD_d103ca06.json:USDCAD ... \
        --from 2022-06-01 --to 2026-07-27 [--deposit 10000] [--out result.json]
        [--derisk USDCAD:sell:-0.15:1.5]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
# T-119: общий извлекатель списка корзин, см. его шапку
import run_payload  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402


def _apply_derisk(cfg: dict, side: str, mult_delta: float, step_factor: float) -> dict:
    """Per-side derisk (task #14): on the fragile SIDE lower mult_stop by
    mult_delta (fewer averaging steps before the stop) and widen the grid step
    by step_factor. Returns a NEW config dict."""
    d = dict(cfg)
    ms, gs = f"mult_stop_base_{side}", f"grid_step_base_pips_{side}"
    # mult_stop and grid_step are INTEGER EA inputs (whole-number validation) -
    # round the derisked value and keep it >= 1, or the config is rejected.
    if d.get(ms) is not None:
        d[ms] = max(1, int(round(float(d[ms]) + mult_delta * float(d[ms]))))
    if d.get(gs) is not None:
        d[gs] = max(1, int(round(float(d[gs]) * step_factor)))
    return d


def _leg_balance_series(cycles: list, deposit: float) -> "pd.Series":
    """Per-leg realized balance step-curve from closed cycles (close_time,
    profit) - deposit + cumulative realized profit, indexed by close time."""
    rows = [(c.get("close_time"), c.get("profit") or 0.0) for c in cycles
            if c.get("closed") and c.get("close_time")]
    if not rows:
        return pd.Series(dtype="float64")
    rows.sort()
    ts = pd.to_datetime([r[0] for r in rows])
    bal = deposit + np.cumsum([r[1] for r in rows])
    return pd.Series(bal, index=ts)


def evaluate(configs: dict, date_from: datetime, date_to: datetime,
             deposit: float, stop_out: float | None) -> dict:
    from python_bridge.loadtest.supervisor_worker import run_one_trial
    per_leg, balances = [], {}
    joint_net_liq = 0.0
    any_stop = False
    for sym, cfg in configs.items():
        res = run_one_trial(
            cfg, sym, date_from, date_to, reference_deposit=deposit,
            check_stop_out=True, truncate_at_stop_out=True, account_leverage=500,
            stop_out_level_percent=(stop_out if stop_out is not None else -1.0),
            enable_swap=True, enable_commission=True, use_ledger_sweep=False,
            delay_min_ms=0, delay_max_ms=0)
        m = res.get("metrics", res) if isinstance(res, dict) else {}
        # T-119: список берётся ОДНИМ способом, по типу, а не по порядку
        # ключей - см. scripts/run_payload.py.
        cycles = run_payload.cycle_list(res)
        nl = float(m.get("net_profit_liquidation") or 0.0)
        joint_net_liq += nl
        # stop_out - на уровне payload; из metrics это всегда None, то есть
        # stopped был ВСЕГДА False, включая разорённый счёт (найдено 14.08)
        stopped = bool(((res.get("stop_out") or {}).get("outcome")
                        or {}).get("stopped_out"))
        any_stop = any_stop or stopped
        balances[sym] = _leg_balance_series(cycles, deposit)
        per_leg.append({
            "symbol": sym, "net_liq": round(nl, 1),
            "net": round(float(m.get("net_profit") or 0.0), 1),
            "dd_pct": m.get("balance_max_drawdown_abs_pct"),
            "trades": m.get("trades"), "stopped_out": stopped,
        })

    # JOINT balance curve on a shared daily grid (one account = summed legs)
    grid = pd.date_range(date_from, date_to, freq="D")
    joint = pd.Series(0.0, index=grid)
    leg_dd = {}
    for sym, s in balances.items():
        if s.empty:
            aligned = pd.Series(deposit, index=grid)
        else:
            aligned = s.reindex(grid.union(s.index)).ffill().reindex(grid).fillna(deposit)
        joint = joint + (aligned - deposit)          # each leg contributes its PnL
        peak = np.maximum.accumulate(aligned.values)
        leg_dd[sym] = aligned.values < peak - 1e-9    # this leg underwater today
    joint_bal = deposit + joint
    jpeak = np.maximum.accumulate(joint_bal.values)
    jdd = joint_bal.values - jpeak
    max_joint_dd_abs = float(jdd.min())
    # DD-episode concurrency: fraction of underwater days with >=2 legs down
    under_counts = np.sum([v.astype(int) for v in leg_dd.values()], axis=0)
    any_under = under_counts >= 1
    concurrent = float(np.mean(under_counts[any_under] >= 2)) if any_under.any() else 0.0

    return {
        "joint_net_liq": round(joint_net_liq, 1),
        "max_joint_balance_dd_abs": round(max_joint_dd_abs, 1),
        "max_joint_balance_dd_pct": round(max_joint_dd_abs / deposit * 100.0, 2),
        "any_leg_stopped_out": any_stop,
        "concurrent_dd_frac": round(concurrent, 3),
        "per_leg": per_leg,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--configs", nargs="+", required=True, help="path:SYMBOL per leg")
    ap.add_argument("--from", dest="date_from", required=True)
    ap.add_argument("--to", dest="date_to", required=True)
    ap.add_argument("--deposit", type=float, default=10000.0)
    ap.add_argument("--stop-out", type=float, default=50.0)
    ap.add_argument("--derisk", nargs="*", default=[], help="SYM:SIDE:mult_delta:step_factor")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    configs = {}
    for entry in args.configs:
        path, symbol = entry.rsplit(":", 1)
        # КАРТОЧКИ - ЭТО .json.gz С 06.09 (T-231), И ЗДЕСЬ ЭТО БЫЛО НЕ УЧТЕНО: простой
        # json.load падал на сжатом паспорте с UnicodeDecodeError "invalid start byte 0x8b"
        # (поймано 14.09 на портфельном прогоне новой четвёрки). cardfile умеет оба вида и
        # сам ищет .json.gz рядом с .json. Плюс паспорт чемпиона - КАРТОЧКА, а нужен её
        # раздел config: без этого прогон получил бы весь паспорт вместо настроек.
        from python_bridge.catalog import cardfile
        doc = cardfile.read_json(cardfile.resolve(path))
        cfg = doc.get("config") if isinstance(doc, dict) and "config" in doc else doc
        configs[symbol] = {k: v for k, v in cfg.items() if k != "symbol"}
    for d in args.derisk:
        sym, side, md, sf = d.split(":")
        configs[sym] = _apply_derisk(configs[sym], side, float(md), float(sf))
        print(f"[derisk] {sym} {side}: mult_stop x(1{float(md):+}), grid_step x{sf}", flush=True)

    stop_out = args.stop_out if args.stop_out >= 0 else None
    df, dt = datetime.fromisoformat(args.date_from), datetime.fromisoformat(args.date_to)
    print(f"[basket_eval:fast] {len(configs)} legs ({', '.join(configs)}) "
          f"{args.date_from}..{args.date_to}", flush=True)
    res = evaluate(configs, df, dt, args.deposit, stop_out)
    res["window"] = [args.date_from, args.date_to]
    res["derisk"] = args.derisk
    print(json.dumps(res, indent=2, ensure_ascii=False))
    if args.out:
        json.dump(res, open(args.out, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
        print(f"-> {args.out}", flush=True)


if __name__ == "__main__":
    main()
