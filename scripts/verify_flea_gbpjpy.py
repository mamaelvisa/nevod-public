# -*- coding: utf-8 -*-
"""Re-verification probe for the GBPJPY SELL add-level "Invalid stops"
TP-modify-rejection fix (CORE_LOG.md, task #105, 2026-07-18 -
`_settle_after_mutation()`/`_tp_and_hit()` in python_bridge/engine/tick_core.py).

The original repro's exact scratchpad .set (`_probe_conversion_normal_short.set`)
and driver scripts (`flea_gbpjpy_dispatch.py` etc.) no longer exist - this is a
from-scratch reconstruction built ONLY from what's committed in the repo,
modeled closely on scripts/diff_cycles_v4.py (real MT5 grid_stats.jsonl
line-count snapshot + chronological cycle matcher) and scripts/verify_set.py
(convert_file() + verbatim-.set real MT5 dispatch pattern).

.set choice: sets_tlap_2738/62929_..._Grid12_Mult1.1_TP200_Down11940_Denya.set
(real community set, used AS-IS, no hand edits; 62937 is a byte-identical
duplicate repost). Reasoning - TWO earlier candidates were tried and
rejected first, both for real structural reasons worth recording:

  - 55658/55659/55745 (S_GridLevel=0 flat grid, closest to the original
    probe's described "flat 40-pip SELL step" - a copy with S_GridStep
    edited 100->40 converted cleanly). REJECTED after actually running it:
    that family sets S_CurrencyForMinLot=13950 (balance-scaled lot sizing),
    and tick_core.py's `_base_lot()` hard-raises ("needs the interleaved
    account context - run this config through run_interleaved(), not a
    sequential single-side run") for ANY nonzero currency_for_min_lot,
    because run_one_trial (loadtest/supervisor_worker.py) ALWAYS uses
    tick_core_fast.VectorizedTickGridEngine per side sequentially - never
    run_interleaved - regardless of direction="both". Real, structural
    incompatibility between that .set family and the run_one_trial pathway
    this task specifies, not a bug in this script.
  - 62108/62114 (S_GridStep=12, S_GridLevel=3, S_CurrencyForMinLot=0 - no
    lot-sizing conflict) converted cleanly and looked promising, but
    running it produced ZERO cycles on either side for the whole month.
    Root cause (a SECOND real gap, found by instrumenting cfg_dict/output):
    this set's OpenFirstOrderTF=1440 (D1/daily) is not a recognized
    timeframe constant in set_converter.py's own _TF_TO_MINUTES table (a
    genuine conversion gap, flagged as a real warning: "OpenFirstOrderTF=
    1440 is not a known timeframe constant") - AND, independently and more
    importantly, run_one_trial's own first-order candle filter is HARD-
    CODED to 1-minute bars regardless of the .set's configured timeframe
    (`candle_bars_from_ticks(ticks, tf_minutes=1)`,
    loadtest/supervisor_worker.py ~line 322) - there is no cfg_dict field
    carrying the candle filter's own timeframe at all. This set's
    CandlesToOpen1Order_MinPips=128 was written for DAILY candles; checked
    against 1-MINUTE candles instead, no GBPJPY 1-minute bar ever moves 128
    pips, so the filter silently vetoes every single first-order open for
    the entire window. This is a REAL bug independent of today's fix (any
    community .set with OpenFirstOrderTF != M1 run through run_one_trial's
    static/cfg_dict path will silently trade nothing or near-nothing,
    which is a financial-safety-relevant gap per this project's own
    small-bugs-are-real-risk principle) - flagged here for a future fix,
    deliberately NOT touched in this task (engine/worker code was out of
    scope; this discovery just ruled out an otherwise-good candidate).
  - 62929/62937 (chosen): OpenFirstOrderTF=1 (M1 - matches run_one_trial's
    hardcoded assumption exactly, no timeframe mismatch), CandlesToOpen1Order
    =3/MinPips=4 (an achievable M1 filter for GBPJPY), S_CurrencyForMinLot=0
    (no lot-sizing conflict), converts cleanly (only the harmless
    FinalGridDate-in-the-past warning). SELL side is deep and narrow
    (S_GridStep=12, S_GridLevel=7 - up to 7 add-tiers, S_MaxOpenOrders=38),
    BUY side also active (B_GridStep=16, B_GridLevel=6) - exactly the kind
    of tight, many-add-level geometry that makes a recomputed basket TP
    land past the current market price (the "Invalid stops" TP-modify-
    rejection this probe re-verifies) likely to recur repeatedly over a
    full month, not just once. TakeProffitControlTiming=90 (the set's own
    value) already matches EngineSettings' dataclass default - the only
    value run_one_trial's cfg_dict pathway can ever use for this field
    (SupervisorConfig has none - set_converter.py's export-side docstring:
    "sinput, excluded on purpose") - so python and a real MT5 verbatim-.set
    dispatch stay consistent on it with no edit needed.

cfg_dict is built via scripts/pilot_community_sets.py's own
build_supervisor_config_dict(conv) - NOT reimplemented by hand - so every
PER_SIDE_STATIC_FIELDS entry and all ~15 "global" fields (min_time_step,
vol_candle_max_size, candles_for_open_first_order*, trade_start/end_*,
take_profit_control_noloss_fixpips, ...) that task #96's postmortem flagged
as easy to silently drop are forwarded exactly like the pilot pipeline
itself forwards them.

Usage:
    python scripts/verify_flea_gbpjpy.py                 # python side only (safe, default)
    python scripts/verify_flea_gbpjpy.py --dispatch-mt5   # ALSO dispatch a real MT5 pass
"""
import argparse
import glob as _glob
import json
import os
import shutil as _shutil
import sys
import time
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
sys.path.insert(0, SCRIPTS_DIR)  # pilot_community_sets.py lives here, not a package

