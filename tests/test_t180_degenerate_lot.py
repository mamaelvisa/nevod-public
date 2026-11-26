# -*- coding: utf-8 -*-
"""T-180: конфиг, у которого сторона не может торговать собственную лестницу.

МЕХАНИЗМ. max_lot - безразмерный КОЭФФИЦИЕНТ, но движок округляет
произведение max_lot * lots_base на сетку объёма 0.01. Если произведение
падает ниже половины шага, оно нормируется в 0.00, и КАЖДОЕ добавление
колена на этой стороне книжится нулевым объёмом: сторона перестаёт
торговать, а её фантомные ордера продолжают занимать слоты max_open_orders
и двигать счётчик уровня, которым считается шаг сетки.

ПОЧЕМУ ЭТО НЕ МЕЛОЧЬ, числами 30.08: из 2 251 посчитанной карточки
V6_EURCAD_V2 таких 957 (43 процента), а среди ВЕРХУШКИ 100 по доход/пол -
100 из 100. Целевая функция их не встретила случайно, она их ИСКАЛА:
неторгующая сторона не даёт просадки, значит пол мал, значит отношение
велико. Одиннадцать из двадцати уже отсуженных чемпионов вырождены так.

ЧТО ЗДЕСЬ УТВЕРЖДАЕТСЯ - парой, как велит урок того же дня (сторож,
проверенный с одной стороны, кладёт боевой контур):
  * вырожденное сочетание больше НЕ РОЖДАЕТСЯ розыгрышем;
  * нормальные сочетания по-прежнему рождаются, и полоса не схлопнута.
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

pytestmark = pytest.mark.guard

VOLUME_STEP = 0.01


def normalized(coef, lots):
    """Ровно то, что делает движок: коэффициент на лот, потом на сетку."""
    return round(float(coef) * float(lots) + 1e-12, 2)


def test_the_defect_is_reproducible_arithmetically():
    """Числа самого замера: кап 0.28 при лоте 0.01 даёт ноль, при 0.02 - нет.
    Если эта арифметика когда-нибудь перестанет так себя вести, весь разбор
    T-180 надо перечитывать заново."""
    assert normalized(0.28, 0.01) == 0.00
    assert normalized(0.28, 0.02) == 0.01
    # и вот почему это ловушка формы, а не размера: удвоение базы дало
    # стороне в шестнадцать раз больше объёма
    assert normalized(0.28, 0.02) > 0


def test_draw_never_produces_a_side_that_cannot_trade():
    """ГЛАВНОЕ УТВЕРЖДЕНИЕ. Гоняем розыгрыш много раз и требуем, чтобы ни
    одно испытание не получило вырожденную сторону."""
    import optuna
    optuna.logging.set_verbosity(optuna.logging.WARNING)
    from python_bridge.search_space import suggest_config

    bad = []
    study = optuna.create_study(sampler=optuna.samplers.RandomSampler(seed=7))
    for _ in range(150):
        tr = study.ask()
        cfg = suggest_config(tr, "EURCAD", "M15", use_probe=False)
        for side in ("buy", "sell"):
            coef = getattr(cfg, f"max_lot_base_{side}", None)
            lots = getattr(cfg, f"lots_base_{side}", None)
            if coef is None or lots is None:
                continue
            if normalized(coef, lots) == 0.0:
                bad.append((side, coef, lots))
        study.tell(tr, 0.0)
    assert not bad, (
        f"розыгрыш выдал {len(bad)} вырожденных сторон, например {bad[:3]} - "
        f"сторона, которая не может торговать свою лестницу, обязана быть "
        f"невозможной ПО ПОСТРОЕНИЮ, а не отбраковываться после (T-180)")


def test_the_band_is_not_collapsed_by_the_fix():
    """ПАРНОЕ УТВЕРЖДЕНИЕ: запретив вырожденное, мы не должны были схлопнуть
    полосу в одну точку - иначе ось молча перестала бы вращаться, а это тот
    самый немой отказ, от которого весь этот класс проверок и заведён."""
    import optuna
    optuna.logging.set_verbosity(optuna.logging.WARNING)
    from python_bridge.search_space import suggest_config

    seen = {"buy": set(), "sell": set()}
    study = optuna.create_study(sampler=optuna.samplers.RandomSampler(seed=11))
    for _ in range(120):
        tr = study.ask()
        cfg = suggest_config(tr, "EURCAD", "M15", use_probe=False)
        for side in ("buy", "sell"):
            v = getattr(cfg, f"max_lot_base_{side}", None)
            if v is not None:
                seen[side].add(round(float(v), 2))
        study.tell(tr, 0.0)
    for side in ("buy", "sell"):
        assert len(seen[side]) >= 5, (
            f"{side}: у капа осталось {len(seen[side])} разных значений - "
            f"полоса схлопнута, ось больше не вращается")
