# -*- coding: utf-8 -*-
"""T-119: список корзин достаётся ПО ТИПУ, и порядковый выбор не возвращается.

ЗАЧЕМ. 19.08 T-092 положил в метрики ключ `cycles` со ЗНАЧЕНИЕМ-СЧЁТЧИКОМ рядом
с `trades`. В payload прогона по тому же ключу лежит СПИСОК корзин. С этой
минуты каждый читатель, спрашивающий метрики ПЕРВЫМИ, получает int - и 20.08
это убило все OOS-ноги золотого walk-forward ("TypeError: 'int' object is not
iterable"), то есть прогон досчитал бы дорогие IS и выдал ноль OOS.

Здесь ДВА утверждения, и второе важнее:

  * извлекатель отвечает списком в каждом из случаев, включая тот, который
    сломал прогон;
  * НИ ОДИН читатель payload не вернулся к порядковому выбору. Без этой
    проверки правило снова расползётся копиями: разница между сломанным и
    целым сводилась к порядку операндов в `or`, и заметить её глазами в диффе
    практически нельзя.
"""
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import run_payload  # noqa: E402

# T-087: стережёт прибор, от которого зависят все глубинные выводы.
pytestmark = pytest.mark.guard

#: Читатели payload ПРОГОНА. Карточку каталога сюда не вносить: у неё список
#: лежит в test_run["cycles"] и счётчика рядом нет, поэтому catalog_vacuum.py
#: исправен - в первой редакции T-119 он был назван сломанным по ошибке.
PAYLOAD_READERS = [
    "scripts/adx_ab_check.py",
    "scripts/basket_anatomy.py",
    "scripts/basket_portfolio_eval.py",
    "scripts/decompose_residual.py",
    "scripts/walk_forward.py",
]

#: Порядковый выбор из метрик в любой из его написанных форм.
ORDINAL = re.compile(
    r'm\.get\(\s*"cycles"\s*\)\s*or'
    r'|metrics\.get\(\s*"cycles"\s*\)\s*or'
    r'|\(\s*\w+\.get\("metrics"\)\s*or\s*\{\}\s*\)\.get\("cycles"\)\s*or')


def test_counter_in_metrics_does_not_shadow_the_list():
    """Тот самый payload, что сломал walk-forward."""
    lst = [{"levels": 3}, {"levels": 5}]
    got = run_payload.cycle_list({"cycles": lst, "metrics": {"cycles": 2}})
    assert got == lst


def test_counter_without_a_list_gives_emptiness_not_a_number():
    """Величина, которой нет, обязана выглядеть как отсутствие."""
    got = run_payload.cycle_list({"metrics": {"cycles": 7, "trades": 7}})
    assert got == []
    assert not isinstance(got, int)


def test_old_shape_with_the_list_inside_metrics_still_works():
    lst = [{"levels": 1}]
    assert run_payload.cycle_list({"metrics": {"cycles": lst}}) == lst


def test_non_dict_and_empty_list():
    assert run_payload.cycle_list(None) == []
    assert run_payload.cycle_list([1, 2]) == []
    # Пустой список - это ОТВЕТ, а не отсутствие: подменять его счётчиком
    # значило бы вернуть ту же ловушку с другой стороны.
    assert run_payload.cycle_list({"cycles": [], "metrics": {"cycles": 9}}) == []


@pytest.mark.parametrize("rel", PAYLOAD_READERS)
def test_payload_readers_do_not_choose_by_order(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        body = [ln for ln in fh if not ln.lstrip().startswith("#")]
    guilty = [ln.strip() for ln in body if ORDINAL.search(ln)]
    assert not guilty, (
        f"{rel} снова выбирает список корзин ПОРЯДКОМ, а не типом: "
        + "; ".join(guilty)
        + " - звать scripts/run_payload.cycle_list()")


def test_the_pattern_itself_can_fail():
    """Проверка, неспособная провалиться, равна её отсутствию.

    Здесь это особенно легко упустить: регулярка длинная, и если она перестанет
    ловить, тест выше станет зелёным навсегда.
    """
    assert ORDINAL.search('cycles = m.get("cycles") or res.get("cycles")')
    assert ORDINAL.search(
        'x = (py.get("metrics") or {}).get("cycles") or py.get("cycles") or []')
    assert not ORDINAL.search("cycles = run_payload.cycle_list(res)")
