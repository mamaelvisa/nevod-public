# -*- coding: utf-8 -*-
"""Подачи марафона стартуют по одной с зазором и только при запасе ЛОКАЛЬНОЙ памяти.

13.09.2026, вечер: `--parallel 60` означало шестьдесят потоков ОДНОГО процесса на
машине оператора, стартовавших залпом. Залп - это шторм ssh на ферме (MaxStartups) и
шестьдесят срезов ленты в памяти одного python: 80 ГБ машины кончились, оператор убил
процесс руками и перезапустил сессию. Ферма при этом была пуста и здорова.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

import t260_daily_runner as dr                                             # noqa: E402


def test_launch_waits_below_the_floor():
    assert dr.local_ram_ok(dr.LOCAL_RAM_FLOOR_GB - 0.1) is False
    assert dr.local_ram_ok(dr.LOCAL_RAM_FLOOR_GB) is True
    assert dr.LOCAL_RAM_FLOOR_GB >= 8.0, "пол ниже 8 ГБ не спасает 80-гигабайтную машину"


def test_launches_are_staggered_not_fired_at_once():
    assert 0.5 <= dr.LAUNCH_STAGGER_SEC <= 5.0
    assert hasattr(dr, "_LAUNCH_LOCK")


def test_no_measurement_means_no_gate_not_a_deadlock():
    """Без psutil драйвер не должен зависнуть навсегда: нет замера - нет запрета."""
    assert dr.local_ram_ok(float("inf")) is True
