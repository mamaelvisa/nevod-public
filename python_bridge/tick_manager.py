# -*- coding: utf-8 -*-
"""Tick Manager backend (docs/TICK_MANAGER_SPEC.md, user directive
2026-07-19). The GUI module (gui/server.py /api/tickman/*) and the
background freshness watcher are thin layers over this.

Responsibilities implemented here:
- managed-pairs registry per broker + freshness standard (default 21d);
- per-pair status: coverage, freshness, integrity SEGMENTS for the GUI
  bar (ok=green / hole=red / patched=yellow, each with duration and % of
  the pair's whole range), red-cross state with reason;
- the serial update pipeline: top_up -> integrity -> decoy-EA retry ->
  red cross; recheck; M1 repair delegation (existing patch flow);
- assert_ready(): the universal consumer gate (spec §7) - coverage +
  freshness + unrepaired-defect verdict for a requested test window.

NOT here (later steps, spec): porting repaired ticks into MT5 as native
(custom-symbols spike), the multi-broker union filtering of catalog
consumers (needs the broker menu wired through the GUI first)."""

from __future__ import annotations

import json
import os
import queue
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta

import pandas as pd

from . import tick_cache

_CONFIG_NAME = "manager_config.json"
_STATE_NAME = "manager_state.json"

# self-cleaning thresholds (2026-07-27, user directive): see pair_status
_UPDATING_HEARTBEAT_MIN = 10   # updating with no progress heartbeat = orphaned op
_PROGRESS_TTL_MIN = 45         # idle progress lines older than this are wiped
_TRANSIENT_RED_TTL_H = 6       # connection-class red_cross auto-expires
_TRANSIENT_RED_PATTERNS = ("ipc", "-10004", "-10001", "таймаут", "timeout",
                           "connection", "не принята", "reconnect")
DEFAULT_FRESHNESS_DAYS = 21  # «не старше 3 недель» - the current standard

_lock = threading.Lock()


# ------------------------------------------------------------------ config

def _config_path(cache_dir: str = tick_cache._DEFAULT_CACHE_DIR) -> str:
    return os.path.join(cache_dir, _CONFIG_NAME)


def _state_path(cache_dir: str = tick_cache._DEFAULT_CACHE_DIR) -> str:
    return os.path.join(cache_dir, _STATE_NAME)


def load_config(cache_dir: str = tick_cache._DEFAULT_CACHE_DIR) -> dict:
    """{brokers: {name: {pairs: [...], freshness_days: int}},
        active_brokers: [name]} - created on first use with the default
    broker and every symbol that already has cached ticks."""
    p = _config_path(cache_dir)
    if os.path.exists(p):
        return json.load(open(p, encoding="utf-8"))
    broker = tick_cache.get_active_broker()
    cfg = {"brokers": {broker: {"pairs": sorted(tick_cache.cached_symbols(cache_dir)),
                                 "freshness_days": DEFAULT_FRESHNESS_DAYS}},
           "active_brokers": [broker]}
    save_config(cfg, cache_dir)
    return cfg


def save_config(cfg: dict, cache_dir: str = tick_cache._DEFAULT_CACHE_DIR) -> None:
    tmp = _config_path(cache_dir) + ".tmp"
    json.dump(cfg, open(tmp, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    os.replace(tmp, _config_path(cache_dir))


def _load_state(cache_dir) -> dict:
    p = _state_path(cache_dir)
    if os.path.exists(p):
        # explicit close (2026-07-26 WinError 5): a GC-closed handle from a
        # concurrent status poll kept the file open long enough for another
        # thread's os.replace to hit a Windows sharing violation
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return {"pairs": {}}  # symbol -> {"red_cross": str reason | None, "updating": bool, ...}


def _save_state(st: dict, cache_dir) -> None:
    tmp = _state_path(cache_dir) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, indent=1, ensure_ascii=False)
    # Windows: os.replace fails with a SHARING VIOLATION (WinError 5) while
    # any reader still holds the target open - with second-cadence GUI polls
    # that is a real, observed race (2026-07-26: an enqueue 500'd on it).
    # The window is milliseconds; a short retry ladder absorbs it.
    for attempt in range(5):
        try:
            os.replace(tmp, _state_path(cache_dir))
            return
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.05 * (attempt + 1))


# ------------------------------------------------------------------ status

@dataclass
class Segment:
    kind: str          # "hole" | "patched"
    start: str
    end: str
    hours: float
    pct: float         # of the pair's full covered range, for bar scaling
    offset_pct: float  # left edge position on the bar, 0..100


@dataclass
class PairStatus:
    symbol: str
    broker: str
    covered_from: str | None = None
    covered_to: str | None = None
    age_days: float | None = None
    fresh: bool = False
    segments: list = field(default_factory=list)
    bad_data_percent: float | None = None
    verified: bool = False
    checksum: str | None = None
    verdict: str = "unknown"   # green | stale | defects | red_cross | no_data | updating
    reason: str = ""
    progress: str = ""         # одна строка хода работ под строкой пары (user, 2026-07-19)
    density: dict | None = None  # density_verdict vs the broker-truth registry
                                 # (2026-07-26 thin-data gate) - GUI badge
    resolution: str | None = None  # 'ms' | 's' | 'mixed' - the cache standard
                                   # is true-ms ticks (2026-07-27); s/mixed =
                                   # legacy awaiting redownload_ms.py
    redownloading: bool = False    # entries renamed aside (*.legacy_s) - an
                                   # ms re-download for this symbol is in
                                   # flight; 'no_data' with this flag set is
                                   # transient, not a real data loss


# density verdicts can be EXPENSIVE on a first computation (a cold multi-year
# entry means a big parquet time-column read) and the GUI polls status every
# few seconds - so: cache per (symbol, entry path) invalidated by the entry's
# AND the registry's mtimes, and the FIRST computation runs in a background
# thread (pair_status returns density=None until it lands; the badge simply
# appears a poll or two later). A status poll must never block on ticks.
_density_cache: dict = {}
_density_inflight: set = set()


