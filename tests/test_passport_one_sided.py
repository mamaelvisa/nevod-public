# -*- coding: utf-8 -*-
"""T-337: ОДНОСТОРОННИЙ КЛАСС ПАСПОРТА - что он впускает и что обязан не впустить.

ЗАЧЕМ ЭТИ ТЕСТЫ. 17.09 измерено: единственный рычаг, переживший честный суд на двух
книгах издержек, - выключение слабой стороны, - не проходит допуск ВООБЩЕ. Шестнадцать
карточек из шестнадцати получили отказ, и все по одному критерию both_legs: "каждая
сторона торгует в каждом календарном году". У выключенной стороны он невыполним ПО
ПОСТРОЕНИЮ, а не по качеству конфига. Ворота при этом не бракованные: они заведены
ловить сторону, умершую САМА, - признак вырождения, - и отличить её от выключенной
намеренно в карточке нечем.

РЕШЕНИЕ ОПЕРАТОРА 18.09: односторонние конфиги допускаем. Ключ к тому, чтобы это не
превратилось в дыру: односторонность объявляется КОНФИГОМ (мастер-выключатели
trade_buy/trade_sell, которые советник читает в OnInit), а не выводится из отсутствия
сделок. Тогда "выключили" и "умерла сама" различимы надёжно.

ЧТО СТЕРЕГУТ ТЕСТЫ - ровно четыре двери, которые обязаны остаться закрытыми:
  * сторона умерла САМА (оба выключателя включены) - отказ;
  * конфига в карточке НЕТ, сказать нельзя - отказ;
  * выключенная сторона ПРОТЕКЛА хоть одним циклом - отказ (эта утечка была настоящей,
    её закрыли 17.09 одной строкой в base_engine_settings, и здесь она стережётся навсегда);
  * висящая корзина - отказ и у одностороннего тоже: no_dead_side НЕ ослаблен, потому
    что замер 18.09 показал, что именно он ловит главный механизм убытка.

Прибор, а не арифметика движка: @pytest.mark.guard, гоняется на каждом коммите.
"""
import copy
import dataclasses
import importlib.util
import os
import sys

import pytest

pytestmark = pytest.mark.guard

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, *rel.split("/")))
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


@pytest.fixture()
def cj():
    return _load("cj_t337", "scripts/champion_judge.py")


W0, W1 = "2022-06-01", "2026-07-01"


def _cycles(live: int, y0: int = 2022, y1: int = 2026, life_hours: float = 96.0):
    """Сделки ТОЛЬКО живой стороны, в каждом календарном году окна."""
    out = []
    for year in range(y0, y1 + 1):
        for month in (3, 9):
            out.append({"direction": live, "levels": 4,
                        "open_time": "%d-%02d-03T00:00:00" % (year, month),
                        "close_time": "%d-%02d-07T00:00:00" % (year, month),
                        "lifetime_hours": life_hours, "profit": 10.0, "closed": True})
    return out


def _card(live: int, declare: bool = True, cycles=None):
    """Карточка с ОДНОСТОРОННИМИ сделками. declare - объявлен ли выключатель в конфиге."""
    from python_bridge.config import SupervisorConfig
    cfg = dataclasses.asdict(SupervisorConfig(symbol="EURGBP"))
    cfg.pop("symbol", None)
    if declare:
        cfg["trade_buy"] = (live == 1)
        cfg["trade_sell"] = (live == -1)
    card = {"window": [W0, W1], "config": cfg,
            "test_runs": [{"deposit": 90000.0,
                           "worker_flags": ["--reference-deposit", "90000",
                                            "--enable-swap", "--enable-commission"],
                           "metrics": {"net_profit_liquidation": 500.0},
                           "cycles": cycles if cycles is not None else _cycles(live)}]}
    return card


def _tape(cj_mod, monkeypatch):
    """Лента подменяется: монстр внутри окна, чтобы has_monster не мешал разбору."""
    monkeypatch.setattr(cj_mod, "max_excursion",
                        lambda symbol, span_days, w0=None, w1=None: ("2024-01-15", 500.0))


# --- что ВПУСКАЕТСЯ ------------------------------------------------------------

