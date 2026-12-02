"""MT5Broker - the REAL BrokerPort (contract §3, §9.6): wraps the python
MetaTrader5 bridge, owns the WAL (§G) and the whole retcode policy loop
(R1 retries, §B/§C classification), so the engine only ever sees
Fill/Placed/Done/Refusal.

Layering (who owns which verdict):

- OK/PARTIAL: handled here - actual price/volume/ticket returned.
- RETRY: handled here - R1 budget, backoff, tick refresh per resend;
  budget exhausted escalates the Refusal to FREEZE reaction.
- TIMEOUT-class (10012 retcode, -10005 bridge): §G guard handled here -
  history+book resolution BEFORE any resend; ambiguous -> FREEZE Refusal.
- WAIT/RECALC/FREEZE: returned as Refusal - the ENGINE just doesn't
  mutate (its own per-tick logic re-decides), the DRIVER applies policy
  (suspend/reconcile/freeze) from engine.port_failures.
- FATAL: raises LiveFatal out of the tick loop (contract §2a) - after the
  WAL result is durably written.

Freeze gate (policy F1): freeze() blocks NEW-EXPOSURE calls only
(market_open, place_stop, pending price moves); closes, deletes and
TP-modifies stay allowed - refusals carry Reaction.FREEZE so the engine
treats them as ordinary gate denials.

The `mt5` module is injected (production: the MetaTrader5 package; tests:
a stub) and this process must be the ONLY MT5 IPC client on the box
(matrix §C -10004 lesson, 41e1e25). No MetaTrader5 import here."""

from __future__ import annotations

import time as _time
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from .broker_port import JOURNAL_FATAL_TAG, Done, Fill, Placed, Reaction, Refusal
from .reconcile import BrokerBookUnreadable, BrokerSnapshot, snapshot_broker_state
from .retcode_policy import (
    BRIDGE_UNKNOWN_OUTCOME_CODES, Reaction, RetryBudget, UNKNOWN_OUTCOME_CODES,
    classify)
from .wal import ClientIdSource, Resolution, WalWriteError, WriteAheadLog, resolve_intent

# MT5 request enums, defined locally (the injected module may be a stub)
ACTION_DEAL = 1
ACTION_PENDING = 5
ACTION_SLTP = 6
ACTION_MODIFY = 7
ACTION_REMOVE = 8
ORDER_TYPE_BUY = 0
ORDER_TYPE_SELL = 1
ORDER_TYPE_BUY_STOP = 4
ORDER_TYPE_SELL_STOP = 5
ORDER_TIME_GTC = 0
FILLING_FOK = 0
FILLING_IOC = 1
FILLING_RETURN = 2
POSITION_TYPE_BUY = 0
# symbol_info().filling_mode bitmask
SYMBOL_FILLING_FOK = 1
SYMBOL_FILLING_IOC = 2

_FREEZE_RETCODE = 0        # synthetic retcode for locally-refused (frozen) calls
_PARTIAL = 10010
_TIMEOUT = 10012
_NO_MONEY = 10019
# review rows 7/8 (29.09.2026): rung-level refusals that the engine answers by
# re-sending the SAME rung every tick (10016 on a pending placement, 10029 on a
# rung price move); bounded per rung, then FREEZE (matrix "persistent -> FREEZE")
_RUNG_STORM_CODES = {10016, 10029}
NO_MONEY_SUPPRESSED = "suppressed after 10019"   # note prefix of the local refusal

# --- T-620 / T-571 (31.10.2026): unknown-outcome HOLD and the open-send cap ---
# retcode 10031 (CONNECTION) and bridge -10000 (INTERNAL_FAIL) on a NEW-EXPOSURE send may have been
# EXECUTED at the broker (live 30-31.10: positions carrying our comment appeared while the WAL said
# 'refused'; the engine re-sent the same level every tick). The level goes on HOLD instead of a resend.
HOLD_CODES = frozenset({10031, -10000})
HOLD_OPS = frozenset({"market_open", "place_stop"})
HOLD_SUPPRESSED = "held after unknown outcome"      # note prefix of the local refusal (driver skips it)
RATE_CAP_SUPPRESSED = "open-send cap"               # note prefix of the local cap refusal (driver skips it)
HOLD_BACKOFF_START_SEC = 5.0     # first re-check of a hold; doubles on every stale/ambiguous check
HOLD_BACKOFF_MAX_SEC = 60.0      # ceiling of the doubling
HOLD_SETTLE_SEC = 3.0            # the link must look fresh this long before the book is trusted
HOLD_CONFIRM_ROUNDS = 3          # 'not executed' must be seen on this many consecutive fresh checks ...
HOLD_CONFIRM_SPACING_SEC = 10.0  # ... each at least this long after the previous one (review D2: cheaper to delay than to duplicate)
HOLD_MIN_TOTAL_SEC = 60.0        # a hold is never released as 'not executed' sooner than this after the failure
RELEASED_WATCH_SEC = 600.0       # after such a release a late position with that cid is adopted by proof + one alert
HOLD_ALERT_AFTER_SEC = 300.0     # one loud alert when a hold is still unresolved after this long
OPEN_SEND_CAP = 6                # max FAILED/UNKNOWN real order_send attempts per window for opening ops (per bot);
                                 # landed fills do not count (a falling market opens 7+ levels in one batch)
OPEN_SEND_WINDOW_SEC = 60.0      # the window of that cap


