"""T-594 (17.10): the MONEY of the paired ceiling comparison with the income in its two parts - the debt 'income is the end mark of the open baskets, quote the closed part beside it' (FINDINGS T-594.9, reader rounds 12-15)
paid in an instrument instead of by hand. A layer over scripts/t594_ceiling_paired.py (frozen while the lot chain runs: its children import it): the same compare() with the metric of scripts/t594_lever_paired.real_metric, which
adds `closed` (the profit of the cycles closed in the window) and `terminal` (the floating result of the last hour) and refuses a split that does not add up to the income.

    python -X utf8 scripts/t594_ceiling_money.py --legs AUDCAD,EURUSD,NZDCHF,NZDUSD,USDCAD > TEMP_FILE      (then copy it: a short timeout truncates a tracked report)
    python -X utf8 scripts/t594_ceiling_money.py --self-test

Sections: the money by ceiling group; by pair and window (the cells the prediction counts: the sign of the change of income per cell, of its closed part and of its end mark); the twins that EARN apart from those that lose;
per pair; the cluster check (cells, exact sign test)."""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t594_ceiling_paired as P  # noqa: E402
import t594_lever_paired as L  # noqa: E402
import t434_lot_report as R  # noqa: E402

GROUPS = (("6+8", (6, 8)), ("10+12", (10, 12)), ("all", (6, 8, 10, 12)))
ERAS = ("early", "mid")
KEEP = ("sym", "era", "ceiling", "name", "parent", "m_low", "m_par")           # what the sections read of a unit: a dump holds no more


def _d(u: dict, key: str) -> float:
    return u["m_low"][key] - u["m_par"][key]


def _wlt(U: list) -> tuple:
    """(won, lost, tied) of the lowered documents' yearly ratio against the twin's by the project tie band; a unit without a ratio is in none."""
    c = [P.yearly_cmp(u) for u in U]
    return c.count(1), c.count(-1), c.count(0)


def _floor(U: list):
    return R._q([P.floor_ratio(u) for u in U], 0.5)


def _sums(U: list) -> tuple:
    """(d income over all units, d closed and d end mark over the units whose documents carry the split, units without the split)."""
    S = [u for u in U if R._has_split(u)]
    return sum(_d(u, "income") for u in U), sum(_d(u, "closed") for u in S), sum(_d(u, "terminal") for u in S), len(U) - len(S)


def group_lines(units: list) -> list:
    out = ["MONEY BY CEILING GROUP (lowered document minus its twin; income = closed profit of the window + end mark of the open baskets):",
           "  ceilings | units | sum d income | sum d closed | sum d end mark | yearly ratio won / lost / tied | median floor x | no split"]
    for name, cs in GROUPS:
        U = [u for u in units if u["ceiling"] in cs]
        if not U:
            continue
        di, dc, dt, ns = _sums(U)
        w, lo, ti = _wlt(U)
        fl = _floor(U)
        out.append("  %-8s | %5d | %12.0f | %12.0f | %14.0f | %3d / %3d / %3d | %14s | %d" % (name, len(U), di, dc, dt, w, lo, ti, ("x%.2f" % fl) if fl is not None else "-", ns))
    return out


def cell_lines(units: list, cs: tuple = (6, 8)) -> list:
    """The cells (pair x window) of the ceilings `cs`: the change of income, its closed part and end mark; and how many cells are negative in each - the count of predict_1016b item (8)."""
    label = "+".join(str(c) for c in cs)
    out = ["MONEY BY PAIR AND WINDOW (ceilings %s; lowered minus twin):" % label,
           "  pair    | window | units | sum d income | sum d closed | sum d end mark | yearly ratio won / lost / tied"]
    cells = {}
    for u in units:
        if u["ceiling"] in cs:
            cells.setdefault((u["sym"], u["era"]), []).append(u)
    neg = {"income": 0, "closed": 0, "terminal": 0}
    for key in sorted(cells, key=lambda k: (k[0], ERAS.index(k[1]) if k[1] in ERAS else len(ERAS))):
        U = cells[key]
        di, dc, dt, _ns = _sums(U)
        w, lo, ti = _wlt(U)
        neg["income"] += 1 if di < 0 else 0
        neg["closed"] += 1 if dc < 0 else 0
        neg["terminal"] += 1 if dt < 0 else 0
        out.append("  %-7s | %-6s | %5d | %12.0f | %12.0f | %14.0f | %3d / %3d / %3d" % (key[0], key[1], len(U), di, dc, dt, w, lo, ti))
    out.append("  cells with a negative change: of the income %d, of the closed part %d, of the end mark %d, of %d cells" % (neg["income"], neg["closed"], neg["terminal"], len(cells)))
    return out


