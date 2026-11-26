"""dw-08 (b): safety_index levels, runs, history_cell, alert_on_change as a state machine, run_now exit codes. Everything seeded and offline (no MT5, no pyarrow)."""
import itertools
import json
import sys
import types

import numpy as np
import pytest

from test_dw08_common import SEEDS, same
import t510_regime_markers as T
import safety_index as SI

pytestmark = pytest.mark.guard    # synthetic inputs, quick: runs on every commit (landed from a cloud run, 02.10)

NAN = float("nan")


# ---- level_of / levels_of

@pytest.mark.parametrize("v,m,want", [
    (64.0, 2, 2), (64.0, 1, 1), (64.0, 0, 1), (63.999999, 3, 0), (0.0, 0, 0), (-5.0, 3, 0),
    (64.0, 3, 2), (1e9, 2, 2), (float("inf"), 2, 2), (64.0, -1, -1), (10.0, -1, -1), (NAN, 2, -1), (None, 2, -1), (-1.0, -1, -1),
])
def test_level_of_boundaries(v, m, want):
    assert SI.level_of(v, m) == want


def test_level_of_numpy_scalars_and_threshold_constants():
    assert (SI.HEAVY_V, SI.VOTE_PCT) == (64.0, 80.0)
    assert SI.level_of(np.float64(64.0), np.int64(2)) == 2 and SI.level_of(np.float32(63.99), np.int32(2)) == 0


def test_levels_of_vectorised_matches_scalar_rule_random():
    for seed in SEEDS:
        rs = np.random.default_rng(seed)
        v = rs.choice([0.0, 1.0, 63.0, 64.0, 65.0, 200.0, NAN], 300)
        m = rs.integers(-1, 4, 300)
        got = SI.levels_of(v, m)
        assert got.tolist() == [SI.level_of(a, int(b)) for a, b in zip(v, m)]
        assert set(got.tolist()) <= {-1, 0, 1, 2}
        assert (got[np.isnan(v) | (m < 0)] == -1).all()


# ---- runs

def test_runs_examples():
    assert SI.runs(np.array([], dtype=bool)) == []
    assert SI.runs(np.array([False, False])) == []
    assert SI.runs(np.array([True])) == [1]
    assert SI.runs(np.array([True, True, False, True, False, False, True, True, True])) == [2, 1, 3]
    assert SI.runs(np.array([1, 1, 0, 1])) == [2, 1]                       # int flags work like bools


@pytest.mark.parametrize("seed", SEEDS)
def test_runs_matches_groupby(seed):
    f = np.random.default_rng(seed).random(300) < 0.5
    assert SI.runs(f) == [len(list(g)) for k, g in itertools.groupby(f.tolist()) if k]


# ---- history_cell

def _cell(seed, ndays=60, bind=None):
    rs = np.random.default_rng(seed)
    ep = np.concatenate([(15000 + d) * T.SECONDS_DAY + np.arange(24) * 3600 for d in range(ndays)])
    n = len(ep)
    fl = -np.cumsum(np.abs(rs.standard_normal(n))) * (rs.random(n) < 0.3)
    mg = np.where(rs.random(n) < 0.8, rs.choice([0.01, 0.02, 0.64, 1.28], n), 0.0)
    return {"ep": ep, "fl": fl, "mg": mg, "years": ndays / 365.0, "bind": bind}, np.arange(15000, 15000 + ndays), rs


def _naive_ahead(flag, ok, lev, k):
    n = len(flag)
    ahead = [bool(flag[i + 1:i + 1 + k].any()) for i in range(n)]
    cand = [bool(ok[i]) and i < n - k for i in range(n)]
    return ahead, cand


