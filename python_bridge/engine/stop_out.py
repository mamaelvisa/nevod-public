"""Post-hoc broker-style margin-call/stop-out breach detection, combining
both directions' (buy/sell) baskets - see tick_core.py's margin_curve
docstring for why margin is a step function (only moves when the open
basket itself changes), which is what makes this a cheap post-processing
step on two independently-run engines rather than requiring a fully
interleaved re-simulation.

This is DETECTION, not a forced-early-close re-simulation: it answers "would
this config's unconstrained run (the one this project deliberately runs
with all drawdown-based stops disabled, to measure the grid's true deposit
requirement - see the 2026-07-06 testing-methodology discussion) have
breached the broker's stop-out level, and when/how badly". It does NOT
continue simulating what happens to either basket after a detected breach -
for gating/comparison purposes the account is effectively destroyed either
way once this fires, so there is little value in re-simulating a
hypothetical recovery. A true interleaved engine that forces an early close
and keeps playing out both baskets afterward would be a bigger rewrite (the
two VectorizedTickGridEngine instances currently run fully independently -
see tick_core_fast.py) - only worth it if this project needs to see
post-stop-out behavior specifically, not just detect the breach.

Broker parameters (queried directly from the live account, 2026-07-06):
margin_so_call=100% (warning only, no forced action), margin_so_so=50%
(forced liquidation starts), margin_so_mode=0 (percentage, not a money
amount), margin_mode=2 (MT5's RETAIL_HEDGING).

CORRECTED 2026-07-21 (core #108). That last parameter used to carry the
conclusion "buy and sell positions on the same symbol are margined
independently, NOT netted ... confirming this module's additive
combined_margin = buy_margin + short_margin is the right model here, not
some hedged-margin discount formula". That was wrong, and it cost real
verdicts: RETAIL_HEDGING is precisely the mode in which
SYMBOL_MARGIN_HEDGED applies, and the tester prints it for these symbols
(MODE_MARGINHEDGED = 50000 against a 100000 contract). Summing the sides
overstates used margin by 2*contract/margin_hedged - exactly 4x for a
balanced hedge - so this detector liquidated accounts whose real margin
level was ~200%: CHFJPY_s3 was reported as a -9,633 wipeout against a real
+29,104 pass whose agent log holds no stop-out line at all. The combination
now goes through engine/hedged_margin.py, the same single formula the live
free-margin gate uses (tick_core.py:2265, solved from 9047 real EA probe
lines). One-sided runs are unchanged - the rule reduces to the sum there."""

from __future__ import annotations

import os
from dataclasses import dataclass, replace

import numpy as np

# Diagnostic only (core bug-hunt #108): NEVOD_STOPOUT_PROBE holds
# comma-separated ISO timestamps (the instants a real MT5 pass logged its own
# "position stop out triggered at NN%"), NEVOD_STOPOUT_PROBE_OUT the file to
# append to. For each probe detect_stop_out() dumps the account state MT5
# would have been looking at - realized balance, both sides' floating P&L and
# used margin, and the resulting margin level - plus the run's global minimum
# margin level. That is exactly the comparison that says whether a missed
# liquidation is an equity error, a margin error, or a sampling error
# (margin_curve is a step function updated on basket CHANGES, while the
# tester re-checks every tick).
_SO_PROBE = os.environ.get("NEVOD_STOPOUT_PROBE") or None
_SO_PROBE_OUT = os.environ.get("NEVOD_STOPOUT_PROBE_OUT") or None

from . import ledger
from .curves import curve_arrays
from .hedged_margin import hedged_used_margin
from .orders import GridCycleResult

MARGIN_SO_SO_DEFAULT = 50.0  # this account's actual stop-out level, % - see module docstring


@dataclass
class StopOutBreach:
    time: object
    combined_equity_usd: float
    combined_margin_usd: float
    margin_level_percent: float


