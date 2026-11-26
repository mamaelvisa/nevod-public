# -*- coding: utf-8 -*-
"""T-167: платящая семья выходов реально ПЕРЕБИРАЕТСЯ, а не стоит в умолчании.

СТОРОЖ ПРОТИВ ЛОЖНОГО УСПЕХА. Добавить поле в TUNABLE_FIELDS - одна строка, и
она выглядит одинаково успешной, дошло поле до `trial.suggest_*` или нет:
кампания отработает, карточки лягут, чемпион найдётся, и НИЧТО в журнале не
скажет, что новая ось всю дорогу простояла в нуле. Проект уже платил за этот
класс полным пилотом (Т76: 16 прогонов, каждая рука молча равна базе).

Число, которое могло появиться ТОЛЬКО если изменённый путь сработал, здесь
одно и то же на обоих уровнях: сколько РАЗНЫХ значений приняла ось.

  * ниже - по `trial.params` настоящего optuna-исследования: имя поля обязано
    быть КЛЮЧОМ params (значит, `suggest_*` для него звался), и значений
    обязано быть больше одного;
  * выше - по карточкам кампании, тем же прибором
    `scripts/t167_axis_rotation_check.py`, который и считает мини-кампанию.

И вторая половина, без которой первая была бы вредной: расширение ПОИСКА не
смеет расширить ЭКСПОРТ. Конфиг с ненулевым nevod-only выходом обязан
по-прежнему получать отказ .set-экспорта, метку несовместимости и зануление в
статическом режиме. «Не возить в .set» и «не искать» - разные правила, и
доказательства требуют оба.
"""
import os
import sys

import optuna
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from python_bridge.config import (  # noqa: E402
    PER_SIDE_EA_INPUTS,
    TUNABLE_FIELDS,
    SupervisorConfig,
)
from python_bridge.search_space import (  # noqa: E402
    NEVOD_ONLY_CATEGORY,
    ea_name_for,
    param_catalog,
    setka_category,
    setka_incompatibility_reasons,
    suggest_config,
)
from scripts.t167_axis_rotation_check import (  # noqa: E402
    T167_AXES,
    axis_rotation,
    failures,
)

optuna.logging.set_verbosity(optuna.logging.WARNING)

#: The four nevod-only exit axes T-167 made searchable.
NEW_AXES = T167_AXES

#: The noloss pair - already IN TUNABLE_FIELDS before T-167, but with an
#: author band that cut off two of the three knees T-131 measured (8/11/14
#: against a band of (0, 10)) and a fix-pips band starting below the legal
#: floor. "Present in the tuple" and "searchable" were not the same thing.
NOLOSS_AXES = ("take_proffit_level3_base_buy",
               "take_proffit_level3_fix_pips_base_buy")

_TRIALS = 80


def _sample(fields, n=_TRIALS, symbol="EURUSD", seed=7):
    """n real optuna trials over `fields`; returns (params_per_trial, cfgs)."""
    study = optuna.create_study(sampler=optuna.samplers.TPESampler(seed=seed))
    seen, cfgs = [], []

    def objective(trial):
        cfg = suggest_config(trial, symbol, "H1", use_probe=False,
                             active_fields=tuple(fields))
        seen.append(dict(trial.params))
        cfgs.append(cfg)
        return 0.0

    study.optimize(objective, n_trials=n)
    return seen, cfgs


def test_new_exit_axes_are_in_the_search_space_at_all():
    """Самое дешёвое утверждение и самое обидное, если его нет."""
    for axis in NEW_AXES:
        assert axis in TUNABLE_FIELDS, axis


def test_every_new_axis_takes_more_than_one_value():
    """ЯДРО СТОРОЖА. Ось обязана быть ключом trial.params (иначе suggest_*
    для неё не звался вовсе) и принять больше одного значения."""
    params, _ = _sample(NEW_AXES)
    for axis in NEW_AXES:
        got = [p[axis] for p in params if axis in p]
        assert len(got) == _TRIALS, (
            f"{axis}: попал в trial.params лишь {len(got)} раз из {_TRIALS} - "
            f"suggest_* для оси не звался, ось не искалась")
        assert len(set(got)) > 1, (
            f"{axis}: одно значение {set(got)} на {_TRIALS} испытаний - "
            f"молчаливое умолчание, ровно тот провал, ради которого этот тест")


