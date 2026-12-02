"""Write-ahead log - the double-send guard (docs/LIVE_EVENT_MATRIX.md §G).

Every order action follows the strict sequence:

    1. append INTENT + fsync        (this module)
    2. order_send()                 (mt5_broker.py)
    3. append RESULT + fsync        (this module)

A crash or timeout between 2 and 3 leaves the outcome UNKNOWN. Resolution
(startup A12, or in-session on TIMEOUT/-10005) queries broker history plus
the current book and classifies the intent:

- executed      -> the missing RESULT is written, the object is adopted
- not_executed  -> the level is marked DIRTY: the next reconciliation pass
                   must confirm no orphan exists before the engine may
                   re-fire it
- ambiguous     -> FREEZE + alert (never resend an unknown-outcome order:
                   double exposure on a grid is a compounding error)
- reconcile     -> modify/delete-class intents: idempotent state ops that
                   cannot create exposure; the full reconciliation pass
                   (matrix §E) trues them up, no per-intent forensics

The file is append-only JSONL; every append is fsync'd (a WAL that can lie
about durability is not a WAL). A failed append raises WalWriteError and
the caller must NOT send the order (matrix F5: trading without a journal
is forbidden).

client_id (cid): short session-unique token, embedded in the MT5 order
comment as the primary post-crash match key (comment survives onto orders
and deals on the reference broker; the heuristic below is the fallback,
never the other way around - matrix §E: comments are a debugging aid, not
an identity source, so a cid match is trusted only as EVIDENCE of our own
send, not as grid identity).

No MetaTrader5 import - history/book objects are anything with the MT5
named-tuple attributes; tests use SimpleNamespace stubs."""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass

# MT5 numeric enums used by the matcher (defined locally - the injected
# `mt5` module may be a stub; same pattern as reconcile.py)
ORDER_STATE_CANCELED = 2
ORDER_STATE_PARTIAL = 3
ORDER_STATE_FILLED = 4
ORDER_STATE_REJECTED = 5
ORDER_STATE_EXPIRED = 6
DEAL_ENTRY_IN = 0
DEAL_ENTRY_OUT = 1
DEAL_TYPE_BUY = 0
DEAL_TYPE_SELL = 1
ORDER_TYPE_BUY_STOP = 4
ORDER_TYPE_SELL_STOP = 5

_B36 = "0123456789abcdefghijklmnopqrstuvwxyz"


def _b36(n: int) -> str:
    if n == 0:
        return "0"
    out = []
    while n:
        n, r = divmod(n, 36)
        out.append(_B36[r])
    return "".join(reversed(out))


class WalWriteError(RuntimeError):
    """The journal could not be durably appended (disk full / IO error).
    The order action MUST NOT proceed (matrix F5)."""


def _json_default(o):
    # numpy scalars (float64 lots/prices) land here; anything truly odd
    # becomes its repr rather than crashing the trading path
    try:
        return o.item()
    except AttributeError:
        return repr(o)


def _last_byte(path: str) -> bytes:
    with open(path, "rb") as f:
        f.seek(-1, os.SEEK_END)
        return f.read(1)


class WriteAheadLog:
    """Append-only JSONL journal with per-record fsync."""

    def __init__(self, path: str, *, fsync: bool = True, clock=time.time):
        self.path = str(path)
        self._fsync = fsync
        self._clock = clock
        try:
            self._f = open(self.path, "ab")
            # 30.09 review (P12): a crash mid-append leaves a torn final line
            # with no newline. read_records skips it, but "ab" appended this
            # session's FIRST record right after the fragment, so the reader
            # skipped both as one torn line - a lost intent is a blind
            # double-send guard. The first append closes the fragment with a
            # newline (once); a clean or new file gets no extra byte.
            self._tail_fix = b"\n" if self._f.tell() and _last_byte(self.path) != b"\n" else b""
        except OSError as e:
            raise WalWriteError(f"cannot open WAL {self.path}: {e}") from e

    def _append(self, rec: dict) -> None:
        line = json.dumps(rec, separators=(",", ":"), default=_json_default).encode("utf-8") + b"\n"
        try:
            self._f.write(self._tail_fix + line)
            self._f.flush()
            if self._fsync:
                os.fsync(self._f.fileno())
        except (OSError, ValueError) as e:   # ValueError: closed handle
            raise WalWriteError(f"WAL append failed ({self.path}): {e}") from e
        self._tail_fix = b""

    def intent(self, cid: str, op: str, **fields) -> None:
        self._append({"t": "intent", "cid": cid, "ts": self._clock(), "op": op, **fields})

    def result(self, cid: str, status: str, **fields) -> None:
        """status: filled | placed | done | refused | resolved_executed |
        resolved_not_executed (the resolved_* pair is written by recovery,
        not by a live send)."""
        self._append({"t": "result", "cid": cid, "ts": self._clock(), "status": status, **fields})

    def close(self) -> None:
        try:
            self._f.close()
        except OSError:
            pass


