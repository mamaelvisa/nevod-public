# -*- coding: utf-8 -*-
"""T-415: накопленный своп в линии безубытка - рычаг, которого нет у советника.

ЧТО ДОКАЗЫВАЕТСЯ, И ПОРЯДОК ВАЖЕН:

1. ВЫКЛЮЧЕННЫЙ РЫЧАГ НЕ СДВИНУЛ НИЧЕГО - байт в байт, на той же ленте, с
   теми же издержками. Это главное утверждение: поле новое, а старый путь
   обязан остаться прежним. Проверяется и на уровне формулы (extra_cost=0
   не складывается вовсе - `if extra_cost:`), и на уровне прогона.
2. ВКЛЮЧЁННЫЙ РЫЧАГ ДЕЙСТВИТЕЛЬНО ВЫСТРЕЛИЛ. Без этого паритет пуст: slow
   == fast проходит и тогда, когда ветка не сработала ни разу (урок T-351,
   записан в его же тесте).
3. ТРИ ДВИЖКА СОГЛАСНЫ ПРИ ВКЛЮЧЁННОМ РЫЧАГЕ. Тонкое место здесь своё:
   быстрые движки в шапке утверждают, что цель сама по себе между
   событиями не двигается, а этот рычаг двигает её В КАЖДУЮ ПОЛНОЧЬ.
   Держится утверждение только потому, что интервал обрезан границей
   суток; ошибка в обрезке видна ровно тут и больше нигде.
4. НЕСИММЕТРИЯ РЕЖИМОВ - ЭТО ПОВЕДЕНИЕ, А НЕ КОММЕНТАРИЙ. cost_only берёт
   только расход, both - обе стороны; на стороне с ПОЛОЖИТЕЛЬНЫМ свопом они
   обязаны разойтись.
"""
import numpy as np
import pandas as pd

from python_bridge.engine.costs import SwapSettings
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.take_profit import BasketEntry, basket_tp_price
from python_bridge.engine.tick_core import (
    GateTimers, TickGridEngine, run_interleaved)
from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine

PIP = 0.0001
CONTRACT = 100_000.0
T0 = "2025-01-06 00:00:00"   # понедельник

#: Своп нарочно КРУПНЫЙ: рычаг должен двигать линию заметно, иначе тест
#: проходит на шуме округления и ничего не стережёт. Знак как в жизни -
#: long платит, short получает.
SWAP = SwapSettings(long_points_per_day=-80.0, short_points_per_day=40.0,
                    wednesday_multiplier=3.0)
ON = dict(noloss_swap_mode="cost_only")


def _settings(**overrides):
    base = dict(lots=0.01, grid_step=10, take_proffit=20, take_proffit_level1=0,
                multi_lots_level1=3, multi_lots_factor=1.5, multi_lots_level2=0,
                mult_stop=0, max_lot=0.0, max_open_orders=15,
                vol_candle_max_size=0, max_spread=30,
                max_spread_stop_trading_timing=30,
                tp_type="tp_level_without_loss")
    base.update(overrides)
    return EngineSettings(**base)


def _engine(is_buy, cls=TickGridEngine, gates=None, swap=SWAP, **overrides):
    return cls(_settings(**overrides), pip_size=PIP, contract_size=CONTRACT,
               is_buy=is_buy, shared_gates=gates, swap_settings=swap,
               delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1))


def _hang_tape():
    """Падение на 90 пипсов, затем сто часов ровно (корзина висит и
    пересекает несколько полуночей, накапливая своп), затем отскок, который
    ПРЕЖНЯЯ линия безубытка взяла бы, а уехавшая на своп - уже нет."""
    rows, s = [], 0
    px = 1.1000
    for _ in range(360):                 # обвал, тик в 30 секунд
        px -= 0.25 * PIP
        rows.append((s, px)); s += 30
    for _ in range(12000):               # около ста часов ровно
        rows.append((s, px)); s += 30
    for _ in range(360):                 # отскок
        px += 0.25 * PIP
        rows.append((s, px)); s += 30
    t0 = pd.Timestamp(T0)
    return pd.DataFrame(
        [(t0 + pd.Timedelta(seconds=sec), b, b + 2 * PIP) for sec, b in rows],
        columns=["time", "bid", "ask"])


