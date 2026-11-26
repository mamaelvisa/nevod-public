"""T-594: the NOMINAL tier arithmetic of one side's basket - grid STEP and TAKE by knee number - as a pure function of a config dict, for statistics scripts that need the geometry a basket was built with.

Self-contained port of python_bridge/engine/tiers.py:20-70 (grid_step_pips, tp_pips), themselves verbatim ports of logic/calc/calc_grid_step.mqh and logic/calc/calc_take_profit.mqh; written by the
core-digger subagent on 13.10.2026 (T-594, reader round 2: 'step and take in the tables are BASE values, the config carries progression tiers') and checked against the engine's own helpers on 9270 values
(100 random patches of logs/t509/fresh_EURCAD.json + 6 branch-stress configs + the EURCAD champion card): 0 mismatches. The --self-test repeats the comparison on built-in configs.
Field names are the SupervisorConfig names (docs/fields.yaml), per side suffix _buy / _sell. NOTE the traps: take_proffit_level2_* is the EA's Level1_5 and take_proffit_level3_* its Level2 (config.py:329-334).

NOMINAL means: grid_step_base_pips_<side> / take_proffit_base_pips_<side> exactly as written in the config. The engine trades exactly that ONLY in static mode (run_fixed_pass force_static, T-582 and later)
or before the first schedule row. In the default ADAPTIVE mode (every champion card has use_adx_gate on) it replaces both bases, every H1 bar, by clamp(round(base * vol_ratio), min_pips, max_pips)
(python_bridge/policy.py:62-77), vol_ratio = ATR(14) on H1 over the median of the last 200 ATR values clamped to 0.5-3.0 (regime.py:47-48, :102-120), and the tier add-ons stay UNSCALED; schedule rows with
a step under 5 are refused (settings.py:542-548), so bases of 2-4 pips are path-dependent. The numbers of this module are therefore the geometry AT vol_ratio 1, an estimate of what the pool runs
traded (DEBT T-594: the exact per-knee value is knowable only by running the engine; the cheaper approximation is the vol_ratio at the cycle's open time from a regime replay on H1 bars).
Also: the gap ladder (gap_control=op_stop) re-spaces its rungs (tick_core.py:3232-3265), so a real width is at least the designed one; 'levels' of a cycle are filled orders plus fuse-closed ones, while
level numbers can have holes after gap-ladder rebuilds (tick_core.py:1951, :3051-3066); the take with K orders counts market orders AND pending rungs (tick_core.py:881).

    ladder_width_pips(cfg, side, K)    = sum of step(lvl) for lvl = 2..K   (the K-th order opens when the move from the DEEPEST order reaches step(K); logic_handler.mqh:132 uses orders_count.all()+1)
    effective_take_pips(cfg, side, K)  = tp_pips(K): pips added in the profit direction to the REFERENCE price (the basket's break-even incl. entry commissions for tp_level_without_loss, the champions' type);
                                         it may be NEGATIVE (take_proffit_level1_corr < 0): the engine does not clamp it (tick_core.py:896-900).

    python -X utf8 scripts/t594_tiers.py --self-test
    python -X utf8 scripts/t594_tiers.py [logs/t509/fresh_SYMBOL.json]        # prints the width and the take at knees 1/2/5/10/15 of the first three candidates
"""
from __future__ import annotations

import json
import os
import sys

# SupervisorConfig defaults (python_bridge/config.py:1068-1119), used only when a key is absent from cfg.
DEFAULTS = {
    "grid_step_base_pips": 25,
    "take_proffit_base_pips": 18,
    "grid_add_pips_base": 1,            # engine name grid_value
    "grid_level_base": 6,
    "grid_level2_start_base": 10,
    "grid_level2_add_pips_base": 6,
    "grid_level3_base": 0,
    "grid_level3_add_pips_base": 0,
    "grid_stop_base": 0,
    "take_proffit_level1_base": 6,
    "take_proffit_level1_corr_base": 1,
    "take_proffit_level2_base": 0,
    "take_proffit_level2_corr_base": 0,
    "take_proffit_level3_base": 0,
    "take_proffit_level3_fix_pips_base": 0,
}


def _g(cfg: dict, name: str, side: str):
    key = "%s_%s" % (name, side)
    if key in cfg and cfg[key] is not None:
        return cfg[key]
    return DEFAULTS[name]


