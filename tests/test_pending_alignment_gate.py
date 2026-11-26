"""T-085: выравнивание отложенных ступеней у советника ЗАПЕРТО условием,
которого у питона нет.

logic_handler.mqh:175-187 - советник считает выравнивание нужным только когда
самая глубокая позиция слоя БЫЛА отложенной, а после доливки СТАЛА налитой:

    bool need_aligment = _settings.gap_control == op_stop
                         && orders_count.stop() > 0
                         && layer_order::get_max ( _order_settings ).is_order_stop();
    if ( open_lvl_handler ( ... ) ) {
        if ( need_aligment && layer_order::get_max ( _order_settings ).is_order() ) {
            process_order_stop_aligment ( orders_count );
        }
    }

Питон (tick_core.py, `_resolve_add_trigger`) звал `_align_pending_stops` на
КАЖДОЙ доливке, если отложенные вообще есть. ВОРОТА ПЕРЕНЕСЕНЫ 16.08.2026;
эти тесты стерегут их от возврата.

ПОЧЕМУ ТЕСТ СЧИТАЕТ ВЫЗОВЫ, А НЕ ЦЕНУ - это негативный результат, и он
сэкономит время следующему. Лишний вызов сам по себе цену НЕ двигает:
выравнивание нормирует расстояние ровно у той пары, которую и осматривает
(верхняя отложенная и ближайший к ней по lvl налитый ордер), поэтому
следующий вызов на той же паре даёт сдвиг ноль. Синтетическая лента из
четырёх тиков это и показывала до починки: два вызова, цена ступени после
второго не менялась. Вред появляется, когда между вызовами меняется ШАГ - а в боевом
прогоне его меняет расписание супервизора. Проверено по самому расписанию
(setka_verify_73730c78_XAUUSD.jsonl, сторона short): 01:00 grid_step=302,
02:00 -> 304, 03:00 -> 310. Отсюда обе просадки ступени №2 считаются на
бумаге и совпадают с трассой:

    02:11:43  (4361.28 - 4358.26) - 3.04 = -0.02  ->  4358.24
    03:00:00  (4361.28 - 4358.24) - 3.10 = -0.06  ->  4358.18

У советника ворота после 01:38:22 больше не открывались (каждое следующее
колено рождалось ГЛУБЖЕ ступени), и он все 36 дней держал 4358.26.

То есть воспроизвести вред одной лентой нельзя - нужна смена шага, то есть
расписание. Поэтому тесты стерегут САМИ ВОРОТА: их отсутствие и есть дефект,
а нулевой сдвиг - счастливая случайность конфига.
"""

import pandas as pd
import pytest

from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import TickGridEngine

PIP = 0.0001
CONTRACT = 100_000.0
T0 = pd.Timestamp("2025-01-01 00:00:00")


