"""T-601: the REPORT of the profile arms (d1, d2) and of B1 - a thin layer over scripts/t601_arms.py and scripts/t601_b1.py that fixes what their own report path got wrong on real documents.

Why a separate file: the two arm drivers are imported by the running chains on every unit, so they are not edited while a chain runs.  The defect (found 18.10 on the first partial report): `default_unit` stored
`blk365` (baskets of a year or more) as the two DICTS {half-year: count} that scripts/t594_ceiling_paired.long_blocks returns, and the summary summed them as numbers; the drivers' self-tests injected their own
unit function and never ran the report path on a real document.  Here the dicts are summed to integers (the half-year dicts stay in `blk365_hy` for the episode view) and the self-test runs the real path on one real
unit whenever its documents exist.

    python -X utf8 scripts/t601_report.py --syms EURCAD,USDJPY --arms d1,d2 --write docs/reports/T601_knee_arms.txt
    python -X utf8 scripts/t601_report.py --syms EURCAD,USDJPY --b1 --write docs/reports/T601_b1_uncapped.txt
    python -X utf8 scripts/t601_report.py --self-test
"""
from __future__ import annotations

import argparse
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t601_arms as A  # noqa: E402
import t601_b1 as B  # noqa: E402


def sum_blocks(pair) -> tuple:
    """(arm, twin) baskets of a year or more as integers: each side may be a {half-year: count} dict (long_blocks) or already a number."""
    return tuple(int(sum(x.values())) if isinstance(x, dict) else int(x) for x in pair)


def fix_unit(u: dict) -> dict:
    """The unit dict with `blk365` as integers (arm, twin); the originals stay in `blk365_hy`."""
    u = dict(u)
    u["blk365_hy"] = u["blk365"]
    u["blk365"] = sum_blocks(u["blk365"])
    return u


def arms_unit(twin_doc: dict, arm_doc: dict, sym: str, era: str) -> dict:
    return fix_unit(A.default_unit(twin_doc, arm_doc, sym, era))


def b1_unit(twin_doc: dict, arm_doc: dict, sym: str, era: str) -> dict:
    return fix_unit(B.unit_metrics(twin_doc, arm_doc, sym, era))


ORIGIN_ARMS = ("`python -X utf8 scripts/t601_arms.py --report ...`", "`python -X utf8 scripts/t601_report.py --arms ...` (the report layer over scripts/t601_arms.py)")
ORIGIN_B1 = ("`python -X utf8 scripts/t601_b1.py --report ...`", "`python -X utf8 scripts/t601_report.py --b1 ...` (the report layer over scripts/t601_b1.py)")


def own_origin(text: str, pair) -> str:
    """The drivers' render names their own --report as the origin; the report is made by this layer, so the line must say so."""
    assert text.count(pair[0]) == 1, "the origin line of the driver's render changed"
    return text.replace(pair[0], pair[1])


def report_arms(syms, arms, write=None, when=None) -> str:
    units, skipped, missing = A.compare_units(syms, arms, unit_fn=arms_unit)
    text = own_origin(A.render(units, skipped, missing, arms, when=when), ORIGIN_ARMS)
    _emit(text, write)
    return text


def report_b1(syms, write=None, when=None) -> str:
    units, skipped, missing = B.compare_units(syms, unit_fn=b1_unit)
    text = own_origin(B.render(units, skipped, missing, when=when), ORIGIN_B1)
    _emit(text, write)
    return text


def _emit(text: str, write) -> None:
    if write:
        with io.open(write, "w", encoding="utf-8", newline="\n") as f:
            f.write(text + "\n")
        print("[T-601] report written: %s" % write)
    else:
        print(text)


