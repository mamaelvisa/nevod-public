# -*- coding: utf-8 -*-
"""champion_judge.judge_card reads the deposit and the run flags of a card the
OPTIMIZER wrote (test_runs[0].deposit / .worker_flags), not only the dispatcher
form (top-level worker_flags). 05.09: the first passport campaign produced 20
cards the judge refused as "депозит НЕ ЗАДАН" although every one carried
test_runs[0].deposit = 90000."""
import importlib.util
import os
import sys

import pytest

pytestmark = pytest.mark.guard
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _judge():
    spec = importlib.util.spec_from_file_location("cj_t", os.path.join(ROOT, "scripts", "champion_judge.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _card(**tr):
    cyc = [{"direction": d, "levels": 2, "open_time": "2023-0%d-01T00:00:00" % k,
            "close_time": "2023-0%d-05T00:00:00" % k, "lifetime_hours": 96.0, "profit": 10.0, "closed": True}
           for k, d in ((1, "buy"), (2, "sell"), (3, "buy"))]
    run = {"tested_at": "2026-09-05", "engine": "python", "period": ["2022-06-01", "2026-07-15"],
           "metrics": {"net_profit_liquidation": 100.0, "equity_max_drawdown": -50.0}, "cycles": cyc}
    run.update(tr)
    return {"config": {"lots_base_buy": 0.01, "lots_base_sell": 0.01}, "test_runs": [run]}


def test_deposit_is_read_from_the_optimizer_card():
    m = _judge()
    dep_ok = m.judge_card(_card(deposit=90000.0), "EURCAD", "lab-4y", "x")["criteria"]["finite_deposit"]
    dep_no = m.judge_card(_card(), "EURCAD", "lab-4y", "x")["criteria"]["finite_deposit"]
    assert dep_ok["ok"] and not dep_no["ok"], (dep_ok, dep_no)


def test_flags_inside_test_runs_count_as_run_flags():
    m = _judge()
    r = m.judge_card(_card(worker_flags=["--reference-deposit", "90000", "--enable-swap", "--enable-commission"]),
                     "EURCAD", "lab-4y", "x")
    assert r["criteria"]["finite_deposit"]["ok"]
    assert r["criteria"]["costs_on"]["ok"], r["criteria"]["costs_on"]


def test_stop_out_inside_the_test_run_fails_finite_deposit():
    """T-493 (29.09): the optimizer keeps the stop-out block INSIDE the test run, not in a card payload. The judge read only
    payload.stop_out and answered "стоп-аут нет" for 16 of 16 fold cards whose arm 0 was stopped out (T-491 row 22)."""
    m = _judge()
    so = {"combined_equity_usd": 310.58, "outcome": {"stopped_out": True, "withdrawn_profit_at_breach": 12743.1}}
    dead = m.judge_card(_card(deposit=10000.0, stop_out=so), "GBPJPY", "lab-4y", "x")["criteria"]["finite_deposit"]
    assert not dead["ok"] and dead["note"].endswith("да"), dead


def test_a_stop_out_dict_that_says_no_is_not_a_stop_out():
    """The 05.09 trap in the new place: the dict is truthy even when nothing happened."""
    m = _judge()
    alive = m.judge_card(_card(deposit=90000.0, stop_out={"outcome": {"stopped_out": False}}),
                         "EURCAD", "lab-4y", "x")["criteria"]["finite_deposit"]
    assert alive["ok"], alive


def test_dispatcher_payload_stop_out_is_still_read():
    m = _judge()
    card = _card(deposit=90000.0)
    card["payload"] = {"stop_out": {"outcome": {"stopped_out": True}}}
    assert not m.judge_card(card, "EURCAD", "lab-4y", "x")["criteria"]["finite_deposit"]["ok"]
