# -*- coding: utf-8 -*-
"""T-532: THE SWAP-OFF ARM OF THE LONG-HISTORY QUESTION - IS THE ERA CONTRAST PARTLY TODAY'S SWAP RATES APPLIED TO 2010-2022?

WHY. The engine charges swap from the CURRENT symbol specification for the whole history (TESTER_KNOBS.md: a swap-rate change mid-run is not implemented; T-470.2 named the bias, sign
unknown). The heavy side of a grid is the paying side (T-435: 14 of 14), baskets hang for months, and 2010-2021 rates were lower than today's: the lab probably UNDERSTATES the long
history. 'Swap off' is the optimistic BOUND of that (rates were not zero, the broker adds a markup): the truth lies between the control and this arm.

WHAT IT DOES. The champion of each leg on the T-508 common windows (clean start; early 2010-05-20..2014-12-01, mid 2015-01-20..2022-05-01) with swap switched off, saved in its OWN root
logs/t485_hist_swap0/common under the SAME file names as the control's logs/t485_hist/common, so the whole T-508 machinery reads that world by swapping HIST_DIR. One fresh process per
cell (a run peaks at 17-28 GB), one cell at a time, resumable. Static lots keep the trades identical: only the account is not charged.

    python -X utf8 scripts/t532_swap_arm.py --mini                    # the judged mini-run: control re-run and swap-off on two mid cells, both with cost stats
    python -X utf8 scripts/t532_swap_arm.py --run                     # nine legs x early, mid: the swap-off runs that are missing
    python -X utf8 scripts/t532_swap_arm.py --report --write docs/reports/T532_swap_arm.txt
    python -X utf8 scripts/t532_swap_arm.py --self-test
"""
from __future__ import annotations

import argparse
import contextlib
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
ERAS = ("early", "mid")
ROOTS = {"control": os.path.join(ROOT, "logs", "t485_hist"), "swap0": os.path.join(ROOT, "logs", "t485_hist_swap0"), "ctl2": os.path.join(ROOT, "logs", "t532", "control_rerun")}
STATS = os.path.join(ROOT, "logs", "t532", "stats")
MINI_CELLS = (("USDJPY", "mid"), ("GBPCAD", "mid"))
TIE = 0.02                                       # a yearly ratio within 2% of the control's is a tie (T-514)
RESERVE_MB = 6000.0


@contextlib.contextmanager
def world(name: str):
    """The T-508 machinery reads one HIST_DIR; swap it for the world's root and put it back."""
    import t485_reserve as R
    import t508_floor_levers as T
    old = (R.HIST_DIR, T.HIST_DIR)
    R.HIST_DIR = T.HIST_DIR = ROOTS[name]
    try:
        yield
    finally:
        R.HIST_DIR, T.HIST_DIR = old


def control_doc(sym: str, era: str) -> dict | None:
    """The CONTROL of a leg on the common window of the era, by the T-508 rule (its clean-started common run; else its own run when that already starts on the common start): the same
    resolver every T-508 report uses, so the arm is judged against exactly the document the published tables read. None when the pair has no such run."""
    import t508_floor_levers as T
    with world("control"):
        pick = T._era_pick(T.era_docs(sym, False)).get(era)
        if pick is None:
            return None
        try:
            return T._common_view(pick, era)
        except T.NoCommonRun:
            return None


def doc_of(name: str, sym: str, era: str) -> dict | None:
    """The saved common-window run of a leg in a world, or None. 'control' is resolved by control_doc, the arms by their file in their root."""
    import t508_floor_levers as T
    if name == "control":
        return control_doc(sym, era)
    d0, d1 = T.COMMON_ERA[era]
    p = os.path.join(ROOTS[name], "common", "%s_%s_%s.json.gz" % (sym, d0, d1))
    if not os.path.exists(p):
        return None
    with gzip.open(p, "rt", encoding="utf-8") as f:
        doc = json.load(f)
    return doc if doc.get("sides") and doc.get("leg", {}).get("hours") else None


