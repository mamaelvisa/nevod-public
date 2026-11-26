# -*- coding: utf-8 -*-
"""T-380 AUDIT: hostile re-derivation of the "calendar of birth" branch.

This is NOT a second opinion written on top of the first: it re-reads the same
cards with its own reader, builds its own pairs, and counts with its own
arithmetic. It exists to answer three questions the shipped branch cannot
answer about itself:

1. ARE THE COUNTS REAL? cards read, cycles seen, censored, fatal, paired.
2. IS THE PAIR-BUILDING UNBIASED? In a cell (card, symbol, side, depth) with
   more fatal baskets than controls, the shipped instrument keeps the EARLIEST
   k fatals (sorted(fat)[:k]) while drawing the controls at random - an
   undisclosed selection on TIME. Variant RAND draws the fatals at random too,
   variant EARLY_BOTH truncates both arms alike. MEASURED 21.09: the
   truncation is NOT what drives the december head (0.727 vs 0.713 under
   RAND), so this suspicion is refuted by its own test and stays here as the
   record of a checked hypothesis.
3. ARE THE TWO ARMS AT THE SAME PLACE INSIDE THE RUN WINDOW? They are not:
   the fatal basket is born on average 155 days LATER than its control
   (69% of pairs), because a basket that is still open at the end of the
   window is fatal by definition and sits at the end. Window position and
   calendar month are entangled (windows start on the 1st of a month), so
   variant NEAR matches each fatal to the control NEAREST IN TIME and judges
   the same features with that confound closed.
4. HOW MUCH OF A FEATURE SURVIVES when the cards whose window STARTS in the
   feature's own month are removed (the december case).

All numbers come from reading *.json.gz cards and doing arithmetic. No engine
run, no farm job.

Run:
    python -X utf8 scripts/t380_audit_calendar.py --self-test
    python -X utf8 scripts/t380_audit_calendar.py --per-dir 20 --out <json>
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import math
import os
import random
import sys
import time
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

CAT = os.path.join(ROOT, "run_catalog")
FATAL_HOURS = 720.0
CENSOR_HOURS = 720.0
SEED = 777013          # deliberately NOT the seed of the audited instrument
#: early      - the rule the audited instrument uses: sorted(fat)[:k] against
#:              a randomly drawn control;
#: rand       - the fatals drawn at random too (unbiased in window position);
#: early_both - both arms truncated to their earliest k (a deliberate bias,
#:              kept as the opposite corner);
#: near       - THE CONTROL: each fatal is matched to the control NEAREST IN
#:              TIME inside the same cell, so the two arms sit at the same
#:              position inside the run window. Measured 21.09: without this
#:              key the fatal arm is born 155 days LATER in the window than
#:              its control, and any calendar feature that sits late in a
#:              typical window is then counted as "fatal".
VARIANTS = ("early", "rand", "early_both", "near")


def shash(s):
    return zlib.crc32(str(s).encode("utf-8")) & 0x7FFFFFFF


def parse_ts(s):
    if not s:
        return None
    s = str(s).strip().replace(" ", "T")
    if "." in s:
        head, frac = s.split(".", 1)
        frac = "".join(ch for ch in frac if ch.isdigit())[:6]
        s = head + ("." + frac if frac else "")
    for fmt in ("%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S",
                "%Y-%m-%dT%H:%M", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def card_run(card):
    if not isinstance(card, dict):
        return None, None
    pay = card.get("payload")
    if isinstance(pay, dict) and isinstance(pay.get("cycles"), list) and pay["cycles"]:
        return pay, pay["cycles"]
    tr = card.get("test_runs")
    if (isinstance(tr, list) and tr and isinstance(tr[0], dict)
            and isinstance(tr[0].get("cycles"), list) and tr[0]["cycles"]):
        return tr[0], tr[0]["cycles"]
    return None, None


def card_window(run, card):
    if not isinstance(run, dict):
        return None
    p = run.get("period")
    if isinstance(p, (list, tuple)) and len(p) == 2 and p[0] and p[1]:
        return (str(p[0]), str(p[1]))
    a, b = run.get("date_from"), run.get("date_to")
    if a and b:
        return (str(a), str(b))
    w = card.get("window") if isinstance(card, dict) else None
    if isinstance(w, (list, tuple)) and len(w) == 2 and w[0] and w[1]:
        return (str(w[0]), str(w[1]))
    return None


# ---------------------------------------------------------------------------
# features (same seven singles + hour + weekday, re-implemented)
# ---------------------------------------------------------------------------

def dim(y, m):
    return (dt.date(y + (m == 12), (m % 12) + 1, 1) - dt.date(y, m, 1)).days


SINGLES = ["rollover_pm1h", "wednesday", "eom_last3d", "eoq_last3d",
           "dec_last_week", "jan_first_week", "august"]


def feats(t):
    tail = dim(t.year, t.month) - t.day
    return {
        "rollover_pm1h": t.hour in (23, 0),
        "wednesday": t.weekday() == 2,
        "eom_last3d": tail <= 2,
        "eoq_last3d": tail <= 2 and t.month in (3, 6, 9, 12),
        "dec_last_week": t.month == 12 and t.day >= 24,
        "jan_first_week": t.month == 1 and t.day <= 7,
        "august": t.month == 8,
    }


# ---------------------------------------------------------------------------
# pairs
# ---------------------------------------------------------------------------

def pairs_of_card(cycles, win_beg, win_end, rng, key, sym, use_depth=True,
                  censor=True):
    """Pairs under the three variants at once, plus the card's accounting."""
    cut = win_end - dt.timedelta(hours=CENSOR_HOURS) if censor else win_end
    elig = []
    n_cyc = n_late = n_elig = n_fatal = n_open = 0
    for c in cycles:
        if not isinstance(c, dict):
            continue
        n_cyc += 1
        t = parse_ts(c.get("open_time"))
        if t is None:
            continue
        if t > cut:
            n_late += 1
            continue
        n_elig += 1
        lt = c.get("lifetime_hours")
        if c.get("closed") is False or c.get("close_time") in (None, ""):
            fatal = True
            n_open += 1          # still open at the end of the run window
        else:
            fatal = lt is not None and float(lt) > FATAL_HOURS
        if fatal:
            n_fatal += 1
        elig.append((int(c.get("direction") or 0),
                     int(c.get("levels") or 0) if use_depth else 0, t, fatal))
    cells = {}
    for side, lev, t, fatal in elig:
        cells.setdefault((side, lev), ([], []))[0 if fatal else 1].append(t)
    out = {v: [] for v in VARIANTS}
    unpaired = 0
    by_depth = {}
    trunc_pairs = 0
    for k in sorted(cells):
        fat, ctl = cells[k]
        if not fat:
            continue
        side, lev = k
        d = by_depth.setdefault(lev, [0, 0])
        d[0] += len(fat)
        if not ctl:
            unpaired += len(fat)
            continue
        n = min(len(fat), len(ctl))
        unpaired += len(fat) - n
        d[1] += n
        if len(fat) > len(ctl):
            trunc_pairs += n
        fs = sorted(fat)
        cs = sorted(ctl)
        fr = list(fat)
        cr = list(ctl)
        rng.shuffle(fr)
        rng.shuffle(cr)
        # position-matched: greedy nearest control for each fatal, fatals
        # taken in random order so the greed is not itself a time selection
        import bisect
        pool = list(cs)
        nf, nc = [], []
        for t in fr:
            if not pool:
                break
            i = bisect.bisect_left(pool, t)
            best, bd = None, None
            for j in (i - 1, i):
                if 0 <= j < len(pool):
                    d = abs((pool[j] - t).total_seconds())
                    if bd is None or d < bd:
                        bd, best = d, j
            nf.append(t)
            nc.append(pool.pop(best))
        sel = {"early": (fs[:n], cr[:n]),          # the audited rule
               "rand": (fr[:n], cr[:n]),           # fatals drawn at random
               "early_both": (fs[:n], cs[:n]),     # both arms truncated alike
               "near": (nf[:n], nc[:n])}           # same position in the window
        for v, (ff, cc) in sel.items():
            for i in range(n):
                out[v].append((key, sym, side, lev, ff[i], cc[i],
                               win_beg, win_end))
    return out, {"cycles": n_cyc, "late": n_late, "eligible": n_elig,
                 "fatal": n_fatal, "fatal_open": n_open, "unpaired": unpaired,
                 "pairs": len(out["early"]), "trunc_pairs": trunc_pairs,
                 "by_depth": by_depth}


