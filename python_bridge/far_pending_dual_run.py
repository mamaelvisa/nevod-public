"""TLAP T12 dual-run harness (docs/TLAP_BACKLOG.md, 2026-07-17): run the
SAME .set through the engine once per FarPendingOrdersDelete mode and
report the divergence - the tlap community's own standard retest practice
(knowledge/tlap_thread_distillation.md E.3: "ретест каждого сета... в
обоих режимах FarPendingOrdersDelete" - the same set famously lived in
one mode and blew up in the other).

Library-first per this project's GUI-readiness discipline: compare_modes()
is the API, scripts/far_pending_dual_run.py the thin CLI. Engine-level on
purpose (mirrors scripts/addon_experiment.py's pass1_fast building blocks,
NOT the SupervisorConfig/run_one_trial path): far_pending_orders_delete is
deliberately NOT a SupervisorConfig field - a non-TUNABLE_FIELDS dataclass
field would be invisible to catalog/hashing.py's param_hash, so two runs
differing ONLY in this mode would dedup-collide as "the same config",
silently reusing one mode's result for the other (the exact wrong-number
class the dedup layer exists to prevent).

The modes themselves are a PROSE-DERIVED port (no MQL source in this
tree, not A/B-verifiable against the current pre-1.46 release5 binary) -
see EngineSettings.far_pending_orders_delete. This harness is how the
port gets exercised against real ticks TODAY; a real-EA A/B remains
blocked until a v1.52+ binary exists (docs/TLAP_BACKLOG.md's blocked-mt5
section)."""

from __future__ import annotations

import dataclasses
from datetime import datetime

from . import report, symbol_spec, tick_cache
from .addon_grids import resolve_filter_bars
from .engine.fills import ExecutionDelayModel
from .engine.settings import EngineSettings
from .engine.tick_core import GateTimers
from .engine.tick_core_fast import VectorizedTickGridEngine
from .engine.tick_core_fast_interleaved import run_interleaved_fast
from .set_converter import SetConversion, convert_file

FAR_PENDING_MODES = ("delete_none", "delete_all_always",
                     "delete_far_on_max_open_orders", "delete_near_on_max_open_orders")

# The community's standard retest pair (E.3) - the default comparison;
# pass all 4 via modes= for the full matrix.
DEFAULT_MODE_PAIR = ("delete_none", "delete_all_always")


def _run_one_mode(conv: SetConversion, symbol: str, ticks, mode: str,
                   deposit: float, stop_out_level_percent: float,
                   account_leverage: int) -> dict:
    spec = symbol_spec.load(symbol)
    pip_size = tick_cache.load_pip_size(symbol)
    gates = GateTimers()
    bars = (resolve_filter_bars(symbol, conv.candle_filter_tf_minutes, None, None, ticks=ticks)
            if conv.short_settings.candles_for_open_first_order else None)

    def make(is_buy: bool) -> VectorizedTickGridEngine:
        base = conv.long_settings if is_buy else conv.short_settings
        base = dataclasses.replace(base, far_pending_orders_delete=mode)
        extra = {} if symbol == "EURUSD" else {"point_size": spec.point}
        return VectorizedTickGridEngine(
            base, pip_size=pip_size, contract_size=spec.usd_per_unit_per_lot,
            is_buy=is_buy, delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
            account_leverage=account_leverage, swap_settings=spec.swap_settings(),
            commission_settings=spec.commission_settings(), shared_gates=gates,
            margin_hedged=spec.margin_hedged or None, collect_float_curve=False,
            first_order_bars=bars, **extra)

    short_engine, long_engine = make(False), make(True)
    short_cycles, long_cycles = run_interleaved_fast(
        short_engine, long_engine, ticks, account_guards=conv.guards,
        deposit=deposit, stop_out_level_percent=stop_out_level_percent)
    all_cycles = [c for c in (short_cycles + long_cycles) if c.closed]
    metrics = report.compute_metrics(all_cycles, reference_deposit=deposit)
    return {
        "mode": mode,
        "metrics": metrics,
        "cycles": len(all_cycles),
        "stopped_out_at": str(short_engine.stopped_out_at or long_engine.stopped_out_at or ""),
    }


def compare_modes(set_path: str, symbol: str, date_from: datetime, date_to: datetime,
                   modes: tuple[str, ...] = DEFAULT_MODE_PAIR,
                   deposit: float = 10_000.0, stop_out_level_percent: float = 50.0,
                   account_leverage: int = 500, strict: bool = False) -> dict:
    """Runs `set_path` once per mode over the cached tick window and
    returns {"per_mode": [...], "divergence": {...}, "warnings": [...]}.
    Ticks come from the local cache only (require_cache semantics via
    assert_data_verified - same only-verified-data gate every worker
    uses); this never touches MT5."""
    unknown_modes = set(modes) - set(FAR_PENDING_MODES)
    if unknown_modes:
        raise ValueError(f"unknown FarPendingOrdersDelete mode(s): {sorted(unknown_modes)}")

    conv = convert_file(set_path, strict=strict)
    extra_warnings: list[str] = []
    if conv.short_settings.gap_control != "op_stop" and conv.long_settings.gap_control != "op_stop":
        # Found immediately on the first real demo run (2026-07-17, the
        # Старик EURUSD set): GapControl=0 means the engine never places
        # pending stops at all, so every FarPendingOrdersDelete mode is
        # VACUOUSLY identical - a correct result that reads like a broken
        # harness unless said out loud.
        extra_warnings.append(
            f"gap_control={conv.short_settings.gap_control!r}: this set never places pending "
            f"stops, so all FarPendingOrdersDelete modes are VACUOUSLY identical - pick an "
            f"op_stop (GapControl=2) set for a meaningful comparison"
        )
    quality = tick_cache.assert_data_verified(symbol, date_from, date_to)
    ticks = tick_cache.load_or_fetch_mmap(symbol, date_from, date_to, require_cache=True)

    per_mode = [
        _run_one_mode(conv, symbol, ticks, mode, deposit, stop_out_level_percent, account_leverage)
        for mode in modes
    ]

    baseline = per_mode[0]["metrics"]
    divergence = {}
    for entry in per_mode[1:]:
        m = entry["metrics"]
        divergence[entry["mode"]] = {
            "net_profit_delta": round((m.get("net_profit") or 0.0) - (baseline.get("net_profit") or 0.0), 2),
            "trades_delta": (m.get("trades") or 0) - (baseline.get("trades") or 0),
            "equity_max_drawdown_delta": round(
                (m.get("equity_max_drawdown") or 0.0) - (baseline.get("equity_max_drawdown") or 0.0), 2),
            "identical": (m.get("net_profit") == baseline.get("net_profit")
                          and m.get("trades") == baseline.get("trades")),
        }

    return {
        "set_path": set_path, "symbol": symbol,
        "period": (date_from.strftime("%Y-%m-%d"), date_to.strftime("%Y-%m-%d")),
        "baseline_mode": modes[0],
        "per_mode": per_mode,
        "divergence": divergence,
        "warnings": (conv.warnings or []) + extra_warnings
                    + ([f"tick quality: {quality}"] if quality else []),
    }
