# -*- coding: utf-8 -*-
"""Year-long multi-symbol verification campaign (2026-07-19, user request).

39 jobs (20 symbols x 2 community sets, 2024-07-01..2025-07-01) through the
designed tester/optimizer machinery, MULTI-SYMBOL: one shared dispatch
queue feeds BOTH machines simultaneously (dispatch.run_jobs + the
__symbol__ per-job routing added for this campaign) instead of
symbol-after-symbol serialization. Remote (FARMNODE) participation is
auto-detected; a job is remote-eligible ONLY if its tick window is already
present on the remote box after a one-time narrow-slice sync
(cache-locality gate - no multi-GB covering files shuffled around).

Phases (resumable - state in run_catalog/YEAR_VERIFY/state.json):
  conv     wait for the conversion-pair year fetch (detached, phase 1)
  rates    ensure H1 rates caches locally for every symbol
  sync     probe FARMNODE; materialize year slices; ship missing windows
  calib    one real local job -> measured peak RSS + duration (admission)
  bench    micro-benchmark: serial-per-symbol vs mixed dispatch (8 jobs, 1mo)
  python   the 39 year jobs, mixed dispatch, telemetry recorded
  mt5      serial real MT5 passes (verbatim .set inputs), agent logs snapshotted
  compare  py-vs-MT5 gaps, flags for investigation

  python scripts/year_verify_campaign.py           # run/resume all phases
  python scripts/year_verify_campaign.py --phase python   # jump to a phase
"""
from __future__ import annotations

import argparse
import glob as _glob
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import pandas as pd  # noqa: E402

from python_bridge import symbol_spec, tick_cache  # noqa: E402
from python_bridge.dispatch import IDENTITY, RemoteSpec, SSH_OPTS, run_jobs  # noqa: E402
import stan_alert  # noqa: E402  (T-483: scripts/ is on the path above)

OUT = os.path.join(ROOT, "run_catalog", "YEAR_VERIFY")
STATE_PATH = os.path.join(OUT, "state.json")
MANIFEST_PATH = os.path.join(OUT, "manifest.json")
AGENTLOG_DIR = os.path.join(OUT, "agentlogs")
REPORT = os.path.join(OUT, "_REPORT.md")

WORKER_FLAGS = ["--reference-deposit", "10000", "--grace-period-days", "5",
                "--direction", "both", "--check-stop-out",
                "--account-leverage", "500", "--stop-out-level-percent", "50.0",
                "--truncate-at-stop-out", "--enable-swap", "--enable-commission",
                "--delay-min-ms", "0", "--delay-max-ms", "0",
                # 2026-07-20: run both sides on ONE shared account so the EA's
                # account-level guards (CloseAllOrders_By*/StopTrade_ByDrawdown*
                # /No1Order/BiteOrder) actually fire in python - without this
                # the per-side worker ignored them entirely while MT5 honored
                # them, the root of the guard-set py-optimism. Cross-currency
                # uses the §8.1 static-conversion approximation here (fast);
                # run_portfolio is the accurate-verification path (#15/#16).
                "--interleaved"]
LOCAL_WORKERS = 6          # year jobs are RAM-heavy; refined by calib phase
# safety margin over the calibrated peak per worker (2026-07-19): 1.1 (was
# 1.3) - the real Linux peak matched calib to the MB and left 21GB idle at
# 8 workers; 1.1 + MEM_FRACTION 0.85 in batch_runner -> ~11 workers on the
# 46GB FARMNODE (11 x 3.3GB = 36GB, ~12GB left for OS + the 6GB page-cache
# working set). Not lower: a denser-grid config can peak above the EURUSD
# calibration, and the fraction is the remaining buffer, not this.
WORKER_MEM_MARGIN = 1.1
# 4h (was 7200s). Six op_stop year jobs hit the 2h cap in the 2026-07-21
# sweep; four of them are now deferred on the viability certificate, and the
# two that survive the screen (CADJPY_s4, NZDUSD_s0) deserve a cap that lets
# them finish rather than another wasted 2h. Raising this is only safe
# BECAUSE the viability gate below now drops the certified-dead configs
# first - otherwise it would just double the time spent proving nothing.
JOB_TIMEOUT = 14400
TINY_BASE_USD = 150.0      # CLAUDE.md's tiny-base escalation exclusion
GAP_FLAG_PCT = 1.5         # lowered from 3.0 by the user 2026-07-22 night:
                           # the filter-source fix (core #108 UPDATE 17) removed the
                           # class of divergence that made 3% a sensible floor, so the
                           # bar for 'this needs a root cause' comes down with it
DEPOSIT_USD = 10000.0       # fixed campaign deposit (phase_mt5) - keeps the
                           # per-trade $ gap comparable across every set
# A final-balance % gap alone can't tell an accumulated float/rounding drift
# spread over thousands of trades (benign) from a systematic per-trade offset
# over a few hundred (a real bug) - same nominal % gap, 10x different per-trade
# divergence (user note 2026-07-21). Normalise |Δ| by MT5 trade count and RANK
# by the per-trade $ divergence; the GAP_FLAG_PCT flag stays a hard floor (never hides a
# balance divergence), the per-trade magnitude only prioritises the hunt.
PER_TRADE_NOISE_USD = 0.05  # |Δ|/trade below this = accumulated-noise scale
PER_TRADE_HOT_USD = 1.00    # |Δ|/trade above this = per-trade-systematic scale


MONITOR = os.path.join(OUT, "_monitor.json")
_last_progress = {"at": time.time(), "fingerprint": None, "alerted": False}
STALL_ALERT_SEC = 45 * 60


def log(msg: str) -> None:
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


