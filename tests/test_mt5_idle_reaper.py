# -*- coding: utf-8 -*-
"""Карманный терминал закрывается адресно и только когда простаивает.

Директива 08.08.2026: «терминал, относящийся к проекту, не должен стоять
открытым, если он не используется» и сразу вслед - «закрытие должно быть
адресным», другие терминалы не трогать.

Адресность здесь не обещание в комментарии, а проверяемое свойство: цель
опознаётся ПОЛНЫМ путём исполняемого файла, а не именем процесса. В момент
написания на машине жили 16 процессов metatester64 из установки
Program Files - проверка по имени сочла бы их своими и вечно видела бы
идущий прогон, а уборщик по имени terminal64 добрался бы до терминала
живого бота.
"""
import importlib.util
import os

_SPEC = importlib.util.spec_from_file_location(
    "mt5_idle_reaper",
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                 "scripts", "mt5_idle_reaper.py"))
rp = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(rp)


# --- адресность ---

def test_pocket_path_matches_regardless_of_case_and_slashes():
    assert rp._same_path(r"c:\mt5tester\TERMINAL64.EXE", rp.POCKET_EXE)
    assert rp._same_path("C:/MT5Tester/terminal64.exe", rp.POCKET_EXE)


def test_live_bot_terminal_is_never_the_target():
    """Главная страховка: терминал живого бота не может быть опознан своим."""
    assert not rp._same_path(r"<MT5_LIVE_HOME>\terminal64.exe", rp.POCKET_EXE)


def test_other_installations_are_not_the_target():
    for exe in (r"C:\Program Files\BrokerR MT5 Terminal\terminal64.exe",
                r"D:\MT5\terminal64.exe",
                r"<MT5_TESTER_HOME>2\terminal64.exe",
                r"<MT5_TESTER_HOME>\portable\terminal64.exe"):
        assert not rp._same_path(exe, rp.POCKET_EXE), exe


def test_empty_path_is_not_the_target():
    """psutil отдаёт exe=None для процессов, к которым нет доступа. Пустое
    значение обязано означать «не наш», а не «сойдёт»."""
    assert not rp._same_path(None, rp.POCKET_EXE)
    assert not rp._same_path("", rp.POCKET_EXE)


# --- когда закрывать нельзя ---

def _reasons(quiet=999.0, agents=0, clients=(), lease=0.0, idle_min=20.0):
    return rp.blocking_reasons(quiet, agents, list(clients), lease, idle_min)


def test_idle_terminal_has_no_blockers():
    assert _reasons() == []


def test_fresh_journal_blocks():
    """Замер 08.08 23:07: журнал писан 5 мин назад при пороге 20 - терминал
    качал тики, закрывать его было нельзя."""
    got = _reasons(quiet=5.0)
    assert len(got) == 1 and "журнал писан 5 мин" in got[0]


def test_missing_journal_blocks_rather_than_permits():
    """Нет журнала - нет основания считать простаивающим. Отсутствие данных
    трактуется в пользу терминала, а не против."""
    assert len(_reasons(quiet=None)) == 1


def test_running_pass_blocks():
    assert len(_reasons(agents=4)) == 1


def test_live_mt5_client_blocks_even_with_quiet_journal():
    """Между двумя закачками журнал может молчать, а скрипт - работать."""
    got = _reasons(quiet=999.0, clients=("tick_doctor",))
    assert len(got) == 1 and "tick_doctor" in got[0]


def test_lease_blocks():
    """Явная аренда - способ удержать терминал открытым намеренно."""
    assert len(_reasons(lease=30.0)) == 1


def test_all_blockers_are_reported_not_just_the_first():
    """Отчёт должен называть все причины: иначе после снятия одной
    пользователь ждёт закрытия, а оно не наступает."""
    assert len(_reasons(quiet=1.0, agents=2, clients=("mt5_feed",), lease=5.0)) == 4


def test_threshold_is_a_parameter_not_a_buried_constant():
    assert _reasons(quiet=10.0, idle_min=5.0) == []
    assert len(_reasons(quiet=10.0, idle_min=30.0)) == 1


def test_manual_hold_blocks_without_expiry():
    """T-051 вариант «а»: терминал, поднятый вручную, жнец не трогает,
    пока жив маркер - у внимания человека нет таймаута, который машина
    вправе назначить. Причина обязана называть способ снятия."""
    got = rp.blocking_reasons(999.0, 0, [], 0.0, 20.0, manual_hold=True)
    assert len(got) == 1 and "MANUAL_HOLD" in got[0] and "Release" in got[0]


def test_manual_hold_reported_alongside_other_blockers():
    got = rp.blocking_reasons(1.0, 2, ["mt5_feed"], 5.0, 20.0,
                              manual_hold=True)
    assert len(got) == 5


# --- список клиентов ---

def test_mt5_clients_cover_the_tick_path():
    """Тиковые инструменты обязаны быть в списке: закрыть терминал под
    работающей закачкой значит оборвать её на середине."""
    for name in ("tick_doctor", "mt5_feed", "tick_maintenance", "tester_control"):
        assert name in rp.MT5_CLIENTS
