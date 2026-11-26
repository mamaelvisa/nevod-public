# -*- coding: utf-8 -*-
"""T-351: ЧАСТИЧНЫЙ ВЫХОД ИЗ КОРЗИНЫ - заслонки, без которых рычаг нельзя
отдавать в кампанию.

Каждый тест здесь стережёт ПРИБОР, а не арифметику, поэтому весь файл несёт
маркер guard: без него у теста нет вызывающего, а инструмент без вызывающего
в этом проекте равен отсутствующему.

Что именно стережётся:

  * КОРТЕЖ СОСТОЯНИЯ. Все поля рычага перечислены в движке ОДИН раз, и
    перенос корзин ходит по этому кортежу. Тест утверждает равенство
    кортежа множеству фактических атрибутов свежего движка - шестое поле
    нельзя завести, не научив о нём перенос.
  * ПЕРЕНОС ВЕЗЁТ РЫЧАГ. Непрерывный прогон против разрезанного пополам:
    числа обязаны совпасть. КОНТРОЛЬ: снимок без нового ключа обязан
    РАЗОЙТИСЬ - иначе тест доказывает лишь то, что лента не нагружает ветку.
  * СБРОС В РОЖДЕНИИ, А НЕ В _close_all. Корзина умеет кончаться мимо
    _close_all (стоп-аут, откус последнего ордера, конец ленты - все идут
    через _close_remnant_cycle), и рычаг, гасимый только там, остался бы
    взведённым на все последующие корзины стороны.
  * ГЕЙТ ТОРГОВОГО ПЕРЕРЫВА ИСПОЛНЯЕТСЯ. Счётчик отказов по своему ключу
    обязан быть НЕ НОЛЬ на ленте с закрытой сессией: предикат - это
    СОСТОЯНИЕ, а не пересечение цены, поэтому корзина, стоящая на потолке
    лестницы через выходные, без гейта слилась бы по цене, которой у
    площадки не было.
  * БЫСТРЫЕ ДВИЖКИ ВИДЯТ РЫЧАГ. Медленный, векторный и оба чередующихся
    драйвера на одной ленте дают одни и те же циклы.
  * ВЫКЛЮЧЕННЫЙ РЫЧАГ ИНЕРТЕН.
"""
import numpy as np
import pandas as pd
import pytest

from python_bridge.engine.basket_state import apply_side_state, export_side_state
from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import (
    GateTimers, PARTIAL_EXIT_STATE_FIELDS, TickGridEngine, run_interleaved)
from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine
from python_bridge.engine.tick_core_fast_interleaved import run_interleaved_fast

pytestmark = pytest.mark.guard

PIP = 0.0001
CONTRACT = 100_000.0
T0 = "2025-01-06 00:00:00"        # Monday

# n = 2 самых глубоких колена, взвод по глубине 5 живых колен
LEVER = dict(partial_exit_close_deepest=2, partial_exit_at_level=5)


def _settings(**overrides):
    base = dict(lots=0.01, grid_step=10, take_proffit=20, take_proffit_level1=0,
                multi_lots_level1=3, multi_lots_factor=1.5, multi_lots_level2=0,
                mult_stop=0, max_lot=0.0, max_open_orders=15,
                vol_candle_max_size=0, max_spread=30,
                max_spread_stop_trading_timing=30)
    base.update(overrides)
    return EngineSettings(**base)


def _engine(is_buy=True, cls=TickGridEngine, gates=None, windows=None, **overrides):
    return cls(_settings(**overrides), pip_size=PIP, contract_size=CONTRACT,
               is_buy=is_buy, shared_gates=gates,
               trade_closed_windows=windows,
               delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1))


def _tape(down_ticks=900, flat_ticks=400, up_ticks=600, step_pips=0.25,
          start="2025-01-06 00:00:00"):
    """Плавный завал, полка, возврат - лестница успевает набрать глубину,
    рычаг успевает сработать, а корзина потом успевает закрыться."""
    rows, sec, px = [], 0, 1.1000
    for _ in range(down_ticks):
        px -= step_pips * PIP
        rows.append((sec, px)); sec += 30
    for _ in range(flat_ticks):
        rows.append((sec, px)); sec += 30
    for _ in range(up_ticks):
        px += step_pips * PIP
        rows.append((sec, px)); sec += 30
    t0 = pd.Timestamp(start)
    return pd.DataFrame(
        [(t0 + pd.Timedelta(seconds=s), b, b + 2 * PIP) for s, b in rows],
        columns=["time", "bid", "ask"])