def heartbeat(phase: str, **detail) -> None:
    """The campaign's monitor contract (user requirement 2026-07-19: the
    tester must run autonomously AND stream its state - no silent hangs
    discovered hours later via a timeout). One small json, overwritten on
    every meaningful event; any consumer (GUI, a shell tail, a future
    watchdog) reads the CURRENT phase, progress and the last-change
    timestamp. If the progress fingerprint stops moving for
    STALL_ALERT_SEC during a compute phase, the operator is alerted ONCE
    via scripts/stan_alert.py (a text to assistant, the old voice alert_user.ps1
    as its fallback; T-483) instead of the campaign hanging mutely."""
    now = time.time()
    fp = json.dumps(detail, sort_keys=True, default=str)
    if fp != _last_progress["fingerprint"]:
        _last_progress.update(at=now, fingerprint=fp, alerted=False)
    stalled_for = now - _last_progress["at"]
    hb = {"phase": phase, "at": datetime.now().isoformat(timespec="seconds"),
          "stalled_for_sec": round(stalled_for), **detail}
    tmp = MONITOR + ".tmp"
    json.dump(hb, open(tmp, "w", encoding="utf-8"), indent=1, default=str)
    os.replace(tmp, MONITOR)
    if (stalled_for > STALL_ALERT_SEC and not _last_progress["alerted"]
            and phase in ("python", "mt5", "sync", "conv")):
        _last_progress["alerted"] = True
        stan_alert.notify("year_verify_campaign.py",                # never raises
                          f"Кампания YEAR_VERIFY зависла в фазе {phase} "
                          f"на {stalled_for / 60:.0f} минут", severity="warn")


def load_state() -> dict:
    if os.path.exists(STATE_PATH):
        return json.load(open(STATE_PATH, encoding="utf-8"))
    return {"phase_done": {}, "python_results": {}, "mt5_results": {}, "telemetry": {}}


