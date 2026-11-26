#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Висяки, которых детектор застоя не видит ПО ПОСТРОЕНИЮ.

ПОВОД, 31.08. `pytest -m "guard and not slow"` (pid 10488) простоял 2 часа
45 минут: 6.1 секунды процессора, все 16 потоков в Wait, детей нет, родитель
убит перезапуском приложения. Набор проходит за 2 минуты. Всё это время он
выглядел работающим, а сторож здоровья молчал.

ПОЧЕМУ МОЛЧАЛ - и это главное в файле. `procwatch.scan()` обходит не все
процессы, а совпадающие со СПИСКОМ ИЗВЕСТНЫХ (python_bridge/procwatch.py,
KNOWN): кампания, walk-forward, живой бот, демоны. pytest в списке нет,
значит он невидим не по недосмотру, а по устройству. Список уже трижды
латали ПОСЛЕ живого промаха - перепись кварталов, свип отсечки, живой бот, -
и каждая заплатка приходила на один промах позже события. Разрешительный
список по определению отстаёт от того, чего в нём ещё нет.

ЧТО ЗДЕСЬ СДЕЛАНО ИНАЧЕ: список ПЕРЕВЁРНУТ. Перечисляются не те, за кем
следим, а те, кому ПРОСТАИВАТЬ РАЗРЕШЕНО - серверы и демоны. Всё остальное,
что живёт долго и не двигает счётчик, считается подозрительным. Новый вид
прогона попадает под надзор сам, ничего не дописывая: ошибиться такой список
может только в сторону лишнего вопроса, а не пропущенного висяка.

ПОЧЕМУ НЕ ХВАТАЕТ ОДНОГО ПРИРАЩЕНИЯ CPU, хотя соблазн велик. Перепись
осиротевших процессов этой машины (31.08, сессия починки) дала у ЗДОРОВЫХ:
http.server 0.2 с/ч, broker 3.5, виджет 7.9, mock 13, демон очереди 50. У
мертвеца было 2.2 с/ч без роста. Но 0.2 с/ч - это 0.0003 секунды за пять
секунд замера, то есть НУЛЬ в любом измерении: простаивающий сервер и труп
по приращению неразличимы. Различает их не число, а ОЖИДАНИЕ - серверу
положено ждать, прогону положено закончиться. Отсюда и переворот списка.

ПАРЫ УМИРАЮТ ВМЕСТЕ (замечено соседней сессией при снятии 33 сирот). Эти
наблюдатели живут связками tail|grep: снимаешь grep - у tail рвётся труба
вывода, и он уходит следом. Из 33 сняли 21, а 12 исчезли сами. Считать такие
связки надо по grep'ам, иначе отчёт будет искать несуществующих.

