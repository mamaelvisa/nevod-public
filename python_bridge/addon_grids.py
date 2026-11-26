# -*- coding: utf-8 -*-
"""Hanging grids and add-on grids (user task 2026-07-11) - a TESTER CORE
feature, not a one-off script.

«Висячая сетка» = a cycle that stays open far longer than the strategy's
normal turnover (Старик's «отсидка» regime: 15 knees, the basket TP left
50-70 pips behind the far order, weeks in drawdown). find_hangs() lifts
those episodes out of a finished run's cycle list.

«Добавочная сетка» = a SECOND independent grid launched on the same
account/symbol while the first hangs (Старик's мультиторги; see
knowledge/starik/pair_selection.md#мульти-сетки). The tester models it
with the portfolio driver: two legs over the SAME tick stream, each with
its own GateTimers (два чарта одного бота), the add-on's engines armed
with start_time = the hang detection moment (PLAN_CORE §2 deferred
start). Margins/equity/stop-out are account-wide by construction.

Two-pass methodology (run_addon_experiment):
  pass 1: base run -> find_hangs -> pick an episode
  pass 2: slice the tape around the episode; run BASELINE (main alone)
          and each AddonVariant (main + add-on from detected_time) on the
          shared account; compare survival (min margin level, stop-out),
          closed PnL and the episode cycle's fate.
"""
from __future__ import annotations

import dataclasses
import warnings
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from python_bridge import symbol_spec, tick_cache
from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.orders import GridCycleResult
from python_bridge.engine.portfolio import PortfolioLeg, run_portfolio
from python_bridge.engine.tick_core import GateTimers, TickGridEngine
from python_bridge.set_converter import SetConversion


# --------------------------------------------------------------------------
# pass 1: hang detection
# --------------------------------------------------------------------------

@dataclass
class HangEpisode:
    side: str                       # "short" | "long"
    open_time: object               # np.datetime64
    detected_time: object           # open_time + min_hours (the add-on trigger)
    close_time: object | None       # None = still open at end of test
    levels: int
    lifetime_hours: float
    profit: float
    close_reason: str | None

    def as_dict(self) -> dict:
        return {"side": self.side, "open_time": str(self.open_time),
                "detected_time": str(self.detected_time),
                "close_time": None if self.close_time is None else str(self.close_time),
                "levels": self.levels, "lifetime_hours": round(self.lifetime_hours, 1),
                "profit": round(self.profit, 2), "close_reason": self.close_reason}


def find_hangs(short_cycles: list[GridCycleResult], long_cycles: list[GridCycleResult],
               min_hours: float = 96.0, min_levels: int = 5) -> list[HangEpisode]:
    """Cycles that lived >= min_hours with >= min_levels knees (a 1-knee
    cycle parked over a weekend is turnover, not a hang)."""
    out: list[HangEpisode] = []
    for side, cycles in (("short", short_cycles), ("long", long_cycles)):
        for c in cycles:
            if c.lifetime_hours < min_hours or c.levels < min_levels:
                continue
            detected = (np.datetime64(c.open_time, "ns")
                        + np.timedelta64(int(min_hours * 3600), "s"))
            out.append(HangEpisode(
                side=side, open_time=c.open_time, detected_time=detected,
                close_time=c.close_time if c.closed else None,
                levels=c.levels, lifetime_hours=c.lifetime_hours,
                profit=c.profit, close_reason=c.close_reason))
    out.sort(key=lambda e: -e.lifetime_hours)
    return out


# --------------------------------------------------------------------------
# F2: percentile-based hang threshold (ROADMAP.md, scenario #2) - derive
# find_hangs()'s min_hours PER SET from that set's own history instead of a
# hand-picked constant.
# --------------------------------------------------------------------------

