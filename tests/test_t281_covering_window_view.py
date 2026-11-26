# -*- coding: utf-8 -*-
"""Подокно отдаётся ВИДОМ на сайдкары покрывающего окна, а не копией.

T-281. Клапан --no-slice-cache (08.09) снял дисковую цену среза и молча заменил её
ценой памяти: точного файла окна нет, загрузчик уходил в pandas-фрейм ПОКРЫВАЮЩЕГО окна
и делал маску - две полные копии подряд, приватные у каждого воркера. Замер 12.09 на
живой кампании: 7 251 МБ приватных в среднем против 8.8 МБ файловых страниц.

Здесь приколочены обе половины правки, и вторая важнее первой:
* ЧИСЛА ТЕ ЖЕ - срез по searchsorted воспроизводит включающие границы старой маски;
* ЭТО ВИД - массивы остаются подложенными файлом (np.memmap в основании), то есть
  страницы общие на машину. Замер на ферме подтверждает это снаружи, но снаружи он
  меряется раз в кампанию, а тест - каждый коммит.
"""
import os
import sys

import numpy as np
import pandas as pd
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from python_bridge import tick_cache                           # noqa: E402


def _make_covering(tmp_path, symbol="TESTFX", n=5000):
    """Покрывающее окно с сайдкарами - ровно то, что кладёт load_or_fetch_mmap."""
    t0 = pd.Timestamp("2022-01-01")
    times = pd.date_range(t0, periods=n, freq="1min")
    df = pd.DataFrame({"time": times,
                       "bid": np.arange(n, dtype=np.float64) * 0.001 + 1.0,
                       "ask": np.arange(n, dtype=np.float64) * 0.001 + 1.0002})
    path = tick_cache._cache_path(symbol, times[0].to_pydatetime(),
                                  times[-1].to_pydatetime(), str(tmp_path))
    df.to_parquet(path, index=False)
    for suffix, col in tick_cache._SIDECARS:
        arr = df[col].values if col == "time" else df[col].to_numpy()
        np.save(path + suffix, arr, allow_pickle=False)
    return df, path


def _is_file_backed(arr) -> bool:
    """Массив лежит на файле, а не в анонимной памяти - ради этого всё и делается."""
    base = arr
    while base is not None:
        if isinstance(base, np.memmap):
            return True
        base = getattr(base, "base", None)
    return False


def test_subwindow_is_a_view_not_a_copy(tmp_path, monkeypatch):
    df, _ = _make_covering(tmp_path)
    monkeypatch.setenv("NEVOD_NO_SLICE_CACHE", "1")
    lo = df["time"].iloc[1000].to_pydatetime()
    hi = df["time"].iloc[2000].to_pydatetime()
    got = tick_cache.load_or_fetch_mmap("TESTFX", lo, hi, cache_dir=str(tmp_path),
                                        require_cache=True)
    assert _is_file_backed(got["time"].values), "лента снова приватная копия - смысл правки потерян"
    assert _is_file_backed(got["bid"].values) and _is_file_backed(got["ask"].values)


def test_slice_reproduces_the_old_mask_exactly(tmp_path, monkeypatch):
    """Границы включающие с обеих сторон - как у булевой маски, которую заменяем."""
    df, _ = _make_covering(tmp_path)
    monkeypatch.setenv("NEVOD_NO_SLICE_CACHE", "1")
    lo = df["time"].iloc[1000].to_pydatetime()
    hi = df["time"].iloc[2000].to_pydatetime()
    got = tick_cache.load_or_fetch_mmap("TESTFX", lo, hi, cache_dir=str(tmp_path),
                                        require_cache=True)
    want = df[(df["time"] >= lo) & (df["time"] <= hi)].reset_index(drop=True)
    assert len(got["time"].values) == len(want) == 1001, (len(got["time"].values), len(want))
    assert np.array_equal(np.asarray(got["time"].values), want["time"].values)
    assert np.array_equal(np.asarray(got["bid"].values), want["bid"].to_numpy())
    assert np.array_equal(np.asarray(got["ask"].values), want["ask"].to_numpy())


