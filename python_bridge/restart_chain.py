# -*- coding: utf-8 -*-
"""B3 (ROADMAP.md): the "death-wish deposit" restart chain - the actual
research question, in the user's own words (ROADMAP.md's B3 entry,
refined 2026-07-11): an aggressive config that makes a lot of money but
also blows the account gets restarted at the SAME base deposit from the
moment it stopped out, repeatedly, with a running TOTAL ledger across every
restart segment. The question this module exists to answer is NOT "does
segment N look profitable" - it is "is the WHOLE repeated-restart scheme
net-positive over many cycles, or does it just look good on any single
lucky run and lose on average". run_restart_chain() reports that verdict
EXPLICITLY (see RestartChainResult.verdict_text / is_net_positive /
cumulative_net_result_usd below), rather than leaving a human to eyeball a
list of segments and do the arithmetic themselves.

Design: run_restart_chain() is engine-agnostic - it takes a caller-supplied
`run_segment` callable (date_from, date_to, deposit) -> SegmentOutcome and
knows nothing about SupervisorConfig, run_one_trial, or run_portfolio. This
keeps the chaining/ledger logic (the part this module actually owns and
that B3's spec requires tests for) testable against a fully scripted fake
callable, independent of real tick data or engine internals - see
tests/test_restart_chain.py. Two reference adapters are provided below
(single_symbol_run_segment / basket_run_segment) that translate the two
existing run shapes in this codebase - loadtest/supervisor_worker.py::
run_one_trial() (single symbol, post-hoc stop-out detection) and
basket_builder.py::build_legs_from_configs() + engine/portfolio.py::
run_portfolio() (basket, NATIVE in-loop stop-out termination) - into the
SegmentOutcome contract this orchestrator consumes. No third convention
exists yet in this codebase for "one caller-supplied run function, pluggable
single-symbol or basket implementation" (deposit_sizing.py had not landed
as of this writing) - this module establishes it; a later B2 (deposit
sizing) should reuse this same adapter shape rather than inventing a
fourth.

Restart mechanics (the "death-wish" premise, ROADMAP.md B3): the deposit is
NOT grown between segments - every restart re-funds the account with the
exact same base `deposit` the chain started with. That is deliberate: B3
tests whether a config can SURVIVE repeated restarts at a fixed bankroll,
not whether compounding eventually bails it out. The next segment always
starts at the previous segment's stop-out breach TIME (not back at the
chain's own date_from) and runs to the chain's overall date_to.

Cumulative ledger, the crux of the honesty requirement: a stop-out is a
REAL realized loss (up to the whole deposit, not "the run just ends") and
must count against the running total exactly like a clean segment's
profit does. Each segment therefore reports `ending_active_balance` (what
the active trading balance was worth at that segment's actual end -
whether that end is a stop-out breach or the chain's own date_to) and
`withdrawn_profit` (piggy banked DURING that segment only, 0.0 unless
ledger-sweep mode is on) - both figures already reflect the segment's own
fresh `deposit`, so summing (ending_active_balance + withdrawn_profit -
deposit) across every segment is exactly the chain's cumulative net
result: total money returned across every attempt, minus total capital
required to fund every attempt. See RestartChainResult below.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Callable, TYPE_CHECKING

if TYPE_CHECKING:
    from .config import SupervisorConfig


@dataclass
class SegmentOutcome:
    """One restart segment's result, already translated into the canonical
    shape this module's orchestrator needs. A `run_segment` callable must
    return exactly this - see single_symbol_run_segment()/basket_run_segment()
    below for the two reference translations from this codebase's actual
    engine-run shapes.

    date_to: the segment's ACTUAL end - the stop-out breach_time if
    stopped_out is True, otherwise whatever date_to the orchestrator asked
    this segment to run to (normally the chain's overall end). NOT
    recomputed by the orchestrator; trusted as given.

    ending_active_balance: the active trading balance's value at date_to,
    ALREADY reflecting this segment's own `deposit` (i.e. this is a level,
    not a delta) - deposit plus every closed cycle's profit (ledger-sweep
    OFF), or deposit plus only the LOSS-side cycles (ledger-sweep ON,
    winning closes swept out to withdrawn_profit instead - see
    engine/ledger.py). On a stop-out this is what a real broker's forced
    liquidation actually left behind (can be near-zero, rarely a small
    positive remainder - it is NOT necessarily exactly 0).

    withdrawn_profit: piggy-bank money swept OUT of harm's way during THIS
    segment only (0.0 whenever ledger-sweep is off, or when it's on but
    nothing ever won before this segment ended) - a running total across
    segments is the orchestrator's job (RestartChainResult), not this
    field's.

    deposit: the base capital THIS segment started fresh with - recorded
    per-segment (not just once on the chain) so segment_net_usd is
    self-contained and doesn't depend on the caller passing a consistent
    value chain-wide, even though the death-wish premise is that it always
    is the same value every restart."""

    date_from: datetime
    date_to: datetime
    deposit: float
    stopped_out: bool
    breach_time: datetime | None
    ending_active_balance: float
    withdrawn_profit: float
    raw: object = None  # optional passthrough (e.g. run_one_trial's full result dict) - never read by the orchestrator

    @property
    def duration_days(self) -> float:
        return (self.date_to - self.date_from) / timedelta(days=1)

    @property
    def segment_net_usd(self) -> float:
        """This segment's own contribution to the chain's cumulative
        ledger: everything it returned (active balance left standing plus
        whatever it banked to piggy) minus the capital it was funded with.
        Negative on a stop-out segment (a real, realized loss - close to
        -deposit, not 0), positive or negative on a clean-finish segment."""
        return (self.ending_active_balance + self.withdrawn_profit) - self.deposit


# What run_restart_chain() asks of a caller-supplied segment runner:
# (segment_date_from, segment_date_to, segment_deposit) -> SegmentOutcome.
# segment_date_to is always the CHAIN's overall date_to (the orchestrator
# never pre-truncates the window itself) - the runner is responsible for
# detecting its own internal stop-out, if any, before that point.
RunSegmentFn = Callable[[datetime, datetime, float], SegmentOutcome]


@dataclass
class RestartChainResult:
    """The full restart chain's outcome, per-segment AND cumulative. Field
    names are deliberately explicit (`cumulative_net_result_usd`,
    `is_net_positive`) so a caller reading this cannot mistake one
    segment's own number for the whole scheme's verdict - that conflation
    is exactly the honesty failure ROADMAP.md's B3 entry calls out."""

    segments: list[SegmentOutcome]
    stop_reason: str  # "clean_finish" | "max_segments_reached" | "degenerate_segment"

    @property
    def num_segments(self) -> int:
        return len(self.segments)

    @property
    def num_restarts(self) -> int:
        """Restarts, not segments - the first segment isn't a "restart" of
        anything, so this is always num_segments - 1 (0 for a chain that
        never stopped out)."""
        return max(0, len(self.segments) - 1)

    @property
    def total_capital_deployed_usd(self) -> float:
        """Sum of every segment's own fresh `deposit` - the total capital
        a human following this death-wish scheme would have had to put up
        across all attempts (deposit * num_segments, under the standard
        same-deposit-every-restart premise)."""
        return sum(s.deposit for s in self.segments)

    @property
    def total_realized_usd(self) -> float:
        """Sum of every segment's ending_active_balance + withdrawn_profit
        - everything that came back out across every attempt, including
        the near-zero remainder a stop-out segment left behind."""
        return sum(s.ending_active_balance + s.withdrawn_profit for s in self.segments)

    @property
    def cumulative_net_result_usd(self) -> float:
        """THE VERDICT NUMBER for the whole restart scheme:
        total_realized_usd - total_capital_deployed_usd. Positive means the
        scheme, run this many times back-to-back at this deposit, returned
        more than it consumed in refunding capital after every stop-out -
        i.e. is net-profitable AS A REPEATED-RESTART STRATEGY, not just on
        whichever single segment happened to look best. Equivalent to
        summing every segment's own segment_net_usd."""
        return self.total_realized_usd - self.total_capital_deployed_usd

    @property
    def is_net_positive(self) -> bool:
        return self.cumulative_net_result_usd > 0.0

    @property
    def verdict_text(self) -> str:
        """One unambiguous sentence for a human/report to quote verbatim -
        deliberately spells out capital deployed vs realized, not just the
        signed delta, so "net positive" can't be misread as "every segment
        won" (it can be net positive with several stop-outs in the chain,
        or net negative despite a strong final segment)."""
        net = self.cumulative_net_result_usd
        label = "NET POSITIVE" if self.is_net_positive else "NET NEGATIVE"
        so_count = sum(1 for s in self.segments if s.stopped_out)
        return (
            f"{label}: restart chain of {self.num_segments} segment(s) "
            f"({self.num_restarts} restart(s), {so_count} stop-out(s), "
            f"stop_reason={self.stop_reason!r}) deployed "
            f"${self.total_capital_deployed_usd:,.2f} total capital "
            f"({self.num_segments} x ${self.segments[0].deposit:,.2f}) and "
            f"realized ${self.total_realized_usd:,.2f} back (active balances "
            f"left standing + piggy banked) => cumulative net "
            f"{'gain' if net >= 0 else 'loss'} of ${abs(net):,.2f} across the "
            f"whole repeated-restart scheme."
        )