# close_reason values that mean "the strategy's OWN normal closing logic
# ended this cycle" (see engine/orders.py::GridCycleResult's docstring for
# the full vocabulary). Deliberately excludes the forced/truncated reasons
# addon_experiment.py already calls out as "deadly" (stop_out,
# guard_close_all, bite, fuse) and the backtest-boundary artifact
# (end_of_test) - none of those describe how long a cycle NORMALLY takes to
# close, they describe how it got cut short.
CLASSIC_CLOSE_REASONS = frozenset({"tp", "ct_noloss", "daily"})


def _cycle_field(cycle, name):
    """cycles may be live GridCycleResult objects (pass 1's own output) or
    catalog-stored dicts (catalog/store.py's "cycles" schema, written by
    engine/orders.py::cycle_to_dict) - accept either without a translation
    step."""
    return cycle.get(name) if isinstance(cycle, dict) else getattr(cycle, name)


def percentile_hang_threshold(cycles, percentile: float = 80.0,
                              buffer_hours: float = 24.0) -> float:
    """Auto-computed hang-detection threshold (ROADMAP F2 / scenario #2):
    "open the add-on when a hang has run 1 day longer than 80% of that
    set's own classic hangs take to close" - i.e. find_hangs()'s min_hours,
    but derived from the set's OWN history instead of a hand-picked
    constant.

    `cycles` is this set's own historical population (short+long combined;
    typically the very same pass-1 run addon_experiment.py already does
    over the requested window - a fresh reference run IS the "no catalog
    history yet" fallback the ROADMAP entry allows for, so there is no
    separate catalog-query path here). Accepts GridCycleResult objects or
    catalog "cycles" dicts.

    Classic vs hung, for the purposes of THIS percentile (not find_hangs's
    own levels-based heuristic): a cycle is "classic" iff it actually
    closed via the strategy's own logic (close_reason in
    CLASSIC_CLOSE_REASONS - basket take-profit, cost-averaged no-loss, or
    the scheduled daily close), as opposed to being forced out
    (stop_out/guard_close_all/bite/fuse), truncated by the end of the
    backtest window (end_of_test), or still open (closed=False). This is
    deliberately NOT a lifetime_hours cutoff - deriving a duration
    threshold FROM a duration cutoff would be circular - and deliberately
    does not filter by knee count either: a short, few-level cycle that
    closed normally is still valid evidence of "how long a classic close
    takes," even though find_hangs()'s own min_levels=5 would ignore it as
    noise when scanning for hangs. Cycles with close_reason=None that ARE
    closed (legacy catalog documents written before 2026-07-10, or a
    caller's own open-snapshot bookkeeping) are excluded too: without the
    reason we cannot tell a normal close from a forced one, so they cannot
    safely count as "classic".

    Returns the buffer_hours-padded percentile in hours. Raises ValueError
    if no classic cycles are found (e.g. a fresh set with too short a
    window, or a set that hangs on essentially every cycle) - callers
    should fall back to a fixed --min-hours in that case rather than
    silently picking an arbitrary threshold."""
    durations = [_cycle_field(c, "lifetime_hours") for c in cycles
                if _cycle_field(c, "closed")
                and _cycle_field(c, "close_reason") in CLASSIC_CLOSE_REASONS]
    if not durations:
        raise ValueError(
            "percentile_hang_threshold: no classic (normally-closed) cycles in "
            "the given population - cannot derive a percentile threshold; fall "
            "back to a fixed --min-hours")
    return float(np.percentile(durations, percentile) + buffer_hours)


# --------------------------------------------------------------------------
# engine factory (shared by pass 1/2; report module reuses it)
# --------------------------------------------------------------------------