def one(name: str, sym: str, era: str, window: tuple | None = None, log=print) -> str:
    """ONE cell in a world, in this process. name 'swap0' charges no swap; 'ctl2' is a control re-run (the evidence of the real control stays untouched)."""
    import t485_reserve as R
    import t508_floor_levers as T
    d0, d1 = window or T.COMMON_ERA[era]
    with world(name):
        path = R.hist_path(sym, d0, d1, sub="common")
        if R.resume(path, R.doc_identity(sym), log=log):
            log("[T-532] %s %s %s..%s уже посчитано" % (name, sym, d0, d1))
            return path
        return R.run_history(sym, d0, d1, log=log, sub="common", enable_swap=(name != "swap0"))


def launch(name: str, sym: str, era: str, stats: str | None = None, window: tuple | None = None, run=subprocess.run) -> int:
    """One fresh process per cell. The cost-stats variable has to be in the environment BEFORE the engine is imported, so it goes through the child's environment."""
    env = dict(os.environ)
    if stats:
        os.makedirs(stats, exist_ok=True)
        env["NEVOD_COST_STATS"] = stats
    cmd = [sys.executable, "-X", "utf8", os.path.abspath(__file__), "--one", name, sym, era] + (["--window", window[0], window[1]] if window else [])
    return run(cmd, env=env, cwd=ROOT).returncode


def swap_total(stats) -> float | None:
    """The swap the run charged, from the cost-stats file (cost_stats.json: {"cost_stats": {...}}) or its dict. A number, or a dict that names its total; None when the shape is not recognised
    (the mini-run then FAILS loudly instead of guessing which leaf is money)."""
    if isinstance(stats, str):
        with io.open(stats, encoding="utf-8") as f:
            stats = json.load(f)
    cs = stats.get("cost_stats", stats) if isinstance(stats, dict) else None
    sw = cs.get("swap") if isinstance(cs, dict) else None
    if isinstance(sw, (int, float)) and not isinstance(sw, bool):
        return float(sw)
    if isinstance(sw, dict):
        for k in ("total", "sum", "charged", "amount", "usd", "total_usd"):
            if isinstance(sw.get(k), (int, float)) and not isinstance(sw.get(k), bool):
                return float(sw[k])
    return None


def numbers(doc: dict) -> dict:
    import t508_floor_levers as T
    r = T.era_row(doc)
    return {"income": r["income"], "floor": r["floor"], "yearly": r["yearly"], "trades": r["trades"], "cycles": doc.get("cycles_n")}


def curve_gap(a: dict, b: dict) -> dict:
    """{float_max, closed_gap} between two run documents of the same window: the largest hourly difference of the summed floating, and the difference of the closed-cycle profits (a minus b)."""
    import t508_floor_levers as T
    la, lb = T._leg(a), T._leg(b)
    n = min(len(la["hours"]), len(lb["hours"]))
    fm = max((abs(la["hours"][i][1] - lb["hours"][i][1]) for i in range(n)), default=0.0)
    if len(la["hours"]) != len(lb["hours"]):
        fm = float("inf")
    return {"float_max": fm, "closed_gap": sum(p for _, p in la["cycles"]) - sum(p for _, p in lb["cycles"])}


