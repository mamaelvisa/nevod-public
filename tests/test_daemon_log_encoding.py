# -*- coding: utf-8 -*-
"""Лог тикета обязан быть UTF-8 независимо от оболочки демона (T-125).

ЗАЧЕМ. Демон запускал тикет как sys.executable БЕЗ -X utf8, и кодировка
перенаправленного stdout дочернего питона на Windows бралась из локали. У
тикета, поднятого демоном из cp1251-оболочки, "[continuous] ВНИМАНИЕ" легло в
лог как c2 cd c8 вместо d1 8d d0 bd - единственная улика о ходе прогона стала
нечитаемой, и заметно это через сутки, когда спросить уже некого.

ЗДЕСЬ ПРОВЕРЯЕТСЯ СБОРКА, А НЕ ЗАПУСК: force_utf8_argv - чистая функция, а
байты в живом логе доказываются мини-прогоном (журнал 22.08), не тестом.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.manager.daemon import force_utf8_argv  # noqa: E402


def test_python_argv_gets_utf8_right_after_the_interpreter():
    argv = [sys.executable, "-m", "python_bridge.optimize_supervisor_config_fast",
            "EURUSD", "2025-01-01", "2025-06-01"]
    out = force_utf8_argv(argv)
    assert out[1:3] == ["-X", "utf8"], out
    assert out[0] == sys.executable and out[3] == "-m", "флаг встал не на место"


def test_it_is_idempotent():
    once = force_utf8_argv([sys.executable, "-m", "x"])
    twice = force_utf8_argv(once)
    assert once == twice, "повторный проход задвоил флаг"
    assert twice.count("utf8") == 1


def test_a_plain_python_exe_name_is_recognised():
    for exe in ("python", "python.exe", "python3", "C:\\Python310\\python.exe"):
        out = force_utf8_argv([exe, "-m", "mod"])
        assert out[1:3] == ["-X", "utf8"], (exe, out)


def test_a_non_python_cmd_is_left_alone():
    """cmd-тикет несёт чужой интерпретатор - навязать ему флаг питона значит
    сломать запуск. Он ДОЛЖЕН остаться нетронутым."""
    argv = ["pwsh", "-File", "backup.ps1"]
    assert force_utf8_argv(argv) == argv
    argv2 = ["rsync", "-a", "src", "dst"]
    assert force_utf8_argv(argv2) == argv2


def test_empty_argv_does_not_crash():
    assert force_utf8_argv([]) == []


def test_the_start_path_actually_calls_it():
    """Хелпер без вызывающего равен отсутствующему - проверяем, что _start
    его зовёт и задаёт PYTHONUTF8 в окружении потомка."""
    import inspect

    from python_bridge.manager import daemon
    src = inspect.getsource(daemon.Daemon._start)
    assert "force_utf8_argv(argv)" in src, "_start не нормализует argv"
    assert "PYTHONUTF8" in src, "_start не задаёт env для внуков"
    assert "env=env" in src, "env собран, но не передан в Popen"
