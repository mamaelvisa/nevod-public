# -*- coding: utf-8 -*-
"""T-346: how far does the capital floor move when the ACCRUED CARRY of the
still-open baskets is put into the equity curve.

WHAT IS MISSING IN THE ENGINE. tick_core._accrued_open_costs(t) (accrued swap
plus the entry commissions of the orders that are still open) is already read
by the margin gate and by the EA guards - python_bridge/engine/portfolio.py
:565/:736 and tick_core.py:3732/:3879/:3916 - but NOT by the curve the stop-out
and the CAPITAL FLOOR are judged on: stop_out._realized_balance_curve gives the
balance of CLOSED cycles only and equity.equity_metrics_streaming adds a purely
PRICE floating on top of it (floating_segments: contract * (price*lots - wsum)).
So while a basket hangs, the modelled equity is off by the whole accrued carry.

WHAT THIS INSTRUMENT DOES. It does not re-run anything: it reconstructs the
hourly equity curve from a saved card and adds the missing term, so the OLD and
the NEW floor are a paired pair measured on one and the same grid.

    accrued lot-seconds of the open basket at hour h
        = k * integral of that side's margin over [basket open .. h]
    k   = (sum of lot_seconds over that side's CLOSED cycles)
          / (integral of that side's margin over those same cycles)

k is the card's own lots-per-dollar-of-margin, so nothing is assumed about the
price level. The estimator is checkable against an EXACT number - an OPEN cycle
snapshot carries the lot_seconds the hanging basket really had at the last tick
(tick_core.py:2019) - and `--validate` does exactly that comparison.

Accrued swap  = lot-days * spec.swap_<side> * spec.tick_value. tick_value is
USD per point per lot, i.e. point_size * the USD-marked contract size, which is
the same product costs.swap_usd multiplies by. Rollover weights (Thursday 00:00
counts 3x, no Sat/Sun) sum to 7 per 7 calendar days, so lot-days is the right
unit for a hold of more than a week and is wrong for a hold of a day or two.

Accrued entry commission is EXACT, no calibration: margin_curve holds
sum(lot*open_price)*contract/leverage, and the entry commission of the same
orders is sum(lot*contract*open_price)*pct/100 = margin * leverage * pct/100.

    python -X utf8 scripts/t346_carry_shift.py --champions
    python -X utf8 scripts/t346_carry_shift.py --card <path> --symbol AUDCAD
    python -X utf8 scripts/t346_carry_shift.py --pair run_catalog/T351_PARTIAL_GBPCHF --symbol GBPCHF
    python -X utf8 scripts/t346_carry_shift.py --validate --pair run_catalog/T351_PARTIAL_GBPCHF --symbol GBPCHF
    python -X utf8 scripts/t346_carry_shift.py --self-test

table:ok - this prints a DIAGNOSTIC of one quantity (the floor before and after
the correction), not an income/floor verdict; the verdict table of a re-run
stays verdict_table.py's job.
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402

SIDES = {"long": 1, "short": -1}
LEGS = ("AUDCAD", "EURCHF", "EURGBP", "GBPCHF", "NZDUSD")


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def load_spec(symbol: str) -> dict:
    with io.open(os.path.join(ROOT, "tick_cache", symbol, "spec.json"),
                 encoding="utf-8") as fh:
        return json.load(fh)


def ffill(values) -> np.ndarray:
    """Hourly series with weekend holes forward-filled. A hole is NOT zero: a
    hanging basket keeps its floating and its margin over the weekend."""
    a = np.array([np.nan if v is None else float(v) for v in values],
                 dtype=np.float64)
    if a.size == 0 or np.isnan(a).all():
        return np.zeros(a.size)
    idx = np.where(~np.isnan(a), np.arange(a.size), 0)
    np.maximum.accumulate(idx, out=idx)
    out = a[idx]
    out[np.isnan(out)] = 0.0
    return out


def payload_of(doc: dict) -> dict | None:
    """The run payload of either card shape: a catalog document
    (test_runs[0]) or a study row ({"payload": ...})."""
    if "payload" in doc:
        return doc["payload"]
    runs = doc.get("test_runs") or []
    return runs[0] if runs else None


def _flag(flags, name, default):
    return float(flags[flags.index(name) + 1]) if name in (flags or []) else default


def run_flags(doc: dict, payload: dict) -> tuple:
    """(leverage, deposit) from whichever place the card kept worker_flags."""
    flags = doc.get("worker_flags") or payload.get("worker_flags") or []
    dep = payload.get("deposit")
    if dep is None:
        dep = _flag(flags, "--reference-deposit", 10000.0)
    return _flag(flags, "--account-leverage", 500.0), float(dep)


# --------------------------------------------------------------------------
# the measure
# --------------------------------------------------------------------------

def carry_shift(payload: dict, spec: dict, leverage: float, deposit: float) -> dict:
    """Old and new floor of ONE run, plus the accrued-carry series."""
    hc = payload.get("hourly_curves") or {}
    if "long" not in hc or "short" not in hc:
        raise ValueError("карточка без почасовых кривых обеих сторон")
    tick_value = float(spec["tick_value"])
    pct = float(spec["commission_percent_of_notional"])
    swap_pts = {"long": float(spec["swap_long"]), "short": float(spec["swap_short"])}

    hours = np.array(hc["long"]["hour_epoch"], dtype=np.int64)
    n = hours.size
    fmin = {s: ffill(hc[s]["floating_min"]) for s in SIDES}
    fmax = {s: ffill(hc[s]["floating_max"]) for s in SIDES}
    marg = {s: ffill(hc[s]["margin_close"]) for s in SIDES}

    def hidx(t) -> int:
        stamp = np.datetime64(t).astype("datetime64[s]").astype("int64")
        return int(np.searchsorted(hours, stamp, side="right") - 1)

    cycles = payload.get("cycles") or []
    closed = [c for c in cycles if c.get("closed")]

    balance = np.full(n, deposit)
    if closed:
        step = np.zeros(n + 2)
        for c in closed:
            np.add.at(step, np.clip(hidx(c["close_time"]) + 1, 0, n), float(c["profit"]))
        balance = deposit + np.cumsum(step[:n])

    acc = np.zeros(n)
    acc_swap = np.zeros(n)
    k_of = {}
    for side, direction in SIDES.items():
        lot_s = marg_s = 0.0
        for c in closed:
            if c["direction"] != direction or c.get("lot_seconds") is None:
                continue
            i0, i1 = max(hidx(c["open_time"]), 0), hidx(c["close_time"])
            if i1 < i0:
                continue
            lot_s += float(c["lot_seconds"])
            marg_s += float(marg[side][i0:i1 + 1].sum()) * 3600.0
        k = lot_s / marg_s if marg_s > 0 else 0.0
        k_of[side] = k
        cum = np.concatenate([[0.0], np.cumsum(marg[side])]) * 3600.0
        for c in cycles:
            if c["direction"] != direction:
                continue
            i0 = max(hidx(c["open_time"]), 0)
            i1 = (n - 1) if not c.get("closed") else hidx(c["close_time"])
            i1 = min(max(i1, i0), n - 1)
            seg = np.arange(i0, i1 + 1)
            acc_swap[seg] += (k * (cum[seg + 1] - cum[i0]) / 86400.0
                              * swap_pts[side] * tick_value)
        acc += -marg[side] * leverage * pct / 100.0
    acc += acc_swap

    eq_low = balance + fmin["long"] + fmin["short"]
    eq_high = np.maximum(balance + fmax["long"] + fmax["short"], eq_low)
    dd_old = np.maximum.accumulate(eq_high) - eq_low
    dd_new = np.maximum.accumulate(eq_high + acc) - (eq_low + acc)
    i_old, i_new = int(np.argmax(dd_old)), int(np.argmax(dd_new))

    margin_sum = marg["long"] + marg["short"]
    peak = float(margin_sum.max()) if n else 0.0
    fl = fmin["long"] + fmin["short"]
    base_old = abs(min(0.0, float(fl.min()) if n else 0.0)) + 0.5 * peak
    base_new = abs(min(0.0, float((fl + acc).min()) if n else 0.0)) + 0.5 * peak

    def iso(i):
        return str(np.datetime64(int(hours[i]), "s"))

    # a study row keeps the metrics under "metrics"; a catalog card's
    # test_runs[0] IS the metrics dict (see catalog/store.py)
    metrics = payload.get("metrics") or payload
    return {
        "hours": hours, "acc": acc, "k": k_of,
        "dd_old": float(dd_old[i_old]), "dd_old_at": iso(i_old),
        "dd_new": float(dd_new[i_new]), "dd_new_at": iso(i_new),
        "shift_pct": (float(dd_new[i_new]) - float(dd_old[i_old]))
                     / float(dd_old[i_old]) * 100.0 if dd_old[i_old] > 0 else 0.0,
        "acc_at_old_trough": float(acc[i_old]),
        "acc_min": float(acc.min()), "acc_max": float(acc.max()),
        "cf_floor_old": base_old * 1.25, "cf_floor_new": base_new * 1.25,
        "cf_shift_pct": (base_new - base_old) / base_old * 100.0 if base_old > 0 else 0.0,
        "margin_peak": peak,
        "card_dd": float(metrics.get("equity_max_drawdown") or 0.0),
        "card_npl": float(metrics.get("net_profit_liquidation") or 0.0),
        "trades": metrics.get("trades"),
    }


def validate(payload: dict, spec: dict) -> list:
    """[(side, exact lot-days, modelled lot-days, error %)] for every side that
    ends the window with an OPEN basket: the snapshot's own lot_seconds is the
    exact answer the estimator has to reproduce."""
    hc = payload.get("hourly_curves") or {}
    if "long" not in hc:
        return []
    hours = np.array(hc["long"]["hour_epoch"], dtype=np.int64)
    n = hours.size
    marg = {s: ffill(hc[s]["margin_close"]) for s in SIDES}

    def hidx(t):
        stamp = np.datetime64(t).astype("datetime64[s]").astype("int64")
        return int(np.searchsorted(hours, stamp, side="right") - 1)

    cycles = payload.get("cycles") or []
    out = []
    for side, direction in SIDES.items():
        closed = [c for c in cycles if c["direction"] == direction and c.get("closed")
                  and c.get("lot_seconds") is not None]
        opened = [c for c in cycles if c["direction"] == direction and not c.get("closed")
                  and c.get("lot_seconds")]
        if not closed or not opened:
            continue
        lot_s = marg_s = 0.0
        for c in closed:
            i0, i1 = max(hidx(c["open_time"]), 0), hidx(c["close_time"])
            if i1 < i0:
                continue
            lot_s += float(c["lot_seconds"])
            marg_s += float(marg[side][i0:i1 + 1].sum()) * 3600.0
        if marg_s <= 0:
            continue
        c = opened[0]
        i0 = max(hidx(c["open_time"]), 0)
        model = (lot_s / marg_s) * float(marg[side][i0:n].sum()) * 3600.0
        exact = float(c["lot_seconds"])
        out.append((side, exact / 86400.0, model / 86400.0,
                    (model - exact) / exact * 100.0))
    return out


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

_HEAD = ("символ/рука            пол СЕЙЧАС   пол С ПЕРЕНОСОМ    сдвиг    "
         "перенос в худший час   сделок")


def _line(name, r):
    return ("%-22s %11.0f %14.0f  %+7.2f%%  %13.0f        %6s"
            % (name[:22], r["dd_old"], r["dd_new"], r["shift_pct"],
               r["acc_at_old_trough"], r["trades"]))


def cmd_champions() -> int:
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    from champions import champion_card
    print(_HEAD)
    for sym in LEGS:
        doc = cardfile.read_json(champion_card(sym))
        pl = payload_of(doc)
        lev, dep = run_flags(doc, pl)
        r = carry_shift(pl, load_spec(sym), lev, dep)
        print(_line(sym, r))
        print("      %s: пол по capital_floor %.0f -> %.0f (%+.2f%%), "
              "перенос в окне от %.0f до %+.0f"
              % (sym, r["cf_floor_old"], r["cf_floor_new"], r["cf_shift_pct"],
                 r["acc_min"], r["acc_max"]))
    return 0


def cmd_card(path: str, symbol: str) -> int:
    doc = cardfile.read_json(path)
    pl = payload_of(doc)
    lev, dep = run_flags(doc, pl)
    r = carry_shift(pl, load_spec(symbol), lev, dep)
    print(_HEAD)
    print(_line(os.path.basename(path), r))
    return 0


def cmd_pair(catalog: str, symbol: str) -> int:
    """Control against every arm of one catalog: is the correction COMMON MODE?"""
    spec = load_spec(symbol)
    rows = {}
    for p in cardfile.card_paths(catalog):            # T-525 (dw-12 D-F7): the blind glob of *.json saw no compressed card
        key = cardfile.stem(p)
        try:
            doc = cardfile.read_json(p)
            pl = payload_of(doc)
            if not pl:
                continue
            lev, dep = run_flags(doc, pl)
            rows[key] = carry_shift(pl, spec, lev, dep)
        except (OSError, ValueError, KeyError):
            continue
    if "control" not in rows:
        print("ОТКАЗ: в %s нет control.json - сравнивать не с чем" % catalog)
        return 2
    ctl = rows["control"]
    print("контроль: пол %.0f -> %.0f (%+.2f%%)"
          % (ctl["dd_old"], ctl["dd_new"], ctl["shift_pct"]))
    print("рука                        пол СЕЙЧАС   с переносом    своё     "
          "сверх контроля   знак вердикта")
    diffs, flips = [], 0
    table = []
    for key, r in rows.items():
        if key == "control":
            continue
        own = r["shift_pct"]
        extra = own - ctl["shift_pct"]
        before = r["card_npl"] / r["dd_old"] - ctl["card_npl"] / ctl["dd_old"]
        after = r["card_npl"] / r["dd_new"] - ctl["card_npl"] / ctl["dd_new"]
        flip = (before > 0) != (after > 0)
        flips += flip
        diffs.append(extra)
        table.append((abs(extra), key, r, own, extra, flip))
    # rank:ok - порядок только для показа: печатаем ВСЕ руки, отбора нет
    table.sort(reverse=True)
    for _, key, r, own, extra, flip in table:
        print("%-26s %11.0f %13.0f  %+7.2f%%  %+12.2f пп   %s"
              % (key[:26], r["dd_old"], r["dd_new"], own, extra,
                 "ПЕРЕВЕРНУЛСЯ" if flip else "сохранён"))
    a = np.array(diffs)
    print("\nпар %d; сверх контроля: медиана %+.2f пп, p10 %+.2f, p90 %+.2f, "
          "минимум %+.2f, максимум %+.2f" % (a.size, np.median(a),
          np.percentile(a, 10), np.percentile(a, 90), a.min(), a.max()))
    print("|сверх контроля| > 5 пп у %d рук из %d; знак вердикта перевернулся у %d"
          % (int((np.abs(a) > 5).sum()), a.size, flips))
    return 0


def cmd_validate(paths, symbol: str) -> int:
    spec = load_spec(symbol)
    errs = []
    for p in paths:
        try:
            pl = payload_of(cardfile.read_json(p))
        except (OSError, ValueError):
            continue
        if not pl:
            continue
        for side, exact, model, err in validate(pl, spec):
            errs.append(err)
            print("%-34s %-6s точно %9.2f лот-суток  модель %9.2f  ошибка %+7.1f%%"
                  % (os.path.basename(p)[:34], side, exact, model, err))
    if not errs:
        print("нечего сверять: ни одной карточки с ОТКРЫТОЙ корзиной на конце окна")
        return 1
    a = np.array(errs)
    print("\nсверок %d; ошибка: медиана %+.1f%%, |ошибка| медиана %.1f%%, "
          "от %+.1f%% до %+.1f%%"
          % (a.size, np.median(a), np.median(np.abs(a)), a.min(), a.max()))
    return 0


# --------------------------------------------------------------------------
# self-test
# --------------------------------------------------------------------------

def _synthetic():
    """One closed basket (hours 0..240) then one basket that stays OPEN from
    hour 300 to the end, both at a flat margin of 100. Everything is chosen so
    the answer is arithmetic, not a fixture: k = 433800 / (241*100*3600) =
    0.005 lots per dollar of margin, the open segment integrates to 420*100
    dollar-hours, so 0.005 * 420*100*3600 / 86400 = 8.75 lot-days."""
    n = 720
    t0 = np.datetime64("2025-01-06T00:00:00", "s").astype("int64")
    hours = [int(t0 + 3600 * i) for i in range(n)]
    marg = [0.0] * n
    for i in range(0, 241):
        marg[i] = 100.0
    for i in range(300, n):
        marg[i] = 100.0
    # the drawdown episode lasts 100 hours and is underwater the whole time
    # (min == max), so the running peak sits BEFORE it and the correction is
    # not cancelled inside one hour the way a one-hour needle would cancel it
    fmin = [0.0] * n
    fmax = [0.0] * n
    for i in range(620, n):
        fmin[i] = fmax[i] = -300.0
    zero = [0.0] * n
    payload = {
        "metrics": {"equity_max_drawdown": 0.0, "net_profit_liquidation": 0.0,
                    "trades": 1},
        "hourly_curves": {
            "long": {"hour_epoch": hours, "floating_min": fmin,
                     "floating_max": fmax, "floating_close": fmax,
                     "margin_close": marg},
            "short": {"hour_epoch": hours, "floating_min": zero,
                      "floating_max": zero, "floating_close": zero,
                      "margin_close": zero},
        },
        "cycles": [
            {"direction": 1, "levels": 1, "closed": True,
             "open_time": str(np.datetime64(int(hours[0]), "s")),
             "close_time": str(np.datetime64(int(hours[240]), "s")),
             "lifetime_hours": 240.0, "profit": 0.0, "lot_seconds": 433800.0},
            {"direction": 1, "levels": 1, "closed": False,
             "open_time": str(np.datetime64(int(hours[300]), "s")),
             "close_time": None, "lifetime_hours": 419.0,
             "profit": -300.0, "lot_seconds": 756000.0},
        ],
    }
    spec = {"tick_value": 1.0, "commission_percent_of_notional": 0.001,
            "swap_long": -10.0, "swap_short": 2.85}
    return payload, spec


def self_test() -> int:
    payload, spec = _synthetic()
    r = carry_shift(payload, spec, leverage=500.0, deposit=10000.0)

    # 1. the scene is material - without this the rest could pass on a scene
    #    where nothing accrues at all (the T-346 unit test's own lesson)
    assert r["acc_min"] < -50.0, "сцена бессодержательна: перенос %.2f" % r["acc_min"]

    # 2. the estimator reproduces the EXACT lot-days of the open snapshot
    v = validate(payload, spec)
    assert len(v) == 1, "ожидалась одна открытая сторона, получено %d" % len(v)
    side, exact, model, err = v[0]
    assert abs(exact - 8.75) < 1e-6, "эталон сцены не 8.75 лот-суток, а %.4f" % exact
    assert abs(err) < 0.5, "модель разошлась с эталоном на %.2f%%" % err

    # 3. accrued at the last hour = swap 8.75 * (-10) * 1.0 minus the entry
    #    commission 100 * 500 * 0.001/100
    want = 8.75 * -10.0 * 1.0 - 100.0 * 500.0 * 0.001 / 100.0
    got = float(r["acc"][-1])
    assert abs(got - want) < 0.05, "перенос на конце %.3f, ожидалось %.3f" % (got, want)

    # 4. a hanging basket that PAYS carry makes the floor DEEPER, by about the
    #    accrued amount - the whole point of the defect
    assert r["dd_new"] > r["dd_old"], "пол не вырос: %.2f -> %.2f" % (r["dd_old"], r["dd_new"])
    grew = r["dd_new"] - r["dd_old"]
    assert 80.0 < grew < 95.0, "пол вырос на %.2f, ожидалось ~88" % grew

    # 5. and the SIGN follows the swap sign: a side that EARNS carry makes the
    #    same floor shallower. This is the half the T-346 brief did not have.
    spec_plus = dict(spec, swap_long=+10.0)
    r2 = carry_shift(payload, spec_plus, leverage=500.0, deposit=10000.0)
    assert r2["dd_new"] < r2["dd_old"], (
        "при ПОЛОЖИТЕЛЬНОМ свопе пол обязан стать мельче: %.2f -> %.2f"
        % (r2["dd_old"], r2["dd_new"]))

    print("[t346_carry_shift] self-test OK: %.2f лот-суток, перенос %.2f, "
          "пол %.2f -> %.2f (+%.2f), при свопе в плюс %.2f -> %.2f"
          % (exact, got, r["dd_old"], r["dd_new"], grew, r2["dd_old"], r2["dd_new"]))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--champions", action="store_true",
                    help="пять ног рабочего пула по их действующим чемпионам")
    ap.add_argument("--card", default="", help="путь к одной карточке")
    ap.add_argument("--pair", default="", help="каталог с control.json и руками")
    ap.add_argument("--symbol", default="", help="символ карточки/каталога")
    ap.add_argument("--validate", action="store_true",
                    help="сверить оценку с точным lot_seconds открытого снимка")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.champions:
        return cmd_champions()
    if a.validate:
        if not a.symbol:
            print("ОТКАЗ: --validate требует --symbol")
            return 2
        paths = ([a.card] if a.card
                 else cardfile.card_paths(a.pair))
        return cmd_validate(paths, a.symbol)
    if a.pair:
        if not a.symbol:
            print("ОТКАЗ: --pair требует --symbol")
            return 2
        return cmd_pair(a.pair, a.symbol)
    if a.card:
        if not a.symbol:
            print("ОТКАЗ: --card требует --symbol")
            return 2
        return cmd_card(a.card, a.symbol)
    ap.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
