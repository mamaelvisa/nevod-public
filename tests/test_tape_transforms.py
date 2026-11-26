# -*- coding: utf-8 -*-
"""T53 tape transforms: in-memory invariants + a tiny end-to-end CLI run
against a fabricated cache entry in tmp_path (never the real cache).

Covered (per the task):
- reversal preserves the spread multiset and reverses the SIGN ORDER of
  mid returns;
- inversion flips return signs exactly (integer-space exactness);
- double-apply identities (reverse twice == identity on prices;
  invert twice == exact identity);
- weekday re-dating emits no Sat/Sun ticks;
- M1 bars are consistent with the very tick stream they were built from;
- both transforms keep the source tick count;
- inversion refuses loudly when the mirror would cross zero.
"""

import json
import os
import sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from python_bridge import tick_cache
from scripts.tape_transforms import (
    DEFAULT_ANCHOR,
    M1Aggregator,
    WeekdayTimeline,
    invert_tape,
    m1_bars_from_ticks,
    main,
    reverse_tape,
    weekday_of_ns,
)

PIP = 0.0001
POINT = PIP / 10.0
NS_SEC = 1_000_000_000


def _tape(seed=7, n=5000, start=1.1000, t0="2025-01-06 10:00:00",
          cadence_sec=2.0, weekend_after=None):
    """Synthetic tick tape ON THE POINT GRID (prices = int * point), with
    varying spread and optionally a real ~48h weekend gap + long pauses."""
    rng = np.random.default_rng(seed)
    steps = rng.integers(-30, 31, size=n)            # in points
    bid_i = np.rint(start / POINT).astype(np.int64) + np.cumsum(steps)
    spread_i = rng.integers(5, 40, size=n)           # 0.5..4 pips, varying
    ask_i = bid_i + spread_i
    deltas = rng.integers(1, int(cadence_sec * 2 * NS_SEC), size=n).astype(np.int64)
    deltas[0] = 0
    if weekend_after is not None:
        deltas[weekend_after] = int(48.5 * 3600) * NS_SEC   # weekend-sized hole
        deltas[weekend_after // 2] = int(3 * 3600) * NS_SEC  # 3h intraday pause
    t = pd.Timestamp(t0).value + np.cumsum(deltas)
    return pd.DataFrame({"time": t.astype("datetime64[ns]"),
                         "bid": bid_i.astype(np.float64) * POINT,
                         "ask": ask_i.astype(np.float64) * POINT})


# ------------------------------------------------------------------ reversal

def test_reversal_preserves_spread_multiset_and_flips_return_order():
    df = _tape()
    rev = reverse_tape(df)
    assert len(rev) == len(df)
    spread_src = (df["ask"] - df["bid"]).to_numpy()
    spread_rev = (rev["ask"] - rev["bid"]).to_numpy()
    # pairs are preserved exactly => spread multiset identical (bit-exact)
    assert np.array_equal(np.sort(spread_src), np.sort(spread_rev))
    # per-tick spread travels WITH its mid: reversed spread sequence is the
    # source sequence reversed, not just the same multiset
    assert np.array_equal(spread_rev, spread_src[::-1])
    mid_src = ((df["bid"] + df["ask"]) / 2).to_numpy()
    mid_rev = ((rev["bid"] + rev["ask"]) / 2).to_numpy()
    r_src = np.diff(mid_src)
    r_rev = np.diff(mid_rev)
    # reversed returns = source returns reversed and negated, exactly
    assert np.array_equal(r_rev, -r_src[::-1])


def test_reversal_double_apply_is_identity_on_prices():
    df = _tape(seed=11)
    twice = reverse_tape(reverse_tape(df))
    assert np.array_equal(twice["bid"].to_numpy(), df["bid"].to_numpy())
    assert np.array_equal(twice["ask"].to_numpy(), df["ask"].to_numpy())
    # times are re-dated (identity holds modulo re-dating), still monotone
    t = twice["time"].values.astype("datetime64[ns]").astype(np.int64)
    assert (np.diff(t) >= 0).all()


def test_reversal_redating_produces_no_weekend_ticks_and_caps_gaps():
    df = _tape(seed=13, n=200_000, weekend_after=100_000)
    max_gap = 1800.0
    rev = reverse_tape(df, max_gap_sec=max_gap)
    assert len(rev) == len(df)
    t = rev["time"].values.astype("datetime64[ns]").astype(np.int64)
    wd = weekday_of_ns(t)
    assert (wd < 5).all(), "re-dated tape must contain no Sat/Sun ticks"
    assert (np.diff(t) >= 0).all()
    # every laid delta is either <= the cap or a weekend join starting Friday
    deltas = np.diff(t)
    big = np.flatnonzero(deltas > max_gap * NS_SEC)
    for i in big:
        start_wd = int(weekday_of_ns(t[i:i + 1])[0])
        hours = deltas[i] / NS_SEC / 3600.0
        assert start_wd == 4 and 40.0 <= hours <= 58.0, \
            "only Friday weekend joins may exceed the gap cap"


def test_reversal_starts_at_anchor_weekday():
    df = _tape(seed=17)
    rev = reverse_tape(df, anchor=DEFAULT_ANCHOR)
    assert rev["time"].iloc[0] == pd.Timestamp(DEFAULT_ANCHOR)


def test_timeline_rejects_weekend_anchor_and_day_sized_cap():
    with pytest.raises(SystemExit):
        WeekdayTimeline(pd.Timestamp("2020-01-04").value, 60 * NS_SEC)  # Saturday
    with pytest.raises(SystemExit):
        WeekdayTimeline(pd.Timestamp("2020-01-06").value, 2 * 86400 * NS_SEC)


# ----------------------------------------------------------------- inversion

def test_inversion_flips_return_signs_exactly():
    df = _tape(seed=19)
    inv = invert_tape(df, POINT)
    assert len(inv) == len(df)
    # integer twice-mid space: returns negate EXACTLY
    t_src = np.rint((df["bid"] + df["ask"]).to_numpy() / POINT).astype(np.int64)
    t_inv = np.rint((inv["bid"] + inv["ask"]).to_numpy() / POINT).astype(np.int64)
    assert np.array_equal(np.diff(t_inv), -np.diff(t_src))
    # float mids: sign flip holds too. Sub-grid magnitudes are float-sum
    # noise (1 ulp ~ 2e-16 where the integer twice-mid did not move at all
    # but bid/ask floats round their sum differently) - treat them as zero;
    # the smallest GENUINE mid move is point/2, so cut at point/4. The
    # EXACT claim lives in the integer-space assertion above.
    def _grid_sign(r):
        return np.sign(np.where(np.abs(r) < POINT / 4, 0.0, r))
    r_src = np.diff(((df["bid"] + df["ask"]) / 2).to_numpy())
    r_inv = np.diff(((inv["bid"] + inv["ask"]) / 2).to_numpy())
    assert np.array_equal(_grid_sign(r_inv), -_grid_sign(r_src))
    # spread structure survives per tick
    assert np.allclose((inv["ask"] - inv["bid"]).to_numpy(),
                       (df["ask"] - df["bid"]).to_numpy(), rtol=0, atol=1e-12)
    # timestamps untouched
    assert np.array_equal(inv["time"].values, df["time"].values)


def test_inversion_double_apply_is_exact_identity():
    df = _tape(seed=23)
    twice = invert_tape(invert_tape(df, POINT), POINT)
    assert np.array_equal(twice["bid"].to_numpy(), df["bid"].to_numpy())
    assert np.array_equal(twice["ask"].to_numpy(), df["ask"].to_numpy())
    assert np.array_equal(twice["time"].values, df["time"].values)


def test_inversion_refuses_when_mirror_crosses_zero():
    # cheap symbol drifting far above its first mid: 2*p0 - p goes <= 0
    n = 100
    bid_i = np.linspace(1000, 2500, n).astype(np.int64)
    df = pd.DataFrame({
        "time": pd.date_range("2025-01-06", periods=n, freq="1s"),
        "bid": bid_i.astype(np.float64) * POINT,
        "ask": (bid_i + 10).astype(np.float64) * POINT,
    })
    with pytest.raises(SystemExit):
        invert_tape(df, POINT)


# ------------------------------------------------------------------- M1 bars

def test_m1_bars_match_their_own_tick_stream():
    df = _tape(seed=29, n=20_000)
    t_ns = df["time"].values.astype("datetime64[ns]").astype(np.int64)
    bars = m1_bars_from_ticks(t_ns, df["bid"].to_numpy(), df["ask"].to_numpy(), POINT)
    ref = (df.set_index("time")["bid"].resample("1min").ohlc().dropna())
    ref_n = df.set_index("time")["bid"].resample("1min").count()
    ref_n = ref_n[ref_n > 0]
    assert len(bars) == len(ref)
    assert np.array_equal(bars["time"].to_numpy(),
                          ref.index.astype(np.int64).to_numpy() // NS_SEC)
    for col in ("open", "high", "low", "close"):
        assert np.array_equal(bars[col].to_numpy(), ref[col].to_numpy()), col
    assert np.array_equal(bars["tick_volume"].to_numpy().astype(np.int64),
                          ref_n.to_numpy().astype(np.int64))


def test_m1_aggregator_is_chunk_boundary_invariant():
    df = _tape(seed=31, n=10_000)
    t_ns = df["time"].values.astype("datetime64[ns]").astype(np.int64)
    bid = df["bid"].to_numpy()
    spread = np.rint((df["ask"] - df["bid"]).to_numpy() / POINT).astype(np.int64)
    one = M1Aggregator()
    one.update(t_ns, bid, spread)
    split = M1Aggregator()
    for lo, hi in ((0, 3333), (3333, 3334), (3334, 9999), (9999, 10_000)):
        split.update(t_ns[lo:hi], bid[lo:hi], spread[lo:hi])
    pd.testing.assert_frame_equal(one.finish(), split.finish())


# ------------------------------------------------------- end-to-end CLI run

def test_cli_end_to_end_on_fabricated_cache(tmp_path):
    src_cache = str(tmp_path / "src_cache")
    out_root = str(tmp_path / "out")
    os.makedirs(src_cache)
    df = _tape(seed=37, n=30_000, weekend_after=15_000)
    date_from = pd.Timestamp("2025-01-06").to_pydatetime()
    date_to = pd.Timestamp("2025-01-13").to_pydatetime()
    src_path = tick_cache._cache_path("FAKEUSD", date_from, date_to, src_cache)
    df.to_parquet(src_path, index=False)
    tick_cache.save_pip_size("FAKEUSD", PIP, cache_dir=src_cache)

    rc = main(["FAKEUSD", "--from", "2025-01-06", "--to", "2025-01-13",
               "--transform", "both", "--out-tag", "TEST",
               "--cache-dir", src_cache, "--out-root", out_root])
    assert rc == 0

    out_dir = os.path.join(out_root, "TEST")
    with open(os.path.join(out_dir, "manifest.json"), encoding="utf-8") as f:
        manifest = json.load(f)
    assert manifest["source_ticks"] == len(df)
    assert {t["transform"] for t in manifest["transforms"]} == {"reversed", "inverted"}
    out_cache = os.path.join(out_dir, "tick_cache")
    for t in manifest["transforms"]:
        wf = pd.Timestamp(t["window"]["from"]).to_pydatetime()
        wt = pd.Timestamp(t["window"]["to"]).to_pydatetime()
        served = tick_cache.load_or_fetch(t["symbol_out"], wf, wt,
                                          cache_dir=out_cache, require_cache=True)
        assert len(served) == len(df), t["transform"]
        # quality sidecar exists, is verified, and carries provenance
        q = tick_cache.load_quality(t["symbol_out"], wf, wt, cache_dir=out_cache)
        assert q and q["verified"] and q["synthetic_transform"]["source_symbol"] == "FAKEUSD"
        # M1 bars accompany the ticks in the cached-rates schema
        bars = tick_cache.load_or_fetch_rates(t["symbol_out"], "M1", wf, wt,
                                              cache_dir=out_cache, require_cache=True)
        assert len(bars) > 0 and bars["time"].dtype == np.int64
        assert tick_cache.load_pip_size(t["symbol_out"], cache_dir=out_cache) == PIP
    # reversed tape: no weekend ticks even though the source had a weekend hole
    rev = [t for t in manifest["transforms"] if t["transform"] == "reversed"][0]
    served = tick_cache.load_or_fetch(
        rev["symbol_out"], pd.Timestamp(rev["window"]["from"]).to_pydatetime(),
        pd.Timestamp(rev["window"]["to"]).to_pydatetime(),
        cache_dir=out_cache, require_cache=True)
    wd = weekday_of_ns(served["time"].values.astype("datetime64[ns]").astype(np.int64))
    assert (wd < 5).all()


def test_cli_refuses_dirty_out_dir(tmp_path):
    src_cache = str(tmp_path / "src_cache")
    out_root = str(tmp_path / "out")
    os.makedirs(os.path.join(out_root, "TEST2"))
    with open(os.path.join(out_root, "TEST2", "junk.txt"), "w") as f:
        f.write("x")
    os.makedirs(src_cache)
    with pytest.raises(SystemExit):
        main(["FAKEUSD", "--from", "2025-01-06", "--to", "2025-01-13",
              "--transform", "reversed", "--out-tag", "TEST2",
              "--cache-dir", src_cache, "--out-root", out_root])
