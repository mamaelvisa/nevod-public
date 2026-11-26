"""T-084: перестройка лестницы op_stop делит живые ступени ПО ГЛУБИНЕ.

logic_handler.mqh:395-431. Советник берёт самый глубокий НАЛИТЫЙ ордер
(`LIST_LAST_INDEX_OF(..., item.is_order())`) и делит по нему:

* ступени ГЛУБЖЕ него - это текущая лестница. `generate_list_order_for_open`
  пересобирает их, а `LIST_JOIN ... left.lvl == right.lvl` перенаводит ТЕ ЖЕ
  тикеты (`order_operation_type_update`). Номера переиспользуются;
* ступени МЕЛЬЧЕ него в джойн не попадают вовсе и остаются висеть нетронутыми.
  И считаются: стартовый уровень у советника это `orders_count.all() + 1` по
  членам ДО самого глубокого налитого включительно.

ЧЕМ ЭТО ДОКАЗАНО НА ЖИВОМ ЛОГЕ (CORE_LOG.md, записи от 16.08.2026; XAUUSD
2026-01-01..2026-01-20, конфиг 73730c78, корзина SELL от 01:36:29):

    03:04:07  order modified [#355 sell stop 0.08 XAUUSD at 4411.13]
    03:04:07  order modified [#168 sell stop 0.02 XAUUSD at 4358.26]

Две отложенные в рынке ОДНОВРЕМЕННО. #168 - ступень первого гэпа (01:37:41),
к тому моменту уже МЕЛЬЧЕ тринадцати налитых колен, поэтому и уцелела; она
доживает до `order canceled due end of test` 2026-02-09.

ПОПРАВКА К ПЕРВОЙ РЕДАКЦИИ ЭТОГО ФАЙЛА, и она поучительна. Тест был написан
16.08 до починки и требовал, чтобы уцелела ЛЮБАЯ прежняя ступень: сцена из
трёх тиков ждала `[2, 3]`. Это была МОЯ модель («не выбрасывать»), а не модель
советника: в той сцене ступень оставалась самой глубокой, то есть как раз
принадлежала перестраиваемой лестнице, и советник переписал бы её на месте.
Починка с тестом не согласилась - и права была починка. Сцена исправлена:
между двумя гэпами теперь есть рыночная доливка ГЛУБЖЕ ступени, ровно как в
штормовом окне.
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
        gap_control="op_stop", max_spread=5,
        # по одной ступени на гэп: разбирается поведение ПЕРЕСТРОЙКИ, а не
        # геометрия самой лестницы (её стережёт test_op_stop_gap.py)
        gap_max_order_stop=1,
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


# Корзина BUY тонет вниз. Колено 1 по 1.1001; провал на 401 пункт - гэп,
# ступень lvl 2 садится на якорь ask+9 пипсов = 1.0609 (цена ВЫШЕ рынка:
# корзина BUY тонет вниз, ступень ждёт возврата цены вверх).
FIRST_GAP = _ticks([(1.0999, 1.1001), (1.0598, 1.0600)])

# ...дальше обычная доливка на 105 пипсов (больше шага 100, но меньше шага +
# GapMinPips 10, то есть НЕ гэп) открывает колено ГЛУБЖЕ ступени - и только
# теперь ступень становится «мелкой». Затем второй гэп.
STORM_SHAPE = _ticks([(1.0999, 1.1001), (1.0598, 1.0600),
                      (1.0502, 1.0504), (1.0092, 1.0094)])

# А здесь второй гэп приходит, пока ступень ещё САМАЯ ГЛУБОКАЯ: она
# принадлежит перестраиваемой лестнице, и советник переписал бы её на месте.
OWN_LADDER_REBUILD = _ticks([(1.0999, 1.1001), (1.0598, 1.0600),
                             (1.0198, 1.0200)])


def test_first_gap_leaves_one_unfilled_rung():
    """Контроль сцены: без него тесты ниже могли бы «проходить» просто потому,
    что первого гэпа не случилось."""
    engine = _engine()
    engine.run(FIRST_GAP)
    assert [p.lvl for p in engine.pending_stops] == [2]
    assert engine.pending_stops[0].price == pytest.approx(1.0609, abs=1e-9)
    assert len(engine.orders) == 1


def test_rung_shallower_than_the_deepest_fill_survives_the_rebuild():
    """Форма штормового окна: ступень пережила перестройку и осталась на своей
    цене, а новая лестница начала считать ПОСЛЕ неё."""
    engine = _engine()
    engine.run(STORM_SHAPE)
    assert [o.lvl for o in engine.orders] == [1, 3]
    assert [p.lvl for p in engine.pending_stops] == [2, 4]
    # 1.0604, а не исходные 1.0609: выравнивание после доливки ГЛУБЖЕ ступени -
    # единственный раз, когда ворота советника открыты (T-085)
    assert engine.pending_stops[0].price == pytest.approx(1.0604, abs=1e-9)


def test_the_surviving_rung_keeps_occupying_a_slot():
    """То, ради чего дефект вообще стоит денег. Четыре объекта под потолком, а
    не три: у советника после второго гэпа налитых два и отложенных две.
    До починки здесь было 3 - и это лишнее место в штормовом окне стало
    шестнадцатым коленом при max_open_orders=15."""
    engine = _engine()
    engine.run(STORM_SHAPE)
    assert engine._all_order_count() == 4


def test_rebuilding_its_own_ladder_reuses_the_number():
    """Вторая половина той же правки. Пока ступень остаётся самой глубокой,
    она принадлежит перестраиваемой лестнице: советник перенаводит ТОТ ЖЕ
    тикет (order_operation_type_update), номер не растёт. До починки
    `_next_level()` выдавал здесь 3 - ратчет из задачи #105, уводивший порт
    ОТ оригинала на каждой перестройке."""
    engine = _engine()
    engine.run(OWN_LADDER_REBUILD)
    assert [p.lvl for p in engine.pending_stops] == [2]
    assert engine._all_order_count() == 2