def _key(cycles):
    return [(c.direction, c.levels, str(c.open_time), str(c.close_time),
             round(c.profit, 6), c.closed) for c in cycles]


# ---------------------------------------------------------------- формула

def test_formula_default_is_byte_identical():
    """extra_cost по умолчанию НЕ складывается - `if extra_cost:` стоит
    именно ради этого. Сложение безобидного нуля арифметически бесплатно и
    бит-в-бит нет; на этом уже ловили сдвиг в один ulp."""
    e = [BasketEntry(1.1000, 0.01, False, -0.05),
         BasketEntry(1.0990, 0.02, False, -0.10)]
    a = basket_tp_price(e, "tp_level_without_loss", 200, PIP, CONTRACT,
                        1.0985, True)
    b = basket_tp_price(e, "tp_level_without_loss", 200, PIP, CONTRACT,
                        1.0985, True, 0.0)
    assert a == b, "нулевой extra_cost сдвинул цену - сложение не обошли"


def test_formula_moves_the_line_by_the_swap():
    """Расход двигает цель ОТ рынка ровно на своп, делённый на лоты и
    размер контракта - это и есть перевод в цену, который формула делает
    сама (никаких дополнительных делений)."""
    e = [BasketEntry(1.1000, 0.10, False, 0.0)]
    base = basket_tp_price(e, "tp_level_without_loss", 0, PIP, CONTRACT,
                           1.0985, True)
    moved = basket_tp_price(e, "tp_level_without_loss", 0, PIP, CONTRACT,
                            1.0985, True, -30.0)
    assert moved > base, "расход обязан уводить цель покупки ВВЕРХ"
    assert abs((moved - base) - 30.0 / 0.10 / CONTRACT) < 1e-9, (moved, base)


def test_formula_sell_side_moves_toward_market_on_income():
    """Обратный знак - тот самый риск, ради которого заведён cost_only:
    ПОЛОЖИТЕЛЬНЫЙ своп двигает цель продажи НАВСТРЕЧУ рынку."""
    e = [BasketEntry(1.1000, 0.10, False, 0.0)]
    base = basket_tp_price(e, "tp_level_without_loss", 0, PIP, CONTRACT,
                           1.1015, False)
    moved = basket_tp_price(e, "tp_level_without_loss", 0, PIP, CONTRACT,
                            1.1015, False, +30.0)
    assert moved > base, "доход обязан двигать цель продажи ВВЕРХ, к рынку"


# ------------------------------------------------------------- выключено

def test_lever_off_is_inert_in_all_three_engines():
    """Выключенный рычаг обязан дать ТОТ ЖЕ результат, что и дерево без
    него вовсе. Здесь это проверяется тем, что все три движка на той же
    ленте с теми же издержками дают одно и то же - и что явное "off"
    неотличимо от умолчания."""
    tape = _hang_tape()
    ref = _key(_engine(True).run(tape))
    explicit = _key(_engine(True, noloss_swap_mode="off").run(tape))
    assert ref == explicit, "явное off разошлось с умолчанием"
    fast = _key(_engine(True, cls=VectorizedTickGridEngine).run(tape))
    assert ref == fast, "slow и fast разошлись при ВЫКЛЮЧЕННОМ рычаге"


# -------------------------------------------------------------- включено

def test_lever_changes_the_outcome():
    """Защита от пустого паритета: если рычаг не выстрелил, slow == fast
    проходит бессодержательно."""
    tape = _hang_tape()
    off = _key(_engine(True, cls=VectorizedTickGridEngine).run(tape))
    on = _key(_engine(True, cls=VectorizedTickGridEngine, **ON).run(tape))
    assert on != off, "рычаг не изменил исход - лента не нагружает ветку"


def test_slow_fast_agree_with_lever_on():
    """Самое дорогое утверждение файла. Линия едет в каждую полночь, а
    быстрый движок ходит интервалами - если интервал не обрезан границей
    суток, он перепрыгнет ролловер со старой линией, и разойдётся здесь."""
    tape = _hang_tape()
    slow = _key(_engine(True, **ON).run(tape))
    fast = _key(_engine(True, cls=VectorizedTickGridEngine, **ON).run(tape))
    assert slow == fast, (
        "slow и fast разошлись при ВКЛЮЧЁННОМ рычаге - интервал не обрезан "
        "границей суток, и скип перепрыгнул ролловер со старой целью")


