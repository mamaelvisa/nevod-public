#!/usr/bin/env python3
"""T-611 STEP 1: DOES THE AGE OF A GRID CYCLE, AT THE MOMENT IT OPENS ITS NEXT KNEE, TELL BEYOND THE KNEE NUMBER WHETHER IT WILL BECOME A HANG?  Read off EXISTING run documents (the static twins of
logs/t485_hist), no engine run, no tick file, no bars.

The operator's idea (18.10.2026, verbatim): if a grid keeps standing and keeps opening new knees instead of closing, the next knee's multiplier could be corrected to speed the take up.  Step 1 measures only
the SIGNAL; the lever (step 2, an age-keyed boost of the next knee) is NOT built here and waits for the decision rule printed at the end of the report.

WHAT IS REUSED.  scripts/t610_near_miss.py is imported as a module and not edited: the corpus lister (list_docs: unselected fresh candidates f_<hex> of the static twins, classes fresh / ceiling / roll, the p15
re-runs deduplicated), the reader, the ladders (lots, take by knee) from the champion card plus the document's own patch, the cycle parser, the implied pip value, the per-side hour arrays (None and PLACEHOLDER hours
skipped), the per-cycle hour-end series with the knee count k_i reconstructed from margin_close (snapped to the cumulative lots within 3 percent; the hour that contains the close shows the successor and is never used),
the validity gate (a document whose reconstruction does not hold is REFUSED, listed with its reasons) and the episode-block helpers (pair x window x half-year of the cycle's open).

DEFINITIONS (every number of the report).
  live sample      an hour-end sample of a cycle that t610 accepts (floating present, not a placeholder, margin held, inside the cycle) AND whose lot ratio snaps to the ladder within 3 percent; a sample that does not
                   snap is skipped like a hole in the data (its knee count would be a guess).
  KNEE OPENING     the first live sample whose knee count k_i is greater than the highest knee count seen before it in the same cycle (the first knee is the cycle's open and is NOT an event; the baseline before
                   the first live sample is knee 1).  If k jumps by more than one between two live samples every knee n in (k_prev, k_new] is recorded as an opening, all with the same hour bracket.
  bracket          the opening happened between the previous live sample and this one: age_lo = (previous live sample time - open time), age_hi = (this sample time - open time), in days.  age_lo is clipped at 0 and is 0
                   for the first live sample of a cycle.  A skipped hour (no tick, placeholder, unsnapped) makes the bracket longer; nothing is guessed inside it.  age_hi is the PRIMARY age, age_lo the sensitivity.
  CLOSES_7D        the cycle closes within 7 days after the upper end of the bracket (days <= 7 is in time, as FAILED(7 d) of t610); an OPEN cycle at the tape end is decided 'no' when the tape still ran 7 days or more
                   past the bracket, else it is censored (undecided, left out of the denominator).
  HANG(N)          the cycle's life >= N days (N = 30, 90, 180, 365), life = close - open, or tape end - open for a cycle still open (CENSORED).  A closed cycle is decided; an open cycle is a hang for sure when it is
                   already N days old and UNDECIDED otherwise (left out of the denominator of that N, counted in the report).
  COMPLETE FOLLOW-UP (sensitivity, 'cf'): the same outcomes, but a cycle is decided for HANG(N) only when the tape ran N days past its open (and CLOSES_7D only when 7 days past the bracket), closed or not.  The
                   builder's convention above counts a closed cycle near the tape end as decided and leaves an equally old OPEN one out, which biases P(hang) down in the last N days of every tape; 'cf' removes that.
  age buckets      under 6 h, 6-24 h, 1-3 d, 3-7 d, 7-14 d, over 14 d on age_hi (and age_lo as a sensitivity block); the lower edge belongs to the bucket (exactly 1 day is '1-3 d').
  episode block    pair x window x half-year of the cycle's open date; the unit of independence of every interval (2000 bootstrap resamples of whole blocks, fixed seed).  A cell with fewer than 5 blocks is 'thin'.
  the RULE         'knee n0 or more AND age_hi >= A_n': A_n = the 75th percentile (the 50th as a sensitivity) of age_hi at the opening of knee n among the openings whose cycle CLOSED within 7 days after (the
                   'normal' arrivals), computed on the TRAINING era only and applied to the TEST era, BOTH directions (early -> mid and mid -> early); never searched.  A knee with fewer than 20 normal arrivals in the
                   training era has no A_n and is not flagged.  The plain '3 days or more' variant is printed beside it for information.

    python -X utf8 scripts/t611_signal.py --self-test
    python -X utf8 scripts/t611_signal.py --check-primary                       # the identity on EURCAD f_13b857df early (896 knee openings, 321 at >= 1 d, 51 at >= 7 d, 1 at >= 30 d)
    python -X utf8 scripts/t611_signal.py --run --syms EURCAD,USDJPY,GBPCHF --eras early,mid --classes fresh --write docs/reports/T611_signal.txt
    python -X utf8 scripts/t611_signal.py --run --classes fresh,ceiling --write PATH     # fresh = the MAIN corpus, ceiling = a separate part
    python -X utf8 scripts/t611_signal.py --status

Per-document results (the cycles and the openings) are cached in logs/t611 under a key that includes the md5 of THIS script and of scripts/t610_near_miss.py, so any edit of either recomputes everything.
One document takes about 1 s and 200 MB; the whole pass of 240 documents is a few minutes on one core.
"""
# table:ok - this report is DESCRIPTIVE: counts and probabilities of knee openings by knee number and age with their episode blocks, a train/test rule and the scorer of predict_1018signal; it is not a paired lever verdict table
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import sys
import time
import warnings

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t610_near_miss as T  # noqa: E402

SCHEMA = 1
CACHE_DIR = os.path.join(ROOT, "logs", "t611")
DAY = 86400.0
KNEE_LO, KNEE_HI = 2, 15                   # the rows of the knee tables; a knee above KNEE_HI is folded into the last row
NK = KNEE_HI - KNEE_LO + 1
BUCKET_EDGES = (0.25, 1.0, 3.0, 7.0, 14.0)  # days; the lower edge belongs to the bucket
BUCKET_NAMES = ("<6h", "6-24h", "1-3d", "3-7d", "7-14d", ">14d")
NBK = len(BUCKET_NAMES)
HANGS = (30, 90, 180, 365)
HEADLINE_HANG = 90
CLOSE_DAYS = 7.0
OLD_EDGE = 3.0                             # 'the OLDEST age bucket (over 3 days)' of predict_1018signal item (2): age_hi >= 3 days
SIGN_KNEES = (5, 6, 7, 8, 9, 10)
LIFT_KNEES = (6, 7, 8, 9, 10)
SIGN_EDGES = (3.0, 14.0, 1.0, 7.0)         # the 'top age' readings of the sign table: over 3 days (the headline), over 14 days (the literal top bucket), 1 day, 7 days
RULE_N0, RULE_N0_SENS = 5, (6, 8)
RULE_Q, RULE_Q_SENS = 0.75, 0.5
MIN_TRAIN = 20                             # normal arrivals a knee needs in the training era to get an A_n
MIN_SIGN_N = 10                            # a sign cell needs this many decided openings in the top group AND in the rest
MIN_LIFT_N = 10                            # item (2): a knee needs this many decided openings in the oldest bucket to be scored
MIN_CELL_N = 30                            # item (5): a cell needs this many decided openings (and 5 blocks) to be scored
THIN_BLOCKS = 5
BOOT_R = 2000
BOOT_SEED = 611018
CI_MIN_VALID = 0.9                         # an interval is printed only when this share of the resamples has a defined value
S1_MAX_PCT = 70                            # item (1): the majority sign covers at most 70 percent of the cells
S2_MAX_X = 2                               # item (2): the oldest bucket's share is at most 2 times the knee's
S3_MAX_SHARE_PCT = 15                      # item (3): the flagged subset is at most 15 percent of the openings
S3_MAX_RECALL_PCT = 60                     # item (3): and holds at most 60 percent of the eventual hang90 cycles
S4_MAX_PREC_PCT = 35                       # item (4)
ERA_ORDER = {"early": 0, "mid": 1}
PRED_ID = "predict_1018signal"


# ----------------------------------------------------------------------------------------------------------------
# small pure helpers
# ----------------------------------------------------------------------------------------------------------------
def bucket_of(age):
    """Index 0..5 of the age bucket(s) of an age in days; the lower edge belongs to the bucket (exactly 1 day is bucket 2, '1-3d')."""
    return np.searchsorted(np.asarray(BUCKET_EDGES), np.asarray(age, dtype=float), side="right")


def knee_row(n):
    """Row index of the knee tables for knee number(s) n (2..15; above 15 folded into the last row)."""
    return np.minimum(np.asarray(n), KNEE_HI) - KNEE_LO


def _sgn(x) -> int:
    return (x > 0) - (x < 0)


def pct(num, den, nd: int = 1) -> str:
    return "n/a" if not den else "%.*f%%" % (nd, 100.0 * num / den)


def extract_events(t, k, good, o: float, split: bool = True, base_first: bool = False, skip_unsnapped: bool = True) -> tuple:
    """The knee openings of ONE cycle from its hour-end samples: t (epoch of each hour end), k (knee count), good (the lot ratio snapped to the ladder), o (open epoch).  Returns (events, info); an event is
    (knee n, age_lo, age_hi, t_hi, first) with ages in days from the open, first = the opening was seen at the cycle's first live sample (age_lo is then 0 by rule).  Unsnapped samples are skipped (info['skipped']).
    The running maximum of k is the baseline (a dip is no event; info['dips'] counts them).  split=True records every knee of a jump as its own event; base_first=True takes the first live sample's k as the baseline
    instead of knee 1; skip_unsnapped=False reads the nearest ladder knee of EVERY sample (the scout's count).  Only the identity check against the scout uses the other settings."""
    t = np.asarray(t, dtype=float)
    k = np.asarray(k)
    good = np.asarray(good, dtype=bool)
    gi = np.flatnonzero(good) if skip_unsnapped else np.arange(len(good))
    info = {"skipped": int(len(good) - len(gi)), "dips": 0, "kmax": 1}
    if gi.size == 0:
        return [], info
    kg, tg = k[gi].astype(int), t[gi]
    run_max = np.maximum.accumulate(kg)
    prev_max = np.concatenate(([int(kg[0]) if base_first else 1], run_max[:-1]))
    info["dips"] = int(np.count_nonzero(kg < prev_max))
    info["kmax"] = max(1, int(run_max[-1]))
    ev = []
    for r in np.flatnonzero(kg > prev_max).tolist():
        first = r == 0
        lo = 0.0 if first else max(0.0, (float(tg[r - 1]) - o) / DAY)
        hi = (float(tg[r]) - o) / DAY
        top = int(kg[r])
        for n in (range(int(prev_max[r]) + 1, top + 1) if split else (top,)):
            ev.append((n, lo, hi, float(tg[r]), 1 if first else 0))
    return ev, info


def hang_outcome(n_days: int, closed: bool, life: float, o: float, tape_end: float, cf: bool = False) -> tuple:
    """(is a hang of n_days or more, decided) for one cycle.  Builder's convention: a closed cycle is decided, an open one only when it is already n_days old; cf: decided only with n_days of tape past the open."""
    v = life >= n_days
    d = (o + n_days * DAY <= tape_end) if cf else (closed or v)
    return bool(v), bool(d)


def close7_outcome(closed: bool, cl, t_hi: float, tape_end: float, cf: bool = False) -> tuple:
    """(closes within 7 days after t_hi, decided).  days <= 7 is in time (as t610's FAILED(7 d)); an open cycle is decided 'no' when the tape ran 7 days or more past t_hi, else censored; cf: always needs 7 days of tape."""
    v = bool(closed) and (cl - t_hi) <= CLOSE_DAYS * DAY
    d = (t_hi + CLOSE_DAYS * DAY <= tape_end) if cf else (bool(closed) or (tape_end - t_hi) >= CLOSE_DAYS * DAY)
    return bool(v), bool(d)


# ----------------------------------------------------------------------------------------------------------------
# one document: cycles and openings (validity gate of t610)
# ----------------------------------------------------------------------------------------------------------------
def analyse_document(doc: dict, geom: dict, min_pv_n: int = T.PV_MIN_N, split: bool = True, base_first: bool = False, skip_unsnapped: bool = True) -> dict:
    """The per-document result (JSON-able): validity, the cycle records and the knee openings.  The sample counters of the validity gate are those of t610.analyse_document (samples, snapped, breaches)."""
    sd = doc["sides"]
    eps = np.asarray(sd["long"].get("hour_epoch") or sd["short"].get("hour_epoch") or [], dtype=np.int64)
    n = len(eps)
    tape_end = float(eps[-1]) + 3600.0 if n else 0.0
    cycles = T.parse_cycles(doc, tape_end)
    pvi = T.implied_pv(cycles, geom, min_pv_n)
    res = {"pv": pvi, "tape_end": tape_end, "n_hours": n, "samples": 0, "snapped": 0, "unsnapped": 0, "breach": 0, "dips": 0, "unseen": 0, "lost_cycles": 0, "cycles": [], "events": [], "valid": None}
    if pvi["value"] is None:
        res["valid"] = T.judge_validity(pvi, 0, 0, 0, min_pv_n)
        return res
    pv = pvi["value"]
    arr = dict((s, T.side_arrays(sd[T.SIDE_KEY[s]], n)) for s in T.SIDES)
    for c in cycles:
        lad = geom[c["side"]]
        ser = T.cycle_series(arr[c["side"]], eps, lad, pv, c["o"], c["cl"], c["levels"])
        pos = len(res["cycles"])
        rec = {"i": c["i"], "s": 1 if c["side"] == "buy" else 0, "o": c["o"], "cl": c["cl"], "c": 1 if c["closed"] else 0, "r": c["reason"], "K": min(max(int(c["levels"]), 1), len(lad["cum"])),
               "L": c["life"], "hy": list(T.halfyear_of(c["open_iso"])), "ns": 0, "nu": 0, "km": 1}
        res["cycles"].append(rec)
        if ser is None:
            continue
        m = len(ser["t"])
        ng = int(np.count_nonzero(ser["good"]))
        res["samples"] += m
        res["snapped"] += ng
        res["unsnapped"] += m - ng
        low = ser["d"] < -T.BREACH_TOL
        if low.any():
            at00 = (ser["t"] % 86400.0) == 0.0
            res["breach"] += int(np.count_nonzero(low & ~at00))
        evs, info = extract_events(ser["t"], ser["k"], ser["good"], c["o"], split, base_first, skip_unsnapped)
        rec["ns"], rec["nu"], rec["km"] = m, m - ng, info["kmax"]
        res["dips"] += info["dips"]
        res["unseen"] += max(0, rec["K"] - info["kmax"])
        res["lost_cycles"] += 1 if ng == 0 else 0
        for e in evs:
            res["events"].append([pos, e[0], e[1], e[2], e[3], e[4]])
    res["valid"] = T.judge_validity(pvi, res["samples"], res["snapped"], res["breach"], min_pv_n)
    return res


# ----------------------------------------------------------------------------------------------------------------
# documents: cache
# ----------------------------------------------------------------------------------------------------------------
def code_fingerprint() -> str:
    """The first 12 hex digits of the md5 of THIS script's bytes and of scripts/t610_near_miss.py's: a cached result is only as good as both."""
    try:
        with io.open(os.path.abspath(__file__), "rb") as f:
            mine = hashlib.md5(f.read()).hexdigest()
    except OSError:
        mine = "nocode"
    return hashlib.md5((mine + ":" + T.code_fingerprint()).encode("ascii")).hexdigest()[:12]


def my_md5() -> str:
    try:
        with io.open(os.path.abspath(__file__), "rb") as f:
            return hashlib.md5(f.read()).hexdigest()[:12]
    except OSError:
        return "nocode"


def doc_events(entry: dict, cache_dir: str = CACHE_DIR, use_cache: bool = True, write_cache: bool = True, hooks: dict = None) -> dict:
    """The result of one document: from logs/t611/<key>.json when the source file (size, mtime), both scripts' md5 and the geometry are unchanged, else computed and written.  `hooks` = {'read_doc','cfg','min_pv_n'}
    are injectable (the self-test)."""
    hooks = hooks or {}
    st = os.stat(entry["path"])
    cache = os.path.join(cache_dir, entry["key"] + ".json")
    sym = entry["sym"]
    try:
        cfg = (hooks.get("cfg") or T.champion_cfg)(sym)
    except Exception as e:                                      # noqa: BLE001 - a symbol with no champion card is a refused document, said in the report
        return _stub(entry, "champion config unavailable: %s" % (str(e)[:80],))
    min_pv_n = int(hooks.get("min_pv_n", T.PV_MIN_N))
    meta = {"schema": SCHEMA, "code": code_fingerprint(), "min_pv_n": min_pv_n, "src_size": st.st_size, "src_mtime_ns": st.st_mtime_ns}
    if use_cache and os.path.exists(cache):
        try:
            with io.open(cache, encoding="utf-8") as f:
                old = json.load(f)
        except (OSError, ValueError):
            old = None
        if old and old.get("patch") is not None and all(old.get("meta", {}).get(k) == v for k, v in meta.items()):
            gcfg = dict(cfg)
            gcfg.update(old["patch"])
            if T.geom_fingerprint(dict((s, T.ladder_of_cfg(gcfg, s)) for s in T.SIDES)) == old.get("geom_fp"):
                return old["result"]
    doc = (hooks.get("read_doc") or T.read_doc)(entry["path"])
    patch = dict(doc.get("config_patch") or {})
    gcfg = dict(cfg)
    gcfg.update(patch)
    geom = dict((s, T.ladder_of_cfg(gcfg, s)) for s in T.SIDES)
    res = analyse_document(doc, geom, min_pv_n)
    res.update({"name": entry["key"], "file": entry["file"], "sym": sym, "arm": entry["arm"], "cls": entry["cls"], "era": entry["era"], "window": entry["window"]})
    del doc
    if write_cache:
        os.makedirs(cache_dir, exist_ok=True)
        tmp = cache + ".tmp"
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"meta": meta, "geom_fp": T.geom_fingerprint(geom), "patch": patch, "result": res}, f, separators=(",", ":"))
        os.replace(tmp, cache)
    return res


def _stub(entry: dict, why: str) -> dict:
    return {"name": entry["key"], "file": entry["file"], "sym": entry["sym"], "arm": entry["arm"], "cls": entry["cls"], "era": entry["era"], "window": entry["window"], "valid": {"ok": False, "reasons": [why]},
            "pv": {"value": None, "n": 0, "mad_rel": None, "method": "", "all_value": None, "all_n": 0}, "tape_end": 0.0, "n_hours": 0, "samples": 0, "snapped": 0, "unsnapped": 0, "breach": 0, "dips": 0,
            "unseen": 0, "lost_cycles": 0, "cycles": [], "events": []}


def list_selection(syms, eras, classes, n_per: int = 0, keep_dups: bool = False, lister=None) -> tuple:
    """(entries, notes) of the requested classes.  The lister is always asked for fresh AND ceiling together, so the p15 re-run of a candidate whose f_<hex> parent is in the corpus is deduplicated
    (and noted) even when only the ceiling class is requested; the entries are filtered to the requested classes afterwards."""
    ents, notes = (lister or T.list_docs)(syms=syms, eras=eras, classes=("fresh", "ceiling"), n_per=n_per, keep_dups=keep_dups)
    return [e for e in ents if e["cls"] in classes], notes


def run(syms, eras, classes, n_per: int = 0, keep_dups: bool = False, cache_dir: str = CACHE_DIR, use_cache: bool = True, log=print, hooks: dict = None, lister=None) -> tuple:
    """(entries, results, notes): every document of the selection analysed (or read from its cache), in file order."""
    ents, notes = list_selection(syms, eras, classes, n_per, keep_dups, lister)
    results, t0 = [], time.time()
    for i, e in enumerate(ents, 1):
        t1 = time.time()
        try:
            r = doc_events(e, cache_dir, use_cache, True, hooks)
        except Exception as ex:                                 # noqa: BLE001 - one odd document must not end a long pass: it is REFUSED in the report, with its reason
            r = _stub(e, "analysis failed: %s: %s" % (type(ex).__name__, str(ex)[:100]))
        results.append(r)
        log("[T-611] %3d/%d %-62s %-8s %5.1f s | peak %5.0f MB | elapsed %5.0f s%s" % (i, len(ents), e["key"][:62], "accepted" if r["valid"]["ok"] else "REFUSED", time.time() - t1, T._peak_mb(), time.time() - t0,
                                                                                    "" if r["valid"]["ok"] else " | " + "; ".join(r["valid"]["reasons"])))
    return ents, results, notes


def status(syms, eras, classes, n_per: int = 0, keep_dups: bool = False, cache_dir: str = CACHE_DIR, log=print, lister=None) -> dict:
    """Counts of the selected documents by (pair, class, era): listed, cached with a current source and code, refused by the gate."""
    ents, notes = list_selection(syms, eras, classes, n_per, keep_dups, lister)
    tab, fp = {}, code_fingerprint()
    for e in ents:
        c = tab.setdefault((e["sym"], e["cls"], e["era"]), {"docs": 0, "cached": 0, "refused": 0})
        c["docs"] += 1
        cache = os.path.join(cache_dir, e["key"] + ".json")
        if os.path.exists(cache):
            try:
                with io.open(cache, encoding="utf-8") as f:
                    old = json.load(f)
                st = os.stat(e["path"])
                m = old.get("meta", {})
                if m.get("schema") == SCHEMA and m.get("code") == fp and m.get("src_size") == st.st_size and m.get("src_mtime_ns") == st.st_mtime_ns:
                    c["cached"] += 1
                    c["refused"] += 0 if old["result"]["valid"]["ok"] else 1
            except (OSError, ValueError, KeyError):
                pass
    for (sym, cls, era), c in sorted(tab.items()):
        log("[T-611] status %-7s %-8s %-6s: %3d documents, %3d cached, %d refused by the gate" % (sym, cls, era, c["docs"], c["cached"], c["refused"]))
    log("[T-611] status: %d documents in the selection, %d cached, %d notes" % (len(ents), sum(c["cached"] for c in tab.values()), len(notes)))
    return tab


