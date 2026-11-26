# -*- coding: utf-8 -*-
"""«Ничего не пишу» - это ОТВЕТ, а не молчание.

09.09.2026. Пул резервирует дисковую цену окна на каждое задание, и ноль в disk_mb он
трактует как «клиент не смог посчитать» - тогда цену назначает он сам по своему кэшу.
Правило верное и оплачено ночью заполненного тома, но задание с --no-slice-cache не
строит сайдкаров ВОВСЕ: очередь стояла с «свободно 0.4 ГБ, нужно 0.9» при полутора
сотнях свободных гигабайт памяти.

Проверяются обе стороны решения: явное False снимает цену, а отсутствие поля (старый
клиент) её сохраняет - иначе первая же чужая подача уронила бы том.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from python_bridge.remote import farm_pool                     # noqa: E402


class _Pool:
    """Достаточная часть сервера: цена по кэшу фермы всегда 900 МБ."""

    def __init__(self):
        self._farm_price = 900.0

    def _farm_side_price(self, meta, cache_dir):
        return self._farm_price

    window_of = staticmethod(lambda meta: ("EURCHF", "2024-12-01", "2025-12-01"))
    _window_disk_price = farm_pool.FarmPool._window_disk_price


def test_explicit_false_removes_the_price():
    p = _Pool()
    meta = {"disk_mb": 0.0, "writes_sidecars": False}
    assert p._window_disk_price(meta, None) == 0.0


def test_missing_field_keeps_the_farm_side_price():
    """Старый клиент не знает про поле - его цена обязана остаться."""
    p = _Pool()
    assert p._window_disk_price({"disk_mb": 0.0}, None) == 900.0


def test_true_keeps_the_price_even_when_client_declares_zero():
    p = _Pool()
    assert p._window_disk_price({"disk_mb": 0.0, "writes_sidecars": True}, None) == 900.0


def test_declared_price_still_wins_when_bigger():
    """Недооценка диска - направление, которое заполняет том: берём БОЛЬШЕЕ."""
    p = _Pool()
    assert p._window_disk_price({"disk_mb": 2500.0, "writes_sidecars": True}, None) == 2500.0


def test_garbage_in_disk_mb_does_not_raise():
    p = _Pool()
    assert p._window_disk_price({"disk_mb": "много", "writes_sidecars": True}, None) == 900.0