def _density_cached(symbol: str, path: str, d_from: datetime, d_to: datetime,
                    cache_dir: str) -> dict | None:
    try:
        key = (symbol, path)
        reg_p = tick_cache._density_registry_path(cache_dir)
        stamp = (os.path.getmtime(path) if os.path.exists(path) else 0,
                 os.path.getmtime(reg_p) if os.path.exists(reg_p) else 0)
        hit = _density_cache.get(key)
        if hit and hit[0] == stamp:
            return hit[1]
        with _lock:
            if key in _density_inflight:
                return hit[1] if hit else None   # stale value (or nothing) while recomputing
            _density_inflight.add(key)

        def _compute():
            try:
                dv = tick_cache.density_verdict(symbol, d_from, d_to, cache_dir)
                _density_cache[key] = (stamp, dv)
            except Exception:  # noqa: BLE001
                pass
            finally:
                with _lock:
                    _density_inflight.discard(key)

        threading.Thread(target=_compute, daemon=True,
                         name=f"density-{symbol}").start()
        return hit[1] if hit else None
    except Exception:  # noqa: BLE001 - a status poll must never crash on this
        return None


def _widest_entry(symbol: str, cache_dir: str):
    """(path, date_from, date_to) of the LONGEST cached window for the
    symbol in the active broker's dir, or None."""
    import re
    bdir = tick_cache.broker_cache_dir(cache_dir)
    pat = re.compile(rf"^{re.escape(symbol)}_(\d{{4}}-\d\d-\d\d)_(\d{{4}}-\d\d-\d\d)_[0-9a-f]+\.parquet$")
    best = None
    if not os.path.isdir(bdir):
        return None
    for name in os.listdir(bdir):
        m = pat.match(name)
        if not m:
            continue
        a, b = datetime.fromisoformat(m.group(1)), datetime.fromisoformat(m.group(2))
        if best is None or (b - a) > (best[2] - best[1]):
            best = (os.path.join(bdir, name), a, b)
    return best


def pair_status(symbol: str, cache_dir: str = tick_cache._DEFAULT_CACHE_DIR,
                freshness_days: int = DEFAULT_FRESHNESS_DAYS,
                now: datetime | None = None) -> PairStatus:
    broker = tick_cache.get_active_broker()
    st = PairStatus(symbol=symbol, broker=broker)
    import glob as _glob
    st.redownloading = bool(_glob.glob(os.path.join(cache_dir, f"{symbol}_*.parquet.legacy_s")))
    entry = _widest_entry(symbol, cache_dir)
    if entry is None:
        if st.redownloading:
            st.verdict, st.reason = "updating", ("файлы отложены в .legacy_s - идёт перекачка "
                                                 "в ms-разрешении (redownload_ms), это не потеря данных")
        else:
            st.verdict, st.reason = "no_data", "нет закэшированных тиков у этого брокера"
        return st
    path, d_from, d_to = entry
    mgr_state = _load_state(cache_dir).get("pairs", {}).get(symbol, {})

    st.covered_from, st.covered_to = d_from.date().isoformat(), d_to.date().isoformat()
    now = now or datetime.now()
    st.age_days = round((now - d_to).total_seconds() / 86400.0, 1)
    st.fresh = st.age_days <= freshness_days
    # thin-data verdict for the GUI badge (the WORKER gate is what actually
    # blocks runs - this only makes the state visible); mtime-cached, and only
    # meaningful for the root cache_dir where the registry lives
    st.density = _density_cached(symbol, path, d_from, d_to, cache_dir)
    try:
        st.resolution = tick_cache.entry_resolution(path)
    except Exception:  # noqa: BLE001 - a probe hiccup must not blank the GUI row
        st.resolution = None

    quality = {}
    qp = path + ".quality.json"
    if os.path.exists(qp):
        quality = json.load(open(qp, encoding="utf-8"))
    st.bad_data_percent = quality.get("bad_data_percent")
    st.verified = bool(quality.get("verified"))
    total_sec = max((d_to - d_from).total_seconds(), 1.0)

    def seg(kind, a, b):
        a_ts, b_ts = pd.Timestamp(a), pd.Timestamp(b)
        dur = (b_ts - a_ts).total_seconds()
        return Segment(kind=kind, start=str(a), end=str(b),
                       hours=round(dur / 3600.0, 2),
                       pct=round(100.0 * dur / total_sec, 3),
                       offset_pct=round(100.0 * (a_ts - pd.Timestamp(d_from)).total_seconds() / total_sec, 3))

    holes = [g for g in quality.get("gaps", [])]
    for g in holes:
        st.segments.append(asdict(seg("hole", g["start"], g["end"])))
    for p_ in quality.get("synthetic_patches", []):
        st.segments.append(asdict(seg("patched", p_["start"], p_["end"])))

    # genuine market holiday closures (Christmas/New-Year, incl. the Fri-
    # before-holiday starts the stored +-1-day tag misses) are NOT defects:
    # they have no ticks by nature, nothing can fill them, so they must not
    # drive a red "defects" verdict (2026-07-25). Drawn on the bar either way.
    fillable = [g for g in holes
                if not tick_cache.is_holiday_closure(g["start"], g.get("duration_hours", 0))]
    # --- self-cleaning of orphaned operation traces (2026-07-27) ---------
    def _age_min(ts):
        try:
            return (now - datetime.fromisoformat(ts)).total_seconds() / 60.0
        except (TypeError, ValueError):
            return None  # legacy record without a stamp - treat as stale

    if mgr_state.get("updating"):
        hb = _age_min(mgr_state.get("progress_at") or mgr_state.get("updating_since"))
        if hb is None or hb > _UPDATING_HEARTBEAT_MIN:
            # the op's process died without unwinding (daemon kill, power) -
            # a live op refreshes progress every poll (~15s)
            mgr_state = dict(mgr_state)
            mgr_state["updating"] = False
            _set_pair_state(cache_dir, symbol, updating=False,
                            progress="операция прервана без завершения - снято автоматически")
    if mgr_state.get("progress") and not mgr_state.get("updating"):
        pa = _age_min(mgr_state.get("progress_at"))
        if pa is None or pa > _PROGRESS_TTL_MIN:
            mgr_state = dict(mgr_state)
            mgr_state["progress"] = ""
            _set_pair_state(cache_dir, symbol, progress="", progress_at=None)
    rc = mgr_state.get("red_cross")
    if rc and any(p in str(rc).lower() for p in _TRANSIENT_RED_PATTERNS):
        ra = _age_min(mgr_state.get("red_cross_at"))
        if ra is None or ra > _TRANSIENT_RED_TTL_H * 60:
            # connection-class failures are self-healing infrastructure
            # noise, not a data verdict - expire them; genuine data errors
            # (no base window, validation) persist until the next op
            mgr_state = dict(mgr_state)
            mgr_state["red_cross"] = None
            _set_pair_state(cache_dir, symbol, red_cross=None, red_cross_at=None)

    st.progress = mgr_state.get("progress", "")
    if mgr_state.get("updating"):
        st.verdict, st.reason = "updating", "обновление в процессе"
    elif st.redownloading:
        # an EXTERNAL ms re-download is in flight (entries set aside as
        # .legacy_s) - it is the authoritative current activity; a stale
        # red_cross from an old failed queue op must not mask it
        st.verdict, st.reason = "updating", "перекачка в ms-разрешении (redownload_ms) в процессе"
    elif mgr_state.get("red_cross"):
        st.verdict, st.reason = "red_cross", mgr_state["red_cross"]
    elif fillable and not st.verified:
        # verified=True means a human reviewed the remaining holes via
        # tick_cache.mark_verified (e.g. XAUUSD's genuine holiday closures)
        # - they stay drawn red on the bar but stop blocking the verdict
        st.verdict = "defects"
        st.reason = f"{len(fillable)} дыр(ы) в тиках - требуется докачка или починка из M1"
    elif not st.fresh:
        st.verdict = "stale"
        st.reason = f"тики устарели на {st.age_days:.0f} дн (стандарт {freshness_days})"
    else:
        st.verdict = "green"
        try:
            st.checksum = tick_cache.window_checksum(symbol, d_from, d_to, cache_dir)
        except Exception:  # noqa: BLE001
            st.checksum = None
    return st


