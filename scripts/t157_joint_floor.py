#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-157: portfolio SUBADDITIVITY of the capital floor - the family config
on N symbols, judged on the JOINT floating path instead of N separate ones.

WHY. T-033/T-152 produced ONE config for the whole FX class. That makes the
portfolio question natural: if the JOINT floor of N symbols is materially
smaller than the SUM of their individual floors, that is an edge of CAPITAL
with no new signal whatsoever - the same money carries more legs.

WHAT IT MEASURES. Every leg is the SAME family config
(run_catalog/T033_FAMILY_POOL/family_config.json) on its own symbol over the
family pool's own OOS windows. The pool's stored legs carry no hourly curves
(payload_row does not carry them), so the legs are re-run HERE with curves -
these runs are the only machine time this task spends.

  floor = (|worst floating| + 0.5 x margin peak) x 1.25       (so50, T38)

taken through scripts/wf_floor_oos.floor_block, i.e. the SAME arithmetic the
out-of-sample floor report uses, never a re-typed copy.

  * individual floor of symbol S: its own per-window worst floating / margin
    peak, over the basket's window sample;
  * JOINT floor of basket B: per window, the legs' hourly floating curves are
    aligned BY UTC HOUR (hour_epoch) and summed; the worst hour of the SUM is
    the joint floating minimum and the peak of the summed margin is the joint
    margin peak. Calendar alignment is strict - a basket whose legs do not
    share hours is REFUSED, never silently summed by index.

TRAP T-024, obeyed literally: a floor is a tail statistic OF ITS SAMPLE. The
individual floors that go into the ratio are recomputed on the SAME windows
as the joint one; a symbol's full-sample floor is printed apart and is never
substituted into a ratio.

HONEST LIMIT (same as joint_drawdown.py): the legs ran EACH ON ITS OWN
account. Summing their curves approximates one shared account and is a LOWER
bound on the stress - in a real joint run the margin is shared and one leg's
stop-out drags the others.

    python -X utf8 scripts/t157_joint_floor.py --self-test
    python -X utf8 scripts/t157_joint_floor.py --plan
    python -X utf8 scripts/t157_joint_floor.py --run --workers 2
    python -X utf8 scripts/t157_joint_floor.py --judge
