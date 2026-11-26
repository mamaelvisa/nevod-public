# -*- coding: utf-8 -*-
"""Fleet-wide tick-cache doctor (2026-07-25, core #108 UPDATE 46 - the
USDJPY 2-month-hole incident).

tick_maintenance.py already chains top-up -> gap-detect -> M1/M5 cross-check
-> sync for ONE (symbol, window) run by hand. This is the WHOLE-CACHE sweep
that finds trouble on its own and heals what the broker can now serve:

  --scan  (default, READ-ONLY): walk every cached parquet, RE-DETECT gaps
          from the actual ticks (never trusting the stored .quality.json gap
          list OR its verified stamp - the incident was a real hole hidden
          behind verified:true), classify, and print + write a report. The
          headline bucket is VERIFIED-BUT-OVERSIZED: a month-scale non-
          holiday hole that a stamp is currently silencing (exactly USDJPY).

  --repair [SYMBOL ...]: for each window with a non-holiday hole (all, or
          only the listed symbols), force-refetch the hole spans from the
          broker (tick_cache.repair_window_holes -> mt5_feed force-deletes
          the stale .tkc files, so it is a genuine fresh download that fills
          BOTH our parquet AND the terminal's own tick base -> a later real
          MT5 tester pass sees the healed history too). The atomic rewrite
          drops any stale verified stamp, so a window that does not fully
          heal is left honestly unverified and will block a tester run until
          reviewed. Never fabricates synthetic ticks (that stays the capped,
          human scripts/patch_tick_gaps.py flow).

  --oversized-only: with --repair, touch only the month-scale holes (the
          dangerous class), leaving small routine gaps for the review flow.

  --sync: after a repair pass, sync the healed cache to FARMNODE.

Examples:
    python scripts/tick_doctor.py --scan
    python scripts/tick_doctor.py --repair USDJPY AUDUSD --oversized-only --sync
    python scripts/tick_doctor.py --repair            # heal every holed window
"""
import argparse
import json
import os
import subprocess
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.append(os.path.join(ROOT, "scripts"))      # stan_alert (T-483), appended LAST

from python_bridge import tick_cache  # noqa: E402
import stan_alert  # noqa: E402

REPORT_PATH = os.path.join(ROOT, "run_catalog", "TICK_DOCTOR_REPORT.json")


def _alert(message: str, severity: str = "warn") -> None:
    """T-483 (28.09.2026): a TEXT notification to the operator's assistant
    assistant via scripts/stan_alert.py; the old voice (alert_user.ps1) speaks
    only when the text path fails. Never raises."""
    if stan_alert.notify("tick_doctor.py", message, severity=severity) == "lost":
        print("  (alert_user.ps1 itself failed: stan_alert -> lost, logs/stan_alert.log)")


def _iter_cache_entries(cache_dir: str):
    """Yields (symbol, date_from, date_to, parquet_path) for every cache
    file, reconstructing the window from the filename exactly like
    ensure_all_quality_computed. Does NOT recurse into per-broker subdirs -
    pass an explicit --cache-dir for a non-default broker."""
    if not os.path.isdir(cache_dir):
        return
    for name in sorted(os.listdir(cache_dir)):
        m = tick_cache._CACHE_FILENAME_RE.match(name)
        if not m:
            continue
        yield (m.group(1),
               datetime.strptime(m.group(2), "%Y-%m-%d"),
               datetime.strptime(m.group(3), "%Y-%m-%d"),
               os.path.join(cache_dir, name))


