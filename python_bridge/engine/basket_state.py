"""CARRY-OVER: a portable, human-readable snapshot of what a side is still
holding at the end of a run, so the NEXT run can start from it instead of
from a flat account (T-221 п.1, 07.09.2026).

Why this exists, and why it is not engine/checkpoint.py
------------------------------------------------------
Every walk-forward fold starts flat: the engine opens its first basket on
the first tick it likes and, after the 21-day grace, whatever is still open
is liquidated at market (python_bridge/report.py's net_profit_liquidation)
and the sub-period tables charge a basket to its BIRTH month
(report.compute_sub_periods). A live account does none of that - it carries
its open baskets across the quarter boundary, both their burden and their
resolution. For a grid bot that is the single largest structural difference
between a walk-forward and live trading, larger than the selection cut it
is usually argued about.

engine/checkpoint.py already carries an engine across a window boundary and
is PROVEN bit-exact (scripts/verify_checkpoint_resume.py, real ticks,
through the real CLI). It does it by pickling the ENTIRE engine __dict__.
That is the right tool for "extend this card's window by a month with the
same code" and the wrong one for carry-over:

  * a pickle is opaque - a walk-forward cannot print what fold 3 inherited,
    a report cannot show it, and a human cannot check it against a broker
    statement;
  * a pickle is version-locked to the exact engine classes that wrote it
    (checkpoint.py says so itself: "treat checkpoints as short-lived, not
    an archival format"), while a fold chain wants to survive a code edit
    between folds;
  * a pickle carries per-run derived arrays and caches nobody wants to
    move, and it cannot be produced from a BROKER BOOK - which is the other
    thing this state is for (seed a backtest from the positions a live
    account actually holds).

So this module writes JSON: per side the open orders and pending rungs, the
handful of scalars a basket needs to keep trading, and the schedule cursor's
position. Everything else is either derivable (TP caches, memos, the
minute-keyed gate caches) or per-run output (cycles, curves) and is
deliberately NOT carried - see _DERIVED_RESET.

Reuse, not a second adoption path
---------------------------------
Rebuilding a basket from a list of open orders already exists in the LIVE
layer: live/reconcile.py's adopt_position() ("cold_adopt rebuilds the grid
from the broker book", matrix A14). apply_side_state() calls THAT function
per order rather than re-implementing the Order construction and the
first-order bookkeeping. It then overwrites the two things adoption cannot
know from a broker book but a backtest boundary does know: the order's own
`lvl` (adoption renumbers 1..N; a real basket can carry HOLES - see
tick_core._next_level's docstring on the ~40-rebuild GBPJPY case) and
`open_contract_size` (the entry-deal commission is locked in at the rate AT
ENTRY, ENGINE_PARITY §8.3 - the continuation's contract_size is a different
number for a cross pair).

What "honours it" means per engine path
---------------------------------------
apply_side_state() only sets attributes; what makes the FIRST tick of the
continuation behave like the (k+1)-th tick of a continuous run is the
`resume` flag each driver already has (or, for the reference engine and the
interleaved driver, that this task added):

  * fast single side  - VectorizedTickGridEngine.run(ticks, resume=True)
  * reference (slow)  - TickGridEngine.run(ticks, resume=True)   [added T-221]
  * interleaved       - run_interleaved_fast(..., resume=True)   [added T-221]

All three funnel into the same two decisions: (a) the run's first tick must
trade on the settings the schedule row ALREADY REACHED produced, not on
bridge_replay's native-EA-attach defaults, and (b) the daily-close crossing
check must compare against the previous run's LAST tick, not against this
run's first one.

NOT carried, on purpose (name them, do not hide them)
-----------------------------------------------------
  * gate_denials / minlot_fallback_count / zero_volume_orders_refused /
    min_margin_level_percent - per-run diagnostics. A chain sums them by
    adding the runs' payloads, not by double counting inside the engine.
  * floating_pnl_curve / margin_curve / lot_curve / cycles - per-run output.
  * the schedule ROWS themselves. Like a checkpoint, this state is only
    valid against rows rebuilt from the SAME anchor - meta carries
    `schedule_date_from` and supervisor_worker honours it exactly the way
    it honours a checkpoint's (ADX/vol_ratio are recursively smoothed, so
    a continuation that rebuilds rows from its own lookback trades a
    different schedule - the 185-vs-150-trades failure of 2026-07-17).
  * the CURVES - floating_pnl_curve, margin_curve, lot_curve. A continuation
    starts its own, correctly anchored on the inherited basket (both drivers
    call _record_margin on the run's first tick), but they cover THAT fold's
    window only. So a chained fold's post-hoc stop-out detection
    (engine/stop_out.py) and its equity metrics answer "within this fold",
    not "since the chain began" - the caller that wants an account-level
    answer has to concatenate the folds' curves itself. Say it out loud
    rather than let a per-fold drawdown be read as the account's.
"""
from __future__ import annotations

