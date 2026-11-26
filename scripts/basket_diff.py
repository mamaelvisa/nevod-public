# -*- coding: utf-8 -*-
"""Basket-level (cycle-level) py-vs-MT5 diff, driven by the stored agent log.

The sweep's remaining divergence lives in runs where NEITHER side liquidated
(core #108 UPDATE 7/8) and the worst of them are LOW-CYCLE-COUNT configs - a
handful of baskets decide the whole year, so a percentage gap says nothing
about which basket went wrong. This tool aligns the two runs basket by basket
instead.

MT5 ground truth is reconstructed from the agent log's own deal stream, since
the stored result payload carries summary metrics only (profit/trades/
drawdown, nothing per-basket):

  deal #N buy 0.05 SYM at 1.2345 done (based on order #M)   <- a fill
  take profit triggered #P sell 0.05 SYM 1.23 tp: 1.20 [...] <- position P closed
  position stop out triggered at NN% [#P sell ...]           <- liquidation
  position closed due end of test at PRICE [#P ...]          <- end of pass

A basket = the run of same-side opens between two moments where that side's
open position count returns to zero. That is exactly the EA's cycle: the grid
opens knees until TP closes the whole basket at once.

Usage:
    python scripts/basket_diff.py AUDNZD_s4
    python scripts/basket_diff.py AUDNZD_s4 --side BUY --max-rows 40
    python scripts/basket_diff.py AUDNZD_s4 --reuse    # reuse saved py payload
"""
import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from ladder_trace_diff import select_pass  # noqa: E402
from year_verify_campaign import WORKER_FLAGS  # noqa: E402

OUT = os.path.join(ROOT, "run_catalog", "YEAR_VERIFY")
MANIFEST = os.path.join(OUT, "manifest.json")
STATE = os.path.join(OUT, "state.json")
AGENTLOGS = os.path.join(OUT, "agentlogs")
SCRATCH = os.path.join(ROOT, "scratch", "basket_diff")

RE_TIME = re.compile(r"(\d{4}\.\d{2}\.\d{2} \d{2}:\d{2}:\d{2})")
RE_DEAL = re.compile(r"deal #(\d+) (buy|sell) ([\d.]+) [A-Z]{6} at ([\d.]+) done")
RE_TP = re.compile(r"take profit triggered #(\d+) (buy|sell) ([\d.]+) [A-Z]{6} ([\d.]+)")
RE_SO = re.compile(r"position stop out triggered at [\d.]+% \[#(\d+) (buy|sell) ([\d.]+)")
RE_END = re.compile(r"position closed due end of test at [\d.]+ \[#(\d+) (buy|sell) ([\d.]+)")
RE_CLOSE_ORDER = re.compile(r"\[#(\d+) (buy|sell) ([\d.]+) [A-Z]{6} at ([\d.]+)\]")
# An EXPLICIT close: the EA closes a position with a market order rather than
# letting its TP fire ("market sell 0.26 CHFJPY, close #876"), and the deal
# that follows carries a fresh order ticket no trigger line ever names.
# Missing this form was NOT cosmetic: those deals were counted as OPENS, the
# side's live set never emptied again, and every later basket merged into one
# monster (CHFJPY_s1: 2,526 such closes, 210 reconstructed baskets against a
# true ~2,680, with a single 2,698-level "basket" swallowing 11 months).
RE_MARKET_CLOSE = re.compile(r"market (buy|sell) [\d.]+ [A-Z]{6}, close #(\d+)")


def _t(s):
    return datetime.strptime(s, "%Y.%m.%d %H:%M:%S")


