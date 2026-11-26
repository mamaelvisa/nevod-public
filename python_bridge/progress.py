# -*- coding: utf-8 -*-
"""Прогресс долгого драйвера: «окно N из M, прошло X, осталось ~Y».

ЗАЧЕМ (T-006). scripts/t39_exact_joint.py 14.08 жёг ядро 57 часов, напечатав
пять строк при старте и ни одной после. Отличить его от повесившегося можно
было только ручным замером CPU против настенного времени. Это тот самый класс
«жив, молчит, ничего не делает», на который проект уже потратил больше всего
часов - см. docs/FINDINGS.md, раздел «Диагностика».

Два прибора, потому что у долгой работы две разные формы:

  Progress   есть счётный шаг (фолды, окна, конфиги). Печатает N из M,
             прошедшее и ОЦЕНКУ остатка по средней скорости.
  Heartbeat  счётного шага НЕТ: один монолитный вызов на часы (ровно случай
             t39 - четыре ноги и один run_portfolio). Тогда печатать «N из M»
             нечего, и вопрос меняется: РАБОТАЕТ ли процесс или встал.

Ответ на этот второй вопрос - ПРИРОСТ CPU между ударами. Голое «прошло 20
минут» доказывает лишь то, что жив поток, который его печатает; повесившийся
на блокировке процесс печатал бы то же самое. CPU/wall - та же пара, которой
procwatch судит снаружи, только изнутри она бесплатна и точна:

    прошло 0:20:00, CPU +19.8 мин (99%)   считает
    прошло 0:20:00, CPU +0.1 мин (0%)     ВСТАЛ, смотреть руками

ВРЕМЯ С ПОЛНОЙ ДАТОЙ, как и в python_bridge/proc_ident.py: драйвер живёт
сутками, и часы-минуты без даты старят вчерашнюю строку ровно на сутки.
"""
from __future__ import annotations

import datetime as _dt
import os
import sys
import threading
import time

DEFAULT_EVERY_SEC = 600.0        # приёмка T-006: не реже раза в 10 минут


def _hms(seconds: float) -> str:
    seconds = max(0, int(seconds))
    d, rem = divmod(seconds, 86400)
    h, rem = divmod(rem, 3600)
    m, s = divmod(rem, 60)
    if d:
        return f"{d} сут {h:02d}:{m:02d}:{s:02d}"
    return f"{h:02d}:{m:02d}:{s:02d}"


def _stamp(now: float) -> str:
    return _dt.datetime.fromtimestamp(now).strftime("%Y-%m-%d %H:%M:%S")


# Ниже секунды доля CPU - это шум деления, а не измерение: интервал в
# миллисекунды честно выдавал «260%», и такое число подрывает доверие к
# прибору быстрее, чем его отсутствие (поймано мини-прогоном 15.08).
_MIN_SHARE_WINDOW_SEC = 1.0


def _share(d_cpu: float, d_wall: float) -> str:
    if d_wall < _MIN_SHARE_WINDOW_SEC:
        return ""
    return f" ({100 * d_cpu / d_wall:.0f}%)"


class TreeCpu:
    """CPU этого процесса И ВСЕХ ЕГО ДЕТЕЙ, монотонно.

    Дети обязательны: драйвер, раздающий работу пулу, сам почти не считает, и
    его собственный CPU близок к нулю ровно тогда, когда всё идёт ХОРОШО.

    ПОЧЕМУ НЕ os.times(). Проверено на этой машине 15.08.2026: на Windows
    поля children_user/children_system всегда 0.0 - не «примерно», а ровно
    ноль, молча. То есть замер «с детьми» через os.times() здесь давал бы
    именно тот молчаливый ноль, ради которого весь этот прибор и заведён:
    работающий пул отчитывался бы как «НЕ СЧИТАЕТ».

    МОНОТОННОСТЬ отдельно. psutil видит только ЖИВЫХ детей, поэтому простая
    сумма ПАДАЕТ, когда воркер закончил и вышел, - а отрицательный прирост
    CPU читается как «встал» в самый обычный момент жизни пула. Поэтому
    помним максимум по каждому pid: ушедший ребёнок уносит работу с собой,
    но не уносит её из счёта.
    """

    def __init__(self):
        self._seen: dict[int, float] = {}

    def __call__(self) -> float:
        try:
            import psutil
        except ImportError:                                  # pragma: no cover
            t = os.times()
            return t.user + t.system
        try:
            me = psutil.Process()
            procs = [me] + me.children(recursive=True)
        except Exception:                                    # noqa: BLE001
            return sum(self._seen.values())
        for p in procs:
            try:
                t = p.cpu_times()
                cpu = t.user + t.system
            except Exception:                                # noqa: BLE001
                continue
            if cpu > self._seen.get(p.pid, 0.0):
                self._seen[p.pid] = cpu
        return sum(self._seen.values())


def _cpu_seconds() -> float:
    """Модульный умолчательный замер. Каждый прибор заводит СВОЙ TreeCpu."""
    return TreeCpu()()


