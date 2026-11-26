# -*- coding: utf-8 -*-
"""dw-09: seeded tests of the PURE parts of scripts/t514_lever_tournament.py (no tape, no catalog, no farm).

Membership and counts of ARMS / DEPTH are NOT pinned (T-517 is still editing them): every test iterates over whatever the module declares.
Run with pandas<3 (a datetime64[us] tape makes the engine a silent no-op, finding rv-tests-1 F01) - nothing here loads a tape.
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

pytestmark = pytest.mark.guard    # synthetic inputs, quick: runs on every commit (landed from a cloud run, 02.10)

DAY = 86400
LO = 1_262_304_000  # 2010-01-01 UTC, a day boundary


# ------------------------------------------------------------------ synthetic champions

def _base_defaults() -> dict:
    from python_bridge.config import SupervisorConfig
    d = dataclasses.asdict(SupervisorConfig(symbol="EURUSD"))
    d.pop("symbol")
    return d


def synth_champion(cap_buy: int, cap_sell: int, rng: random.Random, level3: bool = True) -> dict:
    """A VALID champion-like config: defaults plus a ladder with tiers inside the cap (the control must pass validate() itself, checked by the tests)."""
    cfg = _base_defaults()
    for side, cap in (("buy", cap_buy), ("sell", cap_sell)):
        cfg["max_open_orders_base_" + side] = cap
        cfg["mult_stop_base_" + side] = rng.randint(cap - 3, cap)
        cfg["grid_stop_base_" + side] = rng.choice([0, cap, cap - 1])
        cfg["grid_level_base_" + side] = 5                                  # kept below every lowered cap used here (see test_dw09_findings for the field the patch does not lower)
        cfg["mult_start_base_" + side] = 3
        cfg["multi_lots_level2_start_base_" + side] = rng.randint(cap - 2, cap)
        cfg["grid_level2_start_base_" + side] = rng.randint(cap - 2, cap)
        cfg["take_proffit_level1_base_" + side] = rng.randint(cap - 2, cap)
        if level3:
            cfg["multi_lots_level3_base_" + side] = cap
            cfg["grid_level3_base_" + side] = cap
            cfg["take_proffit_level2_base_" + side] = cap - 1
    cfg["lots_base_buy"] = 0.02
    cfg["lots_base_sell"] = 0.03
    return cfg


def _champions(n: int = 6):
    rng = random.Random(9001)
    out = []
    for _ in range(n):
        c = rng.randint(14, 20)
        out.append(synth_champion(c, rng.randint(14, 20), rng, level3=False))
    return out


def test_synthetic_champions_are_valid_controls():
    for cfg in _champions():
        assert K.config_problems("EURUSD", cfg) == []


# ------------------------------------------------------------------ patch_for on every depth arm

@pytest.mark.parametrize("arm", sorted(K.DEPTH))
def test_depth_arm_patch_is_valid_and_within_cap(arm):
    k = K.DEPTH[arm]
    for cfg in _champions():
        patch = K.patch_for(arm, cfg, {})
        for side in ("buy", "sell"):
            cap = cfg["max_open_orders_base_" + side]
            assert patch["max_open_orders_base_" + side] == cap - k
            new_cap = cap - k
            merged = dict(cfg, **patch)
            for fld in K.STOP_FIELDS + K.TIER_FIELDS:
                v = int(merged.get("%s_%s" % (fld, side)) or 0)
                assert v == 0 or v <= new_cap, (arm, side, fld, v, new_cap)
        assert K.config_problems("EURUSD", dict(cfg, **patch)) == []


@pytest.mark.parametrize("arm", sorted(K.DEPTH))
def test_depth_arm_does_not_touch_other_fields_and_is_idempotent_input(arm):
    cfg = _champions(1)[0]
    before = dict(cfg)
    patch = K.patch_for(arm, cfg, {})
    assert cfg == before                                                    # the champion dict is not mutated
    allowed = {"max_open_orders_base_%s" % s for s in ("buy", "sell")}
    allowed |= {"%s_%s" % (f, s) for f in K.STOP_FIELDS + K.TIER_FIELDS for s in ("buy", "sell")}
    assert set(patch) <= allowed
    assert patch == K.patch_for(arm, cfg, {})


def test_depth_arm_stop_goes_down_to_cap_tier_goes_to_zero():
    cfg = synth_champion(14, 14, random.Random(1), level3=False)
    cfg.update(mult_stop_base_buy=13, grid_stop_base_buy=0, multi_lots_level2_start_base_buy=13, grid_level2_start_base_buy=9)
    arm = next(a for a in K.DEPTH if K.DEPTH[a] == 3)
    patch = K.patch_for(arm, cfg, {})
    assert patch["max_open_orders_base_buy"] == 11
    assert patch["mult_stop_base_buy"] == 11                                # stop above the cap: lowered TO it
    assert "grid_stop_base_buy" not in patch                                # 0 = uncapped stays untouched
    assert patch["multi_lots_level2_start_base_buy"] == 0                   # tier above the cap: off
    assert "grid_level2_start_base_buy" not in patch                        # tier inside the cap: untouched


def test_depth_arm_side_without_cap_is_skipped():
    cfg = synth_champion(14, 14, random.Random(2), level3=False)
    cfg["max_open_orders_base_sell"] = 0
    patch = K.patch_for(next(iter(K.DEPTH)), cfg, {})
    assert "max_open_orders_base_sell" not in patch and "max_open_orders_base_buy" in patch


def test_depth_arm_refuses_ladder_of_fewer_than_two_knees():
    for arm, k in K.DEPTH.items():
        cfg = synth_champion(14, 14, random.Random(3), level3=False)
        cfg["max_open_orders_base_buy"] = k + 1                             # leaves ONE knee
        with pytest.raises(AssertionError):
            K.patch_for(arm, cfg, {})
        cfg["max_open_orders_base_buy"] = k + 2                             # leaves exactly two: allowed by the guard ...
        cfg["mult_start_base_buy"] = 2                                      # ... when the multiplier start fits it (T-521: a start above the lowered cap is refused, the EA cannot switch the multiplier off)
        assert K.patch_for(arm, cfg, {})["max_open_orders_base_buy"] == 2


def test_noop_and_window_arms():
    cfg = {"max_spread": 17}
    assert K.patch_for("noop", cfg, {}) == {"max_spread": 17}
    assert K.patch_for("noop", {}, {}) == {"max_spread": 50}
    win = {"gate": [["2020-01-01 00:00", "2020-01-02 00:00"]], "rand": [["2020-02-01 00:00", "2020-02-02 00:00"]], "book": [["2020-01-01 00:00", "2021-01-01 00:00"]]}
    p = K.patch_for("pause", {"new_position_pauses": [["a", "b"]]}, win)
    assert p["new_position_pauses"] == [["a", "b"]] + win["gate"]
    p = K.patch_for("tpause", {}, win)
    assert p == {"trade_pauses": win["gate"]}
    cfg = {"lots_base_buy": 0.02, "lots_base_sell": 0.03}
    g = K.patch_for("gH", cfg, win)
    assert g["riskoff_windows"] == win["gate"]
    assert g["riskoff_book_lots_base_buy"] == pytest.approx(64 * 0.02)
    assert g["riskoff_keep_lots_base_sell"] == pytest.approx(32 * 0.02)
    assert K.patch_for("rF", cfg, win)["riskoff_windows"] == win["rand"]
    assert K.patch_for("rF", cfg, win)["riskoff_keep_lots_base_buy"] == 0.0
    assert K.patch_for("bF", cfg, win)["riskoff_windows"] == win["book"]
    with pytest.raises(SystemExit):
        K.patch_for("gF", {"lots_base_buy": 0.0, "lots_base_sell": 0.0}, win)


def test_unit_lots_is_smaller_positive_first_lot():
    assert K.unit_lots({"lots_base_buy": 0.05, "lots_base_sell": 0.02}) == 0.02
    assert K.unit_lots({"lots_base_buy": 0.0, "lots_base_sell": 0.02}) == 0.02
    assert K.unit_lots({}) == 0.0


# ------------------------------------------------------------------ reaches / cap_binds

def test_reaches_boundary():
    for cap in (5, 10, 14):
        for k in (1, 2, 3, 7):
            thr = cap - k + 1
            assert K.reaches(thr, cap, k) is True
            assert K.reaches(thr - 1, cap, k) is False
            assert K.reaches(thr + 5, cap, k) is True
    assert K.reaches(10, 10) is True and K.reaches(9, 10) is False           # k = 1 default: the old test levels >= cap
    assert K.reaches(99, 0, 2) is False and K.reaches(99, None, 2) is False  # no cap: nothing is cut
    assert K.reaches(None, 10, 1) is False                                   # unknown depth counts as 0
    assert isinstance(K.reaches(3, 3), bool)


def test_cap_binds_reads_each_side_against_its_own_cap(monkeypatch):
    import t508_floor_levers as T
    cycles = [{"direction": 1, "levels": 9}, {"direction": -1, "levels": 3}]
    monkeypatch.setattr(T, "era_docs", lambda sym, flag: "docs")
    monkeypatch.setattr(T, "_era_views", lambda docs: {"early": {"cycles_raw": cycles}})
    cfg = {"max_open_orders_base_buy": 10, "max_open_orders_base_sell": 4}
    assert K.cap_binds("X", "early", cfg, 2) is True                         # buy: 9 >= 10-2+1
    assert K.cap_binds("X", "early", cfg, 1) is False                        # buy: 9 < 10; sell: 3 < 4
    cfg2 = {"max_open_orders_base_buy": 20, "max_open_orders_base_sell": 4}
    assert K.cap_binds("X", "early", cfg2, 2) is True                        # sell: 3 >= 4-2+1
    assert K.cap_binds("X", "early", cfg2, 1) is False
    assert K.cap_binds("X", "mid", cfg, 1) is False                          # era without a view
    assert K.cap_binds("X", "early", {}, 1) is False                         # no caps at all


# ------------------------------------------------------------------ place_random

def _windows(rng, n):
    iv, t = [], LO
    for _ in range(n):
        t += rng.randint(1, 5) * DAY
        ln = rng.randint(1, 6) * DAY
        iv.append([t, t + ln])
        t += ln
    return iv


def test_place_random_invariants_seeded():
    for seed in range(40):
        rng = random.Random(seed)
        iv = _windows(rng, rng.randint(1, 8))
        lo, hi = LO, LO + 400 * DAY
        out = K.place_random(iv, lo, hi, random.Random(seed))
        assert len(out) == len(iv)                                           # room is ample: nothing dropped
        assert sorted(w[1] - w[0] for w in out) == sorted(w[1] - w[0] for w in iv)
        assert out == sorted(out)
        for s, e in out:
            assert lo <= s and e <= hi and (s - lo) % DAY == 0               # inside [lo, hi), on the day grid
        for (s0, e0), (s1, e1) in zip(out, out[1:]):
            assert e0 <= s1                                                  # no overlap
        assert out == K.place_random(iv, lo, hi, random.Random(seed))        # seed-stable


def test_place_random_does_not_mutate_input_and_differs_by_seed():
    iv = _windows(random.Random(5), 4)
    snap = [list(w) for w in iv]
    a = K.place_random(iv, LO, LO + 1000 * DAY, random.Random(1))
    b = K.place_random(iv, LO, LO + 1000 * DAY, random.Random(2))
    assert iv == snap and a != b


def test_place_random_drops_unplaceable_and_empty():
    assert K.place_random([], LO, LO + 10 * DAY, random.Random(0)) == []
    assert K.place_random([[0, 20 * DAY]], LO, LO + 10 * DAY, random.Random(0)) == []     # longer than the span: dropped
    assert K.place_random([[5, 5], [9, 3]], LO, LO + 10 * DAY, random.Random(0)) == []    # non-positive length: dropped
    full = K.place_random([[0, 10 * DAY]], LO, LO + 10 * DAY, random.Random(0))
    assert full == [[LO, LO + 10 * DAY]]                                                    # exactly the span: one slot
    # two windows that together exceed the span cannot both be placed: the drop is visible in the count
    out = K.place_random([[0, 6 * DAY], [0, 6 * DAY]], LO, LO + 10 * DAY, random.Random(0))
    assert len(out) == 1


# ------------------------------------------------------------------ verdict / paired / summarize

def test_verdict_basics_and_none():
    assert K.verdict(None, 1.0) is None and K.verdict(1.0, None) is None
    assert K.verdict(1.0, 1.019) == "tie" and K.verdict(1.0, 0.981) == "tie"      # inside the 2% edge
    assert K.verdict(1.0, 1.021) == "win" and K.verdict(1.0, 0.979) == "loss"     # outside it
    assert K.verdict(0.1, 0.104) == "tie" and K.verdict(0.1, 0.106) == "win"      # absolute floor 0.005 beats 2% of a small base
    assert K.verdict(0.0, 0.004) == "tie" and K.verdict(0.0, -0.006) == "loss"
    assert K.verdict(-1.0, -0.97) == "win" and K.verdict(-1.0, -1.03) == "loss"   # tolerance uses |r0|
    assert K.verdict(1.0, 1.0) == "tie"


def test_verdict_mirror_away_from_the_tie_edge():
    rng = random.Random(514)
    for _ in range(500):
        a = rng.uniform(-2, 3)
        b = a + rng.choice([-1, 1]) * rng.uniform(0.06, 1.5) * max(abs(a), 0.2)    # at least 6% apart: clear of both tolerances
        v, w = K.verdict(a, b), K.verdict(b, a)
        assert {v, w} == {"win", "loss"} and v != w
    for _ in range(200):
        a = rng.uniform(0.2, 3)
        b = a * (1 + rng.uniform(-0.01, 0.01))                                       # well inside the tie, both directions
        assert K.verdict(a, b) == "tie" and K.verdict(b, a) == "tie"


def _m(yearly, income=10.0, floor=100.0, trades=50, years=2.0, fires=None):
    return {"income": income, "floor": floor, "yearly": yearly, "trades": trades, "years": years, "fires": fires, "leaks": None}


def _rows(rng, n=60):
    rows = []
    for i in range(n):
        arm = rng.choice(["cap", "cap2", "pause"])
        era = rng.choice(list(K.ERAS))
        cy = rng.choice([None, 1.0, 0.5, 0.0, 1.0])
        my = rng.choice([None, 1.0, 1.01, 1.5, 0.5, 0.0])
        rows.append({"sym": "S%d" % (i % 7), "era": era, "arm": arm, "m": _m(my, income=rng.uniform(1, 50), floor=rng.uniform(10, 200), trades=rng.randint(1, 90), fires=rng.choice([None, 3])),
                     "ctl": _m(cy, income=rng.uniform(1, 50), floor=rng.uniform(10, 200), trades=rng.choice([0, 40, 80]))})
    return rows


def test_summarize_conserves_cells_and_filters_by_arm_and_era():
    rows = _rows(random.Random(77))
    for arm in ("cap", "cap2", "pause", "missing"):
        s = K.summarize(rows, arm)
        assert s["n"] == sum(1 for r in rows if r["arm"] == arm)
        assert s["win"] + s["loss"] + s["tie"] + s["unmeasured"] == s["n"]
        for e in K.ERAS:
            se = K.summarize(rows, arm, (e,))
            assert se["win"] + se["loss"] + se["tie"] + se["unmeasured"] == se["n"]
        by_era = sum(K.summarize(rows, arm, (e,))["n"] for e in K.ERAS)
        assert by_era == s["n"]
        for k in ("win", "loss", "tie", "unmeasured"):
            assert s[k] == sum(K.summarize(rows, arm, (e,))[k] for e in K.ERAS)


def test_summarize_counts_and_price():
    ctl = _m(1.0, income=20.0, floor=100.0, trades=100, years=2.0)
    rows = [
        {"sym": "A", "era": "early", "arm": "cap", "m": _m(1.5, income=15.0, floor=60.0, trades=80), "ctl": ctl},     # win, floor fell
        {"sym": "B", "era": "early", "arm": "cap", "m": _m(0.5, income=30.0, floor=150.0, trades=120), "ctl": ctl},   # loss, floor grew
        {"sym": "C", "era": "mid", "arm": "cap", "m": _m(1.01, income=20.0, floor=100.0, trades=100), "ctl": ctl},    # tie
        {"sym": "D", "era": "mid", "arm": "cap", "m": _m(None, income=1.0, floor=0.0, trades=1), "ctl": ctl},         # unmeasured
    ]
    s = K.summarize(rows, "cap")
    assert (s["win"], s["loss"], s["tie"], s["unmeasured"], s["n"]) == (1, 1, 1, 1, 4)
    assert len(s["d_inc"]) == len(s["d_fl"]) == len(s["d_ratio"]) == 3        # the unmeasured cell contributes to no list
    assert s["trades"] == [0.8, 1.2, 1.0]
    assert s["saved"] == pytest.approx(40.0)                                   # only cell A lowered the floor
    assert s["lost"] == pytest.approx((20.0 - 15.0) / 2.0)
    assert s["price"] == pytest.approx(2.5 / 40.0)
    assert s["base_fl"] == pytest.approx(100.0) and s["scale_price"] == pytest.approx(10.0 / 100.0)
    assert K.summarize([], "cap")["price"] is None


def test_paired_counts_and_mirror_on_clear_gaps():
    rng = random.Random(3)
    rows = []
    for i in range(30):
        for arm, y in (("cap", rng.uniform(0.5, 1.5)), ("cap2", rng.uniform(0.5, 1.5))):
            rows.append({"sym": "S%d" % i, "era": "early", "arm": arm, "m": _m(y), "ctl": _m(1.0)})
    rows.append({"sym": "ONLY", "era": "mid", "arm": "cap", "m": _m(1.0), "ctl": _m(1.0)})     # no partner: not counted
    rows.append({"sym": "NONE", "era": "mid", "arm": "cap", "m": _m(None), "ctl": _m(1.0)})
    rows.append({"sym": "NONE", "era": "mid", "arm": "cap2", "m": _m(1.0), "ctl": _m(1.0)})
    ab, ba = K.paired(rows, "cap", "cap2"), K.paired(rows, "cap2", "cap")
    assert ab["n"] == ab["win"] + ab["loss"] + ab["tie"] and ab["n"] <= 30
    assert (ab["win"], ab["loss"], ab["tie"]) == (ba["loss"], ba["win"], ba["tie"])             # clear gaps (uniform draws): the exact edge is in test_dw09_findings
    assert K.paired(rows, "cap", "nothing")["n"] == 0


def test_paired_direction_is_a_against_b():
    rows = [{"sym": "S", "era": "early", "arm": "a", "m": _m(2.0), "ctl": _m(1.0)}, {"sym": "S", "era": "early", "arm": "b", "m": _m(1.0), "ctl": _m(1.0)}]
    assert K.paired(rows, "a", "b") == {"win": 1, "loss": 0, "tie": 0, "n": 1}


def test_th_threshold_rounding():
    assert K._th(4, K.TOTAL_CELLS, True) == 4 and K._th(4, K.TOTAL_CELLS, False) == 4
    assert K._th(4, 10, True) == 2 and K._th(4, 10, False) == 1


# ------------------------------------------------------------------ adjusted_leg

def _t(s):
    return "2020-01-01T%s.000000000" % s


def _doc(raw, events=None, sides=True):
    d = {"cycles_raw": raw, "leg": {"hours": [], "cycles": []}}
    if sides:
        d["sides"] = {"long": {"hour_epoch": [], "floating_close": [], "margin_close": []}, "short": {"hour_epoch": [], "floating_close": [], "margin_close": []}}
    if events is not None:
        d["riskoff_stats"] = {"events": events}
    return d


def _cyc(direction, o, c, profit, closed=True):
    return {"direction": direction, "levels": 3, "open_time": _t(o), "close_time": _t(c) if c else None, "profit": profit, "closed": closed, "close_reason": "tp"}


A, B = 0, 4_000_000_000


def _total(leg):
    return sum(p for _t, p in leg["cycles"])


def test_adjusted_leg_without_events_is_the_plain_leg():
    raw = [_cyc(1, "00:00:00", "01:00:00", 5.0), _cyc(-1, "00:00:00", "02:00:00", -2.0), _cyc(1, "03:00:00", None, 9.0, closed=False)]
    leg = K.adjusted_leg(_doc(raw), A, B)
    assert _total(leg) == pytest.approx(3.0)                                  # the open cycle is not booked
    assert [t for t, _p in leg["cycles"]] == sorted(t for t, _p in leg["cycles"])


def test_adjusted_leg_drain_inside_closed_cycle_conserves_total():
    raw = [_cyc(1, "00:00:00", "10:00:00", 5.0)]
    ev = [[_t("05:00:00"), "buy", "drain", 0, 0, -3.0]]
    leg = K.adjusted_leg(_doc(raw, ev), A, B)
    assert _total(leg) == pytest.approx(5.0)                                  # the chunk moves from the cycle's close to its own hour: total unchanged
    assert len(leg["cycles"]) == 2
    (t0, p0), (t1, p1) = leg["cycles"]
    assert t0 < t1 and p0 == pytest.approx(-3.0) and p1 == pytest.approx(8.0)


def test_adjusted_leg_drain_in_open_cycle_is_added_not_subtracted():
    raw = [_cyc(1, "00:00:00", None, 0.0, closed=False)]
    ev = [[_t("05:00:00"), "BUY", "drain", 0, 0, -3.0]]
    leg = K.adjusted_leg(_doc(raw, ev), A, B)
    assert leg["cycles"] and _total(leg) == pytest.approx(-3.0)               # nothing to subtract from: the chunk is booked at its time


def test_adjusted_leg_event_between_cycles_and_direction_matching():
    raw = [_cyc(1, "00:00:00", "01:00:00", 5.0), _cyc(1, "03:00:00", "04:00:00", 2.0), _cyc(-1, "00:00:00", "10:00:00", 1.0)]
    ev = [[_t("02:00:00"), "buy", "drain", 0, 0, -1.5],                       # between the two buy cycles: no span holds it
          [_t("05:00:00"), "sell", "drain", 0, 0, -4.0]]                      # inside the sell cycle only
    leg = K.adjusted_leg(_doc(raw, ev), A, B)
    assert _total(leg) == pytest.approx(5.0 + 2.0 + 1.0 - 1.5)                # the between-cycles chunk is extra booked P&L, the sell one is conserved
    assert min(p for _t, p in leg["cycles"]) == pytest.approx(-4.0)


def test_adjusted_leg_ignores_short_rows_and_non_drain_events():
    raw = [_cyc(1, "00:00:00", "10:00:00", 5.0)]
    ev = [[_t("05:00:00"), "buy", "drain", 0, -3.0],                          # 5 fields: ignored
          [_t("05:00:00"), "buy", "flatten", 0, 0, -3.0],                     # not a drain
          [], ["x"], [None, "buy", "drain", 0, 0, -3.0]]                      # unparsable time
    leg = K.adjusted_leg(_doc(raw, ev), A, B)
    import t354_short_ladder as S
    assert leg["cycles"] == [(S._ep(_t("10:00:00")), 5.0)]


def test_adjusted_leg_cuts_to_window_and_falls_back_without_sides():
    import t354_short_ladder as S
    raw = [_cyc(1, "00:00:00", "01:00:00", 5.0), _cyc(1, "03:00:00", "04:00:00", 2.0)]
    cut = S._ep(_t("02:00:00"))
    leg = K.adjusted_leg(_doc(raw), cut, B)
    assert _total(leg) == pytest.approx(2.0)
    doc = _doc(raw, sides=False)
    # hour-grid epochs: since T-651 (03.11) a closed cycle is booked at the START of its curve hour, so toy epochs 10 and 50 both fell to 0
    h = 3600
    doc["leg"] = {"hours": [(10 * h, 0.0, 1.0)], "cycles": [(10 * h, 7.0), (50 * h, 1.0)]}
    assert K.adjusted_leg(doc, 0, 20 * h) == {"hours": [(10 * h, 0.0, 1.0)], "cycles": [(10 * h, 7.0)]}


def test_adjusted_leg_conservation_random_events_seeded():
    import t354_short_ladder as S
    rng = random.Random(21)
    for _ in range(60):
        raw, t = [], 0
        for _i in range(rng.randint(1, 6)):
            o = t + rng.randint(1, 3000)
            c = o + rng.randint(1, 3000)
            t = c
            raw.append({"direction": rng.choice([1, -1]), "levels": 2, "open_time": "2020-01-01T%02d:%02d:%02d.000000000" % (o // 3600, o % 3600 // 60, o % 60),
                        "close_time": "2020-01-01T%02d:%02d:%02d.000000000" % (c // 3600, c % 3600 // 60, c % 60), "profit": round(rng.uniform(-5, 5), 2), "closed": True, "close_reason": "tp"})
        ev = []
        for _j in range(rng.randint(0, 4)):
            e = rng.randint(0, t + 500)
            ev.append(["2020-01-01T%02d:%02d:%02d.000000000" % (e // 3600, e % 3600 // 60, e % 60), rng.choice(["buy", "sell"]), "drain", 0, 0, round(rng.uniform(-4, 0), 2)])
        leg = K.adjusted_leg(_doc(raw, ev), A, B)
        # expected total: the closed profits + every chunk NOT held by a closed cycle of its side (first matching span in file order, as the code does)
        exp = sum(r["profit"] for r in raw)
        for e in ev:
            et = S._ep(e[0])
            d = 1 if e[1] == "buy" else -1
            held = None
            for r in raw:
                if r["direction"] == d and S._ep(r["open_time"]) <= et <= S._ep(r["close_time"]):
                    held = r
                    break
            if held is None:
                exp += e[5]
        assert _total(leg) == pytest.approx(exp, abs=1e-9)


# ------------------------------------------------------------------ leak_count

def _rc(side, o, c, levels, reason):
    return {"direction": side, "levels": levels, "open_time": o, "close_time": c, "close_reason": reason, "closed": c is not None}


def T9(s):
    return "2020-01-01T%s.000000000" % s


def test_leak_count_basic_and_edges():
    # a reaction close, then a 1-level cycle of the same side that lives 2 s: one leak
    raw = [_rc(1, T9("00:00:00"), T9("10:00:00"), 6, "riskoff"), _rc(1, T9("10:00:01"), T9("10:00:03"), 1, "tp")]
    assert K.leak_count({"cycles_raw": raw}) == 1
    # same-instant reopen counts (open >= close)
    raw[1] = _rc(1, T9("10:00:00"), T9("10:00:02"), 1, "tp")
    assert K.leak_count({"cycles_raw": raw}) == 1
    # a successor opened one second BEFORE the close is not a successor
    raw[1] = _rc(1, T9("09:59:59"), T9("10:00:02"), 1, "tp")
    assert K.leak_count({"cycles_raw": raw}) == 0
    # other side, slow successor, multi-level successor, still-open successor, non-riskoff predecessor: none leaks
    base = _rc(1, T9("00:00:00"), T9("10:00:00"), 6, "riskoff")
    for nxt in (_rc(-1, T9("10:00:01"), T9("10:00:03"), 1, "tp"), _rc(1, T9("10:00:01"), T9("11:00:00"), 1, "tp"),
                _rc(1, T9("10:00:01"), T9("10:00:03"), 2, "tp"), _rc(1, T9("10:00:01"), None, 1, None)):
        assert K.leak_count({"cycles_raw": [base, nxt]}) == 0
    assert K.leak_count({"cycles_raw": [dict(base, close_reason="basket_depth"), _rc(1, T9("10:00:01"), T9("10:00:03"), 1, "tp")]}) == 0
    assert K.leak_count({}) == 0 and K.leak_count({"cycles_raw": []}) == 0


def test_leak_count_only_the_first_successor_is_judged_and_threshold_is_strict():
    base = _rc(1, T9("00:00:00"), T9("10:00:00"), 6, "riskoff")
    slow_then_fast = [base, _rc(1, T9("10:00:01"), T9("12:00:00"), 1, "tp"), _rc(1, T9("12:00:01"), T9("12:00:02"), 1, "tp")]
    assert K.leak_count({"cycles_raw": slow_then_fast}) == 0
    five = [base, _rc(1, T9("10:00:00"), T9("10:00:05"), 1, "tp")]
    assert K.leak_count({"cycles_raw": five}) == 0                           # life 5.0 s is not < 5
    assert K.leak_count({"cycles_raw": five}, short_s=5.5) == 1


def test_leak_count_two_baskets_two_sides():
    raw = [_rc(1, T9("00:00:00"), T9("01:00:00"), 6, "riskoff"), _rc(1, T9("01:00:01"), T9("01:00:03"), 1, "tp"),
           _rc(-1, T9("00:00:00"), T9("02:00:00"), 6, "riskoff"), _rc(-1, T9("02:00:01"), T9("02:00:02"), 1, "tp")]
    assert K.leak_count({"cycles_raw": raw}) == 2
