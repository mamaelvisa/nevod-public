import pytest

from python_bridge.lot_tiers import LotTierSettings, lot_factor
from python_bridge.margin_check import (
    check,
    margin_safety_curve,
    minimum_safe_deposit,
    pips_beyond_max_depth_to_zero_equity,
    worst_case_floating_loss_usd,
    worst_case_margin_usd,
)


def test_worst_case_margin_scales_with_mult_stop():
    tiers = LotTierSettings(multi_lots_level1=3, multi_lots_factor=1.4, mult_stop=3)
    low_margin, _ = worst_case_margin_usd(
        base_lot=0.01, mult_stop=3, max_lot_coef=20.0, price=1.10, leverage=500, tiers=tiers,
        max_open_orders=3,
    )
    tiers10 = LotTierSettings(multi_lots_level1=3, multi_lots_factor=1.4, mult_stop=10)
    high_margin, _ = worst_case_margin_usd(
        base_lot=0.01, mult_stop=10, max_lot_coef=20.0, price=1.10, leverage=500, tiers=tiers10,
        max_open_orders=10,
    )
    assert high_margin > low_margin


def test_max_lot_coef_caps_growth():
    tiers = LotTierSettings(multi_lots_level1=1, multi_lots_factor=3.0, mult_stop=15)
    uncapped, last_lot_uncapped = worst_case_margin_usd(
        base_lot=0.01, mult_stop=15, max_lot_coef=1_000_000.0, price=1.10, leverage=500, tiers=tiers,
    )
    capped, last_lot_capped = worst_case_margin_usd(
        base_lot=0.01, mult_stop=15, max_lot_coef=5.0, price=1.10, leverage=500, tiers=tiers,
    )
    assert last_lot_capped <= 0.01 * 5.0 + 1e-9
    assert capped < uncapped


def test_worst_case_margin_extends_past_mult_stop_to_max_open_orders():
    """mult_stop only freezes the lot-tier formula, it never stops new
    levels from opening - the real, native depth limit is the separate
    max_open_orders (default 15). Regression test for the bug found
    2026-07-05: margin_check used to assume the grid never opens more than
    mult_stop levels."""
    tiers = LotTierSettings(multi_lots_level1=3, multi_lots_factor=1.4, mult_stop=5)
    stopped_at_mult_stop, _ = worst_case_margin_usd(
        base_lot=0.01, mult_stop=5, max_lot_coef=20.0, price=1.10, leverage=500, tiers=tiers,
        max_open_orders=5,
    )
    extended_to_max_open_orders, _ = worst_case_margin_usd(
        base_lot=0.01, mult_stop=5, max_lot_coef=20.0, price=1.10, leverage=500, tiers=tiers,
        max_open_orders=15,
    )
    # more levels open (at the frozen mult_stop lot size) -> strictly more margin tied up
    assert extended_to_max_open_orders > stopped_at_mult_stop


def test_check_flags_oversized_config_as_unsafe():
    result = check(
        deposit=10000.0,
        leverage=500,
        price=1.10,
        base_lot=0.01,
        mult_stop=10,
        max_lot_coef=1_000_000.0,  # effectively uncapped, so exponential compounding isn't masked
        multi_lots_factor=2.5,
        multi_lots_level1=1,
        grid_step_pips_base=100,
        safety_fraction=0.5,
    )
    assert not result.safe
    assert result.margin_fraction_of_deposit > 0.5


def test_minimum_safe_deposit_matches_check_at_that_deposit():
    kwargs = dict(
        leverage=500, price=1.10, base_lot=0.01, mult_stop=8,
        max_lot_coef=10.0, multi_lots_factor=1.5, multi_lots_level1=3,
        grid_step_pips_base=100,
        safety_fraction=0.5,
    )
    floor = minimum_safe_deposit(**kwargs)

    # exactly at the floor, the config should just barely be marked safe -
    # whichever of the three dimensions binds (margin, floating-loss-at-max-
    # depth, or pips-buffer) should sit right at its own threshold, and
    # neither of the other two should be violated
    result_at_floor = check(deposit=floor, **kwargs)
    assert result_at_floor.safe
    assert result_at_floor.margin_fraction_of_deposit <= 0.5 + 1e-9
    assert result_at_floor.floating_loss_fraction_of_deposit <= 0.5 + 1e-9
    assert result_at_floor.pips_beyond_max_depth_to_zero_equity >= 300.0 - 1e-6
    at_threshold = (
        result_at_floor.margin_fraction_of_deposit == pytest.approx(0.5, abs=1e-6)
        or result_at_floor.floating_loss_fraction_of_deposit == pytest.approx(0.5, abs=1e-6)
        or result_at_floor.pips_beyond_max_depth_to_zero_equity == pytest.approx(300.0, abs=1e-3)
    )
    assert at_threshold

    # comfortably below the floor, it should be unsafe
    result_below = check(deposit=floor * 0.9, **kwargs)
    assert not result_below.safe


