# -*- coding: utf-8 -*-
"""T-573 JUDGE: the clean-start window W (2018-01-01..2022-05-01) of USDCAD and GBPCHF against our tape F4 (2022-06-01..2026-07-15) - does the order of the 100 fresh configs transfer, is GBPCHF alive on a window
without the SNB shock, and does a clean start lower the floor.

THE RULES BELOW WERE WRITTEN BEFORE THE FIRST CELL OF W EXISTED (07.10.2026, with the prediction predict_1007a of docs/tasks.yaml T-573 and its amendment progress_1007c); an edit after the first cell is a
new instrument, not a new reading. AMENDED ONCE, 07.10.2026 after an independent review and still before any W cell existed (docs/tasks.yaml T-573 progress_1007f): see AMENDMENT at the end of the rules.

TABLE. Per candidate (the 100 fresh configs of a pair, seed 1004; the champion and the empty patch are out) the metrics {yearly ratio of the liquidation income to the floor, income, floor, trades} on W (the
documents of scripts/t573_clean_start.py), on F4 (the stage-1 cache of our tape) and on the CUT of the stage-2 F3 documents to the dates of W ("F3c": the same configs in the continuous run, with the baskets
of the earlier years inherited). Money: the piggy bank, the yearly liquidation ratio, as in T-553.

1. VIABILITY (the debt of the E4 judge, FINDINGS T-553.1: GBPCHF had 2 profitable configs of 100 on the continuous F3): the number of candidates with income > 0 on W, the median yearly ratio on W.
   READING, written now: >= 20 of 100 profitable -> the pair is ALIVE on a window without the shock (the failure of F3 belonged to the window: the shock and the hangs it left); fewer -> the pair does not earn
   here whatever the start (a regime). For comparison the F1..F4 numbers of E4 are printed (USDCAD 48/92/70/76, GBPCHF 27/75/2/28 of 100) and the same count on the F3 cut (context, not part of the reading).
2. RANK TRANSFER W <-> F4, by rank_signal on the robust z of each period, ON THE SET THE SELECTION IS MADE FROM (the survivors of the gate of the selection period; also printed for all candidates):
   permitted iff rho > 0.4 AND drift/spread < 1.0 (the project's rule). Both directions; the yearly ratio, the income and the floor.
3. CELLS = pair x direction (W -> F4 is MAIN, F4 -> W is the flip). The gate on the selection period: income > 0 and floor <= 3 x the median floor of ALL candidates in that period; fewer than 8 survivors ->
   NOT JUDGED (named). The pick = the largest yearly ratio on the selection period among the survivors (with ONE selection period the campaign rule K orders by the same number, so it is no separate opponent);
   the top 10 by the same number are reported. Judged on the OTHER period: the pick's yearly ratio against R1 (the mean of the survivors on that period; equal is not a win), its standing among the survivors
   (ratio, income, floor), the mean of the top 10 against R1, the trades of the pick against the median of the set (a trades column in every table). EXACT NULL R2: the Poisson-binomial over the judged cells of
   p_win (the share of survivors above R1: the chance of a RANDOM pick to win the cell).
4. FLOOR OF A CLEAN START: per pair the share of candidates whose floor on F3c is >= 1.5 x their floor on W (the inherited baskets raise the floor), the median ratio, and the paired count (floor on W lower,
   equal, higher).
5. PREDICTION predict_1007a: (P1) the ranking W -> F4 of the yearly ratio is NOT permitted for any judged pair; (P2) the rho of the FLOORS (z) W -> F4 over ALL candidates of the pool is >= 0.4 for every pair;
   (P3) the pick beats R1 in at most half of the judged cells (rounded down) and in the main cell W -> F4 for NO pair; (P4) the share of item 4 is >= 60% for every pair; (P5) the cells of a pair take 3.0 to 4.2
   hours at two workers (the sum of the documents' engine seconds / 2). KILLER: P1 and P3 both confirmed - the history adds nothing to the average, nothing is deployed, the champions stay, the result is
   published as negative. Every item is three-valued: HIT, MISS, NOT JUDGED (nothing to judge: no judged cell, no figure); lack of data is never a MISS.
AMENDMENT (07.10, before any W cell; progress_1007f of T-573): (a) P2 is scored on ALL candidates of the pool - the stage-1 convention the prediction rests on, a stable n; the floor rho on the gate survivors
   is printed beside it (with 10-25 survivors it is a range-restricted coin flip near the 0.4 line); (b) P4 is scored per pair and the pooled share is printed beside it; (c) P1 keeps the yearly ratio (the
   'annual income' of the registry is the income/floor ratio of T-547) and prints the income and floor verdicts as information; (d) a report is COMPLETE only when W, F4 and F3c hold every candidate of every
   pair, every W document carries the window of W and the code identity of the run equals the one the mini-run vouched for; otherwise it is printed as PARTIAL, no verdict is given and no file is written;
   (e) the viability count reads the W column only; (f) the file is written only for BOTH pairs (a subset is printed, never kept); (g) the exit code is 3 for an incomplete or unconfirmed count.
LIMITS (named, not caveats): two pairs and one window of 4.3 years are two independent checks of a rank transfer, not a law; our tape is the judging period of the whole campaign; the 100 configs are one
random draw of one search space; the cells of a pair are dependent (one tape per period); W and the F3 cut are history runs on Dukascopy ticks (their own spread, no book pad), F4 comes from the farm cards on the
Robo tape WITH the book pad, so the provider and the cost world are mixed with the period (as in E4). Replacing a champion needs the operator's word.

    python -X utf8 scripts/t573_judge.py --status            # cells of W, F4, F3c per pair, read-only
    python -X utf8 scripts/t573_judge.py --run [--pairs A,B] [--no-write]   # judge and print; the file docs/reports/T573_clean_start_judge.txt only for a COMPLETE count of both pairs
    python -X utf8 scripts/t573_judge.py --self-test
"""
from __future__ import annotations

import argparse
import math
import os
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t553_judge_e4 as J                                                                      # noqa: E402
import t573_clean_start as C                                                                   # noqa: E402

PAIRS = C.PAIRS
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T573_clean_start_judge.txt")
PERIODS = ("W", "F4")
COLUMNS = ("W", "F4", "F3c")
MIN_SET = 8
GATE_FLOOR_X = 3.0
ALIVE_MIN = 20                  # reading of item 1: this many profitable configs of 100 on W
FLOOR_RATIO = 1.5               # item 4
FLOOR_SHARE = 0.60              # item 4
FLOOR_RHO_MIN = 0.4             # P2
HOURS_LO, HOURS_HI = 3.0, 4.2   # P5
TOP_K = 10
E4_PROFITABLE = {"USDCAD": (48, 92, 70, 76), "GBPCHF": (27, 75, 2, 28)}      # F1..F4 of the E4 judge, for the printed comparison
VERDICT = {True: "СБЫЛОСЬ", False: "ПРОМАХ", None: "НЕ СУДИТСЯ"}
WHY_TEXT = {"partial": "счёт неполный", "window": "окно документа не равно W", "code": "код правился после мини-прогона или мини-прогона не было", "pairs": "не обе пары"}


# ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
# the data
# ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
def doc_extras(doc: dict) -> dict:
    """What the clean-start check needs from a W document: its window and the EARLIEST opening of a cycle (cycles_raw is not sorted by opening time)."""
    opens = [str(c.get("open_time")) for c in (doc.get("cycles_raw") or []) if isinstance(c, dict) and c.get("open_time")]
    return {"window": list(doc.get("window") or []), "first_open": min(opens) if opens else None}


def window_cells(sym: str, names: list, log=print) -> dict:
    """{name: {'W': metric, 'F3c': metric}} from the documents (a cache of our own, logs/t573_clean/metrics_<SYM>.json): W as the driver's documents (with the window and the first opening of the document),
    F3c the F3 documents of stage 2 cut to the dates of W."""
    import io
    import json
    T = C.register()
    T9 = C.S._t9()
    path = os.path.join(C.STORE, "metrics_%s.json" % sym)
    try:
        with io.open(path, encoding="utf-8") as f:
            d = json.load(f)
        cells = d["cells"] if d.get("v") == T9.METRIC_V else {}
    except (OSError, ValueError, KeyError):
        cells = {}

    def save():
        os.makedirs(C.STORE, exist_ok=True)
        tmp = "%s.tmp%d" % (path, os.getpid())                  # one name per process: a status run beside the judge must not share a half-written file
        with io.open(tmp, "w", encoding="utf-8") as f:
            json.dump({"v": T9.METRIC_V, "cells": cells}, f)
        os.replace(tmp, path)
    a, b = T._ep(C.WINDOW[0]), T._ep(C.WINDOW[1])

    def compute(p, tag):
        doc = T9._load_gz(p)
        m = T9._metric(doc, a, b)
        return dict(m, **doc_extras(doc)) if (tag == "W" and isinstance(m, dict)) else m
    out = {}
    for nm in names:
        for fold, tag in (("W", "W"), ("F3", "F3c")):
            p = C.S.doc_path(sym, fold, nm)
            if not os.path.exists(p):
                continue
            m = T9.cached_cell(cells, "%s|%s|%d|%d" % (nm, tag, a, b), p, lambda p=p, tag=tag: compute(p, tag), save)
            if m:
                out.setdefault(nm, {})[tag] = m
    return out


def collect(pairs=PAIRS, log=print) -> dict:
    """{pair: {name: {'W', 'F3c', 'F4'}}}: W and F3c from the documents, F4 from the stage-1 cache of our tape."""
    tabs = {}
    for sym in pairs:
        names = C.S.candidate_names(sym)
        merged = {}
        for nm, v in window_cells(sym, names, log).items():
            merged.setdefault(nm, {}).update(v)
        for nm, v in J.stage1_cells(sym).items():
            if nm in names and "F4" in v:
                merged.setdefault(nm, {})["F4"] = v["F4"]
        tabs[sym] = merged
    return tabs


def pool(tab: dict) -> list:
    """The candidates with finite income, floor and ratio on BOTH W and F4."""
    return sorted(nm for nm, v in tab.items() if nm not in J.EXCLUDE and all(J._entry_ok(v.get(f)) for f in PERIODS))


def n_cells(tab: dict, key: str) -> int:
    """How many candidates of a pair have a finite cell in the column `key` (the champion and the empty patch have none of their own)."""
    return sum(1 for nm, v in tab.items() if nm not in J.EXCLUDE and J._entry_ok(v.get(key)))


def clean_check(tab: dict) -> dict:
    """The clean-start facts of the W documents of a pair: how many W cells there are, how many carry the window of W, how many opened their EARLIEST cycle in the first week of it."""
    w = [v["W"] for nm, v in tab.items() if nm not in J.EXCLUDE and J._entry_ok(v.get("W"))]
    return {"n": len(w), "window_ok": sum(1 for m in w if list(m.get("window") or []) == list(C.WINDOW)),
            "first_week": sum(1 for m in w if m.get("first_open") and C.WINDOW[0] <= str(m["first_open"])[:10] <= C.FIRST_WEEK_END)}