import json

import numpy as np

STATE_FORMAT = 1

# Per-run OUTPUT and DERIVED state a continuation rebuilds for itself. Listed
# for the reader, and asserted by tests/test_t221_carry_over.py so a new
# engine field cannot join this set silently.
_DERIVED_RESET = (
    "cycles", "floating_pnl_curve", "margin_curve", "lot_curve",
    "_tp_ver", "_tp_val", "_stp_ver", "_stp_val",
    "_accrued_costs_cache", "_money_close_cache", "_conv_factor_cache",
    "_tg_first_cache", "_tg_fo_stop_cache", "_tg_add_cache",
    "_fo_filter_cache", "_basket_ver", "_costs_ver",
)

# The 7 fields a bridge_replay row may override (engine/schedule.py's
# _OVERRIDE_FIELDS) - they are EngineSettings attribute names verbatim, which
# is what lets the cursor's ACCUMULATED position be carried as plain values.
_SCHEDULE_CARRY_FIELDS = (
    "open_positions", "open_first_order",
    "grid_step", "take_proffit", "multi_lots_factor", "mult_stop", "max_lot",
)


# --- time encoding ---------------------------------------------------------

def _enc_time(t):
    """datetime64/Timestamp/None -> ISO string or None. str() of a
    datetime64[ns] is loss-free ('2025-02-03T11:22:33.123456789') and
    np.datetime64(s, 'ns') reads it back to the same integer."""
    if t is None:
        return None
    return str(np.datetime64(t, "ns"))


def _dec_time(s):
    if s is None:
        return None
    return np.datetime64(s, "ns")


# --- orders ----------------------------------------------------------------

def _enc_order(o) -> dict:
    return {
        "lvl": int(o.lvl),
        "open_price": float(o.open_price),
        "lot": float(o.lot),
        "open_time": _enc_time(o.open_time),
        "fuse_tp": None if o.fuse_tp is None else float(o.fuse_tp),
        "fuse_sl": None if o.fuse_sl is None else float(o.fuse_sl),
        "open_contract_size": (None if o.open_contract_size is None
                               else float(o.open_contract_size)),
        "ticket": None if o.ticket is None else int(o.ticket),
    }


def _enc_pending(p) -> dict:
    return {
        "lvl": int(p.lvl),
        "price": float(p.price),
        "lot": float(p.lot),
        "tp": None if p.tp is None else float(p.tp),
        "sl": None if p.sl is None else float(p.sl),
        "beyond_tp_line": bool(p.beyond_tp_line),
        "ticket": None if p.ticket is None else int(p.ticket),
    }


def _dec_pending(d):
    from .orders import PendingStop
    return PendingStop(
        lvl=int(d["lvl"]), price=float(d["price"]), lot=float(d["lot"]),
        tp=d.get("tp"), sl=d.get("sl"),
        beyond_tp_line=bool(d.get("beyond_tp_line", False)),
        ticket=d.get("ticket"),
    )


# --- schedule cursor -------------------------------------------------------

def _schedule_carry(engine, last_tick_time) -> dict | None:
    """Where bridge_replay's cursor stands at `last_tick_time`, in a form a
    continuation can seed a FRESH cursor from.

    `next_row` is computed from the tape, not read off the engine: the fast
    engine's _sched_next_row is a watermark advanced only on VISITED ticks
    (its action superset is sparse) and the reference engine keeps no such
    counter at all, so the only source that answers the same way for every
    driver is the schedule's own times against the last tick actually fed.

    `overrides` is the cursor's ACCUMULATED position - the effective values of
    the 7 override fields after every LANDED row. It matters because
    ScheduleCursor applies only the row it lands on (rows jumped over are
    never applied, engine/schedule.py) and a trending kill-switch row carries
    no geometry: re-deriving settings from a fresh cursor at that row would
    drop the geometry the continuous run was still trading and fall back to
    the .set's own inputs.
    """
    sched = getattr(engine, "schedule", None)
    if sched is None or last_tick_time is None:
        return None
    next_row = int(sched.times.searchsorted(np.datetime64(last_tick_time, "ns"),
                                            side="right"))
    cur = engine.settings
    return {
        "next_row": next_row,
        "overrides": {f: _json_scalar(getattr(cur, f)) for f in _SCHEDULE_CARRY_FIELDS},
    }


