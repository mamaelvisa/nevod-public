# -*- coding: utf-8 -*-
"""T-641 stage (0): THE SNB DAY (15.01.2015) IN THE RAW HISTORY RUNS - zero engine, existing documents and tapes only.

WHY. The common era views every pair comparison reads (scripts/t508_floor_levers.COMMON_ERA: early 2010-05-20..2014-12-01, mid
2015-01-20..2022-05-01) skip 2014-12-01..2015-01-20, i.e. the day the SNB dropped the EURCHF floor, while NZDCHF is one of the seven
live legs. The raw history runs of scripts/t485_reserve.run_history already pass that day (logs/t485_hist/<SYM>_<from>_<to>.json.gz),
so the size of the miss can be read before any farm run (accept of T-641, stage 0; the prediction predict_1103 is in docs/tasks.yaml).

WHAT IT ANSWERS, per leg of the seven:
  (a) why COMMON_ERA ends at 2014-12-01: the written sources (code comments, docs/journal, docs/findings_archive, git log -S) and the
      tape windows on D: that the runs had to fit (a run's tick window is [from, to + t470_history.GRACE_DAYS]);
  (b) the tape the raw run read - identified by its OWN tick count (doc["ticks"]) against every covering merged window, because a
      matching number is not the same input (T-241) - its tick count per UTC hour on 2015-01-14..16 and the largest jump between two
      consecutive ticks (the tape lives in the broker's server time, EET: UTC+2 in January, scripts/fetch_dukascopy_ticks);
  (c) from the raw run's hourly curves (t508 _leg / _window_leg / _row_of, the piggy floor of t354_short_ladder.piggy_capital over
      t268 withdrawal_machine mode tp): per side the floating and the margin at its worst hour of the week 2015-01-14..20, the engine's
      stop-out record and the piggy machine at the early view's floor, and the leg floor on 2010-05-20..{2014-12-01, 2015-01-14,
      2015-01-21, 2015-02-01} against the early common view;
  (d) the joint seven-leg floor on the same cuts against the early common view's joint floor, and the yearly income/floor against
      the T-629 tie band (0.02 of the base ratio).
The hourly curves and the COMMON_ERA dates are on the SERVER clock (the clock of the tape); the week is [2015-01-14, 2015-01-21) of that
clock. NZDUSD and USDJPY began their raw runs earlier (2008-02-01, 2009-07-20): their cut at 2010-05-20 carries open baskets in (the
t508 _window_leg way: floating carried in subtracted from income, the floor starts on the open baskets), and their early common view is
a separate clean-started run that ends 2014-12-01, so for them the raw cut to 2014-12-01 is printed beside it: the extension effect is
read raw against raw (same start state), the carry-in effect common against raw.

    python -X utf8 scripts/t641_snb_census.py --report --write docs/reports/T641_snb_census.txt
    python -X utf8 scripts/t641_snb_census.py --farm --write docs/reports/T641_snb_census.txt    # appends 'FARM, ONE CODE VINTAGE (03.11)'
    python -X utf8 scripts/t641_snb_census.py --self-test

table:ok - the tables are curve readings of existing documents, not farm arm cards (scripts/verdict_table.py reads card metrics);
every money row prints income and floor apart and the trades column. leg:ok - no lever is judged here: the per-leg rows ARE the answer.
"""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import io
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

LIVE = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
RAW = {"AUDCAD": ("2010-05-20", "2015-02-01"), "EURCAD": ("2010-05-20", "2015-02-01"), "EURUSD": ("2010-05-20", "2015-02-01"),
       "GBPCAD": ("2010-05-20", "2015-02-01"), "NZDCHF": ("2010-05-20", "2015-02-01"), "NZDUSD": ("2008-02-01", "2015-02-01"),
       "USDJPY": ("2009-07-20", "2016-01-10")}
CHF_LEGS = ("NZDCHF",)
A0 = "2010-05-20"                 # the early common start
CUTS = (("early_end", "2014-12-01"), ("pre_week", "2015-01-14"), ("post_week", "2015-01-21"), ("ext", "2015-02-01"))
WEEK = ("2015-01-14", "2015-01-21")          # [a, b) on the server clock = 2015-01-14..2015-01-20 inclusive
TAPE_UTC = ("2015-01-14", "2015-01-17")      # UTC days 14, 15, 16
SNB_UTC = "2015-01-15 09:30"                 # the SNB statement
TIE = 0.02                                   # T-629 tie band (share of the base ratio)
YEAR = 365.25 * 86400.0
HIST_DIR = os.path.join(ROOT, "logs", "t485_hist")
CACHE = r"<DATA>\tick_cache_duka_hist"
T508_LEGS_AT_D933 = ("NZDUSD", "EURCAD", "GBPCAD", "NZDCHF", "GBPCHF", "USDJPY", "USDCAD")   # the seven legs of the T-508 portfolio when COMMON_ERA was written


def _ep(s) -> int:
    if isinstance(s, (int, float)):
        return int(s)
    s = str(s)
    fmt = "%Y-%m-%d %H:%M" if len(s) > 10 else "%Y-%m-%d"
    return int(dt.datetime.strptime(s[:16] if len(s) > 10 else s[:10], fmt).replace(tzinfo=dt.timezone.utc).timestamp())


def _ep_full(s) -> int:
    """A cycle stamp ('2015-01-15T11:31:15.417000000' or '2015-01-15 11:31:15') to epoch seconds, to the second (t508._ep reads the date only)."""
    return int(dt.datetime.fromisoformat(str(s)[:19].replace("T", " ")).replace(tzinfo=dt.timezone.utc).timestamp())


def _ts(e, fmt="%Y-%m-%d %H:%M") -> str:
    return "-" if e is None else dt.datetime.fromtimestamp(int(e), dt.timezone.utc).strftime(fmt)


def pip_of(sym: str) -> float:
    return 0.01 if sym.upper().endswith("JPY") else 0.0001


# ----------------------------------------------------------------------------- clock
def server_to_utc(server: dt.datetime) -> dt.datetime:
    """The tape's server time (EET with the European DST rule, scripts/fetch_dukascopy_ticks.broker_offset_hours, a function of UTC)
    back to UTC, by trying the two possible shifts (the inverse the feed repairer uses, duka_repair_gaps.utc_jobs_for)."""
    import fetch_dukascopy_ticks as F
    for shift in (2, 3):
        u = server - dt.timedelta(hours=shift)
        if F.broker_offset_hours(u) == shift:
            return u
    return server - dt.timedelta(hours=2)


def utc_to_server(u: dt.datetime) -> dt.datetime:
    import fetch_dukascopy_ticks as F
    return u + dt.timedelta(hours=F.broker_offset_hours(u))


# ----------------------------------------------------------------------------- (a) the source of 2014-12-01
def _grep_lines(paths, pattern, words, limit=12) -> list:
    out = []
    rx = re.compile(pattern)
    wx = re.compile(words, re.I)
    for p in paths:
        try:
            with io.open(p, encoding="utf-8", errors="replace") as f:
                for i, ln in enumerate(f, 1):
                    if rx.search(ln) and wx.search(ln):
                        out.append("%s:%d: %s" % (os.path.relpath(p, ROOT).replace("\\", "/"), i, ln.strip()[:260]))
                        if len(out) >= limit:
                            return out
        except OSError:
            continue
    return out


