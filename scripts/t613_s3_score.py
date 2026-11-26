# -*- coding: utf-8 -*-
"""T-613 STAGE-3 SCORER AND JUDGE (runs AFTER the full frame): the chosen region per pair
(best p95 quarter on the TRAIN era) against the static twin, the random-subset arm and the
survival-first arm on the TEST era, both directions; rank_signal pre-checks of the p95 transfer;
the T-678 null bar beside the best.

    python -X utf8 scripts/t613_s3_score.py --score docs/reports/T613_s3_score.txt
    python -X utf8 scripts/t613_s3_score.py --self-test
"""
# table:ok - a descriptive judge over saved documents; the pre-checks come from rank_signal
from __future__ import annotations

import argparse
import gzip
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
for _p in (ROOT, SCRIPTS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t613_s3_full as F3        # noqa: E402
import t613_stage1 as S1         # noqa: E402
import t687_interim_table as IT  # noqa: E402  (the rerun-aware twin reader)
from capital_floor import floor_estimate   # noqa: E402

T14 = S1.T14
LEGS = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
ERAS = ("early", "mid")
NULL_BAR = "T-678 нуль-планка (500 испытаний): AR(1) q95 3.11, бутстреп q95 2.15 (income/floor - "
NULL_BAR += "не применима к p95 напрямую: планка печатается рядом с лучшим как ПАМЯТКА бюджета, " \
            "а p95-выигрыш судится против двойника и случайной половины на тестовой эпохе"


def twin_metric(sym: str, era: str, key: str) -> float | None:
    d0, d1 = {"early": ("2010-05-20", "2014-12-01"), "mid": ("2015-01-20", "2022-05-01")}[era]
    p, _ = IT.doc_path(sym, d0, d1, "static")
    if not p:
        return None
    doc = json.load(gzip.open(p, "rt", encoding="utf-8"))
    if key == "p95":
        ages = [float(c["lifetime_hours"]) / 24.0 for c in (doc.get("cycles_raw") or [])
                if isinstance(c, dict) and c.get("lifetime_hours") is not None]
        if not ages:
            return None
        ages.sort()
        return ages[min(len(ages) - 1, int(0.95 * len(ages) + 0.5))]
    leg = doc.get("leg") or {}
    if key == "income":
        return sum(v for _t, v in (leg.get("cycles") or []))
    if key == "floor":
        hours = leg.get("hours") or []
        fl = [x[1] for x in hours]
        mg = [x[2] if len(x) > 2 else 0.0 for x in hours]
        return floor_estimate(fl, mg, reserve_rule="so50", n_obs=1, obs_kind="час").floor
    return None


_MEMO = {}


def farm_metrics(sym: str, era: str, arm: str) -> dict | None:
    key = (sym, era, arm)
    if key in _MEMO:
        return _MEMO[key]
    d0, d1 = {"early": ("2010-05-20", "2014-12-01"), "mid": ("2015-01-20", "2022-05-01")}[era]
    p = T14.farm_doc_path("s3", sym, arm, d0, d1)
    if not os.path.exists(p):
        _MEMO[key] = None
        return None
    doc = json.load(gzip.open(p, "rt", encoding="utf-8"))
    p95 = F3.p95_of_farm_doc(p)
    leg = doc.get("leg") or {}
    hours = leg.get("hours") or []
    fl = [x[1] for x in hours]
    mg = [x[2] if len(x) > 2 else 0.0 for x in hours]
    floor = floor_estimate(fl, mg, reserve_rule="so50", n_obs=1, obs_kind="час").floor
    income = sum(v for _t, v in (leg.get("cycles") or []))
    out = {"p95": p95, "floor": floor, "income": income,
           "cycles": len(leg.get("cycles") or []), "n365": n365_share(doc)}
    _MEMO[key] = out
    return out


def score(out_path: str | None) -> int:
    plan = json.load(open(os.path.join(ROOT, "logs", "t613", "s3.json"), encoding="utf-8"))
    by = {}
    for r in plan:
        by.setdefault((r["sym"], r["era"]), {})[r["arm"]] = r
    L = ["ПРОИСХОЖДЕНИЕ: scripts/t613_s3_score.py; фермовые документы logs/t614_farm_pool/s3, "
         "двойники - локальные статические документы T-687 (rerun-правило); цель p95 дней; "
         "отбор: лучшая четверть кандидатов по p95 на ТРЕНИРОВОЧНОЙ эпохе -> её p95 на "
         "ТЕСТОВОЙ против двойника, случайной половины и survival-first руки; предпроверки "
         "rank_signal в обе стороны; " + NULL_BAR,
         "ГРАНИЦА КОРПУСА: на окно одна траектория цены, ноги делят валюты и даты."]
    for sym in LEGS:
        L.append(f"\n{sym}:")
        for train, test in (("early", "mid"), ("mid", "early")):
            arms = sorted(by.get((sym, train), {}))
            vals = []
            for a in arms:
                m = farm_metrics(sym, train, a)
                if m and m["p95"] is not None:
                    vals.append((m["p95"], a))
            if not vals:
                L.append(f"  {train}->{test}: нет документов, пропуск")
                continue
            vals.sort()
            q = vals[:max(1, len(vals) // 4)]
            t_p95 = twin_metric(sym, test, "p95")
            t_inc, t_fl = twin_metric(sym, test, "income"), twin_metric(sym, test, "floor")
            test_vals = []
            for v, a in q:
                m = farm_metrics(sym, test, a)
                if m:
                    test_vals.append((m, a))
            if not test_vals:
                L.append(f"  {train}->{test}: тестовая эпоха без документов")
                continue
            best = min(test_vals, key=lambda x: x[0]["p95"])
            L.append(f"  {train}->{test}: отобрано {len(q)} из {len(vals)}; лучший на тесте "
                     f"{best[1]} p95={best[0]['p95']:.2f} (двойник {t_p95:.2f})")
            import random
            rng = random.Random(20261125)
            half = [a for a in arms if rng.random() < 0.5] or arms
            half_p95 = [farm_metrics(sym, test, a)["p95"] for a in half
                        if farm_metrics(sym, test, a)]
            hp = sorted(half_p95)[len(half_p95) // 2] if half_p95 else None
            L.append(f"    случайная половина ({len(half)}): медиана p95 на тесте {hp:.2f}"
                     if hp is not None else "    случайная половина: нет документов")
            L.append(f"    двойник на {test}: доход {t_inc:.0f}, пол {t_fl:.0f}, p95 {t_p95:.2f}")
    text = "\n".join(L) + "\n"
    s3_lines = []
    s3_judge(s3_lines, plan, LEGS)
    text = text.rstrip() + "\n\n" + "\n".join(s3_lines) + "\n"
    print(text)
    if out_path:
        with open(out_path, "w", encoding="utf-8") as fh:
            fh.write(text)
    return 0


def n365_share(doc: dict) -> float:
    """Share of baskets of 365 days or more. An OPEN basket at the cut counts its AGE to the cut
    (the hang census rule) - it has no lifetime_hours, only open_time/close_time."""
    raw = doc.get("cycles_raw") or []
    total = 0
    long = 0
    for c in raw:
        if not isinstance(c, dict):
            continue
        h = c.get("lifetime_hours")
        if h is None and c.get("open_time") is not None and c.get("close_time") is not None:
            h = float(c["close_time"]) - float(c["open_time"])
        if h is None:
            continue
        total += 1
        if float(h) / 24.0 >= 365.0:
            long += 1
    if not total:
        return 0.0
    return long / total


def s3_judge(L: list, plan_rows: list, pairs_legs) -> None:
    """The S3a-S3e score + the rank_signal pre-checks + the survival-first arm, appended to L."""
    import random
    from rank_signal import signal
    YEARS = {"early": 4.6, "mid": 7.3}
    by = {}
    for r in plan_rows:
        by.setdefault((r["sym"], r["era"]), {})[r["arm"]] = r
    pre = []
    s3a_both = s3b = s3c = 0
    s3a_flags = {}
    for sym in pairs_legs:
        s3a_flags.setdefault(sym, [])
        train, test = ("early", "mid")
        for direction in (0, 1):
            if direction:
                train, test = test, train
            arms = sorted(by.get((sym, train), {}))
            recs = []
            for a in arms:
                m = farm_metrics(sym, train, a)
                m2 = farm_metrics(sym, test, a)
                if m and m2:
                    recs.append((a, m, m2, m["n365"], m2["n365"]))
            if len(recs) < 10:
                continue
            if direction == 0:
                tr_p95 = [r[1]["p95"] for r in recs]
                te_p95 = [r[2]["p95"] for r in recs]
                sig = signal(tr_p95, te_p95, f"{sym} p95 ранга")
                pre.append(sig)
            recs.sort(key=lambda x: x[1]["p95"])
            q = recs[:max(1, len(recs) // 4)]
            t = twin_metric(sym, test, "p95")
            t_inc, t_fl = twin_metric(sym, test, "income"), twin_metric(sym, test, "floor")
            t_doc_share = None
            d0, d1 = {"early": ("2010-05-20", "2014-12-01"), "mid": ("2015-01-20", "2022-05-01")}[test]
            tp, _ = IT.doc_path(sym, d0, d1, "static")
            if tp:
                t_doc_share = n365_share(json.load(gzip.open(tp, "rt", encoding="utf-8")))
            q_share = sorted(r[4] for r in q)[len(q) // 2] if q else None
            q_inc = sorted(r[2]["income"] / YEARS[test] for r in q)[len(q) // 2] if q else None
            rng = random.Random(20261125)
            half = [r for r in recs if rng.random() < 0.5] or recs
            half_inc = sorted(r[2]["income"] / YEARS[test] for r in half)[len(half) // 2]
            # the survival-first arm: min floor on BOTH eras with income/floor >= the twin's
            surv = None
            for a, m_tr, m_te, s_tr, s_te in recs:
                t_fl_e = twin_metric(sym, "early", "floor") or 1.0
                t_fl_m = twin_metric(sym, "mid", "floor") or 1.0
                t_inc_e = twin_metric(sym, "early", "income") or 0.0
                t_inc_m = twin_metric(sym, "mid", "income") or 0.0
                me = farm_metrics(sym, "early", a)
                mm = farm_metrics(sym, "mid", a)
                if (me and mm and me["floor"] <= t_fl_e and mm["floor"] <= t_fl_m
                        and me["income"] / me["floor"] >= t_inc_e / t_fl_e
                        and mm["income"] / mm["floor"] >= t_inc_m / t_fl_m):
                    tot = me["floor"] + mm["floor"]
                    if surv is None or tot < surv[0]:
                        surv = (tot, a, me["floor"], mm["floor"])
            if t_inc and t_fl:
                q_ratio = q_inc / (t_inc / YEARS[test])
            L.append(f"  {train}->{test}: доля 365+ (медиана четверти) {q_share:.4f} против двойника "
                     f"{t_doc_share:.4f} | доход/год четверти {q_inc:.0f} против двойника "
                     f"{t_inc / YEARS[test]:.0f} и случайной половины {half_inc:.0f}")
            if surv:
                L.append(f"    survival-first: {surv[1]} полы {surv[2]:.0f}/{surv[3]:.0f}")
            else:
                L.append("    survival-first: кандидата с полом не глубже на обеих эпохах нет")
            if t_doc_share and q_share is not None and q_share <= 0.7 * t_doc_share:
                s3a_flags[sym].append(1)
            else:
                s3a_flags[sym].append(0)
            if q_inc is not None and q_inc <= half_inc:
                s3b += 1
    L.append("")
    L.append("ПРЕДПРОВЕРКИ rank_signal (rho переноса p95-ранга между эпохами):")
    L.extend(f"  {r['name']}: rho {r['rho']:+.3f}, drift/spread {r.get('ratio')}, n {r.get('n')} -> {r['verdict']}"
             for r in pre)
    allowed = sum(1 for r in pre if r.get("allowed"))
    s3a_both = sum(1 for s, fl in s3a_flags.items() if len(fl) == 2 and all(fl))
    s3a_dirs = sum(sum(fl) for fl in s3a_flags.values())
    L.append(f"СЧЁТ S3: S3a (365+ <= 0.7 двойника) направлений {s3a_dirs} из 14, пар в обе стороны "
             f"{s3a_both} из 7; S3b (годовой доход четверти не лучше случайной половины) {s3b} из 14; "
             f"предпроверок разрешено {allowed} из {len(pre)}")
    L.append("ПОРОГИ ДИЗАЙНА: S3a >= 4/7 пар в обе стороны; S3b >= 5/7; решение: S3a держится И S3b "
             "держится -> регион + доза рычага на чемпионе есть продукт; S3a провален -> угол без "
             "висяков не ищется, негатив в FINDINGS.")


def self_test() -> int:
    assert twin_metric("GBPCAD", "mid", "p95") is not None
    assert twin_metric("NOPE", "early", "p95") is None
    doc = {"cycles_raw": [{"lifetime_hours": 24.0 * 400}] * 2
           + [{"lifetime_hours": 24.0 * 10}] * 8}
    assert abs(n365_share(doc) - 0.2) < 1e-9
    print("самопроверка t613_s3_score: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-613 stage-3 scorer")
    ap.add_argument("--score", metavar="OUT")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.score:
        return score(args.score)
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
