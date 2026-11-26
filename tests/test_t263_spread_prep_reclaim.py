# -*- coding: utf-8 -*-
"""T-263: строитель padded-слоя больше не залипает на брошенном локе.

ЭТО РЕГРЕССИЯ НА ИНЦИДЕНТ 08.09.2026: два лока возрастом двое суток остановили
кампанию - воркеры спали до таймаута в полчаса и уходили считать ленту приватно.
Проверяется ровно то, что тогда сломалось: при БРОШЕННОМ локе сборка проходит
СРАЗУ и результат ложится на диск общим файлом, а при ЖИВОМ владельце чужой лок
не отбирается.

Дисковый путь включается только на длинных лентах (_MIN_DISK_LEN), поэтому порог
на время теста опускается - предмет проверки не длина, а поведение вокруг лока.
"""
import os
import sys
import time

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from python_bridge.engine import lockpulse, spread_prep        # noqa: E402


def _sidecars(tmp_path, n=4096):
    """Пара memmap-сайдкаров, как их кладёт tick_cache."""
    root = str(tmp_path / "SYM_2022-06-01_2026-07-15_deadbeef.parquet")
    b = np.lib.format.open_memmap(root + ".bid.npy", mode="w+", dtype=np.float64, shape=(n,))
    a = np.lib.format.open_memmap(root + ".ask.npy", mode="w+", dtype=np.float64, shape=(n,))
    b[:] = np.linspace(1.1000, 1.1100, n)
    a[:] = b[:] + 0.0002
    b.flush(); a.flush()
    del b, a
    return root, (np.load(root + ".bid.npy", mmap_mode="r"),
                  np.load(root + ".ask.npy", mmap_mode="r"))


@pytest.fixture()
def short_disk_path(monkeypatch):
    monkeypatch.setattr(spread_prep, "_MIN_DISK_LEN", 16)


def test_abandoned_lock_does_not_freeze_the_build(tmp_path, short_disk_path):
    """Брошенный лок (нулевой, как в старой схеме) - сборка проходит и ПУБЛИКУЕТ.

    Раньше здесь были тридцать минут сна и приватный пересчёт: результат тот же
    по числам, но не общий и не бесплатный."""
    root, (bids, asks) = _sidecars(tmp_path)
    tag = spread_prep._tag(0.3, False, 50.0, 10.0)
    lock = f"{root}.{tag}.lock"
    open(lock, "w").close()
    os.utime(lock, (time.time() - 86400, time.time() - 86400))

    t0 = time.time()
    b2, a2 = spread_prep.prepare_spread_arrays(bids, asks, 0.3, 0.0001, False, 50.0, 10.0, 0.00001)
    took = time.time() - t0

    assert took < 30, "сборка обязана отобрать брошенный лок, а не ждать таймаута"
    assert os.path.exists(f"{root}.{tag}.bid.npy"), "результат обязан лечь на диск - в этом весь смысл общего слоя"
    assert not os.path.exists(lock), "свой лок снимается за собой"
    assert np.allclose(np.asarray(a2) - np.asarray(b2),
                       (np.asarray(asks) - np.asarray(bids)) + 0.3 * 0.0001), "пад применён"


def test_live_owner_keeps_the_lock_and_the_build_stays_private(tmp_path, short_disk_path, monkeypatch):
    """ЖИВОЙ владелец: лок не отбирается, вторая сторона считает приватно и
    возвращает ТЕ ЖЕ числа - делимся когда можем, считаем правильно всегда."""
    root, (bids, asks) = _sidecars(tmp_path)
    tag = spread_prep._tag(0.3, False, 50.0, 10.0)
    lock = f"{root}.{tag}.lock"
    assert lockpulse.take(lock) is True                      # наш процесс жив и держит лок
    # ждать по-настоящему нечего: сокращаем ТОЛЬКО терпение ждущего, а порог
    # молчания оставляем настоящим - иначе тест проверял бы не то, что заявляет
    monkeypatch.setattr(lockpulse, "WAIT_SEC", 0.2)
    monkeypatch.setattr(lockpulse, "POLL_SEC", 0.01)

    b2, a2 = spread_prep.prepare_spread_arrays(bids, asks, 0.3, 0.0001, False, 50.0, 10.0, 0.00001)

    assert os.path.exists(lock), "лок живого владельца остался на месте"
    assert not os.path.exists(f"{root}.{tag}.bid.npy"), "чужую сборку не публикуем"
    assert np.allclose(np.asarray(a2) - np.asarray(b2),
                       (np.asarray(asks) - np.asarray(bids)) + 0.3 * 0.0001)
    os.remove(lock)


def test_second_call_reuses_the_published_layer(tmp_path, short_disk_path):
    """Ради чего всё: второй вызов берёт ГОТОВЫЙ общий файл, а не считает заново."""
    root, (bids, asks) = _sidecars(tmp_path)
    spread_prep.prepare_spread_arrays(bids, asks, 0.3, 0.0001, False, 50.0, 10.0, 0.00001)
    b2, a2 = spread_prep.prepare_spread_arrays(bids, asks, 0.3, 0.0001, False, 50.0, 10.0, 0.00001)
    assert isinstance(b2, np.memmap) and isinstance(a2, np.memmap), \
        "готовый слой обязан приходить картой файла - иначе он не общий"
