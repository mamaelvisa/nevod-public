# -*- coding: utf-8 -*-
"""T4 block bootstrap: the sampler, the statistics, the checkpoint.

Covered (per the task):
- the BLOCK SAMPLER on synthetic input: block count, total length, no
  Sat/Sun timestamps, blocks are CONTIGUOUS slices of the source, and the
  whole plan is reproducible given a seed;
- the STATISTICS: hang share, Wilson interval, quarter->month conversion,
  rule of three, the reference/leave-one-out floor-breach counts;
- the RESUME/CHECKPOINT logic: atomic save, tolerant load, which indices
  are still pending and how a failed path is treated;
- H1 aggregation (60 M1 -> 1 H1) and the spec copy that run_one_trial
  needs in the MAIN cache.

Nothing here touches the real tick cache or the engine.
"""

import json
import os
import sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts.block_bootstrap import (
    JOIN_DELTA_NS,
    NS_DAY,
    BlockTapeLayer,
    PathPlan,
    blocks_needed,
    build_plan,
    combined_curve,
    draw_blocks,
    floor_breach_stats,
    h1_from_m1,
    hang_stats,
    load_checkpoint,
    pending_indices,
    percentiles,
    quarterly_to_monthly,
    rank_of,
    rule_of_three,
    save_checkpoint,
    wilson_interval,
    write_spec_copy,
)
from scripts.tape_transforms import weekday_of_ns

NS_SEC = 1_000_000_000
TICKS_PER_DAY = 24          # one tick per hour, so a day is trivially readable


# --------------------------------------------------------------------------
# a synthetic "source": N calendar days, one tick per hour, bid encodes
# (day, hour) so a laid block can be matched back to its source slice
# --------------------------------------------------------------------------

def make_source(n_days: int, day0_ns: int = 0):
    days = []
    for d in range(n_days):
        t = day0_ns + d * NS_DAY + np.arange(TICKS_PER_DAY, dtype=np.int64) * 3600 * NS_SEC
        bid = np.array([d * 100 + h for h in range(TICKS_PER_DAY)], dtype=np.float64)
        ask = bid + 0.5
        days.append((t, bid, ask))
    return days


def loader_for(days):
    def load_day(d):
        return days[d]
    return load_day


# ============================== the sampler ===============================

def test_draw_blocks_in_range_and_reproducible():
    rng = np.random.default_rng(11)
    a = draw_blocks(91, 7, 25, rng)
    b = draw_blocks(91, 7, 25, np.random.default_rng(11))
    assert a == b, "same seed must give the same plan"
    assert len(a) == 25
    assert all(0 <= s <= 91 - 7 for s in a), "every block must fit in the source"
    # with replacement: 25 draws out of 85 possible starts practically always
    # repeat at least one start
    assert len(set(a)) < len(a) or len(a) <= 1


def test_draw_blocks_refuses_oversized_block():
    with pytest.raises(ValueError):
        draw_blocks(5, 7, 3, np.random.default_rng(0))
    with pytest.raises(ValueError):
        draw_blocks(50, 0, 3, np.random.default_rng(0))


def test_blocks_needed_covers_the_span():
    assert blocks_needed(147, 7) >= 147 // 7
    assert blocks_needed(10, 7) >= 2


def test_layer_blocks_are_contiguous_source_slices():
    days = make_source(30)
    starts = [0, 12, 5, 20]
    end_ns = pd.Timestamp("2019-12-31").value          # far away: nothing truncated
    layer = BlockTapeLayer(pd.Timestamp("2019-01-07").value,
                           int(1800 * NS_SEC), end_ns)
    laid = list(layer.blocks(loader_for(days), starts, 3))
    assert len(laid) == len(starts)
    for (t, bid, ask, s), s_expected in zip(laid, starts):
        assert s == s_expected
        want = np.concatenate([days[d][1] for d in range(s, s + 3)])
        np.testing.assert_array_equal(bid, want)
        want_ask = np.concatenate([days[d][2] for d in range(s, s + 3)])
        np.testing.assert_array_equal(ask, want_ask)
        assert len(t) == len(bid)


def test_layer_total_length_equals_sum_of_block_lengths():
    days = make_source(30)
    starts = [1, 4, 9]
    layer = BlockTapeLayer(pd.Timestamp("2019-01-07").value, int(1800 * NS_SEC),
                           pd.Timestamp("2019-12-31").value)
    total = sum(len(t) for t, _, _, _ in layer.blocks(loader_for(days), starts, 2))
    assert total == len(starts) * 2 * TICKS_PER_DAY
    assert layer.n_ticks == total
    assert layer.blocks_used == len(starts)