def test_riskier_config_needs_a_bigger_minimum_deposit():
    conservative = minimum_safe_deposit(
        leverage=500, price=1.10, base_lot=0.01, mult_stop=5,
        max_lot_coef=5.0, multi_lots_factor=1.2, multi_lots_level1=3,
        grid_step_pips_base=100,
    )
    aggressive = minimum_safe_deposit(
        leverage=500, price=1.10, base_lot=0.01, mult_stop=12,
        max_lot_coef=20.0, multi_lots_factor=2.0, multi_lots_level1=1,
        grid_step_pips_base=100,
    )
    assert aggressive > conservative


def test_margin_safety_curve_matches_check_at_every_point():
    """task #95 (2026-07-18): margin_safety_curve() is a deposit sweep of
    check()'s own three numbers - at every deposit in the sweep it must
    reproduce check()'s figures EXACTLY (same formulas, just not
    recomputing the deposit-independent geometry per point), not merely
    "similar" or "monotonic"."""
    kwargs = dict(
        leverage=500, price=1.10, base_lot=0.01, mult_stop=8,
        max_lot_coef=10.0, multi_lots_factor=1.5, multi_lots_level1=3,
        grid_step_pips_base=100,
    )
    deposits = [500.0, 1000.0, 5000.0, 10000.0, 50000.0]
    curve = margin_safety_curve(deposits=deposits, **kwargs)

    assert [row["deposit"] for row in curve] == deposits
    for deposit, row in zip(deposits, curve):
        want = check(deposit=deposit, safety_fraction=0.6, min_pips_buffer=300.0, **kwargs)
        assert row["worst_case_margin_usd"] == want.worst_case_margin_usd
        assert row["worst_case_lot_at_mult_stop"] == want.worst_case_lot_at_mult_stop
        assert row["margin_fraction_of_deposit"] == want.margin_fraction_of_deposit
        assert row["worst_case_floating_loss_usd"] == want.worst_case_floating_loss_usd
        assert row["floating_loss_fraction_of_deposit"] == want.floating_loss_fraction_of_deposit
        assert row["pips_beyond_max_depth_to_zero_equity"] == want.pips_beyond_max_depth_to_zero_equity


def test_margin_safety_curve_improves_monotonically_with_deposit():
    kwargs = dict(
        leverage=500, price=1.10, base_lot=0.01, mult_stop=8,
        max_lot_coef=10.0, multi_lots_factor=1.5, multi_lots_level1=3,
        grid_step_pips_base=100,
    )
    curve = margin_safety_curve(deposits=[1000.0, 5000.0, 20000.0, 100000.0], **kwargs)

    fractions = [row["margin_fraction_of_deposit"] for row in curve]
    pips = [row["pips_beyond_max_depth_to_zero_equity"] for row in curve]
    assert fractions == sorted(fractions, reverse=True)  # bigger deposit -> smaller fraction eaten
    assert pips == sorted(pips)  # bigger deposit -> more survivable pips
    # the deposit-independent geometry must be IDENTICAL across every row -
    # only the deposit changes the outcome, not the worst-case exposure itself
    assert len({row["worst_case_margin_usd"] for row in curve}) == 1
    assert len({row["worst_case_floating_loss_usd"] for row in curve}) == 1


def test_margin_safety_curve_from_config_matches_check_from_config():
    from python_bridge.config import SupervisorConfig
    from python_bridge.margin_check import check_from_config, margin_safety_curve_from_config

    cfg = SupervisorConfig(
        symbol="EURUSD",
        lots_base_buy=0.01, mult_stop_base_buy=8, max_lot_base_buy=10.0,
        multi_lots_factor_base_buy=1.5, mult_start_base_buy=3,
        grid_step_base_pips_buy=100, max_open_orders_base_buy=10,
    )
    deposits = [1000.0, 10000.0, 50000.0]
    curve = margin_safety_curve_from_config(cfg, "buy", deposits, leverage=500,
                                            price=1.10, pip_size=0.0001)
    for deposit, row in zip(deposits, curve):
        want = check_from_config(cfg, "buy", deposit, leverage=500, price=1.10, pip_size=0.0001)
        assert row["worst_case_margin_usd"] == want.worst_case_margin_usd
        assert row["pips_beyond_max_depth_to_zero_equity"] == want.pips_beyond_max_depth_to_zero_equity


