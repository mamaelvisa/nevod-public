# -*- coding: utf-8 -*-
"""Property / invariant tests for the money machine (scripts/t268_mutual_aid.py:withdrawal_machine).

Seeded random legs (no hypothesis dependency), several hundred cases per property.
Legs have the shape {"hours": [(epoch, floating, margin), ...], "cycles": [(epoch, profit), ...]}.

Invariants covered: conservation (no stash), monotonicity of survival in capital, determinism,
bit-identity of stash=None with the pre-stash implementation (oracle embedded below, taken from
git ea45423^), stash invariants (stash=inf), edge cases, joint_margin.
"""
import math
import os
import random
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import t268_mutual_aid as M          # noqa: E402
import t354_short_ladder as L        # noqa: E402

H = 3600
N_CASES = 250
EPS = 1e-6


# ---------------------------------------------------------------- generators
def rand_leg(rng, n_hours=None, zero_margin_p=0.1, depth=None):
    n = n_hours or rng.randint(1, 120)
    t0 = 1_600_000_000 // H * H
    depth = depth if depth is not None else rng.choice([50.0, 300.0, 1500.0])
    hours, fl = [], 0.0
    for i in range(n):
        fl = min(rng.uniform(-depth, 0.0) if rng.random() < 0.3 else fl * rng.uniform(0.5, 1.1), 50.0)
        mg = 0.0 if rng.random() < zero_margin_p else rng.uniform(50.0, 800.0)
        hours.append((t0 + i * H, fl, mg))
    cycles = []
    for _ in range(rng.randint(0, 25)):
        e = t0 + rng.randint(-2, n + 1) * H + rng.choice([0, 0, 1800])
        p = rng.choice([0.0, rng.uniform(-200.0, -1.0), rng.uniform(1.0, 120.0), rng.uniform(1.0, 120.0)])
        cycles.append((e, p))
    cycles.sort(key=lambda c: c[0])
    return {"hours": hours, "cycles": cycles}


