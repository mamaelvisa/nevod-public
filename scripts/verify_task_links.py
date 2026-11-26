# -*- coding: utf-8 -*-
"""Ссылка закрытой задачи на её разбор обязана разрешаться.

ЗАЧЕМ. `tasks_compact.py --archive-done` уносит разбор закрытой задачи в
журнал и оставляет в реестре `archived_to: <файл>#<id>`. Пока это соответствие
держится на дисциплине, оно развалится молча: журнал разрезают на части, файлы
переименовывают, заголовок правят - и однажды закрытая задача указывает в
никуда, а узнают об этом через месяц, когда понадобится.

Это ровно T-053, только на ссылках реестра, а не FINDINGS: там пять ссылок
умерли незаметно, и выводы уцелели лишь потому, что ЧИСЛА были выписаны рядом.
Здесь выписывать нечего - разбор и есть содержимое, - поэтому проверяется сама
связь.

Что утверждается по каждой закрытой заархивированной задаче:
  1. файл, на который указывает `archived_to`, существует;
  2. в нём есть заголовок `### <id>` - то есть якорь ведёт в конкретное место,
     а не «куда-то в 101 КБ»;
  2б. и в нём есть ЯВНЫЙ якорь `<a id="<id>">`. Пункт 2 сам по себе четыре
     недели держался зелёным при 220 битых ссылках: слаг заголовка у GitHub
     включает весь его текст, а реестр обещает адрес `#t-016`. Заголовок был,
     адреса не было, проверка молчала (T-305, 15.09.2026);
  3. обратное: у задачи со статусом done либо `archived_to`, либо `accept`,
     но не пусто (это же требует tasks.py --check - здесь для полноты отчёта).

    python -X utf8 scripts/verify_task_links.py
    python -X utf8 scripts/verify_task_links.py --quiet   # только код возврата
"""
from __future__ import annotations

import argparse
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import yaml  # noqa: E402

from tasks import ARCHIVED_FIELD  # noqa: E402

TASKS = os.path.join(ROOT, "docs", "tasks.yaml")


def problems() -> list[str]:
    with io.open(TASKS, encoding="utf-8") as fh:
        doc = yaml.safe_load(fh)
    bad: list[str] = []
    cache: dict[str, str | None] = {}

    for t in doc.get("tasks") or []:
        tid = t.get("id") or "<без id>"
        ref = t.get(ARCHIVED_FIELD)
        if not ref:
            if t.get("status") == "done" and not (t.get("accept") or "").strip():
                bad.append(f"{tid}: закрыта, но нет ни accept, ни {ARCHIVED_FIELD}")
            continue

        path, _, anchor = str(ref).partition("#")
        full = os.path.join(ROOT, path.replace("/", os.sep))
        if path not in cache:
            cache[path] = (io.open(full, encoding="utf-8").read()
                           if os.path.exists(full) else None)
        text = cache[path]
        if text is None:
            bad.append(f"{tid}: {ARCHIVED_FIELD} указывает на несуществующий файл {path}")
            continue
        if not anchor:
            bad.append(f"{tid}: {ARCHIVED_FIELD} без якоря - "
                       f"«{path}, дальше грепай» это не ссылка")
            continue
        if anchor != tid:
            bad.append(f"{tid}: якорь #{anchor} не совпадает с id задачи")
            continue
        # Заголовок вида "### T-016 — ..." (или без тире, если разбор писали руками)
        if not re.search(rf"^#{{1,6}}\s+{re.escape(tid)}\b", text, re.M):
            bad.append(f"{tid}: в {path} нет заголовка «### {tid}» - "
                       f"разбор переименован, перенесён или не дописан")
            continue
        # И ЯКОРЬ ТОЖЕ, А НЕ ТОЛЬКО ЗАГОЛОВОК (T-305, 15.09.2026). Эта проверка
        # четыре недели была зелёной при 220 битых ссылках в docs/BACKLOG.md: она
        # стерегла НАЛИЧИЕ заголовка, а ссылка, которую рендерит tasks.py, обещает
        # адрес `#t-016`, и слаг заголовка у GitHub на него не похож - он включает
        # весь текст заголовка. Заголовок был на месте, ссылка вела в никуда, и
        # проверка честно докладывала «связь держится». Держится связь, а не адрес.
        if not re.search(rf'<a\s+(?:id|name)\s*=\s*["\']{re.escape(tid.lower())}["\']',
                         text, re.I):
            bad.append(f"{tid}: в {path} нет явного якоря <a id=\"{tid.lower()}\"> - "
                       f"заголовок есть, а адреса #{tid.lower()} у него нет; ставит "
                       f"его tasks_compact.py, старое чинит "
                       f"doc_links_check.py --backfill-anchors --apply")
    return bad


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)

    bad = problems()
    if bad:
        print(f"ссылки реестра: {len(bad)} неразрешённых", file=sys.stderr)
        for b in bad:
            print(f"  {b}", file=sys.stderr)
        print("\nЗакрытая задача, чей разбор не находится, - это потерянный "
              "разбор. Починить ссылку или дописать заголовок в журнал.",
              file=sys.stderr)
        return 1
    if not a.quiet:
        with io.open(TASKS, encoding="utf-8") as fh:
            doc = yaml.safe_load(fh)
        n = sum(1 for t in (doc.get("tasks") or []) if t.get(ARCHIVED_FIELD))
        print(f"ссылки реестра: {n} заархивированных задач, все разрешаются")
    return 0


if __name__ == "__main__":
    sys.exit(main())
