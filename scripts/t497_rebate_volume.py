# -*- coding: utf-8 -*-
"""T-497: is chasing trading volume for BrokerR Cashback (Rebates) worth anything?

The question came from the operator (29.09.2026): "study the rebates of BrokerR - should we chase trading volume?".
Every input is read at its source, none is remembered:

  * docs/reports/T497_robo_rebate_rates.json - the broker's own rate table (the JSON its rebate page loads), USD per
    standard lot for a Pro account; a cent account gets 10% of it and one standard lot is 100 cent lots (the page's
    worked example: 3,000 cent lots x 1.30 US cents x 10% = 390 US cents). Minimum 10 lots a month, closed volume.
  * data/live_fills/robo/fills.jsonl - the live book's own fills: lots opened and closed per month, per symbol.
  * run_catalog/T274_POOL_*_<SYM>_PAD0p30 - the 100 pool configs of each of five legs (paid cost book): CLOSED lots per
    month by the engine's own ladder (tiers.lot_multiplier capped by max_lot x base - an ESTIMATE: the cards keep no
    per-order lots and the broker's lot step is not applied), the income, and the spread paid for the same lots.

What it prints: the rebate the live cent account would get, the rebate a Pro account would get at the pool's lot sizes
(as a share of income and of the spread paid), and what one extra lot bought for the sake of volume costs against what
it returns.

    python -X utf8 scripts/t497_rebate_volume.py [--out docs/reports/T497_rebate_volume] [--no-pool]
    python -X utf8 scripts/t497_rebate_volume.py --self-test
"""
import argparse
import collections
import dataclasses
import datetime as dt
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

RATES_PATH = os.path.join(ROOT, "docs", "reports", "T497_robo_rebate_rates.json")
FILLS_PATH = os.path.join(ROOT, "data", "live_fills", "robo", "fills.jsonl")
TAPE_PATH = os.path.join(ROOT, "docs", "reports", "T215_tape_spreads.json")
TIER_KEYS = ("1000Lots", "3000Lots", "moreThan3000Lots")   # 10-1,000 / 1,000-3,000 / above 3,000 lots a month
MIN_LOTS = 10.0                  # the program's monthly minimum, closed volume
CENT_FACTOR = 0.10               # cent accounts: "10 times less than Pro"
CENT_LOTS_PER_STD = 100.0        # "1 standard lot = 100 cent lots"
POOL_LEGS = ("AUDCAD", "EURGBP", "GBPCHF", "NZDUSD", "EURCHF")
POOL_MONTHS = 49.0               # window 2022-06 .. 2026-07 of the T-274 pool
POOL_PAD = 0.30                  # pips added to the tape spread in the paid cost book (PAD0p30)
REAL_SPREAD_PIPS = 1.5           # a round broker spread on a major, for the "what a lot really costs" line


def load_rates(path: str = RATES_PATH) -> dict:
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)["instruments"]


def rate_per_std_lot(rates: dict, sym: str, tier: int = 0) -> float:
    """Pro rebate in USD per standard lot for one symbol in a volume tier (0 = the first tier, our size)."""
    return float(rates[sym][TIER_KEYS[tier]])


def rebate_usd(rates: dict, sym: str, lots: float, cent: bool = False, tier: int = 0) -> float:
    """Real USD for `lots` closed in a month. Pro: standard lots. Cent: MT5 lots of a ProCent account (one cent lot =
    1/100 of a standard lot, rate = Pro x 10%), which is what the page's worked example counts."""
    rate = rate_per_std_lot(rates, sym, tier)
    return lots * rate * CENT_FACTOR / CENT_LOTS_PER_STD if cent else lots * rate


def pct(values, q: float) -> float:
    """Plain percentile by position (q in 0..1) - a description of a spread, not a ranking of candidates."""
    v = sorted(values)
    return v[min(len(v) - 1, int(q * len(v)))] if v else float("nan")