def mt5_baskets(path, symbol, mt5_profit, deposit=10000.0):
    """-> {'BUY': [basket, ...], 'SELL': [...]}, basket = dict(open_time,
    close_time, levels, lots, first_price, last_price, close_reason).

    Reconstructed from position lifecycle: a deal that is not closing an
    existing position OPENS one; a tp/stop-out/end-of-test line CLOSES the
    referenced position. When a side's open count falls back to zero, that
    basket is finished.

    `deposit` (T-091, 2026-08-17): select_pass identifies THIS job's pass by
    reproducing final balance = deposit + mt5_profit, and its own default is
    10000. Every caller here ran on that deposit, so the parameter was never
    passed - but a $1M verify pass then matches nothing and select_pass falls
    back to "the last pass in the file", silently. On an agent log holding
    several passes that is a different run's baskets with no error printed."""
    lo, hi, _ = select_pass(path, symbol, mt5_profit, deposit=deposit)
    lines = open(path, "r", encoding="utf-16-le", errors="replace").readlines()[lo:hi]

    # PASS 1 - which order tickets are CLOSING orders. Every close is
    # announced by a trigger line that names both the position it closes and
    # the order that does it: "take profit triggered #116 sell ... [#123 buy
    # ... ]". A deal "based on order #M" is therefore a close exactly when M
    # is one of those bracketed tickets, and an OPEN otherwise - in which case
    # M is the new position's own ticket (MT5 gives a position the ticket of
    # the order that opened it). Lot/price heuristics are not needed.
    closing_orders = {}      # closing order ticket -> (position ticket, reason)
    # EA market closes (guard/daily modules) arrive as a BURST of intent
    # lines "market sell 4.35 SYM, close #123 (...)" followed by their deals.
    # A single pending slot loses all but the last intent of a burst, which
    # is EXACTLY how AUDJPY_s1's "python opens 3x more baskets" artifact
    # survived the first market-close patch (core #108 UPDATE 40): a 9-close
    # guard burst registered 1 close, the other 8 deals read as opens, the
    # side never emptied again and every later basket fused. Per-direction
    # DEDUPLICATED FIFO queues fix the burst; the dedup also makes weekend
    # "failed market ... close #P [Market closed]" retry storms idempotent
    # (an intent re-announced for the same position is queued once).
    mc_queue = {"buy": [], "sell": []}   # order direction -> position tickets
    for raw in lines:
        mc = RE_MARKET_CLOSE.search(raw)
        if mc and "failed" not in raw:
            d, pos = mc.group(1), int(mc.group(2))
            if pos not in mc_queue[d]:
                mc_queue[d].append(pos)
            continue
        for rx, reason in ((RE_TP, "tp"), (RE_SO, "stop_out"), (RE_END, "end_of_test")):
            m = rx.search(raw)
            if not m:
                continue
            co = RE_CLOSE_ORDER.search(raw[m.end():]) or RE_CLOSE_ORDER.search(raw)
            if co:
                closing_orders[int(co.group(1))] = (int(m.group(1)), reason)
            break
        else:
            d = RE_DEAL.search(raw)
            if d and mc_queue[d.group(2)]:
                o = re.search(r"based on order #(\d+)", raw)
                if o and int(o.group(1)) not in closing_orders:
                    closing_orders[int(o.group(1))] = (mc_queue[d.group(2)].pop(0),
                                                       "market_close")

    # PASS 2 - replay the deal stream, maintaining each side's live position
    # set. A basket is the run of opens between the moments that set empties,
    # which is exactly the EA's cycle (the grid adds knees until the whole
    # basket closes at once).
    live = {"BUY": {}, "SELL": {}}
    cur = {"BUY": [], "SELL": []}
    out = {"BUY": [], "SELL": []}

    def _flush(side, close_time, reason):
        if cur[side]:
            b = cur[side]
            out[side].append({
                "open_time": b[0]["time"], "close_time": close_time,
                "levels": len(b), "lots": round(sum(o["lot"] for o in b), 2),
                "first_price": b[0]["price"], "last_price": b[-1]["price"],
                "close_reason": reason})
            cur[side] = []

    # SAME-SECOND ORDERING (core #108 UPDATE 42, third parser defect): on
    # op_stop configs a pending rung can FILL on the very tick whose TP
    # closes the basket, and the log interleaves that OPEN deal between the
    # burst's CLOSE deals - the live set then never empties and back-to-back
    # baskets fuse (CHFJPY_s4: 1139 same-second close->reopen chains merged
    # 3465 real baskets into 904). Deals are therefore processed per SECOND:
    # all closes first, then opens, then any closes that missed their
    # position on the first try (the mirror case - an open and its own close
    # inside one second).
    def _apply_close(oid, tm_s):
        pos, reason = closing_orders[oid]
        side = "SELL" if _deal_dir[oid] == "buy" else "BUY"
        if pos not in live[side]:
            return False
        live[side].pop(pos)
        last_close[side] = (tm_s, reason)
        if not live[side]:
            _flush(side, tm_s, reason)
        return True

    # KNEE-1 SEGMENTATION (the fourth and decisive parser rule): the EA
    # logs every first-order attempt as "Пробуют открыть колено № 1" with
    # the side tag - 3465 of them in CHFJPY_s4's pass, exactly the true
    # basket count. Set-emptiness alone under-segments whenever fills
    # interleave with the previous basket's close burst (op_stop pendings),
    # so an OPEN deal at a (side, second) carrying a knee-1 attempt starts
    # a NEW basket unconditionally.
    knee1 = set()
    for raw in lines:
        if "Пробуют открыть колено № 1," in raw:
            t = RE_TIME.search(raw)
            if t:
                s = "BUY" if "[Покупка]" in raw else ("SELL" if "[Продажа]" in raw else None)
                if s:
                    knee1.add((s, t.group(1)))
    last_close = {"BUY": (None, "still_open"), "SELL": (None, "still_open")}

    _deal_dir = {}
    bucket_t = None
    bucket = []          # (is_close, oid, time_s, lot, price, direction)

    def _drain():
        misses = []
        for is_close, oid, tm_s, lot, price, d in bucket:
            if is_close and not _apply_close(oid, tm_s):
                misses.append((oid, tm_s))
        for is_close, oid, tm_s, lot, price, d in bucket:
            if not is_close:
                side = "BUY" if d == "buy" else "SELL"
                if cur[side] and (side, tm_s) in knee1:
                    # a first-order attempt at this very second: whatever is
                    # still accumulated is the PREVIOUS basket - close it at
                    # its last seen close event
                    ct, reason = last_close[side]
                    _flush(side, ct, reason)
                live[side][oid] = True
                cur[side].append({"ticket": oid, "time": tm_s,
                                  "lot": lot, "price": price})
        for oid, tm_s in misses:
            _apply_close(oid, tm_s)
        bucket.clear()

    for raw in lines:
        m = RE_DEAL.search(raw)
        if not m:
            continue
        tm = RE_TIME.search(raw)
        if not tm:
            continue
        order = re.search(r"based on order #(\d+)", raw)
        if not order:
            continue
        oid = int(order.group(1))
        _deal_dir[oid] = m.group(2)
        if tm.group(1) != bucket_t:
            _drain()
            bucket_t = tm.group(1)
        bucket.append((oid in closing_orders, oid, tm.group(1),
                       float(m.group(3)), float(m.group(4)), m.group(2)))
    _drain()
    for side in ("BUY", "SELL"):
        _flush(side, None, "still_open")
    return out