@pytest.mark.parametrize("live", (1, -1))
def test_one_sided_declared_gets_passport(cj, monkeypatch, live):
    """Объявленный односторонний проходит - и это ровно то, чего не было до 18.09."""
    _tape(cj, monkeypatch)
    r = cj.judge_card(_card(live), "EURGBP", "lab-4y", card_ref="t")
    assert r["passed"], r["hard_fail"]
    assert "односторонний" in r["side_class"], r["side_class"]
    assert "both_legs" not in r["hard_criteria"]
    assert "live_side_trades" in r["hard_criteria"]
    assert "side_off_clean" in r["hard_criteria"]


def test_two_sided_gate_is_untouched(cj):
    """lab-4y для двусторонних не сдвинут ни на бит: список жёстких критериев тот же."""
    assert cj.POLICY["lab-4y"]["HARD"] == (
        "window_days", "has_monster", "both_legs", "no_dead_side",
        "finite_deposit", "validator_clean")


# --- четыре двери, которые обязаны остаться закрытыми ---------------------------

def test_side_that_died_by_itself_is_still_refused(cj, monkeypatch):
    """ТА ЖЕ карточка, но выключатели НЕ сняты со стороны: сторона молчит сама - отказ."""
    _tape(cj, monkeypatch)
    card = _card(1)
    card["config"]["trade_buy"] = True
    card["config"]["trade_sell"] = True          # обе объявлены живыми, а продаж нет
    r = cj.judge_card(card, "EURGBP", "lab-4y", card_ref="t")
    assert not r["passed"]
    assert "both_legs" in r["hard_fail"], r["hard_fail"]
    assert r["side_class"] == "двусторонний"


def test_card_without_config_is_still_refused(cj, monkeypatch):
    """Без конфига сказать нельзя, и молчаливый допуск запрещён."""
    _tape(cj, monkeypatch)
    card = _card(1)
    card.pop("config", None)
    r = cj.judge_card(card, "EURGBP", "lab-4y", card_ref="t")
    assert not r["passed"]
    assert "both_legs" in r["hard_fail"], r["hard_fail"]


def test_leaked_off_side_is_refused(cj, monkeypatch):
    """ВЫКЛЮЧЕННАЯ СТОРОНА ПРОТЕКЛА. Это была настоящая утечка: один первый ордер ленты
    в каждой из 28 карточек, закрыта 17.09. Здесь она стережётся навсегда."""
    _tape(cj, monkeypatch)
    cyc = _cycles(1)
    ghost = dict(cyc[0])
    ghost["direction"] = -1                      # один цикл у погашенной стороны
    r = cj.judge_card(_card(1, cycles=cyc + [ghost]), "EURGBP", "lab-4y", card_ref="t")
    assert not r["passed"]
    assert "side_off_clean" in r["hard_fail"], r["hard_fail"]


def test_hanging_basket_is_refused_for_one_sided_too(cj, monkeypatch):
    """no_dead_side НЕ ослаблен: замер 18.09 показал, что корзины дольше 180 дней
    забрали 896 тысяч на пяти ногах, и поблажки тут быть не может."""
    _tape(cj, monkeypatch)
    cyc = _cycles(1, life_hours=200 * 24.0)      # корзина живёт 200 дней
    r = cj.judge_card(_card(1, cycles=cyc), "EURGBP", "lab-4y", card_ref="t")
    assert not r["passed"]
    assert "no_dead_side" in r["hard_fail"], r["hard_fail"]


def test_live_side_must_trade_every_year(cj, monkeypatch):
    """Живая сторона проверяется так же строго, как обе у двустороннего."""
    _tape(cj, monkeypatch)
    cyc = [c for c in _cycles(1) if not c["open_time"].startswith("2024")]
    r = cj.judge_card(_card(1, cycles=cyc), "EURGBP", "lab-4y", card_ref="t")
    assert not r["passed"]
    assert "live_side_trades" in r["hard_fail"], r["hard_fail"]


def test_both_switches_off_is_not_one_sided(cj, monkeypatch):
    """Обе стороны выключены - это не односторонний конфиг, а конфиг, который не торгует."""
    _tape(cj, monkeypatch)
    card = _card(1)
    card["config"]["trade_buy"] = False
    card["config"]["trade_sell"] = False
    r = cj.judge_card(card, "EURGBP", "lab-4y", card_ref="t")
    assert r["side_class"] == "двусторонний"
    assert not r["passed"]
