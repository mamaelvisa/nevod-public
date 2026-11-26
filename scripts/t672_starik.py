# -*- coding: utf-8 -*-
"""T-672: STARIK'S 20171103 SETS THROUGH OUR ENGINE, AGAINST HIS LIVE MONITOR.

WHY (docs/tasks.yaml T-672, digest docs/reports/TLAP_2026_digest.md). The forum author Starik runs the Setka v1.43 sets dated
20171103 (EURUSD, GBPUSD; lot 0.01, no stop) on a live BrokerW account since 26.09.2019 and published yearly profit per pair,
basket counts and the worst drawdown. It is the only candidate in reach chosen NOT by us and then traded live for six years.

SETS. The original archive of the topic's first post (attachment id 89087, '[EA] - Setka v1.43 - 20171103 - eurusd+gbpusd -
мульт 1.4+ - Роботест.rar'), the two .set files copied verbatim to knowledge/sets_t672/starik_20171103_<sym>.set. The '_live'
variants change exactly two inputs, both named by the author for the monitor: FinalGridDate (2020-12-30 in the file, which would
stop new baskets) set to 2100, and CloseAllOrders_ByDrawdownMoney (14000 / 15000 in the file) set to 0 - the monitor runs
'without stops' (post 19136). Everything else is the file.

RUN. The full-feature path of scripts/verify_set.py (set_converter strict, both sides' own settings, candle filter from ticks,
account guards, swap and commission of our spec), USD-quoted symbols only (no conversion feed needed), deposit 1e6 and no
stop-out, so the path is unconstrained and its worst floating is the capital the set needed. FinalGridDate = date_to (no new
first orders past it), the tape runs on for --grace-days so open baskets can close. Output: one JSON per run with every cycle
(side, open and close time, profit, orders) and the hourly floating curve of the open cycles (sampled on the hour), read by --report.

    python -X utf8 scripts/t672_starik.py --run knowledge/sets_t672/starik_20171103_eurusd_live.set --symbol EURUSD \
        --from 2019-09-26 --to 2022-06-01 --grace-days 0 --cache-dir D:/Nevod_tick_cache_duka_hist --out logs/t672/eurusd_a.json.gz
    python -X utf8 scripts/t672_starik.py --report logs/t672/eurusd_a.json.gz [...]
    python -X utf8 scripts/t672_starik.py --self-test
"""
# table:ok - per-year comparison against an external monitor, not a lever verdict table
from __future__ import annotations

import argparse
import gzip
import io
import json
import os
import sys
import time
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

#: the monitor's published yearly profit per pair (posts 19630, 19714 as carded in logs/tlap/cards; 2019 = from 26.09)
MONITOR = {"EURUSD": {2019: 747, 2020: 13638, 2021: 6335, 2022: 16359, 2023: 9621, 2024: 6925, 2025: 11334},
           "GBPUSD": {2019: 3347, 2020: 22507, 2021: 9772, 2022: 19983, 2023: 9602, 2024: 9235, 2025: 9603}}
#: the monitor's basket counts over its first six years (docs/tasks.yaml T-672 why)
MONITOR_WINDOW = ("2019-09-26", "2025-09-25")
MONITOR_COUNTS = {"EURUSD": "5389 baskets, 5 reaching 16", "GBPUSD": "8526 baskets, 6 reaching 16"}


def _cycle_row(c) -> dict:
    """The fields a cycle result carries at runtime, read by name with fallbacks (lab mode does not open the engine source)."""
    def g(*names):
        for n in names:
            if hasattr(c, n):
                v = getattr(c, n)
                return v() if callable(v) else v
        return None
    def ts(v):
        return None if v is None else str(v)[:19]
    orders = g("levels", "orders_count", "n_orders", "max_orders", "orders")     # runtime field: 'levels' (probe 09.11)
    if orders is not None and hasattr(orders, "__len__"):
        orders = len(orders)
    d = g("direction")
    buy = bool(g("is_buy")) if d is None else str(d).lower() in ("buy", "long", "1", "direction.buy", "direction.long")
    return {"buy": buy, "dir": None if d is None else str(d), "lifetime_h": g("lifetime_hours"), "reason": None if g("close_reason") is None else str(g("close_reason")), "open": ts(g("open_time", "start_time", "opened_at")), "close": ts(g("close_time", "end_time", "closed_at")),
            "profit": float(g("profit") or 0.0), "closed": bool(g("closed")), "orders": orders}


