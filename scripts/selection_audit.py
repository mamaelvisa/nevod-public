# -*- coding: utf-8 -*-
"""КТО РАНЖИРУЕТ ПО МЕТРИКЕ И СПРОСИЛ ЛИ, ЕСТЬ ЛИ В ЭТОМ СИГНАЛ.

ЗАЧЕМ (17.09.2026). Измерено: отбор лучшего по одной половине ленты для НАСТРОЕК
несёт антисигнал - медиана случайно взятых кандидатов на чужой половине била медиану
отобранных как лучшие на трёх ногах из пяти, а отобранный лучшим проигрывал чемпиону
у пяти из пяти. При этом отбор по свойству НОГИ работает: доход ноги переносится с
половины на половину с rho +0.95 (robo), +0.89 (cent), +0.83 (alfa).

Разницу нельзя держать в голове: она решается ОДНИМ числом, которое стоит нуля
машинного времени (scripts/rank_signal.py). Поэтому правило такое: код, который
ранжирует кандидатов по метрике и берёт верх списка, обязан либо позвать предпроверку,
либо объявить КЛАПАНОМ, почему ранжирование здесь безопасно.

ЧТО СЧИТАЕТСЯ РАНЖИРОВАНИЕМ: sorted/max/min с key= по метрике (ipf, income, cash,
profit, доход, score, yield, level...). Сортировка по имени, времени или ключу словаря
метрикой не является и не ловится.

КЛАПАН - комментарий `rank:ok` С ПРИЧИНОЙ в той же или соседней строке. Причина
обязательна: "ранжируем для показа", "порядок не влияет на вывод", "кандидат один".
Клапан без причины - это молчание, а не объяснение.

    python -X utf8 scripts/selection_audit.py
    python -X utf8 scripts/selection_audit.py --quiet     # только долги
    python -X utf8 scripts/selection_audit.py --self-test
"""
import argparse
import glob
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: слова, по которым ключ сортировки считается МЕТРИКОЙ, а не порядком показа
#: СРАВНИВАЮТСЯ ЦЕЛЫЕ СЛОВА, А НЕ ПОДСТРОКИ (17.09): "duRATIOn_hours" содержит "ratio",
#: и подстрочный поиск объявлял долгом сортировку дыр в тиках по длительности - то есть
#: по точному факту, а не по шумной оценке. Двух ложных тревог из восемнадцати хватило,
#: чтобы правило начало читаться как формальность. Составное "net_profit" убрано: после
#: разбиения на слова его покрывает "profit".
METRICS = ("ipf", "income", "cash", "profit", "доход", "score", "yield",
           "level", "pnl", "sharpe", "ratio")

#: разделители имён: всё, что не буква и не цифра, включая подчёркивание
_WORD = re.compile(r"[^0-9a-zA-Zа-яА-ЯёЁ]+")


def metric_words(line: str) -> list:
    """Метрики, встреченные в строке ЦЕЛЫМ СЛОВОМ: ipf_base -> ipf, duration -> ничего."""
    words = set(_WORD.split(line.lower()))
    return sorted(w for w in words if w in METRICS)

#: идиомы ранжирования
RANKERS = ("sorted(", "max(", "min(", "nlargest", "nsmallest", "argmax", "argsort")

#: клапан
VALVE = "rank:ok"

#: прибор предпроверки
PRECHECK = "rank_signal"


def ranking_lines(text: str) -> list:
    """[(номер строки, текст)] - места, где код ранжирует ПО МЕТРИКЕ."""
    out = []
    for i, ln in enumerate(text.split(chr(10)), 1):
        low = ln.lower()
        if not any(r in ln for r in RANKERS):
            continue
        if "key=" not in ln and "key =" not in ln:
            continue
        if not metric_words(low):
            continue
        out.append((i, ln.strip()))
    return out


def excused(text: str, line_no: int, window: int = 2) -> str:
    """Причина клапана `rank:ok`, если он стоит рядом; пустая строка - клапана нет."""
    lines = text.split(chr(10))
    for j in range(max(0, line_no - 1 - window), min(len(lines), line_no + window)):
        if VALVE in lines[j]:
            tail = lines[j].split(VALVE, 1)[1].strip(" :-")
            return tail or "БЕЗ ПРИЧИНЫ"
    return ""


