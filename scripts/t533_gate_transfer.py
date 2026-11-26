# -*- coding: utf-8 -*-
"""T-533: DO THE PASSPORT GATE'S RESULTS TRANSFER FROM OUR TAPE TO THE LONG ERAS?

STAGE A (descriptive, no new runs). The campaign's passport gate (champion_judge, profile lab-4y) is judged on the very run that is then ranked: no_dead_side (no basket lives longer than 180 days,
none open at the cut older than that) and both_legs (every calendar year has trades on both sides). T-509 ran early and mid only for the candidates the gate let through on OUR tape (five pairs with a
gate: USDJPY, NZDCHF, GBPCAD, AUDCAD, GBPNZD; the other four pairs got a random sample because the gate passed 0-1 configs). Stage A says how many of the ones that passed on ours pass the same two
structural criteria on early and on mid.

STAGE B (the operator's word 03.10: 'делаем по твоим рекомендациям', run at night after the EURUSD download). The candidates that FAILED the gate on ours were never run on the long eras, so 'does
passing on ours predict passing on mid' could not be answered. Stage B draws 10 of them per gated pair (the SAME draw and the SAME gate judgement as scripts/t509_rank_transfer.py pick, a seeded
shuffle of the non-passers), runs each on early and mid from a clean account (100 runs of 5-15 minutes, resumable) and builds, per pair and era, the 2x2 table (passed the gate on ours / passed the two
structural criteria on the era) with phi, plus the median yearly income/floor of passers and non-passers. Thresholds of predict_1002j were written for 9 pairs; only the 5 gated pairs have both
columns (the other four pools passed 0-1 configs), so they are restated for 5 pairs in docs/tasks.yaml T-533 BEFORE the runs.

    python -X utf8 scripts/t533_gate_transfer.py --report --write docs/reports/T533_gate_transfer.txt     # stage A
    python -X utf8 scripts/t533_gate_transfer.py --select USDJPY --n 10                                    # stage B: draw the non-passers (saved to logs/t533)
    python -X utf8 scripts/t533_gate_transfer.py --mini                                                    # stage B judged mini-run: USDJPY, 2 non-passers x 2 eras
    python -X utf8 scripts/t533_gate_transfer.py --run-b USDJPY,NZDCHF,GBPCAD,AUDCAD,GBPNZD --workers 2   # stage B: the 100 runs
    python -X utf8 scripts/t533_gate_transfer.py --report-b --write docs/reports/T533_gate_transfer_b.txt
    python -X utf8 scripts/t533_gate_transfer.py --self-test
"""
# table:ok - the table is descriptive of a gate's transfer (a 2x2 count and phi per pair), not a lever verdict
from __future__ import annotations

import argparse
import gzip
import io
import json
import math
import os
import statistics
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

GATED = ("USDJPY", "NZDCHF", "GBPCAD", "AUDCAD", "GBPNZD")           # the pairs whose pool passed the campaign gate on our tape (T-509: 27, 29, 53, 36, 46 passers)
ERAS = ("early", "mid")
B_STORE = os.path.join(ROOT, "logs", "t533")
B_SEED = 533
B_N = 10                                  # non-passers per pair
SAMPLE = 120                              # the draw of scripts/t509_rank_transfer.py pick
PHI_LOW, PHI_HIGH = 0.2, 0.4              # predict_1002j (w1) and its kill
MID_BAND = 0.05                           # predict_1002j (w2): the medians of passers and non-passers within this
NEED = 4                                  # 6 of 9 and 7 of 9 of the original text, restated for the 5 gated pairs (about two thirds and three quarters, rounded up)


def structural(cycles: list, w1: str, policy: dict | None = None) -> tuple:
    """(both_legs, no_dead_side) of one run by the passport's own two functions (champion_judge, profile lab-4y); w1 = the window end 'YYYY-MM-DD'."""
    import champion_judge as J
    P = policy or J.POLICY["lab-4y"]
    return bool(J.crit_both_legs(cycles)[0]), bool(J.crit_no_dead_side(cycles, w1, P)[0])


def load_run(path: str) -> dict | None:
    if not os.path.exists(path):
        return None
    with gzip.open(path, "rt", encoding="utf-8") as f:
        d = json.load(f)
    return d if d.get("cycles_raw") else None


def pair_rates(sym: str, loader=load_run) -> dict:
    """{era: {"n", "both", "dead", "all"}} - how many of the pair's gate-passing candidates (champion apart) pass each structural criterion and both, on each long era; plus the champion's own
    verdict per era. A candidate whose run is missing on an era is not counted there (n says how many were)."""
    import t509_rank_transfer as T509
    import t508_floor_levers as T
    c = T509.load_cands(sym)
    names = [nm for nm in c["chosen"] if nm not in ("champion", "noop")]
    out = {}
    for era in ERAS:
        d0, d1 = T.COMMON_ERA[era]
        n = both = dead = allp = 0
        for nm in names:
            doc = loader(T509.run_path(sym, era, nm))
            if doc is None:
                continue
            b, nd = structural(doc["cycles_raw"], d1)
            n += 1
            both += 1 if b else 0
            dead += 1 if nd else 0
            allp += 1 if (b and nd) else 0
        out[era] = {"n": n, "both": both, "dead": dead, "all": allp}
    out["gate_applied"] = bool(c.get("gate_applied"))
    out["passers"] = c.get("passers")
    out["judged"] = c.get("judged")
    return out