def py_cycles(key, reuse=False, fresh=False):
    """Returns (payload, provenance). The provenance is not decoration: the
    saved payloads below predate any engine fix made after the sweep, so a
    silent hit on them makes a fixed engine look unchanged. Core #108 lost
    real time to exactly that - a candle-filter fix that moved the job's
    profit by $1179 still showed the old basket structure here, because this
    function had quietly served the pre-fix FARMNODE file. Pass --fresh (or
    read the provenance line) whenever the engine has moved."""
    os.makedirs(SCRATCH, exist_ok=True)
    cache = os.path.join(SCRATCH, f"{key}.payload.json")
    if reuse and not fresh and os.path.exists(cache):
        return json.load(open(cache, encoding="utf-8")), f"cached payload {cache}"
    # the FARMNODE sweep kept every job's FULL payload (the local driver only
    # kept summary rows), and its numbers were verified bit-identical to the
    # local run on all 94 jobs - so those files are a free, exact substitute
    # for re-running a year ON THE ENGINE THAT PRODUCED THEM.
    import glob
    hit = glob.glob(os.path.join(ROOT, "scratch", "rerun_108_farmnode", "*", "out",
                                 f"{key}.result.json"))
    if hit and not fresh:
        payload = json.load(open(hit[0], encoding="utf-8"))
        if payload.get("cycles"):
            return payload, f"STORED sweep payload {hit[0]} (pre-fix engine!)"
    man = json.load(open(MANIFEST, encoding="utf-8"))
    job = next(j for j in man["jobs"] if j["key"] == key)
    cfg = os.path.join(SCRATCH, f"{key}.cfg.json")
    json.dump({**job["cfg"], "__symbol__": job["symbol"]}, open(cfg, "w"))
    r = subprocess.run([sys.executable, "-m", "python_bridge.loadtest.supervisor_worker",
                        cfg, job["symbol"], man["date_from"], man["date_to"], *WORKER_FLAGS],
                       capture_output=True, text=True, cwd=ROOT, timeout=14400)
    if r.returncode != 0:
        sys.exit(f"worker failed: {r.stderr[-800:]}")
    payload = json.loads(r.stdout.strip().splitlines()[-1])
    json.dump(payload, open(cache, "w"))
    return payload, "fresh local run"