def judge_mini(known: dict, ctl2: dict, sw0: dict, ctl_swap: float | None, sw_swap: float | None, tol: float = 0.06, gap: dict | None = None) -> list:
    """The judgement of one mini cell: a list of (ok, what). `known` is the real control's numbers, ctl2 the control re-run (with cost stats), sw0 the swap-off run (with cost stats).
    The CHANGED PATH fired when: the re-run reproduces the control to the unit, the control charged swap and the arm charged none, the cycles are the same, and the income moved by
    the swap the control charged (magnitude; the sign is printed)."""
    out = []

    def close(a, b, rel=1e-9, ab=1e-6):
        return abs(a - b) <= max(ab, rel * max(abs(a), abs(b)))
    out.append((close(known["income"], ctl2["income"]) and close(known["floor"], ctl2["floor"]) and known["cycles"] == ctl2["cycles"],
                "контроль воспроизведён до единицы (доход %.2f / %.2f, пол %.2f / %.2f, циклов %s / %s)" % (known["income"], ctl2["income"], known["floor"], ctl2["floor"], known["cycles"], ctl2["cycles"])))
    out.append((ctl_swap is not None and sw_swap is not None and abs(ctl_swap) > 0 and abs(sw_swap) < 1e-9,
                "свопа нет у руки и есть у контроля (контроль %s, рука %s)" % (ctl_swap, sw_swap)))
    out.append((ctl2["cycles"] == sw0["cycles"], "циклов столько же (контроль %s, рука %s): своп не влияет на вход" % (ctl2["cycles"], sw0["cycles"])))
    delta = sw0["income"] - ctl2["income"]
    ok = ctl_swap is not None and abs(abs(delta) - abs(ctl_swap)) <= max(1.0, tol * abs(ctl_swap))
    out.append((ok, "доход руки минус доход контроля %+.2f равен по модулю свопу из журнала ядра %s в пределах %.0f%% (журнал считает и своп, начисленный на ещё открытые позиции, а срез дохода - только своп закрытых циклов; "
                    "первый допуск 3%% был догадкой: ячейки дали 4.2%% и 2.5%%)" % (delta, "-" if ctl_swap is None else "%+.2f" % ctl_swap, 100 * tol)))
    if gap is not None:
        # swap enters the lab ONLY through the profit of CLOSED cycles: the floating curve of the arm is the control's, hour by hour (so the floor is swap-blind), and the whole income gap is the closed-profit gap
        out.append((gap["float_max"] <= 1e-6, "плавающее руки равно плавающему контроля в каждом часу (наибольшая разница %.6f): своп попадает в кривые только прибылью ЗАКРЫТЫХ циклов, пол слеп к свопу" % gap["float_max"]))
        out.append((abs(gap["closed_gap"] - delta) <= max(1e-6, 1e-9 * abs(delta)), "весь разрыв дохода - разрыв прибыли закрытых циклов (%+.2f и %+.2f)" % (gap["closed_gap"], delta)))
    return out


def pair_verdict(control: float | None, arm: float | None, tie: float = TIE) -> str:
    """Won, lost or tied on the yearly ratio; a tie is within `tie` of the control (absolute 0.002 near zero)."""
    if control is None or arm is None:
        return "-"
    if abs(arm - control) <= max(0.002, tie * abs(control)):
        return "ничья"
    return "выиграла" if arm > control else "проиграла"


def predictions(ctl_mid: dict, arm_mid: dict) -> list:
    """predict_1002i against the numbers, on the mid portfolio of ALL nine legs: [(label, text)]. ctl_mid/arm_mid = portfolio_era() results."""
    rc, ra = ctl_mid, arm_mid
    pos_c = sum(1 for x in rc["rows"].values() if x["income"] > 0)
    pos_a = sum(1 for x in ra["rows"].values() if x["income"] > 0)
    drop = 1.0 - ra["all"]["floor"] / rc["all"]["floor"] if rc["all"]["floor"] > 0 else float("nan")
    return [("s1 доход mid-портфеля с рукой выше нуля и не ниже +40000", "СБЫЛОСЬ" if ra["all"]["income"] >= 40000 else "ПРОМАХ",
             "рука %+.0f, контроль %+.0f" % (ra["all"]["income"], rc["all"]["income"])),
            ("s2 ног с положительным доходом на mid не менее 7 из 9", "СБЫЛОСЬ" if pos_a >= 7 else "ПРОМАХ", "рука %d, контроль %d из %d" % (pos_a, pos_c, len(ra["rows"]))),
            ("s3 пол mid-портфеля падает не менее чем на 15%", "СБЫЛОСЬ" if drop >= 0.15 else "ПРОМАХ", "%.1f%% (рука %.0f, контроль %.0f)" % (100 * drop, ra["all"]["floor"], rc["all"]["floor"])),
            ("УБИВАЕТ: доход mid-портфеля с рукой остаётся отрицательным", "СРАБОТАЛО" if ra["all"]["income"] < 0 else "не сработало", "рука %+.0f" % ra["all"]["income"])]


