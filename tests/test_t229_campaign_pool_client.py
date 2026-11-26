# -*- coding: utf-8 -*-
"""T-229 п.6: кампания оптимизатора как КЛИЕНТ общего сервера заданий.

ПРОБЕЛ, из-за которого это писалось (оператор, 06.09.2026 20:00 - «вижу
недогруз»). dispatch.run_jobs стал клиентом пула 06.09, а кампании
оптимизатора (--remote-host ... --remote-max-workers N) продолжали поднимать
СВОЮ watch-сессию batch_runner: пул печатал «пространств 0», ферма несла 12
воркеров на 120 ядрах, и допуск по глобальному бюджету памяти к кампании не
применялся вовсе - ширина была литералом из командной строки.

ПОЧЕМУ ФЕЙКАМИ И БЕЗ ФЕРМЫ. Ровно по той же причине, что T-179/T-210/T-229
п.1-3: воспроизведение - и есть авария. «Пул умер посреди кампании» на живой
ферме стоит чужих кампаний, а ночью там идут кампании оператора. Фейки ведут
ту же геометрию за секунды: настоящий optimize() с подставным subprocess,
подставная ферма из tests/test_campaign_breaker_exit.py, канал с подставным
пульсом.

ЧИСЛА И СТРОКИ, КОТОРЫМИ СУДИТСЯ ПРИЁМКА:
  * пульс свежий -> ssh-сессия это `farm_pool --follow`, карточка сессии
    уехала с ценой по окну и хешем ядра, результаты забраны из <ns>_out;
  * пульса нет -> команда batch_runner СОВПАДАЕТ СО СТРОКОЙ ДО ПРАВКИ,
    символ в символ (голден-строка ниже), плюс предпусковой pkill и rm -rf;
  * NEVOD_FARM_POOL=0 -> ферму даже не спрашивают про пульс;
  * пул умер посреди кампании -> переезд на свою watch-сессию с ПЕРЕНОСОМ
    поданных заданий и уже готовых результатов (ни одного потерянного).
"""
import json
import os
import subprocess
import threading
import time
from datetime import datetime

import pytest

import python_bridge.optimize_supervisor_config_fast as of
from python_bridge import fleet_policy
from python_bridge.remote.farm_pool import HEARTBEAT_MAX_AGE_SEC
from python_bridge.remote.pool_feed import CampaignChannel

from test_campaign_breaker_exit import (_FakeCompleted, _FakeFarm,  # noqa: E402
                                        _FakeProc, _FakeSubprocess,
                                        _GOOD_PAYLOAD, _ScriptedScheduler,
                                        _no_calibration)

# T-087: стережёт подачу кампаний - прибор, на котором едет загрузка фермы.
pytestmark = pytest.mark.guard

CAMPAIGN_TIMEOUT_SEC = 25.0
HOST = "worker@203.0.113.9"
REPO = "/home/worker/setka"
POOL_ROOT = f"{REPO}/scratch/farm_pool"


# ---------------------------------------------------------------------------
# фейки: ферма с пульсом (или без) и канал на подставном subprocess
# ---------------------------------------------------------------------------
class _PoolFarm(_FakeFarm):
    """FARMNODE из test_campaign_breaker_exit, которой добавили сервер заданий.

    Отвечает на ОДНУ пробу - возраст пульса. `age=None` = «пульса нет»:
    команда печатает -1, как настоящая ветка else. Заодно ловит карточку
    сессии: она уезжает через `cat > .../NS.meta.tmp`, то есть в kwargs.
    """

    def __init__(self, payload, age=None, card_lands=True):
        super().__init__(payload)
        self.age = age
        self.card_lands = card_lands
        self.probes = 0
        self.meta = None

    def run(self, cmd, **kw):
        text = " ".join(str(c) for c in cmd) if isinstance(cmd, (list, tuple)) else str(cmd)
        if "HEARTBEAT" in text:
            self.probes += 1
            self.commands.append(text)
            return _FakeCompleted(stdout=("-1" if self.age is None
                                          else "%d" % self.age) + "\n")
        if "NS.meta.tmp" in text:
            self.commands.append(text)
            blob = kw.get("input") or b"{}"
            self.meta = json.loads(blob.decode("utf-8") if isinstance(blob, bytes) else blob)
            return _FakeCompleted("")
        if "NS.meta ]" in text:
            self.commands.append(text)
            return _FakeCompleted(stdout=("ok" if self.card_lands else "no") + "\n")
        return super().run(cmd, **kw)


