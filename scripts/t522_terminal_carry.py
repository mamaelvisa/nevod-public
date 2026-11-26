# -*- coding: utf-8 -*-
"""T-522 (dw-03 H1): how much does reading a CLOSED hour as floating 0 move the T-514, T-516 and T-517 cells?

The defect (docs/reports/cloud_dw-03-lab-instruments-review.md, read in the code and reproduced): scripts/t508_floor_levers._leg reads a closed hour (None in floating_close) as floating 0, and measure() books
the liquidation income as closed profit + the floating of the LAST hour of the cut. Both Dukascopy common windows end on a closed hour (early 2014-12-01 00:00, mid 2022-05-01 = a Sunday), so a basket that stands
open at the end of the window never reaches the income. The piggy FLOOR is not touched (the drawdown is read on the live hours).

This instrument measures the size of that effect and nothing else: the same stored run documents are measured twice, as published and with the last live floating value CARRIED over the closed hours
(`_carry`), the margin column and the cycles untouched. Read-only: no engine run, no file written except with --write.

    python -X utf8 scripts/t522_terminal_carry.py --run [--symbols USDJPY,USDCAD,...] [--write docs/reports/T522_terminal_carry.txt]
    python -X utf8 scripts/t522_terminal_carry.py --self-test

Output: per arm the paired counts (win-loss-tie against the control) and the median ratio change, published against carried, and the list of cells whose verdict flipped. Cells whose document has no
per-side curves cannot be corrected here and are counted as 'not correctable' (the farm 'ours' documents may be among them).
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def _carry(arr) -> list:
    """The floating column with every closed hour (None) replaced by the last live value before it (0.0 before the first live hour)."""
    out, last = [], 0.0
    for v in arr or []:
        if v is not None:
            last = float(v)
        out.append(last)
    return out


def leg_carry(doc: dict, keep=("long", "short"), _orig=None) -> dict:
    """t508_floor_levers._leg with the closed hours carried: hours (epoch, floating, margin) get the carried floating, margin and cycles stay as the original builds them."""
    import t508_floor_levers as T
    orig = _orig or T._leg
    leg = orig(doc, keep)
    sd = doc.get("sides")
    if not sd:
        return leg
    car = {k: _carry(sd[k]["floating_close"]) for k in keep}
    leg["hours"] = [(e, sum(car[k][i] if i < len(car[k]) else 0.0 for k in keep), m) for i, (e, _f, m) in enumerate(leg["hours"])]
    return leg


def leg_published(doc: dict, keep=("long", "short"), _orig=None) -> dict:
    """The reading BEFORE the T-522 fix: a closed hour (None) is floating 0. t508_floor_levers._leg carries the last live value since the fix, so the 'published' side of the comparison is rebuilt here
    (hours get the zero reading, margin and cycles stay as the current builder makes them)."""
    import t508_floor_levers as T
    leg = (_orig or T._leg)(doc, keep)
    sd = doc.get("sides")
    if not sd:
        return leg
    at = lambda arr, i: float(arr[i]) if i < len(arr) and arr[i] is not None else 0.0      # noqa: E731  # closed:ok this IS the published reading (T-522 compares it with the carry on purpose)
    leg["hours"] = [(e, sum(at(sd[k]["floating_close"], i) for k in keep), m) for i, (e, _f, m) in enumerate(leg["hours"])]
    return leg


def collect_both(symbols: list, log=print) -> list:
    """[{sym, era, arm, m0, c0, m1, c1, correctable}]: the arm and its control measured as published (0: closed hours read as floating 0, the reading before the T-522 fix) and with the
    carried terminal (1: the current builder)."""
    import t508_floor_levers as T
    import t514_lever_tournament as K
    orig = T._leg
    pub = lambda doc, keep=("long", "short"), _o=orig: leg_published(doc, keep, _o)      # noqa: E731
    rows = []
    for sym in symbols:
        docs = K.cell_docs(sym)
        for era in K.ERAS:
            cd = docs[era]
            if "control" not in cd:
                continue
            d0, a, b = cd["control"]
            T._leg = pub
            try:
                ctl0 = K.cell_metric(d0, a, b)
            finally:
                T._leg = orig
            ctl1 = K.cell_metric(d0, a, b)
            for arm in K.ARMS:
                if arm not in cd:
                    continue
                doc, a2, b2 = cd[arm]
                T._leg = pub
                try:
                    m0 = K.cell_metric(doc, a2, b2)
                finally:
                    T._leg = orig
                m1 = K.cell_metric(doc, a2, b2)
                rows.append({"sym": sym, "era": era, "arm": arm, "m0": m0, "c0": ctl0, "m1": m1, "c1": ctl1,
                             "correctable": bool(doc.get("sides")) and bool(d0.get("sides"))})
        log("[T-522] %s: измерено" % sym)
    return rows


def _med(v: list):
    v = sorted(x for x in v if x is not None)
    if not v:
        return None
    n = len(v)
    return v[n // 2] if n % 2 else 0.5 * (v[n // 2 - 1] + v[n // 2])


ROWS_PATH = os.path.join(ROOT, "logs", "t522", "rows.json")


def save_rows(rows: list, path: str = ROWS_PATH) -> None:
    """The measured cells as plain numbers (the per-cell metric dicts), so a later table or the T-517 re-judgement does not reload the multi-megabyte run documents."""
    import json
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False)


def load_rows(path: str = ROWS_PATH) -> list:
    import json
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def render(rows: list) -> str:
    import t514_lever_tournament as K
    import time
    L = ["T-522: ПЕРЕНОС ПОСЛЕДНЕГО ЖИВОГО ПЛАВАЮЩЕГО ЧЕРЕЗ ЗАКРЫТЫЕ ЧАСЫ (dw-03 H1), опубликовано против с переносом",
         "ПРОИСХОЖДЕНИЕ: scripts/t522_terminal_carry.py --run, %s; сохранённые документы прогонов T-514, T-516, T-517 (чемпионы по карточкам, книга robo, единицы счёта), пол - машина копилки (T-411) на часовых кривых; "
         "'опубликовано' = закрытый час читается как плавающий 0, 'с переносом' = последнее живое значение" % time.strftime("%Y-%m-%d %H:%M"), ""]
    arms = [a for a in K.ARMS if any(r["arm"] == a for r in rows)]
    L.append("ПО ЭПОХАМ (выиграла-проиграла-ничья против контроля; опубликовано -> с переносом):")
    for arm in arms:
        parts = []
        for era in K.ERAS:
            rs = [r for r in rows if r["arm"] == arm and r["era"] == era]
            c0, c1 = {"win": 0, "loss": 0, "tie": 0}, {"win": 0, "loss": 0, "tie": 0}
            for r in rs:
                v0 = K.verdict(r["c0"]["yearly"], r["m0"]["yearly"])
                v1 = K.verdict(r["c1"]["yearly"], r["m1"]["yearly"])
                if v0:
                    c0[v0] += 1
                if v1:
                    c1[v1] += 1
            parts.append("%s %d-%d-%d -> %d-%d-%d" % (era, c0["win"], c0["loss"], c0["tie"], c1["win"], c1["loss"], c1["tie"]) if rs else "%s -" % era)
        L.append("  %-7s %s" % (arm, " | ".join(parts)))
    L.append("")
    L.append("%-8s %4s | %-22s | %-22s | %9s %9s | %s" % ("рука", "яч.", "опубл. (в-п-н)", "с переносом (в-п-н)", "медРатио0", "медРатио1", "сменили вердикт"))
    flips = []
    for arm in arms:
        rs = [r for r in rows if r["arm"] == arm]
        cnt = {0: {"win": 0, "loss": 0, "tie": 0}, 1: {"win": 0, "loss": 0, "tie": 0}}
        dr0, dr1 = [], []
        for r in rs:
            v0 = K.verdict(r["c0"]["yearly"], r["m0"]["yearly"])
            v1 = K.verdict(r["c1"]["yearly"], r["m1"]["yearly"])
            if v0:
                cnt[0][v0] += 1
            if v1:
                cnt[1][v1] += 1
            if r["c0"]["yearly"] and r["c0"]["yearly"] > 0 and r["m0"]["yearly"] is not None:
                dr0.append(r["m0"]["yearly"] / r["c0"]["yearly"] - 1.0)
            if r["c1"]["yearly"] and r["c1"]["yearly"] > 0 and r["m1"]["yearly"] is not None:
                dr1.append(r["m1"]["yearly"] / r["c1"]["yearly"] - 1.0)
            if v0 != v1:
                flips.append((r, v0, v1))
        f = lambda c: "%2d-%2d-%2d" % (c["win"], c["loss"], c["tie"])      # noqa: E731
        md0, md1 = _med(dr0), _med(dr1)
        L.append("%-8s %4d | %-22s | %-22s | %8.1f%% %8.1f%% | %d" % (arm, len(rs), f(cnt[0]), f(cnt[1]), 100 * (md0 or 0.0), 100 * (md1 or 0.0), sum(1 for x in flips if x[0]["arm"] == arm)))
    nc = sum(1 for r in rows if not r["correctable"])
    L += ["", "ячеек всего %d, из них без кривых по сторонам (поправка к ним неприменима, числа равны): %d" % (len(rows), nc)]
    # the size of the effect on the income itself
    di_arm = [(r["m1"]["income"] - r["m0"]["income"]) / r["c0"]["income"] for r in rows if r["c0"]["income"] > 0]
    di_ctl = [(r["c1"]["income"] - r["c0"]["income"]) / r["c0"]["income"] for r in rows if r["c0"]["income"] > 0]
    L.append("сдвиг дохода от переноса, доля дохода контроля: рука медиана %.2f%% (мин %.2f%%, макс %.2f%%), контроль медиана %.2f%% (мин %.2f%%, макс %.2f%%)" % (
        100 * (_med(di_arm) or 0.0), 100 * min(di_arm or [0.0]), 100 * max(di_arm or [0.0]), 100 * (_med(di_ctl) or 0.0), 100 * min(di_ctl or [0.0]), 100 * max(di_ctl or [0.0])))
    L += ["", "ЯЧЕЙКИ, ГДЕ ВЕРДИКТ СМЕНИЛСЯ (%d):" % len(flips)]
    for r, v0, v1 in flips:
        L.append("  %-7s %-5s %-6s %s -> %s   ратио руки %.3f -> %.3f, контроля %.3f -> %.3f" % (
            r["sym"], r["era"], r["arm"], v0, v1, r["m0"]["yearly"] or 0, r["m1"]["yearly"] or 0, r["c0"]["yearly"] or 0, r["c1"]["yearly"] or 0))
    return "\n".join(L)


def self_test() -> int:
    import t508_floor_levers as T
    # a one-side run of 6 hours: live, live, closed, closed, live, closed (the LAST hour closed); one basket stands at -500 over the weekend
    doc = {"sides": {"long": {"hour_epoch": [0, 3600, 7200, 10800, 14400, 18000], "floating_close": [-100.0, -500.0, None, None, -400.0, None], "margin_close": [10.0, 10.0, None, None, 10.0, None]},
                     "short": {"hour_epoch": [0, 3600, 7200, 10800, 14400, 18000], "floating_close": [0.0, 0.0, None, None, 0.0, None], "margin_close": [0.0, 0.0, None, None, 0.0, None]}},
           "cycles_raw": []}
    assert _carry([None, 1.0, None, None, 2.0, None]) == [0.0, 1.0, 1.0, 1.0, 2.0, 2.0]
    now = T._leg(doc)                                                               # the current builder carries
    published = leg_published(doc)
    carried = leg_carry(doc)
    assert published["hours"][-1][1] == 0.0, published["hours"][-1]                 # the published reading: the standing floating vanishes on the closed last hour
    assert now["hours"] == carried["hours"] and carried["hours"][-1][1] == -400.0 and carried["hours"][2][1] == -500.0 and carried["hours"][3][1] == -500.0, carried["hours"]
    m0, m1 = T.measure(published), T.measure(carried)
    assert m1["income"] - m0["income"] == -400.0, (m0["income"], m1["income"])        # the income now carries the basket that was open at the end
    # a run that ends on a LIVE hour is not touched
    doc2 = {"sides": {"long": {"hour_epoch": [0, 3600, 7200], "floating_close": [-100.0, None, -300.0], "margin_close": [10.0, None, 10.0]},
                      "short": {"hour_epoch": [0, 3600, 7200], "floating_close": [0.0, None, 0.0], "margin_close": [0.0, None, 0.0]}}, "cycles_raw": []}
    assert T.measure(leg_published(doc2))["income"] == T.measure(T._leg(doc2))["income"] == T.measure(leg_carry(doc2))["income"] == -300.0
    # a document without per-side curves is returned as the original builds it
    doc3 = {"leg": {"hours": [(0, -1.0, 0.0), (3600, 0.0, 0.0)], "cycles": []}}
    assert leg_carry(doc3)["hours"] == T._leg(doc3)["hours"]
    # the rows file round-trips and the by-era table and the flip list read it
    import tempfile
    row = {"sym": "X", "era": "early", "arm": "cap2", "m0": {"yearly": 0.5, "income": 10.0, "floor": 5.0}, "c0": {"yearly": 0.4, "income": 8.0, "floor": 5.0},
           "m1": {"yearly": 0.3, "income": 6.0, "floor": 5.0}, "c1": {"yearly": 0.4, "income": 8.0, "floor": 5.0}, "correctable": True}
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "rows.json")
        save_rows([row], p)
        assert load_rows(p) == [row]
    text = render([row])
    assert "early 1-0-0 -> 0-1-0" in text and "win -> loss" in text, text
    print("t522_terminal_carry self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--from-rows", action="store_true", help="render the table from logs/t522/rows.json (written by a full --run) without reloading the run documents")
    ap.add_argument("--symbols")
    ap.add_argument("--write")
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:                                          # noqa: BLE001
            pass
    if a.self_test:
        return self_test()
    if a.from_rows:
        text = render(load_rows())
        print(text)
        if a.write:
            with open(a.write, "w", encoding="utf-8", newline="\n") as f:
                f.write(text + "\n")
            print("записано: " + a.write)
        return 0
    if a.run:
        import t514_lever_tournament as K
        syms = [s for s in (a.symbols or ",".join(K.LEGS)).split(",") if s]
        rows = collect_both(syms)
        if not a.symbols:
            save_rows(rows)                                        # the full run only: a one-leg mini-run must not overwrite the corpus rows
        text = render(rows)
        print(text)
        if a.write:
            with open(a.write, "w", encoding="utf-8", newline="\n") as f:
                f.write(text + "\n")
            print("записано: " + a.write)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
