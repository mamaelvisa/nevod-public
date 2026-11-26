# -*- coding: utf-8 -*-
"""T-362: закрытие корзины по ВОЗРАСТУ - поле, заведённое по заказу оператора.

ЗАЧЕМ ПОЛЕ. У кампании сжатия цели не было контрольной руки "тупое закрытие в
том же возрасте", потому что поля закрытия по возрасту в движке не существовало -
есть только по глубине. Без этой руки вердикт читается наизнанку: измеряется не
мягкость выхода, а сам запрет пересиживать. Класс ошибки уже стоил двух ног из
пяти в T-351, где верх полосы занял контроль, а не рычаг.

ЧТО ЗДЕСЬ ПРИКОЛОЧЕНО, И КАЖДЫЙ ТЕСТ ОПЛАЧЕН ЧУЖОЙ ОШИБКОЙ:
  * ИНЕРТНОСТЬ ПРИ НУЛЕ - побайтно, а не "похоже". Поле по умолчанию выключено,
    и выключенное оно обязано не менять НИЧЕГО: ни состава корзин, ни моментов.
  * РЫЧАГ ОБЯЗАН СРАБАТЫВАТЬ, и проверяется это ЧИСЛОМ, которого без него быть
    не может. T-351 научил: рука, до взвода которой корзина не доживает, выходит
    бит в бит равной контролю, и прогон молча подтверждает "не сработало".
  * ТЕЙК ИМЕЕТ ПРИОРИТЕТ на том же тике: отдавать прибыль ради возраста незачем.
  * ГЕЙТ ТОРГОВОГО ПЕРЕРЫВА: закрытие рынком внутри перерыва отвергается
    площадкой, и ветка обязана это моделировать, а не закрывать сквозь него.
  * ЖИВОЙ СЛОЙ ОТКАЗЫВАЕТ ГРОМКО - живой сверки у пути нет ни одной.
  * СТАТИЧЕСКИЙ РЕЖИМ ОБНУЛЯЕТ: он ЗАЯВЛЯЕТ тождество с настоящим .set, а у
    советника возрастного триггера нет вовсе.
"""
import numpy as np
import pandas as pd
import pytest

from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import TickGridEngine

pytestmark = pytest.mark.guard

PIP = 0.0001
CONTRACT = 100_000.0
T0 = pd.Timestamp("2025-01-06 00:00:00")      # понедельник


def _engine(**over):
    base = dict(
        lots=0.01, grid_step=100, take_proffit=50, take_proffit_level1=0,
        multi_lots_level1=0, multi_lots_factor=1.0, max_lot=0.0, mult_stop=0,
        max_open_orders=5, gap_control="no_gap", max_spread=50,
        vol_candle_max_size=0,
    )
    base.update(over)
    return TickGridEngine(
        EngineSettings(**base), pip_size=PIP, contract_size=CONTRACT, is_buy=True,
        delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
    )


