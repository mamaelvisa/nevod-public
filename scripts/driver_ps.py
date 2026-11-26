# -*- coding: utf-8 -*-
"""Кто подаёт на ферму и С КАКИМИ КЛЮЧАМИ. Наличие процесса - не то же, что его работа.

ЗАЧЕМ (15.09.2026). Кампания девять часов шла НЕ ТЕМ шагом стартов и вдобавок в двух
копиях. Сложились две вещи: скрипт цепочки правился в 19:42, а сама цепочка была
запущена в 15:03 и работала со СТАРОЙ копией (правка файла не догоняет процесс, который
его прочитал), и драйвер от 14:44 пережил остановку. Поймано случайно - по тому, что
счётчик нужных карточек рос на 3 за 13 минут при 23 живых воркерах.

ПОЧЕМУ ЭТОГО НЕ ВИДЕЛИ РАНЬШЕ: проверялось НАЛИЧИЕ процесса, а не его КОМАНДНАЯ СТРОКА.
"Драйвер жив" и "драйвер делает то, что велено" - разные утверждения, и второе требует
спросить аргументы. Этот прибор спрашивает их и показывает рядом, чтобы расхождение было
видно глазами, а не вычислялось задним числом.

ДВЕ ТРЕВОГИ, КОТОРЫЕ ОН ПОДНИМАЕТ САМ:
  * ДВА ДРАЙВЕРА НА ОДИН ПРОФИЛЬ - они пишут в один каталог карточек;
  * КЛЮЧИ РАЗНЫЕ У ОДИНАКОВЫХ ЗАПУСКОВ - значит один из них от прежней правки.

    python -X utf8 scripts/driver_ps.py
    python -X utf8 scripts/driver_ps.py --json
    python -X utf8 scripts/driver_ps.py --self-test
"""
import argparse
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
#: что считается драйвером кампании: скрипт, который подаёт задания на ферму
DRIVER_RE = re.compile(r"scripts[\\/](t\d+_[a-z0-9_]+|batch_runner|wf_[a-z0-9_]+)\.py")
#: ключи, расхождение по которым меняет СМЫСЛ прогона, а не его скорость
MEANING_KEYS = ("--profile", "--months", "--step-days", "--symbols", "--symbol", "--limit")


#: разделитель полей в ответе CIM: в командных строках кампаний есть запятые
#: (--symbols AUDCAD,AUDNZD,...), поэтому CSV тут не годится в принципе
_SEP = ""

_CIM = ("Get-CimInstance Win32_Process -Filter \"Name like 'python%'\" | "
        "ForEach-Object { \"$($_.ProcessId)" + _SEP + "$($_.ParentProcessId)" + _SEP + "$($_.CreationDate.Ticks)" + _SEP + "$($_.CommandLine)\" }")


class Rows(list):
    """[(pid, command line)] that also carries `.parents` {pid: parent pid} and `.born` {pid: creation ticks} (07.10: a driver's own worker processes are not a second driver)."""

    def __init__(self, *a):
        super().__init__(*a)
        self.parents: dict = {}
        self.born: dict = {}


def list_processes(runner=None):
    """[(pid, командная строка)] всех python на машине.

    ПУСТО - ЭТО НЕ "НИКОГО НЕТ", А "СПРОСИТЬ НЕ УДАЛОСЬ" (15.09.2026). Прибор стоял на
    wmic, и тот однажды отдал НЕПОЛНЫЙ список: чужой драйвер в нём был, а живой
    t260_daily_runner - нет, и прибор доложил "тревог нет". Ложное "всё чисто" - ровно
    тот отказ, ради которого этот прибор и написан. Три причины сменить источник:
    wmic объявлен устаревшим и на Windows Server 2022 отвечает через раз; его вывод
    CSV, а в командных строках кампаний есть запятые; и своего признака неудачи он не
    даёт. CIM отвечает тем же, чем пользуются остальные приборы проекта.

    Вызывающий обязан различать пустоту и отказ: см. drivers(), где пустая таблица
    поднимает тревогу вместо молчания.
    """
    run = runner or (lambda cmd: subprocess.run(
        ["powershell", "-NoProfile", "-Command", cmd],
        capture_output=True, text=True, errors="replace", timeout=120).stdout)
    try:
        out = run(_CIM)
    except (OSError, subprocess.SubprocessError):
        return []
    rows = Rows()
    for line in (out or "").splitlines():
        if _SEP not in line:
            continue
        parts = line.split(_SEP, 3)
        if len(parts) == 4:                              # pid, parent, birth, command line
            pid, ppid, born, cmd = (x.strip() for x in parts)
        else:                                            # the old two-field answer: no parent and no birth in it
            pid, ppid, born, cmd = parts[0].strip(), "", "", parts[-1].strip()
        if pid.isdigit() and cmd:
            rows.append((int(pid), cmd))
            if ppid.isdigit():
                rows.parents[int(pid)] = int(ppid)
            if born.isdigit():
                rows.born[int(pid)] = int(born)
    return rows


