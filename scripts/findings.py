#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""FINDINGS по объекту: шапка у вывода, «что известно про X» одной командой.

ЗАЧЕМ (T-323, аудит организации 16.09.2026). docs/FINDINGS.md сложен по ВРЕМЕНИ -
разделы «смена 12.09, часть десятая», - а сессия спрашивает его по ОБЪЕКТУ, и объект
это ВЕЛИЧИНА: пол, тейк, ворота спреда. Вывод, написанный про ту же величину другими
словами, grep не находит; цена уже заплачена дважды за одни сутки (T-319 16.09: половина
прибора построена заново, хотя t269 намерил то же 10.09). Поправки лежат отдельными
пунктами рядом с поправленным, и grep находит сначала неверный вывод.

ФОРМА ШАПКИ (v1, согласована с дежурной сессией 16.09): вторая строка пункта, сразу
после строки, где закрывается жирный заголовок **...**, с отступом два пробела -
HTML-комментарий в ОДНУ строку. Markdown его не показывает, дайджест и ротация не
замечают, grep находит:

    * **ЗАГОЛОВОК ВЫВОДА** (16.09, T-319, ...)
      <!-- f: id=T-319.1; q=пол/floor, время возврата/recovery; lever=фильтр допуска;
           sym=AUDNZD; book=robo,cent; win=2022-06..2026-07; metric=net_profit_liquidation;
           verdict=mechanism; supersedes=; task=T-319; date=2026-09-16;
           ev=docs/reports/T319_floor_quality_robo.txt -->
      текст вывода ...

(здесь перенесено ради ширины docstring; в файле - одной строкой). Ключи по порядку:
id (задача.порядковый или дата.порядковый), q (ВЕЛИЧИНЫ через запятую, синоним через
«/», главный ключ поиска), lever, sym, book, win, metric, verdict (works | fails |
mechanism | correction | instrument | infra), supersedes (id поправляемого вывода при
verdict=correction; можно несколько через запятую и якорь раздела архива f-xxxxxxxx, если у старой строки нет шапки), task, date (ГГГГ-ММ-ДД), ev (реальные пути улик). Пустое значение
допустимо у всех, кроме q, verdict и хотя бы одного из task/date.

ХРАПОВИК, А НЕ СТЕНА. Записи без шапки - не ошибка (их 11 на день заведения, миграцию
делает отдельный заход с предупреждением дежурной сессии); ошибка - шапка, написанная
неверно: неизвестный ключ, пустой q, verdict вне списка, повтор id, supersedes на
несуществующий id, ev на несуществующий файл, task без такого номера в реестре.
Ставится в preflight МЯГКО (предупреждение) - проверка формы не должна учить обходить
ворота, пока форма молода.

    python -X utf8 scripts/findings.py --check              # шапки свежих выводов
    python -X utf8 scripts/findings.py --about "пол"        # что известно про величину
    python -X utf8 scripts/findings.py --about "ворота спреда" --full   # с текстом
    python -X utf8 scripts/findings.py --list               # все шапки таблицей
    python -X utf8 scripts/findings.py --self-test
