# -*- coding: utf-8 -*-
"""T-664 stage 1: READ-ONLY census of every symbol of the Robo ECN demo, the Robo cent (Pro) and the Alfa terminals - terms and swaps on one day.

The operator's word in the chat, 04.11.2026 22:53 (time by date), verbatim 'давай уже проверим всё'; the cent terminal by his word 04.11 23:03
'Терминал запускай конечно' (started by the coordinator 23:04; real-money account, balance in cents - read only).

What it does: attaches BY PATH to each ALREADY RUNNING terminal (never starts one; a terminal that is not running is reported 'not read'),
refuses any account but the expected login, and for EVERY symbol reads symbol_info fields (name, path, description, currencies, contract,
calc mode, digits / point, tick value / size, swap mode / long / short / triple day, margin initial / maintenance / hedged, volume min / step /
max, stops level, trade mode, bid / ask / spread only if the symbol is already quoted). For the non-FX, non-stock symbols it asks
order_calc_margin (BUY 1 lot at ask) and order_calc_profit (1 point); a symbol not in Market Watch is selected for that and unselected in
`finally`, and the selected set before / after is compared and reported. One terminal per subprocess (the MetaTrader5 module holds one
connection per process).
What it never does: no order_send, no position or order call, no history (no copy_rates / copy_ticks - on these terminals a bar request
downloads the full history, FINDINGS T-578.1), never mt5.initialize on a terminal that is not running (initialize would start it).

THE SWAP AS PERCENT A YEAR OF PRICE (365 nights: the triple day pays the weekend, 7 nights a week):
  mode 1 points       : swap * point / price            per night
  mode 2 base money   : swap / contract                  per night (the notional in base currency is the contract)
  mode 3 margin money : swap / contract if the margin currency is the base, swap / (contract * price) if it is the profit currency
  mode 4 deposit money: swap / (price * tick_value / tick_size)   (the notional in deposit money)
  mode 5 / 6 interest : the swap itself is percent a year (MT5: a 360-day bank year per night; the nominal is reported, x365/360 named)
THE FAIR FINANCING (no broker markup), policy rates docs/data/cb_policy_rates.csv as of the read day (EUR = the ECB deposit facility rate):
  FX BASE/QUOTE        : long r_base - r_quote, short r_quote - r_base
  everything else      : long -r_profit, short +r_profit (no dividend, lease or storage - the plain cost of money; an index future
                         also embeds the dividend yield, T-657 (a))
  markup = fair - broker (percent a year; positive = the broker's take); a currency without a policy rate in the file gives no markup.

    python -X utf8 scripts/t664_symbol_census.py --census --stamp "$(date '+%Y-%m-%d %H:%M:%S %Z')"
    python -X utf8 scripts/t664_symbol_census.py --self-test
"""
# table:ok - a terms census, no run results
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import os
import statistics
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TERMINALS = {
    "robo": {"path": r"<MT5_LIVE_HOME>\terminal64.exe", "login": 67204755, "label": "Robo ECN demo"},
    "cent": {"path": r"<MT5_CENT_HOME>\terminal64.exe", "login": 37233936, "label": "Robo cent (BrokerR-Pro), REAL money, read only"},
    "alfa": {"path": r"C:\Program Files\MetaTrader 5 Alfa-Forex\terminal64.exe", "login": 2000125748, "label": "Alfa-Forex"},
}
RATES_CSV = os.path.join(ROOT, "docs", "data", "cb_policy_rates.csv")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T664_census.json")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T664_census.txt")
FIELDS = ("name", "path", "description", "currency_base", "currency_profit", "currency_margin", "trade_contract_size", "trade_calc_mode",
          "digits", "point", "trade_tick_value", "trade_tick_size", "swap_mode", "swap_long", "swap_short", "swap_rollover3days",
          "margin_initial", "margin_maintenance", "margin_hedged", "volume_min", "volume_step", "volume_max", "trade_stops_level",
          "trade_freeze_level", "trade_mode", "select", "visible", "bid", "ask", "spread", "spread_float", "time")
GROUPS = ("indices", "metals", "energies", "agriculture", "stocks", "crypto", "fx", "other")
GROUP_RU = {"indices": "индексы", "metals": "металлы", "energies": "энергоносители", "agriculture": "сельхоз / софты",
            "stocks": "акции / ETF", "crypto": "криптовалюты", "fx": "валюты (FX)", "other": "прочее"}
AGRI = ("WHEAT", "CORN", "SOY", "SUGAR", "COFFEE", "COCOA", "COTTON", "OJ", "CATTLE", "HOGS", "OATS", "RICE", "LUMBER")
DAYS = {0: "Sun", 1: "Mon", 2: "Tue", 3: "Wed", 4: "Thu", 5: "Fri", 6: "Sat"}
RATE_ALIAS = {"EUR": "EURDFR"}          # the overnight money of the euro sits at the deposit facility rate, not the MRO
DENIED = ("order_send", "order_check", "positions_get", "orders_get", "copy_rates_from", "copy_rates_from_pos", "copy_rates_range",
          "copy_ticks_from", "copy_ticks_range", "history_deals_get", "history_orders_get")


