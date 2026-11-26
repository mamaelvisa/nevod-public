# -*- coding: utf-8 -*-
"""T-645 (2): READ-ONLY probe of the Robo demo terminal for the five index CFDs - the facts the engine needs before it can run them.

The operator's word in the chat, 04.11.2026 19:57 (time by date): "Читай терминал Робо, давай доведём индексы".

What it does: attaches BY PATH to the already running Robo DEMO terminal (C:\\MT5Live, login 67204755 only - refuses any other account;
it never starts the terminal), and for .US500Cash .USTECHCash .US30Cash .DE40Cash .JP225Cash reads:
  * symbol_info (every field the API gives: swap mode / long / short / rollover3days, margin initial / maintenance / hedged, calc mode,
    contract, tick value / size, digits, volume min / step / max, stops / freeze level, spread, trade mode, ...);
  * order_calc_margin for BUY at ask and SELL at bid, 1.0 lot and the volume minimum;
  * order_calc_profit for a one-point move of 1.0 lot (the money per point);
  * account leverage, margin mode, stop-out levels.
What it never does: no order, no position, no history (no copy_rates / copy_ticks - on this terminal a bar request starts a full history download,
FINDINGS T-578.1). A symbol that is not in Market Watch is selected for the reading and unselected in `finally`; the set of selected symbols is
compared before and after and the difference is reported.
Trade SESSIONS are not exposed by the Python API (no SymbolInfoSessionTrade) - they stay a DEBT of T-645 (a tester probe or an MQL read).

    python -X utf8 scripts/t645_index_probe.py --probe      # -> docs/reports/T645_index_probe.json and .txt
    python -X utf8 scripts/t645_index_probe.py --self-test
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TERMINAL = r"<MT5_LIVE_HOME>\terminal64.exe"
DEMO_LOGIN = 67204755
SYMBOLS = (".US500Cash", ".USTECHCash", ".US30Cash", ".DE40Cash", ".JP225Cash")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T645_index_probe.json")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T645_index_probe.txt")


def terminal_running(path: str = TERMINAL) -> bool:
    try:
        out = subprocess.run(["wmic", "process", "where", "name='terminal64.exe'", "get", "ExecutablePath"],
                             capture_output=True, text=True, timeout=30).stdout
    except Exception:                                                   # noqa: BLE001
        return False
    return path.lower() in out.lower()


def _asdict(obj) -> dict:
    if obj is None:
        return {}
    if hasattr(obj, "_asdict"):
        return {k: v for k, v in obj._asdict().items()}
    return {k: getattr(obj, k) for k in dir(obj) if not k.startswith("_") and not callable(getattr(obj, k))}


def read(mt5) -> dict:
    ai = mt5.account_info()
    acc = _asdict(ai)
    out = {"account": {k: acc.get(k) for k in ("login", "server", "currency", "leverage", "margin_mode", "margin_so_mode", "margin_so_call",
                                                "margin_so_so", "trade_mode")},
           "symbols": {}, "selected_before": [], "selected_after": []}
    out["selected_before"] = sorted(s.name for s in (mt5.symbols_get() or []) if getattr(s, "select", False))
    added = []
    try:
        for sym in SYMBOLS:
            si = mt5.symbol_info(sym)
            if si is None:
                out["symbols"][sym] = {"error": "symbol_info None: %s" % (mt5.last_error(),)}
                continue
            if not si.select:
                if mt5.symbol_select(sym, True):
                    added.append(sym)
                si = mt5.symbol_info(sym)
            row = {"info": _asdict(si)}
            tick = mt5.symbol_info_tick(sym)
            row["tick"] = _asdict(tick)
            ask = float(getattr(tick, "ask", 0) or si.ask or 0)
            bid = float(getattr(tick, "bid", 0) or si.bid or 0)
            vmin = float(si.volume_min)
            calc = {}
            if ask > 0 and bid > 0:
                for vol in (1.0, vmin):
                    calc["margin_buy_%g" % vol] = mt5.order_calc_margin(mt5.ORDER_TYPE_BUY, sym, vol, ask)
                    calc["margin_sell_%g" % vol] = mt5.order_calc_margin(mt5.ORDER_TYPE_SELL, sym, vol, bid)
                pt = float(si.point)
                calc["profit_buy_1lot_1point"] = mt5.order_calc_profit(mt5.ORDER_TYPE_BUY, sym, 1.0, ask, ask + pt)
                calc["profit_buy_1lot_100points"] = mt5.order_calc_profit(mt5.ORDER_TYPE_BUY, sym, 1.0, ask, ask + 100 * pt)
                calc["price_ask"], calc["price_bid"] = ask, bid
                m = calc.get("margin_buy_1")
                if m:
                    notional = float(si.trade_contract_size) * ask
                    calc["implied_margin_rate_of_notional"] = m / notional if notional else None
            else:
                calc["error"] = "no live price (market closed or not subscribed)"
            row["calc"] = calc
            row["last_error"] = str(mt5.last_error())
            out["symbols"][sym] = row
    finally:
        for sym in added:
            mt5.symbol_select(sym, False)
        out["selected_after"] = sorted(s.name for s in (mt5.symbols_get() or []) if getattr(s, "select", False))
        out["added_and_removed"] = added
    return out


KEYS = ("trade_calc_mode", "trade_mode", "trade_contract_size", "digits", "point", "trade_tick_size", "trade_tick_value", "currency_profit",
        "currency_margin", "volume_min", "volume_step", "volume_max", "swap_mode", "swap_long", "swap_short", "swap_rollover3days",
        "margin_initial", "margin_maintenance", "margin_hedged", "margin_hedged_use_leg", "trade_stops_level", "trade_freeze_level", "spread",
        "spread_float", "trade_exemode", "filling_mode", "order_mode", "expiration_mode")
DAYS = {0: "Sunday", 1: "Monday", 2: "Tuesday", 3: "Wednesday", 4: "Thursday", 5: "Friday", 6: "Saturday"}


def render(doc: dict) -> str:
    L = ["ПРОИСХОЖДЕНИЕ: scripts/t645_index_probe.py --probe, %s (time by date of the run); READ-ONLY attach by path to the running Robo demo "
         "terminal %s (login %s); no order, no history request; the operator's word 04.11.2026 19:57." % (doc["read_at"], TERMINAL, doc["account"].get("login")),
         "", "T-645 (2): THE ROBO INDEX CFD TERMS READ FROM THE TERMINAL", "",
         "Account: %s" % json.dumps(doc["account"], ensure_ascii=False), ""]
    for sym, r in doc["symbols"].items():
        L.append("== %s" % sym)
        if "error" in r:
            L.append("  ERROR %s" % r["error"])
            continue
        info = r["info"]
        for k in KEYS:
            if k in info:
                v = info[k]
                if k == "swap_rollover3days":
                    v = "%s (%s)" % (v, DAYS.get(v, "?"))
                L.append("  %-26s %s" % (k, v))
        for k, v in sorted(r["calc"].items()):
            L.append("  calc %-21s %s" % (k, v))
        L.append("")
    L.append("Market Watch: selected before %d, after %d; added for the reading and removed: %s" % (
        len(doc["selected_before"]), len(doc["selected_after"]), doc.get("added_and_removed")))
    L.append("Not readable through the Python API: the trade SESSIONS (DEBT T-645: a tester probe or an MQL read) and the commission "
             "schedule of the account group (DEBT T-645).")
    return "\n".join(L) + "\n"


def probe(mt5=None, running=terminal_running, now=None) -> int:
    if mt5 is None:
        import MetaTrader5 as mt5                                       # noqa: N813
    if not running(TERMINAL):
        print("the Robo terminal is not running: the probe never starts it")
        return 2
    if not mt5.initialize(path=TERMINAL):
        print("cannot attach: %s" % (mt5.last_error(),))
        return 2
    try:
        login = int(getattr(mt5.account_info(), "login", 0) or 0)
        if login != DEMO_LOGIN:
            print("attached account %s is not the Robo demo: nothing read" % login)
            return 3
        doc = read(mt5)
    finally:
        mt5.shutdown()
    doc["read_at"] = (now or dt.datetime.now()).strftime("%Y-%m-%d %H:%M:%S")
    with io.open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1, default=str)
    with io.open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(render(doc))
    print(render(doc))
    return 0


def self_test() -> int:
    fails = []

    def check(c, m):
        if not c:
            fails.append(m)

    class S:
        def __init__(self, name, sel):
            self.name, self.select = name, sel
            self.ask, self.bid = 6000.0, 5999.5
            self.volume_min, self.point, self.trade_contract_size = 0.01, 0.1, 1.0
            self.swap_rollover3days, self.swap_mode = 5, 5

        def _asdict(self):
            return dict(self.__dict__)

    class T:
        ask, bid = 6000.0, 5999.5

        def _asdict(self):
            return {"ask": self.ask, "bid": self.bid}

    class A:
        login, server, currency, leverage = DEMO_LOGIN, "BrokerR-ECN", "USD", 500

        def _asdict(self):
            return {"login": self.login, "leverage": self.leverage}

    class M:
        ORDER_TYPE_BUY, ORDER_TYPE_SELL = 0, 1

        def __init__(self):
            self.sel = {".US500Cash": True}
            self.calls = []

        def account_info(self):
            return A()

        def symbols_get(self):
            return [S(n, v) for n, v in self.sel.items() if v] + [S("EURUSD", True)]

        def symbol_info(self, s):
            return S(s, self.sel.get(s, False))

        def symbol_select(self, s, on):
            self.calls.append(("select", s, on))
            self.sel[s] = on
            return True

        def symbol_info_tick(self, s):
            return T()

        def order_calc_margin(self, t, s, v, p):
            self.calls.append(("margin", s))
            return v * p / 20.0

        def order_calc_profit(self, t, s, v, a, b):
            return (b - a) * v

        def last_error(self):
            return (1, "ok")

        def copy_rates_from_pos(self, *a):
            raise AssertionError("history must never be requested")

        copy_ticks_range = copy_rates_from_pos
        order_send = copy_rates_from_pos

    m = M()
    doc = read(m)
    check(set(doc["symbols"]) == set(SYMBOLS), "all five symbols read")
    check(doc["added_and_removed"] == [s for s in SYMBOLS if s != ".US500Cash"], "only the unselected symbols are added")
    check(all(not m.sel[s] for s in SYMBOLS if s != ".US500Cash"), "every added symbol is unselected again")
    check(m.sel[".US500Cash"], "a symbol already selected stays selected")
    r = doc["symbols"][".US500Cash"]["calc"]
    check(abs(r["margin_buy_1"] - 300.0) < 1e-9 and abs(r["implied_margin_rate_of_notional"] - 0.05) < 1e-12, "margin and its rate of notional")
    check(abs(r["profit_buy_1lot_1point"] - 0.1) < 1e-9, "money per point of 1 lot")
    txt = render(dict(doc, read_at="2026-11-04 20:00:00"))
    check("Friday" in txt and "ПРОИСХОЖДЕНИЕ" in txt.splitlines()[0], "render names the triple day and starts with the provenance")

    class M2(M):
        def account_info(self):
            a = A()
            a.login = 1
            return a

        def initialize(self, path=None):
            return True

        def shutdown(self):
            pass

    check(probe(mt5=M2(), running=lambda p: True) == 3, "a non-demo account is refused")
    check(probe(mt5=M2(), running=lambda p: False) == 2, "a terminal that is not running is never started")
    print("self-test: %d failures" % len(fails))
    for f in fails:
        print("  FAIL", f)
    return 1 if fails else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.probe:
        return probe()
    ap.error("one of --probe, --self-test")


if __name__ == "__main__":
    raise SystemExit(main())
