# -*- coding: utf-8 -*-
"""T-674: our EURUSD and GBPUSD champions against Starik's sets on the eight T-672 paths - the export and the round-trip check.

The T-672 driver (scripts/t672_starik.py --run) takes a native Setka .set file. Our champions are catalog cards (registry T215). This script
puts a champion through the project's one exporter (python_bridge.set_converter.export_to_set) and proves the .set carries the champion:

  --export      writes knowledge/sets_t674/<sym>_<run_id8>.set for both champions;
  --static      field-by-field: the card's own static EngineSettings per side (config.static_engine_settings, the converter every
                lab route uses) against what convert_file() reads back from the exported .set; any differing field is printed by name;
  --native      runs the CARD's own route (supervisor_worker.run_one_trial with the card's worker_flags) on a window and saves the cycles,
                so a mini-run of the .set through t672_starik.py on the same window and tape can be compared cycle by cycle;
  --compare     the native cycles against a t672 run document: count, closed profit, first differing cycle by open time.

    python -X utf8 scripts/t674_champions.py --export
    python -X utf8 scripts/t674_champions.py --static
    python -X utf8 scripts/t674_champions.py --native EURUSD --from 2022-06-01 --to 2022-07-01 --out logs/t674/eur_native_mini.json.gz
    python -X utf8 scripts/t674_champions.py --compare logs/t674/eur_native_mini.json.gz logs/t674/eur_set_mini.json.gz
    python -X utf8 scripts/t674_champions.py --self-test
"""
import argparse
import dataclasses
import gzip
import io
import json
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

CHAMPIONS = {  # the T215 registry entries named in T-674 (champions.all_effective(), read 11.11.2026)
    "EURUSD": "run_catalog/T215_PASSPORT_EURUSD/EURUSD_NA_NA_NA_BS_6942bdb4.json.gz",
    "GBPUSD": "run_catalog/T215_PASSPORT_GBPUSD/GBPUSD_NA_NA_NA_BS_3152a453.json.gz",
}
SET_DIR = "knowledge/sets_t674"
IGNORED = ("final_stop_trading",)   # set per run by the driver, not part of the set


def set_path(sym: str) -> str:
    rid = os.path.basename(CHAMPIONS[sym]).split("_")[-1].split(".")[0][:8]
    return "%s/%s_%s.set" % (SET_DIR, sym.lower(), rid)


def export(sym: str) -> str:
    import live_family_from_card as LF
    from python_bridge.set_converter import export_to_set
    cfg, _rid, _s = LF.load_config(os.path.join(ROOT, CHAMPIONS[sym]))
    txt = export_to_set(cfg)
    # export_to_set leaves MaxSpread / MaxSpreadStopTradingTimining out by design (set_converter.export_to_set docstring: "this project
    # overrides MaxSpread separately in every backtest pass"), so the .set would run at the EA default 5 points while the champion's
    # card ran at cfg.max_spread (50). The T-674 static check caught it (11.11.2026); the card's own values are written here.
    lines = [ln for ln in txt.splitlines() if not ln.split("=", 1)[0] in ("MaxSpread", "MaxSpreadStopTradingTimining")]
    lines += ["MaxSpread=%d" % int(cfg.max_spread), "MaxSpreadStopTradingTimining=%d" % int(cfg.max_spread_stop_trading_timing)]
    txt = "\n".join(lines) + "\n"
    out = os.path.join(ROOT, set_path(sym))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with io.open(out, "w", encoding="utf-8", newline="") as f:
        f.write(txt)
    return out


def diff_settings(want, got) -> list:
    """[(field, card value, set value)] of EngineSettings fields that differ, IGNORED left out."""
    out = []
    for f in dataclasses.fields(want):
        if f.name in IGNORED:
            continue
        a, b = getattr(want, f.name), getattr(got, f.name)
        if isinstance(a, float) and isinstance(b, (int, float)) and abs(a - b) <= 1e-12 * max(1.0, abs(a)):
            continue
        if a != b:
            out.append((f.name, a, b))
    return out


