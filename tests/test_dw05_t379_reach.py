# -*- coding: utf-8 -*-
"""dw-05 (rv-shared-2 F01): scripts/t379_resolution_sweep.py walked only tier 1 of the grid step.

The engine (python_bridge/engine/tiers.py grid_step_pips) also applies grid_level2 / grid_level3 and caps
the knee at grid_stop; the config default has tier 2 ON (start 10, add 6). reach(), knees_within(),
exposure() and floating_loss() must therefore place the rungs where the ENGINE places them.

The oracle below does NOT go through t379: it maps the per-side config keys onto EngineSettings with the
config module's own table (python_bridge.config.PER_SIDE_STATIC_FIELDS) and sums the engine's step
function. 200 random configs, every tier switched on or off at random. Hermetic: no data, no engine run.
"""
import os
import random
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t379_resolution_sweep as T  # noqa: E402
from python_bridge.config import PER_SIDE_STATIC_FIELDS  # noqa: E402
from python_bridge.engine.settings import EngineSettings  # noqa: E402
from python_bridge.engine.tiers import grid_step_pips  # noqa: E402

pytestmark = pytest.mark.guard    # synthetic inputs, quick: runs on every commit (landed from a cloud run, 02.10)

SIDES = ("buy", "sell")


def _engine_settings(cfg, side):
    kw = {"grid_step": int(cfg["grid_step_base_pips_" + side])}
    for base, eng in PER_SIDE_STATIC_FIELDS.items():
        if eng in ("grid_value", "grid_level", "grid_level2", "grid_level2_add_pips",
                   "grid_level3", "grid_level3_add_pips", "grid_stop"):
            kw[eng] = int(cfg.get("%s_%s" % (base, side), 0) or 0)
    return EngineSettings(**kw)


def _rungs(cfg, side):
    """Distance in pips of every rung from the first one, as the engine spaces them."""
    s = _engine_settings(cfg, side)
    n = int(cfg["max_open_orders_base_" + side])
    pos = [0.0]
    for knee in range(2, n + 1):
        pos.append(pos[-1] + max(float(grid_step_pips(s, knee)), 0.0))
    return pos


def _oracle_lots(cfg, side, lots_base=0.01):
    ms = int(cfg.get("mult_start_base_" + side, 1) or 1)
    mult = float(cfg.get("multi_lots_factor_base_" + side) or 1.0)
    cap = float(cfg.get("max_lot_base_" + side, 0) or 0) * lots_base
    lot, out = lots_base, []
    for knee in range(1, int(cfg["max_open_orders_base_" + side]) + 1):
        if knee >= ms:
            lot *= mult
        out.append(min(lot, cap) if cap else lot)
    return out


def _random_cfg(rng):
    cfg = {}
    for side in SIDES:
        lvl = rng.randint(0, 8)
        lv2 = rng.choice([0, 0, lvl + rng.randint(1, 6)]) if lvl else 0      # EA: 0 or > grid_level
        lv3 = rng.choice([0, lv2 + rng.randint(1, 6)]) if lv2 else 0
        cfg.update({
            "grid_step_base_pips_" + side: rng.randint(2, 40),
            "grid_add_pips_base_" + side: rng.randint(0, 15),
            "grid_level_base_" + side: lvl,
            "grid_level2_start_base_" + side: lv2,
            "grid_level2_add_pips_base_" + side: rng.randint(0, 12),
            "grid_level3_base_" + side: lv3,
            "grid_level3_add_pips_base_" + side: rng.randint(0, 12),
            "grid_stop_base_" + side: rng.choice([0, 0, rng.randint(2, 20)]),
            "max_open_orders_base_" + side: rng.randint(2, 30),
            "mult_start_base_" + side: rng.randint(1, 6),
            "multi_lots_factor_base_" + side: rng.choice([1.0, 1.2, 1.5]),
            "max_lot_base_" + side: rng.choice([0, 3.0, 8.72]),
        })
    return cfg


CONFIGS = [_random_cfg(random.Random(1000 + i)) for i in range(200)]


def test_reviewer_scene_tier2_and_grid_stop():
    """The reproduction of rv-shared-2 F01 verbatim: AUDCAD-shaped sell side."""
    base = {"grid_step_base_pips_sell": 14, "grid_add_pips_base_sell": 13, "grid_level_base_sell": 6,
            "max_open_orders_base_sell": 15}
    assert T.reach(base, "sell") == pytest.approx(911.0)
    lv2 = dict(base, grid_level2_start_base_sell=9, grid_level2_add_pips_base_sell=6)
    assert T.reach(lv2, "sell") == pytest.approx(715.0)          # was 911: tier 2 ignored
    st = dict(base, grid_stop_base_sell=10)
    assert T.reach(st, "sell") == pytest.approx(716.0)           # was 911: grid_stop ignored


def test_reach_matches_engine_on_200_random_configs():
    bad = []
    for i, cfg in enumerate(CONFIGS):
        for side in SIDES:
            want = _rungs(cfg, side)[-1]
            got = T.reach(cfg, side)
            if abs(got - want) > 1e-9:
                bad.append((i, side, got, want))
    assert not bad, "%d of 400 sides differ, first: %r" % (len(bad), bad[:3])


def test_knees_exposure_floating_loss_match_engine_rungs():
    bad = []
    for i, cfg in enumerate(CONFIGS):
        for side in SIDES:
            pos = _rungs(cfg, side)
            lots = _oracle_lots(cfg, side)
            for dist in (0.0, pos[-1] * 0.37, pos[-1] * 0.81, pos[-1] + 5.0):
                k_want = max(k + 1 for k, p in enumerate(pos) if p <= dist)
                e_want = sum(l for p, l in zip(pos, lots) if p <= dist)
                f_want = sum(l * (dist - p) for p, l in zip(pos, lots) if p <= dist)
                got = (T.knees_within(cfg, side, dist), T.exposure(cfg, side, dist),
                       T.floating_loss(cfg, side, dist))
                if got[0] != k_want or abs(got[1] - e_want) > 1e-9 or abs(got[2] - f_want) > 1e-9:
                    bad.append((i, side, dist, got, (k_want, e_want, f_want)))
    assert not bad, "%d mismatches, first: %r" % (len(bad), bad[:2])


def test_deviation_gate_sees_tier2_move():
    """The gate must now see what the transform moves on tier 2 (was 0.8% where the engine moved 15.7%)."""
    lv2 = {"grid_step_base_pips_sell": 14, "grid_add_pips_base_sell": 13, "grid_level_base_sell": 6,
           "max_open_orders_base_sell": 15, "grid_level2_start_base_sell": 9,
           "grid_level2_add_pips_base_sell": 6}
    raw = T.transform(lv2, 2)
    eng_dev = abs(_rungs(raw, "sell")[-1] / _rungs(lv2, "sell")[-1] - 1.0)
    assert abs(T.reach(raw, "sell") / T.reach(lv2, "sell") - 1.0) == pytest.approx(eng_dev)