class ClientIdSource:
    """Session-unique short cids: '<b36 epoch-seconds>-<seq>' (~10 chars,
    comfortably inside MT5's comment budget with a prefix)."""

    def __init__(self, clock=time.time):
        self._tag = _b36(int(clock()))
        self._seq = 0

    def next(self) -> str:
        self._seq += 1
        return f"{self._tag}-{self._seq}"


# --- reading / recovery scan ------------------------------------------------

def read_records(path: str) -> list[dict]:
    """Tolerant reader: a torn final line (crash mid-append) is skipped -
    by the WAL discipline a torn INTENT means the order was never sent."""
    out: list[dict] = []
    try:
        with open(path, "rb") as f:
            data = f.read()
    except FileNotFoundError:
        return out
    for line in data.split(b"\n"):
        if not line.strip():
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue  # torn tail
    return out


def unresolved_intents(records: list[dict]) -> list[dict]:
    """Intents with no matching RESULT record, in journal order."""
    resolved = {r["cid"] for r in records if r.get("t") == "result"}
    return [r for r in records if r.get("t") == "intent" and r["cid"] not in resolved]


# --- resolution -------------------------------------------------------------

# ops whose unknown outcome can create EXPOSURE - these get full forensics;
# everything else (modify/delete/tp) is idempotent state maintenance that
# the §E reconciliation pass trues up wholesale
_EXPOSURE_OPS = {"market_open", "place_stop"}
_CLOSE_OPS = {"close_position"}


@dataclass
class Resolution:
    cid: str
    op: str
    outcome: str               # executed | not_executed | ambiguous | reconcile
    ticket: int | None = None  # position/order ticket when executed
    price: float | None = None
    lot: float | None = None
    note: str = ""


def _comment_has_cid(obj, cid: str) -> bool:
    # T-620 D6: EXACT token match - cid 'abc-1' must not match a comment 'nv:abc-12' (or 'nv:xabc-1')
    import re
    return re.search(r"(?<![A-Za-z0-9_-])" + re.escape(cid) + r"(?![A-Za-z0-9_-])",
                     getattr(obj, "comment", "") or "") is not None


def _claimed_by_other(obj, cid: str, prefix: str) -> bool:
    """True when the object carries SOME cid marker that is not ours - a
    deal/order born from a different WAL intent can never be a heuristic
    candidate for this one (found by the recovery drill tests: without
    this, a not-executed intent goes 'ambiguous' against the session's own
    properly-resolved sends at nearby prices)."""
    c = getattr(obj, "comment", "") or ""
    return prefix in c and not _comment_has_cid(obj, cid)


def _t_ms(obj) -> float | None:
    """Best available absolute timestamp of a history object, in SECONDS."""
    msc = getattr(obj, "time_msc", None) or getattr(obj, "time_setup_msc", None)
    if msc:
        return float(msc) / 1000.0
    t = getattr(obj, "time", None) or getattr(obj, "time_setup", None)
    return float(t) if t else None