class JointFloat:
    """Exact joint floating of the two engines, hour by hour, without storing the per-tick curve.

    The engine appends one point per tick to engine.floating_pnl_curve (price floating of the open orders, USD, written before
    that tick's fills; core-digger 09.11: tick_core.py:562, :678-685, :3722, :4110, both sides on identical ticks, short first).
    Installed in place of that buffer, each side's append is paired by time; the joint value is price floating, and with
    swap+commission accrued on open orders (engine._accrued_open_costs(t), booked by the engine only at cycle close) it is
    equity minus balance. Kept: the global worst of both, and per hour the minimum and the last value."""

    def __init__(self):
        self.pend = {}            # side -> (t, price, acc) waiting for the other side's point of the same tick
        self.worst = [0.0, None]  # price floating
        self.worst_eq = [0.0, None]
        self.hours = {}           # hour (int, epoch hours) -> [min_price, min_eq, last_price, last_eq]
        self.unpaired = 0
        self.points = 0

    def side(self, eng, name):
        jf = self

        class _Buf:
            def append(self, t, v):
                acc = float(eng._accrued_open_costs(t)) if v != 0.0 else 0.0
                jf._put(name, t, float(v), acc)
        return _Buf()

    def _put(self, name, t, v, acc):
        other = "L" if name == "S" else "S"
        p = self.pend.pop(other, None)
        if p is None or p[0] != t:
            if p is not None:
                self.unpaired += 1
            self.pend[name] = (t, v, acc)
            return
        price, eq = v + p[1], v + acc + p[1] + p[2]
        self.points += 1
        if price < self.worst[0]:
            self.worst = [price, t]
        if eq < self.worst_eq[0]:
            self.worst_eq = [eq, t]
        h = int(t.astype("datetime64[h]").astype("int64")) if hasattr(t, "astype") else int(t // 3600)
        r = self.hours.get(h)
        if r is None:
            self.hours[h] = [price, eq, price, eq]
        else:
            r[0] = min(r[0], price)
            r[1] = min(r[1], eq)
            r[2], r[3] = price, eq

    def summary(self) -> dict:
        hs = sorted(self.hours)
        return {"worst_price": round(self.worst[0], 2), "worst_price_t": str(self.worst[1])[:19],
                "worst_equity": round(self.worst_eq[0], 2), "worst_equity_t": str(self.worst_eq[1])[:19],
                "points": self.points, "unpaired": self.unpaired,
                "hours": hs, "hour_min_price": [round(self.hours[h][0], 2) for h in hs],
                "hour_min_equity": [round(self.hours[h][1], 2) for h in hs],
                "hour_close_equity": [round(self.hours[h][3], 2) for h in hs]}


def run(set_path: str, symbol: str, d0: str, d1: str, grace: int, out: str, probe: bool = False, curve: bool = True) -> dict:
    import numpy as np
    import pandas as pd
    from python_bridge import symbol_spec, tick_cache
    from python_bridge.engine.fills import ExecutionDelayModel
    from python_bridge.engine.tick_core import GateTimers, TickGridEngine, run_interleaved
    from python_bridge.set_converter import convert_file

    date_from, date_to = datetime.fromisoformat(d0), datetime.fromisoformat(d1)
    conv = convert_file(set_path, strict=True)
    final = np.datetime64(date_to.isoformat())
    conv.short_settings.final_stop_trading = final
    conv.long_settings.final_stop_trading = final
    spec = symbol_spec.load(symbol)
    assert spec.currency_profit == "USD", "T-672 driver handles USD-quoted symbols only"
    pip = tick_cache.load_pip_size(symbol)
    # require_cache: never fall through to the MT5 feed (09.11: a window end past the glued file sent the run to <MT5_TESTER_HOME>)
    ticks = tick_cache.load_or_fetch(symbol, date_from, date_to + timedelta(days=grace), require_cache=True)
    bars = None
    if conv.short_settings.candles_for_open_first_order:
        m = conv.candle_filter_tf_minutes
        bt = ticks["time"].dt.floor("%dmin" % m)
        agg = ticks.groupby(bt)["bid"].agg(["first", "max", "min", "last"])
        bars = pd.DataFrame({"time": agg.index.values, "open": agg["first"].to_numpy(), "high": agg["max"].to_numpy(),
                             "low": agg["min"].to_numpy(), "close": agg["last"].to_numpy()})
    gates = GateTimers()

    def make(is_buy):
        s = conv.long_settings if is_buy else conv.short_settings
        if not (conv.trade_buy if is_buy else conv.trade_sell):
            s.open_first_order = False
            s.open_positions = False
        return TickGridEngine(s, pip_size=pip, contract_size=spec.usd_per_unit_per_lot, is_buy=is_buy,
                              delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1), account_leverage=500,
                              swap_settings=spec.swap_settings(), commission_settings=spec.commission_settings(),
                              shared_gates=gates, first_order_bars=bars, margin_hedged=spec.margin_hedged or None,
                              trade_closed_windows=symbol_spec.trade_closed_windows(spec))
    se, le = make(False), make(True)
    jf = None
    if curve:
        jf = JointFloat()
        se.floating_pnl_curve = jf.side(se, "S")
        le.floating_pnl_curve = jf.side(le, "L")
    t0 = time.time()
    sc, lc = run_interleaved(se, le, ticks, account_guards=conv.guards, deposit=1e6, stop_out_level_percent=None)
    cyc = sc + lc
    if not curve and probe:      # reference for the mini-run: the engine's own buffers, price floating only
        f = se.floating_pnl_curve.values + le.floating_pnl_curve.values
        print("reference worst price floating (engine buffers): %.2f at %s" % (float(f.min()), se.floating_pnl_curve.times[int(f.argmin())]))
    if probe:
        c = cyc[0]
        print("cycle fields:", sorted(k for k in dir(c) if not k.startswith("_")))
        print("first rows:", [_cycle_row(x) for x in cyc[:3]])
    res = {"set": set_path, "symbol": symbol, "from": d0, "to": d1, "grace_days": grace, "ticks": int(len(ticks)),
           "seconds": round(time.time() - t0), "version": conv.version, "cycles": [_cycle_row(c) for c in cyc],
           "floating": jf.summary() if jf else None}
    from python_bridge.loadtest.supervisor_worker import emit_cost_stats
    emit_cost_stats(res, symbol, date_from, date_to)     # passive counter; writes only when NEVOD_COST_STATS names a path
    if jf:
        s = res["floating"]
        print("[t672] worst floating: price %.2f at %s, with accrued swap+commission %.2f at %s; paired ticks %d, unpaired %d" % (
            s["worst_price"], s["worst_price_t"], s["worst_equity"], s["worst_equity_t"], s["points"], s["unpaired"]), flush=True)
    if out:
        os.makedirs(os.path.dirname(os.path.join(ROOT, out)), exist_ok=True)
        with gzip.open(os.path.join(ROOT, out), "wt", encoding="utf-8") as f:
            json.dump(res, f)
    cl = [c for c in res["cycles"] if c["closed"]]
    print("[t672] %s %s..%s: ticks %d, cycles %d closed %d, closed profit %+.0f, %d s" % (
        symbol, d0, d1, res["ticks"], len(res["cycles"]), len(cl), sum(c["profit"] for c in cl), res["seconds"]), flush=True)
    return res