def _merges(sym: str, cache: str = CACHE) -> list:
    """[(from, to, verified)] of the symbol's merged tick windows longer than a year on the cache drive."""
    from python_bridge import tick_cache as TC
    out = []
    if not os.path.isdir(cache):
        return out
    for name in sorted(os.listdir(cache)):
        m = TC._CACHE_FILENAME_RE.match(name)
        if not m or m.group(1) != sym:
            continue
        a, b = m.group(2), m.group(3)
        if (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days < 366:
            continue
        ver = None
        try:
            with io.open(os.path.join(cache, name) + ".quality.json", encoding="utf-8") as f:
                ver = bool(json.load(f).get("verified"))
        except (OSError, ValueError):
            pass
        out.append((a, b, ver))
    return out


def seam_of(d0: str, d1: str, merges: list, grace_days: int) -> dict:
    """Whether a run [d0, d1) sits against a tape seam: the signed merges that hold its tick window [d0, d1 + grace]; the largest end M
    among them; seam = a run one calendar month longer would NOT fit any of them (its window end lies past M)."""
    tail = dt.date.fromisoformat(d1) + dt.timedelta(days=grace_days)
    hold = [(a, b) for a, b, v in merges if v and a <= d0 and b >= tail.isoformat()]
    if not hold:
        return {"holds": [], "max_end": None, "seam": None}
    m = max(b for _a, b in hold)
    nd = dt.date.fromisoformat(d1)
    nxt = (nd.replace(day=1) + dt.timedelta(days=32)).replace(day=1)
    longer_tail = (nxt + dt.timedelta(days=grace_days)).isoformat()
    return {"holds": hold, "max_end": m, "seam": longer_tail > m}


def source_census(log=print) -> dict:
    """(a): written sources plus the computed tape-seam test of the leg that set the common end."""
    import t470_history as H
    R = {"git": [], "comment": [], "journal": [], "legs": {}, "setter": None}
    try:
        p = subprocess.run(["git", "log", "-S", '"2014-12-01"', "--format=%h %ad %s", "--date=iso", "--", "scripts/t508_floor_levers.py"],
                           cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        R["git"] = [ln[:220] for ln in p.stdout.splitlines() if ln.strip()][-3:]
    except (OSError, subprocess.SubprocessError) as exc:
        R["git"] = ["git log failed: %s" % exc]
    R["comment"] = _grep_lines([os.path.join(ROOT, "scripts", "t508_floor_levers.py")], r"COMMON|common window|ОБЩ", r"COMMON_ERA|windows of the portfolio|common part", 6)
    jdir = os.path.join(ROOT, "docs", "journal")
    fdir = os.path.join(ROOT, "docs", "findings_archive")
    files = sorted(os.path.join(d, f) for d in (jdir, fdir) if os.path.isdir(d) for f in os.listdir(d) if f.endswith(".md"))
    files.append(os.path.join(ROOT, "docs", "FINDINGS.md"))
    R["journal"] = _grep_lines(files, r"2014-12-01", r"причин|почему|because|reason|SNB|СНБ|шов|seam|не записан", 10)
    R["gauntlet"] = _grep_lines([os.path.join(ROOT, "scripts", "t470_gauntlet.py")], r"2008-2015", r"merge", 3)
    # the seven legs of T-508 when COMMON_ERA was written: their early-era picks (the longest early window, t508 _era_pick) and the minimum end
    import t508_floor_levers as F
    for sym in T508_LEGS_AT_D933:
        try:
            pk = F._era_pick(F.era_docs(sym, with_cards=False)).get("early")
        except Exception as exc:                  # a missing document is named, never fabricated
            log("[t641] %s: %s" % (sym, exc))
            pk = None
        if pk is None:
            continue
        R["legs"][sym] = {"window": tuple(pk["window"])}
    if R["legs"]:
        setter = min(R["legs"], key=lambda s: R["legs"][s]["window"][1])
        w = R["legs"][setter]["window"]
        R["setter"] = setter
        R["setter_window"] = w
        R["setter_merges"] = _merges(setter)
        R["setter_seam"] = seam_of(w[0], w[1], R["setter_merges"], H.GRACE_DAYS)
        R["grace"] = H.GRACE_DAYS
        R["warmup"] = H.WARMUP_DAYS
    return R


# ----------------------------------------------------------------------------- (b) the tape
def _row_groups(pf, lo, hi):
    """Row groups of the parquet whose time range meets [lo, hi], split into wholly inside and partly inside."""
    import numpy as np
    ti = pf.schema_arrow.get_field_index("time")
    whole, part = [], []
    for i in range(pf.metadata.num_row_groups):
        st = pf.metadata.row_group(i).column(ti).statistics
        mn, mx = np.datetime64(st.min, "ns"), np.datetime64(st.max, "ns")
        if mx < lo or mn > hi:
            continue
        (whole if (mn >= lo and mx <= hi) else part).append(i)
    return whole, part


def count_ticks(path: str, lo, hi) -> int:
    """Ticks of the parquet with lo <= time <= hi (inclusive: the bounds of tick_cache's slice, searchsorted left/right), reading only
    the row groups that straddle a bound."""
    import numpy as np
    import pyarrow.parquet as pq
    lo, hi = np.datetime64(lo, "ns"), np.datetime64(hi, "ns")
    pf = pq.ParquetFile(path)
    whole, part = _row_groups(pf, lo, hi)
    n = sum(pf.metadata.row_group(i).num_rows for i in whole)
    if part:
        t = pf.read_row_groups(part, columns=["time"]).column("time").to_numpy()
        n += int(((t >= lo) & (t <= hi)).sum())
    return n


def read_slice(path: str, lo, hi):
    """(times ns, bid, ask) with lo <= time < hi."""
    import numpy as np
    import pyarrow.parquet as pq
    lo, hi = np.datetime64(lo, "ns"), np.datetime64(hi, "ns")
    pf = pq.ParquetFile(path)
    whole, part = _row_groups(pf, lo, hi)
    idx = sorted(whole + part)
    if not idx:
        return np.array([], dtype="datetime64[ns]"), np.array([]), np.array([])
    tb = pf.read_row_groups(idx, columns=["time", "bid", "ask"])
    t = tb.column("time").to_numpy()
    b = tb.column("bid").to_numpy()
    a = tb.column("ask").to_numpy()
    k = (t >= lo) & (t < hi)
    return t[k], b[k], a[k]


def tape_candidates(sym: str, d0: str, d1: str, grace: int, cache: str = CACHE) -> list:
    """Every merged window of the symbol on the cache drive that covers the run's tick window [d0, d1 + grace]."""
    from python_bridge import tick_cache as TC
    tail = (dt.date.fromisoformat(d1) + dt.timedelta(days=grace)).isoformat()
    out = []
    for name in sorted(os.listdir(cache)):
        m = TC._CACHE_FILENAME_RE.match(name)
        if m and m.group(1) == sym and m.group(2) <= d0 and m.group(3) >= tail:
            out.append(os.path.join(cache, name))
    return out


def tape_stats(sym: str, t, b, a) -> dict:
    """Per UTC hour tick counts of the UTC days in TAPE_UTC, the largest bid jump between consecutive ticks (pips, both stamps in UTC,
    the time gap), the largest time gap on the SNB day, and the SNB day's bid range."""
    import numpy as np
    pip = pip_of(sym)
    srv = t.astype("datetime64[s]").astype("int64")
    # server -> UTC per tick: the shift is constant inside these January days, but it is computed, not assumed
    shift = {}
    utc = np.empty_like(srv)
    for i, s in enumerate(srv):
        hkey = int(s) // 3600
        if hkey not in shift:
            sd = dt.datetime.fromtimestamp(hkey * 3600, dt.timezone.utc).replace(tzinfo=None)
            shift[hkey] = int((sd - server_to_utc(sd)).total_seconds())
        utc[i] = s - shift[hkey]
    days = []
    d = dt.date.fromisoformat(TAPE_UTC[0])
    while d < dt.date.fromisoformat(TAPE_UTC[1]):
        base = _ep(d.isoformat())
        cnt = [int(((utc >= base + h * 3600) & (utc < base + (h + 1) * 3600)).sum()) for h in range(24)]
        days.append((d.isoformat(), cnt))
        d += dt.timedelta(days=1)
    out = {"n": int(len(t)), "days": days, "shift_hours": sorted({v // 3600 for v in shift.values()})}
    if len(b) >= 2:
        db = np.abs(np.diff(b))
        j = int(np.argmax(db))
        out["jump"] = {"pips": float(db[j] / pip), "from": int(utc[j]), "to": int(utc[j + 1]), "bid0": float(b[j]), "bid1": float(b[j + 1]),
                       "gap_s": float((t[j + 1] - t[j]) / np.timedelta64(1, "ms")) / 1000.0,
                       "spread1_pips": float((a[j + 1] - b[j + 1]) / pip)}
    s0, s1 = _ep("2015-01-15"), _ep("2015-01-16")
    k = np.where((utc >= s0) & (utc < s1))[0]
    if len(k) >= 2:
        gaps = np.diff(utc[k])
        g = int(np.argmax(gaps))
        out["day_gap"] = {"minutes": float(gaps[g]) / 60.0, "from": int(utc[k][g]), "to": int(utc[k][g + 1])}
        out["day_range_pips"] = float((b[k].max() - b[k].min()) / pip)
        out["day_hi"], out["day_lo"] = float(b[k].max()), float(b[k].min())
        out["empty_hours_snb_day"] = [h for h, c in enumerate(days[1][1]) if c == 0] if len(days) > 1 else None
    return out


def tape_census(docs: dict, log=print) -> dict:
    """(b) for every leg: which covering window the raw run read (doc ticks against each candidate's count on the run's tick window),
    the stats of that tape, and the same three days from the monthly January file (another file glued from the same months)."""
    import t470_history as H
    from python_bridge import tick_cache as TC
    R = {}
    lo_srv = utc_to_server(dt.datetime.fromisoformat(TAPE_UTC[0]))
    hi_srv = utc_to_server(dt.datetime.fromisoformat(TAPE_UTC[1]))
    for sym, doc in docs.items():
        d0, d1 = doc["window"]
        tail = (dt.date.fromisoformat(d1) + dt.timedelta(days=H.GRACE_DAYS)).isoformat()
        cands = []
        for p in tape_candidates(sym, d0, d1, H.GRACE_DAYS):
            n = count_ticks(p, d0, tail)
            cands.append((os.path.basename(p), n, n == doc.get("ticks")))
        same = [c for c in cands if c[2]]
        rule = TC._find_covering_window(sym, dt.datetime.fromisoformat(d0), dt.datetime.fromisoformat(tail), H.CACHE)
        used = os.path.join(CACHE, same[0][0]) if len(same) == 1 else rule
        t, b, a = read_slice(used, lo_srv, hi_srv)
        st = tape_stats(sym, t, b, a)
        mon = [os.path.join(CACHE, f) for f in sorted(os.listdir(CACHE)) if f.startswith(sym + "_2015-01-01_2015-02-01_") and f.endswith(".parquet")]
        mstat = None
        if mon:
            tm, bm, am = read_slice(mon[0], lo_srv, hi_srv)
            mstat = {"file": os.path.basename(mon[0]), "n": int(len(tm)),
                     "same_ticks": bool(len(tm) == len(t) and (tm == t).all() and (bm == b).all() and (am == a).all())}
        conv = H.conv_pair(sym)
        cstat = None
        if conv:
            cp = TC._find_covering_window(conv, dt.datetime.fromisoformat(d0), dt.datetime.fromisoformat(tail), H.CACHE)
            if cp:
                tc_, bc, ac = read_slice(cp, lo_srv, hi_srv)
                cstat = dict(tape_stats(conv, tc_, bc, ac), file=os.path.basename(cp), sym=conv)
        R[sym] = {"doc_ticks": doc.get("ticks"), "candidates": cands, "rule_pick": os.path.basename(rule) if rule else None,
                  "used": os.path.basename(used) if used else None, "identified": len(same) == 1, "stats": st, "monthly": mstat, "conv": cstat}
        log("[t641] tape %s: %s, identified %s, %d ticks in the three UTC days" % (sym, R[sym]["used"], R[sym]["identified"], st["n"]))
    return R


# ----------------------------------------------------------------------------- (c) legs
def load_raw(sym: str) -> dict:
    d0, d1 = RAW[sym]
    p = os.path.join(HIST_DIR, "%s_%s_%s.json.gz" % (sym, d0, d1))
    with gzip.open(p, "rt", encoding="utf-8") as f:
        doc = json.load(f)
    doc["_path"] = p
    doc.setdefault("tape", "duka")
    return doc


def early_view(sym: str) -> dict:
    """The early COMMON view exactly as T-629 / T-635 read it (t508 _era_views, strict)."""
    import t508_floor_levers as F
    return F._era_views(F.era_docs(sym, with_cards=False))["early"]


def window_row(doc: dict, a: int, b: int) -> dict:
    """t508 _window_leg + _row_of on [a, b): income = closed + terminal floating - floating carried in at a; piggy floor; trades."""
    import t508_floor_levers as F
    leg = F._window_leg(doc, a, b)
    r = F._row_of(leg, (b - a) / YEAR)
    r["leg"] = leg
    return r


def machine(leg: dict, capital: float) -> dict:
    import t268_mutual_aid as M
    return M.withdrawal_machine({"X": leg}, capital=capital, mode="tp")


def binding_at(leg: dict, floor: float):
    """The hour at which the piggy machine dies with 0.999 of the floor: where the floor binds."""
    if not floor or floor == float("inf"):
        return None
    return machine(leg, 0.999 * floor).get("dead_at")


def week_sides(doc: dict, a: int, b: int) -> dict:
    """Per side in [a, b): the worst hour by the carried hour-close floating, its floating, its intra-hour minimum (floating_min),
    its margin; the floating and margin at the first hour of the window. Plus the combined worst hour."""
    import t508_floor_levers as F
    import closed_hours as CH
    out = {}
    for s in ("long", "short"):
        lg = F._leg(doc, keep=(s,))
        sd = doc["sides"][s]
        ep = sd["hour_epoch"] or []
        fmin = CH.carried_min(sd.get("floating_min") or [], sd.get("floating_close") or [])
        pos = {int(e): i for i, e in enumerate(ep)}
        hs = [h for h in lg["hours"] if a <= h[0] < b]
        if not hs:
            out[s] = None
            continue
        w = min(hs, key=lambda h: h[1])
        i = pos.get(int(w[0]))
        wm = min(((h[0], fmin[pos[h[0]]]) for h in hs if pos.get(h[0]) is not None and pos[h[0]] < len(fmin)), key=lambda x: x[1], default=(None, None))
        out[s] = {"start_fl": hs[0][1], "start_mg": hs[0][2], "worst_at": w[0], "worst_fl": w[1], "worst_mg": w[2],
                  "worst_fmin": fmin[i] if i is not None and i < len(fmin) else None, "min_intra": wm[1], "min_intra_at": wm[0]}
    full = [h for h in F._leg(doc)["hours"] if a <= h[0] < b]
    if full:
        w = min(full, key=lambda h: h[1])
        out["both"] = {"worst_at": w[0], "worst_fl": w[1], "worst_mg": w[2], "start_fl": full[0][1]}
    return out


def carry_in(doc: dict, a: int) -> dict:
    """Per side the floating carried in at `a` and the baskets open across it (opened before a, closed at or after a or never)."""
    import t508_floor_levers as F
    out = {}
    for s, want in (("long", 1), ("short", -1)):
        lg = F._leg(doc, keep=(s,))
        before = [h for h in lg["hours"] if h[0] < a]
        n = 0
        for c in doc.get("cycles_raw") or []:
            if c.get("direction") != want or not c.get("open_time"):
                continue
            o = _ep_full(c["open_time"])
            ce = _ep_full(c["close_time"]) if c.get("close_time") else None
            if o < a and (ce is None or ce >= a or not c.get("closed")):
                n += 1
        out[s] = {"fl0": before[-1][1] if before else 0.0, "open": n}
    return out


def stopped(doc: dict):
    so = doc.get("stop_out")
    if isinstance(so, dict):
        return bool((so.get("outcome") or {}).get("stopped_out"))
    return bool(so) if so is not None else None


def leg_census(sym: str, raw: dict, early: dict, log=print) -> dict:
    A = _ep(A0)
    E = _ep("2014-12-01")
    R = {"sym": sym, "raw_window": raw["window"], "early_window": early["window"], "early_path": os.path.relpath(early.get("_path", ""), ROOT).replace("\\", "/"),
         "early_is_raw": early.get("_path") == raw.get("_path"), "engine_stop_out": stopped(raw), "deposit": raw.get("deposit")}
    ce = window_row(early, A, E)
    R["common"] = {k: ce[k] for k in ("income", "floor", "trades", "yearly", "carried")}
    R["common"]["bind"] = binding_at(ce["leg"], ce["floor"])
    R["cuts"] = {}
    for name, d in CUTS:
        r = window_row(raw, A, _ep(d))
        R["cuts"][name] = {k: r[k] for k in ("income", "floor", "trades", "yearly", "carried")}
        R["cuts"][name]["bind"] = binding_at(r["leg"], r["floor"])
        if name == "ext":
            m = machine(r["leg"], ce["floor"])
            R["at_common_floor"] = {"alive": m["alive"] > 0, "dead_at": m.get("dead_at"), "worst_level": m.get("worst_level")}
            R["ext_leg"] = r["leg"]
    R["carry"] = carry_in(raw, A) if raw["window"][0] < A0 else None
    if not R["early_is_raw"]:
        # the clean run's curves go on past its window end to the end of its tick grace: no basket OPENS after date_to, the open ones are
        # marked to market (and may still close at their take) - an estimate of the first weeks of the gap from the clean start state
        t1 = int(early["sides"]["long"]["hour_epoch"][-1]) + 3600
        r = window_row(early, A, t1)
        R["clean_tail"] = {k: r[k] for k in ("income", "floor", "trades", "yearly", "carried")}
        R["clean_tail"]["bind"] = binding_at(r["leg"], r["floor"])
        R["clean_tail"]["to"] = t1
    R["week"] = week_sides(raw, _ep(WEEK[0]), _ep(WEEK[1]))
    log("[t641] %s: common floor %.0f, ext floor %.0f, week buy %.0f sell %.0f" % (
        sym, R["common"]["floor"], R["cuts"]["ext"]["floor"], (R["week"]["long"] or {}).get("worst_fl", 0.0), (R["week"]["short"] or {}).get("worst_fl", 0.0)))
    return R


# ----------------------------------------------------------------------------- (d) joint
def joint_row(legs: list, years: float) -> dict:
    import t508_floor_levers as F
    jl = F._joint_leg(legs)
    r = F._row_of(jl, years)
    r["leg"] = jl
    return r


def joint_census(raws: dict, earlies: dict, log=print) -> dict:
    import t508_floor_levers as F
    A = _ep(A0)
    E = _ep("2014-12-01")
    syms = list(raws)
    R = {}
    legs_c = [F._window_leg(earlies[s], A, E) for s in syms]
    c = joint_row(legs_c, (E - A) / YEAR)
    R["common"] = {k: c[k] for k in ("income", "floor", "trades", "yearly", "carried")}
    R["common"]["bind"] = binding_at(c["leg"], c["floor"])
    R["cuts"] = {}
    for name, d in CUTS:
        b = _ep(d)
        r = joint_row([F._window_leg(raws[s], A, b) for s in syms], (b - A) / YEAR)
        R["cuts"][name] = {k: r[k] for k in ("income", "floor", "trades", "yearly", "carried")}
        R["cuts"][name]["bind"] = binding_at(r["leg"], r["floor"])
        if name == "ext":
            m = machine(r["leg"], c["floor"])
            R["at_common_floor"] = {"alive": m["alive"] > 0, "dead_at": m.get("dead_at"), "worst_level": m.get("worst_level")}
            # who digs the joint worst hour of the week
            wa, wb = _ep(WEEK[0]), _ep(WEEK[1])
            hs = [h for h in r["leg"]["hours"] if wa <= h[0] < wb]
            if hs:
                w = min(hs, key=lambda h: h[1])
                share = {}
                for s in syms:
                    for side in ("long", "short"):
                        lg = F._leg(raws[s], keep=(side,))
                        at = [h[1] for h in lg["hours"] if h[0] <= w[0]]
                        share[(s, side)] = at[-1] if at else 0.0
                R["week_worst"] = {"at": w[0], "fl": w[1], "mg": w[2], "start_fl": hs[0][1], "share": share}
            # the worst joint hour of the whole ext window, for the binding comparison
            ww = min(r["leg"]["hours"], key=lambda h: h[1])
            R["ext_worst"] = {"at": ww[0], "fl": ww[1]}
        log("[t641] joint %s: floor %.0f yearly %.3f" % (name, r["floor"], r["yearly"] or 0.0))
    # THE CLEAN-START PROXY (an ESTIMATE, not a measurement): every leg from a flat account at 2010-05-20
    R["proxy"], R["proxy_how"] = {}, {}
    for name, d in CUTS:
        b = _ep(d)
        legs = []
        for s in syms:
            lg, how = proxy_leg(raws[s], earlies[s], A, b)
            legs.append(lg)
            R["proxy_how"][s] = how
        r = joint_row(legs, (b - A) / YEAR)
        R["proxy"][name] = {k: r[k] for k in ("income", "floor", "trades", "yearly", "carried")}
        R["proxy"][name]["bind"] = binding_at(r["leg"], r["floor"])
        log("[t641] joint proxy %s: floor %.0f yearly %.3f" % (name, r["floor"], r["yearly"] or 0.0))
    return R


def proxy_leg(raw: dict, early: dict, a: int, b: int) -> tuple:
    """(leg cut to [a, b) from a FLAT start, how it was built). A leg whose early view IS its raw run: the raw cut. A raw run that carries
    no open basket into a (USDJPY): the raw cut (flat start; its path is not the clean run's bit for bit). A raw run that carries baskets in
    (NZDUSD, a sell basket open since 2009): the CLEAN run up to the end of its curves (its window plus the marked tail, no basket opening
    after its date_to), then the raw run's BUY side only - legitimate only where the two buy sides are the same basket (checked on the
    overlap, the max difference is returned) - with the sell side assumed flat from there (the clean sell side is 0 at its last hour). An
    ESTIMATE; the farm run of T-641 step (1) is the measurement."""
    import t508_floor_levers as F
    if early.get("_path") == raw.get("_path"):
        return F._window_leg(raw, a, b), "raw cut (the early view is this run)"
    ci = carry_in(raw, a)
    if all(ci[s]["open"] == 0 and abs(ci[s]["fl0"]) < 1e-9 for s in ci):
        return F._window_leg(raw, a, b), "raw cut (no basket carried in at the start)"
    clean = F._leg(early)
    t1 = int(early["sides"]["long"]["hour_epoch"][-1]) + 3600
    rl = F._leg(raw, keep=("long",))
    cl = {h[0]: h[1] for h in F._leg(early, keep=("long",))["hours"]}
    ov = [abs(h[1] - cl[h[0]]) for h in rl["hours"] if h[0] in cl and t1 - 120 * 86400 <= h[0] < t1]
    hours = [h for h in clean["hours"] if a <= h[0] < min(b, t1)] + [h for h in rl["hours"] if t1 <= h[0] < b]
    cyc = [c for c in clean["cycles"] if a <= c[0] < min(b, t1)] + [c for c in rl["cycles"] if t1 <= c[0] < b]
    how = "clean run to %s (window + marked tail), then raw buy side only, sell side flat; buy-side overlap max |diff| %.2f over %d hours of the last 120 days" % (
        _ts(t1), max(ov) if ov else float("nan"), len(ov))
    return {"hours": hours, "cycles": sorted(cyc), "fl0": 0.0, "carried": False}, how


def tie_word(base, arm, tie=TIE) -> str:
    import t629_side_burden as T
    return T.verdict(base, arm, tie)


# ----------------------------------------------------------------------------- predictions
def score(src: dict, tape: dict, legs: dict, joint: dict) -> list:
    out = []
    seam = (src.get("setter_seam") or {}).get("seam")
    out.append(("S1", "COMMON_ERA ends at 2014-12-01 by choice (a margin), not a tape seam",
                "miss" if seam else ("hit" if seam is False else "n/a"),
                "the end is the minimum early end of the T-508 legs, set by %s %s..%s; signed merges holding its tick window %s, one month longer would %s fit"
                % (src.get("setter"), *(src.get("setter_window") or ("?", "?")), (src.get("setter_seam") or {}).get("holds"), "NOT" if seam else "still")))
    nz = (tape.get("NZDCHF") or {}).get("stats") or {}
    j = nz.get("jump") or {}
    empty = nz.get("empty_hours_snb_day")
    every = empty == []
    big = j.get("pips", 0.0) > 1000.0
    near = j.get("from") is not None and _ep("2015-01-15 09:00") <= j["from"] <= _ep("2015-01-15 10:30")
    out.append(("S2", "NZDCHF tape: ticks every UTC hour of 15.01 AND one consecutive-tick jump > 1000 pips near 09:30 UTC",
                "hit" if (every and big and near) else "miss",
                "empty UTC hours on 15.01: %s; largest jump %.1f pips %s -> %s UTC (gap %.0f s)" % (
                    empty, j.get("pips", float("nan")), _ts(j.get("from"), "%H:%M:%S"), _ts(j.get("to"), "%H:%M:%S"), j.get("gap_s", float("nan")))))
    L = legs.get("NZDCHF")
    if L:
        wb = -((L["week"].get("long") or {}).get("worst_fl") or 0.0)
        cf = L["common"]["floor"]
        out.append(("S3", "NZDCHF buy-side floating at its worst hour of 14..20.01 larger than the whole NZDCHF early-view floor",
                    "hit" if wb > cf else "miss", "buy worst floating -%.0f at %s against the early floor %.0f (x%.2f)" % (wb, _ts(L["week"]["long"]["worst_at"]), cf, wb / cf if cf else float("nan"))))
    rows = []
    ok = True
    for s, L in legs.items():
        if s in CHF_LEGS:
            continue
        p, w = L["cuts"]["pre_week"]["floor"], L["cuts"]["post_week"]["floor"]
        ch = (w - p) / p if p else float("nan")
        ok = ok and abs(ch) < 0.05
        rows.append("%s %+.1f%%" % (s, 100 * ch))
    out.append(("S4", "every leg without CHF moves its own floor by less than 5 percent over the week (floor to 21.01 against floor to 14.01, same start)",
                "hit" if ok else "miss", ", ".join(rows)))
    jc, jx = joint["common"]["floor"], joint["cuts"]["ext"]["floor"]
    je = joint["cuts"]["early_end"]["floor"]
    px = (joint.get("proxy") or {}).get("ext", {}).get("floor")
    pe = (joint.get("proxy") or {}).get("early_end", {}).get("floor")
    letter = jx > 1.10 * jc
    mech = (jx - je) > 0.10 * jc                     # the part of the excess the two months themselves add, same start state
    out.append(("S5", "joint 7-leg floor 2010-05-20..2015-02-01 more than 10 percent above the early common view's joint floor (so step (1) is needed)",
                ("hit by the letter, miss by the mechanism" if letter and not mech else ("hit" if letter else "miss")),
                "raw ext %.0f against the early view %.0f (%+.1f%%); but raw ..2014-12-01 is already %.0f (%+.1f%%: the NZDUSD carry-in), the two months add %+.0f "
                "on the same start; clean-start proxy ..2015-02-01 %s against proxy ..2014-12-01 %s" % (
                    jx, jc, 100 * (jx - jc) / jc if jc else float("nan"), je, 100 * (je - jc) / jc if jc else float("nan"), jx - je,
                    _f(px), _f(pe))))
    return out


# ----------------------------------------------------------------------------- report
def _f(x, nd=0):
    return "-" if x is None else ("%.*f" % (nd, x))


def render(src: dict, tape: dict, legs: dict, joint: dict, scores: list) -> str:
    o = io.StringIO()
    p = lambda *a: print(*a, file=o)                     # noqa: E731
    p("T-641 STAGE 0: THE SNB DAY 15.01.2015 IN THE RAW HISTORY RUNS (zero engine: saved run documents and the tick tapes on D:)")
    p("ПРОИСХОЖДЕНИЕ: scripts/t641_snb_census.py --report, %s; raw runs logs/t485_hist/<SYM>_<from>_<to>.json.gz (t485_reserve.run_history, deposit 1e7);" % dt.datetime.now().strftime("%Y-%m-%d %H:%M"))
    p("  early common view = t508_floor_levers._era_views (strict) as T-629/T-635 read it; money = t508 _window_leg/_row_of: liquidation income minus the")
    p("  floating carried in at the cut start, piggy floor (t354_short_ladder.piggy_capital over t268 withdrawal_machine mode tp, lab view: leverage 500,")
    p("  stop-out 50); yearly = income per year / floor; tie band %.0f percent of the base ratio (t629 verdict)." % (100 * TIE))
    p("  CLOCK: hourly curves, COMMON_ERA dates and the week [2015-01-14, 2015-01-21) are on the SERVER clock of the tape (EET, UTC+2 in January);")
    p("  the tape tables below are converted to UTC (the SNB statement %s UTC = 11:30 server)." % SNB_UTC)
    p("")
    p("(a) WHY COMMON_ERA ENDS AT 2014-12-01")
    p("  git log -S on scripts/t508_floor_levers.py (oldest last): ")
    for ln in src.get("git") or []:
        p("    " + ln)
    p("  code comments next to COMMON_ERA:")
    for ln in src.get("comment") or ["    not found"]:
        p("    " + ln)
    p("  docs/journal + docs/findings_archive + FINDINGS lines naming 2014-12-01 with a reason word:")
    for ln in src.get("journal") or ["    not found"]:
        p("    " + ln)
    for ln in src.get("gauntlet") or []:
        p("    " + ln)
    if src.get("setter"):
        p("  computed: early-era picks (t508 _era_pick, longest early window) of the seven T-508 legs when COMMON_ERA was written (commit d933c74c):")
        p("    " + ", ".join("%s %s..%s" % (s, v["window"][0], v["window"][1]) for s, v in src["legs"].items()))
        sm = src["setter_seam"]
        p("    minimum end = %s (%s). Its run's tick window is [from, to + %d days] (t470_history.GRACE_DAYS); the signed merges of %s on D: longer than a year:"
          % (src["setter_window"][1], src["setter"], src["grace"], src["setter"]))
        p("    " + ", ".join("%s..%s%s" % (a, b, "" if v else " (unsigned)") for a, b, v in src["setter_merges"]))
        p("    merges holding the run: %s; a run one month longer would %s fit -> %s" % (
            sm["holds"], "NOT" if sm["seam"] else "still", "a TAPE SEAM" if sm["seam"] else "not a seam"))
        p("  ANSWER: not a written choice. COMMON_ERA['early'] end = the earliest early-era end among the T-508 legs of 01.10, and that is GBPCHF's run")
        p("  2008-02-01..2014-12-01, which had to fit inside the GBPCHF tape merge 2008-01-01..2015-01-01 (T-470 28.09 cut the history into the merges")
        p("  2008-2015 and 2015-2022, scripts/t470_gauntlet.py) with its 21-day tick grace: 2014-12-01 + 21 d = 2014-12-22 fits, 2015-01-01 + 21 d does")
        p("  not. The mid start 2015-01-20 is the start of GBPCHF's and USDJPY's mid runs on the 2015-01-01..2022-06-01 merges (consistent with the")
        p("  %d-day bar warm-up, t470_history.WARMUP_DAYS; no written reason found). GBPCHF is not a live leg: the seven live legs inherited the gap." % src["warmup"])
        p("  The journal of 03.10 already says the reason was nowhere written (line above). Source: the tape-merge boundary, by computation; text: not found.")
    p("")
    p("(b) THE TAPE OF EACH RAW RUN, 2015-01-14..16 UTC")
    p("  identification: the raw run's own tick count doc['ticks'] against every merged window covering the run's tick window [from, to + 21 d]")
    for sym, T in tape.items():
        p("  %s: doc ticks %s; candidates: %s; tick-cache rule picks %s; read: %s%s" % (
            sym, T["doc_ticks"], "; ".join("%s %d%s" % (c[0], c[1], " = doc" if c[2] else "") for c in T["candidates"]), T["rule_pick"], T["used"],
            "" if T["identified"] else "  (NOT identified by count - the rule's pick is read)"))
        if T["monthly"]:
            p("     monthly file %s on the same three days: %d ticks, identical ticks %s" % (T["monthly"]["file"], T["monthly"]["n"], T["monthly"]["same_ticks"]))
    p("")
    p("  ticks per UTC hour (00..23), server->UTC shift %s h" % sorted({h for T in tape.values() for h in T["stats"]["shift_hours"]}))
    shown = set()
    for sym, T in tape.items():
        for d, cnt in T["stats"]["days"]:
            p("  %-7s %s %s" % (sym, d[5:], " ".join("%5d" % c for c in cnt)))
        if T["conv"] and T["conv"]["sym"] not in shown:
            shown.add(T["conv"]["sym"])
            for d, cnt in T["conv"]["days"]:
                p("  %-7s %s %s  (conversion pair of %s, %s)" % (T["conv"]["sym"], d[5:], " ".join("%5d" % c for c in cnt), sym, T["conv"]["file"]))
    p("")
    p("  %-7s %9s  %-17s %-17s %9s %9s %8s %8s | 15.01: %8s %-11s %8s %s" % ("tape", "jump pip", "from UTC", "to UTC", "bid0", "bid1", "gap s", "spr pip",
                                                                         "max gap", "at UTC", "range", "empty UTC hours"))
    convs = {}
    for T in tape.values():
        if T["conv"] and T["conv"]["sym"] not in convs:
            convs[T["conv"]["sym"]] = T["conv"]
    for sym, T in list(tape.items()) + [(k + "*", {"stats": v}) for k, v in convs.items()]:
        st = T["stats"]
        j = st.get("jump") or {}
        g = st.get("day_gap") or {}
        p("  %-7s %9.1f  %-17s %-17s %9.5f %9.5f %8.1f %8.1f | %6.1f min %-11s %8.0f %s" % (
            sym, j.get("pips", float("nan")), _ts(j.get("from"), "%m-%d %H:%M:%S"), _ts(j.get("to"), "%m-%d %H:%M:%S"), j.get("bid0", float("nan")),
            j.get("bid1", float("nan")), j.get("gap_s", float("nan")), j.get("spread1_pips", float("nan")), g.get("minutes", float("nan")),
            _ts(g.get("from"), "%H:%M:%S"), st.get("day_range_pips", float("nan")), st.get("empty_hours_snb_day")))
    p("  (* = conversion pair of the leg's profit into USD: USDCAD for the three CAD crosses, USDCHF for NZDCHF; the same file for every leg it serves)")
    p("")
    p("(c) PER LEG: THE WEEK 2015-01-14..20 (server clock) AND THE LEG FLOOR")
    p("  per side: floating and margin at the first hour of the week, at the side's worst hour-close floating of the week, and the deepest intra-hour")
    p("  floating_min of the week (the floor is computed on hour closes, the intra-hour dip is not in it)")
    p("  %-7s %-4s | %9s %9s | %-16s %9s %9s %9s | %9s %-16s" % ("leg", "side", "fl start", "mg start", "worst hour", "floating", "margin", "fl_min h", "min intra", "at"))
    for sym, L in legs.items():
        for s in ("long", "short"):
            w = L["week"].get(s)
            if not w:
                p("  %-7s %-4s | no hours" % (sym, s))
                continue
            p("  %-7s %-4s | %9.0f %9.0f | %-16s %9.0f %9.0f %9s | %9s %-16s" % (
                sym, "buy" if s == "long" else "sell", w["start_fl"], w["start_mg"], _ts(w["worst_at"]), w["worst_fl"], w["worst_mg"], _f(w["worst_fmin"]),
                _f(w["min_intra"]), _ts(w["min_intra_at"])))
        b = L["week"].get("both")
        if b:
            p("  %-7s both | %9.0f %9s | %-16s %9.0f %9.0f" % (sym, b["start_fl"], "", _ts(b["worst_at"]), b["worst_fl"], b["worst_mg"]))
    p("")
    p("  stop-out: the engine's record of each raw run (deposit 1e7, so none is expected) and the piggy machine started with the leg's EARLY VIEW floor")
    p("  as capital, run over the raw cut 2010-05-20..2015-02-01")
    for sym, L in legs.items():
        a = L["at_common_floor"]
        first = L["ext_leg"]["hours"][0][0] if L["ext_leg"]["hours"] else None
        p("  %-7s engine stop-out %s; machine at the early floor %.0f: %s%s, worst margin level %.0f%%" % (
            sym, L["engine_stop_out"], L["common"]["floor"], "alive" if a["alive"] else "DIES at " + _ts(a["dead_at"]),
            " (the first hour: the floating carried in from the earlier start already exceeds that capital)" if (not a["alive"] and a["dead_at"] == first) else "",
            a["worst_level"] or 0.0))
    p("")
    p("  floors (piggy) from 2010-05-20 to each cut; 'bind' = the hour where the machine dies with 0.999 x that floor (where the floor binds)")
    p("  %-7s %-26s %10s %9s %8s %7s  %-16s %s" % ("leg", "view", "income", "floor", "yearly", "trades", "bind", "vs early view floor"))
    for sym, L in legs.items():
        c = L["common"]
        p("  %-7s %-26s %10.0f %9.0f %8s %7d  %-16s %s" % (sym, "early common view", c["income"], c["floor"], _f(c["yearly"], 3), c["trades"], _ts(c["bind"]),
                                                          "(%s)" % ("the raw run cut" if L["early_is_raw"] else "clean run " + L["early_path"])))
        for name, d in CUTS:
            r = L["cuts"][name]
            p("  %-7s %-26s %10.0f %9.0f %8s %7d  %-16s %+.1f%%%s" % (sym, "raw ..%s" % d, r["income"], r["floor"], _f(r["yearly"], 3), r["trades"], _ts(r["bind"]),
                                                                    100 * (r["floor"] - c["floor"]) / c["floor"] if c["floor"] else float("nan"),
                                                                    "  carried-in" if r["carried"] else ""))
        if L.get("clean_tail"):
            r = L["clean_tail"]
            p("  %-7s %-26s %10.0f %9.0f %8s %7d  %-16s %+.1f%%  ESTIMATE: the clean run's open baskets marked past its end, none opened" % (
                sym, "clean ..%s tail" % _ts(r["to"], "%Y-%m-%d"), r["income"], r["floor"], _f(r["yearly"], 3), r["trades"], _ts(r["bind"]),
                100 * (r["floor"] - c["floor"]) / c["floor"] if c["floor"] else float("nan")))
        pw, qw = L["cuts"]["pre_week"]["floor"], L["cuts"]["post_week"]["floor"]
        p("  %-7s the week alone (floor to 21.01 against floor to 14.01, same start): %+.1f%%" % (sym, 100 * (qw - pw) / pw if pw else float("nan")))
        if L["carry"]:
            p("  %-7s carried in at 2010-05-20 (raw run began %s): buy floating %.0f with %d open baskets, sell floating %.0f with %d open baskets" % (
                sym, L["raw_window"][0], L["carry"]["long"]["fl0"], L["carry"]["long"]["open"], L["carry"]["short"]["fl0"], L["carry"]["short"]["open"]))
    p("")
    p("(d) THE JOINT SEVEN-LEG FLOOR")
    p("  how: per leg t508 _window_leg(raw, 2010-05-20, cut) (hours a <= t < cut, cycles closed inside, floating carried in at 2010-05-20 kept: NZDUSD")
    p("  and USDJPY start on open baskets), t508 _joint_leg (union of hours, each leg carries its last floating and margin, margins add), t508 _row_of")
    p("  (income minus the carried-in floating, piggy floor on the joint hours); years = the cut's own length. The early common view is the same")
    p("  construction on the seven T-629 early views (5 raw runs cut at 2014-12-01 + the clean NZDUSD and USDJPY runs).")
    c = joint["common"]
    p("  %-26s %10s %9s %8s %7s  %-16s %-8s %s" % ("view", "income", "floor", "yearly", "trades", "bind", "verdict", "floor vs early view"))
    p("  %-26s %10.0f %9.0f %8s %7d  %-16s %-8s" % ("early common view", c["income"], c["floor"], _f(c["yearly"], 3), c["trades"], _ts(c["bind"]), "base"))
    for name, d in CUTS:
        r = joint["cuts"][name]
        p("  %-26s %10.0f %9.0f %8s %7d  %-16s %-8s %+.1f%%" % ("raw ..%s" % d, r["income"], r["floor"], _f(r["yearly"], 3), r["trades"], _ts(r["bind"]),
                                                               tie_word(c["yearly"], r["yearly"]), 100 * (r["floor"] - c["floor"]) / c["floor"] if c["floor"] else float("nan")))
    rx = joint["cuts"]["ext"]
    re_ = joint["cuts"]["early_end"]
    p("  decomposition of the ext view against the early common view: income %+.0f (%+.1f%%), floor %+.0f (%+.1f%%), yearly %+.3f (band +-%.3f)" % (
        rx["income"] - c["income"], 100 * (rx["income"] - c["income"]) / c["income"] if c["income"] else float("nan"), rx["floor"] - c["floor"],
        100 * (rx["floor"] - c["floor"]) / c["floor"] if c["floor"] else float("nan"), (rx["yearly"] or 0) - (c["yearly"] or 0), TIE * abs(c["yearly"] or 0)))
    p("  of which the carry-in of NZDUSD/USDJPY (raw ..2014-12-01 against the common view): income %+.0f, floor %+.0f, yearly %+.3f;" % (
        re_["income"] - c["income"], re_["floor"] - c["floor"], (re_["yearly"] or 0) - (c["yearly"] or 0)))
    p("  and the two months (raw ..2015-02-01 against raw ..2014-12-01, same start state): income %+.0f, floor %+.0f, yearly %+.3f (%s on the raw base)" % (
        rx["income"] - re_["income"], rx["floor"] - re_["floor"], (rx["yearly"] or 0) - (re_["yearly"] or 0), tie_word(re_["yearly"], rx["yearly"])))
    a = joint["at_common_floor"]
    p("  piggy machine with the early view's joint floor %.0f as capital over raw ..2015-02-01: %s, worst margin level %.0f%%" % (
        c["floor"], "alive" if a["alive"] else "DIES at " + _ts(a["dead_at"]), a["worst_level"] or 0.0))
    p("")
    p("  CLEAN-START PROXY (an ESTIMATE, not a measurement: every leg from a flat account at 2010-05-20; the farm run of T-641 step (1) measures it):")
    for s_, how in joint.get("proxy_how", {}).items():
        p("    %-7s %s" % (s_, how))
    p("  %-26s %10s %9s %8s %7s  %-16s %-8s %s" % ("view", "income", "floor", "yearly", "trades", "bind", "verdict", "floor vs early view"))
    for name, d in CUTS:
        r = joint["proxy"][name]
        p("  %-26s %10.0f %9.0f %8s %7d  %-16s %-8s %+.1f%%" % ("proxy ..%s" % d, r["income"], r["floor"], _f(r["yearly"], 3), r["trades"], _ts(r["bind"]),
                                                               tie_word(c["yearly"], r["yearly"]), 100 * (r["floor"] - c["floor"]) / c["floor"] if c["floor"] else float("nan")))
    pe, px = joint["proxy"]["early_end"], joint["proxy"]["ext"]
    p("  proxy, the two months on one start (..2015-02-01 against ..2014-12-01): income %+.0f, floor %+.0f, yearly %+.3f (%s, band +-%.3f)" % (
        px["income"] - pe["income"], px["floor"] - pe["floor"], (px["yearly"] or 0) - (pe["yearly"] or 0), tie_word(pe["yearly"], px["yearly"]),
        TIE * abs(pe["yearly"] or 0)))
    pp, pw_ = joint["proxy"]["pre_week"], joint["proxy"]["post_week"]
    p("  proxy, the SNB week alone (..2015-01-21 against ..2015-01-14): floor %+.0f, yearly %+.3f (%s)" % (
        pw_["floor"] - pp["floor"], (pw_["yearly"] or 0) - (pp["yearly"] or 0), tie_word(pp["yearly"], pw_["yearly"])))
    ww = joint.get("week_worst")
    if ww:
        p("  joint worst hour of the week %s: floating %.0f (start of week %.0f), margin %.0f; ext window's deepest joint hour %s at %.0f" % (
            _ts(ww["at"]), ww["fl"], ww["start_fl"], ww["mg"], _ts(joint["ext_worst"]["at"]), joint["ext_worst"]["fl"]))
        neg = sorted(((k, v) for k, v in ww["share"].items() if v < 0), key=lambda kv: kv[1])
        p("   who digs it: " + ", ".join("%s %s %.0f" % (k[0], "buy" if k[1] == "long" else "sell", v) for k, v in neg))
    p("")
    p("PREDICTIONS predict_1103 (written 03.11 about 06:00, before any number):")
    for sid, text, word, num in scores:
        p("  %s %-4s  %s" % (sid, word.upper(), text))
        p("           %s" % num)
    p("")
    return o.getvalue()


def run_report(log=print) -> tuple:
    raws = {s: load_raw(s) for s in LIVE}
    earlies = {s: early_view(s) for s in LIVE}
    src = source_census(log=log)
    tape = tape_census(raws, log=log)
    legs = {s: leg_census(s, raws[s], earlies[s], log=log) for s in LIVE}
    joint = joint_census(raws, earlies, log=log)
    scores = score(src, tape, legs, joint)
    return render(src, tape, legs, joint, scores), {"src": src, "tape": tape, "legs": legs, "joint": joint, "scores": scores}


# ----------------------------------------------------------------------------- --farm: ONE CODE VINTAGE (03.11)
# The raw local documents of 01.10 are an older code vintage (T-641 mini_1103: on NZDCHF the current code moves exactly one cycle, the
# sell basket opened 2015-01-15 11:54:42, profit 174.06 then against 102.89 now). The farm re-ran all 7 legs on the CURRENT tree from a
# clean 2010-05-20 start to 2015-02-01 (sub t641); the same-vintage control of the early view is the T-629 farm noop run of 02.11 on the
# same tree digest. Every money number of this mode comes from those 14 farm documents; the local documents are read only to say how
# close the stage-0 estimates were.
FARM_DIR = os.path.join(ROOT, "logs", "t614_farm_pool")
FARM_EXT = os.path.join(FARM_DIR, "t641", "%s_2010-05-20_2015-02-01.farm.json.gz")
FARM_CTL = os.path.join(FARM_DIR, "t629", "%s_noop_2010-05-20_2014-12-01.farm.json.gz")
T635_MULTS = (1.0, 5.0, 6.0, 8.0, 12.0)
DEC = ("2014-12-01", "2015-01-14")             # December 2014 and the first fortnight of January, before the SNB week


def load_farm(path: str) -> dict:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        doc = json.load(f)
    doc["_path"] = path
    doc.setdefault("tape", "duka")
    return doc


def cycle_key(c: dict) -> tuple:
    return (c.get("direction"), str(c.get("open_time") or "")[:23])


def compare_cycles(a: dict, b: dict, before: str | None = None) -> dict:
    """Cycles of two documents paired by (side, open time): how many pair, how many differ in close time or profit (to 1e-6), how many
    are only in one of them; `before` keeps only baskets opened before that date (the shared prefix of two windows)."""
    def pick(d):
        out = {}
        for c in d.get("cycles_raw") or []:
            if before is not None and str(c.get("open_time") or "") >= before:
                continue
            out[cycle_key(c)] = c
        return out
    A, B = pick(a), pick(b)
    both = sorted(set(A) & set(B))
    diff = []
    for k in both:
        x, y = A[k], B[k]
        px, py = x.get("profit"), y.get("profit")
        same_p = (px is None and py is None) or (px is not None and py is not None and abs(float(px) - float(py)) <= 1e-6)
        if not same_p or str(x.get("close_time"))[:23] != str(y.get("close_time"))[:23] or x.get("levels") != y.get("levels"):
            diff.append((k, px, py, x.get("close_time"), y.get("close_time"), x.get("levels"), y.get("levels")))
    return {"paired": len(both), "differ": diff, "only_a": len(set(A) - set(B)), "only_b": len(set(B) - set(A))}


def compare_hours(a: dict, b: dict, until: int) -> dict:
    """The largest |difference| of the hour-close floating and margin per side over the hours both documents have before `until`."""
    out = {}
    for s in ("long", "short"):
        pa = {int(e): i for i, e in enumerate(a["sides"][s]["hour_epoch"]) if int(e) < until}
        pb = {int(e): i for i, e in enumerate(b["sides"][s]["hour_epoch"]) if int(e) < until}
        fl = mg = 0.0
        n = 0
        for e in set(pa) & set(pb):
            i, j = pa[e], pb[e]
            x, y = a["sides"][s]["floating_close"][i], b["sides"][s]["floating_close"][j]
            if (x is None) != (y is None):
                fl = float("inf")
            elif x is not None:
                fl = max(fl, abs(float(x) - float(y)))
            u, v = a["sides"][s]["margin_close"][i], b["sides"][s]["margin_close"][j]
            if u is not None and v is not None:
                mg = max(mg, abs(float(u) - float(v)))
            n += 1
        out[s] = {"hours": n, "max_fl": fl, "max_mg": mg}
    return out


def word_counts(words) -> tuple:
    w = list(words)
    return (w.count("won"), w.count("lost"), w.count("tie"))


def decomposed(base: dict, arm: dict) -> str:
    """Which half of income/floor moved: income per year and floor, each against the base."""
    yb, ya = base.get("years"), arm.get("years")
    ib, ia = base["income"] / yb, arm["income"] / ya
    fb, fa = base["floor"], arm["floor"]
    def pct(x, y):
        return 100.0 * (y - x) / abs(x) if x else float("nan")
    moved = []
    if abs(ia - ib) > TIE * abs(ib):
        moved.append("income")
    if abs(fa - fb) > TIE * abs(fb):
        moved.append("floor")
    return "income/yr %.0f -> %.0f (%+.1f%%), floor %.0f -> %.0f (%+.1f%%); moved: %s" % (
        ib, ia, pct(ib, ia), fb, fa, pct(fb, fa), " and ".join(moved) if moved else "neither (both inside 2 percent)")


def farm_leg_rows(ctl: dict, ext: dict) -> dict:
    A, E = _ep(A0), _ep("2014-12-01")
    c = window_row(ctl, A, E)
    out = {"control": dict({k: c[k] for k in ("income", "floor", "trades", "yearly")}, years=(E - A) / YEAR, bind=binding_at(c["leg"], c["floor"]))}
    for name, d in CUTS:
        b = _ep(d)
        r = window_row(ext, A, b)
        out[name] = dict({k: r[k] for k in ("income", "floor", "trades", "yearly", "carried")}, years=(b - A) / YEAR, bind=binding_at(r["leg"], r["floor"]))
        if name == "ext":
            m = machine(r["leg"], c["floor"])
            out["at_control_floor"] = {"alive": m["alive"] > 0, "dead_at": m.get("dead_at"), "worst_level": m.get("worst_level")}
    out["week"] = week_sides(ext, _ep(WEEK[0]), _ep(WEEK[1]))
    return out


def farm_joint_rows(ctls: dict, exts: dict) -> dict:
    import t508_floor_levers as F
    A, E = _ep(A0), _ep("2014-12-01")
    syms = list(ctls)
    c = joint_row([F._window_leg(ctls[s], A, E) for s in syms], (E - A) / YEAR)
    out = {"control": dict({k: c[k] for k in ("income", "floor", "trades", "yearly")}, years=(E - A) / YEAR, bind=binding_at(c["leg"], c["floor"]))}
    for name, d in CUTS:
        b = _ep(d)
        r = joint_row([F._window_leg(exts[s], A, b) for s in syms], (b - A) / YEAR)
        out[name] = dict({k: r[k] for k in ("income", "floor", "trades", "yearly")}, years=(b - A) / YEAR, bind=binding_at(r["leg"], r["floor"]))
        if name == "ext":
            m = machine(r["leg"], c["floor"])
            out["at_control_floor"] = {"alive": m["alive"] > 0, "dead_at": m.get("dead_at"), "worst_level": m.get("worst_level")}
    return out


def t629_portfolio(docs: dict, log=print) -> dict:
    """T-629's study (scripts/t629_side_burden.study) on ONE view: every leg's document placed under the era key 'early' (the study
    reads the era name only as a label and the document's own window as the window). Returns the leg-alone and portfolio verdicts."""
    import t629_side_burden as T
    R = T.study({s: {"early": d} for s, d in docs.items()}, portfolio=True, log=lambda *a: None)
    P = R["port"]["early"]
    legs = {s: R["legs"][(s, "early")] for s in docs}
    port = {k: T.verdict(P["base"]["yearly"], v["yearly"]) for k, v in P["arms"].items()}
    return {"base": P["base"], "arms": P["arms"], "port_words": port, "legs": legs, "years": P["years"]}


def t635_portfolio(early_docs: dict, views: dict, mults=T635_MULTS, log=print) -> dict:
    """T-635's restart model for the 7-leg portfolio (scripts/t635_kelly_restart: arrays, run_unit, curve) with `early_docs` in place of
    the early view: the unit of m is T-635's own (the joint piggy floor of ours), mid is T-635's mid view, history = early + mid starts
    pooled with equal weight. Returns per era group the curve at `mults` plus per m the starts that died and the deaths."""
    import t629_side_burden as T
    import t635_kelly_restart as K
    syms = list(LIVE)
    ours = [T.window_leg(views[s]["ours"]) for s in syms]
    a, b = K._ep(views[syms[0]]["ours"]["window"][0]), K._ep(views[syms[0]]["ours"]["window"][1])
    unit = T.row(T.joint(ours), (b - a) / YEAR)["floor"]
    out = {"unit": unit, "units": {}}
    for era, docs in (("early", early_docs), ("mid", {s: views[s]["mid"] for s in syms})):
        As = [K.arrays(docs[s]) for s in syms]
        a, b = max(x["a"] for x in As), min(x["b"] for x in As)
        out["units"][era] = K.run_unit(As, a, b, unit, mults, log=lambda *x: None, name="PORT7 " + era)
        out["units"][era]["window"] = (a, b)
        log("[t641] t635 %s: %d starts" % (era, len(out["units"][era]["starts"])))
    groups = {"early": ["early"], "mid": ["mid"], "history": ["early", "mid"]}
    out["curve"], out["deaths"] = {}, {}
    for g, eras in groups.items():
        paths = {m: [p for e in eras for p in out["units"][e]["paths"][m]] for m in mults}
        out["curve"][g] = K.curve(paths)
        out["deaths"][g] = {m: (sum(1 for p in paths[m] if p["deaths"]), sum(p["deaths"] for p in paths[m]), len(paths[m])) for m in mults}
    return out


def farm_census(log=print) -> dict:
    import t629_side_burden as T
    ctls = {s: load_farm(FARM_CTL % s) for s in LIVE}
    exts = {s: load_farm(FARM_EXT % s) for s in LIVE}
    R = {"ctl_paths": {s: os.path.relpath(ctls[s]["_path"], ROOT).replace("\\", "/") for s in LIVE},
         "ext_paths": {s: os.path.relpath(exts[s]["_path"], ROOT).replace("\\", "/") for s in LIVE}}
    E = _ep("2014-12-01")
    # identity: the extended run against its control on the shared prefix (both start clean at 2010-05-20 on one tree)
    R["prefix"] = {s: {"cycles": compare_cycles(ctls[s], exts[s], before="2014-12-01"), "hours": compare_hours(ctls[s], exts[s], E),
                       "ticks": (ctls[s].get("ticks"), exts[s].get("ticks")), "stop_out": (stopped(ctls[s]), stopped(exts[s])),
                       "window": (ctls[s]["window"], exts[s]["window"])} for s in LIVE}
    # F1 and the vintage: every farm extended run against the local raw document of 01.10 (only the five legs whose raw run starts at 2010-05-20)
    R["vintage"] = {}
    for s in LIVE:
        raw = load_raw(s)
        if raw["window"][0] == A0:
            R["vintage"][s] = {"cycles": compare_cycles(raw, exts[s]), "ticks": (raw.get("ticks"), exts[s].get("ticks"))}
    R["legs"] = {}
    for s in LIVE:
        R["legs"][s] = farm_leg_rows(ctls[s], exts[s])
        log("[t641] farm %s: control floor %.0f, ext floor %.0f" % (s, R["legs"][s]["control"]["floor"], R["legs"][s]["ext"]["floor"]))
    R["joint"] = farm_joint_rows(ctls, exts)
    log("[t641] farm joint: control %.0f / %.3f, ext %.0f / %.3f" % (R["joint"]["control"]["floor"], R["joint"]["control"]["yearly"] or 0,
                                                                   R["joint"]["ext"]["floor"], R["joint"]["ext"]["yearly"] or 0))
    # the stage-0 NZDUSD splice and the clean-start proxy joint, for "how close was the estimate"
    raws = {s: load_raw(s) for s in LIVE}
    earlies = {s: early_view(s) for s in LIVE}
    A, X = _ep(A0), _ep("2015-02-01")
    lg, how = proxy_leg(raws["NZDUSD"], earlies["NZDUSD"], A, X)
    import t508_floor_levers as F
    sp = F._row_of(lg, (X - A) / YEAR)
    R["splice"] = {"income": sp["income"], "floor": sp["floor"], "trades": sp["trades"], "yearly": sp["yearly"], "how": how}
    pj = joint_row([proxy_leg(raws[s], earlies[s], A, X)[0] for s in LIVE], (X - A) / YEAR)
    R["proxy_joint"] = {k: pj[k] for k in ("income", "floor", "trades", "yearly")}
    # accept step (2): T-629 and T-635 on the extended view against the same-vintage control
    log("[t641] t629 study: control")
    R["t629_ctl"] = t629_portfolio(ctls)
    log("[t641] t629 study: extended")
    R["t629_ext"] = t629_portfolio(exts)
    views = T.load(LIVE, log=lambda *a: None)
    log("[t641] t635: control")
    R["t635_ctl"] = t635_portfolio(ctls, views, log=log)
    log("[t641] t635: extended")
    R["t635_ext"] = t635_portfolio(exts, views, log=log)
    R["scores"] = farm_score(R)
    return R


def farm_score(R: dict) -> list:
    out = []
    v = R["vintage"].get("NZDCHF")
    if v:
        c = v["cycles"]
        ident = not c["differ"] and not c["only_a"] and not c["only_b"]
        out.append(("F1", "farm NZDCHF 2010-05-20..2015-02-01 bit-identical to the local raw document", "hit" if ident else "miss",
                    "%d cycles paired, %d differ, %d only local, %d only farm; ticks local %s farm %s%s" % (
                        c["paired"], len(c["differ"]), c["only_a"], c["only_b"], v["ticks"][0], v["ticks"][1],
                        "; differing: " + "; ".join("%s open %s profit %s -> %s" % ("buy" if k[0] == 1 else "sell", k[1], _f(pa, 2), _f(pb, 2))
                                                    for k, pa, pb, *_r in c["differ"][:3]) if c["differ"] else "")))
    nz = R["legs"]["NZDUSD"]["ext"]["floor"]
    sp = R["splice"]["floor"]
    out.append(("F2", "clean NZDUSD 2010-05-20..2015-02-01 leg floor within 5 percent of the stage-0 splice", "hit" if abs(nz - sp) <= 0.05 * sp else "miss",
                "farm %.0f against the splice %.0f (%+.1f%%)" % (nz, sp, 100 * (nz - sp) / sp if sp else float("nan"))))
    jc, jx = R["joint"]["control"], R["joint"]["ext"]
    base_y = jc["yearly"] or 0.0
    lower = (jx["yearly"] or 0) < base_y - TIE * abs(base_y)
    inc_c, inc_x = jc["income"] / jc["years"], jx["income"] / jx["years"]
    by_income = abs(jx["floor"] - jc["floor"]) <= TIE * jc["floor"] and inc_x < inc_c
    usd = {s: R["legs"][s]["ext"]["income"] / R["legs"][s]["ext"]["years"] - R["legs"][s]["control"]["income"] / R["legs"][s]["control"]["years"] for s in LIVE}
    top = min(usd, key=lambda s: usd[s])
    word = "hit" if (lower and by_income and top == "USDJPY") else ("hit except the driver" if (lower and by_income) else "miss")
    out.append(("F3", "joint yearly on 2010-05-20..2015-02-01 below the early view's 0.325 by more than the band, driven by income (USDJPY December 2014), not the floor",
                word, "joint yearly %.3f (control %.3f, band +-%.4f of the control); floor %.0f -> %.0f; income/yr %.0f -> %.0f; largest leg drop of income/yr: %s %+.0f (%s)" % (
                    jx["yearly"] or 0, base_y, TIE * abs(base_y), jc["floor"], jx["floor"], inc_c, inc_x, top, usd[top],
                    ", ".join("%s %+.0f" % (s, usd[s]) for s in LIVE))))
    c635, x635 = R["t635_ctl"], R["t635_ext"]
    d12 = x635["deaths"]["history"][12.0]
    a, b = R["t629_ctl"]["port_words"], R["t629_ext"]["port_words"]
    flips = [k for k in a if a[k] != b.get(k)]
    out.append(("F4", "no FINDINGS verdict of T-629/T-635 flips: T-635 x12 history without deaths, T-629 early paired counts move by at most one leg",
                "hit" if (d12[0] == 0 and len(flips) <= 1) else "miss",
                "T-635 x12 history: %d of %d starts die (%d deaths), g %+.3f (control %+.3f); T-629 portfolio removals won/lost/tied %d/%d/%d -> %d/%d/%d, verdicts changed %d%s" % (
                    d12[0], d12[2], d12[1], x635["curve"]["history"][12.0]["g"], c635["curve"]["history"][12.0]["g"],
                    *word_counts(a.values()), *word_counts(b.values()), len(flips),
                    (" (" + ", ".join("%s %s %s->%s" % (k[0], "buy" if k[1] == "long" else "sell", a[k], b[k]) for k in flips) + ")") if flips else "")))
    return out


def render_farm(R: dict) -> str:
    o = io.StringIO()
    p = lambda *a: print(*a, file=o)                     # noqa: E731
    p("")
    p("=" * 150)
    p("FARM, ONE CODE VINTAGE (03.11)")
    p("ПРОИСХОЖДЕНИЕ: scripts/t641_snb_census.py --farm, %s; extended runs %s (clean start 2010-05-20 for every leg, current tree);" % (
        dt.datetime.now().strftime("%Y-%m-%d %H:%M"), os.path.dirname(R["ext_paths"]["NZDUSD"])))
    p("  same-vintage early control %s (the T-629 farm noop runs of 02.11, same tree digest); money: the same t508/t354/t268 code as above." % os.path.dirname(R["ctl_paths"]["NZDUSD"]))
    p("  Why: the local raw documents of 01.10 are an older code vintage (T-641 mini_1103). Every money number below is from these 14 farm documents;")
    p("  the local ones are read only to say how close the stage-0 splice was and for F1. The mid view of T-635 is T-635's own (local, 01.10);")
    p("  it is the SAME in the control and the extended arm, so the paired difference does not depend on it.")
    p("")
    p("F.0 IDENTITY: the extended run against its control on the shared prefix (baskets opened before 2014-12-01; hours before 2014-12-01)")
    for s in LIVE:
        x = R["prefix"][s]
        c, h = x["cycles"], x["hours"]
        p("  %-7s cycles paired %5d, differ %d, only control %d, only extended %d; max |d floating| buy %.2g sell %.2g, max |d margin| %.2g/%.2g; stop-out %s; ticks %s / %s" % (
            s, c["paired"], len(c["differ"]), c["only_a"], c["only_b"], h["long"]["max_fl"], h["short"]["max_fl"], h["long"]["max_mg"], h["short"]["max_mg"],
            x["stop_out"], x["ticks"][0], x["ticks"][1]))
        for k, pa, pb, ca, cb, la, lb in c["differ"][:3]:
            p("           differs: %s opened %s, profit %s -> %s, closed %s -> %s, knees %s -> %s%s" % (
                "buy" if k[0] == 1 else "sell", k[1], _f(pa, 2), _f(pb, 2), ca, cb, la, lb,
                "  (open at the control's end: its profit there is the end mark, not a different path)" if ca is None else ""))
    p("  vintage (local raw of 01.10 against the farm extended run, whole window; the five legs whose raw run starts 2010-05-20):")
    for s, v in R["vintage"].items():
        c = v["cycles"]
        p("  %-7s cycles paired %5d, differ %d, only local %d, only farm %d; ticks %s / %s%s" % (
            s, c["paired"], len(c["differ"]), c["only_a"], c["only_b"], v["ticks"][0], v["ticks"][1],
            "".join("; %s opened %s profit %s -> %s" % ("buy" if k[0] == 1 else "sell", k[1], _f(pa, 2), _f(pb, 2)) for k, pa, pb, *_r in c["differ"][:3])))
    p("")
    p("F.1 PER LEG: control (early view, ..2014-12-01) against the extended run cut at each date; verdict = the yearly ratio against the control's at the")
    p("  T-629 band (2 percent of the base); 'Dec 2014' = floor to 14.01 against floor to 01.12, 'SNB week' = floor to 21.01 against floor to 14.01, same run")
    p("  %-7s %-22s %10s %9s %8s %7s  %-16s %-6s" % ("leg", "view", "income", "floor", "yearly", "trades", "bind", "verdict"))
    words = []
    for s in LIVE:
        L = R["legs"][s]
        c = L["control"]
        p("  %-7s %-22s %10.0f %9.0f %8s %7d  %-16s %-6s" % (s, "control ..2014-12-01", c["income"], c["floor"], _f(c["yearly"], 3), c["trades"], _ts(c["bind"]), "base"))
        for name, d in CUTS:
            r = L[name]
            w = tie_word(c["yearly"], r["yearly"])
            p("  %-7s %-22s %10.0f %9.0f %8s %7d  %-16s %-6s" % (s, "extended ..%s" % d, r["income"], r["floor"], _f(r["yearly"], 3), r["trades"], _ts(r["bind"]), w))
        words.append(tie_word(c["yearly"], L["ext"]["yearly"]))
        p("  %-7s decomposed (ext vs control): %s" % (s, decomposed(c, L["ext"])))
        e, pw, qw = L["early_end"]["floor"], L["pre_week"]["floor"], L["post_week"]["floor"]
        p("  %-7s Dec 2014: floor %+.1f%%; SNB week: floor %+.1f%%; the rest to 01.02: floor %+.1f%%; extended cut at 01.12 against control: income %+.0f, floor %+.0f" % (
            s, 100 * (pw - e) / e if e else float("nan"), 100 * (qw - pw) / pw if pw else float("nan"), 100 * (L["ext"]["floor"] - qw) / qw if qw else float("nan"),
            L["early_end"]["income"] - c["income"], e - c["floor"]))
        wk = L["week"]
        p("  %-7s SNB week worst hour: buy %s at %s (intra-hour %s), sell %s at %s (intra-hour %s); machine at the control floor over ..2015-02-01: %s" % (
            s, _f((wk.get("long") or {}).get("worst_fl")), _ts((wk.get("long") or {}).get("worst_at")), _f((wk.get("long") or {}).get("min_intra")),
            _f((wk.get("short") or {}).get("worst_fl")), _ts((wk.get("short") or {}).get("worst_at")), _f((wk.get("short") or {}).get("min_intra")),
            "alive" if L["at_control_floor"]["alive"] else "DIES at " + _ts(L["at_control_floor"]["dead_at"])))
    p("  PAIRED per leg (extended ..2015-02-01 against control): won/lost/tied %d/%d/%d of %d" % (*word_counts(words), len(words)))
    p("")
    p("F.2 JOINT SEVEN LEGS (t508 _window_leg + _joint_leg + _row_of; years = each cut's own length)")
    J = R["joint"]
    c = J["control"]
    p("  %-22s %10s %9s %8s %7s  %-16s %-6s" % ("view", "income", "floor", "yearly", "trades", "bind", "verdict"))
    p("  %-22s %10.0f %9.0f %8s %7d  %-16s %-6s" % ("control ..2014-12-01", c["income"], c["floor"], _f(c["yearly"], 3), c["trades"], _ts(c["bind"]), "base"))
    for name, d in CUTS:
        r = J[name]
        p("  %-22s %10.0f %9.0f %8s %7d  %-16s %-6s" % ("extended ..%s" % d, r["income"], r["floor"], _f(r["yearly"], 3), r["trades"], _ts(r["bind"]), tie_word(c["yearly"], r["yearly"])))
    p("  decomposed (ext vs control): %s" % decomposed(c, J["ext"]))
    e, pw, qw = J["early_end"], J["pre_week"], J["post_week"]
    p("  Dec 2014 (..14.01 vs ..01.12): floor %+.0f, yearly %+.3f (%s); SNB week (..21.01 vs ..14.01): floor %+.0f, yearly %+.3f (%s); rest (..01.02 vs ..21.01): floor %+.0f, yearly %+.3f (%s)" % (
        pw["floor"] - e["floor"], (pw["yearly"] or 0) - (e["yearly"] or 0), tie_word(e["yearly"], pw["yearly"]),
        qw["floor"] - pw["floor"], (qw["yearly"] or 0) - (pw["yearly"] or 0), tie_word(pw["yearly"], qw["yearly"]),
        J["ext"]["floor"] - qw["floor"], (J["ext"]["yearly"] or 0) - (qw["yearly"] or 0), tie_word(qw["yearly"], J["ext"]["yearly"])))
    a = J["at_control_floor"]
    p("  machine with the control's joint floor %.0f over the extended ..2015-02-01: %s, worst margin level %.0f%%" % (
        c["floor"], "alive" if a["alive"] else "DIES at " + _ts(a["dead_at"]), a["worst_level"] or 0))
    sp, pj = R["splice"], R["proxy_joint"]
    nz = R["legs"]["NZDUSD"]["ext"]
    p("  HOW CLOSE THE STAGE-0 ESTIMATES WERE: NZDUSD splice income %.0f floor %.0f yearly %s trades %d against farm %.0f / %.0f / %s / %d (floor %+.1f%%);" % (
        sp["income"], sp["floor"], _f(sp["yearly"], 3), sp["trades"], nz["income"], nz["floor"], _f(nz["yearly"], 3), nz["trades"],
        100 * (nz["floor"] - sp["floor"]) / sp["floor"] if sp["floor"] else float("nan")))
    p("    joint proxy ..2015-02-01 income %.0f floor %.0f yearly %s against farm %.0f / %.0f / %s (floor %+.1f%%, yearly %+.3f)" % (
        pj["income"], pj["floor"], _f(pj["yearly"], 3), J["ext"]["income"], J["ext"]["floor"], _f(J["ext"]["yearly"], 3),
        100 * (J["ext"]["floor"] - pj["floor"]) / pj["floor"] if pj["floor"] else float("nan"), (J["ext"]["yearly"] or 0) - (pj["yearly"] or 0)))
    p("")
    p("F.3 ACCEPT STEP (2a): T-629 SIDE BURDEN (scripts/t629_side_burden.study, imported, unchanged: base vs buy-off vs sell-off, the side-off curve estimate)")
    C, X = R["t629_ctl"], R["t629_ext"]
    p("  portfolio base: control income %.0f floor %.0f yearly %.3f trades %d; extended income %.0f floor %.0f yearly %.3f trades %d" % (
        C["base"]["income"], C["base"]["floor"], C["base"]["yearly"] or 0, C["base"]["trades"], X["base"]["income"], X["base"]["floor"], X["base"]["yearly"] or 0, X["base"]["trades"]))
    p("  %-7s %-4s | %-6s %7s %9s %8s | %-6s %7s %9s %8s | %s" % ("leg", "off", "ctl", "yearly", "d income", "d floor", "ext", "yearly", "d income", "d floor", "moved"))
    for k in sorted(C["arms"]):
        ca, xa = C["arms"][k], X["arms"][k]
        wc, wx = C["port_words"][k], X["port_words"][k]
        p("  %-7s %-4s | %-6s %7.3f %9.0f %8.0f | %-6s %7.3f %9.0f %8.0f | %s" % (
            k[0], "buy" if k[1] == "long" else "sell", wc, ca["yearly"] or 0, ca["income"] - C["base"]["income"], ca["floor"] - C["base"]["floor"],
            wx, xa["yearly"] or 0, xa["income"] - X["base"]["income"], xa["floor"] - X["base"]["floor"], "MOVED" if wc != wx else ""))
    p("  portfolio removals won/lost/tied: control %d/%d/%d, extended %d/%d/%d of %d" % (*word_counts(C["port_words"].values()), *word_counts(X["port_words"].values()), len(C["port_words"])))
    lw = []
    for s in LIVE:
        for side in ("long", "short"):
            a_, b_ = C["legs"][s]["verdict_off"][side], X["legs"][s]["verdict_off"][side]
            if a_ != b_:
                lw.append("%s %s-off %s->%s" % (s, "buy" if side == "long" else "sell", a_, b_))
    p("  leg-alone side-off verdicts that moved: %s" % (", ".join(lw) if lw else "none"))
    fs = [s for s in LIVE if C["legs"][s]["floor_side"] != X["legs"][s]["floor_side"]]
    p("  floor side per leg that moved: %s" % (", ".join("%s %s->%s" % (s, C["legs"][s]["floor_side"], X["legs"][s]["floor_side"]) for s in fs) if fs else "none"))
    p("")
    p("F.4 ACCEPT STEP (2b): T-635 RESTART GROWTH, PORTFOLIO (scripts/t635_kelly_restart: arrays, run_unit, curve - imported, unchanged), the early view replaced")
    c635, x635 = R["t635_ctl"], R["t635_ext"]
    p("  unit of m = T-635's joint piggy floor of ours %.2f; starts every half year (early %d control / %d extended, mid %d)" % (
        c635["unit"], len(c635["units"]["early"]["starts"]), len(x635["units"]["early"]["starts"]), len(c635["units"]["mid"]["starts"])))
    p("  %-8s %-9s | %s | %s | %s" % ("group", "arm", " ".join("%8s" % ("g x%g" % m) for m in T635_MULTS), " ".join("%9s" % ("dead x%g" % m) for m in T635_MULTS),
                                       " ".join("%7s" % ("s1 x%g" % m) for m in T635_MULTS)))
    for g in ("early", "mid", "history"):
        for name, Q in (("control", c635), ("extended", x635)):
            cv, dd = Q["curve"][g], Q["deaths"][g]
            p("  %-8s %-9s | %s | %s | %s" % (g, name, " ".join("%+8.3f" % cv[m]["g"] for m in T635_MULTS),
                                               " ".join("%9s" % ("%d/%d:%d" % (dd[m][0], dd[m][2], dd[m][1])) for m in T635_MULTS),
                                               " ".join("%6.0f%%" % (100 * cv[m]["surv1"]) for m in T635_MULTS)))
    p("  (dead = starts with at least one stop-out / starts : stop-outs in all; s1 = share of starts whose first account lives to the end)")
    p("  Kelly G per m, history: control %s; extended %s" % (
        ", ".join("x%g %.3f" % (m, c635["curve"]["history"][m]["kelly_G"]) for m in T635_MULTS),
        ", ".join("x%g %.3f" % (m, x635["curve"]["history"][m]["kelly_G"]) for m in T635_MULTS)))
    sign = []
    for g in ("early", "history"):
        for m in T635_MULTS:
            a_, b_ = c635["curve"][g][m]["g"], x635["curve"][g][m]["g"]
            if (a_ > 0) != (b_ > 0):
                sign.append("%s x%g %+.3f -> %+.3f" % (g, m, a_, b_))
    p("  sign of g that moved: %s" % (", ".join(sign) if sign else "none"))
    p("")
    p("PREDICTIONS predict_farm_1103 (written 03.11 06:33, before any farm number of step (1)):")
    for sid, text, word, num in R["scores"]:
        p("  %s %-4s  %s" % (sid, word.upper(), text))
        p("           %s" % num)
    p("")
    return o.getvalue()


def write_farm_section(path: str, txt: str) -> None:
    """Append the farm section to the report; a farm section written before is replaced, the stage-0 part above it is kept as written."""
    old = ""
    if os.path.exists(path):
        with io.open(path, encoding="utf-8") as f:
            old = f.read()
    mark = "\n" + "=" * 150 + "\nFARM, ONE CODE VINTAGE (03.11)"
    if mark in old:
        old = old[:old.index(mark)]
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(old.rstrip("\n") + "\n" + txt)


# ----------------------------------------------------------------------------- self-test
def self_test() -> int:
    import tempfile
    import numpy as np
    n_ok = [0]

    def ok(c, m):
        if not c:
            raise AssertionError(m)
        n_ok[0] += 1

    # 1. the clock: January is UTC+2, July UTC+3, and the inverse round-trips
    ok(server_to_utc(dt.datetime(2015, 1, 15, 11, 30)) == dt.datetime(2015, 1, 15, 9, 30), "January server 11:30 is 09:30 UTC")
    ok(server_to_utc(dt.datetime(2015, 7, 15, 12, 0)) == dt.datetime(2015, 7, 15, 9, 0), "July is UTC+3")
    for u in (dt.datetime(2015, 1, 14, 22), dt.datetime(2015, 3, 29, 0, 30), dt.datetime(2015, 10, 25, 3)):
        ok(server_to_utc(utc_to_server(u)) == u, "round trip %s" % u)
    ok(pip_of("USDJPY") == 0.01 and pip_of("NZDCHF") == 0.0001, "pip sizes")

    # 2. the tape reader on a small parquet with tiny row groups: counts inclusive of both bounds, the slice half-open, stats per UTC hour
    import pandas as pd
    import pyarrow as pa
    import pyarrow.parquet as pq
    tmp = tempfile.mkdtemp(prefix="t641st_")
    base = np.datetime64("2015-01-14T02:00:00", "ns")             # server 02:00 = UTC 00:00 of the 14th
    t = base + (np.arange(0, 3 * 24 * 60, 10) * 60 * 10**9).astype("timedelta64[ns]")      # a tick every 10 minutes over three days
    bid = np.full(len(t), 0.80)
    k_jump = int(np.searchsorted(t, np.datetime64("2015-01-15T11:40:00", "ns")))         # server 11:40 = 09:40 UTC
    bid[k_jump:] = 0.65
    ask = bid + 0.0002
    p = os.path.join(tmp, "TST_2015-01-01_2015-02-01_0123456789abcdef.parquet")
    pq.write_table(pa.Table.from_pandas(pd.DataFrame({"time": t, "bid": bid, "ask": ask}), preserve_index=False), p, row_group_size=37)
    ok(count_ticks(p, t[5], t[100]) == 96, "inclusive count across row groups")
    ok(count_ticks(p, t[0], t[-1]) == len(t), "whole")
    ts, bs, as_ = read_slice(p, t[10], t[20])
    ok(len(ts) == 10 and ts[0] == t[10], "half-open slice")
    ts, bs, as_ = read_slice(p, utc_to_server(dt.datetime(2015, 1, 14)), utc_to_server(dt.datetime(2015, 1, 17)))
    st = tape_stats("TST", ts, bs, as_)
    ok([d for d, _c in st["days"]] == ["2015-01-14", "2015-01-15", "2015-01-16"], "three UTC days")
    ok(all(c == 6 for _d, cnt in st["days"] for c in cnt), "six ticks in every UTC hour")
    ok(st["empty_hours_snb_day"] == [], "no empty hour")
    ok(abs(st["jump"]["pips"] - 1500.0) < 1e-6 and _ts(st["jump"]["to"], "%H:%M") == "09:40", "the jump in pips at its UTC stamp")
    ok(abs(st["day_gap"]["minutes"] - 10.0) < 1e-9, "the day's largest gap")
    ok(st["shift_hours"] == [2], "shift computed, two hours")
    ok(abs(st["day_range_pips"] - 1500.0) < 1e-6, "day range")

    # 3. the seam test
    merges = [("2008-01-01", "2015-01-01", True), ("2015-01-01", "2022-06-01", True), ("2013-06-01", "2016-01-01", True)]
    s = seam_of("2008-02-01", "2014-12-01", merges, 21)
    ok(s["seam"] is True and s["max_end"] == "2015-01-01", "a run against the merge end is a seam")
    s = seam_of("2008-02-01", "2014-10-01", merges, 21)
    ok(s["seam"] is False, "a run with a month to spare is not")
    ok(seam_of("2008-02-01", "2014-12-01", [("2008-01-01", "2015-01-01", False)], 21)["holds"] == [], "an unsigned merge holds nothing")

    # 4. legs and floors on a synthetic two-sided document: the floor of a prefix never exceeds the floor of the window; the week picker;
    #    the carry-in counter; a crash after the early end raises the ext floor and the early-floor machine dies AT the crash
    H = 3600
    a0 = _ep("2014-09-01")                     # a short synthetic history keeps the bisections cheap
    n = int((_ep("2015-02-01") - a0) / H) + 24
    ep = [a0 - 48 * H + i * H for i in range(n + 48)]
    crash = _ep("2015-01-15 11:00")
    fl_l = [(-50.0 if (i % 500) < 250 else -10.0) if e < crash else (-900.0 if e < crash + 72 * H else -20.0) for i, e in enumerate(ep)]
    fl_s = [-5.0 for _ in ep]
    mg = [10.0 for _ in ep]
    cyc = []
    for i, e in enumerate(ep):
        if i % 100 == 99:
            cyc.append({"direction": 1, "open_time": _ts(e - 50 * H, "%Y-%m-%d %H:%M:%S"), "close_time": _ts(e, "%Y-%m-%d %H:%M:%S"), "profit": 3.0, "closed": True, "levels": 2})
    cyc.append({"direction": -1, "open_time": _ts(a0 - 24 * H, "%Y-%m-%d %H:%M:%S"), "close_time": _ts(a0 + 24 * H, "%Y-%m-%d %H:%M:%S"), "profit": 1.0, "closed": True, "levels": 1})
    doc = {"symbol": "TST", "window": ["2010-05-18", "2015-02-01"], "tape": "duka", "deposit": 1e7,
           "stop_out": {"outcome": {"stopped_out": False}}, "leg": {"hours": [[e, fl_l[i] + fl_s[i], 2 * mg[i]] for i, e in enumerate(ep)], "cycles": []},
           "sides": {"long": {"hour_epoch": ep, "floating_close": fl_l, "floating_min": [v - 1.0 for v in fl_l], "margin_close": mg},
                     "short": {"hour_epoch": ep, "floating_close": fl_s, "floating_min": fl_s, "margin_close": mg}},
           "cycles_raw": cyc}
    E = _ep("2014-12-01")
    re_ = window_row(doc, a0, E)
    rx = window_row(doc, a0, _ep("2015-02-01"))
    ok(rx["floor"] > re_["floor"] * 5, "the crash raises the floor (%.0f against %.0f)" % (rx["floor"], re_["floor"]))
    ok(re_["carried"] and abs(re_["leg"]["fl0"] - (fl_l[47] + fl_s[47])) < 1e-9, "floating carried in at the cut start")
    b = binding_at(rx["leg"], rx["floor"])
    ok(b is not None and crash <= b < crash + 72 * H, "the floor binds in the crash (%s)" % _ts(b))
    m = machine(rx["leg"], re_["floor"])
    ok(m["alive"] == 0 and crash <= m["dead_at"] < crash + 72 * H, "the early floor dies in the crash")
    w = week_sides(doc, _ep(WEEK[0]), _ep(WEEK[1]))
    ok(w["long"]["worst_fl"] == -900.0 and w["long"]["worst_fmin"] == -901.0 and crash <= w["long"]["worst_at"], "worst buy hour of the week")
    ok(w["short"]["worst_fl"] == -5.0 and w["both"]["worst_fl"] == -905.0, "sell side and both")
    ci = carry_in(doc, a0)
    ok(ci["short"]["open"] == 1 and ci["long"]["open"] == 0, "baskets open across the start: %s" % ci)
    ok(stopped(doc) is False and stopped({"stop_out": True}) is True, "stop-out record")

    # 5. joint of two copies: income doubles, floor doubles (the piggy floor is linear in a scaled leg), yearly equal
    import t508_floor_levers as F
    lg = F._window_leg(doc, a0, E)
    j1 = joint_row([lg], (E - a0) / YEAR)
    j2 = joint_row([lg, lg], (E - a0) / YEAR)
    ok(abs(j2["income"] - 2 * j1["income"]) < 1e-6 and abs(j2["floor"] - 2 * j1["floor"]) <= 1.5, "two copies double income and floor (bisection step 0.5): %s %s / %s %s" % (j1["income"], j2["income"], j1["floor"], j2["floor"]))
    ok(tie_word(0.30, 0.305) == "tie" and tie_word(0.30, 0.31) == "won" and tie_word(0.30, 0.29) == "lost", "tie band words")

    # 5b. the clean-start proxy: a raw run that IS the early view is its own cut; a run carrying a basket in is spliced from the clean
    #     run (to the end of its curves) and the raw buy side after it, sell side flat, with the buy-side overlap measured
    lg0, how0 = proxy_leg(doc, doc, a0, E)
    ok(how0.startswith("raw cut (the early view") and lg0["fl0"] == re_["leg"]["fl0"], "the early view's own run")
    k0 = ep.index(a0)
    kend = ep.index(_ep("2014-12-20"))
    early = {"symbol": "TST", "window": [A0, "2014-12-01"], "_path": "clean",
             "sides": {"long": {"hour_epoch": ep[k0:kend], "floating_close": fl_l[k0:kend], "floating_min": fl_l[k0:kend], "margin_close": mg[k0:kend]},
                       "short": {"hour_epoch": ep[k0:kend], "floating_close": [0.0] * (kend - k0), "floating_min": [0.0] * (kend - k0), "margin_close": [0.0] * (kend - k0)}},
             "cycles_raw": [c for c in cyc if c["direction"] == 1 and c["open_time"] >= A0]}
    doc["_path"] = "raw"
    lg1, how1 = proxy_leg(doc, early, a0, _ep("2015-02-01"))
    ok("max |diff| 0.00" in how1 and lg1["fl0"] == 0.0 and not lg1["carried"], how1)
    ok(all(h[1] == fl_l[ep.index(h[0])] for h in lg1["hours"]), "the spliced floating is the buy side alone (clean sell side flat)")
    ok(lg1["hours"][0][0] == a0 and lg1["hours"][-1][0] == _ep("2015-02-01") - 3600, "the proxy spans the cut")
    a1 = a0 + 300 * H
    flat = dict(doc, _path="flat", cycles_raw=[c for c in cyc if c["direction"] == 1 and _ep_full(c["open_time"]) >= a1],
                sides={"long": dict(doc["sides"]["long"], floating_close=[0.0 if e < a1 else v for e, v in zip(ep, fl_l)]),
                       "short": {k: (v if k == "hour_epoch" else [0.0] * len(v)) for k, v in doc["sides"]["short"].items()}})
    lg2, how2 = proxy_leg(flat, early, a1, E)
    ok(how2.startswith("raw cut (no basket carried"), how2)

    # 5c. --farm helpers: cycles paired by (side, open time), one changed profit is one difference, a prefix filter drops it; hours compared;
    #     the verdict counter, the decomposition words, the section append that replaces an older farm section and keeps stage 0
    import copy
    d2 = copy.deepcopy(doc)
    late = max(range(len(d2["cycles_raw"])), key=lambda i: d2["cycles_raw"][i]["open_time"] if d2["cycles_raw"][i]["direction"] == 1 else "")
    d2["cycles_raw"][late]["profit"] = 1.5
    cc = compare_cycles(doc, d2)
    ok(cc["paired"] == len(cyc) and len(cc["differ"]) == 1 and cc["only_a"] == cc["only_b"] == 0, cc)
    ok(not compare_cycles(doc, d2, before=d2["cycles_raw"][late]["open_time"][:10])["differ"], "the prefix filter drops the late basket")
    d2["cycles_raw"].pop(0)
    ok(compare_cycles(doc, d2)["only_a"] == 1, "a basket only in one document")
    d2["sides"]["long"]["floating_close"] = [v + (0.5 if e >= crash else 0.0) for e, v in zip(ep, fl_l)]
    hh = compare_hours(doc, d2, crash)
    ok(hh["long"]["max_fl"] == 0.0 and hh["long"]["hours"] == ep.index(crash), hh)
    ok(compare_hours(doc, d2, crash + H)["long"]["max_fl"] == 0.5, "a difference after the cut shows once the cut moves")
    ok(word_counts(["won", "tie", "lost", "tie"]) == (1, 1, 2), "won/lost/tied")
    ok(decomposed({"income": 100.0, "floor": 50.0, "years": 1.0}, {"income": 90.0, "floor": 50.5, "years": 1.0}).endswith("moved: income"), "income half")
    ok(decomposed({"income": 100.0, "floor": 50.0, "years": 1.0}, {"income": 100.0, "floor": 60.0, "years": 1.0}).endswith("moved: floor"), "floor half")
    rp = os.path.join(tmp, "rep.txt")
    with io.open(rp, "w", encoding="utf-8") as f:
        f.write("STAGE 0\n")
    write_farm_section(rp, "\n" + "=" * 150 + "\nFARM, ONE CODE VINTAGE (03.11)\nfirst\n")
    write_farm_section(rp, "\n" + "=" * 150 + "\nFARM, ONE CODE VINTAGE (03.11)\nsecond\n")
    body = io.open(rp, encoding="utf-8").read()
    ok(body.startswith("STAGE 0") and "second" in body and "first" not in body and body.count("FARM, ONE CODE VINTAGE") == 1, body)
    cv = {m: {"g": 0.05} for m in T635_MULTS}
    Rf = {"vintage": {"NZDCHF": {"cycles": {"paired": 10, "differ": [((-1, "2015-01-15T11:54:42.238"), 174.06, 102.89, "", "", 6, 5)], "only_a": 0, "only_b": 0},
                                 "ticks": (1, 1)}},
          "legs": {s_: {"ext": {"income": 100.0, "years": 4.7, "floor": 10.0}, "control": {"income": 100.0, "years": 4.5, "floor": 10.0}} for s_ in LIVE},
          "splice": {"floor": 100.0},
          "joint": {"control": {"income": 1000.0, "years": 4.5, "floor": 100.0, "yearly": 2.222}, "ext": {"income": 900.0, "years": 4.7, "floor": 100.0, "yearly": 1.915}},
          "t635_ctl": {"curve": {"history": cv}, "deaths": {"history": {12.0: (0, 17, 0)}}},
          "t635_ext": {"curve": {"history": cv}, "deaths": {"history": {12.0: (0, 17, 0)}}},
          "t629_ctl": {"port_words": {("A", "long"): "won", ("A", "short"): "tie"}}, "t629_ext": {"port_words": {("A", "long"): "tie", ("A", "short"): "tie"}}}
    Rf["legs"]["NZDUSD"]["ext"]["floor"] = 104.0
    Rf["legs"]["USDJPY"]["ext"]["income"] = 50.0
    fs = {x[0]: x[2] for x in farm_score(Rf)}
    ok(fs == {"F1": "miss", "F2": "hit", "F3": "hit", "F4": "hit"}, fs)
    Rf["t635_ext"]["deaths"]["history"][12.0] = (1, 17, 2)
    Rf["legs"]["NZDUSD"]["ext"]["floor"] = 106.0
    Rf["legs"]["USDJPY"]["ext"]["income"] = 100.0
    Rf["legs"]["EURCAD"]["ext"]["income"] = 40.0
    fs = {x[0]: x[2] for x in farm_score(Rf)}
    ok(fs["F4"] == "miss" and fs["F2"] == "miss" and fs["F3"] == "hit except the driver", fs)
    Rf["joint"]["ext"]["floor"] = 130.0
    ok({x[0]: x[2] for x in farm_score(Rf)}["F3"] == "miss", "F3 misses when the floor moves")

    # 6. scoring on synthetic facts
    src = {"setter": "GBPCHF", "setter_window": ("2008-02-01", "2014-12-01"), "setter_seam": {"seam": True, "holds": [("2008-01-01", "2015-01-01")]}}
    tape = {"NZDCHF": {"stats": {"empty_hours_snb_day": [], "jump": {"pips": 1200.0, "from": _ep("2015-01-15 09:31"), "to": _ep("2015-01-15 09:32"), "gap_s": 60.0}}}}
    legs = {"NZDCHF": {"week": {"long": {"worst_fl": -500.0, "worst_at": crash}}, "common": {"floor": 400.0}, "cuts": {"pre_week": {"floor": 1.0}, "post_week": {"floor": 9.0}}},
            "EURUSD": {"cuts": {"pre_week": {"floor": 100.0}, "post_week": {"floor": 104.0}}},
            "USDJPY": {"cuts": {"pre_week": {"floor": 100.0}, "post_week": {"floor": 100.0}}}}
    joint = {"common": {"floor": 100.0}, "cuts": {"ext": {"floor": 111.0}, "early_end": {"floor": 100.0}}}
    sc = {s[0]: s[2] for s in score(src, tape, legs, joint)}
    ok(sc == {"S1": "miss", "S2": "hit", "S3": "hit", "S4": "hit", "S5": "hit"}, sc)
    legs["EURUSD"]["cuts"]["post_week"]["floor"] = 106.0
    tape["NZDCHF"]["stats"]["jump"]["pips"] = 512.0
    joint["cuts"]["ext"]["floor"] = 109.0
    sc = {s[0]: s[2] for s in score(src, tape, legs, joint)}
    ok(sc["S4"] == "miss" and sc["S2"] == "miss" and sc["S5"] == "miss", sc)
    joint["cuts"]["ext"]["floor"], joint["cuts"]["early_end"]["floor"] = 140.0, 139.0
    ok({s[0]: s[2] for s in score(src, tape, legs, joint)}["S5"] == "hit by the letter, miss by the mechanism", "S5 split by the mechanism")
    src["setter_seam"]["seam"] = False
    ok({s[0]: s[2] for s in score(src, tape, legs, joint)}["S1"] == "hit", "S1 hit without a seam")
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)
    print("[t641] self-test: %d checks passed" % n_ok[0])
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--write", default="")
    ap.add_argument("--json", default="")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--farm", action="store_true", help="the one-vintage farm comparison (T-641 step 1-2); --write appends its section")
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    if args.farm:
        R = farm_census(log=lambda *a: print(*a, file=sys.stderr, flush=True))
        txt = render_farm(R)
        if args.write:
            write_farm_section(args.write, txt)
            print("[t641] farm section appended to %s" % args.write)
        else:
            sys.stdout.write(txt)
        return 0
    if args.report:
        txt, R = run_report(log=lambda *a: print(*a, file=sys.stderr, flush=True))
        if args.write:
            with io.open(args.write, "w", encoding="utf-8", newline="\n") as f:
                f.write(txt)
            print("[t641] written %s" % args.write)
        else:
            sys.stdout.write(txt)
        if args.json:
            slim = {"scores": R["scores"], "joint": {k: v for k, v in R["joint"].items() if k not in ("week_worst",)},
                    "legs": {s: {k: v for k, v in L.items() if k not in ("ext_leg",)} for s, L in R["legs"].items()}}
            with io.open(args.json, "w", encoding="utf-8") as f:
                json.dump(slim, f, default=str, indent=1)
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