# ----------------------------------------------------------------------------------------------------------------
# the corpus: arrays of cycles and openings, outcomes, blocks
# ----------------------------------------------------------------------------------------------------------------
class Corpus(object):
    """Cycles and knee openings of the ACCEPTED documents of `results` as numpy arrays.  cy: doc, sym, era, blk, side (1 buy), life, closed, o, cl (0 when open), tape_end, nev; ev: cyc (index into cy), n, alo, ahi, thi, first."""

    def __init__(self, results: list):
        self.results = results
        self.docs = [r for r in results if r["valid"]["ok"]]
        self.refused = [r for r in results if not r["valid"]["ok"]]
        self.syms = sorted(set(r["sym"] for r in self.docs))
        self.eras = sorted(set(r["era"] for r in self.docs), key=lambda e: (ERA_ORDER.get(e, 9), e))
        self.block_keys = {}
        cy = dict((k, []) for k in ("doc", "sym", "era", "blk", "side", "life", "closed", "o", "cl", "tape_end", "nev"))
        ev = dict((k, []) for k in ("cyc", "n", "alo", "ahi", "thi", "first"))
        for d, r in enumerate(self.docs):
            si, ei = self.syms.index(r["sym"]), self.eras.index(r["era"])
            base = len(cy["doc"])
            nev = [0] * len(r["cycles"])
            for e in r["events"]:
                nev[e[0]] += 1
            for pos, c in enumerate(r["cycles"]):
                bk = (r["sym"], r["era"], tuple(c["hy"]))
                bid = self.block_keys.setdefault(bk, len(self.block_keys))
                cy["doc"].append(d)
                cy["sym"].append(si)
                cy["era"].append(ei)
                cy["blk"].append(bid)
                cy["side"].append(c["s"])
                cy["life"].append(c["L"])
                cy["closed"].append(bool(c["c"]))
                cy["o"].append(c["o"])
                cy["cl"].append(c["cl"] if c["c"] and c["cl"] is not None else 0.0)
                cy["tape_end"].append(r["tape_end"])
                cy["nev"].append(nev[pos])
            for e in r["events"]:
                ev["cyc"].append(base + e[0])
                ev["n"].append(e[1])
                ev["alo"].append(e[2])
                ev["ahi"].append(e[3])
                ev["thi"].append(e[4])
                ev["first"].append(e[5])
        dt = {"doc": np.int32, "sym": np.int32, "era": np.int32, "blk": np.int32, "side": np.int8, "life": float, "closed": bool, "o": float, "cl": float, "tape_end": float, "nev": np.int32,
              "cyc": np.int64, "n": np.int32, "alo": float, "ahi": float, "thi": float, "first": np.int8}
        self.cy = dict((k, np.asarray(v, dtype=dt[k])) for k, v in cy.items())
        self.ev = dict((k, np.asarray(v, dtype=dt[k])) for k, v in ev.items())

    def event_cols(self, key: str):
        """The per-opening view of a per-cycle column."""
        return self.cy[key][self.ev["cyc"]]


def outcomes(corp: Corpus, conv: str = "spec") -> dict:
    """{'cyc': {N: (value, decided)}, 'ev': {N: (...), 'c7': (...)}}.  conv 'spec' = the builder's convention, 'cf' = complete follow-up."""
    cf = conv == "cf"
    cy, ev = corp.cy, corp.ev
    out = {"cyc": {}, "ev": {}}
    for N in HANGS:
        v = cy["life"] >= N
        d = (cy["o"] + N * DAY <= cy["tape_end"]) if cf else (cy["closed"] | v)
        out["cyc"][N] = (v, d)
        out["ev"][N] = (v[ev["cyc"]], d[ev["cyc"]])
    closed, cl, te = corp.event_cols("closed"), corp.event_cols("cl"), corp.event_cols("tape_end")
    v = closed & ((cl - ev["thi"]) <= CLOSE_DAYS * DAY)
    d = (ev["thi"] + CLOSE_DAYS * DAY <= te) if cf else (closed | ((te - ev["thi"]) >= CLOSE_DAYS * DAY))
    out["ev"]["c7"] = (v, d)
    return out


# ----------------------------------------------------------------------------------------------------------------
# block bootstrap
# ----------------------------------------------------------------------------------------------------------------
_W_CACHE: dict = {}


def boot_weights(nb: int, r: int = BOOT_R, seed: int = BOOT_SEED) -> np.ndarray:
    """(r, nb) integer weights of a resample of nb blocks drawn with replacement (a multinomial over blocks), fixed seed."""
    key = (nb, r, seed)
    if key not in _W_CACHE:
        _W_CACHE[key] = np.random.default_rng(seed).multinomial(nb, np.full(nb, 1.0 / nb), size=r).astype(float)
    return _W_CACHE[key]


def boot_ci(x: np.ndarray, lo: float = 2.5, hi: float = 97.5, min_valid: float = CI_MIN_VALID) -> tuple:
    """The percentile interval along axis 0 of resampled values; nan where fewer than min_valid of the resamples have a value."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        a = np.nanpercentile(x, [lo, hi], axis=0)
    ok = np.mean(~np.isnan(x), axis=0) >= min_valid
    return np.where(ok, a[0], np.nan), np.where(ok, a[1], np.nan)


def ratio_ci(blk: np.ndarray, num: np.ndarray, den: np.ndarray) -> dict:
    """Ratio of sums over episode blocks with its bootstrap interval: {'num','den','point','lo','hi','blocks'}; blk = block id of each item, num / den its numerator and denominator."""
    out = {"num": float(np.sum(num)), "den": float(np.sum(den)), "point": None, "lo": None, "hi": None, "blocks": 0}
    if len(blk) == 0:
        return out
    ub, inv = np.unique(blk, return_inverse=True)
    nb = len(ub)
    M = np.stack([np.bincount(inv, weights=np.asarray(num, dtype=float), minlength=nb), np.bincount(inv, weights=np.asarray(den, dtype=float), minlength=nb)], axis=1)
    out["blocks"] = int(np.count_nonzero(M[:, 1] > 0))
    if out["den"] > 0:
        out["point"] = out["num"] / out["den"]
    S = boot_weights(nb) @ M
    with np.errstate(divide="ignore", invalid="ignore"):
        x = np.where(S[:, 1] > 0, S[:, 0] / S[:, 1], np.nan)
    lo, hi = boot_ci(x)
    out["lo"], out["hi"] = (None if np.isnan(lo) else float(lo)), (None if np.isnan(hi) else float(hi))
    return out


def cell_matrix(blk, kidx, bidx, val, dec, nb: int) -> np.ndarray:
    """(nb, NK, NBK, 2): per block and (knee row, age bucket) the number of decided openings with the outcome (index 0) and the number of decided openings (index 1)."""
    m = np.asarray(dec, dtype=bool)
    flat = (np.asarray(blk)[m] * NK + np.asarray(kidx)[m]) * NBK + np.asarray(bidx)[m]
    size = nb * NK * NBK
    num = np.bincount(flat, weights=np.asarray(val)[m].astype(float), minlength=size)
    den = np.bincount(flat, minlength=size).astype(float)
    return np.stack([num, den], axis=-1).reshape(nb, NK, NBK, 2)


def cell_table(corp: Corpus, out: dict, outkey, agekey: str = "ahi") -> dict:
    """The (knee x age bucket) table of one outcome with the knee-only row, lift and difference, difference interval over episode blocks.  rows[k][j] for knee row k and bucket j; knee[k] = the knee-only row."""
    ev = corp.ev
    sel = np.ones(len(ev["n"]), dtype=bool)
    v, d = out["ev"][outkey]
    ub, inv = np.unique(corp.event_cols("blk")[sel], return_inverse=True)
    nb = len(ub)
    res = {"nb": nb, "rows": [[None] * NBK for _ in range(NK)], "knee": [None] * NK}
    if nb == 0:
        return res
    M = cell_matrix(inv, knee_row(ev["n"][sel]), bucket_of(ev[agekey][sel]), v[sel], d[sel], nb)
    tot = M.sum(axis=0)
    ktot = tot.sum(axis=1)
    S = np.einsum("rb,bkjc->rkjc", boot_weights(nb), M)
    kS = S.sum(axis=2)
    with np.errstate(divide="ignore", invalid="ignore"):
        pb = np.where(S[..., 1] > 0, S[..., 0] / S[..., 1], np.nan)
        pkb = np.where(kS[..., 1] > 0, kS[..., 0] / kS[..., 1], np.nan)
    diff = pb - pkb[:, :, None]
    lo, hi = boot_ci(diff)
    for k in range(NK):
        kn, kd = int(ktot[k, 0]), int(ktot[k, 1])
        res["knee"][k] = {"num": kn, "den": kd, "p": (kn / float(kd)) if kd else None, "blocks": int(np.count_nonzero(M[:, k, :, 1].sum(axis=1) > 0))}
        for j in range(NBK):
            cn, cd = int(tot[k, j, 0]), int(tot[k, j, 1])
            p = (cn / float(cd)) if cd else None
            pk = res["knee"][k]["p"]
            nblk = int(np.count_nonzero(M[:, k, j, 1] > 0))
            res["rows"][k][j] = {"num": cn, "den": cd, "p": p, "pk": pk, "lift": (p / pk) if (p is not None and pk) else None, "diff": (p - pk) if (p is not None and pk is not None) else None,
                                 "lo": None if np.isnan(lo[k, j]) else float(lo[k, j]), "hi": None if np.isnan(hi[k, j]) else float(hi[k, j]), "blocks": nblk, "thin": nblk < THIN_BLOCKS}
    return res


def count_table(corp: Corpus, agekey: str = "ahi") -> np.ndarray:
    """(NK, NBK) numbers of ALL openings (decided or not) by knee row and age bucket."""
    ev = corp.ev
    flat = knee_row(ev["n"]) * NBK + bucket_of(ev[agekey])
    return np.bincount(flat, minlength=NK * NBK).reshape(NK, NBK)


# ----------------------------------------------------------------------------------------------------------------
# sign consistency, the lift of the oldest bucket, the split by pair and era
# ----------------------------------------------------------------------------------------------------------------
def sign_cells(corp: Corpus, out: dict, edge: float = OLD_EDGE, knees=SIGN_KNEES, min_n: int = MIN_SIGN_N, agekey: str = "ahi") -> dict:
    """For each knee of `knees` and each (pair, era) group: the sign of P(hang90 | age >= edge) - P(hang90 | knee), cells with at least min_n decided openings in the top group AND in the rest.  {'rows','cells',
    'pos','neg','zero','major','sign'}; a tie (difference exactly 0) is a cell without a sign and stays in the denominator."""
    ev = corp.ev
    v, d = out["ev"][HEADLINE_HANG]
    sym, era = corp.event_cols("sym"), corp.event_cols("era")
    rows = []
    for si, sname in enumerate(corp.syms):
        for ei, ename in enumerate(corp.eras):
            gm = (sym == si) & (era == ei)
            for kn in knees:
                m = gm & (ev["n"] == kn) & d
                top = m & (ev[agekey] >= edge)
                rest = m & ~top
                tn, td, rn, rd = int(v[top].sum()), int(top.sum()), int(v[rest].sum()), int(rest.sum())
                an, ad = tn + rn, td + rd
                enough = td >= min_n and rd >= min_n
                rows.append({"sym": sname, "era": ename, "knee": kn, "top_num": tn, "top_den": td, "all_num": an, "all_den": ad, "enough": enough, "sign": _sgn(tn * ad - an * td) if enough else None})
    sg = [r["sign"] for r in rows if r["enough"]]
    pos, neg = sum(1 for s in sg if s > 0), sum(1 for s in sg if s < 0)
    return {"rows": rows, "cells": len(sg), "pos": pos, "neg": neg, "zero": len(sg) - pos - neg, "major": max(pos, neg), "sign": "+" if pos > neg else "-" if neg > pos else "="}


def lift_knees(corp: Corpus, out: dict, edge: float = OLD_EDGE, knees=LIFT_KNEES, agekey: str = "ahi") -> list:
    """Per knee of `knees`: integer counts of hang90 among the decided openings in the oldest bucket (age >= edge) and among all of them."""
    ev = corp.ev
    v, d = out["ev"][HEADLINE_HANG]
    res = []
    for kn in knees:
        m = (ev["n"] == kn) & d
        top = m & (ev[agekey] >= edge)
        res.append({"knee": kn, "top_num": int(v[top].sum()), "top_den": int(top.sum()), "all_num": int(v[m].sum()), "all_den": int(m.sum())})
    return res


def split_stat(corp: Corpus, out: dict, mask, knees=SIGN_KNEES, edge: float = OLD_EDGE, agekey: str = "ahi") -> dict:
    """The age effect beyond the knee number for one group of openings (mask), knees `knees` pooled: observed hang90 cases among the decided openings aged >= edge against the cases the KNEE rate of the same group
    predicts for those openings (indirect standardisation: sum over knees of top openings x P(hang90 | knee)); difference per top opening with a block-bootstrap interval."""
    ev = corp.ev
    v, d = out["ev"][HEADLINE_HANG]
    sel = np.asarray(mask, dtype=bool) & np.isin(ev["n"], knees) & d
    res = {"n_top": 0, "obs": 0, "exp": None, "rate": None, "rate_exp": None, "diff": None, "lo": None, "hi": None, "blocks": 0}
    if not sel.any():
        return res
    ub, inv = np.unique(corp.event_cols("blk")[sel], return_inverse=True)
    nb = len(ub)
    kidx = np.searchsorted(np.asarray(knees), ev["n"][sel])
    top = (ev[agekey][sel] >= edge).astype(int)
    flat = (inv * len(knees) + kidx) * 2 + top
    size = nb * len(knees) * 2
    M = np.stack([np.bincount(flat, weights=v[sel].astype(float), minlength=size), np.bincount(flat, minlength=size).astype(float)], axis=-1).reshape(nb, len(knees), 2, 2)
    # M[b, k, 1, :] = the TOP group (age >= edge), M[b, k, 0, :] = the rest
    def stat(S):
        tn, td = S[..., 1, 0], S[..., 1, 1]
        an, ad = S[..., 0, 0] + tn, S[..., 0, 1] + td
        with np.errstate(divide="ignore", invalid="ignore"):
            pall = np.where(ad > 0, an / ad, 0.0)
        exp = np.sum(td * pall, axis=-1)
        obs = np.sum(tn, axis=-1)
        n_top = np.sum(td, axis=-1)
        with np.errstate(divide="ignore", invalid="ignore"):
            return obs, exp, n_top, np.where(n_top > 0, (obs - exp) / n_top, np.nan)
    obs, exp, n_top, diff = stat(M.sum(axis=0))
    res.update({"n_top": int(n_top), "obs": int(obs), "exp": float(exp), "blocks": int(np.count_nonzero(M[..., 1, 1].sum(axis=1) > 0))})
    if n_top > 0:
        res["rate"], res["rate_exp"], res["diff"] = float(obs) / float(n_top), float(exp) / float(n_top), float(diff)
        lo, hi = boot_ci(stat(np.einsum("rb,bkjc->rkjc", boot_weights(nb), M))[3])
        res["lo"], res["hi"] = (None if np.isnan(lo) else float(lo)), (None if np.isnan(hi) else float(hi))
    return res


# ----------------------------------------------------------------------------------------------------------------
# the rule 'knee n0 or more AND age_hi >= A_n'
# ----------------------------------------------------------------------------------------------------------------
def train_thresholds(n, ahi, normal, q: float = RULE_Q, min_train: int = MIN_TRAIN) -> dict:
    """{knee row number: A_n or None}: the q-quantile (linear interpolation) of age_hi at the opening of knee n among the NORMAL arrivals (`normal` = the cycle closed within 7 days after, decided) of the training
    openings; None when fewer than min_train normal arrivals.  Knees above KNEE_HI are folded into KNEE_HI."""
    n, ahi, normal = np.asarray(n), np.asarray(ahi, dtype=float), np.asarray(normal, dtype=bool)
    kc = np.minimum(n, KNEE_HI)
    thr = {}
    for kk in range(KNEE_LO, KNEE_HI + 1):
        a = ahi[normal & (kc == kk)]
        thr[kk] = float(np.percentile(a, 100.0 * q)) if a.size >= min_train else None
    return thr


def apply_rule(n, ahi, thr: dict, n0: int) -> np.ndarray:
    """Flag of each opening: knee >= n0 AND age_hi >= A_n (a knee with no A_n is never flagged)."""
    n, ahi = np.asarray(n), np.asarray(ahi, dtype=float)
    lim = np.array([np.inf if thr.get(kk) is None else thr[kk] for kk in range(KNEE_LO, KNEE_HI + 1)])
    return (n >= n0) & (ahi >= lim[knee_row(n)])


def cross_flags(corp: Corpus, out: dict, q: float = RULE_Q, n0: int = RULE_N0, train: str = "pooled", min_train: int = MIN_TRAIN) -> tuple:
    """(flag, thr_by_test_era): the flag of every opening under the rule trained on the OTHER era only.  train='pooled': one A_n per knee over all pairs of the training era; 'pair': A_n per pair, trained on
    the same pair's other era.  Needs exactly the eras early and mid."""
    ev = corp.ev
    flag = np.zeros(len(ev["n"]), dtype=bool)
    thr_by = {}
    c7v, c7d = out["ev"]["c7"]
    normal = c7v & c7d
    sym, era = corp.event_cols("sym"), corp.event_cols("era")
    for ei, ename in enumerate(corp.eras):
        oth = (era != ei)
        if train == "pooled":
            thr = train_thresholds(ev["n"][oth], ev["ahi"][oth], normal[oth], q, min_train)
            tm = era == ei
            flag[tm] = apply_rule(ev["n"][tm], ev["ahi"][tm], thr, n0)
            thr_by[ename] = thr
        else:
            for si, sname in enumerate(corp.syms):
                tr = oth & (sym == si)
                thr = train_thresholds(ev["n"][tr], ev["ahi"][tr], normal[tr], q, min_train)
                tm = (era == ei) & (sym == si)
                flag[tm] = apply_rule(ev["n"][tm], ev["ahi"][tm], thr, n0)
                thr_by[(ename, sname)] = thr
    return flag, thr_by


def plain_flags(corp: Corpus, n0: int = RULE_N0, edge: float = OLD_EDGE) -> np.ndarray:
    """The plain variant, for information: knee n0 or more AND age_hi >= edge days."""
    return (corp.ev["n"] >= n0) & (corp.ev["ahi"] >= edge)


def rule_metrics(corp: Corpus, out: dict, flag: np.ndarray, ev_mask, cyc_mask, n0: int) -> dict:
    """The numbers of a flagged set over the openings `ev_mask` and the cycles `cyc_mask` (integers; a cycle is flagged when it has at least one flagged opening): openings at knee >= n0 and flagged ones, flagged
    cycles, precision (hang90 among the flagged cycles with a decided hang90), recall of hang90 / hang180 / hang365 among ALL such cycles of the group and among those with an opening at knee >= n0, per-opening
    precision, the median age_hi at the first flagged opening."""
    ev, cy = corp.ev, corp.cy
    ev_mask, cyc_mask = np.asarray(ev_mask, dtype=bool), np.asarray(cyc_mask, dtype=bool)
    fl = flag & ev_mask
    ncyc = len(cy["doc"])
    fcyc = np.zeros(ncyc, dtype=bool)
    fcyc[ev["cyc"][fl]] = True
    fcyc &= cyc_mask
    reach = np.zeros(ncyc, dtype=bool)
    reach[ev["cyc"][ev_mask & (ev["n"] >= n0)]] = True
    reach &= cyc_mask
    first_age = np.full(ncyc, np.inf)
    np.minimum.at(first_age, ev["cyc"][fl], ev["ahi"][fl])
    h90v, h90d = out["cyc"][HEADLINE_HANG]
    ev90v, ev90d = out["ev"][HEADLINE_HANG]
    m = {"open_total": int(np.count_nonzero(ev_mask & (ev["n"] >= n0))), "open_flag": int(np.count_nonzero(fl)), "cyc_flag": int(np.count_nonzero(fcyc)), "cyc_all": int(np.count_nonzero(cyc_mask)),
         "prec_num": int(np.count_nonzero(fcyc & h90d & h90v)), "prec_den": int(np.count_nonzero(fcyc & h90d)),
         "open_prec_num": int(np.count_nonzero(fl & ev90d & ev90v)), "open_prec_den": int(np.count_nonzero(fl & ev90d)),
         "med_age": float(np.median(first_age[fcyc])) if fcyc.any() else None}
    for N in (90, 180, 365):
        hv, hd = out["cyc"][N]
        hang = cyc_mask & hd & hv
        m["rec%d_num" % N], m["rec%d_den" % N] = int(np.count_nonzero(hang & fcyc)), int(np.count_nonzero(hang))
        m["rec%d_reach_den" % N] = int(np.count_nonzero(hang & reach))
    m["_fcyc"], m["_reach"] = fcyc, reach
    return m


def rule_cis(corp: Corpus, out: dict, m: dict, cyc_mask) -> dict:
    """Block-bootstrap intervals of the precision and the hang90 recall of a rule_metrics() result."""
    cy = corp.cy
    cm = np.asarray(cyc_mask, dtype=bool)
    h90v, h90d = out["cyc"][HEADLINE_HANG]
    fc = m["_fcyc"]
    pr = ratio_ci(cy["blk"][cm], (fc & h90d & h90v)[cm].astype(float), (fc & h90d)[cm].astype(float))
    rc = ratio_ci(cy["blk"][cm], (fc & h90d & h90v)[cm].astype(float), (h90d & h90v)[cm].astype(float))
    return {"prec": pr, "rec90": rc}


