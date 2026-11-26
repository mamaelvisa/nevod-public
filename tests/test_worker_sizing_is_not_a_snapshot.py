# -*- coding: utf-8 -*-
"""Sizing must happen where and WHEN the machine is actually visible.

The 25-hour ticket (gold fold8, T42_XAUUSD_1M, measured 2026-08-12) was not
caused by a wrong number - it was caused by a number taken at the wrong
TIME. The driver sampled the farm's free memory while creating the ticket
(11.08, 16:50, the farm still short of RAM after that morning's incident),
wrote "1 remote worker" into it, and that snapshot governed the campaign for
the next 25 hours - on a 120-core box that had 38 GB free the whole time,
with nine other drivers queued behind the ticket.

The rule this file pins down:
  * the DRIVER declares only what cannot go stale - the host ceiling;
  * the LEDGER cuts that to fit at ADMISSION time, with fresh numbers, and
    it must do so on an EMPTY fleet too (an oversized ask used to be
    refused outright there, which is how a ticket becomes unrunnable rather
    than merely smaller);
  * the per-worker memory ESTIMATE travels with the ticket, because a
    window's cost does not change while the ticket waits.
"""

import os
import sys
from datetime import datetime

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import walk_forward as wf  # noqa: E402

# ВЫЗЫВАЮЩИЙ (03.09.2026, T-201). Файл не нёс маркера, поэтому preflight его
# не гонял НИ РАЗУ - и один из тестов стоял красным неизвестно сколько,
# ожидая, что расширение упирается в ПОТОЛОК, тогда как упирается в память.
# Это третий случай одного класса в этом же файле (см. _fixed_budgets ниже:
# два теста стояли красными с 17.08). Весь файл считается 2.4 секунды -
# дешевле, чем ещё раз узнать об этом случайно.
pytestmark = pytest.mark.guard
from python_bridge.fleet_policy import farm_slot_gb, host_ceiling  # noqa: E402
from python_bridge.manager.daemon import Daemon  # noqa: E402
from python_bridge.manager.queue_store import QueueStore  # noqa: E402


@pytest.fixture()
def q(tmp_path):
    return QueueStore(str(tmp_path / "queue"))


def _enqueue_and_capture(monkeypatch, window_gb=8.33):
    """Run the driver's enqueue and return the ticket args it built."""
    import json

    sent = {}
    monkeypatch.setattr(
        wf.subprocess, "run",
        lambda argv, **k: sent.update(argv=argv) or
        type("R", (), {"stdout": "queued T1 (x)", "stderr": ""})())
    monkeypatch.setattr(wf, "_window_gb", lambda *a, **k: window_gb)

    class Args:
        geometry_scale = False
    for attr, val in (("n_trials", 35), ("no_ladder", False), ("seed", 42),
                      ("deposit", 1_000_000.0), ("objectives_by", "recf"),
                      ("no_kopilka", False)):
        setattr(Args, attr, val)

    wf._enqueue_campaign("XAUUSD", datetime(2024, 6, 1), datetime(2025, 12, 1),
                         "run_catalog/T/fold8_IS", Args(), None)
    return json.loads(sent["argv"][sent["argv"].index("--args") + 1])


def test_driver_declares_host_ceilings_not_a_capacity_snapshot(monkeypatch):
    monkeypatch.delenv(wf.WF_LOCAL_WIDTH_ENV, raising=False)
    a = _enqueue_and_capture(monkeypatch)
    # ЛОКАЛЬНАЯ ШИРИНА ФЕРМСКОГО ТИКЕТА - НОЛЬ (T-244, 07.09, тем же вечером,
    # что и половина бюджета ниже). Здесь стояло `max(1, host_ceiling("local")
    # // 2)` - половина локального бюджета, чтобы менеджер вёл две кампании
    # разом. Мера продержалась часы: восемь кампаний T-233 просили по 2
    # локальных воркера при потолке 4, менеджер держал две, шесть ждали слота,
    # а ферма шла на 7-12 воркерах из 104. Локальные ядра были платой за место
    # в очереди и почти ничего не считали. Ноль эту плату отменяет; сколько
    # таких тикетов идёт разом, решает леджер ФЕРМЫ.
    assert a["max_workers"] == 0
    assert a["remote"] is True
    assert a["remote_max_workers"] == host_ceiling("farm")