def is_self(cmd, argv0=None):
    """Не считать СВОЮ ЖЕ диагностику драйвером.

    Классическая ловушка (записана в памяти проекта): проверка ищет подстроку с именем
    скрипта и находит собственную командную строку. Отсекается по имени этого файла."""
    me = os.path.basename(argv0 or __file__)
    return me in cmd


def keys_of(cmd):
    """{ключ: значение} по КЛЮЧАМ СМЫСЛА. Отсутствующий ключ - это тоже значение."""
    toks = cmd.split()
    out = {}
    for k in MEANING_KEYS:
        out[k] = None
        for i, tok in enumerate(toks):
            if tok == k and i + 1 < len(toks):
                out[k] = toks[i + 1]
                break
            if tok.startswith(k + "="):
                out[k] = tok.split("=", 1)[1]
                break
    return out


def drivers(rows, argv0=None):
    """[{pid, ppid, born, script, keys, cmd}] - только драйверы, без собственной диагностики."""
    out = []
    parents, born = getattr(rows, "parents", {}), getattr(rows, "born", {})
    for pid, cmd in rows:
        if is_self(cmd, argv0):
            continue
        m = DRIVER_RE.search(cmd)
        if not m:
            continue
        out.append({"pid": pid, "ppid": parents.get(pid), "born": born.get(pid), "script": m.group(1), "keys": keys_of(cmd), "cmd": cmd})
    return out


def alarms(ds, rows=None):
    """Тревоги: две копии на профиль, расхождение ключей смысла и НЕМАЯ ТАБЛИЦА.

    ПУСТАЯ ТАБЛИЦА ПРОЦЕССОВ - ТРЕВОГА, А НЕ ТИШИНА (15.09): на этой машине всегда
    жив хотя бы сам прибор, поэтому ноль строк означает, что спросить не удалось, и
    "драйверов нет" в этом случае - ложь. Отказ в сторону громкости: лишняя тревога
    стоит взгляда, пропущенный второй драйвер стоил девяти часов счёта не того.
    """
    out = []
    if rows is not None and not rows:
        out.append("ТАБЛИЦА ПРОЦЕССОВ ПУСТА - спросить не удалось. Вывод 'драйверов "
                   "нет' НЕ ДЕЙСТВИТЕЛЕН, повтори опрос.")
    by = {}
    for d in ds:
        by.setdefault((d["script"], d["keys"].get("--profile")), []).append(d)
    for (script, prof), group in sorted(by.items(), key=lambda x: str(x[0])):
        members = {g["pid"]: g for g in group}

        def own_worker(g):
            """07.10: a driver that runs its cells as sub-processes of its own script is ONE driver. The parent must be in the group and OLDER (pid reuse: a stranger's number is younger)."""
            par = members.get(g.get("ppid"))
            return par is not None and (par.get("born") is None or g.get("born") is None or par["born"] < g["born"])

        group = [g for g in group if not own_worker(g)]
        if len(group) > 1:
            out.append("ДВА ДРАЙВЕРА НА ОДИН ПРОФИЛЬ: %s профиль %s - pid %s. Они пишут "
                       "в один каталог карточек."
                       % (script, prof, ", ".join(str(g["pid"]) for g in group)))
            seen = {}
            for g in group:
                for k in MEANING_KEYS:
                    seen.setdefault(k, set()).add(g["keys"].get(k))
            diff = [k for k, v in seen.items() if len(v) > 1]
            if diff:
                out.append("   и КЛЮЧИ У НИХ РАЗНЫЕ (%s) - значит один запущен до правки"
                           % ", ".join(sorted(diff)))
    return out


