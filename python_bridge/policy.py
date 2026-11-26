from __future__ import annotations

from .config import SupervisorConfig
from .probe import ProbeReading
from .regime import RegimeReading


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def _side_allows_first_order(cfg: "SupervisorConfig", side: str) -> bool:
    """The .set's own S_/B_OpenFirstOrder for this side (defines.mqh:847,
    assigned with the NON-reflecting bs() macro). Defaults True for configs
    that were not built from a .set, so a from-scratch campaign is unchanged."""
    return bool(getattr(cfg, f"open_first_order_base_{side}", True))


def _side_allows_trading(cfg: "SupervisorConfig", side: str) -> bool:
    """The .set's TradeBuy/TradeSell master switch, mapped onto open_positions
    the same way static_engine_settings() maps it (config.py). Latent in the
    2026-07 sweep - no job there disables a side this way - but it is the same
    "supervisor re-enables what the preset disabled" bug as open_first_order,
    and single-direction .sets are common in the wild."""
    return bool(getattr(cfg, "trade_buy" if side == "buy" else "trade_sell", True))


def build_overrides(
    reading: RegimeReading,
    cfg: SupervisorConfig,
    side: str,
    long_probe: ProbeReading | None = None,
    short_probe: ProbeReading | None = None,
) -> dict:
    """side: "buy" or "sell" - reads that side's OWN base fields
    (cfg.grid_step_base_pips_buy vs _sell, etc., 2026-07-11 expansion).
    Before 2026-07-11 this returned the SAME dict for both sides (one
    shared SupervisorConfig, no independent buy/sell) - the trend
    kill-switch and probe-depth TRIGGER stay direction-agnostic by design
    (one shared regime reading, one shared "how deep would a probe grid
    be" signal - we still don't single out a side for WHEN to react), only
    the resulting override VALUES now come from that side's own geometry.
    See logic/bridge/bridge_command.mqh for what each field does."""
    if cfg.use_adx_gate and reading.is_trending:
        # Direction-agnostic kill-switch: block NEW cycles on both sides, but
        # do not freeze grids already in flight. open_positions gates both
        # is_can_open_first_order() AND is_can_add_order() in logic_handler.mqh
        # (it's ANDed at the top of is_can_open_order()) - setting it False
        # would also stop an in-progress grid from adding its next level,
        # trapping it at whatever depth the trend happened to start at with
        # an averaged TP it may never reach. open_first_order alone only
        # gates brand-new cycles, which is the actual intent here.
        #
        # use_adx_gate=False (ROADMAP.md V5, 2026-07-11): a REAL off switch -
        # the trend kill-switch never fires regardless of the actual ADX
        # reading. Does not touch vol_ratio-based grid/lot scaling below
        # (ATR-driven, a separate mechanism) - "off" only means this
        # specific kill-switch branch is unreachable.
        return {"open_positions": _side_allows_trading(cfg, side),
                "open_first_order": False}

    vol_ratio = _clamp(reading.vol_ratio, cfg.vol_ratio_min, cfg.vol_ratio_max)

    grid_step_base = getattr(cfg, f"grid_step_base_pips_{side}")
    take_proffit_base = getattr(cfg, f"take_proffit_base_pips_{side}")
    multi_lots_factor_base = getattr(cfg, f"multi_lots_factor_base_{side}")

    grid_step = _clamp(
        round(grid_step_base * vol_ratio),
        cfg.grid_step_min_pips,
        cfg.grid_step_max_pips,
    )
    take_proffit = _clamp(
        round(take_proffit_base * vol_ratio),
        cfg.take_proffit_min_pips,
        cfg.take_proffit_max_pips,
    )
    # Widen the grid as volatility rises, and dial the multiplier back at the
    # same time (sqrt-dampened so a single volatility spike doesn't overreact).
    multi_lots_factor = _clamp(
        multi_lots_factor_base / (vol_ratio ** 0.5),
        cfg.multi_lots_factor_min,
        cfg.multi_lots_factor_max,
    )

    if cfg.use_probe and long_probe is not None and short_probe is not None:
        # A minimal fixed-parameter grid simulated on the same price series
        # answers "how deep would a grid started now already be", tailored
        # to this strategy's own geometry rather than a generic indicator.
        # Symmetric TRIGGER by construction, same reasoning as the trend
        # kill-switch: we don't single out a side for WHEN to react, only
        # react to depth being reached.
        probe_max_levels = max(long_probe.levels, short_probe.levels)

        if probe_max_levels >= cfg.probe_level_threshold:
            grid_step = _clamp(
                round(grid_step / cfg.probe_cut_multiplier),
                cfg.grid_step_min_pips,
                cfg.grid_step_max_pips,
            )
            multi_lots_factor = _clamp(
                multi_lots_factor * cfg.probe_cut_multiplier,
                cfg.multi_lots_factor_min,
                cfg.multi_lots_factor_max,
            )

    return {
        # These two are the SUPERVISOR's switches, but they must never
        # re-enable what the .set itself disabled: S_/B_OpenFirstOrder is what
        # makes a preset "BuyOnly"/"SellOnly", and TradeBuy/TradeSell is the
        # EA's master per-side switch. Returning a flat True here overwrote
        # both on every schedule row, so the adaptive path traded a side the
        # real EA never touched - AUDNZD_s2 ran 140 SELL baskets against MT5's
        # 0, and that side's +1183 was essentially the whole -70.9% "engine
        # gap" (core #108, 2026-07-22). AND-ing keeps the supervisor free to
        # DISABLE, never to enable.
        "open_positions": _side_allows_trading(cfg, side),
        "open_first_order": _side_allows_first_order(cfg, side),
        "grid_step": int(grid_step),
        "take_proffit": int(take_proffit),
        "multi_lots_factor": round(multi_lots_factor, 3),
        "mult_stop": getattr(cfg, f"mult_stop_base_{side}"),
        "max_lot": getattr(cfg, f"max_lot_base_{side}"),
    }