def judge_w0(rates: dict, pairs: tuple = GATED) -> list:
    """predict_1002j stage A (w0) against the rates: [(text, verdict, numbers)]. rates = {sym: pair_rates()}. Held when 4 of 5 pairs have the mid rate <= 50% and the early rate <= 60%;
    refuted by a rate above 70% on both eras at 4 pairs."""
    def share(r, e):
        return r[e]["all"] / float(r[e]["n"]) if r[e]["n"] else None
    ok_mid = sum(1 for s in pairs if s in rates and share(rates[s], "mid") is not None and share(rates[s], "mid") <= 0.5)
    ok_early = sum(1 for s in pairs if s in rates and share(rates[s], "early") is not None and share(rates[s], "early") <= 0.6)
    high = sum(1 for s in pairs if s in rates and share(rates[s], "mid") is not None and share(rates[s], "early") is not None and share(rates[s], "mid") > 0.7 and share(rates[s], "early") > 0.7)
    return [("w0 доля прошедших на mid не выше 50% у не менее 4 пар из 5", "СБЫЛОСЬ" if ok_mid >= 4 else "ПРОМАХ", "у %d из %d" % (ok_mid, len(pairs))),
            ("w0 доля прошедших на early не выше 60% у не менее 4 пар из 5", "СБЫЛОСЬ" if ok_early >= 4 else "ПРОМАХ", "у %d из %d" % (ok_early, len(pairs))),
            ("УБИВАЕТ: доля выше 70% на обеих эпохах у 4 пар", "СРАБОТАЛО" if high >= 4 else "не сработало", "у %d из %d" % (high, len(pairs)))]


def report(loader=load_run) -> str:
    L = ["T-533 ЭТАП A: ПРОХОДЯТ ЛИ ПРОШЕДШИЕ ВОРОТА НА НАШЕЙ ЛЕНТЕ СТРУКТУРНЫЕ КРИТЕРИИ ПАСПОРТА НА ДЛИННЫХ ЭПОХАХ (scripts/t533_gate_transfer.py --report, %s)" % time.strftime("%Y-%m-%d %H:%M"),
         "ПРОИСХОЖДЕНИЕ: прогоны пула T-509 logs/t485_hist/pool (early 2010-05-20..2014-12-01 и mid 2015-01-20..2022-05-01, Dukascopy, чистый старт), кандидаты logs/t509/candidates_<нога>.json; "
         "критерии - функции champion_judge профиля lab-4y: no_dead_side (самая долгая корзина и открытая на срезе не старше 180 суток), both_legs (каждый календарный год есть сделки обеих сторон). "
         "Остальные критерии паспорта (длина окна, чудовище в окне, конечный депозит) на эпохах других длин не сопоставимы и не берутся.", ""]
    rates = {}
    L.append("  %-8s %-24s | %-34s | %-34s" % ("нога", "ворота на ours", "early: прогнано / оба / без мёртвой / обе стороны", "mid: прогнано / оба / без мёртвой / обе стороны"))
    for sym in GATED:
        try:
            r = pair_rates(sym, loader)
        except (OSError, ValueError, KeyError) as e:
            L.append("  %-8s нет набора или прогонов (%s)" % (sym, e))
            continue
        rates[sym] = r
        f = lambda e: "%3d / %3d (%3.0f%%) / %3d / %3d" % (r[e]["n"], r[e]["all"], 100.0 * r[e]["all"] / r[e]["n"] if r[e]["n"] else 0.0, r[e]["dead"], r[e]["both"])      # noqa: E731
        L.append("  %-8s прошли %s из %s %-9s | %-34s | %-34s" % (sym, r["passers"], r["judged"], "", f("early"), f("mid")))
    L.append("")
    L.append("ПРЕДСКАЗАНИЕ ЭТАПА A (predict_1002j, w0, записано до счёта) ПРОТИВ ЧИСЕЛ:")
    for what, verdict, num in judge_w0(rates):
        L.append("   (%s) - %s: %s" % (what, verdict, num))
    L.append("ЧИТАТЬ ТАК: это нижняя оценка переноса ворот, не вердикт о нём: непрошедшие на ours на early и mid не прогонялись (этап B, 100 новых прогонов, по слову оператора на нагрузку), поэтому "
             "нельзя отделить 'эпоха mid жёсткая для всех' от 'прохождение на ours ничего не предсказывает'. ГРАНИЦА КОРПУСА: пять пар с воротами, ячейки пары зависимы.")
    return "\n".join(L) + "\n"


# ----------------------------------------------------------------------------------------------------------------------------------------------------- stage B

def b_path(sym: str) -> str:
    return os.path.join(B_STORE, "nonpassers_%s.json" % sym)


def load_b(sym: str) -> dict:
    with io.open(b_path(sym), encoding="utf-8") as f:
        return json.load(f)


def choose_nonpassers(names: list, gate: dict, patches: dict, n: int, seed: int, sym: str) -> list:
    """The non-passers among the drawn names (gate False, a patch that differs from the champion), n of them by a seeded shuffle, sorted by name. Pure: the same inputs give the same pick."""
    import random
    pool = sorted(nm for nm in names if not gate.get(nm) and patches.get(nm))
    rng = random.Random("%s:%d:B" % (sym, seed))
    rng.shuffle(pool)
    return sorted(pool[:n])


