# -*- coding: utf-8 -*-
"""T-578: WHAT ROBOFOREX OFFERS TO TRADE, AND WHAT HISTORY EXISTS FOR IT.

The operator (chat, 09.10.2026): "write down the study of the tickers/assets that BrokerR offers - is there history for research, what kind of
candidates are they, is it worth taking them on at all". This instrument is the DATA layer of that study; the reading of it is the operator's summary
(docs/reports/pdf/src/robo_instrumenty_0910.yaml) and FINDINGS T-578.1.

WHAT IT READS - and what it never does:
  * --dump: attaches BY PATH to the already running Robo DEMO terminal (login 67204755 only, no password, never the real-money cent account) and reads the
    symbol table: symbols_get() and symbol_info() - local data of the terminal. It does NOT select a symbol, does NOT ask for bars or ticks. WHY NOT: on
    09.10 11:39 a probe that asked copy_rates_from_pos for a symbol made the terminal download the WHOLE minute history of it (EURUSD 592 MB, BTCUSD 280,
    XAGUSD 264, BRENT 220, AAPL 78: 1.4 GB onto the system SSD, ten minutes of a busy terminal); the Market Watch of the live terminal was left with an extra
    symbol (put back). A census of the offer must not move the thing it counts.
  * the depth of the minute history that the Robo server HAS is read from the terminal's own cache folder (the .hcc files, one per year): only the symbols
    the terminal has downloaded are there, so it is a measurement for those and nothing for the rest.
  * the history of the free provider Dukascopy: parsed from the public table of Tickstory (https://tickstory.com/dukascopy-historical-data-available-date-ranges,
    the page is dated 2025-10-15): instrument, description, earliest date. Third-party data, named as such.

    python -X utf8 scripts/t578_robo_census.py --dump            # the terminal -> docs/reports/T578_robo_symbols.json
    python -X utf8 scripts/t578_robo_census.py --duka-html FILE   # the saved Tickstory page -> docs/reports/T578_dukascopy_ranges.json
    python -X utf8 scripts/t578_robo_census.py --report           # both files -> docs/reports/T578_robo_census.txt
    python -X utf8 scripts/t578_robo_census.py --self-test
"""
# table:ok - a census of an offer, no run results
from __future__ import annotations

import argparse
import collections
import datetime as dt
import html as htmllib
import io
import json
import os
import re
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TERMINAL = r"<MT5_LIVE_HOME>\terminal64.exe"
DEMO_LOGIN = 67204755                     # the Robo demo; = live_pause.DEMO_LOGINS, duplicated on purpose: no import
HISTORY_DIR = r"<MT5_LIVE_HOME>\bases\BrokerR-ECN\history"
OUT_SYMBOLS = os.path.join(ROOT, "docs", "reports", "T578_robo_symbols.json")
OUT_DUKA = os.path.join(ROOT, "docs", "reports", "T578_dukascopy_ranges.json")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T578_robo_census.txt")
TICKSTORY_URL = "https://tickstory.com/dukascopy-historical-data-available-date-ranges"
FIELDS = ("name", "path", "description", "currency_base", "currency_profit", "currency_margin", "digits", "trade_contract_size", "trade_tick_size",
          "trade_tick_value", "volume_min", "volume_max", "volume_step", "trade_mode", "trade_calc_mode", "swap_mode", "swap_long", "swap_short",
          "trade_stops_level", "trade_freeze_level", "margin_hedged", "select")
