# -*- coding: utf-8 -*-
"""T-528 STAGE 0b, THE JUDGE OF E1: does the rank of a FRESH wide random set transfer between eras, and is that set wider than the T-509 pool?

The prediction and the kill rules are copied from the design (docs/reports/cloud_dn-05-campaign-design.md, 3.7, and the registry task T-528, predict_1004b), written BEFORE any run:
  E1  rho(early, mid) of the fresh set: USDJPY >= 0.6, NZDCHF 0.3 .. 0.6, GBPCAD < 0.3; the mid-era sd of the yearly ratio of the fresh set is at least 1.5 times that of the T-509 pool for at
      least 2 pairs of 3.
  KILLS  USDJPY rho < 0.4: the instrument or the search space is broken - STOP EVERYTHING (NZDCHF and GBPCAD are not computed);
         GBPCAD rho >= 0.4: finding F7 is right - the per-pair verdicts of T-509 were artefacts of the pool, stage 1 must run on ALL pairs.
The judge prints NUMBERS first (n, rho, the drift/spread gate of scripts/rank_signal.py in both directions, the sd of the fresh set and of the pool, the champion's yearly ratio) and the
verdict words after them; a pair without two eras of at least 4 candidates is "not judged", never guessed. The rank_signal gate is the gate of any later selection (rho > 0.4 AND drift/spread
< 1.0); this script selects nothing.

    python -X utf8 scripts/t528_judge_0b.py --pairs USDJPY[,NZDCHF,GBPCAD] [--write docs/reports/T528_judge_0b.txt]
    python -X utf8 scripts/t528_judge_0b.py --self-test
"""
# table:ok - the table is descriptive of a ranking measure (rho, sd), not a lever verdict
from __future__ import annotations

import argparse
import io
import math
import os
import statistics
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

#: (low, high) bands of the E1 prediction for rho(early, mid) of the fresh set, per pair (half-open: low <= rho < high)
BANDS = {"USDJPY": (0.6, math.inf), "NZDCHF": (0.3, 0.6), "GBPCAD": (-math.inf, 0.3)}
SD_RATIO = 1.5            # the fresh set's mid sd over the pool's, predicted for at least SD_PAIRS pairs
SD_PAIRS = 2
KILL_USDJPY = 0.4         # USDJPY rho below this stops everything
KILL_GBPCAD = 0.4         # GBPCAD rho at or above this: F7 is right
MIN_N = 4


def _values(table: dict, era: str) -> dict:
    return {nm: v[era]["yearly"] for nm, v in table.items() if nm not in ("champion", "noop") and era in v and isinstance(v[era].get("yearly"), (int, float))
            and v[era]["yearly"] == v[era]["yearly"] and abs(v[era]["yearly"]) != math.inf}


def _sd(vals: list):
    return statistics.stdev(vals) if len(vals) >= 2 else None


def _rho_of(table: dict, era_a: str, era_b: str, field: str):
    """Spearman of one metric field (income or floor) between two eras over the candidates that have both; None under MIN_N. The ratio is split into its halves before it is claimed
    (CLAUDE.md, verdict tables): a transfer of the ratio may be carried by the floor alone."""
    import rank_signal as RS
    names = [nm for nm, v in table.items() if nm not in ("champion", "noop") and era_a in v and era_b in v]
    pairs = [(table[nm][era_a].get(field), table[nm][era_b].get(field)) for nm in names]
    pairs = [(x, y) for x, y in pairs if isinstance(x, (int, float)) and isinstance(y, (int, float)) and x == x and y == y and abs(x) != math.inf and abs(y) != math.inf]
    if len(pairs) < MIN_N:
        return None
    return RS.spearman([x for x, _ in pairs], [y for _, y in pairs])