def render(ds, al):
    L = ["КТО ПОДАЁТ НА ФЕРМУ (наличие процесса - не то же, что его работа)", ""]
    if not ds:
        return NL.join(L + ["драйверов кампаний нет"]) + NL
    for d in sorted(ds, key=lambda x: x["pid"]):
        k = d["keys"]
        shown = " ".join("%s %s" % (n, k[n]) for n in MEANING_KEYS if k.get(n))
        L.append("  pid %-7d %-22s %s" % (d["pid"], d["script"], shown or "(без ключей смысла)"))
    L.append("")
    if al:
        L += ["ТРЕВОГИ:"] + ["  " + a for a in al]
    else:
        L.append("тревог нет: на каждый профиль по одному драйверу, ключи сходятся")
    return NL.join(L) + NL


def self_test():
    CMD = "C:\\Python310\\python.exe -X utf8 scripts/t260_daily_runner.py --profile cent"
    # КЛЮЧИ ЧИТАЮТСЯ, и отсутствующий ключ - это тоже ответ
    k = keys_of(CMD + " --months 24 --step-days 7")
    assert k["--profile"] == "cent" and k["--step-days"] == "7", k
    assert k["--limit"] is None, k
    assert keys_of("x --profile=alfa")["--profile"] == "alfa"
    # СВОЯ ЖЕ ДИАГНОСТИКА НЕ СЧИТАЕТСЯ ДРАЙВЕРОМ (ловушка подстроки, 15.09)
    mine = "python -X utf8 scripts/driver_ps.py --json"
    assert is_self(mine, "scripts/driver_ps.py")
    assert drivers([(1, mine)], "scripts/driver_ps.py") == []
    # ОДИН ДРАЙВЕР - тревог нет
    ds = drivers([(10, CMD + " --step-days 7")], "scripts/driver_ps.py")
    assert len(ds) == 1 and ds[0]["script"] == "t260_daily_runner", ds
    assert alarms(ds) == []
    # ИНЦИДЕНТ 15.09: два драйвера на один профиль И разные ключи
    two = drivers([(10, CMD + " --step-days 7"), (11, CMD)], "scripts/driver_ps.py")
    al = alarms(two)
    assert al and "ДВА ДРАЙВЕРА" in al[0], al
    assert any("КЛЮЧИ У НИХ РАЗНЫЕ" in a for a in al), al
    assert "--step-days" in " ".join(al), al
    # ДЕТИ ОДНОГО ДРАЙВЕРА - НЕ ВТОРОЙ ДРАЙВЕР (07.10: t553_stage2 гонит свои ячейки подпроцессами того же скрипта, и брифинг всю ночь кричал 'два драйвера на один профиль')
    CHILD = "python -X utf8 scripts/t553_stage2.py"

    def rows_of(pids, parents, born=None):
        r = Rows([(p_, CHILD) for p_ in pids])
        r.parents, r.born = dict(parents), dict(born or {})
        return r

    pool = rows_of([20, 21, 22, 23], {21: 20, 22: 20, 23: 21}, {20: 100, 21: 200, 22: 210, 23: 300})     # 23 is a grandchild
    assert alarms(drivers(pool, "scripts/driver_ps.py")) == [], alarms(drivers(pool, "scripts/driver_ps.py"))
    sib = rows_of([30, 31], {30: 5, 31: 6}, {30: 100, 31: 110})                                          # parents that are not each other: two real drivers
    assert alarms(drivers(sib, "scripts/driver_ps.py")) and "ДВА ДРАЙВЕРА" in alarms(drivers(sib, "scripts/driver_ps.py"))[0]
    mixed = rows_of([40, 41, 42], {41: 40, 42: 7}, {40: 100, 41: 200, 42: 150})                          # 41 is 40's worker, 42 is a second driver: the alarm names the roots only
    al2 = alarms(drivers(mixed, "scripts/driver_ps.py"))
    assert al2 and "pid 40, 42" in al2[0] and "41" not in al2[0], al2
    reuse = rows_of([60, 61], {60: 61}, {60: 100, 61: 900})                                              # 60's recorded parent number now belongs to a YOUNGER stranger: both are roots
    assert alarms(drivers(reuse, "scripts/driver_ps.py")), "a reused pid hid a second driver"
    unknown_birth = rows_of([70, 71], {71: 70})                                                          # no birth known: the parent link is taken as it is
    assert alarms(drivers(unknown_birth, "scripts/driver_ps.py")) == []
    # ДВА ДРАЙВЕРА НА РАЗНЫЕ ПРОФИЛИ - это норма, а не тревога
    ok = drivers([(10, CMD), (11, CMD.replace("cent", "alfa"))], "scripts/driver_ps.py")
    assert alarms(ok) == [], alarms(ok)
    # НЕМАЯ ТАБЛИЦА ПРОЦЕССОВ - ТРЕВОГА (15.09). wmic однажды отдал НЕПОЛНЫЙ список:
    # чужой драйвер в нём был, живой t260_daily_runner - нет, и прибор доложил
    # "тревог нет". Пустота обязана звучать, иначе прибор врёт ровно там, где нужен.
    assert alarms([], rows=[]), "пустая таблица обязана поднимать тревогу"
    assert "ТАБЛИЦА ПРОЦЕССОВ ПУСТА" in alarms([], rows=[])[0]
    assert alarms([], rows=[(1, "python x.py")]) == [], "живая таблица без драйверов - тишина"
    assert alarms([]) == [], "без таблицы прибор ведёт себя как раньше"
    # РАЗБОР ОТВЕТА CIM: командная строка с ЗАПЯТЫМИ больше не рвётся - ради этого
    # разделитель и взят непечатный, а не запятая
    line = "31524" + _SEP + "python -X utf8 scripts/t260_daily_runner.py --symbols A,B,C"
    got = list_processes(runner=lambda _c: line + chr(10) + "мусор без разделителя")
    assert got == [(31524, "python -X utf8 scripts/t260_daily_runner.py --symbols A,B,C")], got
    three = list_processes(runner=lambda _c: "31525" + _SEP + "4100" + _SEP + "639000000000000000" + _SEP + "python scripts/t553_stage2.py --run F3")
    assert three == [(31525, "python scripts/t553_stage2.py --run F3")] and three.parents == {31525: 4100} and three.born == {31525: 639000000000000000}, (three, three.parents, three.born)
    comma = list_processes(runner=lambda _c: "31526" + _SEP + "4100" + _SEP + "639000000000000001" + _SEP + "python scripts/t260_daily_runner.py --symbols A,B" + _SEP + "x")
    assert comma[0][1].endswith("A,B" + _SEP + "x"), comma
    assert drivers(got, "scripts/driver_ps.py")[0]["keys"]["--symbols"] == "A,B,C"
    # ОТКАЗ ОПРОСА ОТДАЁТ ПУСТО, А НЕ ПАДАЕТ - и пустота потом звучит через alarms
    def _boom(_c):
        raise OSError("нет powershell")
    assert list_processes(runner=_boom) == []
    txt = render(two, al)
    assert "pid 10" in txt and "ТРЕВОГИ" in txt, txt
    assert "драйверов кампаний нет" in render([], [])
    print("самопроверка driver_ps: OK")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    rows = list_processes()
    ds = drivers(rows)
    al = alarms(ds, rows)
    if a.json:
        print(json.dumps({"drivers": ds, "alarms": al}, ensure_ascii=False, indent=1))
        return 1 if al else 0
    print(render(ds, al), end="")
    return 1 if al else 0


if __name__ == "__main__":
    sys.exit(main())
