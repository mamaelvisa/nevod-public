# -*- coding: utf-8 -*-
"""T-678 NULL TRANSFER TEST: the champion of each null world replayed on the OTHER nine.

WHY (the operator's word 22.11 21:45). The null campaign showed that the production search
reaches income/floor 1.36-3.18 on a no-edge five-month tape. The remaining question: are those
per-world champions CONFIGURATIONS that carry their number, or one-shot noise fits? This driver
replays each world's champion (the top income/floor card of that world's campaign) on all ten
worlds of its arm: 10 own-world identity cells and 90 off-diagonal cells per arm. The identity
cells double as the judged mini-run: a replay that does not reproduce the catalog value means the
replay path differs from the campaign's trial path.

The worlds are rebuilt deterministically from their seeds (the same builder the null campaign
used) and the champions are replayed through the SAME production trial runner
(python_bridge.loadtest.supervisor_worker.run_one_trial) with the full recipe
(check_stop_out + truncate, swap + commission, 1:500, $10,000, grace 21, direction both).
income/floor is computed by the SAME production code (python_bridge/objective.py).

    python -X utf8 scripts/t678_null_transfer.py --identity   # 20 identity cells (the mini)
    python -X utf8 scripts/t678_null_transfer.py --full       # 200 cells (detach for the night)
    python -X utf8 scripts/t678_null_transfer.py --self-test
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
for _p in (ROOT, SCRIPTS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t678_null_campaign as NUL       # noqa: E402  (worlds, window, cache)
from python_bridge import objective    # noqa: E402
from python_bridge.catalog import cardfile  # noqa: E402
from objective_rerank import trial_row     # noqa: E402  (the campaign's own card normalization)

CATALOG_ROOT = NUL.CATALOG_ROOT
ARMS = (("ar1", NUL._ar1_stream), ("bs", NUL._bootstrap_stream))


def top_card(tag: str, seed: int) -> dict:
    """The catalog card with the highest income_per_floor, routed through the campaign's
    own normalization (objective_rerank.trial_row -> gate_objective, reserve_rule so50)."""
    catalog = os.path.join(CATALOG_ROOT, f"{tag}{seed}")
    best, best_v, best_id = None, None, None
    for path in cardfile.card_paths(catalog):
        card = cardfile.read_json(path)
        trs = card.get("test_runs") or []
        if not trs:
            continue
        tr = trs[-1]
        try:
            row = trial_row(card.get("run_id", ""), tr, "so50")
            v = row.get("gate")
        except Exception:              # noqa: BLE001 - pruned/unavailable cards carry no objective
            continue
        if v is None:
            continue
        if best_v is None or float(v) > best_v:
            best, best_v, best_id = card, float(v), card.get("run_id")
    if best is None:
        raise SystemExit(f"{tag}{seed}: ни одной считаемой карточки")
    return {"card": best, "config": best.get("config"), "value": best_v, "run_id": best_id}


def replay(cfg: dict, world_t: object, world_bid: object, world_ask: object,
           sigma: float | None, tag: str, seed: int, synthetic: dict) -> float:
    """One replay: build the world, run the champion, return income/floor."""
    from python_bridge.loadtest.supervisor_worker import run_one_trial
    from python_bridge import tick_cache
    world = NUL.write_world("EURUSD", world_t, world_bid, world_ask, synthetic)
    res = run_one_trial(cfg, "EURUSD",
                        dt.datetime.combine(NUL.WINDOW_FROM.date(), dt.time(0, 0)),
                        dt.datetime.combine(NUL.WINDOW_TO.date(), dt.time(0, 0)),
                        direction="both", check_stop_out=True, truncate_at_stop_out=True,
                        enable_swap=True, enable_commission=True,
                        delay_min_ms=0, delay_max_ms=0,
                        account_leverage=500, reference_deposit=10000.0,
                        grace_period_days=21,
                        require_cache=True, cache_dir=NUL.CACHE)
    metrics = dict(res.get("metrics", res))
    if "hourly_curves" not in metrics:
        metrics["hourly_curves"] = res.get("hourly_curves") or {}
    est = objective.floor_of(metrics)
    floor = float(est[0].floor)
    income = float(metrics.get("net_profit_liquidation") or 0.0)
    return income / floor if floor else float("nan")


def run_matrix(identity_only: bool) -> None:
    print("T-678 TRANSFER:", "IDENTITY" if identity_only else "FULL", flush=True)
    for tag, stream_fn in ARMS:
        champions = {s: top_card(tag, s) for s in range(1, 11)}
        own = {}
        for seed in range(1, 11):
            t, b, a, sd = stream_fn(seed)
            synthetic = {"transform": f"t678_{tag}", "seed": seed,
                         "sigma_day": (round(sd, 6) if sd else None)}
            cfg = champions[seed]["config"]
            v = replay(cfg, t, b, a, sd, tag, seed, synthetic)
            own[seed] = v
            print(f"[{tag}] IDENT {seed}: replay={v:.4f} card={champions[seed]['value']:.4f}",
                  flush=True)
        if identity_only:
            continue
        for ci in range(1, 11):
            cfg = champions[ci]["config"]
            row = []
            for seed in range(1, 11):
                if seed == ci:
                    row.append(own[ci])
                    continue
                t, b, a, sd = stream_fn(seed)
                synthetic = {"transform": f"t678_{tag}", "seed": seed,
                             "sigma_day": (round(sd, 6) if sd else None)}
                v = replay(cfg, t, b, a, sd, tag, seed, synthetic)
                row.append(v)
                print(f"[{tag}] champ{ci} on world{seed}: {v:.4f}", flush=True)
            diag = [x for k, x in enumerate(row, 1) if k != ci]
            print(f"[{tag}] champ{ci}: own={own[ci]:.4f} offdiag median={sorted(diag)[len(diag)//2]:.4f} "
                  f"below-own={sum(1 for x in diag if x < own[ci])}/9", flush=True)


def run_cell(tag: str, seed: int, champ_seed: int) -> None:
    """ONE cell per process (the night orchestrator invokes this script per cell):
    build the world, replay champion `champ_seed`'s config, print one line. A fresh process
    per cell matters: the disk slice cache keys by (symbol, window) and a second world in one
    process would reuse the first world's slice (measured 22.11). The NEVOD_NO_SLICE_CACHE valve
    is DELIBERATELY NOT SET: with it the in-memory slice path does NOT reproduce the card
    (measured 23.11: identity 5/20 with the valve, 20/20-style exact without); the sidecar
    cleanup in t678_null_campaign.write_world handles the staleness instead."""
    t, b, a, sd = ARMS[[i for i, (tg, _) in enumerate(ARMS) if tg == tag][0]][1](seed)
    synthetic = {"transform": f"t678_{tag}", "seed": seed,
                 "sigma_day": (round(sd, 6) if sd else None)}
    champions = top_card(tag, champ_seed)
    v = replay(champions["config"], t, b, a, sd, tag, seed, synthetic)
    print(f"[{tag}] champ{champ_seed} on world{seed}: {v:.4f} "
          f"(card {champions['value']:.4f}, id {champions['run_id']})", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser(description="T-678 null transfer test")
    ap.add_argument("--identity", action="store_true")
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--cell", nargs=3, metavar=("ARM", "SEED", "CHAMP_SEED"))
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.cell:
        run_cell(args.cell[0], int(args.cell[1]), int(args.cell[2]))
        return 0
    if args.identity:
        run_matrix(identity_only=True)
        return 0
    if args.full:
        run_matrix(identity_only=False)
        return 0
    ap.print_help()
    return 1


def self_test() -> int:
    hours = list(range(100))
    card = {"metrics": {"net_profit_liquidation": 3000.0,
                        "hourly_curves": {
                            "buy": {"hour_epoch": hours, "floating_min": [-100.0] * 100,
                                    "margin_close": [10.0] * 100},
                            "sell": {"hour_epoch": hours, "floating_min": [-50.0] * 100,
                                     "margin_close": [10.0] * 100}}}}
    est = objective.floor_of(card["metrics"])
    assert est[0].floor > 0
    assert ARMS[0][0] == "ar1" and ARMS[1][0] == "bs"
    print("самопроверка t678_null_transfer: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
