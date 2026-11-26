"""T-594: THE HANG CENSUS - how long baskets live, how they end, and what closing them early would have cost, read off the run documents of the champions on the 2010-2022 histories.

The operator's order of 12.10 (chat): a clear, MECHANICAL detector of a hanging basket and a way to relieve it, with the cost counted. The definition used here has NO knee depth in it (the operator
saw hangs of a few knees that did not close for years): a basket is read by its AGE and by its recovery state; the number of knees only labels the table. A run document keeps, for every cycle, its
direction, knees (a FINAL count, not the count at the age), open and close time, profit and whether it closed, and for every side the hourly floating; with at most one basket per side (T-361: 0.0
hours of overlap) the hourly floating of the side IS the floating of its basket. That is enough for a retrospective count; it is NOT a counterfactual (closing a basket early rewrites the whole chain
after it, T-343.4 border of the corpus), so the engine tournament (scripts/t514_lever_tournament.py arms age365 / age730 / age1460 against noopI) judges the money; this census says where the hangs
are, how often a long basket still closes at its take and in what money, and how well a feature at the age tells the baskets that stay open from those that close.

Rules of reading, set by the independent reader (docs/reports/T594_reader_recount.txt, R1-R10):
  * the end of observation is the LAST HOUR OF THE TAPE of the document (the run reads ~19 days past the window date); a basket open there is valued at its floating at that hour (an END MARK);
  * a basket that 'closed at its take' closed at the take PRICE; in money (cycle profit, swap inside) only part of them are plus: the table says how many and how much;
  * the hourly floating has NO swap, the cycle profit has: cut-now-minus-wait is a price-only mark, not a verdict; it ignores the income of the freed side;
  * the share of baskets still open at the tape end is RIGHT-CENSORED (a basket met near the end has had no time to close): the table adds a fixed one-year follow-up and the Kaplan-Meier median;
  * a trigger is reported with its recall and precision against 'not closed within the horizon', not with one balance.

    python -X utf8 scripts/t594_hang_census.py --self-test
    python -X utf8 scripts/t594_hang_census.py --report [--write]

Tables of the report: (A) the corpus per cell; (B) the knees of the long baskets; (C) survival by age with the money of the closed ones, the Kaplan-Meier median, the episodes and the frozen
loss; (D) the right-censored share and the fixed one-year follow-up; (E) the recovery trigger 'in a loss and the floating rose by less than 10% of its worst in the last W days'; (F) the bounce exit;
(G) the LEVEL feature 'share of the worst drawdown still carried' against 'not closed within a year', by era halves, with thresholds fixed in advance.
Units are the account units of the run documents (the deposit is 1e7 units, a document of the history recipe without stop-out); conclusions use counts and signs, and sums only as a size of the effect.
"""
from __future__ import annotations

import argparse
import bisect
import datetime as dt
import glob
import gzip
import io
import json
import os
import random
import re
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
HIST = os.path.join(ROOT, "logs", "t485_hist")
OUT = os.path.join(ROOT, "docs", "reports", "T594_hang_census.txt")
DAY = 86400.0
AGES = (30, 60, 90, 180, 365, 730)
MIN_AGE_DAYS = 30                       # a basket younger than this is not read at all (the census is about the long ones)
RHO = 0.1                               # the recovery trigger: the floating must have risen by this share of the worst floating within the window, else it is not recovering
RF = 0.045                              # the yearly cost of capital charged on the frozen LOSS (the reader's R4: on the margin it is nothing, on the loss it is not)
HORIZON = 365                           # the outcome horizon of the level feature and of the fixed follow-up: 'not closed within a year after the age'
EPISODE_GAP = 90                        # baskets opened this many days apart or less belong to one episode (the independent observations of the corpus)
LEVEL_AGES = (90, 180, 365)
LEVEL_THRESHOLDS = (0.9, 0.75)          # fixed BEFORE the table was read (22:55 12.10); never tuned
PERMS = 2000
SIDE_OF = {1: "long", -1: "short"}


def _ep(x: str) -> float:
    return dt.datetime.fromisoformat(str(x)[:26]).replace(tzinfo=dt.timezone.utc).timestamp()


def discover_cells(root: str = HIST) -> dict:
    """{(leg, era): path}: the 2010-2022 histories of the champions, one document per (leg, era). 'early' starts before 2012, 'mid' is the 2015-01-20 window; the 'common' views come first, the plain
    documents fill what they lack; the no-sell variants are left out."""
    cells = {}

    def add(leg, era, path):
        cells.setdefault((leg, era), path)
    rx = re.compile(r"([A-Z]+)_(\d{4}-\d\d-\d\d)_(\d{4}-\d\d-\d\d)")
    for p in sorted(glob.glob(os.path.join(root, "common", "*.json.gz"))):
        m = rx.match(os.path.basename(p))
        if m and "nosell" not in p:
            add(m.group(1), "early" if m.group(2) < "2012" else "mid", p)
    for p in sorted(glob.glob(os.path.join(root, "*.json.gz"))):
        m = rx.match(os.path.basename(p))
        if not m:
            continue
        if m.group(2) == "2010-05-20" and m.group(3) == "2015-02-01":
            add(m.group(1), "early", p)
        if m.group(2) == "2015-01-20":
            add(m.group(1), "mid", p)
    return cells


def carried(values: list) -> list:
    """The floating of a side with the hours that have no tick (None) carrying the last live value, as T-522 reads a closed hour; a leading None stays None."""
    out, last = [], None
    for v in values:
        if v is not None:
            last = v
        out.append(last)
    return out


def baskets_of(doc: dict, leg: str = "", era: str = "", min_age: float = None) -> list:
    """The baskets of a run document that live at least `min_age` days (default MIN_AGE_DAYS): {leg, era, dir, levels (the FINAL count), t0, t1 (close, or the last hour of the tape for a basket that never closed), closed,
    profit, life (days), series [(epoch, floating)] from the open to t1, end (the floating at the last hour of the tape of a basket that never closed, None for a closed one), tape_end}."""
    sides = {}
    tape_end = 0.0
    for key, name in SIDE_OF.items():
        sd = doc["sides"][name]
        sides[key] = (sd["hour_epoch"], carried(sd["floating_close"]))
        if sd["hour_epoch"]:
            tape_end = max(tape_end, float(sd["hour_epoch"][-1]))
    min_age = MIN_AGE_DAYS if min_age is None else min_age
    out = []
    for c in doc["cycles_raw"]:
        t0 = _ep(c["open_time"])
        closed = bool(c.get("closed"))
        t1 = _ep(c["close_time"]) if closed else tape_end
        if (t1 - t0) / DAY < min_age:
            continue
        he, fl = sides[c["direction"]]
        i0, i1 = bisect.bisect_left(he, t0), bisect.bisect_right(he, t1)
        series = [(he[i], fl[i]) for i in range(i0, i1) if fl[i] is not None]
        out.append({"leg": leg, "era": era, "dir": c["direction"], "levels": int(c.get("levels") or 0), "t0": t0, "t1": t1, "closed": closed,
                    "profit": (c.get("profit") if closed else None), "life": (t1 - t0) / DAY, "series": series, "end": (series[-1][1] if (series and not closed) else None),
                    "tape_end": tape_end})
    return out


