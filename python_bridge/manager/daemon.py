# -*- coding: utf-8 -*-
"""Демон-диспетчер менеджера (А1) - исполняет очередь queue_store.

Модель (TESTER_CONCEPT §7, v1.5 с 2026-08-11):
- ОДИН демон на локальной машине; тикеты исполняются локальными
  процессами. Кампании сами владеют фермой FARMNODE через свои --remote-*
  аргументы (обкатанный механизм) - демону ферму диспетчеризовать не
  нужно, он управляет только локальными PID.
- Одновременно исполняется до --slots тикетов (v1 = 1). Второй слот
  открывается ТОЛЬКО через леджер допуска (manager/admission.py):
  сумма ЗАЯВЛЕННЫХ футпринтов бегущих тикетов плюс кандидат должна
  влезать в бюджет памяти каждой машины, воркеры - в потолок машины,
  а диск - быть выше пола. Наблюдаемая память для этого не годится:
  пул только что допущенной кампании разгоняется 60-90 с, и второй
  тикет, посчитанный в это окно, видит её слоты свободными (этим
  классом отказов - 06.08 клин фермы, 08.08 своп, лестница OOM у
  fold6 золота).
- ВЫТЕСНЕНИЕ: queued-тикет с БОЛЬШИМ приоритетом, чем у бегущего
  preemptible-тикета, вытесняет его (kill дерева процессов + paused -
  кампании и бенчи резюмируемы своей же командой; resume вернёт тикет
  в очередь). verify_mt5 (preemptible=False) не вытесняется никогда -
  MT5-проход не переживает kill. При двух слотах жертва - тикет с
  НАИМЕНЬШИМ приоритетом, и только если после его снятия кандидат
  реально проходит допуск: убить работу и потом не суметь запустить
  челленджера - чистая потеря.
- Fail-политика: ненулевой код выхода -> failed с кодом в note;
  оператор решает (requeue/cancel). Никаких алертов (решение 10.07).
- РУЧНОЙ pause/cancel ЖИВОГО тикета: CLI `manager pause/cancel <id>` -
  отдельный от демона процесс, доступа к subprocess-хендлу у него нет,
  он только переписывает JSON тикета. Если это как раз наш running-
  тикет, демон замечает расхождение сам на следующем step() и убивает
  реальный процесс (_maybe_kill_disowned(), тот же kill_tree()).
- ПЕРЕЗАПУСК ДЕМОНА НАД ЖИВЫМ ТИКЕТОМ: running-тикет, чей owner_pid
  мёртв, возвращается в очередь (блэкаут). Если PID ЖИВ - процесс
  пережил демона - тикет УСЫНОВЛЯЕТСЯ: демон снова следит за ним и
  учитывает его футпринт. До 2026-08-11 такой тикет оставался
  running без хендла, а демон спокойно стартовал следующий - то есть
  неуправляемая двойная загрузка возникала САМА, без всякого леджера.

Тип тикета -> команда: универсальный тип "cmd" (args: {"argv": [...],
"cwd": "..."}) плюс типизированные шаблоны (campaign/bench/...).

Запуск: python -m python_bridge.manager.daemon [--queue-dir ...]
[--slots N] [--pairing light|campaign|full]. Демон-цикл разложен в
step() - тестируемо синхронно.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time

import psutil

from dataclasses import replace

from python_bridge.fleet_policy import host_ceiling

from .admission import (Footprint, MachineAsk, admit, clamp_workers,
                        default_budgets, derive_footprint)
from .queue_store import DEFAULT_QUEUE_DIR, QueueStore, Ticket

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CACHE_DIR = os.path.join(ROOT, "tick_cache")

#: Раскладка стадий выката (дизайн Т59 §4.3). Меняет ТОЛЬКО то, кому
#: разрешено делить машину; сам леджер работает одинаково.
PAIRING_STAGES = {
    "light":    dict(allow_campaign_pair=False, max_remote_users=1),
    "campaign": dict(allow_campaign_pair=True,  max_remote_users=1),
    "full":     dict(allow_campaign_pair=True,  max_remote_users=2),
}


def build_argv(t: Ticket) -> tuple[list[str], str]:
    """(argv, cwd) для тикета: типизированные декларативные типы
    (task_types) либо универсальный cmd с готовой командной строкой."""
    from . import task_types
    typed = task_types.build_typed_argv(t.type, t.args)
    if typed is not None:
        return typed
    if t.type == "cmd":
        argv = t.args.get("argv")
        if not argv or not isinstance(argv, list):
            raise ValueError(f"{t.id}: cmd-тикет требует args.argv (список строк)")
        return argv, t.args.get("cwd", ROOT)
    raise ValueError(f"{t.id}: неизвестный тип {t.type!r}; известны: "
                     f"{', '.join(task_types.known_types())}")


def force_utf8_argv(argv: list[str]) -> list[str]:
    """Вставить `-X utf8` сразу после интерпретатора, если argv[0] - python.

    T-125. Кодировка ПЕРЕНАПРАВЛЕННОГО stdout дочернего питона на Windows
    берётся из локали, а не из UTF-8: у тикета, поднятого демоном из
    cp1251-оболочки, строка "[continuous] ВНИМАНИЕ" легла в лог тикета как
    c2 cd c8 вместо d1 8d d0 bd, и единственная улика о том, как шёл прогон
    (ширина, приор, темп, отказы), стала нечитаемой - причём через сутки,
    когда спросить уже некого. Байты сверены, а не угаданы (журнал 22.08).

    ФЛАГ В КОМАНДНОЙ СТРОКЕ, А НЕ ТОЛЬКО В ENV, выбран сознательно: демон
    печатает argv в свой лог, поэтому намеренность кодировки видна тому, кто
    потом разбирается. PYTHONUTF8 в окружении добавляется РЯДОМ (см. _start)
    и делает другую работу - его наследуют ВНУКИ (воркеры пула на Windows
    рождаются заново, своей командной строки этот флаг им не передаёт).

    cmd-тикет с не-python argv[0] не трогаем: интерпретатор там чужой, и
    навязывать ему флаг питона значило бы сломать запуск. Идемпотентна:
    повторный вызов флаг не задваивает.
    """
    if not argv:
        return argv
    exe = os.path.basename(str(argv[0])).lower()
    if not exe.startswith("python"):
        return argv
    if "utf8" in argv[1:4]:            # уже задан (наш же прошлый проход)
        return argv
    return [argv[0], "-X", "utf8", *argv[1:]]


def campaign_token(t: Ticket) -> str | None:
    """Имя фермского namespace кампании (campaign_watch_<token>).

    Та же схема, что у оптимизатора: каталог прогона без 'run_catalog' и
    с разделителями через подчёркивание - run_catalog/T61_X\\fold3_IS ->
    T61_X_fold3_IS.
    """
    cat = (t.args or {}).get("catalog_dir")
    if not cat or t.type != "campaign":
        return None
    parts = [p for p in str(cat).replace("\\", "/").split("/")
             if p and p != "run_catalog"]
    return "_".join(parts) or None


def reap_remote(t: Ticket, log=None) -> None:
    """Снести воркеров кампании НА ФЕРМЕ после того, как её убили здесь.

    ЗАЧЕМ (инцидент 2026-08-12 06:34). Кампания убирает за собой сама - в
    `finally` она делает pkill по своему токену. Но снятие тикета убивает
    её дерево процессов ЖЁСТКО (kill, не terminate), а SIGKILL не
    исполняет finally. Поэтому снятая кампания оставила на ферме свой
    batch_runner и четырёх воркеров: они доели память до 45 ГБ из 46,
    давление ввода-вывода держалось на 80% при потолке политики 20, и
    sshd перестал успевать завершать рукопожатие - ферма выглядела
    недоступной. Убийца обязан убирать за убитым: только демон знает, что
    процесс сняли, а не что он вышел сам.

    Лизинг в batch_runner в конце концов снял бы их и сам, но «в конце
    концов» на полной памяти - это часы простоя фермы.
    """
    log = log or _log_flush          # _log_flush объявлен ниже по файлу
    token = campaign_token(t)
    if not token or not (t.args or {}).get("remote"):
        return
    host = (t.args or {}).get("remote_host") or "worker@192.0.2.40"
    try:
        r = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=20", host,
             f"pkill -9 -f 'campaign_watch_{token}' || true"],
            capture_output=True, text=True, timeout=60)
        log(f"[manager] {t.id}: ферма подчищена по токену {token} "
            f"(rc={r.returncode})")
    except Exception as e:                              # noqa: BLE001
        # Ферма может быть недоступна ровно потому, что её завалили - тогда
        # лизинг остаётся вторым рубежом, а мы говорим об этом вслух.
        log(f"[manager] {t.id}: ферму подчистить НЕ УДАЛОСЬ "
            f"({type(e).__name__}: {str(e)[:80]}) - остаются лизинг и "
            f"генерационный фенс следующего запуска")


def kill_tree(pid: int) -> None:
    """Убить процесс и всех потомков (кампании плодят воркеров)."""
    try:
        parent = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return
    procs = parent.children(recursive=True) + [parent]
    for p in procs:
        try:
            p.kill()
        except psutil.NoSuchProcess:
            pass
    psutil.wait_procs(procs, timeout=10)


def _log_flush(*args) -> None:
    print(*args, flush=True)  # под Start-Process-редиректом print буферизуется


class AdoptedProc:
    """Хендл на процесс, ПЕРЕЖИВШИЙ демона (усыновление при рестарте).

    Ведёт себя как Popen ровно в том, что нужно демону: .pid и .poll().
    psutil.Process.wait(timeout=0) на Windows возвращает НАСТОЯЩИЙ код
    выхода даже для не-потомка, поэтому усыновлённый тикет закрывается
    так же честно, как свой собственный. Там, где кода не узнать (POSIX
    для не-потомка), возвращается 0 с пометкой в логе: тикет, чей
    процесс дожил до конца, разумнее считать выполненным, чем ронять
    его задним числом, а честная неопределённость должна быть видна.
    """

    UNKNOWN_RC = 0

    def __init__(self, pid: int, log=_log_flush):
        self.pid = pid
        self._p = psutil.Process(pid)
        self._log = log

    def poll(self):
        try:
            rc = self._p.wait(timeout=0)
        except psutil.TimeoutExpired:
            return None
        except psutil.NoSuchProcess:
            return self.UNKNOWN_RC
        if rc is None:
            self._log(f"[manager] усыновлённый pid={self.pid} завершился, "
                      f"кода выхода не узнать - считаю успехом")
            return self.UNKNOWN_RC
        return int(rc)


class Daemon:
    def __init__(self, queue_dir: str = DEFAULT_QUEUE_DIR, log=_log_flush,
                 slots: int = 1, pairing: str = "light",
                 max_remote_users: int = 0):
        self.q = QueueStore(queue_dir)
        self.log = log
        self.slots = max(1, int(slots))
        self.pairing = pairing if pairing in PAIRING_STAGES else "light"
        self.max_remote_users_override = max(0, int(max_remote_users))
        #: ticket_id -> Popen | AdoptedProc. Порядок вставки = порядок
        #: запуска, на нём же строится выбор жертвы при равных приоритетах.
        self._procs: dict = {}

    # --- один такт цикла (тестируемо) ---
    def step(self) -> None:
        self._maybe_kill_disowned()
        self._reap()
        self._maybe_preempt()
        self._maybe_start()

    # --- вспомогательное: леджер -------------------------------------
    def _footprint(self, t: Ticket) -> Footprint:
        return derive_footprint({"id": t.id, "type": t.type, "args": t.args})

    def _running_footprints(self, exclude: str | None = None) -> list:
        out = []
        for tid in list(self._procs):
            if tid == exclude:
                continue
            try:
                out.append(self._footprint(self.q.get(tid)))
            except Exception:            # noqa: BLE001
                # Тикет не прочесть - считаем его ДОРОГИМ (эксклюзив), а не
                # бесплатным: неизвестная нагрузка не должна открывать слот.
                out.append(Footprint(tid, exclusive=True))
        return out

    def _disk_free(self) -> dict:
        try:
            free = shutil.disk_usage(os.path.realpath(CACHE_DIR)).free / 2**30
            return {"local": free}
        except OSError:
            return {}                    # неизвестно != полно (см. admission)

    def _admit_fp(self, fp: Footprint, running: list):
        return admit(fp, running, slots=self.slots,
                     disk_free_gb=self._disk_free(),
                     **{**PAIRING_STAGES[self.pairing],
                        **({"max_remote_users": self.max_remote_users_override}
                           if self.max_remote_users_override else {})})

    def _admit(self, t: Ticket, running: list):
        return self._admit_fp(self._footprint(t), running)

    #: refusal reasons that a smaller ask could fix. Everything else -
    #: pairing stage, campaign token, exclusivity, slots, disk, ssh budget -
    #: is a rule about WHAT may run, not HOW BIG it may be, and shrinking
    #: the candidate must never be a way around it.
    _SIZE_REASONS = ("GB", "ceiling")

    def _plan(self, t: Ticket, running: list):
        """(decision, clamped workers per machine or None).

        CLAMP, DON'T JUST REFUSE (design T59 §4.2, missing until the first
        live run on 2026-08-11): a campaign sizes itself from free RAM at
        ENQUEUE time, and with the T29 look-ahead its ticket can wait hours
        before starting. Judging that stale ask as all-or-nothing left the
        second slot permanently empty - "local: 45.1 + 27.2 > 70.0" is not
        "this cannot run", it is "this cannot run AT THAT SIZE".

        AND ON AN EMPTY FLEET TOO (2026-08-12). The clamp used to be skipped
        whenever nothing was running (`not running`), on the reasoning that
        an empty machine has nothing to argue with. That made an oversized
        ask permanently unrunnable rather than merely smaller: the ledger
        refused it, no clamp was attempted, and the ticket sat in the queue
        forever. It also forced every driver to pre-size itself from a
        snapshot of free RAM taken hours earlier on a THIRD machine - which
        is how gold fold8 got 1 farm worker on a 120-core box and held it
        for 25 hours. Sizing belongs here, at admission, with fresh numbers;
        a driver may now declare the host CEILING and be cut down to fit.
        """
        fp = self._footprint(t)
        d = self._admit_fp(fp, running)
        if d or t.type != "campaign":
            return d, None
        if not any(k in d.reason for k in self._SIZE_REASONS):
            return d, None
        allowed = clamp_workers(fp, running, budgets=default_budgets())
        # every machine the candidate NEEDS must keep at least one worker:
        # a campaign CLAMPED to zero on a machine it asked for is not a
        # smaller campaign, it is a different execution mode.
        # T-244 draws the line the other way round: a ticket that ASKED for
        # zero local workers never has "local" in `allowed` at all (the
        # footprint carries no local ask), so it passes here untouched and
        # only the farm side of the ledger decides it. Asked-for zero and
        # clamped-to-zero are different things, and only the second is a
        # crippled run.
        if not allowed or any(v < 1 for v in allowed.values()):
            return d, None
        small = Footprint(fp.ticket_id, token=fp.token, asks={
            m: MachineAsk(allowed[m], fp.ask(m).per_worker_gb) for m in allowed})
        d2 = self._admit_fp(small, running)
        return (d2, allowed) if d2 else (d, None)

    # --- такты --------------------------------------------------------
    def _maybe_kill_disowned(self) -> None:
        """A `manager pause/cancel <id>` on a running ticket runs in a
        SEPARATE OS process (the CLI) - it has no handle on our Popen, so
        it can only rewrite the ticket's JSON to paused/cancelled. Notice
        that mismatch here, on our own poll loop, and actually kill the
        real subprocess. Runs first in step(), so _reap() never sees a
        process that has already been disowned this way."""
        for tid, proc in list(self._procs.items()):
            try:
                current = self.q.get(tid)
            except OSError as e:
                self.log(f"[manager] {tid}: тикет не читается ({e!r}), "
                         f"процесс не проверить на disowned - оставляю как есть")
                continue
            if current.state == "running":
                continue
            self.log(f"[manager] {tid} стал {current.state!r} извне "
                     f"(ручной pause/cancel) - убиваю живой процесс "
                     f"pid={proc.pid}")
            kill_tree(proc.pid)
            self._procs.pop(tid, None)
            reap_remote(current, self.log)

    def _reap(self) -> None:
        """Завершившийся процесс -> done/failed.

        Запись из реестра снимается СРАЗУ, как только известно, что
        процесс завершился - ДО любой попытки записать это в тикет.
        STATE.md KNOWN ISSUE (2026-07-14): раньше сброс шёл ПОСЛЕ
        mark_done()/mark_failed(), а `manager pause/cancel <id>` на живом
        тикете переписывает только JSON, процесс не убивает - когда тот
        потом сам завершался, mark_done/failed пытались перевести уже
        paused/cancelled тикет, queue_store запрещает такой переход и
        кидает TransitionError ДО сброса - следующий такт видел тот же
        завершённый процесс, пытался снова, и так навсегда: демон
        выглядел живым, но _maybe_start() больше не вызывался."""
        for tid, proc in list(self._procs.items()):
            rc = proc.poll()
            if rc is None:
                continue
            self._procs.pop(tid, None)
            try:
                current = self.q.get(tid)
            except OSError as e:
                self.log(f"[manager] {tid}: тикет не читается ({e!r}), "
                         f"процесс завершился - отмечать нечего")
                continue
            if current.state != "running":
                # тронут вручную (pause/cancel) пока процесс ещё шёл - это
                # уже финальное решение оператора, done/failed поверх него
                # не пишем (и не смогли бы - queue_store это запретит).
                self.log(f"[manager] {tid}: процесс завершился, но тикет уже "
                         f"{current.state!r} (изменён вручную) - "
                         f"mark_done/failed пропущен")
                continue
            if rc == 0:
                self.q.mark_done(tid)
                self.log(f"[manager] {tid} done")
            else:
                self.q.mark_failed(tid, f"exit code {rc}")
                self.log(f"[manager] {tid} FAILED (exit {rc})")

    def _maybe_preempt(self) -> None:
        if not self._procs:
            return
        challenger = self.q.next_runnable("local")
        if challenger is None:
            return
        victims = []
        for tid in self._procs:
            try:
                t = self.q.get(tid)
            except OSError:
                continue
            if t.preemptible:
                victims.append(t)
        if not victims:
            return                        # только MT5-проходы и им подобные
        victim = min(victims, key=lambda t: (t.priority, t.created_at))
        if challenger.priority <= victim.priority:
            return
        # Кандидат уже влезает без жертв? Тогда вытеснять нечего - слот
        # откроет обычный _maybe_start.
        if len(self._procs) < self.slots and self._admit(
                challenger, self._running_footprints()):
            return
        # ГАРАНТИЯ ОСМЫСЛЕННОСТИ ЖЕРТВЫ: убить работу и после этого не
        # суметь запустить челленджера - чистая потеря. У v1 такого риска
        # не было (машина освобождалась целиком), у двух слотов есть.
        rest = self._running_footprints(exclude=victim.id)
        d = self._admit(challenger, rest)
        if not d:
            self.log(f"[manager] вытеснение ОТМЕНЕНО: даже без {victim.id} "
                     f"кандидат {challenger.id} не проходит допуск ({d.reason})")
            return
        proc = self._procs.get(victim.id)
        self.log(f"[manager] preempt {victim.id} (prio {victim.priority}) "
                 f"<- {challenger.id} (prio {challenger.priority})")
        if proc is not None:
            kill_tree(proc.pid)
        self._procs.pop(victim.id, None)
        self.q.pause(victim.id)           # kill+paused = резюмируемо
        reap_remote(victim, self.log)

    def _maybe_start(self) -> None:
        started_any = False
        while len(self._procs) < self.slots:
            t = self.q.next_runnable("local")
            if t is None:
                break
            running = self._running_footprints()
            d, clamped = self._plan(t, running)
            if not d:
                if self._procs:
                    self.log(f"[manager] {t.id} ждёт: {d.reason}")
                break                     # очередь по приоритету: не перепрыгиваем
            if not self._start(t, running, clamped):
                break
            started_any = True
        if not self._procs and not started_any:
            self._warn_orphans()

    def _warn_orphans(self) -> None:
        """тикеты, которые НИКТО не исполнит (демон исполняет только local) -
        виснут молча; предупредить громко (раз в тикет)."""
        if self.q.next_runnable("local") is not None:
            return
        for orphan in self.q.list(states=("queued",)):
            if "local" not in orphan.machines and not any(
                    "нет исполнителя" in e for _, e in orphan.history):
                orphan.history.append([time.time(),
                                       "нет исполнителя: machines без local"])
                self.q._write(orphan)
                self.log(f"[manager] ВНИМАНИЕ: {orphan.id} требует машины "
                         f"{orphan.machines} - демон исполняет только local")

    def _start(self, t: Ticket, running: list, clamped: dict | None = None) -> bool:
        # ПОРЧЕНЫЙ ТИКЕТ НЕ ДОЛЖЕН КЛИНИТЬ ОЧЕРЕДЬ (2026-07-28: тикет с
        # field_bounds неверного формата ронял build_typed_argv, step()
        # падал ЦЕЛИКОМ каждые 15с, и вся очередь стояла, пока человек не
        # нашёл виновника руками - третий клин демона за сутки). Сборка
        # argv падает -> тикет failed с причиной, очередь едет дальше.
        self._clamp_ticket(t, running, clamped)
        try:
            argv, cwd = build_argv(t)
        except Exception as e:  # noqa: BLE001
            # mark_failed обёрнут ОТДЕЛЬНО (01.09, T-188): 28.07 этот
            # обработчик уже чинил "порченый тикет клинит очередь", но сам
            # mark_failed кидал TransitionError на queued-тикете, и клин
            # просто переехал этажом ниже. Пояс и подтяжки: переход
            # queued->failed теперь разрешён в queue_store, А ЕСЛИ какой-то
            # переход снова запретят - шаг переживёт и это, записав причину.
            try:
                self.q.mark_failed(t.id,
                                   f"argv build failed: {type(e).__name__}: {e}")
            except Exception as e2:  # noqa: BLE001
                self.log(f"[manager] {t.id}: и провалить не смог "
                         f"({type(e2).__name__}: {e2}) - пропускаю тикет")
            self.log(f"[manager] {t.id} FAILED at argv build: "
                     f"{type(e).__name__}: {e}")
            return True                   # слот свободен, пробуем следующий
        argv = force_utf8_argv(argv)      # T-125: лог тикета в UTF-8, не по локали
        # ENV ДЛЯ ВНУКОВ (T-125). Флаг -X utf8 выше кроет главный процесс
        # кампании - тот, что печатает [continuous]/[mem-calibration]. Но
        # локальный пул на Windows рождает воркеров ЗАНОВО (spawn), своей
        # командной строки главный процесс им не передаёт; PYTHONUTF8
        # наследуется через окружение и кроет их тоже. setdefault, а не
        # присваивание: осознанно выставленное оператором не перетираем.
        env = dict(os.environ)
        env.setdefault("PYTHONUTF8", "1")
        log_path = os.path.join(self.q.dir, f"{t.id}.log")
        logf = open(log_path, "ab")
        creation = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
        proc = subprocess.Popen(argv, cwd=cwd, stdout=logf, stderr=logf,
                                creationflags=creation, env=env)
        logf.close()  # дочерний держит свой дескриптор
        self._procs[t.id] = proc
        self.q.mark_running(t.id, proc.pid)
        self.log(f"[manager] start {t.id} pid={proc.pid} "
                 f"[{len(self._procs)}/{self.slots}]: "
                 f"{' '.join(map(str, argv))}")
        return True

    def _clamp_ticket(self, t: Ticket, running: list,
                      allowed: dict | None = None) -> None:
        """Ужать воркеров кандидата до ОСТАТКА леджера перед запуском.

        Именно это превращает «влезает» в «безопасно»: кампания сама
        сайзится по свободной памяти В МОМЕНТ ПОСТАНОВКИ В ОЧЕРЕДЬ, а с
        опережающим запуском фолда (Т29) тикет ждёт часами - к старту
        его число воркеров относится к другой машине, чем та, что есть.

        И НА ПУСТОЙ МАШИНЕ ТОЖЕ (12.08.2026, поймано живым прогоном через
        десять минут после того, как я «починил» это в _plan и не заметил
        близнеца здесь). Стояло `if not running: return` - то есть когда
        флот пуст, посчитанный зажим МОЛЧА выбрасывался. Первая же кампания
        после переделки уехала с потолком 24 фермских воркера при бюджете
        на 12: леджер посчитал верно, _plan вернул верно, а запуск взял
        необрезанный тикет. Ровно тот же short-circuit и ровно та же цена -
        пустая машина считалась местом, где размер не важен.

        ШИРИНА ФЕРМЫ ТЕПЕРЬ ПЕРЕСЧИТЫВАЕТСЯ В ОБЕ СТОРОНЫ (T-124, 21.08.2026),
        и это не смягчение зажима, а его завершение. Зажим умел только
        СУЖАТЬ - то есть лечил ровно половину болезни, ради которой написан:
        «к старту число воркеров относится к другой машине, чем та, что
        есть». Машина ведь меняется и ВВЕРХ. 17.08 ферма выросла с 46 ГБ до
        188, а 21.08 в очередь вернулись 29 тикетов от 13.08 (T-018), и
        каждый принёс ширину, посчитанную против старого железа: 3, 4, 7, 10
        удалённых слотов при потолке 48. Все эти числа воспроизводятся как
        `(46 - 6) // (remote_mem_per_worker_mb / 1024)` - до единицы, на всех
        пяти разных значениях. Замер живого прогона: load 3.7 на 120 ядрах,
        занято 12 ГБ из 188.
        Поэтому у КАМПАНИИ число в тикете - устаревший приор, а не просьба:
        леджер спрашивает потолок железа и считает остаток сам. Локальную
        сторону НЕ трогаем сознательно - там потолок диск, а не память
        (см. комментарий в admission.default_budgets).
        Клапан для осознанно узкой просьбы: `remote_max_workers_pinned: true`
        в args - тогда старое поведение, только сужение.

        РАСШИРЯЕМСЯ НЕ ДО ПОТОЛКА, А ДО СВОЕЙ ДОЛИ. Стадия спаривания уже
        говорит, скольким кампаниям разрешено делить ферму
        (`max_remote_users`), и жадное расширение до потолка молча отменило
        бы стадию `full`: первая кампания забирала бы машину целиком, а
        вторая не влезала бы никогда. Доля - потолок, делённый на это число.
        """
        if t.type != "campaign":
            return
        want = self._footprint(t)
        widen_farm = (t.args.get("remote", False)
                      and not t.args.get("remote_max_workers_pinned", False))
        if widen_farm:
            # спрашиваем леджер про ПОТОЛОК ЖЕЛЕЗА, а не про число из тикета
            # T-244 (07.09.2026): the --max-remote-users override must reach
            # the share too. It used to raise only the count of feeders, while
            # the clamp kept dividing the farm by the stage's 2: two tickets of
            # 52 declared workers held the whole memory ledger (180 of 183 GB)
            # and the third feeder waited on "farm: 180.2 + 275.6 > 182.7".
            share = max(1, int(self.max_remote_users_override
                               or PAIRING_STAGES[self.pairing]["max_remote_users"]))
            want.asks["farm"] = replace(
                want.ask("farm"),
                workers=max(1, host_ceiling("farm") // share))
            allowed = None          # прежний расчёт считался по узкой просьбе
        if allowed is None:
            allowed = clamp_workers(want, running, budgets=default_budgets())
        changed, narrowed, grown = [], [], []
        for machine, key in (("local", "max_workers"),
                             ("farm", "remote_max_workers")):
            if machine not in allowed:
                continue
            cur = int(t.args.get(key) or 0)
            new = int(allowed[machine])
            grew = widen_farm and machine == "farm" and new > cur
            if cur and (new < cur or grew):
                t.args[key] = new
                changed.append(f"{key} {cur} -> {new}")
                (grown if grew else narrowed).append(f"{key} {cur} -> {new}")
        if changed:
            # ДВЕ РАЗНЫЕ ФРАЗЫ, и это не косметика: по журналу тикета потом
            # отвечают на вопрос «почему прогон шёл такой ширины», а
            # «сузил» и «расширил» - разные ответы. Один такт умеет и то и
            # другое сразу (локальную сторону ужать, фермскую расширить),
            # поэтому обе фразы пишутся рядом, а не выбирается одна.
            parts = []
            if narrowed:
                parts.append("леджер сузил запрос: " + "; ".join(narrowed))
            if grown:
                parts.append("леджер расширил запрос: " + "; ".join(grown))
            t.history.append([time.time(), ". ".join(parts)])
            self.q._write(t)
            self.log(f"[manager] {t.id}: {'; '.join(changed)} (остаток леджера)")

    # --- вечный цикл ---
    def run_forever(self, poll_sec: float = 15.0) -> None:
        self.log(f"[manager] daemon up, queue={self.q.dir}, "
                 f"slots={self.slots}, pairing={self.pairing}")
        self._recover_running()
        while True:
            try:
                self.step()
            except Exception as e:  # демон не умирает от одного плохого тикета
                self.log(f"[manager] step error: {e!r}")
            time.sleep(poll_sec)

    def _recover_running(self) -> None:
        """Блэкаут-восстановление И усыновление переживших демона.

        Мёртвый owner_pid - процесс не пережил перезагрузку, тикет назад
        в очередь. ЖИВОЙ owner_pid - процесс пережил демона: усыновляем,
        иначе демон запустит следующий тикет поверх работающего (именно
        так неуправляемая двойная загрузка возникала сама - см. модуль).
        PID переиспользуются, поэтому личность подтверждается командной
        строкой; не подтвердилась - считаем мёртвым и возвращаем в
        очередь (лучше лишний перезапуск, чем слежка за чужим процессом).
        """
        for t in self.q.list(states=("running",)):
            if t.owner_pid is None or not psutil.pid_exists(t.owner_pid):
                self.q.pause(t.id)
                self.q.resume(t.id)
                self.log(f"[manager] осиротевший {t.id} возвращён в очередь")
                continue
            if not self._pid_matches(t):
                self.log(f"[manager] {t.id}: pid={t.owner_pid} жив, но это ЧУЖОЙ "
                         f"процесс (PID переиспользован) - тикет в очередь")
                self.q.pause(t.id)
                self.q.resume(t.id)
                continue
            self._procs[t.id] = AdoptedProc(t.owner_pid, self.log)
            self.log(f"[manager] {t.id} УСЫНОВЛЁН (pid={t.owner_pid} пережил "
                     f"демона) - слежу за ним, футпринт учтён")

    def _pid_matches(self, t: Ticket) -> bool:
        """Та ли это работа, что записана в тикете."""
        try:
            cl = " ".join(psutil.Process(t.owner_pid).cmdline())
        except Exception:                 # noqa: BLE001
            return False
        if not cl:
            return False
        catalog = (t.args or {}).get("catalog_dir")
        if catalog:
            # каталог кампании уникален на прогон - лучшая подпись, чем имя
            # модуля, которое одинаково у всех кампаний
            return os.path.basename(str(catalog).rstrip("\\/")) in cl
        try:
            argv, _cwd = build_argv(t)
        except Exception:                 # noqa: BLE001
            return False
        tokens = [str(x) for x in argv[1:4]]
        return all(tok in cl for tok in tokens if tok)


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--queue-dir", default=DEFAULT_QUEUE_DIR)
    ap.add_argument("--poll-sec", type=float, default=15.0)
    ap.add_argument("--slots", type=int, default=1,
                    help="сколько тикетов исполнять одновременно "
                         "(1 = поведение v1 в точности)")
    ap.add_argument("--max-remote-users", type=int, default=0,
                    help="поверх ступени: сколько кампаний могут пользоваться "
                         "фермой одновременно (0 = взять из ступени). Кап "
                         "существует из-за клина sshd 09.07, который делали "
                         "ДЕСЯТКИ логинов; 2-3 батч-сессии - далеко от него.")
    ap.add_argument("--pairing", choices=sorted(PAIRING_STAGES), default="light",
                    help="кому разрешено делить машину: light - кампания + "
                         "лёгкий тикет; campaign - две кампании, ферму "
                         "использует одна; full - обе с делением бюджета фермы")
    args = ap.parse_args()
    Daemon(args.queue_dir, slots=args.slots,
           pairing=args.pairing,
           max_remote_users=args.max_remote_users).run_forever(args.poll_sec)


if __name__ == "__main__":
    main()
