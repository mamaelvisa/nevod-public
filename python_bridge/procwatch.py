# -*- coding: utf-8 -*-
"""Живые процессы лаборатории: кто это, работает ли, и слышно ли его.

Один модуль на всех, потому что этот код успел разойтись по копиям и каждая
копия ошибалась по-своему. Здесь ровно две вещи:

  scan()    - найти известные долгие процессы, НЕ приняв за них собственную
              диагностику (опознание подстрокой находит свою же команду -
              13.08 наступили на это четыре раза за день);
  verdict() - отличить «работает и рассказывает» от «работает МОЛЧА» и от
              «не считает и не пишет».

Приговор строится на паре чисел: отношение CPU ко времени жизни и возраст
последней записи в логе. Порознь они врут. CPU/wall ~ 1.0 у процесса,
который честно считает, и у процесса, зациклившегося навсегда. Молчащий лог
у зависшего и у демона, которому просто нечего сказать. Вместе они разделяют:

    CPU/wall ~1.0 + лог свежий   работает и рассказывает об этом
    CPU/wall ~1.0 + лог мёртвый  РАБОТАЕТ МОЛЧА: неотличим от зависшего
    CPU/wall ~0.0 + лог мёртвый  ждёт или завис, смотреть руками

Замер 14.08, ради которого это и написано: t39_exact_joint жёг ядро 57 часов
(206 404 с CPU при 206 880 с настенных), напечатав пять строк при старте.
Отличить его от повесившегося можно было только руками.

ОПОЗНАНИЕ ЖИВЁТ НЕ ЗДЕСЬ. С 15.08.2026 (T-028) scan() спрашивает
python_bridge/proc_ident.py: argv[0] обязан быть интерпретатором, маркер
сверяется с ЦЕЛЫМ токеном в исполняемой позиции, собственное дерево
исключается целиком. Здесь остался verdict() - он про приговор, а не про
опознание, и это разные вопросы.
"""
from __future__ import annotations

import dataclasses
import datetime as dt
import json
import os
import re
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG_DIR = os.path.join(ROOT, "logs")

# kind: "демон" живёт вечно и молчать имеет право; "прогон" обязан кончиться и
# обязан рассказывать о прогрессе - предупреждения адресованы только ему.
#
# МАРКЕРЫ, А НЕ ПОДСТРОКИ (T-028, 15.08.2026). Каждая запись сверяется с тем
# ОДНИМ, что интерпретатору велено запустить: `-m модуль` или позиционный
# скрипт. Всё, что идёт после, принадлежит программе и не просматривается.
# Отсюда исчезла оговорка про ПОРЯДОК: `run_after.py --log t39_exact_joint.log`
# несёт имя своего ребёнка, но несёт его АРГУМЕНТОМ, а аргумент целью быть не
# может. Раньше без правильного порядка три процесса подряд опознавались одним
# и тем же прогоном.
# Полный дотированный путь и суффикс пути там, где голого имени мало: "daemon"
# и "server" - не те слова, по которым можно кого-то опознавать.
KNOWN: tuple[tuple[str, str, str], ...] = (
    ("ожидание run_after", "run_after", "демон"),
    ("менеджер очереди", "python_bridge.manager.daemon", "демон"),
    ("монитор флота", "fleet", "демон"),
    ("сторож FARMNODE", "farmnode_watchdog", "демон"),
    ("GUI-сервер", "gui/server.py", "демон"),
    ("сторож здоровья", "health_sweep", "демон"),
    ("walk-forward", "walk_forward", "прогон"),
    ("кампания", "optimize_supervisor_config_fast", "прогон"),
    ("A/B конфигов", "config_ab", "прогон"),
    # ПЕРЕПИСЬ КВАРТАЛОВ И СВИП ОТСЕЧКИ ДОБАВЛЕНЫ 17.08 ПО ЖИВОМУ ПРОБЕЛУ.
    # Прогон T-102 чередует две фазы: перепись и плечо. Плечо (config_ab) в
    # таблице было, перепись - нет, поэтому половину времени двадцатидвух-
    # минутного счёта раздел «ЧТО КРУТИТСЯ» показывал ТОЛЬКО демонов, при
    # живом тикете в очереди. То есть детектор молчаливого застоя - главный
    # прибор против самого дорогого класса ошибок этого проекта - не покрывал
    # ровно ту фазу, в которой прогон и стоял бы.
    # Замечено на собственном прогоне, а не рассуждением: session_start печатал
    # три демона, пока quarter_census считал 18 кварталов.
    # ЖИВОЙ БОТ - самый важный процесс на машине, когда он есть, и до 20.08
    # брифинг его не видел вовсе. Замечено в тот же час, когда он был запущен:
    # proc_ident находит его по "live_bot_demo", а раздел "ЧТО КРУТИТСЯ"
    # показывал одни демоны. Для процесса, который ТОРГУЕТ, слепота детектора
    # застоя дороже, чем для любого счётного драйвера.
    ("живой бот", "live_bot_demo", "прогон"),
    ("перепись кварталов", "quarter_census", "прогон"),
    ("свип отсечки T-102", "t102_cutoff_sweep", "прогон"),
    ("совместный счёт T39", "t39_exact_joint", "прогон"),
)

