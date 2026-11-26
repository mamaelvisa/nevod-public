# -*- coding: utf-8 -*-
"""Daemon v1.5: two slots, the admission ledger, adoption after a restart.

Everything here is synchronous step() driving with fake processes - the
point is the DECISIONS (who may share the machine, whose kill is worth
it, what happens to a process that outlived the daemon), not subprocess
mechanics, which tests/test_manager_daemon.py already covers for real.
"""

import os
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.manager.daemon import Daemon, PAIRING_STAGES  # noqa: E402
from python_bridge.manager.queue_store import QueueStore  # noqa: E402


@pytest.fixture(autouse=True)
def _eight_slot_local_box(monkeypatch):
    """These tests describe the admission arithmetic on the 8-slot local box
    they were written for (see the module docstring). The operator's budget
    for THIS machine is 4 (T-233, 07.09.2026) - a policy number, not the
    mechanics under test - so the tests pin the ceiling they assume."""
    from python_bridge import fleet_policy
    monkeypatch.setitem(fleet_policy.HOST_CEILING, "local", 8)


class FakeProc:
    """Popen stand-in: alive until told otherwise."""

    def __init__(self, pid=4242, rc=None):
        self.pid = pid
        self._rc = rc
        self.killed = False

    def poll(self):
        return self._rc

    def finish(self, rc=0):
        self._rc = rc


#: Ферма, против которой судит ЭТОТ файл. Введена числом, а не спрошена у
#: машины - иначе тест стареет вместе с железом и краснеет молча. Так и
#: вышло: три теста здесь стояли красными с 17.08 (апгрейд 46 -> 188 ГБ),
#: и никто не смотрел, потому что `full` гоняется не каждый день. Ровно
#: тот класс, который T-122 уже находила в трёх тестах леджера.
FARM_TOTAL_GB_UNDER_TEST = 188.0


@pytest.fixture(autouse=True)
def _farm_is_a_stated_number(monkeypatch):
    """Пришпилить объём памяти фермы для всего файла.

    Подменяется ЗАМЕР, а не бюджет: `default_budgets` импортирован в демон
    по имени, а `admit` зовёт своё - подмена одного из двух оставила бы
    второй путь на живой ssh-пробе (и на её отсутствии в CI).
    """
    from python_bridge.manager import admission as amod
    monkeypatch.setattr(amod, "measured_farm_total_gb",
                        lambda *a, **k: FARM_TOTAL_GB_UNDER_TEST)
    monkeypatch.setitem(amod._farm_total_cache, "gb", None)


@pytest.fixture()
def q(tmp_path):
    return QueueStore(str(tmp_path / "queue"))


def _campaign(q, symbol="EURCAD", workers=4, mem_mb=4500, remote=True,
              catalog=None, prio=0, remote_workers=None, **extra):
    args = {"symbol": symbol, "date_from": "2022-06-01",
            "date_to": "2023-12-01", "n_trials": 35,
            "catalog_dir": catalog or f"run_catalog/X_{symbol}",
            "max_workers": workers, "remote": remote,
            "remote_max_workers": (remote_workers if remote_workers is not None
                                   else 4) if remote else 0,
            "remote_mem_per_worker_mb": mem_mb}
    args.update(extra)
    return q.add("campaign", args, priority=prio).id


def _light(q, prio=0):
    return q.add("py_verify", {"run_id": "abc"}, priority=prio).id


def _daemon(q, slots=2, pairing="campaign", monkeypatch=None):
    d = Daemon(q.dir, log=lambda *a: None, slots=slots, pairing=pairing)
    return d


def _fake_start(d, monkeypatch, pid_seq=None):
    """Replace real process launching with FakeProc, keep the bookkeeping."""
    pids = iter(pid_seq or range(1000, 2000))
    made = {}

    def start(t, running, clamped=None):
        d._clamp_ticket(t, running, clamped)
        p = FakeProc(pid=next(pids))
        d._procs[t.id] = p
        d.q.mark_running(t.id, p.pid)
        made[t.id] = p
        return True

    monkeypatch.setattr(d, "_start", start)
    return made


