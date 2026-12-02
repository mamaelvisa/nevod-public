#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Журнал экспериментов оператора: один раздел на эксперимент, только чтение реестров.

ЗАЧЕМ (слово оператора 28.11.2026). docs/FINDINGS.md несёт ОТВЕТЫ, но не
ПОСТАНОВКИ: видно, чем кончился опыт, и не видно, как он был поставлен - руки,
окна, маршрут, прогноз со ставкой, вердикт с числами, читатель. Рендер
восстанавливает постановку из реестров и собирает журнал одним проходом, БЕЗ
прогонов движка.

ИСТОЧНИКИ (всё это - реестры, а не расчёты):
  * docs/FINDINGS.md - свежая очередь: строка с id T-XXX.n + строка в скобках
    (дата, задача, скрипт, читатель) + машинная шапка <!-- f: ... --> + строки
    «Чтение:»/«ДОЛГ:»;
  * docs/findings_archive/*.md - архивные записи в тех же форматах;
  * строки «ПРОИСХОЖДЕНИЕ» ev-отчётов (пути из ev= шапки);
  * docs/tasks.yaml - заметки note_* и прогнозы predict_* в блоке задачи
    (сопоставление по id задачи, близкой дате, упоминаниям файлов ev и имени
    заметки в строке ПРОИСХОЖДЕНИЕ).

ВЫХОД: docs/reports/OPERATOR_EXPERIMENT_LOG.md - рендер, не рукопись: руками не
правится, пересобирается одной командой.

    python -X utf8 scripts/experiment_log.py            # рендер в docs/reports/OPERATOR_EXPERIMENT_LOG.md
    python -X utf8 scripts/experiment_log.py --head 3   # рендер + первые 3 раздела на экран
    python -X utf8 scripts/experiment_log.py --self-test
"""
from __future__ import annotations

import argparse
import glob
import io
import os
import re
import sys
import tempfile
import textwrap
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FINDINGS = os.path.join(ROOT, "docs", "FINDINGS.md")
ARCHIVE_DIR = os.path.join(ROOT, "docs", "findings_archive")
TASKS = os.path.join(ROOT, "docs", "tasks.yaml")
OUT = os.path.join(ROOT, "docs", "reports", "OPERATOR_EXPERIMENT_LOG.md")
FRESH_HEADING_KEY = "СВЕЖИЕ ВЫВОДЫ"

#: machine header of a finding: one line, keys separated by "; " (findings.py v1)
_RE_HEADER = re.compile(r"^\s*<!--\s*f:\s*(.*?)\s*-->\s*$")
_RE_ID = re.compile(r"^(T-\d{3,}|\d{4}-\d{2}-\d{2})\.\d+$")
_RE_TITLE_ID = re.compile(r"\bT-\d{3,}(?:\.\d+)?\b")
_RE_PAREN_DATE = re.compile(r"\((\d{2})\.(\d{2})[,:\s]")
_RE_FIELD = re.compile(r"^    ([A-Za-z_][A-Za-z0-9_]*):(?: >(.*)| (.*))?$")
_RE_FIELD_DATE = re.compile(r"^(\d{2})\.(\d{2})(?:\s+(\d{2}):(\d{2}))?")
_RE_FIELD_TIME_DATE = re.compile(r"^(\d{2}):(\d{2})\s+(\d{2})\.(\d{2})")
_RE_NAME_DATE = re.compile(r"(\d{2})(\d{2})")
_RE_REPORT_PATH = re.compile(r"(?:docs/reports|docs/cloud)/[\w./-]+\.(?:txt|md|json)")
_RE_READER_PATH = re.compile(r"[\w./-]*reader_recount\.(?:txt|md)")
_RE_FRACTION = re.compile(r"([A-Za-zА-ЯЁ]{0,4}\d*)\s+(\d+/\d+)")
_RE_NUMRUN = re.compile(r"(?<![A-Za-zА-ЯЁ.])(-?\d[\d.,]*(?:e-?\d+)?%?"
                        r"(?:\s*->\s*-?\d[\d.,]*(?:e-?\d+)?%?)?)")
_RE_PRED_MARK = re.compile(r"\b(?:PREDICTION|ПРОГНОЗ)\s*[:(]")
_RE_DEC_MARK = re.compile(r"\b(?:DECISION|РЕШЕНИЕ)\s*[:(]")

#: human verdict words read out of the bold heading, shown next to the machine
#: verdict (verdict= из шапки + слова).
VERDICT_WORDS = (
    "ПОЛОЖИТЕЛЬН", "ОТРИЦАТЕЛЬН", "ОПРОВЕРГНУТ", "ПОДТВЕРЖД", "НЕ ПОДТВЕРДИЛ",
    "ДЕРЖИТСЯ", "НЕ ПЕРЕНОСИТСЯ", "ВХОДИТ В КАДР", "НЕ ВХОДИТ",
    "НЕ ДЕЛАЕТ НИЧЕГО", "ОСТАЁТСЯ ЭТАЛОНОМ", "ПРОИГРЫВАЕТ", "ВЫИГРЫВАЕТ",
    "НЕ ПОКРЫВАЕТ", "ПОКРЫВАЕТ", "БЕЗ ИЗМЕНЕНИЙ", "НЕ РАБОТАЕТ", "РАБОТАЕТ",
    "НЕ ОБЪЯСНЕНЫ",
)

#: how much of a long source line survives into the journal (readability cap)
CAP_PAREN = 380
CAP_PROV = 400
CAP_DESIGN = 680
CAP_PREDICT = 430


def _heading(lines: list[str]) -> str:
    """The bold heading whole, even wrapped over 2-3 lines (as in the digest)."""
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
        if not part or "=" not in part:
            continue
        k, v = part.split("=", 1)
        out[k.strip()] = v.strip()
    return out


def _short_date(iso: str) -> str:
    """2026-11-27 -> 27.11; anything else stays as is."""
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", iso or "")
    if not m:
        return iso or "??"
    return "%s.%s" % (m.group(3), m.group(2))


def _truncate(text: str, cap: int) -> str:
    text = " ".join(text.split())
    if len(text) <= cap:
        return text
    return text[: cap - 3].rstrip() + "..."


def _fit_year(d: date | None, anchor: date | None) -> date | None:
    """A note carries only day.month; pick the year that sits closest to the finding."""
    if d is None or anchor is None:
        return d
    best = None
    for y in (anchor.year - 1, anchor.year, anchor.year + 1):
        cand = d.replace(year=y)
        if best is None or abs((cand - anchor).days) < abs((best - anchor).days):
            best = cand
    return best


def fresh_text(text: str) -> tuple[str, int]:
    """The FRESH queue section and the 1-based line of its first content line."""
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


class Entry:
    """One finding: the "* " bullet with its heading, paren line, machine header and body."""

    def __init__(self, line_no: int, lines: list[str], source: str) -> None:
        self.line_no = line_no
        self.lines = lines
        self.source = source          # docs/FINDINGS.md or docs/findings_archive/2026-11.md
        self.from_fresh = source.endswith("FINDINGS.md")
        self.heading = _heading(lines)
        self.header: dict[str, str] | None = None
        for ln in lines[1:]:
            m = _RE_HEADER.match(ln)
            if m:
                self.header = _parse_pairs(m.group(1))
                break
        self.id = ((self.header or {}).get("id") or "").strip() or _id_from_heading(self.heading)

    @property
    def body(self) -> str:
        return "\n".join(self.lines)

    def paren_line(self) -> str:
        """The '(дд.мм, задача, скрипт, читатель)' line - only the real one:
        it opens with a date or carries both a task and a scripts/ reference.
        A body line that merely starts with '(' is prose, not the record."""
        for ln in self.lines[1:]:
            s = ln.strip()
            if not s.startswith("("):
                continue
            if re.match(r"^\(\d{2}\.\d{2}[,)\s]", s):
                return _truncate(" ".join(ln.split()), CAP_PAREN)
            if "`T-" in s and "`scripts/" in s:
                return _truncate(" ".join(ln.split()), CAP_PAREN)
        return ""

    def date_iso(self) -> str:
        h = self.header
        if h and (h.get("date") or "").strip():
            return h["date"].strip()
        m = _RE_PAREN_DATE.search(self.body)
        if m:
            year = self._archive_year()
            if year:
                return "%04d-%02d-%02d" % (year, int(m.group(2)), int(m.group(1)))
        return ""

    def date_obj(self) -> date | None:
        try:
            return date.fromisoformat(self.date_iso())
        except ValueError:
            return None

    def _archive_year(self) -> int | None:
        m = re.search(r"(20\d{2})-\d{2}\.md$", self.source)
        return int(m.group(1)) if m else None

    def ev_paths(self) -> list[str]:
        out: list[str] = []
        if self.header:
            for p in (self.header.get("ev") or "").split(","):
                p = p.strip()
                if p and p not in out:
                    out.append(p)
            return out
        # headerless entry: every report path its body mentions
        for p in _RE_REPORT_PATH.findall(self.body):
            if p not in out:
                out.append(p)
        return out

    def sort_key(self) -> tuple:
        iso = self.date_iso() or "9999-99-99"
        task_num = 0
        sub = 0
        m = re.search(r"T-(\d+)\.(\d+)$", self.id or "")
        if m:
            task_num, sub = int(m.group(1)), int(m.group(2))
        else:
            m = re.search(r"T-(\d+)", self.id or "")
            if m:
                task_num = int(m.group(1))
        return (iso, task_num, sub, self.id or "")


def _id_from_heading(heading: str) -> str:
    m = _RE_TITLE_ID.search(heading)
    return m.group(0) if m else ""


def parse_entries(text: str, base: int, source: str) -> list[Entry]:
    """The "* " bullets of a text as entries; the entry ends at the next "* ",
    "- " stub, "## " heading or archive block closer."""
    out: list[Entry] = []
    cur: list[str] = []
    cur_no = 0
    for k, ln in enumerate(text.splitlines()):
        if ln.startswith("* "):
            if cur:
                out.append(Entry(cur_no, cur, source))
            cur, cur_no = [ln], base + k
        elif cur:
            if (ln.startswith("## ") or ln.startswith("- ")
                    or ln.startswith("<!-- /findings-archive")):
                out.append(Entry(cur_no, cur, source))
                cur = []
            else:
                cur.append(ln)
    if cur:
        out.append(Entry(cur_no, cur, source))
    return out


def read_provenance(ev_path: str, root: str = ROOT) -> str | None:
    """The ПРОИСХОЖДЕНИЕ line of an ev report, or None (missing file / no line)."""
    full = os.path.join(root, ev_path)
    if not os.path.isfile(full):
        return None
    try:
        with io.open(full, encoding="utf-8", errors="replace") as fh:
            head = fh.read(8192)
    except OSError:
        return None
    lines = head.splitlines()
    if len(head) >= 8192:
        lines = lines[:-1]            # drop the half-read line
    for ln in lines[:6]:
        if ln.startswith("ПРОИСХОЖДЕНИЕ"):
            return _truncate(ln[len("ПРОИСХОЖДЕНИЕ"):].lstrip(": ").strip(), CAP_PROV)
    return None


def parse_tasks(text: str) -> dict[str, dict[str, str]]:
    """Task blocks of docs/tasks.yaml by indentation (no YAML needed).

    Returns {task_id: {field_name: value}}; block scalars are joined by
    newlines, so note_* / predict_* fields keep their full text.
    """
    blocks: dict[str, dict[str, str]] = {}
    cur_id: str | None = None
    cur_key: str | None = None
    for ln in text.splitlines():
        if ln.startswith("  - id: "):
            m = re.match(r"^  - id: (T-\d+)\s*$", ln)
            cur_key = None
            cur_id = m.group(1) if m else None
            if cur_id:
                blocks.setdefault(cur_id, {})
            continue
        if cur_id is None:
            continue
        m = _RE_FIELD.match(ln)
        if m:
            key, folded, rest = m.group(1), m.group(2), m.group(3)
            cur_key = key
            val = (folded or "").strip() if folded is not None else (rest or "").strip()
            blocks[cur_id][key] = val
            continue
        if cur_key is not None and (ln.strip() == "" or ln.startswith("      ")):
            blocks[cur_id][cur_key] += "\n" + ln.strip()
    return blocks


def _field_date(value: str, year: int) -> date | None:
    """Leading stamp of a note/predict: '27.11 18:10', '20:42 18.10' or '28.10'."""
    value = (value or "").strip()
    m = _RE_FIELD_DATE.match(value)
    if m:
        return _mk_date(year, int(m.group(2)), int(m.group(1)))
    m = _RE_FIELD_TIME_DATE.match(value)
    if m:
        return _mk_date(year, int(m.group(4)), int(m.group(3)))
    return None


def _name_date(name: str, year: int) -> date | None:
    """note_1127lotchain -> 11-27; predict_1016c -> 10-16 (of the given year)."""
    m = _RE_NAME_DATE.search(name)
    if not m:
        return None
    mon, day = int(m.group(1)), int(m.group(2))
    return _mk_date(year, mon, day)


def _mk_date(year: int, mon: int, day: int) -> date | None:
    try:
        return date(year, mon, day)
    except ValueError:
        return None


def _split_note(value: str, name: str) -> tuple[str, str]:
    """(design part, prediction part) of a task note.

    A predict_* field is a prediction whole; a note_* field splits at the
    PREDICTION( / PREDICTION: marker (not at the words 'PREDICTION WRITTEN
    BEFORE THE RUN'), the prediction runs to DECISION: / DECISION (.
    """
    value = (value or "").strip()
    if "predict" in name:
        return "", value
    m_pred = _RE_PRED_MARK.search(value)
    m_dec = _RE_DEC_MARK.search(value)
    design = value[:m_pred.start()] if m_pred else value[:m_dec.start() if m_dec else None]
    predict = ""
    if m_pred:
        end = m_dec.start() if m_dec and m_dec.start() > m_pred.start() else None
        predict = value[m_pred.start():end]
    return design.strip(), predict.strip()


def _task_indexes(blocks: dict[str, dict[str, str]]) -> tuple[dict, dict]:
    """Reverse indexes over ALL task blocks (a note may live in a sibling task,
    T-693's filter design vs T-613.5's header task T-613):

    ev_index: report basename -> [(task_id, field_name, value)];
    name_index: field name -> [(task_id, value)].
    """
    ev_index: dict[str, list] = {}
    name_index: dict[str, list] = {}
    for tid, fields in blocks.items():
        for name, value in fields.items():
            value = (value or "").strip()
            name_index.setdefault(name, []).append((tid, value))
            for b in set(re.findall(r"[\w-]+\.(?:txt|md|json)", value)):
                ev_index.setdefault(b.lower(), []).append((tid, name, value))
    return ev_index, name_index


def _match_task(blocks: dict[str, dict[str, str]], entry: Entry,
                prov_note_names: set[str], ev_index: dict, name_index: dict,
                ) -> tuple[tuple | None, tuple | None]:
    """The best design note and the best prediction for a finding.

    Candidates: the fields of the header's own task ids, plus - across ALL
    tasks - the fields whose name an ev ПРОИСХОЖДЕНИЕ line names, and the
    fields that name one of the finding's ev reports. A field scores: +5 its
    name is named by an ev ПРОИСХОЖДЕНИЕ line, +4 its text names an ev file of
    the finding, +3 its text names the finding id, +2/+1 a date inside 3/7
    days of the finding date, +1.5 for the date in the field's own name
    (note_1127...); the design pick adds +2 for real design content
    (MECHANICS/ARMS/FORM) and later fields win ties.
    """
    task_ids = [t.strip() for t in (entry.header or {}).get("task", "").split(",") if t.strip()]
    fields: dict[tuple, str] = {}
    for tid in task_ids:
        for k, v in (blocks.get(tid) or {}).items():
            fields.setdefault((tid, k), v)
    ev_bases = {os.path.basename(p) for p in entry.ev_paths()}
    for b in ev_bases:
        for tid, name, value in ev_index.get(b.lower(), []):
            fields.setdefault((tid, name), value)
    for name in prov_note_names:
        for tid, value in name_index.get(name, []):
            fields.setdefault((tid, name), value)
    if not fields:
        return None, None
    fdate = entry.date_obj()
    year = fdate.year if fdate else 2026
    best_design: tuple | None = None
    best_predict: tuple | None = None
    for (tid, name), value in fields.items():
        value = (value or "").strip()
        if len(value) < 40:
            continue
        score = 0.0
        low = value.lower()
        for b in ev_bases:
            if b and b.lower() in low:
                score += 4.0
        if entry.id and entry.id in value:
            score += 3.0
        if name in prov_note_names:
            score += 5.0
        for d, w in ((_fit_year(_field_date(value, year), fdate), 2.0),
                     (_fit_year(_name_date(name, year), fdate), 1.5)):
            if d and fdate:
                delta = abs((d - fdate).days)
                if delta <= 3:
                    score += w
                elif delta <= 7:
                    score += 0.5 * w
        if not score:
            continue
        is_pred = ("predict" in name) or ("PREDICTION" in value) or ("ПРОГНОЗ" in value)
        has_design = ("MECHANICS" in value) or ("ARMS" in value) or ("FORM" in value) \
            or ("МЕХАНИКА" in value)
        is_design = ("note" in name) or ("design" in name) or has_design
        cand = (score, name, value, tid)
        if is_pred:
            if best_predict is None or score > best_predict[0]:
                best_predict = cand
        if is_design or not is_pred:
            d_score = score + (2.0 if has_design else 0.0)
            if best_design is None or d_score >= best_design[0]:
                best_design = (d_score, name, value, tid)
    return best_design, best_predict


def _heading_numbers(heading: str) -> list[str]:
    """Score fractions with their label (L2 7/7) and numeric runs (112115 -> 71409, -36%).

    Id references (T-613.2 and the record's own id) are stripped first - a
    journal entry is not a number; labels like L2/F1 are carried by the
    fraction pass only.
    """
    text = re.sub(r"\bT-\d{3,}(?:\.\d+)?\b", " ", heading)
    out: list[str] = []
    seen: set[str] = set()
    for m in _RE_FRACTION.finditer(text):
        lab, frac = m.group(1), m.group(2)
        tok = ("%s %s" % (lab, frac)) if lab and len(lab) <= 4 else frac
        if tok not in seen:
            seen.add(tok)
            out.append(tok)
    for m in _RE_NUMRUN.finditer(text):
        tok = " ".join(m.group(0).split()).strip(" .,;:)")
        if re.fullmatch(r"\d", tok):          # a bare digit (a label or a fraction half)
            continue
        if re.fullmatch(r"\d{4}", tok):       # a bare year, not a number
            continue
        if tok in seen:
            continue
        seen.add(tok)
        out.append(tok)
    return out[:16]


def _verdict_words(heading: str) -> list[str]:
    out: list[str] = []
    for w in VERDICT_WORDS:
        if w in heading and w not in out:
            out.append(w)
    return out[:3]


def _reader_info(entry: Entry) -> str:
    """The reader recount file and its one-line verdict, from ev or the body."""
    paths: list[str] = []
    for p in entry.ev_paths():
        if "reader_recount" in os.path.basename(p) and p not in paths:
            paths.append(p)
    for p in _RE_READER_PATH.findall(entry.body):
        p = p.strip()
        if p and p not in paths:
            paths.append(p)
    if not paths:
        return ""
    verdict = ""
    m = re.search(r"reader_recount[^\n:]*:\s*([^;)\n]{3,90})", entry.body)
    if m:
        verdict = m.group(1).strip()
    else:
        m = re.search(r"СОГЛАСЕН[^\n;]{0,60}", entry.body)
        if m:
            verdict = m.group(0).strip()
    head = ", ".join(paths[:2])
    if verdict:
        head += " - " + verdict
    return head


def _build_section(entry: Entry, blocks: dict[str, dict[str, str]],
                   provs: dict[str, str], root: str,
                   ev_index: dict, name_index: dict) -> dict:
    prov_note_names: set[str] = set()
    for p in entry.ev_paths():            # ONLY this finding's own ev reports may
        prov = provs.get(p)               # name its design/prediction note
        if prov:
            prov_note_names.update(re.findall(r"\b(note_\w+|predict_\w+)\b", prov))
    best_design, best_predict = _match_task(blocks, entry, prov_note_names,
                                            ev_index, name_index)

    lines: list[str] = []
    h = entry.header or {}
    verdict = (h.get("verdict") or "").strip() or "без шапки"
    lines.append("## %s | %s | %s" % (entry.id, _short_date(entry.date_iso()), verdict))
    lines.append("")
    heading = entry.heading
    if entry.id and heading.startswith(entry.id + ","):
        heading = heading[len(entry.id) + 1:].strip()
    lines.append("ВОПРОС: " + heading)
    lines.append("")

    # ПОСТАНОВКА: machine header fields (hands/window/route), the paren line,
    # the ev ПРОИСХОЖДЕНИЕ lines, then the matched design note.
    lines.append("ПОСТАНОВКА:")
    if h:
        bits = []
        for k in ("lever", "sym", "book", "win", "metric"):
            v = (h.get(k) or "").strip()
            if v:
                bits.append("%s=%s" % (k, v))
        if bits:
            lines.append("  - шапка: " + "; ".join(bits))
    paren = entry.paren_line()
    if paren:
        lines.append("  - " + paren)
    for p in entry.ev_paths()[:2]:
        prov = provs.get(p)
        if prov:
            lines.append("  - %s: %s" % (os.path.basename(p), prov))
    if best_design:
        _score, name, value, tid = best_design
        design, _pred = _split_note(value, name)
        stamp = ""
        d = _field_date(value, (entry.date_obj() or date(2026, 1, 1)).year)
        if d:
            stamp = "%02d.%02d, " % (d.day, d.month)
        lines.append("  - %s (%sзадача %s): %s"
                     % (name, stamp, tid, _truncate(design, CAP_DESIGN)))
    elif not entry.paren_line() and not h:
        lines.append("  - (постановка не восстановлена: записи без шапки и без заметки)")

    # ПРОГНОЗ: a predict_* field, else the PREDICTION part of the design note.
    lines.append("")
    predict_src = None
    predict_text = ""
    if best_predict:
        _score, name, value, tid = best_predict
        _design, pred = _split_note(value, name)
        predict_src, predict_text = name, (pred or value)
    elif best_design:
        _score, name, value, tid = best_design
        _design, pred = _split_note(value, name)
        if pred:
            predict_src, predict_text = name, pred
    if predict_text:
        lines.append("ПРОГНОЗ: %s [%s]" % (_truncate(predict_text, CAP_PREDICT), predict_src))
    else:
        lines.append("ПРОГНОЗ: не найден в docs/tasks.yaml "
                     "(нет заметки/прогноза с упоминанием ev, id записи или близкой датой)")

    lines.append("")
    words = _verdict_words(entry.heading)
    nums = _heading_numbers(entry.heading)
    verdict_line = "ВЕРДИКТ: " + verdict
    if words:
        verdict_line += "; " + ", ".join(words)
    if nums:
        verdict_line += "; числа: " + "; ".join(nums)
    lines.append(verdict_line)

    lines.append("")
    reader = _reader_info(entry)
    lines.append("ЧИТАТЕЛЬ: " + (reader or "нет файла recount среди ev"))

    lines.append("")
    ev = entry.ev_paths()
    src = "; запись: " + entry.source + (" (свежая очередь)" if entry.from_fresh else " (архив)")
    lines.append("ИСТОЧНИКИ: " + (", ".join(ev) if ev else "-") + src)

    return {"md": "\n".join(lines), "id": entry.id, "date": entry.date_iso(),
            "fresh": entry.from_fresh, "sort": entry.sort_key()}


def _collect_entries(finding_path: str, archive_dir: str) -> list[Entry]:
    out: list[Entry] = []
    with io.open(finding_path, encoding="utf-8") as fh:
        text = fh.read()
    sec, base = fresh_text(text)
    out.extend(parse_entries(sec, base, os.path.relpath(finding_path, ROOT).replace("\\", "/")))
    for name in sorted(glob.glob(os.path.join(archive_dir, "*.md"))):
        with io.open(name, encoding="utf-8") as fh:
            atext = fh.read()
        src = os.path.relpath(name, ROOT).replace("\\", "/")
        out.extend(parse_entries(atext, 1, src))
    return out


def build(finding_path: str = FINDINGS, archive_dir: str = ARCHIVE_DIR,
          tasks_path: str = TASKS, root: str = ROOT) -> tuple[str, list[dict]]:
    """(markdown, section dicts). Sections in chronological order, oldest first."""
    entries = [e for e in _collect_entries(finding_path, archive_dir) if e.id]
    blocks: dict[str, dict[str, str]] = {}
    try:
        with io.open(tasks_path, encoding="utf-8") as fh:
            blocks = parse_tasks(fh.read())
    except OSError:
        pass                          # no registry - the sections just carry no note
    provs: dict[str, str] = {}
    for e in entries:
        for p in e.ev_paths():
            if p not in provs:
                provs[p] = read_provenance(p, root)
    ev_index, name_index = _task_indexes(blocks)
    sections = []
    for e in entries:
        sections.append(_build_section(e, blocks, provs, root, ev_index, name_index))
    sections.sort(key=lambda s: s["sort"])
    fresh_n = sum(1 for s in sections if s["fresh"])
    dated = [s["date"] for s in sections if s["date"]]
    dmin = min(dated) if dated else "?"
    dmax = max(dated) if dated else "?"
    header = [
        "# ЖУРНАЛ ЭКСПЕРИМЕНТОВ ОПЕРАТОРА (рендер)",
        "",
        "ПРОИСХОЖДЕНИЕ: рендер scripts/experiment_log.py - не рукопись, руками не "
        "править. Собирается из docs/FINDINGS.md (свежая очередь), "
        "docs/findings_archive/*.md, строк «ПРОИСХОЖДЕНИЕ» ev-отчётов и заметок "
        "note_*/predict_* из docs/tasks.yaml. Прогонов движка не делает - только "
        "чтение реестров.",
        "",
        "Записей: %d (свежих %d, архивных %d), от %s до %s, в хронологическом "
        "порядке. Формат раздела: id | дата | verdict, затем ВОПРОС / ПОСТАНОВКА "
        "(руки, окна, маршрут) / ПРОГНОЗ (ставка) / ВЕРДИКТ (числа) / ЧИТАТЕЛЬ / "
        "ИСТОЧНИКИ. Пересборка: python -X utf8 scripts/experiment_log.py" % (
            len(sections), fresh_n, len(sections) - fresh_n,
            _short_date(dmin), _short_date(dmax)),
        "",
        "---",
        "",
    ]
    return "\n".join(header) + "\n" + "\n\n".join(s["md"] for s in sections) + "\n", sections