def run_restart_chain(
    run_segment: RunSegmentFn,
    date_from: datetime,
    date_to: datetime,
    deposit: float,
    *,
    max_segments: int = 50,
    min_segment_hours: float = 1.0,
) -> RestartChainResult:
    """Drives the restart chain described in this module's docstring:
    segment 1 runs [date_from, date_to]; if it stopped out, segment 2 runs
    [breach_time, date_to] at the SAME `deposit` (not date_from again, not
    a grown balance); repeats until a segment finishes WITHOUT stopping
    out (stop_reason="clean_finish"), or one of the two sane iteration
    guards below fires.

    max_segments: hard count cap - protects against a config that
    genuinely never survives a restart from looping indefinitely. Hitting
    it is reported as stop_reason="max_segments_reached", not a silent
    truncation - the caller sees exactly how many restarts were tried and
    the cumulative verdict as of that point (a real answer: "still losing
    after N restarts", not nothing).

    min_segment_hours: degenerate-length guard - if a NEW segment's own
    span (breach_time to the chain's date_to, before that segment is even
    run) is shorter than this, the chain stops BEFORE running it and
    reports stop_reason="degenerate_segment". This mainly guards against a
    run_segment implementation bug producing near-zero-progress restarts
    (a breach_time that doesn't meaningfully advance past the previous
    segment's start) - max_segments alone would still terminate such a
    loop, but only after burning up to max_segments real engine runs on
    segments too short to mean anything; this catches it immediately."""
    if date_to <= date_from:
        raise ValueError(f"run_restart_chain: date_to ({date_to}) must be after date_from ({date_from})")
    if max_segments < 1:
        raise ValueError(f"run_restart_chain: max_segments must be >= 1, got {max_segments}")

    segments: list[SegmentOutcome] = []
    cursor = date_from
    stop_reason = "max_segments_reached"

    for _ in range(max_segments):
        remaining_hours = (date_to - cursor) / timedelta(hours=1)
        if remaining_hours < min_segment_hours:
            stop_reason = "degenerate_segment"
            break

        outcome = run_segment(cursor, date_to, deposit)
        if outcome.deposit != deposit:
            raise ValueError(
                f"run_restart_chain: run_segment returned deposit={outcome.deposit!r}, "
                f"expected the chain's own deposit={deposit!r} - a segment runner must "
                f"restart at the SAME base deposit every time (the death-wish premise "
                f"this module exists to test), not silently grow/shrink it"
            )
        segments.append(outcome)

        if not outcome.stopped_out:
            stop_reason = "clean_finish"
            break

        if outcome.breach_time is None:
            raise ValueError(
                "run_restart_chain: run_segment reported stopped_out=True but "
                "breach_time=None - a segment runner must supply the breach time "
                "whenever it reports a stop-out, the orchestrator has no other way "
                "to know where the next restart should resume from"
            )
        if outcome.breach_time <= cursor:
            raise ValueError(
                f"run_restart_chain: run_segment reported breach_time={outcome.breach_time!r} "
                f"which does not advance past this segment's own start ({cursor!r}) - "
                f"restarting from it would loop without making any real progress"
            )
        cursor = outcome.breach_time
        # loop continues; stop_reason stays "max_segments_reached" unless
        # a later iteration overwrites it (clean_finish/degenerate_segment)
        # or the for-loop simply exhausts max_segments, in which case that
        # default is exactly correct.

    return RestartChainResult(segments=segments, stop_reason=stop_reason)


