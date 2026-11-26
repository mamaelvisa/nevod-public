# -*- coding: utf-8 -*-
"""T-346 п.1: у СКОЛЬКИХ карточек корпуса издержки вообще включены.

ЗАЧЕМ ИМЕННО ЭТО ЧИСЛО. Расхождение T-346 (стоп-аут и пол капитала не видят
переноса на ОТКРЫТОЙ корзине - своп попадает в баланс одним скачком при
закрытии) проявляется только там, где издержки включены вовсе. Если у заметной
части корпуса их нет, то у этой части и расхождения нет, и её надо считать
отдельно - иначе поправка будет применена к прогонам, которых она не касается.

КАК СЧИТАЕТСЯ, И ГДЕ ТУТ ДОПУЩЕНИЕ. Карточек в каталоге почти двести тысяч,
читать каждую - часы. Флаги издержек кладёт ДРАЙВЕР ПОДАЧИ, один на каталог,
поэтому внутри каталога они почти всегда одинаковы. Прибор читает по
SAMPLE_PER_DIR карточек с каталога и ПРОВЕРЯЕТ ОДНОРОДНОСТЬ: если внутри
каталога флаги разошлись, каталог помечается разнородным и в умножение не идёт,
а считается поимённо. Допущение названо, а не спрятано, и оно проверяемо.

    python -X utf8 scripts/t346_cost_coverage.py
    python -X utf8 scripts/t346_cost_coverage.py --self-test
"""
from __future__ import annotations

import argparse
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

SAMPLE_PER_DIR = 3
CAT = os.path.join(ROOT, "run_catalog")


def costs_of(card: dict) -> tuple:
    """(своп включён, комиссия включена) по флагам воркера этой карточки.

    ФЛАГИ ЛЕЖАТ В ДВУХ РАЗНЫХ МЕСТАХ, и первая редакция прибора смотрела только
    в одно. У карточек полка (кампании, свипы) worker_flags стоит НАВЕРХУ; у
    карточек стандартного формата (паспорта T215, чемпионы) - ВНУТРИ
    test_runs[0]. Читая только верх, прибор объявил все сто паспортных карточек
    AUDCAD "без издержек", хотя флаги там есть.

    ОТСУТСТВИЕ ПОЛЯ - ЭТО НЕ 'ИЗДЕРЖЕК НЕТ', А 'НЕИЗВЕСТНО'. Смешивать их нельзя:
    первое занижает долю затронутых карточек, а именно эту долю прибор и меряет.
    """
    fl = card.get("worker_flags")
    if fl is None:
        tr = (card.get("test_runs") or [{}])
        if tr and isinstance(tr[0], dict):
            fl = tr[0].get("worker_flags")
    if fl is None:
        return (None, None)
    if not isinstance(fl, list):
        return (None, None)
    return ("--enable-swap" in fl, "--enable-commission" in fl)


def scan(cat_dir: str = CAT, sample: int = SAMPLE_PER_DIR, progress=None) -> dict:
    from python_bridge.catalog import cardfile
    total = both = neither = partial = unknown = 0
    mixed_dirs = []
    dirs = sorted(d for d in os.listdir(cat_dir) if os.path.isdir(os.path.join(cat_dir, d)))
    for i, d in enumerate(dirs, 1):
        p = os.path.join(cat_dir, d)
        try:
            names = [f for f in os.listdir(p)
                     if f.endswith(".json") or f.endswith(".json.gz")]
        except OSError:
            continue
        if not names:
            continue
        seen = set()
        for n in names[:sample]:
            try:
                seen.add(costs_of(cardfile.read_json(os.path.join(p, n))))
            except Exception:
                seen.add((None, None))
        total += len(names)
        if len(seen) > 1:
            mixed_dirs.append((d, len(names)))
            unknown += len(names)
        else:
            sw, cm = next(iter(seen))
            if sw is None:
                unknown += len(names)
            elif sw and cm:
                both += len(names)
            elif not sw and not cm:
                neither += len(names)
            else:
                partial += len(names)
        if progress and i % 50 == 0:
            progress(i, len(dirs), total)
    return {"dirs": len(dirs), "cards": total, "both": both, "neither": neither,
            "partial": partial, "unknown": unknown, "mixed_dirs": mixed_dirs}


