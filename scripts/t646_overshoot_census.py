# -*- coding: utf-8 -*-
"""T-646 accept (3): HOW MUCH OF THE LIVE LEGS' INCOME COMES FROM TAKES FILLED BEYOND THE TAKE LEVEL - zero engine, existing documents and tapes.

WHY. core_1103 (docs/tasks.yaml T-646): the engine fills a take at the FIRST tick past the level and the basket keeps the whole
overshoot. Verified for weekend gaps (ENGINE_PARITY.md, commit 95e77217), NOT for a mid-session data hole followed by a jump of
hundreds of pips (SNB 2015-01-15, the 2019-01-03 flash crash). This census says how much income rides on that assumption, per leg and
era, and whether it is concentrated on a few gap days. The predictions O1-O4 (predict_1103) were written before any number.

DOCUMENTS (one code vintage per era, the same ones T-629 / T-641 read):
  early 2010-05-20..2014-12-01 and mid 2015-01-20..2022-05-01: logs/t614_farm_pool/t629/<SYM>_noop_<window>.farm.json.gz (current tree);
  ours 2022-06-01..2026-07-15: the T215 robo champion CONTROL card run_catalog/T215_ROBO_<SYM>__p*/control.json (t508 card_doc);
  validation: logs/t614_farm_pool/t641/NZDCHF_2010-05-20_2015-02-01.farm.json.gz (the SNB day lies past the early end).
TAPES: the exact parquet each run read - history: the 'chosen' tick file of the document's .meta.json under D:/Nevod_tick_cache_duka_hist;
ours: the file under D:/Nevod_tick_cache whose .sha256 equals the card's tick_cache_sha256. Identity check: every closed basket's close
time must be a tick time of that tape to the nanosecond (printed per leg and era).

THE METHOD (stated, then validated in the report):
  * The engine closes a buy basket at the first tick whose BID is at or past its take level T, a sell basket at the first ASK at or past
    it (core_1103). So T lies between the close-side price of the previous tick and that of the close tick, and the overshoot o
    (pips past T) obeys 0 <= o <= J, J = the favourable move of the close-side price from the previous tick to the close tick. J is EXACT
    from the tape and is the upper bound of the overshoot; when several ticks share the close time stamp the largest J among them is used.
  * T itself is not stored. The basket's money per pip at the close, A, comes from the document: the side's hour-close margin of the last
    full hour bar before the close (the basket was open at that bar's end), A = margin * leverage * pip / price (price = the close-side
    price at that bar's end for a USD-quoted pair - exact, A = lots * contract * pip; the close price otherwise - exact for USDJPY, the base
    currency's USD rate assumed constant over that last hour for a cross). When the basket opened inside the closing hour it has no such
    bar: the median of its 20 nearest same-side same-knee neighbours (by close time) is used. A knee added inside the last hour would
    make the own A too small; the overshoot can then be overstated, never past J.
  * The booked pips-equivalent q = profit / A of the CLEAN baskets (J <= 0.5 pip: they filled at most half a pip past T) gives the nominal
    take of a basket of that side and knee count; q_nom = the median q of the 20 nearest clean same-side same-knee closes by close time.
    A deep basket with fewer than 3 clean same-knee peers borrows the clean peers of K +- 1, 2, 3 of its side (counted as q_wide).
    The overshoot ESTIMATE is o = clip(q - q_nom, 0, J) and its money M = A * o; the BOUND money is B = A * J.
    (Swap and commission enter q of both the basket and its peers; a deeper-than-usual swap moves q, which the clip to J keeps out of a
    non-gap basket.)
  * Money is the project's own: liquidation income and piggy floor by t629_side_burden.window_leg + t508_floor_levers._row_of (the
    t268 machine, mode tp). O4 is judged twice: (a) the floor recomputed with every basket's profit reduced by its overshoot money M,
    (b) whether a basket with o > 1 pip closes inside the hour where the floor binds (t641 binding_at).

    python -X utf8 scripts/t646_overshoot_census.py --collect                 # reads the 22 tapes once, one process, logs/t646/*.json
    python -X utf8 scripts/t646_overshoot_census.py --report --write [--stamp "`date`"]   # docs/reports/T646_overshoot_census.txt
    python -X utf8 scripts/t646_overshoot_census.py --self-test

table:ok - the tables are a census of existing documents (no farm arm card, scripts/verdict_table.py reads card metrics); every money
row prints its parts (take income, liquidation income, overshoot money) and the closed baskets (trades). leg:ok - no lever is judged:
the per-leg rows ARE the answer, there is no pooled verdict.
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import gzip
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

LIVE = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
ERAS = ("early", "mid", "ours")
HIST = {"early": ("2010-05-20", "2014-12-01"), "mid": ("2015-01-20", "2022-05-01")}
FARM = os.path.join(ROOT, "logs", "t614_farm_pool", "t629", "%s_noop_%s_%s.farm.json.gz")
VALID_DOC = os.path.join(ROOT, "logs", "t614_farm_pool", "t641", "NZDCHF_2010-05-20_2015-02-01.farm.json.gz")
HIST_TAPES = r"<DATA>\tick_cache_duka_hist"
OURS_TAPES = r"<DATA>\tick_cache"
OUT_DIR = os.path.join(ROOT, "logs", "t646")
REPORT = os.path.join(ROOT, "docs", "reports", "T646_overshoot_census.txt")
LEV = 500.0                    # both books of these documents: farm history runs and the robo realmoney flags (--account-leverage 500)
CLEAN_J = 0.5                  # pips: a basket whose J is at most this filled at most half a pip past its take
NEAR = 20                      # neighbours for the per-basket nominal take and money per pip
THRESH = (1.0, 5.0, 20.0)
TOPN = 10
YEAR = 365.25 * 86400.0

#: dates named from general market history (the agent's knowledge and scripts/t630_gap_farm.EVENTS / t510 NAMED), on the SERVER date
#: of the tape (EET, UTC+2/+3); descriptive only, never used to compute anything
EVENTS = {
    "2010-05-06": "US equity flash crash", "2010-05-07": "flash crash aftermath / euro crisis", "2011-03-11": "Tohoku earthquake",
    "2011-03-17": "yen spike after Tohoku", "2011-03-18": "G7 joint JPY intervention", "2011-08-04": "BoJ intervention, SNB cut",
    "2011-08-08": "US downgrade sell-off", "2011-09-06": "SNB EUR/CHF floor 1.20", "2011-10-31": "BoJ intervention",
    "2013-04-04": "BoJ QQE", "2014-10-31": "BoJ QQE expansion", "2015-01-15": "SNB floor removal", "2015-01-22": "ECB QE announced",
    "2015-05-08": "UK general election exit poll", "2015-08-24": "China devaluation, flash crash Monday", "2016-01-29": "BoJ negative rate",
    "2016-02-22": "Johnson backs Leave: GBP weekend gap", "2016-06-24": "Brexit referendum", "2016-06-27": "Brexit vote, the Monday after",
    "2016-10-07": "GBP flash crash", "2016-11-09": "US election night", "2018-02-05": "volatility spike", "2019-01-03": "JPY flash crash",
    "2019-12-13": "UK election exit poll", "2020-03-09": "COVID crash week, oil price war", "2020-03-16": "COVID crash week",
    "2020-03-19": "COVID crash week", "2022-09-22": "MoF JPY intervention", "2022-09-23": "UK mini-budget", "2022-09-26": "GBP mini-budget crash",
    "2022-10-21": "MoF JPY intervention", "2022-11-10": "US CPI surprise", "2022-12-20": "BoJ widens the YCC band", "2024-04-29": "MoF JPY intervention",
    "2024-05-01": "MoF JPY intervention after FOMC", "2024-08-05": "yen carry unwind", "2025-04-03": "US 'liberation day' tariffs",
    "2025-04-09": "US tariff pause", "2025-04-10": "US tariff pause (day after)",
    # added 03.11 after the first census print, each checked against the close minute printed beside it (server clock = UTC+2/+3)
    "2010-05-20": "euro-crisis risk-off day", "2010-05-21": "euro-crisis risk-off week", "2010-11-03": "FOMC QE2 (18:15 UTC)",
    "2011-03-09": "RBNZ emergency cut after the Christchurch quake (20:00 UTC)", "2011-03-13": "first reopen after the Tohoku earthquake",
    "2010-11-02": "RBA hike (03:30 UTC)", "2012-02-07": "RBA decision (03:30 UTC)", "2013-03-17": "Cyprus deposit-levy weekend",
    "2013-11-13": "BoE inflation report (10:30 London)", "2013-12-18": "FOMC taper (19:00 UTC)", "2014-01-22": "BoC dovish statement",
    "2014-03-19": "FOMC, Yellen 'six months' (18:00 UTC)", "2015-01-21": "BoC surprise cut", "2015-02-03": "RBA surprise cut (03:30 UTC)",
    "2015-07-15": "BoC cut", "2016-03-09": "RBNZ surprise cut (20:00 UTC)", "2016-05-03": "RBA cut (04:30 UTC)",
    "2016-08-04": "BoE cut and QE (12:00 London)", "2018-01-17": "BoC hike", "2018-05-30": "BoC decision", "2020-02-12": "RBNZ decision (01:00 UTC)",
    "2020-03-18": "COVID crash week", "2020-03-24": "COVID crash week", "2020-03-31": "COVID crash quarter end", "2022-07-13": "US CPI, BoC 100 bp hike",
    "2022-09-05": "Nord Stream halt weekend", "2022-09-13": "US CPI surprise", "2022-10-05": "RBNZ 50 bp (01:00 UTC)", "2022-10-13": "US CPI surprise",
    "2022-10-24": "Johnson leaves the Tory race: GBP weekend gap", "2022-11-23": "RBNZ 75 bp (01:00 UTC)", "2022-12-13": "US CPI soft",
    "2023-01-18": "BoJ keeps YCC", "2023-02-06": "BoJ governor pick reports: JPY weekend gap", "2023-02-14": "US CPI", "2023-04-05": "RBNZ 50 bp surprise (02:00 UTC)",
    "2023-06-22": "BoE 50 bp surprise (12:00 London)", "2023-07-28": "BoJ YCC tweak", "2023-11-14": "US CPI soft", "2024-06-10": "French snap election weekend",
    "2024-11-04": "US election weekend", "2025-01-21": "US tariff threat on Canada and Mexico (evening of 20.01 New York)",
    "2025-02-03": "US tariffs on Canada, Mexico, China: weekend gap", "2025-02-12": "US CPI hot", "2025-04-07": "tariff crash Monday",
    "2025-05-12": "US-China Geneva truce weekend", "2025-06-23": "US strikes on Iran: weekend gap", "2025-09-08": "Japan PM Ishiba resigns: weekend gap",
    "2025-10-06": "Takaichi wins the LDP vote: JPY weekend gap", "2025-10-08": "RBNZ 50 bp cut (01:00 UTC)",
}
#: release minutes on the EET server clock (UTC+2 winter / +3 summer), descriptive: what is USUALLY published at that minute
MINUTES = {"15:30": "08:30 New York release", "15:31": "08:30 New York release", "17:00": "10:00 New York release (BoC decision days, ISM)",
           "17:01": "10:00 New York release (BoC decision days, ISM)", "23:45": "10:45 Wellington release (NZ jobs / CPI / GDP)",
           "00:45": "10:45 Wellington release (NZ jobs / CPI / GDP)", "01:45": "10:45 Wellington release (NZ jobs / CPI / GDP)",
           "02:30": "11:30 Sydney release (AU jobs / CPI)", "03:30": "11:30 Sydney release (AU jobs / CPI)", "04:30": "11:30 Sydney release (AU jobs / CPI)",
           "05:30": "14:30 Sydney (RBA decision days)", "07:30": "14:30 Sydney (RBA decision days)", "11:30": "09:30 London release (UK data)",
           "14:00": "12:00 London (BoE decision days)"}


def say(msg):
    print(msg, flush=True)


def pip_of(sym: str) -> float:
    return 0.01 if sym.upper().endswith("JPY") else 0.0001


def _ns(s) -> int:
    """'2015-01-15T11:31:15.417000000' (tape clock) to integer nanoseconds."""
    import numpy as np
    return int(np.datetime64(str(s)[:29].replace(" ", "T"), "ns").astype("int64"))


def _day(ns: int) -> str:
    return dt.datetime.fromtimestamp(ns // 10 ** 9, dt.timezone.utc).strftime("%Y-%m-%d")


def _stamp(ns: int) -> str:
    return dt.datetime.fromtimestamp(ns // 10 ** 9, dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def rel(p: str) -> str:
    try:
        return os.path.relpath(p, ROOT).replace("\\", "/")
    except ValueError:
        return p.replace("\\", "/")


# ============================================================================== documents and tapes
def load_gz(path: str) -> dict:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def hist_tape(doc_path: str, sym: str) -> str:
    with io.open(doc_path + ".meta.json", encoding="utf-8") as f:
        meta = json.load(f)
    for kind, name, s in meta.get("chosen") or []:
        if kind == "ticks" and s == sym:
            return os.path.join(HIST_TAPES, name)
    raise FileNotFoundError("%s: no tick file of %s in the meta" % (doc_path, sym))


def ours_card(sym: str) -> str:
    hits = sorted(glob.glob(os.path.join(ROOT, "run_catalog", "T215_ROBO_%s__p*" % sym, "control.json*")))
    if not hits:
        raise FileNotFoundError("no T215 robo control card of %s" % sym)
    return hits[0]


def ours_tape(sha: str, sym: str) -> str:
    for f in sorted(glob.glob(os.path.join(OURS_TAPES, "%s_*.parquet.sha256" % sym))):
        with io.open(f, encoding="utf-8", errors="replace") as fh:
            if sha and sha in fh.read():
                return f[:-len(".sha256")]
    raise FileNotFoundError("%s: no tape under %s with sha %s" % (sym, OURS_TAPES, sha))


def load_era(sym: str, era: str) -> tuple:
    """(document in the t508 / t629 shape, tape path, source path)."""
    if era in HIST:
        p = FARM % ((sym,) + HIST[era])
        doc = load_gz(p)
        doc["_path"] = p
        doc.setdefault("tape", "duka")
        return doc, hist_tape(p, sym), p
    if era == "valid":
        doc = load_gz(VALID_DOC)
        doc["_path"] = VALID_DOC
        return doc, hist_tape(VALID_DOC, sym), VALID_DOC
    import t508_floor_levers as F
    from python_bridge.catalog import cardfile
    p = ours_card(sym)
    card = cardfile.read_json(p)
    doc = F._doc_of_card(card, p)
    doc["symbol"] = sym
    return doc, ours_tape((card.get("payload") or {}).get("tick_cache_sha256"), sym), p


# ============================================================================== the tape probe
def probe(path: str, closes: list, hends: list, tail: int = 64, row_groups=None) -> tuple:
    """One pass over the parquet tape (row group by row group, the last `tail` ticks of a group carried into the next).
    closes: sorted int ns close stamps -> {ns: {"n": ticks with that stamp, "t_prev": ns of the tick before the first of them,
    "bid": [...], "ask": [...], "pbid": [...], "pask": [...]}} (each tick with that stamp and the tick before IT), None when no tick has it.
    hends: sorted int ns hour ends -> {ns: (bid, ask)} of the last tick strictly before it, None when the tape starts later."""
    import numpy as np
    import pyarrow.parquet as pq
    pf = pq.ParquetFile(path)
    n_g = pf.metadata.num_row_groups
    rc, rh = {}, {}
    ci = hi = 0
    pt = pb = pa = None
    groups = range(n_g) if row_groups is None else row_groups
    for gi, g in enumerate(groups):
        tb = pf.read_row_group(g, columns=["time", "bid", "ask"])
        t = tb.column("time").to_numpy().astype("datetime64[ns]").astype("int64")
        b = tb.column("bid").to_numpy().astype("float64")
        a = tb.column("ask").to_numpy().astype("float64")
        if pt is not None:
            t, b, a = np.concatenate([pt, t]), np.concatenate([pb, b]), np.concatenate([pa, a])
        if not len(t):
            continue
        last = int(t[-1])
        final = gi == len(groups) - 1
        j0 = ci
        while ci < len(closes) and (closes[ci] < last or (final and closes[ci] <= last)):
            ci += 1
        for x in closes[j0:ci]:
            lo = int(np.searchsorted(t, x, "left"))
            up = int(np.searchsorted(t, x, "right"))
            if lo == up or lo == 0:
                rc[x] = None
                continue
            rc[x] = {"n": up - lo, "t_prev": int(t[lo - 1]), "bid": b[lo:up].tolist(), "ask": a[lo:up].tolist(),
                     "pbid": b[lo - 1:up - 1].tolist(), "pask": a[lo - 1:up - 1].tolist()}
        h0 = hi
        while hi < len(hends) and (hends[hi] <= last or final):
            hi += 1
        for x in hends[h0:hi]:
            j = int(np.searchsorted(t, x, "left")) - 1
            rh[x] = (float(b[j]), float(a[j])) if j >= 0 and (pt is not None or j >= 0) else None
        pt, pb, pa = t[-tail:], b[-tail:], a[-tail:]
    for x in closes[ci:]:
        rc[x] = None
    for x in hends[hi:]:
        rh[x] = None
    return rc, rh


def close_side(rec: dict, direction: int, pip: float) -> dict:
    """J (pips, the largest favourable move of the close-side price into a tick with the close stamp), that tick's price and the hole."""
    px, pp = (rec["bid"], rec["pbid"]) if direction == 1 else (rec["ask"], rec["pask"])
    best = None
    for k in range(rec["n"]):
        j = direction * (px[k] - pp[k]) / pip
        if best is None or j > best[0]:
            best = (j, px[k], pp[k])
    return {"J": best[0], "pc": best[1], "pprev": best[2]}