def collect(per_dir=20, limit_cards=0, quiet=False):
    from python_bridge.catalog import cardfile
    t0 = time.time()
    by_dir = {}
    for dp, _dn, fns in os.walk(CAT):
        got = [f for f in fns if f.endswith(".json") or f.endswith(".json.gz")]
        if got:
            by_dir[dp] = sorted(got)
    chosen = []
    for dp in sorted(by_dir):
        fns = by_dir[dp]
        rng = random.Random(SEED ^ shash(os.path.basename(dp)))
        idx = list(range(len(fns)))
        rng.shuffle(idx)
        for i in (idx[:per_dir] if per_dir else idx):
            chosen.append(os.path.join(dp, fns[i]))
    chosen.sort()
    st = {"dirs": len(by_dir), "files_total": sum(len(v) for v in by_dir.values()),
          "selected": len(chosen), "read": 0, "broken": 0, "no_cycles": 0,
          "no_window": 0, "with_pairs": 0, "cycles": 0, "late": 0,
          "eligible": 0, "fatal": 0, "fatal_open": 0, "unpaired": 0,
          "trunc_pairs": 0}
    prs = {v: [] for v in VARIANTS}
    depth = {}
    for path in chosen:
        if limit_cards and st["read"] >= limit_cards:
            break
        try:
            card = cardfile.read_json(path)
        except Exception:
            st["broken"] += 1
            continue
        st["read"] += 1
        run, cyc = card_run(card)
        if not cyc:
            st["no_cycles"] += 1
            continue
        win = card_window(run, card)
        wb = parse_ts(win[0]) if win else None
        we = parse_ts(win[1]) if win else None
        if we is None:
            st["no_window"] += 1
            continue
        sym = (card.get("symbol")
               or (run.get("symbol") if isinstance(run, dict) else None) or "?")
        key = os.path.relpath(path, CAT).replace("\\", "/")
        rng = random.Random(SEED ^ shash(key))
        ps, acc = pairs_of_card(cyc, wb or we, we, rng, key, sym)
        for k in ("cycles", "late", "eligible", "fatal", "fatal_open",
                  "unpaired", "trunc_pairs"):
            st[k] += acc[k]
        for lev, (nf, np_) in acc["by_depth"].items():
            d = depth.setdefault(lev, [0, 0])
            d[0] += nf
            d[1] += np_
        if ps["early"]:
            st["with_pairs"] += 1
            for v in VARIANTS:
                prs[v].extend(ps[v])
        if not quiet and st["read"] % 2000 == 0:
            print("[audit] %d/%d cards, %d pairs, %.0f s"
                  % (st["read"], len(chosen), len(prs["early"]),
                     time.time() - t0), flush=True)
    st["seconds"] = round(time.time() - t0, 1)
    st["by_depth"] = {int(k): v for k, v in sorted(depth.items())}
    return prs, st