QUIET_LOG_MIN = 30      # лог не писан столько минут -> прибор молчит
LONG_RUN_MIN = 60       # процесс живёт дольше -> он «долгий», к нему вопросы
BUSY_RATIO = 0.5        # CPU/wall выше -> процесс реально считает

WORKING_LOUD = "работает"
WORKING_SILENT = "работает_молча"
IDLE_SILENT = "не_считает_не_пишет"
NO_LOG = "лога_нет"
FINE = "норма"


@dataclasses.dataclass
class Proc:
    pid: int
    label: str
    kind: str
    cmdline: str
    started: dt.datetime
    wall_s: float
    cpu_s: float
    log: str | None
    log_age_s: float | None

    @property
    def ratio(self) -> float:
        return self.cpu_s / self.wall_s if self.wall_s > 0 else 0.0

    @property
    def is_run(self) -> bool:
        return self.kind == "прогон"


# Насколько раньше СТАРТА процесса лог ещё может быть его собственным.
# Перенаправление создаёт файл за мгновение до запуска, поэтому ноль был бы
# слишком строг; минуты хватает с запасом.
LOG_START_SLACK_S = 60.0


def guess_log(cmdline: str, log_dir: str = LOG_DIR,
              started_at: float | None = None) -> str | None:
    """Свежайший лог, чьё имя перекликается с командой. Догадка, не истина.

    И с 16.08.2026 догадка, у которой есть ОДНА проверка на возможность
    (T-088). Имя `walk_forward` подходит к `walk_forward_xauusd.log` по
    вхождению, поэтому живому прогону по EURCAD брифинг вешал ЗОЛОТОЙ лог
    17-суточной давности и печатал «молчит, последняя запись 17 сут назад» -
    то есть сам рисовал картину молчаливого затыка на здоровом прогоне.

    Лог, в который последний раз писали ДО того, как процесс родился, не
    может быть его логом. Кандидаты старше старта отбрасываются; если не
    осталось ни одного, честнее вернуть None, чем чужой файл.
    """
    # РАННИЙ ВЫХОД НЕ МИНУЕТ ПОИСК ВНЕ РЕПОЗИТОРИЯ (T-007, 21.08.2026).
    # Здесь стояло голое `return None`, и оно отрезало весь поиск, а не
    # только просмотр logs/. Поймано собственным тестом: процессу, чей лог
    # заведомо лежит в другом месте, отсутствие каталога logs/ обнуляло
    # ответ. В бою не проявлялось - каталог есть всегда, - и потому дыра
    # дожила бы до первой машины без него.
    if not os.path.isdir(log_dir):
        return _log_outside_the_repo(cmdline)
    stems = {os.path.splitext(os.path.basename(tok))[0]
             for tok in cmdline.split() if tok.endswith(".py")}
    cands = []
    for name in os.listdir(log_dir):
        if not name.endswith(".log"):
            continue
        stem = os.path.splitext(name)[0]
        if not any(s and (s in stem or stem in s) for s in stems):
            continue
        path = os.path.join(log_dir, name)
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            # Тишина здесь уместна и это не тот класс, что ловит review.py:
            # файл лога мог исчезнуть между listdir и stat (ротация), и это
            # означает ровно «этот кандидат не годится», а не отказ прибора.
            # Пропуск одного кандидата не меняет вердикт: их всегда несколько,
            # а при полном отсутствии guess_log честно вернёт None.
            continue
        if started_at is not None and mtime < started_at - LOG_START_SLACK_S:
            continue                      # писали до рождения процесса - не его
        # Лог ОШИБОК у здорового процесса молчит годами - это его норма, и
        # принимать его молчание за признак смерти значит объявлять зависшим
        # всё подряд (первый прогон 14.08 так оклеветал GUI-сервер).
        is_err = ".err" in stem or stem.endswith("_err")
        cands.append((1 if is_err else 0, -mtime, path))
    if cands:
        return min(cands)[2]
    return _log_outside_the_repo(cmdline)