def report() -> str:
    import t508_floor_levers as T
    L = ["T-532 РУКА БЕЗ СВОПА НА ДЛИННЫХ ЭПОХАХ: девять чемпионов на общих окнах T-508 с чистого счёта, контроль (нынешний своп) против руки (своп выключен)",
         "ПРОИСХОЖДЕНИЕ: scripts/t532_swap_arm.py --report, %s; контроль logs/t485_hist/common, рука logs/t485_hist_swap0/common (те же имена файлов). Рука - ВЕРХНЯЯ граница пользы: ставки тех лет не были нулевыми, брокер "
         "берёт наценку; истина между контролем и рукой. Ничья - в пределах %.0f%% годового отношения контроля." % (time.strftime("%Y-%m-%d %H:%M"), 100 * TIE), ""]
    full = {}
    for era in ERAS:
        have = []
        docs = {"control": {}, "swap0": {}}
        for sym in LEGS9:
            c, a = doc_of("control", sym, era), doc_of("swap0", sym, era)
            if c is not None and a is not None:
                docs["control"][sym], docs["swap0"][sym] = c, a
                have.append(sym)
        d0, d1 = T.COMMON_ERA[era]
        if len(have) < 3:
            L += ["ЭПОХА %s, окно %s..%s: пар с обоими прогонами %d - не считается" % (era, d0, d1, len(have)), ""]
            continue
        pc, pa = T.portfolio_era(docs["control"], ks=()), T.portfolio_era(docs["swap0"], ks=())
        if pc is None or pa is None:
            L += ["ЭПОХА %s: общее окно короче трёх лет - не считается" % era, ""]
            continue
        L.append("ЭПОХА %s, окно %s..%s (%.1f лет), ног с обоими прогонами %d из %d" % (era, d0, d1, pc["years"], len(have), len(LEGS9)))
        L.append("  %-8s | %9s %9s %7s %7s | %9s %9s %7s %7s | %9s %9s  %s" % ("нога", "доход", "пол", "год", "сделок", "доход", "пол", "год", "сделок", "d доход", "d пол", "рука против контроля"))
        L.append("  %-8s | %-36s | %-36s |" % ("", "контроль (нынешний своп)", "рука (своп выключен)"))
        tally = {"выиграла": 0, "проиграла": 0, "ничья": 0}
        for s in sorted(pc["rows"]):
            x, y = pc["rows"][s], pa["rows"][s]
            v = pair_verdict(x["yearly"], y["yearly"])
            tally[v] = tally.get(v, 0) + 1
            f = lambda r: "-" if r["yearly"] is None else "%.2f" % r["yearly"]                      # noqa: E731
            L.append("  %-8s | %9.0f %9.0f %7s %7d | %9.0f %9.0f %7s %7d | %+9.0f %+9.0f  %s" % (s, x["income"], x["floor"], f(x), x["trades"], y["income"], y["floor"], f(y), y["trades"],
                                                                                              y["income"] - x["income"], y["floor"] - x["floor"], v))
        x, y = pc["all"], pa["all"]
        f = lambda r: "-" if r["yearly"] is None else "%.2f" % r["yearly"]                          # noqa: E731
        L.append("  %-8s | %9.0f %9.0f %7s %7d | %9.0f %9.0f %7s %7d | %+9.0f %+9.0f  %s" % ("ПОРТФЕЛЬ", x["income"], x["floor"], f(x), x["trades"], y["income"], y["floor"], f(y), y["trades"],
                                                                                         y["income"] - x["income"], y["floor"] - x["floor"], pair_verdict(x["yearly"], y["yearly"])))
        L.append("  парный счёт по ногам: рука выиграла %d, проиграла %d, ничья %d; сделок у руки столько же, сколько у контроля там, где строки равны (своп вход не меняет)" % (tally["выиграла"], tally["проиграла"], tally["ничья"]))
        L.append("")
        if len(have) == len(LEGS9):
            full[era] = (pc, pa)
    if "mid" in full:
        L.append("ПРЕДСКАЗАНИЯ T-532 (predict_1002i, записаны до счёта) ПРОТИВ ЧИСЕЛ:")
        for what, verdict, num in predictions(*full["mid"]):
            L.append("   (%s) - %s: %s" % (what, verdict, num))
    else:
        L.append("Предсказания predict_1002i судятся, когда посчитаны все девять ног на mid.")
    L.append("ГРАНИЦА КОРПУСА: рука без свопа - верхняя граница; настоящая историческая ставка по ногам из публичных ставок центробанков - отдельная задача, если рука меняет знак mid-портфеля.")
    return "\n".join(L) + "\n"


