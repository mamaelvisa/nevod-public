# -*- coding: utf-8 -*-
"""T-564 bundle test (v2, 07.10): the driver follows a one-hour shift of the broker's server clock (summer time) instead of dying FATAL on it.

The driver measures the server-minus-local offset ONCE per session (`_server_now`, P2b of 29.09) and judges every batch with it: `newest_age = local + offset - newest tick`.
A broker whose server clock changes by an hour (BrokerR follows the EU rule: Sunday 25.10.2026, +3 -> +2; Alfa-Forex follows the US rule: Sunday 01.11.2026; both measured from
the weekly open of their H1 history, FINDINGS T-564.1) hands the bots, at the next open, ticks stamped one hour off the measured offset: age +3600 s, far beyond the grace of 300 s,
`FATAL on stale_feed` on every bot of the broker at once (the other way round - the spring change - the guard is silently one hour blind).

The patch (live_server_offset_follow.patch) follows the shift in exactly that situation. A batch about an hour (+-15 min) off, in EITHER direction, is HELD - not consumed, no FATAL, the
cursor stays - for up to 180 s while the terminal's quote is read once per poll; a quote whose stamp MOVES between two reads (same unit) is live by definition, a proof that needs no
clock, and its stamp minus the local clock on the 15-minute grid is the new offset. It is ADOPTED only when all of these hold: a closed market of 12 h or more precedes the batch (a clock
changes across a weekend; an hour-old batch in an open market is a feed gap, the 27.08 class); the new offset is a whole hour, 0 to 14 h, one hour (+-15 min) from the old one, and goes the
way the batch says; the new offset explains the batch; at most 4 times per session. Every refusal says so in `alerts.log`. Pinned here:

* the autumn change (+3 -> +2) and the spring change (+2 -> +3): the bot survives the open, the offset follows, the batch is consumed, one loud warning; during the hold nothing is consumed
  and nothing is sent to the broker;
* a quote that is quiet for a minute (BrokerR quotes a quiet cross every 15-55 s at the open) is waited for: the hold is 180 s, pinned at both edges;
* a batch that is really an hour old is still FATAL: after a feed gap in an open market (no closed market before it: refused at once, even when the quote API stamps an hour lower than
  the history API), and after a weekend with the clock UNCHANGED (the live quote proves the offset right);
* a market without a live tick (a frozen quote, a quote whose stamp changes unit between reads) learns nothing: FATAL as before, with the reason in the log;
* a shift that is not a whole hour, a shift the wrong way for the batch, a new offset that would still leave the batch off: refused;
* an ordinary feed lag (62 s) costs no read of the terminal; the changes are capped per session; after a shift the guard is as strict as before; a first measurement that sat a grid step
  off (a stale first quote) is corrected by the real change.

Named `bundle_*` so that a full-suite run does not collect it before the patch is applied. At the application copy it to tests/test_t564_server_offset_shift.py and run it with
tests/test_live_hardening_live_replay_tz_2909.py (the rig is that file's own: real LiveDriver over StubMT5, no terminal). Unlike a first-in-first-out stub, the feed here answers
`copy_ticks_from` like a terminal: everything after the cursor, as often as asked."""
import types

import pytest

from mt5_stub import StubMT5, tick_array
from python_bridge.live.mt5_broker import LiveFatal
from test_live_driver import T_EPOCH
from test_live_hardening_live_replay_tz_2909 import H, rig


