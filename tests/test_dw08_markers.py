"""dw-08 (a): causality and naive references of the t510 markers. Seeded random, no hypothesis."""
import numpy as np
import pytest

from test_dw08_common import SEEDS, close, naive_cusum, naive_prior_mean, naive_prior_range, naive_rank, same, series, tail_perturbed
import t510_regime_markers as T
import safety_index as SI

pytestmark = pytest.mark.guard    # synthetic inputs, quick: runs on every commit (landed from a cloud run, 02.10)

CUTS = (0, 1, 59, 60, 61, 130, 251, 300, 418)


def _cuts(seed, n):
    rs = np.random.default_rng(100 + seed)
    return sorted(set(CUTS) | set(rs.integers(0, n - 1, 4).tolist()))


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("kind", ["plain", "nan", "ties"])
def test_trailing_rank_causal_and_matches_naive(seed, kind):
    x = series(seed, nan_frac=0.08 if kind == "nan" else 0.0, tie_frac=0.4 if kind == "ties" else 0.0)
    base = T.trailing_rank(x)
    assert same(base, naive_rank(x, T.WINDOW, T.MIN_HIST))
    for i in _cuts(seed, len(x)):
        assert same(T.trailing_rank(tail_perturbed(x, i, seed))[:i + 1], base[:i + 1]), i


@pytest.mark.parametrize("window,min_hist", [(250, 60), (5, 1), (5, 5), (10, 11), (3, 2)])
def test_trailing_rank_min_hist_edges(window, min_hist):
    x = series(7, n=40, nan_frac=0.1, tie_frac=0.3)
    assert same(T.trailing_rank(x, window, min_hist), naive_rank(x, window, min_hist))


def test_trailing_rank_min_hist_first_defined_index():
    x = series(3, n=100)
    r = T.trailing_rank(x)
    assert np.isnan(r[:T.MIN_HIST]).all() and not np.isnan(r[T.MIN_HIST])
    # window shorter than min_hist can never be satisfied
    assert np.isnan(T.trailing_rank(x, window=10, min_hist=11)).all()


def test_trailing_rank_constant_series_is_50():
    r = T.trailing_rank(np.full(100, 0.7))
    assert np.isnan(r[:T.MIN_HIST]).all() and np.all(r[T.MIN_HIST:] == 50.0)


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("k", [1, 5, 7])
def test_prior_mean_causal_and_naive(seed, k):
    x = series(seed, n=200, nan_frac=0.05)
    base = T.prior_mean(x, k)
    assert close(base, naive_prior_mean(x, k))
    for i in _cuts(seed, len(x)):
        if i >= len(x) - 1:
            continue
        assert close(T.prior_mean(tail_perturbed(x, i, seed), k)[:i + 1], base[:i + 1]), i


def test_prior_mean_never_sees_own_value():
    x = series(1, n=50)
    y = x.copy()
    y[20] = 1e9
    assert same(T.prior_mean(x, 5)[:21], T.prior_mean(y, 5)[:21])
    assert T.prior_mean(y, 5)[21] > 1e7


@pytest.mark.parametrize("seed", SEEDS)
def test_prior_range_causal_and_naive(seed):
    hi = 1.1 + series(seed, n=200) * 0.1
    lo = hi - series(seed + 50, n=200) * 0.05
    base = T.prior_range(hi, lo, 5)
    assert same(base, naive_prior_range(hi, lo, 5))
    for i in _cuts(seed, len(hi)):
        if i >= len(hi) - 1:
            continue
        assert same(T.prior_range(tail_perturbed(hi, i, seed), tail_perturbed(lo, i, seed), 5)[:i + 1], base[:i + 1]), i


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("kind", ["plain", "nan", "ties"])
def test_cusum_causal_and_naive(seed, kind):
    x = series(seed, nan_frac=0.06 if kind == "nan" else 0.0, tie_frac=0.5 if kind == "ties" else 0.0)
    base = T.cusum_state(x)
    assert close(base, naive_cusum(x, 0.5, T.WINDOW, T.MIN_HIST))
    for i in _cuts(seed, len(x)):
        if i >= len(x) - 1:
            continue
        assert same(T.cusum_state(tail_perturbed(x, i, seed))[:i + 1], base[:i + 1]), i


