# -*- coding: utf-8 -*-
"""Task #105 follow-up (2026-07-18): per-order tracing for GBPJPY cycles
still unverified after the vol-candle rounding fix (SELL 01-16, both BUY
cycles). Substitutes the plain per-tick `TickGridEngine` for `Vectorized
TickGridEngine` (same technique already used successfully for the SELL
01-02/01-09 cycles - they're byte-identical, this project's own earlier
cross-check) and hooks `_add_level`/`_open_first_order` to record every
order's (time, price, lvl) - the cycle summary alone (levels/open/close/
profit) doesn't retain per-level detail once a cycle closes.

  python scripts/trace_cycle.py sell   # SELL side, whole month
  python scripts/trace_cycle.py buy    # BUY side, whole month
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import python_bridge.engine.tick_core_fast as _tcf  # noqa: E402
from python_bridge.engine.tick_core import TickGridEngine  # noqa: E402

_tcf.VectorizedTickGridEngine = TickGridEngine  # adapter: same constructor (subclass), plain per-tick loop

EVENTS: list[dict] = []
_orig_add_level = TickGridEngine._add_level
_orig_open_first = TickGridEngine._open_first_order


def _patched_add_level(self, time, price):
    ok = _orig_add_level(self, time, price)
    if ok:
        o = self.orders[-1]
        EVENTS.append({"kind": "add", "time": str(time), "price": o.open_price,
                        "lvl": o.lvl, "lot": o.lot, "is_buy": self.is_buy})
    return ok


def _patched_open_first(self, time, price):
    ok = _orig_open_first(self, time, price)
    if ok:
        o = self.orders[-1]
        EVENTS.append({"kind": "first", "time": str(time), "price": o.open_price,
                        "lvl": o.lvl, "lot": o.lot, "is_buy": self.is_buy})
    return ok


TickGridEngine._add_level = _patched_add_level
TickGridEngine._open_first_order = _patched_open_first

# op_stop gap-ladder rungs fill via _process_pending_fills(), which appends
# straight to self.orders (bypassing _add_level entirely) - missed by the
# hooks above on the first pass at this script (task #105, SELL 01-16
# tracing), which silently showed NOTHING for a whole gap event.
_orig_build_ladder = TickGridEngine._build_gap_ladder
_orig_process_pending_fills = TickGridEngine._process_pending_fills


def _patched_build_ladder(self, time, open_side_price, spread_pts, trigger_last_price, trigger_step):
    # diagnostic recompute of _build_gap_ladder's own internal values
    # (task #105, SELL 01-16) - to see WHICH of its 3 return-False paths
    # (adjusted-distance is_gap recheck / empty rungs / margin refusal)
    # fired, without needing to touch the real method's control flow.
    dist = self._min_distance_from_market(spread_pts) + self._pips_to_price(self.settings.gap_min_pips_from_market)
    adjusted = open_side_price + dist if self.is_buy else open_side_price - dist
    distance_adj = (trigger_last_price - adjusted) if self.is_buy else (adjusted - trigger_last_price)
    is_gap_adj = self._is_gap(distance_adj, trigger_step)

    ok = _orig_build_ladder(self, time, open_side_price, spread_pts, trigger_last_price, trigger_step)
    EVENTS.append({"kind": "gap_ladder_build", "time": str(time), "ok": ok,
                    "open_side_price": open_side_price, "trigger_last_price": trigger_last_price,
                    "trigger_step": trigger_step, "dist_buffer": dist, "adjusted": adjusted,
                    "distance_adj": distance_adj, "is_gap_adjusted": bool(is_gap_adj),
                    "gap_min_pips_from_market": self.settings.gap_min_pips_from_market,
                    "gap_max_order_stop": self.settings.gap_max_order_stop,
                    "max_open_orders": self.settings.max_open_orders,
                    "spread_pts": spread_pts, "max_spread_setting": self.settings.max_spread,
                    "bit_mult": self._bit_mult, "min_distance_from_market": self._min_distance_from_market(spread_pts),
                    "rungs": [(r.lvl, r.price, r.lot) for r in self.pending_stops] if ok else [],
                    "is_buy": self.is_buy})
    return ok


def _patched_process_pending_fills(self, time, open_side_price):
    before = len(self.orders)
    filled = _orig_process_pending_fills(self, time, open_side_price)
    if filled:
        for o in self.orders[before:] if len(self.orders) > before else []:
            pass
        # orders can be inserted mid-list (kept lvl-ascending) - just log
        # every CURRENT order snapshot's lvl/price for this tick instead of
        # trying to diff positions
        EVENTS.append({"kind": "pending_fill", "time": str(time), "open_side_price": open_side_price,
                        "orders_now": [(o.lvl, o.open_price, o.lot) for o in self.orders],
                        "is_buy": self.is_buy})
    return filled


TickGridEngine._build_gap_ladder = _patched_build_ladder
TickGridEngine._process_pending_fills = _patched_process_pending_fills

# Gate-timer tracing (task #105, SELL 01-16 spike investigation): only log
# a TRANSITION (cooldown newly armed, or clears) within TRACE_WINDOW, not
# every per-tick call - matches the real agent log's own "only print on
# re-arm" convention so the two are directly comparable line-for-line.
TRACE_WINDOW = (None, None)  # (start_iso, end_iso) strings, set by caller before run()
_orig_vol_valid = TickGridEngine._is_vol_valid
_orig_spread_valid = TickGridEngine._is_spread_valid


def _in_window(time) -> bool:
    lo, hi = TRACE_WINDOW
    if lo is None:
        return False
    s = str(time)
    return lo <= s <= hi


def _patched_vol_valid(self, time, bar_range_pips):
    was_blocked = self._gates.vol_until is not None and time < self._gates.vol_until
    result = _orig_vol_valid(self, time, bar_range_pips)
    if _in_window(time) and not result and not was_blocked:
        EVENTS.append({"kind": "vol_rearm", "time": str(time), "bar_range_pips": bar_range_pips,
                        "max": self.settings.vol_candle_max_size,
                        "until": str(self._gates.vol_until), "is_buy": self.is_buy})
    return result


def _patched_spread_valid(self, time, spread_points):
    was_blocked = self._gates.spread_until is not None and time < self._gates.spread_until
    result = _orig_spread_valid(self, time, spread_points)
    if _in_window(time) and not result and not was_blocked:
        EVENTS.append({"kind": "spread_rearm", "time": str(time), "spread_points": spread_points,
                        "max": self.settings.max_spread, "until": str(self._gates.spread_until),
                        "is_buy": self.is_buy})
    return result


TickGridEngine._is_vol_valid = _patched_vol_valid
TickGridEngine._is_spread_valid = _patched_spread_valid

# First-order re-open gating (task #105, SELL desync pairs, 2026-07-19):
# _can_open_first_order() and its candle-filter sub-check
# _candle_filter_allows() - the whole first-order gate chain is untouched
# by every fix made in the prior session (all of them only ever touched
# add-level logic). Only log RESULT TRANSITIONS in-window, same
# rearm-style convention as the vol/spread hooks above.
_orig_can_open_first = TickGridEngine._can_open_first_order
_orig_candle_filter = TickGridEngine._candle_filter_allows
_last_first_order_result: dict[int, bool] = {}
_last_candle_filter_result: dict[int, bool] = {}


def _patched_can_open_first_order(self, time, spread_points, bar_range_pips):
    before_denials = dict(self.gate_denials)
    result = _orig_can_open_first(self, time, spread_points, bar_range_pips)
    if _in_window(time):
        key = id(self)
        if _last_first_order_result.get(key) != result:
            _last_first_order_result[key] = result
            newly_denied = {k: v - before_denials.get(k, 0) for k, v in self.gate_denials.items()
                             if v - before_denials.get(k, 0) > 0}
            EVENTS.append({"kind": "first_order_gate", "time": str(time), "result": result,
                            "spread_points": spread_points, "bar_range_pips": bar_range_pips,
                            "denied_this_call": newly_denied, "is_buy": self.is_buy})
    return result


def _patched_candle_filter_allows(self, time):
    result = _orig_candle_filter(self, time)
    if _in_window(time):
        key = id(self)
        if _last_candle_filter_result.get(key) != result:
            _last_candle_filter_result[key] = result
            closed_count = int(self._fo_bar_close_times.searchsorted(
                __import__("numpy").datetime64(time, "ns"), side="right")) if self._fo_bar_close_times is not None else None
            EVENTS.append({"kind": "candle_filter", "time": str(time), "result": result,
                            "closed_count": closed_count, "is_buy": self.is_buy})
    return result


TickGridEngine._can_open_first_order = _patched_can_open_first_order
TickGridEngine._candle_filter_allows = _patched_candle_filter_allows

_orig_run = TickGridEngine.run


def _patched_run(self, ticks, resume=False):
    # VectorizedTickGridEngine.run() takes a resume kwarg (checkpoint
    # support); the plain per-tick TickGridEngine this script substitutes
    # it with doesn't - supervisor_worker.py always passes resume=,
    # unconditionally, so this adapter just needs to accept and drop it
    # (this trace script never resumes from a checkpoint).
    if resume:
        raise NotImplementedError("trace_cycle.py does not support resume=True")
    return _orig_run(self, ticks)


TickGridEngine.run = _patched_run

from python_bridge import tick_cache  # noqa: E402
from python_bridge.loadtest.supervisor_worker import run_one_trial  # noqa: E402
from python_bridge.set_converter import convert_file  # noqa: E402
from pilot_community_sets import build_supervisor_config_dict  # noqa: E402

SET_PATH = os.path.join(
    ROOT, "sets_tlap_2738",
    "62929_unknown__EA-Setka_v1.43_19_gbpJPY_2017.01.09-2018.02.23_Grid12_Mult1.1_TP200_Down11940_Denya.set",
)
SYMBOL = "GBPJPY"
DATE_FROM = datetime(2025, 1, 1)
DATE_TO = datetime(2025, 2, 1)
GRACE_DAYS = 5


def main() -> None:
    global TRACE_WINDOW
    direction = sys.argv[1] if len(sys.argv) > 1 else "sell"
    if len(sys.argv) > 3:
        TRACE_WINDOW = (sys.argv[2], sys.argv[3])
    conv = convert_file(SET_PATH, strict=True)
    cfg_dict = build_supervisor_config_dict(conv)

    tick_cache.load_or_fetch(SYMBOL, DATE_FROM, DATE_TO)  # pre-flight, same as verify_flea_gbpjpy.py

    result = run_one_trial(
        cfg_dict, SYMBOL, DATE_FROM, DATE_TO,
        grace_period_days=GRACE_DAYS,
        direction=direction,
        check_stop_out=True, truncate_at_stop_out=True,
        account_leverage=500, stop_out_level_percent=50.0,
        enable_swap=True, enable_commission=True,
        delay_min_ms=0, delay_max_ms=0,
        static_mode=True,
    )
    out_path = os.path.join(ROOT, "scripts", f"_trace_{direction}_events.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(EVENTS, f, indent=1)
    print(f"{len(EVENTS)} order-open events -> {out_path}")

    cycles = [c for c in result.get("cycles", []) if c["closed"]]
    print(f"closed cycles: {len(cycles)}")
    for c in cycles:
        print(f"  {c['direction']:+d} open={c['open_time']} close={c['close_time']} "
              f"levels={c['levels']} profit={c['profit']:.2f}")


if __name__ == "__main__":
    main()
