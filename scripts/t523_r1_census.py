# -*- coding: utf-8 -*-
"""T-523, THE DEBT THAT IS LEFT: R1 of the core on the PUBLISHED champion cells of the legs the agent's census did not cover (GBPCAD, NZDCHF, AUDCAD, GBPNZD, EURUSD), early and mid.

R1 (04.10.2026): the fast walks skipped the idle re-alignment of the op_stop ladder. The agent measured it on 10 of the 14 early/mid cells of the first seven legs (zero in money) and I on three cells of the
T-528 pilot (one cycle of 2668, 0.0023% of income). The published cells of the other legs (GBPCAD, NZDCHF, the three new legs of 01-02.10) were not checked, and T-523 stays open for them (accept 6).

Each cell: the stored champion document logs/t485_hist/<SYM>_<from>_<to>.json.gz (made by the engine BEFORE the merge) is set against a fresh run of the SAME champion on the SAME window by the engine of master
(R1 in), written to logs/t485_hist/t523census/ (never over the stored one), and compared by scripts/hist_doc_diff.py: identical cycle for cycle and hour for hour, or the cycles and the money that moved.

    python -X utf8 scripts/t523_r1_census.py --run early      # five cells, 10 GB each (run them one at a time; the lab's rule is one heavy driver)
    python -X utf8 scripts/t523_r1_census.py --run mid        # five cells, up to 28 GB each (GBPCAD): NOT beside a running pilot
    python -X utf8 scripts/t523_r1_census.py --report --write docs/reports/T523_r1_census.txt
    python -X utf8 scripts/t523_r1_census.py --self-test
"""
# table:ok - a census of identical-or-parted engine runs, not a lever verdict
from __future__ import annotations

import argparse
import io
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

LEGS = ("GBPCAD", "NZDCHF", "AUDCAD", "GBPNZD", "EURUSD")
# The PUBLISHED cells of these five legs (T-508): early 2010-05-20..2015-02-01 and mid 2014-04-01..2022-05-01. The mid window of the first launch (2015-01-20, the T-528 pilot's) was an ASSUMPTION about a name:
# the stored documents carry the longer one, the first chain refused all five cells ("нет сохранённого документа") and ran nothing - the guard did its job; the window is read off the files now.
WINDOWS = {"early": ("2010-05-20", "2015-02-01"), "mid": ("2014-04-01", "2022-05-01")}
SUB = "t523census"
HIST = os.path.join(ROOT, "logs", "t485_hist")


def stored_path(sym: str, era: str) -> str:
    a, b = WINDOWS[era]
    return os.path.join(HIST, "%s_%s_%s.json.gz" % (sym, a, b))


def census_path(sym: str, era: str) -> str:
    a, b = WINDOWS[era]
    return os.path.join(HIST, SUB, "%s_%s_%s.json.gz" % (sym, a, b))


def _history_run(sym: str, a: str, b: str) -> int:
    """The real engine run of one cell: the champion on the window, into the side directory. Injectable in run_cells, so that a self-test (or a mutant of it) never starts an engine."""
    return subprocess.run([sys.executable, "-u", "-X", "utf8", os.path.join(ROOT, "scripts", "t485_reserve.py"), "--history-run", sym, a, b, "--history-sub", SUB], cwd=ROOT).returncode


def run_cells(eras: list, log=print, runner=None) -> int:
    """The fresh runs, one at a time, resumable (a cell with a census document is not run again). Returns the number of cells that did not come out."""
    runner = runner or _history_run
    bad = 0
    for era in eras:
        for sym in LEGS:
            out = census_path(sym, era)
            if os.path.exists(out):
                log("[R1] %s %s: есть, пропуск" % (sym, era))
                continue
            if not os.path.exists(stored_path(sym, era)):
                log("[R1] %s %s: нет сохранённого документа %s" % (sym, era, stored_path(sym, era)))
                bad += 1
                continue
            a, b = WINDOWS[era]
            t0 = time.time()
            rc = runner(sym, a, b)
            ok = rc == 0 and os.path.exists(out)
            log("[R1] %s %s: %s за %.0f с" % (sym, era, "готово" if ok else "НЕ ВЫШЛО (код %s)" % rc, time.time() - t0))
            bad += 0 if ok else 1
    return bad


