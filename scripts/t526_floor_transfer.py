# -*- coding: utf-8 -*-
"""T-526, part 1: which HALF of the yearly income/floor ratio carries rank between eras - the income (numerator), the floor (denominator) or neither.

T-509 measured that the ORDER of the candidates by the yearly ratio rarely transfers between the Dukascopy eras and our tape; this reads the same cached cells (income, floor and trades
of every candidate in every era) and asks the same pre-check of each half SEPARATELY: rank_signal (rho above 0.4 AND drift/spread below 1.0) on values STANDARDISED INSIDE THE ERA
(median and IQR, as T-509 does: a level shift common to every candidate is not a price of transfer). The champion is in the set exactly as in T-509's first reading, so the ratio's own
count here must equal T-509's standardised count (the instrument prints both: a mismatch means the data or the rule differ).

WHY IT MATTERS: a half that transfers may be ranked on; one that does not may not (constitution: ask whether the ranking carries signal before you rank). If the floor carries and the
income does not, the lawful use of a search is "lowest floor under an income gate", not "best ratio".

The predictions of T-526 (predict_1002c, f1-f5) are scored by number at the end of the report.

    python -X utf8 scripts/t526_floor_transfer.py                     # prints and writes docs/reports/T526_floor_transfer.txt
    python -X utf8 scripts/t526_floor_transfer.py --legs USDJPY,AUDCAD
    python -X utf8 scripts/t526_floor_transfer.py --self-test
"""
import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

LEGS = ("USDJPY", "NZDCHF", "GBPCAD", "EURCAD", "USDCAD", "NZDUSD", "GBPCHF", "AUDCAD")
ERAS = ("early", "mid", "ours")
DIRECTIONS = (("early", "mid"), ("mid", "early"), ("early", "ours"), ("ours", "early"), ("mid", "ours"), ("ours", "mid"))
KEYS = (("floor", "ПОЛ (максимум копилки)"), ("income", "ДОХОД ликвидации"), ("yearly", "ГОДОВОЕ ОТНОШЕНИЕ доход/пол"))


def pair_key(table: dict, a_era: str, b_era: str, key: str) -> dict:
    """The pre-check of one metric between two eras over the candidates that have BOTH, on values standardised inside each era."""
    import rank_signal as RS
    import t509_rank_transfer as T509

    def ok(v):
        return v is not None and isinstance(v, (int, float)) and math.isfinite(v)
    names = [nm for nm, v in table.items() if a_era in v and b_era in v and ok(v[a_era].get(key)) and ok(v[b_era].get(key))]
    a = [table[nm][a_era][key] for nm in names]
    b = [table[nm][b_era][key] for nm in names]
    za, zb = T509._z(a), T509._z(b)
    if za is None or zb is None:
        return {"n": len(names), "allowed": False, "rho": None, "ratio": None, "word": "нулевой разброс"}
    s = RS.signal(za, zb, "%s %s->%s" % (key, a_era, b_era))
    return {"n": len(names), "allowed": bool(s.get("allowed")), "rho": s.get("rho"), "ratio": s.get("ratio"), "word": "РАЗРЕШЕНО" if s.get("allowed") else "запрещено"}


def decompose(table: dict) -> dict:
    """{direction: {key: pair_key result}} of one leg's table."""
    return {d: {k: pair_key(table, d[0], d[1], k) for k, _ in KEYS} for d in DIRECTIONS}


def scale_rho(tabs: dict) -> dict:
    """Spearman rank correlation of income with floor ACROSS CANDIDATES inside each era (and of the ratio with the floor), medians over legs, plus per leg. DESCRIPTIVE only: where it is positive
    the candidates differ by size (income and floor grow together and the ratio cancels it), where it is negative a deeper floor means a worse income - a quality difference the ratio keeps.
    It is not an explanation of the counts above (predicted wrongly on the first reading: the medians are near zero and the legs disagree in sign)."""
    import rank_signal as RS
    out = {e: {"income_floor": [], "ratio_floor": []} for e in ERAS}
    out["legs"] = {}
    for leg, tab in tabs.items():
        out["legs"][leg] = {}
        for e in ERAS:
            names = [nm for nm, v in tab.items() if e in v and all(v[e].get(k) is not None and math.isfinite(v[e][k]) for k in ("income", "floor", "yearly"))]
            if len(names) < 5:
                continue
            inc = [tab[nm][e]["income"] for nm in names]
            fl = [tab[nm][e]["floor"] for nm in names]
            yr = [tab[nm][e]["yearly"] for nm in names]
            r_if = RS.spearman(inc, fl)
            out[e]["income_floor"].append(r_if)
            out[e]["ratio_floor"].append(RS.spearman(yr, fl))
            out["legs"][leg][e] = r_if
    return out