# ------------------------------------------------------------------------------------------------------------ classification
def canonical(name: str) -> str:
    """The broker-neutral name: Alfa's '#' prefix and 'rfd' suffix, Robo's leading dot removed."""
    n = name.lstrip("#.")
    if n.lower().endswith("rfd"):
        n = n[:-3]
    return n.upper()


def group_of(path: str, name: str, calc_mode=None) -> str:
    p = (path or "").lower()
    n = canonical(name or "")
    if "crypto" in p:
        return "crypto"
    if "metal" in p:
        return "metals"
    if "energ" in p or "commodit" in p or "agri" in p or "soft" in p:
        return "agriculture" if any(a in n for a in AGRI) or "agri" in p or "soft" in p else "energies"
    if "indic" in p or "index" in p:
        return "indices"
    if "stock" in p or "equit" in p or "share" in p or "etf" in p:
        return "stocks"
    if any(k in p for k in ("forex", "major", "cross", "minor", "exotic", "selt", "fx")):
        return "fx"
    if calc_mode == 0:
        return "fx"
    return "other"


# ------------------------------------------------------------------------------------------------------------ rates and swaps
def load_rates(path: str = RATES_CSV, on: dt.date | None = None) -> dict:
    """{currency: (rate_pct, effective_date)} - the last row with effective_date <= on, per currency of the file."""
    on = on or dt.date.today()
    out = {}
    with io.open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            d = dt.date.fromisoformat(r["effective_date"])
            if d <= on:
                c = r["currency"]
                if c not in out or d >= out[c][1]:
                    out[c] = (float(r["rate_pct"]), d)
    return {k: (v[0], v[1].isoformat()) for k, v in out.items()}


def rate_of(cur: str, rates: dict):
    k = RATE_ALIAS.get(cur, cur)
    v = rates.get(k)
    return None if v is None else v[0]


def swap_pct_year(s: dict, price: float | None):
    """(long, short) percent a year of price, or (None, None) with a reason. 365 nights; interest modes nominal."""
    mode = s.get("swap_mode")
    sl, ss = float(s.get("swap_long") or 0.0), float(s.get("swap_short") or 0.0)
    if mode == 0:
        return 0.0, 0.0, "swaps disabled"
    if mode in (5, 6):
        return sl, ss, "interest mode, nominal percent a year (x365/360 = %.3f effective)" % (365.0 / 360.0)
    contract = float(s.get("trade_contract_size") or 0.0)
    if mode == 2:
        if contract <= 0:
            return None, None, "no contract"
        return sl / contract * 36500.0, ss / contract * 36500.0, "base money per lot"
    if not price or price <= 0:
        return None, None, "no quote"
    if mode == 1:
        pt = float(s.get("point") or 0.0)
        return sl * pt / price * 36500.0, ss * pt / price * 36500.0, "points"
    if mode == 3:
        if s.get("currency_margin") == s.get("currency_base") and contract > 0:
            den = contract
        elif s.get("currency_margin") == s.get("currency_profit") and contract > 0:
            den = contract * price
        else:
            return None, None, "margin currency neither base nor profit"
        return sl / den * 36500.0, ss / den * 36500.0, "margin money per lot"
    if mode == 4:
        tv, ts = float(s.get("trade_tick_value") or 0.0), float(s.get("trade_tick_size") or 0.0)
        if tv <= 0 or ts <= 0:
            return None, None, "no tick value"
        den = price * tv / ts
        return sl / den * 36500.0, ss / den * 36500.0, "deposit money per lot"
    return None, None, "swap mode %s not translated" % mode


def fair_financing(s: dict, group: str, rates: dict):
    """(fair_long, fair_short, note) percent a year, or Nones with the missing currency named."""
    b, q = s.get("currency_base"), s.get("currency_profit")
    rq = rate_of(q, rates)
    if group == "fx":
        rb = rate_of(b, rates)
        miss = [c for c, r in ((b, rb), (q, rq)) if r is None]
        if miss:
            return None, None, "no policy rate for %s" % "/".join(miss)
        return rb - rq, rq - rb, "r_%s - r_%s" % (b, q)
    if rq is None:
        return None, None, "no policy rate for %s" % q
    return -rq, rq, "-r_%s / +r_%s (no dividend, lease, storage)" % (q, q)