def status_all(cache_dir: str = tick_cache._DEFAULT_CACHE_DIR) -> list[dict]:
    cfg = load_config(cache_dir)
    broker = tick_cache.get_active_broker()
    b = cfg["brokers"].get(broker, {"pairs": [], "freshness_days": DEFAULT_FRESHNESS_DAYS})
    return [asdict(pair_status(s, cache_dir, b.get("freshness_days", DEFAULT_FRESHNESS_DAYS)))
            for s in b.get("pairs", [])]


# ------------------------------------------------------------------ update

def _set_pair_state(cache_dir: str, symbol: str, **kw) -> None:
    # auto-timestamps (2026-07-27 self-cleaning, user: "зависшие пробы
    # закачек должны очищаться самостоятельно"): every progress/red_cross/
    # updating write records WHEN, so pair_status can expire orphans -
    # a dead daemon's updating=True, yesterday's "ошибка докачки" progress
    # line, a transient IPC red_cross - instead of showing them forever
    now = datetime.now().isoformat(timespec="seconds")
    if kw.get("progress"):
        kw.setdefault("progress_at", now)
    if kw.get("red_cross"):
        kw.setdefault("red_cross_at", now)
    if kw.get("updating"):
        kw.setdefault("updating_since", now)
    with _lock:
        st = _load_state(cache_dir)
        st.setdefault("pairs", {}).setdefault(symbol, {}).update(kw)
        _save_state(st, cache_dir)


# ---- cooperative cancellation (2026-07-25, user: per-ticker "Остановить") --
# A running update/decoy op is a daemon thread deep in MT5 poll loops; we
# can't kill it safely, so we cancel COOPERATIVELY: request_stop() sets a
# per-symbol flag, and the progress callback (fired every poll/chunk, ~15s)
# raises UpdateCancelled, which unwinds the fetch cleanly. UpdateCancelled is
# a BaseException so ordinary `except Exception` blocks (in repair_window_
# holes, mt5_feed's cold-retry, etc.) do NOT swallow it - only the op's own
# top-level handler catches it and marks the pair "остановлено".
_cancel_flags: set = set()


# ------------------------------------------------- terminal task queue
# The terminal is ONE shared resource, and PARALLEL IPC fetches are the
# documented §5.9 tick-thinning class (year_verify phase_conv: "never two
# parallel IPC fetch processes"). Until 2026-07-26 every GUI «Обновить»/
# «⤓ история»/decoy click spawned a raw thread - N clicks = N concurrent
# copy_ticks_range streams into one terminal (the user observed MT5's own
# undocumented ~3-stream ceiling; ours should be ONE). This FIFO serializes
# every terminal-touching tickman operation: clicks enqueue instantly, the
# single worker drains them one at a time, the row's progress line shows
# the queue position, and «Остановить» removes a queued item before it runs.

_terminal_queue: "queue.Queue[tuple[str, str, dict, str]]" = queue.Queue()
_queued_keys: set = set()          # (kind, symbol) pending - dedupe re-clicks
_queue_thread: threading.Thread | None = None


def _kind_runner(kind: str, symbol: str, params: dict, cache_dir: str) -> None:
    """Kind -> callable dispatch. Kinds are SERIALIZABLE (no closures) so the
    queue can persist across server restarts (2026-07-26: two GUI restarts in
    one day silently dropped every queued task - the user's 'менеджер так ни
    одну задачу и не выполнил')."""
    if kind == "обновление":
        update_pair(symbol, cache_dir)
    elif kind == "псевдобот":
        decoy_backfill(symbol, cache_dir)
    elif kind == "докачка истории":
        backfill_history(symbol, datetime.fromisoformat(params["from"]), cache_dir)
    else:
        raise ValueError(f"unknown terminal task kind: {kind!r}")


def _journal_path(cache_dir: str) -> str:
    return os.path.join(cache_dir, "terminal_queue.json")


def _journal_write(entries: list, cache_dir: str) -> None:
    tmp = _journal_path(cache_dir) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(entries, f, ensure_ascii=False, indent=1)
    for attempt in range(5):   # same WinError-5 ladder as _save_state
        try:
            os.replace(tmp, _journal_path(cache_dir))
            return
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.05 * (attempt + 1))