def test_without_a_farm_the_old_half_budget_rule_still_holds(monkeypatch):
    """Ноль - свойство ФЕРМСКОГО тикета, а не новая константа драйвера.
    Машине, которой нечем считать удалённо, половина бюджета по-прежнему
    единственное разумное число."""
    monkeypatch.delenv(wf.WF_LOCAL_WIDTH_ENV, raising=False)
    assert wf._local_width(False) == max(1, host_ceiling("local") // 2)


def test_driver_still_ships_the_windows_memory_cost(monkeypatch):
    """The one number that does NOT go stale must survive: both the ledger's
    clamp and the farm runner's live model price the run with it."""
    a = _enqueue_and_capture(monkeypatch, window_gb=8.33)
    assert a["remote_mem_per_worker_mb"] == round(8.33 * 1024)


def test_the_old_snapshot_helpers_are_gone_for_good():
    """A driver that can measure free memory will eventually measure it at
    the wrong moment again. The capability is removed, not just unused."""
    assert not hasattr(wf, "_local_slots")
    assert not hasattr(wf, "_remote_slots")


def _fixed_budgets(monkeypatch, farm_gb, local_gb=70.0):
    """Пришпилить бюджет леджера ЧИСЛОМ вместо живой пробы фермы.

    Оба теста ниже стояли КРАСНЫМИ с 17.08 и никто не смотрел: они сверяли
    зажим с ответом, посчитанным для фермы на 46 ГБ, а `default_budgets`
    с 21.08 спрашивает объём у машины и получает 188. То есть тест охранял
    не правило, а устаревший мир - ровно тот класс, который T-122 уже
    находила в трёх тестах леджера («тест, зашивший в себя железо, стареет
    молча»), и вот он же во второй раз. Теперь бюджет ВВОДИТСЯ, а ожидание
    ВЫЧИСЛЯЕТСЯ из него; апгрейд памяти такой тест больше не старит.

    Подменяется ЗАМЕР, а не `default_budgets`: демон импортировал имя к
    себе, а `admit` зовёт своё - подмена одного из двух оставляла второй
    путь на живой пробе, и тест продолжал видеть настоящие 188 ГБ.
    """
    from python_bridge.fleet_policy import FARM_RESERVE_GB
    from python_bridge.manager import admission as amod
    monkeypatch.setattr(amod, "measured_farm_total_gb",
                        lambda *a, **k: farm_gb + FARM_RESERVE_GB)
    monkeypatch.setitem(amod._farm_total_cache, "gb", None)
    # 11.11.2026: the disk floor is a live probe too (Daemon._disk_free reads D:); with D: at 13.2 GB < 15 two tests went red
    # for a reason that has nothing to do with the clamp. Pin it above the floor, the same way the farm memory is pinned.
    monkeypatch.setattr(Daemon, "_disk_free", lambda self: {"local": 500.0})
    assert local_gb == 70.0, "локальный бюджет фиксирован политикой (80 - 10)"


def test_ledger_clamps_an_oversized_ask_on_an_EMPTY_fleet(q, monkeypatch):
    """Regression: `_plan` used to skip the clamp entirely when nothing was
    running, so a ticket asking for more than the budget was refused with
    nowhere to go. With ceilings now declared up front that path is the
    NORMAL one - every first campaign of the day arrives oversized."""
    farm_gb = 40.0                      # ферма ДО апгрейда, введена числом
    _fixed_budgets(monkeypatch, farm_gb)
    tid = q.add("campaign", {
        "symbol": "XAUUSD", "date_from": "2024-06-01", "date_to": "2025-12-01",
        "n_trials": 35, "catalog_dir": "run_catalog/T/fold8_IS",
        "max_workers": host_ceiling("local"),
        "remote": True, "remote_max_workers": host_ceiling("farm"),
        "remote_mem_per_worker_mb": 8526,
    }).id
    d = Daemon(q.dir, log=lambda *a: None, slots=2, pairing="campaign")
    ticket = next(t for t in q.list() if t.id == tid)

    decision, allowed = d._plan(ticket, [])

    assert decision, f"an empty fleet refused a clampable campaign: {decision.reason}"
    assert allowed, "the campaign was admitted at its declared ceiling, unclamped"
    expected = int(farm_gb // farm_slot_gb())
    assert expected < host_ceiling("farm"), \
        "тест перестал проверять зажим: просьба влезает целиком"
    assert allowed["farm"] == expected
    assert 1 <= allowed["local"] <= host_ceiling("local")


def test_the_clamp_is_actually_written_into_the_ticket_on_an_empty_fleet(q, monkeypatch):
    """The twin of the _plan fix, and caught only by running it for real.

    _plan computed {local: 8, farm: 12} correctly, and `_clamp_ticket` threw
    it away on `if not running: return` - so the first campaign after the
    rewrite launched with --remote-max-workers 24 against a farm budget of
    12. Computing a limit and not applying it is worse than not computing
    it: the ledger's own log says the run was clamped.
    """
    farm_gb = 40.0
    _fixed_budgets(monkeypatch, farm_gb)
    tid = q.add("campaign", {
        "symbol": "EURCAD", "date_from": "2023-06-01", "date_to": "2024-12-01",
        "n_trials": 35, "catalog_dir": "run_catalog/T40A_EURCAD/fold4_IS",
        "max_workers": host_ceiling("local"),
        "remote": True, "remote_max_workers": host_ceiling("farm"),
        "remote_mem_per_worker_mb": 3286,      # the real EURCAD 18m window
    }).id
    d = Daemon(q.dir, log=lambda *a: None, slots=2, pairing="campaign")
    ticket = next(t for t in q.list() if t.id == tid)

    decision, allowed = d._plan(ticket, [])
    assert decision and allowed
    d._clamp_ticket(ticket, [], allowed)

    expected = int(farm_gb // farm_slot_gb())
    assert expected < host_ceiling("farm")
    assert ticket.args["remote_max_workers"] == expected
    assert ticket.args["max_workers"] == host_ceiling("local")


# --- T-124: устаревшая просьба пересчитывается ВВЕРХ, а не только вниз -----

def test_a_stale_narrow_ticket_is_widened_to_the_machine_that_exists(q, monkeypatch):
    """29 тикетов от 13.08 вернулись в очередь 21.08 (T-018) с шириной,
    посчитанной против фермы на 46 ГБ: 3, 4, 7, 10 слотов при потолке 48.
    Замер живого прогона в 22:01 - `--max-workers 4`, load 3.7 на 120
    ядрах, занято 12 ГБ из 188. Зажим умел только сужать, поэтому
    исправить это было НЕЧЕМ: число в тикете становилось окончательным.
    """
    farm_gb = 182.0                      # ферма ПОСЛЕ апгрейда, числом
    _fixed_budgets(monkeypatch, farm_gb)
    tid = q.add("campaign", {
        "symbol": "NZDCAD", "date_from": "2024-09-01", "date_to": "2026-03-01",
        "n_trials": 35, "catalog_dir": "run_catalog/T58_NZDCAD/fold9_IS",
        "max_workers": 7,
        "remote": True, "remote_max_workers": 4,      # (46-6)//9.89, 13.08
        "remote_mem_per_worker_mb": 10125,
    }).id
    d = Daemon(q.dir, log=lambda *a: None, slots=2, pairing="campaign")
    ticket = next(t for t in q.list() if t.id == tid)

    d._clamp_ticket(ticket, [])

    expected = min(host_ceiling("farm"), int(farm_gb // farm_slot_gb()))
    assert ticket.args["remote_max_workers"] == expected
    assert expected >= 48, "потолок фермы разошёлся с замером 17.08"
    # локальная сторона режется только потолком машины (T-233, 07.09: local = 2,
    # правило оператора для этой машины - 2-4 ядра), не памятью
    assert ticket.args["max_workers"] == min(7, host_ceiling("local"))
    # и это записано в тикет, а не только посчитано
    on_disk = next(t for t in q.list() if t.id == tid)
    assert on_disk.args["remote_max_workers"] == expected


def test_widening_never_exceeds_the_ledger_remainder(q, monkeypatch):
    """Расширение считается по ОСТАТКУ, а не по потолку - иначе оно стало бы
    способом занять ферму дважды. Это и есть цена решения: допуск судил
    узкую просьбу, а стартует широкая, поэтому широкая обязана влезать в
    то, что осталось от соседа.
    """
    from python_bridge.manager.admission import Footprint, MachineAsk
    farm_gb = 182.0
    _fixed_budgets(monkeypatch, farm_gb)
    neighbour = Footprint("сосед", asks={"farm": MachineAsk(30, farm_slot_gb())},
                          token="run_catalog/OTHER")
    tid = q.add("campaign", {
        "symbol": "NZDCAD", "date_from": "2024-09-01", "date_to": "2026-03-01",
        "n_trials": 35, "catalog_dir": "run_catalog/T58_NZDCAD/fold9_rem",
        "max_workers": 7, "remote": True, "remote_max_workers": 4,
        "remote_mem_per_worker_mb": 10125,
    }).id
    d = Daemon(q.dir, log=lambda *a: None, slots=2, pairing="campaign")
    ticket = next(t for t in q.list() if t.id == tid)

    d._clamp_ticket(ticket, [neighbour])

    got = ticket.args["remote_max_workers"]
    # ОЖИДАНИЕ ВЫЧИСЛЯЕТСЯ, А НЕ ПИШЕТСЯ. Здесь стояло `host_ceiling("farm") -
    # 30`, то есть допущение "решает ПОТОЛОК". Оно неверно и было неверно и при
    # потолке 72: сосед забирает 79.5 ГБ из 182, остаток 102.5 ГБ - это 38
    # слотов, а потолок разрешал 42. Тест ждал 42, получал 38 и стоял КРАСНЫМ,
    # никем не запускаемый (файл не нёс маркера guard - см. pytestmark выше,
    # добавлен 03.09). Тот же класс, что уже дважды описан в шапке этого файла:
    # ТРЕТИЙ раз, и снова его нашли не тесты, а правка рядом.
    by_ceiling = host_ceiling("farm") - 30
    by_memory = int((farm_gb - neighbour.ask("farm").mem_gb) / farm_slot_gb())
    assert got == min(by_ceiling, by_memory), (
        "расширение обязано брать МЕНЬШЕЕ из потолка и остатка памяти: "
        f"потолок даёт {by_ceiling}, память {by_memory}, вышло {got}")
    assert got * farm_slot_gb() + neighbour.ask("farm").mem_gb <= farm_gb


def test_a_pinned_narrow_ask_is_still_respected(q, monkeypatch):
    """Клапан для осознанно узкой просьбы: оператор мог сузить ферму
    нарочно (чужая работа рядом, отладка). Расширение - для устаревших
    приоров, а не для чужих решений."""
    _fixed_budgets(monkeypatch, 182.0)
    tid = q.add("campaign", {
        "symbol": "NZDCAD", "date_from": "2024-09-01", "date_to": "2026-03-01",
        "n_trials": 35, "catalog_dir": "run_catalog/T58_NZDCAD/fold9_pin",
        "max_workers": 7, "remote": True, "remote_max_workers": 4,
        "remote_max_workers_pinned": True,
        "remote_mem_per_worker_mb": 10125,
    }).id
    d = Daemon(q.dir, log=lambda *a: None, slots=2, pairing="campaign")
    ticket = next(t for t in q.list() if t.id == tid)

    d._clamp_ticket(ticket, [])

    assert ticket.args["remote_max_workers"] == 4


def test_the_farm_ceiling_has_exactly_one_home():
    """17.08 три места подняли потолок 24 -> 48, а словарь в fleet_policy
    остался на 24 - и именно он кормит леджер, единственного, кто режет
    запуск по-настоящему. Литерал в четырёх местах разошёлся ровно так,
    как обещал комментарий рядом с ним.
    """
    from python_bridge.dispatch import RemoteSpec
    from python_bridge.fleet_policy import FARM_SLOT_CEILING
    from python_bridge.manager import task_types

    assert host_ceiling("farm") == FARM_SLOT_CEILING
    assert RemoteSpec().max_workers == FARM_SLOT_CEILING
    argv = task_types.build_typed_argv("campaign", {
        "symbol": "EURUSD", "date_from": "2025-01-01", "date_to": "2025-06-01",
        "n_trials": 10, "catalog_dir": "run_catalog/X", "remote": True,
    })[0]
    assert argv[argv.index("--remote-max-workers") + 1] == str(FARM_SLOT_CEILING)


def test_a_clamped_campaign_never_goes_to_zero_workers(q):
    """Clamping to nothing is not a smaller campaign, it is a different and
    untested execution mode - the daemon must wait instead."""
    tid = q.add("campaign", {
        "symbol": "XAUUSD", "date_from": "2024-06-01", "date_to": "2025-12-01",
        "n_trials": 35, "catalog_dir": "run_catalog/T/huge_IS",
        "max_workers": host_ceiling("local"),
        "remote": True, "remote_max_workers": host_ceiling("farm"),
        "remote_mem_per_worker_mb": 400 * 1024,   # 400 GB per worker: fits nowhere
    }).id
    d = Daemon(q.dir, log=lambda *a: None, slots=2, pairing="campaign")
    ticket = next(t for t in q.list() if t.id == tid)

    decision, allowed = d._plan(ticket, [])

    assert not decision
    assert allowed is None