def test_layer_emits_no_weekend_timestamps_and_is_monotone():
    days = make_source(40)
    rng = np.random.default_rng(7)
    starts = draw_blocks(40, 7, 12, rng)
    layer = BlockTapeLayer(pd.Timestamp("2019-01-07").value, int(1800 * NS_SEC),
                           pd.Timestamp("2020-01-01").value)
    prev = None
    seen = 0
    for t, _, _, _ in layer.blocks(loader_for(days), starts, 7):
        wd = weekday_of_ns(t)
        assert not (wd >= 5).any(), "a synthetic tape must carry no Sat/Sun ticks"
        assert (np.diff(t) >= 0).all()
        if prev is not None:
            assert t[0] >= prev
        prev = t[-1]
        seen += 1
    assert seen > 0
    assert layer.weekend_joins > 0, "a multi-week tape must jump some weekends"


def test_layer_truncates_at_the_window_end():
    days = make_source(40)
    anchor = pd.Timestamp("2019-01-07").value
    end = anchor + 3 * NS_DAY
    layer = BlockTapeLayer(anchor, int(1800 * NS_SEC), end)
    laid = list(layer.blocks(loader_for(days), [0, 5, 10, 15], 7))
    assert layer.reached_end
    assert all((t <= end).all() for t, _, _, _ in laid)
    assert layer.blocks_used < 4, "should have stopped before consuming the plan"


def test_layer_reports_when_the_plan_runs_out():
    days = make_source(20)
    anchor = pd.Timestamp("2019-01-07").value
    layer = BlockTapeLayer(anchor, int(1800 * NS_SEC), anchor + 300 * NS_DAY)
    list(layer.blocks(loader_for(days), [0, 1], 3))
    assert not layer.reached_end


def test_layer_seam_gap_is_capped():
    """A block seam must not reproduce the multi-day hole between two
    unrelated parts of the source: it is capped at max_gap_sec."""
    days = make_source(30)
    max_gap = int(1800 * NS_SEC)
    layer = BlockTapeLayer(pd.Timestamp("2019-01-07").value, max_gap,
                           pd.Timestamp("2019-12-31").value)
    laid = list(layer.blocks(loader_for(days), [0, 20], 2))
    seam = laid[1][0][0] - laid[0][0][-1]
    assert seam <= max_gap
    assert JOIN_DELTA_NS > max_gap, "the seam delta must be one the timeline caps"


def test_build_plan_is_reproducible_and_lays_out_the_window():
    p1 = build_plan(3, "XAUUSD", 91, 7, "2019-01-07", 35, 91, 21, seed=99)
    p2 = build_plan(3, "XAUUSD", 91, 7, "2019-01-07", 35, 91, 21, seed=99)
    assert p1 == p2
    assert p1.symbol_out == "XAUUSD.bs03"
    assert pd.Timestamp(p1.window_from) - pd.Timestamp(p1.tape_from) == pd.Timedelta(days=35)
    assert pd.Timestamp(p1.window_to) - pd.Timestamp(p1.window_from) == pd.Timedelta(days=91)
    assert pd.Timestamp(p1.fetch_to) - pd.Timestamp(p1.window_to) == pd.Timedelta(days=21)
    assert pd.Timestamp(p1.tape_from).weekday() == 0
    other = build_plan(4, "XAUUSD", 91, 7, "2019-01-07", 35, 91, 21, seed=100)
    assert other.block_starts != p1.block_starts, "different seeds, different paths"


def test_build_plan_refuses_a_weekend_anchor():
    with pytest.raises(SystemExit):
        build_plan(0, "XAUUSD", 91, 7, "2019-01-05", 35, 91, 21, seed=1)


# ============================== bar building ==============================

def test_h1_from_m1_aggregates_sixty_minutes():
    n = 180
    m1 = pd.DataFrame({
        "time": np.arange(n, dtype=np.int64) * 60,
        "open": np.arange(n, dtype=np.float64),
        "high": np.arange(n, dtype=np.float64) + 2.0,
        "low": np.arange(n, dtype=np.float64) - 2.0,
        "close": np.arange(n, dtype=np.float64) + 0.5,
        "tick_volume": np.ones(n, dtype=np.uint64),
        "spread": np.full(n, 7, dtype=np.int32),
        "real_volume": np.zeros(n, dtype=np.uint64),
    })
    h1 = h1_from_m1(m1)
    assert len(h1) == 3
    assert list(h1["time"]) == [0, 3600, 7200]
    assert h1["open"].iloc[0] == 0.0
    assert h1["close"].iloc[0] == 59.5
    assert h1["high"].iloc[0] == 61.0
    assert h1["low"].iloc[0] == -2.0
    assert int(h1["tick_volume"].iloc[0]) == 60
    assert str(h1["tick_volume"].dtype) == "uint64"
    assert str(h1["spread"].dtype) == "int32"
    assert str(h1["real_volume"].dtype) == "uint64"