# ----------------------------------------------------------------------------------------------------------------
# the five predictions of predict_1018signal, scored by their own text
# ----------------------------------------------------------------------------------------------------------------
def score_predictions(s: dict) -> list:
    """'HIT  (n) text: value' | 'MISS (n) ...' | 'NONE (n) ... no data' for the five items of docs/tasks.yaml T-611 predict_1018signal.  `s` holds integers (no float compare at a limit):
    sg_cells / sg_major / sg_sign (item 1); l2 = [{knee, top_num, top_den, all_num, all_den}] (item 2); open_total / open_flag / rec_num / rec_den (item 3); prec_num / prec_den (item 4); b5_scored / b5_zero (item 5)."""
    out = []

    def item(k, text, ok, val):
        out.append("%s (%d) %s: %s" % ("NONE" if ok is None else "HIT " if ok else "MISS", k, text, val))
    n = s.get("sg_cells") or 0
    item(1, "the same sign of the age effect in at most 70 percent of the (knee 5-10 x pair x era) cells with enough cycles", None if not n else 100 * s["sg_major"] <= S1_MAX_PCT * n,
         "majority sign %s in %s of the cells" % (s.get("sg_sign", "?"), pct(s.get("sg_major", 0), n)) if n else "n/a")
    scored, lifts, excl, ok2 = 0, [], [], True
    for r in s.get("l2") or []:
        if r["top_den"] < MIN_LIFT_N or r["all_num"] == 0:
            excl.append(r["knee"])
            continue
        scored += 1
        ok2 = ok2 and r["top_num"] * r["all_den"] <= S2_MAX_X * r["top_den"] * r["all_num"]
        lifts.append("knee %d x%.2f" % (r["knee"], (r["top_num"] / float(r["top_den"])) / (r["all_num"] / float(r["all_den"]))))
    item(2, "for knees 6-10 the hang90 share of the arrivals older than 3 days is at most 2 times the share of all arrivals at that knee (every scored knee)", None if not scored else ok2,
         ("; ".join(lifts) + ("; not scored (thin or no hang): knees " + ",".join(str(x) for x in excl) if excl else "")) if scored else "n/a")
    tot = s.get("open_total") or 0
    rd = s.get("rec_den") or 0
    if not tot or not rd:
        item(3, "the flagged subset (knee 5 or more AND age by the quantile rule) is at most 15 percent of the openings at those knees AND holds at most 60 percent of the eventual hang90 cycles", None, "n/a")
    else:
        small, low = 100 * s["open_flag"] <= S3_MAX_SHARE_PCT * tot, 100 * s["rec_num"] <= S3_MAX_RECALL_PCT * rd
        item(3, "the flagged subset (knee 5 or more AND age by the quantile rule) is at most 15 percent of the openings at those knees AND holds at most 60 percent of the eventual hang90 cycles", small and low,
             "flagged share %s (%s), recall %s (%s)" % (pct(s["open_flag"], tot), "ok" if small else "above 15", pct(s["rec_num"], rd), "ok" if low else "above 60"))
    n = s.get("prec_den") or 0
    item(4, "the precision of 'will become a hang of 90 days or more' in the flagged subset (cycles) is at most 35 percent", None if not n else 100 * s["prec_num"] <= S4_MAX_PREC_PCT * n, "precision " + pct(s.get("prec_num", 0), n))
    n = s.get("b5_scored") or 0
    item(5, "the block-bootstrap interval of the difference 'knee number plus age bucket' minus 'knee number only' contains zero in at least half of the scored cells", None if not n else 2 * s["b5_zero"] >= n,
         "zero inside in %s of the scored cells" % pct(s.get("b5_zero", 0), n) if n else "n/a")
    return out


def decision_rule(s: dict) -> tuple:
    """(verdict, text): the decision rule of predict_1018signal - build step 2 ONLY IF (1) shows a consistent sign (more than 70 percent of the cells agree) AND recall is 60 percent or more at a flagged share of
    15 percent or less.  verdict True / False / None (no data)."""
    cells, tot, rd = s.get("sg_cells") or 0, s.get("open_total") or 0, s.get("rec_den") or 0
    if not cells or not tot or not rd:
        return None, "DECISION RULE of T-611: UNDECIDED - not enough data (sign cells %d, openings at the rule's knees %d, hang90 cycles %d)" % (cells, tot, rd)
    sign_ok = 100 * s["sg_major"] > S1_MAX_PCT * cells
    rec_ok = 100 * s["rec_num"] >= S3_MAX_RECALL_PCT * rd
    share_ok = 100 * s["open_flag"] <= S3_MAX_SHARE_PCT * tot
    build = sign_ok and rec_ok and share_ok
    return build, "DECISION RULE of T-611: %s (consistent sign %s: %s of the cells agree, sign %s; recall >= 60 percent %s: %s; flagged share <= 15 percent %s: %s)" % (
        "BUILD STEP 2" if build else "DO NOT BUILD STEP 2 (the negative result goes to FINDINGS; the knee-number profiles of T-601 stay the only acceleration test)", "yes" if sign_ok else "NO",
        pct(s["sg_major"], cells), s.get("sg_sign", "?"), "yes" if rec_ok else "NO", pct(s["rec_num"], rd), "yes" if share_ok else "NO", pct(s["open_flag"], tot))


def collect_score_inputs(corp: Corpus, conv: str = "spec", agekey: str = "ahi") -> dict:
    """The integers the scorer reads, over one corpus: sign cells (headline top = age >= 3 days), the lifts of knees 6-10, the cross-era rule (items 3 and 4) and the interval table of hang90 (item 5)."""
    out = outcomes(corp, conv)
    s = {}
    sg = sign_cells(corp, out, OLD_EDGE, SIGN_KNEES, MIN_SIGN_N, agekey)
    s.update({"sg_cells": sg["cells"], "sg_major": sg["major"], "sg_sign": sg["sign"]})
    s["l2"] = lift_knees(corp, out, OLD_EDGE, LIFT_KNEES, agekey)
    if len(corp.eras) == 2 and set(corp.eras) == set(ERA_ORDER):
        flag, _thr = cross_flags(corp, out, RULE_Q, RULE_N0, "pooled")
        m = rule_metrics(corp, out, flag, np.ones(len(flag), dtype=bool), np.ones(len(corp.cy["doc"]), dtype=bool), RULE_N0)
        s.update({"open_total": m["open_total"], "open_flag": m["open_flag"], "rec_num": m["rec90_num"], "rec_den": m["rec90_den"], "prec_num": m["prec_num"], "prec_den": m["prec_den"]})
    tab = cell_table(corp, out, HEADLINE_HANG, agekey)
    b5 = scored_cells(tab)
    s.update({"b5_scored": b5["scored"], "b5_zero": b5["zero"], "b5_degenerate": b5["degenerate"]})
    return s


def scored_cells(tab: dict) -> dict:
    """The cells of a cell_table() that item (5) scores: at least MIN_CELL_N decided openings, not thin (5 blocks), a defined interval, and a knee row that is not degenerate (all or none of its openings are hangs).
    {'scored','zero' (the interval contains 0),'degenerate','total'}."""
    scored = zero = degenerate = total = 0
    for k in range(NK):
        kn = tab["knee"][k]
        for j in range(NBK):
            r = tab["rows"][k][j]
            if r is None or r["den"] == 0:
                continue
            total += 1
            if kn["num"] == 0 or kn["num"] == kn["den"]:
                degenerate += 1
                continue
            if r["den"] < MIN_CELL_N or r["thin"] or r["lo"] is None or r["hi"] is None:
                continue
            scored += 1
            zero += 1 if r["lo"] <= 0.0 <= r["hi"] else 0
    return {"scored": scored, "zero": zero, "degenerate": degenerate, "total": total}


# ----------------------------------------------------------------------------------------------------------------
# the report
# ----------------------------------------------------------------------------------------------------------------
def _cell(r, d: int = 1) -> str:
    return "%5d %6s" % (r["den"], pct(r["num"], r["den"], d))


def _ci(lo, hi, d: int = 3) -> str:
    return "[n/a]" if lo is None or hi is None else "[%+.*f, %+.*f]" % (d, lo, d, hi)


def _rci(rc: dict) -> str:
    return "n/a" if rc["point"] is None else ("%.1f%% [%s] (%d blocks)" % (100 * rc["point"], "n/a" if rc["lo"] is None else "%.1f, %.1f" % (100 * rc["lo"], 100 * rc["hi"]), rc["blocks"]))


def lines_definitions() -> list:
    return ["0. DEFINITIONS USED (the full text is in the docstring of scripts/t611_signal.py)",
            "  opening: the first live hour-end sample of a cycle whose knee count k is above the highest k seen before it in the same cycle (running maximum); the first knee is the cycle's open and no event; a jump of several knees is one event per knee "
            "with the same bracket; samples whose lot ratio does not snap to the ladder within 3 percent are skipped like holes in the data (the bracket reaches back to the last live sample)",
            "  age: age_hi = (hour end of the sample - open) in days is the PRIMARY age; age_lo = (previous live hour end - open), 0 for the first live sample, is the sensitivity; the lower edge of a bucket belongs to the bucket",
            "  outcomes: CLOSES_7D = the cycle closes within 7 days after the upper end of the bracket (exactly 7.0 days is in time); HANG(N) = life >= N days (N = 30 90 180 365); an OPEN cycle at the tape end is a hang when it is already N days old and "
            "UNDECIDED otherwise (left out of that denominator); 'cf' = the sensitivity in which a cycle is decided only when the tape ran the full follow-up past it",
            "  blocks: pair x window x half-year of the cycle's open; every interval resamples whole blocks (2000 draws, fixed seed); a cell with fewer than 5 blocks is THIN",
            "  rule: knee n0 or more AND age_hi >= A_n; A_n = the 75th percentile (the 50th as a sensitivity) of age_hi at knee n among the openings whose cycle closed within 7 days after, trained on ONE era and applied to the OTHER (both directions), "
            "never searched; a knee with fewer than 20 such arrivals has no A_n and is not flagged"]


def lines_corpus(corp: Corpus, notes: list, label: str) -> list:
    L = ["1. CORPUS (%s): documents, episode blocks, reconstruction, censoring" % label]
    keys = sorted(set((r["sym"], r["cls"], r["era"]) for r in corp.results), key=lambda x: (x[0], x[1], ERA_ORDER.get(x[2], 9)))
    L.append("  %-7s %-8s %-6s | docs ok/refused | cycles | cycles with life >= 30/90/180/365 d (an open cycle by its age at the tape end) | openings | live samples | unsnapped (skipped) | blocks" % ("pair", "class", "era"))
    for sym, cls, era in keys:
        sub = [r for r in corp.results if (r["sym"], r["cls"], r["era"]) == (sym, cls, era)]
        sk = [r for r in sub if r["valid"]["ok"]]
        ncyc = sum(len(r["cycles"]) for r in sk)
        hang = [sum(1 for r in sk for c in r["cycles"] if c["L"] >= N) for N in HANGS]
        samples, uns = sum(r["samples"] for r in sk), sum(r["unsnapped"] for r in sk)
        blocks = set((r["sym"], r["era"], tuple(c["hy"])) for r in sk for c in r["cycles"])
        L.append("  %-7s %-8s %-6s | %4d / %-4d     | %7d | %s | %8d | %11d | %9d (%s) | %d" % (sym, cls, era, len(sk), len(sub) - len(sk), ncyc, "/".join(str(x) for x in hang), sum(len(r["events"]) for r in sk), samples, uns,
                                                                                               pct(uns, samples, 2), len(blocks)))
    if corp.refused:
        L.append("  REFUSED documents (t610's reconstruction gate; NOT in any count): " + "; ".join("%s: %s" % (r["name"], " / ".join(r["valid"]["reasons"])) for r in corp.refused[:12]) + (" ..." if len(corp.refused) > 12 else ""))
    for n in (notes or [])[:6]:
        L.append("  note: " + n)
    if len(notes or []) > 6:
        L.append("  note: ... %d more notes" % (len(notes) - 6))
    cy, ev = corp.cy, corp.ev
    nopen = int(np.count_nonzero(~cy["closed"]))
    L.append("  cycles %d (open at the tape end: %d), openings %d (first knee excluded), in %d episode blocks; cycles with no live snapped sample: %d; knees of the final level count never seen (opened in the closing hour or in a skipped tail): %d; dips of k (ignored): %d" % (
        len(cy["doc"]), nopen, len(ev["n"]), len(corp.block_keys), sum(r["lost_cycles"] for r in corp.docs), sum(r["unseen"] for r in corp.docs), sum(r["dips"] for r in corp.docs)))
    for conv, name in (("spec", "builder's convention"), ("cf", "complete follow-up (sensitivity)")):
        out = outcomes(corp, conv)
        parts = ["hang%d decided %d of %d, undecided (open and too young%s) %d" % (N, int(out["ev"][N][1].sum()), len(ev["n"]), "" if conv == "spec" else " or closed with too little tape", int((~out["ev"][N][1]).sum())) for N in HANGS]
        L.append("  censoring, %s, in OPENINGS: closes-within-7d decided %d of %d (undecided %d); %s" % (name, int(out["ev"]["c7"][1].sum()), len(ev["n"]), int((~out["ev"]["c7"][1]).sum()), "; ".join(parts)))
    return L


def lines_brackets(corp: Corpus) -> list:
    ev = corp.ev
    L = ["2. HOUR RESOLUTION AND THE WIDTH OF THE AGE BRACKET (a knee opened between two live hour ends; age_hi is the primary age, age_lo the sensitivity)"]
    if not len(ev["n"]):
        return L + ["  no openings"]
    w = ev["ahi"] - ev["alo"]
    first = ev["first"] == 1
    reg = ~first
    L.append("  openings seen at the cycle's FIRST live sample (age_lo = 0 by rule): %s; the others: bracket width median %.2f h, 90th percentile %.2f h, maximum %.2f h; wider than 1.5 h (a skipped hour inside): %s of them" % (
        pct(int(first.sum()), len(first)), 24 * float(np.median(w[reg])) if reg.any() else float("nan"), 24 * float(np.percentile(w[reg], 90)) if reg.any() else float("nan"), 24 * float(w[reg].max()) if reg.any() else float("nan"),
        pct(int(np.count_nonzero(reg & (w > 1.5 / 24.0))), int(reg.sum()))))
    L.append("  the age bucket changes between age_lo and age_hi for %s of all openings (the smallest bucket, under 6 hours, is the one an hour of width can move)" % pct(int(np.count_nonzero(bucket_of(ev["alo"]) != bucket_of(ev["ahi"]))), len(w)))
    return L


def lines_knee_only(corp: Corpus) -> list:
    L = ["3. THE KNEE-NUMBER-ONLY TABLE (the control): per knee n, openings, P(hang) at 30 / 90 / 180 / 365 days and P(closes within 7 d) among DECIDED openings (builder's convention); the same under COMPLETE FOLLOW-UP beside it"]
    ev = corp.ev
    kr = knee_row(ev["n"])
    outs = {"spec": outcomes(corp, "spec"), "cf": outcomes(corp, "cf")}
    L.append("  %-4s %8s | %-18s %-18s %-18s %-18s | %-18s" % ("knee", "openings", "hang90 spec (cf)", "hang180 spec (cf)", "hang365 spec (cf)", "hang30 spec (cf)", "closes<=7d spec (cf)"))
    for k in range(NK):
        m = kr == k
        if not m.any():
            continue
        cells = []
        for key in (90, 180, 365, 30, "c7"):
            sp, cf = outs["spec"]["ev"][key], outs["cf"]["ev"][key]
            a = m & sp[1]
            b = m & cf[1]
            cells.append("%6s (%6s) n%d" % (pct(int(sp[0][a].sum()), int(a.sum())), pct(int(cf[0][b].sum()), int(b.sum())), int(a.sum())))
        L.append("  %-4s %8d | %s" % ("%d%s" % (k + KNEE_LO, "+" if k + KNEE_LO == KNEE_HI else ""), int(m.sum()), " | ".join(cells)))
    return L


def lines_cells(corp: Corpus, agekey: str, title: str) -> list:
    """Table 4: (knee x age bucket) counts and the four probabilities, with the knee-only column."""
    out = outcomes(corp, "spec")
    L = [title]
    for key, name in ((HEADLINE_HANG, "P(hang90)"), (180, "P(hang180)"), (365, "P(hang365)"), ("c7", "P(closes within 7 d)")):
        tab = cell_table(corp, out, key, agekey)
        L.append("  %s: decided openings and probability per cell (age on %s)" % (name, "age_hi" if agekey == "ahi" else "age_lo"))
        L.append("  %-4s | %-12s | %s" % ("knee", "knee only", " | ".join("%-12s" % b for b in BUCKET_NAMES)))
        for k in range(NK):
            if not tab["knee"][k]["den"]:
                continue
            L.append("  %-4s | %s | %s" % ("%d%s" % (k + KNEE_LO, "+" if k + KNEE_LO == KNEE_HI else ""), _cell(tab["knee"][k]), " | ".join(_cell(tab["rows"][k][j]) for j in range(NBK))))
    return L


def lines_lift(corp: Corpus, agekey: str, title: str) -> list:
    """Table 5: the lift and the difference over the knee-only row with its block-bootstrap interval, one line per cell."""
    out = outcomes(corp, "spec")
    L = [title, "  one line per (knee, age bucket) cell with decided openings: P(cell), P(knee), lift = P(cell) / P(knee), difference = P(cell) - P(knee) with the 95%% block-bootstrap interval (%d resamples, seed %d); '*' = the interval excludes 0; thin = fewer than %d blocks" % (BOOT_R, BOOT_SEED, THIN_BLOCKS)]
    tab = cell_table(corp, out, HEADLINE_HANG, agekey)
    L.append("  %-4s %-6s | %5s %7s | %7s | %6s | %-24s | %6s | %s" % ("knee", "bucket", "n", "P", "P(knee)", "lift", "difference [95% CI]", "blocks", "flag"))
    for k in range(NK):
        for j in range(NBK):
            r = tab["rows"][k][j]
            if r is None or r["den"] == 0:
                continue
            star = "" if r["lo"] is None else "*" if (r["lo"] > 0 or r["hi"] < 0) else ""
            L.append("  %-4d %-6s | %5d %7s | %7s | %6s | %+.3f %-17s | %6d | %s" % (k + KNEE_LO, BUCKET_NAMES[j], r["den"], pct(r["num"], r["den"]), "n/a" if r["pk"] is None else "%.1f%%" % (100 * r["pk"]), "n/a" if r["lift"] is None else "x%.2f" % r["lift"],
                                                                                  r["diff"] if r["diff"] is not None else float("nan"), _ci(r["lo"], r["hi"]), r["blocks"], ("THIN" if r["thin"] else "") + star))
    sc = scored_cells(tab)
    L.append("  cells with decided openings %d; scored by item (5) (>= %d decided openings, >= %d blocks, a defined interval, knee row not all/none hang) %d, of them with 0 inside the interval %d; degenerate knee rows %d" % (
        sc["total"], MIN_CELL_N, THIN_BLOCKS, sc["scored"], sc["zero"], sc["degenerate"]))
    for key, name in ((180, "hang180"), (365, "hang365"), ("c7", "closes within 7 d")):
        t2 = cell_table(corp, out, key, agekey)
        ex = ["knee %d %s %+.3f %s" % (k + KNEE_LO, BUCKET_NAMES[j], r["diff"], _ci(r["lo"], r["hi"])) for k in range(NK) for j in range(NBK) for r in [t2["rows"][k][j]]
              if r is not None and r["den"] >= MIN_CELL_N and not r["thin"] and r["lo"] is not None and (r["lo"] > 0 or r["hi"] < 0)]
        s2 = scored_cells(t2)
        L.append("  %s (information): scored cells %d, interval excludes 0 in %d%s" % (name, s2["scored"], len(ex), (": " + "; ".join(ex[:12]) + (" ..." if len(ex) > 12 else "")) if ex else ""))
    return L


def lines_base_rates(corp: Corpus, agekey: str, title: str) -> list:
    cnt = count_table(corp, agekey)
    L = [title, "  %-4s %8s | %s" % ("knee", "openings", " | ".join("%-7s" % b for b in BUCKET_NAMES))]
    for k in range(NK):
        tot = int(cnt[k].sum())
        if tot:
            L.append("  %-4s %8d | %s" % ("%d%s" % (k + KNEE_LO, "+" if k + KNEE_LO == KNEE_HI else ""), tot, " | ".join("%-7s" % pct(int(cnt[k, j]), tot) for j in range(NBK))))
    tot = int(cnt.sum())
    L.append("  %-4s %8d | %s" % ("all", tot, " | ".join("%-7s" % pct(int(cnt[:, j].sum()), tot) for j in range(NBK))))
    return L


def lines_sign(corp: Corpus, agekey: str = "ahi") -> list:
    out = outcomes(corp, "spec")
    L = ["7. SIGN CONSISTENCY: for knees 5-10 and each (pair, era) group the sign of P(hang90 | top age) - P(hang90 | knee); a cell counts when its top group AND its rest hold at least %d decided openings; "
         "a tie is a cell without a sign (kept in the denominator)" % MIN_SIGN_N]
    for edge in SIGN_EDGES:
        sg = sign_cells(corp, out, edge, SIGN_KNEES, MIN_SIGN_N, agekey)
        tag = "HEADLINE (the oldest bucket of predict_1018signal item (2): over 3 days)" if edge == OLD_EDGE else "sensitivity (top = age >= %g days%s)" % (edge, "; the literal top bucket" if edge == 14.0 else "")
        L.append("  top = age >= %g d, %s: cells with enough openings %d of %d, positive %d, negative %d, ties %d -> majority sign %s in %s of the cells" % (
            edge, tag, sg["cells"], len(sg["rows"]), sg["pos"], sg["neg"], sg["zero"], sg["sign"], pct(sg["major"], sg["cells"])))
        if edge == OLD_EDGE:
            L.append("  %-7s %-5s %-5s | top n (hang90) | knee n (hang90) | sign" % ("pair", "era", "knee"))
            for r in sg["rows"]:
                if r["all_den"]:
                    L.append("  %-7s %-5s %-5d | %4d (%6s)  | %4d (%6s)   | %s" % (r["sym"], r["era"], r["knee"], r["top_den"], pct(r["top_num"], r["top_den"]), r["all_den"], pct(r["all_num"], r["all_den"]), "+" if r["sign"] and r["sign"] > 0 else "-" if r["sign"] and r["sign"] < 0 else "=" if r["enough"] else "(not enough)"))
    return L


def lines_split(corp: Corpus, agekey: str = "ahi") -> list:
    out = outcomes(corp, "spec")
    ev = corp.ev
    sym, era = corp.event_cols("sym"), corp.event_cols("era")
    L = ["8. PER-PAIR AND PER-ERA SPLIT of the age effect beyond the knee number (knees 5-10 pooled, top = age >= 3 d, hang90, decided openings): observed hang90 rate of the top openings against the rate their knees predict "
         "(indirect standardisation), difference per top opening with the 95% block-bootstrap interval",
         "  %-14s | top openings | observed | expected | difference [95%% CI]    | blocks" % "group"]
    groups = [("ALL", np.ones(len(ev["n"]), dtype=bool))]
    groups += [("%s (pair)" % s, sym == si) for si, s in enumerate(corp.syms)] + [("%s (era)" % e, era == ei) for ei, e in enumerate(corp.eras)]
    groups += [("%s %s" % (s, e), (sym == si) & (era == ei)) for si, s in enumerate(corp.syms) for ei, e in enumerate(corp.eras)]
    for name, m in groups:
        r = split_stat(corp, out, m, SIGN_KNEES, OLD_EDGE, agekey)
        if not r["n_top"]:
            L.append("  %-14s | %12d | n/a" % (name, 0))
            continue
        L.append("  %-14s | %12d | %7.1f%% | %7.1f%% | %+.3f %-18s | %d" % (name, r["n_top"], 100 * r["rate"], 100 * r["rate_exp"], r["diff"], _ci(r["lo"], r["hi"]), r["blocks"]))
    return L