# ---------------------------------------------------------------------------
# counting
# ---------------------------------------------------------------------------

def mcnemar(prs, f, keep=None):
    """b, c and the per-symbol split for a binary feature. keep(pair) filters."""
    b = c = 0
    per = {}
    for p in prs:
        if keep is not None and not keep(p):
            continue
        a1 = feats(p[4])[f]
        a2 = feats(p[5])[f]
        if a1 == a2:
            continue
        d = per.setdefault(p[1], [0, 0])
        if a1:
            b += 1
            d[0] += 1
        else:
            c += 1
            d[1] += 1
    up = sum(1 for v in per.values() if v[0] > v[1])
    dn = sum(1 for v in per.values() if v[0] < v[1])
    return {"b": b, "c": c, "share": round(b / (b + c), 3) if b + c else None,
            "symbols": len(per), "up": up, "down": dn,
            "per_symbol": {k: v for k, v in sorted(per.items())}}


def hour_counts(prs, keep=None):
    b = [0] * 24
    c = [0] * 24
    per = {}
    for p in prs:
        if keep is not None and not keep(p):
            continue
        hf, hc = p[4].hour, p[5].hour
        if hf == hc:
            continue
        b[hf] += 1
        c[hc] += 1
        d = per.setdefault(p[1], [[0] * 24, [0] * 24])
        d[0][hf] += 1
        d[1][hc] += 1
    return b, c, per