def forward_fill_series(curve, all_times: np.ndarray) -> np.ndarray:
    """Forward-filled value, one per entry in all_times, from a sparse
    (time, value) curve - either an engine's CurveBuffer or a legacy
    list[tuple] (see engine/curves.py). Used for both margin_curve
    (genuinely a step function - see tick_core.py) and floating_pnl_curve:
    the latter is usually dense (one entry per tick) but NOT always exactly
    1:1 with every tick - the delay model (fills.py's ExecutionDelayModel)
    can push a fill forward past ticks that never get an explicit
    _record_floating_pnl_range call during that in-flight gap, so this
    can't assume positional alignment and has to align by time like
    margin does."""
    change_times, change_values = curve_arrays(curve)
    if len(change_times) == 0:
        return np.zeros(len(all_times))

    idx = np.searchsorted(change_times, all_times, side="right") - 1
    idx = np.clip(idx, 0, len(change_values) - 1)
    return change_values[idx]


def _ledger_mode(value) -> str:
    """Normalises the money-handling mode to "none" | "sweep" | "withdraw".

    Accepts the historical booleans unchanged (False -> "none", True ->
    "sweep") so every existing caller keeps its exact behaviour, and adds
    the third mode by name. An UNKNOWN value raises instead of silently
    falling back: the silent fallback is precisely how "confiscation" lived
    for months disguised as "withdrawal" (operator, 2026-09-22).

      "none"     - plain running balance; real MT5 has no withdrawal at all
      "sweep"    - ledger.run_ledger: every win leaves for good, losses stay,
                   the balance never returns to the deposit. A pessimistic
                   BOUND, not a policy anyone trades.
      "withdraw" - ledger.run_withdrawal: working capital is kept at the
                   STARTING level; the excess is taken out, a loss is worked
                   off before anything is withdrawn again.
    """
    if value is False or value is None or value == "none":
        return "none"
    if value is True or value == "sweep":
        return "sweep"
    if value == "withdraw":
        return "withdraw"
    raise ValueError(
        "unknown ledger mode %r - expected False/True or "
        "'none'/'sweep'/'withdraw'" % (value,))


def _realized_balance_curve(
    deposit: float, cycles: list, use_ledger_sweep: bool = False,
) -> list[tuple[object, float]]:
    """Running account balance (deposit plus profit of every cycle that has
    ALREADY closed by that time, both directions merged). Equity at any
    tick is this realized balance PLUS the currently open basket(s)'
    floating_pnl_curve - the two never double-count since
    floating_pnl_curve is 0 for whichever side has no open cycle at that
    moment (see tick_core.py).

    use_ledger_sweep (default False - matches real MT5, which has no such
    mechanism at all, confirmed by grepping logic/ for any withdrawal-
    related input: none exists): when True, uses ledger.py's "piggy bank"
    semantics instead of a plain running balance - winning closes sweep
    their ENTIRE profit out of the tradeable balance (only losses reduce
    it), so withdrawn profit is NOT available as a buffer against future
    floating loss. Implemented now (not yet used anywhere by default) for
    a planned future comparison: does deliberately sweeping profit out of
    harm's way change how/when a config would hit a broker stop-out,
    versus letting all realized profit stay exposed to risk as real MT5
    does today."""
    mode = _ledger_mode(use_ledger_sweep)
    closed = sorted((c for c in cycles if c.closed and c.close_time is not None), key=lambda c: c.close_time)

    if mode != "none":
        fn = ledger.run_ledger if mode == "sweep" else ledger.run_withdrawal
        steps = fn(closed, reference_deposit=deposit)
        points = [(None, deposit)]
        points.extend((s.close_time, s.active_balance) for s in steps)
        return points

    balance = deposit
    points = [(None, deposit)]  # placeholder time, overwritten by the caller's anchor at times[0]
    for c in closed:
        balance += c.profit
        points.append((c.close_time, balance))
    return points


def _hedged_params(long_engine, short_engine):
    """(contract_size, margin_hedged, leverage) when both engines describe
    the SAME symbol and account, else None (fall back to the additive sum).

    A mismatch is not silently averaged: the hedged rule is only defined for
    one symbol's two sides, which is exactly what the interleaved account
    is - tick_core rejects a mismatch outright at :2273."""
    if long_engine is None or short_engine is None:
        return None
    try:
        c, mh, lev = (long_engine.contract_size, long_engine.margin_hedged,
                      float(long_engine.account_leverage))
        if (short_engine.contract_size != c or short_engine.margin_hedged != mh
                or float(short_engine.account_leverage) != lev):
            return None
    except AttributeError:
        return None
    if not c or not mh or not lev:
        return None
    return c, mh, lev


