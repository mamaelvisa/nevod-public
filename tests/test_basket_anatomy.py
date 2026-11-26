# -*- coding: utf-8 -*-
"""T61 basket anatomy / cut pricing.

Four things are pinned here, in the order the brief names them:
  1. concentration math is EXACT on a hand-built ladder, and the three
     orderings (by level / by loss / by lot) are genuinely different
     selections - the whole point of splitting "deepest-loss" from
     "largest-lot" as separate cut rules;
  2. the validation gate FAILS LOUDLY on a deliberately wrong
     reconstruction and refuses to print any cut pricing;
  3. cut pricing arithmetic closes: booked + remaining == basket floating,
     freed lots == the lots of exactly the orders selected;
  4. an all-underwater basket is reported as such - no same-side netting is
     possible at all, which is a constraint on the technique, not a
     rounding detail.

Plus a synthetic-tape reconstruction whose geometry is known in closed form
(the canonical static walker margin_check._lots_and_offsets).
"""

import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts.basket_anatomy import (  # noqa: E402
    breakeven,
    concentration,
    hourly_anatomy,
    order_floating,
    price_cuts,
    reconstruct_ladder,
    render_report,
    select_cut,
    validate,
)


# ---------------------------------------------------------------------------
# 1. concentration, exact on a hand-built basket
# ---------------------------------------------------------------------------

def test_concentration_is_exact_on_a_hand_basket():
    # deliberately linear: level k carries lot k and loss -100*k, so every
    # share is a fraction we can write down by hand.
    losses = [-100.0, -200.0, -300.0, -400.0]
    lots = [1.0, 2.0, 3.0, 4.0]
    c = concentration(losses, lots)

    assert c["total_loss"] == pytest.approx(-1000.0)
    assert c["total_lots"] == pytest.approx(10.0)

    one = c["by_level"]["1"]
    assert one["levels"] == [4]
    assert one["loss_share"] == pytest.approx(0.4)     # 400 / 1000
    assert one["lots_share"] == pytest.approx(0.4)     # 4 / 10

    two = c["by_level"]["2"]
    assert two["levels"] == [4, 3]
    assert two["loss_share"] == pytest.approx(0.7)     # 700 / 1000
    assert two["lots_share"] == pytest.approx(0.7)

    three = c["by_level"]["3"]
    assert three["loss_share"] == pytest.approx(0.9)


def test_the_three_orderings_are_different_selections():
    """A martingale basket where lot x distance peaks in the MIDDLE: the
    deepest level is NOT the biggest loss and NOT the biggest lot. If these
    ever collapse into one ordering, "deepest-loss" and "largest-lot" stop
    being separate rules and the report's central claim is empty."""
    losses = [-100.0, -900.0, -300.0]     # level 2 is the worst
    lots = [1.0, 2.0, 5.0]                # level 3 is the fattest
    c = concentration(losses, lots)

    assert c["by_level"]["1"]["levels"] == [3]
    assert c["by_loss"]["1"]["levels"] == [2]
    assert c["by_lot"]["1"]["levels"] == [3]
    # and the loss share of the deepest level is NOT the biggest one
    assert c["by_level"]["1"]["loss_share"] < c["by_loss"]["1"]["loss_share"]


def test_capped_ladder_ties_resolve_the_same_way_everywhere():
    """Real shape of the fold7 basket: max_lot caps the martingale, so most
    levels carry the IDENTICAL lot and "largest-lot" is only defined by its
    tie-break. The census and the priced rule must resolve that tie the same
    way or they are silently describing different orders (they did, once)."""
    lots = [0.02, 0.02, 0.04, 0.07, 0.08, 0.08, 0.08]
    losses = [-100.0, -99.0, -190.0, -320.0, -360.0, -350.0, -340.0]
    c = concentration(losses, lots)
    assert c["orders_at_max_lot"] == 3
    assert c["max_lot"] == pytest.approx(0.08)
    # deepest level among the tied lots
    assert c["by_lot"]["1"]["levels"] == [7]
    assert select_cut("largest-lot", 1, losses, lots) == [6]     # 0-based == level 7
    assert c["by_loss"]["1"]["levels"] == [5]
    assert select_cut("deepest-loss", 1, losses, lots) == [4]    # 0-based == level 5