def earns_lines(units: list) -> list:
    """The units whose twin EARNS (its income over the window > 0) apart from those whose twin loses (<= 0): a twin that loses is mostly an end mark; a twin that earns is the world a champion lives in."""
    out = ["TWINS THAT EARN APART (the twin's income over the window: earns > 0, loses <= 0; lowered minus twin):",
           "  ceilings | twin  | units | yearly ratio won / lost / tied | wins of the decided | sum d income | sum d closed | sum d end mark | median floor x"]
    for name, cs in GROUPS:
        if name == "10+12":
            continue
        for tname, pred in (("earns", lambda u: u["m_par"]["income"] > 0), ("loses", lambda u: u["m_par"]["income"] <= 0)):
            U = [u for u in units if u["ceiling"] in cs and pred(u)]
            if not U:
                continue
            di, dc, dt, _ns = _sums(U)
            w, lo, ti = _wlt(U)
            fl = _floor(U)
            out.append("  %-8s | %-5s | %5d | %3d / %3d / %3d | %19s | %12.0f | %12.0f | %14.0f | %s" % (
                name, tname, len(U), w, lo, ti, ("%.1f%%" % (100.0 * w / (w + lo))) if (w + lo) else "-", di, dc, dt, ("x%.2f" % fl) if fl is not None else "-"))
    return out


def pair_lines(units: list) -> list:
    """Per pair, all four ceilings: the median floor ratio, the change of the closed part and of the end mark, the yearly ratio count (the table of the operator's report)."""
    out = ["MONEY BY PAIR (all four ceilings; lowered minus twin; the income including the end mark beside its two parts, so that a win by the mark is seen on the pair):",
           "  pair    | units | median floor x | sum d income | sum d closed | sum d end mark | yearly ratio won / lost / tied"]
    for sym in sorted({u["sym"] for u in units}):
        U = [u for u in units if u["sym"] == sym]
        di, dc, dt, _ns = _sums(U)
        w, lo, ti = _wlt(U)
        fl = _floor(U)
        out.append("  %-7s | %5d | %14s | %12.0f | %12.0f | %14.0f | %3d / %3d / %3d" % (sym, len(U), ("x%.2f" % fl) if fl is not None else "-", di, dc, dt, w, lo, ti))
    return out


def cluster_lines(units: list) -> list:
    """The units of one pair and window share one price path (and the four ceilings of a candidate share its geometry): the verdict by CELLS (pair x window) - a cell with at least LOT_CELL_MIN decided units is won or
    lost by the majority of them, the exact sign test over the cells not tied."""
    out = ["CELL MAJORITIES (all four ceilings; cells = pair x window with at least %d decided units; the exact sign test over the cells not tied):" % L.LOT_CELL_MIN,
           "  cells | won | lost | tied | sign test p"]
    cells = {}
    for u in units:
        c = cells.setdefault((u["sym"], u["era"]), [0, 0])
        v = P.yearly_cmp(u)
        c[0] += 1 if v == 1 else 0
        c[1] += 1 if v == -1 else 0
    Q = [c for c in cells.values() if c[0] + c[1] >= L.LOT_CELL_MIN]
    won, lost = sum(1 for c in Q if c[0] > c[1]), sum(1 for c in Q if c[1] > c[0])
    out.append("  %5d | %3d | %4d | %4d | %s" % (len(Q), won, lost, len(Q) - won - lost, ("%.3f" % R.sign_p(won, won + lost)) if won + lost else "-"))
    return out