def _probe_dump(times, balance, long_pnl, short_pnl, equity,
                long_margin, short_margin, combined_margin, margin_level, level_pct,
                long_lots=None, short_lots=None, hedged=None):
    """Append the account state at every NEVOD_STOPUT_PROBE instant, plus the
    run's global minimum margin level. Diagnostic only - see _SO_PROBE."""
    out = []
    finite = np.isfinite(margin_level)
    if finite.any():
        lo = int(np.argmin(np.where(finite, margin_level, np.inf)))
        out.append(f"  global min margin level {margin_level[lo]:.2f}% at {times[lo]} "
                   f"(equity {equity[lo]:.2f} margin {combined_margin[lo]:.2f}, "
                   f"stop-out threshold {level_pct}%)")
    for raw in _SO_PROBE.split(","):
        probe = np.datetime64(raw.strip())
        if probe < times[0] or probe > times[-1]:
            continue        # another chunk covers this instant
        i = int(np.searchsorted(times, probe, side="right")) - 1
        if i < 0:
            out.append(f"  probe {raw}: BEFORE the run's first tick")
            continue
        # the tightest moment anywhere in the hour bracketing the probe -
        # a step-function margin curve can miss the exact instant
        w = (times >= probe - np.timedelta64(30, "m")) & (times <= probe + np.timedelta64(30, "m"))
        wmin = np.min(margin_level[w]) if w.any() else float("nan")
        ll = float(long_lots[i]) if long_lots is not None else float("nan")
        sl = float(short_lots[i]) if short_lots is not None else float("nan")
        out.append(
            f"  probe {raw} -> tick {times[i]}\n"
            f"     balance {balance[i]:.2f}  long_pnl {long_pnl[i]:.2f}  "
            f"short_pnl {short_pnl[i]:.2f}  equity {equity[i]:.2f}\n"
            f"     lots long {ll:.2f} short {sl:.2f}   hedged_rule={hedged}\n"
            f"     margin long {long_margin[i]:.2f} + short {short_margin[i]:.2f} "
            f"= {combined_margin[i]:.2f}\n"
            f"     implied margin/lot: long "
            f"{(long_margin[i] / ll if ll else float('nan')):.2f}  short "
            f"{(short_margin[i] / sl if sl else float('nan')):.2f}\n"
            f"     margin level {margin_level[i]:.2f}%   (min in +/-30min: {wmin:.2f}%)")
    text = "[stop-out probe]\n" + "\n".join(out) + "\n"
    if _SO_PROBE_OUT:
        with open(_SO_PROBE_OUT, "a", encoding="utf-8") as fh:
            fh.write(text)
    else:
        print(text)