def enrich(row: dict, rates: dict, borrowed: tuple | None = None) -> dict:
    """borrowed = (mid, terminal key): the mid of the same canonical symbol quoted on another terminal in the same run, used ONLY to turn an
    unquoted symbol's swap into percent of price (never for a spread)."""
    g = group_of(row.get("path"), row.get("name"), row.get("trade_calc_mode"))
    bid, ask = float(row.get("bid") or 0.0), float(row.get("ask") or 0.0)
    quoted = bid > 0 and ask > 0
    price = (bid + ask) / 2.0 if quoted else (borrowed[0] if borrowed else None)
    pl, ps, how = swap_pct_year(row, price)
    fl, fs, fnote = fair_financing(row, g, rates)
    out = dict(row, group=g, canonical=canonical(row.get("name", "")), quoted=quoted, mid=price,
               swap_long_pct_year=pl, swap_short_pct_year=ps, swap_how=how, fair_long_pct=fl, fair_short_pct=fs, fair_note=fnote,
               markup_long=None if fl is None or pl is None else fl - pl, markup_short=None if fs is None or ps is None else fs - ps,
               price_borrowed_from=None if quoted or not borrowed else borrowed[1])
    if quoted:
        out["spread_price"] = ask - bid
        out["spread_bp"] = (ask - bid) / price * 1e4
    else:
        for k in ("bid", "ask", "spread"):
            out[k] = None
    return out


# ------------------------------------------------------------------------------------------------------------ the terminal read
def terminal_running(path: str) -> bool:
    import psutil
    want = os.path.normcase(os.path.abspath(path))
    for p in psutil.process_iter(["name", "exe"]):
        try:
            if (p.info.get("name") or "").lower() == "terminal64.exe" and os.path.normcase(p.info.get("exe") or "") == want:
                return True
        except Exception:                                               # noqa: BLE001
            continue
    return False


def _asdict(obj) -> dict:
    if obj is None:
        return {}
    if hasattr(obj, "_asdict"):
        return dict(obj._asdict())
    return {k: getattr(obj, k) for k in dir(obj) if not k.startswith("_") and not callable(getattr(obj, k))}


class Guard:
    """Wraps the MetaTrader5 module: every call outside the read-only set raises - the census cannot trade or ask for history."""

    def __init__(self, mt5):
        self._m = mt5

    def __getattr__(self, k):
        if k in DENIED:
            raise RuntimeError("T-664 census refuses %s" % k)
        return getattr(self._m, k)


TICK_WAIT_STEPS, TICK_WAIT_SEC = 20, 0.25


def read_terminal(mt5, sleep=None) -> dict:
    import time
    sleep = sleep or time.sleep
    mt5 = Guard(mt5)
    acc = _asdict(mt5.account_info())
    out = {"account": {k: acc.get(k) for k in ("login", "server", "currency", "leverage", "margin_mode", "margin_so_mode", "margin_so_call",
                                                "margin_so_so", "trade_mode", "company")},
           "symbols": [], "added_and_removed": []}
    allsyms = list(mt5.symbols_get() or [])
    out["selected_before"] = sorted(s.name for s in allsyms if getattr(s, "select", False))
    added = []
    try:
        for s0 in allsyms:
            d = _asdict(s0)
            row = {k: d.get(k) for k in FIELDS}
            g = group_of(row.get("path"), row.get("name"), row.get("trade_calc_mode"))
            if g not in ("fx", "stocks"):
                if not row.get("select"):
                    if mt5.symbol_select(row["name"], True):
                        added.append(row["name"])
                    si = mt5.symbol_info(row["name"])
                    if si is not None:
                        d = _asdict(si)
                        row.update({k: d.get(k) for k in FIELDS})
                        row["select_added_for_reading"] = True
                ask = bid = 0.0
                for _ in range(TICK_WAIT_STEPS if row.get("select_added_for_reading") else 1):
                    tick = _asdict(mt5.symbol_info_tick(row["name"]))   # a freshly selected symbol gets its first quote after a moment
                    ask = float(tick.get("ask") or row.get("ask") or 0.0)
                    bid = float(tick.get("bid") or row.get("bid") or 0.0)
                    if ask > 0 and bid > 0:
                        break
                    sleep(TICK_WAIT_SEC)
                if ask > 0 and bid > 0:
                    row["bid"], row["ask"] = bid, ask
                    m = mt5.order_calc_margin(mt5.ORDER_TYPE_BUY, row["name"], 1.0, ask)
                    pr = mt5.order_calc_profit(mt5.ORDER_TYPE_BUY, row["name"], 1.0, ask, ask + float(row.get("point") or 0.0))
                    row["margin_buy_1lot"] = m
                    row["profit_1lot_1point"] = pr
                    notional = float(row.get("trade_contract_size") or 0.0) * ask
                    tv, ts = float(row.get("trade_tick_value") or 0.0), float(row.get("trade_tick_size") or 0.0)
                    notional_dep = ask * tv / ts if ts > 0 else None
                    row["margin_rate_of_notional"] = (m / notional_dep) if (m and notional_dep) else None
                    row["notional_1lot_profit_ccy"] = notional
            out["symbols"].append(row)
    finally:
        for name in added:
            mt5.symbol_select(name, False)
        out["added_and_removed"] = added
        out["selected_after"] = sorted(s.name for s in (mt5.symbols_get() or []) if getattr(s, "select", False))
    out["market_watch_restored"] = out["selected_before"] == out["selected_after"]
    return out