def floating_at(series: list, t: float):
    """The floating of the last hour at or before t, None before the first hour."""
    ts = [x[0] for x in series]
    i = bisect.bisect_right(ts, t) - 1
    return series[i][1] if i >= 0 else None


def outcome_if_wait(b: dict):
    """What the basket ends up as: its profit at the take when it closed, the end mark when it never did."""
    return b["profit"] if b["closed"] else b["end"]


def alive_at(baskets: list, age: float) -> list:
    return [b for b in baskets if b["life"] >= age and floating_at(b["series"], b["t0"] + age * DAY) is not None and outcome_if_wait(b) is not None]


def km_median(durations: list, events: list):
    """The Kaplan-Meier (product-limit) median of the time to the event: the first time at which the survival falls to 0.5 or below; None when it never does. events: 1 = the event, 0 = censored."""
    pairs = sorted(zip(durations, events))
    n = len(pairs)
    s, at_risk, i = 1.0, n, 0
    while i < n:
        t = pairs[i][0]
        d = c = 0
        while i < n and pairs[i][0] == t:
            d += pairs[i][1]
            c += 1 - pairs[i][1]
            i += 1
        if d:
            s *= 1.0 - d / at_risk
            if s <= 0.5:
                return t
        at_risk -= d + c
    return None


def auc(pos: list, neg: list):
    """P(a positive scores higher than a negative) + half of the ties; None when a class is empty."""
    if not pos or not neg:
        return None
    return sum((1.0 if p > n else 0.5 if p == n else 0.0) for p in pos for n in neg) / float(len(pos) * len(neg))


def auc_p(pos: list, neg: list, perms: int = PERMS, seed: int = 594):
    """One-sided permutation p of an AUC: the share of label shuffles (fixed seed) whose AUC is at least the observed one, (k + 1) / (perms + 1)."""
    obs = auc(pos, neg)
    if obs is None:
        return None
    rng = random.Random(seed)
    allv = list(pos) + list(neg)
    k = 0
    for _ in range(perms):
        rng.shuffle(allv)
        if auc(allv[:len(pos)], allv[len(pos):]) >= obs:
            k += 1
    return (k + 1) / float(perms + 1)


def episodes_of(baskets: list, gap: float = EPISODE_GAP) -> int:
    """The number of episodes: the opens, sorted, split wherever two consecutive opens are more than `gap` days apart (the independent observations of the corpus)."""
    ts = sorted(b["t0"] for b in baskets)
    return 0 if not ts else 1 + sum(1 for a, b in zip(ts, ts[1:]) if (b - a) / DAY > gap)


def frozen_loss_cost(b: dict, age: float, rate: float = RF) -> float:
    """rate x the integral of the loss (the negative floating only) from the age to the end of the basket, in unit-years: what holding the loss costs in capital at `rate` a year."""
    t = b["t0"] + age * DAY
    s = b["series"]
    i = max(bisect.bisect_right([x[0] for x in s], t) - 1, 0)
    tot = 0.0
    for k in range(i, len(s) - 1):
        a0 = max(s[k][0], t)
        dt_days = (s[k + 1][0] - a0) / DAY
        if dt_days > 0:
            tot += max(-s[k][1], 0.0) * dt_days
    return rate * tot / 365.0


