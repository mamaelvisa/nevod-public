# -*- coding: utf-8 -*-
"""Real-data regression for the 2026-07-11 buy/sell search-space expansion
(user request: "find asymmetric sets and test against them"): every field
in these two paths is exercised with numbers pulled from GENUINELY
asymmetric real .set files (not a dormant ReflectSellSettingsToBuy case) -
not synthetic/hand-picked values, so a mismatch here would be a real
regression against something the original author actually configured.

Two sets, two different roles:
- gbpusd (sets/Setka и настройки/.../gbpusd - мульт 1.4+ - Роботест.set):
  every differing field sits INSIDE the supervisor's own live-override
  clamp range (bridge_apply.mqh's SUP_MIN/MAX_* - see engine/settings.py) -
  a clean "does the new per-side plumbing reproduce the real numbers
  exactly" case.
- xau_current2.set (sets/Выопченные сеты/): several fields (mult_stop=37,
  multi_lots_factor=15.0, max_lot=98.0/73.0) exceed the supervisor's
  clamp range - a real .set can carry those directly (no supervisor
  involved), but a LIVE ADX-supervisor override can never send them (the
  real EA's bridge_apply.mqh clamps every live override to SUP_MIN/MAX_*
  before applying it). This is a genuine, pre-existing architectural
  boundary of the supervisor mechanism, not a bug in the 2026-07-11
  expansion - this file locks in that the Python port's clamp matches the
  real one exactly, using the real values that hit it."""
from conftest import requires_data          # noqa: E402  (T-174)

import os

from python_bridge import policy
from python_bridge.config import PER_SIDE_STATIC_FIELDS, SupervisorConfig, per_side_engine_overrides
from python_bridge.engine.settings import (
    SUP_MAX_GRID_STEP_PIPS,
    SUP_MAX_LOTS,
    SUP_MAX_MAX_LOT_COEF,
    SUP_MAX_MULT_STOP,
    SUP_MAX_MULTI_LOTS_FACTOR,
    SUP_MAX_TAKE_PROFFIT_PIPS,
    SUP_MIN_GRID_STEP_PIPS,
    SUP_MIN_LOTS,
    SUP_MIN_MAX_LOT_COEF,
    SUP_MIN_MULT_STOP,
    SUP_MIN_MULTI_LOTS_FACTOR,
    SUP_MIN_TAKE_PROFFIT_PIPS,
    EngineSettings,
)
from python_bridge.regime import RegimeReading
from python_bridge.set_converter import convert_file

SETS_ROOT = os.path.join(os.path.dirname(__file__), "..", "sets")
GBPUSD_SET = os.path.join(
    SETS_ROOT, "Setka и настройки", "Setka TLP", "Setka TLP", "Советник Setka v1.43",
    "MQL4", "Presets", "[EA] - Setka v1.43 - 20171103 - gbpusd - мульт 1.4+ - Роботест.set",
)
XAU_SET = os.path.join(SETS_ROOT, "Выопченные сеты", "xau_current2.set")

# T-174: ворота на ТЕ САМЫЕ файлы, которые модуль читает. Прежний
# requires_data("sets") смотрел на sets_tlap_2738/ - он в git и есть везде,
# а sets/ с этими двумя сетами в .gitignore: в свежем worktree модуль
# краснел вместо скипа (05.09, C:/nw3, 6 красных).
_TREE = os.path.join(os.path.dirname(__file__), "..")
pytestmark = [requires_data("path:" + os.path.relpath(_p, _TREE).replace(os.sep, "/"))
              for _p in (XAU_SET, GBPUSD_SET)]

_CALM = RegimeReading(adx=10.0, atr_price=0.001, atr_pips=10.0, vol_ratio=1.0, is_trending=False)


def _cfg_from_set(conv, symbol="EURUSD"):
    """A SupervisorConfig whose per-side fields mirror a real SetConversion
    exactly - dynamic base fields (grid_step/take_proffit/mult_stop/
    multi_lots_factor/max_lot) plus every static PER_SIDE_STATIC_FIELDS
    entry, both sides independently."""
    cfg = SupervisorConfig(symbol=symbol)
    for side, settings in (("buy", conv.long_settings), ("sell", conv.short_settings)):
        setattr(cfg, f"grid_step_base_pips_{side}", settings.grid_step)
        setattr(cfg, f"take_proffit_base_pips_{side}", settings.take_proffit)
        setattr(cfg, f"multi_lots_factor_base_{side}", settings.multi_lots_factor)
        setattr(cfg, f"mult_stop_base_{side}", settings.mult_stop)
        setattr(cfg, f"max_lot_base_{side}", settings.max_lot)
        for cfg_field, eng_field in PER_SIDE_STATIC_FIELDS.items():
            setattr(cfg, f"{cfg_field}_{side}", getattr(settings, eng_field))
    return cfg