"""
from __future__ import annotations

import argparse
import itertools
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

POOL_DIR = os.path.join(ROOT, "run_catalog", "T033_FAMILY_POOL")
FAMILY_JSON = os.path.join(POOL_DIR, "family_config.json")
POOL_RUNS = os.path.join(POOL_DIR, "runs.json")

OUT_DIR = os.path.join(ROOT, "run_catalog", "T157_JOINT_FLOOR")
STATE = os.path.join(OUT_DIR, "legs.json")
CURVES = os.path.join(OUT_DIR, "curves")

DEPOSIT = 10000.0                      # the family pool's own deposit
DEFAULT_SYMBOLS = ("EURCAD", "GBPUSD", "AUDNZD", "USDCAD")
MIN_OVERLAP = 0.90                     # shared hours / longest leg, per window


# ------------------------------------------------------------------ curves --

class CalendarMismatch(RuntimeError):
    """Legs that do not share a UTC-hour calendar must never be summed."""


def side_sum(hourly_curves: dict) -> dict:
    """{'hour_epoch', 'floating', 'margin'} - both sides added inside the hour.

    Same convention as wf_floor_oos.joint_curve (long+short landing in one
    hour is DEEPER than the true minimum of the pair, so the floor errs to
    the safe side), except the hour stamps are kept: without them there is no
    calendar to align across symbols. Both sides are built off one hour_edges
    array upstream, so a stamp disagreement means the payload is not what this
    instrument thinks it is - refuse rather than guess.
    """
    epochs, out_f, out_m = None, None, None
    for side in ("long", "short"):
        c = (hourly_curves or {}).get(side)
        if not c:
            continue
        he = list(c.get("hour_epoch") or [])
        fm = list(c.get("floating_min") or [])
        mc = list(c.get("margin_close") or [])
        if epochs is None:
            epochs = he
            out_f = [0.0] * len(he)
            out_m = [0.0] * len(he)
        elif he != epochs:
            raise CalendarMismatch("hour_epoch of long and short disagree")
        for i in range(len(epochs)):
            if i < len(fm) and fm[i] is not None:
                out_f[i] += float(fm[i])
            if i < len(mc) and mc[i] is not None:
                out_m[i] += float(mc[i])
    if not epochs:
        return {"hour_epoch": [], "floating": [], "margin": []}
    return {"hour_epoch": epochs, "floating": out_f, "margin": out_m}


def align_hours(curves: list[dict], min_overlap: float = MIN_OVERLAP):
    """Sorted list of UTC hours shared by EVERY leg, or refuse.

    Refusal (CalendarMismatch) is the point of this function: two legs that
    cover different stretches of the quarter would still produce a plausible
    number if summed by index, and that number would be a lie about
    simultaneity.
    """
    if not curves:
        raise CalendarMismatch("no legs to align")
    sets = []
    for c in curves:
        he = c.get("hour_epoch") or []
        if not he:
            raise CalendarMismatch("a leg carries no hourly calendar")
        sets.append(set(he))
    shared = set.intersection(*sets)
    longest = max(len(s) for s in sets)
    if not shared:
        raise CalendarMismatch("legs share no UTC hour at all")
    frac = len(shared) / longest
    if frac < min_overlap:
        raise CalendarMismatch(
            f"legs share only {frac:.1%} of hours, need >= {min_overlap:.0%}")
    return sorted(shared)


def joint_extremes(curves: list[dict], min_overlap: float = MIN_OVERLAP):
    """(worst floating of the SUM, peak of the summed margin, hours used)."""
    worst, peak, n, _solo = shared_extremes(curves, min_overlap)
    return worst, peak, n


def shared_extremes(curves: list[dict], min_overlap: float = MIN_OVERLAP):
    """joint_extremes plus every leg's OWN (worst floating, margin peak) over
    the SAME shared hours.

    dw-06 (rv-drivers-2 E1): the joint floor sees only the hours all legs
    share, so a leg's solo floor must be read on that hour set too. Taken from
    the leg's full curve, a worst hour another leg lacks stayed in the solo
    floor and left the joint one: joint worst 0.0 against solo -1000.0, and
    the subadditivity ratio was partly manufactured by the calendar.
    """
    hours = align_hours(curves, min_overlap)
    idx = [{h: i for i, h in enumerate(c["hour_epoch"])} for c in curves]
    worst, peak = 0.0, 0.0
    solo = [[0.0, 0.0] for _ in curves]
    for h in hours:
        f = m = 0.0
        for k, (c, ix) in enumerate(zip(curves, idx)):
            i = ix[h]
            fi, mi = float(c["floating"][i]), float(c["margin"][i])
            f += fi
            m += mi
            solo[k][0] = min(solo[k][0], fi)
            solo[k][1] = max(solo[k][1], mi)
        worst = min(worst, f)
        peak = max(peak, m)
    return worst, peak, len(hours), [tuple(x) for x in solo]


# -------------------------------------------------------------------- jobs --

def pool_windows(symbols) -> dict:
    """{symbol: [(from, to), ...]} - the family arm's own OOS windows."""
    rows = json.load(open(POOL_RUNS, encoding="utf-8"))
    out: dict = {}
    for r in rows:
        if r.get("kind") != "family" or r.get("error"):
            continue
        s = r.get("symbol")
        if symbols and s not in symbols:
            continue
        out.setdefault(s, set()).add((r["window"][0], r["window"][1]))
    return {s: sorted(w) for s, w in out.items()}


def build_jobs(symbols, require_cache: bool, limit: int = 0):
    """[(symbol, from, to, family cfg, require_cache)]; limit = mini-run."""
    cfg = json.load(open(FAMILY_JSON, encoding="utf-8"))
    jobs = []
    for s, wins in sorted(pool_windows(symbols).items()):
        for w0, w1 in (wins[:limit] if limit else wins):
            jobs.append((s, w0, w1, cfg, require_cache))
    return jobs


def leg_key(symbol: str, w0: str, w1: str, cfg=None) -> str:
    """T-177: отпечаток конфига в ключе. Без него смена семейного рецепта
    не обесценивала ноги, и 136 из 136 молча остались от прежней медианы."""
    from leg_key import leg_key as _lk
    return _lk("L", cfg, symbol, w0, w1)


def curve_path(key: str) -> str:
    return os.path.join(CURVES, key + ".json")


