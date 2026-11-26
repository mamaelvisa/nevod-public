# -*- coding: utf-8 -*-
"""T-184: буферный бэкенд журнала optuna - тридцать блокировок файла на
испытание превращаются в две.

ИЗМЕРЕННАЯ ЦЕНА, из-за которой файл существует (01.09, копия живого журнала
V9_GBPCHF_CONS, 13 MB, 1718 испытаний): ask 0.04 с, tell 0.03 с, а
suggest_config - 0.9-1.5 с ПРОТИВ 0.02 с на памяти. Каждый из ~28 параметров
испытания уходит в JournalFileBackend отдельным append_logs, и каждый append
на Windows - это открыть лок-файл, взять блокировку, дописать, отпустить.
Итог: контроллер выдаёт ~29 испытаний в минуту на обе стороны, и флот фермы
(120 ядер, разрешено 48 слотов) равен темпу, умноженному на время задания -
3-6 воркеров. Ферма голодала месяц, и никакой предохранитель этого не
показывал, потому что "adaptive allowance: 48" - правда про разрешение, а не
про факт.

ЧТО ДЕЛАЕТ ЭТОТ БЭКЕНД. Копит записи в памяти и сбрасывает их в настоящий
JournalFileBackend ПАЧКОЙ - при завершении испытания (op_code 6), при
переполнении буфера и при закрытии. Порядок записей сохраняется в точности:
буфер FIFO, сброс дописывает всё накопленное одним append_logs.

ПОЧЕМУ ЭТО НЕ ЛОМАЕТ RESUME - главный вопрос к любой правке журнала, потому
что журнал и ЕСТЬ состояние резюма. Инвариант, на который опирается resume:
[resume] считает только ЗАВЕРШЁННЫЕ испытания ("1205 finished trials found").
Завершённость - это запись op_code 6, и она сбрасывается в файл ВМЕСТЕ со
всеми записями своего испытания, в одной пачке, в исходном порядке. Значит в
файле не может оказаться завершённого испытания с недописанными параметрами.
Падение контроллера между suggest и tell теряет буфер - то есть параметры
испытания, которое НЕ успело завершиться; ровно такое испытание resume
отбрасывает и сегодня (упавшее посреди счёта пишет в журнал столько же -
ничего пригодного).

ЧЕГО ЭТОТ БЭКЕНД НЕ ДЕЛАЕТ. Не меняет формат журнала ни на байт: читатель
(optuna, gui-сервер с его пятисекундным поллом, resume) видит тот же файл с
теми же записями, только приходят они пачками. Не буферит чтение: read_logs
уходит в настоящий бэкенд как есть.
"""
from __future__ import annotations

import threading

# Записи, после которых буфер сбрасывается НЕМЕДЛЕННО.
#   6 - испытание завершено (инвариант resume, см. шапку);
#   4 - испытание СОЗДАНО: optuna после этой записи тут же перечитывает
#       журнал, чтобы узнать id собственного испытания
#       (create_new_trial -> _last_created_trial_id_by_this_process), и
#       задержанная запись роняет ask с AttributeError - поймано первым же
#       мини-прогоном на живом формате;
#   0/2 - создание study и его атрибуты: редкие, на старте, и держать их в
#       буфере значит оставить журнал пустым на всё время первого испытания.
# Буферятся только op5 (параметры) и op8 (пользовательские атрибуты) - их
# в испытании ~29 из ~31 записи, так что выигрыш почти не страдает.
FLUSH_OPS = frozenset({0, 2, 4, 6})

# Потолок буфера - предохранитель от бесконечного накопления, если поток
# записей вдруг не содержит завершений (так не бывает, но предохранитель
# не обязан верить "не бывает" - см. стоячее правило про допущения).
MAX_BUFFER = 256


