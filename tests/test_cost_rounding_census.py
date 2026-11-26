# -*- coding: utf-8 -*-
"""T-108: КАЖДОЕ место, где считается стоимость, применяет флаг округления.

Дефект, из-за которого этот файл существует: `round_costs_to_cents` применялся
в одних местах и не применялся в других, и увидеть это было НЕГДЕ, пока флаг
был выключен по умолчанию - с выключенным флагом все пути дают одно и то же.
18.08 флаг стал умолчанием, и расхождение вылезло сразу двумя падениями.

Тесты ниже держат инвариант с двух сторон:

* ПОВЕДЕНЧЕСКИ - величина, которую отдаёт каждая поверхность, при включённом
  флаге кратна центу, при выключенном - нет (иначе тест бы «проходил» на
  величине, которая случайно оказалась круглой);
* ПЕРЕПИСЬЮ ИСХОДНИКА - множество функций, зовущих примитивы стоимости
  (`commission_usd`/`swap_usd`/`swap_usd_by_night`/`_swap_cost`), закреплено
  поимённо. Новое место счёта роняет тест, пока по нему не записано решение.
  Это ровно тот приём, которым T-111 закрыл класс невысланных входов: пока
  проверка живёт в чьей-то голове, она не работает.
"""

import inspect
import re

import pandas as pd
import pytest

from python_bridge.engine import tick_core
from python_bridge.engine.costs import CommissionSettings, SwapSettings
from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import TickGridEngine

PIP = 0.0001
CONTRACT = 100_000.0
T0 = pd.Timestamp("2025-01-01 00:00:00")

# Функции tick_core, которым РАЗРЕШЕНО звать примитивы стоимости. У каждой -
# почему она это делает и что с флагом.
_COST_CALLERS = {
    # ПРИМИТИВ: сам не округляет НИКОГДА, округляют вызывающие - иначе
    # округление наложилось бы дважды (по ночи и по сумме).
    "_swap_cost",
    # УРОВЕНЬ БЕЗУБЫТКА: комиссия входа округляется поножно прямо здесь
    # (T-091 - именно она стоила пункта тейка на золоте).
    "_basket_entries",
    # НАКОПЛЕННЫЕ ИЗДЕРЖКИ открытых ног, их видит маржинальный гард -
    # округляются с 19.08 (T-108, суть этой задачи).
    "_accrued_open_costs",
    # РАЗДЕЛЬНАЯ ТЕЛЕМЕТРИЯ реализованных издержек (T-108, 18.08).
    "_accumulate_cost_split",
    # СВОП В ЛИНИИ БЕЗУБЫТКА (T-415, 23.09). Округляется поночно, тем же
    # round_costs_to_cents и тем же способом, что и свопная половина
    # _accrued_open_costs - иначе два места, считающие ОДИН И ТОТ ЖЕ своп
    # одной и той же корзины, разошлись бы на копейки, и линия тейка
    # перестала бы сходиться с маржинальным гардом. Комиссию этот близнец
    # НЕ берёт нарочно: она уже в линии через _basket_entries.
    "_accrued_open_swap",
    # Пять мест, считающих РЕАЛИЗОВАННЫЕ деньги через order_cost_usd -
    # округление живёт внутри него и включается параметром round_to_cents,
    # который все пятеро передают (проверяется отдельным тестом ниже).
    # Три последних найдены ЭТОЙ переписью 19.08: без неё они бы остались
    # неучтёнными, и это ровно то, ради чего перепись писалась.
    "_close_all", "_force_close_order",
    "_open_cycle_snapshot", "_process_fuse_closes", "bite_worst_order",
    # ДЕНЕЖНЫЙ ТРИГГЕР ЗАКРЫТИЯ КОРЗИНЫ (T-151): округлять СВОЙ промежуточный
    # аффинный решатель ему НЕЛЬЗЯ по построению. Функция восстанавливает
    # ЦЕНУ из чистых денег, а поцентовое округление комиссии выхода уже
    # смоделировано внутри: аффинная оценка, затем уточняющая итерация против
    # точного ОКРУГЛЁННОГО net (прецедент T-091 - центы двигают безубыток на
    # полпункта золота). Округлить решатель значит наложить округление
    # дважды - ровно тот двойной счёт, от которого _swap_cost объявлен
    # примитивом. Найдено ревью 31.08 (вердикт, п.3.2); сверено с док-строкой
    # tick_core._money_close_trigger.
    "_money_close_trigger",
    # EVERY DEAL AT ITS OWN RATE (T-465, 27.09): the fast conversion prices
    # each realized leg at its own deal's contract. It rounds EXACTLY like
    # order_cost_usd - swap whole per leg, commission per deal - but AFTER the
    # conversion to dollars: the broker rounds the deal's USD commission, not
    # the static one's cents. order_cost_usd is deliberately not called there:
    # it feeds NEVOD_COST_STATS, and a second valuation of the same leg would
    # double the statistics. Both sides of the flag: the test below.
    "_deal_rate_value",
}

