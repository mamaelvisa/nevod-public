# -*- coding: utf-8 -*-
"""Full YEAR_VERIFY summary: one sweep's rows re-judged at the CURRENT
thresholds, optionally diffed against an earlier sweep and cross-checked
against a FARMNODE run of the same jobs.

Why re-judge instead of reading the report the sweep itself wrote: the
verdict constants live in year_verify_campaign and a run bakes in whatever
they were when it STARTED (the 2026-07-22 night run began under
GAP_FLAG_PCT=3.0 and the user lowered it to 1.5 mid-flight). The stored rows
carry the raw numbers, so the judgement can always be recomputed - and must
be, or the table silently reflects a retired rule.

Usage:
    python scripts/sweep_summary.py --tag after_ratesbars
    python scripts/sweep_summary.py --tag after_ratesbars --vs after_108
    python scripts/sweep_summary.py --tag after_ratesbars --xcheck scratch/farmnode_xcheck/out
"""
import argparse
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from year_verify_campaign import (GAP_FLAG_PCT, PER_TRADE_HOT_USD,  # noqa: E402
                                  PER_TRADE_NOISE_USD, TINY_BASE_USD,
                                  _py_liquidation)

OUT = os.path.join(ROOT, "run_catalog", "YEAR_VERIFY")
# rows: key, symbol, py, mt5, trades, gap%, $/trade, ghost, verdict
K, SYM, PY, MT5, TRADES, GAP, PT, GHOST, MARK = range(9)


def judge(py, mt5, trades):
    """The campaign's rule, evaluated NOW (see the module docstring)."""
    if py is None or mt5 is None:
        return None, None, "no-data"
    gap = (mt5 - py) / abs(mt5) * 100 if mt5 else float("inf")
    per_trade = abs(mt5 - py) / trades if trades else None
    if abs(mt5) < TINY_BASE_USD:
        return gap, per_trade, "tiny-base"
    if abs(gap) > GAP_FLAG_PCT:
        return gap, per_trade, ("INVESTIGATE-acc"
                                if (per_trade is not None and per_trade < PER_TRADE_NOISE_USD)
                                else "INVESTIGATE-pt")
    if per_trade is not None and per_trade >= PER_TRADE_HOT_USD:
        return gap, per_trade, "watch-pt"
    return gap, per_trade, ""


def load_rows(tag):
    path = os.path.join(OUT, f"_results.{tag}.json")
    if not os.path.exists(path):
        sys.exit(f"no sweep results at {path}")
    return {r[K]: r for r in json.load(open(path, encoding="utf-8"))["rows"]}


def load_remote(out_dir):
    """FARMNODE batch_runner output: <key>.result.json holding one worker payload."""
    got = {}
    for p in glob.glob(os.path.join(out_dir, "*.result.json")):
        key = os.path.basename(p)[: -len(".result.json")]
        try:
            payload = json.load(open(p, encoding="utf-8"))
        except ValueError:
            got[key] = ("unparseable", None)
            continue
        if "error" in payload:
            got[key] = ("error", payload["error"][:80])
            continue
        got[key] = ("ok", _py_liquidation(payload))
    return got


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="after_ratesbars")
    ap.add_argument("--vs", default=None, help="earlier tag to diff against")
    ap.add_argument("--xcheck", default=None, help="FARMNODE out dir")
    ap.add_argument("--top", type=int, default=0, help="only the N worst by |gap|")
    args = ap.parse_args()

    rows = load_rows(args.tag)
    prev = load_rows(args.vs) if args.vs else {}
    remote = load_remote(args.xcheck) if args.xcheck else {}

    print(f"sweep '{args.tag}': {len(rows)} jobs | thresholds now: flag >{GAP_FLAG_PCT}%, "
          f"tiny-base <${TINY_BASE_USD:.0f}, $/trade noise <{PER_TRADE_NOISE_USD}, hot >={PER_TRADE_HOT_USD}")

    judged = []
    for key, r in rows.items():
        gap, pt, mark = judge(r[PY], r[MT5], r[TRADES] or 0)
        judged.append((key, r, gap, pt, mark))
    judged.sort(key=lambda x: -(abs(x[2]) if x[2] not in (None, float("inf")) else 1e9))

    hdr = f"{'key':<13}{'symbol':<8}{'python':>11}{'MT5':>11}{'gap%':>9}{'$/trade':>9}  {'verdict':<16}"
    if prev:
        hdr += f"{'was gap%':>10}{'d':>9}"
    if remote:
        hdr += "  farmnode"
    print("\n" + hdr)
    shown = judged[: args.top] if args.top else judged
    flagged = []
    for key, r, gap, pt, mark in shown:
        line = (f"{key:<13}{r[SYM]:<8}"
                f"{('n/a' if r[PY] is None else f'{r[PY]:+.2f}'):>11}"
                f"{('n/a' if r[MT5] is None else f'{r[MT5]:+.2f}'):>11}"
                f"{('n/a' if gap is None else ('inf' if gap == float('inf') else f'{gap:+.2f}')):>9}"
                f"{('n/a' if pt is None else f'{pt:.3f}'):>9}  {mark:<16}")
        if prev and key in prev:
            _, _, was = judge(prev[key][PY], prev[key][MT5], prev[key][TRADES] or 0)
            wg = prev[key][GAP]
            line += f"{('n/a' if wg is None else f'{wg:+.2f}'):>10}"
            if wg is not None and gap not in (None, float("inf")):
                line += f"{gap - wg:+9.2f}"
            else:
                line += f"{'':>9}"
        if remote:
            st, val = remote.get(key, ("missing", None))
            if st != "ok" or r[PY] is None:
                line += f"  {st}"
            else:
                line += "  ==" if abs(val - r[PY]) < 5e-9 else f"  DIFF {val:+.2f}"
        print(line)
        if mark.startswith("INVESTIGATE") or mark == "watch-pt":
            flagged.append((key, gap, pt, mark))

    print(f"\nflagged at the current threshold: {len(flagged)}")
    for key, gap, pt, mark in flagged:
        print(f"  {key:<13}{('inf' if gap == float('inf') else f'{gap:+.2f}%'):>9}"
              f"  ${'n/a' if pt is None else f'{pt:.3f}'}/trade  {mark}")

    if remote:
        ok = sum(1 for k, r, *_ in shown if remote.get(k, ("", None))[0] == "ok"
                 and r[PY] is not None and abs(remote[k][1] - r[PY]) < 5e-9)
        bad = [k for k, r, *_ in shown if remote.get(k, ("", None))[0] == "ok"
               and r[PY] is not None and abs(remote[k][1] - r[PY]) >= 5e-9]
        miss = [k for k, *_ in shown if remote.get(k, ("missing",))[0] != "ok"]
        print(f"\nFARMNODE cross-check: identical {ok} | differing {len(bad)} | not comparable {len(miss)}")
        for k in bad[:20]:
            print(f"  DIFFERS {k}: local {rows[k][PY]:+.6f} vs farmnode {remote[k][1]:+.6f}")


if __name__ == "__main__":
    main()
