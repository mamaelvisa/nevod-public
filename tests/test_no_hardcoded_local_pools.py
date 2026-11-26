# -*- coding: utf-8 -*-
"""Локальный пул процессов не должен нести вбитое руками число.

07.08.2026: walk_forward держал max_workers=12, resweep_compare - свой
собственный 12. На 8-ядерной машине это 13 процессов и 0.7 ГБ свободной
памяти из 80. Числа расходились не по злому умыслу - их просто некуда было
деть, кроме литерала, и починка одного не чинила второй.

РЕЧЬ ТОЛЬКО О ЛОКАЛЬНЫХ ПУЛАХ. Удалённые (RemoteSpec/remote_max_workers)
осознанно задаются под конкретное исследование вместе с mem_per_worker_mb -
у золота это 2 воркера по 15 ГБ, и никакая общая политика этого не знает.
"""
import os
import re

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCAN_DIRS = ("scripts", "python_bridge")

# Пул процессов/потоков ЗДЕСЬ с числовым литералом.
_POOL = re.compile(r"(?:ProcessPoolExecutor|ThreadPoolExecutor)\(\s*max_workers\s*=\s*(\d+)")

# Осознанные исключения: пометить в коде маркером на самой строке или в
# комментарии над ней. Окно намеренно широкое: обоснование - это абзац
# ("почему именно 4"), а не приписка в конце строки.
_ALLOW_MARK = "fleet-policy-exempt"
_MARK_LOOKBACK = 8


def _sources():
    for d in SCAN_DIRS:
        for root, dirs, files in os.walk(os.path.join(REPO, d)):
            dirs[:] = [x for x in dirs if x != "__pycache__"]
            for fn in files:
                if fn.endswith(".py"):
                    yield os.path.join(root, fn)


# Потолок воркеров на машину. Тот же класс, что и пул выше, только он
# успел размножиться на моих глазах: 08.08.2026 литерал «8 if local else 24»
# нашёлся в scripts/fleet.py И в scripts/fleet_heal.py, куда я его сам
# скопировал часом раньше, когда писал уборщика.
_CEILING = re.compile(r"\b8\s+if\s+.*\.name\s*==\s*[\"']local[\"']\s+else\s+\d+")


def test_host_ceiling_comes_from_the_policy():
    offenders = []
    for path in _sources():
        if path.endswith(os.path.join("python_bridge", "fleet_policy.py")):
            continue                      # здесь ему и место
        for i, line in enumerate(
                open(path, encoding="utf-8", errors="replace").read().splitlines()):
            if _CEILING.search(line):
                offenders.append(f"{os.path.relpath(path, REPO)}:{i+1}")
    assert not offenders, ("потолок воркеров вбит мимо политики - взять "
                           "fleet_policy.host_ceiling():\n  " + "\n  ".join(offenders))


def test_policy_ceilings_are_sane():
    """Потолок обязан быть положительным и не ниже одного воркера: ноль или
    отрицательное молча остановят машину, и это будет выглядеть как
    «нет работы», а не как ошибка настройки."""
    from python_bridge.fleet_policy import (HOST_CEILING, HOST_CEILING_DEFAULT,
                                            host_ceiling)
    assert HOST_CEILING_DEFAULT >= 1
    for name, v in HOST_CEILING.items():
        assert isinstance(v, int) and v >= 1, f"{name}: потолок {v}"
    assert host_ceiling("машина-которой-нет") == HOST_CEILING_DEFAULT


def test_local_pools_come_from_the_policy():
    offenders = []
    for path in _sources():
        lines = open(path, encoding="utf-8", errors="replace").read().splitlines()
        for i, line in enumerate(lines):
            m = _POOL.search(line)
            if not m:
                continue
            context = " ".join(lines[max(0, i - _MARK_LOOKBACK):i + 1])
            if _ALLOW_MARK in context:
                continue
            offenders.append(f"{os.path.relpath(path, REPO)}:{i+1}: "
                             f"max_workers={m.group(1)} -> взять из "
                             f"fleet_policy.local_slots() либо пометить "
                             f"{_ALLOW_MARK} с обоснованием")
    assert not offenders, "жёстко вбитый размер локального пула:\n  " + "\n  ".join(offenders)