def _journal_load(cache_dir: str) -> list:
    try:
        with open(_journal_path(cache_dir), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def _journal_remove(kind: str, symbol: str, cache_dir: str) -> None:
    with _lock:
        entries = [e for e in _journal_load(cache_dir)
                   if not (e.get("kind") == kind and e.get("symbol") == symbol)]
        try:
            _journal_write(entries, cache_dir)
        except Exception:  # noqa: BLE001 - journal upkeep must not kill the queue
            pass


def _ensure_queue_worker() -> None:
    global _queue_thread
    with _lock:
        if _queue_thread is None or not _queue_thread.is_alive():
            _queue_thread = threading.Thread(target=_queue_loop, daemon=True,
                                             name="tickman-terminal-queue")
            _queue_thread.start()


def _wait_for_terminal(kind: str, symbol: str, cache_dir: str) -> bool:
    """Cross-process terminal arbitration (2026-07-26): a live MT5 Tester
    pass owns the terminal - a tickman fetch alongside it is the parallel-
    IPC risk class AND was being sequenced BY HAND all day (the operator
    cancelling the queue to free the terminal, re-enqueueing after). The
    queue now yields automatically: while the Tester journal is fresh, the
    task WAITS (progress line says so), polling every 60s. Returns False if
    the user cancels while waiting."""
    from python_bridge import mt5_feed
    waited = False
    while mt5_feed._tester_pass_active():
        waited = True
        if symbol in _cancel_flags:
            return False
        _set_pair_state(cache_dir, symbol, updating=True, red_cross=None,
                        progress=f"жду терминал (идёт пасс тестера): {kind}")
        time.sleep(60.0)
    if waited:
        _set_pair_state(cache_dir, symbol, progress=f"терминал свободен - запускаю: {kind}")
    return True


def _queue_loop() -> None:
    while True:
        kind, symbol, params, cache_dir = _terminal_queue.get()
        with _lock:
            _queued_keys.discard((kind, symbol))
        try:
            if symbol in _cancel_flags or not _wait_for_terminal(kind, symbol, cache_dir):
                # user pressed Stop while queued/waiting - never even starts
                _cancel_flags.discard(symbol)
                _set_pair_state(cache_dir, symbol, updating=False, red_cross=None,
                                progress="снято из очереди пользователем")
                continue
            _kind_runner(kind, symbol, params, cache_dir)
        except Exception as e:  # noqa: BLE001 - one broken task must not kill the queue
            _set_pair_state(cache_dir, symbol, updating=False,
                            red_cross=f"задача '{kind}' упала: {type(e).__name__}: {e}",
                            progress="ошибка задачи из очереди")
        finally:
            _journal_remove(kind, symbol, cache_dir)
            _terminal_queue.task_done()


def enqueue_terminal_task(kind: str, symbol: str, params: dict | None = None,
                          cache_dir: str = tick_cache._DEFAULT_CACHE_DIR,
                          _journal: bool = True) -> bool:
    """Queue a terminal-touching op ('обновление' / 'псевдобот' / 'докачка
    истории' + params={'from': 'YYYY-MM-DD'}). Returns False on a duplicate
    (same kind+symbol already waiting) so a double-click is a no-op, True
    when queued. Guarantees: ONE fetch at a time; survives a server restart
    (journaled, restore_queue()); yields to a live Tester pass."""
    params = params or {}
    key = (kind, symbol)
    with _lock:
        if key in _queued_keys:
            return False
        _queued_keys.add(key)
    try:
        pos = _terminal_queue.qsize() + 1
        _set_pair_state(cache_dir, symbol, updating=True, red_cross=None,
                        progress=f"в очереди к терминалу: {kind}, позиция ~{pos}")
        if _journal:
            with _lock:
                entries = _journal_load(cache_dir)
                entries.append({"kind": kind, "symbol": symbol, "params": params})
                _journal_write(entries, cache_dir)
        _terminal_queue.put((kind, symbol, params, cache_dir))
    except Exception:
        # NEVER leak the dedupe key (2026-07-26: a transient WinError 5 in
        # the state write left ('докачка истории','EURCHF') stuck forever -
        # every retry answered queued:false with nothing actually queued)
        with _lock:
            _queued_keys.discard(key)
        raise
    _ensure_queue_worker()
    return True


def restore_queue(cache_dir: str = tick_cache._DEFAULT_CACHE_DIR) -> int:
    """Re-enqueue every journaled task that never completed (server restart
    recovery). Called at GUI-server startup. Returns how many were restored."""
    n = 0
    for e in _journal_load(cache_dir):
        try:
            if enqueue_terminal_task(e["kind"], e["symbol"], e.get("params") or {},
                                     cache_dir, _journal=False):
                n += 1
        except Exception:  # noqa: BLE001 - a bad entry must not block the rest
            continue
    return n


class UpdateCancelled(BaseException):
    """Raised inside a running update/decoy op when the user pressed Stop."""


def request_stop(symbol: str, cache_dir: str = tick_cache._DEFAULT_CACHE_DIR) -> None:
    """Stop a running op AND immediately clear the pair's 'updating' display.
    The flag cancels a LIVE op at its next poll (~15s); clearing 'updating'
    now also dismisses an ORPHANED 'updating' (a state left behind by a thread
    the previous server process was killed with - no live thread reads the flag
    then, so without this the pair would show 'качается' forever)."""
    _cancel_flags.add(symbol)
    _set_pair_state(cache_dir, symbol, updating=False, progress="остановлено пользователем")


def _check_cancel(symbol: str) -> None:
    if symbol in _cancel_flags:
        raise UpdateCancelled()


def _fillable_holes(segments: list) -> list:
    """Holes worth trying to fill: real gaps, NOT genuine market holiday
    closures. A Christmas/New-Year closure has no ticks (market shut), so
    top_up/decoy can never fill it - counting it as a fillable defect makes
    the pipeline chase 0 ticks forever and then red-cross a non-problem
    (2026-07-25, AUDCHF). tick_cache.is_holiday_closure checks the calendar
    live, so a stale untagged stored gap is still recognized."""
    return [s for s in segments if s["kind"] == "hole"
            and not tick_cache.is_holiday_closure(s["start"], s.get("hours", 0))]


def reconcile_orphans(cache_dir: str = tick_cache._DEFAULT_CACHE_DIR) -> list:
    """Clear 'updating' flags left over from update/decoy threads the previous
    server process was killed with - NO such thread survives a process restart,
    so any 'updating' seen at startup is an orphan (else the pair shows a fake
    'качается' with no live download behind it). Called once at server start.
    Returns the symbols it reset."""
    with _lock:
        st = _load_state(cache_dir)
        reset = []
        for sym, d in (st.get("pairs") or {}).items():
            if d.get("updating"):
                d["updating"] = False
                d["progress"] = "прервано рестартом сервера"
                reset.append(sym)
        if reset:
            _save_state(st, cache_dir)
    return reset


def dispatch_decoy(symbol: str, date_from: datetime, date_to: datetime,
                    timeout_sec: int = 1200, log=print) -> bool:
    """The decoy-EA fallback (spec §4): a no-op tester pass over the range
    forces the TERMINAL to download the missing ticks from the broker (the
    mechanism flea_probe already proved on a full month). Returns True when
    the pass ran AND looks like the decoy actually ran (a no-op EA must
    report zero trades - a nonzero count means a foreign EA executed, the
    2026-07-19 fresh-.ex5-invisible-until-restart trap)."""
    from .optimize_supervisor_config import run_backtest_pass
    try:
        result = run_backtest_pass(
            seq=int(time.time() * 1000), ea_name="tick_decoy", symbol=symbol,
            timeframe="H1", date_from=date_from, date_to=date_to,
            replay_file_name="unused.jsonl", deposit=10000.0, currency="USD",
            leverage=500, model=4, timeout_sec=timeout_sec, raw_tester_inputs="")
    except Exception as e:  # noqa: BLE001
        log(f"[tickman] decoy dispatch failed: {e!r}")
        return False
    trades = result.get("trades")
    if trades not in (0, None):
        log(f"[tickman] decoy pass reported trades={trades} - a FOREIGN EA ran "
            f"(tick_decoy.ex5 not visible to the tester yet? restart the terminal)")
        return False
    # "See OOS" (2026-07-25): surface the Tester's OWN real-tick view of the
    # span. NOTE this reflects the PRE-fill state (the decoy runs precisely
    # because ticks were missing), so it is diagnostics, not the verify gate -
    # the gate stays on the post-fetch parquet in decoy_backfill. But it tells
    # us whether the broker even HAS real ticks here: a whole real-tick-less day
    # that survives means "broker has no ticks", not "download not provoked yet".
    cov = result.get("tick_coverage")
    if cov and not cov.get("ok"):
        log(f"[tickman] {symbol}: тестер видит на участке {cov.get('window')} нехватку реальных "
            f"тиков: {cov.get('absent_minutes')} мин / {cov.get('absent_whole_days')} целых дней "
            f"(шёл на синтетике). Если это переживёт докачку - у брокера реально нет тиков тут.")
    return True


def update_pair(symbol: str, cache_dir: str = tick_cache._DEFAULT_CACHE_DIR,
                target_to: datetime | None = None, log=print) -> dict:
    """The serial per-pair pipeline (spec §5): top_up (fetch tail + splice
    + integrity re-check are ONE existing operation) -> on remaining holes
    a decoy-EA attempt over the hole span -> top_up again -> on failure a
    RED CROSS with the exact reason. Returns the final pair status dict."""
    cfg = load_config(cache_dir)
    broker = tick_cache.get_active_broker()
    fresh_days = cfg["brokers"].get(broker, {}).get("freshness_days", DEFAULT_FRESHNESS_DAYS)
    entry = _widest_entry(symbol, cache_dir)
    if entry is None:
        _set_pair_state(cache_dir, symbol, red_cross="нет базового окна тиков - нужна первичная закачка")
        return asdict(pair_status(symbol, cache_dir, fresh_days))
    _, d_from, d_to_old = entry
    target_to = target_to or datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)

    # live progress + cooperative stop: the callback (fired every poll/chunk)
    # both writes the moving progress line AND raises UpdateCancelled if the
    # user pressed Stop, unwinding the fetch cleanly (user, 2026-07-25).
    _cancel_flags.discard(symbol)  # drop any stale request before we start
    def cb(msg):
        _check_cancel(symbol)
        _set_pair_state(cache_dir, symbol, progress=msg)

    _set_pair_state(cache_dir, symbol, updating=True, red_cross=None,
                    progress="загрузка через MT5 (докачка хвоста)")
    try:
        log(f"[tickman] {symbol}: top_up {d_from.date()} -> {target_to.date()}")
        tick_cache.top_up(symbol, d_from, target_to, cache_dir, progress_cb=cb)
        _set_pair_state(cache_dir, symbol, progress="склейка и проверка целостности")
        st = pair_status(symbol, cache_dir, fresh_days)
        holes = _fillable_holes(st.segments)
        if holes:
            # DIRECT interior-hole backfill (2026-07-25, user: "обновить" must
            # also fill missing HISTORY, not only the fresh tail - except
            # holidays). repair_window_holes force-re-downloads each non-holiday
            # hole span from the broker (deletes the stale .tkc first, so it is
            # a genuine fetch, not a stale-byte replay) - more direct than the
            # decoy below, which stays as the fallback for spans a plain
            # copy_ticks_range still won't serve. Holiday-tagged gaps are
            # skipped inside repair_window_holes (detect_gaps tags them).
            log(f"[tickman] {symbol}: {len(holes)} hole(s) after top_up - direct hole refetch")
            _set_pair_state(cache_dir, symbol, progress="добивка дыр в истории (прямой рефетч)")
            try:
                tick_cache.repair_window_holes(symbol, d_from, target_to, cache_dir, progress_cb=cb)
            except Exception as e:  # noqa: BLE001
                log(f"[tickman] {symbol}: hole refetch error (continuing to decoy): {e!r}")
            st = pair_status(symbol, cache_dir, fresh_days)
            holes = _fillable_holes(st.segments)
        if holes:
            log(f"[tickman] {symbol}: {len(holes)} hole(s) survive refetch - decoy attempt")
            _set_pair_state(cache_dir, symbol,
                            progress="докачка через EA-обманку (провоцируем тестер)")
            first, last = holes[0], holes[-1]
            ok = dispatch_decoy(symbol,
                                pd.Timestamp(first["start"]).to_pydatetime() - timedelta(days=1),
                                pd.Timestamp(last["end"]).to_pydatetime() + timedelta(days=1),
                                log=log)
            if ok:
                _set_pair_state(cache_dir, symbol,
                                progress="повторная склейка после EA-докачки")
                tick_cache.top_up(symbol, d_from, target_to, cache_dir)
                st = pair_status(symbol, cache_dir, fresh_days)
                holes = _fillable_holes(st.segments)
        if holes:
            reason = (f"тики не соответствуют стандарту: {len(holes)} дыр(ы) после докачки и "
                      f"EA-попытки (первая: {holes[0]['start']}..{holes[0]['end']}, "
                      f"{holes[0]['hours']:.1f}ч). Докачайте вручную и нажмите "
                      f"«проверить тики ещё раз», либо почините из M1")
            log(f"[tickman] {symbol}: RED CROSS - {reason}")
            _set_pair_state(cache_dir, symbol, red_cross=reason, updating=False,
                            progress="требуется ручная закачка или починка из M1")
        else:
            _set_pair_state(cache_dir, symbol, red_cross=None, updating=False,
                            last_update=datetime.now().isoformat(timespec="seconds"),
                            progress="OK")
            log(f"[tickman] {symbol}: OK to {st.covered_to}")
    except UpdateCancelled:
        log(f"[tickman] {symbol}: STOPPED by user")
        _set_pair_state(cache_dir, symbol, updating=False, red_cross=None,
                        progress="остановлено пользователем")
    except Exception as e:  # noqa: BLE001
        _set_pair_state(cache_dir, symbol, updating=False,
                        red_cross=f"обновление упало: {type(e).__name__}: {e}",
                        progress="ошибка обновления")
    finally:
        _cancel_flags.discard(symbol)
    return asdict(pair_status(symbol, cache_dir, fresh_days))