def by_year(res_list: list) -> dict:
    """{year: {'profit', 'cycles', 'deep'(orders >= 16), 'max_orders'}} over closed cycles, by close year."""
    out = {}
    for res in res_list:
        for c in res["cycles"]:
            if not c["closed"] or not c["close"]:
                continue
            y = int(c["close"][:4])
            r = out.setdefault(y, {"profit": 0.0, "cycles": 0, "deep": 0, "max_orders": 0})
            r["profit"] += c["profit"]
            r["cycles"] += 1
            o = c["orders"] or 0
            r["deep"] += int(o >= 16)
            r["max_orders"] = max(r["max_orders"], o)
    return out


def report(paths: list) -> str:
    res = []
    for p in paths:
        with gzip.open(os.path.join(ROOT, p), "rt", encoding="utf-8") as f:
            res.append(json.load(f))
    sym = res[0]["symbol"]
    Y = by_year(res)
    import provenance
    L = [provenance.stamp(profile="Starik 20171103 set %s, deposit 1e6, no stop-out, our tick engine" % os.path.basename(res[0]["set"]),
                          units={"money": "USD of the set's fixed lots", "ticks": sum(r["ticks"] for r in res)},
                          window=", ".join("%s..%s +%d days" % (r["from"], r["to"], r["grace_days"]) for r in res),
                          source="Dukascopy ticks via scripts/t672_starik.py --run"),
         "T-672 %s: engine (set %s) against the monitor, closed profit by close year; runs %s" % (
        sym, os.path.basename(res[0]["set"]), ", ".join("%s..%s" % (r["from"], r["to"]) for r in res)),
         "%-5s | %9s %9s %7s | %7s %5s %4s" % ("year", "engine", "monitor", "ratio", "cycles", "16+", "max")]
    for y in sorted(Y):
        m = MONITOR.get(sym, {}).get(y) if res[0]["from"] >= MONITOR_WINDOW[0] else None  # a run before the monitor window has no comparable year (reader 11.11)
        r = Y[y]
        L.append("%-5d | %+9.0f %9s %7s | %7d %5d %4d" % (y, r["profit"], "-" if m is None else "%d" % m,
                                                       "-" if not m else "%.2f" % (r["profit"] / m), r["cycles"], r["deep"], r["max_orders"]))
    mon = MONITOR.get(sym, {})
    full = [y for y in range(2020, 2026) if y in Y and y in mon]
    if full:
        e, m = sum(Y[y]["profit"] for y in full), sum(mon[y] for y in full)
        hit = sum(abs(Y[y]["profit"] / mon[y] - 1) <= 0.30 for y in full)
        L.append("full years %d..%d: engine %+.0f, monitor %d, ratio %.3f; years within +-30%%: %d of %d" % (
            full[0], full[-1], e, m, e / m, hit, len(full)))
    w0, w1 = MONITOR_WINDOW
    cyc = [c for r in res for c in r["cycles"] if c["closed"] and c["close"] and w0 <= c["close"][:10] <= w1]
    L.append("monitor window %s..%s (by close date): baskets %d, reaching 16 orders %d, closed profit %+.0f; monitor: %s" % (
        w0, w1, len(cyc), sum((c["orders"] or 0) >= 16 for c in cyc), sum(c["profit"] for c in cyc), MONITOR_COUNTS.get(sym, "-")))
    for r in res:
        op = [c for c in r["cycles"] if not c["closed"]]
        if op:
            L.append("run %s..%s left %d basket(s) open at the tape end (not counted): %s" % (
                r["from"], r["to"], len(op), ", ".join("%s %s orders" % (c["open"], c["orders"]) for c in op)))
    fl = [r.get("floating") for r in res]
    if all(fl):
        L.append("worst joint floating (equity minus balance: price + accrued swap and commission), per run: " + "; ".join(
            "%s..%s %+.0f at %s (price only %+.0f)" % (r["from"], r["to"], f["worst_equity"], f["worst_equity_t"], f["worst_price"])
            for r, f in zip(res, fl)))
        yw = {}
        for f in fl:
            for h, v in zip(f["hours"], f["hour_min_equity"]):
                y = (datetime(1970, 1, 1) + timedelta(hours=h)).year
                yw[y] = min(yw.get(y, 0.0), v)
        L.append("worst floating by calendar year: " + ", ".join("%d %+.0f" % (y, yw[y]) for y in sorted(yw)))
        floor = -min(f["worst_equity"] for f in fl)
        if full and floor > 0:
            e = sum(Y[y]["profit"] for y in full)
            L.append("income per floor a year, full years %d..%d: %.0f a year / floor %.0f = %.3f (one path, start 2019-09-26; the floor is the run's"
                     " own worst, the seam at %s restarts flat)" % (full[0], full[-1], e / len(full), floor, e / len(full) / floor,
                                                                   ", ".join(r["from"] for r in res[1:]) or "-"))
    return "\n".join(L)


