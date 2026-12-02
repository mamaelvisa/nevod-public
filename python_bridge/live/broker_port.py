"""BrokerPort - the outbound half of the live<->core contract
(docs/LIVE_CORE_CONTRACT.md §3).

The LiveTickGridEngine's overridden mutators talk to a BrokerPort and
mutate engine state only from the CONFIRMED result (actual price / volume /
ticket). Implementations:

- SimBroker (here): a perfect in-memory broker - fills at the requested
  price, never refuses. Doubles as the server-side simulator for parity
  tests: on_tick() executes working stop orders and position TP/SL exactly
  like the tester's terminal model, emitting events the sim reconciler
  feeds back through the engine's inject_* API.
- JournalingPort / ReplayBroker (here): the golden-replay pair (§7) - one
  records every call+result of a real session, the other plays the results
  back so the decision stream can be verified bit-exact offline.
- MT5Broker (later, §9.6): the real thing - wraps the python bridge, owns
  the WAL (§G) and the RetryBudget/retcode_policy handling INSIDE, so the
  engine only ever sees Fill/Placed/Done/Refusal.

No MetaTrader5 import anywhere in this module."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, Union

from .retcode_policy import Reaction, classify


# --- result types -----------------------------------------------------------

@dataclass(frozen=True)
class Fill:
    """A deal happened: actual execution values, not the requested ones."""
    ticket: int          # position ticket the deal opened/closed
    price: float
    lot: float


@dataclass(frozen=True)
class Placed:
    """A pending order is now working at the broker."""
    ticket: int


@dataclass(frozen=True)
class Done:
    """A modify/delete was accepted."""
    pass


@dataclass(frozen=True)
class Refusal:
    """The request did not happen. reaction pre-classified per
    docs/LIVE_EVENT_MATRIX.md §B so the engine override / driver never
    re-derives policy from raw retcodes."""
    retcode: int
    reaction: Reaction
    note: str = ""

    @classmethod
    def of(cls, retcode: int, note: str = "") -> "Refusal":
        return cls(retcode=retcode, reaction=classify(retcode), note=note)


OpenResult = Union[Fill, Refusal]
CloseResult = Union[Fill, Refusal]
PlaceResult = Union[Placed, Refusal]
ModifyResult = Union[Done, Refusal]


class BrokerPort(Protocol):
    """Synchronous execution surface consumed by LiveTickGridEngine's
    overrides (contract §2a). `time`/`price_hint` are the engine's tick
    values - a real broker fills wherever it fills; the hints exist for
    journaling and for SimBroker's perfect fills."""

    def market_open(self, is_buy: bool, lot: float, price_hint: float, time) -> OpenResult: ...
    def close_position(self, ticket: int, lot: float, price_hint: float, time) -> CloseResult: ...
    def place_stop(self, is_buy: bool, price: float, lot: float,
                   tp: float | None, sl: float | None, time) -> PlaceResult: ...
    def modify_pending(self, ticket: int, *, price: float | None = None,
                       tp: float | None = None, sl: float | None = None) -> ModifyResult: ...
    def delete_pending(self, ticket: int) -> ModifyResult: ...
    def modify_position_tp(self, ticket: int, tp: float | None) -> ModifyResult: ...


# --- SimBroker --------------------------------------------------------------

@dataclass
class SimPosition:
    ticket: int
    is_buy: bool
    lot: float
    open_price: float
    tp: float | None = None
    sl: float | None = None


@dataclass
class SimPending:
    ticket: int
    is_buy: bool          # buy_stop vs sell_stop
    lot: float
    price: float
    tp: float | None = None
    sl: float | None = None


@dataclass
class SimEvent:
    """One server-side action, emitted by SimBroker.on_tick() in the order
    it 'happened'. kind: pending_filled | position_closed."""
    kind: str
    ticket: int
    price: float
    lot: float
    is_buy: bool
    reason: str = ""          # position_closed: "tp" | "sl"
    # pending_filled: the pending's bracket carried onto the new position
    tp: float | None = None
    sl: float | None = None


