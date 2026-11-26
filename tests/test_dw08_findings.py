"""dw-08 FINDINGS: tests that FAIL on the current code (each is a defect or a contract gap, not a weakened test). Do not edit scripts to green them here;
the maintainer decides. Each test names the file:line it hits. Run: python -m pytest tests/test_dw08_findings.py"""
import json

import numpy as np
import pytest

from test_dw08_common import SEEDS
import lever_gate as G
import safety_index as SI

pytestmark = pytest.mark.guard

S = G.SECONDS_DAY


def _covered(iv, day):
    return any(a <= day * S < b for a, b in iv)


def test_F01_gate_membership_of_day_d_depends_on_later_votes():
    """scripts/lever_gate.py:53 (`out[-1][1] = (d + 1) * SECONDS_DAY`): the interval is stretched to a LATER on-day, so an OFF day between two on-days
    (Mon on, Tue off, Wed on) is gated, and the verdict on Tuesday depends on Wednesday's vote. In the backtest the lever sees a gate that the live indicator
    (which knows only votes[:d+1]) can never produce."""
    days = np.array([0, 1, 2], dtype=np.int64)
    votes = np.array([2, 0, 2])
    full = G.intervals(days, votes)
    cut = G.intervals(days[:2], votes[:2])                                    # what is known at the close of Tuesday's vote
    assert _covered(full, 1) == _covered(cut, 1), (full, cut)


@pytest.mark.parametrize("seed", SEEDS)
def test_F01b_random_votes_membership_is_prefix_determined(seed):
    """Same defect on random trading-day series: membership of each trading day under votes[:d+1] must equal membership under the full votes."""
    rs = np.random.default_rng(seed)
    n = 80
    days = (15000 + np.cumsum(rs.choice([1, 1, 1, 1, 3], n))).astype(np.int64)
    votes = rs.choice([0, 1, 2, 3], n, p=[0.4, 0.2, 0.2, 0.2]).astype(int)
    full = G.intervals(days, votes)
    bad = [int(days[i]) for i in range(n) if _covered(full, int(days[i])) != _covered(G.intervals(days[:i + 1], votes[:i + 1]), int(days[i]))]
    assert not bad, "days gated only because of a later on-day: %s" % bad[:5]


def test_F01c_monday_to_thursday_merge_gates_two_off_days():
    """scripts/lever_gate.py:33 MERGE_GAP_DAYS (applied at :51) = 3 and docstring 'Friday and Monday of one weekend': the code merges ANY on-days within 3 calendar days,
    so Mon(on) .. Thu(on) gates Tue and Wed (two TRADING days) on the strength of Thursday. Expected from the docstring: only a weekend gap (no trading day in between) merges."""
    days = np.array([0, 1, 2, 3], dtype=np.int64)                              # Mon..Thu
    votes = np.array([2, 0, 0, 2])
    iv = G.intervals(days, votes)
    assert not (_covered(iv, 1) or _covered(iv, 2)), iv


def test_F02_alert_on_change_unreadable_level_is_stored_and_realerts(tmp_path):
    """scripts/safety_index.py:323 (`new[key] = r["level"]` stores -1) and :324 (`r["level"] > int(old.get(key, 0))`): levels 2, -1, 2 alert TWICE.
    A bot whose slice is undefined for one day (missing bars, V is NaN) is stored as -1 and its return to level 2 is read as a rise. The comment on :320 says an unread bot keeps its level;
    an unreadable-level bot should too."""
    st = tmp_path / "s.json"
    rows = lambda lv: [{"name": "bot", "symbol": "EURUSD", "level": lv, "V": 100.0, "M": 2}]
    got = [len(SI.alert_on_change(rows(lv), alert=False, state_file=str(st), log=lambda *_: None)) for lv in (2, -1, 2)]
    assert got == [1, 0, 0], got


@pytest.mark.parametrize("junk", ["[]", "null", '"x"', '{"bot": null}', '{"bot": "high"}'])
def test_F03_alert_on_change_valid_json_of_the_wrong_shape_crashes_the_slice(tmp_path, junk):
    """scripts/safety_index.py:315-317 catches only OSError/ValueError around json.load, then :320 `dict(old)` and :324 `int(old.get(...))` raise AttributeError/TypeError/ValueError
    for a file that parses but is not {name: int}. run_now (:375) calls it unguarded, so the daily task dies with a traceback instead of treating the state as empty (as it does for a half-written file)."""
    st = tmp_path / "s.json"
    st.write_text(junk, encoding="utf-8")
    out = SI.alert_on_change([{"name": "bot", "symbol": "EURUSD", "level": 2, "V": 100.0, "M": 2}], alert=False, state_file=str(st), log=lambda *_: None)
    assert len(out) == 1


def test_F04_alert_state_is_written_in_place_not_atomically(tmp_path, monkeypatch):
    """scripts/safety_index.py:327-328 opens the state file with 'w' (truncates it) and json.dump()s into it: a kill between truncate and the final write leaves a half-written file,
    which the next run reads as EMPTY and therefore re-alerts for every bot at level >= 1. Expected: write to a temporary file and os.replace."""
    import io as _io
    st = tmp_path / "s.json"
    st.write_text(json.dumps({"bot": 2}), encoding="utf-8")
    seen = []
    real_open = _io.open

    def spy(path, mode="r", *a, **k):
        if "w" in mode:
            seen.append(str(path))
        return real_open(path, mode, *a, **k)
    monkeypatch.setattr(SI.io, "open", spy)
    SI.alert_on_change([{"name": "bot", "symbol": "EURUSD", "level": 2, "V": 100.0, "M": 2}], alert=False, state_file=str(st), log=lambda *_: None)
    assert seen and all(p != str(st) for p in seen), seen
