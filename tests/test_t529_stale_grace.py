# -*- coding: utf-8 -*-
"""T-529 (03.10.2026): a feed LAG is not history - the stale-feed guard of T-175 must not kill a bot for it.

02.10 22:26 the Alfa terminal handed all seven bots tick packs with a stale tail. Five bots dropped the stale head with a warning and went on; EURCAD (newest tick 62 s old against a 60 s
ceiling) and NZDUSD (60 s) died FATAL stale_feed on a margin of 2 s and 0 s, and a human had to restart them. The guard exists for the 27.08 incident (a two-year-old batch traded as live),
and for a batch whose NEWEST tick is merely a few minutes behind the right reaction is the one the five bots already took: do not trade it, wait for fresh ticks. So:

  * newest tick older than the ceiling (60 s) but not older than stale_batch_grace_sec (300 s = tick_resync_gap_sec): the whole batch is dropped (not stepped, not taped), the cursor moves
    past it, ONE warning per 30 s with the gap since the last poll and the terminal's link state; the bot lives;
  * older than the grace: FATAL exactly as before (27.08, 30.08), now with the same diagnostics in the message;
  * the watchdog says 'FATAL, human restart required' for a bot whose last lifecycle ended FATAL instead of promising a restart nobody performs.
"""
import json
import os
import sys
import types

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

pytestmark = pytest.mark.guard

NOW = 1_787_000_000.0            # 2026, not 1970: fromtimestamp is real


def _driver(tmp_path, clock=None, term="ok", **cfg_kw):
    from python_bridge.live.driver import LiveDriver
    from python_bridge.live.preflight import LiveConfig
    drv = LiveDriver.__new__(LiveDriver)
    drv.cfg = LiveConfig(symbol="EURCAD", magic=1, login=1, **cfg_kw)
    drv.alerts = []
    drv._alert = lambda level, msg: drv.alerts.append((level, msg))
    drv.clock_now = [NOW]
    drv._clock = clock or (lambda: drv.clock_now[0])
    drv.tick_batch = 1000
    drv._last_tick_msc = int((NOW - 3 * 365 * 86400) * 1000)       # a cursor older than every batch below
    drv._ticks_path = str(tmp_path / "ticks.bin")
    drv.fed = []
    class Feed:                                                      # n grows with what is appended, as the real feed's does: _fetch_new_ticks returns the difference
        n = 0

        def append(self, times, bids, asks):
            drv.fed.append(len(bids))
            self.n += len(bids)
    drv.feed = Feed()
    if term == "ok":
        info = lambda: types.SimpleNamespace(connected=True, ping_last=23000)             # noqa: E731
    elif term == "none":
        info = lambda: None                                                                # noqa: E731
    else:
        def info():
            raise RuntimeError("IPC gone")
    drv.batch = None
    drv.mt5 = types.SimpleNamespace(copy_ticks_from=lambda *a, **k: drv.batch, terminal_info=info)
    return drv


def _put(drv, ages):
    """The next copy_ticks_from answer: ticks that are `ages` seconds old at NOW, oldest first."""
    drv.batch = {"time_msc": np.array([int((drv.clock_now[0] - a) * 1000) for a in ages], dtype=np.int64),
                 "bid": np.array([1.4 + 0.0001 * i for i in range(len(ages))]), "ask": np.array([1.4002 + 0.0001 * i for i in range(len(ages))])}


def _fetch(drv):
    from python_bridge.live.driver import LiveDriver
    return LiveDriver._fetch_new_ticks(drv)


@pytest.mark.parametrize("age", [60.4, 62.0, 120.0, 299.0])
def test_a_batch_within_the_grace_is_dropped_whole_not_fatal(tmp_path, age):
    """RED on the old code: it raised LiveFatal for any newest tick above 60 s. The incident's own numbers (62 s, 60 s) are in the list."""
    drv = _driver(tmp_path)
    _put(drv, [age + 4.0, age + 2.0, age])
    newest = int(drv.batch["time_msc"][-1])
    assert _fetch(drv) == 0
    assert drv.fed == [] and not os.path.exists(drv._ticks_path), "a stale batch must be neither stepped nor taped"
    assert drv._last_tick_msc == newest, "the cursor must move past the dropped batch"
    warns = [m for lv, m in drv.alerts if lv == "warn"]
    assert len(warns) == 1 and "stale batch of 3 tick(s)" in warns[0] and "grace 300s" in warns[0], drv.alerts
    assert "since last poll n/a" in warns[0] and "terminal: connected=True, ping 23 ms" in warns[0], warns[0]


