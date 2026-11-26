# -*- coding: utf-8 -*-
"""T-517: DEPTH TO THE CLIFF PER LEG - an adaptive search over the ladder-depth arms cap4..cap7 (T-516 measured cap, cap2, cap3).

WHY. T-516 (FINDINGS T-516.1): a ladder one, two or three knees shorter pays outside the sample the champions were fitted to (early 2010-2014 and mid 2015-2022), but on our own tape (2022-2026) the depth hits a cliff: a lowered
cap leaves the cycle at the last allowed knee without the further averaging that pulled its break-even towards the price, it hangs, and the floor grows 1.4-4.3 times. The operator asked (02.10) for the depth to the cliff per leg.

THE CLIFF, defined BEFORE any run (docs/tasks.yaml T-517, accept 1): a cell COLLAPSES at depth k when the arm's paired verdict against the control is 'loss' (ratio worse than the control's by more than the 2% tie) AND (the ratio
fell by 30% or more OR the floor grew by 30% or more). First collapse = the smallest k that collapses; last safe depth = first collapse - 1; the safe common depth of a leg = the minimum over the eras of the last safe depth.

THE SEARCH. Local cells (the Dukascopy eras early and mid of the seven legs): per cell the depths 4, 5, 6, 7 in order, one run at a time, stopped after two collapses in a row; a cell whose cliff is already known from cap..cap3 is not probed
deeper. Two cells run at once (two engines: the machine has 80 GB and a run of a long window peaks at up to 23 GB). Our own tape (ours) goes to the farm in one go (`t514_farm_chain.py cap4,cap5,cap6,cap7 ...`); the report
reads every arm that has a document. Resumable: a run whose document exists is evaluated, not repeated.

    python -X utf8 scripts/t517_depth_search.py --self-test
    python -X utf8 scripts/t517_depth_search.py --cells                  # the plan: which cells are probed locally
    python -X utf8 scripts/t517_depth_search.py --search --workers 2     # the adaptive local search (detach it: hours)
    python -X utf8 scripts/t517_depth_search.py --report --write docs/reports/T517_depth_to_cliff.txt
"""
# table:ok - the depth table is a profile of one lever over depths with the verdict, floor, income and trades named, not a run-result ranking table
from __future__ import annotations

import argparse
import concurrent.futures as cf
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
import t514_lever_tournament as K                                # noqa: E402

STORE = os.path.join(ROOT, "logs", "t517")
SEARCH_LOG = os.path.join(STORE, "search.jsonl")
KS = (4, 5, 6, 7)                                                # the depths of this search; 1, 2, 3 are T-516's
ARM_OF = {k: name for name, k in K.DEPTH.items()}                # depth -> arm name
COLLAPSE_RATIO = -0.30                                           # pre-registered: the ratio fell by 30% or more ...
COLLAPSE_FLOOR = 0.30                                            # ... or the floor grew by 30% or more (and the verdict is 'loss')
STOP_AFTER = 2                                                   # collapses in a row after which a cell is not probed deeper
ERAS_LOCAL = ("early", "mid")


def collapsed(m: dict, c: dict) -> bool:
    """The pre-registered cliff test on one cell: metric of the arm m against the control c (K.cell_metric dicts)."""
    if K.verdict(c["yearly"], m["yearly"]) != "loss":
        return False
    d_fl = (m["floor"] - c["floor"]) / c["floor"] if c["floor"] > 0 else 0.0
    d_rt = (m["yearly"] / c["yearly"] - 1.0) if (c["yearly"] and c["yearly"] > 0 and m["yearly"] is not None) else None
    return d_fl >= COLLAPSE_FLOOR or (d_rt is not None and d_rt <= COLLAPSE_RATIO)


def judged(m: dict, c: dict) -> dict:
    d_rt = (m["yearly"] / c["yearly"] - 1.0) if (c["yearly"] and c["yearly"] > 0 and m["yearly"] is not None) else None
    d_fl = (m["floor"] - c["floor"]) / c["floor"] if c["floor"] > 0 else None
    tr = (m["trades"] / c["trades"]) if c["trades"] else None
    return {"collapsed": collapsed(m, c), "verdict": K.verdict(c["yearly"], m["yearly"]), "d_ratio": d_rt, "d_floor": d_fl, "trades": tr, "yearly": m["yearly"], "income": m["income"], "floor": m["floor"]}


