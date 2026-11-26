#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Аудит запланированных задач: кто НЕ ЗАПУСКАЛСЯ НИ РАЗУ и кто упал.

ЗАЧЕМ. 03.09 обнаружилось, что `Nevod_T161_day_spreads` - дневной снимок
спредов Альфы, часть открытой задачи первого слоя - НЕ ЗАПУСКАЛАСЬ НИ РАЗУ.
Причина классическая: при регистрации путь не закавычили, и Windows разрезал
его по пробелу в имени каталога ("Софт для тестирования"): Execute стал
`C:\\...\\Desktop\\Софт`, остальное уехало в аргументы. Задача числилась Ready,
триггер был Enabled, и ничего не происходило.

Нашлось это разовой командой в консоли - то есть СЛУЧАЙНО. Тем же способом
рядом нашлось, что ночной полный набор тестов падает и его результат не
доходит ни до одной сессии. Оба - один класс: механизм заведён, работает по
своим правилам и молчит, а читателя у него нет.

ЧТО ПРОВЕРЯЕТСЯ, и почему именно это:
  * НИ РАЗУ НЕ ЗАПУСКАЛСЯ - LastRunTime в 1999 году (так Windows метит
    "никогда"). Самый дорогой случай: задача выглядит живой всегда;
  * ПУТЬ РАЗРЕЗАН ПО ПРОБЕЛУ - Execute указывает на несуществующий файл, а
    Arguments начинается с продолжения пути. Ловится до первого запуска;
  * ПОСЛЕДНИЙ ЗАПУСК УПАЛ - ненулевой LastTaskResult, кроме известных
    "нормальных" кодов (задача идёт прямо сейчас, задача ещё ни разу).

Прибор ничего не чинит: регистрация задач - решение человека, а автоматическая
правка расписания это последнее, что стоит доверять скрипту.

    python -X utf8 scripts/sched_audit.py
    python -X utf8 scripts/sched_audit.py --check   # выход 1, если есть беда
    python -X utf8 scripts/sched_audit.py --self-test