@pytest.mark.parametrize("seed", SEEDS)
def test_history_cell_matches_naive_and_ahead_tail(seed):
    cell, sday, rs = _cell(seed)
    votes = rs.integers(-1, 4, len(sday))
    out = SI.history_cell(cell, sday, votes)
    ud, dmg, flag = T.damage_days(cell)
    v = T.book_at_day_start(cell, ud)
    m = np.where(np.isnan(T.scores_on_days(ud, sday, votes.astype(float))), -1.0, T.scores_on_days(ud, sday, votes.astype(float))).astype(int)
    lev = SI.levels_of(v, m)
    ahead, cand = _naive_ahead(flag, lev >= 0, lev, SI.AHEAD)
    ahead, cand = np.array(ahead), np.array(cand)
    assert out["days"] == int((lev >= 0).sum())
    assert abs(sum(out["share"].values()) - 1.0) < 1e-9
    assert out["l2_days"] == int((cand & (lev == 2)).sum())
    if cand.any():
        assert out["base_ahead"] == pytest.approx(float(ahead[cand].mean()))
    # the last AHEAD days can never be candidates (their window is cut by the end of the tape)
    assert not cand[-SI.AHEAD:].any()
    assert out["episodes"] == len(SI.runs(lev == 2))


def test_history_cell_ahead_excludes_last_five_days_pin():
    """Level 2 on every day, damage only on the last day: no day has a COMPLETE look-ahead window that reaches it except i = n-1-AHEAD..; the tail days must not count in l2_days."""
    ndays = 30
    ep = np.concatenate([(15000 + d) * T.SECONDS_DAY + np.arange(24) * 3600 for d in range(ndays)])
    fl = np.zeros(len(ep))
    fl[-1] = -100.0                                                       # all the damage on the last day
    mg = np.full(len(ep), 64.0)                                           # V = 1 on day 1+ ... use two sizes so the unit is smaller than the book
    mg[0] = 1.0
    cell = {"ep": ep, "fl": fl, "mg": mg, "years": 1.0, "bind": None}
    sday = np.arange(15000, 15000 + ndays)
    out = SI.history_cell(cell, sday, np.full(ndays, 3))
    # days 1..29 are level 2 (day 0 has no previous day -> undefined); candidates exclude the last 5 -> days 1..24
    assert out["days"] == 29 and out["l2_days"] == 24
    assert out["l2_ahead"] == pytest.approx(1 / 24)        # only candidate day 24 sees the damage of day 29 within its 5-day window


def test_history_cell_event_level_edges():
    cell, sday, rs = _cell(1)
    votes = np.full(len(sday), 3)
    assert SI.history_cell(cell, sday, votes)["event_level"] is None            # no bind
    c2 = dict(cell, bind=int(cell["ep"][0]) - 10 * T.SECONDS_DAY)
    assert SI.history_cell(c2, sday, votes)["event_level"] is None              # bind before the first day
    c3 = dict(cell, bind=int(cell["ep"][-1]))
    assert SI.history_cell(c3, sday, votes)["event_level"] in (0, 1, 2)


def test_history_cell_votes_minus_one_make_everything_undefined():
    cell, sday, rs = _cell(2)
    out = SI.history_cell(cell, sday, np.full(len(sday), -1))
    assert out["days"] == 0 and out["episodes"] == 0 and out["l2_days"] == 0 and out["base_ahead"] is None
    assert all(x == 0.0 for x in out["share"].values())


def test_history_cell_no_book_cell_is_all_undefined():
    cell, sday, rs = _cell(3)
    cell["mg"] = np.zeros(len(cell["mg"]))
    out = SI.history_cell(cell, sday, np.full(len(sday), 3))
    assert out["days"] == 0


# ---- alert_on_change

def _rows(*levels, name="bot"):
    return [{"name": name, "symbol": "EURUSD", "level": lv, "V": 100.0, "M": 2} for lv in levels]


def _step(state, level, **kw):
    return SI.alert_on_change(_rows(level, **kw), alert=False, state_file=str(state), log=lambda *_: None)


