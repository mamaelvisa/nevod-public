# -*- coding: utf-8 -*-
"""T-180 п.1: предполётная отвергает конфиг с НЕТОРГУЮЩЕЙ стороной.

Кап лота - КОЭФФИЦИЕНТ базового лота, и произведение max_lot_base * lots_base
округляется на сетку объёма 0.01. Кап ниже единицы попадает внутрь кванта:
0.28 при базе 0.01 даёт 0.0028 -> 0.00, и колена стороны добавляются НУЛЕВЫМ
объёмом. Реальный MT5 отверг бы такой ордер по volume_min, наш движок его
принимает - фантом занимает слот max_open_orders и двигает счётчик уровня,
раздвигая сетку без риска, а пол конфига выходит заниженным.

Пара, ради которой тест заведён: ВЫРОЖДЕННЫЙ отвергается, НОРМАЛЬНЫЙ проходит.
Плюс два контракта, которые легко сломать заодно: кап 0 означает «без капа» и
обязан проходить, а кап от единицы и выше не трогается вовсе.

Отдельно пришпилена РЕПЛИКА округления: предполётная не может позволить себе
импорт движка (~0.9 с и 400 подмодулей numpy/pandas на каждый вызов), поэтому
правило скопировано в config.py - и здесь сверяется с настоящим методом движка
на сетке значений. Разъедутся - краснеет этот тест, а не отчёт через месяц.
"""
import pytest

from python_bridge.config import (
    LOT_EXP,
    SupervisorConfig,
    normalize_lot,
    zero_lot_sides,
)

pytestmark = pytest.mark.guard


def _cfg(**overrides) -> SupervisorConfig:
    base = dict(
        symbol="EURUSD",
        grid_step_base_pips_buy=25, grid_step_base_pips_sell=25,
        take_proffit_base_pips_buy=18, take_proffit_base_pips_sell=18,
        multi_lots_factor_base_buy=1.35, multi_lots_factor_base_sell=1.35,
        mult_stop_base_buy=6, mult_stop_base_sell=6,
        max_lot_base_buy=8.0, max_lot_base_sell=8.0,
        lots_base_buy=0.01, lots_base_sell=0.01,
        adx_trend_threshold=30.0, adx_release_threshold=25.0,
    )
    base.update(overrides)
    return SupervisorConfig(**base)


def _zero_lot_problems(cfg) -> list:
    return [p for p in cfg.validate() if "0.00" in p and "T-180" in p]


# --- ПАРА, РАДИ КОТОРОЙ ВСЁ ЗАТЕВАЛОСЬ ------------------------------------

def test_degenerate_config_is_refused():
    """Пример из замера T-180, число в число: кап 0.28 при базе 0.01."""
    cfg = _cfg(max_lot_base_sell=0.28, lots_base_sell=0.01)
    problems = _zero_lot_problems(cfg)
    assert len(problems) == 1, cfg.validate()
    p = problems[0]
    # причина обязана назвать СТОРОНУ и ОБА числа - оператор читает её из
    # трейсбека воркера, а не из исходника
    assert "sell" in p and "0.28" in p and "0.01" in p, p
    assert "volume_min" in p


def test_normal_config_passes():
    """Тот же конфиг с шипованным капом 8.0 не имеет претензий вообще."""
    assert _cfg().validate() == []


# --- ЧТО НЕЛЬЗЯ СЛОМАТЬ ЗАОДНО --------------------------------------------

def test_cap_at_or_above_one_is_untouched():
    """Кап >= 1 не может выродиться: произведение не меньше базы, а база
    сама уже лежит на сетке объёма."""
    for cap in (1.0, 1.5, 8.0, 15.0, 100.0):
        cfg = _cfg(max_lot_base_buy=cap, max_lot_base_sell=cap)
        assert zero_lot_sides(cfg) == [], cap
        assert _zero_lot_problems(cfg) == [], cap


