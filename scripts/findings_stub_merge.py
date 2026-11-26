#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Merge consecutive same-date stubs of docs/FINDINGS.md into one section (T-538).

WHY. scripts/findings_rotate.py leaves a STUB in docs/FINDINGS.md for every section it moves into docs/findings_archive/:
a heading, a link and one machine record. On 2026-10-03 the 172 pure stubs cost 73961 bytes - 63% of a file whose 120 KB
cap may not be raised (docs/findings_archive/README.md) - and most of that is heading text the archive already holds
verbatim. What has to survive is the machine record, because `findings_rotate.py --verify` finds every moved block by it.

WHAT. Consecutive pure stubs with the SAME transfer date ("ПЕРЕНЕСЕНО В АРХИВ <date>") become ONE section with one line
per block: a short topic title (the original heading cut at --title-chars, default 60) and the block's record, copied
byte-for-byte:

    ## ПЕРЕНЕСЕНО В АРХИВ 2026-10-02, СЛИТО БЛОКОВ: 2

    - TOPIC OF THE FIRST BLOCK <!-- findings-stub id=f-... to=... sha1=... bytes=... -->
    - TOPIC OF THE SECOND BLOCK, cut at a word boundary... <!-- findings-stub id=f-... to=... sha1=... bytes=... -->

CONTRACT (every clause is checked by verify_equivalence, in memory before the write and on disk after it):
  1. every machine record survives once, in the same order, byte-for-byte;
  2. the archive is never opened for writing, and the sha1 of every file in it is compared before and after;
  3. only consecutive pure stubs of one transfer date are merged; every other section - fresh queue, live sections,
     stubs that carry live text beside the record, a lone stub - stays byte-identical;
  4. the file's own line-ending convention is kept (LF or CRLF, never mixed);
  5. nothing is written unless the check is clean; a failed check after the write restores the old bytes.

DESIGN CHOICES (each measured on the real file, numbers in the T-538 report):
  * items start with "- ", NOT "* ": findings.entries_anywhere (used by defect_exposure) reads every "* " line of
    FINDINGS.md as a bullet, and every truncated heading would become a pseudo-bullet of the exposure join;
  * the record sits on the title line: `grep <id>` shows the topic, and a Markdown viewer shows titles only;
  * no per-block link: a link costs ~42 bytes a block (~5.4 KB) and would put the freed space under the 30 KB target;
    the record carries `to=` and `id=`, and the archive README names the lookup (grep the id in the file);
  * the boilerplate tail "(консолидировано ...)" is dropped from titles (derivable from the group date, no topic in it);
    a heading that ends in "(T-531.1)" keeps that note when it is cut (the middle goes), because the task id is the
    project's cross-reference (on 2026-10-03, 22 task ids of the merged headings stood only in that tail);
  * a title is cut at a word boundary, so a task id or a path in it is never split into a false reference, and it never
    keeps a caveat word without a task id or "ГРАНИЦА КОРПУСА" beside it (caveat_audit would call the cut title a
    caveat of unknown kind - CLAUDE.md, "a caveat is the rubbish under the carpet");
  * a lone stub is left alone (folding one saves ~100 bytes and makes a group of one).

    python -X utf8 scripts/findings_stub_merge.py                     # = --plan, a dry run on docs/FINDINGS.md
    python -X utf8 scripts/findings_stub_merge.py --plan --title-chars 0
    python -X utf8 scripts/findings_stub_merge.py --apply
    python -X utf8 scripts/findings_stub_merge.py --check --quiet     # exit 1 while consecutive same-date stubs exist
    python -X utf8 scripts/findings_stub_merge.py --apply --findings COPY/docs/FINDINGS.md --archive-dir COPY/docs/findings_archive
    python -X utf8 scripts/findings_stub_merge.py --self-test

--apply is idempotent: a second run changes nothing, and a stub moved later on the same day is folded into the group above
or below it (the group is re-rendered; stored titles are kept).

