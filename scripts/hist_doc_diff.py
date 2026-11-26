# -*- coding: utf-8 -*-
"""TWO HISTORY RUN DOCUMENTS, COMPARED: identical cycle for cycle and hour for hour, or WHERE and by HOW MUCH they part.

WHY (T-523, 04.10.2026). A core fix (here R1, the idle re-alignment of the op_stop ladder in the fast walks) has to be judged on the cells the lab already published: re-run the same cell with the
fixed engine into a side directory (`t485_reserve.py --history-run SYM FROM TO --history-sub DIR`, or the lab's own driver through a worktree launcher) and put the two documents next to each other. The
first time this was done by hand (a scratch script of the night: three active cells of the T-528 pilot, two identical, one parted by ONE cycle of 2668, 0.196 of an income of 8 602, floor unchanged), and the
question comes back with every engine change, so it is an instrument.

What is compared (the keys every logs/t485_hist document carries): ticks, cycles_n, stop_out, leg, leg_min, sides, cycles_raw. For a pair of documents that part it prints which keys, how many cycles and
hourly rows differ, the first differing cycle with its fields, and the income / floor / trades / yearly ratio of both through the lab's own metric (t509_rank_transfer._metric), so that "parted" is read
in money, not in bytes. Exit code 0 = identical, 1 = parted, 2 = the documents cannot be compared (different symbol, window, arm or tick count: the INPUT differs, and an output comparison then says nothing - T-241).

    python -X utf8 scripts/hist_doc_diff.py A.json.gz B.json.gz
    python -X utf8 scripts/hist_doc_diff.py --self-test
"""
# table:ok - a comparison of two run documents, not a lever verdict
from __future__ import annotations

import argparse
import gzip
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

KEYS = ("ticks", "cycles_n", "stop_out", "leg", "leg_min", "sides", "cycles_raw")
INPUT_KEYS = ("symbol", "window", "arm", "ticks", "catalog", "run_id", "config_patch", "deposit")      # the champion (catalog, run_id), the patch and the deposit are INPUT too


def load(path: str) -> dict:
    if path.endswith(".gz"):
        with gzip.open(path, "rt", encoding="utf-8") as f:
            return json.load(f)
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


def compare(a: dict, b: dict) -> dict:
    """{"input": [differing input keys], "keys": [differing output keys], "cycles": n, "hours": n, "first_cycle": (index, fields) or None, "same": bool}."""
    out = {"input": [k for k in INPUT_KEYS if a.get(k) != b.get(k)], "keys": [], "cycles": 0, "hours": 0, "first_cycle": None, "cycles_money": 0, "cycles_common": 0, "same_money": False}
    if out["input"]:
        out["same"] = False
        return out
    out["keys"] = [k for k in KEYS if a.get(k) != b.get(k)]
    ca, cb = a.get("cycles_raw") or [], b.get("cycles_raw") or []
    diff = [i for i, (x, y) in enumerate(zip(ca, cb)) if x != y]
    out["cycles"] = len(diff) + abs(len(ca) - len(cb))
    if diff:
        i = diff[0]
        out["first_cycle"] = (i, {k: (ca[i].get(k), cb[i].get(k)) for k in set(ca[i]) | set(cb[i]) if ca[i].get(k) != cb[i].get(k)})
    ha, hb = (a.get("leg") or {}).get("hours") or [], (b.get("leg") or {}).get("hours") or []
    out["hours"] = sum(1 for x, y in zip(ha, hb) if x != y) + abs(len(ha) - len(hb))
    out["same"] = not out["keys"]
    # THE MONEY-RELEVANT HALF. A strict equality of two documents made years apart says "parted" for reasons that move no money: a field the newer cycle dict has (close_reason), and the closed hours of the
    # hourly curve (the older documents store 0.0 on a weekend hour, the newer carry the last live value, T-522.1: 11 572 rows of one GBPCAD cell, 11 027 of them Saturday and Sunday, the floor unchanged).
    # So the cycles are compared apart: the (time, profit) pairs of leg.cycles and the cycle records on the keys BOTH documents carry; the hourly rows stay a count.
    la, lb = (a.get("leg") or {}).get("cycles") or [], (b.get("leg") or {}).get("cycles") or []
    out["cycles_money"] = sum(1 for x, y in zip(la, lb) if x != y) + abs(len(la) - len(lb))
    out["cycles_common"] = sum(1 for x, y in zip(ca, cb) if any(x.get(k) != y.get(k) for k in set(x) & set(y))) + abs(len(ca) - len(cb))
    out["same_money"] = out["cycles_money"] == 0 and out["cycles_common"] == 0 and a.get("stop_out") == b.get("stop_out")
    return out


