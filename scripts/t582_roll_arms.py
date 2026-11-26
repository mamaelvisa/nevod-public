# -*- coding: utf-8 -*-
"""T-582: THE STATIC AND THE CAUSAL ARM OF THE T-531 ROLLING WINDOWS - what the live bots would have done over the long history, and what the adaptive schedule owes to its look-ahead there.

WHY. The head numbers of the project about the long history (T-531: the floor and the yearly ratio of the nine champions over 168 clean-start windows of 4.1 years, no window at 0.8, 0.061 a year
on the capital of all eras) were computed in the ADAPTIVE mode, whose schedule knows the range of the hour it stands in (FINDINGS T-582.1: with a causal stamp the money of the card on its own tape
moves by more than 10% on 6 pairs of 7, NZDCHF +21 483 -> -34 293, and the static set has a floor up to 8 times deeper). The live bots are STATIC. Here the same windows are run twice more, from the
same clean account with the same champion and the same signed tape:
  static  = the schedule OFF (`t485_reserve.run_history(static=True)`: the twin of scripts/t556_static_twin.py, the ADX field off, `force_static` of scripts/run_fixed_pass.py);
  causal  = the schedule ON but stamped one bar later (the wrapper of scripts/t581_schedule_shift.py, inside the process of the run).
Each arm is put beside the control document of T-531 WINDOW BY WINDOW (a paired count: won / lost / tied by the yearly ratio), with the numerator (income), the denominator (the piggy floor) and the trades.

THE CELLS. A subset chosen by a rule fixed BEFORE any arm ran: the starts that all nine legs share, one per class of events inside the window - 2011-01-20 (euro crisis 2011-08 and the SNB day), 2013-01-20 (the
SNB day only), 2015-01-20 (no named event), 2018-01-20 (covid 2020-03): 36 cells of the 168. `--starts all` asks for every planned cell.

    python -X utf8 scripts/t582_roll_arms.py --plan
    python -X utf8 scripts/t582_roll_arms.py --mini --arm static             # two cells of one leg, judged
    python -X utf8 scripts/t582_roll_arms.py --run --arm static --workers 2  # every planned cell without a document, resumable
    python -X utf8 scripts/t582_roll_arms.py --chain --workers 2             # the night chain: mini-run -> static -> causal -> the report written (detach it: detach_run.py --name roll_chain -- ...)
    python -X utf8 scripts/t582_roll_arms.py --report --write                # docs/reports/T582_roll_arms.txt
    python -X utf8 scripts/t582_roll_arms.py --self-test
"""
# table:ok - the rows are paired window by window against the T-531 control and carry the numerator, the denominator and the trades; the verdict is a paired count of an arm against its control
from __future__ import annotations

