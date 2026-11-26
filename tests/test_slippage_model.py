# -*- coding: utf-8 -*-
"""T-155: сторож прибора scripts/slippage_model.py.

ЧТО ИМЕННО СТЕРЕЖЁТ. Три свойства, у каждого из которых цена ошибки - тихо
неверная цифра издержек, а не падение:

1. ЗНАК. Слиппедж считается так, что ПРОТИВ НАС - ПОЛОЖИТЕЛЬНЫЙ. Перепутанный
   знак на продаже (или на закрытии, где сторона сделки ОБРАТНА стороне
   позиции) даёт зеркальную картину, которая читается совершенно нормально:
   доля «против нас» просто меняется на дополнение до единицы. Поэтому в
   синтетике есть и неблагоприятные, и благоприятные филлы, и оба закрытия -
   и покупки, и продажи.
2. МАСШТАБ. Пипс у EURUSD и у XAUUSD отличается в 100 раз. Один общий
   делитель испортил бы только один символ, а таблица осталась бы правдоподобной.
3. ОТКАЗ на неизвестном пипсе. Прибор обязан ОСТАНОВИТЬСЯ, а не подставить
   константу: 0.0001 на символе с иным масштабом - это выдуманное число,
   выданное за измеренное.

Разбор закрытия по тикету проверяется отдельно: сторона позиции берётся из
`order` её собственного открытия, и закрытие без известного открытия обязано
попасть «вне суда», а не быть угаданным.
"""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import slippage_model as sm  # noqa: E402

# T-087: стережёт ПРИБОР, значит гоняется на каждом коммите.
pytestmark = pytest.mark.guard


PIPS = {"EURUSD": 0.0001, "XAUUSD": 0.01}


def _row(cid, op, symbol, intent, fill, ts, is_buy=None, ticket=None,
         order=None, lot=0.01):
    return {"cid": cid, "op": op, "symbol": symbol, "intent_price": intent,
            "fill_price": fill, "intent_ts": ts, "result_ts": ts + 0.3,
            "is_buy": is_buy, "ticket": ticket, "order": order, "lot": lot,
            "magic": 771001, "deal": None}


#: 08:00 UTC and 20:00 UTC on 2026-08-03 - two different hour buckets.
T_MORNING = 1785744000.0        # 2026-08-03 08:00 UTC
T_EVENING = 1785787200.0        # 2026-08-03 20:00 UTC


def _fixture_rows():
    """Two symbols, both signs, both sides, one unresolvable close."""
    return [
        # --- EURUSD, pip 0.0001 -----------------------------------------
        # buy filled 0.5 pips higher -> +0.5 AGAINST us
        _row("e1", "market_open", "EURUSD", 1.10000, 1.10005, T_MORNING,
             is_buy=True, order=101),
        # sell filled 0.3 pips higher -> -0.3, in OUR favour
        _row("e2", "market_open", "EURUSD", 1.10000, 1.10003, T_MORNING,
             is_buy=False, order=102),
        # exact fill -> 0.0
        _row("e3", "market_open", "EURUSD", 1.10000, 1.10000, T_EVENING,
             is_buy=True, order=103),
        # close of the BUY 101: the deal is a SELL, filled lower -> +0.2
        _row("e4", "close_position", "EURUSD", 1.10000, 1.09998, T_EVENING,
             ticket=101),
        # close of the SELL 102: the deal is a BUY, filled higher -> +0.4
        _row("e5", "close_position", "EURUSD", 1.10000, 1.10004, T_EVENING,
             ticket=102),
        # close of a position opened before the window -> cannot be signed
        _row("e6", "close_position", "EURUSD", 1.10000, 1.10004, T_EVENING,
             ticket=999999),
        # --- XAUUSD, pip 0.01: same price delta, 100x smaller in pips ----
        # buy filled 0.05 higher = +5.0 pips against us
        _row("x1", "market_open", "XAUUSD", 3000.00, 3000.05, T_MORNING,
             is_buy=True, order=201),
        # sell filled 0.02 lower = +2.0 pips against us
        _row("x2", "market_open", "XAUUSD", 3000.00, 2999.98, T_EVENING,
             is_buy=False, order=202),
    ]


