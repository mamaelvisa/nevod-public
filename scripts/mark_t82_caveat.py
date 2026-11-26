# -*- coding: utf-8 -*-
"""Mark (never delete) every gold run computed before trade-session modeling.

Operator's order, 2026-08-13 night, second half: the runs made on the
"crooked" no-session engine stay on disk, but they must be MARKED so no
future session quotes their absolutes as market truth.

What "crooked" means here (task Т82): the engine filled XAUUSD orders
during the symbol's daily trade break (01:xx server, longer on Mondays) -
11 624 real-tester rejections `[Market closed]` on one calm quarter alone.
Quotes flow through the break, so the tape LOOKS tradable; the venue is
not. Every knee and take-profit python placed in that hour is a fantasy
fill, and martingale path-dependence propagates it forward through the
whole run.

Mechanism of the mark, chosen to be non-invasive:
  * one `_T82_CAVEAT.md` + `_t82_caveat.json` PER DIRECTORY that holds
    affected results (cards `XAUUSD*.json`, or an ab-runner `runs.json`
    mentioning XAUUSD);
  * existing files are NEVER touched - catalog documents must not be
    appended to (doubles the SQL index, LAB_MANUAL), and results must not
    be deleted (operator: mark, do not remove);
  * idempotent - rerunning refreshes markers, never duplicates them.

    python -X utf8 scripts/mark_t82_caveat.py            # показ
    python -X utf8 scripts/mark_t82_caveat.py --apply    # поставить метки
"""
import argparse
import glob
import io
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATALOG_ROOT = os.path.join(ROOT, "run_catalog")

MARK_MD = "_T82_CAVEAT.md"
MARK_JSON = "_t82_caveat.json"

MD_TEXT = """# МЕТКА Т82: считано ДО моделирования торговых сессий

Прогоны золота в этом каталоге исполнены движком, который торговал в
СЕССИОННЫЙ ПЕРЕРЫВ XAUUSD (01:xx серверного; понедельники шире). Реальный
тестер на спокойном квартале дал 11 624 отказа `[Market closed]` на тех
же операциях; знак квартального P&L при этом противоположный питоновскому
(+6 263 против -1 068 при согласии двух путей питона до 0.06%).

ЧТО ЭТО ЗНАЧИТ ПРИ ЧТЕНИИ:
  * АБСОЛЮТЫ (профит, плавающая, полы, частоты срабатывания гардов) -
    для рынка без перерывов, НЕ цитировать как рыночную правду;
  * ВНУТРЕННИЕ A/B (плечо против плеча этого же движка) остаются
    честными как сравнения;
  * данные НЕ удалять - это запись эпохи, приказ оператора 13.08.2026.

Полное досье и repro: docs/tasks/Т82_торговые_сессии_символа.md.
Метка поставлена scripts/mark_t82_caveat.py; после фикса Т82 новые
прогоны кладутся в НОВЫЕ каталоги, сюда не дописывать.
"""


# AB-runner dirs whose runs.json carries no symbol field at all - identified
# by name instead. The gold champion's run_id in a dir name IS the symbol tag.
_NAME_TAGS = ("XAUUSD", "73730c78", "T73_CEILING", "T76_STANDDOWN")


def affected(dirpath: str) -> str | None:
    """Why this directory is affected, or None."""
    # the TAPE is honest data; only ENGINE results carry the caveat
    if "tick_cache" in dirpath:
        return None
    base = os.path.basename(dirpath)
    if any(t in base for t in _NAME_TAGS) and (
            os.path.isfile(os.path.join(dirpath, "runs.json"))
            or os.path.isfile(os.path.join(dirpath, "report.txt"))):
        return "золотой AB-каталог (по имени)"
    if glob.glob(os.path.join(dirpath, "XAUUSD*.json")):
        return "карточки XAUUSD"
    rj = os.path.join(dirpath, "runs.json")
    if os.path.isfile(rj):
        try:
            with open(rj, encoding="utf-8") as f:
                head = f.read(200_000)
            if "XAUUSD" in head:
                return "runs.json c XAUUSD"
        except Exception:                                     # noqa: BLE001
            pass
    # report-style dirs whose numbers came from gold cards
    rep = os.path.join(dirpath, "report.txt")
    if os.path.isfile(rep):
        try:
            with open(rep, encoding="utf-8") as f:
                if "XAUUSD" in f.read(100_000):
                    return "отчёт по XAUUSD"
        except Exception:                                     # noqa: BLE001
            pass
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="метка Т82 на золотых каталогах")
    ap.add_argument("--apply", action="store_true", help="поставить метки")
    a = ap.parse_args(argv)

    stamped, seen = 0, 0
    for dirpath, dirnames, filenames in os.walk(CATALOG_ROOT):
        # queue internals hold no results
        if os.sep + "_queue" in dirpath:
            continue
        why = affected(dirpath)
        if not why:
            continue
        seen += 1
        rel = os.path.relpath(dirpath, ROOT)
        print(f"  {'МЕЧУ' if a.apply else 'помечу'}  {rel}  ({why})")
        if not a.apply:
            continue
        with open(os.path.join(dirpath, MARK_MD), "w", encoding="utf-8") as f:
            f.write(MD_TEXT)
        with open(os.path.join(dirpath, MARK_JSON), "w", encoding="utf-8") as f:
            json.dump({
                "caveat": "t82_no_trade_sessions",
                "symbol": "XAUUSD",
                "marked_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "reason": why,
                "dossier": "docs/tasks/Т82_торговые_сессии_символа.md",
                "reading": {
                    "absolutes": "not market truth - engine filled during trade breaks",
                    "internal_ab": "fair as comparisons",
                },
            }, f, ensure_ascii=False, indent=1)
        stamped += 1

    print(f"\nзатронуто каталогов: {seen}" + (f", помечено: {stamped}" if a.apply else
          "  (показ; поставить: --apply)"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