@pytest.mark.parametrize("age", [301.0, 3600.0, 112559.0, 2 * 365 * 86400.0])
def test_a_batch_beyond_the_grace_is_still_fatal(tmp_path, age):
    from python_bridge.live.driver import LiveFatal
    drv = _driver(tmp_path)
    _put(drv, [age + 1.0, age])
    with pytest.raises(LiveFatal) as e:
        _fetch(drv)
    msg = str(e.value)
    assert "T-175" in msg and "HISTORY" in msg and "grace 300s" in msg, msg
    assert "since last poll" in msg and "terminal: connected=True" in msg, msg


def test_grace_zero_restores_the_old_behaviour(tmp_path):
    from python_bridge.live.driver import LiveFatal
    drv = _driver(tmp_path, stale_batch_grace_sec=0.0)
    _put(drv, [64.0, 62.0])
    with pytest.raises(LiveFatal):
        _fetch(drv)


def test_the_default_grace_is_the_resync_gap_and_above_the_ceiling():
    from python_bridge.live.preflight import LiveConfig
    cfg = LiveConfig(symbol="EURCAD", magic=1, login=1)
    assert cfg.stale_batch_grace_sec == cfg.tick_resync_gap_sec == 300.0
    assert cfg.stale_batch_grace_sec > cfg.first_tick_max_age_sec == 60.0


def test_the_dropped_batch_is_not_fetched_again(tmp_path):
    drv = _driver(tmp_path)
    _put(drv, [90.0, 80.0])
    assert _fetch(drv) == 0 and len(drv.alerts) == 1
    assert _fetch(drv) == 0                                    # the terminal answers with the same ticks: all at or below the cursor
    assert len(drv.alerts) == 1 and drv._stale_batches == 1


def test_warnings_are_rate_limited_but_every_batch_is_counted(tmp_path):
    drv = _driver(tmp_path)
    for i in range(10):                                        # ten polls in five seconds, each with a newer stale tick
        drv.clock_now[0] = NOW + 0.5 * i
        _put(drv, [100.0 - i])
        assert _fetch(drv) == 0
    assert len([1 for lv, _m in drv.alerts if lv == "warn"]) == 1 and drv._stale_batches == 10
    drv.clock_now[0] = NOW + 31.0                              # half a minute later the lag is still there: say so again
    _put(drv, [100.0])
    assert _fetch(drv) == 0
    warns = [m for lv, m in drv.alerts if lv == "warn"]
    assert len(warns) == 2 and "11 stale batch(es) in a row" in warns[1], warns


def test_a_fresh_batch_after_the_lag_is_traded_and_resets_the_episode(tmp_path):
    drv = _driver(tmp_path)
    _put(drv, [100.0])
    assert _fetch(drv) == 0
    drv.clock_now[0] = NOW + 5.0
    _put(drv, [3.0, 1.0])
    assert _fetch(drv) == 2 and drv.fed == [2] and os.path.getsize(drv._ticks_path) == 2 * 24
    assert ("info", "feed fresh again after 1 stale batch(es) dropped whole") in drv.alerts
    assert drv._stale_batches == 0 and drv._stale_warn_clock is None


def test_the_stale_head_of_a_fresh_batch_is_still_dropped_and_carries_the_diagnostics(tmp_path):
    """The five bots of 02.10 22:26: the newest tick is fresh, the head is stale - dropped tick by tick, as since P2 (29.09), now with the diagnostics."""
    drv = _driver(tmp_path)
    _put(drv, [90.0, 70.0, 5.0, 2.0])
    assert _fetch(drv) == 2
    warns = [m for lv, m in drv.alerts if lv == "warn"]
    assert len(warns) == 1 and "2 stale tick(s) of EURCAD dropped from the head of a batch" in warns[0], warns
    assert "since last poll n/a" in warns[0] and "terminal: connected=True" in warns[0], warns[0]