class SimBroker:
    """Perfect broker + the tester's terminal model for parity tests.

    Execution semantics deliberately mirror the engine's own simulation
    (tick_core._process_pending_fills / _process_fuse_closes / TP close):
    stops fill at the WORSE of rung price vs tick price; TP/SL close at the
    crossing tick's market price (never clamped to the level) - so a
    LiveTickGridEngine wired to SimBroker + the sim reconciler must be
    bit-identical to a plain TickGridEngine on the same tape."""

    def __init__(self) -> None:
        self._next_ticket = 1
        self.positions: dict[int, SimPosition] = {}
        self.pendings: dict[int, SimPending] = {}
        self.events: list[SimEvent] = []

    def _ticket(self) -> int:
        t = self._next_ticket
        self._next_ticket += 1
        return t

    # -- BrokerPort surface --

    def market_open(self, is_buy, lot, price_hint, time) -> OpenResult:
        t = self._ticket()
        self.positions[t] = SimPosition(t, is_buy, lot, price_hint)
        return Fill(ticket=t, price=price_hint, lot=lot)

    def close_position(self, ticket, lot, price_hint, time) -> CloseResult:
        pos = self.positions.pop(ticket, None)
        if pos is None:
            return Refusal.of(10036, f"position #{ticket} already closed")
        return Fill(ticket=ticket, price=price_hint, lot=pos.lot)

    def place_stop(self, is_buy, price, lot, tp, sl, time) -> PlaceResult:
        t = self._ticket()
        self.pendings[t] = SimPending(t, is_buy, lot, price, tp, sl)
        return Placed(ticket=t)

    def modify_pending(self, ticket, *, price=None, tp=None, sl=None) -> ModifyResult:
        p = self.pendings.get(ticket)
        if p is None:
            # the rung is gone (typically: it just filled) - a state race,
            # not a malformed request: ORDER_CHANGED -> RECALC
            return Refusal.of(10023, f"pending #{ticket} not found")
        if price is not None:
            p.price = price
        # None = leave unchanged, 0.0 = clear (the MT5 convention)
        if tp is not None:
            p.tp = tp or None
        if sl is not None:
            p.sl = sl or None
        return Done()

    def delete_pending(self, ticket) -> ModifyResult:
        if self.pendings.pop(ticket, None) is None:
            return Refusal.of(10023, f"pending #{ticket} not found")
        return Done()

    def modify_position_tp(self, ticket, tp) -> ModifyResult:
        pos = self.positions.get(ticket)
        if pos is None:
            return Refusal.of(10036, f"position #{ticket} already closed")
        pos.tp = tp
        return Done()

    # -- server-side terminal model (drives the parity test's injections) --

    def on_tick(self, bid: float, ask: float) -> list[SimEvent]:
        """The terminal acts first (same ordering as _pending_mode_step):
        stop orders execute against the OPEN side, position TP/SL against
        the CLOSE side. Returns the events of this tick, deepest-first for
        stops (matching _process_pending_fills' fill order)."""
        out: list[SimEvent] = []

        # stop fills: buy_stop triggers when ask >= price, sell_stop when bid <= price.
        # Fill order matches _process_pending_fills (rungs pop shallowest-lvl-last,
        # i.e. nearest-to-market first): buy stops ascend price, sell stops descend.
        # Partitioned per side - a shared SimBroker holds both engines' rungs.
        due_buy = sorted((p for p in self.pendings.values() if p.is_buy and ask >= p.price),
                         key=lambda p: p.price)
        due_sell = sorted((p for p in self.pendings.values() if not p.is_buy and bid <= p.price),
                          key=lambda p: p.price, reverse=True)
        for p in due_buy + due_sell:
            del self.pendings[p.ticket]
            fill_price = max(p.price, ask) if p.is_buy else min(p.price, bid)
            # MT5 semantics: the position born from a pending keeps the
            # order's ticket as its position id - the reconciler relies on
            # this to know WHICH rung filled
            self.positions[p.ticket] = SimPosition(p.ticket, p.is_buy, p.lot,
                                                   fill_price, tp=p.tp, sl=p.sl)
            out.append(SimEvent("pending_filled", ticket=p.ticket, price=fill_price,
                                lot=p.lot, is_buy=p.is_buy, tp=p.tp, sl=p.sl))

        # position TP/SL: close side is bid for a buy, ask for a sell.
        # Executes at the EXACT bracket price - the tester's semantics for
        # position-level TP/SL (tick_core._process_fuse_closes closes at
        # o.fuse_tp/o.fuse_sl, never at the crossing tick's market price).
        for pos in list(self.positions.values()):
            close_side = bid if pos.is_buy else ask
            hit_tp = pos.tp is not None and (close_side >= pos.tp if pos.is_buy else close_side <= pos.tp)
            hit_sl = pos.sl is not None and (close_side <= pos.sl if pos.is_buy else close_side >= pos.sl)
            if not (hit_tp or hit_sl):
                continue
            del self.positions[pos.ticket]
            out.append(SimEvent("position_closed", ticket=pos.ticket,
                                price=pos.tp if hit_tp else pos.sl,
                                lot=pos.lot, is_buy=pos.is_buy,
                                reason="tp" if hit_tp else "sl"))

        self.events.extend(out)
        return out


# --- golden-replay pair -----------------------------------------------------

