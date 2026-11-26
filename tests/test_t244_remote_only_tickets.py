# -*- coding: utf-8 -*-
"""T-244: "локально ноль" - выразимо, и значит именно ноль.

Что случилось 07.09.2026 (10:44-11:15). Восемь драйверов walk_forward T-233
поставили восемь кампаний. Менеджер (2 слота) держал две, каждая просила 2
локальных воркера при потолке 4 (HOST_CEILING["local"], опущенный в тот же
день после мины 85% CPU), шесть ждали слота - а ферма в это время шла на
7-12 воркерах из 104, и сторож семь опросов подряд писал «ПОДАЧА не
успевает». Локальная сторона была узким местом ОЧЕРЕДИ, не считая при этом
почти ничего.

Причина была не в политике, а в том, что «ноль локальных» НЕЛЬЗЯ БЫЛО
СКАЗАТЬ: три разных `x or N` по дороге превращали явный ноль в двойку, в
единицу и в cpu_count-2, каждый по-своему:

  * admission.derive_footprint:  int(args.get("max_workers") or 2)
  * task_types._campaign:        if a.get("max_workers"):  -> флаг не уезжал
  * AdaptiveScheduler.__init__:  max_workers or max(1, cpu_count - 2)

Здесь проверяется именно РАЗЛИЧЕНИЕ «не сказано» и «сказано ноль»: слепая
двойка остаётся у тикета, который ничего не заявил (урок aec54cb), а ноль
доезжает до пула нетронутым. И отдельно - что прогону, которому негде
считать, отказывают ГРОМКО: ждать нечего, это ошибка запуска.
"""

import os
import subprocess
import sys
import types

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from python_bridge.fleet_policy import host_ceiling            # noqa: E402
from python_bridge.loadtest.scheduler import (                 # noqa: E402
    AdaptiveScheduler, Job)
from python_bridge.manager import task_types                   # noqa: E402
from python_bridge.manager.admission import (                  # noqa: E402
    Footprint, MachineAsk, admit, default_budgets, derive_footprint)

PY = sys.executable
TICKS = 1_000_000          # держит оценку памяти крошечной и детерминированной

#: Бюджеты берутся явно: измеренный итог фермы меняется вместе с железом
#: (T-122), а арифметика допуска - нет.
_BUDGETS = default_budgets(local_total_gb=80.0, farm_total_gb=188.0)


def _remote_only_ticket(tid="t244", token="run_catalog/T233_fold0_IS"):
    return {"id": tid, "type": "campaign",
            "args": {"symbol": "EURCAD", "date_from": "2021-01-01",
                     "date_to": "2022-07-01", "n_trials": 200,
                     "max_workers": 0,
                     "remote": True, "remote_max_workers": 24,
                     "remote_mem_per_worker_mb": 2650,
                     "catalog_dir": token}}


def _local_hog(tid, token, workers=None, per_worker_gb=12.0):
    """Кампания, занявшая локальную машину целиком (потолок - её свойство)."""
    return Footprint(tid, token=token,
                     asks={"local": MachineAsk(
                         host_ceiling("local") if workers is None else workers,
                         per_worker_gb)})


# --- (a) допуск: тикет без локальной заявки ---------------------------------

def test_explicit_zero_asks_no_local_workers_at_all():
    fp = derive_footprint(_remote_only_ticket())
    assert fp.ask("local").workers == 0
    assert fp.ask("local").mem_gb == 0.0
    assert fp.ask("farm").workers == 24
    assert fp.token == "run_catalog/T233_fold0_IS"


def test_missing_max_workers_still_asks_the_blind_two():
    """Урок aec54cb цел: тикет, который НИЧЕГО не сказал, просит мало, но
    просит. Ноль - это ответ, отсутствие ответа - не ноль."""
    fp = derive_footprint({"id": "blind", "type": "campaign",
                           "args": {"remote": True,
                                    "catalog_dir": "run_catalog/BLIND"}})
    assert fp.ask("local").workers == 2
    assert fp.ask("local").per_worker_gb > 0
    # и то же самое для фермской стороны
    assert fp.ask("farm").workers == 2


def test_admitted_while_the_local_budget_is_fully_taken():
    """Тот самый затор: локальный потолок выбран чужими тикетами."""
    running = [_local_hog("busy", token="run_catalog/OTHER")]
    hog_workers = running[0].ask("local").workers
    assert hog_workers >= host_ceiling("local")

    # старый тикет (2 локальных воркера) в этот затор не проходит
    old = derive_footprint({"id": "old", "type": "campaign",
                            "args": {"max_workers": 2, "remote": True,
                                     "remote_max_workers": 24,
                                     "catalog_dir": "run_catalog/OLD"}})
    d_old = admit(old, running, slots=4, allow_campaign_pair=True,
                  max_remote_users=2, budgets=_BUDGETS)
    assert not d_old
    assert "local" in d_old.reason

    # тикет с нулевой локальной заявкой - проходит
    d_new = admit(derive_footprint(_remote_only_ticket()), running, slots=4,
                  allow_campaign_pair=True, max_remote_users=2,
                  budgets=_BUDGETS)
    assert d_new, d_new.reason
    assert "local" not in d_new.reason      # локальная сторона вообще не судит