def test_the_gap_since_the_last_poll_is_reported(tmp_path):
    drv = _driver(tmp_path)
    _put(drv, [100.0])
    _fetch(drv)
    drv.clock_now[0] = NOW + 12.5
    _put(drv, [100.0 - 12.5 + 1.0])
    drv._stale_warn_clock = None                               # let the second warning through
    _fetch(drv)
    assert "since last poll 12.5s" in [m for lv, m in drv.alerts if lv == "warn"][-1]


@pytest.mark.parametrize("term, word", [("none", "terminal_info() is None"), ("broken", "terminal_info unavailable")])
def test_the_diagnostics_never_raise(tmp_path, term, word):
    from python_bridge.live.driver import LiveFatal
    drv = _driver(tmp_path, term=term)
    _put(drv, [100.0])
    assert _fetch(drv) == 0 and word in drv.alerts[0][1]
    drv2 = _driver(tmp_path, term=term)
    _put(drv2, [4000.0])
    with pytest.raises(LiveFatal) as e:
        _fetch(drv2)
    assert word in str(e.value)


def test_a_closed_market_and_a_fresh_seed_are_untouched(tmp_path):
    """The weekend start of 30.08 and the fresh seed: no ticks come back, nothing happens, nothing is fatal (the existing T-175 tests, kept here so the T-529 edit is judged next to them)."""
    drv = _driver(tmp_path)
    drv._last_tick_msc = None
    drv.mt5.symbol_info_tick = lambda s: types.SimpleNamespace(time_msc=int((NOW - 112507) * 1000))
    drv.batch = None
    assert _fetch(drv) == 0 and drv.alerts == []


# ------------------------------------------------------------------------------------------------------------------------------------------------ the watchdog

