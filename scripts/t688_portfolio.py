# -*- coding: utf-8 -*-
"""T-688 PORTFOLIO VIEW: the joint floor (the worst simultaneous floating+margins across the
live legs), the year-by-year income, the same for the CULLED basket (legs whose p_carry >= 1
cannot self-fund - the structural rule, computed on the same corpus), and the block-bootstrap
of the fund drawdown. All zero-engine, from the twin documents.

    python -X utf8 scripts/t688_portfolio.py --report docs/reports/T688_portfolio.txt
    python -X utf8 scripts/t688_portfolio.py --self-test
"""
# table:ok - a portfolio ledger over stored curves (the cull is a structural rule, not a ranking)
from __future__ import annotations

import argparse
import collections
import gzip
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t688_mutual_aid as M8   # noqa: E402  (twin_doc, events_of, ledger, LEGS, ERAS)

YEARS = {"early": 4.6, "mid": 7.3}


def legs_hours(sym: str, era: str) -> list:
    """[(epoch_hours, floating, margin)] of the twin."""
    p = M8.twin_doc(sym, era)
    doc = json.load(gzip.open(p, "rt", encoding="utf-8"))
    hours = (doc.get("leg") or {}).get("hours") or []
    return [(int(r[0]), float(r[1] or 0.0), float(r[2] or 0.0)) for r in hours]


def joint_floor(legs: list, era: str) -> dict:
    """The worst SUM of (floating + margin) across the live legs at the same hour, plus the
    yearly income from the cycles' close epochs."""
    import collections
    series = collections.defaultdict(lambda: [0.0, 0.0])
    yearly = collections.defaultdict(float)
    for sym in legs:
        for h in legs_hours(sym, era):
            series[h[0]][0] += h[1]
            series[h[0]][1] += h[2]
        p = M8.twin_doc(sym, era)
        doc = json.load(gzip.open(p, "rt", encoding="utf-8"))
        for c in (doc.get("leg") or {}).get("cycles") or []:
            if len(c) < 2:
                continue
            import datetime as _dt
            try:
                y = _dt.datetime.fromtimestamp(int(c[0])).year
            except Exception:               # noqa: BLE001
                continue
            yearly[y] += float(c[1])
    worst = 0.0
    for h in series.values():
        worst = min(worst, h[0] + h[1])
    return {"joint_floor": round(-worst, 1), "yearly": dict(sorted(yearly.items()))}


def cull_rule() -> list:
    """The structural rule: a leg whose p_carry >= 1 at N=6 T=30 (cannot self-fund even with the
    whole shallow pool) is culled. Computed on the same corpus, per leg."""
    out = []
    for sym in M8.LEGS:
        vals = []
        for era in M8.ERAS:
            p = M8.twin_doc(sym, era)
            if not p:
                continue
            sh, dp = M8.events_of(p, 6)
            if sh and dp:
                vals.append(M8.ledger(sh, dp, 30, 1.0)["p_carry"])
        if vals and min(vals) >= 1.0:
            out.append(sym)
    return out


