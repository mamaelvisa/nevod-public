"""TRADE_RETCODE_* policy table for the live order sender.

v2 (2026-08-02): re-derived from docs/LIVE_EVENT_MATRIX.md §B - the
user-approved line-by-line matrix supersedes the 2026-07-19 triage-era
3-class table this module started as. Six reaction classes now mirror the
matrix verdict vocabulary ("crash" is not in the vocabulary by
construction):

- OK / PARTIAL: success paths (PARTIAL per policy P1: accept the filled
  part, never auto-chase the remainder - the engine re-decides from actual
  state).
- RETRY: transient - refresh the tick and resend with bounded backoff
  (policy R1); budget exhausted -> caller escalates to FREEZE. Codes in
  UNKNOWN_OUTCOME_CODES additionally require a history reconciliation
  BEFORE any resend (the WAL double-send guard, matrix §G).
- WAIT: market/terminal state - suspend sending, keep polling and
  reconciling, auto-resume when clear. Never burns retry budget (a closed
  weekend is one wait, not N failures).
- RECALC: reality changed under us - run reconciliation, let the engine
  re-decide from ACTUAL state. Includes NO_MONEY (our margin math drifted
  from the broker's - the broker's number wins) and the already-closed /
  stale-volume family.
- FREEZE: stop new exposure, protective actions still allowed (policy F1),
  alert the operator, wait for human or auto-clear.
- FATAL: our own bug or an account-type condition that breaks the grid
  concept - stop all trading actions, loud alert, human restart required.

Pure data/functions - no MetaTrader5 import, unit-testable anywhere."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Reaction(Enum):
    OK = "ok"
    PARTIAL = "partial"      # DONE_PARTIAL: accept fill, no remainder chasing (P1)
    RETRY = "retry"          # transient - bounded backoff, refreshed request
    WAIT = "wait"            # market/terminal state - wait, don't burn retries
    RECALC = "recalc"        # reconcile, engine re-decides from actual state
    FREEZE = "freeze"        # stop new exposure + operator alert
    FATAL = "fatal"          # stop trading + loud alert + human restart
    UNKNOWN = "unknown"      # not in the table - callers treat as FREEZE,
                             # but distinguishable for logging/telemetry


OK_CODES = {
    10008,  # PLACED
    10009,  # DONE
    10025,  # NO_CHANGES - harmless no-op modify; matrix says OK+log (frequent
            # occurrences = reconciliation staleness, watch the counter)
}
PARTIAL_CODES = {10010}  # DONE_PARTIAL

RETRY_CODES = {
    10004,  # REQUOTE
    10006,  # REJECT - matrix: RETRY x2 then FREEZE (budget carries the x2)
    10011,  # ERROR - same
    10012,  # TIMEOUT - outcome UNKNOWN, see UNKNOWN_OUTCOME_CODES
    10015,  # INVALID_PRICE - refresh tick; persistent -> FREEZE via budget
    10020,  # PRICE_CHANGED
    10021,  # PRICE_OFF (no quotes right now - backoff harder)
    10024,  # TOO_MANY_REQUESTS (+ caller bumps its global rate limiter)
    10028,  # LOCKED (request already being processed)
}

# RETRY codes whose failure leaves the order outcome UNKNOWN - the WAL
# double-send guard (matrix §G) must reconcile history BEFORE any resend.
UNKNOWN_OUTCOME_CODES = {10012}

WAIT_CODES = {
    10017,  # TRADE_DISABLED
    10018,  # MARKET_CLOSED
    10029,  # FROZEN (order/position inside freeze_level of execution)
    10031,  # CONNECTION (no link to trade server - watchdog owns recovery)
}

RECALC_CODES = {
    10007,  # CANCEL - someone/something else acted on the account
    10016,  # INVALID_STOPS - the engine has the modeled EA fallback (#105)
    10019,  # NO_MONEY - engine's margin gate should have prevented it;
            # broker's margin math wins, reconcile and suppress the level
    10023,  # ORDER_CHANGED - state changed mid-request
    10036,  # POSITION_CLOSED - closed under us (TP/SO/manual), classify via §E
    10038,  # INVALID_CLOSE_VOLUME - our volume view is stale
    10039,  # CLOSE_ORDER_EXIST - a close is already landing, let it
    10041,  # REJECT_CANCEL - pending activation rejected & canceled; the
            # engine's ladder-retry logic naturally re-fires
}

FREEZE_CODES = {
    10026,  # SERVER_DISABLES_AT
    10027,  # CLIENT_DISABLES_AT (someone toggled AutoTrading in OUR terminal)
    10033,  # LIMIT_ORDERS - the grid NEEDS its ladder; account/config mismatch
    10034,  # LIMIT_VOLUME
    10040,  # LIMIT_POSITIONS
    10042,  # LONG_ONLY - symbol mode changed mid-run (race past our preventive check)
    10043,  # SHORT_ONLY
    10044,  # CLOSE_ONLY (protective closes still allowed per F1)
}

FATAL_CODES = {
    10013,  # INVALID - malformed request = OUR bug; never retry a bug
    10014,  # INVALID_VOLUME - our bug (volume validated upstream)
    10022,  # INVALID_EXPIRATION - our bug
    10030,  # INVALID_FILL - config bug (pre-flight A8 makes it unreachable)
    10032,  # ONLY_REAL - config/account bug
    10035,  # INVALID_ORDER - our bug
    10045,  # FIFO_CLOSE - account became FIFO, grid concept broken
    10046,  # HEDGE_PROHIBITED - account became netting, same
}


# --- python bridge last_error() codes (matrix §C) ---------------------------
# order_send() returning None surfaces one of these instead of a retcode;
# negative by construction, so classify() serves both tables collision-free.

BRIDGE_RETRY_CODES = {
    -1,      # RES_E_FAIL - generic; matrix: RETRY x2 -> health check -> FREEZE
    -4,      # RES_E_NOT_FOUND - context-dependent; in the ORDER path it can
             # only mean a transient lookup failure, retry then escalate
}
BRIDGE_FREEZE_CODES = {
    -3,      # RES_E_NO_MEMORY - real on a 4GB VPS; RAM watchdog should fire first
    -6,      # RES_E_AUTH_FAILED - password changed/expired, the silent killer
    -8,      # RES_E_AUTO_TRADING_DISABLED - same family as 10027
}
BRIDGE_FATAL_CODES = {
    -2,      # RES_E_INVALID_PARAMS - our bug
    -5,      # RES_E_INVALID_VERSION - terminal auto-updated past the package
    -7,      # RES_E_UNSUPPORTED - our bug
}
BRIDGE_WAIT_CODES = {
    -10000,  # INTERNAL_FAIL       - IPC family: the terminal link is sick;
    -10001,  # INTERNAL_FAIL_SEND    §F2 watchdog owns recovery. -10004 lesson
    -10002,  # INTERNAL_FAIL_RECEIVE (41e1e25): can be CAUSED by another IPC
    -10003,  # INTERNAL_FAIL_INIT    client on the box - the bot must be the
    -10004,  # INTERNAL_FAIL_CONNECT ONLY one, never share with a GUI poller
    -10005,  # INTERNAL_FAIL_TIMEOUT - if it was an order call: outcome
             # unknown, §G guard before any resend
}
# bridge codes whose failure leaves an order outcome UNKNOWN (matrix §G).
# 29.09 review, probe P10: the IPC family -10001..-10004 can fail AFTER the
# terminal accepted the request (a lost reply) - with only -10005 here, an
# executed SELL was journaled 'refused' and the next tick sent a second one.
# Which codes a real terminal returns after an executed send is UNVERIFIED,
# so every IPC code goes through the resolution: it costs a history query.
BRIDGE_UNKNOWN_OUTCOME_CODES = {-10001, -10002, -10003, -10004, -10005}


def classify(retcode: int) -> Reaction:
    if retcode in BRIDGE_RETRY_CODES:
        return Reaction.RETRY
    if retcode in BRIDGE_WAIT_CODES:
        return Reaction.WAIT
    if retcode in BRIDGE_FREEZE_CODES:
        return Reaction.FREEZE
    if retcode in BRIDGE_FATAL_CODES:
        return Reaction.FATAL
    if retcode in OK_CODES:
        return Reaction.OK
    if retcode in PARTIAL_CODES:
        return Reaction.PARTIAL
    if retcode in RETRY_CODES:
        return Reaction.RETRY
    if retcode in WAIT_CODES:
        return Reaction.WAIT
    if retcode in RECALC_CODES:
        return Reaction.RECALC
    if retcode in FREEZE_CODES:
        return Reaction.FREEZE
    if retcode in FATAL_CODES:
        return Reaction.FATAL
    return Reaction.UNKNOWN


@dataclass
class RetryBudget:
    """Bounded backoff for Reaction.RETRY (policy R1: 5 attempts,
    0.5s * 2^k capped at 10s, ALWAYS refresh the tick before resend).
    Reaction.WAIT deliberately does NOT consume attempts; a successful
    send resets the budget via reset()."""

    max_attempts: int = 5
    base_delay_sec: float = 0.5
    max_delay_sec: float = 10.0
    attempts_used: int = 0

    def next_delay(self) -> float | None:
        """Delay before the next retry, or None when the budget is spent
        (caller escalates to FREEZE - a 'transient' condition that survives
        max_attempts backoffs is not transient)."""
        if self.attempts_used >= self.max_attempts:
            return None
        delay = min(self.base_delay_sec * (2 ** self.attempts_used), self.max_delay_sec)
        self.attempts_used += 1
        return delay

    def reset(self) -> None:
        self.attempts_used = 0