def _log_outside_the_repo(cmdline: str) -> str | None:
    """Лог процесса, который пишет НЕ в logs/ репозитория (T-007, 21.08.2026).

    ЖИВОЙ БОТ - ровно такой процесс: его пульс идёт в state_dir из
    собственного конфига (C:/MT5Live/bot_state/alerts.log), а guess_log
    смотрит только в logs/. Итог был не «не знаем», а ХУЖЕ: детектор застоя
    объявлял БЕДУ каждые двадцать минут на здоровом боте, и код возврата
    сторожа здоровья стоял единицей постоянно. Это износ сигнала - тревога,
    которая всегда горит, перестаёт что-либо значить, а горела она на самом
    важном процессе машины.

    Путь БЕРЁТСЯ ИЗ КОНФИГА, а не зашивается: конфиг назван в командной
    строке (--config ...), в нём лежит state_dir. Зашитая константа устарела
    бы при первом же переезде каталога и соврала бы молча.
    """
    m = re.search(r"--config\s+(\S+)", cmdline)
    if not m:
        return None
    cfg_path = m.group(1).strip('"')
    try:
        with open(cfg_path, encoding="utf-8") as fh:
            cfg = json.load(fh)
    except (OSError, ValueError):
        return None
    state_dir = cfg.get("state_dir")
    if not state_dir:
        return None
    cand = os.path.join(state_dir, "alerts.log")
    return cand if os.path.exists(cand) else None


def scan(known=KNOWN, log_dir: str = LOG_DIR) -> list[Proc]:
    """Известные долгие процессы. Собственное дерево исключается всегда.

    Опознание с 15.08.2026 живёт в python_bridge/proc_ident.py (T-028) и
    сверяется с ЦЕЛЫМ токеном argv в исполняемой позиции. Прежняя проверка
    здесь была `if needle not in cmd` - вхождение в полную командную строку,
    то есть тот самый способ, которым 13.08 четырежды за день нашлась
    собственная диагностика. Приговор (verdict) остаётся тут.
    """
    try:
        import psutil
    except ImportError:
        return []

    from .proc_ident import marker_of, own_tree

    # СВОЁ ДЕРЕВО ЦЕЛИКОМ, а не только предки: пробу, запущенную нами самими,
    # тоже нельзя выдавать за найденный прогон.
    mine = own_tree(psutil)

    now = time.time()
    found: list[Proc] = []
    for proc in psutil.process_iter(["pid", "cmdline", "create_time"]):
        info = proc.info
        if info["pid"] in mine:
            continue
        argv = info.get("cmdline") or []
        cmd = " ".join(argv)
        if not cmd:
            continue
        hit = marker_of(argv, tuple(k[1] for k in known))
        for label, needle, kind in known:
            if needle != hit:
                continue
            try:
                wall = now - info["create_time"]
                cpu = sum(proc.cpu_times()[:2])
            except Exception:                                   # noqa: BLE001
                break
            log = guess_log(cmd, log_dir, started_at=info["create_time"])
            age = None
            if log:
                try:
                    age = now - os.path.getmtime(log)
                except OSError:
                    age = None
            found.append(Proc(
                pid=info["pid"], label=label, kind=kind, cmdline=cmd,
                started=dt.datetime.fromtimestamp(info["create_time"]),
                wall_s=wall, cpu_s=cpu, log=log, log_age_s=age))
            break
    found.sort(key=lambda p: p.started)
    return found


def verdict(p: Proc) -> str:
    """Что с процессом. Демоны и молодые прогоны всегда 'норма'.

    Демон вправе молчать сутками - это его нормальное состояние, и ругань на
    него быстро приучает не читать раздел вообще.
    """
    if not p.is_run or p.wall_s / 60 <= LONG_RUN_MIN:
        return FINE
    if p.log is None:
        return NO_LOG
    if p.log_age_s is not None and p.log_age_s / 60 <= QUIET_LOG_MIN:
        return FINE
    return WORKING_SILENT if p.ratio > BUSY_RATIO else IDLE_SILENT


VERDICT_TEXT = {
    WORKING_SILENT: "РАБОТАЕТ МОЛЧА - неотличим от зависшего, см. T-006",
    IDLE_SILENT: "НЕ СЧИТАЕТ И НЕ ПИШЕТ - ждёт или завис, смотреть руками",
    NO_LOG: "лог не найден - о прогрессе судить нечем, см. T-006",
}


def fmt_age(seconds: float) -> str:
    m = int(seconds // 60)
    if m < 60:
        return f"{m} мин"
    h, m = divmod(m, 60)
    if h < 48:
        return f"{h} ч {m:02d} мин"
    return f"{h // 24} сут {h % 24} ч"