def worker(key: str, out_path: str, mt5=None, running=terminal_running) -> int:
    t = TERMINALS[key]
    if not running(t["path"]):
        doc = {"status": "not running - not read (the census never starts a terminal)"}
        rc = 2
    else:
        if mt5 is None:
            import MetaTrader5 as mt5                                   # noqa: N813
        if not mt5.initialize(path=t["path"]):
            doc, rc = {"status": "cannot attach: %s" % (mt5.last_error(),)}, 2
        else:
            try:
                login = int(getattr(mt5.account_info(), "login", 0) or 0)
                if login != t["login"]:
                    doc, rc = {"status": "attached login %s is not the expected %s - nothing read" % (login, t["login"])}, 3
                else:
                    doc, rc = read_terminal(mt5), 0
                    doc["status"] = "read"
            finally:
                mt5.shutdown()                                          # closes the API connection only; the terminal keeps running
    doc["terminal"], doc["label"] = t["path"], t["label"]
    with io.open(out_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, default=str)
    return rc


# ------------------------------------------------------------------------------------------------------------ assembling
def _med(xs):
    xs = [x for x in xs if x is not None]
    return statistics.median(xs) if xs else None


def summarize(term: dict) -> dict:
    by = {}
    for r in term.get("symbols", []):
        g = by.setdefault(r["group"], {"n": 0, "markup_long": [], "markup_short": [], "swap_long_pct": [], "swap_short_pct": []})
        g["n"] += 1
        g["markup_long"].append(r.get("markup_long"))
        g["markup_short"].append(r.get("markup_short"))
        g["swap_long_pct"].append(r.get("swap_long_pct_year"))
        g["swap_short_pct"].append(r.get("swap_short_pct_year"))
    return {k: {"n": v["n"], "median_markup_long": _med(v["markup_long"]), "median_markup_short": _med(v["markup_short"]),
                "median_swap_long_pct": _med(v["swap_long_pct"]), "median_swap_short_pct": _med(v["swap_short_pct"]),
                "n_with_markup": sum(1 for x in v["markup_long"] if x is not None)} for k, v in by.items()}


def side_by_side(terms: dict, a: str, b: str, groups=None) -> list:
    ta, tb = terms.get(a, {}), terms.get(b, {})
    ia = {r["canonical"]: r for r in ta.get("symbols", [])}
    ib = {r["canonical"]: r for r in tb.get("symbols", [])}
    out = []
    keys = ("name", "swap_mode", "swap_long", "swap_short", "swap_rollover3days", "swap_long_pct_year", "swap_short_pct_year", "markup_long",
            "markup_short", "spread", "spread_bp", "trade_contract_size", "volume_min", "volume_step", "margin_buy_1lot", "margin_rate_of_notional",
            "trade_mode")
    for c in sorted(set(ia) & set(ib)):
        if groups and ia[c]["group"] not in groups:
            continue
        out.append({"canonical": c, "group": ia[c]["group"], a: {k: ia[c].get(k) for k in keys}, b: {k: ib[c].get(k) for k in keys}})
    return out


def assemble(raw: dict, rates: dict, stamp: str) -> dict:
    terms, mids = {}, {}
    for k, doc in raw.items():
        for r in doc.get("symbols", []) if doc.get("status") == "read" else []:
            if float(r.get("bid") or 0) > 0 and float(r.get("ask") or 0) > 0:
                mids.setdefault(canonical(r["name"]), ((float(r["bid"]) + float(r["ask"])) / 2.0, k))
    for k, doc in raw.items():
        d = dict(doc)
        if d.get("status") == "read":
            d["symbols"] = [enrich(r, rates, mids.get(canonical(r["name"]))) for r in d["symbols"]]
            d["by_group"] = summarize(d)
        terms[k] = d
    return {"read_at": stamp, "task": "T-664 stage 1", "policy_rates": rates, "rates_file": os.path.relpath(RATES_CSV, ROOT),
            "terminals": terms,
            "fx_robo_vs_alfa": side_by_side(terms, "robo", "alfa", ("fx",)),
            "robo_vs_cent": side_by_side(terms, "robo", "cent"),
            "nonfx_robo_vs_alfa": side_by_side(terms, "robo", "alfa", ("indices", "metals", "energies", "agriculture", "crypto"))}


def _f(x, fmt="%.2f"):
    return "-" if x is None else fmt % x


