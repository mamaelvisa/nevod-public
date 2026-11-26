# -*- coding: utf-8 -*-
"""T-537: THE SWAP OF THE YEARS INSTEAD OF TODAY'S - income and floor of the nine champions with the swap the interest rates of 2010-2022 would have charged.

WHY. T-532 found that the lab's long-history numbers carry TODAY's swap specification (BrokerR, fetched 2026-07): the mid portfolio of nine goes -81 213 -> +4 334 with the swap switched off, and the
true swap of 2015-2021 lies between the two. Floating curves carry NO swap (it enters the books through the profit of CLOSED cycles only), so the swap of any other rate world can be rebuilt
from the saved documents without a new run: a closed cycle's profit is its swap-off profit plus its swap, and its swap is (margin of its side, hour by hour) x (the swap rate of that hour).
THE RATE WORLD. A swap point is the carry of one lot for one day: for a LONG (buy base, sell quote) A = P x (r_base - r_quote) / (365 x point) points, for a SHORT -A, minus the broker's markup
(m_long, m_short >= 0). Today's specification (swap_long, swap_short at the fetch date) and today's policy rates give the two markups exactly: m_long = A_today - swap_long, m_short = -A_today -
swap_short. For any hour the era's swap is then swap_long(t) = A(t) - m_long, swap_short(t) = -A(t) - m_short with the policy rates of that hour (docs/data/cb_policy_rates.csv, step function; EUR
uses the deposit facility rate) and the pair's price of that calendar year (median H1 close). The rate PER UNIT OF MARGIN per day is swap points x point x 500 / P (the saved margin is the lab's 1:500).
CALIBRATION. The volume of a cycle is read off the margin of its side, an approximation; it is checked and absorbed per cell and direction: rho = (swap the engine REALLY charged: closed-cycle profit of
the control minus that of the swap-off arm of T-532) / (the same swap rebuilt from margin at today's swap), so that at today's rates the construction reproduces the control; the era swap is
rho x the rebuilt swap at the era's rates. A cell whose cycle lists differ between the two arms is refused.

    python -X utf8 scripts/t537_era_swap.py --report --write docs/reports/T537_era_swap.txt
    python -X utf8 scripts/t537_era_swap.py --self-test
"""
# table:ok - the rows are a rate-world reconstruction from saved documents; numerator, denominator and trades stand in every row, the verdict is paired against the control of the same cell
from __future__ import annotations

import argparse
import bisect
import csv
import datetime as dt
import io
import json
import os
import statistics
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

LEGS9 = ("USDJPY", "NZDCHF", "GBPCAD", "EURCAD", "USDCAD", "NZDUSD", "GBPCHF", "AUDCAD", "GBPNZD")
ERAS = ("early", "mid")
LEV = 500.0
DAY = 86400
RATES_CSV = os.path.join(ROOT, "docs", "data", "cb_policy_rates.csv")
PRICE_CACHE = os.path.join(ROOT, "logs", "t537", "prices.json")
RHO_BAND = (0.5, 1.5)              # a calibration outside this band is reported and not trusted
ERA_SCEN = {"era_s07": 0.7, "era_s30": 3.0}      # the lock friction with the swap of the YEARS: a spread of 0.7 and of 3 pips on the hedge volume
FRICTION_SCENS = tuple(ERA_SCEN)                  # the era world: the main positions AND the hedge carry the years' swap (era_doc)


# ------------------------------------------------------------------------------------------------------------------------------------------------ the rate world

