# -*- coding: utf-8 -*-
"""T-536: GRID GEOMETRY IN UNITS OF THE ERA'S OWN VOLATILITY - THE ARM 'volnorm' ON THE LONG HISTORY (config only, no engine change).

WHY. The champions' step, add and take-profit are PIPS fitted on our tape (2022-2026); static_mode switches the ATR layer off (docs/fields.yaml 210, 231, 446-453, 779), so on another era the same
pips are another geometry in units of the market's own motion (T-536 step 1: the median daily range differs from ours by more than 10% in 13 of 14 cells, USDJPY 0.55x, the crosses 1.1-1.8x). T-033 and
T-026 compared ATR normalisation across symbols and on two symbols, never across ERAS. The arm: the champion's step, add and take-profit pips multiplied by k_era = the era's median daily range over
OUR tape's (scripts/t536_range_table.py), rounded to whole pips (a fractional step is refused by the engine's validator, T-426.3); the tier corrections (level offsets), the lots and the depth stay.

CELLS. nine champions x early (2010-05-20..2014-12-01) and mid (2015-01-20..2022-05-01), the T-508 common windows, clean start, locally; the control of every cell is the document the published T-508
tables read (t532_swap_arm.control_doc). The prediction's 14-cell count is the seven legs of the lever tournament; the nine-leg mid portfolio is the other half of it.

    python -X utf8 scripts/t536_volnorm.py --mini                  # USDJPY and USDCAD early: the patch fired (the config differs, the trades differ), judged
    python -X utf8 scripts/t536_volnorm.py --run                   # every missing cell, one fresh process at a time
    python -X utf8 scripts/t536_volnorm.py --report --write docs/reports/T536_volnorm.txt
    python -X utf8 scripts/t536_volnorm.py --self-test
"""
# table:ok - the rows are PAIRED against the control of the same cell, with the numerator, the denominator and the trades beside every arm; built from the hourly legs of the piggy machine
from __future__ import annotations

import argparse
import gzip
import io
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

LEGS9 = ("USDJPY", "NZDCHF", "GBPCAD", "EURCAD", "USDCAD", "NZDUSD", "GBPCHF", "AUDCAD", "GBPNZD")
LEGS7 = LEGS9[:7]                                       # the seven legs of the lever tournament
ERAS = ("early", "mid")
SUB = "t536"
ARM = "volnorm"
TIE = 0.02
FIELDS = ("grid_step_base_pips_buy", "grid_step_base_pips_sell", "grid_add_pips_base_buy", "grid_add_pips_base_sell", "grid_level2_add_pips_base_buy", "grid_level2_add_pips_base_sell",
          "grid_level3_add_pips_base_buy", "grid_level3_add_pips_base_sell", "take_proffit_base_pips_buy", "take_proffit_base_pips_sell")
RESERVE_MB = 6000.0


def scaled_patch(cfg: dict, k: float | None) -> dict:
    """{field: whole pips} of the fields whose scaled value differs from the champion's: value x k rounded, at least one pip where the field is on, zero stays zero; {} when k is unknown or nothing moves."""
    if not k or k <= 0:
        return {}
    out = {}
    for f in FIELDS:
        v = cfg.get(f)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0:
            n = max(1, int(round(v * k)))
            if n != int(v):
                out[f] = n
    return out


def champion_config(sym: str) -> dict:
    import t485_reserve as R
    from python_bridge.catalog.store import RunCatalog
    cat, rid = R.champion_ref(sym)
    return dict(RunCatalog(os.path.join(ROOT, "run_catalog", cat)).get_document(rid).get("config", {}))


def arm_path(sym: str, era: str) -> str:
    import t485_reserve as R
    import t508_floor_levers as T
    d0, d1 = T.COMMON_ERA[era]
    return R.hist_path(sym, d0, d1, arm=ARM, sub=SUB)


def load_arm(sym: str, era: str) -> dict | None:
    p = arm_path(sym, era)
    if not os.path.exists(p):
        return None
    try:
        with gzip.open(p, "rt", encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError, EOFError):
        return None
    return d if d.get("sides") and d.get("leg", {}).get("hours") else None