# --- slots ----------------------------------------------------------------

def test_one_slot_is_exactly_v1(q, monkeypatch):
    _campaign(q, "EURCAD"); _campaign(q, "GBPUSD", catalog="run_catalog/X_G")
    d = _daemon(q, slots=1)
    _fake_start(d, monkeypatch)
    d.step()
    assert len(d._procs) == 1
    d.step()
    assert len(d._procs) == 1, "slots=1 must never open a second slot"


def test_two_light_tickets_share_the_machine(q, monkeypatch):
    _light(q); _light(q)
    d = _daemon(q, slots=2, pairing="light")
    _fake_start(d, monkeypatch)
    d.step()
    assert len(d._procs) == 2


def test_campaign_plus_light_pairs_in_stage_light(q, monkeypatch):
    _campaign(q, "EURCAD", workers=4, mem_mb=4500)
    _light(q)
    d = _daemon(q, slots=2, pairing="light")
    _fake_start(d, monkeypatch)
    d.step()
    assert len(d._procs) == 2


def test_campaign_pair_refused_in_stage_light(q, monkeypatch):
    _campaign(q, "EURCAD", catalog="run_catalog/A")
    _campaign(q, "GBPUSD", catalog="run_catalog/B")
    d = _daemon(q, slots=2, pairing="light")
    _fake_start(d, monkeypatch)
    d.step()
    assert len(d._procs) == 1


# Пара золотого класса, у которой ЛОКАЛЬНАЯ сторона не оставляет соседу
# даже одного воркера: 5 x 12 ГБ = 61.4 из 70, остаток 8.6 меньше цены
# одного слота. Ровно это и должно отказывать.
#
# ЧТО ЗДЕСЬ СТОЯЛО И ПОЧЕМУ ЭТО ВАЖНО: было 4 x 12 ГБ, и комментарий
# уверял, что «48 + 48 > 70 ГБ локального бюджета». Отказывала на самом
# деле НЕ локальная сторона - при остатке 20.9 ГБ сосед прекрасно влезал
# одним воркером, - а ФЕРМА на 46 ГБ, где второй запрос обнулялся. После
# апгрейда до 188 ГБ ферма перестала связывать, и три теста этого файла
# покраснели 17.08 молча. Тест, который проверяет одно, а объясняет
# другое, стареет вместе с железом и не говорит об этом.
_GOLD_LOCAL_WORKERS = 5
_GOLD_MEM_MB = 12288


def test_two_gold_class_campaigns_do_not_fit(q, monkeypatch):
    _campaign(q, "XAUUSD", workers=_GOLD_LOCAL_WORKERS, mem_mb=_GOLD_MEM_MB,
              catalog="run_catalog/G1")
    _campaign(q, "XAUUSD", workers=_GOLD_LOCAL_WORKERS, mem_mb=_GOLD_MEM_MB,
              catalog="run_catalog/G2")
    d = _daemon(q, slots=2, pairing="full")
    _fake_start(d, monkeypatch)
    d.step()
    assert len(d._procs) == 1, "the ledger must refuse the double booking"


def test_queue_order_is_not_jumped(q, monkeypatch):
    """A heavy ticket that does not fit must not let a lighter one behind
    it overtake: priority order is the contract, the ledger only says
    'not yet'."""
    _campaign(q, "XAUUSD", workers=_GOLD_LOCAL_WORKERS, mem_mb=_GOLD_MEM_MB,
              catalog="run_catalog/G1")
    _campaign(q, "XAUUSD", workers=_GOLD_LOCAL_WORKERS, mem_mb=_GOLD_MEM_MB,
              catalog="run_catalog/G2")
    _light(q)
    d = _daemon(q, slots=2, pairing="full")
    _fake_start(d, monkeypatch)
    d.step()
    assert len(d._procs) == 1