def align(mt5, py, tol_min=2880):
    """Greedy alignment on open_time. Default tolerance is 48h, not minutes:
    on the low-cycle configs this tool exists for, baskets live for WEEKS and
    the two runs can start the same basket hours apart while still obviously
    being the same basket. A tight tolerance reported such a pair as
    "missing"+"extra" and hid the real difference (its level count)."""
    rows, i, j = [], 0, 0
    while i < len(mt5) or j < len(py):
        a = mt5[i] if i < len(mt5) else None
        b = py[j] if j < len(py) else None
        if a and b:
            da = abs((_t(a["open_time"]) - _t(b["open_time"])).total_seconds()) / 60.0
            if da <= tol_min:
                rows.append((a, b)); i += 1; j += 1; continue
            if _t(a["open_time"]) < _t(b["open_time"]):
                rows.append((a, None)); i += 1
            else:
                rows.append((None, b)); j += 1
        elif a:
            rows.append((a, None)); i += 1
        else:
            rows.append((None, b)); j += 1
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("key")
    ap.add_argument("--side", default="both", choices=["BUY", "SELL", "both"])
    ap.add_argument("--reuse", action="store_true")
    ap.add_argument("--fresh", action="store_true",
                    help="ignore every saved payload and re-run python now "
                         "(mandatory after an engine change)")
    ap.add_argument("--max-rows", type=int, default=60)
    ap.add_argument("--tol-hours", type=float, default=48.0,
                    help="open-time tolerance when pairing baskets")
    args = ap.parse_args()

    man = json.load(open(MANIFEST, encoding="utf-8"))
    job = next(j for j in man["jobs"] if j["key"] == args.key)
    st = json.load(open(STATE, encoding="utf-8"))
    mt5_profit = st["mt5_results"].get(args.key, {}).get("result", {}).get("profit")

    mb = mt5_baskets(os.path.join(AGENTLOGS, f"{args.key}.log"), job["symbol"], mt5_profit)
    payload, provenance = py_cycles(args.key, reuse=args.reuse, fresh=args.fresh)
    print(f"python side: {provenance}"
          f"  (net_profit_liquidation "
          f"{(payload.get('metrics') or {}).get('net_profit_liquidation')})")
    pc = {"BUY": [], "SELL": []}
    for c in payload.get("cycles", []):
        # GridCycleResult.direction is +1/-1 (tick_core.py:1271), not a string
        d = c["direction"]
        side = "BUY" if (d == 1 or d in ("long", "buy", "BUY")) else "SELL"
        pc[side].append({"open_time": c["open_time"][:19].replace("-", ".").replace("T", " "),
                         "close_time": (c["close_time"][:19].replace("-", ".").replace("T", " ")
                                        if c.get("close_time") else None),
                         "levels": c["levels"], "profit": c["profit"],
                         "close_reason": c.get("close_reason")})
    for s in pc:
        pc[s].sort(key=lambda c: c["open_time"])

    sides = ["BUY", "SELL"] if args.side == "both" else [args.side]
    print(f"{args.key}  ({job['symbol']})   MT5 profit {mt5_profit}")
    for side in sides:
        rows = align(mb.get(side, []), pc.get(side, []), args.tol_hours * 60)
        n_both = sum(1 for a, b in rows if a and b)
        print(f"\n===== {side}:  MT5 {len(mb.get(side, []))} baskets | "
              f"python {len(pc.get(side, []))} | aligned {n_both} | "
              f"MT5-only {sum(1 for a, b in rows if a and not b)} | "
              f"py-only {sum(1 for a, b in rows if b and not a)}")
        print(f"{'MT5 open':<20}{'MT5 close':<20}{'lvl':>4}{'lots':>7} | "
              f"{'py open':<20}{'py close':<20}{'lvl':>4}{'profit':>9}  note")
        shown = 0
        for a, b in rows:
            if shown >= args.max_rows:
                print(f"   ... {len(rows) - shown} more"); break
            note = ""
            if a and b and a["levels"] != b["levels"]:
                note = f"LEVELS {a['levels']} vs {b['levels']}"
            elif not b:
                note = "MISSING in python"
            elif not a:
                note = "EXTRA in python"
            if a and b and a["close_time"] and b["close_time"]:
                d = (_t(b["close_time"]) - _t(a["close_time"])).total_seconds() / 3600.0
                if abs(d) >= 1:
                    note += f"  py closes {d:+.0f}h"
            if a and a["close_reason"] != (b or {}).get("close_reason") and a and b:
                note += f"  [{a['close_reason']} vs {b['close_reason']}]"
            print(f"{(a['open_time'] if a else ''):<20}"
                  f"{((a['close_time'] or '-') if a else ''):<20}"
                  f"{(a['levels'] if a else ''):>4}{(a['lots'] if a else ''):>7} | "
                  f"{(b['open_time'] if b else ''):<20}"
                  f"{((b['close_time'] or '-') if b else ''):<20}"
                  f"{(b['levels'] if b else ''):>4}"
                  f"{(round(b['profit'], 2) if b else ''):>9}  {note}")
            shown += 1


if __name__ == "__main__":
    main()