GOING FORWARD. findings_rotate.cmd_rotate calls merge_data(only_date=today) on the bytes it is about to write (after
rotate(), before the archive is touched), checked by verify_equivalence; on a refusal the plain stubs stand. A rotation
therefore never leaves two side-by-side stubs of its own day, and it folds ONLY those: older runs wait for an explicit
--apply, so no rotation rewrites history as a side effect. `--check` (one call in scripts/preflight.py) is the net under
hand-edited files.
"""
from __future__ import annotations

import argparse
import collections
import contextlib
import dataclasses
import hashlib
import io
import os
import re
import sys
import tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(_HERE)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import findings_rotate as fr  # noqa: E402  (parse, _RE_STUB, extract_block, _matches ... are reused, not copied)

try:                                        # the caveat rule's own vocabulary; a missing module only switches the guard off
    import caveat_audit as CA               # noqa: E402
except Exception:                           # noqa: BLE001
    CA = None

DEFAULT_FINDINGS = os.path.join(ROOT, "docs", "FINDINGS.md")
DEFAULT_ARCHIVE_DIR = os.path.join(ROOT, "docs", "findings_archive")
DEFAULT_TITLE_CHARS = 60

#: the line findings_rotate._stub writes under the heading of a pure stub
_PURE_LINE = re.compile(
    r"ПЕРЕНЕСЕНО В АРХИВ (?P<date>\d{4}-\d{2}-\d{2}), дословно: \[(?P<text>[^\]]*)\]\((?P<href>[^)\s]*)\)")
#: the heading this tool writes
_MERGED_HEAD = re.compile(r"## ПЕРЕНЕСЕНО В АРХИВ (?P<date>\d{4}-\d{2}-\d{2}), СЛИТО БЛОКОВ: (?P<n>\d+)")
#: procedural tail of a consolidation heading: derivable from the transfer date, carries no topic
_BOILERPLATE = re.compile(r"\s*\(консолидировано[^)]*\)\s*$", re.IGNORECASE)
#: a closing "(T-531.1)"-style note: the task id is the project's cross-reference, so a cut title keeps it
_TASK_TAIL = re.compile(r"^(?P<head>.*?)\s*(?P<tail>\([^()]*\b[TD]-\d{2,4}[^()]*\))$")
_ELLIPSIS = "..."
_MIN_WORD_CUT = 12          # a cut earlier than this inside the first word falls back to a hard cut
_MIN_HEAD_WITH_TAIL = 20    # keep a task tail only when this much of the topic still fits beside it
_SKIP_DIRS = ("docs/reports", "docs/findings_archive", "docs/cloud")


class Refusal(Exception):
    """Input the tool will not touch at all (line endings that cannot be preserved)."""


# ----------------------------------------------------------------- model ----
@dataclasses.dataclass(frozen=True)
class Block:
    record: str                 # `<!-- findings-stub ... -->` exactly as written; never rebuilt from its fields
    id: str
    to: str
    date: str                   # transfer date: the stub's own line, or the heading of its merged section
    head: str | None            # full original heading when the block comes from a pure stub
    title: str | None           # stored title when the block comes from a merged section


@dataclasses.dataclass
class Cls:
    kind: str                   # "pure" | "merged" | "stub_other" | "other"
    date: str | None = None
    blocks: tuple = ()
    reason: str = ""


@dataclasses.dataclass
class Run:
    date: str
    i0: int                     # first and last section index of the run
    i1: int
    n_blocks: int
    before: int
    after: int
    action: str                 # "merge" | "single"


@dataclasses.dataclass
class Plan:
    new: bytes
    nl: bytes
    size_old: int
    sections: list
    classes: list
    runs: list
    refused: list               # [(section index, heading, reason, size)]
    limit: int


def _rid(record: str) -> str:
    m = fr._RE_STUB.search(record)
    return m.group("id") if m else record[:24]


def _records(data: bytes) -> list[str]:
    return [m.group(0) for m in fr._RE_STUB.finditer(data.decode("utf-8", "replace"))]


# ------------------------------------------------------------- titles -------
def _clean(head: str) -> str:
    """Whitespace collapsed, and the two sequences that could swallow a record neutralised; backticks would
    be read by provenance.fresh_findings as report paths, so they become apostrophes."""
    h = " ".join(head.split())
    return h.replace("`", "'").replace("<!--", "<!-").replace("-->", "->")


def _topic(head: str) -> str:
    """The heading as a topic: cleaned, with the procedural '(консолидировано ...)' tail dropped."""
    h = _clean(head)
    return _BOILERPLATE.sub("", h).strip() or h


def _tidy(cand: str) -> str:
    """Drop an unclosed '(' tail and trailing separators before an ellipsis is appended."""
    while cand.count("(") > cand.count(")"):
        cand = cand[: cand.rfind("(")]
    return cand.rstrip(" ,;:-/(")


def _cut(h: str, limit: int) -> str:
    room = limit - len(_ELLIPSIS)
    k = h.rfind(" ", 0, room + 1)
    cand = _tidy(h[:k] if k >= _MIN_WORD_CUT else h[:room])
    return (cand + _ELLIPSIS) if cand else _ELLIPSIS


def _unowned_caveat(title: str) -> int:
    """Index of the first caveat word in `title` when the title names no owner (a task id or ГРАНИЦА КОРПУСА), else -1."""
    if CA is None or CA.FOREVER in title or CA.TASK.search(title):
        return -1
    hits = [title.find(m) for m in CA.MARKERS if m in title]
    return min(hits) if hits else -1


def make_title(head: str, limit: int) -> str:
    """The topic of a block in at most `limit` characters ('' when limit <= 0).

    Three operations, and only these (verify_equivalence re-derives them): the boilerplate tail is dropped; a long
    heading is cut at a word boundary; when it ends in a '(T-...)' note the MIDDLE is cut and the note is kept."""
    if limit <= 0:
        return ""
    h = _topic(head)
    t = None
    if len(h) <= limit:
        t = h
    else:
        m = _TASK_TAIL.match(h)
        if m and len(m.group("tail")) <= limit // 2:
            room = limit - len(m.group("tail")) - 1
            if room >= _MIN_HEAD_WITH_TAIL and m.group("head"):
                t = _cut(m.group("head"), room) + " " + m.group("tail")
        if t is None:
            t = _cut(h, limit)
    p = _unowned_caveat(t)
    if p >= 0:
        cand = _tidy(t[:p])
        t = (cand + _ELLIPSIS) if cand else _ELLIPSIS
    return t


def _title_derives(title: str, head: str) -> bool:
    """True when `title` is what make_title's operations can make of the raw heading (checked from the heading's
    side, so a bug in make_title cannot vouch for itself)."""
    topic = _topic(head)
    body = title[: -len(_ELLIPSIS)] if title.endswith(_ELLIPSIS) else title
    if _clean(head).startswith(body.rstrip()):
        return True
    m = _TASK_TAIL.match(topic)
    if m and title.endswith(m.group("tail")):
        mid = title[: -len(m.group("tail"))].rstrip()
        mid = mid[: -len(_ELLIPSIS)] if mid.endswith(_ELLIPSIS) else mid
        return topic.startswith(mid.rstrip())
    return False


# ------------------------------------------------------ classification ------
def _parse_item(line: str, date: str) -> Block | None:
    """'- title <record>' or '<record>' -> Block; None for anything else."""
    m = fr._RE_STUB.search(line)
    if not m or line[m.end():]:
        return None
    prefix = line[: m.start()]
    if prefix == "":
        title = ""
    elif prefix.startswith("- ") and prefix.endswith(" ") and len(prefix) >= 4:
        title = prefix[2:-1]
    else:
        return None
    return Block(m.group(0), m.group("id"), m.group("to"), date, None, title)


def classify(s: "fr.Section") -> Cls:
    if s.heading is None:
        return Cls("other")
    lines = [ln.decode("utf-8", "replace").rstrip("\r\n") for ln in s.lines]
    if not any(fr._RE_STUB.search(ln) for ln in lines):
        return Cls("other")
    body = [ln for ln in lines if ln.strip()]
    mh = _MERGED_HEAD.fullmatch(lines[0])
    if mh:
        date, n = mh.group("date"), int(mh.group("n"))
        blocks = []
        for ln in body[1:]:
            b = _parse_item(ln, date)
            if b is None:
                return Cls("stub_other", date, (), "a merged section holds a line that is not '- title <record>'")
            blocks.append(b)
        if len(blocks) != n:
            return Cls("stub_other", date, (), f"heading says {n} blocks, the section holds {len(blocks)}")
        return Cls("merged", date, tuple(blocks))
    m1 = _PURE_LINE.fullmatch(body[1]) if len(body) > 1 else None
    m2 = fr._RE_STUB.fullmatch(body[2]) if len(body) > 2 else None
    date = m1.group("date") if m1 else None
    if len(body) != 3:
        extra = len(body) - 3
        why = (f"live text beside the record ({extra} extra non-blank lines)" if extra > 0
               else "fewer than 3 non-blank lines")
        return Cls("stub_other", date, (), why)
    if not (m1 and m2):
        return Cls("stub_other", date, (), "not the shape heading / ПЕРЕНЕСЕНО line / record")
    to, fid = m2.group("to"), m2.group("id")
    if m1.group("text") != to or m1.group("href") != to.split("/", 1)[-1] + "#" + fid:
        return Cls("stub_other", date, (), "the link on the ПЕРЕНЕСЕНО line disagrees with the record")
    return Cls("pure", date, (Block(m2.group(0), fid, to, date, s.heading, None),))


def _mergeable(c: Cls) -> bool:
    return c.kind in ("pure", "merged")


def _check_newlines(data: bytes) -> bytes:
    """The file's line ending - only pure LF or pure CRLF can be preserved."""
    crlf, lf = data.count(b"\r\n"), data.count(b"\n")
    if crlf == 0:
        if b"\r" in data:
            raise Refusal("lone CR characters: the line endings are neither pure LF nor pure CRLF")
        return b"\n"
    if crlf != lf or data.count(b"\r") != crlf:
        raise Refusal("mixed line endings (CRLF beside LF or CR): the convention cannot be preserved")
    return b"\r\n"


# ---------------------------------------------------------------- merge -----
def render_group(date: str, blocks, nl: bytes, limit: int) -> bytes:
    n = nl.decode("ascii")
    out = [f"## ПЕРЕНЕСЕНО В АРХИВ {date}, СЛИТО БЛОКОВ: {len(blocks)}", ""]
    for b in blocks:
        t = b.title if b.title is not None else make_title(b.head or "", limit)
        out.append((f"- {t} " if t else "") + b.record)
    out.append("")
    return "".join(ln + n for ln in out).encode("utf-8")


def plan_merge(data: bytes, limit: int = DEFAULT_TITLE_CHARS, only_date: str | None = None) -> Plan:
    """`only_date` restricts the fold to stubs of that transfer date (what a rotation made today); None folds every date."""
    nl = _check_newlines(data)
    sections = fr.parse(data)
    try:
        fr._verify_conservation(data, sections)
    except SystemExit as exc:               # the parser's own refusal, in this tool's own words
        raise Refusal(str(exc)) from None
    classes = [classify(s) for s in sections]
    runs: list[Run] = []
    parts: list[bytes] = []
    i = 0
    while i < len(sections):
        c = classes[i]
        if not _mergeable(c) or (only_date is not None and c.date != only_date):
            parts.append(sections[i].data)
            i += 1
            continue
        j = i
        while j + 1 < len(sections) and _mergeable(classes[j + 1]) and classes[j + 1].date == c.date:
            j += 1
        blocks = [b for k in range(i, j + 1) for b in classes[k].blocks]
        before = sum(sections[k].size for k in range(i, j + 1))
        if j == i:
            runs.append(Run(c.date, i, j, len(blocks), before, before, "single"))
            parts.append(sections[i].data)
        else:
            # Folding N >= 2 stubs always shrinks the file: a block costs "- " + title + " " + record (title is a prefix of
            # the heading the stub also carries) against the stub's heading, blank lines and ПЕРЕНЕСЕНО line, so each
            # block saves >= ~150 bytes and the group heading is paid once. verify_equivalence still refuses a larger result.
            rendered = render_group(c.date, blocks, nl, limit)
            runs.append(Run(c.date, i, j, len(blocks), before, len(rendered), "merge"))
            parts.append(rendered)
        i = j + 1
    refused = [(k, s.heading or "", classes[k].reason, s.size)
               for k, s in enumerate(sections) if classes[k].kind == "stub_other"]
    return Plan(b"".join(parts), nl, len(data), sections, classes, runs, refused, limit)