def survival_row(baskets: list, age: float, horizon: float = HORIZON) -> dict:
    """The baskets alive at `age` days: how many closed at their take PRICE later (and in money, cycle profit with the swap inside, how many of them ended plus or minus), how many never closed (the end
    mark of those), the median of the further life of those that closed and the Kaplan-Meier median (the open ones censored at the tape end), the cohort the TAPE lets us watch for `horizon` further days
    (closed or not: a basket that closed early but sits near the tape end is left out too, else the share that closes would be flattered) and how many of it closed within the horizon, the floating at that age (median, 10th percentile), the balance cut-now minus wait (sum; NEGATIVE = waiting was worth more; price-only, without the swap and without the income of
    the freed side) and the same without the two largest contributions, the episodes the baskets come from and the cost of capital on the frozen loss."""
    A = alive_at(baskets, age)
    cl = [b for b in A if b["closed"]]
    op = [b for b in A if not b["closed"]]
    fa = sorted(floating_at(b["series"], b["t0"] + age * DAY) for b in A)
    contrib = sorted((floating_at(b["series"], b["t0"] + age * DAY) - outcome_if_wait(b) for b in A), reverse=True)
    further = [(b["t1"] - (b["t0"] + age * DAY)) / DAY for b in A]
    ev = [1 if b["closed"] else 0 for b in A]
    avail = [(b["tape_end"] - (b["t0"] + age * DAY)) / DAY for b in A]                  # how long the tape lets us watch the basket after the age, closed or not
    cohort = [(f, e) for f, e, v in zip(further, ev, avail) if v >= horizon]
    return {"age": age, "alive": len(A), "closed": len(cl), "open": len(op),
            "closed_plus": sum(1 for b in cl if b["profit"] > 0), "closed_plus_sum": sum(b["profit"] for b in cl if b["profit"] > 0),
            "closed_minus": sum(1 for b in cl if b["profit"] <= 0), "closed_minus_sum": sum(b["profit"] for b in cl if b["profit"] <= 0),
            "open_mark_sum": sum(b["end"] for b in op),
            "further_median": (st.median([b["life"] - age for b in cl]) if cl else None), "km_median": (km_median(further, ev) if A else None),
            "cohort": len(cohort), "cohort_closed": sum(1 for f, e in cohort if e and f <= horizon),
            "float_median": (st.median(fa) if fa else None), "float_p10": (fa[len(fa) // 10] if fa else None),
            "cut_minus_wait": sum(contrib), "ex_top2": (sum(contrib[2:]) if len(contrib) >= 3 else None),
            "episodes": episodes_of(A), "capital_cost": sum(frozen_loss_cost(b, age) for b in A)}


def knee_class(n: int) -> str:
    return "<=6" if n <= 6 else "7-10" if n <= 10 else "11-13" if n <= 13 else "14+"


def knee_row(baskets: list, age: float) -> dict:
    out = {"<=6": 0, "7-10": 0, "11-13": 0, "14+": 0}
    for b in baskets:
        if b["life"] >= age:
            out[knee_class(b["levels"])] += 1
    return out


def no_recovery_row(baskets: list, age: float, window: float, rho: float = RHO) -> dict:
    """The depth-free trigger: at `age` days the basket is in a loss and in the last `window` days its floating has risen by less than rho x the worst floating since the open (no recovery: the loss
    did not shrink by even a tenth of its deepest point). A window that reaches back to the open (window >= age) compares with a floating of ~0 and flags every basket in a loss: refused (ValueError).
    Counts the triggered baskets, how many closed later, the balance cut-now minus wait, and against 'never closed' (still open at the tape end): the recall (never-closed baskets flagged / never-closed
    alive) and the precision (never-closed flagged / flagged)."""
    if window >= age:
        raise ValueError("the window (%s days) reaches back to the open of a basket of %s days: every basket in a loss would be flagged" % (window, age))
    n = cl = 0
    bal = 0.0
    A = alive_at(baskets, age)
    for b in A:
        t = b["t0"] + age * DAY
        f = floating_at(b["series"], t)
        f_before = floating_at(b["series"], t - window * DAY)
        if f_before is None and b["series"]:
            f_before = b["series"][0][1]                      # the first hour of the basket
        if f is None or f_before is None or f >= 0:
            continue
        worst = min(v for ts, v in b["series"] if ts <= t)
        if f - f_before >= rho * abs(worst):
            continue
        n += 1
        cl += 1 if b["closed"] else 0
        bal += f - outcome_if_wait(b)
    never = sum(1 for b in A if not b["closed"])
    return {"age": age, "window": window, "alive": len(A), "never": never, "triggered": n, "closed": cl, "open": n - cl, "cut_minus_wait": bal,
            "recall": ((n - cl) / never if never else None), "precision": ((n - cl) / n if n else None)}


def bounce_row(baskets: list, age: float, q: float) -> dict:
    """The bounce exit: from `age` days on leave the basket as soon as its floating is still negative but has shrunk to q x the worst floating since the open (q = 0.5: half of the worst drawdown
    is back). Returns the baskets read, the exits made, and the balance exit-value minus wait over all read baskets and over those that never closed."""
    read = exits = 0
    bal = bal_open = 0.0
    for b in alive_at(baskets, age):
        read += 1
        t = b["t0"] + age * DAY
        worst = min([v for ts, v in b["series"] if ts <= t] + [0.0])
        val = None
        for ts, v in b["series"]:
            if ts < t:
                continue
            worst = min(worst, v)
            if worst < 0 and v < 0 and v >= q * worst:
                val = v
                break
        wait = outcome_if_wait(b)
        d = (val if val is not None else wait) - wait
        exits += 1 if val is not None else 0
        bal += d
        if not b["closed"]:
            bal_open += d
    return {"age": age, "q": q, "read": read, "exits": exits, "exit_minus_wait": bal, "of_open": bal_open}


def level_cohort(baskets: list, age: float, horizon: float = HORIZON) -> list:
    """[(x, y, era)] of the baskets alive at `age` that the tape lets us watch for `horizon` further days: x = the LEVEL feature, the share of the worst floating since the open that is still
    carried (floating / worst: 1 = at the worst point, 0 = fully recovered), y = 1 when the basket was NOT closed within `horizon` days after the age (closed later, or still open), else 0."""
    out = []
    for b in alive_at(baskets, age):
        t = b["t0"] + age * DAY
        f = floating_at(b["series"], t)
        worst = min(v for ts, v in b["series"] if ts <= t)
        further = (b["t1"] - t) / DAY
        if (b["tape_end"] - t) / DAY < horizon:
            continue                                          # the tape does not let us watch this basket for the whole horizon: no outcome yet, closed or not
        y = 0 if (b["closed"] and further <= horizon) else 1
        x = 0.0 if f >= 0 else (f / worst if worst < 0 else 0.0)
        out.append((x, y, b["era"]))
    return out


def level_row(baskets: list, age: float, horizon: float = HORIZON, thresholds: tuple = LEVEL_THRESHOLDS, perms: int = PERMS) -> dict:
    """The level feature against 'not closed within the horizon': the cohort, the AUC (permutation p), the AUC inside each era half, and for each fixed threshold the flagged count, precision and recall
    overall and inside each half."""
    C = level_cohort(baskets, age, horizon)
    pos, neg = [x for x, y, _ in C if y], [x for x, y, _ in C if not y]
    row = {"age": age, "n": len(C), "events": len(pos), "auc": auc(pos, neg), "p": auc_p(pos, neg, perms) if (pos and neg) else None, "eras": {}, "thr": {}}
    for era in sorted({e for _, _, e in C}):
        pe = [x for x, y, e in C if y and e == era]
        ne = [x for x, y, e in C if not y and e == era]
        row["eras"][era] = {"n": len(pe) + len(ne), "events": len(pe), "auc": auc(pe, ne)}
    for th in thresholds:
        cells = {}
        for label, sel in (("all", lambda e: True),) + tuple((e, (lambda e, era=e: e == era)) for e in sorted({e for _, _, e in C})):
            S = [(x, y) for x, y, e in C if sel(e)]
            fl = [(x, y) for x, y in S if x >= th]
            tp = sum(y for _, y in fl)
            ev = sum(y for _, y in S)
            cells[label] = {"flagged": len(fl), "tp": tp, "precision": (tp / len(fl) if fl else None), "recall": (tp / ev if ev else None)}
        row["thr"][th] = cells
    return row


def corpus_row(leg: str, era: str, doc: dict, bs: list) -> dict:
    w = doc["window"]
    days = (dt.date.fromisoformat(w[1]) - dt.date.fromisoformat(w[0])).days
    longest = max(bs, key=lambda b: b["life"]) if bs else None
    return {"leg": leg, "era": era, "days": days, "cycles": len(doc["cycles_raw"]), **{"n%d" % a: sum(1 for b in bs if b["life"] >= a) for a in (90, 180, 365, 730)},
            "open_end": sum(1 for b in bs if not b["closed"] and b["life"] >= 180), "longest": (round(longest["life"]), longest["closed"], longest["levels"], longest["dir"]) if longest else None}


def collect(cells: dict, reader=None) -> tuple:
    """(rows of the corpus table, all baskets of all cells)."""
    reader = reader or (lambda p: json.load(gzip.open(p, "rt", encoding="utf-8")))
    rows, allb = [], []
    for (leg, era), p in sorted(cells.items()):
        doc = reader(p)
        bs = baskets_of(doc, leg, era)
        rows.append(corpus_row(leg, era, doc, bs))
        allb.extend(bs)
    return rows, allb


def fmt(v, spec="%.0f"):
    return "-" if v is None else spec % v


def pct(v):
    return "-" if v is None else "%.0f%%" % (100.0 * v)


def render(rows: list, allb: list, now: str = None) -> str:
    import provenance
    now = now or dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    L = ["T-594: THE HANG CENSUS (scripts/t594_hang_census.py, %s)" % now,
         provenance.stamp(profile="чемпионы на историях 2010-2022 (документы logs/t485_hist, история без стоп-аута, депозит 1e7 единиц), корзины старше 30 суток; конец наблюдения - последний час ленты документа; ноль прогонов движка",
                          units={"деньги": "единицы счёта документов прогонов; выводы по счётам и знакам, суммы только как размер эффекта"}, window="2010-05-20..2022-05-01",
                          source="документы logs/t485_hist и logs/t485_hist/common (в gitignore): числа выписаны сюда; независимый читатель пересчитал таблицы A-F (docs/reports/T594_reader_recount.txt)"),
         "READ WITH CARE: a RETROSPECTIVE count, not a counterfactual - closing a basket early rewrites everything after it (T-343.4); the engine tournament T-594 (arms age365/730/1460 against noopI) judges the money.",
         "The definition has NO knee depth (operator, 12.10): a basket is read by its age and recovery state; the knees only label the table (B).",
         "The end of observation is the last hour of the tape of a document (it runs ~19 days past the window date); a basket open there is valued at its floating at that hour (an END MARK, not an outcome).",
         "The hourly floating has no swap, the cycle profit has: 'cut now minus wait' is a PRICE-ONLY mark that ignores the swap of the open baskets and the income of the freed side.",
         "",
         "(A) THE CORPUS PER CELL: baskets of at least 30 days; n90 n180 n365 n730 = baskets that lived that long; open180 = such baskets (>= 180 days) open at the tape end; longest = days, closed?, knees, direction",
         "  leg     era    days cycles | n90 n180 n365 n730 | open180 | longest"]
    for r in rows:
        L.append("  %-7s %-5s %5d %6d | %3d %4d %4d %4d | %7d | %s" % (r["leg"], r["era"], r["days"], r["cycles"], r["n90"], r["n180"], r["n365"], r["n730"], r["open_end"], r["longest"]))
    L.append("  TOTAL   %d cells | n90 %d n180 %d n365 %d n730 %d | open180 %d | cells with a basket of a year or more: %d" % (len(rows), sum(r["n90"] for r in rows), sum(r["n180"] for r in rows),
             sum(r["n365"] for r in rows), sum(r["n730"] for r in rows), sum(r["open_end"] for r in rows), sum(1 for r in rows if r["n365"] > 0)))
    L += ["", "(B) THE KNEES OF THE LONG BASKETS (knees = the FINAL count of the cycle, not the count at the age; champions here have a ceiling of 15 knees and a wide step: the long ones are almost always deep -",
          "    a BORDER OF THE CORPUS, not a law; no shallow basket of this corpus lives past 125 days, so it neither confirms nor refutes the operator's shallow multi-year hangs)",
          "  alive at (days) |  <=6  7-10  11-13  14+"]
    for a in (90, 180, 365, 730):
        k = knee_row(allb, a)
        L.append("  %14d | %4d %5d %6d %4d" % (a, k["<=6"], k["7-10"], k["11-13"], k["14+"]))
    S = {a: survival_row(allb, a) for a in AGES}
    L += ["", "(C) SURVIVAL BY AGE: of the baskets alive at the age, how many closed at their take PRICE later and in money (cycle profit, swap inside) how many of those ended plus or minus; how many never closed",
          "    (END MARK = the floating at the last tape hour); median further days of those that closed, and the Kaplan-Meier median (the open ones censored); the cut-now-minus-wait balance (price-only; NEGATIVE =",
          "    waiting was worth more), the same without the two largest contributions, the episodes (opens > 90 days apart) the baskets come from, and the cost of capital at 4.5% a year on the frozen loss",
          "  age | alive | closed later | plus (sum) | minus (sum) | never closed (end marks) | median further (closed / KM) | floating median / p10 | cut-wait / without top 2 | episodes | frozen-loss cost"]
    for a in AGES:
        r = S[a]
        L.append("  %3d | %5d | %12d | %3d (%s) | %3d (%s) | %3d (%s) | %9s / %6s | %9s %9s | %10s / %10s | %8d | %10s" % (
            a, r["alive"], r["closed"], r["closed_plus"], fmt(r["closed_plus_sum"]), r["closed_minus"], fmt(r["closed_minus_sum"]), r["open"], fmt(r["open_mark_sum"]),
            fmt(r["further_median"]), fmt(r["km_median"]), fmt(r["float_median"]), fmt(r["float_p10"]), fmt(r["cut_minus_wait"]), fmt(r["ex_top2"]), r["episodes"], fmt(r["capital_cost"])))
    L += ["", "(D) THE SHARE STILL OPEN AT THE TAPE END is RIGHT-CENSORED (a basket met near the end has had no time to close), so it is NOT a precision; the FIXED FOLLOW-UP below uses only the baskets watched for",
          "    365 further days (the tape lets us watch them that long, closed or not): the share of them that closed within the year after the age",
          "  age | alive | still open at tape end | share | followed 365 d | closed within the year | share"]
    for a in AGES:
        r = S[a]
        L.append("  %3d | %5d | %22d | %4s | %13d | %22d | %5s" % (a, r["alive"], r["open"], pct(r["open"] / r["alive"] if r["alive"] else None), r["cohort"], r["cohort_closed"], pct(r["cohort_closed"] / r["cohort"] if r["cohort"] else None)))
    L += ["", "(E) DEPTH-FREE RECOVERY TRIGGER: at the age the basket is in a loss and in the last W days its floating rose by less than 10%% of its worst floating since the open (rho = %.1f); W must be shorter than the age" % RHO,
          "    (a window back to the open flags everything in a loss and is refused). recall = never-closed baskets flagged / never-closed alive; precision = never-closed flagged / flagged",
          "  age   W | alive | flagged | closed later | never closed | recall | precision | sum(cut now - wait)"]
    for a, w in ((60, 30), (90, 60), (180, 90), (365, 180)):
        r = no_recovery_row(allb, a, w)
        L.append("  %3d %3d | %5d | %7d | %12d | %12d | %6s | %9s | %12s" % (a, w, r["alive"], r["triggered"], r["closed"], r["open"], pct(r["recall"]), pct(r["precision"]), fmt(r["cut_minus_wait"])))
    L += ["", "(F) THE BOUNCE EXIT: from the age on, leave as soon as the loss has shrunk to q x the worst drawdown since the open (q = share of the worst floating that is still lost); q = 0.9 leaves within about a day",
          "    of the age in nearly all cases, so it is 'cut now' and not a lever of its own; 'of it on the never-closed' is measured against the END MARK",
          "  age    q | read | exits | sum(exit value - wait) | of it on the never-closed ones"]
    for a in (60, 180, 365):
        for q in (0.9, 0.5, 0.25):
            r = bounce_row(allb, a, q)
            L.append("  %3d %.2f | %4d | %5d | %21s | %s" % (a, q, r["read"], r["exits"], fmt(r["exit_minus_wait"]), fmt(r["of_open"])))
    L += ["", "(G) THE LEVEL FEATURE x = the share of the worst floating since the open that is still carried (1 = at the worst point, 0 = fully back) against 'NOT closed within %d days after the age' (cohort: alive at" % HORIZON,
          "    the age and watched by the tape for 365 further days). EXPLORATORY: few baskets, dependent baskets of one episode, thresholds %s fixed before the table was read, never tuned; AUC by era half =" % (LEVEL_THRESHOLDS,),
          "    the check of the project's rule 'measure the ranking before using it' (a feature that works in one half only is not a detector). AUC p = permutation p, %d shuffles, seed 594" % PERMS,
          "  age |  n events | AUC (p) | AUC early | AUC mid | x>=0.90: flagged precision recall (early / mid precision) | x>=0.75: flagged precision recall (early / mid precision)"]
    for a in LEVEL_AGES:
        r = level_row(allb, a)

        def th(t):
            c = r["thr"][t]
            return "%3d %5s %5s (%s / %s)" % (c["all"]["flagged"], pct(c["all"]["precision"]), pct(c["all"]["recall"]), pct(c["early"]["precision"]) if "early" in c else "-", pct(c["mid"]["precision"]) if "mid" in c else "-")
        L.append("  %3d | %2d %6d | %s (%s) | %9s | %7s | %s | %s" % (a, r["n"], r["events"], fmt(r["auc"], "%.2f"), fmt(r["p"], "%.3f"), fmt(r["eras"].get("early", {}).get("auc"), "%.2f"),
                                                                      fmt(r["eras"].get("mid", {}).get("auc"), "%.2f"), th(0.9), th(0.75)))
    return "\n".join(L) + "\n"


def self_test() -> int:
    def check(cond, msg):
        if not cond:
            raise AssertionError(msg)
    D = int(DAY)

    def doc_of(cycles, hours_long, hours_short, window=("2020-01-01", "2020-12-31")):
        return {"window": list(window), "cycles_raw": cycles,
                "sides": {"long": {"hour_epoch": [h[0] for h in hours_long], "floating_close": [h[1] for h in hours_long]},
                          "short": {"hour_epoch": [h[0] for h in hours_short], "floating_close": [h[1] for h in hours_short]}}}
    base = _ep("2020-01-01T00:00:00")
    iso = lambda t: dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000000000")    # noqa: E731
    # long side: a basket of 100 days, floating -10 per day for 50 days, then back to 0 by day 100 (closed at its take, profit 7)
    # short side: a basket that opens on day 10 and never closes (the tape ends on day 365): floating -0.5 per day from its open
    fl = [(base + d * D, -10.0 * d if d <= 50 else -10.0 * (100 - d)) for d in range(0, 101)]
    fs = [(base + d * D, None if d < 10 else -0.5 * (d - 10)) for d in range(0, 366)]
    cycles = [{"direction": 1, "levels": 5, "open_time": iso(base), "close_time": iso(base + 100 * D), "closed": True, "profit": 7.0},
              {"direction": -1, "levels": 14, "open_time": iso(base + 10 * D), "close_time": None, "closed": False, "profit": None},
              {"direction": 1, "levels": 2, "open_time": iso(base + 200 * D), "close_time": iso(base + 205 * D), "closed": True, "profit": 1.0}]      # a short one: not read
    doc = doc_of(cycles, fl, fs)
    bs = baskets_of(doc, "L", "mid")
    check(len(bs) == 2, [b["levels"] for b in bs])
    b1, b2 = sorted(bs, key=lambda b: b["dir"], reverse=True)
    check(b1["closed"] and abs(b1["life"] - 100.0) < 1e-9 and b1["profit"] == 7.0 and b1["end"] is None and b1["levels"] == 5 and b1["tape_end"] == base + 365 * D, b1["life"])
    check((not b2["closed"]) and b2["end"] == -0.5 * (365 - 10) and abs(b2["life"] - 355.0) < 1e-9 and b2["t1"] == base + 365 * D, (b2["end"], b2["life"]))
    # the end of observation is the last hour of the TAPE, not the window date: a tape that runs 20 days past the window ends there
    doc20 = doc_of(cycles, fl, [(base + d * D, None if d < 10 else -0.5 * (d - 10)) for d in range(0, 386)])
    b2b = [b for b in baskets_of(doc20) if not b["closed"]][0]
    check(abs(b2b["life"] - 375.0) < 1e-9 and b2b["end"] == -0.5 * (385 - 10), (b2b["life"], b2b["end"]))
    check(carried([None, 1.0, None, 2.0, None]) == [None, 1.0, 1.0, 2.0, 2.0], "carry forward")
    check(floating_at(b1["series"], base + 30 * D) == -300.0 and floating_at(b1["series"], base - 1) is None, "floating at an age")
    check(floating_at(b1["series"], base) == 0.0 and floating_at(b1["series"], base + 0.5 * D) == 0.0, "the first hour answers for its own epoch")
    # the survival rows by hand (daily hours; b1 closed after 100 days at +7, b2 opened on day 10, never closed, end mark -177.5, 355 days observed)
    r30 = survival_row(bs, 30)
    check(r30["alive"] == 2 and r30["closed"] == 1 and r30["open"] == 1 and r30["further_median"] == 70.0 and r30["float_median"] == -157.5 and r30["float_p10"] == -300.0 and abs(r30["cut_minus_wait"] - (-144.5)) < 1e-9, r30)
    check(r30["closed_plus"] == 1 and r30["closed_plus_sum"] == 7.0 and r30["closed_minus"] == 0 and r30["closed_minus_sum"] == 0 and r30["open_mark_sum"] == -177.5, r30)
    check(r30["km_median"] == 70.0 and r30["cohort"] == 0 and r30["cohort_closed"] == 0 and r30["episodes"] == 1 and r30["ex_top2"] is None, r30)        # the tape lets us watch 335 further days only
    # the fixed one-year follow-up: only the baskets the tape lets us watch for the whole horizon, closed or not
    def fu(further, closed, avail):
        life = 10.0 + further
        return {"leg": "L", "era": "mid", "dir": 1, "levels": 5, "t0": 0.0, "t1": life * DAY, "closed": closed, "profit": (1.0 if closed else None), "life": life,
                "series": [(0.0, -10.0), (10.0 * DAY, -10.0), (life * DAY, -10.0)], "end": (None if closed else -10.0), "tape_end": (10.0 + avail) * DAY}
    fus = [fu(100.0, True, 400.0), fu(100.0, True, 300.0), fu(400.0, False, 400.0), fu(400.0, True, 500.0), fu(100.0, True, 360.0), fu(100.0, True, 365.0), fu(365.0, True, 400.0)]
    rfu = survival_row(fus, 10, horizon=365)
    check(rfu["alive"] == 7 and rfu["cohort"] == 5 and rfu["cohort_closed"] == 3, rfu)       # watched 300 and 360 days: out; exactly 365 days: in; closed after exactly 365 days: within the year; after 400: not
    # the Kaplan-Meier median through survival_row: closed after 100 and 300 days, the third still open at 400 -> the survival falls to 0.5 at 300, not at 100
    km3 = survival_row([fu(100.0, True, 400.0), fu(300.0, True, 400.0), fu(400.0, False, 400.0)], 10)
    check(km3["km_median"] == 300.0, km3)
    # the money of the closed ones, the edges: 0.0 is not a plus, -0.5 and 0.0 are the minuses
    def pf(profit):
        return {"leg": "L", "era": "mid", "dir": 1, "levels": 5, "t0": 0.0, "t1": 20.0 * DAY, "closed": True, "profit": profit, "life": 20.0,
                "series": [(0.0, -10.0), (20.0 * DAY, -10.0)], "end": None, "tape_end": 20.0 * DAY}
    rpm = survival_row([pf(0.5), pf(-0.5), pf(0.0), pf(2.0)], 10)
    check((rpm["closed_plus"], rpm["closed_plus_sum"], rpm["closed_minus"], rpm["closed_minus_sum"]) == (2, 2.5, 2, -0.5), rpm)
    r3 = survival_row([pf(1.0), pf(2.0), pf(3.0)], 10)                                                # exactly three baskets: the balance without the two largest contributions exists
    check(r3["ex_top2"] is not None and r3["ex_top2"] == r3["cut_minus_wait"] - (sorted([-10.0 - p for p in (1.0, 2.0, 3.0)], reverse=True)[0] + sorted([-10.0 - p for p in (1.0, 2.0, 3.0)], reverse=True)[1]), r3)
    # the recall and the precision of the recovery trigger: three flat deteriorating baskets, two closed and one never closed
    def flat(closed):
        return {"leg": "L", "era": "mid", "dir": 1, "levels": 5, "t0": 0.0, "t1": 3.0 * DAY, "closed": closed, "profit": (1.0 if closed else None), "life": 3.0,
                "series": [(0.0, -10.0), (1.0 * DAY, -100.0), (2.0 * DAY, -100.0), (3.0 * DAY, -100.0)], "end": (None if closed else -100.0), "tape_end": 3.0 * DAY}
    nrf = no_recovery_row([flat(True), flat(True), flat(False)], 2, 1)
    check(nrf["triggered"] == 3 and nrf["never"] == 1 and nrf["open"] == 1 and nrf["recall"] == 1.0 and abs(nrf["precision"] - 1.0 / 3.0) < 1e-12, nrf)
    r60 = survival_row(bs, 60)
    check(r60["alive"] == 2 and r60["closed"] == 1 and r60["open"] == 1 and r60["further_median"] == 40.0 and r60["km_median"] == 40.0, r60)
    check(abs(r60["cut_minus_wait"] - ((-400.0 - 7.0) + (-0.5 * 60 - (-177.5)))) < 1e-9, r60["cut_minus_wait"])
    # the cost of capital at 4.5% a year on the frozen loss from day 60: b1 8200 unit-days, b2 30532.5 unit-days
    check(abs(r60["capital_cost"] - RF * (8200.0 + 30532.5) / 365.0) < 1e-6, r60["capital_cost"])
    fz = {"series": [(0.0, -10.0), (2.0 * DAY, 5.0), (4.0 * DAY, -30.0), (5.0 * DAY, -30.0)], "t0": 0.0}
    check(abs(frozen_loss_cost(fz, 1.0) - RF * 40.0 / 365.0) < 1e-12 and abs(frozen_loss_cost(fz, 0.0) - RF * 50.0 / 365.0) < 1e-12 and abs(frozen_loss_cost(fz, 1.0, rate=0.1) - 0.1 * 40.0 / 365.0) < 1e-12, "frozen loss")
    r90 = survival_row(bs, 90)
    check(r90["alive"] == 2 and r90["further_median"] == 10.0 and r90["float_median"] == -72.5 and abs(r90["cut_minus_wait"] - 25.5) < 1e-9 and r90["km_median"] == 10.0, r90)
    r100 = survival_row(bs, 100)                                              # b1 lives exactly 100 days: alive at that age (>=)
    check(r100["alive"] == 2 and r100["closed"] == 1 and r100["further_median"] == 0.0, r100)
    check(knee_row(bs, 100) == {"<=6": 1, "7-10": 0, "11-13": 0, "14+": 1}, "a basket that lives exactly the age is counted")
    r150 = survival_row(bs, 150)
    check(r150["alive"] == 1 and r150["open"] == 1 and r150["closed"] == 0 and r150["further_median"] is None and r150["km_median"] is None, r150)
    r180 = survival_row(bs, 180)
    check(r180["alive"] == 1 and r180["open"] == 1 and r180["float_median"] == -90.0 and abs(r180["cut_minus_wait"] - 87.5) < 1e-9 and r180["cohort"] == 0, r180)
    r365 = survival_row(bs, 365)
    check(r365["alive"] == 0 and r365["float_median"] is None and r365["cut_minus_wait"] == 0 and r365["further_median"] is None and r365["km_median"] is None and r365["episodes"] == 0, r365)
    check(knee_row(bs, 60) == {"<=6": 1, "7-10": 0, "11-13": 0, "14+": 1} and knee_row(bs, 150) == {"<=6": 0, "7-10": 0, "11-13": 0, "14+": 1}, "knee classes")
    check(knee_class(6) == "<=6" and knee_class(7) == "7-10" and knee_class(10) == "7-10" and knee_class(11) == "11-13" and knee_class(13) == "11-13" and knee_class(14) == "14+", "class edges")
    # the Kaplan-Meier median, the AUC and the episodes, by hand
    check(km_median([10, 20, 30, 40], [1, 1, 0, 1]) == 20 and km_median([10, 20], [0, 0]) is None and km_median([5], [1]) == 5 and km_median([], []) is None, "km")
    check(km_median([10, 10, 30], [1, 0, 1]) == 30, "a tie of an event and a censor at the same time: the censored stays at risk after the event")
    check(auc([3, 4], [1, 4]) == 0.625 and auc([], [1]) is None and auc([1], []) is None and auc([2], [2]) == 0.5, "auc")
    pp = auc_p([5, 6, 7, 8], [1, 2, 3, 4], perms=500)
    check(pp is not None and pp < 0.05 and pp >= 1.0 / 501 and abs(pp * 501 - round(pp * 501)) < 1e-9 and auc_p([], [1]) is None, pp)
    check(auc_p([1, 2, 3, 4], [5, 6, 7, 8], perms=500) == 1.0 and auc_p([1, 2], [3, 4], perms=50) == 1.0, "an AUC of 0 beats every shuffle: p = (perms + 1) / (perms + 1)")
    check(episodes_of([{"t0": 0.0}, {"t0": 80 * DAY}, {"t0": 200 * DAY}, {"t0": 290 * DAY}]) == 2 and episodes_of([{"t0": 0.0}, {"t0": 91 * DAY}]) == 2 and episodes_of([{"t0": 0.0}, {"t0": 90 * DAY}]) == 1 and episodes_of([]) == 0, "episodes")
    # the no-recovery trigger (rho 0.1) on the daily fixture
    nr = {(a, w): no_recovery_row(bs, a, w) for a, w in ((60, 30), (90, 60), (180, 90), (365, 180))}
    check((nr[(60, 30)]["triggered"], nr[(60, 30)]["closed"], nr[(60, 30)]["open"]) == (2, 1, 1) and abs(nr[(60, 30)]["cut_minus_wait"] - (-259.5)) < 1e-9, nr[(60, 30)])
    check(nr[(60, 30)]["alive"] == 2 and nr[(60, 30)]["never"] == 1 and nr[(60, 30)]["recall"] == 1.0 and nr[(60, 30)]["precision"] == 0.5, nr[(60, 30)])
    check((nr[(90, 60)]["triggered"], nr[(90, 60)]["closed"], nr[(90, 60)]["open"]) == (1, 0, 1) and abs(nr[(90, 60)]["cut_minus_wait"] - 132.5) < 1e-9 and nr[(90, 60)]["precision"] == 1.0, nr[(90, 60)])
    check((nr[(180, 90)]["triggered"], nr[(180, 90)]["open"]) == (1, 1) and abs(nr[(180, 90)]["cut_minus_wait"] - 87.5) < 1e-9, nr[(180, 90)])
    check(nr[(365, 180)]["triggered"] == 0 and nr[(365, 180)]["cut_minus_wait"] == 0 and nr[(365, 180)]["recall"] is None and nr[(365, 180)]["precision"] is None, nr[(365, 180)])
    check(no_recovery_row(bs, 40, 10)["open"] == 1, "open = triggered minus closed")
    for bad in ((60, 60), (60, 90)):
        try:
            no_recovery_row(bs, *bad)
        except ValueError:
            pass
        else:
            raise AssertionError("a window reaching back to the open was accepted: %r" % (bad,))
    # the bounce exit at age 60 with q = 0.5: b1's worst is -500 at day 50, the floating returns to -250 (half) at day 75 -> exit value -250 against wait +7;
    # b2 (worst keeps deepening) never gets half of its worst back -> no exit, wait value
    br = bounce_row(bs, 60, 0.5)
    check(br["read"] == 2 and br["exits"] == 1 and abs(br["exit_minus_wait"] - (-250.0 - 7.0)) < 1e-9 and br["of_open"] == 0.0, br)
    br9 = bounce_row(bs, 60, 0.9)
    check(br9["exits"] == 1 and abs(br9["exit_minus_wait"] - (-400.0 - 7.0)) < 1e-9, br9)                      # q = 0.9: -400 is already above 0.9 x -500 = -450 at the age itself
    cr = corpus_row("L", "mid", doc, bs)
    check(cr["cycles"] == 3 and cr["n90"] == 2 and cr["n180"] == 1 and cr["n365"] == 0 and cr["open_end"] == 1 and cr["longest"][2] == 14 and cr["longest"][1] is False and cr["days"] == 365, cr)

    # baskets built by hand (no files)
    def mk_basket(series, closed, profit, life, levels=5, d=1, era="mid", tape_end=None):
        return {"leg": "L", "era": era, "dir": d, "levels": levels, "t0": 0.0, "t1": life * DAY, "closed": closed, "profit": profit, "life": float(life), "series": series,
                "end": (None if closed else series[-1][1]), "tape_end": (life * DAY if tape_end is None else tape_end)}
    # the window reaches back to BEFORE the first hour of the basket: the first hour is the reference. series from half a day: -100 (worst), then -10, then -60 at day 2.
    bw = mk_basket([(0.5 * DAY, -100.0), (1.0 * DAY, -10.0), (2.0 * DAY, -60.0)], False, None, 2.0)
    check(no_recovery_row([bw], 2.0, 1.9)["triggered"] == 0, "-100 -> -60 within the window is +40 against 10% of 100: recovering")
    # progress exactly rho x worst is a recovery (>=), a smaller one is not
    bq = mk_basket([(0.0, -80.0), (1.0 * DAY, -100.0), (2.0 * DAY, -30.0)], False, None, 2.0)
    check(no_recovery_row([bq], 2, 1.5, rho=0.5)["triggered"] == 0, "+50 against 0.5 x 100 is a recovery")
    check(no_recovery_row([bq], 2, 1.5, rho=0.51)["triggered"] == 1, "+50 against 0.51 x 100 is not")
    # the threshold scales with the worst, not with 1/worst
    bp = mk_basket([(0.0, -60.0), (1.0 * DAY, -100.0), (2.0 * DAY, -59.0)], False, None, 2.0)
    check(no_recovery_row([bp], 2, 1.5, rho=0.5)["triggered"] == 1, "+1 against 50 is no recovery")
    # a floating at zero (the take level) or above is no loss: never triggered, never a partial exit
    bz = mk_basket([(0.0, -100.0), (1.0 * DAY, -50.0), (2.0 * DAY, 0.0), (3.0 * DAY, 0.5)], True, 5.0, 3.0)
    bz2 = mk_basket([(0.0, -100.0), (1.0 * DAY, 0.0), (2.0 * DAY, 0.0)], True, 5.0, 2.0)
    check(no_recovery_row([bz2], 2, 1)["triggered"] == 0 and no_recovery_row([bz], 3, 1)["triggered"] == 0, "a floating at 0 or slightly above is not in a loss")
    check(bounce_row([bz], 0, 0.0)["exits"] == 0, "q = 0 would mean leaving at the take: no partial exit exists")
    check(bounce_row([bz], 0, 0.5)["exits"] == 1 and abs(bounce_row([bz], 0, 0.5)["exit_minus_wait"] - (-50.0 - 5.0)) < 1e-9, "q = 0.5: out at -50 against the take +5")
    # the 10th percentile is the second of ten; the balance without the two largest contributions
    ten = [mk_basket([(0.0, float(-100 + 10 * i)), (1.0 * DAY, float(-100 + 10 * i))], False, None, 1.0) for i in range(10)]
    check(survival_row(ten, 1)["float_p10"] == -90.0 and survival_row(ten, 1)["float_median"] == -55.0, survival_row(ten, 1))
    four = [mk_basket([(0.0, -10.0), (1.0 * DAY, -10.0 * k)], True, p, 1.0) for k, p in ((1, 0.0), (2, 0.0), (3, 0.0), (4, 100.0))]            # floating at the age -10 -20 -30 -40; wait 0 0 0 100
    r4 = survival_row(four, 1)
    check(abs(r4["cut_minus_wait"] - (-200.0)) < 1e-9 and abs(r4["ex_top2"] - (-170.0)) < 1e-9, r4)                      # contributions -10 -20 -30 -140: without the two largest -30 -140
    # the corpus row: boundaries at 90 / 180 / 365 / 730 are inclusive, open180 counts the never-closed ones only
    cb = [mk_basket([(0.0, -1.0)], c, (1.0 if c else None), life) for life, c in ((90, True), (180, False), (180, True), (365, True), (730, False), (729, True), (400, True))]
    cdoc = {"window": ["2020-01-01", "2020-01-11"], "cycles_raw": []}
    crow = corpus_row("L", "mid", cdoc, cb)
    check((crow["n90"], crow["n180"], crow["n365"], crow["n730"], crow["open_end"]) == (7, 6, 4, 1, 2) and crow["days"] == 10 and crow["longest"] == (730, False, 5, 1), crow)

    # the level feature by hand (age 10, horizon 20): x = floating / worst; y = not closed within the horizon after the age
    def lf(era, worst, f_age, further, closed, avail=None):
        life = 10.0 + further
        return {"leg": "L", "era": era, "dir": 1, "levels": 5, "t0": 0.0, "t1": life * DAY, "closed": closed, "profit": (1.0 if closed else None), "life": life,
                "series": [(0.0, worst), (10.0 * DAY, f_age), (life * DAY, f_age)], "end": (None if closed else f_age), "tape_end": (10.0 + (further if avail is None else avail)) * DAY}
    cohort = [lf("early", -100.0, -90.0, 5.0, True, 30.0), lf("early", -100.0, -95.0, 30.0, False), lf("mid", -100.0, -50.0, 30.0, True, 40.0), lf("mid", -100.0, -10.0, 3.0, True, 25.0),
              lf("mid", -100.0, -20.0, 10.0, False), lf("mid", -100.0, -15.0, 3.0, True, 15.0)]
    lc = level_cohort(cohort, 10, horizon=20)
    check(sorted(lc) == sorted([(0.9, 0, "early"), (0.95, 1, "early"), (0.5, 1, "mid"), (0.1, 0, "mid")]), lc)       # the fifth is open and watched for 10 days only; the sixth closed after 3 days but the tape shows 15: no outcome yet
    lr = level_row(cohort, 10, horizon=20, thresholds=(0.9, 0.75), perms=200)
    check(lr["n"] == 4 and lr["events"] == 2 and lr["auc"] == 0.75 and lr["eras"]["early"]["auc"] == 1.0 and lr["eras"]["mid"]["auc"] == 1.0 and lr["eras"]["early"]["events"] == 1, lr)
    check(lr["thr"][0.9]["all"] == {"flagged": 2, "tp": 1, "precision": 0.5, "recall": 0.5} and lr["thr"][0.9]["early"]["precision"] == 0.5 and lr["thr"][0.9]["mid"]["flagged"] == 0 and lr["thr"][0.9]["mid"]["precision"] is None
          and lr["thr"][0.75]["all"]["flagged"] == 2, lr["thr"])
    # a floating at or above zero carries nothing of its worst: x = 0
    lz = level_cohort([lf("early", -100.0, 5.0, 5.0, True, 30.0)], 10, horizon=20)
    check(lz == [(0.0, 0, "early")], lz)
    check(level_cohort([lf("early", -100.0, 0.5, 5.0, True, 30.0)], 10, horizon=20) == [(0.0, 0, "early")], "a floating of +0.5 carries nothing of the worst")
    check(level_cohort([lf("early", -100.0, -40.0, 20.0, True, 30.0)], 10, horizon=20) == [(0.4, 0, "early")], "closed after exactly the horizon: within it")
    check(level_cohort([lf("early", -100.0, -40.0, 21.0, True, 30.0)], 10, horizon=20) == [(0.4, 1, "early")], "closed after more than the horizon: not within it")
    check(level_cohort([lf("early", -100.0, -40.0, 5.0, True, 20.0)], 10, horizon=20) == [(0.4, 0, "early")], "the tape lets us watch exactly the horizon: in")
    check(lr["eras"]["early"]["n"] == 2 and lr["eras"]["mid"]["n"] == 2, lr["eras"])
    # the cycle table: a basket of exactly MIN_AGE_DAYS is read, a shorter one is not, a missing knee count is 0
    fl2 = [(base + d * D, -1.0 * d) for d in range(0, 40)]
    d30 = doc_of([{"direction": 1, "open_time": iso(base), "close_time": iso(base + 30 * D), "closed": True, "profit": 1.0}], fl2, [])
    b30 = baskets_of(d30)
    check(len(b30) == 1 and b30[0]["levels"] == 0 and b30[0]["life"] == 30.0, b30)
    d29 = doc_of([{"direction": 1, "levels": 3, "open_time": iso(base), "close_time": iso(base + 29 * D), "closed": True, "profit": 1.0}], fl2, [])
    check(baskets_of(d29) == [], "29 days is not read")
    check(len(baskets_of(d30, min_age=30)) == 1 and baskets_of(d30, min_age=30.5) == [] and len(baskets_of(d29, min_age=29)) == 1 and baskets_of(d29, min_age=0) != [] and baskets_of(d30, min_age=90) == [], "min_age overrides the default")
    rows, allb = collect({("L", "mid"): "fake.json.gz"}, reader=lambda p: doc)
    txt = render(rows, allb, now="2026-10-12 00:00")
    lines = txt.splitlines()
    check(lines[0].startswith("T-594: THE HANG CENSUS") and "ПРОИСХОЖДЕНИЕ:" in lines[1] and "окно 2010-05-20..2022-05-01" in lines[1] and lines[0].endswith("2026-10-12 00:00)"), lines[:2])
    check(any(x.startswith("  L       mid") for x in lines) and any(x.startswith("(F) THE BOUNCE EXIT") for x in lines) and any(x.startswith("(G) THE LEVEL FEATURE") for x in lines), "report blocks")
    # the printed tables: the ages and the parameters of every block
    blocks = {}
    cur = None
    for x in lines:
        if x.startswith("(") and ")" in x[:4]:
            cur = x[1]
            blocks[cur] = []
        elif cur and x.startswith("  ") and "|" in x and not x.lstrip().startswith(("alive at", "age", "leg ", "(")):
            blocks[cur].append(x)
        elif cur and x.strip().startswith("TOTAL"):
            blocks[cur].append(x)
    ints = lambda rows_, k=0: [int(r.replace("|", " ").split()[k]) for r in rows_]                         # noqa: E731
    check(ints(blocks["B"]) == [90, 180, 365, 730] and ints(blocks["C"]) == [30, 60, 90, 180, 365, 730] and ints(blocks["D"]) == [30, 60, 90, 180, 365, 730], {k: blocks[k] for k in "BCD"})
    check([r.split()[0:2] for r in blocks["E"]] == [["60", "30"], ["90", "60"], ["180", "90"], ["365", "180"]], blocks["E"])
    check([r.split()[0:2] for r in blocks["F"]] == [[str(a), "%.2f" % q] for a in (60, 180, 365) for q in (0.9, 0.5, 0.25)], blocks["F"])
    check([int(r.split("|")[1]) for r in blocks["F"]] == [2, 2, 2, 1, 1, 1, 0, 0, 0] and [int(r.split("|")[2]) for r in blocks["F"]] == [1, 1, 1, 0, 0, 0, 0, 0, 0], blocks["F"])
    check([r.split("|")[3].strip() for r in blocks["D"]] == ["50%", "50%", "50%", "100%", "-", "-"], blocks["D"])
    check(ints(blocks["G"]) == [90, 180, 365], blocks["G"])
    check([int(r.split("|")[5].split()[0]) for r in blocks["C"]][:4] == [1, 1, 1, 1], blocks["C"])
    check(blocks["A"][-1].strip() == "TOTAL   1 cells | n90 2 n180 1 n365 0 n730 0 | open180 1 | cells with a basket of a year or more: 0", blocks["A"][-1])
    # discovery: the common view first, the plain documents fill the gaps; a window that starts in 2010 and does not end 2015-02-01 is no cell
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        for name in ("common/AAA_2015-01-20_2022-05-01.json.gz", "common/AAA_nosell_2008-02-01_2015-02-01.json.gz", "AAA_2015-01-20_2022-05-01.json.gz", "AAA_2010-05-20_2015-02-01.json.gz", "BBB_2008-02-01_2010-03-10.json.gz",
                     "common/CCC_2010-05-20_2014-12-01.json.gz", "FFF_2010-05-20_2014-12-01.json.gz", "DDD_2015-01-20_2022-05-01.json.gz", "EEE_2010-05-20_2015-02-01.json.gz"):
            os.makedirs(os.path.dirname(os.path.join(td, name)), exist_ok=True)
            open(os.path.join(td, name), "w").close()
        cells = discover_cells(td)
        check(sorted(cells) == [("AAA", "early"), ("AAA", "mid"), ("CCC", "early"), ("DDD", "mid"), ("EEE", "early")] and "common" in cells[("AAA", "mid")] and "common" not in cells[("AAA", "early")]
              and "common" in cells[("CCC", "early")], cells)
    import contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        check(main([]) == 0, "main without a flag prints the help and returns 0")
    check("usage:" in buf.getvalue() and build_parser().parse_args(["--report", "--write"]).write and not build_parser().parse_args(["--report"]).write, "parser")
    print("t594_hang_census self-test: OK")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--write", action="store_true", help="write docs/reports/T594_hang_census.txt")
    return ap


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    if a.self_test:
        return self_test()
    if a.report:
        rows, allb = collect(discover_cells())
        txt = render(rows, allb)
        print(txt)
        if a.write:
            with io.open(OUT, "w", encoding="utf-8", newline="") as f:
                f.write(txt)
            print("written:", os.path.relpath(OUT, ROOT))
        return 0
    build_parser().print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