def static_check(sym: str) -> dict:
    import live_family_from_card as LF
    from python_bridge.set_converter import convert_file
    cfg, _rid, _s = LF.load_config(os.path.join(ROOT, CHAMPIONS[sym]))
    conv = convert_file(os.path.join(ROOT, set_path(sym)), strict=True)
    res = {}
    for side, got in (("buy", conv.long_settings), ("sell", conv.short_settings)):
        res[side] = diff_settings(cfg.static_engine_settings(side, None), got)
    res["trade_buy"], res["trade_sell"] = bool(conv.trade_buy), bool(conv.trade_sell)
    return res


def card_kwargs(sym: str) -> dict:
    from python_bridge.catalog import cardfile
    import t556_static_twin as TW
    doc = cardfile.read_json(os.path.join(ROOT, CHAMPIONS[sym]))
    kw = TW.card_trial_kwargs(doc)
    if kw is None:
        raise SystemExit("ОТКАЗ: у карточки %s нет worker_flags с депозитом" % sym)
    return kw, doc["config"]


def native(sym: str, d0: str, d1: str, out: str, static: bool = False) -> None:
    """static=True is the card's STATIC TWIN (scripts/t556_static_twin.py trial_config 'off', FINDINGS T-556.7): the card's own route with the
    supervisor schedule switched off (use_adx_gate False, static_mode True) - what a .set and the live bots carry."""
    from python_bridge.loadtest.supervisor_worker import run_one_trial
    kw, cfg = card_kwargs(sym)
    kw = dict(kw)
    kw["require_cache"] = True
    cfg = dict(cfg)
    if static:
        cfg["use_adx_gate"] = False
        kw["static_mode"] = True
    r = run_one_trial(cfg, sym, datetime.fromisoformat(d0), datetime.fromisoformat(d1), **kw)
    cyc = r.get("cycles") or r.get("cycles_raw") or []
    doc = {"symbol": sym, "from": d0, "to": d1, "route": "run_one_trial", "static_twin": bool(static), "kwargs": {k: v for k, v in kw.items()}, "cycles": cyc,
           "keys": sorted(r.keys())}
    os.makedirs(os.path.dirname(os.path.join(ROOT, out)), exist_ok=True)
    with gzip.open(os.path.join(ROOT, out), "wt", encoding="utf-8") as f:
        json.dump(doc, f, default=str)
    print("native %s %s..%s: %d cycles, result keys %s" % (sym, d0, d1, len(cyc), ", ".join(sorted(r.keys()))[:400]))


def cycle_key(c: dict) -> tuple:
    """(open time to the second, direction sign, profit to the cent, closed) of a cycle from either route."""
    o = str(c.get("open_time") or c.get("open") or "")[:19].replace("T", " ")
    d = c.get("direction", c.get("dir"))
    if isinstance(d, str):
        d = 1 if d.lower() in ("buy", "long", "1") else -1
    elif d is None:
        d = 1 if c.get("buy") else -1
    p = c.get("profit")
    return (o, int(d), None if p is None else round(float(p), 2), bool(c.get("closed", True)))


def compare(native_doc: dict, set_doc: dict) -> dict:
    a = sorted(cycle_key(c) for c in native_doc["cycles"])
    b = sorted(cycle_key(c) for c in set_doc["cycles"])
    first = None
    for i in range(max(len(a), len(b))):
        x = a[i] if i < len(a) else None
        y = b[i] if i < len(b) else None
        if x != y:
            first = (i, x, y)
            break
    pa = sum(k[2] for k in a if k[3] and k[2] is not None)
    pb = sum(k[2] for k in b if k[3] and k[2] is not None)
    return {"n_native": len(a), "n_set": len(b), "closed_native": round(pa, 2), "closed_set": round(pb, 2), "first_diff": first}


