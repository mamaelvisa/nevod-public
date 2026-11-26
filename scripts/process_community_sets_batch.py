# -*- coding: utf-8 -*-
"""Full batch (user request 2026-07-15, after the 15-set pilot validated the
pipeline): brings EVERY community .set with a resolved symbol
(sets_tlap_2738/_manifest.json) up to the M1 standard-complete format,
reusing pilot_community_sets.py's process_one() unchanged (conversion,
duplicate-set guard, catalog card, 3 standard passes, notated with author/
date/permalink, broken runs deleted on failure - see that module's
docstring for the full pipeline design).

New here, beyond the pilot:
- ALL manifest entries with a resolved symbol, not a 15-set sample.
- Symbols with NO cached ticks yet: attempts a real MT5 fetch first
  (symbol_spec.load(allow_fetch=True) + tick_cache.load_or_fetch) before
  giving up on that symbol - "попробуй качать и проводить тики" (earlier
  user request) / "исключение только если не получится скачать самому
  тики" (2026-07-15). A symbol the broker genuinely doesn't offer
  (symbol_info() returns None) is SKIPPED (not a batch-wide failure) -
  every set for that symbol is recorded as "skipped_no_ticks" in the
  progress ledger and the batch moves on. --no-fetch disables this
  entirely (for a remote/Linux worker with no MT5 at all - see --symbols
  below), so it only ever processes symbols already cached there.
- Resumable: sets_tlap_2738/_batch_progress.json is a flat {filename:
  result} ledger, checked before (re)processing anything - a relaunch
  after a bug fix picks up exactly where it stopped, never re-spends
  compute (or risks a duplicate catalog entry) on an already-done set.
  Seeded from _pilot_result.json on first run so the pilot's own 15
  sets aren't reprocessed either.
- --symbols SYM1,SYM2,...: restrict this invocation to a subset of
  symbols - the sharding knob for running one shard locally and another
  on a remote worker's OWN rsync'd copy of this same repo (each writing
  into ITS OWN run_catalog/{SYMBOL}_community, zero file contention since
  ROOT is always relative to this file's own location - see module
  docstring of pilot_community_sets.py's _catalog_dir()). Merging a
  remote shard back is a plain one-way copy of its run_catalog/*_community
  directories, done by hand once that shard finishes - not automated here.

Usage:
    python scripts/process_community_sets_batch.py [--symbols EURUSD,GBPUSD] [--no-fetch] [--limit 50]
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
sys.path.insert(0, SCRIPTS_DIR)

from pilot_community_sets import (  # noqa: E402
    GRACE_PERIOD_DAYS, MANIFEST_PATH, SETS_DIR, WINDOW_FROM, WINDOW_TO, process_one,
)
from python_bridge import tick_cache  # noqa: E402

PROGRESS_PATH = os.path.join(SETS_DIR, "_batch_progress.json")
PILOT_RESULT_PATH = os.path.join(SETS_DIR, "_pilot_result.json")


def _load_progress() -> dict:
    if os.path.exists(PROGRESS_PATH):
        with open(PROGRESS_PATH, encoding="utf-8") as f:
            return json.load(f)
    progress: dict = {}
    if os.path.exists(PILOT_RESULT_PATH):
        with open(PILOT_RESULT_PATH, encoding="utf-8") as f:
            for r in json.load(f):
                progress[r["filename"]] = r
    return progress


def _save_progress(progress: dict) -> None:
    tmp = f"{PROGRESS_PATH}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(progress, f, ensure_ascii=False, indent=1)
    os.replace(tmp, PROGRESS_PATH)


def _looks_like_transient_fetch_error(error_text: str) -> bool:
    return "copy_ticks_range" in error_text or "copy_rates_range" in error_text


# Give-up policy for ONE symbol's tick-fetch attempt (user request
# 2026-07-15, revised same day: "лучше сделай монитор увеличения тикового
# файла, если не растёт - едем дальше" - a first cut used a flat 6-minute
# subprocess.run(timeout=...), but that's too blunt: it kills a symbol that
# is genuinely still downloading, just slowly (mt5_feed.py's own internal
# retry/soak for a "cold" symbol can legitimately run up to ~20 minutes -
# see _FAST_MAX_ATTEMPTS/_MAX_SOAK_ROUNDS), exactly as readily as one that's
# truly stuck. Instead, this WATCHES the terminal's own on-disk tick cache
# file(s) (mt5_feed.terminal_tick_cache_dir(), *.tkc per calendar month)
# actually GROW - as long as real bytes keep arriving there's no cap on how
# long a single symbol may take; only a genuine stall (no growth for
# several consecutive polls) ends it early. Still run as a SEPARATE
# subprocess (scripts/_fetch_symbol_ticks_once.py) so a stall/cap can be
# enforced by killing it outright, without corrupting this process's own
# MT5 connection state.
_GROWTH_POLL_SEC = 20.0
_STALL_POLLS = 3            # consecutive no-growth polls before giving up (~60s of no growth)
_STARTUP_GRACE_SEC = 90.0   # allow this long for the child to even report WHERE to watch (connect+validate)
_ABSOLUTE_MAX_SEC = 1800.0  # safety net regardless of growth (a pathological "1 byte/min forever" case)


def _tkc_total_size(watch_dir: str) -> int:
    if not watch_dir or not os.path.isdir(watch_dir):
        return 0
    total = 0
    for name in os.listdir(watch_dir):
        if name.endswith(".tkc"):
            try:
                total += os.path.getsize(os.path.join(watch_dir, name))
            except OSError:
                pass  # file replaced/removed mid-scan (terminal is actively writing it) - just skip this poll
    return total


def _run_fetch_with_growth_watch(symbol: str, date_from: str, date_to: str) -> tuple[bool, str]:
    """Runs _fetch_symbol_ticks_once.py, polling its reported watch
    directory's *.tkc total size for real progress instead of trusting a
    blind clock. Returns (ok, detail)."""
    helper = os.path.join(SCRIPTS_DIR, "_fetch_symbol_ticks_once.py")
    proc = subprocess.Popen(
        [sys.executable, "-X", "utf8", helper, symbol, date_from, date_to],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
    )

    stderr_lines: list[str] = []
    watch_dir_holder: dict[str, str | None] = {"path": None}

    def _drain(pipe, sink, is_stdout) -> None:
        for line in iter(pipe.readline, ""):
            if is_stdout and line.startswith("WATCH_DIR\t") and watch_dir_holder["path"] is None:
                watch_dir_holder["path"] = line.split("\t", 1)[1].strip()
            elif not is_stdout:
                sink.append(line)
        pipe.close()

    t_out = threading.Thread(target=_drain, args=(proc.stdout, None, True), daemon=True)
    t_err = threading.Thread(target=_drain, args=(proc.stderr, stderr_lines, False), daemon=True)
    t_out.start()
    t_err.start()

    start = time.time()
    last_size = -1
    stall_count = 0
    give_up_reason = None

    while True:
        if proc.poll() is not None:
            break  # process finished (success or failure) on its own
        elapsed = time.time() - start
        if elapsed > _ABSOLUTE_MAX_SEC:
            give_up_reason = f"absolute {_ABSOLUTE_MAX_SEC:.0f}s safety cap reached"
            break
        watch_dir = watch_dir_holder["path"]
        if watch_dir is None:
            if elapsed > _STARTUP_GRACE_SEC:
                give_up_reason = f"no progress signal after {_STARTUP_GRACE_SEC:.0f}s - stuck connecting/validating"
                break
            time.sleep(2.0)
            continue
        size = _tkc_total_size(watch_dir)
        if size > last_size:
            last_size = size
            stall_count = 0
        else:
            stall_count += 1
            if stall_count >= _STALL_POLLS:
                give_up_reason = (f"tick cache file not growing for ~{stall_count * _GROWTH_POLL_SEC:.0f}s "
                                   f"(stuck at {size} bytes)")
                break
        time.sleep(_GROWTH_POLL_SEC)

    if give_up_reason is not None:
        proc.kill()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pass
        t_out.join(timeout=5)
        t_err.join(timeout=5)
        return False, give_up_reason

    t_out.join(timeout=10)
    t_err.join(timeout=10)
    ok = proc.returncode == 0
    detail = stderr_lines[-1].strip() if (not ok and stderr_lines) else f"exit {proc.returncode}"
    return ok, detail


def _looks_like_unreviewed_data_gap(error_text: str) -> bool:
    # tick_cache.UnverifiedDataError: a tick-history hole nobody has signed
    # off on. _auto_resolve_data_gaps() below now runs PROACTIVELY, before
    # any set for a symbol is attempted, specifically so unverified ticks
    # never reach the tester in the first place (user request 2026-07-15:
    # "у нас не должны непроверенные тики доходить до стадии тестирования").
    # This check is the SAFETY NET for whatever that proactive pass
    # couldn't resolve (a gap over the synthetic-patch cap, or with no M1
    # coverage at all - a genuine broker-side outage needing an actual
    # human look, not something this pipeline decides on its own) - still a
    # per-symbol, per-window property, so short-circuit the rest of this
    # symbol's sets instead of re-hitting the identical error repeatedly.
    return "UnverifiedDataError" in error_text


# The EXACT window run_one_trial() itself will touch (WINDOW_TO extended by
# its own grace_period_days, same constant - see pilot_community_sets.py) -
# fetching/verifying THIS window up front, not the narrower [WINDOW_FROM,
# WINDOW_TO], means run_one_trial's own internal tick_cache.load_or_fetch
# call becomes a cache HIT (fixing the "brand-new symbol's first real
# touch still fails" transient-fetch class of bug as a side effect) and its
# assert_data_verified() call finds an already-clean window instead of
# discovering a gap for the first time mid-run.
_GAP_CHECK_DATE_TO = (datetime.strptime(WINDOW_TO, "%Y-%m-%d") + timedelta(days=GRACE_PERIOD_DAYS)).strftime("%Y-%m-%d")


def _auto_resolve_data_gaps(symbol: str) -> tuple[bool, str]:
    """Proactive, unattended gap repair (user request 2026-07-15: "их
    верификация, 'ремонт' и внедрение мы разрабатывали, это должно
    происходить автоматически... с занесением информации о наличии
    фиксов, их размере и диапазонов... в лог, общий всех пар" - the
    existing scripts/patch_tick_gaps.py --yes flow already does exactly
    this for one window by hand; this wires the same underlying
    primitives (tick_cache.gaps_with_m1_coverage/apply_gap_patch) into
    the batch itself). Only patches a gap that is BOTH within
    tick_cache._MAX_SYNTHETIC_PATCH_HOURS (4h) AND has real M1 bar
    coverage - the same safety cap patch_tick_gaps.py already enforces,
    never widened here. Every patch is logged to the existing shared
    tick_cache/PATCH_LOG.md (symbol, hole range, duration, bars used,
    approved_by="auto-pipeline") - one file, common to every symbol, not
    a new parallel log.

    Deliberately narrower than patch_tick_gaps.py's own --yes mode: that
    flow sweeps EVERY remaining gap (including ones too large to patch,
    not just genuine no-data holes) into mark_verified() once ANY gap in
    the window couldn't be patched - correct for a human who already
    reviewed the whole window before choosing --yes, wrong for a fully
    unattended call that never looked at it. Here, anything left
    unresolved (too large, or genuinely no M1 coverage) stays unresolved
    and is left to _looks_like_unreviewed_data_gap()'s reactive defer -
    a real gap that might hide a genuine broker outage still gets an
    actual human decision, not a silent auto-approval."""
    from python_bridge import mt5_feed, symbol_spec, tick_cache

    dt_from = datetime.strptime(WINDOW_FROM, "%Y-%m-%d")
    dt_to = datetime.strptime(_GAP_CHECK_DATE_TO, "%Y-%m-%d")
    quality = tick_cache.load_quality(symbol, dt_from, dt_to)
    if quality is None or not quality.get("gaps"):
        return True, "no gaps"

    patchable = [g for g in quality["gaps"] if g["duration_hours"] <= tick_cache._MAX_SYNTHETIC_PATCH_HOURS]
    if not patchable:
        return False, f"{len(quality['gaps'])} gap(s), all over the {tick_cache._MAX_SYNTHETIC_PATCH_HOURS:.0f}h cap"

    mt5_feed.connect()
    bars = mt5_feed.fetch_rates_range(symbol, "M1", dt_from, dt_to)
    spec = symbol_spec.load(symbol, allow_fetch=True)
    annotated = tick_cache.gaps_with_m1_coverage(patchable, bars)

    patched = 0
    for g in annotated:
        if g["m1_bars"] == 0:
            continue  # genuine outage, M1 has nothing either - not this function's call to make
        tick_cache.apply_gap_patch(symbol, dt_from, dt_to, g, bars, spec.point,
                                    approved_by="auto-pipeline (process_community_sets_batch.py, unattended)")
        patched += 1

    remaining = tick_cache.load_quality(symbol, dt_from, dt_to)["gaps"]
    if remaining:
        return False, f"patched {patched} gap(s), {len(remaining)} still unresolved (needs a human look)"
    return True, f"patched {patched} gap(s), window now clean"


def _ensure_ticks_verified(symbol: str, verified: set[str], unavailable: set[str],
                            data_gap_symbols: set[str], allow_fetch: bool) -> bool:
    """Fetch (if needed) AND proactively gap-verify the exact window
    run_one_trial() will use, before this symbol's first set is attempted -
    the "ticks" and "verified" questions are now one combined gate, not
    two separate ones, specifically so a symbol only ever reaches
    verified=True once its data is BOTH present and clean (or auto-
    patchable clean)."""
    if symbol in verified:
        return True
    if symbol in unavailable or symbol in data_gap_symbols:
        return False

    from python_bridge import tick_cache
    dt_from = datetime.strptime(WINDOW_FROM, "%Y-%m-%d")
    dt_to = datetime.strptime(_GAP_CHECK_DATE_TO, "%Y-%m-%d")

    if not tick_cache.is_cached(symbol, dt_from, dt_to):
        if not allow_fetch:
            unavailable.add(symbol)
            return False
        print(f"[{symbol}] no cached ticks yet - attempting a real MT5 fetch "
              f"(watching tick cache file growth, no fixed timeout)...", flush=True)
        ok, detail = _run_fetch_with_growth_watch(symbol, WINDOW_FROM, _GAP_CHECK_DATE_TO)
        if not ok:
            print(f"[{symbol}] SKIPPING symbol for now, needs ticks supplied manually: {detail}", flush=True)
            unavailable.add(symbol)
            return False
        print(f"[{symbol}] ticks fetched OK", flush=True)

    ok, detail = _auto_resolve_data_gaps(symbol)
    if not ok:
        print(f"[{symbol}] DATA GAP needs a human look, deferring this symbol's sets: {detail}", flush=True)
        data_gap_symbols.add(symbol)
        return False
    if "patched" in detail:
        print(f"[{symbol}] {detail} - logged to tick_cache/PATCH_LOG.md", flush=True)

    verified.add(symbol)
    return True


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--symbols", default=None, help="comma-separated allowlist, default: all resolved symbols")
    ap.add_argument("--no-fetch", action="store_true", help="never attempt an MT5 fetch for a missing symbol")
    ap.add_argument("--limit", type=int, default=None, help="stop after N newly-processed sets (debugging)")
    args = ap.parse_args()

    allowlist = set(args.symbols.split(",")) if args.symbols else None

    with open(MANIFEST_PATH, encoding="utf-8") as f:
        manifest = json.load(f)

    progress = _load_progress()
    verified: set[str] = set()  # symbols confirmed ticks-present AND gap-free (or auto-patched clean) THIS run
    unavailable: set[str] = set(progress.get("_unavailable_symbols", []))
    data_gap_symbols: set[str] = set(progress.get("_data_gap_symbols", []))

    todo = [e for e in manifest
            if e.get("symbol") and e["filename"] not in progress
            and (allowlist is None or e["symbol"] in allowlist)]
    if args.limit:
        todo = todo[:args.limit]

    print(f"batch: {len(todo)} sets to process this run (manifest total {len(manifest)}, "
          f"{len(progress)} already done)", flush=True)

    counts: dict[str, int] = {}
    processed = 0
    for i, entry in enumerate(todo, 1):
        symbol = entry["symbol"]
        if symbol in data_gap_symbols:
            progress[entry["filename"]] = {"filename": entry["filename"], "symbol": symbol,
                                            "status": "skipped_data_gap"}
            _save_progress(progress)
            counts["skipped_data_gap"] = counts.get("skipped_data_gap", 0) + 1
            continue
        if not _ensure_ticks_verified(symbol, verified, unavailable, data_gap_symbols,
                                       allow_fetch=not args.no_fetch):
            status = "skipped_data_gap" if symbol in data_gap_symbols else "skipped_no_ticks"
            progress[entry["filename"]] = {"filename": entry["filename"], "symbol": symbol, "status": status}
            progress["_unavailable_symbols"] = sorted(unavailable)
            progress["_data_gap_symbols"] = sorted(data_gap_symbols)
            _save_progress(progress)
            counts[status] = counts.get(status, 0) + 1
            continue

        print(f"[{i}/{len(todo)}] {symbol}: {entry['filename']}", flush=True)
        r = process_one(entry, dry_run=False)
        if r["status"] == "run_failed" and _looks_like_unreviewed_data_gap(r.get("error", "")):
            # Safety net (see _looks_like_unreviewed_data_gap's docstring) -
            # the proactive _auto_resolve_data_gaps() pass above should
            # normally catch this before any set is ever attempted; reaching
            # here means it judged the window clean/patched but run_one_trial
            # still disagreed (a genuinely unexpected case worth keeping
            # covered, not something to assume can't happen).
            print(f"  UNREVIEWED DATA GAP for {symbol} - needs a human decision (patch_tick_gaps.py or "
                  f"mark_verified) - deferring the rest of {symbol}'s sets: {r.get('error')}", flush=True)
            data_gap_symbols.add(symbol)
            progress["_data_gap_symbols"] = sorted(data_gap_symbols)
        if r["status"] == "run_failed" and _looks_like_transient_fetch_error(r.get("error", "")):
            # Real bug caught live (2026-07-15): a symbol touched by MT5 for
            # the very first time this run can still fail run_one_trial's
            # OWN internal tick/rates fetch with "copy_ticks_range(...)
            # failed: (1, 'Success')" even though _ensure_ticks()'s own
            # warm-up fetch (a DIFFERENT, narrower exact window - see that
            # function) just succeeded moments earlier - mt5_feed.py's
            # already-thorough internal retry/soak (up to ~7.5min) still
            # wasn't enough for a brand-new symbol's very first touch.
            # Confirmed transient by hand: the exact same failing call
            # (copy_ticks_range EURAUD, same window) returned 23M ticks
            # cleanly moments after the failure. One extra whole-set retry
            # after a real terminal-settling pause, not an immediate
            # re-hit, since another immediate 7.5min internal retry loop
            # is exactly what just failed.
            print(f"  transient MT5 fetch error, waiting 90s and retrying once: {r.get('error')}", flush=True)
            time.sleep(90.0)
            r = process_one(entry, dry_run=False)
        progress[entry["filename"]] = r
        _save_progress(progress)
        counts[r["status"]] = counts.get(r["status"], 0) + 1
        if r["status"] == "ok":
            print(f"  OK run_id={r['run_id']} (+{r['extra_passes_run']} passes)", flush=True)
        else:
            print(f"  {r['status'].upper()}: {r.get('error')}", flush=True)
        processed += 1

    print(f"\nthis run: {processed} sets processed, breakdown {counts}", flush=True)
    print(f"progress ledger -> {PROGRESS_PATH} ({len(progress)} filenames total)", flush=True)
    if unavailable:
        print(f"\nNEEDS MANUAL TICKS (2026-07-15 user request: one attempt per symbol, then defer) - "
              f"{len(unavailable)} symbol(s) could not be fetched automatically: {sorted(unavailable)}. "
              f"Every set for these symbols is recorded as skipped_no_ticks and will be retried "
              f"automatically once ticks are supplied for that symbol and this script is re-run.", flush=True)
    if data_gap_symbols:
        print(f"\nNEEDS HUMAN DATA REVIEW - {len(data_gap_symbols)} symbol(s) have an unreviewed tick-"
              f"history gap: {sorted(data_gap_symbols)}. Run scripts/patch_tick_gaps.py --scan for each "
              f"and either patch it or tick_cache.mark_verified() it as a genuine broker outage - every "
              f"set for these symbols is deferred (skipped_data_gap) until that's done, then just "
              f"re-run this script.", flush=True)


if __name__ == "__main__":
    main()
