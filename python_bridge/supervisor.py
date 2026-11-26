from __future__ import annotations

import argparse
import logging
import time

from . import mt5_feed, symbol_spec
from .config import SupervisorConfig, ladder_margin_overrides
from .margin_check import check as margin_check
from .policy import build_overrides
from .regime import RegimeTracker
from .write_command import write_command

log = logging.getLogger("supervisor")


def _margin_preflight(cfg: SupervisorConfig, pip_size: float, base_lot: float,
                      safety_fraction: float) -> None:
    """The campaigns' margin_check pre-flight, applied to the LIVE account at
    startup (added 2026-07-10 - until then nothing between a SupervisorConfig
    and the real account ever sized the worst-case grid: campaigns prune
    unsafe configs, but the live path took whatever load_best returned on
    faith). Uses the BASE grid step, same convention as the campaign prune -
    vol_ratio scaling can widen it up to vol_ratio_max intraday, so this is
    a floor, not a ceiling, on the worst case. Raises SystemExit on breach:
    refusing to start is the point - the operator can resize --base-lot or
    consciously override with --skip-margin-check."""
    balance, leverage = mt5_feed.account_snapshot()
    price = mt5_feed.current_price(cfg.symbol)
    spec = symbol_spec.load(cfg.symbol, allow_fetch=True)

    result = margin_check(
        deposit=balance, leverage=leverage, price=price, base_lot=base_lot,
        mult_stop=cfg.mult_stop_base, max_lot_coef=cfg.max_lot_base,
        multi_lots_factor=cfg.multi_lots_factor_base,
        multi_lots_level1=cfg.mult_start_base,
        grid_step_pips_base=cfg.grid_step_base_pips, safety_fraction=safety_fraction,
        pip_size=pip_size, contract_size=spec.usd_per_unit_per_lot,
        # PLAN_CORE §3: a learned config may carry tuned ladder geometry -
        # the live pre-flight must size the SAME ladder the account trades
        ladder=ladder_margin_overrides(cfg),
    )

    if not result.safe:
        log.error(
            "margin pre-flight FAILED for %s on the live account (balance $%.2f, leverage 1:%d, "
            "price %.5f, base_lot %s): worst-case margin $%.2f (%.1f%% of balance), worst-case "
            "floating loss $%.2f (%.1f%%), room past max grid depth %.0f pips - refusing to start. "
            "Reduce --base-lot, fund the account, or override with --skip-margin-check.",
            cfg.symbol, balance, leverage, price, base_lot,
            result.worst_case_margin_usd, 100 * result.margin_fraction_of_deposit,
            result.worst_case_floating_loss_usd, 100 * result.floating_loss_fraction_of_deposit,
            result.pips_beyond_max_depth_to_zero_equity,
        )
        raise SystemExit(2)

    log.info(
        "margin pre-flight ok: worst-case margin $%.2f (%.1f%%), floating loss $%.2f (%.1f%%), "
        "%.0f pips of room past max depth on balance $%.2f",
        result.worst_case_margin_usd, 100 * result.margin_fraction_of_deposit,
        result.worst_case_floating_loss_usd, 100 * result.floating_loss_fraction_of_deposit,
        result.pips_beyond_max_depth_to_zero_equity, balance,
    )