def self_test() -> int:
    bad = []

    def check(cond, msg):
        if not cond:
            bad.append(msg)

    check(sum_blocks(({(2020, 1): 2, (2020, 2): 3}, {(2021, 1): 1})) == (5, 1), "half-year dicts are summed to integers")
    check(sum_blocks((4, 7)) == (4, 7) and sum_blocks(({}, {})) == (0, 0), "plain numbers and empty dicts pass")
    src = {"blk365": ({(2020, 1): 2}, {(2020, 1): 5, (2021, 2): 1}), "x": 1}
    u = fix_unit(src)
    check(isinstance(src["blk365"][0], dict) and "blk365_hy" not in src, "fix_unit does not modify the unit it is given")
    check(u["blk365"] == (2, 6) and u["blk365_hy"][0] == {(2020, 1): 2} and u["x"] == 1, "fix_unit keeps the original dicts and adds the integers: %r" % (u,))
    # the summary of the drivers works on the fixed unit (the failure of 18.10 was exactly this call)
    U = dict({"sym": "EURCAD", "era": "early", "name": "f_aa", "arm": "d1", "stuck": (10.0, 20.0), "yearly": (1.0, 0.9), "verdict": "win", "floor_ratio": 0.9, "trades_ratio": 1.1, "changed": True,
              "live": ["buy"], "mismatch": 1, "volume": 100}, **fix_unit({"blk365": ({(2020, 1): 1}, {(2020, 1): 3})}))
    s = A.arm_summary([U], "d1")
    check(s["blk365"] == (1, 3) and abs(s["blk_ratio"] - 1 / 3.0) < 1e-12, "arm_summary works on a fixed unit: %r" % (s["blk365"],))
    unfixed = dict(U, blk365=({(2020, 1): 1}, {(2020, 1): 3}))
    try:
        A.arm_summary([unfixed], "d1")
        check(False, "the unfixed dict form must fail, that is the defect this file exists for")
    except TypeError:
        pass
    check("t601_report.py --arms" in own_origin("x `python -X utf8 scripts/t601_arms.py --report ...` y", ORIGIN_ARMS) and "t601_arms.py --report" not in own_origin("x `python -X utf8 scripts/t601_arms.py --report ...` y", ORIGIN_ARMS), "the origin line names this layer")
    check("t601_report.py --b1" in own_origin("`python -X utf8 scripts/t601_b1.py --report ...`", ORIGIN_B1), "the B1 origin line names this layer")
    try:
        own_origin("no origin here", ORIGIN_ARMS)
        check(False, "a render without the expected origin line is refused")
    except AssertionError:
        pass
    # report_arms / report_b1 wire the right origin line (a fake render stands in for the drivers)
    real_ac, real_ar, real_bc, real_br = A.compare_units, A.render, B.compare_units, B.render
    try:
        A.compare_units = lambda syms, arms, unit_fn=None: ([], [], [])
        A.render = lambda units, skipped, missing, arms, when=None: "head `python -X utf8 scripts/t601_arms.py --report ...` tail"
        B.compare_units = lambda syms, unit_fn=None: ([], [], [])
        B.render = lambda units, skipped, missing, when=None: "head `python -X utf8 scripts/t601_b1.py --report ...` tail"
        ta, tb = report_arms(["EURCAD"], ("d1",), write=os.devnull), report_b1(["EURCAD"], write=os.devnull)
    finally:
        A.compare_units, A.render, B.compare_units, B.render = real_ac, real_ar, real_bc, real_br
    check("t601_report.py --arms" in ta and "t601_report.py --b1" in tb and "t601_b1" not in ta, "report_arms and report_b1 each wire their own origin line: %r %r" % (ta, tb))
    # THE REAL PATH on one real unit (skipped, said so, when the documents are not there): the report of a real arm document must give integers
    import t596_static_twin as TW
    real = None
    try:
        names, _p = TW.candidates("EURCAD", A.N_PER)
        for nm in names:
            for era in A.ERAS:
                pa = A.arm_path("EURCAD", era, "d1", nm)
                if os.path.exists(pa) and os.path.exists(A.sidecar_path(pa)) and os.path.exists(TW.path_of("EURCAD", era, nm)) and not A._read_json(A.sidecar_path(pa)).get("skipped"):
                    real = (nm, era)
                    break
            if real:
                break
    except Exception as e:                                                      # noqa: BLE001
        print("t601_report self-test: no real unit (%s)" % e)
    if real:
        nm, era = real
        ru = arms_unit(A._load_doc(TW.path_of("EURCAD", era, nm)), A._load_doc(A.arm_path("EURCAD", era, "d1", nm)), "EURCAD", era)
        check(all(isinstance(x, int) for x in ru["blk365"]) and ru["blk365"][0] >= 0 and ru["blk365"][1] >= 0, "the real unit %s %s gives integer basket counts: %r" % (nm, era, ru["blk365"]))
        check(A.arm_summary([dict(ru, arm="d1", name=nm, sym="EURCAD", era=era, live=["buy"], mismatch=0, volume=1)], "d1")["n"] == 1, "the summary of a real unit runs")
    else:
        print("t601_report self-test: no real arm document yet, the real-path check was skipped")
    if bad:
        for m in bad:
            print("t601_report self-test FAILED: " + m)
        return 1
    print("self-test t601_report: OK (half-year dicts summed to integers, the unfixed form fails as it did, the driver summary runs on a fixed unit%s)" % (", real unit %s %s read" % real if real else ""))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--syms", default="EURCAD,USDJPY")
    ap.add_argument("--arms", default="d1,d2")
    ap.add_argument("--b1", action="store_true", help="the B1 report instead of the profile arms")
    ap.add_argument("--write", default=None)
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    syms = [x for x in a.syms.split(",") if x]
    if a.b1:
        report_b1(syms, a.write)
    else:
        report_arms(syms, tuple(x for x in a.arms.split(",") if x), a.write)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
