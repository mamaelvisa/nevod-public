"""The combat live driver (§9.6): startup per contract §6.4, the main
loop per the §2b ordering rule, matrix policy application, watchdogs,
alerts and crash snapshots.

Startup (contract §6.4 "Recovery order"):
    lock (S1) -> preflight §A (A1-A13) -> WAL resolution (§G) -> broker
    snapshot -> engine/account snapshot restore OR cold adoption (A14) ->
    first reconciliation -> tick loop.

    S1 has THREE outcomes, not two (T-197): acquired; a LIVE holder, on
    which this instance yields with a WARN and state "yielded" (a boot-time
    double start is not an incident); and a DEAD holder whose lock will not
    come off, which is the only S1 case that is FATAL.

Main loop, one iteration (§2b ordering + matrix §D/§E):
    1. health poll (§D)          - terminal/account/symbol state verdicts
    2. fetch fresh ticks         - copy_ticks_from -> LiveFeed.append
    3. reconcile & inject (§E)   - server-side facts INTO the engines
    4. drain port_failures       - engine-level refusals -> driver policy
    5. step the new ticks        - account prelude -> short -> long (lockstep)
    6. snapshot (throttled), sleep the poll remainder

Policy mechanics:
- FREEZE = broker.freeze(tag, msg): new-exposure calls refuse locally
  (F1 keeps protective actions allowed). Health-poll freezes auto-clear
  when their condition clears; everything else needs operator_unfreeze().
- FATAL = LiveFatal propagates out of the loop: state -> "fatal", loud
  alert, snapshot saved, lock released. Human restart required (F3's
  EXTERNAL watchdog may relaunch the process; startup == F1 recovery).
- WAIT (link down / market closed) never burns retries and never
  freezes: the loop keeps polling+reconciling and auto-resumes; §A
  preflight is re-run after every reconnect (matrix §A header).

Funds are broker-authoritative (contract §4): BrokerFundsAccount reads
balance/free margin from AccountView; the guard DRAWDOWN metric stays
engine-computed (the EA reads its own floating PnL, not terminal equity).

No MetaTrader5 import - `mt5` is injected (production: the package; tests:
a stub). The bot process must be the ONLY MT5 IPC client on the box."""

from __future__ import annotations

import os
import pickle
import re
import time as _time
from datetime import date, datetime, timezone

import numpy as np

from ..engine.checkpoint import checkpoint_state
from ..engine.tick_core import _PRELUDE_SKIP, _PRELUDE_STOP
from .account import LiveAccount
from .alerts import Alerter
from .engine_live import LivePartialClose, LiveTickGridEngine
from .feed import LiveFeed
from .broker_port import JOURNAL_FATAL_TAG
from .mt5_broker import (HOLD_SUPPRESSED, NO_MONEY_SUPPRESSED, RATE_CAP_SUPPRESSED,
                         LiveFatal, MT5Broker)
from .preflight import (
    FATAL, FREEZE, LOCK_ACQUIRED, LOCK_LIVE, RESOLVE, WAIT, WARN, LiveConfig,
    LiveHandover, SingleInstanceLock, TRADE_MODE_FULL, run_full_preflight)
from .reconcile import LiveReconciler, adopt_position, cold_adopt
from .terminal import TerminalSupervisor
from .retcode_policy import Reaction
from .wal import WalWriteError, WriteAheadLog, read_records, unresolved_intents

COPY_TICKS_ALL = -1

# T-569 (state v2, 07.10.2026): THE SERVICE STATE OF A BOT IS A WHITELIST, not everything the engine object happens to hold.  Until now the snapshot was the
# whole vars() of each engine minus a short exclusion list, and the restore set every key of the file: the snapshot grew with the tape (the per-tick curve,
# 32 bytes a tick, 268 MB on the biggest bot, rewritten whole every 30 s), carried backtest devices (the delay model) and the CONSTANTS OF THE CONFIG
# (a changed leverage did not take effect after a restart), and an old file brought back what a newer launcher had switched off (the trap of T-557).
# What a restarted bot needs in order to decide as the uninterrupted one is named by the static audit of the engine state (docs/reports/T569_engine_state_audit.txt)
# and was checked by scripts/restart_equivalence.py on the real classes: the order calls, the final book, the cycles closed and the gate denials after the restart
# are those of a restart from the whole file.  Everything else - the three per-tick curves, the delay model, the settings, the derived caches, the counters nothing reads -
# is neither saved nor restored.  Shared gates and the account snapshot are small and travel whole.
LIVE_STATE_FIELDS = (
    "orders", "pending_stops",
    "_cycle_base_lot", "_cycle_open_time", "_fuse_realized", "_fuse_closed_count", "_fuse_realized_deal", "_fuse_alive",
    "_ct_last_reset_time", "_ct_last_reset_ns", "_ct_override_active", "_ct_first_tick_pending",
    "_last_close_time", "_last_order_stop_count", "_tp_invalid_stage", "_suppress_reopen_once", "_pending_ladder_retry", "_delete_retry",
    "_depth_close_due", "_depth_gate_price", "_depth_gate_time", "_is_block_work",
    "_basket_ver", "_costs_ver", "_tp_ver", "_tp_val", "_stp_ver", "_stp_val", "realized_total",
)
SNAPSHOT_FORMAT = 2
# the state is 2-3 KB (6.6 KB at the worst case measured: 15 orders and 15 rungs a side, a retry, 50 refused deletes); this is about 150 times that.  A snapshot above it means an unbounded
# structure is back in the state: it is NOT written (the previous file stays) and the operator hears about it the first day, not in five weeks as with the curve - and again every
# SNAPSHOT_REFUSED_REPEAT_SEC while it lasts, in the heartbeat, and at shutdown (a refusal that outlives a restart leaves the bot restoring a STALE book; reconcile repairs it, but nobody should rely on that).
SNAPSHOT_MAX_BYTES = 1_000_000
SNAPSHOT_REFUSED_REPEAT_SEC = 600.0


class SnapshotTooLarge(ValueError):
    """The service state grew past SNAPSHOT_MAX_BYTES (T-569)."""


# --------------------------------------------------------------- snapshots ---

def _engine_state(engine) -> dict:
    return {k: getattr(engine, k) for k in LIVE_STATE_FIELDS if hasattr(engine, k)}


def save_live_snapshot(path: str, short, long_, acct, meta: dict | None = None) -> None:
    """Atomic (tmp + os.replace) fsync'd pickle of both sides + shared
    gates + account state (contract §6.2/§6.3).  Refuses a state above
    SNAPSHOT_MAX_BYTES (SnapshotTooLarge) and leaves the previous file."""
    gates = short._gates
    payload = {"format": SNAPSHOT_FORMAT,
               "short": _engine_state(short), "long": _engine_state(long_),
               "gates": {k: getattr(gates, k) for k in gates.__slots__},
               "account": None if acct is None else acct.snapshot(),
               "meta": dict(meta or {})}
    data = pickle.dumps(payload)
    if len(data) > SNAPSHOT_MAX_BYTES:
        raise SnapshotTooLarge(f"service state is {len(data)} bytes, the limit is {SNAPSHOT_MAX_BYTES}: "
                               f"something unbounded is back in it; the previous snapshot is kept")
    tmp = str(path) + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    # 02.09.2026: a reader holding snapshot.pkl open (GUI poll, disk
    # janitor's hash pass, antivirus) makes os.replace throw WinError 32,
    # and ONE such transient collision latched FREEZE[disk] for 14.5 h on
    # 01.09 16:58 - the bot stopped opening baskets over a rename race.
    # Readers hold the file for milliseconds; retry with backoff covers
    # them, and only a PERSISTENT holder still surfaces (and then the
    # freeze is honest).
    for _attempt in range(5):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            _time.sleep(0.2 * (_attempt + 1))
    os.replace(tmp, path)


def load_live_snapshot(path: str) -> dict | None:
    try:
        with open(path, "rb") as f:
            return pickle.load(f)
    except (OSError, pickle.PickleError, EOFError):
        return None


def restore_live_snapshot(payload: dict, short, long_) -> dict | None:
    """Engine + shared-gates state; returns the account sub-snapshot for
    the driver to apply once the LiveAccount exists (it is constructed
    only after the first tick batch publishes the arrays).  ONLY the
    attributes of LIVE_STATE_FIELDS are set (T-569): a file of the old
    format - the whole engine, the per-tick curves, the constants of the
    config - restores through the same list, and what it carries beyond
    it is dropped; the first save after the start writes the compact one."""
    for eng, key in ((short, "short"), (long_, "long")):
        side = payload[key]
        for k in LIVE_STATE_FIELDS:
            if k in side:
                setattr(eng, k, side[k])
    for k, v in payload["gates"].items():
        setattr(short._gates, k, v)     # the ONE shared instance - long sees it too
    return payload.get("account")


# --------------------------------------------------- broker-funds account ---

