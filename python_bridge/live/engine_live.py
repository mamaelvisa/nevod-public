"""LiveTickGridEngine - the live<->core boundary (docs/LIVE_CORE_CONTRACT.md).

OUTBOUND (§2a): the client-initiated mutators are overridden to route
execution through a BrokerPort and mutate engine state only from the
CONFIRMED result (actual price/volume/ticket). A Refusal simply does not
mutate - to the engine that looks exactly like its already-modeled gate
refusals, and the per-tick logic re-decides next tick (the EA's own retry
shape). Policy escalation (FREEZE/FATAL) is NOT decided here: refusals are
collected in `port_failures` for the live driver to act on - the engine
owns mechanics, the driver owns policy.

INBOUND (§2b): the terminal-side simulators (_process_pending_fills /
_process_fuse_closes) are disabled; server-side facts discovered by
reconciliation enter through the inject_* API, which reuses the parent's
exact bookkeeping (realized_total, fuse accounting, cycle cards,
_basket_ver).

Several overrides COPY the parent mutator's body to insert the port call
at the exact execution point (the parent fuses final-gate + mutation, so
super() can't be called without risking a real order behind a failed sim
mutation). tests/test_live_engine.py carries a source-hash drift guard:
if a copied parent mutator changes upstream, the test fails and names the
override to re-sync."""

from __future__ import annotations

import numpy as np

from ..engine.costs import order_cost_usd
from ..engine.orders import GridCycleResult, Order, PendingStop
from ..engine.settings import partial_exit_fields_set, riskoff_fields_set
from ..engine.tick_core import TickGridEngine
from .broker_port import BrokerPort, Done, Fill, Placed, Reaction, Refusal
from .retcode_policy import Reaction

_POSITION_CLOSED = 10036   # retcode: already closed server-side - a race, not a failure
# state-fact retcodes that truthfully mean "the object is already gone";
# ONLY these may be treated as a successful delete - a broader
# reaction-class check would let a flaky RECALC refusal silently drop a
# rung the broker still holds (found by the chaos harness design)
_GONE_CODES = {10023, 10036}


class LivePartialClose(RuntimeError):
    """_close_all could not close the WHOLE basket (some closes/deletes
    refused). The closed subset is already realized fuse-style and removed;
    the remainder stays in engine state. The driver must reconcile and
    let the engine re-fire the close (TP/daily/guard conditions re-trigger
    on the next serviced tick)."""

    def __init__(self, closed: int, remaining: int, reason: str | None):
        super().__init__(f"partial basket close ({reason}): {closed} closed, {remaining} remain")
        self.closed = closed
        self.remaining = remaining
        self.reason = reason


