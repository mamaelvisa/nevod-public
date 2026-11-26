# -*- coding: utf-8 -*-
"""T-506 (version 2, 24.10.2026): which PUBLISHED conclusions stand on a lab instrument with a confirmed defect.

The cloud review of 30.09 confirmed dozens of defects of instruments and drivers (the ledger docs/cloud/verdicts_0930.md), and for almost every one the effect on
numbers ALREADY published was written 'not measured': nobody had listed which reports in docs/reports and which lines of docs/FINDINGS.md and docs/findings_archive
were computed by a defective script. This instrument does that join mechanically, so that the expensive part (recomputing) starts from a list sorted by the number of
published lines and not from a guess.

INPUT (nothing is typed in): the table rows of the ledger(s) docs/cloud/verdicts_*.md. Two table shapes are read (| id | where | check | verdict | disposition | under a
'## report' heading, and | run | HIGH | check | verdict | disposition |). A row's DECISION comes from its verdict cell: CONFIRMED... = fix, REFUTED = refute, anything else
(UNVERIFIED, pending, '-') = other. The modules a row concerns are READ from its text: a `name.py` / `dir/name.py` reference, a bare module name with an underscore, a
tNNN script prefix (narrowed by a backticked function defined in some candidates only); several candidates of one token form ONE unit (a family such as t409_*, or a name
that exists both in scripts/ and python_bridge/). Rows about the engine (python_bridge/engine), the live layer or MQL are listed apart: their exposure is engine-wide, not a script's.

JOIN, per (defect row, unit) pair:
  * the unit's CHAIN = its modules plus the scripts that IMPORT one of them (ONE level, static `import` / `from ... import` read with ast, plus string imports); when the row
    names a function defined in the module (a backticked name found by `def`), only importers that mention that name are kept;
  * the reports of the chain in docs/reports, three kinds kept APART: P = the provenance line (the line with the provenance word, in the first 8 lines) names `X.py` of a chain
    script as its PRODUCER (a `python ... X.py` command, 'by X.py', a source/via/script verb before it, or X.py right after the provenance word); H = the first 8 lines name
    `X.py` in some other way (a script the report only READ, or no provenance word at all); N = the file name starts with T<number>_ of a chain script (and no P or H link);
  * the published lines: a FINDINGS bullet (docs/FINDINGS.md, every docs/findings_archive part; an archive section without bullets counts as one prose unit) that cites a chain
    report by name (path 'docs/reports/NAME' or the bare NAME), by the strongest link of the reports it cites: p = cites a P report, or sits on an archive line the ledger row itself
    points at; h = cites an H report (and no P); n = cites only N reports. S = the unit names a chain script (`X.py` or the bare name) and cites no chain report (shown, not ranked);
  * per line: the machine id (or the archive section anchor f-xxxxxxxx), the date (machine header, else a date in the text or heading; an archive transfer date alone is NOT
    used for the reverse view) and the header verdict (works / fails / mechanism ...);
  * LIVE lines: for a module changed in git after the review date the PROBABLE FIX DATE is the date of the first such commit whose subject reads like a fix (fix, fx-, dw-,
    T-502..T-505, T-519, T-520, a Russian word for fix / defect / cloud); exposed lines DATED after it stood on code that was already changed and are not live (undated lines stay
    live). It is a heuristic on commit subjects, not a verdict that the defect was fixed; the table is sorted by live lines.
A bullet that is itself a census measurement (task T-506, or the quantity 'defect exposure') is never counted as exposed: it is the answer, not the question; it becomes the
'already measured' pointer of the row it names (by the ledger row id next to the review name, or by the stem + the function). NO estimate of the harm is made: a size is quoted
only when the ledger row itself gives one (a percent or the word MEASURED), with the ledger line.

OUTPUT docs/reports/defect_exposure.txt: parse counts, the sorted table, the rows not mapped to a script, the reverse view (findings of the last 60 days and the defects that
expose them, top 20), per-pair detail and the SORTED FIX QUEUE for the duty session. Git facts (scripts touched after the review date, with the commit subjects) are shown so
that a defect already fixed is not queued twice; they are facts, not verdicts.

    python -X utf8 scripts/defect_exposure.py                       # print the report
    python -X utf8 scripts/defect_exposure.py --write docs/reports/defect_exposure.txt
    python -X utf8 scripts/defect_exposure.py --check               # fast: is the written report older than the ledger (preflight)
    python -X utf8 scripts/defect_exposure.py --self-test

CALLER (T-506): scripts/preflight.py runs `--check` on every commit (soft); the cloud-task skill (section 6, after cloud_tasks.py --accept) runs `--write`.
"""
from __future__ import annotations

import argparse
import ast
import collections
import datetime as dt
import glob
import hashlib
import io
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEDGER_GLOB = os.path.join("docs", "cloud", "verdicts_*.md")
REPORT_REL = os.path.join("docs", "reports", "defect_exposure.txt")
PROV = "ПРОИСХОЖДЕНИЕ"                          # the word as it stands in the head of docs/reports/T612_hangfree_rules.txt
HEAD_LINES = 8                                    # T-506 accept: the provenance line sits in the first eight lines
WINDOW_DAYS = 60
CENSUS_PRODUCERS = ("defect_exposure", "t506_footprints")      # reports made by the census itself are never counted as published results
KIND_ORDER = ("works", "correction", "mechanism", "fails", "instrument", "infra", "other", "none")
KIND_SHORT = {"works": "works", "correction": "corr", "mechanism": "mech", "fails": "fails", "instrument": "instr", "infra": "infra", "other": "othr", "none": "none"}
# older headers use another vocabulary: a negative result is 'fails', a positive one 'works' (docs/findings_archive was written before the header was fixed)
KIND_ALIAS = {"negative": "fails", "refutes": "fails", "negative+lead": "fails", "positive": "works"}
PROBABLE_FIX_RE = re.compile(r"(?i)(\bfix|\bfx-|\bdw-\d|исправ|\bT-50[2-5]\b|\bT-519\b|\bT-520\b|дефект|облачн)")

# Findings that measured a defect by hand BEFORE this instrument (module stem, function or '', finding id, what it measured). Every pointer is VERIFIED against the real
# bullets at run time: a pointer that resolves to nothing is printed as NOT FOUND (the memory holds pointers, FINDINGS holds the fact).
KNOWN_MEASURED = [
    ("t215_realmoney", "flags_for", "T-607.1", "the same fault in the t508 view of the alfa book (stop-out 50 instead of 81): corrected, reports reprinted beside the old ones"),
]


# ---------------------------------------------------------------- small helpers

def ascii_math(s: str) -> str:
    """Text quoted from other files goes out with ASCII math only (CLAUDE.md standing rule): the look-alikes are written by code point so that this file has none."""
    table = {0x2212: "-", 0x00D7: "x", 0x2248: "~", 0x2264: "<=", 0x2265: ">=", 0x00B1: "+-", 0x2013: "-", 0x2014: "-", 0x2192: "->", 0x2026: "..."}
    return "".join(table.get(ord(ch), ch) for ch in s)


def cut(s: str, n: int) -> str:
    s = re.sub(r"\s+", " ", ascii_math(s)).strip()
    return s if len(s) <= n else s[: n - 3] + "..."


def read_text(path: str) -> str:
    with io.open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def md5_files(paths) -> str:
    h = hashlib.md5()
    for p in sorted(paths):
        with open(p, "rb") as f:
            h.update(f.read())
    return h.hexdigest()


def rel_of(root: str, p: str) -> str:
    return os.path.relpath(p, root).replace("\\", "/")


# ---------------------------------------------------------------- the ledger

def decision_of(verdict: str) -> str:
    v = verdict.strip().upper()
    if v.startswith("CONFIRMED"):
        return "fix"
    if re.search(r"\bREFUTED\b", v):
        return "refute"
    return "other"


def parse_ledger(text: str):
    """[row dict], Counter. Tables end at the first non-table line; a row with MORE cells than its header (a pipe inside the free text of the last cell, e.g. |npl|)
    gets the surplus joined back into the last cell."""
    rows = []
    stats = collections.Counter()
    sec = ""
    hdr = None
    for no, ln in enumerate(text.splitlines(), 1):
        if ln.startswith("#"):
            sec = ln.lstrip("#").strip()
            hdr = None
            continue
        if not ln.startswith("|"):
            hdr = None
            continue
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if hdr is None:
            low = [c.lower() for c in cells]
            if low and low[0] in ("id", "run"):
                hdr = low
            continue
        if set("".join(cells)) <= set("-: "):
            continue
        if len(cells) > len(hdr):
            cells = cells[: len(hdr) - 1] + [" | ".join(cells[len(hdr) - 1:])]
            stats["rows_with_a_pipe_in_the_last_cell"] += 1
        while len(cells) < len(hdr):
            cells.append("")
        col = dict(zip(hdr, cells))
        if hdr[0] == "id":
            report = sec.split()[0] if sec.split() else ""
            defect = "%s %s" % (report, cells[0])
            desc = col.get("where", "")
        else:
            defect = cells[0]
            report = cells[0].split()[0] if cells[0].split() else ""
            desc = col.get("high", "")
        row = {"no": no, "shape": hdr[0], "defect": defect, "report": report, "desc": desc, "check": col.get("check", ""),
               "verdict": col.get("verdict", ""), "disp": col.get("disposition", ""), "section": sec}
        row["decision"] = decision_of(row["verdict"])
        row["latent"] = bool(re.search(r"LATENT", (row["verdict"] + " " + row["disp"]).upper()))
        rows.append(row)
        stats["rows"] += 1
        stats["decision_" + row["decision"]] += 1
        stats["shape_" + hdr[0]] += 1
    return rows, stats


def row_ids(row: dict) -> list:
    """The finding ids of a ledger row as they are written in the review: H1, F01, 'H1-H7' (expanded), 'H4, H5'; both F01 and F1 spellings."""
    label = row["defect"]
    rest = label[len(row["report"]):] if label.startswith(row["report"]) else label
    out = set()
    for m in re.finditer(r"\b([A-Z])0*(\d{1,2})(?:\s*-\s*(?:([A-Z])0*)?(\d{1,2}))?\b", rest):
        letter, a, b = m.group(1), int(m.group(2)), m.group(4)
        hi = int(b) if b and (m.group(3) in (None, letter)) else a
        for k in range(a, max(a, hi) + 1):
            out.add("%s%d" % (letter, k))
            out.add("%s%02d" % (letter, k))
    return sorted(out)


# ---------------------------------------------------------------- the code tree

def list_py(root: str, sub: str) -> list:
    out = []
    base = os.path.join(root, sub)
    for dp, dn, fn in os.walk(base):
        dn[:] = [d for d in dn if d != "__pycache__"]
        for f in fn:
            if f.endswith(".py") and f != "__init__.py":
                out.append(rel_of(root, os.path.join(dp, f)))
    return sorted(out)


def import_stems(text: str) -> set:
    """Every dotted-name part the file imports (static import statements anywhere in the file, plus string imports of import_module / __import__)."""
    out = set()
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        for m in re.finditer(r"(?m)^[ \t]*(?:from|import)[ \t]+([\w., ]+)", text):
            out.update(re.findall(r"\w+", m.group(1)))
        return out
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                out.update(a.name.split("."))
        elif isinstance(n, ast.ImportFrom):
            if n.module:
                out.update(n.module.split("."))
            for a in n.names:
                out.add(a.name)
        elif isinstance(n, ast.Call):
            f = n.func
            name = f.attr if isinstance(f, ast.Attribute) else (f.id if isinstance(f, ast.Name) else "")
            if name in ("import_module", "__import__") and n.args and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str):
                out.update(n.args[0].value.split("."))
    return out


