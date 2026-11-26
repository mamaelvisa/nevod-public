# -*- coding: utf-8 -*-
"""T-524: reprint the published reports under the closed-hour carry and say what moved.

WHY A DRIVER AND NOT A DIFF OF THE FILES. The reports were printed on 01.10 and the code has moved since: the closed-hour carry of T-522 (dw-03 H1, a closed hour carries the last LIVE floating
instead of 0.0) and the floor fixes of dw-11 both reach them. A diff of the published file against the reprint would credit all of that to the carry. So every reprint is made TWICE from the
same code and the same saved documents: reading "carry" (the code as it is) and reading "zero" (the published reading: one function, t354_short_ladder.carry_floating, replaced by the old
None-as-0.0 rule - every reader of the hourly curves of the T-508 / T-509 / T-354 family goes through it). Then:

  published vs zero   = what moved for any OTHER reason (should be nothing, or be named);
  zero vs carry       = what the carry alone moved.

    python -X utf8 scripts/t524_reprint.py --t508 --reading both --out logs/t524         # logs/t524/carry, then logs/t524/zero
    python -X utf8 scripts/t524_reprint.py --t508 --reading carry --out logs/t524/carry   # one of them
    python -X utf8 scripts/t524_reprint.py --t510 --reading both --out logs/t524_t510   # the T-510 reports (T-513.1) the same way
    python -X utf8 scripts/t524_reprint.py --published logs/t524/published     # git HEAD copies of the published reports (add --t510 for the T-510 ones)
    python -X utf8 scripts/t524_reprint.py --compare logs/t524/published logs/t524/zero
    python -X utf8 scripts/t524_reprint.py --compare logs/t524/zero logs/t524/carry
    python -X utf8 scripts/t524_reprint.py --self-test

Reads saved documents only (logs/t485_hist, run_catalog); one process, no engine run.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

#: the pairs of the T-508 reports, in the order the CLI of t508_floor_levers defaults to
SYMBOLS = "NZDUSD,EURCAD,GBPCAD,NZDCHF,GBPCHF,USDJPY,USDCAD"
T510_FILES = ("T510_regime_markers.txt", "T510_hybrid.txt")
T354_FILES = ("T354_short_ladder.txt",)
T511_FILES = ("T511_safety_index.txt",)
T429_FILES = ("T429_week_open.txt",)
T508_FILES = ("T508_structure_duka.txt", "T508_structure_duka_alfa.txt", "T508_eras_duka.txt", "T508_pairs_duka.txt", "T508_paired_years.txt", "T508_portfolio_duka.txt",
              "T508_verdicts.txt", "T508_portfolio_duka_alfa.txt")
#: lines that carry the time of printing and nothing else
_SKIP = ("ПРОИСХОЖДЕНИЕ:",)
_NUM = re.compile(r"[-+]?\d+(?:\.\d+)?")


def zero_carry(arr) -> list:
    """The published reading: a closed hour (None) is 0.0, nothing is carried."""
    return [0.0 if v is None else float(v) for v in arr or []]


@contextlib.contextmanager
def reading(mode: str):
    """"carry" - the code as it is; "zero" - the published reading, through the one function the readers call."""
    if mode not in ("carry", "zero"):
        raise ValueError("reading must be carry or zero, got %r" % (mode,))
    import t354_short_ladder as S
    _drop_reading_caches()                                     # a cache filled under the other reading must not serve this one (dw-12 A-F11: t508._YEAR_CACHE has no reading in its key)
    if mode == "carry":
        try:
            yield
        finally:
            _drop_reading_caches()
        return
    keep = S.carry_floating
    S.carry_floating = zero_carry
    try:
        yield
    finally:
        S.carry_floating = keep
        _drop_reading_caches()


def _drop_reading_caches() -> None:
    """Every in-process cache whose key does not carry the reading."""
    import t508_floor_levers as T
    getattr(T, "_YEAR_CACHE", {}).clear()


def _write(path: str, text: str) -> None:
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def reprint_t508_paired(out: str, mode: str, symbols=None, log=print) -> list:
    """Only the paired-by-year report (the one that reads t508._YEAR_CACHE) under the reading, in a fresh process: the first run of --reading both filled that cache under the carry reading
    before the zero pass started, so the zero copy of this report from that run is not the zero reading."""
    import t508_floor_levers as T
    syms = list(symbols) if symbols else SYMBOLS.split(",")
    os.makedirs(out, exist_ok=True)
    with reading(mode):
        text = T.paired_report(syms)
    path = os.path.join(out, "T508_paired_years.txt")
    _write(path, text)
    log("[T-524] %s" % path)
    return [path]


def reprint_t508(out: str, mode: str, symbols=None, log=print) -> list:
    """All the T-508 reports of the pairs' eras (the seven of t508_floor_levers.all_reports and the Alfa-book portfolio) into `out` under the reading."""
    import t508_floor_levers as T
    syms = list(symbols) if symbols else SYMBOLS.split(",")
    os.makedirs(out, exist_ok=True)
    with reading(mode):
        made = T.all_reports(syms, out, log=log)
        try:
            with T._book("alfa"):
                text = T.portfolio_report(syms)
            path = os.path.join(out, "T508_portfolio_duka_alfa.txt")
            _write(path, text)
            made.append(path)
            log("[T-524] %s" % path)
        except (SystemExit, Exception) as e:                                         # noqa: BLE001 - named, the rest stays
            log("[T-524] T508_portfolio_duka_alfa.txt NOT BUILT: %r" % (e,))
    return made


