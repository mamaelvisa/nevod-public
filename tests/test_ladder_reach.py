# -*- coding: utf-8 -*-
"""Дальнобойность лестницы считается ОДНОЙ формулой, и она ярусная.

ЧТО БЫЛО. Две копии: scripts/reach_requirement.py::ladder_reach шла через
formulu ярусов самого движка (engine/tiers.grid_step_pips), а
scripts/ladder_ab.py::ladder_reach_usd - через арифметическую прогрессию
`n*step + add*(n-1)*n/2`. Копия расходилась ДВАЖДЫ, и обе поломки этот файл
проверяет отдельно, потому что починка одной оставила бы вторую:

  1. ИГНОРИРОВАЛА grid_level - колено, с которого прибавка вообще начинается.
     Прогрессия эквивалентна ОДНОМУ значению, grid_level=2, и неверна при
     любом другом: при grid_level=0 прибавки нет вовсе (345 пипс против её
     1605), при 6 она включается с шестого колена (1005). На реальной карточке
     это давало почти весь разрыв (+60.3%), тогда как второй ярус у неё
     начинался на колене 15 из 15;
  2. БРАЛА pip УМОЛЧАНИЕМ 0.01 (пип золота), а оба вызова шли без него - на
     FX печаталось число в СТО раз больше настоящего.

Тесты написаны так, чтобы ПРОВАЛИТЬСЯ на старой формуле: каждый сравнивает
ярусный ответ с тем, что дала бы прогрессия, и требует, чтобы они различались.
Тест, который проходит на обеих реализациях, ничего не доказывает - за этот
класс проект платил сегодня четырежды.
"""
from __future__ import annotations

import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from reach_requirement import ladder_reach, ladder_reach_pips  # noqa: E402


def _progression(cfg: dict, side: str, n: int) -> float:
    """Снятая копия - ровно то, что лежало в ladder_ab до 15.08."""
    step = float(cfg.get(f"grid_step_base_pips_{side}") or 0)
    add = float(cfg.get(f"grid_add_pips_base_{side}") or 0)
    return n * step + add * (n - 1) * n / 2.0


def _cfg(**over) -> dict:
    """grid_level=2 в основе НЕ случайно: это единственное значение, при
    котором снятая прогрессия совпадает с движком, и опора теста ниже."""
    base = {
        "grid_step_base_pips_buy": 23, "grid_step_base_pips_sell": 23,
        "grid_add_pips_base_buy": 12, "grid_add_pips_base_sell": 12,
        "max_open_orders_base_buy": 15, "max_open_orders_base_sell": 15,
        "grid_level_base_buy": 2, "grid_level_base_sell": 2,
        "grid_level2_start_base_buy": 0, "grid_level2_start_base_sell": 0,
        "grid_level2_add_pips_base_buy": 0, "grid_level2_add_pips_base_sell": 0,
    }
    base.update(over)
    return base


def test_progression_agrees_at_the_one_value_it_encodes():
    """Опора: при grid_level=2 и выключенном втором ярусе обе формулы обязаны
    совпасть - прогрессия и ЕСТЬ этот случай. Без опоры «различаются» ниже
    ничего не значило бы: расхождение могло быть разными единицами или
    смещением на колено."""
    cfg = _cfg()
    n = cfg["max_open_orders_base_buy"]
    tiered = ladder_reach_pips(cfg, "EURCAD", "buy", [n])[n]
    assert tiered == pytest.approx(_progression(cfg, "buy", n))