def test_cusum_constant_series_mad_zero_stays_undefined():
    """MAD = 0 -> z never defined -> the state stays NaN for the whole series (no division by zero, no zeros)."""
    st = T.cusum_state(np.full(300, 0.7))
    assert np.isnan(st).all()


def test_cusum_mostly_constant_then_move():
    x = np.full(300, 0.7)
    x[200:] = 5.0
    st = T.cusum_state(x)
    assert close(st, naive_cusum(x, 0.5, T.WINDOW, T.MIN_HIST))
    assert np.isnan(st).all()       # observed: the trailing window is constant (MAD=0) until day 200 and a mix after it never gets MAD>0 within 100 days


def test_cusum_state_nonnegative_and_first_defined_after_min_hist():
    st = T.cusum_state(series(9))
    d = np.flatnonzero(~np.isnan(st))
    assert len(d) and d[0] == T.MIN_HIST + 1 and (st[d] >= 0).all()


@pytest.mark.parametrize("seed", SEEDS)
def test_market_votes_causal(seed):
    n = 420
    rng, ticks = series(seed, n), 1000 + series(seed + 9, n) * 100
    votes, _ = SI.market_votes(rng, ticks)
    for i in _cuts(seed, n):
        if i >= n - 1:
            continue
        v2, _ = SI.market_votes(tail_perturbed(rng, i, seed), tail_perturbed(ticks, i, seed + 1))
        assert np.array_equal(votes[:i + 1], v2[:i + 1]), i


def test_market_votes_range_and_undefined():
    n = 420
    votes, r = SI.market_votes(series(1, n), 1000 + series(2, n) * 100)
    assert set(np.unique(votes)) <= {-1, 0, 1, 2, 3}
    de = ~np.isnan(r["vol"]) & ~np.isnan(r["cusum"]) & ~np.isnan(r["ticks"])
    assert ((votes == -1) == ~de).all()


def test_alarm_by_burden_is_whole_series_by_design():
    """alarm_by_burden ranks over the WHOLE series: perturbing the future changes earlier alarms. Pinned, it is a calibration tool, not a causal rule."""
    pytest.importorskip("rank_signal")
    x = series(2, n=400)
    base, _ = T.alarm_by_burden(x)
    changed = 0
    for i in (150, 250, 350):
        y = x.copy()
        y[i + 1:] = 100.0 + np.arange(len(y) - i - 1)       # a future that dominates every earlier value
        alt, _ = T.alarm_by_burden(y)
        changed += int((alt[:i + 1] != base[:i + 1]).any())
    assert changed == 3


def test_alarm_by_burden_not_used_by_gate_or_index():
    import os
    for name in ("lever_gate.py", "safety_index.py"):
        with open(os.path.join(os.path.dirname(__file__), "..", "scripts", name), encoding="utf-8") as f:
            assert "alarm_by_burden" not in f.read(), name


def test_alarm_by_rank_threshold_is_strict():
    on, de = T.alarm_by_rank(np.array([80.0, 80.0001, np.nan, 100.0]))
    assert on.tolist() == [False, True, False, True] and de.tolist() == [True, True, False, True]


# ---- t510.daily_of

def _bars(times, spread=None, tv=None):
    n = len(times)
    t = np.asarray(times, dtype=np.int64)
    px = np.linspace(100, 101, n)
    return {"time": t, "open": px, "high": px + 0.5, "low": px - 0.5, "close": px + 0.1,
            "tick_volume": np.asarray(tv if tv is not None else np.full(n, 10), dtype=np.uint64),
            "spread": np.asarray(spread if spread is not None else np.full(n, 20), dtype=np.int32)}


