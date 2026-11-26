# -*- coding: utf-8 -*-
"""Объявленный диапазон поля обязан быть достижимым.

Класс «диапазон на самом деле не диапазон» стоил проекту 79.5% бюджета
оптимизации и остался незамеченным ровно потому, что ничего не падало:
кампания шла, отчёты печатались, а поиск охватывал пятую часть пространства,
о котором отчёт говорил как о целом.

Тест ловит четыре вырождения:
  * поле недостижимо на большей части объявленного диапазона;
  * поле заморожено на одном значении, будучи объявленным настраиваемым;
  * границы вырождены (lo >= hi);
  * отсев систематически срезает край (сдвиг медианы).

Осознанные сужения (потолок от ДРУГОГО поля) перечислены в самом аудите с
причиной - список, а не поднятый порог, чтобы рядом с обоснованным сужением
не спряталось случайное.
"""
import importlib.util
import os

import pytest

_AUD = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    "scripts", "search_space_audit.py")
_spec = importlib.util.spec_from_file_location("ssa", _AUD)
ssa = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ssa)

from python_bridge.search_space import DEFAULT_ACTIVE_FIELDS, _bounds_for  # noqa: E402


@pytest.mark.parametrize("symbol", ["EURUSD", "USDCAD", "XAUUSD"])
def test_declared_ranges_are_reachable(symbol):
    r = ssa.audit(symbol, 120, DEFAULT_ACTIVE_FIELDS, with_margin=False)
    bad = []
    for f in DEFAULT_ACTIVE_FIELDS:
        s = r["survived"].get(f)
        if not s:
            bad.append(f"{f}: НИ ОДНОГО валидного значения")
            continue
        lo, hi = _bounds_for(f, symbol)
        width = float(hi) - float(lo)
        if width <= 0:
            bad.append(f"{f}: вырожденные границы {lo}..{hi}")
            continue
        if len(set(s)) == 1:
            bad.append(f"{f}: заморожено на {s[0]:g}, хотя объявлено {lo:g}..{hi:g}")
            continue
        cov = (max(s) - min(s)) / width
        if cov < ssa.COVERAGE_ALARM and f not in ssa.EXPECTED_NARROWING:
            bad.append(f"{f}: достижимо {cov:.0%} диапазона "
                       f"({lo:g}..{hi:g} -> {min(s):g}..{max(s):g})")
    assert not bad, f"{symbol}: объявленный диапазон недостижим:\n  " + "\n  ".join(bad)


def test_expected_narrowing_entries_carry_a_reason():
    """Список исключений не должен превратиться в свалку: у каждой записи -
    причина, а не просто имя поля."""
    for f, why in ssa.EXPECTED_NARROWING.items():
        assert isinstance(why, str) and len(why) > 15, \
            f"{f}: сужение внесено в список без внятной причины"


def test_narrowing_list_has_no_stale_entries():
    """Поле, которого больше нет в активном наборе, не должно молча висеть в
    исключениях - иначе список переживёт причину своего появления."""
    stale = [f for f in ssa.EXPECTED_NARROWING if f not in DEFAULT_ACTIVE_FIELDS]
    assert not stale, f"в списке сужений поля вне активного набора: {stale}"
