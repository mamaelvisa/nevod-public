# -*- coding: utf-8 -*-
"""DENYA baseline-28 (plan §4 step 0; user 2026-08-02: a SIMPLE separate
pass for lab data while the methodology work goes on its own track).

Runs his 28 original 2018 sets (sets_tlap_2738/62929_*_Denya.set, v1.43,
optimized on 2017.01-2018.02) over OUR window 2022-06..2026-07 — the
"are 2018 sets alive 8 years later" epoch-transfer test. Recipe follows
the replication plan's phase A: NO kopilka (closer to his 2018 runs),
honest costs, SO=50, static mode, reference deposit $10k per set (his
100k was for all 28 together; per-set numbers rescale linearly).

Dispatched per symbol (dispatch_configs is per-symbol); symbols missing
from the tick cache are REPORTED and skipped, not fetched (28 exotic
crosses; fetch-what's-missing is a separate decision).

  python -X utf8 scripts/denya_baseline.py            # dispatch
  python -X utf8 scripts/denya_baseline.py --report
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge import tick_cache  # noqa: E402
from python_bridge.set_bridge import config_dict_from_set  # noqa: E402
from python_bridge.study import dispatch_configs  # noqa: E402

# DATE_TO is NOMINAL: dispatch_multi_symbol clamps each pair to ITS OWN
# cache edge (mostly 2026-07-15), which matches the EXISTING full-window
# entries on both boxes EXACTLY - zero slice shipping. (A hard 06-30 cap
# here forced the preflight to ship near-duplicate slices and filled
# FARMNODE's /data to 100% - 2026-08-02.)
DATE_FROM, DATE_TO = "2022-06-01", "2026-07-27"
MONTHS = 49.5  # approx: per-pair windows end 07-15..07-28; report note
SET_DIR = os.path.join(ROOT, "sets_tlap_2738")
CATALOG = os.path.join(ROOT, "run_catalog", "DENYA_BASELINE28")
NAME_RE = re.compile(r"62929_.*_\d\d_([a-zA-Z]{6})_.*_Denya\.set$")


def _flags() -> list:
    # plan §3 phase A: no kopilka; everything else the honest standard
    return ["--static-mode", "--conversion-mode", "static", "--interleaved",
            "--check-stop-out", "--truncate-at-stop-out",
            "--enable-swap", "--enable-commission",
            "--delay-min-ms", "0", "--delay-max-ms", "0",
            "--account-leverage", "500", "--stop-out-level-percent", "50",
            "--reference-deposit", "10000", "--grace-period-days", "21"]


def discover() -> dict:
    """{symbol: set_path} from the 28 Denya set files."""
    out = {}
    for p in sorted(glob.glob(os.path.join(SET_DIR, "62929_*_Denya.set"))):
        m = NAME_RE.search(os.path.basename(p))
        if m:
            out[m.group(1).upper()] = p
    return out


def run() -> None:
    # 4 PARALLEL per-symbol dispatchers (proven single-symbol remote path;
    # the multi-symbol remote batch died: batch_runner is symbol-bound).
    # Each gets its own study name -> own scratch/watch dirs -> own runner;
    # remote_max_workers=2 per runner keeps 4x2x4GB inside FARMNODE RAM.
    from concurrent.futures import ThreadPoolExecutor
    sets = discover()
    print(f"[denya28] {len(sets)} sets discovered", flush=True)

    import threading, time as _time
    _stagger = threading.Semaphore(1)
    _started = []

    def one(sym_path):
        sym, path = sym_path
        # STAGGERED preflight starts: 4 simultaneous preflights race on the
        # shared remote repo (tar resync vs core_sha256 verify) and fail
        # each other - space them ~90s apart; the RUN phases still overlap
        with _stagger:
            _started.append(sym)
            _time.sleep(0 if len(_started) == 1 else 90)
        key = f"denya_{sym}"
        if os.path.exists(os.path.join(CATALOG, key + ".json")):
            return
        try:
            cfg = config_dict_from_set(path, sym)
        except Exception as e:  # noqa: BLE001
            print(f"[denya28] {sym}: BRIDGE FAILED ({type(e).__name__}: {e})", flush=True)
            return
        try:
            # local slots enabled 2026-08-06 (live bot stopped; dispatch.py's
            # LIVE-SAFETY GATE remains the belt) - see t11_cap_on_fx
            dispatch_configs(f"denya28_{sym}", {key: cfg}, sym, DATE_FROM, DATE_TO,
                             _flags(), CATALOG, mem_per_worker_mb=4000.0,
                             remote_max_workers=2, local_per_worker_gb=4.0,
                             local_cap=2, job_timeout=14400)
        except Exception as e:  # noqa: BLE001
            print(f"[denya28] {sym}: DISPATCH FAILED ({type(e).__name__}: {e})", flush=True)

    # fleet-policy-exempt: это НЕ локальный вычислительный пул, а 4 нити-
    # диспетчера, каждая из которых только раздаёт работу на ферму. Число
    # связано с бюджетом памяти FARMNODE (4 нити x 2 удалённых воркера x 4 ГБ,
    # см. комментарий в run()), а не с ядрами этой машины, поэтому
    # local_slots() тут дал бы неверный ответ.
    with ThreadPoolExecutor(max_workers=4) as ex:
        list(ex.map(one, sorted(sets.items())))
    # sequential retry pass for preflight-race victims
    for sym, path in sorted(sets.items()):
        key = f"denya_{sym}"
        if os.path.exists(os.path.join(CATALOG, key + ".json")):
            continue
        try:
            cfg = config_dict_from_set(path, sym)
            dispatch_configs(f"denya28r_{sym}", {key: cfg}, sym, DATE_FROM, DATE_TO,
                             _flags(), CATALOG, mem_per_worker_mb=4000.0,
                             remote_max_workers=4, local_per_worker_gb=4.0,
                             local_cap=2, job_timeout=14400)
        except Exception as e:  # noqa: BLE001
            print(f"[denya28] retry {sym}: {type(e).__name__}: {e}", flush=True)


def report() -> None:
    rows = []
    for p in glob.glob(os.path.join(CATALOG, "*.json")):
        card = json.load(open(p, encoding="utf-8"))
        m = card.get("payload", {}).get("metrics", {})
        if not m:
            continue
        # STOP-OUT LIVES IN payload["stop_out"], NOT IN stopped_out_at
        # (bug found 2026-08-13). The old read asked for a key that exists
        # nowhere in the card, got None on all seventeen, printed "-" and
        # concluded "survived: 17/17". Fourteen of them had blown the
        # deposit, eleven within the first four months of the window - the
        # table's own columns said so out loud (6-31 trades in four years,
        # drawdowns of 50 000 to 582 338 against a 10 000 deposit) and the
        # summary line contradicted them.
        # THIRD TIME IN TWO DAYS for this class: reading a key that is not
        # there and receiving a harmless-looking default. So a missing
        # structure now prints "?" - unknown - and never "-", which means
        # measured-and-fine.
        so_block = card["payload"].get("stop_out")
        if so_block is None:
            so = "?"
        elif (so_block.get("outcome") or {}).get("stopped_out"):
            so = str(so_block.get("time"))[:10]
        else:
            so = None
        rows.append((card["key"].replace("denya_", ""),
                     float(m.get("net_profit", 0.0)),
                     float(m.get("net_profit_liquidation", 0.0)),
                     float(m.get("equity_recovery_factor", 0.0)),
                     max(float(m.get("equity_max_drawdown", 0.0)),
                         float(m.get("initial_equity_drawdown_max", 0.0))),
                     int(m.get("trades", 0)),
                     so if so else "-"))
    rows.sort(key=lambda r: -r[2])
    print(f"DENYA BASELINE-28 — {len(rows)} cards ({DATE_FROM}..{DATE_TO}, dep $10k, no kopilka)")
    print(f"{'pair':8} {'net':>9} {'net_liq':>9} {'recF':>6} {'worst_dd':>9} {'trades':>7} {'SO':>11}")
    surv = 0
    for sym, net, liq, recf, dd, tr, so in rows:
        surv += (so == "-")
        print(f"{sym:8} {net:9.0f} {liq:9.0f} {recf:6.2f} {dd:9.0f} {tr:7d} {so:>11}")
    print(f"\nsurvived: {surv}/{len(rows)}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()
    report() if args.report else run()


if __name__ == "__main__":
    main()