def test_static_per_side_fields_match_a_real_asymmetric_set():
    """xau_current2.set genuinely differs on grid_value/multi_lots_level1/
    multi_lots_level2/multi_lots_level2_corr/max_open_orders per side (not
    a ReflectSellSettingsToBuy dormant case - confirmed via the
    2026-07-11 library scan). per_side_engine_overrides must reproduce
    each side's EngineSettings fields EXACTLY - these are never clamped
    (only the 5 dynamic tiered fields go through bridge_apply.mqh's live
    clamp)."""
    conv = convert_file(XAU_SET, strict=False)
    cfg = _cfg_from_set(conv, symbol="XAUUSD")

    # sanity: the source file really is asymmetric on these (not a copy-paste bug in the test)
    assert conv.short_settings.grid_value != conv.long_settings.grid_value
    assert conv.short_settings.multi_lots_level1 != conv.long_settings.multi_lots_level1
    assert conv.short_settings.multi_lots_level2 != conv.long_settings.multi_lots_level2
    assert conv.short_settings.max_open_orders != conv.long_settings.max_open_orders

    for side, settings in (("buy", conv.long_settings), ("sell", conv.short_settings)):
        overrides = per_side_engine_overrides(cfg, side)
        for eng_field, value in overrides.items():
            assert value == getattr(settings, eng_field), (side, eng_field)


def test_dynamic_fields_match_a_real_set_when_inside_the_supervisor_clamp():
    """The gbpusd set's grid_step(16/20)/take_proffit(14/12)/mult_stop(15/15)/
    max_lot(0/0)/multi_lots_factor(1.4/1.4) all sit inside the supervisor's
    live-override clamp range - policy.build_overrides in a CALM (non-
    trending, vol_ratio=1.0) regime must reproduce them exactly, per side."""
    conv = convert_file(GBPUSD_SET, strict=False)
    cfg = _cfg_from_set(conv, symbol="GBPUSD")

    for side, settings in (("buy", conv.long_settings), ("sell", conv.short_settings)):
        out = policy.build_overrides(_CALM, cfg, side)
        assert out["grid_step"] == settings.grid_step
        assert out["take_proffit"] == settings.take_proffit
        assert out["mult_stop"] == settings.mult_stop
        assert out["max_lot"] == settings.max_lot
        assert abs(out["multi_lots_factor"] - settings.multi_lots_factor) < 1e-9


def _clamped(cfg, side):
    """policy.build_overrides() itself does NOT clamp mult_stop/max_lot
    (confirmed: it returns cfg's raw base values for those two - only
    grid_step/take_proffit/multi_lots_factor go through _clamp() inside
    it) - the SUP_MIN/MAX_* clamp for ALL 5 tiered fields is applied one
    layer up, in engine/schedule.py's SettingsSchedule._apply() via
    EngineSettings.clamp_supervisor_fields() (dataclasses.replace + clamp,
    mirroring bridge_apply.mqh exactly). Reproduces that exact step here
    without needing a full schedule/engine run."""
    from dataclasses import replace

    from python_bridge.engine.settings import EngineSettings

    overrides = policy.build_overrides(_CALM, cfg, side)
    fields = {k: v for k, v in overrides.items()
             if k in ("open_positions", "open_first_order", "grid_step", "take_proffit",
                      "mult_stop", "multi_lots_factor", "max_lot")}
    return replace(EngineSettings(), **fields).clamp_supervisor_fields()