def _key(cycles):
    return [(c.direction, c.levels, str(c.open_time), str(c.close_time),
             round(c.profit, 9), c.closed, c.close_reason) for c in cycles]


def _curve(engine):
    from python_bridge.engine.curves import curve_arrays
    _times, values = curve_arrays(engine.floating_pnl_curve)
    return [round(float(v), 9) for v in values.tolist()]



# --- 1. кортеж состояния ---------------------------------------------------

def test_state_tuple_is_the_whole_state():
    """Кортеж рычага РАВЕН множеству его фактических атрибутов на свежем
    движке. Рукописный список ключей в переносе - именно то, на чём рычаг
    теряется молча; здесь списка нет, есть кортеж, и он проверяется."""
    eng = _engine(**LEVER)
    actual = sorted(name for name in vars(eng) if name.startswith("_partial_exit"))
    assert actual == sorted(PARTIAL_EXIT_STATE_FIELDS), (
        "атрибуты движка и кортеж состояния разошлись", actual,
        sorted(PARTIAL_EXIT_STATE_FIELDS))


# --- 2. рычаг вообще срабатывает и меняет исход -----------------------------

def test_lever_fires_and_changes_the_outcome():
    tape = _tape()
    off = _engine(**dict())
    off_cycles = _key(off.run(tape))
    on = _engine(**LEVER)
    on_cycles = on.run(tape)
    assert on._partial_exit_count > 0, "рычаг не сработал - лента не нагружает ветку"
    assert _key(on_cycles) != off_cycles, "рычаг сработал, а исход тот же"
    assert on._partial_exit_floor_lvl >= LEVER["partial_exit_at_level"], (
        "пол лестницы не записан - следующая добавка переиспользует номер")


def test_drain_never_empties_the_basket():
    """Выход, опустошающий корзину, ОТКАЗЫВАЕТСЯ: это полная катапульта под
    другим именем. Ставим взвод НИЖЕ числа снимаемых - предикат обязан
    молчать всю ленту."""
    eng = _engine(partial_exit_close_deepest=6, partial_exit_at_level=2)
    eng.run(_tape())
    assert eng._partial_exit_count == 0


# --- 3. сброс в рождении, а НЕ в _close_all --------------------------------

def test_reset_happens_at_birth_not_in_close_all():
    """Прямой вызов: корзина кончается МИМО _close_all, состояние переживает
    этот конец, и гасит его РОЖДЕНИЕ следующей корзины."""
    eng = _engine(**LEVER)
    eng.run(_tape())
    eng._partial_exit_count = 3
    eng._partial_exit_floor_lvl = 9
    eng._partial_exit_floor_price = 1.0900
    eng._partial_exit_last_time = np.datetime64("2025-01-07T00:00:00", "ns")
    t = np.datetime64("2025-01-08T00:00:00", "ns")
    eng.orders = []
    eng._cycle_open_time = np.datetime64("2025-01-07T00:00:00", "ns")
    eng._close_remnant_cycle(t, reason="stop_out")
    assert eng._partial_exit_count == 3, (
        "_close_remnant_cycle погасил состояние - значит сброс всё-таки "
        "живёт на конце корзины, а концов у неё несколько")
    assert eng._open_first_order(t, 1.1000) is True
    assert eng._partial_exit_count == 0
    assert eng._partial_exit_floor_lvl == 0
    assert eng._partial_exit_floor_price is None
    assert eng._partial_exit_last_time is None


# --- 4. гейт торгового перерыва ИСПОЛНЯЕТСЯ --------------------------------

# возрастной взвод: часы идут и в перерыв, поэтому предикат оказывается
# истинным при закрытой сессии - случай, которого взвод-на-заливе не
# встречает НИКОГДА (заливов внутри перерыва не бывает), и ради которого
# гейт вообще имеет смысл
LEVER_AGE = dict(partial_exit_close_deepest=2, partial_exit_after_hours=2.0)


def test_trade_break_gate_actually_refuses():
    """Счётчик отказов по ключу частичного выхода обязан быть НЕ НОЛЬ.

    Сессия закрыта с 02:00 и до конца ленты; корзина к этому времени уже
    глубока, возраст перевалил за два часа - предикат истинен, а слив
    обязан быть отвергнут площадкой, а не исполнен по цене, которой не
    было."""
    windows = [(120, 1440)]
    eng = _engine(windows=windows, **LEVER_AGE)
    eng.run(_tape())
    assert eng.gate_denials.get("partial_exit_market_closed", 0) > 0, (
        "гейт перерыва не исполнился ни разу", dict(eng.gate_denials))
    assert eng._partial_exit_count == 0, "слив прошёл при закрытой сессии"