def is_partial(tabs: dict, expected: dict | None) -> bool:
    """True while the count is not finished: some pair has fewer cells than candidates in W, in F4 or in F3c. Without `expected` nothing is known, and the count is taken as complete."""
    return bool(expected) and any(n_cells(tab, k) < expected.get(sym, 0) for sym, tab in tabs.items() for k in COLUMNS)


def problems(tabs: dict, expected: dict | None = None, code_ok: bool | None = None) -> list:
    """Why the verdicts are not given, in order: 'partial' (cells missing), 'window' (a W document that does not carry the window of W), 'code' (the code identity of the run is not the mini-run's).
    `code_ok` None means not checked (a library call, a test): no problem is made up."""
    out = []
    if is_partial(tabs, expected):
        out.append("partial")
    if any(clean_check(tab)["window_ok"] < clean_check(tab)["n"] for tab in tabs.values()):
        out.append("window")
    if code_ok is False:
        out.append("code")
    return out


# ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
# the instruments
# ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
def _med(values):
    """The median of the finite numbers among `values`, None when there is none."""
    xs = [x for x in values if isinstance(x, (int, float)) and math.isfinite(x)]
    return statistics.median(xs) if xs else None


def viability(tab: dict) -> dict:
    """The profitable share on W (the reading of item 1, from the W column ONLY) and, for context, the same count on the F3 cut (the continuous run with the inherited baskets; it does not enter the
    reading) with the paired count by configuration."""
    cut = {nm: v for nm, v in tab.items() if nm not in J.EXCLUDE}
    w = [v["W"] for v in cut.values() if J._entry_ok(v.get("W"))]
    f3 = [v["F3c"] for v in cut.values() if J._entry_ok(v.get("F3c"))]
    n_pos = sum(1 for m in w if m["income"] > 0)
    both = [v for v in cut.values() if J._entry_ok(v.get("W")) and J._entry_ok(v.get("F3c"))]
    pw = [v["W"]["income"] > 0 for v in both]
    pf = [v["F3c"]["income"] > 0 for v in both]
    paired = {"both": sum(1 for x, y in zip(pw, pf) if x and y), "w_only": sum(1 for x, y in zip(pw, pf) if x and not y),
              "f3c_only": sum(1 for x, y in zip(pw, pf) if y and not x), "neither": sum(1 for x, y in zip(pw, pf) if not x and not y)}
    return {"n": len(w), "profitable": n_pos, "median_yearly": _med(m["yearly"] for m in w), "median_trades": _med(m.get("trades") for m in w), "alive": n_pos >= ALIVE_MIN,
            "f3c_n": len(f3), "f3c_profitable": sum(1 for m in f3 if m["income"] > 0), "f3c_median_trades": _med(m.get("trades") for m in f3), "paired": paired}


def _z(vals: list):
    import t509_rank_transfer as T9
    return T9._z(vals)


def transfer(tab: dict, names: list, sel: str, held: str) -> dict:
    """rank_signal of the robust z of the yearly ratio, the income and the floor between the selection period and the judging period over `names` (None where a period has no spread)."""
    import rank_signal as RS
    out = {}
    for key in ("yearly", "income", "floor"):
        a, b = _z([tab[nm][sel][key] for nm in names]), _z([tab[nm][held][key] for nm in names])
        out[key] = RS.signal(list(a), list(b), "%s %s->%s" % (key, sel, held)) if a is not None and b is not None else {"name": key, "allowed": False, "verdict": "нулевой разброс", "rho": None}
    return out


def cell(tab: dict, names: list, sel: str, held: str) -> dict:
    """One cell: the gate on `sel`, the pick (the largest yearly ratio on `sel`), its judgement on `held`, the top 10, R1, the pre-check on the survivors."""
    med = statistics.median([tab[nm][sel]["floor"] for nm in names])
    surv = [nm for nm in names if tab[nm][sel]["income"] > 0 and tab[nm][sel]["floor"] <= GATE_FLOOR_X * med]
    row = {"sel": sel, "held": held, "n": len(names), "n_gate": len(surv)}
    if len(surv) < MIN_SET:
        row["skip"] = "после ворот %d кандидатов, меньше %d" % (len(surv), MIN_SET)
        return row
    order = sorted(surv, key=lambda nm: (-tab[nm][sel]["yearly"], nm))                                  # rank:ok - the pick IS the selection; transfer() measures whether the ranking of the cell is permitted
    pick, top = order[0], order[:TOP_K]
    held_y = [tab[nm][held]["yearly"] for nm in surv]
    row["pick"] = pick
    row["r1_mean"] = sum(held_y) / float(len(held_y))
    row["p_win"] = sum(1 for y in held_y if y > row["r1_mean"] + 1e-12) / float(len(held_y))
    row["judge"] = J.judge_pick(tab, surv, held, pick)
    row["top_mean"] = sum(tab[nm][held]["yearly"] for nm in top) / float(len(top))
    row["transfer_surv"] = transfer(tab, surv, sel, held)
    row["transfer_all"] = transfer(tab, names, sel, held)
    return row


def cells_of(tabs: dict) -> list:
    out = []
    for sym, tab in tabs.items():
        names = pool(tab)
        if len(names) < MIN_SET:
            out.append({"leg": sym, "sel": "-", "held": "-", "skip": "полных кандидатов %d, меньше %d" % (len(names), MIN_SET)})
            continue
        for sel, held in (("W", "F4"), ("F4", "W")):
            row = cell(tab, names, sel, held)
            row["leg"] = sym
            out.append(row)
    return out


def judged(cells: list) -> list:
    return [c for c in cells if "pick" in c]


def wins(cells: list) -> int:
    return sum(1 for c in judged(cells) if c["judge"]["yearly"] > c["r1_mean"] + 1e-12)


def floor_pairs(tab: dict) -> list:
    """[(F3c floor, W floor)] of the candidates that have both cells and a positive W floor."""
    return [(tab[nm]["F3c"]["floor"], tab[nm]["W"]["floor"]) for nm in tab
            if nm not in J.EXCLUDE and J._entry_ok(tab[nm].get("F3c")) and J._entry_ok(tab[nm].get("W")) and tab[nm]["W"]["floor"] > 0]


def share_of(rows: list) -> dict:
    """Item 4 over (F3c floor, W floor) rows: the share of ratios >= 1.5, the median ratio, and the paired count (the floor on W lower / equal / higher than on F3c)."""
    if not rows:
        return {"n": 0, "share": None, "median_ratio": None, "lower": 0, "equal": 0, "higher": 0}
    rat = [a / b for a, b in rows]
    return {"n": len(rat), "share": sum(1 for r in rat if r >= FLOOR_RATIO) / float(len(rat)), "median_ratio": statistics.median(rat),
            "lower": sum(1 for a, b in rows if b < a), "equal": sum(1 for a, b in rows if b == a), "higher": sum(1 for a, b in rows if b > a)}


def floor_share(tab: dict) -> dict:
    return share_of(floor_pairs(tab))


def floor_rho_all(tab: dict):
    """rank_signal rho of the floor W -> F4 over ALL candidates of the pool (the stage-1 convention of P2); None when the pool is smaller than MIN_SET or a period has no spread."""
    names = pool(tab)
    if len(names) < MIN_SET:
        return None
    return transfer(tab, names, "W", "F4")["floor"].get("rho")


def seconds_hours(sym: str, workers: int = 2):
    """P5: the sum of the W documents' engine seconds / workers, in hours (None when no document has seconds); engine seconds leave out the bars, the signing and the dump, so the wall time is somewhat longer."""
    import t509_rank_transfer as T9
    tot, n = 0.0, 0
    for nm in C.S.candidate_names(sym):
        p = C.S.doc_path(sym, "W", nm)
        if os.path.exists(p):
            s = T9._load_gz(p).get("seconds")
            if isinstance(s, (int, float)):
                tot, n = tot + s, n + 1
    return (tot / workers / 3600.0) if n else None


def _rho(sig: dict) -> str:
    return ("%+.2f" % sig["rho"]) if sig.get("rho") is not None else "-"


def _flag(sig: dict) -> str:
    return "ранг разрешён" if sig.get("allowed") else "ранг не разрешён"


def _dash(x) -> str:
    return "-" if x is None else str(x)


def score(tabs: dict, cells: list, hours: dict | None = None) -> dict:
    """The prediction predict_1007a against the numbers; every item is (label, True | False | None, numbers) - None is NOT JUDGED (nothing to judge), never a miss for lack of data."""
    cs = judged(cells)
    legs = sorted({c["leg"] for c in cs})
    items = []
    main = [c for c in cs if c["sel"] == "W"]
    p1 = all(not c["transfer_surv"]["yearly"]["allowed"] for c in main) if main else None
    items.append(("(P1) ранг W -> F4 по годовому отношению дохода к полу не разрешён ни у одной судимой пары", p1,
                  "; ".join("%s: годовое отношение %s %s, доход %s %s, пол %s %s" % (
                      c["leg"], _rho(c["transfer_surv"]["yearly"]), _flag(c["transfer_surv"]["yearly"]), _rho(c["transfer_surv"]["income"]), _flag(c["transfer_surv"]["income"]),
                      _rho(c["transfer_surv"]["floor"]), _flag(c["transfer_surv"]["floor"])) for c in main) or "нет судимых ячеек"))
    f_all = {sym: floor_rho_all(tab) for sym, tab in tabs.items()}
    f_known = {sym: r for sym, r in f_all.items() if r is not None}
    surv_floor = {c["leg"]: c["transfer_surv"]["floor"].get("rho") for c in main}
    p2 = all(r >= FLOOR_RHO_MIN for r in f_known.values()) if f_known else None
    items.append(("(P2) rho порядка по ПОЛУ W -> F4 на ВСЕХ кандидатах пула не ниже %.1f у каждой пары" % FLOOR_RHO_MIN, p2,
                  "; ".join("%s rho %+.2f на всех, на прошедших ворота %s" % (sym, r, ("%+.2f" % surv_floor[sym]) if surv_floor.get(sym) is not None else "-") for sym, r in f_known.items()) or "нет данных"))
    w_all, w_main = wins(cs), sum(1 for c in main if c["judge"]["yearly"] > c["r1_mean"] + 1e-12)
    half = len(cs) // 2
    p3 = (w_all <= half and w_main == 0) if cs else None
    items.append(("(P3) выбор бьёт R1 не более чем в %d из %d судимых ячеек и в главной ячейке W -> F4 ни у одной пары" % (half, len(cs)), p3, "всего %d, в главных %d" % (w_all, w_main)))
    shares = {sym: floor_share(tab) for sym, tab in tabs.items()}
    known = {sym: s for sym, s in shares.items() if s["share"] is not None}
    p4 = all(s["share"] >= FLOOR_SHARE for s in known.values()) if known else None
    pooled = share_of([r for tab in tabs.values() for r in floor_pairs(tab)])
    items.append(("(P4) пол той же настройки на F3c не ниже 1.5 x её пола на W не менее чем у 60% настроек у каждой пары", p4,
                  "; ".join("%s %s (медиана отношения %s)" % (sym, ("%.0f%%" % (100 * s["share"])) if s["share"] is not None else "-", ("%.2f" % s["median_ratio"]) if s["median_ratio"] is not None else "-")
                            for sym, s in shares.items()) + "; обе пары вместе %s" % (("%.0f%%" % (100 * pooled["share"])) if pooled["share"] is not None else "-")))
    hrs = hours or {}
    p5 = None if (not hrs or any(h is None for h in hrs.values())) else all(HOURS_LO <= h <= HOURS_HI for h in hrs.values())
    items.append(("(P5) счёт W: от %.1f до %.1f ч на пару при двух рабочих (секунды движка)" % (HOURS_LO, HOURS_HI), p5, "; ".join("%s %s" % (s, ("%.1f ч" % h) if h is not None else "-") for s, h in hrs.items()) or "нет документов"))
    p_null = J.pb_tail([c["p_win"] for c in cs], w_all) if cs else None
    killed = False if (p1 is False or p3 is False) else (None if (p1 is None or p3 is None) else True)
    return {"items": items, "killed": killed, "legs": legs, "wins": w_all, "wins_main": w_main, "n_cells": len(cs), "p_null": p_null, "shares": shares, "pooled": pooled, "floor_rho": f_all}


# ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
# the report
# ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
def reading_of(v: dict, ref) -> str:
    """The reading of item 1 in words: the threshold decides; the explanations only say which failure of F3 the window explains and whether a clean start helped at all."""
    if v["alive"]:
        return "ЖИВА без шока (порог %d)%s" % (ALIVE_MIN, " - провал F3 принадлежал окну" if (ref and ref[2] < ALIVE_MIN) else "")
    more = (" (на W прибыльных больше, чем на срезе F3: %d против %d; чистый старт часть провала снял, порога не хватило)" % (v["profitable"], v["f3c_profitable"])) if (v["f3c_n"] and v["profitable"] > v["f3c_profitable"]) else ""
    return "НЕ ЖИВА и без шока (порог %d): режим%s" % (ALIVE_MIN, more)


def render(tabs: dict, cells: list, sc: dict, hours: dict, expected: dict | None = None, code_ok: bool | None = None) -> str:
    import provenance
    probs = problems(tabs, expected, code_ok)
    blocked = bool(probs)
    L = ["T-573 СУД: ЧИСТЫЙ СТАРТ %s..%s ПРОТИВ НАШЕЙ ЛЕНТЫ F4, ПЕРЕНОС ПОРЯДКА, ЖИВОСТЬ GBPCHF, ПОЛ ЧИСТОГО СТАРТА" % C.WINDOW,
         provenance.stamp(profile="документы scripts/t573_clean_start.py (logs/t485_hist/pool) через кэш logs/t573_clean для W и среза F3 (F3c), кэш метрик этапа 1 для F4; 100 свежих настроек пары (сид 1004), чемпион и пустая правка не входят; "
                                  "деньги - копилка, годовое ликвидационное отношение дохода к полу",
                          units={"пар": len(tabs), "судимых ячеек": len(judged(cells))}, window="W %s..%s; F4 2022-06-01..2026-07-15" % C.WINDOW, source="scripts/t573_judge.py --run"), ""]
    if "partial" in probs:
        L.append("ЧАСТИЧНЫЙ ОТЧЁТ: счёт неполный (%s). Чтения ниже ПРЕДВАРИТЕЛЬНЫЕ, предсказание не судится, файл отчёта не пишется." % "; ".join(
            "%s: %s" % (sym, ", ".join("%s %d из %d" % (k, n_cells(tab, k), expected.get(sym, 0)) for k in COLUMNS)) for sym, tab in tabs.items()))
    if "window" in probs:
        L.append("ОКНО ДОКУМЕНТА НЕ РАВНО W (%s): это не тот счёт, который судится; вердикты не даются, файл отчёта не пишется." % ", ".join(
            "%s %d из %d" % (sym, clean_check(tab)["window_ok"], clean_check(tab)["n"]) for sym, tab in tabs.items()))
    if "code" in probs:
        L.append("КОД ПРАВИЛСЯ ПОСЛЕ МИНИ-ПРОГОНА ИЛИ МИНИ-ПРОГОНА НЕ БЫЛО (python -X utf8 scripts/t573_clean_start.py --check-mini): происхождение счёта не подтверждено, вердикты не даются, файл отчёта не пишется.")
    if probs:
        L.append("")
    L.append("ПРАВИЛА записаны в шапке прибора до первой ячейки W (ворота, один период выбора, нуль R2, предсказание predict_1007a с поправками progress_1007c и progress_1007f).")
    L.append("")
    L.append("1. ЖИВОСТЬ НА W (долг суда E4: у GBPCHF на непрерывном F3 прибыльны 2 настройки из 100)")
    for sym, tab in tabs.items():
        v = viability(tab)
        ref = E4_PROFITABLE.get(sym)
        reading = "НЕ СУДИТСЯ (см. выше: отчёт не полный или происхождение счёта не подтверждено)" if blocked else reading_of(v, ref)
        L.append("   %-7s кандидатов с W %3d, прибыльны на W %3d, медиана годового отношения %s, сделок в медиане %s; чтение: %s%s" % (
            sym, v["n"], v["profitable"], ("%.2f" % v["median_yearly"]) if v["median_yearly"] is not None else "-", _dash(v["median_trades"]), reading,
            ("; для сравнения F1..F4 суда E4: %s из 100" % "/".join(str(x) for x in ref)) if ref else ""))
        if v["f3c_n"]:
            pr = v["paired"]
            L.append("           тот же срез НЕПРЕРЫВНОГО F3 (унаследованные корзины; в чтение не входит): прибыльны %d из %d, сделок в медиане %s; парно по настройкам: прибыльны на обоих %d, только на W %d, только на срезе F3 %d, ни там ни там %d" % (
                v["f3c_profitable"], v["f3c_n"], _dash(v["f3c_median_trades"]), pr["both"], pr["w_only"], pr["f3c_only"], pr["neither"]))
        cl = clean_check(tab)
        L.append("           чистый старт по документам W: окно равно W у %d из %d, самый ранний цикл в первую неделю (%s..%s) у %d из %d" % (cl["window_ok"], cl["n"], C.WINDOW[0], C.FIRST_WEEK_END, cl["first_week"], cl["n"]))
    L.append("")
    L.append("2. ЯЧЕЙКИ (пара, период выбора -> судящий; прошло ворота; rank_signal по прошедшим ворота: rho и разрешён ли ранг для годового отношения / дохода / пола; пик: годовое отношение на судящем (R1 среднее прошедших ворота), положение пика по отношению / доходу / полу; сделки к набору; среднее верхних 10)")
    for c in cells:
        if "pick" not in c:
            L.append("   %-7s %s -> %s  НЕ СУДИТСЯ: %s" % (c["leg"], c["sel"], c["held"], c["skip"]))
            continue
        ts, j = c["transfer_surv"], c["judge"]
        L.append("   %-7s %s -> %s  ворота %3d из %3d  годовое отношение %s %s / доход %s %s / пол %s %s  | пик %s: %.2f (R1 %.2f), положение %.2f / %.2f / %.2f, сделок %sx, верхние %d: %.2f" % (
            c["leg"], c["sel"], c["held"], c["n_gate"], c["n"], _rho(ts["yearly"]), _flag(ts["yearly"]), _rho(ts["income"]), _flag(ts["income"]), _rho(ts["floor"]), _flag(ts["floor"]), c["pick"], j["yearly"], c["r1_mean"],
            j["s_yearly"], j["s_income"], j["s_floor"], ("%.1f" % j["trades_ratio"]) if j["trades_ratio"] is not None else "-", TOP_K, c["top_mean"]))
        ta = c["transfer_all"]
        L.append("           по ВСЕМ кандидатам пула: rho годового отношения %s, дохода %s, пола %s; drift/spread годового отношения %s" % (_rho(ta["yearly"]), _rho(ta["income"]), _rho(ta["floor"]), _dash(ta["yearly"].get("ratio"))))
    L.append("")
    L.append("3. ПОЛ ЧИСТОГО СТАРТА: доля настроек, у которых пол на срезе F3 не ниже 1.5 x пол на W (унаследованные корзины поднимают пол), и парный счёт по настройкам")
    for sym, s in sc["shares"].items():
        L.append("   %-7s настроек %s, доля %s, медиана отношения %s; парно: пол на W ниже у %d, равен у %d, выше у %d" % (
            sym, s["n"], ("%.0f%%" % (100 * s["share"])) if s["share"] is not None else "-", ("%.2f" % s["median_ratio"]) if s["median_ratio"] is not None else "-", s["lower"], s["equal"], s["higher"]))
    po = sc["pooled"]
    L.append("   обе пары вместе: настроек %s, доля %s" % (po["n"], ("%.0f%%" % (100 * po["share"])) if po["share"] is not None else "-"))
    L.append("")
    L.append("4. ПРЕДСКАЗАНИЕ predict_1007a (записано до счёта, поправки progress_1007c и progress_1007f до первой ячейки) ПРОТИВ ЧИСЕЛ")
    if blocked:
        L.append("   НЕ СУДИТСЯ: предсказание судится только на полном счёте обеих пар с подтверждённым происхождением (на неполных данных пункты P1-P5 и убийца дали бы ложные вердикты)")
    else:
        for what, ok, num in sc["items"]:
            L.append("   %s - %s (%s)" % (what, VERDICT[ok], num))
        if sc["n_cells"]:
            L.append("   выигрышей против R1: %d из %d судимых ячеек (главных %d); точный нуль R2: вероятность не менее %d выигрышей у случайного выбора p = %.3f" % (sc["wins"], sc["n_cells"], sc["wins_main"], sc["wins"], sc["p_null"]))
        k = sc["killed"]
        L.append("   УБИЙЦА (P1 и P3 оба): %s" % (
            "СРАБОТАЛ по правилу, записанному до счёта: выбор по истории ничего не внедряется, чемпионы остаются, результат публикуется как отрицательный; P3 слабый критерий (случайный выбор проходит его нередко), читать вместе с точным p выше" if k
            else ("НЕ СУДИТСЯ (P1 или P3 не судится)" if k is None else "не сработал")))
    L.append("")
    L.append("ГРАНИЦА КОРПУСА: две пары и одно окно 4.3 года - две независимые проверки переноса порядка, не закон; наша лента - судящий период всей кампании; 100 настроек - один случайный набор одного пространства; ячейки пары зависимы; "
             "W и срез F3 посчитаны на тиках Dukascopy (свой спред, без надбавки книги), F4 - карточки фермы на ленте Робо С надбавкой книги: провайдер и мир издержек смешаны с периодом (как в суде E4); P5 меряет секунды движка, часы стены немного больше. "
             "Замена чемпиона без слова оператора не делается.")
    return "\n".join(L) + "\n"


