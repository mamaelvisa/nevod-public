# -*- coding: utf-8 -*-
"""T-096: запустить длинный прогон ВНЕ дерева сессии, чтобы он её пережил.

ЗАЧЕМ. Прогон, запущенный из чата, умирает вместе с сессией: 16.08 так
потерялись пересчёт FX (47 минут, 27 карточек из 540) и оркестратор
walk-forward. Переживает сессию только то, чем владеет демон очереди, а слот у
него ОДИН, и walk_forward в него ставить нельзя - он кладёт туда по тикету на
фолд и заблокировал бы собственные кампании.

ЧТО ДЕЛАЕТ КОМАНДА: создаёт РАЗОВОЕ задание планировщика, запускает его и СРАЗУ
снимает будущий триггер. Разовое задание годится тем, что поднимает процесс вне
дерева сессии - родитель у него служба планировщика, а не оболочка.

ТРИ МИНЫ, ВСЕ ПОСТАВЛЕНЫ САМИМИ СОБОЙ 16.08 И ЗДЕСЬ ОБЕЗВРЕЖЕНЫ:

* ПУТЬ 8.3 ОБЯЗАТЕЛЕН. Корень репозитория кириллический, а .cmd читается в
  OEM-кодировке. Короткий путь СПРАШИВАЕТСЯ у системы, а не переписывается из
  памяти: вписанная руками константа верна ровно до первого переименования.
* /run НЕ СНИМАЕТ НАЗНАЧЕННЫЙ ТРИГГЕР. Оба задания 16.08 несли Next Run Time
  23:59 того же дня, то есть в полночь подняли бы ВТОРУЮ копию поверх живых
  прогонов - для писателя карточек это два писателя на один файл. Поэтому
  задание отключается СРАЗУ после запуска, и отключение проверяется.
* .CMD ДОЛЖЕН ЛЕЖАТЬ В ДЕРЕВЕ. Оба задания 16.08 указывали на .cmd во
  ВРЕМЕННОМ каталоге сессии, который подметается: пережить перезагрузку они не
  могли в принципе. Обёртка пишется в logs/detached/.

И ОБРАТНОЕ ПРАВИЛО, для чужих рук: статус задания Running - это ЖИВОЙ ПРОГОН,
поэтому schtasks /end или /delete по нему гасит дерево процессов вместе с
прогоном. Останавливать надо ПРОЦЕСС (это и делает --stop), а не задание.

МАРКЕР ПРОГОНА (T-228, 06.09.2026). Блэкаут 06.09 показал дыру ровно в этом
месте: boot_recovery.ps1 поднимает ботов, очередь и сторожей, а отцепленные
прогоны - нет, потому что предъявить ему было нечего ("маркеров активных
кампаний нет - перезапускать нечего", а пересчёт T-169 на 95 ног и пакет
T-215 шли именно отсюда). Теперь каждый пуск кладёт рядом с обёрткой
logs/detached/<имя>.marker.json, а САМА ОБЁРТКА снимает его ровно при коде 0.
Отсюда читается однозначно: маркер, лежащий на загрузке, означает "прогон
шёл, когда машина умерла (или упал)". См. --list-markers / --relaunch-markers.

КОНТРАКТ ПЕРЕЗАПУСКА - НА СТОРОНЕ ВЫЗЫВАЕМОГО. --relaunch-markers поднимает
ТУ ЖЕ команду тем же механизмом; продолжить с середины она обязана сама, по
своим ключам в catalogs/runs.json (так устроены драйверы лаборатории: ключ
ноги уже посчитан - карточка не пересчитывается). Прогон, который этого не
умеет, начнёт с нуля - это его свойство, а не свойство маркера.

    python -X utf8 scripts/detach_run.py --name t102 -- python -X utf8 scripts/t102_cutoff_sweep.py
    python -X utf8 scripts/detach_run.py --status
    python -X utf8 scripts/detach_run.py --stop t102
    python -X utf8 scripts/detach_run.py --list-markers
    python -X utf8 scripts/detach_run.py --relaunch-markers [--dry]
    python -X utf8 scripts/detach_run.py --self-test
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WRAP_DIR = os.path.join(ROOT, "logs", "detached")
LOG_DIR = os.path.join(ROOT, "logs")
PREFIX = "nevod_detached_"
MARKER_SUFFIX = ".marker.json"


def _ensure_dirs() -> None:
    """logs/ и logs/detached/ обязаны СУЩЕСТВОВАТЬ до построения обёртки.

    Не косметика: short_path() спрашивает 8.3-имя у файловой системы, а
    несуществующий путь она укоротить не может и возвращает длинный - то есть
    кириллический. Обёртка перестаёт быть ASCII и пуск отказывает. В свежем
    worktree (logs/ в .gitignore) на этом молча краснела и самопроверка.
    """
    os.makedirs(WRAP_DIR, exist_ok=True)
    os.makedirs(LOG_DIR, exist_ok=True)


def short_path(path: str) -> str:
    """Путь 8.3, СПРОШЕННЫЙ У СИСТЕМЫ.

    Именно спрошенный: короткое имя зависит от порядка создания каталогов на
    томе, поэтому константа в документе верна до первого переименования. Если
    том создан без 8.3-имён, вернётся длинный путь - и это надо увидеть, а не
    молча получить .cmd, который не запустится.
    """
    buf = ctypes.create_unicode_buffer(1024)
    n = ctypes.windll.kernel32.GetShortPathNameW(str(path), buf, 1024)
    return buf.value if n else str(path)


def wrapper_text(name: str, argv: list) -> str:
    """Обёртка .cmd: без эха, переход в корень 8.3, вызов с перенаправлением
    и СНЯТИЕ МАРКЕРА ровно при коде 0 (T-228).

    Сравнение "%RC%"=="0", а не `if errorlevel 1`: последнее читается как
    ">= 1" и пропустило бы ОТРИЦАТЕЛЬНЫЙ код (аварийный выход процесса,
    -1073741819) мимо ветки удаления - то есть самый интересный отказ выглядел
    бы штатным завершением и маркер снялся бы. Ветка одна и явная.
    """
    log = os.path.join(short_path(LOG_DIR), name + ".log")
    mark = os.path.join(short_path(WRAP_DIR), name + MARKER_SUFFIX)
    cmd = " ".join('"' + a + '"' if " " in a else a for a in argv)
    return ("@echo off\r\n"
            + "cd /d " + short_path(ROOT) + "\r\n"
            + cmd + " > \"" + log + "\" 2>&1\r\n"
            + "set RC=%errorlevel%\r\n"
            + "if \"%RC%\"==\"0\" del /q \"" + mark + "\"\r\n"
            + "exit /b %RC%\r\n")


def task_name(name: str) -> str:
    return PREFIX + name


# --- маркеры прогонов (T-228) ------------------------------------------------

def marker_path(name: str) -> str:
    return os.path.join(WRAP_DIR, name + MARKER_SUFFIX)


def write_marker(name: str, argv: list, pid=None, origin: str = "") -> str:
    """Положить маркер ДО пуска: маркер обязан пережить смерть машины в
    следующую секунду, поэтому он пишется раньше, чем задание запускается."""
    _ensure_dirs()
    rec = {
        "name": name,
        "argv": [str(a) for a in argv],
        "cwd": ROOT,
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "pid": pid,
        "task": task_name(name),
        "wrapper": os.path.join(WRAP_DIR, name + ".cmd"),
        "log": os.path.join(LOG_DIR, name + ".log"),
    }
    # ВЕРСИЯ КОДА В МАРКЕР (T-325, 17.09). Правка файла не догоняет процесс, который его
    # прочитал: 15.09 сервер очереди прожил 19.3 часа со старым кодом, 17.09 пять клиентов
    # подачи шли, пока драйвер под ними правился трижды. Маркер переживает смерть машины,
    # значит в нём и место отпечатку - иначе после блэкаута не сказать, чем это считалось.
    try:
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        from code_stamp import sha_file, core_sha
        script = next((str(a) for a in argv if str(a).endswith(".py")), "")
        if script:
            rec["driver_sha"] = sha_file(script if os.path.isabs(script)
                                         else os.path.join(ROOT, script))
        rec["core_sha"] = core_sha(ROOT)
    except Exception as exc:                                   # noqa: BLE001
        rec["code_stamp_error"] = str(exc)[:120]
    if origin:
        rec["relaunched_from"] = origin
    path = marker_path(name)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(rec, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    return path


def update_marker(name: str, **fields) -> None:
    """Дописать поля в СУЩЕСТВУЮЩИЙ маркер и никогда не воскрешать снятый.

    Проверка существования здесь - не вежливость: очень короткий прогон
    успевает выйти с кодом 0 и снять маркер РАНЬШЕ, чем сюда доедет pid, и
    слепая запись вернула бы на диск маркер уже завершённого прогона - то
    есть выдумала бы работу для следующей загрузки."""
    path = marker_path(name)
    if not os.path.exists(path):
        return
    try:
        with open(path, encoding="utf-8") as fh:
            rec = json.load(fh)
    except Exception:                                            # noqa: BLE001
        return
    if not isinstance(rec, dict):
        return
    rec.update(fields)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(rec, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def read_markers() -> list:
    """Все маркеры каталога, отсортированные по имени. Битый файл не роняет
    разбор - он называется вслух и пропускается."""
    out = []
    try:
        names = sorted(os.listdir(WRAP_DIR))
    except OSError:
        return out
    for fn in names:
        if not fn.endswith(MARKER_SUFFIX):
            continue
        path = os.path.join(WRAP_DIR, fn)
        try:
            with open(path, encoding="utf-8") as fh:
                rec = json.load(fh)
        except Exception as exc:                                 # noqa: BLE001
            print("маркер " + fn + " не прочитан (" + str(exc) + ") - пропускаю",
                  file=sys.stderr)
            continue
        if not isinstance(rec, dict):
            continue
        rec.setdefault("name", fn[:-len(MARKER_SUFFIX)])
        rec["_path"] = path
        out.append(rec)
    return out


def _norm(text: str) -> str:
    return " ".join(str(text).lower().replace("\\", "/").split())


def signature(m: dict) -> str:
    """Хвост команды без argv[0]: интерпретатор в таблице процессов бывает и
    `python`, и `C:\\Python310\\python.exe` - совпадать обязан аргумент, а не
    то, чем его запустили."""
    argv = [str(a) for a in (m.get("argv") or [])]
    tail = argv[1:] if len(argv) > 1 else argv
    return _norm(" ".join(tail))


def live_cmdlines() -> list:
    sys.path.insert(0, ROOT)
    import psutil
    out = []
    for p in psutil.process_iter(["pid", "cmdline"]):
        cl = p.info.get("cmdline") or []
        if cl:
            out.append(_norm(" ".join(cl)))
    return out


def marker_alive(m: dict, cmdlines: list) -> bool:
    """Жив ли прогон маркера. ТРИ признака, и перекос осознанный.

    Ошибиться можно в две стороны, и они не равны по цене: счесть живого
    мёртвым - это ВТОРОЙ писатель на тот же каталог карточек, счесть мёртвого
    живым - это всего лишь непроведённый перезапуск, который увидит оператор в
    --list-markers. Поэтому признаков три (хвост команды, имя обёртки, имя
    лога) и хватает любого: перекос в сторону "жив"."""
    sig = signature(m)
    name = str(m.get("name") or "")
    wrap = _norm(os.path.basename(str(m.get("wrapper") or (name + ".cmd"))))
    log = _norm(name + ".log")
    for cl in cmdlines:
        if sig and sig in cl:
            return True
        if wrap and wrap in cl:
            return True
        if log and log in cl:
            return True
    return False


def task_exists(name: str) -> bool:
    return _sch(["/query", "/tn", task_name(name)]).returncode == 0


def free_name(name: str, exists=None) -> str:
    """Свободное имя задания: t169 -> t169_r1 -> t169_r2.

    Числовой хвост НАРАЩИВАЕТСЯ, а не приписывается: иначе два блэкаута подряд
    дали бы t169_r1_r1, и связь с исходным именем терялась бы на третьем."""
    exists = exists or task_exists
    if not exists(name):
        return name
    m = re.match(r"^(.*)_r(\d+)$", name)
    base, start = (m.group(1), int(m.group(2)) + 1) if m else (name, 1)
    for i in range(start, start + 20):
        cand = base + "_r" + str(i)
        if not exists(cand):
            return cand
    raise SystemExit("свободного имени для " + name + " не нашлось за 20 попыток")


def _sch(args: list) -> subprocess.CompletedProcess:
    return subprocess.run(["schtasks"] + args, capture_output=True, text=True,
                          encoding="cp866", errors="replace")


HIDDEN_VBS = os.path.join(ROOT, "scripts", "run_hidden_cmd.vbs")


def task_action(wrap: str) -> str:
    """The scheduler action for a wrapper. Since 25.10.2026 (the operator: cmd windows keep flashing) the wrapper runs
    through wscript.exe + run_hidden_cmd.vbs, which owns no console, so a detached run no longer sits on the desktop as a
    cmd window for its whole life. Both paths are 8.3 (no spaces, no quoting). Without the vbs: the old direct action."""
    if os.path.exists(HIDDEN_VBS):
        return "wscript.exe //B //Nologo %s %s" % (short_path(HIDDEN_VBS), short_path(wrap))
    return short_path(wrap)


def launch(name: str, argv: list, origin: str = "") -> int:
    _ensure_dirs()
    wrap = os.path.join(WRAP_DIR, name + ".cmd")
    text = wrapper_text(name, argv)
    if not text.isascii():
        raise SystemExit("обёртка содержит не-ASCII: .cmd читается в OEM-кодировке, "
                         "и такой переход в корень отвалится молча")
    with open(wrap, "wb") as fh:
        fh.write(text.encode("ascii"))
    tn = task_name(name)
    # МАРКЕР ДО ПУСКА (T-228): если питание пропадёт между /create и /run,
    # маркер уже на диске - лишний перезапуск дешевле потерянного прогона.
    write_marker(name, argv, origin=origin)
    _sch(["/delete", "/tn", tn, "/f"])
    far = time.strftime("%H:%M", time.localtime(time.time() + 3600))
    r = _sch(["/create", "/tn", tn, "/tr", task_action(wrap), "/sc", "ONCE",
              "/st", far, "/f", "/rl", "HIGHEST"])
    if r.returncode != 0:
        print((r.stdout or "") + (r.stderr or ""), file=sys.stderr)
        raise SystemExit("не удалось создать задание " + tn)
    r = _sch(["/run", "/tn", tn])
    if r.returncode != 0:
        print((r.stdout or "") + (r.stderr or ""), file=sys.stderr)
        raise SystemExit("не удалось запустить задание " + tn)
    off = _sch(["/change", "/tn", tn, "/disable"])
    pid = _task_pid(name)
    if pid:
        update_marker(name, pid=pid)
    print("запущено: " + tn)
    print("  обёртка: " + wrap)
    print("  лог:     " + os.path.join(LOG_DIR, name + ".log"))
    print("  маркер:  " + marker_path(name)
          + (" (pid " + str(pid) + ")" if pid else " (pid не опознан)"))
    if off.returncode != 0:
        print("  ВНИМАНИЕ: задание НЕ отключилось - в назначенный час поднимется "
              "ВТОРАЯ копия поверх живой. Снять руками: "
              "Disable-ScheduledTask -TaskName " + tn, file=sys.stderr)
        return 1
    print("  будущий триггер снят")
    print("  остановить: python -X utf8 scripts/detach_run.py --stop " + name)
    return 0


def _task_pid(name: str, tries: int = 3, pause: float = 0.4):
    """pid процесса обёртки, если его удалось увидеть. Ищется по ИМЕНИ файла
    обёртки, а не по полному пути: задание запускается коротким путём 8.3, и
    длинный путь в командной строке процесса не появится никогда."""
    try:
        sys.path.insert(0, ROOT)
        import psutil
    except Exception:                                            # noqa: BLE001
        return None
    needle = (name + ".cmd").lower()
    for _ in range(tries):
        try:
            for p in psutil.process_iter(["pid", "cmdline"]):
                cl = " ".join(p.info.get("cmdline") or []).lower()
                if needle in cl:
                    return p.info["pid"]
        except Exception:                                        # noqa: BLE001
            return None
        time.sleep(pause)
    return None


def list_markers(cmdlines=None) -> int:
    markers = read_markers()
    if not markers:
        print("маркеров отцепленных прогонов нет")
        return 0
    if cmdlines is None:
        try:
            cmdlines = live_cmdlines()
        except Exception as exc:                                 # noqa: BLE001
            print("таблица процессов не прочитана (" + str(exc) + ")",
                  file=sys.stderr)
    print("маркеры отцепленных прогонов (" + str(len(markers)) + "):")
    for m in markers:
        if cmdlines is None:
            state = "живость неизвестна"
        else:
            state = "жив" if marker_alive(m, cmdlines) else "процесс не найден"
        print("  " + str(m.get("name")) + "  старт " + str(m.get("started_at") or "?")
              + "  [" + state + "]  " + " ".join(str(a) for a in (m.get("argv") or [])))
    return 0


#: СКОЛЬКО ЧАСОВ МАРКЕР СЧИТАЕТСЯ СВЕЖИМ (08.09.2026). Маркер снимается только
#: при коде 0, поэтому каждый убитый руками или упавший прогон оставляет его
#: лежать НАВСЕГДА. К вечеру 08.09 таких накопилось 18, и сухой прогон показал,
#: что первая же загрузка после блэкаута подняла бы их ВСЕ разом - восемнадцать
#: законченных исследований прыгнули бы на ферму одновременно. Отбой по возрасту
#: чинит это на смысле, а не на списке: после блэкаута поднимать надо то, что
#: РАБОТАЛО в момент гибели машины, а не то, что умерло позавчера.
STALE_HOURS = 3.0


def stamp_alive(cmdlines=None) -> int:
    """Отметить живые маркеры (last_seen=сейчас). Зовётся health_sweep каждые
    20 минут - это и есть пульс, по которому перезапуск отличает «шло, когда
    погас свет» от «умерло давно и больше не нужно»."""
    markers = read_markers()
    if not markers:
        return 0
    if cmdlines is None:
        try:
            cmdlines = live_cmdlines()
        except Exception:                                        # noqa: BLE001
            return 0
    n = 0
    for m in markers:
        if marker_alive(m, cmdlines):
            update_marker(str(m.get("name")), last_seen=time.strftime("%Y-%m-%dT%H:%M:%S"))
            n += 1
    return n


def _age_hours(stamp: str) -> float:
    """Возраст отметки в часах; неразобранная отметка считается бесконечно старой."""
    try:
        t = time.mktime(time.strptime(str(stamp)[:19], "%Y-%m-%dT%H:%M:%S"))
    except (ValueError, TypeError):
        return float("inf")
    return max(0.0, (time.time() - t) / 3600.0)


def marker_stale(m: dict, stale_hours: float = STALE_HOURS) -> bool:
    """Маркер протух: последний признак жизни старше порога. Пульса нет вовсе -
    судим по времени старта, иначе старые маркеры до введения пульса были бы
    вечно свежими."""
    return _age_hours(m.get("last_seen") or m.get("started_at") or "") > stale_hours


def drop_stale(stale_hours: float = STALE_HOURS, cmdlines=None) -> int:
    """Снять маркеры мёртвых прогонов, чей пульс старше порога."""
    markers = read_markers()
    if cmdlines is None:
        try:
            cmdlines = live_cmdlines()
        except Exception as exc:                                 # noqa: BLE001
            print("таблица процессов не прочитана (" + str(exc) + ") - ничего не снимаю",
                  file=sys.stderr)
            return 1
    n = 0
    for m in markers:
        name = str(m.get("name"))
        if marker_alive(m, cmdlines):
            continue
        if not marker_stale(m, stale_hours):
            continue
        drop_marker(name, "протух: без признаков жизни больше %.0f ч" % stale_hours)
        n += 1
    print("снято маркеров: " + str(n))
    return 0


def relaunch_markers(dry: bool = False, cmdlines=None, exists=None,
                     launcher=None, stale_hours: float = STALE_HOURS,
                     markers=None) -> int:
    """Поднять прогоны, чьи маркеры остались лежать, а процессов нет.

    Вызывается с загрузки (scripts/boot_recovery.ps1) и руками после kill.
    КОНТРАКТ: поднимается ТА ЖЕ команда под тем же (или суффиксным) именем;
    продолжить с середины прогон обязан сам, по своим ключам в
    catalogs/runs.json - маркер не хранит прогресса и не умеет его вернуть.

    Последняя строка вывода машинная: relaunched=<N> (её читает boot_recovery).
    """
    markers = read_markers() if markers is None else list(markers)
    if not markers:
        print("маркеров отцепленных прогонов нет - перезапускать нечего")
        print("relaunched=0")
        return 0
    if cmdlines is None:
        try:
            cmdlines = live_cmdlines()
        except Exception as exc:                                 # noqa: BLE001
            # ОТКАЗ ПРИБОРА - НЕ ПОВОД ЗАПУСКАТЬ ВСЛЕПУЮ: без таблицы процессов
            # различить живой прогон от мёртвого нечем, а цена ошибки в эту
            # сторону - второй писатель на тот же каталог.
            print("таблица процессов не прочитана (" + str(exc)
                  + ") - ничего не перезапускаю", file=sys.stderr)
            print("relaunched=0")
            return 1
    launcher = launcher or launch
    done = 0
    cand = 0
    # ОДНА КОМАНДА - ОДИН ПОДЪЁМ (15.09). Семь маркеров farmnode_watchdog от 07.09
    # несут ОДНУ И ТУ ЖЕ команду: сторож перезапускали руками, каждый пуск оставлял
    # свой маркер, а живость все семеро видят по общему хвосту команды - и потому
    # числятся живыми все. Пока машина жива, это безобидно; после блэкаута процессов
    # нет, все семь читаются мёртвыми, и восстановление поднимает СЕМЬ копий сторожа.
    # Перекос marker_alive в сторону "жив" здесь не спасает - он про другое.
    raised = set()
    for m in markers:
        name = str(m.get("name"))
        started = str(m.get("started_at") or "?")
        argv = [str(a) for a in (m.get("argv") or [])]
        if marker_alive(m, cmdlines):
            print("жив: " + name + " (старт " + started + ") - процесс найден, не трогаю")
            continue
        if not argv:
            print("пропуск: " + name + " - в маркере нет команды")
            continue
        if marker_stale(m, stale_hours):
            print("ПРОТУХ, не поднимаю: " + name + " (старт " + started
                  + ", последний признак жизни " + str(m.get("last_seen") or "нет")
                  + ") - снять: python -X utf8 scripts/detach_run.py --stop " + name)
            continue
        sig = signature(m)
        if sig and sig in raised:
            print("ДУБЛЬ, не поднимаю: " + name + " - та же команда уже поднята "
                  "в этом проходе (" + sig[:60] + ")")
            continue
        cand += 1
        if sig:
            raised.add(sig)
        new = free_name(name, exists)
        if dry:
            print("[сухой прогон] перезапустил бы: " + name + " -> " + new
                  + " (старт " + started + ", процесс не найден): " + " ".join(argv))
            continue
        rc = launcher(new, argv, name)
        if new != m.get("name"):
            # старый маркер снимается ТОЛЬКО после пуска: упади пуск - маркер
            # остаётся, и следующая загрузка попробует снова.
            try:
                os.remove(str(m.get("_path") or marker_path(name)))
            except OSError:
                pass
        done += 1
        print("перезапущен: " + name + " -> " + new + " (старт " + started
              + ", процесс не найден, код пуска " + str(rc) + ")")
    print("маркеров: " + str(len(markers)) + ", перезапущено: " + str(done))
    if dry:
        print("dry_candidates=" + str(cand))
    print("relaunched=" + str(done))
    return 0


def status() -> int:
    r = _sch(["/query", "/fo", "LIST", "/v"])
    found = [ln.strip() for ln in (r.stdout or "").splitlines() if PREFIX in ln]
    if not found:
        print("отцепленных заданий нет")
        return 0
    print("отцепленные задания:")
    for ln in found:
        print("  " + ln)
    return 0


def drop_marker(name: str, why: str) -> None:
    """ОСОЗНАННАЯ ОСТАНОВКА - ЭТО РЕШЕНИЕ, А НЕ АВАРИЯ (T-228).

    Ровно этот урок уже оплачен маркерами кампаний 07.08: ногу GBPJPY сняли
    намеренно, а две перезагрузки подряд воскресили её из маркера, потому что
    маркер не отличает kill от блэкаута. Здесь отличать и не нужно - тот, кто
    зовёт --stop, УЖЕ высказал решение, и маркер обязан уйти вместе с
    процессом. Иначе первая же загрузка отменит остановку."""
    path = marker_path(name)
    if os.path.exists(path):
        try:
            os.remove(path)
            print("маркер " + name + " снят (" + why + "): "
                  "после загрузки этот прогон подниматься не будет")
        except OSError as exc:
            print("маркер " + name + " не снялся: " + str(exc), file=sys.stderr)


#: насколько процесс может отстать от отметки маркера и всё ещё быть ИМ. Обёртка
#: поднимает питона не мгновенно, но и не через полчаса.
MARKER_PID_WINDOW_SEC = 300.0


def _by_marker_argv(name: str, psutil, markers=None, table=None) -> list:
    """[pid] по КОМАНДЕ из маркера. Своя же команда не считается.

    ВРЕМЯ СТАРТА ОБЯЗАТЕЛЬНО (15.09, поймано сразу после первой редакции): две
    цепочки одного скрипта неразличимы по команде, и остановка СТАРОГО прогона
    убила бы ТОЛЬКО ЧТО ЗАПУЩЕННЫЙ. Поэтому процесс засчитывается, лишь если он
    родился рядом с отметкой маркера: не раньше её и не позже чем через
    MARKER_PID_WINDOW_SEC. Без отметки времени откат не работает вовсе - это
    честнее, чем гадать.

    Маркер хранит argv прогона; signature() уже умеет сравнивать хвост команды без
    argv[0] - интерпретатор в таблице процессов бывает и `python`, и полный путь.
    Своя диагностика отсекается по имени этого файла: подстрока находит собственную
    командную строку - класс, записанный в памяти проекта и пойманный сегодня дважды."""
    marks = read_markers() if markers is None else markers
    m = next((x for x in marks if str(x.get("name")) == name), None)
    if not m:
        return []
    sig = signature(m)
    if not sig:
        return []
    born = _epoch_of(m.get("started_at"))
    if born is None:
        return []
    me = os.path.basename(__file__).lower()
    rows = table
    if rows is None:
        rows = []
        for p in psutil.process_iter(["pid", "cmdline", "create_time"]):
            rows.append((p.info["pid"], " ".join(p.info.get("cmdline") or []),
                         p.info.get("create_time")))
    out = []
    for row in rows:
        pid, cl = row[0], row[1]
        started = row[2] if len(row) > 2 else None
        low = _norm(cl)
        if me in low or not sig or sig not in low:
            continue
        if started is None:
            continue
        if started < born - 60.0 or started > born + MARKER_PID_WINDOW_SEC:
            continue
        out.append(pid)
    return out


def _epoch_of(stamp) -> float | None:
    """Отметка ISO -> секунды. None означает 'не знаю', и тогда никого не трогаем."""
    try:
        import datetime as _dt
        return _dt.datetime.fromisoformat(str(stamp)).timestamp()
    except (ValueError, TypeError):
        return None


def stop(name: str) -> int:
    """Гасим ПРОЦЕСС, а не задание: /end по Running убил бы дерево прогона."""
    sys.path.insert(0, ROOT)
    import psutil
    wrap = os.path.join(WRAP_DIR, name + ".cmd").lower()
    hit = []
    for p in psutil.process_iter(["pid", "cmdline"]):
        cl = " ".join(p.info.get("cmdline") or []).lower()
        if wrap in cl or (name + ".log") in cl:
            hit.append(p.info["pid"])
    # ОТКАТ НА КОМАНДУ ИЗ МАРКЕРА (15.09). Обёртка живёт не всегда: она может выйти,
    # оставив питона работать, - и тогда поиск по .cmd и .log не находит НИЧЕГО, а
    # прибор докладывает "возможно, уже кончился" про живой прогон. За один день это
    # дало три дубля подряд: снятый маркер, живой процесс и запущенная поверх копия.
    # Докстрока обещает гасить ПРОЦЕСС - значит надо искать и по его команде.
    if not hit:
        hit = _by_marker_argv(name, psutil)
        if hit:
            print("обёртка не найдена, но процесс опознан по команде из маркера: "
                  + ", ".join(str(x) for x in hit))
    drop_marker(name, "остановка руками")
    if not hit:
        print("процесс " + name + " не найден ни по обёртке, ни по команде маркера - "
              "видимо, уже кончился")
        return 0
    # THE TREE, NOT THE MATCH (24.08). The matched processes are the cmd.exe
    # wrappers - the actual run's python child carries neither the .cmd path
    # nor the .log name in its argv, so terminating only the matches left a
    # v6 campaign computing for 3 hours after its "stop" while a fresh copy
    # failed to start over it. The wrapper waits on its child, so while the
    # run lives the wrapper lives - killing children(recursive=True) first
    # catches the run itself.
    for pid in hit:
        try:
            procs = [psutil.Process(pid)]
            procs = procs[0].children(recursive=True) + procs
        except Exception as exc:                               # noqa: BLE001
            print("  не вышло прочитать дерево " + str(pid) + ": " + str(exc),
                  file=sys.stderr)
            continue
        for p in procs:
            print("снимаю pid " + str(p.pid))
            try:
                p.terminate()
            except Exception as exc:                           # noqa: BLE001
                print("  не вышло: " + str(exc), file=sys.stderr)
    return 0


def self_test() -> int:
    ok = True

    def check(name, cond, detail=""):
        nonlocal ok
        ok = ok and bool(cond)
        print("  " + ("OK  " if cond else "СБОЙ") + " " + name
              + ("  - " + detail if detail else ""))

    _ensure_dirs()          # см. docstring: без каталогов 8.3-имени не будет
    sp = short_path(ROOT)
    check("короткий путь спрошен у системы и он ASCII", sp.isascii(), sp)
    check("короткий путь указывает на тот же каталог",
          os.path.normcase(os.path.realpath(sp))
          == os.path.normcase(os.path.realpath(ROOT)))
    text = wrapper_text("probe", [sys.executable, "-X", "utf8", "-c", "print(1)"])
    # ВСЯ обёртка обязана быть ASCII: .cmd читается в OEM-кодировке, и один
    # кириллический байт в пути ломает переход в корень МОЛЧА.
    check("обёртка целиком ASCII", text.isascii())
    check("обёртка переходит в корень ДО вызова",
          text.index("cd /d") < text.index("-X"))
    check("вывод перенаправлен в logs", ".log\" 2>&1" in text)
    check("концы строк CRLF и лишних нет",
          text.count("\r\n") == 6 and "\n\n" not in text)
    check("имя задания несёт общий префикс", task_name("x") == PREFIX + "x")
    # T-228. МАРКЕР СНИМАЕТСЯ ТОЛЬКО НУЛЁМ, и проверяется здесь именно
    # ветвление, а не наличие слова del: обёртка с `if errorlevel 1` прошла бы
    # глазами и сняла бы маркер на отрицательном коде - на аварийном выходе.
    check("обёртка снимает маркер", MARKER_SUFFIX + "\"" in text and "del /q" in text)
    check("снятие маркера ветвится ровно по нулю", "if \"%RC%\"==\"0\" del /q" in text)
    check("маркер снимается ПОСЛЕ прогона, а не до",
          text.index("del /q") > text.index("2>&1"))
    check("код возврата прогона доходит до планировщика", "exit /b %RC%" in text)
    # Жив/мёртв на синтетической таблице процессов: два прогона, один в
    # таблице есть, второго нет. Без этой пары "перезапустить всё" и
    # "не перезапускать ничего" выглядят одинаково успешно.
    m_live = {"name": "aa", "argv": ["python", "-X", "utf8", "scripts/aa.py"]}
    m_dead = {"name": "bb", "argv": ["python", "-X", "utf8", "scripts/bb.py"]}
    table = [_norm("C:/Python310/python.exe -X utf8 scripts/aa.py")]
    check("живой прогон опознан по хвосту команды", marker_alive(m_live, table))
    check("мёртвый прогон не выдаётся за живого", not marker_alive(m_dead, table))
    check("суффикс наращивается, а не приписывается",
          free_name("t169_r1", lambda n: n in ("t169", "t169_r1")) == "t169_r2")
    # ОТКАЗ НА КИРИЛЛИЦЕ - половина ценности этой проверки. Имя уезжает в
    # имя лог-файла внутри .cmd, а .cmd читается в OEM-кодировке: один
    # кириллический байт ломает перенаправление МОЛЧА. Первая редакция
    # самопроверки сама передала сюда "проба" и покраснела - прибор был прав.
    bad = wrapper_text("проба", [sys.executable, "-c", "print(1)"])
    check("кириллическое имя даёт не-ASCII обёртку, и это ловится",
          not bad.isascii())
    # ПРОТУХШИЙ МАРКЕР (08.09): 18 маркеров законченных прогонов подняли бы
    # ферму разом после блэкаута. Проверяем обе стороны решения.
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    old = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - 86400))
    check("свежий пульс - маркер не протух", not marker_stale({"last_seen": now}))
    check("суточный пульс - протух", marker_stale({"last_seen": old}))
    check("пульса нет, старт старый - протух", marker_stale({"started_at": old}))
    check("пульса нет, старт свежий - не протух", not marker_stale({"started_at": now}))
    check("возраст неразобранной отметки бесконечен", _age_hours("не дата") == float("inf"))
    said = []
    # markers=[]: the dry run must not read the machine's real logs/detached (audit row 22, 29.09) - and a marker that IS there
    # with no process behind it must still be seen and left alone by a dry run
    rc = relaunch_markers(dry=True, cmdlines=[], exists=lambda n: False, markers=[],
                          launcher=lambda *a, **k: said.append(a) or 0)
    check("сухой прогон никого не поднял", not said and rc == 0)
    rc2 = relaunch_markers(dry=True, cmdlines=[], exists=lambda n: False,
                           markers=[{"name": "t_x", "cmd": ["python", "x.py"], "started_at": now, "last_seen": now}],
                           launcher=lambda *a, **k: said.append(a) or 0)
    check("сухой прогон видит маркер и не запускает", not said and rc2 == 0)
    # УБОРКА ЗАДАНИЙ НЕ ТРОГАЕТ ЖИВОЙ ПРОГОН (15.09). Статус Running у разового
    # задания - это живой прогон, и удаление задания гасит дерево процессов вместе с
    # ним; заголовки schtasks приходят в OEM-кодировке и читаются мусором, поэтому
    # живость определяется маркером и командной строкой, а не колонкой Status.
    _live = {"name": "zhivoy", "argv": ["python", "scripts/xxx.py"],
             "log": "logs/zhivoy.log"}
    check("живой маркер узнан по командной строке",
          marker_alive(_live, ["python scripts/xxx.py --flag"]))
    check("чужая командная строка живым не считается",
          not marker_alive(_live, ["совсем другое"]))
    # ОСТАНОВКА НАХОДИТ ПРОЦЕСС ПО КОМАНДЕ МАРКЕРА, КОГДА ОБЁРТКИ УЖЕ НЕТ (15.09).
    # За день это дало три дубля: --stop снимал маркер, докладывал "возможно, уже
    # кончился", процесс жил дальше, и поверх него вставала свежая копия.
    _born = time.strftime("%Y-%m-%dT%H:%M:%S")
    _t0 = _epoch_of(_born)
    _m = [{"name": "проба", "started_at": _born,
           "argv": ["python", "-X", "utf8", "scripts/qqq.py", "--loop"]}]
    _tbl = [(11, "C:/Python310/python.exe -X utf8 scripts/qqq.py --loop", _t0 + 2),
            (12, "python -X utf8 scripts/detach_run.py --stop проба", _t0 + 2),
            (13, "совсем другое", _t0 + 2)]
    got = _by_marker_argv("проба", None, markers=_m, table=_tbl)
    check("процесс опознан по команде маркера", got == [11])
    check("своя же диагностика не считается процессом прогона", 12 not in got)
    check("чужая команда не считается", 13 not in got)
    check("нет маркера - нет догадок", _by_marker_argv("нет", None, markers=_m, table=_tbl) == [])
    check("маркер без команды не ловит всё подряд",
          _by_marker_argv("п", None, markers=[{"name": "п", "started_at": _born,
                                               "argv": []}], table=_tbl) == [])
    # ДВЕ ЦЕПОЧКИ ОДНОГО СКРИПТА НЕРАЗЛИЧИМЫ ПО КОМАНДЕ (15.09, поймано на живом):
    # остановка СТАРОГО прогона не смеет убить ТОЛЬКО ЧТО ЗАПУЩЕННЫЙ. Спасает время.
    _late = [(21, "python -X utf8 scripts/qqq.py --loop", _t0 + 4000)]
    check("свежий прогон той же командой не считается старым",
          _by_marker_argv("проба", None, markers=_m, table=_late) == [])
    _early = [(22, "python -X utf8 scripts/qqq.py --loop", _t0 - 4000)]
    check("прогон, начатый ДО маркера, тоже не считается",
          _by_marker_argv("проба", None, markers=_m, table=_early) == [])
    check("без отметки времени в маркере откат молчит",
          _by_marker_argv("б", None, markers=[{"name": "б", "argv": ["python", "q.py"]}],
                          table=_tbl) == [])
    # СЕМЬ МАРКЕРОВ ОДНОЙ КОМАНДЫ - ОДИН ПОДЪЁМ (15.09). Сторож farmnode перезапускали
    # руками, и каждый пуск оставил свой маркер: на 15.09 их семь, все от 07.09, все
    # с одной командой. Пока процесс жив, они все читаются живыми по общему хвосту;
    # после блэкаута все семь читаются мёртвыми, и восстановление подняло бы СЕМЬ
    # копий сторожа. Проверяется ровно этот случай.
    _same = [{"name": "wd%d" % i, "argv": ["python", "-u", "scripts/wd.py"],
              "started_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
              "last_seen": time.strftime("%Y-%m-%dT%H:%M:%S")} for i in range(7)]
    _raised = []
    relaunch_markers(dry=False, cmdlines=[], exists=lambda n: False,
                     markers=_same,
                     launcher=lambda new, argv, old: _raised.append(new) or 0)
    check("семь маркеров одной команды поднимают ОДИН прогон", len(_raised) == 1)
    # А РАЗНЫЕ КОМАНДЫ ПОДНИМАЮТСЯ ВСЕ: дедупликация не должна глотать чужую работу
    _diff = [dict(m, argv=["python", "-u", "scripts/wd%d.py" % i])
             for i, m in enumerate(_same[:3])]
    _raised2 = []
    relaunch_markers(dry=False, cmdlines=[], exists=lambda n: False,
                     markers=_diff,
                     launcher=lambda new, argv, old: _raised2.append(new) or 0)
    check("три разные команды поднимают три прогона", len(_raised2) == 3)
    print("\n" + ("САМОПРОВЕРКА ПРОЙДЕНА" if ok else "САМОПРОВЕРКА ПРОВАЛЕНА"))
    return 0 if ok else 1


def stale_tasks() -> list:
    """Разовые задания detach_run, у которых НЕТ живого прогона: [имя].

    ЖИВОСТЬ ОПРЕДЕЛЯЕТСЯ МАРКЕРОМ И ПРОЦЕССОМ, А НЕ СТАТУСОМ ПЛАНИРОВЩИКА (15.09).
    schtasks отдаёт заголовки CSV в OEM-кодировке, и колонка 'Status' читается мусором -
    полагаться на неё нельзя. Зато у detach_run уже есть честный признак живости:
    маркер прогона плюс его командная строка среди живых процессов (marker_alive).
    Статус Running у такой задачи - это ЖИВОЙ ПРОГОН, и удаление задания гасит дерево
    процессов вместе с ним (см. заголовок файла), поэтому ошибиться здесь дороже, чем
    оставить мусор.

    Накопилось не случайно: каждый detach_run создаёт разовое задание и снимает будущий
    триггер, но само задание остаётся. На 15.09.2026 их 226 при восьми маркерах."""
    import glob
    r = _sch(["/query", "/fo", "CSV", "/v"])
    if r.returncode != 0 or not r.stdout:
        return []
    names = set()
    for line in r.stdout.splitlines():
        for piece in line.split(","):
            piece = piece.strip().strip('"')
            if "nevod_detached_" in piece:
                names.add(piece.lstrip(chr(92)))
    if not names:
        return []
    cmdlines = live_cmdlines()
    alive = set()
    for path in glob.glob(os.path.join(WRAP_DIR, "*" + MARKER_SUFFIX)):
        try:
            with open(path, encoding="utf-8") as fh:
                m = json.load(fh)
        except (OSError, ValueError):
            continue
        if marker_alive(m, cmdlines):
            alive.add(task_name(m.get("name") or "").lstrip(chr(92)))
    return sorted(n for n in names if n not in alive)


def prune_tasks(apply_it: bool = False) -> int:
    """Убрать разовые задания без живого прогона. Без --apply только показывает."""
    stale = stale_tasks()
    print("разовых заданий detach_run без живого прогона: %d" % len(stale))
    for name in stale[:5]:
        print("   %s" % name)
    if len(stale) > 5:
        print("   ... и ещё %d" % (len(stale) - 5))
    if not stale:
        return 0
    if not apply_it:
        print("это только показ; удалить: --prune-tasks --apply")
        return 0
    gone = 0
    for name in stale:
        if _sch(["/delete", "/tn", name, "/f"]).returncode == 0:
            gone += 1
    print("удалено: %d из %d" % (gone, len(stale)))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--name", help="короткое имя прогона (ASCII)")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--stop", metavar="ИМЯ")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--list-markers", action="store_true",
                    help="маркеры прогонов и их живость")
    ap.add_argument("--relaunch-markers", action="store_true",
                    help="поднять прогоны с маркерами, чьих процессов нет")
    ap.add_argument("--dry", action="store_true",
                    help="с --relaunch-markers: только сказать, что сделал бы")
    ap.add_argument("--stamp-alive", action="store_true",
                    help="отметить живые маркеры (пульс; зовётся health_sweep)")
    ap.add_argument("--drop-stale", action="store_true",
                    help="снять маркеры мёртвых прогонов без признаков жизни")
    ap.add_argument("--prune-tasks", action="store_true",
                    help="убрать отработавшие разовые задания планировщика")
    ap.add_argument("--apply", action="store_true", help="с --prune-tasks: действительно удалять")
    ap.add_argument("--stale-hours", type=float, default=STALE_HOURS,
                    help="сколько часов без пульса считать протухшим (по умолчанию %.0f)" % STALE_HOURS)
    ap.add_argument("cmd", nargs="*", help="команда после --")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.prune_tasks:
        return prune_tasks(a.apply)
    if a.status:
        return status()
    if a.stamp_alive:
        print("отмечено живых маркеров: " + str(stamp_alive()))
        return 0
    if a.drop_stale:
        return drop_stale(a.stale_hours)
    if a.list_markers:
        return list_markers()
    if a.relaunch_markers:
        return relaunch_markers(dry=a.dry, stale_hours=a.stale_hours)
    if a.stop:
        return stop(a.stop)
    if not a.name or not a.cmd:
        ap.error("нужны --name и команда после --")
    if not a.name.isascii():
        ap.error("имя обязано быть ASCII: оно идёт в .cmd и в имя задания")
    return launch(a.name, a.cmd)


if __name__ == "__main__":
    sys.exit(main())
