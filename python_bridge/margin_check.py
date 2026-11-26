"""Cheap, MT5-free pre-flight check: given a candidate SupervisorConfig and
account deposit/leverage, would a grid that actually reached its allowed
depth need more margin (or accumulate more unrealized floating loss) than
the account can safely carry?

This is deliberately conservative and approximate (one representative price
for the whole test window, USD-account margin formula per tool_margin.mqh)
- its job is to reject obviously oversized configs before spending a real
Tester pass on them, not to be a bit-exact margin simulator (that belongs
in the full engine port, see project plan).

Lot sizing uses cumulative_lot_multiplier() (calc_lot_type_last_order, the
EA's default mult_type) - each level's lot compounds the per-level factor
across every level from 2 up to it, not a single factor applied once. An
earlier version of this file called lot_factor() directly (a single
application), which silently under-estimated worst-case margin for any
lvl > 2.

2026-07-05: found (via a real, byte-for-byte reproduced MT5 pass) a SECOND,
more dangerous under-estimation - this file used to assume the grid never
opens more than mult_stop levels. It does: mult_stop only caps which lvl
value feeds the LOT-tier formula (freezes the compounding), it does NOT
stop new levels from opening - that's the separate, native-only,
never-supervisor-tunable max_open_orders (default 15). A config with
mult_stop=8 actually reached level 15 (max_open_orders' own default) on a
real pass and lost $10,591 on that one cycle alone, while needing under 5%
of the deposit in margin the whole way - margin was never the binding
constraint, UNREALIZED FLOATING LOSS was, and this file didn't estimate
that at all before now. Both worst_case_margin_usd() (extended to loop up
to max_open_orders, not mult_stop) and the new worst_case_floating_loss_usd()
below exist because of that one incident - see optimize_supervisor_config.py's
objective() for how both now gate a trial before it burns a real Tester pass.

Formula mirrors tool_margin.mqh's calc_margin(symbol, leverage, lot, price)
overload for a USD account trading a non-USD-base pair (EURUSD): margin =
lot * contract_size * price / leverage.
"""

from __future__ import annotations

from dataclasses import dataclass

from .engine.settings import EngineSettings
from .engine import tiers as engine_tiers
from .lot_tiers import LotTierSettings, cumulative_lot_multiplier

CONTRACT_SIZE = 100_000.0
NATIVE_MAX_OPEN_ORDERS = 15  # S_MaxOpenOrders/B_MaxOpenOrders shipped default - never supervisor-tunable


@dataclass
class MarginCheckResult:
    worst_case_margin_usd: float
    worst_case_lot_at_mult_stop: float
    margin_fraction_of_deposit: float
    worst_case_floating_loss_usd: float
    floating_loss_fraction_of_deposit: float
    pips_beyond_max_depth_to_zero_equity: float
    safe: bool


def worst_case_margin_usd(
    base_lot: float,
    mult_stop: int,
    max_lot_coef: float,
    price: float,
    leverage: int,
    tiers: LotTierSettings,
    contract_size: float = CONTRACT_SIZE,
    max_open_orders: int = NATIVE_MAX_OPEN_ORDERS,
) -> tuple[float, float]:
    """Returns (total margin across all levels up to max_open_orders, lot at
    the deepest level).

    Total margin (not just the deepest level's) is what actually gets tied up
    once every level has triggered - each level is its own hedged position,
    so its margin doesn't get released until that position closes.

    Loops to max(mult_stop, max_open_orders), not mult_stop alone - see this
    module's docstring for why (mult_stop freezes the lot-tier formula, it
    never stops new levels from opening).
    """
    max_lot = max_lot_coef * base_lot if max_lot_coef > 0 else None
    depth = max(mult_stop, max_open_orders)

    total_margin = 0.0
    last_lot = base_lot

    for lvl in range(1, depth + 1):
        lot = base_lot * cumulative_lot_multiplier(tiers, lvl)
        if max_lot is not None and lot > max_lot:
            lot = max_lot
        total_margin += lot * contract_size * price / leverage
        last_lot = lot

    return total_margin, last_lot