def scan(cache_dir: str) -> dict:
    """Read-only fleet diagnosis. Re-detects gaps from the actual ticks of
    every window and cross-references the stored stamp, so a hole hidden
    behind verified:true is surfaced, not skipped."""
    import pandas as pd
    findings = []
    thin = []
    for symbol, d_from, d_to, path in _iter_cache_entries(cache_dir):
        try:
            times = pd.read_parquet(path, columns=["time"])["time"].values
        except Exception as e:  # noqa: BLE001
            findings.append({"symbol": symbol, "window": f"{d_from.date()}..{d_to.date()}",
                             "error": repr(e)})
            continue
        # DENSITY sweep (2026-07-26): §5.9 thinning is invisible to the gap
        # scan below (ticks flow continuously, just 2-3x sparser) - judge every
        # window against the broker-truth density registry. 'unknown' (no
        # registry truth yet) is silent; only a real thin verdict is surfaced.
        dv = tick_cache.density_verdict(symbol, d_from, d_to, cache_dir)
        if dv["status"] == "thin":
            q0 = tick_cache.load_quality(symbol, d_from, d_to, cache_dir) or {}
            thin.append({"symbol": symbol, "window": f"{d_from.date()}..{d_to.date()}",
                         "worst_ratio": dv["worst_ratio"], "worst_month": dv["worst_month"],
                         "worst_truth": dv["worst_truth"],
                         "months_thin": dv["months_thin"], "months_checked": dv["months_checked"],
                         "accepted_thin": bool(q0.get("accepted_thin"))})
        gaps = tick_cache.detect_gaps(times)
        non_holiday = [g for g in gaps if not g.get("holiday")]
        oversized = tick_cache._oversized_non_holiday_gaps(gaps)
        if not non_holiday:
            continue
        q = tick_cache.load_quality(symbol, d_from, d_to, cache_dir) or {}
        findings.append({
            "symbol": symbol, "window": f"{d_from.date()}..{d_to.date()}",
            "date_from": d_from.isoformat(), "date_to": d_to.isoformat(),
            "non_holiday_holes": len(non_holiday),
            "oversized_holes": len(oversized),
            "worst_hours": round(max((g["duration_hours"] for g in non_holiday), default=0.0), 1),
            "verified": bool(q.get("verified")),
            "verified_by": q.get("verified_by"),
            "accepted_incomplete": bool(q.get("accepted_incomplete")),
            # THE defect class: a month-scale hole a stamp is silencing.
            "silenced_oversized": bool(oversized and q.get("verified")
                                       and not q.get("accepted_incomplete")),
            "oversized_detail": [{"start": g["start"], "end": g["end"],
                                  "hours": round(g["duration_hours"], 1)} for g in oversized],
        })
    # CORRUPT-parquet sweep (2026-07-25): the gap scan above only walks TICK
    # windows, so an all-zero/truncated RATES stub (interrupted write - 6 EURUSD
    # *_rates.parquet found this way) slips past it. Magic-byte check EVERY
    # parquet (ticks + rates). The load-path guard (tick_cache._parquet_ok)
    # already re-fetches these instead of crashing; this just surfaces them.
    corrupt = []
    for name in sorted(os.listdir(cache_dir)):
        if not name.endswith(".parquet"):
            continue
        p = os.path.join(cache_dir, name)
        if not tick_cache._parquet_ok(p):
            corrupt.append({"file": name,
                            "size": os.path.getsize(p) if os.path.exists(p) else 0})
    return {"generated_at": datetime.now().isoformat(timespec="seconds"),
            "cache_dir": cache_dir, "findings": findings, "corrupt": corrupt,
            "thin": thin}


def print_scan(report: dict) -> None:
    findings = report["findings"]
    errors = [f for f in findings if f.get("error")]
    holed = [f for f in findings if not f.get("error")]
    silenced = [f for f in holed if f.get("silenced_oversized")]
    oversized = [f for f in holed if f.get("oversized_holes") and not f.get("silenced_oversized")]

    corrupt = report.get("corrupt") or []
    thin = report.get("thin") or []

    print(f"\n=== tick_doctor --scan ({report['generated_at']}) ===")
    print(f"cache dir: {report['cache_dir']}")
    print(f"windows with non-holiday holes: {len(holed)}  (read errors: {len(errors)})  "
          f"corrupt parquet: {len(corrupt)}  THIN vs density registry: {len(thin)}\n")

    if thin:
        print(f"!! {len(thin)} THIN window(s) vs the broker-truth density registry (§5.9 "
              f"thinning, invisible to gap detection; workers now REFUSE these via "
              f"assert_data_verified unless accepted_thin):")
        for t in thin:
            print(f"   {t['symbol']:<8} {t['window']}  worst {t['worst_ratio']:.0%} of "
                  f"{t['worst_truth']:,} in {t['worst_month']} "
                  f"({t['months_thin']}/{t['months_checked']} months thin)"
                  + ("  [accepted_thin]" if t['accepted_thin'] else "  -> refetch fresh"))
        print()

    if corrupt:
        print(f"!! {len(corrupt)} CORRUPT/TRUNCATED parquet file(s) (bad magic bytes - interrupted "
              f"write). The load-path guard re-fetches these instead of crashing; delete to force it:")
        for c in corrupt:
            print(f"   {c['file']}  ({c['size']} B)")
        print()

    if silenced:
        print(f"!! {len(silenced)} SILENCED OVERSIZED hole(s) - month-scale gap hidden behind a "
              f"verified stamp (the USDJPY defect class):")
        for f in silenced:
            worst = max(f["oversized_detail"], key=lambda g: g["hours"])
            print(f"   {f['symbol']:<8} {f['window']}  {worst['hours']:.0f}h "
                  f"({worst['start'][:16]}..)  verified_by={f['verified_by']}")
        print()

    if oversized:
        print(f"{len(oversized)} window(s) with an OVERSIZED non-holiday hole (not silenced, but "
              f"month-scale - heal or consciously accept):")
        for f in oversized:
            worst = max(f["oversized_detail"], key=lambda g: g["hours"])
            print(f"   {f['symbol']:<8} {f['window']}  {worst['hours']:.0f}h ({worst['start'][:16]}..)")
        print()

    small = [f for f in holed if not f.get("oversized_holes")]
    if small:
        print(f"{len(small)} window(s) with only SMALL non-holiday holes (ordinary review/patch flow):")
        for f in small:
            print(f"   {f['symbol']:<8} {f['window']}  {f['non_holiday_holes']} hole(s), "
                  f"worst {f['worst_hours']:.1f}h")
        print()

    if errors:
        print(f"{len(errors)} unreadable cache file(s):")
        for f in errors:
            print(f"   {f['symbol']:<8} {f['window']}  {f['error']}")

    if not holed:
        print("no non-holiday holes anywhere - cache is clean.")