def merge_data(data: bytes, limit: int = DEFAULT_TITLE_CHARS, only_date: str | None = None) -> bytes:
    """FINDINGS bytes -> bytes with consecutive same-date stubs folded (the hook findings_rotate.cmd_rotate calls)."""
    return plan_merge(data, limit, only_date).new


def adjacent_runs(data: bytes, limit: int = DEFAULT_TITLE_CHARS, only_date: str | None = None) -> list[Run]:
    """Runs of consecutive same-date stubs that a merge would fold (empty list = the invariant holds)."""
    return [r for r in plan_merge(data, limit, only_date).runs if r.action == "merge"]


# --------------------------------------------------------- verification -----
_STUBS = object()               # skeleton placeholder: "some mergeable stub sections stand here"


def verify_equivalence(old: bytes, new: bytes, limit: int, arch_before: dict, arch_after: dict,
                       only_date: str | None = None) -> list[str]:
    """Problems that make `new` an unlawful rewrite of `old`; [] = lawful. Pure: touches no file.
    `only_date` must be the one the fold was planned with: older runs are then expected to stay as they were."""
    bad: list[str] = []
    try:
        nl_old = _check_newlines(old)
    except Refusal as exc:
        return [f"input: {exc}"]
    try:
        nl_new = _check_newlines(new)
    except Refusal as exc:
        return [f"newline: the result has {exc}"]
    if nl_new != nl_old:
        bad.append(f"newline convention changed: {nl_old!r} -> {nl_new!r}")
    sec_old, sec_new = fr.parse(old), fr.parse(new)
    cls_old, cls_new = [classify(s) for s in sec_old], [classify(s) for s in sec_new]

    rec_old, rec_new = _records(old), _records(new)
    if rec_old != rec_new:
        lost = collections.Counter(rec_old) - collections.Counter(rec_new)
        extra = collections.Counter(rec_new) - collections.Counter(rec_old)
        if lost:
            bad.append("records: lost or altered " + ", ".join(sorted(_rid(r) for r in lost)))
        if extra:
            bad.append("records: unexpected or altered " + ", ".join(sorted(_rid(r) for r in extra)))
        if not lost and not extra:
            bad.append("records: the same records in a different order")

    # independent of classify(): no line of text may vanish or appear except the ones a merge explains (a stub's own
    # heading, its ПЕРЕНЕСЕНО line and its record line go; group headings and item lines come)
    def lines_of(data):
        return collections.Counter(ln.rstrip("\r") for ln in data.decode("utf-8", "replace").split("\n") if ln.strip())

    l_old, l_new = lines_of(old), lines_of(new)
    vanished = [ln for ln in (l_old - l_new)
                if not (ln.startswith("## ") or ln.startswith("ПЕРЕНЕСЕНО В АРХИВ") or fr._RE_STUB.search(ln))]
    appeared = [ln for ln in (l_new - l_old) if not (_MERGED_HEAD.fullmatch(ln) or fr._RE_STUB.search(ln))]
    if vanished:
        bad.append(f"text: {len(vanished)} line(s) vanished, first {vanished[0][:60]!r}")
    if appeared:
        bad.append(f"text: {len(appeared)} line(s) appeared, first {appeared[0][:60]!r}")

    def skeleton(secs, cls):
        out: list = []
        for s, c in zip(secs, cls):
            if _mergeable(c):
                if not out or out[-1] is not _STUBS:
                    out.append(_STUBS)
            else:
                out.append(s.data)
        return out

    if skeleton(sec_old, cls_old) != skeleton(sec_new, cls_new):
        bad.append("sections: a section that is not a mergeable stub was changed, moved, added or lost")

    def dates(cls):
        return {b.record: b.date for c in cls if _mergeable(c) for b in c.blocks}

    d_old, d_new = dates(cls_old), dates(cls_new)
    moved = sorted(_rid(r) for r, d in d_old.items() if r in d_new and d_new[r] != d)
    if moved:
        bad.append("dates: blocks stand under another transfer date: " + ", ".join(moved))

    head_old = {b.record: b.head for c in cls_old if c.kind == "pure" for b in c.blocks}
    for c in cls_new:
        if c.kind != "merged":
            continue
        for b in c.blocks:
            h = head_old.get(b.record)
            if h is None:
                continue
            t = b.title or ""
            if limit <= 0:
                if t:
                    bad.append(f"titles: {b.id} has a title although titles are off")
                continue
            if not t or len(t) > limit:
                bad.append(f"titles: {b.id} title is empty or longer than {limit} characters ({len(t)})")
            elif not _title_derives(t, h):
                bad.append(f"titles: {b.id} title is not made of its heading")

    if len(new) > len(old):
        bad.append(f"size: the result is larger than the input ({len(old)} -> {len(new)})")
    left = adjacent_runs(new, limit, only_date)
    if left:
        bad.append("merge incomplete: consecutive same-date stubs remain (" + ", ".join(
            f"{r.date} x{r.i1 - r.i0 + 1}" for r in left[:5]) + ")")
    if arch_before != arch_after:
        names = sorted(set(arch_before) ^ set(arch_after)
                       | {k for k in arch_before if k in arch_after and arch_before[k] != arch_after[k]})
        bad.append("archive: files changed or appeared or vanished: " + ", ".join(names))
    return bad


def archive_digests(archive_dir: str) -> dict[str, str]:
    """{relative name: sha1} of every file under the archive directory."""
    out: dict[str, str] = {}
    if not os.path.isdir(archive_dir):
        return out
    for base, _dirs, files in os.walk(archive_dir):
        for f in sorted(files):
            p = os.path.join(base, f)
            rel = os.path.relpath(p, archive_dir).replace(os.sep, "/")
            out[rel] = hashlib.sha1(fr._read(p)).hexdigest()
    return out


def verify_receipts(data: bytes, archive_dir: str) -> list[str]:
    """Problems with the receipt of every stub record in `data`, judged the way findings_rotate --verify judges them
    (same extract_block, same line-ending tolerance) but against `archive_dir`, so a temp copy can be checked."""
    cache: dict[str, bytes] = {}
    bad: list[str] = []
    for m in fr._RE_STUB.finditer(data.decode("utf-8", "replace")):
        fid, name = m.group("id"), os.path.basename(m.group("to"))
        if name not in cache:
            p = os.path.join(archive_dir, name)
            cache[name] = fr._read(p) if os.path.isfile(p) else b""
        if not cache[name]:
            bad.append(f"{fid}: archive file {name} is missing or empty")
            continue
        got = fr.extract_block(cache[name], fid)
        if got is None:
            bad.append(f"{fid}: no block with this id in {name}")
        elif not fr._matches(got, m.group("sha1"), int(m.group("bytes"))):
            bad.append(f"{fid}: the block in {name} does not match its receipt")
    return bad


def verify_all(old: bytes, new: bytes, limit: int, archive_dir: str, arch_before: dict) -> list[str]:
    """verify_equivalence plus 'the receipts judge the result exactly as they judged the input'."""
    bad = verify_equivalence(old, new, limit, arch_before, archive_digests(archive_dir))
    r_old, r_new = verify_receipts(old, archive_dir), verify_receipts(new, archive_dir)
    if r_new != r_old:
        bad.append(f"receipts: verdict differs, before {len(r_old)} problem(s), after {len(r_new)}")
    return bad