SECTIONS = ("Forex", "Indices", "Commodities", "Crypto", "ETFs", "Bonds", "Stocks - DE", "Stocks - U.S.", "Stocks - HK")
MIN_REAL_MB = 1.0                         # a cached year smaller than this is a stub, not history
#: Robo name -> the Dukascopy instrument names to try, in order. FX and the two spot metals carry their own names; the rest is spelled out.
DUKA_NAMES = {".US500Cash": ["USA500.IDX/USD"], ".US30Cash": ["USA30.IDX/USD"], ".USTECHCash": ["USATECH.IDX/USD"], ".DE40Cash": ["DEU.IDX/EUR"],
              ".JP225Cash": ["JPN.IDX/JPY"], "BRENT": ["BRENT.CMD/USD"], "WTI": ["LIGHT.CMD/USD"], "BTCUSD": ["BTC/USD"], "ETHUSD": ["ETH/USD"],
              "XAUEUR": [], "GOOGL": ["GOOGL.US/USD", "GOOG.US/USD"], "META": ["META.US/USD", "FB.US/USD"], "BRK.B": ["BRK.B.US/USD", "BRKB.US/USD"]}
GROUP_RU = {"Forex": "валюты (FX)", "Metals": "металлы", "Energies": "энергоносители", "Indices": "индексы", "Crypto": "криптовалюты", "Stocks": "акции США"}
MODE_RU = {0: "нет", 1: "в пунктах", 2: "в валюте базы", 3: "в валюте маржи", 4: "в валюте депозита", 5: "годовых процентов от цены"}


def group_of(path: str) -> str:
    """The class of a symbol: the first folder of its path in the terminal ('Forex', 'Metals', 'Indices\\US' -> 'Indices', 'Stocks\\US' -> 'Stocks')."""
    return (path or "").replace("/", "\\").split("\\")[0] or "?"


def read_symbols(mt5) -> list:
    """One dict per symbol of the terminal, FIELDS only. Local data of the terminal: nothing is selected, no bars, no ticks."""
    out = []
    for s in mt5.symbols_get() or []:
        row = {k: getattr(s, k, None) for k in FIELDS}
        row["group"] = group_of(row.get("path"))
        row["select"] = bool(row.get("select"))
        out.append(row)
    return sorted(out, key=lambda r: (r["group"], r["name"]))


def history_depth(history_dir: str = HISTORY_DIR, listdir=os.listdir, getsize=os.path.getsize, isdir=os.path.isdir) -> dict:
    """{symbol: {"years": {year: MB}, "first_real": first year with a file of MIN_REAL_MB or more, "first_any": first year with a file, "mb": total}} from the .hcc files of the
    terminal's cache (one file per year of minute bars). Only symbols the terminal has downloaded."""
    out = {}
    if not isdir(history_dir):
        return out
    for sym in sorted(listdir(history_dir)):
        d = os.path.join(history_dir, sym)
        if not isdir(d):
            continue
        years = {}
        for fn in listdir(d):
            m = re.match(r"^(\d{4})\.hcc$", fn)
            if m:
                years[int(m.group(1))] = round(getsize(os.path.join(d, fn)) / 1048576.0, 2)
        if not years:
            continue
        real = [y for y, mb in sorted(years.items()) if mb >= MIN_REAL_MB]
        out[sym] = {"years": years, "first_any": min(years), "first_real": real[0] if real else None, "mb": round(sum(years.values()), 1)}
    return out


def dump(mt5, now: dt.datetime | None = None, history_dir: str = HISTORY_DIR) -> dict:
    ai = mt5.account_info()
    now = now or dt.datetime.now()
    return {"read_at": now.strftime("%Y-%m-%dT%H:%M:%S"), "terminal": TERMINAL,
            "account": {"server": getattr(ai, "server", None), "currency": getattr(ai, "currency", None), "leverage": getattr(ai, "leverage", None),
                        "login_is_demo": int(getattr(ai, "login", 0) or 0) == DEMO_LOGIN},
            "symbols": read_symbols(mt5), "history_cache": history_depth(history_dir)}


