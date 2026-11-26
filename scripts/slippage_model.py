#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-155: a slippage MODEL read out of the accumulated live-fill dataset.

WHY THIS EXISTS BESIDE scripts/t155_slippage.py. That instrument is the
COLLECTOR: it reads the live bot's write-ahead log (read-only), pairs
intent -> result by cid and appends new pairs into data/live_fills/fills.jsonl
so a redeploy that truncates the wal cannot destroy the sample. This one is
the MODEL: it never touches the wal or the bot, reads only the accumulated
dataset, and turns it into per-symbol / per-side numbers plus a cost estimate
the lab can compare against the spread it already pays.

The reason the lab needs it at all: the engine models NO slippage. Its fills
land exactly on the intended price (the cost recipe is `--enable-swap
--enable-commission --delay-min-ms 0 --delay-max-ms 0`, i.e. swap and
commission ON, execution delay OFF), so every conclusion about tiny takes is
an UPPER estimate of income and a LOWER estimate of cost.

SIGN CONVENTION, everywhere in this file: ADVERSE IS POSITIVE.

    a BUY  deal  ->  (fill - intent) / pip     paying more is bad
    a SELL deal  ->  (intent - fill) / pip     getting less is bad

The side of a `close_position` record is not in the record itself - it
carries a ticket, not is_buy. It is resolved through the ticket: an MT5
market open's position ticket is the `order` id of its own result. A close
whose opening order is not in the dataset is COUNTED AND NAMED, never
guessed.

PIP SIZE IS A REFUSAL, NOT A GUESS. A symbol whose pip size cannot be
sourced stops the instrument loudly (exit code 3) instead of being silently
scaled by somebody's favourite constant. Sources, in order: the file given
by --pip-sizes (tick_cache/pip_sizes.json by default), then
tick_cache/<SYM>/spec.json, then the project's own hardcoded EURUSD spec
(python_bridge/symbol_spec.py::_EURUSD_FALLBACK - EURUSD has no spec.json in
this repo). The source used is printed for every symbol.