def test_supervisor_clamp_matches_bridge_apply_for_out_of_range_real_values():
    """xau_current2.set's buy side carries mult_stop=37 (real EA cap is 20
    live-override-side, per SUP_MAX_MULT_STOP - the RAW .set input can be
    higher, defines.mqh's own valid_inte just requires <= MaxOpenOrders),
    multi_lots_factor=15.0 (supervisor cap 3.0) and both sides' max_lot
    (98.0/73.0, cap 50.0). A live ADX-supervisor override can NEVER send
    these exact numbers - bridge_apply.mqh clamps every override to
    SUP_MIN/MAX_* first (applied in engine/schedule.py, one layer above
    policy.py - see _clamped() above). This is a real, pre-existing
    architectural boundary (not something the 2026-07-11 per-side
    expansion introduced) - this test locks in that the clamp lands on
    exactly the same bound the real EA would."""
    conv = convert_file(XAU_SET, strict=False)
    cfg = _cfg_from_set(conv, symbol="XAUUSD")

    assert conv.long_settings.mult_stop > SUP_MAX_MULT_STOP
    assert conv.long_settings.multi_lots_factor > SUP_MAX_MULTI_LOTS_FACTOR
    assert conv.long_settings.max_lot > SUP_MAX_MAX_LOT_COEF
    assert conv.short_settings.max_lot > SUP_MAX_MAX_LOT_COEF

    buy = _clamped(cfg, "buy")
    sell = _clamped(cfg, "sell")

    assert buy.mult_stop == SUP_MAX_MULT_STOP
    assert abs(buy.multi_lots_factor - SUP_MAX_MULTI_LOTS_FACTOR) < 1e-9
    assert buy.max_lot == SUP_MAX_MAX_LOT_COEF
    assert sell.max_lot == SUP_MAX_MAX_LOT_COEF
    # the sell side's mult_stop=0 and multi_lots_factor=1.0 are in-range -
    # must pass through UNCLAMPED, proving this isn't "always clamp to max"
    assert sell.mult_stop == 0
    assert abs(sell.multi_lots_factor - 1.0) < 1e-9

    # grid_step/take_proffit stay within their own (much wider) clamp
    # bounds for this set - sanity that those two aren't spuriously clamped
    for side_out, settings in ((buy, conv.long_settings), (sell, conv.short_settings)):
        assert SUP_MIN_GRID_STEP_PIPS <= side_out.grid_step <= SUP_MAX_GRID_STEP_PIPS
        assert SUP_MIN_TAKE_PROFFIT_PIPS <= side_out.take_proffit <= SUP_MAX_TAKE_PROFFIT_PIPS
        assert side_out.grid_step == settings.grid_step
        assert side_out.take_proffit == settings.take_proffit


def test_clamp_supervisor_fields_also_clamps_lots():
    # 2026-07-15 fix (STATE.md's "DEFAULT_ACTIVE_FIELDS margin-prunes
    # ~100%" finding): `lots` is NOT part of the EA's 5-field live-
    # override mechanism (no real SUP_MIN/MAX_LOTS exists in bridge_
    # apply.mqh) - SUP_MIN/MAX_LOTS is this project's OWN safety ceiling,
    # added to clamp_supervisor_fields() as the one construction path
    # every candidate config goes through (from_supervisor_config()).
    # Before this fix a config with lots way outside [0.01, 1.0] (e.g. a
    # widened AUTHOR_RANGES sample, or a hand-built SupervisorConfig)
    # reached the engine completely unclamped.
    too_high = EngineSettings(lots=25.0).clamp_supervisor_fields()
    assert too_high.lots == SUP_MAX_LOTS

    too_low = EngineSettings(lots=0.0001).clamp_supervisor_fields()
    assert too_low.lots == SUP_MIN_LOTS

    in_range = EngineSettings(lots=0.05).clamp_supervisor_fields()
    assert in_range.lots == 0.05  # unclamped passthrough, not "always clamp"