def bootstrap_drawdown(sym: str, era: str, t: int, n: int = 400, seed: int = 20261125) -> dict:
    """Block bootstrap of the fund path: the q05/q50/q95 of the worst drawdown at p=1."""
    import random
    import numpy as np
    p = M8.twin_doc(sym, era)
    sh, dp = M8.events_of(p, 6)
    if not sh or not dp:
        return {}
    lo = min(e for e, _ in sh + dp)
    pool = {}
    demand = {}
    for e, v in sh:
        pool[(e - lo) // (t * 86400)] = pool.get((e - lo) // (t * 86400), 0.0) + v
    for e, v in dp:
        demand[(e - lo) // (t * 86400)] = demand.get((e - lo) // (t * 86400), 0.0) + v
    keys = sorted(set(pool) | set(demand))
    rng = random.Random(seed)
    draws = []
    block = max(1, len(keys) // 12)
    for _ in range(n):
        start = rng.randrange(len(keys))
        idx = [k % len(keys) for k in range(start, start + block)]
        cum = 0.0
        worst = 0.0
        for k in idx:
            cum += pool.get(k, 0.0) - demand.get(k, 0.0)
            worst = min(worst, cum)
        draws.append(worst)
    q = lambda f: sorted(draws)[min(len(draws) - 1, int(f * len(draws)))]
    return {"q05": round(q(0.05), 0), "q50": round(q(0.5), 0), "q95": round(q(0.95), 0)}


def render() -> str:
    L = ["ПРОИСХОЖДЕНИЕ: scripts/t688_portfolio.py; двойники T-687 (rerun-правило); совместный пол = "
         "худшая СУММА (плавающий + маржа) всех живых ног на одном часе эпохи; доход по календарным "
         "годам из эпох закрытий циклов; отсев - структурное правило (p_carry >= 1 на N=6 T=30 = "
         "нога не самодостаточна), посчитано на том же корпусе; бутстреп - блоками по 1/12 окон, "
         "400 розыгрышей."]
    for era, legs, tag in (("early", list(M8.LEGS), "ВСЕ"), ("mid", list(M8.LEGS), "ВСЕ")):
        r = joint_floor(legs, era)
        L.append(f"{tag} {era}: совместный пол {r['joint_floor']:.0f}, лет {YEARS[era]:.1f}")
        L.append("  доход по годам: " + ", ".join(f"{y}:{v:.0f}" for y, v in r["yearly"].items()))
    culled = cull_rule()
    L.append(f"ОТСЕВ (p_carry >= 1): {culled}")
    keep = [s for s in M8.LEGS if s not in culled]
    for era in M8.ERAS:
        r = joint_floor(keep, era)
        L.append(f"БЕЗ ОТСЕВА {era}: совместный пол {r['joint_floor']:.0f}")
        L.append("  доход по годам: " + ", ".join(f"{y}:{v:.0f}" for y, v in r["yearly"].items()))
    for sym in M8.LEGS:
        for era in M8.ERAS:
            b = bootstrap_drawdown(sym, era, 30)
            if b:
                L.append(f"бутстреп просадки {sym} {era}: q05={b['q05']:.0f} q50={b['q50']:.0f} "
                         f"q95={b['q95']:.0f}")
    # the s3-surface robustness: the p_carry distribution over the 504 candidate documents
    pc = []
    for sym in M8.LEGS:
        for era in M8.ERAS:
            for path in M8.farm_docs(sym, era):
                sh, dp = M8.events_of(path, 6)
                if sh and dp:
                    pc.append(M8.ledger(sh, dp, 30, 1.0)["p_carry"])
    if pc:
        s = sorted(pc)
        q = lambda f: s[min(len(s) - 1, int(f * len(s)))]
        L.append(f"РОБАСТНОСТЬ ПО ПОВЕРХНОСТИ (504 фермовых документа s3, p_carry N=6 T=30): "
                 f"n={len(s)} q05={q(0.05):.3f} q50={q(0.5):.3f} q95={q(0.95):.3f} "
                 f"доля >= 1: {sum(1 for x in s if x >= 1.0)}")
    return "\n".join(L) + "\n"


def self_test() -> int:
    r = joint_floor(["AUDCAD"], "early")
    assert r["joint_floor"] > 0, r
    c = cull_rule()
    assert "EURCAD" in c, c
    print("самопроверка t688_portfolio: OK")
    return 0


def scaleup() -> str:
    """The operator's fishing question: which legs can take a HIGHER base lot. The twins' lots
    are linear (profits and floatings scale with the lot while the lot caps stay unbound - the
    stated assumption); per leg: its own income/floor vs the joint, and the joint ratio after
    scaling that leg x2."""
    L = ["ПРОИСХОЖДЕНИЕ: scripts/t688_portfolio.py --scaleup; линейность лота двойников "
         "(прибыль и плавающий масштабируются с лотом; потолки лотов не связаны - допущение "
         "названо); свой доход/пол ноги против совместного; «после x2» = совместный пол и "
         "доход/пол при удвоенном лоте ОДНОЙ ноги."]
    base = {era: joint_floor(list(M8.LEGS), era) for era in M8.ERAS}
    rows = []
    for sym in M8.LEGS:
        own = {}
        for era in M8.ERAS:
            r = joint_floor([sym], era)
            tot = sum(r["yearly"].values())
            own[era] = (r["joint_floor"], tot)
        for era in M8.ERAS:
            fl, inc = own[era]
            rows.append((sym, era, fl, inc, inc / fl))
    L.append("%-8s %-6s %10s %10s %8s" % ("нога", "эпоха", "пол ноги", "доход", "доход/пол"))
    for r in sorted(rows, key=lambda x: -x[4]):
        L.append("%-8s %-6s %10.0f %10.0f %8.2f" % r)
    L.append("")
    L.append("СОВМЕСТНЫЙ ЭФФЕКТ x2 ПО НОГЕ:")
    L.append("%-8s %-6s %10s %10s %8s" % ("нога", "эпоха", "совм. пол x2", "доход x2", "доход/пол"))
    for sym in M8.LEGS:
        for era in M8.ERAS:
            hours = {s: legs_hours(s, era) for s in M8.LEGS}
            series = collections.defaultdict(lambda: [0.0, 0.0])
            yearly = collections.defaultdict(float)
            for s, hs in hours.items():
                mult = 2.0 if s == sym else 1.0
                for h in hs:
                    series[h[0]][0] += h[1] * mult
                    series[h[0]][1] += h[2] * mult
                p = M8.twin_doc(s, era)
                doc = json.load(gzip.open(p, "rt", encoding="utf-8"))
                for c in (doc.get("leg") or {}).get("cycles") or []:
                    if len(c) < 2:
                        continue
                    import datetime as _dt
                    try:
                        y = _dt.datetime.fromtimestamp(int(c[0])).year
                    except Exception:           # noqa: BLE001
                        continue
                    yearly[y] += float(c[1]) * mult
            worst = 0.0
            for h in series.values():
                worst = min(worst, h[0] + h[1])
            floor = -worst
            tot = sum(yearly.values())
            L.append("%-8s %-6s %10.0f %10.0f %8.2f" % (sym, era, floor, tot, tot / floor))
    return "\n".join(L) + "\n"


def surface() -> str:
    """The zero-engine half of the surface check: over the 504 s3 candidate documents, the share
    of the deep-knee losses (levels >= 6, profit < 0) that closed YOUNG (age < 24h/120h) - the
    cycles the age gate could have kept at the flat take. An UPPER-BOUND estimate, named."""
    L = ["ПРОИСХОЖДЕНИЕ: scripts/t688_portfolio.py --surface; 504 фермовых документа s3 "
         "(levels + profit + lifetime_hours в cycles_raw); доля глубокого убытка (уровни >= 6, "
         "убыток), закрывшегося МОЛОДЫМ (возраст < 24ч / < 120ч) - это верхняя оценка того, "
         "сколько убытка ворота по возрасту могли сберечь (закрытия уже случились под "
         "безгейтовым ярусом - названо, не скрыто)."]
    for t_hours in (24, 120):
        young = tot = 0.0
        per_leg = {}
        for sym in M8.LEGS:
            yl = tl = 0.0
            for era in M8.ERAS:
                for path in M8.farm_docs(sym, era):
                    doc = json.load(gzip.open(path, "rt", encoding="utf-8"))
                    for c in (doc.get("cycles_raw") or []):
                        if not isinstance(c, dict):
                            continue
                        lv = c.get("levels")
                        pr = c.get("profit")
                        h = c.get("lifetime_hours")
                        if lv is None or pr is None or h is None:
                            continue
                        if int(lv) >= 6 and float(pr) < 0:
                            tl += -float(pr)
                            if float(h) < t_hours:
                                yl += -float(pr)
            per_leg[sym] = (yl, tl)
            young += yl
            tot += tl
        L.append(f"ворота {t_hours}ч: молодой глубокий убыток {young:.0f} из {tot:.0f} "
                 f"({100.0 * young / tot:.1f}% всего) по ногам: " +
                 ", ".join(f"{s}:{100.0 * y / t:.0f}%" for s, (y, t) in per_leg.items() if t))
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="T-688 portfolio view")
    ap.add_argument("--report", metavar="OUT")
    ap.add_argument("--scaleup", action="store_true")
    ap.add_argument("--surface", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.scaleup:
        print(scaleup())
        return 0
    if args.surface:
        print(surface())
        return 0
    text = render()
    print(text)
    if args.report:
        with open(args.report, "w", encoding="utf-8") as fh:
            fh.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