def test_new_axes_rotate_widely_enough_to_be_a_search():
    """Больше одного - порог существования; кампании нужен разброс. 10 - тот
    же порог, что стоит в accept задачи и в --min-distinct прибора."""
    params, _ = _sample(NEW_AXES)
    for axis in NEW_AXES:
        assert len(set(p[axis] for p in params)) >= 10, axis


def test_money_axis_can_be_switched_off_and_reaches_the_measured_optimum():
    """Полоса ОБЯЗАНА содержать 0: на золоте рычаг измеренно вреден (T-162,
    доход/пол 0.0136 -> 0.0067), и поиск, который не умеет его выключить,
    навязал бы его там, где он платит отрицательно. И обязана содержать 2 -
    измеренный оптимум FX (T-150, доход/пол 0.0664)."""
    params, _ = _sample(("close_basket_at_floating_money_base_buy",), n=300)
    vals = set(round(p["close_basket_at_floating_money_base_buy"], 6) for p in params)
    assert 0.0 in vals, "ноль (рычаг выключён) недостижим - полоса лжёт"
    assert 2.0 in vals, "измеренный оптимум 2 доллара недостижим"
    assert max(vals) <= 10.0 and min(vals) >= 0.0, sorted(vals)[:3]


def test_ladder_cutoff_never_exceeds_the_side_ceiling():
    """Колено выше потолка корзиной не достигается никогда - такая ось
    выглядела бы в журнале занятой, ничего не делая. Это ровно тот немой
    отказ, который задача обязана исключить."""
    _, cfgs = _sample(("close_basket_at_level_base_buy", "close_basket_at_level_base_sell",
                       "max_open_orders_base_buy", "max_open_orders_base_sell"))
    for cfg in cfgs:
        for side in ("buy", "sell"):
            k = getattr(cfg, f"close_basket_at_level_base_{side}")
            cap = getattr(cfg, f"max_open_orders_base_{side}")
            assert 0 <= k <= cap, (side, k, cap)
    # ...и измеренное k=13 всё-таки достижимо, а не срезано осторожностью
    ks = {getattr(c, "close_basket_at_level_base_buy") for c in cfgs}
    assert max(ks) >= 13, sorted(ks)


def test_noloss_knees_measured_by_t131_are_reachable_now():
    """T-131 мерил колена 8 / 11 / 14 при потолке 15; авторская полоса
    (0, 10) отрезала два из трёх. После T-167 достижимы все три."""
    _, cfgs = _sample(("take_proffit_level3_base_buy",), n=200)
    ks = {c.take_proffit_level3_base_buy for c in cfgs}
    for knee in (8, 11, 14):
        assert knee in ks, (knee, sorted(ks))
    assert 0 in ks, "выключенный ярус недостижим"


def test_noloss_fix_pips_never_drawn_below_the_legal_floor():
    """Полоса (0, 10) начиналась ниже пола OnInit (>= 3): нижняя треть
    гарантированно отбраковывалась валидатором, то есть треть бюджета
    испытаний уходила в мусор."""
    _, cfgs = _sample(NOLOSS_AXES, n=120)
    for cfg in cfgs:
        assert cfg.take_proffit_level3_fix_pips_base_buy >= cfg.take_profit_control_noloss_fixpips


def test_sampled_exit_configs_validate_clean():
    """Ось, чьи значения массово бракуются, тоже не искалась - бюджет
    испытаний уходит на отбраковку. Требуем чистоты на ВСЕХ, а не долей:
    связанные блоки на то и связанные."""
    # max_open_orders НЕ включён сюда намеренно: его полоса
    # AUTHOR_RANGES["MaxOpenOrders"] = (5, 160) шире собственного потолка
    # валидатора (100), так что он бракует конфиги сам по себе - дефект,
    # существовавший до T-167 и к семье выходов отношения не имеющий.
    # Смешать его сюда значило бы утопить сигнал этого теста в чужом шуме.
    fields = NEW_AXES + NOLOSS_AXES + (
        "take_proffit_level1_base_buy", "take_proffit_level1_corr_base_buy")
    _, cfgs = _sample(fields, n=120)
    bad = [(i, c.validate()) for i, c in enumerate(cfgs) if c.validate()]
    assert not bad, bad[:3]


