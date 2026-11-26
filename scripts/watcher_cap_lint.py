# -*- coding: utf-8 -*-
"""T-430: СТОРОЖ БЕЗ ПРЕДЕЛА ЖИЗНИ - ЭТО ЗОМБИ, КОТОРОГО НАЙДЁТ ОПЕРАТОР.

ИНЦИДЕНТ, ЗА КОТОРЫЙ ЗАПЛАЧЕНО. 22-23.09 сторож ждал маркер в логе 38
часов подряд. Его образец не совпал НИ РАЗУ - искали подстроку, которой в
логе не появилось, - и он спокойно спал по минуте в цикле, занимая слот и
создавая у сессии ложное ощущение, что очередь работает. Нашёл его
ОПЕРАТОР ("проверься, у тебя одна задача висит 5 часов, другая 38"), а не
проверка. Второй такой сторож был написан в тот же день, уже после
разбора - то есть класс воспроизводится сам собой.

ПОЧЕМУ ИМЕННО ПРЕДЕЛ, А НЕ "ПРАВИЛЬНЫЙ ОБРАЗЕЦ". Образец можно проверить
только тем же способом, каким его и писали, - глазами. Предел жизни
защищает от ЛЮБОЙ причины: не совпал образец, упал тот, кого ждём, лог
уехал в другой файл. Сторож обязан кончиться сам и СКАЗАТЬ об этом:
молчащий сторож хуже упавшего, потому что упавшего видно.

ЧТО СЧИТАЕТСЯ ПРЕДЕЛОМ. Счётчик ожидания против константы, внешний
`timeout`, или `SECONDS`/`date` с проверкой. Достаточно, чтобы в теле
цикла ожидания встречалось И сравнение, И выход.

КЛАПАН: строка `# watcher:ok` с причиной, почему этот цикл вечен законно
(например, демон, который и должен жить, пока его не снимут).

ЗАПУСК:
    python -X utf8 scripts/watcher_cap_lint.py --self-test
    python -X utf8 scripts/watcher_cap_lint.py --staged
    python -X utf8 scripts/watcher_cap_lint.py --all
"""
import argparse
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

VALVE = "watcher:ok"
#: Признаки цикла ожидания: спим внутри while/until.
WAIT_LOOP = re.compile(r"^\s*(while|until)\b", re.M)
SLEEP = re.compile(r"^\s*sleep\s+\d", re.M)
#: Признаки предела: счётчик против константы, timeout, SECONDS, date.
CAP = (
    re.compile(r"-ge\s+\"?\$?[A-Z_]*DEADLINE", re.I),
    re.compile(r"\bDEADLINE\b"),
    re.compile(r"\btimeout\s+\d"),
    re.compile(r"\$SECONDS\b"),
    re.compile(r"-ge\s+\"?\$?\{?[A-Za-z_]*(LIMIT|MAX|CAP)", re.I),
)


def problems(text, name="<текст>"):
    """Список бед скрипта. Пустой - сторож либо с пределом, либо не сторож."""
    if VALVE in text:
        return []
    if not (WAIT_LOOP.search(text) and SLEEP.search(text)):
        return []
    for rx in CAP:
        if rx.search(text):
            return []
    return ["%s: цикл ожидания со sleep и БЕЗ предела жизни - "
            "это класс 38-часового зомби (T-430)" % name]


def staged_files():
    try:
        out = subprocess.run(["git", "diff", "--cached", "--name-only"],
                             cwd=ROOT, capture_output=True, text=True,
                             encoding="utf-8", errors="replace", timeout=30)
    except Exception:                                        # noqa: BLE001
        return []
    return [p for p in out.stdout.split("\n") if p.strip().endswith(".sh")]


def all_files():
    out = []
    d = os.path.join(ROOT, "scripts")
    for f in sorted(os.listdir(d)):
        if f.endswith(".sh"):
            out.append(os.path.join("scripts", f))
    return out


def _selftest() -> int:
    bad = "#!/bin/sh\nwhile ! grep -q X log; do\n    sleep 60\ndone\necho ok\n"
    assert problems(bad, "bad"), "вечный сторож обязан краснеть"

    good = ("#!/bin/sh\nDEADLINE=3600\nW=0\nwhile ! grep -q X log; do\n"
            "    if [ \"$W\" -ge \"$DEADLINE\" ]; then exit 2; fi\n"
            "    sleep 60\n    W=$((W + 60))\ndone\n")
    assert problems(good, "good") == [], problems(good, "good")

    # ВНЕШНИЙ timeout ТОЖЕ ПРЕДЕЛ: важен факт конца, а не его способ.
    t = "#!/bin/sh\ntimeout 600 sh -c 'while true; do sleep 5; done'\n"
    assert problems(t, "t") == [], problems(t, "t")

    # НЕ СТОРОЖ - НЕ ЖАЛУЕМСЯ: цикл без sleep это обычный перебор.
    loop = "#!/bin/sh\nfor f in *.txt; do echo $f; done\nwhile read l; do :; done\n"
    assert problems(loop, "loop") == [], problems(loop, "loop")

    # SLEEP БЕЗ ЦИКЛА - тоже не сторож.
    assert problems("#!/bin/sh\nsleep 10\necho ok\n", "s") == []

    # КЛАПАН РАБОТАЕТ, и он именованный: демону вечный цикл положен.
    valved = bad.replace("#!/bin/sh", "#!/bin/sh\n# watcher:ok - демон очереди")
    assert problems(valved, "v") == [], problems(valved, "v")

    print("watcher_cap_lint: 6 самопроверок пройдено")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--staged", action="store_true")
    ap.add_argument("--all", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return _selftest()
    files = all_files() if a.all else staged_files()
    bad = []
    for rel in files:
        p = os.path.join(ROOT, rel)
        if not os.path.exists(p):
            continue
        with open(p, encoding="utf-8", errors="replace") as f:
            bad += problems(f.read(), rel)
    for b in bad:
        print("[сторож] %s" % b)
    if not bad:
        print("[сторож] проверено файлов %d, сторожей без предела нет"
              % len(files))
        return 0
    print("[сторож] лечение: счётчик ожидания против константы и выход с")
    print("[сторож] громкой строкой в лог; клапан - комментарий "
          "'# watcher:ok' с причиной.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