def test_check_accepts_conservative_config_as_safe():
    result = check(
        deposit=10000.0,
        leverage=500,
        price=1.10,
        base_lot=0.01,
        mult_stop=4,
        max_lot_coef=3.0,
        multi_lots_factor=1.2,
        multi_lots_level1=3,
        grid_step_pips_base=100,
        safety_fraction=0.5,
    )
    assert result.safe


def test_floating_loss_grows_with_more_levels():
    kwargs = dict(
        base_lot=0.01, mult_stop=8, max_lot_coef=20.0, multi_lots_factor=1.5,
        multi_lots_level1=3, grid_step_pips_base=100, price=1.10, pip_size=0.0001,
    )
    shallow = worst_case_floating_loss_usd(max_open_orders=5, **kwargs)
    deep = worst_case_floating_loss_usd(max_open_orders=15, **kwargs)
    assert deep > shallow


def test_real_incident_probe_final_config_is_flagged_unsafe():
    """Regression test for the exact real-world incident (2026-07-05) that
    motivated this fix: best_config_probe_final.json's params passed the
    OLD margin-only, mult_stop-only pre-flight check (it was picked as
    optuna's "best" trial), then reproducibly (confirmed via two identical
    MT5 Tester passes) opened a grid to level 15 (max_open_orders) and lost
    $10,591 in a single cycle - while using under 5% of the deposit in
    margin the whole way, meaning only the floating-loss dimension could
    ever have caught it."""
    result = check(
        deposit=10000.0,
        leverage=500,
        price=1.10,
        base_lot=0.01,
        mult_stop=8,
        max_lot_coef=13.292371635332167,
        multi_lots_factor=2.109224829303278,
        multi_lots_level1=3,
        grid_step_pips_base=53,
        safety_fraction=0.5,
    )
    assert not result.safe
    # confirms it's specifically the floating-loss dimension doing the work,
    # not margin (which stays low at this leverage/lot size)
    assert result.margin_fraction_of_deposit < 0.5
    assert result.floating_loss_fraction_of_deposit > 0.5


def test_real_incident_2d95b2e9_config_is_flagged_unsafe_by_pips_buffer():
    """Regression test for the 2026-07-06 incident: this config (one of the
    optimization campaign's top-5, picked because it passed the then-current
    margin_check with floating_loss_fraction_of_deposit only ~0.28, "safe")
    reproducibly hit max_open_orders (level 15) on a real MT5 Tester pass
    and kept losing as price moved further (from level 15's ~1.07159 entry
    to a ~1.16284 stop-out price - roughly 900 further pips): a real broker
    stop-out closed it at -$17,584 on a $10,000 deposit, ~6x worse than
    worst_case_floating_loss_usd alone predicted. The old check() (margin +
    floating-loss-at-max-depth only) marked this config safe.

    Note: pips_beyond_max_depth_to_zero_equity() only sees the STATIC
    grid_step_pips_base (9 here), not the schedule/ADX-driven grid_step the
    real run actually used at the time (which was evidently much wider -
    the real levels spanned ~342 pips from level 1 to level 15, vs this
    static model's much narrower assumption), so its ~390-pip estimate
    undershoots the ~900 real pips that actually occurred - it is still an
    approximation, not a bit-exact reproduction. The point of this
    regression test is the comparison: even this undershot estimate is far
    short of the real move, so a min_pips_buffer sized to what actually
    happened correctly flags the config, where the old two-dimensional
    check could not have."""
    kwargs = dict(
        deposit=10000.0,
        leverage=500,
        price=1.08,
        base_lot=0.01,
        mult_stop=11,
        max_lot_coef=18.07314645663423,
        multi_lots_factor=1.7656864300543884,
        multi_lots_level1=3,
        grid_step_pips_base=9,
        safety_fraction=0.6,
    )
    result = check(**kwargs, min_pips_buffer=900.0)

    # the old-style dimensions alone would have called this "safe"
    assert result.margin_fraction_of_deposit < 0.6
    assert result.floating_loss_fraction_of_deposit < 0.6

    # a buffer sized to what actually happened (~900 pips) correctly flags
    # this config as unsafe, even though the model's own pips estimate
    # undershoots the real move (see docstring above)
    assert not result.safe
    assert result.pips_beyond_max_depth_to_zero_equity < 900.0