def _lots_and_offsets(
    base_lot: float,
    mult_stop: int,
    max_lot_coef: float,
    multi_lots_factor: float,
    multi_lots_level1: int,
    grid_step_pips_base: int,
    pip_size: float,
    max_open_orders: int,
    ladder: dict | None = None,
) -> tuple[list[float], list[float]]:
    """Shared by worst_case_floating_loss_usd() and
    pips_beyond_max_depth_to_zero_equity() - each level's lot and its
    cumulative price offset (pips * pip_size) from level 1, using each
    level's own tiered grid_step (not one flat step), matching
    engine/tiers.py's grid_step_pips/lot_multiplier (same formulas the
    engine and the real EA use).

    ladder (PLAN_CORE §3): extra EngineSettings overrides for the STATIC
    ladder-geometry inputs (grid_value/grid_level2/grid_level2_add_pips/
    multi_lots_level2/multi_lots_level2_corr) - now that these are
    tunable, the worst-case estimate must walk the SAME geometry the
    engine will actually trade, or the margin-prune silently gates the
    wrong ladder (мульт-параметры - главный усилитель стоп-аута).
    None/empty = the EA's shipped defaults, bit-identical to before."""
    s = EngineSettings.from_supervisor_config(
        grid_step_pips=grid_step_pips_base,
        take_proffit_pips=1,  # irrelevant here - not used by grid_step_pips/lot_multiplier
        mult_stop=mult_stop,
        multi_lots_factor=multi_lots_factor,
        max_lot=max_lot_coef,
        multi_lots_level1=multi_lots_level1,
        **(ladder or {}),
    )

    price_offset = 0.0
    lots = []
    offsets = []
    for lvl in range(1, max_open_orders + 1):
        if lvl > 1:
            price_offset += engine_tiers.grid_step_pips(s, lvl) * pip_size
        offsets.append(price_offset)
        lot = base_lot * engine_tiers.lot_multiplier(s, lvl)
        if max_lot_coef > 0:
            lot = min(lot, max_lot_coef * base_lot)
        lots.append(lot)

    return lots, offsets


def worst_case_floating_loss_usd(
    base_lot: float,
    mult_stop: int,
    max_lot_coef: float,
    multi_lots_factor: float,
    multi_lots_level1: int,
    grid_step_pips_base: int,
    price: float,
    pip_size: float = 0.0001,
    contract_size: float = CONTRACT_SIZE,
    max_open_orders: int = NATIVE_MAX_OPEN_ORDERS,
    ladder: dict | None = None,
) -> float:
    """The account doesn't need a margin call to be destroyed - at high
    leverage, margin stays a small fraction of the deposit even at
    max_open_orders levels (confirmed: under 5% in the incident that
    motivated this function), while the basket's UNREALIZED floating loss
    can still wipe the account out long before any margin constraint binds.

    Returns the worst-case floating loss (USD, positive number): the
    basket's mark-to-market loss at the instant the deepest level
    (max_open_orders) just opened, assuming price moved adversely just far
    enough to open every level in between and never recovered - each
    level's own tiered grid_step price (not one flat step), matching
    engine/tiers.py's grid_step_pips/lot_multiplier (same formulas the
    engine and the real EA use), everything besides the 5 supervisor-tunable
    fields left at the real EA's shipped defaults via
    EngineSettings.from_supervisor_config().

    2026-07-06: this number alone is NOT a safe upper bound on worst-case
    loss - it's only the loss AT THE MOMENT the deepest level opens. Once
    max_open_orders is hit there is no level 16 to absorb further adverse
    movement (drawdown-based stop-trade features are deliberately left
    disabled during testing - see this project's testing methodology notes
    - specifically so a pass can measure the grid's true, unconstrained
    deposit requirement), so price can keep moving against the full basket
    indefinitely and the floating loss keeps growing with it, unbounded.
    Confirmed via a real, byte-for-byte reproduced MT5 pass: a config whose
    worst_case_floating_loss_usd here was $2,820 (28% of a $10,000 deposit,
    reported "safe") actually lost $17,584 on the real cycle before the
    broker's stop-out intervened - price moved ~900 pips further past the
    deepest level than this function accounts for. See
    pips_beyond_max_depth_to_zero_equity() for the metric that actually
    answers "how much further can price move before this wipes the account
    out", which is what should gate a trial, not this number alone.
    """
    lots, offsets = _lots_and_offsets(
        base_lot, mult_stop, max_lot_coef, multi_lots_factor, multi_lots_level1,
        grid_step_pips_base, pip_size, max_open_orders, ladder=ladder,
    )
    deepest_offset = offsets[-1]
    return sum(lot * contract_size * (deepest_offset - off) for lot, off in zip(lots, offsets))


