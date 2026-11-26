# -*- coding: utf-8 -*-
"""T-676: SEASONAL WINDOWS WITH CLOSE-OUT on the T-653 replica (docs/tasks.yaml T-676, the operator 18.11.2026).

WHY. The operator's direction one: find the parts of the year when running Nevod pays and sit the rest out, with the
close-out rule at the end of each trading window (no new baskets in the last 28 days, open baskets live to TP).
A month or quarter named BEFORE the measurement is a list, and lists do not transfer - the arms are FIXED here and the
measurement names the windows, judged per leg per era against seeded placebos of the same length.

INSTRUMENT: the T-675 machinery (scripts/t675_forum.py over the t668 kernel), same 7 live legs x 3 eras, money =
t640_replica.money_of (piggy floor). CONTROL cells are READ from logs/t675 (already pinned to the T-668 cell and the
identity rebuild) - the replica did not change.

ARMS (fixed 18.11.2026 before the mini-run; a block masks NEW basket opens on both sides, adds untouched):
  mMM      month M=01..12, free-running: opens allowed in month M of every year.
  qQ       quarter Q=1..4, free-running.
  mMMc     the same month with the CLOSE-OUT: no new baskets in the last 28 days of each allowed stretch (for a month:
           opens only in the first ~2-3 days - the cost of the operator's rule, measured apart, accept item 5).
  qQc      the same quarter with the close-out.
  pLoN     placebo for length L=1 (months) / L=3 (quarters), form o (open): a seeded contiguous calendar stretch of L
           months (calendar-anchored, may cross the year boundary), N=1..20.
  pLcN     the same stretches with the close-out applied.
Verdicts per leg per era (scripts/leg_or_law.py word); a window beats its placebo family when its yearly income is above
the family's 90th percentile on that leg-era.

    python -X utf8 scripts/t676_seasons.py --mini            # judged mini-run: AUDCAD early (control, m06, m06c, p1o01)
    python -X utf8 scripts/t676_seasons.py --run --arms months|months_c|quarters|quarters_c|placebos [--only AUDCAD:early,..]
    python -X utf8 scripts/t676_seasons.py --report --write docs/reports/T676_seasons.txt
    python -X utf8 scripts/t676_seasons.py --self-test

leg:ok - per leg-era first; pooled is reference only. table:ok - the report carries trades and both halves of income/floor.
rank:ok - windows are compared to placebos of the same length; no month is selected before the measurement.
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

import t675_forum as F  # noqa: E402

LIVE, ERAS = F.LIVE, F.ERAS
CACHE = os.path.join(ROOT, "logs", "t676")
DAY = 86400
SEED = 676
CLOSEOUT_D = 28
MONTHS = tuple(range(1, 13))
QUARTERS = ((1, 2, 3), (4, 5, 6), (7, 8, 9), (10, 11, 12))


def arm_months(arm: str) -> tuple | None:
    """Months of a window/placebo arm, or None."""
    if arm.startswith("m") and len(arm) >= 3 and arm[1:3].isdigit():
        return (int(arm[1:3]),)
    if arm.startswith("q") and len(arm) >= 2 and arm[1] in "1234":
        return QUARTERS[int(arm[1]) - 1]
    if arm.startswith("p") and len(arm) == 5:
        L, seed = int(arm[1]), int(arm[3:])
        rng = np.random.default_rng(SEED * 100000 + L * 1000 + seed)
        start = int(rng.integers(1, 13))
        return tuple(sorted((start - 1 + i) % 12 + 1 for i in range(L)))
    return None


def is_closeout(arm: str) -> bool:
    return arm.endswith("c")


def block_mask(tp, months: tuple, closeout: bool) -> np.ndarray:
    """Block NEW opens (both sides) outside the calendar window; with closeout also in the last CLOSEOUT_D days of
    every allowed stretch."""
    hs = np.asarray(tp["hour_s"], dtype=np.int64)
    # vectorized month of hour through datetime64 months-since-epoch
    marr = hs.astype("datetime64[s]").astype("datetime64[M]").astype(np.int64) % 12 + 1
    allowed = np.isin(marr, np.asarray(months, dtype=np.int64))
    blk = ~allowed
    if closeout:
        n = len(hs)
        i = 0
        while i < n:
            if not allowed[i]:
                i += 1
                continue
            j = i
            while j + 1 < n and allowed[j + 1]:
                j += 1
            # stretch [i, j]; block its last CLOSEOUT_D days, measured from the hour AFTER the stretch's end
            edge = hs[j] + 3600 - CLOSEOUT_D * DAY
            for k in range(i, j + 1):
                if hs[k] >= edge:
                    blk[k] = True
            i = j + 1
    return np.stack([blk, blk])


def _path(sym, era, arm):
    return os.path.join(CACHE, "%s_%s_%s.json.gz" % (sym, era, arm))


def done(sym, era, arm):
    if arm == "control":
        return F.done(sym, era, "control")
    return os.path.exists(_path(sym, era, arm))


def save(sym, era, arm, rec, leg):
    os.makedirs(CACHE, exist_ok=True)
    tmp = _path(sym, era, arm) + ".%d.tmp" % os.getpid()
    with gzip.open(tmp, "wt", encoding="utf-8") as f:
        json.dump({"rec": rec, "leg": leg}, f)
    os.replace(tmp, _path(sym, era, arm))


def cell(sym: str, era: str, views, arms: list, log=print) -> None:
    todo = [a for a in arms if not done(sym, era, a)]
    if not todo:
        log("[t676] %s %s: all %d arms cached" % (sym, era, len(arms)))
        return
    t0 = time.time()
    src, tp, real, years, fl2, rowsd, geod = F.P._setup(sym, era, views, log)
    H_ = int(tp["H"])
    for arm in todo:
        if arm == "control":
            continue
        ts = time.time()
        months = arm_months(arm)
        if months is None:
            raise ValueError(arm)
        blk = block_mask(tp, months, is_closeout(arm))
        rec, leg, runs = F.run_arm(tp, geod, rowsd, fl2, blk, years)
        rec["months"] = list(months)
        rec["closeout"] = is_closeout(arm)
        save(sym, era, arm, rec, leg)
        m = rec["money"]
        log("[t676] %s %s %-6s income %.0f floor %.0f yearly %s orders %d baskets %d hangs720 %d | blocked %.3f (%.0f s)" % (
            sym, era, arm, m["income"], m["floor"], F._f(m["yearly"]), rec["stats"]["orders"], rec["stats"]["baskets"],
            rec["hangs"]["h720"], float(blk[0].mean()), time.time() - ts))
    log("[t676] %s %s done in %.0f s" % (sym, era, time.time() - t0))


def load(sym, era, arm):
    src = F if arm == "control" else None
    with gzip.open(F._path(sym, era, arm) if arm == "control" else _path(sym, era, arm), "rt", encoding="utf-8") as f:
        d = json.load(f)
    d["leg"]["hours"] = [tuple(h) for h in d["leg"]["hours"]]
    d["leg"]["cycles"] = [tuple(c) for c in d["leg"]["cycles"]]
    return d


def _rec(sym, era, arm):
    return load(sym, era, arm)["rec"] if done(sym, era, arm) else None


def arm_list(kind: str) -> list:
    if kind == "months":
        return ["m%02d" % m for m in MONTHS]
    if kind == "months_c":
        return ["m%02dc" % m for m in MONTHS]
    if kind == "quarters":
        return ["q%d" % q for q in (1, 2, 3, 4)]
    if kind == "quarters_c":
        return ["q%dc" % q for q in (1, 2, 3, 4)]
    if kind == "placebos1":
        return ["p1o%02d" % s for s in range(1, 21)] + ["p1c%02d" % s for s in range(1, 21)]
    if kind == "placebos3":
        return ["p3o%02d" % s for s in range(1, 21)] + ["p3c%02d" % s for s in range(1, 21)]
    if kind == "placebos":
        return arm_list("placebos1") + arm_list("placebos3")
    raise ValueError(kind)


def run(kinds: str, only: list | None, log=print) -> None:
    cells = only or [(s, e) for e in ERAS for s in LIVE]
    views = F.views_for(cells)
    arms = []
    for k in kinds.split(","):
        arms += arm_list(k)
    for sym, era in cells:
        cell(sym, era, views, arms, log=log)


# ----------------------------------------------------------------------------- report
def report() -> str:
    L = []
    A = L.append
    A("T-676 SEASONAL WINDOWS WITH CLOSE-OUT ON THE T-653 REPLICA (docs/tasks.yaml T-676; arms fixed 18.11.2026)")
    A("ПРОИСХОЖДЕНИЕ: scripts/t676_seasons.py --report; клетки logs/t676, контроль - logs/t675 (pinned T-668); деньги - piggy floor;")
    A("  окно месяца/квартала - календарное в каждом году эпохи; close-out - запрет новых корзин в последние 28 дней окна;")
    A("  плацебо - seeded смежный календарный отрезок той же длины (20 зёрен), та же форма (open/close-out).")
    A("")
    fams = [("months (open)", ["m%02d" % m for m in MONTHS], "p1o"),
            ("months (close-out)", ["m%02dc" % m for m in MONTHS], "p1c"),
            ("quarters (open)", ["q%d" % q for q in (1, 2, 3, 4)], "p3o"),
            ("quarters (close-out)", ["q%dc" % q for q in (1, 2, 3, 4)], "p3c")]
    A("%-8s %-6s | %8s %8s | %5s %-12s | %8s" % ("leg", "era", "ctl yr", "arm yr", "beat", "placebo p90", "d trades"))
    beats_by_window = {}
    for title, windows, pf in fams:
        A(title.upper() + ":")
        for w in windows:
            rows = []
            n_beat = n = 0
            for era in ERAS:
                for sym in LIVE:
                    c, a = _rec(sym, era, "control"), _rec(sym, era, w)
                    pls = [_rec(sym, era, "%s%02d" % (pf, s)) for s in range(1, 21)]
                    pls = [p for p in pls if p is not None]
                    if c is None or a is None or len(pls) < 20:
                        continue
                    cy, ay = F._y(c["money"]), F._y(a["money"])
                    py = np.array([F._y(p["money"]) for p in pls])
                    p90 = float(np.percentile(py, 90))
                    beat = ay > p90
                    n_beat += beat
                    n += 1
                    rows.append((sym, era, cy, ay, float(np.median(py)), p90, beat, a["stats"]["orders"] - c["stats"]["orders"]))
            beats_by_window[w] = (n_beat, n)
            for sym, era, cy, ay, pmed, p90, beat, dtrd in rows:
                A("%-8s %-6s | %8.3f %8.3f | %5s %-12s | %+8d  (%s)" % (
                    sym, era, cy, ay, "WIN" if beat else "", "p90 %.3f" % p90, dtrd, w))
            A("   %-6s beats the placebo p90 on %d of %d leg-eras" % (w, n_beat, n))
        A("")
    A("BEAT COUNT per window (of 21 leg-eras): " + "; ".join("%s %d/%d" % (w, b, n) for w, (b, n) in beats_by_window.items()))
    # close-out cost: open form yearly minus close-out form yearly, per window, robust summaries
    A("")
    A("CLOSE-OUT COST (median share of open yearly; income and floor deltas summed over the 21 leg-eras; deeper = close-out earns less):")
    for w_open, w_c in [("m%02d" % m, "m%02dc" % m) for m in MONTHS] + [("q%d" % q, "q%dc" % q) for q in (1, 2, 3, 4)]:
        ds, d_inc, d_floor, n_deeper = [], 0.0, 0.0, 0
        n = 0
        for era in ERAS:
            for sym in LIVE:
                o, c = _rec(sym, era, w_open), _rec(sym, era, w_c)
                if o is None or c is None:
                    continue
                yo, yc = F._y(o["money"]), F._y(c["money"])
                if yo > 0:
                    ds.append(1.0 - yc / yo)
                d_inc += o["money"]["income"] - c["money"]["income"]
                d_floor += o["money"]["floor"] - c["money"]["floor"]
                n_deeper += yc < yo
                n += 1
        if n:
            A("   %-5s median cost %+.2f | income d %+.0f floor d %+.0f (sum over cells) | close-out weaker on %d of %d" % (
                w_open, float(np.median(ds)) if ds else float("nan"), d_inc, d_floor, n_deeper, n))
    return "\n".join(L) + "\n"


def self_test() -> int:
    fails = []
    # block_mask on a synthetic hour grid: 2016 (leap), hours of the whole year
    hs = (np.datetime64("2016-01-01T00:00:00") + np.arange(0, 8784) * np.timedelta64(1, "h")).astype("datetime64[s]").astype(np.int64)
    tp = {"hour_s": hs}
    blk = block_mask(tp, (6,), False)
    june = (hs >= int(np.datetime64("2016-06-01T00:00:00").astype(np.int64))) & (hs < int(np.datetime64("2016-07-01T00:00:00").astype(np.int64)))
    if not ((~blk[0]) == june).all():
        fails.append("open month mask is not exactly June")
    blk2 = block_mask(tp, (6,), True)
    allowed2 = ~blk2[0]
    edge = int(np.datetime64("2016-06-03T00:00:00").astype(np.int64))
    if not ((allowed2 & june) == (june & (hs < edge))).all():
        fails.append("close-out month leaves opens after June 2")
    m3 = arm_months("p1o07")
    m33 = arm_months("p3o07")
    if not (len(m3) == 1 and len(m33) == 3 and len(set(m33)) == 3):
        fails.append("placebo stretch shape")
    for f in fails:
        print("[t676 self-test] FAIL: " + f)
    print("[t676 self-test] %s" % ("OK" if not fails else "%d FAIL" % len(fails)))
    return 1 if fails else 0


def mini() -> int:
    """The judged mini-run: AUDCAD early, control (from the T-675 cache), m06, m06c, p1o01."""
    lg = lambda *x: print(*x, flush=True)  # noqa: E731
    c = _rec("AUDCAD", "early", "control")
    if c is None:
        lg("[t676 mini] CONTROL MISSING in logs/t675 - run T-675's control first")
        return 1
    cell("AUDCAD", "early", None, ["m06", "m06c", "p1o01"], log=lg)
    a, b, pl = _rec("AUDCAD", "early", "m06"), _rec("AUDCAD", "early", "m06c"), _rec("AUDCAD", "early", "p1o01")
    # M2: close-out opens only in the first days of June - check through the block mask itself
    src, tp, real, years, fl2, rowsd, geod = F.P._setup("AUDCAD", "early", None, lg)
    hs = np.asarray(tp["hour_s"], dtype=np.int64)
    blk = block_mask(tp, (6,), True)
    ok2 = True
    for y in (2010, 2011, 2012, 2013, 2014):
        e0 = int(np.datetime64("%d-06-03T00:00:00" % y).astype(np.int64))
        e1 = int(np.datetime64("%d-07-01T00:00:00" % y).astype(np.int64))
        ok2 = ok2 and not bool((~blk[0] & (hs >= e0) & (hs < e1)).any())
    lg("[t676 mini] control income %.2f floor %.2f (t675 cache); m06 income %.2f floor %.2f; m06c income %.2f floor %.2f; p1o01 months %s income %.2f" % (
        c["money"]["income"], c["money"]["floor"], a["money"]["income"], a["money"]["floor"],
        b["money"]["income"], b["money"]["floor"], arm_months("p1o01"), pl["money"]["income"]))
    lg("[t676 mini] M2 (no opens after June 3 anywhere): %s" % ("OK" if ok2 else "FAIL"))
    return 0 if ok2 else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--arms", default="months")
    ap.add_argument("--only", default="")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--write", default="")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.mini:
        return mini()
    if a.report:
        txt = report()
        if a.write:
            with io.open(os.path.join(ROOT, a.write), "w", encoding="utf-8", newline="\n") as f:
                f.write(txt)
        print(txt)
        return 0
    if a.run:
        only = [tuple(x.split(":")) for x in a.only.split(",") if x] or None
        run(a.arms, only)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