class World:
    """A local clock and a broker whose server clock is local + `tz` hours. The driver's sleep moves the local clock; the quote stamps itself from the server clock (so it MOVES as the
    clock advances) unless a test overrides it."""

    def __init__(self, tmp_path, tz, first_quote_lag=0.0):
        self.t, self.tz = T_EPOCH, tz
        self.rows = []                                   # the feed: (epoch_ms in SERVER stamps, bid, ask)
        self.quote_lag = first_quote_lag                 # the quote's stamp trails the server clock by this much (a stale first quote)
        self.quote_period = None                         # a quiet cross: the quote's stamp changes only every `period` seconds
        self.quote_fn = None                             # a full override of symbol_info_tick
        self.reads = 0
        self.stub = StubMT5(clock=lambda: self.t + self.tz * H)
        self.stub.symbol_info_tick = self._quote
        self.stub.copy_ticks_from = self._copy
        tmp_path.mkdir(parents=True, exist_ok=True)
        _stub, self.d = rig(tmp_path, stub=self.stub, clock=lambda: self.t)
        self.d._sleep = self.advance
        self.d.startup()
        self.d.loop_once()                               # the first fetch measures the offset
        self.quote_lag = 0.0
        assert self.d.server_offset_sec is not None, "the rig did not measure the starting offset"

    def _quote(self, symbol):
        self.reads += 1
        if self.quote_fn is not None:
            return self.quote_fn()
        s = self.server_now() - self.quote_lag
        if self.quote_period:
            s = (s // self.quote_period) * self.quote_period
        return types.SimpleNamespace(bid=1.1, ask=1.1002, time=int(s), time_msc=int(s * 1000))

    def _copy(self, symbol, frm, count, flags):
        ms = int(frm.timestamp() * 1000)
        return tick_array([r for r in self.rows if r[0] >= ms][:count])

    def advance(self, seconds):
        self.t += seconds

    def server_now(self):
        return self.t + self.tz * H

    def feed(self, age_sec, n=5):
        """n more ticks, the newest `age_sec` old in SERVER time (stamped by the server clock as it is NOW)."""
        newest = int((self.server_now() - age_sec) * 1000)
        self.rows += [(newest - (n - 1 - k) * 100, 1.1, 1.1002) for k in range(n)]

    def trade(self):
        """An ordinary open-market batch is consumed (the driver's silence clock starts): the cursor was seeded from the first quote, so the clock moves on first."""
        self.advance(5)
        self.feed(age_sec=1)
        self.d.loop_once()
        assert self.d.feed.n >= 5, "the rig did not consume the batch"

    def go(self, hours, tz):
        """The weekend passes (market closed) and the broker's clock now reads local + tz."""
        self.t += hours * H
        self.tz = tz


def step(w, seconds=1.0):
    """The local clock moves on, then one poll of the driver. Returns the LiveFatal it raised, or None."""
    w.advance(seconds)
    try:
        w.d.loop_once()
    except LiveFatal as e:
        return e
    return None


def _alerts(d, needle):
    return [a for a in d.alerter.history if needle in str(a)]


def _open(tmp_path, tz_before, tz_after, **kw):
    """A trading day under the old clock (a batch is consumed: the silence clock starts), a closed weekend, and the broker's clock now reads tz_after."""
    w = World(tmp_path, tz_before, **kw)
    w.trade()
    assert w.d.feed.n == 5
    w.go(60, tz_after)
    return w


def test_the_autumn_change_does_not_kill_the_bot_at_the_open(tmp_path):
    w = _open(tmp_path, 3, 2)                            # +3 -> +2 over the weekend; the open brings ticks of the NEW server clock
    sent, reads = len(w.stub.sent), w.reads
    w.feed(age_sec=1)
    assert step(w, 0.0) is None and w.d.feed.n == 5, "the first poll of the open must HOLD the batch (not consume it, not die)"
    assert len(w.stub.sent) == sent and not _alerts(w.d, "offset changed")
    assert w.reads - reads == 1, "one read of the quote per poll, no more"
    assert step(w, 2.0) is None, "FATAL at the open: this is exactly what the change of the broker's summer time does without the patch"
    assert w.d.server_offset_sec == 2 * H
    assert w.d.feed.n == 10, "the held batch was not consumed once the offset followed"
    assert len(_alerts(w.d, "server time offset changed")) == 1


def test_the_spring_change_makes_the_guard_strict_again(tmp_path):
    w = _open(tmp_path, 2, 3)                            # +2 -> +3: the bot's server_now is an hour BEHIND, every batch looks like it comes from the future
    w.feed(age_sec=1)
    assert step(w, 0.0) is None and w.d.feed.n == 5
    assert step(w, 2.0) is None
    assert w.d.server_offset_sec == 3 * H, "the offset did not follow: the stale guard stays an hour blind"
    assert w.d.feed.n == 10
    assert len(_alerts(w.d, "server time offset changed")) == 1


def test_a_quiet_quote_is_waited_for_not_given_up_on(tmp_path):
    w = _open(tmp_path, 3, 2)
    w.quote_period = 55.0                                # a quiet cross: the terminal's quote changes once in 55 s
    w.feed(age_sec=1)
    err = None
    for _ in range(120):
        err = step(w, 1.0)
        if err or w.d.server_offset_sec == 2 * H:
            break
    assert err is None and w.d.server_offset_sec == 2 * H, "a quote that changes every 55 s must be enough (the old patch waited 10 s and the bot died as before)"


def test_the_hold_lasts_exactly_the_window(tmp_path):
    w = _open(tmp_path, 3, 2)
    sent = len(w.stub.sent)
    frozen = int(w.server_now())
    w.quote_fn = lambda: types.SimpleNamespace(bid=1.1, ask=1.1002, time=frozen, time_msc=frozen * 1000)      # a quote that never moves, stamped like the NEW server clock
    w.feed(age_sec=1)
    for _ in range(17):                                  # 10 s ... 170 s
        assert step(w, 10.0) is None, "the hold ended early"
    assert w.d.feed.n == 5 and len(w.stub.sent) == sent, "something was consumed or sent during the hold"
    err = step(w, 20.0)                                  # 190 s
    assert isinstance(err, LiveFatal), "the hold never ends: a dead feed would keep the bot blind for ever"
    assert w.d.server_offset_sec == 3 * H, "a shift was adopted on a quote that does not move: the market may simply be closed"
    assert _alerts(w.d, "did not move"), "the refusal must say why"


def test_a_quote_that_changes_its_unit_is_not_a_moving_quote(tmp_path):
    w = _open(tmp_path, 3, 2)
    calls = {"n": 0}

    def mixed():
        calls["n"] += 1
        s = w.server_now()
        return types.SimpleNamespace(bid=1.1, ask=1.1002, time=int(s), time_msc=int(s * 1000) if calls["n"] == 1 else 0)    # milliseconds on the first read only

    w.quote_fn = mixed
    w.feed(age_sec=1)
    assert step(w, 0.0) is None
    err = None
    for _ in range(25):
        err = step(w, 10.0)
        if err:
            break
    assert isinstance(err, LiveFatal) and w.d.server_offset_sec == 3 * H, "milliseconds against seconds counted as movement"


def test_a_batch_that_is_really_an_hour_old_after_a_feed_gap_is_fatal_at_once(tmp_path):
    w = World(tmp_path, 3)
    w.trade()                                            # an open market: a batch is consumed
    w.advance(3700)                                      # the feed is cut for an hour ...
    w.feed(age_sec=3600)                                 # ... and the terminal hands over history
    reads = w.reads
    err = step(w, 0.0)
    assert isinstance(err, LiveFatal), "an hour-old batch in an open market was consumed: the 27.08 incident"
    assert w.reads == reads, "no closed market precedes this batch: nothing to read the quote for"
    assert w.d.server_offset_sec == 3 * H and not _alerts(w.d, "offset changed") and _alerts(w.d, "NOT followed")


def test_the_quote_api_an_hour_below_the_history_api_cannot_make_history_pass_for_live(tmp_path):
    """The independent review of 07.10 (D1): after a feed gap the quote is stamped exactly an hour below the history; the first version of the patch adopted that offset and traded the stale batch."""
    w = World(tmp_path, 3)
    w.trade()
    sent = len(w.stub.sent)
    w.advance(3700)
    w.quote_fn = lambda: types.SimpleNamespace(bid=1.1, ask=1.1002, time=int(w.server_now() - 3600), time_msc=int((w.server_now() - 3600) * 1000))
    w.feed(age_sec=3600)
    err = step(w, 0.0)
    assert isinstance(err, LiveFatal) and len(w.stub.sent) == sent, "history was traded as live"
    assert w.d.server_offset_sec == 3 * H


def test_a_stale_batch_after_a_weekend_with_the_clock_unchanged_is_still_fatal(tmp_path):
    w = _open(tmp_path, 3, 3)                            # the weekend passes, the clock does NOT change; the feed hands over a batch an hour old
    w.feed(age_sec=3600)
    assert step(w, 0.0) is None                          # held: nothing is known yet
    err = step(w, 2.0)
    assert isinstance(err, LiveFatal), "the live quote proves the offset right: the batch really is history"
    assert w.d.server_offset_sec == 3 * H and not _alerts(w.d, "offset changed")
    assert not _alerts(w.d, "NOT followed"), "the live quote PROVED the offset right: that is no refusal, the FATAL's own text says the batch is history"


def test_a_shift_that_is_not_a_whole_hour_is_refused(tmp_path):
    w = _open(tmp_path, 3, 2.25)                         # 45 minutes: not summer time, nothing to follow
    w.feed(age_sec=1)
    step(w, 0.0)
    err = step(w, 2.0)
    assert isinstance(err, LiveFatal)
    assert w.d.server_offset_sec == 3 * H
    assert _alerts(w.d, "NOT followed") and _alerts(w.d, "whole-hour")


def test_a_shift_the_wrong_way_for_the_batch_is_refused(tmp_path):
    w = _open(tmp_path, 3, 2)
    w.quote_fn = lambda: types.SimpleNamespace(bid=1.1, ask=1.1002, time=int(w.server_now() + 7200), time_msc=int((w.server_now() + 7200) * 1000))      # the quote implies +4 h
    w.feed(age_sec=1)
    step(w, 0.0)
    err = step(w, 2.0)
    assert isinstance(err, LiveFatal) and w.d.server_offset_sec == 3 * H, "a stale-looking batch needs a LOWER offset, not a higher one"
    assert _alerts(w.d, "wrong way")
    w2 = _open(tmp_path / "spring", 2, 3)
    w2.quote_fn = lambda: types.SimpleNamespace(bid=1.1, ask=1.1002, time=int(w2.server_now() - 7200), time_msc=int((w2.server_now() - 7200) * 1000))   # the quote implies +1 h
    w2.feed(age_sec=1)
    step(w2, 0.0)
    step(w2, 2.0)
    assert w2.d.server_offset_sec == 2 * H, "a future-looking batch needs a HIGHER offset, not a lower one"
    assert _alerts(w2.d, "wrong way")


def test_polls_that_break_off_for_a_minute_restart_the_proof(tmp_path):
    """A loop that stalled for 100 s has not WATCHED the quote move: the episode starts again, the batch is held one more poll."""
    w = _open(tmp_path, 3, 2)
    w.feed(age_sec=1)
    assert step(w, 0.0) is None                          # the hold begins
    assert step(w, 100.0) is None and w.d.server_offset_sec == 3 * H, "the offset followed on a stamp compared with a read made 100 s ago"
    assert step(w, 2.0) is None and w.d.server_offset_sec == 2 * H, "two polls two seconds apart are the proof"


def test_a_clock_that_flips_with_the_market_open_is_refused_and_said_once(tmp_path):
    """No closed market precedes it (the broker does not do this): the stale guard stays an hour blind - as before the patch - but the log says so once, not at every batch."""
    w = World(tmp_path, 2)
    w.trade()
    w.tz = 3                                             # the server clock jumps while ticks are flowing: every batch looks an hour in the FUTURE
    for _ in range(6):
        w.feed(age_sec=1)
        assert step(w, 2.0) is None
    assert w.d.server_offset_sec == 2 * H
    assert len(_alerts(w.d, "NOT followed")) == 1, "a refusal must be said once per 30 minutes, not once per batch"


def test_an_offset_that_would_still_leave_the_batch_off_is_not_adopted(tmp_path):
    w = _open(tmp_path, 3, 2)
    w.feed(age_sec=1 + 400)                              # the newest tick is 400 s old even under the NEW clock: history, not a clock change
    step(w, 0.0)
    err = step(w, 2.0)
    assert isinstance(err, LiveFatal) and w.d.server_offset_sec == 3 * H
    assert _alerts(w.d, "still leave the batch")


def test_a_first_measurement_a_grid_step_off_is_corrected_by_the_real_change(tmp_path):
    w = World(tmp_path, 3, first_quote_lag=600.0)        # the first quote was ten minutes old: the offset sat at +2.75 h
    assert w.d.server_offset_sec == 2.75 * H
    w.trade()
    w.go(60, 2)
    w.feed(age_sec=1)
    step(w, 0.0)
    assert step(w, 2.0) is None and w.d.server_offset_sec == 2 * H, "a real +3 -> +2 change is 45 minutes against an offset that was already a grid step off"


def test_a_negative_offset_is_never_adopted(tmp_path):
    w = World(tmp_path, 0)                               # a broker on UTC: offset 0
    assert w.d.server_offset_sec == 0
    w.trade()
    w.go(60, -1)                                         # the clock "changes" to -1 h: the driver never uses an offset below zero
    w.feed(age_sec=1)
    step(w, 0.0)
    err = step(w, 2.0)
    assert isinstance(err, LiveFatal) and w.d.server_offset_sec == 0
    assert _alerts(w.d, "whole-hour offset between 0 and 14 h")


def test_a_terminal_that_fails_during_the_follow_up_never_kills_the_loop_by_itself(tmp_path):
    w = _open(tmp_path, 3, 2)
    w.quote_fn = lambda: (_ for _ in ()).throw(RuntimeError("the terminal went away"))
    w.feed(age_sec=1)
    err = step(w, 0.0)                                   # the read inside the follow-up raises: it is logged, the caller judges the batch as before
    assert isinstance(err, LiveFatal), "the stale batch must still be judged (FATAL as before the patch), not escape as a RuntimeError"
    assert _alerts(w.d, "internal error RuntimeError")


def test_an_ordinary_feed_lag_costs_no_extra_read_of_the_terminal(tmp_path):
    w = World(tmp_path, 3)
    w.trade()
    w.advance(H)                                         # an hour later, the offset unchanged
    w.feed(age_sec=62)                                   # T-529: a lag between the ceiling and the grace, dropped whole - no business of the offset
    reads = w.reads
    w.d.loop_once()
    assert w.d.state != "fatal" and w.reads == reads, "the offset follow-up ran for an ordinary lag"


def test_the_changes_are_capped_per_session(tmp_path):
    w = World(tmp_path, 3)
    w.trade()
    died = False
    for k in range(8):                                   # a clock that keeps flipping is not summer time
        w.go(60, 2 if w.tz == 3 else 3)
        w.feed(age_sec=1)
        if step(w, 0.0) or step(w, 2.0):
            died = True
            break
        w.advance(1)
    changes = len(_alerts(w.d, "server time offset changed"))
    assert changes == 4 and died, (changes, died)        # four followed, the fifth refused (and, in the autumn direction, FATAL as before)
    assert _alerts(w.d, "changes already followed")


def test_after_a_shift_the_guard_is_as_strict_as_before(tmp_path):
    w = _open(tmp_path, 3, 2)
    w.feed(age_sec=1)
    step(w, 0.0)
    step(w, 2.0)
    assert w.d.server_offset_sec == 2 * H
    w.advance(3 * H)
    w.feed(age_sec=2 * H)                                # history, two hours old under the NEW offset
    with pytest.raises(LiveFatal):
        w.d.loop_once()