def pips_beyond_max_depth_to_zero_equity(
    deposit: float,
    base_lot: float,
    mult_stop: int,
    max_lot_coef: float,
    multi_lots_factor: float,
    multi_lots_level1: int,
    grid_step_pips_base: int,
    pip_size: float = 0.0001,
    contract_size: float = CONTRACT_SIZE,
    max_open_orders: int = NATIVE_MAX_OPEN_ORDERS,
    ladder: dict | None = None,
) -> float:
    """How many MORE pips of adverse movement, beyond the point where the
    deepest level (max_open_orders) has just opened, would it take to drive
    account equity to zero - i.e. the real safety margin this project was
    missing (see worst_case_floating_loss_usd()'s docstring for the
    incident that exposed it). Once max_open_orders is hit every one of
    those levels is open simultaneously, so each further pip of adverse
    movement costs sum(all open lots) * contract_size * pip_size, not just
    the deepest level's lot - a much faster bleed than the ramp-up phase.

    Returns a NEGATIVE number if the deposit is already fully consumed by
    worst_case_floating_loss_usd() alone (equity hits zero before/at the
    moment the deepest level even opens). Like worst_case_floating_loss_usd,
    this is a static, one-representative-price approximation, not a
    tick-by-tick simulation - and it still can't fully capture true GAP risk
    (a discontinuous jump straight past however many pips of buffer this
    reports, as happened in the reproduced incident), only continuous
    adverse drift. Treat the reported figure as an optimistic upper bound
    on survivable movement, not a guarantee.
    """
    lots, offsets = _lots_and_offsets(
        base_lot, mult_stop, max_lot_coef, multi_lots_factor, multi_lots_level1,
        grid_step_pips_base, pip_size, max_open_orders, ladder=ladder,
    )
    deepest_offset = offsets[-1]
    floating_loss_at_max_depth = sum(lot * contract_size * (deepest_offset - off) for lot, off in zip(lots, offsets))

    remaining_equity = deposit - floating_loss_at_max_depth
    total_lot_at_max_depth = sum(lots)
    loss_per_pip_beyond = total_lot_at_max_depth * contract_size * pip_size

    if loss_per_pip_beyond <= 0:
        return float("inf")

    return remaining_equity / loss_per_pip_beyond


def minimum_safe_deposit(
    leverage: int,
    price: float,
    base_lot: float,
    mult_stop: int,
    max_lot_coef: float,
    multi_lots_factor: float,
    multi_lots_level1: int,
    grid_step_pips_base: int,
    safety_fraction: float = 0.6,
    multi_lots_level2: int = 11,
    multi_lots_level2_corr: float = 0.02,
    pip_size: float = 0.0001,
    max_open_orders: int = NATIVE_MAX_OPEN_ORDERS,
    min_pips_buffer: float = 300.0,
    ladder: dict | None = None,
) -> float:
    """"Safe lot scalability" rating: instead of asking "is config X safe at
    deposit $10,000", ask "what's the smallest deposit config X is safe at
    all" - a portable number independent of whatever deposit a given test
    happened to use. Takes the WORST of three risk dimensions (margin,
    floating loss at max depth, and the deposit needed for
    min_pips_buffer more pips of room past max depth - see this module's
    docstring for why the third one is not optional: floating loss at max
    depth alone is only where the danger zone BEGINS, not a bound on it).
    Two configs can then be compared on equal footing ("config A needs
    $4,000+ to be safe, config B needs $22,000+") even if they were both
    tested on the same $10,000 account.

    min_pips_buffer (default 300): how many further pips of adverse
    movement, past the point where the deepest level opens, the deposit
    must still be able to absorb. This is a risk-tolerance judgment call,
    not a derived constant - the incident that motivated this module saw
    price move ~900 pips past the deepest level in a period of hours, so
    even 300 pips is not a guarantee against a genuine gap/news event, just
    a bigger cushion than the $0 this project used to assume was enough.

    ladder (PLAN_CORE §3): static ladder-geometry EngineSettings overrides
    (see _lots_and_offsets) - its multi_lots_level2/multi_lots_level2_corr
    entries, when present, win over the two legacy kwargs so the lot tiers
    and the offsets can't disagree."""
    ladder = ladder or {}
    multi_lots_level2 = ladder.get("multi_lots_level2", multi_lots_level2)
    multi_lots_level2_corr = ladder.get("multi_lots_level2_corr", multi_lots_level2_corr)
    ladder = {**ladder, "multi_lots_level2": multi_lots_level2,
              "multi_lots_level2_corr": multi_lots_level2_corr}
    tiers = LotTierSettings(
        multi_lots_level1=multi_lots_level1,
        multi_lots_factor=multi_lots_factor,
        multi_lots_level2=multi_lots_level2,
        multi_lots_level2_corr=multi_lots_level2_corr,
        mult_stop=mult_stop,
    )
    total_margin, _ = worst_case_margin_usd(
        base_lot, mult_stop, max_lot_coef, price, leverage, tiers, max_open_orders=max_open_orders,
    )
    floating_loss = worst_case_floating_loss_usd(
        base_lot, mult_stop, max_lot_coef, multi_lots_factor, multi_lots_level1,
        grid_step_pips_base, price, pip_size, max_open_orders=max_open_orders, ladder=ladder,
    )
    lots, offsets = _lots_and_offsets(
        base_lot, mult_stop, max_lot_coef, multi_lots_factor, multi_lots_level1,
        grid_step_pips_base, pip_size, max_open_orders, ladder=ladder,
    )
    loss_per_pip_beyond = sum(lots) * CONTRACT_SIZE * pip_size
    # NOT divided by safety_fraction below: this is an absolute "deposit
    # must cover floating_loss plus min_pips_buffer more pips" requirement,
    # matching check()'s pips_beyond_max_depth_to_zero_equity >= min_pips_buffer
    # condition exactly (which is likewise not scaled by safety_fraction) -
    # unlike the margin/floating-loss dimensions, safety_fraction doesn't
    # apply here since min_pips_buffer is already the risk-tolerance knob
    # for this dimension.
    deposit_for_pips_buffer = floating_loss + min_pips_buffer * loss_per_pip_beyond

    return max(total_margin / safety_fraction, floating_loss / safety_fraction, deposit_for_pips_buffer)


