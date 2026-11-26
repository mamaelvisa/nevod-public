# -*- coding: utf-8 -*-
"""T22 decisive test: does a daily flat-out help a REAL basket leg?

    python -X utf8 scripts/t22_daily_close_fx.py            # dispatch
    python -X utf8 scripts/t22_daily_close_fx.py --report

WHY THIS AND NOT THE KAMIKAZE RESULT. On gold's kamikaze geometry, forced
daily closure improves per-cycle economics by 46% (-0.530 -> -0.288) and
makes the TOTAL far worse (-1504 -> -9452), because it unblocks trading:
2837 cycles become 33000, and at a negative per-trade expectancy more
trades is simply more loss.

So the sign of the effect follows the sign of the expectancy:

    expectancy < 0  ->  closure HURTS, it multiplies losing trades
    expectancy > 0  ->  closure should HELP: it unblocks profitable
                        trading AND removes the hanging liability

The shipped legs have POSITIVE realized expectancy - EURCAD banked +6296
realized over the full window, GBPUSD +4548 - while carrying open losses
that never close (GBPUSD -3667, which is 64% of four years of profit; the
plateau gate's worst EURCAD neighbour ends the full window -8650 open).
That is the configuration where the kamikaze answer does not apply and the
question is genuinely open.

Baselines are NOT recomputed: the plateau catalog already holds each leg's
full-window centre card. This dispatches only the daily-close variants and
compares against those.
"""
from __future__ import annotations

import argparse
import copy
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

LEGS_DIR = os.path.join(ROOT, "docs", "basket", "final")
CATALOG = os.path.join(ROOT, "run_catalog", "T22_DAILY_CLOSE")
PLATEAU = os.path.join(ROOT, "run_catalog", "T5_PLATEAU",
                       "20220601_20260727")
DATE_FROM, DATE_TO = "2022-06-01", "2026-07-27"
DEPOSIT = 10_000

FLAGS = ["--interleaved", "--check-stop-out",
         "--enable-swap", "--enable-commission",
         "--delay-min-ms", "0", "--delay-max-ms", "0",
         "--account-leverage", "500", "--stop-out-level-percent", "50",
         "--reference-deposit", str(DEPOSIT), "--grace-period-days", "21"]


def metrics(path: str) -> dict:
    d = json.load(open(path, encoding="utf-8"))
    m = d.get("payload") or d
    return m.get("metrics") or {}


def report() -> None:
    rows = []
    for leg in ("EURCAD", "GBPUSD", "USDCAD"):
        base_p = os.path.join(PLATEAU, f"{leg}__center.json")
        base = metrics(base_p) if os.path.exists(base_p) else {}
        if base:
            rows.append((f"{leg} база", base))
        for p in sorted(glob.glob(os.path.join(CATALOG, f"{leg}__dc*.json"))):
            rows.append((f"{leg} {os.path.basename(p)[:-5].split('__')[1]}",
                         metrics(p)))
    if not rows:
        sys.exit("нет карт - кампания ещё не отработала")
    print(f"{'конфигурация':22} {'net_liq':>10} {'реализовано':>12} "
          f"{'висит':>10} {'сделок':>8} {'просад%':>8}")
    for name, m in rows:
        f = lambda v, p=".0f": (format(v, p) if isinstance(v, (int, float))
                                else "?")
        print(f"{name:22} {f(m.get('net_profit_liquidation')):>10} "
              f"{f(m.get('net_profit')):>12} "
              f"{f(m.get('open_cycle_floating')):>10} "
              f"{f(m.get('trades')):>8} "
              f"{f(m.get('equity_max_drawdown')):>8}")
    print("\nчитать: смотреть net_liq И висяк вместе. Закрытие ОБЯЗАНО убрать "
          "висяк - вопрос в том, что оно сделает с net_liq. Если net_liq не "
          "упал, а висяк исчез - это чистый выигрыш по риску без платы. Если "
          "net_liq просел на величину бывшего висяка - закрытие просто "
          "признало убыток раньше, и выигрыша нет, только честность.")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--legs", nargs="*", default=["EURCAD", "GBPUSD"])
    ap.add_argument("--hours", default="12",
                    help="comma list of server hours to flatten at")
    ap.add_argument("--per-worker-gb", type=float, default=15.0)
    args = ap.parse_args()

    if args.report:
        report()
        return

    jobs = {}
    for p in sorted(glob.glob(os.path.join(LEGS_DIR, "*_final.json"))):
        leg = os.path.basename(p).split("_")[0]
        if leg not in args.legs:
            continue
        cfg = json.load(open(p, encoding="utf-8"))
        for h in (int(x) for x in args.hours.split(",")):
            c = copy.deepcopy(cfg)
            # SupervisorConfig carries the two scalars (the ENGINE dataclass
            # uses one tuple - a distinction that cost a TypeError in the
            # kamikaze path on 2026-08-06)
            c["close_all_orders_daily_hour"] = h
            c["close_all_orders_daily_minute"] = 0
            c["__symbol__"] = leg
            jobs[f"{leg}__dc{h}"] = c
    if not jobs:
        sys.exit(f"нет ног {args.legs} в {LEGS_DIR}")

    print(f"[T22] заданий: {len(jobs)} — {', '.join(sorted(jobs))}")
    os.makedirs(CATALOG, exist_ok=True)
    from python_bridge.fleet_policy import target_workers
    from python_bridge.study import dispatch_configs
    from scripts.fleet import sample_farm, sample_local

    rem = target_workers(sample_farm(), args.per_worker_gb, cap=6)
    loc = target_workers(sample_local(), args.per_worker_gb, cap=4)
    print(f"[T22] свободных слотов: ферма {rem.available}, локально "
          f"{loc.available}", flush=True)
    dispatch_configs("t22_dclose", jobs, args.legs[0], DATE_FROM, DATE_TO,
                     FLAGS, CATALOG,
                     mem_per_worker_mb=args.per_worker_gb * 1000,
                     remote_max_workers=max(1, rem.available),
                     local_cap=max(0, loc.available),
                     local_per_worker_gb=args.per_worker_gb,
                     job_timeout=14400)
    print("[T22] отправлено", flush=True)


if __name__ == "__main__":
    main()
