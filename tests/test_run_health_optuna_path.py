# -*- coding: utf-8 -*-
"""T-088: прибор «жив прогон или застрял» не видел самый частый длинный прогон.

`run_health.drivers()` считал драйвером только владельца дочерних процессов
multiprocessing. Путь optuna (walk_forward -> optimize_supervisor_config_fast ->
supervisor_worker) поднимает воркеров ОБЫЧНЫМИ подпроцессами, признака
`pool_child` у них нет, и на живом прогоне, жёгшем шесть ядер, инструмент
отвечал «драйверов с пулом не найдено».

Таблица процессов здесь РУКОПИСНАЯ - так же, как у fleet.classify_processes.
Прибор, проверяемый только на пустой машине, проверен на ответе «нет».
"""
import importlib.util
import os
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location(
    "run_health", os.path.join(ROOT, "scripts", "run_health.py"))
rh = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rh)


def _p(pid, ppid, cmd, name="python.exe", pool=False, declared=None):
    return {"pid": pid, "ppid": ppid, "cmd": cmd, "name": name,
            "pool_child": pool, "declared_parent": declared,
            "owner": declared if declared is not None else ppid,
            "owner_source": "cmdline" if declared is not None else "ppid",
            "created": time.time() - 600, "age": 600.0}


OPTUNA_TREE = [
    _p(100, 1, "C:/Windows/Explorer.EXE", name="explorer.exe"),
    _p(200, 100, "powershell.exe -NoProfile", name="powershell.exe"),
    _p(300, 200, "python.exe -X utf8 scripts/walk_forward.py EURCAD 2022-01-01"),
    _p(400, 300, "python.exe -m python_bridge.optimize_supervisor_config_fast EURCAD"),
    _p(401, 400, "python.exe -m python_bridge.loadtest.supervisor_worker a.json EURCAD"),
    _p(402, 400, "python.exe -m python_bridge.loadtest.supervisor_worker b.json EURCAD"),
]


def test_the_optuna_path_is_seen_at_all():
    """То, чего не было: воркеры-подпроцессы дают драйвера."""
    drv = rh.drivers(OPTUNA_TREE, None)
    assert [d["pid"] for d in drv] == [400], [d["pid"] for d in drv]
    assert drv[0]["workers"] == 2


def test_the_owner_is_the_nearest_python_ancestor_not_explorer():
    """Отрицательный двойник, и он не выдуман: первая версия правки объявила
    драйвером Explorer.EXE, потому что на Windows он предок половины дерева."""
    drv = rh.drivers(OPTUNA_TREE, None)
    pids = {d["pid"] for d in drv}
    assert 100 not in pids and 200 not in pids
    # и сам walk_forward не драйвер этих воркеров: между ними стоит кампания,
    # владелец - БЛИЖАЙШИЙ питоновский предок
    assert 300 not in pids


def test_pool_children_still_work():
    """Старый путь не сломан: у него владелец объявлен в командной строке."""
    tree = [
        _p(500, 1, "python.exe -X utf8 scripts/config_ab.py AUDUSD"),
        _p(501, 500, "python.exe -c from multiprocessing.spawn import spawn_main; spawn_main(parent_pid=500)",
           pool=True, declared=500),
    ]
    drv = rh.drivers(tree, None)
    assert [d["pid"] for d in drv] == [500]
    assert drv[0]["workers"] == 1


def test_an_idle_machine_stays_silent():
    """Без считающих - ни одного драйвера. Прибор, умеющий только находить,
    бесполезен ровно как прибор, умеющий только подтверждать."""
    assert rh.drivers([_p(600, 1, "python.exe -X utf8 gui/server.py")], None) == []


def test_match_filters_by_command():
    drv = rh.drivers(OPTUNA_TREE, "optimize_supervisor_config_fast")
    assert [d["pid"] for d in drv] == [400]
    assert rh.drivers(OPTUNA_TREE, "нет_такого") == []