def test_only_the_farm_ledger_can_refuse_it():
    """Отказ остаётся возможным - но приходит с фермы, а не из локального
    бюджета: иначе «ноль локальных» был бы способом обойти лимит."""
    fat_farm = Footprint("farmhog", token="run_catalog/FARMHOG",
                         asks={"farm": MachineAsk(60, 2.65)})
    tiny = default_budgets(local_total_gb=80.0, farm_total_gb=46.0)
    d = admit(derive_footprint(_remote_only_ticket()), [fat_farm], slots=4,
              allow_campaign_pair=True, max_remote_users=2, budgets=tiny)
    assert not d
    assert "farm" in d.reason


def test_the_zero_reaches_the_optimizer_argv():
    """Леджер мог бы пропустить тикет, а прогон всё равно занял бы машину:
    `if a.get("max_workers"):` роняло ноль по дороге в argv, и оптимизатор
    видел None - то есть пул по умолчанию."""
    argv, _cwd = task_types.build_typed_argv(
        "campaign", _remote_only_ticket()["args"])
    assert "--max-workers" in argv
    assert argv[argv.index("--max-workers") + 1] == "0"
    # тикет, который ничего не сказал, флага по-прежнему не несёт
    argv2, _ = task_types.build_typed_argv(
        "campaign", {"symbol": "EURCAD", "date_from": "2021-01-01",
                     "date_to": "2022-07-01", "n_trials": 200,
                     "catalog_dir": "run_catalog/BLIND"})
    assert "--max-workers" not in argv2


# --- (a2) менеджер целиком: слот больше не плата за локальную машину --------

class _FakeProc:
    def __init__(self, pid):
        self.pid = pid

    def poll(self):
        return None


def _daemon_with_fake_starts(qdir, monkeypatch, slots=4, pairing="full"):
    """Демон со всей его арифметикой, но без настоящих процессов.

    Проверяется НЕ admit() в отрыве, а тот путь, по которому тикет реально
    едет: _plan -> _clamp_ticket -> _start. Оба места умели воскресить ноль
    (clamp_workers пропускает машину без заявки, _clamp_ticket пишет обратно
    только то, что в allowed), и обе половины надо видеть вместе.
    """
    from python_bridge.manager.daemon import Daemon
    d = Daemon(qdir, log=lambda *a, **k: None, slots=slots, pairing=pairing)
    pids = iter(range(9000, 9100))

    def _start(t, running, clamped=None):
        d._clamp_ticket(t, running, clamped)
        p = _FakeProc(next(pids))
        d._procs[t.id] = p
        d.q.mark_running(t.id, p.pid)
        return True

    monkeypatch.setattr(d, "_start", _start)
    return d


def test_daemon_runs_a_zero_local_ticket_beside_a_full_local_box(tmp_path,
                                                                monkeypatch):
    """Тот самый затор, но целиком: локальная машина занята под потолок, а
    ферма пуста. До T-244 второй тикет ждал слота (просил 2 локальных при
    потолке 4, из которых 4 уже заняты); теперь он идёт рядом, потому что
    локальных ядер не просит вовсе."""
    from python_bridge.manager import admission as amod
    from python_bridge.manager.queue_store import QueueStore

    # ферма введена ЧИСЛОМ: замер стареет вместе с железом, арифметика - нет
    monkeypatch.setattr(amod, "measured_farm_total_gb", lambda *a, **k: 188.0)
    monkeypatch.setitem(amod._farm_total_cache, "gb", None)

    q = QueueStore(str(tmp_path / "queue"))
    common = {"symbol": "EURCAD", "date_from": "2022-06-01",
              "date_to": "2022-09-01", "n_trials": 35,
              "remote_mem_per_worker_mb": 2650}
    hog = q.add("campaign", dict(common, catalog_dir="run_catalog/T244_HOG",
                                 max_workers=host_ceiling("local"),
                                 remote=False, remote_max_workers=0)).id
    zero = q.add("campaign", dict(common, catalog_dir="run_catalog/T244_ZERO",
                                  max_workers=0, remote=True,
                                  remote_max_workers=24)).id

    d = _daemon_with_fake_starts(q.dir, monkeypatch)
    d.step()
    assert set(d._procs) == {hog, zero}, \
        "тикет без локальной заявки обязан идти при полностью занятой машине"

    # и ноль ДОЖИЛ до запуска: зажим леджера трогает только те машины, у
    # которых тикет что-то просил, - иначе намерение и факт разошлись бы
    # ровно там, где их уже не видно
    assert q.get(zero).args["max_workers"] == 0
    assert q.get(hog).args["max_workers"] == host_ceiling("local")


