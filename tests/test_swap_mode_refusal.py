"""T-023: своп считается ТОЛЬКО по пунктам, и на чужом режиме спека отказывает.

ЧТО БЫЛО. `swap_mode` читался из спецификации символа, клался в карточку, ехал
дальше - и не участвовал НИ В ОДНОМ расчёте: `costs.swap_usd` безусловно
считает по формуле пунктов. Для FX это верно (режим 1), поэтому дефект был
невидим: перепись 16.08 нашла 59 спек в кэше, у ВСЕХ режим 1. У CFD на индексы,
нефть и акции режим обычно процентный, и подстановка процента в формулу пунктов
даёт правдоподобное, но бессмысленное число - молча, в графе издержек, куда
никто не смотрит.

Тот же почерк, что `stops_level=0` у EURUSD, прятавший отказы брокера до
GBPJPY: эталонный символ дефекта не видит, и потому дефект живёт годами.

ПОЧЕМУ ОТКАЗ, А НЕ ПОДДЕРЖКА. Процентную ветку нельзя написать «по формуле из
документации» и считать сделанной - её надо сверить с реальным проходом MT5 по
процентному символу, а такого символа в проекте пока нет. До тех пор честный
ответ - отказ: он превращает недостоверный прогон в громкий, а не в тихий.
"""
import dataclasses
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge import symbol_spec as ss  # noqa: E402


def _spec(**over):
    base = ss.FALLBACK_EURUSD if hasattr(ss, "FALLBACK_EURUSD") else None
    if base is None:                       # имя менялось - берём любую спеку
        base = ss.load("EURUSD")
    return dataclasses.replace(base, **over)


def test_points_mode_is_the_one_the_engine_computes():
    s = _spec(swap_mode=1, swap_long=-10.0, swap_short=2.85)
    cfg = s.swap_settings()
    assert cfg.long_points_per_day == -10.0
    assert cfg.short_points_per_day == 2.85


@pytest.mark.parametrize("mode", [2, 3, 4, 5, 6, 7, 8])
def test_every_currency_or_interest_mode_refuses(mode):
    """Режимы 2-8 - это валюта и проценты годовых. Формула пунктов даст по ним
    число, которое выглядит нормально и означает пустоту."""
    with pytest.raises(ss.UnsupportedSwapMode):
        _spec(swap_mode=mode).swap_settings()


def test_disabled_mode_refuses_too():
    """«Свопов нет» и «свопы по пунктам» - разные миры. Спека с режимом 0 и
    ненулевыми ставками внутренне противоречива, и молча вернуть по ней нули
    значило бы принять непроверенное утверждение о брокере."""
    with pytest.raises(ss.UnsupportedSwapMode):
        _spec(swap_mode=0, swap_long=-10.0).swap_settings()


def test_a_missing_field_refuses_rather_than_defaults():
    """Отсутствие поля - не повод предположить пункты: это ровно тот безобидный
    дефолт, из-за которого в проекте уже пряталась цена стратегии."""
    s = _spec()
    object.__setattr__(s, "swap_mode", None)
    with pytest.raises(ss.UnsupportedSwapMode):
        s.swap_settings()


def test_the_refusal_names_the_symbol_the_mode_and_where_to_read():
    """Отказ без адреса бесполезен: человек у остановленного прогона должен
    видеть, ЧТО именно не поддержано и куда идти."""
    with pytest.raises(ss.UnsupportedSwapMode) as e:
        _spec(swap_mode=5).swap_settings()
    text = str(e.value)
    assert "swap_mode=5" in text
    assert "INTEREST_CURRENT" in text
    assert "T-023" in text and "8.5" in text


def test_the_whole_cache_still_passes():
    """Отрицательный двойник: отказ, срабатывающий на живых символах, был бы
    хуже дефекта - он остановил бы работу. Все спеки кэша обязаны проходить."""
    import glob
    checked = 0
    for path in glob.glob(os.path.join(ROOT, "tick_cache", "*", "spec.json")):
        symbol = os.path.basename(os.path.dirname(path))
        try:
            spec = ss.load(symbol)
        except Exception:                                        # noqa: BLE001
            continue
        spec.swap_settings()          # обязано не бросать
        checked += 1
    assert checked > 0, "ни одной спеки не проверено - тест ничего не стережёт"
