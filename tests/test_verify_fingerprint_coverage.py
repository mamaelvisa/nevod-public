# -*- coding: utf-8 -*-
"""T-071: отпечаток сверки обязан говорить о ПОКРЫТИИ, а не о намерении.

ПОЧЕМУ НЕ СВЕРКА ЗНАЧЕНИЙ. Обе стороны verify_catalog_run читают ОДИН объект
cfg, поэтому сравнение поля-в-поле сошлось бы всегда и не доказывало бы ничего -
это прибор, умеющий только подтвердить. Ломались сверки иначе: полем, которое
ВИДИТ одна сторона и НЕ ВИДИТ другая. Питон получает только TUNABLE_FIELDS
(вызов run_one_trial), тестер видит cfg целиком - через эмиссию входов и через
расписание, которое precompute строит из того же объекта.

СЧЁТ, РАДИ КОТОРОГО ПРОВЕРКА ЗАВЕДЕНА: четыре сверки за восемь дней сломались
настройкой, а не движком, и каждый следующий инструмент не ловил следующую
поломку. Отпечаток честно печатал grace_days 21, будучи прав про ОТПРАВЛЕННОЕ и
слеп к ПРОЧИТАННОМУ.
"""
from __future__ import annotations

import importlib.util
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.config import SupervisorConfig, TUNABLE_FIELDS  # noqa: E402

# T-087: стережёт сверку с MT5: два теста стояли красными СУТКИ с коммита 8213952.
pytestmark = pytest.mark.guard


def _vcr():
    spec = importlib.util.spec_from_file_location(
        "vcr_under_test", os.path.join(ROOT, "scripts", "verify_catalog_run.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_a_clean_config_loses_nothing():
    """Опора. Без неё «поймало поле» ниже могло бы означать, что предикат
    считает потерянным что угодно."""
    cfg = SupervisorConfig(symbol="XAUUSD", timeframe="H1")
    assert _vcr()._fields_lost_on_python_side(cfg) == {}


def test_a_field_outside_tunable_fields_is_caught():
    """use_probe - единственное такое поле, которое реально несут карточки.
    Сегодня оно спит: из 17 423 карточек True нет ни в одной, и умолчание тоже
    False. Проверка обязана сработать в день, когда его поставят."""
    cfg = SupervisorConfig(symbol="XAUUSD", timeframe="H1")
    cfg.use_probe = True
    lost = _vcr()._fields_lost_on_python_side(cfg)
    assert "use_probe" in lost
    assert lost["use_probe"] == (True, False)


def test_tunable_fields_are_never_reported_lost():
    """Поле из TUNABLE_FIELDS доезжает до питона по построению - объявить его
    потерянным значило бы отказывать на здоровых прогонах, а отказ, кричащий
    зря, отключают через неделю."""
    cfg = SupervisorConfig(symbol="XAUUSD", timeframe="H1")
    changed = []
    for f in ("grid_step_base_pips_buy", "take_proffit_base_pips_sell",
              "use_adx_gate", "vol_candle_max_size"):
        assert f in TUNABLE_FIELDS
        cur = getattr(cfg, f)
        setattr(cfg, f, (not cur) if isinstance(cur, bool) else (cur or 0) + 7)
        changed.append(f)
    lost = _vcr()._fields_lost_on_python_side(cfg)
    assert not (set(changed) & set(lost)), f"здоровые поля объявлены потерянными: {lost}"


def test_symbol_and_timeframe_are_not_divergences():
    """Они не поля конфига в этом смысле - их задаёт вызов, обе стороны берут
    одно значение. Иначе проверка отказывала бы на КАЖДОМ прогоне не по
    опорному символу, то есть ровно там, где сверка и нужна."""
    cfg = SupervisorConfig(symbol="GBPJPY", timeframe="H1")
    assert _vcr()._fields_lost_on_python_side(cfg) == {}


def test_the_three_shared_numbers_come_from_one_place():
    """leverage/model/max_spread были набраны ДВАЖДЫ: в run_params, который
    печатает отпечаток, и литералами в вызове run_backtest_pass. Правка одного
    оставила бы отпечаток печатать старое. Проверяется текстом, потому что
    проверять тут больше нечем - предмет в том, что второго литерала НЕТ."""
    import io
    src = io.open(os.path.join(ROOT, "scripts", "verify_catalog_run.py"),
                  encoding="utf-8").read()
    # Якорь - ИМЯ ВЫЗОВА, а не строка присваивания целиком. 15.08 в неё
    # вклинилось `{} if args.python_only else`, оба теста этого файла
    # покраснели и простояли красными сутки: тестов 2116, и ни один не
    # гоняется на коммите. Тест обязан пинить ПРЕДМЕТ (в вызове нет
    # литералов), а не случайный префикс.
    call = src[src.index("run_backtest_pass("):]
    call = call[:call.index(")\n    finally:")]
    for bad in ("leverage=500", "model=4", "max_spread=50"):
        assert bad not in call, f"в вызове снова литерал {bad} вместо run_params"
    for good in ('run_params["leverage"]', 'run_params["model"]',
                 'run_params["max_spread_tester"]'):
        assert good in call, f"вызов не читает {good}"


def test_the_emitted_geometry_is_printed_before_dispatch():
    """T-041 нашли только по логу агента ПОСЛЕ прохода. Таблица геометрии
    обязана печататься ДО отправки - иначе оператор снова узнает, чем считал,
    задним числом."""
    import io
    src = io.open(os.path.join(ROOT, "scripts", "verify_catalog_run.py"),
                  encoding="utf-8").read()
    i_table = src.index("ГЕОМЕТРИЯ, КОТОРАЯ УЕДЕТ В СОВЕТНИК")
    i_dispatch = src.index("run_backtest_pass(")
    assert i_table < i_dispatch
    for ea in ("GridStep", "TakeProffit", "Mult", "MultStop", "MaxLotCoef"):
        assert f'"{ea}"' in src or f"'{ea}'" in src