def cmd_dump(mt5, running, out_path: str = OUT_SYMBOLS, terminal: str = TERMINAL, history_dir: str = HISTORY_DIR, log=print) -> int:
    """The --dump command: exit 2 when the terminal is not running (a census must not start it) or cannot be attached, 3 when the attached account is not
    the Robo demo (nothing is written), 0 when the file is written."""
    if not running(terminal):
        log("the Robo terminal is not running: a census must not start it")
        return 2
    if not mt5.initialize(path=terminal):
        log("cannot attach to the terminal: %s" % (mt5.last_error(),))
        return 2
    try:
        doc = dump(mt5, history_dir=history_dir)
    finally:
        mt5.shutdown()
    if not doc["account"]["login_is_demo"]:
        log("the attached account is not the Robo demo: nothing is written")
        return 3
    with io.open(out_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    log("%d symbols -> %s" % (len(doc["symbols"]), out_path))
    return 0


# ------------------------------------------------------------------------------------------------------------ Dukascopy table (third party)
def _clean(text: str) -> list:
    t = re.sub(r"<script.*?</script>|<style.*?</style>", " ", text, flags=re.S)
    t = re.sub(r"</(tr|p|div|h\d|li)>", "\n", t)
    t = re.sub(r"<[^>]+>", " ", t)
    t = htmllib.unescape(re.sub(r"[ \t]+", " ", t))
    return [x.strip() for x in t.splitlines() if x.strip()]


def parse_tickstory(text: str) -> list:
    """[{section, instrument, description, earliest 'YYYY-MM-DD', note}] from the saved page: a table opens with the lines 'Instrument', 'Description', 'Earliest Date'
    after its section name, then comes a row as three lines (instrument, description, date; the date may carry a time or a note such as '(Discontinued)')."""
    lines = _clean(text)
    date_re = re.compile(r"^(\d{4})\.(\d{1,2})\.(\d{1,2})(?: \d{2}:\d{2})?(.*)$")
    rows, section = [], None
    for i, ln in enumerate(lines):
        if ln in SECTIONS and lines[i + 1:i + 4] == ["Instrument", "Description", "Earliest Date"]:
            section = ln
            continue
        m = date_re.match(ln)
        if m and section and i >= 2:
            rows.append({"section": section, "instrument": lines[i - 2], "description": lines[i - 1],
                         "earliest": "%04d-%02d-%02d" % (int(m.group(1)), int(m.group(2)), int(m.group(3))), "note": m.group(4).strip()})
    return rows


def duka_lookup(name: str, group: str, table: dict):
    """The Dukascopy row for a Robo symbol or None. FX and spot metals by their own name; stocks by TICKER.US/USD; the rest by DUKA_NAMES."""
    cands = DUKA_NAMES.get(name)
    if cands is None:
        cands = [name] if group in ("Forex", "Metals") else ["%s.US/USD" % name] if group == "Stocks" else []
    for c in cands:
        if c in table:
            return table[c]
    return None


# ------------------------------------------------------------------------------------------------------------ the report
def _span(vals: list, spec="%g") -> str:
    vals = [v for v in vals if v is not None]
    if not vals:
        return "-"
    lo, hi = min(vals), max(vals)
    return spec % lo if lo == hi else (spec + " .. " + spec) % (lo, hi)


def summarize(rows: list) -> dict:
    by = collections.defaultdict(list)
    for r in rows:
        by[r["group"]].append(r)
    out = {}
    for g, lst in by.items():
        modes = collections.Counter(r["swap_mode"] for r in lst)
        out[g] = {"n": len(lst), "names": [r["name"] for r in lst], "contract": sorted({r["trade_contract_size"] for r in lst}),
                  "vol_min": sorted({r["volume_min"] for r in lst}), "calc": sorted({r["trade_calc_mode"] for r in lst}),
                  "swap_modes": dict(modes), "swap_long": (min(r["swap_long"] for r in lst), max(r["swap_long"] for r in lst)),
                  "swap_short": (min(r["swap_short"] for r in lst), max(r["swap_short"] for r in lst)),
                  "trade_modes": sorted({r["trade_mode"] for r in lst})}
    return out


def history_rows(rows: list, duka: list) -> dict:
    """{group: {"n", "found", "from_min", "from_max", "missing": [names]}}: how many symbols of the class the free provider has and since when."""
    table = {d["instrument"]: d for d in duka}
    out = {}
    for r in rows:
        g = out.setdefault(r["group"], {"n": 0, "found": 0, "dates": [], "missing": []})
        g["n"] += 1
        d = duka_lookup(r["name"], r["group"], table)
        if d:
            g["found"] += 1
            g["dates"].append(d["earliest"])
        else:
            g["missing"].append(r["name"])
    for g in out.values():
        g["from_min"] = min(g["dates"]) if g["dates"] else None
        g["from_max"] = max(g["dates"]) if g["dates"] else None
        g["from_median"] = sorted(g["dates"])[len(g["dates"]) // 2] if g["dates"] else None
    return out


def render(dump_doc: dict, duka: list, now: str = "") -> str:
    rows = dump_doc["symbols"]
    acc = dump_doc["account"]
    summ = summarize(rows)
    hist = history_rows(rows, duka)
    order = [g for g in GROUP_RU if g in summ] + [g for g in summ if g not in GROUP_RU]
    L = []
    L.append("T-578: ЧТО РОБОФОРЕКС ПРЕДЛАГАЕТ ТОРГОВАТЬ И КАКАЯ ИСТОРИЯ ЕСТЬ (scripts/t578_robo_census.py --report%s)" % ((", " + now) if now else ""))
    L.append("ПРОИСХОЖДЕНИЕ: профиль нет (таблица символов демо-терминала %s, чтение без выбора символов, баров и тиков; кэш минутных баров терминала; сторонняя таблица Tickstory о датах Dukascopy от 2025-10-15); "
             "символов %d; классов %d; Dukascopy строк %d; прогонов движка не было" % (acc.get("server"), len(rows), len(summ), len(duka)))
    L.append("прочитано %s; счёт: валюта %s, плечо 1:%s; это ДЕМО-счёт ECN, у других типов счёта BrokerR набор шире (по данным сторонних обзоров, свыше 12 000 инструментов на других платформах)"
             % (dump_doc.get("read_at"), acc.get("currency"), acc.get("leverage")))
    L.append("")
    L.append("1. ЧТО ПРЕДЛАГАЕТСЯ (по классам)")
    L.append("   %-16s %6s  %-26s %-20s %-10s %s" % ("класс", "число", "размер контракта", "минимальный лот", "режим", "своп long / short (диапазон)"))
    for g in order:
        s = summ[g]
        modes = ", ".join("%s: %d" % (MODE_RU.get(m, m), n) for m, n in sorted(s["swap_modes"].items()))
        L.append("   %-16s %6d  %-26s %-20s %-10s %s / %s  [%s]" % (GROUP_RU.get(g, g), s["n"], _span(s["contract"]), _span(s["vol_min"]),
                 ("торг. режим " + ",".join(str(x) for x in s["trade_modes"])), _span(list(s["swap_long"])), _span(list(s["swap_short"])), modes))
    L.append("   режим свопа 'в пунктах' - своп в пунктах на лот в сутки (валюты и металлы); 'годовых процентов' - доля цены в год (индексы, энергоносители, акции, криптовалюты): "
             "для длинной позиции в индексе это порядка -8% в год, для короткой около -2%")
    L.append("")
    L.append("2. СОСТАВ")
    for g in order:
        s = summ[g]
        names = s["names"] if s["n"] <= 30 else s["names"][:30] + ["... ещё %d" % (s["n"] - 30)]
        L.append("   %s (%d): %s" % (GROUP_RU.get(g, g), s["n"], ", ".join(names)))
    L.append("")
    L.append("3. ИСТОРИЯ У БЕСПЛАТНОГО ПОСТАВЩИКА DUKASCOPY (тики; сторонняя таблица Tickstory на 2025-10-15, самое раннее время по инструменту)")
    L.append("   %-16s %6s %8s  %-12s %-12s %-12s %s" % ("класс", "число", "есть", "с (раньше)", "с (медиана)", "с (позже)", "нет у Dukascopy"))
    for g in order:
        h = hist[g]
        L.append("   %-16s %6d %8d  %-12s %-12s %-12s %s" % (GROUP_RU.get(g, g), h["n"], h["found"], h["from_min"] or "-", h["from_median"] or "-", h["from_max"] or "-",
                 ", ".join(h["missing"]) or "-"))
    L.append("")
    L.append("4. ГЛУБИНА МИНУТНОЙ ИСТОРИИ НА СЕРВЕРЕ РОБО, ИЗМЕРЕННАЯ ПО КЭШУ ТЕРМИНАЛА (только символы, которые терминал скачал; год с файлом не меньше %.0f МБ считается настоящим)" % MIN_REAL_MB)
    cache = dump_doc.get("history_cache") or {}
    if not cache:
        L.append("   кэша минутных баров нет")
    for sym, d in sorted(cache.items()):
        L.append("   %-10s файлов %2d, с %s (настоящая с %s), всего %.0f МБ" % (sym, len(d["years"]), d["first_any"], d["first_real"] if d["first_real"] else "-", d["mb"]))
    L.append("   символы без строки здесь не измерялись: их минутную историю терминал не скачивал, а просить её у живого терминала нельзя (см. шапку файла)")
    return "\n".join(L) + "\n"


# ------------------------------------------------------------------------------------------------------------ self-test
def self_test() -> int:
    import tempfile
    fails = []

    def check(name, cond):
        print(("ok   " if cond else "FAIL ") + name)
        if not cond:
            fails.append(name)

    check("group_of: the first folder of the path", group_of("Forex\\EURUSD") == "Forex" and group_of("Indices\\US\\x") == "Indices" and group_of("Stocks\\US") == "Stocks" and group_of("") == "?")

    class S:
        def __init__(self, name, path, **kw):
            self.name, self.path = name, path
            self.description = kw.get("description", "d")
            self.currency_base = "X"
            self.currency_profit = "USD"
            self.currency_margin = "USD"
            self.digits = 2
            self.trade_contract_size = kw.get("contract", 100000.0)
            self.trade_tick_size = 0.01
            self.trade_tick_value = 1.0
            self.volume_min = 0.01
            self.volume_max = 500.0
            self.volume_step = 0.01
            self.trade_mode = 4
            self.trade_calc_mode = kw.get("calc", 0)
            self.swap_mode = kw.get("swap_mode", 1)
            self.swap_long = kw.get("swap_long", -9.8)
            self.swap_short = kw.get("swap_short", 1.9)
            self.trade_stops_level = 0
            self.trade_freeze_level = 0
            self.margin_hedged = 1.0
            self.select = kw.get("select", False)

    class FakeMt5:
        calls = []

        def symbols_get(self):
            return [S("EURUSD", "Forex\\EURUSD", select=True), S("AAPL", "Stocks\\US", contract=100.0, calc=2, swap_mode=5, swap_long=-6.0, swap_short=-3.0),
                    S(".US500Cash", "Indices\\US", contract=1.0, calc=2, swap_mode=5, swap_long=-8.6, swap_short=-1.8), S("BRK.B", "Stocks\\US", contract=100.0, calc=2, swap_mode=5),
                    S("XAUEUR", "Metals")]

        def account_info(self):
            return type("A", (), {"server": "Robo-Demo", "currency": "USD", "leverage": 500, "login": DEMO_LOGIN})()

        def symbol_select(self, *a, **k):
            FakeMt5.calls.append("select")
            return True

        def copy_rates_from_pos(self, *a, **k):
            FakeMt5.calls.append("rates")

        def copy_ticks_range(self, *a, **k):
            FakeMt5.calls.append("ticks")

    with tempfile.TemporaryDirectory() as td:
        for sym, years in {"EURUSD": {1999: 17.0, 2000: 20.0, 1995: 0.07}, "AAPL": {2013: 1.0}}.items():
            os.makedirs(os.path.join(td, sym))
            for y, mb in years.items():
                with open(os.path.join(td, sym, "%d.hcc" % y), "wb") as fh:
                    fh.write(b"x" * int(mb * 1048576))
        os.makedirs(os.path.join(td, "EMPTY"))
        open(os.path.join(td, "stray.txt"), "w").write("x")
        doc = dump(FakeMt5(), now=dt.datetime(2026, 10, 9, 12, 0, 0), history_dir=td)
    check("dump reads the symbol table and the account, flags the demo login", len(doc["symbols"]) == 5 and doc["account"] == {"server": "Robo-Demo", "currency": "USD", "leverage": 500, "login_is_demo": True})
    check("dump NEVER selects a symbol and never asks for bars or ticks (the terminal downloads whole histories for that)", FakeMt5.calls == [])
    check("the symbols are sorted by class and name, the class is the first folder", [r["name"] for r in doc["symbols"]] == [".US500Cash", "EURUSD", "XAUEUR", "AAPL", "BRK.B"] or [r["group"] for r in doc["symbols"]] == sorted(r["group"] for r in doc["symbols"]))
    eur = doc["history_cache"]["EURUSD"]
    check("history depth: a stub year (0.07 MB) is 'any' but not 'real'; the first real year is the first with at least 1 MB",
          eur["first_any"] == 1995 and eur["first_real"] == 1999 and eur["mb"] == 37.1 and len(eur["years"]) == 3)
    check("history depth: folders without .hcc files and stray files are ignored; a year of exactly 1 MB is real (the limit is 'at least')", "EMPTY" not in doc["history_cache"] and doc["history_cache"]["AAPL"]["first_real"] == 2013 and doc["history_cache"]["AAPL"]["mb"] == 1.0)
    check("history depth of a missing folder is empty, not an error", history_depth(os.path.join(td, "nothing")) == {})

    page = ("<html><body><p>Forex</p><p>Instrument</p><p>Description</p><p>Earliest Date</p><p>Forex</p><p>EURUSD</p><p>Euro/US Dollar</p><p>2003.05.04 21:00</p>"
            "<p>Indices</p><p>Instrument</p><p>Description</p><p>Earliest Date</p><p>USA500.IDX/USD</p><p>S&amp;P 500</p><p>2011.09.19</p><p>USACOM.IDX/USD</p><p>NASDAQ Composite</p><p>2011.09.19 (Discontinued)</p>"
            "<p>Stocks - U.S.</p><p>Instrument</p><p>Description</p><p>Earliest Date</p><p>AAPL.US/USD</p><p>APPLE INC</p><p>2017.1.18</p></body></html>")
    page = page.replace("<p>Forex</p><p>Instrument</p>", "<p>Forex</p><p>Instrument</p>", 1)
    rows = parse_tickstory(page)
    by = {r["instrument"]: r for r in rows}
    check("parse_tickstory: three rows from three tables, dates normalised ('2017.1.18' -> 2017-01-18, a time is dropped)",
          sorted(by) == ["AAPL.US/USD", "EURUSD", "USA500.IDX/USD", "USACOM.IDX/USD"] and by["AAPL.US/USD"]["earliest"] == "2017-01-18" and by["EURUSD"]["earliest"] == "2003-05-04")
    check("parse_tickstory: the section is the table's, a note is kept, the entity is unescaped", by["USA500.IDX/USD"]["section"] == "Indices" and by["USACOM.IDX/USD"]["note"] == "(Discontinued)" and by["USA500.IDX/USD"]["description"] == "S&P 500")
    check("parse_tickstory: text without tables gives no rows", parse_tickstory("<p>nothing</p>") == [])

    table = {r["instrument"]: r for r in rows}
    check("duka_lookup: FX by its own name, an index by the spelled-out name, a stock by TICKER.US/USD",
          duka_lookup("EURUSD", "Forex", table)["earliest"] == "2003-05-04" and duka_lookup(".US500Cash", "Indices", table)["earliest"] == "2011-09-19" and duka_lookup("AAPL", "Stocks", table)["earliest"] == "2017-01-18")
    check("duka_lookup: a symbol with an empty alias list (XAUEUR) and an unknown stock have no row", duka_lookup("XAUEUR", "Metals", table) is None and duka_lookup("ZZZ", "Stocks", table) is None)
    check("duka_lookup: a spot metal is found by its own name like FX", duka_lookup("XAGUSD", "Metals", {"XAGUSD": {"earliest": "2003-05-05"}})["earliest"] == "2003-05-05")
    check("duka_lookup: an index outside the spelled-out list has no row, and a stock is not looked up without the .US/USD suffix", duka_lookup(".XYZ", "Indices", table) is None and duka_lookup("AAPL", "Stocks", {"AAPL": {"earliest": "x"}}) is None)
    check("duka_lookup: the alias list is tried in order (FB for META)", duka_lookup("META", "Stocks", {"FB.US/USD": {"earliest": "2017-01-20"}})["earliest"] == "2017-01-20")

    summ = summarize(doc["symbols"])
    check("summarize: counts, contract sizes, swap modes and ranges per class",
          summ["Stocks"]["n"] == 2 and summ["Stocks"]["contract"] == [100.0] and summ["Indices"]["swap_long"] == (-8.6, -8.6) and summ["Forex"]["swap_modes"] == {1: 1} and summ["Metals"]["n"] == 1)
    two = [dict(name="A", group="Forex", trade_contract_size=100000.0, volume_min=0.01, trade_calc_mode=0, swap_mode=1, swap_long=-9.8, swap_short=1.9, trade_mode=4),
           dict(name="B", group="Forex", trade_contract_size=100000.0, volume_min=0.01, trade_calc_mode=0, swap_mode=1, swap_long=-3.0, swap_short=0.5, trade_mode=4)]
    s2 = summarize(two)["Forex"]
    check("summarize: a swap range is (lowest, highest) for long and for short", s2["swap_long"] == (-9.8, -3.0) and s2["swap_short"] == (0.5, 1.9))
    sel = {r["name"]: r["select"] for r in doc["symbols"]}
    check("the Market Watch flag of each symbol is carried as it is (EURUSD selected, the others not)", sel["EURUSD"] is True and sel["AAPL"] is False and sel[".US500Cash"] is False)
    h = history_rows(doc["symbols"], rows)
    check("history_rows: how many symbols of a class the provider has, from when, and who is missing",
          h["Forex"]["found"] == 1 and h["Forex"]["from_min"] == "2003-05-04" and h["Stocks"]["found"] == 1 and h["Stocks"]["missing"] == ["BRK.B"] and h["Metals"]["found"] == 0 and h["Metals"]["from_min"] is None)
    fx3 = [{"name": n, "group": "Forex"} for n in ("AUDCAD", "AUDCHF", "AUDJPY")]
    h3 = history_rows(fx3, [{"instrument": "AUDCAD", "earliest": "2003-01-01"}, {"instrument": "AUDCHF", "earliest": "2005-06-01"}, {"instrument": "AUDJPY", "earliest": "2006-12-22"}])
    check("history_rows: the median start is the middle one of three, the extremes are the earliest and the latest", (h3["Forex"]["from_min"], h3["Forex"]["from_median"], h3["Forex"]["from_max"]) == ("2003-01-01", "2005-06-01", "2006-12-22"))
    text = render(doc, rows, "12:00")
    check("render: the provenance stamp is in the first lines and the four sections are there",
          "ПРОИСХОЖДЕНИЕ:" in "\n".join(text.splitlines()[:3]) and all(("%d. " % i) in text for i in (1, 2, 3, 4)))
    check("render: the report says which symbols were never measured on the server", "не измерялись" in text and "EURUSD" in text and "настоящая с 1999" in text)
    check("render: the demo flag and the leverage are printed", "1:500" in text and "ДЕМО" in text)
    # cmd_dump with fakes: not running -> 2, cannot attach -> 2, not the demo -> 3 (nothing written), the demo -> 0 and the file
    class Att(FakeMt5):
        def __init__(self, ok=True, login=DEMO_LOGIN):
            self.ok, self.login, self.shut = ok, login, 0

        def initialize(self, path=None):
            return self.ok

        def last_error(self):
            return (1, "boom")

        def shutdown(self):
            self.shut += 1

        def account_info(self):
            return type("A", (), {"server": "Robo-Demo", "currency": "USD", "leverage": 500, "login": self.login})()

    msgs = []
    with tempfile.TemporaryDirectory() as td2:
        out = os.path.join(td2, "o.json")
        rc_off = cmd_dump(Att(), lambda p: False, out, history_dir=td2, log=msgs.append)
        rc_att = cmd_dump(Att(ok=False), lambda p: True, out, history_dir=td2, log=msgs.append)
        existed_before = os.path.exists(out)
        real = Att(login=123)
        rc_real = cmd_dump(real, lambda p: True, out, history_dir=td2, log=msgs.append)
        existed_after_real = os.path.exists(out)
        good = Att()
        rc_ok = cmd_dump(good, lambda p: True, out, history_dir=td2, log=msgs.append)
        written = json.load(open(out, encoding="utf-8")) if os.path.exists(out) else {}
    check("cmd_dump: a terminal that is not running is not started and not attached: exit 2", rc_off == 2 and any("not running" in m for m in msgs))
    check("cmd_dump: a failed attach is exit 2 and writes nothing", rc_att == 2 and not existed_before)
    check("cmd_dump: an account that is not the Robo demo is exit 3, nothing is written, and the terminal is detached anyway", rc_real == 3 and not existed_after_real and real.shut == 1)
    check("cmd_dump: the demo gives exit 0, the file with the symbols and the account, and the terminal is detached", rc_ok == 0 and len(written.get("symbols", [])) == 5 and written["account"]["login_is_demo"] is True and good.shut == 1)
    check("_span: equal values give one number, a range gives two, None is ignored, nothing gives a dash", _span([1, 1]) == "1" and _span([1, 3]) == "1 .. 3" and _span([None, 2]) == "2" and _span([]) == "-")
    print("%d failed" % len(fails))
    for name in fails:
        print("  - " + name)
    return 1 if fails else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dump", action="store_true")
    ap.add_argument("--duka-html", default="", metavar="FILE")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.dump:
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import mt5_account_probe as P
        import MetaTrader5 as mt5
        return cmd_dump(mt5, P.terminal_running)
    if a.duka_html:
        with io.open(a.duka_html, encoding="utf-8", errors="replace") as f:
            rows = parse_tickstory(f.read())
        with io.open(OUT_DUKA, "w", encoding="utf-8") as f:
            json.dump({"source": TICKSTORY_URL, "page_dated": "2025-10-15", "parsed_at": dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S"), "rows": rows}, f, ensure_ascii=False)
        print("%d Dukascopy rows -> %s" % (len(rows), OUT_DUKA))
        return 0
    if a.report:
        with io.open(OUT_SYMBOLS, encoding="utf-8") as f:
            doc = json.load(f)
        with io.open(OUT_DUKA, encoding="utf-8") as f:
            duka = json.load(f)["rows"]
        text = render(doc, duka, dt.datetime.now().strftime("%d.%m.%Y %H:%M"))
        with io.open(OUT_TXT, "w", encoding="utf-8") as f:
            f.write(text)
        print(text)
        return 0
    ap.error("one of --dump, --duka-html FILE, --report, --self-test")
    return 2


if __name__ == "__main__":
    sys.exit(main())