@dataclass
class _Hold:
    """One level (op, side) whose last opening send ended 10031/-10000: the outcome at the broker is UNKNOWN."""
    key: tuple
    intent: dict
    cid: str
    retcode: int
    created: float
    tick_floor_msc: int
    next_check: float
    backoff: float = HOLD_BACKOFF_START_SEC
    fresh_since: float | None = None
    not_exec_rounds: int = 0
    last_confirm: float = -1e18
    long_alerted: bool = False


def _tick_msc(tick) -> int:
    if tick is None:
        return 0
    msc = getattr(tick, "time_msc", None)
    if msc:
        return int(msc)
    return int(getattr(tick, "time", 0) or 0) * 1000


class LiveFatal(RuntimeError):
    """Matrix-FATAL condition: stop all trading actions, loud alert, human
    restart required. Raised out of the tick loop; the driver catches it."""

    def __init__(self, op: str, retcode: int, note: str = ""):
        super().__init__(f"FATAL on {op}: retcode {retcode} {note}".rstrip())
        self.op = op
        self.retcode = retcode
        self.note = note


@dataclass(frozen=True)
class AccountView:
    """Broker-authoritative funds (contract §4) - never recomputed."""
    login: int
    balance: float
    equity: float
    margin: float
    margin_free: float
    margin_level: float
    currency: str
    leverage: int