def path_row(label: str, res: list) -> dict:
    """One historical path (one or more consecutive runs of one symbol) as one summary row.

    years = the span in which new baskets may open (from..to of each run, summed; closures in the grace tail are counted
    in profit, so a short path's yearly figure is a few percent high); closed = closed baskets only; with_open = closed plus
    the floating of the baskets alive at the tape end (a mark, not a realised result - their later fate is unknown);
    worst = the deepest joint floating over the runs, and price = the price-only worst AT ITS OWN instant (it may differ);
    a seam restarts flat, so on a multi-run path the worst may understate a continuous one, and the baskets alive at a seam
    are reported apart from the baskets alive at the tape end (reader of 11.11)."""
    yrs = sum((datetime.strptime(r["to"], "%Y-%m-%d") - datetime.strptime(r["from"], "%Y-%m-%d")).days / 365.25 for r in res)
    cyc = [c for r in res for c in r["cycles"]]
    closed = [c for c in cyc if c["closed"]]
    op = [c for c in res[-1]["cycles"] if not c["closed"]]
    seam = [c for r in res[:-1] for c in r["cycles"] if not c["closed"]]
    fl = [r["floating"] for r in res]
    w = min(fl, key=lambda f: f["worst_equity"])
    wp = min(fl, key=lambda f: f["worst_price"])
    profit = sum(c["profit"] for c in closed)
    of = sum(c["profit"] for c in op)
    return {"label": label, "symbol": res[0]["symbol"], "span": "%s..%s" % (res[0]["from"], res[-1]["to"]), "years": yrs,
            "baskets": len(cyc), "deep": sum((c["orders"] or 0) >= 16 for c in cyc), "profit": profit, "per_year": profit / yrs,
            "with_open": profit + of, "with_open_year": (profit + of) / yrs,
            "worst": w["worst_equity"], "worst_t": w["worst_equity_t"][:10], "worst_price": wp["worst_price"],
            "worst_price_t": wp["worst_price_t"][:10], "open_n": len(op), "open_first": min((c["open"] for c in op), default="-")[:10],
            "open_float": of, "seam_n": len(seam), "seam_float": sum(c["profit"] for c in seam), "seams": len(res) - 1}