def test_grid_level_delays_the_add_and_the_progression_misses_it():
    """ПЕРВОЕ расхождение, с колена 2 - и оно НЕ про ярусы.

    Геометрия взята с настоящей карточки
    run_catalog/T80_DEPTH_V2_VC0/EURCAD_0075de69.json, buy: шаг 23, прибавка
    12, grid_level_base_buy=6. Первые пять колен идут ровным шагом 23,
    прогрессия же начисляет прибавку с колена 2.

    ЗДЕСЬ 1005, а у самой карточки 1001: у неё вдобавок живёт второй ярус с
    grid_level2_start=15 при потолке 15, и он срезает последнее колено со 143
    до 139. Разница в 4 пипса из 604 - ровно та мера, в какой ярус к этой
    поломке причастен, и причина, по которой чинить надо было не его."""
    cfg = _cfg(grid_level_base_buy=6)
    n = cfg["max_open_orders_base_buy"]
    steps = ladder_reach_pips(cfg, "EURCAD", "buy", list(range(1, n + 1)))
    per_knee = [steps[1]] + [steps[k] - steps[k - 1] for k in range(2, n + 1)]
    assert per_knee[:5] == [23.0] * 5, "прибавка началась раньше grid_level"
    assert per_knee[5] > per_knee[4], "прибавка не началась на grid_level"

    tiered = steps[n]
    assert tiered == pytest.approx(1005.0)
    assert _progression(cfg, "buy", n) == pytest.approx(1605.0)
    assert _progression(cfg, "buy", n) > tiered * 1.5, \
        "прогрессия обязана заметно завышать - иначе тест не про ту поломку"


def test_grid_level_zero_switches_the_add_off_entirely():
    """Другой конец той же поломки, и он больше первого: grid_level=0 значит
    «прибавки нет вовсе», каждое колено идёт ровным шагом. Прогрессия при этом
    насчитывает 1605 против настоящих 345 - завышение в 4.7 раза."""
    cfg = _cfg(grid_level_base_buy=0)
    n = cfg["max_open_orders_base_buy"]
    tiered = ladder_reach_pips(cfg, "EURCAD", "buy", [n])[n]
    assert tiered == pytest.approx(345.0)
    assert _progression(cfg, "buy", n) / tiered > 4.0


def test_second_tier_is_also_honoured():
    """ВТОРОЕ расхождение - собственно ярусы. Проверяется отдельно, потому что
    на карточке из задачи оно почти ничего не вносило, и тест только на нём
    прошёл бы даже с невылеченным grid_level."""
    flat = _cfg()
    tier = _cfg(grid_level2_start_base_buy=7, grid_level2_add_pips_base_buy=9)
    n = flat["max_open_orders_base_buy"]
    a = ladder_reach_pips(flat, "EURCAD", "buy", [n])[n]
    b = ladder_reach_pips(tier, "EURCAD", "buy", [n])[n]
    assert b != pytest.approx(a), "второй ярус не влияет на дальность"
    # прогрессия слепа к ярусу по построению - её ответ на обоих конфигах один
    assert _progression(flat, "buy", n) == _progression(tier, "buy", n)


def test_pip_comes_from_the_symbol_not_from_a_default():
    """Вторая поломка копии: pip=0.01 умолчанием. Один и тот же конфиг обязан
    дать РАЗНУЮ дальность в единицах цены на золоте и на FX, ровно в 100 раз."""
    cfg = _cfg()
    n = cfg["max_open_orders_base_buy"]
    fx = ladder_reach(cfg, "EURCAD", "buy", [n])[n]
    gold = ladder_reach(cfg, "XAUUSD", "buy", [n])[n]
    assert gold == pytest.approx(fx * 100, rel=1e-6)


def test_ladder_ab_wrapper_requires_a_symbol():
    """Обёртка не имеет умолчания у символа: молчаливое умолчание и было
    механизмом стократной ошибки, и восстанавливать его ради совместимости
    сигнатуры нельзя."""
    from ladder_ab import ladder_reach_usd
    cfg = _cfg()
    n = cfg["max_open_orders_base_buy"]
    assert ladder_reach_usd(cfg, "buy", "EURCAD") == pytest.approx(
        ladder_reach(cfg, "EURCAD", "buy", [n])[n])
    with pytest.raises(TypeError):
        ladder_reach_usd(cfg, "buy")            # symbol не подставится молча