class LiveTickGridEngine(TickGridEngine):
    def __init__(self, port: BrokerPort, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.port = port
        # (operation, Refusal) tuples; the driver drains this each loop
        # iteration and applies the matrix verdicts (FREEZE etc.)
        self.port_failures: list[tuple[str, Refusal]] = []
        # T-103 (2026-08-19): тикеты отложенных, чьё УДАЛЕНИЕ брокер отверг.
        # Модель их уже забыла, а в книге брокера они живут - и это ордера,
        # которые могут СРАБОТАТЬ. До сегодня единственным лекарством была
        # сверка (reconcile, класс `unexpected_pending`), то есть движок
        # ЗАПИСЫВАЛ отказ и надеялся, что кто-то придёт. Теперь он ДЕЙСТВУЕТ
        # сам: очередь осушается в начале каждого тика (_step_tick ниже),
        # которым идут и живой драйвер (driver.py:553-556), и chaos-стенд.
        # Остаточное окно НЕ ноль и названо в docs/LIVE_CORE_CONTRACT.md:
        # сирота живёт от отказа до следующего тика.
        self._delete_retry: set[int] = set()
        # Т80 (2026-08-14): the basket-depth trigger is a BACKTEST feature.
        # The live layer has its own tick loop and its own _close_all, and
        # nothing here drains _depth_close_due - so a live run with the field
        # set would raise the flag and never act on it, i.e. trade WITHOUT the
        # rule the config asks for while looking like it has it. Refuse loudly
        # instead. Wiring it live is a separate job with its own verification;
        # silently ignoring it is the "this can't matter here" assumption
        # CLAUDE.md's standing principle forbids.
        # ОТКАЗ СНЯТ 20.08 (T-115), ВМЕСТЕ СО СВЕРКОЙ, А НЕ РАНЬШЕ. Здесь
        # стоял NotImplementedError на close_basket_at_level и
        # reopen_after_depth_close_*, и он был прав: копия родительского
        # `_close_all` не гасила `_depth_close_due` и не взводила ворота, то
        # есть прогон торговал бы БЕЗ правила, притворяясь, что оно включено.
        # Разрыв оказался ровно в этом хвосте - три строки, см. `_close_all`.
        # Остальное живой слой уже имел по наследству: взведение стоит в
        # `_add_level`, слив приходит из родительского `_step_tick` через
        # super(), ворота проверяет наследуемый `_can_open_first_order`.
        # Держит проводку tests/test_live_depth_cutoff.py: та же лента через
        # оба движка, совпадение состава корзин и моментов отсечки, плюс
        # контроль без поля и утверждение, что ворота меняют число корзин.
        # Оракул тут НЕ MT5 - у советника этого поведения нет по построению.
        # T-151 (2026-08-25): close_basket_at_floating_money is NOT
        # deliberately wired into the live layer. Mechanically the check IS
        # inherited (the parent _step_tick calls _maybe_close_by_money, and
        # this class's _close_all would route the close through the port) -
        # but that path has NO live verification of its own, unlike the
        # depth close above (tests/test_live_depth_cutoff.py). Per the
        # standing rule on unverified assumptions: treat the lever as
        # UNVERIFIED live, keep the field at its 0 default here, and add a
        # depth-close-style live parity test before deploying it non-zero.
        # T-351 (18.09.2026): PARTIAL EXIT IS REFUSED LIVE, LOUDLY - exactly
        # as the depth cutoff was refused until T-115. Nothing useful is
        # inherited here: _maybe_partial_exit takes knees off through
        # _force_close_order, which is a MODEL-ONLY removal from self.orders
        # and sends the broker nothing. A live config with the field set
        # would drop positions from the model while the broker still holds
        # them, and reconciliation would then meet them as somebody else's.
        # Wiring the drain through the port is a separate job with its own
        # verification; silently ignoring the field is the "this can't
        # matter here" assumption CLAUDE.md's standing principle forbids.
        # The check compares against NEUTRAL values, not truthiness:
        # partial_exit_take_factor is neutral at 1.0, so a truthiness test
        # would read an untouched config as "lever on".
        bad = partial_exit_fields_set(self.settings)
        if bad:
            raise NotImplementedError(
                "partial exit (T-351) is NOT wired into the live layer: "
                + ", ".join(bad)
                + " - the drain removes positions from the MODEL only "
                "(_force_close_order sends the broker nothing), so a live "
                "run would keep them in the book. Zero these fields or run "
                "the backtest engine")
        # T-362 (20.09.2026): AGE CLOSE IS REFUSED LIVE, LOUDLY - and unlike the
        # partial exit above, the refusal is NOT because the mechanism is broken
        # here. It probably is not: _maybe_close_by_age routes its close through
        # this class's own _close_all, i.e. through the port, exactly like the
        # depth cutoff does after T-115. The refusal is because there is ZERO
        # live verification of that path, and the standing principle forbids the
        # "this can't matter here" assumption regardless of how likely it is to
        # hold. The field is one day old and no live config carries it, so a
        # false refusal costs nothing, while an unverified live close costs a
        # real trade on a real account. It comes off the same way T-115's did:
        # together with a depth-close-style live parity test, not before it.
        if float(getattr(self.settings, "close_basket_at_age_hours", 0.0) or 0.0) > 0.0:
            raise NotImplementedError(
                "age close (T-362) is NOT verified against the live port: "
                "close_basket_at_age_hours is set, and the path that would "
                "close the basket has no live parity test of its own. Zero the "
                "field or run the backtest engine")
        # T-514 (02.10.2026): SELECTIVE RISK-OFF IS REFUSED LIVE, LOUDLY - for
        # BOTH reactions. Mode F (flatten) would route its market close through
        # this class's own _close_all, i.e. through the port, and probably works;
        # mode H (drain) takes knees off through _force_close_order, a MODEL-ONLY
        # removal that sends the broker nothing (the T-351 trap above). Neither
        # has a live verification, and the gate itself is a list of windows the
        # live driver never feeds. A live config with a field set would trade
        # WITHOUT the rule while looking like it carries it - the "this can't
        # matter here" assumption CLAUDE.md's standing principle forbids. The
        # check compares against the NEUTRAL values (windows [], both
        # thresholds 0.0), exactly as the partial-exit check does.
        bad = riskoff_fields_set(self.settings)
        if bad:
            raise NotImplementedError(
                "selective risk-off (T-514) is NOT wired into the live layer: "
                + ", ".join(bad)
                + " - the flatten has no live parity test and the drain removes "
                "positions from the MODEL only (_force_close_order sends the "
                "broker nothing), while the gate windows are never fed live; a "
                "live run would trade without the rule its config claims. Zero "
                "these fields or run the backtest engine")

    def _note_refusal(self, op: str, refusal: Refusal) -> None:
        self.port_failures.append((op, refusal))
        # T-103: отказ на УДАЛЕНИИ отложенного - единственный класс, где
        # запись мало: ордер остался в книге, а модель его забыла. Тикет
        # берётся из имени операции (`ladder_delete#34`) - именно ради этого
        # 17.08 номера в имена и добавляли.
        if "delete" in op and "#" in op:
            try:
                self._delete_retry.add(int(op.split("#", 1)[1]))
            except ValueError:
                # РЕВЬЮ 31.08: молча потерянный номер - это ровно тот
                # повтор, ради которого номера в имена и добавляли (ордер
                # остался в книге, модель его забыла). Терять можно только
                # ГРОМКО: имя операции в stderr (модуль не несёт логгера, а
                # живой бот собирает stderr в свой alerts-лог), чтобы кривой
                # формат имени чинился в тот же день, а не после расхождения
                # книги.
                import sys as _sys
                print("[engine_live] delete-retry: no ticket parsed from %r"
                      % (op,), file=_sys.stderr)

    def _retry_refused_deletes(self) -> None:
        """Повторяет удаления, отвергнутые брокером. Зовётся в начале КАЖДОГО
        тика - и в живом драйвере, и в chaos-стенде, потому что оба идут через
        _step_tick.

        Отказ снова - тикет остаётся в очереди и повторится на следующем тике;
        код «его уже нет» (_GONE_CODES) снимает тикет как выполненное. Второй
        отказ НЕ записывается в port_failures: драйвер уже получил первый и
        принял по нему решение, а повтор каждого тика залил бы журнал."""
        if not self._delete_retry:
            return
        for ticket in sorted(self._delete_retry):
            res = self.port.delete_pending(ticket)
            if not isinstance(res, Refusal) or res.retcode in _GONE_CODES:
                self._delete_retry.discard(ticket)

    # ------------------------------------------------------------------
    # OUTBOUND overrides (§2a)
    # ------------------------------------------------------------------

    def _open_first_order(self, time, price) -> bool:
        # copy of TickGridEngine._open_first_order with the port call at the
        # execution point; actual fill values land in the Order
        base = self._base_lot()
        # T-180 п.2 mirror. MIRRORED, unlike the T82 market-closed guard, and
        # the difference is the retcode: MARKET_CLOSED is a WAIT code the
        # broker itself resolves, so gating on it here would defer twice; a
        # volume of 0.00 is refused by every broker unconditionally and
        # forever, so sending it is a doomed round-trip per tick whose only
        # trace would be a generic add_broker denial. Refusing locally keeps
        # the live twin a copy AND names the real cause.
        if self._refuse_zero_volume(base, "fo_zero_volume"):
            return False
        if not self._margin_gate_allows(time, price, base):
            self._deny("fo_margin_gate")
            return False
        res = self.port.market_open(self.is_buy, base, price, time)
        if not isinstance(res, Fill):
            self._note_refusal("open_first", res)
            self._deny("fo_broker")
            return False
        self._basket_ver += 1
        self._costs_ver += 1
        self._cycle_base_lot = base
        self.orders.append(Order(lvl=1, open_price=res.price, lot=res.lot, open_time=time,
                                 open_contract_size=self.contract_size, ticket=res.ticket))
        self._cycle_open_time = time
        self._fuse_realized = 0.0
        self._fuse_closed_count = 0
        self._set_ct_reset(time)
        self._ct_override_active = False
        # T-134 mirror: reset age-decay at basket birth, same as the parent.
        # The lever itself rides inherited code (_step_tick -> _update_decay,
        # _tp_price) - only this mirrored mutator needed the companion line.
        self._decay_active = False
        # T-515 mirror (18.10.2026): a new basket never inherits the "Invalid stops" fallback countdown of an earlier one (the parent resets it at birth for the endings
        # that do not pass through _close_all: stop-out, a bite that took the last order, fuse closes, a broker-side close). NOT _suppress_reopen_once.
        self._tp_invalid_stage = 0
        return True

    def _add_level(self, time, price) -> bool:
        # copy of TickGridEngine._add_level (incl. the inc_lot->no_gap
        # fallback) with the port call at the execution point
        lvl = self._next_level()
        lot = self._lot_for_level(lvl, price)
        # T-180 п.2 mirror - see _open_first_order above for why this one IS
        # mirrored. Before the margin gate and before the port, like the parent.
        if self._refuse_zero_volume(lot, "add_zero_volume"):
            return False
        if not self._margin_gate_allows(time, price, lot):
            if self.settings.gap_control != "inc_lot":
                self._deny("add_margin_gate")
                return False
            lot = self._lot_for_level(lvl, price, gap_control="no_gap")
            if not self._margin_gate_allows(time, price, lot):
                self._deny("add_margin_gate")
                return False
        res = self.port.market_open(self.is_buy, lot, price, time)
        if not isinstance(res, Fill):
            self._note_refusal("add_level", res)
            self._deny("add_broker")
            return False
        self._basket_ver += 1
        self._costs_ver += 1
        self.orders.append(Order(lvl=lvl, open_price=res.price, lot=res.lot, open_time=time,
                                 open_contract_size=self.contract_size, ticket=res.ticket))
        self._set_ct_reset(time)
        self._ct_override_active = False
        # mirrors the parent's Т80 call so the copy stays a copy; it is a
        # no-op here because __init__ refuses to build a live engine with the
        # field set at all (see its comment).
        self._note_depth_after_fill()
        return True

    def _close_all(self, time, close_price, reason: str | None = None) -> GridCycleResult:
        # adapted from TickGridEngine._close_all: every position closes
        # through the port at its OWN actual price; pendings delete through
        # the port. POSITION_CLOSED / vanished-pending refusals count as
        # closed (the server got there first - reconciliation trues it up).
        # Any other refusal -> realize the closed subset fuse-style, keep
        # the rest, raise LivePartialClose for the driver.
        closed: list[tuple[Order, float]] = []
        remaining: list[Order] = []
        for o in self.orders:
            res = self.port.close_position(o.ticket, o.lot, close_price, time)
            if isinstance(res, Fill):
                closed.append((o, res.price))
            elif isinstance(res, Refusal) and res.retcode == _POSITION_CLOSED:
                closed.append((o, close_price))
            else:
                self._note_refusal("close_all", res)
                remaining.append(o)

        kept_pendings: list[PendingStop] = []
        for p in self.pending_stops:
            # КОЛЕНО БЕЗ ТИКЕТА НЕ СУЩЕСТВУЕТ НА СЕРВЕРЕ, И УДАЛЯТЬ ЕГО НЕЧЕМ.
            # ticket = None - это НАША СОБСТВЕННАЯ метка: её ставит resync_place ниже,
            # когда брокер отверг повторную постановку колена (см. `rung.ticket = None`).
            # Конвенцию завела одна половина кода, а эта половина о ней не знала - и
            # 06.08.2026 живой бот XAUUSD умер здесь на int(None) в mt5_broker.delete_pending,
            # оставив корзину из 12 позиций с плавающим минусом около 7 000 висеть 38 суток.
            # Предыстория в статистике того же бота: rc_10015 (неверная цена) 74 раза -
            # то есть отказ брокера, не смоделированный до конца, дошёл до падения. Ровно
            # тот класс, о котором стоит правило «никаких допущений, что брокер не отвергнет».
            if p.ticket is None:
                self._note_refusal("close_all_pending_never_placed",
                                   Refusal(retcode=0, reaction=Reaction.RECALC,
                                           note="колено без тикета: на сервере его нет, "
                                                "снимаю из книги движка"))
                continue
            res = self.port.delete_pending(p.ticket)
            if isinstance(res, Done) or (isinstance(res, Refusal)
                                         and res.retcode in _GONE_CODES):
                continue   # deleted, or already gone server-side
            self._note_refusal(f"close_all_delete_pending#{p.ticket}", res)
            kept_pendings.append(p)

        if remaining or kept_pendings:
            for o, px in closed:
                self._realize_one_closed(o, time, px)
            self.orders = remaining
            self.pending_stops = kept_pendings
            self._basket_ver += 1
            self._costs_ver += 1
            raise LivePartialClose(len(closed), len(remaining) + len(kept_pendings), reason)

        # full close - parent bookkeeping, per-order actual prices
        self._basket_ver += 1
        self._costs_ver += 1
        profit = sum(
            ((px - o.open_price) if self.is_buy else (o.open_price - px))
            * self.contract_size * o.lot
            for o, px in closed
        )
        if self.swap_settings is not None or self.commission_settings is not None:
            profit += sum(
                order_cost_usd(
                    o.open_time, time, o.open_price, px, o.lot, self.is_buy,
                    self.point_size, self.contract_size, self.swap_settings, self.commission_settings,
                    open_contract_size=self._entry_contract_size(o), swap_rate_at=self._swap_rate_at,
                    round_to_cents=self.settings.round_costs_to_cents,
                )
                for o, px in closed
            )
            for o, px in closed:
                self._accumulate_cost_split(time, px, (o,))
        self.realized_total += profit
        open_time = closed[0][0].open_time if closed else self._cycle_open_time
        lifetime_hours = float((time - open_time) / np.timedelta64(1, "h")) if open_time is not None else 0.0
        # T-172: lot-seconds, same formula as the backtest core - parity
        # between the two is asserted by tests/test_live_feed.py, and the
        # first cut of this field broke exactly there because only one of
        # the sites computed it.
        lot_seconds = float(sum(
            o.lot * ((time - o.open_time) / np.timedelta64(1, "s"))
            for o, _px in closed)) if closed else 0.0
        result = GridCycleResult(
            direction=1 if self.is_buy else -1,
            levels=len(closed) + self._fuse_closed_count,
            open_time=open_time,
            close_time=time,
            lifetime_hours=lifetime_hours,
            profit=profit + self._fuse_realized,
            closed=True,
            close_reason=reason,
            lot_seconds=lot_seconds,
        )
        self.orders = []
        self.pending_stops = []
        self._pending_ladder_retry = None
        # T-515 (18.10.2026), mirrors the parent's _close_all: the basket is gone and so is its "Invalid stops" fallback countdown (see the parent for the
        # reason). The live layer inherits _settle_after_mutation and _tp_and_hit, so the hole is reachable here as well. NOT _suppress_reopen_once.
        self._tp_invalid_stage = 0
        self._fuse_alive = False
        self._fuse_realized = 0.0
        self._fuse_closed_count = 0
        self._cycle_base_lot = None
        self._last_close_time = time
        # Т80, ПРОВЕДЕНО 20.08 (T-115). Эти три строки были ЕДИНСТВЕННЫМ, чего
        # живому слою не хватало: взведение отсечки (_note_depth_after_fill)
        # уже стояло в _add_level, слив (_maybe_close_by_depth) приходит из
        # родительского _step_tick через super(), а ворота повторного входа
        # проверяются в наследуемом _can_open_first_order. Не хватало ровно
        # хвоста закрытия - копия родительского _close_all его не несла, и
        # флаг действительно было некому сбросить.
        # Смысл каждой строки тот же, что у родителя: обычное закрытие по
        # тейку ворота НЕ взводит, иначе они душили бы здоровый ритм, ради
        # которого не заводились; и флаг гасится при закрытии по ЛЮБОЙ
        # причине, чтобы корзина, закрытая чем-то другим, не оставила его
        # поднятым.
        self._depth_close_due = False
        if reason == "basket_depth":
            self._depth_gate_time = time
            self._depth_gate_price = close_price
        return result

    def bite_worst_order(self, time, close_price: float) -> float | None:
        # copy of TickGridEngine.bite_worst_order with the port call between
        # target selection and realization
        if not self.orders:
            return None
        best = None
        best_distance = None
        for candidate in self.orders:
            weighted_sum = 0.0
            total_lot = 0.0
            for item in self.orders:
                if item is candidate:
                    continue
                weighted_sum += item.open_price * item.lot
                total_lot += item.lot
            distance = abs(weighted_sum / total_lot - close_price) if total_lot > 0 else 0.0
            if best is None or distance < best_distance:
                best = candidate
                best_distance = distance

        res = self.port.close_position(best.ticket, best.lot, close_price, time)
        if isinstance(res, Fill):
            px = res.price
        elif isinstance(res, Refusal) and res.retcode == _POSITION_CLOSED:
            px = close_price
        else:
            self._note_refusal("bite", res)
            return None   # the guard re-bites on a later prelude - EA retry shape

        profit = ((px - best.open_price) if self.is_buy
                  else (best.open_price - px)) * self.contract_size * best.lot
        if self.swap_settings is not None or self.commission_settings is not None:
            profit += order_cost_usd(
                best.open_time, time, best.open_price, px, best.lot, self.is_buy,
                self.point_size, self.contract_size, self.swap_settings, self.commission_settings,
                open_contract_size=self._entry_contract_size(best), swap_rate_at=self._swap_rate_at,
                round_to_cents=self.settings.round_costs_to_cents,
            )
            self._accumulate_cost_split(time, px, (best,))
        self._basket_ver += 1
        self._costs_ver += 1
        self._fuse_realized += profit
        self.realized_total += profit
        self._fuse_closed_count += 1
        self.orders.remove(best)
        # MIRRORS the parent (T-349/T-346, 2026-09-18): a bite is a real position
        # close, so used margin and the side's open lot both change here. The
        # parent gained this call because neither it nor either of its callers
        # resampled the curves, and a bite that emptied the basket left them
        # carrying a lot that no longer existed. The live twin keeps its own copy
        # of this mutator, so the drift guard demands the same line here.
        # DIAGNOSTIC ONLY on this path: the live margin gate asks the BROKER, not
        # these curves - and the branch is unreachable in every shipped live
        # config anyway (none carries a guards block, hence no bite trigger).
        self._record_margin(time)
        if not self.orders and not self.pending_stops:
            self._close_remnant_cycle(time, reason="bite")
        return profit

    def _build_gap_ladder(self, time, open_side_price: float, spread_pts: float,
                          trigger_last_price: float, trigger_step: float) -> bool:
        # the parent computes/gates/commits the rung list (data only); this
        # override then makes the broker match it.
        #
        # PAIRED BY lvl, NOT BY INDEX (re-synced 2026-08-16, T-084). The EA's
        # rebuild is `LIST_JOIN ... left.lvl == right.lvl` ->
        # order_operation_type_update (logic_handler.mqh:419-431), i.e. a
        # ticket is re-pointed when the regenerated list carries ITS NUMBER.
        # Index pairing was an acceptable stand-in only while the parent
        # replaced pending_stops wholesale. It no longer does: rungs
        # SHALLOWER than the deepest filled order now survive a rebuild
        # untouched, so they sit at the head of the list and index pairing
        # would start handing their tickets to somebody else's rung.
        # Under lvl pairing a survivor matches itself, its price has not
        # moved, and no modify is sent at all - which is exactly what the
        # tester's log shows the EA doing to #168 across the storm window.
        # Keyed by lvl, and a DUPLICATE lvl must never make a ticket vanish
        # from this map - that is how a broker-side orphan is born (found by
        # the chaos test the same day this pairing landed). Levels are unique
        # by construction (_build_gap_ladder's own max() guard), so a repeat
        # here means that invariant broke upstream: keep the extra ticket in
        # the surplus list so it is at least deleted rather than leaked.
        old_ticket: dict[int, int] = {}
        old_price: dict[int, float] = {}
        surplus: list[int] = []
        for r in self.pending_stops:
            if r.ticket is None:
                continue
            if r.lvl in old_ticket:
                surplus.append(r.ticket)
                continue
            old_ticket[r.lvl] = r.ticket
            old_price[r.lvl] = r.price
        if not super()._build_gap_ladder(time, open_side_price, spread_pts,
                                         trigger_last_price, trigger_step):
            return False
        rungs = self.pending_stops
        kept: list[PendingStop] = []
        refused = False
        for r in rungs:
            ticket = old_ticket.pop(r.lvl, None)
            if ticket is not None:
                r.ticket = ticket
                if r.price != old_price[r.lvl]:
                    res = self.port.modify_pending(r.ticket, price=r.price)
                    if isinstance(res, Refusal):
                        # rung vanished in a race (filled) or modify refused:
                        # surface it, keep desired state - reconcile resolves
                        self._note_refusal("ladder_modify", res)
                kept.append(r)
                continue
            res = self.port.place_stop(self.is_buy, r.price, r.lot,
                                       r.tp if r.beyond_tp_line else None,
                                       r.sl if r.beyond_tp_line else None, time)
            if isinstance(res, Placed):
                r.ticket = res.ticket
                kept.append(r)
                continue
            self._note_refusal("ladder_place", res)
            self._pending_ladder_retry = r
            refused = True
            break
        # Numbers the regenerated list does not carry at all. The parent drops
        # those rungs from its model, so live must not keep their tickets.
        # NOT VERIFIED AGAINST A LOG, and deliberately left as it was: whether
        # the real EA deletes a surplus deep pending on a SHRINKING rebuild,
        # or leaves it hanging the way it leaves the shallow ones, is a
        # separate question nobody has put to an agent log. Named in T-084's
        # follow-up rather than decided here by whoever edits this line.
        # ТИКЕТ В ЗАПИСИ ОБ ОТКАЗЕ - не косметика (17.08). Отказ на УДАЛЕНИИ
        # оставляет ордер в книге брокера, которого нет в модели; по замыслу
        # это лечит сверка (reconcile.py, `unexpected_pending`). Но запись
        # вида ("ladder_delete", Refusal) не говорит, КАКОЙ ордер осиротел, а
        # шапка модуля обещает, что port_failures - это то, по чему драйвер
        # действует. Действовать по ней было нельзя.
        for stale in list(old_ticket.values()) + surplus:
            res = self.port.delete_pending(stale)
            if isinstance(res, Refusal) and res.retcode not in _GONE_CODES:
                self._note_refusal(f"ladder_delete#{stale}", res)
        if refused:
            self.pending_stops = kept
            self._basket_ver += 1
            self._costs_ver += 1
        return True

    def _service_pending_ladder_retry(self, time, open_side_price: float,
                                      close_side_price: float, spread_pts: float) -> bool:
        # copy of TickGridEngine._service_pending_ladder_retry with the port
        # call before the append; a broker refusal keeps the retry armed
        # (indistinguishable from the margin-gate refusal, same next-tick retry)
        r = self._pending_ladder_retry
        if r is None:
            return False
        reached_or_passed = (open_side_price == r.price) or not (
            (open_side_price <= r.price) if self.is_buy else (open_side_price >= r.price)
        )
        if reached_or_passed:
            self._pending_ladder_retry = None
            return False
        if self._margin_gate_allows(time, r.price, r.lot):
            res = self.port.place_stop(self.is_buy, r.price, r.lot,
                                       r.tp if r.beyond_tp_line else None,
                                       r.sl if r.beyond_tp_line else None, time)
            if not isinstance(res, Placed):
                self._note_refusal("retry_place", res)
                return True
            r.ticket = res.ticket
            self._pending_ladder_retry = None
            self.pending_stops.append(r)
            self._basket_ver += 1
            self._costs_ver += 1
            self._set_ct_reset(time)
            self._ct_override_active = False
            tp_now = self._tp_price(close_side_price)
            self._refresh_pending_brackets(tp_now, spread_pts)
        return True

    def _align_pending_stops(self, time=None) -> bool:
        """parent mutates rung prices in place (desired state); this override
        pushes the price changes to the broker afterwards.

        RETURNS process_order_stop_aligment()'s boolean, and HERE the false
        branch is genuinely reachable - which it is not in the simulator. The
        EA's contract is "true unless the broker refused at least one modify"
        (logic_handler.mqh:510-529), and its caller turns a false into a ZEROED
        _last_order_stop_count latch, which re-arms the alignment on the next
        idle tick. The sim never refuses, so it always returns true there; the
        live layer talks to a real broker and must report the refusal, or the
        latch would record an alignment that did not happen and the engine
        would stop retrying it. Before 2026-08-18 this override returned None,
        which the (then nonexistent) latch never read."""
        before = [(r, r.price) for r in self.pending_stops]
        ok = super()._align_pending_stops(time)
        for r, old_price in before:
            if r.ticket is None or r.price == old_price:
                continue
            res = self.port.modify_pending(r.ticket, price=r.price)
            if isinstance(res, Refusal):
                self._note_refusal("align_modify", res)
                ok = False
        return ok

    def resync_rung(self, ticket: int, actual_price: float, actual_lot: float,
                    time=None) -> str | None:
        """Reconcile-detected drift between a working stop at the broker
        and the engine's DESIRED rung under the same ticket. Created when
        a ladder-rebuild modify is refused (e.g. while frozen) - the
        'keep desired state' path above assumed reconcile resolves it,
        but reconcile only diffed ticket PRESENCE until 03.08 (live:
        broker held 0.01@4021.84 while the model wanted 0.11@4034.88 for
        2.5h). Price-only drift re-pushes via modify; a lot drift needs
        the EA-faithful delete + re-place (MT5 cannot modify an order's
        volume at all). Returns a human note, or None if in sync."""
        rung = self._rung_by_ticket(ticket)
        if rung is None:
            return None
        lot_ok = abs(rung.lot - actual_lot) < 1e-9
        if lot_ok and abs(rung.price - actual_price) < 1e-9:
            return None
        drift = (f"broker holds {actual_lot}@{actual_price}, model wants "
                 f"{rung.lot}@{rung.price}")
        if lot_ok:
            res = self.port.modify_pending(ticket, price=rung.price)
            if not isinstance(res, Refusal):
                return f"rung #{ticket} re-pushed by modify ({drift})"
            self._note_refusal("resync_modify", res)
        res = self.port.delete_pending(ticket)
        if isinstance(res, Refusal) and res.retcode not in _GONE_CODES:
            self._note_refusal("resync_delete", res)
            return f"rung #{ticket} drift persists ({drift}) - delete refused"
        res = self.port.place_stop(self.is_buy, rung.price, rung.lot,
                                   rung.tp if rung.beyond_tp_line else None,
                                   rung.sl if rung.beyond_tp_line else None, time)
        if isinstance(res, Placed):
            rung.ticket = res.ticket
            self._basket_ver += 1
            self._costs_ver += 1
            return f"rung #{ticket} re-placed as #{res.ticket} ({drift})"
        self._note_refusal("resync_place", res)
        rung.ticket = None
        self._basket_ver += 1
        self._costs_ver += 1
        return (f"rung #{ticket} deleted but re-place refused ({drift}) - "
                f"rung unpushed, ladder rebuild will retry")

    def _refresh_pending_brackets(self, tp: float, spread_pts: float) -> None:
        # parent decides brackets + far-pending deletions (data only); this
        # override diffs and pushes: deleted rungs -> delete_pending, changed
        # FUSE brackets -> modify_pending. Only beyond-line (fuse) brackets
        # go to the broker: a before-line rung's tp is the BASKET TP, which
        # the engine closes client-side at market crossing (tester
        # semantics); pushing it as a position/pending TP would let the
        # server close individual legs at the exact level - a different
        # execution model. The live driver pushes the protective basket TP
        # separately (contract §2a note on modify_position_tp).
        before = [(r, r.tp, r.sl, r.beyond_tp_line) for r in self.pending_stops]
        super()._refresh_pending_brackets(tp, spread_pts)
        survivors = {id(r) for r in self.pending_stops}
        for r, old_tp, old_sl, old_beyond in before:
            if id(r) not in survivors:
                if r.ticket is not None:
                    res = self.port.delete_pending(r.ticket)
                    if isinstance(res, Refusal) and res.retcode not in _GONE_CODES:
                        self._note_refusal("far_delete", res)
                continue
            if r.ticket is None:
                continue
            if r.beyond_tp_line:
                if (r.tp, r.sl) != (old_tp, old_sl) or not old_beyond:
                    res = self.port.modify_pending(r.ticket, tp=r.tp, sl=r.sl)
                    if isinstance(res, Refusal):
                        self._note_refusal("bracket_modify", res)
            elif old_beyond:
                # crossed back before the line - clear the fuse bracket
                # (0.0 = clear, the MT5 convention)
                res = self.port.modify_pending(r.ticket, tp=0.0, sl=0.0)
                if isinstance(res, Refusal):
                    self._note_refusal("bracket_clear", res)

    def _close_remnant_cycle(self, time, reason: str | None = "fuse") -> None:
        # the parent clears pending_stops as part of shutting the side down -
        # in live those are REAL working orders: delete them first
        for p in self.pending_stops:
            if p.ticket is None:
                continue
            res = self.port.delete_pending(p.ticket)
            if isinstance(res, Refusal) and res.retcode not in _GONE_CODES:
                self._note_refusal(f"remnant_delete_pending#{p.ticket}", res)
        super()._close_remnant_cycle(time, reason)
        # T-571 (07.10.2026): the cycle is over and no order is left; the flag that routes the step to the pending machinery must follow the book.  The parent clears it in
        # _process_fuse_closes (the refresher at tick_core.py:3655) - disabled here, the broker closes the brackets - and the only reset left was _close_all, which needs an
        # order.  After a stop-out or a manual close that took the last fuse position the flag stayed True, every later tick came back here (one phantom cycle and one margin
        # sample a tick) and the first-order branch was never reached; the flag is part of the snapshot, so a restart did not heal it.  Here the orders are empty by the
        # callers' contract, so this evaluates False and the side reopens on the next tick; with an order left it is the parent's own expression.
        self._fuse_alive = self._has_fuse_orders()

    # ------------------------------------------------------------------
    # Terminal-side simulators DISABLED - live facts arrive via inject_*
    # ------------------------------------------------------------------

    def _process_pending_fills(self, time, open_side_price: float) -> bool:
        return False

    def _process_fuse_closes(self, time, close_side_price: float) -> bool:
        return False

    # ------------------------------------------------------------------
    # INBOUND injections (§2b) - reconciliation-discovered facts
    # ------------------------------------------------------------------

    def _realize_one_closed(self, order: Order, time, price: float) -> float:
        """Shared realization for a single position the BROKER closed (or a
        partial-close remnant): the _force_close_order accounting shape
        minus the remnant-cycle check (callers decide that)."""
        profit = ((price - order.open_price) if self.is_buy
                  else (order.open_price - price)) * self.contract_size * order.lot
        if self.swap_settings is not None or self.commission_settings is not None:
            profit += order_cost_usd(
                order.open_time, time, order.open_price, price, order.lot, self.is_buy,
                self.point_size, self.contract_size, self.swap_settings, self.commission_settings,
                open_contract_size=self._entry_contract_size(order), swap_rate_at=self._swap_rate_at,
                round_to_cents=self.settings.round_costs_to_cents,
            )
            self._accumulate_cost_split(time, price, (order,))
        self._basket_ver += 1
        self._costs_ver += 1
        self._fuse_realized += profit
        self.realized_total += profit
        self._fuse_closed_count += 1
        self.orders.remove(order)
        return profit

    def _order_by_ticket(self, ticket: int) -> Order | None:
        for o in self.orders:
            if o.ticket == ticket:
                return o
        return None

    def _rung_by_ticket(self, ticket: int) -> PendingStop | None:
        for p in self.pending_stops:
            if p.ticket == ticket:
                return p
        return None

    def inject_pending_fills(self, fills: list[tuple[int, float, float]], time) -> int:
        """Rungs the BROKER filled (reconciliation batch for one poll):
        fills = [(ticket, actual_price, actual_lot)]. Mirrors the parent's
        _process_pending_fills conversion - lvl-ordered insert, fuse
        brackets carried, ONE align/timer pass for the whole batch (the
        parent also aligns once per tick, not once per rung). Unknown
        tickets are skipped (already converted, or a foreign object the
        reconciler shouldn't have routed here). Returns rungs converted."""
        converted = 0
        for ticket, price, lot in fills:
            rung = self._rung_by_ticket(ticket)
            if rung is None:
                continue
            self.pending_stops.remove(rung)
            order = Order(
                lvl=rung.lvl, open_price=price, lot=lot, open_time=time,
                fuse_tp=rung.tp if rung.beyond_tp_line else None,
                fuse_sl=rung.sl if rung.beyond_tp_line else None,
                open_contract_size=self.contract_size,
                ticket=ticket,
            )
            pos = len(self.orders)
            while pos > 0 and self.orders[pos - 1].lvl > order.lvl:
                pos -= 1
            self.orders.insert(pos, order)
            if order.fuse_tp is not None:
                self._fuse_alive = True
            converted += 1
        if converted:
            self._basket_ver += 1
            self._costs_ver += 1
            # T-085: NO alignment here, exactly as in the simulator's
            # _process_pending_fills. A rung fills at the BROKER, and the EA
            # learns of it only on a later tick, through the
            # _last_order_stop_count latch in its final `else` branch
            # (_maybe_align_on_idle). Leaving the call here would be WORSE
            # than before the port: driver.py:553-556 drives this engine
            # through _step_tick, so the idle branch fires too and the rungs
            # would be aligned TWICE per fill.
            self._set_ct_reset(time)
            self._ct_override_active = False
        return converted

    def inject_position_closed(self, ticket: int, price: float, time,
                               reason: str) -> float | None:
        """A position the BROKER closed (TP/SL/stop-out/manual - the
        reconciler classifies via deal reason, matrix §E). Realizes exactly
        like the sim's server-side closes; taking the last order closes the
        remnant cycle with `reason`. Returns realized profit, or None for
        an unknown ticket."""
        order = self._order_by_ticket(ticket)
        if order is None:
            return None
        was_fuse = order.fuse_tp is not None or order.fuse_sl is not None
        profit = self._realize_one_closed(order, time, price)
        if not self.orders and not self.pending_stops:
            # a fuse-bracketed last order closing on its own bracket is the
            # tester's "fuse" cycle, whatever the broker deal reason says -
            # keeps live cycle cards comparable with backtest cards
            self._close_remnant_cycle(time, reason="fuse" if was_fuse else reason)
        return profit

    def _step_tick(self, i: int) -> int:
        """T-103: перед всякой работой тика гасим долг по отвергнутым
        удалениям. Место выбрано потому, что через _step_tick идут ОБА
        потребителя живого движка - драйвер (driver.py:553-556) и
        chaos-стенд, - то есть повтор не может оказаться в ветке, которую
        кто-то из них не исполняет."""
        self._retry_refused_deletes()
        return super()._step_tick(i)

    def inject_pending_gone(self, ticket: int, time, reason: str = "canceled") -> bool:
        """A rung the BROKER dropped WITHOUT filling (canceled/expired/
        REJECT_CANCEL). The engine's ladder machinery re-fires per its own
        logic on later ticks. Returns True if the rung was known."""
        rung = self._rung_by_ticket(ticket)
        if rung is None:
            return False
        self.pending_stops.remove(rung)
        self._basket_ver += 1
        self._costs_ver += 1
        if not self.orders and not self.pending_stops:
            self._close_remnant_cycle(time, reason=reason)
        return True

    def inject_volume_change(self, ticket: int, actual_lot: float, time,
                             price: float | None = None) -> bool:
        """Policy P1: a partial close shrank a position - accept the actual
        volume; the closed slice realizes at `price` (the partial-close deal
        price) so realized_total tracks the broker's balance moves. Returns
        True if the ticket was known."""
        order = self._order_by_ticket(ticket)
        if order is None:
            return False
        delta = order.lot - actual_lot
        if delta <= 0:
            order.lot = actual_lot
            self._basket_ver += 1
            self._costs_ver += 1
            return True
        if price is not None:
            profit = ((price - order.open_price) if self.is_buy
                      else (order.open_price - price)) * self.contract_size * delta
            self._fuse_realized += profit
            self.realized_total += profit
        order.lot = actual_lot
        self._basket_ver += 1
        self._costs_ver += 1
        return True

    def _record_margin(self, time) -> None:
        # T-569 (07.10.2026): the margin and lot curves are a BACKTEST product (the margin-over-time chart); nothing in the engine or the live layer reads them (audit of
        # 07.10: two appends, no other work, no reader).  They grew one sample per change of the order set and, in four engine states - a flat side whose first order is
        # denied, a basket whose add is denied, an armed ladder retry, a pending step with no orders - one sample PER TICK: the retired gold bot's buffers reached 65 536 and
        # 32 768 slots (add_broker denials 42 653 and 21 423) and a margin-starved account on a synthetic tape took the snapshot to 33.6 MB.  Recording nothing changes no decision.
        return None