def candle_bars_from_ticks(ticks, tf_minutes: int) -> pd.DataFrame:
    """OHLC bars of the candle-filter timeframe resampled from tick BIDs.

    FALLBACK ONLY since core #108 (2026-07-22) - prefer resolve_filter_bars().
    The Tester does build its bars this way from the ticks it replays (probe-
    verified: bar close == last tick bid, 1428/1428 bit-exact), but OUR copy
    of those ticks is not bit-identical to its: copy_ticks_range hands out
    decimal-clean doubles while the Tester's stream carries values one ulp
    off on ~2.7% of ticks. Rebuilding from the clean copy therefore produces
    bars the EA never saw, and since the EA compares INTEGER points a single
    ulp becomes a whole point at an exact boundary - one such flip cost
    AUDNZD_s4 its entire year. Pure numpy so it accepts both real DataFrames
    and the mmap tick frame (whose columns lack .dt)."""
    t = np.asarray(ticks["time"].values if hasattr(ticks["time"], "values")
                   else ticks["time"]).astype("datetime64[ns]")
    bid = np.asarray(ticks["bid"].values if hasattr(ticks["bid"], "values")
                     else ticks["bid"], dtype=np.float64)
    step_ns = np.int64(tf_minutes) * 60_000_000_000
    keys = t.view("i8") // step_ns
    change = np.flatnonzero(np.diff(keys)) + 1
    starts = np.concatenate([[0], change])
    ends = np.concatenate([change, [len(keys)]])
    return pd.DataFrame({
        "time": (keys[starts] * step_ns).astype("datetime64[ns]"),
        "open": bid[starts],
        "high": np.maximum.reduceat(bid, starts),
        "low": np.minimum.reduceat(bid, starts),
        "close": bid[ends - 1],
    })


def candle_bars_from_m1(m1: pd.DataFrame, tf_minutes: int) -> pd.DataFrame:
    """The filter timeframe's bars derived from MT5's OWN M1 series - the
    series the EA actually reads through CopyOpen/CopyClose.

    Deriving upward is exact, not another reconstruction: first open, last
    close, max high, min low over the bucket, verified BIT-IDENTICAL against
    MT5's own M5 series (75,281/75,281 bars, all four fields, GBPAUD year),
    so one cached M1 series serves every filter timeframe the sets use
    (M1/M5/M15/M30/H1). `time` may arrive as epoch seconds (mt5_feed leaves
    it raw) or as datetime64 - both are accepted."""
    t = np.asarray(m1["time"].values if hasattr(m1["time"], "values") else m1["time"])
    if np.issubdtype(t.dtype, np.datetime64):
        t_ns = t.astype("datetime64[ns]").view("i8")
    else:
        t_ns = t.astype(np.int64) * 1_000_000_000
    o = np.asarray(m1["open"], dtype=np.float64)
    h = np.asarray(m1["high"], dtype=np.float64)
    lo = np.asarray(m1["low"], dtype=np.float64)
    c = np.asarray(m1["close"], dtype=np.float64)

    step_ns = np.int64(tf_minutes) * 60_000_000_000
    keys = t_ns // step_ns
    change = np.flatnonzero(np.diff(keys)) + 1
    starts = np.concatenate([[0], change])
    ends = np.concatenate([change, [len(keys)]])
    return pd.DataFrame({
        "time": (keys[starts] * step_ns).astype("datetime64[ns]"),
        "open": o[starts],
        "high": np.maximum.reduceat(h, starts),
        "low": np.minimum.reduceat(lo, starts),
        "close": c[ends - 1],
    })


# DO NOT re-add a bar-normalization step here (reverted core #108 UPDATE 33).
# The premise "MT5 stores every M1 bar's OHLC as NormalizeDouble(value, Digits)"
# is FALSE: a bar's close is the last tick's raw bid of the minute, stored
# bit-for-bit, NOT rounded to the symbol's digits. Some are clean decimals
# (EURUSD 2025-01-02 10:22 close = 1.03530, which made np.round look correct on
# that one symbol), but many are not - AUDNZD 2024-07-01 17:17 close is the
# tester's own 1.0950199999999999 (bits ...468), and np.round(x,5) pushes it ONE
# ULP UP to 1.09502 (bits ...469). That flips the merged-candle size from 40 to
# 39 points and its op_stop grid cascaded 711 -> 1582 (job's true value 711, MT5
# 704). The rate series from load_or_fetch_rates already IS the tester's exact
# CopyOpen/CopyClose bars; use it verbatim. If a symbol's rate cache is ever
# found ulp-off from a fresh flea_probe bar dump, that is a cache-vintage bug to
# fix at the source, not something np.round can correct (it rounds to clean
# decimals, which is a DIFFERENT double from the tester's stored bid).


