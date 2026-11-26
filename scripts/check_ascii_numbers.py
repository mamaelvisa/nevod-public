# -*- coding: utf-8 -*-
"""Числа только с ASCII-дефисом: проверка и починка.

ЗАЧЕМ. Консоль этой машины не отображает типографский минус U+2212: вместо
-2653 пользователь видит «?2653», и таблица с деньгами становится
нечитаемой. Правило существовало запиской в памяти и было нарушено ДВАЖДЫ за
08.08.2026 - целыми таблицами просадок и сумм корзины, - причём оба раза
ловил пользователь, а не я. Значит на внимательность полагаться нельзя, и
правило вынесено в CLAUDE.md, а проверка - сюда.

ЧТО ИЩЕТСЯ: юникод-тире (U+2212 минус, U+2013 en, U+2014 em, U+2012 figure)
НЕПОСРЕДСТВЕННО перед цифрой - то есть внутри числа. Тире как знак
препинания между словами не трогается: в текстовом файле оно отображается
нормально, проблема именно в числах.

  python -X utf8 scripts/check_ascii_numbers.py                 # проверить
  python -X utf8 scripts/check_ascii_numbers.py --fix           # починить
  python -X utf8 scripts/check_ascii_numbers.py --paths a.txt b.md
"""
from __future__ import annotations

import argparse
import glob
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# тире, которые консоль показывает как «?» — только они и только в числах
# \u0422\u041e\u041b\u042c\u041a\u041e U+2212 (MINUS SIGN). \u041f\u0435\u0440\u0432\u0430\u044f \u0432\u0435\u0440\u0441\u0438\u044f \u043b\u043e\u0432\u0438\u043b\u0430 \u0435\u0449\u0451 en/em \u0442\u0438\u0440\u0435 \u043f\u0435\u0440\u0435\u0434
# \u0446\u0438\u0444\u0440\u043e\u0439 \u0438 \u0434\u0430\u043b\u0430 111 \u0441\u0440\u0430\u0431\u0430\u0442\u044b\u0432\u0430\u043d\u0438\u0439, \u043f\u043e\u0447\u0442\u0438 \u0432\u0441\u0435 \u041b\u041e\u0416\u041d\u042b\u0415: \u00abboundary - 15 mutators\u00bb
# \u044d\u0442\u043e \u0437\u043d\u0430\u043a \u043f\u0440\u0435\u043f\u0438\u043d\u0430\u043d\u0438\u044f, \u0430 \u00ab17:26-17:35\u00bb \u0437\u0430\u043a\u043e\u043d\u043d\u044b\u0439 \u0434\u0438\u0430\u043f\u0430\u0437\u043e\u043d, \u0438 \u043e\u0431\u0430 \u0432 \u0444\u0430\u0439\u043b\u0435
# \u043e\u0442\u043e\u0431\u0440\u0430\u0436\u0430\u044e\u0442\u0441\u044f \u043d\u043e\u0440\u043c\u0430\u043b\u044c\u043d\u043e. \u041f\u0440\u043e\u0432\u0435\u0440\u043a\u0430 \u0441 \u0442\u0430\u043a\u0438\u043c \u0448\u0443\u043c\u043e\u043c \u043f\u0435\u0440\u0435\u0441\u0442\u0430\u0451\u0442 \u0447\u0438\u0442\u0430\u0442\u044c\u0441\u044f, \u0430
# \u043f\u0435\u0440\u0435\u0441\u0442\u0430\u044e\u0449\u0430\u044f \u0447\u0438\u0442\u0430\u0442\u044c\u0441\u044f \u043f\u0440\u043e\u0432\u0435\u0440\u043a\u0430 \u0440\u0430\u0432\u043d\u0430 \u0435\u0451 \u043e\u0442\u0441\u0443\u0442\u0441\u0442\u0432\u0438\u044e.
#
# \u0423 U+2212 \u0437\u0430\u043a\u043e\u043d\u043d\u043e\u0433\u043e \u043f\u0440\u0438\u043c\u0435\u043d\u0435\u043d\u0438\u044f \u0437\u0434\u0435\u0441\u044c \u043d\u0435\u0442 \u0432\u043e\u0432\u0441\u0435: \u044d\u0442\u043e \u043c\u0430\u0442\u0435\u043c\u0430\u0442\u0438\u0447\u0435\u0441\u043a\u0438\u0439 \u043c\u0438\u043d\u0443\u0441,
# \u043a\u043e\u0442\u043e\u0440\u044b\u0439 \u043a\u043e\u043d\u0441\u043e\u043b\u044c \u043f\u043e\u043a\u0430\u0437\u044b\u0432\u0430\u0435\u0442 \u043a\u0430\u043a \u00ab?\u00bb. \u0418\u043c\u0435\u043d\u043d\u043e \u043e\u043d \u0438 \u043f\u043e\u0440\u0442\u0438\u043b \u0442\u0430\u0431\u043b\u0438\u0446\u044b \u0441 \u0434\u0435\u043d\u044c\u0433\u0430\u043c\u0438.
# \u0420\u0430\u0441\u0448\u0438\u0440\u0435\u043d\u043e 10.08.2026: \u043f\u0440\u0430\u0432\u0438\u043b\u043e \u0431\u044b\u043b\u043e \u043f\u0440\u043e \u043e\u0434\u0438\u043d \u043c\u0438\u043d\u0443\u0441 - \u0438 \u0437\u043d\u0430\u043a \u0443\u043c\u043d\u043e\u0436\u0435\u043d\u0438\u044f
# U+00D7 \u0442\u0443\u0442 \u0436\u0435 \u043f\u0440\u043e\u0441\u044b\u043f\u0430\u043b\u0441\u044f \u0432\u043e\u043f\u0440\u043e\u0441\u0438\u0442\u0435\u043b\u044c\u043d\u044b\u043c\u0438 \u0432 \u0442\u0430\u0431\u043b\u0438\u0446\u0435 \u043a\u0430\u043f\u0438\u0442\u0430\u043b\u044c\u043d\u044b\u0445 \u043f\u043e\u043b\u043e\u0432
# (\u00ab0.5x677\u00bb \u0443\u0448\u043b\u043e \u043f\u043e\u043b\u044c\u0437\u043e\u0432\u0430\u0442\u0435\u043b\u044e \u043d\u0435\u0447\u0438\u0442\u0430\u0435\u043c\u044b\u043c). \u041a\u043b\u0430\u0441\u0441 \u0434\u0435\u0444\u0435\u043a\u0442\u0430 - \u041d\u0415-ASCII
# \u043c\u0430\u0442\u0435\u043c\u0430\u0442\u0438\u0447\u0435\u0441\u043a\u0438\u0439 \u0433\u043b\u0438\u0444 \u0412\u041f\u041b\u041e\u0422\u041d\u0423\u042e \u043a \u0446\u0438\u0444\u0440\u0435: \u0443\u043c\u043d\u043e\u0436\u0435\u043d\u0438\u0435, \u043c\u0438\u043d\u0443\u0441, \u00ab\u043f\u0440\u0438\u0431\u043b\u0438\u0437\u0438\u0442\u0435\u043b\u044c\u043d\u043e\u00bb,
# \u043d\u0435\u0440\u0430\u0432\u0435\u043d\u0441\u0442\u0432\u0430, \u043f\u043b\u044e\u0441-\u043c\u0438\u043d\u0443\u0441. \u0422\u0438\u0440\u0435 \u043c\u0435\u0436\u0434\u0443 \u0441\u043b\u043e\u0432\u0430\u043c\u0438 \u043f\u043e-\u043f\u0440\u0435\u0436\u043d\u0435\u043c\u0443 \u043d\u0435 \u0442\u0440\u043e\u0433\u0430\u0435\u0442\u0441\u044f.
IN_NUMBER = re.compile(
    r"[\u2212\u00d7\u2248\u2264\u2265\u00b1]\s?\d"
    r"|\d\s?[\u2212\u00d7\u2248\u2264\u2265\u00b1]")

