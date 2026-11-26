"""SymbolSpec (task #19): the EURUSD fallback must be BIT-IDENTICAL to the
historical hardcodes (the determinism gate depends on it), and the P&L
unit math must pick contract size for USD-profit pairs vs
tick_value/tick_size for crosses."""

from python_bridge import symbol_spec
from python_bridge.engine.costs import CommissionSettings, SwapSettings


def test_eurusd_fallback_is_bit_identical_to_the_old_hardcodes():
    spec = symbol_spec.load("EURUSD")
    assert spec.usd_per_unit_per_lot == 100_000.0
    assert spec.pip_size == 0.00001 * 10.0
    # swap/commission objects equal the engine defaults exactly
    assert spec.swap_settings() == SwapSettings()
    assert spec.commission_settings() == CommissionSettings()
    assert spec.stops_level == 0 and spec.freeze_level == 0


def test_usd_profit_pair_uses_contract_size_verbatim():
    spec = symbol_spec.SymbolSpec(
        symbol="XAUUSD", digits=2, point=0.01, contract_size=100.0,
        volume_min=0.01, volume_step=0.01, volume_max=500.0,
        stops_level=0, freeze_level=0, swap_mode=1,
        swap_long=-60.0, swap_short=19.0, swap_rollover3days=3,
        tick_value=1.0, tick_size=0.01,
        currency_base="XAU", currency_profit="USD", currency_margin="XAU",
    )
    assert spec.usd_per_unit_per_lot == 100.0     # contract, NOT tick_value/tick_size
    assert spec.pip_size == 0.01                  # 2 digits -> pip == point
    assert spec.swap_settings().long_points_per_day == -60.0


def test_cross_pair_falls_back_to_tick_value_snapshot():
    spec = symbol_spec.SymbolSpec(
        symbol="USDJPY", digits=3, point=0.001, contract_size=100000.0,
        volume_min=0.01, volume_step=0.01, volume_max=500.0,
        stops_level=0, freeze_level=0, swap_mode=1,
        swap_long=1.0, swap_short=-25.0, swap_rollover3days=3,
        tick_value=0.65, tick_size=0.001,
        currency_base="USD", currency_profit="JPY", currency_margin="USD",
    )
    assert spec.usd_per_unit_per_lot == 0.65 / 0.001
    assert spec.pip_size == 0.001 * 10.0          # 3 digits -> pip = 10 points
