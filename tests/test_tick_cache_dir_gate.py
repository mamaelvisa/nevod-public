# -*- coding: utf-8 -*-
"""КАТАЛОГ ЧУЖОЙ ЛЕНТЫ - ЭТО ПРЕДОХРАНИТЕЛЬ, А НЕ УДОБСТВО (22.09.2026).

Лента из другого источника (Dukascopy, выгрузка другого брокера) носит ТО ЖЕ
имя символа, что наша, но несёт другой спред, другую плотность тиков и другие
часы сервера. Импортированная в общий каталог, она ЗАТЁРЛА БЫ ленту
BrokerRа, на которой измерен весь корпус: import_csv_export адресует
запись по (символ, дата от, дата до) и о происхождении не знает ничего.

Замерено 22.09.2026: спред Dukascopy на мажорах шире нашего в 2.3-6 раз
(USDCAD 1.20 пипса против 0.20). То есть чужая лента - полигон ХУДШЕГО
СЛУЧАЯ, и тем более не должна подменять рабочую.

Здесь стережётся ровно две вещи:
  * БЕЗ переменной окружения каталог тот же, что был всегда;
  * С переменной он меняется, и обе ленты живут врозь.
"""
import importlib
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

pytestmark = pytest.mark.guard

ENV = "NEVOD_TICK_CACHE_DIR"


def _reload_without_env():
    old = os.environ.pop(ENV, None)
    try:
        import python_bridge.tick_cache as tc
        return importlib.reload(tc)._DEFAULT_CACHE_DIR
    finally:
        if old is not None:
            os.environ[ENV] = old


def test_default_is_unchanged_without_the_variable():
    """Главный тест: умолчание не сдвинулось. На этом каталоге весь корпус."""
    got = os.path.abspath(_reload_without_env())
    want = os.path.abspath(os.path.join(ROOT, "python_bridge", "..",
                                        "tick_cache"))
    assert got == want, (got, want)
    assert got.endswith("tick_cache"), got


def test_variable_moves_the_cache(tmp_path):
    """С переменной каталог другой - и это единственный способ не затереть."""
    alt = str(tmp_path / "tick_cache_duka")
    old = os.environ.get(ENV)
    os.environ[ENV] = alt
    try:
        import python_bridge.tick_cache as tc
        got = importlib.reload(tc)._DEFAULT_CACHE_DIR
        assert os.path.abspath(got) == os.path.abspath(alt), got
        assert "tick_cache_duka" in got
    finally:
        if old is None:
            os.environ.pop(ENV, None)
        else:
            os.environ[ENV] = old
        import python_bridge.tick_cache as tc
        importlib.reload(tc)


def test_empty_variable_falls_back_to_the_default():
    """Пустая строка - это НЕ каталог, и молча писать в корень нельзя."""
    old = os.environ.get(ENV)
    os.environ[ENV] = ""
    try:
        import python_bridge.tick_cache as tc
        got = importlib.reload(tc)._DEFAULT_CACHE_DIR
        assert got.endswith("tick_cache"), got
    finally:
        if old is None:
            os.environ.pop(ENV, None)
        else:
            os.environ[ENV] = old
        import python_bridge.tick_cache as tc
        importlib.reload(tc)