def adaptive_base(base_pips: int, vol_ratio: float, lo: int, hi: int) -> int:
    """policy.py:68-77: the base the engine trades in adaptive mode (python round(), bankers rounding, as policy.py)."""
    return int(max(lo, min(hi, round(base_pips * vol_ratio))))


def step_at_level(cfg: dict, side: str, lvl: int, base_step=None) -> int:
    """Pips between the deepest order and the order that is opened as level lvl (engine/tiers.py:20-42)."""
    step0 = _g(cfg, "grid_step_base_pips", side) if base_step is None else base_step
    add1 = _g(cfg, "grid_add_pips_base", side)
    l1 = _g(cfg, "grid_level_base", side)
    l2 = _g(cfg, "grid_level2_start_base", side)
    add2 = _g(cfg, "grid_level2_add_pips_base", side)
    l3 = _g(cfg, "grid_level3_base", side)
    add3 = _g(cfg, "grid_level3_add_pips_base", side)
    stop = _g(cfg, "grid_stop_base", side)

    def get(lv: int) -> int:
        if stop != 0 and stop < lv:                                   # tiers.py:22-23: grid_stop freezes the level
            lv = stop
        is1 = l1 != 0 and lv >= l1                                    # tiers.py:25-27: short-circuit chain
        is2 = l2 != 0 and is1 and lv >= l2
        is3 = l3 != 0 and is2 and lv >= l3
        if is3:                                                       # tiers.py:29-32
            return get(l3 - 1) + (lv + 1 - l3) * add3
        if is2:                                                       # tiers.py:33-36
            return get(l2 - 1) + (lv + 1 - l2) * add2
        if is1:                                                       # tiers.py:37-38
            return step0 + add1 * (lv + 1 - l1)
        return step0                                                  # tiers.py:39-40
    return get(lvl)


def take_at_count(cfg: dict, side: str, n: int, base_take=None) -> int:
    """Take distance in pips with n orders in the basket (engine/tiers.py:51-70)."""
    tp0 = _g(cfg, "take_proffit_base_pips", side) if base_take is None else base_take
    t1 = _g(cfg, "take_proffit_level1_base", side)
    c1 = _g(cfg, "take_proffit_level1_corr_base", side)
    t2 = _g(cfg, "take_proffit_level2_base", side)
    c2 = _g(cfg, "take_proffit_level2_corr_base", side)
    t3 = _g(cfg, "take_proffit_level3_base", side)
    fix3 = _g(cfg, "take_proffit_level3_fix_pips_base", side)

    def get(k: int) -> int:
        is1 = t1 != 0 and k >= t1                                     # tiers.py:53-55
        is2 = t2 != 0 and k >= t2
        is3 = t3 != 0 and k >= t3
        if is3:                                                       # tiers.py:57-58 (tp_type is forced to no-loss here)
            return fix3
        if is2:                                                       # tiers.py:59-63
            lvl1_count = t2 - 1
            return get(lvl1_count) + (k - lvl1_count) * c2
        if is1:                                                       # tiers.py:64-66
            return tp0 + c1 * (k + 1 - t1)
        return tp0                                                    # tiers.py:67-68
    return get(n)


def ladder_width_pips(cfg: dict, side: str, knees: int, base_step=None) -> int:
    """Designed distance, first order -> K-th order: the sum of step_at_level(2..K)."""
    return sum(step_at_level(cfg, side, lvl, base_step) for lvl in range(2, int(knees) + 1))


def effective_take_pips(cfg: dict, side: str, knees: int, base_take=None) -> int:
    """Take distance (pips, from the basket reference price) in force with the given number of orders in the basket."""
    return take_at_count(cfg, side, int(knees), base_take)


