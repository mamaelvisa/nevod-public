"""T-105: прибор живости обязан видеть прогон, который считает В СВОЁМ процессе.

ПОВОД, измеренный 17.08.2026. `verify_catalog_run` считал питоновскую сторону
штормового окна - pid 3940, 577 с CPU, 983 МБ, - а `run_health.py` в ту же
секунду печатал «считающих прогонов не найдено». Прибор знал два вида работы:
дети пула и воркеры по маркеру. Сверка с MT5 не является ни тем, ни другим -
движок крутится прямо в её процессе, - и потому была невидима.

Цена ответа этого прибора выше, чем кажется: по нему решают, можно ли править
`python_bridge` (дети пула на Windows переимпортируют модуль на лету) и
свободен ли терминал. «Пусто» при живом прогоне - неверный ответ на оба.

Третий по счёту случай одного класса: T-088 (знал только детей пула, не видел
путь optuna), T-093 (опознание демонов подстрокой), теперь T-105. Список
способов запустить работу рос, опознание - нет.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import fleet  # noqa: E402
import run_health  # noqa: E402


def _proc(pid, cmd, ppid=1, name="python.exe", **kw):
    row = {"pid": pid, "ppid": ppid, "name": name, "cmd": cmd,
           "created": float(pid), "age": 600.0}
    row.update(kw)
    return row


VERIFY = _proc(3940, r"C:\Python310\python.exe -X utf8 scripts/verify_catalog_run.py "
                     r"--card run_catalog/T42/x.json --symbol XAUUSD --python-only")


def test_a_verify_pass_is_recognised_as_work():
    assert run_health.is_solo(VERIFY), "сверка с MT5 обязана считаться работой"
    assert run_health.is_compute(VERIFY)


def test_it_becomes_its_own_driver():
    """`drivers()` идёт ОТ ВОРКЕРОВ ВВЕРХ, поэтому одиночку он не найдёт по
    построению - её надо добавлять отдельно, и это добавление здесь стережётся."""
    out = run_health.drivers([VERIFY], None)
    assert len(out) == 1, "одиночка обязана попасть в список прогонов"
    assert out[0]["pid"] == 3940
    assert out[0]["solo"] is True
    assert out[0]["workers"] == 0, "у неё нет воркеров, и это НЕ простой"


def test_the_determinism_exams_count_too():
    for script in ("verify_engine_determinism", "verify_portfolio_determinism"):
        p = _proc(4100, rf"C:\Python310\python.exe -X utf8 scripts/{script}.py")
        assert run_health.is_solo(p), script


def test_an_ordinary_script_is_not_work():
    """Отрицательный двойник: прибор, считающий работой всё подряд, так же
    бесполезен, как не видящий ничего. Проверка сама себе НЕ работа."""
    for cmd in (r"C:\Python310\python.exe -X utf8 scripts/run_health.py",
                r"C:\Python310\python.exe -X utf8 scripts/tasks.py --check",
                r"C:\Python310\python.exe -X utf8 scripts/preflight.py"):
        p = _proc(5000, cmd)
        assert not run_health.is_solo(p), cmd
        assert not run_health.is_compute(p), cmd


def test_the_marker_lives_in_one_place():
    """Маркеры берутся из fleet, из их единственного дома - иначе список
    размножится, как уже размножался HOST_CEILING и адрес фермы."""
    assert "verify_catalog_run" in fleet.SOLO_MARKERS
    assert set(fleet.SOLO_MARKERS).isdisjoint(fleet.WORKER_MARKERS)


def test_a_substring_in_an_argument_is_not_work():
    """Капкан Т81: подстрока в АРГУМЕНТЕ не делает процесс работой. Опознание
    идёт по исполняемой позиции argv (proc_ident, T-028)."""
    p = _proc(6000, r"C:\Python310\python.exe -X utf8 scripts/tasks.py "
                    r"--title verify_catalog_run")
    assert not run_health.is_solo(p)
