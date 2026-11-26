# -*- coding: utf-8 -*-
"""The `review:ok` valve, and the price of having one (T-053).

run_catalog/ lives under .gitignore and is swept on a schedule, so any
reference to it from a document is PERISHABLE - five of FINDINGS' own
references had already died when this was written. The numbers survive
(they are written into the text beside the link), so the conclusions are
intact; what is lost is the ability to re-check them.

Deleting the dead path would be the worst repair: then nobody knows even
WHERE the evidence used to be. So the path stays, marked "УЛИКА УТРАЧЕНА"
with the valve, and the checker stops shouting about something a human has
already declared out loud.

The valve can also silence a REAL broken reference. That is the honest
cost, it is a deliberate human act, and it is visible in the diff - the
same bargain scripts/review.py already makes with the same marker. These
tests pin both halves: it excuses what is marked, and it still catches
everything that is not.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from verify_claims import BAD, collect  # noqa: E402
import pytest

# T-087: стережёт проверку улик: покраснел в день переезда legacy-леджера.
pytestmark = pytest.mark.guard

MISSING = "python_bridge/этого_файла_нет.py"


def _bad(claims):
    return [c for c in claims if c.verdict == BAD]


def test_an_unmarked_broken_path_is_still_caught():
    claims, _ = collect(f"смотри {MISSING}")
    assert [c.text for c in _bad(claims)] == [MISSING]


def test_the_valve_excuses_only_its_own_line():
    text = (f"первая строка со ссылкой {MISSING} <!-- review:ok -->\n"
            f"вторая строка со ссылкой {MISSING}\n")
    claims, _ = collect(text)
    # the SAME path: excused on one line, still reported from the other -
    # so the valve is per-line, not per-document
    assert len(_bad(claims)) == 1


def test_a_marked_line_excuses_a_file_line_reference_too():
    """file:line is checked by a separate pass, and it must honour the same
    valve - otherwise a lost artifact cited with a line number stays loud."""
    text = f"было в {MISSING}:42 <!-- review:ok -->"
    claims, _ = collect(text)
    assert not _bad(claims)


# 14.2 с из 25 у всего быстрого набора, и ровно ту же работу preflight
# уже делает проверкой "ссылки FINDINGS живы". На хуке дублировать
# незачем - ночью прогоняется.
@pytest.mark.slow
def test_findings_own_lost_artifacts_resolve_to_zero():
    """The acceptance of T-053, asserted against the real file."""
    with open(os.path.join(ROOT, "docs", "FINDINGS.md"), encoding="utf-8") as f:
        claims, _ = collect(f.read())
    assert not _bad(claims), [c.text for c in _bad(claims)]


def test_the_marked_lines_still_show_the_path_to_a_human():
    """Marking must not become deleting: the point of the valve is that the
    reader can still see WHERE the evidence used to live.

    Read across BOTH files. On 2026-08-16 FINDINGS.md hit its 120 KB cap and
    the legacy one-line ledger moved to FINDINGS_LEDGER.md, taking these four
    paths with it - and this test went red for a move that lost nothing. The
    subject is "the path is still visible to a reader", not "the path is in
    that one file", so splitting the document must not be able to break it.
    """
    text = ""
    for name in ("FINDINGS.md", "FINDINGS_LEDGER.md"):
        path = os.path.join(ROOT, "docs", name)
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                text += f.read()
    for path in ("run_catalog/ADX_AB_XAU/", "run_catalog/BENCH_XAU_GRID/_REPORT.md",
                 "run_catalog/STRESS_STAR_", "run_catalog/ADDON_EXP/"):
        assert path in text, path
    assert text.count("УЛИКА УТРАЧЕНА") >= 5
