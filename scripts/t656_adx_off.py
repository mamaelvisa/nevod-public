# -*- coding: utf-8 -*-
"""T-656: THE ADX KILL-SWITCH ALONE - on (the replica as is) against off (no row ever trending) on the T-653 replica, zero engine.

WHY. FINDINGS T-653.1: the ADX 30/25 kill-switch is the largest single piece of the engine's behaviour and every champion runs it; what was
measured before removed the whole adaptive schedule at once (T-556.7 / T-596 static twin). The gate ALONE, with the adaptive rows kept,
was never isolated. One structural arm, no threshold search (the ranking rule is not engaged). A lab question; nothing goes live.

THE MACHINE. scripts/t653_toy_fidelity.py is IMPORTED, nothing in it is edited, and its own kernel (t653.pair_run) runs every arm: the
arms differ ONLY in the H1 rows handed to it (t653.build_rows, whose ADX switch is a parameter).
  control    t653 S5 as built: adaptive rows, ADX 30/25 (a trending row carries only 'no first order', the geometry stays at the last
             landed normal row, open baskets keep adding and taking), M1 vol-candle and spread gates, market-closed windows, op_stop gap
             ladder; ours = the interleaved walk (shared timers, invalid-stops fallback). PINNED on every cell against the engine document
             (t653.exact_match basket by basket, t653.gaps on income / floor / cycles) exactly as scripts/t640_replica.py pins it; a cell
             whose control misses by more than 0.1 percent is not judged.
  adx_off    THE JUDGED ARM: t653.build_rows(..., adx=False) - every row is a normal row (no row ever trending). Consequence stated: during
             what the control calls a trend the arm opens first orders AND keeps re-scaling step / take / factor every H1 bar (the control
             freezes the geometry at the last normal row). Everything else unchanged.
  gate_only  A DECOMPOSITION, reference only (not scored): the control's rows with every trending row turned into a normal row that
             carries the LAST LANDED NORMAL row's step / take / factor (the base before any normal row) - first orders are allowed in a
             trend, the geometry stays frozen as the control freezes it. adx_off minus gate_only = the re-scaling inside trends.

MONEY AND VERDICT (scripts/t640_replica.py's code, imported): t653.toy_leg -> t508_floor_levers.measure (liquidation income = closed +
terminal floating; piggy floor = t354_short_ladder.piggy_capital on t268_mutual_aid.withdrawal_machine mode tp); yearly = income / years /
floor; trades = orders closed (sum of levels), baskets = closed baskets. Word per leg-era = t640_own_take.word (won / lost / tie with the
band 0.02 x |control yearly| when both incomes >= 0, income-and-floor dominance otherwise) and half_moved; scripts/verdict_table.py per
cell; scripts/leg_or_law.py per era (effect = arm yearly - control yearly, material 0.10); the 7-leg portfolio (t508 _joint_leg) as
reference only.

    python -X utf8 scripts/t656_adx_off.py --mini                          # judged mini-run: EURUSD early, the blocked first orders
    python -X utf8 scripts/t656_adx_off.py --run --symbols AUDCAD,EURCAD   # cells into logs/t656/ (one at a time)
    python -X utf8 scripts/t656_adx_off.py --report --write docs/reports/T656_adx_off.txt
    python -X utf8 scripts/t656_adx_off.py --self-test

leg:ok - every lever verdict here is per leg-era first and the per-leg word comes from scripts/leg_or_law.py; the portfolio is reference.
"""
from __future__ import annotations

import argparse
import gzip
import io
import json
import os
import sys
import time

for _v in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS", "NUMBA_NUM_THREADS"):
    os.environ.setdefault(_v, "1")

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t653_toy_fidelity as T        # noqa: E402  the replica: imported, not edited
import t640_replica as R             # noqa: E402  the wrapper whose control check, money and verdict code are reused

LIVE = T.LIVE
ERAS = T.ERAS
SIDES = T.SIDES
TIE = R.TIE
MATERIAL = R.MATERIAL
ARMS = ("control", "adx_off", "gate_only")
JUDGED = ("adx_off",)
SHOWN = ("adx_off", "gate_only")
MINI = ("EURUSD", "early")
CACHE = os.path.join(ROOT, "logs", "t656")
PRED = [("A1", 0.70, "switching the ADX gate off (adaptive rows kept) lowers the yearly income / piggy floor on at least 14 of 21 leg-eras"),
        ("A2", 0.65, "where it loses, it is the floor that rises (baskets opened in trends hang deeper), not income that falls - income rises "
                     "with the extra baskets on most legs"),
        ("A3", 0.60, "the 7-leg portfolio loses on all three eras"),
        ("A4", 0.60, "the per-leg word is ZAKON or ZAKON PO ZNAKU on at least one era")]
_f = R._f
_d = R._d


# ----------------------------------------------------------------------------- the arms' rows
def rows_of(bars, tn, cfg: dict, side: str) -> dict:
    """{arm: rows} for one side; control and adx_off straight from t653.build_rows, gate_only derived from the control's rows."""
    rc = T.build_rows(bars, tn, cfg, side, True, True)
    ra = T.build_rows(bars, tn, cfg, side, True, False)
    return {"control": rc, "adx_off": ra, "gate_only": gate_only_rows(rc, cfg, side)}


def gate_only_rows(rc: dict, cfg: dict, side: str) -> dict:
    """The control's rows; a trending row becomes a normal row carrying the last landed normal row's step / take / factor index (the
    base values - b_step, b_take, mi 2001 - before any normal row). The kernel applies it exactly as the control keeps the geometry: the
    same values (a value the control rejected is rejected again) and the take re-priced with the same take base."""
    sd = T.SD[side]
    ps, pt, pm = int(cfg["grid_step_base_pips_" + sd]), int(cfg["take_proffit_base_pips_" + sd]), 2001
    st, tk, mi = rc["step"].copy(), rc["take"].copy(), rc["mi"].copy()
    for j in range(rc["at"].size):
        if rc["ofo"][j] == 1:
            ps, pt, pm = int(st[j]), int(tk[j]), int(mi[j])
        else:
            st[j], tk[j], mi[j] = ps, pt, pm
    out = dict(rc, step=st, take=tk, mi=mi, ofo=np.ones_like(rc["ofo"]), trend_rows=0)
    return out


def trend_intervals(rows: dict, n: int) -> np.ndarray:
    """[start, end) tick-index intervals in which the landed row is trending (ofo 0); before the first row the side may open."""
    at, ofo = rows["at"], rows["ofo"]
    out = []
    for j in range(at.size):
        if ofo[j] == 0:
            e = int(at[j + 1]) if j + 1 < at.size else n
            if out and out[-1][1] == int(at[j]):
                out[-1][1] = e
            else:
                out.append([int(at[j]), e])
    return np.array(out, dtype=np.int64).reshape(-1, 2)


