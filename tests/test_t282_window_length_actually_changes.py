# -*- coding: utf-8 -*-
"""Длина окна обязана МЕНЯТЬСЯ от флага, а не только имя каталога.

ИНЦИДЕНТ 12.09.2026. Кампания на 24-месячных окнах полтора часа считала карточки,
бит в бит равные 12-месячным. Флаг --months 24 работал наполовину: он ставил
globals()["MONTHS"] = 24 и строил 111 стартов вместо 163, но КОНЕЦ окна каждого
задания считала window_end(start), у которой months=MONTHS связалось при импорте и
навсегда осталось 12. Карточки легли под суффиксом _M24 и выглядели новой работой.

Поймано не глазами, а мини-прогоном разбора: сделок 13 219 против 13 219 и углубление
пола ровно 1.00 - числа, которых не может быть, если окно действительно выросло вдвое.
Здесь приколочен весь класс: значение по умолчанию, прочитанное при определении
функции, не видит более позднего изменения глобальной переменной.
"""
import datetime as dt
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

import t260_daily_runner as dr                                 # noqa: E402


def _span_days(start: str, end: str) -> int:
    return (dt.date.fromisoformat(end) - dt.date.fromisoformat(start)).days


def test_window_end_follows_months_set_after_import(monkeypatch):
    """ГЛАВНОЕ: смена MONTHS после импорта обязана двигать конец окна."""
    monkeypatch.setattr(dr, "MONTHS", 24)
    got = dr.window_end("2022-07-06")
    assert _span_days("2022-07-06", got) > 700, (
        "окно осталось годовым при MONTHS=24: %s" % got)


def test_twelve_months_still_means_twelve():
    monkeypatch_free = dr.window_end("2022-06-01", 12)
    assert monkeypatch_free == "2023-06-01", monkeypatch_free
    assert 360 <= _span_days("2022-06-01", monkeypatch_free) <= 370


def test_explicit_argument_wins_over_the_global(monkeypatch):
    monkeypatch.setattr(dr, "MONTHS", 24)
    got = dr.window_end("2022-06-01", 12)
    assert _span_days("2022-06-01", got) <= 370, got


def test_catalog_suffix_and_window_move_together(monkeypatch):
    """Имя каталога и реальное окно - две величины про одно; разъехавшись, они лгут."""
    monkeypatch.setattr(dr, "MONTHS", 24)
    monkeypatch.setattr(dr, "MONTHS_USED", 24)
    cat = dr.catalog_dir("AUDNZD", "cent")
    assert cat.endswith("_M24"), cat
    assert _span_days("2022-07-06", dr.window_end("2022-07-06")) > 700