def row_of(sym: str, era: str, stored: dict, fresh: dict, money_a=None, money_b=None) -> dict:
    """One census row from two loaded documents (pure; `money_*` are the lab's metric of each, None when unreadable)."""
    import hist_doc_diff as D
    c = D.compare(stored, fresh)
    # identical = the cycles and the money, NOT the whole document: documents made years apart differ in a cycle field (close_reason) and in the closed hours of the hourly curve (T-522.1) without any
    # money moving (GBPCAD early: 11 572 hourly rows, 11 027 of them Saturday and Sunday, every cycle equal, income and floor equal) - hist_doc_diff.compare names the money half apart
    row = {"symbol": sym, "era": era, "same": c["same_money"], "strict_same": c["same"], "comparable": not c["input"], "input": c["input"], "cycles": c["cycles_money"], "cycles_common": c["cycles_common"],
           "hours": c["hours"], "first_cycle": c["first_cycle"], "cycles_n": stored.get("cycles_n"), "income_a": None, "income_b": None, "floor_a": None, "floor_b": None, "rel_income": None}
    if money_a and money_b:
        row.update(income_a=money_a["income"], income_b=money_b["income"], floor_a=money_a["floor"], floor_b=money_b["floor"])
        row["rel_income"] = (100.0 * (money_b["income"] - money_a["income"]) / abs(money_a["income"])) if money_a["income"] else 0.0
    return row


def census_rows() -> list:
    import hist_doc_diff as D
    rows = []
    for era in ("early", "mid"):
        for sym in LEGS:
            sp, cp = stored_path(sym, era), census_path(sym, era)
            if not (os.path.exists(sp) and os.path.exists(cp)):
                rows.append({"symbol": sym, "era": era, "missing": True})
                continue
            a, b = D.load(sp), D.load(cp)
            rows.append(row_of(sym, era, a, b, D.money(a), D.money(b)))
    return rows


def summary(rows: list) -> dict:
    have = [r for r in rows if not r.get("missing")]
    same = [r for r in have if r["comparable"] and r["same"]]
    parted = [r for r in have if r["comparable"] and not r["same"]]
    hours_only = sum(1 for r in same if r["hours"])
    noncomp = [r for r in have if not r["comparable"]]
    rels = [abs(r["rel_income"]) for r in parted if r["rel_income"] is not None]
    return {"cells": len(rows), "done": len(have), "same": len(same), "parted": len(parted), "not_comparable": len(noncomp), "missing": len(rows) - len(have),
            "hours_only": hours_only, "max_rel_income": max(rels) if rels else 0.0, "floor_moved": sum(1 for r in parted if r["floor_a"] is not None and abs(r["floor_b"] - r["floor_a"]) > 1e-9),
            "cycles_moved": sum(r["cycles"] for r in parted)}


