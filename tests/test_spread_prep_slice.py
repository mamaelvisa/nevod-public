# -*- coding: utf-8 -*-
"""Срез общей ленты НЕ строит общий слой спреда - он считает в памяти, байт в байт тем же.

МЕХАНИЗМ, НАЙДЕННЫЙ 13.09 АГЕНТАМИ И ПОДТВЕРЖДЁННЫЙ ФЕРМОЙ. После T-281 лента приходит
СРЕЗОМ memmap покрывающего окна, и срез несёт .filename РОДИТЕЛЯ. prepare_spread_arrays
адресовала слой sp_* по этому имени, а сверяла только по ДЛИНЕ: окно другой длины
отвергало полный слой и перестраивало его под общим замком, публикуя файл длины среза
поверх общего пути. Слой стал очередью перезаписей: 35 воркеров из 46 ждали её, /data
терял 2.5 ГБ за 20 с, а построенный на полную ленту слой AUDCAD (1 061 545 448 байт) был
ужат до 437 249 392 - это и есть число, по которому механизм узнан.

Здесь приколочены три вещи:
* срез идёт в память, а не в файл: после вызова на срезе нет ни tmp, ни lock, ни слоя;
* байты те же: результат среза равен срезу результата, посчитанного по целому файлу;
* целый файл по-прежнему строит слой один раз и отдаёт его повторно (старый путь жив).
"""
import glob
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from python_bridge.engine import spread_prep as sp                # noqa: E402


def _tape(tmp_path, n):
    base = tmp_path / "EURUSD_2022-06-01_2026-07-15_abc.parquet"
    bids = np.linspace(1.0, 1.1, n).astype(np.float64)
    asks = bids + 0.0002
    np.save(str(base) + ".bid.npy", bids)
    np.save(str(base) + ".ask.npy", asks)
    b = np.load(str(base) + ".bid.npy", mmap_mode="r")
    a = np.load(str(base) + ".ask.npy", mmap_mode="r")
    return str(base), b, a


def _args():
    return dict(pad_pips=0.3, pip_size=0.0001, force_max=False, max_spread=50.0,
                bit_mult=10, point_size=0.00001)


def test_slice_computes_in_memory_and_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(sp, "_MIN_DISK_LEN", 10)
    base, b, a = _tape(tmp_path, 5000)
    lo, hi = 1000, 3000
    sb, sa = b[lo:hi], a[lo:hi]
    assert getattr(sb, "filename", None), "срез memmap обязан нести filename родителя - иначе тест не о том"
    out_b, out_a = sp.prepare_spread_arrays(sb, sa, **_args())
    assert len(out_b) == hi - lo
    leftovers = glob.glob(str(tmp_path / "*.sp_*")) + glob.glob(str(tmp_path / "*.tmp")) \
        + glob.glob(str(tmp_path / "*.lock"))
    assert leftovers == [], "срез снова строит общий слой: %s" % leftovers


def test_slice_bytes_equal_the_full_build(tmp_path, monkeypatch):
    monkeypatch.setattr(sp, "_MIN_DISK_LEN", 10)
    base, b, a = _tape(tmp_path, 5000)
    full_b, full_a = sp.prepare_spread_arrays(b, a, **_args())       # целый файл: строит слой
    lo, hi = 1000, 3000
    sl_b, sl_a = sp.prepare_spread_arrays(b[lo:hi], a[lo:hi], **_args())
    assert np.array_equal(np.asarray(sl_b), np.asarray(full_b)[lo:hi])
    assert np.array_equal(np.asarray(sl_a), np.asarray(full_a)[lo:hi])


def test_whole_file_still_builds_once_and_reuses(tmp_path, monkeypatch):
    monkeypatch.setattr(sp, "_MIN_DISK_LEN", 10)
    base, b, a = _tape(tmp_path, 5000)
    sp.prepare_spread_arrays(b, a, **_args())
    layers = sorted(glob.glob(str(tmp_path / "*.sp_*.npy")))
    assert len(layers) == 2, layers
    stamps = [os.path.getmtime(p) for p in layers]
    sp.prepare_spread_arrays(b, a, **_args())
    assert [os.path.getmtime(p) for p in layers] == stamps, "целый файл перестроил готовый слой"
    assert os.path.getsize(layers[0]) == os.path.getsize(str(base) + ".bid.npy")
