# -*- coding: utf-8 -*-
"""T-677: the global lever ledger - false-discovery accounting across the WHOLE lever program.

WHY. Multiplicity is corrected per experiment (Holm in the T-613 probe, 48 comparisons counted in
T-671) but never across the program: with N lever families tested and the per-family sign test at
alpha 0.05 (scripts/leg_or_law.py), the expected number of false laws is about 0.05 x N, and nobody
can say how many 'law' words the corpus has produced and how many chance would have produced.
T-585 was a one-off recount of the archives; this is the standing instrument.

WHAT IT COUNTS (over docs/FINDINGS.md + docs/findings_archive/*.md):
  * machine headers '<!-- f: id=..; lever=..; verdict=..; ... -->' - findings, lever families,
    the won/lost/tied verdict distribution (verdict=works -> won, fails -> lost);
  * the leg_or_law words in the finding prose: ЗАКОН, ЗАКОН ПО ЗНАКУ, СВОЙСТВО ПАРЫ, НИЧЕГО
    (a line belongs to the nearest machine header);
  * the family-wise false-law expectation (0.05 x judged families) and the Holm-style bar the
    next law claim must clear (0.05 / (judged families + 1)).

THE LEDGER IS A REGISTRY, NOT A VERDICT: it counts what was claimed, it does not say which laws
are false. No pooled number is concluded from it.

    python -X utf8 scripts/lever_ledger.py            # the full per-family table
    python -X utf8 scripts/lever_ledger.py --summary  # the 8-line summary (preflight)
    python -X utf8 scripts/lever_ledger.py --self-test
"""
from __future__ import annotations

import argparse
import glob
import os
import re
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORPUS = [os.path.join(ROOT, "docs", "FINDINGS.md")] + sorted(
    glob.glob(os.path.join(ROOT, "docs", "findings_archive", "*.md")))

HEADER = re.compile(r"^\s*<!--\s*f:\s*(.*?)\s*-->\s*$")
ENDMARK = re.compile(r"^\s*<!--\s*/findings-archive")
LAW = re.compile(r"\bЗАКОН\b")
LAW_SIGN = re.compile(r"\bЗАКОН ПО ЗНАКУ\b")
PAIR = re.compile(r"\bСВОЙСТВО ПАРЫ\b")
NOTHING = re.compile(r"\bНИЧЕГО\b")

ALPHA = 0.05            # the per-family sign-test alpha leg_or_law uses over 7 legs


def parse_header(text: str) -> dict:
    """'id=T-1; q=..; lever=..; verdict=..' -> {key: value}. Values may hold commas and '='."""
    out: dict = {}
    for part in text.split(";"):
        if "=" not in part:
            continue
        key, val = part.split("=", 1)
        out[key.strip()] = val.strip()
    return out


def read_corpus(paths: list) -> tuple[list, list]:
    """-> (headers, lines) where headers[i] = dict or None, aligned with lines."""
    heads: list = []
    lines: list = []
    for path in paths:
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as fh:
            for raw in fh:
                line = raw.rstrip("\n")
                m = HEADER.match(line)
                heads.append(parse_header(m.group(1)) if m else None)
                lines.append(line)
    return heads, lines


def nearest_header(heads: list, i: int, total: int) -> int:
    """Index of the nearest header line to line i (tie -> the previous one); -1 if none."""
    lo = hi = -1
    j = i
    while j >= 0:
        if heads[j] is not None:
            lo = j
            break
        j -= 1
    j = i
    while j < total:
        if heads[j] is not None:
            hi = j
            break
        j += 1
    if lo < 0 and hi < 0:
        return -1
    if lo < 0:
        return hi
    if hi < 0:
        return lo
    return lo if (i - lo) <= (hi - i) else hi


def ledger(paths: list) -> dict:
    heads, lines = read_corpus(paths)
    total = len(lines)
    hdr_idx = [i for i in range(total) if heads[i] is not None]
    by_id: dict = {}
    for i in hdr_idx:
        h = heads[i]
        fid = h.get("id", "")
        if fid:
            by_id[fid] = {"h": h, "words": Counter()}
    for i, line in enumerate(lines):
        j = nearest_header(heads, i, total)
        if j < 0:
            continue
        h = heads[j]
        if not h or not h.get("id"):
            continue
        rec = by_id.get(h["id"])
        if rec is None:
            continue
        if ENDMARK.match(line):
            continue
        if LAW_SIGN.search(line):
            rec["words"]["ЗАКОН ПО ЗНАКУ"] += 1
        elif LAW.search(line):
            rec["words"]["ЗАКОН"] += 1
        if PAIR.search(line):
            rec["words"]["СВОЙСТВО ПАРЫ"] += 1
        if NOTHING.search(line):
            rec["words"]["НИЧЕГО"] += 1
    return by_id


def family_of(lever: str) -> str:
    """The lever family key = the lever value up to the first comma (descriptions are per finding)."""
    return (lever or "").split(",")[0].strip()


def won_lost(h: dict) -> str:
    v = (h.get("verdict") or "").strip()
    if v == "works":
        return "won"
    if v in ("fails", "refutes"):
        return "lost"
    return "neither"


def build(paths: list) -> dict:
    by_id = ledger(paths)
    fam: dict = {}
    for rec in by_id.values():
        h = rec["h"]
        lever = h.get("lever", "")
        if not lever or lever.startswith("нет"):
            continue
        f = family_of(lever)
        d = fam.setdefault(f, {"n": 0, "verdicts": Counter(), "laws": Counter(),
                               "ids": []})
        d["n"] += 1
        d["verdicts"][won_lost(h)] += 1
        for w, c in rec["words"].items():
            d["laws"][w] += 1
        d["ids"].append(h.get("id", ""))
    return {"by_id": by_id, "fam": fam}


