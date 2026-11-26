# -*- coding: utf-8 -*-
"""ОГОВОРКА БЕЗ ПЕРЕСЧЁТА - ЭТО МУСОР ПОД КОВРОМ. Сторож этого правила.

ЗАЧЕМ (оператор, 17.09.2026). Ночью выяснилось, что все прогоны выключения стороны
шли на ленте БЕЗ спреда, а сравнивались с чемпионом, который спред платит. Я пометил
это оговоркой в выводе и пошёл дальше. Оператор назвал вещь своим именем: оговорка -
это и есть мусор под ковром. Через час пересчёт перевернул три вывода из одиннадцати,
и один из них - крупный (у GBPUSD победа 74% стала поражением). То есть оговорка не
"снизила уверенность", а СКРЫВАЛА неверный вывод, который продолжал читаться как
верный.

ЧТО ЗДЕСЬ ПРОВЕРЯЕТСЯ. В docs/FINDINGS.md каждая оговорка обязана быть ОДНОГО ИЗ ДВУХ
РОДОВ, и род обязан быть НАЗВАН, а не угадан читателем:

  * ДОЛГ - вводные условия прогона оказались негодными, и правильный ответ это
    ПЕРЕСЧЁТ. Такая оговорка законна ровно пока пересчёт назначен, и обязана нести
    номер задачи, которая им владеет (T-000 или D-000). Без номера это долг, о
    котором никто не помнит;
  * ГРАНИЦА КОРПУСА - пересчётом не лечится вообще: независимых годовых наблюдений
    столько, сколько их есть; лента одна на все книги; бэктест не знает
    проскальзывания на перезапуске. Такая оговорка вечна и помечается словами
    ГРАНИЦА КОРПУСА.

Различить их машина не может и не пытается: она требует, чтобы род был написан.
Именно это и отличает честную оговорку от мусора - у честной есть либо владелец,
либо признание, что лечения не существует.

ПОЧЕМУ ИМЕННО ТАК, А НЕ "ЗАПРЕТИТЬ ОГОВОРКИ". Запретить нельзя: половина оговорок
в этом файле - настоящие границы корпуса, и без них выводы читались бы шире, чем
измерены. Прибор устроен как parity_unverified_audit.py, у которого то же правило
для отметок UNVERIFIED, и который живёт в preflight с 07.09 без единого ложного
срабатывания.

    python -X utf8 scripts/caveat_audit.py
    python -X utf8 scripts/caveat_audit.py --quiet      # только сбои
    python -X utf8 scripts/caveat_audit.py --self-test
"""
import argparse
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: файлы, где оговорка обязана нести род
DOCS = ("docs/FINDINGS.md",)

#: ИСТОЧНИКИ СВОДОК ОПЕРАТОРУ. Самая опасная оговорка ночи 17.09 стояла именно
#: здесь: оператор читает PDF и по нему решает, а не по FINDINGS. Поэтому каждый
#: пункт раздела "оговорки" проверяется тем же правилом. Род читается в готовом
#: документе естественно - "(T-274)" говорит читателю, кто этим занят, а
#: "ГРАНИЦА КОРПУСА" честно говорит, что лечения не существует.
PDF_SRC = "docs/reports/pdf/src"

#: СВОДКИ, НАПИСАННЫЕ ДО РОЖДЕНИЯ ПРАВИЛА (17.09.2026). Они уже доставлены
#: оператору и прочитаны; переписывать доставленное задним числом - подделка
#: улики, а не наведение порядка. Список ЗАМОРОЖЕН и назван поимённо: любой
#: новый источник судится с первого дня, и "забыть добавить сюда" нельзя -
#: имена перечислены, а не выведены из даты файла.
GRANDFATHERED = (
    "2026-09-15_dnevnaya_smena.yaml",
    "2026-09-15_nochnaya_smena.yaml",
    "2026-09-16_audit_organizacii.yaml",
    "arhitektura_schetov.yaml",
    "nochnaya_smena.yaml",
    "nochnaya_smena_12.yaml",
    "nochnaya_smena_14.yaml",
    "vzaimnaya_vyruchka.yaml",
)

#: по этим словам строка считается ОГОВОРКОЙ
MARKERS = ("ОГОВОРКА", "ОГОВОРКИ", "ОГОВОРКУ", "ОГОВОРКОЙ",
           "оговорка", "оговорки", "оговоркой", "с оговоркой")

