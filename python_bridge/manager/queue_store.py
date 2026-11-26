# -*- coding: utf-8 -*-
"""Файловая очередь тикетов менеджера (TESTER_CONCEPT §7, А1, v1).

Хранилище: каталог (по умолчанию run_catalog/_queue) с JSON-файлом на
тикет, атомарная запись tmp+fsync+os.replace - читается глазами, чинится
руками. Никакой БД: объёмы - десятки тикетов.

Про «переживает блэкаут»: так здесь было написано до 07.08.2026, и это
было неправдой без fsync. tmp+replace защищает от ПОЛУЗАПИСАННОГО файла
(другой процесс никогда не увидит половину JSON), но не от потери данных
при обрыве питания: replace упорядочивает переименование, а не запись
содержимого. Обрыв в 16:07 оставил тикет с правильным именем и размером,
целиком забитый нулями. Теперь fsync стоит до replace.

Это БИБЛИОТЕКА (закладка под GUI, решение пользователя 10.07): CLI и
демон - тонкие потребители; будущий GUI читает те же файлы через этот
же API и ничего не переписывает.

Семантика состояний:
    queued -> running -> done | failed
    queued|running -> paused -> queued (resume)
    queued|paused -> cancelled
Пауза RUNNING-тикета означает «демон убил процесс, задача резюмируема
своей же командой» (кампании/бенчи kill-протестированы); тикеты типа
verify_mt5 демон не вытесняет (MT5-проход не переживает kill) - это
знание демона, не хранилища.

pause()/cancel() здесь - тонкая запись JSON; они могут выполняться в
ОТДЕЛЬНОМ процессе (CLI) от живого демона и не имеют доступа к его
subprocess-хендлу, так что реальный kill они сделать не могут напрямую.
Если тронутый тикет - именно тот, что демон сейчас исполняет, демон сам
замечает расхождение (тикет уже не "running") на следующем step() и
убивает процесс - см. daemon._maybe_kill_disowned() (тот же kill_tree(),
что и при вытеснении, просто триггер другой).
"""

from __future__ import annotations

import json
import os
import statistics
import sys
import time
import uuid
from dataclasses import asdict, dataclass, field

DEFAULT_QUEUE_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "run_catalog", "_queue")

STATES = ("queued", "running", "paused", "done", "failed", "cancelled")
_ALLOWED = {
    # queued -> failed РАЗРЕШЁН с 01.09 (T-188): тикет, у которого не
    # собрался argv, провален ЧЕСТНО, не начав исполняться. До этого запрет
    # превращал защиту от порченого тикета в сам клин: _start ловил ошибку
    # сборки, звал mark_failed, ТОТ кидал TransitionError, step умирал - и
    # так каждый такт, вечно, с ЛЮБЫМ тикетом впереди очереди. Демон
    # выглядел живым (CPU шёл), очередь стояла. Ровно тот сценарий, что
    # описан в _reap() как побеждённый 14.07 - вернулся с другой дверью.
    "queued": {"running", "paused", "cancelled", "failed"},
    "running": {"done", "failed", "paused"},
    "paused": {"queued", "cancelled"},
    "done": set(),
    "failed": {"queued"},   # ручной ретрай: requeue
    "cancelled": set(),
}


class GateRefused(RuntimeError):
    """T-065 (патч A): постановка тикета отвергнута воротами Т38/Т41 в
    режиме enforce. Исключение, а не код возврата: отказ обязан долететь
    до ЛЮБОЙ из пяти дорог постановки (GUI, сценарий, gap_to_ticket,
    query_catalog), а не только до CLI, который печатает вердикты сам."""


class TransitionError(RuntimeError):
    pass


@dataclass
class Ticket:
    id: str
    type: str                      # campaign | bench | recompute | verify_mt5 | py_verify | fetch_ticks | cmd
    args: dict                     # аргументы конкретного типа (командная строка строится демоном)
    priority: int = 0              # больше = важнее
    state: str = "queued"
    machines: list = field(default_factory=lambda: ["local"])  # где можно исполнять
    preemptible: bool = True       # False = демон не вытесняет (verify_mt5)
    created_at: float = 0.0
    started_at: float | None = None
    finished_at: float | None = None
    owner_pid: int | None = None
    note: str = ""                 # причина фейла / комментарий оператора
    history: list = field(default_factory=list)  # [(ts, событие)] - аудит


