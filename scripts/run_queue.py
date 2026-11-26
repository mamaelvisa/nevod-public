# -*- coding: utf-8 -*-
"""ОЧЕРЕДЬ ТЯЖЁЛЫХ ПРОГОНОВ, В КОТОРУЮ МОЖНО ДОПИСЫВАТЬ НА ХОДУ.

ЗАЧЕМ. 23.09 очередь была цепочкой в shell-скрипте, и каждый раз, когда
появлялся новый опыт, приходилось скрипт ОСТАНАВЛИВАТЬ и перезапускать - за
смену четыре раза. Это не просто неудобно: POSIX sh читает скрипт по мере
выполнения, и правка файла под работающим процессом может исполнить
середину строки. То есть ручная работа тут ещё и опасна.

ЧТО ДЕЛАЕТ. Читает файл очереди ПЕРЕД КАЖДЫМ ШАГОМ, берёт первую
невыполненную строку, выполняет, помечает. Дописывать можно когда угодно -
новый шаг подхватится, ничего не останавливая. Выполненные строки не
теряются: они остаются в файле с отметкой, и видно, что уже сделано.

ФОРМАТ ОЧЕРЕДИ. Одна команда на строку. Пустые строки и строки, начатые с
решётки, - комментарии. Выполненная строка получает префикс "# ГОТОВО
<время> <код> " и остаётся на месте.

ПРЕДЕЛ ЖИЗНИ ОБЯЗАТЕЛЕН (T-430): когда очередь пуста, бегун ждёт дописки,
но не вечно. Кончается сам и говорит об этом.

ЗАПУСК:
    python -X utf8 scripts/run_queue.py --self-test
    python -X utf8 scripts/run_queue.py --queue logs/run_queue.txt
"""
import argparse
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DONE = "# ГОТОВО"
#: Сколько ждать дописки в пустую очередь, прежде чем кончиться.
IDLE_LIMIT_SEC = 3600


def next_line(text):
    """(номер строки, команда) первой невыполненной строки, или (None, None).

    Порядок строго сверху вниз: очередь - это очередь, а не множество.
    """
    for i, ln in enumerate(text.split("\n")):
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        return i, s
    return None, None


def mark(text, idx, code, stamp):
    """Пометить строку выполненной, сохранив её текст.

    Текст остаётся НАРОЧНО: очередь заодно служит журналом того, что уже
    считано, и следующая сессия видит это без чтения логов.
    """
    lines = text.split("\n")
    lines[idx] = "%s %s %d %s" % (DONE, stamp, code, lines[idx].strip())
    return "\n".join(lines)


def _selftest() -> int:
    q = "\n".join([
        "# комментарий",
        "",
        "python a.py",
        "python b.py",
        ""])
    i, cmd = next_line(q)
    assert cmd == "python a.py" and i == 2, (i, cmd)

    # 1. ПОМЕТКА НЕ ТЕРЯЕТ ТЕКСТ КОМАНДЫ: очередь служит журналом.
    q2 = mark(q, i, 0, "12:00")
    assert "python a.py" in q2
    assert q2.split("\n")[2].startswith(DONE)

    # 2. СЛЕДУЮЩИЙ ШАГ - СЛЕДУЮЩАЯ СТРОКА, а не та же самая.
    i2, cmd2 = next_line(q2)
    assert cmd2 == "python b.py", (i2, cmd2)

    # 3. ПУСТАЯ ОЧЕРЕДЬ ГОВОРИТ ОБ ЭТОМ ЧЕСТНО, а не возвращает мусор.
    q3 = mark(q2, i2, 0, "12:05")
    assert next_line(q3) == (None, None), next_line(q3)
    assert next_line("") == (None, None)
    assert next_line("# только комментарии\n\n") == (None, None)

    # 4. КОД ВОЗВРАТА СОХРАНЯЕТСЯ: упавший шаг обязан быть отличим от
    #    прошедшего, иначе очередь врёт о том, что сделано.
    q4 = mark(q, i, 2, "12:00")
    assert " 2 python a.py" in q4.split("\n")[2], q4.split("\n")[2]

    # 5. ПОРЯДОК СТРОГО СВЕРХУ ВНИЗ.
    q5 = "python z.py\npython y.py\n"
    assert next_line(q5)[1] == "python z.py"

    print("run_queue: 5 самопроверок пройдено")
    return 0


def read(path):
    if not os.path.exists(path):
        return ""
    with open(path, encoding="utf-8") as f:
        return f.read()


def write(path, text):
    for _ in range(8):
        try:
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            return True
        except OSError:
            time.sleep(2)
    return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--queue", default=os.path.join("logs", "run_queue.txt"))
    ap.add_argument("--idle-limit", type=int, default=IDLE_LIMIT_SEC)
    a = ap.parse_args()
    if a.self_test:
        return _selftest()

    path = a.queue if os.path.isabs(a.queue) else os.path.join(ROOT, a.queue)
    idle = 0
    while True:
        text = read(path)
        idx, cmd = next_line(text)
        if cmd is None:
            if idle >= a.idle_limit:
                print("[очередь] пусто %d с - бегун кончается сам (T-430)"
                      % idle, flush=True)
                return 0
            time.sleep(30)
            idle += 30
            continue
        idle = 0
        print("[очередь] === %s === %s"
              % (time.strftime("%H:%M:%S"), cmd), flush=True)
        t0 = time.time()
        try:
            r = subprocess.run(cmd, shell=True, cwd=ROOT)
            code = r.returncode
        except Exception as e:                               # noqa: BLE001
            print("[очередь] ОТКАЗ %r" % e, flush=True)
            code = 99
        print("[очередь] --- код %d за %.0f с --- %s"
              % (code, time.time() - t0, cmd), flush=True)
        # ПЕРЕЧИТЫВАЕМ ПЕРЕД ПОМЕТКОЙ: пока шаг считался, в файл могли
        # дописать, и запись старого текста стёрла бы дописку.
        cur = read(path)
        i2, c2 = next_line(cur)
        if c2 == cmd and i2 is not None:
            write(path, mark(cur, i2, code, time.strftime("%H:%M")))
        else:
            write(path, cur + "\n%s %s %d %s\n"
                  % (DONE, time.strftime("%H:%M"), code, cmd))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
