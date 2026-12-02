"""ChaosBroker - the adversarial exchange emulator (user directive
2026-08-02: a feeder/stress-tester that throws every possible and
impossible combination of partial fills, requotes, freezes etc. at the
bot).

Wraps SimBroker behind the same BrokerPort surface and, with a SEEDED rng
(reproducible failures), injects:

- refusals on any outbound call, drawn from the ENTIRE retcode table -
  including combinations a sane broker "never" sends (INVALID_VOLUME on a
  clean lot, FIFO_CLOSE mid-run). The engine layer's contract is that ANY
  Refusal is a non-mutation + a port_failures note - so nothing in the
  engine may crash or corrupt state no matter which retcode arrives; the
  driver owns the policy escalation. That contract is exactly what the
  chaos tests assert.
- slippage: fills land up to `slippage_pips` away from the hint (both
  directions - impossible favorable slippage included, deliberately).
- partial fills: market opens fill 30..100% of the requested lot (P1).
- spontaneous server-side closes: on_tick randomly liquidates a live
  position (reason "manual"/"stop_out") - the manual-intervention /
  stop-out class of matrix §E, delivered through the same event channel.

v1 limitation (documented): outcomes are always KNOWN - no lost results /
timeouts-with-executed-orders. That class needs the WAL double-send guard
(§G) and joins the harness with MT5Broker in §9.6.

Invariant checked by the tests after every tick: the engine's ticket set
== the broker book (both sides, positions and pendings) - refusals,
partials and surprise closes may change WHAT happens, but never let the
model and the book disagree."""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from .broker_port import Done, Fill, Placed, Refusal, SimBroker, SimEvent

# every real retcode the table knows, including the "impossible" ones
_ALL_REFUSALS = [10004, *range(10006, 10037), *range(10038, 10047)]
_ALL_REFUSALS.remove(10008)   # success codes are not refusals
_ALL_REFUSALS.remove(10009)
_ALL_REFUSALS.remove(10010)
# state-FACT codes are only ever sent truthfully (the wrappers below emit
# them when the object really is gone): a broker that LIES about object
# existence is beyond any client's contract - the defense against that
# class is the reconciler's unexpected_/missing_ diffs, not the sender
_ALL_REFUSALS.remove(10023)   # ORDER_CHANGED / already gone
_ALL_REFUSALS.remove(10036)   # POSITION_CLOSED


@dataclass
class ChaosConfig:
    seed: int = 1
    refuse_prob: float = 0.15        # any outbound call
    partial_prob: float = 0.25       # market opens only
    slippage_pips: float = 1.5       # max |slip| on any fill
    surprise_close_prob: float = 0.002   # per live position per tick
    pip_size: float = 0.0001
    reasons: tuple = ("manual", "stop_out", "sl")


@dataclass
class ChaosBroker:
    """BrokerPort + on_tick, adversarial. Deterministic per (config.seed)."""
    config: ChaosConfig = field(default_factory=ChaosConfig)

    def __post_init__(self):
        self.inner = SimBroker()
        self.rng = random.Random(self.config.seed)
        self.refusals_dealt: dict[int, int] = {}
        self.partials_dealt = 0
        self.surprises_dealt = 0

    # -- helpers --

    def _maybe_refuse(self) -> Refusal | None:
        if self.rng.random() >= self.config.refuse_prob:
            return None
        code = self.rng.choice(_ALL_REFUSALS)
        self.refusals_dealt[code] = self.refusals_dealt.get(code, 0) + 1
        return Refusal.of(code, "chaos")

    def _slip(self, price: float) -> float:
        s = self.config.slippage_pips * self.config.pip_size
        return price + self.rng.uniform(-s, s)

    # -- BrokerPort surface --

    def market_open(self, is_buy, lot, price_hint, time):
        r = self._maybe_refuse()
        if r is not None:
            return r
        if self.rng.random() < self.config.partial_prob:
            self.partials_dealt += 1
            lot = max(0.01, round(lot * self.rng.uniform(0.3, 1.0), 2))
        res = self.inner.market_open(is_buy, lot, self._slip(price_hint), time)
        return res

    def close_position(self, ticket, lot, price_hint, time):
        r = self._maybe_refuse()
        if r is not None:
            # a refusal must not lie: the position genuinely stays open
            if ticket in self.inner.positions:
                return r
            return Refusal.of(10036, "already closed")
        pos = self.inner.positions.get(ticket)
        if pos is None:
            return Refusal.of(10036, "already closed")
        return self.inner.close_position(ticket, pos.lot, self._slip(price_hint), time)

    def place_stop(self, is_buy, price, lot, tp, sl, time):
        r = self._maybe_refuse()
        if r is not None:
            return r
        return self.inner.place_stop(is_buy, price, lot, tp, sl, time)

    def modify_pending(self, ticket, *, price=None, tp=None, sl=None):
        r = self._maybe_refuse()
        if r is not None and ticket in self.inner.pendings:
            return r
        return self.inner.modify_pending(ticket, price=price, tp=tp, sl=sl)

    def delete_pending(self, ticket):
        r = self._maybe_refuse()
        if r is not None and ticket in self.inner.pendings:
            return r
        return self.inner.delete_pending(ticket)

    def modify_position_tp(self, ticket, tp):
        r = self._maybe_refuse()
        if r is not None and ticket in self.inner.positions:
            return r
        return self.inner.modify_position_tp(ticket, tp)

    # -- server side --

    @property
    def positions(self):
        return self.inner.positions

    @property
    def pendings(self):
        return self.inner.pendings

    @property
    def events(self):
        return self.inner.events

    def on_tick(self, bid: float, ask: float) -> list[SimEvent]:
        out = self.inner.on_tick(bid, ask)
        # surprise liquidations: the server/human closes a live position
        for pos in list(self.inner.positions.values()):
            if self.rng.random() >= self.config.surprise_close_prob:
                continue
            del self.inner.positions[pos.ticket]
            self.surprises_dealt += 1
            close_side = bid if pos.is_buy else ask
            ev = SimEvent("position_closed", ticket=pos.ticket,
                          price=self._slip(close_side), lot=pos.lot,
                          is_buy=pos.is_buy,
                          reason=self.rng.choice(self.config.reasons))
            self.inner.events.append(ev)
            out.append(ev)
        return out