def lines_rule(corp: Corpus) -> list:
    """Section 9: the rule, both directions, per pair and pooled, with intervals; the plain 3-day variant for information."""
    out = outcomes(corp, "spec")
    L = ["9. THE RULE 'knee n0 or more AND age_hi >= A_n', A_n = the q-quantile of age_hi at the opening of knee n among the NORMAL arrivals (the cycle closed within 7 days after), trained on one era and applied to the OTHER (never searched)"]
    if not (len(corp.eras) == 2 and set(corp.eras) == set(ERA_ORDER)):
        return L + ["  needs both eras (early and mid) in the corpus: not computed"]
    ev, cy = corp.ev, corp.cy
    era_ev, era_cy = corp.event_cols("era"), cy["era"]
    sym_ev, sym_cy = corp.event_cols("sym"), cy["sym"]

    def row(label, m, ci=True):
        txt = "%-22s | %6d of %6d (%5s) | %5d | %-34s | %-34s | %-14s | %-14s | %s | %s" % (
            label, m["open_flag"], m["open_total"], pct(m["open_flag"], m["open_total"]), m["cyc_flag"], pct(m["prec_num"], m["prec_den"]) + (" (%d of %d)" % (m["prec_num"], m["prec_den"])),
            pct(m["rec90_num"], m["rec90_den"]) + (" (%d of %d)" % (m["rec90_num"], m["rec90_den"])), pct(m["rec180_num"], m["rec180_den"]), pct(m["rec365_num"], m["rec365_den"]),
            "n/a" if m["med_age"] is None else "%.2f d" % m["med_age"], pct(m["rec90_num"], m["rec90_reach_den"]))
        return txt
    head = "  %-22s | flagged openings of all at knee >= n0 | flagged cycles | precision (hang90 | flagged cycle) | recall hang90 (all hang90 cycles) | recall h180 | recall h365 | median age at 1st flag | recall of those reaching n0"
    for q, n0s, main in ((RULE_Q, (RULE_N0,) + RULE_N0_SENS, True), (RULE_Q_SENS, (RULE_N0,), False)):
        for n0 in n0s:
            headline = main and n0 == RULE_N0
            flag, thr_by = cross_flags(corp, out, q, n0, "pooled")
            L.append("  --- q = %.2f, n0 = %d%s ---" % (q, n0, "  (HEADLINE: the 75th percentile, knee 5 or more)" if headline else "  (sensitivity)"))
            L.append(head % "set")
            for ei, ename in enumerate(corp.eras):
                trn = [e for e in corp.eras if e != ename][0]
                tm_e, tm_c = era_ev == ei, era_cy == ei
                m = rule_metrics(corp, out, flag, tm_e, tm_c, n0)
                L.append("  " + row("%s -> %s (TEST)" % (trn, ename), m))
                if headline:
                    cis = rule_cis(corp, out, m, tm_c)
                    L.append("      block intervals: precision %s; recall hang90 %s" % (_rci(cis["prec"]), _rci(cis["rec90"])))
                    for si, sname in enumerate(corp.syms):
                        mm = rule_metrics(corp, out, flag, tm_e & (sym_ev == si), tm_c & (sym_cy == si), n0)
                        L.append("      " + row("  pair %s" % sname, mm))
            allm = rule_metrics(corp, out, flag, np.ones(len(flag), dtype=bool), np.ones(len(cy["doc"]), dtype=bool), n0)
            L.append("  " + row("both directions pooled", allm))
            cis = rule_cis(corp, out, allm, np.ones(len(cy["doc"]), dtype=bool))
            L.append("      block intervals (pooled): precision %s; recall hang90 %s" % (_rci(cis["prec"]), _rci(cis["rec90"])))
            if headline:
                for ename in corp.eras:
                    thr = thr_by[ename]
                    L.append("      A_n trained on the era other than %s (days; None = fewer than %d normal arrivals): %s" % (ename, MIN_TRAIN, " ".join("%d:%s" % (kk, "None" if thr[kk] is None else "%.2f" % thr[kk]) for kk in range(KNEE_LO, KNEE_HI + 1))))
                # in-sample reference: thresholds trained on the same era
                for ei, ename in enumerate(corp.eras):
                    tr = (era_ev == ei)
                    c7v, c7d = out["ev"]["c7"]
                    thr = train_thresholds(ev["n"][tr], ev["ahi"][tr], (c7v & c7d)[tr], q)
                    fl = apply_rule(ev["n"], ev["ahi"], thr, n0)
                    m = rule_metrics(corp, out, fl, tr, era_cy == ei, n0)
                    L.append("  " + row("%s -> %s IN-SAMPLE" % (ename, ename), m))
        L.append("")
    # trained per pair
    flag, _t = cross_flags(corp, out, RULE_Q, RULE_N0, "pair")
    L.append("  --- sensitivity: A_n trained per PAIR on the same pair's other era (q = %.2f, n0 = %d) ---" % (RULE_Q, RULE_N0))
    L.append(head % "set")
    for ei, ename in enumerate(corp.eras):
        trn = [e for e in corp.eras if e != ename][0]
        L.append("  " + row("%s -> %s (TEST)" % (trn, ename), rule_metrics(corp, out, flag, era_ev == ei, era_cy == ei, RULE_N0)))
    L.append("  " + row("both directions pooled", rule_metrics(corp, out, flag, np.ones(len(flag), dtype=bool), np.ones(len(cy["doc"]), dtype=bool), RULE_N0)))
    # the plain 3-day variant
    fl = plain_flags(corp, RULE_N0, OLD_EDGE)
    L.append("  --- INFORMATION: the PLAIN variant 'knee %d or more AND age_hi >= %g days' (no training; this is the literal text of predict_1018signal item (3), the rows above are its quantile rule) ---" % (RULE_N0, OLD_EDGE))
    L.append(head % "set")
    for ei, ename in enumerate(corp.eras):
        L.append("  " + row("plain, era %s" % ename, rule_metrics(corp, out, fl, era_ev == ei, era_cy == ei, RULE_N0)))
    L.append("  " + row("plain, both eras", rule_metrics(corp, out, fl, np.ones(len(fl), dtype=bool), np.ones(len(cy["doc"]), dtype=bool), RULE_N0)))
    return L


def lines_scorer(corp: Corpus) -> list:
    L = ["10. THE FIVE PREDICTIONS OF %s, scored by their own text (frame: this corpus, builder's convention, age_hi; the cross-era rule of section 9 with q = 0.75 and n0 = 5 for items 3 and 4; the interval table of hang90 for item 5)" % PRED_ID]
    s = collect_score_inputs(corp, "spec", "ahi")
    L.extend("  " + x for x in score_predictions(s))
    L.append("  " + decision_rule(s)[1])
    if s.get("rec_den") and 100 * s["rec_num"] == S3_MAX_RECALL_PCT * s["rec_den"]:
        L.append("  NOTE: recall is exactly 60 percent: item (3) says 'at most 60' (HIT on the recall clause) while the decision rule says '60 percent or more' (build); the two texts touch only at this point.")
    L.append("  SENSITIVITIES (not the verdict):")
    s2 = collect_score_inputs(corp, "spec", "alo")
    sc2 = score_predictions(s2)
    L.append("    age_lo instead of age_hi (items 1, 2 and 5; the rule of items 3 and 4 is defined on age_hi only):")
    L.extend("      " + sc2[i] for i in (0, 1, 4))
    s3 = collect_score_inputs(corp, "cf", "ahi")
    L.append("    complete follow-up (cf) instead of the builder's convention, all items:")
    L.extend("      " + x for x in score_predictions(s3))
    L.append("      " + decision_rule(s3)[1])
    L.append("  MISS READING (from the task): (1) a consistent sign says age is a usable direction (then the arm's sign is chosen by the table, not by search); (2) a lift above 2 says the early signal is stronger than the records suggest; "
             "(3) recall above 60 percent AND a small flagged share is the case in which step 2 is worth building; (4) precision above 35 percent means the boost would fall on baskets that close by themselves less often than assumed; "
             "(5) intervals excluding zero in most cells say age carries information beyond depth.")
    return L


def lines_caveats(corp: Corpus) -> list:
    return ["11. TYPED CAVEATS",
            "  ГРАНИЦА КОРПУСА - one price path per window: the twins of one window and pair share it, so the same episodes sit in many documents; the independent units are the episode blocks (pair x window x half-year of the cycle's open), "
            "%d of them here, and every interval above resamples blocks, not documents or openings." % len(corp.block_keys),
            "  ГРАНИЦА КОРПУСА - the lever is clone-only: the real EA's lot rule is a stateless chain (calc_lot.mqh:152-154), an age-keyed knee is not expressible in it (only a supervisor re-pricing the chain could carry it); "
            "any step-2 number is a clone-only number (T-243: no MT5 oracle).",
            "  ГРАНИЦА КОРПУСА - hour resolution: a knee is seen at the hour end after it opened, so its age is a bracket (section 2); the smallest bucket (under 6 hours) is the one the bracket can move, the others are not.",
            "  ГРАНИЦА КОРПУСА - the static twins are random candidates, not the live champions; a signal that holds on them is a statement about the grid mechanism, a champion's own tape has the same mechanism but another geometry.",
            "  UNVERIFIED (no owning task yet; the orchestrator assigns one): the knee count of a sample is reconstructed by scripts/t610_near_miss.py cycle_series, which calibrates the lot scale of a cycle by its largest margin divided by the cumulative lots at the "
            "RECORDED final level count; if the final knee opened in the hour that contains the close (an hour that is never read), the scale is off by one knee and the readings of that cycle shift. The 3 percent snapping gate and the unsnapped / lost-cycle counts of section 1 "
            "bound the damage (an off-scale cycle mostly fails to snap and is skipped), but there is no independent oracle of the knee count (no tick replay of these twins).",
            "  The outcomes are right-censored at the tape end; the builder's convention leaves an open cycle that is not yet N days old out of the denominator of hang(N) but keeps a closed one, which biases P(hang) down near the end of each tape; "
            "the complete-follow-up sensitivity removes that (section 3 and the sensitivities of section 10)."]


def render(parts: list, notes: list = None, when: str = None, argv_text: str = "") -> str:
    """The report.  `parts` = [(label, results)] - the 'fresh' class first (the MAIN corpus), the 'ceiling' class separately."""
    when = when or time.strftime("%d.%m.%Y %H:%M")
    ndocs = sum(len(r) for _l, r in parts)
    nok = sum(1 for _l, r in parts for x in r if x["valid"]["ok"])
    L = ["T-611 STEP 1: THE EARLY HANG SIGNAL - does the age of a grid cycle, at the moment it opens its next knee, tell beyond the knee number whether it will become a hang?",
         "ПРОИСХОЖДЕНИЕ: written %s (by date) by `python -X utf8 scripts/t611_signal.py %s` from %d run documents (%d accepted by the reconstruction gate of scripts/t610_near_miss.py, %d refused) of logs/t485_hist/static "
         "(static twins: schedule off, nominal step and take exact; per-document results cached in logs/t611); code md5 %s (this script) and %s (scripts/t610_near_miss.py); the five predictions scored in section 10 are those of docs/tasks.yaml "
         "T-611 predict_1018signal, written 18.10 17:48 before step 1 existed. DESCRIPTIVE: nothing here is a lever verdict, nothing changes a bot, a champion or python_bridge; step 2 (the lever) is NOT built." % (
             when, argv_text or "--run", ndocs, nok, ndocs - nok, my_md5(), T.code_fingerprint()), ""]
    L += lines_definitions() + [""]
    for pi, (label, results) in enumerate(parts):
        corp = Corpus(results)
        L.append("=" * 40 + " PART %d: class %s%s " % (pi + 1, label, " (the MAIN corpus)" if label == "fresh" else " (separate: the p06..p15 ladder-ceiling arms; GBPCHF has only these)") + "=" * 40)
        if not corp.docs:
            L += ["  no accepted document in this class", ""]
            continue
        L += lines_corpus(corp, notes if pi == 0 else [], label) + [""]
        L += lines_brackets(corp) + [""]
        L += lines_knee_only(corp) + [""]
        L += lines_cells(corp, "ahi", "4. (KNEE x AGE BUCKET) TABLES on age_hi (primary): counts and probabilities") + [""]
        L += lines_cells(corp, "alo", "4b. THE SAME on age_lo (sensitivity: the earliest the opening can have happened)") + [""]
        L += lines_lift(corp, "ahi", "5. LIFT AND DIFFERENCE OF EACH CELL OVER THE KNEE-ONLY ROW, hang90, age_hi (primary)") + [""]
        L += lines_lift(corp, "alo", "5b. THE SAME on age_lo (sensitivity)") + [""]
        L += lines_base_rates(corp, "ahi", "6. BASE RATES: the share of all openings of each knee that fall in each age bucket, age_hi") + [""]
        L += lines_base_rates(corp, "alo", "6b. THE SAME on age_lo (sensitivity)") + [""]
        L += lines_sign(corp) + [""]
        L += lines_split(corp) + [""]
        L += lines_rule(corp) + [""]
        L += lines_scorer(corp) + [""]
        L += lines_caveats(corp) + [""]
    return "\n".join(L)


# ----------------------------------------------------------------------------------------------------------------
# the identity on the primary document
# ----------------------------------------------------------------------------------------------------------------
PRIMARY_FACTS = (("n_open", "knee openings (one per rising live sample, first live sample = baseline, nearest knee of every sample)", 896),
                 ("ge1", "... at a cycle age of 1 day or more (age_hi)", 321),
                 ("ge7", "... at 7 days or more", 51),
                 ("ge30", "... at 30 days or more", 1))
# the steps from the scout's count to this module's definition, applied one after the other (each step is one change of a setting of extract_events, so the differences telescope exactly)
PRIMARY_STEPS = (("scout", dict(split=False, base_first=True, skip_unsnapped=False), "the scout's count: one event per rising sample, the first live sample is the baseline, the nearest ladder knee of every sample"),
                 ("skip unsnapped", dict(split=False, base_first=True, skip_unsnapped=True), "samples whose lot ratio does not snap to the ladder within 3 percent are skipped, not read as the nearest knee (their knee count would be a guess)"),
                 ("split jumps", dict(split=True, base_first=True, skip_unsnapped=True), "a jump of two or more knees between two live samples is recorded as one event per knee, all with the same bracket (the task's definition)"),
                 ("first-sample knees", dict(split=True, base_first=False, skip_unsnapped=True), "the knees already open at a cycle's first live sample are events too (age_lo = 0 by rule; the baseline is knee 1): this module's default"))


def primary_numbers(path: str = T.PROTO_DOC, hooks: dict = None) -> dict:
    """Everything --check-primary prints, read off the primary document: the event counts of every step from the scout's convention to this module's definition, the t610 cross-check of the validity counters, the
    ceiling check numbers."""
    hooks = hooks or {}
    doc = (hooks.get("read_doc") or T.read_doc)(path)
    cfg = dict((hooks.get("cfg") or T.champion_cfg)("EURCAD"))
    cfg.update(doc.get("config_patch") or {})
    geom = dict((s, T.ladder_of_cfg(cfg, s)) for s in T.SIDES)
    ref = T.analyse_document(doc, geom, {"buy": 0.0, "sell": 0.0})        # the carry rates do not enter the validity counters

    def counts(res):
        ahi = np.array([e[3] for e in res["events"]])
        alo = np.array([e[2] for e in res["events"]])
        return {"n_open": len(res["events"]), "ge1": int(np.count_nonzero(ahi >= 1)), "ge7": int(np.count_nonzero(ahi >= 7)), "ge30": int(np.count_nonzero(ahi >= 30)),
                "lo_ge1": int(np.count_nonzero(alo >= 1)), "lo_ge7": int(np.count_nonzero(alo >= 7)), "lo_ge30": int(np.count_nonzero(alo >= 30))}
    steps, res_spec = [], None
    for name, kw, why in PRIMARY_STEPS:
        res = analyse_document(doc, geom, **kw)
        steps.append((name, counts(res), why))
        res_spec = res
    out = {"steps": steps,
           "t610": {"samples": ref["samples"], "snapped": ref["snapped"], "breach": ref["breach"], "valid": ref["valid"]["ok"]},
           "mine": {"samples": res_spec["samples"], "snapped": res_spec["snapped"], "breach": res_spec["breach"], "valid": res_spec["valid"]["ok"], "unsnapped": res_spec["unsnapped"]}}
    # the ceiling check numbers: hang-phase hours (age >= 30 d of cycles with life >= 30 d) at the ladder ceiling, and the days from the open to the first sample at the ceiling
    eps = np.asarray(doc["sides"]["long"]["hour_epoch"], dtype=np.int64)
    tape_end = float(eps[-1]) + 3600.0
    cycles = T.parse_cycles(doc, tape_end)
    pv = T.implied_pv(cycles, geom)["value"]
    arr = dict((s, T.side_arrays(doc["sides"][T.SIDE_KEY[s]], len(eps))) for s in T.SIDES)
    hh = hc = 0
    reach, never = [], 0
    for c in cycles:
        if c["life"] < 30:
            continue
        lad = geom[c["side"]]
        ser = T.cycle_series(arr[c["side"]], eps, lad, pv, c["o"], c["cl"], c["levels"])
        if ser is None:
            continue
        first = int(np.searchsorted(ser["t"], c["o"] + 30 * DAY, side="left"))
        kk = ser["k"][first:]
        hh += len(kk)
        hc += int(np.count_nonzero(kk == len(lad["cum"])))
        idx = np.flatnonzero(ser["k"] == len(lad["cum"]))
        if idx.size:
            reach.append(float((ser["t"][idx[0]] - c["o"]) / DAY))
        else:
            never += 1
    out["ceiling"] = {"hang_hours": hh, "at_ceiling": hc, "reach": sorted(reach), "never": never, "hang_cycles": len(reach) + never}
    return out


def check_primary(path: str = T.PROTO_DOC, log=print, hooks: dict = None) -> int:
    """The identity on the data scout's document: 896 knee openings, 321 at 1 day or more, 51 at 7 days or more, 1 at 30 days or more, 99.4 percent of the hang-phase hours at the ceiling.  0 when every row is within its
    tolerance; 2 when the document is absent (skipped)."""
    if not os.path.exists(path):
        log("[T-611] --check-primary SKIPPED: %s is absent (the identity needs the real document)" % path)
        return 2
    t0 = time.time()
    p = primary_numbers(path, hooks)
    log("[T-611] primary document analysed in %.1f s, peak %.0f MB" % (time.time() - t0, T._peak_mb()))
    bad = 0
    sc, sp = p["steps"][0][1], p["steps"][-1][1]
    log("%-100s | %8s | %10s | %10s | %s" % ("quantity (age_hi)", "scout", "scout conv.", "this module", "note"))
    for key, label, want in PRIMARY_FACTS:
        diff = sc[key] - want
        bad += 0 if diff == 0 else 1
        log("%-100s | %8d | %10d | %10d | %s" % (label[:100], want, sc[key], sp[key], "OK, the scout's convention reproduces the scout's number" if not diff else "OUT (diff %+d)" % diff))
    log("from the scout's convention to this module's definition, one change of a setting at a time (the differences telescope exactly):")
    log("  %-20s | %9s %9s %9s %9s | %-26s | %s" % ("step", "openings", ">= 1 d", ">= 7 d", ">= 30 d", "change vs previous step", "what changes"))
    prev = None
    for name, cnt, why in p["steps"]:
        log("  %-20s | %9d %9d %9d %9d | %-26s | %s" % (name, cnt["n_open"], cnt["ge1"], cnt["ge7"], cnt["ge30"],
                                                       "-" if prev is None else "%+d / %+d / %+d / %+d" % (cnt["n_open"] - prev["n_open"], cnt["ge1"] - prev["ge1"], cnt["ge7"] - prev["ge7"], cnt["ge30"] - prev["ge30"]), why))
        prev = cnt
    log("  the same on age_lo (the earliest the opening can have happened), scout convention: >= 1 d %d, >= 7 d %d, >= 30 d %d; this module: %d, %d, %d" % (
        sc["lo_ge1"], sc["lo_ge7"], sc["lo_ge30"], sp["lo_ge1"], sp["lo_ge7"], sp["lo_ge30"]))
    m, r = p["mine"], p["t610"]
    same = (m["samples"], m["snapped"], m["breach"], m["valid"]) == (r["samples"], r["snapped"], r["breach"], r["valid"])
    bad += 0 if same else 1
    log("validity counters, this module vs scripts/t610_near_miss.py analyse_document: samples %d / %d, snapped %d / %d (unsnapped %d), breaches %d / %d, accepted %s / %s -> %s" % (
        m["samples"], r["samples"], m["snapped"], r["snapped"], m["unsnapped"], m["breach"], r["breach"], m["valid"], r["valid"], "SAME" if same else "DIFFERENT"))
    c = p["ceiling"]
    share = c["at_ceiling"] / float(c["hang_hours"]) if c["hang_hours"] else 0.0
    ok = abs(100 * share - 99.4) <= 0.05
    bad += 0 if ok else 1
    log("check number: hang-phase hours (age >= 30 d, cycles of >= 30 d) at the ladder ceiling: scout 99.4%%, instrument %.2f%% (%d of %d) -> %s" % (100 * share, c["at_ceiling"], c["hang_hours"], "OK" if ok else "OUT"))
    if c["reach"]:
        med = float(np.median(c["reach"]))
        log("check number: days from the open to the first live sample at the ceiling over the %d hang cycles that reach it: min %.2f, median %.2f, max %.2f (scout: 0.2-37, median ~13 over its documents); %d hang cycle(s) of %d never reach the ceiling" % (
            len(c["reach"]), c["reach"][0], med, c["reach"][-1], c["never"], c["hang_cycles"]))
    log("IDENTITY: %s" % ("every row within tolerance" if not bad else "%d row(s) OUT" % bad))
    return 0 if not bad else 1


# ----------------------------------------------------------------------------------------------------------------
# self-test: hand-built cycles, a synthetic run document whose knee openings, ages and brackets are known BY HAND, and hand-made populations for the statistics
# ----------------------------------------------------------------------------------------------------------------
_EP0 = 1299974400                 # 2011-03-13 00:00 UTC (a multiple of 86400 and of 3600)
_NH = 1200                        # hours of the synthetic tape (50 days)
_CFG = {   # the config of T.make_ladder tests: BUY lots 0.02 0.02 0.04 0.08 0.16 (cum 0.02 0.04 0.08 0.16 0.32), take 20 20 18 16 14; SELL three knees of 0.01, constant take 25
    "max_open_orders_base_buy": 5, "lots_base_buy": 0.02, "mult_start_base_buy": 3, "multi_lots_factor_base_buy": 2.0, "mult_stop_base_buy": 0, "max_lot_base_buy": 0.0,
    "grid_step_base_pips_buy": 10, "grid_add_pips_base_buy": 2, "grid_level_base_buy": 3, "grid_level2_start_base_buy": 0, "take_proffit_base_pips_buy": 20, "take_proffit_level1_base_buy": 3,
    "take_proffit_level1_corr_base_buy": -2,
    "max_open_orders_base_sell": 3, "lots_base_sell": 0.01, "mult_start_base_sell": 0, "max_lot_base_sell": 0.0, "grid_step_base_pips_sell": 8, "grid_add_pips_base_sell": 0, "grid_level_base_sell": 0,
    "grid_level2_start_base_sell": 0, "take_proffit_base_pips_sell": 25, "take_proffit_level1_base_sell": 0}
