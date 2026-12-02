# -*- coding: utf-8 -*-
"""T-113: чтение ленты-самописца (`ticks.bin`) с ОТКАЗОМ на дырах.

ЗАЧЕМ ЭТОТ МОДУЛЬ. `LiveDriver._record_ticks` называет свою ленту
"flight recorder / golden-replay tape (контракт §7)" - то есть она источник
истины для любой пересдачи живой сессии. Формат простой: 24 байта на тик,
little-endian `(int64 time_msc, float64 bid, float64 ask)`. Проблема не в
формате, а в том, что до 19.08.2026 её никто не проверял при чтении.

ЧТО ИЗМЕРЕНО 19.08 по ВСЕМ накопленным лентам (1 267 162 записи):

    bot_state (EURUSD)      175 198 записей,  2 нулевые
    bot_state_xau (XAUUSD) 1 091 964 записи,  9 нулевых
    итого                                    11 (0.0009%)

Оборванных записей нет НИ ОДНОЙ: размер всех файлов кратен 24, то есть файл
всегда кончается на границе записи. Порча ровно одного вида - запись целиком
из нулей.

ОТКУДА ОНИ БЕРУТСЯ, и это решает, что чинить. Дыры стоят группами и совпадают
ПО ВРЕМЕНИ МЕЖДУ РАЗНЫМИ БОТАМИ: пропуск 2026-08-05 17:15 есть и у EURUSD
(17:15:01, 2 записи), и у золота (17:15:02, 3 записи), и обе ленты
возобновляются в 17:18:08. Это событие ХОСТА, а не дефект бота: процесс
оборвался, размер файла уже был увеличен, и NTFS занулила хвост, до которого
данные не дошли. Писательской дисциплиной такое не исключить - только
ограничить, поэтому лечится это ЧТЕНИЕМ.

И ГЛАВНОЕ, ради чего модуль вообще нужен. Дыра - не просто мусорные записи,
которые можно молча выбросить: это ШОВ. За теми двумя нулями у EURUSD скрыты
187 секунд, которых на ленте НЕТ. Прогон, склеивший берега шва как
непрерывную ленту, увидит скачок цены, которого рынок не делал, и примет по
нему решения. Поэтому по умолчанию здесь ОТКАЗ, а не тихая уборка.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

#: (int64 мс, float64 bid, float64 ask) - контракт LiveDriver._record_ticks
TICK_DTYPE = np.dtype([("msc", "<i8"), ("bid", "<f8"), ("ask", "<f8")])
RECORD_BYTES = TICK_DTYPE.itemsize     # 24


class TapeCorrupt(ValueError):
    """Лента несёт дыры - молча её читать нельзя."""


@dataclass(frozen=True)
class Seam:
    """Шов: группа нулевых записей и пропуск времени, который за ней стоит."""
    start: int                  # индекс первой нулевой записи
    count: int                  # сколько нулевых записей подряд
    gap_sec: float | None       # разрыв времени между берегами шва, секунды

    def __str__(self) -> str:
        g = "неизвестен (шов на краю ленты)" if self.gap_sec is None \
            else f"{self.gap_sec:.0f} с"
        return f"шов на записи {self.start}: {self.count} нулевых, пропуск {g}"


def scan(path: str) -> tuple[np.ndarray, list[Seam], int]:
    """-> (записи КАК ЕСТЬ, швы, оборванный хвост в байтах).

    Ничего не выбрасывает и ни на что не жалуется: это измеритель. Решение
    принимает load().
    """
    import os
    size = os.path.getsize(path)
    tail = size % RECORD_BYTES
    rec = np.fromfile(path, dtype=TICK_DTYPE, count=size // RECORD_BYTES)
    bad = (rec["msc"] <= 0) | (rec["bid"] <= 0) | (rec["ask"] <= 0)
    idx = np.flatnonzero(bad)
    seams: list[Seam] = []
    if len(idx):
        # группы подряд идущих нулевых записей
        splits = np.flatnonzero(np.diff(idx) != 1) + 1
        for grp in np.split(idx, splits):
            a, b = int(grp[0]), int(grp[-1])
            gap = None
            if a > 0 and b + 1 < len(rec):
                gap = (int(rec["msc"][b + 1]) - int(rec["msc"][a - 1])) / 1000.0
            seams.append(Seam(start=a, count=b - a + 1, gap_sec=gap))
    return rec, seams, tail


def load(path: str, *, allow_seams: bool = False):
    """Лента -> DataFrame(time, bid, ask). По умолчанию ОТКАЗЫВАЕТ на дырах.

    allow_seams=True разрешает читать ленту со швами, но НЕ делает их
    безобидными: берега шва остаются в ленте соседними записями, а пропуск
    между ними никуда не девается. Тот, кто ставит этот флаг, обязан знать,
    что его прогон пересекает разрыв - список швов возвращается вторым
    значением именно для того, чтобы это было сказано вслух.
    """
    import pandas as pd

    rec, seams, tail = scan(path)
    if tail:
        raise TapeCorrupt(
            f"{path}: оборванный хвост в {tail} байт (размер не кратен "
            f"{RECORD_BYTES}) - лента дописывалась в момент обрыва")
    if seams and not allow_seams:
        lines = "\n  ".join(str(s) for s in seams)
        raise TapeCorrupt(
            f"{path}: лента несёт {len(seams)} шов(ов), всего "
            f"{sum(s.count for s in seams)} нулевых записей:\n  {lines}\n"
            f"Это след обрыва ХОСТА (см. модуль): за нулями стоит время, "
            f"которого на ленте нет. Читать можно только с allow_seams=True "
            f"и НАЗВАВ, что прогон пересекает разрыв.")

    keep = ~((rec["msc"] <= 0) | (rec["bid"] <= 0) | (rec["ask"] <= 0))
    rec = rec[keep]
    order = np.argsort(rec["msc"], kind="stable")
    rec = rec[order]
    df = pd.DataFrame({
        "time": pd.to_datetime(rec["msc"], unit="ms"),
        "bid": rec["bid"],
        "ask": rec["ask"],
    })
    return df, seams