def test_same_campaign_token_never_pairs(q, monkeypatch):
    _campaign(q, "EURCAD", catalog="run_catalog/SAME")
    _campaign(q, "EURCAD", catalog="run_catalog/SAME")
    d = _daemon(q, slots=2, pairing="full")
    _fake_start(d, monkeypatch)
    d.step()
    assert len(d._procs) == 1, "the farm generation fence assumes one per token"


# --- disk floor -----------------------------------------------------------

def test_full_disk_blocks_starts(q, monkeypatch):
    _campaign(q, "EURCAD")
    d = _daemon(q, slots=2)
    _fake_start(d, monkeypatch)
    monkeypatch.setattr(d, "_disk_free", lambda: {"local": 1.0})
    d.step()
    assert not d._procs, "a run materializes GBs of sidecars - not on a full disk"


# --- clamping -------------------------------------------------------------

def test_second_campaign_is_clamped_to_the_remainder(q, monkeypatch):
    _campaign(q, "EURCAD", workers=4, mem_mb=12288, catalog="run_catalog/A")
    tid2 = _campaign(q, "GBPUSD", workers=8, mem_mb=4096,
                     catalog="run_catalog/B")
    d = _daemon(q, slots=2, pairing="full")
    _fake_start(d, monkeypatch)
    d.step()
    if len(d._procs) == 2:
        t2 = q.get(tid2)
        assert t2.args["max_workers"] <= 5, "must fit the ledger remainder"
        assert any("леджер сузил запрос" in e for _, e in t2.history)


# --- preemption -----------------------------------------------------------

def test_preempt_picks_the_lowest_priority_victim(q, monkeypatch):
    a = _campaign(q, "EURCAD", catalog="run_catalog/A", prio=1)
    b = _campaign(q, "GBPUSD", catalog="run_catalog/B", prio=3)
    d = _daemon(q, slots=2, pairing="full")
    made = _fake_start(d, monkeypatch)
    d.step()
    assert len(d._procs) == 2
    _campaign(q, "XAUUSD", workers=4, mem_mb=12288, catalog="run_catalog/H",
              prio=9, remote=False)      # local-only: fits once A is freed
    d.step()
    assert a not in d._procs, "the prio-1 ticket is the victim"
    assert b in d._procs, "the prio-3 ticket keeps running"
    assert made[a].killed or q.get(a).state == "paused"


def test_pointless_preemption_is_refused(q, monkeypatch):
    """Killing work and then failing admission anyway is pure loss - v1
    never had this risk because the machine emptied entirely.

    Note the ONLY case where this can happen: freeing the victim must not
    empty the machine. A lone ticket is always admitted (v1 semantics -
    a single gold campaign runs even though its declared 48 GB exceeds
    the pairing budget), so with one slot occupied a preemption always
    "pays off" by construction.
    """
    light = _light(q, prio=1)                                  # 1 x 4 GB
    heavy = _campaign(q, "GBPUSD", workers=4, mem_mb=12288,
                      catalog="run_catalog/B", prio=2, remote=False)  # 48 GB
    d = _daemon(q, slots=2, pairing="full")
    _fake_start(d, monkeypatch)
    d.step()
    assert len(d._procs) == 2, "4 + 48 <= 70, both fit"
    # challenger fits neither alongside both (52 + 48) nor alongside the
    # survivor after the cheap victim is freed (48 + 48 > 70)
    _campaign(q, "XAUUSD", workers=4, mem_mb=12288, catalog="run_catalog/H",
              prio=9, remote=False)
    d.step()
    assert light in d._procs, "no victim without a payoff"
    assert heavy in d._procs
    assert q.get(light).state == "running"


def test_non_preemptible_is_never_the_victim(q, monkeypatch):
    # NON_PREEMPTIBLE_TYPES is applied by the CLI (manager add),
    # so a ticket written straight to the store must declare it
    v = q.add("verify_mt5", {"run_id": "x"}, priority=1,
              preemptible=False).id
    d = _daemon(q, slots=2)
    _fake_start(d, monkeypatch)
    d.step()
    assert v in d._procs
    _campaign(q, "EURCAD", prio=9)
    d.step()
    assert v in d._procs, "an MT5 pass does not survive kill - never preempt it"