def test_zero_cap_means_uncapped_and_still_passes():
    """max_lot_base == 0 - это «без капа», а не «ноль лотов». Движок
    применяет кап только при max_lot != 0.0, validate() говорит это же в
    своём сообщении, и tests/test_config.py это уже пришпилил - проверка
    T-180 не смеет отменить контракт."""
    cfg = _cfg(max_lot_base_buy=0.0, max_lot_base_sell=0.0)
    assert zero_lot_sides(cfg) == []
    assert cfg.validate() == []


def test_only_the_dead_side_is_named():
    """Стороны судятся порознь: живая сторона не должна попадать в причину."""
    cfg = _cfg(max_lot_base_sell=0.28, lots_base_sell=0.01,
               max_lot_base_buy=8.0, lots_base_buy=0.01)
    assert [s for s, _c, _l in zero_lot_sides(cfg)] == ["sell"]
    p = _zero_lot_problems(cfg)
    assert len(p) == 1 and "max_lot_base_sell" in p[0] and "max_lot_base_buy" not in p[0]


def test_doubling_the_base_revives_the_ladder():
    """Тот самый разрыв, из-за которого дефект и заметили: удвоение базы
    при неизменном капе поднимает объём стороны с нуля до 0.01."""
    dead = _cfg(max_lot_base_sell=0.28, lots_base_sell=0.01)
    alive = _cfg(max_lot_base_sell=0.28, lots_base_sell=0.02)
    assert zero_lot_sides(dead) and not zero_lot_sides(alive)
    assert normalize_lot(0.28 * 0.01) == 0.0
    assert normalize_lot(0.28 * 0.02) == 0.01


def test_boundary_is_half_a_step_not_a_whole_one():
    """Округление half-UP: 0.005 оживает, 0.0049 - нет. Порог именно здесь,
    и правило именно half-up, а не отбрасывание и не round-half-even."""
    assert normalize_lot(0.005) == 0.01
    assert normalize_lot(0.0049) == 0.0
    assert zero_lot_sides(_cfg(max_lot_base_buy=0.5, lots_base_buy=0.01)) == []
    assert zero_lot_sides(_cfg(max_lot_base_buy=0.49, lots_base_buy=0.01))


def test_missing_or_malformed_fields_do_not_invent_a_dead_side():
    """Чужой объект (SimpleNamespace из компат-шима, обрезанная карточка) не
    роняет проверку и не выдумывает вырожденность из отсутствия поля."""
    from types import SimpleNamespace
    assert zero_lot_sides(SimpleNamespace()) == []
    assert zero_lot_sides(SimpleNamespace(max_lot_base_buy=0.28)) == []
    assert zero_lot_sides(SimpleNamespace(max_lot_base_buy="нет",
                                          lots_base_buy=0.01)) == []
    # отрицательная база - забота другого пункта validate(), не этого
    assert zero_lot_sides(SimpleNamespace(max_lot_base_buy=0.28,
                                          lots_base_buy=-0.01)) == []


# --- РЕПЛИКА ОКРУГЛЕНИЯ ПРИШПИЛЕНА К ДВИЖКУ -------------------------------