def reprint_t510(out: str, mode: str, legs=None, log=print) -> list:
    """The T-510 reports (markers; hybrids and the selective ceiling) into `out` under the reading. The cells cache is a file of its own per reading: the real one (logs/t510/cells.json)
    carries the cells of the code as it is and must serve neither the control reading nor be overwritten by it."""
    import t510_regime_markers as M
    legs = tuple(legs) if legs else tuple(M.LEGS)
    os.makedirs(out, exist_ok=True)
    keep = M.CELLS_CACHE
    M.CELLS_CACHE = os.path.join(out, "cells_%s.json" % mode)
    made = []
    try:
        with reading(mode):
            for name, fn in (("T510_regime_markers.txt", lambda: M.render(M.analyse(legs))), ("T510_hybrid.txt", lambda: M.render_hybrid(M.analyse_hybrid(legs)))):
                try:
                    text = fn()
                except (SystemExit, Exception) as e:                                     # noqa: BLE001 - named, the rest stays
                    log("[T-524] %s NOT BUILT: %r" % (name, e))
                    continue
                path = os.path.join(out, name)
                _write(path, text)
                made.append(path)
                log("[T-524] %s" % path)
    finally:
        M.CELLS_CACHE = keep
    return made


def reprint_t511(out: str, mode: str, legs=None, log=print) -> list:
    """The T-511 safety-index history (damage days and the book state on the cells of t510) into `out` under the reading; the cells cache of its own per reading, as for T-510."""
    import safety_index as SI
    import t510_regime_markers as M
    legs = tuple(legs) if legs else tuple(M.LEGS)
    os.makedirs(out, exist_ok=True)
    keep = M.CELLS_CACHE
    M.CELLS_CACHE = os.path.join(out, "cells_%s.json" % mode)
    try:
        with reading(mode):
            text = SI.render_history(SI.analyse_history(legs))
    finally:
        M.CELLS_CACHE = keep
    path = os.path.join(out, "T511_safety_index.txt")
    _write(path, text)
    log("[T-524] %s" % path)
    return [path]


def reprint_t429(out: str, mode: str, log=print) -> list:
    """The T-429 week-open report on the champions' cards (our tape; the report carries its own closed=zero control column). The reading switch does not reach it - it has no window-end income -
    so the point of this reprint is the DRIFT of the code since the published copy (dw-11 M3), and the copy is rendered only, never written over docs/reports."""
    import t429_week_open as W
    os.makedirs(out, exist_ok=True)
    with reading(mode):
        skipped = []
        text = W.render(W.rows(skipped), skipped)
    path = os.path.join(out, "T429_week_open.txt")
    _write(path, text)
    log("[T-524] %s" % path)
    return [path]


def reprint_t354(out: str, mode: str, log=print) -> list:
    """The T-354 short-ladder report (the champions' control and cap arms on our tape, halves by time) into `out` under the reading."""
    import t354_short_ladder as S
    os.makedirs(out, exist_ok=True)
    with reading(mode):
        text = S.report(S.LEGS)
    path = os.path.join(out, "T354_short_ladder.txt")
    _write(path, text)
    log("[T-524] %s" % path)
    return [path]


def published(out: str, names, rev: str = "HEAD", log=print) -> list:
    """The reports as they stand in git at `rev` (before a reprint is committed), copied to `out`."""
    os.makedirs(out, exist_ok=True)
    got = []
    for n in names:
        r = subprocess.run(["git", "show", "%s:docs/reports/%s" % (rev, n)], cwd=ROOT, capture_output=True)
        if r.returncode != 0:
            log("[T-524] %s is not in %s" % (n, rev))
            continue
        _write(os.path.join(out, n), r.stdout.decode("utf-8").replace("\r\n", "\n"))
        got.append(n)
    return got