def render(rows: list, s: dict) -> str:
    L = ["T-523 R1 НА ОПУБЛИКОВАННЫХ ЯЧЕЙКАХ ЧЕМПИОНОВ (долг): сохранённый документ (движок ДО слияния) против нового прогона того же чемпиона на том же окне движком master",
         "ПРОИСХОЖДЕНИЕ: scripts/t523_r1_census.py, %s; сохранённые документы logs/t485_hist, новые logs/t485_hist/t523census (t485_reserve --history-run), сравнение scripts/hist_doc_diff.py; окна early 2010-05-20..2015-02-01 и mid 2014-04-01..2022-05-01 (окна сохранённых документов), профиль lab" % time.strftime("%Y-%m-%d %H:%M"),
         "", "  пара    эпоха  циклов   итог                                       доход до -> после                    пол до -> после"]
    for r in rows:
        if r.get("missing"):
            L.append("  %-7s %-5s  -        НЕТ ДОКУМЕНТА (прогон не сделан)" % (r["symbol"], r["era"]))
            continue
        if not r["comparable"]:
            L.append("  %-7s %-5s  %-7s  НЕ СРАВНИМЫ: входы различаются (%s)" % (r["symbol"], r["era"], r["cycles_n"], ", ".join(r["input"])))
            continue
        if r["same"]:
            L.append("  %-7s %-5s  %-7s  ЦИКЛЫ И ДЕНЬГИ ИДЕНТИЧНЫ (часовых строк с отличием %d)  %.4f -> %.4f                  %.4f -> %.4f"
                     % (r["symbol"], r["era"], r["cycles_n"], r["hours"], r["income_a"] or 0.0, r["income_b"] or 0.0, r["floor_a"] or 0.0, r["floor_b"] or 0.0))
        else:
            L.append("  %-7s %-5s  %-7s  РАЗОШЛАСЬ: циклов с отличием %d (записей %d), часовых строк %d     %.4f -> %.4f (%+.5f%%)     %.4f -> %.4f"
                     % (r["symbol"], r["era"], r["cycles_n"], r["cycles"], r["cycles_common"], r["hours"], r["income_a"] or 0.0, r["income_b"] or 0.0, r["rel_income"] or 0.0, r["floor_a"] or 0.0, r["floor_b"] or 0.0))
    L += ["", "ИТОГ: ячеек %d, прогнано %d: циклы и деньги идентичны у %d (у %d из них отличается лишь представление часовой кривой), разошлись %d, не сравнимы %d, не прогнаны %d. У разошедшихся: циклов с отличием всего %d, наибольшее относительное изменение дохода %.5f%%, пол изменился у %d."
          % (s["cells"], s["done"], s["same"], s["hours_only"], s["parted"], s["not_comparable"], s["missing"], s["cycles_moved"], s["max_rel_income"], s["floor_moved"]),
          "", "ЧИТАТЬ ТАК: 'циклы и деньги идентичны' - равны пары (время, прибыль) цикла ноги и записи циклов по общим ключам; часовые строки считаются отдельно: у старых документов закрытый час хранит 0.0, у новых переносит последнее живое значение (T-522.1), "
          "и к деньгам это не относится (пол берётся с переносом); 'разошлась' - отличаются циклы, деньги через метрику лаборатории на окне документа. "
          "ГРАНИЦА КОРПУСА: сверка движка master с движком ДО слияния; настоящий MT5 не использован (тестера нет, T-243)."]
    return "\n".join(L) + "\n"


