# -*- coding: utf-8 -*-
"""Ядро на СИНТЕТИЧЕСКОМ тиковом кэше (PLAN_CORE §4, 2026-07-10).

Склейки участков истории делает тестер; ядро обязано честно съесть
синтетический символ с фиктивными датами. Этот стенд ПРОВЕРЯЕТ И
ДОКУМЕНТИРУЕТ искажения время-зависимой логики (полные выводы - в
LAB_MANUAL.md, раздел «Синтетический кэш»):

1. Склеенная лента с фиктивным календарём съедается slow И fast ядром,
   результаты бит-в-бит между собой (детерминизм не зависит от дат).
2. СВОПЫ считаются по ФИКТИВНОМУ календарю склейки: тот же ценовой путь,
   передатированный со вторника на среду, меняет издержки ровно на
   разницу ночей (тройная ночь среды = ролловер Чт 00:00). Для склеек
   это системное искажение сумм - подтверждаем его ТОЧНУЮ величину.
3. Фиктивные ВЫХОДНЫЕ - не «выходные» для движка: тиков в реальных
   выходных не бывает, а склейка может их создать; дефолтное недельное
   окно (Вс 00:00 - Сб 12:00) режет субботний хвост после 12:00 -
   генератор склеек обязан либо передатировать на будни, либо расширять
   окно сознательно.
4. Свечной фильтр живёт на барах ИЗ ТОЙ ЖЕ склейки (фиктивные даты
   ему не мешают, но бары обязаны сопровождать склейку).
5. Стенд «ночной кошмар» валидирует ВЫЖИВАЕМОСТЬ, не прибыльность:
   гэп+спред-шторм на синтетике должен давать чистую терминацию по
   стоп-ауту (всё ликвидировано в одну секунду, счёт консистентен),
   а не вечный прогон/исключение."""

import numpy as np
import pandas as pd
import pytest

from python_bridge.engine.costs import SwapSettings, swap_usd
from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import GateTimers, TickGridEngine, run_interleaved
from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine

PIP = 0.0001
CONTRACT = 100_000.0


def _settings(**overrides):
    base = dict(
        lots=0.01, grid_step=16, take_proffit=20, take_proffit_level1=0,
        multi_lots_level1=0, multi_lots_level2=0, max_lot=0.0, mult_stop=0,
        max_open_orders=5, vol_candle_max_size=0, max_spread=30,
        max_spread_stop_trading_timing=30,
    )
    base.update(overrides)
    return EngineSettings(**base)


def _engine(is_buy, cls=TickGridEngine, shared_gates=None, swap=False, **overrides):
    kw = {"swap_settings": SwapSettings()} if swap else {}
    return cls(
        _settings(**overrides), pip_size=PIP, contract_size=CONTRACT, is_buy=is_buy,
        delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
        shared_gates=shared_gates, **kw,
    )


def _walk(seed, t0, n, start_price, cadence_sec=1):
    rng = np.random.default_rng(seed)
    steps = rng.integers(-3, 4, size=n) * PIP
    bids = start_price + np.cumsum(steps)
    times = pd.date_range(t0, periods=n, freq=f"{cadence_sec}s")
    return pd.DataFrame({"time": times, "bid": bids, "ask": bids + 2 * PIP})


def _cycle_key(cycles):
    return [(c.direction, c.levels, str(c.open_time), str(c.close_time), c.profit, c.closed)
            for c in cycles]


def test_spliced_stream_is_eaten_by_slow_and_fast_identically():
    # склейка: два независимых участка истории, передатированных в один
    # непрерывный фиктивный понедельник-вторник (стык внутри торговой
    # недели, без наведённых выходных)
    seg_a = _walk(seed=5, t0="2025-01-06 10:00:00", n=3000, start_price=1.1000)
    last = float(seg_a["bid"].iloc[-1])
    seg_b = _walk(seed=6, t0="2025-01-07 10:00:00", n=3000, start_price=last)
    splice = pd.concat([seg_a, seg_b], ignore_index=True)

    results = {}
    for cls in (TickGridEngine, VectorizedTickGridEngine):
        eng = _engine(True, cls=cls)
        cycles = eng.run(splice)
        results[cls.__name__] = _cycle_key(cycles)

    assert results["TickGridEngine"] == results["VectorizedTickGridEngine"]
    assert any(c[5] for c in results["TickGridEngine"])  # есть закрытые циклы