class BrokerFundsAccount(LiveAccount):
    """Contract §4: balance/free margin come from the broker's AccountView
    (refresh()ed once per loop iteration); the kopilka ledger subtracts
    `withdrawn` exactly like the sim. Falls back to the inherited ledger
    math while no view has been read yet (e.g. replay/tests)."""

    def __init__(self, *args, broker=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.broker = broker
        self.view = None

    def refresh(self) -> None:
        if self.broker is not None:
            v = self.broker.account()
            if v is not None:
                self.view = v

    def balance(self) -> float:
        if self.view is None:
            return super().balance()
        return self.view.balance - self.withdrawn

    def free_margin(self, _engine, _time, price: float, lot: float) -> float:
        if self.view is None:
            return super().free_margin(_engine, _time, price, lot)
        # the broker's number wins (a live 10019 then means reconcile, not
        # crisis); subtract the candidate order's own margin the same way
        # the engine's gate expects
        return (self.view.margin_free - self.withdrawn
                - lot * self._contract * price / self._lev)


# ------------------------------------------------------------------ driver ---

class LiveDriver:
    # T-569: a class-level default, so that a driver built without __init__ (several tests do) still has it
    _snapshot_refused = False     # SnapshotTooLarge is being reported (the alarm is repeated every SNAPSHOT_REFUSED_REPEAT_SEC, not every 30 s)
    _snapshot_refused_since = None        # monotonic time of the first refusal of this outage
    _snapshot_refused_alarm_at = None     # monotonic time of the last alarm of this outage

    def __init__(self, mt5, cfg: LiveConfig,
                 short_engine: LiveTickGridEngine, long_engine: LiveTickGridEngine,
                 broker: MT5Broker, *, account_guards=None,
                 alerter: Alerter | None = None,
                 tick_batch: int = 20000,
                 journal=None,
                 sleep=_time.sleep, clock=_time.time, monotonic=_time.monotonic):
        """journal (T-112, 2026-08-19): JournalWriter голден-реплея §7.

        До этой правки боевой драйвер НЕ ВЗВОДИЛ его вовсе: механизм
        существовал и был покрыт тестами на симуляции, но у живой сессии
        журнала не оставалось, то есть объявленные контрактом ДЕТЕРМИНИЗМЕННЫЕ
        ВОРОТА живой ветки ни разу не стояли. Журнал нужен ЦЕЛИКОМ: вызовы
        брокера пишет JournalingPort (обёртка вокруг MT5Broker, ставится в
        точке запуска), а факты рынка - сверка, которой он передаётся ниже.
        Половина журнала бесполезна: без инъекций воспроизведение разъедется
        на первом же заливе отложенной."""
        self.mt5 = mt5
        self.cfg = cfg
        self.short = short_engine
        self.long = long_engine
        self.broker = broker
        self.guards = account_guards
        self.alerter = alerter or Alerter()
        self.tick_batch = tick_batch
        self._sleep = sleep
        self._clock = clock
        self._monotonic = monotonic

        self.lock = SingleInstanceLock(cfg.lock_path)
        self.journal = journal
        self.reconciler = LiveReconciler(mt5, cfg.symbol, cfg.magic,
                                         short_engine, long_engine,
                                         journal=journal)
        # T-620: runtime adoption by proof (WAL lookup by the position's comment cid)
        self.reconciler.proof_lookup = self._wal_proof_for_position
        self._proof_misses: set[int] = set()
        self.feed = LiveFeed([short_engine, long_engine])
        self.acct: BrokerFundsAccount | None = None
        self._pending_account_restore: dict | None = None
        self._snapshot_refused = False      # T-569: SnapshotTooLarge was reported once (the alarm is not repeated every 30 s)

        self.state = "init"      # init | running | frozen* | fatal | stopped
        # T-490 (cloud review 29.09, probe P1): True once the engines hold the REAL book - restored from the snapshot,
        # cold-adopted from the broker, or confirmed flat. run()'s finally saves a snapshot only then: a startup that
        # died before it (server down, symbol close-only, a snapshot of the wrong shape) used to write its still-EMPTY
        # engines over the real snapshot, and every later start restored the empty book with 12 positions unmanaged.
        self._book_ready = False
        self._stop_requested = False
        self._cursor = 0
        self._last_tick_msc: int | None = None
        self._last_snapshot = 0.0
        self._last_heartbeat = 0.0
        self._was_connected = True
        self._last_balance: float | None = None
        self._margin_alerted = 0.0
        self.dirty_levels: list[dict] = []   # not_executed WAL resolutions to confirm
        # flight-recorder paths (colocated with the snapshot)
        state_dir = os.path.dirname(os.path.abspath(cfg.snapshot_path))
        self._ticks_path = os.path.join(state_dir, "ticks.bin")
        self._stop_flag = os.path.join(state_dir, "stop.flag")
        self._history_path = os.path.join(state_dir, "history.json")
        self._session_start = self._clock()
        self._last_informer: tuple | None = None
        # terminal fail-safe: heals a stale IPC handle / a dead terminal
        self.terminal = None
        if cfg.terminal_path:
            self.terminal = TerminalSupervisor(
                mt5, cfg.terminal_path, symbol=cfg.symbol,
                portable=cfg.terminal_portable,
                init_kwargs=cfg.terminal_init_kwargs,
                grace_sec=cfg.terminal_heal_grace_sec,
                max_attempts=cfg.terminal_heal_max_attempts,
                clock=self._clock, sleep=self._sleep)
        self._ipc_warned_at = 0.0

    # ---------------------------------------------------------- utilities ---

    def _alert(self, level: str, msg: str) -> None:
        self.alerter.alert(level, msg)

    def _freeze(self, tag: str, msg: str) -> None:
        if tag not in self.broker.frozen_reasons:
            self.broker.freeze(tag, msg)
            self._alert("freeze", f"FREEZE[{tag}]: {msg}")

    def _unfreeze_auto(self, tag: str) -> None:
        if tag in self.broker.frozen_reasons:
            self.broker.unfreeze(tag)
            self._alert("info", f"freeze[{tag}] cleared")

    def operator_unfreeze(self, tag: str | None = None) -> None:
        self.broker.unfreeze(tag)
        self._alert("info", f"operator unfreeze ({tag or 'ALL'})")

    def request_stop(self) -> None:
        self._stop_requested = True

    # ------------------------------------------------------------ startup ---

    def _apply_preflight(self, report, *, allow_wait: bool) -> None:
        for f in report.findings:
            if f.verdict == WARN:
                self._alert("warn", f"{f.check}: {f.message}")
        for f in report.of(FREEZE):
            self._freeze(f"preflight_{f.check}", f"{f.check}: {f.message}")
        fatal = report.of(FATAL)
        if fatal:
            raise LiveFatal("preflight", 0,
                            "; ".join(f"{f.check}: {f.message}" for f in fatal))
        if not allow_wait and report.of(WAIT):
            raise LiveFatal("preflight", 0,
                            "; ".join(f"{f.check}: {f.message}" for f in report.of(WAIT)))

    def _preflight(self, *, allow_wait: bool) -> None:
        records = read_records(self.cfg.wal_path)
        unresolved = unresolved_intents(records)
        report = run_full_preflight(self.mt5, self.cfg,
                                    wal_unresolved=len(unresolved),
                                    lock=self.lock, clock=self._clock)
        self._apply_preflight(report, allow_wait=allow_wait)
        if unresolved:
            self._resolve_wal(unresolved)

    def _resolve_wal(self, unresolved: list[dict]) -> None:
        """A12/§G: classify every unresolved intent BEFORE anything else."""
        for intent in unresolved:
            r = self.broker._resolve_in_flight(intent)
            cid = intent["cid"]
            if r.outcome == "executed":
                self.broker.wal.result(cid, "resolved_executed",
                                       ticket=r.ticket, price=r.price, lot=r.lot)
                self.reconciler.adoptable[int(r.ticket)] = cid
                self._alert("warn", f"WAL: in-flight {intent['op']} {cid} DID execute "
                                    f"(ticket #{r.ticket}) - will adopt")
            elif r.outcome == "not_executed":
                self.broker.wal.result(cid, "resolved_not_executed", note=r.note)
                self.dirty_levels.append(intent)
            elif r.outcome == "reconcile":
                self.broker.wal.result(cid, "resolved_not_executed",
                                       note=f"state op - reconciliation owns it ({r.note})")
            else:
                self.broker.wal.result(cid, "refused", note=f"ambiguous: {r.note}")
                self._freeze("wal_ambiguous",
                             f"intent {cid} ({intent['op']}) outcome AMBIGUOUS: {r.note}")

    def _register_wal_proven(self) -> None:
        """Row 20 / P9 (29.09): a hard crash between a fill and the next
        snapshot leaves broker positions the WAL PROVES we opened but the
        restored book does not know (matrix §E: resolve through the WAL).
        Proof = an exposure intent (market_open / place_stop) in OUR WAL, for
        our symbol+magic, whose result record carries this ticket, or whose
        cid this position's comment carries. Proven tickets join
        `adoptable` and are folded in by _adopt_known_inflight; anything
        else bearing our magic is left to the reconciler (FREEZE, S1).
        Pendings are NOT adopted here (a rung placed after the snapshot may
        duplicate one the engine re-places) - they still freeze."""
        records = read_records(self.cfg.wal_path)
        cids = {r["cid"] for r in records
                if r.get("t") == "intent"
                and r.get("op") in ("market_open", "place_stop")
                and r.get("symbol") == self.cfg.symbol
                and r.get("magic") == self.cfg.magic}
        if not cids:
            return
        proven: dict[int, str] = {}
        for r in records:
            if (r.get("t") == "result" and r.get("cid") in cids
                    and r.get("status") in ("filled", "placed", "resolved_executed")):
                for key in ("ticket", "order"):
                    v = int(r.get(key) or 0)
                    if v:
                        proven.setdefault(v, r["cid"])
        prefix = getattr(self.broker, "comment_prefix", None) or "nv:"
        known = {o.ticket for eng in (self.short, self.long) for o in eng.orders}
        known |= {p.ticket for eng in (self.short, self.long) for p in eng.pending_stops}
        for p in self.broker.snapshot().positions:
            if p.ticket in known or p.ticket in self.reconciler.adoptable:
                continue
            cid = proven.get(p.ticket)
            how = "result"
            if cid is None and (p.comment or "").startswith(prefix) \
                    and p.comment[len(prefix):] in cids:
                cid, how = p.comment[len(prefix):], "comment"
            if cid is None:
                continue
            self.reconciler.adoptable[p.ticket] = cid
            self._alert("warn", f"WAL: position #{p.ticket} ({cid}, proven by {how}) "
                                f"is ours but not in the restored book - will adopt")

    def _wal_proof_for_position(self, p) -> str | None:
        """T-620 runtime proof for a POSITION or a PENDING: the cid carried by the comment ('nv:<cid>', matched as an
        exact token, review D6) names an exposure intent of OUR WAL (symbol, magic, same side and volume; any result
        status, 'refused' included). A position may come from market_open or place_stop; a pending only from place_stop
        and only when its price equals the intent's and the engine holds no pending at that rung (D5: otherwise the
        old freeze stays). None = no proof. A miss is final (the intent is written BEFORE the order leaves)."""
        if p.ticket in self._proof_misses:
            return None
        import re
        is_pending = hasattr(p, "is_buy_stop")
        is_buy = bool(p.is_buy_stop if is_pending else p.is_buy)
        prefix = getattr(self.broker, "comment_prefix", None) or "nv:"
        comment = getattr(p, "comment", "") or ""
        m = re.match(re.escape(prefix) + r"([A-Za-z0-9_-]+)", comment)
        cid = m.group(1) if m else ""
        if cid and is_pending:
            eng = self.long if is_buy else self.short
            if any(abs(float(q.price) - float(p.price)) <= 1e-6 for q in eng.pending_stops):
                cid = ""            # the engine already holds a pending at this rung: a duplicate, keep the freeze
        if cid:
            ops = ("place_stop",) if is_pending else ("market_open", "place_stop")
            for r in read_records(self.cfg.wal_path):
                if (r.get("t") == "intent" and r.get("cid") == cid and r.get("op") in ops
                        and r.get("symbol") == self.cfg.symbol and r.get("magic") == self.cfg.magic
                        and bool(r.get("is_buy")) == is_buy
                        and abs(float(r.get("lot") or 0.0) - float(p.lot)) <= 1e-6
                        and (not is_pending or abs(float(r.get("price") or 0.0) - float(p.price)) <= 1e-6)):
                    rel = getattr(self.broker, "released_recently", None)
                    if rel is not None and rel(cid):
                        self._alert("alarm", f"late landing after release: {r.get('op')} {cid} was released as "
                                             f"'not executed' and #{p.ticket} appeared - adopted by proof")
                    return cid
        if len(self._proof_misses) > 1024:
            self._proof_misses.clear()
        self._proof_misses.add(p.ticket)
        return None

    def _adopt_runtime_proven(self) -> None:
        """Fold the objects proven at runtime in with the STARTUP helper, from the objects the reconciler ALREADY
        read (D1: no second broker read, so no LiveFatal from broker.snapshot()). A ticket leaves runtime_proven only
        after a successful adoption; any failure keeps it for the next poll."""
        rp = self.reconciler.runtime_proven
        if not rp:
            return
        from .reconcile import BrokerSnapshot
        snap = BrokerSnapshot(positions=[o for o in rp.values() if hasattr(o, "is_buy")],
                              pendings=[o for o in rp.values() if hasattr(o, "is_buy_stop")])
        try:
            self._adopt_known_inflight(how="runtime, proven by comment", snap=snap)
        except Exception as e:
            self._alert("warn", f"runtime adoption failed ({type(e).__name__}: {e}) - kept, retried next poll")
            return
        rp.clear()

    def _service_holds(self) -> None:
        """T-620: resolve due unknown-outcome holds (broker.service_holds) and fold an executed one in. D7: nothing
        in here may escape run() - except the journal failure, which is FATAL by F5."""
        svc = getattr(self.broker, "service_holds", None)
        if svc is None:
            return
        try:
            for o in svc():
                if o["outcome"] == "executed":
                    self._alert("warn", f"HOLD resolved: {o['op']} {o['cid']} DID execute (ticket #{o['ticket']})")
                    # adoption itself is done by the reconciler's proof path from the objects it reads (D1, D5)
                else:
                    self._alert("info", f"HOLD resolved: {o['op']} {o['cid']} confirmed NOT executed - level released")
        except WalWriteError:
            raise
        except Exception as e:
            self._alert("warn", f"hold servicing failed ({type(e).__name__}: {e}) - holds kept, retried next loop")
        self._drain_broker_events()

    def _drain_broker_events(self) -> None:
        drain = getattr(self.broker, "drain_events", None)
        if drain is None:
            return
        for level, msg in drain():
            self._alert(level, msg)

    def _adopt_known_inflight(self, how: str = "", snap=None) -> None:
        """Objects the WAL proved we sent (crash between send and result):
        fold them into the engines at the next level (grid sends are
        strictly sequential per side, so the in-flight object IS the next
        rung/level of its side)."""
        if not self.reconciler.adoptable:
            return
        if snap is None:
            snap = self.broker.snapshot()
        known_pos = {o.ticket for eng in (self.short, self.long) for o in eng.orders}
        known_pen = {p.ticket for eng in (self.short, self.long)
                     for p in eng.pending_stops}
        # open-time order IS level order (as in cold_adopt): several WAL-proven
        # positions of one side must land as a ladder, not in book order
        for p in sorted(snap.positions, key=lambda p: p.time):
            if p.ticket in self.reconciler.adoptable and p.ticket not in known_pos:
                eng = self.long if p.is_buy else self.short
                adopt_position(eng, p.ticket, p.lot, p.open_price,
                               np.datetime64(int(p.time * 1000), "ms").astype("datetime64[ns]"))
                self._alert("warn", f"adopted in-flight position #{p.ticket}"
                                    + (f" ({how})" if how else ""))
        for r in snap.pendings:
            if r.ticket in self.reconciler.adoptable and r.ticket not in known_pen:
                from ..engine.orders import PendingStop
                eng = self.long if r.is_buy_stop else self.short
                lvl = max([o.lvl for o in eng.orders]
                          + [p.lvl for p in eng.pending_stops] + [0]) + 1
                eng.pending_stops.append(PendingStop(
                    lvl=lvl, price=r.price, lot=r.lot, tp=r.tp or None,
                    sl=r.sl or None, beyond_tp_line=bool(r.tp and r.sl),
                    ticket=r.ticket))
                eng._basket_ver += 1
                eng._costs_ver += 1
                self._alert("warn", f"adopted in-flight pending #{r.ticket}"
                                    + (f" ({how})" if how else ""))

    def _startup_book(self, attempts: int = 3, delay: float = 2.0):
        """T-507 (4): the cold-adoption read at startup. One IPC blip (None)
        is retried a bounded number of times with a warn alert each; only
        when every attempt was unreadable does the LiveFatal escape (P13)."""
        for attempt in range(1, attempts + 1):
            try:
                return self.broker.snapshot()
            except LiveFatal as e:
                if e.op != "snapshot" or attempt == attempts:
                    raise
                self._alert("warn", f"startup: broker book unreadable (attempt "
                                    f"{attempt}/{attempts}), retry in {delay:.0f}s: "
                                    f"{e.note}")
                self._sleep(delay)

    def startup(self) -> None:
        # S1, and the two ways it can fail are NOT the same event (T-197).
        # A boot-time double start (the watchdog and boot_recovery both firing
        # live_recovery.ps1) makes one healthy winner and one loser; the loser
        # used to write "FATAL ... human restart required" into the WINNER's
        # alerts.log - a false alarm that trains the operator to ignore the
        # real one. It now yields with a WARN. FATAL is kept for the case that
        # actually needs hands: a DEAD holder whose lock will not come off.
        status = self.lock.acquire_status()
        if status == LOCK_LIVE:
            pid = self.lock.holder_pid
            self._alert("warn",
                        f"уступаю живому pid {pid}: он держит "
                        f"{self.cfg.lock_path} (S1). Это дубль подъёма, "
                        f"полёт цел - выхожу тихо, рестарт человеком НЕ нужен")
            raise LiveHandover(pid, self.cfg.lock_path)
        if status != LOCK_ACQUIRED:
            raise LiveFatal("startup", 0,
                            f"{self.cfg.lock_path} (S1) is held by a DEAD "
                            f"process and cannot be reclaimed: "
                            f"{self.lock.error or 'write refused'}")
        self._preflight(allow_wait=False)

        payload = load_live_snapshot(self.cfg.snapshot_path)
        if payload is not None:
            try:
                self._pending_account_restore = restore_live_snapshot(
                    payload, self.short, self.long)
            except (KeyError, TypeError, ValueError, AttributeError, IndexError) as e:
                # A pickle that loads but is not the shape of ours (P7): the engines may be half-filled and the book
                # at the broker is real. Keep the file as evidence, stop with a [FATAL] line (the watchdog then does
                # not restart it), and let a human decide - never continue on a half-restored book.
                raise LiveFatal("startup", 0,
                                f"snapshot {self.cfg.snapshot_path} loads but cannot be restored "
                                f"({type(e).__name__}: {e}) - left untouched; restore it by hand or delete it")
            self._alert("info", "engine snapshot restored")
        else:
            snap = self._startup_book()
            if snap.positions or snap.pendings:
                for line in cold_adopt(self.short, self.long, snap):
                    self._alert("warn", f"cold adoption: {line}")
            else:
                self._alert("info", "no snapshot, empty book - starting flat")
        self._book_ready = True

        self._register_wal_proven()
        rh = getattr(self.broker, "restore_holds", None)
        if rh is not None:      # D9: a hold left open by the previous process stays a hold
            rh(read_records(self.cfg.wal_path))
        self._adopt_known_inflight()
        report = self.reconciler.poll()
        self._apply_reconcile(report)
        if self.dirty_levels:
            if report.clean:
                self._alert("info", f"{len(self.dirty_levels)} dirty level(s) "
                                    f"confirmed clean - re-fire allowed")
                self.dirty_levels.clear()
            else:
                self._freeze("dirty_levels",
                             "unresolved WAL levels with a non-clean reconcile")
        self.state = "running"
        self._alert("info", f"live driver up: {self.cfg.symbol} magic {self.cfg.magic} "
                            f"account {self.cfg.login}")

    # --------------------------------------------------------- health (§D) ---

    def _poll_health(self) -> bool:
        """Returns True when the tick loop may proceed this iteration."""
        term = self.mt5.terminal_info()
        if term is None:
            # throttled: an unattended outage used to write one WARN per
            # poll - 68k lines / 5MB per bot over the 9.5h blind window
            # of 2026-08-04, which is noise that HIDES the event it
            # reports. First line, then once a minute.
            now = self._clock()
            if now - self._ipc_warned_at >= 60.0:
                self._ipc_warned_at = now
                down = (f" for {now - self.terminal.down_since:.0f}s"
                        if self.terminal and self.terminal.down_since else "")
                self._alert("warn", f"terminal_info() is None - IPC down{down} "
                                    f"(WAIT, §F2)")
            self._was_connected = False
            if self.terminal is not None:
                self.terminal.note_down()
                note = self.terminal.heal()
                if note:
                    if note.startswith("GIVE UP"):
                        self._alert("fatal", note)
                    elif "re-attached" in note or "relaunched" in note:
                        self._alert("info", note)
                        self._resync_after_blind()
                        self._ipc_warned_at = 0.0
                    else:
                        self._alert("warn", note)
            return False
        if self.terminal is not None:
            self.terminal.note_ok()
        if not getattr(term, "connected", False):
            if self._was_connected:
                self._alert("warn", "trade server link down (WAIT) - "
                                    "no restart storm, waiting")
            self._was_connected = False
            return False
        if not self._was_connected:
            # reconnect: matrix §A header - rerun preflight, then reconcile
            self._was_connected = True
            self._alert("info", "reconnected - rerunning preflight")
            try:
                self._preflight(allow_wait=True)
            except LiveFatal:
                raise
            # P2 (29.09): the trade server may hand the missed window back
            # through copy_ticks_from; beyond the threshold it is not traded
            self._resync_after_blind()
        if not getattr(term, "trade_allowed", False):
            self._freeze("autotrading", "AutoTrading toggled off (10027 family)")
        else:
            self._unfreeze_auto("autotrading")
            # T-561 (06.10): the reconnect preflight can read a permission before the server has answered (a link blip froze two bots for hours);
            # the startup tag is cleared here the moment the permission holds. Only A4/A5: a real disable keeps the freeze, other tags are untouched.
            self._unfreeze_auto("preflight_A5")

        acc = self.mt5.account_info()
        if acc is not None:
            if int(getattr(acc, "login", 0) or 0) != self.cfg.login:
                raise LiveFatal("health", 0,
                                f"terminal switched accounts: {acc.login}")
            if getattr(acc, "trade_allowed", False) and getattr(acc, "trade_expert", True):
                self._unfreeze_auto("preflight_A4")
            ml = float(getattr(acc, "margin_level", 0.0) or 0.0)
            if 0.0 < ml < self.cfg.margin_warn_level \
                    and self._clock() - self._margin_alerted > 300:
                self._margin_alerted = self._clock()
                # row 14 (29.09.2026): AUDIBLE, not a file line - "alarm"
                # reaches the operator's channel but freezes nothing
                self._alert("alarm", f"MARGIN LOW: margin level {ml:.0f}% below "
                                     f"warn threshold "
                                     f"{self.cfg.margin_warn_level:.0f}%")
            bal = float(getattr(acc, "balance", 0.0) or 0.0)
            if self._last_balance is not None \
                    and abs(bal - self._last_balance) >= self.cfg.balance_jump_alert:
                self._alert("info", f"balance moved {self._last_balance:.2f} -> "
                                    f"{bal:.2f} (deals/swap/deposit - see history)")
            self._last_balance = bal

        sym = self.mt5.symbol_info(self.cfg.symbol)
        if sym is not None and getattr(sym, "trade_mode", TRADE_MODE_FULL) != TRADE_MODE_FULL:
            self._freeze("symbol_mode",
                         f"{self.cfg.symbol} trade_mode changed to "
                         f"{getattr(sym, 'trade_mode', None)!r} (10044 class)")
        else:
            self._unfreeze_auto("symbol_mode")
        return True

    def _resync_after_blind(self) -> None:
        """After the IPC comes back, decide what to do with the ticks that
        happened while we were blind. A tick that already passed cannot be
        traded: replaying a long gap would make the engine fire adds and
        basket closes whose trigger prices are hours old, while the broker
        fills every one of them at TODAY's price. Beyond
        cfg.tick_resync_gap_sec we therefore resume from the CURRENT tick -
        the same thing a bot restart does - and say so loudly. Short gaps
        (a blip, a reconnect) replay normally: that is genuine catch-up -
        except ticks older than cfg.first_tick_max_age_sec, which the
        stale-prefix guard in _fetch_new_ticks drops (P2, 29.09)."""
        if self._last_tick_msc is None:
            return
        gap = self._server_now() - self._last_tick_msc / 1000.0
        if gap <= self.cfg.tick_resync_gap_sec:
            return
        self._last_tick_msc = None
        self._alert("warn",
                    f"blind for {gap / 60.0:.0f} min - resuming from the "
                    f"current tick; the missed window is NOT replayed "
                    f"(those ticks could not have been traded)")

    # ---------------------------------------------------------- tick fetch ---

    # accepted server-minus-local offsets. Tick stamps run in the broker's
    # display TZ (2-3 h AHEAD of UTC on the reference broker). A stale
    # symbol_info_tick (closed market, symbol just added) can only pull the
    # estimate DOWN, so a negative or huge estimate is refused rather than
    # trusted: the offset then stays 0 (the pre-29.09 behaviour) and the
    # measurement is retried on the next fetch.
    _OFFSET_MIN_SEC = 0.0
    _OFFSET_MAX_SEC = 14 * 3600.0
    # class-level defaults: None until measured (see _server_now); a
    # refused measurement warns once and is retried on the next fetch
    server_offset_sec: float | None = None
    _offset_refused_warned = False
    # T-564 (06.10): the broker's server clock changes by an hour twice a year (summer time: BrokerR by the EU rule, Alfa-Forex by the US one). The offset above is measured
    # once per session, so at the first open after a change every batch looks an hour STALE (FATAL stale_feed on every bot of the broker at once) - or, the other way round,
    # the guard is silently an hour BLIND. The offset is therefore followed in exactly that situation (_follow_offset_shift), and nothing else ever moves it.
    _OFFSET_SHIFT_SEC = 3600.0        # the only shift followed: one hour ...
    _OFFSET_SHIFT_TOL_SEC = 900.0     # ... give or take the 15-minute grid the estimates are rounded to (a first measurement from a stale quote may sit a grid step off)
    _OFFSET_HOLD_SEC = 180.0          # a batch an hour off is HELD this long (not consumed, not a FATAL) while the terminal's quote is waited on to MOVE: BrokerR quotes a quiet cross every 15-55 s
                                      # at the open, the quietest of 16 observed openings waited 70 s for its second tick (scripts/t564_open_cadence.py, T564_open_cadence.txt); 180 s is 2.5 times that
    _OFFSET_SILENCE_MIN_SEC = 12 * 3600.0   # a broker changes its clock across a CLOSED market: no batch consumed for this long before the first one that looks an hour off.
                                            # An hour-old batch in an open market is a feed gap - the 27.08 class - never a clock change
    _OFFSET_WARN_EVERY_SEC = 1800.0   # a suspected shift that is not followed says why, once per this long
    _OFFSET_CHANGES_MAX = 4           # a clock that flips more often than this in one session is not summer time
    _offset_hold_since: float | None = None      # local clock when the current hold began
    _offset_hold_quote: tuple | None = None      # the quote stamp of the first read of the hold: movement is a different stamp in the SAME unit
    _offset_hold_last: float = 0.0               # local clock of the latest poll of the hold: a gap of a minute breaks the episode (a stalled loop is no proof)
    _OFFSET_HOLD_GAP_SEC = 60.0
    _offset_warn_clock: float | None = None
    _offset_changes = 0
    _consumed_clock: float | None = None         # local clock when a batch was last CONSUMED (stepped): the silence a clock change needs
    # T-529 (03.10): state of the stale-batch handling. Class defaults, because the tests (and
    # _fetch_new_ticks itself) must work on a driver built without __init__.
    _last_poll_clock: float | None = None       # when _fetch_new_ticks last ran: the gap tells a POLL pause from a FEED pause
    _stale_batches = 0                          # consecutive stale batches dropped (a fresh one resets it)
    _stale_warn_clock: float | None = None      # last stale-batch WARN, for the rate limit
    _STALE_WARN_EVERY_SEC = 30.0

    def _server_now(self) -> float:
        """The local clock expressed in SERVER time (P2b, 29.09): the stale
        guard and the blind-resync gap compare it with server-stamped ticks.
        The offset is measured once per session from symbol_info_tick vs the
        local clock, rounded to 15 minutes; T-564: and followed through a
        one-hour shift of the broker's clock (_follow_offset_shift)."""
        now = self._clock()
        if self.server_offset_sec is None:
            try:
                tick = self.mt5.symbol_info_tick(self.cfg.symbol)
                t = float(getattr(tick, "time", 0) or 0) if tick is not None else 0.0
            except Exception:   # a diagnostic read must never kill the loop
                t = 0.0
            if t > 0:
                est = round((t - now) / 900.0) * 900.0
                if self._OFFSET_MIN_SEC <= est <= self._OFFSET_MAX_SEC:
                    self.server_offset_sec = est
                    self._alert("info", f"server time offset {est / 3600.0:+.2f} h "
                                        f"(measured from {self.cfg.symbol} tick)")
                elif not self._offset_refused_warned:
                    self._offset_refused_warned = True
                    self._alert("warn", f"server time offset refused: {self.cfg.symbol} "
                                        f"tick is {(t - now) / 3600.0:+.2f} h off the "
                                        f"local clock (stale tick or broken clock) - "
                                        f"using 0 until a sane measurement")
        return now + (self.server_offset_sec or 0.0)

    def _offset_shift_suspected(self, age: float) -> bool:
        """T-564: the newest tick of a batch is about an hour off the local clock plus the measured offset, in EITHER direction (+3600 s: the autumn change, the batch
        looks stale; -3600 s: the spring change, it looks like it comes from the future)."""
        return (self.server_offset_sec is not None
                and abs(abs(age) - self._OFFSET_SHIFT_SEC) <= self._OFFSET_SHIFT_TOL_SEC)

    @staticmethod
    def _quote_stamp(tick) -> tuple | None:
        """(unit, value) of a quote's stamp - milliseconds when the terminal gives them, else seconds. Two stamps are compared only in the SAME unit."""
        try:
            if tick is None:
                return None
            msc = int(getattr(tick, "time_msc", 0) or 0)
            if msc > 0:
                return ("msc", msc)
            sec = int(float(getattr(tick, "time", 0) or 0))
            return ("sec", sec) if sec > 0 else None
        except Exception:                       # a diagnostic read must never kill the loop
            return None

    def _offset_declined(self, why: str) -> str:
        """T-564: a suspected shift that is NOT followed says so - once per _OFFSET_WARN_EVERY_SEC - because a silent failure leaves the bot FATAL (the autumn case) or the stale
        guard an hour blind (the spring case) with no word why. The episode ends here: what follows is a consumed batch (which restarts the silence clock) or the FATAL. Always 'no'."""
        now = self._clock()
        self._offset_hold_since = None
        if self._offset_warn_clock is None or not (0 <= now - self._offset_warn_clock < self._OFFSET_WARN_EVERY_SEC):
            self._offset_warn_clock = now
            self._alert("warn", f"server time offset change NOT followed: {why}")
        return "no"

    def _follow_offset_shift(self, age: float, newest_msc: int) -> str:
        """T-564: a batch whose newest tick is about an hour off the measured server offset. Returns 'adopted' (a LIVE quote proves the broker's clock moved by an hour and the
        offset follows: the caller judges the batch again), 'hold' (no proof yet: the batch is NOT consumed, the cursor stays, the quote is read once per poll for up to
        _OFFSET_HOLD_SEC) or 'no' (not a shift to follow: the caller judges as before, FATAL for a stale batch). A quote whose stamp MOVES between two reads (same unit) is live by
        definition - a proof that needs no clock; its stamp minus the local clock, on the 15-minute grid, is the offset. ADOPTED only when ALL of these hold: a closed market of
        at least _OFFSET_SILENCE_MIN_SEC precedes the batch; the new offset is a whole hour between 0 and 14 h; and it EXPLAINS the batch - judged with it the batch is fresh or a lag the grace
        tolerates, never an hour-old history (that also fixes the direction and the size of the shift: a stale-looking batch needs a lower offset, a future-looking one a higher); at most
        _OFFSET_CHANGES_MAX times per session. Never raises."""
        try:
            return self._follow_offset_shift_inner(age, newest_msc)
        except Exception as e:                  # a diagnostic read must never kill the loop
            return self._offset_declined(f"internal error {type(e).__name__}: {e}")

    def _follow_offset_shift_inner(self, age: float, newest_msc: int) -> str:
        now, old, sym = self._clock(), self.server_offset_sec, self.cfg.symbol
        if old is None:
            return "no"
        if self._offset_changes >= self._OFFSET_CHANGES_MAX:
            return self._offset_declined(f"{self._OFFSET_CHANGES_MAX} changes already followed in this session (a clock that flips this often is not summer time)")
        silence = None if self._consumed_clock is None else now - self._consumed_clock
        if silence is None or silence < self._OFFSET_SILENCE_MIN_SEC:
            return self._offset_declined(
                f"the newest tick of {sym} is {age:+.0f}s off, but no closed market precedes it (last batch consumed "
                f"{'never' if silence is None else f'{silence / 3600.0:.1f} h ago'}, a clock change needs {self._OFFSET_SILENCE_MIN_SEC / 3600.0:.0f} h): "
                f"an hour-old batch in an open market is a feed gap, not a clock change")
        tick = self.mt5.symbol_info_tick(sym)
        stamp = self._quote_stamp(tick)
        if self._offset_hold_since is None or not (0 <= now - self._offset_hold_last <= self._OFFSET_HOLD_GAP_SEC):      # a new episode (the clock stepped back, or the polls broke off for a minute)
            self._offset_hold_since, self._offset_hold_quote, self._offset_hold_last = now, stamp, now
            return "hold"
        self._offset_hold_last = now
        ref = self._offset_hold_quote
        if ref is None:
            self._offset_hold_quote = ref = stamp
        moved = stamp is not None and ref is not None and stamp[0] == ref[0] and stamp[1] != ref[1]
        if not moved:
            if now - self._offset_hold_since < self._OFFSET_HOLD_SEC:
                return "hold"
            return self._offset_declined(f"the {sym} quote did not move in {self._OFFSET_HOLD_SEC:.0f} s (a closed market or a dead feed): nothing to learn the broker's clock from")
        quote_t = stamp[1] / 1000.0 if stamp[0] == "msc" else float(stamp[1])
        est = round((quote_t - self._clock()) / 900.0) * 900.0
        if est == old:
            self._offset_hold_since = None
            return "no"                         # the offset is right: this batch really is an hour old - the caller's FATAL stands
        if est % 3600.0 != 0 or not (self._OFFSET_MIN_SEC <= est <= self._OFFSET_MAX_SEC):
            return self._offset_declined(f"a live {sym} quote implies {est / 3600.0:+.2f} h against the measured {old / 3600.0:+.2f} h - not a whole-hour offset between 0 and 14 h "
                                         f"(a broker's server clock), nothing is adopted")
        new_age = (self._clock() + est) - newest_msc / 1000.0
        ceiling = float(self.cfg.first_tick_max_age_sec)
        if not (-ceiling <= new_age <= float(getattr(self.cfg, "stale_batch_grace_sec", 0.0) or ceiling)):
            return self._offset_declined(f"the offset {est / 3600.0:+.2f} h from a live {sym} quote would still leave the batch {new_age:+.0f}s off (the wrong way or the wrong size for it) - "
                                         f"nothing is adopted")
        self.server_offset_sec = est
        self._offset_changes += 1
        self._offset_hold_since = None
        self._alert("warn", f"server time offset changed {old / 3600.0:+.2f} h -> {est / 3600.0:+.2f} h: a batch of {sym} looked an hour off after {silence / 3600.0:.0f} h of closed "
                            f"market and a LIVE quote confirms that the broker's clock moved (summer time); the stale guard judges ticks with the new offset from here on")
        return "adopted"

    def _feed_diag(self, gap: float | None) -> str:
        """The two facts that tell a FEED pause from a POLL pause (T-529, 03.10): seconds since this
        function last ran, and what the terminal says about its own link. A diagnostic must never raise."""
        try:
            term = self.mt5.terminal_info()
            if term is None:
                link = "terminal_info() is None"
            else:
                ping = getattr(term, "ping_last", None)
                link = f"connected={getattr(term, 'connected', '?')}"
                if isinstance(ping, (int, float)) and ping >= 0:
                    link += f", ping {float(ping) / 1000.0:.0f} ms"
        except Exception:
            link = "terminal_info unavailable"
        return f"since last poll {'n/a' if gap is None else f'{gap:.1f}s'}; terminal: {link}"

    def _fetch_new_ticks(self) -> int:
        """copy_ticks_from since the last seen time_msc; returns appended count."""
        now_c = self._clock()
        gap = None if self._last_poll_clock is None else now_c - self._last_poll_clock
        self._last_poll_clock = now_c
        server_now = self._server_now()
        if self._last_tick_msc is None:
            tick = self.mt5.symbol_info_tick(self.cfg.symbol)
            if tick is None:
                return 0
            seed = int(getattr(tick, "time_msc", 0)
                       or int(getattr(tick, "time", 0)) * 1000)
            # T-175, THE ROOT OF THE 27.08 INCIDENT. For a symbol only just
            # added to Market Watch, symbol_info_tick answers with whatever
            # STALE tick the terminal still holds - for EURCAD that was two
            # years old. Seeding the cursor there makes the very next
            # copy_ticks_from hand the engine the whole history, which it
            # then trades as if it were live: it asked to open at 1.4034
            # while the market stood at 1.616.
            # The silence is not the alarm here - the RESUMPTION is, which is
            # why 20 quiet minutes looked harmless right up until they were
            # not. A feed that cannot say "now" must not be traded on.
            # A stale seed is NOT by itself the danger - on a closed market
            # the last tick is legitimately hours old, and refusing to start
            # then (as the first cut of this guard did, 30.08) leaves the bot
            # down all weekend. What is dangerous is REPLAYING: consuming a
            # batch of ancient ticks as if they were live. So seed as before
            # and judge the BATCH below, at the point of consumption.
            self._last_tick_msc = seed
        frm = datetime.fromtimestamp((self._last_tick_msc + 1) / 1000.0, timezone.utc)
        ticks = self.mt5.copy_ticks_from(self.cfg.symbol, frm,
                                         self.tick_batch, COPY_TICKS_ALL)
        if ticks is None or len(ticks) == 0:
            return 0
        msc = np.asarray(ticks["time_msc"], dtype=np.int64)
        keep = msc > self._last_tick_msc
        if not keep.any():
            return 0
        msc = msc[keep]
        # T-175 guard, at the point of CONSUMPTION. On 27.08 the cursor was
        # seeded from a two-year-old tick and copy_ticks_from then handed the
        # engine history, which it traded as live: it asked to open at 1.4034
        # while the market stood at 1.616. A closed market simply returns no
        # ticks and never reaches here, so this refuses replay without
        # refusing weekends.
        newest_age = server_now - int(msc[-1]) / 1000.0
        if self._offset_shift_suspected(newest_age):
            verdict = self._follow_offset_shift(newest_age, int(msc[-1]))
            if verdict == "hold":
                return 0                                  # T-564: nothing is consumed while the broker's clock change is being confirmed; the cursor stays, the same batch comes again
            if verdict == "adopted":
                server_now = self._server_now()           # the broker's clock moved by an hour: this batch (and every later one) is judged with the new offset
                newest_age = server_now - int(msc[-1]) / 1000.0
        if newest_age > self.cfg.first_tick_max_age_sec:
            diag = self._feed_diag(gap)
            grace = float(getattr(self.cfg, "stale_batch_grace_sec", 0.0) or 0.0)
            if newest_age > grace:
                raise LiveFatal(
                    "stale_feed", 0,
                    f"newest fetched tick of {self.cfg.symbol} is "
                    f"{newest_age:.0f}s old (ceiling "
                    f"{self.cfg.first_tick_max_age_sec:.0f}s, grace {grace:.0f}s) - "
                    f"this batch is HISTORY, and trading it as live is exactly the "
                    f"27.08 incident (T-175). The book is not safe to act on. [{diag}]")
            # T-529 (03.10): between the ceiling and the grace the batch is a feed LAG
            # (02.10 22:26: seven bots got packs 60-62 s behind at once, two died FATAL
            # on a margin of 2 s and 0 s while five dropped the stale head and went on).
            # The whole batch is dropped - not stepped, not taped, the cursor moves past
            # it so it is not fetched again - and the bot waits for fresh ticks. Nothing
            # stale is ever traded; only the death is gone. Warnings are rate-limited.
            self._last_tick_msc = int(msc[-1])
            self._stale_batches += 1
            if self._stale_warn_clock is None or now_c - self._stale_warn_clock >= self._STALE_WARN_EVERY_SEC:
                self._stale_warn_clock = now_c
                self._alert("warn",
                            f"stale batch of {len(msc)} tick(s) of {self.cfg.symbol} dropped whole: "
                            f"the newest is {newest_age:.0f}s old (ceiling "
                            f"{self.cfg.first_tick_max_age_sec:.0f}s, grace {grace:.0f}s) - a feed "
                            f"lag, not history; not stepped, not taped, waiting for fresh ticks "
                            f"({self._stale_batches} stale batch(es) in a row so far) [{diag}]")
            return 0
        # P2 (29.09): the newest tick is fresh, but the batch may still carry
        # a stale PREFIX (a backlog handed back after a reconnect). Those
        # ticks could not have been traded - every fill books TODAY's price -
        # so they are dropped (not stepped, not taped), loudly.
        fresh = msc >= int((server_now - self.cfg.first_tick_max_age_sec) * 1000)
        if not fresh.all():
            n_stale = int((~fresh).sum())
            self._alert("warn",
                        f"{n_stale} stale tick(s) of {self.cfg.symbol} dropped "
                        f"from the head of a batch (older than "
                        f"{self.cfg.first_tick_max_age_sec:.0f}s) - the missed "
                        f"window is NOT replayed [{self._feed_diag(gap)}]")
            keep[np.flatnonzero(keep)[~fresh]] = False
            msc = msc[fresh]
        if self._stale_batches:
            self._alert("info", f"feed fresh again after {self._stale_batches} stale batch(es) dropped whole")
            self._stale_batches = 0
            self._stale_warn_clock = None
        times = msc.astype("datetime64[ms]").astype("datetime64[ns]")
        bids = np.asarray(ticks["bid"], dtype=np.float64)[keep]
        asks = np.asarray(ticks["ask"], dtype=np.float64)[keep]
        self._last_tick_msc = int(msc[-1])
        self._consumed_clock = now_c                      # T-564: a batch was CONSUMED now (a closed market is the silence after this)
        self._record_ticks(msc, bids, asks)
        before = self.feed.n
        self.feed.append(times, bids, asks)
        return self.feed.n - before

    def _record_ticks(self, msc, bids, asks) -> None:
        """Flight recorder / golden-replay tape (contract §7): every tick
        AS RECEIVED, appended to ticks.bin as little-endian
        (int64 time_msc, float64 bid, float64 ask) records - 24 bytes per
        tick, ~5MB/day on EURUSD.

        T-570: ticks.bin holds ONE DAY. When a tick belongs to a later day
        than the first tick of the file, the finished file moves to
        tape/ticks_YYYYMMDD[_N].bin (named by the day of its first tick) and
        the new day starts a fresh ticks.bin; a batch that crosses midnight
        is cut at it, so no tick is lost or written twice. Read back through
        scripts/tape_files.py (a LIST of files), never ticks.bin alone."""
        try:
            rec = np.empty(len(msc), dtype=[("msc", "<i8"), ("bid", "<f8"),
                                            ("ask", "<f8")])
            rec["msc"] = msc
            rec["bid"] = bids
            rec["ask"] = asks
            for seg in self._tape_segments(rec):
                self._tape_rotate_if_new_day(int(seg["msc"][0]) // self._DAY_MS)
                with open(self._ticks_path, "ab") as f:
                    f.write(seg.tobytes())
                if self._tape_day is None:
                    self._tape_day = self._tape_head_day()
        except OSError as e:
            self._freeze("disk", f"tick tape write failed: {e} (F5 class)")

    # T-570: the state of the day rotation. Class-level defaults, so that a driver built without __init__ (several tests do) still has them; they sit with the methods that use
    # them so that this patch does not depend on what else was added to the top of the class.
    _DAY_MS = 86_400_000
    _TAPE_DAY_NAME = re.compile(r"^ticks_(\d{8})(?:_(\d+))?\.bin(?:\.gz)?$")
    _tape_day = None              # the day (time_msc // _DAY_MS) of the FIRST tick of the active ticks.bin; None until it is read or the file is started
    _tape_rotate_alarmed = False  # a failing rotation is reported once, not on every batch
    _tape_clean_at = None         # monotonic time of the last retention pass (one pass an hour)

    def _tape_segments(self, rec) -> list:
        """The batch cut where the DAY of the next tick is later than the day of the previous one; an older tick inside the batch (out of order) stays where it is."""
        if len(rec) < 2:
            return [rec] if len(rec) else []
        cuts = np.flatnonzero(np.diff(rec["msc"] // self._DAY_MS) > 0) + 1
        return np.split(rec, cuts) if len(cuts) else [rec]

    def _tape_head_day(self):
        """The day of the first valid tick of the active ticks.bin, or None: no file, an empty one, or nothing valid in its first 256 records."""
        try:
            with open(self._ticks_path, "rb") as f:
                head = f.read(24 * 256)
        except OSError:
            return None
        n = len(head) // 24
        if n == 0:
            return None
        first = np.frombuffer(head, dtype=[("msc", "<i8"), ("bid", "<f8"), ("ask", "<f8")], count=n)
        ok = np.flatnonzero(first["msc"] > 0)
        return int(first["msc"][ok[0]]) // self._DAY_MS if len(ok) else None

    def _tape_rotate_if_new_day(self, day: int) -> None:
        if self._tape_day is not None and not os.path.exists(self._ticks_path):
            self._tape_day = None       # the file was moved or removed by someone else: the day is whatever the next append starts
        if self._tape_day is None:
            self._tape_day = self._tape_head_day()
        if self._tape_day is None or day <= self._tape_day:
            return          # no active file yet, or the batch belongs to the active day (or to an older one: out of order)
        self._tape_rotate(self._tape_day)

    def _tape_rotate(self, day: int) -> bool:
        """Move the finished active file to tape/ticks_<its day>[_N].bin. A failure (a reader holds the file open on Windows, a full disk) never stops the bot and loses no
        tick: the batch goes to the active file and the rotation is tried again with the next one; the first failure is reported once."""
        tape_dir = os.path.join(os.path.dirname(self._ticks_path), "tape")
        try:
            stamp = date.fromordinal(date(1970, 1, 1).toordinal() + int(day)).strftime("%Y%m%d")
            os.makedirs(tape_dir, exist_ok=True)
            name, n = "ticks_%s.bin" % stamp, 1
            while os.path.exists(os.path.join(tape_dir, name)) or os.path.exists(os.path.join(tape_dir, name + ".gz")):
                n += 1
                name = "ticks_%s_%d.bin" % (stamp, n)
            os.replace(self._ticks_path, os.path.join(tape_dir, name))
        except (OSError, ValueError, OverflowError) as e:
            if not self._tape_rotate_alarmed:
                self._tape_rotate_alarmed = True
                self._alert("warn", f"tick tape rotation failed ({e}): the day stays in ticks.bin and the rotation is retried with the next batch")
            return False
        self._tape_day = None
        if self._tape_rotate_alarmed:
            self._tape_rotate_alarmed = False
            self._alert("info", "tick tape rotation works again")
        return True

    def _tape_housekeeping(self) -> None:
        """Retention of the finished days (cfg.tape_retention_days; None keeps them all, as before T-570): once an hour the files of tape/ whose last write is older than that are
        removed, EXCEPT the newest two (after a long stop the days just before it are the ones an incident is read from). A file a reader holds open stays until the next pass."""
        keep_days = getattr(self.cfg, "tape_retention_days", None)
        if not keep_days or keep_days <= 0:
            return
        now = self._monotonic()
        if self._tape_clean_at is not None and now - self._tape_clean_at < 3600.0:
            return
        self._tape_clean_at = now
        try:
            tape_dir = os.path.join(os.path.dirname(self._ticks_path), "tape")
            found = []
            for n in os.listdir(tape_dir):
                m = self._TAPE_DAY_NAME.match(n)
                if m:
                    found.append((m.group(1), int(m.group(2) or 1), n))
            found.sort()
            cutoff = self._clock() - float(keep_days) * 86400.0
            gone = 0
            for _day, _seq, n in found[:-2]:
                p = os.path.join(tape_dir, n)
                try:
                    if os.path.getmtime(p) < cutoff:
                        os.remove(p)
                        gone += 1
                except OSError:
                    pass
            if gone:
                self._alert("info", f"tape retention: {gone} finished day file(s) older than {float(keep_days):g} days removed")
        except OSError:
            pass            # no tape/ yet, or it cannot be listed: nothing to clean this hour
        except Exception as e:      # housekeeping must never kill the loop
            self._alert("warn", f"tape retention failed: {e}")

    # ------------------------------------------------------------ policies ---

    def _apply_reconcile(self, report) -> None:
        self._adopt_runtime_proven()
        for line in report.injected:
            self._alert("info", f"reconcile: {line}")
        for line in report.alerts:
            # P5/row 14: a server stop-out is real money gone - it goes to the
            # AUDIBLE channel; SO1 (the engine continues) is unchanged
            if line.startswith("STOP-OUT"):
                self._alert("alarm", line)
            else:
                self._alert("warn", f"reconcile: {line}")
        for line in report.freeze:
            self._freeze("reconcile", line)

    def _apply_port_failures(self) -> None:
        for eng, side in ((self.short, "short"), (self.long, "long")):
            for op, refusal in eng.port_failures:
                r = refusal.reaction
                if r is Reaction.FREEZE and refusal.retcode != 0:
                    # retcode 0 = our own frozen-gate refusals: not news
                    self._freeze("port", f"{side}/{op}: retcode {refusal.retcode} "
                                         f"{refusal.note}")
                elif r is Reaction.WAIT:
                    if refusal.note.startswith((HOLD_SUPPRESSED, RATE_CAP_SUPPRESSED)):
                        continue    # T-620 local hold / cap refusal: no send, announced once by the broker
                    self._alert("info", f"{side}/{op}: WAIT ({refusal.retcode} "
                                        f"{refusal.note})")
                elif r is Reaction.RECALC:
                    if refusal.note.startswith(NO_MONEY_SUPPRESSED):
                        continue    # local P3 latch refusal: no send, not news
                    self._alert("info", f"{side}/{op}: RECALC ({refusal.retcode}) - "
                                        f"next reconcile pass trues up")
                    if refusal.retcode == 10019:
                        self._no_money_policy(side, op)
                elif r is Reaction.UNKNOWN:
                    self._freeze("port_unknown",
                                 f"{side}/{op}: UNKNOWN retcode {refusal.retcode}")
            eng.port_failures.clear()

    def _no_money_policy(self, side: str, op: str) -> None:
        """Matrix 10019: the level is already suppressed by the broker's
        latch; if margin_level is also below the warn threshold -> FREEZE."""
        v = self.broker.account()
        ml = 0.0 if v is None else float(v.margin_level)
        if 0.0 < ml < self.cfg.margin_warn_level:
            self._freeze("no_money", f"{side}/{op}: 10019 NO_MONEY with margin "
                                     f"level {ml:.0f}% < warn "
                                     f"{self.cfg.margin_warn_level:.0f}%")

    # ------------------------------------------------------------ stepping ---

    def _ensure_account(self) -> None:
        if self.acct is not None or self.feed.n == 0:
            return
        self.acct = BrokerFundsAccount(
            self.short, self.long, self.guards,
            deposit=(self._last_balance if self._last_balance is not None else 0.0),
            stop_out_level_percent=None,   # the REAL server does stop-outs (SO1)
            ledger_sweep=False, broker=self.broker)
        if self._pending_account_restore:
            self.acct.restore(self._pending_account_restore)
            self._pending_account_restore = None
            self._alert("info", "account state restored from snapshot")

    def _book_signature(self) -> tuple:
        return (len(self.long.orders), len(self.long.pending_stops),
                len(self.short.orders), len(self.short.pending_stops),
                len(self.long.cycles), len(self.short.cycles),
                round(self.long.realized_total + self.short.realized_total, 2))

    def _step_new_ticks(self) -> None:
        self._ensure_account()
        if self.acct is None:
            return
        before_sig = self._book_signature()
        first = self._cursor
        self.acct.refresh()
        n = self.feed.n
        while self._cursor < n:
            i = self._cursor
            # T-175: the graceful stop must not depend on how long this batch
            # is. On 27.08 both runaway legs ignored stop.flag for minutes
            # because the check lives once per outer loop and the batch was a
            # replayed tape; a hard kill was needed while they kept trading.
            every = max(1, int(self.cfg.stop_flag_every_ticks))
            if i and i % every == 0:
                self._check_stop_flag()
                if self._stop_requested:
                    return
            unknown0 = getattr(self.broker, "unknown_outcomes", 0)
            try:
                outcome = self.acct.tick_prelude(i)
                if outcome == _PRELUDE_STOP:      # unreachable with stop_out=None
                    raise LiveFatal("prelude", 0, "sim stop-out fired in live mode")
                if outcome == _PRELUDE_SKIP:
                    self._cursor = i + 1
                    continue
                nxt = self.short._step_tick(i)
                if nxt != i + 1:
                    raise LiveFatal("lockstep", 0, f"short stepped {i}->{nxt}")
                nxt = self.long._step_tick(i)
                if nxt != i + 1:
                    raise LiveFatal("lockstep", 0, f"long stepped {i}->{nxt}")
                self._cursor = i + 1
                # 29.09 review, probe P10: a send whose outcome was UNKNOWN
                # this tick - the engine must not decide again inside the
                # batch before a reconciliation pass has seen the book; the
                # rest of the batch is stepped by the next loop_once.
                if getattr(self.broker, "unknown_outcomes", 0) != unknown0:
                    self._alert("warn", f"unknown order outcome at tick {i} - "
                                        f"batch halted until the next reconcile")
                    break
            except LivePartialClose as e:
                self._alert("warn", f"partial basket close: {e} - reconciling")
                report = self.reconciler.poll()
                self._apply_reconcile(report)
                self._cursor = i + 1   # the close re-fires on a later tick

        # decision timeline for post-flight analysis: one line per batch
        # that CHANGED the book (order/rung/cycle counts or realized)
        after_sig = self._book_signature()
        if after_sig != before_sig:
            lo, lp, so, sp, lc, sc, realized = after_sig
            self._alert("info",
                        f"stepped {self._cursor - first} tick(s): "
                        f"long {lo}o/{lp}p ({lc} cycles), "
                        f"short {so}o/{sp}p ({sc} cycles), realized {realized}")

    def _tp_levels(self) -> tuple[float, float]:
        """Current basket TP price per side (0.0 = side has no basket).
        Reference price only matters right after a mutation (the value is
        cached on the basket version), so the last seen close-side price
        is exactly what the engine itself would use."""
        out = []
        for eng in (self.long, self.short):
            i = min(self._cursor, self.feed.n) - 1
            if not eng.orders or i < 0:
                out.append(0.0)
                continue
            px = self.feed._bids[i] if eng.is_buy else self.feed._asks[i]
            out.append(float(eng._tp_price(float(px))))
        return out[0], out[1]

    def _maybe_informer(self) -> None:
        """Bridge file for the NevodInformer chart EA (user request
        03.08: draw the basket TP lines, which live client-side in the
        engine and are invisible in the account book). Written only when
        the values change; atomic replace; a locked target (the EA holds
        it open for a moment each second) just retries next loop."""
        path = self.cfg.informer_path
        if not path:
            return
        long_tp, short_tp = self._tp_levels()
        sig = (round(long_tp, 10), round(short_tp, 10),
               bool(self.broker.frozen_reasons))
        if sig == self._last_informer:
            return
        try:
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="ascii") as f:
                f.write(f"long_tp={long_tp:.10g}\n"
                        f"short_tp={short_tp:.10g}\n"
                        f"frozen={1 if self.broker.frozen_reasons else 0}\n"
                        f"updated={self._clock():.0f}\n")
            os.replace(tmp, path)
            self._last_informer = sig
        except OSError:
            pass

    def _maybe_compact(self, keep_last: int = 200_000, over: int = 400_000) -> None:
        if self.feed.n > over and keep_last >= self.feed.n - self._cursor:
            off = self.feed.compact(keep_last)
            self._cursor -= off
            if self.acct is not None:
                self.acct.cur_tick_idx = max(0, self.acct.cur_tick_idx - off)

    def _maybe_heartbeat(self) -> None:
        """Session pulse for post-flight analysis: proves the loop was
        alive and shows the book/funds trajectory even on quiet nights."""
        now = self._monotonic()
        if now - self._last_heartbeat < self.cfg.heartbeat_every_sec:
            return
        self._last_heartbeat = now
        lo, lp, so, sp, lc, sc, realized = self._book_signature()
        parts = [f"ticks={self.feed.n}", f"cursor={self._cursor}",
                 f"long={lo}o/{lp}p/{lc}c", f"short={so}o/{sp}p/{sc}c",
                 f"realized={realized}"]
        v = self.broker.account()
        if v is not None:
            parts.append(f"balance={v.balance:.2f} equity={v.equity:.2f} "
                         f"margin_free={v.margin_free:.2f}")
        if self.broker.frozen_reasons:
            parts.append(f"FROZEN={list(self.broker.frozen_reasons)}")
        if self._snapshot_refused:
            parts.append(f"SNAPSHOT_REFUSED_FOR={(now - (self._snapshot_refused_since or now)) / 60.0:.0f}min")
        if self.broker.stats:
            parts.append(f"port_stats={self.broker.stats}")
        self._alert("info", "heartbeat: " + " ".join(parts))
        self._dump_history()

    def _dump_history(self) -> None:
        """Periodic broker-history dump for the OFFLINE terminal-vs-bot
        cross-check (scripts/live_crosscheck.py). The bot is the only MT5
        IPC client on the box, so the checker must never query the bridge
        itself - it reads this file instead. Atomic replace; our magic only."""
        import json as _json
        try:
            orders, deals = self.broker.history_since(self._session_start)
            snap = self.broker.snapshot()
            payload = {
                "dumped_at": self._clock(),
                "session_start": self._session_start,
                "magic": self.cfg.magic,
                "deals": [
                    {"ticket": d.ticket, "position_id": getattr(d, "position_id", None),
                     "entry": getattr(d, "entry", None), "type": getattr(d, "type", None),
                     "volume": getattr(d, "volume", None), "price": getattr(d, "price", None),
                     "reason": getattr(d, "reason", None),
                     "comment": getattr(d, "comment", ""),
                     "time_msc": getattr(d, "time_msc", None)}
                    for d in deals if getattr(d, "magic", None) == self.cfg.magic
                ],
                "orders": [
                    {"ticket": o.ticket, "state": getattr(o, "state", None),
                     "type": getattr(o, "type", None),
                     "volume_initial": getattr(o, "volume_initial", None),
                     "price_open": getattr(o, "price_open", None),
                     "comment": getattr(o, "comment", ""),
                     "time_setup_msc": getattr(o, "time_setup_msc", None)}
                    for o in orders if getattr(o, "magic", None) == self.cfg.magic
                ],
                "book": {
                    "positions": [{"ticket": p.ticket, "is_buy": p.is_buy,
                                   "lot": p.lot, "price": p.open_price,
                                   "comment": p.comment}
                                  for p in snap.positions],
                    "pendings": [{"ticket": p.ticket, "is_buy_stop": p.is_buy_stop,
                                  "lot": p.lot, "price": p.price,
                                  "comment": p.comment}
                                 for p in snap.pendings],
                },
            }
            tmp = self._history_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                _json.dump(payload, f, ensure_ascii=False, default=float)
            os.replace(tmp, self._history_path)
        except Exception as e:   # diagnostics must never kill the loop
            self._alert("warn", f"history dump failed: {e}")

    def _check_stop_flag(self) -> None:
        """Out-of-process graceful stop: `New-Item bot_state/stop.flag` -
        the loop finishes its iteration, snapshots and releases the lock."""
        if os.path.exists(self._stop_flag):
            try:
                os.remove(self._stop_flag)
            except OSError:
                pass
            self._alert("info", "stop flag honored - shutting down gracefully")
            self.request_stop()

    def _maybe_snapshot(self) -> None:
        now = self._monotonic()
        if now - self._last_snapshot < self.cfg.snapshot_every_sec:
            return
        self._last_snapshot = now
        try:
            save_live_snapshot(self.cfg.snapshot_path, self.short, self.long,
                               self.acct, meta={"saved_at": self._clock(),
                                                "last_tick_msc": self._last_tick_msc})
        except SnapshotTooLarge as e:
            # not a disk fault: nothing is frozen, the previous snapshot stays; the operator is told when it starts and every SNAPSHOT_REFUSED_REPEAT_SEC while it lasts (T-569; the
            # independent review of 07.10 found the first version told him once per process and never again, even after the state fitted and grew back)
            if not self._snapshot_refused:
                self._snapshot_refused, self._snapshot_refused_since, self._snapshot_refused_alarm_at = True, now, now
                self._alert("alarm", f"snapshot refused: {e}")
            elif now - self._snapshot_refused_alarm_at >= SNAPSHOT_REFUSED_REPEAT_SEC:
                self._snapshot_refused_alarm_at = now
                self._alert("alarm", f"snapshot STILL refused after {(now - self._snapshot_refused_since) / 60.0:.0f} min: {e}")
        except OSError as e:
            self._freeze("disk", f"snapshot write failed: {e} (F5 class)")
        else:
            if self._snapshot_refused:
                self._alert("info", f"snapshot written again after {(now - self._snapshot_refused_since) / 60.0:.0f} min of refusals")
                self._snapshot_refused, self._snapshot_refused_since, self._snapshot_refused_alarm_at = False, None, None

    # ---------------------------------------------------------------- run ---

    def loop_once(self) -> None:
        """One full iteration - exposed for tests and for external pacing."""
        try:
            self._loop_once()
        except WalWriteError as e:
            # F5: trading without a journal is forbidden - FATAL with a line,
            # never an unhandled exception the watchdog restarts into (P6)
            raise LiveFatal("wal", 0, str(e)) from e
        if JOURNAL_FATAL_TAG in self.broker.frozen_reasons:
            raise LiveFatal("journal", 0,
                            self.broker.frozen_reasons[JOURNAL_FATAL_TAG])

    def _loop_once(self) -> None:
        self._check_stop_flag()
        if self._poll_health():
            appended = self._fetch_new_ticks()
            self._service_holds()
            report = self.reconciler.poll()
            self._apply_reconcile(report)
            self._apply_port_failures()
            if appended or self._cursor < self.feed.n:
                self._step_new_ticks()
                self._apply_port_failures()
                self._drain_broker_events()
            self._maybe_compact()
            self._maybe_snapshot()
            self._maybe_informer()
        else:
            # link down: keep the WAL/snapshot warm, nothing else to do
            self._maybe_snapshot()
        self._maybe_heartbeat()
        self._tape_housekeeping()

    def run(self, max_loops: int | None = None) -> str:
        """Blocking main loop. Returns the terminal state."""
        handover = False
        try:
            if self.state == "init":
                self.startup()
            loops = 0
            while not self._stop_requested:
                t0 = self._monotonic()
                self.loop_once()
                loops += 1
                if max_loops is not None and loops >= max_loops:
                    break
                spent = self._monotonic() - t0
                if spent < self.cfg.poll_interval_sec:
                    self._sleep(self.cfg.poll_interval_sec - spent)
            self.state = "stopped"
        except LiveHandover:
            # The duplicate steps aside. It must touch NOTHING the winner owns:
            # its own book is empty (startup died on the very first statement),
            # so the snapshot write below would overwrite the winner's live
            # book with a flat one - a real, if short, window of data loss that
            # the old FATAL path took every single boot.
            self.state = "yielded"
            handover = True
        except LiveFatal as e:
            self.state = "fatal"
            self._alert("fatal", f"FATAL: {e} - trading stopped, human restart required")
        finally:
            if handover:
                pass
            elif not self._book_ready:
                # startup died before the engines held the real book (P1/P7): the snapshot on disk is the only true
                # copy of it - leave it exactly as it was
                self._alert("warn", "snapshot NOT written: startup did not reach the restored book, "
                                    "the file on disk is kept as it was")
            else:
                try:
                    save_live_snapshot(self.cfg.snapshot_path, self.short, self.long,
                                       self.acct, meta={"saved_at": self._clock(),
                                                        "last_tick_msc": self._last_tick_msc,
                                                        "state": self.state})
                except SnapshotTooLarge as e:
                    self._alert("alarm", f"snapshot NOT written at shutdown: {e}")
                except OSError:
                    pass
            self.broker.wal.close()
            self.lock.release()
        return self.state
