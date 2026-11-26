# -*- coding: utf-8 -*-
"""T-607: the BOOK view of scripts/t508_floor_levers.measure runs the piggy machine at the BOOK's own stop-out (Robo 50, Alfa 81).

The defect (found by the independent reader of T-604, 18.10.2026): measure() ran the machine inside `with t485_reserve.broker(BOOK)`, which sets a module global that
t354_short_ladder.piggy_capital's own default machine never reads, so every Alfa-book view built through t508 silently used the lab's 50 (GBPCHF Alfa 22 021 against 24 552; the joint
control of 21 legs 64 970 against 77 044). Every test below is RED on the code of 18.10 (the alfa floor equals the lab floor) and green once the level is handed to the machine explicitly.
The book terms are injected into the module cache: no baseline file is read."""
import ast
import glob
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

pytestmark = pytest.mark.guard

H = 3600
T0 = 1_330_905_600                     # 2012-03-05 00:00 UTC


def leg_with_dip(margin=1000.0, dip=-400.0, hours=40):
    """A flat leg with a floating of `dip` at hours 8-10 under a constant `margin`, and a profit take of 300 at hour 3 (the piggy bank withdraws it at once). By hand: the machine dies at
    the dip when 100 x (capital + dip) / margin < stop-out, so the floor is -dip + margin x stop-out / 100."""
    return {"hours": [(T0 + i * H, dip if 8 <= i <= 10 else 0.0, margin) for i in range(hours)], "cycles": [(T0 + 3 * H, 300.0)]}


@pytest.fixture
def F(monkeypatch):
    import t508_floor_levers as mod
    monkeypatch.setattr(mod, "_TERMS", {"alfa": {"stop_out": 81.0, "x_over_c": 1.0}, "robo": {"stop_out": 50.0, "x_over_c": 0.5}})
    monkeypatch.setattr(mod, "BOOK", None)
    return mod


def test_the_alfa_view_floor_is_made_at_81_not_at_the_labs_50(F, monkeypatch):
    leg = leg_with_dip()
    lab = F.measure(leg)["floor"]
    monkeypatch.setattr(F, "BOOK", "alfa")
    alfa = F.measure(leg)["floor"]
    assert 900.0 <= lab <= 901.0, lab                         # 400 + 1000 x 0.50
    assert 1210.0 <= alfa <= 1211.0, "the alfa floor %r is not the floor at stop-out 81 (1210); the lab's 50 gives %r" % (alfa, lab)


def test_the_robo_view_is_the_lab_floor_and_the_defaults_keep_their_numbers(F, monkeypatch):
    import t354_short_ladder as S
    leg = leg_with_dip()
    monkeypatch.setattr(F, "BOOK", "robo")
    assert F.measure(leg)["floor"] == S.piggy_capital(leg)    # Robo's stop-out is the machine's default: the repair moves nothing there
    monkeypatch.setattr(F, "BOOK", None)
    assert F.measure(leg)["floor"] == S.piggy_capital(leg)


def test_measure_agrees_with_the_explicit_level_of_t604_floor_at(F, monkeypatch):
    """The model of the repair is scripts/t604_joint_arms.floor_at (the level passed to the machine); two implementations of the same floor must agree to the bit."""
    import t604_joint_arms as J
    leg = leg_with_dip(margin=2500.0, dip=-900.0)
    for book, so in (("alfa", 81.0), ("robo", 50.0)):
        monkeypatch.setattr(F, "BOOK", book)
        assert F.measure(leg)["floor"] == J.floor_at(leg, so), book


def leg_loss_then_profit():
    """A loss cycle then a profit cycle (the reader of T-607, 19.10: a machine leg without the cycles, or with their profits doubled, survived the first guard). Margin 1000; a loss of -500 at hour 4 stays on the account;
    a profit of +200 at hour 8 is below the deposit, so nothing leaves; a floating of -300 at hours 20-22. The machine dies at the dip when 100 x (capital - 300 - 300) / 1000 < stop-out: the floor is 600 + 10 x stop-out
    (the loss hour itself needs only 500 + 10 x stop-out). Without the cycles it would be 300 + 10 x stop-out, without the profit 800 + ..., without the loss 300 + ..., with every cycle doubled 1810 at 81 (only the profit one 1310)."""
    return {"hours": [(T0 + i * H, -300.0 if 20 <= i <= 22 else 0.0, 1000.0) for i in range(48)], "cycles": [(T0 + 4 * H, -500.0), (T0 + 8 * H, 200.0)]}