def run(pairs=PAIRS, write: bool = True, log=print) -> tuple:
    """(report text, written, why): the file is written only for a COMPLETE count of BOTH pairs whose documents carry the window of W and whose code is the mini-run's; otherwise the report is printed and never
    kept (a stale partial file read later as the verdict is the failure to avoid). `why` is None, 'partial', 'window', 'code' or 'pairs'."""
    C.register()
    tabs = collect(pairs, log)
    expected = {sym: len(C.S.candidate_names(sym)) for sym in pairs}
    code_ok = C.S.check_mini(store=C.STORE, log=lambda s: None) == 0
    cs = cells_of(tabs)
    hours = {sym: seconds_hours(sym) for sym in pairs}
    sc = score(tabs, cs, hours)
    text = render(tabs, cs, sc, hours, expected, code_ok)
    probs = problems(tabs, expected, code_ok)
    why = probs[0] if probs else ("pairs" if tuple(pairs) != tuple(PAIRS) else None)
    written = bool(write) and why is None
    if written:
        os.makedirs(os.path.dirname(OUT_TXT), exist_ok=True)
        with open(OUT_TXT, "w", encoding="utf-8") as f:
            f.write(text)
    return text, written, why


def status(pairs=PAIRS) -> str:
    C.register()
    L = ["T-573 СУД: сколько ячеек каждого периода у пар (прочитано, ничего не посчитано заново, кроме метрик документов через свой кэш)"]
    for sym, tab in collect(pairs).items():
        names = C.S.candidate_names(sym)
        L.append("  %-7s кандидатов %d: W %d, F3c %d, F4 %d; полных (W и F4) %d" % (sym, len(names), *(sum(1 for nm in names if J._entry_ok(tab.get(nm, {}).get(f))) for f in ("W", "F3c", "F4")), len(pool(tab))))
    return "\n".join(L)


# ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
# self-test
# ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
W_EXTRA = {"window": list(C.WINDOW), "first_open": "2018-01-02T09:00:00"}


def _synthetic(rnd, n=40, signal=1.0, shift=0.0, floor_k=1.0, floor_transfer=True):
    """A pair with n candidates on W, F4 and F3c: a hidden quality drives the yearly ratio on W and F4 with weight `signal` (plus noise); `shift` adds to every ratio on W (a window where everything earns);
    F3c has the floor of W multiplied by `floor_k` (inherited baskets); with floor_transfer False the floor of F4 is drawn again (the order of the floors does not carry over). W carries the window facts."""
    tab = {}
    for i in range(n):
        q = rnd.gauss(0.0, 1.0)
        risk = rnd.uniform(0.5, 1.5)
        e = {}
        for k, f in enumerate(("W", "F4")):
            y = 0.3 + shift * (1 if f == "W" else 0) + 0.1 * signal * q + 0.1 * rnd.gauss(0.0, 1.0)
            floor = 1000.0 * (risk if (floor_transfer or k == 0) else rnd.uniform(0.5, 1.5)) * (1.0 + 0.3 * k)
            e[f] = {"yearly": y, "income": y * floor, "floor": floor, "trades": 100 + i}
        e["F3c"] = dict(e["W"], floor=e["W"]["floor"] * floor_k)
        e["W"] = dict(e["W"], **W_EXTRA)
        tab["f_%02d" % i] = e
    tab["champion"] = {f: {"yearly": 0.5, "income": 500.0, "floor": 1000.0, "trades": 50} for f in ("W", "F4", "F3c")}
    return tab


def _hand(w_yearly, f4_yearly, floor=100.0, income=10.0, f4_floor=None, f3_floor=None):
    """Candidates c1.. with the given yearly ratios on W and on F4, a positive income and floors (a number, or a list per candidate; F4 and F3c default to the W floor): the numbers of a cell can be worked
    out by hand. F3c repeats the W ratios."""
    n = len(w_yearly)
    per = lambda x: list(x) if isinstance(x, (list, tuple)) else [x] * n                          # noqa: E731
    fl, inc = per(floor), per(income)
    f4f = per(f4_floor) if f4_floor is not None else fl
    f3f = per(f3_floor) if f3_floor is not None else fl
    return {"c%d" % (i + 1): {"W": dict({"yearly": w_yearly[i], "income": inc[i], "floor": fl[i], "trades": 10}, **W_EXTRA), "F4": {"yearly": f4_yearly[i], "income": inc[i], "floor": f4f[i], "trades": 10},
                              "F3c": {"yearly": w_yearly[i], "income": inc[i], "floor": f3f[i], "trades": 10}} for i in range(n)}