# ============================================================================== collect
def side_hour(doc: dict, side: str) -> dict:
    sd = (doc.get("sides") or {}).get(side) or {}
    ep = sd.get("hour_epoch") or []
    return {int(e): (sd["floating_close"][i] if i < len(sd.get("floating_close") or []) else None,
                     sd["margin_close"][i] if i < len(sd.get("margin_close") or []) else None) for i, e in enumerate(ep)}


def collect_doc(sym: str, era: str, log=say, day_filter=None) -> dict:
    """Every closed basket of the document inside its window, with the tape facts of its close and of the end of its last full hour bar."""
    import time
    import pyarrow as pa
    pa.set_cpu_count(2)
    pa.set_io_thread_count(2)
    doc, tape, src = load_era(sym, era)
    a_ns, b_ns = _ns(doc["window"][0]), _ns(doc["window"][1])
    pip = pip_of(sym)
    hours = {"long": side_hour(doc, "long"), "short": side_hour(doc, "short")}
    rows = []
    for c in doc.get("cycles_raw") or []:
        if not c.get("closed") or not c.get("close_time") or c.get("profit") is None:
            continue
        cn = _ns(c["close_time"])
        if day_filter and _day(cn) not in day_filter:
            continue
        if not (a_ns <= cn < b_ns):
            continue
        on = _ns(c["open_time"])
        cs = cn // 10 ** 9
        e = cs // 3600 * 3600 - 3600                   # the last FULL hour bar before the close bar
        side = "long" if int(c["direction"]) == 1 else "short"
        fe, me = hours[side].get(e, (None, None))
        rows.append({"d": int(c["direction"]), "k": int(c.get("levels") or 0), "o": on, "c": cn, "P": float(c["profit"]),
                     "r": c.get("close_reason"), "he": (e + 3600) * 10 ** 9, "Fe": fe, "Me": me, "open_at_he": on < (e + 3600) * 10 ** 9})
    t0 = time.time()
    rc, rh = probe(tape, sorted({r["c"] for r in rows}), sorted({r["he"] for r in rows}))
    miss = 0
    for r in rows:
        rec = rc.get(r["c"])
        if rec is None:
            miss += 1
            r["J"] = None
            continue
        cs_ = close_side(rec, r["d"], pip)
        r.update(J=cs_["J"], pc=cs_["pc"], pprev=cs_["pprev"], ndup=rec["n"], hole=(r["c"] - rec["t_prev"]) / 1e9)
        h = rh.get(r["he"])
        r["pe"] = None if h is None else (h[0] if r["d"] == 1 else h[1])
    log("[t646] %s %s: %d closed baskets, %d close stamps not on the tape, %.0f s (%s)" % (sym, era, len(rows), miss, time.time() - t0, rel(tape)))
    return {"symbol": sym, "era": era, "window": doc["window"], "source": rel(src), "tape": rel(tape), "rows": rows, "miss": miss}


