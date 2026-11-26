# -*- coding: utf-8 -*-
"""Выгрузка открытых задач в ПЛОСКИЙ TXT - для чтения вне репозитория.

ЗАЧЕМ ОТДЕЛЬНО ОТ --render. `tasks.py --render` делает docs/BACKLOG.md, и это
файл ДЛЯ РЕПОЗИТОРИЯ: markdown, ссылки, полные тексты why/accept, 180 КБ. Его
неудобно открыть на рабочем столе и невозможно прочитать с телефона. Здесь
другое назначение - одна страница, по одной строке на задачу, без markdown.

ПОРЯДОК ТОТ ЖЕ, ЧТО У РЕЕСТРА, И ЭТО НЕ УКРАШЕНИЕ: слой (docs/PLAN.md), внутри
слоя приоритет. Слой 0 печатается первым и отдельно, потому что правило
PLAN.md гласит: пока прибор не проверен, число слоя 1 не результат.

ASCII-МАТЕМАТИКА. Файл попадает на рабочий стол, то есть под то же правило
CLAUDE.md, что и отчёты в чат: никаких не-ASCII матзнаков рядом с цифрой.
Заголовки пишутся здесь, тексты задач приходят из docs/tasks.yaml, который
проверяет preflight - поэтому проверять надо ровно этот файл, и он проверяется
самопроверкой ниже.

    python -X utf8 scripts/tasks_export_txt.py
    python -X utf8 scripts/tasks_export_txt.py --out "C:/куда/угодно.txt"
    python -X utf8 scripts/tasks_export_txt.py --self-test
"""
from __future__ import annotations

import argparse
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

LAYERS = {
    0: "СЛОЙ 0 - ГОВОРИТ ЛИ ПРИБОР ПРАВДУ (пока открыт, число слоя 1 не результат)",
    1: "СЛОЙ 1 - ЕСТЬ ЛИ ЭДЖ ВООБЩЕ",
    2: "СЛОЙ 2 - БЕЗОПАСНО ЛИ ЭТИМ ТОРГОВАТЬ",
    3: "СЛОЙ 3 - ИНФРАСТРУКТУРА (делается ровно настолько, насколько мешает выше)",
}

# Задачи, которые оператор просил не начинать без его слова. Держатся здесь, а
# не в реестре: это не свойство задачи, а решение человека, и оно меняется.
GATED = {"T-001", "T-046", "T-078"}

# Не-ASCII матзнаки вплотную к цифре - то же, что ловит scripts/check_ascii_numbers.py
# Переменная ширина в look-behind питону запрещена, поэтому окно берётся
# явным классом с обеих сторон: знак либо перед цифрой, либо после неё.
BAD_NEAR_DIGIT = re.compile(
    "[−×≈≤≥] ?\d|\d ?[−×≈≤≥]")


def render(doc: dict, stamp: str) -> str:
    tasks = [t for t in (doc.get("tasks") or []) if t.get("status") == "open"]
    out = []
    A = out.append
    A("NEVOD - ОТКРЫТЫЕ ЗАДАЧИ")
    A(f"выгружено {stamp}; всего открыто {len(tasks)}")
    A("источник docs/tasks.yaml - он и есть реестр; этот файл только копия для чтения")
    A("порядок: слой (docs/PLAN.md), внутри слоя приоритет. [!] - оператор просил")
    A("не начинать без его слова")
    A("")
    for layer in (0, 1, 2, 3):
        group = [t for t in tasks if t.get("layer") == layer]
        A("=" * 78)
        A(f"{LAYERS[layer]} - {len(group)} из {len(tasks)}")
        A("=" * 78)
        if not group:
            A("  (пусто)")
            A("")
            continue
        for t in sorted(group, key=lambda x: (x.get("prio", 9), x.get("id", ""))):
            mark = "[!]" if t.get("id") in GATED else "   "
            A(f"  {mark} {t.get('id','?'):<7} p{t.get('prio','?')} "
              f"{str(t.get('area','')):<6} {t.get('title','')}")
        A("")
    A("=" * 78)
    A("ПОЛНЫЙ ТЕКСТ ЛЮБОЙ ЗАДАЧИ - по её номеру в docs/tasks.yaml.")
    A("Читаемый вид всего реестра - docs/BACKLOG.md.")
    return "\n".join(out) + "\n"


def self_test() -> int:
    ok = True

    def check(name, cond, detail=""):
        nonlocal ok
        ok = ok and bool(cond)
        print(f"  {'OK ' if cond else 'СБОЙ'} {name}{'  - ' + detail if detail else ''}")

    doc = {"tasks": [
        {"id": "T-001", "status": "open", "layer": 1, "prio": 1, "area": "lab",
         "title": "gated one"},
        {"id": "T-999", "status": "open", "layer": 0, "prio": 2, "area": "core",
         "title": "layer zero"},
        {"id": "T-998", "status": "done", "layer": 1, "prio": 1, "area": "lab",
         "title": "closed one"},
    ]}
    text = render(doc, "тест")
    check("закрытые задачи не попадают", "closed one" not in text)
    check("открытые попадают", "layer zero" in text and "gated one" in text)
    check("счётчик считает только открытые", "всего открыто 2" in text)
    # СЛОЙ 0 ПЕРВЫМ - это правило порядка, а не вкус: строка слоя 0 обязана
    # стоять выше строки слоя 1, иначе файл читается против PLAN.md.
    check("слой 0 напечатан раньше слоя 1",
          text.index("СЛОЙ 0") < text.index("СЛОЙ 1"))
    check("задача под словом оператора помечена",
          re.search(r"\[!\] T-001", text) is not None)
    check("непомеченная не носит метку",
          re.search(r"\[!\] T-999", text) is None)
    # Пустой слой обязан ПЕЧАТАТЬСЯ, а не исчезать: исчезнувший слой 2
    # читается как "задач нет", хотя это может быть ошибка выборки.
    check("пустой слой печатается как пустой", "(пусто)" in text)
    check("ASCII-математика соблюдена", BAD_NEAR_DIGIT.search(text) is None)

    print("\n" + ("САМОПРОВЕРКА ПРОЙДЕНА" if ok else "САМОПРОВЕРКА ПРОВАЛЕНА"))
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default=None,
                    help="куда писать; по умолчанию рабочий стол пользователя")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()

    import datetime as _dt

    import tasks as REG
    doc = REG.load()
    text = render(doc, _dt.datetime.now().strftime("%d.%m.%Y %H:%M"))
    bad = BAD_NEAR_DIGIT.search(text)
    if bad:
        raise SystemExit(f"ОТКАЗ: не-ASCII матзнак рядом с цифрой: {bad.group(0)!r}")
    out = a.out or os.path.join(os.path.expanduser("~"), "Desktop",
                                "NEVOD_задачи.txt")
    # ДВОИЧНАЯ ЗАПИСЬ И CRLF: файл читают блокнотом Windows, а текстовый режим
    # питона тут уже ломал концы строк в этом проекте (T-100).
    with open(out, "wb") as fh:
        fh.write(text.replace("\n", "\r\n").encode("utf-8-sig"))
    print(f"записано: {out}")
    print(f"открытых задач: {sum(1 for t in doc.get('tasks') or [] if t.get('status') == 'open')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