# --------------------------------------------------------------------------
# Reference adapters: translate this codebase's two existing run shapes
# (single-symbol run_one_trial, basket build_legs_from_configs+run_portfolio)
# into the SegmentOutcome/RunSegmentFn contract above. Neither is exercised
# by tests/test_restart_chain.py (real engine runs are expensive - see that
# file's own docstring for why the orchestrator tests use a fully scripted
# fake instead); they exist so a caller doesn't have to invent this
# translation themselves for the two run shapes that already exist here.
# --------------------------------------------------------------------------


def _to_pydatetime(t) -> datetime:
    """Normalizes a breach timestamp - numpy.datetime64 (basket path,
    engine.stopped_out_at), or the JSON-safe str(numpy.datetime64) that
    run_one_trial's result dict carries (single-symbol path,
    result["stop_out"]["time"]) - to a plain datetime.datetime, the type
    both run_one_trial's date_from and build_legs_from_configs' date_from
    parameters require. pandas.Timestamp parses both source forms
    identically, so this is one shared helper rather than two ad-hoc
    conversions that could silently drift apart."""
    import pandas as pd
    return pd.Timestamp(t).to_pydatetime()


def _final_ledger_totals(profits: list[float], deposit: float, use_ledger_sweep: bool) -> tuple[float, float]:
    """Final (active_balance, withdrawn_profit) totals for a segment that
    finished WITHOUT a stop-out, computed directly from its closed cycles'
    profits - equivalent to engine/ledger.py::run_ledger()'s own per-cycle
    win/loss-sweep rule, but only the FINAL totals are needed here (not the
    intermediate running steps ledger.run_ledger tracks), and those two
    final sums are order-independent (every winning cycle's full profit
    goes to withdrawn, every non-winning cycle's profit reduces active
    balance, regardless of close order) - so this avoids reconstructing
    GridCycleResult objects just to feed the chronological ledger walk for
    a result only its last row would be read from."""
    if not use_ledger_sweep:
        return deposit + sum(profits), 0.0
    withdrawn = sum(p for p in profits if p > 0)
    active = deposit + sum(p for p in profits if p <= 0)
    return active, withdrawn


