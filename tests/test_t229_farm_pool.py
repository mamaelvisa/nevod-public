# -*- coding: utf-8 -*-
"""T-229: одна очередь заданий на всех, и добор работы, когда её никто не подаёт.

ЧТО ЗДЕСЬ СТЕРЕЖЁТСЯ, и почему фейками. Дефект структурный: подача принадлежит
драйверам, и каждый решает сам, сколько подать - лесенка 8 слотов, профиль по
ноге, суды последовательно. Ферма при этом стоит на 3-8 воркерах из ~20
(замер оператора 06.09). Лечение - ОДИН сервер заданий, которому подают все, и
ДОБОР фоновой работы, когда своей нет.

Проверить это прогоном нельзя ровно по той же причине, что T-210 и T-179:
воспроизведение - и есть авария. Два клиента на одном сервере, умерший клиент,
пустая ферма при полном реестре - каждая из этих картинок на живой ферме стоит
чужих кампаний. Фейки ведут ту же геометрию за секунды: сервер с подставным
пуском воркера и подставным замером железа, клиент с фейковым ssh из
tests/test_dispatch_isolation.py, реестр во временном каталоге.

ЧИСЛА, КОТОРЫМИ СУДИТСЯ ПРИЁМКА: результаты трёх подателей лежат в ТРЁХ
каталогах (п.1), порядок допуска убывает по цене ПОПЕРЁК пространств (п.1),
без пульса клиент идёт сегодняшним путём байт в байт (п.2), добор срабатывает
не раньше порога и ровно один раз (п.3).
"""
import json
import os
import sys
import threading
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.join(ROOT, "scripts") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "scripts"))

from python_bridge import dispatch                               # noqa: E402
from python_bridge.dispatch import RemoteSpec, run_jobs          # noqa: E402
from python_bridge.remote import farm_pool                       # noqa: E402
from python_bridge.remote.farm_pool import FarmPool              # noqa: E402
from test_dispatch_isolation import _FakeCompleted, _FakeFarm    # noqa: E402

# T-087: стережёт подачу - прибор, на котором едет загрузка всей фермы.
pytestmark = pytest.mark.guard

PAYLOAD = {"metrics": {"net_profit": 1234.0}, "trades": 7}


# ---------------------------------------------------------------------------
# фейки сервера: железо без psutil, воркер без воркера
# ---------------------------------------------------------------------------
def _sampler(total_gb=188.0, avail_gb=150.0, ncpu=120, busy=0.0):
    return lambda: {"total_mb": total_gb * 1024.0, "avail_mb": avail_gb * 1024.0,
                    "ncpu": ncpu, "busy_cores": busy}


def _disk(free_gb=400.0):
    """Свободное место ФИКСИРУЕМ.

    10.09.2026: тест «два подателя делят одну очередь» покраснел на машине, где на
    томе оставалось 22.7 ГБ: золотому окну нужно 2.8 ГБ, а бюджет пула это свободное
    место МИНУС резерв в 20 ГБ, и задание встало в ожидание диска. Проверка при этом
    называлась «делят ли клиенты очередь» - то есть прибор молча отвечал на другой
    вопрос, тот самый класс, за который платил T-091. Диск здесь такой же вход, как
    память и число ядер, и он обязан быть подан явно."""
    return lambda path: {"free_mb": free_gb * 1024.0, "total_mb": free_gb * 2048.0}


def _runner(order):
    """Подставной пуск воркера: пишет результат и запоминает, что запускали."""
    def run(pool, ns, job):
        pool.write_result(ns, job, dict(PAYLOAD, ns=ns.name))
        order.append((ns.name, job.name))
        return {"ok": True, "secs": 1.0}
    return run