# ----------------------------------------------------------------------------- the eight T-672 paths on the card's fast route
#: run name -> (from, to, grace days, cache dir): EXACTLY the windows and grace tails of Starik's T-672 runs (logs/t672/<sym>_<run>_curve.json.gz),
#: so every arm reads the same cut of the same tape; the tick count of each run is checked against his document.
HIST = "D:/Nevod_tick_cache_duka_hist"
ROBO = "D:/Nevod_tick_cache"          # the repo's tick_cache junction target: the card's own Robo tape (2022-06..2026-07)
RUNS = {
    "EURUSD": {"1013": ("2010-01-01", "2013-12-01", 31, HIST), "1415": ("2014-01-01", "2015-12-01", 31, HIST),
               "1619": ("2016-01-01", "2019-09-01", 30, HIST), "a": ("2019-09-26", "2022-06-01", 0, HIST),
               "b": ("2022-06-01", "2026-07-15", 10, None)},
    "GBPUSD": {"1015": ("2010-05-01", "2015-12-01", 31, HIST), "2016": ("2016-01-01", "2016-12-01", 31, HIST),
               "1719": ("2017-01-01", "2019-09-01", 30, HIST), "a": ("2019-09-26", "2022-06-01", 0, HIST),
               "b": ("2022-06-01", "2026-07-15", 10, None)},
}
#: path label -> (symbol, runs): the eight rows of docs/reports/T672_paths.txt
PATHS = [("EUR10-13", "EURUSD", ["1013"]), ("EUR14-15", "EURUSD", ["1415"]), ("EUR16-19", "EURUSD", ["1619"]),
         ("EUR19-26", "EURUSD", ["a", "b"]), ("GBP10-15", "GBPUSD", ["1015"]), ("GBP16", "GBPUSD", ["2016"]),
         ("GBP17-19", "GBPUSD", ["1719"]), ("GBP19-26", "GBPUSD", ["a", "b"])]
ARMS = ("static", "schedule")
DEPOSIT = 1.0e6          # T-672's account: deposit 1e6, no stop-out (the lot rule is what is compared, not a margin call)


def out_path(sym: str, run: str, arm: str) -> str:
    return "logs/t674/%s_%s_%s.json.gz" % (sym.lower(), run, arm)


def starik_path(sym: str, run: str) -> str:
    return "logs/t672/%s_%s_curve.json.gz" % (sym.lower(), run)


def carry(a: list) -> list:
    """A closed hour (None) carries the last live value (memory 'closed hour is None, not zero')."""
    out, last = [], 0.0
    for x in a:
        if x is not None:
            last = x
        out.append(last)
    return out


def joint_hours(curves: dict) -> dict:
    """Both sides of the fast route's hourly curves on one hour grid: {hour_epoch: (sum of side MINIMA, sum of side CLOSES)}.
    The fast route's floating is PRICE ONLY (checked 11.11 on EURUSD 2022-06: its sum of side minima equals t672's price-only worst
    -568.05 to the cent, while t672's equity worst with accrued swap and commission is -587.11). The sum of the two sides' hourly
    minima is a bound: never shallower than the joint minimum inside the hour."""
    out = {}
    for side in ("long", "short"):
        c = curves.get(side) or {}
        ep, mn, cl = c.get("hour_epoch") or [], carry(c.get("floating_min") or []), carry(c.get("floating_close") or [])
        for e, m, x in zip(ep, mn, cl):
            a, b = out.get(int(e), (0.0, 0.0))
            out[int(e)] = (a + float(m), b + float(x))
    return out


def _in_memory_ticks():
    """tick_cache.load_or_fetch_mmap writes three .npy sidecars next to every window (24 bytes a tick: about 14 GB for the eight paths)
    while D: holds about 12 GB free (11.11.2026). The same TickArrays built in memory from load_or_fetch (the same parquet, the same
    verified-data gate) - no file is written; the mini-run of July 2014 is re-run through it and must give the same cycles."""
    from python_bridge import tick_cache as TC

    def load(symbol, date_from, date_to, cache_dir=None, require_cache=False):
        cache_dir = cache_dir or os.environ.get("NEVOD_TICK_CACHE_DIR") or TC._DEFAULT_CACHE_DIR    # the env var as the original reads it
        df = TC.load_or_fetch(symbol, date_from, date_to, cache_dir=cache_dir, require_cache=require_cache)
        return TC.TickArrays(df["time"].values, df["bid"].to_numpy(), df["ask"].to_numpy())
    TC.load_or_fetch_mmap = load