def self_test() -> int:
    import contextlib
    import gzip
    import io
    import json
    import random
    import re
    import tempfile
    n = [0]
    bad = []

    def check(cond, what):
        n[0] += 1
        if not cond:
            bad.append(what)
    close = lambda x, y: x is not None and abs(x - y) < 1e-9                                       # noqa: E731

    def word(sc, key):
        return {w.split(" ")[0]: ok for w, ok, _ in sc["items"]}[key]
    t_sig = _synthetic(random.Random(7), signal=3.0, floor_k=2.0)
    t_noise = _synthetic(random.Random(8), signal=0.0, floor_transfer=False)
    names = pool(t_sig)
    check("champion" not in names and len(names) == 40, "champion is out of the pool and every candidate is in")
    check((ALIVE_MIN, FLOOR_RATIO, FLOOR_SHARE, FLOOR_RHO_MIN, HOURS_LO, HOURS_HI, MIN_SET, GATE_FLOOR_X, TOP_K) == (20, 1.5, 0.60, 0.4, 3.0, 4.2, 8, 3.0, 10), "the pre-registered numbers are the ones of the task")

    # 1. viability: the reading is the threshold of the rules, exactly, from the W column alone
    def alive_world(k):
        return {"c%d" % i: {f: dict({"yearly": 0.1 if i < k else -0.1, "income": 10.0 if i < k else -10.0, "floor": 100.0, "trades": 1}, **(W_EXTRA if f == "W" else {})) for f in ("W", "F4")} for i in range(40)}
    check(viability(alive_world(20))["alive"] is True and viability(alive_world(19))["alive"] is False, "viability: exactly the threshold (20 of 40 profitable on W) reads ALIVE, one fewer NOT ALIVE")
    check(viability(alive_world(30))["profitable"] == 30 and close(viability(alive_world(30))["median_yearly"], 0.1), "viability counts the profitable ones and takes the median of the yearly ratio (30 of 40 at 0.1 and 10 at -0.1: 0.1)")
    empty = {"n": 0, "profitable": 0, "median_yearly": None, "median_trades": None, "alive": False, "f3c_n": 0, "f3c_profitable": 0, "f3c_median_trades": None, "paired": {"both": 0, "w_only": 0, "f3c_only": 0, "neither": 0}}
    check(viability({}) == empty, "viability of an empty window: no crash, not alive, no median, no F3 cut")
    w_only = {"c%d" % i: {"W": {"yearly": 0.1, "income": 10.0, "floor": 100.0, "trades": 1}} for i in range(25)}
    check(viability(w_only)["n"] == 25 and viability(w_only)["profitable"] == 25 and viability(w_only)["alive"] is True and pool(w_only) == [], "viability reads the W column ONLY: 25 profitable W cells and no F4 at all read ALIVE (the pool is empty)")
    f3w = {"c%d" % i: {"F3c": {"yearly": 0.1, "income": 10.0 if i < 3 else -10.0, "floor": 100.0, "trades": 1}} for i in range(10)}
    f3w["champion"] = {"F3c": {"yearly": 9.0, "income": 99.0, "floor": 1.0, "trades": 1}}
    f3w["nocut"] = {"W": {"yearly": 0.1, "income": 10.0, "floor": 100.0, "trades": 1}}
    vf = viability(f3w)
    check(vf["f3c_n"] == 10 and vf["f3c_profitable"] == 3 and vf["n"] == 1 and vf["alive"] is False, "the F3 cut is counted on its own (10 candidates, 3 profitable; the champion and a candidate without a cut are not), and it does not decide the reading")
    cell4 = lambda w_inc, f_inc, tr_w, tr_f: {"W": {"yearly": 0.1, "income": w_inc, "floor": 100.0, "trades": tr_w}, "F3c": {"yearly": 0.1, "income": f_inc, "floor": 100.0, "trades": tr_f}}      # noqa: E731
    pw = {"a": cell4(5.0, 5.0, 100, 10), "b": cell4(5.0, -5.0, 200, 20), "c": cell4(-5.0, 5.0, 600, 30), "d": cell4(-5.0, -5.0, 300, 40), "e": {"W": {"yearly": 0.1, "income": 5.0, "floor": 100.0, "trades": 1}}, "f": cell4(5.0, -5.0, 400, 50)}
    vp = viability(pw)
    check(vp["paired"] == {"both": 1, "w_only": 2, "f3c_only": 1, "neither": 1} and vp["median_trades"] == 250.0 and vp["f3c_median_trades"] == 30, "the paired count by configuration (both 1, only W 2, only F3 cut 1, neither 1; a candidate without a cut is not paired) and the trades medians (250 on W, 30 on the cut)")
    check(_med([1, float("nan"), 3]) == 2 and _med([]) is None and _med([None, "x"]) is None and _med([5]) == 5, "_med takes the median of the finite numbers only")
    check(n_cells({"a": {"W": {"yearly": float("nan"), "income": 1.0, "floor": 1.0}}, "b": {"W": {"yearly": 0.1, "income": 1.0, "floor": 1.0}}}, "W") == 1, "a cell with a non-finite number is not counted")
    check(n_cells(f3w, "W") == 1 and n_cells(f3w, "F3c") == 10 and n_cells(f3w, "F4") == 0 and n_cells({}, "W") == 0 and n_cells(t_sig, "W") == 40, "n_cells counts finite cells of a column and not the champion")

    # 2. the cell on worlds worked out by hand
    tab = {"c%d" % i: {"W": {"yearly": 0.1 * i, "income": 5.0, "floor": 100.0 * (1 + i), "trades": 1}, "F4": {"yearly": 0.2, "income": 5.0, "floor": 100.0, "trades": 1}, "F3c": {"yearly": 0.1, "income": 1.0, "floor": 100.0, "trades": 1}} for i in range(1, 13)}
    tab["c3"]["W"]["income"] = -1.0
    r, rf = cell(tab, sorted(tab), "W", "F4"), cell(tab, sorted(tab), "F4", "W")
    check(r["n_gate"] == 11 and rf["n_gate"] == 12, "the gate looks at the SELECTION period: c3 loses on W, so it is out of the W -> F4 cell (11 of 12) and stays in the F4 -> W one (12 of 12)")
    check(r["transfer_surv"]["yearly"]["allowed"] is False and r["p_win"] == 0.0 and rf["transfer_surv"]["yearly"]["allowed"] is False, "a period with no spread (F4 ratios all equal): no crash, the ranking is NOT permitted, p_win 0 (nothing strictly above the mean)")
    tabz = {k: {f: dict(x) for f, x in v.items()} for k, v in tab.items()}
    tabz["c3"]["W"]["income"] = 0.0
    check(cell(tabz, sorted(tabz), "W", "F4")["n_gate"] == 11, "an income of exactly 0 on the selection period is out of the gate (income > 0)")
    ties = cells_of({"A": tab})
    check(wins(ties) == 0 and score({"A": tab}, ties, {})["wins_main"] == 0 and close(ties[0]["judge"]["yearly"], ties[0]["r1_mean"]), "a pick EQUAL to R1 is not a win (ties lose), in wins() and in the main-cell count")
    hf = _hand([0.1 * i for i in range(1, 13)], [0.01 * i for i in range(1, 13)])
    hf["c12"]["W"]["floor"] = 1000.0
    check(cell(hf, sorted(hf), "W", "F4")["pick"] == "c11" and cell(hf, sorted(hf), "W", "F4")["n_gate"] == 11, "the floor gate: a floor of 10 medians is out (the pick falls to c11, 11 survivors)")
    hf["c12"]["W"]["floor"] = 300.0
    check(cell(hf, sorted(hf), "W", "F4")["pick"] == "c12" and cell(hf, sorted(hf), "W", "F4")["n_gate"] == 12, "the floor gate: a floor of exactly 3 medians stays (<=)")
    h8, h7 = _hand([0.1 * i for i in range(1, 9)], [0.01 * i for i in range(1, 9)]), _hand([0.1 * i for i in range(1, 8)], [0.01 * i for i in range(1, 8)])
    check("pick" in cell(h8, sorted(h8), "W", "F4") and "skip" in cell(h7, sorted(h7), "W", "F4") and "меньше 8" in cell(h7, sorted(h7), "W", "F4")["skip"], "exactly 8 survivors is judged, 7 is NOT JUDGED and says so")
    check(len(cells_of({"A": h8})) == 2 and "pick" in cells_of({"A": h8})[0] and len(cells_of({"A": h7})) == 1 and cells_of({"A": h7})[0]["skip"].startswith("полных") and cells_of({"X": {"c0": tab["c1"]}})[0].get("skip", "").startswith("полных") and len(cells_of({"X": {}})) == 1,
          "a pair with exactly 8 complete candidates gets its two cells, one with 7 gets one skip row; so does an empty pair")
    mono = _hand([0.1 * i for i in range(1, 13)], [0.01 * i for i in range(1, 12)] + [1.0])
    cm, cf = cell(mono, pool(mono), "W", "F4"), cell(mono, pool(mono), "F4", "W")
    check(cm["pick"] == "c12" and close(cm["judge"]["yearly"], 1.0) and close(cm["r1_mean"], 1.66 / 12) and close(cm["p_win"], 1.0 / 12) and close(cm["top_mean"], 0.163),
          "W -> F4 on the monotone world: the pick is c12, its F4 ratio 1.0, R1 mean 1.66/12, p_win 1/12, the mean of the top ten 0.163")
    check(cf["pick"] == "c12" and close(cf["judge"]["yearly"], 1.2) and close(cf["r1_mean"], 0.65) and close(cf["p_win"], 0.5) and close(cf["top_mean"], 0.75), "F4 -> W (the flip): c12 again, its W ratio 1.2, R1 mean 0.65, p_win 0.5, the mean of the top ten 0.75")
    check(close(cm["judge"]["s_yearly"], 1.0) and close(cm["judge"]["trades_ratio"], 1.0), "the standing of the pick and its trades against the set (the best of the others: 1.0; equal trades: 1.0)")
    check([(c["sel"], c["held"], c["leg"]) for c in cells_of({"A": mono})] == [("W", "F4", "A"), ("F4", "W", "A")], "both cells of a pair, in the order W -> F4 then F4 -> W, each labelled with its leg")
    check(wins(cells_of({"A": mono})) == 2 and score({"A": mono}, cells_of({"A": mono}), {})["wins_main"] == 1, "wins counts the cells where the pick is strictly above R1 (both here), the main cell once")
    check(len(cells_of({"A": mono, "X": {}})) == 3 and len(judged(cells_of({"A": mono, "X": {}}))) == 2 and score({"A": mono, "X": {}}, cells_of({"A": mono, "X": {}}), {})["n_cells"] == 2, "a skipped cell is not a judged one (2 judged of 3 rows), and a skip row does not break the score")
    check(close(score({"A": mono}, cells_of({"A": mono}), {})["p_null"], 1.0 / 24), "the exact null of this pair: both wins at p 1/12 and 1/2 is 1/24")
    check(close(J.pb_tail([0.5] * 4, 4), 1.0 / 16), "the exact null of four wins at p 0.5 each is 1/16")
    tg = {}
    for i in range(1, 13):
        tg["s%d" % i] = {"W": {"yearly": 0.1 * i, "income": 10.0, "floor": 100.0, "trades": 1}, "F4": {"yearly": 0.01 * i, "income": 10.0, "floor": 100.0, "trades": 1}}
    for i in range(1, 9):
        tg["x%d" % i] = {"W": {"yearly": 5.0 + 0.1 * i, "income": -10.0, "floor": 100.0, "trades": 1}, "F4": {"yearly": -1.0 - 0.01 * i, "income": 10.0, "floor": 100.0, "trades": 1}}
    cg = cell(tg, pool(tg), "W", "F4")
    check(cg["n_gate"] == 12 and close(cg["r1_mean"], 0.065) and cg["transfer_surv"]["yearly"]["rho"] > 0.9 and cg["transfer_surv"]["yearly"]["allowed"] and cg["transfer_all"]["yearly"]["rho"] < 0.0 and not cg["transfer_all"]["yearly"]["allowed"],
          "rank_signal on the survivors (same order on both periods: rho above 0.9, allowed) and on all 20 candidates (the losers reversed: rho negative, not allowed); R1 is the mean of the survivors only (0.065)")
    c1 = cell(t_sig, names, "W", "F4")
    check("pick" in c1 and c1["transfer_surv"]["yearly"]["allowed"] and c1["judge"]["yearly"] > c1["r1_mean"] and c1["top_mean"] > c1["r1_mean"], "a world with signal: ranking permitted on the survivors, the pick above R1, the top ten above R1")
    check(close(c1["transfer_surv"]["floor"]["rho"], 1.0) and abs(c1["transfer_surv"]["income"]["rho"] - c1["transfer_surv"]["yearly"]["rho"]) > 1e-6,
          "income and floor are measured on their own: the floors of the signal world carry over exactly (rho 1.0), the incomes carry over differently from the ratios")
    c0 = cell(t_noise, pool(t_noise), "W", "F4")
    check("pick" in c0 and not c0["transfer_surv"]["yearly"]["allowed"], "a world with no signal: the ranking is NOT permitted")

    # 3. the floor of a clean start (item 4): the boundary of 1.5 is inside, a zero floor is out, the median is the median, the paired count
    fl = {nm: {"W": {"yearly": 0.1, "income": 1.0, "floor": a, "trades": 1}, "F3c": {"yearly": 0.1, "income": 1.0, "floor": b, "trades": 1}} for nm, (a, b) in {"a": (1000.0, 1500.0), "b": (1000.0, 1000.0), "c": (1000.0, 4000.0), "z": (0.0, 500.0)}.items()}
    fs = floor_share(fl)
    check(fs["n"] == 3 and close(fs["share"], 2.0 / 3) and close(fs["median_ratio"], 1.5) and (fs["lower"], fs["equal"], fs["higher"]) == (2, 1, 0),
          "floor share: ratios 1.5, 1.0, 4.0 (a zero W floor is out): n 3, share 2/3 with the boundary 1.5 counted, median 1.5; paired: the W floor lower in 2, equal in 1, higher in none")
    check(close(floor_share(t_sig)["share"], 1.0) and close(floor_share(t_sig)["median_ratio"], 2.0) and floor_share(_synthetic(random.Random(3), floor_k=1.0))["share"] == 0.0 and floor_share({})["share"] is None,
          "floor share: all candidates 2 x the W floor -> share 1.0, median 2.0; none inherited -> 0.0; nothing to compare -> None")
    fl6 = {"c%d" % i: {"W": {"yearly": 0.1, "income": 10.0, "floor": 1000.0, "trades": 1}, "F3c": {"yearly": 0.1, "income": 10.0, "floor": 2000.0 if i < 6 else 1000.0, "trades": 1}} for i in range(10)}
    fl5 = {"c%d" % i: {"W": {"yearly": 0.1, "income": 10.0, "floor": 1000.0, "trades": 1}, "F3c": {"yearly": 0.1, "income": 10.0, "floor": 2000.0 if i < 5 else 1000.0, "trades": 1}} for i in range(10)}
    check(word(score({"A": fl6}, [], {}), "(P4)") is True and word(score({"A": fl5}, [], {}), "(P4)") is False, "P4 on its edge: exactly 60% of the configs at 1.5 x or more is a HIT, 50% a MISS")
    check(floor_rho_all(t_sig) is not None and close(floor_rho_all(t_sig), 1.0) and floor_rho_all(h7) is None and close(floor_rho_all(_hand([0.1 * i for i in range(1, 9)], [0.01 * i for i in range(1, 9)], floor=[100.0 * i for i in range(1, 9)])), 1.0) and floor_rho_all({}) is None and floor_rho_all(_hand([0.1 * i for i in range(1, 13)], [0.2] * 12)) is None,
          "floor_rho_all: rho 1.0 for floors that carry over, None for a pool smaller than 8, for nothing, and for floors without spread")

    # 4. the prediction on worlds worked out by hand: signal, no signal, anti, lucky, the EXPECTED world, mixed, edges
    ss = {"A": t_sig, "B": t_sig}
    cs = cells_of(ss)
    sc = score(ss, cs, {"A": 3.5, "B": 3.9})
    check(sc["pooled"]["n"] == 80 and close(sc["pooled"]["share"], 1.0) and close(sc["floor_rho"]["A"], 1.0), "the pooled floor share counts both pairs (80 configs, all at 2 x) and the floor rho of the pool is kept per pair")
    check(word(sc, "(P1)") is False and word(sc, "(P2)") is True and word(sc, "(P4)") is True and word(sc, "(P5)") is True and word(sc, "(P3)") is False and sc["killed"] is False,
          "a world with signal in both pairs: P1 MISS (the ranking is permitted), P2, P4, P5 hits, P3 MISS, the killer does not fire")
    anti = _hand([0.1 * i for i in range(1, 13)], [1.3 - 0.1 * i for i in range(1, 13)])
    sa = score({"A": anti, "B": anti}, cells_of({"A": anti, "B": anti}), {"A": 3.5, "B": 3.5})
    check(word(sa, "(P1)") is True and word(sa, "(P3)") is True and sa["killed"] is True and sa["wins"] == 0 and word(sa, "(P2)") is None, "the anti world (the best on W is the worst on F4): ranking refused, the pick never beats R1 -> P1 and P3 hit, the KILLER fires; floors without spread -> P2 NOT JUDGED")
    lucky = _hand([0.1 * i for i in range(1, 13)], [0.01 * v for v in (5, 9, 2, 11, 4, 8, 1, 10, 3, 7, 6, 12)])
    cl = cells_of({"A": lucky, "B": lucky})
    sl = score({"A": lucky, "B": lucky}, cl, {"A": 3.5, "B": 3.5})
    check(all(not c["transfer_surv"]["yearly"]["allowed"] for c in cl if c["sel"] == "W") and word(sl, "(P1)") is True and word(sl, "(P3)") is False and sl["killed"] is False and sl["wins"] == 4 and sl["wins_main"] == 2,
          "the lucky world (rho 0.2, refused, yet the pick beats R1 in all 4 cells): P1 hit, P3 MISS, so the killer needs BOTH and does not fire; the main cells are 2 of the 4 wins")
    # the world the prediction EXPECTS: the yearly order does not transfer, the incomes and the floors do
    ex = _hand([0.1 * i for i in range(1, 13)], [0.01 * v for v in (5, 9, 2, 11, 4, 8, 1, 10, 3, 7, 6, 12)], floor=[100.0 * i for i in range(1, 13)], f4_floor=[130.0 * i for i in range(1, 13)],
               f3_floor=[200.0 * i for i in range(1, 13)], income=[10.0 * i for i in range(1, 13)])
    cx = cells_of({"A": ex, "B": ex})
    sx = score({"A": ex, "B": ex}, cx, {"A": 3.5, "B": 3.5})
    check(all(c["transfer_surv"]["income"]["allowed"] and c["transfer_surv"]["floor"]["allowed"] and not c["transfer_surv"]["yearly"]["allowed"] for c in cx if c["sel"] == "W")
          and word(sx, "(P1)") is True and word(sx, "(P2)") is True and word(sx, "(P4)") is True,
          "the EXPECTED world (the yearly order refused, the incomes and the floors carry over): P1 is scored on the YEARLY ratio (a HIT although the income order is permitted), P2 on the FLOORS (a HIT although the yearly order is refused)")
    # P2 is scored on ALL candidates, not on the survivors: floors carry over in the pool, scrambled among the survivors
    fw = [100.0 * i for i in range(1, 21)]
    f4w = [100.0 * i for i in range(1, 11)] + [100.0 * (31 - i) for i in range(11, 21)]
    rs = _hand([0.1 * i for i in range(1, 21)], [0.01 * i for i in range(1, 21)], floor=fw, f4_floor=f4w, income=[-10.0] * 10 + [10.0] * 10)
    cr = cells_of({"A": rs})
    check(cr[0]["n_gate"] == 10 and cr[0]["transfer_surv"]["floor"]["rho"] < 0.0 and floor_rho_all(rs) > 0.7 and word(score({"A": rs}, cr, {}), "(P2)") is True,
          "P2 is scored on ALL candidates of the pool: the floor rho is above 0.7 over the pool, negative over the 10 survivors, and P2 is a HIT")
    t_bare = _synthetic(random.Random(8), signal=0.0, floor_transfer=False)
    mixed = {"A": t_sig, "B": t_bare}
    sm = score(mixed, cells_of(mixed), {"A": 3.5, "B": 5.0})
    check(word(sm, "(P1)") is False and word(sm, "(P2)") is False and word(sm, "(P4)") is False and word(sm, "(P5)") is False, "the mixed world (A has everything, B nothing): every 'for every pair' item is a MISS - P1 (A's ranking is permitted), P2, P4, P5 (B 5.0 h)")
    check(word(score(ss, cs, {"A": 3.5, "B": None}), "(P5)") is None and word(score(ss, cs, {"A": 3.0, "B": 4.2}), "(P5)") is True and word(score(ss, cs, {"A": 2.9, "B": 3.5}), "(P5)") is False and word(score(ss, cs, {"A": 3.5, "B": 4.3}), "(P5)") is False,
          "P5 needs a figure for every pair (one pair without documents is NOT JUDGED); the edges 3.0 and 4.2 are inside")
    # P3 on its edge: half of the cells may be won, but not the main one; an odd number of judged cells rounds the half DOWN
    mainwin = _hand([0.1 * i for i in range(1, 13)], [2.0] + [0.01 * i for i in range(2, 12)] + [1.0])
    flipwin = _hand([0.1 * i for i in range(1, 13)], [0.01 * i for i in range(1, 11)] + [1.0, 0.0])
    sw, sf = score({"A": mainwin, "B": mainwin}, cells_of({"A": mainwin, "B": mainwin}), {}), score({"A": flipwin, "B": flipwin}, cells_of({"A": flipwin, "B": flipwin}), {})
    sy = score({"A": mainwin, "B": anti}, cells_of({"A": mainwin, "B": anti}), {})
    check(sw["wins"] == 2 and sw["wins_main"] == 2 and word(sw, "(P3)") is False and sf["wins"] == 2 and sf["wins_main"] == 0 and word(sf, "(P3)") is True and sy["wins"] == 1 and sy["wins_main"] == 1 and word(sy, "(P3)") is False,
          "P3: the pick wins in half of the cells (2 of 4) but in the MAIN cells -> MISS (the killer cannot fire); wins only in the flip cells (2 of 4) -> HIT; ONE main win among 4 cells is already a MISS")
    flipb = _hand([0.1 * i for i in range(1, 13)], [0.01 * i for i in range(1, 11)] + [1.0, 0.0])
    for i in range(1, 7):
        flipb["c%d" % i]["W"]["income"] = -10.0
    cb = cells_of({"A": flipwin, "B": flipb})
    sb = score({"A": flipwin, "B": flipb}, cb, {})
    check(len(judged(cb)) == 3 and sb["wins"] == 2 and sb["wins_main"] == 0 and word(sb, "(P3)") is False, "three judged cells (one cell skipped): the half rounds DOWN to 1, two wins in the flip cells are a MISS (a half rounded up would let them pass)")
    # three-valued items: nothing to judge is NOT JUDGED, never a miss
    s0 = score({}, [], {})
    check(all(ok is None for _, ok, _ in s0["items"]) and s0["killed"] is None and s0["p_null"] is None, "no cell, no figure: every item is NOT JUDGED and so is the killer")
    skipped = {"A": alive_world(5)}
    ss_ = score(skipped, cells_of(skipped), {})
    check(all(ok is None for _, ok, _ in ss_["items"]) and ss_["killed"] is None, "a complete pair whose every cell is skipped (5 of 40 profitable): every item is NOT JUDGED, none is a MISS")
    kill = [(True, True, True), (True, False, False), (False, True, False), (None, True, None), (True, None, None), (False, None, False), (None, False, False)]
    got = []
    for p1v, p3v, want in kill:
        got.append((False if (p1v is False or p3v is False) else (None if (p1v is None or p3v is None) else True)) == want)
    check(all(got) and (sa["killed"], sl["killed"], sf["killed"]) == (True, False, False), "the killer is three-valued: both HIT -> fires; either MISS -> does not; otherwise NOT JUDGED")

    # 5. completeness: a count is whole only with W, F4 and F3c of every candidate; the window of the documents; the code identity
    part = {"A": dict(list(t_sig.items())[:20])}
    no_f4 = {"A": {k: {f: x for f, x in v.items() if f != "F4"} for k, v in t_sig.items()}}
    no_f3 = {"A": {k: {f: x for f, x in v.items() if f != "F3c"} for k, v in t_sig.items()}}
    check(is_partial(part, {"A": 40}) and not is_partial(part, {"A": 20}) and not is_partial(part, None) and not is_partial(part, {}) and is_partial({"A": t_sig, "B": {}}, {"A": 40, "B": 40}),
          "a count is partial while any pair has fewer cells than candidates; with nothing known it is taken as complete")
    check(is_partial(no_f4, {"A": 40}) and is_partial(no_f3, {"A": 40}) and not is_partial({"A": t_sig}, {"A": 40}), "W complete but F4 missing (or F3c missing) is still PARTIAL: the verdict does not silently rest on a column that is not there")
    wrong = {"A": {k: dict(v, W=dict(v["W"], window=["2014-12-01", "2022-05-01"])) if "W" in v and "window" in v["W"] else v for k, v in t_sig.items()}}
    bare = {"A": {k: dict(v, W={f: x for f, x in v["W"].items() if f not in ("window", "first_open")}) if k != "champion" else v for k, v in t_sig.items()}}
    check(problems({"A": t_sig}, {"A": 40}, True) == [] and problems({"A": t_sig}, {"A": 40}, None) == [] and problems({"A": t_sig}, {"A": 40}, False) == ["code"] and problems(part, {"A": 40}, True) == ["partial"]
          and problems(wrong, {"A": 40}, True) == ["window"] and problems(bare, {"A": 40}, True) == ["window"] and problems(part, {"A": 40}, False) == ["partial", "code"],
          "problems(): none for a whole count, 'code' when the identity is not the mini-run's (None = not checked), 'partial', 'window' for a wrong or missing window, in that order")
    cc = clean_check({"a": {"W": dict(cell4(5.0, 5.0, 1, 1)["W"], window=list(C.WINDOW), first_open="2018-01-03T00:00:00")}, "b": {"W": dict(cell4(5.0, 5.0, 1, 1)["W"], window=list(C.WINDOW), first_open="2018-03-01T00:00:00")},
                      "c": {"W": dict(cell4(5.0, 5.0, 1, 1)["W"], window=["2014-12-01", "2022-05-01"], first_open="2018-01-02T00:00:00")}, "d": {"W": dict(cell4(5.0, 5.0, 1, 1)["W"], window=list(C.WINDOW), first_open="2017-12-30T00:00:00")},
                      "e": {"W": dict(cell4(5.0, 5.0, 1, 1)["W"])}})
    check(cc == {"n": 5, "window_ok": 3, "first_week": 2}, "clean_check: 5 W cells, 3 carry the window of W, 2 opened their earliest cycle in the first week (a late one, one before the window and one without the field do not)")
    de = doc_extras({"window": ["a", "b"], "cycles_raw": [{"open_time": "2018-01-05T00:00:00"}, {"open_time": "2018-01-02T10:00:00"}, {"open_time": None}, {}, "x"]})
    check(de == {"window": ["a", "b"], "first_open": "2018-01-02T10:00:00"} and doc_extras({}) == {"window": [], "first_open": None} and doc_extras({"cycles_raw": [{"open_time": None}, {}]})["first_open"] is None, "doc_extras takes the EARLIEST opening (cycles_raw is not sorted), skips cycles without one (all without: None), and survives an empty document")

    # 6. the report, rendered without the engine: the sections, the verdict words, the ASCII rule of the project
    text = render(ss, cs, sc, {})
    line = lambda t, key: [x for x in t.splitlines() if key in x][0]                               # noqa: E731
    text_a = render({"A": anti, "B": anti}, cells_of({"A": anti, "B": anti}), sa, {})
    check(all(x in text for x in ("ЖИВОСТЬ", "ЯЧЕЙКИ", "ПОЛ ЧИСТОГО СТАРТА", "ПРЕДСКАЗАНИЕ predict_1007a", "ГРАНИЦА КОРПУСА", "УБИЙЦА", "Dukascopy", "чистый старт по документам W")), "the report names the viability, the cells, the floor share, the prediction, the limit of the corpus with the provider mix, and the clean-start facts")
    check("ПРОМАХ" in line(text, "(P1)") and "СБЫЛОСЬ" not in line(text, "(P1)") and "СБЫЛОСЬ" in line(text_a, "(P1)") and "не сработал" in line(text, "УБИЙЦА") and "СРАБОТАЛ" in line(text_a, "УБИЙЦА") and "60%%" not in text,
          "the report words follow the verdicts: P1 MISS in the signal world and HIT in the anti world; the killer 'не сработал' there and 'СРАБОТАЛ' here; the 60% of P4 is printed once")
    check("НЕ СУДИТСЯ" in line(text_a, "(P2)") and "ПРОМАХ" not in line(text_a, "(P2)"), "an item with nothing to judge reads НЕ СУДИТСЯ, not ПРОМАХ (P2 of the anti world: floors without spread)")
    check(re.search("[−×≈≤≥±]", text + text_a) is None, "the report is ASCII-clean around numbers (no typographic minus, multiplication sign, approx, le/ge, plus-minus)")
    dead = {"A": alive_world(5)}
    text_d = render(dead, cells_of(dead), score(dead, cells_of(dead), {}), {})
    check("ЖИВА без шока" in text and "НЕ ЖИВА" not in text and "НЕ ЖИВА" in text_d and "ПРОМАХ" not in text_d, "the viability reading in the report: ALIVE for the signal world (ЖИВА без шока), NOT ALIVE for 5 of 40 profitable (НЕ ЖИВА), and a skipped world prints no ПРОМАХ")
    v_sig = viability(t_sig)
    check("НЕПРЕРЫВНОГО F3" in line(text, "НЕПРЕРЫВНОГО") and ("прибыльны %d из %d" % (v_sig["f3c_profitable"], v_sig["f3c_n"])) in line(text, "НЕПРЕРЫВНОГО") and v_sig["f3c_n"] == 40 and "НЕПРЕРЫВНОГО" not in render({"A": {}}, [], score({"A": {}}, [], {}), {}),
          "the report prints the profitable count of the F3 cut for context (40 candidates of the signal world) and prints nothing when the pair has no cut")
    check("окно равно W у 40 из 40" in line(text, "чистый старт по документам") and "самый ранний цикл в первую неделю" in line(text, "чистый старт по документам") and "у 40 из 40" in line(text, "самый ранний"), "the clean-start line counts the W documents: window equal to W in 40 of 40, earliest cycle in the first week in 40 of 40")
    cell_line = [x for x in text.splitlines() if re.search("ворота +[0-9]+ из", x)][0]
    check("годовое отношение" in cell_line and "доход" in cell_line and "пол " in cell_line and ("ранг разрешён" in cell_line or "ранг не разрешён" in cell_line), "a cell line prints the rho AND the verdict of the ranking for the yearly ratio, the income and the floor")
    text_ex = render({"A": ex, "B": ex}, cx, sx, {})
    ex_line = [x for x in text_ex.splitlines() if re.search("ворота +[0-9]+ из", x)][0]
    check(re.search("годовое отношение [+-][0-9.]+ ранг не разрешён / доход [+-][0-9.]+ ранг разрешён / пол [+-][0-9.]+ ранг разрешён", ex_line) is not None,
          "a cell line prints each verdict beside its own figure: the yearly order refused, the income order and the floor order permitted (the expected world)")
    text_pw = render({"A": pw}, [], score({"A": pw}, [], {}), {})
    check("прибыльны на обоих 1, только на W 2, только на срезе F3 1, ни там ни там 1" in line(text_pw, "парно по настройкам") and "сделок в медиане 250.0" in line(text_pw, "кандидатов с W") and "сделок в медиане 30" in line(text_pw, "НЕПРЕРЫВНОГО"),
          "the viability lines print the paired counts (1, 2, 1, 1) and the trades medians (250 on W, 30 on the cut) in the right places")
    cl_tab = {"a": {"W": dict(cell4(5.0, 5.0, 1, 1)["W"], window=list(C.WINDOW), first_open="2018-01-03T00:00:00")}, "b": {"W": dict(cell4(5.0, 5.0, 1, 1)["W"], window=list(C.WINDOW), first_open="2018-03-01T00:00:00")},
              "c": {"W": dict(cell4(5.0, 5.0, 1, 1)["W"], window=["x", "y"], first_open="2018-01-02T00:00:00")}, "d": {"W": dict(cell4(5.0, 5.0, 1, 1)["W"], window=list(C.WINDOW), first_open="2017-12-30T00:00:00")},
              "e": {"W": dict(cell4(5.0, 5.0, 1, 1)["W"])}}
    text_cl = render({"A": cl_tab}, [], score({"A": cl_tab}, [], {}), {})
    check("окно равно W у 3 из 5, самый ранний цикл в первую неделю (2018-01-01..2018-01-08) у 2 из 5" in line(text_cl, "чистый старт по документам"), "the clean-start line prints its numbers in the right places (window 3 of 5, first week 2 of 5)")
    check(_dash(None) == "-" and _dash(0.5) == "0.5" and "None" not in text + text_a, "an absent number is printed as a dash, never as None")
    check("парно: пол на W ниже у" in line(text, "парно: пол на W") and "обе пары вместе" in text and "парно по настройкам: прибыльны на обоих" in text, "the paired counts are printed: configurations profitable on W and on the F3 cut, the floor on W lower or higher, and the pooled share")
    # reading words: which failure of F3 the window explains, and the middle case
    v20 = dict(viability(alive_world(20)))
    check("провал F3 принадлежал окну" in reading_of(v20, (27, 75, 2, 28)) and "провал F3" not in reading_of(v20, (48, 92, 70, 76)) and "провал F3" not in reading_of(v20, None), "the reading says 'the failure of F3 belonged to the window' only for a pair whose F3 count in E4 was below the threshold (GBPCHF 2, not USDCAD 70)")
    v_mid = dict(viability(alive_world(15)), f3c_n=100, f3c_profitable=1)
    check("режим" in reading_of(v_mid, None) and "15 против 1" in reading_of(v_mid, None) and "чистый старт часть провала снял" in reading_of(v_mid, None) and "15 против" not in reading_of(dict(v_mid, f3c_profitable=20), None),
          "the middle case (15 on W against 1 on the F3 cut, threshold 20) reads 'режим' and says that the clean start took part of the failure away; no such remark when the cut is not lower")
    # partial and unconfirmed reports
    cs_p = cells_of(part)
    text_p = render(part, cs_p, score(part, cs_p, {}), {}, {"A": 40})
    check("ЧАСТИЧНЫЙ ОТЧЁТ" in text_p and "A: W 20 из 40, F4 20 из 40, F3c 20 из 40" in text_p and "НЕ СУДИТСЯ (см. выше" in text_p and not any(w in text_p for w in ("СБЫЛОСЬ", "ПРОМАХ", "УБИЙЦА", "ЖИВА без шока")),
          "a partial report says so with the three columns, refuses the reading of viability and the prediction, and prints no verdict word")
    text_c = render(part, cs_p, score(part, cs_p, {}), {}, {"A": 20}, True)
    check("ЧАСТИЧНЫЙ" not in text_c and ("ПРОМАХ" in text_c or "СБЫЛОСЬ" in text_c) and "УБИЙЦА" in text_c and "КОД ПРАВИЛСЯ" not in text_c, "a complete count with the same code is judged as before")
    text_k = render(part, cs_p, score(part, cs_p, {}), {}, {"A": 20}, False)
    check("КОД ПРАВИЛСЯ" in text_k and "ЧАСТИЧНЫЙ" not in text_k and not any(w in text_k for w in ("СБЫЛОСЬ", "ПРОМАХ", "УБИЙЦА")), "a changed code (or no mini-run) is announced and nothing is judged")
    text_w = render(wrong, cells_of(wrong), score(wrong, cells_of(wrong), {}), {}, {"A": 40}, True)
    check("ОКНО ДОКУМЕНТА НЕ РАВНО W" in text_w and "A 0 из 40" in text_w and not any(w in text_w for w in ("СБЫЛОСЬ", "ПРОМАХ", "УБИЙЦА")), "a W document with another window is announced (0 of 40 carry the window of W) and nothing is judged")
    no_f4_text = render(no_f4, cells_of(no_f4), score(no_f4, cells_of(no_f4), {}), {}, {"A": 40})
    check("F4 0 из 40" in no_f4_text and "ПРОМАХ" not in no_f4_text and "НЕ СУДИТСЯ (см. выше" in no_f4_text, "W complete but F4 empty: the report is partial and says F4 0 of 40; the viability is not read and no miss is printed")

    # 7. the join of the three sources with the readers stubbed: a candidate with no F4 cell is not complete, a stage-1 name outside the pair's list is dropped, another era of the cache is not F4
    saved = (window_cells, J.stage1_cells, C.S.candidate_names)
    try:
        globals()["window_cells"] = lambda sym, names, log=print: {"a": {"W": {"yearly": 0.1, "income": 1.0, "floor": 10.0}, "F3c": {"yearly": 0.1, "income": 1.0, "floor": 20.0}}, "b": {"W": {"yearly": 0.2, "income": 2.0, "floor": 10.0}}}
        J.stage1_cells = lambda sym: {"a": {"F4": {"yearly": 0.3, "income": 3.0, "floor": 10.0}}, "x": {"F4": {"yearly": 9.0, "income": 9.0, "floor": 1.0}}, "b": {"F2": {"yearly": 1.0}}}
        C.S.candidate_names = lambda sym: ["a", "b"]
        joined = collect(("P",))["P"]
        check(set(joined) == {"a", "b"} and set(joined["a"]) == {"W", "F3c", "F4"} and set(joined["b"]) == {"W"}, "the join: a has W, F3c and F4; b has W only (its stage-1 cell is another era); x is outside the list")
        check(pool(joined) == ["a"], "the pool of the join is the complete candidates only (a)")
    finally:
        globals()["window_cells"] = saved[0]
        J.stage1_cells, C.S.candidate_names = saved[1], saved[2]
    check(J.stage1_cells is saved[1] and C.S.candidate_names is saved[2] and window_cells is saved[0], "the stubs are put back")

    # 8. the documents: W as the driver's file (with its window and earliest opening), F3 cut to the dates of W under its own tag, the cache of our own, a changed document recomputed (the metric and the loader are stubbed)
    T9 = C.S._t9()
    ep = C.register()._ep
    with tempfile.TemporaryDirectory() as td:
        def dp(sym, fold, nm):
            return os.path.join(td, "%s_%s_%s.json.gz" % (sym, fold, nm))
        for fold, nm, body in (("W", "a", b"x"), ("F3", "a", b"yy"), ("W", "b", b"x"), ("F3", "b", b"yy"), ("W", "c", b"x")):
            with open(dp("P", fold, nm), "wb") as f:
                f.write(body)
        calls = []

        def fake_metric(doc, a, b):
            calls.append((os.path.basename(doc["path"]), a, b))
            return {"yearly": 1.0, "income": 2.0, "floor": 3.0, "trades": 4}
        saved = (C.S.doc_path, C.STORE, C.S.STORE, T9._metric, T9._load_gz)
        try:
            C.S.doc_path, C.STORE = dp, os.path.join(td, "store")
            T9._metric = fake_metric
            T9._load_gz = lambda p: {"path": p, "window": list(C.WINDOW), "cycles_raw": [{"open_time": "2018-01-05T00:00:00"}, {"open_time": "2018-01-02T10:00:00"}]}
            got = window_cells("P", ["a", "b", "c", "d"])
            check(set(got) == {"a", "b", "c"} and set(got["a"]) == {"W", "F3c"} and set(got["b"]) == {"W", "F3c"} and set(got["c"]) == {"W"}, "window_cells: a and b have W and F3c, c only W, d (no document) is absent")
            check({x[0] for x in calls} == {"P_W_a.json.gz", "P_F3_a.json.gz", "P_W_b.json.gz", "P_F3_b.json.gz", "P_W_c.json.gz"} and all((x[1], x[2]) == (ep(C.WINDOW[0]), ep(C.WINDOW[1])) for x in calls),
                  "window_cells: W is read from the W document and F3c from the F3 document, both cut to the dates of W")
            check(got["a"]["W"]["first_open"] == "2018-01-02T10:00:00" and got["a"]["W"]["window"] == list(C.WINDOW) and "first_open" not in got["a"]["F3c"] and "window" not in got["a"]["F3c"],
                  "the W metric carries the window and the EARLIEST opening of its document; the F3 cut carries neither")
            n1 = len(calls)
            again = window_cells("P", ["a", "b", "c", "d"])
            check(len(calls) == n1 == 5 and again == got, "a second pass is served from the cache (nothing computed), the same answer, the extras included")
            with open(dp("P", "W", "b"), "ab") as f:
                f.write(b"more")
            window_cells("P", ["a", "b", "c", "d"])
            check(len(calls) == n1 + 1 and calls[-1][0] == "P_W_b.json.gz", "a document that changed is recomputed, and only that one")
            cache_file = os.path.join(td, "store", "metrics_P.json")
            check(os.path.exists(cache_file) and json.load(open(cache_file, encoding="utf-8"))["v"] == T9.METRIC_V and os.listdir(os.path.join(td, "store")) == ["metrics_P.json"], "the cache file lives in the store of the driver, is versioned, and no temporary file is left behind")
            with open(cache_file, encoding="utf-8") as f:
                old_cache = json.load(f)
            with open(cache_file, "w", encoding="utf-8") as f:
                json.dump({"v": T9.METRIC_V + 1, "cells": old_cache["cells"]}, f)
            n2 = len(calls)
            window_cells("P", ["a", "b", "c", "d"])
            check(len(calls) == n2 + 5, "a cache of another metric version is discarded: all five cells are computed again")
        finally:
            C.S.doc_path, C.STORE, C.S.STORE, T9._metric, T9._load_gz = saved
    with tempfile.TemporaryDirectory() as td:
        for nm, doc in (("a", {"seconds": 3600.0}), ("b", {"seconds": 7200.0}), ("c", {})):
            with gzip.open(os.path.join(td, nm + ".json.gz"), "wt", encoding="utf-8") as f:
                json.dump(doc, f)
        saved = (C.S.doc_path, C.S.candidate_names)
        try:
            C.S.doc_path = lambda sym, fold, nm: os.path.join(td, nm + ".json.gz")
            C.S.candidate_names = lambda sym: ["a", "b", "c", "d"]
            check(close(seconds_hours("P"), 1.5) and close(seconds_hours("P", workers=3), 1.0), "hours of P5: (3600 + 7200 s) / 2 workers / 3600 = 1.5 h (3 workers: 1.0 h); a document without seconds and a missing one are skipped")
            C.S.candidate_names = lambda sym: ["c", "d"]
            check(seconds_hours("P") is None, "hours of P5: no document with seconds -> None")
        finally:
            C.S.doc_path, C.S.candidate_names = saved

    # 9. run() and main(): the file only for a complete count of both pairs with a confirmed window and code; the exit code 3 otherwise
    with tempfile.TemporaryDirectory() as td:
        out_path = os.path.join(td, "sub", "report.txt")
        pair_a, pair_b = tuple(PAIRS)[:1], tuple(PAIRS)
        saved = (globals()["OUT_TXT"], globals()["collect"], globals()["seconds_hours"], C.S.candidate_names, C.S.check_mini)
        try:
            globals()["OUT_TXT"] = out_path
            globals()["collect"] = lambda pairs, log=print: {sym: part["A"] for sym in pairs}
            globals()["seconds_hours"] = lambda sym, workers=2: 3.5
            C.S.check_mini = lambda store=None, identity=None, log=print: 0
            C.S.candidate_names = lambda sym: ["x"] * 40
            text1, wrote1, why1 = run(pair_b, write=True)
            check(not wrote1 and why1 == "partial" and not os.path.exists(out_path) and "ЧАСТИЧНЫЙ ОТЧЁТ" in text1, "run() on a partial count prints the report and does not write the file")
            C.S.candidate_names = lambda sym: ["x"] * 20
            text2, wrote2, why2 = run(pair_b, write=True)
            check(wrote2 and why2 is None and os.path.exists(out_path) and io.open(out_path, encoding="utf-8").read() == text2, "run() on a complete count of both pairs writes the file, and the file is the printed text")
            os.remove(out_path)
            text3, wrote3, why3 = run(pair_b, write=False)
            check(not wrote3 and why3 is None and not os.path.exists(out_path), "run(write=False) writes nothing")
            text4, wrote4, why4 = run(pair_a, write=True)
            check(not wrote4 and why4 == "pairs" and not os.path.exists(out_path), "run() for ONE pair of the two prints the report and never overwrites the file of both")
            C.S.check_mini = lambda store=None, identity=None, log=print: 2
            text5, wrote5, why5 = run(pair_b, write=True)
            check(not wrote5 and why5 == "code" and "КОД ПРАВИЛСЯ" in text5 and not os.path.exists(out_path), "run() with a changed code (or no mini-run) does not write the file and says why")
            C.S.check_mini = lambda store=None, identity=None, log=print: 0
            globals()["collect"] = lambda pairs, log=print: {sym: wrong["A"] for sym in pairs}
            C.S.candidate_names = lambda sym: ["x"] * 40
            text6, wrote6, why6 = run(pair_b, write=True)
            check(not wrote6 and why6 == "window" and not os.path.exists(out_path), "run() with W documents of another window does not write the file and says why")
            globals()["collect"] = lambda pairs, log=print: {sym: part["A"] for sym in pairs}
            C.S.candidate_names = lambda sym: ["x"] * 20
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_done = main(["--run"])
            check(rc_done == 0 and "(записано:" in buf.getvalue() and os.path.exists(out_path), "main --run says 'записано' for a complete count and exits 0")
            os.remove(out_path)
            C.S.candidate_names = lambda sym: ["x"] * 40
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_part = main(["--run"])
            check(rc_part == 3 and "(НЕ записано: счёт неполный)" in buf.getvalue() and not os.path.exists(out_path), "main --run exits 3 and says 'НЕ записано: счёт неполный' for a partial count, and keeps no file")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_nw = main(["--run", "--no-write"])
            check(rc_nw == 0 and "(записано:" not in buf.getvalue() and "НЕ записано" not in buf.getvalue() and not os.path.exists(out_path), "main --run --no-write exits 0 and says nothing about a file, whatever the count")
            C.S.candidate_names = lambda sym: ["x"] * 20
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_sub = main(["--run", "--pairs", pair_a[0]])
            check(rc_sub == 0 and "(НЕ записано: не обе пары)" in buf.getvalue() and not os.path.exists(out_path), "main --run for one pair exits 0 and says 'не обе пары'")
            C.S.check_mini = lambda store=None, identity=None, log=print: 2
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_code = main(["--run"])
            check(rc_code == 3 and "код правился после мини-прогона" in buf.getvalue(), "main --run exits 3 when the code is not the mini-run's")
        finally:
            globals()["OUT_TXT"], globals()["collect"], globals()["seconds_hours"], C.S.candidate_names, C.S.check_mini = saved
    check(_rel(os.path.join(ROOT, "docs", "x.txt")).replace("\\", "/") == "docs/x.txt", "_rel gives the path relative to the repository")
    print("t573_judge self-test: %s (%d checks)" % ("OK" if not bad else "FAILED " + "; ".join(bad), n[0]))
    return 1 if bad else 0


def _rel(path: str) -> str:
    """The path relative to the repository, or as it is when it lies on another drive."""
    try:
        return os.path.relpath(path, ROOT)
    except ValueError:
        return path


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--pairs", default=",".join(PAIRS))
    ap.add_argument("--no-write", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    pairs = tuple(p for p in a.pairs.split(",") if p)
    if a.self_test:
        return self_test()
    if a.status:
        print(status(pairs))
        return 0
    if a.run:
        text, written, why = run(pairs, write=not a.no_write)
        print(text)
        if written:
            print("(записано: %s)" % _rel(OUT_TXT))
        elif not a.no_write:
            print("(НЕ записано: %s)" % WHY_TEXT[why])
        return 3 if (why in ("partial", "window", "code") and not a.no_write) else 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