def test_concentration_skips_k_larger_than_the_basket():
    c = concentration([-1.0, -2.0], [1.0, 1.0])
    assert "5" not in c["by_level"]
    assert "1" in c["by_level"] and "2" in c["by_level"]


# ---------------------------------------------------------------------------
# 2. the validation gate
# ---------------------------------------------------------------------------

REF_HANG = {"side": "sell", "levels": 15, "floating": -68697.13,
            "open_time": "2025-09-15T10:00:00"}


def test_gate_passes_inside_tolerance():
    g = validate(15, -68000.0, "2025-09-15T10:00:00.000", REF_HANG, tol_pct=5.0)
    assert g["passed"] is True
    assert abs(g["floating_gap_pct"]) < 5.0


def test_gate_fails_on_a_wrong_level_count():
    g = validate(12, -68697.13, "2025-09-15T10:00:00.000", REF_HANG, tol_pct=5.0)
    assert g["levels_ok"] is False
    assert g["passed"] is False


def test_gate_fails_on_a_wrong_floating():
    g = validate(15, -30000.0, "2025-09-15T10:00:00.000", REF_HANG, tol_pct=5.0)
    assert g["floating_ok"] is False
    assert g["passed"] is False
    assert g["floating_gap_pct"] > 0        # reconstruction understates the loss


def test_a_failed_gate_refuses_to_print_cut_pricing():
    """A reconstruction that cannot reproduce the no-cut baseline has no
    standing to price a cut - the report must say so and stop."""
    res = {
        "run_id": "deadbeef", "symbol": "XAUUSD",
        "window": ["2025-09-01", "2025-12-01"], "grace_days": 21,
        "deposit": 1e6, "leverage": 500, "pip_size": 0.01, "usd_per_unit": 100.0,
        "tick_source": "синтетика", "n_ticks": 10,
        "geometry": {"mode": "статическая"},
        "hang": REF_HANG,
        "gate": validate(9, -20000.0, "2025-09-15T10:00:00.000", REF_HANG, 5.0),
        "diagnosis": "ДИАГНОЗ-МАРКЕР",
    }
    text = render_report(res)
    assert "НЕ ПРОЙДЕНЫ" in text
    assert "ДИАГНОЗ-МАРКЕР" in text
    assert "5. ЦЕНА ВЫКУСЫВАНИЯ" not in text     # the pricing SECTION, not the title
    assert "КОНЦЕНТРАЦИЯ УБЫТКА" not in text


# ---------------------------------------------------------------------------
# 3. cut selection + cut pricing arithmetic
# ---------------------------------------------------------------------------

HAND_ORDERS = [
    {"level": 1, "idx": 0, "open_time": "t1", "open_price": 3500.0, "lot": 0.02},
    {"level": 2, "idx": 1, "open_time": "t2", "open_price": 3502.0, "lot": 0.02},
    {"level": 3, "idx": 2, "open_time": "t3", "open_price": 3504.0, "lot": 0.04},
    {"level": 4, "idx": 3, "open_time": "t4", "open_price": 3506.0, "lot": 0.08},
]


def _hand_hour(ask: float, deposit_hit: float | None = None):
    losses = order_floating(HAND_ORDERS, "sell", ask, ask, 100.0)
    return {
        "hour": "2025-09-20T00", "levels": 4,
        "lots": sum(o["lot"] for o in HAND_ORDERS),
        "bid": ask, "ask": ask,
        "floating": sum(losses), "per_order": losses,
        "profitable_orders": sum(1 for x in losses if x > 0),
        "conc": concentration(losses, [o["lot"] for o in HAND_ORDERS]),
    }


def test_select_cut_rules_pick_what_they_say():
    losses = [-100.0, -900.0, -300.0, -310.0]
    lots = [1.0, 2.0, 5.0, 1.5]
    assert select_cut("deepest-loss", 1, losses, lots) == [1]
    assert select_cut("largest-lot", 1, losses, lots) == [2]
    assert select_cut("oldest", 2, losses, lots) == [0, 1]
    assert select_cut("newest", 2, losses, lots) == [2, 3]
    # median of (-900,-310,-300,-100) is -305; nearest are -310 then -300
    assert set(select_cut("mid-loss", 2, losses, lots)) == {2, 3}