def render(doc: dict) -> str:
    rates = doc["policy_rates"]
    latest = max(v[1] for v in rates.values()) if rates else "?"
    L = ["ПРОИСХОЖДЕНИЕ: scripts/t664_symbol_census.py --census, %s (time by date); READ-ONLY attach by path to the running terminals; no order, "
         "no position call, no history; policy rates %s (latest row %s; EUR = deposit facility rate); the operator's word 04.11.2026 22:53 "
         "and 23:03 (cent terminal)." % (doc["read_at"], doc["rates_file"], latest),
         "", "T-664 STAGE 1: EVERY SYMBOL OF THE ROBO ECN, ROBO CENT AND ALFA TERMINALS, TERMS AND SWAPS ON ONE DAY", "",
         "Swap as percent a year of price: 365 nights (the triple day pays the weekend); interest-mode swaps (mode 5) are the broker's nominal "
         "percent (MT5 charges /360 per night, x1.014 effective). Fair financing = no broker markup: FX long r_base - r_quote; any other CFD long "
         "-r_profit / short +r_profit (no dividend, lease or storage). MARKUP = fair - broker, percent a year, positive = the broker's take; "
         "LONG + SHORT markup = the round-trip width of the broker's financing.", ""]
    for key, t in doc["terminals"].items():
        L.append("== %s: %s" % (key, t.get("label")))
        if t.get("status") != "read":
            L.append("   NOT READ: %s" % t.get("status"))
            L.append("")
            continue
        a = t["account"]
        L.append("   account login %s server %s currency %s leverage 1:%s trade_mode %s (0 demo, 2 real) margin_mode %s stop-out %s" % (
            a.get("login"), a.get("server"), a.get("currency"), a.get("leverage"), a.get("trade_mode"), a.get("margin_mode"), a.get("margin_so_so")))
        L.append("   symbols %d; Market Watch selected before %d, after %d, restored exactly: %s; selected for the reading and unselected: %s" % (
            len(t["symbols"]), len(t["selected_before"]), len(t["selected_after"]), t["market_watch_restored"], t["added_and_removed"] or "none"))
        L.append("   %-12s %4s %14s %14s %14s %14s %9s" % ("group", "n", "med swap L %", "med swap S %", "med markup L", "med markup S", "w/ markup"))
        for g in GROUPS:
            s = t["by_group"].get(g)
            if s:
                L.append("   %-12s %4d %14s %14s %14s %14s %9d" % (g, s["n"], _f(s["median_swap_long_pct"]), _f(s["median_swap_short_pct"]),
                                                              _f(s["median_markup_long"]), _f(s["median_markup_short"]), s["n_with_markup"]))
        L.append("")
    L.append("NON-FX, NON-STOCK SYMBOLS, PER BROKER (percent a year of price; margin = order_calc_margin BUY 1 lot / notional in deposit money)")
    hdr = "   %-6s %-14s %-8s %-6s %9s %3s %8s %8s %3s %8s %8s %8s %8s %8s %7s %9s %6s" % (
        "term", "symbol", "group", "ccy", "contract", "cm", "vol_step", "swapL", "md", "L %/yr", "S %/yr", "mkupL", "mkupS", "spr bp", "marg%", "3day", "tmode")
    for key, t in doc["terminals"].items():
        if t.get("status") != "read":
            continue
        L.append(hdr)
        for g in ("indices", "metals", "energies", "agriculture", "crypto", "other"):
            for r in sorted((r for r in t["symbols"] if r["group"] == g), key=lambda r: r["name"]):
                L.append("   %-6s %-14s %-8s %-6s %9g %3s %8g %8g %3s %8s %8s %8s %8s %8s %7s %9s %6s" % (
                    key, r["name"][:14], g[:8], r.get("currency_profit"), r.get("trade_contract_size") or 0, r.get("trade_calc_mode"),
                    r.get("volume_step") or 0, r.get("swap_long") or 0, r.get("swap_mode"), _f(r["swap_long_pct_year"]), _f(r["swap_short_pct_year"]),
                    _f(r["markup_long"]), _f(r["markup_short"]), _f(r.get("spread_bp"), "%.1f"),
                    _f(None if r.get("margin_rate_of_notional") is None else 100 * r["margin_rate_of_notional"]),
                    DAYS.get(r.get("swap_rollover3days"), "?"), r.get("trade_mode")))
        nst = sum(1 for r in t["symbols"] if r["group"] == "stocks")
        L.append("   %s stocks / ETF: %d symbols (count only, not analysed)" % (key, nst))
        L.append("")
    L.append("FX, ROBO ECN vs ALFA, SAME DAY (swap in points as the terminal gives it; percent a year of price; markup vs policy differential)")
    L.append("   %-8s %9s %9s %9s %9s | %9s %9s %9s %9s | %9s %9s" % ("pair", "R swapL", "R swapS", "R L%", "R S%", "A swapL", "A swapS", "A L%", "A S%",
                                                                   "R mkL+S", "A mkL+S"))
    for x in doc["fx_robo_vs_alfa"]:
        r, a = x["robo"], x["alfa"]
        w = lambda d: None if d.get("markup_long") is None or d.get("markup_short") is None else d["markup_long"] + d["markup_short"]  # noqa: E731
        L.append("   %-8s %9s %9s %9s %9s | %9s %9s %9s %9s | %9s %9s" % (
            x["canonical"], _f(r["swap_long"]), _f(r["swap_short"]), _f(r["swap_long_pct_year"]), _f(r["swap_short_pct_year"]),
            _f(a["swap_long"]), _f(a["swap_short"]), _f(a["swap_long_pct_year"]), _f(a["swap_short_pct_year"]), _f(w(r)), _f(w(a))))
    L.append("")
    L.append("ROBO ECN vs ROBO CENT (Pro), COMMON SYMBOLS, SAME DAY (the cent account's money is US cents; 0.01 lot = 10 units of base, the API "
             "shows the standard contract numbers - T-246)")
    L.append("   %-10s %-7s %8s %8s %8s %8s %7s %7s %9s %9s %8s %8s %9s %9s" % ("symbol", "group", "E swapL", "E swapS", "C swapL", "C swapS", "E sprd",
                                                                          "C sprd", "E contr", "C contr", "E vstep", "C vstep", "E marg%", "C marg%"))
    for x in doc["robo_vs_cent"]:
        e, c = x["robo"], x["cent"]
        mg = lambda d: None if d.get("margin_rate_of_notional") is None else 100 * d["margin_rate_of_notional"]  # noqa: E731
        L.append("   %-10s %-7s %8s %8s %8s %8s %7s %7s %9g %9g %8g %8g %9s %9s" % (
            x["canonical"], x["group"][:7], _f(e["swap_long"]), _f(e["swap_short"]), _f(c["swap_long"]), _f(c["swap_short"]),
            _f(e["spread"], "%d"), _f(c["spread"], "%d"), e["trade_contract_size"] or 0, c["trade_contract_size"] or 0, e["volume_step"] or 0,
            c["volume_step"] or 0, _f(mg(e)), _f(mg(c))))
    n_diff = sum(1 for x in doc["robo_vs_cent"] if (x["robo"]["swap_long"], x["robo"]["swap_short"]) != (x["cent"]["swap_long"], x["cent"]["swap_short"]))
    L.append("   common symbols %d, with a different swap pair %d" % (len(doc["robo_vs_cent"]), n_diff))
    L.append("")
    L.append("Policy rates used: " + ", ".join("%s %.3f (%s)" % (k, v[0], v[1]) for k, v in sorted(rates.items())))
    miss = sorted({r.get("fair_note") for t in doc["terminals"].values() if t.get("status") == "read" for r in t["symbols"]
                   if (r.get("fair_note") or "").startswith("no policy rate")})
    L.append("Without a policy rate in the file (no markup computed): " + ("; ".join(miss) if miss else "none"))
    bor = ["%s:%s<-%s" % (k, r["name"], r["price_borrowed_from"]) for k, t in doc["terminals"].items() if t.get("status") == "read"
           for r in t["symbols"] if r.get("price_borrowed_from") and r["group"] != "stocks"]
    L.append("Unquoted symbols whose swap was turned into percent with the mid of the same symbol on another terminal (no spread shown): "
             + (", ".join(bor) if bor else "none"))
    L.append("Trade mode: 0 disabled, 3 close only, 4 full. Not readable through the Python API: trade sessions and the commission schedule (DEBT T-645).")
    return "\n".join(L) + "\n"