def detect_stop_out(
    times: np.ndarray,
    deposit: float,
    long_pnl_curve: list[tuple[object, float]],
    long_margin_curve: list[tuple[object, float]],
    short_pnl_curve: list[tuple[object, float]],
    short_margin_curve: list[tuple[object, float]],
    long_cycles: list | None = None,
    short_cycles: list | None = None,
    stop_out_level_percent: float = MARGIN_SO_SO_DEFAULT,
    use_ledger_sweep: bool = False,
) -> StopOutBreach | None:
    """Returns the FIRST tick (if any) where combined margin level (100 *
    equity / used margin, both directions summed - see module docstring for
    why additive, not netted) drops to or below stop_out_level_percent.
    None if the config never breaches it across the whole run.

    long_cycles/short_cycles (each engine's own .cycles, closed cycles only
    matter): equity is the RUNNING account balance (deposit plus every
    already-closed cycle's realized profit, both sides merged) plus the
    currently open basket(s)' floating PnL - NOT a flat deposit. Omitting
    these treats deposit as constant for the whole run, which
    UNDERESTIMATES equity (and so reports stop-out breaches too early)
    for any config that banked real profit before running into trouble -
    confirmed by a real discrepancy: an early version of this function
    without realized-profit tracking detected a breach in April 2025 for a
    config whose real MT5 Tester pass didn't actually get stopped out until
    June 2025, by which point ~$11,600 of realized profit (not reflected in
    a flat $10,000 deposit) had already raised its true balance well above
    what the flat-deposit model assumed.

    times should be the full tick timeline both engines were run against
    (each curve is aligned to it by forward-fill, not by position - see
    forward_fill_series).

    use_ledger_sweep (default False): see _realized_balance_curve's
    docstring - not real MT5 behavior, an opt-in "what if profit were
    swept to safety" comparison for later use."""
    long_pnl = forward_fill_series(long_pnl_curve, times)
    short_pnl = forward_fill_series(short_pnl_curve, times)

    all_cycles = list(long_cycles or []) + list(short_cycles or [])
    balance_curve = _realized_balance_curve(deposit, all_cycles, use_ledger_sweep=use_ledger_sweep)
    balance_curve[0] = (times[0], balance_curve[0][1])  # anchor the placeholder to the run's actual start
    realized_balance = forward_fill_series(balance_curve, times)

    combined_equity = realized_balance + long_pnl + short_pnl

    long_margin = forward_fill_series(long_margin_curve, times)
    short_margin = forward_fill_series(short_margin_curve, times)
    combined_margin = long_margin + short_margin

    no_position = combined_margin <= 0
    with np.errstate(divide="ignore", invalid="ignore"):
        margin_level = np.where(no_position, np.inf, 100.0 * combined_equity / combined_margin)

    if _SO_PROBE:
        _probe_dump(times, realized_balance, long_pnl, short_pnl, combined_equity,
                    long_margin, short_margin, combined_margin, margin_level,
                    stop_out_level_percent)

    breach_mask = margin_level <= stop_out_level_percent
    if not breach_mask.any():
        return None

    idx = int(np.argmax(breach_mask))
    return StopOutBreach(
        time=times[idx],
        combined_equity_usd=float(combined_equity[idx]),
        combined_margin_usd=float(combined_margin[idx]),
        margin_level_percent=float(margin_level[idx]),
    )


def ffill_indices(sparse_t: np.ndarray, chunk_times: np.ndarray) -> np.ndarray:
    """np.searchsorted(sparse_t, chunk_times, side="right") - 1, computed by
    the inverse search: sparse_t is a handful of change points while
    chunk_times is millions of (sorted) ticks, so querying WITH the small
    array and spreading counts via bincount/cumsum is O(n + s log n)
    instead of O(n log s) with per-element dispatch - the direct form was
    ~20% of a whole worker pass across the streaming consumers (py-spy
    2026-07-08). Returns -1 where no change point is at or before the tick."""
    m = len(chunk_times)
    pos = np.searchsorted(chunk_times, sparse_t, side="left")
    return np.cumsum(np.bincount(pos, minlength=m + 1)[:m]) - 1


def side_floating_chunk(engine, times: np.ndarray, lo: int, hi: int) -> np.ndarray:
    """One side's forward-filled floating P&L for ticks [lo, hi): the
    segment fast path when the engine ran through the 2B recorder, else
    (engine is None, or its run() was mocked/never called - several tests
    do exactly that) the legacy time-based forward fill of whatever dense
    curve it has. Both paths return identical values."""
    if engine is None:
        return np.zeros(hi - lo)
    seg = getattr(engine, "floating_segments", None)
    if seg is not None and getattr(seg, "_frozen", False):
        return engine.ffill_floating(lo, hi)
    return forward_fill_series(engine.floating_pnl_curve, times[lo:hi])


def side_floating_at(engine, t) -> float:
    """One side's floating P&L at time t (ffill semantics) - segment fast
    path with the same legacy fallback as side_floating_chunk."""
    if engine is None:
        return 0.0
    seg = getattr(engine, "floating_segments", None)
    if seg is not None and getattr(seg, "_frozen", False):
        return engine.floating_at_time(t)
    return _floating_pnl_at(engine.floating_pnl_curve, t)


