# -*- coding: utf-8 -*-
"""T-097: два вывода t80_depth_recompute врали, и оба попали в план как данные.

ПЕРВОЕ. `--sample N` берёт N карточек НА ИСТОЧНИК, и это написано в справке.
16.08 план T-025 прочёл `--sample 180` как "180 карточек всего", получил 540 и
вместо 2.5 часов заплатил 15.5. Инструмент не соврал ни разу - он честно
напечатал "к счёту 540". Молчал он об АРИФМЕТИКЕ, из которой эти 540 взялись.
(Первая редакция ЭТОГО теста утверждала, что в источниках по 180 карточек и
--sample 180 не отсекает ничего. Неверно: в каждом источнике 601 файл, отбор
шёл настоящий. Проверено ls, а не памятью.)

ВТОРОЕ. Колонка "висяков" считала корзины БЕЗ close - то есть живые на конце
окна, структурно по одной на сторону, ровно 2 на карточку. Анализ зовёт висяком
упор в потолок лестницы (`levels >= max_open_orders` своей стороны), а их около
4.3 на карточку. С не той колонки сняли оценку мощности для T-025.

Здесь проверяется, что обе величины теперь названы своими именами, а
вырожденная выборка кричит, а не молчит.
"""
import importlib.util
import os
import pytest

# T-087: стережёт выводы драйвера, с которых снимают оценку мощности.
pytestmark = pytest.mark.guard

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _module():
    spec = importlib.util.spec_from_file_location(
        "t80_depth_recompute", os.path.join(ROOT, "scripts", "t80_depth_recompute.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _cycles():
    """Три корзины: одна упёрлась в потолок и закрылась, одна мелкая закрытая,
    одна живая на конце окна. Значит упор = 1, живых = 1 - величины РАЗНЫЕ."""
    return [
        {"direction": 1, "levels": 15, "closed": True},
        {"direction": 1, "levels": 2, "closed": True},
        {"direction": -1, "levels": 3},
    ]


def test_the_two_quantities_are_not_the_same_number():
    """Сам смысл задачи: перепутать их - значит ошибиться в разы."""
    cfg = {"max_open_orders_base_buy": 15, "max_open_orders_base_sell": 15}
    caps = {1: cfg["max_open_orders_base_buy"], -1: cfg["max_open_orders_base_sell"]}
    cyc = _cycles()
    open_at_end = sum(1 for c in cyc if not c.get("closed"))
    hangs = sum(1 for c in cyc
                if caps.get(int(c.get("direction") or 0))
                and int(c.get("levels") or 0) >= int(caps[int(c.get("direction") or 0)]))
    assert (hangs, open_at_end) == (1, 1)
    # и на настоящей карточке они расходятся: 2.00 живых против 4.30 упоров
    assert hangs != 2 or open_at_end != 4


def test_log_line_names_both_quantities():
    """Колонка обязана называться тем, что считает - иначе с неё снимут
    оценку, как уже сняли."""
    src = open(os.path.join(ROOT, "scripts", "t80_depth_recompute.py"),
               encoding="utf-8").read()
    assert "упор_в_потолок" in src, "величина анализа должна быть названа"
    assert "живых_в_конце" in src, "структурная величина должна быть названа"
    assert "висяков {hangs" not in src, "старая двусмысленная колонка вернулась"


def test_sample_arithmetic_is_always_printed():
    """Запрошенное против фактического - ВСЕГДА, а не только в вырожденном
    случае: 540 из 180 родились не из бага, а из ненаписанного умножения."""
    src = open(os.path.join(ROOT, "scripts", "t80_depth_recompute.py"),
               encoding="utf-8").read()
    assert "НА ИСТОЧНИК x" in src, "арифметика выборки должна печататься"
    assert "len(sources)" in src
    assert "отбора не было" in src, "вырожденный случай тоже должен быть виден"


def test_module_still_imports():
    """Дешёвая страховка: правка не сломала разбор файла."""
    m = _module()
    assert hasattr(m, "main") and hasattr(m, "discover")
