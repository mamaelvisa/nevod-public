# -*- coding: utf-8 -*-
"""side_lot_sweep --report reads the EXACT catalog of its factor/deposit (05.09:
`--factor 1.5 --report` printed the x2 catalog - the newest glob hit)."""
import importlib.util
import os
import sys

import pytest

pytestmark = pytest.mark.guard
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def _mod():
    spec = importlib.util.spec_from_file_location("sls_t", os.path.join(ROOT, "scripts", "side_lot_sweep.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_report_prefers_the_exact_factor_catalog(tmp_path):
    m = _mod()
    for name in ("T4_SIDELOT_NZDCAD_x1.5_d100000", "T4_SIDELOT_NZDCAD_x2_d100000", "T4_SIDELOT_NZDCAD_x2_d100000_pabcdef12"):
        (tmp_path / "run_catalog" / name).mkdir(parents=True)
    got = m.report_catalog("NZDCAD", 1.5, 100000, root=str(tmp_path))
    assert got.endswith("T4_SIDELOT_NZDCAD_x1.5_d100000")


def test_report_falls_back_to_the_newest_catalog_without_factor(tmp_path):
    m = _mod()
    for name in ("T4_SIDELOT_NZDCAD_x1.5_d100000", "T4_SIDELOT_NZDCAD_x2_d100000"):
        (tmp_path / "run_catalog" / name).mkdir(parents=True)
    got = m.report_catalog("NZDCAD", None, None, root=str(tmp_path))
    assert got.endswith("T4_SIDELOT_NZDCAD_x2_d100000")


def test_unchanged_arm_is_skipped_and_named(capsys):
    m = _mod()
    base = {"lots_base_buy": 0.02, "lots_base_sell": 0.01, "x": 1}
    arms = m.arms_for(base, 1.5, "NZDCAD")
    assert set(arms) == {"control", "buy_x1.5"}
    assert arms["buy_x1.5"]["lots_base_buy"] == 0.03
    assert "sell_x1.5 пропущена" in capsys.readouterr().out


def test_factor_that_changes_nothing_is_refused():
    m = _mod()
    with pytest.raises(SystemExit):
        m.arms_for({"lots_base_buy": 0.01, "lots_base_sell": 0.01}, 1.5, "EURCAD")


def test_doubling_keeps_both_arms():
    m = _mod()
    arms = m.arms_for({"lots_base_buy": 0.01, "lots_base_sell": 0.01}, 2.0, "EURCAD")
    assert set(arms) == {"control", "buy_x2", "sell_x2"}