def module_class(rel: str) -> str:
    if rel.startswith("scripts/"):
        return "script"
    if rel.startswith("python_bridge/engine/"):
        return "engine"
    if rel.startswith("python_bridge/live/"):
        return "live"
    if rel.startswith("python_bridge/"):
        return "bridge"
    return "other"


_PYREF = re.compile(r"((?:[A-Za-z0-9_]+/)*)([A-Za-z0-9_]+)\.py\b")
_TNUM = re.compile(r"(?<![A-Za-z0-9_])t(\d{3})(?![A-Za-z0-9_])")
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_MARK = re.compile(r"`([A-Za-z_][A-Za-z0-9_]*)[^`]*`")
_MQL = re.compile(r"[A-Za-z0-9_/]+\.mqh")
_ARCHREF = re.compile(r"(20\d\d-\d\d\.md):(\d+)(?:-(\d+))?")


def defines(src: str, name: str) -> bool:
    return bool(re.search(r"(?m)^[ \t]*(?:def|class)[ \t]+%s\b|^%s[ \t]*=" % (re.escape(name), re.escape(name)), src))


def unit_label(rels: list) -> str:
    stems = sorted({os.path.basename(r)[:-3] for r in rels})
    if len(stems) == 1:
        return stems[0]
    pre = re.match(r"(t\d{3})_", stems[0])
    if pre and all(s.startswith(pre.group(1) + "_") for s in stems):
        return "%s_*(%d)" % (pre.group(1), len(stems))
    return "+".join(stems[:3])


def resolve_modules(main_text: str, extra_text: str, by_stem: dict, hints: list, src_of) -> list:
    """The units a ledger row talks about. main_text = the 'where' / 'HIGH' cell (every rule applies), extra_text = the 'check' cell (explicit name.py references only).
    One token gives ONE unit even if several files answer to it (the tNNN family, a name in scripts/ and in python_bridge/)."""
    units = {}

    def add(rels, how):
        key = tuple(sorted(rels))
        if key and key not in units:
            units[key] = {"rels": list(key), "label": unit_label(list(key)), "how": how, "ambiguous": len(key) > 1}

    for m in _PYREF.finditer(main_text + " " + extra_text):
        dirs, stem = m.group(1).rstrip("/"), m.group(2)
        cands = list(by_stem.get(stem, []))
        if dirs:
            nar = [c for c in cands if c == "%s/%s.py" % (dirs, stem) or c.endswith("/%s/%s.py" % (dirs, stem))]
            if nar:
                cands = nar
        add(cands, "path")
    for tok in sorted(set(_IDENT.findall(main_text))):
        if len(tok) >= 6 and "_" in tok and tok in by_stem:
            add(by_stem[tok], "stem")
    for n in sorted(set(_TNUM.findall(main_text))):
        cands = sorted(rel for stem, rels in by_stem.items() if stem.startswith("t%s_" % n) for rel in rels if rel.startswith("scripts/"))
        if len(cands) > 1 and hints:
            nar = [c for c in cands if any(defines(src_of(c), h) for h in hints)]
            if nar:
                cands = nar
        add(cands, "tnum")
    return sorted(units.values(), key=lambda u: u["rels"])


# ---------------------------------------------------------------- reports and findings

def report_index(root: str) -> dict:
    """{file name: {'stems': set of X for 'X.py' in the first 8 lines, 'prod': the subset the provenance line names as producer, 'prov': provenance word present,
    'task': int or None, 'census': made by the census itself}}"""
    out = {}
    for p in sorted(glob.glob(os.path.join(root, "docs", "reports", "*"))):
        if not os.path.isfile(p):
            continue
        name = os.path.basename(p)
        try:
            with io.open(p, encoding="utf-8", errors="replace") as f:
                head_lines = f.read(16384).splitlines()[:HEAD_LINES]
        except OSError:
            continue
        head = "\n".join(head_lines)
        stems = set(re.findall(r"([A-Za-z0-9_]+)\.py\b", head))
        prod = producer_stems(" ".join(ln for ln in head_lines if PROV in ln)) & stems
        m = re.match(r"(?i)t0*(\d+)_", name)
        out[name] = {"stems": stems, "prod": prod, "prov": PROV in head, "task": int(m.group(1)) if m else None,
                     "census": any(s in stems for s in CENSUS_PRODUCERS)}
    return out


_PRODUCER = [re.compile(r"\bpython(?:3)?(?:\.exe)?\s+(?:(?!\S*\.py\b)\S+\s+){0,4}(?:\S*/)?([A-Za-z0-9_]+)\.py"),
             re.compile(r"\bby\s+`?(?:[^`\n]{0,30}?)([A-Za-z0-9_]+)\.py"),
             re.compile(PROV + r":\s*(?:written\s+)?(?:by\s+)?`?(?:scripts/)?([A-Za-z0-9_]+)\.py"),
             re.compile(r"(?i)(?:источник|source|via|прибор|instrument|скрипт|script)[:\s]+`?(?:scripts/)?([A-Za-z0-9_]+)\.py")]


def producer_stems(prov_line: str) -> set:
    """The scripts a provenance line names as the thing that MADE the report (not merely read): a python command, 'by X.py', a source / via / script verb, or X.py right after the word."""
    out = set()
    for pat in _PRODUCER:
        out.update(pat.findall(prov_line))
    return out


_HDR = re.compile(r"^\s*<!--\s*f:\s*(.*?)\s*-->\s*$")
_ANCHOR = re.compile(r"<!-- findings-archive id=(f-[0-9a-f]+)")
_REPNAME = re.compile(r"[\w][\w.\-]*\.(?:txt|json|md|jsonl)")
_WORD = re.compile(r"[\w][\w\-]*")
_DDMM = re.compile(r"(?<![\d.])(\d{1,2})\.(\d{2})(?:\.(\d{4}))?(?![\d.])")


def parse_header(s: str) -> dict:
    out = {}
    for part in s.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def _date_from(day: int, month: int, year, today: dt.date):
    try:
        y = int(year) if year else today.year
        d = dt.date(y, month, day)
        if not year and d > today:
            d = dt.date(y - 1, month, day)
        return d
    except ValueError:
        return None


def make_unit(fname: str, kind: str, sec: dict, body: list, a: int, b: int, today: dt.date) -> dict:
    seg = body[a:b]
    while seg and not seg[-1][1].strip():
        seg = seg[:-1]
    lines = [ln for _no, ln in seg]
    text = "\n".join(lines)
    hdr = {}
    if kind == "bullet":
        for ln in lines[1:]:
            m = _HDR.match(ln)
            if m:
                hdr = parse_header(m.group(1))
                break
        head = re.sub(r"\s+", " ", " ".join(lines[:3]))
        head = head[2:].lstrip() if head.startswith("* ") else head
        head = head[2:] if head.startswith("**") else head
        heading = head.split("**", 1)[0].strip()
    else:
        heading = sec["title"]
    date, src = None, None
    hd = hdr.get("date", "")
    if re.match(r"^\d{4}-\d{2}-\d{2}$", hd):
        try:
            date, src = dt.date.fromisoformat(hd), "header"
        except ValueError:
            pass
    if date is None and kind == "bullet":
        for ln in lines[1:3]:
            m = re.match(r"^\s*\(\s*(\d{1,2})\.(\d{2})(?:\.(\d{4}))?\b", ln)
            if m:
                date, src = _date_from(int(m.group(1)), int(m.group(2)), m.group(3), today), "text"
                break
    if date is None:
        m = _DDMM.search(heading)
        if m:
            date, src = _date_from(int(m.group(1)), int(m.group(2)), m.group(3), today), "heading"
    if date is None:
        src = None
    moved = None
    if sec.get("moved"):
        try:
            moved = dt.date.fromisoformat(sec["moved"])
        except ValueError:
            moved = None
    names = set(_REPNAME.findall(text))
    words = set(_WORD.findall(text))
    idents = {t for t in _IDENT.findall(text) if "_" in t and len(t) >= 6} | set(re.findall(r"([A-Za-z0-9_]+)\.py\b", text))
    uid = hdr.get("id") or (sec["anchor"] if kind != "bullet" else "")
    if not uid:
        uid = ("%s@%d" % (sec["anchor"], seg[0][0])) if sec["anchor"] else "%s:%d" % (fname.replace(".md", ""), seg[0][0])
    return {"file": fname, "line": seg[0][0], "end": seg[-1][0], "kind": kind, "id": uid, "anchor": sec["anchor"], "header": hdr, "heading": heading,
            "date": date, "date_src": src, "moved": moved, "verdict": hdr.get("verdict") or "none", "text": text, "cited": names, "words": words,
            "path_cited": {n for n in names if ("reports/" + n) in text}, "idents": idents,
            "census": hdr.get("task") == "T-506" or "defect exposure" in hdr.get("q", "") or "экспозиция дефекта" in hdr.get("q", "")}


def split_findings(fname: str, text: str, archive: bool, today: dt.date) -> list:
    """Units of one findings file. A '* ' bullet is a unit; in an ARCHIVE part a section (## heading) without bullets, and the prose before the first bullet, are units too
    (older archive parts hold their conclusions as prose; v1 of this instrument never saw them)."""
    secs, cur = [], None
    anchor = moved = ""
    for i, ln in enumerate(text.splitlines(), 1):
        m = _ANCHOR.match(ln)
        if m:
            if cur is not None:
                secs.append(cur)
                cur = None
            anchor = m.group(1)
            mm = re.search(r"moved=(\d{4}-\d{2}-\d{2})", ln)
            moved = mm.group(1) if mm else ""
            continue
        if ln.startswith("<!-- /findings-archive"):
            if cur is not None:
                secs.append(cur)
                cur = None
            anchor = moved = ""
            continue
        if ln.startswith("## ") or ln.startswith("# "):
            if cur is not None:
                secs.append(cur)
            cur = {"title": ln.lstrip("# ").strip(), "lines": [], "anchor": anchor, "moved": moved}
            continue
        if cur is None:
            cur = {"title": "", "lines": [], "anchor": anchor, "moved": moved}
        cur["lines"].append((i, ln))
    if cur is not None:
        secs.append(cur)
    out = []

    def weight(seg):
        return sum(len(ln.strip()) for _no, ln in seg if not ln.lstrip().startswith("<!--"))

    for sec in secs:
        body = sec["lines"]
        starts = [k for k, (_no, ln) in enumerate(body) if ln.startswith("* ")]
        if not starts:
            if archive and weight(body) >= 40:
                out.append(make_unit(fname, "section", sec, body, 0, len(body), today))
            continue
        if archive and starts[0] > 0 and weight(body[: starts[0]]) >= 40:
            out.append(make_unit(fname, "intro", sec, body, 0, starts[0], today))
        for a, b in zip(starts, starts[1:] + [len(body)]):
            out.append(make_unit(fname, "bullet", sec, body, a, b, today))
    return out


def bullet_index(root: str, today: dt.date) -> list:
    out, seen = [], set()
    fresh = os.path.join(root, "docs", "FINDINGS.md")
    parts = [(fresh, False)] + [(p, True) for p in sorted(glob.glob(os.path.join(root, "docs", "findings_archive", "*.md")))]
    for p, archive in parts:
        if not os.path.exists(p) or os.path.basename(p).lower() == "readme.md":
            continue
        for b in split_findings(os.path.basename(p), read_text(p), archive, today):
            key = b["header"].get("id")
            if key:
                if key in seen:
                    continue
                seen.add(key)
            out.append(b)
    return out