def resolve_filter_bars(symbol: str, tf_minutes: int, date_from, date_to,
                        ticks=None, *, require_cache: bool = False,
                        cache_kwargs: dict | None = None) -> pd.DataFrame:
    """The first-order candle filter's bars: MT5's own M1 series when it is
    available, a tick rebuild (loudly) when it is not.

    The fallback exists because the rates cache is a NEW requirement for a
    path that used to need ticks alone - a remote worker running with
    require_cache=True, or any test tape with no MT5 behind it, must keep
    working rather than fail the whole trial. It is warned about rather than
    silent: a run on tick-rebuilt bars can differ from the EA by a whole
    point at a gate boundary (core #108 UPDATE 16), so a campaign that
    silently took this path would be quietly less faithful than one that
    did not."""
    if date_from is None or date_to is None:
        # ad-hoc callers (scripts, dual-run probes) hold a tape and no window;
        # deriving it from the tape keeps them on the right source instead of
        # keeping a second, less faithful code path alive for them
        if ticks is None:
            raise ValueError("resolve_filter_bars needs either a window or a tick tape")
        t = np.asarray(ticks["time"].values if hasattr(ticks["time"], "values") else ticks["time"])
        date_from = date_from or pd.Timestamp(t[0]).to_pydatetime()
        date_to = date_to or pd.Timestamp(t[-1]).to_pydatetime()

    kw = dict(cache_kwargs or {})
    if require_cache:
        kw["require_cache"] = True
    try:
        m1 = tick_cache.load_or_fetch_rates(symbol, "M1", date_from, date_to, **kw)
        if m1 is None or not len(m1):
            raise ValueError("M1 rates came back empty")
        return candle_bars_from_m1(m1, tf_minutes)
    except Exception as exc:
        if ticks is None:
            raise
        warnings.warn(
            f"candle filter falling back to TICK-REBUILT bars for {symbol} "
            f"({type(exc).__name__}: {exc}) - MT5's own M1 series was not "
            f"available. Gate decisions at exact boundaries may differ from "
            f"the EA by one point; see CORE_LOG #108 UPDATE 16.",
            RuntimeWarning, stacklevel=2)
        return candle_bars_from_ticks(ticks, tf_minutes=tf_minutes)


def make_engine_pair(conv: SetConversion, symbol: str, *, leverage: int = 500,
                     costs: bool = True, start_time=None, overrides: dict | None = None,
                     sides: str = "both", final_stop_trading=None,
                     collect_float_curve: bool = False,
                     first_order_bars: pd.DataFrame | None = None,
                     native_units: bool = False):
    """(short_engine, long_engine) with ONE shared GateTimers - exactly one
    EA chart. `overrides` = EngineSettings replaces applied to BOTH sides;
    `sides` gates first orders: "sell"/"buy" keeps the other side from ever
    opening cycles (open_first_order=False), matching the EA's TradeSell/
    TradeBuy master switches. native_units=True builds the engines in the
    PROFIT-CURRENCY contract units - mandatory for portfolio legs driven
    with a ConversionFeed (the driver re-marks to USD continuously)."""
    spec = symbol_spec.load(symbol)
    pip_size = tick_cache.load_pip_size(symbol)
    gates = GateTimers()
    over = dict(overrides or {})
    if final_stop_trading is not None:
        over["final_stop_trading"] = np.datetime64(final_stop_trading)

    def make(is_buy: bool):
        base = conv.long_settings if is_buy else conv.short_settings
        side_over = dict(over)
        if sides == "sell" and is_buy:
            side_over["open_first_order"] = False
        if sides == "buy" and not is_buy:
            side_over["open_first_order"] = False
        settings = dataclasses.replace(base, **side_over)
        kw = {}
        if costs:
            kw["swap_settings"] = spec.swap_settings()
            kw["commission_settings"] = spec.commission_settings()
        extra = {} if symbol == "EURUSD" else {"point_size": spec.point}
        contract = spec.contract_size if native_units else spec.usd_per_unit_per_lot
        # slow reference engine: the portfolio driver is per-tick anyway,
        # and deferred start_time is (deliberately) refused by the fast
        # engines (PLAN_CORE §2)
        return TickGridEngine(
            settings, pip_size=pip_size, contract_size=contract,
            is_buy=is_buy, delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
            account_leverage=leverage, shared_gates=gates,
            margin_hedged=spec.margin_hedged or None, start_time=start_time,
            collect_float_curve=collect_float_curve,
            first_order_bars=first_order_bars, **extra, **kw)

    return make(False), make(True)


