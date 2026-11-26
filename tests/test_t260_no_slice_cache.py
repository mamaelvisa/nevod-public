# -*- coding: utf-8 -*-
"""Срез покрывающего окна не обязан оставлять на диске свой parquet.

ИНЦИДЕНТ 08.09.2026: марафон дневных стартов за час положил на ферму 470 срезов по
334 МБ и довёл /data до 100 процентов - тома, заполненного до нуля, этот проект уже
терял (T-250, контроллер погасил логический том). Материализация среза окупается,
когда окон десяток, и смертельна, когда их тысяча.

Проверяется обе стороны клапана и то, ради чего он вообще допустим: провенанс не
теряется молча - контрольная сумма честно называет ПОКРЫВАЮЩЕЕ окно и границы среза.
"""
import datetime as dt
import os
import sys

import pandas as pd
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from python_bridge import tick_cache                            # noqa: E402


def _wide(tmp_path, symbol="TSTSYM"):
    """Покрывающее окно на диске - то, из чего режут все подокна."""
    a = dt.datetime(2022, 6, 1)
    b = dt.datetime(2022, 6, 30)
    n = 24 * 29 + 1
    df = pd.DataFrame({
        "time": pd.date_range(a, b, periods=n),
        "bid": [1.1 + i * 1e-5 for i in range(n)],
        "ask": [1.1002 + i * 1e-5 for i in range(n)],
    })
    path = tick_cache._cache_path(symbol, a, b, str(tmp_path))
    df.to_parquet(path, index=False)
    return symbol, a, b, path


def test_slice_writes_no_file_under_the_valve(tmp_path, monkeypatch):
    symbol, a, b, wide = _wide(tmp_path)
    monkeypatch.setenv(tick_cache.NO_SLICE_CACHE_ENV, "1")
    sub_a, sub_b = dt.datetime(2022, 6, 10), dt.datetime(2022, 6, 20)
    before = set(os.listdir(str(tmp_path)))
    df = tick_cache.load_or_fetch(symbol, sub_a, sub_b, cache_dir=str(tmp_path), require_cache=True)
    after = set(os.listdir(str(tmp_path)))
    assert not (after - before), "под клапаном срез не оставляет НИ ОДНОГО нового файла: %s" % (after - before)
    assert len(df) > 0 and df["time"].min() >= sub_a and df["time"].max() <= sub_b


def test_without_the_valve_the_slice_is_materialized(tmp_path, monkeypatch):
    """Вторая сторона решения: по умолчанию поведение прежнее - иначе повторные
    попадания снова стали бы читать широкое окно целиком."""
    symbol, a, b, wide = _wide(tmp_path)
    monkeypatch.delenv(tick_cache.NO_SLICE_CACHE_ENV, raising=False)
    sub_a, sub_b = dt.datetime(2022, 6, 10), dt.datetime(2022, 6, 20)
    tick_cache.load_or_fetch(symbol, sub_a, sub_b, cache_dir=str(tmp_path), require_cache=True)
    assert os.path.exists(tick_cache._cache_path(symbol, sub_a, sub_b, str(tmp_path)))


def test_slice_numbers_are_identical_with_and_without_the_valve(tmp_path, monkeypatch):
    """Клапан обязан менять только ФАЙЛЫ, а не числа."""
    symbol, a, b, wide = _wide(tmp_path)
    sub_a, sub_b = dt.datetime(2022, 6, 10), dt.datetime(2022, 6, 20)
    monkeypatch.setenv(tick_cache.NO_SLICE_CACHE_ENV, "1")
    d1 = tick_cache.load_or_fetch(symbol, sub_a, sub_b, cache_dir=str(tmp_path), require_cache=True)
    monkeypatch.delenv(tick_cache.NO_SLICE_CACHE_ENV, raising=False)
    d2 = tick_cache.load_or_fetch(symbol, sub_a, sub_b, cache_dir=str(tmp_path), require_cache=True)
    assert list(d1["bid"]) == list(d2["bid"]) and list(d1["ask"]) == list(d2["ask"])
    assert list(d1["time"]) == list(d2["time"])


def test_provenance_names_the_covering_window_instead_of_going_silent(tmp_path, monkeypatch):
    """Молчаливое None здесь было бы потерей провенанса ровно там, где он нужен."""
    symbol, a, b, wide = _wide(tmp_path)
    sub_a, sub_b = dt.datetime(2022, 6, 10), dt.datetime(2022, 6, 20)
    monkeypatch.setenv(tick_cache.NO_SLICE_CACHE_ENV, "1")
    tick_cache.load_or_fetch(symbol, sub_a, sub_b, cache_dir=str(tmp_path), require_cache=True)
    got = tick_cache.window_checksum(symbol, sub_a, sub_b, cache_dir=str(tmp_path))
    assert got and got.startswith("covering:"), got
    assert "2022-06-10..2022-06-20" in got
    exact = tick_cache.window_checksum_of_path(wide)
    assert exact and exact in got, "сумма обязана быть суммой ПОКРЫВАЮЩИХ байтов"


def test_no_covering_window_still_returns_none(tmp_path, monkeypatch):
    """Нечего называть - значит None, а не выдумка."""
    monkeypatch.setenv(tick_cache.NO_SLICE_CACHE_ENV, "1")
    assert tick_cache.window_checksum("NOSUCH", dt.datetime(2022, 1, 1), dt.datetime(2022, 2, 1),
                                      cache_dir=str(tmp_path)) is None