# --- adoption after a restart ---------------------------------------------

def test_alive_orphan_is_adopted_not_double_booked(q, monkeypatch):
    tid = _campaign(q, "EURCAD", catalog="run_catalog/ADOPT")
    q.mark_running(tid, os.getpid())        # pretend WE are the campaign
    d = _daemon(q, slots=2)
    monkeypatch.setattr(d, "_pid_matches", lambda t: True)
    d._recover_running()
    assert tid in d._procs, "a live process that outlived the daemon is ours"
    assert d._procs[tid].poll() is None


def test_dead_orphan_returns_to_the_queue(q):
    tid = _campaign(q, "EURCAD")
    q.mark_running(tid, 999999)             # certainly dead
    d = _daemon(q, slots=2)
    d._recover_running()
    assert tid not in d._procs
    assert q.get(tid).state == "queued"


def test_recycled_pid_is_not_adopted(q, monkeypatch):
    tid = _campaign(q, "EURCAD", catalog="run_catalog/UNIQUE_TOKEN")
    q.mark_running(tid, os.getpid())        # alive, but it is pytest, not us
    d = _daemon(q, slots=2)
    d._recover_running()
    assert tid not in d._procs, "identity is the cmdline, not the pid number"
    assert q.get(tid).state == "queued"


def test_adopted_footprint_blocks_further_admission(q, monkeypatch):
    tid = _campaign(q, "XAUUSD", workers=_GOLD_LOCAL_WORKERS,
                    mem_mb=_GOLD_MEM_MB, catalog="run_catalog/BIG")
    q.mark_running(tid, os.getpid())
    d = _daemon(q, slots=2, pairing="full")
    monkeypatch.setattr(d, "_pid_matches", lambda t: True)
    d._recover_running()
    _campaign(q, "XAUUSD", workers=_GOLD_LOCAL_WORKERS, mem_mb=_GOLD_MEM_MB,
              catalog="run_catalog/BIG2")
    _fake_start(d, monkeypatch)
    d.step()
    assert len(d._procs) == 1, "an adopted ticket must count in the ledger"


# --- pairing stages -------------------------------------------------------

def test_pairing_stages_are_ordered_by_permissiveness():
    assert PAIRING_STAGES["light"]["allow_campaign_pair"] is False
    assert PAIRING_STAGES["campaign"]["allow_campaign_pair"] is True
    assert PAIRING_STAGES["campaign"]["max_remote_users"] == 1
    assert PAIRING_STAGES["full"]["max_remote_users"] == 2


def test_unknown_pairing_falls_back_to_the_safest(q):
    d = Daemon(q.dir, log=lambda *a: None, slots=2, pairing="nonsense")
    assert d.pairing == "light"


# --- clamp as part of admission (live finding, 2026-08-11) ----------------

def test_oversized_candidate_is_shrunk_rather_than_refused(q, monkeypatch):
    """"local: 45.1 + 27.2 > 70.0" is not "this cannot run" - it is "this
    cannot run AT THAT SIZE". Seen on the first live 2-slot run: the second
    slot stayed permanently empty because the clamp ran only after
    admission had already said no."""
    # the live geometry of 2026-08-11 19:45: gold-class GBPJPY holding
    # 4 local x 11.3 GB + 2 remote, EURCAD asking 4 local x 8.3 + 3 remote
    _campaign(q, "GBPJPY", workers=4, mem_mb=11534, remote_workers=2,
              catalog="run_catalog/A")
    tid = _campaign(q, "EURCAD", workers=4, mem_mb=8470, remote_workers=3,
                    catalog="run_catalog/B")
    d = _daemon(q, slots=2, pairing="full")
    _fake_start(d, monkeypatch)
    d.step()
    assert len(d._procs) == 2, "the smaller ask fits and must start"
    t2 = q.get(tid)
    assert t2.args["max_workers"] < 4
    assert t2.args["remote_max_workers"] >= 1
    assert any("леджер сузил запрос" in e for _, e in t2.history)