def test_daily_of_day_boundary_and_min_bars():
    D = 86400
    hours = [d * D + h * 3600 for d in (10, 11, 12) for h in range(24)]
    # midnight bar belongs to the NEW day: 23:00 of day 10 and 00:00 of day 11 are different days
    d = T.daily_of(_bars(hours))
    assert d["day"].tolist() == [10, 11, 12] and d["nbars"].tolist() == [24, 24, 24]
    assert d["open"][1] == _bars(hours)["open"][24] and d["close"][1] == _bars(hours)["close"][47]


@pytest.mark.parametrize("nb,kept", [(7, False), (8, True), (9, True)])
def test_daily_of_min_bars_edge(nb, kept):
    D = 86400
    hours = [10 * D + h * 3600 for h in range(24)] + [11 * D + h * 3600 for h in range(nb)]
    d = T.daily_of(_bars(hours))
    assert (11 in d["day"].tolist()) is kept and 10 in d["day"].tolist()


def test_daily_of_min_bars_parameter_and_empty():
    D = 86400
    hours = [h * 3600 for h in range(3)] + [D + h * 3600 for h in range(24)]
    assert T.daily_of(_bars(hours), min_bars=1)["day"].tolist() == [0, 1]
    assert T.daily_of({}) == {}
    only_stub = T.daily_of(_bars([0, 3600]))
    assert all(len(v) == 0 for v in only_stub.values())


def test_daily_of_aggregates_and_spread_weights():
    D = 86400
    hours = [h * 3600 for h in range(24)]
    sp = np.arange(24) + 1
    tv = np.arange(24) + 1
    b = _bars(hours, spread=sp, tv=tv)
    d = T.daily_of(b)
    assert d["ticks"][0] == tv.sum() and d["high"][0] == b["high"].max() and d["low"][0] == b["low"].min()
    assert abs(d["spread"][0] - (sp * tv).sum() / tv.sum()) < 1e-9


def test_daily_of_zero_ticks_day_gives_nan_spread():
    b = _bars([h * 3600 for h in range(24)], tv=np.zeros(24))
    assert np.isnan(T.daily_of(b)["spread"][0])


def test_daily_of_duplicate_hours_count_toward_min_bars_PINNED():
    """daily_of itself does not dedupe: 7 distinct hours + 1 repeated hour reads as 8 bars and the stub is kept. read_h1 is the dedupe layer (tested below, needs pyarrow)."""
    D = 86400
    hours = [h * 3600 for h in range(24)] + [D + h * 3600 for h in (0, 1, 2, 3, 4, 5, 6, 6)]
    d = T.daily_of(_bars(hours))
    assert d["day"].tolist() == [0, 1] and d["nbars"].tolist() == [24, 8]


def test_read_h1_duplicate_hour_keeps_more_ticks(tmp_path):
    pa = pytest.importorskip("pyarrow", reason="pyarrow not installed: read_h1 not exercised")
    import pyarrow.parquet as pq
    def write(name, times, tv, close):
        n = len(times)
        pq.write_table(pa.table({"time": np.array(times, dtype=np.int64), "open": np.ones(n), "high": np.ones(n), "low": np.ones(n), "close": np.array(close, dtype=float),
                                 "tick_volume": np.array(tv, dtype=np.uint64), "spread": np.full(n, 5, dtype=np.int32)}), str(tmp_path / name))
        return str(tmp_path / name)
    a = write("a.parquet", [0, 3600, 7200], [5, 100, 100], [1, 2, 3])
    b = write("b.parquet", [3600, 7200, 10800], [50, 200, 100], [20, 30, 40])
    out = T.read_h1([a, b])
    assert out["time"].tolist() == [0, 3600, 7200, 10800]
    assert out["tick_volume"].tolist() == [5, 100, 200, 100] and out["close"].tolist() == [1, 2, 30, 40]