def render_summary(sections: list[dict]) -> str:
    fresh_n = sum(1 for s in sections if s["fresh"])
    dated = [s["date"] for s in sections if s["date"]]
    dmin = min(dated) if dated else "?"
    dmax = max(dated) if dated else "?"
    return ("журнал: %d разделов (свежих %d, архивных %d), даты %s..%s; "
            "рендер: docs/reports/OPERATOR_EXPERIMENT_LOG.md"
            % (len(sections), fresh_n, len(sections) - fresh_n,
               _short_date(dmin), _short_date(dmax)))


def self_test() -> int:
    # --- synthetic tree: parse, provenance, note matching, verdict, ordering ---
    sample_findings = """# FINDINGS

## СВЕЖИЕ ВЫВОДЫ, ОДНОЙ СТРОКОЙ (новые сверху)

* **T-613.6, ГЛУБОКАЯ ЛОТ-ЦЕПОЧКА ПОЛОЖИТЕЛЬНА: ПАДАЮЩИЙ ГЛУБОКИЙ ЛОТ ВХОДИТ В КАДР (L2 7/7, L3 4/7, L1 6/7)**
  (27.11, `T-613`, `scripts/t613_lotchain_verdict.py` по 56 документам (двойники + lotf/lotft), независимый читатель `docs/reports/T613_lotchain_reader_recount.txt`: СОГЛАСЕН, 0 расхождений)
  <!-- f: id=T-613.6; q=лот-цепочка/lot chain; lever=multi_lots_level2_corr_base < 0; sym=AUDCAD,USDJPY; book=lab; win=2010-05-20..2022-05-01; metric=пол so50; verdict=works; task=T-613; date=2026-11-27; ev=docs/reports/T613_lotchain_verdict.txt,docs/reports/T613_lotchain_reader_recount.txt -->
  Чтение: третья ось ярусов открыта.

* **T-613.2, УСЛОВНЫЙ ТЕЙК-ЯРУС - ПОЛОЖИТЕЛЬНЫЙ СУД: A1 4/4 И A2 0/2 - УСЛОВНЫЙ ЯРУС ВХОДИТ ТРЕТЬЕЙ РУКОЙ В КАДР T-689**
  (26.11, `T-613`, `scripts/t613_stageA_score.py`, независимый читатель `docs/reports/T613_stageA_reader_recount.txt`: СОГЛАСЕН, 0 расхождений)
  <!-- f: id=T-613.2; q=условный тейк-ярус/conditional take tier; lever=take_proffit_level_age_hours/tier; sym=AUDCAD; book=lab; win=2010-05-20..2022-05-01; metric=доход/год; verdict=mechanism; task=T-613; date=2026-11-26; ev=docs/reports/T613_stageA_score.txt,docs/reports/T613_stageA_reader_recount.txt -->
  Чтение: ворота лечат, не теряя пол.

* **T-613.5, СВЕЧНОЙ ФИЛЬТР ВХОДА: ГИПОТЕЗА ПАУЗЫ ОПРОВЕРГНУТА (ПОЛ 112115 -> 71409, -36%; F1 0/2, F3 0/2)**
  (27.11, `T-613`, `scripts/t613_filter_score.py` по 20 документам, независимый читатель `docs/reports/T613_filter_reader_recount.txt`: СОГЛАСЕН, 0 расхождений)
  <!-- f: id=T-613.5; q=свечной фильтр/candle filter; lever=candles_for_open_first_order; sym=GBPCAD,EURUSD; book=lab; win=2010-05-20..2022-05-01; metric=пол so50; verdict=works; task=T-613; date=2026-11-27; ev=docs/reports/T613_filter_score.txt,docs/reports/T613_filter_reader_recount.txt -->
  Чтение: фильтр - свойство пары.

* **ЗАПИСЬ БЕЗ ID В ЗАГОЛОВКЕ** (26.11)
  шапки нет - в журнал не попадает.
"""
    sample_tasks = """tasks:
  - id: T-613
    title: probe
    status: open
    note_1127lotchain: >
      27.11 12:15 (time by date), THE DEEP LOT CHAIN, DESIGN + PREDICTION WRITTEN BEFORE THE RUN.
      MECHANICS: the deep knees are expensive. ARMS (static twins): ctrl / lotfall / tier / both.
      PREDICTION (guesses): (L1) the falling deep lot alone cuts the floor on at least 4 of 7 legs (0.55);
      (L2) the both-arm holds the take-only floor on at least 5 of 7 (0.6). DECISION: the both-arm joins the frame when L2 AND L3 hold.
  - id: T-693
    title: null-world bar
    status: open
    note_1127filter: >
      27.11 09:30 (time by date), THE CANDLE-FILTER PILOT, DESIGN + PREDICTION WRITTEN BEFORE THE RUN.
      FORM: the filter fields are GLOBAL (candles_for_open_first_order, min 4, max 20).
      ARMS: ctrl / f / fw. PREDICTION (guesses): (F1) the filter shifts the trades without changing
      the income per trade on 5 of 7 legs (0.5); (F3) the reversed twin does nothing (0.6).
      DECISION: the rule joins the family when F1 FAILS and F3 holds.
"""
    sample_ev = ("ПРОИСХОЖДЕНИЕ: scripts/t613_lotchain_verdict.py; двойники (rerun-правило) "
                 "и руки lotf/lotft; пол = so50; L1-L3 по прогнозу note_1127lotchain.\n"
                 "нога эпоха рука циклов\n")
    sample_ev_filter = ("ПРОИСХОЖДЕНИЕ: scripts/t613_filter_score.py; двойники (rerun-правило) "
                        "и руки f/fw/v15/fv; пол = so50; F1/F3 по прогнозу note_1127filter.\n"
                        "нога эпоха рука циклов\n")
    with tempfile.TemporaryDirectory() as tmp:
        fpath = os.path.join(tmp, "FINDINGS.md")
        apath = os.path.join(tmp, "arch")
        tpath = os.path.join(tmp, "tasks.yaml")
        rpath = os.path.join(tmp, "docs", "reports")
        os.makedirs(apath)
        os.makedirs(rpath)
        with io.open(fpath, "w", encoding="utf-8") as fh:
            fh.write(sample_findings)
        with io.open(tpath, "w", encoding="utf-8") as fh:
            fh.write(sample_tasks)
        for name in ("T613_lotchain_verdict.txt", "T613_lotchain_reader_recount.txt",
                     "T613_stageA_score.txt", "T613_stageA_reader_recount.txt"):
            with io.open(os.path.join(rpath, name), "w", encoding="utf-8") as fh:
                fh.write(sample_ev)
        for name in ("T613_filter_score.txt", "T613_filter_reader_recount.txt"):
            with io.open(os.path.join(rpath, name), "w", encoding="utf-8") as fh:
                fh.write(sample_ev_filter)
        md, sections = build(fpath, apath, tpath, root=tmp)
        ids = [s["id"] for s in sections]
        assert ids == ["T-613.2", "T-613.5", "T-613.6"], ids      # chronological, no-id entry dropped
        lot = sections[2]
        assert lot["date"] == "2026-11-27"
        assert lot["id"] == "T-613.6"
        assert "ВХОДИТ В КАДР" in lot["md"] and "works" in lot["md"]
        assert "ПОЛОЖИТЕЛЬНА" in lot["md"]
        assert "lotf/lotft" in lot["md"]                     # ev provenance read
        assert "note_1127lotchain" in lot["md"]              # matched via the ev mention
        assert "(L1)" in lot["md"] and "0.55" in lot["md"]   # prediction with the stake
        assert "7/7" in lot["md"] and "4/7" in lot["md"]     # heading numbers
        assert "613.6" not in lot["md"].split("ВЕРДИКТ:")[1]  # the id is not a "number"
        assert "T613_lotchain_reader_recount.txt" in lot["md"]
        assert "СОГЛАСЕН" in lot["md"]
        assert "docs/reports/T613_lotchain_verdict.txt" in lot["md"]  # sources
        assert "свежих 3" in md                              # summary line
        # the filter design note lives in the SIBLING task T-693, not in T-613:
        # the ev ПРОИСХОЖДЕНИЕ names it, so it must still be matched
        flt = sections[1]
        assert "note_1127filter" in flt["md"]
        assert "FORM" in flt["md"] and "(F1)" in flt["md"]
        assert "112115 -> 71409" in flt["md"] and "-36%" in flt["md"]
        assert "F1 0/2" in flt["md"] and "F3 0/2" in flt["md"]
        # a fresh finding with no task registry anywhere must not crash
        md2, sections2 = build(fpath, apath,
                               os.path.join(tmp, "missing_tasks.yaml"), root=tmp)
        assert len(sections2) == 3 and "не найден в docs/tasks.yaml" in md2

    # --- the real registry: EVERY fresh finding of FINDINGS.md has its section ---
    entries = _collect_entries(FINDINGS, ARCHIVE_DIR)
    fresh = [e for e in entries if e.id and e.from_fresh]
    assert fresh, "свежая очередь пуста - рендер читает не тот раздел"
    with io.open(TASKS, encoding="utf-8") as fh:
        blocks = parse_tasks(fh.read())
    assert "DEEP LOT CHAIN" in (blocks.get("T-613") or {}).get("note_1127lotchain", ""), \
        "tasks.yaml разобран неверно: T-613 не несёт note_1127lotchain"
    _md, sections = build()
    by_key: dict[tuple, list[dict]] = {}
    for s in sections:
        by_key.setdefault((s["id"], s["date"], s["fresh"]), []).append(s)
    missing = []
    for e in fresh:
        key = (e.id, e.date_iso(), True)
        if key not in by_key or len(by_key[key]) != 1:
            missing.append("%s %s" % (e.id, e.date_iso()))
    assert not missing, ("свежие записи без раздела в рендере: " + ", ".join(missing))
    assert len(sections) > 100, len(sections)               # archives are read too
    assert sum(1 for s in sections if s["fresh"]) == len(fresh), \
        "число свежих разделов не совпадает с числом свежих записей"
    print("self-test: OK (разбор записей и tasks.yaml, ПРОИСХОЖДЕНИЕ ev, "
          "сопоставление заметки по имени и дате, числа и слова вердикта, читатель; "
          "свежих %d - все %d попали в рендер разделами)" % (len(fresh), len(fresh)))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--head", type=int, metavar="N", default=0,
                    help="рендер + первые N разделов на экран")
    ap.add_argument("--out", default=OUT, help="куда писать рендер")
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass
    if a.self_test:
        return self_test()
    md, sections = build()
    with io.open(a.out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(md)
    print(render_summary(sections))
    if a.head:
        print("")
        print("\n\n".join(s["md"] for s in sections[:a.head]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
