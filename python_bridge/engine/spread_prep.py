# -*- coding: utf-8 -*-
"""Lazy/shared spread preparation (2026-07-29, user-approved «в»): the
spread_pad_pips / force_max_spread pipeline used to materialize PRIVATE
full-window copies of bid/ask inside every worker process - on a
302M-tick gold window that is ~2.4GB x2 per worker plus transients, mmap
sharing defeated entirely, and a 46GB box could hold 2-4 dirty-profile
workers (the 2026-07-29 gold night: four FARMNODE exhaustions, three iLO
reboots, local 80GB box self-throttled to 3 workers at commit 102/110GB).

This module computes the SAME arrays once per (window sidecar, pad,
force, max_spread, bit_mult) into ON-DISK .npy caches next to the tick
sidecars, chunk by chunk (bounded RAM), and serves them via
np.load(mmap_mode="r") - every worker on the box then shares ONE physical
copy of the padded prices exactly like the raw sidecars.

BIT-IDENTITY CONTRACT: the per-chunk expressions below are literally the
engines' old whole-array expressions evaluated on slices - elementwise
IEEE ops, no reductions - so the produced bytes equal the old in-RAM
arrays exactly (pinned by tests/test_spread_prep.py). Engines with pad
AND force both off never reach this module - the determinism reference
path is untouched.

Fallback: non-memmap inputs (synthetic frames, tests, small windows) get
the old in-RAM math, unchanged."""
from __future__ import annotations

import os
import time

import numpy as np

from . import lockpulse

# below this length the disk cache buys nothing - compute in RAM like before
_MIN_DISK_LEN = 20_000_000
_CHUNK = 4_000_000


def _pad_force_chunk(b, a, pad_pips, pip_size, force_max, max_spread, bit_mult, point_size):
    """The engines' exact old expressions (tick_core._prepare_run /
    tick_core_fast.run) on one slice. Order matters: pad first, then the
    force clamp - they compose as max(real+pad, max_spread)."""
    if pad_pips > 0.0:
        _pmid = (b + a) / 2.0
        _phalf = (a - b) / 2.0 + (pad_pips * pip_size) / 2.0
        b = _pmid - _phalf
        a = _pmid + _phalf
    if force_max:
        _thr_pts = max_spread * bit_mult
        _need = np.rint((a - b) / point_size) <= _thr_pts
        _mid = (b + a) / 2.0
        _half = (_thr_pts * point_size) / 2.0
        b = np.where(_need, _mid - _half, b)
        a = np.where(_need, _mid + _half, a)
    return b, a


def _tag(pad_pips, force_max, max_spread, bit_mult) -> str:
    def f(x):
        return repr(float(x)).replace(".", "d").replace("-", "n")
    return f"sp_p{f(pad_pips)}_f{int(bool(force_max))}_m{f(max_spread)}_b{f(bit_mult)}"


def _memmap_owner(arr):
    """Родительская memmap этого среза (или None): идём по цепочке .base."""
    b = arr
    for _ in range(4):
        b = getattr(b, "base", None)
        if b is None:
            return None
        if getattr(b, "filename", None) is not None:
            return b
    return None


def slice_offset(arr) -> int:
    """Смещение среза в элементах внутри его memmap-родителя; -1, если не срез.

    Считается по адресам буфера, а НЕ по значениям: искать значение поиском было бы и
    медленно, и неоднозначно на повторах. Отвергаются нешаговые и несплошные срезы -
    у них слой по смещению не выражается."""
    owner = _memmap_owner(arr)
    if owner is None:
        return -1
    if getattr(arr, "strides", None) != (arr.itemsize,):
        return -1
    try:
        delta = arr.__array_interface__["data"][0] - owner.__array_interface__["data"][0]
    except Exception:                       # noqa: BLE001 - нет адреса - нет смещения
        return -1
    if delta < 0 or delta % arr.itemsize:
        return -1
    off = delta // arr.itemsize
    if off + len(arr) > len(owner):
        return -1
    return int(off)