def render(r: dict) -> str:
    t = max(1, r["cards"])
    L = ["У СКОЛЬКИХ КАРТОЧЕК КОРПУСА ВКЛЮЧЕНЫ ИЗДЕРЖКИ (T-346 п.1)", "",
         "каталогов %d, карточек %d" % (r["dirs"], r["cards"]), "",
         "  и своп, и комиссия   %8d  %5.1f%%" % (r["both"], 100.0 * r["both"] / t),
         "  только одно из двух  %8d  %5.1f%%" % (r["partial"], 100.0 * r["partial"] / t),
         "  ни того, ни другого  %8d  %5.1f%%" % (r["neither"], 100.0 * r["neither"] / t),
         "  не определено        %8d  %5.1f%%" % (r["unknown"], 100.0 * r["unknown"] / t),
         "",
         "ЧИТАТЬ ТАК. Расхождение T-346 (стоп-аут и пол не видят переноса на",
         "открытой корзине) касается ТОЛЬКО первых двух строк. Карточки без",
         "издержек им не затронуты вовсе, и поправку к ним применять нельзя.",
         "",
         "ДОПУЩЕНИЕ, НАЗВАННОЕ ВСЛУХ: флаги читаются по %d карточкам с каталога и"
         % SAMPLE_PER_DIR,
         "распространяются на весь каталог; каталог, внутри которого флаги",
         "разошлись, в умножение НЕ идёт и попадает в 'не определено'."]
    if r["mixed_dirs"]:
        L += ["", "РАЗНОРОДНЫЕ КАТАЛОГИ (%d):" % len(r["mixed_dirs"])]
        for d, n in r["mixed_dirs"][:15]:
            L.append("    %-44s %d карточек" % (d, n))
        if len(r["mixed_dirs"]) > 15:
            L.append("    ... ещё %d" % (len(r["mixed_dirs"]) - 15))
    return chr(10).join(L) + chr(10)


def self_test() -> int:
    bad = []
    # 1. флаги читаются как есть
    if costs_of({"worker_flags": ["--enable-swap", "--enable-commission"]}) != (True, True):
        bad.append("оба флага прочитаны неверно")
    if costs_of({"worker_flags": ["--enable-swap"]}) != (True, False):
        bad.append("одиночный флаг прочитан неверно")
    if costs_of({}) != (None, None):
        bad.append("карточка БЕЗ поля флагов обязана дать неизвестность, а не "
                   "'издержек нет' - это разные вещи")
    # ФЛАГИ ВНУТРИ test_runs: ровно та половина, которую первая редакция не видела
    if costs_of({"test_runs": [{"worker_flags": ["--enable-swap", "--enable-commission"]}]})             != (True, True):
        bad.append("флаги внутри test_runs не найдены - сто паспортных карточек "
                   "снова прочтутся как беcплатные")
    if costs_of({"worker_flags": []}) != (False, False):
        bad.append("ПУСТОЙ список флагов - это именно 'издержек нет', не неизвестность")
    # 2. СЛОМАННОЕ ПОЛЕ НЕ ЧИТАЕТСЯ КАК 'издержек нет': это разные вещи, и
    #    смешать их значит занизить долю затронутых карточек
    if costs_of({"worker_flags": "строка вместо списка"}) != (None, None):
        bad.append("сломанное поле прочиталось как отсутствие издержек")
    # 3. проценты не делятся на ноль на пустом корпусе
    txt = render({"dirs": 0, "cards": 0, "both": 0, "neither": 0, "partial": 0,
                  "unknown": 0, "mixed_dirs": []})
    if "%" not in txt:
        bad.append("пустой корпус уронил печать")
    if bad:
        print("САМОПРОВЕРКА t346_cost_coverage: ПРОВАЛ")
        for b in bad:
            print("  *", b)
        return 1
    print("САМОПРОВЕРКА t346_cost_coverage: OK (флаги наверху И внутри test_runs, "
          "отсутствие поля не равно отсутствию издержек, пустой корпус не делит на ноль)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sample", type=int, default=SAMPLE_PER_DIR)
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports",
                                                  "T346_cost_coverage.txt"))
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()

    def prog(i, n, cards):
        print("[t346] каталогов %d из %d, карточек учтено %d" % (i, n, cards), flush=True)

    r = scan(sample=a.sample, progress=prog)
    txt = render(r)
    io.open(a.out, "w", encoding="utf-8", newline=chr(10)).write(txt)
    print(txt, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