def margin_safety_curve(
    deposits: list[float],
    leverage: int,
    price: float,
    base_lot: float,
    mult_stop: int,
    max_lot_coef: float,
    multi_lots_factor: float,
    multi_lots_level1: int,
    grid_step_pips_base: int,
    multi_lots_level2: int = 11,
    multi_lots_level2_corr: float = 0.02,
    pip_size: float = 0.0001,
    contract_size: float = CONTRACT_SIZE,
    max_open_orders: int = NATIVE_MAX_OPEN_ORDERS,
    ladder: dict | None = None,
) -> list[dict]:
    """check()'s three risk numbers swept across a RANGE of deposits,
    instead of one pass/fail verdict at one deposit - a report-friendly
    curve (does safety improve smoothly with balance, or is there a cliff
    right above the tested deposit?) rather than a single boolean.

    Motivated by a community Excel analyzer's "Достаточность средств"
    sheet (2026-07-18 review, elavr-dagaz_v2.5.xlsm), which tabulates
    survivable-pips-buffer across several balance tiers rather than one
    number. NOTE (scoping correction): that sheet's OTHER axis (columns
    labelled "от N-го колена") turned out, on closer reading of its
    formulas, to be comparing several DIFFERENT loaded .set configs side
    by side, not "recovery from a partially-open grid at level N" as
    first guessed - that second axis is NOT implemented here, only the
    unambiguous deposit-sweep one. worst_case_margin_usd/last_lot don't
    depend on deposit at all (pure geometry) - only the fraction/safe
    fields change per deposit, so those two are computed once and reused.

    Returns one MarginCheckResult-shaped dict per deposit, in the same
    order as `deposits` (not sorted) - each entry additionally carries
    "deposit" so a caller doesn't need to zip() the input list back on."""
    ladder = ladder or {}
    multi_lots_level2 = ladder.get("multi_lots_level2", multi_lots_level2)
    multi_lots_level2_corr = ladder.get("multi_lots_level2_corr", multi_lots_level2_corr)
    ladder = {**ladder, "multi_lots_level2": multi_lots_level2,
              "multi_lots_level2_corr": multi_lots_level2_corr}
    tiers = LotTierSettings(
        multi_lots_level1=multi_lots_level1,
        multi_lots_factor=multi_lots_factor,
        multi_lots_level2=multi_lots_level2,
        multi_lots_level2_corr=multi_lots_level2_corr,
        mult_stop=mult_stop,
    )

    # deposit-independent geometry - compute once, reuse per deposit
    total_margin, last_lot = worst_case_margin_usd(
        base_lot, mult_stop, max_lot_coef, price, leverage, tiers,
        contract_size=contract_size, max_open_orders=max_open_orders,
    )
    floating_loss = worst_case_floating_loss_usd(
        base_lot, mult_stop, max_lot_coef, multi_lots_factor, multi_lots_level1,
        grid_step_pips_base, price, pip_size, contract_size=contract_size,
        max_open_orders=max_open_orders, ladder=ladder,
    )

    curve = []
    for deposit in deposits:
        pips_buffer = pips_beyond_max_depth_to_zero_equity(
            deposit, base_lot, mult_stop, max_lot_coef, multi_lots_factor, multi_lots_level1,
            grid_step_pips_base, pip_size, contract_size=contract_size,
            max_open_orders=max_open_orders, ladder=ladder,
        )
        margin_fraction = total_margin / deposit if deposit else float("inf")
        floating_loss_fraction = floating_loss / deposit if deposit else float("inf")
        curve.append({
            "deposit": deposit,
            "worst_case_margin_usd": total_margin,
            "worst_case_lot_at_mult_stop": last_lot,
            "margin_fraction_of_deposit": margin_fraction,
            "worst_case_floating_loss_usd": floating_loss,
            "floating_loss_fraction_of_deposit": floating_loss_fraction,
            "pips_beyond_max_depth_to_zero_equity": pips_buffer,
        })
    return curve