def _patch(monkeypatch, ssh, watch, scheduler):
    """Всё, что иначе ушло бы в MT5, git, сеть или на ферму. НАСТОЯЩИМИ
    остаются optuna, каталог, пространство поиска и весь поток управления
    optimize() - то самое, что здесь и проверяется."""
    sub = _FakeSubprocess(ssh, watch)
    monkeypatch.setattr(of, "subprocess", sub)
    monkeypatch.setattr(of, "_remote_preflight", lambda *a, **k: True)
    monkeypatch.setattr(of, "load_mem_calibration", _no_calibration)
    monkeypatch.setattr(of, "AdaptiveScheduler", lambda **kwargs: scheduler)
    monkeypatch.setattr(of.provenance, "engine_fingerprint", lambda **k: {"engine": "test"})
    monkeypatch.setattr(of.provenance, "core_sha256", lambda: "core-test-hash")
    monkeypatch.setattr(of.mt5_feed, "connect", lambda *a, **k: None)
    monkeypatch.setattr(of.mt5_feed, "shutdown", lambda *a, **k: None)
    monkeypatch.setattr(of.mt5_feed, "representative_price", lambda *a, **k: 1.1)
    # цена слота по окну считается из ЛОКАЛЬНОГО тик-кэша, которого у теста
    # нет - фиксируем число, иначе приёмка зависела бы от содержимого диска
    monkeypatch.setattr(fleet_policy, "mem_per_worker_for", lambda *a, **k: 8600.0)
    return sub


def _run_campaign(tmp_path, monkeypatch, *, ssh, n_trials=6,
                  remote_max_workers=2):
    """Настоящий optimize() в потоке-демоне, с отказом ждать вечно."""
    watch = _FakeProc()
    sched = _ScriptedScheduler(returncode=0, payload=_GOOD_PAYLOAD)
    sub = _patch(monkeypatch, ssh, watch, sched)
    out: dict = {}

    def _go():
        try:
            out["study"], out["catalog"] = of.optimize(
                symbol="EURUSD",
                date_from=datetime(2024, 1, 1),
                date_to=datetime(2024, 3, 1),
                n_trials=n_trials,
                catalog_dir=str(tmp_path / "cat"),
                scratch_dir=str(tmp_path / "scratch"),
                max_workers=2,
                active_fields=("grid_step_base_pips_buy",),
                skip_validate=True, skip_margin_check=True, skip_dedup=True,
                remote_host=HOST, remote_repo_path=REPO,
                remote_max_workers=remote_max_workers,
                stall_timeout_min=0.0,
            )
        except BaseException as e:  # noqa: BLE001 - о нём скажут assert'ы
            out["error"] = e

    t = threading.Thread(target=_go, daemon=True, name="campaign-pool-test")
    t.start()
    t.join(timeout=CAMPAIGN_TIMEOUT_SEC)
    out.update(alive=t.is_alive(), ssh=ssh, watch=watch, sub=sub,
               scheduler=sched)
    return out


def _session_cmd(sub) -> str:
    assert sub.popen_calls, "ssh-сессия фермы не поднималась вовсе"
    return " ".join(str(c) for c in sub.popen_calls[0])


# ---------------------------------------------------------------------------
# (1) ПУЛЬС СВЕЖИЙ - КАМПАНИЯ ПОДАЁТ В ПУЛ И ЗАБИРАЕТ РЕЗУЛЬТАТЫ ОТТУДА
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def pool_run(tmp_path_factory):
    ssh = _PoolFarm(_GOOD_PAYLOAD, age=3)
    with pytest.MonkeyPatch.context() as mp:
        return _run_campaign(tmp_path_factory.mktemp("pool"), mp, ssh=ssh)


def test_a_live_pool_takes_the_campaign_feed(pool_run):
    """Главная приёмка п.6: ssh-сессия кампании - follow пула, а не свой
    batch_runner. Пока это не так, ферма считает по литералу из командной
    строки и пул видит «пространств 0»."""
    assert not pool_run["alive"], "кампания не завершилась"
    assert "error" not in pool_run, f"кампания упала: {pool_run.get('error')!r}"
    cmd = _session_cmd(pool_run["sub"])
    assert "python_bridge.remote.farm_pool --follow" in cmd, cmd
    assert f"--follow {POOL_ROOT} campaign_watch_" in cmd, cmd
    assert "batch_runner" not in cmd, cmd