def detect_stop_out_streaming(
    times: np.ndarray,
    deposit: float,
    long_engine,
    short_engine,
    long_cycles: list | None = None,
    short_cycles: list | None = None,
    stop_out_level_percent: float = MARGIN_SO_SO_DEFAULT,
    use_ledger_sweep: bool = False,
    chunk: int = 2_000_000,
    conv_day_scaling: bool = False,
) -> StopOutBreach | None:
    """detect_stop_out() computed in fixed-size chunks straight off the
    engines' segment curves (speed step 2B): identical per-tick values
    (FloatingSegments.ffill_values reproduces forward_fill_series
    bit-exactly; margin/balance forward-fills replicated with the same
    clip semantics; same expression order for equity and margin_level), so
    the detected breach - or its absence - is BIT-IDENTICAL to the legacy
    full-array path, without ever allocating the ~7 full-tick-length
    arrays that path needed. Early-exits at the first breaching chunk.

    conv_day_scaling (core #108 UPDATE 37): scale the STATIC-marked floating
    and margin by each engine's per-day conversion factor (TickGridEngine.
    _conv_day_factor - contemporaneous rate over static contract), so the
    margin level compares like units. The caller must enable this ONLY when
    the realized-balance side is contemporaneous too (--conversion-mode fast
    re-values cycles at close rates BEFORE this detector runs); with static
    cycle valuation the static marks are the CONSISTENT choice and scaling
    would re-mix units. Measured on NZDCHF_s1 at MT5's own stop-out instant
    (2024-08-05 07:27, MT5 level 1.2%): static marks read -48.6%, the same
    state re-marked at the day's true rate reads ~-3% - the static CHF rate
    (+5% over Aug-2024's) was the whole discrepancy. Margin scales by ONE
    per-symbol factor (the sides' factors differ only by the conversion
    pair's bid/ask spread, ~1e-4): the hedged combination is homogeneous in
    its monetary inputs, so scaling after it equals scaling every input."""
    n = len(times)
    if n == 0:
        return None

    all_cycles = list(long_cycles or []) + list(short_cycles or [])
    balance_curve = _realized_balance_curve(deposit, all_cycles, use_ledger_sweep=use_ledger_sweep)
    balance_curve[0] = (times[0], balance_curve[0][1])
    bal_times = np.array([t for t, _ in balance_curve], dtype=times.dtype)
    bal_values = np.array([v for _, v in balance_curve], dtype=np.float64)

    def _margin_arrays(engine):
        if engine is None:
            return np.empty(0, dtype=times.dtype), np.empty(0, dtype=np.float64)
        return curve_arrays(engine.margin_curve)

    lm_t, lm_v = _margin_arrays(long_engine)
    sm_t, sm_v = _margin_arrays(short_engine)

    def _lot_arrays(engine):
        curve = getattr(engine, "lot_curve", None) if engine is not None else None
        if curve is None:
            return np.empty(0, dtype=times.dtype), np.empty(0, dtype=np.float64)
        return curve_arrays(curve)

    ll_t, ll_v = _lot_arrays(long_engine)
    sl_t, sl_v = _lot_arrays(short_engine)
    # Hedged combination needs BOTH sides' lots and the symbol's margin
    # parameters. A single-sided run (one engine None/empty) is unaffected by
    # the rule anyway - the overlap is zero and hedged == additive there.
    hedged_params = _hedged_params(long_engine, short_engine)
    use_hedged = hedged_params is not None and len(ll_t) > 0 and len(sl_t) > 0

    def _ffill(sparse_t, sparse_v, chunk_times):
        if len(sparse_t) == 0:
            return np.zeros(len(chunk_times))
        idx = np.clip(ffill_indices(sparse_t, chunk_times), 0, len(sparse_v) - 1)
        return sparse_v[idx]

    def _day_factor_chunk(engine, t_chunk):
        """Per-tick conversion-factor array for one chunk, or None when the
        engine has no conversion feed (factor 1.0). Bucketed per calendar
        day - or per HOUR under the engine's conv_mark_hourly flag (core
        #108 UPDATE 49): the granularity must match _conv_day_factor's own
        keying so this detector marks at the same instants the guard walk
        does. Factors are computed once per unique bucket."""
        if engine is None or getattr(engine, "_swap_rate_at", None) is None:
            return None
        hourly = getattr(getattr(engine, "settings", None), "conv_mark_hourly", False)
        bucket_ns = 3_600_000_000_000 if hourly else 86_400_000_000_000
        buckets = t_chunk.view("i8") // bucket_ns
        uniq = np.unique(buckets)
        # DIRECT rate computation, NOT engine._conv_day_factor (U50): the
        # stop-out equity mark is the TERMINAL'S OWN live accounting and must
        # stay contemporaneous even when guard_conv_frozen replicates the
        # EA's frozen tick_value for the guard measure - two genuinely
        # different layers of the real system.
        contract = engine.contract_size
        vals = np.array([float(engine._swap_rate_at(
            np.datetime64(int(b * bucket_ns), "ns"))) / contract for b in uniq])
        return vals[np.searchsorted(uniq, buckets)]

    for lo in range(0, n, chunk):
        hi = min(lo + chunk, n)
        t_chunk = times[lo:hi]

        long_pnl = side_floating_chunk(long_engine, times, lo, hi)
        short_pnl = side_floating_chunk(short_engine, times, lo, hi)
        f_long = f_short = None
        if conv_day_scaling:
            f_long = _day_factor_chunk(long_engine, t_chunk)
            f_short = _day_factor_chunk(short_engine, t_chunk)
            if f_long is not None:
                long_pnl = long_pnl * f_long
            if f_short is not None:
                short_pnl = short_pnl * f_short
        realized_balance = _ffill(bal_times, bal_values, t_chunk)
        combined_equity = realized_balance + long_pnl + short_pnl

        long_margin = _ffill(lm_t, lm_v, t_chunk)
        short_margin = _ffill(sm_t, sm_v, t_chunk)
        if use_hedged:
            contract, mh, lev = hedged_params
            # margin_curve holds sum(lot*open_price)*contract/leverage, so the
            # lot-weighted price sum the rule wants is margin*leverage/contract
            k = lev / contract
            combined_margin = hedged_used_margin(
                _ffill(ll_t, ll_v, t_chunk), long_margin * k,
                _ffill(sl_t, sl_v, t_chunk), short_margin * k,
                contract, mh, lev)
        else:
            combined_margin = long_margin + short_margin

        if conv_day_scaling:
            # ONE per-symbol factor for margin (see the docstring): the hedged
            # combination is homogeneous in its monetary inputs, so scaling
            # the combined result equals scaling every input consistently.
            f_m = f_long if f_long is not None else f_short
            if f_m is not None:
                combined_margin = combined_margin * f_m

        no_position = combined_margin <= 0
        with np.errstate(divide="ignore", invalid="ignore"):
            margin_level = np.where(no_position, np.inf, 100.0 * combined_equity / combined_margin)

        if _SO_PROBE:
            _probe_dump(t_chunk, realized_balance, long_pnl, short_pnl, combined_equity,
                        long_margin, short_margin, combined_margin, margin_level,
                        stop_out_level_percent,
                        _ffill(ll_t, ll_v, t_chunk), _ffill(sl_t, sl_v, t_chunk),
                        use_hedged)

        breach_mask = margin_level <= stop_out_level_percent
        if breach_mask.any():
            k = int(np.argmax(breach_mask))
            return StopOutBreach(
                time=t_chunk[k],
                combined_equity_usd=float(combined_equity[k]),
                combined_margin_usd=float(combined_margin[k]),
                margin_level_percent=float(margin_level[k]),
            )
    return None


