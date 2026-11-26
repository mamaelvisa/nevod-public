"""T-091: сторожа измерителя доли точных совпадений цен входа.

ЗАЧЕМ ЭТИ ТЕСТЫ СУЩЕСТВУЮТ. Число «доля корзин, у которых цена входа совпала с
тестером» - единственная координата, по которой судится приёмка T-091, и до
17.08.2026 его мерили руками: 16.08 получили «2654 из 2964, 89.5%», а назавтра
в дереве не осталось ни файла, ни команды, чтобы повторить. Скрипт написан
ровно поэтому; тесты стерегут те три места, где он способен соврать МОЛЧА - и
каждое из них уже врало в этом проекте.

СТОРОЖ 1: висящая корзина не должна попадать в знаменатель. У тестера она
приходит с close_time = None, у питона - строкой OPEN ... reason=hang, за
которой идут такие же ORD-строки. Парсер, читающий ORD подряд, припишет их
предыдущей закрытой корзине и испортит её цену входа.

СТОРОЖ 2: сведение обязано быть ОДИН К ОДНОМУ. Одна питоновская корзина,
подошедшая по времени двум тестерским, при жадном сведении без пометки
«занято» даст пар больше, чем корзин, и доля вырастет из ничего.

СТОРОЖ 3: депозит обязан доезжать до select_pass. Тот ищет СВОЙ проход по
балансу «депозит плюс profit», и его умолчание 10000; на проходе с депозитом
1 000 000 он не находил ничего и МОЛЧА брал последний проход в файле. На логе
агента, где проходов несколько, это чужие корзины без единого сообщения.
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from t091_entry_match import _parse_time, pair, py_baskets  # noqa: E402


TRACE = """CLOSE BUY  2026-01-05T01:12:05.404000000 reason=tp at 4364.72000 levels=1 pendings=0 lots=0.02 wavg=4363.94000 tp=4364.72000
   ORD lvl=1 lot=0.02 open=4363.94000
CLOSE SELL 2026-01-05T01:12:23.050000000 reason=tp at 4385.20000 levels=2 pendings=1 lots=0.05 wavg=4385.74000 tp=4385.29000
   ORD lvl=1 lot=0.02 open=4385.74000
   ORD lvl=2 lot=0.03 open=4386.10000
   PND lvl=3 lot=0.05 price=4387.00000
OPEN SELL 2026-02-09T23:54:59.485000000 reason=hang at 5063.01000 levels=2 pendings=1 lots=0.99 price_part=-67274.71000 profit=-66625.71201
   ORD lvl=1 lot=0.02 open=4355.10000
   ORD lvl=3 lot=0.03 open=4361.28000
"""


def _write(tmp_path, text):
    p = tmp_path / "b.trace"
    p.write_text(text, encoding="utf-8")
    return str(p)


def test_hang_block_is_not_folded_into_the_last_closed_basket(tmp_path):
    b = py_baskets(_write(tmp_path, TRACE))
    assert len(b["BUY"]) == 1 and len(b["SELL"]) == 1, "OPEN-корзина попала в закрытые"
    # цена входа последней ЗАКРЫТОЙ корзины - её собственная, а не первая
    # строка висяка (4355.10), которая идёт следом
    assert b["SELL"][0]["orders"][0]["open"] == pytest.approx(4385.74)
    assert len(b["SELL"][0]["orders"]) == 2, "PND-строка посчитана как ордер"


def test_parse_time_reads_both_sides_formats():
    a = _parse_time("2026-01-05T01:12:05.404000000")   # питоновский след
    b = _parse_time("2026.01.05 01:12:05")             # лог агента
    assert a == b


def _bask(side, sec, price):
    return {"side": side, "close_time": _parse_time(f"2026-01-05 01:12:{sec:02d}"),
            "first_price": price, "orders": [{"lvl": 1, "lot": 0.02, "open": price}]}


def test_pairing_is_one_to_one():
    """Две тестерские корзины в пределах допуска от ОДНОЙ питоновской: пар
    обязана быть одна, вторая тестерская остаётся без пары."""
    tester = [_bask("BUY", 5, 4364.86), _bask("BUY", 7, 4365.90)]
    python_ = [_bask("BUY", 6, 4364.85)]
    pairs, lone_t, lone_p = pair(tester, python_, tol_sec=5)
    assert len(pairs) == 1
    assert lone_t == 1 and lone_p == 0


def test_pairing_respects_the_tolerance():
    tester = [_bask("BUY", 5, 4364.86)]
    python_ = [_bask("BUY", 20, 4364.85)]
    assert pair(tester, python_, tol_sec=5)[0] == []
    assert len(pair(tester, python_, tol_sec=30)[0]) == 1


def test_mt5_baskets_forwards_the_deposit_to_select_pass(monkeypatch):
    """Без этого select_pass ищет баланс от 10000 и на прогоне с депозитом
    1 000 000 молча берёт ПОСЛЕДНИЙ проход в файле."""
    import basket_diff

    seen = {}

    def fake_select_pass(path, symbol, mt5_profit, deposit=10000.0):
        seen["deposit"] = deposit
        return 0, 0, 1

    monkeypatch.setattr(basket_diff, "select_pass", fake_select_pass)
    monkeypatch.setattr(basket_diff, "open", lambda *a, **k: _EmptyFile(), raising=False)
    basket_diff.mt5_baskets("нет-такого-файла", "XAUUSD", -58187.15, deposit=1_000_000.0)
    assert seen["deposit"] == 1_000_000.0


class _EmptyFile:
    def readlines(self):
        return []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False
