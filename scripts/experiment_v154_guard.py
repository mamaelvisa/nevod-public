# -*- coding: utf-8 -*-
"""Does vendor Setka v1.54 still carry the frozen-tick_value guard bug?

Behavioral A/B against the bug report (docs/BUG_REPORT_tick_value_freeze.md):
same repro - CHFJPY H1 2024-07-01..2025-07-01, $10k, 1:500, Model=4, the
KD2450 set passed VERBATIM - but Expert=setka_v154 (compiled v1.54 binary,
no source). Read on the outcome:
  - guard fires 2024-12-03 ~17:26-17:32 (log 'Убыток ... больше ...
    разрешенного') -> v1.54 measures money at a live-ish rate: BUG FIXED;
  - no fire all year + profit ~ +2721 pattern -> frozen conversion persists.
Chain-drift caveat: v1.54's logic may diverge from the NIM V1.10 build the
set was written for (renamed/added inputs fall back to defaults), so a
no-fire verdict is only valid if the trade chain looks like the 1.43 one -
the script prints trades/profit and the input-echo diff hints for that.

Usage: python scripts/experiment_v154_guard.py [--ea setka_v154] [--set <path>]
"""
import argparse
import os
import re
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.optimize_supervisor_config import run_backtest_pass  # noqa: E402
from python_bridge.set_converter import _SECTION_KEY, parse_set_file  # noqa: E402

DEFAULT_SET = os.path.join(ROOT, "sets_tlap_2738",
                           "94070_Nimaq__EA_Setka_NIM_CHFJPY_V1.10_K10_KD2450.set")
AGENT_GLOB_DIR = r"<MT5_TESTER_HOME>\Tester"


def newest_agent_log() -> str | None:
    import glob
    logs = glob.glob(os.path.join(AGENT_GLOB_DIR, "Agent-*", "logs", "*.log"))
    return max(logs, key=os.path.getmtime) if logs else None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ea", default="setka_v154")
    ap.add_argument("--set", dest="set_path", default=DEFAULT_SET)
    ap.add_argument("--date-from", default="2024-07-01")
    ap.add_argument("--date-to", default="2025-07-01")
    a = ap.parse_args()

    kv = parse_set_file(a.set_path)
    lines = [f"{k}={v}" for k, v in kv.items()
             if not _SECTION_KEY.search(k) and k != "FinalGridDate"]
    lines.append("FinalGridDate=2099.01.01")
    raw_inputs = "\n".join(lines)
    print(f"[v154] {len(lines)} verbatim inputs from {os.path.basename(a.set_path)}")

    d1 = datetime.strptime(a.date_from, "%Y-%m-%d")
    d2 = datetime.strptime(a.date_to, "%Y-%m-%d")
    t0 = time.time()
    result = run_backtest_pass(
        seq=int(time.time()), ea_name=a.ea, symbol="CHFJPY", timeframe="H1",
        date_from=d1, date_to=d2, replay_file_name="unused.jsonl",
        deposit=10000.0, currency="USD", leverage=500, model=4,
        timeout_sec=1800, raw_tester_inputs=raw_inputs,
    )
    print(f"[v154] result: {result}")

    log = newest_agent_log()
    if log and os.path.getmtime(log) >= t0 - 60:
        raw = open(log, "rb").read().decode("utf-16", errors="replace")
        fires = [l for l in raw.splitlines()
                 if "больше" in l and ("Убыток" in l or "убыток" in l)]
        print(f"[v154] guard-fire lines: {len(fires)}")
        for l in fires[:20]:
            print("   ", l.strip()[:180])
        dec3 = [l for l in raw.splitlines() if "2024.12.03 17:2" in l or "2024.12.03 17:3" in l]
        print(f"[v154] lines at 2024-12-03 17:2x-17:3x: {len(dec3)} (first 6)")
        for l in dec3[:6]:
            print("   ", l.strip()[:180])
        bad = [l for l in raw.splitlines()
               if "Неправильно задан" in l or "cannot load" in l or "not found" in l.lower()]
        for l in bad[:8]:
            print("  [init?]", l.strip()[:180])
    else:
        print("[v154] agent log not found/fresh - inspect manually")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