def _json_scalar(v):
    if isinstance(v, (np.bool_,)):
        return bool(v)
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.floating,)):
        return float(v)
    return v


def seed_resume_cursor(engine, cursor) -> bool:
    """Put a freshly made ScheduleCursor where the continuous run's cursor
    stood at the boundary. Called from each driver's resume branch; returns
    False (leaving the cursor untouched) when this engine carries no
    carry-over schedule position, which is every non-carry-over caller.
    """
    carry = getattr(engine, "_resume_sched_carry", None)
    if not carry or engine.schedule is None:
        return False
    overrides = {k: v for k, v in (carry.get("overrides") or {}).items()
                 if k in _SCHEDULE_CARRY_FIELDS}
    settings = engine.schedule.base_settings.apply_supervisor_overrides(overrides)
    cursor.seed(int(carry["next_row"]) - 1, settings)
    engine.settings = settings
    return True


# --- T-351 partial exit ----------------------------------------------------
#
# The lever keeps FOUR per-basket attributes and every one of them has to
# cross a fold boundary: the drain count (the post-exit take factor reads
# it), the age re-anchor, and the ladder high-water price and level. Lose the
# last two and the continuation re-buys the knees the drain sold, at the
# prices it sold them - the failure would show up as extra trades and a
# smaller floor, i.e. as something that looks like a lucky fold.
#
# The names come from the ENGINE, never from a list kept here.

def _enc_partial_exit(engine) -> dict:
    from .tick_core import PARTIAL_EXIT_STATE_FIELDS
    out = {}
    for name in PARTIAL_EXIT_STATE_FIELDS:
        value = getattr(engine, name)
        key = name[len("_partial_exit_"):]
        # _json_scalar, not the raw value: numpy int64 is not a Python int
        # and json.dump chokes on it (float64 happens to inherit from float,
        # which is exactly the kind of accident that hides the next field)
        out[key] = _enc_time(value) if name.endswith("_time") else _json_scalar(value)
    return out


def _apply_partial_exit(engine, state) -> None:
    from .tick_core import PARTIAL_EXIT_STATE_FIELDS
    payload = state.get("partial_exit") or {}
    for name in PARTIAL_EXIT_STATE_FIELDS:
        key = name[len("_partial_exit_"):]
        if key not in payload:
            # a state written before this lever existed: leave the freshly
            # constructed default in place rather than guess
            continue
        value = payload[key]
        setattr(engine, name,
                _dec_time(value) if name.endswith("_time") else value)


# --- one side --------------------------------------------------------------