def run_arm(sym: str, run: str, arm: str) -> dict:
    from python_bridge.loadtest.supervisor_worker import run_one_trial
    _in_memory_ticks()
    d0, d1, grace, cache = RUNS[sym][run]
    if cache:
        os.environ["NEVOD_TICK_CACHE_DIR"] = cache
    else:
        os.environ.pop("NEVOD_TICK_CACHE_DIR", None)
    kw, cfg = card_kwargs(sym)
    kw = dict(kw, reference_deposit=DEPOSIT, grace_period_days=grace, check_stop_out=False, truncate_at_stop_out=False, require_cache=True,
              cache_dir=cache or ROBO)     # explicit: tick_cache reads NEVOD_TICK_CACHE_DIR only at import time
    cfg = dict(cfg)
    if arm == "static":
        cfg["use_adx_gate"] = False
        kw["static_mode"] = True
    r = run_one_trial(cfg, sym, datetime.fromisoformat(d0), datetime.fromisoformat(d1), **kw)
    cyc = [{"buy": int(c["direction"]) == 1, "dir": int(c["direction"]), "lifetime_h": c.get("lifetime_hours"), "reason": c.get("close_reason"),
            "open": str(c["open_time"])[:19], "close": str(c["close_time"])[:19] if c.get("close_time") else None,
            "profit": float(c["profit"]), "closed": bool(c.get("closed")), "orders": c.get("levels")} for c in r.get("cycles") or []]
    jh = joint_hours(r.get("hourly_curves") or {})
    hrs = sorted(jh)
    worst = min(hrs, key=lambda e: jh[e][0]) if hrs else None
    doc = {"symbol": sym, "run": run, "arm": arm, "from": d0, "to": d1, "grace_days": grace, "tape": cache or "default cache (D:/Nevod_tick_cache)",
           "ticks": r.get("tick_count"), "tick_cache_sha256": r.get("tick_cache_sha256"), "seconds": r.get("total_seconds"), "card": CHAMPIONS[sym],
           "deposit": DEPOSIT, "route": "supervisor_worker.run_one_trial, card worker_flags, " + ("schedule off (use_adx_gate False, static_mode True)" if arm == "static" else "the card's schedule"),
           "max_open_orders": None, "cycles": cyc,
           "floating": {"basis": "price only, sum of the two sides' hourly minima (a bound)", "hours": [e // 3600 for e in hrs],
                        "hour_min_price_bound": [round(jh[e][0], 2) for e in hrs], "hour_close_price": [round(jh[e][1], 2) for e in hrs],
                        "worst_price": round(jh[worst][0], 2) if worst is not None else 0.0,
                        "worst_price_t": datetime.utcfromtimestamp(worst).isoformat() if worst is not None else None}}
    try:
        import live_family_from_card as LF
        c, _r, _s = LF.load_config(os.path.join(ROOT, CHAMPIONS[sym]))
        doc["max_open_orders"] = int(c.static_engine_settings("buy", None).max_open_orders)
    except Exception as e:                        # the cap is a label, not a number the table needs
        doc["max_open_orders_error"] = repr(e)
    return doc


def build_bars(sym: str, d0: str, d1: str) -> str:
    """H1 bars of the history tape for the whole span, from the MONTHLY tick files of HIST (the glued windows are made of them), through
    scripts/duka_build_rates.py's own build_from_window / write_rates - the bars a card's schedule reads come from the same tape it trades
    (T-414). run_one_trial asks for bars from ~400 hours before the window, and no single glued tick window covers that lookback, so the
    months are built one by one and joined (an H1 bar never crosses a month boundary). Refuses when a month in the span is missing."""
    import pandas as pd
    import duka_build_rates as B
    months = pd.date_range(d0, d1, freq="MS")
    parts = []
    for m in months[:-1] if months[-1] == pd.Timestamp(d1) else months:
        nxt = (m + pd.offsets.MonthBegin(1))
        import glob as _g
        hit = _g.glob(os.path.join(HIST, "%s_%s_%s_*.parquet" % (sym, m.strftime("%Y-%m-%d"), nxt.strftime("%Y-%m-%d"))))
        hit = [h for h in hit if h.endswith(".parquet")]
        if not hit:
            raise SystemExit("ОТКАЗ: нет месячного файла тиков %s %s в %s" % (sym, m.strftime("%Y-%m"), HIST))
        parts.append(B.build_from_window(hit[0], "H1", verbose=False))
    bars = pd.concat(parts, ignore_index=True).drop_duplicates(subset=["bar_time"]).sort_values("bar_time").reset_index(drop=True)
    path, n = B.write_rates(bars, sym, "H1", datetime.fromisoformat(d0), datetime.fromisoformat(d1), HIST)
    print("[t674 bars] %s H1 %s..%s: %d bars from %d monthly tick files -> %s" % (sym, d0, d1, n, len(parts), os.path.basename(path)))
    return path


def run_all(only=None, force: bool = False) -> None:
    """Every (symbol, run, arm), one at a time; a finished document is not recomputed (resume by file)."""
    import time
    for sym in RUNS:
        for run in RUNS[sym]:
            for arm in ARMS:
                if only and (sym, run, arm) not in only and (sym, run) not in only:
                    continue
                out = os.path.join(ROOT, out_path(sym, run, arm))
                if os.path.exists(out) and not force:
                    print("[t674] have %s" % out_path(sym, run, arm), flush=True)
                    continue
                t0 = time.time()
                try:
                    doc = run_arm(sym, run, arm)
                except Exception as e:           # one refused window does not stop the others; the table prints it as NOT YET RUN
                    print("[t674] %s %s %s: FAILED %s: %s" % (sym, run, arm, type(e).__name__, str(e)[:300]), flush=True)
                    continue
                os.makedirs(os.path.dirname(out), exist_ok=True)
                with gzip.open(out, "wt", encoding="utf-8") as f:
                    json.dump(doc, f, default=str)
                st = starik_tick_count(sym, run)
                print("[t674] %s %s %s: ticks %s (Starik's run %s%s), cycles %d, closed %+.0f, worst price bound %+.0f at %s, %.0f s" % (
                    sym, run, arm, doc["ticks"], st, "" if st == doc["ticks"] else " - TAPE DIFFERS", len(doc["cycles"]),
                    sum(c["profit"] for c in doc["cycles"] if c["closed"]), doc["floating"]["worst_price"], doc["floating"]["worst_price_t"],
                    time.time() - t0), flush=True)


def starik_tick_count(sym: str, run: str):
    p = os.path.join(ROOT, starik_path(sym, run))
    if not os.path.exists(p):
        return None
    with gzip.open(p, "rt", encoding="utf-8") as f:
        return json.load(f).get("ticks")


def path_metrics(res: list, starik: bool) -> tuple:
    """(metrics for verdict_table, edge cycles, extra) of one path: closed baskets of every run, the baskets alive at the END of the last run as
    the terminal mark, baskets left at a seam set apart (T-672 reader, 11.11); floor = |price-only worst| (Starik: exact joint hourly price
    minimum, hour_min_price; ours: the bound above); trades = positions (orders of all baskets)."""
    closed = [c for r in res for c in r["cycles"] if c["closed"]]
    alive = [c for c in res[-1]["cycles"] if not c["closed"]]
    seam = [c for r in res[:-1] for c in r["cycles"] if not c["closed"]]
    if starik:
        worst = min(min(r["floating"]["hour_min_price"]) for r in res)
    else:
        worst = min(r["floating"]["worst_price"] for r in res)
    liq = sum(c["profit"] for c in closed) + sum(c["profit"] for c in alive)
    edge = [{"open_time": c["open"], "close_time": c["close"] if c["closed"] else None, "profit": c["profit"], "closed": c["closed"]}
            for c in closed + alive]
    cap = None if starik else res[0].get("max_open_orders")
    m = {"net_profit_liquidation": liq, "equity_max_drawdown": worst, "cycles": len(closed) + len(alive),
         "trades": sum(int(c["orders"] or 0) for c in closed + alive)}
    extra = {"at_cap": sum(1 for c in closed + alive if c["orders"] and c["orders"] >= (cap or 16)), "cap": cap or 16,
             "alive": len(alive), "alive_first": min((c["open"] for c in alive), default="-")[:10], "alive_float": sum(c["profit"] for c in alive),
             "seam_n": len(seam), "worst": worst, "closed": sum(c["profit"] for c in closed)}
    return m, edge, extra


def load(p: str) -> dict:
    with gzip.open(os.path.join(ROOT, p), "rt", encoding="utf-8") as f:
        return json.load(f)


def table() -> str:
    # leg:ok - every verdict table here is ONE leg on ONE path (EURUSD or GBPUSD against Starik's set on the same symbol); no pooled number is printed, the per-leg reading IS the table
    import provenance
    from verdict_table import render
    L = [provenance.stamp(profile="T-674: Starik 20171103 '_live' sets (T-672 documents) against our T215 champions EURUSD 6942bdb4 / GBPUSD 3152a453, "
                                  "static twin and with the card's schedule; deposit 1e6, no stop-out, swap and commission in closed profit",
                          units={"money": "USD of each set's own lots - absolute numbers do NOT compare across sets, income/floor does"},
                          window="the eight T-672 paths, 2010-01..2026-07",
                          source="logs/t672/*_curve.json.gz (Starik, scripts/t672_starik.py) and logs/t674/*.json.gz (scripts/t674_champions.py --run-all)"),
         "FLOOR = |price-only worst floating| of the leg (both sides joint). Starik: the exact joint hourly price minimum of his tick run; ours: the sum of the",
         "two sides' hourly price minima of the fast route - a bound never shallower than the exact one, so the yardstick leans AGAINST our arms. Accrued",
         "swap of open baskets is NOT in either floor; it IS in every closed profit. A path whose last basket is alive has no floor yet (depth reached).",
         ""]
    for label, sym, runs in PATHS:
        need = [starik_path(sym, r) for r in runs] + [out_path(sym, r, a) for r in runs for a in ARMS]
        missing = [p for p in need if not os.path.exists(os.path.join(ROOT, p))]
        if missing:
            L.append("%s: NOT YET RUN (%s)" % (label, ", ".join(missing)))
            L.append("")
            continue
        rows, notes = [], []
        st = [load(starik_path(sym, r)) for r in runs]
        m, e, x = path_metrics(st, True)
        rows.append(("control", m, e))
        notes.append("  Starik:   closed %+.0f, alive at end %d (first %s, %+.0f), at cap %d of %d, seam %d, worst %+.0f" % (
            x["closed"], x["alive"], x["alive_first"], x["alive_float"], x["at_cap"], m["cycles"], x["seam_n"], x["worst"]))
        tapes = []
        for arm in ARMS:
            ours = [load(out_path(sym, r, arm)) for r in runs]
            tapes += ["%s/%s %s vs %s" % (r, arm, o["ticks"], s.get("ticks")) for r, o, s in zip(runs, ours, st) if o["ticks"] != s.get("ticks")]
            m, e, x = path_metrics(ours, False)
            rows.append((arm, m, e))
            notes.append("  %-9s closed %+.0f, alive at end %d (first %s, %+.0f), at cap %d (cap %d) of %d, seam %d, worst %+.0f" % (
                arm + ":", x["closed"], x["alive"], x["alive_first"], x["alive_float"], x["at_cap"], x["cap"], m["cycles"], x["seam_n"], x["worst"]))
        from python_bridge.catalog import cardfile
        insample = RUNS[sym][runs[-1]][1] > "2022-06-01"      # the champions' campaign window is 2022-06-01..2026-07-15 (the card's test_runs)
        L.append(render(rows, date_to=RUNS[sym][runs[-1]][1], deposit=DEPOSIT, title="%s  %s %s..%s  (control = Starik)%s" % (
            label, sym, RUNS[sym][runs[0]][0], RUNS[sym][runs[-1]][1],
            "  IN-SAMPLE for our champion from 2022-06-01: a reference, not an opponent" if insample else "  out of sample for our champion"),
            cards=[cardfile.read_json(os.path.join(ROOT, CHAMPIONS[sym]))]).rstrip())
        L += notes
        if tapes:
            L.append("  TAPE DIFFERS from Starik's run (ticks ours vs his): " + "; ".join(tapes))
        L.append("")
    return "\n".join(L)


def self_test() -> int:
    cv = {"long": {"hour_epoch": [3600, 7200, 10800], "floating_min": [-1.0, None, -3.0], "floating_close": [-0.5, None, -2.0]},
          "short": {"hour_epoch": [3600, 7200, 10800], "floating_min": [-2.0, -4.0, 0.0], "floating_close": [-1.0, -3.0, 0.0]}}
    jh = joint_hours(cv)
    assert jh == {3600: (-3.0, -1.5), 7200: (-5.0, -3.5), 10800: (-3.0, -2.0)}, jh       # the closed hour carries -1.0 / -0.5
    run1 = {"cycles": [{"open": "2010-01-02T00:00:00", "close": "2010-01-03T00:00:00", "profit": 5.0, "closed": True, "orders": 3},
                       {"open": "2010-05-01T00:00:00", "close": None, "profit": -7.0, "closed": False, "orders": 15}],
            "floating": {"worst_price": -20.0, "hour_min_price": [-1.0, -20.0]}, "max_open_orders": 15}
    run2 = {"cycles": [{"open": "2011-01-02T00:00:00", "close": None, "profit": -2.0, "closed": False, "orders": 4}],
            "floating": {"worst_price": -9.0, "hour_min_price": [-9.0]}, "max_open_orders": 15}
    m, e, x = path_metrics([run1, run2], False)
    assert m["net_profit_liquidation"] == 3.0 and m["equity_max_drawdown"] == -20.0 and m["trades"] == 7 and m["cycles"] == 2, m
    assert x["seam_n"] == 1 and x["alive"] == 1 and x["at_cap"] == 0 and x["closed"] == 5.0, x
    m1, _e, x1 = path_metrics([run1], True)
    assert m1["net_profit_liquidation"] == -2.0 and m1["equity_max_drawdown"] == -20.0 and x1["at_cap"] == 0 and x1["cap"] == 16, (m1, x1)
    assert [p[0] for p in PATHS] == ["EUR10-13", "EUR14-15", "EUR16-19", "EUR19-26", "GBP10-15", "GBP16", "GBP17-19", "GBP19-26"]
    assert all(r in RUNS[s] for _l, s, rs in PATHS for r in rs)

    @dataclasses.dataclass
    class S:
        a: float = 1.0
        b: int = 2
        final_stop_trading: object = None
    assert diff_settings(S(), S(final_stop_trading=5)) == []
    assert diff_settings(S(a=1.0), S(a=1.0 + 1e-15)) == []
    assert diff_settings(S(), S(b=3)) == [("b", 2, 3)]
    n = {"cycles": [{"open_time": "2022-06-01T10:00:00.5", "direction": "buy", "profit": 1.234, "closed": True},
                    {"open_time": "2022-06-02 11:00:00", "direction": "sell", "profit": 2.0, "closed": True}]}
    s = {"cycles": [{"open": "2022-06-02 11:00:00", "dir": -1, "profit": 2.0, "closed": True},
                    {"open": "2022-06-01 10:00:00", "buy": True, "dir": None, "profit": 1.23, "closed": True}]}
    r = compare(n, s)
    assert r["first_diff"] is None and r["n_native"] == 2 and r["closed_native"] == 3.23, r
    s["cycles"][0]["profit"] = 2.5
    r = compare(n, s)
    assert r["first_diff"][0] == 1 and r["closed_set"] == 3.73, r
    assert set_path("EURUSD") == "knowledge/sets_t674/eurusd_6942bdb4.set"
    print("t674 self-test: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--export", action="store_true")
    ap.add_argument("--static", action="store_true")
    ap.add_argument("--native")
    ap.add_argument("--static-twin", action="store_true", help="with --native: schedule off (use_adx_gate False, static_mode True)")
    ap.add_argument("--from", dest="d0")
    ap.add_argument("--to", dest="d1")
    ap.add_argument("--out")
    ap.add_argument("--compare", nargs=2)
    ap.add_argument("--run-all", action="store_true", help="every (symbol, run, arm) of the eight T-672 paths, skipping finished documents")
    ap.add_argument("--only", nargs="+", help="with --run-all: SYM:RUN or SYM:RUN:ARM")
    ap.add_argument("--window", nargs=3, metavar=("SYM", "FROM", "TO"), help="mini-run: both arms on one window, grace 31, history tape")
    ap.add_argument("--build-bars", nargs=3, metavar=("SYM", "FROM", "TO"), help="H1 bars of the history tape from its monthly tick files")
    ap.add_argument("--table", action="store_true")
    ap.add_argument("--write")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.build_bars:
        build_bars(*a.build_bars)
        return 0
    if a.run_all:
        only ={tuple(x.split(":")) for x in a.only} if a.only else None
        run_all(only)
        return 0
    if a.window:
        sym, d0, d1 = a.window
        RUNS[sym]["mini"] = (d0, d1, 31, HIST)
        for arm in ARMS:
            doc = run_arm(sym, "mini", arm)
            out = os.path.join(ROOT, "logs/t674/%s_mini_%s_%s.json.gz" % (sym.lower(), d0, arm))
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with gzip.open(out, "wt", encoding="utf-8") as f:
                json.dump(doc, f, default=str)
            cl = [c for c in doc["cycles"] if c["closed"]]
            al = [c for c in doc["cycles"] if not c["closed"]]
            print("[t674 mini] %s %s..%s %s: ticks %s, cycles %d closed %+.2f, alive at end %d %s, deepest basket %s orders (cap %s), worst price bound %+.2f at %s, %s s" % (
                sym, d0, d1, arm, doc["ticks"], len(doc["cycles"]), sum(c["profit"] for c in cl), len(al),
                ["%s %+d %s orders %+.2f" % (c["open"], c["dir"], c["orders"], c["profit"]) for c in al],
                max((c["orders"] or 0 for c in doc["cycles"]), default=0), doc["max_open_orders"], doc["floating"]["worst_price"],
                doc["floating"]["worst_price_t"], doc["seconds"]), flush=True)
        return 0
    if a.table:
        txt = table()
        print(txt)
        if a.write:
            with io.open(os.path.join(ROOT, a.write), "w", encoding="utf-8") as f:
                f.write(txt + "\n")
        return 0
    if a.export:
        for sym in CHAMPIONS:
            print("exported", export(sym))
        return 0
    if a.static:
        bad = 0
        for sym in CHAMPIONS:
            r = static_check(sym)
            print("%s %s: trade_buy %s trade_sell %s" % (sym, set_path(sym), r["trade_buy"], r["trade_sell"]))
            for side in ("buy", "sell"):
                print("  %s: %s" % (side, "identical EngineSettings (final_stop_trading aside)" if not r[side] else
                                    "; ".join("%s card=%r set=%r" % d for d in r[side])))
                bad += len(r[side])
        return 1 if bad else 0
    if a.native:
        native(a.native, a.d0, a.d1, a.out, static=a.static_twin)
        return 0
    if a.compare:
        docs = []
        for p in a.compare:
            with gzip.open(os.path.join(ROOT, p), "rt", encoding="utf-8") as f:
                docs.append(json.load(f))
        print(json.dumps(compare(*docs), ensure_ascii=False, default=str))
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