def _watchdog():
    import importlib.util
    spec = importlib.util.spec_from_file_location("live_watchdog_t529", os.path.join(ROOT, "scripts", "live_watchdog.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


FATAL_LINE = ("2026-10-02 22:26:05 [FATAL] FATAL: FATAL on stale_feed: retcode 0 newest fetched tick of EURCADrfd is 62s old (ceiling 60s) - this batch is HISTORY")
# a FATAL the self-healing does NOT raise a bot from (T-563, 06.10: only a gap of the feed is its business): a symbol the broker closed
HUMAN_FATAL_LINE = ("2026-10-02 22:26:05 [FATAL] FATAL: FATAL on preflight: retcode 0 A7: EURCADrfd trade mode 0 != FULL(4) - trading stopped, human restart required")


def _bot(tmp_path, lines):
    state_dir = tmp_path / "bot_state"
    state_dir.mkdir()
    (state_dir / "alerts.log").write_text("\n".join(lines) + "\n", encoding="utf-8")
    cfg = tmp_path / "live_x.json"
    cfg.write_text(json.dumps({"state_dir": str(state_dir)}), encoding="utf-8")
    man = tmp_path / "autostart.json"
    man.write_text(json.dumps({"bots": [{"name": "X", "config": str(cfg), "enabled": True}]}), encoding="utf-8")
    return str(man), str(state_dir / "alerts.log")


def _cycle(wd, monkeypatch, man, state):
    seen = {"log": [], "speak": [], "recovery": 0}
    monkeypatch.setattr(wd, "bot_processes", dict)
    monkeypatch.setattr(wd, "yield_reason", lambda *a, **k: "")
    monkeypatch.setattr(wd, "gateway_paths", lambda m: [])
    monkeypatch.setattr(wd, "_paused_dirs", lambda: set())
    monkeypatch.setattr(wd, "collect_fills", lambda *a, **k: None)
    monkeypatch.setattr(wd, "save_state", lambda st: None)
    monkeypatch.setattr(wd, "heal_pass", lambda *a, **k: [])        # the self-healing (T-562/T-563) is judged in tests/test_live_watchdog_heal_glue.py: this file pins the cycle's own alerts
    monkeypatch.setattr(wd, "log", seen["log"].append)
    monkeypatch.setattr(wd, "speak", lambda m, severity="warn": seen["speak"].append((m, severity)))
    monkeypatch.setattr(wd, "run_recovery", lambda *a, **k: seen.__setitem__("recovery", seen["recovery"] + 1))
    wd.cycle(man, 900.0, 900.0, state, 180.0)
    return seen


def test_fatal_ended_reads_the_last_lifecycle_like_the_recovery_script(tmp_path):
    wd = _watchdog()
    up = "2026-10-02 06:14:00 [INFO] live driver up"
    lock = "2026-10-02 23:00:00 [FATAL] FATAL: another instance holds bot.lock (human restart required)"
    _man, a = _bot(tmp_path, [up, "x", FATAL_LINE])
    assert wd.fatal_ended(a) == FATAL_LINE
    open(a, "w", encoding="utf-8").write("\n".join([FATAL_LINE, up, "heartbeat"]) + "\n")          # a FATAL BEFORE the last start belongs to an older lifecycle
    assert wd.fatal_ended(a) is None
    open(a, "w", encoding="utf-8").write("\n".join([up, lock]) + "\n")                              # the lock-race loser's line is not this bot's ending (T-235)
    assert wd.fatal_ended(a) is None
    assert wd.fatal_ended(os.path.join(os.path.dirname(a), "nothing.log")) is None


def test_a_bot_that_ended_fatal_gets_the_honest_message_and_no_recovery(tmp_path, monkeypatch):
    """RED on the old code: it logged 'PROCESS DOWN - restarting', said 'Перезапускаю' and called live_recovery.ps1, which skips FATAL-ended bots by design."""
    wd = _watchdog()
    man, _a = _bot(tmp_path, ["2026-10-02 06:14:00 [INFO] live driver up", HUMAN_FATAL_LINE])
    state = {}
    seen = _cycle(wd, monkeypatch, man, state)
    assert seen["recovery"] == 0, "the recovery script restarts nobody after FATAL: calling it promises what is not done"
    msg = [m for m in seen["log"] if "PROCESS DOWN" in m]
    assert len(msg) == 1 and "after FATAL" in msg[0] and "human restart required" in msg[0] and "preflight" in msg[0], seen["log"]
    assert "restarting" not in msg[0]
    assert len(seen["speak"]) == 1 and "нужен человек" in seen["speak"][0][0] and seen["speak"][0][1] == "crit", seen["speak"]
    seen2 = _cycle(wd, monkeypatch, man, state)                  # the same state, the same dead bot: said once, not every cycle
    assert [m for m in seen2["log"] if "PROCESS DOWN" in m] == [] and seen2["speak"] == [] and seen2["recovery"] == 0


def test_a_bot_that_ended_in_a_feed_gap_is_the_self_healings_not_a_human_alarm(tmp_path, monkeypatch):
    """T-563 (06.10, the operator's yes): the stale_feed FATAL of this very file's incident is the one FATAL the watchdog's self-healing raises a bot from - when the probe proves the
    feed is back and the market is open. The ordinary recovery still restarts nobody, and the message is a warning, not 'a human is needed'."""
    wd = _watchdog()
    man, _a = _bot(tmp_path, ["2026-10-02 06:14:00 [INFO] live driver up", FATAL_LINE])
    state = {}
    seen = _cycle(wd, monkeypatch, man, state)
    assert seen["recovery"] == 0
    msg = [m for m in seen["log"] if "PROCESS DOWN" in m]
    assert len(msg) == 1 and "after FATAL of the feed" in msg[0] and "self-healing" in msg[0] and "stale_feed" in msg[0], seen["log"]
    assert len(seen["speak"]) == 1 and "разрыва ленты" in seen["speak"][0][0] and seen["speak"][0][1] == "warn", seen["speak"]
    seen2 = _cycle(wd, monkeypatch, man, state)
    assert [m for m in seen2["log"] if "PROCESS DOWN" in m] == [] and seen2["speak"] == []


def test_a_bot_that_died_without_fatal_is_still_restarted(tmp_path, monkeypatch):
    wd = _watchdog()
    man, _a = _bot(tmp_path, ["2026-10-02 06:14:00 [INFO] live driver up", "2026-10-02 07:00:00 [INFO] heartbeat"])
    seen = _cycle(wd, monkeypatch, man, {})
    assert seen["recovery"] == 1 and any("PROCESS DOWN - restarting" in m for m in seen["log"]), seen
    assert seen["speak"] and "Перезапускаю" in seen["speak"][0][0]
