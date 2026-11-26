# -*- coding: utf-8 -*-
"""Проверка диска фермы в обходе здоровья (21.08.2026).

ЗАЧЕМ ОНА ЕСТЬ. Производный слой тикового кэша (mmap-сайдкары) строится на
ферме ПО ТРЕБОВАНИЮ и остаётся лежать: одно 18-месячное окно золота - 2.3 ГБ
(times/bid/ask по 0.77 ГБ, смотрено на диске 21.08), и за один золотой тикет
том похудел с 28 до 24.1 ГБ свободных. Место тратит очередь, молча. Кончается
оно не грохотом, а тем, что воркеры перестают стартовать по
fleet_policy.DISK_FLOOR_GB - и снаружи это неотличимо от «ферма недогружена»,
то есть ровно от той беды, которую весь вечер 21.08 и разбирали.

ЧТО ЗДЕСЬ ЗАКРЕПЛЕНО, кроме порогов: неизмеренное не равно здоровому. Проба,
которая не дошла до фермы, обязана сказать это в лог и НЕ вернуть «норму» -
иначе молчащий монитор выглядит как исправный.
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import health_sweep as hs                                     # noqa: E402
from python_bridge.fleet_policy import DISK_FLOOR_GB          # noqa: E402


class _Sample:
    def __init__(self, reachable=True, disks=None, error=None):
        self.reachable = reachable
        self.disks = disks if disks is not None else {}
        self.error = error


@pytest.fixture()
def farm(monkeypatch):
    """Подменить пробу фермы и заглушить лог (он пишет в файл проекта)."""
    import fleet
    monkeypatch.setattr(hs, "log", lambda *a, **k: None)
    box = {}

    def put(sample):
        monkeypatch.setattr(fleet, "sample_farm", lambda *a, **k: sample)
        box["sample"] = sample
    return put


def test_healthy_volume_is_silent(farm):
    farm(_Sample(disks={"/data/tick_cache": DISK_FLOOR_GB + 100.0,
                        "/": 60.0}))
    assert hs.check_farm_disk() == []


def test_below_the_floor_is_the_loud_one(farm):
    farm(_Sample(disks={"/data/tick_cache": DISK_FLOOR_GB - 1.0}))
    problems = hs.check_farm_disk()
    assert len(problems) == 1
    assert problems[0].key == "farm_disk_floor"
    assert "НИЖЕ ПОЛА" in problems[0].text


def test_the_headroom_speaks_before_the_floor(farm):
    """Смысл запаса - фора, а не констатация. Тревога обязана прозвучать,
    пока место ещё есть."""
    farm(_Sample(disks={"/data/tick_cache": DISK_FLOOR_GB + 1.0}))
    problems = hs.check_farm_disk(headroom_gb=10.0)
    assert len(problems) == 1
    assert problems[0].key == "farm_disk_low"
    assert problems[0].key != "farm_disk_floor", "запас не должен кричать отказом"


def test_the_two_levels_do_not_share_a_cooldown(farm):
    """Остывание считается ПО КЛЮЧУ. Будь ключ один, предупреждение
    заглушило бы настоящий отказ на шесть часов - то есть тревога тем
    надёжнее молчала бы, чем хуже становилось."""
    farm(_Sample(disks={"/data/tick_cache": DISK_FLOOR_GB + 1.0}))
    warn = hs.check_farm_disk(headroom_gb=10.0)[0].key
    farm(_Sample(disks={"/data/tick_cache": DISK_FLOOR_GB - 1.0}))
    crit = hs.check_farm_disk(headroom_gb=10.0)[0].key
    assert warn != crit


def test_unreachable_farm_is_not_reported_as_healthy(farm, monkeypatch):
    """Проба не дошла - это НЕ «норма». Возвращать беду тоже нельзя (про
    недоступность кричат другие проверки), поэтому единственный честный
    выход - сказать в лог. Здесь и проверяется, что сказано."""
    said = []
    monkeypatch.setattr(hs, "log", lambda line: said.append(line))
    farm(_Sample(reachable=False, error="connect: timed out"))
    assert hs.check_farm_disk() == []
    assert any("НЕ ИЗМЕРЕН" in s for s in said)


def test_a_probe_without_the_cache_volume_is_not_healthy_either(farm, monkeypatch):
    """Том мог переехать или проба - смениться. Взять вместо него корневой
    и объявить норму значит охранять не тот диск."""
    said = []
    monkeypatch.setattr(hs, "log", lambda line: said.append(line))
    farm(_Sample(disks={"/": 500.0}))
    assert hs.check_farm_disk() == []
    assert any("НЕ ИЗМЕРЕН" in s for s in said)


def test_the_check_is_actually_wired_into_the_sweep():
    """Прибор без вызывающего равен отсутствию прибора - стоячее правило
    проекта. Проверка обязана стоять в списке обхода, а не только
    существовать в файле."""
    src = open(hs.__file__, encoding="utf-8").read()
    body = src.split("def main(", 1)[1]
    assert "check_farm_disk" in body, \
        "проверка написана, но обход её не зовёт"