def check(
    deposit: float,
    leverage: int,
    price: float,
    base_lot: float,
    mult_stop: int,
    max_lot_coef: float,
    multi_lots_factor: float,
    multi_lots_level1: int,
    grid_step_pips_base: int,
    safety_fraction: float = 0.6,
    multi_lots_level2: int = 11,
    multi_lots_level2_corr: float = 0.02,
    pip_size: float = 0.0001,
    contract_size: float = CONTRACT_SIZE,
    max_open_orders: int = NATIVE_MAX_OPEN_ORDERS,
    min_pips_buffer: float = 300.0,
    ladder: dict | None = None,
) -> MarginCheckResult:
    """safety_fraction: NEITHER the worst-case margin NOR the worst-case
    floating loss may exceed this fraction of deposit - e.g. 0.6 means
    "don't let a fully-extended grid alone eat more than 60% of the account
    on either dimension". Both must be checked (see module docstring): at
    high leverage margin can look perfectly safe while floating loss alone
    is already catastrophic - a real, reproduced incident, not a
    hypothetical.

    min_pips_buffer (default 300, see minimum_safe_deposit()'s docstring for
    caveats): a THIRD, previously-missing condition - the deposit must also
    survive at least this many more pips of adverse movement PAST the point
    where the deepest level opens, since max_open_orders means there is no
    level 16 to cap further movement and worst_case_floating_loss_usd alone
    only covers up to that point. This is the condition that would have
    caught the incident that motivated this module (worst_case_floating_loss
    reported "safe" at 28% of deposit; the real cycle needed price to move
    ~900 more pips past max depth, which it did, for a $17,584 loss).

    ladder (PLAN_CORE §3): static ladder-geometry EngineSettings overrides
    (grid_value/grid_level2/grid_level2_add_pips/multi_lots_level2/
    multi_lots_level2_corr) - now that the optimizer can search the lot
    pyramid, the prune MUST walk the same geometry; its multi_lots_level2*
    entries win over the two legacy kwargs."""
    ladder = ladder or {}
    multi_lots_level2 = ladder.get("multi_lots_level2", multi_lots_level2)
    multi_lots_level2_corr = ladder.get("multi_lots_level2_corr", multi_lots_level2_corr)
    ladder = {**ladder, "multi_lots_level2": multi_lots_level2,
              "multi_lots_level2_corr": multi_lots_level2_corr}
    tiers = LotTierSettings(
        multi_lots_level1=multi_lots_level1,
        multi_lots_factor=multi_lots_factor,
        multi_lots_level2=multi_lots_level2,
        multi_lots_level2_corr=multi_lots_level2_corr,
        mult_stop=mult_stop,
    )

    total_margin, last_lot = worst_case_margin_usd(
        base_lot, mult_stop, max_lot_coef, price, leverage, tiers,
        contract_size=contract_size, max_open_orders=max_open_orders,
    )
    floating_loss = worst_case_floating_loss_usd(
        base_lot, mult_stop, max_lot_coef, multi_lots_factor, multi_lots_level1,
        grid_step_pips_base, price, pip_size, contract_size=contract_size,
        max_open_orders=max_open_orders, ladder=ladder,
    )
    pips_buffer = pips_beyond_max_depth_to_zero_equity(
        deposit, base_lot, mult_stop, max_lot_coef, multi_lots_factor, multi_lots_level1,
        grid_step_pips_base, pip_size, contract_size=contract_size,
        max_open_orders=max_open_orders, ladder=ladder,
    )

    margin_fraction = total_margin / deposit if deposit else float("inf")
    floating_loss_fraction = floating_loss / deposit if deposit else float("inf")

    return MarginCheckResult(
        worst_case_margin_usd=total_margin,
        worst_case_lot_at_mult_stop=last_lot,
        margin_fraction_of_deposit=margin_fraction,
        worst_case_floating_loss_usd=floating_loss,
        floating_loss_fraction_of_deposit=floating_loss_fraction,
        pips_beyond_max_depth_to_zero_equity=pips_buffer,
        safe=(margin_fraction <= safety_fraction)
        and (floating_loss_fraction <= safety_fraction)
        and (pips_buffer >= min_pips_buffer),
    )