# ---------------------------------------------------------------- git facts

def parse_git_log(text: str) -> dict:
    """{path: [(hash, date, subject)]} from `git log --name-only --format=\\x01%h|%ad|%s`."""
    out = collections.defaultdict(list)
    for chunk in text.split("\x01"):
        lines = [x for x in chunk.splitlines() if x.strip()]
        if not lines or "|" not in lines[0]:
            continue
        parts = lines[0].split("|", 2)
        if len(parts) < 3:
            continue
        for path in lines[1:]:
            out[path.strip().replace("\\", "/")].append((parts[0], parts[1], parts[2]))
    return dict(out)


def git_activity(root: str, since: str):
    if not since or not os.path.isdir(os.path.join(root, ".git")):
        return None
    try:
        p = subprocess.run(["git", "-c", "core.quotepath=false", "-C", root, "log", "--since=" + since, "--name-only", "--format=%x01%h|%ad|%s", "--date=short", "--", "scripts", "python_bridge"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    except (OSError, subprocess.SubprocessError):
        return None
    return parse_git_log(p.stdout) if p.returncode == 0 else None


def fix_cutoff(touched: list):
    """The probable fix date of a module: the date of the first commit after the review whose subject reads like a fix (None when there is none or the date is unreadable)."""
    ds = sorted(d for _h, d, s in touched if PROBABLE_FIX_RE.search(s))
    if not ds:
        return None
    try:
        return dt.date.fromisoformat(ds[0])
    except ValueError:
        return None


# ---------------------------------------------------------------- the census

SIZE_RE = re.compile(r"MEASURED|[-+]?\d+(?:\.\d+)?(?:\.\.[-+]?\d+(?:\.\d+)?)?\s?%")


def size_quotes(row: dict) -> list:
    """Windows of the ledger row's own text around a percent or the word MEASURED: the only 'size' the instrument ever prints, with the ledger line."""
    text = " ".join([row["check"], row["verdict"], row["disp"]])
    spans = []
    for m in SIZE_RE.finditer(text):
        a, b = max(0, m.start() - 70), min(len(text), m.end() + 90)
        if spans and a <= spans[-1][1]:
            spans[-1] = (spans[-1][0], b)
        else:
            spans.append((a, b))
    return [cut(text[a:b], 200) for a, b in spans[:2]]


def row_pointers(row: dict) -> list:
    return sorted(set(re.findall(r"\bT-\d{3,4}\.\d+\b", " ".join([row["check"], row["verdict"], row["disp"]]))))


def ledger_lines(row: dict, bullets: list) -> set:
    """Indices of archive units on file lines the ledger row itself points at ('archive 2026-08.md:1344-1362')."""
    out = set()
    text = " ".join([row["desc"], row["check"], row["verdict"], row["disp"]])
    for m in _ARCHREF.finditer(text):
        fname, a = m.group(1), int(m.group(2))
        b = int(m.group(3)) if m.group(3) else a
        for i, u in enumerate(bullets):
            if u["file"] == fname and u["line"] <= b and u["end"] >= a:
                out.add(i)
    return out


def census(root: str, today: dt.date, ledger_rels=None, since=None, use_git=True, git_override=None) -> dict:
    ledgers = ledger_rels if ledger_rels is not None else sorted(rel_of(root, p) for p in glob.glob(os.path.join(root, LEDGER_GLOB)))
    rows, lstats = [], collections.Counter()
    for rel in ledgers:
        r, s = parse_ledger(read_text(os.path.join(root, rel)))
        for x in r:
            x["ledger"] = os.path.basename(rel)
        rows += r
        lstats.update(s)
    ledger_md5 = md5_files([os.path.join(root, r) for r in ledgers]) if ledgers else ""
    if since is None and ledgers:
        first = (read_text(os.path.join(root, ledgers[0])).splitlines() or [""])[0]
        m = re.search(r"(\d{2})\.(\d{2})\.(\d{4})", first)
        since = "%s-%s-%s" % (m.group(3), m.group(2), m.group(1)) if m else ""
    scripts = {rel: read_text(os.path.join(root, rel)) for rel in list_py(root, "scripts")}
    bridge = list_py(root, "python_bridge")
    by_stem = collections.defaultdict(list)
    for rel in list(scripts) + bridge:
        by_stem[os.path.basename(rel)[:-3]].append(rel)
    cache = {}

    def src_of(rel):
        if rel in scripts:
            return scripts[rel]
        if rel not in cache:
            try:
                cache[rel] = read_text(os.path.join(root, rel))
            except OSError:
                cache[rel] = ""
        return cache[rel]

    imports = {rel: import_stems(t) for rel, t in scripts.items()}
    reps = report_index(root)
    bullets = bullet_index(root, today)
    by_id = {b["header"]["id"]: b for b in bullets if b["header"].get("id")}
    by_id.update({b["anchor"]: b for b in bullets if b["anchor"] and b["anchor"] not in by_id})
    # a report is also cited by its STEM without the extension ('T539_dn04_recheck (recount ...)'); only a distinctive stem counts (an underscore, 8+ characters,
    # and not also the name of a script: that one is a script mention, which is the S class)
    script_stems_lower = {st.lower() for st in by_stem}
    stem_index = collections.defaultdict(list)
    for n, r in reps.items():
        stem = n.rsplit(".", 1)[0]
        if not r["census"] and "_" in stem and len(stem) >= 8 and stem.lower() not in script_stems_lower:
            stem_index[stem].append(n)
    cited_by = collections.defaultdict(list)
    for i, b in enumerate(bullets):
        if b["census"]:
            continue
        got = {n for n in b["cited"] if n in reps}
        for w in b["words"] & set(stem_index):
            got.update(stem_index[w])
        for n in got:
            cited_by[n].append(i)
    rep_by_stem = collections.defaultdict(lambda: {"P": set(), "H": set()})
    rep_by_task = collections.defaultdict(set)
    for n, r in reps.items():
        if r["census"]:
            continue
        for s in r["stems"]:
            rep_by_stem[s]["P" if s in r["prod"] else "H"].add(n)
        if r["task"] is not None:
            rep_by_task[r["task"]].add(n)
    git = git_override if git_override is not None else (git_activity(root, since) if use_git else None)
    window_start = today - dt.timedelta(days=WINDOW_DAYS)

    pairs, unmapped = [], []
    for row in rows:
        whole = " ".join([row["desc"], row["check"], row["verdict"], row["disp"]])
        hints = sorted(set(_MARK.findall(whole)))
        units = resolve_modules(row["desc"], row["check"], by_stem, hints, src_of)
        mql = _MQL.findall(row["desc"])
        classes = {module_class(r) for u in units for r in u["rels"]}
        if "engine" in classes:
            unmapped.append((row, "engine", sorted({r for u in units for r in u["rels"]})))
            continue
        mapped = [u for u in units if any(module_class(r) in ("script", "bridge") for r in u["rels"])]
        if not mapped:
            reason = "live" if "live" in classes else ("mql" if mql else "no module named")
            unmapped.append((row, reason, sorted({r for u in units for r in u["rels"]}) or mql))
            continue
        led = ledger_lines(row, bullets)
        rid = row_ids(row)
        for u in mapped:
            rels = [r for r in u["rels"] if module_class(r) in ("script", "bridge")]
            stems = sorted({os.path.basename(r)[:-3] for r in rels})
            markers = sorted({h for h in hints for r in rels if defines(src_of(r), h)})
            imp_all = sorted(r2 for r2, st in imports.items() if r2 not in rels and any(s in st for s in stems))
            if markers:
                pat = re.compile(r"\b(?:%s)\b" % "|".join(re.escape(x) for x in markers))
                imp_used = [r2 for r2 in imp_all if pat.search(scripts[r2])]
            else:
                imp_used = list(imp_all)
            chain = list(rels) + imp_used
            cstems = sorted({os.path.basename(c)[:-3] for c in chain})
            P = set().union(*[rep_by_stem[s]["P"] for s in cstems])
            H = set().union(*[rep_by_stem[s]["H"] for s in cstems]) - P
            nums = {int(mm.group(1)) for s in cstems for mm in [re.match(r"t0*(\d+)_", s)] if mm}
            N = (set().union(*[rep_by_task[k] for k in nums]) - P - H) if nums else set()
            strong = set(led)                                  # tier p: cites a P report, or the ledger row points at the line
            mid, weak = set(), set()
            for n in P:
                strong.update(cited_by.get(n, []))
            for n in H:
                mid.update(cited_by.get(n, []))
            for n in N:
                weak.update(cited_by.get(n, []))
            mid -= strong
            weak -= strong | mid
            named = {i for i, b in enumerate(bullets) if not b["census"] and i not in strong and i not in mid and i not in weak and b["idents"] & set(cstems)}
            exposed = strong | mid | weak
            kinds = collections.Counter(kind_of(bullets[i]["verdict"]) for i in exposed)
            # measured pointers: census-measurement bullets that name THIS defect (the ledger row id next to the review name, or the function + the stem), the known list,
            # and finding ids written in the ledger row itself
            pointers = []
            idpat = re.compile(r"\b(?:%s)\b[^.;\n]{0,60}?%s" % ("|".join(re.escape(x) for x in rid), re.escape(row["report"]))) if rid and row["report"] else None
            for b in bullets:
                if not (b["census"] and b["header"].get("id")):
                    continue
                by_row_id = bool(idpat and idpat.search(b["text"]))
                by_marker = bool(markers) and any(re.search(r"\b%s\b" % re.escape(x), b["text"]) for x in markers) and any(s in b["idents"] for s in stems)
                if by_row_id or by_marker:
                    pointers.append((b["header"]["id"], "census measurement of this defect", True))
            for k_stem, k_mark, k_id, k_note in KNOWN_MEASURED:
                if k_stem in stems and (not k_mark or k_mark in markers):
                    pointers.append((k_id, k_note, k_id in by_id))
            for pid in row_pointers(row):
                pointers.append((pid, "named in the ledger row", pid in by_id))
            seen_p, pointers2 = set(), []
            for pid, note, ok in pointers:
                if pid not in seen_p:
                    seen_p.add(pid)
                    pointers2.append((pid, note, ok))
            touched = []
            if git is not None:
                touched = sorted({c for r in rels for c in git.get(r, [])}, key=lambda t: (t[1], t[0]))
            fixd = fix_cutoff(touched)
            post = sorted(i for i in exposed if fixd and bullets[i]["date"] and bullets[i]["date"] > fixd)
            pairs.append({"row": row, "module": u["label"], "rels": rels, "fix_date": fixd, "post": post, "mclass": "script" if any(module_class(r) == "script" for r in rels) else "bridge",
                          "how": u["how"], "ambiguous": u["ambiguous"], "markers": markers, "imp_all": imp_all, "imp_used": imp_used,
                          "P": sorted(P), "H": sorted(H), "N": sorted(N), "ledger_lines": sorted(led), "strong": sorted(strong), "mid": sorted(mid), "weak": sorted(weak),
                          "named": sorted(named), "kinds": kinds,
                          "recent": sum(1 for i in exposed if bullets[i]["date"] and bullets[i]["date"] >= window_start),
                          "pointers": pointers2, "touched": touched, "sizes": size_quotes(row)})
    for p in pairs:
        p["lines"] = len(p["strong"]) + len(p["mid"]) + len(p["weak"])
        p["live"] = p["lines"] - len(p["post"])
        p["measured"] = any(ok and n != "named in the ledger row" for _i, n, ok in p["pointers"])
        p["probable_fix"] = any(PROBABLE_FIX_RE.search(s) for _h, _d, s in p["touched"])
    pairs.sort(key=sort_key)
    # reverse view: units of the last WINDOW_DAYS days whose date is KNOWN (header, text or heading; the archive transfer date alone does not date a finding)
    rev = collections.defaultdict(dict)
    for p in pairs:
        if p["row"]["decision"] == "refute" or p["row"]["latent"]:
            continue
        for i in p["strong"] + p["mid"] + p["weak"]:
            if i in p["post"]:
                continue
            b = bullets[i]
            if b["date"] and window_start <= b["date"] <= today:
                rev[i][p["row"]["defect"]] = rev[i].get(p["row"]["defect"], False) or (i in p["strong"])
    reverse = sorted(rev.items(), key=lambda kv: (-sum(1 for v in kv[1].values() if v), -len(kv[1]), -bullets[kv[0]]["date"].toordinal(), bullets[kv[0]]["id"]))
    undated = sum(1 for b in bullets if b["date"] is None and not b["census"])
    moved_only = sum(1 for b in bullets if b["date"] is None and b["moved"] and b["moved"] >= window_start and not b["census"])
    return {"root": root, "today": today, "since": since or "", "rows": rows, "lstats": lstats, "ledgers": ledgers, "ledger_md5": ledger_md5, "pairs": pairs,
            "unmapped": unmapped, "reps": reps, "bullets": bullets, "reverse": reverse, "undated": undated, "moved_only": moved_only, "git": git is not None,
            "scripts_n": len(scripts), "bridge_n": len(bridge), "window_start": window_start, "by_id": by_id}


def kind_of(verdict: str) -> str:
    v = KIND_ALIAS.get(verdict, verdict)
    return v if v in KIND_ORDER else "other"


def sort_key(p: dict):
    """More LIVE exposed lines first; ties by the verdict kinds exposed (works, correction, mechanism, fails, ... in that order, more first); then by name."""
    return (-p["live"],) + tuple(-p["kinds"].get(k, 0) for k in KIND_ORDER) + (p["row"]["defect"], p["module"])


def status_tag(p: dict) -> str:
    """The group plus the marks: latent = the ledger itself calls the defect latent (no wrong number today by its reading); ptr = the ledger row names a FINDINGS id."""
    marks = (" latent" if p["row"]["latent"] else "") + (" +ptr" if any(ok and n == "named in the ledger row" for _i, n, ok in p["pointers"]) else "")
    return status_of(p) + marks


def status_of(p: dict) -> str:
    if p["row"]["decision"] != "fix":
        return "UNVERIFIED" if p["row"]["decision"] == "other" else "REFUTED"
    if p["measured"]:
        return "MEASURED"
    if p["touched"]:
        return "TOUCHED"
    return "OPEN"


# ---------------------------------------------------------------- rendering

def kinds_text(c: collections.Counter) -> str:
    return " ".join("%s:%d" % (KIND_SHORT[k], c[k]) for k in KIND_ORDER if c.get(k)) or "-"


def ids_text(bullets, idxs, n):
    out = [bullets[i]["id"] for i in idxs[:n]]
    return "; ".join(out) + (" ... +%d" % (len(idxs) - n) if len(idxs) > n else "")


def render(c: dict, script_md5: str = "", stamp: str = "") -> str:
    rows, pairs, bullets = c["rows"], c["pairs"], c["bullets"]
    st = c["lstats"]
    reps = c["reps"]
    real = [r for r in reps.values() if not r["census"]]        # the census's own output files are not published results (and would change the count on every run)
    n_prod = sum(1 for r in real if r["prod"])
    n_head = sum(1 for r in real if r["stems"] and not r["prod"])
    n_none = len(real) - n_prod - n_head
    n_headers = sum(1 for b in bullets if b["header"])
    kinds_units = collections.Counter(b["kind"] for b in bullets)
    L = []
    L.append("EXPOSURE CENSUS OF PUBLISHED CONCLUSIONS TO CONFIRMED INSTRUMENT DEFECTS (T-506, version 2)")
    L.append("%s: written %s by `python -X utf8 scripts/defect_exposure.py --write %s`; inputs: %s (ledger md5 %s, %d table rows), docs/reports %d files, docs/FINDINGS.md + "
             "docs/findings_archive %d published units (%d bullets, %d archive prose sections, %d intros; %d with a machine header), git log since %s (%s); today %s, script md5 %s"
             % (PROV, stamp or dt.datetime.now().strftime("%d.%m.%Y %H:%M"), REPORT_REL.replace("\\", "/"), ", ".join(os.path.basename(x) for x in c["ledgers"]) or "no ledger",
                (c["ledger_md5"] or "-")[:12], st["rows"], len(real), len(bullets), kinds_units["bullet"], kinds_units["section"], kinds_units["intro"], n_headers,
                c["since"] or "-", "read" if c["git"] else "NOT available", c["today"].isoformat(), (script_md5 or "-")[:12]))
    L.append("")
    L.append("WHAT THE NUMBERS ARE. Every figure below is a CANDIDATE count produced by code from file names, provenance lines and citations; none is a verdict that a published number is wrong.")
    L.append("The verdict (affected / not affected / cannot tell, with a measured number) is the next step of T-506 and is written into FINDINGS; rows already measured by hand are marked MEASURED.")
    L.append("No harm is estimated; a size is quoted only where the ledger row itself gives one (percent or the word MEASURED), with the ledger line.")
    L.append("ГРАНИЦА КОРПУСА: of %d report files %d name a script as producer on the provenance line (kind P), %d more name a script in the first %d lines in another way (kind H: read, or no provenance word); the other %d "
             "are reachable only by the T<number>_ file-name pattern (kind N) or not at all - a report of a defective script that carries no provenance and a foreign file name is invisible to this join."
             % (len(real), n_prod, n_head, HEAD_LINES, n_none))
    L.append("ГРАНИЦА КОРПУСА: chains are ONE level of static imports; a script run by subprocess, a dynamic import by a computed name, or an importer of an importer is not followed. "
             "P is read from the wording of the provenance line, so a producer written in a form the patterns do not know falls into H; N (file-name pattern) only says the task number matches.")
    L.append("ДОЛГ T-506: the affected / not-affected measurement of the rows in the queue below (group OPEN first, then TOUCHED) is not done here; each needs a recompute or a footprint probe like scripts/t506_footprints.py.")
    L.append("")
    # 1. parse
    L.append("1. LEDGER PARSE (nothing typed in: the rows are read from the tables)")
    L.append("   table rows parsed: %d  (per-report tables %d rows, run tables %d rows; %d rows had a pipe inside the last cell and were re-joined)"
             % (st["rows"], st["shape_id"], st["shape_run"], st["rows_with_a_pipe_in_the_last_cell"]))
    L.append("   decision from the verdict cell: fix %d (CONFIRMED...), refute %d (REFUTED), other %d (UNVERIFIED, pending, '-')" % (st["decision_fix"], st["decision_refute"], st["decision_other"]))
    by_dec = collections.Counter()
    pair_rows = collections.defaultdict(set)
    for p in pairs:
        pair_rows[p["row"]["no"]].add(p["module"])
    for r in rows:
        by_dec[(r["decision"], "mapped" if r["no"] in pair_rows else "not mapped")] += 1
    L.append("   rows mapped to at least one script or bridge module: %d (fix %d, other %d, refute %d); rows not mapped (engine / live / MQL / no module named): %d (fix %d, other %d, refute %d)"
             % (len(pair_rows), by_dec[("fix", "mapped")], by_dec[("other", "mapped")], by_dec[("refute", "mapped")], len(c["unmapped"]),
                by_dec[("fix", "not mapped")], by_dec[("other", "not mapped")], by_dec[("refute", "not mapped")]))
    L.append("   (defect row, unit) pairs: %d, of which family units (several files answer to one token, marked *): %d; measured by hand already (pointer verified): %d"
             % (len(pairs), sum(1 for p in pairs if p["ambiguous"]), sum(1 for p in pairs if p["measured"])))
    L.append("")
    # 2. table
    L.append("2. THE SORTED TABLE: defect -> reports -> FINDINGS lines -> verdict kinds exposed  (all %d pairs)" % len(pairs))
    L.append("   sort: LIVE lines descending (live = R minus the lines dated after the probable fix date of the module, see section 5; equal to R where no probable fix exists), then by the kinds exposed in the order")
    L.append("   works, corr, mech, fails, instr, infra, othr, none (more first), then by name.")
    L.append("   rep P/H/N = reports of the chain: P = the provenance line names a chain script as producer, H = a chain script is named in the first %d lines in another way, N = only the T<number>_ file name matches; "
             "chain M/U = importers found / importers kept (those that mention the function the row names, when it names one; one level of imports)" % HEAD_LINES)
    L.append("   a * after the module name = a family: several files answered to the ledger token (a tNNN prefix, or one name in scripts/ and in python_bridge/); the pair covers all of them")
    L.append("   R p/h/n = published lines citing a chain report, by the strongest link: p = a P report or a line the ledger row points at, h = an H report, n = N reports only; S = lines naming a chain script without citing a report; "
             "60d = R lines dated in the last %d days (since %s)" % (WINDOW_DAYS, c["window_start"].isoformat()))
    L.append("   verdict kinds: the header verdict of the exposed lines (negative / refutes counted as fails, positive as works, a bullet without a header as none, an unknown word as othr)")
    L.append("   status: OPEN; TOUCHED = a module changed in git after the review date (read the commit before queueing); MEASURED = a verified FINDINGS pointer exists; UNVERIFIED = the ledger decision is 'other';")
    L.append("           marks: latent = the ledger itself calls the defect latent; +ptr = the ledger row names a FINDINGS id (listed in the detail, not counted as a measurement). R 0 means the join found nothing, not that nothing is exposed.")
    L.append("")
    L.append("%4s %-30s %-27s %-5s %-11s %-9s %-17s %-5s %-4s %-3s %-62s %s" % ("#", "defect (ledger row)", "module", "dec", "rep P/H/N", "chain M/U", "R p/h/n (total)", "live", "S", "60d", "verdict kinds exposed", "status"))
    for k, p in enumerate(pairs, 1):
        L.append("%4d %-30s %-27s %-5s %-11s %-9s %-17s %-5d %-4d %-3d %-62s %s"
                 % (k, cut(p["row"]["defect"], 30), cut(p["module"] + ("*" if p["ambiguous"] else ""), 27), p["row"]["decision"],
                    "%d/%d/%d" % (len(p["P"]), len(p["H"]), len(p["N"])), "%d/%d" % (len(p["imp_all"]), len(p["imp_used"])),
                    "%d/%d/%d (%d)" % (len(p["strong"]), len(p["mid"]), len(p["weak"]), p["lines"]), p["live"], len(p["named"]), p["recent"], cut(kinds_text(p["kinds"]), 62), status_tag(p)))
    L.append("")
    # 3. unmapped
    L.append("3. ROWS NOT MAPPED TO A SCRIPT (%d): their exposure is not a script's" % len(c["unmapped"]))
    L.append("   engine = python_bridge/engine (every report that ran the engine is a candidate; the measured pointers of the row are shown), live = python_bridge/live, mql = logic/framework sources")
    for row, reason, mods in c["unmapped"]:
        ptr = row_pointers(row)
        L.append("   %-34s %-5s %-16s %-16s %s%s" % (cut(row["defect"], 34), row["decision"], reason, cut(",".join(os.path.basename(x) for x in mods), 16), cut(row["desc"] or row["check"], 70),
                                                   ("  pointers: " + ",".join(ptr)) if ptr else ""))
    L.append("")
    # 4. reverse
    top = c["reverse"][:20]
    L.append("4. REVERSE VIEW: the %d most exposed findings dated in the last %d days (of %d dated findings with at least one exposing defect)"
             % (len(top), WINDOW_DAYS, len(c["reverse"])))
    L.append("   %d units carry no date at all and %d more only an archive transfer date inside the window (a transfer date is an upper bound of the finding date, not the date): neither is ranked"
             % (c["undated"] - c["moved_only"], c["moved_only"]))
    L.append("   rows the ledger itself calls LATENT are not counted here (no wrong number today by its reading; they stay in the table); sorted by the number of ledger rows that expose the finding through a p link")
    L.append("   (a P report or a ledger-pointed line), then by all rows; a finding is listed with the ledger rows (not pairs) that expose it;")
    L.append("   * = through a p link; date source: h = machine header, t = date in the text, g = date in the heading")
    for i, rec in top:
        b = bullets[i]
        ds = sorted(rec.items(), key=lambda kv: (not kv[1], kv[0]))
        L.append("   %-12s %s%s %-10s %-34s defects %2d: %s" % (b["id"], b["date"].isoformat(), b["date_src"][0], b["verdict"], cut(b["heading"], 34), len(ds),
                                                             cut("; ".join(("*" if s else "") + d for d, s in ds[:6]) + (" ..." if len(ds) > 6 else ""), 150)))
    L.append("")
    # 5. detail
    L.append("5. DETAIL PER PAIR (the first few exposed lines of each tier; EVERY exposed line of every pair is in the companion file %s)" % REPORT_REL.replace("\\", "/").replace(".txt", "_lines.txt"))
    for k, p in enumerate(pairs, 1):
        row = p["row"]
        L.append("[%d] %s :: %s (%s%s)  decision %s%s  %s:%d" % (k, row["defect"], p["module"], p["mclass"], ", family of %d files" % len(p["rels"]) if p["ambiguous"] else "", row["decision"],
                                                          ", latent" if row["latent"] else "", row["ledger"], row["no"]))
        L.append("    what: %s" % cut(row["desc"] + " | " + row["disp"], 170))
        imp_names = cut(", ".join(os.path.basename(x)[:-3] for x in p["imp_used"][:8]) + (" ..." if len(p["imp_used"]) > 8 else ""), 150) or "-"
        if p["markers"]:
            L.append("    function named by the row: %s; importers %d, of which %d mention it: %s" % (",".join(p["markers"]), len(p["imp_all"]), len(p["imp_used"]), imp_names))
        else:
            L.append("    the row names no function of the module: all %d importers kept: %s" % (len(p["imp_all"]), imp_names))
        L.append("    reports: P %d [%s]  H %d [%s]  N %d [%s]" % (len(p["P"]), cut(", ".join(p["P"][:3]), 90), len(p["H"]), cut(", ".join(p["H"][:3]), 60), len(p["N"]), cut(", ".join(p["N"][:3]), 90)))
        L.append("    published lines: p %d (of which pointed at by the ledger row itself %d) [%s]" % (len(p["strong"]), len(p["ledger_lines"]), cut(ids_text(bullets, p["strong"], 6), 150)))
        L.append("                     h %d [%s]" % (len(p["mid"]), cut(ids_text(bullets, p["mid"], 4), 110)))
        L.append("                     n %d [%s]; S %d [%s]" % (len(p["weak"]), cut(ids_text(bullets, p["weak"], 4), 110), len(p["named"]), cut(ids_text(bullets, p["named"], 3), 70)))
        for pid, note, ok in p["pointers"]:
            L.append("    ALREADY MEASURED (pointer): %s%s - %s" % (pid, "" if ok else " NOT FOUND in FINDINGS or the archive", cut(note, 120)))
        for q in p["sizes"]:
            L.append("    size quoted by the ledger (%s:%d): \"%s\"" % (row["ledger"], row["no"], q))
        if p["fix_date"]:
            L.append("    probable fix date %s (first commit after the review whose subject reads like a fix): %d exposed line(s) are dated after it and are not live; live %d of %d"
                     % (p["fix_date"].isoformat(), len(p["post"]), p["live"], p["lines"]))
        if p["touched"]:
            L.append("    git: %d commit(s) touched the module after the review date%s; newest first:" % (len(p["touched"]), ", a subject reads like a fix" if p["probable_fix"] else ""))
            for h, d, s in list(reversed(p["touched"]))[:3]:
                L.append("      %s %s %s" % (h, d, cut(s, 100)))
        L.append("")
    # 6. queue
    L.append("6. THE SORTED FIX QUEUE (proposal for the duty session; order = section 2: LIVE exposed lines, ties by verdict kinds)")
    flat = [(k, p) for k, p in enumerate(pairs, 1) if p["row"]["decision"] == "fix" and not p["measured"] and p["live"] > 0]
    L.append("   6a. ONE LIST, live lines first: confirmed rows that are not MEASURED and have at least one live exposed line (%d pairs; the status says whether the module was touched since the review)" % len(flat))
    for k, p in flat[:20]:
        L.append("     #%-3d %-30s %-26s live %-4d of %-4d (p %d, h %d, n %d)  %s" % (k, cut(p["row"]["defect"], 30), cut(p["module"], 26), p["live"], p["lines"], len(p["strong"]), len(p["mid"]), len(p["weak"]), status_tag(p)))
    if len(flat) > 20:
        L.append("     ... and %d more in section 2" % (len(flat) - 20))
    L.append("   6b. THE SAME PAIRS BY WHAT TO DO FIRST (A and B are read from the git facts; confirmed rows with no exposed line found are in A, at the bottom of the table):")
    groups = collections.OrderedDict([("OPEN", "A. OPEN: confirmed, module untouched since the review, no measurement pointer - fix with a test red on the old code, then judge the exposed lines"),
                                      ("TOUCHED", "B. TOUCHED: confirmed, a module changed in git after the review date - read the commit (cloud_repro.py or the new test); if it is the fix, the work left is the recompute of the exposed published lines"),
                                      ("MEASURED", "C. MEASURED: a verified FINDINGS pointer exists - read it before anything is queued; it may already be 'not affected' or corrected"),
                                      ("UNVERIFIED", "D. UNVERIFIED rows (decision other): not confirmed by the ledger; verify first")])
    for key, title in groups.items():
        sel = [(k, p) for k, p in enumerate(pairs, 1) if status_of(p) == key]
        L.append("   %s  (%d pairs)" % (title, len(sel)))
        for k, p in sel[:25]:
            L.append("     #%-3d %-30s %-26s live %-4d of %-4d (p %d, h %d, n %d)  kinds %s%s%s" % (k, cut(p["row"]["defect"], 30), cut(p["module"], 26), p["live"], p["lines"], len(p["strong"]), len(p["mid"]),
                                                                                         len(p["weak"]), cut(kinds_text(p["kinds"]), 40), "  [latent]" if p["row"]["latent"] else "",
                                                                                         ("  <- " + ",".join(i for i, n, ok in p["pointers"] if ok and n != "named in the ledger row")) if key == "MEASURED" else ""))
        if len(sel) > 25:
            L.append("     ... and %d more in section 2" % (len(sel) - 25))
        L.append("")
    L.append("7. CALLER (the duty session applies; this instrument does not edit scripts/preflight.py or the skill)")
    L.append("   scripts/preflight.py, next to the other soft audits of the lab tools:")
    L.append("       Check(\"perepis ekspozicii defektov svezha\", PY + [\"scripts/defect_exposure.py\", \"--check\"],")
    L.append("             \"a new confirmed defect in docs/cloud/verdicts_*.md without a census of the published conclusions on it: who not to trust is unknown (T-506)\", soft=True),")
    L.append("   .claude/skills/cloud-task/SKILL.md, section 6, right after the `cloud_tasks.py --accept` line:")
    L.append("       python -X utf8 scripts/defect_exposure.py --write docs/reports/defect_exposure.txt     # then commit the report by pathspec")
    return ascii_math("\n".join(L)) + "\n"


def render_lines(c: dict, script_md5: str = "", stamp: str = "") -> str:
    """The companion of the report: for every pair EVERY exposed published line (tier p / h / n) and every S line, one line each, with file:line, machine id, date and verdict."""
    bullets = c["bullets"]
    L = ["EXPOSED PUBLISHED LINES PER DEFECT PAIR (T-506, companion of %s)" % REPORT_REL.replace("\\", "/"),
         "%s: written %s by `python -X utf8 scripts/defect_exposure.py --write %s`; ledger md5 %s, today %s, git log since %s; script md5 %s; tiers: p = cites a report the provenance line names as made by a chain script "
         "(or the ledger row points at the line), h = cites a report that names a chain script in another way, n = cites only reports of the same task number, S = names a chain script and cites no chain report"
         % (PROV, stamp or dt.datetime.now().strftime("%d.%m.%Y %H:%M"), REPORT_REL.replace("\\", "/"), (c["ledger_md5"] or "-")[:12], c["today"].isoformat(), c["since"] or "-", (script_md5 or "-")[:12]),
         ""]
    for k, p in enumerate(c["pairs"], 1):
        if not (p["lines"] or p["named"]):
            continue
        L.append("[%d] %s :: %s  decision %s  lines %d (p %d, h %d, n %d), live %d, S %d%s" % (k, p["row"]["defect"], p["module"], p["row"]["decision"], p["lines"], len(p["strong"]), len(p["mid"]), len(p["weak"]), p["live"], len(p["named"]),
                                                                                         ("; probable fix date %s, lines marked 'post' are dated after it" % p["fix_date"].isoformat()) if p["fix_date"] else ""))
        for tier, idxs in (("p", p["strong"]), ("h", p["mid"]), ("n", p["weak"]), ("S", p["named"])):
            for i in idxs:
                b = bullets[i]
                L.append("   %s %-24s %-18s %-10s %-10s %-5s %s" % (tier, "%s:%d" % (b["file"], b["line"]), b["id"], b["date"].isoformat() if b["date"] else "-", kind_of(b["verdict"]), "post" if i in p["post"] else "", cut(b["heading"], 80)))
        L.append("")
    return ascii_math("\n".join(L)) + "\n"


# ---------------------------------------------------------------- --check

def check_fresh(root: str, quiet: bool = False) -> int:
    """Fast (no tree scan): the written report must carry the md5 of the CURRENT ledger file(s)."""
    def say(msg):
        if not quiet:
            print("defect_exposure --check: " + msg)

    rel = REPORT_REL.replace("\\", "/")
    ledgers = sorted(glob.glob(os.path.join(root, LEDGER_GLOB)))
    rp = os.path.join(root, REPORT_REL)
    if not ledgers:
        say("no ledger docs/cloud/verdicts_*.md - nothing to census")
        return 0
    if not os.path.exists(rp):
        say("%s is missing; run `python -X utf8 scripts/defect_exposure.py --write %s`" % (rel, rel))
        return 1
    with io.open(rp, encoding="utf-8", errors="replace") as f:
        head = "".join(next(f, "") for _ in range(4))
    m = re.search(r"ledger md5 ([0-9a-f]{12})", head)
    cur = md5_files(ledgers)[:12]
    if not m or m.group(1) != cur:
        say("the ledger changed (report md5 %s, ledger now %s): rerun `python -X utf8 scripts/defect_exposure.py --write %s`" % (m.group(1) if m else "none", cur, rel))
        return 1
    say("the report matches the ledger (md5 %s)" % cur)
    return 0


# ---------------------------------------------------------------- self-test

def _w(root, rel, text):
    p = os.path.join(root, *rel.split("/"))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with io.open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


LEDGER_FIXTURE = """# Local verification, night of 30.09.2026

## rv-a-1 (opus, shared) - 6 HIGH
| id | where | check | verdict | disposition |
|---|---|---|---|---|
| H1 | t100_defective.py:10 | MATCH | CONFIRMED | `flags_for` hard-codes the level; owner T-502 |
| H2 | plain_tool.py:5 | MATCH | CONFIRMED (latent) | resume by name; MEASURED 12% of cells; FINDINGS T-900.1; the old numbers (archive 2026-09.md:9) |
| E1 | tick_core.py `_open` :20, report.py:3 | MATCH | CONFIRMED | engine snapshot loses |npl| in 3 cases |
| L1 | live/driver.py:8 | MATCH | CONFIRMED | live driver |
| M1 | logic/calc/calc_lot.mqh:81 | read | CONFIRMED | mql |
| U1 | lib_mod.py:3 | read | UNVERIFIED | bridge helper |
| R1 | t100_defective.py:3 | none | REFUTED | not a defect |

## Tranche 3
| run | HIGH | check | verdict | disposition |
|---|---|---|---|---|
| rv-b F01 | t400 `reach()` models only tier 1 | MATCH | CONFIRMED (behaviour) | T-502 (use `rank_signal.py`) |
| rv-b F02 | t401 `halves_of`: half income | MATCH | CONFIRMED | same family |
| rv-b F03 | a statement with no module | MATCH | CONFIRMED | none |
| rv-b F04 | `flags_for` again in t100_defective and lib_mod | MATCH | CONFIRMED | after the fix |
| rv-b H5-H6 | clash_tool both ways | MATCH | CONFIRMED | after the fix |

## Not a table
| id | where | check | verdict | disposition |
"""


def self_test() -> int:
    bad = []

    def check(name, cond):
        if not cond:
            bad.append(name)

    # pure helpers
    check("the provenance word is the one in the head of docs/reports/T612_hangfree_rules.txt (spelled by code point)", PROV == "".join(chr(x) for x in (0x41F, 0x420, 0x41E, 0x418, 0x421, 0x425, 0x41E, 0x416, 0x414, 0x415, 0x41D, 0x418, 0x415)))
    check("ascii_math maps the look-alikes by code point", ascii_math(chr(0x2212) + "5 " + chr(0x00D7) + " 2 " + chr(0x2264) + " 3") == "-5 x 2 <= 3")
    check("decision: CONFIRMED is fix, REFUTED is refute, the rest other", [decision_of(x) for x in ("CONFIRMED (latent)", "REFUTED", "UNVERIFIED here", "-", "")] == ["fix", "refute", "other", "other", "other"])
    check("defines sees def, class and a top-level assignment", defines("def f():\n  pass\n", "f") and defines("class K:\n  pass\n", "K") and defines("X = 1\n", "X") and not defines("def fx():\n  pass\n", "f"))
    check("import_stems: static, from, nested, and string imports", import_stems("import a.b\nfrom c import d\ndef f():\n    import e\n    __import__('g')\n") >= {"a", "b", "c", "d", "e", "g"})
    check("import_stems falls back to regex on a syntax error", "zz" in import_stems("import zz\ndef (:\n"))
    check("module_class: script / engine / live / bridge", [module_class(x) for x in ("scripts/a.py", "python_bridge/engine/t.py", "python_bridge/live/d.py", "python_bridge/x.py")] == ["script", "engine", "live", "bridge"])
    g = parse_git_log("\x01abc123|2026-10-01|fix: a | b\nscripts/x.py\npython_bridge/y.py\n\x01def456|2026-10-02|other\nscripts/x.py\n")
    check("parse_git_log: paths with their commits, a pipe inside the subject kept", g["scripts/x.py"] == [("abc123", "2026-10-01", "fix: a | b"), ("def456", "2026-10-02", "other")] and list(g["python_bridge/y.py"]) == [("abc123", "2026-10-01", "fix: a | b")])
    check("fix_cutoff: the EARLIEST fix-like commit date; none or an unreadable date gives None",
          fix_cutoff([("a", "2026-10-05", "fix x"), ("b", "2026-10-03", "add a column"), ("c", "2026-10-04", "fx-money wave")]) == dt.date(2026, 10, 4) and fix_cutoff([("b", "2026-10-03", "add a column")]) is None
          and fix_cutoff([("a", "10/05", "fix x")]) is None)
    check("PROBABLE_FIX_RE reads a fix subject (fix, fx-, dw-, T-520, a Russian word) and not a plain one",
          all(PROBABLE_FIX_RE.search(x) for x in ("fix: a", "fx-money wave", "dw-06 accepted", "T-520 reprints", "исправлено")) and not PROBABLE_FIX_RE.search("add a table column"))
    check("producer_stems: a python command, 'by', a source verb and the first word after the provenance word are producers",
          producer_stems("%s: profile x; python -X utf8 scripts/a_b.py --run" % PROV) == {"a_b"} and producer_stems("%s: scripts/t1.py, now" % PROV) == {"t1"}
          and producer_stems("written by scripts/t2.py") == {"t2"} and producer_stems("%s: x; source scripts/t3.py --report" % PROV) == {"t3"}
          and producer_stems("%s: written by `python scripts/t5.py --a`" % PROV) == {"t5"})
    check("producer_stems: a script that was only READ, or a python_bridge path, is not a producer",
          producer_stems("%s: reading and grep over scripts/t4.py and docs" % PROV) == set() and producer_stems("%s: python_bridge/lib_mod.py is described" % PROV) == set())
    check("kind_of: the older vocabulary is folded (negative -> fails, positive -> works), an unknown word is other, a header-less bullet is none",
          [kind_of(x) for x in ("negative", "refutes", "positive", "works", "inconclusive", "none")] == ["fails", "fails", "works", "works", "other", "none"])
    check("unit_label: one stem, a tNNN family, a mixed collision", unit_label(["scripts/a_b_c.py", "python_bridge/a_b_c.py"]) == "a_b_c" and unit_label(["scripts/t409_a.py", "scripts/t409_b.py"]) == "t409_*(2)" and unit_label(["scripts/x_y.py", "scripts/z_w.py"]) == "x_y+z_w")
    check("_date_from: no year means this year, a future day rolls back a year, a bad date is None", _date_from(5, 3, None, dt.date(2026, 10, 24)) == dt.date(2026, 3, 5) and _date_from(5, 12, None, dt.date(2026, 10, 24)) == dt.date(2025, 12, 5) and _date_from(31, 2, None, dt.date(2026, 10, 24)) is None)

    rows, stats = parse_ledger(LEDGER_FIXTURE)
    check("ledger parse: 12 rows (7 report-shape, 5 run-shape), the unlabeled table is not read", stats["rows"] == 12 and stats["shape_id"] == 7 and stats["shape_run"] == 5)
    check("ledger parse: decisions fix 10 / refute 1 / other 1", (stats["decision_fix"], stats["decision_refute"], stats["decision_other"]) == (10, 1, 1))
    check("ledger parse: a pipe inside the last cell is re-joined", stats["rows_with_a_pipe_in_the_last_cell"] == 1 and any("npl" in r["disp"] and "in 3 cases" in r["disp"] for r in rows))
    check("ledger parse: the defect label of a report-shape row is report + id", rows[0]["defect"] == "rv-a-1 H1" and rows[7]["defect"] == "rv-b F01")
    check("ledger parse: latent flag", rows[1]["latent"] and not rows[0]["latent"])
    check("row_ids: a plain id, a zero-padded id, a range and a list", row_ids(rows[0]) == ["H01", "H1"] and "F1" in row_ids(rows[7]) and "F01" in row_ids(rows[7]) and set(row_ids({"defect": "rv-x H1-H3", "report": "rv-x"})) >= {"H1", "H2", "H3"} and "H4" not in row_ids({"defect": "rv-x H1-H3", "report": "rv-x"}) and "F6" in row_ids({"defect": "rv-x F05, F06", "report": "rv-x"}))
    check("size quote: a percent or MEASURED is quoted, a row without one has none", len(size_quotes(rows[1])) == 1 and "12%" in size_quotes(rows[1])[0] and size_quotes(rows[0]) == [])
    check("row pointers: finding ids named in the row", row_pointers(rows[1]) == ["T-900.1"])

    with tempfile.TemporaryDirectory(prefix="defexp_") as d:
        _w(d, "docs/cloud/verdicts_0930.md", LEDGER_FIXTURE)
        _w(d, "scripts/t100_defective.py", "def flags_for(x):\n    return x\n\ndef other():\n    return 1\n")
        _w(d, "scripts/t200_caller.py", "from t100_defective import flags_for\n")
        _w(d, "scripts/t201_other.py", "import t100_defective\n\ndef g():\n    return t100_defective.other()\n")
        _w(d, "scripts/t300_second.py", "import t200_caller\n")
        _w(d, "scripts/plain_tool.py", "def run():\n    return 1\n")
        _w(d, "scripts/plain_user.py", "import plain_tool\n")
        _w(d, "scripts/t400_dup_a.py", "def reach():\n    return 1\n")
        _w(d, "scripts/t400_dup_b.py", "def reach():\n    return 2\n")
        _w(d, "scripts/t401_half_a.py", "def halves_of():\n    return 1\n")
        _w(d, "scripts/t401_half_b.py", "def reach():\n    return 3\n")
        _w(d, "scripts/rank_signal.py", "def rank():\n    return 0\n")
        _w(d, "scripts/clash_tool.py", "def c():\n    return 0\n")
        _w(d, "python_bridge/clash_tool.py", "def c():\n    return 1\n")
        _w(d, "python_bridge/lib_mod.py", "def flags_for():\n    return 5\n")
        _w(d, "python_bridge/engine/tick_core.py", "def _open():\n    return 1\n")
        _w(d, "python_bridge/report.py", "x = 1\n")
        _w(d, "python_bridge/live/driver.py", "x = 2\n")
        _w(d, "scripts/t500_user.py", "from python_bridge import lib_mod\n")
        _w(d, "docs/reports/T100_a.txt", "title\nname-only report\n")
        _w(d, "docs/reports/T100_c.txt", "T-100 title\n%s: written by `python scripts/t100_defective.py`\n" % PROV)
        _w(d, "docs/reports/T200_b.txt", "title\nnothing\n")
        _w(d, "docs/reports/T100_long_name.txt", "title\nonly cited by its stem\n")
        _w(d, "docs/reports/head_t100.txt", "title\nmade with scripts/t100_defective.py by hand\n")
        _w(d, "docs/reports/deep_mention.txt", "title\n" + "x\n" * 10 + "made with scripts/plain_tool.py on line 12\n")
        _w(d, "docs/reports/prov_tool.txt", "title\n%s: scripts/plain_tool.py, now\n" % PROV)
        _w(d, "docs/reports/head_only.txt", "title\nmade with scripts/plain_tool.py\n")
        _w(d, "docs/reports/read_only.txt", "title\n%s: reading and grep over scripts/plain_tool.py, nothing was run\n" % PROV)
        _w(d, "docs/reports/defect_exposure.txt", "title\n%s: scripts/defect_exposure.py reads scripts/plain_tool.py\n" % PROV)
        _w(d, "docs/reports/lib_report.txt", "title\n%s: python_bridge/lib_mod.py via scripts/t500_user.py\n" % PROV)
        _w(d, "docs/FINDINGS.md",
           "# F\n\n## FRESH\n"
           "* **A STRONG LINE** (docs/reports/T100_c.txt, made by scripts/t100_defective.py)\n"
           "  <!-- f: id=T-100.1; q=a; verdict=works; task=T-100; date=2026-10-20 -->\n  text\n\n"
           "* **A WEAK LINE** cites the bare name T100_a.txt\n"
           "  <!-- f: id=T-100.2; q=b; verdict=fails; task=T-100; date=2026-10-21 -->\n  text\n\n"
           "* **H AND N** cites docs/reports/head_t100.txt and docs/reports/T100_a.txt\n"
           "  <!-- f: id=T-100.4; q=j; verdict=mechanism; task=T-100; date=2026-10-17 -->\n  text\n\n"
           "* **SAME DAY AS THE FIX** cites docs/reports/T100_c.txt\n"
           "  <!-- f: id=T-100.5; q=k; verdict=fails; task=T-100; date=2026-10-19 -->\n  text\n\n"
           "* **BOTH TIERS** cites docs/reports/T100_c.txt and docs/reports/T100_a.txt\n"
           "  <!-- f: id=T-100.3; q=h; verdict=works; task=T-100; date=2026-10-18 -->\n  text\n\n"
           "* **SHORT STEM** the recount T200_b (a short stem, no extension) is not a citation\n"
           "  <!-- f: id=T-331.1; q=t; verdict=fails; task=T-331; date=2026-10-22 -->\n  text\n\n"
           "* **STEM CITATION** the recount T100_long_name (no extension) and a script word t100_defective_x\n"
           "  <!-- f: id=T-330.1; q=s; verdict=fails; task=T-330; date=2026-10-22 -->\n  text\n\n"
           "* **ONLY NAMES THE SCRIPT** t200_caller.py is mentioned\n"
           "  <!-- f: id=T-200.1; q=c; verdict=mechanism; task=T-200; date=2026-10-22 -->\n  text\n\n"
           "* **THE CENSUS MEASUREMENT** docs/reports/T100_c.txt: defect H1 of rv-a-1 measured on t100_defective.py flags_for\n"
           "  <!-- f: id=T-506.9; q=exposure, defect exposure; verdict=mechanism; task=T-506; date=2026-10-23 -->\n  text\n\n"
           "* **PLAIN TOOL PROVENANCE** docs/reports/prov_tool.txt and docs/reports/head_only.txt\n"
           "  <!-- f: id=T-300.1; q=d; verdict=fails; task=T-300; date=2026-10-23 -->\n  text\n\n"
           "* **READS ONLY** docs/reports/read_only.txt\n"
           "  <!-- f: id=T-320.1; q=r; verdict=negative; task=T-320; date=2026-10-22 -->\n  text\n\n"
           "* **A KNOWN POINTER TARGET** about the alfa book\n"
           "  <!-- f: id=T-900.1; q=e; verdict=correction; task=T-900; date=2026-10-19 -->\n  text\n\n"
           "* **LIB REPORT** docs/reports/lib_report.txt\n"
           "  <!-- f: id=T-310.1; q=f; verdict=infra; task=T-310; date=2026-10-24 -->\n  text\n")
        _w(d, "docs/findings_archive/2026-09.md",
           "<!-- findings-archive id=f-00000001 sha1=v bytes=0 moved=2026-09-05 -->\n"
           "## EARLIER SECTION OF 02.09 THE LEDGER DOES NOT POINT AT\n"
           "Prose long enough to count as a published unit, which ends before the line the ledger points at.\n"
           "<!-- /findings-archive id=f-00000001 -->\n\n"
           "<!-- findings-archive id=f-abcdef12 sha1=x bytes=1 moved=2026-10-02 -->\n## OLD\n"
           "* **OLD BULLET WITHOUT A HEADER** docs/reports/T100_c.txt\n  body\n\n"
           "* **OLD DATED** docs/reports/T100_c.txt\n"
           "  <!-- f: id=T-90.1; q=g; verdict=works; task=T-90; date=2026-06-01 -->\n  body\n"
           "<!-- /findings-archive id=f-abcdef12 -->\n\n"
           "<!-- findings-archive id=f-11111111 sha1=y bytes=2 moved=2026-10-20 -->\n"
           "## PROSE SECTION OF 12.10 WITHOUT BULLETS\n\n"
           "Measured with `scripts/plain_tool.py` and written up in docs/reports/prov_tool.txt, which is long enough to count as a published conclusion.\n"
           "<!-- /findings-archive id=f-11111111 -->\n\n"
           "<!-- findings-archive id=f-33333333 sha1=w bytes=4 moved=2026-10-22 -->\n"
           "## INTRO WITH A BULLET 11.10\n\n"
           "An introduction paragraph that is long enough to be counted as a published unit of its own, with no report named.\n\n"
           "* **BULLET AFTER THE INTRO** nothing cited\n"
           "  <!-- f: id=T-340.1; q=i; verdict=works; task=T-340; date=2026-10-22 -->\n  text\n"
           "<!-- /findings-archive id=f-33333333 -->\n\n"
           "<!-- findings-archive id=f-22222222 sha1=z bytes=3 moved=2026-10-21 -->\n"
           "## PROSE WITH ONLY A TRANSFER DATE\n\nThis text names plain_tool as a bare word and nothing dates it, but it is long enough to be a unit.\n"
           "<!-- /findings-archive id=f-22222222 -->\n")
        today = dt.date(2026, 10, 24)
        c = census(d, today, use_git=False)
        by = {(p["row"]["defect"], p["module"]): p for p in c["pairs"]}
        check("census: the ledger date gives the git 'since' date", c["since"] == "2026-09-30")
        check("census: rows 12, and a refuted row stays in the list with its decision", c["lstats"]["rows"] == 12 and ("rv-a-1 R1", "t100_defective") in by and by[("rv-a-1 R1", "t100_defective")]["row"]["decision"] == "refute")
        p = by[("rv-a-1 H1", "t100_defective")]
        check("chain: only the importer that mentions the named function (one level)", [os.path.basename(x) for x in p["imp_used"]] == ["t200_caller.py"] and len(p["imp_all"]) == 2)
        check("chain: an importer of an importer is not followed", "scripts/t300_second.py" not in p["imp_all"])
        check("marker: the function named in backticks and defined in the module", p["markers"] == ["flags_for"])
        check("reports: P by provenance and name pattern kept apart (N excludes the P report)", p["P"] == ["T100_c.txt"] and p["N"] == ["T100_a.txt", "T100_long_name.txt", "T200_b.txt"] and p["H"] == ["head_t100.txt"])
        units = {u["id"]: i for i, u in enumerate(c["bullets"])}
        check("units: bullets, archive prose sections and the headerless bullet get stable ids", all(k in units for k in ("T-100.1", "T-90.1", "f-11111111", "f-22222222")) and any(u["id"].startswith("f-abcdef12@") for u in c["bullets"]))
        check("units: the prose before the first bullet of an archive section is an intro unit, dated by the heading; the bullet after it is its own unit",
              c["bullets"][units["f-33333333"]]["kind"] == "intro" and c["bullets"][units["f-33333333"]]["date"] == dt.date(2026, 10, 11) and c["bullets"][units["T-340.1"]]["kind"] == "bullet"
              and sorted(collections.Counter(u["kind"] for u in c["bullets"]).items()) == [("bullet", 16), ("intro", 1), ("section", 3)])
        check("lines: strong = cites a P report (bullets, a headerless one, the prose section is not here), weak = N only",
              sorted(c["bullets"][i]["id"] for i in p["strong"]) == sorted(["T-100.1", "T-100.3", "T-100.5", "T-90.1"] + [u["id"] for u in c["bullets"] if u["id"].startswith("f-abcdef12@")]) and sorted(c["bullets"][i]["id"] for i in p["weak"]) == ["T-100.2", "T-330.1"])
        check("lines: a bullet that only names the chain script is S, not R", [c["bullets"][i]["id"] for i in p["named"]] == ["T-200.1"] and p["lines"] == 8)
        check("lines: a census measurement bullet is never exposed", all(not c["bullets"][i]["census"] for i in p["strong"] + p["weak"] + p["named"]))
        check("lines: verdict kinds counted from the headers, a headerless archive bullet is 'none'", dict(p["kinds"]) == {"works": 3, "mechanism": 1, "none": 1, "fails": 3})
        check("pointers: the census bullet that names the row id next to the review name and the function is found", ("T-506.9", "census measurement of this defect", True) in p["pointers"])
        check("status: MEASURED for the pair with a verified pointer", status_of(p) == "MEASURED")
        q = by[("rv-a-1 H2", "plain_tool")]
        check("pointers: a census bullet naming only ANOTHER row's id is not attached to this row", all(pid != "T-506.9" for pid, _n, _o in q["pointers"]))
        check("reports: H (head mention, a script only read) and P apart; the census report itself is excluded", q["P"] == ["prov_tool.txt"] and q["H"] == ["head_only.txt", "read_only.txt"] and "defect_exposure.txt" not in q["P"] + q["H"] + q["N"])
        check("lines: a bullet that cites only an H report is tier h (mid), not p; its older 'negative' verdict counts as fails",
              [c["bullets"][i]["id"] for i in q["mid"]] == ["T-320.1"] and q["kinds"]["fails"] >= 1 and "T-320.1" not in [c["bullets"][i]["id"] for i in q["strong"]])
        check("importers of a plain tool (no function named)", q["imp_used"] == ["scripts/plain_user.py"] and q["markers"] == [])
        check("pointers: a T-id named in the ledger row resolves", ("T-900.1", "named in the ledger row", True) in q["pointers"])
        check("size quote travels with the pair", len(q["sizes"]) == 1 and "12%" in q["sizes"][0])
        led_ids = sorted(c["bullets"][i]["id"] for i in q["ledger_lines"])
        check("ledger-pointed lines: 'archive 2026-09.md:9' finds the bullet on that line, not the earlier section, and counts it strong", len(led_ids) == 1 and led_ids[0].startswith("f-abcdef12@") and all(i in q["strong"] for i in q["ledger_lines"]))
        check("prose section: an archive section without bullets is one unit, dated by its heading, cited report makes it strong", "f-11111111" in [c["bullets"][i]["id"] for i in q["strong"]] and c["bullets"][units["f-11111111"]]["date"] == dt.date(2026, 10, 12) and c["bullets"][units["f-11111111"]]["date_src"] == "heading")
        check("prose section: a bare module name in the text is an S mention", "f-22222222" in [c["bullets"][i]["id"] for i in q["named"]] and c["bullets"][units["f-22222222"]]["date"] is None)
        u = by[("rv-a-1 U1", "lib_mod")]
        check("a bridge module gets its script importers and a provenance report of the bridge file", u["mclass"] == "bridge" and u["imp_used"] == ["scripts/t500_user.py"] and u["P"] == ["lib_report.txt"] and status_of(u) == "UNVERIFIED")
        un = {r["defect"]: why for r, why, _m in c["unmapped"]}
        check("engine row is not mapped to scripts (engine wins over report.py in the same cell)", un.get("rv-a-1 E1") == "engine")
        check("live row and mql row and a no-module row are listed apart", un.get("rv-a-1 L1") == "live" and un.get("rv-a-1 M1") == "mql" and un.get("rv-b F03") == "no module named")
        f1 = by.get(("rv-b F01", "t400_*(2)"))
        check("tNNN prefix: an ambiguous t400 is ONE family unit, not two pairs", f1 is not None and f1["ambiguous"] and len(f1["rels"]) == 2 and not any(k[0] == "rv-b F01" and k[1] != "t400_*(2)" for k in by))
        check("tNNN prefix: narrowed by the function that exactly one candidate defines", ("rv-b F02", "t401_half_a") in by and not any(k[0] == "rv-b F02" and k[1] != "t401_half_a" for k in by))
        cl = by.get(("rv-b H5-H6", "clash_tool"))
        check("a name that exists in scripts/ and python_bridge/ is one unit with both files", cl is not None and len(cl["rels"]) == 2 and cl["ambiguous"])
        check("a script named only in the disposition cell is not taken (rank_signal)", not any(k[1] == "rank_signal" for k in by))
        check("function-level filter: lib_mod has the marker named in F04 and its importer does not mention it", ("rv-b F04", "lib_mod") in by and by[("rv-b F04", "lib_mod")]["imp_used"] == [])
        check("sort: the pair with the most exposed lines first, the key puts works before fails on a tie",
              c["pairs"][0]["live"] == max(x["live"] for x in c["pairs"]) and sort_key({"live": 1, "kinds": collections.Counter(works=1), "row": {"defect": "a"}, "module": "m"}) < sort_key({"live": 1, "kinds": collections.Counter(fails=1), "row": {"defect": "a"}, "module": "m"})
              and sort_key({"live": 2, "kinds": collections.Counter(), "row": {"defect": "a"}, "module": "m"}) < sort_key({"live": 1, "kinds": collections.Counter(works=9), "row": {"defect": "a"}, "module": "m"}))
        rv = {c["bullets"][i]["id"]: len(rec) for i, rec in c["reverse"]}
        check("reverse view: dated inside the window only (a June bullet, a transfer-date-only section, the undated one and a section exposed by a latent row only are out)", "T-90.1" not in rv and "f-22222222" not in rv and not any(k.startswith("f-abcdef12@") for k in rv) and "T-100.1" in rv and "f-11111111" not in rv)
        check("reverse view: the finding names the exposing ledger rows", rv["T-100.1"] >= 2)
        check("reverse view: a row the ledger calls latent is not counted (H2 is latent, so T-300.1 and f-11111111 are exposed by no counted row, or by non-latent rows only)",
              all("rv-a-1 H2" not in rec for _i, rec in c["reverse"]))
        check("a report cited by its STEM without the extension counts, a short stem does not", "T-330.1" in [c["bullets"][i]["id"] for i in p["weak"]]
              and "T-330.1" not in [c["bullets"][i]["id"] for i in q["strong"] + q["mid"] + q["weak"]] and "T-331.1" not in [c["bullets"][i]["id"] for i in p["strong"] + p["mid"] + p["weak"]])
        check("a bullet that cites a P report and an N report sits in tier p only, never in both", "T-100.3" in [c["bullets"][i]["id"] for i in p["strong"]] and "T-100.3" not in [c["bullets"][i]["id"] for i in p["weak"]]
              and len(set(p["strong"]) & set(p["weak"])) == 0 and len(set(p["strong"]) & set(p["mid"])) == 0)
        check("a bullet that cites a P report and an H report sits in tier p only", "T-300.1" in [c["bullets"][i]["id"] for i in q["strong"]] and len(set(q["strong"]) & set(q["mid"])) == 0 and len(set(q["mid"]) & set(q["weak"])) == 0)
        check("a bullet that cites an H report and an N report sits in tier h only", [c["bullets"][i]["id"] for i in p["mid"]] == ["T-100.4"] and "T-100.4" not in [c["bullets"][i]["id"] for i in p["weak"]])
        check("a script named on line 12 of a report is outside the first eight lines: neither P nor H", "deep_mention.txt" not in q["P"] + q["H"])
        check("reverse view counts: the units with no date and the ones dated by the transfer alone", c["undated"] == 2 and c["moved_only"] == 2)
        txt = render(c, script_md5="0" * 12, stamp="24.10.2026 00:00")
        check("render: provenance word, ledger md5 and parse counts", txt.splitlines()[1].startswith(PROV + ":") and "ledger md5 " + c["ledger_md5"][:12] in txt and "table rows parsed: 12" in txt and "fix 10 (CONFIRMED...), refute 1 (REFUTED), other 1" in txt)
        check("render: every section and the caller text are there", all(x in txt for x in ("2. THE SORTED TABLE", "3. ROWS NOT MAPPED", "4. REVERSE VIEW", "5. DETAIL PER PAIR", "6. THE SORTED FIX QUEUE", "6a. ONE LIST", "7. CALLER", "--check")))
        i6a, i6b = txt.index("6a. ONE LIST"), txt.index("6b. THE SAME PAIRS")
        check("6a: one list of confirmed, not MEASURED pairs with an exposed line (the measured H1 pair is out, the H2 pair is in)", "rv-a-1 H1" not in txt[i6a:i6b] and "rv-a-1 H2" in txt[i6a:i6b])
        check("render: the queue puts the MEASURED pair in group C and the UNVERIFIED in group D", "C. MEASURED" in txt and "D. UNVERIFIED" in txt and "ALREADY MEASURED (pointer): T-506.9" in txt)
        check("render: only ASCII math, no look-alike glyphs", not any(ord(ch) in (0x2212, 0x00D7, 0x2248, 0x2264, 0x2265, 0x00B1) for ch in txt))
        side = render_lines(c, script_md5="0" * 12, stamp="24.10.2026 00:00")
        sl = side.splitlines()
        h1 = next(i for i, ln in enumerate(sl) if ln.startswith("[") and "rv-a-1 H1 :: t100_defective" in ln)
        block = []
        for ln in sl[h1 + 1:]:
            if not ln.startswith("   "):
                break
            block.append(ln.split())
        check("companion: every exposed line of a pair with its tier, file:line, id, date and verdict",
              [b[0] for b in block].count("p") == 5 and [b[0] for b in block].count("h") == 1 and [b[0] for b in block].count("n") == 2 and [b[0] for b in block].count("S") == 1 and any(b[0] == "p" and b[2] == "T-100.1" and b[3] == "2026-10-20" and b[4] == "works" for b in block))
        check("companion: a pair with exposed lines and no S line is listed", "rv-b F04 :: lib_mod" in side)
        check("companion: a pair with no exposed line and no S mention is left out, the provenance word and ledger md5 are in the head", "rv-a-1 R1" in side and "rv-b F02 :: t401_half_a" not in side and sl[1].startswith(PROV + ":") and c["ledger_md5"][:12] in sl[1])
        # a broken pointer is reported, not hidden
        old = list(KNOWN_MEASURED)
        KNOWN_MEASURED.append(("plain_tool", "", "T-404.4", "a pointer to nothing"))
        c2 = census(d, today, use_git=False)
        q2 = {(p2["row"]["defect"], p2["module"]): p2 for p2 in c2["pairs"]}[("rv-a-1 H2", "plain_tool")]
        KNOWN_MEASURED[:] = old
        check("a pointer that resolves to nothing is flagged NOT FOUND", ("T-404.4", "a pointer to nothing", False) in q2["pointers"] and "NOT FOUND" in render(c2))
        # a probable fix date: lines dated after it are not live and leave the reverse view
        g = {"scripts/t100_defective.py": [("abc1234", "2026-10-19", "fx-money: fix flags_for"), ("def5678", "2026-10-23", "refactor")]}
        c3 = census(d, today, use_git=False, git_override=g)
        p3 = {(x["row"]["defect"], x["module"]): x for x in c3["pairs"]}[("rv-a-1 H1", "t100_defective")]
        post_ids = sorted(c3["bullets"][i]["id"] for i in p3["post"])
        check("probable fix date: the first fix-like commit after the review; lines dated after it are post, older and undated lines stay live",
              p3["fix_date"] == dt.date(2026, 10, 19) and post_ids == ["T-100.1", "T-100.2", "T-330.1"] and p3["live"] == p3["lines"] - 3 and p3["touched"] and status_of(dict(p3, measured=False)) == "TOUCHED")
        rv3 = {c3["bullets"][i]["id"] for i, _rec in c3["reverse"]}
        check("reverse view: a line dated after the probable fix of the module is not exposed by it", "T-100.1" not in rv3 and "T-100.3" in rv3)
        sl3 = render_lines(c3).splitlines()
        check("render: the probable fix date is printed in the detail; the companion marks a line dated after it as post and leaves the older and the same-day lines unmarked",
              "probable fix date 2026-10-19" in render(c3) and any(" post " in ln for ln in sl3 if ln.startswith("   p") and " T-100.1 " in ln)
              and not any(" post " in ln for ln in sl3 if ln.startswith("   p") and (" T-100.3 " in ln or " T-100.5 " in ln)))
        # git facts: a touched module flips OPEN to TOUCHED
        touched = dict(q2, touched=[("abc1234", "2026-10-02", "fx-money: fix a")], pointers=[], measured=False, row=dict(q2["row"], decision="fix", latent=False))
        check("status_tag: latent and +ptr marks", status_tag(dict(touched, pointers=[("T-1.1", "named in the ledger row", True)], row=dict(touched["row"], latent=True))) == "TOUCHED latent +ptr"
              and status_tag(touched) == "TOUCHED" and not dict(touched, pointers=[("T-1.1", "named in the ledger row", True)])["measured"])
        check("a ledger-named pointer alone does not make a pair MEASURED, a census pointer does", not q["measured"] and p["measured"] and any(n == "named in the ledger row" and ok for _i, n, ok in q["pointers"]))
        check("status: OPEN without git facts, TOUCHED with a commit after the review", status_of(dict(touched, touched=[])) == "OPEN" and status_of(touched) == "TOUCHED")
        # --check
        _w(d, REPORT_REL.replace("\\", "/"), render(c))
        check("--check: a fresh report passes", check_fresh(d, quiet=True) == 0)
        _w(d, "docs/cloud/verdicts_0930.md", LEDGER_FIXTURE + "\n## one more\n| id | where | check | verdict | disposition |\n|---|---|---|---|---|\n| H9 | plain_tool.py:1 | x | CONFIRMED | y |\n")
        check("--check: a changed ledger makes the report stale", check_fresh(d, quiet=True) == 1)
        os.remove(os.path.join(d, REPORT_REL))
        check("--check: a missing report is stale", check_fresh(d, quiet=True) == 1)
    if bad:
        print("defect_exposure self-test FAILED:")
        for b in bad:
            print("  - " + b)
        return 1
    print("defect_exposure self-test ok: ledger tables parsed (two shapes, decisions, pipe in a cell, row ids), units resolved (path, stem, tNNN family narrowed by function, name clash), one-level chain with the function filter, "
          "reports P/H/N apart, published lines strong/weak/S incl. archive prose sections and ledger-pointed lines, census products excluded, reverse view window and dates, measured pointers verified, sort key, queue groups, --check")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--write", default="", help="also write the report to this path (relative to the repository)")
    ap.add_argument("--check", action="store_true", help="fast: is the written report current against the ledger md5")
    ap.add_argument("--root", default=ROOT)
    ap.add_argument("--today", default="", help="YYYY-MM-DD (default: the system date)")
    ap.add_argument("--no-git", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.check:
        return check_fresh(a.root)
    today = dt.date.fromisoformat(a.today) if a.today else dt.date.today()
    c = census(a.root, today, use_git=not a.no_git)
    me = md5_files([os.path.abspath(__file__)])
    text = render(c, script_md5=me)
    if a.write:
        out = a.write if os.path.isabs(a.write) else os.path.join(a.root, a.write)
        with io.open(out, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        side = os.path.splitext(out)[0] + "_lines" + os.path.splitext(out)[1]
        with io.open(side, "w", encoding="utf-8", newline="\n") as f:
            f.write(render_lines(c, script_md5=me))
        print("defect_exposure: wrote %s (%d pairs, %d unmapped rows, %d rows, %d published units) and %s" % (out, len(c["pairs"]), len(c["unmapped"]), c["lstats"]["rows"], len(c["bullets"]), side))
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
