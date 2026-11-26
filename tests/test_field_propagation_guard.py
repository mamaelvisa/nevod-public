# -*- coding: utf-8 -*-
"""Заслонка 2: новое поле обязано ДОЕХАТЬ до всех мест, где оно решает.

ПОВОД. Поле, добавленное в SupervisorConfig, должно попасть в четыре разных
места, и забыть любое из них - значит получить тихое, а не громкое,
расхождение:

  1. PER_SIDE_STATIC_FIELDS   иначе движок его вообще не получит;
  2. static_engine_settings   иначе прогон, ЗАЯВЛЯЮЩИЙ тождество с реальным
                              ботом, потащит с собой поведение, которого у
                              бота нет;
  3. setka_incompatibility_reasons  иначе карточка не будет помечена и
                              .set-экспорт выпустит конфиг, который врёт;
  4. TUNABLE_FIELDS           решение «оптимизатор это выбирает или нет».

Пункт 4 уже стережёт test_ladder_tunables. Здесь - 2 и 3, и стережём их
ПОВЕДЕНИЕМ, а не текстом: тест ставит полю ненулевое значение и смотрит, что
на выходе, вместо того чтобы искать нужную строчку в исходнике. Текстовая
проверка проходит и тогда, когда строчка есть, но не работает.

Написано 2026-08-14 после Т80, где все четыре пункта были выполнены вручную
и правильно - но только потому, что о них помнили. Память не проверка.
"""
from __future__ import annotations

import pandas as pd
import pytest

from python_bridge.config import (PER_SIDE_EA_INPUTS, PER_SIDE_STATIC_FIELDS,
                                  SupervisorConfig)
from python_bridge.search_space import setka_incompatibility_reasons

# Поля, у которых НЕТ входа в реальном EA. max_open_orders_base исключён
# отдельно: у него вход есть (S_/B_MaxOpenOrders), он просто эмитится не
# через PER_SIDE_EA_INPUTS - см. комментарий над этим словарём в config.py.
NEVOD_ONLY = (set(PER_SIDE_STATIC_FIELDS)
              - set(PER_SIDE_EA_INPUTS)
              - {"max_open_orders_base"})

# Поле, которое СОЗНАТЕЛЬНО проходит статический режим насквозь. Пусто, и
# пополнять его следует с обоснованием прямо здесь: любое такое поле делает
# «MT5-identical» неправдой, а этот режим на своей идентичности и стоит
# (ENGINE_PARITY §7.1).
PASSES_THROUGH_STATIC: dict[str, str] = {}

_FINAL = pd.Timestamp("2030-01-01")


def _engine_default(name: str):
    """Дефолт поля EngineSettings - единственный источник правды о том, что
    значит "выключено" для этого поля (T-351)."""
    import dataclasses
    from python_bridge.engine.settings import EngineSettings
    for f in dataclasses.fields(EngineSettings):
        if f.name == name:
            return f.default
    raise AssertionError("нет такого поля в EngineSettings: " + name)


def _cfg(**kw) -> SupervisorConfig:
    return SupervisorConfig(symbol="XAUUSD", use_adx_gate=False,
                            vol_ratio_min=1.0, vol_ratio_max=1.0, **kw)


def test_nevod_only_fields_are_actually_known():
    """Список не должен молча опустеть: если он пуст, тест ниже проходит
    бессодержательно, и это тот же класс, что молчащий прибор."""
    assert NEVOD_ONLY, ("не найдено ни одного поля без EA-входа - либо их "
                        "правда нет, либо PER_SIDE_STATIC_FIELDS/"
                        "PER_SIDE_EA_INPUTS разъехались с этим тестом")