def mini(launcher=launch, loader=doc_of, log=print) -> int:
    """The judged mini-run (CLAUDE.md: after a code edit, a mini-run BEFORE the long one). Each mini cell: the control re-run and the swap-off run, both with cost stats; the verdict is
    judge_mini on numbers that could only look like this if the path fired."""
    bad = 0
    for sym, era in MINI_CELLS:
        known = loader("control", sym, era)
        if known is None:
            log("[T-532] %s %s: нет контроля общего окна - мини-прогон по ячейке невозможен" % (sym, era))
            bad += 1
            continue
        sd = {n: os.path.join(STATS, "%s_%s_%s" % (n, sym, era)) for n in ("ctl2", "swap0")}
        for n in ("ctl2", "swap0"):
            if loader(n, sym, era) is None:
                rc = launcher(n, sym, era, stats=sd[n])
                if rc != 0:
                    log("[T-532] %s %s %s: прогон вернул код %s" % (n, sym, era, rc))
                    bad += 1
        docs = {n: loader(n, sym, era) for n in ("ctl2", "swap0")}
        if any(d is None for d in docs.values()):
            bad += 1
            continue
        sw = {n: swap_total(os.path.join(sd[n], "cost_stats.json")) if os.path.exists(os.path.join(sd[n], "cost_stats.json")) else None for n in sd}
        log("[T-532] %s %s: своп по журналу ядра: контроль %s, рука %s" % (sym, era, sw["ctl2"], sw["swap0"]))
        for ok, what in judge_mini(numbers(known), numbers(docs["ctl2"]), numbers(docs["swap0"]), sw["ctl2"], sw["swap0"], gap=curve_gap(docs["swap0"], docs["ctl2"])):
            log("   [%s] %s" % ("ОК" if ok else "НЕТ", what))
            bad += 0 if ok else 1
    log("[T-532] мини-прогон: %s" % ("ПУТЬ СРАБОТАЛ" if bad == 0 else "ЕСТЬ ПРОВАЛЫ (%d) - полный счёт не запускать" % bad))
    return 0 if bad == 0 else 2


def run_all(launcher=launch, loader=doc_of, mem_ok=None, log=print, sleep=time.sleep, poll: float = 30.0, max_wait: float = 6 * 3600.0) -> int:
    """Every missing swap-off cell, one at a time, a new one only when the machine has the memory (the largest cell of the control peaked at 28 GB)."""
    import t508_floor_levers as T
    mem_ok = mem_ok or _mem_ok
    todo = [(s, e) for e in ERAS for s in LEGS9 if loader("swap0", s, e) is None and loader("control", s, e) is not None]
    log("[T-532] к счёту %d ячеек из %d" % (len(todo), len(LEGS9) * len(ERAS)))
    failed = 0
    for s, e in todo:
        waited = 0.0
        while not mem_ok(30000.0):
            if waited >= max_wait:
                log("[T-532] памяти нет дольше %.0f с - остановка" % max_wait)
                return 3
            sleep(poll)
            waited += poll
        rc = launcher("swap0", s, e)
        log("[T-532] %s %s (%s..%s): код %s" % (s, e, T.COMMON_ERA[e][0], T.COMMON_ERA[e][1], rc))
        failed += 0 if rc == 0 else 1
    return 0 if failed == 0 else 2