def money(doc: dict) -> dict | None:
    """income / floor / trades / yearly of a document through the lab's metric on ITS window; None when the metric cannot be read (a stripped document)."""
    try:
        import t508_floor_levers as T
        import t509_rank_transfer as K
        a, b = T._ep(doc["window"][0]), T._ep(doc["window"][1])
        return K._metric(doc, a, b)
    except Exception:                                           # noqa: BLE001
        return None


def render(a_path: str, b_path: str, a: dict, b: dict, c: dict, ma=None, mb=None) -> str:
    L = ["A: %s" % a_path, "B: %s" % b_path]
    if c["input"]:
        L.append("НЕ СРАВНИМЫ: входы различаются (%s); сравнение выхода при разном входе ничего не говорит" % ", ".join(c["input"]))
        return "\n".join(L) + "\n"
    if c["same"]:
        L.append("ИДЕНТИЧНЫ: циклов %s, часовых строк %s, тиков %s" % (a.get("cycles_n"), len((a.get("leg") or {}).get("hours") or []), a.get("ticks")))
    elif c["same_money"]:
        L.append("ЦИКЛЫ И ДЕНЬГИ ИДЕНТИЧНЫ (циклов %s, тиков %s); отличается только представление: ключи %s, часовых строк с отличием %d" % (a.get("cycles_n"), a.get("ticks"), ", ".join(c["keys"]), c["hours"]))
    else:
        L.append("РАЗОШЛИСЬ: ключи %s; циклов с отличием %d, часовых строк с отличием %d" % (", ".join(c["keys"]), c["cycles"], c["hours"]))
        if c["first_cycle"]:
            i, f = c["first_cycle"]
            L.append("  первый отличающийся цикл %d: %s" % (i, "; ".join("%s: %s | %s" % (k, str(v[0])[:40], str(v[1])[:40]) for k, v in sorted(f.items()))))
    if ma and mb:
        d = lambda k: mb[k] - ma[k]                             # noqa: E731
        L.append("  деньги A: доход %.4f, пол %.4f, сделок %s, годовое %.6f" % (ma["income"], ma["floor"], ma["trades"], ma["yearly"] or 0.0))
        L.append("  деньги B: доход %.4f, пол %.4f, сделок %s, годовое %.6f" % (mb["income"], mb["floor"], mb["trades"], mb["yearly"] or 0.0))
        L.append("  разница B - A: доход %+.4f (%+.5f%%), пол %+.4f, сделок %+d" % (d("income"), 100.0 * d("income") / abs(ma["income"]) if ma["income"] else 0.0, d("floor"), mb["trades"] - ma["trades"]))
    return "\n".join(L) + "\n"