def test_alert_only_on_rise(tmp_path):
    st = tmp_path / "s.json"
    seq = [0, 0, 1, 1, 2, 2, 1, 2, 0, 2]
    got = [len(_step(st, lv)) for lv in seq]
    assert got == [0, 0, 1, 0, 1, 0, 0, 1, 0, 1]
    assert json.loads(st.read_text(encoding="utf-8")) == {"bot": 2}


def test_alert_not_for_level_zero_or_undefined_first_run(tmp_path):
    assert _step(tmp_path / "a.json", 0) == [] and _step(tmp_path / "b.json", -1) == []


def test_alert_state_keeps_unread_bots(tmp_path):
    st = tmp_path / "s.json"
    _step(st, 2, name="a")
    _step(st, 0, name="b")
    assert json.loads(st.read_text(encoding="utf-8")) == {"a": 2, "b": 0}
    assert _step(st, 2, name="a") == []                                       # a was not read in between: its return is not a rise


def test_alert_keyed_by_name_then_symbol(tmp_path):
    st = tmp_path / "s.json"
    rows = [{"symbol": "EURUSD", "level": 1, "V": 70.0, "M": 0}]
    assert len(SI.alert_on_change(rows, alert=False, state_file=str(st), log=print)) == 1
    assert json.loads(st.read_text(encoding="utf-8")) == {"EURUSD": 1}


def test_alert_sends_through_stan_alert_and_survives_its_failure(tmp_path, monkeypatch):
    sent = []
    fake = types.SimpleNamespace(notify=lambda src, msg, severity: sent.append((src, severity)))
    monkeypatch.setitem(sys.modules, "stan_alert", fake)
    out = SI.alert_on_change(_rows(2), alert=True, state_file=str(tmp_path / "s.json"), log=print)
    assert len(out) == 1 and sent == [("safety_index.py", "warn")]
    def boom(*a, **k):
        raise RuntimeError("down")
    monkeypatch.setitem(sys.modules, "stan_alert", types.SimpleNamespace(notify=boom))
    logs = []
    out = SI.alert_on_change(_rows(1, name="other"), alert=True, state_file=str(tmp_path / "t.json"), log=logs.append)
    assert len(out) == 1 and logs and "не ушёл" in logs[0]


@pytest.mark.parametrize("junk", ['{"bot": 2', '', '{', 'not json', '{"bot": 2}}'])
def test_alert_half_written_state_file_is_treated_as_empty(tmp_path, junk):
    """A truncated state file must not crash the daily slice; it reads as no history (a repeat alert is the price)."""
    st = tmp_path / "s.json"
    st.write_text(junk, encoding="utf-8")
    assert len(_step(st, 2)) == 1
    assert json.loads(st.read_text(encoding="utf-8")) == {"bot": 2}


def test_alert_missing_state_file_and_missing_directory(tmp_path):
    st = tmp_path / "sub" / "dir" / "s.json"
    assert len(_step(st, 1)) == 1 and st.exists()


def test_alert_state_with_unknown_bots_is_carried_over(tmp_path):
    st = tmp_path / "s.json"
    st.write_text(json.dumps({"gone": 2}), encoding="utf-8")
    _step(st, 0)
    assert json.loads(st.read_text(encoding="utf-8")) == {"gone": 2, "bot": 0}


# ---- run_now exit codes

BOTS = [{"name": "a", "symbol": "EURUSD", "path": "p", "magic": 1, "base_lot": 0.01, "login": 1},
        {"name": "b", "symbol": "GBPUSD", "path": "p", "magic": 2, "base_lot": 0.01, "login": 1}]


def _reader(names, level=0):
    def f(bots, log=None):
        return [{"name": b["name"], "symbol": b["symbol"], "level": level, "V": 1.0, "M": 0, "open_lots": 0.0, "ranks": {"vol": NAN, "cusum": NAN, "ticks": NAN}, "login": 1} for b in bots if b["name"] in names]
    return f