def test_clamp_never_shrinks_a_needed_machine_to_zero(q, monkeypatch):
    """A campaign clamped to zero local workers is not a smaller campaign,
    it is a different and untested execution mode."""
    _campaign(q, "XAUUSD", workers=5, mem_mb=13312, catalog="run_catalog/BIG")
    _campaign(q, "XAUUSD", workers=4, mem_mb=13312, catalog="run_catalog/BIG2")
    d = _daemon(q, slots=2, pairing="full")
    _fake_start(d, monkeypatch)
    d.step()
    assert len(d._procs) == 1, "65 GB used leaves no room for even one 13 GB worker"


def test_clamp_does_not_bypass_a_rule_refusal(q, monkeypatch):
    """Token/pairing/exclusivity are about WHAT may run, not HOW BIG."""
    _campaign(q, "EURCAD", workers=4, mem_mb=8470, catalog="run_catalog/SAME")
    _campaign(q, "EURCAD", workers=4, mem_mb=8470, catalog="run_catalog/SAME")
    d = _daemon(q, slots=2, pairing="full")
    _fake_start(d, monkeypatch)
    d.step()
    assert len(d._procs) == 1, "same token stays refused however small the ask"


# --- the killer cleans up after the killed (incident 2026-08-12 06:34) ----

def test_campaign_token_matches_the_farm_namespace():
    from python_bridge.manager.daemon import campaign_token
    from python_bridge.manager.queue_store import Ticket

    t = Ticket(id="x", type="campaign",
               args={"catalog_dir":
                     "run_catalog/T61_XAUUSD_1M_BUY" + chr(92) + "fold3_IS"},
               priority=0, state="running", machines=["local"],
               preemptible=True, created_at=0.0)
    # the namespace observed on the farm during the incident
    assert campaign_token(t) == "T61_XAUUSD_1M_BUY_fold3_IS"


def test_no_token_for_non_campaigns():
    from python_bridge.manager.daemon import campaign_token
    from python_bridge.manager.queue_store import Ticket
    t = Ticket(id="x", type="py_verify", args={"catalog_dir": "run_catalog/A"},
               priority=0, state="running", machines=["local"],
               preemptible=True, created_at=0.0)
    assert campaign_token(t) is None


def test_killed_campaign_gets_its_farm_workers_reaped(q, monkeypatch):
    """SIGKILL does not run finally blocks, so a cancelled campaign cannot
    clean up after itself - its runner and workers ate the farm to 45 of
    46 GB and sshd stopped completing handshakes."""
    from python_bridge.manager import daemon as dmod

    tid = _campaign(q, "XAUUSD", catalog="run_catalog/T61_X/fold3_IS")
    d = _daemon(q, slots=2)
    _fake_start(d, monkeypatch)
    d.step()
    assert tid in d._procs

    sent = []
    monkeypatch.setattr(dmod.subprocess, "run",
                        lambda argv, **k: sent.append(argv) or
                        type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})())
    monkeypatch.setattr(dmod, "kill_tree", lambda pid: None)
    q.pause(tid)                       # operator cancels from the CLI
    d.step()                           # daemon notices and kills
    assert sent, "убийца обязан подчистить ферму"
    assert any("campaign_watch_T61_X_fold3_IS" in " ".join(a) for a in sent)


def test_reap_survives_an_unreachable_farm(monkeypatch):
    """The farm is often unreachable BECAUSE it was buried - the cleanup
    must report that, not raise."""
    from python_bridge.manager import daemon as dmod
    from python_bridge.manager.queue_store import Ticket

    def boom(*a, **k):
        raise OSError("ssh timed out")

    monkeypatch.setattr(dmod.subprocess, "run", boom)
    said = []
    t = Ticket(id="x", type="campaign",
               args={"catalog_dir": "run_catalog/A/fold0_IS", "remote": True},
               priority=0, state="running", machines=["local"],
               preemptible=True, created_at=0.0)
    dmod.reap_remote(t, said.append)
    assert said and "НЕ УДАЛОСЬ" in said[0]