# ПО УМОЛЧАНИЮ - только отчёты, которые пользователь читает. Каталог docs/
# сознательно исключён: там U+2212 стоит в ФОРМУЛАХ («1 − Σ(individual)»,
# «|f(A1,B1) − f(A1,B0)|»), где он типографски уместен и ничем не мешает -
# markdown читают в редакторе, а не в консоли. Гонять по ним значило бы
# выдавать десятки ложных срабатываний и приучить не читать эту проверку.
# Нужно проверить документ - передать явно через --paths.
DEFAULT_GLOBS = (
    r"<HOME>\Desktop\НЕВОД_*.txt",
    os.path.join(ROOT, "STATE.md"),
)


def scan(path: str) -> list[tuple[int, str]]:
    try:
        text = io.open(path, encoding="utf-8", errors="replace").read()
    except OSError:
        return []
    out = []
    for i, line in enumerate(text.splitlines(), 1):
        if IN_NUMBER.search(line):
            out.append((i, line.strip()[:96]))
    return out


# Каждому глифу - свой ASCII-эквивалент. Прежний fix() заменял ВСЁ
# совпадение дефисом, а расширенный паттерн захватывает соседнюю цифру -
# починка съедала бы числа («0.5x677» превратилось бы в «0.5-77»).
_GLYPH_FIX = {"−": "-", "×": "x", "≈": "~", "≤": "<=", "≥": ">=", "±": "+-"}


def fix(path: str) -> int:
    text = io.open(path, encoding="utf-8", errors="replace").read()
    n = len(IN_NUMBER.findall(text))
    if n:
        for bad, good in _GLYPH_FIX.items():
            text = text.replace(bad, good)
        io.open(path, "w", encoding="utf-8", newline="").write(text)
    return n


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--paths", nargs="*", default=None)
    ap.add_argument("--fix", action="store_true")
    a = ap.parse_args()

    files = a.paths or [p for g in DEFAULT_GLOBS for p in glob.glob(g)]
    total = 0
    for p in sorted(set(files)):
        hits = scan(p)
        if not hits:
            continue
        total += len(hits)
        print(f"\n{p}  ({len(hits)} строк)")
        for ln, txt in hits[:6]:
            print(f"   :{ln:<5} {txt}")
        if len(hits) > 6:
            print(f"   ... и ещё {len(hits) - 6}")
        if a.fix:
            print(f"   -> исправлено вхождений: {fix(p)}")

    print()
    if not total:
        print("ЧИСТО: юникод-тире внутри чисел не найдено.")
        return 0
    print(f"НАЙДЕНО СТРОК С ЮНИКОД-ТИРЕ В ЧИСЛАХ: {total}")
    if not a.fix:
        print("Повторить с --fix, чтобы заменить на ASCII-дефис.")
        print("Правило: CLAUDE.md, раздел про ASCII-дефис.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