def test_a_normal_two_worker_ticket_still_waits_for_the_local_box(tmp_path,
                                                                  monkeypatch):
    """Отрицательный двойник: если бы затор рассосался сам по себе, тест
    выше был бы зелен и на неизменённом коде."""
    from python_bridge.manager import admission as amod
    from python_bridge.manager.queue_store import QueueStore

    monkeypatch.setattr(amod, "measured_farm_total_gb", lambda *a, **k: 188.0)
    monkeypatch.setitem(amod._farm_total_cache, "gb", None)

    q = QueueStore(str(tmp_path / "queue"))
    common = {"symbol": "EURCAD", "date_from": "2022-06-01",
              "date_to": "2022-09-01", "n_trials": 35,
              "remote_mem_per_worker_mb": 2650}
    hog = q.add("campaign", dict(common, catalog_dir="run_catalog/T244_HOG2",
                                 max_workers=host_ceiling("local"),
                                 remote=False, remote_max_workers=0)).id
    two = q.add("campaign", dict(common, catalog_dir="run_catalog/T244_TWO",
                                 max_workers=2, remote=True,
                                 remote_max_workers=24)).id

    d = _daemon_with_fake_starts(q.dir, monkeypatch)
    d.step()
    assert set(d._procs) == {hog}, \
        f"локальный потолок {host_ceiling('local')} занят целиком - тикет с " \
        f"двумя локальными воркерами ждёт, и это правильно; едет {set(d._procs)}"
    assert two not in d._procs


# --- (b) диспетчер кампании: ни одного локального процесса ------------------

def _counting_subprocess(counter):
    """Подмена модуля subprocess для планировщика: считает Popen и не даёт
    ни одному родиться. Считать процессы, а не верить обещанию - весь смысл
    этой проверки."""
    real = subprocess

    def _popen(*a, **kw):
        counter.append(a[0] if a else kw.get("args"))
        raise AssertionError("локальный процесс запущен при max_workers=0")

    return types.SimpleNamespace(Popen=_popen, DEVNULL=real.DEVNULL,
                                 TimeoutExpired=real.TimeoutExpired)


def _sleep_job(job_id, seconds=0.0):
    return Job(job_id=job_id,
               command=[PY, "-c", f"import time; time.sleep({seconds})"],
               estimated_tick_count=TICKS)


def test_zero_local_workers_starts_no_process(monkeypatch):
    import python_bridge.loadtest.scheduler as sched_mod

    started = []
    monkeypatch.setattr(sched_mod, "subprocess", _counting_subprocess(started))
    sch = AdaptiveScheduler(max_workers=0, poll_interval=0.01)
    assert sch.max_workers == 0
    assert sch.run([_sleep_job("a"), _sleep_job("b")]) == []
    assert started == []


def test_zero_local_workers_does_not_hang_on_a_live_job_source(monkeypatch):
    """Возврат, а не холостой цикл. С max_workers=0 источник заданий не
    опрашивается вовсе, поэтому «источник иссяк» никогда бы не наступило -
    кампания опрашивала бы пустой пул вечно, ничего не считая."""
    import python_bridge.loadtest.scheduler as sched_mod

    started = []
    monkeypatch.setattr(sched_mod, "subprocess", _counting_subprocess(started))
    asked = []

    def _never_dry():
        asked.append(1)
        return _sleep_job(f"j{len(asked)}")

    sch = AdaptiveScheduler(max_workers=0, poll_interval=0.01)
    assert sch.run([], job_source=_never_dry,
                   source_done=lambda: False) == []
    assert started == []
    assert asked == []              # у источника даже не спрашивали


def test_a_control_run_with_one_slot_really_does_start_a_process():
    """Отрицательный двойник: без него проверка выше зелена и на сломанном
    планировщике, который просто ничего не умеет запускать."""
    sch = AdaptiveScheduler(max_workers=1, poll_interval=0.02)
    (r,) = sch.run([Job(job_id="ok", command=[PY, "-c", "print('ok')"],
                        estimated_tick_count=TICKS)])
    assert r.returncode == 0


def test_none_keeps_the_historical_default():
    sch = AdaptiveScheduler(max_workers=None)
    assert sch.max_workers == max(1, (os.cpu_count() or 3) - 2)