def test_the_pool_namespace_is_created_never_wiped(pool_run):
    """rm -rf по чужому пулу снёс бы соседей - это убийство 04.09 этажом
    выше. Каталог кампании СОЗДАЁТСЯ; всё, что вычищается потом, - только
    её собственное пространство имён."""
    cmds = pool_run["ssh"].commands
    assert any(f"mkdir -p {POOL_ROOT}/campaign_watch_" in c for c in cmds), cmds
    ns = _session_cmd(pool_run["sub"]).split()[-1]
    for c in [x for x in cmds if "rm -rf" in x]:
        assert ns in c, f"rm -rf мимо своего пространства имён: {c}"


def test_the_session_card_carries_the_window_price_and_the_core(pool_run):
    """Цена слота ПО ОКНУ и приколотое ядро - две вещи, без которых общий
    сервер вредит вместо пользы.

    Цена: бюджет пула ГЛОБАЛЬНЫЙ, и четырёхлетняя нога FX (8600-9100 МБ по
    картам 05.09), объявленная плоской частной ценой 2714 МБ, пустила бы
    втрое больше воркеров, чем влезает, - своп получила бы вся ферма (риск
    №1 из отчёта T-229 п.1-3). Ядро: сервер поднят чужим процессом с чужим
    окружением, и без хеша в карточке воркеры считали бы на любом ядре.
    """
    meta = pool_run["ssh"].meta
    assert meta is not None, "карточка сессии не уехала на ферму"
    assert meta["mem_per_worker_mb"] == 8600.0, meta
    assert meta["expect_core"] == "core-test-hash", meta
    assert meta["symbol"] == "EURUSD", meta
    assert meta["date_from"] == "2024-01-01" and meta["date_to"] == "2024-03-01", meta
    assert meta["lease_timeout_sec"] == 300.0 and meta["job_timeout"] > 0, meta
    # --remote-max-workers едет как ПОТОЛОК ширины кампании (см. п.5 ниже)
    assert meta["max_running"] == 2, meta
    assert "--cache-dir" in meta["worker_flags"], meta
    assert "--reference-deposit" in meta["worker_flags"], meta


def test_results_come_back_from_the_namespace_out_dir(pool_run):
    """Забор результатов не меняется: тот же ls, тот же tar, только каталог
    теперь <ns>_out под пулом. Испытания обязаны быть РАССКАЗАНЫ."""
    ns = _session_cmd(pool_run["sub"]).split()[-1]
    cmds = pool_run["ssh"].commands
    assert any(f"ls {POOL_ROOT}/{ns}_out" in c for c in cmds), cmds
    assert pool_run["ssh"].published, "в пул не ушло ни одного конфига"
    study = pool_run["study"]
    n_done = len([t for t in study.trials if t.state.name == "COMPLETE"])
    assert n_done == 6, f"рассказано {n_done} из 6"
    assert study.user_attrs.get("abort_reason") is None


def test_the_pool_is_asked_exactly_once_at_launch(pool_run):
    """Проба - один ssh на кампанию, как у run_jobs. Опрос пула в цикле
    поллера превратил бы клиента в источник тех самых логинов, из-за
    которых batch_runner вообще появился (2026-07-09)."""
    assert pool_run["ssh"].probes == 1, pool_run["ssh"].probes