def _run(tmp_path, bots, reader, alert=False):
    return SI.run_now(alert=alert, bots=bots, reader=reader, state_file=str(tmp_path / "s.json"), log_path=str(tmp_path / "l.log"))


def test_run_now_exit_codes(tmp_path, capsys):
    assert _run(tmp_path, BOTS, _reader({"a", "b"})) == 0
    assert _run(tmp_path, BOTS, _reader({"a"})) == 1
    assert _run(tmp_path, BOTS, _reader(set())) == 2
    assert _run(tmp_path, [], _reader(set())) == 2                            # an empty manifest is not a healthy slice
    log = (tmp_path / "l.log").read_text(encoding="utf-8")
    assert "НЕ ПРОЧИТАН: b" in log and "прочитано 2 из 2" in log


def test_run_now_manifest_failure_is_code_2(tmp_path, monkeypatch):
    def broken():
        raise FileNotFoundError("autostart.json")
    monkeypatch.setattr(SI, "live_bots", broken)
    assert SI.run_now(alert=False, reader=_reader({"a"}), state_file=str(tmp_path / "s.json"), log_path=str(tmp_path / "l.log")) == 2
    assert "манифест ботов не прочитан" in (tmp_path / "l.log").read_text(encoding="utf-8")


def test_run_now_logs_signal_once_per_rise_and_exit_stays_zero(tmp_path):
    assert _run(tmp_path, BOTS, _reader({"a", "b"}, level=2)) == 0
    assert _run(tmp_path, BOTS, _reader({"a", "b"}, level=2)) == 0
    log = (tmp_path / "l.log").read_text(encoding="utf-8")
    assert log.count("СИГНАЛ") == 2                                           # once per bot, the second poll is silent


def test_run_now_extra_row_not_in_manifest_does_not_hide_a_missing_bot(tmp_path):
    def rd(bots, log=None):
        return [{"name": "zzz", "symbol": "XAUUSD", "level": 0, "V": 0.0, "M": 0, "open_lots": 0.0, "ranks": {"vol": NAN, "cusum": NAN, "ticks": NAN}}]
    assert _run(tmp_path, BOTS, rd) == 1


# ---- snapshot_symbol

def _rates(n, seed=1):
    rs = np.random.default_rng(seed)
    c = 1.1 + np.cumsum(rs.standard_normal(n)) * 0.002
    r = np.zeros(n, dtype=[("high", "f8"), ("low", "f8"), ("close", "f8"), ("tick_volume", "u8")])
    r["high"], r["low"], r["close"] = c + 0.004, c - 0.004, c
    r["tick_volume"] = 10000 + rs.integers(0, 3000, n)
    return r


def test_snapshot_symbol_values_and_today_is_asked():
    pos = [types.SimpleNamespace(volume=0.64), types.SimpleNamespace(volume=0.01)]
    s = SI.snapshot_symbol("EURUSD", _rates(400), pos, 0.01, name="bot")
    assert s["V"] == pytest.approx(65.0) and s["open_lots"] == pytest.approx(0.65) and s["bars"] == 400
    assert s["M"] in (0, 1, 2, 3) and s["level"] == SI.level_of(s["V"], s["M"])
    r = _rates(400)
    rng = (r["high"] - r["low"]) / ((r["high"] + r["low"]) / 2) * 100
    votes, _ = SI.market_votes(np.r_[rng, NAN], np.r_[r["tick_volume"].astype(float), NAN])
    assert s["M"] == votes[-1]


def test_snapshot_symbol_short_history_and_zero_base_lot_are_undefined():
    s = SI.snapshot_symbol("EURUSD", _rates(30), [], 0.01)
    assert s["M"] == -1 and s["level"] == -1
    z = SI.snapshot_symbol("EURUSD", _rates(400), [types.SimpleNamespace(volume=1.0)], 0.0)
    assert np.isnan(z["V"]) and z["level"] == -1
