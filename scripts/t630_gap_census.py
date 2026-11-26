# -*- coding: utf-8 -*-
"""T-630 stage (0): THE GAP CENSUS OF THE LIVE LEGS - zero engine, the tapes the runs read and the baskets of existing documents.

WHY (docs/tasks.yaml T-630, accept (1); predictions P1-P7 in predict_1102). The EA's gap block (GapControl, op_stop / no_gap / inc_lot)
acts only when price jumps past a knee level by GapMinPips (10) between two ticks. Before any engine run: how often does such a jump
happen on our legs at all, and how often while a basket of the side the jump goes AGAINST is open (only then can a skipped knee exist).

WHAT IT COUNTS, per live leg (7) and era (early 2010-05-20..2014-12-01, mid 2015-01-20..2022-05-01, ours 2022-06-01..2026-07-15),
on the tick window [from, to) of the era:
  * a DOWN jump = the ASK falls by >= X pips between two consecutive ticks (the price a BUY knee is bought at: it goes against the buy
    basket); an UP jump = the BID rises by >= X pips (the price a SELL knee is sold at: against the sell basket). Both on the side's own
    execution price, because that is the price the side's knee levels are crossed by; the MID move of the same tick pair is printed
    beside (a jump of one quote with the mid moving less is a spread blow-out or its collapse, not a move of the market);
  * X = 10 (the champions' gap_min_pips) and X = the side's base step + 10 (grid_step_base_pips_buy for down jumps, _sell for up jumps;
    a jump of step + 10 skips a knee from anywhere between two levels at the base step - deeper knees are wider, grid_add_pips);
  * whether a basket of the side against which the jump goes was open at that moment: open_time <= the tick before the jump and
    close_time >= the jump tick (a basket opened BY the jump tick has no skipped knee), from the cycles of the documents the runs wrote
    (early / mid: logs/t614_farm_pool/t629/<SYM>_noop_<window>.farm.json.gz cycles_raw, the T-629 noop controls; ours: the T215 robo
    champion control card's cycles, the view scripts/t629_side_burden.py and t508_floor_levers read);
  * the reopen class of the jump: weekend (the tick before is >= 24 h earlier on a Friday / Saturday, the jump tick on Sunday / Monday of
    the server clock), holiday (>= 24 h otherwise), pause (1-24 h), intraday.
THE TAPES are the ones the runs read: history = the main-symbol ticks file named in the noop document's farm meta ("chosen", the
Dukascopy covering merge tick_cache._find_covering_window picked on the farm, /data2/tick_cache_hist); ours = the T215 manifest's
tape_slice (D:/Nevod_tick_cache, the farm copy /data2/tick_cache). The census checks each tape by its OWN tick count against the
document's (T-241: a matching name is not the same input) and by sha256 against the manifest / the .sha256 beside the local copy.
THE CLOCK is the tape's server time (EET with European DST on the Dukascopy merges, BrokerR server time on ours); the cycles carry
the same clock (the first cycle of a card opens on the first tick to the millisecond). The seam 2014-12-01..2015-01-20 between the
early and the mid view (the SNB day, T-641) is scanned on the early tape for reference; no view runs on it, so no basket is judged there.

    python -X utf8 scripts/t630_gap_census.py --plan                                   # jobs.json for the farm (tapes, windows, hashes)
    python3 t630_gap_census.py --scan-jobs jobs.json --out-dir res --workers 6         # ON THE FARM: numpy + pyarrow only
    python3 t630_gap_census.py --scan-one FILE --windows 2016-10-01:2016-10-15 --out x.json --pip 0.0001     # the mini-run
    python -X utf8 scripts/t630_gap_census.py --report --res DIR --write docs/reports/T630_gap_census.txt [--stamp "`date`"]
    python -X utf8 scripts/t630_gap_census.py --self-test

table:ok - the tables are counts of tick jumps on tapes, not run results: no income, floor or trades exist at stage 0.
leg:ok - no lever is judged here: the per-leg x era rows ARE the answer (the prior for stage 1).
"""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

LIVE = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
ERAS = {"early": ("2010-05-20", "2014-12-01"), "mid": ("2015-01-20", "2022-05-01"), "ours": ("2022-06-01", "2026-07-15")}
ERA_ORDER = ("early", "mid", "ours")
SEAM = ("2014-12-01", "2015-01-20")           # between the early and the mid view; scanned on the early tape, no baskets
GAP_MIN = 10.0                               # the champions' gap_min_pips_base_buy / _sell
GRACE_DAYS = 21                              # scripts/t470_history.GRACE_DAYS: the worker's tick window is [from, to + grace]
NS = 10 ** 9
DAY_NS = 86400 * NS
HOUR_NS = 3600 * NS
FARM_HIST = "/data2/tick_cache_hist"
FARM_OURS = "/data2/tick_cache"
LOCAL_OURS = r"<DATA>\tick_cache"
T629_DIR = os.path.join(ROOT, "logs", "t614_farm_pool", "t629")
TOP = 10


def pip_of(sym: str) -> float:
    return 0.01 if sym.upper().endswith("JPY") else 0.0001


def ns_of(day: str) -> int:
    """'YYYY-MM-DD' or an ISO stamp (up to ns digits) on the tape clock to integer ns (the clock is naive: no zone is applied)."""
    import numpy as np
    s = str(day).replace(" ", "T")
    return int(np.datetime64(s, "ns").astype("int64"))


