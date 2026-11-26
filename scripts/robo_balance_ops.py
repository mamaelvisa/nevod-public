# -*- coding: utf-8 -*-
"""READ-ONLY: every non-trading balance operation of the Robo demo account (rebates, bonuses, deposits, corrections) next to the account's
closed volume per month - to see what the broker actually credits 'for activity' (T-497 follow-up).

The operator's word in the chat, 04.11.2026 about 21:00: "У тебя есть доступ ко всей истории торгов терминала робо? ... ребейт за активность
... Можешь проверить?"

Attaches BY PATH to the already running Robo demo terminal (C:\\MT5Live, login 67204755 only; never starts it) and calls history_deals_get
(the account's own deal history from the trade server - NOT price history: no copy_rates / copy_ticks, which on this terminal start a full
download, FINDINGS T-578.1). No order, no selection.

    python -X utf8 scripts/robo_balance_ops.py --read [--since 2026-01-01]   # -> docs/reports/robo_balance_ops.txt / .json
    python -X utf8 scripts/robo_balance_ops.py --self-test
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import os
import subprocess
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TERMINAL = r"<MT5_LIVE_HOME>\terminal64.exe"
DEMO_LOGIN = 67204755
OUT_TXT = os.path.join(ROOT, "docs", "reports", "robo_balance_ops.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "robo_balance_ops.json")
#: MetaTrader 5 deal types (ENUM_DEAL_TYPE) - names for the non-trading ones
DEAL_NAMES = {0: "BUY", 1: "SELL", 2: "BALANCE", 3: "CREDIT", 4: "CHARGE", 5: "CORRECTION", 6: "BONUS", 7: "COMMISSION", 8: "COMMISSION_DAILY",
              9: "COMMISSION_MONTHLY", 10: "COMMISSION_AGENT_DAILY", 11: "COMMISSION_AGENT_MONTHLY", 12: "INTEREST", 13: "BUY_CANCELED",
              14: "SELL_CANCELED", 15: "DIVIDEND", 16: "DIVIDEND_FRANKED", 17: "TAX"}
TRADING = (0, 1)
ENTRY_OUT = (1, 2, 3)        # DEAL_ENTRY_OUT, INOUT, OUT_BY


def terminal_running(path: str = TERMINAL) -> bool:
    try:
        out = subprocess.run(["wmic", "process", "where", "name='terminal64.exe'", "get", "ExecutablePath"],
                             capture_output=True, text=True, timeout=30).stdout
    except Exception:                                                   # noqa: BLE001
        return False
    return path.lower() in out.lower()


def summarize(deals) -> dict:
    ops, months = [], defaultdict(lambda: {"closed_lots": 0.0, "closed_lots_fx_metal": 0.0, "deals_out": 0, "trade_profit": 0.0,
                                           "commission": 0.0, "swap": 0.0, "by_symbol": defaultdict(float)})
    for d in deals:
        t = dt.datetime.utcfromtimestamp(int(d.time))
        if int(d.type) not in TRADING:
            ops.append({"time": t.strftime("%Y-%m-%d %H:%M:%S"), "type": DEAL_NAMES.get(int(d.type), str(d.type)),
                        "profit": float(d.profit), "comment": str(getattr(d, "comment", "") or "")})
            continue
        m = months[t.strftime("%Y-%m")]
        m["commission"] += float(d.commission)
        m["swap"] += float(d.swap)
        m["trade_profit"] += float(d.profit)
        if int(d.entry) in ENTRY_OUT:
            m["deals_out"] += 1
            m["closed_lots"] += float(d.volume)
            sym = str(d.symbol)
            m["by_symbol"][sym] += float(d.volume)
            if not sym.startswith("."):
                m["closed_lots_fx_metal"] += float(d.volume)
    out_months = {}
    for k in sorted(months):
        v = months[k]
        out_months[k] = {kk: (dict(vv) if kk == "by_symbol" else round(vv, 4) if isinstance(vv, float) else vv) for kk, vv in v.items()}
    return {"non_trading": ops, "months": out_months}


def render(doc: dict) -> str:
    L = ["ПРОИСХОЖДЕНИЕ: scripts/robo_balance_ops.py --read, %s (time by date of the run); READ-ONLY history_deals_get from the running Robo demo "
         "terminal (login %s), window %s..%s; no order, no price history; the operator's word 04.11.2026 about 21:00." % (
             doc["read_at"], doc["login"], doc["since"], doc["until"]),
         "", "ROBO DEMO ACCOUNT: NON-TRADING BALANCE OPERATIONS (rebates, bonuses, deposits, corrections)", ""]
    if not doc["non_trading"]:
        L.append("  none in the window")
    for o in doc["non_trading"]:
        L.append("  %s  %-12s %12.2f  %s" % (o["time"], o["type"], o["profit"], o["comment"]))
    L += ["", "CLOSED VOLUME PER MONTH (lots of the deals that close; FX + metals = the rebate base of T-497; indices start with '.')", "",
          "  month     closed lots  FX+metal  deals out   trade profit   commission       swap"]
    for k, v in doc["months"].items():
        L.append("  %s  %11.2f  %8.2f  %9d  %13.2f  %11.2f  %9.2f" % (k, v["closed_lots"], v["closed_lots_fx_metal"], v["deals_out"],
                                                                      v["trade_profit"], v["commission"], v["swap"]))
    L += ["", "Credits by month (BALANCE / BONUS / CREDIT operations that are not deposits - read the comments above):", ""]
    by = defaultdict(float)
    for o in doc["non_trading"]:
        by[o["time"][:7]] += o["profit"]
    for k in sorted(by):
        L.append("  %s  %12.2f" % (k, by[k]))
    return "\n".join(L) + "\n"


def read(mt5=None, running=terminal_running, since=dt.datetime(2020, 1, 1), now=None) -> int:
    if mt5 is None:
        import MetaTrader5 as mt5                                       # noqa: N813
    if not running(TERMINAL):
        print("the Robo terminal is not running: this reader never starts it")
        return 2
    if not mt5.initialize(path=TERMINAL):
        print("cannot attach: %s" % (mt5.last_error(),))
        return 2
    try:
        login = int(getattr(mt5.account_info(), "login", 0) or 0)
        if login != DEMO_LOGIN:
            print("attached account %s is not the Robo demo: nothing read" % login)
            return 3
        until = (now or dt.datetime.now()) + dt.timedelta(days=1)
        deals = mt5.history_deals_get(since, until) or []
    finally:
        mt5.shutdown()
    doc = summarize(deals)
    doc.update({"login": login, "since": since.strftime("%Y-%m-%d"), "until": until.strftime("%Y-%m-%d"),
                "read_at": (now or dt.datetime.now()).strftime("%Y-%m-%d %H:%M:%S"), "deals_total": len(deals)})
    with io.open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    txt = render(doc)
    with io.open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(txt)
    print(txt)
    return 0


def self_test() -> int:
    fails = []

    def check(c, m):
        if not c:
            fails.append(m)

    class D:
        def __init__(self, time, type_, entry=0, volume=0.0, profit=0.0, symbol="", comment="", commission=0.0, swap=0.0):
            self.time, self.type, self.entry, self.volume, self.profit = time, type_, entry, volume, profit
            self.symbol, self.comment, self.commission, self.swap = symbol, comment, commission, swap

    t0 = int(dt.datetime(2026, 8, 3).timestamp())
    t1 = int(dt.datetime(2026, 9, 1, 9, 31, 51).timestamp())
    deals = [D(t0, 2, profit=10000.0, comment="deposit"),
             D(t0 + 60, 0, entry=0, volume=0.1, symbol="EURUSD"), D(t0 + 120, 1, entry=1, volume=0.1, symbol="EURUSD", profit=5.0, commission=-0.2),
             D(t0 + 180, 0, entry=0, volume=0.5, symbol=".US500Cash"), D(t0 + 240, 1, entry=1, volume=0.5, symbol=".US500Cash", profit=-1.0),
             D(t1, 2, profit=1.23, comment="rebate")]
    s = summarize(deals)
    check(len(s["non_trading"]) == 2 and s["non_trading"][1]["comment"] == "rebate", "non-trading operations kept with comments")
    m = s["months"]["2026-08"]
    check(abs(m["closed_lots"] - 0.6) < 1e-9 and abs(m["closed_lots_fx_metal"] - 0.1) < 1e-9 and m["deals_out"] == 2, "closed volume counts OUT deals only, indices apart")
    check(abs(m["trade_profit"] - 4.0) < 1e-9 and abs(m["commission"] + 0.2) < 1e-9, "profit and commission summed")
    txt = render(dict(s, login=DEMO_LOGIN, since="2026-01-01", until="2026-11-05", read_at="2026-11-04 21:00:00", deals_total=6))
    check(txt.splitlines()[0].startswith("ПРОИСХОЖДЕНИЕ") and "rebate" in txt and "2026-09" in txt, "render")

    class M:
        def initialize(self, path=None):
            return True

        def shutdown(self):
            pass

        def account_info(self):
            class A:
                login = 1
            return A()

        def last_error(self):
            return (1, "ok")

        def history_deals_get(self, *a):
            raise AssertionError("must not read a foreign account")

    check(read(mt5=M(), running=lambda p: True) == 3, "a non-demo account is refused before any read")
    check(read(mt5=M(), running=lambda p: False) == 2, "a terminal that is not running is never started")
    print("self-test: %d failures" % len(fails))
    for f in fails:
        print("  FAIL", f)
    return 1 if fails else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--read", action="store_true")
    ap.add_argument("--since", default="2020-01-01")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.read:
        return read(since=dt.datetime.strptime(a.since, "%Y-%m-%d"))
    ap.error("one of --read, --self-test")


if __name__ == "__main__":
    raise SystemExit(main())