def tallies(per_leg: dict) -> dict:
    """Counts over all legs and directions: allowed per metric, ratio-allowed directions that also have the floor allowed, legs with the floor allowed in at least five directions of six."""
    out = {k: 0 for k, _ in KEYS}
    n = 0
    ratio_dirs = ratio_with_floor = 0
    legs_floor5 = 0
    for _leg, dec in per_leg.items():
        f = 0
        for d, res in dec.items():
            n += 1
            for k, _ in KEYS:
                out[k] += 1 if res[k]["allowed"] else 0
            if res["yearly"]["allowed"]:
                ratio_dirs += 1
                ratio_with_floor += 1 if res["floor"]["allowed"] else 0
            f += 1 if res["floor"]["allowed"] else 0
        legs_floor5 += 1 if f >= 5 else 0
    return {"n": n, "allowed": out, "ratio_dirs": ratio_dirs, "ratio_with_floor": ratio_with_floor, "legs_floor5": legs_floor5, "legs": len(per_leg)}


def score(t: dict) -> list:
    """The pre-registered predictions of T-526 (predict_1002c f1-f5) against the tallies."""
    n = t["n"]
    share = (100.0 * t["ratio_with_floor"] / t["ratio_dirs"]) if t["ratio_dirs"] else float("nan")
    need_legs = max(1, int(round(t["legs"] / 2.0)))                       # four of eight
    return [("f1 пол разрешён не менее чем в %d направлениях из %d" % (round(30 * n / 48.0), n), "СБЫЛОСЬ" if t["allowed"]["floor"] >= 30 * n / 48.0 else "ПРОМАХ: %d" % t["allowed"]["floor"]),
            ("f2 доход разрешён не более чем в %d из %d" % (round(15 * n / 48.0), n), "СБЫЛОСЬ" if t["allowed"]["income"] <= 15 * n / 48.0 else "ПРОМАХ: %d" % t["allowed"]["income"]),
            ("f3 отношение разрешено в %d-%d из %d" % (round(15 * n / 48.0), round(30 * n / 48.0), n), "СБЫЛОСЬ" if 15 * n / 48.0 <= t["allowed"]["yearly"] <= 30 * n / 48.0 else "ПРОМАХ: %d" % t["allowed"]["yearly"]),
            ("f4 не менее 80%% разрешённых отношений имеют разрешённый пол", "СБЫЛОСЬ" if t["ratio_dirs"] and share >= 80.0 else "ПРОМАХ: %.0f%% (%d из %d)" % (share, t["ratio_with_floor"], t["ratio_dirs"])),
            ("f5 ног с полом в 5 направлениях из 6 и больше не менее %d из %d" % (need_legs, t["legs"]), "СБЫЛОСЬ" if t["legs_floor5"] >= need_legs else "ПРОМАХ: %d" % t["legs_floor5"])]


def render(per_leg: dict, tabs: dict = None) -> str:
    import provenance
    L = ["T-526 ЧАСТЬ 1: КАКАЯ ПОЛОВИНА ГОДОВОГО ОТНОШЕНИЯ НЕСЁТ РАНГ МЕЖДУ ЭПОХАМИ - ДОХОД, ПОЛ ИЛИ НИ ТА, НИ ДРУГАЯ",
         provenance.stamp(profile="кэши метрик T-509 (logs/t509/metrics_<нога>.json), кандидаты пула паспортной кампании, эпохи early/mid Dukascopy и ours",
                          units={"значения": "стандартизованы внутри эры (медиана и IQR), как в T-509", "ворота": "rank_signal: rho больше 0.4 и drift/spread меньше 1.0"},
                          window="early 2010-05-20..2014-12-01, mid 2015-01-20..2022-05-01, ours 2022-06-01..2026-07-15", source="scripts/t526_floor_transfer.py"), ""]
    for leg, dec in per_leg.items():
        L.append("%s" % leg)
        L.append("   %-14s | %-34s | %-34s | %-34s" % ("направление", "ПОЛ", "ДОХОД", "ГОДОВОЕ ОТНОШЕНИЕ"))
        for d, res in dec.items():
            cells = []
            for k, _ in KEYS:
                r = res[k]
                cells.append("%3d: rho %s, д/с %s %s" % (r["n"], ("%+.2f" % r["rho"]) if r["rho"] is not None else "  - ", ("%.2f" % r["ratio"]) if r["ratio"] is not None else " - ", "РАЗР" if r["allowed"] else "-"))
            L.append("   %-14s | %-34s | %-34s | %-34s" % ("%s -> %s" % d, cells[0], cells[1], cells[2]))
        L.append("")
    t = tallies(per_leg)
    L.append("ИТОГО направлений %d (ног %d): ПОЛ разрешён %d, ДОХОД %d, ОТНОШЕНИЕ %d; из %d направлений с разрешённым отношением пол разрешён в %d; ног с полом в 5 направлениях и больше: %d"
             % (t["n"], t["legs"], t["allowed"]["floor"], t["allowed"]["income"], t["allowed"]["yearly"], t["ratio_dirs"], t["ratio_with_floor"], t["legs_floor5"]))
    if tabs is not None:
        import t509_rank_transfer as T509
        z = sum(1 for tab in tabs.values() for d in DIRECTIONS if T509._pair(tab, d[0], d[1], standardise=True)["signal"].get("allowed"))
        L.append("СВЕРКА С T-509: отношение при стандартизации разрешено в %d направлениях (прибор T-509 даёт тот же счёт: %d) - %s" % (t["allowed"]["yearly"], z, "СОВПАЛО" if z == t["allowed"]["yearly"] else "РАСХОЖДЕНИЕ"))
        import rank_signal as RS
        sr = scale_rho(tabs)
        L.append("СВЯЗЬ ДОХОДА С ПОЛОМ: ранговая связь по КАНДИДАТАМ внутри эры, медиана по ногам: early %s, mid %s, ours %s; связь годового отношения с полом: early %s, mid %s, ours %s"
                 % tuple(("%+.2f" % RS._median(sr[e][k])) if sr[e][k] else "-" for k in ("income_floor", "ratio_floor") for e in ERAS))
        L.append("ПО НОГАМ связь дохода с полом по кандидатам (early / mid / ours): " + "; ".join("%s %s" % (leg, " / ".join(("%+.2f" % v[e]) if e in v else "-" for e in ERAS)) for leg, v in sr["legs"].items()))
        L.append("ЧИТАТЬ ТАК: порядок кандидатов по полу и по доходу переносится между эпохами заметно чаще, чем порядок по их отношению; направления попарно симметричны (rho и drift/spread симметричны),")
        L.append("то есть независимых пар эр вдвое меньше, чем направлений. Связь дохода с полом по кандидатам у ног разного знака - это описание, не объяснение счёта.")
    L.append("")
    if set(per_leg) == set(LEGS):
        L.append("ПРЕДСКАЗАНИЯ T-526 (predict_1002c, записаны до счёта) ПРОТИВ ЧИСЕЛ:")
        for what, res in score(t):
            L.append("   (%s) - %s" % (what, res))
    else:
        L.append("ПРЕДСКАЗАНИЯ T-526 (predict_1002c, f1-f5) записаны для восьми ног; для набора ног %s не считаются (пороги масштабируются и на малом наборе вводили бы в заблуждение)." % ", ".join(per_leg))
    return "\n".join(L) + "\n"