def signflip_p(per_cluster_d, B, seed):
    """Two-sided p for sum(d) with the sign flipped by CLUSTER."""
    ds = [v for v in per_cluster_d if v]
    S = sum(ds)
    if not ds:
        return S, 1.0
    rng = random.Random(seed)
    hit = 0
    for _ in range(B):
        s = 0
        for d in ds:
            s += d if rng.getrandbits(1) else -d
        if abs(s) >= abs(S):
            hit += 1
    return S, (1 + hit) / (1.0 + B)


def spearman(xa, xb):
    n = len(xa)

    def rank(v):
        o = sorted(range(n), key=lambda i: v[i])
        r = [0.0] * n
        for pos, i in enumerate(o):
            r[i] = pos + 1.0
        return r
    ra, rb = rank(xa), rank(xb)
    ma = sum(ra) / n
    mb = sum(rb) / n
    num = sum((ra[i] - ma) * (rb[i] - mb) for i in range(n))
    den = math.sqrt(sum((ra[i] - ma) ** 2 for i in range(n))
                    * sum((rb[i] - mb) ** 2 for i in range(n)))
    return round(num / den, 3) if den else 0.0


def window_position(prs):
    """Mean days from window start for the fatal arm and for the control arm."""
    sf = sc = 0.0
    n = 0
    for p in prs:
        wb = p[6]
        if wb is None:
            continue
        sf += (p[4] - wb).total_seconds() / 86400.0
        sc += (p[5] - wb).total_seconds() / 86400.0
        n += 1
    if not n:
        return None
    return {"n": n, "fatal_days": round(sf / n, 1), "ctrl_days": round(sc / n, 1),
            "gap_days": round((sf - sc) / n, 1)}


# ---------------------------------------------------------------------------
# self-test: it must go RED on a planted break
# ---------------------------------------------------------------------------