def self_test() -> int:
    import copy
    base = {"symbol": "X", "window": ["2010-05-20", "2015-02-01"], "arm": None, "ticks": 10, "catalog": "C", "run_id": "r1", "config_patch": None, "deposit": 1e7, "cycles_n": 2, "stop_out": {},
            "leg": {"hours": [[0, 0.0, 0.0], [3600, 1.0, 0.0]], "cycles": [[1, 1.0], [2, 2.0]]}, "leg_min": {"hours": [], "cycles": []}, "sides": {},
            "cycles_raw": [{"profit": 1.0}, {"profit": 2.0}]}
    ma = {"income": 3.0, "floor": 10.0, "trades": 2, "yearly": 0.1}
    same = row_of("A", "early", base, copy.deepcopy(base), ma, ma)
    assert same["same"] and same["comparable"] and same["cycles"] == 0 and same["rel_income"] == 0.0, same
    rep = copy.deepcopy(base)
    rep["cycles_raw"][0]["close_reason"] = "tp"
    rep["leg"]["hours"][1] = [3600, 1.25, 0.0]                                            # representation only: a new cycle field and a changed hourly row, the cycles and the money untouched
    rr = row_of("R", "early", base, rep, ma, ma)
    assert rr["same"] and not rr["strict_same"] and rr["cycles"] == 0 and rr["cycles_common"] == 0 and rr["hours"] == 1, rr
    part = copy.deepcopy(base)
    part["cycles_raw"][1]["profit"] = 1.5
    part["leg"]["cycles"][1] = [2, 1.5]
    part["leg"]["hours"][1] = [3600, 0.5, 0.0]
    mb = {"income": 2.5, "floor": 10.0, "trades": 2, "yearly": 0.08}
    pr = row_of("B", "mid", base, part, ma, mb)
    assert not pr["same"] and pr["comparable"] and pr["cycles"] == 1 and pr["cycles_common"] == 1 and pr["hours"] == 1 and abs(pr["rel_income"] + 100.0 * 0.5 / 3.0) < 1e-9, pr
    neg = row_of("N", "early", base, copy.deepcopy(base), {"income": -3.0, "floor": 10.0, "trades": 2, "yearly": -0.1}, {"income": -2.5, "floor": 10.0, "trades": 2, "yearly": -0.08})
    assert abs(neg["rel_income"] - 100.0 * 0.5 / 3.0) < 1e-9, neg                       # a less negative income is a POSITIVE change: read against the size of the income, not its sign
    other = copy.deepcopy(base)
    other["run_id"] = "r2"
    nc = row_of("C", "early", base, other)
    assert not nc["comparable"] and nc["input"] == ["run_id"], nc                       # another champion: not comparable
    rows = [same, rr, pr, nc, {"symbol": "D", "era": "mid", "missing": True}]
    s = summary(rows)
    assert (s["cells"], s["done"], s["same"], s["parted"], s["not_comparable"], s["missing"], s["hours_only"]) == (5, 4, 2, 1, 1, 1, 1), s
    assert s["cycles_moved"] == 1 and abs(s["max_rel_income"] - 100.0 * 0.5 / 3.0) < 1e-9 and s["floor_moved"] == 0, s
    txt = render(rows, s)
    assert txt.splitlines()[1].startswith("ПРОИСХОЖДЕНИЕ:") and "РАЗОШЛАСЬ" in txt and "НЕ СРАВНИМЫ" in txt and "НЕТ ДОКУМЕНТА" in txt and "ИТОГ: ячеек 5, прогнано 4" in txt and "ЦИКЛЫ И ДЕНЬГИ ИДЕНТИЧНЫ" in txt, txt
    fl = copy.deepcopy(pr)
    fl["floor_b"] = 11.0
    assert summary([fl])["floor_moved"] == 1                                              # a moved floor is counted
    assert stored_path("GBPCAD", "early").endswith("GBPCAD_2010-05-20_2015-02-01.json.gz") and census_path("EURUSD", "mid").endswith(os.path.join("t523census", "EURUSD_2014-04-01_2022-05-01.json.gz"))
    logs = []
    import tempfile
    save = globals()["HIST"]
    globals()["HIST"] = tempfile.mkdtemp(prefix="r1census_")
    try:
        started = []
        assert run_cells(["early"], log=logs.append, runner=lambda s, a, b: started.append((s, a, b)) or 0) == 5 and all("нет сохранённого документа" in x for x in logs), logs   # no stored documents: five misses
        assert not started, started                                                        # and no engine is started for a cell whose stored document is missing
        for sym in LEGS:                                                                   # stored documents present: every cell is run once, a finished one is skipped
            os.makedirs(HIST, exist_ok=True)
            open(stored_path(sym, "early"), "w").close()
        made = []

        def fake(sym, a, b):
            os.makedirs(os.path.dirname(census_path(sym, "early")), exist_ok=True)
            open(census_path(sym, "early"), "w").close()
            made.append(sym)
            return 0
        logs.clear()
        assert run_cells(["early"], log=logs.append, runner=fake) == 0 and made == list(LEGS), (made, logs)
        made.clear()
        assert run_cells(["early"], log=logs.append, runner=fake) == 0 and not made                # the second pass finds all five and runs nothing
        os.remove(census_path("EURUSD", "early"))
        assert run_cells(["early"], log=logs.append, runner=lambda s, a, b: 3) == 1               # a run that returns a code and leaves no document is counted as a miss
        assert run_cells(["early"], log=logs.append, runner=lambda s, a, b: 0) == 1               # and so is a run that says 0 and leaves no document
    finally:
        globals()["HIST"] = save
    print("t523_r1_census self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run", choices=("early", "mid", "all"))
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--write", default="")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.run:
        return 1 if run_cells(["early", "mid"] if a.run == "all" else [a.run]) else 0
    if a.report:
        rows = census_rows()
        text = render(rows, summary(rows))
        print(text)
        if a.write:
            with io.open(a.write, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