def save_state(st: dict) -> None:
    tmp = STATE_PATH + ".tmp"
    json.dump(st, open(tmp, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    os.replace(tmp, STATE_PATH)


def manifest() -> dict:
    return json.load(open(MANIFEST_PATH, encoding="utf-8"))


def _window(man) -> tuple[datetime, datetime, datetime]:
    d_from = datetime.fromisoformat(man["date_from"])
    d_to = datetime.fromisoformat(man["date_to"])
    return d_from, d_to, d_to + timedelta(days=man["grace_days"])


# ----------------------------------------------------------------- phases

def _external_fetcher_state() -> str:
    """'dead' when the detached fetcher errored, 'alive' when its log moved
    recently, 'absent' otherwise - the liveness check whose ABSENCE let the
    campaign wait 80 minutes on a crashed producer (2026-07-19)."""
    err = os.path.join(OUT, "_fetch_conv.err")
    logf = os.path.join(OUT, "_fetch_conv.log")
    try:
        if os.path.getsize(err) > 0 and "Traceback" in open(err, encoding="utf-8", errors="replace").read():
            return "dead"
    except OSError:
        pass
    try:
        if time.time() - os.path.getmtime(logf) < 600:
            return "alive"
    except OSError:
        pass
    return "absent"


def phase_conv(st, man) -> None:
    """Data-dependency resolution is part of the PIPELINE now (user's
    2026-07-19 point: the process must organize itself - the manifest
    already declares every dependency, so the campaign fetches what is
    missing INLINE instead of trusting an unsupervised side producer).
    An already-running external fetcher is honored (never two parallel
    IPC fetch processes - the tick-thinning class); a DEAD one fails
    fast instead of being waited on."""
    d_from, _, fetch_to = _window(man)
    pairs = sorted({j["conversion_pair"] for j in man["jobs"] if j["conversion_pair"]})

    def missing_pairs() -> list[str]:
        out = []
        for p in pairs:
            try:
                tick_cache.load_or_fetch_mmap(p, d_from, fetch_to, require_cache=True)
            except Exception:  # noqa: BLE001
                out.append(p)
        return out

    deadline = time.time() + 4 * 3600
    while True:
        missing = missing_pairs()
        if not missing:
            log(f"conv: all pairs cached: {pairs}")
            return
        state = _external_fetcher_state()
        if state == "alive":
            if time.time() > deadline:
                raise RuntimeError("conv: external fetcher alive but no result in 4h - investigate")
            log(f"conv: external fetcher alive, waiting for {missing}")
            heartbeat("conv", waiting_for=missing, fetcher="alive")
            time.sleep(60)
            continue
        if state == "dead":
            log("conv: external fetcher DIED (see _fetch_conv.err) - taking over inline")
        for p in missing:
            log(f"conv: assembling {p} {d_from:%Y-%m-%d}..{fetch_to:%Y-%m-%d} "
                f"(splice cached pieces, fetch only uncovered)")
            heartbeat("conv", assembling=p)
            try:
                df = tick_cache.assemble_window(p, d_from, fetch_to)
            except RuntimeError as e:
                # the History-Center downloader wedges after sustained
                # sequential downloading (instant-empty responses) - the
                # documented cure is a terminal restart; safe HERE because
                # the conv phase never overlaps a tester pass
                log(f"conv: {p} fetch wedged ({e}) - restarting the terminal and retrying")
                from python_bridge import mt5_feed
                mt5_feed.restart_terminal_process()
                df = tick_cache.assemble_window(p, d_from, fetch_to)
            log(f"conv: {p}: {len(df)} ticks cached")


def phase_rates(st, man) -> None:
    from python_bridge import mt5_feed
    d_from, _, fetch_to = _window(man)
    lookback = d_from - timedelta(days=30)
    connected = False
    for j in man["jobs"]:
        sym = j["symbol"]
        tf = j["cfg"].get("timeframe", "H1")
        try:
            tick_cache.load_or_fetch_rates(sym, tf, lookback, fetch_to, require_cache=True)
        except Exception:  # noqa: BLE001
            if not connected:
                mt5_feed.connect()
                connected = True
            log(f"rates: fetching {sym} {tf} {lookback:%Y-%m-%d}..{fetch_to:%Y-%m-%d}")
            tick_cache.load_or_fetch_rates(sym, tf, lookback, fetch_to)
    log("rates: all H1 caches present")


def _ssh(cmd: str, timeout: int = 60) -> str:
    r = subprocess.run(["ssh", *SSH_OPTS, "worker@192.0.2.40", cmd],
                       capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(f"ssh failed: {r.stderr[-200:]}")
    return r.stdout


def probe_remote() -> bool:
    """Auto-detect the FARMNODE worker: reachable + batch_runner + venv python."""
    try:
        out = _ssh("ls /home/worker/setka/python_bridge/remote/batch_runner.py "
                   "&& /home/worker/setka/venv/bin/python -c 'import pandas' && echo READY")
        ok = "READY" in out
        log(f"remote probe: {'READY' if ok else 'not ready'}")
        return ok
    except Exception as e:  # noqa: BLE001
        log(f"remote probe FAILED ({e!r}) - campaign runs LOCAL-ONLY")
        return False


_WIN_RE = re.compile(r"^([A-Z]+)_(\d{4}-\d\d-\d\d)_(\d{4}-\d\d-\d\d)_[0-9a-f]+\.parquet$")


def remote_covered_symbols(man) -> set[str]:
    d_from, _, fetch_to = _window(man)
    names = _ssh("ls /home/worker/setka/tick_cache/").split()
    covered = set()
    for n in names:
        m = _WIN_RE.match(n)
        if not m:
            continue
        a, b = datetime.fromisoformat(m.group(2)), datetime.fromisoformat(m.group(3))
        if a <= d_from and b >= fetch_to:
            covered.add(m.group(1))
    return covered


def phase_sync(st, man) -> None:
    if not probe_remote():
        st["remote_ok"] = False
        return
    st["remote_ok"] = True
    d_from, _, fetch_to = _window(man)
    need_syms = sorted({j["symbol"] for j in man["jobs"]})
    need_pairs = sorted({j["conversion_pair"] for j in man["jobs"] if j["conversion_pair"]})
    covered = remote_covered_symbols(man)
    to_ship = [s for s in (need_syms + need_pairs) if s not in covered]
    log(f"sync: remote already covers {sorted(covered & set(need_syms + need_pairs))}")
    log(f"sync: shipping year slices for {to_ship} (materialize -> scp -> "
        f"delete local copy when a covering file already serves local workers)")

    def _has_covering_local(sym: str) -> bool:
        pat = re.compile(rf"^{re.escape(sym)}_(\d{{4}}-\d\d-\d\d)_(\d{{4}}-\d\d-\d\d)_"
                         rf"[0-9a-f]+\.parquet$")
        for name in os.listdir(os.path.join(ROOT, "tick_cache")):
            m = pat.match(name)
            if not m:
                continue
            a, b = datetime.fromisoformat(m.group(1)), datetime.fromisoformat(m.group(2))
            if a <= d_from and b >= fetch_to and (a, b) != (d_from.date(), fetch_to.date()):
                return True
        return False

    t0 = time.time()
    total_bytes = 0
    # SHIP-AND-DELETE per symbol (2026-07-19 disk-full fix): a year of ticks
    # is ~200-500MB; materializing all 22 as local COPIES filled the disk
    # (the "масштабное движение кэша" the user warned against). Instead we
    # materialize ONE slice, scp it, and delete the local copy when a
    # covering multi-year file already serves the LOCAL worker - so extra
    # local footprint stays ~one slice, not 22.
    for k, sym in enumerate(to_ship):
        p = tick_cache.materialize_window(sym, d_from, fetch_to)
        slice_files = [p + s for s in ("", ".times.npy", ".bid.npy", ".ask.npy", ".quality.json")
                       if os.path.exists(p + s)]
        sz = sum(os.path.getsize(f) for f in slice_files)
        total_bytes += sz
        subprocess.run(["scp", *SSH_OPTS, "-q", *slice_files,
                        "worker@192.0.2.40:/home/worker/setka/tick_cache/"],
                       check=True, timeout=3600)
        # 2026-07-19: do NOT delete - verify_data (which now runs BEFORE
        # sync) stamped these exact windows verified, and local workers
        # must read the VERIFIED exact entry, not fall back to the
        # unverified covering file (that mismatch failed every job on the
        # first run). Disk holds: verify_data already materialized them and
        # free space stayed >30GB.
        log(f"sync: {sym} {sz/1e6:.0f}MB shipped [{k+1}/{len(to_ship)}] (kept, verified)")
        heartbeat("sync", shipped=k + 1, total=len(to_ship))
    # spec dirs + H1 rates for EVERY campaign symbol (tiny) - one scp batch
    small = []
    for sym in need_syms:
        spec_dir = os.path.join(ROOT, "tick_cache", sym)
        if os.path.isdir(spec_dir):
            small.append(spec_dir)
        small += _glob.glob(os.path.join(ROOT, "tick_cache", f"{sym}_H1_*_rates.parquet"))
    for i in range(0, len(small), 8):
        subprocess.run(["scp", *SSH_OPTS, "-q", "-r", *small[i:i + 8],
                        "worker@192.0.2.40:/home/worker/setka/tick_cache/"], check=True, timeout=1800)
    st["sync_seconds"] = round(time.time() - t0, 1)
    st["sync_bytes"] = total_bytes
    log(f"sync: done in {st['sync_seconds']}s, ~{total_bytes/1e9:.2f} GB shipped")


def _job_payload(man, j) -> dict:
    return {**j["cfg"], "__symbol__": j["symbol"],
            "__date_from__": man["date_from"], "__date_to__": man["date_to"]}


def _review_window(sym: str, d_from, fetch_to) -> tuple[str, str]:
    """Data-preflight for ONE symbol's exact window (TESTER_TASK_CONTRACT):
    returns (verdict, detail). verdict in {ok, verified, excluded}.
    - holiday-tagged holes (Christmas/New Year FX closures etc.) are
      GENUINE market closures -> acceptable;
    - a NON-holiday hole is a suspect incomplete-cache gap: re-fetch its
      span from the broker and splice it in (the June-13-2025 EURUSD case:
      broker HAS the ticks, our covering file just missed them);
    - if a non-holiday hole survives the re-fetch it's a genuine broker
      outage we accept too (mark_verified) BUT flag it; a window with only
      holiday/verified holes is mark_verified so assert_data_verified lets
      the tester run."""
    # ensure the exact-window entry + its quality sidecar exist locally
    tick_cache.assemble_window(sym, d_from, fetch_to)
    q = tick_cache.load_quality(sym, d_from, fetch_to)
    holes = (q or {}).get("gaps", [])
    non_holiday = [h for h in holes if not h.get("holiday")]
    refilled = 0
    for h in non_holiday:
        lo = pd.Timestamp(h["start"]).to_pydatetime() - timedelta(days=1)
        hi = pd.Timestamp(h["end"]).to_pydatetime() + timedelta(days=1)
        try:
            from python_bridge import mt5_feed
            span = mt5_feed.fetch_ticks_range(sym, lo, hi)
        except Exception as e:  # noqa: BLE001
            log(f"  {sym}: refetch of {h['start'][:16]} failed ({e})")
            continue
        if span is not None and len(span):
            # splice into the exact-window entry and rewrite atomically
            path = tick_cache._cache_path(sym, d_from, fetch_to, tick_cache._DEFAULT_CACHE_DIR)
            base = pd.read_parquet(path)
            # SPLICE ONLY THE GAP (rv-shared-1 H7, dw-05): a global exact-time
            # drop_duplicates is banned on tick data (tick_cache.splice_into_gap's
            # note) - it collapses a second-floored file to <=1 tick/second and
            # keeps the span's ms copies of the flanking ticks. Keep only the rows
            # strictly inside this hole, floored like the base.
            keep = tick_cache.splice_into_gap(
                span, h["start"], h["end"],
                tick_cache._is_second_resolution(base["time"].values))
            merged = (pd.concat([base, keep], ignore_index=True)
                      .sort_values("time", kind="stable").reset_index(drop=True))
            tick_cache._write_entry_atomic(path, merged, sym, d_from, fetch_to)
            refilled += 1
    q = tick_cache.load_quality(sym, d_from, fetch_to)
    holes = (q or {}).get("gaps", [])
    remaining_non_holiday = [h for h in holes if not h.get("holiday")]
    # Fail-loud on a month-scale hole (2026-07-25, core #108 UPDATE 46): this
    # function used to auto-mark_verified() ANY surviving non-holiday hole
    # with no size threshold, which is how a USDJPY window carrying a 2-month
    # (1498h) blackout got stamped "verified: year_verify_campaign" and then
    # fed both engines a frozen conversion rate for Nov-Dec 2024. An oversized
    # hole is NOT the campaign's to accept - refetch/repair it first
    # (scripts/tick_doctor.py --repair), or a human accepts it consciously via
    # mark_verified(allow_large=True). We EXCLUDE the symbol so it is skipped
    # and surfaced, never silently run on incomplete data.
    oversized = tick_cache._oversized_non_holiday_gaps(remaining_non_holiday)
    if oversized:
        worst = max(oversized, key=lambda g: g["duration_hours"])
        return ("excluded", f"{worst['duration_hours']:.0f}h non-holiday hole "
                            f"({worst['start'][:16]}) over the "
                            f"{tick_cache._MAX_AUTOVERIFY_HOLE_HOURS:.0f}h ceiling (refilled "
                            f"{refilled}); NOT auto-verified - run tick_doctor.py --repair {sym}")
    if remaining_non_holiday:
        # a genuine, SMALL broker outage (M1 can't fill either) - accept for
        # the py-vs-MT5 cross-check (both platforms see the same hole) but flag
        tick_cache.mark_verified(sym, d_from, fetch_to, verified_by="year_verify_campaign")
        return ("verified", f"{len(remaining_non_holiday)} genuine non-holiday hole(s) "
                            f"accepted (refilled {refilled}); flagged")
    tick_cache.mark_verified(sym, d_from, fetch_to, verified_by="year_verify_campaign")
    return ("verified", f"{len(holes)} holiday-closure hole(s) accepted, refilled {refilled}")


def phase_verify_data(st, man) -> None:
    """Per-symbol tick review BEFORE any run (assert_data_verified gate):
    year windows always span Christmas/New Year FX closures, so every year
    campaign must review holes. Also re-fills incomplete-cache gaps
    (2026-07-19: the campaign hit UnverifiedDataError on all symbols)."""
    d_from, _, fetch_to = _window(man)
    syms = sorted({j["symbol"] for j in man["jobs"]}
                  | {j["conversion_pair"] for j in man["jobs"] if j["conversion_pair"]})
    st.setdefault("data_review", {})
    for k, sym in enumerate(syms):
        if sym in st["data_review"]:
            continue
        verdict, detail = _review_window(sym, d_from, fetch_to)
        st["data_review"][sym] = {"verdict": verdict, "detail": detail}
        log(f"verify_data: {sym} -> {verdict} ({detail}) [{k+1}/{len(syms)}]")
        heartbeat("verify_data", reviewed=k + 1, total=len(syms), current=sym)
        save_state(st)
    excluded = [s for s, r in st["data_review"].items() if r["verdict"] == "excluded"]
    log(f"verify_data: done; excluded {excluded or 'none'}")


def phase_calib(st, man) -> None:
    """One real local year job -> measured peak RSS + wall time."""
    j = next(x for x in man["jobs"] if x["symbol"] == "EURUSD")
    scratch = os.path.join(ROOT, "scratch", "year_verify_calib")
    os.makedirs(scratch, exist_ok=True)
    cfg_path = os.path.join(scratch, "calib.json")
    json.dump(_job_payload(man, j), open(cfg_path, "w"))
    cmd = [sys.executable, "-m", "python_bridge.loadtest.supervisor_worker",
           cfg_path, j["symbol"], man["date_from"], man["date_to"], *WORKER_FLAGS]
    t0 = time.time()
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=JOB_TIMEOUT)
    dur = time.time() - t0
    if res.returncode != 0:
        raise RuntimeError(f"calibration job failed: {res.stderr[-1500:]}")
    payload = json.loads(res.stdout.strip().splitlines()[-1])
    peak = float(payload.get("peak_memory_mb") or 2500)
    st["calib"] = {"seconds": round(dur, 1), "peak_memory_mb": peak}
    st["python_results"][j["key"]] = payload  # a real result - keep it
    log(f"calib: {dur:.0f}s, peak {peak:.0f}MB -> mem_per_worker="
        f"{peak * WORKER_MEM_MARGIN:.0f}MB")


def _remote_spec(st) -> RemoteSpec | None:
    if not st.get("remote_ok"):
        return None
    peak = st.get("calib", {}).get("peak_memory_mb", 2500)
    return RemoteSpec(max_workers=30, mem_per_worker_mb=peak * WORKER_MEM_MARGIN,
                      job_timeout_sec=JOB_TIMEOUT)


def phase_bench(st, man) -> None:
    """Micro-benchmark: 8 one-month jobs on 4 symbols - serial per-symbol
    run_jobs vs ONE mixed multi-symbol call. Quantifies the multi-symbol
    scheduler's win on real machinery without burning hours."""
    d_from = "2025-01-01"
    d_to = "2025-02-01"
    syms = ["EURUSD", "GBPJPY", "USDCHF", "NZDUSD"]
    by_sym = {}
    for s in syms:
        j = next(x for x in man["jobs"] if x["symbol"] == s)
        by_sym[s] = {f"{s}_a": {**j["cfg"], "__symbol__": s,
                                 "__date_from__": d_from, "__date_to__": d_to},
                     f"{s}_b": {**j["cfg"], "grid_step_base_pips_sell":
                                j["cfg"].get("grid_step_base_pips_sell", 20) + 2,
                                 "__symbol__": s,
                                 "__date_from__": d_from, "__date_to__": d_to}}
    remote = _remote_spec(st)

    t0 = time.time()
    for s in syms:
        run_jobs(by_sym[s], s, d_from, d_to, WORKER_FLAGS,
                 scratch=os.path.join(ROOT, "scratch", f"yv_bench_ser_{s}"),
                 local_workers=LOCAL_WORKERS, remote=remote, job_timeout=1800,
                 progress=False)
    serial = time.time() - t0

    mixed_jobs = {k: v for s in syms for k, v in by_sym[s].items()}
    t0 = time.time()
    run_jobs(mixed_jobs, "MULTI", d_from, d_to, WORKER_FLAGS,
             scratch=os.path.join(ROOT, "scratch", "yv_bench_mix"),
             local_workers=LOCAL_WORKERS, remote=remote, job_timeout=1800,
             progress=False)
    mixed = time.time() - t0
    st["bench"] = {"serial_sec": round(serial, 1), "mixed_sec": round(mixed, 1),
                   "speedup": round(serial / mixed, 2) if mixed else None}
    log(f"bench: serial-per-symbol {serial:.0f}s vs mixed {mixed:.0f}s "
        f"-> x{serial / mixed:.2f}")


# There is deliberately NO hand-maintained exclusion list here. The four
# jobs excluded on 2026-07-21 (AUDJPY_s3/s4/s5, CADJPY_s3) were first pinned
# in a DEFERRED_JOBS constant, then dropped again once the viability gate
# below went live: a hardcoded list is a second copy of the truth that goes
# stale the moment the window moves, while the gate re-derives the same
# verdict from the actual price history every sweep (it costs ~1.4s of numba
# per symbol). The evidence for those four lives in the report and in git,
# not in a constant. If a job ever needs excluding for a reason the gate
# CANNOT see, add it here with that reason - not with one the gate covers.


def _gate_reject_reason(payload: dict) -> str | None:
    """Runs the job's cfg through the pre-tester gate chain and returns the
    rejection reason, or None if it is cleared for the sim.

    ONLY the gates the worker itself already applies are enabled here
    (validate: the EA's own OnInit consistency). check_deposit stays off and
    no excursion profile is passed, so this cannot reject a job that would
    otherwise have produced a number - it only moves an already-certain
    rejection from "the worker crashed 90 minutes in" to "never dispatched,
    with a reason". Found by triaging the 2026-07-21 campaign: three
    community sets (AUDCAD_s5, NZDCAD_s4/s5) carry MultLevel3 with
    MultLevel2=0, which defines.mqh's valid_inte chain (:531-535) rejects
    outright - the real EA refuses to init on them too, which is why MT5
    has no result for them either. They were being recorded as python
    FAILURES, indistinguishable from a real crash."""
    import dataclasses
    from python_bridge.config import SupervisorConfig
    from python_bridge.pretester_gates import screen_config

    names = {f.name for f in dataclasses.fields(SupervisorConfig)}
    kw = {k: v for k, v in payload.items() if k in names}
    kw["symbol"] = payload["__symbol__"]
    report = screen_config(SupervisorConfig(**kw), payload["__symbol__"],
                            check_deposit=False)
    if report.accepted:
        return None
    reasons = [r for g in report.results if not g.passed for r in g.reasons]
    return f"{report.rejected_by}: " + "; ".join(reasons)


def _viability_reject(jobs: dict, man) -> dict:
    """Analytic viability screen over the jobs still standing, grouped BY
    SYMBOL: the excursion profile is per (symbol, window) and costs one tick
    load + ~1.4s of numba, while screening a config off it is O(levels). Per
    job it would be per-job tick loads for nothing.

    Only CERTIFIED deaths are dropped (viability_pregate's own rule): for
    op_stop the no-gap death distance is an upper bound, so `worst_run >=
    death_distance` means the real ladder dies too. An op_stop SURVIVAL is
    advisory and never used to drop - NZDUSD_s0 passed this screen while its
    MT5 pass shows the account wiped (-9201.57), which is exactly why the
    clear side is not trusted.

    A screening FAILURE (missing ticks, bad price) must never reject a job:
    it logs and leaves the symbol's jobs in the sweep."""
    from python_bridge.loadtest.survivor_rounds import viability_pregate

    d_from, d_to, _ = _window(man)
    by_sym: dict[str, dict] = {}
    for key, payload in jobs.items():
        by_sym.setdefault(payload["__symbol__"], {})[key] = payload

    dropped: dict[str, str] = {}
    for sym, sym_jobs in by_sym.items():
        t0 = time.time()
        try:
            _, drop = viability_pregate(sym_jobs, sym, d_from, d_to,
                                        deposit=DEPOSIT_USD, leverage=500,
                                        stop_out_pct=50.0)
        except Exception as e:  # noqa: BLE001 - screening is an optimisation
            log(f"python: viability screen FAILED for {sym} ({type(e).__name__}: {e}) "
                f"- keeping its {len(sym_jobs)} jobs")
            continue
        for k, why in drop.items():
            dropped[k] = "viability: " + why
            log(f"python: VIABILITY DROP {k}: {why}")
        log(f"python: viability screened {sym} ({len(sym_jobs)} jobs, "
            f"{len(drop)} dropped) in {time.time() - t0:.1f}s")
    return dropped


def phase_python(st, man) -> None:
    jobs = {}
    for j in man["jobs"]:
        if j["key"] in st["python_results"]:
            continue
        jobs[j["key"]] = _job_payload(man, j)

    rejected = dict(st.get("python_rejected") or {})
    for key in list(jobs):
        why = _gate_reject_reason(jobs[key])
        if why is not None:
            rejected[key] = why
            del jobs[key]
            log(f"python: GATE REJECT {key}: {why[:160]}")

    for key, why in _viability_reject(jobs, man).items():
        rejected[key] = why
        del jobs[key]
    st["python_rejected"] = rejected

    if not jobs:
        log("python: nothing left")
        return
    remote = _remote_spec(st)
    eligible = None
    if remote is not None:
        covered = remote_covered_symbols(man)
        pair_of = {j["key"]: j.get("conversion_pair") for j in man["jobs"]}
        eligible = {k for k in jobs
                    if jobs[k]["__symbol__"] in covered
                    and (pair_of.get(k) is None or pair_of[k] in covered)}
        log(f"python: {len(eligible)}/{len(jobs)} jobs remote-eligible")
    telemetry: dict = {}
    import threading
    stop_mon = threading.Event()

    def _monitor_loop() -> None:
        while not stop_mon.wait(30):
            jobs_t = telemetry.get("jobs", {})
            done = [v for v in jobs_t.values()]
            heartbeat("python", done=len(done), total=len(jobs),
                      local=sum(1 for v in done if v.get("where") == "local"),
                      remote=sum(1 for v in done if v.get("where") == "remote"),
                      failed=sum(1 for v in done if not v.get("ok")))

    mon = threading.Thread(target=_monitor_loop, daemon=True)
    mon.start()
    results, failures = run_jobs(
        jobs, "MULTI", man["date_from"], man["date_to"], WORKER_FLAGS,
        scratch=os.path.join(ROOT, "scratch", "year_verify_py"),
        local_workers=LOCAL_WORKERS, remote=remote, job_timeout=JOB_TIMEOUT,
        remote_eligible=eligible, telemetry=telemetry)
    stop_mon.set()
    st["python_results"].update(results)
    st["python_failures"] = failures
    st["telemetry"] = {k: v for k, v in telemetry.get("jobs", {}).items()}
    where = [v["where"] for v in st["telemetry"].values() if v.get("ok")]
    log(f"python: {len(results)} ok ({where.count('local')} local / "
        f"{where.count('remote')} remote), {len(failures)} failed")
    for k, e in failures.items():
        log(f"  FAIL {k}: {e[:160]}")


def phase_mt5(st, man) -> None:
    from python_bridge.optimize_supervisor_config import run_backtest_pass
    from python_bridge.set_converter import (parse_set_file, _SECTION_KEY,
                                             ea_full_input_defaults_ini)
    from python_bridge.write_command import common_files_dir

    os.makedirs(AGENTLOG_DIR, exist_ok=True)
    d_from, d_to, fetch_to = _window(man)
    for j in man["jobs"]:
        key = j["key"]
        if key in st["mt5_results"]:
            continue
        if key not in st["python_results"]:
            log(f"mt5: skip {key} (no python result)")
            continue
        # FULL-SURFACE emission (2026-07-20 contamination fix) via the ONE
        # sanctioned builder (2026-07-26): full_surface_for_tester overlays
        # the .set onto the EA's complete default surface AND whitelists
        # against the EA's own inputs - the R314-family section comments
        # (Cyrillic values _SECTION_KEY's date-style regex can't see) leaked
        # into 19 baselines' pastes and corrupted their input application
        # (CHFJPY_s5 ran without its 2450 guard -> a manufactured +143% gap).
        full = full_surface_for_tester(j["set_path"])
        full["FinalGridDate"] = d_to.strftime("%Y.%m.%d")
        full["SupervisorReplayEnabled"] = "false"
        lines = [f"{k}={v}" for k, v in full.items()]
        log(f"mt5: dispatching {key} ({j['symbol']}, {j['set_name'][:50]})")
        heartbeat("mt5", current=key, done=len(st["mt5_results"]), total=len(man["jobs"]))
        t0 = time.time()
        result = run_backtest_pass(
            seq=int(time.time() * 1000), ea_name="release5", symbol=j["symbol"],
            timeframe="H1", date_from=d_from, date_to=fetch_to,
            replay_file_name="unused.jsonl", deposit=10000.0, currency="USD",
            leverage=500, model=4, timeout_sec=5400,
            raw_tester_inputs="\n".join(lines))
        # agent-log snapshot RULE (only the last pass survives otherwise)
        for al in _glob.glob(r"<MT5_TESTER_HOME>\Tester\Agent-*\logs\*.log"):
            shutil.copy2(al, os.path.join(AGENTLOG_DIR, f"{key}.log"))
        st["mt5_results"][key] = {"result": result, "seconds": round(time.time() - t0, 1)}
        save_state(st)
        log(f"mt5: {key} -> profit={result.get('profit')} trades={result.get('trades')} "
            f"({st['mt5_results'][key]['seconds']:.0f}s)")
        write_report(st, man)


def _py_liquidation(payload: dict) -> float:
    """The python number to compare against a tester pass.

    MUST be metrics["net_profit_liquidation"] - report.py says so at its
    definition ("Any comparison against a tester pass must use
    net_profit_liquidation"), and until 2026-07-21 this function ignored it
    and re-derived a total by summing the payload's cycle list instead.
    That is wrong whenever the run stopped out, because the worker computes
    metrics on the TRUNCATED run while the payload keeps the FULL cycle
    list. Summing it resurrects an account that was already liquidated:

      GBPAUD_s1  stopped out on cycle 11 (basket force-closed at -8883);
                 the payload holds 176 more cycles worth +33k, so the
                 report showed +32994 against MT5's -8958 (a -468% "gap")
                 where the engine itself had -8805, i.e. -1.7%.
      EURUSD_s4  payload carries one OPEN cycle floating -363,668 on a
                 $10k deposit - impossible on a real account - giving
                 -338,607 vs MT5's -8,772 (+3760%).

    Six of the sweep's worst divergences were this artifact, not the
    engine. The cycle-sum fallback stays only for a payload with no
    metrics at all."""
    metrics = payload.get("metrics") or {}
    if "net_profit_liquidation" in metrics:
        return float(metrics["net_profit_liquidation"])
    closed = sum(c["profit"] for c in payload.get("cycles", []) if c.get("closed"))
    floating = sum(c["profit"] for c in payload.get("cycles", []) if not c.get("closed"))
    return closed + floating


def _post_liquidation_cycles(payload: dict) -> int:
    """How many closed cycles the payload holds beyond the truncated run the
    metrics were computed on. >0 means the account stopped out and the
    payload's tail is post-liquidation fiction - worth surfacing, since any
    consumer that sums `cycles` (as this report used to) gets that fiction."""
    metrics = payload.get("metrics") or {}
    if "trades" not in metrics:
        return 0
    closed = sum(1 for c in payload.get("cycles", []) if c.get("closed"))
    return max(0, closed - int(metrics["trades"]))


def phase_compare(st, man) -> None:
    write_report(st, man, final=True)


def write_report(st, man, final: bool = False) -> None:
    d_from_w, _, fetch_to_w = _window(man)
    rows, flags = [], []
    for j in man["jobs"]:
        key = j["key"]
        py = st["python_results"].get(key)
        mt = st["mt5_results"].get(key, {}).get("result")
        if py is None:
            continue
        # POST-HOC density check (2026-07-26): a stored py result records the
        # tick_count it was computed on; judged against the broker-truth
        # density registry this exposes results computed on §5.9-THIN data
        # WITHOUT rerunning anything - the 48-jobs-on-thin-ticks class is
        # flagged as a DATA artifact instead of burning a bug-hunt on it.
        thin_data = False
        if py.get("tick_count"):
            dv = tick_cache.density_verdict(j["symbol"], d_from_w, fetch_to_w,
                                            n_ticks=int(py["tick_count"]))
            thin_data = dv["status"] == "thin"
        liq = _py_liquidation(py)
        if mt is None:
            rows.append((key, j["symbol"], liq, None, None, None, None, ""))
            continue
        real = mt.get("profit")
        trades = mt.get("trades") or 0
        gap = (real - liq) / abs(real) * 100 if real else float("inf")
        gap_usd = (real - liq) if real is not None else None
        # per-trade $ divergence: the SAME final-balance % gap means very
        # different things over 3000 vs 300 trades (user, 2026-07-21). The
        # fixed $10k deposit makes $/trade directly comparable across sets.
        per_trade = abs(gap_usd) / trades if (gap_usd is not None and trades) else None
        tiny = abs(real or 0) < TINY_BASE_USD
        mark = ""
        if thin_data:
            # a py number computed on thin ticks can never match the tester -
            # rerun on dense data (scripts/rerun_thin_py.py) before hunting
            mark = "THIN-DATA"
            flags.append(key)
        elif tiny:
            mark = "tiny-base"
        elif abs(gap) > GAP_FLAG_PCT:
            # a >3% balance gap is ALWAYS surfaced (safety floor); the per-trade
            # magnitude only ranks it - acc = spread thin over many trades
            # (float/rounding-noise scale, hunt last), pt = concentrated per
            # trade (a systematic-bug scale, hunt first).
            mark = ("INVESTIGATE-acc" if (per_trade is not None and per_trade < PER_TRADE_NOISE_USD)
                    else "INVESTIGATE-pt")
            flags.append(key)
        elif per_trade is not None and per_trade >= PER_TRADE_HOT_USD:
            # balance still within 3% but a large systematic per-trade offset is
            # accumulating - an early bug signal the flat-% rule alone misses.
            mark = "watch-pt"
            flags.append(key)
        rows.append((key, j["symbol"], liq, real, trades, gap, per_trade, mark))
    with open(REPORT, "w", encoding="utf-8") as f:
        f.write(f"# YEAR_VERIFY report ({datetime.now():%Y-%m-%d %H:%M})\n\n")
        f.write(f"window {man['date_from']}..{man['date_to']} (+{man['grace_days']}d grace), "
                f"leverage 1:500, deposit $10k, Model=4, verbatim community sets\n\n")
        if st.get("bench"):
            b = st["bench"]
            f.write(f"multi-symbol dispatch benchmark: serial {b['serial_sec']}s vs "
                    f"mixed {b['mixed_sec']}s -> x{b['speedup']}\n\n")
        tel = st.get("telemetry", {})
        if tel:
            ok = [v for v in tel.values() if v.get("ok")]
            f.write(f"python phase: {len(ok)} jobs "
                    f"({sum(1 for v in ok if v['where'] == 'local')} local / "
                    f"{sum(1 for v in ok if v['where'] == 'remote')} remote)\n\n")
        f.write("| key | symbol | py liquidation | MT5 profit | trades | gap % | $/trade | verdict |\n")
        f.write("|---|---|---|---|---|---|---|---|\n")
        for key, sym, liq, real, trades, gap, per_trade, mark in rows:
            f.write(f"| {key} | {sym} | {liq:+.2f} | "
                    f"{'' if real is None else f'{real:+.2f}'} | "
                    f"{'' if trades is None else trades} | "
                    f"{'' if gap is None else f'{gap:+.2f}'} | "
                    f"{'' if per_trade is None else f'{per_trade:.4f}'} | {mark} |\n")
        # Runs the python side liquidated. Surfaced because the payload's
        # cycle list continues PAST the stop-out (the worker truncates only
        # what it feeds the metrics), so anything summing `cycles` reads a
        # resurrected account - the bug this report shipped until
        # 2026-07-21. See _py_liquidation.
        stopped = [(j["key"], _post_liquidation_cycles(st["python_results"][j["key"]]))
                   for j in man["jobs"] if st["python_results"].get(j["key"])]
        stopped = [(k, n) for k, n in stopped if n > 0]
        if stopped:
            f.write(f"\n## stopped out in python ({len(stopped)})\n\n")
            f.write("payload keeps post-liquidation cycles - compare via "
                    "metrics.net_profit_liquidation only\n\n")
            for key, n in sorted(stopped, key=lambda kv: -kv[1]):
                f.write(f"- **{key}** - {n} cycles after the stop-out\n")

        # Jobs that produced NO python number are skipped by the loop above,
        # so before 2026-07-21 they vanished from the report without a trace
        # (nine of them in the 88-job sweep). Account for every manifest job:
        # a gate rejection and a two-hour timeout are different findings and
        # neither is "silently absent".
        rej = st.get("python_rejected") or {}
        fails = st.get("python_failures") or {}
        unaccounted = [j["key"] for j in man["jobs"]
                       if st["python_results"].get(j["key"]) is None
                       and j["key"] not in rej and j["key"] not in fails]
        if rej or fails or unaccounted:
            f.write("\n## no python result\n\n")
            for key, why in sorted(rej.items()):
                if why.startswith("deferred - "):
                    f.write(f"- **{key}** - DEFERRED, {why[len('deferred - '):]}\n")
                else:
                    f.write(f"- **{key}** - rejected by the pre-tester gate: {why}\n")
            for key, err in sorted(fails.items()):
                one = " ".join(str(err).split())
                if "TimeoutExpired" in one:
                    # the repr is the whole argv; only the cap is informative
                    secs = re.search(r"(\d+)\s*\)\s*$", one)
                    f.write(f"- **{key}** - TIMEOUT after "
                            f"{secs.group(1) + 's' if secs else 'the job cap'}\n")
                else:
                    f.write(f"- **{key}** - FAILED: {one[-220:]}\n")
            for key in sorted(unaccounted):
                f.write(f"- **{key}** - never ran\n")
        if final:
            f.write(f"\nflagged for investigation: {flags or 'NONE'}\n")
    if final:
        log(f"compare: {len(flags)} flagged: {flags}")


PHASES = [("conv", phase_conv), ("rates", phase_rates),
          ("verify_data", phase_verify_data), ("sync", phase_sync),
          ("calib", phase_calib), ("bench", phase_bench),
          ("python", phase_python), ("mt5", phase_mt5), ("compare", phase_compare)]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", default=None, help="start from this phase")
    args = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    man = manifest()
    st = load_state()
    started = args.phase is None
    for name, fn in PHASES:
        if not started:
            if name == args.phase:
                started = True
            else:
                continue
        if st["phase_done"].get(name) and name not in ("mt5", "compare"):
            log(f"phase {name}: already done, skip")
            continue
        log(f"=== phase {name} ===")
        fn(st, man)
        st["phase_done"][name] = True
        save_state(st)
    log("campaign complete")


if __name__ == "__main__":
    main()