_PRIMITIVES = re.compile(
    r"\b(commission_usd|swap_usd|swap_usd_by_night|order_cost_usd"
    r"|self\._swap_cost)\s*\(")


def _engine(rnd, **overrides):
    base = dict(
        lots=0.01, grid_step=100, take_proffit=50, take_proffit_level1=0,
        multi_lots_level1=2, multi_lots_factor=1.4, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=10, vol_candle_max_size=0,
        max_spread=5, round_costs_to_cents=rnd,
    )
    base.update(overrides)
    return TickGridEngine(
        EngineSettings(**base), pip_size=PIP, contract_size=CONTRACT,
        is_buy=True, delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
        commission_settings=CommissionSettings(percent_of_notional=0.001),
        swap_settings=SwapSettings(long_points_per_day=-10.0, short_points_per_day=2.85),
    )


def _ticks(rows):
    return pd.DataFrame(
        [(T0 + pd.Timedelta(seconds=i), bid, ask) for i, (bid, ask) in enumerate(rows)],
        columns=["time", "bid", "ask"],
    )


def _is_whole_cents(x):
    # bool() ОБЯЗАТЕЛЕН: величины приходят numpy-float, и сравнение отдаёт
    # numpy.bool_, у которого `is True` ложно. Поймано этим же тестом.
    return bool(abs(round(float(x), 2) - float(x)) < 1e-9)


def test_source_census_of_cost_call_sites():
    """Перепись: множество функций tick_core, зовущих примитивы стоимости,
    закреплено. Новое место счёта роняет тест до тех пор, пока по нему не
    принято решение и оно не вписано в _COST_CALLERS с причиной."""
    callers = set()
    for name, fn in vars(TickGridEngine).items():
        if not callable(fn) or not hasattr(fn, "__code__"):
            continue
        try:
            src = inspect.getsource(fn)
        except (OSError, TypeError):
            continue
        if _PRIMITIVES.search(src):
            callers.add(name)
    assert callers == _COST_CALLERS, (
        f"изменился список мест счёта стоимости.\n"
        f"  появились: {sorted(callers - _COST_CALLERS)}\n"
        f"  исчезли:   {sorted(_COST_CALLERS - callers)}\n"
        f"Каждое новое место обязано применять round_costs_to_cents или "
        f"нести записанную причину, почему не должно (T-108).")


def test_census_can_fail():
    """Прибор обязан уметь провалиться: перепись со сломанным ожиданием
    должна расходиться, а не совпасть по случайности."""
    assert _COST_CALLERS - {"_accrued_open_costs"} != _COST_CALLERS