_CUM = {"buy": [0.02, 0.04, 0.08, 0.16, 0.32], "sell": [0.01, 0.02, 0.03]}
_MU = {"buy": 1000.0, "sell": 5000.0}      # margin per lot of the synthetic tape
_H = 3600.0


def _iso(ep: float) -> str:
    sec = int(ep // 1)
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(sec)) + ".%06d" % int(round((ep - sec) * 1e6))


def _mk_doc(cycles: list, n: int = _NH) -> dict:
    """A run document from cycle specs {side, o, cl (seconds from the tape start; None = open), ks {hour: knee count from that hour on}, bad {hours with a margin 6 percent off the ladder}, none {hours without a tick},
    ph {placeholder hours}, fl {hour: floating override}, levels, profit, reason}.  A sample (hour i, its end t = _EP0 + 3600 (i + 1)) belongs to the cycle iff open <= t < close, as in t610."""
    sides = dict((k, {"hour_epoch": [_EP0 + 3600 * i for i in range(n)], "floating_close": [None] * n, "floating_min": [None] * n, "margin_close": [0.0] * n}) for k in ("long", "short"))
    raw = []
    for c in cycles:
        key = "long" if c["side"] == "buy" else "short"
        o = _EP0 + c["o"]
        cl = None if c.get("cl") is None else _EP0 + c["cl"]
        ks = sorted((c.get("ks") or {}).items())
        for i in range(n):
            t = _EP0 + 3600 * (i + 1)
            if not (t >= o and (cl is None or t < cl)):
                continue
            k = 1
            for h, kk in ks:
                if h <= i:
                    k = kk
            sd = sides[key]
            sd["margin_close"][i] = _MU[c["side"]] * _CUM[c["side"]][k - 1] * (1.06 if i in c.get("bad", ()) else 1.0)
            if i in c.get("none", ()):
                continue
            fv = c.get("fl", {}).get(i)
            sd["floating_close"][i] = 0.0 if i in c.get("ph", ()) else (-50.0 if fv is None else fv)
            sd["floating_min"][i] = sd["floating_close"][i]
        raw.append({"direction": 1 if c["side"] == "buy" else -1, "levels": c["levels"], "open_time": _iso(o), "close_time": None if cl is None else _iso(cl),
                    "lifetime_hours": ((cl if cl is not None else _EP0 + n * 3600) - o) / 3600.0, "profit": c.get("profit", 0.0), "closed": cl is not None, "close_reason": c.get("reason", "tp") if cl is not None else None})
    return {"symbol": "SYN", "config_patch": {}, "sides": sides, "cycles_raw": raw}


def _d1_spec() -> list:
    """Four short sell TP cycles (they give the pip value 10), S1 (sell, closes late), B1 (buy, hole + unsnapped + exact 7.0 days), B2 (buy, starts at knee 2, 6.99 days), B3 (buy, open at the tape end)."""
    pv = [dict(side="sell", o=3600 * (1 + 2 * j) + 600, cl=3600 * (1 + 2 * j) + 600 + 5400, levels=1, profit=2.5) for j in range(4)]
    return pv + [
        dict(side="sell", o=3600 * 20 + 1800, cl=3600 * 1185 + 1800, ks={20: 1, 30: 2, 1180: 3}, levels=3, profit=7.5),                                       # S1
        dict(side="buy", o=3600 * 10 + 1800, cl=3600 * 231, ks={10: 1, 21: 2, 34: 4, 62: 5}, bad={20}, none={60}, ph={61}, levels=5, profit=40.0),          # B1
        dict(side="buy", o=3600 * 240 + 600, cl=3600 * 418 + 2736, ks={240: 2, 250: 3}, levels=3, profit=12.0),                                            # B2
        dict(side="buy", o=3600 * 430 + 1800, cl=None, ks={430: 1, 440: 2, 1195: 3}, levels=3)]                                                           # B3


def _d1_expected() -> list:
    """The 10 knee openings of the synthetic document, by hand: (cycle position, knee, age_lo, age_hi, t_hi hour, first).  Ages are (hour - open hour) / 24 with the open at 10.5, 240 + 1/6, 430.5 and 20.5 hours."""
    a2 = 240 + 600 / 3600.0
    return [(4, 2, (30 - 20.5) / 24, (31 - 20.5) / 24, 31, 0), (4, 3, (1180 - 20.5) / 24, (1181 - 20.5) / 24, 1181, 0),
            (5, 2, (20 - 10.5) / 24, (22 - 10.5) / 24, 22, 0), (5, 3, (34 - 10.5) / 24, (35 - 10.5) / 24, 35, 0), (5, 4, (34 - 10.5) / 24, (35 - 10.5) / 24, 35, 0), (5, 5, (60 - 10.5) / 24, (63 - 10.5) / 24, 63, 0),
            (6, 2, 0.0, (241 - a2) / 24, 241, 1), (6, 3, (250 - a2) / 24, (251 - a2) / 24, 251, 0),
            (7, 2, (440 - 430.5) / 24, (441 - 430.5) / 24, 441, 0), (7, 3, (1195 - 430.5) / 24, (1196 - 430.5) / 24, 1196, 0)]


def _mini(name: str, sym: str, era: str, hy: tuple, cyc: list, tape_end: float = 1e10) -> dict:
    """A hand-made result dict that Corpus() accepts.  cyc = [(life in days, closed, [(knee, age_hi in days), ...]), ...]; alo = age_hi minus an hour (floored at 0), t_hi = open + age_hi, close = open + life."""
    cycles, events = [], []
    for pos, (life, closed, evs) in enumerate(cyc):
        o = 1e9 + 1e6 * pos
        cycles.append({"i": pos, "s": 1, "o": o, "cl": (o + life * DAY) if closed else None, "c": 1 if closed else 0, "r": "tp" if closed else None, "K": 15, "L": life, "hy": list(hy), "ns": 5, "nu": 0, "km": 5})
        for n, ahi in evs:
            events.append([pos, n, max(ahi - 1.0 / 24.0, 0.0), ahi, o + ahi * DAY, 0])
    return {"name": name, "file": name + ".json.gz", "sym": sym, "arm": "f_" + name, "cls": "fresh", "era": era, "window": "w", "valid": {"ok": True, "reasons": []},
            "pv": {"value": 10.0, "n": 5, "mad_rel": 0.0, "method": "t", "all_value": 10.0, "all_n": 5}, "tape_end": tape_end, "n_hours": 1, "samples": 100, "snapped": 100, "unsnapped": 0, "breach": 0,
            "dips": 0, "unseen": 0, "lost_cycles": 0, "cycles": cycles, "events": events}


def _t_extract(check, near) -> None:
    H = _H

    def same(ev, exp):
        return len(ev) == len(exp) and all(a[0] == b[0] and near(a[1], b[1], 1e-12) and near(a[2], b[2], 1e-12) and near(a[3], b[3], 1e-9) and a[4] == b[4] for a, b in zip(ev, exp))
    t = [h * H for h in (1, 2, 3, 4, 5, 6)]
    ev, info = extract_events(t, [1, 1, 2, 4, 4, 5], [True] * 6, 0.0)
    exp = [(2, 2 * H / DAY, 3 * H / DAY, 3 * H, 0), (3, 3 * H / DAY, 4 * H / DAY, 4 * H, 0), (4, 3 * H / DAY, 4 * H / DAY, 4 * H, 0), (5, 5 * H / DAY, 6 * H / DAY, 6 * H, 0)]
    check(same(ev, exp) and info == {"skipped": 0, "dips": 0, "kmax": 5}, "extract_events: knee 1 is no event, a jump of two knees is two events with ONE bracket (previous live sample .. this one): %r" % (ev,))
    ev1, _ = extract_events(t, [1, 1, 2, 4, 4, 5], [True] * 6, 0.0, split=False)
    check(same(ev1, [exp[0], (4, 3 * H / DAY, 4 * H / DAY, 4 * H, 0), exp[3]]), "extract_events(split=False): the jump is ONE event at the new knee count (the scout's count)")
    t3 = [H, 2 * H, 3 * H]
    ev, _ = extract_events(t3, [3, 3, 4], [True] * 3, 0.0)
    check(same(ev, [(2, 0.0, H / DAY, H, 1), (3, 0.0, H / DAY, H, 1), (4, 2 * H / DAY, 3 * H / DAY, 3 * H, 0)]) and [e[4] for e in ev] == [1, 1, 0],
          "extract_events: the knees already open at the first live sample are events (age_lo = 0 by rule, flagged 'first'), the baseline is knee 1: %r" % (ev,))
    ev, _ = extract_events(t3, [3, 3, 4], [True] * 3, 0.0, base_first=True)
    check(same(ev, [(4, 2 * H / DAY, 3 * H / DAY, 3 * H, 0)]), "extract_events(base_first): the first live sample's knee count is the baseline")
    ev, _ = extract_events([H, 2 * H, 3 * H], [1, 1, 3], [True] * 3, 0.0, split=False, base_first=True)
    check(same(ev, [(3, 2 * H / DAY, 3 * H / DAY, 3 * H, 0)]), "extract_events: one event for a jump when split is off")
    ev, _ = extract_events([H, 3 * H], [1, 2], [True] * 2, 2 * H)
    check(same(ev, [(2, 0.0, H / DAY, 3 * H, 0)]) and ev[0][1] == 0.0, "extract_events: age_lo is clipped at 0 (the previous live sample is before the open): %r" % (ev,))
    t4 = [H, 2 * H, 3 * H, 4 * H]
    ev, info = extract_events(t4, [1, 3, 2, 2], [True, False, True, True], 0.0)
    check(same(ev, [(2, H / DAY, 3 * H / DAY, 3 * H, 0)]) and info["skipped"] == 1 and info["dips"] == 0,
          "extract_events: an unsnapped sample is skipped like a hole: the bracket reaches back to the last LIVE sample (age_lo = 1 h, not 2 h), nothing is guessed inside it: %r %r" % (ev, info))
    ev, info = extract_events(t4, [1, 3, 2, 2], [True, False, True, True], 0.0, skip_unsnapped=False)
    check(same(ev, [(2, H / DAY, 2 * H / DAY, 2 * H, 0), (3, H / DAY, 2 * H / DAY, 2 * H, 0)]) and info["skipped"] == 0 and info["dips"] == 2,
          "extract_events(skip_unsnapped=False): the nearest knee of every sample is read (the scout's count), later lower readings are dips: %r %r" % (ev, info))
    ev, info = extract_events([h * H for h in (1, 2, 3, 4, 5)], [1, 3, 2, 3, 4], [True] * 5, 0.0)
    check(same(ev, [(2, H / DAY, 2 * H / DAY, 2 * H, 0), (3, H / DAY, 2 * H / DAY, 2 * H, 0), (4, 4 * H / DAY, 5 * H / DAY, 5 * H, 0)]) and info == {"skipped": 0, "dips": 1, "kmax": 4},
          "extract_events: the RUNNING MAXIMUM is the baseline - a dip is no event and a return to the old level opens nothing: %r %r" % (ev, info))
    ev, info = extract_events([H, 2 * H], [3, 4], [False, False], 0.0)
    check(ev == [] and info["skipped"] == 2 and info["kmax"] == 1, "extract_events: a cycle with no snapped sample has no event")
    ev, info = extract_events([], [], [], 0.0)
    check(ev == [] and info == {"skipped": 0, "dips": 0, "kmax": 1}, "extract_events: an empty series")
    ev, _ = extract_events(np.array([H, 2 * H]), np.array([1, 2]), np.array([True, True]), 0.0)
    check(len(ev) == 1 and isinstance(ev[0][0], int), "extract_events accepts numpy arrays and returns plain ints")
    # buckets and knee rows
    ed = BUCKET_EDGES
    check(list(bucket_of([0.0, 0.2499999, 0.25, 0.9999, 1.0, 2.9999, 3.0, 6.9999, 7.0, 13.9999, 14.0, 500.0])) == [0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5], "bucket_of: the lower edge belongs to the bucket (exactly 6 h, 1, 3, 7, 14 days)")
    check(ed == (0.25, 1.0, 3.0, 7.0, 14.0) and BUCKET_NAMES == ("<6h", "6-24h", "1-3d", "3-7d", "7-14d", ">14d") and NBK == 6, "the six age buckets of the task")
    check(list(knee_row([2, 3, 15, 16, 40])) == [0, 1, 13, 13, 13] and NK == 14, "knee_row: knees 2..15, anything above is folded into the last row")
    check(pct(1, 4) == "25.0%" and pct(0, 0) == "n/a" and pct(1, 3, 2) == "33.33%" and _sgn(-0.1) == -1 and _sgn(0) == 0 and _sgn(5) == 1, "pct and sign helpers")
    import inspect
    pe, pa = inspect.signature(extract_events).parameters, inspect.signature(analyse_document).parameters
    check(all(p["split"].default is True and p["base_first"].default is False and p["skip_unsnapped"].default is True for p in (pe, pa)) and PRIMARY_STEPS[0][1] == dict(split=False, base_first=True, skip_unsnapped=False) and
          PRIMARY_STEPS[-1][1] == dict(split=True, base_first=False, skip_unsnapped=True), "the defaults are the task's definition (every knee of a jump, the baseline is knee 1, unsnapped samples skipped); the identity's first step is the scout's")


def _t_outcomes(check, near) -> None:
    D = DAY
    for N in HANGS:
        check(hang_outcome(N, True, N - 0.01, 0.0, 1e12) == (False, True) and hang_outcome(N, True, float(N), 0.0, 1e12) == (True, True), "hang(%d): a closed cycle of exactly %d days is a hang, 0.01 day less is not, both decided" % (N, N))
        check(hang_outcome(N, False, float(N), 0.0, 1e12) == (True, True) and hang_outcome(N, False, N - 0.01, 0.0, 1e12) == (False, False),
              "hang(%d): an OPEN cycle that is exactly %d days old is a hang for sure; younger it is undecided (builder's convention)" % (N, N))
        check(hang_outcome(N, True, 1.0, 0.0, N * D, cf=True) == (False, True) and hang_outcome(N, True, 1.0, 0.0, N * D - 1.0, cf=True) == (False, False),
              "hang(%d) complete follow-up: decided only when the tape ran %d days past the open (exactly: yes, one second short: no), closed or not" % (N, N))
        check(hang_outcome(N, False, float(N), 0.0, N * D, cf=True) == (True, True), "hang(%d) cf: an open cycle of exactly %d days is decided" % (N, N))
    t_hi, te = 1000.0, 1e12
    for days, want in ((6.99, True), (7.0, True), (7.01, False)):
        check(close7_outcome(True, t_hi + days * D, t_hi, te) == (want, True), "closes within 7 days: a close %.2f days after the bracket is %s (7.0 is in time)" % (days, want))
        # the same convention as t610's FAILED(7 d)
        f = T.classify_outcome(True, days, None)
        check((f == "ok") == want, "close7 agrees with t610.classify_outcome at %.2f days" % days)
    for rem, dec in ((6.99, False), (7.0, True), (7.01, True)):
        check(close7_outcome(False, 0.0, t_hi, t_hi + rem * D) == (False, dec), "an open cycle with %.2f days of tape past the bracket is %s" % (rem, "decided 'no'" if dec else "censored"))
        f = T.classify_outcome(False, None, rem)
        check((f != "censored") == dec, "close7 agrees with t610.classify_outcome for an open cycle at %.2f days" % rem)
    check(close7_outcome(True, t_hi + 5 * D, t_hi, t_hi + 6.99 * D, cf=True) == (True, False) and close7_outcome(True, t_hi + 5 * D, t_hi, t_hi + 7.0 * D, cf=True) == (True, True),
          "close7 complete follow-up: needs 7 days of tape past the bracket even for a cycle that closed in time")


def _t_vector(check, near) -> None:
    """The vectorised outcomes() against the scalar definitions (hang_outcome, close7_outcome) on every boundary, both conventions: one document per case, one cycle with one opening at 1 day."""
    n_cases = 0
    bad = []
    for conv in ("spec", "cf"):
        cf = conv == "cf"
        for N in HANGS:
            for dl in (-1.0, 0.0, 1.0):
                for closed in (True, False):
                    for te_off in (-1.0, 0.0, 1.0):
                        life = N + dl / DAY
                        te = 1e9 + N * DAY + te_off
                        C = Corpus([_mini("v", "AAA", "early", (2011, 1), [(life, closed, [(5, 1.0)])], tape_end=te)])
                        out = outcomes(C, conv)
                        for M in HANGS:
                            want = hang_outcome(M, closed, life, 1e9, te, cf)
                            got = (bool(out["cyc"][M][0][0]), bool(out["cyc"][M][1][0]))
                            n_cases += 1
                            if got != want:
                                bad.append("hang%d %s closed=%s life=%+d s te=%+d s: got %r want %r" % (M, conv, closed, dl, te_off, got, want))
        for closed in (True, False):
            for dl in (-1.0, 0.0, 1.0):
                for te_off in (-1.0, 0.0, 1.0):
                    life = 8.0 + dl / DAY                        # the opening is at 1 day, so a close at life 8.0 is exactly 7 days after it
                    te = 1e9 + DAY + CLOSE_DAYS * DAY + te_off
                    C = Corpus([_mini("v", "AAA", "early", (2011, 1), [(life, closed, [(5, 1.0)])], tape_end=te)])
                    out = outcomes(C, conv)
                    cl = 1e9 + life * DAY if closed else 0.0
                    want = close7_outcome(closed, cl, 1e9 + DAY, te, cf)
                    got = (bool(out["ev"]["c7"][0][0]), bool(out["ev"]["c7"][1][0]))
                    n_cases += 1
                    if got != want:
                        bad.append("close7 %s closed=%s close %+d s te=%+d s: got %r want %r" % (conv, closed, dl, te_off, got, want))
    check(not bad and n_cases == 2 * (4 * 3 * 2 * 3 * 4 + 2 * 3 * 3), "outcomes() agrees with the scalar definitions on every boundary (%d cases, both conventions): %s" % (n_cases, "; ".join(bad[:4])))


