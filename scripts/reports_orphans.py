#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Сирота-отчёт равен прибору без вызывающего: файл в docs/reports/, на который не
ссылается ни задача, ни вывод, ни журнал.

ЗАЧЕМ (T-326, аудит организации 16.09.2026). В docs/reports/ лежало 298 файлов, и
150 из них не были упомянуты по имени ни в одном документе; дежурная сессия за одни
сутки положила туда восемь файлов, и ни один ничем не вызывался. Отчёт, к которому
нет дороги из FINDINGS, задачи или журнала, никто не откроет: его числа существуют,
но не участвуют ни в одном решении, а через месяц его снесёт уборка как мусор.
Правило проекта «прибор без вызывающего равен отсутствующему» здесь применено к
уликам.

ДВА КЛАССА, и различать их важно:
  * ДОЛГ - старые сироты (старше --max-age-days, по умолчанию двое суток). Их много, они накопились, и
    останавливать ими что бы то ни было нельзя: это счёт «до и после», а не ошибка
    сегодняшней смены;
  * ОШИБКА - свежий отчёт (старше --min-age-hours, чтобы вывод успели написать, и
    моложе --max-age-days), у которого ссылки нет. Это тот, кто писал, забыл дать
    дорогу. Ровно на него мягко жалуется health_sweep.

ССЫЛКОЙ считается упоминание имени файла (или пути docs/reports/...) в документах,
которые ЧИТАЮТ: FINDINGS с архивами, реестр задач, журнал, INFRA_LESSONS с архивом,
STATE, LAB_MANUAL, исходники PDF-сводок. Скрипт, который отчёт пишет, ссылкой не
считается: он делает файл, а не дорогу к нему.

    python -X utf8 scripts/reports_orphans.py            # счёт и список свежих сирот
    python -X utf8 scripts/reports_orphans.py --strict   # код 1, если свежие сироты есть
    python -X utf8 scripts/reports_orphans.py --all      # и долг поимённо
    python -X utf8 scripts/reports_orphans.py --self-test