def pick_nonpassers(sym: str, n: int = B_N, sample: int = SAMPLE, seed: int = B_SEED, log=print) -> dict:
    """Redo the draw and the gate judgement of t509_rank_transfer.pick for the pair (same seed, same sample, same gate), PROVE it reproduces what T-509 stored (passers count, judged count, the chosen
    passers in order), then choose n non-passers. Saved to logs/t533/nonpassers_<SYM>.json. Refuses when the draw does not reproduce: then 'non-passer' would not mean what T-509 meant."""
    import random
    import t509_rank_transfer as T509
    import t215_realmoney as rm
    import t274_honest_pool as H
    from python_bridge.catalog import cardfile
    rm.set_profile("robo")
    champ_path = str(cardfile.resolve(rm.champion_of(sym)["source"]))
    champ = dict(cardfile.read_json(champ_path)["config"])
    paths = [p for p in T509.pool_paths(sym) if os.path.abspath(p) != os.path.abspath(champ_path)]
    random.Random("%s:%d" % (sym, T509.SEED)).shuffle(paths)
    cfgs, gate = {}, {}
    for p in paths[:sample]:
        card = cardfile.read_json(p)
        nm = T509.name_of(p)
        cfgs[nm] = dict(card.get("config") or {})
        gate[nm] = bool(H.passport_of(card, sym, nm))
    patches = {nm: T509.patch_of(cfgs[nm], champ) for nm in cfgs}
    names = [nm for nm in cfgs if patches[nm]]
    passers = [nm for nm in names if gate[nm]]
    c = T509.load_cands(sym)
    stored = [x for x in c["chosen"] if x not in ("champion", "noop")]
    if not (c.get("judged") == len(names) and c.get("passers") == len(passers) and passers[:len(stored)] == stored):
        raise SystemExit("[T-533] %s: розыгрыш не воспроизводит T-509 (судили %s против %d, прошли %s против %d, порядок прошедших %s): 'не прошёл ворота' не значило бы то же самое"
                         % (sym, c.get("judged"), len(names), c.get("passers"), len(passers), "совпал" if passers[:len(stored)] == stored else "разошёлся"))
    chosen = choose_nonpassers(names, gate, patches, n, seed, sym)
    out = {"symbol": sym, "seed": seed, "n": n, "judged": len(names), "passers": len(passers), "nonpassers_total": len(names) - len(passers), "reproduces_t509": True,
           "chosen": chosen, "patch": {nm: patches[nm] for nm in chosen}}
    os.makedirs(B_STORE, exist_ok=True)
    with io.open(b_path(sym), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)
    log("[T-533] %s: судили %d, прошли %d (воспроизведено), не прошли %d; взято %d случайных: %s" % (sym, len(names), len(passers), len(names) - len(passers), len(chosen), ", ".join(chosen)))
    return out


def run_one_b(sym: str, era: str, name: str, log=print) -> str:
    """One non-passer on one era, a clean account (t485_reserve.run_history with its patch, saved beside the passers in logs/t485_hist/pool). A saved run of THIS patch on THIS champion is reused."""
    import t485_reserve as R
    import t509_rank_transfer as T509
    patch = load_b(sym)["patch"].get(name)
    if not patch:
        raise SystemExit("[T-533] %s: кандидата %s нет в наборе непрошедших либо его правка пуста" % (sym, name))
    d0, d1 = T509.era_window(era)
    p = T509.run_path(sym, era, name)
    if R.resume(p, R.doc_identity(sym, patch), log=log):
        return p
    return R.run_history(sym, d0, d1, log=log, config_patch=patch, arm=name, sub=T509.SUB)


def todo_b(syms: list, eras: list, log=print, resume=None) -> list:
    """The runs still to do: [(sym, era, name)] over the pairs in the given order, era by era inside a pair; a saved run of the current patch and champion counts as done."""
    import t485_reserve as R
    import t509_rank_transfer as T509
    resume = resume or R.resume
    out = []
    for sym in syms:
        c = load_b(sym)
        cat, rid = R.champion_ref(sym)
        for e in eras:
            for nm in c["chosen"]:
                if not resume(T509.run_path(sym, e, nm), {"catalog": cat, "run_id": rid, "config_patch": c["patch"].get(nm) or {}}, log=log):
                    out.append((sym, e, nm))
    return out


