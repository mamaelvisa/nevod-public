# -*- coding: utf-8 -*-
"""Пространство поиска обязано быть в основном ДОПУСТИМЫМ по построению.

07.08.2026: `mult_stop` тянулся из (0, 37) при `max_open_orders`, стоящем на
базовом 15, и 79.5% всего бюджета оптимизации умирало в validate() ещё до
запуска. Из 150 проб фолда реально считались 28.

Ловушка структурная, а не арифметическая: `max_open_orders` — поле «только
границы», оно НЕ сэмплится, поэтому сэмплер не мог узнать о связи. Тот же
класс в этом файле чинили уже четырежды (adx-гистерезис, недельное окно,
внутридневные окна, ladder repair) — то есть он возвращается при каждом
добавлении поля в активный набор.

Тест меряет ДОЛЮ ДОПУСТИМЫХ ЖРЕБИЕВ напрямую, а не разбирает правила: любая
новая связка «сэмплится против несэмплируемого» немедленно уронит долю.
"""
import collections

import optuna
import pytest

from python_bridge.config import SupervisorConfig
from python_bridge.search_space import DEFAULT_ACTIVE_FIELDS, suggest_config

optuna.logging.set_verbosity(optuna.logging.WARNING)

N = 120
# Порог намеренно мягкий: часть отсева ЗАКОННА - проверка маржи зависит от
# депозита и цены и не выражается границами поля. На исправленном
# пространстве честный отсев по марже ~19%, структурного нет вовсе.
MIN_FEASIBLE = 0.70


def _draw(symbol: str, fields: tuple) -> collections.Counter:
    study = optuna.create_study(directions=["maximize", "maximize"])
    reasons = collections.Counter()
    for _ in range(N):
        t = study.ask()
        cfg = suggest_config(t, symbol, "M1", False, active_fields=fields,
                             baseline=SupervisorConfig(symbol, "M1"))
        problems = cfg.validate()
        if not problems:
            reasons["ok"] += 1
        else:
            for p in problems:
                if "exceeds max_open_orders" in p:
                    reasons["структурный: > max_open_orders"] += 1
                elif "margin" in p or "floating" in p:
                    reasons["маржа (законный)"] += 1
                else:
                    reasons[f"прочее: {p[:50]}"] += 1
        study.tell(t, [1.0, 1.0])
    return reasons


@pytest.mark.parametrize("symbol", ["EURUSD", "USDCAD", "XAUUSD"])
def test_default_field_set_is_mostly_feasible(symbol):
    r = _draw(symbol, DEFAULT_ACTIVE_FIELDS)
    share = r["ok"] / N
    assert share >= MIN_FEASIBLE, (
        f"{symbol}: допустимых жребиев {share:.0%} < {MIN_FEASIBLE:.0%}; "
        f"причины: {dict(r.most_common(4))}")


@pytest.mark.parametrize("symbol", ["EURUSD", "USDCAD"])
def test_no_structural_prunes_at_all(symbol):
    """Отсев по связи с НЕсэмплируемым полем — всегда баг пространства.

    Такой жребий невозможен по построению: сэмплер не видит поля, которое
    его ограничивает, поэтому «иногда попадает» тут не бывает — попадает
    ровно в той доле, в какой позволяют границы, и это чистая потеря.
    """
    r = _draw(symbol, DEFAULT_ACTIVE_FIELDS)
    assert r["структурный: > max_open_orders"] == 0, (
        f"{symbol}: {r['структурный: > max_open_orders']} из {N} жребиев отсеяны "
        f"по несэмплируемой границе - связать её в suggest_config, как сделано "
        f"для mult_stop/mult_start")
