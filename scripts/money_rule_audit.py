# -*- coding: utf-8 -*-
"""ПРАВИЛО ДЕНЕГ В ПРОЕКТЕ ОДНО: КОПИЛКА. Кто считает деньги счёта мимо машины вывода.

ЗАЧЕМ (T-457, 24.09.2026). Оператор: "настоящее правило, по которому надо проводить
тесты - вывод в копилку всего забранного по TP сразу же, и депозит рассчитываться
должен исходя из того, что накопления на счете денег поверх депозита не происходит".
Правило было сказано 10.09, 21.09 и 22.09 - и всё равно две недели приборы судили
выводом раз в месяц: правило жило в словах, а не в коде. Хуже того, t276 держал СВОЮ
копию старого правила (monthly_pays), и она не останавливалась на стоп-ауте. T-443
нашёл то же в движке: два разных правила денег в одном прогоне.

ЧТО ЛОВИТСЯ в scripts/*.py, кроме самой машины (t268_mutual_aid.py) и сверки T-457:
  * ЦИКЛ БАЛАНСА - строка `bal +=` / `balance +=` в файле, который гуляет по циклам
    (`cycles`, `cyc[`): это вторая копия правила денег;
  * СТАРОЕ ПРАВИЛО ВЫВОДА - `min(bal - keep, eq - keep)`, формула свободной маржи;
  * СТАРЫЕ РЕЖИМЫ МАШИНЫ - `mode="monthly"` и `mode="accumulate"` (или такой же
    WITHDRAW_MODE): они оставлены только для сравнения старых вердиктов с новыми, а не
    для новых выводов.

КЛАПАН - комментарий `money:ok` С ПРИЧИНОЙ в той же или соседней строке: "это не счёт,
а сумма по ноге", "сравнение правил, T-457". Клапан без причины - молчание.

    python -X utf8 scripts/money_rule_audit.py
    python -X utf8 scripts/money_rule_audit.py --quiet     # только долги
    python -X utf8 scripts/money_rule_audit.py --self-test
"""
import argparse
import glob
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: дом правила и его сверка - им можно
HOME = {"t268_mutual_aid.py", "t457_piggy_audit.py", "money_rule_audit.py"}

_BAL_LOOP = re.compile(r"\b(bal|balance)\s*(\+=|=\s*(bal|balance)\s*\+)")
_CYCLES = re.compile(r"\bcycles\b|\bcyc\[")
_FREE_MARGIN = re.compile(r"min\(\s*bal\s*-\s*keep\s*,\s*eq\s*-\s*keep\s*\)")
_MONTHLY = re.compile(r"""(mode\s*=\s*["'](monthly|accumulate|confiscate)["']|WITHDRAW_MODE\s*=\s*["'](monthly|accumulate|confiscate)["'])""")
_VALVE = re.compile(r"money:ok\s*\S")


def scan_text(name: str, text: str) -> list:
    """Долги одного файла: [(строка, что найдено, текст строки)]."""
    if os.path.basename(name) in HOME:
        return []
    lines = text.splitlines()
    walks_cycles = bool(_CYCLES.search(text))

    def valved(i):
        near = lines[max(0, i - 1): i + 2]
        return any(_VALVE.search(x) for x in near)

    out = []
    for i, x in enumerate(lines):
        code = x.split("#", 1)[0]
        what = None
        if walks_cycles and _BAL_LOOP.search(code):
            what = "цикл баланса мимо машины вывода"
        elif _FREE_MARGIN.search(code):
            what = "старое правило: вывод свободной маржи"
        elif _MONTHLY.search(code):
            what = "старый режим машины вывода (только для сравнения)"
        if what and not valved(i):
            out.append((i + 1, what, x.strip()))
    return out


def scan(root: str = ROOT) -> dict:
    debts = {}
    for p in sorted(glob.glob(os.path.join(root, "scripts", "*.py"))):
        try:
            text = io.open(p, encoding="utf-8").read()
        except (OSError, UnicodeDecodeError):
            continue
        d = scan_text(p, text)
        if d:
            debts[os.path.relpath(p, root)] = d
    return debts


def self_test() -> int:
    # вторая копия правила денег ловится
    src = "def f(legs):\n    for c in cycles:\n        bal += c[1]\n"
    d = scan_text("scripts/x.py", src)
    assert len(d) == 1 and "цикл баланса" in d[0][1], d
    # без прогулки по циклам это не счёт, а сумма
    assert scan_text("scripts/x.py", "bal += 1\n") == []
    # старая формула свободной маржи ловится даже без циклов
    d2 = scan_text("scripts/x.py", "take = min(bal - keep, eq - keep)\n")
    assert len(d2) == 1 and "свободной маржи" in d2[0][1], d2
    # старый режим машины ловится
    d3 = scan_text("scripts/x.py", "r = withdrawal_machine(lg, cap, mode=\"monthly\")\n")
    assert len(d3) == 1 and "старый режим" in d3[0][1], d3
    # клапан С причиной глушит, без причины - нет
    ok = "r = withdrawal_machine(lg, cap, mode=\"monthly\")  # money:ok сравнение правил\n"
    assert scan_text("scripts/x.py", ok) == []
    bare = "r = withdrawal_machine(lg, cap, mode=\"monthly\")  # money:ok\n"
    assert len(scan_text("scripts/x.py", bare)) == 1
    # дом правила не проверяется
    assert scan_text("scripts/t268_mutual_aid.py", src) == []
    # закомментированный код долгом не считается
    assert scan_text("scripts/x.py", "cycles = []\n# bal += 1\n") == []
    print("самопроверка money_rule_audit: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    debts = scan()
    if not debts:
        if not a.quiet:
            print("правило денег одно: мимо машины вывода никто не считает")
        return 0
    print("ПРАВИЛО ДЕНЕГ СЧИТАЕТСЯ МИМО МАШИНЫ ВЫВОДА (T-457, правило CLAUDE.md):")
    for f, ds in debts.items():
        for ln, what, txt in ds:
            print("  %s:%d  %s: %s" % (f, ln, what, txt[:90]))
    print("клапан: комментарий `money:ok <причина>` в той же или соседней строке")
    return 1


if __name__ == "__main__":
    sys.exit(main())
