# -*- coding: utf-8 -*-
"""Two tests that kill the mutants which the cloud's property tests (tests/test_t268_money_machine_properties.py, 29.09)
let SURVIVE (mutation check of 29.09: 3 of 5 mutants killed): the stop-out boundary (level == stop-out is alive, `<` not
`<=`) and the loan return never dipping under the deposit line (`ret = min(loan, bal - keep)`)."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import t268_mutual_aid as M          # noqa: E402

H = 3600
T0 = 1_600_000_000 // H * H


def test_level_exactly_at_the_stop_out_is_alive():
    """equity 50 on margin 100 is a margin level of exactly 50.0: not below the 50% stop-out. A cent less is dead."""
    leg = {"hours": [(T0, -950.0, 100.0), (T0 + H, -950.0, 100.0)], "cycles": []}
    assert M.withdrawal_machine({"X": leg}, capital=1000.0, mode="tp", stop_out_pct=50.0)["alive"] > 0
    assert not M.withdrawal_machine({"X": leg}, capital=999.99, mode="tp", stop_out_pct=50.0)["alive"] > 0


def test_the_loan_return_never_dips_under_the_deposit_line():
    """A loan of 200 is poured at the alarm line; a realized loss of 150 then eats most of it; the next profit take (+100)
    may return only what stands ABOVE the deposit (150): the balance ends at the deposit 1000 with 50 of the loan still out.
    Returning the whole 200 would leave the balance at 950 - under the deposit."""
    leg = {"hours": [(T0, -900.0, 10.0), (T0 + H, -750.0, 10.0), (T0 + 2 * H, 0.0, 10.0), (T0 + 3 * H, 0.0, 10.0)],
           "cycles": [(T0 + H, -150.0), (T0 + 2 * H, 100.0)]}
    log, track = [], []
    w = M.withdrawal_machine({"X": leg}, capital=1000.0, mode="tp", stash=200.0, stash_rule="return", alarm=0.30,
                             stash_log=log, track=track)
    kinds = [(k, round(a, 6), round(l, 6)) for k, _e, a, l in log]
    assert kinds == [("pour", 200.0, 200.0), ("return", 150.0, 50.0)], kinds
    assert min(bal for _e, _eq, bal, _c in track[2:]) >= 1000.0 - 1e-9, track
    assert abs(w["stash"]["loan_end"] - 50.0) < 1e-9, w["stash"]