class Progress:
    """Счётный прогресс. Печатает не реже every_sec и на каждом шаге не чаще.

    Печать привязана ко ВРЕМЕНИ, а не к номеру шага: шаг тут длится минуты
    или часы, и «каждый десятый» у одного драйвера означает раз в минуту, а
    у другого - раз в сутки.
    """

    def __init__(self, total: int, label: str = "окно", unit: str = "",
                 every_sec: float = DEFAULT_EVERY_SEC, out=None,
                 clock=time.time, cpu=None):
        self.total = int(total)
        self.label = label
        self.unit = unit
        self.every = float(every_sec)
        self.out = out if out is not None else sys.stderr
        self._clock = clock
        # СВОЙ экземпляр TreeCpu на прибор: монотонность живёт в его словаре,
        # и общий модульный вызов её бы не сохранил.
        self._cpu = cpu if cpu is not None else TreeCpu()
        self.done_n = 0
        self.started = clock()
        self._last_print = self.started
        self._last_cpu = self._cpu()

    # --- внутреннее ------------------------------------------------------
    def _line(self, note: str = "") -> str:
        now = self._clock()
        elapsed = now - self.started
        head = f"[{self.label} {_stamp(now)}] {self.done_n} из {self.total}"
        body = f"прошло {_hms(elapsed)}"
        if self.done_n > 0 and self.done_n < self.total:
            rate = elapsed / self.done_n
            body += f", осталось ~{_hms(rate * (self.total - self.done_n))}"
        elif self.done_n == 0:
            # НЕ выдумываем оценку из одного незаконченного шага: пока не
            # закрыт ни один, средней скорости не существует, и «осталось ~0»
            # было бы ложью, а не осторожностью.
            body += ", остаток пока не оценить"
        cpu_now = self._cpu()
        d_cpu = max(0.0, cpu_now - self._last_cpu)
        d_wall = now - self._last_print
        body += f", CPU +{d_cpu / 60:.1f} мин{_share(d_cpu, d_wall)}"
        self._last_cpu = cpu_now
        return f"{head}, {body}{(' - ' + note) if note else ''}"

    def _emit(self, note: str = "") -> None:
        line = self._line(note)
        self._last_print = self._clock()
        print(line, file=self.out, flush=True)

    # --- то, что зовёт драйвер -------------------------------------------
    def start(self, note: str = "") -> None:
        self._emit(note or "старт")

    def tick(self, note: str = "") -> bool:
        """Ничего не закрыто, но время идёт. Зовётся из цикла ожидания.

        Возвращает True, если строка напечатана - удобно для тестов.
        """
        if self._clock() - self._last_print < self.every:
            return False
        self._emit(note)
        return True

    def step(self, n: int = 1, note: str = "") -> None:
        """Шаг закрыт. Печатает ВСЕГДА: закрытый фолд - это событие."""
        self.done_n += n
        self._emit(note)

    def finish(self, note: str = "") -> None:
        now = self._clock()
        print(f"[{self.label} {_stamp(now)}] готово: {self.done_n} из "
              f"{self.total}, всего {_hms(now - self.started)}"
              f"{(' - ' + note) if note else ''}",
              file=self.out, flush=True)


class Heartbeat:
    """Для монолитной фазы без счётного шага. Отдельный поток-демон.

    Контекстный менеджер:

        with Heartbeat("t39x run_portfolio"):
            run_portfolio(legs, ...)

    Поток ДЕМОНСКИЙ: он никогда не должен удержать процесс от выхода. Это
    прибор наблюдения, а не работа.
    """

    def __init__(self, label: str, every_sec: float = DEFAULT_EVERY_SEC,
                 out=None, clock=time.time, cpu=None, detail=None):
        self.label = label
        self.every = float(every_sec)
        self.out = out if out is not None else sys.stderr
        self._clock = clock
        self._cpu = cpu if cpu is not None else TreeCpu()
        self._detail = detail
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.beats = 0
        self.started = 0.0

    def line(self) -> str:
        now = self._clock()
        cpu_now = self._cpu()
        d_cpu = max(0.0, cpu_now - self._last_cpu)
        d_wall = now - self._last_beat
        share = 100 * d_cpu / max(1e-9, d_wall)
        self._last_cpu, self._last_beat = cpu_now, now
        # Приговор ставится ТОЛЬКО на измеримом интервале. На интервале короче
        # секунды доля - шум деления, и объявлять по нему «НЕ СЧИТАЕТ» значит
        # изобретать тревогу из отсутствия измерения.
        if d_wall < _MIN_SHARE_WINDOW_SEC:
            verdict = "интервал слишком мал для приговора"
        else:
            # Числа, а не слово: «считает» - это вывод, и делает его читатель.
            verdict = "считает" if share >= 5.0 else "НЕ СЧИТАЕТ, смотреть руками"
        extra = ""
        if self._detail is not None:
            try:
                extra = f" - {self._detail()}"
            except Exception as e:                            # noqa: BLE001
                extra = f" - деталь недоступна ({type(e).__name__})"
        return (f"[{self.label} {_stamp(now)}] прошло "
                f"{_hms(now - self.started)}, CPU +{d_cpu / 60:.1f} мин"
                f"{_share(d_cpu, d_wall)} - {verdict}{extra}")

    def beat(self) -> None:
        self.beats += 1
        print(self.line(), file=self.out, flush=True)

    def _loop(self) -> None:
        while not self._stop.wait(self.every):
            self.beat()

    def __enter__(self) -> "Heartbeat":
        self.started = self._clock()
        self._last_beat = self.started
        self._last_cpu = self._cpu()
        print(f"[{self.label} {_stamp(self.started)}] начал; буду отчитываться "
              f"раз в {_hms(self.every)}", file=self.out, flush=True)
        self._thread = threading.Thread(target=self._loop, daemon=True,
                                        name=f"heartbeat:{self.label}")
        self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        now = self._clock()
        print(f"[{self.label} {_stamp(now)}] кончил, всего "
              f"{_hms(now - self.started)}", file=self.out, flush=True)