# ---------------------------------------------------------------------------
# (2) ПУЛЬСА НЕТ - СЕГОДНЯШНИЙ ПУТЬ, СТРОКА В СТРОКУ
# ---------------------------------------------------------------------------
def test_without_a_pulse_the_campaign_runs_todays_path(tmp_path, monkeypatch):
    """ГЛАВНОЕ ОБЕЩАНИЕ: нет пула - нет и разницы.

    Голден-строка собрана по формуле, которая стояла в коде ДО правки
    (batch_runner + частная цена слота + аренда), поэтому любая тихая
    перестановка флагов краснеет здесь, а не на ферме в три часа ночи.
    """
    ssh = _PoolFarm(_GOOD_PAYLOAD, age=None)
    out = _run_campaign(tmp_path, monkeypatch, ssh=ssh, remote_max_workers=1)
    assert "error" not in out, f"кампания упала: {out.get('error')!r}"
    token = of._campaign_token(str(tmp_path / "cat"))
    cfg = f"{REPO}/scratch/campaign_watch_{token}"
    job_to = of.trial_timeout_sec(("2024-01-01", "2024-03-01"), 10000.0)
    mem = fleet_policy.farm_slot_gb() * 1024.0
    flags = ("--reference-deposit 10000.0 --grace-period-days 21 "
             "--direction both --delay-min-ms 50 --delay-max-ms 200")
    expected = (
        f"cd {REPO} && python3 -m python_bridge.remote.batch_runner "
        f"{cfg} {cfg}_out EURUSD 2024-01-01 2024-03-01 "
        f"--max-workers 1 --python python3 --watch "
        f"--job-timeout {job_to} --mem-per-worker-mb {mem:.0f} "
        f"--lease-timeout-sec 300 {flags} --cache-dir {REPO}/tick_cache"
    )
    got = _session_cmd(out["sub"])
    # ssh несёт свои базовые аргументы (identity, BatchMode, ConnectTimeout) -
    # сверяется ХВОСТ, то есть ровно та команда, которую кампания строила до
    # правки, и адрес фермы перед ней
    assert got.endswith(f" {HOST} {expected}"), \
        f"\nЖДАЛИ хвост: {HOST} {expected}\nПОЛУЧИЛИ: {got}"
    assert any(f"pkill -9 -f 'campaign_watch_{token}[/_ ]'" in c
               for c in ssh.commands), ssh.commands
    assert any(f"rm -rf {cfg} {cfg}_out" in c for c in ssh.commands), ssh.commands
    assert ssh.meta is None, "частная сессия не должна слать карточку пула"


def test_a_card_that_did_not_land_is_not_a_pool_client(tmp_path, monkeypatch):
    """Сервер регистрирует пространство имён, только когда прочитал NS.meta.
    Потеряй карточку плохой шелл или полный диск - кампания писала бы задания
    в каталог, который никто не сканирует. Это тот же тихий недогруз («пул
    видит пространств 0»), ради которого весь пункт и делается, поэтому
    посадка карточки ПРОВЕРЯЕТСЯ, а не предполагается."""
    ssh = _PoolFarm(_GOOD_PAYLOAD, age=2, card_lands=False)
    out = _run_campaign(tmp_path, monkeypatch, ssh=ssh, remote_max_workers=1)
    assert "error" not in out, f"кампания упала: {out.get('error')!r}"
    cmd = _session_cmd(out["sub"])
    assert "batch_runner" in cmd and "farm_pool" not in cmd, cmd
    token = of._campaign_token(str(tmp_path / "cat"))
    assert any(f"rm -rf {REPO}/scratch/campaign_watch_{token} " in c
               for c in ssh.commands), "частный воркспейс не подготовлен"


def test_a_stale_pulse_is_not_a_live_pool(tmp_path, monkeypatch):
    """Протухший пульс - мёртвый сервер, а не «наверное, жив». Подать в
    каталог, который никто не читает, значит потерять всю кампанию тихо."""
    ssh = _PoolFarm(_GOOD_PAYLOAD, age=int(HEARTBEAT_MAX_AGE_SEC) + 30)
    out = _run_campaign(tmp_path, monkeypatch, ssh=ssh, remote_max_workers=1)
    assert "batch_runner" in _session_cmd(out["sub"])


# ---------------------------------------------------------------------------
# (3) ВЫКЛЮЧАТЕЛЬ ОПЕРАТОРА
# ---------------------------------------------------------------------------
def test_the_kill_switch_returns_the_campaign_to_todays_path(tmp_path, monkeypatch):
    """NEVOD_FARM_POOL=0 - цена, за которую пул вообще может быть поведением
    по умолчанию: откат в три часа ночи стоит одну переменную окружения."""
    from python_bridge import dispatch
    monkeypatch.setenv(dispatch.POOL_ENV, "0")
    ssh = _PoolFarm(_GOOD_PAYLOAD, age=1)
    out = _run_campaign(tmp_path, monkeypatch, ssh=ssh, remote_max_workers=1)
    assert "batch_runner" in _session_cmd(out["sub"])
    assert ssh.probes == 0, "выключенный пул не должен даже спрашивать ферму"