def paths_table(rows: list) -> str:
    import provenance
    L = [provenance.stamp(profile="Starik 20171103 '_live' sets EURUSD/GBPUSD, deposit 1e6, no stop-out, our tick engine",
                          units={"money": "USD of the set's fixed lots"}, window="per path, 2010-01..2026-07",
                          source="logs/t672/*_curve.json.gz (Dukascopy ticks, scripts/t672_starik.py --run)"),
         "T-672 Starik 20171103 '_live' sets, every historical path from a flat start. closed = closed baskets only; with open ="
         " closed plus the floating of baskets alive at the tape end (a mark at the last tick); worst = joint floating (price + accrued"
         " swap and commission); price = price-only worst at its own date; open = alive at the tape end; seam = left at a seam",
         "%-9s %-22s %5s | %7s %4s | %9s %8s | %9s %8s | %9s %-10s | %9s %-10s | %4s %-10s %9s | %4s %6s" % (
             "path", "span", "yrs", "baskets", "16+", "closed", "per yr", "with open", "per yr", "worst", "on",
             "price", "on", "open", "opened", "open now", "seam", "money")]
    for r in rows:
        L.append("%-9s %-22s %5.2f | %7d %4d | %+9.0f %+8.0f | %+9.0f %+8.0f | %+9.0f %-10s | %+9.0f %-10s | %4d %-10s %+9.0f | %4d %+6.0f" % (
            r["label"], r["span"], r["years"], r["baskets"], r["deep"], r["profit"], r["per_year"], r["with_open"],
            r["with_open_year"], r["worst"], r["worst_t"], r["worst_price"], r["worst_price_t"], r["open_n"], r["open_first"],
            r["open_float"], r["seam_n"], r["seam_float"]))
    s = [r["label"] for r in rows if r["seams"]]
    if s:
        L.append("paths with a seam (a later run restarts flat, so the worst may understate a continuous path): " + ", ".join(s))
    L.append("a path that ends with a basket alive has no floor yet: its worst is the depth reached by the tape end")
    return "\n".join(L)