# --------------------------------------------------------------------------
# pass 2: baseline vs add-on variants on a windowed slice
# --------------------------------------------------------------------------

@dataclass
class AddonVariant:
    """One add-on recipe. overrides are EngineSettings field replaces for
    the ADD-ON grid only (e.g. halved grid_step, flat lots); sides limits
    which direction the add-on may trade."""
    name: str
    overrides: dict = field(default_factory=dict)
    sides: str = "both"


def _slice_ticks(ticks, t_from, t_to) -> pd.DataFrame:
    """Window slice as a REAL DataFrame - accepts both pandas frames and
    the mmap TickArrays shim (which has no .iloc). The slice is small
    (weeks), materializing it is fine."""
    t = np.asarray(ticks["time"].values)
    i0 = int(t.searchsorted(np.datetime64(t_from)))
    i1 = int(t.searchsorted(np.datetime64(t_to)))
    return pd.DataFrame({
        "time": t[i0:i1],
        "bid": np.asarray(ticks["bid"].values[i0:i1], dtype=np.float64),
        "ask": np.asarray(ticks["ask"].values[i0:i1], dtype=np.float64),
    })


def _account_metrics(legs_cycles, engines) -> dict:
    closed_pnl = sum(c.profit for sc, lc in legs_cycles for c in sc + lc if c.closed)
    open_float = sum(c.profit for sc, lc in legs_cycles for c in sc + lc if not c.closed)
    mm = [e.min_margin_level_percent for e in engines if e.min_margin_level_percent is not None]
    return {
        "closed_pnl": round(closed_pnl, 2),
        "open_floating_at_end": round(open_float, 2),
        "min_margin_level_percent": round(min(mm), 1) if mm else None,
        "stopped_out_at": (str(engines[0].stopped_out_at)
                           if engines[0].stopped_out_at is not None else None),
    }


def _episode_fate(short_cycles, long_cycles, episode: HangEpisode) -> dict:
    """Find the episode's cycle in a pass-2 run: the slice shifts gate
    warm-up, so exact open-times drift - take the side's cycle whose open
    time is NEAREST the episode's (must be within a day to count)."""
    cycles = short_cycles if episode.side == "short" else long_cycles
    if not cycles:
        return {"found": False}
    want = np.datetime64(episode.open_time, "ns").astype("int64")
    best = min(cycles, key=lambda c: abs(np.datetime64(c.open_time, "ns").astype("int64") - want))
    off_h = abs(np.datetime64(best.open_time, "ns").astype("int64") - want) / 3.6e12
    if off_h > 24.0:
        return {"found": False}
    return {"found": True, "open_offset_hours": round(off_h, 2), "closed": best.closed,
            "close_time": str(best.close_time) if best.closed else None,
            "levels": best.levels, "profit": round(best.profit, 2),
            "close_reason": best.close_reason}