def test_h1_from_m1_skips_missing_hours():
    m1 = pd.DataFrame({
        "time": np.array([0, 60, 7200], dtype=np.int64),
        "open": np.array([1.0, 2.0, 3.0]), "high": np.array([1.0, 2.0, 3.0]),
        "low": np.array([1.0, 2.0, 3.0]), "close": np.array([1.0, 2.0, 3.0]),
        "tick_volume": np.array([1, 1, 1], dtype=np.uint64),
        "spread": np.array([1, 1, 1], dtype=np.int32),
        "real_volume": np.zeros(3, dtype=np.uint64),
    })
    h1 = h1_from_m1(m1)
    assert list(h1["time"]) == [0, 7200], "an empty hour has no bar, like a weekend"


def test_write_spec_copy_lands_in_every_cache(tmp_path):
    src = {"symbol": "XAUUSD", "digits": 2, "point": 0.01}
    main = tmp_path / "main"
    synth = tmp_path / "synth"
    main.mkdir()
    synth.mkdir()
    write_spec_copy(src, "XAUUSD.bs07", str(synth), str(main))
    for d in (main, synth):
        doc = json.loads((d / "XAUUSD.bs07" / "spec.json").read_text(encoding="utf-8"))
        assert doc["symbol"] == "XAUUSD.bs07"
        assert doc["digits"] == 2
        # SymbolSpec is a strict dataclass (SymbolSpec(**json)); an extra
        # provenance key is a TypeError mid-trial, so the copy must carry
        # EXACTLY the source's own fields
        assert set(doc) == set(src)


# =============================== statistics ===============================

def test_wilson_interval_known_values():
    lo, hi = wilson_interval(0, 30)
    assert lo == 0.0
    assert 0.10 < hi < 0.13          # textbook 0/30 -> upper ~0.113
    lo, hi = wilson_interval(30, 30)
    assert hi == 1.0
    assert 0.87 < lo < 0.90
    lo, hi = wilson_interval(15, 30)
    assert lo < 0.5 < hi
    assert abs((lo + hi) / 2 - 0.5) < 1e-9, "a half share gives a symmetric interval"
    lo, hi = wilson_interval(3, 30)
    assert 0.02 < lo < 0.04 and 0.24 < hi < 0.28


def test_wilson_interval_degenerate_n():
    assert wilson_interval(0, 0) == (0.0, 1.0)


def test_rule_of_three_and_month_conversion():
    assert rule_of_three(30) == pytest.approx(0.1)
    assert rule_of_three(0) == 1.0
    # one quarter of 10% must be LESS than 10% per month
    p_m = quarterly_to_monthly(0.10)
    assert 0.03 < p_m < 0.035
    assert 1 - (1 - p_m) ** 3 == pytest.approx(0.10)
    assert quarterly_to_monthly(0.0) == 0.0
    assert quarterly_to_monthly(1.0) == 1.0


def test_percentiles_and_rank():
    d = percentiles([1.0, 2.0, 3.0, 4.0, 5.0])
    assert d["min"] == 1.0 and d["max"] == 5.0 and d["median"] == 3.0
    assert d["n"] == 5
    assert percentiles([]) == {}
    assert rank_of(3.0, [1.0, 2.0, 3.0, 4.0]) == 0.75
    assert rank_of(0.0, [1.0, 2.0]) == 0.0


def _rec(i, net, net_liq, open_cycles, fmin, margin=0.0, ok=True):
    return {"index": i, "ok": ok, "net_profit": net,
            "net_profit_liquidation": net_liq,
            "hang": None if net is None else round(net_liq - net, 2),
            "open_cycles": open_cycles,
            "floors": {"combined": {"worst_floating": fmin,
                                    "margin_peak": margin,
                                    "floor_so50": (abs(fmin) + 0.5 * margin) * 1.25}}}