#: род "долг": оговорка обязана назвать задачу, которая владеет пересчётом
TASK = re.compile(r"\b[TD]-\d{2,4}\b")

#: род "вечная": пересчётом не лечится
FOREVER = "ГРАНИЦА КОРПУСА"

#: сколько строк после маркера считается телом оговорки
BODY_LINES = 6


def blocks(text: str) -> list:
    """[(номер строки, текст оговорки)] - маркер плюс её тело.

    Тело берётся ВПЕРЁД до пустой строки или следующего пункта, но не больше
    BODY_LINES: номер задачи ставят рядом с оговоркой, а не через страницу.
    """
    lines = text.split(chr(10))
    out = []
    for i, ln in enumerate(lines):
        if not any(m in ln for m in MARKERS):
            continue
        # ОТРИЦАНИЕ - НЕ ОГОВОРКА. "Это не оговорка, а пересчёт" - утверждение О
        # ПРАВИЛЕ, и краснеть на нём значит наказывать за упоминание правила, то
        # есть учить обходить его молчанием. Поймано 17.09 на собственном тексте.
        if any(neg in ln for neg in ("не оговорка", "НЕ ОГОВОРКА", "не оговорки",
                                     "не оговоркой", "не оговорку")):
            continue
        body = [ln]
        for j in range(i + 1, min(i + 1 + BODY_LINES, len(lines))):
            nxt = lines[j]
            if not nxt.strip() or nxt.lstrip().startswith("* **"):
                break
            body.append(nxt)
        out.append((i + 1, chr(10).join(body)))
    return out


def judge(block: str) -> tuple:
    """(род, ок): 'граница', 'долг' или 'без рода'."""
    if FOREVER in block:
        return "граница", True
    m = TASK.search(block)
    if m:
        return "долг %s" % m.group(0), True
    return "без рода", False


def flat(item) -> str:
    """Пункт оговорки строкой. YAML превращает "слово: пояснение" в СЛОВАРЬ, и без
    разворачивания род терялся бы вместе с пояснением, где он обычно и стоит."""
    if isinstance(item, dict):
        return "; ".join("%s: %s" % (k, flat(v)) for k, v in item.items())
    if isinstance(item, (list, tuple)):
        return "; ".join(flat(x) for x in item)
    return str(item)


def pdf_caveats(root: str = ROOT, srcdir: str = PDF_SRC) -> list:
    """Пункты раздела "оговорки" из источников сводок оператору."""
    import glob
    out = []
    try:
        import yaml
    except ImportError:                                        # noqa: BLE001
        return out
    for p in sorted(glob.glob(os.path.join(root, srcdir, "*.yaml"))):
        try:
            d = yaml.safe_load(io.open(p, encoding="utf-8")) or {}
        except Exception:                                      # noqa: BLE001
            continue
        if os.path.basename(p) in GRANDFATHERED:
            continue
        items = d.get("оговорки") or []
        if isinstance(items, str):
            items = [items]
        rel = os.path.relpath(p, root).replace(chr(92), "/")
        for i, it in enumerate(items, 1):
            out.append((rel, i, flat(it)))
    return out


def audit(root: str = ROOT, docs=DOCS, srcdir: str = PDF_SRC) -> list:
    rows = []
    for rel in docs:
        p = os.path.join(root, rel)
        if not os.path.exists(p):
            continue
        text = io.open(p, encoding="utf-8").read()
        for line, block in blocks(text):
            kind, ok = judge(block)
            head = block.split(chr(10))[0].strip()
            rows.append({"file": rel, "line": line, "kind": kind, "ok": ok,
                         "head": head[:96]})
    for rel, i, item in pdf_caveats(root, srcdir):
        kind, ok = judge(item)
        rows.append({"file": rel, "line": i, "kind": kind, "ok": ok,
                     "head": item.strip()[:96]})
    return rows


def render(rows: list) -> str:
    bad = [r for r in rows if not r["ok"]]
    L = ["ОГОВОРКИ: у каждой обязан быть РОД - задача-владелец пересчёта или "
         "ГРАНИЦА КОРПУСА"]
    for r in rows:
        L.append("  %-10s %s:%-5d %s" % ("ok" if r["ok"] else "БЕЗ РОДА",
                                         r["file"], r["line"], r["head"]))
    L.append("оговорок %d, без рода %d" % (len(rows), len(bad)))
    if bad:
        L += ["",
              "ОГОВОРКА БЕЗ РОДА - ЭТО МУСОР ПОД КОВРОМ. Либо назови задачу, которая",
              "владеет ПЕРЕСЧЁТОМ (вводные были негодны - лечится прогоном), либо",
              "напиши ГРАНИЦА КОРПУСА (пересчётом не лечится: столько наблюдений,",
              "одна лента, бэктест не знает перезапуска)."]
    return chr(10).join(L) + chr(10)