def test_pool_width_is_the_farm_when_local_is_zero():
    from python_bridge.optimize_supervisor_config_fast import (
        campaign_pool_width, local_pool_width)

    assert local_pool_width(0) == 0
    assert local_pool_width(2) == 2
    assert local_pool_width(None) == max(1, (os.cpu_count() or 3) - 2)
    # ширина кампании = ферма, а не «ферма + один выдуманный локальный»
    assert campaign_pool_width(0, 24, "worker@192.0.2.40") == 24
    assert campaign_pool_width(2, 24, "worker@192.0.2.40") == 26
    assert campaign_pool_width(2, 24, None) == 2
    # делитель никогда не ноль
    assert campaign_pool_width(0, 0, None) == 1


# --- (c) walk_forward: ширина тикета ----------------------------------------

def _wf():
    import importlib.util
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(root, "scripts", "walk_forward.py")
    spec = importlib.util.spec_from_file_location("wf_t244", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_walk_forward_asks_zero_local_when_the_ticket_is_remote(monkeypatch):
    monkeypatch.delenv("NEVOD_WF_LOCAL_WIDTH", raising=False)
    wf = _wf()
    assert wf._local_width(True) == 0
    # без фермы остаётся прежнее правило - половина локального бюджета
    assert wf._local_width(False) == max(1, host_ceiling("local") // 2)


def test_env_override_wins_over_both_rules(monkeypatch):
    wf = _wf()
    monkeypatch.setenv("NEVOD_WF_LOCAL_WIDTH", "3")
    assert wf._local_width(True) == 3
    assert wf._local_width(False) == 3
    monkeypatch.setenv("NEVOD_WF_LOCAL_WIDTH", "0")
    assert wf._local_width(False) == 0
    # мусор не решает ширину молча - правило берёт своё
    monkeypatch.setenv("NEVOD_WF_LOCAL_WIDTH", "много")
    assert wf._local_width(True) == 0


def test_the_chosen_width_is_printed(monkeypatch):
    monkeypatch.delenv("NEVOD_WF_LOCAL_WIDTH", raising=False)
    wf = _wf()
    line = wf._width_line(True)
    assert "локальных воркеров 0" in line
    assert str(host_ceiling("farm")) in line
    assert "T-244" in line


# --- (d) некуда считать - отказ, а не ожидание ------------------------------

def test_zero_local_without_a_farm_refuses_loudly(tmp_path):
    from datetime import datetime

    from python_bridge.optimize_supervisor_config_fast import optimize

    with pytest.raises(SystemExit) as e:
        optimize(symbol="EURCAD",
                 date_from=datetime(2021, 1, 1), date_to=datetime(2021, 3, 1),
                 n_trials=1, catalog_dir=str(tmp_path / "cat"),
                 max_workers=0)
    msg = str(e.value)
    assert "ОТКАЗ" in msg and "--max-workers 0" in msg and "T-244" in msg


def test_zero_local_with_a_farm_but_no_remote_slots_also_refuses(tmp_path):
    from datetime import datetime

    from python_bridge.optimize_supervisor_config_fast import optimize

    with pytest.raises(SystemExit):
        optimize(symbol="EURCAD",
                 date_from=datetime(2021, 1, 1), date_to=datetime(2021, 3, 1),
                 n_trials=1, catalog_dir=str(tmp_path / "cat"),
                 max_workers=0, remote_host="worker@192.0.2.40",
                 remote_max_workers=0)


def test_clamp_divides_the_farm_by_the_override_not_the_stage(tmp_path, monkeypatch):
    """--max-remote-users 4 must size each ticket to a QUARTER of the farm,
    not the pairing stage's half - otherwise two tickets hold the ledger."""
    from dataclasses import replace as _replace
    from python_bridge.manager import daemon as dmod
    from python_bridge.fleet_policy import host_ceiling
    captured = {}

    def fake_clamp(want, running, budgets=None):
        captured["farm"] = want.ask("farm").workers
        return {}
    monkeypatch.setattr(dmod, "clamp_workers", fake_clamp)
    monkeypatch.setattr(dmod, "default_budgets", lambda: None)

    class _T:
        type = "campaign"
        id = "x"
        args = {"remote": True, "remote_max_workers": 104, "max_workers": 0}
    for override, expect in ((0, host_ceiling("farm") // 2), (4, host_ceiling("farm") // 4)):
        d = dmod.Daemon(str(tmp_path), log=lambda *a: None, slots=4, pairing="full",
                        max_remote_users=override)
        d._clamp_ticket(_T(), [])
        assert captured["farm"] == expect, (override, captured)
