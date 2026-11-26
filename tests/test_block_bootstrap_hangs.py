# -*- coding: utf-8 -*-
"""T-055: block_bootstrap counts hangs from the hang COLUMN, cycles crosscheck.

The regression these tests hold shut is the one T-054 found in the T4b
census and this task found again in the bootstrap: the share of hangs was
summed from `open_cycles`, i.e. from `cycles`, which is a source that can
silently fail to arrive. When it fails the row looks like "a path with no
hang", the share comes out 0, and that zero is fed to the ruin arithmetic.

So the assertions below are about VISIBILITY, not only about arithmetic:
a planted record with hang != 0 and open_cycles == 0 must produce a named
disagreement in the report text, and a record whose baskets were never
parsed must be counted as its own number instead of joining the "no hang"
side.

Hand-written records only - nothing here touches the engine, the tick cache
or a real artifact (the one artifact test skips itself when the gitignored
run_catalog has been swept).
"""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts.block_bootstrap import (
    baskets_measured,
    build_report,
    hang_from_column,
    hang_from_open_cycles,
    hang_stats,
    open_baskets,
)

DEPOSIT = 1_000_000.0
ARTIFACT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "run_catalog", "T4_BOOTSTRAP_fold7", "paths.json")


def rec(index, net, net_liq, *, open_cycles=0, trades=900, per_side=None,
        ok=True, fmin=-5_000.0, hang="derive"):
    """A record shaped like the one run_path writes."""
    if per_side is None:
        per_side = {"buy": {"closed": 10, "open": 0, "realized": 0.0,
                            "floating": 0.0, "levels_max": 3},
                    "sell": {"closed": 10, "open": open_cycles,
                             "realized": 0.0, "floating": 0.0,
                             "levels_max": 3}}
    if hang == "derive":
        hang = None if (net is None or net_liq is None) else round(net_liq - net, 2)
    return {"index": index, "ok": ok, "symbol": f"XAUUSD.bs{index:02d}",
            "net_profit": net, "net_profit_liquidation": net_liq,
            "hang": hang, "trades": trades, "open_cycles": open_cycles,
            "per_side": per_side,
            "floors": {"combined": {"worst_floating": fmin, "margin_peak": 0.0,
                                    "floor_so50": abs(fmin) * 1.25}},
            "stop_out_breached": False, "seconds": 1.0}


# --------------------------------------------------------------------------
# the three judgements, one at a time
# --------------------------------------------------------------------------

def test_column_judges_by_net_liq_minus_net():
    assert hang_from_column(rec(0, 800.0, 800.0)) is False
    assert hang_from_column(rec(1, 800.0, -20_000.0, open_cycles=1)) is True
    # a closed path is not held to exact equality: half a cent is not a hang
    assert hang_from_column(rec(2, 800.0, 800.004)) is False
    # nothing to judge by is None, NOT "no hang"
    assert hang_from_column({"ok": True, "index": 3}) is None
    assert hang_from_column(rec(4, None, None, hang=None)) is None


def test_cycles_crosscheck_and_what_counts_as_measured():
    assert hang_from_open_cycles(rec(0, 800.0, 800.0)) is False
    assert hang_from_open_cycles(rec(1, 800.0, -20_000.0, open_cycles=2)) is True
    assert open_baskets(rec(1, 800.0, -20_000.0, open_cycles=2)) == 2
    # per_side missing entirely: open_cycles is still a witness
    r = rec(2, 800.0, -1.0, open_cycles=1, per_side=None)
    r.pop("per_side")
    assert hang_from_open_cycles(r) is True
    # THE SILENT ZERO: empty breakdown beside 900 trades is a broken
    # instrument, not a quiet path
    broken = rec(3, 800.0, 800.0, per_side={}, trades=900)
    assert baskets_measured(broken) is False
    assert hang_from_open_cycles(broken) is None
    # a path that really traded nothing is honestly measured
    quiet = rec(4, 0.0, 0.0, per_side={}, trades=0)
    assert baskets_measured(quiet) is True
    assert hang_from_open_cycles(quiet) is False


# --------------------------------------------------------------------------
# the share itself
# --------------------------------------------------------------------------

def test_share_comes_from_the_column_even_when_cycles_say_zero():
    """THE ACCEPTANCE CASE: hang != 0 while open_cycles == 0."""
    recs = [rec(0, 800.0, 800.0),
            rec(1, 800.0, 800.0),
            rec(2, 811.0, -67_886.0, open_cycles=0)]      # the planted record
    st = hang_stats(recs, DEPOSIT)
    assert st["n"] == 3
    assert st["hangs"] == 1                     # the column sees it
    assert st["hang_indices"] == [2]
    assert st["share_hang"] == pytest.approx(1 / 3)
    assert st["with_open_basket"] == 0          # the cycles source does not
    assert st["disagree"] == 1
    assert st["disagree_indices"] == [2]
    assert st["disagree_rows"][0]["column"] is True
    assert st["disagree_rows"][0]["open_cycles"] == 0
    # and the depth thresholds are judged off the same column
    assert st["over_5pct"] == 1
    assert st["over_1pct"] == 1