"""
import argparse
import json
import os
import subprocess
import sys

#: Коды, которые НЕ являются бедой. 267009 - задача выполняется прямо сейчас;
#: 267011 - "ещё ни разу не запускалась" (её ловим отдельно и точнее, по дате);
#: 0x80070420 - служба уже запущена, штатно для сторожей-демонов.
OK_CODES = {0, 267009, 267011, 2147946720}
#: Windows метит "никогда не запускалась" датой 30.11.1999.
NEVER_YEAR = 1999
#: ОДНОРАЗОВЫЕ ПО ЗАМЫСЛУ. Страховочное возобновление паузы ботов (live_pause.py, 07.10) ставится на 90 минут, пока она взведена, "не запускалась ни разу", а отработав, остаётся в
#: планировщике без следующего запуска: правила ниже читают это как "ни разу" и "выглядит живой" и шумят в каждой проверке коммита, сделанного во время окна (четвёртое ревью окна).
#: Разрезанный путь у такой задачи по-прежнему беда, поэтому исключение стоит ПОСЛЕ его проверки.
ONE_SHOT_BY_DESIGN = ("NevodPauseDeadman",)

PROBE = (
    "Get-ScheduledTask | Where-Object { $_.TaskName -match 'Nevod|nevod' } | "
    "ForEach-Object { $i = Get-ScheduledTaskInfo -TaskName $_.TaskName; "
    "$a = $_.Actions[0]; [pscustomobject]@{ name=$_.TaskName; "
    "state=[string]$_.State; result=$i.LastTaskResult; "
    "last=[string]$i.LastRunTime; exe=[string]$a.Execute; "
    "args=[string]$a.Arguments; next=[string]$i.NextRunTime; "
    "enabled=[bool]$_.Settings.Enabled; "
    "triggers=(($_.Triggers | ForEach-Object { $_.CimClass.CimClassName }) -join ',') "
    "} } | ConvertTo-Json -Compress")

#: Trigger classes that promise a NEXT run by the clock. A task whose only
#: triggers are these and whose NextRunTime is empty has quietly become a
#: one-shot: it fired once and will never fire again while looking Ready.
CLOCK_TRIGGERS = ("MSFT_TaskTimeTrigger", "MSFT_TaskDailyTrigger", "MSFT_TaskWeeklyTrigger")


def one_shot_suspect(r: dict) -> bool:
    """Enabled, not running now, clock-triggered only, and no next run."""
    if r.get("enabled") is False or str(r.get("state") or "") == "Running":
        return False
    trig = [t for t in str(r.get("triggers") or "").split(",") if t]
    if not trig or any(t not in CLOCK_TRIGGERS for t in trig):
        return False
    return not str(r.get("next") or "").strip()


def split_path_suspect(exe: str, args: str) -> bool:
    """Путь разрезан по пробелу: исполняемого нет, а аргументы продолжают путь.

    Признак именно ПАРНЫЙ. Просто отсутствующий файл может быть чем угодно
    (диск отключили, задачу писали под другую машину); просто аргументы -
    норма. Вместе они означают ровно одно: строку не закавычили."""
    if not exe or os.path.exists(exe):
        return False
    # ГОЛОЕ ИМЯ КОМАНДЫ - НЕ РАЗРЕЗАННЫЙ ПУТЬ. `wscript.exe "x.vbs"` штатно и
    # разрешается через PATH, а os.path.exists его не видит. Первая редакция
    # пометила так четыре здоровых сторожа - прибор, кричащий зря, перестают
    # читать, а это ровно тот отказ, ради которого он написан.
    if "\\" not in exe and "/" not in exe:
        return False
    if not args:
        return False
    # продолжение пути - это кусок без ведущего дефиса, со слэшем внутри
    head = args.strip().split()[0] if args.strip() else ""
    return not head.startswith("-") and not head.startswith("/") and (
        "\\" in args or "/" in args)


def audit(rows: list) -> list:
    """[(имя, беда)] - только то, о чём стоит говорить."""
    bad = []
    for r in rows:
        name = r.get("name") or "?"
        exe, args = r.get("exe") or "", r.get("args") or ""
        if split_path_suspect(exe, args):
            bad.append((name, "ПУТЬ РАЗРЕЗАН ПО ПРОБЕЛУ: Execute=%r, "
                              "Arguments начинается продолжением пути" % exe))
            continue
        if name in ONE_SHOT_BY_DESIGN:
            continue
        last = str(r.get("last") or "")
        if str(NEVER_YEAR) in last:
            bad.append((name, "НЕ ЗАПУСКАЛАСЬ НИ РАЗУ (LastRunTime %s)" % last))
            continue
        # T-235 (07.09): Nevod_T161_day_spreads was re-registered on 03.09 with a
        # ONE-TIME trigger (New-ScheduledTaskTrigger -Once): it fired 04.09 11:00
        # and never again, Ready and Enabled all along; three daily snapshots
        # were lost before anybody looked at NextRunTime.
        if not name.startswith("nevod_detached_") and one_shot_suspect(r):
            bad.append((name, "СЛЕДУЮЩЕГО ЗАПУСКА НЕТ: триггер %s отработал (последний %s) "
                              "и больше не сработает - задача одноразовая, а выглядит живой"
                              % (r.get("triggers"), last)))
            continue
        # ОДНОРАЗОВЫЕ ЦЕПОЧКИ СУДЯТСЯ ИНАЧЕ. `nevod_detached_*` заводит
        # detach_run под конкретный ночной прогон; снять такую цепочку и
        # завести новую - штатная работа смены, и её код возврата (4294967295
        # = снят) не беда. А вот "не запускалась ни разу" и разрезанный путь
        # для них так же важны, поэтому исключение стоит ЗДЕСЬ, а не выше.
        if name.startswith("nevod_detached_"):
            continue
        code = r.get("result")
        if isinstance(code, int) and code not in OK_CODES:
            # "НЕНУЛЕВОЙ КОД", А НЕ "УПАЛ": у сторожей проекта ненулевой код -
            # это способ сказать "нашёл беды", а не сообщение о крахе.
            # health_sweep возвращает 1, когда насчитал висяки; test_sweep - 1,
            # когда набор красный. Назвать это падением значит соврать в
            # отчёте, а прибор, который врёт в мелочи, перестают читать.
            bad.append((name, "ненулевой код %d (%s) - у сторожей это часто "
                              "'нашёл беды', смотреть их лог" % (code, last)))
    return bad


def collect() -> list:
    try:
        p = subprocess.run(["powershell", "-NoProfile", "-Command", PROBE],
                           capture_output=True, text=True, timeout=120,
                           encoding="utf-8", errors="replace")
    except Exception as e:      # noqa: BLE001
        print("планировщик не ответил: %r" % (e,))
        return []
    out = (p.stdout or "").strip()
    if not out:
        return []
    try:
        d = json.loads(out)
    except ValueError:
        print("вывод планировщика не разобран (первые 200 символов): %r" % out[:200])
        return []
    return d if isinstance(d, list) else [d]


def self_test() -> int:
    # разрезанный путь опознаётся ПО ПАРЕ признаков
    assert split_path_suspect(r"<HOME>\Desktop\Софт",
                              r"для тестирования\Nevod\logs\x.cmd")
    # существующий исполняемый с аргументами - норма
    assert not split_path_suspect(sys.executable, "-X utf8 script.py")
    # несуществующий, но с флагами вместо продолжения пути - не этот класс
    assert not split_path_suspect(r"C:\нет\такого.exe", "--flag value")
    # пустые не роняют
    assert not split_path_suspect("", "") and not split_path_suspect("x", "")
    rows = [
        {"name": "ok", "exe": sys.executable, "args": "-X utf8 a.py",
         "result": 0, "last": "03.09.2026 4:10:10"},
        {"name": "never", "exe": sys.executable, "args": "",
         "result": 267011, "last": "30.11.1999 0:00:00"},
        {"name": "failed", "exe": sys.executable, "args": "",
         "result": 1, "last": "03.09.2026 4:10:10"},
        {"name": "running", "exe": sys.executable, "args": "",
         "result": 267009, "last": "03.09.2026 4:10:10"},
        {"name": "split", "exe": r"C:\X\Софт", "args": r"для\y.cmd",
         "result": 0, "last": "03.09.2026 4:10:10"},
    ]
    got = dict(audit(rows))
    assert "ok" not in got and "running" not in got, got
    assert "НЕ ЗАПУСКАЛАСЬ" in got["never"], got
    assert "ненулевой код" in got["failed"], got
    assert "РАЗРЕЗАН" in got["split"], got
    # разрезанный путь важнее кода возврата: код у него может быть нулевым
    assert len(got) == 3, got
    # ГОЛОЕ ИМЯ КОМАНДЫ - не разрез: так запускают через wscript и cmd
    assert not split_path_suspect("wscript.exe", r"C:\X\launch.vbs")
    # одноразовая цепочка со снятым кодом не тревожит, но "ни разу" - тревожит
    d = dict(audit([{"name": "nevod_detached_x", "exe": sys.executable,
                     "args": "", "result": 4294967295, "last": "03.09.2026"}]))
    assert d == {}, d
    d = dict(audit([{"name": "nevod_detached_y", "exe": sys.executable,
                     "args": "", "result": 0, "last": "30.11.1999 0:00:00"}]))
    assert "НЕ ЗАПУСКАЛАСЬ" in d["nevod_detached_y"], d
    # T-235: одноразовый триггер по часам без следующего запуска - беда;
    # бут/логон-триггеры законно живут без NextRunTime; идущая сейчас - нет
    d = dict(audit([
        {"name": "oneshot", "exe": sys.executable, "args": "", "result": 0, "state": "Ready",
         "last": "04.09.2026 11:00:00", "next": "", "enabled": True, "triggers": "MSFT_TaskTimeTrigger"},
        {"name": "boot", "exe": sys.executable, "args": "", "result": 0, "state": "Ready",
         "last": "06.09.2026 8:17:00", "next": "", "enabled": True, "triggers": "MSFT_TaskBootTrigger"},
        {"name": "logon_plus_time", "exe": sys.executable, "args": "", "result": 0, "state": "Ready",
         "last": "06.09.2026 8:17:00", "next": "", "enabled": True,
         "triggers": "MSFT_TaskLogonTrigger,MSFT_TaskTimeTrigger"},
        {"name": "daily", "exe": sys.executable, "args": "", "result": 0, "state": "Ready",
         "last": "06.09.2026 11:00:00", "next": "07.09.2026 11:00:00", "enabled": True,
         "triggers": "MSFT_TaskDailyTrigger"},
        {"name": "disabled_oneshot", "exe": sys.executable, "args": "", "result": 0, "state": "Disabled",
         "last": "04.09.2026 11:00:00", "next": "", "enabled": False, "triggers": "MSFT_TaskTimeTrigger"},
        {"name": "nevod_detached_z", "exe": sys.executable, "args": "", "result": 0, "state": "Ready",
         "last": "04.09.2026 11:00:00", "next": "", "enabled": True, "triggers": "MSFT_TaskTimeTrigger"},
    ]))
    assert list(d) == ["oneshot"] and "СЛЕДУЮЩЕГО ЗАПУСКА НЕТ" in d["oneshot"], d
    # страховка паузы: взведённая ("ни разу") и отработавшая (без следующего запуска) не шумят; та же строка под другим именем - беда, а разрезанный путь у неё по-прежнему ловится
    armed_row = {"exe": sys.executable, "args": "", "result": 267011, "state": "Ready", "last": "30.11.1999 0:00:00", "next": "10.10.2026 2:55:00", "enabled": True, "triggers": "MSFT_TaskTimeTrigger"}
    spent_row = {"exe": sys.executable, "args": "", "result": 0, "state": "Ready", "last": "10.10.2026 2:55:00", "next": "", "enabled": True, "triggers": "MSFT_TaskTimeTrigger"}
    d = dict(audit([dict(armed_row, name="NevodPauseDeadman"), dict(spent_row, name="NevodPauseDeadman")]))
    assert d == {}, d
    d = dict(audit([dict(armed_row, name="NevodOther"), dict(spent_row, name="NevodOther2")]))
    assert "НЕ ЗАПУСКАЛАСЬ" in d["NevodOther"] and "СЛЕДУЮЩЕГО ЗАПУСКА НЕТ" in d["NevodOther2"], d
    d = dict(audit([{"name": "NevodPauseDeadman", "exe": r"C:\X\Софт", "args": r"для\y.cmd", "result": 0, "last": "03.09.2026 4:10:10"}]))
    assert "РАЗРЕЗАН" in d["NevodPauseDeadman"], d
    print("самопроверка sched_audit: OK (разрез пути опознан по ПАРЕ признаков "
          "и не путается с флагами; 'ни разу' ловится по дате, а не по коду; "
          "идущая сейчас и здоровая не тревожат)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true",
                    help="выход 1, если найдена беда (для preflight)")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    rows = collect()
    if not rows:
        print("задач Nevod в планировщике не найдено (или он не ответил)")
        return 0
    bad = audit(rows)
    print("задач Nevod в планировщике: %d, с бедой: %d" % (len(rows), len(bad)))
    for name, why in bad:
        print("  %-32s %s" % (name[:32], why))
    if not bad:
        print("  все запускались и последний запуск прошёл")
    return 1 if (bad and a.check) else 0


if __name__ == "__main__":
    raise SystemExit(main())