def single_symbol_run_segment(
    cfg_dict: dict,
    symbol: str,
    *,
    account_leverage: int = 500,
    stop_out_level_percent: float = 50.0,
    use_ledger_sweep: bool = False,
    grace_period_days: int = 21,
    direction: str = "both",
    enable_costs: bool = False,
    **run_one_trial_kwargs,
) -> RunSegmentFn:
    """Adapts loadtest/supervisor_worker.py::run_one_trial() (single symbol,
    POST-HOC stop-out detection - see that module's own docstring) to the
    RunSegmentFn contract. Always runs with check_stop_out=True,
    truncate_at_stop_out=True regardless of caller kwargs - a restart chain
    is meaningless without both (the whole point is finding out WHEN/IF a
    segment breaches, and reporting the truncated-at-breach reality, not
    the unconstrained run's fictional continuation past it).

    No-breach ending balance is computed from result["cycles"] - which is
    run_one_trial's RAW unconstrained cycle list (raw_cycles, captured
    BEFORE any stop-out truncation - see that function's own comment on
    the distinction) - but that's safe exactly BECAUSE there was no
    breach: the unconstrained run IS the real outcome when nothing forced
    an early close. The breach case never touches result["cycles"] at all,
    it reads stop_out_outcome()'s own active_balance_at_breach/
    withdrawn_profit_at_breach directly (already computed correctly against
    the truncated-before-breach cycle set)."""
    from .loadtest.supervisor_worker import run_one_trial

    def _run(seg_from: datetime, seg_to: datetime, seg_deposit: float) -> SegmentOutcome:
        result = run_one_trial(
            cfg_dict, symbol, seg_from, seg_to,
            reference_deposit=seg_deposit,
            grace_period_days=grace_period_days,
            direction=direction,
            check_stop_out=True,
            account_leverage=account_leverage,
            stop_out_level_percent=stop_out_level_percent,
            enable_costs=enable_costs,
            truncate_at_stop_out=True,
            use_ledger_sweep=use_ledger_sweep,
            **run_one_trial_kwargs,
        )
        stop_out = result.get("stop_out") or {}
        outcome = stop_out.get("outcome", {"stopped_out": False})

        if outcome["stopped_out"]:
            breach_time = _to_pydatetime(stop_out["time"])
            return SegmentOutcome(
                date_from=seg_from, date_to=breach_time, deposit=seg_deposit,
                stopped_out=True, breach_time=breach_time,
                ending_active_balance=outcome["active_balance_at_breach"],
                withdrawn_profit=outcome["withdrawn_profit_at_breach"],
                raw=result,
            )

        profits = [c["profit"] for c in result["cycles"] if c["closed"]]
        active, withdrawn = _final_ledger_totals(profits, seg_deposit, use_ledger_sweep)
        return SegmentOutcome(
            date_from=seg_from, date_to=seg_to, deposit=seg_deposit,
            stopped_out=False, breach_time=None,
            ending_active_balance=active, withdrawn_profit=withdrawn,
            raw=result,
        )

    return _run


