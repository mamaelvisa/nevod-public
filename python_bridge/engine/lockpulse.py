# -*- coding: utf-8 -*-
"""Пульс владельца лока: и строитель, и ждущий могут спросить друг друга.

ЗАЧЕМ (08.09.2026). Два лок-файла ВОЗРАСТОМ ДВОЕ СУТОК остановили кампанию: воркеры
спали тактами по две секунды, потому что отличить живого строителя от мёртвого было
НЕЧЕМ - лок создавался нулевым, без pid и без отметки времени, а правила протухания в
модуле не было вовсе. Пролежав тридцать минут, ждущий уходил считать padded-ленту
приватно, в свою память, и следующий трайл платил те же тридцать минут снова. Так же
объяснились две «медленные» ноги, чьи прогоны шли 3857 и 3887 с против 300 у прочих.

ПОЧЕМУ ПУЛЬС, А НЕ ТАЙМЕР. Голое протухание по возрасту объявило бы мёртвой честную
сборку большого окна, если та перевалит порог, и вернуло бы ту самую давку, ради
которой лок существует. Порог здесь - молчание МЕЖДУ шагами работы, а не время всей
работы; там, где шагов нет (сборка одним вызовом), решает живость владельца.

ОБРАЗЕЦ БРАЛСЯ С tick_cache._try_acquire_fetch_lock, где реклейм по возрасту сделан
давно; здесь добавлена вторая половина - подпись владельца, по которой ждущий может
СПРОСИТЬ, а не гадать.
"""
from __future__ import annotations

import io
import os
import platform
import time

#: молчание между шагами работы, после которого владелец считается зависшим
STALE_SEC = 120.0
#: такт опроса ждущего
POLL_SEC = 2.0
#: сколько ждущий вообще готов ждать живого владельца
WAIT_SEC = 1800.0


def stamp() -> str:
    """Подпись владельца: pid, хост, время. Хост нужен потому, что каталог кэша
    может смотреть на разные машины, а pid на чужой машине ничего не значит."""
    return "%d %s %.3f" % (os.getpid(), platform.node(), time.time())


def take(lock: str) -> bool:
    """Взять лок атомарно И ПОДПИСАТЬСЯ в нём. Пустых локов больше не бывает."""
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except (FileExistsError, OSError):
        return False
    try:
        os.write(fd, stamp().encode("ascii", "replace"))
    finally:
        os.close(fd)
    return True


def owner(lock: str):
    """(pid, хост, время пульса) или None, если лок пуст либо нечитаем."""
    try:
        with io.open(lock, "r", encoding="ascii", errors="replace") as fh:
            parts = fh.read().split()
        return int(parts[0]), parts[1], float(parts[2])
    except (OSError, ValueError, IndexError):
        return None


def touch(lock: str) -> None:
    """Пульс: переписать подпись. Молчание дольше порога = владелец умер или завис."""
    try:
        with io.open(lock, "w", encoding="ascii") as fh:
            fh.write(stamp())
    except OSError:
        pass


def pid_alive(pid: int) -> bool:
    """Жив ли процесс. Отказ в доступе означает ЖИВ (процесс чужого пользователя).

    ЧЕРЕЗ psutil, А НЕ ЧЕРЕЗ os.kill: на Windows os.kill(pid, 0) для НЕсуществующего
    процесса поднимает обычный OSError, неотличимый от «нет прав», и мёртвый владелец
    выглядел бы живым - тест на это и покраснел. psutil у проекта уже в зависимостях
    (его зовёт воркер), а os.kill остаётся запасным путём."""
    if pid <= 0:
        return False
    try:
        import psutil
        return bool(psutil.pid_exists(pid))
    except Exception:                                            # noqa: BLE001
        pass
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except (PermissionError, OSError):
        return True
    return True


def abandoned(lock: str, stale_sec: float = None) -> bool:
    """Брошен ли лок. Два независимых признака, любого достаточно: владельца нет
    среди живых НА ЭТОЙ ЖЕ машине, или пульс молчит дольше порога. Лок старой
    схемы (пустой) судится только по возрасту файла - иначе двухсуточные локи
    от 06.09 лежали бы вечно."""
    # ПОРОГИ БЕРУТСЯ В МОМЕНТ ВЫЗОВА, а не в значении по умолчанию: связанные
    # по умолчанию, они не поддаются подмене, и тест «живой владелец со свежим
    # пульсом» пришлось бы ждать две минуты вместо доли секунды (08.09).
    stale_sec = STALE_SEC if stale_sec is None else stale_sec
    own = owner(lock)
    if own is None:
        try:
            return (time.time() - os.path.getmtime(lock)) > stale_sec
        except OSError:
            return False
    pid, host, beat = own
    if time.time() - beat > stale_sec:
        return True
    return host == platform.node() and not pid_alive(pid)


def release(lock: str) -> None:
    """Снять ТОЛЬКО СВОЙ лок: иначе владелец, чей лок отобрали, снесёт в своём
    finally чужой, и охрана выродится в совещательную."""
    own = owner(lock)
    if own is not None and own[0] != os.getpid():
        return
    try:
        os.remove(lock)
    except OSError:
        pass


def wait_or_claim(lock: str, stale_sec: float = None,
                  wait_sec: float = None, poll_sec: float = None,
                  sleep=time.sleep) -> bool:
    """Ждать живого владельца, но СПРАШИВАЯ. True - лок взят нами.

    Прежняя редакция ждала вслепую до получаса и только потом пробовала взять лок;
    брошенный лок останавливал каждый следующий прогон заново."""
    wait_sec = WAIT_SEC if wait_sec is None else wait_sec
    poll_sec = POLL_SEC if poll_sec is None else poll_sec
    deadline = time.time() + wait_sec
    while time.time() < deadline and os.path.exists(lock):
        if abandoned(lock, stale_sec):
            try:
                os.remove(lock)
            except OSError:
                pass
            break
        sleep(poll_sec)
    return take(lock)


def publish(tmp: str, dst: str, sleep=time.sleep) -> None:
    """os.replace, терпящий ПРОИГРАННУЮ гонку. На Windows замена файла, открытого
    другим процессом, падает с PermissionError, и проигравший умирал вместе с
    воркером (инцидент шести камикадзе, tick_cache._replace_or_accept_winner).
    Проигрыш здесь - успех: содержимое детерминировано, победитель написал то же."""
    for attempt in range(6):
        try:
            os.replace(tmp, dst)
            return
        except PermissionError:
            if os.path.exists(dst):
                break
            sleep(0.2 * (attempt + 1))
        except OSError:
            break
    try:
        os.remove(tmp)
    except OSError:
        pass