def test_hang_stats_counts_open_baskets_and_depth():
    deposit = 1_000_000.0
    recs = [
        _rec(0, 800.0, 800.0, 0, -500.0),                  # clean
        _rec(1, 800.0, -20_000.0, 1, -25_000.0),           # hang > 1%
        _rec(2, 800.0, -70_000.0, 1, -75_000.0),           # hang > 5%
        _rec(3, 500.0, -3_000.0, 1, -4_000.0),             # hang below 1%
        {"index": 4, "ok": False, "error": "boom"},        # failed - excluded
    ]
    st = hang_stats(recs, deposit)
    assert st["n"] == 4
    assert st["with_open_basket"] == 3
    assert st["share_open"] == pytest.approx(0.75)
    assert st["over_1pct"] == 2
    assert st["over_5pct"] == 1
    assert st["share_over_5pct"] == pytest.approx(0.25)
    lo, hi = st["share_open_ci"]
    assert lo < 0.75 < hi


def test_hang_stats_on_an_empty_sample():
    st = hang_stats([{"index": 0, "ok": False}], 1_000_000.0)
    assert st["n"] == 0
    assert st["share_open"] != st["share_open"]        # NaN, not a fake zero


def test_floor_breach_reference_and_loo():
    recs = [_rec(0, 0.0, 0.0, 0, -1_000.0),
            _rec(1, 0.0, 0.0, 0, -2_000.0),
            _rec(2, 0.0, 0.0, 0, -50_000.0),
            _rec(3, 0.0, 0.0, 0, -3_000.0)]
    fb = floor_breach_stats(recs, reference_floor=10_000.0)
    assert fb["n"] == 4
    assert fb["breaches_reference"] == 1
    assert fb["breach_indices_reference"] == [2]
    assert fb["p_quarter_reference"] == pytest.approx(0.25)
    # LOO: path 2's floor comes from the others' worst (3000 x 1.25 = 3750)
    assert fb["breaches_loo"] == 1
    assert fb["breach_indices_loo"] == [2]
    # every path's own month-rate must be below its quarter-rate
    assert fb["p_month_reference"] < fb["p_quarter_reference"]


def test_floor_breach_zero_events_gets_rule_of_three():
    recs = [_rec(i, 0.0, 0.0, 0, -1_000.0) for i in range(20)]
    fb = floor_breach_stats(recs, reference_floor=500_000.0)
    assert fb["breaches_reference"] == 0
    assert fb["rule_of_three_quarter_reference"] == pytest.approx(0.15)
    assert fb["ci_reference"][0] == 0.0
    assert fb["ci_reference"][1] > 0.0, "zero events is not certainty"


def test_combined_curve_sums_the_sides():
    hc = {"long": {"hour_epoch": [0, 3600], "floating_min": [-10.0, -20.0],
                   "margin_close": [5.0, 6.0]},
          "short": {"hour_epoch": [0, 3600], "floating_min": [-1.0, None],
                    "margin_close": [2.0, 3.0]}}
    fm, mg = combined_curve(hc)
    assert fm == [-11.0, -20.0]
    assert mg == [7.0, 9.0]
    assert combined_curve({}) == ([], [])


# ========================== checkpoint / resume ===========================

def test_checkpoint_round_trip_and_atomicity(tmp_path):
    p = str(tmp_path / "paths.json")
    doc = {"meta": {"run_id": "73730c78"}, "paths": {"0": {"index": 0, "ok": True}}}
    save_checkpoint(p, doc)
    assert not os.path.exists(p + ".tmp"), "the tmp file must be renamed away"
    back = load_checkpoint(p)
    assert back["paths"]["0"]["ok"] is True
    assert back["meta"]["run_id"] == "73730c78"


def test_checkpoint_load_tolerates_missing_or_broken(tmp_path):
    assert load_checkpoint(str(tmp_path / "nope.json")) == {"meta": {}, "paths": {}}
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    assert load_checkpoint(str(bad)) == {"meta": {}, "paths": {}}


def test_pending_indices_skips_done_and_retries_failures():
    doc = {"meta": {}, "paths": {
        "0": {"index": 0, "ok": True},
        "1": {"index": 1, "ok": False, "error": "MemoryError"},
        "3": {"index": 3, "ok": True},
    }}
    assert pending_indices(doc, 5) == [1, 2, 4]
    assert pending_indices(doc, 5, retry_failed=False) == [2, 4]


def test_pending_indices_on_a_fresh_run():
    assert pending_indices({"meta": {}, "paths": {}}, 3) == [0, 1, 2]