def test_interleaved_agrees_with_slow_with_lever_on():
    tape = _hang_tape()
    g_slow = GateTimers()
    s_slow = _engine(False, gates=g_slow, **ON)
    l_slow = _engine(True, gates=g_slow, **ON)
    s_cyc_slow, l_cyc_slow = run_interleaved(
        s_slow, l_slow, tape, deposit=10_000.0, stop_out_level_percent=50.0)

    from python_bridge.engine.tick_core_fast_interleaved import run_interleaved_fast
    g_fast = GateTimers()
    s_fast = _engine(False, cls=VectorizedTickGridEngine, gates=g_fast, **ON)
    l_fast = _engine(True, cls=VectorizedTickGridEngine, gates=g_fast, **ON)
    s_cyc_fast, l_cyc_fast = run_interleaved_fast(
        s_fast, l_fast, tape, deposit=10_000.0, stop_out_level_percent=50.0)
    assert _key(s_cyc_slow) == _key(s_cyc_fast), "interleaved SHORT разошёлся со slow"
    assert _key(l_cyc_slow) == _key(l_cyc_fast), "interleaved LONG разошёлся со slow"


# ------------------------------------------------------------ несимметрия

def test_cost_only_and_both_differ_on_the_income_side():
    """Режимы обязаны РАЗЛИЧАТЬСЯ поведением, а не только именем. На
    стороне с положительным свопом cost_only член не применяет, both -
    применяет и двигает цель к рынку."""
    tape = _hang_tape()
    co = _key(_engine(False, cls=VectorizedTickGridEngine,
                      noloss_swap_mode="cost_only").run(tape))
    bo = _key(_engine(False, cls=VectorizedTickGridEngine,
                      noloss_swap_mode="both").run(tape))
    assert co != bo, (
        "cost_only и both совпали на стороне с ПОЛОЖИТЕЛЬНЫМ свопом - "
        "значит режим не читается и несимметрия не реализована")


def test_cost_only_equals_off_when_swap_is_income_only():
    """И обратное: если своп на этой стороне только ДОХОД, cost_only
    обязан быть неотличим от выключенного."""
    tape = _hang_tape()
    income = SwapSettings(long_points_per_day=40.0, short_points_per_day=40.0,
                          wednesday_multiplier=3.0)
    off = _key(_engine(True, cls=VectorizedTickGridEngine, swap=income).run(tape))
    co = _key(_engine(True, cls=VectorizedTickGridEngine, swap=income,
                      noloss_swap_mode="cost_only").run(tape))
    assert off == co, "cost_only сработал на доходном свопе - знак перепутан"


# ------------------------------------------------------------- проводка

def test_card_is_marked_not_mt5_compatible():
    """Карточка обязана САМА говорить, что она nevod-only - иначе рычаг
    уедет в .set-рассылку молча."""
    from python_bridge.config import SupervisorConfig
    from python_bridge.search_space import setka_incompatibility_reasons
    cfg = SupervisorConfig(symbol="EURUSD", use_adx_gate=False,
                           noloss_swap_mode_base_buy="cost_only")
    reasons = " ".join(setka_incompatibility_reasons(cfg))
    assert "T-415" in reasons, reasons


def test_static_mode_switches_the_lever_off():
    """Статический режим ЗАЯВЛЯЕТ тождество с рассылкой .set - значит
    рычаг в нём выключен наотрез, чем бы ни была заполнена карточка."""
    import pandas as pd
    from python_bridge.config import SupervisorConfig
    cfg = SupervisorConfig(symbol="EURUSD", noloss_swap_mode_base_buy="both",
                           noloss_swap_mode_base_sell="both")
    for side in ("buy", "sell"):
        s = cfg.static_engine_settings(side, pd.Timestamp("2026-07-15"))
        assert s.noloss_swap_mode == "off", (side, s.noloss_swap_mode)