def _engine(**overrides):
    base = dict(
        lots=0.01, grid_step=100, take_proffit=50, take_proffit_level1=0,
        multi_lots_level1=2, multi_lots_factor=1.4, multi_lots_level2=0,
        max_lot=0.0, mult_stop=0, max_open_orders=10, vol_candle_max_size=0,
        gap_control="op_stop", max_spread=5, gap_max_order_stop=1,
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


# Корзина BUY тонет вниз. Колено 1 по 1.1001; гэп на 401 пункт сажает ступень
# lvl 2 на якорь 1.0609. Дальше ДВЕ обычные доливки по 105 пипсов (больше шага
# 100, но меньше шага + GapMinPips 10, то есть не гэп):
#   t2 открывает колено ГЛУБЖЕ ступени -> ворота советника ОТКРЫТЫ;
#   t3 открывает ещё глубже, но самой глубокой ПЕРЕД доливкой была уже
#      налитая позиция -> у советника ворота ЗАКРЫТЫ.
SCENE = _ticks([(1.0999, 1.1001), (1.0598, 1.0600), (1.0502, 1.0504),
                (1.0397, 1.0399)])


def _run_counting_alignments(ticks):
    engine = _engine()
    calls = []
    original = engine._align_pending_stops

    def spy(time):
        calls.append(time)
        return original(time)

    engine._align_pending_stops = spy
    engine.run(ticks)
    return engine, calls


def test_scene_two_ordinary_adds_land_on_top_of_one_live_rung():
    """Контроль сцены: без него тест ниже мог бы «падать» потому, что доливок
    не случилось, или потому что их приняли за гэп."""
    engine, _ = _run_counting_alignments(SCENE)
    assert [o.lvl for o in engine.orders] == [1, 3, 4]
    assert [p.lvl for p in engine.pending_stops] == [2]


def test_alignment_runs_only_when_a_pending_was_the_deepest():
    """Ворота советника: выравнивание ровно ОДИН раз - на доливке, которая
    впервые опустилась ГЛУБЖЕ отложенной ступени.

    До починки 16.08 здесь было два вызова: питон выравнивал на КАЖДОЙ
    доливке, пока жива хоть одна ступень."""
    engine, calls = _run_counting_alignments(SCENE)
    assert len(calls) == 1
    # цена та же, что и была после единственного законного выравнивания
    assert engine.pending_stops[0].price == pytest.approx(1.0604, abs=1e-9)


def test_why_this_needed_a_gate_and_not_a_formula_fix():
    """Негативный результат, сохранённый нарочно: на ЭТОЙ ленте лишний вызов
    цену не двигал, поэтому «просто убрать лишний вызов» выглядело
    косметикой.

    Выравнивание нормирует расстояние ровно у той пары, которую осматривает,
    так что повторный вызов на ней даёт сдвиг ноль. Вред появляется только
    когда между вызовами меняется ШАГ, а его меняет расписание супервизора:
    на штормовом окне 01:00 grid_step=302, 02:00 -> 304, 03:00 -> 310, и обе
    просадки ступени считаются из этих чисел на бумаге (-0.02 и -0.06).
    Поэтому воспроизвести дефект одной лентой нельзя, и тест стережёт ВОРОТА,
    а не цену."""
    engine, _ = _run_counting_alignments(SCENE)
    assert [p.lvl for p in engine.pending_stops] == [2]

# --------------------------------------------------------------------------
# ВТОРОЙ вызов советника - logic_handler.mqh:226-234, ветка final else.
# Питон до 18.08.2026 выравнивал ПРЯМО в момент залива отложенной, безусловно
# (tick_core._process_pending_fills). Советник так не может: ступень
# заливается У БРОКЕРА, между его тиками, и он этого не видит. Он узнаёт
# позже, по защёлке _last_order_stop_count - числу отложенных на момент
# ПРОШЛОГО выравнивания, - и только на тике, где он ничего не долил и где не
# сработал ct-таймер, и только если самый глубокий член слоя к тому времени
# НАЛИТ.
# --------------------------------------------------------------------------

# Гэп на 401 пункт сажает ТРИ ступени (lvl 2/3/4). Тик 3 поднимает ask до
# 1.0612 и заливает самую глубокую (lvl 4); две остаются. Дальше холостые
# тики. Затем ask 1.0712 заливает вторую (lvl 3), и снова холостые.
FILL_SCENE = _ticks([(1.0999, 1.1001), (1.0598, 1.0600), (1.0610, 1.0612),
                     (1.0625, 1.0627), (1.0625, 1.0627), (1.0625, 1.0627),
                     (1.0710, 1.0712), (1.0710, 1.0712), (1.0710, 1.0712)])


def _run_fill_scene(upto):
    engine = _engine(gap_max_order_stop=3)
    calls = []
    original = engine._align_pending_stops

    def spy(time):
        calls.append(time)
        return original(time)

    engine._align_pending_stops = spy
    engine.run(FILL_SCENE.iloc[:upto])
    return engine, calls


def test_fill_scene_control():
    """Контроль сцены: без него тесты ниже могли бы «проходить» просто
    потому, что ступени не залились."""
    engine, _ = _run_fill_scene(3)
    assert [o.lvl for o in engine.orders] == [1, 4]        # lvl 4 залилась
    assert [p.lvl for p in engine.pending_stops] == [2, 3]  # две остались


def test_a_venue_fill_does_not_align_on_the_fill_tick():
    """T-085: на тике залива выравнивания НЕТ. До 18.08 оно было здесь, и
    именно оно двигало ступень №2 на штормовом окне в 03:04:21, где советник
    её не двигал."""
    engine, calls = _run_fill_scene(3)
    assert calls == []
    assert engine._last_order_stop_count == 0
    assert [round(p.price, 4) for p in engine.pending_stops] == [1.0809, 1.0709]


def test_the_idle_branch_aligns_once_and_the_latch_holds_it():
    """Выравнивание приходит ПОЗЖЕ, на холостом тике, ровно один раз -
    дальше его держит защёлка."""
    engine, calls = _run_fill_scene(5)
    assert len(calls) == 1
    assert engine._last_order_stop_count == 2
    assert [round(p.price, 4) for p in engine.pending_stops] == [1.0812, 1.0712]
    engine6, calls6 = _run_fill_scene(6)
    assert len(calls6) == 1, "защёлка обязана держать повтор на следующем тике"


def test_the_latch_is_a_difference_not_a_once_only_flag():
    """Второй залив снова открывает ворота: условие советника - число
    отложенных ИЗМЕНИЛОСЬ с прошлого выравнивания, а не «выравнивали ли уже».
    Ступень lvl 3 заливается на седьмом тике, и на восьмом идёт ВТОРОЕ
    выравнивание, после которого защёлка становится 1."""
    engine7, calls7 = _run_fill_scene(7)
    assert len(calls7) == 1 and engine7._last_order_stop_count == 2
    engine8, calls8 = _run_fill_scene(8)
    assert len(calls8) == 2
    assert engine8._last_order_stop_count == 1
    engine9, calls9 = _run_fill_scene(9)
    assert len(calls9) == 2, "и снова держит"


def test_the_latch_belongs_to_the_engine_not_to_a_basket():
    """reset_vars() (logic_handler.mqh:1200) защёлку НЕ трогает - она живёт у
    обработчика стороны сквозь закрытия корзин. Здесь это проверяется как
    свойство порта: величина является атрибутом движка и создаётся в
    конструкторе, а не заводится по ходу цикла."""
    engine = _engine()
    assert engine._last_order_stop_count == 0
