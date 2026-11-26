# -*- coding: utf-8 -*-
"""T-179 (часть 2): предохранитель фермы перестал быть ДВЕРЬЮ В ОДНУ СТОРОНУ.

МЕХАНИЗМ, который здесь стережётся. Поток remote_feeder запускался ровно один
раз (dispatch.run_jobs, список threads), его except возвращал осиротевшие
задания в общую очередь, а finally гасил remote_room["alive"] - и перезапускать
watch-сессию было НЕКОМУ. После этого местные слоты разбирали очередь без
всякой уступки, то есть ферма не получала работы, даже когда возвращалась через
минуту. 30.08.2026 это стоило трёх часов: 0 строк where=remote при 383
посчитанных карточках, нагрузка FARMNODE 0.77 при 120 ядрах.

ПОЧЕМУ ФЕЙКИ, А НЕ ПРОГОН. Воспроизведение требует УБИТЬ канал до фермы в
середине пачки и поднять его обратно - то есть ровно того инцидента, который
чинится; на живой ферме это стоит чужих кампаний. Фейк ведёт ту же геометрию:
watch-сессия, умирающая после первого результата, ssh-проба, отвечающая только
после заданной паузы, и вторая сессия, которая доедает хвост.

ЧИСЛА, которыми судится приёмка (T-179 п.3): сколько заданий посчитано
where=remote ДО обрыва и ПОСЛЕ возврата, и сколько воркеров запущено МЕСТНО.
"""
import json
import os
import queue
import re
import subprocess
import threading
import time

import pytest

from python_bridge import dispatch
from python_bridge.dispatch import RemoteSpec, run_jobs

# T-087: стережёт диспетчер, инструмент, на котором едет каждая кампания.
pytestmark = pytest.mark.guard

PAYLOAD = {"metrics": {"net_profit": 1234.0}, "trades": 7}
WORKER_MODULES = ("python_bridge.remote.remote_worker",
                  "python_bridge.loadtest.supervisor_worker")
HOST = "worker@farm"