def carried_by(rho_income, rho_floor, threshold: float = 0.4) -> str:
    """Which half of the ratio carries the transfer: both, the income, the floor, neither, or not judged (rho above the threshold = carries)."""
    if rho_income is None or rho_floor is None:
        return "не судится"
    i, f = rho_income > threshold, rho_floor > threshold
    return "и доход, и пол" if i and f else ("только доход" if i else ("только пол" if f else "ни доход, ни пол"))


def judge_pair(sym: str, fresh: dict, pool: dict | None) -> dict:
    """The numbers of one pair. `fresh` and `pool` are t509_rank_transfer.metrics() tables ({name: {era: {yearly, ...}}}); `pool` may be None (no pool file)."""
    import rank_signal as RS
    e, m = _values(fresh, "early"), _values(fresh, "mid")
    both = [nm for nm in e if nm in m]
    out = {"symbol": sym, "n_early": len(e), "n_mid": len(m), "n": len(both), "rho": None, "gates": {}, "sd_mid_fresh": _sd(list(m.values())), "sd_mid_pool": None, "sd_ratio": None,
           "champion": {era: (fresh.get("champion", {}).get(era) or {}).get("yearly") for era in ("early", "mid", "ours")}}
    out["rho_income"], out["rho_floor"] = _rho_of(fresh, "early", "mid", "income"), _rho_of(fresh, "early", "mid", "floor")
    if len(both) >= MIN_N:
        a, b = [e[nm] for nm in both], [m[nm] for nm in both]
        out["rho"] = RS.spearman(a, b)
        out["gates"] = {"early->mid": RS.signal(a, b, "early->mid"), "mid->early": RS.signal(b, a, "mid->early")}
    if pool:
        pm = list(_values(pool, "mid").values())
        out["sd_mid_pool"] = _sd(pm)
        if out["sd_mid_fresh"] is not None and out["sd_mid_pool"]:
            out["sd_ratio"] = out["sd_mid_fresh"] / out["sd_mid_pool"]
    return out


def verdicts(rows: list) -> dict:
    """The prediction bands, the sd claim and the two kill rules over the judged pairs (a pair that was not judged contributes nothing and is named)."""
    by = {r["symbol"]: r for r in rows}
    bands, kills, notes = {}, [], []
    for sym, (lo, hi) in BANDS.items():
        r = by.get(sym)
        if r is None or r["rho"] is None:
            bands[sym] = None
            if r is not None:
                notes.append("%s: не судится (кандидатов с обеими эпохами %d, нужно не меньше %d)" % (sym, r["n"], MIN_N))
            continue
        bands[sym] = lo <= r["rho"] < hi
    u, g = by.get("USDJPY"), by.get("GBPCAD")
    if u and u["rho"] is not None and u["rho"] < KILL_USDJPY:
        kills.append("USDJPY rho %.2f ниже %.1f: прибор или пространство сломаны, ОСТАНОВИТЬ ВСЁ (NZDCHF и GBPCAD не считать)" % (u["rho"], KILL_USDJPY))
    if g and g["rho"] is not None and g["rho"] >= KILL_GBPCAD:
        kills.append("GBPCAD rho %.2f не ниже %.1f: F7 права, вердикты T-509 по парам - артефакты пула, этап 1 на ВСЕХ парах" % (g["rho"], KILL_GBPCAD))
    ratios = [r["sd_ratio"] for r in rows if r["sd_ratio"] is not None]
    sd_hit = sum(1 for x in ratios if x >= SD_RATIO)
    return {"bands": bands, "kills": kills, "notes": notes, "sd_pairs_hit": sd_hit, "sd_pairs_judged": len(ratios),
            "sd_claim": (sd_hit >= SD_PAIRS) if len(ratios) >= 3 else None}


def _f(x, spec="%.2f"):
    return "-" if x is None else spec % x


