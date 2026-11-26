# -*- coding: utf-8 -*-
"""T59 admission ledger vs hand-written pools (the c26429c precedent:
no processes, no psutil - every case is a pool an operator can read).

The scenarios mirror the real fleet: local 80 GB (budget 70), farm 46 GB
(budget 40), ceilings 8/24. Gold-class campaign = 4 workers x 12 GB
local + farm; wave-class (T58) = 4 x 4.4 GB local + farm.
"""

import pytest

from python_bridge.fleet_policy import (
    FARM_RESERVE_GB,
    LOCAL_RESERVE_GB,
    farm_slot_gb,
    worker_gb_for_window,
)
from python_bridge.manager.admission import (
    Footprint,
    MachineAsk,
    admit,
    clamp_workers,
    default_budgets,
    derive_footprint,
)


#: Бюджет фермы ДО апгрейда 17.08 (46 ГБ минус резерв). Тесты ниже
#: проверяют ЛОГИКУ зажима, поэтому берут его явно: измеренный итог
#: меняется вместе с железом, а арифметика - нет.
_BUDGETS_46 = default_budgets(local_total_gb=80.0, farm_total_gb=46.0)


@pytest.fixture(autouse=True)
def _eight_slot_local_box(monkeypatch):
    """These tests describe the admission arithmetic on the 8-slot local box
    they were written for (see the module docstring). The operator's budget
    for THIS machine is 4 (T-233, 07.09.2026) - a policy number, not the
    mechanics under test - so the tests pin the ceiling they assume."""
    from python_bridge import fleet_policy
    monkeypatch.setitem(fleet_policy.HOST_CEILING, "local", 8)


def _gold(tid="gold", token="run_catalog/T42_XAUUSD_1M"):
    return Footprint(tid,
                     asks={"local": MachineAsk(4, 12.0),
                           "farm": MachineAsk(4, 8.4)},
                     token=token)


def _wave(tid="wave", token="run_catalog/T58_EURGBP"):
    return Footprint(tid,
                     asks={"local": MachineAsk(4, 4.4),
                           "farm": MachineAsk(4, 6.5)},
                     token=token)


def _light(tid="verify"):
    return Footprint(tid, asks={"local": MachineAsk(1, 4.0)})


def _exclusive(tid="mt5"):
    return Footprint(tid, exclusive=True)


# --- budgets come from the one policy, not re-declared here ---------------

def test_default_budgets_derive_from_fleet_policy_reserves():
    """Предмет теста - ВЫЧЕТ РЕЗЕРВОВ, а не объём конкретной машины.

    До T-122 здесь стояли голые 70.0 и 40.0, и второе число было размером
    фермы ДО апгрейда: тест зелёный, железо другое - ровно так стареет
    проверка, зашившая в себя мир вместо правила. Итоги передаются явно, и
    заодно тест перестаёт зависеть от того, отвечает ли ферма по ssh.
    """
    b = default_budgets(local_total_gb=80.0, farm_total_gb=46.0)
    assert b["local"] == pytest.approx(80.0 - LOCAL_RESERVE_GB)
    assert b["farm"] == pytest.approx(46.0 - FARM_RESERVE_GB)
    big = default_budgets(local_total_gb=80.0, farm_total_gb=188.0)
    assert big["farm"] == pytest.approx(188.0 - FARM_RESERVE_GB)


def test_farm_total_is_measured_and_falls_back_downward():
    """Проба меряет; когда не отвечает - берётся МАЛЕНЬКОЕ число (T-122).

    Направление отказа и есть суть: проба, молча выдающая БОЛЬШИЙ бюджет
    при недоступной ферме, - это способ обойти лимит, а не измерить его.
    """
    import python_bridge.manager.admission as A

    class _Alive:
        reachable = True
        mem_total_gb = 188.7

    class _Dead:
        reachable = False
        mem_total_gb = None

    def _boom():
        raise OSError("ssh: connect: timed out")

    A._farm_total_cache.update({"at": 0.0, "gb": None})
    assert A.measured_farm_total_gb(
        sampler=lambda: _Alive()) == pytest.approx(188.7)

    A._farm_total_cache.update({"at": 0.0, "gb": None})
    assert A.measured_farm_total_gb(
        sampler=lambda: _Dead()) == pytest.approx(A.FARM_TOTAL_FALLBACK_GB)

    A._farm_total_cache.update({"at": 0.0, "gb": None})
    assert A.measured_farm_total_gb(
        sampler=_boom) == pytest.approx(A.FARM_TOTAL_FALLBACK_GB)
    # НЕУДАЧА НЕ КЭШИРУЕТСЯ: иначе одна сетевая икота держала бы ферму на
    # старом бюджете десять минут.
    assert A._farm_total_cache["gb"] is None


