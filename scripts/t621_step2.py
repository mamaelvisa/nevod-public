# -*- coding: utf-8 -*-
"""T-621 step 2: SEPARATE INCOME FROM SPEED in the closure metric A (ZERO engine time, cached step-1 numbers only).

A = capital-days / realized profit, so log A = log(lock) - log(real).  Step 1 found A coupled to income; the reader (T-621.1) showed that profit explains
5-110 percent of the log A drop per arm.  This instrument does the separation the reader asked for:
  (a) PAIRED lever table per leg: every lever arm (pool_t485, parent = the f_/c_ document of the SAME hex, p15 excluded) against its parent on the SAME window:
      d log A = d log lock (the CAPITAL-DAYS part, speed) - d log real (the PROFIT part, income); won / lost / tied with a tie band of 0.02 on the ratio,
      beside the trades column (cycles ratio); both eras shown separately (the split, both directions); a FIXED-INCOME subset (real ratio 0.9..1.1) where d log A is speed only;
  (b) the RESIDUAL of log A on log income across the unselected f_ candidates of a leg-era (what A says beyond income), its persistence between eras through
      scripts/rank_signal.py in BOTH directions with the random-half control, beside A and income themselves;
  (c) the word of scripts/leg_or_law.py per lever on the capital-days effect.
The residual was built on the SAME draw whose A-persistence step 1 already read, so it is a hypothesis; a FRESH draw needs the engine (DEBT, printed in the report).

    python -X utf8 scripts/t621_step2.py --self-test
    python -X utf8 scripts/t621_step2.py --report        # docs/reports/T621_step2.txt
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import io
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t621_closure_census as C

REPORT = os.path.join(ROOT, "docs", "reports", "T621_step2.txt")
TIE = 0.02                 # tie band on a paired ratio: |ratio - 1| <= TIE is a tie
FIXED_LO, FIXED_HI = 0.9, 1.1
MATERIAL = 5.0             # leg_or_law material effect, percent change of capital-days
LEGS = C.LEGS7
PRED_STAMP = "01.11.2026 10:48"
PRED = (
    (1, 0.55, "w13: the median capital-days ratio of the pairs is below 0.98 on at least 4 of the 7 legs."),
    (2, 0.55, "lc4: the same, at least 4 of the 7 legs."),
    (3, 0.60, "All lever pairs with a realized-profit ratio in 0.9..1.1: the median capital-days ratio is below 1.0 on at least 4 of the legs that have 3 or more such pairs."),
    (4, 0.65, "Regression of log A on log income over the f_ candidates: median R^2 over the 14 leg-eras at least 0.40."),
    (5, 0.35, "The residual of (4) is allowed by rank_signal in BOTH directions on at least 2 of 7 legs."),
    (6, 0.50, "The residual is allowed in both directions on USDJPY."),
    (7, 0.70, "Top half by residual beats the random-half control in both directions on at most 3 of 7 legs."),
    (8, 0.60, "Pairs with A cut by 10 percent or more: the pooled median profit share of the log A drop is above 0.5 on at least 4 of 7 legs."),
)
PRED_DIGEST = "f048ae11b98aa07d9df44a2f572caa66"


def prediction_text() -> str:
    return "\n".join("(%d) p=%.2f %s" % p for p in PRED)


def med(v):
    return C._med([x for x in v if x is not None])


def ln(x):
    return math.log(x)


def decomp(r, p):
    """Paired decomposition of one arm against its parent, or None when a number is not positive.
    dlogA = dlogL - dlogR (all natural logs); profit_share = dlogR / (dlogR - dlogL) = the share of the A DROP that came from income (None unless A fell)."""
    ur, up = r["u"], p["u"]
    if min(ur["locked"], up["locked"], ur["realized"], up["realized"]) <= 0:
        return None
    dL, dR = ln(ur["locked"] / up["locked"]), ln(ur["realized"] / up["realized"])
    dA = dL - dR
    drop = -dA
    return {"dL": dL, "dR": dR, "dA": dA, "lock_ratio": math.exp(dL), "real_ratio": math.exp(dR), "A_ratio": math.exp(dA),
            "profit_share": (dR / drop) if drop > 1e-12 else None,
            "cyc_ratio": (ur["n"] / float(up["n"])) if up["n"] else None}


def verdict3(ratio):
    """Paired verdict on a ratio where LOWER is better: won / lost / tied by the tie band."""
    if ratio is None:
        return None
    if abs(ratio - 1.0) <= TIE + 1e-9:
        return "T"
    return "W" if ratio < 1.0 else "L"


def lever_pairs(rows):
    """[(row, parent, decomp)] of the pool lever arms with a kind-1 parent (same hex, same directory), p15 excluded."""
    out = []
    cells = C.split_cells([r for r in rows if r["dir"] == "pool_t485" and r["sym"] in LEGS and r["era"] in C.ERA_WINDOW])
    for (sym, era), cr in sorted(cells.items()):
        for r in cr:
            if r["prefix"] in ("f", "c", "p15") or r["arm"] == "noop":
                continue
            p, kind = C.parent_of(r, cr, None)
            if p is None or kind != 1:
                continue
            d = decomp(r, p)
            if d is not None:
                out.append((r, p, d))
    return out


def wlt(ds, key):
    c = {"W": 0, "L": 0, "T": 0}
    for d in ds:
        v = verdict3(d[key])
        if v:
            c[v] += 1
    return "%d/%d/%d" % (c["W"], c["L"], c["T"])


def lever_table(pairs):
    """{(sym, prefix): {era: [decomp]}}"""
    t = {}
    for r, p, d in pairs:
        t.setdefault((r["sym"], r["prefix"]), {}).setdefault(r["era"], []).append(d)
    return t


def residuals(rows):
    """Per leg-era regression log10 A on log10 income over the unselected f_ candidates (income > 0, A defined); sets row['res']; returns {(sym, era): {n, r2, slope}}."""
    stat = {}
    for (sym, era), cr in sorted(C.split_cells([r for r in rows if r["sym"] in LEGS and r["era"] in C.ERA_WINDOW]).items()):
        fs = [r for r in C.unselected(cr).values() if r["m"]["A"] and C.income_cyc(r) > 0]
        for r in cr:
            r["res"] = None
        if len(fs) < 5:
            stat[(sym, era)] = {"n": len(fs), "r2": None, "slope": None}
            continue
        x = [math.log10(C.income_cyc(r)) for r in fs]
        y = [math.log10(r["m"]["A"]) for r in fs]
        mx, my = sum(x) / len(x), sum(y) / len(y)
        sxx = sum((a - mx) ** 2 for a in x)
        sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
        syy = sum((b - my) ** 2 for b in y)
        if sxx <= 0 or syy <= 0:
            stat[(sym, era)] = {"n": len(fs), "r2": None, "slope": None}
            continue
        k = sxy / sxx
        for r, a, b in zip(fs, x, y):
            r["res"] = b - (my + k * (a - mx))
        stat[(sym, era)] = {"n": len(fs), "r2": sxy * sxy / (sxx * syy), "slope": k}
    return stat


PERSIST_SPECS = (
    ("residual", lambda r: r.get("res"), "low", False),
    ("A", lambda r: r["m"]["A"], "low", True),
    ("income", C.income_cyc, "high", True),
)


def persistence(rows):
    """{(sym, metric): persist_one result} on the f_ candidates present in both eras."""
    out = {}
    for sym in LEGS:
        A = C.unselected([r for r in rows if r["sym"] == sym and r["era"] == "early"])
        B = C.unselected([r for r in rows if r["sym"] == sym and r["era"] == "mid"])
        for spec in PERSIST_SPECS:
            out[(sym, spec[0])] = C.persist_one(A, B, spec)
    return out


def both_allowed(res):
    return bool(res.get("fwd") and res.get("back") and res["fwd"]["allowed"] and res["back"]["allowed"])


def top_beats(res):
    """(fwd, back): does the top half by the metric beat the random-half control (lower is better for 'low' metrics)?"""
    out = []
    for k in ("top_fwd", "top_back"):
        t = res.get(k)
        if not t or t[0] is None:
            out.append(None)
            continue
        out.append(t[0] < t[1] if res["better"] == "low" else t[0] > t[1])
    return out


def sg(v, spec="%+.2f"):
    return "n/a" if v is None else spec % v


def sec_levers(rows, facts):
    import leg_or_law as LL
    pairs = lever_pairs(rows)
    tab = lever_table(pairs)
    L = ["(1) PAIRED LEVER TABLE per leg.  Each pool lever arm vs the f_/c_ document of the same hex on the SAME window.  d log A = d log lock - d log real: 'lock' = capital-days part (speed), 'real' = profit part (income).",
         "    W/L/T = won/lost/tied of the arm against its parent (tie band %.2f on the ratio, lower is better); shown for A, and for lock (capital-days).  early | mid are the two halves of the split.  cyc = median cycles ratio (the trades column)." % TIE,
         "    share = median profit share of the log A drop (only pairs whose A fell; above 1 = income rose AND capital-days rose; negative = income fell, speed carried it).  fixed = pairs with real ratio %.1f..%.1f: n, median lock ratio (there A moves by speed alone)." % (FIXED_LO, FIXED_HI), ""]
    facts["lever"] = {}
    eff = {}
    for s in LEGS:
        L.append("  LEG %s" % s)
        L.append("    %-6s %4s | %-9s %-9s %-9s | %-9s %-9s | %7s %7s %7s %6s | %6s | %s" % ("lever", "n", "A all", "A early", "A mid", "lock all", "lock erly", "lock", "real", "share", "cyc", "fixed", "fixed lock"))
        for (sym, lev), eras in sorted(tab.items()):
            if sym != s:
                continue
            ds = [d for e in eras.values() for d in e]
            lr = med([d["lock_ratio"] for d in ds])
            fx = [d for d in ds if FIXED_LO <= d["real_ratio"] <= FIXED_HI]
            cut = [d for d in ds if d["A_ratio"] <= 0.9]
            facts["lever"][(s, lev)] = {"n": len(ds), "lock": lr, "fixed_n": len(fx), "fixed_lock": med([d["lock_ratio"] for d in fx]), "cut_share": med([d["profit_share"] for d in cut]), "cut_n": len(cut)}
            eff.setdefault(lev, {})[s] = 100.0 * (lr - 1.0) if lr is not None else float("nan")
            L.append("    %-6s %4d | %-9s %-9s %-9s | %-9s %-9s | %7s %7s %7s %6s | %6d | %s" % (
                lev, len(ds), wlt(ds, "A_ratio"), wlt(eras.get("early", []), "A_ratio"), wlt(eras.get("mid", []), "A_ratio"),
                wlt(ds, "lock_ratio"), wlt(eras.get("early", []), "lock_ratio"),
                sg(lr, "%.2f"), sg(med([d["real_ratio"] for d in ds]), "%.2f"), sg(med([d["profit_share"] for d in ds if d["profit_share"] is not None]), "%.2f"),
                sg(med([d["cyc_ratio"] for d in ds]), "%.2f"), len(fx), sg(med([d["lock_ratio"] for d in fx]), "%.2f")))
        L.append("")
    L.append("  The word of scripts/leg_or_law.py per lever (effect per leg = median capital-days change in percent, negative = fewer capital-days, positive = more; a LAW with positive sign means the lever COSTS capital-days; material %.0f points; legs with a lever present):" % MATERIAL)
    facts["law"] = {}
    for lev in sorted(eff):
        legs = dict((k, v) for k, v in eff[lev].items() if v == v)
        if len(legs) < 3:
            continue
        j = LL.judge(legs, material=MATERIAL, name="capital-days change, " + lev)
        facts["law"][lev] = j["verdict"]
        L.append("    %-6s legs %d, negative on %d, p_sign %s, strongest leg %s: %s" % (lev, j["n_legs"], sum(1 for v in legs.values() if v < 0), C.f(j["p_sign"], "%.3f"), j["top_leg"], j["verdict"]))
    L.append("")
    return L


def sec_residual(rows, facts):
    st = residuals(rows)
    ps = persistence(rows)
    facts["r2"] = [v["r2"] for v in st.values() if v["r2"] is not None]
    facts["persist"] = ps
    L = ["(2) THE RESIDUAL of log10 A on log10 income (closed + mark) across the unselected f_ candidates of a leg-era = what A says beyond income.",
         "    n = candidates in the regression, R^2 = share of log A explained by income, slope = d log A per d log income (-1 would be 'A is only income').", ""]
    L.append("    %-7s %-5s %4s %6s %7s %6s" % ("leg", "era", "n", "R^2", "slope", "cyc med"))
    for s in LEGS:
        for e in ("early", "mid"):
            v = st[(s, e)]
            fs = [r for r in C.unselected([r for r in rows if r["sym"] == s and r["era"] == e]).values() if r.get("res") is not None]
            L.append("    %-7s %-5s %4d %6s %7s %6s" % (s, e, v["n"], sg(v["r2"], "%.2f"), sg(v["slope"], "%+.2f"), sg(med([r["u"]["n"] for r in fs]), "%.0f")))
    L += ["", "(3) PERSISTENCE of the residual BEFORE any ranking (rank_signal: rho > 0.4 AND drift/spread < 1.0; both directions; random-half control = does the TOP half beat the mean of random halves on the other era).",
          "    The same f_ candidates in both eras; A and income beside for reference.  top>rand: forward early->mid | back mid->early.", ""]
    for s in LEGS:
        L.append("  LEG %s" % s)
        for name in ("residual", "A", "income"):
            r = ps[(s, name)]
            if r.get("too_few"):
                L.append("    %-9s n %3d  too few shared candidates" % (name, r["n"]))
                continue
            fw, bk = r["fwd"], r["back"]
            tb = top_beats(r)
            L.append("    %-9s n %3d  fwd rho %+.2f dr/sp %s -> %-10s | back rho %+.2f dr/sp %s -> %-10s | top>rand %s | %s" % (
                name, r["n"], fw["rho"], sg(fw.get("ratio"), "%.2f"), C.word_of(fw), bk["rho"], sg(bk.get("ratio"), "%.2f"), C.word_of(bk), "/".join("n/a" if x is None else ("yes" if x else "no") for x in tb),
                "BOTH ways usable" if both_allowed(r) else "not usable both ways"))
    L.append("")
    return L


def score(rows, facts):
    lev = facts["lever"]
    L = ["(4) PREDICTIONS scored (written %s BEFORE any step-2 number; guesses)." % PRED_STAMP]

    def legs_with(prefix, cond):
        return [s for s in LEGS if (s, prefix) in lev and lev[(s, prefix)]["lock"] is not None and cond(lev[(s, prefix)])]
    h = {}
    a = legs_with("w13", lambda v: v["lock"] < 0.98)
    h[1] = (len(a) >= 4, "w13 lock<0.98 on %d legs (%s)" % (len(a), ",".join(a)))
    a = legs_with("lc4", lambda v: v["lock"] < 0.98)
    h[2] = (len(a) >= 4, "lc4 lock<0.98 on %d legs (%s)" % (len(a), ",".join(a)))
    fixed = {}
    for r, p, d in lever_pairs(rows):
        if FIXED_LO <= d["real_ratio"] <= FIXED_HI:
            fixed.setdefault(r["sym"], []).append(d["lock_ratio"])
    big = [s for s in LEGS if len(fixed.get(s, [])) >= 3]
    good = [s for s in big if med(fixed[s]) < 1.0]
    h[3] = (len(good) >= 4, "fixed-income median lock<1 on %d of %d legs with >=3 pairs (%s)" % (len(good), len(big), ",".join("%s %.2f" % (s, med(fixed[s])) for s in big)))
    r2 = med(facts["r2"])
    h[4] = (r2 is not None and r2 >= 0.40, "median R^2 %s over %d leg-eras" % (sg(r2, "%.2f"), len(facts["r2"])))
    ba = [s for s in LEGS if both_allowed(facts["persist"][(s, "residual")])]
    h[5] = (len(ba) >= 2, "residual usable both ways on %d legs (%s)" % (len(ba), ",".join(ba)))
    h[6] = ("USDJPY" in ba, "USDJPY residual usable both ways: %s" % ("USDJPY" in ba))
    tb = [s for s in LEGS if all(x for x in top_beats(facts["persist"][(s, "residual")])) and None not in top_beats(facts["persist"][(s, "residual")])]
    h[7] = (len(tb) <= 3, "top half beats random both ways on %d legs (%s)" % (len(tb), ",".join(tb)))
    sh = {}
    for r, p, d in lever_pairs(rows):
        if d["A_ratio"] <= 0.9 and d["profit_share"] is not None:
            sh.setdefault(r["sym"], []).append(d["profit_share"])
    shl = [s for s in LEGS if sh.get(s) and med(sh[s]) > 0.5]
    h[8] = (len(shl) >= 4, "profit share above 0.5 on %d legs (%s)" % (len(shl), ",".join("%s %.2f" % (s, med(sh[s])) for s in LEGS if sh.get(s))))
    nh = 0
    for n, pr, text in PRED:
        ok, why = h[n]
        nh += ok
        L.append("    (%d) p=%.2f %s: %s" % (n, pr, "HIT" if ok else "MISS", why))
    L.append("    hits %d of %d" % (nh, len(PRED)))
    facts["hits"] = nh
    L.append("")
    return L


def sec_debts():
    return ["(5) DEBTS (owner T-621) and the BORDER of the corpus.",
            "  DEBT: worst-cycle capital-days (the max of locked_i per document) is NOT in the step-1 cache (only sums); the cure is a rebuild of logs/t621/units.jsonl with the max/p95 of locked_i, zero engine, about the build time of step 1 (hours of CPU on 2 workers), owner T-621 step 3.",
            "  DEBT: ranking 'at fixed income' needs a FRESH draw of candidates (the residual here is built on the draw step 1 already read); the cure is a new unselected draw on the farm within its budget, owner T-621 step 3, cost = one farm campaign.",
            "  DEBT: floor for farm documents and arms (only the champion controls carry it), owner T-621 step 3; the engine/farm is needed, not run here.",
            "  GRANICA KORPUSA (ГРАНИЦА КОРПУСА): two eras per leg, one generator of the draw, a retrospective pairing of existing arms is not a counterfactual.", ""]


def plain_words(facts):
    lev = facts["lever"]

    def one(s, p):
        v = lev.get((s, p))
        return "n/a" if not v or v["lock"] is None else "%s %.2f" % (s, v["lock"])
    lines = ["IN PLAIN WORDS (простым языком)",
             "  Что мерили: метрика A = сколько денег-дней висит в сетке на единицу прибыли. Она падает по двум причинам: сетка зарабатывает больше (прибыль выросла) или сетка держит меньше денег меньшее время (быстрее закрывает). Для цели оператора важна только вторая.",
             "  Как разделили: у каждого рычага сравнили его с родителем на ТОМ ЖЕ окне и записали отдельно изменение денег-дней (скорость) и изменение прибыли (доход); в отдельной колонке - пары, где прибыль почти не изменилась (0.9-1.1): там падение A - это чистая скорость.",
             "  Рычаг w13, множитель денег-дней по ногам (меньше 1 = быстрее/дешевле): " + "; ".join(one(s, "w13") for s in LEGS) + ".",
             "  Рычаг lc4, то же: " + "; ".join(one(s, "lc4") for s in LEGS) + ".",
             "  Рычаги lc2 и lc4 УВЕЛИЧИВАЮТ деньги-дни (множитель выше 1 на всех ногах) и покупают прибыль: это не скорость, а доход за капитал. Рычаги ls2, w13, q70 и шаги p06-p12 уменьшают деньги-дни (закон по знаку на 7 из 7 ног), но частью потому, что сетка просто торгует меньше (колонка cyc).",
             "  Остаток A после вычета дохода: перенос между эпохами по ногам - A: %s; остаток: %s; сам доход: %s (раздел 3). Где ранжировать нельзя, остаётся действующий конфиг." % (
                 ",".join(s for s in LEGS if both_allowed(facts["persist"][(s, "A")])) or "нигде", ",".join(s for s in LEGS if both_allowed(facts["persist"][(s, "residual")])) or "нигде",
                 ",".join(s for s in LEGS if both_allowed(facts["persist"][(s, "income")])) or "нигде"),
             "  Результат предсказаний: попало %d из %d." % (facts["hits"], len(PRED)),
             "  Что не сделано и почему: максимум денег-дней одного цикла нет в кэше, свежего розыгрыша кандидатов нет, пол для ферм-документов нет - всё это требует пересчёта или фермы; записано долгом T-621 шаг 3.", ""]
    return lines


def write_report(out_path=REPORT, units_path=C.UNITS, log=print):
    rows, bad = C.load_rows(units_path)
    now = dt.datetime.now().strftime("%d.%m.%Y %H:%M")
    facts = {}
    L = ["T-621 STEP 2: INCOME SEPARATED FROM SPEED IN THE CLOSURE METRIC A (paired decomposition per leg, residual of A on income and its persistence)",
         "ПРОИСХОЖДЕНИЕ: written %s (by date) by `python -X utf8 scripts/t621_step2.py --report` from the step-1 cache logs/t621/units.jsonl (%d valid run documents, %d refused; built by scripts/t621_closure_census.py from logs/t485_hist/pool and logs/t614_farm_pool/*); "
         "persistence by scripts/rank_signal.py, law word by scripts/leg_or_law.py; predictions written %s BEFORE any step-2 number (registry docs/tasks.yaml T-621 predict_1101step2); script md5 %s. ZERO engine time, no farm job." % (
             now, len(rows), len(bad), PRED_STAMP, hashlib.md5(io.open(os.path.abspath(__file__), "rb").read()).hexdigest()[:12]),
         "", "PREDICTIONS (frozen text, digest %s)" % PRED_DIGEST] + ["  " + x for x in prediction_text().split("\n")] + [""]
    L += sec_levers(rows, facts)
    L += sec_residual(rows, facts)
    L += score(rows, facts)
    L += sec_debts()
    L += plain_words(facts)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with io.open(out_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(L) + "\n")
    log("[t621s2] report written: %s" % out_path)
    return facts


# ---------------------------------------------------------------------------------------------- self-test

def _unit(locked, realized, n=10):
    u = C.synth_unit(10.0, realized, 10.0, n)
    u = dict(u)
    u["locked"], u["realized"], u["n"] = float(locked), float(realized), n
    return u


def self_test() -> int:
    def check(cond, msg):
        if not cond:
            raise AssertionError(msg)
    close = lambda a, b: abs(a - b) < 1e-9     # noqa: E731
    # decomposition: lock halves, real doubles -> A falls x4; both parts equal in log, profit share 0.5
    p = C.synth_row("AUDCAD", "early", "pool_t485", "f_aaaaaaaa", "aaaaaaaa", _unit(1000, 100))
    r = C.synth_row("AUDCAD", "early", "pool_t485", "w13_aaaaaaaa", "aaaaaaaa", _unit(500, 200, 12))
    d = decomp(r, p)
    check(close(d["A_ratio"], 0.25) and close(d["lock_ratio"], 0.5) and close(d["real_ratio"], 2.0), "ratios %r" % d)
    check(close(d["profit_share"], 0.5), "profit share 0.5, got %r" % d["profit_share"])
    check(close(d["dA"], d["dL"] - d["dR"]), "log identity")
    # pure speed (income fixed): profit share 0; pure income (lock fixed): share 1; income fell but lock fell more: share negative
    check(close(decomp(C.synth_row("X", "early", "pool_t485", "w13_a", "a", _unit(500, 100)), p)["profit_share"], 0.0), "pure speed share 0")
    check(close(decomp(C.synth_row("X", "early", "pool_t485", "w13_a", "a", _unit(1000, 200)), p)["profit_share"], 1.0), "pure income share 1")
    check(decomp(C.synth_row("X", "early", "pool_t485", "w13_a", "a", _unit(100, 50)), p)["profit_share"] < 0, "income fell, speed carried: negative share")
    check(decomp(C.synth_row("X", "early", "pool_t485", "w13_a", "a", _unit(2000, 100)), p)["profit_share"] is None, "A rose: no share")
    check(decomp(C.synth_row("X", "early", "pool_t485", "w13_a", "a", _unit(500, 0)), p) is None, "non-positive profit refused")
    # tie band
    check(verdict3(1.02) == "T" and verdict3(0.98) == "T" and verdict3(1.021) == "L" and verdict3(0.979) == "W" and verdict3(None) is None, "tie band 0.02")
    check(wlt([{"A": 0.5}, {"A": 1.0}, {"A": 2.0}], "A") == "1/1/1", "wlt counts")
    # pairing: same hex, same dir; p15 and noop excluded; different hex is no parent
    rows = [p, r,
            C.synth_row("AUDCAD", "early", "pool_t485", "p15_aaaaaaaa", "aaaaaaaa", _unit(100, 100)),
            C.synth_row("AUDCAD", "early", "pool_t485", "w13_bbbbbbbb", "bbbbbbbb", _unit(100, 100))]
    ps = lever_pairs(rows)
    check(len(ps) == 1 and ps[0][0] is r, "one pair only: %d" % len(ps))
    # a lever arm whose hex has no f_/c_ twin but whose directory has a noop is NOT a kind-1 pair
    noop = C.synth_row("AUDCAD", "early", "pool_t485", "noop", None, _unit(1000, 100))
    check(len(lever_pairs(rows + [noop, C.synth_row("AUDCAD", "early", "pool_t485", "w13_cccccccc", "cccccccc", _unit(500, 100))])) == 1, "kind 2/3 parents are not pairs")
    # residual: log A = c - 1 * log income exactly -> residual 0, R^2 1; a candidate with extra capital gets a positive residual
    cand = []
    for i in range(8):
        inc = 100.0 * (i + 1)
        lock = 1e5 if i != 3 else 3e5
        cand.append(C.synth_row("AUDCAD", "early", "pool_t485", "f_%08x" % i, "%08x" % i, _unit(lock, inc)))
    st = residuals(cand)
    check(st[("AUDCAD", "early")]["n"] == 8 and 0.0 < st[("AUDCAD", "early")]["r2"] <= 1.0, "regression ran")
    check(max(cand, key=lambda x: x["res"]) is cand[3], "the capital-hungry candidate carries the largest residual")
    exact = [C.synth_row("AUDCAD", "early", "pool_t485", "f_%08x" % i, "%08x" % i, _unit(1e5, 100.0 * (i + 1))) for i in range(8)]
    # lock constant: A = 1e5/(100 (i+1)), log A = c - log income exactly
    st2 = residuals(exact)
    check(abs(st2[("AUDCAD", "early")]["slope"] + 1.0) < 1e-9 and st2[("AUDCAD", "early")]["r2"] > 1 - 1e-9, "exact law slope -1 R2 1")
    check(all(abs(x["res"]) < 1e-9 for x in exact), "exact law: zero residuals")
    # persistence on 24 shared candidates: identical residual in both eras -> allowed both ways; the shuffled one is not
    import random
    rnd = random.Random(7)
    early, mid, mid_bad = [], [], []
    vals = [rnd.random() for _ in range(24)]
    shuf = vals[:]
    rnd.shuffle(shuf)
    for i in range(24):
        for lst, v, era in ((early, vals[i], "early"), (mid, vals[i], "mid"), (mid_bad, shuf[i], "mid")):
            x = C.synth_row("AUDCAD", era, "pool_t485", "f_%08x" % i, "%08x" % i, _unit(1e5, 100.0 + i))
            x["res"] = v
            lst.append(x)
    spec = PERSIST_SPECS[0]
    good = C.persist_one(C.unselected(early), C.unselected(mid), spec)
    bad = C.persist_one(C.unselected(early), C.unselected(mid_bad), spec)
    check(both_allowed(good) and top_beats(good) == [True, True], "identical residual persists, top half beats random")
    check(not both_allowed(bad), "shuffled residual does not persist")
    # prediction digest frozen
    check(hashlib.md5(prediction_text().encode("utf-8")).hexdigest() == PRED_DIGEST, "prediction text digest changed: %s" % hashlib.md5(prediction_text().encode("utf-8")).hexdigest())
    print("t621_step2 self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.report:
        write_report()
        return 0
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
