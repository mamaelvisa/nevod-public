# -*- coding: utf-8 -*-
"""T-488: THE BROKER'S OWN TERMS, READ FROM THE DEMO TERMINALS - AND THE ENGINE'S MARGIN RULE CHECKED AGAINST THEM.

WHY. 29.09.2026, asked "how does the bot behave when the broker stops out": the terminals were probed for the first time
and Alfa-Forex's stop-out level is 81%, not the 50% that the engine, the money machine (t268 STOP_OUT_PCT) and every
deposit study had assumed for BOTH brokers; its SYMBOL_MARGIN_HEDGED is a full contract (100000) against half (50000)
at BrokerR, and the engine had no spec for the Alfa symbols at all. Broker terms live in the broker, not in the
repository, and they can change without a commit - so they are read, recorded and compared, never assumed.

WHAT IT READS (only the two DEMO logins of live_pause.DEMO_LOGINS; the real-money cent account is never touched; only
terminals that are ALREADY RUNNING are attached - a probe must not start one; no login, no password: attach by path):
  * account: server, currency, leverage, margin mode (hedging), margin_so_mode / margin_so_call / margin_so_so;
  * per symbol of the account's enabled bots: margin_hedged, contract size, stops_level, freeze level, calc mode;
  * the ENGINE'S HEDGED-MARGIN RULE against the broker's own used margin on the live positions (python_bridge/engine/
    hedged_margin.py: the uncovered volume of the larger side pays the contract, the overlapped volume pays
    margin_hedged per lot): predicted vs account.margin, three readings of margin_hedged and the additive sum. On
    29.09 the rule reproduced both brokers within 0.3%.

    python -X utf8 scripts/mt5_account_probe.py                # read and print
    python -X utf8 scripts/mt5_account_probe.py --record       # ... and write the baseline
    python -X utf8 scripts/mt5_account_probe.py --check        # compare TERMS with the baseline: exit 1 on a change
    python -X utf8 scripts/mt5_account_probe.py --self-test
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

MANIFEST = r"<MT5_LIVE_HOME>\autostart.json"
BASELINE = os.path.join(ROOT, "docs", "reports", "broker_account_probe.json")
DEMO_LOGINS = frozenset({67204755, 2000125748})          # = live_pause.DEMO_LOGINS; duplicated on purpose: no import
#: the terms whose change must be seen; margins and balances move every minute and are not compared
ACCOUNT_TERMS = ("leverage", "margin_so_mode", "margin_so_call", "margin_so_so", "margin_mode", "currency")
SYMBOL_TERMS = ("margin_hedged", "contract_size", "stops_level", "freeze_level", "calc_mode")
RULE_TOLERANCE = 0.015           # the engine's margin rule must reproduce the broker's used margin within 1.5%
MIN_MARGIN = 5.0                 # below this the check says nothing (a couple of tiny positions)


def bots_by_terminal(manifest: str = MANIFEST) -> dict:
    """{login: {"path": terminal exe, "symbols": [...]}} for the ENABLED bots on demo logins."""
    with io.open(manifest, encoding="utf-8-sig") as f:
        m = json.load(f)
    out = {}
    for b in (m.get("bots") if isinstance(m, dict) else m) or []:
        if not (isinstance(b, dict) and b.get("enabled")):
            continue
        with io.open(b["config"], encoding="utf-8-sig") as f:
            cfg = json.load(f)
        login = int(cfg.get("login") or 0)
        if login not in DEMO_LOGINS:
            continue
        d = out.setdefault(login, {"path": cfg.get("terminal_path"), "symbols": []})
        sym = str(cfg.get("symbol") or "")
        if sym and sym not in d["symbols"]:
            d["symbols"].append(sym)
    return out


def terminal_running(path: str) -> bool:
    """A terminal whose exe is this path is already running - a probe must not be the one to start it."""
    try:
        import psutil
    except ImportError:
        return True
    want = os.path.normcase(os.path.abspath(path or ""))
    for p in psutil.process_iter(["exe"]):
        try:
            if os.path.normcase(os.path.abspath(p.info.get("exe") or "")) == want:
                return True
        except (OSError, ValueError):
            continue
    return False


def rule_margin(by_symbol: dict, m1: dict, contract: dict, hedged: dict, x_of=None) -> float:
    """The engine's hedged rule on live positions. by_symbol {sym: (buy_lots, sell_lots)}, m1 {sym: margin of one lot
    one-sided, account currency}, contract/hedged {sym: sizes}; x_of overrides margin_hedged per symbol (a reading)."""
    total = 0.0
    for sym, (bl, sl) in by_symbol.items():
        big, small = max(bl, sl), min(bl, sl)
        x = x_of(contract[sym]) if x_of else hedged[sym]
        total += (big - small) * m1[sym] + small * (x / contract[sym]) * m1[sym]
    return total


def read_account(mt5, login: int, path: str, symbols: list) -> dict:
    """Read one account through an initialised MetaTrader5 module (or a fake one in the self-test)."""
    a = mt5.account_info()
    if a is None:
        raise RuntimeError("account_info пуст: %s" % (mt5.last_error(),))
    if int(a.login) != int(login):
        raise RuntimeError("терминал %s держит счёт %s, ждали %s" % (path, a.login, login))
    acc = {"login": int(a.login), "server": a.server, "currency": a.currency, "leverage": int(a.leverage),
           "margin_so_mode": int(a.margin_so_mode), "margin_so_call": float(a.margin_so_call),
           "margin_so_so": float(a.margin_so_so), "margin_mode": int(a.margin_mode),
           "margin": float(a.margin), "balance": float(a.balance), "symbols": {}}
    for sym in symbols:
        si = mt5.symbol_info(sym)
        if si is None:
            acc["symbols"][sym] = None
            continue
        acc["symbols"][sym] = {"margin_hedged": float(si.margin_hedged), "contract_size": float(si.trade_contract_size),
                               "stops_level": int(si.trade_stops_level), "freeze_level": int(si.trade_freeze_level),
                               "calc_mode": int(si.trade_calc_mode)}
    by, m1, contract, hedged = {}, {}, {}, {}
    for p in mt5.positions_get() or []:
        d = by.setdefault(p.symbol, [0.0, 0.0])
        d[0 if p.type == 0 else 1] += float(p.volume)
    for sym in by:
        si, tick = mt5.symbol_info(sym), mt5.symbol_info_tick(sym)
        if si is None or tick is None:
            continue
        m1[sym] = mt5.order_calc_margin(mt5.ORDER_TYPE_BUY, sym, 1.0, tick.ask)
        contract[sym], hedged[sym] = float(si.trade_contract_size), float(si.margin_hedged)
    by = {s: tuple(v) for s, v in by.items() if s in m1 and m1[s]}
    if acc["margin"] >= MIN_MARGIN and by:
        readings = {"по margin_hedged символа": rule_margin(by, m1, contract, hedged),
                    "при половине контракта": rule_margin(by, m1, contract, hedged, lambda c: 0.5 * c),
                    "при полном контракте": rule_margin(by, m1, contract, hedged, lambda c: 1.0 * c),
                    "аддитивно (обе стороны целиком)": sum((b + s) * m1[sym] for sym, (b, s) in by.items())}
        acc["rule_check"] = {"broker_margin": acc["margin"], "positions": sum(1 for _ in mt5.positions_get() or []),
                             "predicted": readings,
                             "deviation": {k: v / acc["margin"] - 1.0 for k, v in readings.items()}}
    return acc


def probe(manifest: str = MANIFEST, mt5=None, running=terminal_running) -> dict:
    if mt5 is None:
        import MetaTrader5 as mt5                                   # noqa: N813
    out = {"probed_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "accounts": {}}
    for login, d in sorted(bots_by_terminal(manifest).items()):
        if not d["path"] or not running(d["path"]):
            out["accounts"][str(login)] = {"error": "терминал не запущен - зонд его не поднимает"}
            continue
        if not mt5.initialize(path=d["path"]):
            out["accounts"][str(login)] = {"error": "initialize: %s" % (mt5.last_error(),)}
            continue
        try:
            out["accounts"][str(login)] = read_account(mt5, login, d["path"], d["symbols"])
        except Exception as e:                                       # noqa: BLE001
            out["accounts"][str(login)] = {"error": "%s: %s" % (type(e).__name__, e)}
        finally:
            mt5.shutdown()
    return out


def compare(base: dict, now: dict) -> list:
    """The changed TERMS between two probes (account terms and per-symbol terms); an account that could not be read
    is a line of its own, never a silent pass."""
    lines = []
    for login, b in (base.get("accounts") or {}).items():
        n = (now.get("accounts") or {}).get(login)
        if n is None or "error" in n:
            lines.append("счёт %s: сейчас не прочитан (%s)" % (login, (n or {}).get("error", "нет в зонде")))
            continue
        if "error" in b:
            # a baseline taken while this terminal was down (cloud review 29.09): the check must not stay green for it forever
            lines.append("счёт %s: в эталоне не прочитан (%s) - записать эталон заново, когда терминал доступен" % (
                login, b["error"]))
            continue
        for k in ACCOUNT_TERMS:
            if b.get(k) != n.get(k):
                lines.append("счёт %s: %s было %s, стало %s" % (login, k, b.get(k), n.get(k)))
        for sym, bs in (b.get("symbols") or {}).items():
            ns = (n.get("symbols") or {}).get(sym)
            if bs is None or ns is None:
                if bs != ns:
                    lines.append("счёт %s %s: символ %s" % (login, sym, "пропал" if ns is None else "появился"))
                continue
            for k in SYMBOL_TERMS:
                if bs.get(k) != ns.get(k):
                    lines.append("счёт %s %s: %s было %s, стало %s" % (login, sym, k, bs.get(k), ns.get(k)))
        for sym in (n.get("symbols") or {}):
            if sym not in (b.get("symbols") or {}):
                lines.append("счёт %s %s: символ появился, эталона по нему нет" % (login, sym))
    for login in (now.get("accounts") or {}):
        if login not in (base.get("accounts") or {}):
            lines.append("счёт %s: появился, эталона по нему нет" % login)
    return lines


def rule_violations(now: dict) -> list:
    """Accounts where the engine's margin rule (with the symbol's own margin_hedged) misses the broker's margin."""
    out = []
    for login, a in (now.get("accounts") or {}).items():
        rc = (a or {}).get("rule_check")
        if rc:
            dev = rc["deviation"]["по margin_hedged символа"]
            if abs(dev) > RULE_TOLERANCE:
                out.append("счёт %s: правило маржи движка расходится с брокером на %+.1f%% (маржа брокера %.2f)" % (
                    login, 100.0 * dev, rc["broker_margin"]))
    return out