def run_b(syms: list, eras: list, workers: int, log=print, starter=None, poll=15.0, sleep=time.sleep, avail=None, expected=None, todo=None, yielding=None, stale_hours=3.0, clock=time.time) -> int:
    """All stage B runs, `workers` at a time, a new one only when the machine has the memory and the T-508 orchestrator is not holding it (T509.yielding); a failed run is logged and left (resumable).
    Same discipline as t509_rank_transfer.run_pair; a launcher that sees no memory for three hours exits (resumable)."""
    import t509_rank_transfer as T509
    expected = expected or T509.expected_peak_mb
    yielding = yielding or T509.yielding
    todo = list(todo if todo is not None else todo_b(syms, eras, log=log))
    os.makedirs(B_STORE, exist_ok=True)
    start = starter or (lambda s, e, nm: subprocess.Popen([sys.executable, "-u", "-X", "utf8", os.path.abspath(__file__), "--one", s, e, nm], cwd=ROOT,
                                                          stdout=open(os.path.join(B_STORE, "run_%s_%s_%s.log" % (s, e, nm)), "a", encoding="utf-8"), stderr=subprocess.STDOUT))
    log("[T-533] прогонов осталось %d" % len(todo))
    live, failed = [], []
    t_idle = clock()
    while todo or live:
        for p, s, e, nm in list(live):
            rc = p.poll()
            if rc is not None:
                live.remove((p, s, e, nm))
                if rc != 0:
                    failed.append((s, e, nm, rc))
                    log("[T-533] %s %s %s: код %d" % (s, e, nm, rc))
        while todo and len(live) < workers and not yielding() and T509.mem_ok(expected(todo[0][0], todo[0][1]), avail() if avail else None):
            s, e, nm = todo.pop(0)
            live.append((start(s, e, nm), s, e, nm))
            t_idle = clock()
        if todo and not live and clock() - t_idle > stale_hours * 3600.0:
            log("[T-533] %.0f ч нет памяти под прогон, осталось %d - выхожу (резюмируемо)" % (stale_hours, len(todo)))
            return 5
        if todo or live:
            sleep(poll)
    log("[T-533] готово, не прошло %d" % len(failed))
    return 3 if failed else 0


def phi(a: int, b: int, c: int, d: int):
    """The phi coefficient of a 2x2 table [[a, b], [c, d]] (rows: passed / failed the gate on ours; columns: passed / failed the structure on the era); None when a margin is empty."""
    den = math.sqrt(float((a + b) * (c + d) * (a + c) * (b + d)))
    return None if den == 0.0 else (a * d - b * c) / den