class MT5Broker:
    """BrokerPort over the python bridge. Synchronous; one instance per
    (symbol, magic); the WAL instance is owned here for the lifetime of
    the session."""

    def __init__(self, mt5, wal: WriteAheadLog, *, symbol: str, magic: int,
                 deviation_points: int = 20,
                 market_filling: int | None = None,
                 pending_filling: int = FILLING_RETURN,
                 history_slack_sec: float = 5 * 3600.0,
                 resolve_price_tol: float = 0.0050,
                 # T-175: RELATIVE ceiling on |live price - engine hint|.
                 # 27.08 the engine traded a stale tape and asked to open at
                 # 1.4034 while the market stood at 1.616 - a 15 percent gap.
                 # Nothing compared the two: market_open builds from the live
                 # tick and the hint went to the WAL as decoration only, so
                 # 250 fills went through on a book the engine had wrong.
                 # Relative, not absolute, because an absolute tolerance is
                 # meaningless across a 5-digit cross and a 3-digit JPY pair.
                 # 0.5 percent is far above real slippage and far below any
                 # divergence worth trading through.
                 hint_max_frac: float = 0.005,
                 comment_prefix: str = "nv:",
                 # 29.09 review, probe P4: an unknown-outcome resolution that
                 # finds nothing is re-asked this many times, resolve_delay_sec
                 # apart, before 'not_executed' may license a resend - the
                 # trade server's history can lag the book. The real lag is
                 # UNVERIFIED; the bound keeps the send path's worst case at
                 # (attempts - 1) x delay = 1.5s, paid only on unknown outcomes.
                 resolve_attempts: int = 4,
                 resolve_delay_sec: float = 0.5,
                 # consecutive refusals of ONE rung (10016 / 10029) before the bot freezes (row 7/8). The cloud run chose 5 and
                 # flagged it itself: at tick rate that is five seconds, and a rung hovering at the stops level can be refused
                 # that often on a healthy server. The dispatcher raised it to 30 (a bounded storm, still an order of magnitude
                 # below P8's 200); an operator decision at deployment, it is a constructor argument.
                 rung_refusal_limit: int = 30,
                 sleep=_time.sleep, clock=_time.time, monotonic=_time.monotonic):
        self.mt5 = mt5
        self.wal = wal
        self.symbol = symbol
        self.magic = magic
        self.deviation = deviation_points
        self.pending_filling = pending_filling
        self.history_slack = history_slack_sec
        self.price_tol = resolve_price_tol
        self.hint_max_frac = float(hint_max_frac)
        self.comment_prefix = comment_prefix
        self.resolve_attempts = max(1, int(resolve_attempts))
        self.resolve_delay = float(resolve_delay_sec)
        # P10: bumped on every in-session unknown-outcome resolution; the
        # driver halts the tick batch when it moves (no second decision
        # inside the batch before a reconciliation pass)
        self.unknown_outcomes = 0
        self._sleep = sleep
        self._clock = clock
        self._monotonic = monotonic
        self._cids = ClientIdSource(clock)

        sym = mt5.symbol_info(symbol)
        if sym is None:
            raise LiveFatal("init", -4, f"symbol_info({symbol!r}) unavailable")
        self.digits = int(getattr(sym, "digits", 5))
        if market_filling is None:
            mask = int(getattr(sym, "filling_mode", 0) or 0)
            market_filling = (FILLING_FOK if mask & SYMBOL_FILLING_FOK
                              else FILLING_IOC if mask & SYMBOL_FILLING_IOC
                              else FILLING_RETURN)
        self.market_filling = market_filling

        self.frozen_reasons: dict[str, str] = {}   # tag -> message
        self._rate_interval = 0.0                  # grows on 10024, never shrinks (matrix)
        self._last_send: float | None = None
        self.stats: dict[str, int] = {}
        # P3 (29.09.2026): after a 10019 every new-exposure call is refused
        # LOCALLY (no order_send, no WAL) until account() reads a margin_free
        # different from the one seen at the refusal - the driver's margin gate
        # reads the view once per batch, so without this latch the same level
        # was re-sent every tick (60 ticks -> 120 sends, 240 WAL lines).
        self.no_money_latched = False
        self._no_money_free: float | None = None
        # P8/row 8: consecutive storm-code refusals per rung key
        self.rung_refusal_limit = int(rung_refusal_limit)
        self._rung_refusals: dict[tuple, int] = {}
        # T-620: unknown-outcome holds (key (op, is_buy)), the open-send window, and the events the driver drains
        self._holds: dict[tuple, _Hold] = {}
        self._open_sends: deque = deque()
        self._cap_alerted: float | None = None
        self._released: dict[str, float] = {}      # cid -> monotonic expiry of the late-landing watch (D2)
        self.hold_events: list[tuple[str, str]] = []

    # ------------------------------------------------------------ freeze ---

    @property
    def frozen(self) -> bool:
        return bool(self.frozen_reasons)

    def freeze(self, tag: str, message: str) -> None:
        self.frozen_reasons[tag] = message

    def unfreeze(self, tag: str | None = None) -> None:
        if tag is None:
            self.frozen_reasons.clear()
        else:
            self.frozen_reasons.pop(tag, None)

    def _frozen_refusal(self, op: str) -> Refusal:
        self._count("frozen_refusals")
        return Refusal(retcode=_FREEZE_RETCODE, reaction=Reaction.FREEZE,
                       note=f"{op} blocked: frozen ({'; '.join(self.frozen_reasons)})")

    # ----------------------------------------------------------- helpers ---

    def _count(self, key: str) -> None:
        self.stats[key] = self.stats.get(key, 0) + 1

    def _round(self, price: float | None) -> float | None:
        return None if price is None else round(float(price), self.digits)

    def _tick(self):
        """Fresh tick or None (IPC hiccup - callers map to WAIT)."""
        return self.mt5.symbol_info_tick(self.symbol)

    def _comment(self, cid: str) -> str:
        return self.comment_prefix + cid

    def _rate_limit(self) -> None:
        if self._rate_interval <= 0.0 or self._last_send is None:
            return
        elapsed = self._monotonic() - self._last_send
        if elapsed < self._rate_interval:
            self._sleep(self._rate_interval - elapsed)

    # ------------------------------------------------------ §G resolution ---

    def _history_window(self, ts: float):
        frm = datetime.fromtimestamp(ts, timezone.utc) - timedelta(seconds=self.history_slack)
        to = datetime.fromtimestamp(self._clock(), timezone.utc) + timedelta(seconds=self.history_slack)
        orders = self.mt5.history_orders_get(frm, to)
        deals = self.mt5.history_deals_get(frm, to)
        # T-507 (1): None is an IPC error, not "no history" - the same rule
        # as the book (P13); callers resolve it as ambiguous
        if orders is None or deals is None:
            raise BrokerBookUnreadable(
                f"history unreadable ({self.symbol}): history_"
                f"{'orders' if orders is None else 'deals'}_get -> None (IPC error)")
        return orders, deals

    def _resolve_in_flight(self, intent: dict) -> Resolution:
        poss = self.mt5.positions_get(symbol=self.symbol)
        ords = self.mt5.orders_get(symbol=self.symbol)
        try:
            if poss is None or ords is None:
                raise BrokerBookUnreadable("book unreadable during startup "
                                           "resolution (IPC down)")
            orders, deals = self._history_window(intent["ts"])
        except BrokerBookUnreadable as e:
            return Resolution(intent["cid"], intent["op"], "ambiguous", note=str(e))
        return resolve_intent(
            intent,
            history_orders=orders, history_deals=deals,
            live_positions=poss,
            live_orders=ords,
            magic=self.magic, symbol=self.symbol,
            window_sec=self.history_slack, price_tol=self.price_tol,
            comment_prefix=self.comment_prefix)

    def _resolve_unknown_outcome(self, intent: dict) -> Resolution:
        """In-session §G resolution after a TIMEOUT-class reply. Unlike the
        startup scan (_resolve_in_flight) it (1) treats an unreadable book
        (positions_get/orders_get -> None: the IPC link is still down) as
        'ambiguous', never as an empty book, and (2) re-asks a bounded
        number of times before 'not_executed' may license a resend."""
        self.unknown_outcomes += 1
        r = None
        for attempt in range(self.resolve_attempts):
            if attempt:
                self._sleep(self.resolve_delay)
            poss = self.mt5.positions_get(symbol=self.symbol)
            ords = self.mt5.orders_get(symbol=self.symbol)
            if poss is None or ords is None:
                r = Resolution(intent["cid"], intent["op"], "ambiguous",
                               note="book unreadable during resolution (IPC down)")
                continue
            try:
                orders, deals = self._history_window(intent["ts"])
            except BrokerBookUnreadable as e:
                r = Resolution(intent["cid"], intent["op"], "ambiguous", note=str(e))
                continue
            r = resolve_intent(
                intent, history_orders=orders, history_deals=deals,
                live_positions=poss, live_orders=ords,
                magic=self.magic, symbol=self.symbol,
                window_sec=self.history_slack, price_tol=self.price_tol,
                comment_prefix=self.comment_prefix)
            if r.outcome != "not_executed":
                return r
        return r

    # ------------------------------------------------ T-620 unknown-outcome hold ---

    def _start_hold(self, op: str, intent: dict, retcode: int) -> None:
        """A 10031 / -10000 on an opening send: the order may have executed. No resend until service_holds()
        has resolved it against a fresh view. unknown_outcomes moves so the driver halts the tick batch."""
        key = (op, bool(intent.get("is_buy")))
        now = self._monotonic()
        # D3: the hold is registered FIRST; the tick read that sets its floor can raise and must not lose it.
        # floor 0 = unknown: _link_fresh then records the first tick it sees and demands a NEWER one.
        h = _Hold(key=key, intent=dict(intent), cid=intent["cid"], retcode=int(retcode), created=now,
                  tick_floor_msc=0, next_check=now + HOLD_BACKOFF_START_SEC)
        self._holds[key] = h
        try:
            h.tick_floor_msc = _tick_msc(self._tick())
        except Exception:
            pass
        self.unknown_outcomes += 1
        self._count("holds_started")
        self.hold_events.append((
            "warn", f"HOLD {op} {'buy' if key[1] else 'sell'}: retcode {retcode} - outcome UNKNOWN (cid "
                    f"{intent['cid']}); no resend until resolved on a fresh link"))

    def held(self, op: str, is_buy: bool) -> bool:
        return (op, bool(is_buy)) in self._holds

    def _link_fresh(self, h: _Hold) -> bool:
        """The view may be trusted only when the terminal says it is connected AND a tick NEWER than the
        one read at the failure has arrived (a stale cache cannot produce a newer tick). UNVERIFIED: what
        positions_get returns during a real 10031 outage - hence also the settle time and the repeat rounds."""
        try:
            ti = self.mt5.terminal_info()
            if ti is None or not getattr(ti, "connected", False):
                return False
            msc = _tick_msc(self._tick())
            if h.tick_floor_msc == 0:
                # the tick at the failure was None / unreadable: any cached tick could be older than the outage.
                # Take the first tick seen now as the floor and demand one that arrives AFTER it.
                h.tick_floor_msc = msc
                return False
            return msc > h.tick_floor_msc
        except Exception:
            return False

    def _hold_backoff(self, h: _Hold, now: float) -> None:
        h.fresh_since = None
        h.not_exec_rounds = 0
        h.next_check = now + h.backoff
        h.backoff = min(h.backoff * 2.0, HOLD_BACKOFF_MAX_SEC)
        if not h.long_alerted and now - h.created >= HOLD_ALERT_AFTER_SEC:
            h.long_alerted = True
            self.hold_events.append((
                "alarm", f"HOLD {h.key[0]} {'buy' if h.key[1] else 'sell'} (cid {h.cid}) unresolved for "
                         f"{(now - h.created) / 60.0:.0f} min: the link/book is not trustworthy, the level stays held "
                         f"(no resend, no freeze) - operator look"))

    def service_holds(self) -> list[dict]:
        """Resolve due holds. Called by the DRIVER once per loop before the reconciler poll (never from the
        engine's send path: a Fill returned there after the reconciler had adopted the ticket would book it
        twice). Returns [{'outcome': 'executed'|'not_executed', 'op', 'is_buy', 'cid', 'ticket', ...}]."""
        out: list[dict] = []
        now = self._monotonic()
        for key, h in list(self._holds.items()):
            if now < h.next_check:
                continue
            if not self._link_fresh(h):
                self._hold_backoff(h, now)
                continue
            if h.fresh_since is None:
                h.fresh_since = now
                h.next_check = now + HOLD_SETTLE_SEC
                continue
            saved = self.unknown_outcomes
            r = self._resolve_unknown_outcome(h.intent)
            self.unknown_outcomes = saved       # a service check must not halt the next batch by itself
            if r.outcome == "executed":
                self.wal.result(h.cid, "resolved_executed", retcode=h.retcode, ticket=r.ticket,
                                price=r.price, lot=r.lot, note="hold resolution")
                del self._holds[key]
                self._count("holds_executed")
                out.append({"outcome": "executed", "op": key[0], "is_buy": key[1], "cid": h.cid,
                            "ticket": int(r.ticket), "price": r.price, "lot": r.lot})
            elif r.outcome == "not_executed":
                if now - h.last_confirm >= HOLD_CONFIRM_SPACING_SEC:
                    h.not_exec_rounds += 1
                    h.last_confirm = now
                if (h.not_exec_rounds >= HOLD_CONFIRM_ROUNDS
                        and now - h.created >= HOLD_MIN_TOTAL_SEC):
                    self.wal.result(h.cid, "resolved_not_executed",
                                    note=f"hold resolution: not executed on {h.not_exec_rounds} fresh checks, "
                                         f"{now - h.created:.0f}s after the failure")
                    del self._holds[key]
                    self._released[h.cid] = now + RELEASED_WATCH_SEC     # D2 safety net: late landing watch
                    self._count("holds_not_executed")
                    out.append({"outcome": "not_executed", "op": key[0], "is_buy": key[1], "cid": h.cid})
                else:
                    h.next_check = now + HOLD_CONFIRM_SPACING_SEC
            else:
                self._hold_backoff(h, now)
        return out

    def released_recently(self, cid: str) -> bool:
        """True while the late-landing watch of a hold released as 'not executed' is open (D2 safety net)."""
        exp = self._released.get(cid)
        if exp is None:
            return False
        if self._monotonic() > exp:
            del self._released[cid]
            return False
        return True

    def restore_holds(self, records: list[dict]) -> int:
        """D9: re-open the holds a previous process left open. A hold is journaled as a 'refused' result whose note
        starts 'unknown outcome (held)'; it is closed by a later resolved_* result. Called by the driver at startup;
        the floor is unknown (0) and the minimum total hold starts afresh, so nothing is re-sent for >= 60 s."""
        res: dict[str, list[dict]] = {}
        for r in records:
            if r.get("t") == "result":
                res.setdefault(r.get("cid"), []).append(r)
        n = 0
        for r in records:
            if (r.get("t") != "intent" or r.get("op") not in HOLD_OPS or r.get("symbol") != self.symbol
                    or r.get("magic") != self.magic):
                continue
            rs = res.get(r["cid"], [])
            held = any(x.get("retcode") in HOLD_CODES and str(x.get("note", "")).startswith("unknown outcome (held)")
                       for x in rs)
            closed = any(x.get("status") in ("resolved_executed", "resolved_not_executed") for x in rs)
            key = (r["op"], bool(r.get("is_buy")))
            if held and not closed and key not in self._holds:
                now = self._monotonic()
                self._holds[key] = _Hold(key=key, intent=dict(r), cid=r["cid"], retcode=int(rs[-1].get("retcode") or 10031),
                                         created=now, tick_floor_msc=0, next_check=now + HOLD_BACKOFF_START_SEC)
                self.hold_events.append(("warn", f"HOLD restored from the WAL after a restart: {r['op']} cid {r['cid']}"))
                n += 1
        return n

    def drain_events(self) -> list[tuple[str, str]]:
        ev, self.hold_events = self.hold_events, []
        return ev

    def _open_cap_hit(self) -> bool:
        now = self._monotonic()
        while self._open_sends and now - self._open_sends[0] >= OPEN_SEND_WINDOW_SEC:
            self._open_sends.popleft()
        return len(self._open_sends) >= OPEN_SEND_CAP

    def _resolution_to_result(self, op: str, res: Resolution):
        if op == "place_stop":
            return Placed(ticket=int(res.ticket))
        return Fill(ticket=int(res.ticket), price=float(res.price), lot=float(res.lot))

    # ------------------------------------------------------- send machinery ---

    def _latch_no_money(self) -> None:
        acc = self.mt5.account_info()
        self.no_money_latched = True
        self._no_money_free = (None if acc is None
                               else float(getattr(acc, "margin_free", 0.0) or 0.0))

    def _rung_key(self, op: str, intent_fields: dict):
        if op == "place_stop":
            return (op, intent_fields["is_buy"], intent_fields["price"],
                    intent_fields["lot"])
        if op == "modify_pending" and intent_fields.get("price") is not None:
            return (op, intent_fields["ticket"])
        return None

    def _execute(self, op: str, build_request, intent_fields: dict, *,
                 new_exposure: bool, success):
        """The one send loop: WAL intent -> [rate limit -> fresh request ->
        order_send -> classify]* -> WAL result. `build_request()` returns a
        fresh request dict (re-reads the tick) or a Refusal for pre-send
        state failures. `success(result)` maps an OK result object."""
        if new_exposure and self.frozen:
            return self._frozen_refusal(op)
        if new_exposure and self.no_money_latched:
            self._count("no_money_suppressed")
            return Refusal(retcode=_FREEZE_RETCODE, reaction=Reaction.RECALC,
                           note=f"{NO_MONEY_SUPPRESSED}: {op} not sent until "
                                f"the margin view changes")
        gated = new_exposure and op in HOLD_OPS
        if gated:
            h = self._holds.get((op, bool(intent_fields.get("is_buy"))))
            if h is not None:
                self._count("hold_suppressed")
                return Refusal(retcode=h.retcode, reaction=Reaction.WAIT,
                               note=f"{HOLD_SUPPRESSED}: {op} not sent until cid {h.cid} is resolved")
            if self._open_cap_hit():
                self._count("open_cap_suppressed")
                now = self._monotonic()
                if self._cap_alerted is None or now - self._cap_alerted >= OPEN_SEND_WINDOW_SEC:
                    self._cap_alerted = now
                    self.hold_events.append((
                        "warn", f"open-send cap: {OPEN_SEND_CAP} opening sends in {OPEN_SEND_WINDOW_SEC:.0f}s "
                                f"reached - further opens wait (a send storm is never normal)"))
                return Refusal(retcode=_FREEZE_RETCODE, reaction=Reaction.WAIT,
                               note=f"{RATE_CAP_SUPPRESSED}: {op} not sent, {OPEN_SEND_CAP} opening sends in the "
                                    f"last {OPEN_SEND_WINDOW_SEC:.0f}s")
        rung_key = self._rung_key(op, intent_fields)
        cid = self._cids.next()
        intent = {"cid": cid, "ts": self._clock(), "op": op,
                  "symbol": self.symbol, "magic": self.magic, **intent_fields}
        self.wal.intent(cid, op, **{k: v for k, v in intent.items()
                                    if k not in ("cid", "ts", "op")})
        budget = RetryBudget()
        # D4: ONE cap entry per logical send (retries inside the loop do not add), removed when it lands
        counted = gated
        if counted:
            self._open_sends.append(self._monotonic())
        while True:
            req = build_request(cid)
            if isinstance(req, Refusal):
                self.wal.result(cid, "refused", retcode=req.retcode, note=req.note)
                if counted:
                    self._open_sends.pop()      # nothing was sent
                return req
            self._rate_limit()
            result = self.mt5.order_send(req)
            self._last_send = self._monotonic()

            if result is None:
                code, msg = (self.mt5.last_error() or (-1, "unknown"))[:2]
                code = int(code)
                reaction = classify(code)
                self._count(f"bridge_{code}")
                if gated and code in HOLD_CODES:
                    # T-620: -10000 is the same class as 10031 - the call may have reached the server
                    self._start_hold(op, intent, code)       # D3: the hold first, the journal line second
                    self.wal.result(cid, "refused", retcode=code,
                                    note=f"unknown outcome (held): {msg}")
                    return Refusal(code, Reaction.WAIT, f"{HOLD_SUPPRESSED}: {msg}")
                if code in BRIDGE_UNKNOWN_OUTCOME_CODES:
                    r = self._resolve_unknown_outcome(intent)
                    if r.outcome == "executed":
                        self.wal.result(cid, "resolved_executed", retcode=code,
                                        ticket=r.ticket, price=r.price, lot=r.lot)
                        return self._resolution_to_result(op, r)
                    if r.outcome == "ambiguous":
                        self.wal.result(cid, "refused", retcode=code,
                                        note=f"ambiguous in-flight: {r.note}")
                        return Refusal(code, Reaction.FREEZE,
                                       f"unknown outcome unresolved: {r.note}")
                    # confirmed not executed -> resend is safe
                    msg = f"{msg} (resolved: {r.outcome})"
                if reaction is Reaction.RETRY:
                    delay = budget.next_delay()
                    if delay is not None:
                        self._sleep(delay)
                        continue
                    self.wal.result(cid, "refused", retcode=code,
                                    note="bridge retry budget exhausted")
                    return Refusal(code, Reaction.FREEZE, "retry budget exhausted (R1)")
                self.wal.result(cid, "refused", retcode=code, note=str(msg))
                if reaction is Reaction.FATAL:
                    raise LiveFatal(op, code, str(msg))
                return Refusal(code, reaction, str(msg))

            rc = int(result.retcode)
            reaction = classify(rc)
            self._count(f"rc_{rc}")

            if rc == 10024:  # TOO_MANY_REQUESTS: permanent session rate bump
                self._rate_interval = min(self._rate_interval + 0.5, 5.0)

            if reaction in (Reaction.OK, Reaction.PARTIAL):
                if counted and self._open_sends:
                    # the cap counts attempts that did NOT land: a falling market legitimately opens 7+ levels in
                    # one batch (measured, tests/test_live_hardening_live_storms_alerts_2909.py P5) - a storm is
                    # repeated sends that fail or stay unknown
                    self._open_sends.pop()
                    counted = False
                if rung_key is not None:
                    self._rung_refusals.pop(rung_key, None)
                if reaction is Reaction.PARTIAL and op == "close_position":
                    # a partially-executed CLOSE must NOT look like a full
                    # close to the engine - reconciliation trues up the
                    # remainder (P1 semantics via inject_volume_change)
                    self.wal.result(cid, "refused", retcode=rc, note="partial close")
                    return Refusal(rc, Reaction.RECALC, "partial close - reconcile")
                try:
                    self.wal.result(
                        cid, "filled" if op in ("market_open", "close_position")
                        else "placed" if op == "place_stop" else "done",
                        retcode=rc, order=int(getattr(result, "order", 0) or 0),
                        deal=int(getattr(result, "deal", 0) or 0),
                        price=float(getattr(result, "price", 0.0) or 0.0),
                        lot=float(getattr(result, "volume", 0.0) or 0.0))
                except WalWriteError as e:
                    # executed but not journaled (P6): the engine must still
                    # book it; the intent stays unresolved for the next
                    # startup's §G resolution; the driver goes FATAL (F5)
                    self.freeze(JOURNAL_FATAL_TAG,
                                f"WAL result after executed {op} {cid}: {e}")
                return success(result)

            if reaction is Reaction.RETRY:
                if rc in UNKNOWN_OUTCOME_CODES:
                    r = self._resolve_unknown_outcome(intent)
                    if r.outcome == "executed":
                        self.wal.result(cid, "resolved_executed", retcode=rc,
                                        ticket=r.ticket, price=r.price, lot=r.lot)
                        return self._resolution_to_result(op, r)
                    if r.outcome == "ambiguous":
                        self.wal.result(cid, "refused", retcode=rc,
                                        note=f"ambiguous in-flight: {r.note}")
                        return Refusal(rc, Reaction.FREEZE,
                                       f"unknown outcome unresolved: {r.note}")
                delay = budget.next_delay()
                if delay is not None:
                    self._sleep(delay)
                    continue
                self.wal.result(cid, "refused", retcode=rc, note="retry budget exhausted")
                return Refusal(rc, Reaction.FREEZE, "retry budget exhausted (R1)")

            if gated and rc in HOLD_CODES:
                # T-620 / T-571: 10031 on an opening send is an UNKNOWN outcome, not a plain refusal
                self._start_hold(op, intent, rc)             # D3: the hold first, the journal line second
                self.wal.result(cid, "refused", retcode=rc,
                                note=f"unknown outcome (held): {getattr(result, 'comment', '')}")
                return Refusal(rc, Reaction.WAIT,
                               f"{HOLD_SUPPRESSED}: {getattr(result, 'comment', '')}")
            self.wal.result(cid, "refused", retcode=rc,
                            note=str(getattr(result, "comment", "")))
            if reaction is Reaction.FATAL:
                raise LiveFatal(op, rc, str(getattr(result, "comment", "")))
            if rc == _NO_MONEY and new_exposure:
                self._latch_no_money()
            if counted and rc in _RUNG_STORM_CODES and self._open_sends:
                # a refusal that has its OWN bounded-storm limit (row 7/8: 30 then FREEZE) does not eat the cap
                self._open_sends.pop()
                counted = False
            if rung_key is not None and rc in _RUNG_STORM_CODES:
                if len(self._rung_refusals) > 256:
                    self._rung_refusals.clear()
                n = self._rung_refusals.get(rung_key, 0) + 1
                self._rung_refusals[rung_key] = n
                if n >= self.rung_refusal_limit:
                    self._rung_refusals.pop(rung_key, None)
                    rung = (f"ticket #{intent_fields['ticket']} -> "
                            f"{intent_fields['price']}" if op == "modify_pending"
                            else f"{'buy' if intent_fields['is_buy'] else 'sell'}"
                                 f"_stop {intent_fields['price']} "
                                 f"lot {intent_fields['lot']}")
                    msg = (f"rung {rung}: {op} refused {n}x in a row "
                           f"(retcode {rc}) - persistent, not re-sending")
                    self.freeze("rung_refused", msg)
                    return Refusal(rc, Reaction.FREEZE, msg)
            return Refusal.of(rc, str(getattr(result, "comment", "")))

    # ---------------------------------------------------- BrokerPort surface ---

    def _hint_gap(self, price: float, hint) -> "Refusal | None":
        """T-175 guard: refuse when the live price and the engine's own hint
        disagree by more than hint_max_frac. A gap that large does not mean
        slippage - it means the two sides are looking at different tapes,
        and the ONLY safe move is to stop, not to trade at whichever price
        the broker happens to offer. Reaction.FREEZE, because a book this
        wrong cannot be fixed by retrying."""
        try:
            h = float(hint)
        except (TypeError, ValueError):
            return None
        if not h or self.hint_max_frac <= 0:
            return None
        frac = abs(price - h) / abs(h)
        if frac <= self.hint_max_frac:
            return None
        return Refusal(-10002, Reaction.FREEZE,
                       f"price/hint gap {frac * 100:.2f}% "
                       f"(live {price:.5f} vs hint {h:.5f}, "
                       f"ceiling {self.hint_max_frac * 100:.2f}%) - engine and "
                       f"broker are on different tapes (T-175)")

    def market_open(self, is_buy, lot, price_hint, time):
        lot = float(lot)

        def build(cid):
            tick = self._tick()
            if tick is None:
                return Refusal(-10001, Reaction.WAIT, "no tick - IPC/feed down")
            price = float(tick.ask if is_buy else tick.bid)
            bad = self._hint_gap(price, price_hint)
            if bad is not None:
                return bad
            return {"action": ACTION_DEAL, "symbol": self.symbol, "volume": lot,
                    "type": ORDER_TYPE_BUY if is_buy else ORDER_TYPE_SELL,
                    "price": self._round(price), "deviation": self.deviation,
                    "magic": self.magic, "comment": self._comment(cid),
                    "type_time": ORDER_TIME_GTC, "type_filling": self.market_filling}

        return self._execute(
            "market_open", build,
            {"is_buy": bool(is_buy), "lot": lot, "price": float(price_hint)},
            new_exposure=True,
            success=lambda r: Fill(ticket=int(r.order), price=float(r.price),
                                   lot=float(r.volume)))

    def close_position(self, ticket, lot, price_hint, time):
        ticket = int(ticket)

        def build(cid):
            poss = self.mt5.positions_get(ticket=ticket)
            if poss is None:
                # 30.09 review (P11): MetaTrader5 answers None on an IPC error
                # and an empty tuple only when the position is really gone.
                # Read as 10036, None made _close_all book a close that was
                # never sent while the broker kept the position. WAIT, like
                # the no-tick refusal below: the close re-fires next tick.
                return Refusal(-10001, Reaction.WAIT,
                               f"position #{ticket} unreadable - IPC down")
            if not poss:
                return Refusal.of(10036, f"position #{ticket} already closed")
            pos = poss[0]
            closing_buy = pos.type != POSITION_TYPE_BUY   # close a SELL by BUYING
            tick = self._tick()
            if tick is None:
                return Refusal(-10001, Reaction.WAIT, "no tick - IPC/feed down")
            price = float(tick.ask if closing_buy else tick.bid)
            return {"action": ACTION_DEAL, "symbol": self.symbol,
                    "volume": float(pos.volume),
                    "type": ORDER_TYPE_BUY if closing_buy else ORDER_TYPE_SELL,
                    "position": ticket, "price": self._round(price),
                    "deviation": self.deviation, "magic": self.magic,
                    "comment": self._comment(cid),
                    "type_time": ORDER_TIME_GTC, "type_filling": self.market_filling}

        return self._execute(
            "close_position", build,
            {"ticket": ticket, "lot": float(lot), "price": float(price_hint)},
            new_exposure=False,
            success=lambda r: Fill(ticket=ticket, price=float(r.price),
                                   lot=float(r.volume)))

    def place_stop(self, is_buy, price, lot, tp, sl, time):
        price = self._round(price)

        def build(cid):
            req = {"action": ACTION_PENDING, "symbol": self.symbol,
                   "volume": float(lot),
                   "type": ORDER_TYPE_BUY_STOP if is_buy else ORDER_TYPE_SELL_STOP,
                   "price": price, "magic": self.magic,
                   "comment": self._comment(cid),
                   "type_time": ORDER_TIME_GTC, "type_filling": self.pending_filling}
            if tp is not None:
                req["tp"] = self._round(tp)
            if sl is not None:
                req["sl"] = self._round(sl)
            return req

        return self._execute(
            "place_stop", build,
            {"is_buy": bool(is_buy), "lot": float(lot), "price": price,
             "tp": tp, "sl": sl},
            new_exposure=True,
            success=lambda r: Placed(ticket=int(r.order)))

    def modify_pending(self, ticket, *, price=None, tp=None, sl=None):
        ticket = int(ticket)
        if self.frozen and price is not None:
            # F1: a rung price MOVE re-shapes exposure - blocked while
            # frozen; pure bracket (tp/sl) maintenance stays allowed
            return self._frozen_refusal("modify_pending")

        def build(cid):
            orders = self.mt5.orders_get(ticket=ticket)
            if orders is None:
                # P11: None is an IPC error, not "not found" (see close_position)
                return Refusal(-10001, Reaction.WAIT,
                               f"pending #{ticket} unreadable - IPC down")
            if not orders:
                return Refusal.of(10023, f"pending #{ticket} not found")
            cur = orders[0]
            # None = leave unchanged, 0.0 = clear (the engine's convention)
            return {"action": ACTION_MODIFY, "order": ticket,
                    "price": self._round(price if price is not None else cur.price_open),
                    "tp": self._round(tp if tp is not None else getattr(cur, "tp", 0.0) or 0.0),
                    "sl": self._round(sl if sl is not None else getattr(cur, "sl", 0.0) or 0.0),
                    "type_time": ORDER_TIME_GTC}

        return self._execute(
            "modify_pending", build,
            {"ticket": ticket, "price": price, "tp": tp, "sl": sl},
            new_exposure=False, success=lambda r: Done())

    def delete_pending(self, ticket):
        # ПОРТ НЕ ПАДАЕТ ОТ ЧУЖОЙ КОНВЕНЦИИ (13.09.2026). Здесь стояло
        # ticket = int(ticket) без проверки, и None - метка "колена нет на сервере",
        # которую ставит engine_live.resync_place - убивал живого бота TypeError'ом.
        # Порт обязан ОТКАЗАТЬ понятно, а не уронить процесс: решение о том, что
        # делать с несуществующим коленом, принимает движок, и у него для этого есть
        # и метка, и журнал отказов.
        if ticket is None:
            return Refusal(retcode=0, reaction=Reaction.RECALC,
                           note="delete_pending: тикета нет (колено не ставилось на сервере)")
        ticket = int(ticket)

        def build(cid):
            return {"action": ACTION_REMOVE, "order": ticket}

        return self._execute("delete_pending", build, {"ticket": ticket},
                             new_exposure=False, success=lambda r: Done())

    def modify_position_tp(self, ticket, tp):
        ticket = int(ticket)

        def build(cid):
            poss = self.mt5.positions_get(ticket=ticket)
            if poss is None:
                # P11: None is an IPC error, not "already closed" (see close_position)
                return Refusal(-10001, Reaction.WAIT,
                               f"position #{ticket} unreadable - IPC down")
            if not poss:
                return Refusal.of(10036, f"position #{ticket} already closed")
            cur = poss[0]
            return {"action": ACTION_SLTP, "symbol": self.symbol,
                    "position": ticket,
                    "tp": self._round(tp if tp is not None else 0.0) or 0.0,
                    "sl": float(getattr(cur, "sl", 0.0) or 0.0)}

        return self._execute("modify_position_tp", build,
                             {"ticket": ticket, "tp": tp},
                             new_exposure=False, success=lambda r: Done())

    # ------------------------------------------------------- state surface ---

    def snapshot(self) -> BrokerSnapshot:
        # P13: the driver reads the book through here only at startup (cold
        # adoption, WAL-proven adoption) and for the history dump; the loop's
        # reconciler reads it itself and skips an unreadable cycle. At startup
        # an unreadable book (None = IPC error) must not become "no snapshot,
        # empty book - starting flat": it is FATAL, like a WAIT at boot (before
        # the book is loaded run() leaves the snapshot file untouched).
        try:
            return snapshot_broker_state(self.mt5, self.symbol, self.magic)
        except BrokerBookUnreadable as e:
            raise LiveFatal("snapshot", -10001, str(e)) from e

    def account(self) -> AccountView | None:
        acc = self.mt5.account_info()
        if acc is None:
            return None
        if self.no_money_latched and \
                float(acc.margin_free) != self._no_money_free:
            self.no_money_latched = False       # the margin view changed (P3)
        return AccountView(
            login=int(acc.login), balance=float(acc.balance),
            equity=float(acc.equity), margin=float(acc.margin),
            margin_free=float(acc.margin_free),
            margin_level=float(getattr(acc, "margin_level", 0.0) or 0.0),
            currency=str(getattr(acc, "currency", "")),
            leverage=int(getattr(acc, "leverage", 0) or 0))

    def history_since(self, ts: float):
        """(orders, deals) raw named tuples since epoch `ts` minus slack -
        feeds the reconciler's classification (matrix §E)."""
        return self._history_window(ts)