def _t_doc(check, near) -> dict:
    g = dict((s, T.ladder_of_cfg(_CFG, s)) for s in T.SIDES)
    check(g["buy"]["cum"] == _CUM["buy"] and g["sell"]["cum"] == _CUM["sell"] and g["sell"]["take"] == [25, 25, 25], "the synthetic ladders are the hand ladders: %r %r" % (g["buy"]["cum"], g["sell"]["cum"]))
    doc = _mk_doc(_d1_spec())
    res = analyse_document(doc, g, min_pv_n=3)
    check(res["valid"]["ok"] and near(res["pv"]["value"], 10.0, 1e-9) and res["pv"]["n"] == 4, "synthetic document: accepted by the gate of t610, pip value 10.0 from the four short sell TP cycles: %r %r" % (res["valid"], res["pv"]))
    check(len(res["cycles"]) == 8 and res["tape_end"] == _EP0 + _NH * 3600.0 and res["n_hours"] == _NH, "8 cycles (4 short sell, S1, B1, B2, B3), the tape end is the last hour end")
    # samples by hand: B1 hours 10..229 minus the no-tick hour 60 and the placeholder 61 = 218, B2 hours 240..417 = 178, B3 hours 430..1199 = 770, S1 hours 20..1184 = 1165
    check(res["samples"] == 218 + 178 + 770 + 1165 + 4 and res["snapped"] == res["samples"] - 1 and res["unsnapped"] == 1 and res["breach"] == 0 and res["dips"] == 0 and res["lost_cycles"] == 0 and res["unseen"] == 0,
          "samples: B1 218 (the hour that ends AT the close and the hour that contains it are not used; a no-tick hour and a placeholder hour are skipped), B2 178, B3 770, S1 1165, one each for the four short sell cycles; one unsnapped (hour 20 of B1): %r" % (
              (res["samples"], res["snapped"], res["unsnapped"], res["breach"], res["dips"], res["lost_cycles"], res["unseen"]),))
    got = [(e[0], e[1], e[2], e[3], (e[4] - _EP0) / _H, e[5]) for e in res["events"]]
    exp = _d1_expected()
    check(len(got) == len(exp) and all(a[0] == b[0] and a[1] == b[1] and near(a[2], b[2], 1e-9) and near(a[3], b[3], 1e-9) and near(a[4], b[4], 1e-9) and a[5] == b[5] for a, b in zip(got, exp)),
          "the 10 knee openings of the synthetic document by hand (cycle, knee, age_lo, age_hi, t_hi, first):\n    got  %r\n    want %r" % (got, exp))
    cy = res["cycles"]
    check([c["c"] for c in cy] == [1, 1, 1, 1, 1, 1, 1, 0] and [c["s"] for c in cy] == [0, 0, 0, 0, 0, 1, 1, 1] and [c["K"] for c in cy] == [1, 1, 1, 1, 3, 5, 3, 3] and [c["km"] for c in cy][4:] == [3, 5, 3, 3] and all(c["hy"] == [2011, 1] for c in cy),
          "cycle records: closed flags, side, final levels, highest knee seen, the half-year block of the open (2011, first half): %r" % ([(c["c"], c["s"], c["K"], c["km"]) for c in cy],))
    check(near(cy[5]["L"], (231 - 10.5) / 24) and near(cy[6]["L"], (418 + 2736 / 3600.0 - 240 - 600 / 3600.0) / 24) and near(cy[7]["L"], (1200 - 430.5) / 24) and near(cy[4]["L"], (1185.5 - 20.5) / 24) and cy[7]["cl"] is None,
          "life in days: B1 9.1875, B2 7.44, the open B3 runs to the tape end, S1 48.54")
    check(cy[5]["ns"] == 218 and cy[5]["nu"] == 1 and cy[4]["ns"] == 1165 and cy[0]["ns"] == 1 and cy[0]["nu"] == 0, "per-cycle sample counts (a short sell cycle holds one hour end)")
    # the options of the identity
    r_sc = analyse_document(doc, g, min_pv_n=3, split=False, base_first=True, skip_unsnapped=False)
    check(len(r_sc["events"]) == 8, "the scout's settings on the synthetic document: 10 events minus 1 (B1 knee 4 of the split jump) minus 1 (B2 first-sample knee): %d" % len(r_sc["events"]))
    sp9 = _d1_spec()
    sp9[5] = dict(sp9[5], levels=9)
    r9 = analyse_document(_mk_doc(sp9), g, min_pv_n=3)
    check(r9["cycles"][5]["K"] == 5 and len(r9["events"]) == 10, "analyse_document: a recorded level count above the ladder is capped at the ladder's length (K = 5): %r" % (r9["cycles"][5]["K"],))
    res_bad = analyse_document(_mk_doc(_d1_spec()), g, min_pv_n=5)
    check(not res_bad["valid"]["ok"] and res_bad["events"] == [] and res_bad["cycles"] == [] and res_bad["samples"] == 0, "a document with too few short TP cycles for the pip value is refused and carries no cycle")
    # the corpus
    r1 = dict(res, name="d1a", sym="SYN", era="early", cls="fresh", file="d1a.json.gz")
    C = Corpus([r1])
    check(len(C.cy["doc"]) == 8 and len(C.ev["n"]) == 10 and list(C.ev["cyc"]) == [4, 4, 5, 5, 5, 5, 6, 6, 7, 7] and list(C.cy["nev"]) == [0, 0, 0, 0, 2, 4, 2, 2] and list(C.ev["n"]) == [2, 3, 2, 3, 4, 5, 2, 3, 2, 3], "Corpus arrays: cycles, openings, the cycle of each opening")
    check(list(C.cy["side"]) == [0, 0, 0, 0, 0, 1, 1, 1] and list(C.cy["closed"]) == [True] * 7 + [False] and C.cy["cl"][7] == 0.0 and list(C.ev["first"]) == [0, 0, 0, 0, 0, 0, 1, 0, 0, 0], "Corpus: sides, closed flags, an open cycle has close 0, the first-sample flag")
    check(list(C.event_cols("closed")) == [True, True, True, True, True, True, True, True, False, False], "Corpus.event_cols gathers a per-cycle column to the openings")
    sp, cf = outcomes(C, "spec"), outcomes(C, "cf")
    v, d = sp["ev"]["c7"]
    check(list(v) == [False, True, False, False, False, True, False, True, False, False] and list(d) == [True] * 9 + [False], "closes within 7 d (builder's convention): S1 knee 3 (4.5 h), B1 knee 5 (exactly 7.0 days) and B2 knee 3 (6.99 days) close in time; the open B3 knee 3 has 4 h of tape: %r %r" % (list(v), list(d)))
    v, d = cf["ev"]["c7"]
    check(list(v) == [False, True, False, False, False, True, False, True, False, False] and list(d) == [True, False, True, True, True, True, True, True, True, False],
          "closes within 7 d (complete follow-up): S1 knee 3 (closed, but only 19 h of tape past it) and B3 knee 3 are undecided: %r" % (list(d),))
    check(list(sp["ev"][30][0]) == [True, True] + [False] * 6 + [True, True] and list(sp["ev"][30][1]) == [True] * 10, "hang30, builder's convention: S1 (48.5 d, closed) and the OPEN B3 (32.06 d, old enough) are hangs, B1 and B2 are not")
    check(list(sp["ev"][90][0]) == [False] * 10 and list(sp["ev"][90][1]) == [True] * 8 + [False, False], "hang90, builder's convention: the closed cycles are decided (not hangs), the open B3 (32 d) is undecided")
    check(list(cf["ev"][30][1]) == [True] * 10 and list(cf["ev"][90][1]) == [False] * 10 and list(cf["ev"][180][1]) == [False] * 10, "hang(N), complete follow-up: decided for 30 days (the tape is 50 days and every cycle opened within the first 21 days), for none of 90 / 180")
    check(list(sp["cyc"][30][0]) == [False] * 4 + [True, False, False, True] and list(sp["cyc"][90][1]) == [True] * 7 + [False], "per-cycle hang arrays (the short sell cycles are not hangs)")
    # blocks: the same pair, era and half-year in two documents is ONE block
    r2 = dict(res, name="d1b", sym="SYN", era="early", cls="fresh", file="d1b.json.gz")
    check(len(Corpus([r1, r2]).block_keys) == 1 and len(Corpus([r1, dict(r2, sym="OTH")]).block_keys) == 2 and len(Corpus([r1, dict(r2, era="mid")]).block_keys) == 2, "blocks: two documents of one pair, era and half-year are ONE block; another pair or another era is another block")
    r3 = dict(res, name="d1c", cycles=[dict(c, hy=[2011, 2]) for c in res["cycles"]], sym="SYN", era="early")
    check(len(Corpus([r1, r3]).block_keys) == 2 and len(Corpus([r1, dict(r2, valid={"ok": False, "reasons": ["x"]})]).docs) == 1, "blocks: another half-year is another block; a refused document is left out of the corpus")
    return res


def _d2_spec() -> list:
    """Four short sell TP cycles, X (its highest knee opens in a no-tick hour: never seen), Y (a dip of k), Z (every live sample off the ladder because the sample that sets the scale is a no-tick hour)."""
    pv = [dict(side="sell", o=3600 * (1 + 2 * j) + 600, cl=3600 * (1 + 2 * j) + 600 + 5400, levels=1, profit=2.5) for j in range(4)]
    return pv + [dict(side="buy", o=3600 * 50 + 1800, cl=3600 * 61 + 1800, ks={50: 1, 52: 2, 60: 3}, none={60}, levels=3, profit=5.0),
                 dict(side="buy", o=3600 * 70 + 1800, cl=3600 * 78 + 1800, ks={70: 1, 72: 3, 75: 2}, levels=3, profit=5.0),
                 dict(side="buy", o=3600 * 90 + 1800, cl=3600 * 95 + 1800, ks={90: 1, 94: 2}, bad={90, 91, 92, 93}, none={94}, levels=2, profit=5.0)]


def _t_doc2(check, near) -> None:
    g = dict((s, T.ladder_of_cfg(_CFG, s)) for s in T.SIDES)
    res = analyse_document(_mk_doc(_d2_spec(), 200), g, min_pv_n=3)
    check((res["samples"], res["snapped"], res["unsnapped"], res["unseen"], res["lost_cycles"], res["dips"]) == (26, 22, 4, 2, 1, 3),
          "second document: 26 samples (4 + X 10 + Y 8 + Z 4), 22 snapped, X and Z each leave one knee never seen (unseen 2), Z is a lost cycle (every live sample off the ladder), Y dips three times: %r" % ((res["samples"], res["snapped"], res["unsnapped"], res["unseen"], res["lost_cycles"], res["dips"]),))
    check(not res["valid"]["ok"] and any("snapped share" in x for x in res["valid"]["reasons"]), "second document: refused by the t610 gate on the snapped share (22 of 26): %r" % (res["valid"],))
    got = [(e[0], e[1], e[2], e[3], (e[4] - _EP0) / _H, e[5]) for e in res["events"]]
    exp = [(4, 2, (52 - 50.5) / 24, (53 - 50.5) / 24, 53, 0), (5, 2, (72 - 70.5) / 24, (73 - 70.5) / 24, 73, 0), (5, 3, (72 - 70.5) / 24, (73 - 70.5) / 24, 73, 0)]
    check(len(got) == 3 and all(a[0] == b[0] and a[1] == b[1] and near(a[2], b[2], 1e-9) and near(a[3], b[3], 1e-9) and near(a[4], b[4], 1e-9) and a[5] == b[5] for a, b in zip(got, exp)),
          "second document: X opens knee 2 once, Y's jump to knee 3 is two events, the dip and the return open nothing, Z has no event: got %r want %r" % (got, exp))
    cy = res["cycles"]
    check([(c["ns"], c["nu"], c["km"], c["K"]) for c in cy[4:]] == [(10, 0, 2, 3), (8, 0, 3, 3), (4, 4, 1, 2)], "second document: per-cycle samples, unsnapped, highest knee seen, final levels: %r" % ([(c["ns"], c["nu"], c["km"], c["K"]) for c in cy[4:]],))
    # breaches of the take: five non-00 hour ends with the floating far above the take refuse the document; the same at hour-ends labelled 00 do not count; a floating 1 pip over the take is no breach (tolerance 2 pips)
    def with_fl(hours, val):
        sp = _d1_spec()
        sp[5] = dict(sp[5], fl=dict((h, val) for h in hours))
        return analyse_document(_mk_doc(sp), g, min_pv_n=3)
    rb = with_fl((100, 101, 102, 103, 104), 100.0)
    check(rb["breach"] == 5 and not rb["valid"]["ok"] and any("breaches" in x for x in rb["valid"]["reasons"]), "breaches: five hour ends 17 pips above the take refuse the document (0.2 percent of the samples): %r %r" % (rb["breach"], rb["valid"]))
    r00 = with_fl((119, 143, 167, 191, 215), 100.0)
    check(r00["breach"] == 0 and r00["valid"]["ok"], "breaches: the same at hour-ends labelled 00 (the daily trade-closed window) do not count: %r" % (r00["breach"],))
    rt = with_fl((100, 101, 102, 103, 104), 48.0)
    check(rt["breach"] == 0 and rt["valid"]["ok"], "breaches: 1 pip above the take is within the 2-pip tolerance")


def _pop_block(hy: tuple, name: str, sym: str = "AAA", era: str = "early", extra=None) -> dict:
    """Ten knee-5 openings: 4 under 6 h (no hang), 3 at 2 days (1 hang), 3 at 5 days (2 hang); a hang cycle lives 100 days, a normal one closes one day after its opening."""
    cyc = [(1.1, True, [(5, 0.1)]) for _ in range(4)] + [(100.0, True, [(5, 2.0)])] + [(3.0, True, [(5, 2.0)]) for _ in range(2)] + [(100.0, True, [(5, 5.0)]) for _ in range(2)] + [(6.0, True, [(5, 5.0)])]
    return _mini(name, sym, era, hy, cyc + list(extra or []))


def _t_stats(check, near) -> None:
    hys = [(2011, 1), (2011, 2), (2012, 1), (2012, 2), (2013, 1), (2013, 2)]
    # knee 6 in two blocks only (thin), knee 7 in five blocks (not thin), knee 8 in four (thin): three events each, bucket 6-24h
    docs = []
    for j, hy in enumerate(hys):
        ex = []
        if j < 2:
            ex += [(1.0, True, [(6, 0.5)])] * 3
        if j < 5:
            ex += [(1.0, True, [(7, 0.5)])] * 3
        if j < 4:
            ex += [(1.0, True, [(8, 0.5)])] * 3
        docs.append(_pop_block(hy, "p%d" % j, extra=ex))
    C = Corpus(docs)
    out = outcomes(C, "spec")
    tab = cell_table(C, out, 90, "ahi")
    k5 = tab["knee"][3]
    check(k5["num"] == 18 and k5["den"] == 60 and near(k5["p"], 0.3) and k5["blocks"] == 6, "cell_table: the knee-5 row, 6 identical blocks of 10 openings, 3 hangs each: %r" % (k5,))
    c0, c2, c3 = tab["rows"][3][0], tab["rows"][3][2], tab["rows"][3][3]
    check((c0["num"], c0["den"], c2["num"], c2["den"], c3["num"], c3["den"]) == (0, 24, 6, 18, 12, 18) and tab["rows"][3][1]["den"] == 0 and tab["rows"][3][1]["p"] is None and tab["rows"][3][1]["diff"] is None,
          "cell_table: cell counts by hand (<6h 0 of 24, 1-3d 6 of 18, 3-7d 12 of 18); an empty cell has no probability")
    check(near(c3["p"], 2 / 3.0) and near(c3["pk"], 0.3) and near(c3["lift"], (2 / 3.0) / 0.3) and near(c3["diff"], 2 / 3.0 - 0.3) and near(c0["lift"], 0.0) and near(c0["diff"], -0.3) and near(c2["lift"], (1 / 3.0) / 0.3),
          "cell_table: P(cell), P(knee), lift = P(cell) / P(knee), difference = P(cell) - P(knee): %r" % (c3,))
    check(near(c3["lo"], c3["diff"], 1e-12) and near(c3["hi"], c3["diff"], 1e-12) and near(c0["lo"], -0.3, 1e-12) and not c3["thin"] and c3["blocks"] == 6,
          "cell_table: six identical blocks give a degenerate interval equal to the point difference: %r" % (c3,))
    t6, t7, t8 = tab["rows"][4][1], tab["rows"][5][1], tab["rows"][6][1]
    check(t6["blocks"] == 2 and t6["thin"] and t7["blocks"] == 5 and not t7["thin"] and t8["blocks"] == 4 and t8["thin"], "thin = fewer than 5 blocks: a cell in 5 blocks is fine, in 4 or 2 it is thin: %r %r %r" % (t6["blocks"], t7["blocks"], t8["blocks"]))
    c7t = cell_table(C, out, "c7", "ahi")
    check((c7t["rows"][3][0]["num"], c7t["rows"][3][0]["den"], c7t["rows"][3][2]["num"], c7t["rows"][3][3]["num"], c7t["knee"][3]["num"], c7t["knee"][3]["den"]) == (24, 24, 12, 6, 42, 60), "cell_table for closes-within-7d by hand (normal arrivals 4 + 2 + 1 per block)")
    edge = Corpus([_mini("e", "AAA", "early", (2011, 1), [(5.0, True, [(5, 1.01)])])])       # age_hi 1.01 d is bucket 1-3d, age_lo = 1.01 d - 1 h = 0.968 d is bucket 6-24h
    check(list(count_table(edge, "ahi")[3]) == [0, 0, 1, 0, 0, 0] and list(count_table(edge, "alo")[3]) == [0, 1, 0, 0, 0, 0], "count_table reads the age column it is told to (age_hi: 1-3d, age_lo: 6-24h): %r %r" % (list(count_table(edge, "ahi")[3]), list(count_table(edge, "alo")[3])))
    te = cell_table(edge, outcomes(edge, "spec"), 90, "alo")
    check(te["rows"][3][1]["den"] == 1 and te["rows"][3][2]["den"] == 0, "cell_table reads the age column it is told to: the opening is in the 6-24h cell on age_lo")
    und = Corpus([_mini("u", "AAA", "early", (2011, 1), [(100.0, True, [(5, 5.0)]), (10.0, False, [(5, 5.0)])])])
    tu = cell_table(und, outcomes(und, "spec"), 90, "ahi")
    check(tu["rows"][3][3]["den"] == 1 and tu["rows"][3][3]["num"] == 1 and tu["knee"][3]["den"] == 1, "cell_table: an opening whose cycle is open and young (hang90 undecided) is no part of the cell: %r" % (tu["rows"][3][3],))
    cnt = count_table(C, "ahi")
    check(int(cnt[3].sum()) == 60 and list(cnt[3]) == [24, 0, 18, 18, 0, 0] and int(cnt[4].sum()) == 6 and int(cnt[4][1]) == 6, "count_table: ALL openings by knee row and age bucket: %r" % (list(cnt[3]),))
    # the bootstrap itself
    w = boot_weights(7)
    check(w.shape == (BOOT_R, 7) and np.all(w.sum(axis=1) == 7) and np.array_equal(w, boot_weights(7)) and np.array_equal(boot_weights(7, 50, 1), boot_weights(7, 50, 1)) and not np.array_equal(boot_weights(7, 50, 1), boot_weights(7, 50, 2)),
          "boot_weights: 2000 resamples of whole blocks, each row draws nb blocks, fixed seed gives the same weights, another seed other ones")
    rc = ratio_ci(np.array([0, 0, 1, 1]), np.array([1, 1, 0, 0]), np.array([1, 1, 1, 1]))
    check(rc["blocks"] == 2 and near(rc["point"], 0.5) and rc["lo"] == 0.0 and rc["hi"] == 1.0 and rc["num"] == 2 and rc["den"] == 4, "ratio_ci over two opposite blocks: the interval is [0, 1]: %r" % (rc,))
    rc = ratio_ci(np.array([0, 1]), np.array([1, 0]), np.array([1, 0]))
    check(rc["lo"] is None and rc["hi"] is None and near(rc["point"], 1.0) and rc["blocks"] == 1, "ratio_ci: a resample with no denominator in 25 percent of the draws gives no interval (fewer than 90 percent defined)")
    rc = ratio_ci(np.array([0, 1, 2, 3]), np.array([1, 1, 1, 0]), np.array([1, 1, 1, 0]))
    check(rc["lo"] is not None and rc["blocks"] == 3 and near(rc["point"], 1.0), "ratio_ci: one empty block of four leaves 99.6 percent of the resamples defined: the interval is printed")
    check(ratio_ci(np.array([], dtype=int), np.array([]), np.array([]))["point"] is None, "ratio_ci of nothing")
    z = ratio_ci(np.array([0]), np.array([0.0]), np.array([0.0]))
    check(z["point"] is None and z["lo"] is None and z["blocks"] == 0, "ratio_ci: a zero denominator has no point estimate and no interval: %r" % (z,))
    x = np.arange(0, 1001, dtype=float)
    lo, hi = boot_ci(x)
    check(near(float(lo), 25.0) and near(float(hi), 975.0), "boot_ci: the 2.5th and 97.5th percentiles: %r %r" % (lo, hi))
    x2 = x.copy()
    x2[:151] = np.nan
    lo, hi = boot_ci(x2)
    check(np.isnan(lo) and np.isnan(hi), "boot_ci: no interval when fewer than 90 percent of the values are defined (850 of 1001)")
    x3 = np.stack([x, x[::-1]], axis=1)
    lo3, hi3 = boot_ci(x3)
    check(lo3.shape == (2,) and near(float(lo3[0]), 25.0) and near(float(hi3[1]), 975.0), "boot_ci works along axis 0 of a table")
    # a cell table with unequal blocks has a proper interval that contains the point difference
    docs2 = [_pop_block(hy, "q%d" % j, extra=[(100.0, True, [(5, 5.0)])] * (j % 3)) for j, hy in enumerate(hys)]
    t2 = cell_table(Corpus(docs2), outcomes(Corpus(docs2), "spec"), 90, "ahi")
    r = t2["rows"][3][3]
    check(r["lo"] is not None and r["lo"] < r["hi"], "cell_table: unequal blocks give a real interval: %r" % (r,))
    check(_cells_bruteforce(docs2, r), "cell_table interval equals an independent brute-force bootstrap of the same resamples")
    # scored cells (item 5)
    kn = {"num": 5, "den": 100, "p": 0.05, "blocks": 9}
    mk = lambda den, lo, hi, thin=False: {"num": 1, "den": den, "p": 0.1, "pk": 0.05, "lift": 2.0, "diff": 0.05, "lo": lo, "hi": hi, "blocks": 9, "thin": thin}     # noqa: E731
    tab = {"knee": [dict(kn) for _ in range(NK)], "rows": [[None] * NBK for _ in range(NK)]}
    tab["rows"][0][0], tab["rows"][0][1], tab["rows"][0][2], tab["rows"][0][3], tab["rows"][0][4], tab["rows"][0][5] = mk(30, -0.1, 0.1), mk(29, -0.1, 0.1), mk(30, -0.1, 0.1, True), mk(30, 0.0, 0.1), mk(30, -0.1, 0.0), mk(30, 0.01, 0.1)
    tab["rows"][1][0], tab["rows"][1][1] = mk(50, None, None), mk(0, -0.1, 0.1)
    tab["knee"][2] = {"num": 0, "den": 100, "p": 0.0, "blocks": 9}
    tab["rows"][2][0] = mk(40, -0.1, 0.1)
    tab["knee"][3] = {"num": 100, "den": 100, "p": 1.0, "blocks": 9}
    tab["rows"][3][0] = mk(40, -0.1, 0.1)
    sc = scored_cells(tab)
    check(sc == {"scored": 4, "zero": 3, "degenerate": 2, "total": 9}, "scored_cells: 30 decided openings count, 29 do not; a thin cell and an undefined interval do not; 0 on either end of the interval is 'contains zero'; an all-hang or no-hang knee row is degenerate: %r" % (sc,))


def _cells_bruteforce(docs: list, row: dict) -> bool:
    """An independent bootstrap of the knee-5, 3-7 day cell of hang90 over the blocks of `docs` (one block per document): the same multinomial weights, plain Python loops."""
    C = Corpus(docs)
    out = outcomes(C, "spec")
    v, d = out["ev"][90]
    nb = len(docs)
    blk = C.event_cols("blk")
    ub = sorted(set(blk.tolist()))
    kn, bk = knee_row(C.ev["n"]), bucket_of(C.ev["ahi"])
    per = []
    for b in ub:
        m = blk == b
        cn = sum(1 for i in np.flatnonzero(m) if d[i] and kn[i] == 3 and bk[i] == 3 and v[i])
        cd = sum(1 for i in np.flatnonzero(m) if d[i] and kn[i] == 3 and bk[i] == 3)
        kn_n = sum(1 for i in np.flatnonzero(m) if d[i] and kn[i] == 3 and v[i])
        kn_d = sum(1 for i in np.flatnonzero(m) if d[i] and kn[i] == 3)
        per.append((cn, cd, kn_n, kn_d))
    W = boot_weights(nb)
    vals = []
    for wr in W:
        cn, cd, a, b = (sum(wr[j] * per[j][q] for j in range(nb)) for q in range(4))
        vals.append(cn / cd - a / b if cd > 0 and b > 0 else float("nan"))
    lo, hi = np.nanpercentile(vals, [2.5, 97.5])
    return abs(lo - row["lo"]) < 1e-12 and abs(hi - row["hi"]) < 1e-12


def _grp(name, sym, era, hy, top_h, top_n, rest_h, rest_n, knee=5, top_age=4.0, extra=()):
    """One document with `top_n` knee openings aged `top_age` days (top_h of them hangs) and `rest_n` aged 1 day (rest_h hangs), all at `knee`; a hang cycle lives 100 days, a normal one 1 day after the opening."""
    cyc = [((100.0 if i < top_h else top_age + 1.0), True, [(knee, top_age)]) for i in range(top_n)] + [((100.0 if i < rest_h else 2.0), True, [(knee, 1.0)]) for i in range(rest_n)]
    return _mini(name, sym, era, hy, cyc + list(extra))