def build_report(units: list, legs: list, now: str = None) -> list:
    import datetime as dt
    import provenance
    now = now or dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    out = ["T-594: THE MONEY OF THE PAIRED CEILING COMPARISON, INCOME IN ITS TWO PARTS (scripts/t594_ceiling_money.py, %s)" % now,
           provenance.stamp(profile="те же первые 8 неотобранных кандидатов пула на пару (" + ", ".join(legs) + ") при потолках 6/8/10/12 против близнецов при потолке 15 на нынешнем ядре; доход при ликвидации = закрытая часть окна + отметка открытых циклов на конец окна; "
                                    "драйвер по сторонам, история без стоп-аута, депозит 1e7",
                            units={"деньги": "единицы счёта документов; пол копилкой по часовым кривым (T-411)"}, window="2010-05-20..2022-05-01",
                            source="документы logs/t485_hist/pool (имена p06_ p08_ p10_ p12_, близнецы p15_; в gitignore): числа выписаны сюда")]
    out.append("UNITS: %d (%s)" % (len(units), ", ".join("%s %d" % (s, sum(1 for u in units if u["sym"] == s)) for s in sorted({u["sym"] for u in units}))))
    for part in (group_lines(units), cell_lines(units, (6, 8)), cell_lines(units, (6, 8, 10, 12)), earns_lines(units), pair_lines(units), cluster_lines(units)):
        out.extend(part)
    return out


def dump_units(units: list, path: str) -> None:
    """The units as a JSON list of their KEEP fields."""
    with open(path, "w", encoding="utf-8") as f:
        json.dump([{k: u[k] for k in KEEP} for u in units], f)


def load_units(paths: list) -> list:
    """The units of several dumps, in the order of the files."""
    out = []
    for p in paths:
        with open(p, encoding="utf-8") as f:
            out.extend(json.load(f))
    return out


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--legs", default="AUDCAD,EURUSD,NZDCHF,NZDUSD,USDCAD")
    ap.add_argument("--dump", metavar="FILE", help="write the units of the computed legs to FILE (JSON) as well")
    ap.add_argument("--load", nargs="+", metavar="FILE", help="build the report from dumps instead of computing the legs")
    ap.add_argument("--self-test", action="store_true")
    return ap


