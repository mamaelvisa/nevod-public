# -*- coding: utf-8 -*-
"""Опознание демонов на загрузочном пути: два отказа, оба реальные (T-093).

Здесь проверяются ДВЕ разные поломки, и обе были живыми 17.08.

ПЕРВАЯ - в python_bridge/proc_ident: голый список pid нёс ДЕТЕЙ ПУЛА, то есть
процессы, не совпавшие ни с одним маркером. Замер на живой машине: все три
запроса - manager.daemon, gui/server.py, farmnode_watchdog - отвечали "9964 3468
10380", где 3468 и 10380 были чужими воркерами пула. boot_recovery берёт ПЕРВУЮ
строку и считает непустой ответ за "уже поднят", а scan сортирует по ВРЕМЕНИ
СОЗДАНИЯ - значит дитя пула старше демона встаёт первым, и очередь после
перезагрузки не поднимается, потому что её приняли за воркера кампании.

ВТОРАЯ - в самом PowerShell-опознании: `python -m python_bridge.proc_ident`
звался из каталога вызывающего, а задание NevodBootRecovery не имеет
WorkingDirectory, то есть на логоне это System32. Оттуда импорт падает с
ModuleNotFoundError и кодом 1, а код 1 читался как "процесса нет" - запасная
проверка по подстроке была недостижима. Улика: 17.08 в 01:47:11 и 05:07:34
boot_recovery написал "вотчдог не поднялся за 30 с" про живого сторожа.

Тест на вторую половину гоняет PowerShell ИЗ ЧУЖОГО КАТАЛОГА - иначе он
проверяет не тот случай и проходит всегда.
"""
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge import proc_ident as PI  # noqa: E402

# T-087: стережёт прибор, поднимающий машину после перезагрузки.
pytestmark = pytest.mark.guard

PY = os.path.join(ROOT, "python_bridge", "proc_ident.py")


class _FakeProc:
    def __init__(self, pid, ppid, cmdline, create_time=1.0):
        self.info = {"pid": pid, "ppid": ppid, "cmdline": cmdline,
                     "create_time": create_time}

    def cwd(self):
        return ROOT


class _FakePsutil:
    def __init__(self, rows):
        self._rows = rows

    def process_iter(self, _fields=None):
        return list(self._rows)

    def Process(self, pid=None):                                 # noqa: N802
        raise RuntimeError("own_tree не участвует в этой таблице")


def _scan(rows):
    return PI.scan(("farmnode_watchdog",), psutil=_FakePsutil(rows),
                   exclude_own_tree=False)


POOL = ["C:\\Python310\\python.exe", "-X", "utf8", "-c",
        "from multiprocessing.spawn import spawn_main; "
        "spawn_main(parent_pid=8176, pipe_handle=452)",
        "--multiprocessing-fork"]
DAEMON = ["C:\\Python310\\python.exe", "-X", "utf8",
          os.path.join(ROOT, "scripts", "farmnode_watchdog.py")]


def test_pool_child_is_seen_but_carries_no_marker():
    """Дитя пула из выдачи НЕ выбрасывается - иначе fleet_heal примет его за
    сироту и снимет живого воркера. Оно просто не совпадает с маркером."""
    found = _scan([_FakeProc(3468, 8176, POOL, create_time=1.0)])
    assert len(found) == 1
    assert found[0].pool_child is True
    assert found[0].marker is None


def test_older_pool_child_does_not_shadow_the_daemon():
    """Тот самый порядок, который ломал загрузку: дитя пула СТАРШЕ демона."""
    found = _scan([_FakeProc(3468, 8176, POOL, create_time=1.0),
                   _FakeProc(8156, 1, DAEMON, create_time=99.0)])
    matched = [p for p in found if p.marker is not None]
    assert [p.pid for p in matched] == [8156], \
        "по маркеру обязан отвечать только демон, каким бы старым ни был пул"
    # и порядок в общей выдаче по-прежнему по времени - это не менялось
    assert [p.pid for p in found] == [3468, 8156]


def test_marker_in_argv_is_not_a_daemon():
    """Проверка НА ОТКАЗ из критерия T-093: имя демона АРГУМЕНТОМ не считается.

    Это отличие proc_ident от match по подстроке, ради которого он и написан.
    """
    decoy = ["C:\\Python310\\python.exe", "-X", "utf8", "-c",
             "import time; time.sleep(25)", "farmnode_watchdog"]
    found = _scan([_FakeProc(4242, 1, decoy, create_time=5.0)])
    assert [p for p in found if p.marker is not None] == []


def _cli(args, cwd):
    return subprocess.run([sys.executable, "-X", "utf8", "-m",
                           "python_bridge.proc_ident"] + args,
                          cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=120)


def test_cli_exit_code_answers_about_markers():
    """Оболочка ветвится по коду возврата, и он обязан быть про маркер."""
    p = _cli(["zzz_no_such_daemon_marker"], ROOT)
    assert p.returncode == 1, p.stdout
    assert p.stdout.strip() == ""