def _t_groups(check, near) -> None:
    docs = [_grp("a1", "AAA", "early", (2011, 1), 6, 12, 3, 30, extra=[(1.2, True, [(4, 9.0)]), (10.0, False, [(5, 5.0)])]),                    # top 6/12 hang (one event at exactly 3.0 d is added below), rest 3/30
            _grp("a2", "AAA", "mid", (2015, 1), 0, 10, 5, 10),                                                      # top 0/10, rest 5/10, boundary: exactly 10 and 10
            _grp("b1", "BBB", "early", (2011, 1), 5, 9, 5, 20),                                                      # top 9 decided: not enough
            _grp("b2", "BBB", "mid", (2015, 1), 5, 10, 5, 9),                                                        # rest 9: not enough
            _grp("c1", "CCC", "early", (2011, 1), 1, 10, 1, 10),
            _grp("e1", "EEE", "early", (2011, 1), 8, 12, 2, 12)]                                                    # top 8/12, rest 2/12: positive                                                     # a tie: 1/10 and 1/10
    docs[0]["cycles"].append({"i": 99, "s": 1, "o": 2e9, "cl": 2e9 + 100 * DAY, "c": 1, "r": "tp", "K": 15, "L": 100.0, "hy": [2011, 1], "ns": 5, "nu": 0, "km": 5})
    docs[0]["events"].append([len(docs[0]["cycles"]) - 1, 5, 3.0 - 1 / 24.0, 3.0, 2e9 + 3.0 * DAY, 0])             # an opening at EXACTLY 3.0 days, a hang: belongs to the top group
    C = Corpus(docs)
    out = outcomes(C, "spec")
    sg = sign_cells(C, out, 3.0, (5,), 10)
    rows = dict(((r["sym"], r["era"]), r) for r in sg["rows"])
    a1, a2 = rows[("AAA", "early")], rows[("AAA", "mid")]
    check((a1["top_num"], a1["top_den"], a1["all_num"], a1["all_den"]) == (7, 13, 10, 43) and a1["sign"] == 1 and a1["enough"],
          "sign_cells: AAA early, top (age >= 3 d, the opening at exactly 3.0 d included) 7 hangs of 13, the knee 10 of 43 (the knee-4 opening is not in the knee-5 cell): %r" % (a1,))
    check(a2["sign"] == -1 and a2["enough"] and (a2["top_num"], a2["top_den"], a2["all_num"], a2["all_den"]) == (0, 10, 5, 20), "sign_cells: exactly 10 and 10 decided openings is enough; top 0 of 10 against the knee 5 of 20 is negative: %r" % (a2,))
    check(not rows[("BBB", "early")]["enough"] and rows[("BBB", "early")]["sign"] is None and not rows[("BBB", "mid")]["enough"], "sign_cells: 9 decided openings in the top group, or 9 in the rest, is not enough")
    check(rows[("CCC", "early")]["enough"] and rows[("CCC", "early")]["sign"] == 0, "sign_cells: a tie is a cell with no sign")
    check((sg["cells"], sg["pos"], sg["neg"], sg["zero"], sg["major"], sg["sign"]) == (4, 2, 1, 1, 2, "+"), "sign_cells totals: 4 cells, two positive, one negative, one tie, majority 2, sign '+': %r" % ({k: v for k, v in sg.items() if k != 'rows'},))
    sg2 = sign_cells(C, out, 3.0, (4, 5), 10)
    check(sg2["cells"] == 4 and len(sg2["rows"]) == len(C.syms) * len(C.eras) * 2 and len(sg["rows"]) == len(C.syms) * len(C.eras), "sign_cells: one row per (pair, era, knee) of the requested knees; the knee-4 cell is not enough")
    check(sign_cells(C, out, 4.5, (5,), 10)["cells"] == 0 and sign_cells(C, out, 3.0, (5,), 11)["cells"] == 2, "sign_cells: a higher edge empties the top groups; a minimum of 11 drops the cells with exactly 10 openings")
    lk = lift_knees(C, out, 3.0, (5, 4))
    # by hand over all six documents, knee 5, decided openings: top (age >= 3 d) = 13 + 10 + 9 + 10 + 10 + 12, hangs 7 + 0 + 5 + 5 + 1 + 8; all = 43 + 20 + 29 + 19 + 20 + 24, hangs 10 + 5 + 10 + 10 + 2 + 10
    check(lk[0]["knee"] == 5 and (lk[0]["top_num"], lk[0]["top_den"], lk[0]["all_num"], lk[0]["all_den"]) == (26, 64, 47, 155), "lift_knees by hand: top 26 of 64, all 47 of 155: %r" % (lk[0],))
    check(lk[1]["knee"] == 4 and (lk[1]["top_num"], lk[1]["top_den"], lk[1]["all_num"], lk[1]["all_den"]) == (0, 1, 0, 1), "lift_knees: the knee-4 opening aged 9 days is in the top group of knee 4")
    # split_stat: indirect standardisation, one group, one knee
    only = Corpus([_grp("s1", "AAA", "early", (2011, 1), 6, 12, 3, 30, top_age=3.0)])
    st = split_stat(only, outcomes(only, "spec"), np.ones(len(only.ev["n"]), dtype=bool), (5,), 3.0)
    exp = 12 * 9 / 42.0
    check(st["n_top"] == 12 and st["obs"] == 6 and near(st["exp"], exp) and near(st["rate"], 0.5) and near(st["rate_exp"], exp / 12) and near(st["diff"], (6 - exp) / 12) and st["lo"] == st["hi"] and near(st["lo"], st["diff"], 1e-12) and st["blocks"] == 1,
          "split_stat, one knee: observed 6 of 12, expected 12 x 9/42, difference per top opening, one block gives a degenerate interval: %r" % (st,))
    two = Corpus([_grp("s1", "AAA", "early", (2011, 1), 6, 12, 3, 30, top_age=3.0), _grp("s2", "AAA", "early", (2011, 1), 5, 10, 0, 10, knee=6, top_age=3.0)])
    st = split_stat(two, outcomes(two, "spec"), np.ones(len(two.ev["n"]), dtype=bool), (5, 6), 3.0)
    exp = 12 * 9 / 42.0 + 10 * 5 / 20.0
    check(st["n_top"] == 22 and st["obs"] == 11 and near(st["exp"], exp) and near(st["diff"], (11 - exp) / 22), "split_stat standardises PER KNEE (each knee's own rate), not over the pooled knees: %r" % (st,))
    sc = collect_score_inputs(C, "spec", "ahi")
    check(sc["sg_cells"] == 4 and sc["sg_major"] == 2 and sc["sg_sign"] == "+" and [r["knee"] for r in sc["l2"]] == [6, 7, 8, 9, 10] and all(r["top_den"] == 0 for r in sc["l2"]),
          "collect_score_inputs: sign cells at knees 5-10 with the top = age >= 3 days and at least 10 openings, the lifts of knees 6-10: %r" % ({k: sc[k] for k in ("sg_cells", "sg_major", "sg_sign")},))
    dd = Corpus([_grp("d1", "DDD", "early", (2011, 1), 3, 10, 2, 10, top_age=3.0), _grp("d2", "DDD", "mid", (2015, 1), 3, 10, 2, 10, top_age=3.0)])
    check(collect_score_inputs(dd, "spec", "ahi")["sg_cells"] == 2 and collect_score_inputs(dd, "spec", "alo")["sg_cells"] == 0, "collect_score_inputs reads the age column it is told to (openings at exactly 3.0 d are old on age_hi, young on age_lo)")
    check(split_stat(only, outcomes(only, "spec"), np.zeros(len(only.ev["n"]), dtype=bool), (5,), 3.0)["n_top"] == 0 and split_stat(only, outcomes(only, "spec"), np.ones(len(only.ev["n"]), dtype=bool), (7,), 3.0)["rate"] is None,
          "split_stat: an empty group or a knee with no openings has no rate")
    st = split_stat(only, outcomes(only, "spec"), np.ones(len(only.ev["n"]), dtype=bool), (5,), 99.0)
    check(st["n_top"] == 0, "split_stat: no opening older than the edge: no top group")


def _x_corpus() -> Corpus:
    """Two pairs, two eras: the normal arrivals of knee 5 (the cycle closes a day later) sit at 0.5 d (AAA early), 2.0 d (BBB early), 4.0 d (AAA mid), 6.0 d (BBB mid); probes are hang cycles."""
    def norm(age, k=25):
        return [(age + 1.0, True, [(5, age)]) for _ in range(k)]
    return Corpus([_mini("ae", "AAA", "early", (2011, 1), norm(0.5) + [(100.0, True, [(5, 1.0)])]), _mini("be", "BBB", "early", (2011, 1), norm(2.0)),
                   _mini("am", "AAA", "mid", (2015, 1), norm(4.0) + [(100.0, True, [(5, 1.0)]), (100.0, True, [(5, 3.0)])]), _mini("bm", "BBB", "mid", (2015, 1), norm(6.0))])


def _t_rule(check, near) -> None:
    n = [5] * 8
    ages = [1.0, 2.0, 3.0, 4.0, 10.0, 20.0, 30.0, 40.0]
    nm = [True, True, True, True, False, False, False, False]
    thr = train_thresholds(n, ages, nm, 0.75, 4)
    check(near(thr[5], 3.25) and thr[6] is None and thr[2] is None and set(thr) == set(range(KNEE_LO, KNEE_HI + 1)), "train_thresholds: the 75th percentile (linear) of the NORMAL arrivals only: [1 2 3 4] -> 3.25: %r" % (thr[5],))
    check(near(train_thresholds(n, ages, nm, 0.5, 4)[5], 2.5) and train_thresholds(n, ages, nm, 0.75, 5)[5] is None and near(train_thresholds(n, ages, nm, 0.75, 4)[5], 3.25), "train_thresholds: the 50th percentile gives 2.5; fewer normal arrivals than the minimum gives no threshold (4 against 5)")
    thr = train_thresholds([16, 16, 15, 15], [1.0, 2.0, 3.0, 4.0], [True] * 4, 0.5, 4)
    check(near(thr[15], 2.5) and train_thresholds([5] * 4, [1.0] * 4, [True] * 4, 0.75)[5] is None, "train_thresholds: knees above 15 are folded into 15; the default minimum is 20 normal arrivals")
    check(MIN_TRAIN == 20 and RULE_Q == 0.75 and RULE_N0 == 5 and RULE_Q_SENS == 0.5 and RULE_N0_SENS == (6, 8), "the rule's constants of the task: q 0.75 (0.5), n0 5 (6, 8), at least 20 normal arrivals")
    thr = {5: 3.25, 6: None, 15: 1.0}
    fl = apply_rule([4, 5, 5, 6, 15, 16], [9.0, 2.9, 3.25, 9.0, 1.0, 9.0], thr, 5)
    check(list(fl) == [False, False, True, False, True, True], "apply_rule: knee >= n0 AND age >= A_n (equal flags), a knee with no A_n is never flagged, knee 16 uses the folded knee 15: %r" % (list(fl),))
    check(list(apply_rule([5, 6], [9.0, 9.0], {5: 1.0, 6: 1.0}, 6)) == [False, True], "apply_rule: n0 is a lower bound on the knee")
    C = _x_corpus()
    out = outcomes(C, "spec")
    ev_era = C.event_cols("era")
    flag, thr_by = cross_flags(C, out, 0.75, 5, "pooled")
    check(near(thr_by["early"][5], 6.0) and near(thr_by["mid"][5], 2.0) and thr_by["early"][6] is None, "cross_flags: the thresholds for the EARLY test era come from the MID era only (6.0) and vice versa (2.0): %r %r" % (thr_by["early"][5], thr_by["mid"][5]))
    check(int(flag[ev_era == 0].sum()) == 0 and int(flag[ev_era == 1].sum()) == 51, "cross_flags: no early opening is flagged (mid-trained 6.0), 51 of 52 mid openings are (early-trained 2.0; the probe at 1.0 d is not): %d %d" % (int(flag[ev_era == 0].sum()), int(flag[ev_era == 1].sum())))
    flag_p, thr_p = cross_flags(C, out, 0.75, 5, "pair")
    check(near(thr_p[("mid", "AAA")][5], 0.5) and near(thr_p[("mid", "BBB")][5], 2.0) and near(thr_p[("early", "AAA")][5], 4.0) and near(thr_p[("early", "BBB")][5], 6.0), "cross_flags(pair): each pair's thresholds come from the same pair's other era: %r" % (thr_p,))
    check(int(flag_p[ev_era == 0].sum()) == 0 and int(flag_p[ev_era == 1].sum()) == 52, "cross_flags(pair): the probe of AAA mid at 1.0 d IS flagged by AAA's own early threshold 0.5 (52 flags): %d" % int(flag_p[ev_era == 1].sum()))
    fq, _ = cross_flags(C, out, 0.5, 5, "pooled")
    check(int(fq[ev_era == 1].sum()) == 51 and near(cross_flags(C, out, 0.5, 5, "pooled")[1]["mid"][5], 1.25), "cross_flags with q = 0.5: the median of 25 x 0.5 and 25 x 2.0 is 1.25")
    check(int(cross_flags(C, out, 0.75, 6, "pooled")[0].sum()) == 0, "cross_flags: n0 = 6 flags nothing (every opening is at knee 5)")
    pf = plain_flags(C, 5, 3.0)
    check(int(pf.sum()) == 51 and int(pf[ev_era == 0].sum()) == 0 and int(plain_flags(C, 6, 3.0).sum()) == 0 and int(plain_flags(C, 5, 4.0).sum()) == 50, "plain_flags: knee 5 or more AND age >= 3 days (3.0 included): 51 mid openings; 4.0 days: 50")
    allc, alle = np.ones(len(C.cy["doc"]), dtype=bool), np.ones(len(C.ev["n"]), dtype=bool)
    m = rule_metrics(C, out, flag, alle, allc, 5)
    check((m["open_total"], m["open_flag"], m["cyc_flag"], m["cyc_all"], m["prec_num"], m["prec_den"], m["rec90_num"], m["rec90_den"]) == (103, 51, 51, 103, 1, 51, 1, 3),
          "rule_metrics on the cross-era flags: 103 openings at knee >= 5, 51 flagged, 51 flagged cycles, precision 1 of 51 (only the probe at 3.0 d is a hang), recall 1 of the 3 hang cycles: %r" % ({k: v for k, v in m.items() if not k.startswith('_')},))
    s = collect_score_inputs(C, "spec", "ahi")
    check((s["open_total"], s["open_flag"], s["rec_num"], s["rec_den"], s["prec_num"], s["prec_den"]) == (103, 51, 1, 3, 1, 51) and s["sg_cells"] == 0, "collect_score_inputs feeds the scorer with the cross-era rule at q = 0.75, n0 = 5: %r" % ({k: s[k] for k in ("open_total", "open_flag", "rec_num", "rec_den", "prec_num", "prec_den")},))
    mm = rule_metrics(C, out, flag, ev_era == 1, C.cy["era"] == 1, 5)
    check((mm["open_total"], mm["open_flag"], mm["cyc_all"], mm["rec90_den"], mm["rec90_num"]) == (52, 51, 52, 2, 1), "rule_metrics restricted to the test era (openings AND cycles of that era)")
    # a hand-made flagged set: 11 cycles, 7 flagged openings
    cyc = [(400.0, True, [(5, 1.0), (6, 2.0), (7, 3.0)]), (100.0, True, [(5, 4.0)]), (100.0, True, [(5, 2.0)]), (100.0, True, [(5, 9.0)]), (6.0, True, [(5, 6.0)]), (4.0, True, [(6, 3.0)]), (3.0, True, [(5, 2.0)]),
           (3.0, True, [(4, 2.0)]), (3.0, True, []), (100.0, True, []), (2.0, True, [(5, 0.5)]), (10.0, False, [(5, 2.5)])]
    H = Corpus([_mini("h", "AAA", "early", (2011, 1), cyc)])
    oh = outcomes(H, "spec")
    fl = np.zeros(len(H.ev["n"]), dtype=bool)
    fl[[0, 1, 2, 3, 4, 6, 7, 11]] = True
    m = rule_metrics(H, oh, fl, np.ones(len(fl), dtype=bool), np.ones(len(H.cy["doc"]), dtype=bool), 5)
    check((m["open_total"], m["open_flag"], m["cyc_flag"], m["cyc_all"]) == (11, 8, 6, 12) and (m["prec_num"], m["prec_den"]) == (3, 5) and (m["open_prec_num"], m["open_prec_den"]) == (5, 7),
          "rule_metrics by hand: 11 openings at knee >= 5, 8 flagged in 6 cycles, precision 3 of the 5 flagged cycles with a decided hang90 (the open young cycle is undecided; 5 of 7 openings): %r" % ({k: v for k, v in m.items() if not k.startswith('_')},))
    check((m["rec90_num"], m["rec90_den"], m["rec90_reach_den"], m["rec180_num"], m["rec180_den"], m["rec365_num"], m["rec365_den"]) == (3, 5, 4, 1, 1, 1, 1) and near(m["med_age"], 2.75),
          "rule_metrics by hand: recall 3 of 5 hang90 cycles (4 of them reach knee 5; the hang with no opening is in the denominator), hang180 / hang365 recall 1 of 1, median age at the first flagged opening 2.75 (1.0 4.0 2.0 6.0 3.0 2.5; the mean is 3.08): %r" % (m,))
    ci = rule_cis(H, oh, m, np.ones(len(H.cy["doc"]), dtype=bool))
    check(near(ci["prec"]["point"], 0.6) and near(ci["rec90"]["point"], 0.6) and ci["prec"]["lo"] == ci["prec"]["hi"] and ci["prec"]["blocks"] == 1, "rule_cis: precision 3/5 and recall 3/5 with a one-block degenerate interval")
    cm4 = np.zeros(len(H.cy["doc"]), dtype=bool)
    cm4[:4] = True
    m4 = rule_metrics(H, oh, fl, np.ones(len(fl), dtype=bool), cm4, 5)
    check((m4["cyc_flag"], m4["cyc_all"], m4["rec90_num"], m4["rec90_den"]) == (3, 4, 3, 4), "rule_metrics: a flagged cycle outside the cycle mask is not counted (cycles 0-3 only: 3 flagged, recall 3 of 4): %r" % ({k: v for k, v in m4.items() if not k.startswith('_')},))
    H2 = Corpus([_mini("h2", "AAA", "early", (2011, 1), [(100.0, True, [(5, 1.0)]), (100.0, True, [(5, 2.0)]), (3.0, True, [(5, 1.5)]), (100.0, True, [(5, 3.0)]), (100.0, True, [(5, 4.0)]), (100.0, True, [(4, 2.0)])],
                       tape_end=1e9 + 2.5e6 + 90 * DAY)])
    f2 = np.array([True, False, True, True, False, False])
    one6 = np.ones(6, dtype=bool)
    ms = rule_metrics(H2, outcomes(H2, "spec"), f2, one6, one6, 5)
    mc = rule_metrics(H2, outcomes(H2, "cf"), f2, one6, one6, 5)
    check((ms["prec_num"], ms["prec_den"], ms["rec90_num"], ms["rec90_den"], ms["rec90_reach_den"]) == (2, 3, 2, 5, 4), "rule_metrics, builder's convention: 5 hang cycles (4 of them reach knee 5), the flagged hangs are 2, precision 2 of 3 flagged cycles: %r" % ({k: v for k, v in ms.items() if not k.startswith('_')},))
    check((mc["prec_num"], mc["prec_den"], mc["rec90_num"], mc["rec90_den"], mc["rec90_reach_den"]) == (1, 2, 1, 2, 2),
          "rule_metrics, complete follow-up: only the cycles with 90 days of tape past their open are decided - 2 hang cycles, 1 flagged, precision 1 of the 2 decided flagged cycles: %r" % ({k: v for k, v in mc.items() if not k.startswith('_')},))
    CF = Corpus([_mini("cf1", "AAA", "early", (2011, 1), [(1.5, True, [(5, 0.5)])] * 25), _mini("cf2", "AAA", "early", (2011, 2), [(10.0, True, [(5, 9.0)])] * 25, tape_end=1e9 + 15 * DAY),
                 _mini("cf3", "AAA", "mid", (2015, 1), [(5.0, True, [(5, 4.0)])] * 25)])
    ts, tc = cross_flags(CF, outcomes(CF, "spec"), 0.75, 5, "pooled")[1]["mid"][5], cross_flags(CF, outcomes(CF, "cf"), 0.75, 5, "pooled")[1]["mid"][5]
    check(near(ts, 9.0) and near(tc, 0.5), "cross_flags: under complete follow-up the normal arrivals are the DECIDED ones that closed in time (an arrival too near the tape end is left out): %r %r" % (ts, tc))
    hys6 = [(2011, 1), (2011, 2), (2012, 1), (2012, 2), (2013, 1), (2013, 2)]
    pq = [(100.0, True, [(5, 1.01)])] * 2 + [(2.5, True, [(5, 1.01)])] * 3 + [(100.0, True, [(5, 0.5)])] * 2 + [(1.6, True, [(5, 0.5)])] * 3
    PQ = Corpus([_mini("pq%d" % j, "AAA", "early", hy, pq) for j, hy in enumerate(hys6)])
    check(collect_score_inputs(PQ, "spec", "ahi")["b5_scored"] == 2 and collect_score_inputs(PQ, "spec", "alo")["b5_scored"] == 1,
          "collect_score_inputs: the interval table of item (5) is read on the age column it is told to (two cells on age_hi, the two groups share one cell on age_lo)")
    m0 = rule_metrics(H, oh, np.zeros(len(fl), dtype=bool), np.ones(len(fl), dtype=bool), np.ones(len(H.cy["doc"]), dtype=bool), 5)
    check(m0["cyc_flag"] == 0 and m0["med_age"] is None and m0["rec90_num"] == 0 and m0["prec_den"] == 0, "rule_metrics: nothing flagged -> no flagged cycle, no median age, no precision denominator")