class BatchedJournalBackend:
    """Обёртка над JournalFileBackend: те же два метода, но append копит.

    Утиный тип вместо наследования: optuna зовёт ровно append_logs и
    read_logs, и наследоваться от класса, чей __init__ открывает файл и
    берёт блокировки, значит связать себя с его внутренностями. Обёртке
    достаточно контракта.
    """

    def __init__(self, inner):
        self._inner = inner
        self._buf: list = []
        self._lock = threading.Lock()

    # -- письмо --------------------------------------------------------
    def append_logs(self, logs) -> None:
        flush_now = False
        with self._lock:
            self._buf.extend(logs)
            if len(self._buf) >= MAX_BUFFER:
                flush_now = True
            else:
                for lg in logs:
                    if lg.get("op_code") in FLUSH_OPS:
                        flush_now = True
                        break
        if flush_now:
            self.flush()

    def flush(self) -> None:
        with self._lock:
            if not self._buf:
                return
            batch, self._buf = self._buf, []
        try:
            self._inner.append_logs(batch)
        except BaseException:
            # Отказ настоящего бэкенда НЕ теряет пачку молча: вернуть её в
            # голову буфера (порядок цел) и отдать исключение наверх - тот же
            # контракт, что у небуферного бэкенда, где append просто падает.
            with self._lock:
                self._buf = batch + self._buf
            raise

    # -- чтение: как есть, буфер не участвует --------------------------
    def read_logs(self, log_number_from):
        return self._inner.read_logs(log_number_from)

    # optuna проверяет наличие снапшот-методов через getattr - пробросим,
    # если настоящий бэкенд их несёт (у JournalFileBackend их нет, но
    # обёртка не должна становиться уже своего содержимого)
    def __getattr__(self, name):
        return getattr(self._inner, name)

    def __del__(self):
        # Последний шанс дописать хвост при штатном выходе процесса. Не
        # опора корректности (resume хвост не нужен - см. шапку), просто
        # вежливость к читателю журнала.
        try:
            self.flush()
        except BaseException:
            pass


def self_test() -> int:
    calls: list = []

    class FakeInner:
        def append_logs(self, logs):
            calls.append(list(logs))

        def read_logs(self, n):
            return ["r", n]

    b = BatchedJournalBackend(FakeInner())

    # 1. Параметры копятся, на завершении испытания уходит ОДНА пачка в
    # исходном порядке - тридцать блокировок превращаются в одну
    b.append_logs([{"op_code": 4, "n": 1}])                 # создание
    assert len(calls) == 1, ("создание испытания обязано сброситься СРАЗУ: "
        "optuna перечитывает журнал за собственным id (поймано мини-прогоном)")
    for i in range(28):
        b.append_logs([{"op_code": 5, "n": 2 + i}])         # параметры
    assert len(calls) == 1, "параметры сбросились до завершения: %r" % calls
    b.append_logs([{"op_code": 6, "n": 30}])                # завершение
    assert len(calls) == 2 and len(calls[1]) == 29, (
        "ожидалась пачка из 29 записей (28 параметров + завершение), "
        "получено: %r" % [len(c) for c in calls])
    flat = [x["n"] for c in calls for x in c]
    assert flat == list(range(1, 31)), "порядок нарушен"

    # 2. Создание study сбрасывает сразу - журнал не должен выглядеть пустым
    calls.clear()
    b.append_logs([{"op_code": 0}])
    assert len(calls) == 1

    # 3. Потолок буфера срабатывает и без завершений
    calls.clear()
    for i in range(MAX_BUFFER):
        b.append_logs([{"op_code": 5, "n": i}])
    assert calls and sum(len(c) for c in calls) == MAX_BUFFER

    # 4. Отказ настоящего бэкенда не теряет пачку: она возвращается в буфер
    # В ТОМ ЖЕ ПОРЯДКЕ и уходит следующим сбросом
    class FailingOnce:
        def __init__(self):
            self.fail = True
            self.got: list = []

        def append_logs(self, logs):
            if self.fail:
                self.fail = False
                raise OSError("диск занят")
            self.got.extend(logs)

    f = FailingOnce()
    b2 = BatchedJournalBackend(f)
    b2.append_logs([{"op_code": 5, "n": 1}])
    try:
        b2.append_logs([{"op_code": 6, "n": 2}])
    except OSError:
        pass
    else:
        raise AssertionError("отказ бэкенда проглочен молча")
    b2.flush()
    assert [x["n"] for x in f.got] == [1, 2], f.got

    # 5. Чтение не буферится и не переупорядочивается
    assert b.read_logs(7) == ["r", 7]

    print("самопроверка journal_batch: OK (одна пачка на испытание, порядок "
          "цел, создание study сбрасывает сразу, потолок буфера работает, "
          "отказ не теряет пачку, чтение как есть)")
    return 0


if __name__ == "__main__":
    import sys
    if "--self-test" in sys.argv:
        raise SystemExit(self_test())
    print(__doc__.splitlines()[1])