def census(stamp: str) -> int:
    raw = {}
    with tempfile.TemporaryDirectory() as td:
        for key in TERMINALS:
            p = os.path.join(td, key + ".json")
            rc = subprocess.run([sys.executable, "-X", "utf8", os.path.abspath(__file__), "--worker", key, p], cwd=ROOT, timeout=600).returncode
            raw[key] = json.load(io.open(p, encoding="utf-8")) if os.path.exists(p) else {"status": "worker exit %s, no output" % rc}
            print("%s: %s" % (key, raw[key].get("status")))
    rates = load_rates(on=dt.date.today())
    doc = assemble(raw, rates, stamp)
    with io.open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1, default=str)
    txt = render(doc)
    with io.open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(txt)
    print(txt)
    return 0


# ------------------------------------------------------------------------------------------------------------ self-test
def self_test() -> int:
    fails = []

    def check(c, m):
        if not c:
            fails.append(m)

    rates = {"USD": (3.875, "2026-09-17"), "EURDFR": (2.5, "2026-09-16"), "JPY": (1.25, "2026-09-24"), "CHF": (0.0, "2025-06-20")}
    # classification
    check(group_of("Indices\\US", ".US500Cash") == "indices" and group_of("RFD\\CFD\\Indices", "#SPX") == "indices", "indices by path")
    check(group_of("RFD\\CFD\\Commodities", "#WTI") == "energies" and group_of("RFD\\CFD\\Commodities", "#WHEAT") == "agriculture", "energy vs agri")
    check(group_of("RFD\\Crosses", "AUDCADrfd") == "fx" and group_of("Forex", "EURUSD") == "fx" and group_of("RFD\\Selt", "USDRUBrfd") == "fx", "fx paths")
    check(group_of("Stocks\\US", "AAPL") == "stocks" and group_of("RFD\\CFD\\Equities RU", "#SBER") == "stocks", "stocks")
    check(canonical("AUDCADrfd") == "AUDCAD" and canonical("#BTCUSD") == "BTCUSD" and canonical(".US500Cash") == "US500CASH", "canonical names")
    # swaps, by mode, against hand values
    pl, ps, _ = swap_pct_year({"swap_mode": 5, "swap_long": -8.6, "swap_short": -1.8}, 6000.0)
    check((pl, ps) == (-8.6, -1.8), "interest mode is the nominal percent")
    pl, ps, _ = swap_pct_year({"swap_mode": 1, "swap_long": -10.0, "swap_short": 2.0, "point": 0.00001}, 1.0)
    check(abs(pl - (-10 * 1e-5 * 36500)) < 1e-9 and abs(pl - (-3.65)) < 1e-9 and abs(ps - 0.73) < 1e-9, "points: -10 points at price 1.0 = -3.65 percent a year")
    pl, ps, _ = swap_pct_year({"swap_mode": 4, "swap_long": -50.0, "swap_short": 0.0, "trade_tick_value": 1.0, "trade_tick_size": 0.01}, 2000.0)
    check(abs(pl - (-50.0 / 200000.0 * 36500)) < 1e-9, "deposit money: -50 USD a night on 200000 notional")
    pl, ps, _ = swap_pct_year({"swap_mode": 2, "swap_long": -1.0, "swap_short": 0.0, "trade_contract_size": 100.0}, 2000.0)
    check(abs(pl - (-365.0)) < 1e-9, "base money per lot: 1 unit of 100 a night = 365 percent")
    pl, ps, _ = swap_pct_year({"swap_mode": 3, "swap_long": -10.0, "swap_short": 0.0, "trade_contract_size": 100.0, "currency_margin": "USD",
                               "currency_base": "XAU", "currency_profit": "USD"}, 2000.0)
    check(abs(pl - (-10.0 / 200000.0 * 36500)) < 1e-9, "margin money in the profit currency over contract x price")
    check(swap_pct_year({"swap_mode": 1, "swap_long": -1, "swap_short": 1, "point": 0.1}, None)[0] is None, "points without a quote give nothing")
    # fair financing and markup
    fl, fs, _ = fair_financing({"currency_base": "USD", "currency_profit": "USD"}, "indices", rates)
    check((fl, fs) == (-3.875, 3.875), "index fair = -r / +r of the profit currency")
    fl, fs, _ = fair_financing({"currency_base": "EUR", "currency_profit": "USD"}, "fx", rates)
    check(abs(fl - (2.5 - 3.875)) < 1e-12 and abs(fs - 1.375) < 1e-12, "fx fair = r_base - r_quote with EUR at the deposit rate")
    check(fair_financing({"currency_base": "USD", "currency_profit": "RUB"}, "fx", rates)[0] is None, "a currency without a rate gives no fair value")
    e = enrich({"name": ".US500Cash", "path": "Indices\\US", "currency_base": "USD", "currency_profit": "USD", "swap_mode": 5, "swap_long": -8.6,
                "swap_short": -1.8, "bid": 5999.0, "ask": 6001.0, "trade_calc_mode": 2}, rates)
    check(abs(e["markup_long"] - 4.725) < 1e-9 and abs(e["markup_short"] - 5.675) < 1e-9, "US500 markup 4.725 long (T-638 toy2 figure), 5.675 short")
    check(abs(e["spread_bp"] - 2.0 / 6000.0 * 1e4) < 1e-9, "spread in basis points of mid")
    u = enrich({"name": "X", "path": "Indices", "currency_profit": "USD", "swap_mode": 1, "swap_long": -1, "swap_short": 1, "point": 1.0}, rates)
    check(u["bid"] is None and u["spread"] is None and u["swap_long_pct_year"] is None, "unquoted: no spread or price, no points translation")
    ub = enrich({"name": "X", "path": "Indices", "currency_profit": "USD", "swap_mode": 1, "swap_long": -1, "swap_short": 1, "point": 1.0}, rates, (100.0, "robo"))
    check(ub["spread"] is None and abs(ub["swap_long_pct_year"] - (-365.0)) < 1e-9 and ub["price_borrowed_from"] == "robo", "unquoted: a borrowed mid converts the swap, never a spread")
    # rates file reader: the last row on or before the day
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "r.csv")
        io.open(p, "w", encoding="utf-8").write("currency,effective_date,rate_pct,source_id,note\nUSD,2026-01-01,4.0,X,a\nUSD,2026-06-01,3.5,X,b\nUSD,2026-12-01,3.0,X,c\n")
        check(load_rates(p, dt.date(2026, 11, 4)) == {"USD": (3.5, "2026-06-01")}, "rates: last row not after the day")

    # the terminal read through a fake module
    class S:
        def __init__(self, name, path, sel, calc=2):
            self.name, self.path, self.select = name, path, sel
            self.trade_calc_mode, self.trade_contract_size, self.point = calc, 1.0, 0.1
            self.trade_tick_value, self.trade_tick_size = 0.1, 0.1
            self.swap_mode, self.swap_long, self.swap_short = 5, -8.6, -1.8
            self.currency_base = self.currency_profit = "USD"
            self.bid, self.ask = (5999.0, 6001.0) if sel else (0.0, 0.0)

        def _asdict(self):
            return dict(self.__dict__)

    class T:
        def __init__(self, ok):
            self.ok = ok

        def _asdict(self):
            return {"bid": 5999.0, "ask": 6001.0} if self.ok else {}

    class A:
        def __init__(self, login):
            self.login = login

        def _asdict(self):
            return {"login": self.login}

    class M:
        ORDER_TYPE_BUY = 0

        def __init__(self, login=TERMINALS["robo"]["login"]):
            self.sel = {".US500Cash": True, ".DE40Cash": False, "EURUSD": True, "AAPL": False}
            self.paths = {".US500Cash": "Indices\\US", ".DE40Cash": "Indices\\DE", "EURUSD": "Forex", "AAPL": "Stocks\\US"}
            self.calls, self.login, self.closed = [], login, False

        def initialize(self, path=None):
            return True

        def shutdown(self):
            self.closed = True

        def last_error(self):
            return (1, "ok")

        def account_info(self):
            return A(self.login)

        def symbols_get(self):
            return [S(n, self.paths[n], v, 0 if n == "EURUSD" else 2) for n, v in self.sel.items()]

        def symbol_info(self, n):
            return S(n, self.paths[n], self.sel[n])

        def symbol_select(self, n, on):
            self.calls.append(("select", n, on))
            self.sel[n] = on
            return True

        def symbol_info_tick(self, n):
            return T(self.sel[n])

        def order_calc_margin(self, t, n, v, p):
            self.calls.append(("margin", n))
            return v * p / 100.0

        def order_calc_profit(self, t, n, v, a, b):
            return (b - a) * v

        def order_send(self, *a):
            raise AssertionError("never")

        copy_rates_from_pos = copy_ticks_range = positions_get = order_send

    m = M()
    doc = read_terminal(m)
    check(len(doc["symbols"]) == 4, "every symbol read")
    check(doc["added_and_removed"] == [".DE40Cash"] and m.sel[".DE40Cash"] is False and m.sel["AAPL"] is False, "only the unquoted non-FX non-stock symbol selected, then unselected")
    check(doc["market_watch_restored"] and ("select", "AAPL", True) not in m.calls and ("margin", "EURUSD") not in m.calls, "stocks and FX never selected or margined; set restored")
    us = [r for r in doc["symbols"] if r["name"] == ".US500Cash"][0]
    check(abs(us["margin_rate_of_notional"] - 0.01) < 1e-12, "margin rate of notional from order_calc_margin")
    try:
        Guard(m).order_send({})
        check(False, "the guard refuses order_send")
    except RuntimeError:
        pass
    try:
        Guard(m).copy_rates_from_pos("X", 0, 0, 1)
        check(False, "the guard refuses history")
    except RuntimeError:
        pass
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "w.json")
        m2 = M(login=1)
        check(worker("robo", p, mt5=m2, running=lambda x: True) == 3 and "nothing read" in json.load(open(p, encoding="utf-8"))["status"] and m2.closed,
              "a wrong login is refused and the connection closed")
        check(worker("cent", p, mt5=M(), running=lambda x: False) == 2 and "not running" in json.load(open(p, encoding="utf-8"))["status"],
              "a terminal that is not running is never initialized")
        check(worker("robo", p, mt5=M(), running=lambda x: True) == 0, "the expected login is read")
        raw = {"robo": json.load(open(p, encoding="utf-8")), "cent": {"status": "not running"}, "alfa": {"status": "not running"}}
    full = assemble(raw, rates, "2026-11-04 23:00:00")
    txt = render(full)
    check(txt.splitlines()[0].startswith("ПРОИСХОЖДЕНИЕ") and "NOT READ" in txt and "4.72" in txt, "render: provenance first, unread terminals named, markup shown")
    check(not any(ch in txt for ch in (chr(0x2212), chr(0xD7), chr(0x2248), chr(0x2264), chr(0x2265), chr(0xB1))), "render: ASCII math only")
    print("self-test: %d failures" % len(fails))
    for f in fails:
        print("  FAIL", f)
    return 1 if fails else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--census", action="store_true")
    ap.add_argument("--stamp", default=None, help="the time from `date`, for the provenance line")
    ap.add_argument("--worker", nargs=2, metavar=("KEY", "OUT"))
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.worker:
        return worker(a.worker[0], a.worker[1])
    if a.census:
        return census(a.stamp or dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S (python clock)"))
    ap.error("one of --census, --self-test")


if __name__ == "__main__":
    raise SystemExit(main())