"""
from __future__ import annotations

import argparse
import glob
import io
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: где отчёты
REPORTS_REL = "docs/reports"
#: кто может ссылаться (глобы относительно корня)
READER_GLOBS = [
    "docs/FINDINGS.md", "docs/findings_archive/*.md", "docs/tasks.yaml",
    "docs/journal/*.md", "docs/INFRA_LESSONS.md", "docs/infra_archive/*.md",
    "STATE.md", "LAB_MANUAL.md", "docs/reports/pdf/src/*.yaml",
    "docs/reviews/*.md", "docs/PLAN.md", "docs/DIAGNOSTICS.md",
]
#: файлы docs/reports, которые отчётами не являются (машинное состояние и
#: производные проверок), с причиной - как EXCLUDED в реестре самопроверок
EXCLUDED = {
    "pool_watch_state.json": "состояние сторожа пула, перезаписывается каждый опрос",
    "claude_md_audit.txt": "производная preflight, переписывается каждым коммитом",
    "champion_judge.txt": "производная preflight (паспорта чемпионов)",
}
EXCLUDED_SUFFIXES = (".seen",)          # маркеры «прочитано» рядом с отчётом
MIN_AGE_HOURS = 2.0
MAX_AGE_DAYS = 2.0


def _read(path: str) -> str:
    try:
        return io.open(path, encoding="utf-8", errors="replace").read()
    except OSError:
        return ""


def report_files(root: str) -> list[str]:
    """Отчёты: файлы верхнего уровня docs/reports. PDF-сводки в pdf/ не считаются:
    они отдаются оператору в чат и читаются при вручении, дорога им не нужна."""
    base = os.path.join(root, REPORTS_REL)
    out = []
    for name in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        p = os.path.join(base, name)
        if os.path.isfile(p):
            out.append(p)
    return out


def reader_text(root: str) -> str:
    chunks = []
    for g in READER_GLOBS:
        for p in sorted(glob.glob(os.path.join(root, g))):
            chunks.append(_read(p))
    return "\n".join(chunks)


def classify(root: str, now: float | None = None, min_age_hours: float = MIN_AGE_HOURS,
             max_age_days: float = MAX_AGE_DAYS) -> dict:
    """{'total', 'referenced', 'fresh': [(name, age_h)], 'debt': [...], 'grace': [...]}."""
    now = time.time() if now is None else now
    corpus = reader_text(root)
    res = {"total": 0, "referenced": 0, "fresh": [], "debt": [], "grace": [], "excluded": 0}
    for p in report_files(root):
        name = os.path.basename(p)
        if name in EXCLUDED or name.endswith(EXCLUDED_SUFFIXES):
            res["excluded"] += 1
            continue
        res["total"] += 1
        stem, ext = os.path.splitext(name)
        twin = stem + ".txt"
        if name in corpus or (ext == ".json" and twin in corpus):
            # JSON рядом с .txt того же имени - машинные данные отчёта; дорога
            # к .txt ведёт и к нему
            res["referenced"] += 1
            continue
        age_h = (now - os.path.getmtime(p)) / 3600.0
        if age_h < min_age_hours:
            res["grace"].append((name, age_h))
        elif age_h <= max_age_days * 24:
            res["fresh"].append((name, age_h))
        else:
            res["debt"].append((name, age_h))
    return res


def render(res: dict, show_all: bool) -> list[str]:
    lines = [
        "СИРОТЫ-ОТЧЁТЫ: %d из %d без единой ссылки (исключено %d машинных); "
        "свежих %d, в льготе %d, долг %d"
        % (len(res["fresh"]) + len(res["debt"]) + len(res["grace"]), res["total"],
           res["excluded"], len(res["fresh"]), len(res["grace"]), len(res["debt"]))]
    for name, age in sorted(res["fresh"], key=lambda t: t[1]):
        lines.append("  СВЕЖИЙ БЕЗ ДОРОГИ  %-48s %5.1f ч" % (name, age))
    if show_all:
        for name, age in sorted(res["debt"], key=lambda t: t[1]):
            lines.append("  долг               %-48s %5.1f дн" % (name, age / 24))
    if res["fresh"]:
        lines.append("  дорога - это строка в FINDINGS, в задаче (refs/result) или в журнале;"
                     " скрипт, который пишет отчёт, дорогой не считается")
    return lines


def self_test() -> int:
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        os.makedirs(os.path.join(tmp, "docs", "reports", "pdf", "src"))
        os.makedirs(os.path.join(tmp, "docs", "journal"))
        now = time.time()

        def put(rel, text, age_h):
            p = os.path.join(tmp, rel)
            io.open(p, "w", encoding="utf-8").write(text)
            os.utime(p, (now - age_h * 3600, now - age_h * 3600))

        put("docs/reports/T001_linked.txt", "x", 30)
        put("docs/reports/T002_fresh_orphan.txt", "x", 30)
        put("docs/reports/T003_debt.txt", "x", 24 * 30)
        put("docs/reports/T004_grace.txt", "x", 0.5)
        put("docs/reports/T001_linked.json", "{}", 30)     # двойник .txt
        put("docs/reports/pool_watch_state.json", "{}", 30)
        put("docs/reports/T005.txt.seen", "", 30)
        put("docs/FINDINGS.md", "вывод: см. reports/T001_linked.txt", 1)
        res = classify(tmp, now=now)
        assert res["total"] == 5, res
        assert res["referenced"] == 2, res
        assert [n for n, _ in res["fresh"]] == ["T002_fresh_orphan.txt"], res
        assert [n for n, _ in res["debt"]] == ["T003_debt.txt"], res
        assert [n for n, _ in res["grace"]] == ["T004_grace.txt"], res
        assert res["excluded"] == 2, res
        lines = render(res, show_all=True)
        assert any("T002_fresh_orphan" in ln for ln in lines)
        assert any("T003_debt" in ln for ln in lines)
    print("self-test: OK (ссылка, двойник json, свежий сирота, долг, льгота, исключения)")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--strict", action="store_true",
                    help="код 1, если есть свежие сироты (ошибка смены, не долг)")
    ap.add_argument("--all", action="store_true", help="и долг поимённо")
    ap.add_argument("--min-age-hours", type=float, default=MIN_AGE_HOURS)
    ap.add_argument("--max-age-days", type=float, default=MAX_AGE_DAYS)
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    res = classify(ROOT, min_age_hours=args.min_age_hours, max_age_days=args.max_age_days)
    for ln in render(res, args.all):
        print(ln)
    return 1 if (args.strict and res["fresh"]) else 0


if __name__ == "__main__":
    sys.exit(main())