from python_bridge import tick_cache  # noqa: E402
from python_bridge.loadtest.supervisor_worker import run_one_trial  # noqa: E402
from python_bridge.set_converter import convert_file, parse_set_file, _SECTION_KEY  # noqa: E402
from pilot_community_sets import build_supervisor_config_dict  # noqa: E402

SET_PATH = os.path.join(
    ROOT, "sets_tlap_2738",
    "62929_unknown__EA-Setka_v1.43_19_gbpJPY_2017.01.09-2018.02.23_Grid12_Mult1.1_TP200_Down11940_Denya.set",
)
SYMBOL = "GBPJPY"
DATE_FROM = datetime(2025, 1, 1)
DATE_TO = datetime(2025, 2, 1)  # 1-month window, covers 2025-01-07 (the original divergence day)
GRACE_DAYS = 5  # small, not 0/90 - the window is 1.5 years in the past (today: 2026-07-18),
                # so tick_cache.py's _clamp_future "rounds a future date_to to start of today"
                # gotcha (STATE.md's grace_period_days x _clamp_future note, 2026-07-16) simply
                # cannot fire here regardless of grace size - a small nonzero grace just lets a
                # cycle still open at date_to play out to its own TP/close instead of being
                # judged mid-cycle on floating PnL alone (report.py's hanging-grid caveat).

GRID_STATS = os.path.join(os.environ["APPDATA"], "MetaQuotes", "Terminal",
                          "Common", "Files", "setka_grid_stats.jsonl")

REAL_CYCLES_PATH = os.path.join(SCRIPTS_DIR, "_flea_gbpjpy_real.json")
PY_PAYLOAD_PATH = os.path.join(SCRIPTS_DIR, "_flea_gbpjpy_py.json")


def _t(s):
    if s is None:
        return None
    s = s.strip()
    if len(s) > 4 and s[4] == ".":  # MT5 "2025.01.02 10:03:00"
        s = s[:10].replace(".", "-") + s[10:]
    s = s.replace("T", " ")
    s = s.split(".")[0].split("+")[0]  # drop fractional seconds / tz
    return datetime.fromisoformat(s)


def run_python_side():
    conv = convert_file(SET_PATH, strict=True)
    print(f"[convert] version={conv.version} warnings={conv.warnings} unknown={conv.unknown}")
    if conv.unknown:
        raise SystemExit(f"refusing to run: unknown/unsupported fields {conv.unknown}")

    cfg_dict = build_supervisor_config_dict(conv)
    print(f"[cfg] {json.dumps(cfg_dict, sort_keys=True)}")

    # Ticks/spec presence check (read-only, does not dispatch anything against
    # MT5's tester - run_one_trial fetches internally too, this is just an
    # early, informative check per task instructions).
    try:
        ticks = tick_cache.load_or_fetch(SYMBOL, DATE_FROM, DATE_TO + timedelta(days=GRACE_DAYS))
        print(f"[ticks] {SYMBOL} {DATE_FROM.date()}..{DATE_TO.date()} "
              f"(+{GRACE_DAYS}d grace): {len(ticks)} ticks cached/fetched OK")
    except Exception as e:  # noqa: BLE001 - just a pre-flight informational check
        print(f"[ticks] WARNING: could not confirm tick cache ({e}) - "
              f"run scripts/symbols.py fetch-spec/fetch {SYMBOL} first")

    result = run_one_trial(
        cfg_dict, SYMBOL, DATE_FROM, DATE_TO,
        grace_period_days=GRACE_DAYS,
        direction="both",
        check_stop_out=True, truncate_at_stop_out=True,
        account_leverage=500, stop_out_level_percent=50.0,
        enable_swap=True, enable_commission=True,
        delay_min_ms=0, delay_max_ms=0,
        static_mode=True,
    )
    with open(PY_PAYLOAD_PATH, "w", encoding="utf-8") as f:
        json.dump(result, f)

    cycles = result.get("cycles", [])
    closed = [c for c in cycles if c["closed"]]
    buy = [c for c in closed if c["direction"] == 1]
    sell = [c for c in closed if c["direction"] == -1]
    metrics = result["metrics"]
    print(f"\n[python] closed_cycles={len(closed)} (BUY={len(buy)} SELL={len(sell)}) "
          f"net_profit={metrics.get('net_profit')} "
          f"net_profit_liquidation={metrics.get('net_profit_liquidation')}")
    if result.get("stop_out"):
        print(f"[python] stop_out={result['stop_out']}")
    return result