@pytest.mark.parametrize("field", sorted(NEVOD_ONLY))
def test_nevod_only_field_is_disabled_by_static_mode(field):
    """Статический режим ОБЯЗАН обнулить поле, которого у реального бота нет.

    Проверяется поведением: полю даётся ненулевое значение, и смотрится, что
    именно доехало до EngineSettings.
    """
    engine_name = PER_SIDE_STATIC_FIELDS[field]
    for side in ("buy", "sell"):
        cfg = _cfg(**{f"{field}_{side}": 7})
        got = getattr(cfg.static_engine_settings(side, _FINAL), engine_name)
        if field in PASSES_THROUGH_STATIC:
            assert got == 7, (f"{field} объявлено сквозным, но не доехало: {got}")
        else:
            # НЕЙТРАЛЬ БЕРЁТСЯ ИЗ КЛАССА, А НЕ ИЗ ДОПУЩЕНИЯ, ЧТО ОНА ЛОЖЬ
            # (T-351, 18.09.2026). До сих пор все nevod-only поля были
            # нейтральны в нуле, и тест писал "not got". У множителя тейка
            # частичного выхода нейтраль 1.0, а НОЛЬ означает безубыток -
            # то есть самое агрессивное значение рычага. Проверка "not got"
            # на таком поле требовала бы от статического режима ВКЛЮЧИТЬ
            # рычаг на полную. Правильный инвариант сильнее и не нуждается в
            # списке исключений: статический режим обязан вернуть поле к
            # ДЕФОЛТУ EngineSettings, каким бы он ни был.
            assert got == _engine_default(engine_name), (
                f"static_engine_settings НЕ вернуло {engine_name} к дефолту "
                f"{_engine_default(engine_name)!r} (получено {got!r}). "
                f"Статический режим заявляет тождество с "
                f"реальным Setka, у которого такого входа нет - значит либо "
                f"обнулять здесь, либо вписать поле в PASSES_THROUGH_STATIC "
                f"с обоснованием.")


@pytest.mark.parametrize("field", sorted(NEVOD_ONLY))
def test_nevod_only_field_marks_the_card_incompatible(field):
    """Включённое поле обязано дать причину несовместимости.

    Это то, что кладёт пометку В КАРТОЧКУ (колонка mt5_compatible) и
    запрещает .set-экспорт. Без неё прогон с нашим поведением уедет в
    каталог неотличимым от честного.
    """
    clean = _cfg()
    assert setka_incompatibility_reasons(clean) == [], (
        "опорный статический конфиг вдруг несовместим - тест ниже потеряет "
        "смысл, сначала разобраться с этим")
    for side in ("buy", "sell"):
        cfg = _cfg(**{f"{field}_{side}": 7})
        reasons = setka_incompatibility_reasons(cfg)
        assert reasons, (
            f"{field}_{side} включено, а setka_incompatibility_reasons молчит. "
            f"Карточка такого прогона будет помечена MT5-совместимой, и "
            f".set-экспорт его выпустит - см. ENGINE_PARITY §7.1.")
        assert any(field.replace("_base", "") in r for r in reasons), (
            f"причина есть, но не называет {field}: {reasons}. Человек, "
            f"читающий карточку, должен понять, ЧТО именно делает прогон "
            f"нетождественным.")


# T-514 (02.10.2026): the GLOBAL half of the risk-off lever. NEVOD_ONLY above is
# derived from PER_SIDE_STATIC_FIELDS, so it sees the two per-side thresholds
# (riskoff_book_lots_base / riskoff_keep_lots_base) by itself - and cannot see
# riskoff_windows, which is ONE value for both sides and travels through
# global_static_overrides() like trade_pauses. Pinned here by behaviour, in the
# same two places as the per-side fields: static mode must return it to its
# neutral value, and a set value must mark the card.
_WINDOWS = [["2025-01-06T04:10:00", "2025-01-06T05:10:00"]]


def test_riskoff_windows_is_carried_by_the_adaptive_path_and_zeroed_by_static_mode():
    cfg = _cfg(riskoff_windows=_WINDOWS)
    for side in ("buy", "sell"):
        assert len(cfg.base_engine_settings(side, _FINAL).riskoff_windows) == 1, (
            "the adaptive path dropped riskoff_windows - the lever would run "
            "without its gate while the config claims it")
        assert not cfg.static_engine_settings(side, _FINAL).riskoff_windows, (
            "static_engine_settings did NOT zero riskoff_windows: a leg that "
            "claims identity with a real .set would carry a gate the bot lacks")


def test_riskoff_windows_marks_the_card_incompatible():
    assert setka_incompatibility_reasons(_cfg()) == []
    reasons = setka_incompatibility_reasons(_cfg(riskoff_windows=_WINDOWS))
    assert any("riskoff_windows" in r for r in reasons), (
        f"riskoff_windows set, the card is not marked: {reasons}")
