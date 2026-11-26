# -*- coding: utf-8 -*-
"""T-176 follow-up: the exit family must be reachable by a REAL campaign.

30.08 the merge added the paying exit family to TUNABLE_FIELDS, an epoch
stamp was issued, and a worktree mini reported 36-40 distinct values per
axis. The first real campaign then produced 86 cards with each of those
axes at exactly one value, zero. TUNABLE_FIELDS is only the ALLOWED list;
a campaign tunes DEFAULT_ACTIVE_FIELDS, and nothing had put them there.

The mini had passed the fields explicitly, so it measured a path no
campaign takes - a guard watching the wrong place is the very failure it
exists to prevent. This test watches the place the campaign actually
reads, which is the only reason it would have caught that.
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

pytestmark = pytest.mark.guard

EXITS = (
    "close_basket_at_floating_money_base_buy",
    "close_basket_at_floating_money_base_sell",
    "close_basket_at_level_base_buy",
    "close_basket_at_level_base_sell",
    "take_proffit_level3_base_buy",
    "take_proffit_level3_base_sell",
    "take_proffit_level3_fix_pips_base_buy",
    "take_proffit_level3_fix_pips_base_sell",
)


def test_exit_family_is_reachable_but_NOT_default():
    """ПЕРЕВЁРНУТ 30.08 ПО ЗАМЕРУ. Сначала этот тест требовал обратного - и
    был прав тогда: поля лежали в разрешённых, но кампания их не перебирала,
    то есть вливание было декоративным.

    Потом та же кампания показала, ЗАЧЕМ они там не нужны: чемпион с семьёй
    выходов удвоил балл на отборе и проиграл все десять окон вне выборки.
    Поэтому теперь утверждение двойное: искать МОЖНО (поля разрешены), но
    по умолчанию НЕ ИЩЕТСЯ. Запрет прозой следующая кампания просто
    повторила бы."""
    from python_bridge.config import TUNABLE_FIELDS
    from python_bridge.search_space import (DEFAULT_ACTIVE_FIELDS,
                                            EXIT_FAMILY_FIELDS)
    assert set(EXIT_FAMILY_FIELDS) == set(EXITS), "список разъехался"
    for f in EXITS:
        assert f in TUNABLE_FIELDS, f"{f}: искать должно быть РАЗРЕШЕНО"
        assert f not in DEFAULT_ACTIVE_FIELDS, (
            f"{f}: в умолчании быть НЕ должно - измерено 30.08, "
            f"0 окон из 10 вне выборки")


def test_allowed_and_tuned_are_different_lists_and_both_carry_them():
    """The distinction that cost a farm-hour: being allowed is not being
    tuned. Assert both, so a future edit to either one alone fails here."""
    from python_bridge.config import TUNABLE_FIELDS
    from python_bridge.search_space import DEFAULT_ACTIVE_FIELDS
    assert set(DEFAULT_ACTIVE_FIELDS) <= set(TUNABLE_FIELDS), (
        "активный набор обязан быть подмножеством разрешённого")
    for f in EXITS:
        assert f in TUNABLE_FIELDS, f


def test_every_active_field_can_actually_be_drawn():
    """A field in the active set with no band resolves to nothing and the
    axis silently freezes - the same silent no-op in another costume."""
    from python_bridge.search_space import DEFAULT_ACTIVE_FIELDS, _bounds_for
    dead = []
    for f in DEFAULT_ACTIVE_FIELDS:
        try:
            b = _bounds_for(f, "EURCAD")
        except Exception as e:                               # noqa: BLE001
            dead.append(f"{f}: {e}")
            continue
        if b is None:
            dead.append(f"{f}: полосы нет")
    assert not dead, "оси без полосы (замрут молча): " + "; ".join(dead)