def backfill_history(symbol: str, new_from: datetime,
                     cache_dir: str = tick_cache._DEFAULT_CACHE_DIR,
                     target_to: datetime | None = None, log=print) -> dict:
    """Extend a pair's tick cache BACKWARD to new_from (2026-07-25, user: some
    symbols start at 2025 though the broker has real ticks from 2022, and there
    was NO GUI control to pull history 'from the start'). update_pair/top_up only
    ever extend the TAIL forward (they key on the existing window's date_from);
    an earlier date_from is a genuinely new, wider covering window, so this does
    a fresh full fetch of [new_from, target_to] and writes it the same way
    load_or_fetch would (exact-hash parquet + quality sidecar). It is HEAVY
    (years of ticks) and needs a live terminal - hence its own control, not a
    hidden side-effect of «Обновить».

    fetch_ticks_range is called DIRECTLY (not via load_or_fetch) so its per-chunk
    progress_cb drives both the live progress line AND the cooperative Stop
    (cancel fires between chunks - the right granularity for a multi-hour fetch).
    If a window already covers the request (re-click / prior partial backfill)
    the heavy fetch is skipped. Run scripts/reconcile_ticks.py afterwards to
    cross-check the freshly widened window against the terminal base."""
    from . import mt5_feed
    cfg = load_config(cache_dir)
    broker = tick_cache.get_active_broker()
    fresh_days = cfg["brokers"].get(broker, {}).get("freshness_days", DEFAULT_FRESHNESS_DAYS)
    target_to = tick_cache._clamp_future(
        target_to or datetime.now().replace(hour=0, minute=0, second=0, microsecond=0))
    _cancel_flags.discard(symbol)  # drop any stale request before we start

    def cb(msg):
        _check_cancel(symbol)
        _set_pair_state(cache_dir, symbol, progress=msg)

    _set_pair_state(cache_dir, symbol, updating=True, red_cross=None,
                    progress=f"докачка истории с {new_from.date()} - полная закачка окна, это долго")
    try:
        covering = tick_cache._find_covering_window(symbol, new_from, target_to, cache_dir)
        if covering is not None:
            log(f"[tickman] {symbol}: backfill - {new_from.date()}..{target_to.date()} "
                f"already covered by {os.path.basename(covering)} (no re-fetch)")
        else:
            log(f"[tickman] {symbol}: backfill history {new_from.date()} -> "
                f"{target_to.date()} (fresh full fetch)")
            os.makedirs(cache_dir, exist_ok=True)
            path = tick_cache._cache_path(symbol, new_from, target_to, cache_dir)
            df = mt5_feed.fetch_ticks_range(symbol, new_from, target_to, progress_cb=cb)
            df.to_parquet(path, index=False)
            quality = tick_cache._quality_from_gaps(
                symbol, tick_cache.detect_gaps(df["time"].values, date_from=new_from, date_to=target_to),
                new_from, target_to)
            tick_cache._write_quality(path, quality)
            log(f"[tickman] {symbol}: backfill wrote {len(df):,} ticks -> {os.path.basename(path)}")
        _set_pair_state(cache_dir, symbol, progress="проверка целостности после докачки истории")
        st = pair_status(symbol, cache_dir, fresh_days)
        holes = _fillable_holes(st.segments)
        # AUTOMATIC garbage tripwires on the freshly pulled span (2026-07-26,
        # user: "как быть уверенным что снова не натяну лажу?"):
        # 1) density registry - months with KNOWN broker truth are judged
        #    against it (the fetch hook also recorded this fetch's months);
        # 2) neighbor-continuity - months the registry has NO truth for yet
        #    (a first-time 2022 backfill) are judged against their own
        #    neighborhood: real §5.9 thinning is 2-3x month-scale, genuine
        #    seasonal variation never drops below half its neighbors.
        # Either tripwire -> RED CROSS, never a silent "OK".
        dv = tick_cache.density_verdict(symbol, new_from, target_to, cache_dir)
        entry = _widest_entry(symbol, cache_dir)
        suspects = []
        if entry is not None:
            try:
                import pandas as _pd
                t = _pd.read_parquet(entry[0], columns=["time"])["time"].values
                suspects = tick_cache.density_continuity_suspects(t, entry[1], entry[2])
            except Exception as e:  # noqa: BLE001
                log(f"[tickman] {symbol}: continuity check failed ({e!r}) - skipping")
        if dv["status"] == "thin" or suspects:
            det = []
            if dv["status"] == "thin":
                det.append(f"реестр: худший месяц {dv['worst_month']} = "
                           f"{dv['worst_ratio']:.0%} от брокерской правды")
            for s_ in suspects[:3]:
                det.append(f"{s_['month']}: {s_['n']:,} тиков при медиане соседей "
                           f"{s_['neighbor_median']:,} ({s_['ratio']:.0%})")
            reason = ("докачанная история подозрительно РАЗРЕЖЕНА (класс §5.9): "
                      + "; ".join(det) + ". Перекачайте окно свежим / проверьте брокера")
            log(f"[tickman] {symbol}: RED CROSS - {reason}")
            _set_pair_state(cache_dir, symbol, red_cross=reason, updating=False,
                            progress="история докачана, но плотность подозрительна")
            return asdict(pair_status(symbol, cache_dir, fresh_days))
        msg = (f"история докачана с {new_from.date()}, плотность в норме"
               + (f", осталось {len(holes)} дыр(ы) - «Обновить»/псевдобот" if holes else ""))
        _set_pair_state(cache_dir, symbol, red_cross=None, updating=False,
                        last_update=datetime.now().isoformat(timespec="seconds"), progress=msg)
        log(f"[tickman] {symbol}: {msg}")
    except UpdateCancelled:
        log(f"[tickman] {symbol}: backfill STOPPED by user")
        _set_pair_state(cache_dir, symbol, updating=False, red_cross=None,
                        progress="остановлено пользователем")
    except Exception as e:  # noqa: BLE001
        # LOG IT, don't just paint the GUI red (2026-08-06): this except
        # recorded the failure ONLY into pair state, so a headless caller -
        # scripts/standalone_backfill_runner.py - saw a normal return and
        # printed "DONE: ok=1, failed=none" for a BTCUSD fetch that died on
        # "Terminal: Out of memory" and wrote no file at all. A red cross
        # nobody is looking at is not a failure report; the log is what an
        # operator and an automation both read.
        log(f"[tickman] {symbol}: BACKFILL FAILED {type(e).__name__}: {e}")
        _set_pair_state(cache_dir, symbol, updating=False,
                        red_cross=f"докачка истории упала: {type(e).__name__}: {e}",
                        progress="ошибка докачки истории")
    finally:
        _cancel_flags.discard(symbol)
    return asdict(pair_status(symbol, cache_dir, fresh_days))