def one(sym: str, era: str, log=print) -> str | None:
    """One cell in this process: the champion with the scaled geometry over the common window of the era. A cell whose patch is empty (k unknown or nothing moves) is the control and is not run."""
    import t485_reserve as R
    import t508_floor_levers as T
    from t536_range_table import k_of
    d0, d1 = T.COMMON_ERA[era]
    patch = scaled_patch(champion_config(sym), k_of(sym, era))
    if not patch:
        log("[T-536] %s %s: k не известен или шаги не сдвигаются - ячейка равна контролю, не считается" % (sym, era))
        return None
    path = arm_path(sym, era)
    if R.resume(path, R.doc_identity(sym, patch), log=log):
        log("[T-536] %s %s уже посчитано" % (sym, era))
        return path
    log("[T-536] %s %s: k=%.3f, патч %s" % (sym, era, k_of(sym, era), json.dumps(patch, sort_keys=True)))
    return R.run_history(sym, d0, d1, log=log, config_patch=patch, arm=ARM, sub=SUB)


def _mem_ok(need_mb: float) -> bool:
    import psutil
    return psutil.virtual_memory().available / 2 ** 20 >= need_mb + RESERVE_MB


def run_all(cells: list, loader=load_arm, launcher=None, mem_ok=None, log=print, sleep=time.sleep, poll: float = 30.0, max_wait: float = 6 * 3600.0) -> int:
    """Every cell without a document, one fresh process at a time, a new one only when the machine has the memory. 0, 2 (some failed), 3 (no memory for too long)."""
    mem_ok = mem_ok or _mem_ok
    launcher = launcher or (lambda s, e: subprocess.run([sys.executable, "-u", "-X", "utf8", os.path.abspath(__file__), "--one", s, e], cwd=ROOT).returncode)
    todo = [(s, e) for s, e in cells if loader(s, e) is None]
    log("[T-536] к счёту %d ячеек из %d" % (len(todo), len(cells)))
    failed = 0
    for s, e in todo:
        waited = 0.0
        while not mem_ok(22000.0):
            if waited >= max_wait:
                log("[T-536] памяти нет дольше %.0f с - остановка" % max_wait)
                return 3
            sleep(poll)
            waited += poll
        rc = launcher(s, e)
        log("[T-536] %s %s: код %s" % (s, e, rc))
        failed += 0 if rc == 0 else 1
    return 0 if failed == 0 else 2


def numbers(doc: dict) -> dict:
    import t508_floor_levers as T
    a, b = T._ep(doc["window"][0]), T._ep(doc["window"][1])
    m = T.measure(T._cut(T._leg(doc), a, b))
    years = (b - a) / T._YEAR
    return {"income": m["income"], "floor": m["floor"], "trades": m["trades"], "yearly": (m["income"] / years) / m["floor"] if m["floor"] > 0 else None}


def verdict(c: float | None, a: float | None, tie: float = TIE) -> str:
    if c is None or a is None:
        return "-"
    if abs(a - c) <= max(0.002, tie * abs(c)):
        return "ничья"
    return "выше" if a > c else "ниже"