def load_rates(path: str = RATES_CSV) -> dict:
    """{currency: ([change epochs], [rate_pct])} from the csv (currency, effective_date, rate_pct, ...); a step function, the rate valid from its date until the next row."""
    import t508_floor_levers as T
    raw = {}
    with io.open(path, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            cur = row["currency"].strip()
            raw.setdefault(cur, []).append((T._ep(row["effective_date"].strip()), float(row["rate_pct"])))
    out = {}
    for cur, rows in raw.items():
        rows.sort()
        out[cur] = ([e for e, _ in rows], [r for _, r in rows])
    return out


def proxy_cur(rates: dict, cur: str) -> str:
    """The series that stands for a currency's overnight money: the ECB deposit facility rate for EUR when the table has it (negative 2014-2022, the euro market rate's better proxy), else the currency's own."""
    return "EURDFR" if cur == "EUR" and "EURDFR" in rates else cur


def rate_array(rates: dict, cur: str, ep) -> np.ndarray:
    """The policy rate (pct) valid at each epoch of `ep` (numpy-able); before the first change the first rate."""
    es, rs = rates[proxy_cur(rates, cur)]
    idx = np.searchsorted(np.asarray(es, dtype=np.int64), np.asarray(ep, dtype=np.int64), side="right") - 1
    return np.asarray(rs, dtype=np.float64)[np.clip(idx, 0, len(rs) - 1)]


def diff_array(rates: dict, sym: str, ep) -> np.ndarray:
    """r_base - r_quote (pct points) at each epoch."""
    return rate_array(rates, sym[:3], ep) - rate_array(rates, sym[3:6], ep)


def carry_points(price, point: float, diff_pct):
    """The carry of one LONG lot per day in points: P x (r_base - r_quote) / (365 x point)."""
    return price * (np.asarray(diff_pct, dtype=np.float64) / 100.0) / (365.0 * point)


def markups(spec, a_today: float) -> tuple:
    """(m_long, m_short, raw_long, raw_short): the broker's markups that reproduce today's specification at today's carry; the raw values can come out negative when the model does not fit a pair, the
    used ones are clipped at 0."""
    raw_l = a_today - spec.swap_long
    raw_s = -a_today - spec.swap_short
    return max(0.0, raw_l), max(0.0, raw_s), raw_l, raw_s


def swap_points(spec, mk: tuple, prices, diff_pct) -> dict:
    """{'long': points per lot per day, 'short': ...} at the given prices and rate differentials (arrays)."""
    a = carry_points(prices, spec.point, diff_pct)
    return {"long": a - mk[0], "short": -a - mk[1]}


# ------------------------------------------------------------------------------------------------------------------------------------------------ prices

def _year_edges(y0: int = 2005, y1: int = 2030) -> np.ndarray:
    return np.asarray([int(dt.datetime(y, 1, 1, tzinfo=dt.timezone.utc).timestamp()) for y in range(y0, y1 + 1)], dtype=np.int64)


def price_of_year(sym: str, year: int, era_fallback: float, reader=None, cache: dict | None = None) -> float:
    """The median H1 close of the pair in the calendar year (Dukascopy cache), or the era median when the year has fewer than 500 bars."""
    import t534_friction as F
    import t536_range_table as R
    key = "%s|%d" % (sym, year)
    if cache is not None and key in cache:
        return float(cache[key])
    reader = reader or F.read_closes
    closes = reader(sym, R.CACHES["duka"], int(dt.datetime(year, 1, 1, tzinfo=dt.timezone.utc).timestamp()), int(dt.datetime(year + 1, 1, 1, tzinfo=dt.timezone.utc).timestamp()))
    p = float(statistics.median(closes.values())) if len(closes) >= 500 else float(era_fallback)
    if cache is not None:
        cache[key] = p
    return p


def price_ref(sym: str, ref_epoch: int, reader=None, cache: dict | None = None) -> float:
    """The pair's price around the specification's fetch date: the median H1 close of the 60 days before it on the broker tape."""
    import t534_friction as F
    import t536_range_table as R
    key = "%s|ref|%d" % (sym, ref_epoch // DAY)
    if cache is not None and key in cache:
        return float(cache[key])
    reader = reader or F.read_closes
    closes = reader(sym, R.CACHES["broker"], ref_epoch - 60 * DAY, ref_epoch + 1)
    if len(closes) < 100:
        raise ValueError("%s: %d broker bars before the fetch date, no reference price" % (sym, len(closes)))
    p = float(statistics.median(closes.values()))
    if cache is not None:
        cache[key] = p
    return p


def load_price_cache(path: str = PRICE_CACHE) -> dict:
    try:
        with io.open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_price_cache(cache: dict, path: str = PRICE_CACHE) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(cache, f, ensure_ascii=False, indent=1, sort_keys=True)


def hourly_prices(sym: str, ep, era_price: float, year_price) -> np.ndarray:
    """The price of each hour: the median of its calendar year (year_price(sym, year, fallback))."""
    edges = _year_edges()
    yi = np.searchsorted(edges, np.asarray(ep, dtype=np.int64), side="right") - 1
    table = {int(i): year_price(sym, 2005 + int(i), era_price) for i in np.unique(yi)}
    return np.asarray([table[int(i)] for i in yi], dtype=np.float64)


# ------------------------------------------------------------------------------------------------------------------------------------------------ cycles

def _ts(s) -> int:
    return int(dt.datetime.strptime(str(s)[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=dt.timezone.utc).timestamp())


def match_cycles(cc: list, oc: list, a: int, b: int) -> tuple:
    """([(control cycle, arm cycle)], n_control, n_unmatched): the CLOSED cycles of the control that closed inside [a, b) (the date of the close, as t508_floor_levers._cut reads it) paired with the arm's cycle of
    the same direction and open time. The documents' cycle lists are NOT the same length - the control's common view keeps cycles from before the window (early cells: 164 more) - so the pairing is by KEY
    and by window, never by position."""
    import t508_floor_levers as T
    arm = {(c["direction"], c["open_time"]): c for c in oc}
    pairs, n, lost = [], 0, 0
    for c in cc:
        if not c.get("closed") or c.get("profit") is None or not c.get("close_time"):
            continue
        if not (a <= T._close_ep(c["close_time"]) < b):              # T-651: the stamp _leg books the cycle at
            continue
        n += 1
        o = arm.get((c["direction"], c["open_time"]))
        if o is None or not o.get("closed") or o.get("profit") is None:
            lost += 1
            continue
        pairs.append((c, o))
    return pairs, n, lost


def margin_arrays(doc: dict):
    """(hour epochs, {'long': carried margin per hour, 'short': ...}) of a document, as t508_floor_levers._leg reads them."""
    import closed_hours as CH
    sd = doc["sides"]
    ep = np.asarray(sd["long"]["hour_epoch"] or sd["short"]["hour_epoch"] or [], dtype=np.int64)
    out = {}
    for k in ("long", "short"):
        m = np.asarray(CH.carried(sd[k]["margin_close"]), dtype=np.float64)
        pad = np.zeros(len(ep))
        pad[:min(len(ep), len(m))] = m[:len(ep)]
        out[k] = pad
    return ep, out


def cycle_swaps(cycles: list, ep: np.ndarray, margin: dict, rate: dict) -> list:
    """Per cycle of `cycles` (closed ones carry a number, the rest None): the swap in account money = sum over the hours the cycle lived of margin of its side / 24 x rate of the side per unit of margin
    per day. rate = {'long': array per hour, 'short': array per hour}."""
    pre = {}
    for k in ("long", "short"):
        pre[k] = np.concatenate([[0.0], np.cumsum(margin[k] / 24.0 * rate[k])])
    out = []
    for c in cycles:
        if not c.get("closed") or c.get("profit") is None or not c.get("close_time"):
            out.append(None)
            continue
        k = "long" if c["direction"] == 1 else "short"
        i0 = int(np.searchsorted(ep, _ts(c["open_time"]), side="left"))
        i1 = int(np.searchsorted(ep, _ts(c["close_time"]), side="right"))
        out.append(float(pre[k][min(i1, len(ep))] - pre[k][min(i0, len(ep))]))
    return out


def per_margin_rate(pts: dict, point: float, prices) -> dict:
    """Swap per day per unit of margin: points x point x 500 / P (negative = the position pays)."""
    return {k: np.asarray(v, dtype=np.float64) * point * LEV / np.asarray(prices, dtype=np.float64) for k, v in pts.items()}


# ------------------------------------------------------------------------------------------------------------------------------------------------ one cell

def cell(sym: str, era: str, ctl: dict, off: dict, rates: dict, spec, era_price: float, ref: dict, year_price) -> dict:
    """The era-swap reconstruction of one cell. ref = {'epoch', 'price'}: the specification's fetch date and the price then. Returns {'aligned', 'markups', 'rho', 'exact', 'proxy_T', 'swap_E', 'cycles_E',
    'legs': {'control', 'off', 'era'}} (legs are t508 legs on the document's hours)."""
    import t508_floor_levers as T
    w0, w1 = T._ep(ctl["window"][0]), T._ep(ctl["window"][1])
    pairs, n_ctl, lost = match_cycles(ctl["cycles_raw"], off["cycles_raw"], w0, w1)
    out = {"aligned": n_ctl > 0 and lost <= 0.01 * n_ctl, "matched": (n_ctl, len(pairs), lost)}
    if not out["aligned"]:
        return out
    cc, oc = [p[0] for p in pairs], [p[1] for p in pairs]
    ep, mg = margin_arrays(ctl)
    # today's world: markups from the specification at the fetch date
    a_today = float(carry_points(ref["price"], spec.point, diff_array(rates, sym, [ref["epoch"]]))[0])
    mk = markups(spec, a_today)
    out["markups"] = {"long": mk[0], "short": mk[1], "raw_long": mk[2], "raw_short": mk[3], "carry_today": a_today}
    # the exact swap the engine charged, per direction, and its rebuild from margin at today's specification and the era's median price
    n = len(cc)
    exact = [float(a["profit"]) - float(b["profit"]) for a, b in zip(cc, oc)]
    pts_T = {"long": np.full(len(ep), float(spec.swap_long)), "short": np.full(len(ep), float(spec.swap_short))}
    rate_T = per_margin_rate(pts_T, spec.point, np.full(len(ep), era_price))
    proxy_T = cycle_swaps(cc, ep, mg, rate_T)
    tot = {"exact": {"long": 0.0, "short": 0.0}, "proxy": {"long": 0.0, "short": 0.0}}
    for i in range(n):
        k = "long" if cc[i]["direction"] == 1 else "short"
        tot["exact"][k] += exact[i]
        tot["proxy"][k] += proxy_T[i]
    joint = (tot["exact"]["long"] + tot["exact"]["short"]) / (tot["proxy"]["long"] + tot["proxy"]["short"]) if abs(tot["proxy"]["long"] + tot["proxy"]["short"]) > 1e-9 else 1.0
    big = abs(tot["proxy"]["long"]) + abs(tot["proxy"]["short"])
    rho = {}
    for k in ("long", "short"):
        r = tot["exact"][k] / tot["proxy"][k] if abs(tot["proxy"][k]) >= 0.05 * big and abs(tot["proxy"][k]) > 1e-9 else joint
        rho[k] = r
    out["rho"], out["rho_joint"] = rho, joint
    out["exact"], out["proxy_T"] = tot["exact"], tot["proxy"]
    # the era world: rates and prices of the hour
    prices = hourly_prices(sym, ep, era_price, year_price)
    diff = diff_array(rates, sym, ep)
    pts_E = swap_points(spec, mk, prices, diff)
    swap_E = cycle_swaps(cc, ep, mg, per_margin_rate(pts_E, spec.point, prices))
    legs = {"control": T._leg(ctl)}
    cyc_off, cyc_era = [], []
    era_profit = {}
    s_era = 0.0
    for i in range(n):
        k = "long" if cc[i]["direction"] == 1 else "short"
        ce = T._close_ep(cc[i]["close_time"])                        # T-651: the same hour stamp as the control leg (T._leg)
        cyc_off.append((ce, float(oc[i]["profit"])))
        se = rho[k] * swap_E[i]
        s_era += se
        cyc_era.append((ce, float(oc[i]["profit"]) + se))
        era_profit[(cc[i]["direction"], cc[i]["open_time"])] = float(oc[i]["profit"]) + se
    cyc_off.sort()
    cyc_era.sort()
    out["era_profit"] = era_profit
    legs["off"] = {"hours": legs["control"]["hours"], "cycles": cyc_off}
    legs["era"] = {"hours": legs["control"]["hours"], "cycles": cyc_era}
    out["swap_E"] = s_era
    out["swap_T"] = tot["exact"]["long"] + tot["exact"]["short"]
    out["legs"] = legs
    out["pts_mean"] = {"long": float(np.mean(pts_E["long"])), "short": float(np.mean(pts_E["short"]))}
    return out


def era_doc(doc: dict, res: dict) -> dict:
    """The control document with the YEARS' swap in the profit of every matched closed cycle (the swap-off profit plus the calibrated swap of the years): the base of the lock in the era world, so that the main
    positions and the hedge carry the SAME rate world. Cycles that were not matched (open ones, the control's cycles outside the window) keep their profit. A new dict: the saved document is not touched."""
    prof = res["era_profit"]
    cyc = []
    for c in doc["cycles_raw"]:
        k = (c["direction"], c["open_time"])
        cyc.append(dict(c, profit=prof[k]) if (k in prof and c.get("closed") and c.get("profit") is not None) else c)
    return dict(doc, cycles_raw=cyc)


def numbers(leg: dict, a: int, b: int) -> dict:
    import t534_lock_bound as B
    return B.numbers(leg, a, b)


def cell_rows(res: dict, doc: dict) -> dict | None:
    """{'control', 'off', 'era'} numbers on the document's own window, or None for a refused cell."""
    import t508_floor_levers as T
    if not res.get("aligned"):
        return None
    a, b = T._ep(doc["window"][0]), T._ep(doc["window"][1])
    return {k: numbers(v, a, b) for k, v in res["legs"].items()}


def portfolio(results: dict, docs: dict) -> dict | None:
    """The nine legs on one account (piggy bank) in the three worlds: control (today's swap), off (no swap), era (the years' rates). {'years', 'n', 'control'|'off'|'era': row}."""
    import t508_floor_levers as T
    if len(results) < 3 or any(not r.get("aligned") for r in results.values()):
        return None
    a = max(T._ep(d["window"][0]) for d in docs.values())
    b = min(T._ep(d["window"][1]) for d in docs.values())
    years = (b - a) / T._YEAR
    if years < 3.0:
        return None
    out = {"years": years, "n": len(results)}
    for world in ("control", "off", "era"):
        legs = [T._cut(results[s]["legs"][world], a, b) for s in results]
        out[world] = T._row_of(T._joint_leg(legs), years)
    return out


def judge(port: dict, cells: dict) -> list:
    """predict_1003d (r1-r3 and the kill) against the numbers. port = {era: portfolio()}, cells = {(sym, era): {'control','off','era'} numbers}."""
    m = (port or {}).get("mid")
    e = (port or {}).get("early")
    if m is None or e is None:
        return [("r1-r3", "НЕ СЧИТАЛОСЬ", "нет портфеля девяти в какой-то эпохе")]
    inc_c, inc_o, inc_e = m["control"]["income"], m["off"]["income"], m["era"]["income"]
    r1 = -40000.0 <= inc_e <= inc_o + 1e-9
    mid = [c for (s, era), c in cells.items() if era == "mid" and c is not None]
    agree = sum(1 for c in mid if (c["era"]["income"] - c["control"]["income"]) * (c["off"]["income"] - c["control"]["income"]) > 0)
    r2 = len(mid) >= 9 and agree >= 7

    def rel(p):
        return abs(p["era"]["income"] - p["control"]["income"]) / abs(p["control"]["income"]) if abs(p["control"]["income"]) > 1e-9 else None
    re_, rm_ = rel(e), rel(m)
    r3 = re_ is not None and rm_ is not None and re_ < rm_
    killed = inc_e <= -60000.0
    return [("r1 mid-портфель девяти при ставках тех лет не ниже -40 000 и не выше руки без свопа (контроль %.0f, рука %.0f)" % (inc_c, inc_o), "СБЫЛОСЬ" if r1 else "ПРОМАХ", "доход %.0f" % inc_e),
            ("r2 знак изменения дохода по ногам mid совпадает с рукой без свопа не менее чем у 7 ног из 9", "СБЫЛОСЬ" if r2 else "ПРОМАХ", "у %d из %d" % (agree, len(mid))),
            ("r3 early меняется меньше, чем mid, в долях контроля", "СБЫЛОСЬ" if r3 else "ПРОМАХ", "early %s, mid %s" % ("-" if re_ is None else "%.2f" % re_, "-" if rm_ is None else "%.2f" % rm_)),
            ("УБИВАЕТ: доход mid-портфеля при ставках тех лет не выше -60 000 (убыток - цена и хвост, а не своп)", "СРАБОТАЛО" if killed else "не сработало", "доход %.0f" % inc_e)]


def era_terms_builder(rates: dict, spec_of, ref_of, year_price, era_price_of):
    """The `terms_of` hook of t534_friction for the scenarios 'era_s07' and 'era_s30' (None for any other): the swap of the HEDGE leg by the years' rates, per hour, aligned with the document's hours (a hedge BUY
    pays the LONG swap, a hedge SELL the SHORT swap), spread of 0.7 / 3 pips. ref_of(sym, spec) -> {'epoch', 'price'}: the specification's fetch date and the price then."""
    import t534_friction as F
    mk_cache = {}

    def terms_of(sc, sym, era, ep):
        if sc not in ERA_SCEN:
            return None
        spec = spec_of(sym)
        if sym not in mk_cache:
            ref = ref_of(sym, spec)
            mk_cache[sym] = markups(spec, float(carry_points(ref["price"], spec.point, diff_array(rates, sym, [ref["epoch"]]))[0]))
        ep_a = np.asarray(ep, dtype=np.int64)
        ep_price = era_price_of(sym, era)
        prices = hourly_prices(sym, ep_a, ep_price, year_price)
        rate = per_margin_rate(swap_points(spec, mk_cache[sym], prices, diff_array(rates, sym, ep_a)), spec.point, prices)
        return {"swap_arr": {1: rate["long"], -1: rate["short"]}, "spread": ERA_SCEN[sc] * F.pip_of(sym) * LEV / ep_price}
    return terms_of


def judge_friction(cells: dict, port: dict | None) -> list:
    """predict_1003i against the numbers of the CONSISTENT era world (main positions AND hedge carry the years' swap). The first run of 03.10 12:00 mixed today's swap of the main positions with the years' swap of
    the hedge and is superseded; its e1 ('between opt and pess') compared two different worlds and is dropped. cells = {(sym, era): F.cell()}, port = {era: F.portfolio()}."""
    def acc(era, sc):
        p = (port or {}).get(era)
        return None if p is None else p["account"][(0.25, sc)]["yearly"]
    vals = {(e, sc): acc(e, sc) for e in ERAS for sc in ERA_SCEN}
    if any(v is None for v in vals.values()):
        return [("e2-e3", "НЕ СЧИТАЛОСЬ", "нет портфеля девяти в какой-то эпохе")]
    out = [("e2 early: годовое отношение портфеля, замок на весь счёт k=0.25, ставки тех лет и спред 0.7 (era_s07), не ниже 0.50 - замок остаётся полезным в лёгкой эпохе", "СБЫЛОСЬ" if vals[("early", "era_s07")] >= 0.50 else "ПРОМАХ",
            "%.2f" % vals[("early", "era_s07")])]
    gbp = [c[("side", 0.25, "era_s07")]["yearly"] < c["control"]["yearly"] for (s, e), c in cells.items()
           if e == "mid" and s in ("GBPCAD", "GBPCHF", "GBPNZD") and c[("side", 0.25, "era_s07")]["yearly"] is not None and c["control"]["yearly"] is not None]
    ok3 = vals[("mid", "era_s07")] <= 0.0 and len(gbp) == 3 and sum(gbp) >= 2
    out.append(("e3 mid: то же отношение (era_s07) не выше 0 и у не менее двух из трёх GBPCAD, GBPCHF, GBPNZD замок по сторонам k=0.25 хуже контроля того же мира", "СБЫЛОСЬ" if ok3 else "ПРОМАХ",
                "портфель %.2f, GBP-ноги хуже контроля у %d из %d" % (vals[("mid", "era_s07")], sum(gbp), len(gbp))))
    out.append(("РЕШЕНИЕ: отношение mid (era_s07) выше 0.20 - замок полезен и в трудной эпохе, режим ядра стоит строить; иначе не строить как общий рычаг", "СТРОИТЬ" if vals[("mid", "era_s07")] > 0.20 else "НЕ СТРОИТЬ",
                "mid %.2f" % vals[("mid", "era_s07")]))
    return out


def friction_report(loader=None, rates=None, spec_of=None, price_cache=None, year_price=None, ref_of=None, era_price_of=None) -> str:
    """T-534 with the swap of the years in ONE rate world: the control, the lock's main positions and its hedge all carry the years' swap (era_doc). The same 18 cells and the portfolio as
    docs/reports/T534_friction.txt (whose frames opt and pess keep today's swap on the main positions), two frames: a spread of 0.7 and of 3 pips on the hedge volume."""
    import t508_floor_levers as T
    import t534_friction as F
    import t534_lock_bound as B
    from t532_swap_arm import control_doc, doc_of
    loader = loader or (lambda sym, era: (control_doc(sym, era), doc_of("swap0", sym, era)))
    rates = rates if rates is not None else load_rates()
    if spec_of is None:
        from python_bridge import symbol_spec as SS
        spec_of = SS.load
    cache = price_cache if price_cache is not None else load_price_cache()
    year_price = year_price or (lambda sym, year, fb: price_of_year(sym, year, fb, cache=cache))
    era_price_of = era_price_of or (lambda sym, era: F.era_price(sym, era))
    ref_of = ref_of or (lambda sym, spec: {"epoch": T._ep(str(spec.fetched_at)[:10]), "price": price_ref(sym, T._ep(str(spec.fetched_at)[:10]), cache=cache)})
    hook = era_terms_builder(rates, spec_of, ref_of, year_price, era_price_of)
    L = ["T-534 ЗАМОК В МИРЕ СТАВОК ТЕХ ЛЕТ: контроль, основные позиции замка и его встречная нога несут своп тех лет (scripts/t537_era_swap.py --friction, %s)" % time.strftime("%Y-%m-%d %H:%M"),
         "ПРОИСХОЖДЕНИЕ: те же 18 ячеек и портфель девяти, что в T534_friction.txt, но прибыль каждого закрытого цикла = прибыль руки без свопа + своп тех лет (T-537: перенос по ставкам центробанков минус наценка, объём по марже, калибровка по "
         "направлению), так что КОНТРОЛЬ ТОЖЕ в мире ставок тех лет; встречная нога - своп тех лет по часам, спред 0.7 пункта (era_s07) и 3 пункта (era_s30) на её объёме. ПЕРВЫЙ ПРОГОН 03.10 12:00 смешивал миры (основные позиции с нынешним "
         "свопом, встречная нога со свопом тех лет): его числа (early 0.72, mid -0.09) заменены этими. Рамки opt и pess из T534_friction.txt остаются в мире нынешнего свопа. Ничья - в пределах %.0f%% годового отношения контроля." % (100 * B.TIE), ""]
    cells, docs_by_era = {}, {e: {} for e in ERAS}
    for era in ERAS:
        L.append("ЭПОХА %s, окно %s..%s" % (era, T.COMMON_ERA[era][0], T.COMMON_ERA[era][1]))
        L.append("  %-8s %-24s %9s %9s %6s %7s | %9s %9s %9s  %s" % ("нога", "рука", "доход", "пол", "год", "сделок", "d пол", "своп", "спред", "против контроля"))
        for sym in LEGS9:
            ctl, off = loader(sym, era)
            if ctl is None or off is None or not ctl.get("sides"):
                L.append("  %-8s нет документа" % sym)
                continue
            spec = spec_of(sym)
            res = cell(sym, era, ctl, off, rates, spec, era_price_of(sym, era), ref_of(sym, spec), year_price)
            if not res.get("aligned"):
                L.append("  %-8s СПИСКИ ЦИКЛОВ КОНТРОЛЯ И РУКИ РАЗНЫЕ (%s) - ячейка отказана" % (sym, res.get("matched")))
                continue
            edoc = era_doc(ctl, res)
            docs_by_era[era][sym] = edoc
            c = F.cell(edoc, sym, era, era_price_of(sym, era), spec, ks=(0.25, 0.5), modes=("side",), scens=FRICTION_SCENS, terms_of=hook)
            cells[(sym, era)] = c
            ct = c["control"]
            L.append("  %-8s %-24s %9.0f %9.0f %6s %7d |" % (sym, "контроль (ставки тех лет)", ct["income"], ct["floor"], _fmt_y(ct), ct["trades"]))
            for k in (0.25, 0.5):
                bn = c[("side", k, "bound")]
                L.append("  %-8s %-24s %9.0f %9.0f %6s %7d | %9s %9s %9s  %s" % ("", "side k=%.2f граница" % k, bn["income"], bn["floor"], _fmt_y(bn), bn["trades"],
                                                                              "-" if bn["dfloor"] is None else "%+.0f%%" % (100 * bn["dfloor"]), "-", "-", B.verdict(ct["yearly"], bn["yearly"])))
                for sc in FRICTION_SCENS:
                    n = c[("side", k, sc)]
                    L.append("  %-8s %-24s %9.0f %9.0f %6s %7d | %9s %9.0f %9.0f  %s" % ("", "side k=%.2f %s" % (k, sc), n["income"], n["floor"], _fmt_y(n), n["trades"],
                                                                                      "-" if n["dfloor"] is None else "%+.0f%%" % (100 * n["dfloor"]), n["swap"], n["spread"], B.verdict(ct["yearly"], n["yearly"])))
        L.append("")
    L.append("СВОДКА ПО ЯЧЕЙКАМ (рука 'сторона'; выше = годовое отношение выше контроля того же мира вне ничьей)")
    for k in (0.25, 0.5):
        for sc in ("bound",) + FRICTION_SCENS:
            rows = list(cells.values())
            if rows:
                hi = sum(1 for c in rows if B.verdict(c["control"]["yearly"], c[("side", k, sc)]["yearly"]) == "выше")
                lo = sum(1 for c in rows if B.verdict(c["control"]["yearly"], c[("side", k, sc)]["yearly"]) == "ниже")
                ds = sorted(c[("side", k, sc)]["dfloor"] for c in rows if c[("side", k, sc)]["dfloor"] is not None)
                L.append("  k=%.2f %-8s выше %2d, ниже %2d, медиана падения пола %s" % (k, sc, hi, lo, "-" if not ds else "%+.0f%%" % (100 * ds[len(ds) // 2])))
    L.append("")
    L.append("ПОРТФЕЛЬ ДЕВЯТИ НА ОДНОМ СЧЁТЕ (копилка), мир ставок тех лет")
    port = {}
    for era in ERAS:
        p = (F.portfolio(docs_by_era[era], lambda s, era=era: era_price_of(s, era), spec_of, ks=(0.25, 0.5), scens=FRICTION_SCENS, terms_of=hook, era=era)
             if len(docs_by_era[era]) == len(LEGS9) else None)
        port[era] = p
        if p is None:
            L.append("  %s: не все девять ног" % era)
            continue
        ct = p["control"]
        L.append("  ЭПОХА %s (%.1f лет): контроль (ставки тех лет) доход %.0f, пол %.0f, год %s, сделок %d" % (era, p["years"], ct["income"], ct["floor"], _fmt_y(ct), ct["trades"]))
        for arm, tag in (("side", "сторона"), ("account", "счёт")):
            for k in (0.25, 0.5):
                for sc in ("bound",) + FRICTION_SCENS:
                    r = p[arm][(k, sc)]
                    L.append("      %-8s k=%.2f %-8s: доход %9.0f, пол %9.0f (%+.0f%%), год %s, сделок %d, своп %9.0f, спред %9.0f" % (
                        tag, k, sc, r["income"], r["floor"], 100 * (r["floor"] / ct["floor"] - 1.0), _fmt_y(r), r["trades"], r["swap"], r["spread"]))
    L.append("")
    L.append("ПРЕДСКАЗАНИЯ T-534 СО СВОПОМ ТЕХ ЛЕТ (predict_1003i, e2, e3 и решение; e1 снят: он сравнивал разные миры) ПРОТИВ ЧИСЕЛ:")
    for what, verdict_, num in judge_friction(cells, port):
        L.append("   (%s) - %s: %s" % (what, verdict_, num))
    L.append("ЧИТАТЬ ТАК: это замок в одном мире ставок политики центробанков тех лет; объём ноги по марже стороны, цена - медиана года: порядок величины, не бухгалтерия; задержка исполнения, stops_level и маржа встречной ноги "
             "по-прежнему не считаются. ГРАНИЦА КОРПУСА: девять пар, две эпохи на одной ленте Dukascopy, один набор ставок; движок не моделирует stops_level и задержку (T-425).")
    if price_cache is None:
        save_price_cache(cache)
    return "\n".join(L) + "\n"


def _fmt_y(n) -> str:
    return "-" if n is None or n.get("yearly") is None else "%.2f" % n["yearly"]


def report(loader=None, rates=None, spec_of=None, price_cache=None, year_price=None, ref_of=None, era_price_of=None) -> str:
    import t508_floor_levers as T
    from t532_swap_arm import control_doc, doc_of
    import t534_friction as F
    loader = loader or (lambda sym, era: (control_doc(sym, era), doc_of("swap0", sym, era)))
    rates = rates if rates is not None else load_rates()
    if spec_of is None:
        from python_bridge import symbol_spec as SS
        spec_of = SS.load
    cache = price_cache if price_cache is not None else load_price_cache()
    year_price = year_price or (lambda sym, year, fb: price_of_year(sym, year, fb, cache=cache))
    era_price_of = era_price_of or (lambda sym, era: F.era_price(sym, era))

    def ref(sym, spec):
        d = str(spec.fetched_at)[:10]
        ep = T._ep(d)
        return {"epoch": ep, "price": (ref_of(sym, ep) if ref_of else price_ref(sym, ep, cache=cache))}
    L = ["T-537 СВОП ТЕХ ЛЕТ ВМЕСТО НЫНЕШНЕГО: доход и пол девяти чемпионов при ставках центробанков (scripts/t537_era_swap.py --report, %s)" % time.strftime("%Y-%m-%d %H:%M"),
         "ПРОИСХОЖДЕНИЕ: документы контроля (нынешняя спецификация Робо, свод T-508) и руки без свопа (T-532) на общих окнах (early 2010-05-20..2014-12-01, mid 2015-01-20..2022-05-01, Dukascopy, чистый счёт); своп цикла = "
         "маржа его стороны по часам x ставка свопа часа; ставка = перенос P x (r_база - r_котируемая) / (365 x пункт) минус наценка брокера, наценки восстановлены по нынешней спецификации и нынешним ставкам, "
         "ставки - docs/data/cb_policy_rates.csv (EUR - ставка по депозитам), цена - медиана года; калибровка по направлению: настоящий своп (контроль минус рука без свопа) / своп из маржи при нынешней спецификации.", ""]
    results, docs, cells = {}, {e: {} for e in ERAS}, {}
    for era in ERAS:
        L.append("ЭПОХА %s, окно %s..%s" % (era, T.COMMON_ERA[era][0], T.COMMON_ERA[era][1]))
        L.append("  %-8s | %-31s | %-31s | %-31s | %-24s | %s" % ("нога", "контроль: доход / пол / год", "рука без свопа: доход / пол / год", "ставки тех лет: доход / пол / год", "своп: нынешний / тех лет", "калибровка лонг / шорт; наценки"))
        for sym in LEGS9:
            ctl, off = loader(sym, era)
            if ctl is None or off is None or not ctl.get("sides"):
                L.append("  %-8s нет документа" % sym)
                continue
            spec = spec_of(sym)
            res = cell(sym, era, ctl, off, rates, spec, era_price_of(sym, era), ref(sym, spec), year_price)
            if not res.get("aligned"):
                L.append("  %-8s СПИСКИ ЦИКЛОВ КОНТРОЛЯ И РУКИ РАЗНЫЕ - ячейка отказана" % sym)
                continue
            results.setdefault(era, {})[sym] = res
            docs[era][sym] = ctl
            rows = cell_rows(res, ctl)
            cells[(sym, era)] = rows
            f = lambda n: "%9.0f %9.0f %5s" % (n["income"], n["floor"], _fmt_y(n))                  # noqa: E731
            mk = res["markups"]
            L.append("  %-8s | %-31s | %-31s | %-31s | %9.0f %9.0f | %5.2f %5.2f; %.1f/%.1f%s" % (sym, f(rows["control"]), f(rows["off"]), f(rows["era"]), res["swap_T"], res["swap_E"], res["rho"]["long"], res["rho"]["short"],
                                                                                                mk["long"], mk["short"], "" if mk["raw_long"] >= 0 and mk["raw_short"] >= 0 else " (наценка обрезана с %.1f/%.1f)" % (mk["raw_long"], mk["raw_short"])))
            bad = [k for k in ("long", "short") if not RHO_BAND[0] <= res["rho"][k] <= RHO_BAND[1]]
            if bad:
                L.append("           ВНИМАНИЕ: калибровка вне %.1f-%.1f у %s: объём по марже плохо передаёт настоящий своп этой стороны" % (RHO_BAND[0], RHO_BAND[1], ", ".join(bad)))
        L.append("")
    L.append("ПОРТФЕЛЬ ДЕВЯТИ НА ОДНОМ СЧЁТЕ (копилка): три мира")
    port = {}
    for era in ERAS:
        p = portfolio(results.get(era, {}), docs[era]) if len(results.get(era, {})) == len(LEGS9) else None
        port[era] = p
        if p is None:
            L.append("  %s: не все девять ног" % era)
            continue
        L.append("  ЭПОХА %s (%.1f лет): " % (era, p["years"]) + "; ".join("%s: доход %.0f, пол %.0f, год %s, сделок %d" % (w, p[w]["income"], p[w]["floor"], _fmt_y(p[w]), p[w]["trades"])
                                                                          for w in ("control", "off", "era")))
    L.append("")
    L.append("ПРЕДСКАЗАНИЯ T-537 (predict_1003d, записаны до счёта) ПРОТИВ ЧИСЕЛ:")
    for what, verdict_, num in judge(port, cells):
        L.append("   (%s) - %s: %s" % (what, verdict_, num))
    L.append("ЧИТАТЬ ТАК: это своп, который начислили бы ставки центробанков тех лет; настоящий своп брокера - межбанковские ставки овернайт и его наценка в то время, ставки политики - приближение. Объём цикла по марже стороны, цена - "
             "медиана года, калибровка по направлению: порядок величины, не бухгалтерия. ГРАНИЦА КОРПУСА: девять пар, две эпохи на одной ленте Dukascopy, один набор ставок.")
    if price_cache is None:
        save_price_cache(cache)
    return "\n".join(L) + "\n"


def self_test() -> int:
    import tempfile
    import t508_floor_levers as T

    class Spec:
        def __init__(self, point=1e-5, swap_long=-10.0, swap_short=2.85, fetched_at="2026-07-10T00:00:00+00:00"):
            self.point, self.swap_long, self.swap_short, self.fetched_at = point, swap_long, swap_short, fetched_at
    # rates: a step function, the first rate before the first change, EUR read through the deposit facility rate when present
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "r.csv")
        with io.open(p, "w", encoding="utf-8", newline="") as f:
            f.write("currency,effective_date,rate_pct,source_id,note\nUSD,2010-01-01,0.125,s,\nUSD,2015-12-17,0.375,s,\nUSD,2016-12-15,0.625,s,\n"
                    "EUR,2010-01-01,1.0,s,\nEURDFR,2010-01-01,0.25,s,\nEURDFR,2014-06-11,-0.1,s,\nJPY,2010-01-01,0.1,s,\n")
        rates = load_rates(p)
    e = [T._ep("2009-06-01"), T._ep("2015-12-16"), T._ep("2015-12-17"), T._ep("2016-12-15"), T._ep("2020-01-01")]
    assert list(rate_array(rates, "USD", e)) == [0.125, 0.125, 0.375, 0.625, 0.625]
    assert list(rate_array(rates, "EUR", e)) == [0.25, -0.1, -0.1, -0.1, -0.1], "EUR must be read through EURDFR"
    assert list(diff_array(rates, "USDJPY", [T._ep("2016-06-01")])) == [0.375 - 0.1]
    # carry and markups: today's specification is reproduced exactly at today's carry; a model that does not fit clips the markup at 0 and says the raw value
    a = float(carry_points(1.1, 1e-5, [1.0])[0])
    assert abs(a - 1.1 * 0.01 / (365 * 1e-5)) < 1e-9 and abs(a - 3.0137) < 1e-3
    sp = Spec(swap_long=-10.0, swap_short=2.85)
    mk = markups(sp, a)
    assert abs((a - mk[0]) - sp.swap_long) < 1e-9 and mk[0] > 0 and mk[1] == 0.0 and mk[3] < 0 and mk[2] > 0, mk                # short earns +2.85 > -carry: the model does not fit, clipped
    sp2 = Spec(swap_long=-10.0, swap_short=-6.0)                                                                               # both directions pay: both markups are real and the spec is reproduced exactly
    mk2 = markups(sp2, a)
    assert abs((a - mk2[0]) - sp2.swap_long) < 1e-9 and abs((-a - mk2[1]) - sp2.swap_short) < 1e-9 and mk2[0] > 0 and mk2[1] > 0 and mk2[2] == mk2[0] and mk2[3] == mk2[1], mk2
    pts = swap_points(sp2, (mk2[0], mk2[1]), np.array([1.1]), np.array([1.0]))
    assert abs(pts["long"][0] - sp2.swap_long) < 1e-9 and abs(pts["short"][0] - sp2.swap_short) < 1e-9
    # zero carry: both directions pay only the markup; a negative differential makes the SHORT earn
    z = swap_points(sp, (2.0, 3.0), np.array([1.1]), np.array([0.0]))
    assert z["long"][0] == -2.0 and z["short"][0] == -3.0
    neg = swap_points(sp, (2.0, 3.0), np.array([1.1]), np.array([-1.0]))
    assert neg["long"][0] < -2.0 and neg["short"][0] > -3.0
    # per-unit-of-margin rate: points x point x 500 / P
    r = per_margin_rate({"long": [-10.0], "short": [2.85]}, 1e-5, [1.1])
    assert abs(r["long"][0] - (-10.0 * 1e-5 * 500 / 1.1)) < 1e-12 and abs(r["short"][0] - (2.85 * 1e-5 * 500 / 1.1)) < 1e-12
    # cycle swaps: the margin of the cycle's side over its hours / 24 x the rate; open cycles and the other side do not count
    ep = np.asarray([T._ep("2020-01-01") + 3600 * i for i in range(48)], dtype=np.int64)
    mg = {"long": np.full(48, 100.0), "short": np.full(48, 50.0)}
    cyc = [{"direction": 1, "closed": True, "profit": 1.0, "open_time": "2020-01-01T00:00:00", "close_time": "2020-01-01T23:00:00"},
           {"direction": -1, "closed": True, "profit": 1.0, "open_time": "2020-01-01T00:00:00", "close_time": "2020-01-02T23:00:00"},
           {"direction": 1, "closed": False, "profit": None, "open_time": "2020-01-02T00:00:00", "close_time": None}]
    sw = cycle_swaps(cyc, ep, mg, {"long": np.full(48, -0.01), "short": np.full(48, 0.02)})
    assert abs(sw[0] - (-0.01 * 100.0 * 24 / 24.0)) < 1e-9 and abs(sw[1] - (0.02 * 50.0 * 48 / 24.0)) < 1e-9 and sw[2] is None, sw
    # alignment: same length, directions and open times
    a0, a1 = T._ep("2020-01-01"), T._ep("2020-01-03")
    pr, n_c, lost = match_cycles(cyc, [dict(c) for c in cyc], a0, a1)
    assert len(pr) == 2 and n_c == 2 and lost == 0                                        # the open cycle is not a pair
    pr, n_c, lost = match_cycles(cyc, cyc[:1], a0, a1)
    assert len(pr) == 1 and n_c == 2 and lost == 1                                        # an arm without the short cycle: one lost
    pr, n_c, lost = match_cycles(cyc, [dict(cyc[0], direction=-1)] + cyc[1:], a0, a1)
    assert len(pr) == 1 and lost == 1, (len(pr), lost)                                    # the direction is part of the key
    extra = [dict(cyc[0], open_time="2019-12-01T00:00:00", close_time="2019-12-30T00:00:00")] + cyc       # a pre-window cycle in the control only: outside the window, not counted, not lost
    pr, n_c, lost = match_cycles(extra, [dict(c) for c in cyc], a0, a1)
    assert len(pr) == 2 and n_c == 2 and lost == 0, (len(pr), n_c, lost)
    pr, n_c, lost = match_cycles(cyc, [dict(c) for c in cyc], T._ep("2020-01-02"), a1)           # the window cuts by the close date: [2020-01-02, 2020-01-03) holds only the cycle closed that day
    assert len(pr) == 1 and pr[0][0]["direction"] == -1
    pr, n_c, lost = match_cycles(cyc, [dict(c) for c in cyc], a0, T._ep("2020-01-02"))           # the window END is exclusive: the cycle closed on 2020-01-02 is out
    assert len(pr) == 1 and n_c == 1 and pr[0][0]["direction"] == 1
    # a whole cell on a synthetic pair: with the rates equal to today's (a flat world at the fetch date's rates) the era swap equals the engine's own swap per direction (the calibration absorbs the proxy)
    n = 48
    side = lambda m: {"hour_epoch": [int(x) for x in ep], "floating_close": [0.0] * n, "floating_min": [0.0] * n, "margin_close": [m] * n}      # noqa: E731
    cycles_ctl = [dict(cyc[0], profit=10.0 - 0.5), dict(cyc[1], profit=4.0 + 0.2), dict(cyc[2])]
    cycles_off = [dict(cyc[0], profit=10.0), dict(cyc[1], profit=4.0), dict(cyc[2])]
    ctl = {"symbol": "TST", "window": ["2020-01-01", "2020-01-03"], "sides": {"long": side(100.0), "short": side(50.0)}, "cycles_raw": cycles_ctl}
    off = {"symbol": "TST", "window": ["2020-01-01", "2020-01-03"], "sides": ctl["sides"], "cycles_raw": cycles_off}
    flat = {"USD": ([T._ep("2000-01-01")], [1.0]), "JPY": ([T._ep("2000-01-01")], [0.0])}
    spec = Spec(swap_long=-10.0, swap_short=-6.0)                                                                  # both markups real: the flat world reproduces the specification
    ref = {"epoch": T._ep("2026-07-10"), "price": 1.1}
    res = cell("USDJPY", "mid", ctl, off, flat, spec, 1.1, ref, lambda s, y, fb: 1.1)
    assert res["aligned"] and abs(res["swap_T"] - (-0.5 + 0.2)) < 1e-9 and abs(res["swap_E"] - res["swap_T"]) < 1e-6, (res["swap_T"], res["swap_E"])
    era_profits = [c[1] for c in res["legs"]["era"]["cycles"]]                                                                    # per direction: the long cycle gives 9.5, the short one 4.2 (not just the total)
    assert len(era_profits) == 2 and abs(era_profits[0] - 9.5) < 1e-6 and abs(era_profits[1] - 4.2) < 1e-6, era_profits
    assert abs(sum(c[1] for c in res["legs"]["off"]["cycles"]) - 14.0) < 1e-9 and abs(sum(c[1] for c in res["legs"]["control"]["cycles"]) - 13.7) < 1e-9
    # a world with NO carry and no markups changes nothing but the markup part: swap(E) is smaller in magnitude than a world with a big differential for the paying direction
    big = {"USD": ([T._ep("2000-01-01")], [6.0]), "JPY": ([T._ep("2000-01-01")], [0.0])}
    res_big = cell("USDJPY", "mid", ctl, off, big, spec, 1.1, ref, lambda s, y, fb: 1.1)
    assert res_big["aligned"] and res_big["swap_E"] != res["swap_E"], "a different rate world must give a different swap"
    # lists that differ are refused, not guessed
    lost_res = cell("USDJPY", "mid", ctl, dict(off, cycles_raw=cycles_off[:1] + cycles_off[2:]), flat, spec, 1.1, ref, lambda s, y, fb: 1.1)      # the arm lacks the short cycle: refused, not guessed
    assert lost_res["aligned"] is False and lost_res["matched"] == (2, 1, 1), lost_res
    cut_off = dict(off, cycles_raw=[dict(cycles_off[0], open_time="2019-12-01T00:00:00")] + cycles_off)            # an extra arm cycle outside the control's list does not matter
    assert cell("USDJPY", "mid", ctl, cut_off, flat, spec, 1.1, ref, lambda s, y, fb: 1.1)["aligned"] is True
    # the judge on hand-made portfolios
    def pf(c, o, e_):
        return {"years": 7.3, "n": 9, "control": {"income": c}, "off": {"income": o}, "era": {"income": e_}}
    def cl(c, o, e_):
        return {"control": {"income": c}, "off": {"income": o}, "era": {"income": e_}}
    cells_ok = {("S%d" % i, "mid"): cl(-100.0, 0.0, -30.0) for i in range(9)}
    got = [v for _, v, _ in judge({"mid": pf(-81213.0, 4334.0, -30000.0), "early": pf(100000.0, 110000.0, 102000.0)}, cells_ok)]
    assert got == ["СБЫЛОСЬ", "СБЫЛОСЬ", "СБЫЛОСЬ", "не сработало"], got
    got = [v for _, v, _ in judge({"mid": pf(-81213.0, 4334.0, -70000.0), "early": pf(100000.0, 110000.0, 125000.0)}, {("S%d" % i, "mid"): cl(-100.0, 0.0, -130.0) for i in range(9)})]
    assert got == ["ПРОМАХ", "ПРОМАХ", "ПРОМАХ", "СРАБОТАЛО"], got
    assert judge({"mid": None, "early": None}, {})[0][1] == "НЕ СЧИТАЛОСЬ"
    boundary = [v for _, v, _ in judge({"mid": pf(-81213.0, 4334.0, -39999.0), "early": pf(100000.0, 110000.0, 102000.0)}, {("S%d" % i, "mid"): cl(-100.0, 0.0, -30.0 if i < 7 else -130.0) for i in range(9)})]
    assert boundary[0] == "СБЫЛОСЬ" and boundary[1] == "СБЫЛОСЬ", boundary                                          # 7 of 9 agree: holds
    six = [v for _, v, _ in judge({"mid": pf(-81213.0, 4334.0, -39999.0), "early": pf(100000.0, 110000.0, 102000.0)}, {("S%d" % i, "mid"): cl(-100.0, 0.0, -30.0 if i < 6 else -130.0) for i in range(9)})]
    assert six[1] == "ПРОМАХ", six
    # the price cache: a calendar year with too few bars falls back to the era median; one with enough is the median of the year, cached
    cache = {}
    assert price_of_year("USDJPY", 2012, 99.0, reader=lambda *a: {i: 80.0 for i in range(100)}, cache=cache) == 99.0
    assert price_of_year("USDJPY", 2013, 99.0, reader=lambda *a: {i: 90.0 + (i % 3) for i in range(600)}, cache=cache) == 91.0 and cache["USDJPY|2013"] == 91.0
    try:
        price_ref("USDJPY", T._ep("2026-07-10"), reader=lambda *a: {1: 1.0})
        raise AssertionError("must refuse a reference price from a handful of bars")
    except ValueError:
        pass
    hp = hourly_prices("USDJPY", [T._ep("2012-06-01"), T._ep("2013-06-01")], 99.0, lambda s, y, fb: float(y))
    assert list(hp) == [2012.0, 2013.0]
    # the friction hook: in a flat world that reproduces today's specification the years' swap arrays EQUAL the constant 'pess' frame (spec swap, spread 3 pips) and 'era_s07' differs from it only by the spread;
    # scenarios the hook does not know get None (they fall back to the constant frames); a hedge BUY pays the LONG swap and a hedge SELL the SHORT swap
    import t534_friction as F
    flat_eur = {"EUR": ([T._ep("2000-01-01")], [1.0]), "USD": ([T._ep("2000-01-01")], [0.0])}
    sp3 = Spec(swap_long=-10.0, swap_short=-30.0)
    hook = era_terms_builder(flat_eur, lambda s: sp3, lambda s, spec: {"epoch": T._ep("2026-07-10"), "price": 1.1}, lambda s, y, fb: 1.1, lambda s, e: 1.1)
    ep_h = [T._ep("2012-06-01") + 3600 * i for i in range(5)]
    t30 = hook("era_s30", "EURUSD", "early", ep_h)
    pess = F.pair_terms("EURUSD", "pess", 1.1, sp3)
    assert hook("opt", "EURUSD", "early", ep_h) is None and hook("pess", "EURUSD", "early", ep_h) is None
    for d in (1, -1):
        assert len(t30["swap_arr"][d]) == 5 and all(abs(x - pess["swap_day"][d]) < 1e-9 for x in t30["swap_arr"][d]), (d, t30["swap_arr"][d], pess["swap_day"][d])
    assert abs(t30["spread"] - pess["spread"]) < 1e-12 and abs(hook("era_s07", "EURUSD", "early", ep_h)["spread"] - 0.7 / 3.0 * pess["spread"]) < 1e-12
    assert t30["swap_arr"][1][0] != t30["swap_arr"][-1][0], "the BUY hedge and the SELL hedge pay different swaps"
    # judge_friction in the CONSISTENT era world: e2 early not below 0.50, e3 mid not above 0 with two of three GBP legs worse than control, the decision 'build' only for a mid ratio above 0.20
    def pfr(e07, m07):
        mk = lambda y: {"yearly": y}                                                         # noqa: E731
        return {"early": {"account": {(0.25, "era_s07"): mk(e07), (0.25, "era_s30"): mk(e07 - 0.05)}},
                "mid": {"account": {(0.25, "era_s07"): mk(m07), (0.25, "era_s30"): mk(m07 - 0.05)}}}

    def gc(s, era, ctl, arm):
        return {"control": {"yearly": ctl}, ("side", 0.25, "era_s07"): {"yearly": arm}}
    gbp_bad = {(s, "mid"): gc(s, "mid", 0.0, -0.1) for s in ("GBPCAD", "GBPCHF", "GBPNZD")}
    got = judge_friction(gbp_bad, pfr(0.53, -0.08))
    assert [v for _, v, _ in got] == ["СБЫЛОСЬ", "СБЫЛОСЬ", "НЕ СТРОИТЬ"], got
    got = judge_friction({(s, "mid"): gc(s, "mid", 0.0, 0.1) for s in ("GBPCAD", "GBPCHF", "GBPNZD")}, pfr(0.40, 0.25))
    assert [v for _, v, _ in got] == ["ПРОМАХ", "ПРОМАХ", "СТРОИТЬ"], got
    assert judge_friction({}, None)[0][1] == "НЕ СЧИТАЛОСЬ"
    # the boundaries: e2 at exactly 0.50 holds and just under does not; e3 misses for a mid ratio above 0 even with all three GBP legs worse; two of three worse holds, one of three does not;
    # the decision is 'not to build' at exactly 0.20 and 'build' just above it
    assert judge_friction(gbp_bad, pfr(0.50, -0.08))[0][1] == "СБЫЛОСЬ" and judge_friction(gbp_bad, pfr(0.4999, -0.08))[0][1] == "ПРОМАХ"
    assert judge_friction(gbp_bad, pfr(0.53, 0.05))[1][1] == "ПРОМАХ"
    two_bad = {("GBPCAD", "mid"): gc("GBPCAD", "mid", 0.0, -0.1), ("GBPCHF", "mid"): gc("GBPCHF", "mid", 0.0, -0.1), ("GBPNZD", "mid"): gc("GBPNZD", "mid", 0.0, 0.1)}
    one_bad = {("GBPCAD", "mid"): gc("GBPCAD", "mid", 0.0, -0.1), ("GBPCHF", "mid"): gc("GBPCHF", "mid", 0.0, 0.1), ("GBPNZD", "mid"): gc("GBPNZD", "mid", 0.0, 0.1)}
    assert judge_friction(two_bad, pfr(0.53, -0.08))[1][1] == "СБЫЛОСЬ" and judge_friction(one_bad, pfr(0.53, -0.08))[1][1] == "ПРОМАХ"
    assert judge_friction(gbp_bad, pfr(0.53, 0.20))[2][1] == "НЕ СТРОИТЬ" and judge_friction(gbp_bad, pfr(0.53, 0.2001))[2][1] == "СТРОИТЬ"
    # era_doc: the matched closed cycles carry the years' profit, the open cycle and the unmatched ones keep theirs, the saved document is not touched, a cycle the map does not know stays
    res_e = cell("USDJPY", "mid", ctl, off, big, spec, 1.1, ref, lambda s, y, fb: 1.1)
    ed = era_doc(ctl, res_e)
    key0, key1 = (1, cyc[0]["open_time"]), (-1, cyc[1]["open_time"])
    assert abs(ed["cycles_raw"][0]["profit"] - res_e["era_profit"][key0]) < 1e-12 and abs(ed["cycles_raw"][1]["profit"] - res_e["era_profit"][key1]) < 1e-12
    assert abs(ed["cycles_raw"][0]["profit"] - 9.5) < 1e-9, "in this world the long cycle keeps today's swap (-0.5): its era profit is the swap-off 10.0 plus that swap"
    assert ed["cycles_raw"][1]["profit"] != ctl["cycles_raw"][1]["profit"] and ed["cycles_raw"][2] is ctl["cycles_raw"][2], "the short cycle changes (its markup is clipped in this world), the open cycle is left as it is"
    assert ctl["cycles_raw"][0]["profit"] == cycles_ctl[0]["profit"] == 9.5 and ed is not ctl and ed["cycles_raw"] is not ctl["cycles_raw"], "the saved document must not be touched"
    stray = dict(ctl, cycles_raw=ctl["cycles_raw"] + [dict(cyc[0], open_time="2019-01-01T00:00:00", close_time="2019-01-02T00:00:00", profit=77.0)])
    assert era_doc(stray, res_e)["cycles_raw"][-1]["profit"] == 77.0
    print("t537_era_swap self-test: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--friction", action="store_true", help="the T-534 lock with the swap of the years (docs/reports/T534_friction_era.txt)")
    ap.add_argument("--write", default=None)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.report or a.friction:
        text = friction_report() if a.friction else report()
        if a.write:
            with io.open(a.write, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            print("отчёт: %s" % a.write)
        else:
            sys.stdout.write(text)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