def basket_run_segment(
    configs: dict[str, "SupervisorConfig"],
    *,
    leverage: int = 500,
    stop_out_level_percent: float = 50.0,
    ledger_sweep: bool = False,
    grace_period_days: int = 21,
    enable_costs: bool = True,
    **build_kwargs,
) -> RunSegmentFn:
    """Adapts basket_builder.py::build_legs_from_configs() +
    engine/portfolio.py::run_portfolio() (basket, NATIVE in-loop stop-out
    termination - the account-wide event loop simply stops stepping the
    instant it breaches, see run_portfolio's _stop_out_check) to the
    RunSegmentFn contract.

    Unlike the single-symbol adapter, run_portfolio's returned per-leg
    cycles are ALREADY the truncated-at-breach reality (the shared event
    loop physically stops advancing at the breach tick, force-closing
    every open order right there - see run_portfolio's own "finish"
    section) - there is no separate raw-vs-truncated distinction to
    manage here, breach or not.

    ledger_sweep=True: reads ledger_active_balance/ledger_withdrawn
    directly off any engine (run_portfolio copies the same account-wide
    values onto every engine after the run - see its own docstring) rather
    than recomputing from cycles, because run_portfolio's sweep rule is
    the NET account-wide realized-P&L delta per tick (summed across every
    leg/side that might close in that same tick), NOT a per-cycle win/loss
    rule like engine/ledger.py's - it would be wrong to reconstruct it from
    per-cycle profits the way the single-symbol adapter's
    _final_ledger_totals() does."""
    from .basket_builder import build_legs_from_configs
    from .engine.portfolio import run_portfolio

    def _run(seg_from: datetime, seg_to: datetime, seg_deposit: float) -> SegmentOutcome:
        legs = build_legs_from_configs(
            configs, seg_from, seg_to,
            leverage=leverage, grace_period_days=grace_period_days,
            enable_costs=enable_costs, **build_kwargs,
        )
        per_leg = run_portfolio(
            legs, deposit=seg_deposit,
            stop_out_level_percent=stop_out_level_percent, ledger_sweep=ledger_sweep,
        )
        # every engine carries the SAME account-wide stopped_out_at/ledger_*
        # values after run_portfolio - see its own docstring - so any one
        # of them (the first leg's short engine) is a valid read.
        ref_engine = legs[0].short_engine
        stopped_out = ref_engine.stopped_out_at is not None
        breach_time = _to_pydatetime(ref_engine.stopped_out_at) if stopped_out else None

        if ledger_sweep:
            ending_active = ref_engine.ledger_active_balance
            withdrawn = ref_engine.ledger_withdrawn
        else:
            total_profit = sum(
                c.profit for short_cycles, long_cycles in per_leg
                for c in (short_cycles + long_cycles) if c.closed
            )
            ending_active = seg_deposit + total_profit
            withdrawn = 0.0

        return SegmentOutcome(
            date_from=seg_from, date_to=(breach_time if stopped_out else seg_to), deposit=seg_deposit,
            stopped_out=stopped_out, breach_time=breach_time,
            ending_active_balance=ending_active, withdrawn_profit=withdrawn,
            raw={"leg_cycle_counts": [(len(s), len(l)) for s, l in per_leg]},
        )

    return _run