def judge(cells: dict, port: dict | None) -> list:
    """predict_1003c: cells = {(sym, era): {"control": numbers, "arm": numbers}}; port = {"control": row, "arm": row} of the nine-leg mid portfolio or None. [(text, verdict, numbers)]"""
    rows = [(k, v) for k, v in cells.items() if k[0] in LEGS7]
    n = len(rows)
    wins = sum(1 for _, v in rows if verdict(v["control"]["yearly"], v["arm"]["yearly"]) == "выше")
    loses = sum(1 for _, v in rows if verdict(v["control"]["yearly"], v["arm"]["yearly"]) == "ниже")
    imp = [(v["arm"]["yearly"] - v["control"]["yearly"]) / v["control"]["yearly"] for _, v in rows if v["control"]["yearly"] and v["control"]["yearly"] > 0.01 and v["arm"]["yearly"] is not None]
    med = sorted(imp)[len(imp) // 2] if imp else None
    tr = [v["arm"]["trades"] / float(v["control"]["trades"]) for _, v in rows if v["control"]["trades"]]
    inside = sum(1 for x in tr if 0.7 <= x <= 1.3)
    turnover = sum(1 for _, v in rows if verdict(v["control"]["yearly"], v["arm"]["yearly"]) == "выше" and v["control"]["trades"] and v["arm"]["trades"] / float(v["control"]["trades"]) >= 2.0)
    pr = None if port is None else port["arm"]["yearly"]
    out = [("v1 рука выигрывает у контроля не менее чем в 9 ячейках из 14 (ничья в пределах 2%)", "СБЫЛОСЬ" if wins >= 9 else "ПРОМАХ", "выиграла %d, проиграла %d из %d" % (wins, loses, n)),
           ("v2 медианное улучшение годового отношения не менее +15%", "СБЫЛОСЬ" if med is not None and med >= 0.15 else "ПРОМАХ", "%s по %d ячейкам с положительным контролем" % ("-" if med is None else "%+.0f%%" % (100 * med), len(imp))),
           ("v3 сделок в пределах 70-130% контроля в большинстве ячеек", "СБЫЛОСЬ" if tr and inside * 2 > len(tr) else "ПРОМАХ", "%d из %d" % (inside, len(tr))),
           ("v4 mid-портфель девяти: годовое отношение в диапазоне 0.00..+0.08 (контроль -0.04)", "НЕ СЧИТАЛОСЬ" if pr is None else ("СБЫЛОСЬ" if 0.0 <= pr <= 0.08 else "ПРОМАХ"), "-" if pr is None else "%.2f (контроль %.2f)" % (pr, port["control"]["yearly"]))]
    killed = wins <= 7 or (pr is not None and pr < 0.03) or turnover >= max(1, wins // 2 + 1)
    out.append(("УБИВАЕТ: выигрышей не более 7 из 14, либо отношение mid-портфеля ниже 0.03, либо выигрыш только там, где сделок вдвое больше", "СРАБОТАЛО" if killed else "не сработало",
                "выигрышей %d, портфель %s, выигрышей с оборотом x2: %d" % (wins, "-" if pr is None else "%.2f" % pr, turnover)))
    return out


def report() -> str:
    import t508_floor_levers as T
    from t532_swap_arm import control_doc
    from t536_range_table import k_of
    L = ["T-536 РУКА volnorm: ШАГИ И ТЕЙКИ ЧЕМПИОНА В ДОЛЯХ ДНЕВНОГО РАЗМАХА ЭПОХИ (scripts/t536_volnorm.py --report, %s)" % time.strftime("%Y-%m-%d %H:%M"),
         "ПРОИСХОЖДЕНИЕ: общие окна T-508 (early 2010-05-20..2014-12-01, mid 2015-01-20..2022-05-01, Dukascopy, чистый счёт); рука - конфиг чемпиона с полями %s, умноженными на k = размах эпохи / размах нашей ленты "
         "(T536_range_table.txt), целыми пунктами; контроль - документ, который читают таблицы T-508. Ничья - в пределах %.0f%% годового отношения контроля." % (", ".join(FIELDS), 100 * TIE), ""]
    cells, docs = {}, {e: {"control": {}, "arm": {}} for e in ERAS}
    for era in ERAS:
        L.append("ЭПОХА %s" % era)
        L.append("  %-8s %5s | %9s %9s %7s %7s | %9s %9s %7s %7s | %9s %9s %7s  %s" % ("нога", "k", "доход", "пол", "год", "сделок", "доход", "пол", "год", "сделок", "d доход", "d пол", "сделок x", "против контроля"))
        L.append("  %-8s %5s | %-36s | %-36s |" % ("", "", "контроль", "рука volnorm"))
        for sym in LEGS9:
            ctl, arm = control_doc(sym, era), load_arm(sym, era)
            if ctl is None:
                L.append("  %-8s нет контроля" % sym)
                continue
            if arm is None:
                L.append("  %-8s %5s рука не посчитана" % (sym, "-" if k_of(sym, era) is None else "%.2f" % k_of(sym, era)))
                continue
            c, a = numbers(ctl), numbers(arm)
            cells[(sym, era)] = {"control": c, "arm": a}
            docs[era]["control"][sym], docs[era]["arm"][sym] = ctl, arm
            f = lambda n: "-" if n["yearly"] is None else "%.2f" % n["yearly"]                      # noqa: E731
            L.append("  %-8s %5.2f | %9.0f %9.0f %7s %7d | %9.0f %9.0f %7s %7d | %+9.0f %+9.0f %7.2f  %s" % (
                sym, k_of(sym, era) or 0.0, c["income"], c["floor"], f(c), c["trades"], a["income"], a["floor"], f(a), a["trades"], a["income"] - c["income"], a["floor"] - c["floor"],
                a["trades"] / float(c["trades"]) if c["trades"] else 0.0, verdict(c["yearly"], a["yearly"])))
        L.append("")
    port = None
    L.append("ПОРТФЕЛЬ ДЕВЯТИ НА ОДНОМ СЧЁТЕ (копилка), контроль против руки (ноги, у которых рука равна контролю, берутся как контроль)")
    for era in ERAS:
        if len(docs[era]["arm"]) < 3:
            L.append("  %s: рук меньше трёх" % era)
            continue
        legs = {"control": {}, "arm": {}}
        for sym in LEGS9:
            ctl = control_doc(sym, era)
            if ctl is None:
                continue
            legs["control"][sym] = ctl
            legs["arm"][sym] = docs[era]["arm"].get(sym) or ctl
        if len(legs["control"]) != len(LEGS9) or len(docs[era]["arm"]) != len(LEGS9):
            L.append("  %s: рук %d из %d - портфель не полный, считается по имеющимся (ноги без руки идут контролем)" % (era, len(docs[era]["arm"]), len(LEGS9)))
        a0 = max(T._ep(d["window"][0]) for d in legs["control"].values())
        b0 = min(T._ep(d["window"][1]) for d in legs["control"].values())
        years = (b0 - a0) / T._YEAR
        rows = {k: T._row_of(T._joint_leg([T._cut(T._leg(d), a0, b0) for d in v.values()]), years) for k, v in legs.items()}
        L.append("  %-5s: контроль доход %.0f пол %.0f год %s сделок %d | рука доход %.0f пол %.0f год %s сделок %d" % (
            era, rows["control"]["income"], rows["control"]["floor"], "-" if rows["control"]["yearly"] is None else "%.2f" % rows["control"]["yearly"], rows["control"]["trades"],
            rows["arm"]["income"], rows["arm"]["floor"], "-" if rows["arm"]["yearly"] is None else "%.2f" % rows["arm"]["yearly"], rows["arm"]["trades"]))
        if era == "mid" and len(docs[era]["arm"]) == len(LEGS9):
            port = rows
    L.append("")
    L.append("ПРЕДСКАЗАНИЯ T-536 (predict_1003c, записаны до счёта) ПРОТИВ ЧИСЕЛ:")
    for what, v, num in judge(cells, port):
        L.append("   (%s) - %s: %s" % (what, v, num))
    L.append("ГРАНИЦА КОРПУСА: девять пар, две эпохи Dukascopy, лента Робо только как база для k; размах дня - одна мера волатильности; k одно на эпоху (режимы внутри эпохи не различаются); уровни-поправки тейка и лоты не масштабировались. "
             "ДОЛГ T-532: своп 2008-2021 по нынешней спецификации (рука и контроль считаются при нём одинаково).")
    return "\n".join(L) + "\n"


def mini(runner=None, loader=load_arm, log=print) -> int:
    """The judged mini-run: USDJPY (k far from 1) and USDCAD (k near 1) on early. The patch fired when: a document exists, its config_patch is the computed one, and the trades differ from the control's."""
    import t508_floor_levers as T
    from t532_swap_arm import control_doc
    from t536_range_table import k_of
    cells = [("USDJPY", "early"), ("USDCAD", "early")]
    rc = (runner or run_all)(cells, log=log)
    bad = 0 if rc == 0 else 1
    for sym, era in cells:
        arm, ctl = loader(sym, era), control_doc(sym, era)
        want = scaled_patch(champion_config(sym), k_of(sym, era))
        if arm is None or ctl is None:
            log("   [НЕТ] %s %s: нет документа руки или контроля" % (sym, era))
            bad += 1
            continue
        c, a = numbers(ctl), numbers(arm)
        ok1 = arm.get("config_patch") == want and bool(want)
        ok2 = a["trades"] != c["trades"]
        log("   [%s] %s %s: патч в документе равен вычисленному (%d полей, k=%.3f)" % ("ОК" if ok1 else "НЕТ", sym, era, len(want), k_of(sym, era) or 0.0))
        log("   [%s] %s %s: сделок у руки %d, у контроля %d (число, которое появится только если патч сработал)" % ("ОК" if ok2 else "НЕТ", sym, era, a["trades"], c["trades"]))
        bad += (0 if ok1 else 1) + (0 if ok2 else 1)
    log("[T-536] мини-прогон: %s" % ("ПУТЬ СРАБОТАЛ" if bad == 0 else "ЕСТЬ ПРОВАЛЫ (%d) - полный счёт не запускать" % bad))
    return 0 if bad == 0 else 2


def self_test() -> int:
    cfg = {"grid_step_base_pips_buy": 34, "grid_step_base_pips_sell": 46, "grid_add_pips_base_buy": 0, "grid_add_pips_base_sell": 22, "grid_level2_add_pips_base_buy": 9,
           "take_proffit_base_pips_buy": 25, "take_proffit_base_pips_sell": 8, "lots_base_buy": 0.02, "max_open_orders_base_buy": 15}
    # k = 0.55: whole pips, zero stays zero, at least one pip, lots and depth untouched
    p = scaled_patch(cfg, 0.55)
    assert p == {"grid_step_base_pips_buy": 19, "grid_step_base_pips_sell": 25, "grid_add_pips_base_sell": 12, "grid_level2_add_pips_base_buy": 5, "take_proffit_base_pips_buy": 14, "take_proffit_base_pips_sell": 4}, p
    assert "grid_add_pips_base_buy" not in p and "lots_base_buy" not in p and "max_open_orders_base_buy" not in p
    assert scaled_patch({"take_proffit_base_pips_sell": 1}, 0.1) == {}                                   # 1 pip x 0.1 -> max(1, 0) = 1: nothing moves
    assert scaled_patch(cfg, None) == {} and scaled_patch(cfg, 0.0) == {} and scaled_patch(cfg, 1.0) == {}
    assert scaled_patch({"grid_step_base_pips_buy": 40}, 1.84) == {"grid_step_base_pips_buy": 74}
    assert all(isinstance(v, int) for v in p.values())
    # verdict words and the judge on synthetic cells
    assert verdict(1.0, 1.015) == "ничья" and verdict(1.0, 1.5) == "выше" and verdict(1.0, 0.5) == "ниже" and verdict(None, 1.0) == "-"
    def cell(cy, ay, ct=100, at=100):
        return {"control": {"yearly": cy, "trades": ct}, "arm": {"yearly": ay, "trades": at}}
    good = {("%s" % s, e): cell(0.1, 0.2) for s in LEGS7 for e in ERAS}
    assert [v for _, v, _ in judge(good, {"control": {"yearly": -0.04}, "arm": {"yearly": 0.05}})] == ["СБЫЛОСЬ"] * 4 + ["не сработало"]
    bad = {("%s" % s, e): cell(0.1, 0.1) for s in LEGS7 for e in ERAS}
    assert [v for _, v, _ in judge(bad, {"control": {"yearly": -0.04}, "arm": {"yearly": -0.01}})] == ["ПРОМАХ", "ПРОМАХ", "СБЫЛОСЬ", "ПРОМАХ", "СРАБОТАЛО"]
    churn = {("%s" % s, e): cell(0.1, 0.3, 100, 250) for s in LEGS7 for e in ERAS}
    jc = judge(churn, {"control": {"yearly": -0.04}, "arm": {"yearly": 0.06}})
    assert jc[-1][1] == "СРАБОТАЛО" and jc[2][1] == "ПРОМАХ", jc                                          # all the wins come with trades x2.5: turnover, not geometry
    assert judge(good, None)[3][1] == "НЕ СЧИТАЛОСЬ"
    # run_all on stubs: only cells without a document run, one at a time, a failure is counted, no memory for too long stops it
    ran = []
    cells = [("A", "early"), ("B", "mid"), ("C", "mid")]
    rc = run_all(cells, loader=lambda s, e: {} if s == "A" else None, launcher=lambda s, e: ran.append((s, e)) or (1 if s == "C" else 0), mem_ok=lambda n: True, log=lambda *a: None)
    assert ran == [("B", "mid"), ("C", "mid")] and rc == 2, (ran, rc)
    slept = []
    assert run_all(cells, loader=lambda s, e: None, launcher=lambda s, e: 0, mem_ok=lambda n: False, log=lambda *a: None, sleep=lambda s: slept.append(s), poll=10.0, max_wait=30.0) == 3 and slept == [10.0, 10.0, 10.0]
    assert run_all([], log=lambda *a: None) == 0
    print("t536_volnorm self-test: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--one", nargs=2, metavar=("SYM", "ERA"))
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--write", default=None)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.one:
        one(*a.one)
        return 0
    if a.mini:
        return mini()
    if a.run:
        mlog = os.path.join(ROOT, "logs", "T536_mini.log")                   # the long run waits for the JUDGED mini-run (CLAUDE.md), not for good intentions
        try:
            ok = "мини-прогон: ПУТЬ СРАБОТАЛ" in io.open(mlog, encoding="utf-8", errors="replace").read()
        except OSError:
            ok = False
        if not ok:
            print("[T-536] полный счёт не запускается: в %s нет вердикта 'ПУТЬ СРАБОТАЛ' мини-прогона" % mlog)
            return 2
        return run_all([(s, e) for e in ERAS for s in LEGS9])
    if a.report:
        text = report()
        if a.write:
            with io.open(a.write, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            print("отчёт: %s" % a.write)
        else:
            sys.stdout.write(text)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
