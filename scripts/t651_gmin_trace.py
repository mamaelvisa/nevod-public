# -*- coding: utf-8 -*-
# table:ok - a count of trace lines, not a run-result table (no income, no floor)
# rank:ok - nothing is ranked or selected
"""T-651 (2): DID THE T-630 gmin ARM EVER FIRE ON EURCAD OURS - a traced local run of the base and the gmin2 card, the adds counted by band.

WHY (docs/tasks.yaml T-651 (2); docs/reports/T630_reader_recount.txt check 4). The T-630 gmin arm (gap_min_pips_base_buy/sell = 2 against the
champion's 10) can differ from the base only on an add that passes the gap pre-check (distance - step >= gap_min_pips) AND the second check of
_build_gap_ladder, which re-measures the distance after pulling the anchor back by mindist = max(2 x spread, max_spread x bit_mult) points +
gap_min_distance_from_market pips:  distance >= step + gap_min_pips + mindist  (core-digger 03.11.2026, tick_core.py:2250-2257, :3205-3211).
So base and gmin differ on an add iff  step + 2 + mindist <= distance < step + 10 + mindist. The T-630 reader took mindist ~ 9 pips (a band of
distance 15-23 for the buy step 4); the core-digger reads max_spread 50 x bit_mult 10 = 500 points = 50 pips, mindist ~ 54 (the same 54-pip anchor
the T-630 GBPCAD mechanism names), a band of 60-68 for buy step 4 and 86-94 for sell step 30. BOTH bands are counted here.

WHAT IS RUN. One process per arm, the T-630 ours path's config (scripts/t630_gap_farm.ours_jobs: the robo champion card config, pad 0.30) and the
robo realmoney flags (t215_realmoney.flags_for, deposit 90000), window 2022-06-01..2026-07-15, through python_bridge.remote.remote_worker (the
cache-only worker the local dispatch uses while live terminals run). Traces: NEVOD_LADDER_TRACE (a GAP line per ladder built, rung lines; a failed
second check is NOT logged) and NEVOD_ADDGATE_TRACE with a window over the whole run (an eval line per evaluated add tick with dist and step in
pips and the verdict). The run is judged against the farm card (trades, liquidation net, ticks) before its traces are counted.

    python -X utf8 scripts/t651_gmin_trace.py --run base|gmin [--from 2022-06-01 --to 2026-07-15] [--tag NAME]   # one traced local run
    python -X utf8 scripts/t651_gmin_trace.py --count [--tags base,gmin] [--append docs/reports/T651_t508_stamp.txt]
    python -X utf8 scripts/t651_gmin_trace.py --self-test
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

SYM = "EURCAD"
D0, D1 = "2022-06-01", "2026-07-15"
DEPOSIT = 90000.0
OUT = os.path.join(ROOT, "logs", "t651")
CARDS = {"base": os.path.join(ROOT, "run_catalog", "T629_SIDEOFF_EURCAD", "eurcad_control_pad0p30_p402c713f.json"),
         "gmin": os.path.join(ROOT, "run_catalog", "T630_GAP_EURCAD", "eurcad_gmin2_pad0p30_p402c713f.json")}
MINDIST = {"reader": 9.0, "core": 54.0}          # pips: the reader's ~5 + 4, the core-digger's 50 + 4

RE_GAP = re.compile(r"^(\S+) (BUY|SELL)\s*GAP from ([-\d.]+) to ([-\d.]+) step ([-\d.]+) mindist ([-\d.]+) adjusted ([-\d.]+)")
RE_RUNG = re.compile(r"^(\S+)\s+rung #(\d+) price ([-\d.]+) lot ([-\d.]+)")
RE_EVAL = re.compile(r"^(\S+) (BUY|SELL)\s*eval\b.*?\bdist=([-\d.]+)\s+step=([-\d.]+)\s+trig=(\d)\s+verdict=(\S+)")


def say(m):
    print(m, flush=True)


def configs() -> dict:
    import t630_gap_farm as G
    jobs, _pad, _champ, ctrl = G.ours_jobs(SYM)
    gmin = [v for k, v in jobs.items() if "_gmin" in k]
    if len(gmin) != 1:
        raise SystemExit("[t651] EURCAD ours must have exactly one gmin arm, found %d" % len(gmin))
    return {"base": dict(ctrl), "gmin": dict(gmin[0])}


def paths(tag: str) -> dict:
    return {k: os.path.join(OUT, "%s.%s" % (tag, k)) for k in ("cfg.json", "ladder.txt", "addgate.txt", "stdout.txt", "stderr.txt", "summary.json")}


def cmd_run(arm: str, d0: str, d1: str, tag: str, addgate: str = "run", out=say) -> int:
    """addgate: "run" = the ADDGATE trace over the whole run window, "" = off, "<from>,<to>" (YYYY-MM-DD) = that window only. Measured 03.11 on
    EURCAD June 2022: ~56 000 eval lines a month and 413 s of engine time a month with it on (one file open per line), so a 4-year window with
    the trace on is ~5-6 hours; the ladder trace alone costs nothing measurable."""
    import t215_realmoney as rm
    rm.set_profile("robo")
    cfg = configs()[arm]
    cfg.pop("symbol", None)
    os.makedirs(OUT, exist_ok=True)
    P = paths(tag)
    for k in ("ladder.txt", "addgate.txt", "stdout.txt", "stderr.txt", "summary.json"):     # the traces are APPENDED by the engine: start clean
        if os.path.exists(P[k]):
            os.remove(P[k])
    with io.open(P["cfg.json"], "w", encoding="utf-8") as f:
        json.dump(cfg, f)
    flags = rm.flags_for("realmoney", DEPOSIT)
    env = dict(os.environ, NEVOD_LADDER_TRACE=P["ladder.txt"])
    for k in ("NEVOD_ADDGATE_TRACE", "NEVOD_ADDGATE_WINDOW"):
        env.pop(k, None)
    aw = (d0, d1) if addgate == "run" else (tuple(addgate.split(",")) if addgate else None)
    if aw:
        env.update(NEVOD_ADDGATE_TRACE=P["addgate.txt"], NEVOD_ADDGATE_WINDOW="%sT00:00,%sT00:00" % aw)
    cmd = [sys.executable, "-X", "utf8", "-m", "python_bridge.remote.remote_worker", P["cfg.json"], SYM, d0, d1] + flags
    out("[t651] %s: %s gap fields %s; %s" % (tag, arm, {k: v for k, v in cfg.items() if k.startswith("gap_") or k.startswith("grid_step_base")}, " ".join(cmd[3:])))
    t = time.time()
    with io.open(P["stdout.txt"], "w", encoding="utf-8") as so, io.open(P["stderr.txt"], "w", encoding="utf-8") as se:
        rc = subprocess.call(cmd, cwd=ROOT, env=env, stdout=so, stderr=se)
    secs = time.time() - t
    summ = {"tag": tag, "arm": arm, "window": [d0, d1], "addgate_window": list(aw) if aw else None, "rc": rc, "seconds": secs, "flags": flags,
            "gap_fields": {k: v for k, v in cfg.items() if k.startswith("gap_") or k.startswith("grid_step_base") or k == "max_spread"}}
    try:
        last = [ln for ln in io.open(P["stdout.txt"], encoding="utf-8") if ln.strip()][-1]
        pl = json.loads(last)
        m = pl.get("metrics") or {}
        summ.update(trades=m.get("trades"), net_liq=m.get("net_profit_liquidation"), tick_count=pl.get("tick_count"),
                    cycles=len(pl.get("cycles") or []), tick_cache_sha256=pl.get("tick_cache_sha256"))
    except Exception as exc:                                   # noqa: BLE001
        summ["error"] = str(exc)[:300]
    with io.open(P["summary.json"], "w", encoding="utf-8") as f:
        json.dump(summ, f, indent=1)
    out("[t651] %s: rc %d, %.0f s, trades %s, net_liq %s, ticks %s" % (tag, rc, secs, summ.get("trades"), summ.get("net_liq"), summ.get("tick_count")))
    return rc


# ============================================================================== counting

def parse(ladder_lines, addgate_lines) -> dict:
    gaps = []
    rungs = 0
    for ln in ladder_lines:
        m = RE_GAP.match(ln)
        if m:
            gaps.append({"t": m.group(1), "side": m.group(2), "from": float(m.group(3)), "to": float(m.group(4)), "mindist": float(m.group(6))})
            continue
        if RE_RUNG.match(ln):
            rungs += 1
    evals = []
    for ln in addgate_lines:
        m = RE_EVAL.match(ln)
        if m:
            evals.append({"t": m.group(1), "side": m.group(2), "dist": float(m.group(3)), "step": float(m.group(4)), "trig": int(m.group(5)), "verdict": m.group(6)})
    return {"gaps": gaps, "rungs": rungs, "evals": evals}


def bands(P: dict, gmin_lo: float = 2.0, gmin_hi: float = 10.0) -> dict:
    """Counts of ADDED evaluations by side: all, pre-check passes at 10 and at 2 (dist - step >= gmin), and the band where the arms differ
    (step + gmin_lo + M <= dist < step + gmin_hi + M) for both readings of mindist M; ladders built (GAP lines) by side."""
    out = {}
    for side in ("BUY", "SELL"):
        added = [e for e in P["evals"] if e["side"] == side and e["verdict"] == "added"]
        r = {"evaluated": sum(1 for e in P["evals"] if e["side"] == side), "added": len(added),
             "pre10": sum(1 for e in added if e["dist"] - e["step"] >= gmin_hi), "pre2": sum(1 for e in added if e["dist"] - e["step"] >= gmin_lo),
             "gap_lines": sum(1 for g in P["gaps"] if g["side"] == side), "max_over": max((e["dist"] - e["step"] for e in added), default=None)}
        for name, M in MINDIST.items():
            lo, hi = gmin_lo + M, gmin_hi + M
            r["band_" + name] = sum(1 for e in added if lo <= e["dist"] - e["step"] < hi)
            r["ge_" + name] = sum(1 for e in added if e["dist"] - e["step"] >= hi)          # the base's own ladders (both arms build)
        out[side] = r
    return out


def _lines(path):
    if not os.path.exists(path):
        return []
    with io.open(path, encoding="utf-8", errors="replace") as f:
        return [ln.rstrip("\n") for ln in f]


def cmd_count(tags, append: str = "", out=say) -> int:
    o = io.StringIO()
    p = lambda *a: print(*a, file=o)                 # noqa: E731
    p("")
    p("== T-651 (2): THE gmin ARM ON EURCAD OURS - traced local runs (scripts/t651_gmin_trace.py)")
    p("ПРОИСХОЖДЕНИЕ: scripts/t651_gmin_trace.py --run base / --run gmin, then --count; traces logs/t651/<tag>.ladder.txt and <tag>.addgate.txt (gitignored);")
    p("  config = t630_gap_farm.ours_jobs('EURCAD') (control / gmin2), robo realmoney flags, deposit 90000, %s..%s, python_bridge.remote.remote_worker, one process each." % (D0, D1))
    p("  The arms can differ only where  step + 2 + mindist <= dist < step + 10 + mindist  (dist = distance past the deepest order in pips, ADDGATE eval line).")
    p("  mindist read two ways: 'reader' %.0f pips (T630_reader_recount check 4: ~5 + 4, band 15-23 for buy step 4), 'core' %.0f pips (core-digger 03.11:" % (MINDIST["reader"], MINDIST["core"]))
    p("  max_spread 50 x bit_mult 10 = 50 pips + 4, band 60-68 for buy step 4, 86-94 for sell step 30).")
    for tag in tags:
        P_ = paths(tag)
        s = json.load(io.open(P_["summary.json"], encoding="utf-8")) if os.path.exists(P_["summary.json"]) else {}
        card = None
        arm = s.get("arm")
        if arm in CARDS and os.path.exists(CARDS[arm]):
            from python_bridge.catalog import cardfile
            c = cardfile.read_json(CARDS[arm])
            pl = c.get("payload") or {}
            card = {"trades": (pl.get("metrics") or {}).get("trades"), "net_liq": (pl.get("metrics") or {}).get("net_profit_liquidation"), "tick_count": pl.get("tick_count")}
        P = parse(_lines(P_["ladder.txt"]), _lines(P_["addgate.txt"]))
        B = bands(P)
        same = card is not None and s.get("window") == [D0, D1] and all(s.get(k) == card[k] for k in ("trades", "tick_count")) and \
            s.get("net_liq") is not None and abs(float(s["net_liq"]) - float(card["net_liq"])) < 0.01
        p("  -- %s (arm %s, window %s, rc %s, %.0f s): trades %s, net_liq %s, ticks %s | farm card %s -> %s" % (
            tag, arm, s.get("window"), s.get("rc"), s.get("seconds") or 0.0, s.get("trades"), s.get("net_liq"), s.get("tick_count"), card,
            "REPRODUCED" if same else "NOT the card's run (a window slice or a different input)"))
        p("     ladder trace: %d GAP lines (ladders built), %d rung lines; addgate trace: %d eval lines over %s" % (len(P["gaps"]), P["rungs"], len(P["evals"]),
                                                                                                            s.get("addgate_window") or "NO window (trace off)"))
        for side, r in B.items():
            p("     %-4s evaluated %7d added %6d | pre-check passes (dist-step >= 10) %5d, (>= 2) %5d | band reader [11,19) %4d, band core [56,64) %4d | "
              ">= core hi (64) %4d | GAP lines %4d | max dist-step %s" % (side, r["evaluated"], r["added"], r["pre10"], r["pre2"], r["band_reader"], r["band_core"],
                                                                         r["ge_core"], r["gap_lines"], "-" if r["max_over"] is None else "%.1f" % r["max_over"]))
        for g in P["gaps"][:12]:
            p("       GAP %s %s from %.5f to %.5f mindist %.3f" % (g["t"], g["side"], g["from"], g["to"], g["mindist"]))
    text = o.getvalue()
    out(text)
    if append:
        with io.open(append, "a", encoding="utf-8", newline="\n") as f:
            f.write(text)
        out("[t651] appended to %s" % os.path.relpath(append, ROOT))
    return 0


# ============================================================================== self-test

def self_test() -> int:
    bad = []

    def ok(c, m):
        if not c:
            bad.append(m)
    lad = ["2022-07-04T00:00:01.123000000 BUY  GAP from 1.300 to 1.290 step 0.000 mindist 0.005 adjusted 1.296 | orders=3 pendings=0 next_lvl=4 ea_start_lvl=4",
           "2022-07-04T00:00:01.123000000   rung #4 price 1.29960 lot 0.04 step 0.0004",
           "2022-07-04T00:00:01.123000000   rung #5 price 1.29920 lot 0.05 step 0.0004",
           "2022-07-05T00:00:01.000000000 SELL GAP from 1.300 to 1.310 step 0.003 mindist 0.005 adjusted 1.304 | orders=2 pendings=0 next_lvl=3 ea_start_lvl=3",
           "garbage"]
    ag = ["2022-07-04T00:00:01.123000000 BUY  eval orders=3 anchor=1.30000 price=1.29000 dist=100.0 step=4.0 trig=1 verdict=added",
          "2022-07-04T01:00:00.000000000 BUY  eval orders=4 anchor=1.29000 price=1.28940 dist=6.0 step=4.0 trig=1 verdict=added",
          "2022-07-04T02:00:00.000000000 BUY  eval orders=4 anchor=1.29000 price=1.28390 dist=61.0 step=4.0 trig=1 verdict=added",
          "2022-07-04T03:00:00.000000000 BUY  eval orders=4 anchor=1.29000 price=1.28840 dist=16.0 step=4.0 trig=1 verdict=added",
          "2022-07-04T04:00:00.000000000 BUY  eval orders=4 anchor=1.29000 price=1.28840 dist=16.0 step=4.0 trig=1 verdict=spread",
          "2022-07-05T00:00:01.000000000 SELL eval orders=2 anchor=1.30000 price=1.30900 dist=90.0 step=30.0 trig=1 verdict=added"]
    P = parse(lad, ag)
    ok(len(P["gaps"]) == 2 and P["rungs"] == 2 and len(P["evals"]) == 6, "parse: 2 GAP, 2 rungs, 6 evals (%d %d %d)" % (len(P["gaps"]), P["rungs"], len(P["evals"])))
    B = bands(P)
    b = B["BUY"]
    ok(b["evaluated"] == 5 and b["added"] == 4, "BUY evaluated 5, added 4: %s" % b)
    ok(b["pre10"] == 3 and b["pre2"] == 4, "pre-checks: dist-step 96, 2, 57, 12 -> >=10: 3, >=2: 4: %s" % b)
    ok(b["band_reader"] == 1 and b["band_core"] == 1 and b["ge_core"] == 1, "bands: 12 in [11,19), 57 in [56,64), 96 >= 64: %s" % b)
    ok(b["gap_lines"] == 1 and B["SELL"]["gap_lines"] == 1 and B["SELL"]["band_core"] == 1, "GAP lines by side, SELL 60 in [56,64): %s" % B["SELL"])
    ok(abs(b["max_over"] - 96.0) < 1e-9, "max dist - step")
    ok(bands(parse([], []))["BUY"]["max_over"] is None, "an empty trace has no maximum")
    ok(paths("x")["ladder.txt"].endswith(os.path.join("logs", "t651", "x.ladder.txt")), "trace paths under logs/t651")
    if bad:
        print("[t651 gmin] self-test FAILED:")
        for x in bad:
            print("  - " + x)
        return 1
    print("[t651 gmin] self-test: OK (trace parsing, the two bands, pre-checks, GAP lines by side)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", choices=("base", "gmin"))
    ap.add_argument("--from", dest="d0", default=D0)
    ap.add_argument("--to", dest="d1", default=D1)
    ap.add_argument("--tag", default="")
    ap.add_argument("--addgate", default="run", help='"run" (whole window), "" (off) or "YYYY-MM-DD,YYYY-MM-DD"')
    ap.add_argument("--count", action="store_true")
    ap.add_argument("--tags", default="base,gmin")
    ap.add_argument("--append", default="")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.run:
        return cmd_run(a.run, a.d0, a.d1, a.tag or a.run, a.addgate)
    if a.count:
        return cmd_count([t for t in a.tags.split(",") if t], a.append)
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