# ---------------------------------------------------------------------------
# (4) ПУЛ УМЕР ПОСРЕДИ КАМПАНИИ - ВОЗВРАТ НА СВОЮ WATCH-СЕССИЮ
# ---------------------------------------------------------------------------
class _Sp:
    """subprocess для канала: записывает команды, отвечает нужным пульсом."""

    DEVNULL = subprocess.DEVNULL
    STDOUT = subprocess.STDOUT
    PIPE = subprocess.PIPE
    TimeoutExpired = subprocess.TimeoutExpired
    CalledProcessError = subprocess.CalledProcessError

    def __init__(self, age=None):
        self.age = age
        self.commands: list[str] = []
        self.popen_calls: list[str] = []
        self.meta = None

    def run(self, cmd, **kw):
        text = " ".join(str(c) for c in cmd)
        self.commands.append(text)
        if "HEARTBEAT" in text:
            return _FakeCompleted(stdout=("-1" if self.age is None
                                          else "%d" % self.age) + "\n")
        if "NS.meta.tmp" in text:
            blob = kw.get("input") or b"{}"
            self.meta = json.loads(blob.decode("utf-8"))
        if "NS.meta ]" in text:
            return _FakeCompleted(stdout="ok\n")
        return _FakeCompleted("")

    def Popen(self, cmd, **kw):  # noqa: N802 - зеркалит subprocess.Popen
        self.popen_calls.append(" ".join(str(c) for c in cmd))
        return _FakeProc()

    def saw(self, needle):
        return [c for c in self.commands if needle in c]


def _channel(sp, **kw):
    opts = dict(ssh_cmd=["ssh", HOST], host=HOST, repo_path=REPO,
                python="python3", campaign_token="T42_EURUSD_fold3_IS",
                symbol="EURUSD", date_from="2024-01-01", date_to="2024-03-01",
                worker_flags=["--direction", "both"],
                cache_dir=f"{REPO}/tick_cache", max_workers=12,
                mem_per_worker_mb=2714.0, pool_mem_per_worker_mb=8600.0,
                job_timeout=1800, lease_timeout=300.0,
                expect_core="core-test-hash", sp=sp)
    opts.update(kw)
    return CampaignChannel(**opts)


def test_a_pool_that_dies_mid_campaign_returns_the_work_to_a_watch_session():
    """НИЖНЯЯ ГРАНИЦА (T-179 п.2 на уровне кампании): сервер умер - кампания
    продолжается своей watch-сессией, и УЖЕ ПОДАННЫЕ задания едут с ней.

    Потерять их нельзя: кампания ждёт ровно эти run_id, семплер их больше не
    выдаст, а результаты, которые сервер успел написать, поллер ещё не забрал.
    Один cp на ферме дешевле любого повторного счёта.
    """
    sp = _Sp(age=2)
    planted = []
    ch = _channel(sp)
    ch.on_reopen = lambda: planted.append(1)
    ch.open()
    pool_cfg = ch.cfg_dir
    assert pool_cfg.startswith(POOL_ROOT + "/campaign_watch_T42_EURUSD_fold3_IS_")

    sp.age = None                      # сервер заданий умер
    proc = ch.restart(_FakeProc(), None)
    assert proc is not None
    assert ch.demoted is True
    assert ch.cfg_dir == f"{REPO}/scratch/campaign_watch_T42_EURUSD_fold3_IS"
    assert ch.out_dir == ch.cfg_dir + "_out"
    carried = sp.saw("cp ")
    assert carried and pool_cfg in carried[0] and ch.cfg_dir in carried[0], carried
    assert f"cp {pool_cfg}_out/*.result.json {ch.out_dir}/" in carried[0], carried
    assert "batch_runner" in sp.popen_calls[-1], sp.popen_calls
    assert planted, "аренда не посажена в новый каталог до первого опроса"


def test_a_live_pool_only_restarts_the_follower():
    """Сервер жив, а follow умер - поднимаем follow заново и НЕ трогаем
    batch_runner: слепой `pkill -f batch_runner` на общей ферме снёс бы
    частные сессии соседей, то есть чужую кампанию."""
    sp = _Sp(age=2)
    ch = _channel(sp)
    ch.open()
    before = ch.cfg_dir
    ch.restart(_FakeProc(), None)
    assert ch.cfg_dir == before and ch.demoted is False
    assert not sp.saw("pkill -f batch_runner"), sp.commands
    assert "farm_pool --follow" in sp.popen_calls[-1]