import argparse
import datetime as dt
import os
import statistics
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
for _p in (ROOT, SCRIPTS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

ARMS = ("static", "causal")
SUB = {"static": "roll_static", "causal": "roll_causal"}
PATCH = {"static": {"use_adx_gate": False}, "causal": {"use_adx_gate": True}}      # the causal patch repeats the champion's own value: an identity that gives the arm a name
STARTS = ("2011-01-20", "2013-01-20", "2015-01-20", "2018-01-20")
MINI_SYM = "USDJPY"
MINI_STARTS = ("2013-01-20", "2018-01-20")
LOGDIR = os.path.join(ROOT, "logs", "t582_roll")
OUT = os.path.join(ROOT, "docs", "reports", "T582_roll_arms.txt")
TOL = 1e-9
MIN_LEGS = 3                                                                        # a portfolio line needs this many legs with both documents
OUTCOME = {1: "выиграла", -1: "проиграла", 0: "поровну"}


# ------------------------------------------------------------------ cells and documents ------

def filter_starts(cells: dict, starts) -> dict:
    """The cells whose start is in `starts` (None keeps all), the order of every leg unchanged."""
    return {s: [c for c in v if starts is None or c[0] in starts] for s, v in cells.items()}


def planned(starts=STARTS, syms=None, plan_fn=None) -> dict:
    """{sym: [(d0, d1)]} of the T-531 plan restricted to `starts`."""
    import t531_rolling_floor as F
    plan_fn = plan_fn or F.plan
    pl = plan_fn(syms) if syms else plan_fn()
    return filter_starts(pl["cells"], starts)


def doc_path(arm: str, sym: str, d0: str, d1: str) -> str:
    import t485_reserve as R
    return R.hist_path(sym, d0, d1, arm, SUB[arm])


def load_doc(arm: str, sym: str, d0: str, d1: str):
    """The saved document of an arm (the same readability test as the control's loader: it must carry the sides and the hours), or None."""
    import gzip
    import json
    p = doc_path(arm, sym, d0, d1)
    if not os.path.exists(p):
        return None
    try:
        with gzip.open(p, "rt", encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError, EOFError):
        return None
    return doc if doc.get("sides") and doc.get("leg", {}).get("hours") else None


def champion_gate_on(sym: str, R=None, catalog_cls=None) -> bool:
    """Does the symbol's champion have the ADX gate on? The causal arm patches use_adx_gate to True to give itself a name: that is an identity only where the champion has it on."""
    if R is None:
        import t485_reserve as R
    if catalog_cls is None:
        from python_bridge.catalog.store import RunCatalog as catalog_cls
    cat, rid = R.champion_ref(sym)
    c = catalog_cls(os.path.join(ROOT, "run_catalog", cat))
    try:
        cfg = c.get_document(rid).get("config", {})
    finally:
        close = getattr(c, "close", None)
        if close:
            close()
    return bool(cfg.get("use_adx_gate", True))


# ------------------------------------------------------------------ running ------

def one(arm: str, sym: str, d0: str, d1: str, log=print, R=None, ss=None, module=None) -> str:
    """One cell of an arm in THIS process: resumed when the saved document answers the request, else run and saved."""
    if arm not in ARMS:
        raise SystemExit("ОТКАЗ: рука %r неизвестна, есть %s" % (arm, ", ".join(ARMS)))
    if R is None:
        import t485_reserve as R
    path = doc_path(arm, sym, d0, d1)
    if R.resume(path, R.doc_identity(sym, PATCH[arm]), log=log):
        log("[T-582] %s %s %s..%s уже посчитано" % (arm, sym, d0, d1))
        return path
    if arm == "static":
        return R.run_history(sym, d0, d1, log=log, sub=SUB[arm], static=True)
    if ss is None:
        import t581_schedule_shift as ss
    if module is None:
        import importlib
        module = importlib.import_module(ss.MODULE)
    if not champion_gate_on(sym, R=R):
        raise SystemExit("ОТКАЗ: у чемпиона %s ворота ADX выключены - заплатка use_adx_gate=True не была бы тождеством, причинную руку не считаю" % sym)
    record: dict = {}
    with ss.patched(module, record):
        out = R.run_history(sym, d0, d1, log=log, config_patch=PATCH[arm], arm=arm, sub=SUB[arm])
    if not record.get("calls"):
        raise SystemExit("ОТКАЗ: подмена расписания не сработала (build_schedule_rows не вызывался): %s %s %s..%s НЕ причинный, документ %s нельзя читать" % (arm, sym, d0, d1, out))
    log("[T-582] %s %s %s..%s: расписание причинное: строк %d, сдвиг %d с, вызовов построителя %d" % (arm, sym, d0, d1, record["rows"], record["step"], record["calls"]))
    return out


def popen_for(arm: str, popen=subprocess.Popen):
    """The `popen` of t531_rolling_floor.run_all with its command rewritten to run THIS script's `--one ARM SYM D0 D1` (that function builds [python, -u, -X, utf8, <its file>, --one, SYM, D0, D1])."""
    def _popen(cmd, **kw):
        return popen([cmd[0], "-u", "-X", "utf8", os.path.abspath(__file__), "--one", arm] + list(cmd[6:]), **kw)
    return _popen


def run_all(arm: str, cells: dict, workers: int = 2, popen=subprocess.Popen, **kw) -> int:
    """Every cell of the arm without a document, `workers` at a time, a new one only when the machine has the memory (the loop of t531_rolling_floor.run_all, resumable); 0, 2 (some failed), 3 (no memory)."""
    import t531_rolling_floor as F
    kw.setdefault("logdir", os.path.join(LOGDIR, arm))
    return F.run_all(cells, workers=workers, loader=lambda s, d0, d1: load_doc(arm, s, d0, d1), popen=popen_for(arm, popen), **kw)


# ------------------------------------------------------------------ the paired comparison ------

def compare(cells: dict, arm: str, card_loader=None, arm_loader=None, numbers=None) -> list:
    """[{sym, d0, d1, card, arm}] for every cell that has BOTH documents; card/arm are the numbers {income, floor, trades, years, yearly} of t531_rolling_floor.numbers."""
    import t531_rolling_floor as F
    card_loader = card_loader or F.load_doc
    arm_loader = arm_loader or (lambda s, d0, d1: load_doc(arm, s, d0, d1))
    numbers = numbers or F.numbers
    rows = []
    for sym, cs in cells.items():
        for d0, d1 in cs:
            c, a = card_loader(sym, d0, d1), arm_loader(sym, d0, d1)
            if c is None or a is None:
                continue
            rows.append({"sym": sym, "d0": d0, "d1": d1, "card": numbers(c), "arm": numbers(a)})
    return rows


def _cmp_yearly(a, b) -> int:
    """+1 when the arm's yearly ratio is higher than the control's beyond TOL, -1 when lower, 0 when equal or when neither exists; a missing one loses to an existing one."""
    if a is None and b is None:
        return 0
    if a is None:
        return -1
    if b is None:
        return 1
    return 1 if a > b + TOL else (-1 if a < b - TOL else 0)


def _median(xs):
    return statistics.median(xs) if xs else None


def verdict(rows: list) -> dict:
    """The paired count of the arm against the control, window by window: won / lost / tied by the yearly ratio, and the two halves of it - windows where the arm's floor is deeper and where its income is lower
    (the decomposition), the median of the arm-to-control floor ratio (a positive control floor only), the median of the income change in percent (a positive control income only) and of the trades ratio."""
    won = sum(1 for r in rows if _cmp_yearly(r["arm"]["yearly"], r["card"]["yearly"]) > 0)
    lost = sum(1 for r in rows if _cmp_yearly(r["arm"]["yearly"], r["card"]["yearly"]) < 0)
    tied = len(rows) - won - lost
    deeper = sum(1 for r in rows if r["arm"]["floor"] > r["card"]["floor"] + TOL)
    lower = sum(1 for r in rows if r["arm"]["income"] < r["card"]["income"] - TOL)
    fr = [r["arm"]["floor"] / r["card"]["floor"] for r in rows if r["card"]["floor"] > 0]
    ip = [100.0 * (r["arm"]["income"] - r["card"]["income"]) / r["card"]["income"] for r in rows if r["card"]["income"] > 0]
    tr = [r["arm"]["trades"] / r["card"]["trades"] for r in rows if r["card"]["trades"]]
    return {"n": len(rows), "won": won, "lost": lost, "tied": tied, "floor_deeper": deeper, "income_lower": lower, "floor_ratio_median": _median(fr), "income_pct_median": _median(ip),
            "trades_ratio_median": _median(tr)}


def by_leg(rows: list) -> dict:
    out = {}
    for r in rows:
        out.setdefault(r["sym"], []).append(r)
    return out


def snb_split(rows: list):
    """(windows with the SNB day inside, the other windows)."""
    import t531_rolling_floor as F
    a = [r for r in rows if "2015-01 SNB" in F.events_in(r["d0"], r["d1"])]
    return a, [r for r in rows if r not in a]


def portfolio_rows(cells: dict, arm: str, card_loader=None, arm_loader=None, portfolio=None) -> list:
    """For every start where at least MIN_LEGS legs have both documents: the legs on one account (piggy bank), control and arm. [(d0, legs, card, arm)] with card/arm = {income, floor, yearly} or None."""
    import t531_rolling_floor as F
    card_loader = card_loader or F.load_doc
    arm_loader = arm_loader or (lambda s, d0, d1: load_doc(arm, s, d0, d1))
    if portfolio is None:
        import t508_floor_levers as T

        def portfolio(docs):
            pr = T.portfolio_era(docs, ks=())
            return None if pr is None else pr["all"]
    starts = sorted({d0 for cs in cells.values() for d0, _ in cs})
    out = []
    for d0 in starts:
        dc, da = {}, {}
        for sym, cs in cells.items():
            for a, b in cs:
                if a != d0:
                    continue
                c, x = card_loader(sym, a, b), arm_loader(sym, a, b)
                if c is not None and x is not None:
                    dc[sym], da[sym] = c, x
        if len(dc) >= MIN_LEGS:
            out.append((d0, len(dc), portfolio(dc), portfolio(da)))
    return out


def _f(v, spec="%.2f"):
    return "-" if v is None else spec % v


def render(arm: str, cells: dict, rows: list, port: list, when: str | None = None) -> str:
    when = when or dt.datetime.now().strftime("%d.%m.%Y %H:%M")
    total = sum(len(v) for v in cells.values())
    v = verdict(rows)
    L = ["T-582: СКОЛЬЗЯЩИЕ ОКНА ДЛИННОЙ ИСТОРИИ, РУКА '%s' ПРОТИВ КОНТРОЛЯ T-531 (тот же чемпион, чистый счёт, та же подписанная лента)" % arm.upper(),
         "ПРОИСХОЖДЕНИЕ: scripts/t582_roll_arms.py --report, %s; контроль = logs/t485_hist/roll (T-531, расписание как есть), рука = logs/t485_hist/%s (%s); окна по 1497 дней, чистый счёт, копилка (T-508); спланировано %d окон, с обоими документами %d" % (
             when, SUB[arm], "расписание ВЫКЛЮЧЕНО, как у живого бота" if arm == "static" else "расписание то же, метка строки + длина бара", total, len(rows)),
         ""]
    if not rows:
        L.append("РУКА %s: окон с обоими документами нет." % arm.upper())
        return "\n".join(L) + "\n"
    L.append("ПАРНЫЙ СЧЁТ по годовому отношению (рука против контроля НА ТОМ ЖЕ окне): выиграла %d, проиграла %d, поровну %d из %d окон" % (v["won"], v["lost"], v["tied"], v["n"]))
    L.append("   ЧИСЛИТЕЛЬ: доход ликвидации ниже у руки в %d окнах из %d, медиана изменения дохода %s%% (только окна с положительным доходом контроля)" % (v["income_lower"], v["n"], _f(v["income_pct_median"], "%+.1f")))
    L.append("   ЗНАМЕНАТЕЛЬ: пол копилки глубже у руки в %d окнах из %d, медиана отношения пола руки к полу контроля %s" % (v["floor_deeper"], v["n"], _f(v["floor_ratio_median"], "x%.2f")))
    L.append("   СДЕЛОК: медиана отношения числа сделок руки к контролю %s" % _f(v["trades_ratio_median"], "x%.2f"))
    a, b = snb_split(rows)
    for name, part in (("окна с днём SNB внутри", a), ("остальные окна", b)):
        if part:
            w = verdict(part)
            L.append("   %-24s: окон %d; выиграла %d, проиграла %d, поровну %d; пол глубже в %d; медиана пола %s" % (name, w["n"], w["won"], w["lost"], w["tied"], w["floor_deeper"], _f(w["floor_ratio_median"], "x%.2f")))
    L.append("")
    L.append("ПО НОГАМ (медианы - справочно, вердикт - парный счёт): годовое отношение контроль -> рука | пол контроль -> рука | доход контроль -> рука | выиграла/проиграла/поровну")
    for sym, part in by_leg(rows).items():
        w = verdict(part)
        L.append("   %-7s окон %2d | %s -> %s | %7.0f -> %7.0f | %8.0f -> %8.0f | %d/%d/%d" % (
            sym, len(part), _f(_median([r["card"]["yearly"] for r in part if r["card"]["yearly"] is not None])), _f(_median([r["arm"]["yearly"] for r in part if r["arm"]["yearly"] is not None])),
            _median([r["card"]["floor"] for r in part]), _median([r["arm"]["floor"] for r in part]), _median([r["card"]["income"] for r in part]), _median([r["arm"]["income"] for r in part]),
            w["won"], w["lost"], w["tied"]))
    L.append("")
    L.append("ОКНА: нога, старт, конец | контроль: доход, пол, год, сделок | рука: доход, пол, год, сделок | исход")
    for r in rows:
        c, x = r["card"], r["arm"]
        L.append("      %-7s %-10s %-10s | %8.0f %8.0f %5s %5d | %8.0f %8.0f %5s %5d | %s" % (
            r["sym"], r["d0"], r["d1"], c["income"], c["floor"], _f(c["yearly"]), c["trades"], x["income"], x["floor"], _f(x["yearly"]), x["trades"], OUTCOME[_cmp_yearly(x["yearly"], c["yearly"])]))
    L.append("")
    if port:
        L.append("ПОРТФЕЛЬ (ноги на одном счёте, копилка; старт - где у не менее %d ног есть оба документа): доход, пол, годовое отношение; контроль, затем рука" % MIN_LEGS)
        for d0, n, pc, pa in port:
            L.append("   %-10s ног %d | контроль %s %s %s | рука %s %s %s" % (d0, n, _f(pc and pc["income"], "%.0f"), _f(pc and pc["floor"], "%.0f"), _f(pc and pc["yearly"]),
                                                                           _f(pa and pa["income"], "%.0f"), _f(pa and pa["floor"], "%.0f"), _f(pa and pa["yearly"])))
        L.append("")
    L.append("ГРАНИЦА КОРПУСА: подмножество окон (стартов %d, ног %d), выбранное правилом до счёта; окна одной ноги перекрываются на три четверти и делят события; лента Dukascopy дороже ленты Robo и имеет свой спред; "
             "своп - нынешняя спецификация (T-537.1)." % (len({r["d0"] for r in rows}), len(by_leg(rows))))
    L.append("ДОЛГ T-582: остальные окна (всего 168 у контроля) и портфель по всем стартам; пересчёт сертификатов только по слову оператора.")
    return "\n".join(L) + "\n"


# ------------------------------------------------------------------ mini and report ------

def mini(arm: str, workers: int = 2, runner=None, loader=None, log=print, cells=None, numbers=None, control_loader=None) -> int:
    """The judged mini-run (CLAUDE.md: after a code edit, a mini-run BEFORE the long one): MINI_SYM at MINI_STARTS, `workers` at a time. The changed path fired if the arm's document carries its mark
    (static: static True and config_patch use_adx_gate False; causal: arm causal and static False) AND the cycles differ from the control's (a number that could appear only if the schedule was really
    switched off / shifted). Returns 0 when both hold in every cell, else 2."""
    import t531_rolling_floor as F
    runner = runner or run_all
    loader = loader or (lambda s, d0, d1: load_doc(arm, s, d0, d1))
    control_loader = control_loader or F.load_doc
    numbers = numbers or F.numbers
    if cells is None:
        cells = planned(MINI_STARTS, (MINI_SYM,))
    mc = {s: v for s, v in cells.items() if v}
    log("[T-582] мини-прогон: рука %s, ноги %s, окон %d" % (arm, ",".join(mc), sum(len(v) for v in mc.values())))
    t0 = time.time()
    rc = runner(arm, mc, workers=workers)
    log("[T-582] мини-прогон: счёт занял %.1f мин, код %s" % ((time.time() - t0) / 60.0, rc))
    bad = []
    for s, cs in mc.items():
        for d0, d1 in cs:
            a, c = loader(s, d0, d1), control_loader(s, d0, d1)
            if a is None or c is None:
                bad.append("%s %s: документа нет (рука %s, контроль %s)" % (s, d0, "есть" if a is not None else "нет", "есть" if c is not None else "нет"))
                continue
            if arm == "static":
                marked = a.get("static") is True and a.get("config_patch") == PATCH["static"] and a.get("arm") == "static"
            else:
                marked = a.get("arm") == "causal" and a.get("static") is False
            log("   %s %s..%s: метка руки %s, циклов рука/контроль %s/%s, доход контроль %s, рука %s" % (s, d0, d1, "ЕСТЬ" if marked else "НЕТ", a.get("cycles_n"), c.get("cycles_n"),
                                                                                                 _f(numbers(c)["income"], "%.0f"), _f(numbers(a)["income"], "%.0f")))
            if not marked:
                bad.append("%s %s: у документа нет метки руки" % (s, d0))
            if a.get("cycles_n") == c.get("cycles_n"):
                bad.append("%s %s: число циклов руки равно контролю - изменённый путь мог не сработать" % (s, d0))
    for what in bad:
        log("   [НЕТ] " + what)
    log("[T-582] мини-прогон: %s" % ("ПУТЬ СРАБОТАЛ" if not bad and rc == 0 else "ЕСТЬ ПРОВАЛЫ (%d) - полный счёт не запускать" % (len(bad) + (1 if rc else 0))))
    return 0 if not bad and rc == 0 else 2


def run_report(arm: str, starts=STARTS) -> str:
    cells = planned(starts)
    return render(arm, cells, compare(cells, arm), portfolio_rows(cells, arm))


def report_text(starts=STARTS) -> str:
    """The report of both arms, one after the other."""
    return "".join(run_report(arm, starts) + "\n" for arm in ARMS)


def chain(workers: int = 2, starts=STARTS, mini_fn=None, run_fn=None, text_fn=None, out: str | None = None, log=print) -> int:
    """The night chain: the judged mini-run of the static arm, then the static arm, then the causal arm (its first cell is its own mini-run: `one` refuses a run whose wrapper never fired), then the report of
    both arms written to OUT. Stops at the first failure and says so; a red mini-run never launches the full run."""
    mini_fn, run_fn, text_fn = mini_fn or mini, run_fn or run_all, text_fn or report_text
    out = out or OUT
    rc = mini_fn("static", workers=workers)
    if rc:
        log("[T-582] chain: мини-прогон красный (код %s) - полный счёт НЕ запускается" % rc)
        return rc
    cells = planned(starts)
    for arm in ARMS:
        rc = run_fn(arm, cells, workers=workers)
        if rc:
            log("[T-582] chain: рука %s закончилась кодом %s - остановка" % (arm, rc))
            return rc
        log("[T-582] chain: рука %s посчитана" % arm)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(text_fn(starts))
    log("[T-582] chain: отчёт записан в %s" % out)
    return 0


# ------------------------------------------------------------------ self-test ------

def self_test() -> int:
    import contextlib
    import inspect
    import io
    import json
    import gzip
    import shutil
    import tempfile
    import types
    import t485_reserve as R0

    # ---- cells: filter keeps the order, None keeps everything, an empty leg stays a key
    cs = {"A": [("2011-01-20", "x"), ("2012-01-20", "y"), ("2013-01-20", "z")], "B": [("2012-01-20", "q")]}
    assert filter_starts(cs, ("2011-01-20", "2013-01-20")) == {"A": [("2011-01-20", "x"), ("2013-01-20", "z")], "B": []}
    assert filter_starts(cs, None) == cs and filter_starts({}, STARTS) == {}
    assert planned(("2012-01-20",), plan_fn=lambda *a: {"cells": cs, "skipped": {}}) == {"A": [("2012-01-20", "y")], "B": [("2012-01-20", "q")]}
    seen_args = []
    planned(None, ("A", "B"), plan_fn=lambda *a: seen_args.append(a) or {"cells": {}})
    planned(None, None, plan_fn=lambda *a: seen_args.append(a) or {"cells": {}})
    assert seen_args == [(("A", "B"),), ()], seen_args                                         # the legs are passed on only when asked for
    assert STARTS == ("2011-01-20", "2013-01-20", "2015-01-20", "2018-01-20") and set(MINI_STARTS) <= set(STARTS) and ARMS == ("static", "causal") and MIN_LEGS == 3
    assert PATCH["static"] == {"use_adx_gate": False} and PATCH["causal"] == {"use_adx_gate": True} and SUB["static"] == "roll_static" and SUB["causal"] == "roll_causal"

    # ---- paths: one directory and one name per arm, the arm in the file name
    ps, pc = doc_path("static", "USDJPY", "2013-01-20", "2017-02-25"), doc_path("causal", "USDJPY", "2013-01-20", "2017-02-25")
    assert ps.replace("\\", "/").endswith("/roll_static/USDJPY_static_2013-01-20_2017-02-25.json.gz") and pc.replace("\\", "/").endswith("/roll_causal/USDJPY_causal_2013-01-20_2017-02-25.json.gz"), (ps, pc)

    # ---- load_doc: a missing file, an unreadable one and a document without sides or hours are None; a good one is returned
    tmp = tempfile.mkdtemp(prefix="t582_")
    old_dir = R0.HIST_DIR
    try:
        R0.HIST_DIR = os.path.join(tmp, "hist")
        assert load_doc("static", "AAA", "2011-01-20", "2015-02-25") is None
        p = doc_path("static", "AAA", "2011-01-20", "2015-02-25")
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(b"not gzip")
        assert load_doc("static", "AAA", "2011-01-20", "2015-02-25") is None
        for bad_doc in ({"sides": {}, "leg": {"hours": [[0, 0.0, 0.0]]}}, {"sides": {"long": 1}, "leg": {"hours": []}}, {"sides": {"long": 1}}):
            with gzip.open(p, "wt", encoding="utf-8") as f:
                json.dump(bad_doc, f)
            assert load_doc("static", "AAA", "2011-01-20", "2015-02-25") is None, bad_doc
        good = {"sides": {"long": 1}, "leg": {"hours": [[0, 0.0, 0.0]]}, "arm": "static"}
        with gzip.open(p, "wt", encoding="utf-8") as f:
            json.dump(good, f)
        assert load_doc("static", "AAA", "2011-01-20", "2015-02-25") == good and load_doc("causal", "AAA", "2011-01-20", "2015-02-25") is None
    finally:
        R0.HIST_DIR = old_dir
        shutil.rmtree(tmp, ignore_errors=True)

    # ---- one(): a stub run store records what was asked
    class FakeR:
        def __init__(self, resumed=False):
            self.calls, self.resumed = [], resumed

        @staticmethod
        def hist_path(sym, d0, d1, arm="", sub=""):
            return "/h/%s/%s_%s_%s_%s" % (sub, sym, arm, d0, d1)

        @staticmethod
        def doc_identity(sym, patch=None):
            return {"sym": sym, "patch": patch}

        def resume(self, path, want, log=print):
            self.calls.append(("resume", path, want))
            return self.resumed

        def run_history(self, sym, d0, d1, log=print, **kw):
            self.calls.append(("run", sym, d0, d1, dict(kw)))
            return "/h/out"

    class FakeSS:
        MODULE = "fake.module"

        def __init__(self, fire=True):
            self.fire, self.entered = fire, 0

        def patched(self, module, record):
            @contextlib.contextmanager
            def cm():
                self.entered += 1
                if self.fire:
                    record.update({"calls": 1, "rows": 10, "step": 3600})
                yield record
            return cm()
    mod = types.SimpleNamespace()
    g = globals()
    real_gate, real_doc_path = g["champion_gate_on"], g["doc_path"]
    g["doc_path"] = lambda arm, sym, d0, d1: "/h/%s/%s_%s_%s_%s" % (SUB[arm], sym, arm, d0, d1)
    try:
        r = FakeR()
        assert one("static", "AAA", "2011-01-20", "2015-02-25", log=lambda m: None, R=r) == "/h/out"
        assert r.calls[0] == ("resume", "/h/roll_static/AAA_static_2011-01-20_2015-02-25", {"sym": "AAA", "patch": {"use_adx_gate": False}}), r.calls
        assert r.calls[1] == ("run", "AAA", "2011-01-20", "2015-02-25", {"sub": "roll_static", "static": True}), r.calls
        r = FakeR(resumed=True)
        msgs = []
        assert one("static", "AAA", "2011-01-20", "2015-02-25", log=msgs.append, R=r) == "/h/roll_static/AAA_static_2011-01-20_2015-02-25" and [c[0] for c in r.calls] == ["resume"] and "уже посчитано" in msgs[0]
        g["champion_gate_on"] = lambda sym, R=None, catalog_cls=None: True
        ss, r = FakeSS(), FakeR()
        assert one("causal", "AAA", "2011-01-20", "2015-02-25", log=lambda m: None, R=r, ss=ss, module=mod) == "/h/out"
        assert ss.entered == 1 and r.calls[0][2] == {"sym": "AAA", "patch": {"use_adx_gate": True}}
        assert r.calls[1] == ("run", "AAA", "2011-01-20", "2015-02-25", {"config_patch": {"use_adx_gate": True}, "arm": "causal", "sub": "roll_causal"}), r.calls
        r = FakeR()
        try:                                                    # the wrapper never fired: refused
            one("causal", "AAA", "2011-01-20", "2015-02-25", log=lambda m: None, R=r, ss=FakeSS(fire=False), module=mod)
            raise AssertionError("a causal run whose wrapper never fired must be refused")
        except SystemExit as e:
            assert "подмена расписания не сработала" in str(e)
        g["champion_gate_on"] = lambda sym, R=None, catalog_cls=None: False
        r2, ss2 = FakeR(), FakeSS()
        try:                                                    # a champion with the gate off: the patch would not be an identity
            one("causal", "AAA", "2011-01-20", "2015-02-25", log=lambda m: None, R=r2, ss=ss2, module=mod)
            raise AssertionError("a champion without the ADX gate must be refused for the causal arm")
        except SystemExit as e:
            assert "ворота ADX выключены" in str(e) and not [c for c in r2.calls if c[0] == "run"] and ss2.entered == 0
        try:
            one("nope", "AAA", "2011-01-20", "2015-02-25", R=FakeR())
            raise AssertionError("an unknown arm must be refused")
        except SystemExit as e:
            assert "неизвестна" in str(e)
    finally:
        g["champion_gate_on"], g["doc_path"] = real_gate, real_doc_path

    # ---- champion_gate_on: reads the champion card's config; a missing field means on (the SupervisorConfig default); the catalog is closed
    class FakeCat:
        closed = []

        def __init__(self, root):
            self.root = root

        def get_document(self, rid):
            return {"config": {"use_adx_gate": False} if self.root.endswith("OFF") else ({} if self.root.endswith("EMPTY") else {"use_adx_gate": True})}

        def close(self):
            FakeCat.closed.append(self.root)

    class FakeR2:
        def __init__(self, cat):
            self.cat = cat

        def champion_ref(self, sym):
            return (self.cat, "rid")
    assert champion_gate_on("A", R=FakeR2("ON"), catalog_cls=FakeCat) is True and champion_gate_on("A", R=FakeR2("OFF"), catalog_cls=FakeCat) is False and champion_gate_on("A", R=FakeR2("EMPTY"), catalog_cls=FakeCat) is True
    assert len(FakeCat.closed) == 3 and FakeCat.closed[0].replace("\\", "/").endswith("run_catalog/ON")

    # ---- popen_for: the command of t531_rolling_floor.run_all is rewritten to this script's --one ARM
    seen = []
    pp = popen_for("static", popen=lambda cmd, **kw: seen.append((cmd, kw)) or "proc")
    assert pp(["py", "-u", "-X", "utf8", "/x/t531.py", "--one", "USDJPY", "2013-01-20", "2017-02-25"], cwd="/r", stdout=1) == "proc"
    assert seen[0][0] == ["py", "-u", "-X", "utf8", os.path.abspath(__file__), "--one", "static", "USDJPY", "2013-01-20", "2017-02-25"] and seen[0][1] == {"cwd": "/r", "stdout": 1}, seen

    # ---- run_all: every cell without a document is launched through this script, the ones with a document are not
    launched = []

    class FakeProc:
        @staticmethod
        def poll():
            return 0
    done = {("USDJPY", "2013-01-20")}
    real_load = g["load_doc"]
    g["load_doc"] = lambda arm, s, d0, d1: {"x": 1} if (s, d0) in done else None
    td = tempfile.mkdtemp(prefix="t582l_")
    try:
        rc = run_all("causal", {"USDJPY": [("2013-01-20", "e1"), ("2018-01-20", "e2")], "NZDCHF": [("2013-01-20", "e3")]}, workers=2,
                     popen=lambda cmd, **kw: launched.append(cmd) or FakeProc(), mem_ok=lambda need: True, sleep=lambda s: None, log=lambda m: None, logdir=td)
    finally:
        g["load_doc"] = real_load
        shutil.rmtree(td, ignore_errors=True)
    assert rc == 0 and len(launched) == 2, (rc, launched)
    import inspect
    assert inspect.signature(run_all).parameters["workers"].default == 2 and inspect.signature(mini).parameters["workers"].default == 2          # two workers: the disk is the ceiling of a tick driver
    assert [c[4:] for c in launched] == [[os.path.abspath(__file__), "--one", "causal", "USDJPY", "2018-01-20", "e2"], [os.path.abspath(__file__), "--one", "causal", "NZDCHF", "2013-01-20", "e3"]], launched

    # ---- compare: only cells with both documents, the numbers of each side from its own document
    docs_c = {("A", "d1"): {"n": dict(income=100.0, floor=50.0, trades=10, years=4.1, yearly=0.5)}, ("A", "d2"): {"n": dict(income=-10.0, floor=40.0, trades=8, years=4.1, yearly=-0.06)},
              ("B", "d1"): {"n": dict(income=200.0, floor=100.0, trades=20, years=4.1, yearly=0.49)}}
    docs_a = {("A", "d1"): {"n": dict(income=50.0, floor=100.0, trades=14, years=4.1, yearly=0.12)}, ("B", "d1"): {"n": dict(income=300.0, floor=100.0, trades=18, years=4.1, yearly=0.73)}}
    cells2 = {"A": [("d1", "e1"), ("d2", "e2")], "B": [("d1", "e1")], "C": [("d1", "e1")]}
    rows = compare(cells2, "static", card_loader=lambda s, d0, d1: docs_c.get((s, d0)), arm_loader=lambda s, d0, d1: docs_a.get((s, d0)), numbers=lambda d: d["n"])
    assert [(r["sym"], r["d0"], r["d1"]) for r in rows] == [("A", "d1", "e1"), ("B", "d1", "e1")] and rows[0]["card"]["income"] == 100.0 and rows[0]["arm"]["income"] == 50.0 and rows[1]["arm"]["trades"] == 18, rows

    # ---- the paired comparison of the yearly ratio: higher / lower / equal within TOL / a missing one loses to an existing one
    assert _cmp_yearly(0.6, 0.5) == 1 and _cmp_yearly(0.4, 0.5) == -1 and _cmp_yearly(0.5, 0.5) == 0 and _cmp_yearly(0.5 + TOL / 2, 0.5) == 0 and _cmp_yearly(0.5 + 2 * TOL, 0.5) == 1 and _cmp_yearly(0.5 - 2 * TOL, 0.5) == -1
    assert _cmp_yearly(0.5 + TOL, 0.5) == 0 and _cmp_yearly(0.5 - TOL, 0.5) == 0                  # exactly TOL apart is still a tie
    assert _cmp_yearly(None, None) == 0 and _cmp_yearly(None, 0.1) == -1 and _cmp_yearly(0.1, None) == 1 and _cmp_yearly(-0.2, None) == 1 and _cmp_yearly(None, -0.2) == -1

    # ---- verdict: the counts, the two halves, the medians (a positive base only), the empty case
    assert verdict([]) == {"n": 0, "won": 0, "lost": 0, "tied": 0, "floor_deeper": 0, "income_lower": 0, "floor_ratio_median": None, "income_pct_median": None, "trades_ratio_median": None}

    def mk(sym, d0, ci, cf, ai, af, ct=10, at=10):
        return {"sym": sym, "d0": d0, "d1": "e", "card": dict(income=ci, floor=cf, trades=ct, years=4.0, yearly=(ci / 4.0) / cf if cf > 0 else None),
                "arm": dict(income=ai, floor=af, trades=at, years=4.0, yearly=(ai / 4.0) / af if af > 0 else None)}
    rs = [mk("A", "x1", 100.0, 50.0, 40.0, 100.0, 10, 20),      # lost: income down 60%, floor deeper (x2.0), trades x2.0
          mk("A", "x2", 100.0, 50.0, 100.0, 50.0, 10, 10),      # tied
          mk("B", "x1", 100.0, 50.0, 300.0, 40.0, 10, 5),       # won: income +200%, floor shallower (x0.8), trades x0.5
          mk("B", "x2", -20.0, 40.0, -50.0, 80.0, 4, 8)]        # lost: negative control income (outside the income percent), floor x2.0, trades x2.0
    v = verdict(rs)
    assert (v["n"], v["won"], v["lost"], v["tied"]) == (4, 1, 2, 1) and v["floor_deeper"] == 2 and v["income_lower"] == 2, v
    assert v["floor_ratio_median"] == statistics.median([2.0, 1.0, 0.8, 2.0]) == 1.5 and v["income_pct_median"] == statistics.median([-60.0, 0.0, 200.0]) == 0.0
    assert v["trades_ratio_median"] == statistics.median([2.0, 1.0, 0.5, 2.0]) == 1.5
    assert verdict([mk("A", "x", 100.0, 0.0, 10.0, 5.0)])["floor_ratio_median"] is None and verdict([mk("A", "x", 0.0, 5.0, 10.0, 5.0)])["income_pct_median"] is None      # a zero base gives no ratio
    assert verdict([mk("A", "x", 100.0, 50.0, 100.0, 50.0, 0, 5)])["trades_ratio_median"] is None                                                                          # no trades in the control: no ratio
    assert verdict([mk("A", "x", 100.0, 50.0, 100.0, 50.0 + 2 * TOL)])["floor_deeper"] == 1 and verdict([mk("A", "x", 100.0, 50.0, 100.0, 50.0 + TOL / 2)])["floor_deeper"] == 0 and verdict([mk("A", "x", 100.0, 50.0, 100.0, 50.0 + TOL)])["floor_deeper"] == 0
    assert verdict([mk("A", "x", 100.0, 50.0, 100.0 - 2 * TOL, 50.0)])["income_lower"] == 1 and verdict([mk("A", "x", 100.0, 50.0, 100.0 - TOL / 2, 50.0)])["income_lower"] == 0 and verdict([mk("A", "x", 100.0, 50.0, 100.0 - TOL, 50.0)])["income_lower"] == 0
    assert verdict([mk("A", "x", 1.0, 0.5, 1.0, 1.0)])["floor_ratio_median"] == 2.0                 # a positive floor below 1 still gives a ratio
    assert verdict([mk("A", "x", 100.0, 50.0, 150.0, 50.0)])["income_pct_median"] == 50.0 and verdict([mk("A", "x", 0.5, 1.0, 0.75, 1.0)])["income_pct_median"] == 50.0       # exact percent, small positive base
    assert set(by_leg(rs)) == {"A", "B"} and len(by_leg(rs)["A"]) == 2 and by_leg([]) == {}

    # ---- the SNB split follows the events of t531_rolling_floor
    snb = [{"sym": "A", "d0": "2011-01-20", "d1": "2015-02-25"}, {"sym": "A", "d0": "2015-01-20", "d1": "2019-02-25"}]
    a, b = snb_split(snb)
    assert [r["d0"] for r in a] == ["2011-01-20"] and [r["d0"] for r in b] == ["2015-01-20"]

    # ---- portfolio: a start needs MIN_LEGS legs with BOTH documents; the portfolio function gets the docs of that start only
    pcalls = []

    def pf(docs):
        pcalls.append(sorted(docs))
        return {"income": float(len(docs)), "floor": 10.0, "yearly": 0.1}
    cellsp = {s: [("s1", "e1"), ("s2", "e2")] for s in ("A", "B", "C")}
    have = {("A", "s1"), ("B", "s1"), ("C", "s1"), ("A", "s2"), ("B", "s2")}
    out = portfolio_rows(cellsp, "static", card_loader=lambda s, d0, d1: {"c": 1} if (s, d0) in have else None, arm_loader=lambda s, d0, d1: {"a": 1} if (s, d0) in have and s != "C" else None, portfolio=pf)
    assert out == [] and pcalls == [], (out, pcalls)                                  # s1: C has no arm document -> 2 legs; s2: A and B only
    out = portfolio_rows(cellsp, "static", card_loader=lambda s, d0, d1: {"c": 1} if (s, d0) in have else None, arm_loader=lambda s, d0, d1: {"a": 1} if (s, d0) in have else None, portfolio=pf)
    assert [(o[0], o[1]) for o in out] == [("s1", 3)] and out[0][2] == out[0][3] == {"income": 3.0, "floor": 10.0, "yearly": 0.1} and pcalls == [["A", "B", "C"], ["A", "B", "C"]], (out, pcalls)

    fake_t508 = types.SimpleNamespace(portfolio_era=lambda docs, ks=(): None if len(docs) == 3 and "A" not in docs else {"all": {"income": 1.0, "floor": 2.0, "yearly": 0.3}, "ks": ks})
    saved_mod = sys.modules.get("t508_floor_levers")
    sys.modules["t508_floor_levers"] = fake_t508
    try:
        have3 = lambda s, d0, d1: {"d": 1}                                                    # noqa: E731
        got = portfolio_rows({"A": [("s1", "e")], "B": [("s1", "e")], "C": [("s1", "e")]}, "static", card_loader=have3, arm_loader=have3)
        assert got == [("s1", 3, {"income": 1.0, "floor": 2.0, "yearly": 0.3}, {"income": 1.0, "floor": 2.0, "yearly": 0.3})], got      # the 'all' row of the real function, nothing else
        got = portfolio_rows({"B": [("s1", "e")], "C": [("s1", "e")], "D": [("s1", "e")]}, "static", card_loader=have3, arm_loader=have3)
        assert got == [("s1", 3, None, None)], got                                             # the function has nothing to say: None, not a crash
    finally:
        if saved_mod is None:
            del sys.modules["t508_floor_levers"]
        else:
            sys.modules["t508_floor_levers"] = saved_mod

    # ---- render: the header names the arm and the counts, one line per window, the portfolio and the border; no nan; the empty case says so
    text = render("static", {"A": [("x1", "e"), ("x2", "e")], "B": [("x1", "e"), ("x2", "e")]}, rs, [("x1", 3, {"income": 5.0, "floor": 10.0, "yearly": 0.12}, None)], when="01.01.2026 00:00")
    lines = text.split("\n")
    assert "РУКА 'STATIC'" in lines[0], lines[0]
    assert "01.01.2026 00:00" in lines[1] and "спланировано 4 окон, с обоими документами 4" in lines[1] and "ВЫКЛЮЧЕНО" in lines[1], lines[1]
    assert any("выиграла 1, проиграла 2, поровну 1 из 4 окон" in x for x in lines), text
    assert any("пол копилки глубже у руки в 2 окнах из 4" in x and "x1.50" in x for x in lines) and any("ниже у руки в 2 окнах из 4" in x and "+0.0%" in x for x in lines), text
    assert any("СДЕЛОК" in x and "x1.50" in x for x in lines)
    assert [x for x in lines if x.startswith("      ") and "|" in x].__len__() == 4 and sum(1 for x in lines if x.startswith("      ") and x.endswith("выиграла")) == 1 and sum(1 for x in lines if x.startswith("      ") and x.endswith("проиграла")) == 2, text
    leg_a = [x for x in lines if x.startswith("   A ")]
    leg_b = [x for x in lines if x.startswith("   B ")]
    assert leg_a == ["   A       окон  2 | 0.50 -> 0.30 |      50 ->      75 |      100 ->       70 | 0/1/1"], leg_a                    # medians of the two windows of leg A
    assert leg_b == ["   B       окон  2 | 0.19 -> 0.86 |      45 ->      60 |       40 ->      125 | 1/1/0"], leg_b
    assert any(x.startswith("   x1") and "ног 3" in x and "рука - - -" in x and "контроль 5 10 0.12" in x for x in lines), text
    assert "ГРАНИЦА КОРПУСА" in text and "стартов 2, ног 2" in text and "nan" not in text.lower()
    tc = render("causal", {"A": [("x1", "e")]}, rs[:1], [], when="x")
    assert "'CAUSAL'" in tc.split("\n")[0] and "метка строки + длина бара" in tc.split("\n")[1] and "ПОРТФЕЛЬ" not in tc
    te = render("static", {"A": [("x1", "e")]}, [], [], when="x")
    assert "окон с обоими документами нет" in te and te.count("\n") <= 4

    # ---- mini: judged on the mark of the arm and on the cycles differing; the runner and the loaders are stubs
    cdocs = {("U", "d1"): {"cycles_n": 1000, "inc": 10.0}, ("U", "d2"): {"cycles_n": 800, "inc": 5.0}}
    nums = lambda d: {"income": d["inc"]}                              # noqa: E731
    pm = {"static": True, "config_patch": {"use_adx_gate": False}, "arm": "static"}
    good_static = {("U", "d1"): dict(pm, cycles_n=1500, inc=4.0), ("U", "d2"): dict(pm, cycles_n=900, inc=3.0)}
    cl = lambda s, d0, d1: cdocs.get((s, d0))                           # noqa: E731
    two = {"U": [("d1", "e1"), ("d2", "e2")], "V": []}

    def run_mini(arm, docs, cells=two, rc=0):
        logs, ran = [], []
        code = mini(arm, runner=lambda a, mc, workers=2: ran.append((a, mc, workers)) or rc, loader=lambda s, d0, d1: docs.get((s, d0)), log=logs.append, cells=cells, numbers=nums, control_loader=cl)
        return code, logs, ran
    real_time = time.time
    clock = [1000.0, 1120.0]
    time.time = lambda: clock.pop(0)                                    # exactly two readings: the start and the end of the run
    try:
        code, logs, ran = run_mini("static", good_static)
    finally:
        time.time = real_time
    assert any("счёт занял 2.0 мин, код 0" in m for m in logs), logs
    assert code == 0 and ran == [("static", {"U": [("d1", "e1"), ("d2", "e2")]}, 2)] and any("ПУТЬ СРАБОТАЛ" in m for m in logs) and any("метка руки ЕСТЬ, циклов рука/контроль 1500/1000, доход контроль 10, рука 4" in m for m in logs), (code, ran, logs)
    same = dict(good_static)
    same[("U", "d2")] = dict(good_static[("U", "d2")], cycles_n=800)         # the same number of cycles as the control: the path may not have fired
    code, logs, _ = run_mini("static", same)
    assert code == 2 and any("равно контролю" in m for m in logs) and any("ЕСТЬ ПРОВАЛЫ (1)" in m for m in logs), logs
    for field, value in (("static", False), ("config_patch", {}), ("arm", "control")):
        code, logs, _ = run_mini("static", {k: dict(v, **{field: value}) for k, v in good_static.items()})
        assert code == 2 and any("нет метки руки" in m for m in logs), (field, logs)
    code, logs, _ = run_mini("static", {}, cells={"U": [("d1", "e1")]})
    assert code == 2 and any("документа нет (рука нет, контроль есть)" in m for m in logs), logs
    code, logs, _ = run_mini("static", good_static, rc=3)
    assert code == 2 and any("ЕСТЬ ПРОВАЛЫ (1)" in m for m in logs)                                           # the runner failed
    good_causal = {("U", "d1"): {"cycles_n": 200, "static": False, "arm": "causal", "inc": 1.0}}
    assert run_mini("causal", good_causal, cells={"U": [("d1", "e1")]})[0] == 0
    for field, value in (("arm", "static"), ("static", True)):
        assert run_mini("causal", {k: dict(v, **{field: value}) for k, v in good_causal.items()}, cells={"U": [("d1", "e1")]})[0] == 2, field

    # ---- chain: the judged mini-run first, then the static and the causal arm, then the report; the first failure stops it
    steps: list = []
    td2 = tempfile.mkdtemp(prefix="t582c_")
    real_planned = g["planned"]
    one_cell = {"A": [("d", "e")]}
    g["planned"] = lambda starts=STARTS, syms=None, plan_fn=None: steps.append(("planned", starts)) or one_cell
    try:
        out_file = os.path.join(td2, "chain.txt")

        def mini_ok(arm, workers=2):
            steps.append(("mini", arm, workers))
            return 0

        def run_ok(arm, cells, workers=2):
            steps.append(("run", arm, workers, cells))
            return 0

        def text_fn(starts):
            steps.append(("text", starts))
            return "REPORT" + chr(10)
        msgs: list = []
        assert chain(workers=3, starts=("s",), mini_fn=mini_ok, run_fn=run_ok, text_fn=text_fn, out=out_file, log=msgs.append) == 0
        assert steps == [("mini", "static", 3), ("planned", ("s",)), ("run", "static", 3, one_cell), ("run", "causal", 3, one_cell), ("text", ("s",))], steps
        assert open(out_file, encoding="utf-8").read() == "REPORT" + chr(10) and msgs == ["[T-582] chain: рука static посчитана", "[T-582] chain: рука causal посчитана", "[T-582] chain: отчёт записан в " + out_file], msgs
        steps.clear()
        msgs.clear()
        os.remove(out_file)
        assert chain(mini_fn=lambda arm, workers=2: 2, run_fn=run_ok, text_fn=text_fn, out=out_file, log=msgs.append) == 2          # a red mini-run: nothing else happens
        assert steps == [] and not os.path.exists(out_file) and msgs == ["[T-582] chain: мини-прогон красный (код 2) - полный счёт НЕ запускается"], (steps, msgs)
        msgs.clear()
        assert chain(mini_fn=mini_ok, run_fn=lambda arm, cells, workers=2: 3 if arm == "static" else 0, text_fn=text_fn, out=out_file, log=msgs.append) == 3
        assert not os.path.exists(out_file) and msgs == ["[T-582] chain: рука static закончилась кодом 3 - остановка"], msgs                  # the causal arm is not started
        steps.clear()
        msgs.clear()
        ran: list = []
        assert chain(mini_fn=mini_ok, run_fn=lambda arm, cells, workers=2: ran.append(arm) or (4 if arm == "causal" else 0), text_fn=text_fn, out=out_file, log=msgs.append) == 4
        assert ran == ["static", "causal"] and not os.path.exists(out_file) and msgs[-1] == "[T-582] chain: рука causal закончилась кодом 4 - остановка", (ran, msgs)
        assert inspect.signature(chain).parameters["workers"].default == 2 and inspect.signature(chain).parameters["starts"].default == STARTS
        real_out = g["OUT"]
        g["OUT"] = out_file
        try:
            assert chain(mini_fn=mini_ok, run_fn=run_ok, text_fn=text_fn, log=lambda m: None) == 0 and open(out_file, encoding="utf-8").read() == "REPORT" + chr(10)      # the default output file is OUT
        finally:
            g["OUT"] = real_out
        g["run_report"], real_rr = (lambda arm, starts=STARTS: "R-%s" % arm), g["run_report"]
        try:
            assert report_text(("s",)) == "R-static" + chr(10) + "R-causal" + chr(10)
        finally:
            g["run_report"] = real_rr
    finally:
        g["planned"] = real_planned
        shutil.rmtree(td2, ignore_errors=True)

    # ---- main: the wiring of the modes (the heavy functions are stubs); --report --write writes both arms
    td = tempfile.mkdtemp(prefix="t582m_")
    saved = {k: g[k] for k in ("planned", "load_doc", "one", "run_report", "mini", "run_all", "chain", "OUT")}
    calls = []
    try:
        g["planned"] = lambda starts=STARTS, syms=None, plan_fn=None: calls.append(("planned", starts)) or {"AAA": [("2011-01-20", "e1"), ("2013-01-20", "e2"), ("2015-01-20", "e3")]}
        g["load_doc"] = lambda arm, s, d0, d1: {"x": 1} if d0 != "2015-01-20" else None
        g["one"] = lambda arm, sym, d0, d1, **kw: calls.append(("one", arm, sym, d0, d1)) or "/p"
        g["run_report"] = lambda arm, starts=STARTS: calls.append(("report", arm, starts)) or "REPORT-%s\n" % arm
        g["mini"] = lambda arm, workers=2, **kw: calls.append(("mini", arm, workers)) or 0
        g["run_all"] = lambda arm, cells, workers=2, **kw: calls.append(("run", arm, workers, cells)) or 0
        g["chain"] = lambda workers=2, starts=STARTS, **kw: calls.append(("chain", workers, starts)) or (5 if starts is None else 0)
        g["OUT"] = os.path.join(td, "out.txt")
        triple = {"AAA": [("2011-01-20", "e1"), ("2013-01-20", "e2"), ("2015-01-20", "e3")]}

        def run_main(argv):
            calls.clear()
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = main_args(argv)
            return code, list(calls), buf.getvalue()
        code, got, printed = run_main(["--one", "causal", "USDJPY", "2013-01-20", "2017-02-25"])
        assert code == 0 and got == [("one", "causal", "USDJPY", "2013-01-20", "2017-02-25")] and printed == "/p\n", (got, printed)
        code, got, printed = run_main(["--plan", "--arm", "static"])
        assert code == 0 and got == [("planned", STARTS)] and printed == "AAA     окон  3, документов руки  2: 2011-01-20, 2013-01-20, 2015-01-20\n", (got, printed)
        code, got, _ = run_main(["--mini", "--arm", "causal", "--workers", "3"])
        assert code == 0 and got == [("mini", "causal", 3)], got
        code, got, _ = run_main(["--chain", "--workers", "4"])
        assert code == 0 and got == [("chain", 4, STARTS)], got
        code, got, _ = run_main(["--chain", "--starts", "all"])
        assert code == 5 and got == [("chain", 2, None)], (code, got)                                           # the code of the chain is the code of the process
        code, got, _ = run_main(["--run"])                                                                      # the defaults: the subset of the rule, two workers, the static arm
        assert code == 0 and got == [("planned", STARTS), ("run", "static", 2, triple)], got
        code, got, _ = run_main(["--run", "--arm", "causal", "--starts", "all", "--workers", "1"])
        assert code == 0 and got == [("planned", None), ("run", "causal", 1, triple)], got
        code, got, printed = run_main(["--report"])
        assert code == 0 and got == [("report", "static", STARTS), ("report", "causal", STARTS)] and printed == "REPORT-static\n\nREPORT-causal\n\n\n" and not os.path.exists(g["OUT"]), (got, printed)
        code, got, _ = run_main(["--report", "--write", "--starts", "all"])
        assert code == 0 and got == [("report", "static", None), ("report", "causal", None)], got
        assert open(g["OUT"], encoding="utf-8").read() == "REPORT-static\n\nREPORT-causal\n\n", open(g["OUT"], encoding="utf-8").read()
        code, got, printed = run_main([])
        assert code == 0 and got == [] and "usage:" in printed, printed
    finally:
        for k, val in saved.items():
            g[k] = val
        shutil.rmtree(td, ignore_errors=True)

    print("t582_roll_arms self-test: OK")
    return 0


def main_args(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--plan", action="store_true", help="print the planned cells of the arm and how many have a document")
    ap.add_argument("--mini", action="store_true", help="two cells of one leg, judged")
    ap.add_argument("--run", action="store_true", help="every planned cell of the arm without a document")
    ap.add_argument("--chain", action="store_true", help="the night chain: judged mini-run of the static arm, the static arm, the causal arm, the report written")
    ap.add_argument("--one", nargs=4, metavar=("ARM", "SYM", "D0", "D1"), help="one cell in this process")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--write", action="store_true", help="with --report: write docs/reports/T582_roll_arms.txt")
    ap.add_argument("--arm", choices=ARMS, default="static")
    ap.add_argument("--starts", default="subset", help="'subset' (the four starts of the rule) or 'all'")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    starts = STARTS if a.starts == "subset" else None
    if a.one:
        arm, sym, d0, d1 = a.one
        print(one(arm, sym, d0, d1))
        return 0
    if a.plan:
        cells = planned(starts)
        for s, v in cells.items():
            print("%-7s окон %2d, документов руки %2d: %s" % (s, len(v), sum(1 for d0, d1 in v if load_doc(a.arm, s, d0, d1) is not None), ", ".join(d0 for d0, _ in v)))
        return 0
    if a.chain:
        return chain(workers=a.workers, starts=starts)
    if a.mini:
        return mini(a.arm, workers=a.workers)
    if a.run:
        return run_all(a.arm, planned(starts), workers=a.workers)
    if a.report:
        text = report_text(starts)
        print(text)
        if a.write:
            with open(OUT, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
        return 0
    ap.print_help()
    return 0


def main() -> int:
    if "--self-test" not in sys.argv:
        sys.stdout.reconfigure(encoding="utf-8")
    return main_args()


if __name__ == "__main__":
    raise SystemExit(main())