def resolve_intent(
    intent: dict,
    *,
    history_orders,
    history_deals,
    live_positions,
    live_orders,
    magic: int,
    symbol: str,
    window_sec: float = 5 * 3600.0,
    price_tol: float = 0.0050,
    comment_prefix: str = "nv:",
) -> Resolution:
    """Classify one unresolved intent against broker history + current book.

    window_sec is deliberately WIDE (server timestamps run in the broker's
    display timezone, 2-3h off UTC on the reference broker) - the cid
    comment match is the primary key and is time-window-free; the
    (type, volume, price, time) heuristic uses the window only to bound
    false positives. price_tol is in PRICE units (default 50 pips EURUSD
    scale - override per symbol; grid steps are wider than slippage)."""
    cid = intent["cid"]
    op = intent["op"]
    if op not in _EXPOSURE_OPS and op not in _CLOSE_OPS:
        return Resolution(cid, op, "reconcile", note="idempotent state op - §E pass owns it")

    def _ours(o):
        return (getattr(o, "magic", None) == magic
                and getattr(o, "symbol", None) == symbol)

    if op == "close_position":
        # did the close deal land? OUT deal on the position ticket
        ticket = intent["ticket"]
        outs = [d for d in history_deals
                if _ours(d) and getattr(d, "entry", None) == DEAL_ENTRY_OUT
                and getattr(d, "position_id", None) == ticket
                and (_comment_has_cid(d, cid)
                     or abs((_t_ms(d) or 0) - intent["ts"]) <= window_sec)]
        still_open = any(getattr(p, "ticket", None) == ticket for p in live_positions)
        if outs:
            last = outs[-1]
            return Resolution(cid, op, "executed", ticket=ticket,
                              price=float(last.price), lot=float(last.volume))
        if still_open:
            return Resolution(cid, op, "not_executed", ticket=ticket,
                              note="position still open, no OUT deal")
        # gone but no matching deal in the window - history lag or a
        # server-side close raced ours: reconciliation classifies, but the
        # close itself must not be resent blindly
        return Resolution(cid, op, "ambiguous", ticket=ticket,
                          note="position gone, no matching OUT deal found")

    if op == "market_open":
        want_type = DEAL_TYPE_BUY if intent["is_buy"] else DEAL_TYPE_SELL
        cands = [d for d in history_deals
                 if _ours(d) and getattr(d, "entry", None) == DEAL_ENTRY_IN
                 and getattr(d, "type", None) == want_type]
        by_cid = [d for d in cands if _comment_has_cid(d, cid)]
        if by_cid:
            d = by_cid[0]
            return Resolution(cid, op, "executed", ticket=int(d.position_id),
                              price=float(d.price), lot=float(d.volume))
        heur = [d for d in cands
                if not _claimed_by_other(d, cid, comment_prefix)
                and abs(float(d.volume) - intent["lot"]) < 1e-9
                and abs(float(d.price) - intent["price"]) <= price_tol
                and (_t_ms(d) is None or abs(_t_ms(d) - intent["ts"]) <= window_sec)]
        # 29.09 review, probe P4: the deal can lag history while the
        # position is already in the book, carrying our cid in its comment.
        # Deals-only resolution called that 'not_executed' and the same cid
        # was resent - two positions, the engine knew one. The live book is
        # consulted by cid BEFORE the heuristic and before any not_executed.
        pos = [p for p in live_positions
               if _ours(p) and getattr(p, "type", None) == want_type
               and _comment_has_cid(p, cid)]
        if pos:
            p = pos[0]
            return Resolution(cid, op, "executed", ticket=int(p.ticket),
                              price=float(p.price_open), lot=float(p.volume),
                              note="live position by cid (deal not in history yet)")
        # our market order still WORKING in the book, or in history in a
        # state that is not a plain refusal: the outcome is not known yet -
        # never 'not_executed' (a resend would double the exposure)
        inflight = [o for o in live_orders if _ours(o) and _comment_has_cid(o, cid)]
        inflight += [o for o in history_orders
                     if _ours(o) and _comment_has_cid(o, cid)
                     and getattr(o, "state", None) not in (
                         ORDER_STATE_CANCELED, ORDER_STATE_REJECTED, ORDER_STATE_EXPIRED)]
        if inflight:
            return Resolution(cid, op, "ambiguous",
                              note=f"order #{getattr(inflight[0], 'ticket', '?')} carries "
                                   f"the cid but no position/deal is visible yet")
        if len(heur) == 1:
            d = heur[0]
            return Resolution(cid, op, "executed", ticket=int(d.position_id),
                              price=float(d.price), lot=float(d.volume))
        if len(heur) > 1:
            return Resolution(cid, op, "ambiguous",
                              note=f"{len(heur)} heuristic deal candidates, no cid match")
        return Resolution(cid, op, "not_executed", note="no IN deal matches")

    # place_stop: the order may be WORKING (current book) or already in
    # history (filled/canceled) - check both
    want_type = ORDER_TYPE_BUY_STOP if intent["is_buy"] else ORDER_TYPE_SELL_STOP

    def _order_matches(o, heuristic: bool) -> bool:
        if not _ours(o) or getattr(o, "type", None) != want_type:
            return False
        if _comment_has_cid(o, cid):
            return True
        if not heuristic or _claimed_by_other(o, cid, comment_prefix):
            return False
        vol = getattr(o, "volume_initial", None)
        if vol is None:
            vol = getattr(o, "volume_current", 0.0)
        t = _t_ms(o)
        return (abs(float(vol) - intent["lot"]) < 1e-9
                and abs(float(o.price_open) - intent["price"]) <= price_tol
                and (t is None or abs(t - intent["ts"]) <= window_sec))

    working = [o for o in live_orders if _order_matches(o, heuristic=False)]
    if working:
        o = working[0]
        return Resolution(cid, op, "executed", ticket=int(o.ticket),
                          price=float(o.price_open), lot=float(intent["lot"]))
    hist = [o for o in history_orders if _order_matches(o, heuristic=False)]
    if hist:
        o = hist[0]
        return Resolution(cid, op, "executed", ticket=int(o.ticket),
                          price=float(o.price_open), lot=float(intent["lot"]),
                          note=f"in history, state={getattr(o, 'state', None)!r}")
    heur = ([o for o in live_orders if _order_matches(o, heuristic=True)]
            + [o for o in history_orders if _order_matches(o, heuristic=True)])
    if len(heur) == 1:
        o = heur[0]
        return Resolution(cid, op, "executed", ticket=int(o.ticket),
                          price=float(o.price_open), lot=float(intent["lot"]))
    if len(heur) > 1:
        return Resolution(cid, op, "ambiguous",
                          note=f"{len(heur)} heuristic order candidates, no cid match")
    return Resolution(cid, op, "not_executed", note="no matching order anywhere")
