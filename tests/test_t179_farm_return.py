# -*- coding: utf-8 -*-
"""T-179 (ОСТАТОК П.1): ферма, вернувшаяся ПОЗЖЕ окон, подхватывается тоже.

ЧТО ЗДЕСЬ СТЕРЕЖЁТСЯ. П.2 сделал возврат существующим, но с БЮДЖЕТОМ: два
окна, 60 + 120 секунд, на весь прогон. Ферма, поднявшаяся на четвёртой минуте,
не подхватывалась НИКОГДА - кампания доедала пачку местными слотами до самого
конца. Цена дефекта равна не заминке, а длине кампании: 30.08.2026 это стоило
около трёх часов местного счёта при нагрузке FARMNODE 0.77 на 120 ядрах и 0 строк
where=remote на 383 посчитанных карточках.

ПОЧЕМУ ФЕЙКИ, А НЕ ЖИВАЯ ФЕРМА. Воспроизведение требует уронить канал посреди
пачки и поднять его позже трёх минут - то есть ровно того инцидента, который
чинится; на живой ферме это стоит чужих кампаний (сейчас их там восемь).
Фейк - ТОТ ЖЕ, что у п.2 (test_dispatch_farm_return._ReturningFarm): одна
геометрия на оба поведения, иначе они разъедутся в первую же правку.

ЧЕМ ОТЛИЧАЕТСЯ ЗДЕШНИЙ ФЕЙК. Доступность считается ПРОБАМИ, а не часами:
_LateFarm отказывает первым K пробам и соглашается дальше. Это делает тест
детерминированным на медленной машине - «ферма лежала 0.35 с» на загруженном
хуке иначе превращается в «ферма была на месте к первой же пробе».

ЧИСЛА, которыми судится приёмка (T-179 п.3): сколько заданий посчитано
where=remote ДО обрыва и ПОСЛЕ возврата, сколько воркеров запущено МЕСТНО и
сколько раз ушла проба.
"""
import inspect
import os
import sys
import threading
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.join(ROOT, "scripts") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "scripts"))

from python_bridge import dispatch                                 # noqa: E402
# ОДИН ХАРНЕСС НА ОБА ПОВЕДЕНИЯ (окна п.2 и фоновый пробник п.1): фейковая
# ферма, arm и прогон берутся из тестов п.2 как есть.
from test_dispatch_farm_return import (_ReturningFarm, _arm,       # noqa: E402
                                       _run, _where)

# T-087: стережёт диспетчер, инструмент, на котором едет каждая кампания.
pytestmark = pytest.mark.guard


class _LateFarm(_ReturningFarm):
    """Ферма, отвечающая только с (K+1)-й пробы - СЧЁТ проб, а не часы.

    Считать пробы, а не время, важно: бюджетные окна и фоновый пробник ходят
    к одной и той же двери, и тест обязан уметь сказать «эта проба была
    фоновой», не полагаясь на скорость машины.
    """

    def __init__(self, *, refuse_probes: int, **kw):
        super().__init__(**kw)
        self.refuse_probes = refuse_probes

    def _down(self) -> bool:
        # probe_calls уже увеличен вызывающим _ssh, поэтому <=: пробы
        # 1..K отказывают, проба K+1 соглашается
        return self.probe_calls <= self.refuse_probes


class _FragileFarm(_LateFarm):
    """Ферма, которая ОТВЕЧАЕТ на пробу, но чья каждая сессия умирает сразу.

    Это та самая карусель, ради которой у п.2 был бюджет окон: «проба -
    сессия - смерть» без паузы крутилась бы вплотную и сожгла бы ночь на
    открытие сессий. У фонового пробника бюджета нет, и карусель держит
    только правило «сначала сон, потом проба».
    """

    def Popen(self, cmd, **kw):        # noqa: N802 - зеркалит subprocess.Popen
        sess = super().Popen(cmd, **kw)
        sess.budget = 1                # умрёт после первого же результата
        return sess


def _arm_bg(monkeypatch, farm, *, windows=(0.0, 0.0), reprobe=0.05, tick=0.01):
    """Тот же arm, что у п.2, плюс ручки фонового пробника.

    windows=(0.0, 0.0) НАРОЧНО: окно нулевой длины стоит РОВНО ОДНУ пробу,
    поэтому число проб в тесте детерминировано и «какая проба была фоновой»
    считается арифметикой, а не таймингом.
    """
    _arm(monkeypatch, farm, windows=windows, probe_interval=0.01)
    monkeypatch.delenv(dispatch.REPROBE_ENV, raising=False)
    monkeypatch.setattr(dispatch, "REMOTE_REPROBE_SEC", reprobe)
    monkeypatch.setattr(dispatch, "REPROBE_TICK_SEC", tick)