def self_test() -> int:
    good_task = ("ОГОВОРКА, ЕЩЁ НЕ СНЯТАЯ ПЕРЕСЧЁТОМ: прогоны шли без спреда." + chr(10)
                 + "  Пересчёт назначен, владелец T-274.")
    assert judge(good_task)[1], judge(good_task)
    assert judge(good_task)[0].startswith("долг T-274"), judge(good_task)
    good_forever = "ОГОВОРКА: независимых годовых наблюдений около четырёх. ГРАНИЦА КОРПУСА."
    assert judge(good_forever) == ("граница", True), judge(good_forever)
    bad = "ОГОВОРКА: числа могут быть чуть другими, но вывод вряд ли изменится."
    assert judge(bad) == ("без рода", False), judge(bad)
    # ТЕЛО БЕРЁТСЯ ВПЕРЁД И ОБРЫВАЕТСЯ НА СЛЕДУЮЩЕМ ПУНКТЕ: номер задачи из ЧУЖОЙ
    # находки не смеет закрывать эту оговорку.
    text = (chr(10).join(["* **ПЕРВЫЙ ВЫВОД**", "  ОГОВОРКА: тут ничего не названо.",
                          "* **ВТОРОЙ ВЫВОД** T-999", "  всё хорошо"]))
    b = blocks(text)
    assert len(b) == 1, b
    assert judge(b[0][1]) == ("без рода", False), b[0][1]
    # ОТРИЦАНИЕ НЕ СЧИТАЕТСЯ ОГОВОРКОЙ
    assert blocks("  Это не оговорка, а пересчёт - 125 заданий фермы.") == []
    assert len(blocks("  ОГОВОРКА: тут ничего не названо.")) == 1
    # ПУСТАЯ СТРОКА ТОЖЕ ОБРЫВАЕТ ТЕЛО
    text2 = chr(10).join(["  ОГОВОРКА: не названо.", "", "  а тут T-111"])
    assert judge(blocks(text2)[0][1]) == ("без рода", False)
    # ПУНКТ СВОДКИ ОПЕРАТОРУ СУДИТСЯ ТЕМ ЖЕ ПРАВИЛОМ, И ЭТО ПРОВЕРЯЕТСЯ НА ДИСКЕ,
    # а не на строке в памяти: раздел "оговорки" читается из настоящего источника.
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "src")
        os.makedirs(src)
        io.open(os.path.join(src, "a.yaml"), "w", encoding="utf-8").write(
            "тема: проба" + chr(10) + "оговорки:" + chr(10)
            + "  - Перенос на торговый профиль не делался (T-274)." + chr(10)
            + "  - Наблюдений столько, сколько есть. ГРАНИЦА КОРПУСА." + chr(10)
            + "  - Числа могут быть чуть другими." + chr(10))
        io.open(os.path.join(src, "nochnaya_smena_12.yaml"), "w",
                encoding="utf-8").write("оговорки:" + chr(10) + "  - без рода" + chr(10))
        got = audit(root=tmp, docs=(), srcdir="src")
        assert len(got) == 3, got          # замороженная сводка не судится
        assert [r["ok"] for r in got] == [True, True, False], got
    # СЛОВАРНЫЙ ПУНКТ РАЗВОРАЧИВАЕТСЯ: род обычно стоит в пояснении, а не в ключе
    assert flat({"Числа другие": "пересчёт назначен, T-274"}).endswith("T-274")
    assert judge(flat({"Числа другие": "пересчёт назначен, T-274"}))[1]
    txt = render([{"file": "d.md", "line": 3, "kind": "без рода", "ok": False,
                   "head": "ОГОВОРКА: ничего"}])
    assert "БЕЗ РОДА" in txt and "МУСОР ПОД КОВРОМ" in txt, txt
    print("самопроверка caveat_audit: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--quiet", action="store_true", help="печатать только сбои")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    rows = audit()
    bad = [r for r in rows if not r["ok"]]
    if not a.quiet or bad:
        print(render(rows), end="")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
