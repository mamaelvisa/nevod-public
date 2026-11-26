# -*- coding: utf-8 -*-
"""T-621 step 1: THE CLOSURE CENSUS - a continuous, cost-weighted closing metric over the run documents that already exist (ZERO engine time).

WHY (operator, 31.10.2026): income/floor hides the main pain of a live operator - cycles of a grid that hang for hundreds of days, and the money tied up in
them.  He asked for a CONTINUOUS metric (no fixed day thresholds): the dearer a cycle is and the faster it closes, the better the candidate.  This script
measures it on every history-era document (logs/t485_hist/pool, logs/t614_farm_pool/*) and on the our-era cards (run_catalog via cardfile), and asks the
question that comes BEFORE any ranking: does the metric carry over between eras (scripts/rank_signal.py), per leg, in both directions.

DEFINITIONS (fixed before any number was read; the report prints them again)
  cycle i      = one record of cycles_raw (direction, levels, open_time, close_time, lifetime_hours, profit, closed).  An OPEN cycle (closed False, close_time None) is
                 aged to the tape end (its lifetime_hours already is) and its profit field is the END MARK (floating at the tape end), not a realized profit.
  tied capital = the margin_close column of the hourly curve of the cycle's SIDE (long for direction +1, short for -1) - the margin of the open positions of the
                 side at the close of each hour, in account units.  A side carries at most one cycle at a time (checked in the self-test and counted in the report), so the
                 side's margin during a cycle's life IS the capital that cycle ties up.  The history documents carry no lot_seconds; our-era cards do, and there it is
                 used as a cross-check (lots x seconds is the same integral in lots instead of margin).
  locked_i     = integral of the tied capital over the cycle's life, in capital-days (the hourly column is read as a step function; a cycle that opens and closes
                 inside one hour is sampled at that hour's close, so very short cycles are UNDER-counted - the share of cycles with zero locked is printed).
  dearness_i   = the PEAK tied capital during the cycle's life; in B it is taken RELATIVE to the document's mean peak (peak_i / mean peak), so B does not scale with the lot size.
  METRIC A     = sum locked_i / sum realized profit of the closed cycles (capital-days per unit of profit, LOWER is better).  Refused (printed as the two differences
                 instead) when the realized profit is not positive.  A_mark = the same over closed profit + end mark.
  METRIC B_p   = sum locked_i * (dearness_i)^p / sum realized profit, p in {1, 2} (hard cases weigh more).
  METRIC C     = sum lifetime_days / sum levels over all cycles = days per level of depth reached (open cycles at their age); C95 = the 95th percentile of lifetime_days / levels.
  STABILITY    = |A_h1 - A_h2| / mean(A_h1, A_h2) between the two halves of the tape (locked integrated inside the half, realized profit of cycles closed inside it).
  REFERENCE ONLY (never a decision): shares of cycles closed within 30/90/180 days, p95 lifetime, cycles of 365 days or more, stuck days = sum max(0, lifetime_days - 180).
  Degenerate configs are FLAGGED, never excluded: hardly trading (cycles per year under 25 percent of the cell median), a tiny take (realized profit per cycle under 25 percent
  of the cell median), income not above zero, stopped out.

    python -X utf8 scripts/t621_closure_census.py --self-test
    python -X utf8 scripts/t621_closure_census.py --build [--limit N]     # the per-document numbers into logs/t621/units.jsonl (resumable)
    python -X utf8 scripts/t621_closure_census.py --report                # the analysis into docs/reports/T621_closure_census.txt
"""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import io
import json
import math
import os
import re
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

SCHEMA = 1
POOL = os.path.join(ROOT, "logs", "t485_hist", "pool")
FARM = os.path.join(ROOT, "logs", "t614_farm_pool")
CACHE_DIR = os.path.join(ROOT, "logs", "t621")
UNITS = os.path.join(CACHE_DIR, "units.jsonl")
REPORT = os.path.join(ROOT, "docs", "reports", "T621_closure_census.txt")
T509 = os.path.join(ROOT, "logs", "t509", "%s.json")
T612_UNITS = os.path.join(ROOT, "logs", "t612")

ERA_WINDOW = {"early": ("2010-05-20", "2014-12-01"), "mid": ("2015-01-20", "2022-05-01")}
WINDOW_ERA = dict(("%s_%s" % v, k) for k, v in ERA_WINDOW.items())
LEGS7 = ("AUDCAD", "EURCAD", "GBPCAD", "GBPCHF", "NZDCHF", "USDCAD", "USDJPY")
LEGS9 = LEGS7 + ("EURUSD", "NZDUSD")
SIDE = {1: "long", -1: "short"}
DAY = 86400.0
FLAG_TRADE_SHARE = 0.25          # hardly trading / tiny take: under this share of the cell median
MIN_RANK_N = 20                  # a leg-era needs this many shared candidates to be ranked at all

NAME_RX = re.compile(r"^([A-Z]{6})_(.+)_(\d{4}-\d\d-\d\d_\d{4}-\d\d-\d\d)\.(?:farm\.)?json\.gz$")
HEX_RX = re.compile(r"^(.*?)_?([0-9a-f]{8})$")

# ============================================================================== the prediction, WRITTEN BEFORE ANY NUMBER WAS COMPUTED FROM A DOCUMENT
# (only the file names, the shape of one pool document and one card were read; the T-594 census had counted long cycles, nothing of the metrics below)
PRED_STAMP = "01.11.2026 01:19"
PRED = (
    (1, 0.50, "The median over the 14 leg-era cells (7 legs x 2 eras; the champion control = the 'noop' document of the cell, dirs t514 / s1d / s1e) of metric A (realized profit base) lies between 10 and 400 "
              "capital-days per unit of profit. MISS: below 10 or above 400, or fewer than 12 of the 14 cells have a control with a positive realized profit."),
    (2, 0.65, "Metric A of the champion control is HIGHER in the mid era than in the early era on at least 5 of the 7 legs (the mid era is longer and the T-594 census found the long hangs there). MISS: 4 legs or fewer."),
    (3, 0.55, "Persistence, rho: on the unselected f_ candidates present in both eras (same hex, at least 20 per leg), the rank correlation of log A between the eras exceeds 0.4 on at least 4 of the 7 legs in EACH direction "
              "(early->mid and mid->early). MISS: fewer than 4 legs in either direction."),
    (4, 0.60, "Persistence, permission: scripts/rank_signal.py ALLOWS ranking (rho > 0.4 AND drift/spread < 1.0) on at most 3 of the 7 legs in at least one direction (the era shifts the level of A by more than the spread "
              "between candidates). MISS: allowed on 4 or more legs in both directions."),
    (5, 0.60, "The price: on at least 5 of the 7 legs, in at least one era, a lever arm (any non-f_ arm paired to its parent: same hex in the pool, else the noop of the same dir) exists with A at most half of the parent's "
              "A AND closed-plus-mark income at least 70 percent of the parent's (parent income above zero). This is an EXISTENCE statement, not a lawful search (the winner's curse of the ranking rule stands). MISS: on 4 legs or fewer."),
    (6, 0.70, "A is mechanically coupled to income: across the f_ candidates of a leg-era, the Spearman correlation of A with the closed-plus-mark income is NEGATIVE in at least 12 of the 14 leg-eras. MISS: 11 or fewer."),
    (7, 0.60, "Stability: the median over the 14 champion controls of the relative spread of A between the two halves of the tape, |A_h1 - A_h2| / mean, is at least 0.30. MISS: below 0.30."),
    (8, 0.45, "Degenerate winners: among the 10 percent of f_ candidates with the LOWEST A in each leg-era, the pooled share flagged degenerate (hardly trading, tiny take, income not above zero) is at least 30 percent. "
              "MISS: below 30 percent."),
    (9, 0.80, "A sees the hang: pooled by leg, the median A of the f_ candidates with no cycle of 365 days or more (the hang-free flag of T-612, recomputed from the same documents) is LOWER than the median A of the others "
              "on at least 5 of the 7 legs in the early era and at least 5 of 7 in the mid era. MISS: fewer in either era."),
)
PRED_READ = ("file names of the pools, the key list of one pool document and one our-era card, the T-612 and T-594 report heads, rank_signal.py; NO per-document number of the metrics below had been computed")
DECISIONS = (
    "DECISION RULE D1: a farm search on closure quality is called LAWFUL on a leg only if rank_signal allows ranking by log A in BOTH directions (early->mid and mid->early) on that leg's shared f_ candidates; "
    "a single direction is 'not usable' (the rho of the other direction is printed beside it).",
    "DECISION RULE D2: where the metric is not usable the record stays: keep the incumbent config, read the leg's measured property (the character of the leg), spend no machine time on a closure search.",
    "DECISION RULE D3: a champion's own A persisting between eras is read as the rank of the champion inside the leg's candidates in each era (percentile), not as a pair of two numbers.",
)
PRED_DIGEST = "07a51380a82b5a77d3b0a1b4333a28a1"            # frozen: md5 of prediction_text() (a prediction is not edited after its run); filled when the text is final: md5 of prediction_text(); the self-test recomputes it


def prediction_text() -> str:
    """The text the digest freezes: the predictions, their probabilities and the decision rules, exactly as printed."""
    return "\n".join("(%d) p=%.2f %s" % (i, p, t) for i, p, t in PRED) + "\n" + "\n".join(DECISIONS)


def prediction_lines() -> list:
    L = ["PREDICTIONS (1)-(%d), written %s by date BEFORE any number was computed from a document; the probabilities are beliefs (ДОГАДКА), not computations:" % (len(PRED), PRED_STAMP),
         "  READ BEFORE WRITING: " + PRED_READ + "."]
    for i, p, t in PRED:
        L.append("  (%d) p=%.2f %s" % (i, p, t))
    L.append("  digest md5 %s" % PRED_DIGEST)
    L.extend("  " + d for d in DECISIONS)
    return L


# ============================================================================== inventory (file names only, no document is opened)

def parse_name(fn: str):
    """{sym, arm, window, hex, prefix, farm} of a pool / farm-pool file name <SYM>_<arm>_<window>[.farm].json.gz, else None."""
    m = NAME_RX.match(os.path.basename(fn))
    if not m:
        return None
    arm = m.group(2)
    h = HEX_RX.match(arm)
    return {"sym": m.group(1), "arm": arm, "window": m.group(3), "hex": h.group(2) if h else None, "prefix": (h.group(1) if h else arm), "farm": ".farm." in fn}


def inventory(pool: str = POOL, farm: str = FARM) -> list:
    """Every run document found by name: one entry per file (dir, sym, arm, prefix, hex, window, era or None, path, size, mtime_ns)."""
    out = []
    dirs = [("pool_t485", pool)]
    if os.path.isdir(farm):
        dirs += [("farm/" + d, os.path.join(farm, d)) for d in sorted(os.listdir(farm)) if os.path.isdir(os.path.join(farm, d))]
    for label, path in dirs:
        if not os.path.isdir(path):
            continue
        for fn in sorted(os.listdir(path)):
            if fn.endswith(".meta.json") or not fn.endswith(".json.gz"):
                continue
            p = parse_name(fn)
            if p is None:
                out.append({"dir": label, "file": fn, "sym": None, "era": None, "path": os.path.join(path, fn), "unparsed": True})
                continue
            st = os.stat(os.path.join(path, fn))
            out.append({"dir": label, "file": fn, "sym": p["sym"], "arm": p["arm"], "prefix": p["prefix"], "hex": p["hex"], "window": p["window"], "era": WINDOW_ERA.get(p["window"]),
                        "path": os.path.join(path, fn), "size": st.st_size, "mtime": st.st_mtime_ns})
    return out


# ============================================================================== the numbers of one document (pure functions on arrays)

def iso_epochs(strings) -> np.ndarray:
    """Seconds since the epoch of 'YYYY-MM-DDTHH:MM:SS...' strings (the tape's server clock read as UTC, the same way as the hour_epoch column); None -> nan."""
    out = np.full(len(strings), np.nan)
    ok = [i for i, s in enumerate(strings) if s]
    if ok:
        out[ok] = np.array([strings[i][:19] for i in ok], dtype="datetime64[s]").astype(np.int64)
    return out