def _mem_ok(need_mb: float) -> bool:
    import psutil
    return psutil.virtual_memory().available / 2 ** 20 >= need_mb + RESERVE_MB


def self_test() -> int:
    # swap_total: a number, a dict that names its total, an unrecognised shape stays None
    assert swap_total({"cost_stats": {"swap": -12.5}}) == -12.5 and swap_total({"cost_stats": {"swap": {"total": 3.0, "n": 9}}}) == 3.0
    assert swap_total({"cost_stats": {"swap": {"n": 9}}}) is None and swap_total({"cost_stats": {}}) is None and swap_total({"cost_stats": {"swap": True}}) is None
    # pair_verdict: within 2% is a tie, near zero an absolute 0.002, otherwise won or lost; a missing value is '-'
    assert pair_verdict(1.0, 1.015) == "ничья" and pair_verdict(1.0, 1.05) == "выиграла" and pair_verdict(1.0, 0.9) == "проиграла" and pair_verdict(0.0, 0.001) == "ничья" and pair_verdict(None, 1.0) == "-"
    # judge_mini: all four checks pass on consistent numbers, and each one fails when its fact is broken
    k = {"income": 1000.0, "floor": 400.0, "cycles": 50}
    good = judge_mini(k, dict(k), {"income": 1300.0, "floor": 350.0, "cycles": 50}, -300.0, 0.0)
    assert len(good) == 4 and all(ok for ok, _ in good), good
    assert not judge_mini(k, {"income": 1000.5, "floor": 400.0, "cycles": 50}, {"income": 1300.0, "floor": 350.0, "cycles": 50}, -300.0, 0.0)[0][0]           # control not reproduced
    assert not judge_mini(k, dict(k), {"income": 1300.0, "floor": 350.0, "cycles": 50}, -300.0, -5.0)[1][0]                                                    # the arm still charged swap
    assert not judge_mini(k, dict(k), {"income": 1300.0, "floor": 350.0, "cycles": 50}, 0.0, 0.0)[1][0]                                                        # the control charged none: nothing could have fired
    assert not judge_mini(k, dict(k), {"income": 1300.0, "floor": 350.0, "cycles": 49}, -300.0, 0.0)[2][0]                                                     # a different number of cycles
    assert not judge_mini(k, dict(k), {"income": 1200.0, "floor": 350.0, "cycles": 50}, -300.0, 0.0)[3][0]                                                     # the income did not move by the swap
    assert not judge_mini(k, dict(k), {"income": 1300.0, "floor": 350.0, "cycles": 50}, None, None)[1][0]                                                      # an unread stats file is a failure, not a pass
    # the structural checks: identical floating and a closed-profit gap equal to the income gap pass; a floating that differs, or a gap that does not add up, fails
    g_ok = {"float_max": 0.0, "closed_gap": 300.0}                                       # the arm minus the control, like the income gap
    res = judge_mini(k, dict(k), {"income": 1300.0, "floor": 350.0, "cycles": 50}, -300.0, 0.0, gap=g_ok)
    assert len(res) == 6 and all(ok for ok, _ in res), res
    assert not judge_mini(k, dict(k), {"income": 1300.0, "floor": 350.0, "cycles": 50}, -300.0, 0.0, gap=dict(g_ok, float_max=0.5))[4][0]
    assert not judge_mini(k, dict(k), {"income": 1300.0, "floor": 350.0, "cycles": 50}, -300.0, 0.0, gap=dict(g_ok, closed_gap=250.0))[5][0]
    # the tolerance is 6%: 4.2% passes, 8% does not
    assert judge_mini(k, dict(k), {"income": 1300.0 * 1.0 + 12.6, "floor": 350.0, "cycles": 50}, -300.0, 0.0)[3][0]
    assert not judge_mini(k, dict(k), {"income": 1324.0, "floor": 350.0, "cycles": 50}, -300.0, 0.0)[3][0]
    # predictions on synthetic portfolios: income 50000 vs -80000, 8 legs positive of 9 vs 5, floor 200 vs 300 (-33%)
    def port(inc, pos, fl):
        rows = {"L%d" % i: {"income": (1.0 if i < pos else -1.0)} for i in range(9)}
        return {"rows": rows, "all": {"income": inc, "floor": fl}}
    pr = predictions(port(-80000.0, 5, 300.0), port(50000.0, 8, 200.0))
    assert [v for _, v, _ in pr] == ["СБЫЛОСЬ", "СБЫЛОСЬ", "СБЫЛОСЬ", "не сработало"], pr
    pr = predictions(port(-80000.0, 5, 300.0), port(-1000.0, 6, 290.0))
    assert [v for _, v, _ in pr] == ["ПРОМАХ", "ПРОМАХ", "ПРОМАХ", "СРАБОТАЛО"], pr
    # mini and run_all on stubs: a missing control stops the cell; a failing launch is counted; a run of nothing to do returns 0; memory waits then gives up
    calls = []
    assert mini(launcher=lambda *a, **k: calls.append(a) or 0, loader=lambda n, s, e: None, log=lambda *a: None) == 2 and calls == []
    todo_calls = []
    rc = run_all(launcher=lambda n, s, e, **k: todo_calls.append((n, s, e)) or 0, loader=lambda n, s, e: {} if n == "control" and s in ("USDJPY", "GBPCAD") and e == "mid" else None,
                 mem_ok=lambda need: True, log=lambda *a: None)
    assert rc == 0 and todo_calls == [("swap0", "USDJPY", "mid"), ("swap0", "GBPCAD", "mid")] or sorted(todo_calls) == [("swap0", "GBPCAD", "mid"), ("swap0", "USDJPY", "mid")], todo_calls
    assert run_all(launcher=lambda *a, **k: 1, loader=lambda n, s, e: {} if n == "control" and s == "USDJPY" and e == "mid" else None, mem_ok=lambda need: True, log=lambda *a: None) == 2
    slept = []
    assert run_all(launcher=lambda *a, **k: 0, loader=lambda n, s, e: {} if n == "control" and s == "USDJPY" and e == "mid" else None, mem_ok=lambda need: False, log=lambda *a: None,
                   sleep=lambda s: slept.append(s), poll=10.0, max_wait=30.0) == 3 and slept == [10.0, 10.0, 10.0]
    # launch builds the child command with the cost-stats variable in the CHILD's environment, never in this process
    seen = {}
    launch("swap0", "USDJPY", "mid", stats=os.path.join(ROOT, "logs", "t532", "selftest_stats"), run=lambda cmd, env, cwd: seen.update(cmd=cmd, env=env) or type("R", (), {"returncode": 0})())
    assert seen["cmd"][-4:] == ["--one", "swap0", "USDJPY", "mid"] and seen["env"].get("NEVOD_COST_STATS", "").endswith("selftest_stats") and "NEVOD_COST_STATS" not in os.environ
    print("t532_swap_arm self-test: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--one", nargs=3, metavar=("WORLD", "SYM", "ERA"), help="one cell in this process (worlds: swap0, ctl2)")
    ap.add_argument("--window", nargs=2, metavar=("D0", "D1"), help="a probe window instead of the era's (with --one)")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--write", default=None)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.one:
        if a.one[0] not in ("swap0", "ctl2"):
            raise SystemExit("мир %r: считаются только swap0 и ctl2 (контроль не перезаписывается)" % a.one[0])
        one(a.one[0], a.one[1], a.one[2], window=tuple(a.window) if a.window else None)
        return 0
    if a.mini:
        return mini()
    if a.run:
        return run_all()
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