def test_a_reaped_namespace_also_comes_home():
    """Сервер ЖИВ, но снял наше пространство имён (аренда просрочена - наш
    процесс замер дольше lease_timeout_sec). Поднимать follow в каталог с
    маркером DEAD бессмысленно: он выходит с кодом 3 бесконечно, и снаружи
    это выглядит как зависание. Ответ тот же, что на мёртвый пул."""
    class _Reaped(_Sp):
        def run(self, cmd, **kw):
            text = " ".join(str(c) for c in cmd)
            if "/DEAD ]" in text:
                self.commands.append(text)
                return _FakeCompleted(stdout="dead\n")
            return super().run(cmd, **kw)

    sp = _Reaped(age=2)
    ch = _channel(sp)
    ch.open()
    ch.restart(_FakeProc(), None)
    assert ch.demoted is True
    assert ch.cfg_dir == f"{REPO}/scratch/campaign_watch_T42_EURUSD_fold3_IS"
    assert "batch_runner" in sp.popen_calls[-1]


def test_the_private_path_restart_is_unchanged():
    """Без пула перезапуск обязан остаться сегодняшним: kill, pkill -f
    batch_runner, новая сессия."""
    sp = _Sp(age=None)
    ch = _channel(sp)
    ch.open()
    ch.restart(_FakeProc(), None)
    assert sp.saw("pkill -f batch_runner"), sp.commands
    assert "batch_runner" in sp.popen_calls[-1]
    assert ch.demoted is False


def test_the_pool_liveness_question_is_the_pulse_not_a_neighbours_runner():
    """На пуле «жив ли счёт» - это ПУЛЬС СЕРВЕРА. Спроси мы pgrep batch_runner,
    как на частном пути, чужой раннер соседа отвечал бы «жив» за наш мёртвый
    пул, и кампания висела бы до таймаута канала."""
    sp = _Sp(age=2)
    ch = _channel(sp)
    ch.open()
    assert ch.session_alive() is True
    sp.age = int(HEARTBEAT_MAX_AGE_SEC) + 5
    assert ch.session_alive() is False
    sp.age = None
    assert ch.session_alive() is False
    assert not any("pgrep" in c for c in sp.commands), sp.commands


def test_the_pool_namespace_is_unique_per_run():
    """Токен кампании один и тот же у резюма, а сервер помечает законченное
    пространство имён маркером CLOSED и больше в него не смотрит. Совпади
    имена - кампания кормила бы каталог, который никто не читает: тихий
    простой, самый дорогой класс отказов в этом проекте."""
    a, b = _channel(_Sp(age=1)), _channel(_Sp(age=1))
    a.open()
    b.open()
    assert a.ns != b.ns, (a.ns, b.ns)
    assert a.ns.startswith("campaign_watch_T42_EURUSD_fold3_IS_")
    assert b.ns.startswith("campaign_watch_T42_EURUSD_fold3_IS_")


def test_the_kill_switch_reaches_the_channel(monkeypatch):
    from python_bridge import dispatch
    monkeypatch.setenv(dispatch.POOL_ENV, "0")
    sp = _Sp(age=1)
    ch = _channel(sp)
    ch.open()
    assert ch.pool_dir is None
    assert not any("HEARTBEAT" in c for c in sp.commands), sp.commands
    assert "batch_runner" in ch.session_command()


# ---------------------------------------------------------------------------
# (5) --remote-max-workers НА ПУЛЕ - ЭТО ПОТОЛОК ШИРИНЫ, А НЕ РАЗМЕР СЕССИИ
# ---------------------------------------------------------------------------
def _ns_with_cap(pool_dir, ns, n_jobs, max_running):
    d = os.path.join(pool_dir, ns)
    os.makedirs(d, exist_ok=True)
    meta = {"symbol": "EURUSD", "date_from": "2024-01-01", "date_to": "2024-03-01",
            "worker_flags": [], "python": "py", "mem_per_worker_mb": 1000.0,
            "job_timeout": 60, "priority": 0, "lease_timeout_sec": 0.0}
    if max_running:
        meta["max_running"] = max_running
    with open(os.path.join(d, "NS.meta"), "w", encoding="utf-8") as f:
        json.dump(meta, f)
    for i in range(n_jobs):
        with open(os.path.join(d, "j%d.json" % i), "w", encoding="utf-8") as f:
            json.dump({"n": i}, f)
    return d


def _blocking_runner(gate, live, peak):
    lock = threading.Lock()

    def run(pool, ns, job):
        with lock:
            live[0] += 1
            peak[0] = max(peak[0], live[0])
        gate.wait(5.0)
        pool.write_result(ns, job, {"ok": 1})
        with lock:
            live[0] -= 1
        return {"ok": True, "secs": 0.1}
    return run


