# -*- coding: utf-8 -*-
"""Дебаунс снятия аномалий: мигание на границе порога - не события.

Ночь 09.08.2026, 03:39-03:46: локальный диск колебался вокруг границы
предупреждения (30 ГБ) - «открыто», через два опроса «снято», через один
опрос снова «открыто». Три уведомления, ноль информации. Вход у тревог уже
защищён грацией (UNDERLOAD/OVERLOAD); это зеркальная защита выхода, общая
для всех классов сразу.
"""
import importlib.util, os

_SPEC = importlib.util.spec_from_file_location(
    "fleet", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                          "scripts", "fleet.py"))
fl = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(fl)

K = ("local", "DISK_LOW")


def _run(seq):
    """Прогоняет последовательность опросов, возвращает журнал событий."""
    prev, clearing, log = set(), {}, []
    for present in seq:
        state = {K} if present else set()
        opened, cleared, prev, clearing = fl.anomaly_transitions(state, prev, clearing)
        for _ in opened: log.append("open")
        for _ in cleared: log.append("clear")
    return log


def test_the_night_flap_is_one_event():
    """Ровно ночная последовательность: есть, есть, нет, есть, есть.
    Было: open, clear, open. Стало: один open - аномалия и не уходила."""
    assert _run([1, 1, 0, 1, 1]) == ["open"]


def test_real_clearing_still_reports_after_two_absences():
    assert _run([1, 1, 0, 0]) == ["open", "clear"]


def test_reopen_after_true_clear_is_a_new_event():
    assert _run([1, 0, 0, 1]) == ["open", "clear", "open"]


def test_short_blip_present_one_poll_still_opens_once():
    """Аномалия на один опрос: открытие честное, снятие - после дебаунса."""
    assert _run([1, 0, 0]) == ["open", "clear"]


def test_nothing_from_nothing():
    assert _run([0, 0, 0]) == []
