"""Poll-based live-state reconciliation (docs/BROKER_SIGNALS_TRIAGE.md).

The triage's core architectural decision, verbatim: broker events are a
POKE, never the source of truth - MQL5's own docs warn OnTradeTransaction
arrival order is not guaranteed and the 1024-event queue can drop events.
So the supervisor's authoritative loop is:

    poke (timer, or a future bridge-EA relaying DEAL_ADD/ORDER_ADD/
    ORDER_DELETE through the command-file channel)
        -> snapshot_broker_state(mt5, symbol, magic)
        -> diff_states(expected, actual)
        -> discrepancies == [] ? continue : STOP OPENING + alert operator

A discrepancy is never "auto-corrected" by more trading: the grid's money
math depends on every level's existence, so an unexplained missing/extra
position means the bot's model of the world is wrong - the only safe
reaction is to stop opening and surface it (financial-safety principle:
small bugs are monetary risk).

No MetaTrader5 import at module level; `mt5` is injected (tests use
stubs)."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class LivePosition:
    ticket: int
    is_buy: bool
    lot: float
    open_price: float
    comment: str = ""
    time: float = 0.0            # epoch seconds (time_msc preferred)
    tp: float = 0.0
    sl: float = 0.0


@dataclass(frozen=True)
class LivePending:
    ticket: int
    is_buy_stop: bool
    lot: float
    price: float
    comment: str = ""
    time: float = 0.0
    tp: float = 0.0
    sl: float = 0.0


@dataclass
class BrokerSnapshot:
    positions: list[LivePosition] = field(default_factory=list)
    pendings: list[LivePending] = field(default_factory=list)


# MT5 numeric type constants (subset used here)
_POSITION_TYPE_BUY = 0
_ORDER_TYPE_BUY_STOP = 4
_ORDER_TYPE_SELL_STOP = 5


def _obj_time(o) -> float:
    msc = getattr(o, "time_msc", None) or getattr(o, "time_setup_msc", None)
    if msc:
        return float(msc) / 1000.0
    return float(getattr(o, "time", None) or getattr(o, "time_setup", 0) or 0)


class BrokerBookUnreadable(RuntimeError):
    """positions_get()/orders_get() answered None. MetaTrader5 returns None
    on an IPC/terminal error and an EMPTY tuple when there is nothing, so
    None says nothing about the book. The old `or []` read it as an empty
    book: startup 'started flat' next to live positions, and poll() booked
    every expected position as closed (30.09 review, P13)."""


def snapshot_broker_state(mt5, symbol: str, magic: int) -> BrokerSnapshot:
    """One authoritative read of everything this bot owns on the account:
    open positions + working stop orders for `symbol` filtered by the
    bot's own magic number (never touch anything else on the account).
    Raises BrokerBookUnreadable when either read fails (None) - never
    returns an empty book for a read that did not happen."""
    snap = BrokerSnapshot()
    poss = mt5.positions_get(symbol=symbol)
    if poss is None:
        raise BrokerBookUnreadable(f"broker book unreadable ({symbol}): "
                                   f"positions_get -> None (IPC error)")
    for p in poss:
        if getattr(p, "magic", None) != magic:
            continue
        snap.positions.append(LivePosition(
            ticket=p.ticket, is_buy=(p.type == _POSITION_TYPE_BUY),
            lot=p.volume, open_price=p.price_open, comment=getattr(p, "comment", ""),
            time=_obj_time(p), tp=float(getattr(p, "tp", 0.0) or 0.0),
            sl=float(getattr(p, "sl", 0.0) or 0.0)))
    ords = mt5.orders_get(symbol=symbol)
    if ords is None:
        raise BrokerBookUnreadable(f"broker book unreadable ({symbol}): "
                                   f"orders_get -> None (IPC error)")
    for o in ords:
        if getattr(o, "magic", None) != magic:
            continue
        if o.type not in (_ORDER_TYPE_BUY_STOP, _ORDER_TYPE_SELL_STOP):
            continue
        snap.pendings.append(LivePending(
            ticket=o.ticket, is_buy_stop=(o.type == _ORDER_TYPE_BUY_STOP),
            lot=o.volume_current, price=o.price_open, comment=getattr(o, "comment", ""),
            time=_obj_time(o), tp=float(getattr(o, "tp", 0.0) or 0.0),
            sl=float(getattr(o, "sl", 0.0) or 0.0)))
    return snap


@dataclass
class Discrepancy:
    kind: str      # missing_position | unexpected_position | lot_mismatch |
                   # missing_pending | unexpected_pending
    detail: str
    ticket: int | None = None


def diff_states(expected: BrokerSnapshot, actual: BrokerSnapshot,
                lot_tolerance: float = 0.0) -> list[Discrepancy]:
    """Symmetric diff keyed by ticket. `expected` is what the supervisor
    believes it holds (its own ledger of confirmed sends/fills); `actual`
    is a fresh snapshot_broker_state(). An empty result means the world
    matches the model. lot_tolerance covers brokers that shave volume on
    partial closes (0.0 = exact, the default)."""
    out: list[Discrepancy] = []

    exp_pos = {p.ticket: p for p in expected.positions}
    act_pos = {p.ticket: p for p in actual.positions}
    for t, p in exp_pos.items():
        a = act_pos.get(t)
        if a is None:
            out.append(Discrepancy("missing_position",
                f"position #{t} ({'buy' if p.is_buy else 'sell'} {p.lot}) expected but absent "
                f"- closed server-side (TP/SL/stop-out) or by the operator?", t))
        elif abs(a.lot - p.lot) > lot_tolerance:
            out.append(Discrepancy("lot_mismatch",
                f"position #{t}: expected lot {p.lot}, broker has {a.lot} (partial close?)", t))
    for t, a in act_pos.items():
        if t not in exp_pos:
            out.append(Discrepancy("unexpected_position",
                f"position #{t} ({'buy' if a.is_buy else 'sell'} {a.lot} @ {a.open_price}) "
                f"exists at the broker but not in the supervisor ledger", t))

    exp_pen = {p.ticket: p for p in expected.pendings}
    act_pen = {p.ticket: p for p in actual.pendings}
    for t, p in exp_pen.items():
        a = act_pen.get(t)
        if a is None:
            out.append(Discrepancy("missing_pending",
                f"pending #{t} ({'buy_stop' if p.is_buy_stop else 'sell_stop'} {p.lot} @ {p.price}) "
                f"expected but absent - activated (check positions/deals) or cancelled?", t))
        elif abs(a.lot - p.lot) > lot_tolerance or abs(a.price - p.price) > 1e-9:
            # a refused ladder modify leaves the model's DESIRED rung ahead
            # of the broker's actual order (live 03.08: 2.5h of silent
            # drift) - surface it so the engine can re-push
            out.append(Discrepancy("pending_mismatch",
                f"pending #{t}: broker holds {a.lot} @ {a.price}, "
                f"model wants {p.lot} @ {p.price}", t))
    for t, a in act_pen.items():
        if t not in exp_pen:
            out.append(Discrepancy("unexpected_pending",
                f"pending #{t} ({'buy_stop' if a.is_buy_stop else 'sell_stop'} {a.lot} @ {a.price}) "
                f"exists at the broker but not in the supervisor ledger", t))
    return out


# ===========================================================================
# §9.6: the REAL reconciler - classification via history, routed to inject_*
# ===========================================================================

# ENUM_DEAL_REASON subset (matrix §E classification)
_DEAL_REASON_MAP = {
    0: "manual",     # CLIENT
    1: "manual",     # MOBILE
    2: "manual",     # WEB
    3: "expert",     # EXPERT (should be us - but we didn't do it: still M1 class)
    4: "sl",
    5: "tp",
    6: "stop_out",   # SO
}
_ORDER_STATE_CANCELED = 2
_ORDER_STATE_FILLED = 4
_ORDER_STATE_REJECTED = 5
_ORDER_STATE_EXPIRED = 6
_DEAL_ENTRY_IN = 0
_DEAL_ENTRY_OUT = 1


def _t64(epoch_sec: float):
    import numpy as np
    return np.datetime64(int(round(epoch_sec * 1000.0)), "ms").astype("datetime64[ns]")


@dataclass
class ReconcileReport:
    injected: list[str] = field(default_factory=list)
    deferred: list[str] = field(default_factory=list)   # unexplained, waiting for history
    freeze: list[str] = field(default_factory=list)     # reasons to stop new exposure
    alerts: list[str] = field(default_factory=list)     # operator notifications (SO1/M1/A1)

    @property
    def clean(self) -> bool:
        return not (self.deferred or self.freeze)


class LiveReconciler:
    """Matrix §E: the bot's sensory organ. Runs every main-loop iteration
    (and after every WAIT/reconnect): snapshots the broker book, diffs it
    against the ENGINES' desired state, classifies every divergence via
    history deals/orders and INJECTS the facts through the LiveTickGridEngine
    inbound API. Ordering per poll mirrors the sim harness: pending fills
    as one batch per side, then position closes.

    An unexplained divergence is DEFERRED (history lags the book by a
    moment); the same ticket unexplained for `defer_limit` consecutive
    polls escalates to freeze - the world model is wrong and more trading
    on top of it is monetary risk (financial-safety principle)."""

    def __init__(self, mt5, symbol: str, magic: int, short_engine, long_engine,
                 *, defer_limit: int = 3, journal=None):
        """journal (T-112, 2026-08-19): необязательный JournalWriter. Сверка
        приносит движку ФАКТЫ РЫНКА - заливы отложенных, закрытия со стороны
        брокера, - и без них голден-реплей §7 невозможен: ReplayBroker отдаёт
        назад только результаты вызовов брокера. То есть журнал ОДНИХ вызовов
        не является записью §7, он её половина, и половина неработающая.
        Запись сюда чисто дописывающая: если journal не задан, поведение
        сверки байт в байт прежнее."""
        self.mt5 = mt5
        self.symbol = symbol
        self.magic = magic
        self.short = short_engine
        self.long = long_engine
        self.journal = journal
        self.adoptable: dict[int, str] = {}      # ticket -> note (WAL-resolved sends)
        self._defer_counts: dict[tuple, int] = {}
        self._foreign_alerted: set[int] = set()
        self._unreadable_streak = 0              # T-507 (3): consecutive skipped polls
        # T-620 (31.10.2026): RUNTIME adoption by proof. proof_lookup(position) -> cid or None is set by the driver
        # (WAL lookup by the position's comment cid); a hit moves the ticket into `adoptable` and `runtime_proven`
        # (the driver folds it in with the startup helper _adopt_known_inflight); a miss keeps the S1 FREEZE.
        self.proof_lookup = None
        self.runtime_proven: dict[int, object] = {}   # ticket -> the LivePosition/LivePending already read (D1)

    def _rec(self, kind: str, **fields) -> None:
        """Записать инъекцию в журнал §7, если он взведён (T-112)."""
        if self.journal is not None:
            self.journal.record_injection(kind, **fields)

    # -- expected (engine) side --

    def expected(self) -> BrokerSnapshot:
        snap = BrokerSnapshot()
        for eng in (self.long, self.short):
            for o in eng.orders:
                if o.ticket is not None:
                    snap.positions.append(LivePosition(
                        ticket=o.ticket, is_buy=eng.is_buy, lot=o.lot,
                        open_price=o.open_price))
            for p in eng.pending_stops:
                if p.ticket is not None:
                    snap.pendings.append(LivePending(
                        ticket=p.ticket, is_buy_stop=eng.is_buy, lot=p.lot,
                        price=p.price))
        return snap

    def _engine_of_position(self, ticket: int):
        for eng in (self.long, self.short):
            for o in eng.orders:
                if o.ticket == ticket:
                    return eng
        return None

    def _engine_of_pending(self, ticket: int):
        for eng in (self.long, self.short):
            for p in eng.pending_stops:
                if p.ticket == ticket:
                    return eng
        return None

    # -- history lookups --

    def _deals_for_position(self, ticket: int):
        return list(self.mt5.history_deals_get(position=ticket) or ())

    def _order_from_history(self, ticket: int):
        got = self.mt5.history_orders_get(ticket=ticket) or ()
        return got[0] if got else None

    def _prove_runtime(self, pos) -> bool:
        """True when proof_lookup finds the position's cid among OUR WAL exposure intents (symbol, magic, side and
        volume already checked by the lookup). Records the ticket as adoptable; a lookup error is a miss (freeze)."""
        if pos is None:
            return False
        try:
            cid = self.proof_lookup(pos)
        except Exception:
            return False
        if not cid:
            return False
        self.adoptable[int(pos.ticket)] = cid
        self.runtime_proven[int(pos.ticket)] = pos
        return True

    def _defer(self, report: ReconcileReport, key: tuple, msg: str,
               limit_msg: str, limit: int) -> None:
        n = self._defer_counts.get(key, 0) + 1
        self._defer_counts[key] = n
        if n >= limit:
            report.freeze.append(limit_msg)
        else:
            report.deferred.append(msg)

    # -- the poll --

    def poll(self, defer_limit: int | None = None) -> ReconcileReport:
        limit = 3 if defer_limit is None else defer_limit
        report = ReconcileReport()
        try:
            actual = snapshot_broker_state(self.mt5, self.symbol, self.magic)
        except BrokerBookUnreadable as e:
            # P13: skip the whole cycle - an empty read made every expected
            # position "vanish" and took the OUT deal of an EARLIER partial
            # close as its closing deal. Nothing is injected and no defer
            # counter moves (WAIT never burns retries or freezes); the entry
            # keeps report.clean False, so a dirty level is never confirmed
            # on a read that did not happen.
            report.deferred.append(f"{e} - reconcile skipped this cycle")
            # T-507 (3): a long None with a healthy terminal_info() must not
            # stay silent - alert once per streak at the defer limit
            self._unreadable_streak += 1
            if self._unreadable_streak == limit:
                report.alerts.append(f"broker book unreadable for {limit} consecutive "
                                     f"reconcile cycles - the bot trades blind to "
                                     f"the book ({e})")
            return report
        self._unreadable_streak = 0
        expected = self.expected()
        diffs = diff_states(expected, actual)
        exp_pen_tickets = {p.ticket for p in expected.pendings}
        exp_pos_lot = {p.ticket: float(p.lot) for p in expected.positions}
        act_pos = {p.ticket: p for p in actual.positions}
        act_pen = {p.ticket: p for p in actual.pendings}

        fills_by_side: dict[bool, list] = {True: [], False: []}
        fill_time_by_side: dict[bool, float] = {}
        closes: list[tuple] = []   # (engine, ticket, price, t_epoch, reason)

        for d in diffs:
            ticket = int(d.ticket)
            key = (d.kind, ticket)

            if d.kind == "missing_position":
                eng = self._engine_of_position(ticket)
                # T-507 (2): the closing OUT carries the expected lot; an OUT
                # of another volume is an EARLIER partial close - wait for ours
                # (or the history proves the whole position closed: OUT volumes
                # sum to the IN volumes - a partial and the final close landed
                # between two polls)
                lot = exp_pos_lot.get(ticket)
                deals = self._deals_for_position(ticket)
                all_outs = [x for x in deals
                            if getattr(x, "entry", None) == _DEAL_ENTRY_OUT]
                vin = sum(float(getattr(x, "volume", 0.0)) for x in deals
                          if getattr(x, "entry", None) == _DEAL_ENTRY_IN)
                vout = sum(float(getattr(x, "volume", 0.0)) for x in all_outs)
                outs = [x for x in all_outs
                        if lot is None or abs(float(getattr(x, "volume", 0.0))
                                              - lot) < 1e-9]
                if not outs and all_outs and vin > 0 and abs(vout - vin) < 1e-9:
                    outs = all_outs
                if not outs:
                    self._defer(report, key,
                                f"position #{ticket} vanished, no OUT deal of "
                                f"its lot yet",
                                f"position #{ticket} vanished, UNEXPLAINED after "
                                f"{limit} polls", limit)
                    continue
                last = outs[-1]
                reason = _DEAL_REASON_MAP.get(getattr(last, "reason", None), "manual")
                closes.append((eng, ticket, float(last.price), _obj_time(last), reason))
                if reason == "stop_out":
                    report.alerts.append(f"STOP-OUT: position #{ticket} liquidated "
                                         f"by the server (SO1: engine continues)")
                elif reason in ("manual", "expert"):
                    report.alerts.append(f"position #{ticket} closed manually "
                                         f"({reason}) - adapting (M1)")

            elif d.kind == "missing_pending":
                eng = self._engine_of_pending(ticket)
                horder = self._order_from_history(ticket)
                state = getattr(horder, "state", None) if horder is not None else None
                if state == _ORDER_STATE_FILLED:
                    ins = [x for x in self._deals_for_position(ticket)
                           if getattr(x, "entry", None) == _DEAL_ENTRY_IN]
                    if not ins:
                        self._defer(report, key,
                                    f"pending #{ticket} FILLED but IN deal not in "
                                    f"history yet",
                                    f"pending #{ticket} FILLED, deal UNEXPLAINED "
                                    f"after {limit} polls", limit)
                        continue
                    deal = ins[-1]
                    side = eng.is_buy if eng is not None else True
                    fills_by_side[side].append(
                        (ticket, float(deal.price), float(deal.volume)))
                    fill_time_by_side[side] = max(
                        fill_time_by_side.get(side, 0.0), _obj_time(deal))
                elif state in (_ORDER_STATE_CANCELED, _ORDER_STATE_REJECTED,
                               _ORDER_STATE_EXPIRED):
                    reason = {_ORDER_STATE_CANCELED: "canceled",
                              _ORDER_STATE_REJECTED: "rejected",
                              _ORDER_STATE_EXPIRED: "expired"}[state]
                    if eng is not None:
                        t = _obj_time(horder) or _now_fallback(self.mt5, self.symbol)
                        eng.inject_pending_gone(ticket, _t64(t), reason=reason)
                        self._rec("pending_gone", is_buy=eng.is_buy,
                                  ticket=ticket, reason=reason)
                        report.injected.append(f"pending #{ticket} {reason}")
                else:
                    self._defer(report, key,
                                f"pending #{ticket} vanished, not in history yet",
                                f"pending #{ticket} vanished, UNEXPLAINED after "
                                f"{limit} polls", limit)

            elif d.kind == "lot_mismatch":
                eng = self._engine_of_position(ticket)
                actual_lot = act_pos[ticket].lot
                outs = [x for x in self._deals_for_position(ticket)
                        if getattr(x, "entry", None) == _DEAL_ENTRY_OUT]
                price = float(outs[-1].price) if outs else None
                t = _obj_time(outs[-1]) if outs else _now_fallback(self.mt5, self.symbol)
                if eng is not None:
                    eng.inject_volume_change(ticket, actual_lot, _t64(t), price=price)
                    self._rec("volume_change", is_buy=eng.is_buy, ticket=ticket,
                              lot=actual_lot, price=price)
                    report.injected.append(
                        f"position #{ticket} volume -> {actual_lot} (partial close, P1)")
                    if price is None:
                        report.alerts.append(f"position #{ticket} partial close had no "
                                             f"OUT deal - realized PnL slice untracked")

            elif d.kind == "pending_mismatch":
                eng = self._engine_of_pending(ticket)
                a = act_pen.get(ticket)
                if eng is not None and a is not None:
                    note = eng.resync_rung(
                        ticket, a.price, a.lot,
                        _t64(_now_fallback(self.mt5, self.symbol)))
                    if note:
                        report.injected.append(note)
                        report.alerts.append(f"rung drift: {note}")

            elif d.kind in ("unexpected_position", "unexpected_pending"):
                if ticket in self.adoptable:
                    # WAL-resolved in-flight send: the driver adopts it
                    report.deferred.append(f"{d.kind} #{ticket}: known in-flight "
                                           f"({self.adoptable[ticket]}) - adopt")
                    if ticket in self.runtime_proven:      # D1: keep the freshest object for the retry
                        self.runtime_proven[ticket] = act_pos.get(ticket) or act_pen.get(ticket) \
                            or self.runtime_proven[ticket]
                elif d.kind == "unexpected_position" and ticket in exp_pen_tickets:
                    # pending->position transition caught mid-flight: the
                    # position ticket IS one of our working stops (MT5 keeps
                    # the ticket across activation). The server filled it
                    # before its crossing tick reached our copy_ticks feed -
                    # the missing_pending branch (or the engine stepping the
                    # late tick) resolves it; freezing here is a false S1.
                    # Caught live 03.08 16:39 (XAUUSD #721123956: filled
                    # 16:39:05.581, frozen 16:39:06, 6s after placement).
                    self._defer(report, key,
                                f"position #{ticket} is our just-activated "
                                f"stop - awaiting fill classification",
                                f"position #{ticket} activated stop UNEXPLAINED "
                                f"after {limit} polls", limit)
                elif (self.proof_lookup is not None
                      and self._prove_runtime((act_pos if d.kind == "unexpected_position" else act_pen).get(ticket))):
                    cid = self.adoptable[ticket]
                    report.deferred.append(f"{d.kind} #{ticket}: proven by WAL comment cid "
                                           f"{cid} (runtime) - adopt")
                else:
                    report.freeze.append(
                        f"{d.kind} #{ticket} bearing OUR magic with no WAL trace - "
                        f"possible second instance (S1 breach)")

        # inject in the sim-harness order: fills (one batch per side), closes
        for side, fills in fills_by_side.items():
            if not fills:
                continue
            eng = self.long if side else self.short
            t = _t64(fill_time_by_side[side])
            n = eng.inject_pending_fills(fills, t)
            self._rec("pending_fills", is_buy=eng.is_buy,
                      fills=[list(f) for f in fills], n=n)
            report.injected.append(f"{n} pending fill(s) on the "
                                   f"{'long' if side else 'short'} side")
        for eng, ticket, price, t_epoch, reason in closes:
            if eng is None:
                continue
            eng.inject_position_closed(ticket, price, _t64(t_epoch), reason=reason)
            self._rec("position_closed", is_buy=eng.is_buy, ticket=ticket,
                      price=price, reason=reason)
            report.injected.append(f"position #{ticket} closed ({reason}) @ {price}")

        # clear defer counters for tickets that are no longer diverging
        live_keys = {(d.kind, int(d.ticket)) for d in diffs}
        self._defer_counts = {k: v for k, v in self._defer_counts.items()
                              if k in live_keys}

        # A1 policy: foreign objects - never touch, alert once. `or []` is
        # right for None here (P13): an unreadable read only skips the foreign
        # check this cycle - it books nothing, and the alert comes next cycle.
        for p in (self.mt5.positions_get(symbol=self.symbol) or []):
            if getattr(p, "magic", None) != self.magic \
                    and p.ticket not in self._foreign_alerted:
                self._foreign_alerted.add(p.ticket)
                report.alerts.append(f"foreign position #{p.ticket} "
                                     f"(magic {getattr(p, 'magic', None)}) shares "
                                     f"our margin - ignoring (A1)")
        return report


def _now_fallback(mt5, symbol: str) -> float:
    tick = mt5.symbol_info_tick(symbol)
    return float(getattr(tick, "time", 0) or 0) if tick is not None else 0.0


# --- cold adoption (matrix A14 / contract §6.4) -----------------------------

def adopt_position(engine, ticket: int, lot: float, price: float, t64) -> None:
    """Adopt one broker position into an engine as the next grid level.
    Mimics _open_first_order/_add_level bookkeeping minus gates/port."""
    from ..engine.orders import Order
    first = not engine.orders
    lvl = max((o.lvl for o in engine.orders), default=0) + 1
    engine.orders.append(Order(lvl=lvl, open_price=price, lot=lot, open_time=t64,
                               open_contract_size=engine.contract_size,
                               ticket=ticket))
    engine._basket_ver += 1
    if first:
        engine._cycle_open_time = t64
        engine._cycle_base_lot = lot
        engine._fuse_realized = 0.0
        engine._fuse_closed_count = 0


def cold_adopt(short_engine, long_engine, snapshot: BrokerSnapshot) -> list[str]:
    """First run / lost snapshot: reconstruct the DESIRED grid from the
    broker book alone (contract §6.4). Levels are assigned by open order:
    grid opens are strictly sequential per side, so open-time order IS the
    level order. Rung tp/sl/beyond flags are NOT reconstructed - the
    engine's own _refresh_pending_brackets/_align_pending_stops re-derive
    and push them on the first serviced tick. Returns human lines of what
    was adopted (the caller logs them)."""
    from ..engine.orders import PendingStop
    lines: list[str] = []
    for is_buy, eng in ((True, long_engine), (False, short_engine)):
        poss = sorted((p for p in snapshot.positions if p.is_buy == is_buy),
                      key=lambda p: p.time)
        for p in poss:
            adopt_position(eng, p.ticket, p.lot, p.open_price, _t64(p.time))
            lines.append(f"adopted position #{p.ticket} as "
                         f"{'long' if is_buy else 'short'} lvl "
                         f"{eng.orders[-1].lvl} ({p.lot} @ {p.open_price})")
        rungs = [p for p in snapshot.pendings if p.is_buy_stop == is_buy]
        # depth order: buy stops ascend price away from market, sell stops descend
        rungs.sort(key=lambda p: p.price, reverse=not is_buy)
        next_lvl = max((o.lvl for o in eng.orders), default=0)
        for i, r in enumerate(rungs, start=1):
            beyond = bool(r.tp and r.sl)   # fuse bracket rungs carry both
            eng.pending_stops.append(PendingStop(
                lvl=next_lvl + i, price=r.price, lot=r.lot,
                tp=r.tp or None, sl=r.sl or None,
                beyond_tp_line=beyond, ticket=r.ticket))
            lines.append(f"adopted pending #{r.ticket} as "
                         f"{'long' if is_buy else 'short'} rung lvl {next_lvl + i} "
                         f"({r.lot} @ {r.price})")
        if rungs:
            eng._basket_ver += 1
    return lines