def dispatch_mt5_side():
    from python_bridge.optimize_supervisor_config import run_backtest_pass

    kv = parse_set_file(SET_PATH)
    lines = [f"{k}={v}" for k, v in kv.items()
             if not _SECTION_KEY.search(k) and k != "FinalGridDate"]
    lines.append(f"FinalGridDate={DATE_TO.strftime('%Y.%m.%d')}")
    lines.append("SupervisorReplayEnabled=false")
    raw_inputs = "\n".join(lines)

    with open(GRID_STATS, encoding="utf-8") as f:
        lines_before = sum(1 for _ in f)
    print(f"[mt5] dispatching pass (grid_stats lines before: {lines_before})...", flush=True)

    result = run_backtest_pass(
        seq=int(time.time() * 1000), ea_name="release5", symbol=SYMBOL, timeframe="H1",
        date_from=DATE_FROM, date_to=DATE_TO + timedelta(days=GRACE_DAYS),
        replay_file_name="unused.jsonl",
        deposit=10000.0, currency="USD", leverage=500, model=4,
        timeout_sec=1200, raw_tester_inputs=raw_inputs,
    )
    print(f"[mt5] {result}", flush=True)

    # agent log retains only the most recent pass - snapshot NOW (lesson of
    # 2026-07-08 / diff_cycles_v4.py's own comment: dda15b8f's order data
    # was lost to the next pass otherwise)
    for agent_log in _glob.glob(r"<MT5_TESTER_HOME>\Tester\Agent-*\logs\*.log"):
        _shutil.copy2(agent_log, os.path.join(SCRIPTS_DIR, "_flea_gbpjpy_agentlog.log"))

    with open(GRID_STATS, encoding="utf-8") as f:
        all_lines = f.read().splitlines()
    real = [json.loads(ln) for ln in all_lines[lines_before:]]
    with open(REAL_CYCLES_PATH, "w", encoding="utf-8") as f:
        json.dump({"mt5_result": result, "cycles": real}, f)
    print(f"[mt5] captured {len(real)} cycles -> {REAL_CYCLES_PATH}", flush=True)
    return real


def diff_report(real, py_cycles):
    for side, label in ((1, "BUY"), (-1, "SELL")):
        r_side = sorted((x for x in real if x["direction"] == side), key=lambda x: _t(x["open_time"]))
        p_side = sorted((x for x in py_cycles if x["direction"] == side and x["closed"]),
                         key=lambda x: _t(x["open_time"]))
        print(f"\n=== {label}: real={len(r_side)} python={len(p_side)} ===")
        i = j = 0
        matched, deltas, shown = 0, [], 0
        TOL = timedelta(minutes=5)
        while i < len(r_side) and j < len(p_side):
            rt, pt = _t(r_side[i]["open_time"]), _t(p_side[j]["open_time"])
            if abs(rt - pt) <= TOL:
                d = p_side[j]["profit"] - r_side[i]["profit"]
                deltas.append(d)
                matched += 1
                if (abs(d) > 1.0 or r_side[i]["levels"] != p_side[j]["levels"]) and shown < 12:
                    print(f"  ~ open {rt} | levels r={r_side[i]['levels']} p={p_side[j]['levels']}"
                          f" | profit r={r_side[i]['profit']:.2f} p={p_side[j]['profit']:.2f} d={d:+.2f}"
                          f" | close r={_t(r_side[i]['close_time'])} p={_t(p_side[j]['close_time'])}")
                    shown += 1
                i += 1
                j += 1
            elif rt < pt:
                if shown < 12:
                    print(f"  R-ONLY open {rt} levels={r_side[i]['levels']} profit={r_side[i]['profit']:.2f}")
                    shown += 1
                i += 1
            else:
                if shown < 12:
                    print(f"  P-ONLY open {pt} levels={p_side[j]['levels']} profit={p_side[j]['profit']:.2f}")
                    shown += 1
                j += 1
        if i < len(r_side):
            print(f"  ... +{len(r_side) - i} more real-only cycles")
        if j < len(p_side):
            print(f"  ... +{len(p_side) - j} more python-only cycles")
        if deltas:
            n = len(deltas)
            print(f"  matched={matched}  profit delta (py-real): sum={sum(deltas):+.2f}"
                  f"  mean={sum(deltas) / n:+.4f}  min={min(deltas):+.2f}  max={max(deltas):+.2f}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dispatch-mt5", action="store_true",
                     help="ALSO dispatch a real MT5 tester pass (Model=4, leverage=500) - "
                          "off by default, this project's convention reserves real MT5 dispatch "
                          "for the user to drive manually")
    args = ap.parse_args()

    py_result = run_python_side()

    if not args.dispatch_mt5:
        print("\n(--dispatch-mt5 not given: python side only, as intended)")
        return

    real = dispatch_mt5_side()
    diff_report(real, py_result.get("cycles", []))


if __name__ == "__main__":
    main()
