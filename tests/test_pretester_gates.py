# -*- coding: utf-8 -*-
"""The unified pre-tester gate pipeline: one ordered chain (import ->
validate -> mt5-compat -> deposit -> viability) with an explicit reason log,
short-circuiting on the first fatal rejection."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.config import SupervisorConfig  # noqa: E402
from python_bridge.pretester_gates import screen_config, screen_set_file  # noqa: E402

PRICE = 1.10
PIP = 0.0001


def test_valid_config_accepted():
    r = screen_config(SupervisorConfig(symbol="EURUSD"),
                      deposit=100_000, price=PRICE, pip_size=PIP)
    assert r.accepted and r.rejected_by is None
    gates = {g.gate: g for g in r.results}
    assert gates["validate"].passed
    assert gates["deposit"].ran and gates["deposit"].passed
    assert gates["viability"].ran is False  # #17 pass-through slot


def test_validate_rejects_and_short_circuits():
    # close_all_orders_daily_minute must be in [0, 57] (config.validate)
    r = screen_config(SupervisorConfig(symbol="EURUSD", close_all_orders_daily_minute=59),
                      deposit=100_000, price=PRICE, pip_size=PIP)
    assert not r.accepted and r.rejected_by == "validate"
    # short-circuit: the deposit gate never ran
    assert not any(g.gate == "deposit" for g in r.results)


def test_deposit_floor_rejects_underfunded():
    r = screen_config(SupervisorConfig(symbol="EURUSD"),
                      deposit=1.0, price=PRICE, pip_size=PIP)
    assert not r.accepted and r.rejected_by == "deposit"
    assert "insufficient" in r.results[-1].reasons[0]


def test_deposit_gate_skipped_without_price():
    r = screen_config(SupervisorConfig(symbol="EURUSD"), deposit=100_000)
    assert r.accepted  # no price -> deposit gate skipped, not failed
    dep = next(g for g in r.results if g.gate == "deposit")
    assert dep.ran is False


def test_mt5_compat_opt_in_rejects_adx_gated():
    # use_adx_gate defaults True -> Nevod-only, incompatible with a real .set
    r = screen_config(SupervisorConfig(symbol="EURUSD", use_adx_gate=True),
                      deposit=100_000, price=PRICE, pip_size=PIP,
                      require_mt5_compatible=True)
    assert not r.accepted and r.rejected_by == "mt5-compat"
    # and OFF by default: same config clears when compat isn't required
    r2 = screen_config(SupervisorConfig(symbol="EURUSD", use_adx_gate=True),
                       deposit=100_000, price=PRICE, pip_size=PIP)
    assert r2.accepted


def test_set_file_full_pipeline(tmp_path):
    p = tmp_path / "mini.set"
    p.write_text("\n".join([
        "S_Grid1=20", "B_Grid1=20", "S_TakeProffit=30", "B_TakeProffit=30",
        "S_Multi_Lots_Factor=1.5", "B_Multi_Lots_Factor=1.5",
        # MaxOpenOrders must be >= the default MultLevel2 (11) for the EA's
        # OnInit consistency rule (MultLevel2 <= MaxOpenOrders) - a lower
        # value here is exactly what the validate gate correctly rejects.
        "S_MaxOpenOrders=15", "B_MaxOpenOrders=15",
    ]), encoding="utf-8")
    r = screen_set_file(str(p), "EURUSD", deposit=100_000, price=PRICE,
                        pip_size=PIP, strict_convert=False)
    # import gate present and first in the chain
    assert r.results[0].gate == "import" and r.results[0].passed
    assert r.accepted, r.summary()


def test_set_file_import_gate_rejects_garbage(tmp_path):
    p = tmp_path / "garbage.set"
    p.write_text("this is not a setka set at all\nfoo=bar\n", encoding="utf-8")
    r = screen_set_file(str(p), "EURUSD", strict_convert=True)
    assert not r.accepted and r.rejected_by == "import"