def _big_box():
    return {"total_mb": 188 * 1024.0, "avail_mb": 150 * 1024.0,
            "ncpu": 120, "busy_cores": 0.0}


def _big_disk(path):
    """Свободное место ФИКСИРУЕМ, как в test_t229_farm_pool._disk (10.09).

    27.09.2026: три теста этого файла покраснели на машине, где на C: осталось 19 ГБ
    при резерве пула в 20 ГБ: пул честно ждал диск и не пускал ни одного задания, а
    тесты про ширину кампании отвечали на вопрос о свободном месте. Память им
    подавалась явно (_big_box), диск - нет, и лекарство 10.09 до этого файла не дошло."""
    return {"free_mb": 400 * 1024.0, "total_mb": 800 * 1024.0}


def _run_pool_with_cap(tmp_path, max_running, cycles=6):
    from python_bridge.remote.farm_pool import FarmPool
    pool_dir = str(tmp_path / "farm_pool")
    os.makedirs(pool_dir, exist_ok=True)
    _ns_with_cap(pool_dir, "campaign_watch_T42_1234_ab12", 8, max_running)
    gate, live, peak = threading.Event(), [0], [0]
    pool = FarmPool(pool_dir, ceiling=32, sampler=_big_box, disk_sampler=_big_disk,
                    runner=_blocking_runner(gate, live, peak), log=lambda m: None)
    try:
        for _ in range(cycles):
            pool.cycle()
            time.sleep(0.05)
        running = len(pool.futures)
    finally:
        gate.set()
        for _ in range(20):
            pool.reap()
            time.sleep(0.02)
    return running, peak[0]


def test_the_pool_honours_the_campaigns_declared_width(tmp_path):
    """Ширина кампании становится ПОТОЛКОМ на сервере, а не только в подаче.

    Задел подачи (max_workers + FARM_FEED_AHEAD в полёте) держит в очереди на
    четыре задания больше, чем просил оператор; на частном пути эти четыре
    ЖДУТ в очереди batch_runner, а общий сервер без потолка пустил бы их
    считать - и `--remote-max-workers 12` тихо стало бы 16.
    """
    running, peak = _run_pool_with_cap(tmp_path, max_running=2)
    assert running == 2, running
    assert peak <= 2, peak


def test_without_a_declared_width_nothing_changes(tmp_path):
    """Фальсифицируемость: без max_running сервер пускает больше двух - то
    есть предыдущий тест меряет ПОТОЛОК, а не медленный фейк."""
    running, peak = _run_pool_with_cap(tmp_path, max_running=0)
    assert running > 2, running
    assert peak > 2, peak


def test_a_capped_namespace_never_freezes_the_farm(tmp_path):
    """Потолок клиента - это ПРОПУСК задания, а не блокировка головы очереди.

    Считай сервер такой отказ головным, он через head_reserve_sec включил бы
    анти-голодание («новых допусков нет, пока не освободится место») - и
    кампания с 200 заданиями и шириной 12 заморозила бы ВСЮ ферму. Здесь
    соседнее пространство имён обязано продолжать считать.
    """
    from python_bridge.remote.farm_pool import FarmPool
    pool_dir = str(tmp_path / "farm_pool")
    os.makedirs(pool_dir, exist_ok=True)
    _ns_with_cap(pool_dir, "campaign_watch_T42_1_a", 8, 1)
    _ns_with_cap(pool_dir, "wf_leg_2_b", 3, 0)
    gate, live, peak = threading.Event(), [0], [0]
    lines = []
    pool = FarmPool(pool_dir, ceiling=32, sampler=_big_box, disk_sampler=_big_disk,
                    runner=_blocking_runner(gate, live, peak),
                    head_reserve_sec=0.01, log=lines.append)
    try:
        for _ in range(8):
            pool.cycle()
            time.sleep(0.05)
        by_ns = {}
        for j in pool.futures.values():
            by_ns[j.ns] = by_ns.get(j.ns, 0) + 1
    finally:
        gate.set()
        for _ in range(20):
            pool.reap()
            time.sleep(0.02)
    assert by_ns.get("campaign_watch_T42_1_a") == 1, by_ns
    assert by_ns.get("wf_leg_2_b", 0) == 3, by_ns
    assert not any(ln.startswith("БРОНЬ:") for ln in lines), lines