def _t_score(check, near) -> None:
    full = {"sg_cells": 10, "sg_major": 7, "sg_sign": "+", "l2": [{"knee": 6, "top_num": 2, "top_den": 10, "all_num": 1, "all_den": 10}], "open_total": 100, "open_flag": 15, "rec_num": 6, "rec_den": 10,
            "prec_num": 7, "prec_den": 20, "b5_scored": 10, "b5_zero": 5}
    line = lambda s, i: score_predictions(s)[i - 1][:4]          # noqa: E731
    check(all(line(full, i) == "HIT " for i in range(1, 6)), "scorer: every item sits exactly on its limit and HITs (70 percent, 2 times, 15 percent, 60 percent, 35 percent, half): %r" % ([x[:30] for x in score_predictions(full)],))
    check(line(dict(full, sg_major=8), 1) == "MISS" and line(dict(full, sg_major=6), 1) == "HIT ", "scorer (1): 80 percent of the cells agreeing is a MISS, 60 percent a HIT")
    l2 = lambda tn: dict(full, l2=[{"knee": 6, "top_num": tn, "top_den": 10, "all_num": 1, "all_den": 10}])     # noqa: E731
    check(line(l2(3), 2) == "MISS" and line(l2(2), 2) == "HIT ", "scorer (2): a lift of 3 is a MISS, exactly 2 a HIT")
    two = dict(full, l2=[{"knee": 6, "top_num": 2, "top_den": 10, "all_num": 1, "all_den": 10}, {"knee": 7, "top_num": 5, "top_den": 10, "all_num": 1, "all_den": 10}])
    check(line(two, 2) == "MISS", "scorer (2): EVERY scored knee must stay at 2 times or less")
    thin = dict(full, l2=[{"knee": 6, "top_num": 2, "top_den": 10, "all_num": 1, "all_den": 10}, {"knee": 7, "top_num": 5, "top_den": 9, "all_num": 1, "all_den": 10}, {"knee": 8, "top_num": 3, "top_den": 10, "all_num": 0, "all_den": 10}])
    sc = score_predictions(thin)[1]
    check(sc.startswith("HIT ") and "not scored" in sc and "7,8" in sc, "scorer (2): a knee with 9 openings in the oldest bucket, or with no hang at all, is not scored (and said): %s" % sc)
    check(line(dict(full, l2=[{"knee": 6, "top_num": 5, "top_den": 9, "all_num": 1, "all_den": 10}]), 2) == "NONE", "scorer (2): no scored knee is NONE")
    check(line(dict(full, open_flag=16), 3) == "MISS" and line(dict(full, rec_num=7), 3) == "MISS" and line(dict(full, open_flag=14, rec_num=5), 3) == "HIT ", "scorer (3): both clauses are needed: flagged share at most 15 percent AND recall at most 60 percent")
    check(line(dict(full, prec_num=8), 4) == "MISS" and line(dict(full, prec_num=6), 4) == "HIT ", "scorer (4): precision 40 percent is a MISS, 30 percent a HIT")
    check(line(dict(full, b5_zero=4), 5) == "MISS" and line(dict(full, b5_zero=6), 5) == "HIT ", "scorer (5): zero inside in 4 of 10 cells is a MISS, in 6 of 10 a HIT")
    big = dict(full, sg_cells=100, sg_major=70, rec_den=100, rec_num=60, prec_den=100, prec_num=35, b5_scored=100, b5_zero=50)
    check(all(line(big, i) == "HIT " for i in range(1, 6)), "scorer at percent resolution: 70 of 100, 60 of 100, 35 of 100, 50 of 100 all HIT")
    check(line(dict(big, sg_major=71), 1) == "MISS" and line(dict(big, rec_num=61), 3) == "MISS" and line(dict(big, prec_num=36), 4) == "MISS" and line(dict(big, b5_zero=49), 5) == "MISS" and line(dict(big, open_flag=16), 3) == "MISS",
          "scorer at percent resolution: one step past each limit MISSes (71, 61, 36, 49 of 100 and a flagged share of 16)")
    check(decision_rule(dict(big, sg_major=71))[0] is True and decision_rule(dict(big, sg_major=70))[0] is False and decision_rule(dict(big, sg_major=71, rec_num=59))[0] is False and decision_rule(dict(big, sg_major=71, rec_num=60))[0] is True,
          "decision rule at percent resolution: 71 of 100 builds (70 does not), recall 60 of 100 builds (59 does not)")
    none = score_predictions({})
    check(len(none) == 5 and all(x.startswith("NONE") for x in none), "scorer: no data is NONE, never a HIT")
    txt = score_predictions(full)
    check("sign + in 70.0%" in txt[0] and "x2.00" in txt[1] and "share 15.0%" in txt[2] and "recall 60.0%" in txt[2] and "precision 35.0%" in txt[3] and "in 50.0%" in txt[4], "the scorer prints the number beside the verdict: %r" % (txt,))
    b, text = decision_rule(full)
    check(b is False and "DO NOT BUILD" in text and "consistent sign NO" in text, "decision rule: exactly 70 percent of the cells agreeing is not a consistent sign: %s" % text)
    check(decision_rule(dict(full, sg_major=8))[0] is True and decision_rule(dict(full, sg_major=7))[0] is False, "decision rule: more than 70 percent of the cells must agree (80 builds with recall exactly 60 and share exactly 15; 70 does not)")
    check(decision_rule(dict(full, sg_major=8, rec_num=5))[0] is False and decision_rule(dict(full, sg_major=8, rec_num=6))[0] is True, "decision rule: recall of 60 percent or more (exactly 60 builds, 50 does not)")
    check(decision_rule(dict(full, sg_major=8, open_flag=16))[0] is False and decision_rule(dict(full, sg_major=8, open_flag=15))[0] is True, "decision rule: a flagged share of 15 percent or less (exactly 15 builds, 16 does not)")
    check(decision_rule({})[0] is None and "UNDECIDED" in decision_rule({})[1] and decision_rule(dict(full, sg_cells=0))[0] is None and decision_rule(dict(full, open_total=0))[0] is None and decision_rule(dict(full, rec_den=0))[0] is None,
          "decision rule: no data in any of the three is UNDECIDED")
    b, text = decision_rule(dict(full, sg_major=8))
    check("BUILD STEP 2" in text and "80.0%" in text and "60.0%" in text and "15.0%" in text, "decision rule prints the three numbers: %s" % text)


def _t_files(check, near) -> None:
    import contextlib
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        sd, cd = os.path.join(td, "static"), os.path.join(td, "cache")
        os.makedirs(sd)
        gz = os.path.join(sd, "SYN_f_00000000_2010-05-20_2014-12-01.json.gz")
        import gzip
        with gzip.open(gz, "wt", encoding="utf-8") as f:
            json.dump(_mk_doc(_d1_spec()), f)
        entry = {"path": gz, "file": os.path.basename(gz), "sym": "SYN", "arm": "f_00000000", "cls": "fresh", "era": "early", "window": "2010-05-20_2014-12-01", "key": "SYN_f_00000000_2010-05-20_2014-12-01"}
        calls = []
        cfg = dict(_CFG)
        hooks = {"read_doc": lambda p: calls.append(p) or T.read_doc(p), "cfg": lambda sym: dict(cfg), "min_pv_n": 3}
        r1 = doc_events(entry, cd, True, True, hooks)
        check(len(calls) == 1 and r1["valid"]["ok"] and r1["sym"] == "SYN" and r1["cls"] == "fresh" and r1["name"] == entry["key"] and len(r1["events"]) == 10 and os.path.exists(os.path.join(cd, entry["key"] + ".json")),
              "doc_events computes and writes logs/t611/<key>.json: %d calls" % len(calls))
        r2 = doc_events(entry, cd, True, True, hooks)
        check(len(calls) == 1 and r2["events"] == r1["events"] and r2["samples"] == r1["samples"], "doc_events: a second call is served from the cache, the document is not read again")
        r3 = doc_events(entry, cd, False, False, hooks)
        check(len(calls) == 2 and r3["events"] == r1["events"], "doc_events: use_cache False recomputes")
        old_fp = globals()["code_fingerprint"]
        try:
            globals()["code_fingerprint"] = lambda: "other-code"
            doc_events(entry, cd, True, True, hooks)
        finally:
            globals()["code_fingerprint"] = old_fp
        check(len(calls) == 3, "doc_events: a different code fingerprint (this script or t610 edited) is not served from the cache")
        doc_events(entry, cd, True, True, hooks)
        check(len(calls) == 4, "doc_events: back to the real fingerprint the cache written under the other one is not used")
        doc_events(entry, cd, True, True, hooks)
        check(len(calls) == 4, "doc_events: and the fresh cache is served")
        cfg["take_proffit_base_pips_sell"] = 24
        r4 = doc_events(entry, cd, True, True, hooks)
        check(len(calls) == 5, "doc_events: a changed champion take is a changed geometry fingerprint: the cache is not used")
        cfg["take_proffit_base_pips_sell"] = 25
        with gzip.open(gz, "wt", encoding="utf-8") as f:
            json.dump(dict(_mk_doc(_d1_spec()), window=["x", "y"]), f)
        n0 = len(calls)
        doc_events(entry, cd, True, True, hooks)
        check(len(calls) == n0 + 1, "doc_events: a changed source file (size or mtime) is not served from the cache")
        m0 = os.stat(gz).st_mtime_ns
        with gzip.open(gz, "wt", encoding="utf-8") as f:
            json.dump(dict(_mk_doc(_d1_spec()), window=[(i * 7919) % 10007 for i in range(400)]), f)
        os.utime(gz, ns=(m0, m0))
        n1 = len(calls)
        doc_events(entry, cd, True, True, hooks)
        check(os.stat(gz).st_mtime_ns == m0 and len(calls) == n1 + 1, "doc_events: a different size under the old mtime is recomputed")
        os.utime(gz, ns=(m0, m0))
        doc_events(entry, cd, True, True, hooks)
        check(len(calls) == n1 + 1, "doc_events: unchanged size and mtime are served from the cache")
        rb = doc_events(entry, cd, False, False, dict(hooks, cfg=lambda sym: (_ for _ in ()).throw(KeyError("no card"))))
        check(not rb["valid"]["ok"] and "champion config" in rb["valid"]["reasons"][0] and rb["events"] == [], "doc_events: a symbol with no champion card is refused with its reason, not a crash")
        lister = lambda **kw: ([entry, dict(entry, key="X_p06_00000000", arm="p06_00000000", cls="ceiling"), dict(entry, key="X_p15_00000000", arm="p15_00000000", cls="ceiling")], ["a note"])     # noqa: E731
        ents, notes = list_selection(("SYN",), ("early",), ("fresh",), lister=lister)
        check([e["cls"] for e in ents] == ["fresh"] and notes == ["a note"], "list_selection: the lister is asked for fresh AND ceiling together (the p15 re-runs are deduplicated against their parents); the entries are filtered to the requested classes")
        got = {}
        lst = lambda **kw: got.update(kw) or ([entry], [])     # noqa: E731
        list_selection(("SYN",), ("early",), ("ceiling",), 3, True, lister=lst)
        check(got["classes"] == ("fresh", "ceiling") and got["n_per"] == 3 and got["keep_dups"] is True and got["syms"] == ("SYN",) and got["eras"] == ("early",), "list_selection passes its arguments through: %r" % (got,))
        logs = []
        ents, results, notes = run(("SYN",), ("early",), ("fresh",), cache_dir=cd, hooks=hooks, lister=lambda **kw: ([entry], ["n"]), log=logs.append)
        check(len(results) == 1 and results[0]["valid"]["ok"] and "accepted" in logs[0] and notes == ["n"], "run: one document, accepted")
        boom = dict(hooks, read_doc=lambda p: (_ for _ in ()).throw(ValueError("boom")))
        _e, rb2, _n = run(("SYN",), ("early",), ("fresh",), cache_dir=os.path.join(td, "c3"), use_cache=False, hooks=boom, lister=lambda **kw: ([entry], []), log=logs.append)
        check(len(rb2) == 1 and not rb2[0]["valid"]["ok"] and rb2[0]["valid"]["reasons"][0].startswith("analysis failed: ValueError: boom") and "REFUSED" in logs[-1], "run: a document that cannot be analysed is REFUSED with its reason and the pass goes on")
        st = status(("SYN",), ("early",), ("fresh",), cache_dir=cd, log=logs.append, lister=lambda **kw: ([entry], []))
        check(st[("SYN", "fresh", "early")]["docs"] == 1 and st[("SYN", "fresh", "early")]["cached"] == 1, "status: one document, cached: %r" % (st,))
        st2 = status(("SYN",), ("early",), ("fresh",), cache_dir=os.path.join(td, "nowhere"), log=logs.append, lister=lambda **kw: ([entry], []))
        check(st2[("SYN", "fresh", "early")]["cached"] == 0, "status: nothing cached in an empty directory")
        # ---- the report on hand-made populations of both eras
        C = _x_corpus()
        res_list = [dict(r, cls="fresh") for r in (_mini("ae", "AAA", "early", (2011, 1), [(1.5, True, [(5, 0.5)])] * 25 + [(100.0, True, [(5, 1.0)])]), _mini("be", "BBB", "early", (2011, 1), [(3.0, True, [(5, 2.0)])] * 25),
                                                  _mini("am", "AAA", "mid", (2015, 1), [(5.0, True, [(5, 4.0)])] * 25 + [(100.0, True, [(5, 1.0)]), (100.0, True, [(5, 3.0)])]), _mini("bm", "BBB", "mid", (2015, 1), [(7.0, True, [(5, 6.0)])] * 25))]
        text = render([("fresh", res_list)], notes=["a note"], when="18.10.2026 12:00", argv_text="--run --syms SYN")
        check(text.splitlines()[1].startswith("ПРОИСХОЖДЕНИЕ: written 18.10.2026 12:00 (by date) by `python -X utf8 scripts/t611_signal.py --run --syms SYN` from 4 run documents (4 accepted"), "the report starts with the ПРОИСХОЖДЕНИЕ line")
        for must in ("0. DEFINITIONS USED", "UNVERIFIED (no owning task yet", "PART 1: class fresh (the MAIN corpus)", "1. CORPUS", "2. HOUR RESOLUTION", "3. THE KNEE-NUMBER-ONLY TABLE", "4. (KNEE x AGE BUCKET)", "4b. THE SAME on age_lo", "5. LIFT AND DIFFERENCE", "5b.", "6. BASE RATES", "7. SIGN CONSISTENCY",
                     "8. PER-PAIR AND PER-ERA SPLIT", "9. THE RULE", "10. THE FIVE PREDICTIONS OF predict_1018signal", "DECISION RULE of T-611", "11. TYPED CAVEATS", "ГРАНИЦА КОРПУСА", "SENSITIVITIES", "complete follow-up", "PLAIN variant",
                     "HIT ", "MISS", "NONE (1)", "block intervals", "A_n trained on the era other than early", "IN-SAMPLE", "note: a note", "P(hang90)", "P(closes within 7 d)", "knee 5"):
            check(must in text, "the report contains %r" % must)
        check(all(ord(ch) < 128 for ch in text.replace("ПРОИСХОЖДЕНИЕ", "").replace("ГРАНИЦА КОРПУСА", "")), "the report is ASCII apart from the two typed markers")
        check("доход" not in text, "the report prints no verdict-table phrase")
        check(text.count("ГРАНИЦА КОРПУСА") == 4 and text.count("PART ") == 1, "the report carries its four typed corpus limits")
        two = render([("fresh", res_list), ("ceiling", [])], when="x")
        check("PART 2: class ceiling (separate" in two and "no accepted document in this class" in two, "render: the ceiling class is a separate part")
        one_era = render([("fresh", res_list[:2])], when="x")
        check("needs both eras" in one_era, "the rule section says it needs both eras when the corpus has one")
        # the sensitivities of section 10 are computed under the convention they name
        def norm(age, k=25):
            return [(age + 1.0, True, [(5, age)]) for _ in range(k)]
        XT = Corpus([_mini("ae", "AAA", "early", (2011, 1), norm(0.5) + [(100.0, True, [(5, 1.0)])]), _mini("be", "BBB", "early", (2011, 1), norm(2.0)),
                     _mini("am", "AAA", "mid", (2015, 1), norm(4.0) + [(100.0, True, [(5, 1.0)]), (100.0, True, [(5, 3.0)])], tape_end=1e9 + 2.45e7 + 90 * DAY), _mini("bm", "BBB", "mid", (2015, 1), norm(6.0))])
        ls = lines_scorer(XT)
        i_cf = [i for i, x in enumerate(ls) if "complete follow-up" in x][0]
        prim4 = [x for x in ls[:i_cf] if "(4)" in x][0]
        cf4 = [x for x in ls[i_cf:] if "(4)" in x][0]
        check("precision 2.0%" in prim4 and "precision 0.0%" in cf4, "section 10: the complete-follow-up block is computed under complete follow-up (precision 1 of 51 against 0 of 50): %r %r" % (prim4[-40:], cf4[-40:]))
        Cdd = Corpus([_grp("d1", "DDD", "early", (2011, 1), 3, 10, 2, 10, top_age=3.0), _grp("d2", "DDD", "mid", (2015, 1), 3, 10, 2, 10, top_age=3.0)])
        ls = lines_scorer(Cdd)
        i_lo = [i for i, x in enumerate(ls) if "age_lo instead of age_hi" in x][0]
        check([x for x in ls[:i_lo] if "(1)" in x][0].lstrip().startswith("MISS") and ls[i_lo + 1].lstrip().startswith("NONE (1)"), "section 10: the age_lo block is computed on age_lo (the openings at exactly 3.0 d are old on age_hi and young on age_lo): %r" % (ls[i_lo + 1][:40],))
    a = build_parser().parse_args(["--run", "--syms", "A,B", "--classes", "fresh,ceiling", "--n-per", "8", "--write", "x.txt", "--keep-p15-dups", "--no-cache", "--cache-dir", "cc"])
    check(a.run and a.syms == "A,B" and a.classes == "fresh,ceiling" and a.n_per == 8 and a.write == "x.txt" and a.keep_p15_dups and a.no_cache and a.cache_dir == "cc" and a.eras == "early,mid", "the command line")
    try:
        main(["--classes", "roll"])
        check(False, "main refuses the roll class")
    except SystemExit:
        pass
    check(check_primary(os.path.join("no_such_dir", "x.json.gz"), log=lambda *_: None) == 2, "check_primary is skipped (2) when the document is absent")
    check(PRIMARY_FACTS[0][2] == 896 and PRIMARY_FACTS[1][2] == 321 and PRIMARY_FACTS[2][2] == 51 and PRIMARY_FACTS[3][2] == 1 and len(PRIMARY_STEPS) == 4, "the scout's four numbers are the identity targets")
    check(BOOT_R == 2000 and THIN_BLOCKS == 5 and MIN_SIGN_N == 10 and OLD_EDGE == 3.0 and HEADLINE_HANG == 90 and CLOSE_DAYS == 7.0 and HANGS == (30, 90, 180, 365), "the constants of the task: 2000 resamples, thin below 5 blocks, hang90 headline, 7-day close, hangs 30 / 90 / 180 / 365")
    check(SIGN_KNEES == (5, 6, 7, 8, 9, 10) and LIFT_KNEES == (6, 7, 8, 9, 10) and (KNEE_LO, KNEE_HI) == (2, 15) and MIN_LIFT_N == 10 and MIN_CELL_N == 30 and CI_MIN_VALID == 0.9 and BOOT_SEED == 611018 and SIGN_EDGES[0] == 3.0 and
          (S1_MAX_PCT, S2_MAX_X, S3_MAX_SHARE_PCT, S3_MAX_RECALL_PCT, S4_MAX_PREC_PCT) == (70, 2, 15, 60, 35), "the constants of the five predictions: knees 5-10 and 6-10, rows 2..15, seed, the limits 70 / 2 / 15 / 60 / 35")


def self_test() -> int:
    bad = []

    def check(cond, msg):
        if not cond:
            bad.append(msg)

    def near(a, b, tol=1e-6):
        return a is not None and abs(a - b) <= tol
    t0 = time.time()
    for fn in (_t_extract, _t_outcomes, _t_vector, _t_doc, _t_doc2, _t_stats, _t_groups, _t_rule, _t_score, _t_files):
        try:
            fn(check, near)
        except Exception as ex:                                 # noqa: BLE001 - a crash inside a test group is a failed check with its name, not an end of the run
            bad.append("%s crashed: %s: %s" % (fn.__name__, type(ex).__name__, str(ex)[:300]))
    if bad:
        for m in bad:
            print("  - " + m)
        print("t611_signal self-test FAILED: %d checks" % len(bad))
        return 1
    print("self-test t611_signal: OK (%.1f s: knee-opening extraction by hand incl. jumps, the first sample, the clip of age_lo, skipped and unsnapped hours, the running maximum; the 7-day and N-day boundaries of the outcomes in both conventions "
          "against t610; a synthetic run document with 10 hand-computed openings, cycle records, validity and blocks; (knee x age) cells with lift, difference, thin and a bootstrap checked against a brute-force one; sign cells, "
          "the lift of the oldest bucket and the standardised split by hand; the quantile rule trained on the OTHER era, per pair, precision and recall by hand; the scorer and the decision rule at every limit; the cache, "
          "run, status and the report)" % (time.time() - t0))
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--check-primary", action="store_true", help="the identity on EURCAD f_13b857df early (skipped with a note when the document is absent)")
    ap.add_argument("--run", action="store_true", help="analyse the selected documents (per-document results cached in logs/t611) and write the report")
    ap.add_argument("--status", action="store_true", help="how many of the selected documents are cached / refused")
    ap.add_argument("--syms", default="EURCAD,USDJPY,GBPCHF")
    ap.add_argument("--eras", default="early,mid")
    ap.add_argument("--classes", default="fresh", help="fresh (unselected f_<hex> candidates, the MAIN corpus), ceiling (p06..p15 arms, a separate part); fresh,ceiling gives both parts")
    ap.add_argument("--n-per", type=int, default=0, help="keep only the first N fresh candidates of a pair in the order of logs/t509/fresh_<SYM>.json (0 = every f_ document found)")
    ap.add_argument("--keep-p15-dups", action="store_true", help="keep the p15_<hex> re-runs whose f_<hex> parent is in the corpus (default: skipped, they are the same candidate again)")
    ap.add_argument("--no-cache", action="store_true", help="ignore logs/t611 and recompute")
    ap.add_argument("--cache-dir", default=CACHE_DIR)
    ap.add_argument("--write", default=None, help="write the report to this path")
    return ap


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    syms = tuple(x for x in a.syms.split(",") if x)
    eras = tuple(x for x in a.eras.split(",") if x)
    classes = tuple(x for x in a.classes.split(",") if x)
    for c in classes:
        if c not in ("fresh", "ceiling"):
            raise SystemExit("[T-611] class %r not supported (fresh, ceiling): the roll_static documents have overlapping windows and are no part of this study" % c)
    if a.self_test:
        return self_test()
    if a.check_primary:
        return check_primary()
    if a.status:
        status(syms, eras, classes, a.n_per, a.keep_p15_dups, a.cache_dir)
        return 0
    if a.run:
        _ents, results, notes = run(syms, eras, classes, a.n_per, a.keep_p15_dups, a.cache_dir, use_cache=not a.no_cache)
        parts = [(cls, [r for r in results if r["cls"] == cls]) for cls in ("fresh", "ceiling") if cls in classes]
        text = render(parts, notes, argv_text=" ".join(["--run", "--syms", a.syms, "--eras", a.eras, "--classes", a.classes] + (["--n-per", str(a.n_per)] if a.n_per else [])))
        if a.write:
            with io.open(a.write, "w", encoding="utf-8", newline="\n") as f:
                f.write(text + "\n")
            print("[T-611] report written: %s" % a.write)
        else:
            print(text)
        return 0
    build_parser().print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
