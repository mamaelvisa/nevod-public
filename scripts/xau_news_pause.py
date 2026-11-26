# -*- coding: utf-8 -*-
"""News-pause sweep on gold (Layer 2 / Test B of the news-avoidance
hypothesis; user 2026-08-02). The Layer-1 danger profile
(scripts/news_profile.py, 30 FOMC + 44 NFP pooled) corrected the manual
prior: no pre-FOMC elevation on 2022-26 gold — the hot span is FOMC day
through +2 days (range x1.4, monster swing starts x2.2-3.1) plus the NFP
day itself. This sweep measures the CAUSAL side in the engine: what a
pause actually buys (survival, banked, DD) and costs (missed cycles).

Variants (per set, full Phase-0 window, $1M kopilka — directly comparable
to run_catalog/XAU_PHASE0 cards):
  control            no pauses
  rec_newpos         FOMC[0..+2] as new_position_pauses (no new cycles)
  rec_nfp_newpos     + NFP day
  rec_nfp_trade      same windows as trade_pauses (adds blocked too)
  m2p2_newpos        FOMC[-2..+2]
  m3p3_newpos        FOMC[-3..+3] (the user's manual prior)

Calendar honesty: FOMC dates end 2026-01; the last ~6 months of the
window are unpaused in EVERY variant (dilutes, doesn't bias — control
faces the same stretch; xau6@1M's Phase-0 stop-out was 2025-05, inside
coverage).

  python -X utf8 scripts/xau_news_pause.py            # dispatch (12 jobs)
  python -X utf8 scripts/xau_news_pause.py --report
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge import news_windows  # noqa: E402
from python_bridge.set_bridge import config_dict_from_set  # noqa: E402
from python_bridge.study import dispatch_configs  # noqa: E402

SYMBOL = "XAUUSD"
DATE_FROM, DATE_TO = "2022-06-01", "2026-07-27"
MONTHS = 50.0
DEPOSIT = 1_000_000
SETS = ["xau6", "xau7_40000"]
CATALOG = os.path.join(ROOT, "run_catalog", "XAU_NEWS_PAUSE")


def _pause_intervals(pre_days: int, post_days: int, include_nfp: bool) -> list:
    """[start, end) ISO day-bounded intervals: FOMC day-pre..day+post+1,
    optionally each NFP day."""
    out = []
    for iso in news_windows.FOMC_DATES:
        d = datetime.fromisoformat(iso)
        if not (datetime.fromisoformat(DATE_FROM) - timedelta(days=7) <= d
                <= datetime.fromisoformat(DATE_TO)):
            continue
        out.append([(d - timedelta(days=pre_days)).strftime("%Y-%m-%d 00:00"),
                    (d + timedelta(days=post_days + 1)).strftime("%Y-%m-%d 00:00")])
    if include_nfp:
        for nd in news_windows.nfp_dates(2022, 2026):
            d = datetime(nd.year, nd.month, nd.day)
            if datetime.fromisoformat(DATE_FROM) <= d <= datetime.fromisoformat(DATE_TO):
                out.append([d.strftime("%Y-%m-%d 00:00"),
                            (d + timedelta(days=1)).strftime("%Y-%m-%d 00:00")])
    out.sort()
    return out


VARIANTS = {
    "control": (None, None),
    "rec_newpos": ("new_position_pauses", _pause_intervals(0, 2, False)),
    "rec_nfp_newpos": ("new_position_pauses", _pause_intervals(0, 2, True)),
    "rec_nfp_trade": ("trade_pauses", _pause_intervals(0, 2, True)),
    "m2p2_newpos": ("new_position_pauses", _pause_intervals(2, 2, False)),
    "m3p3_newpos": ("new_position_pauses", _pause_intervals(3, 3, False)),
}


def _flags() -> list:
    return ["--static-mode", "--conversion-mode", "static", "--interleaved",
            "--use-ledger-sweep", "--check-stop-out", "--truncate-at-stop-out",
            "--enable-swap", "--enable-commission",
            "--delay-min-ms", "0", "--delay-max-ms", "0",
            "--account-leverage", "500", "--stop-out-level-percent", "50",
            "--reference-deposit", str(DEPOSIT), "--grace-period-days", "21"]


def jobs() -> dict:
    out = {}
    for s in SETS:
        base = config_dict_from_set(os.path.join(ROOT, "sets", "xau_study", s + ".set"),
                                    SYMBOL)
        base["candles_for_open_first_order"] = 0
        for vname, (field, intervals) in VARIANTS.items():
            cfg = dict(base)
            if field:
                cfg[field] = intervals
            out[f"{s}__{vname}"] = cfg
    return out


def run() -> None:
    j = jobs()
    print(f"[news_pause] {len(j)} jobs -> {CATALOG}", flush=True)
    dispatch_configs("xau_news_pause", j, SYMBOL, DATE_FROM, DATE_TO, _flags(),
                     CATALOG, mem_per_worker_mb=8000.0, local_per_worker_gb=8.5,
                     job_timeout=7200)


def report() -> None:
    rows = []
    for path in glob.glob(os.path.join(CATALOG, "*.json")):
        card = json.load(open(path, encoding="utf-8"))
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
    print(f"XAU NEWS PAUSE — {len(rows)} cards (window {DATE_FROM}..{DATE_TO}, "
          f"dep ${DEPOSIT:,}, kopilka)")
    print(f"{'key':30} {'banked/mo':>10} {'net_liq':>12} {'worst_dd':>11} {'SO':>11}")
    for k, bm, nl, dd, so in rows:
        print(f"{k:30} {bm:10.0f} {nl:12.0f} {dd:11.0f} {so:>11}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()
    report() if args.report else run()


if __name__ == "__main__":
    main()