# ------------------------------------------------------------------ one local cell: evaluate, run, search

def _control(sym: str, era: str):
    import t508_floor_levers as T
    d0, d1 = T.COMMON_ERA[era]
    return T._common_view(T._era_pick(T.era_docs(sym, False))[era], era), T._ep(d0), T._ep(d1)


def evaluate(sym: str, era: str, arm: str, _ctl_cache: dict = {}):
    """The judged cell of an arm that has its document, else None. The control is read once per cell."""
    key = (sym, era)
    if key not in _ctl_cache:
        ctl, a, b = _control(sym, era)
        _ctl_cache[key] = (K.cell_metric(ctl, a, b), a, b)
    c, a, b = _ctl_cache[key]
    p = K.run_path(sym, era, arm)
    if not os.path.exists(p):
        return None
    with gzip.open(p, "rt", encoding="utf-8") as f:
        doc = json.load(f)
    return judged(K.cell_metric(doc, a, b), c)


def run_arm(sym: str, era: str, arm: str, log=print) -> int:
    """One run in its own process through the tournament script (--one): the memory of a run is returned to the machine when it ends. Waits for memory first; 0 = the document exists afterwards."""
    if os.path.exists(K.run_path(sym, era, arm)):
        return 0
    import t509_rank_transfer as K9
    t0 = time.time()
    while K9.yielding() or not K9.mem_ok(K9.expected_peak_mb(sym, era)):
        if time.time() - t0 > 3 * 3600:
            log("[T-517] %s %s %s: три часа нет памяти - отказ, резюмируемо" % (sym, era, arm))
            return 5
        time.sleep(15)
    os.makedirs(STORE, exist_ok=True)
    with io.open(os.path.join(STORE, "run_%s_%s_%s.log" % (sym, era, arm)), "a", encoding="utf-8") as lf:
        rc = subprocess.call([sys.executable, "-u", "-X", "utf8", os.path.join(ROOT, "scripts", "t514_lever_tournament.py"), "--one", sym, era, arm], cwd=ROOT, stdout=lf, stderr=subprocess.STDOUT)
    return rc if os.path.exists(K.run_path(sym, era, arm)) else (rc or 1)


def known_cliff(sym: str, era: str, ev=evaluate):
    """The first collapsed depth among cap, cap2, cap3 (T-516), or None."""
    for arm in ("cap", "cap2", "cap3"):
        r = ev(sym, era, arm)
        if r and r["collapsed"]:
            return K.DEPTH[arm]
    return None


def search_cell(sym: str, era: str, ev=evaluate, run=run_arm, binds=None, log=print) -> dict:
    """Depths 4..7 of one cell in order. `binds(sym, era, k)` False = no cycle went deeper than the lowered cap, the arm would be a copy of the control (not run, not a collapse). Stops after STOP_AFTER collapses in a row."""
    if binds is None:
        cfg = K.champion_card_config(sym)
        binds = lambda s, e, k: K.cap_binds(s, e, cfg, k)                # noqa: E731
    out = {"sym": sym, "era": era, "known_cliff": known_cliff(sym, era, ev), "steps": [], "first_collapse": None}
    if out["known_cliff"] is not None:
        out["first_collapse"] = out["known_cliff"]
        log("[T-517] %s %s: обрыв уже известен из T-516 на глубине %d, глубже не ищу" % (sym, era, out["known_cliff"]))
        return out
    streak = 0
    for k in KS:
        arm = ARM_OF[k]
        if not binds(sym, era, k):
            out["steps"].append({"k": k, "arm": arm, "skipped": "потолок не связывает"})
            streak = 0
            continue
        rc = run(sym, era, arm)
        r = ev(sym, era, arm) if rc == 0 else None
        if r is None:
            out["steps"].append({"k": k, "arm": arm, "failed": rc})
            log("[T-517] %s %s %s: прогон не удался (код %s), ячейка остановлена" % (sym, era, arm, rc))
            break
        out["steps"].append(dict(r, k=k, arm=arm))
        log("[T-517] %s %s k=%d: вердикт %s, ратио %s, пол %s, обвал %s" % (sym, era, k, r["verdict"], "-" if r["d_ratio"] is None else "%+.0f%%" % (100 * r["d_ratio"]), "-" if r["d_floor"] is None else "%+.0f%%" % (100 * r["d_floor"]), "ДА" if r["collapsed"] else "нет"))
        streak = streak + 1 if r["collapsed"] else 0
        if r["collapsed"] and out["first_collapse"] is None:
            out["first_collapse"] = k
        if streak >= STOP_AFTER:
            break
    return out