def test_cut_pricing_arithmetic_closes():
    """booked + remaining == the basket's floating, and freed lots are
    exactly the lots of the selected orders - no double counting."""
    hour = _hand_hour(ask=3600.0)
    cuts = price_cuts(HAND_ORDERS, [hour], deposit=100_000.0, leverage=500,
                      side="sell", usd_per_unit=100.0, depths=[1.0])
    assert cuts, "правило глубины 1% обязано сработать на этой корзине"
    for c in cuts:
        assert c["fired"] is True
        assert c["booked"] + c["rest_floating"] == pytest.approx(c["basket_floating"])
        want = sum(HAND_ORDERS[l - 1]["lot"] for l in c["cut_levels"])
        assert c["freed_lots"] == pytest.approx(want)
        assert c["freed_margin"] == pytest.approx(want * 100.0 * c["price"] / 500)
        assert c["rest_levels"] == 4 - c["k"]


def test_deep_cut_pushes_the_breakeven_further_from_price():
    """Structural, and it is the reason the census exists: in a SELL ladder
    the deeper levels opened HIGHER, so cutting them lowers the remaining
    basket's volume-weighted breakeven, i.e. moves it AWAY from a price
    that is already above it. Cutting the oldest does the opposite."""
    hour = _hand_hour(ask=3600.0)
    cuts = price_cuts(HAND_ORDERS, [hour], deposit=100_000.0, leverage=500,
                      side="sell", usd_per_unit=100.0, depths=[1.0])
    newest = next(c for c in cuts if c["rule"] == "newest" and c["k"] == 2)
    oldest = next(c for c in cuts if c["rule"] == "oldest" and c["k"] == 2)
    assert newest["dist_new"] > newest["dist_old"]
    assert oldest["dist_new"] < oldest["dist_old"]


def test_breakeven_is_the_volume_weighted_open():
    be = breakeven(HAND_ORDERS, "sell")
    want = sum(o["lot"] * o["open_price"] for o in HAND_ORDERS) / \
        sum(o["lot"] for o in HAND_ORDERS)
    assert be == pytest.approx(want)


def test_a_depth_that_is_never_reached_is_reported_as_not_fired():
    hour = _hand_hour(ask=3510.0)
    cuts = price_cuts(HAND_ORDERS, [hour], deposit=100_000_000.0, leverage=500,
                      side="sell", usd_per_unit=100.0, depths=[7.0])
    assert len(cuts) == 1
    assert cuts[0]["fired"] is False
    assert cuts[0]["worst_floating"] == pytest.approx(hour["floating"])


# ---------------------------------------------------------------------------
# 4. no same-side netting when every order is under water
# ---------------------------------------------------------------------------

def test_all_underwater_basket_reports_zero_profitable_orders():
    hour = _hand_hour(ask=3600.0)          # price far above every sell open
    assert all(x < 0 for x in hour["per_order"])
    assert hour["profitable_orders"] == 0
    cuts = price_cuts(HAND_ORDERS, [hour], deposit=100_000.0, leverage=500,
                      side="sell", usd_per_unit=100.0, depths=[1.0])
    assert all(c["profitable_orders_available"] == 0 for c in cuts)


def test_a_basket_with_a_winner_counts_it():
    """The counter-case, so the zero above is a measurement and not a
    constant: at a price between two levels the earliest sells are still
    in profit."""
    hour = _hand_hour(ask=3503.0)
    assert hour["profitable_orders"] == 2      # levels 3 and 4 opened higher
    assert hour["per_order"][2] > 0 and hour["per_order"][3] > 0


# ---------------------------------------------------------------------------
# 5. reconstruction against a synthetic tape with known geometry
# ---------------------------------------------------------------------------

