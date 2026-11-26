# -*- coding: utf-8 -*-
"""Линт: кто читает ДЕНЬГИ из карточки, обязан назвать КНИГУ ИЗДЕРЖЕК.

ЗАЧЕМ. 79% корпуса посчитано на ленте БЕЗ СПРЕДА, и это записано в самих
карточках - но нигде не видно в момент чтения таблицы. Оператор 21.09:
"постоянно заезжает в эксперименты и заново переоткрывается как новость".
В тот же день это дважды случилось в одном приборе за час.

Лекарство из двух частей: общая функция (scripts/costbook.py) и ЭТОТ линт,
который не даёт написать следующий прибор мимо неё. Ровно тем же приёмом
закрыт класс "глоб *.json на сжатых карточках" (scripts/cardfile_lint.py).

ЧТО СЧИТАЕТСЯ НАРУШЕНИЕМ: файл в scripts/ читает net_profit_liquidation или
equity_max_drawdown из карточки И печатает таблицу, но не зовёт ни costbook,
ни verdict_table (который зовёт costbook сам). Тогда его таблица читается
так, будто издержки уплачены, а они в четырёх случаях из пяти не уплачены.

КЛАПАН: комментарий `book:ok` в файле - с причиной, как у `cards:ok`,
`ascii:ok` и `rank:ok`.

    python -X utf8 scripts/costbook_lint.py            # весь scripts/
    python -X utf8 scripts/costbook_lint.py --staged --strict
"""
from __future__ import annotations

import argparse
import glob
import io
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: деньги карточки - если файл их читает, он судит о деньгах
MONEY = ("net_profit_liquidation", "equity_max_drawdown")
#: признак того, что файл ПЕЧАТАЕТ таблицу, а не просто считает
PRINTS = ("print(", "A(", 'io.open(', "docs/reports")
#: чем нарушение закрывается
OKAY = ("costbook", "verdict_table", "book:ok")


def offenders(paths) -> list:
    out = []
    for p in paths:
        if not p.endswith(".py"):
            continue
        base = os.path.basename(p)
        if base in ("costbook.py", "costbook_lint.py"):
            continue
        try:
            txt = io.open(p, encoding="utf-8", errors="ignore").read()
        except OSError:
            continue
        if not any(m in txt for m in MONEY):
            continue
        if not any(s in txt for s in PRINTS):
            continue
        if any(k in txt for k in OKAY):
            continue
        hits = [m for m in MONEY if m in txt]
        out.append((os.path.relpath(p, ROOT), hits))
    return out


def staged_paths() -> list:
    try:
        r = subprocess.run(["git", "diff", "--cached", "--name-only"],
                           cwd=ROOT, capture_output=True, text=True, timeout=60)
    except Exception:
        return []
    return [os.path.join(ROOT, x) for x in r.stdout.split("\n")
            if x.strip().endswith(".py")]


def self_test() -> int:
    ok = True
    import tempfile
    d = tempfile.mkdtemp()
    bad = os.path.join(d, "bad.py")
    io.open(bad, "w", encoding="utf-8").write(
        "x = card['net_profit_liquidation']\nprint(x)\n")
    good1 = os.path.join(d, "good1.py")
    io.open(good1, "w", encoding="utf-8").write(
        "from costbook import header_line\nx = card['net_profit_liquidation']\nprint(x)\n")
    good2 = os.path.join(d, "good2.py")
    io.open(good2, "w", encoding="utf-8").write(
        "# book:ok - таблица про число корзин, не про деньги\n"
        "x = card['net_profit_liquidation']\nprint(x)\n")
    quiet = os.path.join(d, "quiet.py")
    io.open(quiet, "w", encoding="utf-8").write(
        "x = card['net_profit_liquidation']\nreturn x\n")

    names = [n for n, _h in offenders([bad, good1, good2, quiet])]
    if not any(n.endswith("bad.py") for n in names):
        print("САМОТЕСТ 1 ПРОВАЛ: нарушитель не пойман")
        ok = False
    for g in ("good1.py", "good2.py"):
        if any(n.endswith(g) for n in names):
            print("САМОТЕСТ 2 ПРОВАЛ: честный файл покраснел -", g)
            ok = False
    # ПОДСАЖЕННАЯ ПОЛОМКА: файл, который деньги читает, но ТАБЛИЦУ НЕ ПЕЧАТАЕТ,
    # не нарушитель - иначе линт закричит на каждую библиотечную функцию и его
    # перестанут читать, как перестали читать три проверки, жившие в прозе
    if any(n.endswith("quiet.py") for n in names):
        print("САМОТЕСТ 3 ПРОВАЛ: непечатающий файл назван нарушителем")
        ok = False
    print("САМОТЕСТ costbook_lint:", "ПРОЙДЕН" if ok else "ПРОВАЛЕН")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--staged", action="store_true")
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    paths = staged_paths() if a.staged else sorted(
        glob.glob(os.path.join(ROOT, "scripts", "*.py")))
    bad = offenders(paths)
    if not bad:
        print("КНИГА ИЗДЕРЖЕК: все печатающие деньги приборы её называют.")
        return 0
    print("ПРИБОРЫ, ПЕЧАТАЮЩИЕ ДЕНЬГИ БЕЗ КНИГИ ИЗДЕРЖЕК (%d):" % len(bad))
    for p, hits in bad:
        print("   %-46s читает %s" % (p, ", ".join(hits)))
    print("Лечится вызовом costbook.header_line в шапке таблицы либо")
    print("отрисовкой через verdict_table. Клапан: комментарий book:ok с причиной.")
    return 1 if a.strict else 0


if __name__ == "__main__":
    raise SystemExit(main())