def render(now: dict) -> str:
    L = ["УСЛОВИЯ БРОКЕРА (терминалы, только чтение) на %s" % now["probed_at"]]
    for login, a in sorted(now["accounts"].items()):
        if "error" in a:
            L.append("  счёт %s: %s" % (login, a["error"]))
            continue
        mh = sorted({s["margin_hedged"] for s in a["symbols"].values() if s})
        L.append("  счёт %s (%s, плечо 1:%d): стоп-аут %.0f%% (режим %d), маржин-колл %.0f%%, режим маржи %d, "
                 "margin_hedged %s" % (login, a["server"], a["leverage"], a["margin_so_so"], a["margin_so_mode"],
                                       a["margin_so_call"], a["margin_mode"], "/".join("%.0f" % x for x in mh) or "-"))
        rc = a.get("rule_check")
        if rc:
            L.append("      правило маржи движка на %d живых позициях: %s; маржа брокера %.2f" % (
                rc["positions"], ", ".join("%s %+.1f%%" % (k, 100.0 * v) for k, v in rc["deviation"].items()),
                rc["broker_margin"]))
    return "\n".join(L) + "\n"


def self_test() -> int:
    class NS(object):
        def __init__(self, **kw):
            self.__dict__.update(kw)

    class FakeMT5(object):
        ORDER_TYPE_BUY = 0

        def __init__(self, so, hedged):
            self.so, self.hedged = so, hedged

        def initialize(self, path=None):
            return True

        def shutdown(self):
            return True

        def last_error(self):
            return (0, "ok")

        def account_info(self):
            return NS(login=111, server="S", currency="USD", leverage=40, margin_so_mode=0, margin_so_call=100.0,
                      margin_so_so=self.so, margin_mode=2, margin=1070.23, balance=17000.0)

        def symbol_info(self, sym):
            return NS(margin_hedged=self.hedged, trade_contract_size=100000.0, trade_stops_level=23,
                      trade_freeze_level=0, trade_calc_mode=0)

        def symbol_info_tick(self, sym):
            return NS(ask=1.47)

        def order_calc_margin(self, action, sym, vol, price):
            return 2841.10

        def positions_get(self):
            return [NS(symbol="EURCADrfd", type=0, volume=0.20), NS(symbol="EURCADrfd", type=1, volume=0.02)]

    a = read_account(FakeMT5(81.0, 100000.0), 111, "p", ["EURCADrfd"])
    assert a["margin_so_so"] == 81.0 and a["symbols"]["EURCADrfd"]["margin_hedged"] == 100000.0
    # 0.18 uncovered x 2841.10 + 0.02 overlap x (100000/100000) x 2841.10 = 568.22 (a full contract per overlapped lot)
    rc = a["rule_check"]
    assert abs(rc["predicted"]["по margin_hedged символа"] - 568.22) < 1e-6, rc
    assert abs(rc["predicted"]["при половине контракта"] - (0.18 + 0.01) * 2841.10) < 1e-6, rc
    assert abs(rc["predicted"]["аддитивно (обе стороны целиком)"] - 0.22 * 2841.10) < 1e-6, rc
    # the fake broker's margin (1070.23) is far from this two-position book: the check must say so, not pass silently
    assert rule_violations({"accounts": {"111": a}}), "a miss of the margin rule was not reported"
    same = {"accounts": {"111": a}}
    assert compare(same, same) == []
    b = read_account(FakeMT5(50.0, 50000.0), 111, "p", ["EURCADrfd"])
    diff = compare(same, {"accounts": {"111": b}})
    assert any("margin_so_so было 81.0, стало 50.0" in x for x in diff) and any("margin_hedged" in x for x in diff), diff
    assert compare(same, {"accounts": {"111": {"error": "терминал не запущен"}}}), "an unreadable account passed"
    # cloud review 29.09: a baseline taken while a terminal was down must not keep the check green for it forever, and a
    # new account or a new symbol without an entry in the baseline is reported, not ignored
    assert any("в эталоне не прочитан" in x for x in compare({"accounts": {"111": {"error": "нет связи"}}}, same))
    assert any("появился" in x for x in compare(same, {"accounts": {"111": a, "222": a}}))
    a2 = dict(a, symbols=dict(a["symbols"], GBPCADrfd=a["symbols"]["EURCADrfd"]))
    assert any("GBPCADrfd: символ появился" in x for x in compare(same, {"accounts": {"111": a2}}))
    assert "стоп-аут 81%" in render({"probed_at": "t", "accounts": {"111": a}})
    print("mt5_account_probe self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--record", action="store_true", help="write the baseline (docs/reports/broker_account_probe.json)")
    ap.add_argument("--check", action="store_true", help="compare the terms with the baseline, exit 1 on a change")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    now = probe()
    if not a.quiet:
        print(render(now))
    bad = rule_violations(now)
    for ln in bad:
        print("  ОТКЛОНЕНИЕ: " + ln)
    if a.record:
        with io.open(BASELINE, "w", encoding="utf-8") as f:
            json.dump(now, f, ensure_ascii=False, indent=1)
        print("записано:", os.path.relpath(BASELINE, ROOT))
    if a.check:
        if not os.path.exists(BASELINE):
            print("  ОТКЛОНЕНИЕ: эталона нет - записать: mt5_account_probe.py --record")
            return 1
        with io.open(BASELINE, encoding="utf-8") as f:
            diff = compare(json.load(f), now)
        for ln in diff:
            print("  ИЗМЕНИЛОСЬ: " + ln)
        return 1 if (diff or bad) else 0
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