def test_bounds_land_between_ticks(tmp_path, monkeypatch):
    """Граница, не совпавшая ни с одним тиком, не должна ни терять, ни добавлять."""
    df, _ = _make_covering(tmp_path)
    monkeypatch.setenv("NEVOD_NO_SLICE_CACHE", "1")
    lo = (df["time"].iloc[1000] + pd.Timedelta(seconds=30)).to_pydatetime()
    hi = (df["time"].iloc[2000] + pd.Timedelta(seconds=30)).to_pydatetime()
    got = tick_cache.load_or_fetch_mmap("TESTFX", lo, hi, cache_dir=str(tmp_path),
                                        require_cache=True)
    want = df[(df["time"] >= lo) & (df["time"] <= hi)].reset_index(drop=True)
    assert len(got["time"].values) == len(want), (len(got["time"].values), len(want))
    assert np.array_equal(np.asarray(got["time"].values), want["time"].values)


def test_view_is_the_default_now_not_only_in_campaigns(tmp_path, monkeypatch):
    """РАСШИРЕНО 13.09: вид берётся всегда, а не только под клапаном кампаний."""
    df, _ = _make_covering(tmp_path)
    monkeypatch.delenv("NEVOD_NO_SLICE_CACHE", raising=False)
    monkeypatch.delenv("NEVOD_FORCE_SLICE_CACHE", raising=False)
    lo = df["time"].iloc[1000].to_pydatetime()
    hi = df["time"].iloc[2000].to_pydatetime()
    got = tick_cache.load_or_fetch_mmap("TESTFX", lo, hi, cache_dir=str(tmp_path),
                                        require_cache=True)
    want = df[(df["time"] >= lo) & (df["time"] <= hi)].reset_index(drop=True)
    assert np.array_equal(np.asarray(got["bid"].values), want["bid"].to_numpy())
    assert _is_file_backed(got["bid"].values), "вид не взялся в общем случае"
    # и точного файла окна при этом НЕ появилось - в том и экономия диска
    exact = tick_cache._cache_path("TESTFX", lo, hi, str(tmp_path))
    assert not os.path.exists(exact), "материализация вернулась - диск снова платит"


def test_force_valve_brings_the_old_materializing_path_back(tmp_path, monkeypatch):
    """Клапан для тех, кому нужен именно точный файл окна и сильный провенанс."""
    df, _ = _make_covering(tmp_path)
    monkeypatch.delenv("NEVOD_NO_SLICE_CACHE", raising=False)
    monkeypatch.setenv("NEVOD_FORCE_SLICE_CACHE", "1")
    lo = df["time"].iloc[1000].to_pydatetime()
    hi = df["time"].iloc[2000].to_pydatetime()
    got = tick_cache.load_or_fetch_mmap("TESTFX", lo, hi, cache_dir=str(tmp_path),
                                        require_cache=True)
    want = df[(df["time"] >= lo) & (df["time"] <= hi)].reset_index(drop=True)
    assert np.array_equal(np.asarray(got["bid"].values), want["bid"].to_numpy())
    exact = tick_cache._cache_path("TESTFX", lo, hi, str(tmp_path))
    assert os.path.exists(exact), "клапан не вернул материализацию"


def test_no_sidecars_on_the_covering_window_means_old_path(tmp_path, monkeypatch):
    """Нет сайдкаров у покрывающего - молча старым путём, а не падением."""
    df, path = _make_covering(tmp_path)
    for suffix, _col in tick_cache._SIDECARS:
        os.remove(path + suffix)
    monkeypatch.setenv("NEVOD_NO_SLICE_CACHE", "1")
    lo = df["time"].iloc[1000].to_pydatetime()
    hi = df["time"].iloc[2000].to_pydatetime()
    got = tick_cache.load_or_fetch_mmap("TESTFX", lo, hi, cache_dir=str(tmp_path),
                                        require_cache=True)
    want = df[(df["time"] >= lo) & (df["time"] <= hi)].reset_index(drop=True)
    assert np.array_equal(np.asarray(got["bid"].values), want["bid"].to_numpy())


def test_view_helper_refuses_an_empty_range(tmp_path):
    df, _ = _make_covering(tmp_path)
    after = (df["time"].iloc[-1] + pd.Timedelta(days=5)).to_pydatetime()
    later = (df["time"].iloc[-1] + pd.Timedelta(days=6)).to_pydatetime()
    assert tick_cache._covering_window_view("TESTFX", after, later, str(tmp_path)) is None