def run(cfg: SupervisorConfig, base_lot: float = 0.01,
        margin_safety_fraction: float = 0.5, skip_margin_check: bool = False) -> None:
    mt5_feed.connect()

    try:
        pip_size = mt5_feed.symbol_pip_size(cfg.symbol)

        if skip_margin_check:
            log.warning("margin pre-flight SKIPPED by --skip-margin-check - "
                        "nothing has sized this config against the live account")
        else:
            _margin_preflight(cfg, pip_size, base_lot, margin_safety_fraction)

        tracker = RegimeTracker(cfg.adx_trend_threshold, cfg.adx_release_threshold, cfg.vol_baseline_bars)
        seq = 0

        while True:
            seq += 1

            try:
                df = mt5_feed.fetch_rates(cfg.symbol, cfg.timeframe, cfg.bars)
                reading = tracker.update(df, cfg.adx_period, cfg.atr_period, pip_size)

                if reading is None:
                    log.warning("indicators not warmed up yet (need more bars), skipping this cycle")
                else:
                    # buy/sell independent since 2026-07-11 (were the SAME
                    # dict for both - one shared SupervisorConfig, no
                    # per-side split).
                    long_overrides = build_overrides(reading, cfg, "buy")
                    short_overrides = build_overrides(reading, cfg, "sell")
                    write_command(
                        symbol=cfg.symbol,
                        long_overrides=long_overrides,
                        short_overrides=short_overrides,
                        ttl_sec=cfg.ttl_sec,
                        seq=seq,
                        file_name=cfg.command_file_name,
                    )
                    log.info(
                        "adx=%.1f vol_ratio=%.2f trending=%s -> long=%s short=%s",
                        reading.adx, reading.vol_ratio, reading.is_trending,
                        long_overrides, short_overrides,
                    )
            except Exception:
                # A single bad cycle must not crash the loop — but it also
                # must not paper over a real outage: if fetch/write keeps
                # failing, the EA's ttl_sec lease simply expires and it falls
                # back to its own static inputs on its own.
                log.exception("cycle failed, will retry next poll")

            time.sleep(cfg.poll_interval_sec)
    except KeyboardInterrupt:
        log.info("stopping - no more heartbeats will be written; EA reverts to its input defaults within ttl_sec")
    finally:
        mt5_feed.shutdown()


def main() -> None:
    parser = argparse.ArgumentParser(description="Setka volatility/regime supervisor")
    parser.add_argument("symbol", help="must match CURRENT_SYMBOL as seen by the EA, e.g. EURUSD or EURUSD.a")
    parser.add_argument("--timeframe", default="H1", choices=["M1", "M5", "M15", "M30", "H1", "H4", "D1"])
    parser.add_argument("--poll-interval", type=int, default=5, help="seconds between decisions/heartbeats")
    parser.add_argument("--ttl", type=int, default=30, help="seconds; keep well above --poll-interval")
    parser.add_argument("--command-file", default=None, help="override the auto-derived command file name")
    parser.add_argument(
        "--no-learned-config",
        action="store_true",
        help="ignore setka_best_config_<symbol>.json even if present and use the hardcoded defaults "
             "(without this flag a missing learned config is a startup ERROR, not a silent fallback)",
    )
    parser.add_argument(
        "--base-lot", type=float, default=0.01,
        help="first-level lot for the startup margin pre-flight; MUST match the loaded .set's "
             "S_MinLot/B_MinLot - the supervisor cannot read the EA's set file itself (default 0.01)",
    )
    parser.add_argument(
        "--margin-safety-fraction", type=float, default=0.5,
        help="max fraction of balance the worst-case grid may claim in the pre-flight (default 0.5)",
    )
    parser.add_argument(
        "--skip-margin-check", action="store_true",
        help="start even if the worst-case grid oversizes the live account (NOT recommended)",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    if args.no_learned_config:
        cfg = SupervisorConfig(symbol=args.symbol, timeframe=args.timeframe)
        log.warning("running on hardcoded defaults (--no-learned-config): %s", cfg)
    else:
        try:
            cfg = SupervisorConfig.load_best(args.symbol, args.timeframe)
        except FileNotFoundError as e:
            raise SystemExit(f"ERROR: {e}")
        log.info("loaded config for %s: %s", args.symbol, cfg)

    cfg.poll_interval_sec = args.poll_interval
    cfg.ttl_sec = args.ttl
    cfg.command_file_name = args.command_file
    run(cfg, base_lot=args.base_lot, margin_safety_fraction=args.margin_safety_fraction,
        skip_margin_check=args.skip_margin_check)


if __name__ == "__main__":
    main()