def _client_writes(pool_dir, ns, jobs, symbol="EURUSD", priority=0,
                   mem_mb=3000.0, lease=0.0):
    """То, что делает dispatch: карточка сессии, потом файлы заданий."""
    d = os.path.join(pool_dir, ns)
    os.makedirs(d, exist_ok=True)
    meta = {"symbol": symbol, "date_from": "2025-01-01", "date_to": "2025-06-01",
            "worker_flags": [], "python": "py", "mem_per_worker_mb": mem_mb,
            "job_timeout": 60, "priority": priority, "expect_core": "hash",
            "lease_timeout_sec": lease}
    with open(os.path.join(d, "NS.meta"), "w", encoding="utf-8") as f:
        json.dump(meta, f)
    for key, cost in jobs:
        with open(os.path.join(d, key + ".json"), "w", encoding="utf-8") as f:
            json.dump({"n": key, "__cost__": cost}, f)
    return d


def _spin(pool, turns=40, pause=0.02):
    for _ in range(turns):
        pool.cycle()
        time.sleep(pause)


def _admissions(lines):
    """Порядок допусков, вытащенный из журнала сервера: он единственный
    детерминирован (сам пуск идёт в потоках и финиширует как придётся)."""
    out = []
    for ln in lines:
        if ln.startswith("ДОПУСК: "):
            out.append(ln.split()[1])          # "<ns>/<name>.json"
    return out


# ---------------------------------------------------------------------------
# (a) ДВА КЛИЕНТА В ОДНОЙ ОЧЕРЕДИ, РЕЗУЛЬТАТЫ - В СВОИ КАТАЛОГИ
# ---------------------------------------------------------------------------
def test_two_clients_share_one_queue_and_get_their_own_results(tmp_path):
    """Главная приёмка п.1: один сервер, два подателя, два каталога выдачи.

    Ошибиться тут можно тихо и страшно: результат чужого пространства имён,
    попавший в мой `_out`, это карточка с чужим символом - ровно тот класс
    «неверное число, а не падение», за который платил T-210.
    """
    pool_dir = str(tmp_path / "farm_pool")
    os.makedirs(pool_dir)
    _client_writes(pool_dir, "wf_EURCAD_1", [("a0", 10.0), ("a1", 5.0)],
                   symbol="EURCAD")
    _client_writes(pool_dir, "rm_XAUUSD_2", [("b0", 7.0)], symbol="XAUUSD")
    order, lines = [], []
    pool = FarmPool(pool_dir, disk_sampler=_disk(), ceiling=8, sampler=_sampler(),
                    runner=_runner(order), log=lines.append)
    _spin(pool)

    a_out = os.path.join(pool_dir, "wf_EURCAD_1_out")
    b_out = os.path.join(pool_dir, "rm_XAUUSD_2_out")
    assert sorted(f for f in os.listdir(a_out) if f.endswith(".result.json")) \
        == ["a0.result.json", "a1.result.json"], os.listdir(a_out)
    assert [f for f in os.listdir(b_out) if f.endswith(".result.json")] \
        == ["b0.result.json"], os.listdir(b_out)
    # и в каждом результате - СВОЁ пространство имён, а не соседское
    for out, ns in ((a_out, "wf_EURCAD_1"), (b_out, "rm_XAUUSD_2")):
        for fn in os.listdir(out):
            if fn.endswith(".result.json"):
                assert json.load(open(os.path.join(out, fn),
                                      encoding="utf-8"))["ns"] == ns, (out, fn)
    assert pool.done_total == 3, lines
    # строка допуска на КАЖДОЕ решение - без неё разбор недогруза снова
    # становится ручным обходом
    assert len(_admissions(lines)) == 3, lines


def test_progress_lines_are_batch_runner_format(tmp_path):
    """Клиент разбирает stdout РЕГУЛЯРКОЙ, которая уже написана.

    `done_re` в dispatch ждёт '[batch] N ok <name>.json ' с пробелом после
    .json. Сервер, который напечатает свой формат, сломает подачу молча:
    задания уйдут, а «готово» никогда не придёт - и клиент решит, что канал
    умер, с полной пачкой в полёте.
    """
    pool_dir = str(tmp_path / "farm_pool")
    _client_writes(pool_dir, "ns1", [("j0", 1.0)])
    pool = FarmPool(pool_dir, disk_sampler=_disk(), ceiling=4, sampler=_sampler(), runner=_runner([]),
                    log=lambda m: None)
    _spin(pool, turns=10)
    log = open(os.path.join(pool_dir, "ns1_out", "progress.log"),
               encoding="utf-8").read()
    assert dispatch.re.search(r"\[batch\] \d+ (ok|FAIL) (\S+?)\.json ", log), log


