# -*- coding: utf-8 -*-
"""T-259: та же лента, та же длина окна, ДРУГАЯ сетка стартов - совпадёт ли картина.

ВОПРОС ОПЕРАТОРА (08.09.2026): «сдвинем старт окон на две недели и прогоним все тикеры
заново - для двойной верификации; если пойдёт рандом, это повод серьёзно усомниться в
применимости сетапов». Проверка честная: если результат окна - свойство конфига и
рынка, то сетка стартов, сдвинутая на полмесяца, обязана дать ту же картину; если
числа скачут, мы меряем шум нарезки, а не поведение ноги.

Считается по ЦИКЛАМ карточки (close_time + profit), поэтому граница окна может быть
любой датой и прогонов не нужно вовсе: 13 ног x 2 сетки x 38 окон - около минуты на
одном ядре, ферма не используется.

ЧТО СРАВНИВАЕТСЯ по каждой ноге: худшее окно, лучшее окно, медиана и знак худшего окна
(убыточен ли худший год) на сетке A (старт 1-го числа) и на сетке B (сдвиг +15 дней).
Вывод считается устойчивым, если у ноги СОВПАДАЕТ ЗНАК худшего окна и худшие значения
отличаются не больше, чем на порог (по умолчанию 35%).

    python -X utf8 scripts/t259_grid_crosscheck.py
    python -X utf8 scripts/t259_grid_crosscheck.py --offset-days 15 --months 12
    python -X utf8 scripts/t259_grid_crosscheck.py --self-test
"""
import argparse
import glob
import io
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
CARDS = os.path.join("run_catalog", "T215_ROBO_*__p*", "realmoney.json")
TOLERANCE = 0.35


def _rss_mb() -> float:
    """Сколько памяти держит процесс. Без внешних зависимостей: на Windows
    берётся из psutil, если он есть, иначе -1 (и это честно печатается)."""
    try:
        import psutil
        return psutil.Process().memory_info().rss / 1048576.0
    except Exception:                                           # noqa: BLE001
        return -1.0


def grids(card: dict, first_start: str, months: int, step_days: int, shifts: int, offset: int) -> list:
    from t252_window_shift import shift_table_days
    return shift_table_days(card, first_start, months, step_days, shifts, offset)


def summarize(rows: list) -> dict:
    if not rows:
        return {}
    inc = sorted(r["income"] for r in rows)
    flo = sorted(r["floor_float"] for r in rows)
    worst = min(rows, key=lambda r: r["income"]) # rank:ok - крайнее значение для ОПИСАНИЯ разброса окон, а не отбор
    return {"n": len(rows), "worst": inc[0], "best": inc[-1], "median": inc[len(inc) // 2],
            "worst_start": worst["start"], "floor_max": flo[-1]}


def compare(a: dict, b: dict, tol: float = TOLERANCE) -> dict:
    """Совпала ли картина: знак худшего окна и близость худших значений."""
    if not a or not b:
        return {"ok": False, "why": "нет одной из сеток"}
    same_sign = (a["worst"] >= 0) == (b["worst"] >= 0)
    base = max(abs(a["worst"]), abs(b["worst"]), 1.0)
    rel = abs(a["worst"] - b["worst"]) / base
    ok = same_sign and rel <= tol
    why = ""
    if not same_sign:
        why = "ЗНАК ХУДШЕГО ОКНА РАЗНЫЙ"
    elif rel > tol:
        why = "худшие окна расходятся на %.0f%%" % (100 * rel)
    return {"ok": ok, "same_sign": same_sign, "rel": rel, "why": why}


def render(rows: list, months: int, offset: int, secs: float, rss: float) -> str:
    L = ["ДВОЙНАЯ ПРОВЕРКА СЕТКОЙ СТАРТОВ (T-259): окна по %d мес, сетка B сдвинута на %d дней" % (months, offset),
         "считается по циклам карточки, прогонов ноль; сошлось = знак худшего окна тот же и худшие значения ближе %d%%"
         % int(100 * TOLERANCE),
         "",
         "%-8s %10s %10s %10s | %10s %10s %10s | %s" %
         ("нога", "A худшее", "A медиана", "A лучшее", "B худшее", "B медиана", "B лучшее", "сошлось")]
    ok_n = 0
    for r in rows:
        a, b, c = r["a"], r["b"], r["cmp"]
        if not a or not b:
            L.append("%-8s %s" % (r["symbol"], c.get("why", "нет данных")))
            continue
        ok_n += 1 if c["ok"] else 0
        L.append("%-8s %10.0f %10.0f %10.0f | %10.0f %10.0f %10.0f | %s" % (
            r["symbol"], a["worst"], a["median"], a["best"], b["worst"], b["median"], b["best"],
            "да" if c["ok"] else c["why"]))
    L.append("")
    L.append("сошлось у %d ног из %d; счёт занял %.1f с, память %s" %
             (ok_n, len(rows), secs, ("%.0f МБ" % rss) if rss > 0 else "не измерена"))
    L.append("ЧИТАТЬ ТАК: расхождение знака худшего окна означает, что вывод «эта нога переживает")
    L.append("любой год» держится на выборе сетки, а не на ноге - такой сетап применять нельзя.")
    return "\n".join(L) + "\n"


def run(months: int = 12, step_days: int = 30, shifts: int = 38, offset: int = 15,
        first_start: str = "2022-06-01", pattern: str = CARDS) -> tuple:
    from t252_window_shift import load_card
    t0, rows = time.time(), []
    for p in sorted(glob.glob(os.path.join(ROOT, pattern))):
        card = load_card(p)
        a = summarize(grids(card, first_start, months, step_days, shifts, 0))
        b = summarize(grids(card, first_start, months, step_days, shifts, offset))
        rows.append({"symbol": card["symbol"], "a": a, "b": b, "cmp": compare(a, b)})
    return rows, time.time() - t0, _rss_mb()


def self_test() -> int:
    a = {"n": 38, "worst": 800.0, "best": 2000.0, "median": 1500.0, "worst_start": "2023-05-01", "floor_max": 800.0}
    assert compare(a, dict(a, worst=900.0))["ok"]
    assert not compare(a, dict(a, worst=-100.0))["ok"]
    assert compare(a, dict(a, worst=-100.0))["why"] == "ЗНАК ХУДШЕГО ОКНА РАЗНЫЙ"
    far = compare(a, dict(a, worst=200.0))
    assert not far["ok"] and "расходятся" in far["why"]
    assert not compare(a, {})["ok"]
    txt = render([{"symbol": "TEST", "a": a, "b": dict(a, worst=900.0), "cmp": compare(a, dict(a, worst=900.0))}],
                 12, 15, 1.2, 128.0)
    assert "сошлось у 1 ног из 1" in txt and "TEST" in txt
    print("самопроверка t259_grid_crosscheck: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--months", type=int, default=12)
    ap.add_argument("--step-days", type=int, default=30)
    ap.add_argument("--shifts", type=int, default=38)
    ap.add_argument("--offset-days", type=int, default=15)
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports", "T259_grid_crosscheck.txt"))
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    rows, secs, rss = run(a.months, a.step_days, a.shifts, a.offset_days)
    txt = render(rows, a.months, a.offset_days, secs, rss)
    print(txt, end="")
    io.open(a.out, "w", encoding="utf-8", newline="\n").write(txt)
    print("отчёт:", os.path.relpath(a.out, ROOT))
    return 1 if any(not r["cmp"]["ok"] for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
