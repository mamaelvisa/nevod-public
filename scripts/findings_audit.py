#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Сколько места осталось в документах знания и что можно унести (T-099 продолжение).

ЗАЧЕМ. За ночь на 22.08 docs/FINDINGS.md ТРИЖДЫ упёрся в потолок, и каждый раз
решение «что выселить» принималось в упор к стене, из коммита, который уже
отказал. Так решения не принимают: под давлением выселяется то, что подвернулось,
а не то, что положено по границе из шапки файла.

ЧТО ЭТОТ ПРИБОР ДЕЛАЕТ И ЧЕГО НЕ ДЕЛАЕТ. Он НЕ выселяет ничего сам и не
блокирует коммит. Он отвечает на три вопроса заранее:

  1. сколько осталось запаса - и предупреждает ЗА 10 КБ до порога теста, а не
     когда порог уже пройден;
  2. какие разделы механически похожи на кандидатов: все названные в них задачи
     закрыты И ни одна открытая задача на них не ссылается;
  3. какие записи в очереди «СВЕЖИЕ ВЫВОДЫ» похожи на ИНФРАСТРУКТУРНЫЕ, то есть
     меняют обращение с машиной, а не замысел опыта.

ПРО ПУНКТ 2 СКАЗАНО ОТДЕЛЬНО И ЧЕСТНО, потому что иначе прибором однажды снесут
нужное: доля ложных срабатываний ИЗМЕРЕНА на первом же прогоне 22.08 - из шести
разделов верхушки четыре оказались ложными. «РОЖДЕНИЕ ВИСЯКА», «ФИЛЬТР ВИСЯКА»,
«ЦЕЛЕВАЯ ФУНКЦИЯ ПРИ НАШЕМ ХВОСТЕ» и «ГЛУБИНА КОЛЕНА» помечены как кандидаты
только потому, что их задачи закрыты, - а знание живое и цитируется постоянно.
ЗАКРЫТИЕ ЗАДАЧИ НЕ ОЗНАЧАЕТ, ЧТО ЗНАНИЕ ПЕРЕСТАЛО МЕНЯТЬ РЕШЕНИЯ. Поэтому
здесь ШОРТЛИСТ, а решает человек.

ПРО ПУНКТ 3. Разделение по АДРЕСАТУ, а не по возрасту: FINDINGS читают перед
опытом, и человеку, проектирующему опыт, не нужно знать, что зажим леджера умел
только сужать. Прецедент - DIAGNOSTICS.md, выделенный 18.08 ровно по этой
логике. Замер 22.08: из 32 038 байт очереди 14 002 были инфраструктурными по
РУЧНОЙ разметке, то есть 44% объёма приходило не по адресу. Эвристика ниже
находит из них 10 записей из 12 - она недосчитывает, и это сказано здесь, а не
исправлено подгонкой порога под ту же разметку. Две ненайденные (скорость ядра
и замер на пустой ферме) и по смыслу пограничны: они отвечают на вопрос
«сколько будет идти мой опыт», а это уже вопрос замысла.

    python -X utf8 scripts/findings_audit.py
    python -X utf8 scripts/findings_audit.py --check     # для preflight
    python -X utf8 scripts/findings_audit.py --self-test