def _synth(n_cards=30, n_per=140, seed=5, dec_from_window_start=False,
           hour_effect=0.0):
    """Synthetic cards.

    dec_from_window_start plants the ARTEFACT this audit hunts: no calendar
    effect at all, but in deep cells the fatals outnumber the controls, and
    the window starts on 1 december - so keeping the EARLIEST fatals alone
    makes "last week of december" look fatal.
    """
    rng = random.Random(seed)
    beg = dt.datetime(2022, 12, 1) if dec_from_window_start else dt.datetime(2023, 4, 1)
    end = beg + dt.timedelta(days=540)
    span = int((end - beg).total_seconds() // 60) - int(CENSOR_HOURS * 60)
    cards = []
    for ci in range(n_cards):
        cyc = []
        for _ in range(n_per):
            t = beg + dt.timedelta(minutes=rng.randrange(0, span))
            if dec_from_window_start:
                lev = 9
                fatal = rng.random() < 0.80           # fatals outnumber controls
            else:
                lev = rng.randrange(1, 6)
                fatal = rng.random() < 0.10
            if fatal and rng.random() < hour_effect:
                t = t.replace(hour=3)
            lt = 800.0 + rng.random() * 300 if fatal else rng.random() * 200
            cyc.append({"direction": 1, "levels": lev,
                        "open_time": t.strftime("%Y-%m-%dT%H:%M:%S.000000000"),
                        "close_time": (t + dt.timedelta(hours=lt)).isoformat(),
                        "closed": True, "lifetime_hours": lt})
        for _ in range(n_per // 3):                   # late, must be censored
            t = end - dt.timedelta(hours=rng.random() * CENSOR_HOURS)
            cyc.append({"direction": 1, "levels": 3,
                        "open_time": t.strftime("%Y-%m-%dT%H:%M:%S.000000000"),
                        "close_time": end.isoformat(), "closed": True,
                        "lifetime_hours": 4.0})
        cards.append({"symbol": "S%d" % (ci % 4), "key": "c%03d" % ci,
                      "cycles": cyc, "beg": beg, "end": end})
    return cards


def _pairs(cards, variant="early", use_depth=True, censor=True):
    out = []
    for c in cards:
        rng = random.Random(shash(c["key"]))
        ps, _ = pairs_of_card(c["cycles"], c["beg"], c["end"], rng, c["key"],
                              c["symbol"], use_depth=use_depth, censor=censor)
        out.extend(ps[variant])
    return out


def M_gap(prs):
    """Median |birth_fatal - birth_control| in days."""
    g = sorted(abs((p[4] - p[5]).total_seconds()) / 86400.0 for p in prs)
    return g[len(g) // 2] if g else 0.0


def self_test() -> int:
    ok = True

    def say(name, good, extra=""):
        nonlocal ok
        print("  [%s] %s %s" % ("ok" if good else "FAIL", name, extra))
        if not good:
            ok = False

    print("[t380-audit] self-test")

    say("parse_ts keeps microseconds",
        parse_ts("2025-01-01T23:30:00.123456789") == dt.datetime(2025, 1, 1, 23, 30, 0, 123456))
    f = feats(dt.datetime(2024, 12, 31, 0, 5))
    say("31 dec 00:05 is rollover + eom + eoq + dec_last_week",
        all(f[k] for k in ("rollover_pm1h", "eom_last3d", "eoq_last3d", "dec_last_week")))
    say("29 feb is last3d of month", feats(dt.datetime(2024, 2, 29, 9, 0))["eom_last3d"])

    # 1. the pairing key must bind DEPTH. Planted break: use_depth=False.
    #    (the audited instrument's own self-test stays green under exactly
    #    this break, which is why the check lives here.)
    cyc = [{"direction": 1, "levels": 9, "open_time": "2023-02-01T00:00:00",
            "close_time": "2023-04-01T00:00:00", "closed": True, "lifetime_hours": 1400.0},
           {"direction": 1, "levels": 2, "open_time": "2023-02-05T00:00:00",
            "close_time": "2023-02-06T00:00:00", "closed": True, "lifetime_hours": 24.0}]
    ok_ps, acc_ok = pairs_of_card(cyc, dt.datetime(2023, 1, 1), dt.datetime(2024, 6, 1),
                                  random.Random(1), "k", "S", use_depth=True)
    br_ps, _ = pairs_of_card(cyc, dt.datetime(2023, 1, 1), dt.datetime(2024, 6, 1),
                             random.Random(1), "k", "S", use_depth=False)
    say("control of another DEPTH is not paired", ok_ps["early"] == []
        and acc_ok["unpaired"] == 1)
    say("planted break (depth dropped from the key) IS caught",
        len(br_ps["early"]) == 1)

    # 2. side is bound too
    cyc2 = [dict(cyc[0]), dict(cyc[1])]
    cyc2[1]["levels"] = 9
    cyc2[1]["direction"] = -1
    ps2, acc2 = pairs_of_card(cyc2, dt.datetime(2023, 1, 1), dt.datetime(2024, 6, 1),
                              random.Random(1), "k", "S")
    say("control of another SIDE is not paired", ps2["early"] == [] and acc2["unpaired"] == 1)

    # 3. censoring: with it, no pair member is born inside the last 720 h
    cards = _synth(seed=11)
    good = _pairs(cards, censor=True)
    bad = _pairs(cards, censor=False)
    cut = cards[0]["end"] - dt.timedelta(hours=CENSOR_HOURS)
    late_g = sum(1 for p in good if p[4] > cut or p[5] > cut)
    late_b = sum(1 for p in bad if p[4] > cut or p[5] > cut)
    say("censoring: zero late baskets in pairs", late_g == 0, "(without it %d)" % late_b)
    say("planted break (censoring removed) IS caught", late_b > 0)

    # 4. THE ARTEFACT ITSELF. No calendar mechanism is planted; only "fatals
    #    outnumber controls" plus a window that starts on 1 december. The
    #    earliest-k rule must invent a december effect, and the random-k rule
    #    must not.
    art = _synth(seed=23, dec_from_window_start=True)
    e = mcnemar(_pairs(art, "early"), "dec_last_week")
    r = mcnemar(_pairs(art, "rand"), "dec_last_week")
    say("earliest-k invents a december effect out of nothing",
        e["share"] is not None and e["share"] >= 0.60,
        "early share %s (b/c %d/%d)" % (e["share"], e["b"], e["c"]))
    say("random-k does not", r["share"] is not None and 0.40 <= r["share"] <= 0.60,
        "rand share %s (b/c %d/%d)" % (r["share"], r["b"], r["c"]))
    wp = window_position(_pairs(art, "early"))
    say("earliest-k puts the fatal arm earlier in the window", wp["gap_days"] < -20.0,
        "gap %.1f days" % wp["gap_days"])

    # 4b. the position-matched key must actually bind: its median gap has to
    #     be far smaller than the audited rule's, and the fatal arm must stop
    #     sitting later in the window. Planted break: use the "early" set in
    #     its place and this check goes red.
    ge = M_gap(_pairs(art, "early"))
    gn = M_gap(_pairs(art, "near"))
    say("position-matched pairs really are position-matched", gn < ge / 5.0,
        "median gap: audited rule %.0f d, matched %.1f d" % (ge, gn))

    # 5. the cluster null must be weaker than a per-pair coin on a clumped
    #    effect: one cluster carrying everything cannot be significant.
    S, p1 = signflip_p([300], 2000, 4)          # a single cluster
    say("one cluster alone can never be significant", p1 > 0.9, "p=%.3f" % p1)
    S, p2 = signflip_p([10] * 20, 2000, 4)      # twenty clusters, same sign
    say("twenty clusters of the same sign are", p2 < 0.01, "p=%.4f" % p2)

    say("spearman on a known pair", spearman([1, 2, 3, 4], [1, 2, 3, 4]) == 1.0
        and spearman([1, 2, 3, 4], [4, 3, 2, 1]) == -1.0)
    say("stable hash is process-independent", shash("V6_EURCAD_V2") == 639967971)

    print("[t380-audit] self-test: %s" % ("ALL GREEN" if ok else "FAILURES"))
    return 0 if ok else 1


# ---------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--per-dir", type=int, default=20)
    ap.add_argument("--limit-cards", type=int, default=0)
    ap.add_argument("--perm", type=int, default=4000)
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports",
                                                  "T380_audit_calendar.json"))
    ap.add_argument("--dump-pairs", default="")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    if getattr(a, "self_test"):
        return self_test()

    prs, st = collect(per_dir=a.per_dir, limit_cards=a.limit_cards, quiet=a.quiet)
    res = {"stat": st, "variants": {}}
    for v in VARIANTS:
        P = prs[v]
        blk = {"pairs": len(P), "symbols": len({p[1] for p in P}),
               "cards": len({p[0] for p in P}),
               "campaigns": len({p[0].split("/")[0] for p in P}),
               "window_position": window_position(P), "singles": {}}
        for f in SINGLES:
            m = mcnemar(P, f)
            d = [vv[0] - vv[1] for vv in m["per_symbol"].values()]
            S, p = signflip_p(d, a.perm, SEED + 1)
            m["S"] = S
            m["p_symbol"] = round(p, 4)
            m.pop("per_symbol")
            blk["singles"][f] = m
        b, c, per = hour_counts(P)
        blk["hours"] = {"b": b, "c": c}
        # symbol-level sign-flip for each hour, and the max|z| of the family
        zz = []
        for h in range(24):
            d = [per[s][0][h] - per[s][1][h] for s in per]
            S = sum(d)
            V = sum(x * x for x in d)
            zz.append(round(S / math.sqrt(V), 3) if V > 0 else 0.0)
        blk["hours"]["z_symbol"] = zz
        # same at the CARD level, to compare with the audited max|z| = 13.489
        percard = {}
        for p in P:
            hf, hc = p[4].hour, p[5].hour
            if hf == hc:
                continue
            d = percard.setdefault(p[0], [[0] * 24, [0] * 24])
            d[0][hf] += 1
            d[1][hc] += 1
        zc = []
        for h in range(24):
            d = [percard[k][0][h] - percard[k][1][h] for k in percard]
            S = sum(d)
            V = sum(x * x for x in d)
            zc.append(round(S / math.sqrt(V), 3) if V > 0 else 0.0)
        blk["hours"]["z_card"] = zc
        res["variants"][v] = blk

    # december: with and without the cards whose WINDOW STARTS in december
    P = prs["early"]
    res["december"] = {}
    for tag, keep in (("all", None),
                      ("window_not_dec", lambda p: not (p[6] and p[6].month == 12)),
                      ("window_is_dec", lambda p: bool(p[6]) and p[6].month == 12)):
        m = mcnemar(P, "dec_last_week", keep=keep)
        m.pop("per_symbol")
        res["december"][tag] = m
    for v in ("rand", "near"):
        for tag, keep in (("all", None),
                          ("window_not_dec",
                           lambda p: not (p[6] and p[6].month == 12))):
            m = mcnemar(prs[v], "dec_last_week", keep=keep)
            m.pop("per_symbol")
            res["december"][v + "_" + tag] = m
    # the same split that exposed the artefact: which arm is the later one
    res["by_position"] = {}
    for v in VARIANTS:
        blk = {}
        for f in ("dec_last_week", "jan_first_week", "wednesday",
                  "rollover_pm1h"):
            row = {}
            for tag, keep in (("fatal_later", lambda p: p[4] > p[5]),
                              ("fatal_earlier", lambda p: p[4] < p[5])):
                m = mcnemar(prs[v], f, keep=keep)
                m.pop("per_symbol")
                row[tag] = {"b": m["b"], "c": m["c"], "share": m["share"]}
            blk[f] = row
        gaps = sorted(abs((p[4] - p[5]).total_seconds()) / 86400.0 for p in prs[v])
        blk["median_gap_days"] = round(gaps[len(gaps) // 2], 2) if gaps else None
        blk["share_fatal_later"] = round(
            sum(1 for p in prs[v] if p[4] > p[5]) / float(len(prs[v])), 3) if prs[v] else None
        res["by_position"][v] = blk

    # hour profile carried between halves of the symbols, my own split
    syms = sorted({p[1] for p in prs["early"]})
    A = set(syms[0::2])
    for v in ("early", "rand"):
        ha = [p for p in prs[v] if p[1] in A]
        hb = [p for p in prs[v] if p[1] not in A]

        def zprof(PP):
            _b, _c, per = hour_counts(PP)
            out = []
            for h in range(24):
                d = [per[s][0][h] - per[s][1][h] for s in per]
                S = sum(d)
                V = sum(x * x for x in d)
                out.append(S / math.sqrt(V) if V > 0 else 0.0)
            return out
        res.setdefault("hour_transfer", {})[v] = {
            "rho_symbol_halves": spearman(zprof(ha), zprof(hb)),
            "n_a": len(ha), "n_b": len(hb)}

    io.open(a.out, "w", encoding="utf-8").write(
        json.dumps(res, ensure_ascii=False, default=str, indent=1))
    if a.dump_pairs:
        io.open(a.dump_pairs, "w", encoding="utf-8").write(json.dumps(
            {v: [[p[0], p[1], p[2], p[3], p[4].isoformat(), p[5].isoformat(),
                  p[6].isoformat() if p[6] else None, p[7].isoformat()]
                 for p in prs[v]] for v in VARIANTS}, ensure_ascii=False))
    print("[t380-audit] written %s" % a.out)
    print(json.dumps(res["stat"], ensure_ascii=False, default=str)[:900])
    return 0


if __name__ == "__main__":
    sys.exit(main())
