# -*- coding: utf-8 -*-
"""Срез берёт ПОЛНЫЙ слой спреда по смещению, а не считает свой в оперативке.

ЗАЧЕМ (T-288, 14.09.2026). Разбор приватной памяти воркера по коду, сверенный с тремя
живыми замерами, дал модель "64 байта на тик плюс 165 МБ": она сходится с 3 540 МБ на
55.1 млн тиков, 4 855 на 77.1 млн и 3 694 на 58.0 млн в пределах 0.3%. Самая крупная
статья в этих 64 байтах - падёные bid и ask, по 16 байт на СТОРОНУ, всего 32 байта на
тик. Они приватные не по природе, а по адресации: после T-281 окно приходит СРЕЗОМ
покрывающей ленты, а общий слой sp_* адресуется только по ЦЕЛОМУ файлу и сверяется по
длине - поэтому срез отвергал готовый слой и считал свой в ОЗУ (spread_prep.py, ветка
13.09). На 55.1 млн тиков это 1 682 МБ на воркера, то есть 33 воркера на ферме вместо
возможных 50 при том же бюджете 119 ГБ.

ПОЧЕМУ БЕЗОПАСНО ДЛЯ БИТ В БИТ: _pad_force_chunk поэлементна и не несёт состояния между
тиками, поэтому срез результата равен результату среза ПОБАЙТНО. Здесь это проверяется
прямо, а не принимается на слово.

ЧЕГО ЭТОТ ПУТЬ НЕ ДЕЛАЕТ: он не строит слой. Нет полного слоя - работает прежняя ветка
счёта в оперативке, и это правильно: строить слой на полную ленту под нагрузкой значит
повторить стадо 13.09, когда 35 воркеров из 46 ждали одну сборку.
"""
import glob
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from python_bridge.engine import spread_prep as sp                  # noqa: E402

ARGS = dict(pad_pips=0.3, pip_size=0.0001, force_max=False, max_spread=50.0,
            bit_mult=10, point_size=0.00001)


def _tape(tmp_path, n):
    base = tmp_path / "EURUSD_2022-06-01_2026-07-15_abc.parquet"
    bids = np.linspace(1.0, 1.1, n).astype(np.float64)
    np.save(str(base) + ".bid.npy", bids)
    np.save(str(base) + ".ask.npy", bids + 0.0002)
    return (str(base), np.load(str(base) + ".bid.npy", mmap_mode="r"),
            np.load(str(base) + ".ask.npy", mmap_mode="r"))


def test_offset_of_a_slice_is_exact():
    a = np.arange(100.0)
    assert sp.slice_offset(a) == -1, "обычный массив не срез memmap"


def test_offset_on_a_real_memmap(tmp_path):
    base, b, _ = _tape(tmp_path, 5000)
    assert sp.slice_offset(b[137:642]) == 137
    assert sp.slice_offset(b[137:642][10:20]) == 147, "срез среза - цепочка .base"
    assert sp.slice_offset(b[::2]) == -1, "нешаговый срез слоем по смещению не выражается"


def test_slice_takes_the_full_layer_instead_of_counting_its_own(tmp_path, monkeypatch):
    """ГЛАВНОЕ: когда полный слой есть, срез обязан вернуть ВИД НА ФАЙЛ, а не копию."""
    monkeypatch.setattr(sp, "_MIN_DISK_LEN", 10)
    base, b, a = _tape(tmp_path, 5000)
    full_b, full_a = sp.prepare_spread_arrays(b, a, **ARGS)      # строит слой на всю ленту
    assert len(glob.glob(str(tmp_path / "*.sp_*.npy"))) == 2
    lo, hi = 1000, 3000
    out_b, out_a = sp.prepare_spread_arrays(b[lo:hi], a[lo:hi], **ARGS)
    # ВИД НА ФАЙЛ, а не приватная копия - ради этого всё и делалось
    assert getattr(out_b, "filename", None), "срез снова считает свой слой в ОЗУ"
    assert ".sp_" in str(out_b.filename), out_b.filename
    # И БАЙТ В БАЙТ ТО ЖЕ: срез результата равен результату среза
    assert np.array_equal(np.asarray(out_b), np.asarray(full_b)[lo:hi])
    assert np.array_equal(np.asarray(out_a), np.asarray(full_a)[lo:hi])


def test_without_a_full_layer_the_old_ram_path_stays(tmp_path, monkeypatch):
    """Слоя нет - считаем в ОЗУ и НЕ строим общий файл: стадо 13.09 не повторяем."""
    monkeypatch.setattr(sp, "_MIN_DISK_LEN", 10)
    base, b, a = _tape(tmp_path, 5000)
    out_b, out_a = sp.prepare_spread_arrays(b[1000:3000], a[1000:3000], **ARGS)
    assert getattr(out_b, "filename", None) is None, "срез не должен строить общий слой"
    assert glob.glob(str(tmp_path / "*.sp_*")) == [], "срез оставил файлы после себя"
    assert len(out_b) == 2000


def test_a_truncated_layer_is_refused(tmp_path, monkeypatch):
    """Ужатый слой уже был: 13.09 у AUDCAD он лежал длиной среза, 437 МБ вместо 1 061."""
    monkeypatch.setattr(sp, "_MIN_DISK_LEN", 10)
    base, b, a = _tape(tmp_path, 5000)
    tag = sp._tag(0.3, False, 50.0, 10)
    for suf in ("bid", "ask"):
        np.save("%s.%s.%s.npy" % (base, tag, suf), np.zeros(1234, dtype=np.float64))
    out_b, _ = sp.prepare_spread_arrays(b[1000:3000], a[1000:3000], **ARGS)
    assert getattr(out_b, "filename", None) is None, "ужатый слой принят за готовый"
    assert len(out_b) == 2000


def test_the_whole_file_path_is_untouched(tmp_path, monkeypatch):
    """Целый файл по-прежнему строит слой один раз и отдаёт его повторно."""
    monkeypatch.setattr(sp, "_MIN_DISK_LEN", 10)
    base, b, a = _tape(tmp_path, 5000)
    sp.prepare_spread_arrays(b, a, **ARGS)
    layers = sorted(glob.glob(str(tmp_path / "*.sp_*.npy")))
    stamps = [os.path.getmtime(p) for p in layers]
    sp.prepare_spread_arrays(b, a, **ARGS)
    assert [os.path.getmtime(p) for p in layers] == stamps
    assert os.path.getsize(layers[0]) == os.path.getsize(str(base) + ".bid.npy")


def test_every_offset_of_the_tape_matches_the_full_build(tmp_path, monkeypatch):
    """Не одна точка, а вся лента: любое окно обязано совпасть с полным расчётом."""
    monkeypatch.setattr(sp, "_MIN_DISK_LEN", 10)
    base, b, a = _tape(tmp_path, 4096)
    full_b, full_a = sp.prepare_spread_arrays(b, a, **ARGS)
    for lo, hi in ((0, 4096), (0, 7), (11, 12), (2047, 2048), (1000, 4096), (4090, 4096)):
        ob, oa = sp.prepare_spread_arrays(b[lo:hi], a[lo:hi], **ARGS)
        assert np.array_equal(np.asarray(ob), np.asarray(full_b)[lo:hi]), (lo, hi)
        assert np.array_equal(np.asarray(oa), np.asarray(full_a)[lo:hi]), (lo, hi)