def _result_to_record(res) -> dict:
    if isinstance(res, Fill):
        return {"kind": "fill", "ticket": res.ticket, "price": res.price, "lot": res.lot}
    if isinstance(res, Placed):
        return {"kind": "placed", "ticket": res.ticket}
    if isinstance(res, Done):
        return {"kind": "done"}
    if isinstance(res, Refusal):
        return {"kind": "refusal", "retcode": res.retcode, "note": res.note}
    raise TypeError(f"unknown port result {res!r}")


def _record_to_result(rec: dict):
    kind = rec["kind"]
    if kind == "fill":
        return Fill(ticket=rec["ticket"], price=rec["price"], lot=rec["lot"])
    if kind == "placed":
        return Placed(ticket=rec["ticket"])
    if kind == "done":
        return Done()
    if kind == "refusal":
        return Refusal.of(rec["retcode"], rec.get("note", ""))
    raise ValueError(f"unknown journal record kind {kind!r}")


# Freeze tag meaning "a record of an EXECUTED broker call could not be written"
# (row 23 / probe P6, 29.09): the driver turns it into FATAL after the step,
# so the call's result still reaches the engine (the fill is real).
JOURNAL_FATAL_TAG = "journal_fatal"


@dataclass
class JournalingPort:
    """Wraps any BrokerPort, recording every call and its result as
    JSON-able dicts - the raw material of golden replay (§7).

    `sink` (T-112, 2026-08-19) is what makes the journal survive the
    process. Until then it lived only in this list, so a LIVE session
    recorded nothing that outlasted it - and §7 calls golden replay the live
    branch's determinism gate. A gate whose recording dies with the run is
    not a gate. The sink is called with each record as it is appended;
    JournalWriter (below) is the disk one.

    The sink is called AFTER the broker call returns, deliberately: a record
    written before the outcome is known would describe an intent, and the WAL
    already does that. The journal's job is what ACTUALLY happened.
    """
    inner: BrokerPort
    journal: list[dict] = field(default_factory=list)
    sink: object = None          # callable(dict) -> None, optional

    def _call(self, method: str, args: dict):
        res = getattr(self.inner, method)(**args)
        rec = {"method": method,
               "args": {k: v for k, v in args.items() if k != "time"},
               "result": _result_to_record(res)}
        self.journal.append(rec)
        if self.sink is not None:
            try:
                self.sink(rec)
            except Exception as e:
                # The broker call already happened: raising here would drop a
                # real fill from the engine (P6). Freeze new exposure now and
                # let the driver go FATAL once the engine has booked it.
                freeze = getattr(self.inner, "freeze", None)
                if freeze is None:
                    raise
                freeze(JOURNAL_FATAL_TAG,
                       f"journal write failed after {method}: {e!r}")
        return res

    # ЧТО ДРАЙВЕР БЕРЁТ У БРОКЕРА ПОМИМО ОРДЕРНЫХ ВЫЗОВОВ (T-117, 20.08.2026).
    #
    # T-112 обернул MT5Broker в этот порт на БОЕВОМ пути, но обёртка знает
    # только шесть ордерных методов, а LiveDriver трогает у брокера ещё девять
    # членов: frozen_reasons (шесть мест, включая политику заморозки и пульс),
    # wal, snapshot, freeze, unfreeze, stats, account, history_since и
    # приватный _resolve_in_flight. Значит боевой запуск падал с AttributeError
    # - что и случилось на первом же сухом предполёте 20.08.
    # Почему это не поймали: журнал доказывали на сессиях SimBroker, где полный
    # LiveDriver не участвует, и T-112 сам записал остаток «ворота ни разу не
    # прошли на РЕАЛЬНОЙ живой сессии».
    #
    # СПИСОК ЯВНЫЙ, А НЕ __getattr__ НАСКВОЗЬ, и это существенно. Сквозная
    # делегация пропустила бы БУДУЩИЙ вызов брокера мимо журнала - молча, и
    # голден-реплей §7 разъехался бы ровно там, где его считают доказанным.
    # Поэтому состояние пробрасывается поимённо, а всё незнакомое ОТКАЗЫВАЕТ и
    # называет выбор: журналировать вызов или внести состояние в список.
    _PASSTHROUGH = frozenset((
        "frozen_reasons", "frozen", "freeze", "unfreeze",   # политика заморозки
        "wal", "snapshot", "stats",                          # состояние и учёт
        "account", "history_since", "_resolve_in_flight",    # факты сервера
        "symbol", "magic", "digits",                         # спецификация
        "unknown_outcomes",                                  # P10: счётчик неизвестных исходов
    ))

    def __getattr__(self, name: str):
        # `inner` отдельно: во время распаковки/до присвоения обычный поиск по
        # нему падает, и без этой ветки __getattr__ ушёл бы в рекурсию.
        if name == "inner":
            raise AttributeError(name)
        if name in self._PASSTHROUGH:
            return getattr(self.inner, name)
        raise AttributeError(
            f"JournalingPort не пробрасывает {name!r}. Если это ВЫЗОВ брокера - "
            f"его нельзя пускать мимо журнала, оберни его как market_open; если "
            f"это состояние - внеси имя в _PASSTHROUGH.")

    def market_open(self, is_buy, lot, price_hint, time):
        return self._call("market_open", dict(is_buy=is_buy, lot=lot, price_hint=price_hint, time=time))

    def close_position(self, ticket, lot, price_hint, time):
        return self._call("close_position", dict(ticket=ticket, lot=lot, price_hint=price_hint, time=time))

    def place_stop(self, is_buy, price, lot, tp, sl, time):
        return self._call("place_stop", dict(is_buy=is_buy, price=price, lot=lot, tp=tp, sl=sl, time=time))

    def modify_pending(self, ticket, *, price=None, tp=None, sl=None):
        return self._call("modify_pending", dict(ticket=ticket, price=price, tp=tp, sl=sl))

    def delete_pending(self, ticket):
        return self._call("delete_pending", dict(ticket=ticket))

    def modify_position_tp(self, ticket, tp):
        return self._call("modify_position_tp", dict(ticket=ticket, tp=tp))