def in_intervals(x: np.ndarray, iv: np.ndarray) -> np.ndarray:
    """Boolean: x (sorted or not) lies inside one of the disjoint sorted [s, e) intervals."""
    if iv.size == 0 or x.size == 0:
        return np.zeros(x.size, dtype=bool)
    j = np.searchsorted(iv[:, 0], x, side="right") - 1
    ok = j >= 0
    jj = np.maximum(j, 0)
    return ok & (x < iv[jj, 1])


def flat_intervals(r: dict, n: int) -> tuple:
    """[start, end) tick intervals in which a side of a run was flat, from its closed baskets; the trailing interval only when the side
    ended flat (opens == closed baskets) - with a basket open at the end its open tick is not returned by the kernel. Returns (iv, exact)."""
    o, c = r["open"], r["close"]
    opens = int(r["ctr"]["opens"])
    iv = []
    if o.size:
        if o[0] > 0:
            iv.append((0, int(o[0])))
        for k in range(o.size - 1):
            if o[k + 1] > c[k]:
                iv.append((int(c[k]), int(o[k + 1])))
    exact = opens == o.size
    if exact:
        iv.append((int(c[-1]) if c.size else 0, n))
    return np.array(iv, dtype=np.int64).reshape(-1, 2), exact


def intersect(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    out = []
    i = j = 0
    while i < len(a) and j < len(b):
        s, e = max(a[i][0], b[j][0]), min(a[i][1], b[j][1])
        if s < e:
            out.append((s, e))
        if a[i][1] < b[j][1]:
            i += 1
        else:
            j += 1
    return np.array(out, dtype=np.int64).reshape(-1, 2)


def hour_ranges(iv: np.ndarray, hid: np.ndarray) -> np.ndarray:
    """Tick intervals -> merged inclusive ranges of the tape's hour index."""
    if iv.size == 0:
        return np.zeros((0, 2), dtype=np.int64)
    hr = np.stack([hid[iv[:, 0]], hid[iv[:, 1] - 1]], axis=1)
    hr = hr[np.argsort(hr[:, 0], kind="stable")]
    out = [list(hr[0])]
    for s, e in hr[1:]:
        if s <= out[-1][1] + 1:
            out[-1][1] = max(out[-1][1], e)
        else:
            out.append([s, e])
    return np.array(out, dtype=np.int64)


# ----------------------------------------------------------------------------- per-arm statistics
def arm_stats(tp: dict, runs: dict, trend_iv: np.ndarray, blocked: dict) -> dict:
    """Counts of the run plus the closed baskets it opened inside the control's trending ticks and inside the control's BLOCKED ticks
    (blocked[side] = [start, end) tick intervals in which the control's side was flat under a trending row)."""
    out = {"orders": 0, "baskets": 0, "opens": 0, "adx_episodes": 0, "adx_flat_ticks": 0, "tr_open": 0, "tr_levels": 0, "tr_deep": 0,
           "tr_profit": 0.0, "tr_days": [], "nt_open": 0, "nt_levels": 0, "nt_deep": 0, "nt_profit": 0.0, "nt_days": [], "in_blocked_h": 0,
           "examples": []}
    for s in SIDES:
        r = runs[s]
        lv, pr = r["levels"], r["profit"]
        out["orders"] += int(lv.sum())
        out["baskets"] += int(r["close"].size)
        out["opens"] += int(r["ctr"]["opens"])
        out["adx_episodes"] += int(r["ctr"]["adx_episodes"])
        out["adx_flat_ticks"] += int(r["ctr"]["adx_flat_ticks"])
        m = in_intervals(r["open"], trend_iv)
        days = (tp["tn"][r["close"]] - tp["tn"][r["open"]]) / 86400e9
        for tag, sel in (("tr", m), ("nt", ~m)):
            out[tag + "_open"] += int(sel.sum())
            out[tag + "_levels"] += int(lv[sel].sum())
            out[tag + "_deep"] += int((lv[sel] >= 10).sum())
            out[tag + "_profit"] += float(pr[sel].sum())
            out[tag + "_days"] += days[sel].tolist()
        mb = in_intervals(r["open"], blocked[s])
        out["in_blocked_h"] += int(mb.sum())
        for k in np.nonzero(mb)[0][:3]:
            out["examples"].append((R._ts(tp["tn"][r["open"][k]]), s, int(lv[k]), round(float(pr[k]), 2), round(float(days[k]), 2)))
    for tag in ("tr", "nt"):
        d = out.pop(tag + "_days")
        out[tag + "_days_med"] = float(np.median(d)) if d else None
        out[tag + "_days_max"] = float(np.max(d)) if d else None
    out["examples"].sort()
    out["examples"] = out["examples"][:5]
    return out


# ----------------------------------------------------------------------------- one cell
def cell(sym: str, era: str, views, log=print) -> dict:
    t0 = time.time()
    src = T.sources(sym, era)
    tp = T.tape_inputs(src, log=log)
    real = T.real_row(T.real_doc(sym, era, views))
    years = (T._s(src["b"]) - T._s(src["a"])) / T.YEAR
    flags = dict(T.STAGES[-1][2])
    fl2 = dict(flags, shared=(era == "ours" and flags["vol"]), fallback=(era == "ours"))
    rows = {arm: {} for arm in ARMS}
    for side in SIDES:
        for arm, rw in rows_of(tp["bars"], tp["tn"], src["cfg"], side).items():
            rows[arm][side] = rw
    rc = rows["control"]["long"]
    trend_iv = trend_intervals(rc, tp["N"])
    C = {"sym": sym, "era": era, "window": [src["a"], src["b"]], "years": years, "ticks": tp["N"], "cinfo": tp["cinfo"],
         "doc": src.get("doc") if isinstance(src.get("doc"), str) else None, "arms": {},
         "real": {k: v for k, v in real.items() if k not in ("opens", "closed", "worst")},
         "rows": {"n": int(rc["n_rows"]), "trending": int(rc["trend_rows"]), "trend_ticks": int((trend_iv[:, 1] - trend_iv[:, 0]).sum()) if trend_iv.size else 0,
                  "trend_hours": int(sum(e - s + 1 for s, e in hour_ranges(trend_iv, tp["hid"]))) if trend_iv.size else 0, "hours": int(tp["H"]),
                  "adx_off_trending": int(rows["adx_off"]["long"]["trend_rows"])}}
    legs, runs_all = {}, {}
    for arm in ARMS:
        ts = time.time()
        geod = {side: T.side_geo(tp, src["cfg"], side, rows[arm][side]) for side in SIDES}
        runs = T.pair_run(tp, geod, rows[arm], fl2)
        runs_all[arm] = runs
        if arm == "control":
            ex = T.exact_match(tp, runs, real)
            mo0 = T.money(T.toy_leg(tp, runs), years)
            toy = {"income": mo0["income"], "floor": mo0["floor"], "baskets": sum(int(r["close"].size) for r in runs.values())}
            C["check"] = {"exact": ex, "gap": T.gaps(toy, real), "toy": toy,
                          "doc": {"income": real["income"], "floor": real["floor"], "cycles": real["cycles"], "orders": real["orders"]}}
            blocked, bexact, bhr = {}, {}, {}
            for s in SIDES:
                fiv, bexact[s] = flat_intervals(runs[s], tp["N"])
                blocked[s] = intersect(fiv, trend_iv)
                bhr[s] = hour_ranges(blocked[s], tp["hid"])
            C["blocked"] = {"hours": {s: int(sum(e - b + 1 for b, e in bhr[s])) for s in SIDES}, "exact": bexact,
                            "intervals": {s: int(len(blocked[s])) for s in SIDES},
                            "first": {s: (R._ts(tp["tn"][blocked[s][0][0]]) if blocked[s].size else None) for s in SIDES}}
        leg = T.toy_leg(tp, runs)
        mo = R.money_of(leg, years)
        st = arm_stats(tp, runs, trend_iv, blocked)
        C["arms"][arm] = {"money": mo, "stats": st}
        if arm != "control":
            dv = R.first_divergence(tp, runs_all["control"], runs)
            if dv is not None:
                ev = dv["arm"] or dv["control"]
                dv["open_in_trend"] = bool(in_intervals(np.array([ev[2]]), trend_iv)[0])
                dv["open_at"] = R._ts(tp["tn"][ev[2]])
            C["arms"][arm]["divergence"] = dv
        legs[arm] = leg
        log("[t656] %s %s %-9s income %.0f floor %.0f yearly %s orders %d baskets %d opens %d | adx blocked episodes %d flat ticks %d | "
            "baskets opened in the control's trend %d (levels %d, deep %d, profit %.0f), opened in the control's blocked ticks %d (%.0f s)" % (
                sym, era, arm, mo["income"], mo["floor"], _f(mo["yearly"]), st["orders"], st["baskets"], st["opens"], st["adx_episodes"],
                st["adx_flat_ticks"], st["tr_open"], st["tr_levels"], st["tr_deep"], st["tr_profit"], st["in_blocked_h"], time.time() - ts))
    ck = C["check"]
    C["valid"] = bool(ck["gap"]["income"] <= 0.001 and ck["gap"]["floor"] <= 0.001 and ck["gap"]["cycles"] <= 0.001)
    log("[t656] %s %s CONTROL CHECK: engine document income %.0f / %.0f floor %.0f / %.0f cycles %d / %d; exact baskets %d of %d (%.4f), "
        "max profit diff %.2f -> %s" % (sym, era, ck["toy"]["income"], real["income"], ck["toy"]["floor"], real["floor"], ck["toy"]["baskets"],
                                        real["cycles"], ck["exact"]["hit"], ck["exact"]["n"], ck["exact"]["share"] or 0.0, ck["exact"]["dmax"],
                                        "judged" if C["valid"] else "NOT JUDGED"))
    for arm in SHOWN:
        C["arms"][arm]["word"] = R.word(C["arms"]["control"]["money"], C["arms"][arm]["money"])
        C["arms"][arm]["half"] = R.half_moved(C["arms"]["control"]["money"], C["arms"][arm]["money"])
    C["seconds"] = time.time() - t0
    os.makedirs(CACHE, exist_ok=True)
    with io.open(os.path.join(CACHE, "cell_%s_%s.json" % (sym, era)), "w", encoding="utf-8") as f:
        json.dump(C, f, ensure_ascii=False, indent=1, default=str)
    with gzip.open(os.path.join(CACHE, "legs_%s_%s.json.gz" % (sym, era)), "wt", encoding="utf-8") as f:
        json.dump(legs, f)
    log("[t656] %s %s done in %.0f s" % (sym, era, C["seconds"]))
    del tp, runs_all
    return C


def run_cells(syms, eras, log=print) -> None:
    import t629_side_burden as B
    views = B.load(tuple(syms), log=lambda *a: None) if "ours" in eras else None
    for sym in syms:
        for era in eras:
            cell(sym, era, views, log=log)


def load_cells(syms=LIVE, eras=ERAS) -> dict:
    out = {}
    for sym in syms:
        for era in eras:
            p = os.path.join(CACHE, "cell_%s_%s.json" % (sym, era))
            if os.path.exists(p):
                with io.open(p, encoding="utf-8") as f:
                    out[(sym, era)] = json.load(f)
    return out


def load_legs(sym, era) -> dict:
    with gzip.open(os.path.join(CACHE, "legs_%s_%s.json.gz" % (sym, era)), "rt", encoding="utf-8") as f:
        d = json.load(f)
    for leg in d.values():
        leg["hours"] = [tuple(h) for h in leg["hours"]]
        leg["cycles"] = [tuple(c) for c in leg["cycles"]]
    return d


# ----------------------------------------------------------------------------- verdicts
def judge(C: dict) -> dict:
    import leg_or_law as LL
    out = {}
    for arm in SHOWN:
        for era in ERAS + ("all",):
            eff = {}
            for (sym, e), c in C.items():
                if (era != "all" and e != era) or not c["valid"]:
                    continue
                p, a = c["arms"]["control"]["money"], c["arms"][arm]["money"]
                if p["yearly"] is None or a["yearly"] is None:
                    continue
                eff.setdefault(sym, []).append(a["yearly"] - p["yearly"])
            eff = {s: float(np.mean(v)) for s, v in eff.items()}
            out[(arm, era)] = LL.judge(eff, material=MATERIAL, name="%s %s" % (arm, era)) if len(eff) >= 3 else \
                {"verdict": "fewer than 3 legs (%d) - no word" % len(eff), "effects": eff}
    return out


def portfolio(C: dict) -> dict:
    import t508_floor_levers as F
    out = {}
    for era in ERAS:
        ks = [k for k in C if k[1] == era and C[k]["valid"]]
        if len(ks) < 2:
            continue
        legs = {k: load_legs(*k) for k in ks}
        years = C[ks[0]]["years"]
        row = {arm: R.money_of(F._joint_leg([legs[k][arm] for k in ks]), years) for arm in ARMS}
        for arm in SHOWN:
            row[arm]["word"] = R.word(row["control"], row[arm])
            row[arm]["half"] = R.half_moved(row["control"], row[arm])
        row["n"] = len(ks)
        out[era] = row
    return out


def score(C: dict, J: dict, P: dict) -> list:
    out = []
    V = {k: c for k, c in C.items() if c["valid"]}
    n = len(V)
    words = [c["arms"]["adx_off"]["word"] for c in V.values()]
    nl = words.count("lost")
    st = "NOT SCOREABLE" if n < 21 else ("HIT" if nl >= 14 else "MISS")
    out.append(("A1", st, "adx_off lost on %d of %d judged leg-eras (won %d, tie %d, split %d); needed >= 14" % (
        nl, n, words.count("won"), words.count("tie"), words.count("split"))))
    lost = [(k, c) for k, c in V.items() if c["arms"]["adx_off"]["word"] == "lost"]
    if not lost:
        out.append(("A2", "NOT SCOREABLE", "no lost leg-era"))
    else:
        fl = [k for k, c in lost if c["arms"]["adx_off"]["half"] == "floor"
              and c["arms"]["adx_off"]["money"]["floor"] > c["arms"]["control"]["money"]["floor"]]
        iu = [k for k, c in lost if c["arms"]["adx_off"]["money"]["income"] > c["arms"]["control"]["money"]["income"]]
        iu_all = sum(1 for c in V.values() if c["arms"]["adx_off"]["money"]["income"] > c["arms"]["control"]["money"]["income"])
        c1, c2 = 2 * len(fl) > len(lost), 2 * len(iu) > len(lost)
        st2 = "HIT" if (c1 and c2) else ("MISS" if not (c1 or c2) else "HALF (%s)" % ("floor clause hit, income clause missed" if c1 else
                                                                                        "income clause hit, floor clause missed"))
        out.append(("A2", st2, "of %d lost leg-eras: the floor rose and moved more on %d (%s); income rose on %d (%s); income rose on %d of %d "
                    "judged leg-eras overall" % (len(lost), len(fl), ", ".join("%s %s" % k for k in sorted(fl)) or "none", len(iu),
                                                 ", ".join("%s %s" % k for k in sorted(iu)) or "none", iu_all, n)))
    if len(P) < 3:
        out.append(("A3", "NOT SCOREABLE", "portfolio on %d eras" % len(P)))
    else:
        ws = {e: P[e]["adx_off"]["word"] for e in ERAS}
        out.append(("A3", "HIT" if all(w == "lost" for w in ws.values()) else "MISS", "portfolio words: %s" % ", ".join(
            "%s %s (yearly %s vs %s)" % (e, w, _f(P[e]["adx_off"]["yearly"]), _f(P[e]["control"]["yearly"])) for e, w in ws.items())))
    ws = {e: J[("adx_off", e)]["verdict"] for e in ERAS if ("adx_off", e) in J}
    law = [e for e, w in ws.items() if w.startswith("ЗАКОН")]
    st4 = "NOT SCOREABLE" if len(ws) < 3 else ("HIT" if law else "MISS")
    out.append(("A4", st4, "adx_off words per era: %s" % "; ".join("%s: %s" % (e, w) for e, w in ws.items())))
    return out


# ----------------------------------------------------------------------------- rendering
def vt_rows(c: dict) -> list:
    rows = []
    d1 = c["window"][1]
    for arm in ARMS:
        a = c["arms"][arm]
        m = a["money"]
        cyc = [{"profit": m["closed"], "closed": True, "close_time": d1}, {"profit": m["terminal"], "closed": False, "open_time": ""}]
        rows.append((arm, {"net_profit_liquidation": m["income"], "equity_max_drawdown": m["floor"], "trades": a["stats"]["orders"],
                           "cycles": a["stats"]["baskets"]}, cyc))
    return rows


def _key(kv):
    return (LIVE.index(kv[0][0]), ERAS.index(kv[0][1]))


def mini_lines(c) -> list:
    if c is None:
        return ["(the mini-run cell is not in the cache)"]
    out = []
    ck = c["check"]
    out.append("control check: engine document income %.0f / floor %.0f / cycles %d, control %.0f / %.0f / %d; exact baskets %d of %d, "
               "max profit difference %.2f" % (ck["doc"]["income"], ck["doc"]["floor"], ck["doc"]["cycles"], ck["toy"]["income"],
                                               ck["toy"]["floor"], ck["toy"]["baskets"], ck["exact"]["hit"], ck["exact"]["n"], ck["exact"]["dmax"]))
    rw = c["rows"]
    out.append("rows: %d landed H1 rows, %d trending in the control (%.1f percent), trending hours %d of %d tape hours; adx_off rows trending: %d"
               % (rw["n"], rw["trending"], 100.0 * rw["trending"] / max(rw["n"], 1), rw["trend_hours"], rw["hours"], rw["adx_off_trending"]))
    s0 = c["arms"]["control"]["stats"]
    b = c["blocked"]
    out.append("control: the gate blocked first orders in %d episodes (%d flat ticks), touching %d hours (buy %d, sell %d; first blocked tick %s / %s; "
               "trailing interval known: %s); control baskets opened inside a trending tick: %d, inside a blocked tick: %d (both must be 0)" % (
                   s0["adx_episodes"], s0["adx_flat_ticks"], b["hours"]["long"] + b["hours"]["short"], b["hours"]["long"], b["hours"]["short"],
                   b["first"]["long"], b["first"]["short"], b["exact"], s0["tr_open"], s0["in_blocked_h"]))
    for arm in SHOWN:
        st = c["arms"][arm]["stats"]
        dv = c["arms"][arm].get("divergence")
        out.append("%s: gate episodes %d; baskets opened inside the control's trending ticks %d (closed; levels %d, deep >= 10: %d, profit %.0f, "
                   "days median %s max %s); opened inside the control's BLOCKED ticks (its side flat under a trending row) %d; first ones (open, side, levels, profit, days): %s" % (
                       arm, st["adx_episodes"], st["tr_open"], st["tr_levels"], st["tr_deep"], st["tr_profit"], _f(st["tr_days_med"], 2),
                       _f(st["tr_days_max"], 1), st["in_blocked_h"], "; ".join(str(tuple(x)) for x in st["examples"][:3])))
        out.append("  first divergence from the control %s (event = close tick, side, open tick, levels, profit): control %s, arm %s; its "
                   "basket opened %s, inside a control trend: %s" % (
                       dv["at"] if dv else "NONE", tuple(dv["control"]) if dv and dv["control"] else "-", tuple(dv["arm"]) if dv and dv["arm"] else "-",
                       dv.get("open_at") if dv else "-", dv.get("open_in_trend") if dv else "-"))
        fired = st["adx_episodes"] == 0 and st["in_blocked_h"] > 0 and s0["tr_open"] == 0 and s0["in_blocked_h"] == 0 and s0["adx_episodes"] > 0
        out.append("  JUDGED: the control blocked (%d episodes), the arm has no gate episode and opens %d baskets in the control's blocked ticks: %s"
                   % (s0["adx_episodes"], st["in_blocked_h"], "yes" if fired else "NO"))
    return out


def reading(C: dict, J: dict, P: dict) -> list:
    out = []
    V = {k: c for k, c in C.items() if c["valid"]}
    if not V:
        return ["(no judged cell)"]
    for arm in SHOWN:
        ws = [c["arms"][arm]["word"] for c in V.values()]
        inc_up = sum(1 for c in V.values() if c["arms"][arm]["money"]["income"] > c["arms"]["control"]["money"]["income"])
        fl_up = sum(1 for c in V.values() if c["arms"][arm]["money"]["floor"] > c["arms"]["control"]["money"]["floor"])
        ordr = [c["arms"][arm]["stats"]["orders"] / c["arms"]["control"]["stats"]["orders"] for c in V.values() if c["arms"]["control"]["stats"]["orders"]]
        bkr = [c["arms"][arm]["stats"]["baskets"] / c["arms"]["control"]["stats"]["baskets"] for c in V.values() if c["arms"]["control"]["stats"]["baskets"]]
        out.append("* %s on %d judged leg-eras: won %d, lost %d, tie %d, split %d; income higher on %d, floor higher on %d; orders arm / control "
                   "median %.3f (range %.3f..%.3f), baskets median %.3f" % (
                       arm, len(V), ws.count("won"), ws.count("lost"), ws.count("tie"), ws.count("split"), inc_up, fl_up,
                       float(np.median(ordr)), min(ordr), max(ordr), float(np.median(bkr))))
    tr = [(c["arms"]["adx_off"]["stats"]["tr_levels"] / max(c["arms"]["adx_off"]["stats"]["tr_open"], 1),
           c["arms"]["adx_off"]["stats"]["nt_levels"] / max(c["arms"]["adx_off"]["stats"]["nt_open"], 1)) for c in V.values()
          if c["arms"]["adx_off"]["stats"]["tr_open"]]
    if tr:
        deeper = sum(1 for a, b in tr if a > b)
        out.append("* adx_off: baskets opened inside the control's trends hold more knees (mean levels) than the arm's other baskets on %d of %d "
                   "leg-eras (median %.2f vs %.2f)" % (deeper, len(tr), float(np.median([a for a, _ in tr])), float(np.median([b for _, b in tr]))))
    for era, row in P.items():
        out.append("* portfolio %s (reference): control yearly %s, adx_off %s (%s), gate_only %s (%s)" % (
            era, _f(row["control"]["yearly"]), _f(row["adx_off"]["yearly"]), row["adx_off"]["word"], _f(row["gate_only"]["yearly"]),
            row["gate_only"]["word"]))
    out += READING_EXTRA
    return out


READING_EXTRA: list = []      # the hand-written reading, filled after the numbers are seen (render reads logs/t656/reading.txt)


def render(C: dict, mini=None, stamp: str = "") -> str:
    import verdict_table as VT
    import leg_or_law as LL
    J = judge(C)
    P = portfolio(C)
    S = score(C, J, P)
    L = []
    A = L.append
    A("ПРОИСХОЖДЕНИЕ: scripts/t656_adx_off.py --report, %s (by date); imports scripts/t653_toy_fidelity.py (not edited): sources, tape_inputs," % stamp)
    A("  build_rows (its ADX switch), side_geo, pair_run (t653's own kernel runs every arm), toy_leg, real_row, exact_match, gaps; reuses")
    A("  scripts/t640_replica.py's control check, money (t508_floor_levers.measure: piggy floor t354_short_ladder.piggy_capital on")
    A("  t268_mutual_aid.withdrawal_machine mode tp, liquidation income) and verdict code (t640_own_take.word / half_moved, first_divergence);")
    A("  scripts/leg_or_law.py, scripts/verdict_table.py; cells logs/t656/cell_*.json. Tie band %.2f x |control yearly|, material %.2f." % (TIE, MATERIAL))
    A("T-656: THE ADX KILL-SWITCH ALONE - control (ADX 30/25 on) against adx_off (no row ever trending) on the faithful replica, 7 legs x 3 eras")
    A("  eras: early 2010-05-20..2014-12-01, mid 2015-01-20..2022-05-01 (T-629 farm documents, per-side walk), ours 2022-06-01..2026-07-15")
    A("  (T215_ROBO controls, interleaved walk). A hypothetical switch of the EA's gate, a lab question: nothing goes live.")
    A("")
    A("1. THE ARMS AS RUN (choices stated)")
    for line in ARMS_TEXT:
        A("  " + line)
    A("")
    A("2. CONTROL REPRODUCTION (the control is t653's kernel on the replica's own rows; against the engine document: t653.exact_match = same")
    A("   side, open second, close second, levels; gaps = |control - document| / |document|)")
    A("leg     era   | doc income   floor cycles orders | control income   floor cycles | exact baskets          dmax | gaps i/f/c        | judged")
    for (sym, era), c in sorted(C.items(), key=_key):
        ck = c["check"]
        A("%-7s %-5s | %10.0f %7.0f %6d %6d | %14.0f %7.0f %6d | %5d of %5d (%.4f) %5.2f | %.3f %.3f %.3f | %s" % (
            sym, era, ck["doc"]["income"], ck["doc"]["floor"], ck["doc"]["cycles"], ck["doc"]["orders"], ck["toy"]["income"],
            ck["toy"]["floor"], ck["toy"]["baskets"], ck["exact"]["hit"], ck["exact"]["n"], ck["exact"]["share"] or 0.0, ck["exact"]["dmax"],
            ck["gap"]["income"], ck["gap"]["floor"], ck["gap"]["cycles"], "yes" if c["valid"] else "NO"))
    nv = sum(1 for c in C.values() if c["valid"])
    A("  judged = income, floor and cycles within 0.1 percent of the document: %d of %d cells." % (nv, len(C)))
    A("")
    if mini is not None:
        A("3. THE JUDGED MINI-RUN (%s %s, run first; the numbers are the cell's own)" % mini)
        for line in mini_lines(C.get(mini)):
            A("  " + line)
        A("")
    A("4. WHERE THE GATE FIRES (per leg-era; trend = hours whose landed row is trending in the control; blocked = control episodes of a flat")
    A("   side refused by a trending row and the hours they cover; in-trend = closed baskets the arm OPENED inside a control trend: count, mean")
    A("   knees, deep = 10 knees or more, booked profit, median days open; other = the arm's remaining closed baskets; in blk ticks = closed")
    A("   baskets the arm opened while the control's side was flat under a trending row)")
    A("leg     era   | trend h   share | ctl episodes blk h | adx_off in-trend  knees deep  profit  days | other knees deep | gate_only in-trend  profit | in blk ticks off/gate")
    for (sym, era), c in sorted(C.items(), key=_key):
        rw, s0 = c["rows"], c["arms"]["control"]["stats"]
        sa, sg = c["arms"]["adx_off"]["stats"], c["arms"]["gate_only"]["stats"]
        bh = c["blocked"]["hours"]["long"] + c["blocked"]["hours"]["short"]
        A("%-7s %-5s | %7d %6.3f | %12d %5d | %16d %6.2f %4d %7.0f %5s | %5.2f %4d | %18d %7.0f | %6d / %d" % (
            sym, era, rw["trend_hours"], rw["trend_hours"] / max(rw["hours"], 1), s0["adx_episodes"], bh, sa["tr_open"],
            sa["tr_levels"] / max(sa["tr_open"], 1), sa["tr_deep"], sa["tr_profit"], _f(sa["tr_days_med"], 2),
            sa["nt_levels"] / max(sa["nt_open"], 1), sa["nt_deep"], sg["tr_open"], sg["tr_profit"], sa["in_blocked_h"], sg["in_blocked_h"]))
    A("")
    A("5. THE VERDICT TABLE (paired, per leg-era: arm against control on the SAME replica, tape and window; income = liquidation, floor = piggy,")
    A("   yearly = income / years / floor; trades = orders closed (sum of levels), bk = closed baskets; word = t640_own_take.word; half = the")
    A("   half that moved more, relative; d = arm minus control, percent of a positive base). adx_off is judged, gate_only is a decomposition.")
    A("leg     era   | control income   floor yearly orders    bk | adx_off yearly d income      d floor     orders word  half   | gate_only yearly d income      d floor     orders word  half")
    for (sym, era), c in sorted(C.items(), key=_key):
        p = c["arms"]["control"]
        pm = p["money"]
        seg = []
        for arm in SHOWN:
            a = c["arms"][arm]
            m = a["money"]
            seg.append("%14s %-12s %-12s %6d %-5s %-6s" % (_f(m["yearly"]), _d(m["income"] - pm["income"], pm["income"]),
                                                       _d(m["floor"] - pm["floor"], pm["floor"]), a["stats"]["orders"], a["word"], a["half"]))
        A("%-7s %-5s | %14.0f %7.0f %6s %6d %5d | %s | %s%s" % (sym, era, pm["income"], pm["floor"], _f(pm["yearly"]), p["stats"]["orders"],
                                                         p["stats"]["baskets"], seg[0], seg[1], "" if c["valid"] else "  (NOT JUDGED)"))
    A("")
    A("   paired count (judged cells): won / lost / tie / split")
    for arm in SHOWN:
        parts = []
        for era in ERAS + ("all",):
            ws = [c["arms"][arm]["word"] for (s, e), c in C.items() if c["valid"] and (era == "all" or e == era)]
            parts.append("%s %d/%d/%d/%d" % (era, ws.count("won"), ws.count("lost"), ws.count("tie"), ws.count("split")))
        A("   %-9s %s" % (arm, "; ".join(parts)))
    A("")
    A("6. PER-LEG WORD (scripts/leg_or_law.judge on the judged cells; effect = arm yearly minus control yearly; 'all' = mean over the leg's eras)")
    rows = [j for j in J.values() if "n_legs" in j]
    if rows:
        A(LL.render(rows))
    for k, j in J.items():
        if "n_legs" not in j:
            A("  %s %s: %s" % (k[0], k[1], j["verdict"]))
    A("  effects per leg (arm yearly - control yearly):")
    for (arm, era), j in J.items():
        A("  %-9s %-5s %s" % (arm, era, "  ".join("%s %+.3f" % (s, v) for s, v in sorted(j["effects"].items()))))
    A("")
    A("7. THE 7-LEG PORTFOLIO PER ERA (t508 _joint_leg on one account; REFERENCE, not the verdict)")
    A("era   | arm       | income   floor yearly  baskets | d income   d floor  word  half")
    for era, row in P.items():
        for arm in ARMS:
            m = row[arm]
            ex = "" if arm == "control" else "| %+9.0f %+9.0f %-5s %s" % (m["income"] - row["control"]["income"], m["floor"] - row["control"]["floor"],
                                                                         m["word"], m["half"])
            A("%-5s | %-9s | %7.0f %7.0f %6s %8d %s" % (era, arm, m["income"], m["floor"], _f(m["yearly"]), m["events"], ex))
    A("")
    A("8. PREDICTIONS (docs/tasks.yaml T-656 predict_1104, written 04.11.2026 00:38 before any number; ZAKON = the leg_or_law word ЗАКОН)")
    pd_ = {p[0]: p for p in PRED}
    for cid, st, why in S:
        A("  %s p=%.2f %s: %s -> %s" % (cid, pd_[cid][1], st, pd_[cid][2], why))
    A("")
    A("9. READING")
    for line in reading(C, J, P):
        A("  " + line)
    A("")
    A("10. THE ONE TABLE PER LEG-ERA (scripts/verdict_table.py; control = the replica; its words need a win under BOTH extremes of the cut)")
    A("   cost book: the replica pays what the engine document paid - fills at bid / ask of the tape, commission 0.001 percent per deal,")
    A("   spec swap per order per rollover (Thursday x3); the header line below is the helper's own (no card passed: the arms are replica runs)")
    for (sym, era), c in sorted(C.items(), key=_key):
        A("")
        A("## %s %s%s" % (sym, era, "" if c["valid"] else " (NOT JUDGED: the control check failed)"))
        A(VT.render(vt_rows(c), date_to=c["window"][1], deposit=1e12, title="%s %s, %s..%s" % (sym, era, c["window"][0], c["window"][1])).rstrip())
    return "\n".join(L) + "\n"


ARMS_TEXT = [
    "control: t653 S5 as built - adaptive H1 rows (vol_ratio step / take / factor, rejection per field, open-stamp look-ahead, re-pricing),",
    "  ADX 30/25 kill-switch (a trending row: no first order on either side, geometry frozen at the last landed normal row, open baskets",
    "  keep adding and taking), M1 vol-candle and spread gates, market-closed windows, the op_stop gap ladder; ours = the interleaved walk.",
    "adx_off (JUDGED): t653.build_rows(adx=False) - every landed row is a normal row; first orders are allowed whatever the ADX, and inside",
    "  what the control calls a trend the step / take / factor keep following vol_ratio every H1 bar (the control freezes them). The vol,",
    "  spread and market-closed gates, the ladder, the stamps (the same landed rows, the same tick each applies from) are unchanged.",
    "gate_only (DECOMPOSITION, not scored): the control's rows, a trending row turned into a normal row carrying the last landed normal",
    "  row's step / take / factor - first orders allowed in a trend, geometry frozen as the control freezes it. adx_off - gate_only = the",
    "  effect of re-scaling inside trends; gate_only - control = the gate on first orders alone.",
    "Every arm runs t653's own kernel (pair_run); only the rows differ. Money and words as scripts/t640_replica.py.",
]


# ----------------------------------------------------------------------------- self-test
def self_test() -> int:
    import pandas as pd
    fails = []

    def check(cond, msg):
        print(("ok   " if cond else "FAIL ") + msg)
        if not cond:
            fails.append(msg)

    point = 1e-5
    cfg = {"grid_step_base_pips_buy": 10, "grid_add_pips_base_buy": 0, "grid_level_base_buy": 6, "grid_level2_start_base_buy": 0,
           "grid_level2_add_pips_base_buy": 0, "grid_level3_base_buy": 0, "grid_level3_add_pips_base_buy": 0, "grid_stop_base_buy": 0,
           "take_proffit_base_pips_buy": 10, "take_proffit_level1_base_buy": 0, "take_proffit_level1_corr_base_buy": 0,
           "take_proffit_level2_base_buy": 0, "take_proffit_level2_corr_base_buy": 0, "take_proffit_level3_base_buy": 0,
           "take_proffit_level3_fix_pips_base_buy": 0, "mult_start_base_buy": 2, "multi_lots_factor_base_buy": 2.0,
           "multi_lots_level2_start_base_buy": 0, "multi_lots_level2_corr_base_buy": 0.0, "multi_lots_level3_base_buy": 0,
           "multi_lots_level3_corr_base_buy": 0.0, "mult4_base_buy": 0, "mult4_add_base_buy": 0.0, "mult_stop_base_buy": 0,
           "max_lot_base_buy": 3.0, "max_open_orders_base_buy": 15, "lots_base_buy": 0.01}
    cfg.update({k.replace("_buy", "_sell"): v for k, v in list(cfg.items())})

    # 1. rows: a strong monotonic trend makes ADX > 30; the control has trending rows, adx_off none, the same stamps, the same normal rows
    nb_ = 120
    alt = 0.0010 * ((-1.0) ** np.arange(40))                          # choppy: the ADX of 100 at bar 1 decays below 25
    up = np.concatenate([alt, np.full(40, 0.0030), alt])                # then a straight trend lifts it above 30
    cl = 1.0 + np.cumsum(up)
    hb = pd.DataFrame({"time": np.arange(nb_) * 3600, "open": cl - up, "high": cl + 0.0010, "low": cl - 0.0010, "close": cl})
    tnr = (np.arange(0, nb_ * 3600, 600) * 10 ** 9).astype(np.int64)
    rw = rows_of(hb, tnr, cfg, "long")
    rc, ra, rg = rw["control"], rw["adx_off"], rw["gate_only"]
    check(rc["trend_rows"] > 0 and ra["trend_rows"] == 0 and int((ra["ofo"] == 0).sum()) == 0,
          "rows: the trend makes %d trending control rows; adx_off has none" % rc["trend_rows"])
    m = rc["ofo"] == 1
    check(np.array_equal(rc["at"], ra["at"]) and np.array_equal(rc["step"][m], ra["step"][m]) and np.array_equal(rc["take"][m], ra["take"][m])
          and np.array_equal(rc["mi"][m], ra["mi"][m]), "rows: adx_off = the control's stamps and the control's normal rows unchanged")
    check(bool(np.any(ra["step"][~m] > 0)), "rows: adx_off's rows inside the trend carry real geometry (re-scaled), the control's carry 0")
    jj = [k for k in range(1, rc["ofo"].size) if rc["ofo"][k] == 0 and rc["ofo"][k - 1] == 1]
    j = jj[0] if jj else 0
    check(j > 0 and int((rg["ofo"] == 0).sum()) == 0 and rg["step"][j] == rc["step"][j - 1] and rg["take"][j] == rc["take"][j - 1] and rg["mi"][j] == rc["mi"][j - 1]
          and np.array_equal(rg["step"][m], rc["step"][m]), "rows: gate_only = the control's rows, a trending row carries the last normal row")
    rg0 = gate_only_rows({"at": np.array([1, 2]), "ofo": np.array([0, 1]), "step": np.array([0, 12]), "take": np.array([0, 9]),
                          "mi": np.array([0, 500]), "n_rows": 2, "trend_rows": 1, "vr_med": 1.0}, cfg, "long")
    check(rg0["step"].tolist() == [10, 12] and rg0["take"].tolist() == [10, 9] and rg0["mi"].tolist() == [2001, 500],
          "rows: gate_only before any normal row carries the base step / take / factor")

    # 2. intervals
    iv = trend_intervals({"at": np.array([3, 5, 8, 9]), "ofo": np.array([0, 0, 1, 0])}, 12)
    check(iv.tolist() == [[3, 8], [9, 12]], "trend intervals: adjacent trending rows merge, the last runs to the end (%s)" % iv.tolist())
    check(in_intervals(np.array([2, 3, 7, 8, 11]), iv).tolist() == [False, True, True, False, True], "in_intervals: [s, e)")
    fr = {"open": np.array([0, 4, 9]), "close": np.array([2, 6, 10]), "ctr": {"opens": 3}}
    fiv, ex = flat_intervals(fr, 12)
    check(fiv.tolist() == [[2, 4], [6, 9], [10, 12]] and ex, "flat intervals between baskets and the trailing one when the side ends flat")
    fiv2, ex2 = flat_intervals(dict(fr, ctr={"opens": 4}), 12)
    check(fiv2.tolist() == [[2, 4], [6, 9]] and not ex2, "flat intervals: a basket open at the end -> no trailing interval, flagged")
    check(intersect(fiv, iv).tolist() == [[3, 4], [6, 8], [10, 12]], "intersection of flat and trending intervals")
    hid = np.array([0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5])
    check(hour_ranges(np.array([[3, 4], [6, 8], [10, 12]]), hid).tolist() == [[1, 1], [3, 3], [5, 5]], "hour ranges of tick intervals")

    # 3. the kernel: a trending row blocks the reopen in the control, adx_off / gate_only reopen on the same tick; no trend = control
    def mk(prices_bid, spread_pts=10, t0=10 ** 18, dt_ns=3600 * 10 ** 9):
        bid = np.array(prices_bid, dtype=float)
        ask = bid + spread_pts * point
        tn = t0 + np.arange(bid.size, dtype=np.int64) * dt_ns
        hours = tn // (3600 * 10 ** 9)
        uh, hid_ = np.unique(hours, return_inverse=True)
        return {"tn": tn, "bid": bid, "ask": ask, "rng": T._m1_range(tn, bid, point), "spr": np.full(bid.size, spread_pts, dtype=np.int64),
                "mod": ((tn // 60000000000) % 1440).astype(np.int64), "hid": hid_.astype(np.int64), "H": int(uh.size), "N": int(bid.size),
                "point": point, "digits": 5, "t_end": int(tn[-1]) + 1, "hour_s": uh * 3600}

    def geo_for(side, rows):
        steps = {10} | set(int(x) for x in rows["step"][rows["ofo"] == 1])
        takes = {10} | set(int(x) for x in rows["take"][rows["ofo"] == 1])
        mis = {2001} | set(int(x) for x in rows["mi"][rows["ofo"] == 1])
        g = T.geometry(cfg, side, steps, takes, mis, 2.0)
        g.update({"buy": side == "long", "C": 100000.0, "lot0": 0.01, "b_step": 10, "b_take": 10, "b_mi": 2001,
                  "swR": np.zeros(0, dtype=np.int64), "swC": np.zeros(1), "swpts": 0.0})
        return g

    nf = dict(adaptive=1, adx=1, vol=0, closed=0)
    tpk = mk([1.0, 1.0004, 1.0008, 1.0030, 1.0031, 1.0060, 1.0061, 1.0090])
    r_ctl = {"at": np.array([2, 6]), "ofo": np.array([0, 1]), "step": np.array([0, 10]), "take": np.array([0, 10]), "mi": np.array([0, 2001]),
             "n_rows": 2, "trend_rows": 1, "vr_med": 1.0}
    r_off = dict(r_ctl, ofo=np.array([1, 1]), step=np.array([10, 10]), take=np.array([10, 10]), mi=np.array([2001, 2001]), trend_rows=0)
    r_go = gate_only_rows(r_ctl, cfg, "long")
    out = {}
    for name, rr in (("control", r_ctl), ("adx_off", r_off), ("gate_only", r_go)):
        for nbx in (True, False):
            out[(name, nbx)] = T.side_run(tpk, geo_for("long", rr), rr, nf, use_numba=nbx)
    for nbx in (True, False):
        c0, a0, g0 = out[("control", nbx)], out[("adx_off", nbx)], out[("gate_only", nbx)]
        check(c0["close"].tolist() == [3, 7] and c0["open"].tolist() == [0, 6] and c0["ctr"]["adx_episodes"] == 1 and c0["ctr"]["adx_flat_ticks"] == 3,
              "kernel control: the take at tick 3, the reopen blocked by the trending row on ticks 3-5 (one episode), the reopen at tick 6 "
              "once the normal row lands (numba=%s; closes %s opens %s)" % (nbx, c0["close"].tolist(), c0["open"].tolist()))
        check(a0["open"].tolist()[:2] == [0, 3] and a0["ctr"]["adx_episodes"] == 0 and a0["ctr"]["opens"] > c0["ctr"]["opens"],
              "kernel adx_off: the same-tick reopen at tick 3 inside the control's trend, no gate episode (numba=%s; opens %s)" % (nbx, a0["open"].tolist()))
        check(np.array_equal(a0["open"], g0["open"]) and np.array_equal(a0["close"], g0["close"]) and np.array_equal(a0["profit"], g0["profit"]),
              "kernel gate_only = adx_off when the trend carries the same geometry (numba=%s)" % nbx)
    c0 = out[("control", True)]
    iv_k = trend_intervals(r_ctl, tpk["N"])
    fiv_k, _ = flat_intervals(c0, tpk["N"])
    bh = {"long": intersect(fiv_k, iv_k), "short": np.zeros((0, 2), dtype=np.int64)}
    zero = {"open": np.zeros(0, dtype=np.int64), "close": np.zeros(0, dtype=np.int64), "levels": np.zeros(0, dtype=np.int64),
            "profit": np.zeros(0), "ctr": {k: 0 for k in T.CTR}}
    sa = arm_stats(tpk, {"long": out[("adx_off", True)], "short": zero}, iv_k, bh)
    sc = arm_stats(tpk, {"long": c0, "short": zero}, iv_k, bh)
    check(bh["long"].tolist() == [[3, 6]] and hour_ranges(bh["long"], tpk["hid"]).tolist() == [[3, 5]] and sa["in_blocked_h"] == 2 and sa["tr_open"] == 2 and sc["tr_open"] == 0 and sc["in_blocked_h"] == 0,
          "proof counters: the control's blocked hours 3-5, adx_off opens 2 baskets there (ticks 3 and 5), the control none (%s)" % bh["long"].tolist())
    # no trending row anywhere: all three arms = the control bit for bit
    r_nt = dict(r_ctl, ofo=np.array([1, 1]), step=np.array([12, 10]), take=np.array([8, 10]), mi=np.array([500, 2001]), trend_rows=0)
    walk = mk(list(1.0 + 0.004 * np.sin(np.arange(300) / 7.0) + 0.0007 * np.cos(np.arange(300) / 1.3)), dt_ns=600 * 10 ** 9)
    base = T.side_run(walk, geo_for("long", r_nt), r_nt, dict(nf, closed=1, ladder=1))
    r_nt_go = gate_only_rows(r_nt, cfg, "long")
    same = T.side_run(walk, geo_for("long", r_nt_go), r_nt_go, dict(nf, closed=1, ladder=1))
    check(all(np.array_equal(base[k], same[k]) for k in ("open", "close", "levels", "profit", "fl", "mg")) and base["ctr"] == same["ctr"],
          "no trending row: gate_only rows = the control's, the run bit-identical")
    # 4. words (t640's verdict code)
    p = {"income": 100.0, "floor": 100.0, "yearly": 1.0}
    check(R.word(p, {"income": 101.0, "floor": 100.0, "yearly": 1.01}) == "tie" and R.word(p, {"income": 110.0, "floor": 100.0, "yearly": 1.1}) == "won"
          and R.word(p, {"income": 90.0, "floor": 100.0, "yearly": 0.9}) == "lost", "words: tie band 0.02 x the control yearly")
    check(R.half_moved(p, {"income": 101.0, "floor": 130.0}) == "floor" and R.half_moved(p, {"income": 70.0, "floor": 101.0}) == "income",
          "half moved: the relatively larger move")
    # 5. scoring on a constructed result
    def fake(word, di, dfl):
        cm = {"income": 100.0, "floor": 100.0, "yearly": 0.25}
        am = {"income": 100.0 + di, "floor": 100.0 + dfl, "yearly": 0.25 * (100.0 + di) / (100.0 + dfl)}
        return {"valid": True, "arms": {"control": {"money": cm}, "adx_off": {"money": am, "word": word, "half": R.half_moved(cm, am)}}}
    Cf = {(s, e): fake("lost", 5.0, 40.0) for s in LIVE for e in ERAS}
    Pf = {e: {"control": {"yearly": 0.2}, "adx_off": {"yearly": 0.1, "word": "lost"}} for e in ERAS}
    Jf = {("adx_off", e): {"verdict": "ЗАКОН" if e == "mid" else "НИЧЕГО"} for e in ERAS}
    sc_ = dict((a, s) for a, s, _ in score(Cf, Jf, Pf))
    check(sc_ == {"A1": "HIT", "A2": "HIT", "A3": "HIT", "A4": "HIT"}, "score: all four hit on a constructed all-lost, floor-up, law result (%s)" % sc_)
    Cf2 = {(s, e): fake("lost" if s in LIVE[:3] else "won", -30.0, 1.0) for s in LIVE for e in ERAS}
    Pf2 = dict(Pf, mid={"control": {"yearly": 0.2}, "adx_off": {"yearly": 0.3, "word": "won"}})
    sc2 = dict((a, s) for a, s, _ in score(Cf2, {("adx_off", e): {"verdict": "НИЧЕГО"} for e in ERAS}, Pf2))
    check(sc2 == {"A1": "MISS", "A2": "MISS", "A3": "MISS", "A4": "MISS"}, "score: all four miss on the reverse (%s)" % sc2)
    print("self-test: %d failures" % len(fails))
    return 1 if fails else 0


# ----------------------------------------------------------------------------- main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--mini", action="store_true", help="the judged mini-run: %s %s" % MINI)
    ap.add_argument("--run", action="store_true", help="run the cells (--symbols, --eras) into logs/t656/")
    ap.add_argument("--report", action="store_true", help="render the cached cells")
    ap.add_argument("--symbols")
    ap.add_argument("--eras")
    ap.add_argument("--write")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.mini:
        run_cells((MINI[0],), (MINI[1],))
        C = load_cells((MINI[0],), (MINI[1],))
        print("\n".join(mini_lines(C.get(MINI))))
        return 0
    syms = tuple(a.symbols.split(",")) if a.symbols else LIVE
    eras = tuple(a.eras.split(",")) if a.eras else ERAS
    if a.run:
        run_cells(syms, eras)
        return 0
    if a.report:
        C = load_cells(syms, eras)
        rp = os.path.join(CACHE, "reading.txt")
        if os.path.exists(rp):
            with io.open(rp, encoding="utf-8") as f:
                READING_EXTRA[:] = [x.rstrip("\n") for x in f if x.strip()]
        txt = render(C, mini=MINI if MINI in C else None, stamp=R._stamp())
        print(txt)
        if a.write:
            with io.open(os.path.join(ROOT, a.write), "w", encoding="utf-8") as f:
                f.write(txt)
            print("[t656] wrote %s" % a.write)
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
