# -*- coding: utf-8 -*-
"""Seasonal-pause sweep on gold (Layer 2 of the calm-market study; report
docs/reports/Сезонность_спокойных_рынков_2026-08-02.md). Layer 1 said:
April rips every instrument every year (gold ranks 9-11/12), May second;
gold's calm months are January and June; trading-only-the-calm loses the
cycle harvest of hot months. The money test:

  control          (reused from XAU_NEWS_PAUSE xau6__control / Phase 0)
  skip_apr_may     new_position_pauses over Apr 1 .. May 31, each year
  skip_apr         April only (is May pulling its weight?)
  calm_only        trade ONLY Jan+Jun (pauses over everything else) -
                   the strong "3-4 months a year" version, expected to
                   lose to skip_apr_may on banked

xau6 + xau7_40000, full Phase-0 window @$1M kopilka - directly comparable
to XAU_NEWS_PAUSE and Phase 0 cards.

  python -X utf8 scripts/xau_seasonal_pause.py            # dispatch (6 jobs)
  python -X utf8 scripts/xau_seasonal_pause.py --report
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.set_bridge import config_dict_from_set  # noqa: E402
from python_bridge.study import dispatch_configs  # noqa: E402

SYMBOL = "XAUUSD"
DATE_FROM, DATE_TO = "2022-06-01", "2026-07-27"
MONTHS = 50.0
DEPOSIT = 1_000_000
SETS = ["xau6", "xau7_40000"]
CATALOG = os.path.join(ROOT, "run_catalog", "XAU_SEASONAL")
YEARS = range(2022, 2027)


def _pauses(months_blocked) -> list:
    """new_position_pauses ISO intervals covering the given month numbers
    of every year in the window."""
    out = []
    for y in YEARS:
        for m in sorted(months_blocked):
            nm_y, nm_m = (y + 1, 1) if m == 12 else (y, m + 1)
            out.append([f"{y}-{m:02d}-01 00:00", f"{nm_y}-{nm_m:02d}-01 00:00"])
    return out


VARIANTS = {
    "skip_apr_may": _pauses({4, 5}),
    "skip_apr": _pauses({4}),
    "calm_only": _pauses(set(range(1, 13)) - {1, 6}),
}


def _flags() -> list:
    return ["--static-mode", "--conversion-mode", "static", "--interleaved",
            "--use-ledger-sweep", "--check-stop-out", "--truncate-at-stop-out",
            "--enable-swap", "--enable-commission",
            "--delay-min-ms", "0", "--delay-max-ms", "0",
            "--account-leverage", "500", "--stop-out-level-percent", "50",
            "--reference-deposit", str(DEPOSIT), "--grace-period-days", "21"]


def run() -> None:
    jobs = {}
    for s in SETS:
        base = config_dict_from_set(os.path.join(ROOT, "sets", "xau_study", s + ".set"),
                                    SYMBOL)
        base["candles_for_open_first_order"] = 0
        for vname, intervals in VARIANTS.items():
            cfg = dict(base)
            cfg["new_position_pauses"] = intervals
            jobs[f"{s}__{vname}"] = cfg
    print(f"[seasonal] {len(jobs)} jobs -> {CATALOG}", flush=True)
    # remote_max_workers CAPPED (2026-08-04, the I/O-saturation wedge): gold
    # jobs stream a multi-GB tick window each, and four studies doing that at
    # once starved /data hard enough to hang sshd for 11 minutes. All 6 jobs
    # here share ONE XAUUSD window (page-cache friendly), so a small cap costs
    # little wall-clock and leaves I/O headroom for other sessions' studies.
    # local slots enabled 2026-08-06 (live bot stopped; dispatch.py's
    # LIVE-SAFETY GATE remains the belt) - see t11_cap_on_fx for the note
    dispatch_configs("xau_seasonal", jobs, SYMBOL, DATE_FROM, DATE_TO, _flags(),
                     CATALOG, mem_per_worker_mb=8000.0,
                     local_per_worker_gb=8.0, local_cap=4,
                     remote_max_workers=3, job_timeout=10800)


def report() -> None:
    rows = []
    for path in glob.glob(os.path.join(CATALOG, "*.json")):
        try:
            card = json.load(open(path, encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        m = card.get("payload", {}).get("metrics", {})
        if not m:
            continue
        so = card["payload"].get("stopped_out_at") or m.get("stopped_out_at")
        rows.append((card["key"],
                     float(m.get("withdrawn_profit", 0.0)) / MONTHS,
                     float(m.get("net_profit_liquidation", 0.0)),
                     max(float(m.get("equity_max_drawdown", 0.0)),
                         float(m.get("initial_equity_drawdown_max", 0.0))),
                     str(so)[:10] if so else "-"))
    rows.sort()
    print(f"XAU SEASONAL — {len(rows)} cards ({DATE_FROM}..{DATE_TO}, dep ${DEPOSIT:,}; "
          f"controls: см. XAU_NEWS_PAUSE __control)")
    print(f"{'key':26} {'banked/mo':>10} {'net_liq':>12} {'worst_dd':>11} {'SO':>11}")
    for k, bm, nl, dd, so in rows:
        print(f"{k:26} {bm:10.0f} {nl:12.0f} {dd:11.0f} {so:>11}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()
    report() if args.report else run()


if __name__ == "__main__":
    main()