@pytest.mark.parametrize("rnd", [False, True])
def test_accrued_open_costs_follows_the_flag(rnd):
    """T-108, суть задачи: накопленные издержки открытых ног - это то, что
    тестер УЖЕ списал со счёта, а он списывает целыми центами. Значит при
    включённом флаге величина обязана быть кратна центу, при выключенном -
    нет (проверяется обеими сторонами, иначе тест не различает режимы)."""
    # шаги по 105 пипсов: больше шага сетки (100) и меньше шага + GapMinPips,
    # то есть ОБЫЧНЫЕ доливки, а не гэп-лестница
    eng = _engine(rnd)
    eng.run(_ticks([(1.0999, 1.1001), (1.0894, 1.0896),
                    (1.0789, 1.0791), (1.0684, 1.0686)]))
    assert len(eng.orders) == 4, "сцена не набрала ног - тест ничего не мерит"
    accrued = eng._accrued_open_costs(eng._rt_times[-1])
    # величина - СУММА ПОНОЖНО округлённых, а не округление суммы:
    # -0.011001 -0.010896 -0.021582 -0.032058 = -0.075537 в сыром виде
    # против -0.01 -0.01 -0.02 -0.03 = -0.07 в центовом
    assert accrued == pytest.approx(-0.07 if rnd else -0.075537, abs=1e-9)
    assert _is_whole_cents(accrued) is rnd


@pytest.mark.parametrize("rnd", [False, True])
def test_basket_entry_commission_follows_the_flag(rnd):
    """Тот же инвариант у комиссии входа, которая формирует уровень
    безубытка (T-091 - именно она стоила пункта тейка на золоте)."""
    eng = _engine(rnd)
    eng.run(_ticks([(1.0999, 1.1001), (1.0894, 1.0896), (1.0789, 1.0791)]))
    entries = [e for e in eng._basket_entries() if not e.is_stop]
    assert len(entries) == 3
    for e in entries:
        assert _is_whole_cents(e.cost) is rnd


@pytest.mark.parametrize("rnd", [False, True])
def test_deal_rate_costs_follow_the_flag(rnd):
    """T-465: a leg priced at its own deals' rates. With a flat price the whole
    value is costs (three nights of swap, two commissions): whole cents with
    the flag on, not with it off - both sides, or the test cannot tell."""
    from python_bridge.engine.orders import Order
    eng = _engine(rnd)
    # a contract that drifts with time, so entry and exit deals differ
    eng._deal_rate_at = lambda when: 70_000.0 + (pd.Timestamp(when) - T0).total_seconds() / 3600.0
    eng._swap_rate_at = eng._deal_rate_at
    o = Order(lvl=1, open_price=1.1003, lot=0.37, open_time=pd.Timestamp("2025-01-06 10:00"),
              open_contract_size=CONTRACT)
    value = eng._deal_rate_value(pd.Timestamp("2025-01-09 10:00"), 1.1003, (o,))
    assert value < 0.0
    assert _is_whole_cents(value) is rnd


def test_every_order_cost_usd_call_passes_the_flag():
    """order_cost_usd умеет округлять, но ТОЛЬКО если ему передали
    round_to_cents. Место, зовущее его без флага, молча считало бы в сырых
    величинах - в точности форма дефекта T-108.

    Разбирается AST, а не текст: регулярка по исходнику ловит УПОМИНАНИЯ
    имени в комментариях и строках документации (поймано на себе - первая
    редакция этого теста «нашла» вызов в комментарии на строке 769)."""
    import ast

    tree = ast.parse(inspect.getsource(tick_core))
    calls = [n for n in ast.walk(tree)
             if isinstance(n, ast.Call)
             and getattr(n.func, "id", getattr(n.func, "attr", None)) == "order_cost_usd"]
    assert calls, "вызовы order_cost_usd исчезли - перепись потеряла смысл"
    for call in calls:
        names = {kw.arg for kw in call.keywords}
        assert "round_to_cents" in names, (
            f"tick_core.py:{call.lineno}: order_cost_usd вызван без "
            f"round_to_cents (T-108)")