def self_test() -> int:
    fake = lambda f0, t0, cyc, we: {"symbol": "EURUSD", "from": f0, "to": t0, "cycles": cyc,
                                    "floating": {"worst_equity": we, "worst_equity_t": t0 + "T00:00:00", "worst_price": we / 2, "worst_price_t": f0 + "T00:00:00"}}
    a = fake("2010-01-01", "2012-01-01", [{"closed": True, "profit": 100.0, "orders": 16, "open": "2010-02-01T00:00:00"},
                                          {"closed": False, "profit": -50.0, "orders": 9, "open": "2011-05-01T00:00:00"}], -70.0)
    b = fake("2012-01-01", "2013-01-01", [{"closed": True, "profit": 20.0, "orders": 3, "open": "2012-02-01T00:00:00"}], -90.0)
    pr = path_row("x", [a, b])
    assert pr["baskets"] == 3 and pr["deep"] == 1 and pr["profit"] == 120.0 and abs(pr["years"] - 3.0) < 0.01, pr
    assert pr["worst"] == -90.0 and pr["worst_t"] == "2013-01-01" and pr["worst_price"] == -45.0, pr
    assert pr["open_n"] == 0 and pr["seam_n"] == 1 and pr["seam_float"] == -50.0 and pr["with_open"] == 120.0, pr
    pr2 = path_row("y", [a])
    assert pr2["open_n"] == 1 and pr2["open_first"] == "2011-05-01" and pr2["with_open"] == 50.0 and pr2["seam_n"] == 0, pr2
    assert pr["seams"] == 1 and "seam" in paths_table([pr, pr2]), pr
    class C:
        def __init__(self, buy, o, c, p, n):
            self.is_buy, self.open_time, self.close_time, self.profit, self.closed, self.orders_count = buy, o, c, p, True, n
    rows = [_cycle_row(C(True, "2020-01-02 00:00:00", "2020-01-03 00:00:00", 10.0, 1)),
            _cycle_row(C(False, "2020-12-30 00:00:00", "2021-01-04 00:00:00", 30.0, 16))]
    assert rows[0]["buy"] and rows[1]["orders"] == 16 and rows[1]["close"].startswith("2021"), rows
    Y = by_year([{"cycles": rows}])
    assert Y[2020]["profit"] == 10.0 and Y[2021]["deep"] == 1 and Y[2021]["max_orders"] == 16, Y
    assert MONITOR["EURUSD"][2020] + MONITOR["GBPUSD"][2020] == 36145
    print("t672 self-test: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run")
    ap.add_argument("--symbol", default="EURUSD")
    ap.add_argument("--from", dest="d0")
    ap.add_argument("--to", dest="d1")
    ap.add_argument("--grace-days", type=int, default=60)
    ap.add_argument("--cache-dir", help="NEVOD_TICK_CACHE_DIR for this run (the glued history window lives there)")
    ap.add_argument("--out")
    ap.add_argument("--probe", action="store_true", help="print the cycle fields (mini-run)")
    ap.add_argument("--no-curve", action="store_true", help="keep the engine buffers (mini-run reference for the joint curve)")
    ap.add_argument("--report", nargs="+")
    ap.add_argument("--paths", nargs="+", help="label=run1.json.gz[+run2.json.gz] ... -> one summary row per historical path")
    ap.add_argument("--write")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.cache_dir:
        os.environ["NEVOD_TICK_CACHE_DIR"] = a.cache_dir
    if a.run:
        run(a.run, a.symbol, a.d0, a.d1, a.grace_days, a.out, a.probe, curve=not a.no_curve)
        return 0
    if a.report or a.paths:
        if a.paths:
            rows = []
            for spec in a.paths:
                label, files = spec.split("=", 1)
                res = []
                for p in files.split("+"):
                    with gzip.open(os.path.join(ROOT, p), "rt", encoding="utf-8") as f:
                        res.append(json.load(f))
                rows.append(path_row(label, res))
            txt = paths_table(rows)
        else:
            txt = report(a.report)
        print(txt)
        if a.write:
            with io.open(os.path.join(ROOT, a.write), "w", encoding="utf-8") as f:
                f.write(txt + "\n")
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
