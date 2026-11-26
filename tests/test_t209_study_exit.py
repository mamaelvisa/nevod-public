# -*- coding: utf-8 -*-
"""Код выхода драйвера обязан отличать крах от дыры в выборке (T-209).

ЗАЧЕМ ОНА ЕСТЬ. Драйвер t200_leg_grid возвращал `1 if failures_total else 0`,
и эта единица означала «218 заданий из 2080 не посчитались»: все 60 батчей
отработали, отчёт построился, а дыра пришлась на тонкие ноги и смещала q на
малых депозитах. Снаружи 1 неотличима от «упал на старте» - а реакции нужны
разные: крах перезапускают, дыру смотрит ЧЕЛОВЕК. Остальные шесть драйверов
были хуже: они возвращали 0 при любом числе провалов.

ЧТО ЗДЕСЬ ЗАКРЕПЛЕНО: 0/2/3 как три РАЗНЫХ исхода, число N из M в строке итога
(счёт без знаменателя не говорит о размере дыры), и то, что все шесть драйверов
действительно зовут помощника, а не печатают `return 0` рядом с ним.
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.study import (EXIT_NOTHING, EXIT_OK,         # noqa: E402
                                 EXIT_PARTIAL, describe_exit_code,
                                 explain_ticket_note, study_exit)

pytestmark = pytest.mark.guard

#: драйверы, которым помощник вкручен (п.3 приёмки)
DRIVERS = ("side_lot_sweep.py", "news_pause_sweep.py", "t206_volpause_sweep.py",
           "t211_skim_sweep.py", "t214_reselect.py", "t213_edge_extend.py")


def test_everything_done_is_zero(capsys):
    assert study_exit("t", {"a": 1, "b": 2}, {}) == EXIT_OK
    assert "провалено 0" in capsys.readouterr().out


def test_a_hole_in_the_sample_is_three(capsys):
    """Главное различие задачи: результаты ЕСТЬ, но выборка неполная."""
    assert study_exit("t", {"a": 1}, {"b": "boom"}) == EXIT_PARTIAL
    assert EXIT_PARTIAL != EXIT_OK and EXIT_PARTIAL != 1


def test_nothing_produced_is_two(capsys):
    assert study_exit("t", {}, {"a": "boom", "b": "boom"}) == EXIT_NOTHING


def test_nothing_to_do_is_not_a_failure(capsys):
    """dispatch_configs возвращает ({}, {}), когда все карточки уже на диске -
    это «делать нечего», а не «ничего не посчитано»."""
    assert study_exit("t", {}, {}) == EXIT_OK


def test_the_line_carries_n_of_m(capsys):
    """Счёт без знаменателя не говорит о РАЗМЕРЕ дыры - тот же довод, по
    которому в таблицах прогонов стоит колонка сделок."""
    study_exit("t", {"a": 1, "b": 2}, {"c": "boom"})
    out = capsys.readouterr().out
    assert "2 из 3" in out
    assert "провалено 1" in out
    assert "c" in out, "имена провалившихся заданий - это адрес дыры"


def test_one_is_never_returned_by_the_helper(capsys):
    """1 остаётся за настоящим крахом процесса: исключением или снятием."""
    for res, fail in (({}, {}), ({"a": 1}, {}), ({"a": 1}, {"b": "x"}),
                      ({}, {"b": "x"})):
        assert study_exit("t", res, fail) != 1


def test_the_codes_have_words():
    assert "дыра" in describe_exit_code(EXIT_PARTIAL)
    assert describe_exit_code(EXIT_OK) != describe_exit_code(EXIT_PARTIAL)
    assert describe_exit_code(1) != describe_exit_code(EXIT_PARTIAL)


def test_a_ticket_note_gets_decoded():
    """Демон пишет в тикет только `exit code N` (daemon.py::_reap) - таблицу
    кодов не обязан помнить читатель."""
    assert "дыра в выборке" in explain_ticket_note("exit code 3")
    assert "упал" in explain_ticket_note("exit code 1")
    assert explain_ticket_note("argv build failed: KeyError") == \
        "argv build failed: KeyError", "чужая причина не должна портиться"
    assert explain_ticket_note("") == ""
    assert explain_ticket_note(None) == ""


def test_an_unknown_code_is_left_alone():
    """В очереди лежат тикеты, провалившиеся ДО этого соглашения (кампания
    11.08 стоит на `exit code 2`, и тогда это означало другое). Прибор,
    уверенно отвечающий не на тот вопрос, - это и есть беда задачи."""
    assert explain_ticket_note("exit code 4294967295") == "exit code 4294967295"
    assert "соглашени" in explain_ticket_note("exit code 3"), \
        "расшифровка обязана называть себя соглашением, а не фактом"


@pytest.mark.parametrize("name", DRIVERS)
def test_every_driver_reports_its_holes(name):
    """Помощник без вызывающего равен отсутствию помощника."""
    src = open(os.path.join(ROOT, "scripts", name), encoding="utf-8").read()
    assert "study_exit" in src.split("from python_bridge.study import", 1)[1][:120], \
        "%s не импортирует study_exit" % name
    body = src.split("def main(", 1)[0] + src.split("def main(", 1)[1]
    assert "return study_exit(" in body, \
        "%s зовёт dispatch, но исход в код выхода не превращает" % name