@pytest.mark.parametrize("book,level,floor", [("alfa", 81.0, 1410.0), ("alfa", 81.5, 1415.0), ("robo", 65.0, 1250.0), ("alfa", 0.0, 600.0)])
def test_the_cycles_and_the_exact_level_reach_the_machine(F, monkeypatch, book, level, floor):
    """The leg handed to the machine keeps its cycles with their profits; the level is the book's whatever the book (robo moved to 65) and is not truncated (81.5)."""
    import t604_joint_arms as J
    leg = leg_loss_then_profit()
    monkeypatch.setitem(F._TERMS, book, {"stop_out": level, "x_over_c": 1.0})
    monkeypatch.setattr(F, "BOOK", book)
    got = F.measure(leg)["floor"]
    assert floor <= got <= floor + 1.0, "floor %r, by hand %r" % (got, floor)
    assert got == J.floor_at(leg, level)


def test_the_lab_view_of_the_cycle_leg_is_the_default_machine(F):
    import t354_short_ladder as S
    leg = leg_loss_then_profit()
    got = F.measure(leg)["floor"]
    assert 1100.0 <= got <= 1101.0 and got == S.piggy_capital(leg)


def test_a_stop_out_of_zero_is_a_level_not_unset(F, monkeypatch):
    monkeypatch.setitem(F._TERMS, "alfa", {"stop_out": 0.0, "x_over_c": 1.0})
    monkeypatch.setattr(F, "BOOK", "alfa")
    assert 400.0 <= F.measure(leg_with_dip())["floor"] <= 401.0      # a broker without a stop-out dies only at a negative equity


def test_the_joint_leg_of_a_portfolio_row_is_floored_at_the_book_level(F, monkeypatch):
    """portfolio_report reads _row_of -> measure on the joint leg of several pairs: the Alfa portfolio floor (docs/reports/T508_portfolio_duka_alfa.txt) is made there."""
    import t604_joint_arms as J
    a, b = leg_with_dip(margin=700.0, dip=-300.0), leg_with_dip(margin=900.0, dip=-500.0)
    joint = F._joint_leg([a, b])
    monkeypatch.setattr(F, "BOOK", "alfa")
    row = F._row_of(joint, 1.0)
    assert row["floor"] == J.floor_at(joint, 81.0)
    monkeypatch.setattr(F, "BOOK", None)
    assert F._row_of(joint, 1.0)["floor"] < row["floor"]


def test_no_script_wraps_a_default_piggy_machine_in_a_module_level_stop_out():
    """The class of the defect, by the syntax tree: a `with ...broker(...)` / `with ...stop_out_level(...)` block that calls piggy_capital / half_row / piggy_table WITHOUT a machine. The module
    global is read only by t485_reserve._machine, so inside such a block the default machine runs at the lab's 50 whatever the block says."""
    bad = []
    for path in sorted(glob.glob(os.path.join(ROOT, "scripts", "*.py"))):
        with open(path, encoding="utf-8") as f:
            src = f.read()
        if "broker(" not in src and "stop_out_level(" not in src:
            continue
        for node in ast.walk(ast.parse(src)):
            if not isinstance(node, ast.With):
                continue
            ctx = [it.context_expr for it in node.items if isinstance(it.context_expr, ast.Call)]
            names = {(c.func.attr if isinstance(c.func, ast.Attribute) else getattr(c.func, "id", "")) for c in ctx}
            if not names & {"broker", "stop_out_level"}:
                continue
            for call in (n for stmt in node.body for n in ast.walk(stmt) if isinstance(n, ast.Call)):
                fn = call.func.attr if isinstance(call.func, ast.Attribute) else getattr(call.func, "id", "")
                if fn in ("piggy_capital", "half_row", "piggy_table"):
                    explicit = any(k.arg == "machine" for k in call.keywords) or len(call.args) >= {"piggy_capital": 2, "half_row": 4, "piggy_table": 3}[fn]
                    if not explicit:
                        bad.append("%s:%d %s() inside a stop-out block without a machine" % (os.path.relpath(path, ROOT), call.lineno, fn))
    assert not bad, "\n".join(bad)