def numeric_diff(old: str, new: str, examples: int = 12) -> dict:
    """Line by line: a line whose text without numbers is the same in both is compared number by number; a line whose text differs (a row that moved, a verdict word that flipped) is
    counted as structural. Returns counts, the largest absolute and relative number shift and the first changed lines."""
    ol = [x for x in old.splitlines() if not x.startswith(_SKIP)]
    nl = [x for x in new.splitlines() if not x.startswith(_SKIP)]
    res = {"lines_old": len(ol), "lines_new": len(nl), "changed": 0, "structural": 0, "numbers": 0, "shifted": 0, "max_abs": 0.0, "max_rel": 0.0, "examples": []}
    for a, b in zip(ol, nl):
        if a == b:
            continue
        res["changed"] += 1
        if " ".join(_NUM.sub("#", a).split()) != " ".join(_NUM.sub("#", b).split()):         # column padding moves with a sign, so the skeleton is compared with the blanks collapsed
            res["structural"] += 1
            kind = "S"
        else:
            kind = "N"
            for x, y in zip(_NUM.findall(a), _NUM.findall(b)):
                res["numbers"] += 1
                fx, fy = float(x), float(y)
                if fx != fy:
                    res["shifted"] += 1
                    res["max_abs"] = max(res["max_abs"], abs(fy - fx))
                    if abs(fx) > 1e-9:
                        res["max_rel"] = max(res["max_rel"], abs(fy - fx) / abs(fx))
        if len(res["examples"]) < examples:
            res["examples"].append((kind, a.strip()[:200], b.strip()[:200]))
    res["extra_lines"] = abs(len(ol) - len(nl))
    return res


def compare(dir_a: str, dir_b: str, names=None, examples: int = 6, log=print) -> dict:
    out = {}
    files = names or sorted(set(os.listdir(dir_a)) & set(os.listdir(dir_b)))
    log("T-524 COMPARE %s -> %s" % (dir_a, dir_b))
    for n in files:
        pa, pb = os.path.join(dir_a, n), os.path.join(dir_b, n)
        if not (os.path.exists(pa) and os.path.exists(pb)):
            log("  %-34s absent in %s" % (n, "A" if not os.path.exists(pa) else "B"))
            continue
        with io.open(pa, encoding="utf-8") as fa, io.open(pb, encoding="utf-8") as fb:
            d = numeric_diff(fa.read(), fb.read(), examples)
        out[n] = d
        log("  %-34s lines %d/%d, changed %d (structural %d), numbers shifted %d of %d, max abs %.4g, max rel %.1f%%" % (
            n, d["lines_old"], d["lines_new"], d["changed"], d["structural"], d["shifted"], d["numbers"], d["max_abs"], 100 * d["max_rel"]))
        for kind, a, b in d["examples"]:
            log("      %s  - %s" % (kind, a))
            log("      %s  + %s" % (kind, b))
    return out


