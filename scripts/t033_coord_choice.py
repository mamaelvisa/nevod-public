#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-033 step 1: CHOOSE the normalization coordinate by measurement, zero runs.

QUESTION. To judge one geometry FAMILY across all instruments (the plan's
"main prize"), geometry axes must be expressed in units that make instruments
comparable. Candidates named on 2026-08-24 when the task was unblocked:
  (a) ladder REACH against the pair's characteristic move (from the T-145
      anatomy: transfer lives where P(ceiling) ~ 0);
  (b) take against the per-ticker COST threshold (T-120's spread+commission).
ATR is kept as a CONTROL: ATR-scaled bands were refuted by the paired court
(FINDINGS 23.08), so a candidate that cannot beat ATR is dead on arrival.

MEASUREMENT. Population: fold champions of walk-forward campaigns with >= 8
done folds. For each champion side, geometry is reduced to two axis values -
full ladder reach to the cap (engine's own tiered step arithmetic) and base
take. Each value is then expressed in each candidate's units, aggregated to
one point per (symbol, side), and the cross-symbol coefficient of variation
is compared: the coordinate that COLLAPSES transferring champions across
symbols is the one that lets one family serve many instruments.

Classification XFER/FAIL is rebuilt from wf_state by the FINDINGS 24.08
criteria (eff above the noise floor, champion money positive) and the roster
is PRINTED - the original 17-campaign roster lived in a subagent session and
is gone; this instrument is the reproducible record now.

The prediction was written into docs/tasks.yaml (T-033 detail) BEFORE the
first run of this instrument, per the standing rule.

    python -X utf8 scripts/t033_coord_choice.py
    python -X utf8 scripts/t033_coord_choice.py --floor 0.34
    python -X utf8 scripts/t033_coord_choice.py --self-test
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import statistics as st
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from python_bridge.catalog import cardfile   # noqa: E402  T-348

#: bottom of the measured noise floor 0.21-0.34 (FINDINGS): permissive on
#: purpose - a campaign whose eff cannot clear even the floor's bottom has
#: shown nothing transferable. --floor 0.34 prints the strict variant.
EFF_FLOOR = 0.21
TAIL_WINDOW_BARS = 120          # 5 trading days of H1 - deep-basket lifetime
TAIL_Q = 0.99                   # tail quantile of the rolling range
MIN_POINTS = 3                  # fewer symbol-side points than this = refuse


# ---------------------------------------------------------------- population

def wf_campaigns(min_folds: int = 8):
    """[(name, wf_state dict)] for run_catalog/*/wf_state.json with enough folds."""
    out = []
    for sp in sorted(glob.glob(os.path.join(ROOT, "run_catalog", "*", "wf_state.json"))):   # cards:ok - state files
        try:
            stt = json.load(open(sp, encoding="utf-8"))
        except Exception:                                    # noqa: BLE001
            continue
        agg = stt.get("aggregate") or {}
        if (agg.get("folds_done") or 0) >= min_folds:
            out.append((os.path.basename(os.path.dirname(sp)), stt))
    return out


def fold_champions(stt: dict):
    """[(fold, run_id, card_path, oos_net_liq | None)] for done folds."""
    out = []
    for fk in sorted(stt["folds"], key=lambda x: int(x[4:])):
        f = stt["folds"][fk]
        top = f.get("is_top") or []
        if not top:
            continue
        champ = top[0]["run_id"]
        money = None
        for r in (f.get("oos_rows") or []):
            if r.get("run_id") == champ:
                money = r.get("oos_net_liq")
                break
        cat = (f.get("catalog") or "").replace("\\", os.sep).replace("/", os.sep)
        if not os.path.isabs(cat):
            cat = os.path.join(ROOT, cat)
        # ЧЕРЕЗ cardfile, А НЕ ГЛОБОМ (T-348, чинено 21.09). Карточки каталога
        # с 06.09 лежат сжатыми, как *.json.gz, и глоб "*.json" молча давал
        # НОЛЬ: у всех фолдов пула карточка считалась отсутствующей, а это
        # читается как "чемпион не найден", а не как "прибор ослеп". Тот самый
        # класс тихого отказа, ради которого написан cardfile_lint.
        hit = cardfile.find_card(cat, "*%s*" % champ)
        out.append((fk, champ, hit, money))
    return out


def classify(stt: dict, champs, floor: float):
    """(cls, eff, money_sum, n_money) - XFER needs eff >= floor AND money > 0."""
    eff = (stt.get("aggregate") or {}).get("wf_efficiency_median")
    moneys = [m for _, _, _, m in champs if m is not None]
    money = sum(moneys) if moneys else None
    ok = (eff is not None and eff >= floor and money is not None and money > 0)
    return ("XFER" if ok else "FAIL"), eff, money, len(moneys)


# ---------------------------------------------------------------- geometry

def side_axes(cfg: dict, symbol: str, side: str):
    """(reach_pips to the cap, base take pips, cap) via the engine's tiers."""
    from python_bridge.config import SupervisorConfig
    from python_bridge.engine import tiers
    sc = SupervisorConfig(symbol=symbol, **cfg)
    s = sc.static_engine_settings(side, None)
    cap = cfg.get(f"max_open_orders_base_{side}") or cfg.get("max_open_orders") or 15
    reach = sum(float(tiers.grid_step_pips(s, lvl)) for lvl in range(2, int(cap) + 1))
    take = float(cfg.get(f"take_proffit_base_pips_{side}") or 0)
    return reach, take, int(cap)


def card_symbol(path: str):
    m = re.match(r"^([A-Z]{6}|XAUUSD|XAGUSD)_", os.path.basename(path))
    return m.group(1) if m else None


def sides_active(card: dict):
    """Which sides actually traded - from cycles' direction (1=buy, proven on
    the buy-only campaign T61: 6488/6488 cycles carry direction 1)."""
    cyc = (card.get("test_runs") or [{}])[0].get("cycles") or []
    dirs = {c.get("direction") for c in cyc}
    out = set()
    if 1 in dirs:
        out.add("buy")
    if dirs - {1, None}:
        out.add("sell")
    return out


# ---------------------------------------------------------------- symbol data

def pip_size(symbol: str):
    spec_p = os.path.join(ROOT, "tick_cache", symbol, "spec.json")
    spec = json.load(open(spec_p, encoding="utf-8"))
    digits, point = int(spec["digits"]), float(spec["point"])
    return point * (10 if digits in (3, 5) else 1)


def h1_frame(symbol: str):
    """Widest H1 window in the cache, or None - loudly handled by caller."""
    import pandas as pd
    best, best_span = None, -1
    for p in glob.glob(os.path.join(ROOT, "tick_cache", f"{symbol}_H1_*_rates.parquet")):
        m = re.search(r"_H1_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})_", p)
        if not m:
            continue
        span = (int(m.group(2)[:4]) * 12 + int(m.group(2)[5:7])) - \
               (int(m.group(1)[:4]) * 12 + int(m.group(1)[5:7]))
        if span > best_span:
            best, best_span = p, span
    if best is None:
        return None
    try:
        return pd.read_parquet(best, columns=["high", "low"])
    except Exception as e:                                   # noqa: BLE001
        print(f"  {symbol}: H1 повреждён ({str(e)[:60]})")
        return None


def symbol_scales(symbol: str):
    """{atr, tail, cost} in pips, any of them None when the data is absent."""
    try:
        pip = pip_size(symbol)
    except Exception:                                        # noqa: BLE001
        return None
    df = h1_frame(symbol)
    atr = tail = None
    if df is not None and len(df) > TAIL_WINDOW_BARS * 3:
        rng = (df["high"] - df["low"]).astype(float)
        atr = float(rng.median()) / pip
        roll = (df["high"].rolling(TAIL_WINDOW_BARS).max()
                - df["low"].rolling(TAIL_WINDOW_BARS).min()).dropna().astype(float)
        tail = float(roll.quantile(TAIL_Q)) / pip
    cost = None
    try:
        import t120_tiny_tp as t120
        sp, cm, _price, _pip = t120.spread_and_commission(symbol)
        if sp is not None:
            cost = sp + cm
    except Exception as e:                                   # noqa: BLE001
        print(f"  {symbol}: порог издержек не посчитан ({str(e)[:60]})")
    return {"pip": pip, "atr": atr, "tail": tail, "cost": cost}


# ---------------------------------------------------------------- metric

def cv(values):
    """Population std / mean; None when degenerate."""
    vals = [v for v in values if v is not None]
    if len(vals) < MIN_POINTS:
        return None
    m = st.mean(vals)
    return (st.pstdev(vals) / m) if m else None


def aggregate(points):
    """{(symbol, side): median value} from raw (symbol, side, value) rows."""
    bykey = {}
    for sym, side, v in points:
        if v is not None:
            bykey.setdefault((sym, side), []).append(v)
    return {k: st.median(v) for k, v in bykey.items()}


# ---------------------------------------------------------------- main pass

def run(floor: float) -> int:
    camps = wf_campaigns()
    if not camps:
        print("ОТКАЗ СУДИТЬ: ни одной WF-кампании с фолдов >= 8")
        return 2
    print(f"РОСТЕР: {len(camps)} WF-кампаний с фолдов >= 8, "
          f"пол eff {floor}, классификация FINDINGS 24.08")
    rows = []          # (name, symbol, cls, side, fold-champ axis values...)
    strict_flip = 0
    for name, stt in camps:
        champs = fold_champions(stt)
        with_cards = [c for c in champs if c[2]]
        if not with_cards:
            print(f"  {name}: карточек чемпионов нет - ВНЕ суда")
            continue
        cls, eff, money, n_money = classify(stt, champs, floor)
        cls34, _, _, _ = classify(stt, champs, 0.34)
        if cls != cls34:
            strict_flip += 1
        symbol = card_symbol(with_cards[0][2])
        if symbol is None:
            print(f"  {name}: символ из карточки не читается - ВНЕ суда")
            continue
        per_side = {}
        for _fk, _champ, path, _m in with_cards:
            try:
                # cardfile, not open(): fold_champions finds the card through cardfile, so it may be a
                # .json.gz, and json.load(open(gz)) raised into this bare except and dropped every side
                # silently (rv-shared-4 H8, 30.09.2026)
                card = cardfile.read_json(path)
            except Exception:                                # noqa: BLE001
                continue
            active = sides_active(card)
            for side in active:
                try:
                    reach, take, _cap = side_axes(card["config"], symbol, side)
                except Exception as e:                       # noqa: BLE001
                    print(f"  {name} {_fk} {side}: конфиг не собрался "
                          f"({str(e)[:60]})")
                    continue
                per_side.setdefault(side, []).append((reach, take))
        eff_s = f"{eff:.3f}" if eff is not None else "  NA "
        money_s = f"{money:+.0f}" if money is not None else "NA"
        print(f"  {name:<28} {symbol} {cls} eff={eff_s} "
              f"деньги чемпиона={money_s} ({n_money} фолдов) "
              f"стороны={sorted(per_side)}")
        for side, vals in per_side.items():
            rows.append((name, symbol, cls, side,
                         st.median(v[0] for v in vals),
                         st.median(v[1] for v in vals)))
    if strict_flip:
        print(f"  (чувствительность: пол 0.34 перевернул бы класс "
              f"у {strict_flip} кампаний)")

    symbols = sorted({r[1] for r in rows})
    scales = {}
    print("\nМАСШТАБЫ СИМВОЛОВ (пипсы): ATR=медиана H1 range, "
          f"tail=q{int(TAIL_Q * 100)} размаха {TAIL_WINDOW_BARS} баров H1, "
          "cost=спред+комиссия круга")
    for sym in symbols:
        sc = symbol_scales(sym)
        scales[sym] = sc
        if sc is None:
            print(f"  {sym}: НЕТ spec.json - символ вне суда")
            continue
        f = lambda x: f"{x:.3f}" if x is not None else "NA"       # noqa: E731
        print(f"  {sym}: atr={f(sc['atr'])} tail={f(sc['tail'])} "
              f"cost={f(sc['cost'])}")

    def coord_points(cls_want: str, axis: int, scale_key):
        pts = []
        for _name, sym, cls, side, reach, take in rows:
            if cls != cls_want:
                continue
            sc = scales.get(sym)
            v = (reach, take)[axis]
            if scale_key is None:
                pts.append((sym, side, v))
            elif sc and sc.get(scale_key):
                pts.append((sym, side, v / sc[scale_key]))
            else:
                pts.append((sym, side, None))
        return aggregate(pts)

    verdicts = []
    for axis, axis_name, cands in (
            (0, "ГЛУБИНА (reach до капа)",
             [("сырые пипсы", None), ("ATR-контроль", "atr"),
              ("хвостовой ход", "tail")]),
            (1, "ТЕЙК (базовый)",
             [("сырые пипсы", None), ("ATR-контроль", "atr"),
              ("порог издержек", "cost")])):
        print(f"\nОСЬ: {axis_name} - точки (символ, сторона), только XFER")
        cvs = {}
        raw_pts = coord_points("XFER", axis, None)
        for label, key in cands:
            pts = coord_points("XFER", axis, key)
            c = cv(pts.values())
            # Fairness: a candidate is judged against the raw CV on ITS OWN
            # support - a symbol with no scale data must not shrink the raw
            # side of the comparison either (EURUSD has no spec, half the
            # symbols have no tick sidecars for cost).
            raw_support = cv([raw_pts[k] for k in pts if k in raw_pts])
            fx = {k: v for k, v in pts.items() if k[0] != "XAUUSD"}
            c_fx = cv(fx.values())
            cvs[label] = (c, raw_support, c_fx)
            pstr = ", ".join(f"{s}/{d[:1]}={v:.3g}"
                             for (s, d), v in sorted(pts.items()))
            print(f"  {label:<15} CV={'NA' if c is None else f'{c:.3f}'} "
                  f"(сырой на том же носителе "
                  f"{'NA' if raw_support is None else f'{raw_support:.3f}'}; "
                  f"без золота {'NA' if c_fx is None else f'{c_fx:.3f}'})  [{pstr}]")
        verdicts.append((axis_name, cvs))

    # FAIL-vs-XFER separation in the tail coordinate (prediction П3)
    x = coord_points("XFER", 0, "tail")
    fl = coord_points("FAIL", 0, "tail")
    if x and fl:
        mx = st.median(list(x.values()))
        mf = st.median(list(fl.values()))
        print(f"\nП3: reach/хвост - медиана XFER {mx:.3f} против FAIL {mf:.3f} "
              f"({'FAIL ниже' if mf < mx else 'FAIL НЕ ниже - предсказание мимо'})")

    print("\nСВОДКА ПРОТИВ ПРЕДСКАЗАНИЯ (docs/tasks.yaml T-033, до счёта):")
    for axis_name, cvs in verdicts:
        print(f"  {axis_name}:")
        for label, (c, raw_support, c_fx) in cvs.items():
            if label == "сырые пипсы" or c is None or raw_support is None:
                continue
            print(f"    {label}: CV {c:.3f} против сырого на том же носителе "
                  f"{raw_support:.3f} (x{c / raw_support:.2f}); "
                  f"без золота {'NA' if c_fx is None else f'{c_fx:.3f}'}")
    n_pts = len(coord_points("XFER", 0, None))
    if n_pts < MIN_POINTS:
        print(f"ОТКАЗ СУДИТЬ: XFER-точек {n_pts} < {MIN_POINTS}")
        return 2
    return 0


# ---------------------------------------------------------------- self-test

def self_test() -> int:
    # Three synthetic symbols whose geometry is generated AT a constant
    # multiple of the tail scale; ATR deliberately mis-scaled (power law),
    # cost constant. The metric must rank tail < atr < raw on CV, and the
    # aggregation must refuse when points are too few.
    tails = {"AAA": 100.0, "BBB": 300.0, "CCC": 1000.0}
    atrs = {s: t ** 0.7 for s, t in tails.items()}
    rows = []
    for i, (sym, t) in enumerate(tails.items()):
        jitter = 1.0 + 0.05 * (i - 1)
        rows.append((sym, "buy", 5.0 * t * jitter))
    raw = aggregate(rows)
    tail_pts = aggregate([(s, d, v / tails[s]) for s, d, v in rows])
    atr_pts = aggregate([(s, d, v / atrs[s]) for s, d, v in rows])
    cv_raw, cv_tail, cv_atr = (cv(raw.values()), cv(tail_pts.values()),
                               cv(atr_pts.values()))
    assert cv_tail < cv_atr < cv_raw, (cv_raw, cv_atr, cv_tail)
    assert cv_tail < 0.5 * cv_raw
    assert cv([1.0, 2.0]) is None, "меньше MIN_POINTS обязан отказывать"
    assert aggregate([("A", "buy", 1.0), ("A", "buy", 3.0)]) == {("A", "buy"): 2.0}
    print("самопроверка t033_coord_choice: OK (хвост сжимает, ATR-контроль "
          "между, недобор точек - отказ)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--floor", type=float, default=EFF_FLOOR)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    return run(a.floor)


if __name__ == "__main__":
    sys.exit(main())