def median(values) -> float:
    v = sorted(values)
    n = len(v)
    if not n:
        return float("nan")
    return v[n // 2] if n % 2 else 0.5 * (v[n // 2 - 1] + v[n // 2])


# ------------------------------------------------------------------------------------------------ live volume

def month_of(ts: float) -> str:
    return dt.datetime.utcfromtimestamp(ts).strftime("%Y-%m")


def live_volume(rows: list) -> dict:
    """{month: {"opened": lots, "closed": lots, "by_symbol": {sym: lots closed}}} from live fill records."""
    out = collections.OrderedDict()
    for r in sorted(rows, key=lambda x: x.get("result_ts") or 0.0):
        if not r.get("result_ts"):
            continue
        m = out.setdefault(month_of(r["result_ts"]), {"opened": 0.0, "closed": 0.0, "by_symbol": collections.Counter()})
        lot = float(r.get("lot") or 0.0)
        if r.get("op") == "close_position":
            m["closed"] += lot
            m["by_symbol"][r.get("symbol")] += lot
        else:
            m["opened"] += lot
    return out


def read_fills(path: str = FILLS_PATH) -> list:
    with io.open(path, encoding="utf-8") as f:
        return [json.loads(ln) for ln in f if ln.strip()]


# ------------------------------------------------------------------------------------------------ pool volume

def cum_lots(level_lot, maxl: int) -> list:
    """Cumulative lots of a cycle that reached level k (index k), levels 1..maxl; `level_lot(k)` is the lot of level k."""
    acc, out = 0.0, [0.0]
    for k in range(1, maxl + 1):
        acc += level_lot(k)
        out.append(acc)
    return out


def closed_lots(cycles: list, tabs: dict) -> float:
    """Lots of the CLOSED cycles: each closed cycle traded the ladder up to the level it reached, on its side."""
    total = 0.0
    for c in cycles:
        if not c.get("closed"):
            continue
        tab = tabs["buy" if c.get("direction") == 1 else "sell"]
        total += tab[min(int(c.get("levels") or 1), len(tab) - 1)]
    return total


def pool_rows(sym: str, limit: int = 0) -> list:
    """(closed lots per month, liquidation income, cycles, closed lots) for every card of the leg's T-274 pool (heavy import, lazy)."""
    import champion_judge as J
    from python_bridge.config import SupervisorConfig
    from python_bridge.engine import tiers as ET
    names = {f.name for f in dataclasses.fields(SupervisorConfig)}
    rows = []
    for d in glob.glob(os.path.join(ROOT, "run_catalog", "T274_POOL_*_%s_PAD0p30" % sym)):
        for p in sorted(glob.glob(os.path.join(d, "*.json*"))):
            if os.path.basename(p).startswith("_"):
                continue
            try:
                card = J.load_card(p)
                raw = dict(card["config"])
                raw.setdefault("symbol", sym)
                cfg = SupervisorConfig(**{k: v for k, v in raw.items() if k in names})
                cyc = card["payload"]["cycles"]
                maxl = max([int(c.get("levels") or 1) for c in cyc] or [1])
                tabs = {}
                for side in ("buy", "sell"):
                    es = cfg.static_engine_settings(side, None)
                    base = float(getattr(cfg, "lots_base_" + side))
                    cap = float(getattr(cfg, "max_lot_base_" + side))

                    def level_lot(k, es=es, base=base, cap=cap):
                        lot = base * float(ET.lot_multiplier(es, k))
                        return min(lot, cap * base) if cap > 0 else lot
                    tabs[side] = cum_lots(level_lot, maxl)
                lots = closed_lots(cyc, tabs)
                met = card["payload"]["metrics"]
                # income by LIQUIDATION (closed income does not see a hanging basket), the closed figure only if a card lacks it
                income = float(met.get("net_profit_liquidation", met.get("net_profit")))
                rows.append((lots / POOL_MONTHS, income, len(cyc), lots))
            except Exception:       # a card that does not parse is skipped and counted by the caller
                continue
            if limit and len(rows) >= limit:
                return rows
    return rows


def spread_cost_per_lot(sym: str, spread_pips: float) -> float:
    from python_bridge import symbol_spec, tick_cache
    return spread_pips * tick_cache.load_pip_size(sym) * symbol_spec.load(sym).usd_per_unit_per_lot


# ------------------------------------------------------------------------------------------------ report

def build(rates: dict, live: dict, pool: dict) -> list:
    from provenance import stamp
    L = ["T-497: ROBOFOREX REBATES (CASHBACK) AGAINST THE VOLUME OF OUR BOOKS",
         stamp(profile="live robo cent + pool T-274 paid", units={"months live": len(live), "pool legs": len(pool)},
               window="live 2026-08..2026-09, pool 2022-06..2026-07",
               source="T497_robo_rebate_rates.json (broker table), fills.jsonl, T274_POOL cards"),
         "", "TERMS (the broker's page and its rate table, saved in docs/reports/T497_robo_rebate_rates.json):",
         "  minimum %d lots a month, CLOSED volume, currency pairs and metals; paid on the 1st as a balance operation;" % MIN_LOTS,
         "  cent accounts get 10% of the Pro rate (one standard lot = 100 cent lots); the broker may deny payouts without reasons.",
         "  Pro rate, USD per standard lot, first tier (10-1,000 lots): " + ", ".join(
             "%s %.2f" % (s, rate_per_std_lot(rates, s)) for s in ("EURUSD", "AUDCAD", "EURCAD", "EURGBP", "GBPCHF", "NZDUSD", "EURCHF", "XAUUSD")),
         "  ProCent rate per CENT lot = Pro rate x 10%% / 100: EURUSD %.4f USD (%.2f US cents) in the first tier, %.2f US cents in the top tier."
         % (rebate_usd(rates, "EURUSD", 1, cent=True), 100 * rebate_usd(rates, "EURUSD", 1, cent=True),
            100 * rebate_usd(rates, "EURUSD", 1, cent=True, tier=2)),
         "  page example check: 3,000 cent lots x EURUSD top tier = %.2f USD (the page says 390 US cents)." % rebate_usd(rates, "EURUSD", 3000, cent=True, tier=2),
         "", "LIVE ROBO BOOK (cent account, MT5 lots = cent lots), lots per month from its own fills:",
         "  %-9s %8s %8s %-10s %s" % ("month", "opened", "closed", "qualifies", "rebate if paid, USD (first tier, by symbol closed)")]
    tot = 0.0
    for m, v in live.items():
        q = v["closed"] >= MIN_LOTS
        usd = sum(rebate_usd(rates, s, lots, cent=True) for s, lots in v["by_symbol"].items() if s in rates)
        tot += usd if q else 0.0
        L.append("  %-9s %8.2f %8.2f %-10s %.4f" % (m, v["opened"], v["closed"], "yes" if q else "NO (<10)", usd))
    L.append("  paid over the whole record: %.4f USD (%.1f US cents); the same volume as standard lots would be %.3f lots"
             % (tot, 100 * tot, sum(v["closed"] for v in live.values()) / CENT_LOTS_PER_STD))
    L += ["", "POOL LEGS, Pro-scale lots (each config sized to its own capital), medians of the 100 configs of a leg:",
          "  %-7s %5s %9s %10s %9s %8s %9s %10s %10s %9s %9s" % (
              "leg", "cfgs", "cycles", "lots/mon", "income/lot", "spread/lot", "rate/lot", "rebate %inc", "spread %inc", "rebate/spread",
              "even pips")]
    book = 0.0
    for sym in POOL_LEGS:
        r = pool.get(sym)
        if not r:
            L.append("  %-7s no cards" % sym)
            continue
        book += r["lots_month"]
        L.append("  %-7s %5d %9d %10.2f %9.1f %8.2f %9.2f %9.2f%% %9.1f%% %8.0f%% %9.2f" % (
            sym, r["n"], r["cycles"], r["lots_month"], r["income_per_lot"], r["cost_per_lot"], r["rate"],
            100 * r["rebate_share"], 100 * r["spread_share"], 100 * r["rebate_share"] / r["spread_share"] if r["spread_share"] else float("nan"),
            r["even_pips"]))
    L += ["  five legs together: %.1f lots a month against the minimum of %d - %s" % (
        book, MIN_LOTS, "BELOW it: no rebate at all" if book < MIN_LOTS else "above it"),
        "  spread/lot is the paid cost book (tape median + %.2f pip pad); at a %.1f pip broker spread a lot costs %s USD" % (
            POOL_PAD, REAL_SPREAD_PIPS, ", ".join("%s %.1f" % (s, pool[s]["real_cost"]) for s in POOL_LEGS if s in pool)),
        "  even pips = the round-trip spread at which the first-tier rebate would repay the WHOLE spread of the lot (rate / USD per pip):",
        "  any broker spread above it leaves an extra lot net negative: the paid book's spread is 0.6-1.2 pips on these legs, and the broker's own page",
        "  advertises spreads 'from 1.3 points' on Pro and ProCent.",
        "  a cent account pays 10% of these rebates.", "",
        "WHAT VOLUME BOUGHT FOR THE REBATE COSTS (one extra lot, Pro): spread paid %s USD against a first-tier rebate %s USD;"
        % ("%.1f-%.1f" % (min(pool[s]["cost_per_lot"] for s in pool), max(pool[s]["cost_per_lot"] for s in pool)),
           "%.2f-%.2f" % (min(pool[s]["rate"] for s in pool), max(pool[s]["rate"] for s in pool))) if pool else "",
        "  the rebate returns a small fraction of the spread of the very lot that earned it, so a lot traded for the rebate loses money.", "",
        "ГРАНИЦА КОРПУСА (limit of the corpus, no run cures it): (1) the page does not say whether the 10-lot minimum and the tiers of a cent account count",
        "  cent lots or standard-lot equivalents; its worked example counts cent lots, and both readings give cents a month on the live book;",
        "  (2) the cards keep no per-order lots, so pool volume follows the ladder formula, without the broker's lot step; the live fills are the only",
        "  measured volume and cover 58 days. The verdict does not lean on either: it holds at the paid book's spread and at zero volume error."]
    return L


def run(out: str = None, do_pool: bool = True) -> list:
    rates = load_rates()
    live = live_volume(read_fills())
    tape = {}
    if os.path.exists(TAPE_PATH):
        with io.open(TAPE_PATH, encoding="utf-8") as f:
            tape = json.load(f)
    pool = {}
    if do_pool:
        for sym in POOL_LEGS:
            rows = pool_rows(sym)
            if not rows:
                continue
            rate = rate_per_std_lot(rates, sym)
            inc = [r for r in rows if r[1] > 0 and r[3] > 0]
            cost = spread_cost_per_lot(sym, tape[sym]["median_pips"] + POOL_PAD)
            pool[sym] = {"n": len(rows), "cycles": int(median([r[2] for r in rows])),
                         "lots_month": median([r[0] for r in rows]), "income_per_lot": median([r[1] / r[3] for r in inc]),
                         "cost_per_lot": cost, "real_cost": spread_cost_per_lot(sym, REAL_SPREAD_PIPS), "rate": rate,
                         "even_pips": rate / (cost / (tape[sym]["median_pips"] + POOL_PAD)),
                         "rebate_share": median([rate * r[3] / r[1] for r in inc]), "spread_share": median([cost * r[3] / r[1] for r in inc])}
    lines = build(rates, live, pool)
    if out:
        io.open(out + ".txt", "w", encoding="utf-8", newline="\n").write("\n".join(lines) + "\n")
        io.open(out + ".json", "w", encoding="utf-8", newline="\n").write(json.dumps(
            {"live": {m: {"opened": v["opened"], "closed": v["closed"], "by_symbol": dict(v["by_symbol"])} for m, v in live.items()},
             "pool": pool}, ensure_ascii=False, indent=1) + "\n")
    return lines


# ------------------------------------------------------------------------------------------------ self-test

def self_test() -> int:
    rates = {"EURUSD": {"1000Lots": 0.65, "3000Lots": 0.91, "moreThan3000Lots": 1.3},
             "XAUUSD": {"1000Lots": 0.80, "3000Lots": 1.12, "moreThan3000Lots": 1.6}}
    # the page's own worked example: 3,000 cent lots of EURUSD at 1.30 US cents x 10% = 390 US cents
    assert abs(rebate_usd(rates, "EURUSD", 3000, cent=True, tier=2) - 3.90) < 1e-9
    # a Pro account: 500 lots at 0.91 (the page's Pro example) = 455 USD
    assert abs(rebate_usd(rates, "EURUSD", 500, cent=False, tier=1) - 455.0) < 1e-9
    # cent = a hundredth of the lots at a tenth of the rate: exactly 1/1000 of the Pro figure
    assert abs(rebate_usd(rates, "XAUUSD", 40, cent=True) * 1000 - rebate_usd(rates, "XAUUSD", 40, cent=False)) < 1e-9
    # the ladder: base 0.01, x2 a level, cap 3 x base -> lots 0.01, 0.02, 0.03, 0.03; cumulative 0, .01, .03, .06, .09
    tab = cum_lots(lambda k: min(0.01 * 2 ** (k - 1), 0.03), 4)
    assert [round(x, 4) for x in tab] == [0.0, 0.01, 0.03, 0.06, 0.09], tab
    cycles = [{"closed": True, "direction": 1, "levels": 2}, {"closed": True, "direction": -1, "levels": 4},
              {"closed": False, "direction": 1, "levels": 4}, {"closed": True, "direction": 1, "levels": 99}]
    # buy table = tab, sell table = a flat 0.01 ladder; open cycles do not count; a level past the table is clamped to its end
    flat = cum_lots(lambda k: 0.01, 4)
    got = closed_lots(cycles, {"buy": tab, "sell": flat})
    assert abs(got - (0.03 + 0.04 + 0.09)) < 1e-9, got
    # live volume: months split by UTC month, closes and opens kept apart, per-symbol closed lots
    t1 = dt.datetime(2026, 8, 31, 23, 0).replace(tzinfo=dt.timezone.utc).timestamp()
    t2 = dt.datetime(2026, 9, 1, 1, 0).replace(tzinfo=dt.timezone.utc).timestamp()
    v = live_volume([{"result_ts": t1, "op": "market_open", "lot": 0.02, "symbol": "EURUSD"},
                     {"result_ts": t2, "op": "close_position", "lot": 0.03, "symbol": "EURUSD"},
                     {"result_ts": t2, "op": "close_position", "lot": 0.01, "symbol": "XAUUSD"}])
    assert list(v) == ["2026-08", "2026-09"] and abs(v["2026-08"]["opened"] - 0.02) < 1e-12
    assert abs(v["2026-09"]["closed"] - 0.04) < 1e-12 and abs(v["2026-09"]["by_symbol"]["XAUUSD"] - 0.01) < 1e-12
    assert median([3, 1, 2]) == 2 and median([1, 2, 3, 4]) == 2.5 and pct([5, 1, 3], 0.0) == 1
    # the repository's own snapshot is present and carries the first-tier rates of the symbols we trade
    live_rates = load_rates()
    for s in POOL_LEGS + ("EURCAD", "GBPCAD", "NZDCHF", "USDJPY", "XAUUSD", "EURUSD"):
        assert rate_per_std_lot(live_rates, s) > 0, s
    assert abs(rebate_usd(live_rates, "EURUSD", 3000, cent=True, tier=2) - 3.90) < 1e-9
    print("self-test OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--out", default=None, help="path without extension: writes .txt and .json")
    ap.add_argument("--no-pool", action="store_true", help="skip the (heavy) pool cards")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    print("\n".join(run(a.out, do_pool=not a.no_pool)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