# ---------------------------------------------------------------------------
# (b) LPT ПОПЕРЁК ПРОСТРАНСТВ ИМЁН
# ---------------------------------------------------------------------------
def test_lpt_orders_admission_across_namespaces(tmp_path):
    """Самая длинная нога идёт первой, чьей бы она ни была.

    В этом и разница между одной очередью и пятью: LPT внутри драйвера
    (T-226 п.1) не может знать, что у соседа лежит нога вдвое длиннее. Хвост
    кампании - это всегда чья-то длинная нога, стартовавшая последней.
    """
    pool_dir = str(tmp_path / "farm_pool")
    _client_writes(pool_dir, "nsA", [("a_short", 10.0), ("a_long", 900.0)])
    _client_writes(pool_dir, "nsB", [("b_mid", 300.0), ("b_huge", 3600.0)])
    lines = []
    pool = FarmPool(pool_dir, disk_sampler=_disk(), ceiling=8, sampler=_sampler(),
                    runner=_runner([]), log=lines.append)
    _spin(pool)
    assert _admissions(lines) == ["nsB/b_huge.json", "nsA/a_long.json",
                                  "nsB/b_mid.json", "nsA/a_short.json"], lines


def test_priority_beats_cost_so_background_work_yields(tmp_path):
    """Приоритет - выше цены: фоновая работа не должна оттеснять кампанию
    только потому, что она длиннее. Без этого добор (п.3) превратился бы в
    способ занять ферму мимо очереди."""
    pool_dir = str(tmp_path / "farm_pool")
    _client_writes(pool_dir, "bg", [("big", 9999.0)], priority=0)
    _client_writes(pool_dir, "live", [("small", 1.0)], priority=5)
    lines = []
    pool = FarmPool(pool_dir, disk_sampler=_disk(), ceiling=8, sampler=_sampler(),
                    runner=_runner([]), log=lines.append)
    _spin(pool)
    assert _admissions(lines)[0] == "live/small.json", lines