def test_drain_lands_on_the_first_in_session_tick():
    """Тот же взвод, но перерыв кончается: отказы есть, и слив всё-таки
    происходит - на первом торгуемом тике, а не теряется."""
    windows = [(120, 240)]
    eng = _engine(windows=windows, **LEVER_AGE)
    eng.run(_tape())
    denials = eng.gate_denials.get("partial_exit_market_closed", 0)
    assert denials > 0, dict(eng.gate_denials)
    assert eng._partial_exit_count > 0, "слив потерялся вместе с перерывом"


# --- 5. быстрые движки видят рычаг ----------------------------------------

def test_slow_and_fast_agree_with_the_lever_on():
    tape = _tape()
    slow = _engine(**LEVER)
    fast = _engine(cls=VectorizedTickGridEngine, **LEVER)
    slow_cycles, fast_cycles = _key(slow.run(tape)), _key(fast.run(tape))
    assert slow_cycles == fast_cycles, "медленный и векторный разошлись"
    # кривые сверяются с допуском 1e-6, и это ГРАНИЦА ПРИБОРА, а не
    # послабление: векторный движок восстанавливает плавающую из отрезка
    # (сумма лотов и взвешенная сумма цен), медленный складывает по ордерам
    # на каждом тике, и при ВЫКЛЮЧЕННОМ рычаге они уже расходятся на 1.0e-09
    # в 11 точках из 1900. Ошибка, которую тест ловит, другого порядка: если
    # курсор записи не идёт впереди курсора интервала, тик слива получает
    # ПОСЛЕвыходную плавающую, а это сотни единиц.
    slow_curve, fast_curve = _curve(slow), _curve(fast)
    assert len(slow_curve) == len(fast_curve)
    worst = max(abs(a - b) for a, b in zip(slow_curve, fast_curve))
    assert worst < 1e-6, (
        "разошлись КРИВЫЕ плавающей - слив мутирует корзину посреди "
        "интервала, и курсор записи обязан идти впереди курсора интервала",
        worst)
    assert slow._partial_exit_count == fast._partial_exit_count > 0


def test_interleaved_drivers_agree_with_the_lever_on():
    tape = _tape()
    g_slow = GateTimers()
    s_slow = _engine(is_buy=False, gates=g_slow, **LEVER)
    l_slow = _engine(is_buy=True, gates=g_slow, **LEVER)
    s_ref, l_ref = run_interleaved(s_slow, l_slow, tape, deposit=10_000.0,
                                   stop_out_level_percent=50.0)
    g_fast = GateTimers()
    s_fast = _engine(is_buy=False, cls=VectorizedTickGridEngine, gates=g_fast, **LEVER)
    l_fast = _engine(is_buy=True, cls=VectorizedTickGridEngine, gates=g_fast, **LEVER)
    s_vec, l_vec = run_interleaved_fast(s_fast, l_fast, tape, deposit=10_000.0,
                                        stop_out_level_percent=50.0)
    assert _key(s_ref) == _key(s_vec) and _key(l_ref) == _key(l_vec), (
        "чередующиеся драйверы разошлись при включённом рычаге")
    assert l_slow._partial_exit_count > 0, "лента не нагрузила ветку"


# --- 6. перенос корзин везёт рычаг ----------------------------------------

def _split_run(cut, lever, strip_key=False, tape=None):
    """Тот же кусок ленты двумя прогонами через export_side_state и
    apply_side_state. strip_key=True выбрасывает из снимка ключ рычага -
    это КОНТРОЛЬ: без него тест доказывал бы только то, что лента скучная."""
    tape = _tape() if tape is None else tape
    head, tail = tape.iloc[:cut].copy(), tape.iloc[cut:].copy()
    first = _engine(**lever)
    first.run(head)
    state = export_side_state(first)
    assert state["partial_exit"]["count"] > 0, (
        "на разрезе рычаг ещё не срабатывал - разрез выбран не там")
    if strip_key:
        state.pop("partial_exit")
    second = _engine(**lever)
    apply_side_state(second, state)
    cycles = second.run(tail, resume=True)
    return first, second, _key(cycles)