def _cache_b(sym: str) -> dict:
    try:
        with io.open(os.path.join(B_STORE, "cells_%s.json" % sym), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save_cache_b(sym: str, cells: dict) -> None:
    os.makedirs(B_STORE, exist_ok=True)
    tmp = os.path.join(B_STORE, "cells_%s.json.tmp" % sym)
    with io.open(tmp, "w", encoding="utf-8") as f:
        json.dump(cells, f)
    os.replace(tmp, os.path.join(B_STORE, "cells_%s.json" % sym))


def cell_b(sym: str, era: str, nm: str, ro: dict, rw: dict, loader=load_run, metric=None) -> dict | None:
    """One candidate on one era: {both, dead, all, yearly, income, floor, trades} or None when its run is missing. The structure comes from the run's cycles (champion_judge), the money metric from
    the T-509 cache (read only, the stamp of the file must match) or is computed (t509._metric) and kept in the stage B cache."""
    import t508_floor_levers as T
    import t509_rank_transfer as T509
    p = T509.run_path(sym, era, nm)
    if not os.path.exists(p):
        return None
    d0, d1 = T.COMMON_ERA[era]
    a, b = T._ep(d0), T._ep(d1)
    st = T509._stamp(p)
    key = "%s|%s|%d|%d|B" % (nm, era, a, b)
    hit = rw.get(key)
    if hit is not None and hit.get("stamp") == st:
        return hit["v"]
    doc = loader(p)
    if doc is None:
        return None
    both, dead = structural(doc["cycles_raw"], d1)
    h0 = ro.get("%s|%s|%d|%d" % (nm, era, a, b))
    m = h0["m"] if (h0 is not None and h0.get("stamp") == st and h0.get("m")) else (metric or T509._metric)(doc, a, b)
    v = {"both": both, "dead": dead, "all": bool(both and dead), "yearly": m["yearly"], "income": m["income"], "floor": m["floor"], "trades": m["trades"]}
    rw[key] = {"stamp": st, "v": v}
    return v


def pair_b(sym: str, loader=load_run, metric=None, save=True) -> dict:
    """{era: {pass_n, non_n, a, b, c, d, phi, med_pass, med_non, rate_pass, rate_non}} for one gated pair: rows are the candidates that passed / failed the gate on OUR tape, columns whether they
    pass the two structural criteria on the era. Candidates without a run on the era are not counted (the n's say how many were)."""
    import t509_rank_transfer as T509
    c, cb = T509.load_cands(sym), load_b(sym)
    passers = [nm for nm in c["chosen"] if nm not in ("champion", "noop")]
    ro, rw = T509.cache_load(sym), _cache_b(sym)
    out = {}
    for era in ERAS:
        rows = {"pass": [cell_b(sym, era, nm, ro, rw, loader, metric) for nm in passers], "non": [cell_b(sym, era, nm, ro, rw, loader, metric) for nm in cb["chosen"]]}
        rows = {k: [r for r in v if r is not None] for k, v in rows.items()}
        a = sum(1 for r in rows["pass"] if r["all"])
        b = len(rows["pass"]) - a
        cc = sum(1 for r in rows["non"] if r["all"])
        d = len(rows["non"]) - cc
        med = lambda xs: statistics.median(xs) if xs else None                                  # noqa: E731
        out[era] = {"pass_n": len(rows["pass"]), "non_n": len(rows["non"]), "a": a, "b": b, "c": cc, "d": d, "phi": phi(a, b, cc, d),
                    "med_pass": med([r["yearly"] for r in rows["pass"] if r["yearly"] is not None]), "med_non": med([r["yearly"] for r in rows["non"] if r["yearly"] is not None]),
                    "rate_pass": a / float(len(rows["pass"])) if rows["pass"] else None, "rate_non": cc / float(len(rows["non"])) if rows["non"] else None}
    if save:
        _save_cache_b(sym, rw)
    return out


def judge_b(res: dict, pairs: tuple = GATED) -> list:
    """predict_1002j (w1, w2 and the kill) restated for the 5 gated pairs: [(text, verdict, numbers)]. res = {sym: pair_b()}. A degenerate phi (a margin is empty: e.g. nobody passes on mid) counts as 0.0, no association."""
    ps = [s for s in pairs if s in res and res[s]["mid"]["pass_n"] and res[s]["mid"]["non_n"]]
    ph = {s: (res[s]["mid"]["phi"] if res[s]["mid"]["phi"] is not None else 0.0) for s in ps}
    low = sum(1 for s in ps if ph[s] <= PHI_LOW)
    high = sum(1 for s in ps if ph[s] >= PHI_HIGH)
    same = sum(1 for s in ps if res[s]["mid"]["med_pass"] is not None and res[s]["mid"]["med_non"] is not None and abs(res[s]["mid"]["med_pass"] - res[s]["mid"]["med_non"]) <= MID_BAND)
    beat = sum(1 for s in ps if res[s]["mid"]["med_pass"] is not None and res[s]["mid"]["med_non"] is not None and res[s]["mid"]["med_pass"] - res[s]["mid"]["med_non"] > MID_BAND)
    n = len(ps)
    out = [("w1 phi между 'прошёл на ours' и 'прошёл структуру на mid' не выше %.1f у не менее %d пар из 5 (было 6 из 9)" % (PHI_LOW, NEED), "СБЫЛОСЬ" if n == len(pairs) and low >= NEED else ("ПРОМАХ" if n == len(pairs) else "НЕ СЧИТАЛОСЬ"),
            "у %d из %d (phi: %s)" % (low, n, ", ".join("%s %.2f" % (s, ph[s]) for s in ps))),
           ("w2 медианное годовое отношение на mid у прошедших и непрошедших различается не более чем на %.2f у не менее %d пар из 5" % (MID_BAND, NEED), "СБЫЛОСЬ" if n == len(pairs) and same >= NEED else ("ПРОМАХ" if n == len(pairs) else "НЕ СЧИТАЛОСЬ"),
            "у %d из %d" % (same, n)),
           ("УБИВАЕТ: phi не ниже %.1f у не менее %d пар из 5 либо прошедшие на ours бьют непрошедших на mid (медиана выше более чем на %.2f) у не менее %d пар из 5 - ворота настоящий структурный признак" % (PHI_HIGH, NEED, MID_BAND, NEED),
            "СРАБОТАЛО" if (high >= NEED or beat >= NEED) else ("не сработало" if n == len(pairs) else "НЕ СЧИТАЛОСЬ"), "phi высокий у %d, прошедшие бьют у %d из %d" % (high, beat, n))]
    return out


def report_b(loader=load_run, metric=None, pairs: tuple = GATED) -> str:
    L = ["T-533 ЭТАП B: ПРЕДСКАЗЫВАЕТ ЛИ ПРОХОЖДЕНИЕ ВОРОТ НА НАШЕЙ ЛЕНТЕ ПРОХОЖДЕНИЕ СТРУКТУРЫ НА ДЛИННЫХ ЭПОХАХ (scripts/t533_gate_transfer.py --report-b, %s)" % time.strftime("%Y-%m-%d %H:%M"),
         "ПРОИСХОЖДЕНИЕ: строки - кандидаты пула T-509, прошедшие ворота паспорта на нашей ленте (logs/t509/candidates_<нога>.json) и 10 случайных не прошедших (тот же розыгрыш и то же судейство, "
         "воспроизведено и проверено прибором, logs/t533/nonpassers_<нога>.json); столбцы - проходит ли прогон эпохи ОБА структурных критерия champion_judge профиля lab-4y (no_dead_side, both_legs); "
         "прогоны logs/t485_hist/pool, чистый старт, early 2010-05-20..2014-12-01 и mid 2015-01-20..2022-05-01 (Dukascopy). phi - коэффициент четырёхпольной таблицы; медианы - годовое отношение "
         "дохода к полу кандидата на эпохе.", ""]
    res = {}
    L.append("  %-8s %-6s | %-9s %-9s | %-14s %-14s | %-6s | %-22s | %-s" % ("нога", "эпоха", "прошли n", "непрошли n", "прошли: ок/нет", "непрошли: ок/нет", "phi", "медиана год: прош / непрош", "доли ок: прош / непрош"))
    for sym in pairs:
        try:
            r = pair_b(sym, loader, metric)
        except (OSError, ValueError, KeyError) as e:
            L.append("  %-8s нет набора непрошедших или прогонов (%s)" % (sym, e))
            continue
        res[sym] = r
        for era in ERAS:
            x = r[era]
            f = lambda v, spec="%.2f": "-" if v is None else spec % v                           # noqa: E731
            L.append("  %-8s %-6s | %-9d %-9d | %-14s %-14s | %-6s | %-22s | %s / %s" % (sym, era, x["pass_n"], x["non_n"], "%d / %d" % (x["a"], x["b"]), "%d / %d" % (x["c"], x["d"]), f(x["phi"]),
                                                                                       "%s / %s" % (f(x["med_pass"]), f(x["med_non"])), f(x["rate_pass"]), f(x["rate_non"])))
    L.append("")
    L.append("ПРЕДСКАЗАНИЯ ЭТАПА B (predict_1002j w1, w2 и убивающее, пороги пересчитаны с 9 пар на 5 и перезаписаны в docs/tasks.yaml до прогонов) ПРОТИВ ЧИСЕЛ:")
    for what, verdict, num in judge_b(res, pairs):
        L.append("   (%s) - %s: %s" % (what, verdict, num))
    L.append("ЧИТАТЬ ТАК: phi около нуля и сходные медианы значат, что прохождение ворот на нашей ленте НИЧЕГО не говорит о длинных эпохах (ворота - внутривыборочный фильтр, упрёк dn-01 D2 верен); phi 0.4 и выше и "
             "лучшие медианы у прошедших значат, что ворота - настоящий структурный признак. ГРАНИЦА КОРПУСА: пять пар с воротами (у остальных четырёх ворота пускают 0-1 конфиг, сравнивать не с чем), 10 непрошедших "
             "на пару - хватает на грубое да/нет, не на точное phi; ячейки пары зависимы; 'прошёл' на эпохе - только две сопоставимые структурные проверки паспорта.")
    return "\n".join(L) + "\n"


def mini(sym: str = "USDJPY", n: int = 2, log=print) -> int:
    """The judged mini-run: the draw is reproduced and 2 non-passers are chosen, each is run on early and mid through the same launcher, and the changed path must have FIRED: four documents with cycles,
    each carrying its own patch, and a yearly ratio that is not the champion's own run on the era."""
    import t485_reserve as R
    import t508_floor_levers as T
    import t509_rank_transfer as T509
    c = pick_nonpassers(sym, n=n, log=log)
    rc = run_b([sym], list(ERAS), workers=2, log=log)
    log("[T-533] запуск закончен с кодом %d" % rc)
    ok, rows = rc == 0, []
    picks = T._era_pick(T.era_docs(sym, False))
    for e in ERAS:
        d0, d1 = T.COMMON_ERA[e]
        a, b = T._ep(d0), T._ep(d1)
        ch = T509._metric(T._common_view(picks[e], e), a, b) if e in picks else None
        for nm in c["chosen"]:
            doc = load_run(T509.run_path(sym, e, nm))
            if doc is None:
                ok = False
                rows.append("%s %s: документа нет" % (nm, e))
                continue
            m = T509._metric(doc, a, b)
            same_patch = (doc.get("config_patch") or {}) == c["patch"][nm]
            differs = ch is None or abs((m["yearly"] or 0.0) - (ch["yearly"] or 0.0)) > 1e-9
            b_, nd = structural(doc["cycles_raw"], d1)
            ok = ok and same_patch and differs
            rows.append("%s %s: правка %d полей, в документе та же %s, годовое %.3f (чемпион %s), доход %.0f, пол %.0f, циклов %d, структура: обе стороны %s, без мёртвой %s" % (
                nm, e, len(c["patch"][nm]), "да" if same_patch else "НЕТ", m["yearly"] or 0.0, "-" if ch is None else "%.3f" % ch["yearly"], m["income"], m["floor"], len(doc["cycles_raw"]), b_, nd))
    for r in rows:
        log("  " + r)
    log("мини-прогон T-533 этап B: %s" % ("ПУТЬ СРАБОТАЛ (розыгрыш воспроизведён, 4 документа с собственными правками, годовое отличается от чемпиона)" if ok else "ПУТЬ НЕ СРАБОТАЛ"))
    return 0 if ok else 2


def self_test() -> int:
    def cyc(direction, year, hours=5.0, closed=True, close_time="2012-06-01T00:00:00"):
        return {"direction": direction, "open_time": "%d-03-01T00:00:00" % year, "lifetime_hours": hours, "closed": closed, "close_time": close_time if closed else None}
    good = [cyc(1, 2011), cyc(-1, 2011), cyc(1, 2012), cyc(-1, 2012)]
    assert structural(good, "2012-12-31") == (True, True)
    assert structural(good + [cyc(1, 2012, hours=181 * 24.0)], "2012-12-31") == (True, False)                     # a basket older than 180 days is a dead side
    assert structural([cyc(1, 2011), cyc(-1, 2011), cyc(1, 2012)], "2012-12-31") == (False, True)                 # 2012 has no sell cycle: a side is dead that year
    assert structural(good + [cyc(-1, 2012, closed=False)], "2013-03-01") == (True, False)                        # open at the cut for 366 days
    assert structural(good + [cyc(-1, 2012, closed=False)], "2012-04-01") == (True, True)                         # open for 31 days only
    # the prediction judge: 4 of 5 pairs at or under the thresholds holds; rates above 70% on both eras at 4 pairs kills
    def r(early, mid):
        return {"early": {"n": 10, "all": early, "dead": early, "both": early}, "mid": {"n": 10, "all": mid, "dead": mid, "both": mid}}
    low = {s: r(5, 3) for s in GATED}
    assert [v for _, v, _ in judge_w0(low)] == ["СБЫЛОСЬ", "СБЫЛОСЬ", "не сработало"], judge_w0(low)
    high = {s: r(9, 8) for s in GATED}
    assert [v for _, v, _ in judge_w0(high)] == ["ПРОМАХ", "ПРОМАХ", "СРАБОТАЛО"], judge_w0(high)
    mixed = dict(low, USDJPY=r(9, 9), NZDCHF=r(9, 9))
    assert [v for _, v, _ in judge_w0(mixed)] == ["ПРОМАХ", "ПРОМАХ", "не сработало"], judge_w0(mixed)         # 3 of 5 under the thresholds is a miss
    # an empty era is not a pass: no runs -> no rate -> the pair is not counted
    assert judge_w0({s: {"early": {"n": 0, "all": 0, "dead": 0, "both": 0}, "mid": {"n": 0, "all": 0, "dead": 0, "both": 0}} for s in GATED})[0][1] == "ПРОМАХ"
    # STAGE B. phi of a 2x2: perfect association 1, perfect anti-association -1, independence 0, an empty margin is None
    assert abs(phi(10, 0, 0, 10) - 1.0) < 1e-12 and abs(phi(0, 10, 10, 0) + 1.0) < 1e-12 and abs(phi(5, 5, 5, 5)) < 1e-12 and phi(0, 10, 0, 10) is None and phi(10, 0, 10, 0) is None
    assert abs(phi(20, 5, 2, 8) - ((20 * 8 - 5 * 2) / math.sqrt(25.0 * 10 * 22 * 13))) < 1e-12
    # the draw: non-passers only, patches that differ from the champion only, n of them by a seeded shuffle, the same every time, sorted, different for another pair or seed
    names = ["c%02d" % i for i in range(40)]
    gate = {nm: (i % 3 == 0) for i, nm in enumerate(names)}
    patches = {nm: ({"k": i} if i != 7 else {}) for i, nm in enumerate(names)}
    c1 = choose_nonpassers(names, gate, patches, 10, 533, "USDJPY")
    assert len(c1) == 10 and c1 == sorted(c1) and all(not gate[x] and patches[x] for x in c1) and "c07" not in c1
    assert c1 == choose_nonpassers(names, gate, patches, 10, 533, "USDJPY") and c1 != choose_nonpassers(names, gate, patches, 10, 533, "NZDCHF") and c1 != choose_nonpassers(names, gate, patches, 10, 7, "USDJPY")
    assert choose_nonpassers(names, gate, patches, 100, 533, "USDJPY") == sorted(nm for nm in names if not gate[nm] and patches[nm])         # fewer non-passers than asked: all of them
    # judge_b on hand-made tables: no association and equal medians holds; strong association and better passers kills; a missing pair is 'не считалось'
    def side(pn, nn, a, b, c, d, mp, mn):
        return {"pass_n": pn, "non_n": nn, "a": a, "b": b, "c": c, "d": d, "phi": phi(a, b, c, d), "med_pass": mp, "med_non": mn, "rate_pass": a / float(pn) if pn else None, "rate_non": c / float(nn) if nn else None}
    flat = {s: {"early": side(27, 10, 9, 18, 3, 7, 0.1, 0.1), "mid": side(27, 10, 4, 23, 1, 9, 0.12, 0.1)} for s in GATED}
    got = [v for _, v, _ in judge_b(flat)]
    assert got == ["СБЫЛОСЬ", "СБЫЛОСЬ", "не сработало"], got
    strong = {s: {"early": side(27, 10, 20, 7, 1, 9, 0.3, 0.1), "mid": side(27, 10, 20, 7, 1, 9, 0.4, 0.1)} for s in GATED}
    got = [v for _, v, _ in judge_b(strong)]
    assert got == ["ПРОМАХ", "ПРОМАХ", "СРАБОТАЛО"], got
    degenerate = {s: {"early": side(29, 10, 0, 29, 0, 10, 0.0, 0.0), "mid": side(29, 10, 0, 29, 0, 10, 0.0, 0.0)} for s in GATED}
    assert [v for _, v, _ in judge_b(degenerate)][0] == "СБЫЛОСЬ", judge_b(degenerate)                                # nobody passes: phi undefined, counted as no association
    mix = lambda n_flat: {s: (flat[s] if i < n_flat else strong[s]) for i, s in enumerate(GATED)}              # noqa: E731
    assert judge_b(mix(4))[0][1] == "СБЫЛОСЬ" and judge_b(mix(3))[0][1] == "ПРОМАХ"                               # 4 of 5 low-phi pairs holds w1, 3 does not
    assert judge_b(mix(2))[2][1] == "не сработало" and judge_b(mix(1))[2][1] == "СРАБОТАЛО"                       # 3 strong pairs do not kill, 4 do
    part = {s: flat[s] for s in GATED[:3]}
    assert [v for _, v, _ in judge_b(part)] == ["НЕ СЧИТАЛОСЬ", "НЕ СЧИТАЛОСЬ", "НЕ СЧИТАЛОСЬ"], judge_b(part)
    # the run launcher: memory-gated, `workers` at a time, a failure is logged and counted, the yielding flag holds the start, a launcher without memory for hours exits resumable
    import itertools

    class Proc:
        def __init__(self, rc, ticks):
            self.rc, self.t = rc, ticks

        def poll(self):
            self.t -= 1
            return self.rc if self.t <= 0 else None
    started, logs = [], []
    codes = {"c02": 1}

    def starter(s, e, nm):
        started.append((s, e, nm))
        return Proc(codes.get(nm, 0), 2)
    todo = [("S", "early", "c01"), ("S", "early", "c02"), ("S", "mid", "c03")]
    rc = run_b(["S"], ["early", "mid"], workers=2, log=logs.append, starter=starter, poll=0.0, sleep=lambda s: None, avail=lambda: 1e9, expected=lambda s, e: 100.0, todo=todo, yielding=lambda: False)
    assert rc == 3 and started == todo and any("c02" in x and "код 1" in x for x in logs), (rc, started, logs)
    state = {"n": 0}                       # the yield flag is asked once per pass; nothing may start while it is up (the first three passes)

    def yl():
        state["n"] += 1
        return state["n"] <= 3
    started.clear()
    seen = []
    rc = run_b(["S"], ["early"], workers=1, log=logs.append, starter=lambda s, e, nm: (seen.append(state["n"]), starter(s, e, nm))[1], poll=0.0, sleep=lambda s: None, avail=lambda: 1e9,
               expected=lambda s, e: 100.0, todo=[("S", "early", "c01")], yielding=yl)
    assert rc == 0 and started == [("S", "early", "c01")] and seen and seen[0] >= 4, (rc, started, seen)
    tick = itertools.count(0, 4000)
    rc = run_b(["S"], ["early"], workers=1, log=logs.append, starter=starter, poll=0.0, sleep=lambda s: None, avail=lambda: 0.0, expected=lambda s, e: 100.0, todo=[("S", "early", "c09")], yielding=lambda: False,
               stale_hours=1.0, clock=lambda: next(tick))
    assert rc == 5, rc
    # cell_b: structure from the cycles, the money metric from the read-only T-509 cache when the stamp matches, else computed and kept; a missing run is None
    import tempfile
    import t509_rank_transfer as T509
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "run.json.gz")
        doc = {"cycles_raw": [cyc(1, 2011), cyc(-1, 2011), cyc(1, 2012), cyc(-1, 2012)]}
        with gzip.open(path, "wt", encoding="utf-8") as f:
            json.dump(doc, f)
        orig = T509.run_path
        T509.run_path = lambda sym, era, nm: path if nm == "x" else os.path.join(td, "none.json.gz")
        try:
            calls = []

            def metric(d, a, b):
                calls.append(1)
                return {"yearly": 0.5, "income": 10.0, "floor": 20.0, "trades": 4}
            ro, rw = {}, {}
            v = cell_b("S", "early", "x", ro, rw, load_run, metric)
            assert v["both"] and v["dead"] is not None and v["yearly"] == 0.5 and len(calls) == 1 and len(rw) == 1, (v, calls)
            assert cell_b("S", "early", "x", ro, rw, load_run, metric) == v and len(calls) == 1, "a cached cell must not be recomputed"
            assert cell_b("S", "early", "none", ro, rw, load_run, metric) is None
            import t508_floor_levers as T
            a_, b_ = T._ep(T.COMMON_ERA["mid"][0]), T._ep(T.COMMON_ERA["mid"][1])
            ro2 = {"x|mid|%d|%d" % (a_, b_): {"stamp": T509._stamp(path), "m": {"yearly": 0.9, "income": 1.0, "floor": 1.0, "trades": 1}}}
            v2 = cell_b("S", "mid", "x", ro2, {}, load_run, metric)
            assert v2["yearly"] == 0.9 and len(calls) == 1, "the read-only T-509 cell must be used when the stamp matches"
            ro3 = {"x|mid|%d|%d" % (a_, b_): {"stamp": [0, 0], "m": {"yearly": 0.9, "income": 1.0, "floor": 1.0, "trades": 1}}}
            v3 = cell_b("S", "mid", "x", ro3, {}, load_run, metric)
            assert v3["yearly"] == 0.5 and len(calls) == 2, "a T-509 cell with another file stamp is stale and must be recomputed"
        finally:
            T509.run_path = orig
    print("t533_gate_transfer self-test: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--report-b", action="store_true")
    ap.add_argument("--write", default=None)
    ap.add_argument("--select", metavar="SYMS")
    ap.add_argument("--n", type=int, default=B_N)
    ap.add_argument("--run-b", metavar="SYMS")
    ap.add_argument("--eras", default="early,mid")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--one", nargs=3, metavar=("SYM", "ERA", "NAME"))
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--sym", default="USDJPY")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.select:
        for s in [x for x in a.select.split(",") if x]:
            pick_nonpassers(s, n=a.n)
        return 0
    if a.one:
        run_one_b(*a.one)
        return 0
    if a.mini:
        return mini(a.sym, n=2)
    if a.run_b:
        return run_b([x for x in a.run_b.split(",") if x], [e for e in a.eras.split(",") if e], a.workers)
    if a.report or a.report_b:
        text = report_b() if a.report_b else report()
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