"""
from __future__ import annotations

import argparse
import io
import os
import re
import sys
import textwrap

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FINDINGS = os.path.join(ROOT, "docs", "FINDINGS.md")
TASKS = os.path.join(ROOT, "docs", "tasks.yaml")
FRESH_HEADING_KEY = "СВЕЖИЕ ВЫВОДЫ"

KEYS = ("id", "q", "lever", "sym", "book", "win", "metric", "verdict", "supersedes",
        "task", "date", "ev")
VERDICTS = ("works", "fails", "mechanism", "correction", "instrument", "infra")
_RE_HEADER = re.compile(r"^\s*<!--\s*f:\s*(.*?)\s*-->\s*$")
_RE_ID = re.compile(r"^(T-\d{3,}|\d{4}-\d{2}-\d{2})\.\d+$")
_RE_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_RE_TASK = re.compile(r"^T-\d{3,}$")


class Entry:
    def __init__(self, line_no: int, lines: list[str]) -> None:
        self.line_no = line_no            # 1-based line of the «* » marker
        self.lines = lines
        self.heading = _heading(lines)
        self.header: dict[str, str] | None = None
        self.header_line = 0
        for k, ln in enumerate(lines[1:], start=1):
            m = _RE_HEADER.match(ln)
            if m:
                self.header = _parse_pairs(m.group(1))
                self.header_line = line_no + k
                break

    @property
    def body(self) -> str:
        return "\n".join(self.lines)

    def quantities(self) -> list[str]:
        if not self.header:
            return []
        out = []
        for item in (self.header.get("q") or "").split(","):
            for syn in item.split("/"):
                syn = syn.strip().lower()
                if syn:
                    out.append(syn)
        return out


def _heading(lines: list[str]) -> str:
    """Жирный заголовок целиком, даже перенесённый на 2-3 строки (как в дайджесте)."""
    body = lines[0][2:].lstrip() if lines else ""
    if body.startswith("**"):
        acc = body[2:]
        j = 0
        while "**" not in acc and j + 1 < len(lines):
            j += 1
            acc += " " + lines[j].strip()
        head = acc.split("**", 1)[0]
    else:
        head = body
    return " ".join(head.split()).strip().rstrip("*").strip()


def _parse_pairs(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in text.split(";"):
        part = part.strip()
        if not part:
            continue
        if "=" not in part:
            out.setdefault("_bad", "")
            out["_bad"] = (out["_bad"] + " | " + part).strip(" |")
            continue
        k, v = part.split("=", 1)
        out[k.strip()] = v.strip()
    return out


def fresh_text(text: str) -> tuple[str, int]:
    """Текст раздела свежих выводов и номер его первой строки (1-based)."""
    lines = text.splitlines()
    start = None
    for i, ln in enumerate(lines):
        if ln.startswith("## ") and FRESH_HEADING_KEY in ln:
            start = i
            break
    if start is None:
        return "", 0
    end = len(lines)
    for j in range(start + 1, len(lines)):
        if lines[j].startswith("## "):
            end = j
            break
    return "\n".join(lines[start + 1:end]), start + 2


#: АРХИВ - ЭТО НЕ СВАЛКА, А ВТОРАЯ ПОЛОВИНА ПАМЯТИ. Найдено 23.09.2026
#: поправкой оператора: "ADX и свечной фильтр мы протестировали и они
#: показали свою несостоятельность, а то, что это уплыло в архив и теперь
#: никто этого не помнит - плохо". Прибор отвечал "0 записей" на «свечной
#: фильтр», хотя вердикт лежал в docs/findings_archive/2026-08.md. Знание
#: было не потеряно, а недостижимо инструментом, сделанным ровно для него.
ARCHIVE_DIR = os.path.join(ROOT, "docs", "findings_archive")


def archive_sources() -> list[tuple[str, str]]:
    """[(имя файла, текст)] всех архивов выводов, новые сначала."""
    import glob
    out = []
    for p in sorted(glob.glob(os.path.join(ARCHIVE_DIR, "*.md")), reverse=True):
        try:
            out.append((os.path.basename(p), io.open(p, encoding="utf-8").read()))
        except OSError:
            continue
    return out


def entries_anywhere(text: str) -> list[Entry]:
    """Записи из ВСЕГО текста, а не только из раздела свежих.

    Архив сложен по консолидированным разделам, и раздела "СВЕЖИЕ ВЫВОДЫ" в
    нём нет по построению - поэтому fresh_text вернул бы пусто, а вместе с
    ним и весь архив.
    """
    out: list[Entry] = []
    cur: list[str] = []
    cur_no = 0
    for k, ln in enumerate(text.splitlines()):
        if ln.startswith("* "):
            if cur:
                out.append(Entry(cur_no, cur))
            cur, cur_no = [ln], k + 1
        elif cur:
            cur.append(ln)
    if cur:
        out.append(Entry(cur_no, cur))
    return out


def archived_ids(sources: list[tuple[str, str]] | None = None) -> set[str]:
    """Ids of the sealed archive. A fresh correction may name one of them as `supersedes=`: the archive is only READ
    (its parts are sealed by sha1), and the originals a correction repairs are archived far more often than fresh
    (29.09: eight correction bullets carried an empty supersedes because the check accepted fresh ids only)."""
    out: set[str] = set()
    for _name, atext in (archive_sources() if sources is None else sources):
        for e in entries_anywhere(atext):
            i = ((e.header or {}).get("id") or "").strip()
            if i:
                out.add(i)
        # a bullet written before the machine headers has no id of its own: its archive SECTION anchor (f-xxxxxxxx) is the
        # only address a correction can name (30.09: the red team found four wrong numbers in headerless bullets)
        out.update(re.findall(r"<!-- findings-archive id=(f-[0-9a-f]{8}) ", atext))
    return out


def entries(text: str) -> list[Entry]:
    sec, base = fresh_text(text)
    if not sec:
        return []
    out: list[Entry] = []
    cur: list[str] = []
    cur_no = 0
    for k, ln in enumerate(sec.splitlines()):
        if ln.startswith("* "):
            if cur:
                out.append(Entry(cur_no, cur))
            cur, cur_no = [ln], base + k
        elif cur:
            cur.append(ln)
    if cur:
        out.append(Entry(cur_no, cur))
    return out


def _task_ids() -> set[str]:
    try:
        raw = io.open(TASKS, encoding="utf-8").read()
    except OSError:
        return set()
    return set(re.findall(r"^  - id: (T-\d+)", raw, re.M))


def check(text: str, root: str = ROOT, task_ids: set[str] | None = None,
          archived: set[str] | None = None) -> tuple[list[str], int, int]:
    """(ошибки, со шапкой, всего). Записи без шапки - не ошибка (храповик)."""
    ents = entries(text)
    ids: dict[str, int] = {}
    errors: list[str] = []
    headed = 0
    for e in ents:
        if e.header is None:
            continue
        headed += 1
        h = e.header
        where = f"строка {e.header_line}"
        if "_bad" in h:
            errors.append(f"{where}: не «ключ=значение»: {h['_bad'][:80]}")
        unknown = [k for k in h if k not in KEYS and k != "_bad"]
        if unknown:
            errors.append(f"{where}: неизвестные ключи {unknown}; допустимы {list(KEYS)}")
        if not (h.get("q") or "").strip():
            errors.append(f"{where}: пустой q - величины это главный ключ поиска")
        v = (h.get("verdict") or "").strip()
        if v not in VERDICTS:
            errors.append(f"{where}: verdict={v!r} вне списка {list(VERDICTS)}")
        i = (h.get("id") or "").strip()
        if not _RE_ID.match(i):
            errors.append(f"{where}: id={i!r} не вида T-319.1 или 2026-09-16.1")
        elif i in ids:
            errors.append(f"{where}: id {i} уже занят строкой {ids[i]}")
        else:
            ids[i] = e.header_line
        if not (h.get("task") or "").strip() and not (h.get("date") or "").strip():
            errors.append(f"{where}: ни task, ни date")
        d = (h.get("date") or "").strip()
        if d and not _RE_DATE.match(d):
            errors.append(f"{where}: date={d!r} не ГГГГ-ММ-ДД")
        for t in [x.strip() for x in (h.get("task") or "").split(",") if x.strip()]:
            if not _RE_TASK.match(t):
                errors.append(f"{where}: task={t!r} не вида T-319")
            elif task_ids is not None and task_ids and t not in task_ids:
                errors.append(f"{where}: задачи {t} нет в реестре")
        if v == "correction" and not (h.get("supersedes") or "").strip():
            errors.append(f"{where}: verdict=correction без supersedes")
        for p in [x.strip() for x in (h.get("ev") or "").split(",") if x.strip()]:
            if not os.path.exists(os.path.join(root, p)):
                errors.append(f"{where}: ev={p} - файла нет (сверщик остановил бы коммит)")
        # SOFT (the operator's lab-journal rule, 28.11): a finding whose setup cannot be
        # reconstructed from the ev reports (no ПРОИСХОЖДЕНИЕ line) leaves the experiment-log
        # section empty - warn, do not fail.
        evs = [x.strip() for x in (h.get("ev") or "").split(",") if x.strip()]
        origin = False
        for p in evs:
            path = os.path.join(root, p)
            if not os.path.exists(path):
                continue
            try:
                head = io.open(path, encoding="utf-8", errors="replace").read(4000)
            except OSError:
                continue
            if "ПРОИСХОЖДЕНИЕ" in head:
                origin = True
                break
        if evs and not origin:
            print(f"  мягкое: {where}: постановка не восстановима (ни один ev без строки "
                  "ПРОИСХОЖДЕНИЕ - раздел журнала экспериментов выйдет пустым)")
    # supersedes must point at a known id: a fresh one or one of the sealed archive (read-only lookup, T-497 day)
    known_archive: set[str] | None = archived
    for e in ents:
        if e.header and (e.header.get("supersedes") or "").strip():
            for s in [x.strip() for x in e.header["supersedes"].split(",") if x.strip()]:
                if s in ids:
                    continue
                if known_archive is None:
                    known_archive = archived_ids()
                if s not in known_archive:
                    errors.append(f"строка {e.header_line}: supersedes={s} - такого id нет ни в свежих, ни в архиве")
    return errors, headed, len(ents)


def _score(e: "Entry", t: str) -> float:
    """Насколько запись отвечает на запрос. Шапка весит больше заголовка,
    заголовок больше тела - иначе одно упоминание в прозе перебивает
    вердикт."""
    score = 0.0
    if e.header:
        if any(t == q or t in q or q in t for q in e.quantities()):
            score = 3
        elif t in (e.header.get("lever") or "").lower():
            score = 2
        elif t in (e.header.get("sym") or "").lower():
            score = 2
    if not score and t in e.heading.lower():
        score = 1
    if not score and t in e.body.lower():
        score = 0.5
    return score


def about(text: str, term: str, full: bool = False,
          with_archive: bool = True) -> list[str]:
    """Выводы про величину/рычаг/символ: сперва по шапкам, потом по заголовкам.

    ИЩЕТ И В АРХИВЕ (T-428, 23.09.2026). Запись оттуда помечена именем файла,
    чтобы читатель видел возраст вывода, а не думал, что это свежее.
    """
    t = term.strip().lower()
    hits: list[tuple[float, Entry, str]] = []
    for e in entries(text):
        sc = _score(e, t)
        if sc:
            hits.append((sc, e, ""))
    if with_archive:
        for name, atext in archive_sources():
            for e in entries_anywhere(atext):
                sc = _score(e, t)
                if sc:
                    hits.append((sc, e, name))
    hits.sort(key=lambda p: (-p[0], p[2], p[1].line_no))
    fresh_n = sum(1 for h in hits if not h[2])
    out = ["«%s»: %d записей (свежих %d, из архива %d)"
           % (term, len(hits), fresh_n, len(hits) - fresh_n)]
    for score, e, src in hits:
        h = e.header or {}
        tag = ("[%s] %s %s" % (h.get("id", "без шапки"), h.get("verdict", ""),
                               h.get("date", ""))).strip()
        if src:
            tag = "АРХИВ %s " % src + tag
        lead = "  %s: " % tag
        for k, ln in enumerate(textwrap.wrap(e.heading, width=92) or [""]):
            out.append((lead if k == 0 else " " * len(lead)) + ln)
        if h.get("q"):
            out.append(" " * len(lead) + "q=" + h["q"])
        if full:
            out.append(textwrap.indent(e.body, "      "))
    return out


def _about_old(text: str, term: str, full: bool = False) -> list[str]:
    t = term.strip().lower()
    hits: list[tuple[int, Entry]] = []
    for e in entries(text):
        score = 0
        if e.header:
            if any(t == q or t in q or q in t for q in e.quantities()):
                score = 3
            elif t in (e.header.get("lever") or "").lower():
                score = 2
            elif t in (e.header.get("sym") or "").lower():
                score = 2
        if not score and t in e.heading.lower():
            score = 1
        if not score and t in e.body.lower():
            score = 0.5
        if score:
            hits.append((score, e))
    hits.sort(key=lambda p: (-p[0], p[1].line_no))
    out = [f"«{term}»: {len(hits)} записей в свежих выводах"]
    for score, e in hits:
        h = e.header or {}
        tag = f"[{h.get('id', 'без шапки')}] {h.get('verdict', '')} {h.get('date', '')}".strip()
        lead = f"  {tag}: "
        for k, ln in enumerate(textwrap.wrap(e.heading, width=92) or [""]):
            out.append((lead if k == 0 else " " * len(lead)) + ln)
        if h.get("q"):
            out.append(" " * len(lead) + "q=" + h["q"])
        if full:
            out.append(textwrap.indent(e.body, "      "))
    return out


def listing(text: str) -> list[str]:
    out = ["%-16s %-11s %-10s %s" % ("id", "verdict", "date", "величины / заголовок")]
    for e in entries(text):
        h = e.header
        if h:
            out.append("%-16s %-11s %-10s %s" % (h.get("id", ""), h.get("verdict", ""),
                                                 h.get("date", ""), (h.get("q") or "")[:60]))
        else:
            out.append("%-16s %-11s %-10s %s" % ("(без шапки)", "", "", e.heading[:60]))
    return out


def self_test() -> int:
    import tempfile
    sample = """# FINDINGS