def rand_legs(rng, k=None, **kw):
    k = k or rng.choice([1, 1, 2, 3])
    n = rng.randint(1, 120)
    return {"L%d" % i: rand_leg(rng, n_hours=rng.randint(max(1, n // 2), n), **kw) for i in range(k)}


def cum_profit_at(legs, e):
    return sum(p for v in legs.values() for (t, p) in v["cycles"] if t <= e)


def survived(w):
    return w["dead_at"] is None


# ------------------------------------------------------------ 1. conservation
def test_conservation_tp_no_stash():
    rng = random.Random(1)
    for _ in range(N_CASES):
        legs = rand_legs(rng)
        cap = rng.choice([200.0, 1000.0, 5000.0])
        cush = rng.choice([0.0, 0.0, 100.0])
        tr = []
        M.withdrawal_machine(legs, cap, cushion=cush, track=tr, mode="tp")
        for e, eq, bal, cash in tr:
            assert abs(bal + cash - (cap + cush + cum_profit_at(legs, e))) < EPS * (1 + abs(cash)), (e, bal, cash)
            assert bal <= cap + cush + EPS                       # loss stays, profit leaves at once
            assert cash >= -EPS
        cs = [c for _, _, _, c in tr]
        assert all(b >= a - EPS for a, b in zip(cs, cs[1:]))     # the piggy never gives money back


# ------------------------------------------------------------ 2. monotonicity
def test_alive_monotone_in_capital():
    rng = random.Random(2)
    grid = [50.0, 150.0, 400.0, 1000.0, 2500.0, 6000.0, 20000.0]
    for _ in range(N_CASES):
        legs = rand_legs(rng)
        so = rng.choice([50.0, 81.0])
        flags = [survived(M.withdrawal_machine(legs, c, mode="tp", stop_out_pct=so)) for c in grid]
        assert flags == sorted(flags), (grid, flags)              # False... then True...


# ------------------------------------------------------------- 3. determinism
def test_determinism():
    rng = random.Random(3)
    for _ in range(N_CASES // 2):
        legs = rand_legs(rng)
        kw = dict(capital=rng.choice([300.0, 1500.0]), mode=rng.choice(list(M.WITHDRAW_MODES)), every_days=1.0)
        t1, t2 = [], []
        assert M.withdrawal_machine(legs, track=t1, **kw) == M.withdrawal_machine(legs, track=t2, **kw)
        assert t1 == t2
        s1, s2, l1, l2 = [], [], [], []
        a = M.withdrawal_machine(legs, stash=2000.0, track=s1, stash_log=l1, **kw)
        b = M.withdrawal_machine(legs, stash=2000.0, track=s2, stash_log=l2, **kw)
        assert a == b and s1 == s2 and l1 == l2


# ------------------------------------------- 4. stash=None vs the pre-stash oracle
def old_machine(legs, capital, cushion=0.0, every_days=30.0, stop_out_pct=50.0, track=None, mode="tp"):
    """Compact copy of withdrawal_machine as of git ea45423^ (before the stash was introduced)."""
    piggy = mode == "tp"
    idx = {s: {e: (fl, mg) for e, fl, mg in v["hours"]} for s, v in legs.items()}
    all_e = sorted({e for v in idx.values() for e in v})
    merged = sorted(((c[0], c[1]) for s in legs for c in legs[s]["cycles"]), key=lambda x: x[0])
    mi = 0
    keep = float(capital) + float(cushion)
    bal, cash, dead_at = keep, 0.0, None
    worst, next_pay, cash_mark, loss_cycles, loss_sum, pays = float("inf"), None, 0.0, 0, 0.0, []
    for e in all_e:
        if next_pay is None:
            next_pay = e + every_days * 86400
        while mi < len(merged) and merged[mi][0] <= e:
            profit = merged[mi][1]
            mi += 1
            bal += profit
            if profit < 0:
                loss_cycles += 1
                loss_sum += profit
            if piggy and bal > keep:
                cash += bal - keep
                bal = keep
            elif mode == "confiscate" and profit > 0:
                bal -= profit
                cash += profit
        fl = sum((idx[s].get(e) or (0.0, 0.0))[0] for s in legs)
        mg = sum((idx[s].get(e) or (0.0, 0.0))[1] for s in legs)
        eq = bal + fl
        if track is not None:
            track.append((e, eq, bal, cash))
        if mg > 0:
            level = 100.0 * eq / mg
            worst = min(worst, level)
            if level < stop_out_pct:
                dead_at = e
                break
        if e >= next_pay:
            if mode == "accumulate":
                take = 0.0
            elif piggy or mode == "confiscate":
                take = cash - cash_mark
                cash_mark = cash
            else:
                take = min(bal - keep, eq - keep)
                if take > 0:
                    bal -= take
                    cash += take
            pays.append((e, max(0.0, take)))
            next_pay = e + every_days * 86400
    return {"cash": cash, "dead_at": dead_at, "worst_level": (worst if worst < float("inf") else 0.0),
            "alive": 0 if dead_at is not None else len(legs), "pay_series": [max(0.0, t) for _, t in pays],
            "loss_cycles": loss_cycles, "loss_sum": loss_sum}


@pytest.mark.parametrize("mode", ["tp", "monthly", "confiscate", "accumulate"])
def test_stash_none_bit_identical_to_old_machine(mode):
    rng = random.Random(4)
    for _ in range(N_CASES):
        legs = rand_legs(rng)
        kw = dict(capital=rng.choice([100.0, 400.0, 2000.0]), cushion=rng.choice([0.0, 50.0]),
                  every_days=rng.choice([0.5, 1.0, 3.0, 30.0]), stop_out_pct=rng.choice([50.0, 81.0]), mode=mode)
        t_new, t_old = [], []
        new = M.withdrawal_machine(legs, track=t_new, **kw)
        old = old_machine(legs, track=t_old, **kw)
        for k, v in old.items():
            assert new[k] == v, (k, new[k], v)
        assert t_new == t_old
        assert new["stash"] is None
        # an explicit stash_rule / alarm with stash=None must not change anything either
        again = M.withdrawal_machine(legs, stash_rule="keep", alarm=0.9, **kw)
        assert again["cash"] == new["cash"] and again["dead_at"] == new["dead_at"]


# ---------------------------------------------------------- 5. stash invariants
def run_stash(rng, rule, alarm=None):
    legs = rand_legs(rng)
    cap = rng.choice([100.0, 300.0, 1000.0])
    alarm = rng.choice([0.0, 0.3, 0.6]) if alarm is None else alarm
    tr, lg = [], []
    w = M.withdrawal_machine(legs, cap, mode="tp", stash=float("inf"), stash_rule=rule, alarm=alarm,
                             track=tr, stash_log=lg)
    return legs, cap, alarm, w, tr, lg


def test_stash_inf_return_rule_invariants():
    rng = random.Random(5)
    seen_pour = seen_return = 0
    for _ in range(N_CASES):
        legs, cap, alarm, w, tr, lg = run_stash(rng, "return")
        st = w["stash"]
        pours = [x for x in lg if x[0] == "pour"]
        rets = [x for x in lg if x[0] == "return"]
        seen_pour += bool(pours)
        seen_return += bool(rets)
        assert all(x[3] >= -EPS for x in lg)                                   # loan >= 0 always
        assert sum(x[2] for x in pours) >= sum(x[2] for x in rets) - EPS
        assert abs(st["loan_end"] - (st["poured"] - st["returned"])) < EPS * (1 + st["poured"])
        assert st["loan_end"] >= -EPS and st["loan_peak"] >= st["loan_end"] - EPS
        assert st["pours"] == len(pours)
        assert survived(w) and w["alive"] == len(legs)                         # inf stash: never dies
        # per-hour conservation: bal + cash == capital + closed profit + (poured - returned so far)
        net = 0.0
        li = 0
        for e, eq, bal, cash in tr:
            while li < len(lg) and lg[li][1] <= e:
                net += lg[li][2] if lg[li][0] == "pour" else -lg[li][2]
                li += 1
            assert abs(bal + cash - (cap + cum_profit_at(legs, e) + net)) < EPS * (1 + abs(cash) + abs(net)), e
    assert seen_pour > 20 and seen_return > 5, (seen_pour, seen_return)      # the generator does exercise it


def test_stash_inf_never_dies_with_line_above_stopout():
    rng = random.Random(6)
    for _ in range(N_CASES):
        legs = rand_legs(rng, depth=3000.0)
        so = rng.choice([50.0, 81.0])
        for rule in ("return", "keep"):
            w = M.withdrawal_machine(legs, rng.choice([50.0, 200.0]), mode="tp", stash=float("inf"),
                                     stash_rule=rule, alarm=rng.choice([0.0, 0.3]), stop_out_pct=so)
            assert survived(w) and w["worst_level"] >= (so if w["worst_level"] else 0.0) - 1e-9


def test_stash_alarm_zero_loan_bounded_by_unstashed_need():
    rng = random.Random(7)
    checked = 0
    for _ in range(N_CASES):
        leg = rand_leg(rng, zero_margin_p=0.0)
        cap = rng.choice([50.0, 200.0])
        need = L.piggy_capital(leg)
        w = M.withdrawal_machine({"X": leg}, cap, mode="tp", stash=float("inf"), alarm=0.0)
        peak = w["stash"]["loan_peak"]
        # tolerance: bisection resolution (max(0.5, 1e-5 x hi)) and the 1.0001 margin of the pour line
        tol = max(0.5, 1e-5 * need) + 1e-4 * 800.0 + 1e-6
        assert peak <= max(0.0, need - cap) + tol, (peak, need, cap)
        checked += 1
    assert checked == N_CASES


def test_stash_keep_rule_invariants():
    rng = random.Random(8)
    for _ in range(N_CASES):
        legs, cap, alarm, w, tr, lg = run_stash(rng, "keep")
        st = w["stash"]
        assert st["returned"] == 0.0 and all(x[0] == "pour" for x in lg)
        assert abs(st["deposit_end"] - (cap + st["poured"])) < EPS * (1 + st["poured"])
        assert st["loan_end"] == 0.0 and st["loan_peak"] == 0.0
        assert abs(sum(x[2] for x in lg) - st["poured"]) < EPS * (1 + st["poured"])
        for e, eq, bal, cash in tr:                                            # the pour stays on the account
            assert bal <= st["deposit_end"] + EPS


def test_stash_finite_accounting_and_rule_validation():
    rng = random.Random(9)
    for _ in range(N_CASES // 2):
        legs = rand_legs(rng)
        s0 = rng.choice([0.0, 50.0, 400.0, 3000.0])
        for rule in ("return", "keep"):
            st = M.withdrawal_machine(legs, 200.0, stash=s0, stash_rule=rule)["stash"]
            assert st["stash_left"] >= -EPS
            assert abs(st["stash_left"] - (s0 - st["poured"] + st["returned"])) < EPS * (1 + s0)
            assert st["poured"] <= s0 + st["returned"] + EPS
    with pytest.raises(ValueError):
        M.withdrawal_machine({}, 100.0, stash=1.0, stash_rule="lend")
    with pytest.raises(ValueError):
        M.withdrawal_machine({}, 100.0, mode="nope")


# ------------------------------------------------------------- 6. edge cases
def test_empty_inputs():
    w = M.withdrawal_machine({}, 1000.0)
    assert w["dead_at"] is None and w["cash"] == 0.0 and w["worst_level"] == 0.0
    leg = {"hours": [], "cycles": [(1000, 5.0)]}
    w = M.withdrawal_machine({"X": leg}, 1000.0, track=(tr := []))
    assert tr == [] and w["cash"] == 0.0 and w["dead_at"] is None and w["alive"] == 1
    assert L.piggy_capital({"hours": [], "cycles": []}) == 0.0
    w = M.withdrawal_machine({"X": {"hours": [], "cycles": []}}, 100.0, stash=10.0)
    assert w["stash"]["poured"] == 0.0 and w["stash"]["stash_left"] == 10.0


def test_zero_margin_hours_never_stop_out():
    hours = [(t * H, -1e9, 0.0) for t in range(5)]
    w = M.withdrawal_machine({"X": {"hours": hours, "cycles": []}}, 1.0)
    assert w["dead_at"] is None and w["worst_level"] == 0.0
    # a positive margin on the same equity does kill; margin 0 alone is what disables the test
    hours[3] = (3 * H, -1e9, 10.0)
    w = M.withdrawal_machine({"X": {"hours": hours, "cycles": []}}, 1.0)
    assert w["dead_at"] == 3 * H
    # and the stash does not pour on a zero-margin hour
    w = M.withdrawal_machine({"X": {"hours": [(0, -1e9, 0.0)], "cycles": []}}, 1.0, stash=100.0)
    assert w["stash"]["poured"] == 0.0


def test_single_hour():
    leg = {"hours": [(7200, -100.0, 100.0)], "cycles": [(7200, 30.0)]}
    tr = []
    w = M.withdrawal_machine({"X": leg}, 1000.0, track=tr)
    assert tr == [(7200, 900.0, 1000.0, 30.0)] and w["cash"] == 30.0 and w["worst_level"] == 900.0
    assert w["years"] > 0 and math.isfinite(w["cash_per_year"])              # a one-hour window must not divide by zero
    dead = M.withdrawal_machine({"X": {"hours": [(0, -960.0, 100.0)], "cycles": []}}, 1000.0)
    assert dead["dead_at"] == 0 and dead["alive"] == 0                        # equity 40, margin 100 -> level 40 < 50


def test_zero_profit_cycles_change_nothing():
    rng = random.Random(10)
    for _ in range(100):
        leg = rand_leg(rng)
        base = {"hours": leg["hours"], "cycles": [c for c in leg["cycles"] if c[1] != 0.0]}
        for stash in (None, 500.0):
            a = M.withdrawal_machine({"X": base}, 300.0, stash=stash)
            b = M.withdrawal_machine({"X": leg}, 300.0, stash=stash)
            assert a["dead_at"] == b["dead_at"]
            for k in ("cash", "worst_level"):                                 # equal up to float rounding of bal - keep
                assert math.isclose(a[k], b[k], rel_tol=1e-9, abs_tol=1e-9), k


def test_needed_capital_boundary():
    rng = random.Random(11)
    n = 0
    for _ in range(N_CASES):
        leg = rand_leg(rng, zero_margin_p=0.0, depth=rng.choice([300.0, 1500.0]))
        need = L.piggy_capital(leg)
        if not (1.0 < need < 5e4):
            continue
        n += 1
        assert survived(M.withdrawal_machine({"X": leg}, need, mode="tp"))
        assert not survived(M.withdrawal_machine({"X": leg}, need - 1.0, mode="tp"))
    assert n > 30


def test_joint_margin():
    rng = random.Random(12)
    for _ in range(200):
        mb, ms = rng.uniform(0, 500), rng.uniform(0, 500)
        assert M.joint_margin(mb, ms) == mb + ms
        assert M.joint_margin(mb, ms, None) == mb + ms
        assert math.isclose(M.joint_margin(mb, ms, 0.5), max(mb, ms) - 0.5 * min(mb, ms), abs_tol=1e-9)
        assert math.isclose(M.joint_margin(mb, ms, 1.0), max(mb, ms), abs_tol=1e-9)
        assert math.isclose(M.joint_margin(mb, ms, 0.0), max(mb, ms) - min(mb, ms), abs_tol=1e-9)
        assert M.joint_margin(mb, ms, 0.5) == M.joint_margin(ms, mb, 0.5)      # symmetric in the two sides