def test_carry_over_carries_the_lever():
    # ВОЗВРАТ УДЛИНЁН НАМЕРЕННО. На умолчальной ленте цена кончает на 75 пипсов
    # НИЖЕ старта, корзина не доходит до тейка, и закрытых циклов ноль - тогда
    # главное утверждение этого теста сводилось к сравнению двух пустых списков
    # и проходило на любом коде. Приёмка 19.09 это и нашла. Здесь возврат
    # доведён до уровня, с которого корзина закрывается, и сравнивать
    # становится что.
    tape = _tape(up_ticks=1800)
    whole = _engine(**LEVER)
    whole_cycles = _key(whole.run(tape))

    # разрез выбран ВНУТРИ завала, а не на полке: в хвосте обязаны быть
    # новые добавки, иначе контроль без ключа рычага ничего не покажет
    cut = 700
    first, second_engine, tail_cycles = _split_run(cut, LEVER, tape=tape)
    joined = _key(first.cycles[:len(first.cycles)]) + tail_cycles
    joined = [c for c in joined if c[5]]            # закрытые циклы
    whole_closed = [c for c in whole_cycles if c[5]]
    # СРАВНИВАЕМОЕ ОБЯЗАНО БЫТЬ НЕПУСТЫМ. Без этой строки утверждение ниже
    # сводилось к [] == [] и проходило на любом коде: приёмка 19.09 нашла
    # ровно это - тест выглядел главным, а доказывал только то, что лента
    # не дала ни одного закрытого цикла. Если лента когда-нибудь перестанет
    # их давать, пусть падает здесь и громко, а не молчит зелёным.
    assert whole_closed, (
        "лента не дала ни одного ЗАКРЫТОГО цикла - сравнивать нечего, "
        "и утверждение ниже было бы пустым")
    assert joined == whole_closed, (
        "перенесённый прогон разошёлся с непрерывным - рычаг не доехал")
    # и состояние корзины на конце: оно непусто на этой ленте всегда, поэтому
    # держит тест содержательным даже если закрытых циклов станет мало
    assert [(o.lvl, round(o.open_price, 9), o.lot) for o in second_engine.orders] ==            [(o.lvl, round(o.open_price, 9), o.lot) for o in whole.orders], (
        "состав корзины после переноса разошёлся с непрерывным прогоном")

    # КОНТРОЛЬ: снимок без ключа рычага обязан РАЗОЙТИСЬ
    _f2, _s2, tail_stripped = _split_run(cut, LEVER, strip_key=True, tape=tape)
    assert tail_stripped != tail_cycles, (
        "снимок БЕЗ ключа частичного выхода дал те же числа - значит "
        "проверка ничего не проверяет")


def test_carry_over_restores_every_field():
    """Не только числа прогона, но и КАЖДОЕ поле кортежа переезжает через
    границу - СРАЗУ ПОСЛЕ применения снимка, до единого тика хвоста. Пол
    лестницы и её номер это то, чем продолжение отличает новое колено от
    перекупки только что проданного."""
    tape = _tape()
    first = _engine(**LEVER)
    first.run(tape.iloc[:700].copy())
    state = export_side_state(first)
    second = _engine(**LEVER)
    apply_side_state(second, state)
    for name in PARTIAL_EXIT_STATE_FIELDS:
        assert getattr(second, name) == getattr(first, name), name
    assert second._partial_exit_floor_lvl >= LEVER["partial_exit_at_level"]


# --- 7. выключенный рычаг инертен -----------------------------------------

def test_lever_off_is_inert_in_both_engines():
    """При выключенном поле оба движка обязаны дать РОВНО то же, что и без
    единого упоминания рычага: те же циклы и та же кривая плавающей."""
    tape = _tape()
    for cls in (TickGridEngine, VectorizedTickGridEngine):
        plain = _engine(cls=cls)
        zeroed = _engine(cls=cls, partial_exit_close_deepest=0,
                         partial_exit_at_level=0, partial_exit_after_hours=0.0,
                         partial_exit_require_both=False,
                         partial_exit_take_factor=1.0)
        assert _key(plain.run(tape)) == _key(zeroed.run(tape))
        assert _curve(plain) == _curve(zeroed)
        assert plain._partial_exit_count == 0


# --- 8. живой слой отказывается ------------------------------------------

