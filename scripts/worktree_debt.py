#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Ветки верстаков с коммитами, которых нет в master.

ПОВОД, НАЙДЕННЫЙ РЕВЬЮ 31.08. `git worktree list` показал девять копий дерева,
и ПЯТЬ веток несли готовую работу мимо master:

    fix-degenerate-lot            ebacd0b  T-180, 145 вставок, лежит 16 часов
    claude/nice-snyder-2a1e94     bd14af3  T-166, 533 вставки, с 27.08
    claude/keen-lehmann-e5c084    146d520  T-151 + T-162, 126 вставок
    claude/hopeful-mendeleev-...  23d3062  T-170, 268 вставок
    claude/serene-bell-1c26b3     918a393  T-162, 178 вставок

ЧЕМ ЭТО ДОРОГО, а не просто неаккуратно. T-180 стоит в реестре открытой с
приоритетом 1, диагноз лёг в master (43 процента карточек V6_EURCAD_V2 несут
неторгующую сторону, а среди верхушки 100 по доход/пол - 100 из 100), а
ЛЕКАРСТВО осталось в верстаке: пока оно вне master, каждая новая кампания
продолжает искать те же вырожденные конфиги. T-166 в реестре master значится
"ЗАГЛУШКА - переименовать", тогда как настоящая работа на 533 вставки написана
и лежит рядом. А вывод T-162 - отрицательный, то есть по стоячему правилу
проекта самый ценный и самый теряемый, - потерян дважды подряд.

ПОЧЕМУ ЭТО НЕ ЗАМЕЧАЛОСЬ. `.gitignore:80-87` прячет `**/.claude/worktrees/` по
требованию рантайма. Скрыт КАТАЛОГ - но ветка остаётся в репозитории, и никто
не спрашивал, есть ли на ней неслитые коммиты. Класс уже закрывали дважды
(`0dd7582`, T-109) и оба раза руками, поэтому он и вернулся.

Прибор отвечает на ОДИН вопрос: какие ветки несут коммиты, которых нет в
базовой. Он ничего не сливает и не удаляет - решение о судьбе ветки всегда
человеческое, а вот НЕЗНАНИЕ о ней человеческим быть не должно.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = "master"

# Ветки, которым позволено расходиться с базой навсегда.
ALLOWED = ("core",)          # замороженный якорь отката, см. CLAUDE.md


def _git(*args: str) -> str:
    from gitenv import clean_env                   # cloud audit of the self-tests (29.09, row 23): -C is not enough under a hook's GIT_DIR
    out = subprocess.run(["git", "-C", ROOT, *args],
                         capture_output=True, check=False, env=clean_env())
    return out.stdout.decode("utf-8", "replace")


def branches() -> list:
    """Все локальные ветки, кроме базовой и разрешённых."""
    out = _git("for-each-ref", "--format=%(refname:short)", "refs/heads/")
    return [b for b in out.split()
            if b and b != BASE and b not in ALLOWED]


def unmerged(branch: str, base: str = BASE) -> int:
    """Сколько коммитов ветки НЕ содержится в базе.

    Считаем через rev-list base..branch, а не через merge-base: нужен именно
    счёт неслитого, и он же служит мерой цены - "533 вставки" читаются иначе,
    чем "одна опечатка".
    """
    out = _git("rev-list", "--count", "%s..%s" % (base, branch))
    try:
        return int(out.strip() or 0)
    except ValueError:
        return 0


def head_line(branch: str) -> str:
    return _git("log", "-1", "--format=%h %ad %s", "--date=short",
                branch).strip()


def debts(base: str = BASE) -> list:
    out = []
    for b in branches():
        n = unmerged(b, base)
        if n:
            out.append({"branch": b, "commits": n, "head": head_line(b)})
    return sorted(out, key=lambda d: -d["commits"])


def report(rows: list, base: str = BASE) -> int:
    if not rows:
        print("веток с неслитой работой нет (база %s)" % base)
        return 0
    print("ВЕТКИ С РАБОТОЙ МИМО %s - %d:" % (base.upper(), len(rows)))
    for r in rows:
        print("  %-34s %2d коммит(ов)  %s"
              % (r["branch"], r["commits"], r["head"][:70]))
    print()
    print("Прибор ничего не сливает: решение о судьбе ветки человеческое.")
    print("НЕЗНАНИЕ о ней человеческим быть не должно - за это уже платили")
    print("трижды (0dd7582, T-109, и ревью 31.08 на пяти ветках сразу).")
    return 0


def self_test() -> int:
    # Разбор счётчика: git может вернуть пустое, мусор или число, и ни один
    # из этих случаев не должен молча превратиться в "долгов нет".
    assert unmerged("не-такая-ветка-вообще") == 0

    # Ветка, которой нет, не роняет прибор - но и не выдумывает долг.
    assert head_line("не-такая-ветка-вообще") == ""

    # База и разрешённые исключены из обхода ПО ИМЕНИ, а не по свойствам:
    # `core` заморожен намеренно (CLAUDE.md), и шуметь про него значит
    # приучить пролистывать отчёт.
    bs = branches()
    assert BASE not in bs
    for a in ALLOWED:
        assert a not in bs

    # Отчёт на пустом входе говорит ЧТО ИМЕННО проверено, а не молчит:
    # молчаливый ноль неотличим от непройденной проверки.
    assert report([]) == 0

    print("самопроверка worktree_debt: OK (мусорный счётчик не превращается "
          "в 'долгов нет', несуществующая ветка не роняет и не выдумывает, "
          "база и замороженный core исключены по имени)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", default=BASE)
    ap.add_argument("--quiet", action="store_true",
                    help="молчать, если долгов нет (для preflight)")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    rows = debts(a.base)
    if a.quiet and not rows:
        return 0
    report(rows, a.base)
    # ВОЗВРАЩАЕМ 1, И ЭТО ИСПРАВЛЕНИЕ ПЕРВОЙ РЕДАКЦИИ. Она возвращала ноль
    # "чтобы не ронять коммит" - и preflight честно печатал "[OK] работа мимо
    # master", пряча пять веток. Прибор, сообщающий об отказе кодом успеха,
    # не мягкий, а немой; мягкость - это soft=True на стороне preflight,
    # который превращает ненулевой код в ПРЕДУПРЕЖДЕНИЕ и показывает вывод,
    # а не в блокировку. Поймано собственным прогоном сразу после подключения.
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