# ---------------------------------------------------------------- apply -----
def _write_atomic(path: str, data: bytes) -> None:
    tmp = path + ".merge.tmp"
    with open(tmp, "wb") as fh:
        fh.write(data)
    try:
        os.replace(tmp, path)
    except OSError:                         # destination busy: plain overwrite; the check after it still judges the result
        fr._write(path, data)
        with contextlib.suppress(OSError):
            os.remove(tmp)


def apply_merge(findings: str, archive_dir: str, limit: int, out=print) -> int:
    """0 = merged (or nothing to merge), 2 = refused before writing, 3 = the written file failed its check and was restored."""
    old = fr._read(findings)
    before = archive_digests(archive_dir)
    try:
        plan = plan_merge(old, limit)
    except Refusal as exc:
        out(f"REFUSED: {exc}")
        return 2
    bad = verify_all(old, plan.new, limit, archive_dir, before)
    if bad:
        out("REFUSED: the planned result fails its own check, nothing written:")
        for b in bad:
            out("  " + b)
        return 2
    if plan.new == old:
        out("nothing to merge: no two consecutive stubs share a transfer date")
        return 0
    if fr._read(findings) != old:
        out("REFUSED: the file changed while the merge was being planned (another session?), nothing written")
        return 2
    _write_atomic(findings, plan.new)
    on_disk = fr._read(findings)
    bad = verify_all(old, on_disk, limit, archive_dir, before)
    if bad:
        _write_atomic(findings, old)
        out("FAILED AFTER THE WRITE, the old bytes were restored:")
        for b in bad:
            out("  " + b)
        return 3
    merged = [r for r in plan.runs if r.action == "merge"]
    n_rec, n_bad = len(_records(on_disk)), len(verify_receipts(on_disk, archive_dir))
    out(f"merged {sum(r.i1 - r.i0 + 1 for r in merged)} stub sections into {len(merged)} "
        f"({sum(r.n_blocks for r in merged)} blocks)")
    out(f"receipts: {n_rec} records, {n_bad} not found or not matching in the archive "
        f"(before the merge: {len(verify_receipts(old, archive_dir))})")
    out(f"{os.path.basename(findings)}: {len(old)} -> {len(on_disk)} bytes ({len(old) - len(on_disk)} freed); "
        f"archive {len(before)} files, sha1 before == after")
    return 0


# ----------------------------------------------------------------- plan -----
_TOKENS = {
    "task ids": re.compile(r"\b[TD]-\d{2,4}(?:\.\d+)?\b"),
    "paths": re.compile(r"(?:docs|scripts|python_bridge|run_catalog|logs|tests)/[\w./-]+"),
}


def regroup_ceiling(p: Plan) -> int:
    """Size of the file if EVERY stub block stood in one section per date wherever it is now (reorders; NOT done)."""
    by: dict[str, list] = {}
    old_total = 0
    for k, c in enumerate(p.classes):
        if _mergeable(c):
            old_total += p.sections[k].size
            by.setdefault(c.date, []).extend(c.blocks)
    return p.size_old - old_total + sum(len(render_group(d, bl, p.nl, p.limit)) for d, bl in by.items())


def _corpus_files(root: str):
    for rel in ("STATE.md", "LAB_MANUAL.md", "CLAUDE.md", "docs/tasks.yaml"):
        p = os.path.join(root, rel)
        if os.path.isfile(p):
            yield p
    for sub, ext in (("docs", ".md"), ("scripts", ".py"), ("tests", ".py")):
        for dp, dn, fn in os.walk(os.path.join(root, sub)):
            rel_dp = os.path.relpath(dp, root).replace(os.sep, "/")
            dn[:] = [d for d in dn if f"{rel_dp}/{d}" not in _SKIP_DIRS]
            for f in fn:
                if f.endswith(ext) and f not in ("FINDINGS.md", "findings_stub_merge.py"):
                    yield os.path.join(dp, f)


def quoted_elsewhere(heads: list[str], root: str) -> tuple[list[tuple[str, str]], int]:
    """([(heading, file)], files that could not be read) for headings whose first 80 characters appear verbatim in another
    document or script: the one thing a truncated title can break is a reader who greps the full heading in FINDINGS.md."""
    needles: dict[str, str] = {}
    for h in heads:
        n = _topic(h)[:80]
        if len(n) >= 25:
            needles[n] = h
    found: dict[str, str] = {}
    unreadable = 0
    for p in _corpus_files(root):
        try:
            if os.path.getsize(p) > 8 * 1024 * 1024:
                unreadable += 1                     # too large to scan: counted, not silently passed over
                continue
            txt = " ".join(fr._read(p).decode("utf-8", "replace").split())
        except OSError:
            unreadable += 1
            continue
        for n in needles:
            if n not in found and n in txt:
                found[n] = os.path.relpath(p, root).replace(os.sep, "/")
    return [(needles[n], f) for n, f in found.items()], unreadable