def test_live_engine_refuses_to_build_with_the_lever_on():
    from python_bridge.live.broker_port import BrokerPort
    from python_bridge.live.engine_live import LiveTickGridEngine

    class _Port(BrokerPort):
        pass

    with pytest.raises(NotImplementedError) as err:
        LiveTickGridEngine(_Port(), _settings(**LEVER), pip_size=PIP,
                           contract_size=CONTRACT, is_buy=True)
    assert "T-351" in str(err.value)
    # и НЕ отказывается при нейтральных значениях
    LiveTickGridEngine(_Port(), _settings(), pip_size=PIP,
                       contract_size=CONTRACT, is_buy=True)


# --- 9. взвод по ВОЗРАСТУ: дедлайн обязан ограничивать пропуск ------------

AXES = [
    dict(partial_exit_close_deepest=2, partial_exit_after_hours=1.5),
    dict(partial_exit_close_deepest=1, partial_exit_at_level=4,
         partial_exit_after_hours=3.0),
    dict(partial_exit_close_deepest=2, partial_exit_at_level=5,
         partial_exit_after_hours=2.0, partial_exit_require_both=True),
    dict(partial_exit_close_deepest=2, partial_exit_at_level=5,
         partial_exit_take_factor=0.0),
]


@pytest.mark.parametrize("lever", AXES)
def test_every_axis_combination_agrees_slow_vs_fast(lever):
    """Возрастной взвод - самое опасное место для векторного движка: он
    прыгает через тики, и предикат, истинный ПО ВРЕМЕНИ, надо ограничивать
    дедлайном, иначе слив происходит поздно. Гоняем все оси кампании."""
    tape = _tape()
    slow = _engine(**lever)
    fast = _engine(cls=VectorizedTickGridEngine, **lever)
    assert _key(slow.run(tape)) == _key(fast.run(tape)), lever
    assert slow._partial_exit_count == fast._partial_exit_count
    slow_curve, fast_curve = _curve(slow), _curve(fast)
    assert len(slow_curve) == len(fast_curve)
    assert max(abs(a - b) for a, b in zip(slow_curve, fast_curve)) < 1e-6


def test_age_arm_fires_and_interleaved_agrees():
    lever = dict(partial_exit_close_deepest=2, partial_exit_after_hours=1.5)
    tape = _tape()
    g_slow = GateTimers()
    s_slow = _engine(is_buy=False, gates=g_slow, **lever)
    l_slow = _engine(is_buy=True, gates=g_slow, **lever)
    s_ref, l_ref = run_interleaved(s_slow, l_slow, tape, deposit=10_000.0,
                                   stop_out_level_percent=50.0)
    g_fast = GateTimers()
    s_fast = _engine(is_buy=False, cls=VectorizedTickGridEngine, gates=g_fast, **lever)
    l_fast = _engine(is_buy=True, cls=VectorizedTickGridEngine, gates=g_fast, **lever)
    s_vec, l_vec = run_interleaved_fast(s_fast, l_fast, tape, deposit=10_000.0,
                                        stop_out_level_percent=50.0)
    assert _key(s_ref) == _key(s_vec) and _key(l_ref) == _key(l_vec)
    assert l_slow._partial_exit_count > 0


def test_take_factor_moves_the_take():
    """Режим тейка - отдельная ось, и она обязана быть ВИДНА: после слива
    множитель двигает ярусную цель, а до слива не трогает ничего.

    Лента с ПОЛНЫМ возвратом: без него корзина, из которой сняли самые
    глубокие колена, просто не доживает до тейка, и ось нечем измерить.
    Ноль означает безубыток остатка - и закрытие обязано прийти РАНЬШЕ и по
    ХУДШЕЙ цене, чем при ярусной цели."""
    tape = _tape(up_ticks=2600)
    off = _key(_engine().run(tape))
    keep = _key(_engine(**LEVER).run(tape))
    assert keep != off, "рычаг не сработал - лента не нагружает ветку"
    shaved = _key(_engine(partial_exit_take_factor=0.0, **LEVER).run(tape))
    assert shaved != keep, (
        "множитель тейка не изменил ни одного цикла - ось мертва")
    first_keep, first_shaved = keep[0], shaved[0]
    assert first_shaved[3] < first_keep[3], (
        "безубыточный тейк закрылся НЕ раньше ярусного", first_keep, first_shaved)
    assert first_shaved[4] < first_keep[4], (
        "безубыточный тейк не оказался дешевле ярусного", first_keep, first_shaved)