def _floating_pnl_at(curve, time) -> float:
    times, values = curve_arrays(curve)
    if len(times) == 0:
        return 0.0
    idx = int(np.searchsorted(times, time, side="right")) - 1
    if idx < 0:
        return 0.0
    return float(values[idx])


def truncate_cycles_at_breach(
    breach: StopOutBreach,
    cycles: list[GridCycleResult],
    pnl_curve: list[tuple[object, float]] | None = None,
    value_at=None,
) -> list[GridCycleResult]:
    """What one side's cycle list looks like in reality, given the account
    was destroyed at breach.time: cycles that fully closed before the
    breach are untouched (already real history); any cycle straddling it
    (opened before, still open or closing after) is force-closed AT
    breach.time with profit read from pnl_curve at that exact moment -
    the account's own broker-imposed stop-out would have closed it then,
    not whenever this config's UNCONSTRAINED run happened to close it;
    cycles that only opened at/after breach.time are dropped entirely
    (a destroyed account can't open new trades).

    Caveat: a force-closed cycle's `levels` count is left at whatever the
    unconstrained run's cycle shows, which may include level-adds that
    happened AFTER breach.time in that run (which wouldn't really have
    happened) - profit is exact (read from the real floating-PnL curve at
    the real breach moment), levels is a close-enough approximation, not
    reconstructed level-by-level (GridCycleResult doesn't retain each
    order's own open time).

    value_at (optional): a callable time -> float used instead of reading
    pnl_curve - the segment-based engines (speed step 2B) pass
    engine.floating_at_time so no dense curve is ever materialized; the
    two read paths return identical values (see FloatingSegments)."""
    read_pnl = value_at if value_at is not None else (lambda t: _floating_pnl_at(pnl_curve, t))
    result = []
    for c in cycles:
        if c.open_time >= breach.time:
            continue
        if c.closed and c.close_time is not None and c.close_time <= breach.time:
            result.append(c)
            continue
        result.append(replace(
            c, close_time=breach.time, closed=True,
            profit=read_pnl(breach.time),
            lifetime_hours=float((breach.time - c.open_time) / np.timedelta64(1, "h")),
        ))
    return result