# ---------------------------------------------------------------------------
# фейковая ферма, которая умеет ВЕРНУТЬСЯ
# ---------------------------------------------------------------------------
class _FakeCompleted:
    def __init__(self, stdout="", returncode=0, stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


class _Session:
    """Одна `ssh ... batch_runner --watch` сессия.

    budget - сколько заданий она успеет объявить, прежде чем умрёт (None =
    сколько угодно; такая сессия уходит чисто, по STOP). Умершая сессия
    отвечает 255 - то, что ssh возвращает за удалённую команду, убитую
    сигналом, и то, что видел живой диспетчер 04.09.
    """

    def __init__(self, ns: str, budget: int | None):
        self.ns = ns
        self.budget = budget
        self.announced = 0
        self.results = 0
        self.dead = False
        self.stopped = False
        self.returncode = None
        self.killed = False
        self._lines: "queue.Queue[str | None]" = queue.Queue()
        self.stdout = self._iter()

    def _iter(self):
        while True:
            ln = self._lines.get()
            if ln is None:
                return
            yield ln

    def announce(self, name: str) -> bool:
        if self.budget is not None and self.announced >= self.budget:
            return False           # задание принято, но никогда не отчитается
        self.announced += 1
        self._lines.put(f"[batch] 1 ok {name}.json 12.3s\n")
        return True

    def close(self, dead: bool) -> None:
        if dead:
            self.dead = True
        else:
            self.stopped = True
        self._lines.put(None)

    def poll(self):
        if self.dead:
            self.returncode = 255
            return 255
        if self.stopped:
            self.returncode = 0
            return 0
        return None

    def kill(self):
        self.killed = True
        self.returncode = -9
        self._lines.put(None)


class _ReturningFarm:
    """Ферма, чей КАНАЛ можно уронить и поднять обратно.

    Подменяет модуль subprocess внутри dispatch. Проба
    (dispatch.REMOTE_PROBE_CMD) отказывает, пока ферма «лежит», и это
    единственная разница с обычным фейком: всё остальное - те же ssh/scp.
    """

    DEVNULL = subprocess.DEVNULL
    STDOUT = subprocess.STDOUT
    PIPE = subprocess.PIPE
    TimeoutExpired = subprocess.TimeoutExpired
    CalledProcessError = subprocess.CalledProcessError

    def __init__(self, *, first_session_budget: int = 1, down_for: float = 0.0,
                 always_down: bool = False, local_gate: threading.Event | None = None,
                 local_job_sec: float = 0.0):
        self.commands: list[str] = []
        self.local_cmds: list[str] = []
        self.watch_cmds: list[str] = []
        self.sessions: "dict[str, _Session]" = {}
        self.session_order: list[str] = []
        self.results_served = 0
        self.probe_calls = 0
        self.lock = threading.Lock()
        self._first_budget = first_session_budget
        self._down_for = down_for
        self._down_until: float | None = None
        self._always_down = always_down
        self.local_gate = local_gate
        self.local_job_sec = local_job_sec

    # -- политика доступности ---------------------------------------------
    def _down(self) -> bool:
        """Отсчёт паузы идёт от ПЕРВОЙ пробы, а не от старта прогона.

        Иначе тест мерил бы не паузу сети, а то, сколько заняла первая
        watch-сессия у фейка - и «ферма лежала 0.35 с» превращалось бы в
        «ферма была на месте к моменту первой пробы» на быстрой машине.
        """
        if self._always_down:
            return True
        if not self._down_for:
            return False
        if self._down_until is None:
            self._down_until = time.time() + self._down_for
        return time.time() < self._down_until

    # -- subprocess API ----------------------------------------------------
    def run(self, cmd, **kw):
        argv = [str(c) for c in cmd]
        text = " ".join(argv)
        with self.lock:
            self.commands.append(text)
        if any(m in argv for m in WORKER_MODULES):
            with self.lock:
                self.local_cmds.append(text)
            if self.local_job_sec:
                time.sleep(self.local_job_sec)
            if self.local_gate is not None:
                self.local_gate.wait(30.0)
            return _FakeCompleted(stdout=json.dumps(PAYLOAD) + "\n")
        if argv and argv[0] == "ssh":
            return self._ssh(argv, text)
        if argv and argv[0] == "scp":
            self._scp(argv)
        return _FakeCompleted()

    def Popen(self, cmd, **kw):        # noqa: N802 - зеркалит subprocess.Popen
        argv = [str(c) for c in cmd]
        text = " ".join(argv)
        m = re.search(r"batch_runner (\S+) (\S+)", text)
        ns = os.path.basename(m.group(1))
        with self.lock:
            self.commands.append(text)
            self.watch_cmds.append(text)
            budget = self._first_budget if not self.session_order else None
            sess = _Session(ns, budget)
            self.sessions[ns] = sess
            self.session_order.append(ns)
        return sess

    # -- внутренности ------------------------------------------------------
    def _ssh(self, argv, text):
        if dispatch.REMOTE_PROBE_CMD in text:
            with self.lock:
                self.probe_calls += 1
            if self._down():
                raise subprocess.CalledProcessError(255, argv)
            return _FakeCompleted(stdout="nevod-dispatch-probe\n")
        m = re.search(r"touch (\S+)/STOP", text)
        if m:
            sess = self.sessions.get(os.path.basename(m.group(1)))
            if sess is not None and not sess.dead:
                sess.close(dead=False)
        return _FakeCompleted()

    def _scp(self, argv):
        dest = argv[-1]
        if dest.startswith(HOST + ":"):
            self._feed(dest, argv[1:-1])
        else:
            self._fetch(dest, argv[1:-1])

    def _feed(self, dest, srcs):
        ns = os.path.basename(dest[len(HOST) + 1:].rstrip("/"))
        sess = self.sessions.get(ns)
        said = 0
        for src in srcs:
            if not src.endswith(".json") or src.startswith(HOST + ":"):
                continue           # LEASE и прочее - не задания
            if sess is not None and sess.announce(os.path.basename(src)[:-len(".json")]):
                said += 1
        if said:
            # дать читающему потоку кормильца успеть переложить строки: иначе
            # кормящий цикл промахивается мимо своего же объявления и уходит
            # в штатный sleep(1.5) - тест стоял бы полторы секунды на ровном
            # месте, а на хуке это цена, за которую тесты начинают обходить
            time.sleep(0.01)

    def _fetch(self, dest, srcs):
        """Материализуем результат: кормящий поток его json.load-ит, и молчание
        здесь читалось бы как провал задания, а не как отсутствие фейка."""
        for a in srcs:
            if not (a.endswith(".result.json") and a.startswith(HOST + ":")):
                continue
            os.makedirs(dest, exist_ok=True)
            with open(os.path.join(dest, a.rsplit("/", 1)[-1]), "w",
                      encoding="utf-8") as f:
                json.dump(PAYLOAD, f)
            ns = os.path.basename(os.path.dirname(a))
            sess = self.sessions.get(ns[:-len("_out")] if ns.endswith("_out") else ns)
            with self.lock:
                self.results_served += 1
            if sess is not None:
                sess.results += 1
                if sess.budget is not None and sess.results >= sess.budget:
                    sess.close(dead=True)      # ОБРЫВ КАНАЛА посреди пачки

    # -- вопросы теста -----------------------------------------------------
    def watch_dirs(self) -> list[str]:
        return [re.search(r"batch_runner (\S+) ", c).group(1) for c in self.watch_cmds]

    def wipe_dirs(self) -> list[str]:
        return [re.search(r"rm -rf (\S+) ", c).group(1)
                for c in self.commands if "rm -rf" in c]


def _arm(monkeypatch, farm, *, windows=(0.05, 0.05), probe_interval=0.01):
    monkeypatch.setattr(dispatch, "subprocess", farm)
    monkeypatch.setattr(dispatch, "_live_terminal_running", lambda: True)
    monkeypatch.setattr(dispatch, "REMOTE_RETRY_BACKOFF_SEC", tuple(windows))
    monkeypatch.setattr(dispatch, "REMOTE_RETRY_PROBE_INTERVAL_SEC", probe_interval)
    from python_bridge import provenance
    monkeypatch.setattr(provenance, "core_sha256", lambda: "core-test-hash")


def _run(farm, tmp_path, *, jobs=4, local_workers=0, allow_local_fallback=True,
         max_workers=8, feed_ahead=8, telemetry=None):
    """Конвейер по умолчанию ШИРЕ пачки: ферма забирает все задания сразу,
    поэтому «до обрыва / после возврата» - это ровно граница обрыва, а не
    гонка подачи, и кормящий цикл не платит своих полутора секунд сна."""
    return run_jobs(
        jobs={f"j{i}": {"n": i} for i in range(jobs)},
        symbol="XAUUSD", date_from="2025-01-01", date_to="2025-06-01",
        worker_flags=[], scratch=str(tmp_path / "study_t179"),
        local_workers=local_workers,
        remote=RemoteSpec(host=HOST, repo_path="/home/worker/setka",
                          max_workers=max_workers, feed_ahead=feed_ahead),
        job_timeout=60, progress=False, telemetry=telemetry,
        allow_local_fallback=allow_local_fallback)


def _where(telemetry) -> "dict[str, str]":
    return {k: v["where"] for k, v in telemetry["jobs"].items()}


# ---------------------------------------------------------------------------
# (a) канал упал - ферма вернулась - хвост посчитан НА ФЕРМЕ
# ---------------------------------------------------------------------------
def test_the_farm_comes_back_and_takes_the_tail(tmp_path, monkeypatch):
    """ГЛАВНЫЙ тест T-179: возврат существует и он измерим ЧИСЛОМ.

    Канал умирает после первого результата; ферма не отвечает первое окно и
    отвечает во втором. До обрыва посчитано ОДНО задание where=remote, после
    возврата - остальные, и всё это без единого местного воркера.
    """
    farm = _ReturningFarm(first_session_budget=1, down_for=0.35)
    _arm(monkeypatch, farm, windows=(0.05, 5.0), probe_interval=0.02)
    tele: dict = {}
    results, failures = _run(farm, tmp_path, telemetry=tele)

    assert not failures, failures
    assert sorted(results) == [f"j{i}" for i in range(4)], sorted(results)
    where = _where(tele)
    assert list(where.values()).count("remote") == 4, where
    assert farm.local_cmds == [], farm.local_cmds
    # ДО обрыва ферма посчитала ровно одно задание, ПОСЛЕ возврата - три
    assert farm.sessions[farm.session_order[0]].results == 1
    assert farm.sessions[farm.session_order[1]].results == 3
    # окно 1 не застало ферму, окно 2 застало - это и есть «вернулась не сразу»
    tries = tele["remote_retries"]
    assert [t["returned"] for t in tries] == [False, True], tries
    assert tries[1]["window"] == 2 and tries[1]["waited_s"] >= 0.0, tries


def test_the_retry_session_gets_a_fresh_namespace(tmp_path, monkeypatch):
    """T-210 обязателен и на возврате: новая сессия НЕ ДОЛЖНА попасть в каталог
    мёртвой - иначе её предпусковой pkill/rm -rf снёс бы остатки прежнего
    прогона (и его `_out`-близнеца), то есть лечение обрыва само стало бы
    обрывом."""
    farm = _ReturningFarm(first_session_budget=1, down_for=0.0)
    _arm(monkeypatch, farm, windows=(1.0,), probe_interval=0.02)
    results, failures = _run(farm, tmp_path)

    assert not failures and len(results) == 4
    dirs = farm.watch_dirs()
    assert len(dirs) == 2, dirs
    assert dirs[0] != dirs[1], dirs
    assert farm.wipe_dirs() == dirs, farm.wipe_dirs()
    # и предпусковой pkill второй сессии не достаёт до первой
    pats = [re.search(r"pkill -f '([^']+)'", c).group(1)
            for c in farm.commands if "pkill" in c]
    assert len(pats) == 2, pats
    for pat, own, other in ((pats[0], farm.watch_cmds[0], farm.watch_cmds[1]),
                            (pats[1], farm.watch_cmds[1], farm.watch_cmds[0])):
        assert re.search(pat, own), "сессия не может прибрать даже свой сирота"
        assert not re.search(pat, other), (
            f"pkill {pat!r} достаёт до соседней сессии - это возвращённый T-210")


def test_local_slots_keep_only_what_they_took_before_the_return(tmp_path, monkeypatch):
    """Вторая половина правила: возврат не отнимает у местного слота работу,
    которую тот УЖЕ взял, и не добавляет ему новой.

    Местный воркер держится на воротах, пока ферма не доела хвост, поэтому
    число местных запусков здесь - это ровно «сколько успели взять до
    возврата», и оно равно числу местных слотов.
    """
    gate = threading.Event()
    farm = _ReturningFarm(first_session_budget=1, down_for=0.3, local_gate=gate)
    _arm(monkeypatch, farm, windows=(0.05, 5.0), probe_interval=0.02)

    def _release() -> None:
        """Отпустить местный слот, когда ферма доела хвост (или через 25 с,
        чтобы дефект падал утверждением, а не зависанием теста)."""
        t0 = time.time()
        while time.time() - t0 < 25.0 and farm.results_served < 3:
            time.sleep(0.02)
        gate.set()

    threading.Thread(target=_release, daemon=True).start()
    tele: dict = {}
    # УЗКИЙ конвейер: на втором круге у фермы место кончается, и местный слот
    # берёт из общей очереди ровно одно задание - на нём он и стоит до конца
    results, failures = _run(farm, tmp_path, local_workers=1, telemetry=tele,
                             max_workers=1, feed_ahead=1)

    assert not failures, failures
    assert len(results) == 4, sorted(results)
    where = _where(tele)
    assert len(farm.local_cmds) == 1, farm.local_cmds
    assert list(where.values()).count("local") == 1, where
    assert list(where.values()).count("remote") == 3, where


# ---------------------------------------------------------------------------
# (b) ферма не вернулась - поведение ровно сегодняшнее
# ---------------------------------------------------------------------------
def test_a_farm_that_never_returns_still_ends_in_a_local_drain(tmp_path, monkeypatch):
    """Обратное направление приёмки (T-179 п.4): пропажа фермы по-прежнему
    уводит в local, а не роняет прогон. Окна тратятся ВСЕ и по разу."""
    # local_job_sec: the three local jobs must take LONGER than the two windows (2 x 0.05 s), or an idle machine drains the common queue first, the second window finds it empty and
    # returns at once, and the telemetry holds [False] instead of [False, False] - four red runs on 01-05.10 (flaky_tests.jsonl). The windows are spent only while somebody still works.
    farm = _ReturningFarm(first_session_budget=1, always_down=True, local_job_sec=0.25)
    _arm(monkeypatch, farm, windows=(0.05, 0.05), probe_interval=0.01)
    tele: dict = {}
    results, failures = _run(farm, tmp_path, local_workers=1, telemetry=tele)

    assert not failures, failures
    assert len(results) == 4, sorted(results)
    where = _where(tele)
    assert list(where.values()).count("remote") == 1, where
    assert list(where.values()).count("local") == 3, where
    assert len(farm.local_cmds) == 3, farm.local_cmds
    assert [t["returned"] for t in tele["remote_retries"]] == [False, False]
    assert len(farm.watch_cmds) == 1, "мёртвая ферма не должна открывать сессию"
    assert farm.probe_calls >= 2, farm.probe_calls


def test_the_return_can_be_switched_off_by_the_constant(tmp_path, monkeypatch):
    """Клапан: пустой кортеж окон = поведение до T-179, ни одной пробы.

    Нужен не для красоты - если возврат когда-нибудь начнёт мешать (ферма
    отвечает на ssh, но её batch_runner мёртв), выключатель обязан быть
    одним числом в модуле, а не правкой потока.
    """
    farm = _ReturningFarm(first_session_budget=1, down_for=0.0)
    _arm(monkeypatch, farm, windows=())
    results, failures = _run(farm, tmp_path, local_workers=2)

    assert not failures and len(results) == 4
    assert farm.probe_calls == 0, farm.probe_calls
    assert len(farm.watch_cmds) == 1, farm.watch_cmds
    assert len(farm.local_cmds) == 3, farm.local_cmds


# ---------------------------------------------------------------------------
# (c) allow_local_fallback=False - ветка T-210 не тронута
# ---------------------------------------------------------------------------
def test_remote_only_is_untouched_by_the_return_path(tmp_path, monkeypatch):
    """Ферма ЖИВА (проба ответила бы), но каллер запретил местную машину.

    Возврат не должен даже начинаться: при allow_local_fallback=False хвост
    проваливается на месте, очередь закрывается, и ни одна проба не уходит -
    так видно, что ветка T-210 идёт прежним путём, а не новым.
    """
    farm = _ReturningFarm(first_session_budget=1, down_for=0.0)
    _arm(monkeypatch, farm, windows=(0.05, 0.05))
    # конвейер шире пачки: все задания уходят на ферму сразу, поэтому местным
    # слотам нечего было бы взять ЗАКОННО - остаётся только запрещённый путь
    results, failures = _run(farm, tmp_path, local_workers=2,
                             allow_local_fallback=False)

    assert list(results) == ["j0"], results
    assert sorted(failures) == [f"j{i}" for i in range(1, 4)], failures
    assert all("fallback is disabled" in v for v in failures.values()), failures
    assert farm.local_cmds == [], farm.local_cmds
    assert farm.probe_calls == 0, farm.probe_calls
    assert len(farm.watch_cmds) == 1, farm.watch_cmds


# ---------------------------------------------------------------------------
# проводка: правило без вызывающего равно отсутствию правила (CLAUDE.md)
# ---------------------------------------------------------------------------
def test_the_probe_is_actually_wired_into_the_feeder():
    import inspect

    src = inspect.getsource(dispatch.run_jobs)
    assert "remote_channel_alive(" in src, (
        "кормящий поток перестал звать пробу - возврат стал мёртвым кодом")
    assert "watch_namespace(scratch, symbol)" in src, (
        "повторная сессия обязана брать СВЕЖЕЕ пространство имён (T-210)")
    assert dispatch.REMOTE_RETRY_BACKOFF_SEC, (
        "окна возврата обнулены в исходнике - предохранитель снова дверь "
        "в одну сторону")


def test_a_dead_host_reads_as_a_dead_channel():
    """Проба обязана возвращать False, а не падать: её ответ - это решение
    «пробовать дальше или уходить в local», и исключение в этой точке убило
    бы кормящий поток вместо того, чтобы его спасти."""
    class _Boom:
        CalledProcessError = subprocess.CalledProcessError

        def run(self, *a, **kw):
            raise OSError("network is unreachable")

    import python_bridge.dispatch as d
    old = d.subprocess
    try:
        d.subprocess = _Boom()
        assert d.remote_channel_alive(RemoteSpec(host=HOST)) is False
    finally:
        d.subprocess = old
