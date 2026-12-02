"""LiveAccount - the account half of the live<->core contract (§4).

A faithful OBJECT re-host of tick_core._make_interleaved_account(): the
factory keeps all account state in closure cells (unserializable, sim-only);
this class keeps the SAME state in named fields so it can be snapshotted for
crash recovery (contract §6) and later subclassed with broker-authoritative
funds (§9.6: balance/equity/free margin from a real AccountView; the guard
DRAWDOWN metric stays engine-computed even then - the EA's guards read its
own profit_clear from its orders, not the terminal's equity, so that IS the
faithful semantics).

Every formula and branch below is copied from the factory verbatim
(tick_core.py:2562-2985); parity is enforced two ways:
- tests/test_live_account.py runs the same tape through run_interleaved
  (closure factory) and through sim_harness.run_lockstep (this class) and
  asserts bit-identical outcomes - guards, копилка, stop-out included;
- the source-hash drift guard covers _make_interleaved_account, so an
  upstream change fails loudly and names this file for re-sync.

The диагностический _GUARD_TRACE block of the factory is deliberately NOT
mirrored (env-gated pure logging, no behavior)."""

from __future__ import annotations

import numpy as np

from ..engine import tick_core as _tc
from ..engine.derived_prep import MinuteKeys
from ..engine.hedged_margin import hedged_used_margin
from ..engine.tick_core import (
    _PRELUDE_SKIP, _PRELUDE_STEP, _PRELUDE_STOP, AccountGuards, TickGridEngine)