def test_basket_open_at_zero_floating_is_the_columns_blind_spot():
    """The reason the crosscheck is kept: the column cannot see this one."""
    recs = [rec(0, 800.0, 800.0, open_cycles=1)]
    st = hang_stats(recs, DEPOSIT)
    assert st["hangs"] == 0
    assert st["with_open_basket"] == 1
    assert st["disagree"] == 1
    assert st["disagree_rows"][0]["column"] is False
    assert st["disagree_rows"][0]["open_cycles"] == 1


def test_unparsed_baskets_leave_the_crosscheck_not_the_share():
    recs = [rec(0, 800.0, 800.0),
            rec(1, 811.0, -67_886.0, per_side={}, trades=900)]   # baskets lost
    st = hang_stats(recs, DEPOSIT)
    assert st["n"] == 2                     # the column still judges both
    assert st["hangs"] == 1
    assert st["crosschecked"] == 1          # only one row can be crosschecked
    assert st["unmeasured"] == 1
    assert st["unmeasured_indices"] == [1]
    assert st["disagree"] == 0              # an absent witness never disagrees


def test_unjudgeable_row_leaves_the_denominator():
    recs = [rec(0, 800.0, 800.0),
            {"index": 1, "ok": True, "trades": 900, "per_side": {},
             "open_cycles": 0}]             # no net, no net_liq, no hang
    st = hang_stats(recs, DEPOSIT)
    assert st["n"] == 1                     # NOT 2: the row is not a zero
    assert st["n_ok"] == 2
    assert st["unjudged"] == 1
    assert st["unjudged_indices"] == [1]
    assert st["hangs"] == 0
    assert st["share_hang"] == pytest.approx(0.0)


def test_failed_paths_are_out_of_both_counts():
    recs = [rec(0, 800.0, 800.0),
            {"index": 1, "ok": False, "error": "boom"}]
    st = hang_stats(recs, DEPOSIT)
    assert st["n"] == 1 and st["n_ok"] == 1 and st["crosschecked"] == 1


def test_empty_sample_is_nan_not_a_fake_zero():
    st = hang_stats([{"index": 0, "ok": False}], DEPOSIT)
    assert st["n"] == 0
    assert st["share_hang"] != st["share_hang"]
    assert st["share_open"] != st["share_open"]


# --------------------------------------------------------------------------
# and it has to be VISIBLE, not merely computed
# --------------------------------------------------------------------------

def _doc(recs):
    return {"meta": {"run_id": "73730c78", "symbol": "XAUUSD",
                     "window_from": "2025-09-01", "window_to": "2025-12-01",
                     "block_days": 7, "paths_requested": len(recs)},
            "paths": {str(r["index"]): r for r in recs}}


def test_report_names_the_disagreeing_path():
    text = build_report(_doc([rec(0, 800.0, 800.0),
                              rec(1, 811.0, -67_886.0, open_cycles=0)]),
                        DEPOSIT)
    assert "путей с ВИСЯКОМ на срезе (net_liq != net): 1 из 2" in text
    assert "СВЕРКА ПО КОРЗИНАМ" in text
    assert "РАСХОЖДЕНИЕ с колонкой висяк: 1 путей" in text
    assert "путь 01: колонка висяк ДА, корзины нет" in text
    assert "расхождений с колонкой висяк нет" not in text


def test_report_prints_the_crosscheck_even_when_it_agrees():
    text = build_report(_doc([rec(0, 800.0, 800.0), rec(1, 900.0, 900.0)]),
                        DEPOSIT)
    assert "корзины разобраны: 2 из 2 путей" in text
    assert "расхождений с колонкой висяк нет" in text
    assert "РАСХОЖДЕНИЕ" not in text


def test_report_shows_unparsed_baskets_as_their_own_number():
    text = build_report(_doc([rec(0, 800.0, 800.0),
                              rec(1, 800.0, 800.0, per_side={}, trades=900)]),
                        DEPOSIT)
    assert "корзины разобраны: 1 из 2 путей" in text
    assert "корзины НЕ разобраны: 1 путей [1]" in text


def test_report_is_ascii_around_its_numbers():
    """CLAUDE.md's standing rule, checked on the lines this task added."""
    text = build_report(_doc([rec(0, 800.0, 800.0),
                              rec(1, 811.0, -67_886.0, open_cycles=0)]),
                        DEPOSIT)
    for bad in ("−", "×", "≈", "≤", "≥"):
        assert bad not in text


# --------------------------------------------------------------------------
# the real artifact, while it still exists (run_catalog is gitignored and
# swept on a schedule - T-053)
# --------------------------------------------------------------------------

@pytest.mark.skipif(not os.path.exists(ARTIFACT),
                    reason="run_catalog/T4_BOOTSTRAP_fold7 подчищен")
def test_fold7_artifact_still_says_zero_from_both_sources():
    with open(ARTIFACT, encoding="utf-8") as f:
        doc = json.load(f)
    recs = [doc["paths"][k] for k in sorted(doc["paths"], key=int)]
    st = hang_stats(recs, DEPOSIT)
    assert st["n"] == 30 and st["n_ok"] == 30
    assert st["hangs"] == 0                 # unchanged by T-055
    assert st["crosschecked"] == 30 and st["unmeasured"] == 0
    assert st["with_open_basket"] == 0
    assert st["disagree"] == 0