def _hanging_ticks(hours=300, step_h=3):
    """Цена уходит вниз и не возвращается: тейк недостижим, корзина висит."""
    rows, price = [], 1.1000
    for i in range(hours // step_h):
        t = T0 + pd.Timedelta(hours=step_h * i)
        if i:
            price -= 0.00002          # 0.2 пипса за шаг - тейк не берётся
        rows.append((t, price - 0.00005, price + 0.00005))
    return pd.DataFrame(rows, columns=["time", "bid", "ask"])


def _trace(eng):
    """След корзин без денег: сторона, колена, открытие, закрытие, причина."""
    return [(c.direction, c.levels, str(c.open_time), str(c.close_time),
             c.close_reason) for c in eng.cycles]


def test_off_by_default_and_byte_identical():
    """ВЫКЛЮЧЕННОЕ ПОЛЕ НЕ МЕНЯЕТ НИЧЕГО - и это проверяется следом, а не глазом."""
    ticks = _hanging_ticks()
    a = _engine()
    b = _engine(close_basket_at_age_hours=0.0)
    a.run(ticks.copy())
    b.run(ticks.copy())
    assert a.settings.close_basket_at_age_hours == 0.0, "поле обязано быть выключено по умолчанию"
    assert _trace(a) == _trace(b)
    assert len(a.orders) == len(b.orders)
    assert a.realized_total == b.realized_total


def test_lever_actually_fires_and_is_not_vacuous():
    """СТОРОЖ НЕПУСТОТЫ плюс само срабатывание.

    Сперва доказывается, что БЕЗ рычага корзина висит до конца ленты - иначе
    второе утверждение проверяло бы пустоту. Потом - что С рычагом она закрыта
    по возрасту, и закрыта ИМЕННО по нему (причина в записи цикла).
    """
    ticks = _hanging_ticks()
    off = _engine()
    off.run(ticks.copy())
    assert off.orders, "сцена бессодержательна: без рычага корзина не висит"
    assert not any(c.close_reason == "basket_age" for c in off.cycles)

    on = _engine(close_basket_at_age_hours=48.0)
    on.run(ticks.copy())
    aged = [c for c in on.cycles if c.close_reason == "basket_age"]
    assert aged, "рычаг не сработал ни разу - это провал, а не результат"
    first = aged[0]
    age_h = float((np.datetime64(first.close_time) - np.datetime64(first.open_time))
                  / np.timedelta64(1, "h"))
    assert age_h >= 48.0, "закрыто раньше срока: возраст %.1f ч" % age_h
    assert age_h < 48.0 + 6.0, "закрыто сильно позже срока: возраст %.1f ч" % age_h


def test_take_profit_is_checked_before_the_age_close():
    """ЦЕЛЬ ПРИОРИТЕТНЕЕ ВОЗРАСТА, и это проверяется ПОРЯДКОМ В КОДЕ.

    Синтетической лентой это честно не построить: возрастное закрытие срабатывает
    на первом же тике за дедлайном, и подгадать тик, где ровно тогда же берётся
    цель, значило бы подогнать сцену под ответ. Поэтому утверждение проверяется
    там, где оно живёт - в порядке вызовов обоих циклов шага: вызов возрастного
    закрытия обязан стоять ПОСЛЕ блока, закрывающего корзину по цели.
    """
    import inspect
    from python_bridge.engine import tick_core
    src = inspect.getsource(tick_core)
    age_at = [i for i in range(len(src)) if src.startswith("self._maybe_close_by_age(", i)]
    tp_at = [i for i in range(len(src)) if src.startswith("if hit_tp:", i)]
    assert len(age_at) == 2, "возрастное закрытие обязано стоять в ОБОИХ циклах шага, найдено %d" % len(age_at)
    assert len(tp_at) >= 2, "блоков закрытия по цели меньше двух - тест смотрит не туда"
    for a in age_at:
        assert any(b < a for b in tp_at),             "возрастное закрытие стоит ДО блока цели - прибыль будет отдана ради дедлайна"


def test_trade_break_denies_the_close_and_counts_it():
    """ЗАКРЫТИЕ РЫНКОМ ВНУТРИ ПЕРЕРЫВА ОТВЕРГАЕТСЯ ПЛОЩАДКОЙ, а не проходит."""
    eng = _engine(close_basket_at_age_hours=48.0)
    ticks = _hanging_ticks(hours=120)
    eng.run(ticks.copy())
    assert eng.orders or eng.cycles, "сцена пуста"

    # ПЕРЕРЫВ НАЧИНАЕТСЯ ПОСЛЕ ОТКРЫТИЯ КОРЗИНЫ, а не с начала ленты: при
    # закрытом рынке с первого тика не открывается вовсе ничего (первая
    # редакция теста получила 40 отказов первому ордеру и пустую сцену).
    brk = T0 + pd.Timedelta(hours=20)
    eng2 = _engine(close_basket_at_age_hours=48.0)
    eng2._trade_session_closed = lambda tt: np.datetime64(tt) >= np.datetime64(brk)
    eng2.run(ticks.copy())
    assert eng2.orders, "сцена пуста: корзина не дожила до перерыва"
    assert not any(c.close_reason == "basket_age" for c in eng2.cycles), \
        "корзина закрыта по возрасту СКВОЗЬ торговый перерыв"
    assert eng2.gate_denials.get("age_market_closed", 0) > 0, \
        "отказ площадки не посчитан - инцидент станет невидимым"


def test_static_mode_disables_it():
    """СТАТИЧЕСКИЙ РЕЖИМ ЗАЯВЛЯЕТ ТОЖДЕСТВО С .set, а у советника возрастного
    триггера нет вовсе - значит режим обязан гасить поле, а не нести его."""
    from python_bridge.config import SupervisorConfig
    c = SupervisorConfig(symbol="EURUSD",
                         close_basket_at_age_hours_base_buy=336.0,
                         close_basket_at_age_hours_base_sell=336.0)
    assert c.base_engine_settings("buy", None).close_basket_at_age_hours == 336.0
    assert c.static_engine_settings("buy", None).close_basket_at_age_hours == 0.0


def test_live_layer_refuses_loudly():
    """ЖИВОЙ СЛОЙ ОТКАЗЫВАЕТ: живой сверки у этого пути нет ни одной."""
    import inspect
    from python_bridge.live import engine_live
    src = inspect.getsource(engine_live)
    assert "close_basket_at_age_hours" in src, \
        "живой слой не знает о поле - значит промолчит и будет торговать без правила"
    assert "age close (T-362) is NOT verified against the live port" in src, \
        "отказ живого слоя не громкий"