## СВЕЖИЕ ВЫВОДЫ, ОДНОЙ СТРОКОЙ (новые сверху)

* **ПОЛ ВОЗВРАЩАЕТСЯ ЗА ЧАСЫ, А НЕ ЗА
  ГОДЫ** (16.09, T-319)
  <!-- f: id=T-319.1; q=пол/floor, время возврата/recovery; lever=фильтр допуска; sym=AUDNZD; book=robo,cent; win=; metric=net_profit_liquidation; verdict=mechanism; supersedes=; task=T-319; date=2016-09-16; ev= -->
  текст первого вывода про пол.
* **ПОПРАВКА К ВЫВОДУ НИЖЕ** (16.09)
  <!-- f: id=2026-09-16.1; q=ворота спреда/spread gate; verdict=correction; supersedes=T-303.9; date=2026-09-16; colour=red -->
  текст поправки.
* **СТАРАЯ ЗАПИСЬ БЕЗ ШАПКИ ПРО ТЕЙК** (15.09, T-316)
  текст без шапки, где упоминается тейк.

## СЛЕДУЮЩИЙ РАЗДЕЛ
* не свежий
"""
    with tempfile.TemporaryDirectory() as tmp:
        errs, headed, total = check(sample, root=tmp, task_ids={"T-319"}, archived=set())
        assert (headed, total) == (2, 3), (headed, total)
        joined = "\n".join(errs)
        assert "неизвестные ключи ['colour']" in joined, joined
        assert "supersedes=T-303.9" in joined, joined
        assert "пустой q" not in joined, joined
        assert not any("T-319.1" in x and "уже занят" in x for x in errs)
        good = sample.replace("colour=red", "task=T-319").replace("supersedes=T-303.9", "supersedes=T-319.1")
        errs2, _, _ = check(good, root=tmp, task_ids={"T-319"}, archived=set())
        assert not errs2, errs2
        # a correction of an ARCHIVED original is lawful, an id found nowhere still is not
        arch_ok = sample.replace("colour=red", "task=T-319")
        errs3, _, _ = check(arch_ok, root=tmp, task_ids={"T-319"}, archived={"T-303.9"})
        assert not errs3, errs3
        errs4, _, _ = check(arch_ok, root=tmp, task_ids={"T-319"}, archived={"T-303.1"})
        assert any("supersedes=T-303.9" in x and "ни в свежих, ни в архиве" in x for x in errs4), errs4
        parsed = archived_ids([("2026-09.md", chr(10).join(["* **Х**", "  <!-- f: id=T-303.9; q=а; verdict=fails; task=T-319 -->", "  текст", "* без шапки"]))])
        assert parsed == {"T-303.9"}, parsed
        sec = archived_ids([("2026-09.md", chr(10).join(["<!-- findings-archive id=f-1b6ea4ce sha1=abc bytes=1 -->", "* **Х**", "  текст"]))])
        assert sec == {"f-1b6ea4ce"}, sec
        many = sample.replace("colour=red", "task=T-319").replace("supersedes=T-303.9", "supersedes=f-1b6ea4ce, T-303.9")
        errs5, _, _ = check(many, root=tmp, task_ids={"T-319"}, archived={"f-1b6ea4ce", "T-303.9"})
        assert not errs5, errs5
        errs6, _, _ = check(many, root=tmp, task_ids={"T-319"}, archived={"T-303.9"})
        assert any("supersedes=f-1b6ea4ce" in x for x in errs6), errs6
        # ПОИСК БЕЗ АРХИВА - чистая проверка разбора: архив настоящий и
        # растёт, привязывать к его содержимому утверждение нельзя.
        a = about(good, "floor", with_archive=False)
        assert "свежих 1" in a[0] and "T-319.1" in a[1], a
        a2 = about(good, "тейк", with_archive=False)
        assert "свежих 1" in a2[0] and "без шапки" in a2[1], a2
        a3 = about(good, "ворота", with_archive=False)
        assert "2026-09-16.1" in a3[1], a3
        # А ВОТ ЧТО АРХИВ ВООБЩЕ ЧИТАЕТСЯ - утверждение про механизм, а не
        # про содержимое: T-428, 23.09. До починки прибор отвечал "0
        # записей" на «свечной фильтр», хотя вердикт лежал в архиве за
        # август, и это ровно тот класс, из-за которого проект чуть не
        # начал заново крутить дискредитированное.
        ents = []
        for _name, atext in archive_sources():
            ents.extend(entries_anywhere(atext))
        assert len(ents) > 50, len(ents)
        both = about(good, "floor", with_archive=True)
        assert "из архива" in both[0], both[0]
        assert len(both) > len(a), (len(both), len(a))
        assert len(listing(good)) == 4
    print("self-test: OK (разбор пунктов, многострочный заголовок, ошибки шапки, "
          "поиск по величине, синониму и заголовку)")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true", help="проверить шапки свежих выводов")
    g.add_argument("--about", metavar="ТЕРМИН", help="что известно про величину/рычаг/символ")
    g.add_argument("--list", action="store_true", help="все свежие выводы таблицей")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("--full", action="store_true", help="с --about печатать и текст")
    ap.add_argument("--file", default=FINDINGS)
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    try:
        text = io.open(a.file, encoding="utf-8").read()
    except OSError as exc:
        print(f"не читается {a.file}: {exc}")
        return 1
    if a.check:
        errs, headed, total = check(text, task_ids=_task_ids())
        print(f"шапки свежих выводов: {headed} из {total} со шапкой, ошибок {len(errs)}")
        for e in errs:
            print("  " + e)
        if total and headed < total:
            print(f"  без шапки {total - headed}: не ошибка до миграции (T-323); новые выводы"
                  " пишутся в шапке v1, см. docstring")
        return 1 if errs else 0
    if a.list:
        print("\n".join(listing(text)))
        return 0
    print("\n".join(about(text, a.about, full=a.full)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
