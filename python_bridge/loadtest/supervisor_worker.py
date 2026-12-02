"""Runs ONE supervisor-config trial (both sides, real tick history, driven
by the actual time-varying ADX/vol_ratio regime schedule) in its own
process - the parallel-dispatch counterpart to validate_supervisor_engine.py's
one-off comparison script, built for optimize_supervisor_config_fast.py's
optuna-driven search.

Ticks AND the H1 bars the regime schedule is built from are both served from
tick_cache.py (fetch once from MT5, read from local parquet after that) - the
schedule itself still has to be REBUILT per trial (ADX thresholds are part of
what's being searched), but that's pure computation, no MT5 I/O.

Usage:
    python -m python_bridge.loadtest.supervisor_worker <config.json> <symbol> <date_from> <date_to>

config.json: any subset of SupervisorConfig's fields (unknown keys ignored),
written to a scratch file by the caller rather than passed as a raw argv
string to avoid shell-quoting a JSON blob.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import sys
import time
from datetime import datetime, timedelta

import psutil


_COST_STATS_PAYLOAD_ONLY = ("1", "true", "yes", "on")


def emit_cost_stats(payload: dict, symbol: str, date_from, date_to) -> str | None:
    """What this run actually CHARGED, when NEVOD_COST_STATS asks for it.

    Diagnostic only: the point is subtracting these against MT5's own costs
    (recoverable from the agent log as gross-from-fills minus the reported
    net) - see engine/costs.py.

    T-020, and the correction that came with it: the instrument was never
    broken. It WORKED and still answered nobody, because it answered into
    the run payload while whoever wanted the numbers went looking for a
    FILE. An instrument reporting where nobody reads is the same failure as
    no instrument.

    So the variable takes a path as well. "1" keeps the old payload-only
    behaviour bit for bit - campaigns set it that way, and a surprise file
    per trial would be litter at best. A path (or a directory) ALSO writes
    the numbers there. A failed write says so on stderr: an empty place
    where a file was expected is exactly what started this task.

    Returns the path written, or None.
    """
    want = os.environ.get("NEVOD_COST_STATS")
    if not want:
        return None
    from python_bridge.engine.costs import cost_stats_snapshot
    payload["cost_stats"] = cost_stats_snapshot()
    if want in _COST_STATS_PAYLOAD_ONLY:
        return None
    try:
        dst = os.path.abspath(want)
        if os.path.isdir(dst):
            dst = os.path.join(dst, "cost_stats.json")
        os.makedirs(os.path.dirname(dst) or ".", exist_ok=True)
        with open(dst, "w", encoding="utf-8") as f:
            json.dump({"symbol": symbol,
                       "period": [str(date_from)[:10], str(date_to)[:10]],
                       "cost_stats": payload["cost_stats"]},
                      f, ensure_ascii=False, indent=1, default=str)
        print(f"[cost-stats] -> {dst}", file=sys.stderr, flush=True)
        return dst
    except OSError as e:
        print(f"[cost-stats] НЕ ЗАПИСАН в {want!r}: {e}",
              file=sys.stderr, flush=True)
        return None


def private_memory_mb() -> float:
    """ПРИВАТНАЯ память процесса сейчас, МБ - то, чем реально дорожает ЕЩЁ ОДИН воркер.

    ЗАЧЕМ ОТДЕЛЬНО ОТ ПИКА (13.09.2026, T-281). Пул считает, сколько заданий влезет, и
    для этого ему нужна цена ДОПОЛНИТЕЛЬНОГО воркера. peak_memory_mb - это RSS, в котором
    ОБЩИЕ страницы посчитаны целиком: после T-281 лента лежит одна на машине, но в пик
    каждого воркера входит как своя. Замер 13.09 на живой ферме: приватных 1 597 МБ при
    пике RSS 6 431, и пул резервировал 116.8 ГБ там, где машина занимала 36 - то есть
    ферма простаивала при 12% процессора, потому что УЧЁТ говорил "полна".

    ЧЕСТНО О ТОЧНОСТИ: это ТОЧЕЧНЫЙ ЗАМЕР на момент отчёта, а не пик за прогон - ядро
    не ведёт high-water по приватной доле. Он занижает середину прогона, и это принято
    сознательно: хвостовой риск несут СОБЫТИЙНЫЕ защиты (кап cgroup на воркера, кил с
    немедленной эскалацией цены, живой пол по доступной памяти), а не среднее. Ноль
    означает "не смог измерить" - вызывающий обязан отличать его от честного нуля.
    """
    try:
        with open("/proc/self/smaps_rollup", encoding="utf-8") as f:
            for line in f:
                if line.startswith("Pss_Anon:"):
                    return round(float(line.split()[1]) / 1024.0, 1)
    except (OSError, ValueError, IndexError):
        pass
    try:                                    # Windows: приватного PSS нет, берём private
        import psutil
        mi = psutil.Process().memory_info()
        for attr in ("private", "uss"):
            v = getattr(mi, attr, None)
            if v:
                return round(float(v) / (1024 * 1024), 1)
    except Exception:                                          # noqa: BLE001
        pass
    return 0.0


def peak_memory_bytes(mem) -> int:
    """High-water memory of THIS process, in bytes, on either platform.

    `peak_wset` exists only on Windows. The old `getattr(mem, "peak_wset",
    None) or mem.rss` therefore stamped a LINUX FINAL rss - taken after the
    engine had freed its frames - into a field named "peak", and the farm's
    admission feedback calibrated its gate on it. ru_maxrss is the kernel's
    own high-water mark (kilobytes on Linux) and is what the field claims to
    be. Windows keeps peak_wset, so no farm-vs-laptop number moves except the
    one that was wrong. T-283; the lesson itself is three days older than the
    fix (docs/INFRA_LESSONS.md, 09.09) and had no executor in code until now.
    """
    peak = getattr(mem, "peak_wset", None)
    if peak:
        return int(peak)
    try:
        import resource
        maxrss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    except (ImportError, AttributeError, OSError):
        maxrss = 0
    # ru_maxrss is KILOBYTES on Linux and BYTES on macOS; a value below the
    # live rss can only mean the kilobyte reading is being read as bytes.
    peak = int(maxrss) * 1024 if maxrss else 0
    return max(peak, int(getattr(mem, "rss", 0) or 0))


def run_one_trial(cfg_dict: dict, symbol: str, date_from: datetime, date_to: datetime,
                   reference_deposit: float = 10000.0, grace_period_days: int = 21,
                   direction: str = "both", check_stop_out: bool = False,
                   account_leverage: int = 500, stop_out_level_percent: float = 50.0,
                   enable_costs: bool = False, truncate_at_stop_out: bool = False,
                   use_ledger_sweep: bool = False,
                   enable_swap: bool = False, enable_commission: bool = False,
                   delay_min_ms: int = 50, delay_max_ms: int = 200,
                   resume_from_checkpoints: dict[str, str] | None = None,
                   save_checkpoint_paths: dict[str, str] | None = None,
                   initial_state_path: str | None = None,
                   export_final_state_path: str | None = None,
                   enable_free_margin_check: bool = False,
                   static_mode: bool = False,
                   use_interleaved: bool = False,
                   require_cache: bool = False, cache_dir: str | None = None,
                   conversion_mode: str = "static") -> dict:
    """direction: "both" (default - buy+sell combined, one basket per side,
    cycles merged for reporting), "buy" (long side only), or "sell" (short
    side only) - task #36's single-direction-vs-bidirectional comparison.
    Only the requested side(s) actually get simulated (not simulated-then-
    discarded), so a single-direction trial costs roughly half of a "both"
    trial, not the same.

    date_from/date_to: the window CYCLES ARE JUDGED over - final_stop_trading
    (which only gates NEW first orders, never level-adds or TP closes - see
    logic_handler.mqh) is set exactly here. grace_period_days: extra tick/bar
    history fetched PAST date_to purely so a grid still open at date_to gets
    to play out naturally (close on TP, keep adding levels) instead of being
    judged mid-cycle on unrealized floating loss alone - mirrors
    optimize_supervisor_config.py's own grace_period_days handling against
    real MT5, same reasoning.

    check_stop_out (default False - this project's normal testing mode
    deliberately runs UNCONSTRAINED, to measure the grid's true deposit
    requirement, per the 2026-07-06 testing-methodology decision): when
    True, additionally runs engine/stop_out.py's post-hoc detection against
    reference_deposit/account_leverage/stop_out_level_percent (this
    account's real broker values, confirmed via account_info(): margin_mode
    RETAIL_HEDGING so buy/sell margin combines additively, margin_so_so=50%)
    and reports whether/when/how badly a real broker would have force-
    liquidated this config on that deposit - a REALISTIC single-account
    outcome check, layered on top of (not replacing) the unconstrained run's
    own cycles/metrics.

    enable_costs (default False - preserves every prior run's numbers
    exactly unless opted in): wires in swap/commission per engine/costs.py's
    BrokerR-ECN EURUSD spec values, previously a confirmed gap (a
    commission_and_swap_total parameter existed but nothing ever passed it
    a nonzero value).

    truncate_at_stop_out (default False, requires check_stop_out=True to
    have any effect): when a breach IS detected, metrics/sub_periods get
    recomputed on cycles TRUNCATED at the breach (see
    engine/stop_out.py's truncate_cycles_at_breach - cycles opening after
    the breach are dropped, any cycle straddling it is force-closed at the
    real floating PnL at that moment) instead of the raw unconstrained
    cycle list. Found necessary 2026-07-06: without this, aggregate
    metrics kept counting cycles/profit from AFTER a detected breach, as
    if the destroyed account kept trading normally - the same
    "unconstrained forever" gap that made a 'stock' (no-ADX-schedule)
    comparison still show the Python side profiting ($12,642) while the
    real MT5 stock pass on identical base parameters lost $9,888.

    use_ledger_sweep (default False - matches real MT5, confirmed no such
    mechanism exists natively): forwarded to stop_out_outcome() - in
    piggy-bank mode, profit already swept out before a breach is NOT
    destroyed by it, only the active trading balance is. The "outcome"
    field in the result always reports this distinction regardless of
    truncate_at_stop_out, since it's cheap to compute and answers "how
    much would actually survive" even if the caller doesn't want cycles/
    metrics truncated.

    enable_swap/enable_commission/delay_min_ms/delay_max_ms (added
    2026-07-07, the parity audit's "control comparison recipe" - see
    ENGINE_PARITY.md): the real MT5 tester always charges swap AND
    commission (0.001% of notional per deal - proven 2026-07-08 by solving
    three independent real no-loss TP values, correcting the earlier
    "apparently does NOT charge commission" note), and has no execution
    delay - so a tester-comparable run wants enable_swap=True,
    enable_commission=True, delay 0/0, while the campaign default
    (delay 50-200ms, no costs) is a deliberately conservative live-trading
    model, not a tester replica. enable_costs=True keeps its original
    meaning (swap AND commission together).

    resume_from_checkpoints/save_checkpoint_paths (2026-07-13, user idea -
    "чекпоинты по карточкам", continuity across a card's window boundary
    instead of restarting flat every extension - see
    python_bridge/engine/checkpoint.py and tests/test_engine_state_
    resume_probe.py for the proof this transplant is bit-exact):
    {side_name: path} dicts, side_name matching this call's own "long"/
    "short" - NOT wired together automatically, the caller decides which
    sides need a checkpoint. resume_from_checkpoints loads a PRIOR run's
    saved state onto each side's freshly constructed engine BEFORE
    running (so `ticks`/`date_from` here should be the CONTINUATION
    period's own ticks, starting right where the checkpoint left off -
    this does NOT re-run or re-validate the earlier period at all).
    save_checkpoint_paths saves each side's engine state AFTER `run()`
    finishes - meaningful as "state as of date_to" only when this call's
    OWN date_to is the checkpoint boundary (i.e. call with
    grace_period_days=0 to save a checkpoint - a checkpoint saved from a
    grace-extended run would capture state as of fetch_date_to, past
    the judged window, which is a different thing and not what a later
    extension should resume from).

    initial_state_path / export_final_state_path (T-221 п.1, 07.09.2026 -
    CARRY-OVER between walk-forward folds): the same continuity the
    checkpoint pair above provides, but as a PORTABLE JSON basket state
    (engine/basket_state.py) instead of a pickled engine - one file for BOTH
    sides, readable, printable in a report, and buildable from a broker book.
    A walk-forward passes fold N's export as fold N+1's initial state so the
    later fold inherits the open baskets instead of starting flat (which is
    the main structural difference between a walk-forward and a live account
    for a grid bot). Same boundary discipline as a checkpoint:
    export_final_state_path is only a valid resume boundary when this call's
    OWN date_to is the boundary, i.e. grace_period_days=0 - a warning says so
    otherwise. Unlike checkpoints, the interleaved driver honours these
    (run_interleaved_fast(resume=True)), so a carry-over chain keeps the
    account-level guards.

    enable_free_margin_check (default False, preserves every existing
    caller's behavior exactly - 2026-07-16, closing the "free-margin gate
    only lives in run_interleaved" gap the sequential/fast path had):
    wires engine._free_margin_fn to
    tick_core.make_single_side_free_margin(reference_deposit) for each
    side - the EA's free_check refusal (see ENGINE_PARITY.md §3/8.1,
    tick_core.py's _margin_gate_allows docstring for the XAUUSD knee-13
    divergence this closes), a documented per-side approximation (no
    cross-side hedging discount - a single-side run has no other side to
    hedge against). Uses THIS call's own reference_deposit, so an
    "infinite balance" pass (catalog/standard_format.py's M1 completion,
    deposit >= INFINITE_BALANCE_THRESHOLD) naturally almost never trips
    the gate by construction - no special-casing needed.

    static_mode (task #62/#96 follow-up, 2026-07-18 - see ENGINE_PARITY.md's
    static-vs-adaptive principle): when True, build_schedule_rows()/
    policy.build_overrides() are never called - engines use
    SupervisorConfig.static_engine_settings() (the config's own
    *_base_pips_{side}/*_base_{side} fields directly, no vol_ratio
    rescaling, no ADX kill-switch) with no schedule attached at all. This is
    DIFFERENT from what "base" means elsewhere in this function (the EA's
    native .set INPUT DEFAULTS, e.g. GridStep=16 - see the comment at this
    function's schedule-construction site) - static_mode's whole point is a
    leg whose grid_step/take_proffit/etc. ARE the config's own chosen
    values, exactly as a hand-crafted .set with those numbers would specify
    them, not the EA's shipped defaults. Requires cfg.use_adx_gate=False and
    cfg.use_probe=False (raises ValueError otherwise, same as
    basket_builder.build_legs_from_configs' identical guard).

    use_interleaved (--interleaved): both sides on ONE account through the
    fast interleaved driver, the only one here that evaluates the account
    guards - when its contract holds (direction both, delay 0/0, no pickled
    checkpoint; interleaved_contract_breaks). Otherwise the per-side driver
    runs, and since T-477 (28.09.2026) a config carrying a lever that driver
    does not execute - an armed guard, close_basket_at_age_hours - raises
    ValueError like an invalid config (per_side_ignored_levers) instead of
    coming back as a run without the rule."""
    import sys
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

    import numpy as np
    import pandas as pd

    # mt5_feed is imported LAZILY inside the require_cache=False branch only:
    # it does `import MetaTrader5` at module top, which does not exist on the
    # remote Linux box - so the unified run_one_trial must never import it on the
    # cache-only path (that is the whole reason remote_worker was a separate copy).
    from python_bridge import mt_quirks, tick_cache
    from python_bridge.addon_grids import resolve_filter_bars
    from python_bridge.config import SupervisorConfig
    from python_bridge.engine.costs import CommissionSettings, SwapSettings, cross_currency_contract_rate_at
    from python_bridge.engine.curves import curve_arrays
    from python_bridge.engine.fills import ExecutionDelayModel
    from python_bridge.engine.orders import cycle_to_dict
    from python_bridge.engine.schedule import SettingsSchedule
    from python_bridge.engine.equity import equity_metrics_streaming
    from python_bridge.engine import riskoff as _riskoff
    from python_bridge.engine.stop_out import (
        detect_stop_out_streaming, side_floating_at, stop_out_outcome, truncate_cycles_at_breach,
    )
    from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine
    from python_bridge.precompute_backtest_overrides import _TF_MINUTES, build_schedule_rows
    from python_bridge import report

    t_start = time.perf_counter()

    field_names = {f.name for f in dataclasses.fields(SupervisorConfig)}
    cfg = SupervisorConfig(symbol=symbol, **{k: v for k, v in cfg_dict.items() if k in field_names})
    # cfg.validate() (task #105 field audit, 2026-07-19): was ONLY ever
    # called by the optimizer (optuna trial pruning), never here - a
    # malformed .set value (e.g. an out-of-range IntraDayStopTrade9
    # StartHour like 25.88, silently truncated to 25 by set_converter's
    # int(float(...)) coercion with no bounds check of its own) would sail
    # straight through run_one_trial and produce silently wrong window
    # behavior instead of failing loudly, unlike the real EA's own
    # defines_validate()/OnInit refusal this method is designed to mirror
    # (see its own docstring). Fail loudly here too, matching the
    # use_adx_gate/use_probe check immediately below.
    problems = cfg.validate()
    if problems:
        raise ValueError(f"run_one_trial: invalid SupervisorConfig - {'; '.join(problems)}")
    if static_mode and (cfg.use_adx_gate or cfg.use_probe):
        raise ValueError(
            "run_one_trial: static_mode=True requires use_adx_gate=False and use_probe=False - "
            "both are Nevod-only mechanisms with no real .set counterpart, same as the vol_ratio "
            "rescaling static_mode exists to avoid; silently overriding them here would defeat "
            "the point of this mode"
        )

    # require_cache/cache_dir (2026-08-01 unification): the ONLY environment
    # difference vs the remote (no-MT5) worker - require_cache=True makes every
    # load raise CacheMiss instead of fetching, cache_dir points at a non-default
    # tick_cache. Defaults (False/None) reproduce the local MT5 path byte-for-bit.
    kwargs = {"cache_dir": cache_dir} if cache_dir else {}

    fetch_date_to = date_to + timedelta(days=grace_period_days) if grace_period_days > 0 else date_to
    # MIDNIGHT-ROLLOVER FIX (2026-07-28, WORKER_AUTONOMY §5): the grace tail
    # is best-effort by definition - cap it at the newest cached window's
    # end (for the symbol AND its conversion pair) instead of letting
    # _clamp_future chase the wall-clock day past the cache edge: at 00:00
    # every trial of the ladder campaign died on CacheMiss for ticks and H1
    # bars, locally and on FARMNODE. Never clamps below date_to itself - a
    # genuinely short cache still fails loud.
    if grace_period_days > 0:
        _edge = tick_cache.cache_edge(symbol, date_from, **kwargs)
        if _edge is not None and date_to <= _edge < fetch_date_to:
            fetch_date_to = _edge

    # SymbolSpec (task #19): the broker's own instrument parameters -
    # contract/P&L unit, swap rates, commission - instead of the
    # historical BrokerR-EURUSD hardcodes. For EURUSD every value below
    # is bit-identical to those hardcodes by construction (see
    # symbol_spec._EURUSD_FALLBACK), so pre-spec results stay reproducible.
    # Loaded early (moved 2026-07-18, task #106) so conv_rule below is known
    # BEFORE the mt5_feed connection opens - a cross-currency symbol's
    # conversion-pair ticks need to be fetched under that same connection.
    from python_bridge import symbol_spec
    spec = symbol_spec.load(symbol)

    # CROSS-CURRENCY STALENESS FIX (task #106, 2026-07-18 - see CORE_LOG.md):
    # spec.usd_per_unit_per_lot prices a cross-currency symbol (profit
    # currency != USD, e.g. USDCAD/GBPJPY/AUDNZD) at whatever the conversion
    # rate was WHEN THE SPEC CACHE WAS LAST FETCHED - unrelated to the
    # window under test, confirmed years-stale in practice (USDCAD's cached
    # spec was fetched 2026-07-10, applied uniformly to a January 2025
    # backtest). conv_rule is None for USD-profit symbols (unaffected,
    # exact same contract_size as before); otherwise the conversion pair's
    # own historical ticks for THIS window are fetched below and used to
    # price both the engine's contract_size (at the window's own start) and
    # every rollover's swap (via _swap_rate_at) - see engine/costs.py's
    # cross_currency_contract_rate_at() docstring for the full rationale and
    # why this mirrors (rather than reuses) engine/portfolio.py's own
    # already-fixed, out-of-scope _make_swap_rate_at().
    from python_bridge.basket_builder import conversion_rule_for_currency
    conv_rule = conversion_rule_for_currency(spec.currency_profit)
    # second half of the midnight-rollover clamp above: the CONVERSION
    # pair's cache edge may be older than the traded symbol's - the grace
    # tail shrinks to the shorter of the two (both feeds ride fetch_date_to)
    if grace_period_days > 0 and conv_rule is not None:
        _cedge = tick_cache.cache_edge(conv_rule[0], date_from, **kwargs)
        if _cedge is not None and date_to <= _cedge < fetch_date_to:
            fetch_date_to = _cedge

    lookback_bars = 400
    # SCHEDULE ANCHOR (task #63, 2026-07-17): a resumed run must rebuild
    # its schedule rows over the SAME bar history the original run used -
    # ADX/vol_ratio row content is recursively-smoothed and therefore
    # warmup-dependent, so bars fetched from THIS period's own lookback
    # produce different row values at the same timestamps and the
    # continuation silently trades a different schedule than the
    # continuous run would (the real-tick end-to-end gate failed exactly
    # here on its first run: 185 split trades vs 150 continuous; the
    # checkpoint transplant itself was never the problem). The original
    # date_from rides in the checkpoint's meta (format v2) and is
    # propagated across chained extensions.
    schedule_anchor = date_from
    initial_state = None
    if initial_state_path:
        from python_bridge.engine.basket_state import read_state
        initial_state = read_state(initial_state_path)
        # SAME anchor discipline as a checkpoint, and for the same reason:
        # ADX/vol_ratio rows are recursively smoothed, so a continuation that
        # rebuilds them from its own lookback trades a different schedule
        # than the continuous run (the 185-vs-150-trades failure, 2026-07-17).
        anchor_iso = (initial_state.get("meta") or {}).get("schedule_date_from")
        if anchor_iso:
            schedule_anchor = datetime.fromisoformat(anchor_iso)
        else:
            print("[carry-over] WARNING: the initial state carries no "
                  "schedule_date_from - schedule rows will be rebuilt from THIS "
                  "period's own lookback and may diverge from a continuous run",
                  file=sys.stderr)
    if resume_from_checkpoints:
        from python_bridge.engine.checkpoint import read_checkpoint_meta
        for ckpt_path in resume_from_checkpoints.values():
            meta = read_checkpoint_meta(ckpt_path)
            anchor_iso = meta.get("schedule_date_from")
            if anchor_iso:
                schedule_anchor = datetime.fromisoformat(anchor_iso)
                break
        else:
            # a v1 checkpoint (no meta) can't tell us its original anchor -
            # say so rather than silently reproducing the warmup divergence
            print("[checkpoint] WARNING: resuming from a v1 checkpoint with no schedule "
                  "anchor meta - schedule rows will be rebuilt from THIS period's own "
                  "lookback and may diverge from the original run's (see engine/checkpoint.py)",
                  file=sys.stderr)

    lookback_start = schedule_anchor - timedelta(minutes=_TF_MINUTES[cfg.timeframe] * lookback_bars)

    # symbol_pip_size is a trivial MT5 metadata call (not the contended
    # resource - real tick/bar HISTORY fetches are, see tick_cache.py's
    # docstring) - kept under the SAME connection as the two cache calls
    # below, since either of those may need to fetch on a cache miss and
    # tick_cache.py expects the caller to already be connected when that
    # happens.
    if require_cache:
        # remote / no-MT5 path (unified from remote_worker): every load is
        # cache-only - a miss raises tick_cache.CacheMiss loudly, never a live
        # fetch. pip_size comes from the synced cache, not an MT5 metadata call.
        pip_size = tick_cache.load_pip_size(symbol, **kwargs)
        ticks = tick_cache.load_or_fetch_mmap(symbol, date_from, fetch_date_to,
                                              require_cache=True, **kwargs)
        bars = tick_cache.load_or_fetch_rates(symbol, cfg.timeframe, lookback_start,
                                              fetch_date_to, require_cache=True, **kwargs)
        conv_ticks = (tick_cache.load_or_fetch_mmap(conv_rule[0], date_from, fetch_date_to,
                                                    require_cache=True, **kwargs)
                      if conv_rule is not None else None)
    else:
        from python_bridge import mt5_feed  # Windows/MT5 path only (see the lazy-import note above)
        mt5_feed.connect()
        try:
            pip_size = mt5_feed.symbol_pip_size(symbol)
            tick_cache.save_pip_size(symbol, pip_size)  # so it can be synced to a remote/Linux worker - see python_bridge/remote/
            # mmap-backed zero-copy tick arrays (speed step 3): one physical
            # copy of the window shared by every worker via the OS page cache
            ticks = tick_cache.load_or_fetch_mmap(symbol, date_from, fetch_date_to)
            bars = tick_cache.load_or_fetch_rates(symbol, cfg.timeframe, lookback_start, fetch_date_to)
            # task #106: the conversion pair's OWN historical ticks for this
            # same window - fetched under this same connection (cache-miss-safe
            # exactly like ticks/bars above), so a cross-currency symbol's
            # profit/swap prices from THIS window's real rate, not spec.json's
            # fetch-time snapshot. Same window as `ticks` (not the judged
            # date_from/date_to alone) since swap_rate_at below may be queried
            # for rollovers up to fetch_date_to (grace-period-extended cycles).
            conv_ticks = (tick_cache.load_or_fetch_mmap(conv_rule[0], date_from, fetch_date_to)
                          if conv_rule is not None else None)
        finally:
            mt5_feed.shutdown()

    warnings = tick_cache.assert_data_verified(symbol, date_from, fetch_date_to, **kwargs)
    # Gate the CONVERSION pair too (2026-07-25, core #108 UPDATE 46): the
    # traded symbol's own history can be pristine while the profit-currency
    # conversion feed has a month-scale hole - exactly the USDJPY case that
    # marked CHFJPY's whole JPY block optimistic. A stale conversion rate
    # silently distorts every profit/swap/guard mark on a cross pair, so the
    # feed that prices those must clear the same integrity bar as the ticks
    # being priced.
    conv_warnings = None
    if conv_rule is not None:
        conv_warnings = tick_cache.assert_data_verified(conv_rule[0], date_from, fetch_date_to, **kwargs)
    tick_cache_sha256 = tick_cache.window_checksum(symbol, date_from, fetch_date_to, **kwargs)

    t_fetched = time.perf_counter()

    rows = None if static_mode else build_schedule_rows(cfg, bars, pip_size)

    # Base = the config's OWN base fields, on BOTH sides of a comparison
    # (T-041, 2026-08-15). This is the value traded whenever no schedule row
    # is in effect: the run's first tick (bridge_replay::process() runs from
    # post_tick_handler, after the tick's trading logic), and any stretch
    # where bridge_replay's cursor has only landed on partial kill-switch
    # rows - it applies ONLY the row it lands on, never the rows it jumped
    # over, and a trending row omits all five (2026-07-08, 3c0fb03d first
    # cycle: r=2 levels on the fallback vs p=10 on chained config-base
    # settings - that is what made the cursor model necessary in the first
    # place).
    #
    # This comment used to say the opposite: base was EngineSettings' own
    # 16/14/1.4, on the theory that an un-emitted [TesterInputs] key leaves
    # the EA's SHIPPED defaults in the tester, so python should mimic them.
    # The theory was measured and is false - the panel keeps THE PREVIOUS
    # PASS's values, and the XAUUSD storm-window pass of 2026-08-14 ran a
    # 144/237-step gold config on EURUSD leftovers (GridStep=22, TP=21/22,
    # Mult=1.50/1.43, MultStop=0, MaxLotCoef=0.00). It was also already
    # self-inconsistent: UPDATE 34 had moved mult_stop/max_lot to the
    # config's values while the other three stayed at EA defaults, so the
    # fallback matched neither engine. config.per_side_tester_inputs() now
    # SENDS all five, so the EA's OnInit value IS this number and the two
    # engines fall back together instead of to two different accidents.
    # lots/max_open_orders are NOT hardcoded here (2026-07-11): they're real
    # per-side tunable fields, supplied via per_side_engine_overrides (called
    # inside cfg.base_engine_settings() below) like every other static field.
    #
    # 2026-07-11 expansion: base is now PER SIDE (per_side_engine_overrides
    # covers every static field - the original 6 ladder fields plus lots/
    # max_open_orders/currency_for_min_lot/tp_type/grid+TP+lot tier geometry/
    # gap-doubling params) plus the new GLOBAL static fields (candle filter,
    # gap_control, vol_candle, intraday windows, close-all-daily -
    # cfg.global_static_overrides(), identical on both sides, matching the
    # real EA's one-shared-value-per-bot design for these). AccountGuards
    # (also new) are NOT wired in here - they need cross-side COMBINED
    # floating P&L, which only the interleaved driver below evaluates
    # (use_il); each side's own engine.run() cannot. This comment used to
    # call that "a real, disclosed limitation, not a silent gap" - it was
    # disclosed nowhere a RUN could see it, and a guarded config came back
    # as a copy of its unguarded control (T-477, 28.09.2026). The per-side
    # path now REFUSES a config with an armed guard (per_side_ignored_levers
    # below) instead of running it without. Guards are still validated
    # (SupervisorConfig.validate()) and emitted to real MT5 passes, where
    # the EA enforces them natively. (run_portfolio()'s basket driver -
    # basket_builder.py, ROADMAP.md B1 - DOES wire cfg.account_guards() in,
    # since it runs both sides on one shared account.)
    # OpenFirstOrderTF (task #105, 2026-07-19): was hardcoded to M1
    # regardless of the .set's own declared timeframe (cfg.candle_filter_
    # tf_minutes, defaults to 1 = M1 for any caller that doesn't populate
    # it from a real .set, so this stays byte-identical unless a .set
    # genuinely declares a non-M1 OpenFirstOrderTF).
    # SOURCE (core #108, 2026-07-22): MT5's OWN M1 series, not a rebuild
    # from our tick copy - the EA reads CopyOpen/CopyClose on that series
    # and our ticks are one ulp off on ~2.7% of values, which the EA's
    # integer-points comparison turns into a whole point at a boundary.
    first_order_bars = (resolve_filter_bars(symbol, cfg.candle_filter_tf_minutes,
                                            date_from, fetch_date_to, ticks=ticks,
                                            require_cache=require_cache, cache_kwargs=kwargs)
                        if cfg.candles_for_open_first_order != 0 else None)

    # base_engine_settings() (2026-07-12, config.py): pulled out of this
    # function's own local closure so basket_builder.py's run_portfolio()
    # leg construction (ROADMAP.md B1) goes through the SAME assembly
    # instead of a second copy that could silently drift - see that
    # method's docstring. ORIGINAL date_to, not the grace-extended fetch
    # window - final_stop_trading only gates NEW first orders.
    # static_mode (task #62/#96 follow-up, 2026-07-18): static_engine_
    # settings() instead - the config's own chosen values, not the EA's
    # shipped .set input defaults the comment above describes (that
    # distinction only matters for the replay/schedule methodology this
    # mode deliberately bypasses). See ENGINE_PARITY.md's static-vs-adaptive
    # principle.
    _fst = np.datetime64(date_to.isoformat())
    if static_mode:
        base_by_side = {"long": cfg.static_engine_settings("buy", _fst),
                        "short": cfg.static_engine_settings("sell", _fst)}
    else:
        base_by_side = {"long": cfg.base_engine_settings("buy", _fst),
                        "short": cfg.base_engine_settings("sell", _fst)}

    sides = {
        "both": (("long", True), ("short", False)),
        "buy": (("long", True),),
        "sell": (("short", False),),
    }[direction]

    swap_settings = spec.swap_settings() if (enable_costs or enable_swap) else None
    commission_settings = spec.commission_settings() if (enable_costs or enable_commission) else None
    engine_extra = {}
    if symbol != "EURUSD":
        # EURUSD keeps the legacy point_size = pip_size/10 derivation
        # (a broker-reported point can differ from it by 1 ulp, which
        # would shift the determinism gate); other symbols take the
        # spec's own point verbatim.
        engine_extra["point_size"] = spec.point

    # task #106: per-side contract_size + swap_rate_at, built from conv_ticks
    # fetched above. conv_rule is None (the common case - USD-profit
    # symbols) -> unchanged spec.usd_per_unit_per_lot, no swap_rate_at, byte
    # -identical to every run before this fix. See cross_currency_contract_
    # rate_at()'s own docstring (engine/costs.py) for the full rationale.
    contract_size_by_side = {}
    swap_rate_at_by_side = {"long": None, "short": None}
    if conv_rule is not None:
        _, conv_inverse = conv_rule
        for side_name, is_buy in (("long", True), ("short", False)):
            rate_at = cross_currency_contract_rate_at(conv_ticks, conv_inverse, spec.contract_size, is_buy)
            swap_rate_at_by_side[side_name] = rate_at
            # window-start snapshot: the representative-snapshot direction
            # (b) from this fix's design (see CORE_LOG.md task #106) - the
            # engine's contract_size field is static per construction (the
            # fully time-varying alternative, matching portfolio.py's
            # per-tick re-marking, would need much more invasive changes to
            # VectorizedTickGridEngine's interval-jumping search).
            contract_size_by_side[side_name] = rate_at(date_from)
    else:
        contract_size_by_side = {"long": spec.usd_per_unit_per_lot, "short": spec.usd_per_unit_per_lot}

    all_cycles = []
    engines_by_side = {}
    resume_by_side = {}
    # Account-level guards (CloseAllOrders_By*/StopTrade_ByDrawdown*/No1Order/
    # BiteOrder) read the COMBINED cross-side account equity the EA computes
    # in entry_point::tick_handler (account_drawdown_percent off ONE shared
    # balance/equity, both sides on one account, entry_point.mqh:290) - only
    # run_interleaved evaluates that; the per-side engine.run() path below
    # structurally cannot (see the comment above base_by_side).
    # When the caller opts in AND the interleaved contract holds (both sides,
    # delay 0/0, no checkpoints) route through the fast interleaved driver so
    # the guards actually fire. It needs ONE shared GateTimers across both
    # engines (far_pending_dual_run's pattern); shared_gates=None on the
    # non-interleaved path is byte-identical to before (each side makes its
    # own GateTimers when None).
    il_breaks = interleaved_contract_breaks(direction, delay_min_ms, delay_max_ms,
                                            resume_from_checkpoints, save_checkpoint_paths)
    use_il = use_interleaved and not il_breaks
    # T-477 (28.09.2026): a lever the CHOSEN driver does not execute is a
    # refusal, like an invalid config - never a run that comes back looking
    # verified. The per-side driver ignored an armed account guard without a
    # word (a guard of 7000 on GBPUSD returned a copy of its control, floating
    # minimum -11311 and not one fire), and --interleaved fell back to it just
    # as silently when its contract failed. Checked HERE, on the settings the
    # engines are about to be built from, because that is what they run.
    if not use_il:
        ignored = per_side_ignored_levers(cfg, base_by_side, sides)
        if ignored:
            why = []
            if any(x.startswith("guard_") for x in ignored):
                why.append("account guards read the COMBINED cross-side account, "
                           "which only the interleaved driver evaluates")
            if any(x.startswith("close_basket_at_age_hours") for x in ignored):
                why.append("the single-side fast engine never checks a basket's age")
            if use_interleaved:
                how = ("--interleaved was requested, but this call falls back to the "
                       "per-side driver: " + "; ".join(il_breaks) + " - remove that")
            else:
                how = ("run it with --interleaved (use_interleaved=True: direction "
                       "both, delay 0/0, no pickled checkpoint)")
            raise ValueError(
                f"run_one_trial: the per-side driver cannot execute "
                f"{', '.join(ignored)} (T-477) - {'; '.join(why)}. The run would come "
                f"back looking verified while trading without the rule its config "
                f"claims; {how}, or zero the field(s).")
    # CONVERSION MODE (core #108 UPDATE 18, 2026-07-23). "static" keeps the
    # 2026-07-20 hybrid exactly as it was: the combined interleaved account is
    # marked at spec.usd_per_unit_per_lot, i.e. the profit currency converted
    # once at SPEC-FETCH time. That snapshot is the single largest remaining
    # error against the tester - measured on CHFJPY_s1, it is 647.56 of a
    # 756.15 gap (86%), because the spec's USDJPY of 162.27 is nothing like
    # the 149.59 the traded year actually realised. "portfolio" runs the same
    # two engines in NATIVE quote units through run_portfolio's per-tick
    # ConversionFeed instead (ENGINE_PARITY §8.3), which is the path already
    # verified to the cent on GBPJPY (UPDATE 16/17). It costs ~2.4x the
    # runtime, which is why it is opt-in rather than the default.
    use_portfolio_conv = (conversion_mode == "portfolio" and use_il and conv_rule is not None)
    # "fast" (UPDATE 27, per DEAL and per TICK since T-465): the same static
    # interleaved trade path, the money re-valued at the broker's rates - each
    # realized deal at its own (engine._deal_rate_at below), the equity floor
    # and the hourly curves at every tick's. Only on the interleaved path, as
    # before: the separate-sides path never re-valued its cycles.
    fast_conv = (conversion_mode == "fast" and use_il and conv_rule is not None
                 and not use_portfolio_conv)
    shared_gates = None
    il_contract = None
    if use_il:
        from python_bridge.engine.tick_core import GateTimers
        shared_gates = GateTimers()
        # run_interleaved_fast marks the COMBINED account at ONE contract_size
        # (tick_core.py:2273 rejects a per-side mismatch). For a cross-currency
        # symbol the per-side task-#106 snapshots (bid vs ask of the conversion
        # pair) differ, so the interleaved account needs a single value: use
        # spec.usd_per_unit_per_lot - the spec's own static USD-equivalent
        # contract, i.e. ENGINE_PARITY.md §8.1's DOCUMENTED static-conversion
        # approximation. NB the "±3.5%" this comment carried until 2026-08-19
        # was WRONG - see the warning block below and T-011: it was one
        # GBPJPY/Jan-2025 reading, and the error is a function of how far the
        # window sits from the spec's fetch date (up to 20% on 2022 windows).
        # The exact value far_pending_dual_run
        # already feeds run_interleaved_fast. This is the hybrid decision
        # (user 2026-07-20): fast static-conversion guards for MASS runs; the
        # accurate per-tick run_portfolio path (#15/#16) is for final
        # survivor verification, not full-year mass optimization. For a
        # USD-profit symbol this equals contract_size_by_side already, so the
        # value is unchanged there.
        il_contract = (spec.contract_size if use_portfolio_conv
                       else spec.usd_per_unit_per_lot)
        # T-011 (2026-08-19): НАЗВАТЬ приближение в момент, когда оно
        # применяется. Раньше оно было молчаливым, и «±3.5%» жило только в
        # комментарии - а замер показал, что величина зависит от того, как
        # далеко окно от даты снятия спеки: на 2025 худшая пара даёт 11%, на
        # 2022 - 20%, то есть до шести раз больше записанного. Печатается
        # ОДИН раз на воркер и только для кросс-пары; курс из самой спеки,
        # без чтения лент (иначе каждое испытание читало бы parquet).
        if not use_portfolio_conv and spec.currency_profit != "USD":
            implied = spec.contract_size / spec.usd_per_unit_per_lot
            print(f"[conv] {spec.symbol}: СТАТИЧЕСКАЯ конверсия, курс "
                  f"{spec.currency_profit}/USD = {implied:.3f} из спеки от "
                  f"{str(spec.fetched_at)[:10]}. Ошибка денег = "
                  f"курс_окна/{implied:.3f} - 1; измерить: python -X utf8 "
                  f"scripts/t011_cross_conversion_error.py --symbols "
                  f"{spec.symbol} --from {date_from} --to {date_to}. "
                  f"Точный путь: conversion_mode=portfolio (T-011)",
                  file=sys.stderr, flush=True)
    # MT5's SYMBOL_MARGIN_HEDGED, carried as a RATIO of the contract (core
    # #108). It was never passed here at all, so the engine fell back to
    # margin_hedged = contract_size and the combined account was margined as
    # if the two sides did not overlap - the post-hoc stop-out detector then
    # liquidated accounts MT5 never touched. The ratio matters rather than
    # the raw 50000, because contract_size on this path is not the symbol's
    # 100000: for a cross it is spec.usd_per_unit_per_lot (§8.1's static USD
    # equivalent, e.g. 616.26 for CHFJPY). Feeding the raw value against that
    # converted contract would say the overlap costs 80x a full lot.
    _mh_ratio = ((spec.margin_hedged / spec.contract_size)
                 if (getattr(spec, "margin_hedged", 0) and spec.contract_size) else 1.0)

    for side_name, is_buy in sides:
        base = base_by_side[side_name]
        schedule = None if static_mode else SettingsSchedule(base, rows, side=side_name)
        _contract = il_contract if use_il else contract_size_by_side[side_name]
        engine = VectorizedTickGridEngine(
            base, pip_size=pip_size,
            contract_size=_contract,
            margin_hedged=_contract * _mh_ratio,
            is_buy=is_buy,
            delay_model=ExecutionDelayModel(min_ms=delay_min_ms, max_ms=delay_max_ms, seed=1),
            schedule=schedule, account_leverage=account_leverage,
            swap_settings=swap_settings, commission_settings=commission_settings,
            first_order_bars=first_order_bars,
            trade_closed_windows=symbol_spec.trade_closed_windows(spec),
            shared_gates=shared_gates,
            **engine_extra,
        )
        # per-rollover swap pricing (task #60's machinery, already proven in
        # portfolio.py) - harmless to set even when swap_settings is None
        # (order_cost_usd only ever reads swap_rate_at after checking
        # swap_settings is not None first).
        # in portfolio mode the engine works in NATIVE quote units and the
        # ConversionFeed does every USD conversion, so a per-rollover USD
        # swap rate here would convert twice
        engine._swap_rate_at = (None if use_portfolio_conv
                                else swap_rate_at_by_side[side_name])
        if fast_conv:
            # T-465: THIS side's USD contract at any instant (same bid/ask
            # rule and arithmetic as the swap closure) - the engine prices
            # every realized deal with it, beside its static bookkeeping.
            from python_bridge.engine.costs import ContractRateFeed
            engine._deal_rate_at = ContractRateFeed(conv_ticks, conv_rule[1],
                                                    spec.contract_size, is_buy)
        if enable_free_margin_check:
            from python_bridge.engine.tick_core import make_single_side_free_margin
            engine._free_margin_fn = make_single_side_free_margin(reference_deposit)
        is_resume = bool(resume_from_checkpoints and side_name in resume_from_checkpoints)
        if is_resume:
            from python_bridge.engine.checkpoint import load_checkpoint
            load_checkpoint(engine, resume_from_checkpoints[side_name])
        # T-221 carry-over: same junction as load_checkpoint (engine already
        # built with THIS period's settings/schedule, nothing run yet), a
        # portable JSON state instead of a pickle. Both at once is refused -
        # they would silently fight over the same fields.
        if initial_state is not None and side_name in (initial_state.get("sides") or {}):
            if is_resume:
                raise ValueError("--initial-state and --resume-from-checkpoint-dir "
                                 "both name the same side - pick one continuation source")
            from python_bridge.engine.basket_state import apply_side_state
            apply_side_state(engine, initial_state["sides"][side_name])
            is_resume = True
        resume_by_side[side_name] = is_resume
        # T-221: this tape's end is a FOLD boundary, not the end of the
        # account - _finish_run must not delete a live op_stop ladder as an
        # end_of_test remnant (see tick_core._finish_run).
        if export_final_state_path:
            engine._carry_over_boundary = True
        engines_by_side[side_name] = engine

    if use_il:
        if any(e.start_time is not None for e in engines_by_side.values()):
            raise ValueError(
                "interleaved run needs start_time=None on both sides (deferred set "
                "start is unsupported by the fast interleaved driver)")
        if use_portfolio_conv:
            from python_bridge.engine.portfolio import (ConversionFeed, PortfolioLeg,
                                                        run_portfolio)
            _, conv_inverse = conv_rule
            margin_feed = None
            margin_rule = conversion_rule_for_currency(spec.currency_margin)
            if margin_rule is not None:
                m_symbol, m_inverse = margin_rule
                margin_feed = ConversionFeed(
                    ticks=tick_cache.load_or_fetch_mmap(m_symbol, date_from, fetch_date_to,
                                                        require_cache=require_cache, **kwargs),
                    inverse=m_inverse)
            leg = PortfolioLeg(
                symbol=symbol, short_engine=engines_by_side["short"],
                long_engine=engines_by_side["long"], ticks=ticks,
                account_guards=cfg.account_guards(),
                conversion=ConversionFeed(ticks=conv_ticks, inverse=conv_inverse),
                margin_conversion=margin_feed)
            short_cycles, long_cycles = run_portfolio(
                [leg], deposit=reference_deposit, stop_out_level_percent=None)[0]
        else:
            from python_bridge.engine.tick_core_fast_interleaved import run_interleaved_fast
            # account_guards enforced HERE; broker stop-out stays the post-hoc
            # detect_stop_out_streaming pass below (stop_out_level_percent=None so
            # the guard module and margin liquidation don't double up).
            short_cycles, long_cycles = run_interleaved_fast(
                engines_by_side["short"], engines_by_side["long"], ticks,
                account_guards=cfg.account_guards(), deposit=reference_deposit,
                stop_out_level_percent=None, ledger_sweep=use_ledger_sweep,
                resume=any(resume_by_side.values()))
        all_cycles.extend(long_cycles)
        all_cycles.extend(short_cycles)
        if fast_conv:
            # FAST contemporaneous conversion (core #108 UPDATE 27; per DEAL
            # since T-465): the leg ran in STATIC USD units, keeping the fast
            # path's speed and its (correct) static trade path. Each cycle now
            # carries profit_deal - its deals priced at their own rates while
            # the engine realized them - and this adopts it; the open tail is
            # priced at the end-of-data deal. See portfolio.reconvert_cycles_fast.
            from python_bridge.engine.portfolio import reconvert_cycles_fast
            _, _conv_inverse = conv_rule
            reconvert_cycles_fast(all_cycles, conv_ticks, _conv_inverse,
                                  spec.usd_per_unit_per_lot, spec.contract_size,
                                  end_time=(ticks["time"].values[-1] if len(ticks) else None))
    else:
        for side_name, is_buy in sides:
            engine = engines_by_side[side_name]
            all_cycles.extend(engine.run(ticks, resume=resume_by_side[side_name]))
            if save_checkpoint_paths and side_name in save_checkpoint_paths:
                from python_bridge.engine.checkpoint import save_checkpoint
                # schedule_anchor (not date_from): a chained extension's own
                # checkpoint must keep pointing at the ORIGINAL anchor, or the
                # third link in the chain would rebuild rows from the second
                # link's boundary and hit the same warmup divergence one hop
                # later.
                save_checkpoint(engine, save_checkpoint_paths[side_name],
                                meta={"schedule_date_from": schedule_anchor.isoformat(),
                                      "symbol": symbol, "timeframe": cfg.timeframe})

    # T-221 CARRY-OVER EXPORT: the open baskets as of the LAST TICK FED, for
    # the next fold to start from. One file for both sides (a basket state is
    # an account-level object - the guards read both sides), written after
    # every engine path, interleaved included.
    final_state = None
    if export_final_state_path:
        from python_bridge.engine.basket_state import export_run_state, write_state
        if grace_period_days > 0:
            print(f"[carry-over] WARNING: --export-final-state with "
                  f"--grace-period-days {grace_period_days}: the exported state is "
                  f"as of the GRACE TAIL's end ({fetch_date_to.date()}), not of the "
                  f"judged window's ({date_to.date()}). A fold chain wants "
                  f"--grace-period-days 0 - see run_one_trial's docstring.",
                  file=sys.stderr)
        final_state = export_run_state(
            engines_by_side,
            meta={"schedule_date_from": schedule_anchor.isoformat(),
                  "symbol": symbol, "timeframe": cfg.timeframe,
                  "date_from": date_from.isoformat(), "date_to": date_to.isoformat(),
                  "fetch_date_to": fetch_date_to.isoformat(),
                  "grace_period_days": grace_period_days,
                  "reference_deposit": reference_deposit,
                  "direction": direction, "interleaved": bool(use_il)})
        write_state(export_final_state_path, final_state)

    # The engine's own unconstrained simulation, before any stop-out
    # truncation below reassigns all_cycles to a shorter, "what the account
    # actually survived to see" list - kept separately so a later analysis
    # (task #4 from the 2026-07-07 list: "raw vs truncated" comparison, and
    # "would this be great if not for one hung grid") can work from the
    # real cycle set instead of needing to rerun the engine. See
    # cycle_to_dict()'s docstring for the on-disk shape.
    raw_cycles = list(all_cycles)

    t_done = time.perf_counter()

    # Combined (both sides, additive per RETAIL_HEDGING - see stop_out.py's
    # module docstring) mark-to-market floating P&L, aligned to the full
    # tick timeline. Without this, report.compute_metrics() below only ever
    # sees the BALANCE curve (closed-cycle profit only), which under
    # tp_level_without_loss is structurally always non-negative (every
    # closed cycle is, by construction, a win) - a config can ride a huge
    # intra-cycle floating drawdown and still report max_drawdown=0.0.
    # Found 2026-07-07: a campaign-topping config (run 9936546e) verified
    # against real MT5 with a 65.6%-of-deposit equity drawdown while this
    # metric alone claimed zero.
    #
    # Since speed step 2B the engines record floating P&L as analytic
    # segments (engine/floating_segments.py) - all consumers below read
    # through the chunked streaming APIs (detect_stop_out_streaming,
    # equity_metrics_streaming, engine.floating_at_time), which reproduce
    # the old full-array path's values bit-exactly without ever
    # materializing a full-tick-length curve (the old combined pd.Series
    # alone was ~300MB, and the legacy detect_stop_out allocated ~7 more).
    times = ticks["time"].values
    long_engine = engines_by_side.get("long")
    short_engine = engines_by_side.get("short")

    stop_out_result = None
    liquidated_at = None      # T-481: set only when a breach truncates the cycles
    # the liquidation-mark units must follow the cycle-valuation units - see
    # detect_stop_out_streaming's conv_day_scaling docstring (UPDATE 37)
    _so_conv_scale = (conversion_mode == "fast" and conv_rule is not None
                      and not use_portfolio_conv)
    if check_stop_out:
        long_cycles = long_engine.cycles if long_engine else []
        short_cycles = short_engine.cycles if short_engine else []

        breach = detect_stop_out_streaming(
            times=times,
            deposit=reference_deposit,
            long_engine=long_engine,
            short_engine=short_engine,
            long_cycles=long_cycles,
            short_cycles=short_cycles,
            stop_out_level_percent=stop_out_level_percent,
            use_ledger_sweep=use_ledger_sweep,
            conv_day_scaling=_so_conv_scale,
        )
        outcome = stop_out_outcome(
            breach, deposit=reference_deposit, long_cycles=long_cycles, short_cycles=short_cycles,
            use_ledger_sweep=use_ledger_sweep,
        )
        stop_out_result = (
            None if breach is None else {
                "time": str(breach.time),
                "combined_equity_usd": breach.combined_equity_usd,
                "combined_margin_usd": breach.combined_margin_usd,
                "margin_level_percent": breach.margin_level_percent,
            }
        )
        stop_out_result = stop_out_result or {}
        stop_out_result["outcome"] = {
            "stopped_out": outcome.stopped_out,
            "active_balance_at_breach": outcome.active_balance_at_breach,
            "withdrawn_profit_at_breach": outcome.withdrawn_profit_at_breach,
            "total_safe_wealth": outcome.total_safe_wealth,
        }

        if truncate_at_stop_out and breach is not None:
            # the truncated open cycle BOOKS this value as its liquidation
            # loss - it must be marked in the same units as the detector's
            # equity (UPDATE 37): day-factor-scaled under fast conversion
            long_cycles = truncate_cycles_at_breach(
                breach, long_cycles,
                value_at=lambda t: side_floating_at(long_engine, t)
                * (long_engine._conv_day_factor(t)
                   if _so_conv_scale and long_engine is not None else 1.0),
            )
            short_cycles = truncate_cycles_at_breach(
                breach, short_cycles,
                value_at=lambda t: side_floating_at(short_engine, t)
                * (short_engine._conv_day_factor(t)
                   if _so_conv_scale and short_engine is not None else 1.0),
            )
            all_cycles = [c for c in (long_cycles + short_cycles) if c.closed]
            # T-481 (28.09.2026): from here on the account these cycles
            # describe is FLAT - both baskets are booked closed at breach.time
            # at their floating value there, and every later cycle is dropped.
            # The raw engines keep simulating the unconstrained run, so the
            # equity stream below must not add their floating past this
            # instant: it belongs to positions already booked, and adding it
            # counted the breach loss twice (see equity_metrics_streaming's
            # liquidated_at). The hourly curves stay RAW on purpose - the
            # payload pairs them with the RAW cycles, and that pair describes
            # the unconstrained run consistently.
            liquidated_at = breach.time

        # TLAP T07 (docs/TLAP_BACKLOG.md): the original EA author has
        # acknowledged the MT4/MT5 tester itself computes stop-out timing
        # wrong on JPY/CAD/CHF-quoted pairs - a python-vs-MT5 gap on THIS
        # stop-out may be the MT tester's bug, not Nevod's. warnings is
        # the assert_data_verified QUALITY DICT (or None), never a list -
        # see mt_quirks.attach_caveat's docstring for the real incident
        # the first (list-shaped) version of this wiring caused.
        warnings = mt_quirks.attach_caveat(
            warnings, mt_quirks.mt_stop_timing_caveat(symbol, stop_out_result["outcome"]["stopped_out"]))

    # TLAP T08 (docs/TLAP_BACKLOG.md): how many first orders opened at the
    # account's market_lot_min floor instead of the balance-scaled size
    # _base_lot() calculated - the real EA's own underfunded-CurrencyFor001Lot
    # fallback (already correctly ported), previously invisible in any
    # report. Diagnostics only - _base_lot()'s own behavior is unchanged.
    minlot_fallback_count = sum(
        getattr(e, "minlot_fallback_count", 0) for e in (long_engine, short_engine) if e is not None
    )

    # T-180 п.2: order placements REFUSED because their volume rounded onto the
    # 0.01 grid as 0.00 - a volume a real MT5 rejects on volume_min. This one is
    # not diagnostics: the refusal changed the run. Non-zero means the config
    # carries a side that cannot trade its own ladder, and the preflight gate
    # (config.py's zero_lot_sides) should have caught it first - a positive
    # number here on a config that passed validate() is a bug in the gate, not
    # a property of the market. Summed over both sides, counts ATTEMPTS.
    zero_volume_orders_refused = sum(
        getattr(e, "zero_volume_orders_refused", 0) for e in (long_engine, short_engine) if e is not None
    )

    # T-465: under fast conversion the balance side of the equity is built from
    # cycles already priced deal by deal, so each side's floating is marked at
    # the rate of EVERY TICK too (contemporaneous-over-static, per side's bid/ask
    # pick) - the equity floor and the hourly curves below, never the static
    # snapshot beside a converted balance. None on every other path: the
    # streaming and the curves are then bit-identical to before. The stop-out
    # detector above keeps its own per-DAY mark (UPDATE 37), unchanged.
    fl_factor = {"long": None, "short": None}
    if fast_conv:
        for _side, _eng in (("long", long_engine), ("short", short_engine)):
            if _eng is not None and getattr(_eng, "_deal_rate_at", None) is not None:
                fl_factor[_side] = (lambda t, e=_eng: e._deal_rate_at.at(t) / e.contract_size)
    equity_stream = equity_metrics_streaming(
        times, long_engine, short_engine, all_cycles, reference_deposit,
        long_factor=fl_factor["long"], short_factor=fl_factor["short"],
        liquidated_at=liquidated_at,
    )
    metrics = report.compute_metrics(
        all_cycles, reference_deposit=reference_deposit, equity_stream=equity_stream,
    )
    # the "behavioral picture" - monthly breakdown of the SAME metrics, so a
    # later bulk catalog query can find a config that traded well for most
    # of the window then blew up on one specific stretch, instead of only
    # ever seeing this one aggregate result (see report.py/task #42).
    metrics["sub_periods"] = report.compute_sub_periods(
        all_cycles, date_from, date_to, months=1, reference_deposit=reference_deposit,
    )

    # Per-side hourly floating/margin curves, extreme-preserving (task #9,
    # 2026-07-09 design): the seismo-score analysis needs to see a hung
    # side's deep negative floating even while the headline balance grows -
    # per-hour min/max/close per side keeps drawdown needles that a plain
    # hourly sample would miss, at ~100KB per run instead of 18.6M points.
    hourly_curves = {}
    hour_edges = np.arange(
        times[0].astype("datetime64[h]"),
        times[-1].astype("datetime64[h]") + np.timedelta64(2, "h"),
        np.timedelta64(1, "h"),
    ).astype(times.dtype)
    edge_idx = np.searchsorted(times, hour_edges)
    hour_epoch = hour_edges[:-1].astype("datetime64[s]").astype("int64").tolist()

    def _round2(arr):
        return [None if np.isnan(v) else round(float(v), 2) for v in arr]

    # T-465: ONE per-symbol factor for margin, as the stop-out detector scales
    # its combined margin (the sides' ratios differ only by the conversion
    # pair's spread), taken at the same instants the margin is sampled at
    margin_factor = fl_factor["long"] or fl_factor["short"]
    for side_name, eng in (("long", long_engine), ("short", short_engine)):
        seg = getattr(eng, "floating_segments", None) if eng is not None else None
        if seg is None or not getattr(seg, "_frozen", False):
            continue  # engine absent, or its run() was mocked (tests)
        if fl_factor[side_name] is not None:
            from python_bridge.engine.equity import hourly_floating_extremes_converted
            f_min, f_max, f_close = hourly_floating_extremes_converted(
                eng, times, edge_idx, fl_factor[side_name])
        else:
            f_min, f_max, f_close = eng.hourly_floating_extremes(edge_idx)
        m_t, m_v = curve_arrays(eng.margin_curve)
        if len(m_t):
            m_idx = np.clip(np.searchsorted(m_t, hour_edges[1:], side="right") - 1, 0, len(m_v) - 1)
            margin_close = m_v[m_idx]
        else:
            margin_close = np.zeros(len(hour_epoch))
        if margin_factor is not None:
            margin_close = margin_close * margin_factor(hour_edges[1:])
        hourly_curves[side_name] = {
            "hour_epoch": hour_epoch,
            "floating_min": _round2(f_min),
            "floating_max": _round2(f_max),
            "floating_close": _round2(f_close),
            "margin_close": _round2(margin_close),
        }

    if hourly_curves:
        from python_bridge.seismo import seismo_components
        metrics["seismo"] = seismo_components(hourly_curves, all_cycles, reference_deposit)

    # Timing honesty (task #91, 2026-07-17): t_done marks the END OF THE
    # ENGINE SIMULATION, not the end of the trial. Everything below it -
    # detect_stop_out_streaming, equity_metrics_streaming (the SOURCE of
    # equity_recovery_factor, optimize_supervisor_config_fast.py's actual
    # optuna objective - not skippable, not optional reporting), plus
    # hourly_curves/seismo - is a SECOND full pass over the tick timeline
    # that used to be entirely invisible to fetch_seconds/engine_seconds/
    # total_seconds. Found via direct instrumentation on an idle FARMNODE: on
    # a 5-month/13.4M-tick EURUSD window this "report phase" cost ~4.1s
    # (roughly split 2.0s stop-out detection / 2.0s equity streaming,
    # compute_metrics/compute_sub_periods negligible) - a real, tick-
    # count-scaling cost that mem_calibration/AdaptiveScheduler (which
    # read this JSON) were silently blind to. total_seconds now covers
    # the WHOLE trial; report_seconds is the new field isolating this
    # phase for anyone diagnosing where time actually goes.
    t_report_done = time.perf_counter()

    proc = psutil.Process(os.getpid())
    mem = proc.memory_info()
    # T-283: peak_wset is a WINDOWS-ONLY field. On Linux the `or mem.rss`
    # fallback reported the rss AT THE MOMENT OF THE CALL - after the engine
    # had already freed its frames - so the farm stamped a FINAL rss into a
    # field named "peak", and the admission feedback (farm_pool.py) calibrated
    # its gate on a number that was not what it was called. Recorded 09.09 as
    # the main correction to T-262, repeated as a fresh "finding" on 12.09
    # because the lesson had no executor in code. ru_maxrss is the kernel's
    # own high-water mark for the process (kilobytes on Linux), which is what
    # the field claims to be; peak_wset stays first so Windows is unchanged.
    peak_bytes = peak_memory_bytes(mem)

    payload = {
        "symbol": symbol,
        "date_from": date_from.isoformat(),
        "date_to": date_to.isoformat(),
        "tick_count": len(ticks),
        "fetch_seconds": round(t_fetched - t_start, 3),
        "engine_seconds": round(t_done - t_fetched, 3),
        "report_seconds": round(t_report_done - t_done, 3),
        "total_seconds": round(t_report_done - t_start, 3),
        "peak_memory_mb": round(peak_bytes / (1024 * 1024), 1),
        # цена ДОПОЛНИТЕЛЬНОГО воркера, а не его полный след - см. private_memory_mb
        "private_mb": private_memory_mb(),
        "metrics": metrics,
        "stop_out": stop_out_result,
        "minlot_fallback_count": minlot_fallback_count,
        "zero_volume_orders_refused": zero_volume_orders_refused,
        "cycles": [cycle_to_dict(c) for c in raw_cycles],
        "hourly_curves": hourly_curves,
        "warnings": warnings,
        "conversion_warnings": conv_warnings,
        "tick_cache_sha256": tick_cache_sha256,
        # T-285: WITH WHAT SPREAD was this card computed. The pad rides in as a
        # CONFIG field, and 11.09 a whole marathon (14 765 cards) was computed
        # with spread_pad_pips = 0 while the campaign was believed to be padded;
        # the only symptom was a cent card coming out bit-identical to robo.
        # The transfer was fixed, the ability to SEE it on the card was not -
        # so the same incident would be just as invisible today. Now the card
        # answers the question itself, which is what the constitution's rule
        # about asking the source that must answer actually demands.
        "spread_pad_pips": float(getattr(cfg, "spread_pad_pips", 0.0) or 0.0),
    }
    # T-514: the selective risk-off lever answers for itself - and ONLY when the
    # config asks for it, so an ordinary card stays byte-for-byte what it was.
    # WHY A PAYLOAD KEY. The `field_names` filter at the top of this function
    # drops every config key this worker's own SupervisorConfig does not know,
    # silently - a farm worker running a stale copy of the code returns the OFF
    # baseline for a config that asked for the lever, and nothing on that card
    # says so. This key exists only on a worker that knows the lever, so the
    # reading is mechanical: riskoff fields set in the config and `riskoff_stats`
    # missing from the payload is a run that did NOT execute the rule - discard
    # it. `armed` inside it separates the other case: a worker that knows the
    # lever and was told to switch it off (static mode neutralises it).
    # `events` carries what the lab needs to correct the two accounting biases
    # the engine does not fix (CORE_LOG T-514): the time, side, kind, lots
    # before/after and realized pnl of every reaction.
    if _riskoff.config_fields_set(cfg):
        payload["riskoff_stats"] = _riskoff.stats_payload(
            e for e in (long_engine, short_engine) if e is not None)
    if fast_conv:
        # T-465: WHICH money world this card is in, answered by the card itself
        # (the T-285 lesson): a fast card written before 27.09 re-scaled whole
        # cycles at the close rate, swap included, and marked the floor's
        # floating at the spec-date rate; nothing on it said so.
        payload["fast_conversion"] = {"cycles": "per deal", "floor_and_hourly_curves": "per tick",
                                      "stop_out_mark": "per day (UPDATE 37)", "since": "T-465"}
    # T-221: what this run inherited and what it hands on - the whole point of
    # carry-over is that a fold's OPEN baskets stop being invisible, so
    # the numbers ride in the payload (and therefore in the run catalog card),
    # not only in a side file.
    if initial_state is not None or final_state is not None:
        from python_bridge.engine.basket_state import open_lots
        payload["carry_over"] = {
            "inherited_from": initial_state_path,
            "inherited": open_lots(initial_state) if initial_state is not None else None,
            "exported_to": export_final_state_path,
            "exported": open_lots(final_state) if final_state is not None else None,
        }
    emit_cost_stats(payload, symbol, date_from, date_to)
    return payload


# --- T-477: what the chosen driver can and cannot execute --------------------

#: AccountGuards thresholds that ARM a guard. Every other field of the dataclass
#: modifies one of these - the two _off hysteresis levels, the bite interval, the
#: permanent block after a drawdown close - and does nothing while its threshold
#: is zero: tick_core's tick_prelude reads each of them only behind its own
#: threshold test, so a config carrying a modifier alone trades identically on
#: every driver and there is nothing to refuse.
GUARD_THRESHOLDS = (
    "close_all_by_profit_percent", "close_all_by_profit_money",
    "close_all_by_drawdown_percent", "close_all_by_drawdown_money",
    "stop_trade_by_drawdown_percent", "stop_trade_by_drawdown_money",
    "no1order_by_drawdown_percent", "bite_by_drawdown_percent",
)


def armed_account_guards(guards) -> list[str]:
    """The AccountGuards thresholds that would act - the evaluator's own test:
    a threshold > 0, and for the bite a positive interval as well (the prelude
    fires it only when both are). [] for None or an all-off guard set."""
    if guards is None:
        return []
    armed = []
    for name in GUARD_THRESHOLDS:
        if (getattr(guards, name, 0.0) or 0.0) <= 0:
            continue
        if name == "bite_by_drawdown_percent" and (guards.bite_interval_sec or 0) <= 0:
            continue
        armed.append(name)
    return armed


def interleaved_contract_breaks(direction: str, delay_min_ms: int, delay_max_ms: int,
                                resume_from_checkpoints=None,
                                save_checkpoint_paths=None) -> list[str]:
    """Why the fast interleaved driver cannot take this call - [] when it can.

    The single source of run_one_trial's use_il AND of the T-477 refusal text,
    so the message can never name a different rule than the one that decided:
    both sides (one shared account), zero execution delay (per-tick lockstep
    cannot hold a fill in flight) and no pickled checkpoint (a per-side engine
    object - the portable basket state is what the interleaved path resumes)."""
    breaks = []
    if direction != "both":
        breaks.append(f"direction {direction!r} (needs 'both')")
    if delay_min_ms != 0 or delay_max_ms != 0:
        breaks.append(f"delay {delay_min_ms}/{delay_max_ms} ms (needs 0/0)")
    if resume_from_checkpoints:
        breaks.append("resume from a pickled checkpoint (per-side only)")
    if save_checkpoint_paths:
        breaks.append("save a pickled checkpoint (per-side only)")
    return breaks


def per_side_ignored_levers(cfg, base_by_side: dict, sides) -> list[str]:
    """What the PER-SIDE driver - each simulated side's own VectorizedTickGridEngine
    .run() - would accept and silently NOT execute, as "field=value" strings;
    [] when nothing. Established by reading the drivers (T-477, 28.09.2026):

      * every armed account guard: the guards read the combined cross-side
        account, which only the interleaved account prelude builds;
      * close_basket_at_age_hours: the fast engine's event walk never calls
        _maybe_close_by_age (tick_core_fast.py run; only the shared pending-mode
        step does, on the ticks it visits), so an ordinary basket never closes
        by age there. Read from the settings the engine is built from, so a mode
        that neutralises the lever (static_engine_settings zeroes it) is not
        refused.

    Every other nevod-only lever IS executed by that walk: close_basket_at_level
    and its re-entry gate, the take decay, the money close, the partial exit and
    the swap in the no-loss line (their deadlines and crossings are candidates of
    the walk) - see CORE_LOG's T-477 entry. So is the T-514 selective risk-off,
    both reactions (the flatten has its own branch and candidate in the event
    walk, the drain rides the partial-exit candidate), which is why it is NOT in
    this list: a lever the walk executes needs no refusal."""
    g = cfg.account_guards()
    ignored = [f"guard_{name}={getattr(g, name)}" for name in armed_account_guards(g)]
    for side_name, _is_buy in sides:
        age = getattr(base_by_side[side_name], "close_basket_at_age_hours", 0.0) or 0.0
        if age > 0:
            ea_side = "buy" if side_name == "long" else "sell"
            ignored.append(f"close_basket_at_age_hours_base_{ea_side}={age:g}")
        # T-693 S3: the lot-stress switch reads the COMBINED cross-side drawdown,
        # which only the interleaved prelude evaluates - the per-side route would
        # carry the lever silently inert (T-477's own mechanism).
        s3_pct = getattr(base_by_side[side_name], "dd_lot_stress_percent", 0.0) or 0.0
        if s3_pct > 0:
            ignored.append(f"account_dd_lot_stress_percent={s3_pct:g}")
        # the take-side sibling: the same combined-drawdown refusal.
        t3_pct = getattr(base_by_side[side_name], "dd_take_stress_percent", 0.0) or 0.0
        if t3_pct > 0:
            ignored.append(f"account_dd_take_stress_percent={t3_pct:g}")
    return ignored


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config_path", help="path to a JSON file with SupervisorConfig fields")
    parser.add_argument("symbol")
    parser.add_argument("--conversion-mode", choices=("static", "portfolio", "fast"), default="static",
                        help="how a non-USD-profit symbol's money reaches USD. static = one "
                             "spec-fetch-time rate (fast, the 2026-07-20 hybrid); portfolio = "
                             "per-tick ConversionFeed through run_portfolio (~2.4x slower, and "
                             "the difference is 86%% of the residual gap - see CORE_LOG #108 "
                             "UPDATE 18)")
    parser.add_argument("--static-mode", action="store_true",
                        help="run the config's OWN base geometry with NO ATR/vol "
                             "rescaling and NO ADX/schedule layer (static_engine_settings; "
                             "ENGINE_PARITY static-vs-adaptive). Required for running a real "
                             ".set bridged to a SupervisorConfig - the config must have "
                             "use_adx_gate=False/use_probe=False (run_one_trial enforces it).")
    parser.add_argument("date_from", help="YYYY-MM-DD")
    parser.add_argument("date_to", help="YYYY-MM-DD")
    parser.add_argument("--reference-deposit", type=float, default=10000.0)
    parser.add_argument("--grace-period-days", type=int, default=21)
    parser.add_argument("--direction", choices=["both", "buy", "sell"], default="both")
    parser.add_argument("--check-stop-out", action="store_true",
                         help="also run a post-hoc broker-style stop-out breach detection "
                              "against reference-deposit/account-leverage/stop-out-level-percent")
    parser.add_argument("--account-leverage", type=int, default=500)
    parser.add_argument("--stop-out-level-percent", type=float, default=50.0)
    parser.add_argument("--enable-costs", action="store_true",
                         help="apply swap/commission per engine/costs.py's broker spec values")
    parser.add_argument("--truncate-at-stop-out", action="store_true",
                         help="recompute metrics on cycles truncated at a detected breach, "
                              "instead of the raw unconstrained cycle list (requires --check-stop-out)")
    parser.add_argument("--no-slice-cache", action="store_true",
                         help="не оставлять на диске parquet среза покрывающего окна: "
                              "на кампании в тысячу окон материализация заполняет том")
    parser.add_argument("--use-ledger-sweep", action="store_true",
                         help="piggy-bank mode: profit already withdrawn before a breach is not exposed to it")
    parser.add_argument("--enable-swap", action="store_true",
                         help="swap only (the tester always charges it) - see ENGINE_PARITY.md's control recipe")
    parser.add_argument("--enable-commission", action="store_true",
                         help="commission only (the demo tester DOES charge 0.001%%/deal - proven from real no-loss TP values 2026-07-08)")
    parser.add_argument("--delay-min-ms", type=int, default=50,
                         help="execution delay lower bound; 0 with --delay-max-ms 0 = tester-like instant fills")
    parser.add_argument("--delay-max-ms", type=int, default=200)
    parser.add_argument("--interleaved", action="store_true",
                         help="run both sides through the fast interleaved driver on one shared "
                              "account so EA account-level guards (CloseAllOrders_By*/StopTrade_"
                              "ByDrawdown*/No1Order/BiteOrder) actually fire; needs --direction both "
                              "and --delay-min-ms 0 --delay-max-ms 0")
    # Checkpoint/resume CLI exposure (task #63, 2026-07-17): run_one_trial
    # has carried resume_from_checkpoints/save_checkpoint_paths since
    # 2026-07-13 (unit-tested), but no subprocess caller could ever reach
    # them - extend_card_window.py, the feature's intended consumer,
    # dispatches THROUGH this CLI. A directory maps to {side: dir/<side>.ckpt}
    # for whichever sides this run's --direction actually builds.
    parser.add_argument("--save-checkpoint-dir", default=None,
                        help="save each side's engine state to <dir>/<side>.ckpt after the run "
                             "(meaningful as a resume boundary only with --grace-period-days 0)")
    parser.add_argument("--resume-from-checkpoint-dir", default=None,
                        help="load each side's engine state from <dir>/<side>.ckpt before the run "
                             "(date_from must be the checkpoint's own boundary)")
    # T-221 п.1 (07.09.2026) - CARRY-OVER, the portable twin of the checkpoint
    # pair above: ONE JSON file for both sides carrying the open baskets (see
    # python_bridge/engine/basket_state.py). What a walk-forward passes from
    # fold N to fold N+1 so the later fold inherits the grids instead of
    # starting flat, and what lets a backtest be seeded from a broker book.
    parser.add_argument("--initial-state", default=None,
                        help="seed both sides' baskets from this JSON state before the run "
                             "(date_from must be the state's own boundary); mutually "
                             "exclusive with --resume-from-checkpoint-dir")
    parser.add_argument("--export-final-state", default=None,
                        help="write the open baskets as of the last tick fed to this JSON path "
                             "(a valid resume boundary only with --grace-period-days 0)")
    args = parser.parse_args()

    # КЛАПАН СРЕЗА (09.09.2026): включаем ДО первой загрузки ленты. Переменная
    # среды сюда не доезжает - воркеров поднимает сервер очереди со своим
    # окружением, поэтому решение едет флагом задания и оседает в worker_flags
    # карточки: по ней потом видно, материализовался срез или нет.
    if getattr(args, "no_slice_cache", False):
        os.environ["NEVOD_NO_SLICE_CACHE"] = "1"

    # Provenance preflight (2026-07-25): verify THIS worker is running the
    # current picture (engine core / commit / NEVOD_* flags) before spending a
    # pass. A dispatcher pins NEVOD_EXPECT_CORE/_COMMIT/_FLAGS; under
    # NEVOD_STRICT_PROVENANCE=1 a stale worker refuses to run instead of
    # silently producing numbers from an old core/ticks-handling copy (the
    # recurring "работают на старом ядре/тиках" bite). The returned fingerprint
    # is stamped into the result card below.
    from python_bridge import provenance
    prov = provenance.check_worker(engine="supervisor-worker")
    # self-reap when the dispatcher dies (NEVOD_PARENT_PID; 2026-07-26) - a
    # hard-killed driver can run no cleanup, so the CHILD watches the parent
    provenance.install_parent_watchdog()

    with open(args.config_path) as f:
        cfg_dict = json.load(f)

    sides = ("long", "short") if args.direction == "both" \
        else (("long",) if args.direction == "buy" else ("short",))
    save_paths = ({s: os.path.join(args.save_checkpoint_dir, f"{s}.ckpt") for s in sides}
                  if args.save_checkpoint_dir else None)
    resume_paths = None
    if args.resume_from_checkpoint_dir:
        resume_paths = {s: os.path.join(args.resume_from_checkpoint_dir, f"{s}.ckpt") for s in sides}
        missing = [p for p in resume_paths.values() if not os.path.exists(p)]
        if missing:
            raise SystemExit(f"--resume-from-checkpoint-dir: checkpoint file(s) missing: {missing}")
    if save_paths:
        os.makedirs(args.save_checkpoint_dir, exist_ok=True)
    if args.export_final_state:
        os.makedirs(os.path.dirname(os.path.abspath(args.export_final_state)) or ".",
                    exist_ok=True)

    result = run_one_trial(
        cfg_dict, args.symbol,
        datetime.strptime(args.date_from, "%Y-%m-%d"),
        datetime.strptime(args.date_to, "%Y-%m-%d"),
        reference_deposit=args.reference_deposit,
        grace_period_days=args.grace_period_days,
        direction=args.direction,
        check_stop_out=args.check_stop_out,
        account_leverage=args.account_leverage,
        stop_out_level_percent=args.stop_out_level_percent,
        enable_costs=args.enable_costs,
        truncate_at_stop_out=args.truncate_at_stop_out,
        use_ledger_sweep=args.use_ledger_sweep,
        enable_swap=args.enable_swap,
        enable_commission=args.enable_commission,
        delay_min_ms=args.delay_min_ms,
        delay_max_ms=args.delay_max_ms,
        resume_from_checkpoints=resume_paths,
        save_checkpoint_paths=save_paths,
        initial_state_path=args.initial_state,
        export_final_state_path=args.export_final_state,
        use_interleaved=args.interleaved,
        conversion_mode=args.conversion_mode,
        static_mode=args.static_mode,
    )
    result["provenance"] = prov
    print(json.dumps(result, default=str))


if __name__ == "__main__":
    main()