def self_test() -> int:
    def check(cond, msg):
        if not cond:
            raise AssertionError(msg)
    # hand-computed: step 10, tier 1 from knee 4 adding 2 a knee, tier 2 from knee 8 adding 5 a knee
    cfg = {"grid_step_base_pips_buy": 10, "grid_add_pips_base_buy": 2, "grid_level_base_buy": 4, "grid_level2_start_base_buy": 8, "grid_level2_add_pips_base_buy": 5,
           "grid_level3_base_buy": 0, "grid_stop_base_buy": 0, "take_proffit_base_pips_buy": 20, "take_proffit_level1_base_buy": 5, "take_proffit_level1_corr_base_buy": -3,
           "take_proffit_level2_base_buy": 0, "take_proffit_level3_base_buy": 0}
    check([step_at_level(cfg, "buy", k) for k in range(1, 10)] == [10, 10, 10, 12, 14, 16, 18, 23, 28], [step_at_level(cfg, "buy", k) for k in range(1, 10)])
    check(ladder_width_pips(cfg, "buy", 1) == 0 and ladder_width_pips(cfg, "buy", 2) == 10 and ladder_width_pips(cfg, "buy", 9) == 131, ladder_width_pips(cfg, "buy", 9))
    check(ladder_width_pips(cfg, "buy", 9, base_step=20) == 211 and step_at_level(cfg, "buy", 8, base_step=20) == 33, "base_step override: 20+20+22+24+26+28+33+38")
    check([take_at_count(cfg, "buy", k) for k in (1, 4, 5, 6, 15)] == [20, 20, 17, 14, -13], [take_at_count(cfg, "buy", k) for k in (1, 4, 5, 6, 15)])      # 20 - 3 * (k + 1 - 5) from knee 5; negative at 15
    check(effective_take_pips(cfg, "buy", 15) == -13 and effective_take_pips(cfg, "buy", 15, base_take=30) == -3, "effective take, base override")
    c2 = dict(cfg, take_proffit_level2_base_buy=9, take_proffit_level2_corr_base_buy=2)
    check(take_at_count(c2, "buy", 8) == 8 and take_at_count(c2, "buy", 9) == 10 and take_at_count(c2, "buy", 10) == 12, "take tier 2: tp(8) = 8, then + 2 a knee")
    c3 = dict(c2, take_proffit_level3_base_buy=12, take_proffit_level3_fix_pips_base_buy=7)
    check(take_at_count(c3, "buy", 11) == 14 and take_at_count(c3, "buy", 12) == 7 and take_at_count(c3, "buy", 15) == 7, "take tier 3 is a fixed take")
    cs = dict(cfg, grid_stop_base_buy=6)
    check(step_at_level(cs, "buy", 9) == 16 and step_at_level(cs, "buy", 5) == 14 and ladder_width_pips(cs, "buy", 9) == 10 + 10 + 12 + 14 + 16 + 16 + 16 + 16, "grid_stop freezes the level")
    c3s = dict(cfg, grid_level3_base_buy=9, grid_level3_add_pips_base_buy=4)
    check(step_at_level(c3s, "buy", 8) == 23 and step_at_level(c3s, "buy", 9) == 27, (step_at_level(c3s, "buy", 8), step_at_level(c3s, "buy", 9)))      # tier 3 from knee 9: step(8) + (9 + 1 - 9) * 4
    check(step_at_level(dict(cfg, grid_level2_start_base_buy=0), "buy", 9) == 22, "tier 2 start 0 means tier 2 off: 10 + 2 * (9 + 1 - 4)")
    check(step_at_level({}, "buy", 1) == 25 and step_at_level({}, "buy", 6) == 26 and take_at_count({}, "sell", 1) == 18 and take_at_count({}, "sell", 6) == 19, "defaults when keys are absent")
    check(step_at_level({"grid_step_base_pips_sell": None}, "sell", 1) == 25, "a None value falls back to the default")
    check(adaptive_base(10, 0.5, 5, 50) == 5 and adaptive_base(10, 3.0, 5, 25) == 25 and adaptive_base(3, 1.0, 5, 50) == 5 and adaptive_base(5, 0.5, 1, 50) == 2 and adaptive_base(20, 1.5, 5, 50) == 30, "adaptive base")
    check(step_at_level({"grid_level_base_buy": 0, "grid_level2_start_base_buy": 5, "grid_step_base_pips_buy": 7}, "buy", 9) == 7, "tier 1 off switches the higher tiers off")
    check(take_at_count({"take_proffit_level1_base_buy": 0, "take_proffit_base_pips_buy": 9}, "buy", 15) == 9, "take tier 1 off")
    # the engine's own helpers (pure functions, no run): the same values on the same configs
    try:
        import dataclasses
        import numpy as np
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if root not in sys.path:
            sys.path.insert(0, root)
        from python_bridge.config import SupervisorConfig
        from python_bridge.engine import tiers
    except ImportError as e:
        print("t594_tiers self-test: the engine parity part skipped (%s)" % e)
    else:
        names = {f.name for f in dataclasses.fields(SupervisorConfig)}
        full = {"grid_step_base_pips_buy": 12, "grid_step_base_pips_sell": 9, "take_proffit_base_pips_buy": 20, "take_proffit_base_pips_sell": 14,
                "grid_level_base_buy": 4, "grid_add_pips_base_buy": 2, "grid_level2_start_base_buy": 8, "grid_level2_add_pips_base_buy": 5,
                "take_proffit_level1_base_buy": 5, "take_proffit_level1_corr_base_buy": -3, "take_proffit_level1_base_sell": 3, "take_proffit_level1_corr_base_sell": 2}
        stress = [full,
                  dict(full, grid_level3_base_buy=12, grid_level3_add_pips_base_buy=3, grid_level3_base_sell=11, grid_level3_add_pips_base_sell=-2),
                  dict(full, grid_stop_base_buy=9, grid_stop_base_sell=13),
                  dict(full, take_proffit_level2_base_buy=8, take_proffit_level2_corr_base_buy=3, take_proffit_level1_base_buy=3, take_proffit_level1_corr_base_buy=2),
                  dict(full, take_proffit_level3_base_sell=12, take_proffit_level3_fix_pips_base_sell=7),
                  dict(full, grid_level_base_buy=0, grid_level2_start_base_buy=5, take_proffit_level1_base_sell=0),
                  dict(full, grid_level_base_buy=3, grid_level2_start_base_buy=6, grid_level3_base_buy=9, grid_level3_add_pips_base_buy=4, grid_stop_base_buy=14)]
        n = 0
        for c in stress:
            sc = SupervisorConfig(symbol="EURCAD", **{k: v for k, v in c.items() if k in names})
            for side in ("buy", "sell"):
                s = sc.static_engine_settings(side, np.datetime64("2030-01-01"))
                for lvl in range(1, 16):
                    check(step_at_level(c, side, lvl) == tiers.grid_step_pips(s, lvl), ("step", side, lvl))
                    check(effective_take_pips(c, side, lvl) == tiers.tp_pips(s, lvl), ("take", side, lvl))
                    n += 2
        check(n == 7 * 2 * 15 * 2, n)
    import contextlib
    import io
    import tempfile
    cfgs = {"champion_padded": {"grid_step_base_pips_buy": 10, "grid_add_pips_base_buy": 2, "grid_level_base_buy": 4, "grid_level2_start_base_buy": 8, "grid_level2_add_pips_base_buy": 5,
                                "take_proffit_base_pips_buy": 20, "take_proffit_level1_base_buy": 5, "take_proffit_level1_corr_base_buy": -3,
                                "grid_step_base_pips_sell": 5, "take_proffit_base_pips_sell": 10},
            "patch": {"n1": {}, "n2": {"grid_step_base_pips_buy": 10}, "n3": {}, "n4": {"grid_step_base_pips_buy": 99}}}
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "fresh_X.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cfgs, f)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            check(_main(["t594_tiers.py", path]) == 0, "main")
        out = buf.getvalue().splitlines()
        check(out.count("== n1 (patch over the champion config)") == 1 and "== n3 (patch over the champion config)" in out and not any("n4" in x for x in out) and len(out) == 3 * (1 + 2 * 4), out)
        check(out[1:5] == ["  side buy  base step 10 take 20", "    knees :      1      2      5     10     15", "    width :      0     10     46    164    404", "    take  :     20     20     17      2    -13"], out[1:5])
        check(out[5:9] == ["  side sell base step 5 take 10", "    knees :      1      2      5     10     15", "    width :      0      5     20     65    230", "    take  :     10     10     10     15     20"], out[5:9])
    print("t594_tiers self-test: OK")
    return 0


def _main(argv) -> int:
    if len(argv) > 1 and argv[1] == "--self-test":
        return self_test()
    path = argv[1] if len(argv) > 1 else "logs/t509/fresh_EURCAD.json"
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    base = d["champion_padded"]                       # the champion config as the farm pads it
    knees = (1, 2, 5, 10, 15)
    for name in list(d["patch"])[:3]:
        cfg = dict(base, **d["patch"][name])
        print("== %s (patch over the champion config)" % name)
        for side in ("buy", "sell"):
            print("  side %-4s base step %s take %s" % (side, cfg["grid_step_base_pips_" + side], cfg["take_proffit_base_pips_" + side]))
            print("    knees : " + " ".join("%6d" % k for k in knees))
            print("    width : " + " ".join("%6d" % ladder_width_pips(cfg, side, k) for k in knees))
            print("    take  : " + " ".join("%6d" % effective_take_pips(cfg, side, k) for k in knees))
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv))