def report(data: bytes, findings: str, archive_dir: str, root: str, limit: int, cap_kb: int, out=print) -> int:
    p, p0 = plan_merge(data, limit), plan_merge(data, 0)
    cap = cap_kb * 1024
    digests = archive_digests(archive_dir)
    fp = hashlib.sha1("\n".join(f"{k}:{v}" for k, v in sorted(digests.items())).encode()).hexdigest()[:12]
    stub_secs = [k for k, c in enumerate(p.classes) if c.kind in ("pure", "merged", "stub_other")]
    pure = [k for k, c in enumerate(p.classes) if c.kind == "pure"]
    pure_bytes = sum(p.sections[k].size for k in pure)
    dates = {p.classes[k].date for k in pure}
    runs = p.runs
    merge_runs = [r for r in runs if r.action == "merge"]
    nl_name = "CRLF" if p.nl == b"\r\n" else "LF"
    out("findings_stub_merge --plan  (dry run, nothing is written)")
    out(f"file        : {findings}")
    out(f"size        : {len(data)} bytes, newline {nl_name}, {len(p.sections)} sections, "
        f"cap {cap} bytes, free {cap - len(data)}")
    out(f"archive dir : {archive_dir} ({len(digests)} files, sha1 fingerprint {fp}); this tool never writes there")
    out(f"stub records: {len(_records(data))} in {len(stub_secs)} sections")
    out(f"  pure stubs (mergeable)  : {len(pure)}, {pure_bytes} bytes (avg {pure_bytes // max(1, len(pure))}), "
        f"{len(dates)} transfer dates, {len(runs)} runs of consecutive same-date stubs")
    out(f"  refused (stay byte-identical): {len(p.refused)}")
    for k, head, why, size in p.refused:
        out(f"      section {k:>3}  {size:>6} B  {why}  | {head[:60]}")
    singles = [r for r in runs if r.action == "single"]
    out(f"  runs to merge : {len(merge_runs)} ({sum(r.i1 - r.i0 + 1 for r in merge_runs)} sections, "
        f"{sum(r.n_blocks for r in merge_runs)} blocks)")
    out(f"  runs left     : {len(singles)} lone stubs (nothing to fold, byte-identical)")
    out("")
    out("  date        sections blocks  before ->  after")
    for r in merge_runs:
        out(f"  {r.date}  {r.i1 - r.i0 + 1:>8} {r.n_blocks:>6} {r.before:>7} -> {r.after:>6}")
    by_date: dict[str, list[Run]] = collections.defaultdict(list)
    for r in runs:
        by_date[r.date].append(r)
    split = {d: rs for d, rs in by_date.items() if len(rs) > 1}
    if split:
        out("")
        out(f"  {len(split)} dates stand in several runs (another section or another date sits between; NOT merged):")
        for d, rs in sorted(split.items(), reverse=True)[:12]:
            out(f"    {d}: {sum(r.n_blocks for r in rs)} blocks in {len(rs)} runs "
                f"({', '.join(str(r.n_blocks) for r in rs)})")
        if len(split) > 12:
            out(f"    ... and {len(split) - 12} more dates")
    out("")
    for label, q in ((f"titles {limit} chars", p), ("no titles", p0)):
        out(f"RESULT {label:<15}: {len(data)} -> {len(q.new)} bytes, frees {len(data) - len(q.new)}, "
            f"free under the cap {cap - len(q.new)}")
    out(f"informational    : one section per date wherever the stubs stand (reorders, NOT done) -> "
        f"{regroup_ceiling(p)} bytes, free {cap - regroup_ceiling(p)}")
    stats_heads = [b.head for r in merge_runs for k in range(r.i0, r.i1 + 1) for b in p.classes[k].blocks if b.head]
    titles = [make_title(h, limit) for h in stats_heads]
    if titles and limit > 0:
        cut = [h for h, t in zip(stats_heads, titles) if t != _topic(h)]
        out(f"titles           : {len(titles)} blocks, length min {min(map(len, titles))} / max {max(map(len, titles))} / "
            f"mean {sum(map(len, titles)) / len(titles):.1f} chars; cut {len(cut)}, "
            f"boilerplate tail dropped {sum(1 for h in stats_heads if _BOILERPLATE.search(_clean(h)))}")
        for name, rx in _TOKENS.items():
            lost = sorted({tok for h, t in zip(stats_heads, titles) for tok in set(rx.findall(h)) - set(rx.findall(t))})
            out(f"                   {name} that appear only in the dropped tail of a heading: {len(lost)}"
                + (f" ({', '.join(lost[:8])}{', ...' if len(lost) > 8 else ''})" if lost else "")
                + "  - the full heading stays verbatim in the archive")
        if CA is not None:
            n_cav = sum(1 for h in stats_heads if any(m in h for m in CA.MARKERS))
            out(f"                   headings with a caveat word: {n_cav}; a title never keeps one without its owner")
        quoted, unreadable = quoted_elsewhere(cut, root) if os.path.isdir(root) else ([], 0)
        out(f"                   cut headings quoted verbatim in another document or script: {len(quoted)}"
            f" ({unreadable} files could not be scanned)")
        for h, f in quoted[:6]:
            out(f"                     {f}: {h[:60]}")
    problems = verify_all(data, p.new, limit, archive_dir, digests)
    out("")
    if problems:
        out("SELF-CHECK OF THE PLANNED RESULT: FAILED, --apply would refuse:")
        for b in problems:
            out("  " + b)
        return 2
    out(f"SELF-CHECK OF THE PLANNED RESULT: ok ({len(_records(data))} records byte-identical and in order, receipts judge "
        f"the result as they judge the input, protected sections untouched, archive not written)")
    out("Apply with --apply (on a temp copy first: --findings/--archive-dir).")
    return 0


# ------------------------------------------------------------ self-test -----
def _fixture(nl: bytes):
    """A synthetic FINDINGS and its archive, built by findings_rotate's OWN rotate(), so the stubs are the real thing."""
    n = nl.decode("ascii")

    def live(name: str) -> str:
        return f"## {name}{n}{n}body of {name}, line one.{n}body of {name}, line two.{n}{n}"

    names = {
        "S01": "S01 first topic of the first day (консолидировано по потолку 01.10)",
        "S02": "S02 second topic of the first day",
        "S03": "S03 a long heading that does not fit into sixty characters at all, so it is cut (T-200) (консолидировано 02.10)",
        "S04": "S04" + "x" * 80,
        "S05": "S05 short",
        "S06": "S06 stub that will carry live text",
        "S07": "S07 lone stub between a stub with live text and a live section",
        "S08": "S08 third day first (T-100)",
        "S09": "S09 third day second",
        "S10": "S10 third day third",
    }
    text = (f"# FINDINGS fixture{n}{n}Preamble.{n}{n}## СВЕЖИЕ ВЫВОДЫ, ОДНОЙ СТРОКОЙ{n}* **fresh bullet** (T-001){n}{n}"
            + "".join(live(names[k]) for k in ("S01", "S02", "S03", "S04", "S05", "S06", "S07"))
            + live("BARRIER LIVE")
            + "".join(live(names[k]) for k in ("S08", "S09", "S10"))
            + live("TAIL LIVE"))
    data = text.encode("utf-8")
    arch = fr._ARCHIVE_HEADER.format(stamp="2026-10").replace("\n", n).encode("utf-8")

    def rotate(d: bytes, a: bytes, keys, today: str):
        secs = fr.parse(d)
        chosen = [s for s in secs if s.heading and not s.is_stub and any(s.heading.startswith(names[k]) for k in keys)]
        assert len(chosen) == len(keys), (keys, len(chosen))
        nd, moved = fr.rotate(d, secs, chosen, "docs/findings_archive/2026-10.md", today)
        add = b"".join(nl + f'<a id="{s.fid}"></a>'.encode("utf-8") + nl + blk for s, blk, _, _ in moved)
        return nd, a + add

    for keys, day in ((("S01", "S02"), "2026-10-01"), (("S03", "S04", "S05"), "2026-10-02"), (("S06",), "2026-10-02"),
                      (("S07",), "2026-10-02"), (("S08", "S09"), "2026-10-03"), (("S10",), "2026-10-03")):
        data, arch = rotate(data, arch, keys, day)
    # S06 becomes a stub that carries live text beside its record (the shape of the real 'Живое одной строкой' sections)
    secs = fr.parse(data)
    s06 = [s for s in secs if s.heading and s.heading.startswith(names["S06"])][0]
    data = data.replace(s06.data, s06.data + f"Живое одной строкой: text that must stay.{n}{n}".encode("utf-8"))
    # S04's stub loses the blank line under its heading (the shape of the real 'ВЫВОДЫ СМЕНЫ 25.08' stub)
    s04 = [s for s in fr.parse(data) if s.heading and s.heading.startswith(names["S04"])][0]
    data = data.replace(s04.data, s04.data.replace(n.encode() + n.encode(), n.encode(), 1), 1)
    return data, arch


def _split_sections(data: bytes):
    secs = fr.parse(data)
    return secs, [classify(s) for s in secs]


def _item_lines(text: str, date: str, nl: str):
    """(lines, index of the group heading) of the merged section of `date` in `text` (str with newline `nl`)."""
    lines = text.split(nl)
    k = next(i for i, ln in enumerate(lines) if ln.startswith(f"## ПЕРЕНЕСЕНО В АРХИВ {date}, СЛИТО"))
    return lines, k


