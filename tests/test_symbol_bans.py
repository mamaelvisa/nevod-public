# -*- coding: utf-8 -*-
"""Отстранённый символ не возвращается в кампании через резолвер чемпионов.

РЕШЕНИЕ ОПЕРАТОРА 11.09.2026 по CADJPY: «убираем паршивую овцу с занесением в
личное дело, отметь, чтобы она не проскальзывала случайно в кампании». Ключевое
слово - СЛУЧАЙНО. Вывод, записанный прозой, живёт до конца сессии: следующий
драйвер берёт ноги из паспорта, из планки или из аргумента --symbols и молча
возвращает пару обратно. Поэтому проверяется не наличие записи в файле, а ОТКАЗ
в узком месте - `champions.effective()`, через которое ногу резолвят все
кампании.

Второе, что здесь приколочено: клапан ИМЕНной. Если бы NEVOD_ALLOW_BANNED=1 было
единственной формой, оно осело бы в чьём-нибудь окружении и отменило весь реестр
незаметно - тот же класс, что и --no-verify у preflight.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

import symbol_bans                                             # noqa: E402


def test_cadjpy_is_banned_with_numbers_and_an_owner():
    """Личное дело - это дата, задача и ЧИСЛА, иначе это мнение."""
    rows = symbol_bans.load()
    assert "CADJPY" in rows, sorted(rows)
    row = rows["CADJPY"]
    assert row["task"] and row["since"] == "2026-09-11", row
    assert "1.41" in row["why"] and "3437" in row["why"].replace(" ", ""), row["why"]
    assert symbol_bans.check_registry() == [], symbol_bans.check_registry()


def test_the_resolver_refuses_a_banned_symbol(monkeypatch):
    """ГЛАВНОЕ: отказ живёт в резолвере, а не в списке ног."""
    monkeypatch.delenv(symbol_bans.ENV_VALVE, raising=False)
    import champions
    try:
        champions.effective("CADJPY")
    except symbol_bans.SymbolBanned as e:
        assert "CADJPY" in str(e)
    else:
        raise AssertionError("отстранённая пара прошла через резолвер чемпионов")
    got = champions.effective("EURUSD")
    assert got["symbol"] == "EURUSD", got


def test_the_valve_is_per_symbol(monkeypatch):
    monkeypatch.setenv(symbol_bans.ENV_VALVE, "EURUSD")
    assert not symbol_bans.allowed_by_env("CADJPY")
    monkeypatch.setenv(symbol_bans.ENV_VALVE, "cadjpy,eurusd")
    assert symbol_bans.allowed_by_env("CADJPY")
    monkeypatch.setenv(symbol_bans.ENV_VALVE, "1")
    assert symbol_bans.allowed_by_env("CADJPY")
    monkeypatch.delenv(symbol_bans.ENV_VALVE, raising=False)
    assert not symbol_bans.allowed_by_env("CADJPY")


def test_a_symbol_list_is_filtered_with_reasons(monkeypatch):
    """Драйверу со списком ног нужен не только отказ, но и причина в журнал."""
    monkeypatch.delenv(symbol_bans.ENV_VALVE, raising=False)
    keep, dropped = symbol_bans.filter_symbols(["EURUSD", "CADJPY", "AUDCAD"])
    assert keep == ["EURUSD", "AUDCAD"], keep
    assert len(dropped) == 1 and dropped[0][0] == "CADJPY"
    assert "хвост" in dropped[0][1], dropped
