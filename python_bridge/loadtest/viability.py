# -*- coding: utf-8 -*-
"""Analytic viability pre-filter (task #17, user idea 2026-07-20).

A grid's fate under a MONOTONIC adverse move is deterministic and computable
in a tiny loop over its levels - no ticks. From the config's own tier
functions (the engine's verified calc_grid_step / calc_lot ports in
engine/tiers.py - REUSED here, not reimplemented, per the "don't invent
logic" rule) this computes:

  death_distance_pips  - the adverse distance (pips from knee 1) at which a
                         worst-case monotonic run liquidates the account
                         (margin level <= stop_out_pct), and
  dd_cap_distance_pips - the distance at which floating drawdown first
                         exceeds a $ / %-of-deposit cap.

Then a config SURVIVES a price history iff the history's worst adverse
excursion never reaches death_distance before an escape retracement - a
CONSERVATIVE certificate (v1 assumes the worst grid placement). Screening a
config is O(max_open_orders); the historical excursion profile is one cached
O(ticks) pass per symbol (see excursion.py, task #17 follow-up). This is a
search-space PRUNER for the optimizer / survivor-rounds, NOT a P&L verdict -
exact numbers still need the tick sim.

v1 SCOPE (documented, conservative): single side, no-gap (standard) grid,
fixed base lot. The heavier cases stay for v2 and are listed in
_UNMODELLED below - each makes v1 MORE conservative (never falsely
"survives"), except op_stop/inc_lot which can open DEEPER than the no-gap
grid (so v1's death_distance is an UPPER bound there - flagged).

Bit-checked against the real engine on a synthetic monotonic ramp in
tests/test_viability.py (the death_distance must match the tick engine's
own stop-out point).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..engine import tiers
from ..engine.settings import EngineSettings

_UNMODELLED = (
    "op_stop/inc_lot deeper/heavier opening (v1 is the no-gap grid -> "
    "death_distance is an UPPER bound for those, i.e. possibly optimistic); "
    "both-sides COMBINED account drawdown (v1 is single-side); balance-scaled "
    "base lot (currency_for_min_lot); time-based swap/commission accrual; "
    "gaps / broker stop-level.")


def _normalize_lot(lot: float, lot_exp: int) -> float:
    """Mirror of TickGridEngine._normalize_lot (MQL NormalizeDouble, half
    away from zero)."""
    scale = 10 ** lot_exp
    return float(np.floor(lot * scale + 0.5) / scale)


@dataclass(frozen=True)
class GridLevel:
    lvl: int
    cum_pips: float     # adverse distance from knee 1's open to this level's open
    lot: float


def grid_levels(s: EngineSettings) -> list[GridLevel]:
    """The standard no-gap grid's per-level (cumulative adverse pips, lot),
    knee 1..max_open_orders. Reuses the engine's own tier ports:
    grid_step_pips(lvl) is the step from lvl-1 to lvl (tick_core.py:2072 uses
    grid_step_pips(len(orders)+1) for the next add); lot(lvl) = base *
    lot_multiplier(lvl), capped at max_lot*base, normalized once - exactly
    _lot_for_level's no-gap branch."""
    base = _normalize_lot(s.lots, s.lot_exp)
    out: list[GridLevel] = []
    cum = 0.0
    for lvl in range(1, int(s.max_open_orders) + 1):
        if lvl > 1:
            cum += tiers.grid_step_pips(s, lvl)
            lot = base * tiers.lot_multiplier(s, lvl)
            if s.max_lot != 0.0:
                lot = min(lot, s.max_lot * base)
            lot = _normalize_lot(lot, s.lot_exp)
        else:
            lot = base
        out.append(GridLevel(lvl, cum, lot))
    return out


@dataclass(frozen=True)
class ViabilityResult:
    death_distance_pips: float | None   # None = survives the full grid depth
    dd_cap_distance_pips: float | None  # None = never reaches the cap
    max_floating_at_full_grid_usd: float
    levels: int
    note: str = ""