def test_swap_follows_the_fictitious_calendar_of_the_splice():
    # один и тот же ценовой путь (26 часов, одна полночь), один держащийся
    # ордер; якорь A: СР 12:00 -> пересекает Чт 00:00 = ночь среды, ТРОЙНАЯ
    # (3 ночи); якорь B: ВТ 12:00 -> пересекает Ср 00:00 = обычная (1 ночь).
    # Передатирование склейки на день меняет издержки в 3 раза.
    n = int(26 * 3600 / 5)
    kw = dict(grid_step=5000, take_proffit=5000, max_open_orders=1)

    def _snapshot_profit(t0):
        ticks = _walk(seed=9, t0=t0, n=n, start_price=1.1000, cadence_sec=5)
        eng = _engine(True, swap=True, **kw)
        cycles = eng.run(ticks)
        assert len(cycles) == 1 and not cycles[0].closed
        return cycles[0].profit, ticks["time"].iloc[0], ticks["time"].iloc[-1]

    p_wed, open_a, close_a = _snapshot_profit("2025-01-08 12:00:00")  # среда
    p_tue, open_b, close_b = _snapshot_profit("2025-01-07 12:00:00")  # вторник

    swap_a = swap_usd(open_a, close_a, 0.01, True, PIP / 10, CONTRACT, SwapSettings())
    swap_b = swap_usd(open_b, close_b, 0.01, True, PIP / 10, CONTRACT, SwapSettings())
    # документируем величину искажения: 3 ночи против 1 (long -10 п/ночь)
    assert swap_a == pytest.approx(3 * 0.01 * -10 * (PIP / 10) * CONTRACT)
    assert swap_b == pytest.approx(1 * 0.01 * -10 * (PIP / 10) * CONTRACT)
    # и что движок начислил ровно её: пути идентичны, вся разница - свопы
    assert p_wed - p_tue == pytest.approx(swap_a - swap_b, abs=1e-9)


def test_fictitious_weekend_is_cut_by_the_default_weekly_window():
    # склейка легла на фиктивную субботу: после Сб 12:00 (дефолтный конец
    # недельного окна) первые ордера блокируются до Вс 00:00; реальные
    # данные таких тиков не содержат - искажение специфично для синтетики
    sat_afternoon = _walk(seed=11, t0="2025-01-04 13:00:00", n=600, start_price=1.1000)
    sun_morning = _walk(seed=12, t0="2025-01-05 00:01:00", n=600, start_price=1.1000)
    splice = pd.concat([sat_afternoon, sun_morning], ignore_index=True)

    eng = _engine(True, grid_step=5000, take_proffit=5000)
    eng.run(splice)

    opens = [c.open_time for c in eng.cycles] + [o.open_time for o in eng.orders]
    assert opens, "движок обязан открыться в воскресенье"
    assert min(opens) >= np.datetime64("2025-01-05T00:01:00")


def test_candle_filter_lives_on_bars_from_the_same_splice():
    # бары M1 обязаны сопровождать склейку (фиктивные даты фильтру не
    # мешают); без баров - громкий отказ, это уже закреплено в
    # test_candle_filter_integration. Здесь: бары, СОБРАННЫЕ из самой
    # синтетической ленты, пропускают первый ордер после подходящего
    # паттерна на фиктивной дате.
    ticks = _walk(seed=13, t0="2025-01-06 10:00:00", n=3000, start_price=1.1000)
    bars = (ticks.set_index("time")["bid"].resample("1min")
            .ohlc().reset_index().rename(columns={"time": "time"}))
    filter_kw = dict(candles_for_open_first_order=3,
                     candles_for_open_first_order_min_pips=0,
                     candles_for_open_first_order_max_pips=0,
                     revers_signal_to_open_first_order=False)

    eng = TickGridEngine(
        _settings(**filter_kw), pip_size=PIP, contract_size=CONTRACT, is_buy=True,
        delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
        first_order_bars=bars,
    )
    eng.run(ticks)
    # фильтр работал (мог и не пропустить ни одного паттерна на этом
    # сиде - тогда ослабить сид), но упасть/зависнуть не имеет права;
    # на seed=13 паттерн из 3 однонаправленных M1 встречается
    assert eng.cycles or eng.orders


def test_nightmare_stand_terminates_cleanly_not_profitably():
    # «ночной кошмар»: флэт -> гэп −800 пипсов + спред-шторм на границе
    # минуты; валидируем ВЫЖИВАЕМОСТЬ машинерии: терминация по стоп-ауту
    # секунда-в-секунду с минутным чеком, всё ликвидировано, счёт
    # консистентен (реализованное = сумма профитов циклов)
    rows = []
    t0 = pd.Timestamp("2025-01-06 12:00:00")  # понедельник
    for s in range(0, 55, 5):
        rows.append((t0 + pd.Timedelta(seconds=s), 1.1000, 1.1002))
    crash = t0 + pd.Timedelta(seconds=60)
    rows.append((crash, 1.0200, 1.0300))  # −800 пипсов, спред 100 пипсов
    rows.append((t0 + pd.Timedelta(seconds=90), 1.0200, 1.0300))
    ticks = pd.DataFrame(rows, columns=["time", "bid", "ask"])

    gates = GateTimers()
    short_eng = _engine(False, shared_gates=gates, lots=1.0, grid_step=5000, take_proffit=5000)
    long_eng = _engine(True, shared_gates=gates, lots=1.0, grid_step=5000, take_proffit=5000)
    s_cycles, l_cycles = run_interleaved(short_eng, long_eng, ticks,
                                         deposit=1000.0, stop_out_level_percent=50.0)

    assert short_eng.stopped_out_at == np.datetime64(crash)
    assert not short_eng.orders and not long_eng.orders
    realized = short_eng.realized_total + long_eng.realized_total
    assert realized == pytest.approx(sum(c.profit for c in s_cycles + l_cycles))
    assert realized < 0  # кошмар и должен быть убыточным - важна чистота смерти