def decoy_backfill(symbol: str, cache_dir: str = tick_cache._DEFAULT_CACHE_DIR,
                   target_to: datetime | None = None, log=print) -> dict:
    """Standalone "Докачать псевдоботом" action (2026-07-25, user): run the
    decoy-EA (bot-обманка) over the pair's hole span to force the terminal to
    download the missing ticks, splice them in, and — MANDATORY per the user —
    VERIFY the span is actually filled with valid ticks afterwards (a decoy
    pass that "ran" does not prove the hole closed). A hole surviving the
    verification is a RED CROSS, not a silent OK."""
    cfg = load_config(cache_dir)
    broker = tick_cache.get_active_broker()
    fresh_days = cfg["brokers"].get(broker, {}).get("freshness_days", DEFAULT_FRESHNESS_DAYS)
    entry = _widest_entry(symbol, cache_dir)
    if entry is None:
        _set_pair_state(cache_dir, symbol, red_cross="нет базового окна тиков - сначала первичная закачка")
        return asdict(pair_status(symbol, cache_dir, fresh_days))
    _, d_from, _d_to = entry
    target_to = target_to or datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)

    _cancel_flags.discard(symbol)
    def cb(msg):
        _check_cancel(symbol)
        _set_pair_state(cache_dir, symbol, progress=msg)

    _set_pair_state(cache_dir, symbol, updating=True, red_cross=None,
                    progress="псевдобот: поиск дыр")
    try:
        st = pair_status(symbol, cache_dir, fresh_days)
        all_holes = [s for s in st.segments if s["kind"] == "hole"]
        holes = _fillable_holes(st.segments)
        if not holes:
            msg = ("заполнимых дыр нет — только праздничные закрытия рынка (тиков в них нет)"
                   if all_holes else "дыр нет — псевдобот не нужен")
            _set_pair_state(cache_dir, symbol, updating=False, progress=msg)
            return asdict(pair_status(symbol, cache_dir, fresh_days))
        first, last = holes[0], holes[-1]
        lo = pd.Timestamp(first["start"]).to_pydatetime() - timedelta(days=1)
        hi = pd.Timestamp(last["end"]).to_pydatetime() + timedelta(days=1)
        _check_cancel(symbol)
        _set_pair_state(cache_dir, symbol, progress="докачка псевдоботом (EA-обманка в MT5)")
        log(f"[tickman] {symbol}: decoy over {lo.date()}..{hi.date()} ({len(holes)} hole(s))")
        ok = dispatch_decoy(symbol, lo, hi, log=log)
        if not ok:
            _set_pair_state(cache_dir, symbol, updating=False,
                            red_cross="псевдобот не отработал (см. лог; возможно, нужен рестарт терминала)",
                            progress="псевдобот не отработал")
            return asdict(pair_status(symbol, cache_dir, fresh_days))
        _check_cancel(symbol)
        _set_pair_state(cache_dir, symbol, progress="склейка тиков после псевдобота")
        tick_cache.repair_window_holes(symbol, d_from, target_to, cache_dir, progress_cb=cb)
        # MANDATORY post-decoy verification of the span (user 2026-07-25).
        _set_pair_state(cache_dir, symbol, progress="ОБЯЗАТЕЛЬНАЯ верификация участка")
        st2 = pair_status(symbol, cache_dir, fresh_days)
        lo_ts, hi_ts = pd.Timestamp(first["start"]), pd.Timestamp(last["end"])
        # a holiday closure surviving in the span is NOT a verify failure
        # (it can't be filled) - only a genuinely-fillable hole counts.
        left = [h for h in _fillable_holes(st2.segments)
                if pd.Timestamp(h["end"]) > lo_ts and pd.Timestamp(h["start"]) < hi_ts]
        if left:
            reason = (f"верификация НЕ пройдена: участок всё ещё дырявый после псевдобота "
                      f"({len(left)} дыр, первая {left[0]['start']}..{left[0]['end']}, {left[0]['hours']:.1f}ч)")
            log(f"[tickman] {symbol}: decoy VERIFY FAILED - {reason}")
            _set_pair_state(cache_dir, symbol, updating=False, red_cross=reason,
                            progress="верификация участка не пройдена")
        else:
            log(f"[tickman] {symbol}: decoy span verified clean")
            _set_pair_state(cache_dir, symbol, updating=False, red_cross=None,
                            last_update=datetime.now().isoformat(timespec="seconds"),
                            progress="OK — участок залит и верифицирован")
    except UpdateCancelled:
        log(f"[tickman] {symbol}: decoy STOPPED by user")
        _set_pair_state(cache_dir, symbol, updating=False, red_cross=None,
                        progress="остановлено пользователем")
    except Exception as e:  # noqa: BLE001
        _set_pair_state(cache_dir, symbol, updating=False,
                        red_cross=f"псевдобот упал: {type(e).__name__}: {e}",
                        progress="ошибка псевдобота")
    finally:
        _cancel_flags.discard(symbol)
    return asdict(pair_status(symbol, cache_dir, fresh_days))