def export_side_state(engine, last_tick_time=None) -> dict:
    """JSON-safe snapshot of ONE side (an engine instance IS a side).

    last_tick_time: the last tick actually fed to this engine. Defaults to
    the tape's own last tick (engine._rt_times[-1]) - pass it explicitly only
    when the caller stopped the engine early.
    """
    if last_tick_time is None:
        # recorded by BOTH tape-feeding paths (TickGridEngine._prepare_run,
        # which the interleaved driver also calls, and the fast single-side
        # run() - that one keeps no _rt_times at all, which is how the first
        # version of this returned a null schedule position)
        last_tick_time = getattr(engine, "_last_tick_time", None)
    gates = engine._gates
    retry = engine._pending_ladder_retry
    state = {
        "is_buy": bool(engine.is_buy),
        "last_tick_time": _enc_time(last_tick_time),
        "orders": [_enc_order(o) for o in engine.orders],
        "pending_stops": [_enc_pending(p) for p in engine.pending_stops],
        "pending_ladder_retry": None if retry is None else _enc_pending(retry),
        "basket": {
            "cycle_open_time": _enc_time(engine._cycle_open_time),
            "cycle_base_lot": (None if engine._cycle_base_lot is None
                               else float(engine._cycle_base_lot)),
            "fuse_realized": float(engine._fuse_realized),
            "fuse_closed_count": int(engine._fuse_closed_count),
            "fuse_alive": bool(engine._fuse_alive),
            "tp_invalid_stage": int(engine._tp_invalid_stage),
            "suppress_reopen_once": bool(engine._suppress_reopen_once),
            "last_order_stop_count": int(engine._last_order_stop_count),
            "depth_close_due": bool(engine._depth_close_due),
            "depth_gate_price": (None if engine._depth_gate_price is None
                                 else float(engine._depth_gate_price)),
            "depth_gate_time": _enc_time(engine._depth_gate_time),
        },
        # T-351: the partial-exit lever, through the engine tuple and NOT a
        # hand-written key list. A list here is exactly how a fold loses a
        # lever silently - the carry-over would restore a basket with its
        # ladder floor forgotten, and the continuation would re-buy the very
        # knees the drain sold. Any field ending in _time is encoded as a
        # time, everything else is a plain JSON scalar.
        "partial_exit": _enc_partial_exit(engine),
        "timers": {
            "ct_last_reset_time": _enc_time(engine._ct_last_reset_time),
            "ct_override_active": bool(engine._ct_override_active),
            "ct_first_tick_pending": bool(engine._ct_first_tick_pending),
            "decay_active": bool(engine._decay_active),
            "last_close_time": _enc_time(engine._last_close_time),
            "strong_sleep_until": _enc_time(engine._strong_sleep_until),
            "spread_until": _enc_time(gates.spread_until),
            "vol_until": _enc_time(gates.vol_until),
        },
        "account": {
            "realized_total": float(engine.realized_total),
            "swap_paid": float(engine.swap_paid),
            "commission_paid": float(engine.commission_paid),
            "account_dd_percent": float(engine._account_dd_percent),
            "is_block_work": bool(engine._is_block_work),
            "block_work_by_stop_trade": bool(engine._block_work_by_stop_trade),
            "stopped_out_at": _enc_time(engine.stopped_out_at),
        },
        "schedule": _schedule_carry(engine, last_tick_time),
    }
    # T-465: the per-deal twin of fuse_realized rides along ONLY when the engine
    # prices deals (the fast worker path), so every other state file stays
    # byte-for-byte what it was. None = unknown, and survives as unknown.
    if getattr(engine, "_deal_rate_at", None) is not None:
        frd = getattr(engine, "_fuse_realized_deal", 0.0)
        state["basket"]["fuse_realized_deal"] = None if frd is None else float(frd)
    return state