def _one(job):
    from datetime import datetime
    symbol, w0, w1, cfg, require_cache = job
    # T-177: конфиг ОБЯЗАН входить в ключ - без него отпечаток был "nocfg",
    # и резюм оставался слепым к смене семейного рецепта (декоративное
    # вливание, поймано 02.09)
    key = leg_key(symbol, w0, w1, cfg)
    t0 = time.time()
    try:
        from python_bridge.loadtest.supervisor_worker import run_one_trial
        res = run_one_trial(dict(cfg), symbol,
                            datetime.fromisoformat(w0),
                            datetime.fromisoformat(w1),
                            check_stop_out=True, truncate_at_stop_out=True,
                            use_ledger_sweep=True, enable_swap=True,
                            enable_commission=True, delay_min_ms=0,
                            delay_max_ms=0, account_leverage=500,
                            reference_deposit=DEPOSIT,
                            use_interleaved=True,
                            require_cache=require_cache)
        m = res.get("metrics", {}) if isinstance(res, dict) else {}
        # curves live BESIDE metrics, not inside (wf_floor_oos learned this
        # the silent way: the floor simply never got computed)
        curves = (res.get("hourly_curves") or m.get("hourly_curves") or {})
        cs = side_sum(curves)
        os.makedirs(CURVES, exist_ok=True)
        json.dump(cs, open(curve_path(key), "w", encoding="utf-8"))
        return {"key": key, "symbol": symbol, "window": [w0, w1],
                "net_profit": round(float(m.get("net_profit") or 0.0), 2),
                "net_profit_liquidation": round(
                    float(m.get("net_profit_liquidation") or 0.0), 2),
                "trades": m.get("trades"),
                "worst_floating": (round(min(cs["floating"]), 2)
                                   if cs["floating"] else None),
                "margin_peak": (round(max(cs["margin"]), 2)
                                if cs["margin"] else None),
                "curve_hours": len(cs["hour_epoch"]),
                "stopped_out": bool(((res.get("stop_out") or {}).get("outcome")
                                     or {}).get("stopped_out")),
                "seconds": round(time.time() - t0, 1), "error": None}
    except Exception as e:                                    # noqa: BLE001
        return {"key": key, "symbol": symbol, "window": [w0, w1],
                "error": f"{type(e).__name__}: {str(e)[:200]}",
                "seconds": round(time.time() - t0, 1)}


def run(workers: int, symbols, require_cache: bool, limit: int = 0) -> int:
    import concurrent.futures as cf
    os.makedirs(OUT_DIR, exist_ok=True)
    os.makedirs(CURVES, exist_ok=True)
    jobs = build_jobs(symbols, require_cache, limit)
    rows, done = [], set()
    if os.path.exists(STATE):
        rows = [r for r in json.load(open(STATE, encoding="utf-8"))
                if not r.get("error")]
        done = {r["key"] for r in rows
                if os.path.exists(curve_path(r["key"]))}
        rows = [r for r in rows if r["key"] in done]
    todo = [j for j in jobs if leg_key(j[0], j[1], j[2], j[3]) not in done]
    print(f"T-157: семейный конфиг, ног всего {len(jobs)}, готово {len(done)}, "
          f"к счёту {len(todo)}, локально воркеров {workers}")
    # T-177 п.2: причины резюма вслух (старые ключи без отпечатка читаются
    # как «другой рецепт» и пересчитываются - это и есть починка)
    from leg_key import report_resume, stale_by_config
    print(report_resume("T-157 резюм", stale_by_config(
        rows, [leg_key(j[0], j[1], j[2], j[3]) for j in jobs])), flush=True)
    for s in sorted({j[0] for j in todo}):
        n = sum(1 for j in todo if j[0] == s)
        print(f"  {s}: {n} окон")
    if not todo:
        return judge(symbols)
    with cf.ProcessPoolExecutor(max_workers=workers) as ex:
        for i, r in enumerate(ex.map(_one, todo), 1):
            rows.append(r)
            json.dump(rows, open(STATE, "w", encoding="utf-8"),
                      ensure_ascii=False, indent=1)
            if r.get("error"):
                print(f"  [{i}/{len(todo)}] ОШИБКА {r['key']}: {r['error']}",
                      flush=True)
            else:
                print(f"  [{i}/{len(todo)}] {r['key']}: "
                      f"net_liq {r['net_profit_liquidation']:>9,.0f} | "
                      f"плавающая {r['worst_floating'] or 0:>9,.0f} | "
                      f"маржа {r['margin_peak'] or 0:>9,.0f} | "
                      f"часов {r['curve_hours']:>5} | {r['seconds']:.0f} с",
                      flush=True)
    return judge(symbols)