# --- empty machine and slot count -----------------------------------------

def test_empty_fleet_admits_anything():
    assert admit(_gold(), [])
    assert admit(_exclusive(), [])


def test_slots_1_reproduces_v1_nothing_pairs():
    assert not admit(_light(), [_light("other")], slots=1)


def test_third_ticket_never_admitted():
    d = admit(_light("c"), [_light("a"), _light("b")], slots=2)
    assert not d and "slots full" in d.reason


# --- pairing matrix --------------------------------------------------------

def test_campaign_plus_light_admits_stage_a():
    assert admit(_light(), [_gold()], allow_campaign_pair=False)
    assert admit(_gold(), [_light()], allow_campaign_pair=False,
                 max_remote_users=1)


def test_campaign_pair_needs_stage_2():
    d = admit(_wave(), [_gold()], allow_campaign_pair=False,
              max_remote_users=2)
    assert not d and "stage 2" in d.reason


def test_exclusive_refuses_both_directions():
    assert not admit(_exclusive(), [_light()])
    assert not admit(_light(), [_exclusive()])
    assert not admit(_gold(), [_exclusive()], allow_campaign_pair=True)


# --- the double-booking cases the ledger exists for ------------------------

def test_two_gold_class_campaigns_refused_on_local_memory():
    d = admit(_gold("g2", token="run_catalog/OTHER"), [_gold()],
              allow_campaign_pair=True, max_remote_users=2)
    assert not d
    assert "local" in d.reason          # 48 + 48 = 96 > 70

def test_gold_plus_wave_stage2_admits_iff_farm_split_holds():
    # local: 48 + 17.6 = 65.6 <= 70; farm: 33.6 + 26.0 = 59.6 > 40 -> refuse
    d = admit(_wave(), [_gold()], allow_campaign_pair=True,
              max_remote_users=2, budgets=_BUDGETS_46)
    assert not d and "farm" in d.reason
    # shrink the wave's farm ask to fit the split -> admit
    small_wave = Footprint("wave",
                           asks={"local": MachineAsk(4, 4.4),
                                 "farm": MachineAsk(1, 6.4)},
                           token="run_catalog/T58_EURGBP")
    assert admit(small_wave, [_gold()], allow_campaign_pair=True,
                 max_remote_users=2, budgets=_BUDGETS_46)


def test_worker_ceiling_binds_independently_of_memory():
    # 6 + 4 workers on an 8-slot local box: memory fine, ceiling not
    fat = Footprint("fat", asks={"local": MachineAsk(6, 1.0)})
    d = admit(Footprint("more", asks={"local": MachineAsk(4, 1.0)}), [fat])
    assert not d and "ceiling" in d.reason


# --- token exclusion (generation fence contract) ---------------------------

def test_same_campaign_token_refused():
    d = admit(_gold("retry", token="run_catalog/T42_XAUUSD_1M"), [_gold()],
              allow_campaign_pair=True, max_remote_users=2)
    assert not d and "token" in d.reason


# --- ssh budget ------------------------------------------------------------

def test_second_remote_user_refused_at_cap_1():
    local_only = Footprint("lo", asks={"local": MachineAsk(2, 4.0)},
                           token="run_catalog/LO")
    assert admit(local_only, [_gold()], allow_campaign_pair=True,
                 max_remote_users=1)
    d = admit(_wave(), [_gold()], allow_campaign_pair=True,
              max_remote_users=1)
    assert not d and "farm users" in d.reason


# --- footprint derivation --------------------------------------------------

def test_campaign_ticket_derives_from_its_own_args():
    fp = derive_footprint({
        "id": "t1", "type": "campaign",
        "args": {"symbol": "EURGBP", "date_from": "2022-06-01",
                 "date_to": "2023-12-01", "max_workers": 4,
                 "remote": True, "remote_max_workers": 6,
                 "remote_mem_per_worker_mb": 6656,
                 "catalog_dir": "run_catalog/T58_EURGBP/fold0_IS"},
    }, ticks_lookup=lambda key: 100_000_000)
    assert fp.token == "run_catalog/T58_EURGBP/fold0_IS"
    assert fp.ask("local").workers == 4
    assert fp.ask("local").per_worker_gb == pytest.approx(
        worker_gb_for_window(100_000_000))
    assert fp.ask("farm").workers == 6
    # ЦЕНА СЛОТА ФЕРМЫ НЕ БЕРЁТСЯ ИЗ ТИКЕТА (T-124, 21.08.2026). Здесь
    # стояло 6.5 - те самые 6656 МБ из args, то есть полный след воркера по
    # окну. На ферме блок тиков общий, и оплачивать его каждым слотом
    # заново значит потерять ферму: замер вечера 21.08 - приор 10125 МБ
    # против пика 2334 МБ, четыре слота из сорока восьми.
    assert fp.ask("farm").per_worker_gb == pytest.approx(farm_slot_gb())
    assert fp.ask("farm").per_worker_gb < 6.5