def check_from_config(cfg, side: str, deposit: float, leverage: int, price: float,
                       pip_size: float, contract_size: float = CONTRACT_SIZE,
                       safety_fraction: float = 0.6, min_pips_buffer: float = 300.0) -> MarginCheckResult:
    """check() for ONE side of a config.SupervisorConfig (2026-07-11 buy/sell
    expansion) - extracts that side's own base_lot/mult_stop/max_lot/
    multi_lots_factor/multi_lots_level1/grid_step/max_open_orders and static
    ladder geometry (config.per_side_margin_overrides) instead of the caller
    hand-picking fields. A campaign should call this ONCE PER SIDE and treat
    the config as safe only if BOTH sides pass - buy and sell can have wildly
    different worst-case geometry now that they're independently tunable."""
    from .config import per_side_margin_overrides

    return check(
        deposit=deposit, leverage=leverage, price=price,
        base_lot=getattr(cfg, f"lots_base_{side}"),
        mult_stop=getattr(cfg, f"mult_stop_base_{side}"),
        max_lot_coef=getattr(cfg, f"max_lot_base_{side}"),
        multi_lots_factor=getattr(cfg, f"multi_lots_factor_base_{side}"),
        multi_lots_level1=getattr(cfg, f"mult_start_base_{side}"),
        grid_step_pips_base=getattr(cfg, f"grid_step_base_pips_{side}"),
        safety_fraction=safety_fraction,
        pip_size=pip_size,
        contract_size=contract_size,
        max_open_orders=getattr(cfg, f"max_open_orders_base_{side}"),
        min_pips_buffer=min_pips_buffer,
        ladder=per_side_margin_overrides(cfg, side),
    )


def check_both_sides(cfg, deposit: float, leverage: int, price: float, pip_size: float,
                      contract_size: float = CONTRACT_SIZE, safety_fraction: float = 0.6,
                      min_pips_buffer: float = 300.0) -> dict[str, MarginCheckResult]:
    """{"buy": MarginCheckResult, "sell": MarginCheckResult} - a config is
    only safe to trial if BOTH pass; callers combine problem messages from
    whichever side(s) failed rather than only ever seeing one shared
    geometry's worst case (pre-2026-07-11 behavior, when both sides were
    forced identical)."""
    return {side: check_from_config(cfg, side, deposit, leverage, price, pip_size,
                                    contract_size, safety_fraction, min_pips_buffer)
            for side in ("buy", "sell")}


def margin_safety_curve_from_config(cfg, side: str, deposits: list[float], leverage: int,
                                     price: float, pip_size: float,
                                     contract_size: float = CONTRACT_SIZE) -> list[dict]:
    """margin_safety_curve() for ONE side of a config.SupervisorConfig -
    mirrors check_from_config()'s field extraction exactly (same ladder
    geometry, same per-side fields) so the curve is guaranteed consistent
    with whatever check_from_config() would report at any single deposit
    in the swept range."""
    from .config import per_side_margin_overrides

    return margin_safety_curve(
        deposits=deposits, leverage=leverage, price=price,
        base_lot=getattr(cfg, f"lots_base_{side}"),
        mult_stop=getattr(cfg, f"mult_stop_base_{side}"),
        max_lot_coef=getattr(cfg, f"max_lot_base_{side}"),
        multi_lots_factor=getattr(cfg, f"multi_lots_factor_base_{side}"),
        multi_lots_level1=getattr(cfg, f"mult_start_base_{side}"),
        grid_step_pips_base=getattr(cfg, f"grid_step_base_pips_{side}"),
        pip_size=pip_size,
        contract_size=contract_size,
        max_open_orders=getattr(cfg, f"max_open_orders_base_{side}"),
        ladder=per_side_margin_overrides(cfg, side),
    )