ТОЖДЕСТВО, А НЕ НОМЕР. Два замера сравниваются по паре (pid, время
рождения). 31.08 номер 15924 в 18:56 принадлежал terminal64.exe, а в 19:56 -
скрипту проверки: Windows переиспользовала освободившийся номер за час.
Сравнение по одному номеру дало бы либо ложный рост (висяк проехал бы мимо),
либо падение счётчика - а падение читается как "не считает", и живой процесс
уехал бы в убитые. Если время рождения между замерами изменилось, замер
выбрасывается ЯВНО, с отдельной строкой в отчёте.
"""
from __future__ import annotations

import argparse
import io
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Кому простаивать РАЗРЕШЕНО. Список денежный: каждая строка стоит того,
# чтобы её оправдали, иначе он разрастётся и снова всё спрячет.
IDLE_OK = (
    "http.server",              # раздаёт статику, спит между запросами
    "gui/server.py",            # тот же случай
    "gui/live_server.py",       # окно живых ботов (T-541): ждёт запросов сутками; 04.10 дважды ушло оператору "висяком" (pid 15904, 630 и 770 мин)
    "manager.daemon",           # диспетчер очереди: ждёт тикет
    "farmnode_watchdog",           # сторож фермы: спит между опросами
    "fleet",                    # монитор флота
    "health_sweep",             # сторож здоровья
    "run_after",                # ожидание по расписанию
    "run_broker.py",            # брокер соседнего проекта
    # ТОРГОВЫЙ ТЕРМИНАЛ БРОКЕРА ПРОСТАИВАЕТ ПО УСТРОЙСТВУ (13.09.2026). Оператор
    # получил тревогу на pid 11444 - это terminal64.exe из C:/MT5Live, 1.6% CPU за
    # семь суток, что для терминала норма: между тиками он спит, а в выходные рынок
    # закрыт вовсе (тревога пришла в воскресенье). "Нашим" он стал не по команде, а
    # по РАБОЧЕМУ КАТАЛОГУ: его запустили из папки проекта, и is_mine засчитал его
    # третьим признаком. Признак каталога трогать нельзя - он оплачен инцидентом
    # 31.08 с тридцатью тремя осиротевшими наблюдателями; чужой БИНАРНИК, которому
    # положено спать, исключается здесь, где для этого и есть место.
    # Цена ложной тревоги не нулевая: сторож, кричащий волком на нормальный терминал,
    # перестаёт быть услышанным - а ему ещё докладывать о трёх РЕАЛЬНО мёртвых ботах
    # (T-277: 17, 17 и 38 дней без сделки).
    "terminal64.exe",           # терминал MT5: спит между тиками, в выходные молчит
    "metaeditor64.exe",         # редактор рядом с ним, тот же случай
    "mock_",                    # стенды-заглушки соседнего проекта
    "adb",                      # Android Debug Bridge соседнего проекта: fork-server ждёт клиентов, как http.server (36 ч висел "висяком" 04.09)
    "claude",                   # сам агент и его демон
    "node",                     # тулинг
)

# НАБЛЮДАТЕЛИ ЛОГОВ - третий случай, найденный вторым живым прогоном. Он
# показал четыре осиротевших `tail -F` и `grep --line-buffered` на наших
# логах, живущих СЕМЬ-ВОСЕМЬ СУТОК после сессий, которые их запустили. Звать
# их висяками неверно: их работа и есть ждать файл, они не «стоят», они
# делают ровно то, для чего запущены. Но осиротевший наблюдатель - мусор:
# он держит хэндл на лог, который давно никто не читает, и переживёт сколько
# угодно перезапусков. Поэтому отдельная строка отчёта, а не тревога:
# смешать их с настоящим висяком значит приучить читателя пролистывать.
WAITERS = ("tail.exe", "tail -f", "tail -F", "grep.exe", "--line-buffered",
           "less.exe",
           # ФИЛЬТРЫ КОНВЕЙЕРА (06.10): sed -u из строки наблюдателя Monitor (две штуки, 41-101 минута, ушли ассистенту двумя сигналами) и cut/head/wc/tee из брошенных конвейеров
           # (cut пролежал 14 часов) - ждущие по ремеслу: они пересылают поток и сами ничего не считают. Висит их ИСТОЧНИК (в тот раз ls на каталоге run_catalog), и он называется
           # отдельной тревогой; фильтр рядом с ним - второй сигнал о том же. Узкие шаблоны (с флагом), чтобы не накрыть чужую команду с тем же именем.
           "sed.exe -u", "cut.exe -c", "head.exe -", "wc.exe -l", "tee.exe -a")

# Осиротевший наблюдатель старше этого - уже мусор, а не хвост живой работы.
WAITER_DEBRIS_MIN = 24 * 60.0

# ЖИВОЙ БОТ ДОКАЗЫВАЕТ ЖИЗНЬ ПУЛЬСОМ, А НЕ ПРОЦЕССОРОМ. 04.09 сторож два
# утра подряд будил оператора висяком pid 3168 - это был живой бот Альфы
# (live_bot_demo.py --config live_alfa.json). Он ждёт тиков, между ними не
# ест CPU, родитель-пусковик давно вышел - по всем трём признакам этого
# прибора он неотличим от трупа. При этом каждые пять минут он пишет
# heartbeat в <state_dir>/alerts.log, и ЭТО его признак жизни. Внести бота в
# IDLE_OK было бы ошибкой в другую сторону: health_sweep пульс ботов не
# смотрит вовсе, и настоящий BOT FROZEN стал бы невидим. Поэтому пульс
# снимается в snapshot(), а судья читает его: свежий - жив, молчит - висяк,
# сколько бы CPU он ни жёг.
LIVE_BOT_MARK = "live_bot_demo.py"
PULSE_STALE_MIN = 20.0          # четыре пропущенных пятиминутных пульса


def live_bot_pulse_min(cmdline: str, now: float | None = None):
    """Возраст пульса в минутах для процессов, доказывающих жизнь ЛОГОМ;
    None - к этому процессу правило не относится.

    Два класса, найденные одним утром 04.09:
      * живой бот (live_bot_demo.py --config X): пульс в <state_dir>/alerts.log;
      * отвязанная цепочка (logs/detached/<имя>.py): она спит между опросами
        фермы и каждые пять минут пишет в logs/<имя>.log. Шесть таких
        стояли «висяками» весь день - с нулевым CPU и мёртвым родителем, как
        и положено ждущей цепочке.
    Не прочитать лог у процесса этих классов - не «не применимо», а тревога:
    возвращается бесконечность, чтобы судья его пометил."""
    import re
    cmd = cmdline or ""
    low = cmd.lower()
    log = None
    if LIVE_BOT_MARK in low:
        import json
        m = re.search(r"--config\s+(\S+)", cmd)
        if not m:
            return float("inf")
        try:
            cfg = json.load(io.open(m.group(1).strip('"'), encoding="utf-8"))
            log = os.path.join(cfg["state_dir"], "alerts.log")
        except Exception:                                     # noqa: BLE001
            return float("inf")
    else:
        # без обратных слэшей в образце: 04.09 класс [/\] покалечился при
        # записи и уронил проверку - сторож проглотил исключение как
        # "проблем нет". Путь нормализуется, образец остаётся простым.
        m = re.search(r"logs/detached/([\w\-]+)\.py", cmd.replace("\\", "/"))
        if m:
            log = os.path.join(ROOT, "logs", m.group(1) + ".log")
            # У ЦЕПОЧКИ ПУТЬ К ЛОГУ - ДОГАДКА ПО СОГЛАШЕНИЮ, у бота - из его
            # конфига. Отсутствие лога значит разное: у бота беда, у цепочки -
            # что соглашение нарушено (t199_collect_and_stage2 пишет в
            # t199_collect2.log) и пульс НЕИЗВЕСТЕН. Неизвестное судится старым
            # правилом, а не объявляется тревогой: 04.09 обратное решение
            # озвучило оператору живую цепочку.
            if not os.path.exists(log):
                return None
    if log is None:
        return None
    try:
        return ((now or time.time()) - os.path.getmtime(log)) / 60.0
    except Exception:                                         # noqa: BLE001
        return float("inf")


def is_waiter(cmdline: str) -> bool:
    low = (cmdline or "").lower().strip()
    if any(m.lower() in low for m in WAITERS):
        return True
    # ГОЛАЯ ОБОЛОЧКА - тоже наблюдатель: интерактивный powershell/cmd/bash
    # ждёт ввода, и это его работа. Третий живой прогон пометил висяком
    # `powershell.exe` без единого аргумента. Но оболочка С ЗАДАНИЕМ
    # (-Command, -File, -c) это уже прогон, и её молчание - вопрос.
    base = os.path.basename(low.split(" ")[0]) if low else ""
    if base in ("powershell.exe", "pwsh.exe", "cmd.exe", "bash.exe",
                "sh.exe", "powershell", "bash"):
        rest = low.split(" ", 1)[1] if " " in low else ""
        if not any(f in rest for f in ("-command", "-file", "-c ", "-encoded")):
            return True
    return False


# ОБЛАСТЬ НАДЗОРА, добавлена сразу после первого живого прогона: без неё
# сторож пометил Firefox, conhost, dashost и системный TextInputHost - все с
# нулевым приростом и все совершенно здоровые. Это лабораторный сторож, а не
# системный монитор, и область у него ровно одна: то, что запущено ИЗ ЭТОГО
# дерева. Признак - рабочий каталог процесса внутри ROOT либо упоминание
# наших модулей в командной строке; именно рабочим каталогом висяк pid 10488
# и был опознан как наш. Свойство, ради которого так: НОВЫЙ вид прогона
# попадает под надзор сам, потому что запускается отсюда же.
# Наши модули - опознаются по имени в команде.
MINE_MODULES = ("python_bridge", "scripts" + os.sep, "scripts/", "pytest")

# Наши каталоги - опознаются по ОТНОСИТЕЛЬНОМУ пути в любом аргументе.
MINE_DIRS = ("logs", "run_catalog", "tick_cache", "docs", "sets_tlap_2738")


def _arg_is_ours(arg: str) -> bool:
    """Один аргумент: указывает ли он внутрь нашего дерева.

    РАЗЛИЧЕНИЕ, купленное ложным срабатыванием в самопроверке: абсолютный
    путь обязан лежать ВНУТРИ ROOT, а относительный - начинаться с нашего
    каталога. Без этого маркер "logs/" метит и C:/Windows/Logs/CBS/CBS.log,
    то есть сторож начинает судить систему. Относительный путь мы считаем
    своим потому, что его смысл задаёт рабочий каталог, а в нашем контексте
    это и есть наше дерево.
    """
    a = (arg or "").strip().strip('"').replace("\\", "/")
    if not a or a.startswith("-"):
        return False
    low = a.lower()
    if os.path.isabs(a) or (len(a) > 2 and a[1] == ":"):
        try:
            return os.path.commonpath([os.path.abspath(a),
                                       ROOT]) == ROOT
        except (ValueError, OSError):
            return False
    head = low.split("/")[0]
    return head in MINE_DIRS


def is_mine(cmd: str, cwd: str | None) -> bool:
    """Наш ли процесс: по рабочему каталогу, нашим модулям или нашим путям.

    ТРЕТИЙ ПРИЗНАК ДОБАВЛЕН ПОСЛЕ СВЕРКИ С СОСЕДНЕЙ СЕССИЕЙ 31.08: сторож
    насчитал ПЯТЬ осиротевших наблюдателей, а на машине их было ТРИДЦАТЬ ТРИ.
    У grep рабочий каталог часто недоступен (psutil бросает), а в команде у
    него регулярка вида ^\[(v6|wf)/ - ни "scripts", ни "python_bridge" там
    нет. Наш процесс, следящий за нашим логом, оказывался чужим.
    Цена промаха не нулевая: 13 из тех тридцати трёх сожгли по 2900-3270
    секунд процессора каждый, около 40 тысяч суммарно - 6.5 процента ядра
    круглосуточно, украденные у идущих кампаний. И это ХУЖЕ, чем не проверять
    вовсе: "5 из 33" выглядит как проверенное.
    """
    if cwd:
        try:
            if os.path.commonpath([os.path.abspath(cwd), ROOT]) == ROOT:
                return True
        except (ValueError, OSError):
            pass
    low = (cmd or "").lower()
    if ROOT.lower() in low:
        return True
    if any(m.lower() in low for m in MINE_MODULES):
        return True
    return any(_arg_is_ours(x) for x in (cmd or "").split())


# Долгоживущим считаем то, что живёт дольше этого. Прогон, стоящий полчаса,
# уже подозрителен; всё, что моложе, слишком часто просто стартует.
MIN_AGE_MIN = 30.0

# Ниже этого приращения за интервал считаем, что счётчик не двинулся.
# Не ноль: планировщик даёт крохи даже спящему процессу.
EPS_CPU_S = 0.05


def is_idle_ok(cmdline: str) -> bool:
    """Разрешено ли этому процессу простаивать."""
    low = (cmdline or "").lower().replace("\\", "/")           # the same script is launched with either kind of slash
    return any(m.lower() in low for m in IDLE_OK)


def suspects(before: dict, after: dict, interval_s: float,
             min_age_min: float = MIN_AGE_MIN,
             eps: float = EPS_CPU_S) -> tuple[list, list]:
    """Два снимка -> (подозрительные, выброшенные по смене тождества).

    Снимок: {pid: {"cpu": сек, "birth": отметка, "age_min": мин,
                   "cmd": строка, "orphan": bool}}
    Чистая функция: сама ничего не измеряет, поэтому проверяема без
    процессов на машине - ровно то, чего не хватало прежнему сторожу.
    """
    bad, dropped, debris = [], [], []
    for pid, a in before.items():
        b = after.get(pid)
        if b is None:
            continue
        if a.get("birth") != b.get("birth"):
            # ТОТ ЖЕ НОМЕР, ДРУГОЙ ПРОЦЕСС - замер недействителен целиком.
            dropped.append({"pid": pid, "was": a.get("cmd"),
                            "now": b.get("cmd")})
            continue
        if not is_mine(b.get("cmd") or "", b.get("cwd")):
            continue
        cmd_b = b.get("cmd") or ""
        age = float(b.get("age_min") or 0.0)
        if is_waiter(cmd_b):
            # Ждать - его работа. Мусором он становится, только осиротев и
            # надолго; тревогой не становится никогда.
            if b.get("orphan") and age >= WAITER_DEBRIS_MIN:
                debris.append({"pid": pid, "cmd": cmd_b, "age_min": age})
            continue
        if is_idle_ok(cmd_b):
            continue
        if b.get("farm_link"):
            # ЖДЁТ ФЕРМУ - ЭТО ЕГО РАБОТА (T-484 п.3, триаж ассистента 28.09): под процессом живёт ssh к ферме, то есть
            # драйвер подачи ждёт свои задания. Досчёт T-366 так "простоял" восемь часов в тревогах, а на деле
            # держал три соединения с фермой и получал карточки.
            continue
        pulse = b.get("pulse_min")
        if pulse is not None:
            # живой бот: судим по пульсу, CPU и родитель тут ни при чём
            if pulse <= PULSE_STALE_MIN:
                continue
            bad.append({"pid": pid, "cmd": b.get("cmd"),
                        "age_min": float(b.get("age_min") or 0.0),
                        "delta_cpu": float(b.get("cpu") or 0.0) - float(a.get("cpu") or 0.0),
                        "orphan": bool(b.get("orphan")), "interval_s": interval_s,
                        "reason": "ПУЛЬС МОЛЧИТ %.0f мин (лог не обновлялся)" % pulse
                        if pulse != float("inf") else
                        "ПУЛЬС НЕ ЧИТАЕТСЯ (конфиг или alerts.log недоступны)"})
            continue
        if age < min_age_min:
            continue
        if not b.get("orphan"):
            # ЖИВОЙ РОДИТЕЛЬ - ЗНАЧИТ ЕСТЬ ОТВЕТСТВЕННЫЙ, и молчание ребёнка
            # это вопрос к нему, а не к ребёнку. Поймано живым прогоном:
            # сторож пометил `ssh -i remote_ed25519` с нулевым
            # приростом за 40 минут - а это дочерний ssh ИДУЩЕЙ кампании,
            # ждущий ответа фермы. Ждать в этот момент - ровно его работа.
            # Класс, ради которого прибор заведён, - именно ОСИРОТЕВШИЕ: у
            # них вывод не читает никто и не прочтёт никогда. Застой прогона
            # с живым родителем это чужая работа (procwatch по своему
            # списку), и делать её здесь значит удвоить тревоги без нового
            # знания.
            continue
        delta = float(b.get("cpu") or 0.0) - float(a.get("cpu") or 0.0)
        if delta > eps:
            continue
        bad.append({"pid": pid, "cmd": b.get("cmd"),
                    "age_min": float(b.get("age_min") or 0.0),
                    "delta_cpu": delta, "orphan": bool(b.get("orphan")),
                    "interval_s": interval_s})
    return bad, dropped, debris


def snapshot() -> dict:
    """Живой снимок. Тождество - пара (pid, create_time), как велит урок."""
    try:
        import psutil
    except ImportError:
        return {}
    now = time.time()
    mine = {os.getpid()}
    try:
        mine |= {p.pid for p in psutil.Process(os.getpid()).parents()}
    except Exception:                                         # noqa: BLE001
        pass
    out = {}
    for proc in psutil.process_iter(["pid", "cmdline", "create_time", "ppid"]):
        info = proc.info
        pid = info.get("pid")
        if pid in mine:
            continue
        argv = info.get("cmdline") or []
        cmd = " ".join(argv)
        if not cmd:
            continue
        birth = info.get("create_time")
        try:
            t = proc.cpu_times()
            cpu = t.user + t.system
        except Exception:                                     # noqa: BLE001
            continue
        try:
            cwd = proc.cwd()
        except Exception:                                     # noqa: BLE001
            cwd = None
        ppid = info.get("ppid") or 0
        orphan = True
        if ppid:
            try:
                orphan = not psutil.pid_exists(ppid)
            except Exception:                                 # noqa: BLE001
                orphan = False
        out[pid] = {"cpu": cpu, "birth": birth, "cmd": cmd, "cwd": cwd,
                    "age_min": (now - (birth or now)) / 60.0,
                    "orphan": orphan, "ppid": ppid,
                    "pulse_min": live_bot_pulse_min(cmd, now)}
    return with_subtree(out)


FARM_MARKS = ("remote_ed25519", "worker@192.0.2.40")


def with_subtree(snap: dict) -> dict:
    """T-484 item 3 (28.09): two facts a single process's CPU cannot tell.
      farm_link - an ssh to the farm lives in the subtree: a farm-feeding driver waits for its jobs, that is its
                  work (the T-366 re-run held three farm connections while the sweep called it stalled for 8 h);
      nohup     - a nohup wrapper never spends CPU itself; its work is its child's, so its cpu becomes the
                  subtree's (the wrapper is the orphan, the child has a live parent and is never judged).
    Pure over the snapshot dict, so the self-test needs no processes."""
    kids = {}
    for pid, e in snap.items():
        kids.setdefault(e.get("ppid") or 0, []).append(pid)

    def descendants(pid):
        seen, stack = [], list(kids.get(pid, []))
        while stack:
            c = stack.pop()
            if c in seen or c == pid:
                continue
            seen.append(c)
            stack.extend(kids.get(c, []))
        return seen
    for pid, e in snap.items():
        sub = descendants(pid)
        e["farm_link"] = any(any(m in (snap[c].get("cmd") or "") for m in FARM_MARKS)
                             and "ssh" in (snap[c].get("cmd") or "").lower() for c in sub)
        # the executable may sit under "C:\Program Files\...", so the first space-split token is no argv0
        if _NOHUP_RE.search((e.get("cmd") or "").replace("\\", "/").lower()):
            e["cpu"] = float(e.get("cpu") or 0.0) + sum(float(snap[c].get("cpu") or 0.0) for c in sub)
    return snap


_NOHUP_RE = re.compile(r"(^|/)nohup(\.exe)?\s")


def scan(interval_s: float = 8.0, min_age_min: float = MIN_AGE_MIN):
    a = snapshot()
    if not a:
        return [], [], []
    time.sleep(interval_s)
    b = snapshot()
    return suspects(a, b, interval_s, min_age_min)


def report(bad: list, dropped: list, debris: list, interval_s: float) -> int:
    if dropped:
        print("ЗАМЕРЫ ВЫБРОШЕНЫ (номер переиспользован, это другой процесс):")
        for d in dropped:
            print("  pid %s: было %s -> стало %s"
                  % (d["pid"], (d["was"] or "")[:40], (d["now"] or "")[:40]))
        print()
    if debris:
        print("ОСИРОТЕВШИЕ НАБЛЮДАТЕЛИ ЛОГОВ - не висяки, но мусор:")
        for d in debris:
            print("  pid %-6s живёт %5.1f сут  %s"
                  % (d["pid"], d["age_min"] / 1440.0, (d["cmd"] or "")[:64]))
        print("  (их работа - ждать файл; осиротев, они ждут вечно)")
        print()
    if not bad:
        print("висяков не найдено (интервал %.0f с)" % interval_s)
        return 0
    print("ПОДОЗРЕНИЕ НА ВИСЯК - счётчик не двинулся, а простаивать не должен:")
    for p in bad:
        print("  pid %-6s живёт %6.0f мин  прирост CPU %+.3f с  %s%s"
              % (p["pid"], p["age_min"], p["delta_cpu"],
                 "СИРОТА " if p["orphan"] else "",
                 (p["cmd"] or "")[:70]))
    print()
    print("Прежде чем снимать: сирота с нулевым приростом и открытыми")
    print("временными файлами - почти наверняка труп, но процесс, ждущий")
    print("ввода или сети, выглядит так же. Смотреть на то, чем он занят.")
    return 0


def self_test() -> int:
    base = {"birth": 100.0, "age_min": 180.0, "orphan": True, "cwd": ROOT}
    # 1. ВИСЯК: долгий, не простаивающий по роли, счётчик стоит
    a = {10488: dict(base, cpu=6.1, cmd="python -m pytest tests -q")}
    b = {10488: dict(base, cpu=6.1, cmd="python -m pytest tests -q")}
    bad, dropped, _deb = suspects(a, b, 8.0)
    assert len(bad) == 1 and bad[0]["pid"] == 10488, bad
    assert not dropped

    # 2. ЗДОРОВЫЙ СЕРВЕР с тем же нулевым приростом - НЕ висяк. Это и есть
    # причина, по которой одного приращения мало: 0.2 с/ч у http.server за
    # восемь секунд замера дают 0.0004 с, то есть ноль.
    a = {6516: dict(base, cpu=1.0, cmd="python -m http.server 5173 -d web")}
    b = {6516: dict(base, cpu=1.0004, cmd="python -m http.server 5173 -d web")}
    bad, _, _deb = suspects(a, b, 8.0)
    assert not bad, "простаивающий сервер помечен висяком: %r" % bad

    # 2-тер. ОКНО ЖИВЫХ БОТОВ (T-541, T-546): gui/live_server.py ждёт запросов сутками. 04.10 его pid 15904 дважды ушёл оператору "висяком"
    # (630 и 770 мин без прироста CPU, записи ассистента 11:56 и 14:17). Путь в командной строке бывает и с прямыми косыми (старый запуск),
    # и с обратными (запуск через scripts/live_gui_window.py), совпадение не должно зависеть от этого.
    for cmd in ("python.exe -X utf8 gui/live_server.py --port 8790",
                "C:\\Python310\\python.exe -X utf8 C:\\Users\\x\\Nevod\\gui\\live_server.py --port 8790"):
        a = {15904: dict(base, cpu=2.0, age_min=770.0, cmd=cmd)}
        bad, _, _deb = suspects(a, a, 8.0)
        assert not bad, "сервер окна живых ботов помечен висяком (%s): %r" % (cmd, bad)
    # ...а чужой скрипт с похожим именем простаивать не разрешено
    a = {15905: dict(base, cpu=2.0, age_min=770.0, cmd="python.exe -X utf8 gui/live_server_copy_of_nothing.py")}
    bad, _, _deb = suspects(a, a, 8.0)
    assert len(bad) == 1, bad

    # 2-кватер (06.10). Фильтры конвейера - ждущие, а не висяки: sed -u из строки наблюдателя Monitor (pid 12636 и 14968, 41-101 мин) и cut/head/wc/tee из брошенных конвейеров
    # ушли ассистенту сигналами, хотя висел только их источник (ls на каталоге run_catalog, pid 14596, 47-87 мин) - и он назван отдельной тревогой
    for cmd in (r"C:\Program Files\Git\usr\bin\sed.exe -u s/^/[STAN] /", r"C:\Program Files\Git\usr\bin\cut.exe -c1-200", r"C:\Program Files\Git\usr\bin\head.exe -20",
                r"C:\Program Files\Git\usr\bin\wc.exe -l", r"C:\Program Files\Git\usr\bin\tee.exe -a logs\x.log"):
        a = {31337: dict(base, cpu=0.05, age_min=101.0, cmd=cmd)}
        bad, _, _deb = suspects(a, a, 8.0)
        assert not bad, "фильтр конвейера помечен висяком (%s): %r" % (cmd, bad)
    # ...а повисший источник конвейера остаётся висяком, как и чужой sed без флага потока
    a = {31338: dict(base, cpu=0.0, age_min=47.0, cmd=r"C:\Program Files\Git\usr\bin\ls.exe run_catalog/AUDNZD_community/x")}
    bad, _, _deb = suspects(a, a, 8.0)
    assert len(bad) == 1, bad
    a = {31339: dict(base, cpu=0.0, age_min=47.0, cmd=r"C:\Program Files\Git\usr\bin\sed.exe -i s/a/b/ file.txt")}
    bad, _, _deb = suspects(a, a, 8.0)
    assert len(bad) == 1, bad

    # 2-бис. ЖИВОЙ РОДИТЕЛЬ снимает вопрос: тот же нулевой прирост, но за
    # процессом кто-то следит. Числа настоящего ложного срабатывания.
    ssh = {21700: dict(base, cpu=3.0, orphan=False, age_min=40.0,
                       cmd="ssh -i remote_ed25519 -o BatchMode=yes")}
    bad, _d, _deb = suspects(ssh, ssh, 8.0)
    assert not bad, "процесс с живым родителем помечен висяком: %r" % bad
    # ...а осиротев, тот же самый ssh уже вопрос
    ssh_orph = {21700: dict(ssh[21700], orphan=True)}
    bad, _d, _deb = suspects(ssh_orph, ssh_orph, 8.0)
    assert len(bad) == 1, bad

    # 3. РАБОТАЮЩИЙ прогон не помечается
    a = {19004: dict(base, cpu=100.0, cmd="python optimize_supervisor.py")}
    b = {19004: dict(base, cpu=107.0, cmd="python optimize_supervisor.py")}
    bad, _, _deb = suspects(a, b, 8.0)
    assert not bad, bad

    # 4. МОЛОДОЙ процесс не судится: только что стартовавший ещё вправе молчать
    a = {777: dict(base, cpu=0.0, age_min=3.0, cmd="python t.py")}
    b = {777: dict(base, cpu=0.0, age_min=3.1, cmd="python t.py")}
    bad, _, _deb = suspects(a, b, 8.0)
    assert not bad, bad

    # 4-бис (T-484 п.3, 28.09). Обёртка nohup досчёта T-366: сама CPU не тратит, её ребёнок-драйвер ждёт ферму
    # и держит ssh к ней - это работа, а не висяк. Числа настоящего ложного срабатывания (pid 9012, 20:01).
    def tree(child_cpu, ssh):
        t = {9012: dict(base, cpu=0.015, ppid=1, cmd=r"C:\Program Files\Git\usr\bin\nohup.exe python -X utf8 "
                                                     "scripts/t366_rescue.py --run"),
             20212: dict(base, cpu=child_cpu, ppid=9012, orphan=False,
                         cmd=r"C:\Python310\python.exe -X utf8 scripts/t366_rescue.py --run")}
        if ssh:
            t[13384] = dict(base, cpu=0.2, ppid=20212, orphan=False,
                            cmd="ssh -i remote_ed25519 -o BatchMode=yes worker@192.0.2.40 c")
        return with_subtree(t)
    bad, _d, _deb = suspects(tree(16.3, True), tree(16.3, True), 8.0)
    assert not bad, "драйвер, ждущий ферму, помечен висяком: %r" % bad
    # ...обёртка, чей ребёнок считает (без фермы), тоже не висяк - судится CPU поддерева
    bad, _d, _deb = suspects(tree(100.0, False), tree(107.0, False), 8.0)
    assert not bad, "обёртка считающего прогона помечена висяком: %r" % bad
    # ...а обёртка, чей ребёнок стоит и фермы не ждёт, - по-прежнему вопрос
    bad, _d, _deb = suspects(tree(16.3, False), tree(16.3, False), 8.0)
    assert [x["pid"] for x in bad] == [9012], bad

    # 5. ГЛАВНОЕ: номер переиспользован - замер выбрасывается, а НЕ читается
    # как рост или падение. Числа настоящие: pid 15924 был terminal64 с 411 с,
    # через час стал скриптом проверки с 653 с.
    a = {15924: {"cpu": 411.0, "birth": 1.0, "age_min": 90.0,
                 "cmd": "terminal64.exe /portable", "orphan": False}}
    b = {15924: {"cpu": 653.0, "birth": 2.0, "age_min": 5.0,
                 "cmd": "python scripts/t182_integrity.py", "orphan": False}}
    bad, dropped, _deb = suspects(a, b, 8.0)
    assert not bad and len(dropped) == 1, (bad, dropped)

    # 6. И обратный, более опасный случай: живой процесс на переиспользованном
    # номере показал бы ПАДЕНИЕ счётчика и уехал в убитые
    a = {15924: {"cpu": 653.0, "birth": 1.0, "age_min": 90.0,
                 "cmd": "python long_run.py", "orphan": True}}
    b = {15924: {"cpu": 2.0, "birth": 9.0, "age_min": 1.0,
                 "cmd": "python long_run.py", "orphan": True}}
    bad, dropped, _deb = suspects(a, b, 8.0)
    assert not bad and len(dropped) == 1, (bad, dropped)

    # 7-бис. НАБЛЮДАТЕЛЬ ЛОГА не висяк, даже стоя намертво: ждать - его
    # работа. Но осиротев на неделю, он попадает в мусор отдельной строкой.
    watcher = {21688: dict(base, cpu=0.0, age_min=8080.0,
                           cmd="C:/Git/usr/bin/tail.exe -f logs/t158.log")}
    bad, _d, debris = suspects(watcher, watcher, 8.0)
    assert not bad, "наблюдатель лога назван висяком: %r" % bad
    assert len(debris) == 1 and debris[0]["pid"] == 21688, debris
    # ...а не осиротевший наблюдатель не мусор вовсе
    live_watcher = {2: dict(base, cpu=0.0, age_min=8080.0, orphan=False,
                            cmd="tail.exe -f logs/x.log")}
    bad, _d, debris = suspects(live_watcher, live_watcher, 8.0)
    assert not bad and not debris, (bad, debris)

    # 7-трижды. ГОЛАЯ ОБОЛОЧКА ждёт ввода - не висяк; оболочка с заданием -
    # обычный прогон и судится наравне со всеми.
    # ЖИВОЙ БОТ: свежий пульс оправдывает и сиротство, и нулевой CPU
    bot = {7: dict(base, cpu=0.0, age_min=2673.0, orphan=True,
                   cmd="python -X utf8 scripts/live_bot_demo.py --config C:/x/live_alfa.json",
                   pulse_min=3.0)}
    bad, _d, _x = suspects(bot, bot, 8.0)
    assert not bad, ("живой бот со свежим пульсом помечен висяком", bad)
    # ...а молчащий пульс - висяк, даже если CPU идёт
    bot_stale = {7: dict(bot[7], pulse_min=45.0)}
    bot_stale_after = {7: dict(bot_stale[7], cpu=5.0)}
    bad, _d, _x = suspects(bot_stale, bot_stale_after, 8.0)
    assert bad and "ПУЛЬС МОЛЧИТ" in bad[0]["reason"], ("молчащий пульс не пойман", bad)
    # ОТВЯЗАННАЯ ЦЕПОЧКА: тот же закон - свежий лог оправдывает простой
    chain = {8: dict(base, cpu=0.0, age_min=604.0, orphan=True,
                     cmd="C:/Python310/python.exe -X utf8 -u logs/detached/t199_depth_map.py",
                     pulse_min=4.0)}
    bad, _d, _x = suspects(chain, chain, 8.0)
    assert not bad, ("ждущая цепочка со свежим логом помечена висяком", bad)
    assert live_bot_pulse_min("python -u logs/detached/nope_zz.py") is None
    assert live_bot_pulse_min("python live_bot_demo.py --config Z:/none.json") == float("inf")
    assert live_bot_pulse_min("python scripts/other.py") is None
    assert is_waiter("powershell.exe")
    assert is_waiter("C:/Windows/System32/cmd.exe")
    assert not is_waiter("powershell.exe -File deploy.ps1")
    assert not is_waiter("powershell.exe -Command Get-Process")

    # 7. Разрешение простаивать - по подстроке команды, регистр не важен
    assert is_idle_ok("C:/py.exe -m HTTP.Server 8000")
    assert not is_idle_ok("python -m pytest tests")

    # 8-бис. НАШ ЛОГ - НАШ ПРОЦЕСС, даже если рабочий каталог недоступен.
    # Ровно те команды, на которых сторож промахнулся: рабочий каталог None,
    # модулей в строке нет, но путь к нашему логу есть.
    assert is_mine("C:/Git/usr/bin/tail.exe -F logs/wf40a_f3.log", None)
    assert is_mine("grep.exe -E --line-buffered x logs/t158_dose.log", None)
    assert is_mine("tail.exe -f run_catalog/V6/x.json", None)
    # ...и граница не размыта: чужой АБСОЛЮТНЫЙ путь остаётся чужим, хотя в
    # нём тоже есть и "logs", и ".log" - на этом первая редакция и упала
    assert not is_mine("tail.exe -f C:/Windows/Logs/CBS/CBS.log", "C:/Windows")
    assert not _arg_is_ours("C:/Windows/Logs/CBS/CBS.log")
    assert _arg_is_ours("logs/x.log") and not _arg_is_ours("--line-buffered")

    # 8. ЧУЖОЕ НЕ СУДИМ. Первый живой прогон пометил Firefox, conhost и
    # dashost - все здоровые, все с нулевым приростом. Область надзора это
    # наше дерево, и вот доказательство обеими сторонами.
    assert not is_mine("C:/Program Files/Mozilla Firefox/firefox.exe -contentproc",
                       "C:/Program Files/Mozilla Firefox")
    assert is_mine("python -X utf8 -m pytest tests -q", ROOT)
    assert is_mine("python -m python_bridge.manager.daemon", None)
    chuzhoy = {999: {"cpu": 5.0, "birth": 1.0, "age_min": 900.0,
                     "cmd": "firefox.exe -contentproc", "orphan": True,
                     "cwd": "C:/Program Files"}}
    bad, _, _deb = suspects(chuzhoy, chuzhoy, 8.0)
    assert not bad, "чужой процесс помечен висяком: %r" % bad

    print("самопроверка orphan_stalls: OK (висяк найден, простаивающий сервер "
          "не оболган, наблюдатель лога не оболган но виден как мусор, "
          "молодой не судится, чужое дерево не судится, "
          "переиспользованный номер выброшен в обе стороны)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--interval", type=float, default=8.0)
    ap.add_argument("--min-age-min", type=float, default=MIN_AGE_MIN)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    bad, dropped, debris = scan(a.interval, a.min_age_min)
    return report(bad, dropped, debris, a.interval)


if __name__ == "__main__":
    raise SystemExit(main())