def test_unknown_window_prices_conservative_not_cheap():
    fp = derive_footprint({"id": "t2", "type": "campaign",
                           "args": {"max_workers": 4}})
    assert fp.ask("local").per_worker_gb == pytest.approx(
        worker_gb_for_window(None))          # 12 GB, never cheaper


def test_failing_ticks_lookup_is_unknown_not_crash():
    def boom(key):
        raise RuntimeError("cache probe died")
    fp = derive_footprint({"id": "t3", "type": "campaign",
                           "args": {"max_workers": 2}}, ticks_lookup=boom)
    assert fp.ask("local").per_worker_gb == pytest.approx(
        worker_gb_for_window(None))


def test_undeclared_type_is_exclusive():
    assert derive_footprint({"id": "x", "type": "bench", "args": {}}).exclusive
    assert derive_footprint({"id": "y", "type": "cmd", "args": {}}).exclusive
    assert derive_footprint({"id": "z", "type": "verify_mt5",
                             "args": {}}).exclusive


def test_light_types_declared_small_local():
    fp = derive_footprint({"id": "v", "type": "py_verify", "args": {}})
    assert not fp.exclusive
    assert fp.ask("local").workers == 1
    assert fp.ask("farm").workers == 0


def test_recompute_light_only_without_remote():
    assert not derive_footprint({"id": "r", "type": "recompute",
                                 "args": {"no_remote": True}}).exclusive
    assert derive_footprint({"id": "r2", "type": "recompute",
                             "args": {}}).exclusive


# --- clamp -----------------------------------------------------------------

def test_clamp_shrinks_to_ledger_remainder():
    # gold running: local 48/70 used, 4/8 workers; farm 33.6/40, 4/24
    w = clamp_workers(_wave(), [_gold()], budgets=_BUDGETS_46)
    # local remainder 22 GB / 4.4 = 5 by mem, 4 by ceiling-remainder... 8-4=4
    assert w["local"] == 4
    # farm remainder 6.4 GB / 6.5 -> 0 workers
    assert w["farm"] == 0


def test_the_farm_upgrade_reaches_the_clamp():
    """Та самая ЧЕТЫРЁХКРАТНАЯ разница, из-за которой заведена T-122.

    Окно золота 2022-12..2024-06 стоит 5.94 ГБ на воркера. На старом
    бюджете ферма давала ШЕСТЬ слотов - именно столько получил золотой
    walk-forward 21.08 на 120-ядерной машине со 177 ГБ свободных, нулевым
    давлением ввода-вывода и загрузкой 6.7 из 120. На измеренном - упор в
    потолок политики.
    """
    gold = Footprint("wf", asks={"farm": MachineAsk(24, 5.94)},
                     token="run_catalog/WF")
    assert clamp_workers(gold, [], budgets=_BUDGETS_46)["farm"] == 6
    big = default_budgets(local_total_gb=80.0, farm_total_gb=188.0)
    assert clamp_workers(gold, [], budgets=big)["farm"] == 24


def test_clamp_zero_on_full_machine():
    two_gold = [_gold(), _gold("g2", token="other")]
    w = clamp_workers(_wave(), two_gold)
    assert w["local"] == 0


def test_clamp_untouched_on_empty_fleet():
    w = clamp_workers(_wave(), [])
    assert w == {"local": 4, "farm": 4}


# --- disk floor (the 2026-08-11 ENOSPC outage) -----------------------------

def test_empty_machine_still_refuses_a_full_disk():
    from python_bridge.fleet_policy import DISK_FLOOR_GB
    d = admit(_gold(), [], disk_free_gb={"local": DISK_FLOOR_GB - 1})
    assert not d and "disk" in d.reason


def test_disk_floor_is_checked_per_machine():
    from python_bridge.fleet_policy import DISK_FLOOR_GB
    local_only = Footprint("lo", asks={"local": MachineAsk(2, 4.0)},
                           token="run_catalog/LO")
    # the farm being full must not block a local-only ticket
    assert admit(local_only, [], disk_free_gb={"local": 100.0,
                                               "farm": DISK_FLOOR_GB - 1})
    # ...but it does block one that wants farm workers
    d = admit(_gold(), [], disk_free_gb={"local": 100.0,
                                         "farm": DISK_FLOOR_GB - 1})
    assert not d and "farm" in d.reason


def test_unmeasured_disk_does_not_block():
    # absent key = unknown, not full: admission control is not enforcement
    assert admit(_gold(), [], disk_free_gb={})
    assert admit(_gold(), [], disk_free_gb=None)
