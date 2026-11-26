"""dw-08 (c): lever_gate.intervals / clip / share_of_days / gate_days / gate_for on synthetic inputs. Causality violations of intervals live in test_dw08_findings.py."""
import numpy as np
import pytest

from test_dw08_common import SEEDS
import lever_gate as G
import safety_index as SI
import t510_regime_markers as T

pytestmark = pytest.mark.guard    # synthetic inputs, quick: runs on every commit (landed from a cloud run, 02.10)

S = G.SECONDS_DAY


def _ref_intervals(days, votes, min_votes=2, merge_gap=3):
    """Independent reference of the CAUSAL rule (T-521, dw-08 F01), built from a set of covered days instead of merged intervals: an on-day covers itself and, when the next trading day is
    within merge_gap calendar days, the NON-TRADING days between them (a weekend, a holiday); touching covered days are one interval. A trading day that voted off is covered only by its own vote."""
    days = [int(d) for d in days]
    cover = set()
    for i, (d, v) in enumerate(zip(days, votes)):
        if v >= min_votes:
            cover.add(d)
            if i + 1 < len(days) and days[i + 1] - d <= merge_gap:
                cover.update(range(d + 1, days[i + 1]))
    out = []
    for d in sorted(cover):
        if out and out[-1][1] == d:
            out[-1][1] = d + 1
        else:
            out.append([d, d + 1])
    return [[a * S, b * S] for a, b in out]


def _random_days(seed, n=300):
    rs = np.random.default_rng(seed)
    days = 15000 + np.cumsum(rs.choice([1, 1, 1, 1, 3, 2], n))              # weekday-ish gaps, strictly increasing
    votes = rs.choice([-1, 0, 1, 2, 3], n, p=[0.1, 0.4, 0.2, 0.2, 0.1])
    return days.astype(np.int64), votes.astype(int)


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("min_votes,gap", [(2, 3), (1, 3), (3, 3), (2, 0), (2, 1), (2, 7)])
def test_intervals_match_reference_and_are_well_formed(seed, min_votes, gap):
    days, votes = _random_days(seed)
    iv = G.intervals(days, votes, min_votes=min_votes, merge_gap=gap)
    assert iv == _ref_intervals(days, votes, min_votes, gap)
    assert all(a < b and a % S == 0 and b % S == 0 for a, b in iv)
    assert all(iv[i][1] < iv[i + 1][0] + 1 for i in range(len(iv) - 1)) and all(iv[i][1] <= iv[i + 1][0] for i in range(len(iv) - 1))
    # every on-day is inside an interval; every undefined (-1) day with no on-day neighbours inside the gap is outside
    for d, v in zip(days.tolist(), votes.tolist()):
        if v >= min_votes:
            assert any(a <= d * S < b for a, b in iv)


def test_intervals_merge_gap_boundary():
    on = lambda ds: G.intervals(np.array(ds, dtype=np.int64), np.full(len(ds), 2))
    assert on([4, 7]) == [[4 * S, 8 * S]]                                    # Friday .. Monday (gap 3): one interval
    assert on([4, 8]) == [[4 * S, 5 * S], [8 * S, 9 * S]]                    # gap 4: two
    assert on([0, 3]) == [[0, 4 * S]]                                        # Monday .. Thursday merge too (gap 3 is by calendar days)
    assert on([0, 1, 2]) == [[0, 3 * S]]
    assert on([5, 5]) == [[5 * S, 6 * S]]                                    # a duplicated day is one interval


def test_intervals_empty_and_all_off():
    assert G.intervals(np.array([], dtype=np.int64), np.array([], dtype=int)) == []
    assert G.intervals(np.arange(10, dtype=np.int64), np.full(10, -1)) == []
    assert G.intervals(np.arange(10, dtype=np.int64), np.full(10, 1)) == []


def test_intervals_minus_one_is_never_on_and_min_votes_is_inclusive():
    d = np.arange(5, dtype=np.int64) + 100
    v = np.array([-1, 1, 2, 3, -1])
    assert G.intervals(d, v) == [[102 * S, 104 * S]]
    assert G.intervals(d, v, min_votes=3) == [[103 * S, 104 * S]]
    assert G.intervals(d, v, min_votes=1) == [[101 * S, 104 * S]]


def test_intervals_returns_plain_lists_of_python_ints():
    iv = G.intervals(np.array([4, 7], dtype=np.int64), np.array([2, 2]))
    assert all(type(x) is int for p in iv for x in p) and all(type(p) is list and len(p) == 2 for p in iv)


# ---- clip

def test_clip_edges():
    iv = [[10 * S, 20 * S], [30 * S, 40 * S]]
    assert G.clip(iv, 0, 100 * S) == iv
    assert G.clip(iv, 20 * S, 30 * S) == []                                  # touching ends only: half-open, nothing inside
    assert G.clip(iv, 15 * S, 35 * S) == [[15 * S, 20 * S], [30 * S, 35 * S]]
    assert G.clip(iv, 12 * S, 12 * S) == []                                  # an empty window
    assert G.clip(iv, 50 * S, 10 * S) == []                                  # an inverted window
    assert G.clip([], 0, 10) == []
    assert G.clip(iv, 10 * S, 20 * S) == [iv[0]]
    assert G.clip(iv, 10 * S - 1, 10 * S + 1) == [[10 * S, 10 * S + 1]]


