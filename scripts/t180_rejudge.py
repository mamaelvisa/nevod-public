#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-180 шаг 3: пересуд каталогов, у которых чемпион сменился после отсева
вырожденных конфигов.

ЗАЧЕМ ТОЛЬКО СМЕНИВШИМСЯ. Перевыбор (scripts/t180_repick.py) показал: из 19
каталогов чемпион сменился у 11 - ровно у тех, чей прежний чемпион имел
сторону, которая не может торговать свою лестницу. У остальных восьми
прежний чемпион и был лучшим среди чистых, значит их приговоры в силе и
пересчитывать нечего. Это и есть экономия: ноги считаются на изменившуюся
часть, а не на всю картотеку.

ЧТО ВАЖНО ПОМНИТЬ ПРИ ЧТЕНИИ РЕЗУЛЬТАТА. Новый чемпион почти всегда СЛАБЕЕ
прежнего по доход/пол - у EURCAD 4.86 -> 2.36, у CADCHF 6.25 -> 3.27. Это не
ухудшение, а снятие фантома: прежнее число было получено конфигом, у которого
одна сторона не торговала, поэтому не давала просадки, поэтому пол был мал.
Вопрос пересуда не в том, упало ли отношение (оно обязано упасть), а в том,
меняется ли ВЕРДИКТ против семьи.

Прогон идёт через тот же scripts/t159_v2_judge.py, теми же ногами и тем же
рецептом, с явно названным чемпионом (--champion), иначе судья снова выберет
вырожденного по действующему критерию.
"""
import argparse
import json
import io
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPICK = os.path.join(ROOT, "run_catalog", "T180_REPICK", "repick.json")


def changed_rows(path: str) -> list:
    rows = json.load(io.open(path, encoding="utf-8"))
    out = []
    for r in rows:
        old, clean = r.get("old"), r.get("clean")
        if not old or not clean:
            continue
        if clean[0] != old[0]:
            out.append(r)
    return out


def run_one(cat: str, champ: str, workers: int) -> int:
    cmd = [sys.executable, "-X", "utf8",
           os.path.join(ROOT, "scripts", "t159_v2_judge.py"),
           "--v2-judge", os.path.join("run_catalog", cat),
           "--champion", champ[:8],
           "--local-workers", str(workers)]
    print("=== %s: судим чистого чемпиона %s ===" % (cat, champ[:8]),
          flush=True)
    t0 = time.time()
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    tail = [l for l in (p.stdout or "").splitlines()
            if "СЕМЬЯ" in l or "окна+" in l or "чемпион " in l]
    for l in tail[:6]:
        print("   " + l[:120], flush=True)
    print("   rc=%d за %.1f мин" % (p.returncode, (time.time() - t0) / 60),
          flush=True)
    return p.returncode


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repick", default=REPICK)
    ap.add_argument("--local-workers", type=int, default=2)
    ap.add_argument("--only", nargs="*", default=[])
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        rows = [{"catalog": "A", "old": ["x", 1.0], "clean": ["y", 0.5]},
                {"catalog": "B", "old": ["z", 1.0], "clean": ["z", 1.0]},
                {"catalog": "C", "old": ["q", 1.0], "clean": None}]
        import tempfile
        fd, p = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        json.dump(rows, io.open(p, "w", encoding="utf-8"))
        got = [r["catalog"] for r in changed_rows(p)]
        os.unlink(p)
        assert got == ["A"], got
        print("самопроверка t180_rejudge: OK (пересуживаются только "
              "сменившиеся; каталог без чистых не берётся молча)")
        return 0

    rows = changed_rows(a.repick)
    if a.only:
        rows = [r for r in rows if r["catalog"] in a.only]
    print("к пересуду каталогов: %d" % len(rows))
    for r in rows:
        print("  %-22s %s -> %s  (доход/пол %.3f -> %.3f)"
              % (r["catalog"], r["old"][0][:8], r["clean"][0][:8],
                 r["old"][1], r["clean"][1]))
    if a.plan:
        return 0
    bad = 0
    for r in rows:
        if run_one(r["catalog"], r["clean"][0], a.local_workers):
            bad += 1
    print()
    print("ПЕРЕСУЖЕНО: %d, с ошибкой %d" % (len(rows) - bad, bad))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
