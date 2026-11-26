# -*- coding: utf-8 -*-
"""run_path reads cycles from where they LIVE, and says so when they are gone.

T-057, split out of T-055. The task as filed asked for a real bootstrap run
to discover which of the two sources actually serves `cycles`. It does not
need one: run_one_trial builds its payload with `cycles` and
`hourly_curves` BESIDE `metrics`, never inside it, so `m.get("cycles")` was
always None and the old metrics-first order fell through to the payload on
every call. Reading the source settles it; the run would have cost hours to
confirm what the code already states.

What the run could not have settled either, and what these tests pin:

  * a record must be able to say "I traded and parsed no baskets" ABOUT
    ITSELF. T-055 already catches that on the READ side, which is what the
    hang count relies on; the flag exists so the conclusion is not
    re-derived by every consumer of the record.
  * open_cycles must be None, never 0, when there was no measurement. Zero
    reads as "no hangs", and that substitution is what published "0 of 18"
    under the ruin threshold.

No pool, no tapes, no engine: run_path takes one dict and its three
dependencies are clean seams.
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import block_bootstrap as bb  # noqa: E402

CYCLES = [
    {"direction": 1, "closed": True, "profit": 120.0, "levels": 3},
    {"direction": -1, "closed": False, "profit": -1500.0, "levels": 14},
]


def _job(tmp_path):
    return {
        "plan": {"index": 0, "symbol_out": "XAUUSD.bs00", "seed": 1,
                 "block_starts": [0], "block_days": 7, "anchor": "2024-05-01",
                 "tape_from": "2024-05-01", "window_from": "2024-06-01",
                 "window_to": "2024-06-08", "fetch_to": "2024-06-29"},
        "tapes_dir": str(tmp_path), "stage_dir": str(tmp_path),
        "pip_size": 0.01, "source_meta": {}, "main_cache": str(tmp_path),
        "src_spec": {}, "config": {}, "deposit": 40000.0,
        "keep_tapes": False,
    }


@pytest.fixture
def run_path(monkeypatch, tmp_path):
    """Drive the REAL run_path with the tape/engine steps stubbed out."""
    import python_bridge.loadtest.supervisor_worker as sw

    monkeypatch.setattr(bb, "StagedDays", lambda *a, **k: object(), raising=True)
    monkeypatch.setattr(bb, "generate_path", lambda *a, **k: {"stub": True},
                        raising=True)

    def go(payload):
        monkeypatch.setattr(sw, "run_one_trial", lambda *a, **k: payload,
                            raising=True)
        return bb.run_path(_job(tmp_path))
    return go


def _payload(cycles, trades=903, put_cycles_in_metrics=False):
    metrics = {"trades": trades, "net_profit": 100.0,
               "net_profit_liquidation": 100.0}
    doc = {"metrics": metrics, "hourly_curves": {}, "stop_out": {},
           "tick_count": 1000}
    if put_cycles_in_metrics:
        metrics["cycles"] = cycles
    else:
        doc["cycles"] = cycles
    return doc


def test_cycles_are_read_from_the_payload_where_they_live(run_path):
    rec = run_path(_payload(CYCLES))
    assert rec["error"] is None and rec["ok"]
    assert rec["silent_zero"] is False
    assert rec["open_cycles"] == 1                 # the one unclosed sell
    assert rec["per_side"]["sell"]["open"] == 1
    assert rec["per_side"]["buy"]["closed"] == 1


def test_the_degenerate_shape_without_a_metrics_key_still_finds_cycles(run_path):
    """`m = res.get("metrics", res)` makes m BE the payload when `metrics` is
    absent. Both fallbacks must land on real cycles, or the flip would have
    traded one blind spot for another."""
    doc = {"cycles": CYCLES, "trades": 903, "net_profit": 1.0,
           "net_profit_liquidation": 1.0, "hourly_curves": {}}
    rec = run_path(doc)
    assert rec["open_cycles"] == 1
    assert rec["silent_zero"] is False


def test_cycles_carried_inside_metrics_are_still_honoured(run_path):
    """The old order is kept as the fallback, not deleted: a payload shape
    that DOES nest them must not become a silent zero."""
    rec = run_path(_payload(CYCLES, put_cycles_in_metrics=True))
    assert rec["open_cycles"] == 1
    assert rec["silent_zero"] is False


def test_traded_but_no_baskets_is_named_not_counted_as_zero(run_path):
    """The acceptance of T-057."""
    rec = run_path(_payload([], trades=903))
    assert rec["silent_zero"] is True
    assert rec["open_cycles"] is None             # None, never 0
    assert rec["per_side"] is None
    assert bb.baskets_measured(rec) is False
    assert bb.hang_from_open_cycles(rec) is None  # "unknown", not "no hang"


def test_a_genuinely_tradeless_path_is_measured_not_broken(run_path):
    rec = run_path(_payload([], trades=0))
    assert rec["silent_zero"] is False
    assert rec["open_cycles"] == 0
    assert bb.baskets_measured(rec) is True


def test_the_flag_beats_the_inference_for_records_that_carry_it():
    """baskets_measured must trust the writer's own statement first; the
    indirect checks below it exist for records written before T-057."""
    assert bb.baskets_measured({"silent_zero": True, "per_side": {"buy": {"open": 2}},
                                "open_cycles": 2, "trades": 903}) is False
    # and a record without the flag still gets the old inference
    assert bb.baskets_measured({"per_side": {}, "open_cycles": 0,
                                "trades": 903}) is False
    assert bb.baskets_measured({"per_side": {"sell": {"open": 1}},
                                "open_cycles": 1, "trades": 903}) is True


def test_a_silent_zero_path_never_enters_the_hang_cross_check(run_path):
    """The whole chain: a broken record must not be able to lower the
    measured hang share by pretending to be a clean path."""
    rec = run_path(_payload([], trades=903))
    stats = bb.hang_stats([rec], deposit=40000.0)
    assert stats["crosschecked"] == 0
    assert stats["with_open_basket"] == 0