def _write(tmp_path, rows, pips=PIPS):
    fills = tmp_path / "fills.jsonl"
    with open(fills, "w", encoding="utf-8", newline="\n") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    pipfile = tmp_path / "pip_sizes.json"
    with open(pipfile, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(pips, fh)
    specs = tmp_path / "specs"
    os.makedirs(specs, exist_ok=True)
    return str(fills), str(pipfile), str(specs)


def _judge(tmp_path, rows=None, pips=PIPS):
    fills, pipfile, specs = _write(tmp_path, rows or _fixture_rows(), pips)
    res = sm.PipResolver(pipfile, specs)
    got, _bad = sm.read_fills(fills)
    return sm.judge(sm.dedup_by_cid(got), res), res


def test_sign_and_scale(tmp_path):
    """Знак и масштаб на обоих символах и обеих сторонах."""
    (judged, skipped), _res = _judge(tmp_path)
    vals = {it[0]["cid"]: it[3] for it in judged}
    want = {"e1": 0.5, "e2": -0.3, "e3": 0.0, "e4": 0.2, "e5": 0.4,
            "x1": 5.0, "x2": 2.0}
    assert vals == pytest.approx(want, abs=1e-9), vals
    # закрытие без известного открытия НЕ угадано, а посчитано отдельно
    assert "e6" not in vals
    assert sum(skipped.values()) == 1, skipped
    assert any("сторона позиции неизвестна" in k for k in skipped), skipped
    # знак нельзя проверить одной строкой: обе половины конвенции
    assert vals["e1"] > 0 and vals["e2"] < 0, "знак на открытии перепутан"
    assert vals["e4"] > 0 and vals["e5"] > 0, "знак на закрытии перепутан"
    # масштаб: та же дельта цены в 0.05 у золота - это 5 пипсов, не 500
    assert vals["x1"] == pytest.approx(5.0)


def test_deal_side_of_a_close_is_inverted(tmp_path):
    """Закрытие покупки - это продажа; иначе знак закрытий зеркалится."""
    (judged, _skipped), _res = _judge(tmp_path)
    by_cid = {it[0]["cid"]: it for it in judged}
    assert by_cid["e4"][2] is False, "закрытие BUY обязано быть сделкой SELL"
    assert by_cid["e5"][2] is True, "закрытие SELL обязано быть сделкой BUY"


def test_model_per_symbol_and_side(tmp_path):
    """Таблица по символу и стороне: n, медиана, p90, среднее, доля против нас."""
    (judged, _skipped), res = _judge(tmp_path)
    model = sm.build_model(judged, res, spreads=None, min_n=200)
    eur = model["symbols"]["EURUSD"]
    assert eur["all"]["n"] == 5
    assert eur["buy"]["n"] == 3        # e1, e3 и e5 (закрытие продажи)
    assert eur["sell"]["n"] == 2       # e2 и e4 (закрытие покупки)
    # 0.5, -0.3, 0.0, 0.2, 0.4 -> медиана 0.2, против нас 3 из 5, нулевых 1/5
    assert eur["all"]["median_pips"] == pytest.approx(0.2)
    assert eur["all"]["adverse_share"] == pytest.approx(0.6)
    assert eur["all"]["zero_share"] == pytest.approx(0.2)
    assert eur["all"]["mean_pips"] == pytest.approx(0.16)
    gold = model["symbols"]["XAUUSD"]
    assert gold["all"]["n"] == 2 and gold["all"]["adverse_share"] == 1.0
    assert gold["all"]["median_pips"] == pytest.approx(3.5)
    # размер пипса напечатан с источником, а не молча
    assert model["pip_sizes"]["XAUUSD"]["pip"] == pytest.approx(0.01)
    assert model["pip_sizes"]["EURUSD"]["pip_source"]


def test_hour_buckets_and_exec_class(tmp_path):
    """Разрез по часу суток и по «рыночная против отложенной»."""
    (judged, _skipped), res = _judge(tmp_path)
    model = sm.build_model(judged, res, spreads=None, min_n=200)
    hours = model["by_hour_bucket"]["EURUSD"]
    assert set(hours) == {"06-11 UTC (Европа)", "18-23 UTC (США, вечер)"}
    assert hours["06-11 UTC (Европа)"]["n"] == 2      # e1, e2
    assert hours["18-23 UTC (США, вечер)"]["n"] == 3  # e3, e4, e5
    # рыночные исполнения - все, отложенных в этой синтетике нет
    assert set(model["by_exec"]["EURUSD"]) == {"рыночная"}
    assert model["by_exec"]["EURUSD"]["рыночная"]["n"] == 5
    assert sm.exec_class("place_stop") == "отложенная"
    assert sm.exec_class("place_limit") == "отложенная"
    assert sm.exec_class("market_open") == "рыночная"
    assert sm.exec_class("close_position") == "рыночная"


def test_pending_orders_are_split_out(tmp_path):
    """Отложенная операция попадает в свою группу, а не в рыночную."""
    rows = _fixture_rows() + [
        _row("p1", "place_stop", "EURUSD", 1.10000, 1.10007, T_MORNING,
             is_buy=True, order=301),
    ]
    (judged, _skipped), res = _judge(tmp_path, rows)
    model = sm.build_model(judged, res, spreads=None, min_n=200)
    ex = model["by_exec"]["EURUSD"]
    assert ex["отложенная"]["n"] == 1
    assert ex["отложенная"]["median_pips"] == pytest.approx(0.7)
    assert ex["рыночная"]["n"] == 5


def test_unknown_pip_size_is_refused(tmp_path):
    """Неизвестный пипс = громкий отказ, а не подставленная константа."""
    rows = [_row("z1", "market_open", "ZZZQQQ", 100.0, 100.5, T_MORNING,
                 is_buy=True, order=1)]
    fills, pipfile, specs = _write(tmp_path, rows, pips={"EURUSD": 0.0001})
    res = sm.PipResolver(pipfile, specs, allow_builtin=False)
    got, _bad = sm.read_fills(fills)
    with pytest.raises(sm.PipSizeUnknown) as exc:
        sm.judge(got, res)
    assert exc.value.args[0] == "ZZZQQQ"


def test_cli_refuses_unknown_pip_size_with_exit_code(tmp_path, capsys):
    """Отказ виден снаружи: код 3 и названный символ в тексте."""
    rows = [_row("z1", "market_open", "ZZZQQQ", 100.0, 100.5, T_MORNING,
                 is_buy=True, order=1)]
    fills, pipfile, specs = _write(tmp_path, rows, pips={})
    rc = sm.main(["--fills", fills, "--pip-sizes", pipfile,
                  "--spec-dir", specs, "--spreads", str(tmp_path / "nope.json"),
                  "--out-txt", "", "--out-json", "", "--no-builtin-pips"])
    assert rc == 3
    text = capsys.readouterr().out
    assert "НЕИЗВЕСТЕН РАЗМЕР ПИПСА" in text and "ZZZQQQ" in text


def test_cli_writes_both_reports_and_refuses_on_undersample(tmp_path):
    """Оба отчёта записаны; при n < min-n вердикт - отказ и код 2."""
    fills, pipfile, specs = _write(tmp_path, _fixture_rows())
    out_txt = tmp_path / "T155_slippage.txt"
    out_json = tmp_path / "T155_slippage.json"
    rc = sm.main(["--fills", fills, "--pip-sizes", pipfile,
                  "--spec-dir", specs, "--spreads", str(tmp_path / "nope.json"),
                  "--out-txt", str(out_txt), "--out-json", str(out_json),
                  "--min-n", "200", "--no-builtin-pips"])
    assert rc == 2
    body = out_txt.read_text(encoding="utf-8")
    assert "ОТКАЗ СУДИТЬ" in body and "EURUSD" in body and "XAUUSD" in body
    doc = json.loads(out_json.read_text(encoding="utf-8"))
    assert doc["verdict"] == "ОТКАЗ СУДИТЬ"
    for sym in ("EURUSD", "XAUUSD"):
        for side in ("buy", "sell", "all"):
            cell = doc["symbols"][sym][side]
            assert set(cell) >= {"n", "median_pips", "p90_pips", "mean_pips",
                                 "adverse_share"}
    # тот же прибор при опущенном пороге судит и возвращает 0
    rc2 = sm.main(["--fills", fills, "--pip-sizes", pipfile,
                   "--spec-dir", specs, "--spreads", "",
                   "--out-txt", "", "--out-json", "", "--min-n", "0",
                   "--no-builtin-pips"])
    assert rc2 == 0


def test_cost_against_spread(tmp_path):
    """Цена слиппеджа в валюте счёта и отношение слиппедж/спред."""
    fills, pipfile, specs = _write(tmp_path, _fixture_rows())
    # спека EURUSD рядом с синтетикой: контракт 100000, пипс 0.0001 ->
    # 0.10 в валюте счёта за пипс на 0.01 лота
    os.makedirs(os.path.join(specs, "EURUSD"), exist_ok=True)
    with open(os.path.join(specs, "EURUSD", "spec.json"), "w",
              encoding="utf-8") as fh:
        json.dump({"digits": 5, "point": 0.00001, "contract_size": 100000.0,
                   "tick_value": 1.0, "tick_size": 0.00001,
                   "currency_profit": "USD"}, fh)
    spreads = tmp_path / "spreads.json"
    with open(spreads, "w", encoding="utf-8") as fh:
        json.dump({"rows": {"EURUSDrfd": {"pips": 1.4, "n": 200}}}, fh)

    res = sm.PipResolver(pipfile, specs, allow_builtin=False)
    got, _bad = sm.read_fills(fills)
    judged, _skipped = sm.judge(sm.dedup_by_cid(got), res)
    model = sm.build_model(judged, res, sm.read_json(str(spreads)), min_n=200)
    c = model["cost"]["EURUSD"]
    assert c["money_per_pip_per_001lot"] == pytest.approx(0.10)
    # медиана 0.2 пипса -> 0.02 за сделку, 0.04 за круг
    assert c["slip_usd_per_001lot"] == pytest.approx(0.02)
    assert c["roundtrip_slip_usd_per_001lot"] == pytest.approx(0.04)
    assert c["spread_pips"] == pytest.approx(1.4)
    assert c["spread_usd_per_001lot"] == pytest.approx(0.14)
    assert c["slip_over_spread"] == pytest.approx(0.2 / 1.4, abs=1e-4)
    # символ Альфы с суффиксом узнан как EURUSD
    assert c["spread_source"] == "EURUSDrfd"
    # у золота снимка спреда нет - честное отсутствие, а не ноль
    assert model["cost"]["XAUUSD"]["spread_pips"] is None


def test_dedup_by_cid(tmp_path):
    """Повторная строка того же cid не удваивает выборку."""
    rows = _fixture_rows()
    (judged, _skipped), _res = _judge(tmp_path, rows + rows)
    assert len(judged) == 7, len(judged)