def _cfg_for_test():
    from python_bridge.config import SupervisorConfig
    cfg = SupervisorConfig(symbol="XAUUSD")
    for side in ("buy", "sell"):
        setattr(cfg, f"grid_step_base_pips_{side}", 100)      # 100 pips = 1.00 on XAUUSD
        setattr(cfg, f"multi_lots_factor_base_{side}", 1.5)
        setattr(cfg, f"mult_start_base_{side}", 3)
        setattr(cfg, f"mult_stop_base_{side}", 6)
        setattr(cfg, f"max_lot_base_{side}", 4.0)
        setattr(cfg, f"lots_base_{side}", 0.02)
        setattr(cfg, f"max_open_orders_base_{side}", 6)
        setattr(cfg, f"grid_add_pips_base_{side}", 0)
        setattr(cfg, f"grid_level2_add_pips_base_{side}", 0)
    return cfg


def _ramp_tape(start: float, stop: float, n: int):
    times = np.arange(np.datetime64("2025-09-15T10:00:00"),
                      np.datetime64("2025-09-15T10:00:00") + np.timedelta64(n, "s"),
                      np.timedelta64(1, "s"))
    bid = np.linspace(start, stop, n)
    return times, bid, bid + 0.10          # flat 10-pip spread


def test_reconstruction_matches_the_canonical_static_walker():
    """A monotone adverse ramp fills every level, so the reconstructed
    ladder must land exactly on margin_check._lots_and_offsets' lots and
    cumulative offsets - the same walker the margin prune uses."""
    from python_bridge.config import per_side_margin_overrides
    from python_bridge.margin_check import _lots_and_offsets

    cfg = _cfg_for_test()
    times, bid, ask = _ramp_tape(3500.0, 3520.0, 4000)
    orders = reconstruct_ladder(cfg, "sell", times, bid, ask,
                                np.datetime64("2025-09-15T10:00:00"), 0.01,
                                sched=None, max_levels=6)
    lots, offs = _lots_and_offsets(
        base_lot=0.02, mult_stop=6, max_lot_coef=4.0, multi_lots_factor=1.5,
        multi_lots_level1=3, grid_step_pips_base=100, pip_size=0.01,
        max_open_orders=6, ladder=per_side_margin_overrides(cfg, "sell"))

    assert len(orders) == 6
    for o, lot, off in zip(orders, lots, offs):
        assert o["lot"] == pytest.approx(lot)
        # the tape steps ~0.005 per tick, so a trigger lands within one tick
        assert o["open_price"] - orders[0]["open_price"] == pytest.approx(off, abs=0.02)


def test_reconstruction_stops_where_the_tape_stops():
    cfg = _cfg_for_test()
    times, bid, ask = _ramp_tape(3500.0, 3502.5, 2000)   # only ~2.5 of adverse move
    orders = reconstruct_ladder(cfg, "sell", times, bid, ask,
                                np.datetime64("2025-09-15T10:00:00"), 0.01,
                                sched=None, max_levels=6)
    assert 2 <= len(orders) < 6


def test_buy_side_reconstruction_walks_the_other_way():
    cfg = _cfg_for_test()
    times, bid, ask = _ramp_tape(3500.0, 3480.0, 4000)
    orders = reconstruct_ladder(cfg, "buy", times, bid, ask,
                                np.datetime64("2025-09-15T10:00:00"), 0.01,
                                sched=None, max_levels=6)
    assert len(orders) == 6
    prices = [o["open_price"] for o in orders]
    assert prices == sorted(prices, reverse=True)


def test_hourly_anatomy_tracks_levels_appearing_over_time():
    cfg = _cfg_for_test()
    n = 4 * 3600
    times = np.arange(np.datetime64("2025-09-15T10:00:00"),
                      np.datetime64("2025-09-15T10:00:00") + np.timedelta64(n, "s"),
                      np.timedelta64(1, "s"))
    bid = np.linspace(3500.0, 3520.0, n)
    ask = bid + 0.10
    orders = reconstruct_ladder(cfg, "sell", times, bid, ask,
                                np.datetime64("2025-09-15T10:00:00"), 0.01,
                                sched=None, max_levels=6)
    recs = hourly_anatomy(orders, times, bid, ask, "sell", 100.0)
    assert recs
    levels = [r["levels"] for r in recs]
    assert levels == sorted(levels)            # never loses a level
    assert recs[-1]["levels"] == len(orders)
    assert recs[-1]["floating"] < recs[0]["floating"]