class Side:
    """The hourly margin column of one side as a step function with a prefix integral: I(t) = integral of margin from the first hour to t, in margin-seconds."""

    def __init__(self, hour_epoch, margin):
        he = np.asarray(hour_epoch, dtype=float)
        m = np.asarray(margin, dtype=float)
        self.he, self.m = he, m
        dur = np.empty(len(he))
        if len(he):
            dur[:-1] = np.diff(he)
            dur[-1] = 3600.0
        self.dur = dur
        self.cum = np.concatenate([[0.0], np.cumsum(m * dur)])
        self.end = (he[-1] + 3600.0) if len(he) else 0.0

    def integral(self, t):
        t = np.clip(np.asarray(t, dtype=float), self.he[0], self.end)
        k = np.clip(np.searchsorted(self.he, t, side="right") - 1, 0, len(self.he) - 1)
        return self.cum[k] + self.m[k] * (t - self.he[k])

    def peak(self, o, c):
        """Peak margin over the hours touched by [o, c]."""
        ko = np.clip(np.searchsorted(self.he, o, side="right") - 1, 0, len(self.he) - 1)
        kc = np.clip(np.searchsorted(self.he, c, side="right") - 1, 0, len(self.he) - 1)
        return np.array([self.m[a:b + 1].max() for a, b in zip(ko, kc)]) if len(ko) else np.zeros(0)


def ratio_or_none(num, den):
    """num / den, or None when the denominator is not positive (a ratio across a non-positive profit base is refused, never printed)."""
    if den is None or not (den > 0) or num is None:
        return None
    return num / den


def closure_numbers(cycles: list, sides: dict, stopped: bool = False) -> dict:
    """The per-document numbers.  `cycles` = cycles_raw records, `sides` = {'long': {hour_epoch, margin_close}, 'short': {...}}.  Everything is a plain float / int so the unit goes to JSON as is."""
    n = len(cycles)
    S = dict((d, Side(sides[nm]["hour_epoch"], sides[nm]["margin_close"])) for d, nm in SIDE.items())
    t0 = min(s.he[0] for s in S.values())
    t_end = max(s.end for s in S.values())
    mid = 0.5 * (t0 + t_end)
    dirs = np.array([c.get("direction") or 0 for c in cycles])
    levels = np.array([c.get("levels") or 0 for c in cycles], dtype=float)
    life_h = np.array([c.get("lifetime_hours") or 0.0 for c in cycles], dtype=float)
    closed = np.array([bool(c.get("closed")) for c in cycles])
    profit = np.array([c.get("profit") or 0.0 for c in cycles], dtype=float)
    o = iso_epochs([c.get("open_time") for c in cycles])
    cl = o + life_h * 3600.0
    locked = np.zeros(n)
    lock_h = np.zeros((2, n))
    peak = np.zeros(n)
    for d, s in S.items():
        idx = np.where(dirs == d)[0]
        if not len(idx):
            continue
        oo, cc = o[idx], cl[idx]
        locked[idx] = (s.integral(cc) - s.integral(oo)) / DAY
        for h, (a, b) in enumerate(((t0, mid), (mid, t_end))):
            lock_h[h, idx] = (s.integral(np.clip(cc, a, b)) - s.integral(np.clip(oo, a, b))) / DAY
        peak[idx] = s.peak(oo, cc)
    life_d = life_h / 24.0
    realized = float(profit[closed].sum()) if n else 0.0
    mark = float(profit[~closed].sum()) if n else 0.0
    mpk = float(peak[peak > 0].mean()) if (peak > 0).any() else 0.0
    rel = peak / mpk if mpk > 0 else np.zeros(n)
    b1 = float((locked * rel).sum())
    b2 = float((locked * rel ** 2).sum())
    lv = np.maximum(levels, 1.0)
    prof_h = [float(profit[closed & (cl >= a) & (cl < b + (1 if h == 1 else 0))].sum()) for h, (a, b) in enumerate(((t0, mid), (mid, t_end)))]
    # overlap check: a side carries one cycle at a time
    overlaps = 0
    for d in (1, -1):
        idx = np.where(dirs == d)[0]
        if len(idx) > 1:
            order = idx[np.argsort(o[idx])]
            overlaps += int((o[order][1:] < cl[order][:-1] - 1.0).sum())
    return {
        "n": n, "n_open": int((~closed).sum()), "pos": float(levels.sum()), "years": (t_end - t0) / (365.25 * DAY),
        "realized": realized, "mark": mark, "locked": float(locked.sum()), "b1": b1, "b2": b2, "mean_peak": mpk,
        "life_sum": float(life_d.sum()), "levels_sum": float(levels.sum()), "c95": float(np.percentile(life_d / lv, 95)) if n else 0.0,
        "s30": float((closed & (life_d <= 30)).sum()) / n if n else 0.0, "s90": float((closed & (life_d <= 90)).sum()) / n if n else 0.0, "s180": float((closed & (life_d <= 180)).sum()) / n if n else 0.0,
        "p95": float(np.percentile(life_d, 95)) if n else 0.0, "max_life": float(life_d.max()) if n else 0.0, "n365": int((life_d >= 365).sum()),
        "stuck": float(np.maximum(0.0, life_d - 180.0).sum()), "oldest_open": float(life_d[~closed].max()) if (~closed).any() else 0.0,
        "zero_locked": float((locked <= 0).sum()) / n if n else 0.0,
        "lock_h1": float(lock_h[0].sum()), "lock_h2": float(lock_h[1].sum()), "prof_h1": prof_h[0], "prof_h2": prof_h[1],
        "overlaps": overlaps, "stopped": bool(stopped),
    }


def derived(u: dict) -> dict:
    """A, A_mark, B1, B2, C, stability from a unit; None where the profit base is not positive."""
    A = ratio_or_none(u["locked"], u["realized"])
    out = {"A": A, "A_mark": ratio_or_none(u["locked"], u["realized"] + u["mark"]), "B1": ratio_or_none(u["b1"], u["realized"]), "B2": ratio_or_none(u["b2"], u["realized"]),
           "C": (u["life_sum"] / u["levels_sum"]) if u["levels_sum"] > 0 else None}
    a1, a2 = ratio_or_none(u["lock_h1"], u["prof_h1"]), ratio_or_none(u["lock_h2"], u["prof_h2"])
    out["A_h1"], out["A_h2"] = a1, a2
    out["stab"] = (abs(a1 - a2) / (0.5 * (a1 + a2))) if (a1 is not None and a2 is not None) else None
    return out


def numbers_of_doc(doc: dict) -> dict:
    so = bool(((doc.get("stop_out") or {}).get("outcome") or {}).get("stopped_out"))
    return closure_numbers(doc["cycles_raw"], doc["sides"], so)


def numbers_of_card(card: dict) -> dict:
    """Our-era card: test_runs[0].cycles (with lot_seconds) and test_runs[0].hourly_curves {long, short}."""
    t = card["test_runs"][0]
    u = closure_numbers(t["cycles"], t["hourly_curves"], bool(((t.get("stop_out") or {}).get("outcome") or {}).get("stopped_out")))
    ls = sum((c.get("lot_seconds") or 0.0) for c in t["cycles"]) / DAY
    u["lot_days"] = ls
    u["net"] = t.get("net_profit_liquidation")
    u["trades"] = t.get("trades")
    u["deposit"] = t.get("deposit")
    return u


# ============================================================================== the build pass: per-document numbers into logs/t621/units.jsonl (resumable, one process)

