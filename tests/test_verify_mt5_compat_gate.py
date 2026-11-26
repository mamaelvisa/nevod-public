# -*- coding: utf-8 -*-
"""T-104: сверка с MT5 отказывается на конфиге, которого советник НЕ УМЕЕТ.

ЭТОТ ФАЙЛ ОДНАЖДЫ ЗАКРЕПЛЯЛ НЕВЕРНОЕ, и это стоит помнить дороже самих
проверок. Его прежняя шапка объясняла, что сверка 73730c78 была
«сравнением двух разных стратегий», потому что у карточки включены ADX-гейт и
вольт-адаптивное масштабирование, а советник шёл на статическом
B_TakeProffit=58. ЭТО ОКАЗАЛОСЬ НЕВЕРНО: 17.08 лог агента показал строку
`[bridge_replay] loaded 861 schedule entries`, то есть советник шёл ПО
РАСПИСАНИЮ и получал ту же геометрию интервал в интервал. Сверка была честной,
а настоящей причиной расхождения было правило округления цены (T-091).

Ворота при этом были не лишними, а судили НЕ ТОТ ПУТЬ. Экспорт `.set`
статичен и теряет всё адаптивное; путь расписания перевозит семь полей на
сторону (`bridge_command.mqh`) и теряет только то, чего у советника нет как
ПОВЕДЕНИЯ - механизмы Т80. Классификация и её доказательство -
tests/test_replay_vs_set_compatibility.py; здесь проверяется ПОВЕДЕНИЕ ворот.
"""
import importlib.util
import os

import pytest

# T-087: стережёт гейт совместимости - тот, что экономит проход терминала.
pytestmark = pytest.mark.guard

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _script():
    spec = importlib.util.spec_from_file_location(
        "verify_catalog_run", os.path.join(ROOT, "scripts", "verify_catalog_run.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _cfg(**kw):
    from python_bridge.config import SupervisorConfig
    c = SupervisorConfig(symbol="XAUUSD", timeframe="H1")
    c.use_adx_gate = False
    c.use_probe = False
    c.vol_ratio_min = 1.0
    c.vol_ratio_max = 1.0
    for k, v in kw.items():
        setattr(c, k, v)
    return c


# Механизм, которого у советника НЕТ ВОВСЕ: закрытие корзины по глубине (Т80).
# Расписание его не передаст - оно возит значения полей, а не новые поведения.
_ABSENT = {"close_basket_at_level_base_buy": 8}


def test_a_behaviour_the_ea_lacks_stops_the_comparison(capsys):
    """Самое главное: отказ, а не «предупреждение и поехали»."""
    m = _script()
    with pytest.raises(SystemExit) as e:
        m.refuse_if_mt5_incompatible(_cfg(**_ABSENT))
    assert "СВЕРКА ОСТАНОВЛЕНА" in str(e.value)
    out = capsys.readouterr().out
    assert "НЕТ ТАКОГО ПОВЕДЕНИЯ" in out, "причины должны быть НАЗВАНЫ, а не просто отказ"


def test_reasons_are_printed_not_just_counted(capsys):
    """Отказ без причины бесполезен: человек у остановленной сверки должен
    видеть, ЧТО именно снимать."""
    m = _script()
    with pytest.raises(SystemExit):
        m.refuse_if_mt5_incompatible(_cfg(**_ABSENT))
    out = capsys.readouterr().out
    assert "глубине" in out and "close_basket_at_level_base_buy" in out


def test_ack_lets_it_through_and_records_the_reason(capsys):
    """Клапан с ОБЯЗАТЕЛЬНОЙ причиной - тот же идиом, что --skip-screen и
    --below-floor-ack. Причина обязана попасть в вывод, иначе обход молчит."""
    m = _script()
    reasons = m.refuse_if_mt5_incompatible(
        _cfg(**_ABSENT), ack="нужно именно такое сравнение")
    assert reasons, "причины всё равно возвращаются, даже когда пропускаем"
    out = capsys.readouterr().out
    assert "ПРОДОЛЖАЮ ПО ЯВНОМУ РЕШЕНИЮ" in out
    assert "нужно именно такое сравнение" in out


def test_python_only_does_not_refuse(capsys):
    """С --python-only сравнивать не с чем, останавливать нечего - но сказать
    надо, иначе человек решит, что прогон MT5-сравним."""
    m = _script()
    m.refuse_if_mt5_incompatible(_cfg(**_ABSENT), python_only=True)
    assert "ЗАМЕТКА" in capsys.readouterr().out


def test_an_adaptive_config_passes_but_is_named_out_loud(capsys):
    """СЕРДЦЕ T-104. Конфиг с ADX-гейтом и вольт-адаптивностью раньше
    останавливал сверку; теперь он её ПРОХОДИТ, потому что расписание возит
    и то, и другое. Но молчать об этом нельзя: в `.set` он всё ещё не
    экспортируется, и человек обязан это видеть."""
    m = _script()
    cfg = _cfg(use_adx_gate=True, vol_ratio_min=0.5, vol_ratio_max=3.0)
    assert m.refuse_if_mt5_incompatible(cfg) == []
    out = capsys.readouterr().out
    assert "ПЕРЕВОЗИТ" in out, "перевозимые причины обязаны быть названы"
    assert "ADX" in out


def test_a_compatible_config_passes_silently(capsys):
    """Отрицательный двойник: гейт, который останавливает ВСЁ, эквивалентен
    гейту, который не останавливает ничего - его обойдут флагом и забудут."""
    m = _script()
    assert m.refuse_if_mt5_incompatible(_cfg()) == []
    assert capsys.readouterr().out == ""