class LiveAccount:
    def __init__(
        self,
        short_engine: TickGridEngine,
        long_engine: TickGridEngine,
        account_guards: AccountGuards | None = None,
        deposit: float = 10000.0,
        stop_out_level_percent: float | None = None,
        ledger_sweep: bool = False,
    ) -> None:
        """Same contract as _make_interleaved_account: call AFTER both
        engines' _prepare_run (reads the _rt_* arrays). In live production
        stop_out_level_percent stays None - the real server does stop-outs,
        the reconciler injects them (matrix SO1)."""
        if short_engine.is_buy or not long_engine.is_buy:
            raise ValueError("pass (short_engine, long_engine) in that order")
        for eng in (short_engine, long_engine):
            if eng.delay_model.min_ms != 0 or eng.delay_model.max_ms != 0:
                raise ValueError("lockstep requires ExecutionDelayModel(min_ms=0, max_ms=0) on both engines")
        if short_engine._gates is not long_engine._gates:
            raise ValueError("both engines must share one GateTimers instance (shared_gates=...)")
        if short_engine.account_leverage != long_engine.account_leverage:
            raise ValueError("both engines must share one account_leverage")
        if short_engine.contract_size != long_engine.contract_size \
                or short_engine.margin_hedged != long_engine.margin_hedged:
            raise ValueError("both engines must share one symbol (contract_size/margin_hedged)")

        self.short = short_engine
        self.long = long_engine
        self.guards = account_guards
        self.deposit = deposit
        self.stop_out_level_percent = stop_out_level_percent
        self.ledger_sweep = ledger_sweep
        self._lev = float(short_engine.account_leverage)
        self._contract = short_engine.contract_size
        self._mh = short_engine.margin_hedged

        # --- the factory's closure cells, as named (snapshottable) state ---
        self.cur_tick_idx = 0
        self.withdrawn = 0.0            # КОПИЛКА ledger (virtual in live until
        self.swept_realized = 0.0       # the treasurer makes it real)
        self.stopped_out = None
        self.min_margin_level = None
        self.prev_minute = -1
        self.st_pct_latched = False
        self.st_money_latched = False
        self.bite_last: dict[str, object] = {}

        g = account_guards
        if g is not None:
            for eng in (short_engine, long_engine):
                eng._no1order_by_drawdown_percent = g.no1order_by_drawdown_percent
            times_arr = short_engine._rt_times
            self.bite_last = {
                self._side_key(eng): times_arr[min(eng._rt_start_idx, len(times_arr) - 1)]
                if len(times_arr) else None
                for eng in (short_engine, long_engine)
            }

        if stop_out_level_percent is None:
            self.time_keys = None
        else:
            # T-222 mirror (07.09.2026): the factory keeps MinuteKeys over the
            # int64 view of the tape instead of a full-length minutes array;
            # the sidecar minutes_i64 is used when it exists. Same answers.
            pre = getattr(short_engine, "_precomputed_derived", None) or {}
            times_ns = getattr(short_engine, "_rt_times_ns", None)
            if times_ns is None:
                times_ns = short_engine._rt_times.view("i8")
            self.time_keys = MinuteKeys(times_ns, pre.get("minutes_i64"))

        short_engine._account_funds_fn = self.account_funds
        long_engine._account_funds_fn = self.account_funds
        short_engine._free_margin_fn = self.free_margin
        long_engine._free_margin_fn = self.free_margin

        self.sweep = self.sweep_tick if ledger_sweep else None

    def _side_key(self, eng) -> str:
        return "long" if eng is self.long else "short"

    # ------------------------------------------------------------- funds ---

    def sweep_tick(self) -> None:
        r = self.short.realized_total + self.long.realized_total
        d = r - self.swept_realized
        if d > 0.0:
            self.withdrawn += d
        self.swept_realized = r

    def balance(self) -> float:
        return (self.deposit + self.short.realized_total + self.long.realized_total
                - self.withdrawn)

    def account_funds(self, use_balance: bool) -> float:
        bal = self.balance()
        if use_balance:
            return bal
        i = self.cur_tick_idx
        if _tc._INRUN_CONV:
            t = self.short._rt_times[i]
            return (bal
                    + self.long._floating_pnl(self.short._rt_bids[i])
                    * self.long._conv_day_factor(t)
                    + self.short._floating_pnl(self.short._rt_asks[i])
                    * self.short._conv_day_factor(t))
        return (bal
                + self.long._floating_pnl(self.short._rt_bids[i])
                + self.short._floating_pnl(self.short._rt_asks[i]))

    def hedged_used_margin(self) -> float:
        bl = blp = sl = slp = 0.0
        for o in self.long.orders:
            bl += o.lot
            blp += o.lot * o.open_price
        for o in self.short.orders:
            sl += o.lot
            slp += o.lot * o.open_price
        return float(hedged_used_margin(bl, blp, sl, slp, self._contract, self._mh, self._lev))

    def free_margin(self, _engine, _time, price: float, lot: float) -> float:
        i = self.cur_tick_idx
        t = self.short._rt_times[i]
        bal = (self.balance()
               + self.short._accrued_open_costs(t) + self.long._accrued_open_costs(t))
        if _tc._INRUN_CONV:
            f_l = self.long._conv_day_factor(t)
            f_s = self.short._conv_day_factor(t)
            floating = (self.long._floating_pnl(self.short._rt_bids[i]) * f_l
                        + self.short._floating_pnl(self.short._rt_asks[i]) * f_s)
            return bal + floating - self.hedged_used_margin() * f_l \
                - lot * self._contract * f_l * price / self._lev
        floating = (self.long._floating_pnl(self.short._rt_bids[i])
                    + self.short._floating_pnl(self.short._rt_asks[i]))
        return bal + floating - self.hedged_used_margin() - lot * self._contract * price / self._lev

    def account_equity(self, i: int) -> float:
        t = self.short._rt_times[i]
        return (self.balance()
                + self.short._accrued_open_costs(t) + self.long._accrued_open_costs(t)
                + self.long._floating_pnl(self.short._rt_bids[i])
                + self.short._floating_pnl(self.short._rt_asks[i]))

    # ---------------------------------------------------------- stop-out ---

    def stop_out_check(self, i: int) -> bool:
        """SIM ONLY (parity/replay): the tester's minute-granular server
        stop-out model. Live production constructs with
        stop_out_level_percent=None and never gets here - the real server
        liquidates, the reconciler injects."""
        used = self.hedged_used_margin()
        if used <= 0.0:
            return False
        lvl = self.account_equity(i) / used * 100.0
        if self.min_margin_level is None or lvl < self.min_margin_level:
            self.min_margin_level = lvl
        if lvl > self.stop_out_level_percent:
            return False
        t = self.short._rt_times[i]
        bid, ask = self.short._rt_bids[i], self.short._rt_asks[i]
        combined = sorted(
            [(self.long, o) for o in self.long.orders]
            + [(self.short, o) for o in self.short.orders],
            key=lambda eo: eo[1].open_time.astype("int64"),
        )
        idx = 0
        while idx < len(combined):
            eng, o = combined.pop(idx)
            eng._force_close_order(o, t, bid if eng.is_buy else ask, reason="stop_out")
            idx += 1
        for eng, o in reversed(combined):
            eng._force_close_order(o, t, bid if eng.is_buy else ask, reason="end_of_test")
        for eng in (self.long, self.short):
            if not eng.orders and (eng.pending_stops or eng._fuse_closed_count > 0
                                   or eng._fuse_realized != 0.0):
                eng._close_remnant_cycle(t, reason="stop_out")
        self.stopped_out = t
        return True

    # ------------------------------------------------------------ guards ---

    def _stop_trade_active(self, dd_percent: float, dd_currency: float) -> bool:
        g = self.guards
        pct_on = False
        if g.stop_trade_by_drawdown_percent > 0:
            if self.st_pct_latched:
                pct_on = dd_percent >= g.stop_trade_by_drawdown_percent_off
                if not pct_on:
                    self.st_pct_latched = False
            else:
                pct_on = dd_percent >= g.stop_trade_by_drawdown_percent
                if pct_on and g.stop_trade_by_drawdown_percent_off != 0:
                    self.st_pct_latched = True
        money_on = False
        if g.stop_trade_by_drawdown_money > 0:
            if self.st_money_latched:
                money_on = dd_currency >= g.stop_trade_by_drawdown_money_off
                if not money_on:
                    self.st_money_latched = False
            else:
                money_on = dd_currency >= g.stop_trade_by_drawdown_money
                if money_on and g.stop_trade_by_drawdown_money_off != 0:
                    self.st_money_latched = True
        return pct_on or money_on

    def tick_prelude(self, i: int) -> int:
        """The account-level block for tick i, in the EA's exact order:
        копилка sweep -> tester minute stop-out (sim only) -> account
        guards. Same return protocol as the factory's tick_prelude."""
        self.cur_tick_idx = i
        if self.ledger_sweep:
            self.sweep_tick()
        if self.stop_out_level_percent is not None and self.time_keys.minute(i) != self.prev_minute:
            self.prev_minute = self.time_keys.minute(i)
            if self.stop_out_check(i):
                return _PRELUDE_STOP
        g = self.guards
        if g is not None:
            bid, ask = self.short._rt_bids[i], self.short._rt_asks[i]
            t_now = self.short._rt_times[i]
            fl_long = (self.long._floating_pnl(bid) * self.long._conv_day_factor(t_now)
                       + self.long._accrued_open_costs(t_now))
            fl_short = (self.short._floating_pnl(ask) * self.short._conv_day_factor(t_now)
                        + self.short._accrued_open_costs(t_now))
            floating = fl_long + fl_short
            balance = self.balance()
            dd_currency = -floating
            profit_percent = floating / (balance / 100.0)
            dd_percent = -profit_percent
            self.short._account_dd_percent = dd_percent
            self.long._account_dd_percent = dd_percent
            self.short._block_work_by_stop_trade = False
            self.long._block_work_by_stop_trade = False

            close_by_profit = ((g.close_all_by_profit_percent > 0
                                and profit_percent >= g.close_all_by_profit_percent)
                               or (g.close_all_by_profit_money > 0
                                   and floating >= g.close_all_by_profit_money))
            close_by_dd = ((g.close_all_by_drawdown_percent > 0
                            and dd_percent >= g.close_all_by_drawdown_percent)
                           or (g.close_all_by_drawdown_money > 0
                               and dd_currency >= g.close_all_by_drawdown_money))

            # T82 DIVERGENCE FROM THE BACKTEST MIRROR, DELIBERATE. Upstream
            # (_make_interleaved_account) now refuses a guard close while
            # the symbol's trade session is closed, because in a backtest
            # nothing else would. HERE the real broker answers - retcode
            # 10018 MARKET_CLOSED is a WAIT code in live/retcode_policy.py,
            # so the driver already waits and retries with the venue as the
            # source of truth. Adding the python-side gate too would gate it
            # twice and could hold a close past a session the broker in fact
            # opened. Do NOT "re-sync" this branch to match upstream.
            if close_by_profit or close_by_dd:
                for eng, px in ((self.short, ask), (self.long, bid)):
                    if eng.orders:
                        eng.cycles.append(eng._close_all(t_now, px, reason="guard_close_all"))
                        eng._record_margin(t_now)
                    elif eng.pending_stops:
                        eng.pending_stops = []
                        eng._close_remnant_cycle(t_now, reason="guard_close_all")
                    if close_by_dd and g.close_all_by_drawdown_stop_trade:
                        eng._is_block_work = True
                return _PRELUDE_SKIP
            elif (g.bite_by_drawdown_percent > 0 and g.bite_interval_sec > 0
                    and dd_percent >= g.bite_by_drawdown_percent):
                worse = self.long if fl_short > fl_long else self.short
                elapsed = (t_now - self.bite_last[self._side_key(worse)]) / np.timedelta64(1, "s")
                if worse.orders and elapsed >= g.bite_interval_sec:
                    px = bid if worse.is_buy else ask
                    if worse.bite_worst_order(t_now, px) is not None:
                        self.bite_last[self._side_key(worse)] = t_now
            elif self._stop_trade_active(dd_percent, dd_currency):
                worse = self.long if fl_short > fl_long else self.short
                worse._block_work_by_stop_trade = True
        return _PRELUDE_STEP

    def latch_state(self) -> tuple[bool, bool]:
        return (self.st_pct_latched, self.st_money_latched)

    def finish(self) -> None:
        self.short.stopped_out_at = self.stopped_out
        self.long.stopped_out_at = self.stopped_out
        self.short.min_margin_level_percent = self.min_margin_level
        self.long.min_margin_level_percent = self.min_margin_level
        if self.ledger_sweep:
            self.sweep_tick()
            self.short.ledger_withdrawn = self.long.ledger_withdrawn = self.withdrawn
            self.short.ledger_active_balance = self.long.ledger_active_balance = self.balance()

    # ---------------------------------------------------------- snapshot ---

    _SNAPSHOT_FIELDS = (
        "cur_tick_idx", "withdrawn", "swept_realized", "stopped_out",
        "min_margin_level", "prev_minute", "st_pct_latched", "st_money_latched",
    )

    def snapshot(self) -> dict:
        """Named-field state for crash recovery (contract §6.3). Engines
        snapshot separately (checkpoint-style); bite times ride along."""
        out = {k: getattr(self, k) for k in self._SNAPSHOT_FIELDS}
        out["bite_last"] = dict(self.bite_last)
        return out

    def restore(self, snap: dict) -> None:
        for k in self._SNAPSHOT_FIELDS:
            setattr(self, k, snap[k])
        self.bite_last = dict(snap["bite_last"])