def self_test() -> int:
    ok = 0
    killed_n = 0

    def check(cond, msg):
        nonlocal ok
        assert cond, msg
        ok += 1

    # ---- titles
    check(make_title("short heading", 60) == "short heading", "a short heading is kept")
    check(make_title("X (консолидировано по потолку 16.09)", 60) == "X", "the boilerplate tail is dropped")
    check(make_title("keep this (T-531.1)", 60) == "keep this (T-531.1)", "a task id in parentheses is topic, not boilerplate")
    t = make_title("word " * 30, 60)
    check(len(t) <= 60 and t.endswith(_ELLIPSIS) and set(t[:-3].split()) == {"word"}, f"cut at a word boundary: {t!r}")
    t = make_title("A" * 100, 60)
    check(len(t) == 60 and t.endswith(_ELLIPSIS), "one long token is hard-cut at the limit")
    check(make_title("anything", 0) == "" and make_title("anything", -3) == "", "limit 0 means no title")
    check("`" not in make_title("see `docs/reports/T1.txt` here", 60), "backticks are neutralised")
    odd = make_title("a <!-- b --> c", 60)
    check("<!--" not in odd and "-->" not in odd, "comment delimiters are neutralised")
    check(len(make_title("(" + "а" * 70 + ") хвост", 60)) <= 60, "an unclosed paren after the cut never overflows the limit")
    head_t = "ВЫВОДЫ ПРО ДЛИННУЮ ТЕМУ, КОТОРАЯ НЕ ВЛЕЗАЕТ В ШЕСТЬДЕСЯТ ЗНАКОВ НИКАК (T-514.2)"
    tl = make_title(head_t, 60)
    check(len(tl) <= 60 and tl.endswith(" (T-514.2)") and _ELLIPSIS in tl, f"a cut title keeps its closing task note: {tl!r}")
    check(_title_derives(tl, head_t), "the verifier accepts a title cut in the middle with its task note kept")
    check(not _title_derives(tl.replace("ВЫВОДЫ", "ИТОГИ"), head_t), "a title with a foreign middle is not derived")
    check(not _title_derives("совсем другая тема (T-514.2)", head_t), "a foreign topic with the same task note is not derived")
    t3 = make_title("шапка " * 20 + "(ТУРНИР РЫЧАГОВ T-514 и T-516, и ещё очень длинное пояснение, не влезет)", 60)
    check(len(t3) <= 60 and "(" not in t3, f"a task note longer than half the limit is dropped whole, never half-kept: {t3!r}")
    if CA is not None:
        # an owner placed after the cut must not leave a caveat word of unknown kind in the title
        h = "ОСТАТОК МЕЛОК СНИМАЕТ ОГОВОРКУ С ОТСЕЧКИ И ЕЩЁ ДЛИННЫЙ ХВОСТ ПОЯСНЕНИЯ, ПОТОМ T-090"
        t = make_title(h, 60)
        check("ОГОВОРК" not in t and len(t) <= 60, f"a caveat word without its owner is cut away: {t!r}")
        h2 = "ОСТАТОК T-090 СНИМАЕТ ОГОВОРКУ С ОТСЕЧКИ И ЕЩЁ ДЛИННЫЙ ХВОСТ ПОЯСНЕНИЯ, ПОТОМ ДРУГОЕ"
        check("ОГОВОРКУ" in make_title(h2, 60), "a caveat word with its owner inside the title is kept")
        h3 = "ГРАНИЦА КОРПУСА: оговорка, и ещё длинный хвост пояснения, потом другое и третье"
        check("оговорка" in make_title(h3, 60), "ГРАНИЦА КОРПУСА is an owner too")

    # ---- the real code path on both line-ending conventions
    for nl in (b"\n", b"\r\n"):
        tag = "CRLF" if nl == b"\r\n" else "LF"
        n_s = nl.decode("ascii")
        old, arch = _fixture(nl)
        secs0, cls0 = _split_sections(old)
        kinds = collections.Counter(c.kind for c in cls0)
        check(kinds["pure"] == 9 and kinds["stub_other"] == 1, f"{tag}: fixture shape {dict(kinds)}")
        p = plan_merge(old, 60)
        new = p.new
        shape = [(r.date, r.n_blocks, r.action) for r in p.runs]
        check(shape == [("2026-10-01", 2, "merge"), ("2026-10-02", 3, "merge"), ("2026-10-02", 1, "single"),
                        ("2026-10-03", 3, "merge")], f"{tag}: runs {shape}")
        check(len(p.refused) == 1 and "live text" in p.refused[0][2], f"{tag}: the stub with live text is refused: {p.refused}")
        check(_records(new) == _records(old), f"{tag}: records identical and in order")
        check(len(new) < len(old), f"{tag}: the result is smaller")
        # a rotation folds only its own day: the 10-03 stubs and nothing older, and the later full fold completes the job
        scoped = merge_data(old, 60, only_date="2026-10-03")
        kinds_s = collections.Counter(c.kind for c in _split_sections(scoped)[1])
        check(kinds_s["merged"] == 1 and kinds_s["pure"] == 6, f"{tag}: a scoped fold touches only its own date: {dict(kinds_s)}")
        check(verify_equivalence(old, scoped, 60, {}, {}, only_date="2026-10-03") == [], f"{tag}: the scoped fold passes its own check")
        check(any("incomplete" in q for q in verify_equivalence(old, scoped, 60, {}, {})),
              f"{tag}: an unscoped check sees the older runs left unfolded")
        check(merge_data(scoped) == new, f"{tag}: a scoped fold followed by the full fold equals the full fold")
        s_new, c_new = _split_sections(new)
        check([c.kind for c in c_new].count("merged") == 3, f"{tag}: three merged sections")
        lone = [s for s, c in zip(secs0, cls0) if c.kind == "pure" and c.blocks[0].head.startswith("S07")][0]
        check(lone.data in new, f"{tag}: a lone stub is byte-identical in the result")
        for s, c in zip(secs0, cls0):
            if c.kind in ("other", "stub_other"):
                check(s.data in new, f"{tag}: protected section {(s.heading or '')[:20]!r} is byte-identical")
        txt = new.decode("utf-8")
        check((txt.count("\n") == txt.count("\r\n")) if nl == b"\r\n" else ("\r" not in txt),
              f"{tag}: the line-ending convention is kept")

        with tempfile.TemporaryDirectory() as tmp:
            adir = os.path.join(tmp, "docs", "findings_archive")
            os.makedirs(adir)
            apath = os.path.join(adir, "2026-10.md")
            fpath = os.path.join(tmp, "docs", "FINDINGS.md")
            fr._write(apath, arch)
            fr._write(fpath, old)
            d_arch = archive_digests(adir)
            check(set(d_arch) == {"2026-10.md"} and all(len(v) == 40 for v in d_arch.values()),
                  f"{tag}: archive digests cover the archive files: {d_arch}")
            check(verify_receipts(old, adir) == [], f"{tag}: the fixture's receipts are sound")
            # a damaged archive block is seen by the receipts (one character of a block body changed)
            fr._write(apath, arch.replace(b"body of S05 short, line one.", b"body of S05 short, line ONE.", 1))
            got = verify_receipts(old, adir)
            check(len(got) == 1 and "does not match" in got[0], f"{tag}: a damaged archive block is reported: {got}")
            fr._write(apath, arch[: arch.index(b"<!-- findings-archive")])
            check(len(verify_receipts(old, adir)) == len(_records(old)) == 10,
                  f"{tag}: an archive without blocks fails every receipt")
            fr._write(apath, arch)
            probs = verify_all(old, new, 60, adir, d_arch)
            check(probs == [], f"{tag}: the real merge passes its own check: {probs}")

            # the OFFICIAL verification and the CLI on the temp tree, before and after
            saved = (fr.ROOT, fr.FINDINGS)
            sink = io.StringIO()
            try:
                fr.ROOT, fr.FINDINGS = tmp, fpath
                with contextlib.redirect_stdout(sink):
                    rc_before = fr.cmd_verify(quiet=True)
                    rc_chk0 = main(["--check", "--findings", fpath, "--archive-dir", adir, "--quiet"])
                    rc_plan = main(["--plan", "--findings", fpath, "--archive-dir", adir, "--root", tmp])
                    plan_wrote = fr._read(fpath) != old
                    rc_apply = main(["--apply", "--findings", fpath, "--archive-dir", adir])
                    after_apply = fr._read(fpath)
                    rc_apply2 = main(["--apply", "--findings", fpath, "--archive-dir", adir])
                    rc_chk1 = main(["--check", "--findings", fpath, "--archive-dir", adir, "--quiet"])
                    rc_after = fr.cmd_verify(quiet=True)
            finally:
                fr.ROOT, fr.FINDINGS = saved
            check(rc_before == 0 and rc_after == 0, f"{tag}: findings_rotate --verify {rc_before} before, {rc_after} after")
            check(rc_chk0 == 1 and rc_chk1 == 0, f"{tag}: --check is red before the merge and green after ({rc_chk0}, {rc_chk1})")
            check(rc_plan == 0 and not plan_wrote, f"{tag}: --plan is sound and writes nothing")
            check(rc_apply == 0 and after_apply == new, f"{tag}: --apply writes exactly the planned bytes")
            check(rc_apply2 == 0 and fr._read(fpath) == after_apply, f"{tag}: a second --apply changes nothing")
            check(archive_digests(adir) == d_arch, f"{tag}: the archive is byte-identical after --apply")
            check(merge_data(new) == new, f"{tag}: merge_data is idempotent")

            # a stub moved later on the same day is folded into the group beside it, stored titles are kept
            secs_new = fr.parse(new)
            tail = [s for s in secs_new if s.heading == "TAIL LIVE"][0]
            nd, moved = fr.rotate(new, secs_new, [tail], "docs/findings_archive/2026-10.md", "2026-10-03")
            add = b"".join(nl + f'<a id="{s.fid}"></a>'.encode("utf-8") + nl + blk for s, blk, _, _ in moved)
            fr._write(apath, arch + add)
            d2 = archive_digests(adir)
            grown = merge_data(nd)
            g = [c for c in _split_sections(grown)[1] if c.kind == "merged" and c.date == "2026-10-03"]
            check(len(g) == 1 and len(g[0].blocks) == 4, f"{tag}: a late same-day stub joins its group ({[len(c.blocks) for c in g]})")
            before_titles = [b.title for c in c_new if c.kind == "merged" and c.date == "2026-10-03" for b in c.blocks]
            check([b.title for b in g[0].blocks[:3]] == before_titles, f"{tag}: stored titles are kept when a group grows")
            probs = verify_all(nd, grown, 60, adir, d2)
            check(probs == [], f"{tag}: the extended group passes the check: {probs}")
            check(merge_data(grown) == grown, f"{tag}: the extended group is stable")
            fr._write(apath, arch)

            # fail closed: a planner that loses a record must not reach the file
            fr._write(fpath, old)
            real_plan = plan_merge

            def sabotaged(data, limit=60, only_date=None):
                pl = real_plan(data, limit, only_date)
                pl.new = pl.new.replace(_records(old)[0].encode("utf-8"), b"", 1)
                return pl
            try:
                globals()["plan_merge"] = sabotaged
                with contextlib.redirect_stdout(io.StringIO()):
                    rc_bad = apply_merge(fpath, adir, 60)
            finally:
                globals()["plan_merge"] = real_plan
            check(rc_bad == 2 and fr._read(fpath) == old, f"{tag}: a result that loses a record is refused, nothing is written")

            # a concurrent writer: the file changes between planning and writing -> refuse, keep the other writer's bytes
            theirs = old + b"concurrent edit" + nl

            def racing(data, limit=60, only_date=None):
                pl = real_plan(data, limit, only_date)
                fr._write(fpath, theirs)
                return pl
            try:
                globals()["plan_merge"] = racing
                with contextlib.redirect_stdout(io.StringIO()):
                    rc_race = apply_merge(fpath, adir, 60)
            finally:
                globals()["plan_merge"] = real_plan
            check(rc_race == 2 and fr._read(fpath) == theirs, f"{tag}: a file that changed while planning is not overwritten")
            fr._write(fpath, old)

            # a stub whose link disagrees with its record is never rewritten
            fid0 = cls0[[k for k, c in enumerate(cls0) if c.kind == "pure"][0]].blocks[0].id
            bad_link = plan_merge(old.replace(("#" + fid0).encode("ascii"), b"#f-ffffffff", 1), 60)
            check(any("link" in why for _k, _h, why, _s in bad_link.refused) and len(bad_link.refused) == 2,
                  f"{tag}: an inconsistent link is refused: {bad_link.refused}")

            # fail closed after the write: an archive that drifts during --apply restores the old bytes
            real_digests = archive_digests
            calls = {"n": 0}

            def drifting(adir_):
                calls["n"] += 1
                d = real_digests(adir_)
                if calls["n"] >= 3:
                    d["2026-10.md"] = "0" * 40
                return d
            try:
                globals()["archive_digests"] = drifting
                with contextlib.redirect_stdout(io.StringIO()):
                    rc_drift = apply_merge(fpath, adir, 60)
            finally:
                globals()["archive_digests"] = real_digests
            check(rc_drift == 3 and fr._read(fpath) == old, f"{tag}: a failed post-write check restores the old bytes (rc {rc_drift})")

        # ---- mutants: each must be killed by verify_equivalence, and for the stated reason
        recs = _records(new)

        def killed(name, mutant: bytes, word: str, arch_after=None):
            nonlocal killed_n
            got = verify_equivalence(old, mutant, 60, d_arch, d_arch if arch_after is None else arch_after)
            check(got and any(word in q for q in got), f"{tag}: mutant '{name}' is NOT killed (wanted '{word}'): {got}")
            killed_n += 1

        # a) a machine record dropped, its title line kept
        killed("record dropped", txt.replace(recs[2], "", 1).encode("utf-8"), "records")
        # b) one hex digit of a sha1 altered
        r = recs[3]
        i = r.index("sha1=") + 5
        killed("sha1 altered", txt.replace(r, r[:i] + ("0" if r[i] != "0" else "1") + r[i + 1:], 1).encode("utf-8"), "records")
        # c) a stub of another date folded into a group: the first item of the 10-02 group moves up into the 10-01 group
        #    (global order unchanged, both counts honest, so only the date check can notice)
        lines, ka = _item_lines(txt, "2026-10-01", n_s)
        kb = next(k for k, ln in enumerate(lines) if ln.startswith("## ПЕРЕНЕСЕНО В АРХИВ 2026-10-02, СЛИТО"))
        mutated = lines[:kb - 1] + [lines[kb + 2]] + lines[kb - 1:kb + 2] + lines[kb + 3:]
        mutated[ka] = mutated[ka].replace("БЛОКОВ: 2", "БЛОКОВ: 3")
        mutated[kb + 1] = mutated[kb + 1].replace("БЛОКОВ: 3", "БЛОКОВ: 2")
        killed("different dates merged", n_s.join(mutated).encode("utf-8"), "dates")
        # c2) a date-blind merge: S01..S05 folded into one group under the first date
        pure_idx = [k for k, c in enumerate(cls0) if c.kind == "pure"][:5]
        blind_blocks = [b for k in pure_idx for b in cls0[k].blocks]
        parts = []
        for k, s in enumerate(secs0):
            if k == pure_idx[0]:
                parts.append(render_group("2026-10-01", blind_blocks, nl, 60))
            elif k not in pure_idx:
                parts.append(s.data)
        killed("date-blind merge", b"".join(parts), "dates")
        # d) a whole block lost (line and record), the heading count kept honest
        lines, kb = _item_lines(txt, "2026-10-02", n_s)
        mutated = list(lines)
        del mutated[kb + 3]
        mutated[kb] = mutated[kb].replace("БЛОКОВ: 3", "БЛОКОВ: 2")
        killed("block lost", n_s.join(mutated).encode("utf-8"), "records")
        # e) the archive changes while the merge runs
        killed("archive file changed", new, "archive", arch_after={**d_arch, "2026-10.md": hashlib.sha1(b"x").hexdigest()})
        killed("archive file added", new, "archive", arch_after={**d_arch, "extra.md": "1" * 40})
        killed("archive file vanished", new, "archive", arch_after={})
        # f) a section that is not a stub changes or goes
        killed("live text beside a record lost", txt.replace("Живое одной строкой: text that must stay." + n_s, "", 1).encode("utf-8"),
               "text")
        killed("text invented", txt.replace("Preamble.", "Preamble. And a new line." + n_s + "Preamble.", 1).encode("utf-8"), "text")
        killed("non-stub section changed", txt.replace("Preamble.", "Preamble!", 1).encode("utf-8"), "sections")
        killed("non-stub section renamed", txt.replace("## TAIL LIVE", "## TAIL", 1).encode("utf-8"), "sections")
        # g) the wrong line-ending convention
        wrong = []
        for s in fr.parse(new):
            d = s.data
            if classify(s).kind == "merged":
                d = d.replace(b"\r\n", b"\n") if nl == b"\r\n" else d.replace(b"\n", b"\r\n")
            wrong.append(d)
        killed("wrong newline in the merged sections", b"".join(wrong), "newline")
        killed("whole file in the other convention",
               new.replace(b"\r\n", b"\n") if nl == b"\r\n" else new.replace(b"\n", b"\r\n"), "newline")
        # h) records reordered inside a group
        lines, kb = _item_lines(txt, "2026-10-02", n_s)
        mutated = list(lines)
        mutated[kb + 2], mutated[kb + 3] = mutated[kb + 3], mutated[kb + 2]
        killed("records reordered", n_s.join(mutated).encode("utf-8"), "records")
        # i) a title longer than the limit
        lines, kb = _item_lines(txt, "2026-10-02", n_s)
        mutated = list(lines)
        mutated[kb + 2] = mutated[kb + 2].replace("- ", "- " + "z" * 80 + " ", 1)
        killed("title too long", n_s.join(mutated).encode("utf-8"), "titles")
        # i1) a title that is a lawful prefix of its heading but was never cut (83 characters against a limit of 60)
        killed("title never cut", txt.replace("S04" + "x" * 54 + _ELLIPSIS, "S04" + "x" * 80, 1).encode("utf-8"), "titles")
        # i2) a title that is not made of the heading it stands for
        lines, kb = _item_lines(txt, "2026-10-02", n_s)
        mutated = list(lines)
        mutated[kb + 2] = "- invented topic that no heading ever had " + mutated[kb + 2][mutated[kb + 2].index("<!--"):]
        killed("title not made of its heading", n_s.join(mutated).encode("utf-8"), "titles")
        # i3) the task note the title was supposed to keep is gone (S03 is cut and ends in '(T-200)')
        lines, kb = _item_lines(txt, "2026-10-02", n_s)
        check(any(ln.startswith("- ") and "(T-200)" in ln.split("<!--")[0] for ln in lines[kb:kb + 6]),
              f"{tag}: the cut S03 title keeps its '(T-200)' note")
        # i4) the result is larger than the input (trailing blank lines pad it)
        killed("result larger than the input", new + nl * (len(old) - len(new) + 10), "size")
        # j) the heading lies about the block count
        killed("count lies", txt.replace("СЛИТО БЛОКОВ: 3", "СЛИТО БЛОКОВ: 4", 1).encode("utf-8"), "sections")
        # k) not merging at all is not an acceptable merge
        got = verify_equivalence(old, old, 60, d_arch, d_arch)
        check(any("incomplete" in q for q in got), f"{tag}: an unmerged result is not accepted: {got}")
        killed_n += 1
        # and the positive control: merged -> merged is lawful
        check(verify_equivalence(new, new, 60, d_arch, d_arch) == [], f"{tag}: merged -> merged is lawful")

    # ---- the shape of one item line
    rec = _records(_fixture(b"\n")[0])[0]
    got = _parse_item("- topic " + rec, "2026-10-01")
    check(got is not None and got.title == "topic" and got.record == rec, "an item line parses to its title and record")
    got = _parse_item(rec, "2026-10-01")
    check(got is not None and got.title == "", "a title-less item is the record alone")
    check(_parse_item("- topic " + rec + " junk", "2026-10-01") is None, "anything after the record is refused")
    check(_parse_item("topic " + rec, "2026-10-01") is None, "a title without the '- ' marker is refused")
    check(_parse_item("- topic", "2026-10-01") is None, "a line without a record is refused")

    # ---- input the tool refuses to touch, and files with nothing to do
    for odd, why in ((b"# a\r\n\r\nb\n", "mixed line endings"), (b"# a\rb\n", "a lone CR")):
        try:
            plan_merge(odd)
            check(False, f"{why} must be refused")
        except Refusal:
            check(True, "")
    check(plan_merge(b"# x\n\n## y\n\nz\n").new == b"# x\n\n## y\n\nz\n", "a file without stubs is untouched")
    for bad_limit in ("7", "500", "-1"):
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                main(["--check", "--title-chars", bad_limit])
            check(False, f"--title-chars {bad_limit} must be refused")
        except SystemExit as exc:
            check(exc.code == 2, f"--title-chars {bad_limit} is a usage error")

    # ---- the quoted-elsewhere scan finds a verbatim quote and only that
    with tempfile.TemporaryDirectory() as tmp:
        os.makedirs(os.path.join(tmp, "docs"))
        fr._write(os.path.join(tmp, "docs", "note.md"),
                  "see the section ВЫВОДЫ ПРО ЧТО-ТО ДЛИННОЕ И ВАЖНОЕ ДЛЯ ВСЕХ  here".encode("utf-8"))
        hit, skipped = quoted_elsewhere(["ВЫВОДЫ ПРО ЧТО-ТО ДЛИННОЕ И ВАЖНОЕ ДЛЯ ВСЕХ (консолидировано 01.10)",
                                         "ДРУГОЙ ЗАГОЛОВОК, КОТОРОГО НИГДЕ НЕТ ВОВСЕ"], tmp)
        check(len(hit) == 1 and hit[0][1] == "docs/note.md" and skipped == 0, f"quoted_elsewhere finds the quote and only it: {hit}")
    print(f"self-test: OK ({ok} checks; titles, merge on LF and CRLF, idempotence, a late same-day stub, fail-closed "
          f"apply, official findings_rotate verify before/after, {killed_n} mutant runs killed)")
    return 0