@dataclass
class StopOutOutcome:
    stopped_out: bool
    breach_time: object | None
    active_balance_at_breach: float
    withdrawn_profit_at_breach: float

    @property
    def total_safe_wealth(self) -> float:
        """What survives regardless of what the stop-out does to the
        active trading balance - 0 in normal mode (nothing was ever swept
        out of harm's way), the full withdrawn_profit in ledger/piggy-bank
        mode."""
        return self.withdrawn_profit_at_breach


def stop_out_outcome(
    breach: StopOutBreach | None,
    deposit: float,
    long_cycles: list[GridCycleResult],
    short_cycles: list[GridCycleResult],
    use_ledger_sweep: bool = False,
) -> StopOutOutcome:
    """The user's 2026-07-06 point: in ledger/piggy-bank mode, a stop-out
    only destroys the ACTIVE trading balance - profit already swept to
    withdrawn_profit before the breach is safe, it was never exposed to
    the position(s) that got liquidated. Reporting "stopped out, lost
    everything" without this distinction is misleading in piggy-bank mode:
    the honest framing is "stopped out; active trading balance wiped, but
    $X was already banked safely beforehand"."""
    if breach is None:
        return StopOutOutcome(
            stopped_out=False, breach_time=None,
            active_balance_at_breach=deposit, withdrawn_profit_at_breach=0.0,
        )

    all_cycles = list(long_cycles or []) + list(short_cycles or [])
    closed_before = sorted(
        (c for c in all_cycles if c.closed and c.close_time is not None and c.close_time <= breach.time),
        key=lambda c: c.close_time,
    )

    mode = _ledger_mode(use_ledger_sweep)
    if mode == "none":
        balance = deposit + sum(c.profit for c in closed_before)
        return StopOutOutcome(
            stopped_out=True, breach_time=breach.time,
            active_balance_at_breach=balance, withdrawn_profit_at_breach=0.0,
        )

    fn = ledger.run_ledger if mode == "sweep" else ledger.run_withdrawal
    steps = fn(closed_before, reference_deposit=deposit)
    if not steps:
        return StopOutOutcome(
            stopped_out=True, breach_time=breach.time,
            active_balance_at_breach=deposit, withdrawn_profit_at_breach=0.0,
        )

    last = steps[-1]
    return StopOutOutcome(
        stopped_out=True, breach_time=breach.time,
        active_balance_at_breach=last.active_balance, withdrawn_profit_at_breach=last.withdrawn_profit,
    )