# --- вторая половина: поиск расширился, ЭКСПОРТ - нет -----------------------

@pytest.mark.parametrize("field,value", [
    ("close_basket_at_floating_money_base_buy", 2.0),
    ("close_basket_at_floating_money_base_sell", 2.0),
    ("close_basket_at_level_base_buy", 13),
    ("close_basket_at_level_base_sell", 13),
])
def test_searchable_does_not_mean_exportable(field, value):
    """Конфиг, который кампания теперь МОЖЕТ выбрать, обязан по-прежнему
    признаваться несовместимым с реальным советником."""
    cfg = SupervisorConfig(symbol="EURUSD", timeframe="H1",
                           use_adx_gate=False, vol_ratio_min=1.0, vol_ratio_max=1.0)
    assert setka_incompatibility_reasons(cfg) == [], (
        "контроль: без nevod-only полей этот конфиг совместим")
    setattr(cfg, field, value)
    reasons = setka_incompatibility_reasons(cfg)
    assert reasons, f"{field}={value} прошло как совместимое с Setka"
    assert any(field in r for r in reasons), reasons


def test_new_axes_have_no_ea_input_name_and_stay_in_the_nevod_only_category():
    """Честность видна и в подборщике параметров: у оси нет строки .set."""
    for axis in NEW_AXES:
        assert ea_name_for(axis) is None, axis
        assert setka_category(axis, ea_name_for(axis)) == NEVOD_ONLY_CATEGORY
        base = axis[:-4] if axis.endswith("_buy") else axis[:-5]
        assert base not in PER_SIDE_EA_INPUTS, base
    rows = {r["field"]: r for r in param_catalog("EURUSD")}
    for axis in NEW_AXES:
        assert rows[axis]["setka_name"] is None, rows[axis]
        assert rows[axis]["lo"] is not None and rows[axis]["hi"] is not None, (
            f"{axis}: подборщик обязан знать полосу, иначе оператор её не выберет")


def test_static_mode_still_zeroes_the_new_axes():
    """Статический режим ЗАЯВЛЯЕТ тождество реальному боту. Он обязан
    занулять оси, что бы ни выбрала кампания."""
    cfg = SupervisorConfig(symbol="EURUSD", timeframe="H1",
                           close_basket_at_floating_money_base_buy=2.0,
                           close_basket_at_level_base_buy=13)
    st = cfg.static_engine_settings("buy", final_stop_trading=None)
    assert st.close_basket_at_floating_money == 0.0
    assert st.close_basket_at_level == 0


# --- прибор, которым судится мини-кампания ---------------------------------

def test_rotation_checker_agrees_with_the_trial_level_evidence():
    """Один и тот же вердикт двумя путями: по trial.params и по карточкам.
    Прибор здесь скармливается СИНТЕТИЧЕСКИМИ карточками той же формы, что
    пишет catalog/store.py, - иначе он проверялся бы только на самом себе."""
    _, cfgs = _sample(NEW_AXES)
    cards = [{"config": {a: getattr(c, a) for a in NEW_AXES},
              "test_runs": [{"trades": 100}]} for c in cfgs]
    rot = axis_rotation(cards, NEW_AXES)
    assert failures(rot, min_distinct=10) == []
    for axis in NEW_AXES:
        assert rot[axis]["distinct"] >= 10, rot[axis]

    # и прибор обязан УМЕТЬ упасть: замораживаем одну ось в тех же карточках
    for card in cards:
        card["config"]["close_basket_at_level_base_buy"] = 0
    frozen = failures(axis_rotation(cards, NEW_AXES), min_distinct=10)
    assert len(frozen) == 1 and "close_basket_at_level_base_buy" in frozen[0], frozen