# ---------------------------------------------------------------------------
# (a) главное: ферма вернулась ПОСЛЕ окон - и хвост посчитан НА НЕЙ
# ---------------------------------------------------------------------------
def test_a_farm_that_returns_after_the_windows_is_picked_up(tmp_path, monkeypatch,
                                                            capsys):
    """Оба окна промахнулись, вернул ферму ФОНОВЫЙ пробник.

    До обрыва ферма считает ОДНО задание (фейк п.2 роняет сессию первым же
    результатом), после возврата - ОСТАЛЬНЫЕ ТРИ, и ни одного местного
    воркера при local_workers=0. Пробы: 2 оконные (по одной на нулевое окно)
    + 2 фоновые отказные + 1 согласившаяся = 5.
    """
    farm = _LateFarm(first_session_budget=1, refuse_probes=4)
    _arm_bg(monkeypatch, farm, windows=(0.0, 0.0), reprobe=0.05)
    tele: dict = {}
    results, failures = _run(farm, tmp_path, telemetry=tele)

    assert not failures, failures
    assert sorted(results) == [f"j{i}" for i in range(4)], sorted(results)
    where = _where(tele)
    assert list(where.values()).count("remote") == 4, where
    assert farm.local_cmds == [], farm.local_cmds
    # ДО обрыва ферма посчитала одно задание, ПОСЛЕ возврата - три
    assert len(farm.watch_cmds) == 2, farm.watch_cmds
    assert farm.sessions[farm.session_order[0]].results == 1
    assert farm.sessions[farm.session_order[1]].results == 3
    assert farm.probe_calls == 5, farm.probe_calls
    # телеметрия: оба окна промахнулись, вернул фоновый пробник
    tries = tele["remote_retries"]
    assert [t["returned"] for t in tries] == [False, False, True], tries
    assert tries[-1]["background"] is True, tries
    assert tries[-1]["window_s"] is None, tries
    assert tries[-1]["waited_s"] >= 0.0, tries
    # ВОЗВРАТ ВИДЕН, И РОВНО ОДИН РАЗ (п.2 приёмки)
    out = capsys.readouterr().out
    assert out.count("ВЕРНУЛАСЬ") == 1, out
    assert "подача на ферму возобновлена" in out, out
    assert "пространство" in out, out
    # ожидание тоже видно: тихий простой - это отдельный класс отказа
    assert "фоновая проба" in out, out


# ---------------------------------------------------------------------------
# (b) парный контроль: без пробника тот же хвост уходит МЕСТНЫМ
# ---------------------------------------------------------------------------
def test_without_the_background_probe_the_late_farm_is_missed(tmp_path, monkeypatch,
                                                              capsys):
    """ТОТ ЖЕ прогон с выключенным пробником - и это сам дефект 30.08.

    Пара к тесту (a) на ОДНОЙ ферме с одной и той же паузой: разница в одну
    ручку, а хвост уезжает с фермы на местную машину целиком. Без этой пары
    первый тест доказывал бы только «прогон прошёл».
    """
    farm = _LateFarm(first_session_budget=1, refuse_probes=4)
    _arm_bg(monkeypatch, farm, windows=(0.0, 0.0), reprobe=0.05)
    monkeypatch.setenv(dispatch.REPROBE_ENV, "0")      # ручка оператора
    tele: dict = {}
    results, failures = _run(farm, tmp_path, local_workers=1, telemetry=tele)

    assert not failures, failures
    assert len(results) == 4, sorted(results)
    where = _where(tele)
    assert list(where.values()).count("remote") == 1, where
    assert list(where.values()).count("local") == 3, where
    assert len(farm.watch_cmds) == 1, farm.watch_cmds
    assert farm.probe_calls == 2, farm.probe_calls     # ровно окна, ни одной фоновой
    assert "ВЕРНУЛАСЬ" not in capsys.readouterr().out


# ---------------------------------------------------------------------------
# (c) цена: пока канал жив, пробника не существует
# ---------------------------------------------------------------------------
def test_no_probe_while_the_remote_session_is_healthy(tmp_path, monkeypatch):
    """Здоровая ферма платит НОЛЬ проб.

    Пробник живёт в потоке кормильца ПОСЛЕ смерти сессии, поэтому здоровый
    прогон не тратит ни одного ssh - это условие и делает «раз в 300 секунд
    до конца прогона» дешёвым.
    """
    farm = _ReturningFarm(first_session_budget=None)
    _arm_bg(monkeypatch, farm)
    results, failures = _run(farm, tmp_path, local_workers=1)

    assert not failures and len(results) == 4, (results, failures)
    assert farm.probe_calls == 0, farm.probe_calls
    assert len(farm.watch_cmds) == 1, farm.watch_cmds