# ------------------------------------------------------------------- judge --

def load_legs(symbols):
    """{(symbol, window): row} + {(symbol, window): summed curve}."""
    if not os.path.exists(STATE):
        return {}, {}
    rows = json.load(open(STATE, encoding="utf-8"))
    legs, curves = {}, {}
    for r in rows:
        if r.get("error") or (symbols and r["symbol"] not in symbols):
            continue
        p = curve_path(r["key"])
        if not os.path.exists(p):
            continue
        k = (r["symbol"], (r["window"][0], r["window"][1]))
        legs[k] = r
        curves[k] = json.load(open(p, encoding="utf-8"))
    return legs, curves


def basket_rows(basket, windows, legs, curves, min_overlap=MIN_OVERLAP):
    """Per-window JOINT rows in the shape floor_block eats.

    The trade count rides along with every row: a basket that buys its
    income with three times the turnover is not the same basket at equal
    income/floor (standing rule, costs scale with turnover).
    """
    out = []
    for w in windows:
        cs = [curves[(s, w)] for s in basket]
        worst, peak, hours, solo = shared_extremes(cs, min_overlap)
        out.append({"window": list(w), "worst_floating": round(worst, 2),
                    "margin_peak": round(peak, 2), "curve_hours": hours,
                    # each leg's extremes on the SAME hours (dw-06, E1)
                    "solo": {s: (round(sf, 2), round(sm, 2))
                             for s, (sf, sm) in zip(basket, solo)},
                    "trades": sum(int(legs[(s, w)].get("trades") or 0)
                                  for s in basket),
                    "net_profit_liquidation": sum(
                        legs[(s, w)]["net_profit_liquidation"]
                        for s in basket)})
    return out


def solo_rows(symbol, windows, legs):
    return [dict(legs[(symbol, w)]) for w in windows]


def sign_stats(rs):
    """(trades, windows with net_liq > 0, worst single window).

    Judged by SIGN over windows and by the WORST window, never by the sum:
    the excursion tail index of this class is about 1.35, so a sum is
    dominated by one window and says nothing about repeatability.
    """
    nl = [float(r.get("net_profit_liquidation") or 0.0) for r in rs]
    trades = sum(int(r.get("trades") or 0) for r in rs)
    return trades, sum(1 for x in nl if x > 0), (min(nl) if nl else 0.0)


def basket_verdict(basket, legs, curves, min_overlap=MIN_OVERLAP):
    """(joint floor, sum of individual floors, income, ratio, windows) or None.

    T-024: the individual floors are rebuilt on the JOINT window sample, so
    the ratio compares two floors of the SAME sample. A symbol's own wider
    floor is a different claim and is never used here.
    """
    from wf_floor_oos import floor_block
    wins = sorted(set.intersection(*[{w for (s, w) in legs if s == sym}
                                     for sym in basket]))
    if not wins:
        return None
    jrows = basket_rows(basket, wins, legs, curves, min_overlap)
    jb = floor_block(jrows)
    if jb is None:
        return None
    j_sum, j_fmin, j_marg, j_floor, j_per, j_est = jb
    solo = {}
    for sym in basket:
        # the solo floor on the joint hour set (dw-06, rv-drivers-2 E1): the
        # stored leg row carries the extremes of the leg's FULL curve
        srows = []
        for r, jr in zip(solo_rows(sym, wins, legs), jrows):
            r["worst_floating"], r["margin_peak"] = jr["solo"][sym]
            srows.append(r)
        sb = floor_block(srows)
        if sb is None:
            return None
        solo[sym] = sb
    sum_floor = sum(v[3] for v in solo.values())
    trades, wins_pos, worst_win = sign_stats(jrows)
    return {"basket": tuple(basket), "windows": wins,
            "joint_floor": j_floor, "joint_fmin": j_fmin,
            "joint_margin": j_marg, "sum_floor": sum_floor,
            "income": j_sum, "per_joint": j_per,
            "per_sum": (j_sum / sum_floor if sum_floor else float("nan")),
            "ratio": (j_floor / sum_floor if sum_floor else float("nan")),
            "trades": trades, "wins_pos": wins_pos, "worst_window": worst_win,
            "worst_over_floor": (worst_win / j_floor if j_floor
                                 else float("nan")),
            "solo": solo, "est": j_est,
            "hours": min(r["curve_hours"] for r in jrows)}