def read_doc(path: str) -> dict:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def cfg_digest(patch) -> str:
    return hashlib.md5(json.dumps(patch or {}, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:10]


def card_listing(syms=LEGS9) -> list:
    """The our-era cards of the passport campaign of each leg (run_catalog/T215_PASSPORT_<SYM>, the exact directory name; the _sN re-draws are other campaigns and are not mixed in)."""
    out = []
    for sym in syms:
        d = os.path.join(ROOT, "run_catalog", "T215_PASSPORT_" + sym)
        if not os.path.isdir(d):
            continue
        for fn in sorted(os.listdir(d)):
            if fn.endswith(".json") or fn.endswith(".json.gz"):
                m = re.search(r"_([0-9a-f]{8})\.json(?:\.gz)?$", fn)
                if m:
                    out.append({"dir": "card/" + os.path.basename(d), "file": fn, "sym": sym, "era": "ours", "hex": m.group(1), "arm": "c_" + m.group(1), "prefix": "c", "path": os.path.join(d, fn)})
    return out


def key_of(e: dict) -> str:
    return "%s/%s" % (e["dir"], e["file"])


def load_units(path: str = UNITS) -> dict:
    out = {}
    if os.path.exists(path):
        with io.open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                out[r["key"]] = r
    return out


def lower_priority() -> None:
    """One process of ours, below normal priority (other agents run tests and a farm mini-run)."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)
        except Exception:                                    # noqa: BLE001 - priority is a courtesy
            pass


def build(limit: int = 0, units_path: str = UNITS, entries=None, reader=None, log=print) -> dict:
    """Compute the numbers of every history-era document (eras early / mid) and every our-era card that is not in the cache yet (same size and mtime)."""
    os.makedirs(os.path.dirname(units_path), exist_ok=True)
    have = load_units(units_path)
    ents = entries if entries is not None else [e for e in inventory() if e.get("era") in ERA_WINDOW] + card_listing()
    todo = []
    for e in ents:
        k = key_of(e)
        st = os.stat(e["path"])
        e["size"], e["mtime"] = st.st_size, st.st_mtime_ns
        r = have.get(k)
        if r and r.get("schema") == SCHEMA and r.get("size") == e["size"] and r.get("mtime") == e["mtime"]:
            continue
        todo.append(e)
    if limit:
        todo = todo[:limit]
    done = errors = 0
    t0 = time.time()
    with io.open(units_path, "a", encoding="utf-8", newline="\n") as out:
        for e in todo:
            rec = {"key": key_of(e), "schema": SCHEMA, "dir": e["dir"], "sym": e["sym"], "era": e["era"], "arm": e["arm"], "prefix": e["prefix"], "hex": e["hex"], "size": e["size"], "mtime": e["mtime"]}
            try:
                if e["era"] == "ours":
                    from python_bridge.catalog import cardfile as cf
                    c = (reader or cf.read_json)(e["path"])
                    rec["u"] = numbers_of_card(c)
                    rec["cfg"] = cfg_digest({"hex": e["hex"]})
                else:
                    d = (reader or read_doc)(e["path"])
                    rec["u"] = numbers_of_doc(d)
                    rec["cfg"] = cfg_digest(d.get("config_patch"))
                    rec["id"] = [d.get("symbol"), list(d.get("window") or []), d.get("arm"), str(d.get("run_id"))[:8]]
                    rec["static"], rec["swap"], rec["driver"] = d.get("static"), d.get("swap"), d.get("driver")      # None on the t485 pool documents (adaptive route by origin, T-612)
                    del d
            except Exception as ex:                          # noqa: BLE001 - a bad document is recorded and counted, never silently dropped
                rec["error"] = "%s: %s" % (type(ex).__name__, str(ex)[:120])
                errors += 1
            out.write(json.dumps(rec, separators=(",", ":"), default=float) + "\n")
            out.flush()
            done += 1
            if done % 100 == 0:
                log("[t621] %d / %d documents, %.0f s, %d errors" % (done, len(todo), time.time() - t0, errors))
    return {"todo": len(todo), "done": done, "errors": errors, "seconds": time.time() - t0}


# ============================================================================== the analysis (reads logs/t621/units.jsonl, the money caches of T-509 / T-612, writes the report)

def _med(v):
    v = sorted(x for x in v if x is not None and x == x)
    if not v:
        return None
    n = len(v)
    return v[n // 2] if n % 2 else 0.5 * (v[n // 2 - 1] + v[n // 2])


def _q(v, p):
    v = sorted(x for x in v if x is not None and x == x)
    if not v:
        return None
    k = p * (len(v) - 1)
    lo, hi = int(math.floor(k)), int(math.ceil(k))
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def f(v, spec="%.2f", none="n/a"):
    return none if v is None or v != v else spec % v


def pct(v, none="n/a"):
    return none if v is None or v != v else "%+.0f%%" % (100.0 * v)


def spearman(a, b):
    import rank_signal as RS
    return RS.spearman(list(a), list(b))


class Row(dict):
    """One document: sym, era, dir, arm, prefix, hex, cfg, static, u (numbers), m (derived metrics), money (cache cell or None), key."""


def money_cells(sym: str) -> dict:
    """{(arm, era): (cell m, stamp or None)} from the T-509 caches of the pair (metrics_<SYM> and metrics_fresh_<SYM>, METRIC_V 2); {} when absent."""
    out = {}
    for fn in ("metrics_" + sym, "metrics_fresh_" + sym):
        try:
            with io.open(T509 % fn, encoding="utf-8") as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            continue
        if d.get("v") != 2:
            continue
        for k, cell in (d.get("cells") or {}).items():
            p = k.split("|")
            if len(p) >= 2:
                out[(p[0], p[1])] = (cell.get("m") or {}, cell.get("stamp"))
    return out


MONEY_FRESH = os.path.join(CACHE_DIR, "money_fresh.json")


def path_of_key(key: str) -> str:
    """The file a unit key (dir/file) names."""
    d, fn = key.split("/", 1) if not key.startswith("farm/") else (key.rsplit("/", 1)[0], key.rsplit("/", 1)[1])
    if key.startswith("pool_t485/"):
        return os.path.join(POOL, fn)
    if key.startswith("farm/"):
        return os.path.join(FARM, d.split("/", 1)[1], fn)
    return os.path.join(ROOT, "run_catalog", d.split("/", 1)[1], fn)


def load_fresh_money(path: str = MONEY_FRESH) -> dict:
    try:
        with io.open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def fresh_money_pass(keys, recs: dict, path: str = MONEY_FRESH, measure=None, reader=None, log=print) -> int:
    """The piggy-bank money cell (income, floor, trades, yearly: scripts/t514_lever_tournament.cell_metric through t612.fresh_money, about 5 s a document, NOT an engine run) of the named documents, cached by (size, mtime)."""
    have = load_fresh_money(path)
    if measure is None:
        import t612_hangfree_rules as T612
        measure = T612.fresh_money
    n = 0
    for k in keys:
        r = recs[k]
        if have.get(k, {}).get("stamp") == [r["size"], r["mtime"]]:
            continue
        doc = reader(k) if reader else read_doc(path_of_key(k))
        have[k] = {"stamp": [r["size"], r["mtime"]], "m": measure(doc, r["era"])}
        del doc
        n += 1
        tmp = path + ".tmp"
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(have, fh)
        os.replace(tmp, path)
        log("[t621] fresh money %d: %s" % (n, k))
    return n


def load_rows(units_path: str = UNITS, with_money: bool = True, fresh_path: str = MONEY_FRESH) -> tuple:
    """(rows, bad): the valid documents as Row objects, and the list of (key, reason) refused."""
    recs = load_units(units_path)
    rows, bad = [], []
    mc = {}
    fresh = load_fresh_money(fresh_path) if with_money else {}
    for k, r in sorted(recs.items()):
        if r.get("error") or not r.get("u") or not r["u"].get("n"):
            bad.append((k, r.get("error") or "no cycles"))
            continue
        row = Row(key=k, sym=r["sym"], era=r["era"], dir=r["dir"], arm=r["arm"], prefix=r["prefix"], hex=r["hex"], cfg=r.get("cfg"), static=r.get("static"), u=r["u"], m=derived(r["u"]), money=None)
        if with_money and (r["dir"] == "pool_t485" or r["era"] == "ours"):
            if r["sym"] not in mc:
                mc[r["sym"]] = money_cells(r["sym"])
            hit = mc[r["sym"]].get((r["arm"], r["era"]))
            if hit and (r["era"] == "ours" or hit[1] == [r["size"], r["mtime"]]):
                row["money"] = hit[0]
        fm = fresh.get(k)
        if fm and row["money"] is None and fm.get("stamp") == [r["size"], r["mtime"]]:
            row["money"] = fm["m"]
        rows.append(row)
    return rows, bad


def income_cyc(row) -> float:
    return row["u"]["realized"] + row["u"]["mark"]


def split_cells(rows) -> dict:
    out = {}
    for r in rows:
        out.setdefault((r["sym"], r["era"]), []).append(r)
    return out


NOOP_ORDER = ("farm/t514", "farm/s1d", "farm/s1e", "pool_t485")


def control_of(cell_rows):
    """The champion control of a leg-era: a 'noop' document on the adaptive route, taken from the first directory of NOOP_ORDER that has one."""
    for d in NOOP_ORDER:
        for r in cell_rows:
            if r["dir"] == d and r["arm"] == "noop" and not r["static"]:
                return r
    return None


def unselected(cell_rows):
    """The f_ candidates of the t485 pool (the draw nobody selected) of a leg-era, keyed by hex."""
    return dict((r["hex"], r) for r in cell_rows if r["dir"] == "pool_t485" and r["prefix"] == "f")


def degenerate_flags(row, ref_rows) -> list:
    """Flags (never an exclusion): hardly trading, tiny take, income not above zero, stopped out.  Reference = the unselected f_ candidates of the same leg-era."""
    fl = []
    cyc_y = [r["u"]["n"] / r["u"]["years"] for r in ref_rows if r["u"]["years"] > 0]
    ppc = [r["u"]["realized"] / r["u"]["n"] for r in ref_rows if r["u"]["n"]]
    mc, mp = _med(cyc_y), _med(ppc)
    u = row["u"]
    if mc and u["years"] > 0 and u["n"] / u["years"] < FLAG_TRADE_SHARE * mc:
        fl.append("hardly-trading")
    if mp and mp > 0 and u["n"] and u["realized"] / u["n"] < FLAG_TRADE_SHARE * mp:
        fl.append("tiny-take")
    if income_cyc(row) <= 0:
        fl.append("income<=0")
    if u.get("stopped"):
        fl.append("stopped-out")
    return fl


def head_lines(rows, bad, inv, now: str) -> list:
    import hashlib as _h
    with io.open(os.path.abspath(__file__), "rb") as fh:
        md5 = _h.md5(fh.read()).hexdigest()[:12]
    L = ["T-621 STEP 1: THE CLOSURE CENSUS - A CONTINUOUS, COST-WEIGHTED CLOSING METRIC (A, B1, B2, C) OVER THE EXISTING DOCUMENTS, ITS PERSISTENCE BETWEEN ERAS BEFORE ANY RANKING, AND THE PRICE OF CLOSURE PER LEG",
         "ПРОИСХОЖДЕНИЕ: written %s (by date) by `python -X utf8 scripts/t621_closure_census.py --report` from %d valid run documents (%d refused) of logs/t485_hist/pool and logs/t614_farm_pool/* (eras early 2010-05-20..2014-12-01 and mid 2015-01-20..2022-05-01) and the "
         "our-era cards of run_catalog/T215_PASSPORT_<SYM> (read through python_bridge/catalog/cardfile.py); per-document numbers cached in logs/t621/units.jsonl (regenerable by --build, gitignored); script md5 %s, schema %d; money cells from the T-509 cache "
         "logs/t509/metrics*.json (stamp-validated against the pool file, METRIC_V 2); persistence by scripts/rank_signal.py; predictions: the block below, written %s BEFORE any number was computed from a document. ZERO engine time, no farm job." % (now, len(rows), len(bad), md5, SCHEMA, PRED_STAMP), ""]
    return L


def definitions_lines() -> list:
    doc = __doc__.split("DEFINITIONS (fixed before any number was read; the report prints them again)")[1].split("    python -X utf8")[0]
    return ["DEFINITIONS (fixed before any number was read)"] + [x.rstrip() for x in doc.strip("\n").splitlines()] + [""]


def sections_list() -> list:
    return ["SECTIONS: (1) INVENTORY and what is missing; (2) THE METRICS of the champion control and the unselected candidates, per leg and era; (3) PERSISTENCE BEFORE RANKING (rank_signal, both directions, random-subset control, our era, the champion's own value); "
            "(4) THE PRICE per leg (arms paired to their parents, leg_or_law word); (5) THE PREDICTIONS SCORED; (6) LIMITS (debts and limits of the corpus); (7) DECISION per leg.", ""]


# ---------------------------------------------------------------------------------------------- (1) inventory

def route_of(r) -> str:
    return "static" if r["static"] else "adaptive"


def sec_inventory(inv, rows, bad) -> list:
    L = ["(1) INVENTORY: the documents that exist for the question (counts by file name; 'valid' = numbers computed)"]
    parsed = [e for e in inv if not e.get("unparsed")]
    unparsed = [e for e in inv if e.get("unparsed")]
    other_win = [e for e in parsed if e["era"] is None]
    L.append("  files found: %d history-era documents on the two windows, %d on other windows (the 2008-2010 and 2018+ draws, not used), %d files whose name is not a run-document name; our-era cards listed: %d; valid rows %d, refused %d" % (
        sum(1 for e in parsed if e["era"]), len(other_win), len(unparsed), sum(1 for r in rows if r["era"] == "ours") + sum(1 for k, _ in bad if k.startswith("card/")), len(rows), len(bad)))
    cells = split_cells(rows)
    L.append("  per leg and era (valid rows): f = unselected draw candidates of the t485 pool; c = campaign candidates (pool c_ and our-era cards); lev = lever arms of the pool on a candidate (p06 p08 p10 p12 p15 k06.. lc2 lc4 ls2 lt7 q70 w13); farm = documents of logs/t614_farm_pool/* (arms on the champion); "
             "noop = the champion control; static = static-route documents (route of the document, field `static`)")
    L.append("  %-7s %-6s %5s | %4s %4s %4s %5s %4s | %6s | %s" % ("leg", "era", "rows", "f", "c", "lev", "farm", "noop", "static", "directory of the champion control"))
    f_by = {}
    c_by = {}
    for sym in LEGS9 + ("GBPNZD",):
        for era in ("early", "mid", "ours"):
            cr = cells.get((sym, era), [])
            if not cr:
                continue
            fset, cset = unselected(cr), dict((r["hex"], r) for r in cr if r["prefix"] == "c" and (r["dir"] == "pool_t485" or r["era"] == "ours"))
            f_by[(sym, era)], c_by[(sym, era)] = fset, cset
            lev = sum(1 for r in cr if r["dir"] == "pool_t485" and r["prefix"] not in ("f", "c", "noop", "p15"))
            farm = sum(1 for r in cr if r["dir"].startswith("farm/"))
            noop = sum(1 for r in cr if r["arm"] == "noop")
            st = sum(1 for r in cr if r["static"])
            ctl = control_of(cr)
            L.append("  %-7s %-6s %5d | %4d %4d %4d %5d %4d | %6d | control %s" % (sym, era, len(cr), len(fset), len(cset), lev, farm, noop, st, ctl["dir"] if ctl else "NONE"))
    L.append("  candidates present in BOTH eras (same hex AND same config digest) = the sets persistence is measured on:")
    L.append("  %-7s %6s %6s %6s %6s" % ("leg", "f e+m", "c e+m", "c e+o", "c m+o"))
    for sym in LEGS9 + ("GBPNZD",):
        def both(a, b, src):
            A, B = src.get((sym, a), {}), src.get((sym, b), {})
            return sum(1 for h in A if h in B and same_candidate(A[h], B[h])) if (A and B) else 0
        L.append("  %-7s %6d %6d %6d %6d" % (sym, both("early", "mid", f_by), both("early", "mid", c_by), both("early", "ours", c_by), both("mid", "ours", c_by)))
    dirs = {}
    for r in rows:
        dirs.setdefault(r["dir"], [0, 0, 0])
        dirs[r["dir"]][0] += 1
        dirs[r["dir"]][1] += 1 if r["static"] else 0
        dirs[r["dir"]][2] += 1 if r["money"] else 0
    L.append("  p15 documents (ceiling-15 re-runs of an f_ candidate, T-612: duplicates, left out of the price table): %d" % sum(1 for r in rows if r["prefix"] == "p15"))
    L.append("  by directory (rows / static / with a money cell from the T-509 cache): " + "; ".join("%s %d/%d/%d" % (d.replace("farm/", ""), a, b, c) for d, (a, b, c) in sorted(dirs.items())))
    L.append("  WHAT IS MISSING: (a) no unselected draw on the mid era for EURUSD, GBPNZD, NZDUSD (T-612 found 0 documents), so those three legs have no early<->mid persistence test; (b) the static route exists only where listed in the 'static' column - "
             "no static twin of the 100-candidate draws; (c) our-era cards exist for the campaign candidates (c) only, not for the f_ draw; (d) the floor (money) is available only for documents with a T-509 cache cell - the farm directories have none, "
             "there income is the cycle income (closed profit + end mark) and the floor is 'n/a'; (e) %d documents were refused (listed below if any)." % len(bad))
    for k, why in bad[:12]:
        L.append("     refused: %s -- %s" % (k, why))
    ov = sum(1 for r in rows if r["u"]["overlaps"])
    ovmax = max([r["u"]["overlaps"] / float(r["u"]["n"]) for r in rows] or [0.0])
    nocard = [s_ for s_ in LEGS9 if not any(r["sym"] == s_ and r["era"] == "ours" for r in rows)]
    zl = _med([r["u"]["zero_locked"] for r in rows])
    L.append("  CHECKS on the corpus: documents where a side carried overlapping cycles (the tied-capital attribution assumes none; they overlap by a tick when a cycle closes and the next opens in the same second): %d of %d, the largest share of overlapping cycles in one document %.4f; median share of cycles with zero locked (shorter than the hourly resolution): %s" % (ov, len(rows), ovmax, f(zl, "%.4f")))
    L.append("  legs without an our-era card campaign (no run_catalog/T215_PASSPORT_<SYM> directory): %s" % (", ".join(nocard) or "none"))
    L.append("")
    return L


# ---------------------------------------------------------------------------------------------- (2) the metrics per cell

def money_text(r):
    m = r["money"] or {}
    return m.get("floor"), m.get("income"), m.get("trades")


def sec_metrics(rows, facts) -> list:
    cells = split_cells(rows)
    L = ["(2) THE METRICS. Units: A, B1, B2 = capital-days per unit of realized profit (margin currency x days / profit currency; B1, B2 with the relative dearness peak/mean-peak as weight), LOWER is better; C = days per level of depth; "
         "'n/a' = refused (the realized profit is not positive, no ratio is printed); money columns are DIFFERENCES-ready numbers: closed = realized profit of closed cycles, mark = end mark of the open cycles, inc = closed + mark (cycle income), "
         "floor = the piggy-bank floor from the T-509 cache where the document has a cell (else n/a), cyc = cycles (the trades column of the card), pos = positions opened (sum of levels).",
         "",
         "(2A) THE CHAMPION CONTROL (the 'noop' document of the leg-era, adaptive route) - every number of the metric family, reference numbers to the right",
         "  %-7s %-5s %-10s | %6s %6s | %9s %9s %9s %9s | %7s %7s %7s %6s | %7s %7s %6s | %4s %4s %4s %5s %5s %6s %4s | %s" % (
             "leg", "era", "control", "cyc", "pos", "closed", "mark", "inc", "floor", "A", "B1", "B2", "C", "A_h1", "A_h2", "stab", "s30", "s90", "s180", "p95d", "max_d", "stuck", "n365", "flags")]
    ctl_by = {}
    for sym in LEGS9:
        for era in ("early", "mid"):
            cr = cells.get((sym, era), [])
            c = control_of(cr) if cr else None
            if c is None:
                L.append("  %-7s %-5s no control document" % (sym, era))
                continue
            ctl_by[(sym, era)] = c
            u, m = c["u"], c["m"]
            fl = degenerate_flags(c, list(unselected(cr).values()))
            L.append("  %-7s %-5s %-10s | %6d %6d | %9.0f %9.0f %9.0f %9s | %7s %7s %7s %6s | %7s %7s %6s | %4.2f %4.2f %4.2f %5.1f %5.0f %6.0f %4d | %s" % (
                sym, era, c["dir"].replace("farm/", ""), u["n"], u["pos"], u["realized"], u["mark"], income_cyc(c), f(money_text(c)[0], "%.0f"),
                f(m["A"], "%.1f"), f(m["B1"], "%.0f"), f(m["B2"], "%.0f"), f(m["C"], "%.2f"), f(m["A_h1"], "%.1f"), f(m["A_h2"], "%.1f"), f(m["stab"], "%.2f"),
                u["s30"], u["s90"], u["s180"], u["p95"], u["max_life"], u["stuck"], u["n365"], ",".join(fl) or "-"))
    facts["ctl"] = ctl_by
    L.append("  absolute units differ per leg (margin of a lot, price of the pair): compare A inside a leg and across eras of the SAME leg, never across legs without the per-leg table of section 3.")
    L.append("")
    L.append("(2B) THE UNSELECTED DRAW (pool f_ candidates, same hex in the pool; quartiles of each metric over the candidates with a positive realized profit; 'refused' = candidates whose realized profit is not positive)")
    L.append("  %-7s %-5s %4s %4s | %8s %8s %8s | %8s %8s | %6s | %7s %7s | %5s %5s %5s | %s" % (
        "leg", "era", "n", "ref", "A q25", "A med", "A q75", "B1 med", "B2 med", "C med", "stab", "hang", "cyc", "inc", "floor", "degenerate flagged (hardly/tiny/inc<=0/stopped)"))
    fq = {}
    for sym in LEGS9:
        for era in ("early", "mid"):
            fs = list(unselected(cells.get((sym, era), [])).values())
            if not fs:
                continue
            fq[(sym, era)] = fs
            av = [r["m"]["A"] for r in fs if r["m"]["A"] is not None]
            hf = sum(1 for r in fs if r["u"]["n365"] == 0)
            fl = {}
            for r in fs:
                for x in degenerate_flags(r, fs):
                    fl[x] = fl.get(x, 0) + 1
            L.append("  %-7s %-5s %4d %4d | %8s %8s %8s | %8s %8s | %6s | %7s %4d/%-3d | %5.0f %5.0f %5s | %s" % (
                sym, era, len(fs), len(fs) - len(av), f(_q(av, .25), "%.1f"), f(_med(av), "%.1f"), f(_q(av, .75), "%.1f"),
                f(_med([r["m"]["B1"] for r in fs]), "%.0f"), f(_med([r["m"]["B2"] for r in fs]), "%.0f"), f(_med([r["m"]["C"] for r in fs]), "%.2f"),
                f(_med([r["m"]["stab"] for r in fs]), "%.2f"), hf, len(fs), _med([r["u"]["n"] for r in fs]), _med([income_cyc(r) for r in fs]),
                f(_med([money_text(r)[0] for r in fs]), "%.0f"), "/".join("%s %d" % (k, fl.get(k, 0)) for k in ("hardly-trading", "tiny-take", "income<=0", "stopped-out"))))
    facts["fq"] = fq
    L.append("  hang = candidates with NO cycle of 365 days or more / candidates (reference, T-612's flag recomputed from these documents).")
    L.append("")
    return L


# ---------------------------------------------------------------------------------------------- (3) persistence

METRICS = (("A", lambda r: r["m"]["A"], "low", True), ("B1", lambda r: r["m"]["B1"], "low", True), ("B2", lambda r: r["m"]["B2"], "low", True), ("C", lambda r: r["m"]["C"], "low", True),
           ("A_mark", lambda r: r["m"]["A_mark"], "low", True), ("yearly", lambda r: (r["money"] or {}).get("yearly"), "high", False))


def same_candidate(ra, rb) -> bool:
    """Same candidate in two eras: the same hex AND the same config digest; a card (era ours) carries only its run id, so there the hex alone decides."""
    if ra["hex"] != rb["hex"]:
        return False
    if ra["era"] == "ours" or rb["era"] == "ours":
        return True
    return ra["cfg"] == rb["cfg"]


def vectors(A: dict, B: dict, getter, logv: bool):
    hs = sorted(h for h in A if h in B and same_candidate(A[h], B[h]))
    a, b = [], []
    for h in hs:
        x, y = getter(A[h]), getter(B[h])
        if x is None or y is None or x != x or y != y:
            continue
        if logv:
            if x <= 0 or y <= 0:
                continue
            x, y = math.log10(x), math.log10(y)
        a.append(x)
        b.append(y)
    return a, b


def top_vs_random(a, b, better: str, draws: int = 1000, seed: int = 6211):
    """Selection on a, judged on b: the median of b over the better half by a, against the mean over `draws` random halves of the median of b (the random-subset control)."""
    n = len(a)
    if n < 6:
        return None, None
    order = sorted(range(n), key=lambda i: a[i], reverse=(better == "high"))     # rank:ok the persistence control itself - rank_signal.signal ran on these very vectors just before, this only measures what a top half would have bought
    half = n // 2
    top = _med([b[i] for i in order[:half]])
    rs = np.random.RandomState(seed)
    meds = [_med([b[i] for i in rs.choice(n, half, replace=False)]) for _ in range(draws)]
    return top, float(np.mean(meds))


def persist_one(A: dict, B: dict, spec) -> dict:
    import rank_signal as RS
    name, getter, better, logv = spec
    a, b = vectors(A, B, getter, logv)
    out = {"metric": name, "n": len(a)}
    if len(a) < MIN_RANK_N:
        out["too_few"] = True
        return out
    out["fwd"] = RS.signal(a, b, name)
    out["back"] = RS.signal(b, a, name)
    out["top_fwd"] = top_vs_random(a, b, better)
    out["top_back"] = top_vs_random(b, a, better)
    out["better"] = better
    return out


def word_of(sig) -> str:
    return "usable" if sig.get("allowed") else "not usable"


def sec_persistence(rows, facts) -> list:
    cells = split_cells(rows)
    fsets = dict(((s, e), unselected(cells.get((s, e), []))) for s in LEGS9 for e in ("early", "mid"))
    csets = {}
    for s in LEGS9:
        for e in ("early", "mid", "ours"):
            csets[(s, e)] = dict((r["hex"], r) for r in cells.get((s, e), []) if r["prefix"] == "c" and (r["dir"] == "pool_t485" or r["era"] == "ours"))
    L = ["(3) PERSISTENCE BEFORE RANKING (scripts/rank_signal.py: signal(selection-era values, judging-era values) on the SAME candidates; ranking is permitted only at rho > 0.4 AND drift/spread < 1.0; the metrics are taken as log10 "
         "because a ratio of capital-days is multiplicative; 'yearly' = the money yardstick income-per-year/floor from the T-509 cache, raw, the reference the closure metrics must be read beside).",
         "  TOP-vs-RANDOM CONTROL: med_top = the median judging-era value over the better half by the selection-era value; med_rnd = the mean over 1000 random halves of the median (seed 6211); the top half is 'better' than random only if its median is LOWER for A B1 B2 C (higher for yearly).",
         "  Both directions are printed (early->mid and mid->early). Sets: f = unselected draw (same hex + same config digest in both eras), c = campaign candidates (pool c_ + our-era cards, our era by hex)."]
    facts["persist"] = {}
    sets = (("f", "early", "mid", fsets), ("c", "early", "mid", csets), ("c", "early", "ours", csets), ("c", "mid", "ours", csets))
    for si, (sname, e1, e2, src) in enumerate(sets):
        L.append("")
        L.append("(3%s) SET %s: %s <-> %s" % ("ABCD"[si], sname, e1, e2))
        L.append("  %-7s %-7s %4s | %-5s %7s %8s %8s %6s %-10s %8s %8s | %-5s %7s %8s %8s %6s %-10s %8s %8s" % (
            "leg", "metric", "n", "dir", "rho", "spread", "drift", "d/s", "word", "med_top", "med_rnd", "dir", "rho", "spread", "drift", "d/s", "word", "med_top", "med_rnd"))
        for s in LEGS9:
            A, B = src.get((s, e1), {}), src.get((s, e2), {})
            if not A or not B:
                L.append("  %-7s (no documents on %s)" % (s, e1 if not A else e2))
                continue
            for spec in METRICS:
                p = persist_one(A, B, spec)
                facts["persist"][(sname, e1, e2, s, spec[0])] = p
                if p.get("too_few"):
                    L.append("  %-7s %-7s %4d | too few shared candidates (< %d): not usable" % (s, spec[0], p["n"], MIN_RANK_N))
                    continue
                fw, bk = p["fwd"], p["back"]
                tf, tb = p["top_fwd"], p["top_back"]
                L.append("  %-7s %-7s %4d | %-5s %+7.3f %8.3f %8.3f %6s %-10s %8s %8s | %-5s %+7.3f %8.3f %8.3f %6s %-10s %8s %8s" % (
                    s, spec[0], p["n"], e1[:1] + ">" + e2[:1], fw["rho"], fw["spread"], fw["drift"], f(fw["ratio"], "%.2f"), word_of(fw), f(tf[0], "%.3f"), f(tf[1], "%.3f"),
                    e2[:1] + ">" + e1[:1], bk["rho"], bk["spread"], bk["drift"], f(bk["ratio"], "%.2f"), word_of(bk), f(tb[0], "%.3f"), f(tb[1], "%.3f")))
    # the verdict per leg on metric A (set f), both directions
    L.append("")
    L.append("(3E) THE WORD PER LEG on the unselected draw (set f, early<->mid), metric A and the money yardstick: 'usable' only if BOTH directions are permitted by rank_signal")
    L.append("  %-7s | %4s | %-24s | %-24s | %-24s" % ("leg", "n", "A", "B1", "yearly (reference)"))
    for s in LEGS7:
        cols = []
        n = 0
        for mname in ("A", "B1", "yearly"):
            p = facts["persist"].get(("f", "early", "mid", s, mname))
            if not p or p.get("too_few"):
                cols.append("not usable (too few)")
                continue
            n = p["n"]
            both = p["fwd"]["allowed"] and p["back"]["allowed"]
            cols.append("%s (%+.2f/%+.2f)" % ("USABLE" if both else "not usable", p["fwd"]["rho"], p["back"]["rho"]))
        L.append("  %-7s | %4d | %-24s | %-24s | %-24s" % (s, n, cols[0], cols[1], cols[2]))
    # the champion's own value
    L.append("")
    L.append("(3F) THE CHAMPION'S OWN VALUE OF A between the eras (D3): the control's A and its rank among the unselected draw of the SAME era (share of draw candidates with a LOWER = better A; 0 = best of the draw)")
    L.append("  %-7s | %9s %9s | %8s %8s | %s" % ("leg", "A early", "A mid", "rk early", "rk mid", "reading"))
    facts["champ_rank"] = {}
    for s in LEGS7:
        vals, ranks = [], []
        for e in ("early", "mid"):
            c = facts["ctl"].get((s, e))
            fs = fq_of(rows, s, e)
            a = c["m"]["A"] if c else None
            vals.append(a)
            av = [r["m"]["A"] for r in fs if r["m"]["A"] is not None]
            ranks.append((sum(1 for x in av if x < a) / float(len(av))) if (a is not None and av) else None)
        facts["champ_rank"][s] = ranks
        reading = "n/a"
        if None not in ranks:
            reading = "better than the median draw in both eras" if all(x < .5 for x in ranks) else "worse than the median draw in both eras" if all(x >= .5 for x in ranks) else "the side of the median CHANGES between the eras"
        L.append("  %-7s | %9s %9s | %8s %8s | %s" % (s, f(vals[0], "%.1f"), f(vals[1], "%.1f"), f(ranks[0], "%.2f"), f(ranks[1], "%.2f"), reading))
    L.append("")
    return L


def fq_of(rows, sym, era):
    return list(unselected([r for r in rows if r["sym"] == sym and r["era"] == era]).values())


# ---------------------------------------------------------------------------------------------- (4) the price per leg

def parent_of(r, cell_rows, ctl):
    """(parent row, kind): kind 1 = the f_/c_ document of the same hex in the same directory; 2 = the 'noop' of the same directory (same route); 3 = the cell's champion control; (None, 0) when none."""
    for q in cell_rows:
        if q is not r and q["dir"] == r["dir"] and q["hex"] == r["hex"] and r["hex"] and q["prefix"] in ("f", "c") and r["prefix"] not in ("f", "c"):
            return q, 1
    if r["arm"] != "noop":
        for q in cell_rows:
            if q["dir"] == r["dir"] and q["arm"] == "noop" and bool(q["static"]) == bool(r["static"]):
                return q, 2
    if ctl is not None and r is not ctl and not r["static"]:
        return ctl, 3
    return None, 0


def pair_effect(r, p) -> dict:
    """The change of one arm against its parent, all as RELATIVE changes: A ratio, income change, floor change, cycles (trades) ratio, stuck-days removed share."""
    ra, pa = r["m"]["A"], p["m"]["A"]
    ir, ip = income_cyc(r), income_cyc(p)
    fr, fp = money_text(r)[0], money_text(p)[0]
    out = {"A_ratio": (ra / pa) if (ra is not None and pa) else None,
           "inc_chg": ((ir - ip) / ip) if ip > 0 else None,
           "floor_chg": ((fr - fp) / fp) if (fr is not None and fp) else None,
           "cyc_ratio": (r["u"]["n"] / float(p["u"]["n"])) if p["u"]["n"] else None,
           "stuck_removed": (1.0 - r["u"]["stuck"] / p["u"]["stuck"]) if p["u"]["stuck"] > 0 else None,
           "lock_ratio": (r["u"]["locked"] / p["u"]["locked"]) if p["u"]["locked"] > 0 else None,
           "real_ratio": (r["u"]["realized"] / p["u"]["realized"]) if p["u"]["realized"] > 0 else None,
           "inc_abs": ir - ip, "real_abs": r["u"]["realized"] - p["u"]["realized"], "mark_abs": r["u"]["mark"] - p["u"]["mark"]}
    return out


def sec_price(rows, facts) -> list:
    import leg_or_law as LL
    cells = split_cells(rows)
    L = ["(4) THE PRICE per leg (DESCRIPTIVE). Each arm is paired to its parent in the SAME leg-era (kind 1: the f_/c_ document of the same hex in the same directory; kind 2: the noop of the same directory and route); "
         "A ratio = A(arm)/A(parent), LOWER is better; inc chg, floor chg = relative change of the cycle income (closed + mark) and of the floor against the parent (parent income above zero); cyc = cycles ratio (the trades column); "
         "stuck rm = share of the parent's stuck days removed. 'cut' = arms whose A is lower than the parent's by at least 10 percent; lock, real = the DECOMPOSITION of A (median ratio of the capital-days and of the realized profit against the parent among the cut arms): "
         "A = lock/real, so a fall of A bought by a rise of real profit and a fall bought by a fall of lock are different things - say which half moved.",
         "  %-7s %-5s %5s | %5s %-6s %8s | %-8s %8s %8s %8s | %-8s %8s %8s %8s | %s" % ("leg", "era", "pairs", "cut", "(share)", "A ratio", "inc chg", "floor", "cyc", "stuck rm", "cut: inc", "cut: cyc", "cut: lock", "cut: real", "halving arm exists (A<=0.5x, inc>=0.7x): best such A ratio / its inc chg / its cyc ratio")]
    facts["price"] = {}
    effects = {"early": {}, "mid": {}}
    for s in LEGS7:
        for e in ("early", "mid"):
            cr = cells.get((s, e), [])
            ctl = facts["ctl"].get((s, e))
            prs = []
            for r in cr:
                if r["dir"] != "pool_t485" and not r["dir"].startswith("farm/"):
                    continue
                p, kind = parent_of(r, cr, ctl)
                if p is None or kind == 3 or r["arm"] == "noop" or r["prefix"] == "p15":      # p15 = the ceiling-15 re-run of the SAME candidate (T-612): a duplicate, not a lever
                    continue
                prs.append((r, p, pair_effect(r, p)))
            ok = [x for x in prs if x[2]["A_ratio"] is not None]
            cut = [x for x in ok if x[2]["A_ratio"] <= 0.9]
            half = [x for x in ok if x[2]["A_ratio"] <= 0.5 and x[2]["inc_chg"] is not None and x[2]["inc_chg"] >= -0.3]
            best = min(half, key=lambda x: x[2]["A_ratio"]) if half else None             # rank:ok descriptive display of the best paired arm in a retrospective table, nothing is selected or carried forward
            facts["price"][(s, e)] = {"pairs": len(prs), "ok": len(ok), "cut": len(cut), "half": len(half)}
            med = lambda key, xs: _med([x[2][key] for x in xs])                                       # noqa: E731
            if cut:
                effects[e][s] = 100.0 * (med("inc_chg", cut) if med("inc_chg", cut) is not None else float("nan"))
            L.append("  %-7s %-5s %5d | %5d %-6s %8s | %-8s %8s %8s %8s | %-8s %8s %8s %8s | %s" % (
                s, e, len(prs), len(cut), "(%d%%)" % (100 * len(cut) / len(ok)) if ok else "", f(med("A_ratio", ok), "%.2f"),
                pct(med("inc_chg", ok)), pct(med("floor_chg", ok)), f(med("cyc_ratio", ok), "%.2f"), pct(med("stuck_removed", [x for x in ok if x[2]["stuck_removed"] is not None])),
                pct(med("inc_chg", cut)), f(med("cyc_ratio", cut), "%.2f"), f(med("lock_ratio", cut), "%.2f"), f(med("real_ratio", cut), "%.2f"),
                ("YES %d arm(s): best A x%.2f, inc %s (%+.0f abs, parent %.0f), cyc x%.2f, lock x%s, real x%s (%s)" % (
                    len(half), best[2]["A_ratio"], pct(best[2]["inc_chg"]), best[2]["inc_abs"], income_cyc(best[1]), best[2]["cyc_ratio"] or 0.0, f(best[2]["lock_ratio"], "%.2f"), f(best[2]["real_ratio"], "%.2f"), best[0]["arm"])) if best else "no"))
    L.append("  frontier price of ONE percent of hang: among the arms with stuck days removed >= 10 percent and a parent income above zero, the median income change per one percentage point of stuck days removed (negative = income is lost):")
    L.append("  %-7s | %s" % ("leg", "early: n, median price (income pts per hang pt), arms keeping >= 70% income | mid: same"))
    for s in LEGS7:
        parts = []
        for e in ("early", "mid"):
            cr = cells.get((s, e), [])
            ctl = facts["ctl"].get((s, e))
            xs = []
            for r in cr:
                if r["dir"] != "pool_t485" and not r["dir"].startswith("farm/"):
                    continue
                p, kind = parent_of(r, cr, ctl)
                if p is None or kind == 3 or r["arm"] == "noop" or r["prefix"] == "p15":      # p15 = the ceiling-15 re-run of the SAME candidate (T-612): a duplicate, not a lever
                    continue
                ef = pair_effect(r, p)
                if ef["stuck_removed"] is not None and ef["stuck_removed"] >= 0.10 and ef["inc_chg"] is not None:
                    xs.append(ef)
            pr = _med([x["inc_chg"] / x["stuck_removed"] for x in xs])
            parts.append("n %3d, price %s, keep>=70%%: %d" % (len(xs), f(pr, "%+.2f"), sum(1 for x in xs if x["inc_chg"] >= -0.3)))
        L.append("  %-7s | %s | %s" % (s, parts[0], parts[1]))
    for e in ("early", "mid"):
        if len(effects[e]) >= 3:
            j = LL.judge(effects[e], material=10.0, name="income change of the A-cutting arms, %s" % e)
            L.append("  leg_or_law (%s; effect per leg = median income change in percent of the arms that cut A by >= 10 percent; material 10 points): %s; legs %d, sign positives %d, p_sign %s, strongest leg %s" % (
                e, j["verdict"], j["n_legs"], j["pos"], f(j["p_sign"], "%.3f"), j["top_leg"]))
            facts.setdefault("law", {})[e] = j["verdict"]
    L.append("  READ WITH CARE: a RETROSPECTIVE pairing of documents, not a counterfactual; the arms were chosen by earlier programs (T-594 / T-612 / T-619 levers), so the pairs are what exists, not a designed sweep.")
    L.append("")
    L.append("(4B) THE UNSELECTED DRAW against the champion control (kind 3: each f_ candidate vs the cell's champion; the frontier of candidates, descriptive)")
    L.append("  %-7s %-5s %5s | %5s %8s | %8s %8s %8s | %s" % ("leg", "era", "n", "A<ctl", "A ratio", "inc chg", "floor", "cyc", "candidates with A <= 0.5 x control: n / of which income >= 70% of control"))
    for s in LEGS7:
        for e in ("early", "mid"):
            ctl = facts["ctl"].get((s, e))
            fs = fq_of(rows, s, e)
            if ctl is None or not fs:
                continue
            efs = [pair_effect(r, ctl) for r in fs]
            ok = [x for x in efs if x["A_ratio"] is not None]
            lowA = [x for x in ok if x["A_ratio"] <= 0.5]
            L.append("  %-7s %-5s %5d | %5d %8s | %8s %8s %8s | %d / %d" % (s, e, len(fs), sum(1 for x in ok if x["A_ratio"] < 1), f(_med([x["A_ratio"] for x in ok]), "%.2f"), pct(_med([x["inc_chg"] for x in efs])),
                                                                          pct(_med([x["floor_chg"] for x in efs])), f(_med([x["cyc_ratio"] for x in efs]), "%.2f"), len(lowA),
                                                                          sum(1 for x in lowA if x["inc_chg"] is not None and x["inc_chg"] >= -0.3)))
    L.append("")
    return L


# ---------------------------------------------------------------------------------------------- (5) the predictions scored

def count_hits(vals, pred):
    return sum(1 for v in vals if v is not None and pred(v))


def score_predictions(rows, facts) -> list:
    cells = split_cells(rows)
    out = {}
    # (1) median A of the 14 controls
    cA = [facts["ctl"][(s, e)]["m"]["A"] for s in LEGS7 for e in ("early", "mid") if (s, e) in facts["ctl"]]
    cA_ok = [x for x in cA if x is not None]
    med = _med(cA_ok)
    out[1] = (med is not None and 10 <= med <= 400 and len(cA_ok) >= 12, "median A of the controls %s over %d cells with a positive profit (of %d)" % (f(med, "%.1f"), len(cA_ok), len(cA)))
    # (2) mid higher than early
    up = [(s, facts["ctl"][(s, "early")]["m"]["A"], facts["ctl"][(s, "mid")]["m"]["A"]) for s in LEGS7 if (s, "early") in facts["ctl"] and (s, "mid") in facts["ctl"]]
    nup = sum(1 for _s, a, b in up if a is not None and b is not None and b > a)
    out[2] = (nup >= 5, "A mid > A early on %d of %d legs (%d legs have both values; a leg whose mid control loses money has no A) (%s)" % (nup, len(up), sum(1 for _s, a, b in up if a is not None and b is not None), ", ".join("%s %s>%s" % (s, f(a, "%.0f"), f(b, "%.0f")) for s, a, b in up)))
    # (3) (4) persistence
    rho_f = {"fwd": [], "back": []}
    ok_f = {"fwd": [], "back": []}
    for s in LEGS7:
        p = facts["persist"].get(("f", "early", "mid", s, "A"))
        if p and not p.get("too_few"):
            for d in ("fwd", "back"):
                rho_f[d].append(p[d]["rho"] > 0.4)
                ok_f[d].append(bool(p[d]["allowed"]))
    n3 = [sum(rho_f[d]) for d in ("fwd", "back")]
    out[3] = (n3[0] >= 4 and n3[1] >= 4, "legs with rho > 0.4 on log A: early->mid %d, mid->early %d (of %d legs with >= %d shared candidates)" % (n3[0], n3[1], len(rho_f["fwd"]), MIN_RANK_N))
    n4 = [sum(ok_f[d]) for d in ("fwd", "back")]
    out[4] = (min(n4) <= 3, "legs where rank_signal ALLOWS ranking by log A: early->mid %d, mid->early %d (of %d)" % (n4[0], n4[1], len(ok_f["fwd"])))
    # (5) halving arm exists
    legs5 = [s for s in LEGS7 if any(facts["price"].get((s, e), {}).get("half", 0) > 0 for e in ("early", "mid"))]
    out[5] = (len(legs5) >= 5, "legs with a paired arm that halves A and keeps >= 70 percent of the income in at least one era: %d (%s)" % (len(legs5), ", ".join(legs5) or "-"))
    # (6) A vs income negative
    neg, tot = 0, 0
    detail = []
    for s in LEGS7:
        for e in ("early", "mid"):
            fs = [r for r in fq_of(rows, s, e) if r["m"]["A"] is not None]
            if len(fs) >= 6:
                rho = spearman([r["m"]["A"] for r in fs], [income_cyc(r) for r in fs])
                tot += 1
                neg += 1 if rho < 0 else 0
                detail.append("%s-%s %+.2f" % (s, e[0], rho))
    out[6] = (neg >= 12, "negative rho(A, income) in %d of %d leg-eras (%s)" % (neg, tot, " ".join(detail)))
    # (7) stability
    st = [facts["ctl"][k]["m"]["stab"] for k in facts["ctl"] if k[0] in LEGS7 and facts["ctl"][k]["m"]["stab"] is not None]
    mst = _med(st)
    out[7] = (mst is not None and mst >= 0.30, "median relative half-to-half spread of A over %d controls %s" % (len(st), f(mst, "%.2f")))
    # (8) degenerate share among the lowest-A decile
    nlow, ndeg = 0, 0
    for s in LEGS7:
        for e in ("early", "mid"):
            fs = [r for r in fq_of(rows, s, e)]
            av = sorted([r for r in fs if r["m"]["A"] is not None], key=lambda r: r["m"]["A"])
            k = max(1, int(round(0.10 * len(fs)))) if fs else 0
            for r in av[:k]:
                nlow += 1
                ndeg += 1 if degenerate_flags(r, fs) else 0
    out[8] = (nlow > 0 and ndeg >= 0.30 * nlow, "degenerate-flagged: %d of %d lowest-A decile candidates (%s)" % (ndeg, nlow, "%.0f%%" % (100.0 * ndeg / nlow) if nlow else "n/a"))
    # (9) hang-free lower A
    h = {"early": 0, "mid": 0}
    hd = []
    for e in ("early", "mid"):
        for s in LEGS7:
            fs = [r for r in fq_of(rows, s, e) if r["m"]["A"] is not None]
            a = _med([r["m"]["A"] for r in fs if r["u"]["n365"] == 0])
            b = _med([r["m"]["A"] for r in fs if r["u"]["n365"] > 0])
            if a is not None and b is not None and a < b:
                h[e] += 1
            hd.append("%s-%s %s|%s" % (s, e[0], f(a, "%.0f"), f(b, "%.0f")))
    out[9] = (h["early"] >= 5 and h["mid"] >= 5, "legs where hang-free candidates have the lower median A: early %d, mid %d of 7 (hang-free|others: %s)" % (h["early"], h["mid"], " ".join(hd)))
    facts["pred_out"] = out
    L = ["(5) THE PREDICTIONS SCORED (text frozen by digest %s; HIT = the stated condition holds, MISS = it does not; the miss named with its number)" % PRED_DIGEST]
    for i, p, t in PRED:
        ok, why = out[i]
        L.append("  (%d) %s -- p=%.2f: %s" % (i, "HIT " if ok else "MISS", p, why))
    L.append("  calibration: %d of %d hit; sum of the probabilities %.2f" % (sum(1 for i in out if out[i][0]), len(out), sum(p for _i, p, _t in PRED)))
    L.append("")
    return L


# ---------------------------------------------------------------------------------------------- (6) limits and (7) decision

def sec_limits(rows, bad, facts) -> list:
    L = ["(6) LIMITS. Every item is a DEBT (a re-run or a build cures it; the owner is named) or a ГРАНИЦА КОРПУСА (no run cures it)",
         "  - DEBT, owner T-621 step 2: documents of the farm directories have no floor (no T-509 cache cell); the price table there rests on the cycle income and the cycles count only. A fresh floor (scripts/t508_floor_levers.measure, about 5 s a document) for the champion controls and the arms that matter is the cure.",
         "  - DEBT, owner T-621 step 2: the tied capital of a cycle that opens and closes inside one hour is sampled at that hour's close (the card's lot_seconds would give it exactly, history documents carry none); the share of such cycles is printed in section 1; it under-counts the cheap, quick cycles only.",
         "  - DEBT, owner T-621 step 2: the end mark of an open cycle is the floating at the tape end WITHOUT swap (T-594 note); A uses the realized profit, A_mark adds the mark and is refused where realized + mark is not positive.",
         "  - ГРАНИЦА КОРПУСА: two history eras and one our era per leg are the only independent observations of persistence; a metric that passes between two eras of the same tape family has been tested twice, not on new markets. Cycles of 365 days or more are few (T-594: 28 such baskets over 20 leg-eras), so the stuck-day numbers hang on a handful of events per leg.",
         "  - ГРАНИЦА КОРПУСА: the unselected draw f_ comes from one generator (logs/t509/fresh_<SYM>.json, seed 1004); the sets of the lever arms are what earlier programs chose to run, not a designed sweep.",
         "  - ГРАНИЦА КОРПУСА: a retrospective pairing is not a counterfactual (closing earlier rewrites everything after, T-343.4); the engine would have to run the closing rule to know its money.",
         ""]
    return L


def sec_decision(facts) -> list:
    L = ["(7) DECISION PER LEG (rules D1-D3 of the prediction block applied): a farm search on closure quality is LAWFUL on a leg only if rank_signal permits ranking by log A in BOTH directions on that leg's unselected draw.",
         "  %-7s | %-9s | %s" % ("leg", "search", "reason (rho early->mid, mid->early; d/s)")]
    law = []
    for s in LEGS7:
        p = facts["persist"].get(("f", "early", "mid", s, "A"))
        if not p or p.get("too_few"):
            L.append("  %-7s | %-9s | too few shared candidates" % (s, "NOT USABLE"))
            continue
        ok = p["fwd"]["allowed"] and p["back"]["allowed"]
        law.append(s) if ok else None
        L.append("  %-7s | %-9s | rho %+.2f / %+.2f, d/s %s / %s" % (s, "LAWFUL" if ok else "NOT USABLE", p["fwd"]["rho"], p["back"]["rho"], f(p["fwd"]["ratio"], "%.2f"), f(p["back"]["ratio"], "%.2f")))
    L.append("  EURUSD, GBPNZD, NZDUSD: no mid-era draw, so persistence cannot be measured: NOT USABLE until it exists (DEBT, owner T-621 step 2).")
    L.append("  legs where a search is lawful: %s" % (", ".join(law) or "none"))
    L.append("")
    return L


# ============================================================================== the self-test: every number class on a tiny synthetic document set (no real document, no engine)

T0 = 1274313600                                    # 2010-05-20 00:00:00 UTC, the first hour of the early era


def _iso(ep: float) -> str:
    return dt.datetime.utcfromtimestamp(ep).strftime("%Y-%m-%dT%H:%M:%S.000000000")


def synth_sides(hours: int, long_margin, short_margin) -> dict:
    he = [T0 + 3600 * i for i in range(hours)]
    return {"long": {"hour_epoch": he, "margin_close": [long_margin(i) if callable(long_margin) else long_margin for i in range(hours)]},
            "short": {"hour_epoch": he, "margin_close": [short_margin(i) if callable(short_margin) else short_margin for i in range(hours)]}}


def synth_cycle(direction, start_h, life_h, profit, levels=1, closed=True) -> dict:
    o = T0 + 3600 * start_h
    return {"direction": direction, "levels": levels, "open_time": _iso(o), "close_time": _iso(o + 3600 * life_h) if closed else None, "lifetime_hours": float(life_h), "profit": float(profit), "closed": closed}


def synth_unit(life_days: float, profit: float, margin: float = 10.0, n_cycles: int = 10, levels: int = 2, hours: int = 0) -> dict:
    """A document of n_cycles equal cycles, spaced so none overlaps: the unit the report-level tests are built from."""
    life_h = life_days * 24.0
    hours = hours or int(n_cycles * (life_h + 1)) + 2
    cyc = [synth_cycle(1, int(i * (life_h + 1)), life_h, profit / n_cycles, levels) for i in range(n_cycles)]
    return closure_numbers(cyc, synth_sides(hours, margin, 0.0))


def synth_row(sym, era, d, arm, hexv, unit, cfg="x", money=None, static=None) -> "Row":
    return Row(key="%s/%s_%s_%s" % (d, sym, arm, era), sym=sym, era=era, dir=d, arm=arm, prefix=arm.split("_")[0] if "_" in arm else arm, hex=hexv, cfg=cfg, static=static, u=unit, m=derived(unit), money=money)


def self_test() -> int:
    import tempfile

    def check(cond, msg):
        if not cond:
            raise AssertionError(msg)

    close = lambda a, b, tol=1e-9: a is not None and abs(a - b) <= tol * max(1.0, abs(b))     # noqa: E731
    # ---- the integral: a constant margin of 10 over a cycle of 24 hours is exactly 10 capital-days
    S = synth_sides(96, 10.0, 0.0)
    u = closure_numbers([synth_cycle(1, 0, 24, 5.0)], S)
    check(close(u["locked"], 10.0), "locked: margin 10 x 1 day = 10 capital-days, got %r" % u["locked"])
    check(close(u["mean_peak"], 10.0) and u["overlaps"] == 0, "peak of a constant margin is the margin")
    # a stepped margin: 10 for 12 hours then 30 for 12 hours = 0.5 x 10 + 0.5 x 30 = 20 capital-days; peak 30
    S2 = synth_sides(96, lambda i: 10.0 if i < 12 else 30.0, 0.0)
    u2 = closure_numbers([synth_cycle(1, 0, 24, 5.0)], S2)
    check(close(u2["locked"], 20.0), "stepped margin integral 20, got %r" % u2["locked"])
    check(close(u2["mean_peak"], 30.0), "dearness is the PEAK of the life, got %r" % u2["mean_peak"])
    # the SHORT side is read for direction -1 and the long side is not
    S3 = synth_sides(96, 10.0, 50.0)
    u3 = closure_numbers([synth_cycle(-1, 0, 24, 5.0)], S3)
    check(close(u3["locked"], 50.0), "a direction -1 cycle reads the short margin, got %r" % u3["locked"])
    # ---- open cycles are aged to the tape end, counted in locked and in the end mark, and NOT in the realized profit
    S4 = synth_sides(96, 10.0, 0.0)
    u4 = closure_numbers([synth_cycle(1, 0, 24, 5.0), synth_cycle(1, 30, 66, -40.0, closed=False)], S4)
    check(u4["n_open"] == 1 and close(u4["realized"], 5.0) and close(u4["mark"], -40.0), "open cycle: end mark -40 apart from realized 5")
    check(close(u4["locked"], 10.0 + 10.0 * 66 / 24.0), "open cycle integrates to the tape end, got %r" % u4["locked"])
    check(close(u4["oldest_open"], 66 / 24.0) and u4["n365"] == 0, "oldest open age in days")
    # ---- the ratio refusal: a non-positive profit base prints nothing
    d4 = derived(u4)
    check(close(d4["A"], u4["locked"] / 5.0), "A over the realized profit 5")
    check(d4["A_mark"] is None, "A_mark refused: realized + mark = -35 is not positive")
    check(ratio_or_none(10.0, 0.0) is None and ratio_or_none(10.0, -3.0) is None and close(ratio_or_none(10.0, 4.0), 2.5), "ratio_or_none")
    u5 = closure_numbers([synth_cycle(1, 0, 24, -3.0)], S)
    check(derived(u5)["A"] is None and derived(u5)["B1"] is None and derived(u5)["B2"] is None, "a losing document has no A, B1, B2")
    # ---- the halves: one cycle in each half of a 96-hour tape; the halves add up to the whole
    u6 = closure_numbers([synth_cycle(1, 0, 24, 6.0), synth_cycle(1, 60, 24, 2.0)], S)
    check(close(u6["lock_h1"], 10.0) and close(u6["lock_h2"], 10.0) and close(u6["lock_h1"] + u6["lock_h2"], u6["locked"]), "locked splits at the tape middle (hour 48)")
    check(close(u6["prof_h1"], 6.0) and close(u6["prof_h2"], 2.0), "realized profit goes to the half where the cycle CLOSED")
    d6 = derived(u6)
    check(close(d6["A_h1"], 10.0 / 6.0) and close(d6["A_h2"], 10.0 / 2.0), "A per half")
    check(close(d6["stab"], abs(10.0 / 6.0 - 5.0) / (0.5 * (10.0 / 6.0 + 5.0))), "stability = relative half-to-half spread, got %r" % d6["stab"])
    u7 = closure_numbers([synth_cycle(1, 0, 24, 6.0)], S)
    check(derived(u7)["A_h2"] is None and derived(u7)["stab"] is None, "an empty profit half gives no A and no stability")
    # a cycle that straddles the middle is split by time
    u8 = closure_numbers([synth_cycle(1, 36, 24, 4.0)], S)
    check(close(u8["lock_h1"], 10.0 * 12 / 24.0) and close(u8["lock_h2"], 10.0 * 12 / 24.0), "a straddling cycle splits its locked by time")
    # ---- dearness weighting: peaks 10 and 30 -> mean peak 20, relative 0.5 and 1.5
    S5 = synth_sides(120, lambda i: 10.0 if i < 24 else 30.0 if 48 <= i < 72 else 0.0, 0.0)
    u9 = closure_numbers([synth_cycle(1, 0, 24, 4.0), synth_cycle(1, 48, 24, 4.0)], S5)
    check(close(u9["mean_peak"], 20.0) and close(u9["locked"], 40.0), "mean peak 20, locked 10 + 30")
    check(close(u9["b1"], 10.0 * 0.5 + 30.0 * 1.5) and close(u9["b2"], 10.0 * 0.25 + 30.0 * 2.25), "B1 = sum locked x rel, B2 = sum locked x rel^2, got %r %r" % (u9["b1"], u9["b2"]))
    d9 = derived(u9)
    check(close(d9["B1"], 50.0 / 8.0) and close(d9["B2"], 70.0 / 8.0), "B over the realized profit 8")
    # B is scale free in the lot size: margins x7 leave B1 unchanged in the ratio sense, A scales (locked x7) -- the relative dearness cancels
    S6 = synth_sides(120, lambda i: 70.0 if i < 24 else 210.0 if 48 <= i < 72 else 0.0, 0.0)
    u10 = closure_numbers([synth_cycle(1, 0, 24, 4.0), synth_cycle(1, 48, 24, 4.0)], S6)
    check(close(u10["b1"], 7.0 * u9["b1"]), "relative dearness: B1 numerator scales only with the locked, linearly")
    # ---- C and the reference shares
    cyc = [synth_cycle(1, 0, 24 * 10, 1.0, levels=5), synth_cycle(1, 300, 24 * 100, 1.0, levels=10), synth_cycle(1, 3000, 24 * 200, 1.0, levels=5), synth_cycle(-1, 0, 24 * 400, -9.0, levels=20, closed=False)]
    u11 = closure_numbers(cyc, synth_sides(24 * 4000, 1.0, 1.0))
    check(close(derived(u11)["C"], (10 + 100 + 200 + 400) / 40.0), "C = lifetime days over levels, got %r" % derived(u11)["C"])
    check(close(u11["s30"], 0.25) and close(u11["s90"], 0.25) and close(u11["s180"], 0.5), "shares closed within 30/90/180 days, got %r %r %r" % (u11["s30"], u11["s90"], u11["s180"]))
    check(u11["n365"] == 1 and close(u11["stuck"], 20.0 + 220.0) and close(u11["max_life"], 400.0), "n365 and stuck days = sum max(0, life - 180)")
    # ---- overlap detection (the attribution assumes one cycle per side)
    u12 = closure_numbers([synth_cycle(1, 0, 24, 1.0), synth_cycle(1, 12, 24, 1.0)], S)
    check(u12["overlaps"] == 1, "overlapping cycles of one side are counted")
    # ---- the sub-hour cycle is sampled at the hour close: with margin 0 at that close it counts as zero locked and is reported
    S7 = synth_sides(48, lambda i: 0.0, 0.0)
    u13 = closure_numbers([synth_cycle(1, 3, 0.25, 1.0)], S7)
    check(close(u13["zero_locked"], 1.0), "zero-locked share reported")
    # ---- name parsing and the inventory by file name
    p = parse_name("AUDCAD_f_048f0068_2010-05-20_2014-12-01.json.gz")
    check(p and p["sym"] == "AUDCAD" and p["prefix"] == "f" and p["hex"] == "048f0068" and p["window"] == "2010-05-20_2014-12-01" and not p["farm"], "parse pool name")
    p2 = parse_name("USDJPY_noop_2015-01-20_2022-05-01.farm.json.gz")
    check(p2 and p2["arm"] == "noop" and p2["hex"] is None and p2["farm"], "parse farm noop name")
    p3 = parse_name("EURCAD_w16t_0123abcd_2015-01-20_2022-05-01.farm.json.gz")
    check(p3 and p3["prefix"] == "w16t" and p3["hex"] == "0123abcd", "parse arm with a hex")
    check(parse_name("junk.json.gz") is None and parse_name("AUDCAD_f_1_2010.json.gz") is None, "not a run document name")
    with tempfile.TemporaryDirectory() as td:
        pool = os.path.join(td, "pool")
        farm = os.path.join(td, "farm")
        os.makedirs(os.path.join(farm, "s1x"))
        os.makedirs(pool)
        for fn in ("AUDCAD_f_048f0068_2010-05-20_2014-12-01.json.gz", "AUDCAD_f_048f0068_2015-01-20_2022-05-01.json.gz", "AUDCAD_f_048f0068_2008-02-01_2010-05-20.json.gz", "notes.txt", "weird.json.gz", "AUDCAD_f_048f0068_2010-05-20_2014-12-01.json.gz.meta.json"):
            io.open(os.path.join(pool, fn), "wb").write(b"x")
        io.open(os.path.join(farm, "s1x", "AUDCAD_noop_2010-05-20_2014-12-01.farm.json.gz"), "wb").write(b"x")
        inv = inventory(pool, farm)
        check(len(inv) == 5, "inventory sees 3 pool + 1 farm run documents + 1 unparsed, got %d" % len(inv))
        check(sum(1 for e in inv if e.get("era") in ERA_WINDOW) == 3 and sum(1 for e in inv if e.get("unparsed")) == 1, "two eras + the farm noop are eras; the 2008 window is not; weird.json.gz is unparsed")
        # ---- the build: resumable, an unreadable document is recorded as an error, not dropped
        up = os.path.join(td, "units.jsonl")
        docs = {}
        d_ok = {"cycles_raw": [synth_cycle(1, 0, 24, 5.0)], "sides": S, "config_patch": {"a": 1}, "symbol": "AUDCAD", "window": ["2010-05-20", "2014-12-01"], "arm": "f_048f0068", "run_id": "abcd1234efgh"}
        ents = [e for e in inv if e.get("era") in ERA_WINDOW]
        for e in ents:
            docs[e["path"]] = d_ok
        docs[ents[0]["path"]] = None
        rd = lambda path: docs[path] if docs[path] is not None else (_ for _ in ()).throw(ValueError("unreadable"))      # noqa: E731
        r1 = build(units_path=up, entries=[dict(e) for e in ents], reader=rd, log=lambda *_a: None)
        check(r1["todo"] == 3 and r1["done"] == 3 and r1["errors"] == 1, "first build: 3 documents, 1 error, got %r" % r1)
        r2 = build(units_path=up, entries=[dict(e) for e in ents], reader=rd, log=lambda *_a: None)
        check(r2["todo"] == 0, "second build: nothing to do (resumable on size + mtime), got %r" % r2)
        us = load_units(up)
        check(len(us) == 3 and sum(1 for v in us.values() if v.get("error")) == 1 and sum(1 for v in us.values() if v.get("u")) == 2, "the cache holds the error record and the two good ones")
        rows_t, bad_t = load_rows(up, with_money=False)
        check(len(rows_t) == 2 and len(bad_t) == 1, "load_rows: two valid rows, one refused")
        # ---- the fresh money pass: computed once per (size, mtime), joined onto the row by key
        fp = os.path.join(td, "money_fresh.json")
        good_keys = [k for k, v in us.items() if v.get("u")]
        calls = []
        meas = lambda doc, era: (calls.append(era), {"floor": 7.0, "income": 3.0, "trades": 2, "yearly": 0.1})[1]      # noqa: E731
        n1 = fresh_money_pass(good_keys, us, path=fp, measure=meas, reader=lambda k: {}, log=lambda *_a: None)
        n2 = fresh_money_pass(good_keys, us, path=fp, measure=meas, reader=lambda k: {}, log=lambda *_a: None)
        check(n1 == 2 and n2 == 0 and len(calls) == 2, "fresh money: computed once per document, cached after")
        rows_m, _b = load_rows(up, with_money=True, fresh_path=fp)
        check(all(r["money"] and r["money"]["floor"] == 7.0 for r in rows_m), "the fresh cell is joined onto pool rows only when the stamp matches")
    # ---- persistence (rank_signal): a perfectly transferring metric is usable, noise is not usable, the controls are computed
    import rank_signal as RS
    A = dict(("h%02d" % i, synth_row("AUDCAD", "early", "pool_t485", "f_h%02d" % i, "h%02d" % i, synth_unit(1.0 + i * 0.5, 10.0 + i))) for i in range(30))
    B = dict(("h%02d" % i, synth_row("AUDCAD", "mid", "pool_t485", "f_h%02d" % i, "h%02d" % i, synth_unit(1.0 + i * 0.5, 10.0 + i))) for i in range(30))
    pa = persist_one(A, B, METRICS[0])
    check(pa["n"] == 30 and pa["fwd"]["allowed"] and pa["back"]["allowed"] and pa["fwd"]["rho"] > 0.9, "identical eras: ranking by A is usable, got %r" % pa.get("fwd"))
    check(pa["top_fwd"][0] is not None and pa["top_fwd"][0] < pa["top_fwd"][1], "the better half beats a random half when the order carries over")
    Bn = dict(("h%02d" % i, synth_row("AUDCAD", "mid", "pool_t485", "f_h%02d" % i, "h%02d" % i, synth_unit(1.0 + ((i * 7) % 30) * 0.5, 10.0 + ((i * 11) % 30)))) for i in range(30))
    pn = persist_one(A, Bn, METRICS[0])
    check(not (pn["fwd"]["allowed"] and pn["back"]["allowed"]), "scrambled eras: ranking is not usable, got %r" % pn.get("fwd"))
    check(word_of(pn["fwd"]) == "not usable" and word_of(pa["fwd"]) == "usable", "the verdict words")
    few = persist_one(dict(list(A.items())[:5]), dict(list(B.items())[:5]), METRICS[0])
    check(few.get("too_few") and few["n"] == 5, "fewer than MIN_RANK_N shared candidates: too few, not usable")
    # a different config digest under the same hex is a different candidate
    B2 = dict(B)
    B2["h00"] = synth_row("AUDCAD", "mid", "pool_t485", "f_h00", "h00", synth_unit(2.0, 10.0), cfg="other")
    a_, b_ = vectors(A, B2, METRICS[0][1], True)
    check(len(a_) == 29, "same hex but another config digest is dropped from the pair")
    # a card (our era) is matched by the hex alone
    check(same_candidate(synth_row("AUDCAD", "early", "pool_t485", "c_h1", "h1", synth_unit(1, 1), cfg="p"), synth_row("AUDCAD", "ours", "card/x", "c_h1", "h1", synth_unit(1, 1), cfg="q")), "card matched by hex")
    # a non-positive profit gives no log A: that candidate leaves the vector
    losing = dict(B)
    losing["h01"] = synth_row("AUDCAD", "mid", "pool_t485", "f_h01", "h01", synth_unit(2.0, -5.0))
    a_, b_ = vectors(A, losing, METRICS[0][1], True)
    check(len(a_) == 29, "a losing document drops out of the A vector")
    # ---- degenerate flags are flags, never exclusions
    ref = [synth_row("AUDCAD", "early", "pool_t485", "f_r%d" % i, "r%d" % i, synth_unit(2.0, 100.0, n_cycles=20, hours=1000)) for i in range(5)]
    quiet = synth_row("AUDCAD", "early", "pool_t485", "f_q", "q", synth_unit(2.0, 100.0, n_cycles=2, hours=1000))
    tiny = synth_row("AUDCAD", "early", "pool_t485", "f_t", "t", synth_unit(2.0, 1.0, n_cycles=20, hours=1000))
    loser = synth_row("AUDCAD", "early", "pool_t485", "f_l", "l", synth_unit(2.0, -3.0, n_cycles=20, hours=1000))
    check("hardly-trading" in degenerate_flags(quiet, ref) and "tiny-take" in degenerate_flags(tiny, ref) and "income<=0" in degenerate_flags(loser, ref), "degenerate flags named")
    check(degenerate_flags(ref[0], ref) == [], "a normal candidate carries no flag")
    # ---- parents and the paired effect
    parent = synth_row("AUDCAD", "early", "pool_t485", "f_abc", "abc", synth_unit(10.0, 100.0))
    arm = synth_row("AUDCAD", "early", "pool_t485", "p06_abc", "abc", synth_unit(4.0, 80.0))
    noop = synth_row("AUDCAD", "early", "farm/s1d", "noop", None, synth_unit(10.0, 100.0))
    st = synth_row("AUDCAD", "early", "farm/s1d", "st160", None, synth_unit(5.0, 90.0))
    cell = [parent, arm, noop, st]
    pp, kind = parent_of(arm, cell, noop)
    check(pp is parent and kind == 1, "kind 1: the f_ twin of the same hex")
    pp, kind = parent_of(st, cell, noop)
    check(pp is noop and kind == 2, "kind 2: the noop of the same directory")
    ef = pair_effect(arm, parent)
    check(close(ef["A_ratio"], derived(arm["u"])["A"] / derived(parent["u"])["A"]) and close(ef["inc_chg"], -0.2) and close(ef["cyc_ratio"], 1.0), "pair_effect: A ratio, income change -20 percent, cycles ratio 1")
    check(ef["A_ratio"] <= 0.5 + 1e-9 and ef["inc_chg"] >= -0.3, "a halving arm with a 20 percent income cost qualifies for prediction (5)")
    check(close(ef["stuck_removed"] if ef["stuck_removed"] is not None else 0.0, 1.0 - arm["u"]["stuck"] / parent["u"]["stuck"]) if parent["u"]["stuck"] > 0 else ef["stuck_removed"] is None, "stuck removed share")
    check(close(ef["lock_ratio"], 0.4) and close(ef["real_ratio"], 0.8) and close(ef["A_ratio"], ef["lock_ratio"] / ef["real_ratio"]), "the decomposition: A ratio = lock ratio / real ratio (which half moved)")
    # ---- the full report pipeline on a synthetic corpus (7 legs, two eras, 30 candidates, a control, a few arms): every section runs and says its words
    rows = []
    for si, sym in enumerate(LEGS7):
        for era in ("early", "mid"):
            for i in range(30):
                rows.append(synth_row(sym, era, "pool_t485", "f_h%02d" % i, "h%02d" % i, synth_unit(1.0 + i * 0.5 + (si if era == "mid" else 0) * 0.1, 10.0 + i + si), money={"floor": 100.0 + i, "income": 10.0 + i, "yearly": 0.1 + 0.01 * i, "trades": 50}))
            rows.append(synth_row(sym, era, "farm/s1d", "noop", None, synth_unit(8.0, 60.0)))
            rows.append(synth_row(sym, era, "pool_t485", "p06_h03", "h03", synth_unit(2.0, 12.0)))
    facts = {}
    txt = []
    txt += sec_inventory([], rows, [])
    txt += sec_metrics(rows, facts)
    txt += sec_persistence(rows, facts)
    txt += sec_price(rows, facts)
    txt += score_predictions(rows, facts)
    txt += sec_limits(rows, [], facts)
    txt += sec_decision(facts)
    blob = "\n".join(txt)
    check("(1) INVENTORY" in blob and "(2A) THE CHAMPION CONTROL" in blob and "(3E) THE WORD PER LEG" in blob and "(4) THE PRICE" in blob and "(5) THE PREDICTIONS SCORED" in blob and "(7) DECISION PER LEG" in blob, "all sections present")
    check(blob.count("LAWFUL") >= 1 and "ГРАНИЦА КОРПУСА" in blob and "DEBT, owner T-621" in blob, "the decision words and the caveat kinds are printed")
    check(len(facts["pred_out"]) == len(PRED), "every prediction is scored")
    check(all(("T-" in l or "ГРАНИЦА" in l) for l in txt if l.startswith("  - ")), "every limit names its owner or the corpus border")
    check("−" not in blob and "×" not in blob and "≈" not in blob, "the report carries no look-alike math glyph")
    # ---- the frozen prediction text
    check(hashlib.md5(prediction_text().encode("utf-8")).hexdigest() == PRED_DIGEST, "PRED_DIGEST: the written predictions and rules are frozen (a prediction is not edited after its run)")
    check(len(PRED) == 9 and all(0 < p < 1 for _i, p, _t in PRED) and len(DECISIONS) == 3, "nine predictions with probabilities, three decision rules")
    print("self-test t621_closure_census: OK")
    return 0


# ============================================================================== the report and the command line

def write_report(units_path: str = UNITS, out_path: str = REPORT, log=print) -> dict:
    inv = inventory()
    rows, bad = load_rows(units_path)
    now = dt.datetime.now().strftime("%d.%m.%Y %H:%M")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    facts = {}
    parts = [head_lines(rows, bad, inv, now) + sections_list() + definitions_lines() + prediction_lines() + [""]]
    with io.open(out_path, "w", encoding="utf-8", newline="\n") as fh:
        def put(lines):
            fh.write("\n".join(lines) + "\n")
            fh.flush()
        put(parts[0])
        put(sec_inventory(inv, rows, bad))
        put(sec_metrics(rows, facts))
        put(sec_persistence(rows, facts))
        put(sec_price(rows, facts))
        put(score_predictions(rows, facts))
        put(sec_limits(rows, bad, facts))
        put(sec_decision(facts))
    log("[t621] report written: %s (%d rows, %d refused)" % (out_path, len(rows), len(bad)))
    return facts


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--build", action="store_true", help="compute the per-document numbers into logs/t621/units.jsonl (resumable)")
    ap.add_argument("--limit", type=int, default=0, help="--build: stop after this many documents (the mini-run)")
    ap.add_argument("--money", action="store_true", help="fresh floor / income for the champion controls (about 5 s a document, no engine)")
    ap.add_argument("--report", action="store_true", help="write docs/reports/T621_closure_census.txt from the cached numbers")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.build:
        lower_priority()
        r = build(limit=a.limit)
        print("[t621] build:", r)
        return 0 if not r["errors"] else 1
    if a.money:
        recs = load_units()
        rows, _bad = load_rows(with_money=False)
        keys = []
        for cell in split_cells([r for r in rows if r["era"] in ERA_WINDOW]).values():
            c = control_of(cell)
            if c is not None:
                keys.append(c["key"])
        print("[t621] money pass over %d champion controls: %d computed" % (len(keys), fresh_money_pass(keys, recs)))
        return 0
    if a.report:
        write_report()
        return 0
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
