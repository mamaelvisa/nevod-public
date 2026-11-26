# -*- coding: utf-8 -*-
"""T-180 п.2: движок ОТКАЗЫВАЕТ в ордере нулевого объёма и считает отказы.

Предполётная (п.1, tests/test_t180_zero_lot.py) отвергает вырожденный конфиг
ещё до тиков - но она судит КОНФИГ, а нулевой объём рождается в АРИФМЕТИКЕ
уровня: max_lot это коэффициент базового лота, применяется он только при
lvl != 1, и произведение округляется на сетку объёма 0.01. Поэтому ворота
конфига и отказ движка - не дубль друг друга, а два разных рубежа:

  * колено 1 открывается нормальным лотом 0.01 и ворота его пропустили бы,
    даже если бы их не было;
  * колена 2..N берут min(мартингейл, max_lot x база) = 0.0028 -> 0.00, и
    ИМЕННО ЗДЕСЬ реальный MT5 отверг бы ордер по volume_min, а прежний движок
    молча клал фантом в корзину: слот max_open_orders занят, счётчик уровня
    сдвинут, сетка раздвинута, риска нет, пол занижен.

Каждая сцена ПАРНАЯ: вырожденный прогон против близнеца, отличающегося одним
числом. Без близнеца «ноль сделок» ничего не доказывает - он мог бы получиться
и от сломанной сцены.

Числа сцен взяты из замера T-180 буква в букву: кап 0.28 при базе 0.01 мёртв,
тот же кап при базе 0.02 (0.0056 -> 0.01) жив.
"""
import inspect

import pandas as pd
import pytest

from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import TickGridEngine

pytestmark = pytest.mark.guard

PIP = 0.0001
CONTRACT = 100_000.0
T0 = pd.Timestamp("2025-01-01 00:00:00")


def _engine(**overrides):
    base = dict(
        lots=0.01, grid_step=100, take_proffit=50, take_proffit_level1=0,
        multi_lots_level1=2, multi_lots_factor=2.0, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=5,
        gap_control="no_gap", max_spread=5,
        # синтетические скачки в сценах заведомо крупные - штатный
        # волатильностный фильтр обязан быть выключен, иначе он, а не
        # проверяемая ветка, решит исход (та же оговорка в test_tick_engine)
        vol_candle_max_size=0,
    )
    base.update(overrides)
    return TickGridEngine(
        EngineSettings(**base), pip_size=PIP, contract_size=CONTRACT, is_buy=True,
        delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
    )


def _ticks(rows):
    return pd.DataFrame(
        [(T0 + pd.Timedelta(seconds=i), bid, ask) for i, (bid, ask) in enumerate(rows)],
        columns=["time", "bid", "ask"],
    )


# Колено 1 по ask 1.1001, провал на 100 пипсов - обычная доливка (шаг 100),
# не гэп. Ровно тот путь, на котором фантомы и появлялись.
ADD_SCENE = _ticks([(1.0999, 1.1001), (1.0899, 1.0901), (1.0895, 1.0897)])

# Провал на 401 пункт - гэп: путь лестницы op_stop (сцена из
# test_gap_ladder_keeps_earlier_rung, там она сверена с живым логом).
GAP_SCENE = _ticks([(1.0999, 1.1001), (1.0598, 1.0600)])


# --- ПАРА, РАДИ КОТОРОЙ ВСЁ ЗАТЕВАЛОСЬ: рыночная доливка -------------------

def test_degenerate_cap_refuses_the_add_and_counts_it():
    """Кап 0.28 при базе 0.01: колено 2 = min(0.02, 0.0028) -> 0.00 лота.
    Корзина обязана остаться ОДНОКОЛЕННОЙ, а отказ - назваться."""
    eng = _engine(max_lot=0.28)
    cycles = eng.run(ADD_SCENE)

    assert eng.zero_volume_orders_refused > 0
    assert eng.gate_denials.get("add_zero_volume", 0) > 0
    assert len(eng.orders) == 1, [o.lot for o in eng.orders]
    assert eng.orders[0].lot == pytest.approx(0.01)
    # НИ ОДНОГО ордера нулевого объёма в корзине - это и есть формулировка
    # приёмки п.2; запись цикла ордеров не хранит, поэтому по ней судится
    # ЧИСЛО КОЛЕН: фантом двигал бы его, ничем не рискуя.
    assert all(o.lot > 0.0 for o in eng.orders)
    assert all(c.levels == 1 for c in cycles), [c.levels for c in cycles]


def test_uncapped_twin_adds_the_level_and_counts_nothing():
    """Тот же тик-в-тик прогон без капа: доливка проходит, счётчик пуст.
    Близнец доказывает, что сцена рабочая, а не немая."""
    eng = _engine(max_lot=0.0)
    eng.run(ADD_SCENE)

    assert eng.zero_volume_orders_refused == 0
    assert "add_zero_volume" not in eng.gate_denials
    assert len(eng.orders) == 2
    assert eng.orders[1].lot == pytest.approx(0.02)