def run_addon_experiment(
    conv: SetConversion, symbol: str, ticks: pd.DataFrame, episode: HangEpisode,
    variants: list[AddonVariant], *, deposit: float = 10000.0,
    stop_out_level_percent: float | None = 50.0, leverage: int = 500,
    pad_before_days: float = 3.0, pad_after_days: float = 14.0,
    max_days_after_detected: float | None = None,
) -> dict:
    """Baseline (main set alone) vs main+add-on variants, each on the
    slice [episode.open_time - pad_before, episode_end + pad_after] with
    one shared account. max_days_after_detected caps the slice for
    months-long hangs (the add-on's value shows in the first weeks; the
    slow reference engine pays per tick). Returns a JSON-able card."""
    ep_end = episode.close_time if episode.close_time is not None else ticks["time"].values[-1]
    if max_days_after_detected is not None:
        cap = (np.datetime64(episode.detected_time)
               + np.timedelta64(int(max_days_after_detected * 86400), "s"))
        ep_end = min(np.datetime64(ep_end), cap)
    t_from = np.datetime64(episode.open_time) - np.timedelta64(int(pad_before_days * 86400), "s")
    t_to = np.datetime64(ep_end) + np.timedelta64(int(pad_after_days * 86400), "s")
    tape = _slice_ticks(ticks, t_from, t_to)
    if len(tape) == 0:
        raise ValueError("empty slice around the episode")
    bars = (resolve_filter_bars(symbol, conv.candle_filter_tf_minutes, None, None, ticks=tape)
            if conv.short_settings.candles_for_open_first_order else None)

    def run_one(with_addon: AddonVariant | None) -> dict:
        legs = []
        se, le = make_engine_pair(conv, symbol, leverage=leverage, first_order_bars=bars)
        legs.append(PortfolioLeg(symbol=symbol, short_engine=se, long_engine=le,
                                 ticks=tape, account_guards=conv.guards))
        engines = [se, le]
        if with_addon is not None:
            ase, ale = make_engine_pair(
                conv, symbol, leverage=leverage, overrides=with_addon.overrides,
                sides=with_addon.sides, start_time=episode.detected_time,
                first_order_bars=bars)
            legs.append(PortfolioLeg(symbol=symbol, short_engine=ase, long_engine=ale,
                                     ticks=tape, account_guards=conv.guards))
            engines += [ase, ale]
        results = run_portfolio(legs, deposit=deposit,
                                stop_out_level_percent=stop_out_level_percent)
        out = _account_metrics(results, engines)
        out["episode_cycle"] = _episode_fate(*results[0], episode)
        if with_addon is not None:
            asc, alc = results[1]
            addon_closed = [c for c in asc + alc if c.closed]
            out["addon"] = {
                "cycles_closed": len(addon_closed),
                "closed_pnl": round(sum(c.profit for c in addon_closed), 2),
                "open_floating_at_end": round(sum(c.profit for c in asc + alc
                                                  if not c.closed), 2),
            }
        return out

    card = {
        "experiment": "addon_grids", "symbol": symbol,
        "episode": episode.as_dict(),
        "slice": [str(tape['time'].iloc[0]), str(tape['time'].iloc[-1])],
        "deposit": deposit, "leverage": leverage,
        "stop_out_level_percent": stop_out_level_percent,
        "baseline": run_one(None),
        "variants": {},
    }
    base_pnl = card["baseline"]["closed_pnl"] + card["baseline"]["open_floating_at_end"]
    base_mm = card["baseline"]["min_margin_level_percent"]
    for v in variants:
        r = run_one(v)
        total = r["closed_pnl"] + r["open_floating_at_end"]
        r["vs_baseline"] = {
            "pnl_delta": round(total - base_pnl, 2),
            "min_margin_delta": (None if base_mm is None or r["min_margin_level_percent"] is None
                                 else round(r["min_margin_level_percent"] - base_mm, 1)),
        }
        card["variants"][v.name] = r
    return card
