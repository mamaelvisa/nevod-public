# -*- coding: utf-8 -*-
"""B2 (ROADMAP.md "B. Baskets and deposits"): deposit sizing for a target
max-drawdown percentage. Combines margin_check.py's FORMULA floor (a cheap,
theoretical lower bound - see that module's own docstring for exactly what
it captures: worst-case margin AND worst-case unrealized floating loss, one
representative price, static geometry, no path dependence) with BINARY
SEARCH over ACTUAL runs (the real tick-driven engine, via
loadtest/supervisor_worker.py::run_one_trial for one symbol or
engine/portfolio.py::run_portfolio for a real multi-symbol basket) to find
the smallest deposit that keeps a config's/basket's REAL max drawdown at or
below a target percentage.

Why not just trust the formula? margin_check.py is explicit that it is a
"cheap, MT5-free pre-flight check" - one representative price, no path
dependence, nothing that plays out over the real tape. It cannot see piggy-
bank withdrawals, stop-out timing, swap/commission accrual over the actual
window, or how a real tick sequence plays a hung grid out - only a real run
can. So the formula floor is used ONLY to avoid wasting real runs on
deposits already formula-proven insufficient (point 2 of ROADMAP's B2 spec
- never search below it); the actual answer always comes from real runs.

Design (matching basket_seismo.py's LegFactory separation - this module
does not know how to run an engine, same "caller supplies the run
mechanism, this module just does the search" split): the caller supplies a
Callable[[float], float] - "what's the real max DD% at deposit X" - and
size_deposit_for_target_dd() purely does the discrete binary search over
that callable. Two concrete adapters make this usable out of the box:
dd_percent_from_run_one_trial() (single symbol - the light-weight trial
path already used everywhere else in this project) and
dd_percent_from_run_portfolio() (a real basket via basket_builder.py +
run_portfolio, ROADMAP B1). Formula-floor helpers follow the same split:
formula_floor_both_sides() for one symbol (wraps
margin_check.minimum_safe_deposit() per side, same buy/sell "safe only if
BOTH pass" combination margin_check.check_both_sides() uses) and
formula_floor_for_basket() (sums per-leg floors - see that function's own
docstring for why this deliberately OVERESTIMATES the true joint floor,
the safe direction to err per this project's "small bugs = financial risk"
policy).

$1000-STEP CONSTRAINT (ROADMAP F3, scenario #2's explicit ask - "grow the
base deposit only in $1000 steps"): every candidate deposit tried is an
exact multiple of step_usd (default 1000), never an arbitrary float a
plain continuous binary search would converge to. See
size_deposit_for_target_dd()'s own docstring for the discrete-grid search
mechanics, including its one known limitation (the search assumes real DD%
is non-increasing in deposit - true for the formula, not guaranteed for a
real path-dependent run) and exactly what the function still guarantees
even when that assumption is violated.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Callable

from . import margin_check

if TYPE_CHECKING:
    from .config import SupervisorConfig

DEFAULT_STEP_USD = 1000.0            # F3's hard constraint
DEFAULT_MAX_DEPOSIT_USD = 100_000.0  # search cap - see size_deposit_for_target_dd()'s "not found" case

DdPercentFn = Callable[[float], float]  # deposit (USD) -> real max drawdown, as a PERCENT OF THAT DEPOSIT


@dataclass
class DepositSizingResult:
    """formula_floor_usd: the raw (un-rounded) value margin_check proved is
    necessary - kept alongside the rounded, actually-searched floor so a
    caller/report can see both the theoretical number and what the $1000-
    step grid rounded it up to.

    found_deposit_usd/found_dd_percent: None/None means no on-grid deposit
    up to max_deposit_usd met target_dd_percent (see note) - never a
    silently-wrong deposit.

    runs: (deposit, measured_dd_percent) for every REAL run this call
    performed, in call order - the full audit trail. len(runs) is the
    exact real-run cost this search charged (this is expensive - a
    caller/report should be able to see it, not just the final answer)."""
    formula_floor_usd: float
    target_dd_percent: float
    step_usd: float
    max_deposit_usd: float
    found_deposit_usd: float | None
    found_dd_percent: float | None
    runs: list[tuple[float, float]] = field(default_factory=list)
    note: str = ""

    @property
    def run_count(self) -> int:
        return len(self.runs)


def _round_up_to_step(value: float, step: float) -> float:
    """Smallest multiple of step that is >= value, tolerant of float noise
    (margin_check's worst-case formulas return floats that can land a hair
    above a round number, e.g. 5000.0000000002 - without the epsilon this
    would silently round up a whole extra $1000 step for no reason)."""
    if step <= 0:
        raise ValueError(f"_round_up_to_step: step must be > 0, got {step}")
    return math.ceil(value / step - 1e-9) * step


def fits_at_deposit(run_dd_percent: DdPercentFn, deposit: float,
                     target_dd_percent: float) -> tuple[bool, float]:
    """Answers scenario #4's OTHER direction directly - "$7000, does this
    config/basket fit under Y% DD at THIS deposit?" - as opposed to
    size_deposit_for_target_dd()'s "what deposit does a Y% target need?".
    A single real run, not a search; named explicitly so both directions of
    the acceptance scenario have an obvious entry point in this module
    rather than making the caller reach into run_dd_percent by hand."""
    dd = run_dd_percent(deposit)
    return dd <= target_dd_percent, dd


def size_deposit_for_target_dd(
    run_dd_percent: DdPercentFn,
    formula_floor_usd: float,
    target_dd_percent: float,
    *,
    step_usd: float = DEFAULT_STEP_USD,
    max_deposit_usd: float = DEFAULT_MAX_DEPOSIT_USD,
) -> DepositSizingResult:
    """Binary search, over REAL runs (run_dd_percent), for the smallest
    deposit - constrained to exact multiples of step_usd starting from
    formula_floor_usd rounded UP to the grid - whose measured max DD% is
    <= target_dd_percent.

    Mechanics on the discrete grid: let floor = formula_floor_usd rounded
    up to step_usd, top = max_deposit_usd rounded up to step_usd, and
    k = 0..n index the candidates floor, floor+step, ..., top. Three real
    runs bound the whole search up front:
      1. dd(floor) - if this ALREADY meets target, return it immediately,
         no further search (the floor-satisfies edge case) - never spend a
         second real run once the cheapest on-grid candidate already works.
      2. If floor fails and there is no room on the grid below the cap
         (top == floor), report "not found" using floor's own measurement -
         nothing else was ever on-grid to try.
      3. dd(top) - if even the cap fails, report "not found" rather than
         looping the full grid or silently returning an unverified answer.
         This is the ONLY way this function reports "not found": it always
         means "tried the cap, target still not met", never "gave up
         early".
    Only once floor fails and top succeeds does the actual binary search
    run (O(log2(n)) more real runs), for the smallest k with dd(k) <=
    target - standard "first true in a sorted boolean array" search, here
    over the array [dd(0)<=target, dd(1)<=target, ..., dd(n)<=target].

    Known limitation - MONOTONICITY: the search assumes dd(k) is
    non-increasing as k grows (a bigger deposit absorbs the same worst-case
    dollar loss as a smaller fraction of itself - true of the FORMULA, and
    true of a real run too as long as no candidate deposit is small enough
    to trigger an early stop-out). It can be violated in a real run: a
    smaller deposit that stops out earlier truncates the simulated window
    and can, path-dependently, show a SMALLER realized DD% than a larger
    deposit that survives long enough to ride out a worse cycle - precisely
    the kind of path-dependent effect this whole module exists to catch
    (see the module docstring). The loop invariant this function maintains
    - every deposit it ever returns as `found` was ACTUALLY measured to
    satisfy target_dd_percent, never assumed - means the returned deposit
    is always genuinely safe, even if monotonicity is violated below it;
    what is NOT guaranteed in that case is that it is the GLOBAL smallest
    such deposit (a smaller, non-adjacent deposit the binary search never
    visited could also work). A caller who suspects a non-monotonic profile
    (e.g. a config that flips in and out of stop-out territory near the
    floor) should linear-scan runs list=[] via repeated fits_at_deposit()
    calls instead of trusting this search's global-minimality.

    Raises ValueError if max_deposit_usd < formula_floor_usd (point 2 of
    the B2 spec: never search below what the formula already proved is
    required - a cap that can't even reach the floor is a caller error, not
    something to silently clamp)."""
    if step_usd <= 0:
        raise ValueError(f"size_deposit_for_target_dd: step_usd must be > 0, got {step_usd}")
    if max_deposit_usd < formula_floor_usd:
        raise ValueError(
            f"size_deposit_for_target_dd: max_deposit_usd ({max_deposit_usd}) is below "
            f"formula_floor_usd ({formula_floor_usd}) - the search cap must be able to "
            f"reach at least the formula's own proven-necessary floor"
        )

    floor = _round_up_to_step(formula_floor_usd, step_usd)
    top = max(_round_up_to_step(max_deposit_usd, step_usd), floor)
    n_steps = round((top - floor) / step_usd)

    runs: list[tuple[float, float]] = []

    def measure(k: int) -> float:
        deposit = floor + k * step_usd
        dd = run_dd_percent(deposit)
        runs.append((deposit, dd))
        return dd

    def result(found_deposit: float | None, found_dd: float | None, note: str) -> DepositSizingResult:
        return DepositSizingResult(
            formula_floor_usd=formula_floor_usd, target_dd_percent=target_dd_percent,
            step_usd=step_usd, max_deposit_usd=max_deposit_usd,
            found_deposit_usd=found_deposit, found_dd_percent=found_dd,
            runs=runs, note=note,
        )

    # Edge case 1: the floor itself already satisfies the target.
    dd_floor = measure(0)
    if dd_floor <= target_dd_percent:
        return result(floor, dd_floor,
                      f"Formula floor (${floor:,.0f}, rounded up from the formula's "
                      f"${formula_floor_usd:,.0f}) already meets the {target_dd_percent}% "
                      f"target ({dd_floor}% measured) - no search needed.")

    # Edge case 2: floor failed and there is no room on the grid to try anything else.
    if n_steps <= 0:
        return result(None, dd_floor,
                      f"No deposit up to the ${max_deposit_usd:,.0f} cap achieves "
                      f"{target_dd_percent}% DD (only the floor ${floor:,.0f} was on-grid "
                      f"within the cap, measured {dd_floor}%). Raise max_deposit_usd to "
                      f"search further.")

    # Edge case 3: even the cap fails.
    dd_top = measure(n_steps)
    if dd_top > target_dd_percent:
        return result(None, dd_top,
                      f"No deposit up to ${top:,.0f} achieves {target_dd_percent}% DD "
                      f"(best tried: ${top:,.0f}, measured {dd_top}% DD). Raise "
                      f"max_deposit_usd to search further.")

    # Binary search for the smallest k in (0, n_steps] with dd(k) <= target.
    lo, hi, hi_dd = 0, n_steps, dd_top
    while hi - lo > 1:
        mid = (lo + hi) // 2
        mid_dd = measure(mid)
        if mid_dd <= target_dd_percent:
            hi, hi_dd = mid, mid_dd
        else:
            lo = mid

    found_deposit = floor + hi * step_usd
    return result(found_deposit, hi_dd,
                  f"Found ${found_deposit:,.0f} ({hi_dd}% DD <= {target_dd_percent}% target) "
                  f"in {len(runs)} real run(s), starting from a ${floor:,.0f} formula floor.")


# ---------------------------------------------------------------------------
# Formula-floor helpers (margin_check.py wrappers)
# ---------------------------------------------------------------------------

def formula_floor_for_side(
    cfg: "SupervisorConfig", side: str, leverage: int, price: float, pip_size: float,
    safety_fraction: float = 0.6, min_pips_buffer: float = 300.0,
) -> float:
    """margin_check.minimum_safe_deposit() for ONE side of a config - field
    extraction mirrors margin_check.check_from_config() exactly (same
    per-side fields, same per_side_margin_overrides() static ladder
    geometry), just calling the "smallest safe deposit" formula instead of
    "is THIS deposit safe"."""
    from .config import per_side_margin_overrides

    return margin_check.minimum_safe_deposit(
        leverage=leverage, price=price,
        base_lot=getattr(cfg, f"lots_base_{side}"),
        mult_stop=getattr(cfg, f"mult_stop_base_{side}"),
        max_lot_coef=getattr(cfg, f"max_lot_base_{side}"),
        multi_lots_factor=getattr(cfg, f"multi_lots_factor_base_{side}"),
        multi_lots_level1=getattr(cfg, f"mult_start_base_{side}"),
        grid_step_pips_base=getattr(cfg, f"grid_step_base_pips_{side}"),
        safety_fraction=safety_fraction,
        pip_size=pip_size,
        max_open_orders=getattr(cfg, f"max_open_orders_base_{side}"),
        min_pips_buffer=min_pips_buffer,
        ladder=per_side_margin_overrides(cfg, side),
    )


def formula_floor_both_sides(
    cfg: "SupervisorConfig", leverage: int, price: float, pip_size: float,
    safety_fraction: float = 0.6, min_pips_buffer: float = 300.0,
) -> float:
    """The floor to feed size_deposit_for_target_dd() for a SINGLE symbol:
    the WORSE (larger) of the two sides' own minimum_safe_deposit() - the
    same "safe only if BOTH sides pass" combination
    margin_check.check_both_sides() uses. A deposit below this is formula-
    proven insufficient for at least one side, never worth a real run."""
    return max(
        formula_floor_for_side(cfg, "buy", leverage, price, pip_size, safety_fraction, min_pips_buffer),
        formula_floor_for_side(cfg, "sell", leverage, price, pip_size, safety_fraction, min_pips_buffer),
    )


def formula_floor_for_basket(
    configs: dict[str, "SupervisorConfig"], prices: dict[str, float], pip_sizes: dict[str, float],
    leverage: int = 500, safety_fraction: float = 0.6, min_pips_buffer: float = 300.0,
) -> float:
    """Sums formula_floor_both_sides() across every (symbol, config) leg of
    a basket. Margin and worst-case floating loss both combine ADDITIVELY
    across legs on one shared account (see engine/portfolio.py's
    _used_margin_all()/_floating_all(), which literally sum per leg), so
    summing each leg's OWN (already safety_fraction-divided) solo floor
    OVERESTIMATES the true joint floor: sum(max(margin_i, floss_i)) >=
    max(sum(margin_i), sum(floss_i)) always holds for non-negative terms.
    The pips-buffer dimension isn't even well-defined jointly across
    different symbols (a EURUSD price move doesn't imply any particular
    GBPUSD move) - each leg's own solo floor already bakes in its OWN
    pips-buffer requirement, which only widens the overestimate further.

    Overestimating here is the deliberately SAFE direction to err (this
    project's "small bugs = financial risk" policy - the same reasoning
    basket_seismo.py's joint_hourly_curves() docstring already gives for
    its own floating_min/max approximation): the search may spend a few
    wasted real runs starting above the true joint minimum and may report
    a deposit larger than strictly necessary, but it will never recommend
    LESS money than a real run has actually verified is safe. A tight
    joint formula floor (summing margin_check's raw worst_case_margin_usd/
    worst_case_floating_loss_usd across legs directly, before any per-leg
    safety_fraction division) is possible but not built here - flagged as
    a follow-up, not attempted in this pass to avoid inventing new
    multi-symbol risk math beyond what B2 asked for."""
    if not configs:
        raise ValueError("formula_floor_for_basket needs at least one (symbol, config)")
    return sum(
        formula_floor_both_sides(
            cfg, leverage, prices[symbol], pip_sizes[symbol], safety_fraction, min_pips_buffer,
        )
        for symbol, cfg in configs.items()
    )


# TLAP T06 (docs/TLAP_BACKLOG.md): the forum's "1 million cents" trap - a
# test deposit set far larger than a config's grid ever actually needs
# silently makes any PERCENT-based drawdown guard
# (guard_no1order_by_drawdown_percent etc. - SupervisorConfig.validate()
# already bounds these to [0,100], see the 2026-07-16 defines.mqh audit,
# but validate() has no way to know what deposit a CAMPAIGN will run at)
# meaningless: a percent computed against an artificially huge denominator
# never crosses a realistic threshold, so the guard never actually fires
# in that test even though it would at a realistic deposit. Advisory only
# (a deliberately oversized deposit is sometimes intentional - e.g.
# isolating margin behavior from guard behavior) - never a hard error.
DEFAULT_OVERSIZED_DEPOSIT_MULTIPLE = 10.0


def deposit_oversized_caveat(
    cfg: "SupervisorConfig", deposit: float, leverage: int, price: float, pip_size: float,
    safety_fraction: float = 0.6, min_pips_buffer: float = 300.0,
    oversized_multiple: float = DEFAULT_OVERSIZED_DEPOSIT_MULTIPLE,
) -> str | None:
    """None when `deposit` is within a sane range of the config's own
    formula_floor_both_sides(); otherwise a human-readable warning that
    percent-based AccountGuards may not mean what the operator thinks at
    this deposit. Uses the SAME formula floor size_deposit_for_target_dd()
    already trusts as a cheap pre-flight, not a new risk model."""
    floor = formula_floor_both_sides(cfg, leverage, price, pip_size, safety_fraction, min_pips_buffer)
    if floor <= 0 or deposit <= oversized_multiple * floor:
        return None
    return (
        f"deposit (${deposit:,.0f}) is {deposit / floor:.1f}x this config's formula-floor safe "
        f"deposit (${floor:,.0f}) - percent-based AccountGuards (No1Order_ByDrawdownPercent etc.) "
        f"may never realistically trip at this deposit, even though they would at a realistic one "
        f"(the forum's recurring 'oversized test balance' trap)"
    )


# ---------------------------------------------------------------------------
# Concrete run_dd_percent adapters
# ---------------------------------------------------------------------------

def _equity_dd_percent_from_result(result: dict, deposit: float) -> float:
    """Extracts a deposit-relative max-DD% from one run_one_trial() result.

    Normal case: metrics["equity_max_drawdown"] - the mark-to-market
    (floating P&L included) peak-to-trough drawdown, NOT the balance-only
    metrics["max_drawdown"], which run_one_trial's own docstring warns is
    structurally non-negative under tp_level_without_loss and can miss a
    deep intra-cycle hang entirely (the exact incident documented there:
    run 9936546e verified a 65.6%-of-deposit equity drawdown against real
    MT5 while the balance curve alone claimed 0.0).

    Fallback (report.compute_metrics() never sets equity_max_drawdown at
    all when zero cycles closed over the window - see its own "if closed:"
    guard): reads the worst per-hour floating_min across both sides from
    the result's hourly_curves instead, a safety-biased peak-floating
    estimate (same "never understate the danger" direction as
    basket_seismo.py's joint_hourly_curves()) rather than silently
    reporting 0% for a config that may be sitting on a large unrealized
    loss it simply never got to close. Only falls all the way to 0.0 if
    hourly_curves itself is empty (nothing ran at all)."""
    equity_dd = result["metrics"].get("equity_max_drawdown")
    if equity_dd is not None:
        return equity_dd / deposit * 100.0

    worst = 0.0
    for side_curve in (result.get("hourly_curves") or {}).values():
        for v in side_curve.get("floating_min") or []:
            if v is not None and v < worst:
                worst = v
    return (-worst) / deposit * 100.0


def dd_percent_from_run_one_trial(
    cfg_dict: dict, symbol: str, date_from: datetime, date_to: datetime,
    **run_one_trial_kwargs,
) -> DdPercentFn:
    """Adapts loadtest/supervisor_worker.py::run_one_trial() (the
    light-weight, already-everywhere-used single-symbol trial path) to this
    module's Callable[[float], float] shape. Each call runs a FRESH, real,
    tick-driven trial with reference_deposit set to the candidate deposit
    (so the drawdown measurement - and, if check_stop_out is requested via
    run_one_trial_kwargs, the stop-out check itself - is evaluated AT that
    candidate deposit, not some other reference).

    Returns the drawdown as a PERCENT OF THE CANDIDATE DEPOSIT (dollars
    lost / deposit * 100), matching margin_check.py's own fraction-of-
    deposit convention (margin_fraction_of_deposit,
    floating_loss_fraction_of_deposit) so the formula floor and the real-run
    search speak the same units throughout this module. See
    _equity_dd_percent_from_result() for exactly which figure is read back
    and its fallback for the zero-closed-cycles case.

    reference_deposit must NOT be passed via run_one_trial_kwargs - the
    whole point of this adapter is that the search controls it, one
    candidate deposit per call; passing it raises immediately instead of
    silently being overridden."""
    if "reference_deposit" in run_one_trial_kwargs:
        raise ValueError(
            "dd_percent_from_run_one_trial: reference_deposit is set by the search "
            "(one candidate deposit per real run), don't pass it via run_one_trial_kwargs"
        )

    def _run(deposit: float) -> float:
        from .loadtest.supervisor_worker import run_one_trial  # local: heavy (MT5/engine) deps, and testable via monkeypatch

        result = run_one_trial(
            cfg_dict, symbol, date_from, date_to,
            reference_deposit=deposit, **run_one_trial_kwargs,
        )
        return _equity_dd_percent_from_result(result, deposit)

    return _run


def dd_percent_from_run_portfolio(
    configs: dict[str, "SupervisorConfig"], date_from: datetime, date_to: datetime,
    **build_kwargs,
) -> DdPercentFn:
    """Adapts basket_builder.py::build_legs_from_configs() +
    engine/portfolio.py::run_portfolio() (ROADMAP B1) to this module's
    Callable[[float], float] shape for a REAL multi-symbol basket sharing
    one account - scenario #4's "$7000 basket" question. Each call rebuilds
    FRESH engines (engines are stateful and get consumed by a run - same
    reasoning basket_builder.py's leg_factory_from_configs() docstring
    gives for why basket_leave_one_out() needs a fresh build per call, not
    reused engines) and runs the whole basket once at the candidate
    deposit.

    Reads back the BALANCE-based max_drawdown (report.compute_metrics()'s
    "max_drawdown" key over every leg's pooled closed cycles - the exact
    account_metrics computation scripts/multicur_report.py's own basket
    report already uses), NOT a true mark-to-market equity curve:
    run_portfolio() returns per-leg CLOSED-CYCLE lists only, not a combined
    per-tick equity stream the way run_one_trial's equity_metrics_streaming
    provides. This is a KNOWN, DELIBERATE gap, flagged prominently because
    it touches real-money sizing: same balance-curve blind spot
    run_one_trial's own docstring warns about (structurally non-negative
    under tp_level_without_loss, can fully miss a leg hanging deep in
    floating loss the whole window without ever closing) - AND, unlike the
    single-symbol adapter above, there is no automatic hourly-curve
    fallback here, so a basket with zero closed cycles anywhere reports
    0.0% rather than an estimated worst case. Pass
    collect_float_curve=True via build_kwargs and read
    basket_seismo.joint_hourly_curves() over the built legs for a safety-
    biased floating-loss estimate if a basket is suspected of hanging - not
    wired in here by default because collecting per-tick curves for every
    leg costs ~300MB/engine (basket_seismo.py's own docstring), too
    expensive to pay on every candidate deposit a binary search tries.

    Returns the drawdown as a percent of the candidate deposit, same
    convention as dd_percent_from_run_one_trial()."""

    def _run(deposit: float) -> float:
        from .basket_builder import build_legs_from_configs  # local: testable via monkeypatch, mirrors dd_percent_from_run_one_trial
        from .engine.portfolio import run_portfolio
        from .report import compute_metrics

        legs = build_legs_from_configs(configs, date_from, date_to, **build_kwargs)
        results = run_portfolio(legs, deposit=deposit)
        all_cycles = [c for short_cycles, long_cycles in results for c in short_cycles + long_cycles]
        metrics = compute_metrics(all_cycles, reference_deposit=deposit)
        max_dd = metrics.get("max_drawdown", 0.0)
        return max_dd / deposit * 100.0

    return _run