def test_doubling_the_base_revives_the_ladder_in_the_engine_too():
    """Тот самый разрыв из замера, теперь на тиках: кап 0.28 не меняется,
    база 0.01 -> 0.02, и колено 2 оживает с 0.00 до 0.01 лота. Отказ следит
    за АРИФМЕТИКОЙ произведения, а не за тем, что кап меньше единицы."""
    dead = _engine(max_lot=0.28, lots=0.01)
    alive = _engine(max_lot=0.28, lots=0.02)
    dead.run(ADD_SCENE)
    alive.run(ADD_SCENE)

    assert dead.zero_volume_orders_refused > 0 and len(dead.orders) == 1
    assert alive.zero_volume_orders_refused == 0 and len(alive.orders) == 2
    assert alive.orders[1].lot == pytest.approx(0.01)


# --- ВТОРОЙ ПУТЬ: ступени лестницы op_stop ---------------------------------

def test_degenerate_cap_builds_no_pending_ladder():
    """Ступень - это НАСТОЯЩИЙ тикет у брокера, отвергаемый по volume_min при
    ВЫСТАВЛЕНИИ, а не при исполнении. Вырожденный кап не должен оставить в
    рынке ни одной ступени."""
    eng = _engine(max_lot=0.28, gap_control="op_stop", gap_max_order_stop=1)
    eng.run(GAP_SCENE)

    assert eng.zero_volume_orders_refused > 0
    assert eng.gate_denials.get("ladder_zero_volume", 0) > 0
    assert eng.pending_stops == []
    assert all(p.lot > 0.0 for p in eng.pending_stops)


def test_uncapped_twin_builds_the_ladder():
    """Близнец: без капа гэп кладёт ступень, счётчик пуст."""
    eng = _engine(max_lot=0.0, gap_control="op_stop", gap_max_order_stop=1)
    eng.run(GAP_SCENE)

    assert eng.zero_volume_orders_refused == 0
    assert "ladder_zero_volume" not in eng.gate_denials
    assert len(eng.pending_stops) == 1 and eng.pending_stops[0].lot > 0.0


# --- ТРЕТИЙ ПУТЬ: нулевое КОЛЕНО 1 -----------------------------------------

def test_zero_volume_first_order_opens_no_cycle():
    """Кап тут ни при чём: база 0.001 сама округляется в 0.00. Цикл не имеет
    права родиться - «маленький ордер» и «отсутствие ордера» это разные вещи,
    и вторая обязана быть громкой."""
    eng = _engine(lots=0.001)
    cycles = eng.run(ADD_SCENE)

    assert eng.zero_volume_orders_refused > 0
    assert eng.gate_denials.get("fo_zero_volume", 0) > 0
    assert cycles == [] and eng.orders == []


# --- ЧТО НЕЛЬЗЯ СЛОМАТЬ ЗАОДНО ---------------------------------------------

def test_normal_run_is_untouched_bit_for_bit():
    """Опорная сцена test_tick_engine (два цикла, второе колено 0.02): конфиг,
    который НЕ МОЖЕТ произвести нулевой объём, обязан пройти ровно как раньше -
    те же циклы, те же колена, счётчик ноль. Это и есть п.5 в миниатюре:
    новая ветка не касается ни одного прежде рабочего прогона."""
    eng = _engine(max_lot=0.0)
    cycles = eng.run(_ticks([(1.0999, 1.1001), (1.0899, 1.0901), (1.0990, 1.0992)]))

    assert eng.zero_volume_orders_refused == 0
    assert eng.gate_denials.get("add_zero_volume", 0) == 0
    assert len(cycles) == 2
    assert cycles[0].closed and cycles[0].levels == 2


def test_a_fresh_engine_starts_the_counter_at_zero():
    """Счётчик обязан существовать до первого тика: отчёт читает его через
    getattr с умолчанием, и молчаливое отсутствие поля выглядело бы как
    «отказов не было»."""
    assert _engine().zero_volume_orders_refused == 0


def test_the_counter_reaches_the_run_result():
    """Прибор, который никто не вызывает, равен отсутствию прибора (CLAUDE.md).
    Счётчик обязан доехать до payload воркера - иначе отказ виден только в
    отладчике, а карточка выглядит здоровой."""
    from python_bridge.loadtest import supervisor_worker

    src = inspect.getsource(supervisor_worker)
    assert '"zero_volume_orders_refused": zero_volume_orders_refused' in src
    assert 'getattr(e, "zero_volume_orders_refused", 0)' in src