def apply_side_state(engine, state: dict) -> None:
    """Seed a freshly constructed engine with a previously exported side.

    Call it exactly where load_checkpoint() would be called - after the
    engine is built with the CONTINUATION period's own settings/schedule and
    before run(); then run with resume=True.
    """
    if bool(state.get("is_buy")) != bool(engine.is_buy):
        raise ValueError(
            f"initial state is for the {'buy' if state.get('is_buy') else 'sell'} "
            f"side, engine is {'buy' if engine.is_buy else 'sell'}")
    if engine.orders or engine.pending_stops:
        raise ValueError("apply_side_state onto an engine that already holds "
                         "orders - seed a fresh engine, never a used one")

    # REUSE the live layer's cold-adoption path (see the module docstring):
    # one call per order, in the stored order, exactly as cold_adopt walks a
    # broker book. It builds the Order, bumps _basket_ver and does the
    # first-order bookkeeping; the two fields a broker book cannot carry are
    # restored right after.
    from ..live.reconcile import adopt_position
    for od in state["orders"]:
        adopt_position(engine, od.get("ticket"), float(od["lot"]),
                       float(od["open_price"]), _dec_time(od["open_time"]))
        o = engine.orders[-1]
        o.lvl = int(od["lvl"])                      # holes survive; see _next_level
        o.open_contract_size = od.get("open_contract_size")   # entry-rate commission
        o.fuse_tp = od.get("fuse_tp")
        o.fuse_sl = od.get("fuse_sl")

    engine.pending_stops = [_dec_pending(p) for p in state["pending_stops"]]
    r = state.get("pending_ladder_retry")
    engine._pending_ladder_retry = None if r is None else _dec_pending(r)

    b = state["basket"]
    engine._cycle_open_time = _dec_time(b["cycle_open_time"])
    engine._cycle_base_lot = b["cycle_base_lot"]
    engine._fuse_realized = float(b["fuse_realized"])
    # T-465: the per-deal twin. A state written without it (any static run)
    # knows the chunk money only in static units: zero converts to zero, but a
    # nonzero amount has no deal instants left to price it at - UNKNOWN (None),
    # and that one cycle then reports profit_deal=None instead of a guess.
    if "fuse_realized_deal" in b:
        frd = b["fuse_realized_deal"]
        engine._fuse_realized_deal = None if frd is None else float(frd)
    else:
        engine._fuse_realized_deal = 0.0 if engine._fuse_realized == 0.0 else None
    engine._fuse_closed_count = int(b["fuse_closed_count"])
    engine._fuse_alive = bool(b["fuse_alive"])
    engine._tp_invalid_stage = int(b["tp_invalid_stage"])
    engine._suppress_reopen_once = bool(b["suppress_reopen_once"])
    engine._last_order_stop_count = int(b["last_order_stop_count"])
    engine._depth_close_due = bool(b["depth_close_due"])
    engine._depth_gate_price = b["depth_gate_price"]
    engine._depth_gate_time = _dec_time(b["depth_gate_time"])
    _apply_partial_exit(engine, state)          # T-351, through the tuple

    t = state["timers"]
    ct = _dec_time(t["ct_last_reset_time"])
    engine._ct_last_reset_time = ct
    # the ns twin the no-action path compares on (tick_core.__init__) - both
    # halves or neither, or the ct timer reads a stale reset
    engine._ct_last_reset_ns = None if ct is None else int(ct.astype("datetime64[ns]").view("i8"))
    engine._ct_override_active = bool(t["ct_override_active"])
    engine._ct_first_tick_pending = bool(t["ct_first_tick_pending"])
    engine._decay_active = bool(t["decay_active"])
    engine._last_close_time = _dec_time(t["last_close_time"])
    engine._strong_sleep_until = _dec_time(t["strong_sleep_until"])
    # GateTimers is SHARED between the two sides on the interleaved path
    # (tick_core.GateTimers docstring: file-scope globals in the EA), so both
    # sides write the same two deadlines here - they were the same object at
    # export time too.
    engine._gates.spread_until = _dec_time(t["spread_until"])
    engine._gates.vol_until = _dec_time(t["vol_until"])

    a = state["account"]
    engine.realized_total = float(a["realized_total"])
    engine.swap_paid = float(a["swap_paid"])
    engine.commission_paid = float(a["commission_paid"])
    engine._account_dd_percent = float(a["account_dd_percent"])
    engine._is_block_work = bool(a["is_block_work"])
    engine._block_work_by_stop_trade = bool(a["block_work_by_stop_trade"])
    engine.stopped_out_at = _dec_time(a.get("stopped_out_at"))

    # consumed by each driver's resume branch (see seed_resume_cursor and
    # tick_core._prepare_run): where the schedule cursor stood, and which
    # tick the daily-close crossing must be measured from.
    carry = state.get("schedule")
    engine._resume_sched_carry = carry
    engine._resume_prev_time = _dec_time(state.get("last_tick_time"))
    if carry and getattr(engine, "schedule", None) is not None:
        # the fast engine's own watermark (tick_core_fast._sync_schedule) -
        # set it and clear the dirty flag exactly as load_checkpoint would,
        # so its first-tick sync leaves the seeded settings alone instead of
        # snapping back to bridge_replay's native-attach defaults
        engine._sched_next_row = int(carry["next_row"])
        engine._sched_row_dirty = False


# --- a whole run (both sides) ----------------------------------------------

def export_run_state(engines_by_side: dict, meta: dict | None = None,
                     last_tick_time=None) -> dict:
    return {
        "__basket_state__": STATE_FORMAT,
        "meta": dict(meta or {}),
        "sides": {name: export_side_state(eng, last_tick_time)
                  for name, eng in engines_by_side.items()},
    }


def write_state(path: str, state: dict) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1, sort_keys=False)


def read_state(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        state = json.load(f)
    fmt = state.get("__basket_state__")
    if fmt != STATE_FORMAT:
        raise ValueError(
            f"{path}: basket-state format {fmt!r}, this build writes/reads "
            f"{STATE_FORMAT} - regenerate the state, there is no migration")
    return state


def open_lots(state: dict) -> dict:
    """Summary a caller can print without decoding anything: open lots and
    order count per side. Kept here so every consumer says it the same way."""
    out = {}
    for name, side in (state.get("sides") or {}).items():
        out[name] = {
            "orders": len(side["orders"]),
            "pendings": len(side["pending_stops"]),
            "lots": round(sum(float(o["lot"]) for o in side["orders"]), 4),
        }
    return out