def test_replica_agrees_with_the_engine_helper():
    """config.normalize_lot - КОПИЯ правила движка (метод на TickGridEngine,
    импортировать который валидатор не может себе позволить). Сверяется с
    оригиналом на сетке значений, включая ровные середины кванта, где
    расходятся любые два разных способа округлить."""
    from types import SimpleNamespace

    from python_bridge.engine.tick_core import TickGridEngine

    shim = SimpleNamespace(settings=SimpleNamespace(lot_exp=LOT_EXP))
    grid = [0.0, 0.0001, 0.0028, 0.0049, 0.005, 0.0051, 0.0056, 0.01, 0.014,
            0.015, 0.0149, 0.02, 0.08, 0.1, 0.125, 0.15, 0.28, 0.5, 1.0,
            1.005, 1.2345, 2.999, 8.0, 15.0, 100.0]
    grid += [i * 0.001 for i in range(1, 300)]
    for x in grid:
        engine = float(TickGridEngine._normalize_lot(shim, x))
        assert normalize_lot(x) == pytest.approx(engine, abs=1e-12), x
    # и вердикт вырожденности обязан совпасть с движковым округлением
    for cap, lots in ((0.28, 0.01), (0.28, 0.02), (0.5, 0.01), (0.49, 0.01),
                      (8.0, 0.01), (0.04, 0.1)):
        by_engine = float(TickGridEngine._normalize_lot(shim, cap * lots)) == 0.0
        by_replica = bool(zero_lot_sides(
            SimpleNamespace(max_lot_base_buy=cap, lots_base_buy=lots)))
        assert by_engine == by_replica, (cap, lots)


# --- ГДЕ ИМЕННО ОТКАЗЫВАЕТ КОНВЕЙЕР ---------------------------------------

def test_pretester_gate_rejects_at_validate():
    """Предполётный конвейер (pretester_gates) обязан назвать ворота, на
    которых конфиг умер, - иначе отказ не читается."""
    from python_bridge.pretester_gates import screen_config

    rep = screen_config(_cfg(max_lot_base_sell=0.28, lots_base_sell=0.01),
                        "EURUSD", check_deposit=False)
    assert rep.accepted is False and rep.rejected_by == "validate"
    assert any("T-180" in r for g in rep.results for r in g.reasons)
    ok = screen_config(_cfg(), "EURUSD", check_deposit=False)
    assert ok.accepted is True, ok.summary()


def test_worker_entry_point_raises_on_a_dead_side():
    """Тот же вердикт на пути, которым идёт КАЖДЫЙ драйвер: run_one_trial
    поднимает ValueError на непрошедшем validate() (supervisor_worker.py
    :253). Проверяется тем же способом, что и сам воркер, - без тиков."""
    cfg = _cfg(max_lot_base_buy=0.28, lots_base_buy=0.01)
    problems = cfg.validate()
    assert problems, "воркер поднимет ValueError только если validate() не пуст"
    assert any("T-180" in p for p in problems)


def test_wf_census_finds_the_phantom_side_by_arithmetic(tmp_path, capsys):
    """05.09: config.zero_lot_sides on a card DICT answers 'clean'; the fold
    census must use plain arithmetic and see 0.46 x 0.01 -> 0.00."""
    import importlib.util, json, os
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    spec = importlib.util.spec_from_file_location(
        "census_t", os.path.join(ROOT, "scripts", "t180_zero_lot_census.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    cat = tmp_path / "run_catalog" / "T58_XXX" / "fold0_IS"
    cat.mkdir(parents=True)
    (cat / "XXX_deadbeef.json").write_text(json.dumps({"config": {
        "lots_base_buy": 0.01, "lots_base_sell": 0.01,
        "max_lot_base_buy": 8.96, "max_lot_base_sell": 0.46}}), encoding="utf-8")
    (tmp_path / "run_catalog" / "T58_XXX" / "wf_state.json").write_text(json.dumps({
        "folds": {"fold0": {"is_top": [{"run_id": "deadbeef"}], "catalog": "run_catalog/T58_XXX/fold0_IS"}}}),
        encoding="utf-8")
    assert m.dead_sides_of({"lots_base_buy": 0.01, "lots_base_sell": 0.01,
                            "max_lot_base_buy": 8.96, "max_lot_base_sell": 0.46}) == ["sell"]
    assert m.dead_sides_of({"lots_base_buy": 0.01, "lots_base_sell": 0.01,
                            "max_lot_base_buy": 0, "max_lot_base_sell": 0.5}) == []
    assert m.wf_census(str(tmp_path), ["T58_XXX"]) == 0
    out = capsys.readouterr().out
    assert "fold0:sell" in out and "с фантомной стороной 1" in out