def analyze(
    s: EngineSettings,
    *,
    contract_size: float,
    pip_size: float,
    price: float,
    deposit: float,
    leverage: int,
    stop_out_pct: float = 50.0,
    dd_cap_usd: float | None = None,
    is_buy: bool = False,
) -> ViabilityResult:
    """Analytic worst-case monotonic-adverse walk for ONE side of `s`.

    Within a segment (a fixed set of opened levels) the floating loss is
    LINEAR in the adverse distance d and the used margin is CONSTANT, so the
    exact d where equity == stop_out_pct% * margin (or floating == a cap) is
    solved in closed form; we advance level by level until that d falls
    inside the current segment (or the grid is exhausted).

    price: a representative symbol price (for the margin = lot*contract*price
    /leverage term); pip_size/contract_size as the engine uses them (contract
    is usd_per_unit_per_lot - already the static-USD value for a cross, the
    same §8.1 approximation the fast interleaved run uses). Values are USD."""
    levels = grid_levels(s)
    pip_value = contract_size * pip_size          # USD per lot per pip
    so_frac = stop_out_pct / 100.0
    # each order i opens at the adverse-offset price from knee 1: sell adverse
    # is price UP (open_i = price + cum_i*pip), buy adverse is price DOWN. The
    # margin term (lot*contract*open_price/lev) uses THIS per-order price, not
    # a single nominal - the offset is small but decides the stop-out to the
    # ~% at the threshold (validated against the engine's own orders).
    off = -1.0 if is_buy else 1.0

    def _open_price(cum: float) -> float:
        return price + off * cum * pip_size

    death = None
    dd_cap = None
    # segment k: levels[0..k] open, valid for d in [levels[k].cum, next_cum)
    for k, lv in enumerate(levels):
        seg_lo = lv.cum_pips
        seg_hi = levels[k + 1].cum_pips if k + 1 < len(levels) else float("inf")
        opened = levels[: k + 1]
        sum_lot = sum(o.lot for o in opened)
        sum_lot_cum = sum(o.lot * o.cum_pips for o in opened)
        A = sum_lot * pip_value                    # d floating-loss slope (USD/pip)
        B = sum_lot_cum * pip_value                # floating_loss(d) = A*d - B
        margin = sum(o.lot * contract_size * _open_price(o.cum_pips) for o in opened) / leverage
        # stop-out: deposit - (A*d - B) <= so_frac*margin  =>  d >= (deposit + B - so_frac*margin)/A.
        # d_death < seg_lo means opening THIS level jumped the margin enough to
        # breach immediately at its open -> the stop-out is at seg_lo (clamp);
        # earlier segments already ruled out their own d (death still None).
        if death is None and A > 0:
            d_death = (deposit + B - so_frac * margin) / A
            if d_death < seg_hi:
                death = max(d_death, seg_lo)
        # dd cap: A*d - B >= dd_cap  =>  d >= (dd_cap + B)/A
        if dd_cap is None and dd_cap_usd is not None and A > 0:
            d_cap = (dd_cap_usd + B) / A
            if d_cap < seg_hi:
                dd_cap = max(d_cap, seg_lo)
        if death is not None and (dd_cap is not None or dd_cap_usd is None):
            break

    # floating loss with the FULL grid open, at the deepest level's price
    full = levels[-1]
    sum_lot = sum(o.lot for o in levels)
    sum_lot_cum = sum(o.lot * o.cum_pips for o in levels)
    max_float = (sum_lot * full.cum_pips - sum_lot_cum) * pip_value

    note = ""
    if s.gap_control == "op_stop" or s.gap_control == "inc_lot":
        note = f"gap_control={s.gap_control}: v1 no-gap death_distance is an UPPER bound (real may open deeper/heavier)"
    return ViabilityResult(death, dd_cap, max_float, len(levels), note)


@dataclass(frozen=True)
class ViabilityVerdict:
    survives: bool          # True = certified survival (safe to skip the sim)
    reason: str
    advisory: bool = False  # True = death_distance is an upper bound (op_stop/
                            # inc_lot): a NON-survival is only advisory, not proof
    worst_side: str = ""


def screen_config(cfg, symbol, profile, *, price, deposit, leverage,
                  stop_out_pct=50.0) -> "ViabilityVerdict":
    """Certify (or not) a SupervisorConfig against a symbol's cached
    ExcursionProfile - the full survival test both sides on one account. A
    side dies if the history's worst adverse run (at that side's escape ~=
    its knee-1 TP retracement) reaches its death_distance; the account
    survives iff NEITHER side dies. Conservative (v1): single-side death
    distance, worst-run snapped up. op_stop/inc_lot make death_distance an
    UPPER bound, so a death there is advisory (run the sim), never a hard
    reject."""
    import numpy as np
    from ..engine import tiers
    fst = np.datetime64("2100-01-01")
    survival_advisory = False
    for side, adverse_up in (("sell", True), ("buy", False)):
        s = cfg.static_engine_settings(side, fst)
        res = analyze(s, contract_size=_contract_hint(cfg, symbol),
                      pip_size=_pip_hint(symbol), price=price, deposit=deposit,
                      leverage=leverage, stop_out_pct=stop_out_pct,
                      is_buy=(side == "buy"))
        if res.death_distance_pips is None:
            # this side never liquidates within its full no-gap grid depth; for
            # op_stop/inc_lot that is NOT a survival guarantee (a gap can open
            # deeper) - remember it so a "survives" verdict stays advisory.
            if res.note:
                survival_advisory = True
            continue
        escape_r = float(tiers.tp_pips(s, 1))
        worst_run = profile.worst_adverse(escape_r, adverse_up)
        if worst_run >= res.death_distance_pips:
            # CERTIFIED DEATH. The no-gap death distance is an UPPER bound
            # (op_stop/inc_lot may die SOONER on a gap), so worst_run >= it
            # means the real grid liquidates too -> a SAFE hard reject, NOT
            # advisory, even for op_stop.
            return ViabilityVerdict(
                False,
                f"{side} side dies: history's worst adverse run "
                f"{worst_run:.0f}p >= death distance {res.death_distance_pips:.0f}p "
                f"(escape ~{escape_r:.0f}p)",
                advisory=False, worst_side=side)
        # this side survives the no-gap screen; for op_stop/inc_lot survival is
        # not guaranteed (could die deeper on a gap) -> mark the verdict advisory
        if res.note:
            survival_advisory = True
    return ViabilityVerdict(True, "both sides survive the worst historical "
                            "adverse excursion (no-gap screen)"
                            + (" [advisory: op_stop/inc_lot survival not guaranteed]"
                               if survival_advisory else ""),
                            advisory=survival_advisory)


def _pip_hint(symbol: str) -> float:
    from .. import tick_cache
    return tick_cache.load_pip_size(symbol)


def _contract_hint(cfg, symbol: str) -> float:
    from .. import symbol_spec
    spec = symbol_spec.load(symbol)
    return spec.usd_per_unit_per_lot


def survives_excursion(result: ViabilityResult, worst_adverse_pips: float) -> bool:
    """CONSERVATIVE certificate: True (guaranteed survival, skip the sim) iff
    the history's worst adverse excursion never reaches the death distance.
    A config whose grid never stops out within its full depth (death is None)
    survives any move. When death_distance is an upper bound (op_stop/inc_lot,
    see result.note) a True here is NOT a guarantee - the caller must treat a
    noted result as advisory, not a skip."""
    if result.death_distance_pips is None:
        return True
    return worst_adverse_pips < result.death_distance_pips