# ------------------------------------------------------------------ cli -----
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--findings", default=DEFAULT_FINDINGS, help="FINDINGS file to read and (with --apply) rewrite")
    ap.add_argument("--archive-dir", default=DEFAULT_ARCHIVE_DIR, help="directory of the archive files (read only)")
    ap.add_argument("--root", default=ROOT, help="repository root scanned by --plan for quotes of cut headings")
    ap.add_argument("--title-chars", type=int, default=DEFAULT_TITLE_CHARS,
                    help=f"longest topic title in characters, 0 = no titles (default {DEFAULT_TITLE_CHARS})")
    ap.add_argument("--cap-kb", type=int, default=120, help="size cap quoted by --plan (preflight SIZE_CAPS_KB)")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--plan", action="store_true", help="dry run and report (the default)")
    g.add_argument("--apply", action="store_true", help="merge and write, with the check before and after")
    g.add_argument("--check", action="store_true", help="exit 1 while consecutive same-date stubs are not merged")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("--quiet", action="store_true", help="with --check: print only a failure")
    a = ap.parse_args(argv)
    with contextlib.suppress(AttributeError, ValueError):       # a redirected stdout may not be reconfigurable
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if a.self_test:
        return self_test()
    if a.title_chars != 0 and not 20 <= a.title_chars <= 200:
        ap.error("--title-chars must be 0 (no titles) or between 20 and 200 (a shorter title cannot hold its own ellipsis)")
    if a.apply:
        return apply_merge(a.findings, a.archive_dir, a.title_chars)
    data = fr._read(a.findings)
    if a.check:
        try:
            runs = adjacent_runs(data, a.title_chars)
        except Refusal as exc:
            print(f"{a.findings}: {exc}")
            return 1
        if runs:
            print(f"{a.findings}: {len(runs)} runs of consecutive same-date stubs are not merged "
                  f"({sum(r.i1 - r.i0 + 1 for r in runs)} sections): "
                  + ", ".join(f"{r.date} x{r.i1 - r.i0 + 1}" for r in runs[:8]) + (", ..." if len(runs) > 8 else ""))
            print("fix: python -X utf8 scripts/findings_stub_merge.py --apply")
            return 1
        if not a.quiet:
            print("ok: no two consecutive stubs share a transfer date")
        return 0
    try:
        return report(data, a.findings, a.archive_dir, a.root, a.title_chars, a.cap_kb)
    except Refusal as exc:
        print(f"REFUSED: {exc}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
