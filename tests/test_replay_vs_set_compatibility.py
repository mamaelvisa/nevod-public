"""T-104: несовместимость с экспортом `.set` и несовместимость с РАСПИСАНИЕМ -
разные вещи, и ворота сверки обязаны судить вторую.

ЧЕМ ЭТО ОПЛАЧЕНО. 16.08.2026 честная сверка штормового окна была объявлена
«мис-специфицированной по построению» на основании
`setka_incompatibility_reasons()`. Тот судит СТАТИЧЕСКИЙ экспорт `.set`, а
сверка шла через расписание: precompute писал jsonl, советник загрузил 861
строку (`[bridge_replay] loaded 861 schedule entries` в логе агента) и
применял их. Сравнение было честным, разбор T-091 встал на сутки, а настоящая
причина расхождения нашлась только через сутки и оказалась правилом округления
цены.

ГРАНИЦА ДОКАЗУЕМА, А НЕ НА ГЛАЗ. Мост возит ровно семь полей на сторону
(`bridge_command.mqh`), и `policy.build_overrides()` возвращает ровно их.
Значит механизм, чей эффект проходит через неё, расписанием переносится
(ADX-гейт правит open_positions, пробный режим и вольт-адаптивное
масштабирование - grid_step/take_proffit/multi_lots_factor), а механизмы Т80
через неё не проходят вовсе - это поведение, которого у советника нет.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from python_bridge.config import SupervisorConfig  # noqa: E402
from python_bridge.search_space import (  # noqa: E402
    replay_carried_reasons, replay_incompatibility_reasons,
    setka_incompatibility_reasons)


def _cfg(**over) -> SupervisorConfig:
    c = SupervisorConfig(symbol="XAUUSD", timeframe="H1")
    c.use_adx_gate = False
    c.use_probe = False
    c.vol_ratio_min = 1.0
    c.vol_ratio_max = 1.0
    for k, v in over.items():
        setattr(c, k, v)
    return c


def test_a_pinned_static_config_is_compatible_both_ways():
    c = _cfg()
    assert setka_incompatibility_reasons(c) == []
    assert replay_incompatibility_reasons(c) == []
    assert replay_carried_reasons(c) == []


def test_the_three_adaptive_mechanisms_are_carried_by_the_schedule():
    """Каждый из них правит только поля моста, поэтому расписание их довозит:
    сверка честна, а экспорт `.set` - нет."""
    for field, value in (("use_adx_gate", True),
                         ("use_probe", True),
                         ("vol_ratio_max", 3.0)):
        c = _cfg(**{field: value})
        assert setka_incompatibility_reasons(c), f"{field}: экспорт обязан ругаться"
        assert replay_incompatibility_reasons(c) == [], (
            f"{field}: расписание это ПЕРЕВОЗИТ, сверку останавливать нельзя")
        assert replay_carried_reasons(c), f"{field}: причина обязана быть НАЗВАНА"


def test_the_t80_mechanisms_are_not_carried_by_anything():
    """У советника нет такого ПОВЕДЕНИЯ, и семь полей моста его не выразят."""
    for field in ("close_basket_at_level_base_buy",
                  "reopen_after_depth_close_hours_base_buy",
                  "reopen_after_depth_close_steps_base_sell"):
        c = _cfg(**{field: 8})
        assert setka_incompatibility_reasons(c), field
        assert replay_incompatibility_reasons(c), (
            f"{field}: расписание это НЕ передаст, сверку надо останавливать")


def test_both_kinds_at_once_are_reported_separately():
    c = _cfg(use_adx_gate=True, close_basket_at_level_base_buy=8)
    assert len(setka_incompatibility_reasons(c)) == 2
    assert len(replay_carried_reasons(c)) == 1
    assert len(replay_incompatibility_reasons(c)) == 1


def test_the_gate_lets_a_schedule_carried_config_through():
    """Сквозная проверка воротами сверки: конфиг, у которого несовместим
    только экспорт, обязан ПРОХОДИТЬ без ack - иначе повторяется 16.08."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "vcr", os.path.join(ROOT, "scripts", "verify_catalog_run.py"))
    vcr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(vcr)

    carried_only = _cfg(use_adx_gate=True, vol_ratio_min=0.5, vol_ratio_max=3.0)
    assert vcr.refuse_if_mt5_incompatible(carried_only) == []

    genuinely_absent = _cfg(close_basket_at_level_base_buy=8)
    try:
        vcr.refuse_if_mt5_incompatible(genuinely_absent)
    except SystemExit:
        pass
    else:
        raise AssertionError("ворота обязаны останавливать поведение, "
                             "которого у советника нет вовсе")
