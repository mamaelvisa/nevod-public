# -*- coding: utf-8 -*-
"""T40 geometry scaling: what gets scaled, what must never be, and the
driver hook staying invisible when the flag is off.
"""

import importlib.util
import os
import sys
from datetime import datetime

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def _load(name, fname):
    spec = importlib.util.spec_from_file_location(
        name, os.path.join(ROOT, "scripts", fname))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


gs = _load("geometry_scale_ut", "geometry_scale.py")

FX_BANDS = {"grid_step_base_pips": (8, 40), "take_proffit_base_pips": (8, 25),
            "grid_add_pips_base": (0, 25), "grid_level2_add_pips_base": (0, 12)}


# --- what is scaled --------------------------------------------------------

def test_only_pip_denominated_axes_are_listed():
    assert set(gs.PIP_AXES) == {"grid_step_base_pips", "take_proffit_base_pips",
                                "grid_add_pips_base", "grid_level2_add_pips_base"}
    # indices, counts and coefficients must never appear here: scaling them
    # would redesign the ladder, not normalize geometry
    for forbidden in ("mult_start_base", "grid_level2_start_base",
                      "multi_lots_level2_start_base", "mult_stop_base",
                      "multi_lots_factor_base", "max_lot_base", "lots_base",
                      "max_open_orders_base"):
        assert forbidden not in gs.PIP_AXES


def test_scale_one_reproduces_the_default_bands():
    b = gs.scaled_bounds("EURCAD", 1.0, base_bands=FX_BANDS)
    assert b["grid_step_base_pips_buy"] == {"lo": 8, "hi": 40}
    assert b["take_proffit_base_pips_sell"] == {"lo": 8, "hi": 25}


def test_both_sides_are_emitted():
    b = gs.scaled_bounds("EURCAD", 1.5, base_bands=FX_BANDS)
    assert len(b) == 8                       # 4 axes x 2 sides
    assert b["grid_step_base_pips_buy"] == b["grid_step_base_pips_sell"]


def test_bounds_are_rounded_not_truncated():
    # the sampler calls suggest_int, and int() truncates toward zero -
    # truncation would bias every scaled band downward on both ends
    b = gs.scaled_bounds("EURCAD", 0.79, base_bands=FX_BANDS)
    assert b["grid_step_base_pips_buy"] == {"lo": 6, "hi": 32}   # 6.32, 31.6


def test_a_band_never_collapses_to_a_constant():
    # grid_add_pips_base is (0, 25); a tiny scale would round both ends to 0
    b = gs.scaled_bounds("EURCAD", 0.01, base_bands=FX_BANDS)
    lo, hi = b["grid_add_pips_base_buy"]["lo"], b["grid_add_pips_base_buy"]["hi"]
    assert hi > lo, "a collapsed band is a pinned constant, i.e. an axis off"


def test_unknown_axis_in_base_bands_is_ignored():
    b = gs.scaled_bounds("EURCAD", 1.0,
                         base_bands={**FX_BANDS, "some_new_axis": (1, 2)})
    assert not any(k.startswith("some_new_axis") for k in b)


def test_gold_bands_scale_from_the_gold_band_table():
    from python_bridge.config import search_band
    xau = search_band("XAUUSD")
    assert xau["grid_step_base_pips"] == (60, 240)      # not the FX (8, 40)
    b = gs.scaled_bounds("XAUUSD", 2.0)
    assert b["grid_step_base_pips_buy"] == {"lo": 120, "hi": 480}


# --- the scale itself ------------------------------------------------------

def test_scale_is_clamped_and_says_so(monkeypatch):
    monkeypatch.setattr(gs, "h1_atr_pips",
                        lambda sym, a, b, period=14: 100.0 if a == "W" else 10.0)
    sc, detail = gs.scale_for("EURCAD", "W", "x", "B", "y")
    assert sc == gs.SCALE_MAX                 # raw 10.0 -> clamped
    assert "зажато" in detail


def test_scale_refuses_a_zero_base(monkeypatch):
    monkeypatch.setattr(gs, "h1_atr_pips", lambda sym, a, b, period=14: 0.0)
    with pytest.raises(ValueError):
        gs.scale_for("EURCAD", "W", "x", "B", "y")


def test_clamp_window_is_conservative():
    assert gs.SCALE_MIN >= 0.25 and gs.SCALE_MAX <= 4.0


# --- the driver hook -------------------------------------------------------

wf = _load("wf_for_geometry_test", "walk_forward.py")


class _Args:
    geometry_scale = True
    geometry_base_from = "2022-06-01"
    geometry_base_to = "2023-12-01"


def test_hook_merges_scaled_axes_over_operator_bounds(monkeypatch):
    # patch the REAL module the driver imports, not this file's copy: the
    # first version of this test patched the test-local copy, the hook
    # computed a genuine EURCAD scale (0.751) and the assert failed - which
    # was the hook proving it works on live data
    import geometry_scale as real_gs
    monkeypatch.setattr(real_gs, "h1_atr_pips", lambda *a, **k: 1.0)
    # operator bounds on a NON-pip axis must survive the merge
    operator = {"mult_stop_base_buy": {"lo": 5, "hi": 9}}
    merged, sc, _why = wf._scaled_pip_bounds(
        "EURCAD", datetime(2023, 6, 1), datetime(2024, 12, 1),
        _Args(), operator)
    assert merged is not None and sc == pytest.approx(1.0)
    assert merged["mult_stop_base_buy"] == {"lo": 5, "hi": 9}
    assert "grid_step_base_pips_buy" in merged


def test_hook_fails_loudly_instead_of_silently_unscaling(monkeypatch, capsys):
    """A missing H1 vintage must not turn arm B into arm A."""
    import geometry_scale as real_gs

    def boom(*a, **k):
        raise FileNotFoundError("no H1 vintage")

    monkeypatch.setattr(real_gs, "scale_for", boom)
    merged, sc, why = wf._scaled_pip_bounds(
        "NOSUCH", datetime(2023, 6, 1), datetime(2024, 12, 1), _Args(), None)
    assert merged is None and sc is None
    assert "geometry_scale НЕ ПРИМЕНЁН" in capsys.readouterr().out


def test_flag_absent_means_no_bounds_at_all(monkeypatch):
    """Default behaviour must stay byte-identical: no flag, no field_bounds."""
    class Off:
        geometry_scale = False
    sent = {}
    monkeypatch.setattr(wf.subprocess, "run",
                        lambda argv, **k: sent.update(argv=argv) or
                        type("R", (), {"stdout": "queued T1 (x)", "stderr": ""})())
    monkeypatch.setattr(wf, "_ceiling", lambda machine: 2)
    monkeypatch.setattr(wf, "_window_gb", lambda *a, **k: 4.0)

    args = Off()
    for attr, val in (("n_trials", 35), ("no_ladder", False), ("seed", 42),
                      ("deposit", 10000.0), ("objectives_by", "recf"),
                      ("no_kopilka", False)):
        setattr(args, attr, val)
    wf._enqueue_campaign("EURCAD", datetime(2022, 6, 1), datetime(2023, 12, 1),
                         "cat", args, None)
    payload = sent["argv"][sent["argv"].index("--args") + 1]
    assert "field_bounds" not in payload
    assert "geometry_scale" not in payload