def stamp(t_ns: int, fmt: str = "%Y-%m-%d %H:%M:%S") -> str:
    return dt.datetime.fromtimestamp(int(t_ns) // NS, dt.timezone.utc).strftime(fmt)


def weekday(t_ns: int) -> int:
    """Monday = 0 .. Sunday = 6 of the tape clock."""
    return dt.datetime.fromtimestamp(int(t_ns) // NS, dt.timezone.utc).weekday()


def reopen_class(t_prev: int, t: int) -> str:
    gap = t - t_prev
    if gap >= DAY_NS:
        return "weekend" if weekday(t_prev) in (4, 5) and weekday(t) in (6, 0) else "holiday"
    if gap >= HOUR_NS:
        return "pause"
    return "intraday"


# ----------------------------------------------------------------------------- the farm half: numpy + pyarrow only
def scan_tape(path: str, windows: dict, pip: float, thr: float = GAP_MIN, batch_log=None) -> dict:
    """One pass over a tick parquet (columns time / bid / ask) in row-group order, the last tick of a group carried into the next.
    Returns the jumps of >= thr pips (ask down or bid up) over the WHOLE file as [t_prev, t, bid0, ask0, bid1, ask1] (ns, prices) and,
    per window name, the tick counts in [a, b) and [a, b + grace) with the first and last tick inside [a, b)."""
    import numpy as np
    import pyarrow.parquet as pq
    pf = pq.ParquetFile(path)
    win = {k: (ns_of(a), ns_of(b)) for k, (a, b) in windows.items()}
    out = {"path": path, "rows": 0, "dropped": 0, "nonmono": 0, "groups": pf.metadata.num_row_groups, "jumps": [],
           "windows": {k: {"a": windows[k][0], "b": windows[k][1], "n": 0, "n_grace": 0, "first": None, "last": None} for k in windows}}
    carry = None
    eps = 1e-6
    for gi in range(pf.metadata.num_row_groups):
        tb = pf.read_row_group(gi, columns=["time", "bid", "ask"])
        t = tb.column("time").to_numpy().astype("datetime64[ns]").astype("int64")
        bid = tb.column("bid").to_numpy().astype("float64")
        ask = tb.column("ask").to_numpy().astype("float64")
        out["rows"] += int(t.size)
        good = np.isfinite(bid) & np.isfinite(ask) & (bid > 0) & (ask > 0)
        out["dropped"] += int((~good).sum())
        t, bid, ask = t[good], bid[good], ask[good]
        for k, (a, b) in win.items():
            m = (t >= a) & (t < b)
            W = out["windows"][k]
            W["n"] += int(m.sum())
            W["n_grace"] += int(((t >= a) & (t < b + GRACE_DAYS * DAY_NS)).sum())
            if m.any():
                tf, tl = int(t[m][0]), int(t[m][-1])
                W["first"] = tf if W["first"] is None else min(W["first"], tf)
                W["last"] = tl if W["last"] is None else max(W["last"], tl)
        if carry is not None:
            t = np.concatenate(([carry[0]], t))
            bid = np.concatenate(([carry[1]], bid))
            ask = np.concatenate(([carry[2]], ask))
        if t.size >= 2:
            out["nonmono"] += int((np.diff(t) < 0).sum())
            da = np.round((ask[1:] - ask[:-1]) / pip, 1)
            db = np.round((bid[1:] - bid[:-1]) / pip, 1)
            hit = np.nonzero((da <= -thr + eps) | (db >= thr - eps))[0]
            for j in hit.tolist():
                out["jumps"].append([int(t[j]), int(t[j + 1]), float(bid[j]), float(ask[j]), float(bid[j + 1]), float(ask[j + 1])])
        if t.size:
            carry = (int(t[-1]), float(bid[-1]), float(ask[-1]))
        if batch_log and gi % 20 == 0:
            batch_log("[t630] %s group %d/%d rows %d jumps %d" % (os.path.basename(path), gi + 1, out["groups"], out["rows"], len(out["jumps"])))
    return out


def sha256_of(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def _scan_job(job: dict) -> str:
    import time
    t0 = time.time()
    res = scan_tape(job["path"], job["windows"], job["pip"], batch_log=lambda s: print(s, flush=True))
    res["sha256"] = sha256_of(job["path"]) if job.get("hash", True) else None
    res["bytes"] = os.path.getsize(job["path"])
    res["job"] = job
    res["seconds"] = round(time.time() - t0, 1)
    out = os.path.join(job["out_dir"], "%s.json" % job["name"])
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(res, f)
    os.replace(tmp, out)
    print("[t630] DONE %s rows %d jumps %d %.0f s" % (job["name"], res["rows"], len(res["jumps"]), res["seconds"]), flush=True)
    return out


def scan_jobs(jobs_path: str, out_dir: str, workers: int) -> None:
    from multiprocessing import Pool
    with open(jobs_path, encoding="utf-8") as f:
        jobs = json.load(f)["jobs"]
    os.makedirs(out_dir, exist_ok=True)
    todo = []
    for j in jobs:
        j = dict(j, out_dir=out_dir)
        if os.path.exists(os.path.join(out_dir, "%s.json" % j["name"])):
            print("[t630] skip %s (done)" % j["name"], flush=True)
            continue
        todo.append(j)
    todo.sort(key=lambda j: -os.path.getsize(j["path"]))          # the largest first
    with Pool(max(1, min(workers, 8))) as p:
        for _ in p.imap_unordered(_scan_job, todo):
            pass
    print("[t630] ALL DONE", flush=True)


# ----------------------------------------------------------------------------- the local half: plan
def _meta_tape(sym: str, era: str) -> str:
    a, b = ERAS[era]
    p = os.path.join(T629_DIR, "%s_noop_%s_%s.farm.json.gz.meta.json" % (sym, a, b))
    with io.open(p, encoding="utf-8") as f:
        m = json.load(f)
    names = sorted({c[1] for c in m.get("chosen") or [] if c[0] == "ticks" and c[2] == sym})
    if len(names) != 1:
        raise SystemExit("[t630] %s %s: the farm meta names %d main-symbol tick files (%s)" % (sym, era, len(names), names))
    return names[0]


def _ours_manifest(sym: str) -> tuple:
    import glob
    ps = sorted(glob.glob(os.path.join(ROOT, "run_catalog", "T215_ROBO_%s__p*" % sym, "manifest.json")))
    if len(ps) != 1:
        raise SystemExit("[t630] %s: %d T215 robo manifests" % (sym, len(ps)))
    with io.open(ps[0], encoding="utf-8") as f:
        man = json.load(f)
    return man, os.path.dirname(ps[0])


def steps() -> dict:
    """{sym: (step_buy, step_sell)} of the champion card config (t514 champion_card_config over t215_realmoney.champion_of, the resolver
    t485_reserve.champion_ref uses), checked equal to the T215 robo control arm the ours card ran."""
    for p in (ROOT, os.path.join(ROOT, "scripts")):
        if p not in sys.path:
            sys.path.insert(0, p)
    import t514_lever_tournament as K
    import t485_reserve as R
    out = {}
    for sym in LIVE:
        cfg = K.champion_card_config(sym)
        man, _d = _ours_manifest(sym)
        ctl = man["arms"]["control"]
        sb, ss = int(cfg["grid_step_base_pips_buy"]), int(cfg["grid_step_base_pips_sell"])
        if (int(ctl["grid_step_base_pips_buy"]), int(ctl["grid_step_base_pips_sell"])) != (sb, ss):
            raise SystemExit("[t630] %s: champion step %s/%s != T215 control %s/%s" % (sym, sb, ss, ctl["grid_step_base_pips_buy"], ctl["grid_step_base_pips_sell"]))
        out[sym] = {"buy": sb, "sell": ss, "ref": list(R.champion_ref(sym)), "gap_control": cfg.get("gap_control"),
                    "gap_min": [cfg.get("gap_min_pips_base_buy"), cfg.get("gap_min_pips_base_sell")], "gap_max_stop": cfg.get("gap_max_stop_orders"),
                    "run_id_card": man.get("run_id")}
    return out


def plan(out_path: str) -> dict:
    jobs, tapes = [], {}
    for sym in LIVE:
        for era in ("early", "mid"):
            name = _meta_tape(sym, era)
            w = {era: ERAS[era]}
            if era == "early":
                w["seam"] = SEAM
            jobs.append({"name": "%s_%s" % (sym, era), "sym": sym, "era": era, "path": FARM_HIST + "/" + name, "windows": w, "pip": pip_of(sym)})
            tapes[(sym, era)] = name
        man, _d = _ours_manifest(sym)
        name = man["tape_slice"]
        jobs.append({"name": "%s_ours" % sym, "sym": sym, "era": "ours", "path": FARM_OURS + "/" + name, "windows": {"ours": ERAS["ours"]}, "pip": pip_of(sym)})
        tapes[(sym, "ours")] = name
    doc = {"task": "T-630", "jobs": jobs}
    with io.open(out_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    return doc


# ----------------------------------------------------------------------------- the local half: baskets and the census
def baskets_hist(sym: str, era: str) -> tuple:
    a, b = ERAS[era]
    p = os.path.join(T629_DIR, "%s_noop_%s_%s.farm.json.gz" % (sym, a, b))
    with gzip.open(p, "rt", encoding="utf-8") as f:
        d = json.load(f)
    return d.get("cycles_raw") or [], d.get("ticks"), os.path.relpath(p, ROOT).replace("\\", "/")


def baskets_ours(sym: str) -> tuple:
    import glob
    for p in (ROOT, os.path.join(ROOT, "scripts")):
        if p not in sys.path:
            sys.path.insert(0, p)
    from python_bridge.catalog import cardfile
    import t485_reserve as R
    ps = sorted(glob.glob(os.path.join(ROOT, "run_catalog", "T215_ROBO_%s__p*" % sym, "control.json*")))
    c = cardfile.read_json(ps[0])
    pl = c.get("payload") or {}
    return R.cycles_raw(pl.get("cycles")), pl.get("tick_count"), os.path.relpath(ps[0], ROOT).replace("\\", "/"), pl.get("tick_cache_sha256")


def intervals(cycles: list, direction: int) -> list:
    """[(open_ns, close_ns or None, levels)] of the side's baskets, open order."""
    out = []
    for c in cycles:
        if c.get("direction") != direction or not c.get("open_time"):
            continue
        ce = ns_of(c["close_time"]) if c.get("close_time") else None
        out.append((ns_of(c["open_time"]), ce, int(c.get("levels") or 0)))
    out.sort()
    return out


def basket_at(iv: list, t_prev: int, t: int):
    """The basket of the side open across the jump: open_time <= t_prev and (close_time is None or close_time >= t). None if none."""
    import bisect
    k = bisect.bisect_right([x[0] for x in iv], t_prev) if iv else 0
    for o, c, lv in reversed(iv[max(0, k - 50):k]):
        if c is None or c >= t:
            return (o, c, lv)
    return None


def coverage(iv: list, a: int, b: int) -> float:
    """Share of [a, b) during which a basket of the side is open (union of intervals)."""
    tot, cur = 0, a
    for o, c, _lv in iv:
        c = b if c is None else min(c, b)
        o = max(o, cur)
        if c > o:
            tot += c - o
            cur = c
    return tot / float(b - a) if b > a else 0.0


def jumps_of(res: dict, window: str, pip: float) -> list:
    """The scan's jumps inside the window [a, b) (by the jump tick), one row per (tick pair, side): side 'down' = ask fell (against buy),
    'up' = bid rose (against sell); exec = the side's execution-price move in pips (positive), mid = the mid move along it."""
    a, b = ns_of(res["windows"][window]["a"]), ns_of(res["windows"][window]["b"])
    out = []
    for t0, t1, b0, a0, b1, a1 in res["jumps"]:
        if not (a <= t1 < b):
            continue
        da, db = round((a1 - a0) / pip, 1), round((b1 - b0) / pip, 1)
        mid = round(((a1 + b1) - (a0 + b0)) / 2.0 / pip, 1)
        if da <= -GAP_MIN + 1e-6:
            out.append({"t_prev": t0, "t": t1, "side": "down", "exec": -da, "mid": -mid, "cls": reopen_class(t0, t1),
                        "spread0": round((a0 - b0) / pip, 1), "spread1": round((a1 - b1) / pip, 1)})
        if db >= GAP_MIN - 1e-6:
            out.append({"t_prev": t0, "t": t1, "side": "up", "exec": db, "mid": mid, "cls": reopen_class(t0, t1),
                        "spread0": round((a0 - b0) / pip, 1), "spread1": round((a1 - b1) / pip, 1)})
    return out


def census_cell(jumps: list, step: dict, iv_buy: list, iv_sell: list) -> dict:
    """Counts of one leg x era. Each jump gets its threshold flags, the against-side basket and the mid confirmation."""
    rows = []
    for j in jumps:
        st = step["buy"] if j["side"] == "down" else step["sell"]
        iv = iv_buy if j["side"] == "down" else iv_sell
        bk = basket_at(iv, j["t_prev"], j["t"])
        rows.append(dict(j, step=st, big=j["exec"] >= st + GAP_MIN - 1e-6, inside=bk is not None,
                         basket=None if bk is None else {"open": bk[0], "close": bk[1], "levels": bk[2]}, mid_ok=j["mid"] >= GAP_MIN - 1e-6))
    C = {"rows": rows}
    for key, sel in (("n10", lambda r: True), ("nbig", lambda r: r["big"])):
        sub = [r for r in rows if sel(r)]
        C[key] = len(sub)
        C[key + "_down"] = sum(1 for r in sub if r["side"] == "down")
        C[key + "_up"] = sum(1 for r in sub if r["side"] == "up")
        C[key + "_in"] = sum(1 for r in sub if r["inside"])
        C[key + "_mid"] = sum(1 for r in sub if r["mid_ok"])
        C[key + "_in_mid"] = sum(1 for r in sub if r["inside"] and r["mid_ok"])
        C[key + "_wk"] = sum(1 for r in sub if r["cls"] == "weekend")
        C[key + "_hol"] = sum(1 for r in sub if r["cls"] == "holiday")
        C[key + "_pause"] = sum(1 for r in sub if r["cls"] == "pause")
        C[key + "_in_intra"] = sum(1 for r in sub if r["inside"] and r["cls"] == "intraday")
        C[key + "_clean"] = sum(1 for r in sub if r["inside"] and r["cls"] == "intraday" and r["mid_ok"])
    # P5 prior: a jump that skips MORE than 3 knee levels at the base step from anywhere (exec >= 4 x step + 10), inside a basket against it
    C["n4"] = sum(1 for r in rows if r["inside"] and r["exec"] >= 4 * r["step"] + GAP_MIN - 1e-6)
    C["n4_clean"] = sum(1 for r in rows if r["inside"] and r["mid_ok"] and r["cls"] == "intraday" and r["exec"] >= 4 * r["step"] + GAP_MIN - 1e-6)
    C["top"] = sorted(rows, key=lambda r: -r["exec"])[:TOP]
    return C


def build(res_dir: str, log=print) -> dict:
    ST = steps()
    R = {"steps": ST, "cells": {}, "seam": {}, "tapes": {}}
    for sym in LIVE:
        pip = pip_of(sym)
        for era in ERA_ORDER:
            p = os.path.join(res_dir, "%s_%s.json" % (sym, era))
            with io.open(p, encoding="utf-8") as f:
                res = json.load(f)
            if era == "ours":
                cyc, doc_ticks, src, card_sha = baskets_ours(sym)
                man, d = _ours_manifest(sym)
                local = os.path.join(LOCAL_OURS, man["tape_slice"] + ".sha256")
                want_sha = None
                try:
                    with io.open(local, encoding="utf-8") as f:
                        want_sha = f.read().split()[-1].strip()
                except OSError:
                    pass
                want_sha = card_sha or want_sha
                n_have = res["windows"][era]["n"]
            else:
                cyc, doc_ticks, src = baskets_hist(sym, era)
                want_sha = _manifest_sha(os.path.basename(res["path"]))
                n_have = res["windows"][era]["n"]
            W = res["windows"][era]
            a, b = ns_of(ERAS[era][0]), ns_of(ERAS[era][1])
            ivb, ivs = intervals(cyc, 1), intervals(cyc, -1)
            J = jumps_of(res, era, pip)
            C = census_cell(J, ST[sym], ivb, ivs)
            C.update({"tape": os.path.basename(res["path"]), "sha_ok": (want_sha == res.get("sha256")) if want_sha else None,
                      "ticks": n_have, "ticks_grace": W["n_grace"], "doc_ticks": doc_ticks, "doc": src,
                      "ident": "=[a,b)" if doc_ticks == n_have else ("=[a,b+21d)" if doc_ticks == W["n_grace"] else "DIFFERS"),
                      "first": W["first"], "last": W["last"], "tape_rows": res["rows"], "dropped": res["dropped"], "nonmono": res["nonmono"],
                      "cov_buy": coverage(ivb, a, b), "cov_sell": coverage(ivs, a, b), "n_baskets": (len(ivb), len(ivs))})
            R["cells"][(sym, era)] = C
            log("[t630] %s %s: >=10 %d (in %d), >=step+10 %d (in %d), ticks %s doc %s %s" % (sym, era, C["n10"], C["n10_in"], C["nbig"], C["nbig_in"], n_have, doc_ticks, C["ident"]))
            if era == "early":
                Js = jumps_of(res, "seam", pip)
                R["seam"][sym] = census_cell(Js, ST[sym], [], [])
                R["seam"][sym]["ticks"] = res["windows"]["seam"]["n"]
    return R


def _manifest_sha(name: str):
    p = os.path.join(ROOT, "logs", "t614_tapes_manifest.json")
    try:
        with io.open(p, encoding="utf-8") as f:
            m = json.load(f)
        e = (m.get("files") or {}).get(name) or {}
        return e.get("sha256")
    except (OSError, ValueError):
        return None


# ----------------------------------------------------------------------------- scoring
NAMED = {"NZDCHF": "2015-01-15", "GBPCAD": "2016-10-07", "USDJPY": "2019-01-03", "AUDCAD": "2019-01-03"}


def score_p1(R: dict) -> dict:
    """P1: (a) on ours no leg has more than 5 jumps of step + 10; (b) each history era has more such jumps (7-leg total) than ours;
    (c) the largest jump of the named legs sits on the named date - inside an era view (NZDCHF's 2015-01-15 lies in the seam between the
    views, so it is looked for in the seam and counted as a miss of (c) for the views)."""
    ours = {s: R["cells"][(s, "ours")]["nbig"] for s in LIVE}
    tot = {e: sum(R["cells"][(s, e)]["nbig"] for s in LIVE) for e in ERA_ORDER}
    a_ok = max(ours.values()) <= 5
    b_ok = tot["early"] > tot["ours"] and tot["mid"] > tot["ours"]
    c = {}
    for s, day in NAMED.items():
        best = None
        for e in ("early", "mid"):
            top = R["cells"][(s, e)]["top"]
            if top and (best is None or top[0]["exec"] > best[1]["exec"]):
                best = (e, top[0])
        got = stamp(best[1]["t"], "%Y-%m-%d") if best else None
        c[s] = {"named": day, "largest_in_views": got, "era": best[0] if best else None, "pips": best[1]["exec"] if best else None,
                "hit": got == day}
        rows = sorted((r for e in ("early", "mid") for r in R["cells"][(s, e)].get("rows", [])), key=lambda r: -r["exec"])
        on = [(i + 1, r) for i, r in enumerate(rows) if stamp(r["t"], "%Y-%m-%d") == day]
        c[s]["named_day"] = (on[0][0], on[0][1]["exec"], stamp(on[0][1]["t"], "%H:%M:%S")) if on else None
        sm = R["seam"].get(s, {}).get("top") or []
        c[s]["seam_largest"] = (stamp(sm[0]["t"], "%Y-%m-%d"), sm[0]["exec"]) if sm else None
    c_ok = all(v["hit"] for v in c.values())
    return {"a": (a_ok, ours), "b": (b_ok, tot), "c": (c_ok, c), "hit": a_ok and b_ok and c_ok}


def refusal(R: dict) -> dict:
    """The accept's refusal clause: 'if stage 0 finds no jump inside a live basket on any cell, the farm stage is not run'. Read on the
    gap threshold (>= 10 pips against an open basket of the side); the step + 10 reading is printed beside."""
    n10 = {k: v["n10_in"] for k, v in R["cells"].items()}
    nbig = {k: v["nbig_in"] for k, v in R["cells"].items()}
    n10m = {k: v["n10_in_mid"] for k, v in R["cells"].items()}
    return {"cells_with_10_in": sum(1 for v in n10.values() if v), "cells_with_big_in": sum(1 for v in nbig.values() if v),
            "cells_with_10_in_mid": sum(1 for v in n10m.values() if v), "refuse": not any(n10.values())}


# ----------------------------------------------------------------------------- report
def hole(r: dict) -> str:
    """The time between the two ticks of a jump: seconds below a minute, else h:mm."""
    g = (r["t"] - r["t_prev"]) / float(NS)
    if g < 60:
        return "%.1fs" % g
    return "%dh%02d" % (int(g // 3600), int(g % 3600 // 60))


def render(R: dict, stamp_text: str = "") -> str:
    o = io.StringIO()
    p = lambda *a: print(*a, file=o)
    tapes = "; ".join("%s %s=%s" % (s, e, R["cells"][(s, e)]["tape"]) for s in LIVE for e in ERA_ORDER)
    p("ПРОИСХОЖДЕНИЕ: scripts/t630_gap_census.py --report (T-630 stage 0, zero engine), farm scan /data2/t630 (python3, numpy + pyarrow), date by `date`: %s;"
      " clock = the tape's server time (Dukascopy merges EET with European DST, Robo server time on ours), cycles on the same clock; tapes: %s"
      % (stamp_text or "-", tapes))
    p("")
    p("T-630 STAGE 0: TICK-TO-TICK JUMPS ON THE LIVE LEGS AND WHETHER A BASKET OF THE SIDE THEY GO AGAINST WAS OPEN")
    p("  down = ASK fell between two consecutive ticks (against the BUY basket), up = BID rose (against the SELL basket), in pips of the side's")
    p("  execution price; '>=10' = the champions' gap_min_pips 10; 'big' = >= base step of that side + 10; 'in' = a basket of the side the jump")
    p("  goes against was open across the jump (opened at or before the tick before, closed at or after the jump tick); 'mid' = the mid moved")
    p("  >= 10 pips the same way too (else a spread blow-out or its collapse); wk = weekend reopen (tick before >= 24 h earlier on Fri/Sat, jump")
    p("  tick on Sun/Mon), hol = other reopen >= 24 h, pause = 1-24 h. Eras: early %s..%s, mid %s..%s, ours %s..%s (half-open)." % (
        ERAS["early"] + ERAS["mid"] + ERAS["ours"]))
    p("")
    p("STEPS AND GAP SETTINGS OF THE CHAMPIONS (champion card config via t215_realmoney.champion_of = t485_reserve.champion_ref; equal to the T215 robo control arm):")
    for s in LIVE:
        st = R["steps"][s]
        p("  %-6s %-22s step buy %3d sell %3d  gap_control %s gap_min %s max_stop_orders %s" % (
            s, "%s/%s" % tuple(st["ref"]), st["buy"], st["sell"], st["gap_control"], st["gap_min"], st["gap_max_stop"]))
    p("")
    p("TAPE IDENTITY (T-241: the tape by its own tick count against the document the baskets come from; sha256 against the T-614 manifest / the card):")
    p("  %-6s %-5s %-58s %11s %11s %-12s %-6s %8s %8s" % ("leg", "era", "tape", "ticks [a,b)", "doc ticks", "count", "sha256", "dropped", "nonmono"))
    for s in LIVE:
        for e in ERA_ORDER:
            C = R["cells"][(s, e)]
            p("  %-6s %-5s %-58s %11d %11s %-12s %-6s %8d %8d" % (s, e, C["tape"], C["ticks"], C["doc_ticks"], C["ident"],
                                                              {True: "ok", False: "DIFF", None: "-"}[C["sha_ok"]], C["dropped"], C["nonmono"]))
    p("  basket documents: early / mid logs/t614_farm_pool/t629/<SYM>_noop_<window>.farm.json.gz (cycles_raw); ours run_catalog/T215_ROBO_<SYM>__p*/control.json (cycles)")
    p("")
    p("THE CENSUS PER LEG x ERA (counts; 'in' = inside a live basket of the side the jump goes against):")
    p("  %-6s %-5s %5s %5s | %5s %4s %4s %4s %4s %4s | %5s %4s %4s %4s %4s %4s %4s %4s %4s %5s | %9s %9s" % (
        "leg", "era", "stepB", "stepS", ">=10", "down", "up", "in", "mid", "in+m", "big", "down", "up", "in", "mid", "in+m", "wk", "hol", "paus", "clean", "cov buy", "cov sell"))
    for e in ERA_ORDER:
        for s in LIVE:
            C = R["cells"][(s, e)]
            st = R["steps"][s]
            p("  %-6s %-5s %5d %5d | %5d %4d %4d %4d %4d %4d | %5d %4d %4d %4d %4d %4d %4d %4d %4d %5d | %8.0f%% %8.0f%%" % (
                s, e, st["buy"], st["sell"], C["n10"], C["n10_down"], C["n10_up"], C["n10_in"], C["n10_mid"], C["n10_in_mid"],
                C["nbig"], C["nbig_down"], C["nbig_up"], C["nbig_in"], C["nbig_mid"], C["nbig_in_mid"], C["nbig_wk"], C["nbig_hol"],
                C["nbig_pause"], C["nbig_clean"], 100 * C["cov_buy"], 100 * C["cov_sell"]))
        tot = lambda k: sum(R["cells"][(s, e)][k] for s in LIVE)
        p("  %-6s %-5s %5s %5s | %5d %4d %4d %4d %4d %4d | %5d %4d %4d %4d %4d %4d %4d %4d %4d %5d |" % (
            "7 legs", e, "", "", tot("n10"), tot("n10_down"), tot("n10_up"), tot("n10_in"), tot("n10_mid"), tot("n10_in_mid"),
            tot("nbig"), tot("nbig_down"), tot("nbig_up"), tot("nbig_in"), tot("nbig_mid"), tot("nbig_in_mid"), tot("nbig_wk"), tot("nbig_hol"), tot("nbig_pause"), tot("nbig_clean")))
    p("  paus = big jumps across a 1-24 h hole of the tape; clean = big, inside a live basket against it, mid-confirmed AND intraday (no reopen, no hole):")
    p("  the jump a gap block meets in a running market. cov buy / cov sell = share of the era during which a basket of that side is open")
    p("  (the chance level of 'in' for a jump at a random moment: baskets are open 74-97 percent of the time, so 'in' is mostly chance).")
    p("")
    p("P5 PRIOR: jumps inside a live basket against them that skip MORE than 3 knees at the base step from anywhere (exec >= 4 x step + 10;")
    p("  only there can gap_max_stop_orders 6 differ from 3; deeper knees are wider, so this is generous). all / clean (mid-confirmed, intraday):")
    for e in ERA_ORDER:
        p("  %-5s " % e + "  ".join("%s %d/%d" % (s, R["cells"][(s, e)]["n4"], R["cells"][(s, e)]["n4_clean"]) for s in LIVE))
    p("")
    p("REOPEN CLASS OF THE >=10 JUMPS INSIDE A LIVE BASKET (intraday ones are the ones a gap block meets in a running market):")
    for e in ERA_ORDER:
        p("  %-5s " % e + "  ".join("%s %d (intraday %d, wk %d)" % (s, R["cells"][(s, e)]["n10_in"], R["cells"][(s, e)]["n10_in_intra"],
                                                                   sum(1 for r in R["cells"][(s, e)]["rows"] if r["inside"] and r["cls"] == "weekend")) for s in LIVE))
    p("")
    p("THE 10 LARGEST PER CELL (exec pips of the side's price; mid; class; spread before -> after in pips; against-side basket open time and its final knees):")
    for s in LIVE:
        for e in ERA_ORDER:
            C = R["cells"][(s, e)]
            p("  %s %s (%d jumps >= 10):" % (s, e, C["n10"]))
            for r in C["top"]:
                bk = r["basket"]
                p("    %s  %-4s %8.1f  mid %8.1f  %-8s hole %8s  spr %6.1f -> %6.1f  big %-3s %s" % (
                    stamp(r["t"]), r["side"], r["exec"], r["mid"], r["cls"], hole(r), r["spread0"], r["spread1"], "yes" if r["big"] else "no",
                    ("IN basket opened %s, %d knees" % (stamp(bk["open"], "%Y-%m-%d %H:%M"), bk["levels"])) if bk else "no basket against"))
    p("")
    allrows = [(s, e, r) for (s, e), C in R["cells"].items() for r in C["rows"]]
    allrows.sort(key=lambda x: -x[2]["exec"])
    p("THE 10 LARGEST OVERALL (21 cells):")
    for s, e, r in allrows[:TOP]:
        bk = r["basket"]
        p("  %-6s %-5s %s  %-4s %8.1f  mid %8.1f  %-8s hole %8s  %s" % (s, e, stamp(r["t"]), r["side"], r["exec"], r["mid"], r["cls"], hole(r),
                                                          ("IN basket (%d knees)" % bk["levels"]) if bk else "no basket against"))
    inrows = [x for x in allrows if x[2]["inside"]]
    p("THE 10 LARGEST INSIDE A LIVE BASKET AGAINST IT:")
    for s, e, r in inrows[:TOP]:
        bk = r["basket"]
        p("  %-6s %-5s %s  %-4s %8.1f  mid %8.1f  %-8s hole %8s  basket opened %s, %d knees, step %d" % (
            s, e, stamp(r["t"]), r["side"], r["exec"], r["mid"], r["cls"], hole(r), stamp(bk["open"], "%Y-%m-%d %H:%M"), bk["levels"], r["step"]))
    clean = [x for x in inrows if x[2]["cls"] == "intraday" and x[2]["mid_ok"] and x[2]["big"]]
    p("THE 10 LARGEST 'CLEAN' (big, inside, mid-confirmed, intraday):")
    for s, e, r in clean[:TOP]:
        bk = r["basket"]
        p("  %-6s %-5s %s  %-4s %8.1f  mid %8.1f  hole %8s  basket opened %s, %d knees, step %d" % (
            s, e, stamp(r["t"]), r["side"], r["exec"], r["mid"], hole(r), stamp(bk["open"], "%Y-%m-%d %H:%M"), bk["levels"], r["step"]))
    p("")
    p("THE SEAM %s..%s (between the early and the mid view; early tape; NO view runs on it, so no basket is judged; reference for P1):" % SEAM)
    for s in LIVE:
        S = R["seam"][s]
        top = S["top"][0] if S["top"] else None
        p("  %-6s ticks %9d  >=10 %4d  big %3d  largest %s" % (s, S["ticks"], S["n10"], S["nbig"],
                                                            ("%s %s %.1f (mid %.1f, %s)" % (stamp(top["t"]), top["side"], top["exec"], top["mid"], top["cls"])) if top else "-"))
    p("")
    P1 = score_p1(R)
    RF = refusal(R)
    p("SCORE OF P1 (p=0.70): %s" % ("HIT" if P1["hit"] else "MISS"))
    p("  (a) ours: no leg has more than 5 jumps of step + 10: %s - %s" % ("yes" if P1["a"][0] else "NO", ", ".join("%s %d" % kv for kv in P1["a"][1].items())))
    p("  (b) each history era has more (7-leg totals of step + 10 jumps): %s - early %d, mid %d, ours %d" % (
        "yes" if P1["b"][0] else "NO", P1["b"][1]["early"], P1["b"][1]["mid"], P1["b"][1]["ours"]))
    p("  (c) the largest jump of the named legs on the named dates (inside the views): %s" % ("yes" if P1["c"][0] else "NO"))
    for s, v in P1["c"][1].items():
        p("      %-6s named %s: largest in the views %s (%s, %.1f pips) %s; on the named day: %s; seam largest %s" % (
            s, v["named"], v["largest_in_views"], v["era"], v["pips"] or 0.0, "HIT" if v["hit"] else "miss",
            ("rank %d, %.1f pips at %s" % v["named_day"]) if v.get("named_day") else "no jump >= 10 (outside the views)",
            ("%s %.1f" % v["seam_largest"]) if v["seam_largest"] else "-"))
    p("")
    p("THE REFUSAL CLAUSE ('if stage 0 finds no jump inside a live basket on any cell, the farm stage is not run'), read on >= 10 pips:")
    p("  cells with a >=10 jump inside a live basket against it: %d of 21 (mid-confirmed: %d); with a step + 10 jump inside: %d of 21 -> %s" % (
        RF["cells_with_10_in"], RF["cells_with_10_in_mid"], RF["cells_with_big_in"],
        "REFUSE: the farm stage is not run" if RF["refuse"] else "the clause does NOT refuse: stage 1 is lawful by the clause"))
    p("")
    cells = R["cells"]
    n_clean = sum(1 for C in cells.values() if C["nbig_clean"])
    n_in = sum(1 for C in cells.values() if C["nbig_in"])
    n4 = sum(1 for C in cells.values() if C["n4"])
    ours_big = sum(cells[(s, "ours")]["nbig"] for s in LIVE)
    ours_wk = sum(cells[(s, "ours")]["nbig_wk"] for s in LIVE)
    mini = clean[0] if clean else None
    p("WHAT THE CENSUS IMPLIES FOR P2-P7 (a prior, not a verdict: no engine number exists yet):")
    p("  * The census counts the OPPORTUNITY, not the act. Whether the gap block fires needs the knee geometry at that tick (where price sits")
    p("    between levels, whether the ladder is already full - many of the largest jumps meet baskets of 13-15 knees), which only the engine has.")
    p("    T-163's engine evidence (no_gap equal to the base to the cent in 169 of 170 quarters, another population) and this census pull apart:")
    p("    jumps of step + 10 inside a live basket exist on %d of 21 cells, clean ones (mid-confirmed, intraday) on %d of 21. The mini-run of" % (n_in, n_clean))
    p("    accept (3) settles which one the engine follows; until then the frequency of the EVENT is unknown, only its opportunity is.")
    p("  * P2 (no_gap = base on >= 15 of 21): the tape gives no cell a free pass by absence of jumps; if P2 holds it will be by the knee")
    p("    geometry or by the block itself, which is the finding then. The prior moves AGAINST P2.")
    p("  * P3 (differences on the P1 dates): the clean in-basket jumps sit on 2016-10-07 and 2019-01-03 but also on 2019-12-13, 2015-05-08,")
    p("    2015-08-24, 2017-09-06, and %d of the %d step + 10 jumps on ours are weekend reopens: expect differences on more dates than P1 names." % (ours_wk, ours_big))
    p("  * P4 (inc_lot): the census says nothing - in the port inc_lot is an always-on lot rule (T-163), not a gap reaction.")
    p("  * P5 (max_stop_orders 6 = base on >= 18 of 21): a jump that skips more than 3 knees at the base step exists inside a basket on %d of 21" % n4)
    p("    cells (EURCAD and NZDCHF carry almost all of them: steps 4 and 8); on the other cells P5's identity is the likely outcome.")
    p("  * P6 (gap_min = step - 2 on EURCAD and NZDCHF): with the threshold at 2 / 6 pips instead of 10, the opportunity grows beyond the")
    p("    >= 10 counts above (EURCAD 2010 / 2273 / 214, NZDCHF 3279 / 3060 / 264 per era); differences on all 6 cells are the likely outcome.")
    p("  * P7: the deepest in-basket jumps meet baskets that were already deep from a slow move (the GBPCAD buy basket of 2016-02-19 takes")
    p("    the 2016-06-27, 2016-10-07, 2017-01-16 and 2017-09-06 jumps); the census is consistent with 'the worst case is a slow trend' and")
    p("    adds that jumps fall on top of it.")
    if mini:
        s, e, r = mini
        p("  * THE MINI-RUN CELL (accept 3, the largest clean jump inside a live basket): %s %s, %s %s %.1f pips against the %s basket opened %s." % (
            s, e, stamp(r["t"]), r["side"], r["exec"], "sell" if r["side"] == "up" else "buy", stamp(r["basket"]["open"], "%Y-%m-%d %H:%M")))
    p("")
    p("LIMITS. ГРАНИЦА КОРПУСА: a tick-pair census cannot see the knee levels; 'big' uses the BASE step while deeper knees are wider")
    p("  (grid_add_pips), so it overstates sure skips on deep baskets; the history tapes carry holes at round hours (paus column) and one-quote")
    p("  spread blow-outs (the mid column) that the engine reads as they are - the census reports them, it does not repair them.")
    return o.getvalue()


# ----------------------------------------------------------------------------- self-test
def self_test() -> int:
    import tempfile
    import numpy as np
    import pyarrow as pa
    import pyarrow.parquet as pq
    fails = []

    def ok(c, msg):
        print(("PASS " if c else "FAIL ") + msg)
        if not c:
            fails.append(msg)

    pip = 0.0001
    # a synthetic tape: ticks every 10 s from Wed 2020-01-01, a plant at chosen ticks, a weekend gap Fri 23:55 -> Mon 00:05
    t0 = ns_of("2020-01-01")
    n = 40000
    t = t0 + np.arange(n, dtype="int64") * 10 * NS
    bid = np.full(n, 1.10000)
    plants = {1000: -0.0012, 5000: +0.0025, 9999: -0.0010, 12000: -0.00099, 20000: +0.0060}
    for k, d in plants.items():
        bid[k:] += d
    ask = bid + 0.0002
    # a spread blow-out: ask up 15 pips at 25000, back at 25001 (the collapse is an ask drop of 15 with the mid moving 7.5)
    ask[25000] += 0.0015
    # a weekend reopen: tick 25950 is Friday 2020-01-03 23:55:00; move ticks from 25951 on to Monday 2020-01-06 00:05 and lift both
    # quotes 30 pips there
    K = 25951
    t[K:] = ns_of("2020-01-06T00:05:00") + np.arange(n - K, dtype="int64") * 10 * NS
    bid[K:] += 0.0030
    ask[K:] += 0.0030
    bid[35000] = np.nan                                            # a bad tick is dropped, the diff runs across it
    d = tempfile.mkdtemp(prefix="t630_")
    path = os.path.join(d, "SYN.parquet")
    tb = pa.table({"time": pa.array(t.astype("datetime64[ns]")), "bid": bid, "ask": ask})
    pq.write_table(tb, path, row_group_size=1000)                  # plants 1000 / 5000 / 12000 / 20000 open a row group: the carry must hold
    W = {"w": ("2020-01-01", "2020-01-10"), "head": ("2020-01-01", "2020-01-02")}
    res = scan_tape(path, W, pip)
    ok(res["rows"] == n and res["dropped"] == 1 and res["nonmono"] == 0, "rows read across %d row groups, one NaN tick dropped" % res["groups"])
    js = jumps_of(res, "w", pip)
    by = {(round(j["exec"], 1), j["side"]) for j in js}
    ok((12.0, "down") in by and (25.0, "up") in by and (10.0, "down") in by, "planted 12 down, 25 up and exactly-10 down found (10 counts)")
    ok(not any(abs(j["exec"] - 9.9) < 1e-6 for j in js), "9.9 pips is not a jump of 10")
    ok((60.0, "up") in by, "a 60-pip up jump on the first tick of a row group is found by the carry")
    coll = [j for j in js if j["side"] == "down" and abs(j["exec"] - 15.0) < 1e-6]
    ok(len(coll) == 1 and abs(coll[0]["mid"] - 7.5) < 1e-6, "a spread collapse reads exec 15 down with mid 7.5 (not mid-confirmed)")
    wk = [j for j in js if j["cls"] == "weekend"]
    ok(len(wk) == 1 and abs(wk[0]["exec"] - 30.0) < 1e-6 and wk[0]["side"] == "up", "the Monday reopen jump is classed weekend")
    ok(res["windows"]["head"]["n"] == 8640 and res["windows"]["w"]["n"] == n - 1, "tick counts per half-open window (day = 8640 ticks)")
    ok(reopen_class(ns_of("2020-12-24T23:00:00"), ns_of("2020-12-26T01:00:00")) == "holiday", "a weekday 26 h reopen is a holiday")
    ok(reopen_class(ns_of("2020-01-02T10:00:00"), ns_of("2020-01-02T12:00:00")) == "pause", "a 2 h hole is a pause")
    # baskets: a buy basket open across the 12-pip drop, none across the 25 up; a sell basket opened BY the 60-up tick does not count
    tj = {k: int(t[k]) for k in plants}
    cyc = [{"direction": 1, "open_time": stamp(tj[1000] - 100 * NS) + ".000000000", "close_time": stamp(tj[1000] + 100 * NS), "levels": 3},
           {"direction": -1, "open_time": "2020-01-01T00:00:00", "close_time": stamp(tj[5000] - 20 * NS), "levels": 1},
           {"direction": -1, "open_time": stamp(tj[20000]), "close_time": None, "levels": 2}]
    ivb, ivs = intervals(cyc, 1), intervals(cyc, -1)
    C = census_cell(js, {"buy": 4, "sell": 20}, ivb, ivs)
    r12 = [r for r in C["rows"] if abs(r["exec"] - 12.0) < 1e-6][0]
    r25 = [r for r in C["rows"] if abs(r["exec"] - 25.0) < 1e-6][0]
    r60 = [r for r in C["rows"] if abs(r["exec"] - 60.0) < 1e-6][0]
    ok(r12["inside"] and r12["basket"]["levels"] == 3, "a down jump inside an open buy basket is 'in'")
    ok(not r25["inside"], "an up jump after the sell basket closed is not 'in'")
    ok(not r60["inside"], "a basket opened BY the jump tick is not open across the jump")
    ok((r12["exec"] >= 14) == r12["big"] and (r25["exec"] >= 30) == r25["big"] and r60["big"], "big = exec >= that side's base step + 10, per side")
    ok(C["n10"] == len(js) and C["n10_in"] == 2 and C["nbig_wk"] == 1 and C["nbig_in"] == 1,
       "cell counts: two inside (12 down in the buy basket, the 30-up weekend reopen in the sell basket opened at the 60-up tick), that one big")
    ok(abs(coverage([(0, 50, 1), (40, 70, 1), (90, None, 1)], 0, 100) - 0.80) < 1e-9, "coverage = union of baskets (70 + 10 of 100)")
    ok(basket_at([(0, 10, 1), (20, None, 2)], 25, 26) == (20, None, 2) and basket_at([(0, 10, 1)], 11, 12) is None, "basket_at")
    # scoring and refusal on a stub
    stubC = lambda nbig, nin, top_day: {"nbig": nbig, "n10_in": nin, "nbig_in": 0, "n10_in_mid": nin,
                                        "top": [{"exec": 100.0, "t": ns_of(top_day)}] if top_day else []}
    R = {"cells": {}, "seam": {}}
    for s in LIVE:
        for e in ERA_ORDER:
            day = NAMED.get(s, "2012-01-01") if e == "mid" else None
            R["cells"][(s, e)] = stubC(3 if e == "ours" else 10, 0, day)
        R["seam"][s] = {"top": []}
    sc = score_p1(R)
    ok(sc["a"][0] and sc["b"][0] and sc["c"][0], "P1 parts (a) (b) (c) on a stub")
    ok(sc["hit"] is True, "P1 HIT when all three parts hold on the stub")
    R["cells"][("EURUSD", "ours")]["nbig"] = 6
    ok(score_p1(R)["hit"] is False, "P1 misses when one ours leg has 6")
    ok(refusal(R)["refuse"] is True, "no jump inside a basket anywhere -> refuse")
    R["cells"][("GBPCAD", "mid")]["n10_in"] = 1
    ok(refusal(R)["refuse"] is False and refusal(R)["cells_with_10_in"] == 1, "one cell with a jump inside -> the clause does not refuse")
    print("self-test: %d failed" % len(fails))
    return 1 if fails else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--jobs", default=os.path.join(ROOT, "logs", "t630", "jobs.json"))
    ap.add_argument("--scan-jobs")
    ap.add_argument("--scan-one")
    ap.add_argument("--windows", help="name=a:b,... or a:b for --scan-one")
    ap.add_argument("--pip", type=float, default=0.0001)
    ap.add_argument("--out")
    ap.add_argument("--out-dir")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--res", default=os.path.join(ROOT, "logs", "t630", "res"))
    ap.add_argument("--write")
    ap.add_argument("--stamp", default="")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.plan:
        os.makedirs(os.path.dirname(a.jobs), exist_ok=True)
        doc = plan(a.jobs)
        for j in doc["jobs"]:
            print("%-12s %s %s" % (j["name"], j["path"], j["windows"]))
        print("[t630] %d jobs -> %s" % (len(doc["jobs"]), a.jobs))
        return 0
    if a.scan_jobs:
        scan_jobs(a.scan_jobs, a.out_dir, a.workers)
        return 0
    if a.scan_one:
        W = {}
        for i, part in enumerate((a.windows or "").split(",")):
            if "=" in part:
                k, v = part.split("=", 1)
            else:
                k, v = "w%d" % i, part
            x, y = v.split(":")
            W[k] = (x, y)
        res = scan_tape(a.scan_one, W, a.pip, batch_log=lambda s: print(s, flush=True))
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(res, f)
        for k in W:
            js = jumps_of(res, k, a.pip)
            js.sort(key=lambda j: -j["exec"])
            print("[t630] %s: ticks %d, jumps >= 10: %d; largest %s" % (k, res["windows"][k]["n"], len(js),
                                                                     ["%s %s %.1f mid %.1f %s" % (stamp(j["t"]), j["side"], j["exec"], j["mid"], j["cls"]) for j in js[:5]]))
        return 0
    if a.report:
        R = build(a.res)
        txt = render(R, a.stamp)
        if a.write:
            with io.open(os.path.join(ROOT, a.write) if not os.path.isabs(a.write) else a.write, "w", encoding="utf-8", newline="\n") as f:
                f.write(txt)
            print("[t630] written %s" % a.write)
        else:
            print(txt)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
