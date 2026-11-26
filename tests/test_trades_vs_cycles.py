# -*- coding: utf-8 -*-
"""T-092: `trades` у питона и у MT5 - РАЗНЫЕ величины под одним именем.

Питоновский `trades` (report._basic_stats) считает закрытые ЦИКЛЫ СЕТКИ,
корзины. У MT5 одноимённая метрика - `STAT_TRADES`, то есть ПОЗИЦИИ
(logic/bridge/bridge_result.mqh:37). На штормовом окне это 3115 против 5946,
почти вдвое.

Имя `trades` СОХРАНЕНО намеренно - на нём стоят SQL-колонка каталога, целевые
функции, отсев мёртвых испытаний и все уже посчитанные карточки. Разведение
сделано добавлением `cycles` с тем же значением и однозначным именем, плюс
подписью в КАЖДОМ месте, где обе стороны показаны рядом.

Тесты держат ровно это: величина существует под обоими именами и они не
расходятся; и перепись мест показа - сценарий, где кто-то снова напечатает
питоновский `trades` вплотную к тестерскому без подписи, роняет набор.
"""

import io
import os
import re

import pandas as pd
import pytest

from python_bridge.engine.fills import ExecutionDelayModel
from python_bridge.engine.settings import EngineSettings
from python_bridge.engine.tick_core import TickGridEngine
from python_bridge.report import _basic_stats

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PIP = 0.0001
CONTRACT = 100_000.0
T0 = pd.Timestamp("2025-01-01 00:00:00")

# Файлы, которые показывают обе стороны рядом. У каждого - маркер подписи,
# который обязан присутствовать. Новое такое место добавляется сюда вместе с
# подписью; забытая подпись роняет тест.
_SIDE_BY_SIDE = {
    "scripts/verify_asymmetric_expansion.py": ("корзины", "позиции"),
    "scripts/trace_run.py": ("py-корз",),
    "scripts/t041_smoke.py": ("позиции",),
}


def _cycles(n_closed):
    """Достаточно циклов, чтобы _basic_stats не ушёл в ветку n == 0."""
    eng = TickGridEngine(
        EngineSettings(lots=0.01, grid_step=100, take_proffit=50,
                       take_proffit_level1=0, multi_lots_level1=2,
                       multi_lots_factor=1.4, multi_lots_level2=0, max_lot=0.0,
                       mult_stop=0, max_open_orders=10, vol_candle_max_size=0,
                       max_spread=5),
        pip_size=PIP, contract_size=CONTRACT, is_buy=True,
        delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1))
    rows = []
    price = 1.1000
    for _ in range(n_closed):
        rows.append((price - 0.0001, price + 0.0001))          # открытие
        price += 0.0060                                        # уход к тейку
        rows.append((price - 0.0001, price + 0.0001))
    return eng.run(_ticks(rows))


def _ticks(rows):
    return pd.DataFrame(
        [(T0 + pd.Timedelta(seconds=i), b, a) for i, (b, a) in enumerate(rows)],
        columns=["time", "bid", "ask"])


def test_cycles_is_emitted_next_to_trades_and_agrees():
    """Однозначное имя существует и несёт ТО ЖЕ число - иначе разведение
    создало бы третью версию правды вместо того, чтобы убрать двусмысленность."""
    cycles = _cycles(3)
    stats = _basic_stats(cycles)
    assert stats["trades"] > 0, "сцена не закрыла ни одной корзины"
    assert stats["cycles"] == stats["trades"]


def test_cycles_exists_on_the_empty_path_too():
    """Ветка n == 0 возвращает укороченный словарь - раньше в нём был только
    `trades`, и потребитель, перешедший на `cycles`, получил бы KeyError
    ровно на мёртвом испытании, то есть в самом частом случае."""
    stats = _basic_stats([])
    assert stats == {"trades": 0, "cycles": 0}


@pytest.mark.parametrize("path,markers", sorted(_SIDE_BY_SIDE.items()))
def test_side_by_side_displays_say_what_they_count(path, markers):
    """Перепись мест, где питоновская и тестерская величины видны рядом:
    каждое обязано подписывать, что именно считает. Ловушка не в числах, а в
    том, что читатель вычитает одно из другого."""
    src = io.open(os.path.join(ROOT, path), encoding="utf-8").read()
    for marker in markers:
        assert marker in src, (
            f"{path}: пропала подпись «{marker}» - питоновские КОРЗИНЫ снова "
            f"показаны как tester trades (T-092)")


def test_no_unlabelled_python_trades_next_to_mt5():
    """Негативный двойник переписи: ищем печать питоновского `trades` в тех же
    файлах, где печатается тестерский, БЕЗ слова-подписи в той же строке.
    Тест обязан уметь провалиться - проверено тем, что маркеры выше вынесены
    в данные и их удаление роняет предыдущий тест."""
    for path in _SIDE_BY_SIDE:
        src = io.open(os.path.join(ROOT, path), encoding="utf-8").read()
        for line in src.splitlines():
            if "trades=" not in line or line.lstrip().startswith("#"):
                continue
            labelled = any(w in line for w in ("позиции", "корз", "cycles"))
            assert labelled, f"{path}: неподписанная печать trades: {line.strip()}"