def summary(fam: dict, by_id: dict) -> str:
    judged = [f for f in fam.values() if sum(f["laws"].values()) > 0]
    law_fam = [f for f in judged if f["laws"]["ЗАКОН"] + f["laws"]["ЗАКОН ПО ЗНАКУ"] > 0]
    expected = ALPHA * len(judged)
    bar = ALPHA / (len(judged) + 1)
    n_headers = sum(1 for r in by_id.values() if r["h"].get("id"))
    n_lever = sum(1 for r in by_id.values()
                  if r["h"].get("lever") and not r["h"].get("lever", "").startswith("нет"))
    lines = [
        "ЛЕДЖЕР РЫЧАГОВ (T-677): реестр, не вердикт",
        "заголовков: %d, с полем lever: %d, семейств рычагов: %d, судимых по ногам: %d"
        % (n_headers, n_lever, len(fam), len(judged)),
        "семейств со словом ЗАКОН: %d (из них ЗАКОН ПО ЗНАКУ: %d), СВОЙСТВО ПАРЫ: %d, НИЧЕГО: %d"
        % (len(law_fam),
           sum(1 for f in judged if f["laws"]["ЗАКОН ПО ЗНАКУ"] > 0),
           sum(1 for f in judged if f["laws"]["СВОЙСТВО ПАРЫ"] > 0),
           sum(1 for f in judged if f["laws"]["НИЧЕГО"] > 0)),
        "ожидаемых ложных законов при alpha %.2f на семейство: %.2f"
        % (ALPHA, expected),
        "семейный порог для СЛЕДУЮЩЕГО слова ЗАКОН (Holm поверх программы): %.5f" % bar,
    ]
    return "\n".join(lines)


def full_table(fam: dict) -> str:
    rows = ["%4d находок | %3d won | %3d lost | %3d neither | ЗАКОН:%d ПО ЗНАКУ:%d СВОЙСТВО:%d НИЧЕГО:%d | %s"
            % (d["n"], d["verdicts"]["won"], d["verdicts"]["lost"], d["verdicts"]["neither"],
               d["laws"]["ЗАКОН"] + d["laws"]["ЗАКОН ПО ЗНАКУ"], d["laws"]["ЗАКОН ПО ЗНАКУ"],
               d["laws"]["СВОЙСТВО ПАРЫ"], d["laws"]["НИЧЕГО"], f)
            for f, d in sorted(fam.items(), key=lambda kv: -kv[1]["n"])]
    return "\n".join(rows)


SELFTEST_TEXT = """\
<!-- f: id=T-901.1; q=test; lever=step_x1_3; sym=AAA; book=lab; win=2020..2021; metric=x; verdict=fails; supersedes=; task=T-901; date=2026-01-01; ev= -->
Рука проиграла: слово по ногам ЗАКОН, но отрицательный.
<!-- /findings-archive -->
<!-- f: id=T-902.1; q=test; lever=take_x2, с описанием; sym=BBB; book=lab; win=2020..2021; metric=x; verdict=works; supersedes=; task=T-902; date=2026-01-01; ev= -->
Рука выиграла: слово по ногам ЗАКОН ПО ЗНАКУ, у одной ноги СВОЙСТВО ПАРЫ, у остальных НИЧЕГО.
<!-- /findings-archive -->
<!-- f: id=T-903.1; q=test; lever=нет, это не рычаг; sym=CCC; book=lab; win=2020..2021; metric=x; verdict=mechanism; supersedes=; task=T-903; date=2026-01-01; ev= -->
Просто механизм, без слов ног.
<!-- /findings-archive -->
"""


def self_test() -> int:
    tmp = os.path.join(os.environ.get("TEMP", "/tmp"), "lever_ledger_selftest.md")
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(SELFTEST_TEXT)
    heads, lines = read_corpus([tmp])
    by_id = ledger([tmp])
    assert set(by_id) == {"T-901.1", "T-902.1", "T-903.1"}, by_id
    assert by_id["T-901.1"]["words"]["ЗАКОН"] == 1
    assert by_id["T-901.1"]["words"]["ЗАКОН ПО ЗНАКУ"] == 0
    assert by_id["T-902.1"]["words"]["ЗАКОН ПО ЗНАКУ"] == 1
    assert by_id["T-902.1"]["words"]["ЗАКОН"] == 0          # ПО ЗНАКУ не считается дважды
    assert by_id["T-902.1"]["words"]["СВОЙСТВО ПАРЫ"] == 1
    assert by_id["T-902.1"]["words"]["НИЧЕГО"] == 1
    assert by_id["T-903.1"]["words"]["НИЧЕГО"] == 0         # НИЧЕГО в прозе нет
    fam = build([tmp])["fam"]
    assert set(fam) == {"step_x1_3", "take_x2"}, fam        # lever=нет не входит
    assert fam["take_x2"]["verdicts"]["won"] == 1
    assert fam["step_x1_3"]["verdicts"]["lost"] == 1
    s = summary(fam, by_id)
    assert "семейств рычагов: 2" in s, s
    assert "семейств со словом ЗАКОН: 2" in s, s
    assert "ожидаемых ложных законов при alpha 0.05 на семейство: 0.10" in s, s
    assert "семейный порог" in s and "0.01667" in s, s      # 0.05 / 3
    os.remove(tmp)
    print("самопроверка lever_ledger: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-677: the global lever ledger (a registry, not a verdict)")
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    data = build(CORPUS)
    print(summary(data["fam"], data["by_id"]))
    if not args.summary:
        print()
        print(full_table(data["fam"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