def recheck_pair(symbol: str, cache_dir: str = tick_cache._DEFAULT_CACHE_DIR, log=print) -> dict:
    """«Проверить тики ещё раз» (spec §5): re-runs everything after the
    manual download step - clears the red cross and repeats the pipeline."""
    _set_pair_state(cache_dir, symbol, red_cross=None)
    return update_pair(symbol, cache_dir, log=log)


# ------------------------------------------------------------------- gate

def assert_ready(symbol: str, date_from: datetime, date_to: datetime,
                 cache_dir: str = tick_cache._DEFAULT_CACHE_DIR) -> dict:
    """The universal consumer gate (spec §7). Returns
    {ready: bool, reason: str, checksum: str|None}. Consumers refuse to
    run (with this reason as the warning) when not ready."""
    cfg = load_config(cache_dir)
    broker = tick_cache.get_active_broker()
    fresh_days = cfg["brokers"].get(broker, {}).get("freshness_days", DEFAULT_FRESHNESS_DAYS)
    st = pair_status(symbol, cache_dir, fresh_days)
    if st.verdict == "no_data":
        return {"ready": False, "reason": st.reason, "checksum": None}
    if any(s["kind"] == "hole" for s in st.segments) and not st.verified:
        # same rule as the verdict: human-accepted (mark_verified) windows'
        # remaining holes don't block - see pair_status
        return {"ready": False, "checksum": None,
                "reason": f"{symbol}: тики имеют неисправленные дефекты - {st.reason}"}
    if st.covered_from and datetime.fromisoformat(st.covered_from) > date_from:
        return {"ready": False, "checksum": None,
                "reason": f"{symbol}: тики покрывают только с {st.covered_from}, "
                          f"запрошено с {date_from.date()}"}
    if st.covered_to and datetime.fromisoformat(st.covered_to) < date_to:
        return {"ready": False, "checksum": None,
                "reason": f"{symbol}: тики устарели - покрытие до {st.covered_to}, "
                          f"запрошенная дата тестирования {date_to.date()} не покрыта"}
    return {"ready": True, "reason": "", "checksum": st.checksum}