@pytest.mark.parametrize("seed", SEEDS)
def test_clip_matches_second_by_second_membership(seed):
    rs = np.random.default_rng(seed)
    cuts = np.sort(rs.integers(0, 200, 8))
    iv = [[int(cuts[0]), int(cuts[1])], [int(cuts[2]), int(cuts[3])], [int(cuts[4]), int(cuts[5])]]
    iv = [p for p in iv if p[0] < p[1]]
    a, b = sorted(rs.integers(0, 200, 2).tolist())
    inside = lambda t, ivs: any(s <= t < e for s, e in ivs)
    out = G.clip(iv, a, b)
    for t in range(0, 200):
        assert inside(t, out) == (inside(t, iv) and a <= t < b)


# ---- share_of_days

def test_share_of_days_edges():
    iv = [[10 * S, 20 * S]]
    assert G.share_of_days(iv, 0, 100 * S) == pytest.approx(0.10)
    assert G.share_of_days(iv, 10 * S, 20 * S) == pytest.approx(1.0)
    assert G.share_of_days(iv, 0, 15 * S) == pytest.approx(5 / 15)
    assert G.share_of_days([], 0, 100 * S) == 0.0
    assert G.share_of_days(iv, 30 * S, 40 * S) == 0.0
    assert G.share_of_days(iv, 5, 5) == 0.0                                  # an empty window does not divide by zero
    assert G.share_of_days(iv, 40 * S, 0) == 0.0                              # an inverted window


@pytest.mark.parametrize("seed", SEEDS)
def test_share_of_days_in_unit_interval_for_gate_output(seed):
    days, votes = _random_days(seed)
    iv = G.intervals(days, votes)
    a, b = int(days[0]) * S, int(days[-1] + 1) * S
    assert 0.0 <= G.share_of_days(iv, a, b) <= 1.0
    assert G.share_of_days(iv, a, b) >= (votes >= 2).sum() * S / (b - a) - 1e-12


# ---- gate_days / gate_for on a patched daily series (no tape, no pyarrow)

def _daily(n=500, seed=3):
    rs = np.random.default_rng(seed)
    px = 100 + np.cumsum(rs.standard_normal(n)) * 0.2
    hi, lo = px + np.abs(rs.standard_normal(n)) * 0.3 + 0.1, px - np.abs(rs.standard_normal(n)) * 0.3 - 0.1
    hi[400:420] += 3.0
    lo[400:420] -= 3.0
    return {"day": 15000 + np.arange(n), "high": hi, "low": lo, "ticks": 1000 + rs.integers(0, 200, n).astype(float) + np.where((np.arange(n) >= 400) & (np.arange(n) < 420), 2000, 0)}


def test_gate_days_uses_market_votes_and_handles_missing_tape(monkeypatch):
    d = _daily()
    monkeypatch.setattr(T, "daily", lambda sym, tape: d)
    days, votes = G.gate_days("X", "ours")
    exp, _ = SI.market_votes(T.range_pct(d), d["ticks"])
    assert days.dtype == np.int64 and votes.dtype.kind == "i" and np.array_equal(votes, exp) and np.array_equal(days, d["day"])
    monkeypatch.setattr(T, "daily", lambda sym, tape: {})
    assert G.gate_days("X", "ours") == (None, None)


def test_gate_for_clips_to_era_window_and_empty_tape(monkeypatch):
    import t508_floor_levers as L
    d = _daily()
    monkeypatch.setattr(T, "daily", lambda sym, tape: d)
    monkeypatch.setattr(T, "era_windows", lambda: {"e": ("2011-10-01", "2011-11-01")})
    monkeypatch.setattr(L, "_ep", lambda s: {"2011-10-01": 15200 * S, "2011-11-01": 15600 * S}[s])
    full = G.intervals(*G.gate_days("X", "ours"))
    got = G.gate_for("X", "e")
    assert got == G.clip(full, 15200 * S, 15600 * S) and got and all(15200 * S <= a < b <= 15600 * S for a, b in got)
    assert any(a <= (15000 + 405) * S < b for a, b in got), "the injected storm of days 400-420 must be inside the gate"
    monkeypatch.setattr(T, "daily", lambda sym, tape: {})
    assert G.gate_for("X", "e") == []


def test_gate_does_not_use_whole_series_alarm():
    import inspect
    for mod in (G, SI):
        assert "alarm_by_burden" not in inspect.getsource(mod)
    for fn in (SI.market_votes, G.gate_days, G.intervals):
        assert "alarm_by_burden" not in inspect.getsource(fn)


def test_self_tests_pass():
    assert G.self_test() == 0