def self_test() -> int:
    def check(cond, msg):
        if not cond:
            raise AssertionError(msg)

    def mk(sym, era, ceiling, ip, il, cp, cl, tp, tl, yp=0.5, yl=0.5, fp=100.0, fl=50.0):
        """income = closed + terminal on both sides; the floors fp (twin) and fl (lowered)."""
        return {"sym": sym, "era": era, "ceiling": ceiling, "name": "p%02d_x" % ceiling, "parent": "f_x", "m_par": {"income": cp + tp, "floor": fp, "yearly": yp, "closed": cp, "terminal": tp, "trades": 10},
                "m_low": {"income": cl + tl, "floor": fl, "yearly": yl, "closed": cl, "terminal": tl, "trades": 10}}
    # units (income = closed + end mark; the floors 100 -> x; the yearly ratio of the twin -> of the lowered document):
    #   A S1 early c6 : twin earns  120 (100 + 20), lowered 105 (80 + 25): d income -15 = closed -20 + end mark +5;  0.5 -> 0.3 loss; floor x0.5
    #   B S1 early c8 : twin earns   70 (60 + 10),  lowered  55 (50 + 5) : -15 = -10 + -5;                          0.4 -> 0.5 win;  floor x0.4
    #   C S1 mid   c6 : twin loses -200 (-50 - 150), lowered -130 (-80 - 50): +70 = -30 + 100;                      0.1 -> 0.3 win;  floor x0.8
    #   D S2 early c10: twin loses  -10 (-10 + 0),  lowered -11 (-14 + 3): -1 = -4 + 3;                             0.2 -> 0.2 tie;  floor x1.0
    #   E S2 mid   c12: twin earns   35 (30 + 5),   lowered  20 (40 - 20): -15 = +10 + -25;                         0.3 -> 0.1 loss; floor x0.2
    #   F S2 mid   c8 : twin loses   -5 (-3 - 2),   lowered   7 (3 + 4)  : +12 = +6 + 6;                            -0.1 -> 0.2 win; floor x0.6
    A = mk("S1", "early", 6, 0, 0, 100.0, 80.0, 20.0, 25.0, 0.5, 0.3, 100.0, 50.0)
    B = mk("S1", "early", 8, 0, 0, 60.0, 50.0, 10.0, 5.0, 0.4, 0.5, 100.0, 40.0)
    C = mk("S1", "mid", 6, 0, 0, -50.0, -80.0, -150.0, -50.0, 0.1, 0.3, 100.0, 80.0)
    D = mk("S2", "early", 10, 0, 0, -10.0, -14.0, 0.0, 3.0, 0.2, 0.2, 100.0, 100.0)
    E = mk("S2", "mid", 12, 0, 0, 30.0, 40.0, 5.0, -20.0, 0.3, 0.1, 100.0, 20.0)
    F = mk("S2", "mid", 8, 0, 0, -3.0, 3.0, -2.0, 4.0, -0.1, 0.2, 100.0, 60.0)
    U = [A, B, C, D, E, F]
    check(_d(A, "income") == -15.0 and _d(A, "closed") == -20.0 and _d(A, "terminal") == 5.0 and _d(C, "income") == 70.0, "the changes")
    check(_wlt(U) == (3, 2, 1) and _wlt([A]) == (0, 1, 0) and _wlt([]) == (0, 0, 0), _wlt(U))
    check(_sums(U) == (36.0, -48.0, 84.0, 0), _sums(U))
    gl = group_lines(U)
    check(gl[0].startswith("MONEY BY CEILING GROUP (") and len(gl) == 5, gl)
    check(gl[2].split() == ["6+8", "|", "4", "|", "52", "|", "-54", "|", "106", "|", "3", "/", "1", "/", "0", "|", "x0.55", "|", "0"], gl[2])                                # A B C F
    check(gl[3].split() == ["10+12", "|", "2", "|", "-16", "|", "6", "|", "-22", "|", "0", "/", "1", "/", "1", "|", "x0.60", "|", "0"], gl[3])                              # D E
    check(gl[4].split() == ["all", "|", "6", "|", "36", "|", "-48", "|", "84", "|", "3", "/", "2", "/", "1", "|", "x0.55", "|", "0"], gl[4])
    G = {"sym": "S1", "era": "early", "ceiling": 6, "name": "p06_g", "m_par": {"income": 10.0, "floor": 100.0, "yearly": 0.5, "trades": 10}, "m_low": {"income": 4.0, "floor": 50.0, "yearly": 0.5, "trades": 10}}
    check(_sums([A, G]) == (-21.0, -20.0, 5.0, 1) and group_lines([A, G])[2].split()[-1] == "1", "a unit without the split is counted apart and its income still counts")
    cl = cell_lines(U, (6, 8))
    check(cl[0] == "MONEY BY PAIR AND WINDOW (ceilings 6+8; lowered minus twin):" and len(cl) == 6, cl)
    check(cl[2].split() == ["S1", "|", "early", "|", "2", "|", "-30", "|", "-30", "|", "0", "|", "1", "/", "1", "/", "0"], cl[2])
    check(cl[3].split() == ["S1", "|", "mid", "|", "1", "|", "70", "|", "-30", "|", "100", "|", "1", "/", "0", "/", "0"], cl[3])
    check(cl[4].split() == ["S2", "|", "mid", "|", "1", "|", "12", "|", "6", "|", "6", "|", "1", "/", "0", "/", "0"], cl[4])
    check(cl[5] == "  cells with a negative change: of the income 1, of the closed part 2, of the end mark 0, of 3 cells", cl[5])
    ca = cell_lines(U, (6, 8, 10, 12))
    check(ca[0].startswith("MONEY BY PAIR AND WINDOW (ceilings 6+8+10+12;") and len(ca) == 7 and ca[-1] == "  cells with a negative change: of the income 3, of the closed part 3, of the end mark 1, of 4 cells", ca)
    check(ca[4].split() == ["S2", "|", "early", "|", "1", "|", "-1", "|", "-4", "|", "3", "|", "0", "/", "0", "/", "1"] and ca[5].split() == ["S2", "|", "mid", "|", "2", "|", "-3", "|", "16", "|", "-19", "|", "1", "/", "1", "/", "0"], ca)
    el = earns_lines(U)
    check(el[0].startswith("TWINS THAT EARN APART (") and len(el) == 6, el)
    check(el[2].split() == ["6+8", "|", "earns", "|", "2", "|", "1", "/", "1", "/", "0", "|", "50.0%", "|", "-30", "|", "-30", "|", "0", "|", "x0.45"], el[2])
    check(el[3].split() == ["6+8", "|", "loses", "|", "2", "|", "2", "/", "0", "/", "0", "|", "100.0%", "|", "82", "|", "-24", "|", "106", "|", "x0.70"], el[3])
    check(el[4].split() == ["all", "|", "earns", "|", "3", "|", "1", "/", "2", "/", "0", "|", "33.3%", "|", "-45", "|", "-20", "|", "-25", "|", "x0.40"], el[4])
    check(el[5].split() == ["all", "|", "loses", "|", "3", "|", "2", "/", "0", "/", "1", "|", "100.0%", "|", "81", "|", "-28", "|", "109", "|", "x0.80"], el[5])
    zero = mk("S1", "early", 6, 0, 0, 0.0, 0.0, 0.0, 0.0)                                                          # a twin with income exactly 0 loses
    check(earns_lines([zero])[2].split()[2] == "loses", earns_lines([zero]))
    check(cell_lines([zero], (6,))[-1] == "  cells with a negative change: of the income 0, of the closed part 0, of the end mark 0, of 1 cells", "a zero change is not negative")
    pl = pair_lines(U)
    check(pl[0].startswith("MONEY BY PAIR (all four ceilings") and len(pl) == 4, pl)
    check(pl[2].split() == ["S1", "|", "3", "|", "x0.50", "|", "40", "|", "-60", "|", "100", "|", "2", "/", "1", "/", "0"], pl[2])                # d income -15 - 15 + 70; closed -20 - 10 - 30; end mark +5 - 5 + 100
    check(pl[3].split() == ["S2", "|", "3", "|", "x0.60", "|", "-4", "|", "12", "|", "-16", "|", "1", "/", "1", "/", "1"], pl[3])                  # d income -1 - 15 + 12; closed -4 + 10 + 6; end mark +3 - 25 + 6

    def cell_units(sym, era, verdicts):
        out = []
        for v in verdicts:
            yp, yl = {"w": (0.1, 0.5), "l": (0.5, 0.1), "t": (0.2, 0.2)}[v]
            out.append(mk(sym, era, 6, 0, 0, 1.0, 1.0, 0.0, 0.0, yp, yl))
        return out
    cu = cell_units("X", "early", "wwww") + cell_units("X", "mid", "lllw") + cell_units("Y", "early", "wwww") + cell_units("Y", "mid", "wwll") + cell_units("Z", "early", "www") + cell_units("Z", "mid", "wwwt")
    cc = cluster_lines(cu)
    check(cc[0].startswith("CELL MAJORITIES (all four ceilings; cells = pair x window with at least 4 decided units;") and len(cc) == 3, cc)
    check(cc[2].split() == ["4", "|", "2", "|", "1", "|", "1", "|", "1.000"], cc[2])                                   # X early won, X mid lost, Y early won, Y mid tied; Z early has 3 decided, Z mid 3 decided and a tie: not counted
    check(cluster_lines(cell_units("A", "early", "wwww") + cell_units("A", "mid", "wwww") + cell_units("B", "early", "wwww") + cell_units("B", "mid", "wwww"))[2].split() == ["4", "|", "4", "|", "0", "|", "0", "|", "0.125"], "4 won cells: p = 2 / 16")
    check(cluster_lines(cell_units("A", "early", "wwww") + cell_units("B", "early", "wwww") + cell_units("C", "early", "wwww") + cell_units("D", "early", "wwll"))[2].split() == ["4", "|", "3", "|", "0", "|", "1", "|", "0.250"], "three won cells and a tied one: p = 2 / 8 over the three")
    check(cluster_lines([])[2].split() == ["0", "|", "0", "|", "0", "|", "0", "|", "-"], "no units")
    rp = build_report(U, ["S1", "S2"], now="2026-10-17 00:00")
    check(rp[0] == "T-594: THE MONEY OF THE PAIRED CEILING COMPARISON, INCOME IN ITS TWO PARTS (scripts/t594_ceiling_money.py, 2026-10-17 00:00)" and rp[1].startswith("ПРОИСХОЖДЕНИЕ:") and "(S1, S2)" in rp[1]
          and rp[2] == "UNITS: 6 (S1 3, S2 3)", rp[:3])
    heads = ["MONEY BY CEILING GROUP", "MONEY BY PAIR AND WINDOW (ceilings 6+8;", "MONEY BY PAIR AND WINDOW (ceilings 6+8+10+12;", "TWINS THAT EARN APART", "MONEY BY PAIR (all four", "CELL MAJORITIES"]
    pos = [next(i for i, x in enumerate(rp) if x.startswith(h)) for h in heads]
    check(pos == sorted(pos) and len(set(pos)) == 6, pos)
    check(build_parser().parse_args([]).legs == "AUDCAD,EURUSD,NZDCHF,NZDUSD,USDCAD" and build_parser().parse_args(["--legs", "GBPCAD"]).legs == "GBPCAD", "parser")
    check(build_parser().parse_args(["--dump", "x.json"]).dump == "x.json" and build_parser().parse_args(["--load", "a.json", "b.json"]).load == ["a.json", "b.json"] and build_parser().parse_args([]).load is None, "parser: dump and load")
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        fa, fb = os.path.join(td, "a.json"), os.path.join(td, "b.json")
        extra = dict(A, parent="f_a", payload="not kept")
        dump_units([extra, B], fa)
        dump_units([C], fb)
        back = load_units([fa, fb])
        check([u["name"] for u in back] == ["p06_x", "p08_x", "p06_x"] and back[0]["parent"] == "f_a" and "payload" not in back[0] and set(back[0]) == set(KEEP) and back[0]["m_low"] == A["m_low"], back[0])
        check(load_units([fb, fa])[0]["sym"] == "S1" and load_units([fb, fa])[0]["era"] == "mid" and len(load_units([fa])) == 2, "the order of the files is kept")
        check(group_lines(load_units([fa, fb]))[2] == group_lines([A, B, C])[2], "a report from dumps equals the report from the units")
        with open(os.path.join(td, "e.json"), "w", encoding="utf-8") as f:
            json.dump([], f)
        check(load_units([os.path.join(td, "e.json")]) == [], "an empty dump")
    print("t594_ceiling_money self-test: OK")
    return 0


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    if a.self_test:
        return self_test()
    try:
        import psutil
        psutil.Process().nice(psutil.IDLE_PRIORITY_CLASS)
    except Exception:
        pass
    if a.load:
        units, missing = load_units(a.load), []
        legs = sorted({u["sym"] for u in units})
    else:
        legs = [x.upper() for x in a.legs.split(",") if x]
        units, missing, _twins = P.compare(legs, P.CEILINGS, metric=L.real_metric)
        if a.dump:
            dump_units(units, a.dump)
    print("\n".join(build_report(units, legs)))
    if missing:
        print("MISSING DOCUMENTS: %d" % len(missing))
    return 0


if __name__ == "__main__":
    sys.exit(main())