def self_test() -> int:
    # the reading: zero replaces the carry inside the context and gives it back after
    import t354_short_ladder as S
    real = S.carry_floating
    arr = [-5.0, None, None, 2.0, None]
    assert real(arr) == [-5.0, -5.0, -5.0, 2.0, 2.0], real(arr)
    with reading("zero"):
        assert S.carry_floating(arr) == [-5.0, 0.0, 0.0, 2.0, 0.0], S.carry_floating(arr)
    assert S.carry_floating is real and S.carry_floating(arr) == [-5.0, -5.0, -5.0, 2.0, 2.0]
    import t508_floor_levers as T508
    T508._YEAR_CACHE["k"] = {"stale": True}                      # a cache filled under one reading is dropped on entering and on leaving the other
    with reading("zero"):
        assert "k" not in T508._YEAR_CACHE
        T508._YEAR_CACHE["k"] = {"zero": True}
    assert "k" not in T508._YEAR_CACHE
    with reading("carry"):
        assert S.carry_floating is real
    try:
        with reading("nothing"):
            pass
    except ValueError:
        pass
    else:
        raise AssertionError("an unknown reading must be refused")
    # the comparison: a shifted number counts, the printing time does not, a changed word is structural
    old = "ПРОИСХОЖДЕНИЕ: 2026-10-01 04:40\nUSDJPY early 0.29 income 4500 floor 19000\nUSDJPY mid win 0.34\n"
    new = "ПРОИСХОЖДЕНИЕ: 2026-10-02 16:05\nUSDJPY early 0.07 income 1300 floor 19000\nUSDJPY mid loss 0.34\n"
    d = numeric_diff(old, new)
    assert d["lines_old"] == d["lines_new"] == 2 and d["changed"] == 2 and d["structural"] == 1, d
    assert d["numbers"] == 3 and d["shifted"] == 2 and abs(d["max_abs"] - 3200.0) < 1e-9, d
    assert abs(d["max_rel"] - (0.22 / 0.29)) < 1e-9, d                                  # 0.29 -> 0.07 is the larger relative move, 4500 -> 1300 the larger absolute one
    same = numeric_diff(old, old.replace("04:40", "05:55"))
    assert same["changed"] == 0 and same["shifted"] == 0, same
    # published(): a name git does not know is reported, not invented
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        assert published(td, ["T000_no_such_report.txt"], log=lambda m: None) == []
    print("t524_reprint self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--t508", action="store_true", help="reprint the T-508 reports of the pairs' eras")
    ap.add_argument("--t510", action="store_true", help="reprint the T-510 reports (regime markers, hybrids) - what FINDINGS T-513.1 cites")
    ap.add_argument("--t354", action="store_true", help="reprint the T-354 short-ladder report")
    ap.add_argument("--t511", action="store_true", help="reprint the T-511 safety-index history")
    ap.add_argument("--t429", action="store_true", help="reprint the T-429 week-open report (drift check, no reading effect expected)")
    ap.add_argument("--paired-only", action="store_true", help="with --t508: only the paired-by-year report (fresh caches)")
    ap.add_argument("--reading", default="carry", choices=["carry", "zero", "both"], help="both: carry into OUT/carry, then zero into OUT/zero (one process, one after the other)")
    ap.add_argument("--out", default="")
    ap.add_argument("--symbols", default=SYMBOLS)
    ap.add_argument("--published", metavar="DIR", default="", help="copy the T-508 reports as they stand in git HEAD into DIR")
    ap.add_argument("--compare", nargs=2, metavar=("A", "B"))
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.published:
        names = T510_FILES if a.t510 else T354_FILES if a.t354 else T511_FILES if a.t511 else T429_FILES if a.t429 else T508_FILES
        got = published(a.published, names)
        print("[T-524] %d reports copied from git HEAD to %s" % (len(got), a.published))
        return 0 if len(got) == len(names) else 3
    if a.compare:
        compare(a.compare[0], a.compare[1])
        return 0
    if a.t511 or a.t429:
        if not a.out:
            raise SystemExit("[T-524] --t511 and --t429 need --out DIR (nothing is written into docs/reports by this driver)")
        fn, files, tag = (reprint_t511, T511_FILES, "T-511") if a.t511 else (reprint_t429, T429_FILES, "T-429")
        rc = 0
        for mode in (("carry", "zero") if a.reading == "both" else (a.reading,)):
            out = os.path.join(a.out, mode) if a.reading == "both" else a.out
            made = fn(out, mode)
            print("[T-524] %d %s reports under the %s reading in %s" % (len(made), tag, mode, out), flush=True)
            rc = rc or (0 if len(made) == len(files) else 5)
        return rc
    if a.t354:
        if not a.out:
            raise SystemExit("[T-524] --t354 needs --out DIR (nothing is written into docs/reports by this driver)")
        rc = 0
        for mode in (("carry", "zero") if a.reading == "both" else (a.reading,)):
            out = os.path.join(a.out, mode) if a.reading == "both" else a.out
            made = reprint_t354(out, mode)
            print("[T-524] %d T-354 reports under the %s reading in %s" % (len(made), mode, out), flush=True)
            rc = rc or (0 if len(made) == len(T354_FILES) else 5)
        return rc
    if a.t510:
        if not a.out:
            raise SystemExit("[T-524] --t510 needs --out DIR (nothing is written into docs/reports by this driver)")
        rc = 0
        for mode in (("carry", "zero") if a.reading == "both" else (a.reading,)):
            out = os.path.join(a.out, mode) if a.reading == "both" else a.out
            made = reprint_t510(out, mode)
            print("[T-524] %d T-510 reports under the %s reading in %s" % (len(made), mode, out), flush=True)
            rc = rc or (0 if len(made) == len(T510_FILES) else 5)
        return rc
    if a.t508 and a.paired_only:
        if not a.out:
            raise SystemExit("[T-524] --t508 --paired-only needs --out DIR")
        made = reprint_t508_paired(a.out, a.reading if a.reading != "both" else "zero", [x.strip().upper() for x in a.symbols.split(",") if x.strip()])
        print("[T-524] %d reports under the %s reading in %s" % (len(made), a.reading, a.out), flush=True)
        return 0
    if a.t508:
        if not a.out:
            raise SystemExit("[T-524] --t508 needs --out DIR (nothing is written into docs/reports by this driver)")
        syms = [x.strip().upper() for x in a.symbols.split(",") if x.strip()]
        rc = 0
        for mode in (("carry", "zero") if a.reading == "both" else (a.reading,)):
            out = os.path.join(a.out, mode) if a.reading == "both" else a.out
            made = reprint_t508(out, mode, syms)
            print("[T-524] %d reports under the %s reading in %s" % (len(made), mode, out), flush=True)
            rc = rc or (0 if len(made) == len(T508_FILES) else 5)
        return rc
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