def render(rows: list, v: dict) -> str:
    L = ["T-528 ЭТАП 0Б: СУД E1 (ПЕРЕНОС РАНГА СВЕЖЕГО ШИРОКОГО НАБОРА МЕЖДУ ЭПОХАМИ И ЕГО РАЗБРОС ПРОТИВ ПУЛА T-509)",
         "ПРОИСХОЖДЕНИЕ: scripts/t528_judge_0b.py, %s; метрики scripts/t509_rank_transfer.py (--source fresh и пул), одна метрика на все эпохи: годовой доход ликвидации на пол копилки" % time.strftime("%Y-%m-%d %H:%M"),
         "",
         "  пара     n(early/mid/обе)   rho(early,mid)  ворота early->mid (drift/spread)  mid->early    sd mid свежий / пул   отношение   чемпион early / mid / ours"]
    for r in rows:
        g1, g2 = r["gates"].get("early->mid"), r["gates"].get("mid->early")
        gs = lambda g: "-" if not g else "%s (%s)" % ("разрешено" if g["allowed"] else "запрещено", "-" if g.get("ratio") is None else "%.2f" % g["ratio"])   # noqa: E731
        c = r["champion"]
        L.append("  %-8s %3d/%3d/%3d        %-14s  %-33s %-21s %s / %s     %-9s   %s / %s / %s"
                 % (r["symbol"], r["n_early"], r["n_mid"], r["n"], _f(r["rho"], "%+.2f"), gs(g1), gs(g2), _f(r["sd_mid_fresh"]), _f(r["sd_mid_pool"]), _f(r["sd_ratio"], "x%.2f"),
                    _f(c["early"]), _f(c["mid"]), _f(c["ours"])))
    L.append("")
    L.append("  РАЗЛОЖЕНИЕ (rho между early и mid по половинам отношения; перенос несёт половина с rho выше 0.4):")
    for r in rows:
        L.append("  %-8s rho дохода %s, rho пола %s: переносится %s" % (r["symbol"], _f(r.get("rho_income"), "%+.2f"), _f(r.get("rho_floor"), "%+.2f"),
                                                                   carried_by(r.get("rho_income"), r.get("rho_floor"))))
    L.append("")
    L.append("ПРЕДСКАЗАНИЕ E1 (записано до прогонов): rho USDJPY не ниже 0.6, NZDCHF от 0.3 до 0.6, GBPCAD ниже 0.3; sd mid свежего набора не менее чем в 1.5 раза выше пула у не менее 2 пар из 3.")
    word = {True: "СБЫЛОСЬ", False: "ПРОМАХ", None: "НЕ СУДИТСЯ"}
    for sym in BANDS:
        r = next((x for x in rows if x["symbol"] == sym), None)
        lo, hi = BANDS[sym]
        band = ("не ниже %.1f" % lo) if hi == math.inf else (("ниже %.1f" % hi) if lo == -math.inf else "от %.1f до %.1f" % (lo, hi))
        L.append("  %-7s rho %s, названо %s: %s" % (sym, "-" if not r or r["rho"] is None else "%+.2f" % r["rho"], band, word[v["bands"].get(sym)]))
    L.append("  разброс: отношение sd mid не ниже %.1f у %d пар из %d судимых: %s" % (SD_RATIO, v["sd_pairs_hit"], v["sd_pairs_judged"],
                                                                        word[v["sd_claim"]] if v["sd_claim"] is not None else "НЕ СУДИТСЯ (нужны все три пары)"))
    L.append("УБИЙЦЫ: " + ("; ".join(v["kills"]) if v["kills"] else "не сработали (USDJPY rho не ниже %.1f или не судится; GBPCAD rho ниже %.1f или не судится)" % (KILL_USDJPY, KILL_GBPCAD)))
    for n in v["notes"]:
        L.append("  " + n)
    L += ["", "ЧИТАТЬ ТАК: rho - Spearman годового отношения между эпохами по кандидатам, у которых есть обе (чемпион и no-op не входят); ворота - мера scripts/rank_signal.py (rho больше 0.4 И drift/spread меньше 1.0), "
           "drift/spread считается на сырых значениях; sd - стандартное отклонение годового отношения по кандидатам эпохи mid. ГРАНИЦА КОРПУСА: три пары и одна лента Dukascopy на эпоху, ячейки пары зависимы, "
           "60 кандидатов на пару не отделяют rho 0.3 от 0.6 уверенно (дизайн F3)."]
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--pairs", default="")
    ap.add_argument("--write", default="")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if not a.pairs:
        ap.print_help()
        return 0
    import t509_rank_transfer as K
    rows = []
    for sym in [s.strip().upper() for s in a.pairs.split(",") if s.strip()]:
        fresh = K.metrics(sym, log=lambda m: None, source="fresh")
        try:
            pool = K.metrics(sym, log=lambda m: None)
        except (OSError, ValueError):
            pool = None
        rows.append(judge_pair(sym, fresh, pool))
    text = render(rows, verdicts(rows))
    print(text)
    if a.write:
        with io.open(a.write, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    return 0


def self_test() -> int:
    def table(early, mid, champ=None, n=0):
        t = {"f%d" % i: {"early": {"yearly": x}, "mid": {"yearly": y}} for i, (x, y) in enumerate(zip(early, mid))}
        if champ:
            t["champion"] = {"early": {"yearly": champ[0]}, "mid": {"yearly": champ[1]}}
        t["noop"] = {"early": {"yearly": 99.0}, "mid": {"yearly": -99.0}}
        return t
    up = [float(i) for i in range(10)]
    # a perfect order: rho 1, both gates read; the champion and the no-op never count; the sd is that of the candidates only
    r = judge_pair("USDJPY", table(up, [x * 2 for x in up], champ=(5.0, 5.0)), table(up, [x * 0.5 for x in up]))
    assert r["n"] == 10 and abs(r["rho"] - 1.0) < 1e-12 and "early->mid" in r["gates"], r
    assert abs(r["sd_mid_fresh"] - statistics.stdev([x * 2 for x in up])) < 1e-12 and abs(r["sd_ratio"] - 4.0) < 1e-9, r
    assert r["champion"]["early"] == 5.0 and r["champion"]["ours"] is None, r
    g1, g2 = r["gates"]["early->mid"], r["gates"]["mid->early"]                  # the two directions are read on THEIR selection half: x against 2x has drift/spread 0.9, 2x against x has 0.45
    assert g1["ratio"] == 0.9 and g1["allowed"] and g2["ratio"] == 0.45 and g2["allowed"], (g1, g2)
    # the halves: the income keeps the order and the floor reverses it -> the income alone carries the transfer
    ht = {"f%d" % i: {"early": {"yearly": x, "income": x, "floor": 10.0 + x}, "mid": {"yearly": x, "income": 2 * x, "floor": 100.0 - x}} for i, x in enumerate(up)}
    hr = judge_pair("USDJPY", ht, None)
    assert abs(hr["rho_income"] - 1.0) < 1e-12 and abs(hr["rho_floor"] + 1.0) < 1e-12 and carried_by(hr["rho_income"], hr["rho_floor"]) == "только доход", hr
    assert carried_by(0.9, 0.5) == "и доход, и пол" and carried_by(0.1, 0.5) == "только пол" and carried_by(0.4, 0.4) == "ни доход, ни пол" and carried_by(None, 0.9) == "не судится"
    ct = {"f%d" % i: {"early": {"income": float(i), "floor": 10.0 + i}, "mid": {"income": float(i), "floor": 10.0 + i}} for i in range(4)}
    ct["champion"] = {"early": {"income": 99.0, "floor": 99.0}, "mid": {"income": -99.0, "floor": -99.0}}
    cr = judge_pair("X", ct, None)
    assert abs(cr["rho_income"] - 1.0) < 1e-12 and abs(cr["rho_floor"] - 1.0) < 1e-12, cr                                           # the champion is never a candidate: 4 candidates, a perfect order
    assert judge_pair("X", {k: v for k, v in ct.items() if k in ("f0", "f1", "f2")}, None)["rho_income"] is None                   # three candidates are too few for a rank correlation
    assert "РАЗЛОЖЕНИЕ" in render([hr], verdicts([hr])) and "переносится только доход" in render([hr], verdicts([hr]))
    # a reversed order: rho -1, the band of USDJPY (>= 0.6) is missed and the KILL fires; a pair with fewer than 4 candidates is not judged
    rev = judge_pair("USDJPY", table(up, list(reversed(up))), None)
    few = judge_pair("NZDCHF", table(up[:3], up[:3]), None)
    assert abs(rev["rho"] + 1.0) < 1e-12 and rev["sd_ratio"] is None and few["rho"] is None and few["n"] == 3, (rev, few)
    v = verdicts([rev, few])
    assert v["bands"]["USDJPY"] is False and v["bands"]["NZDCHF"] is None and v["bands"]["GBPCAD"] is None and any("ОСТАНОВИТЬ ВСЁ" in k for k in v["kills"]) and v["notes"], v
    # the three bands: USDJPY 0.8 hits, NZDCHF 0.45 hits, GBPCAD 0.1 hits; the sd claim needs all three ratios and two of them at 1.5 or more
    def rho_row(sym, rho, ratio):
        return {"symbol": sym, "n": 20, "n_early": 20, "n_mid": 20, "rho": rho, "gates": {}, "sd_mid_fresh": ratio, "sd_mid_pool": 1.0, "sd_ratio": ratio,
                "champion": {"early": None, "mid": None, "ours": None}}
    ok = verdicts([rho_row("USDJPY", 0.8, 2.0), rho_row("NZDCHF", 0.45, 1.6), rho_row("GBPCAD", 0.1, 1.0)])
    assert ok["bands"] == {"USDJPY": True, "NZDCHF": True, "GBPCAD": True} and not ok["kills"] and ok["sd_claim"] is True and ok["sd_pairs_hit"] == 2, ok
    edge = verdicts([rho_row("USDJPY", 0.8, 1.5), rho_row("NZDCHF", 0.45, 1.5), rho_row("GBPCAD", 0.1, 1.0)])
    assert edge["sd_claim"] is True and edge["sd_pairs_hit"] == 2, edge                                                                           # exactly 1.5 counts ("at least 1.5 times")
    miss = verdicts([rho_row("USDJPY", 0.5, 1.0), rho_row("NZDCHF", 0.6, 1.0), rho_row("GBPCAD", 0.3, 1.0)])
    assert miss["bands"] == {"USDJPY": False, "NZDCHF": False, "GBPCAD": False} and miss["sd_claim"] is False and not miss["kills"], miss          # the edges: 0.6 is NOT in 0.3 .. 0.6, 0.3 is NOT below 0.3
    f7 = verdicts([rho_row("USDJPY", 0.7, 2.0), rho_row("GBPCAD", 0.4, 2.0)])
    assert any("F7 права" in k for k in f7["kills"]) and f7["sd_claim"] is None, f7                                                              # GBPCAD at 0.4 fires F7; two pairs cannot judge the sd claim
    low = verdicts([rho_row("USDJPY", 0.39, 2.0)])
    assert any("ОСТАНОВИТЬ ВСЁ" in k for k in low["kills"]), low
    border = verdicts([rho_row("USDJPY", 0.4, 2.0)])
    assert not border["kills"], border                                                                                                            # 0.4 itself is not below 0.4
    text = render([rho_row("USDJPY", 0.8, 2.0)], verdicts([rho_row("USDJPY", 0.8, 2.0)]))
    assert "СБЫЛОСЬ" in text and "+0.80" in text and "ЧИТАТЬ ТАК" in text and "x2.00" in text, text
    print("t528_judge_0b self-test: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