def test_the_memory_budget_is_global_not_a_slot_count(tmp_path):
    """Восемь слотов и 40 ГБ памяти при цене 8.6 ГБ - это НЕ восемь воркеров.

    Ровно этим T-212 и заплатил: 26 воркеров, объявивших по 3000 МБ, съели
    188 ГБ, дали 8 ГБ свопа и НОЛЬ результатов за 40 минут. Счёт слотов
    такого не ловит - ловит бюджет.
    """
    pool_dir = str(tmp_path / "farm_pool")
    _client_writes(pool_dir, "fx", [("j%d" % i, 100.0 - i) for i in range(8)],
                   mem_mb=8600.0)
    lines = []
    # СНИМАЕТСЯ В finally, ВСЕГДА. Воркеры пула живут в непотоке-демоне: если
    # assert упадёт раньше, чем их отпустят, они крутятся вечно, и pytest
    # виснет на выходе, а не краснеет. Один раз уже так и вышло.
    release = threading.Event()

    def never_finishes(pool, ns, job):
        release.wait(20.0)
        return {"ok": True, "secs": 0.0}

    pool = FarmPool(pool_dir, disk_sampler=_disk(), ceiling=8,
                    sampler=_sampler(total_gb=40.0, avail_gb=40.0),
                    runner=never_finishes, log=lines.append)
    # ОДИН ТЕСТ - ОДНО ПРАВИЛО (10.09.2026). С 10.09 пул ещё и разводит РОЖДЕНИЯ во
    # времени (START_BURST_MAX за START_BURST_SEC), и в этом тесте все циклы
    # укладываются в окно рождения - тогда он мерил бы разводку, а не бюджет памяти,
    # ради которого написан. Разводку проверяет tests/test_t268_start_burst.py.
    old_burst = farm_pool.START_BURST_MAX
    farm_pool.START_BURST_MAX = 999
    try:
        for _ in range(12):
            pool.cycle()
            time.sleep(0.02)
        # ЧИСЛО СЧИТАЕТСЯ ИЗ ДОЛИ, А НЕ ВПИСАНО РУКОЙ (10.09.2026): доля менялась
        # с 0.85 на 0.64, чтобы бюджет пула совпал с потолком группы воркеров, и
        # тест покраснел на числе 4, хотя правило «бюджет, а не слоты» не менялось.
        # Тест обязан проверять ПРАВИЛО, иначе он охраняет константу.
        expect = int(40.0 * 1024 * farm_pool.MEM_FRACTION // 8600.0)
        assert 0 < expect < 8, "проверка бессмысленна, если бюджет пускает все слоты"
        assert len(pool.futures) == expect, (len(pool.futures), expect, lines)
        assert any("ОЖИДАНИЕ" in ln for ln in lines), lines
    finally:
        farm_pool.START_BURST_MAX = old_burst
        release.set()


def test_a_dead_client_is_reaped_and_its_jobs_dropped(tmp_path):
    """Клиент умер - его аренда протухла, и его задания больше не наши.

    Без этого сервер доедал бы работу процесса, которого нет: результаты
    писались бы в каталог, откуда их никто не заберёт, занимая слоты у живых.
    Тот же механизм, что LEASE у batch_runner, только решает СЕРВЕР.
    """
    pool_dir = str(tmp_path / "farm_pool")
    d = _client_writes(pool_dir, "gone", [("j0", 1.0), ("j1", 1.0)], lease=30.0)
    open(os.path.join(d, "LEASE"), "w").close()
    lines = []
    t = [time.time()]
    pool = FarmPool(pool_dir, disk_sampler=_disk(), ceiling=8, sampler=_sampler(), runner=_runner([]),
                    log=lines.append, clock=lambda: t[0])
    pool.scan()
    assert len(pool.queue) == 2, pool.queue
    t[0] += 120.0                        # аренда просрочена
    pool.scan()
    assert pool.queue == [], pool.queue
    assert any("КЛИЕНТ УМЕР" in ln for ln in lines), lines
    assert os.path.exists(os.path.join(d, "DEAD"))


def test_a_finished_namespace_is_not_replayed(tmp_path):
    """Закрытое пространство имён не поднимается заново.

    Каталог с NS.meta и файлами заданий остаётся лежать (клиент ещё забирает
    результаты), и без метки CLOSED следующий же оборот пересчитал бы всё
    заново - на живой ферме это вторая копия кампании поверх первой.
    """
    pool_dir = str(tmp_path / "farm_pool")
    d = _client_writes(pool_dir, "ns1", [("j0", 1.0)])
    order = []
    pool = FarmPool(pool_dir, disk_sampler=_disk(), ceiling=4, sampler=_sampler(),
                    runner=_runner(order), log=lambda m: None)
    _spin(pool, turns=10)
    open(os.path.join(d, "STOP"), "w").close()
    _spin(pool, turns=6)
    assert os.path.exists(os.path.join(d, "CLOSED"))
    _spin(pool, turns=6)
    assert order == [("ns1", "j0.json")], order


# ---------------------------------------------------------------------------
# (c) КЛИЕНТ: пул есть - подаём в пул; пула нет - сегодняшняя watch-сессия
# ---------------------------------------------------------------------------
class _PoolFarm(_FakeFarm):
    """Фейковая ферма, у которой есть (или нет) сервер заданий.

    Отвечает на ОДНУ пробу - возраст пульса, - остальное наследует. `age=None`
    означает «пульса нет»: команда печатает -1, как настоящая ветка else.
    """

    def __init__(self, age=None, **kw):
        super().__init__(**kw)
        self.age = age
        self.probes = 0

    def run(self, cmd, **kw):
        argv = [str(c) for c in cmd]
        if argv and argv[0] == "ssh" and "HEARTBEAT" in " ".join(argv):
            self.probes += 1
            with self.lock:
                self.commands.append(" ".join(argv))
            return _FakeCompleted(stdout=("-1" if self.age is None
                                          else "%d" % self.age) + "\n")
        return super().run(cmd, **kw)


def _run_client(monkeypatch, scratch, farm, jobs=3, cost=None, **kw):
    monkeypatch.setattr(dispatch, "subprocess", farm)
    monkeypatch.setattr(dispatch, "_live_terminal_running", lambda: True)
    from python_bridge import provenance
    monkeypatch.setattr(provenance, "core_sha256", lambda: "core-test-hash")
    return run_jobs(
        jobs={"j%d" % i: {"n": i} for i in range(jobs)},
        symbol="EURGBP", date_from="2025-01-01", date_to="2025-06-01",
        worker_flags=[], scratch=str(scratch), local_workers=2,
        remote=RemoteSpec(host="worker@farm", repo_path="/home/worker/setka"),
        job_timeout=60, progress=False, job_cost=cost, **kw)


def test_without_a_heartbeat_the_client_runs_todays_path(tmp_path, monkeypatch):
    """ГЛАВНОЕ ОБЕЩАНИЕ п.2: нет пула - нет и разницы.

    Ферма без сервера заданий обязана получить ровно ту же частную
    watch-сессию, что и вчера: свой batch_runner, свой каталог
    dispatch_watch_*, предпусковой pkill и rm -rf. Иначе цена появления пула -
    это риск для КАЖДОЙ кампании, а не только для тех, кто им пользуется.
    """
    farm = _PoolFarm(age=None,
                     announce=["[batch] 1 ok j0.json 12.3s\n"])
    _run_client(monkeypatch, tmp_path / "study_x", farm)
    watch = farm.watch_cmd()
    assert "python_bridge.remote.batch_runner" in watch and "--watch" in watch, watch
    assert "farm_pool" not in watch, watch
    assert any("rm -rf" in c and "dispatch_watch_" in c for c in farm.ssh_cmds()), \
        farm.ssh_cmds()
    assert farm.probes == 1, "пул опрашивается ровно один раз на прогон"


def test_a_stale_heartbeat_is_not_a_live_pool(tmp_path, monkeypatch):
    """Протухший пульс - это мёртвый сервер, а не «наверное, жив».

    Молча подать в пул, которого нет, значит потерять всю пачку: файлы
    лягут в каталог, который никто не читает, и клиент будет ждать строк
    готовности до самого таймаута канала.
    """
    farm = _PoolFarm(age=int(dispatch.POOL_MAX_AGE_SEC) + 10,
                     announce=["[batch] 1 ok j0.json 12.3s\n"])
    _run_client(monkeypatch, tmp_path / "study_x", farm)
    assert "batch_runner" in farm.watch_cmd(), farm.watch_cmd()


def test_a_live_pool_takes_the_feed(tmp_path, monkeypatch):
    """Пульс свежий - подача уходит в общее пространство имён под пулом."""
    farm = _PoolFarm(age=3, announce=["[batch] 1 ok j0.json 12.3s\n"])
    results, failures = _run_client(monkeypatch, tmp_path / "study_x", farm,
                                    cost=lambda k, j: 100.0 - j["n"])
    watch = farm.watch_cmd()
    assert "python_bridge.remote.farm_pool --follow" in watch, watch
    assert "/home/worker/setka/scratch/farm_pool" in watch, watch
    assert "batch_runner" not in watch, watch
    # каталог создаётся, а НЕ вычищается: rm -rf по чужому пулу снёс бы
    # соседей - это ровно убийство 04.09, только этажом выше
    assert not any("rm -rf" in c for c in farm.ssh_cmds()), farm.ssh_cmds()
    assert any("mkdir -p /home/worker/setka/scratch/farm_pool/" in c
               for c in farm.ssh_cmds()), farm.ssh_cmds()
    # карточка сессии уехала на ферму ДО заданий
    scp = [c for c in farm.commands if c.startswith("scp ")]
    assert any(c.endswith("NS.meta") for c in scp), scp
    assert results and not failures, (results, failures)


def test_the_pool_feed_carries_the_cost_and_the_core_hash(tmp_path, monkeypatch):
    """Цена и приколотое ядро обязаны доехать до сервера.

    Цена - потому что LPT поперёк драйверов иначе не на чем построить.
    Хеш ядра - потому что у частной сессии он шёл префиксом env в команде
    batch_runner, а сервер заданий поднят чужим процессом с чужим окружением:
    потеряй его здесь, и воркеры считали бы на любом ядре (пиннинг 2026-07-26
    закрывал ровно этот отказ).
    """
    farm = _PoolFarm(age=1, announce=["[batch] 1 ok j0.json 12.3s\n"])
    scratch = tmp_path / "study_x"
    _run_client(monkeypatch, scratch, farm, cost=lambda k, j: 10.0 * (j["n"] + 1))
    sess = [d for d in os.listdir(scratch) if (scratch / d).is_dir()][0]
    meta = json.load(open(scratch / sess / "NS.meta", encoding="utf-8"))
    assert meta["expect_core"] == "core-test-hash", meta
    assert meta["symbol"] == "EURGBP" and meta["lease_timeout_sec"] > 0, meta
    fed = sorted(os.listdir(scratch / sess / "feed"))
    assert fed, "клиент ничего не подал"
    costs = {}
    for fn in fed:
        cfg = json.load(open(scratch / sess / "feed" / fn, encoding="utf-8"))
        costs[fn] = cfg.get("__cost__")
    assert all(c is not None for c in costs.values()), costs
    # и сам словарь драйвера НЕ испорчен служебным полем
    assert costs["j2.json"] == 30.0, costs


def test_the_kill_switch_returns_everyone_to_todays_path(tmp_path, monkeypatch):
    """Клапан оператора: NEVOD_FARM_POOL=0 и пула как не бывало.

    Это цена, за которую пул вообще может быть поведением по умолчанию:
    если он начнёт вредить под живыми кампаниями, откат стоит одну
    переменную окружения, а не правку кода в три часа ночи.
    """
    monkeypatch.setenv(dispatch.POOL_ENV, "0")
    farm = _PoolFarm(age=1, announce=["[batch] 1 ok j0.json 12.3s\n"])
    _run_client(monkeypatch, tmp_path / "study_x", farm)
    assert "batch_runner" in farm.watch_cmd(), farm.watch_cmd()
    assert farm.probes == 0, "выключенный пул не должен даже спрашивать ферму"


def test_the_caller_can_refuse_the_pool_for_one_call(tmp_path, monkeypatch):
    farm = _PoolFarm(age=1, announce=["[batch] 1 ok j0.json 12.3s\n"])
    _run_client(monkeypatch, tmp_path / "study_x", farm, farm_pool="")
    assert "batch_runner" in farm.watch_cmd(), farm.watch_cmd()


def test_the_follower_speaks_the_dispatchers_language(tmp_path):
    """--follow печатает то, что клиент умеет читать, и выходит по STOP."""
    pool_dir = str(tmp_path / "farm_pool")
    d = _client_writes(pool_dir, "ns1", [("j0", 1.0)])
    out_dir = d + "_out"
    os.makedirs(out_dir)
    with open(os.path.join(out_dir, "progress.log"), "w", encoding="utf-8") as f:
        f.write("[batch] 1 ok j0.json (12s)\n")
    open(os.path.join(d, "STOP"), "w").close()

    class _Sink:
        def __init__(self):
            self.text = ""

        def write(self, s):
            self.text += s

        def flush(self):
            pass

    sink = _Sink()
    rc = farm_pool.follow(pool_dir, "ns1", poll=0.0, out=sink)
    assert rc == 0, sink.text
    assert dispatch.re.search(r"\[batch\] \d+ (ok|FAIL) (\S+?)\.json ", sink.text), \
        sink.text


# ---------------------------------------------------------------------------
# (d) РЕЕСТР ДОБОРА
# ---------------------------------------------------------------------------
def test_backfill_registry_add_pop_and_running(tmp_path):
    """Реестр: добавили, взяли по приоритету, пометили running, дважды не берём."""
    import backfill

    reg = str(tmp_path / "backfill.json")
    backfill.add("t169_next", ["python", "wf.py"], priority=0, path=reg)
    backfill.add("t198_judge", ["python", "judge.py"], priority=3, path=reg)
    assert [e["name"] for e in backfill.queued(backfill.load(reg))] \
        == ["t198_judge", "t169_next"]

    seen = []
    rec = backfill.pop_next(reg, launcher=lambda n, a: seen.append((n, a)) or 0)
    assert rec["name"] == "t198_judge" and rec["state"] == "running", rec
    assert rec["detach_name"] == "t198_judge" and seen[0][1] == ["python", "judge.py"]
    # ВТОРОЙ ОПРОС НЕ БЕРЁТ ТУ ЖЕ ЗАПИСЬ: иначе сторож, опрашиваемый по
    # таймеру, поднял бы второго писателя на тот же каталог карточек
    rec2 = backfill.pop_next(reg, launcher=lambda n, a: 0)
    assert rec2["name"] == "t169_next", rec2
    assert backfill.pop_next(reg, launcher=lambda n, a: 0) is None
    states = {e["name"]: e["state"] for e in backfill.load(reg)}
    assert states == {"t169_next": "running", "t198_judge": "running"}, states


def test_backfill_entry_needs_a_command_and_an_ascii_name(tmp_path):
    """Запись без команды - не запись, а кириллическое имя не доедет до
    detach_run: его .cmd читается в OEM-кодировке (T-096)."""
    import backfill

    reg = str(tmp_path / "backfill.json")
    with pytest.raises(ValueError):
        backfill.add("ok", [], path=reg)
    with pytest.raises(ValueError):
        backfill.add("проба", ["python", "x.py"], path=reg)


def test_a_failed_launch_returns_the_entry_to_the_queue(tmp_path):
    """Упавший пуск не имеет права оставить запись в running навсегда."""
    import backfill

    reg = str(tmp_path / "backfill.json")
    backfill.add("x", ["python", "x.py"], path=reg)
    rec = backfill.pop_next(reg, launcher=lambda n, a: 1)
    assert rec["state"] == "queued" and rec["last_error"], rec
    assert [e["name"] for e in backfill.queued(backfill.load(reg))] == ["x"]


# ---------------------------------------------------------------------------
# (e) ПРАВИЛО ДОБОРА В МОНИТОРЕ
# ---------------------------------------------------------------------------
def _farm_sample(workers=0, kamikaze=0, mem=150.0):
    return {"workers": workers, "kamikaze": kamikaze, "mem_avail_gb": mem}


def test_the_monitor_waits_out_the_idle_threshold_before_backfilling(tmp_path):
    """Порог по ВРЕМЕНИ, а не по одному опросу.

    Пауза между волнами кампании и пересборка сайдкаров законно оставляют
    ферму пустой на минуты (тот же довод, что у UNDERLOAD_GRACE_SEC, который
    появился после 86 ложных тревог за сутки). Добор по первому же пустому
    опросу поднимал бы лишний прогон поверх кампании, которая просто меняет
    фолд.
    """
    import backfill
    import farm_load_monitor as flm

    reg = str(tmp_path / "backfill.json")
    backfill.add("bg", ["python", "bg.py"], path=reg)
    launched, st = [], {}
    s, d = _farm_sample(), {"alarms": []}
    t0 = 1_000_000.0

    line = flm._backfill_step(s, d, 104, st, launcher=lambda n, a: launched.append(n) or 0,
                              now=t0, registry=reg)
    assert launched == [], line
    assert "только 0 мин" in line, line
    line = flm._backfill_step(s, d, 104, st, launcher=lambda n, a: launched.append(n) or 0,
                              now=t0 + 300, registry=reg)
    assert launched == [], line
    line = flm._backfill_step(s, d, 104, st, launcher=lambda n, a: launched.append(n) or 0,
                              now=t0 + 601, registry=reg)
    assert launched == ["bg"], line
    assert line.startswith("ДОБОР: bg - свободно 104 слотов 10 минут"), line
    # окно отсчитано заново - второй прогон не поднимается поверх первого
    backfill.add("bg2", ["python", "bg2.py"], path=reg)
    line = flm._backfill_step(s, d, 104, st, launcher=lambda n, a: launched.append(n) or 0,
                              now=t0 + 700, registry=reg)
    assert launched == ["bg"], line


def test_a_busy_farm_never_backfills(tmp_path):
    """Занятая ферма обнуляет отсчёт: десять минут набираются подряд, а не
    по минуте из разных часов."""
    import backfill
    import farm_load_monitor as flm

    reg = str(tmp_path / "backfill.json")
    backfill.add("bg", ["python", "bg.py"], path=reg)
    launched, st = [], {}
    busy = _farm_sample(workers=60, kamikaze=44)
    for i in range(5):
        flm._backfill_step(busy, {"alarms": []}, 104, st,
                           launcher=lambda n, a: launched.append(n) or 0,
                           now=1_000_000.0 + i * 601, registry=reg)
    assert launched == [], launched
    assert st["backfill_free_since"] == 0.0, st


def test_an_exhausted_farm_never_backfills(tmp_path):
    """Свободные слоты при свопе/иовейте - симптом, а не приглашение (T-212)."""
    import backfill
    import farm_load_monitor as flm

    reg = str(tmp_path / "backfill.json")
    backfill.add("bg", ["python", "bg.py"], path=reg)
    launched, st = [], {}
    line = flm._backfill_step(
        _farm_sample(), {"alarms": ["ФЕРМА ЖДЁТ ДИСК: iowait 15%, 21 воркеров"]},
        104, st, launcher=lambda n, a: launched.append(n) or 0,
        now=1_000_000.0, registry=reg)
    flm._backfill_step(
        _farm_sample(), {"alarms": ["ФЕРМА ЖДЁТ ДИСК: iowait 15%, 21 воркеров"]},
        104, st, launcher=lambda n, a: launched.append(n) or 0,
        now=1_000_000.0 + 700, registry=reg)
    assert launched == [], line


def test_an_empty_registry_says_so_instead_of_going_quiet(tmp_path):
    """«Ферма пустует, добора нет» без причины - та самая тишина, против
    которой написан весь этот прибор."""
    import farm_load_monitor as flm

    reg = str(tmp_path / "backfill.json")
    st = {}
    flm._backfill_step(_farm_sample(), {"alarms": []}, 104, st,
                       launcher=lambda n, a: 0, now=1000.0, registry=reg)
    line = flm._backfill_step(_farm_sample(), {"alarms": []}, 104, st,
                              launcher=lambda n, a: 0, now=1700.0, registry=reg)
    assert "реестр добора пуст" in line, line


def test_the_thresholds_live_in_fleet_policy(tmp_path):
    """Число, у которого есть второй дом, расходится за одну ночь (капы
    камикадзе, 02-03.09). Монитор обязан ИМПОРТИРОВАТЬ пороги."""
    import farm_load_monitor as flm
    from python_bridge import fleet_policy

    assert flm.BACKFILL_FREE_SLOTS is fleet_policy.BACKFILL_FREE_SLOTS
    assert flm.BACKFILL_IDLE_SEC is fleet_policy.BACKFILL_IDLE_SEC
    src = open(os.path.join(ROOT, "scripts", "farm_load_monitor.py"),
               encoding="utf-8").read()
    assert "_backfill_step(" in src.split("def once(")[1], \
        "правило добора без вызывающего равно отсутствию правила"
