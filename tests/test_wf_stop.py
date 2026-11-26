# -*- coding: utf-8 -*-
"""Остановка прогона снимает ВСЮ работу, а не только драйвер.

Повод. До 08.08.2026 остановка прогона делалась убийством PID руками, в
нужном порядке, по памяти - и ошибка в порядке перезапускала ровно ту
кампанию, которую останавливаешь: живой драйвер просто ставит следующий
фолд.

Ошибка, пойманная СУХИМ ПРОГОНОМ на живом золоте 08.08 23:30. Первая
версия искала жертв обходом дерева процессов от драйвера - и нашла один
драйвер. Владелец кампании (optimize_supervisor_config_fast, PID 12744)
оказался НЕ потомком драйвера: его родитель 9356. Применение сняло бы
драйвер и оставило кампанию с четырьмя supervisor_worker сиротами.
Поэтому владелец ищется ещё и по символу прогона, а его поддерево берётся
от него самого - других нитей, связывающих его с прогоном, нет: дети
названы по временному каталогу optuna.
"""
import importlib.util
import os

_SPEC = importlib.util.spec_from_file_location(
    "wf_stop",
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                 "scripts", "wf_stop.py"))
ws = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(ws)


def _p(pid, ppid, cmd):
    return {"pid": pid, "ppid": ppid, "cmd": cmd}


# Ровно снимок живого прогона золота 08.08.2026 23:30.
GOLD = [
    _p(7736, 13764, r"python -X utf8 -u scripts/walk_forward.py XAUUSD "
                    r"2022-06-01 2026-07-15 --out-dir run_catalog/T13R_XAUUSD"),
    _p(12744, 9356, "python -m python_bridge.optimize_supervisor_config_fast "
                    "XAUUSD 2023-09-01 2025-03-01 --n-trials 35"),
    _p(9984, 12744, r"python -m python_bridge.loadtest.supervisor_worker C:\Temp\setka_optuna_k9pl"),
    _p(11776, 12744, r"python -m python_bridge.loadtest.supervisor_worker C:\Temp\setka_optuna_k9pl"),
    _p(18688, 12744, r"python -m python_bridge.loadtest.supervisor_worker C:\Temp\setka_optuna_k9pl"),
    _p(19268, 12744, r"python -m python_bridge.loadtest.supervisor_worker C:\Temp\setka_optuna_k9pl"),
]


def test_the_incident_all_six_are_found():
    """Именно этот случай первая версия и провалила: находила одного."""
    driver, tree = ws.find_run("run_catalog/T13R_XAUUSD", GOLD, "XAUUSD")
    assert driver["pid"] == 7736
    assert {p["pid"] for p in tree} == {12744, 9984, 11776, 18688, 19268}


def test_campaign_owner_is_not_a_descendant_of_the_driver():
    """Свойство, из-за которого обхода дерева не хватает: закрепляем его,
    чтобы будущая «упрощающая» правка не вернула прежнюю дыру."""
    assert next(p for p in GOLD if p["pid"] == 12744)["ppid"] != 7736


def test_another_symbol_is_untouched():
    """Параллельный прогон по другой паре не должен попасть под снятие."""
    procs = GOLD + [
        _p(5000, 1, "python -m python_bridge.optimize_supervisor_config_fast "
                    "AUDNZD 2023-09-01 2025-03-01"),
        _p(5001, 5000, r"python -m python_bridge.loadtest.supervisor_worker C:\Temp\x"),
    ]
    _, tree = ws.find_run("run_catalog/T13R_XAUUSD", procs, "XAUUSD")
    assert 5000 not in {p["pid"] for p in tree}
    assert 5001 not in {p["pid"] for p in tree}


def test_symbol_matches_as_a_token_not_a_substring():
    """«XAUUSD» внутри пути не делает процесс жертвой - иначе под снятие
    попал бы любой процесс, чей путь содержит имя символа."""
    procs = [_p(6000, 1, r"python -m python_bridge.optimize_supervisor_config_fast "
                         r"EURUSD --cache C:\data\XAUUSD_2022\x")]
    _, tree = ws.find_run("run_catalog/T13R_XAUUSD", procs, "XAUUSD")
    assert tree == []


def test_missing_driver_does_not_crash():
    """Прогон уже остановлен - команда обязана сказать это, а не упасть."""
    driver, tree = ws.find_run("run_catalog/T13R_XAUUSD", [], "XAUUSD")
    assert driver is None and tree == []


# --- список разрешённых к снятию ---

def test_killable_matches_whole_tokens_only():
    """Тот же само-убийственный класс, что трижды ловил уборщик сирот:
    подстрока поймала бы и сам этот скрипт, и оболочку, напечатавшую слово."""
    assert ws._is_killable("python -m python_bridge.loadtest.supervisor_worker x") == "supervisor_worker"
    assert ws._is_killable("python scripts/walk_forward.py EURUSD") == "walk_forward"
    assert ws._is_killable("echo walk_forward") is None
    assert ws._is_killable("python scripts/wf_stop.py run_catalog/T13R_XAUUSD") is None


def test_unrelated_python_is_never_killable():
    for cmd in ("python -m http.server",
                "python scripts/fleet.py monitor",
                "python scripts/mt5_idle_reaper.py --apply"):
        assert ws._is_killable(cmd) is None, cmd
