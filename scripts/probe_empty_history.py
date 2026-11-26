# -*- coding: utf-8 -*-
"""T-507 pre-deploy probe: what does a REAL terminal answer for an EMPTY history window and an empty book? (read-only, no orders)

WHY. The patch of the cloud run dw-04 (docs/cloud/out/dw-04-fix-live-tail) reads a None from history_deals_get / history_orders_get /
positions_get / orders_get as "the book is unreadable" (ambiguous -> freeze), not as "empty". The MetaTrader5 documentation says None means an
error; nothing in this repo proves that a window with no deals answers an EMPTY tuple and not None. If a real terminal answers None for
"nothing", the patch would freeze every startup with an unresolved intent over an empty window - the safe side, but a nuisance.

    python -X utf8 scripts/probe_empty_history.py --terminal C:\\MT5Live\\terminal64.exe          # one JSON line per call group
    python -X utf8 scripts/probe_empty_history.py --terminal "C:\\Program Files\\MetaTrader 5 Alfa-Forex\\terminal64.exe"
    python -X utf8 scripts/probe_empty_history.py --self-test

The terminal must already be running (initialize(path=..., portable=True) attaches); run it with the bots PAUSED or at least from a child
process with a hard timeout - the watchdog's link probe attaches the same way every half hour.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time


def describe(value) -> dict:
    """{'kind': 'None'|'tuple'|..., 'len': n or None} - what a call returned, without keeping the data."""
    if value is None:
        return {"kind": "None", "len": None}
    try:
        return {"kind": type(value).__name__, "len": len(value)}
    except TypeError:
        return {"kind": type(value).__name__, "len": None}


def probe(mt5, path: str, portable: bool = True, init_timeout_ms: int = 15000, symbol: str = "") -> dict:
    out = {"path": path, "ts": time.time(), "initialized": False, "calls": {}}
    ok = mt5.initialize(path=path, timeout=init_timeout_ms, portable=portable)
    out["initialized"] = bool(ok)
    if not ok:
        out["error"] = repr(mt5.last_error())
        return out
    try:
        a, b = dt.datetime(2000, 1, 1), dt.datetime(2000, 1, 2)
        calls = {
            "history_deals_get(2000-01-01, 2000-01-02)": lambda: mt5.history_deals_get(a, b),
            "history_orders_get(2000-01-01, 2000-01-02)": lambda: mt5.history_orders_get(a, b),
            "history_deals_get(position=1)": lambda: mt5.history_deals_get(position=1),
            "positions_get(symbol='NOSUCHSYM')": lambda: mt5.positions_get(symbol="NOSUCHSYM"),
            "orders_get(symbol='NOSUCHSYM')": lambda: mt5.orders_get(symbol="NOSUCHSYM"),
        }
        if symbol:                                  # a KNOWN symbol the caller says holds nothing: what a flat bot asks every poll
            calls["positions_get(symbol=%r) known idle" % symbol] = lambda: mt5.positions_get(symbol=symbol)
            calls["orders_get(symbol=%r) known idle" % symbol] = lambda: mt5.orders_get(symbol=symbol)
        for name, fn in calls.items():
            res = fn()
            d = describe(res)
            d["last_error"] = repr(mt5.last_error())
            out["calls"][name] = d
    finally:
        mt5.shutdown()
    return out


class _FakeMT5:
    """Just enough of the MetaTrader5 module for the self-test."""
    def __init__(self, none_calls=()):
        self.none_calls, self.inited = set(none_calls), False

    def initialize(self, path=None, timeout=None, portable=None):
        self.inited = path != "bad"
        return self.inited

    def last_error(self):
        return (1, "Success")

    def shutdown(self):
        self.inited = False

    def _ans(self, name):
        return None if name in self.none_calls else ()

    def history_deals_get(self, *a, **k):
        return self._ans("deals")

    def history_orders_get(self, *a, **k):
        return self._ans("orders")

    def positions_get(self, *a, **k):
        return self._ans("positions")

    def orders_get(self, *a, **k):
        return self._ans("pending")


def self_test() -> int:
    assert describe(None) == {"kind": "None", "len": None} and describe(()) == {"kind": "tuple", "len": 0} and describe((1, 2))["len"] == 2
    r = probe(_FakeMT5(), "ok")
    assert r["initialized"] and len(r["calls"]) == 5 and all(c["kind"] == "tuple" and c["len"] == 0 for c in r["calls"].values())
    r = probe(_FakeMT5(none_calls=("deals", "positions")), "ok")
    kinds = {k.split("(")[0] + ("/pos" if "position=" in k else ""): v["kind"] for k, v in r["calls"].items()}
    assert kinds["history_deals_get"] == "None" and kinds["history_orders_get"] == "tuple" and kinds["positions_get"] == "None" and kinds["orders_get"] == "tuple", kinds
    r = probe(_FakeMT5(), "ok", symbol="AUDCAD")
    assert len(r["calls"]) == 7 and all(v["kind"] == "tuple" for k, v in r["calls"].items() if "known idle" in k)
    bad = probe(_FakeMT5(), "bad")
    assert bad["initialized"] is False and "error" in bad and bad["calls"] == {}
    print("probe_empty_history self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--terminal", help="path of the running terminal64.exe")
    ap.add_argument("--not-portable", action="store_true")
    ap.add_argument("--symbol", default="", help="a known symbol with no positions or orders (e.g. the symbol of a flat bot)")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if not a.terminal:
        ap.error("--terminal is required")
    try:
        import MetaTrader5 as mt5
    except Exception as e:                                         # noqa: BLE001
        print(json.dumps({"path": a.terminal, "initialized": False, "error": "import MetaTrader5 failed: %s" % e}, ensure_ascii=True))
        return 0
    print(json.dumps(probe(mt5, a.terminal, portable=not a.not_portable, symbol=a.symbol), ensure_ascii=True), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