UNDER-SAMPLE IS ALSO A REFUSAL. Below --min-n judged pairs (200 by the
task's own acceptance) the tables are printed as the STATE OF COLLECTION and
the verdict line says so; exit code 2. A median over a few dozen fills is
not a slippage model.

    python -X utf8 scripts/slippage_model.py
    python -X utf8 scripts/slippage_model.py --fills <path> --min-n 0
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DEFAULT_FILLS = os.path.join(ROOT, "data", "live_fills", "fills.jsonl")
DEFAULT_PIPS = os.path.join(ROOT, "tick_cache", "pip_sizes.json")
DEFAULT_SPECS = os.path.join(ROOT, "tick_cache")
DEFAULT_SPREADS = os.path.join(ROOT, "docs", "reports",
                               "T161_alfa_day_spreads.json")
DEFAULT_TXT = os.path.join(ROOT, "docs", "reports", "T155_slippage.txt")
DEFAULT_JSON = os.path.join(ROOT, "docs", "reports", "T155_slippage.json")

#: below this many judged pairs the verdict is a refusal (T-155 accept).
MIN_N = 200

#: EURUSD carries no tick_cache/EURUSD/spec.json - the engine's own hardcoded
#: fallback is the source of record for it (python_bridge/symbol_spec.py).
EURUSD_FALLBACK = {"digits": 5, "point": 0.00001, "contract_size": 100000.0,
                   "tick_value": 1.0, "tick_size": 0.00001,
                   "currency_profit": "USD"}

#: broker-side decorations on a symbol name: Alfa-Forex quotes EURUSDrfd.
SYMBOL_SUFFIXES = ("rfd", "_i", ".m", "micro", "m", "c", "pro", "ecn")

#: hour-of-day buckets, UTC. Hourly cells over a few dozen fills stand on one
#: trade each; six-hour buckets are the coarsest split that still separates
#: the thin Asian book from the London/NY overlap.
HOUR_BUCKETS = ((0, 6, "00-05 UTC (Азия)"),
                (6, 12, "06-11 UTC (Европа)"),
                (12, 18, "12-17 UTC (Европа+США)"),
                (18, 24, "18-23 UTC (США, вечер)"))

#: ops that fill at the market the moment they are sent.
MARKET_OPS = ("market_open", "close_position", "market_close")


class PipSizeUnknown(Exception):
    """A symbol whose pip size no source can supply. Fatal on purpose."""


# ------------------------------------------------------------------ sources


def normalize_symbol(symbol: str, known) -> str:
    """Strip a broker decoration when the bare name is one we know.

    EURUSDrfd -> EURUSD, but only if EURUSD is actually in `known`; an
    unrecognised name is returned untouched so the refusal names what the
    data really said.
    """
    if not symbol:
        return symbol
    if symbol in known:
        return symbol
    for suf in SYMBOL_SUFFIXES:
        if symbol.lower().endswith(suf):
            base = symbol[: len(symbol) - len(suf)]
            if base in known:
                return base
    return symbol


def rel(path: str) -> str:
    """Repo-relative when the path is inside the tree - a committed report
    must not carry one machine's absolute paths."""
    if not path:
        return path
    try:
        r = os.path.relpath(os.path.abspath(path), ROOT)
    except ValueError:
        return os.path.abspath(path)
    return r.replace("\\", "/") if not r.startswith("..") \
        else os.path.abspath(path)


def read_json(path: str):
    if not path or not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def spec_pip(spec: dict) -> float:
    """The project's pip convention: 10 points on 3/5-digit symbols."""
    point = float(spec["point"])
    return point * 10.0 if int(spec.get("digits", 0)) in (3, 5) else point


def spec_money_per_pip_001(spec: dict, pip: float) -> float:
    """Account-currency profit of 1 pip on a 0.01 lot.

    usd_per_unit_per_lot mirrors SymbolSpec: the exact contract size for a
    USD-profit symbol, the tick_value/tick_size snapshot otherwise.
    """
    if str(spec.get("currency_profit", "")) == "USD":
        per_unit = float(spec["contract_size"])
    else:
        per_unit = float(spec["tick_value"]) / float(spec["tick_size"])
    return round(0.01 * pip * per_unit, 8)   # 0.10000000000000002 helps nobody


class PipResolver:
    """Pip size and pip money per symbol, with the source named for each."""

    def __init__(self, pip_file: str = DEFAULT_PIPS,
                 spec_dir: str = DEFAULT_SPECS, allow_builtin: bool = True):
        self.pip_file = pip_file
        self.spec_dir = spec_dir
        self.allow_builtin = allow_builtin
        self.table = read_json(pip_file) or {}
        if not isinstance(self.table, dict):
            self.table = {}
        self._cache = {}

    def known_names(self):
        names = set(self.table)
        try:
            names |= {d for d in os.listdir(self.spec_dir)
                      if os.path.isfile(os.path.join(self.spec_dir, d,
                                                     "spec.json"))}
        except OSError:
            pass
        if self.allow_builtin:
            names.add("EURUSD")
        return names

    def _spec(self, symbol: str):
        p = os.path.join(self.spec_dir, symbol, "spec.json")
        try:
            return read_json(p)
        except Exception:
            return None

    def resolve(self, symbol: str) -> dict:
        """{pip, pip_source, money, money_source} or raise PipSizeUnknown."""
        if symbol in self._cache:
            return self._cache[symbol]
        spec = self._spec(symbol)
        pip = money = None
        pip_src = money_src = None
        if symbol in self.table:
            try:
                pip = float(self.table[symbol])
                pip_src = os.path.basename(self.pip_file)
            except (TypeError, ValueError):
                pip = None
        if spec:
            try:
                spec_p = spec_pip(spec)
            except Exception:
                spec_p = None
            if pip is None and spec_p:
                pip, pip_src = spec_p, f"tick_cache/{symbol}/spec.json"
            if pip:
                try:
                    money = spec_money_per_pip_001(spec, pip)
                    money_src = f"tick_cache/{symbol}/spec.json"
                except Exception:
                    money = None
        if pip is None and self.allow_builtin and symbol == "EURUSD":
            pip = spec_pip(EURUSD_FALLBACK)
            pip_src = "symbol_spec.py::_EURUSD_FALLBACK"
        if money is None and self.allow_builtin and symbol == "EURUSD" and pip:
            money = spec_money_per_pip_001(EURUSD_FALLBACK, pip)
            money_src = "symbol_spec.py::_EURUSD_FALLBACK"
        if not pip:
            raise PipSizeUnknown(symbol)
        out = {"pip": pip, "pip_source": pip_src,
               "money_per_pip_per_001lot": money, "money_source": money_src}
        self._cache[symbol] = out
        return out


# ------------------------------------------------------------------ reading


def read_fills(path: str):
    """(rows, n_bad). A truncated tail line is skipped, never fatal."""
    rows, bad = [], 0
    if not os.path.exists(path):
        return rows, bad
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except Exception:
                bad += 1
                continue
            if isinstance(rec, dict):
                rows.append(rec)
            else:
                bad += 1
    return rows, bad


def dedup_by_cid(rows):
    """First occurrence of a cid wins; rows without a cid all survive."""
    seen, out = set(), []
    for r in rows:
        cid = r.get("cid")
        if cid is not None:
            if cid in seen:
                continue
            seen.add(cid)
        out.append(r)
    out.sort(key=lambda r: (r.get("intent_ts") or 0.0, str(r.get("cid"))))
    return out


def position_sides(rows):
    """order id -> is_buy of the position it opened."""
    out = {}
    for r in rows:
        if r.get("op") == "market_open" and r.get("order") is not None:
            if r.get("is_buy") is not None:
                out[r["order"]] = bool(r["is_buy"])
    return out


def exec_class(op: str) -> str:
    """"рыночная" for a market fill, "отложенная" for a pending order."""
    o = (op or "").lower()
    if o in MARKET_OPS:
        return "рыночная"
    if o.startswith("place_") or "pending" in o or "limit" in o \
            or "stop" in o:
        return "отложенная"
    return "неизвестна"


def hour_bucket(ts) -> str:
    if ts is None:
        return "время неизвестно"
    h = _dt.datetime.fromtimestamp(float(ts), _dt.timezone.utc).hour
    for lo, hi, name in HOUR_BUCKETS:
        if lo <= h < hi:
            return name
    return "время неизвестно"


def judge(rows, pips: PipResolver, known=None):
    """[(row, symbol, deal_is_buy, adverse_pips)], {reason: count}.

    Raises PipSizeUnknown for the FIRST symbol no source can size - that is
    the loud refusal, and it happens before any number is printed.
    """
    known = known if known is not None else pips.known_names()
    sides = position_sides(rows)
    judged, skipped = [], {}
    for r in rows:
        sym = normalize_symbol(r.get("symbol") or "", known)
        if not sym:
            skipped["символ не указан"] = skipped.get("символ не указан", 0) + 1
            continue
        if r.get("intent_price") is None or r.get("fill_price") is None:
            key = "нет цены замысла или цены филла"
            skipped[key] = skipped.get(key, 0) + 1
            continue
        op = r.get("op")
        if op == "market_open":
            deal_is_buy = r.get("is_buy")
            if deal_is_buy is None:
                key = "market_open без is_buy"
                skipped[key] = skipped.get(key, 0) + 1
                continue
            deal_is_buy = bool(deal_is_buy)
        elif op in ("close_position", "market_close"):
            pos = sides.get(r.get("ticket"))
            if pos is None:
                key = "закрытие: сторона позиции неизвестна"
                skipped[key] = skipped.get(key, 0) + 1
                continue
            deal_is_buy = not pos           # closing a buy sells, and back
        elif r.get("is_buy") is not None:
            deal_is_buy = bool(r.get("is_buy"))
        else:
            key = f"операция вне разбора: {op}"
            skipped[key] = skipped.get(key, 0) + 1
            continue
        info = pips.resolve(sym)            # raises on an unknown symbol
        d = float(r["fill_price"]) - float(r["intent_price"])
        if not deal_is_buy:
            d = -d
        val = round(d / info["pip"], 3)
        judged.append((r, sym, deal_is_buy, 0.0 if val == 0 else val))
    return judged, skipped


# --------------------------------------------------------------- statistics


def quantile(vals, q: float):
    if not vals:
        return None
    s = sorted(vals)
    if len(s) == 1:
        return float(s[0])
    pos = q * (len(s) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(s) - 1)
    frac = pos - lo
    return s[lo] * (1.0 - frac) + s[hi] * frac


def describe(vals) -> dict:
    n = len(vals)
    if not n:
        return {"n": 0, "median_pips": None, "p90_pips": None,
                "mean_pips": None, "adverse_share": None, "zero_share": None}
    return {
        "n": n,
        "median_pips": round(quantile(vals, 0.5), 4),
        "p90_pips": round(quantile(vals, 0.9), 4),
        "mean_pips": round(sum(vals) / n, 4),
        "adverse_share": round(sum(1 for v in vals if v > 1e-9) / n, 4),
        "zero_share": round(sum(1 for v in vals if abs(v) <= 1e-9) / n, 4),
    }


def group(judged, key):
    out = {}
    for item in judged:
        out.setdefault(key(item), []).append(item[3])
    return out


def build_model(judged, pips: PipResolver, spreads=None, min_n: int = MIN_N):
    """The whole model as plain data - the printer and the JSON share it."""
    symbols = sorted({s for _r, s, _b, _v in judged})
    model = {"symbols": {}, "by_hour_bucket": {}, "by_exec": {},
             "by_op": {}, "cost": {}, "pip_sizes": {},
             "n_judged": len(judged), "min_n": min_n,
             "verdict": ("СУДИМО" if len(judged) >= min_n
                         else "ОТКАЗ СУДИТЬ")}
    for sym in symbols:
        sub = [it for it in judged if it[1] == sym]
        vals = [it[3] for it in sub]
        model["pip_sizes"][sym] = pips.resolve(sym)
        model["symbols"][sym] = {
            "all": describe(vals),
            "buy": describe([it[3] for it in sub if it[2]]),
            "sell": describe([it[3] for it in sub if not it[2]]),
        }
        model["by_hour_bucket"][sym] = {
            k: describe(v) for k, v in
            sorted(group(sub, lambda it: hour_bucket(
                it[0].get("result_ts") or it[0].get("intent_ts"))).items())
        }
        model["by_exec"][sym] = {
            k: describe(v) for k, v in
            sorted(group(sub, lambda it: exec_class(it[0].get("op"))).items())
        }
        model["by_op"][sym] = {
            k: describe(v) for k, v in
            sorted(group(sub, lambda it: str(it[0].get("op"))).items())
        }
        model["cost"][sym] = cost_row(sym, model["symbols"][sym]["all"],
                                      model["pip_sizes"][sym], spreads)
    return model


def spread_pips_for(symbol: str, spreads):
    """(pips, source-key) from the T-161 Alfa snapshot, or (None, None)."""
    if not spreads:
        return None, None
    rows = spreads.get("rows") if isinstance(spreads, dict) else None
    if not isinstance(rows, dict):
        return None, None
    for key, row in rows.items():
        if not isinstance(row, dict):
            continue
        base = key
        for suf in SYMBOL_SUFFIXES:
            if base.lower().endswith(suf) and len(base) > len(suf):
                cand = base[: len(base) - len(suf)]
                if cand == symbol:
                    base = cand
                    break
        if base == symbol or key == symbol:
            val = row.get("pips")
            if val is not None:
                return float(val), key
    return None, None


def snapshot_pip_of(name: str) -> float:
    """The pip the T-161 spread snapshot is written in (scripts/t161_alfa_spread_snapshot.py pip_of):
    imported, never copied, so there is ONE definition of what that file's 'pips' mean."""
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    from t161_alfa_spread_snapshot import pip_of
    return pip_of(name)


def pip_agrees(symbol: str, model_pip: float) -> bool:
    """Does the pip this model divides slippage by equal the snapshot's pip for the symbol?

    XAUUSD does not (spec_pip gives 0.01 = one point, the snapshot 0.1): dividing slippage pips by
    snapshot pips made slip/spread 10x too high and the spread money 10x too low (rv-drivers-2 A1)."""
    return abs(snapshot_pip_of(symbol) - float(model_pip)) < 1e-12


def cost_row(symbol, stats, pipinfo, spreads):
    """Adverse slippage as money per 0.01 lot, beside the spread.

    The PRICE of slippage is the MEAN (an expected cost per fill): fills are heavy-tailed with a mass at
    zero, and 70 percent exact + 30 percent 5-pip fills give a median of 0.0 - a free-looking cost against a
    true mean of 1.5 pips (rv-drivers-2 A8, rv-tests-4 G2-F01). The median keys are kept for reading beside it.
    """
    med = stats.get("median_pips")
    p90 = stats.get("p90_pips")
    mean = stats.get("mean_pips")
    money = pipinfo.get("money_per_pip_per_001lot")
    spr, spr_key = spread_pips_for(symbol, spreads)
    agrees = None
    if spr is not None:
        # the snapshot's pips are in ITS pip; restate them in the model's pip through price, so slippage
        # and spread are divided in one unit
        snap_pip = snapshot_pip_of(spr_key)
        agrees = abs(snap_pip - float(pipinfo["pip"])) < 1e-12
        spr = spr * snap_pip / float(pipinfo["pip"])

    def usd(pips_value):
        return (round(pips_value * money, 5)
                if pips_value is not None and money else None)

    out = {
        "median_adverse_pips": med,
        "mean_adverse_pips": mean,
        "p90_adverse_pips": p90,
        "money_per_pip_per_001lot": money,
        "cost_usd_per_001lot": usd(mean),
        "slip_mean_usd_per_001lot": usd(mean),
        "slip_usd_per_001lot": usd(med),
        "slip_p90_usd_per_001lot": usd(p90),
        "spread_pips": spr,
        "spread_source": spr_key,
        "spread_pip_agrees_with_snapshot": agrees,
        "spread_usd_per_001lot": usd(spr),
        "slip_over_spread": (round(med / spr, 4)
                             if med is not None and spr else None),
        "p90_over_spread": (round(p90 / spr, 4)
                            if p90 is not None and spr else None),
        "mean_over_spread": (round(mean / spr, 4)
                             if mean is not None and spr else None),
    }
    # a round trip pays the slippage twice - once in, once out
    out["roundtrip_slip_usd_per_001lot"] = (
        round(2.0 * out["slip_usd_per_001lot"], 5)
        if out["slip_usd_per_001lot"] is not None else None)
    out["roundtrip_cost_usd_per_001lot"] = (
        round(2.0 * out["cost_usd_per_001lot"], 5)
        if out["cost_usd_per_001lot"] is not None else None)
    return out


# ------------------------------------------------------------------ printing


def _f(x, nd=3) -> str:
    if x is None:
        return "n/a"
    if x == 0:
        x = 0.0                      # "-0.000" is a float artefact
    return f"{x:.{nd}f}"


def table(title, rows, out):
    out.append("")
    out.append(title)
    out.append(f"  {'группа':<26} {'сделок':>7} {'медиана':>9} {'p90':>9} "
               f"{'среднее':>9} {'против нас':>11} {'нулевых':>9}")
    for label, st in rows:
        out.append(f"  {label:<26} {st['n']:>7} {_f(st['median_pips']):>9} "
                   f"{_f(st['p90_pips']):>9} {_f(st['mean_pips']):>9} "
                   f"{_f(st['adverse_share'], 2):>11} "
                   f"{_f(st['zero_share'], 2):>9}")


def render(model, meta, skipped) -> str:
    out = []
    out.append("=" * 78)
    out.append("T-155: СЛИППЕДЖ ЖИВОГО БОТА, замысел -> филл. Прогонов движка ноль.")
    out.append("=" * 78)
    out.append(f"  собран:   {meta['generated_at']}")
    out.append(f"  датасет:  {meta['fills_path']}")
    out.append(f"  строк {meta['n_rows']}, битых {meta['n_bad']}, "
               f"после дедупа по cid {meta['n_rows_dedup']}, "
               f"судимых {model['n_judged']}, "
               f"вне суда {sum(skipped.values())}")
    for why, k in sorted(skipped.items()):
        out.append(f"    - {why}: {k}")
    if meta.get("window"):
        out.append(f"  окно данных: {meta['window']}")
    out.append("  ЗНАК: ПОЛОЖИТЕЛЬНЫЙ = ПРОТИВ НАС (купили дороже замысла / "
               "продали дешевле). Единицы - пипсы.")
    out.append("")
    out.append("РАЗМЕР ПИПСА (источник назван; неизвестный символ = отказ)")
    for sym, info in sorted(model["pip_sizes"].items()):
        money = info.get("money_per_pip_per_001lot")
        money_txt = (f"{money:.4f} в валюте счёта за пипс на 0.01 лота "
                     f"[{info.get('money_source')}]" if money
                     else "цена пипса НЕИЗВЕСТНА")
        out.append(f"  {sym:<10} пипс {info['pip']:<10.6g} "
                   f"[{info['pip_source']}]; {money_txt}")

    for sym in sorted(model["symbols"]):
        s = model["symbols"][sym]
        rows = [("все сделки", s["all"]),
                ("покупки (buy)", s["buy"]),
                ("продажи (sell)", s["sell"])]
        table(f"{sym}: СЛИППЕДЖ ПО СТОРОНЕ СДЕЛКИ, пипсы", rows, out)
        table(f"{sym}: ПО ЧАСУ СУТОК (UTC по времени филла)",
              sorted(model["by_hour_bucket"][sym].items()), out)
        table(f"{sym}: РЫНОЧНАЯ ПРОТИВ ОТЛОЖЕННОЙ",
              sorted(model["by_exec"][sym].items()), out)
        table(f"{sym}: ПО ОПЕРАЦИИ", sorted(model["by_op"][sym].items()), out)

    out.append("")
    out.append("ЦЕНА СЛИППЕДЖА ПРОТИВ ЦЕНЫ СПРЕДА (на 0.01 лота, валюта счёта)")
    out.append(f"  {'символ':<10} {'медиана':>9} {'слип $':>9} "
               f"{'кругом $':>10} {'p90':>7} {'p90 $':>8} "
               f"{'спред пипс':>11} {'спред $':>9} "
               f"{'мед/спред':>10} {'p90/спред':>10} "
               f"{'среднее':>9} {'цена $ (по среднему)':>21} {'кругом $ (ср.)':>15}")
    for sym, c in sorted(model["cost"].items()):
        out.append(
            f"  {sym:<10} {_f(c['median_adverse_pips']):>9} "
            f"{_f(c['slip_usd_per_001lot'], 4):>9} "
            f"{_f(c['roundtrip_slip_usd_per_001lot'], 4):>10} "
            f"{_f(c['p90_adverse_pips'], 2):>7} "
            f"{_f(c['slip_p90_usd_per_001lot'], 4):>8} "
            f"{_f(c['spread_pips'], 2):>11} "
            f"{_f(c['spread_usd_per_001lot'], 4):>9} "
            f"{_f(c['slip_over_spread'], 3):>10} "
            f"{_f(c['p90_over_spread'], 3):>10} "
            f"{_f(c['mean_adverse_pips']):>9} "
            f"{_f(c['cost_usd_per_001lot'], 4):>21} "
            f"{_f(c['roundtrip_cost_usd_per_001lot'], 4):>15}")
    out.append(f"  снимок спредов: {meta.get('spreads_path')}")
    out.append("  спред - дневной снимок BrokerAа (T-161): EURUSD 1.4 "
               "пипса, мажоры 1.4-2.6, кроссы 4.0-5.5, XAUUSD 4.5.")
    out.append("  'кругом' = 2 x медиану: слиппедж платится и на входе, "
               "и на выходе.")
    out.append("  ЦЕНА СЛИППЕДЖА - ПО СРЕДНЕМУ (колонки справа), а не по медиане: при массе точных "
               "филлов медиана даёт 0, среднее - настоящую цену.")
    out.append("  Спред пересчитан в пипс ЭТОЙ модели через цену (пипс снимка T-161 у золота 0.1, "
               "здесь 0.01): слип и спред делятся в одной единице.")
    out.append("  ОГОВОРКА: спред и слиппедж - РАЗНЫЕ издержки и складываются; "
               "спред уже сидит в тиковых ногах бэктеста, слиппеджа в движке "
               "НЕТ вовсе (--delay-min-ms 0 --delay-max-ms 0).")
    brokers = meta.get("brokers") or []
    if len(brokers) == 1:
        out.append(f"  БРОКЕР ДАТАСЕТА: {brokers[0]} (клеймо в каждой записи, "
                   f"T-239). Снимок спредов снят у BrokerAа: отношение "
                   f"слип/спред честно только для копилки alfa, для остальных "
                   f"это сравнение ДВУХ разных брокеров.")
    elif brokers:
        out.append(f"  ОГОВОРКА О БРОКЕРЕ: в датасете смешаны {', '.join(brokers)} - "
                   f"считайте по копилке брокера (data/live_fills/<брокер>/"
                   f"fills.jsonl), иначе усредняется ровно та разница, ради "
                   f"которой T-239 и поставлен.")
    else:
        out.append("  ОГОВОРКА О БРОКЕРЕ: в записях этого датасета клейма брокера "
                   "нет (собраны до T-239), а снимок спредов снят у "
                   "BrokerAа. Отношение слип/спред поэтому может "
                   "сравнивать ДВУХ РАЗНЫХ брокеров; перенос не проверен.")

    out.append("")
    out.append("ВЕРДИКТ")
    if model["verdict"] == "СУДИМО":
        out.append(f"  судимых пар {model['n_judged']} >= {model['min_n']} - "
                   "таблицы выше можно читать как модель.")
    else:
        out.append(f"  ОТКАЗ СУДИТЬ: судимых пар {model['n_judged']} < "
                   f"{model['min_n']}. Числа выше - СОСТОЯНИЕ СБОРА, а не "
                   "модель слиппеджа: медиана в клетке часа стоит на одной-двух "
                   "сделках.")
        if meta.get("pace"):
            out.append(f"  {meta['pace']}")
    return "\n".join(out) + "\n"


def pace_line(judged, need: int) -> str:
    ts = [it[0].get("intent_ts") for it in judged if it[0].get("intent_ts")]
    if len(ts) < 2:
        return "темп неизвестен: пар меньше двух"
    span = (max(ts) - min(ts)) / 86400.0
    if span <= 0.5:
        return f"темп неизвестен: окно данных {span:.2f} суток"
    rate = len(ts) / span
    missing = need - len(ts)
    if missing <= 0:
        return "выборка уже достаточна"
    days = missing / rate
    when = _dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(days=days)
    return (f"темп {rate:.2f} пар/сутки на окне {span:.1f} суток; "
            f"не хватает {missing} -> примерно {days:.0f} суток, "
            f"то есть около {when.date()}. Темп - оценка СНИЗУ: "
            "wal обрезается при редеплое бота.")


def window_line(rows) -> str:
    ts = [r.get("intent_ts") for r in rows if r.get("intent_ts")]
    if not ts:
        return ""
    a = _dt.datetime.fromtimestamp(min(ts), _dt.timezone.utc)
    b = _dt.datetime.fromtimestamp(max(ts), _dt.timezone.utc)
    return f"{a:%Y-%m-%d %H:%M} .. {b:%Y-%m-%d %H:%M} UTC"


# -------------------------------------------------------------------- driver


def run(args) -> int:
    pips = PipResolver(args.pip_sizes, args.spec_dir,
                       allow_builtin=not args.no_builtin_pips)
    rows, bad = read_fills(args.fills)
    if not rows:
        print(f"ОТКАЗ: датасет пуст или отсутствует: {args.fills}")
        return 2
    n_raw = len(rows)
    rows = dedup_by_cid(rows)
    try:
        judged, skipped = judge(rows, pips)
    except PipSizeUnknown as exc:
        sym = exc.args[0]
        print("=" * 78)
        print("ОТКАЗ: НЕИЗВЕСТЕН РАЗМЕР ПИПСА")
        print("=" * 78)
        print(f"  символ: {sym}")
        print(f"  искали в: {args.pip_sizes}")
        print(f"            {os.path.join(args.spec_dir, sym, 'spec.json')}")
        print("  масштабировать цену в пипсы нечем, а подставить константу "
              "означало бы выдумать число - инструмент останавливается.")
        print("  лечение: дописать символ в pip_sizes.json или положить "
              "tick_cache/<СИМВОЛ>/spec.json (scripts/fetch_symbol_spec.py).")
        return 3

    spreads = read_json(args.spreads)
    model = build_model(judged, pips, spreads, args.min_n)
    meta = {
        "generated_at": _dt.datetime.now(_dt.timezone.utc)
                            .strftime("%Y-%m-%d %H:%M UTC"),
        "fills_path": rel(args.fills),
        "n_rows": n_raw,
        "n_bad": bad,
        "n_rows_dedup": len(rows),
        "window": window_line(rows),
        "pace": (pace_line(judged, args.min_n)
                 if model["verdict"] != "СУДИМО" else ""),
        "spreads_path": (rel(args.spreads) if spreads
                         else f"снимка спредов НЕТ ({rel(args.spreads)})"),
        # T-239 (06.09.2026): since the collector sweeps per broker, a record
        # CAN say whose fill it is. Named here so the broker caveat below
        # stops being blanket when the dataset is single-broker.
        "brokers": sorted({r.get("broker") for r in rows if r.get("broker")}),
    }
    text = render(model, meta, skipped)
    print(text)

    if args.out_txt:
        os.makedirs(os.path.dirname(args.out_txt) or ".", exist_ok=True)
        with open(args.out_txt, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        print(f"отчёт: {args.out_txt}")
    if args.out_json:
        os.makedirs(os.path.dirname(args.out_json) or ".", exist_ok=True)
        doc = dict(model)
        doc["meta"] = meta
        doc["skipped"] = skipped
        with open(args.out_json, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(doc, fh, ensure_ascii=False, indent=1, sort_keys=True)
        print(f"машинный вид: {args.out_json}")

    return 0 if model["verdict"] == "СУДИМО" else 2


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--fills", default=DEFAULT_FILLS,
                    help="накопленный датасет филлов, ТОЛЬКО чтение")
    ap.add_argument("--pip-sizes", default=DEFAULT_PIPS)
    ap.add_argument("--spec-dir", default=DEFAULT_SPECS)
    ap.add_argument("--spreads", default=DEFAULT_SPREADS)
    ap.add_argument("--out-txt", default=DEFAULT_TXT)
    ap.add_argument("--out-json", default=DEFAULT_JSON)
    ap.add_argument("--min-n", type=int, default=MIN_N,
                    help="ниже этого числа пар вердикт - отказ судить")
    ap.add_argument("--no-builtin-pips", action="store_true",
                    help="не использовать зашитую запасную спеку EURUSD")
    return run(ap.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