def cells_to_search() -> list:
    return [(sym, era) for sym in K.LEGS for era in ERAS_LOCAL]


def search_all(workers: int = 2, log=print) -> list:
    os.makedirs(STORE, exist_ok=True)
    res = []
    with cf.ThreadPoolExecutor(max_workers=workers) as ex:                # fleet-policy-exempt: threads that only wait for subprocess runs (two engines at a time by the memory rule, not a compute pool)
        futs = {ex.submit(search_cell, s, e): (s, e) for s, e in cells_to_search()}
        for f in cf.as_completed(futs):
            try:
                r = f.result()
            except Exception as exc:                                      # noqa: BLE001
                r = {"sym": futs[f][0], "era": futs[f][1], "error": str(exc)[:300]}
                log("[T-517] %s %s: ОШИБКА %s" % (futs[f][0], futs[f][1], exc))
            res.append(r)
            with io.open(SEARCH_LOG, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
    return res


# ------------------------------------------------------------------ the report: every arm that has a document, ours included

def profile(sym: str, era: str, docs: dict) -> dict:
    """{k: judged cell} for depths 1..7 that have a document; `docs` is the {name: (doc, a, b)} of the era from K.cell_docs."""
    if "control" not in docs:
        return {}
    c = K.cell_metric(*docs["control"])
    out = {}
    for arm, k in K.DEPTH.items():
        if arm in docs:
            out[k] = judged(K.cell_metric(*docs[arm]), c)
    return out


def summarize_profile(pr: dict) -> dict:
    """first collapse, last safe depth, best-ratio depth among the safe ones and its gain, the deepest depth that has a document."""
    ks = sorted(pr)
    first = next((k for k in ks if pr[k]["collapsed"]), None)
    safe = [k for k in ks if first is None or k < first]
    best = max((k for k in safe if pr[k]["d_ratio"] is not None), key=lambda k: pr[k]["d_ratio"], default=None)
    return {"first_collapse": first, "last_safe": (safe[-1] if safe else None), "best": best, "best_gain": (pr[best]["d_ratio"] if best else None), "deepest": (ks[-1] if ks else None),
            "unjudged": bool(ks) and first is None and all(pr[k]["d_ratio"] is None for k in ks),     # no collapse found AND no ratio anywhere: the control has no positive ratio, 'no collapse' would be a silence, not a result (a cell that DID collapse, e.g. on the floor, is judged: dw-12 B-L1)
            "rises_to_cliff": bool(first and len(safe) >= 2 and pr[safe[-1]]["d_ratio"] is not None and pr[safe[-1]]["d_ratio"] >= max(pr[k]["d_ratio"] for k in safe if pr[k]["d_ratio"] is not None) - K.TIE)}


def safe_common(summaries: dict):
    """The safe common depth of a leg: the minimum over its eras of (first collapse - 1); eras without a collapse count at their deepest probed depth. summaries = {era: summarize_profile}."""
    vals = []
    for s in summaries.values():
        if s.get("unjudged"):
            continue
        if s["first_collapse"] is not None:
            vals.append(s["first_collapse"] - 1)
        elif s["deepest"] is not None:
            vals.append(s["deepest"])
    return min(vals) if vals else None


def render(profiles: dict) -> str:
    """profiles = {sym: {era: {k: judged}}}."""
    L = ["T-517: ГЛУБИНА ДО ОБРЫВА ПО НОГАМ (потолок колен ниже на 1-7, парно против контроля той же ячейки)",
         "ПРОИСХОЖДЕНИЕ: scripts/t517_depth_search.py --report, %s; обвал определён до прогонов: вердикт 'проиграла' И (ратио -30%% и хуже ИЛИ пол +30%% и больше); ячейка таблицы - изменение ратио против контроля, X - обвал, '=' нет данных (потолок не связывает или не считалось)" % time.strftime("%Y-%m-%d %H:%M"), ""]
    L.append("%-8s %-5s | %s | %s" % ("нога", "эпоха", " ".join("%6s" % ("k=%d" % k) for k in range(1, 8)), "первый обвал | последняя безопасная | лучшая глубина (выигрыш ратио)"))
    sums, cliffs = {}, []
    for sym in sorted(profiles):
        sums[sym] = {}
        for era in ("early", "mid", "ours"):
            pr = profiles[sym].get(era) or {}
            s = summarize_profile(pr)
            sums[sym][era] = s
            cells = []
            for k in range(1, 8):
                r = pr.get(k)
                cells.append("%6s" % ("=" if r is None else ("X" if r["collapsed"] else ("?" if r["d_ratio"] is None else "%+.0f%%" % (100 * r["d_ratio"])))))
            L.append("%-8s %-5s | %s | %12s | %17s | %s" % (sym, era, " ".join(cells), "не судится" if s["unjudged"] else ("нет до k=%s" % s["deepest"] if s["first_collapse"] is None and s["deepest"] else (s["first_collapse"] or "-")),
                                                               "-" if s["unjudged"] or s["last_safe"] is None else s["last_safe"], "-" if s["best"] is None else "k=%d (%+.0f%%)" % (s["best"], 100 * s["best_gain"])))
    L += ["", "БЕЗОПАСНАЯ ОБЩАЯ ГЛУБИНА ПО НОГАМ (минимум по эпохам из первый обвал минус 1; эпоха без обвала считается на глубине, до которой дошёл поиск):"]
    commons = {}
    for sym in sorted(sums):
        commons[sym] = safe_common(sums[sym])
        L.append("  %-8s %s  (early %s, mid %s, ours %s)" % (sym, commons[sym], *["не судится (ратио контроля не положительно)" if sums[sym][e]["unjudged"] else (("обвал на %d" % sums[sym][e]["first_collapse"]) if sums[sym][e]["first_collapse"] else ("без обвала до %s" % sums[sym][e]["deepest"])) for e in ("early", "mid", "ours")]))
    L += judge(sums, commons)
    return "\n".join(L) + "\n"


def judge(sums: dict, commons: dict) -> list:
    """predict_1002d (T-517, written before the first run of cap4-cap7) against the numbers; a miss is named by its number."""
    L = ["", "ПРЕДСКАЗАНИЯ T-517 (predict_1002d, записаны до прогонов) ПРОТИВ ЧИСЕЛ:"]

    def fc(sym, era):
        return sums.get(sym, {}).get(era, {}).get("first_collapse")

    def deep(sym, era):
        return sums.get(sym, {}).get(era, {}).get("deepest")
    d1 = []
    for sym, lo, hi in (("NZDUSD", 5, 7), ("EURCAD", 4, 6), ("USDCAD", 4, 5)):
        f = fc(sym, "ours")
        if sums.get(sym, {}).get("ours", {}).get("unjudged"):                                              # dw-12 B-L2: an unjudged cell is not 'no collapse'
            d1.append("%s не судится (ждали %d-%d) НЕТ" % (sym, lo, hi))
            continue
        ok = (f is not None and lo <= f <= hi) or (sym == "NZDUSD" and f is None and (deep(sym, "ours") or 0) >= 7)
        d1.append("%s %s (ждали %d-%d%s) %s" % (sym, "обвала нет до %s" % deep(sym, "ours") if f is None else "обвал на %d" % f, lo, hi, " или нет до 7" if sym == "NZDUSD" else "", "ДА" if ok else "НЕТ"))
    L.append("  (d1) первый обвал на нашей ленте: " + "; ".join(d1))
    ujd = lambda s, e: sums.get(s, {}).get(e, {}).get("unjudged")                                                      # noqa: E731
    early_free = sum(1 for s in sums if not ujd(s, "early") and fc(s, "early") is None and (deep(s, "early") or 0) >= 7)
    mid_legs = [s for s in sums if s != "EURCAD"]
    mid_free = sum(1 for s in mid_legs if not ujd(s, "mid") and fc(s, "mid") is None and (deep(s, "mid") or 0) >= 7)
    skipped = ["%s %s" % (s, e) for s in sorted(sums) for e in ("early", "mid") if ujd(s, e)]
    L.append("  (d2) без обвала до k=7 среди СУДИМЫХ ячеек: early %d из %d (ждали не менее 5 из 7), mid %d из %d (ждали не менее 3 из 6) - %s%s" % (
        early_free, sum(1 for s in sums if not ujd(s, "early")), mid_free, sum(1 for s in mid_legs if not ujd(s, "mid")),
        "СБЫЛОСЬ" if early_free >= 5 and mid_free >= 3 else "НЕ СБЫЛОСЬ", ("; не судятся (ратио контроля не положительно): " + ", ".join(skipped)) if skipped else ""))
    cl = [(s, e) for s in sums for e in sums[s] if sums[s][e]["first_collapse"] and len([1 for _ in [0]]) and sums[s][e]["last_safe"] and sums[s][e]["last_safe"] >= 2]
    rising = sum(1 for s, e in cl if sums[s][e]["rises_to_cliff"])
    L.append("  (d3) в ячейках с обвалом и не менее чем двумя безопасными глубинами ратио растёт до обрыва (последняя безопасная не хуже лучшей из безопасных на допуск): %d из %d (ждали не менее 60%%) - %s" % (
        rising, len(cl), "СБЫЛОСЬ" if cl and rising >= 0.6 * len(cl) else "НЕ СБЫЛОСЬ"))
    over = [s for s, v in commons.items() if v is None or v > 4]
    L.append("  (d4) безопасная общая глубина не больше 4 у каждой из семи ног: больше 4 у %s - %s" % (", ".join("%s (%s)" % (s, commons[s]) for s in over) or "никого", "СБЫЛОСЬ" if not over else "НЕ СБЫЛОСЬ"))
    return L


def report(write: str = None) -> str:
    profiles = {}
    for sym in K.LEGS:
        docs = K.cell_docs(sym)
        profiles[sym] = {era: profile(sym, era, docs.get(era) or {}) for era in ("early", "mid", "ours")}
    txt = render(profiles)
    if write:
        with io.open(write, "w", encoding="utf-8") as f:
            f.write(txt)
    return txt


# ------------------------------------------------------------------ self-test

def self_test() -> int:
    mk = lambda y, fl, inc=10.0, tr=100: {"yearly": y, "floor": fl, "income": inc, "trades": tr, "years": 1.0, "fires": None, "leaks": None}                # noqa: E731
    c = mk(1.0, 100.0)
    # the pre-registered cliff test: a 'loss' that is deep in ratio or in floor collapses; a mild loss, a tie and a win do not
    assert collapsed(mk(0.6, 100.0), c) and collapsed(mk(0.9, 140.0), c) and not collapsed(mk(0.93, 100.0), c) and not collapsed(mk(1.01, 100.0), c) and not collapsed(mk(1.5, 100.0), c)
    assert not collapsed(mk(0.7, 100.0), mk(None, 0.0)) and not collapsed(mk(0.5, 50.0), mk(-0.01, 100.0))                  # no ratio in the control: nothing to be a loss against
    # the search over one cell with fakes: a clean run to the end; a collapse at 5 and 6 stops the cell after 6; a lone collapse at 5 does not stop it; a known cliff means no run; a binding-less depth is skipped
    calls = []

    def runner(sym, era, arm):
        calls.append(arm)
        return 0

    def make_ev(flags, known=None):
        def ev(sym, era, arm):
            k = K.DEPTH[arm]
            if k in (1, 2, 3):
                return {"collapsed": known == k, "verdict": "loss" if known == k else "win", "d_ratio": 0.1, "d_floor": 0.0}
            f = flags.get(k)
            return None if f is None else {"collapsed": f, "verdict": "loss" if f else "win", "d_ratio": -0.5 if f else 0.2, "d_floor": 0.0}
        return ev
    always = lambda s, e, k: True                                                                                        # noqa: E731
    r = search_cell("S", "early", make_ev({4: False, 5: False, 6: False, 7: False}), runner, always, log=lambda *_: None)
    assert r["first_collapse"] is None and [s["k"] for s in r["steps"]] == [4, 5, 6, 7] and calls == ["cap4", "cap5", "cap6", "cap7"]
    calls.clear()
    r = search_cell("S", "mid", make_ev({4: False, 5: True, 6: True, 7: False}), runner, always, log=lambda *_: None)
    assert r["first_collapse"] == 5 and [s["k"] for s in r["steps"]] == [4, 5, 6] and calls == ["cap4", "cap5", "cap6"]    # two collapses in a row stop the cell
    calls.clear()
    r = search_cell("S", "mid", make_ev({4: False, 5: True, 6: False, 7: False}), runner, always, log=lambda *_: None)
    assert r["first_collapse"] == 5 and [s["k"] for s in r["steps"]] == [4, 5, 6, 7]                                       # a lone collapse does not stop the search; the first one is kept
    calls.clear()
    r = search_cell("S", "early", make_ev({}, known=3), runner, always, log=lambda *_: None)
    assert r["known_cliff"] == 3 and r["first_collapse"] == 3 and r["steps"] == [] and calls == []                          # the cliff of T-516 is not searched deeper
    r = search_cell("S", "early", make_ev({5: False, 6: False, 7: False}), runner, lambda s, e, k: k >= 5, log=lambda *_: None)
    assert [s.get("skipped") for s in r["steps"]][0] == "потолок не связывает" and [s["k"] for s in r["steps"] if "skipped" not in s] == [5, 6, 7]
    # the profile summary: first collapse, last safe, best depth, the rise to the cliff, the safe common depth of a leg
    pr = {1: {"collapsed": False, "d_ratio": 0.04}, 2: {"collapsed": False, "d_ratio": 0.06}, 3: {"collapsed": False, "d_ratio": 0.10}, 4: {"collapsed": True, "d_ratio": -0.4}}
    sm = summarize_profile(pr)
    assert sm["first_collapse"] == 4 and sm["last_safe"] == 3 and sm["best"] == 3 and sm["rises_to_cliff"] and sm["deepest"] == 4
    free = {1: {"collapsed": False, "d_ratio": 0.04}, 2: {"collapsed": False, "d_ratio": 0.05}}
    assert summarize_profile(free)["first_collapse"] is None and safe_common({"early": sm, "mid": summarize_profile(free)}) == 2 and safe_common({"early": summarize_profile(free)}) == 2
    unj = {1: {"collapsed": False, "d_ratio": None}, 2: {"collapsed": False, "d_ratio": None}}
    su = summarize_profile(unj)
    assert su["unjudged"] and not summarize_profile(free)["unjudged"] and safe_common({"early": su, "mid": summarize_profile(free)}) == 2 and safe_common({"early": su}) is None   # a cell with no ratio is not 'safe'
    assert "не судится" in render({"S": {"early": unj, "mid": free, "ours": {}}})
    txt = render({"S": {"early": pr, "mid": free, "ours": {}}})
    assert "БЕЗОПАСНАЯ ОБЩАЯ ГЛУБИНА" in txt and "(d1)" in txt and "(d4)" in txt and "X" in txt, txt
    print("t517_depth_search self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--cells", action="store_true")
    ap.add_argument("--search", action="store_true")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--published", action="store_true", help="T-522: measure every cell with the reading BEFORE the H1 fix (a closed hour is floating 0, scripts/t522_terminal_carry.leg_published); the default reading carries the last live floating")
    ap.add_argument("--write", metavar="PATH")
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:                                          # noqa: BLE001
            pass
    if a.self_test:
        return self_test()
    if a.cells:
        for s, e in cells_to_search():
            print("%-8s %-5s известный обрыв из T-516: %s" % (s, e, known_cliff(s, e)))
        return 0
    if a.search:
        res = search_all(a.workers)
        print("[T-517] ячеек %d, с обвалом %d" % (len(res), sum(1 for r in res if r.get("first_collapse"))))
        return 0
    if a.report:
        if a.published:
            import t508_floor_levers as T
            import t522_terminal_carry as C
            orig = T._leg
            T._leg = lambda doc, keep=("long", "short"), _o=orig: C.leg_published(doc, keep, _o)
            try:
                txt = report(a.write)
            finally:
                T._leg = orig
            print("(измерение ДО правки H1: закрытый час читается как плавающий 0, T-522)")
            print(txt)
        else:
            print(report(a.write))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