def repair(cache_dir: str, symbols: list[str], oversized_only: bool) -> dict:
    """Heal pass. Connects to MT5 once, force-refetches every targeted
    window's hole spans, reports healed vs still-open."""
    from python_bridge import mt5_feed
    import pandas as pd

    want = set(symbols) if symbols else None
    results = []
    mt5_feed.connect()
    try:
        for symbol, d_from, d_to, path in _iter_cache_entries(cache_dir):
            if want is not None and symbol not in want:
                continue
            try:
                times = pd.read_parquet(path, columns=["time"])["time"].values
            except Exception as e:  # noqa: BLE001
                results.append({"symbol": symbol, "window": f"{d_from.date()}..{d_to.date()}",
                                "error": repr(e)})
                continue
            gaps = tick_cache.detect_gaps(times)
            targets = tick_cache._oversized_non_holiday_gaps(gaps) if oversized_only \
                else [g for g in gaps if not g.get("holiday")]
            if not targets:
                continue
            print(f"[tick_doctor] repairing {symbol} {d_from.date()}..{d_to.date()}: "
                  f"{len(targets)} hole(s)", flush=True)
            try:
                rep = tick_cache.repair_window_holes(symbol, d_from, d_to, cache_dir,
                                                     only_oversized=oversized_only)
            except Exception as e:  # noqa: BLE001
                results.append({"symbol": symbol, "window": f"{d_from.date()}..{d_to.date()}",
                                "error": repr(e)})
                continue
            results.append({
                "symbol": symbol, "window": f"{d_from.date()}..{d_to.date()}",
                "ticks_before": rep["ticks_before"], "ticks_after": rep["ticks_after"],
                "healed": len(rep["healed"]), "still_open": len(rep["still_open"]),
                "still_open_detail": [{"start": g["start"], "end": g["end"],
                                       "hours": round(g["duration_hours"], 1)}
                                      for g in rep["still_open"]],
            })
    finally:
        mt5_feed.shutdown()
    return {"generated_at": datetime.now().isoformat(timespec="seconds"),
            "cache_dir": cache_dir, "results": results}


def print_repair(report: dict) -> None:
    results = report["results"]
    errors = [r for r in results if r.get("error")]
    ok = [r for r in results if not r.get("error")]
    fully = [r for r in ok if r["still_open"] == 0]
    partial = [r for r in ok if r["still_open"] > 0]

    print(f"\n=== tick_doctor --repair ({report['generated_at']}) ===")
    print(f"windows touched: {len(ok)}  (errors: {len(errors)})")
    print(f"  fully healed: {len(fully)}")
    print(f"  still holed (broker genuinely lacks the span): {len(partial)}\n")

    for r in fully:
        added = r["ticks_after"] - r["ticks_before"]
        print(f"   HEALED  {r['symbol']:<8} {r['window']}  +{added:,} ticks, {r['healed']} hole(s) closed")
    for r in partial:
        worst = max(r["still_open_detail"], key=lambda g: g["hours"], default={"hours": 0})
        print(f"   OPEN    {r['symbol']:<8} {r['window']}  {r['still_open']} hole(s) remain "
              f"(worst {worst['hours']:.0f}h) - genuine broker outage; review or accept")
    for r in errors:
        print(f"   ERROR   {r['symbol']:<8} {r['window']}  {r['error']}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--scan", action="store_true",
                        help="read-only fleet diagnosis (the default when --repair is absent)")
    parser.add_argument("--repair", nargs="*", metavar="SYMBOL", default=None,
                        help="heal holes; optionally limit to the listed symbols (default: all)")
    parser.add_argument("--oversized-only", action="store_true",
                        help="with --repair, touch only month-scale holes")
    parser.add_argument("--sync", action="store_true", help="sync healed cache to FARMNODE after repair")
    parser.add_argument("--cache-dir", default=tick_cache._DEFAULT_CACHE_DIR)
    parser.add_argument("--report", default=REPORT_PATH, help="where to write the JSON report")
    args = parser.parse_args()

    os.makedirs(os.path.dirname(args.report), exist_ok=True)

    if args.repair is None:
        report = scan(args.cache_dir)
        print_scan(report)
        report["mode"] = "scan"
    else:
        report = repair(args.cache_dir, args.repair, args.oversized_only)
        print_repair(report)
        report["mode"] = "repair"
        if args.sync:
            try:
                from python_bridge.remote import sync_cache
                sync_cache.sync("worker@192.0.2.40", "/home/worker/setka", local_cache_dir=args.cache_dir)
                print("sync to FARMNODE: done")
                report["synced"] = True
            except Exception as e:  # noqa: BLE001
                print(f"sync to FARMNODE: FAILED - {e}")
                report["synced"] = False

    with open(args.report, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1, ensure_ascii=False)
    print(f"\nreport -> {args.report}")


if __name__ == "__main__":
    main()