class JournalWriter:
    """Пишет записи журнала в jsonl по одной, сразу (T-112).

    Дозаписью, потому что журнал обязан пережить обрыв: ровно так же, как
    лента-самописец, и с тем же ограничением - при обрыве ХОСТА теряется то,
    что осталось в кэше ОС (см. python_bridge/live/tape.py и T-113). Разница
    в том, что журнал переживает падение ПРОЦЕССА, а до 19.08.2026 не
    переживал и его.

    Инъекции (факты, которые приносит сверка: заливы отложенных, закрытия со
    стороны брокера) пишутся сюда ЖЕ, через record_injection: без них
    воспроизведение разъедется на первом же заливе, потому что ReplayBroker
    отдаёт назад только результаты вызовов брокера, а не события рынка.
    """

    def __init__(self, path: str) -> None:
        self.path = path

    def __call__(self, rec: dict) -> None:
        self._append(rec)

    def record_injection(self, kind: str, **fields) -> None:
        self._append({"method": f"inject_{kind}", "args": _jsonable(fields),
                      "result": None})

    def _append(self, rec: dict) -> None:
        import json
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False, default=str) + chr(10))


def load_journal(path: str) -> list[dict]:
    """jsonl -> список записей для ReplayBroker/воспроизведения."""
    import json
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out


def split_journal(journal: list[dict]) -> tuple[list[dict], list[dict]]:
    """-> (вызовы брокера, инъекции). ReplayBroker ест только первые."""
    calls = [r for r in journal if not r["method"].startswith("inject_")]
    inj = [r for r in journal if r["method"].startswith("inject_")]
    return calls, inj


def _jsonable(d: dict) -> dict:
    out = {}
    for k, v in d.items():
        try:
            import json
            json.dumps(v)
            out[k] = v
        except (TypeError, ValueError):
            out[k] = str(v)
    return out


class ReplayError(AssertionError):
    """The live decision stream diverged from the recorded session."""


class ReplayBroker:
    """Plays a JournalingPort journal back. Every call must arrive in the
    recorded order with the recorded method name - a mismatch means the
    decision stream diverged (nondeterminism in the live layer), which is
    exactly what golden replay exists to catch."""

    def __init__(self, journal: list[dict]) -> None:
        self._journal = journal
        self._cursor = 0

    def _next(self, method: str):
        if self._cursor >= len(self._journal):
            raise ReplayError(f"journal exhausted, but the engine called {method}")
        rec = self._journal[self._cursor]
        if rec["method"] != method:
            raise ReplayError(
                f"decision divergence at journal step {self._cursor}: "
                f"recorded {rec['method']}, engine called {method}")
        self._cursor += 1
        return _record_to_result(rec["result"])

    def assert_exhausted(self) -> None:
        if self._cursor != len(self._journal):
            raise ReplayError(
                f"replay ended with {len(self._journal) - self._cursor} journal steps unconsumed")

    def market_open(self, is_buy, lot, price_hint, time):
        return self._next("market_open")

    def close_position(self, ticket, lot, price_hint, time):
        return self._next("close_position")

    def place_stop(self, is_buy, price, lot, tp, sl, time):
        return self._next("place_stop")

    def modify_pending(self, ticket, *, price=None, tp=None, sl=None):
        return self._next("modify_pending")

    def delete_pending(self, ticket):
        return self._next("delete_pending")

    def modify_position_tp(self, ticket, tp):
        return self._next("modify_position_tp")