def collect(legs, source: str = "pool") -> tuple:
    import t509_rank_transfer as T509
    tabs, per_leg = {}, {}
    for leg in legs:
        tab = T509.metrics(leg, log=lambda *a, **k: None, source=source)       # source "fresh" = the T-528 stage 0b set (T-526 instruments read it unchanged)
        tabs[leg] = tab
        per_leg[leg] = decompose(tab)
    return per_leg, tabs


def self_test() -> int:
    import random
    rnd = random.Random(7)
    names = ["c%d" % i for i in range(20)]
    base = {nm: rnd.uniform(1000, 9000) for nm in names}
    table = {}
    for nm in names:
        # the floor keeps the order between eras (scaled and a little noisy), the income is unrelated between eras
        table[nm] = {e: {"floor": base[nm] * (1.0 + 2 * i) * rnd.uniform(0.95, 1.05), "income": rnd.uniform(-500, 3000), "yearly": None, "trades": 10} for i, e in enumerate(ERAS)}
        for e in ERAS:
            table[nm][e]["yearly"] = table[nm][e]["income"] / table[nm][e]["floor"]
    dec = decompose({"c%d" % i: table["c%d" % i] for i in range(20)})
    t = tallies({"X": dec})
    assert t["n"] == 6 and t["allowed"]["floor"] == 6, t                     # a rank-preserving floor is allowed in every direction in spite of the era scale
    assert t["allowed"]["income"] <= 1, t                                       # unrelated income is (almost) never
    assert t["legs_floor5"] == 1
    assert pair_key({"a": {"early": {"floor": 1.0}, "mid": {"floor": 1.0}}}, "early", "mid", "floor")["allowed"] is False   # fewer than four candidates: no signal
    txt = render({"X": dec})
    assert "ПРЕДСКАЗАНИЯ T-526" in txt and "не считаются" in txt and "f1 пол разрешён" not in txt        # a leg set other than the registered eight is not scored against the eight's predictions
    assert any(w.startswith("f1 пол разрешён") for w, _r in score(t)) and len(score(t)) == 5
    full = {leg: dec for leg in LEGS}                                                                    # the registered set is scored
    assert "f1 пол разрешён" in render(full)
    print("самопроверка t526_floor_transfer: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--legs", default=",".join(LEGS))
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports", "T526_floor_transfer.txt"))
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    legs = [x for x in a.legs.split(",") if x]
    per_leg, tabs = collect(legs)
    txt = render(per_leg, tabs)
    with open(a.out, "w", encoding="utf-8", newline="\n") as f:
        f.write(txt)
    print(txt, end="")
    print("отчёт:", os.path.relpath(a.out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