def cache_path(sym: str, era: str) -> str:
    return os.path.join(OUT_DIR, "%s_%s.json.gz" % (sym, era))


def cmd_collect(syms=LIVE, eras=ERAS + ("valid",), force=False, log=say) -> int:
    os.makedirs(OUT_DIR, exist_ok=True)
    for sym in syms:
        for era in eras:
            if era == "valid" and sym != "NZDCHF":
                continue
            p = cache_path(sym, era)
            if os.path.exists(p) and not force:
                log("[t646] %s %s: cached %s" % (sym, era, rel(p)))
                continue
            R = collect_doc(sym, era, log=log)
            tmp = p + ".tmp"
            with gzip.open(tmp, "wt", encoding="utf-8") as f:
                json.dump(R, f)
            os.replace(tmp, p)
    return 0


# ============================================================================== the estimate
def _median(v: list):
    s = sorted(v)
    n = len(s)
    if not n:
        return None
    return s[n // 2] if n % 2 else 0.5 * (s[n // 2 - 1] + s[n // 2])


def _nearest(idx: list, pos: int, n: int) -> list:
    """Up to n entries of the sorted list idx (positions) nearest to pos, pos itself excluded."""
    import bisect
    i = bisect.bisect_left(idx, pos)
    lo, hi, out = i - 1, i, []
    while len(out) < n and (lo >= 0 or hi < len(idx)):
        if hi < len(idx) and idx[hi] == pos:
            hi += 1
            continue
        if lo >= 0 and (hi >= len(idx) or pos - idx[lo] <= idx[hi] - pos):
            out.append(idx[lo])
            lo -= 1
        elif hi < len(idx):
            out.append(idx[hi])
            hi += 1
    return out


def estimate(rows: list, sym: str, lev: float = LEV, near: int = NEAR) -> dict:
    """Adds A (money per pip), q, q_nom, o (estimate, pips), M (its money), B (bound money) to every row with a tape record."""
    pip = pip_of(sym)
    usd_quote = sym.upper().endswith("USD")
    rs = sorted((r for r in rows if r.get("J") is not None), key=lambda r: r["c"])
    stats = {"a_own": 0, "a_ref": 0, "a_none": 0, "q_none": 0, "noncross": 0}
    for r in rs:
        r["Lm"] = None
        if r["open_at_he"] and r.get("Me") and r.get("pe"):
            r["Lm"] = r["Me"] * lev * pip / r["pe"] if usd_quote else r["Me"] * lev     # USD-quoted: lots*contract*pip; else the USD notional
        if r["J"] <= 0:
            stats["noncross"] += 1
    groups = {}
    for i, r in enumerate(rs):
        groups.setdefault((r["d"], r["k"]), []).append(i)
    for key, idx in groups.items():
        meas = [i for i in idx if rs[i]["Lm"] is not None]
        for i in idx:
            r = rs[i]
            nb = _nearest(meas, i, near)
            ref = _median([rs[j]["Lm"] for j in nb]) if nb else None
            own = r["Lm"]
            if own is not None:                                # the basket's own margin: exact unless a knee was added inside the last hour
                lm, how = own, "own"
                r["a_dev"] = None if ref is None else own / ref - 1.0
            elif ref is not None:                              # opened inside the closing hour: the same-side same-knee neighbours
                lm, how = ref, "ref"
            else:
                lm, how = None, None
            if lm is None:
                r["A"] = None
                stats["a_none"] += 1
                continue
            stats["a_" + how] += 1
            r["A"] = lm if usd_quote else lm * pip / r["pc"]
            r["q"] = r["P"] / r["A"] if r["A"] else None
    clean_by = {}
    for key, idx in groups.items():
        clean_by[key] = [i for i in idx if rs[i].get("q") is not None and rs[i]["J"] <= CLEAN_J]
    for key, idx in groups.items():
        d, k = key
        for i in idx:
            r = rs[i]
            Jp = max(r["J"], 0.0)
            if r.get("A") is None:
                r.update(q_nom=None, ov=None, M=None, B=None, k_used=None)
                continue
            r["B"] = r["A"] * Jp
            qn, used = None, None
            for w in range(0, 4):                              # the same knee count first; a rare deep basket borrows K +- 1..3 of its side
                pool = sorted(j for kk in range(k - w, k + w + 1) for j in clean_by.get((d, kk), []))
                nb = _nearest(pool, i, near)
                if len(nb) >= 3:
                    qn, used = _median([rs[j]["q"] for j in nb]), w
                    break
            r["q_nom"], r["k_used"] = qn, used
            if qn is None:
                stats["q_none"] += 1
                r["ov"] = Jp if Jp <= CLEAN_J else None
            else:
                if used:
                    stats["q_wide"] = stats.get("q_wide", 0) + 1
                r["ov"] = min(max(r["q"] - qn, 0.0), Jp)
            r["M"] = None if r["ov"] is None else r["A"] * r["ov"]
    devs = sorted(abs(r["a_dev"]) for r in rs if r.get("a_dev") is not None)
    stats["a_dev_p90"] = devs[(9 * len(devs)) // 10] if devs else None
    return stats


# ============================================================================== money and floor
def money(doc: dict, adjust: dict | None = None) -> dict:
    """Liquidation income, piggy floor, binding hour and trades of the document's window; adjust = {(direction, open ns, close ns): money}
    subtracted from those baskets' profits (the counterfactual: every overshoot paid at the take level)."""
    import copy
    import t629_side_burden as T
    import t641_snb_census as S
    d = doc
    if adjust:
        d = dict(doc)
        raw = []
        for c in doc.get("cycles_raw") or []:
            if c.get("closed") and c.get("close_time") and c.get("profit") is not None:
                k = (int(c["direction"]), _ns(c["open_time"]), _ns(c["close_time"]))
                if k in adjust:
                    c = copy.copy(c)
                    c["profit"] = float(c["profit"]) - adjust[k]
            raw.append(c)
        d["cycles_raw"] = raw
    a, b = _ns(doc["window"][0]) // 10 ** 9, _ns(doc["window"][1]) // 10 ** 9
    years = (b - a) / YEAR
    leg = T.window_leg(d)
    r = T.row(leg, years)
    bind = S.binding_at(leg, r["floor"])
    return {"income": r["income"], "floor": r["floor"], "trades": r["trades"], "years": years, "bind": bind}


# ============================================================================== the census of one leg-era
def label(day: str, rows: list) -> str:
    """The named event of the date, else what the tape shows at the largest close: a weekend / holiday / missing hour / hole, or the
    release minute of the New York calendar (08:30 and 10:00 New York = 15:30 and 17:00 on the EET server clock, except the two or
    three weeks a year when the US and European DST rules differ)."""
    ev = EVENTS.get(day)
    if ev:
        return ev
    top = max(rows, key=lambda r: r.get("M") or 0.0) if rows else None      # rank:ok - the largest close of the date names it, nothing is selected
    hm = _stamp(top["c"])[11:16] if top else ""
    holes = [r["hole"] for r in rows]
    big = max(holes) if holes else 0.0
    wd = dt.date.fromisoformat(day).weekday()
    if big >= 36 * 3600 and wd in (0, 6):
        return "weekend reopen (hole %.0f h)" % (big / 3600)
    if big >= 6 * 3600:
        return "holiday / long hole (%.0f h)" % (big / 3600)
    if big >= 3000:
        return "tape hour(s) missing (hole %.1f h)" % (big / 3600)
    if big >= 60:
        return "data hole %.0f s" % big
    if hm in MINUTES:
        d = dt.date.fromisoformat(day)
        first_friday = hm in ("15:30", "15:31") and d.weekday() == 4 and d.day <= 7
        return "%s%s (largest close %s)" % (MINUTES[hm], ": first Friday, US payrolls / Canada jobs" if first_friday else "", hm)
    return "no named event (largest close %s, hole %.0f s)" % (hm, big)


CLASSES = ("weekend", "holiday", "tape hour", "hole 60s+", "continuous")


def hole_class(r: dict) -> str:
    """What stood between the previous tick and the close tick: a weekend, a holiday, a missing tape hour, a shorter hole, nothing."""
    h = r.get("hole") or 0.0
    wd = dt.date.fromisoformat(_day(r["c"])).weekday()
    if h >= 36 * 3600 and wd in (0, 6):
        return "weekend"
    if h >= 6 * 3600:
        return "holiday"
    if h >= 3000:
        return "tape hour"
    if h >= 60:
        return "hole 60s+"
    return "continuous"


def census(sym: str, era: str, R: dict, with_money: bool = True) -> dict:
    rows = R["rows"]
    st = estimate(rows, sym)
    tp = [r for r in rows if r.get("r") == "tp"]
    ok = [r for r in tp if r.get("J") is not None]
    out = {"sym": sym, "era": era, "window": R["window"], "source": R["source"], "tape": R["tape"], "closed": len(rows), "tp": len(tp),
           "miss": R["miss"], "stats": st, "reasons": {}}
    for r in rows:
        out["reasons"][str(r.get("r"))] = out["reasons"].get(str(r.get("r")), 0) + 1
    out["take_income"] = sum(r["P"] for r in tp)
    out["closed_income"] = sum(r["P"] for r in rows)
    out["cnt_J"] = {x: sum(1 for r in ok if r["J"] > x) for x in THRESH}
    out["cnt_o"] = {x: sum(1 for r in ok if (r.get("ov") or 0.0) > x) for x in THRESH}
    out["o_unknown"] = sum(1 for r in ok if r.get("ov") is None)
    out["M_all"] = sum(r["M"] for r in ok if r.get("M") is not None)
    out["M_gt"] = {x: sum(r["M"] for r in ok if r.get("M") is not None and r["ov"] > x) for x in THRESH}
    out["P_gt5"] = sum(r["P"] for r in ok if (r.get("ov") or 0.0) > 5.0)
    out["m5_class"] = {k: 0.0 for k in CLASSES}
    out["n5_class"] = {k: 0 for k in CLASSES}
    for r in ok:
        if r.get("M") is not None and r["ov"] > 5.0:
            out["m5_class"][hole_class(r)] += r["M"]
            out["n5_class"][hole_class(r)] += 1
    out["B_gt"] = {x: sum(r["B"] for r in ok if r.get("B") is not None and r["J"] > x) for x in THRESH}
    # dates of the >1 pip overshoot money, largest first
    by = {}
    for r in ok:
        if r.get("M") is not None and r["ov"] > 1.0:
            by.setdefault(_day(r["c"]), []).append(r)
    days = sorted(by.items(), key=lambda kv: -sum(x["M"] for x in kv[1]))       # rank:ok - dates ordered by overshoot money for the census print, nothing is selected
    out["top"] = [{"day": d, "M": sum(x["M"] for x in rs), "n": len(rs), "Jmax": max(x["J"] for x in rs), "omax": max(x["ov"] for x in rs),
                   "at": _stamp(max(rs, key=lambda x: x["M"])["c"])[11:19], "event": label(d, rs)} for d, rs in days[:TOPN]]       # rank:ok - the largest close of the date, printed
    m5 = sorted((sum(x["M"] for x in rs if x["ov"] > 5.0) for _d, rs in by.items()), reverse=True)
    out["m5_days"] = len([v for v in m5 if v > 0])
    out["m5_top10"] = sum(m5[:TOPN])
    out["m5_half_days"] = None
    tot5 = out["M_gt"][5.0]
    if tot5 > 0:
        acc = 0.0
        for i, v in enumerate(m5, 1):
            acc += v
            if acc > 0.5 * tot5:
                out["m5_half_days"] = i
                break
    # validation of the money per pip: own margin A against the floating slope over the last hour (no rollover, move >= 5 pips)
    ratios = []
    pip = pip_of(sym)
    for r in ok:
        if r.get("Lm") is None or r.get("Fe") is None or r.get("pe") is None or r.get("A") is None:
            continue
        mv = r["d"] * (r["pc"] - r["pe"]) / pip
        if abs(mv) < 5.0 or _day(r["c"]) != _day(r["he"] - 1):
            continue
        a_own = r["Lm"] if sym.endswith("USD") else r["Lm"] * pip / r["pc"]
        ratios.append(a_own / ((r["P"] - r["Fe"]) / mv))
    ratios.sort()
    out["a_check"] = (len(ratios), ratios[len(ratios) // 10] if ratios else None, _median(ratios), ratios[(9 * len(ratios)) // 10] if ratios else None)
    clean = sorted(r["q"] - r["q_nom"] for r in ok if r.get("q") is not None and r.get("q_nom") is not None and r["J"] <= CLEAN_J)
    out["q_noise"] = (len(clean), clean[len(clean) // 4] if clean else None, clean[(3 * len(clean)) // 4] if clean else None)
    out["noncross_dupe"] = sum(1 for r in ok if r["J"] <= 0 and r.get("ndup", 1) > 1)
    out["big"] = [dict((k, r.get(k)) for k in ("d", "k", "o", "c", "P", "J", "hole", "A", "q", "q_nom", "ov", "M", "B")) for r in ok if r["J"] > 5.0]
    if with_money:
        doc = load_era(sym, era)[0]
        base = money(doc)
        adj = {(r["d"], r["o"], r["c"]): r["M"] for r in ok if r.get("M")}
        cf = money(doc, adjust=adj)
        out["money"] = base
        out["money_cf"] = cf
        bind = base["bind"]
        near_b = []
        if bind is not None:
            for r in ok:
                if r.get("ov") is not None and r["ov"] > 1.0:
                    dh = (r["c"] // 10 ** 9 - int(bind)) / 3600.0
                    near_b.append((abs(dh), dh, r))
        near_b.sort(key=lambda x: x[0])
        out["bind_hits"] = [dict(dh=x[1], day=_stamp(x[2]["c"]), o=x[2]["ov"], M=x[2]["M"]) for x in near_b if 0 <= x[1] < 1.0]
        out["bind_nearest"] = None if not near_b else dict(dh=near_b[0][1], at=_stamp(near_b[0][2]["c"]), o=near_b[0][2]["ov"], M=near_b[0][2]["M"])
    return out


# ============================================================================== report
def _f(v, spec="%.0f", none="-"):
    return none if v is None or (isinstance(v, float) and v != v) else spec % v


def _pct(x, y):
    return None if not y else 100.0 * x / abs(y)


def score(C: dict) -> list:
    """O1-O4 of predict_1103 against the census cells C[(sym, era)]."""
    cells = [C[k] for k in sorted(C)]
    out = []
    o1 = []
    for c in cells:
        liq = c["money"]["income"]
        base = abs(liq) if liq > 0 else c["take_income"]
        o1.append((c["sym"], c["era"], _pct(c["M_gt"][5.0], base), liq <= 0))
    bad = [x for x in o1 if x[2] is not None and x[2] >= 2.0]
    out.append(("O1", "p=0.60", "every leg-era: overshoot money of closes > 5 pips past the take < 2 percent of the liquidation income "
                "(gross take income where the liquidation income is not positive)", "HIT" if not bad else "MISS",
                "%d of %d leg-eras at or above 2 percent%s; largest %s %s %.3f%%" % ((len(bad), len(o1), (": " + ", ".join("%s %s %.2f%%" % (s, e, p) for s, e, p, _n in bad)) if bad else "")
                                                                                + max((x for x in o1 if x[2] is not None), key=lambda x: x[2])[:3])))       # rank:ok - the largest share is printed, nothing is selected
    o2 = [(c["sym"], c["era"], c["m5_half_days"]) for c in cells if c["M_gt"][5.0] > 0]
    bad2 = [x for x in o2 if x[2] is None or x[2] > 10]
    gapsplit = None
    if all("m5_class" in c for c in cells):
        tot = {x: sum(c["m5_class"][x] for c in cells) for x in CLASSES}
        allm = sum(tot.values())
        if allm > 0:
            gapsplit = (100.0 * tot["continuous"] / allm, 100.0 * tot["weekend"] / allm, 100.0 * tot["tape hour"] / allm)
    out.append(("O2", "p=0.70", "more than half of that overshoot money sits on 10 or fewer dates per leg-era", "HIT" if not bad2 else "MISS",
                "%d of %d leg-eras with any > 5 pip overshoot need more than 10 dates%s; days to half: %s" % (
                    len(bad2), len(o2), (": " + ", ".join("%s %s %s" % x for x in bad2)) if bad2 else "",
                    " ".join("%s/%s:%s" % (s, e[:1], d) for s, e, d in o2))
                + (("; the concentration is real but mostly NOT on gaps: of the > 5 pip money %.0f%% has no hole of a minute before the close tick "
                    "(release minutes, fast markets), weekend %.0f%%, missing tape hours %.0f%%" % gapsplit) if gapsplit else "")))
    share = {}
    for era in ERAS:
        cs = [c for c in cells if c["era"] == era]
        share[era] = _pct(sum(c["M_gt"][5.0] for c in cs), sum(c["take_income"] for c in cs))
    per_leg = []
    for s in LIVE:
        v = {e: _pct(C[(s, e)]["M_gt"][5.0], C[(s, e)]["take_income"]) for e in ERAS if (s, e) in C}
        if len(v) == 3:
            per_leg.append((s, v["ours"] < min(v["early"], v["mid"])))
    hit3 = share["ours"] is not None and share["ours"] < min(share["early"], share["mid"])
    out.append(("O3", "p=0.65", "on our tape the overshoot share is lower than on the history eras", "HIT" if hit3 else "MISS",
                "pooled share of take income (> 5 pip overshoot money): early %.3f%%, mid %.3f%%, ours %.3f%%; per leg lower than both eras on %d of %d (%s)" % (
                    share["early"], share["mid"], share["ours"], sum(1 for _s, b in per_leg if b), len(per_leg),
                    " ".join("%s:%s" % (s, "yes" if b else "no") for s, b in per_leg))))
    moved = []
    hits = []
    for c in cells:
        f0, f1 = c["money"]["floor"], c["money_cf"]["floor"]
        if f0 and abs(f1 - f0) > 0.005 * f0:
            moved.append("%s %s %.0f -> %.0f" % (c["sym"], c["era"], f0, f1))
        if c.get("bind_hits"):
            hits.append("%s %s" % (c["sym"], c["era"]))
    out.append(("O4", "p=0.80", "no floor is set by an overshoot", "HIT" if not moved and not hits else "MISS",
                "floors moved by more than 0.5 percent when every overshoot is paid at the take: %s; a > 1 pip overshoot close inside the binding hour: %s" % (
                    ", ".join(moved) or "none of 21", ", ".join(hits) or "none of 21")))
    return out


def render(C: dict, V: dict | None, stamp: str) -> str:
    L = []
    p = L.append
    p("ПРОИСХОЖДЕНИЕ: written %s by `python -X utf8 scripts/t646_overshoot_census.py --report --write` from logs/t646/*.json.gz (made by --collect from" % stamp)
    p("  the documents and tapes named per row below); T-646 accept (3), zero engine. Predictions O1-O4: docs/tasks.yaml T-646 predict_1103 (written before any number).")
    p("")
    p("T-646 (3): HOW MUCH INCOME COMES FROM TAKES FILLED BEYOND THE TAKE LEVEL")
    p("=" * 78)
    p("")
    p("METHOD. A buy basket closes at the first tick whose bid is at or past its take level T, a sell basket at the first such ask (core_1103), so")
    p("T lies between the previous tick's and the close tick's close-side price: 0 <= overshoot <= J, J = favourable move of the close-side price")
    p("into the close tick (EXACT from the tape, the upper bound). T is not stored: the basket's money per pip A comes from the side's hour-close")
    p("margin (A = margin * 500 * pip / price), the nominal take q_nom from the 20 nearest CLEAN closes (J <= 0.5 pip) of the same side and knee")
    p("count (median of profit / A), and the overshoot estimate is o = clip(profit / A - q_nom, 0, J), its money M = A * o; B = A * J is the bound.")
    p("Money: liquidation income and piggy floor of t629 window_leg / t508 _row_of (t268 machine, mode tp); 'cf floor' = the floor with every")
    p("basket's profit reduced by its M (each take paid at its level). Dates are SERVER dates of the tape (EET, UTC+2/+3).")
    p("")
    p("SUMMARY (all numbers below are in the tables; money in USD of the documents' own lots)")
    for era in ERAS:
        cs = [C[(s_, era)] for s_ in LIVE if (s_, era) in C]
        ti = sum(c["take_income"] for c in cs)
        li = sum(c["money"]["income"] for c in cs)
        ma = sum(c["M_all"] for c in cs)
        m5 = sum(c["M_gt"][5.0] for c in cs)
        b5 = sum(c["B_gt"][5.0] for c in cs)
        n = sum(c["closed"] for c in cs)
        n5 = sum(c["cnt_o"][5.0] for c in cs)
        p("  %-5s 7 legs: %6d closed baskets, %4d filled > 5 pips past the take (%.2f%%); take income %.0f, liquidation income %.0f; overshoot money" % (era, n, n5, 100.0 * n5 / n, ti, li))
        p("        all takes %.0f (%.2f%% of take income), > 5 pip fills %.0f (%.2f%%; exact upper bound A * J of the J > 5 closes %.0f = %.2f%%)" % (
            ma, 100.0 * ma / ti, m5, 100.0 * m5 / ti, b5, 100.0 * b5 / ti))
    tot = {x: sum(c["m5_class"][x] for c in C.values()) for x in CLASSES}
    allm = sum(tot.values()) or 1.0
    p("  Where the > 5 pip money comes from (table 2b): %s." % ", ".join("%s %.0f%%" % (x, 100.0 * tot[x] / allm) for x in CLASSES))
    big = sorted(((c["sym"], c["era"], b) for c in C.values() for b in c["big"] if b.get("M")), key=lambda x: -x[2]["M"])[:8]       # rank:ok - print order only
    p("  The largest single overshoots: " + "; ".join("%s %s %s %s K%d J %.0f o %.0f pip M %.0f" % (s_, e, _stamp(b["c"])[:16], "buy" if b["d"] == 1 else "sell", b["k"], b["J"], b["ov"], b["M"])
                                                      for s_, e, b in big) + ".")
    p("")
    p("NOTES (facts read off the validation document and the tables, not predictions)")
    p("  * The SNB day lies between the early and the mid window, so no census cell holds it; the validation block below reads it from the T-641")
    p("    document. Its 5-knee sell opened at the post-hole price (closed 23:53, profit 102.89) is NOT a take overshoot (J 6.7 pip): its excess")
    p("    comes from where the basket and its knees were filled after the hole (knee / pending fills past their level, core_1103), outside this census.")
    p("  * Also outside the census windows: NZDCHF 2015-01-05 00:09:37 server, a 2-knee buy took at the top of a 152.6-pip spike that lasted 4 s")
    p("    on the Dukascopy tape (bid 0.77371 -> 0.78897 -> 0.77304 in 18 s): a probable bad print filled as a take (overshoot money 48.9).")
    p("  * 'tape hour' money (fills after 50 min to 6 h without a tick inside a session) exists only on the Dukascopy tapes (none on ours): the")
    p("    engine credits the move across a hole of the DATA; whether a real broker would have filled there is the same unverified case as SNB.")
    p("  * EURCAD (both history eras) and GBPCAD mid end in a liquidation loss and carry takes BELOW break-even (EURCAD mid 475 negative-profit")
    p("    takes, sum -11283; GBPCAD mid 12, -4831): under the piggy rule a loss waits for later takes, so the overshoot money repays it sooner.")
    p("    That is how the EURCAD mid floor moves when every overshoot is paid at the take (table 2, O4).")
    p("")
    p("TABLE 1. Closed baskets and fills past the take, per leg x era (counts by the estimate o; the J column is the exact upper bound)")
    p("%-7s %-5s %6s %5s | %5s %5s %5s | %5s %5s %5s | %3s" % ("leg", "era", "closed", "miss", "o>1", "o>5", "o>20", "J>1", "J>5", "J>20", "o?"))
    for k in sorted(C, key=lambda k: (LIVE.index(k[0]), ERAS.index(k[1]))):
        c = C[k]
        p("%-7s %-5s %6d %5d | %5d %5d %5d | %5d %5d %5d | %3d" % (c["sym"], c["era"], c["closed"], c["miss"], c["cnt_o"][1.0], c["cnt_o"][5.0], c["cnt_o"][20.0],
                                                                 c["cnt_J"][1.0], c["cnt_J"][5.0], c["cnt_J"][20.0], c["o_unknown"]))
    p("  closed = closed baskets in the window (= trades); miss = close stamps not found on the tape (identity check); o? = no estimate (no peers).")
    p("")
    p("TABLE 2. Overshoot money against income, per leg x era (money in the document's account currency, USD)")
    p("%-7s %-5s %6s %9s %9s | %8s %8s %8s | %6s %6s | %8s | %5s %5s | %7s %7s" % (
        "leg", "era", "trades", "take inc", "liq inc", "M all", "M o>5", "B J>5", "%take", "%liq", "P o>5", "dHalf", "dTop", "floor", "cf flr"))
    for k in sorted(C, key=lambda k: (LIVE.index(k[0]), ERAS.index(k[1]))):
        c = C[k]
        mo, cf = c["money"], c["money_cf"]
        m5 = c["M_gt"][5.0]
        p("%-7s %-5s %6d %9.0f %9.0f | %8.1f %8.1f %8.1f | %6s %6s | %8.0f | %5s %5s | %7.0f %7.0f" % (
            c["sym"], c["era"], mo["trades"], c["take_income"], mo["income"], c["M_all"], m5, c["B_gt"][5.0],
            _f(_pct(m5, c["take_income"]), "%.2f"), _f(_pct(m5, mo["income"]), "%.2f"), c["P_gt5"], _f(c["m5_half_days"], "%d"),
            _f(_pct(c["m5_top10"], m5) if m5 else None, "%.0f%%"), mo["floor"], cf["floor"]))
    p("  M all = overshoot money of every take (sub-pip fills included); M o>5 = of the fills more than 5 pips past the take; B J>5 = the exact-bound")
    p("  money A * J of the closes with J > 5; %take / %liq = M o>5 as percent of take income / liquidation income; P o>5 = the WHOLE profit of")
    p("  those closes (the other reading of 'income from such closes'); dHalf = dates holding more than half of M o>5; dTop = share of M o>5 on")
    p("  its top 10 dates; floor / cf flr = piggy floor as run / with every overshoot paid at the take.")
    p("")
    p("TABLE 2b. Where the > 5 pip overshoot money comes from: what lay between the previous tick and the close tick (money / closes)")
    p("%-7s %-5s " % ("leg", "era") + " ".join("%16s" % k for k in CLASSES))
    for k in sorted(C, key=lambda k: (LIVE.index(k[0]), ERAS.index(k[1]))):
        c = C[k]
        p("%-7s %-5s " % (c["sym"], c["era"]) + " ".join("%16s" % ("%.1f / %d" % (c["m5_class"][x], c["n5_class"][x])) for x in CLASSES))
    tot = {x: sum(c["m5_class"][x] for c in C.values()) for x in CLASSES}
    allm = sum(tot.values())
    p("%-13s " % "all 21" + " ".join("%16s" % ("%.1f (%.0f%%)" % (tot[x], 100.0 * tot[x] / allm if allm else 0.0)) for x in CLASSES))
    p("  weekend = hole of 36 h or more ending on Sunday / Monday; holiday = 6 h or more otherwise; tape hour = 50 min to 6 h (a missing hour")
    p("  of the Dukascopy tape, or a closed hour of ours); hole 60s+ = one minute to 50 min; continuous = the previous tick less than a minute before.")
    p("")
    p("TABLE 3. The hour that sets each leg's piggy floor (O4)")
    for k in sorted(C, key=lambda k: (LIVE.index(k[0]), ERAS.index(k[1]))):
        c = C[k]
        b = c["money"]["bind"]
        nb = c.get("bind_nearest")
        p("  %-7s %-5s binds %s | > 1 pip overshoot closes in that hour: %s | nearest: %s" % (
            c["sym"], c["era"], "-" if b is None else _stamp(int(b) * 10 ** 9)[:16], len(c.get("bind_hits") or []),
            "-" if not nb else "%s (%+.1f h, o %.1f pip, M %.1f)" % (nb["at"][:16], nb["dh"], nb["o"], nb["M"])))
    p("")
    p("TABLE 4. Top %d dates of overshoot money (fills > 1 pip past the take) per leg x era" % TOPN)
    for k in sorted(C, key=lambda k: (LIVE.index(k[0]), ERAS.index(k[1]))):
        c = C[k]
        p("  %s %s (M o>1 total %.1f):" % (c["sym"], c["era"], c["M_gt"][1.0]))
        if not c["top"]:
            p("    none")
        for t in c["top"]:
            p("    %s %s  M %8.1f  n %2d  J max %6.1f  o max %6.1f  %s" % (t["day"], t["at"], t["M"], t["n"], t["Jmax"], t["omax"], t["event"]))
    p("")
    p("TABLE 5. Top %d dates per era, all seven legs pooled (overshoot money of fills > 1 pip)" % TOPN)
    for era in ERAS:
        pool = {}
        for k, c in C.items():
            if k[1] != era:
                continue
            for t in c["top"]:
                e = pool.setdefault(t["day"], {"M": 0.0, "legs": [], "event": t["event"]})
                e["M"] += t["M"]
                e["legs"].append("%s %.0f" % (c["sym"], t["M"]))
        tot = sum(C[(s, era)]["M_gt"][1.0] for s in LIVE if (s, era) in C)
        p("  %s (all legs M o>1 = %.1f):" % (era, tot))
        for d, e in sorted(pool.items(), key=lambda kv: -kv[1]["M"])[:TOPN]:      # rank:ok - print order only
            p("    %s  M %8.1f  %-40s %s" % (d, e["M"], e["event"][:40], ", ".join(e["legs"])))
    p("")
    p("CHECKS OF THE METHOD")
    for k in sorted(C, key=lambda k: (LIVE.index(k[0]), ERAS.index(k[1]))):
        c = C[k]
        st, ac, qn = c["stats"], c["a_check"], c["q_noise"]
        p("  %-7s %-5s reasons %s | A own %d ref %d none %d | A own / floating slope n %d p10 %s med %s p90 %s | clean q - q_nom IQR %s..%s pip (n %d) | J <= 0 closes %d" % (
            c["sym"], c["era"], c["reasons"], st["a_own"], st["a_ref"], st["a_none"], ac[0], _f(ac[1], "%.3f"), _f(ac[2], "%.3f"), _f(ac[3], "%.3f"),
            _f(qn[1], "%.2f"), _f(qn[2], "%.2f"), qn[0], st["noncross"]))
        p("  %-7s %-5s counterfactual: liquidation income %.1f -> %.1f (removed %.1f = M all %.1f), floor %.0f -> %.0f; q_nom from K +- 1..3: %d" % (
            c["sym"], c["era"], c["money"]["income"], c["money_cf"]["income"], c["money"]["income"] - c["money_cf"]["income"], c["M_all"],
            c["money"]["floor"], c["money_cf"]["floor"], st.get("q_wide", 0)))
    p("  sources: " + "; ".join("%s %s %s tape %s" % (c["sym"], c["era"], c["source"], os.path.basename(c["tape"])) for c in (C[k] for k in sorted(C))))
    p("")
    if V:
        p("VALIDATION ON THE SNB DAY (NZDCHF, %s, closes of 2015-01-15 server date)" % V["source"])
        p("  %-4s %3s %-19s %-23s %8s %7s %8s %7s %7s %7s %8s" % ("side", "K", "opened", "closed", "profit", "J pip", "hole s", "A", "q", "q_nom", "M"))
        for r in V["rows"]:
            p("  %-4s %3d %-19s %-23s %8.2f %7.1f %8.1f %7s %7s %7s %8s" % ("buy" if r["d"] == 1 else "sell", r["k"], _stamp(r["o"]), _stamp(r["c"]) + ".%03d" % (r["c"] // 10 ** 6 % 1000),
                                                                          r["P"], r["J"], r["hole"], _f(r.get("A"), "%.3f"), _f(r.get("q"), "%.1f"), _f(r.get("q_nom"), "%.1f"), _f(r.get("M"), "%.1f")))
        p("  " + V["note"])
        p("")
    p("PREDICTIONS (predict_1103, written before any number)")
    for o, pr, text, word, why in score(C):
        p("  %s %s %s: %s" % (o, pr, word, text))
        p("     %s" % why)
    p("")
    return "\n".join(L) + "\n"


def validation() -> dict | None:
    p = cache_path("NZDCHF", "valid")
    if not os.path.exists(p):
        return None
    R = load_gz(p)
    estimate(R["rows"], "NZDCHF")
    day = [r for r in R["rows"] if _day(r["c"]) == "2015-01-15" and r.get("J") is not None]
    sells = [r for r in day if r["d"] == -1]
    note = ("the T-641 reader's four sells gave 1237.03; here the > 1 pip overshoot money of the day's sells is %.1f, of which the 1-, 3- and 10-knee "
            "baskets closing across the jumps carry %.1f; a basket with J <= 7 pips is bounded by A * J whatever its profit." % (
                sum(r["M"] for r in sells if r.get("M") and r["ov"] > 1.0), sum(r["M"] for r in sells if r.get("M") and r["J"] > 100)))
    return {"source": R["source"], "rows": day, "note": note}


def cmd_report(write: bool, stamp: str, syms=LIVE, eras=ERAS) -> int:
    C = {}
    for s in syms:
        for e in eras:
            p = cache_path(s, e)
            if not os.path.exists(p):
                say("[t646] %s %s: no collect cache %s - run --collect first" % (s, e, rel(p)))
                return 2
            C[(s, e)] = census(s, e, load_gz(p))
            say("[t646] %s %s done" % (s, e))
    txt = render(C, validation(), stamp)
    if write:
        with io.open(REPORT, "w", encoding="utf-8", newline="\n") as f:
            f.write(txt)
        say("[t646] wrote %s" % rel(REPORT))
    else:
        sys.stdout.write(txt)
    return 0


# ============================================================================== self-test
def self_test() -> int:
    import tempfile
    import numpy as np
    import pyarrow as pa
    import pyarrow.parquet as pq
    fails = []

    def check(cond, msg):
        if not cond:
            fails.append(msg)

    # 1. the probe on a tape of tiny row groups: exact stamps, the previous tick across a group boundary, duplicate stamps, hour ends
    base = _ns("2015-01-15T10:00:00")
    t = base + np.arange(200, dtype="int64") * 10 ** 9 * 30          # one tick every 30 s
    t[120] = t[119]                                                  # a duplicate stamp
    bid = 1.0 + np.arange(200) * 0.00001
    bid[150] = bid[149] + 0.0200                                     # a 200 pip jump up on tick 150
    ask = bid + 0.0002
    tmp = tempfile.mkdtemp(prefix="t646_")
    path = os.path.join(tmp, "TST.parquet")
    pq.write_table(pa.table({"time": pa.array(t.astype("datetime64[ns]")), "bid": bid, "ask": ask}), path, row_group_size=7)
    closes = sorted({int(t[0]), int(t[7]), int(t[119]), int(t[150]), int(t[199]), int(base - 5)})
    hends = sorted({int(base + 3600 * 10 ** 9), int(base - 10)})
    rc, rh = probe(path, closes, hends)
    check(rc[int(t[0])] is None, "the first tick of the tape has no previous tick")
    check(rc[int(base - 5)] is None, "a stamp not on the tape is None")
    r7 = rc[int(t[7])]
    check(r7 is not None and r7["n"] == 1 and abs(r7["pbid"][0] - bid[6]) < 1e-12 and r7["t_prev"] == int(t[6]), "the previous tick across a row-group boundary")
    r119 = rc[int(t[119])]
    check(r119 is not None and r119["n"] == 2 and r119["t_prev"] == int(t[118]), "two ticks with one stamp")
    j = close_side(rc[int(t[150])], 1, 0.0001)
    check(abs(j["J"] - 200.0) < 1e-6 and abs(j["pc"] - bid[150]) < 1e-12, "J of a buy close on the jump tick = 200 pip")
    js = close_side(rc[int(t[150])], -1, 0.0001)
    check(js["J"] < 0, "a sell's favourable move is down: the same jump is against it")
    check(rc[int(t[199])] is not None and rc[int(t[199])]["n"] == 1, "the last tick of the tape is found")
    h = rh[int(base + 3600 * 10 ** 9)]
    check(h is not None and abs(h[0] - bid[120]) < 1e-12, "hour end = the last tick strictly before it (tick 120 carries the stamp of tick 119, 3570 s)")
    check(rh[int(base - 10)] is None, "an hour end before the tape is None")

    # 2. the estimate: clean peers give q_nom; a planted 30 pip overshoot is recovered; a big-profit basket without a jump is clipped to J
    rows = []
    pip = 0.0001
    for i in range(40):
        jj = 0.2 if i % 2 else 0.4
        rows.append({"d": 1, "k": 2, "o": i * 10 ** 12, "c": i * 10 ** 12 + 5, "P": 2.0 * (12.0 + 0.1 * (i % 3)), "r": "tp", "J": jj,
                     "pc": 1.25, "pe": 1.249, "Me": 2.0 / (LEV * pip) * 1.249, "Fe": 0.0, "open_at_he": True, "hole": 1.0, "he": i * 10 ** 12})
    rows.append({"d": 1, "k": 2, "o": 41 * 10 ** 12, "c": 41 * 10 ** 12 + 5, "P": 2.0 * (12.1 + 30.0), "r": "tp", "J": 45.0, "pc": 1.25, "pe": 1.249,
                 "Me": None, "Fe": None, "open_at_he": False, "hole": 900.0, "he": 41 * 10 ** 12})
    rows.append({"d": 1, "k": 2, "o": 42 * 10 ** 12, "c": 42 * 10 ** 12 + 5, "P": 2.0 * (12.1 + 80.0), "r": "tp", "J": 3.0, "pc": 1.25, "pe": 1.249,
                 "Me": 2.0 / (LEV * pip) * 1.249, "Fe": 0.0, "open_at_he": True, "hole": 1.0, "he": 42 * 10 ** 12})
    st = estimate(rows, "EURUSD")
    check(all(abs(r["A"] - 2.0) < 1e-9 for r in rows), "USD-quoted A = margin * leverage * pip / price at the bar end = 2.0")
    check(st["a_ref"] == 1 and st["a_own"] == 41, "a basket opened in the closing hour takes its A from the neighbours")
    pl = rows[40]
    check(pl["q_nom"] is not None and abs(pl["ov"] - 30.0) < 0.15 and abs(pl["M"] - 60.0) < 0.3 and abs(pl["B"] - 90.0) < 1e-9, "planted 30 pip overshoot recovered, M = 60, bound B = 90")
    check(rows[40]["o"] == 41 * 10 ** 12 and rows[41]["o"] == 42 * 10 ** 12, "the estimate never overwrites the open stamp (the counterfactual keys on it)")
    check(abs(rows[41]["ov"] - 3.0) < 1e-9, "a large profit without a jump is clipped to J (the overshoot cannot exceed the tape move)")
    check(all(r["ov"] <= r["J"] + 1e-12 for r in rows[:40]), "clean baskets stay inside their J")
    rows2 = [dict(r, pc=1.25, pe=1.249) for r in rows[:5]]
    estimate(rows2, "EURCAD")
    check(abs(rows2[0]["A"] - rows2[0]["Me"] * LEV * pip / 1.25) < 1e-12, "a cross: A = margin * leverage * pip / close price")
    rows3 = [dict(r, k=(7 if i < 40 else 9)) for i, r in enumerate(rows)]
    st3 = estimate(rows3, "EURUSD")
    check(rows3[40]["k_used"] == 2 and abs(rows3[40]["ov"] - 30.0) < 0.15 and st3.get("q_wide", 0) >= 1, "a 9-knee basket without 9-knee peers borrows K 7")
    check(_nearest([0, 2, 4, 6, 8], 4, 2) == [2, 6] and _nearest([0, 2, 4], 5, 2) == [4, 2], "nearest neighbours exclude the basket itself")

    # 3. money: a counterfactual with no adjustment equals the run; removing the overshoot of a basket lowers income by exactly M
    import t508_floor_levers as F
    h0 = _ns("2020-01-06T00:00:00") // 10 ** 9
    hrs = [h0 + 3600 * i for i in range(24 * 30)]
    fl = [(-5000.0 if 300 <= i < 320 else -5.0) for i in range(len(hrs))]
    doc = {"window": ["2020-01-06", "2020-02-05"], "sides": {"long": {"hour_epoch": hrs, "floating_close": fl, "floating_min": fl, "margin_close": [10.0] * len(hrs)},
                                                            "short": {"hour_epoch": hrs, "floating_close": [0.0] * len(hrs), "floating_min": [0.0] * len(hrs), "margin_close": [0.0] * len(hrs)}},
           "cycles_raw": [{"direction": 1, "levels": 1, "open_time": "2020-01-%02dT01:00:00" % d, "close_time": "2020-01-%02dT02:00:00" % d, "profit": 10.0,
                           "closed": True, "close_reason": "tp"} for d in range(7, 28)]}
    doc["leg"] = {"hours": [(e, f, 10.0) for e, f in zip(hrs, fl)], "cycles": []}
    m0 = money(doc)
    k = (1, _ns("2020-01-10T01:00:00"), _ns("2020-01-10T02:00:00"))
    m1 = money(doc, adjust={k: 4.0})
    check(abs(m0["income"] - m1["income"] - 4.0) < 1e-9 and m0["trades"] == m1["trades"] == 21, "the counterfactual takes exactly M off the income, trades unchanged")
    check(m0["floor"] > 5000 and m0["bind"] == hrs[300], "the floor binds at the first hour of the planted -5000 floating")
    check(F._ep is not None, "t508 import")

    # 4. scoring on a stub: O1 MISS when one cell has 2 percent, O4 MISS when a floor moves
    def cell(s, e, m5, take, liq, f0, f1, half):
        return {"sym": s, "era": e, "M_gt": {1.0: m5, 5.0: m5, 20.0: 0.0}, "take_income": take, "money": {"income": liq, "floor": f0},
                "money_cf": {"floor": f1}, "m5_half_days": half, "bind_hits": []}
    C = {(s, e): cell(s, e, 1.0, 1000.0, 900.0, 100.0, 100.0, 1) for s in LIVE for e in ERAS}
    sc = {x[0]: x[3] for x in score(C)}
    check(sc["O1"] == "HIT" and sc["O2"] == "HIT" and sc["O4"] == "HIT" and sc["O3"] == "MISS", "stub: O1 O2 O4 hit, O3 miss on equal shares")
    C[("NZDCHF", "early")] = cell("NZDCHF", "early", 30.0, 1000.0, 900.0, 100.0, 104.0, 12)
    C[("AUDCAD", "ours")] = cell("AUDCAD", "ours", 0.1, 1000.0, -50.0, 100.0, 100.0, 1)
    sc = {x[0]: x[3] for x in score(C)}
    check(sc["O1"] == "MISS" and sc["O2"] == "MISS" and sc["O4"] == "MISS", "stub: 3.3 percent misses O1, 12 dates miss O2, a 4 percent floor move misses O4")
    check(sc["O3"] == "HIT", "stub: ours lower than both history eras")
    check(label("2015-01-15", [{"hole": 1.0, "c": _ns("2015-01-15T11:31:00")}]) == "SNB floor removal" and label("2021-03-08", [{"hole": 50 * 3600.0, "c": _ns("2021-03-08T00:05:00")}]).startswith("weekend")
          and label("2021-03-09", [{"hole": 300.0, "c": _ns("2021-03-09T10:00:00")}]).startswith("data hole")
          and label("2021-03-05", [{"hole": 0.2, "c": _ns("2021-03-05T15:30:00"), "M": 1.0}]).endswith("first Friday, US payrolls / Canada jobs (largest close 15:30)"), "event labels")
    mon = _ns("2021-03-08T00:05:00")
    check([hole_class({"c": mon, "hole": h}) for h in (50 * 3600.0, 3600.0, 120.0, 0.5)] == ["weekend", "tape hour", "hole 60s+", "continuous"]
          and hole_class({"c": _ns("2021-03-10T10:00:00"), "hole": 7 * 3600.0}) == "holiday", "hole classes")
    txt = "\n".join(t for (_o, _p, t, _w, _y) in score(C))
    check(all(ord(ch) < 128 for ch in txt), "the scoring text is ASCII")
    for f in fails:
        say("[t646 self-test] FAIL: " + f)
    say("[t646 self-test] %s (%d checks failed)" % ("OK" if not fails else "FAILED", len(fails)))
    return 0 if not fails else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--collect", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--stamp", default="")
    ap.add_argument("--only", default="", help="comma list of legs (collect / report)")
    ap.add_argument("--eras", default="", help="comma list of eras for --collect (early,mid,ours,valid)")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    syms = tuple(x for x in a.only.split(",") if x) or LIVE
    if a.collect:
        eras = tuple(x for x in a.eras.split(",") if x) or (ERAS + ("valid",))
        return cmd_collect(syms, eras, force=a.force)
    if a.report:
        return cmd_report(a.write, a.stamp or dt.datetime.now().strftime("%d.%m.%Y %H:%M (local clock)"), syms)
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