def test_worker_style_construction_reproduces_the_real_set_end_to_end():
    """The strongest check: builds each side's engine TWO ways over the
    SAME synthetic tick series and requires bit-identical cycles.
    Path A (traditional, long-proven): conv.long_settings/short_settings
    straight from set_converter, no schedule - what verify_set.py and
    every other single-.set tool in this project already does.
    Path B (new, 2026-07-11): base built via per_side_engine_overrides()
    (the static fields) + ONE schedule row applying the set's own
    grid_step/take_proffit/mult_stop/multi_lots_factor/max_lot per side
    (the dynamic fields, gbpusd's real values - all inside the supervisor
    clamp, so no clamp divergence to account for) - exactly the shape
    supervisor_worker.py now builds for every trial.
    If A and B disagree, the 2026-07-11 per-side plumbing doesn't actually
    reproduce a real asymmetric config's trading behavior."""
    import numpy as np
    import pandas as pd

    from python_bridge.engine.fills import ExecutionDelayModel
    from python_bridge.engine.schedule import SettingsSchedule
    from python_bridge.engine.settings import EngineSettings
    from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine

    import dataclasses as dc

    conv = convert_file(GBPUSD_SET, strict=False)
    # this set has the native candle filter ON (3, the EA's shipped default) -
    # out of scope here (separately MT5-tick-parity-verified, ENGINE_PARITY.md
    # 07.07); neutralized on both paths so this test stays about per-side
    # grid/lot geometry, not the filter's own M1-bar plumbing. FinalGridDate
    # is this real file's own expired 2020-12-30 (blocks every first order
    # against a 2025 tick series - correct EA behavior, just not what this
    # test is checking) and max_spread=5 points is narrower than the
    # synthetic spread below - both overridden to "wide open" on both paths,
    # same as every other backtest tool in this project already does.
    _open = dict(candles_for_open_first_order=0, final_stop_trading=np.datetime64("2099-01-01"), max_spread=0)
    long_settings = dc.replace(conv.long_settings, **_open)
    short_settings = dc.replace(conv.short_settings, **_open)
    cfg = _cfg_from_set(conv, symbol="GBPUSD")
    assert cfg.candles_for_open_first_order == 0
    pip_size, contract_size = 0.0001, 100_000.0

    rng = np.random.default_rng(11)
    n = 6000
    mid = 1.2700 + rng.normal(0, 0.00035, n).cumsum()
    times = pd.date_range("2025-01-01", periods=n, freq="90s").to_numpy()
    spread = 0.00015
    ticks = pd.DataFrame({"time": times, "bid": mid, "ask": mid + spread})

    def _run(settings: EngineSettings, is_buy: bool, schedule=None):
        engine = VectorizedTickGridEngine(
            settings, pip_size=pip_size, contract_size=contract_size, is_buy=is_buy,
            delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
            schedule=schedule,
        )
        return engine.run(ticks)

    def _cycle_key(cycles):
        return [(c.direction, c.levels, str(c.open_time), str(c.close_time), round(c.profit, 6))
                for c in cycles]

    # Path A: traditional, no schedule
    a_long = _run(long_settings, is_buy=True)
    a_short = _run(short_settings, is_buy=False)

    # Path B: 2026-07-11 per-side worker construction
    def _make_base(side):
        return EngineSettings(mult_stop=0, max_lot=0.0, **per_side_engine_overrides(cfg, side))

    def _row(settings):
        return {"open_positions": True, "open_first_order": True,
                "grid_step": settings.grid_step, "take_proffit": settings.take_proffit,
                "mult_stop": settings.mult_stop, "multi_lots_factor": settings.multi_lots_factor,
                "max_lot": settings.max_lot}

    rows = [{"time": int(times[0].astype("datetime64[s]").astype("int64")) - 1,
            "long": _row(long_settings), "short": _row(short_settings)}]
    base_long, base_short = _make_base("buy"), _make_base("sell")
    b_long = _run(base_long, is_buy=True, schedule=SettingsSchedule(base_long, rows, side="long"))
    b_short = _run(base_short, is_buy=False, schedule=SettingsSchedule(base_short, rows, side="short"))

    assert len(a_long) > 0 and len(a_short) > 0, "test tick series produced no cycles at all - widen it"
    assert _cycle_key(a_long) == _cycle_key(b_long)
    assert _cycle_key(a_short) == _cycle_key(b_short)


def test_trending_kill_switch_still_direction_agnostic():
    """The kill-switch trigger stays shared (one regime reading, no
    per-side singling-out) even though the resulting VALUES are per-side
    now - both sides get the same open_positions/open_first_order pair."""
    trending = RegimeReading(adx=50.0, atr_price=0.001, atr_pips=10.0, vol_ratio=1.0, is_trending=True)
    conv = convert_file(GBPUSD_SET, strict=False)
    cfg = _cfg_from_set(conv, symbol="GBPUSD")
    buy = policy.build_overrides(trending, cfg, "buy")
    sell = policy.build_overrides(trending, cfg, "sell")
    assert buy == sell == {"open_positions": True, "open_first_order": False}


def test_use_adx_gate_false_is_a_real_off_switch():
    """ROADMAP.md V5: before use_adx_gate existed, "off" could only mean
    tuning adx_trend_threshold somewhere the gate never fires - not a real
    toggle. use_adx_gate=False must disable the kill-switch branch
    UNCONDITIONALLY, even on a reading that would otherwise trip it."""
    trending = RegimeReading(adx=90.0, atr_price=0.001, atr_pips=10.0, vol_ratio=1.0, is_trending=True)
    conv = convert_file(GBPUSD_SET, strict=False)
    cfg_on = _cfg_from_set(conv, symbol="GBPUSD")
    assert cfg_on.use_adx_gate is True  # default unchanged
    assert policy.build_overrides(trending, cfg_on, "buy") == {"open_positions": True, "open_first_order": False}

    cfg_off = _cfg_from_set(conv, symbol="GBPUSD")
    cfg_off.use_adx_gate = False
    out = policy.build_overrides(trending, cfg_off, "buy")
    assert out["open_first_order"] is True  # kill-switch did NOT fire despite is_trending=True
    assert out["grid_step"] == conv.long_settings.grid_step  # fell through to the normal calm-branch math