"""
from __future__ import annotations

import argparse
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

#: файл -> (потолок КБ, требуемый запас КБ, ранняя тревога КБ). Ранняя тревога
#: и есть весь смысл прибора: тест роняет коммит при запасе меньше требуемого,
#: а говорить об этом надо раньше, пока решение принимается спокойно.
DOCS = {
    "docs/FINDINGS.md": (120, 20, 30),
    "docs/INFRA_LESSONS.md": (60, 10, 15),
}

QUEUE_HEADING = "СВЕЖИЕ ВЫВОДЫ"

#: Признаки инфраструктурной записи. ЭТО ЭВРИСТИКА, и она названа эвристикой в
#: выводе: слова подобраны по тому, о чём инфраструктурные записи говорят -
#: ферма, очередь, леджер, приборы, тесты, диски, кодировки.
INFRA_WORDS = (
    "ферм", "леджер", "тикет", "очеред", "воркер", "слот", "демон",
    "прибор", "тест", "диск", "сайдкар", "кэш", "кодировк", "хук",
    "preflight", "batch_runner", "walk-forward НЕСЁТ", "коммит",
)

TID = re.compile(r"T-\d{3}")


def load_task_status():
    """id -> статус, и склеенный текст всех ОТКРЫТЫХ задач."""
    import yaml                                              # noqa: PLC0415
    with io.open(os.path.join(ROOT, "docs", "tasks.yaml"), encoding="utf-8") as fh:
        doc = yaml.safe_load(fh)
    tasks = doc["tasks"] if isinstance(doc, dict) and "tasks" in doc else doc
    open_ids = {t["id"] for t in tasks if t.get("status") == "open"}
    open_text = "\n".join(
        " ".join(str(t.get(k, "")) for k in ("title", "why", "accept", "detail"))
        for t in tasks if t.get("status") == "open")
    return open_ids, open_text


def sections(text: str):
    """[(заголовок, тело с заголовком, байт)] по разделам верхнего уровня."""
    out = []
    for part in re.split(r"(?m)^## ", text)[1:]:
        title = part.split("\n", 1)[0].strip()
        body = "## " + part
        out.append((title, body, len(body.encode("utf-8"))))
    return out


def queue_entries(text: str):
    """[(первая строка, тело, байт, инфраструктурная ли)] из раздела-очереди."""
    if QUEUE_HEADING not in text:
        return []
    tail = text.split(QUEUE_HEADING, 1)[1].split("\n## ", 1)[0]
    out = []
    for b in re.split(r"(?m)^\* ", tail)[1:]:
        head = b.strip().split("\n")[0].replace("**", "").strip()[:60]
        n = len(("* " + b).encode("utf-8"))
        # ПО ВСЕЙ ЗАПИСИ, а не по первым 400 знакам: обрезка была взята
        # с потолка и теряла записи, где инфраструктурная суть раскрывается
        # ниже заголовка. Порог НЕ подгонялся под ручную разметку - см.
        # расхождение, которое печатается ниже.
        low = b.lower()
        infra = sum(1 for w in INFRA_WORDS if w.lower() in low) >= 2
        out.append((head, b, n, infra))
    return out


def shortlist(text: str, open_ids: set, open_text: str):
    """Разделы, все задачи которых закрыты и на которые никто открытый не ссылается."""
    out = []
    for title, body, nbytes in sections(text):
        if QUEUE_HEADING in title:
            continue
        if "findings-stub" in body:        # T-538: a stub (alone or merged) is already in the archive, it is not an eviction candidate
            continue
        ids = sorted(set(TID.findall(body)))
        live = [i for i in ids if i in open_ids]
        key = title.split(":")[0].split("-")[0].strip()[:28]
        cited = bool(key) and key in open_text
        if not live and not cited:
            out.append((nbytes, title, ids))
    out.sort(reverse=True)
    return out


def audit(check_mode: bool) -> int:
    open_ids, open_text = load_task_status()
    worried = False
    print("=" * 72)
    print("ЗАПАС В ДОКУМЕНТАХ ЗНАНИЯ")
    print("=" * 72)
    main_text = None
    for rel, (cap_kb, want_kb, early_kb) in DOCS.items():
        path = os.path.join(ROOT, rel)
        if not os.path.exists(path):
            print(f"  {rel:26s} нет файла (ещё не заведён)")
            continue
        text = io.open(path, encoding="utf-8").read()
        if rel.endswith("FINDINGS.md"):
            main_text = text
        size = len(text.encode("utf-8"))
        free = cap_kb * 1024 - size
        mark = ""
        if free < want_kb * 1024:
            mark = "  <-- НИЖЕ ПОРОГА ТЕСТА, коммит уже не пройдёт"
            worried = True
        elif free < early_kb * 1024:
            mark = "  <-- РАННЯЯ ТРЕВОГА: решать, что выселить, пока есть время"
            worried = True
        print(f"  {rel:26s} {size:7d} из {cap_kb * 1024:7d}, свободно {free:6d}{mark}")
        if mark:
            # ЛЕКАРСТВО НАЗЫВАЕТСЯ ЗДЕСЬ ЖЕ. Тревога без адреса заставляет
            # решать "что выселить" руками у стены - тем самым способом,
            # ради отмены которого прибор и писался. У двух файлов разгрузчики
            # РАЗНЫЕ: FINDINGS режется по разделам, а INFRA_LESSONS - плоский
            # список пунктов, и своего разгрузчика у него не было до 03.09.
            print("      разгрузить: python -X utf8 scripts/%s"
                  % ("findings_rotate.py --section \"...\" --apply"
                     if rel.endswith("FINDINGS.md")
                     else "infra_rotate.py --archive N --apply"))

    if main_text is None:
        print("\nFINDINGS не найден - дальше считать нечего")
        return 1 if check_mode else 0

    ql = queue_entries(main_text)
    if ql:
        infra = [q for q in ql if q[3]]
        tot = sum(q[2] for q in ql)
        tot_i = sum(q[2] for q in infra)
        print(f"\nОЧЕРЕДЬ «{QUEUE_HEADING}»: {len(ql)} записей, {tot} байт")
        print(f"  похожи на ИНФРАСТРУКТУРНЫЕ: {len(infra)} записей, {tot_i} байт "
              f"({100 * tot_i // tot if tot else 0}% объёма очереди)")
        print("  Это ЭВРИСТИКА по словам, а не разбор смысла - список ниже читать,")
        print("  а не применять. Инфраструктурному выводу место в INFRA_LESSONS:")
        print("  FINDINGS читают ПЕРЕД опытом, и замысел опыта такие записи не меняют.")
        for head, _b, n, _i in sorted(infra, key=lambda x: -x[2])[:12]:
            print(f"    {n:6d}  {head}")

    sl = shortlist(main_text, open_ids, open_text)
    if sl:
        print(f"\nШОРТЛИСТ РАЗДЕЛОВ: {len(sl)} шт, {sum(n for n, _, _ in sl)} байт")
        print("  Критерий механический: все названные задачи закрыты И ни одна")
        print("  открытая на раздел не ссылается.")
        print("  ДОЛЯ ЛОЖНЫХ ИЗМЕРЕНА: 22.08 из шести разделов верхушки ЧЕТЫРЕ")
        print("  оказались ложными - закрытие задачи не значит, что знание умерло.")
        print("  Поэтому это шортлист для человека, а не список на снос.")
        for n, title, ids in sl[:10]:
            print(f"    {n:6d}  {title[:52]}  ({','.join(ids) if ids else 'без задач'})")

    print("\n" + "-" * 72)
    if worried:
        print("ЕСТЬ О ЧЁМ ПОДУМАТЬ: см. пометки выше.")
    else:
        print("ЗАПАСА ХВАТАЕТ, выселять пока нечего.")
    return 1 if (check_mode and worried) else 0


def self_test() -> int:
    """Проверяется разбор и КРИТЕРИЙ, а не содержимое настоящих документов."""
    text = ("# ш\n\n## СВЕЖИЕ ВЫВОДЫ, ОДНОЙ СТРОКОЙ\n\n"
            "* **ферма и леджер**: воркеры, слоты, тикет (T-124).\n"
            "* **сетка**: висяк и колено, деньги (T-101).\n\n"
            "## СТАРЫЙ РАЗДЕЛ ПРО ЗАКРЫТОЕ\n\nтекст про T-999.\n\n"
            "## ЖИВОЙ РАЗДЕЛ\n\nтекст про T-101.\n")
    q = queue_entries(text)
    assert len(q) == 2, q
    assert q[0][3] is True, "инфраструктурная запись не опознана"
    assert q[1][3] is False, "лабораторная запись помечена инфраструктурной"
    sl = shortlist(text, open_ids={"T-101"}, open_text="про ЖИВОЙ РАЗДЕЛ и T-101")
    titles = [t for _n, t, _i in sl]
    assert "СТАРЫЙ РАЗДЕЛ ПРО ЗАКРЫТОЕ" in titles, titles
    assert "ЖИВОЙ РАЗДЕЛ" not in titles, "раздел живой задачи попал в шортлист"
    # ОЧЕРЕДЬ НИКОГДА НЕ КАНДИДАТ: она по построению состоит из свежего.
    assert not any(QUEUE_HEADING in t for t in titles)
    assert len(sections(text)) == 3
    print("самопроверка findings_audit: OK")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true",
                    help="код 1, если запас ниже ранней тревоги (для preflight)")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    return audit(a.check)


if __name__ == "__main__":
    sys.exit(main())
