# -*- coding: utf-8 -*-
"""T11: does the EXPOSURE CAP that rescued the gold kamikaze also work on
the FX basket legs? (user priority 2026-08-05, direct consequence of T10.)

T10 established the mechanism: a grid dies from a large DIRECTIONAL drift,
not from volatility - the losing side runs away and the ladder follows it
down. K2/K3 showed on gold that a structural cap on ladder depth
(max_open_orders) turns a hopeless geometry into a small plus and zeroes
the blow-ups. If the same holds on the real basket legs, it changes how
production sets are built - not as a tweak, but structurally.

Design: each final basket leg (USDCAD/GBPUSD/EURCAD, its shipped config)
is run over the full window with the ladder cap swept per side:
    baseline (as shipped) | cap 3 | cap 4 | cap 6
Everything else identical (kopilka off, honest costs, interleaved so the
account guards actually apply, delay 0/0 - the guard-drop trap).
Metrics that matter here: net_liq (does the cap cost profit?), worst
floating (does it cut the tail?), and cycles/trades (how much trading is
left after capping).

  python -X utf8 scripts/t11_cap_on_fx.py            # dispatch
  python -X utf8 scripts/t11_cap_on_fx.py --report
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

CATALOG = os.path.join(ROOT, "run_catalog", "T11_CAP_FX")
LEGS = {"USDCAD": "docs/basket/final/USDCAD_final.json",
        "GBPUSD": "docs/basket/final/GBPUSD_final.json",
        "EURCAD": "docs/basket/final/EURCAD_final.json"}
CAPS = [None, 3, 4, 6]          # None = as shipped
DATE_FROM, DATE_TO = "2022-06-01", "2026-07-27"
DEPOSIT = 10_000


def clamp_ladder(c: dict, cap: int, side: str) -> None:
    """Make the ladder CONSISTENT with a depth cap.

    Discovered the hard way (2026-08-04): capping max_open_orders alone
    produces an INVALID config - the shipped legs carry level switches that
    point at knees far below the new ceiling (mult_stop 11-13,
    level2_start 7-14), and the validator rightly refuses "can never
    actually be reached". So a cap is not one field: every level switch
    above the cap must be retuned or switched off.

    Rule used here (conservative, preserves the early ladder shape):
      * a switch that starts BEYOND the cap is disabled (0) - that stage
        of the ladder simply does not exist any more;
      * mult_start, if beyond the cap, moves to the cap (the multiplier
        still has to start somewhere inside the ladder).
    """
    s = f"_base_{side}"
    ms = c.get(f"mult_start{s}") or 0
    if ms and ms > cap:
        c[f"mult_start{s}"] = cap
    for f in (f"mult_stop{s}", f"multi_lots_level2_start{s}",
              f"multi_lots_level3_start{s}", f"mult3_start{s}",
              f"grid_level2_start{s}", f"grid_level3_start{s}",
              f"take_proffit_level2_start{s}", f"take_proffit_level3_start{s}",
              # the EA's own OnInit rules also police these two (they name a
              # knee at which the second step/TP tier begins)
              f"grid_level{s}", f"take_proffit_level1{s}"):
        v = c.get(f)
        if isinstance(v, (int, float)) and v and v > cap:
            c[f] = 0


def build_configs() -> dict:
    cfgs = {}
    for sym, path in LEGS.items():
        base = json.load(open(os.path.join(ROOT, path), encoding="utf-8"))
        for cap in CAPS:
            c = dict(base)
            if cap is not None:
                # the shipped configs carry PER-SIDE base fields; cap both
                c["max_open_orders_base_buy"] = cap
                c["max_open_orders_base_sell"] = cap
                clamp_ladder(c, cap, "buy")
                clamp_ladder(c, cap, "sell")
            c["__symbol__"] = sym
            c["__date_from__"] = DATE_FROM
            c["__date_to__"] = DATE_TO
            cfgs[f"{sym}_cap{cap or 'base'}"] = c
    return cfgs


def report() -> None:
    rows = []
    for p in glob.glob(os.path.join(CATALOG, "*.json")):
        d = json.load(open(p, encoding="utf-8"))
        key = d.get("key") or os.path.basename(p)[:-5]
        # study.py wraps the worker payload: {study,key,symbol,window,
        # worker_flags,payload{metrics{...}}} - dig to the metrics
        m = d.get("payload") or d
        m = m.get("metrics") or m
        rows.append((key,
                     m.get("net_profit_liquidation"),
                     m.get("net_profit"),
                     m.get("balance_max_drawdown_abs_pct"),
                     m.get("trades")))
    if not rows:
        print("нет карточек - кампания ещё не отработала")
        return
    print(f"{'конфиг':22} {'net_liq':>10} {'net':>10} {'просад%':>8} {'сделок':>8}")
    for k, nl, n, dd, t in sorted(rows):
        f = lambda v, p=".0f": format(v, p) if isinstance(v, (int, float)) else "?"
        print(f"{k:22} {f(nl):>10} {f(n):>10} {f(dd, '.2f'):>8} {f(t):>8}")
    print("\nчитать: кап оправдан ТОЛЬКО если режет просадку сильнее, чем "
          "прибыль. У здоровой ноги (просадка уже <2%) резать нечего - "
          "кап отнимает доход и ничего не покупает.")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()
    if args.report:
        report()
        return

    from python_bridge.study import dispatch_configs
    os.makedirs(CATALOG, exist_ok=True)
    cfgs = build_configs()
    print(f"[T11] {len(cfgs)} конфигов ({len(LEGS)} ног x {len(CAPS)} капов)",
          flush=True)
    # interleaved + delay 0/0: account guards are enforced ONLY there
    # (guard-drop trap, bit three times); no kopilka - the shipped basket
    # recipe; honest costs; per-side static geometry from the config
    # NO --static-mode here: it demands use_adx_gate=False/use_probe=False,
    # but the shipped basket legs RUN with the ADX gate on, and the gate is
    # their top protective element (A/B 2026-07-28: off collapses recF
    # 4.35 -> 0.73). Testing them without it would answer a different
    # question than "does a cap help the real set".
    flags = ["--interleaved", "--check-stop-out",
             "--enable-swap", "--enable-commission",
             "--delay-min-ms", "0", "--delay-max-ms", "0",
             "--account-leverage", "500", "--stop-out-level-percent", "50",
             "--reference-deposit", str(DEPOSIT), "--grace-period-days", "21"]
    # REMOTE-ONLY while the live bots own local MT5 (standing rule);
    # FX legs are light (~3G/worker), farm has 46G - cap at 5 workers so
    # the box is not driven into swap again (2026-08-04 lesson)
    # MEASURED 2026-08-05 (OOM killer took 5 workers): a full-window FX leg
    # WITH the ADX/H1 layer needs 12-26 GB, not the 3.5 GB an interleaved
    # cached run suggests - the gate materializes its own series on top of
    # the 110M-tick window. On a 46 GB box that means TWO workers, period.
    # LOCAL SLOTS ENABLED 2026-08-06: local_reserve_gb=999 used to ban them
    # outright while a live bot owned the local MT5 IPC. The live bot is
    # stopped, and the ban was belt-and-braces anyway - dispatch.py's
    # LIVE-SAFETY GATE already routes local slots to the cache-only worker
    # whenever <MT5_LIVE_HOME> is up. Sizing now comes from the shared fleet
    # policy (15 GB/worker, the measured cost of a full-window FX leg with
    # the ADX layer), so an 8-core box is not handed 20 slots.
    dispatch_configs("t11_cap_fx", cfgs, "USDCAD", DATE_FROM, DATE_TO,
                     flags, CATALOG, local_per_worker_gb=15.0, local_cap=3,
                     mem_per_worker_mb=15000.0, remote_max_workers=2,
                     job_timeout=14400)
    print("[T11] dispatched", flush=True)


if __name__ == "__main__":
    main()