def judge(symbols=(), min_overlap=MIN_OVERLAP) -> int:
    legs, curves = load_legs(symbols)
    if not legs:
        print("ОТКАЗ СУДИТЬ: нет ни одной ноги с кривой - сначала --run")
        return 2
    syms = sorted({s for (s, _w) in legs})
    print(f"\nT-157 ПОРТФЕЛЬНАЯ СУБАДДИТИВНОСТЬ ПОЛА: семейный конфиг, "
          f"символов {len(syms)} ({', '.join(syms)})")
    print(f"ног с кривыми {len(legs)}; депозит {DEPOSIT:,.0f}; "
          f"пол = (|худшая плавающая| + 0.5 * пик маржи) * 1.25, правило so50")

    print("\n-- ОДИНОЧНЫЕ ПОЛА (каждый на своей полной выборке окон) --")
    print(f"{'символ':<9}{'окон':>5}{'сделок':>8}{'сумма net_liq':>15}"
          f"{'окон+':>7}{'худш.окно':>11}{'худшая плав.':>14}"
          f"{'пик маржи':>12}{'ПОЛ':>11}{'доход/пол':>11}")
    from wf_floor_oos import floor_block
    for s in syms:
        wins = sorted(w for (sym, w) in legs if sym == s)
        rs = solo_rows(s, wins, legs)
        b = floor_block(rs)
        if b is None:
            print(f"{s:<9}{len(wins):>5}   КРИВЫХ НЕТ")
            continue
        tot, fmin, marg, fl, per, _e = b
        tr, pos, worst_w = sign_stats(rs)
        print(f"{s:<9}{len(wins):>5}{tr:>8,}{tot:>15,.0f}"
              f"{str(pos) + '/' + str(len(wins)):>7}{worst_w:>11,.0f}"
              f"{fmin:>14,.0f}{marg:>12,.0f}{fl:>11,.0f}{per:>11.2f}")

    results, refused = {}, []
    for n in range(1, len(syms) + 1):
        for b in itertools.combinations(syms, n):
            try:
                v = basket_verdict(b, legs, curves, min_overlap)
            except CalendarMismatch as e:
                refused.append((b, str(e)))
                continue
            if v:
                results[b] = v

    print("\n-- КОРЗИНЫ: совместный пол против суммы одиночных --")
    print("   (одиночные пола пересчитаны на ТЕХ ЖЕ окнах, ловушка Т-024)")
    print(f"{'корзина':<34}{'N':>2}{'окон':>5}{'сделок':>8}{'доход':>10}"
          f"{'окон+':>7}{'худш.окно':>11}{'совм.ПОЛ':>11}"
          f"{'сумма ПОЛ':>11}{'отношение':>11}{'доход/совм':>11}")
    for b in sorted(results, key=lambda x: (len(x), x)):
        v = results[b]
        pos = f"{v['wins_pos']}/{len(v['windows'])}"
        print(f"{'+'.join(b):<34}{len(b):>2}{len(v['windows']):>5}"
              f"{v['trades']:>8,}{v['income']:>10,.0f}{pos:>7}"
              f"{v['worst_window']:>11,.0f}{v['joint_floor']:>11,.0f}"
              f"{v['sum_floor']:>11,.0f}{v['ratio']:>11.3f}"
              f"{v['per_joint']:>11.2f}")

    print("\n-- КРИВАЯ СУБАДДИТИВНОСТИ: отношение совместный/сумма как ф-ция N --")
    print(f"{'N':>2}{'корзин':>8}{'сделок сред.':>14}{'отношение сред.':>17}"
          f"{'мин':>9}{'макс':>9}{'доход/совм сред.':>19}{'макс':>9}"
          f"{'окон+ сред.':>13}{'худш.окно/пол':>15}")
    by_n = {}
    for b, v in results.items():
        by_n.setdefault(len(b), []).append(v)
    for n in sorted(by_n):
        vs = by_n[n]
        rr = [v["ratio"] for v in vs]
        pp = [v["per_joint"] for v in vs]
        tt = [v["trades"] for v in vs]
        ww = [v["wins_pos"] / len(v["windows"]) for v in vs]
        qq = [v["worst_over_floor"] for v in vs]
        print(f"{n:>2}{len(vs):>8}{sum(tt) / len(tt):>14,.0f}"
              f"{sum(rr) / len(rr):>17.3f}{min(rr):>9.3f}"
              f"{max(rr):>9.3f}{sum(pp) / len(pp):>19.2f}{max(pp):>9.2f}"
              f"{sum(ww) / len(ww):>13.2f}{sum(qq) / len(qq):>15.3f}")

    # rank:ok - порядок строк таблицы нарушителей, вывод модуля от него не зависит
    pairs = sorted(by_n.get(2, []), key=lambda v: -v["ratio"])
    if pairs:
        print("\n-- ПАРЫ-НАРУШИТЕЛИ (отношение ближе к 1 = хуже делятся) --")
        for v in pairs:
            print(f"  {'+'.join(v['basket']):<20} отношение {v['ratio']:.3f}"
                  f"   совм.пол {v['joint_floor']:>9,.0f} против суммы "
                  f"{v['sum_floor']:>9,.0f}   сделок {v['trades']:>6,}"
                  f"   окон+ {v['wins_pos']}/{len(v['windows'])}")

    print("\n-- ВЕРДИКТ ЧИСЛОМ --")
    if by_n:
        best_n = max(by_n, key=lambda n: sum(v["per_joint"] for v in by_n[n])
                     / len(by_n[n]))
        avg = {n: sum(v["per_joint"] for v in by_n[n]) / len(by_n[n])
               for n in by_n}
        print("  доход на доллар СОВМЕСТНОГО пола, среднее по сочетаниям: "
              + ", ".join(f"N={n} -> {avg[n]:.2f}" for n in sorted(avg)))
        print(f"  МАКСИМУМ среднего при N = {best_n} ({avg[best_n]:.2f} "
              f"дохода на доллар совместного пола)")

        # the mean over combinations answers "a basket of size N picked at
        # random"; nobody picks at random, so the median (robust to the one
        # wrecker leg) and the BEST attainable basket of each size are printed
        # beside it - three readings, and they need not agree
        def _median(xs):
            xs = sorted(xs)
            k = len(xs)
            return (xs[k // 2] if k % 2 else (xs[k // 2 - 1] + xs[k // 2]) / 2)

        med = {n: _median([v["per_joint"] for v in by_n[n]]) for n in by_n}
        print("  медиана дохода на доллар совместного пола: "
              + ", ".join(f"N={n} -> {med[n]:.2f}" for n in sorted(med)))
        print(f"{'N':>4}{'лучшая корзина':>32}{'сделок':>9}{'окон+':>7}"
              f"{'худш.окно':>11}{'совм.ПОЛ':>11}{'доход/совм':>11}")
        for n in sorted(by_n):
            v = max(by_n[n], key=lambda x: x["per_joint"])
            print(f"{n:>4}{'+'.join(v['basket']):>32}{v['trades']:>9,}"
                  f"{v['wins_pos']:>5}/{len(v['windows']):<2}"
                  f"{v['worst_window']:>11,.0f}{v['joint_floor']:>11,.0f}"
                  f"{v['per_joint']:>11.2f}")
        # sign and worst window, NOT the sum: with a tail index near 1.35 an
        # income sum is one window's opinion, so the verdict is cross-checked
        # against how OFTEN a basket is green and how deep its worst window is
        share = {n: sum(v["wins_pos"] / len(v["windows"]) for v in by_n[n])
                 / len(by_n[n]) for n in by_n}
        worstq = {n: sum(v["worst_over_floor"] for v in by_n[n]) / len(by_n[n])
                  for n in by_n}
        print("  доля ПОЛОЖИТЕЛЬНЫХ окон, среднее по сочетаниям: "
              + ", ".join(f"N={n} -> {share[n]:.2f}" for n in sorted(share)))
        print("  худшее окно в долях совместного пола: "
              + ", ".join(f"N={n} -> {worstq[n]:.3f}" for n in sorted(worstq)))
        best_sign = max(share, key=lambda n: share[n])
        print(f"  МАКСИМУМ доли зелёных окон при N = {best_sign} "
              f"({share[best_sign]:.2f}); мельче всего худшее окно при N = "
              f"{max(worstq, key=lambda n: worstq[n])}")
        best = max(results.values(), key=lambda v: v["per_joint"])
        print(f"  ЛУЧШАЯ КОНКРЕТНАЯ корзина: {'+'.join(best['basket'])} -> "
              f"{best['per_joint']:.2f} на доллар (пол {best['joint_floor']:,.0f}, "
              f"доход {best['income']:+,.0f}, сделок {best['trades']:,}, "
              f"окон+ {best['wins_pos']}/{len(best['windows'])}, "
              f"худшее окно {best['worst_window']:+,.0f})")
        full = tuple(syms)
        if full in results:
            v = results[full]
            print(f"  ВЫБОРКА совместного пола (Т-024): {v['est'].sample_text()}")
            print(f"  полная корзина N={len(syms)}: отношение {v['ratio']:.3f}, "
                  f"экономия капитала {v['sum_floor'] - v['joint_floor']:,.0f} "
                  f"из {v['sum_floor']:,.0f}")
    if refused:
        print(f"\nОТКАЗАНО ПО КАЛЕНДАРЮ: корзин {len(refused)}")
        for b, why in refused[:10]:
            print(f"  {'+'.join(b)}: {why}")

    print("\nОГОВОРКИ, читать вместе с числами:")
    print("  * ноги считались КАЖДАЯ НА СВОЁМ счёте; сумма кривых - лишь")
    print("    приближение одного общего счёта. В настоящем совместном прогоне")
    print("    маржа общая и стоп-аут одной ноги задевает остальные, то есть")
    print("    реальность в стрессе ХУЖЕ этой оценки, а не лучше.")
    print("  * оговорка Т38 в силе: худшая точка ОДНОГО реализованного пути")
    print("    недооценивает хвост. Это оценка снизу, не гарантия.")
    print("  * обе стороны часа складываются внутри часа (как в floor_ab и")
    print("    wf_floor_oos) - глубже истинного минимума, в безопасную сторону.")
    return 0


# --------------------------------------------------------------- self-test --

def self_test() -> int:
    # 1. side_sum: two sides land in the same hour and add up
    hc = {"long": {"hour_epoch": [0, 3600, 7200],
                   "floating_min": [-100.0, -20.0, 0.0],
                   "margin_close": [200.0, 100.0, 0.0]},
          "short": {"hour_epoch": [0, 3600, 7200],
                    "floating_min": [0.0, -30.0, 0.0],
                    "margin_close": [0.0, 0.0, 0.0]}}
    cs = side_sum(hc)
    assert cs["floating"] == [-100.0, -50.0, 0.0], cs
    assert cs["margin"] == [200.0, 100.0, 0.0], cs

    # a stamp disagreement between sides is a refusal, never a guess
    bad = {"long": hc["long"],
           "short": dict(hc["short"], hour_epoch=[0, 3600, 10800])}
    try:
        side_sum(bad)
        raise AssertionError("несовпадение календарей сторон обязано отказать")
    except CalendarMismatch:
        pass

    # 2. JOINT floor of two curves computed BY HAND
    #    A: floating [-100, -50, 0], margin [200, 100, 0]
    #    B: floating [   0, -80, -30], margin [  0,  60, 40]
    #    sums:       [-100, -130, -30], margin [200, 160, 40]
    #    joint fmin = -130, joint margin peak = 200
    #    joint floor = (130 + 0.5 * 200) * 1.25 = 287.5
    #    solo A = (100 + 0.5 * 200) * 1.25 = 250.0
    #    solo B = ( 80 + 0.5 *  60) * 1.25 = 137.5   -> sum 387.5
    #    ratio  = 287.5 / 387.5 = 0.741935...
    A = {"hour_epoch": [0, 3600, 7200], "floating": [-100.0, -50.0, 0.0],
         "margin": [200.0, 100.0, 0.0]}
    B = {"hour_epoch": [0, 3600, 7200], "floating": [0.0, -80.0, -30.0],
         "margin": [0.0, 60.0, 40.0]}
    worst, peak, hours = joint_extremes([A, B])
    assert (worst, peak, hours) == (-130.0, 200.0, 3), (worst, peak, hours)

    legs = {("A", ("w0", "w1")): {"symbol": "A", "window": ["w0", "w1"],
                                  "net_profit_liquidation": 400.0,
                                  "trades": 30,
                                  "worst_floating": -100.0,
                                  "margin_peak": 200.0},
            ("B", ("w0", "w1")): {"symbol": "B", "window": ["w0", "w1"],
                                  "net_profit_liquidation": 100.0,
                                  "trades": 12,
                                  "worst_floating": -80.0,
                                  "margin_peak": 60.0}}
    curves = {("A", ("w0", "w1")): A, ("B", ("w0", "w1")): B}
    v = basket_verdict(("A", "B"), legs, curves)
    assert abs(v["joint_floor"] - 287.5) < 1e-9, v["joint_floor"]
    assert abs(v["sum_floor"] - 387.5) < 1e-9, v["sum_floor"]
    assert abs(v["ratio"] - 287.5 / 387.5) < 1e-9, v["ratio"]
    assert abs(v["income"] - 500.0) < 1e-9, v["income"]
    assert abs(v["per_joint"] - 500.0 / 287.5) < 1e-9, v["per_joint"]

    # 2b. the trade count is carried through the basket, not lost on the way
    #     (standing rule: every result table shows turnover), and the sign /
    #     worst-window statistics are the ones the verdict is judged on
    assert v["trades"] == 42, v["trades"]
    assert v["wins_pos"] == 1 and len(v["windows"]) == 1, v
    assert abs(v["worst_window"] - 500.0) < 1e-9, v["worst_window"]
    tr, pos, worst_w = sign_stats([{"net_profit_liquidation": -5.0,
                                    "trades": 3},
                                   {"net_profit_liquidation": 7.0,
                                    "trades": 4}])
    assert (tr, pos, worst_w) == (7, 1, -5.0), (tr, pos, worst_w)
    # a row with no trades key must count as zero, never crash the table
    assert sign_stats([{"net_profit_liquidation": 1.0}]) == (0, 1, 1.0)

    # 3. calendars that do not match across SYMBOLS: refusal, not a number
    C = {"hour_epoch": [100000, 103600], "floating": [-10.0, -5.0],
         "margin": [7.0, 3.0]}
    try:
        joint_extremes([A, C])
        raise AssertionError("непересекающиеся календари обязаны отказать")
    except CalendarMismatch:
        pass
    # partial overlap under the threshold is ALSO a refusal
    D = {"hour_epoch": [7200, 10800, 14400, 18000],
         "floating": [-1.0, -1.0, -1.0, -1.0], "margin": [1.0, 1.0, 1.0, 1.0]}
    try:
        joint_extremes([A, D])
        raise AssertionError("перекрытие 25 процентов обязано отказать")
    except CalendarMismatch:
        pass
    assert joint_extremes([A, D], min_overlap=0.2)[2] == 1

    # 4. subadditivity is bounded: the joint floor can never exceed the sum
    #    when every leg's own worst hour is inside the shared calendar
    assert v["ratio"] <= 1.0

    print("самопроверка t157_joint_floor: OK (сложение сторон в часе, "
          "совместный пол двух синтетических кривых 287.5 против суммы "
          "одиночных 387.5, отношение 0.742; сделки корзины 30+12 = 42; "
          "несовпадение календарей - и полное, и частичное - отказ)")
    return 0


def plan(symbols) -> int:
    jobs = build_jobs(symbols, False, 0)
    by = {}
    for s, w0, w1, _c, _rc in jobs:
        by.setdefault(s, []).append((w0, w1))
    print(f"T-157 план: ног {len(jobs)} по {len(by)} символам "
          f"(семейный конфиг, депозит {DEPOSIT:,.0f})")
    for s in sorted(by):
        ws = sorted(by[s])
        print(f"  {s}: окон {len(ws)}, {ws[0][0]}..{ws[-1][1]}")
    common = (sorted(set.intersection(*[set(v) for v in by.values()]))
              if by else [])
    print(f"  окон, общих для ВСЕХ символов: {len(common)}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--judge", action="store_true")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--symbols", nargs="*", default=list(DEFAULT_SYMBOLS))
    ap.add_argument("--windows", type=int, default=0,
                    help="ограничить числом окон на символ (мини-прогон)")
    ap.add_argument("--require-cache", action="store_true")
    ap.add_argument("--min-overlap", type=float, default=MIN_OVERLAP)
    a = ap.parse_args()
    symbols = tuple(a.symbols) if a.symbols else ()
    if a.self_test:
        return self_test()
    if a.plan:
        return plan(symbols)
    if a.judge:
        return judge(symbols, a.min_overlap)
    if a.run:
        return run(a.workers, symbols, a.require_cache, a.windows)
    ap.error("нужен --run, --judge, --plan или --self-test")


if __name__ == "__main__":
    sys.exit(main())