def test_cli_bare_list_excludes_a_live_pool_child():
    """Настоящее дитя пула поднимается ЗДЕСЬ ЖЕ - иначе тест пуст.

    Первая редакция просто сверяла голый список с таблицей и на чистой машине
    проходила вхолостую: детей пула не было, проверять было нечего. Это ровно
    «прибор, который умеет только подтвердить» из docs/FINDINGS.md. Поэтому
    ребёнок пула создаётся multiprocessing-ом: на Windows он стартует
    spawn-ом, то есть несёт ту самую командную строку, которая и попадала в
    ответ на запрос про демона.
    """
    import multiprocessing as mp
    import time as _t
    ctx = mp.get_context("spawn")
    child = ctx.Process(target=_t.sleep, args=(30,))
    child.start()
    try:
        for _ in range(50):                    # ждём появления в таблице
            table = _cli(["farmnode_watchdog", "--list"], ROOT)
            if str(child.pid) in table.stdout:
                break
            _t.sleep(0.2)
        assert str(child.pid) in table.stdout, (
            "дитя пула вообще не попало в таблицу - тогда его не защитит и "
            "fleet_heal:\n" + table.stdout)
        assert "дитя пула" in table.stdout
        bare = _cli(["farmnode_watchdog"], ROOT)
        pids = {ln.strip() for ln in bare.stdout.splitlines() if ln.strip()}
        assert str(child.pid) not in pids, (
            "дитя пула вернулось в голый список - именно этот ответ заставлял "
            "boot_recovery считать демона живым:\n" + bare.stdout)
    finally:
        child.terminate()
        child.join(timeout=10)


PS_PROBE = r"""
Set-Location 'C:\Windows'
. '{script}'
if (Initialize-DaemonIdent) {{ 'PROC_IDENT_OK' }} else {{ 'PROC_IDENT_FAIL' }}
$r = Get-OurPid -Marker 'zzz_no_such_daemon_marker' -FallbackPattern 'zzz_no_such_daemon_marker'
if ($null -eq $r) {{ 'ABSENT_OK' }} else {{ "ABSENT_FAIL:$r" }}
"CWD:$(Get-Location)"
"""


@pytest.mark.skipif(os.name != "nt", reason="загрузочный сценарий - Windows")
def test_powershell_ident_works_from_a_foreign_cwd():
    """Тот самый случай логона: сценарий стартует НЕ из корня репозитория.

    Каталог взят чужой намеренно. Прогон из корня прошёл бы и на сломанном
    коде - это и есть причина, по которой дефект жил незамеченным.
    """
    script = os.path.join(ROOT, "scripts", "daemon_ident.ps1")
    p = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive",
                        "-ExecutionPolicy", "Bypass", "-Command",
                        PS_PROBE.format(script=script)],
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=180)
    out = p.stdout or ""
    assert "PROC_IDENT_OK" in out, f"импорт из чужого каталога не поднялся:\n{out}\n{p.stderr}"
    assert "ABSENT_OK" in out, f"несуществующий демон объявлен живым:\n{out}"
    assert "CWD:C:\\Windows" in out, f"каталог вызывающего не восстановлен:\n{out}"


def test_every_known_marker_actually_matches_something():
    """Опечатка в таблице KNOWN молчит: процесс просто не находится.

    Раздел «ЧТО КРУТИТСЯ» - это детектор молчаливого застоя, то есть прибор
    против самого дорогого класса ошибок проекта. Строка в его таблице,
    которая ни с чем не совпадает, выключает его для целого драйвера и никак
    себя не проявляет. 17.08 такой пробел нашёлся не опечаткой, а отсутствием:
    quarter_census не был в таблице, и половину прогона T-102 брифинг
    показывал одни демоны при живом тикете.

    ПЕРВАЯ РЕДАКЦИЯ ЭТОГО ТЕСТА БЫЛА КРУГОВОЙ и потому пустой: она строила argv
    ИЗ маркера и спрашивала, узнаёт ли маркер сам себя. Подложенная опечатка
    `quartre_census` её проходила. Спрашивать надо про ДИСК: существует ли то,
    что маркер называет.
    """
    from python_bridge import procwatch as PW
    bad = []
    for label, marker, _kind in PW.KNOWN:
        if "/" in marker or "\\" in marker:                   # хвост пути
            cands = [os.path.join(ROOT, *marker.replace("\\", "/").split("/"))]
        elif "." in marker:                                   # дотированный модуль
            cands = [os.path.join(ROOT, *marker.split(".")) + ".py",
                     os.path.join(ROOT, *marker.split("."), "__init__.py")]
        else:                                                 # голое имя
            cands = [os.path.join(ROOT, "scripts", marker + ".py"),
                     os.path.join(ROOT, "python_bridge", marker + ".py")]
        if not any(os.path.exists(c) for c in cands):
            bad.append(f"{label} ({marker})")
    assert not bad, ("маркеры KNOWN не указывают ни на один существующий файл: "
                     + ", ".join(bad))


def test_boot_recovery_asks_the_shared_function():
    """Ни одного самодельного match по строке в загрузочном сценарии.

    Утверждение текстовое, и это его слабое место - но проверяет оно не
    поведение (его проверяют тесты выше), а ОТСУТСТВИЕ ВТОРОЙ КОПИИ вопроса,
    которая текстом и заводится.
    """
    with open(os.path.join(ROOT, "scripts", "boot_recovery.ps1"),
              encoding="utf-8-sig") as fh:
        text = fh.read()
    body = [ln for ln in text.splitlines() if not ln.lstrip().startswith("#")]
    guilty = [ln for ln in body
              if "CommandLine -match" in ln]
    assert not guilty, "опознание подстрокой вернулось в сценарий: " + "; ".join(guilty)
    assert "daemon_ident.ps1" in text
