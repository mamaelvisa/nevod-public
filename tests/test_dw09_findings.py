# -*- coding: utf-8 -*-
"""dw-09 FINDINGS: tests that FAIL on the current code. Each asserts the EXPECTED behaviour; none is weakened to be green.
Do not add this file to a guard set until the finding is fixed or the expectation is rejected by the maintainer.

F1 scripts/t514_lever_tournament.py:62-63,194-196  patch_for lowers STOP_FIELDS/TIER_FIELDS but NOT grid_level_base / mult_start_base, which validate() also bounds by max_open_orders.
F2 scripts/t514_lever_tournament.py:292-296        verdict() is not antisymmetric: its tolerance is relative to r0, so verdict(x, y) == 'win' while verdict(y, x) == 'tie'.
F3 scripts/t514_lever_tournament.py:260-263,   scripts/t515_exposure.py:57-62  _life / life: a timestamp without a fraction parses as None, so a leak is silently not counted.
"""
import dataclasses
import os
import random
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t514_lever_tournament as K  # noqa: E402
import t515_exposure as X  # noqa: E402

pytestmark = pytest.mark.guard


def _champion(cap: int, grid_level: int = 6, mult_start: int = 3) -> dict:
    from python_bridge.config import SupervisorConfig
    cfg = dataclasses.asdict(SupervisorConfig(symbol="EURUSD"))
    cfg.pop("symbol")
    for side in ("buy", "sell"):
        cfg["max_open_orders_base_" + side] = cap
        cfg["mult_stop_base_" + side] = cap - 1
        cfg["grid_level_base_" + side] = grid_level                         # the shipped default of the field is 6
        cfg["mult_start_base_" + side] = mult_start
        cfg["multi_lots_level2_start_base_" + side] = cap
        cfg["grid_level2_start_base_" + side] = cap
        cfg["take_proffit_level1_base_" + side] = 6
    cfg["lots_base_buy"] = cfg["lots_base_sell"] = 0.02
    return cfg


# ------------------------------------------------------------------ F1

@pytest.mark.parametrize("cap", [10, 11, 12])
def test_f1_every_depth_arm_with_room_for_a_ladder_passes_validate(cap):
    """Control: max_open_orders 10..12, grid_level_base 6, mult_start_base 3 (all valid: config_problems(control) == []).
    Expected: every depth arm that leaves >= 2 knees yields a config the engine's validate() accepts. Observed: the arms whose lowered cap drops
    below grid_level_base (6) are refused with 'grid_level_base_<side> (6) must be 0, or > 1 and <= max_open_orders_base_<side>'."""
    cfg = _champion(cap)
    assert K.config_problems("EURUSD", cfg) == []
    bad = {}
    for arm, k in sorted(K.DEPTH.items(), key=lambda kv: kv[1]):
        if cap - k < 2:
            continue
        probs = K.config_problems("EURUSD", dict(cfg, **K.patch_for(arm, cfg, {})))
        if probs:
            bad[arm] = probs[0][:70]
    assert not bad, bad


def test_f1_mult_start_base_is_also_unbounded_at_the_lowest_ladders():
    """mult_start_base (default 3) must be <= max_open_orders; a cap lowered to 2 breaks it ('mult_start_base_buy (3) exceeds max_open_orders')."""
    cfg = _champion(9)
    arm = next((a for a, k in K.DEPTH.items() if k == 7), None)
    if arm is None:
        pytest.skip("no depth-7 arm declared")
    cfg["grid_level_base_buy"] = cfg["grid_level_base_sell"] = 2            # the smallest legal grid level: takes grid_level_base out of the picture
    assert K.config_problems("EURUSD", cfg) == []
    # T-521: the EA rejects mult_start_base 0 and 1, so the multiplier cannot be switched off through it and a clamp to the cap would multiply the LAST knee (not the champion's ladder truncated):
    # the arm is refused (patch_for raises, skip_reason names it) instead of producing an invalid or different config.
    with pytest.raises(AssertionError):
        K.patch_for(arm, cfg, {})
    assert K.skip_reason("EURUSD", "early", arm, cfg) is not None


# ------------------------------------------------------------------ F2

def test_f2_verdict_is_antisymmetric():
    """Expected: win(x over y) <=> loss(y under x). Observed: verdict(1.0, 1.0201) == 'win', verdict(1.0201, 1.0) == 'tie' (the tolerance is 2% of the FIRST argument)."""
    mirror = {"win": "loss", "loss": "win", "tie": "tie"}                    # T-521: the band is now relative to the larger ratio, so the two orders agree (both 'tie' at 2.01%)
    assert K.verdict(1.0201, 1.0) == mirror[K.verdict(1.0, 1.0201)]


def test_f2_verdict_antisymmetric_seeded_band():
    rng = random.Random(514)
    broken = []
    for _ in range(2000):
        a = rng.uniform(0.2, 3.0)
        b = a * (1 + rng.uniform(-0.05, 0.05))
        v, w = K.verdict(a, b), K.verdict(b, a)
        ok = (v, w) in (("win", "loss"), ("loss", "win"), ("tie", "tie"))
        if not ok:
            broken.append((round(a, 4), round(b, 4), v, w))
    assert not broken, "%d of 2000 pairs: e.g. %s" % (len(broken), broken[:3])


def test_f2_paired_is_mirror_for_a_pair_in_the_band():
    rows = [{"sym": "S", "era": "early", "arm": "a", "m": {"yearly": 1.0201}, "ctl": {}}, {"sym": "S", "era": "early", "arm": "b", "m": {"yearly": 1.0}, "ctl": {}}]
    ab, ba = K.paired(rows, "a", "b"), K.paired(rows, "b", "a")
    assert (ab["win"], ab["loss"], ab["tie"]) == (ba["loss"], ba["win"], ba["tie"]), (ab, ba)


# ------------------------------------------------------------------ F3

def _rc(side, o, c, levels, reason):
    return {"direction": side, "levels": levels, "open_time": o, "close_time": c, "close_reason": reason, "closed": c is not None, "profit": 0.0}


def test_f3_leak_count_with_fractionless_timestamps():
    """Same leak as the fraction case, timestamps written without a fraction: expected 1, observed 0 (_life returns None -> 1e9)."""
    raw = [_rc(1, "2020-01-01T00:00:00", "2020-01-01T10:00:00", 6, "riskoff"), _rc(1, "2020-01-01T10:00:01", "2020-01-01T10:00:03", 1, "tp")]
    assert K.leak_count({"cycles_raw": raw}) == 1


def test_f3_census_with_fractionless_timestamps():
    raw = [_rc(1, "2020-01-01T00:00:00", "2020-01-01T10:00:00", 6, "basket_depth"), _rc(1, "2020-01-01T10:00:01", "2020-01-01T10:00:03", 1, "tp")]
    assert X.census(raw)["leaks"] == 1


def test_f3_life_with_fractionless_timestamps():
    assert X._life({"open_time": "2020-01-01T10:00:01", "close_time": "2020-01-01T10:00:03"}) == 2.0