def self_test() -> int:
    import copy
    base = {"symbol": "X", "window": ["2010-01-01", "2010-02-01"], "arm": "f_a", "ticks": 100, "cycles_n": 3, "stop_out": {"outcome": {}},
            "leg": {"hours": [[0, 0.0, 0.0], [3600, 1.0, 0.0], [7200, 2.0, 0.5]], "cycles": [[10, 1.0], [20, 2.0], [30, 3.0]]},
            "leg_min": {"hours": [[0, 0.0, 0.0]], "cycles": []}, "sides": {"long": {}, "short": {}},
            "cycles_raw": [{"direction": 1, "profit": 1.0, "levels": 2}, {"direction": -1, "profit": 2.0, "levels": 3}, {"direction": 1, "profit": 3.0, "levels": 1}]}
    same = compare(base, copy.deepcopy(base))
    assert same["same"] and not same["keys"] and same["cycles"] == 0 and same["hours"] == 0 and same["first_cycle"] is None, same
    part = copy.deepcopy(base)
    part["cycles_raw"][1]["profit"] = 2.25
    part["leg"]["hours"][2] = [7200, 2.25, 0.5]
    c = compare(base, part)
    assert not c["same"] and c["keys"] == ["leg", "cycles_raw"] and c["cycles"] == 1 and c["hours"] == 1 and c["first_cycle"] == (1, {"profit": (2.0, 2.25)}), c
    longer = copy.deepcopy(base)
    longer["cycles_raw"].append({"direction": 1, "profit": 4.0, "levels": 1})
    assert compare(base, longer)["cycles"] == 1                 # a cycle present in one document only counts as a difference
    rep = copy.deepcopy(base)
    rep["cycles_raw"][0]["close_reason"] = "tp"                # a field the newer cycle record has
    rep["leg"]["hours"][1] = [3600, 1.5, 0.0]                 # a changed hourly representation, the cycles untouched
    cr = compare(base, rep)
    assert not cr["same"] and cr["same_money"] and cr["cycles_money"] == 0 and cr["cycles_common"] == 0 and cr["hours"] == 1, cr
    assert "ЦИКЛЫ И ДЕНЬГИ ИДЕНТИЧНЫ" in render("A", "B", base, rep, cr) and not compare(base, part)["same_money"] and compare(base, part)["cycles_common"] == 1 and compare(base, part)["cycles_money"] == 0
    lp = copy.deepcopy(base)
    lp["leg"]["cycles"][1] = [20, 2.5]                          # a (time, profit) pair of the leg moved: money moved
    clp = compare(base, lp)
    assert clp["cycles_money"] == 1 and clp["cycles_common"] == 0 and not clp["same_money"], clp
    so = copy.deepcopy(base)
    so["stop_out"] = {"outcome": {"x": 1}}
    assert not compare(base, so)["same_money"]                  # another stop-out outcome moves money
    shorter = copy.deepcopy(base)
    shorter["leg"]["cycles"] = shorter["leg"]["cycles"][:2]
    assert compare(base, shorter)["cycles_money"] == 1 and not compare(base, shorter)["same_money"]
    longh = copy.deepcopy(base)
    longh["leg"]["hours"].append([10800, 3.0, 0.5])
    assert compare(base, longh)["hours"] == 1 and "leg" in compare(base, longh)["keys"]      # an hourly row present in one document only counts too
    lv = copy.deepcopy(base)
    lv["cycles_raw"][0]["levels"] = 9                           # a difference in a field other than the profit is a difference
    cl = compare(base, lv)
    assert cl["cycles"] == 1 and cl["first_cycle"] == (0, {"levels": (2, 9)}) and cl["keys"] == ["cycles_raw"], cl
    other = copy.deepcopy(base)
    other["ticks"] = 101
    o = compare(base, other)
    assert not o["same"] and o["input"] == ["ticks"] and not o["keys"], o            # another input: not comparable, the outputs are not even looked at
    wrong = copy.deepcopy(base)
    wrong["arm"] = "f_b"
    assert compare(base, wrong)["input"] == ["arm"]
    champ_a = dict(copy.deepcopy(base), catalog="C1", run_id="aaaa1111", config_patch={"x": 1}, deposit=1e7)
    for key, val in (("catalog", "C2"), ("run_id", "bbbb2222"), ("config_patch", {"x": 2}), ("deposit", 5e6)):    # another champion, patch or deposit: the outputs are not comparable
        champ_b = copy.deepcopy(champ_a)
        champ_b[key] = val
        assert compare(champ_a, champ_b)["input"] == [key], key
    assert compare(champ_a, copy.deepcopy(champ_a))["same"]
    txt = render("A", "B", base, part, c, {"income": 100.0, "floor": 50.0, "trades": 3, "yearly": 0.5}, {"income": 100.25, "floor": 50.0, "trades": 3, "yearly": 0.5025})
    assert "РАЗОШЛИСЬ" in txt and "первый отличающийся цикл 1" in txt and "+0.2500 (+0.25000%)" in txt, txt
    assert "ИДЕНТИЧНЫ" in render("A", "B", base, base, same) and "НЕ СРАВНИМЫ" in render("A", "B", base, other, o)
    import tempfile
    d = tempfile.mkdtemp(prefix="hist_doc_diff_")
    p = os.path.join(d, "a.json.gz")
    with gzip.open(p, "wt", encoding="utf-8") as f:
        json.dump(base, f)
    q = os.path.join(d, "b.json")
    with io.open(q, "w", encoding="utf-8") as f:
        json.dump(base, f)
    assert load(p) == base and load(q) == base                      # both storage forms are read
    neg = render("A", "B", base, part, c, {"income": -100.0, "floor": 50.0, "trades": 3, "yearly": -0.5}, {"income": -100.25, "floor": 50.0, "trades": 3, "yearly": -0.5025})
    assert "-0.2500 (-0.25000%)" in neg, neg                        # the relative change is read against the size of a NEGATIVE income, not its sign
    r = os.path.join(d, "c.json")
    with io.open(r, "w", encoding="utf-8") as f:
        json.dump(part, f)
    s = os.path.join(d, "d.json")
    with io.open(s, "w", encoding="utf-8") as f:
        json.dump(other, f)
    so, buf = sys.stdout, io.StringIO()
    sys.stdout = buf
    try:
        codes = (main([p, q]), main([p, r]), main([p, s]))
    finally:
        sys.stdout = so
    assert codes == (0, 1, 2), codes                                # identical, parted, not comparable
    print("hist_doc_diff self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("a", nargs="?")
    ap.add_argument("b", nargs="?")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if not (a.a and a.b):
        ap.print_help()
        return 0
    da, db = load(a.a), load(a.b)
    c = compare(da, db)
    print(render(a.a, a.b, da, db, c, money(da), money(db)), end="")
    return 2 if c["input"] else (0 if c["same"] else 1)


if __name__ == "__main__":
    sys.exit(main())