def partition_ready(symbols, date_from: datetime, date_to: datetime,
                    cache_dir: str = tick_cache._DEFAULT_CACHE_DIR) -> dict:
    """Spec §8: split a MULTI-pair request into what can run right now and
    what is waiting on ticks.

        {"ready": [sym...], "blocked": {sym: reason},
         "checksums": {sym: sha}, "verdict": "all_ready"|"partial"|"none_ready"}

    The point of the section is that a partially-supplied task must NOT be
    killed: three pairs where two have stale ticks means running the one
    healthy pair and PAUSING for the rest, resuming once they are fixed.
    That decision needs the split, not a single boolean - assert_ready()
    answers for one symbol and a caller looping over it can only take
    all-or-nothing.

    Order is preserved so a caller's pair ordering (and any per-pair work
    queue built from it) survives the split."""
    ready, blocked, checksums = [], {}, {}
    for sym in symbols:
        r = assert_ready(sym, date_from, date_to, cache_dir)
        if r["ready"]:
            ready.append(sym)
            checksums[sym] = r["checksum"]
        else:
            blocked[sym] = r["reason"]
    verdict = ("all_ready" if not blocked
               else "none_ready" if not ready else "partial")
    return {"ready": ready, "blocked": blocked,
            "checksums": checksums, "verdict": verdict}


def resume_ready(blocked_symbols, date_from: datetime, date_to: datetime,
                 cache_dir: str = tick_cache._DEFAULT_CACHE_DIR) -> dict:
    """Spec §8's other half: for a task PAUSED on `blocked_symbols`, which
    of them have since been repaired.

        {"now_ready": [...], "still_blocked": {sym: reason},
         "resumable": bool}

    `resumable` is True as soon as EVERY previously blocked pair is ready -
    the condition for moving a paused ticket back to queued. A caller that
    wants to make partial progress instead can just use now_ready."""
    part = partition_ready(blocked_symbols, date_from, date_to, cache_dir)
    return {"now_ready": part["ready"], "still_blocked": part["blocked"],
            "resumable": not part["blocked"]}


# --------------------------------------------------------------- watcher

class FreshnessWatcher:
    """Background loop (spec §2): serially updates every stale managed
    pair of the active broker. One pair at a time (spec §5 - «обновление
    идет по очереди каждой пары»)."""

    def __init__(self, cache_dir: str = tick_cache._DEFAULT_CACHE_DIR,
                 interval_sec: float = 3600.0, log=print):
        self.cache_dir = cache_dir
        self.interval_sec = interval_sec
        self.log = log
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="tickman-watcher")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.wait(self.interval_sec):
            try:
                for st in status_all(self.cache_dir):
                    if self._stop.is_set():
                        return
                    if st["verdict"] == "stale":
                        self.log(f"[tickman] watcher: {st['symbol']} stale "
                                 f"({st['age_days']}d) - queueing update")
                        # through the SAME terminal FIFO as the GUI buttons
                        # (2026-07-26) - the watcher must never race a manual
                        # update/backfill for the one terminal; same kind as a
                        # manual click so the two dedupe together
                        enqueue_terminal_task("обновление", st["symbol"],
                                              cache_dir=self.cache_dir)
            except Exception as e:  # noqa: BLE001
                self.log(f"[tickman] watcher error: {e!r}")