def audit(root: str = ROOT, pattern: str = "scripts/*.py") -> list:
    rows = []
    me = os.path.basename(__file__)
    for p in sorted(glob.glob(os.path.join(root, pattern))):
        name = os.path.basename(p)
        if name in (me, "rank_signal.py"):
            continue
        try:
            text = io.open(p, encoding="utf-8").read()
        except Exception:                                      # noqa: BLE001
            continue
        hits = ranking_lines(text)
        if not hits:
            continue
        has_check = PRECHECK in text
        for line_no, src in hits:
            why = excused(text, line_no)
            rows.append({"file": "scripts/" + name, "line": line_no,
                         "src": src[:88], "precheck": has_check,
                         "valve": why,
                         "ok": bool(has_check or (why and why != "БЕЗ ПРИЧИНЫ"))})
    return rows


def render(rows: list) -> str:
    """table:ok - перечень мест в коде, а не сравнение двух рук прогона."""
    bad = [r for r in rows if not r["ok"]]
    files = sorted({r["file"] for r in rows})
    L = ["РАНЖИРОВАНИЕ ПО МЕТРИКЕ: кто спросил, есть ли в нём сигнал",
         "мест %d в %d файлах; без предпроверки и без клапана: %d"
         % (len(rows), len(files), len(bad)),
         ""]
    for r in bad:
        L.append("  ДОЛГ  %s:%-5d %s" % (r["file"], r["line"], r["src"]))
    if not bad:
        L.append("  долгов нет")
    L += ["",
          "ЛЕКАРСТВО ОДНО ИЗ ДВУХ. Либо позвать scripts/rank_signal.py ДО отбора -",
          "он считает, переносится ли порядок кандидатов, и стоит нуля машинного",
          "времени. Либо поставить рядом клапан `rank:ok` С ПРИЧИНОЙ, если",
          "ранжирование здесь безопасно (для показа, порядок не влияет на вывод).",
          "Клапан без причины не считается: это молчание, а не объяснение."]
    return chr(10).join(L) + chr(10)


def self_test() -> int:
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        d = os.path.join(tmp, "scripts")
        os.makedirs(d)
        # ДОЛГ: ранжирует по метрике, предпроверки нет, клапана нет
        io.open(os.path.join(d, "a_driver.py"), "w", encoding="utf-8").write(
            "best = sorted(cand, key=lambda r: -r['ipf'])[0]" + chr(10))
        # НЕ ДОЛГ: есть клапан с причиной
        io.open(os.path.join(d, "b_driver.py"), "w", encoding="utf-8").write(
            "# rank:ok - для показа, вывод не зависит от порядка" + chr(10)
            + "rows = sorted(rows, key=lambda r: -r['income'])" + chr(10))
        # НЕ ДОЛГ: зовёт предпроверку
        io.open(os.path.join(d, "c_driver.py"), "w", encoding="utf-8").write(
            "import rank_signal" + chr(10)
            + "top = max(cand, key=lambda r: r['cash'])" + chr(10))
        # НЕ ЛОВИТСЯ: сортировка не по метрике
        io.open(os.path.join(d, "d_driver.py"), "w", encoding="utf-8").write(
            "names = sorted(syms, key=lambda s: s.lower())" + chr(10)
            # И НЕ ЛОВИТСЯ ПОДСТРОКА ВНУТРИ СЛОВА: в "duration" сидит "ratio",
            # а длительность дыры в тиках это точный факт, а не шумная оценка
            + "worst = max(gaps, key=lambda g: g['duration_hours'])" + chr(10))
        # КЛАПАН БЕЗ ПРИЧИНЫ - ЭТО ДОЛГ
        io.open(os.path.join(d, "e_driver.py"), "w", encoding="utf-8").write(
            "# rank:ok" + chr(10)
            + "top = max(cand, key=lambda r: r['profit'])" + chr(10))
        rows = audit(root=tmp)
        by = {r["file"]: r for r in rows}
        assert "scripts/a_driver.py" in by and not by["scripts/a_driver.py"]["ok"]
        assert by["scripts/b_driver.py"]["ok"], by["scripts/b_driver.py"]
        assert by["scripts/c_driver.py"]["ok"], by["scripts/c_driver.py"]
        assert "scripts/d_driver.py" not in by, "сортировка по имени - не метрика"
        assert not by["scripts/e_driver.py"]["ok"], "клапан без причины не считается"
        txt = render(rows)
        assert "без предпроверки и без клапана: 2" in txt, txt
        assert "a_driver" in txt and "e_driver" in txt, txt
    print("самопроверка selection_audit: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--quiet", action="store_true", help="печатать только при долгах")
    ap.add_argument("--strict", action="store_true", help="долг это код возврата 1")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    rows = audit()
    bad = [r for r in rows if not r["ok"]]
    if not a.quiet or bad:
        print(render(rows), end="")
    return 1 if (bad and a.strict) else 0


if __name__ == "__main__":
    sys.exit(main())
