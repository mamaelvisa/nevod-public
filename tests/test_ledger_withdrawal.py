# -*- coding: utf-8 -*-
"""ВЫВОД ПРИБЫЛИ - ЭТО НЕ КОНФИСКАЦИЯ ВЫИГРЫШЕЙ (T-411, 22.09.2026).

ЗАМЕЧАНИЕ ОПЕРАТОРА, ДОСЛОВНО: "при выводе баланс должен оставаться одним и
тем же, стартовым". Существовавший режим `ledger.run_ledger` делает НЕ ЭТО:
выигрыш уходит со счёта целиком, убыток остаётся, и баланс к старту НЕ
ВОЗВРАЩАЕТСЯ НИКОГДА (engine/ledger.py:49). То есть баланс монотонно падает,
и после первых же убытков ворота свободной маржи глушат торг навсегда.

ЦЕНА ПОДМЕНЫ БЫЛА НЕ ТЕОРЕТИЧЕСКОЙ. На этой модели 21.09 был построен и
отчитан вывод "нога на своём полу делает 0.9-28% сделок и гибнет": одиннадцать
ног из одиннадцати. Модель оказалась не та, и вывод снят.

ЧТО ЗДЕСЬ СТЕРЕЖЁТСЯ, и первое утверждение важнее остальных:
  * СТАРЫЙ ПУТЬ НЕ СДВИНУЛСЯ. Без флагов кривая баланса обязана быть
    ПОБАЙТНО той же, что и раньше - это ядро, и оно не должно поехать;
  * ТРИ РЕЖИМА УПОРЯДОЧЕНЫ в каждый момент: конфискация <= вывод <=
    накопление. Нарушение порядка значит, что режимы перепутаны;
  * ОБЩЕЕ БОГАТСТВО СОХРАНЯЕТСЯ во всех трёх: баланс плюс выведенное равно
    депозиту плюс сумма прибылей. Это закон сохранения, и он ловит любую
    арифметическую описку в правиле вывода;
  * НЕИЗВЕСТНЫЙ РЕЖИМ ПАДАЕТ ГРОМКО, а не откатывается молча к накоплению:
    молчаливый откат - это ровно тот способ, которым подмена и прожила.
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from python_bridge.engine import ledger                      # noqa: E402
from python_bridge.engine import stop_out                    # noqa: E402

# T-411: стережёт ядро, которое считает деньги.
pytestmark = pytest.mark.guard

DEPOSIT = 1000.0


class Cyc(object):
    """Минимальный двойник GridCycleResult: только то, что читает ядро."""

    def __init__(self, t, profit, closed=True):
        self.close_time = t
        self.profit = float(profit)
        self.closed = closed


def seq(*profits):
    return [Cyc(i + 1, p) for i, p in enumerate(profits)]


# --------------------------------------------------------------------------
def test_withdrawal_keeps_working_capital_at_start():
    """+100, -40, +60 при старте 1000.

    Выигрыш забирается ДО старта, убыток отрабатывается обратно:
      +100 -> баланс 1100, забрали 100, баланс снова 1000;
      -40  -> баланс 960, забирать нечего;
      +60  -> баланс 1020, забрали 20, баланс снова 1000.
    Именно это оператор и называет выводом.
    """
    steps = ledger.run_withdrawal(seq(100, -40, 60), reference_deposit=DEPOSIT)
    assert [s.active_balance for s in steps] == [1000.0, 960.0, 1000.0]
    assert [s.withdrawn_profit for s in steps] == [100.0, 100.0, 120.0]


def test_confiscation_never_returns_to_start():
    """Старый режим для сравнения: баланс к старту не возвращается."""
    steps = ledger.run_ledger(seq(100, -40, 60), reference_deposit=DEPOSIT)
    assert [s.active_balance for s in steps] == [1000.0, 960.0, 960.0]
    assert [s.withdrawn_profit for s in steps] == [100.0, 100.0, 160.0]


def test_three_modes_are_ordered_at_every_step():
    """конфискация <= вывод <= накопление, в КАЖДЫЙ момент.

    Порядок не эстетика: он и есть определение режимов. Если он нарушен,
    значит какой-то из них считает чужое правило.
    """
    cycles = seq(50, -30, 80, -100, 20, 60, -10)
    conf = ledger.run_ledger(cycles, reference_deposit=DEPOSIT)
    wdr = ledger.run_withdrawal(cycles, reference_deposit=DEPOSIT)
    acc, bal = [], DEPOSIT
    for c in cycles:
        bal += c.profit
        acc.append(bal)
    for i, (a, b, c_) in enumerate(zip(conf, wdr, acc)):
        assert a.active_balance <= b.active_balance + 1e-9, i
        assert b.active_balance <= c_ + 1e-9, i


def test_total_wealth_is_conserved_in_both_ledgers():
    """Баланс плюс выведенное равно депозиту плюс сумма прибылей.

    Закон сохранения ловит любую описку в правиле: деньги не могут ни
    возникнуть, ни исчезнуть от способа их учёта.
    """
    cycles = seq(50, -30, 80, -100, 20, 60, -10)
    run = 0.0
    for i, c in enumerate(cycles):
        run += c.profit
        for steps in (ledger.run_ledger(cycles, reference_deposit=DEPOSIT),
                      ledger.run_withdrawal(cycles, reference_deposit=DEPOSIT)):
            s = steps[i]
            assert abs(s.total_wealth - (DEPOSIT + run)) < 1e-9, (i, s)


def test_withdrawal_never_exceeds_start_and_bottoms_at_worst_underwater():
    """Баланс при выводе не выше старта никогда, а дно - худшая просадка
    накопленной прибыли от её же бегущего максимума."""
    cycles = seq(10, -5, -20, 30, -40, 5)
    steps = ledger.run_withdrawal(cycles, reference_deposit=DEPOSIT)
    assert max(s.active_balance for s in steps) <= DEPOSIT + 1e-9
    run, peak, worst = 0.0, 0.0, 0.0
    for c in cycles:
        run += c.profit
        peak = max(peak, run)
        worst = min(worst, run - peak)
    assert abs(min(s.active_balance for s in steps) - (DEPOSIT + worst)) < 1e-9


def test_all_modes_agree_when_there_are_no_wins():
    """Без выигрышей выводить нечего - три режима обязаны совпасть."""
    cycles = seq(-10, -20, -5)
    conf = [s.active_balance for s in ledger.run_ledger(cycles, DEPOSIT)]
    wdr = [s.active_balance for s in ledger.run_withdrawal(cycles, DEPOSIT)]
    acc, bal = [], DEPOSIT
    for c in cycles:
        bal += c.profit
        acc.append(bal)
    assert conf == wdr == acc


def test_withdrawal_and_confiscation_agree_when_there_are_no_losses():
    """Без убытков оба режима держат баланс ровно на старте."""
    cycles = seq(10, 20, 5)
    for fn in (ledger.run_ledger, ledger.run_withdrawal):
        steps = fn(cycles, reference_deposit=DEPOSIT)
        assert all(abs(s.active_balance - DEPOSIT) < 1e-9 for s in steps)
        assert abs(steps[-1].withdrawn_profit - 35.0) < 1e-9


# ------------------------------------------------ ядро не должно поехать --
def test_default_balance_curve_is_untouched():
    """БЕЗ ФЛАГОВ кривая баланса ровно та же, что и до правки.

    Это главный тест файла. Всё остальное - новая возможность; эта строка
    стережёт то, на чём посчитан весь корпус.
    """
    cycles = seq(50, -30, 80)
    pts = stop_out._realized_balance_curve(DEPOSIT, cycles)
    assert [p[1] for p in pts] == [1000.0, 1050.0, 1020.0, 1100.0]
    assert pts[0][0] is None


def test_balance_curve_dispatches_three_modes():
    cycles = seq(100, -40, 60)
    plain = [p[1] for p in stop_out._realized_balance_curve(DEPOSIT, cycles)]
    conf = [p[1] for p in stop_out._realized_balance_curve(
        DEPOSIT, cycles, use_ledger_sweep=True)]
    wdr = [p[1] for p in stop_out._realized_balance_curve(
        DEPOSIT, cycles, use_ledger_sweep="withdraw")]
    assert plain == [1000.0, 1100.0, 1060.0, 1120.0]
    assert conf == [1000.0, 1000.0, 960.0, 960.0]
    assert wdr == [1000.0, 1000.0, 960.0, 1000.0]
    # старые булевы значения продолжают значить ровно то же
    assert [p[1] for p in stop_out._realized_balance_curve(
        DEPOSIT, cycles, use_ledger_sweep=False)] == plain
    assert [p[1] for p in stop_out._realized_balance_curve(
        DEPOSIT, cycles, use_ledger_sweep="none")] == plain
    assert [p[1] for p in stop_out._realized_balance_curve(
        DEPOSIT, cycles, use_ledger_sweep="sweep")] == conf


def test_unknown_mode_fails_loudly():
    """Неизвестный режим - ИСКЛЮЧЕНИЕ, а не молчаливое накопление.

    Молчаливый откат к умолчанию это ровно тот способ, которым подмена
    конфискации под вывод прожила незамеченной.
    """
    with pytest.raises(ValueError):
        stop_out._realized_balance_curve(DEPOSIT, seq(10),
                                         use_ledger_sweep="копилка")
    with pytest.raises(ValueError):
        stop_out._realized_balance_curve(DEPOSIT, seq(10), use_ledger_sweep=1.5)


def test_outcome_reports_banked_money_in_withdraw_mode():
    """При выводе на момент пробоя в сохранности то, что уже забрано."""
    cycles = seq(100, -40, 60)
    breach = stop_out.StopOutBreach(
        time=3, combined_equity_usd=1.0, combined_margin_usd=2.0,
        margin_level_percent=40.0)
    out = stop_out.stop_out_outcome(breach, DEPOSIT, cycles, [],
                                    use_ledger_sweep="withdraw")
    assert out.stopped_out is True
    assert abs(out.active_balance_at_breach - 1000.0) < 1e-9
    assert abs(out.withdrawn_profit_at_breach - 120.0) < 1e-9