class QueueStore:
    def __init__(self, queue_dir: str = DEFAULT_QUEUE_DIR):
        self.dir = queue_dir
        self._warned_bad: set = set()   # см. list(): ворчим по разу на файл
        os.makedirs(self.dir, exist_ok=True)

    # --- низкоуровневое ---
    def _path(self, ticket_id: str) -> str:
        return os.path.join(self.dir, f"{ticket_id}.json")

    def _write(self, t: Ticket) -> None:
        path = self._path(t.id)
        tmp = f"{path}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(asdict(t), f, ensure_ascii=False, indent=1)
            # FSYNC, НЕ ПРОСТО REPLACE (2026-08-07, обрыв питания в 16:07):
            # tmp+replace защищает от ПОЛОВИНЧАТОГО файла, но не от потери
            # данных - replace упорядочивает переименование, а не запись.
            # При обрыве питания переименование дошло до диска, а содержимое
            # нет, и тикет 20260807_065614 воскрес как 760 байт нулей: имя
            # на месте, внутри пусто. Без fsync атомарность здесь мнимая.
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)

    def get(self, ticket_id: str) -> Ticket:
        with open(self._path(ticket_id), encoding="utf-8") as f:
            return Ticket(**json.load(f))

    def list(self, states: tuple | None = None) -> list[Ticket]:
        """Все тикеты, отсортированные как их видит демон: приоритет
        (убыв.), затем время постановки (возр.)."""
        out = []
        for name in os.listdir(self.dir):
            if not name.endswith(".json"):
                continue
            try:
                with open(os.path.join(self.dir, name), encoding="utf-8") as f:
                    t = Ticket(**json.load(f))
            except (json.JSONDecodeError, TypeError, OSError) as e:
                # не валим list из-за полузаписанного/чужого файла, но и НЕ
                # прячем: молча пропущенный тикет - это тихо пропавшая из
                # очереди работа (класс "очередь встала без причины"). Ворчим
                # один раз на файл за процесс, чтобы не залить лог.
                if name not in self._warned_bad:
                    self._warned_bad.add(name)
                    print(f"[queue] тикет {name} нечитаем ({type(e).__name__}) - "
                          f"пропускаю; если он был живой работой, её надо ставить заново",
                          file=sys.stderr, flush=True)
                continue
            if states is None or t.state in states:
                out.append(t)
        out.sort(key=lambda t: (-t.priority, t.created_at))
        return out

    # --- жизненный цикл ---
    def add(self, type: str, args: dict, priority: int = 0,
            machines: list | None = None, preemptible: bool = True,
            note: str = "") -> Ticket:
        # ВОРОТА Т38/Т41 НА САМОЙ УЗКОЙ ТОЧКЕ (T-065, патч A). Тикет попадает
        # в очередь ПЯТЬЮ дорогами (CLI, кнопка GUI, запуск сценария,
        # gap_to_ticket, query_catalog), а ворота до 23.08 стояли только на
        # CLI - этажом выше. Дорога, уже прошедшая ворота, несёт расписку
        # args["launch_gates"] и повторно не проверяется; остальные проходят
        # здесь. Сломанные ворота не имеют права ронять постановку (fail-open,
        # тот же предохранитель, что у CLI), но отказ в enforce обязан
        # долететь до вызывающего - для этого GateRefused, а не код возврата.
        # NB имя параметра `type` затеняет builtin - в обработчике исключений
        # только exc.__class__.__name__, вызов type(exc) вызвал бы строку.
        if type == "campaign" and "launch_gates" not in (args or {}):
            try:
                from . import launch_gates as G
                verdicts = G.check_ticket(
                    type, args or {},
                    skip_screen=(args or {}).get("skip_screen"),
                    below_floor_ack=(args or {}).get("below_floor_ack"))
                enforce = G.enforcing()
                for line in G.format_lines(verdicts, enforce):
                    print(line, file=sys.stderr, flush=True)
                if verdicts:
                    args["launch_gates"] = G.gate_record(verdicts, enforce)
                if enforce and any(v.blocks for v in verdicts):
                    raise GateRefused("; ".join(
                        v.message for v in verdicts if v.blocks))
            except GateRefused:
                raise
            except Exception as exc:                        # noqa: BLE001
                print(f"[ВОРОТА] СБОЙ приёмки в QueueStore.add "
                      f"({exc.__class__.__name__}: {str(exc)[:160]}) - ставлю "
                      f"тикет без проверки (fail-open)",
                      file=sys.stderr, flush=True)
        now = time.time()
        t = Ticket(
            id=f"{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}",
            type=type, args=args, priority=priority,
            machines=machines or ["local"], preemptible=preemptible,
            created_at=now, note=note,
            history=[[now, "queued"]],
        )
        self._write(t)
        return t

    def _transition(self, ticket_id: str, new_state: str, event: str, **updates) -> Ticket:
        t = self.get(ticket_id)
        if new_state not in _ALLOWED.get(t.state, set()):
            raise TransitionError(f"{ticket_id}: {t.state} -> {new_state} запрещён")
        t.state = new_state
        for k, v in updates.items():
            setattr(t, k, v)
        t.history.append([time.time(), event])
        self._write(t)
        return t

    def mark_running(self, ticket_id: str, owner_pid: int) -> Ticket:
        return self._transition(ticket_id, "running", f"running pid={owner_pid}",
                                owner_pid=owner_pid, started_at=time.time())

    def mark_done(self, ticket_id: str) -> Ticket:
        return self._transition(ticket_id, "done", "done",
                                finished_at=time.time(), owner_pid=None)

    def mark_failed(self, ticket_id: str, reason: str) -> Ticket:
        return self._transition(ticket_id, "failed", f"failed: {reason}",
                                finished_at=time.time(), owner_pid=None, note=reason)

    def pause(self, ticket_id: str) -> Ticket:
        return self._transition(ticket_id, "paused", "paused", owner_pid=None)

    def resume(self, ticket_id: str) -> Ticket:
        return self._transition(ticket_id, "queued", "resumed")

    def requeue_failed(self, ticket_id: str) -> Ticket:
        return self._transition(ticket_id, "queued", "requeued after failure")

    def cancel(self, ticket_id: str) -> Ticket:
        t = self.get(ticket_id)
        if t.state == "running":
            # No direct running->cancelled edge (only queued|paused->
            # cancelled) - route through pause() first. This also doubles
            # as the signal a live daemon's poll loop watches for: cancel()
            # may run in a separate CLI process with no handle on the
            # daemon's real subprocess, so here it can only rewrite the
            # ticket JSON - the daemon notices the state changed out from
            # under it on its next step() and kills the real process
            # (see daemon._maybe_kill_disowned).
            self.pause(ticket_id)
        return self._transition(ticket_id, "cancelled", "cancelled")

    def set_priority(self, ticket_id: str, priority: int) -> Ticket:
        t = self.get(ticket_id)
        t.priority = priority
        t.history.append([time.time(), f"priority={priority}"])
        self._write(t)
        return t

    # --- для демона/статуса ---
    def next_runnable(self, machine: str) -> Ticket | None:
        """Самый приоритетный queued-тикет, которому разрешена machine."""
        for t in self.list(states=("queued",)):
            if machine in t.machines:
                return t
        return None

    def failed_recently(self, max_age_sec: float = 24 * 3600.0,
                        now: float | None = None) -> list[Ticket]:
        """FAILED-тикеты моложе max_age_sec, свежайший первым (T-209).

        Провалившийся тикет - это не «не в работе», это ОСТАНОВЛЕННАЯ работа,
        и до 05.09 её не спрашивал никто: `list` по умолчанию показывает
        queued/running/paused, обход здоровья считал бедой только застрявший
        running, а брифинг печатал вывод того же `list`. Тикет
        20260903_070313_7b15b1 простоял failed двенадцать часов, пока сторож
        каждые десять минут докладывал «очередь: норма».

        Окно, а не «все провалы»: без него первый же старый провал звучал бы
        вечно и его перестали бы слышать - ровно то, от чего в сторожевом
        обходе заведено остывание.
        """
        now = time.time() if now is None else now

        def _when(t: Ticket) -> float:
            return t.finished_at or t.started_at or t.created_at or 0.0
        out = [t for t in self.list(states=("failed",))
               if _when(t) >= now - max_age_sec]
        out.sort(key=_when, reverse=True)
        return out

    def eta_sec(self, type: str) -> float | None:
        """Медианная длительность DONE-тикетов того же типа - грубая, но
        честная оценка; уточняется сама по мере накопления карточек."""
        durations = [t.finished_at - t.started_at
                     for t in self.list(states=("done",))
                     if t.type == type and t.started_at and t.finished_at]
        return statistics.median(durations) if durations else None

    def status(self) -> dict:
        """Сводка для CLI/GUI: счётчики по состояниям + очередь по порядку."""
        tickets = self.list()
        counts = {s: 0 for s in STATES}
        for t in tickets:
            counts[t.state] += 1
        return {
            "counts": counts,
            "queued": [{"id": t.id, "type": t.type, "prio": t.priority,
                        "machines": t.machines,
                        "eta_sec": self.eta_sec(t.type)}
                       for t in tickets if t.state == "queued"],
            "running": [{"id": t.id, "type": t.type, "pid": t.owner_pid,
                         "since": t.started_at}
                        for t in tickets if t.state == "running"],
        }