def _slice_of_full_layer(bids, asks, out_b: str, out_a: str, on_disk: int):
    """(срез слоя bid, срез слоя ask) или None, если полного слоя нет и брать нечего."""
    if on_disk <= 0 or not (os.path.exists(out_b) and os.path.exists(out_a)):
        return None
    off = slice_offset(bids)
    if off < 0 or slice_offset(asks) != off:
        return None
    n = len(bids)
    try:
        lb = np.load(out_b, mmap_mode="r")
        la = np.load(out_a, mmap_mode="r")
    except (OSError, ValueError, EOFError):
        return None
    # СЛОЙ ОБЯЗАН БЫТЬ НА ПОЛНУЮ ЛЕНТУ: ужатый слой уже был - 13.09 у AUDCAD он лежал
    # длиной среза (437 249 392 вместо 1 061 545 448), и проверка по одному наличию
    # назвала бы его готовым
    if len(lb) != on_disk or len(la) != on_disk:
        return None
    if off + n > on_disk:
        return None
    return lb[off:off + n], la[off:off + n]

def prepare_spread_arrays(bids, asks, pad_pips: float, pip_size: float,
                          force_max: bool, max_spread: float, bit_mult: float,
                          point_size: float):
    """Returns (bids, asks) with the pad/force pipeline applied. Identity
    passthrough when both knobs are off. Disk-cached shared mmaps when the
    inputs are big memmapped sidecars; old in-RAM math otherwise."""
    pad_pips = float(pad_pips or 0.0)
    force_max = bool(force_max) and float(max_spread or 0) > 0
    if pad_pips <= 0.0 and not force_max:
        return bids, asks

    src = getattr(bids, "filename", None)
    src_a = getattr(asks, "filename", None)
    if (not src or not src_a or len(bids) < _MIN_DISK_LEN
            or not str(src).endswith(".bid.npy") or not str(src_a).endswith(".ask.npy")):
        return _pad_force_chunk(np.asarray(bids), np.asarray(asks), pad_pips, pip_size,
                                force_max, max_spread, bit_mult, point_size)

    # СРЕЗ ОБЩЕЙ ЛЕНТЫ НЕ СТРОИТ ОБЩИЙ СЛОЙ (13.09.2026, T-281). После T-281 лента
    # приходит СРЕЗОМ memmap покрывающего окна, и срез несёт .filename РОДИТЕЛЯ. Слой
    # адресуется по этому имени, а сверяется только по ДЛИНЕ - поэтому каждое окно другой
    # длины отвергало полный слой и перестраивало его под общим замком, публикуя файл
    # длины среза поверх общего пути: слой sp_* стал очередью перезаписей, 35 воркеров из
    # 46 ждали её, /data терял 2.5 ГБ за 20 с, а построенный на полную ленту слой AUDCAD
    # (1 061 545 448 байт) был ужат до 437 249 392. Сторож тот же, что у derived_prep
    # (_whole_file_root): если массив короче файла на диске - это срез, и он считает в
    # памяти той же функцией, байт в байт тем же результатом. Цена честная: +16 байт на
    # тик приватной памяти на воркера; настоящий конец дороги - срез ИЗ полного слоя по
    # смещению указателя, задача записана в T-281.
    try:
        _on_disk = np.load(src, mmap_mode="r").shape[0]
    except (OSError, ValueError, EOFError):
        _on_disk = -1
    root = str(src)[:-len(".bid.npy")]
    tag = _tag(pad_pips, force_max, max_spread, bit_mult)
    out_b, out_a = f"{root}.{tag}.bid.npy", f"{root}.{tag}.ask.npy"
    if _on_disk != len(bids):
        # НАСТОЯЩИЙ КОНЕЦ ДОРОГИ T-281 (14.09.2026, T-288 рычаг 1). Срез больше не считает
        # свой слой в ОЗУ, если полный слой УЖЕ ПОСТРОЕН: он берётся срезом того же файла
        # по смещению, и страницы остаются общими для всех воркеров ноги.
        # ЦЕНА, КОТОРУЮ ЭТО СНИМАЕТ, ИЗМЕРЕНА: разбор 14.09 по коду с проверкой на трёх
        # замерах (модель "64 байта на тик плюс 165 МБ" сходится с 3 540 / 4 855 / 3 694 МБ
        # в пределах 0.3%) назвал падёные bid и ask главной приватной статьёй - 32 байта на
        # тик на пару сторон, то есть 1 682 МБ на 55.1 млн тиков. Это 33 воркера на ферме
        # вместо возможных 50.
        # ПОЧЕМУ ЭТО БЕЗОПАСНО ДЛЯ БИТ В БИТ: _pad_force_chunk поэлементна, у неё нет
        # состояния между тиками, поэтому срез результата равен результату среза
        # ПОБАЙТНО. Это уже приколочено тестом test_slice_bytes_equal_the_full_build.
        got = _slice_of_full_layer(bids, asks, out_b, out_a, _on_disk)
        if got is not None:
            return got
        return _pad_force_chunk(np.asarray(bids), np.asarray(asks), pad_pips, pip_size,
                                force_max, max_spread, bit_mult, point_size)

    def _load():
        try:
            return (np.load(out_b, mmap_mode="r"), np.load(out_a, mmap_mode="r"))
        except (OSError, ValueError, EOFError):
            for q in (out_b, out_a):
                try:
                    os.remove(q)
                except OSError:
                    pass
            return None

    if os.path.exists(out_b) and os.path.exists(out_a):
        got = _load()
        if got is not None and len(got[0]) == len(bids):
            return got

    # guarded build - one process pays, the rest poll (same convention as
    # tick_cache's sidecar stampede guard, self-contained to keep the
    # engine free of a tick_cache import)
    lock = f"{root}.{tag}.lock"
    got_lock = lockpulse.take(lock)
    try:
        if not got_lock:
            # ЖДЁМ, НО СПРАШИВАЯ (T-263): каждый такт проверяем, жив ли владелец и
            # бьётся ли его пульс. Прежняя редакция ждала вслепую до получаса, и
            # двухсуточный лок останавливал каждый следующий прогон заново.
            got_lock = lockpulse.wait_or_claim(lock)
            got = _load()
            if got is not None and len(got[0]) == len(bids):
                if got_lock:
                    lockpulse.release(lock)
                    got_lock = False
                return got
            if not got_lock:
                # делимся, когда можем; считаем правильно всегда
                return _pad_force_chunk(np.asarray(bids), np.asarray(asks), pad_pips,
                                        pip_size, force_max, max_spread, bit_mult,
                                        point_size)
        n = len(bids)
        tmp_b, tmp_a = f"{out_b}.{os.getpid()}.tmp", f"{out_a}.{os.getpid()}.tmp"
        mb = np.lib.format.open_memmap(tmp_b, mode="w+", dtype=np.float64, shape=(n,))
        ma = np.lib.format.open_memmap(tmp_a, mode="w+", dtype=np.float64, shape=(n,))
        for s in range(0, n, _CHUNK):
            e = min(s + _CHUNK, n)
            cb, ca = _pad_force_chunk(np.asarray(bids[s:e]), np.asarray(asks[s:e]),
                                      pad_pips, pip_size, force_max, max_spread,
                                      bit_mult, point_size)
            mb[s:e] = cb
            ma[s:e] = ca
            # ПУЛЬС НА САМОЙ ДЛИННОЙ ФАЗЕ (13.09, B2): без него владелец молчал весь
            # финальный flush ~1 ГБ, при 118 МБ/с это дольше STALE_SEC=120, и живого
            # владельца грабили как брошенного (lockpulse.wait_or_claim).
            if got_lock:
                lockpulse.touch(lock)
            lockpulse.touch(lock)      # пульс на каждом куске - вот что отличает
        mb.flush(); ma.flush()
        if got_lock:
            lockpulse.touch(lock)      # flush гигабайта - тоже работа, а не молчание         # работающего владельца от зависшего
        del mb, ma
        lockpulse.publish(tmp_b, out_b)
        lockpulse.publish(tmp_a, out_a)
        got = _load()
        if got is not None:
            return got
        return _pad_force_chunk(np.asarray(bids), np.asarray(asks), pad_pips, pip_size,
                                force_max, max_spread, bit_mult, point_size)
    finally:
        if got_lock:
            lockpulse.release(lock)