# ---------------------------------------------------------------------------
# (d) пробник гаснет вместе с прогоном - ни одной оставшейся нити
# ---------------------------------------------------------------------------
def test_the_background_probe_stops_when_the_run_ends(tmp_path, monkeypatch):
    """Прогон кончился - пробы прекратились и нитей не осталось.

    Фоновый цикл без выхода - это утечка потока и ssh раз в пять минут в
    вечность; проверяется ДВУМЯ способами, потому что «поток жив» и «поток
    что-то делает» - разные вопросы: число проб не растёт после возврата
    run_jobs, и число живых нитей возвращается к исходному.
    """
    farm = _LateFarm(first_session_budget=1, refuse_probes=10 ** 6)  # не вернётся
    _arm_bg(monkeypatch, farm, windows=(0.0,), reprobe=0.02, tick=0.005)
    before = threading.active_count()
    results, failures = _run(farm, tmp_path, local_workers=1)

    assert not failures and len(results) == 4, (results, failures)
    probes_at_return = farm.probe_calls
    time.sleep(0.3)                      # ~15 интервалов пробника
    assert farm.probe_calls == probes_at_return, (
        "фоновый пробник пережил прогон - это утечка потока")
    t_end = time.time() + 5.0
    while threading.active_count() > before and time.time() < t_end:
        time.sleep(0.05)                 # даём демонам кормильца доиграть
    assert threading.active_count() == before, threading.enumerate()


# ---------------------------------------------------------------------------
# (e) карусель: ферма отвечает, но её сессии умирают - не спин, а интервал
# ---------------------------------------------------------------------------
def test_the_background_probe_does_not_spin_on_a_farm_that_keeps_dying(tmp_path,
                                                                       monkeypatch):
    """Сессия за сессией умирают мгновенно - но каждая оплачена интервалом.

    У окон эту карусель ловил бюджет ("иначе вечный цикл" - п.2), у фонового
    пробника бюджета нет, и её держит правило «сначала сон, потом проба».
    Четыре сессии: первая своя, вторая из окна, третья и четвёртая - фоновые,
    и каждая из двух последних стоила полного интервала.
    """
    farm = _FragileFarm(refuse_probes=0, first_session_budget=1)
    _arm_bg(monkeypatch, farm, windows=(0.0,), reprobe=0.25, tick=0.02)
    t0 = time.time()
    results, failures = _run(farm, tmp_path)
    elapsed = time.time() - t0

    assert not failures and len(results) == 4, (results, failures)
    assert len(farm.watch_cmds) == 4, farm.watch_cmds
    assert elapsed >= 2 * 0.25 * 0.9, elapsed


# ---------------------------------------------------------------------------
# (f) ручки: константа модуля, переменная окружения, оба выключателя
# ---------------------------------------------------------------------------
def test_the_interval_comes_from_the_constant_and_the_env(monkeypatch, capsys):
    """Интервал читается на КАЖДОМ вызове: ручка нужна на живой машине."""
    monkeypatch.delenv(dispatch.REPROBE_ENV, raising=False)
    monkeypatch.setattr(dispatch, "REMOTE_REPROBE_SEC", 300.0)
    assert dispatch.farm_reprobe_interval() == 300.0
    monkeypatch.setenv(dispatch.REPROBE_ENV, "45")
    assert dispatch.farm_reprobe_interval() == 45.0
    monkeypatch.setenv(dispatch.REPROBE_ENV, "0")
    assert dispatch.farm_reprobe_interval() == 0.0        # выключено
    monkeypatch.setenv(dispatch.REPROBE_ENV, "   ")
    assert dispatch.farm_reprobe_interval() == 300.0
    monkeypatch.setenv(dispatch.REPROBE_ENV, "пять минут")
    assert dispatch.farm_reprobe_interval() == 300.0      # мусор = умолчание
    assert "не число" in capsys.readouterr().out, "мусор в ручке обязан быть слышен"


def test_the_backoff_valve_switches_the_background_probe_off_too(tmp_path,
                                                                 monkeypatch):
    """Пустой кортеж окон = поведение ровно до T-179: НИ ОДНОЙ пробы.

    Клапан обязан гасить оба возврата разом, иначе «выключить T-179» стало бы
    правкой в двух местах - а выключатель нужен именно тогда, когда некогда.
    """
    farm = _LateFarm(first_session_budget=1, refuse_probes=1)
    _arm_bg(monkeypatch, farm, windows=(), reprobe=0.01)
    results, failures = _run(farm, tmp_path, local_workers=2)

    assert not failures and len(results) == 4, (results, failures)
    assert farm.probe_calls == 0, farm.probe_calls
    assert len(farm.watch_cmds) == 1, farm.watch_cmds
    assert len(farm.local_cmds) == 3, farm.local_cmds


# ---------------------------------------------------------------------------
# проводка: правило без вызывающего равно отсутствию правила (CLAUDE.md)
# ---------------------------------------------------------------------------
def test_the_background_probe_is_wired_into_the_feeder():
    src = inspect.getsource(dispatch.run_jobs)
    assert "_reprobe_for_farm()" in src, (
        "фоновый пробник перестал вызываться - возврат снова кончается на "
        "трёх минутах")
    assert "_new_return_namespace()" in src, (
        "оконный и фоновый возврат обязаны открывать сессию ОДНИМ кодом")
    assert dispatch.REMOTE_REPROBE_SEC > 0, (
        "интервал фоновой пробы обнулён в исходнике - пробника нет")
