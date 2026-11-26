# -*- coding: utf-8 -*-
"""T-535: A TREND OVERLAY AS INSURANCE AGAINST THE GRID'S TAIL - STAGE 1 (monthly series, no engine).

WHY. The grid earns on reversion and pays its tail in trends (short gamma); time-series momentum earns in trends and pays in ranges (long gamma, T-530 dn-06 W5: persistence of 1-12 month returns
across 58 liquid instruments); forum practice pairs a grid with a trend advisor for the same reason. The test is cheap and needs no engine: is the trend sleeve's monthly result HIGH in the
months the grid loses most?

WHAT IT DOES. (1) Daily closes of the nine pairs from the saved H1 bars (D:\\Nevod_tick_cache_duka_hist, the bars every history run built), 2010-05..2022-05. (2) TSMOM per pair: at every month end the
sign of the 12-month log return, sized to a 10% annual volatility from the trailing 60 days, held for the next month: monthly return per unit of notional; the sleeve is the equal-weight mean of the
pairs. No look-ahead: the signal and the size at a month end use closes up to that day only. (3) The grid: the nine champions on ONE account over the T-508 common windows (clean start), the monthly
change of the MARKED equity (closed cycles plus floating). (4) Months: both series exist from 2011-06 (the signal needs a year) to 2014-11 and from 2015-02 to 2022-04. (5) The BLEND: the sleeve scaled
so that its monthly volatility equals mu x the grid's, marked daily, realised at month ends, added to the grid's account curve; the floor is the piggy-bank machine of T-508 on the sum.

    python -X utf8 scripts/t535_trend_overlay.py --report --write docs/reports/T535_trend_overlay.txt
    python -X utf8 scripts/t535_trend_overlay.py --self-test
"""
# table:ok - the rows are monthly series statistics and a blend of two sleeves, not a lever verdict; the floor and income of the blend stand beside the grid's in the same rows
from __future__ import annotations

import argparse
import bisect
import datetime as dt
import glob
import io
import math
import os
import statistics
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

LEGS9 = ("USDJPY", "NZDCHF", "GBPCAD", "EURCAD", "USDCAD", "NZDUSD", "GBPCHF", "AUDCAD", "GBPNZD")
TARGET_VOL = 0.10                      # annual volatility target per pair
VOL_DAYS = 60
LOOKBACK_DAYS = 365                    # the 12-month return
MUS = (1.0, 0.5, 0.25, 0.1)            # the sleeve's monthly volatility as a share of the grid's (1.0 is the prediction's risk parity; the smaller ones are read after the first result)
DAY = 86400


def load_daily(sym: str, loader=None) -> list:
    """[(day_number, close)] sorted: the last H1 close of every UTC day with bars, from every saved H1 bar file of the symbol."""
    if loader is not None:
        return loader(sym)
    import pyarrow.parquet as pq
    import t470_history as H
    best = {}
    for f in glob.glob(os.path.join(H.CACHE, "%s_H1_*_rates.parquet" % sym)):
        t = pq.read_table(f, columns=["time", "close"])
        for tm, cl in zip(t["time"].to_pylist(), t["close"].to_pylist()):
            best[tm] = cl
    days = {}
    for tm in sorted(best):
        days[tm // DAY] = best[tm]
    return sorted(days.items())


def month_of(day: int) -> tuple:
    d = dt.date.fromordinal(dt.date(1970, 1, 1).toordinal() + day)
    return d.year, d.month


def month_ends(daily: list) -> list:
    """Indices of the last trading day of every calendar month in `daily`."""
    out = []
    for i in range(len(daily) - 1):
        if month_of(daily[i][0]) != month_of(daily[i + 1][0]):
            out.append(i)
    return out


def tsmom(daily: list, target: float = TARGET_VOL, vol_days: int = VOL_DAYS, lookback: int = LOOKBACK_DAYS) -> dict:
    """{(year, month): {"ret": monthly return per unit notional, "sign", "size", "daily": [(day, pnl)]}} of ONE pair: at the month end i the sign is the sign of ln(C_i / C_j) with j the last day on or before
    the same day a year ago, the size is target / (annualised stdev of the last `vol_days` daily log returns up to i), the position is held for the NEXT month. The key is the month the return is earned in.
    Everything at month end i uses closes up to i only."""
    days = [d for d, _ in daily]
    cl = [c for _, c in daily]
    ends = month_ends(daily)
    out = {}
    for n in range(len(ends) - 1):
        i, i2 = ends[n], ends[n + 1]
        j = bisect.bisect_right(days, days[i] - lookback) - 1
        if j < 0 or i - vol_days < 1 or days[i] - days[0] < lookback:
            continue
        r12 = math.log(cl[i] / cl[j])
        if r12 == 0.0:
            continue
        rets = [math.log(cl[k] / cl[k - 1]) for k in range(i - vol_days + 1, i + 1)]
        sd = statistics.pstdev(rets) * math.sqrt(252.0)
        if sd <= 0:
            continue
        sign, size = (1.0 if r12 > 0 else -1.0), target / sd
        dly = [(days[k], sign * size * math.log(cl[k] / cl[k - 1])) for k in range(i + 1, i2 + 1)]
        out[month_of(days[i2])] = {"ret": sum(p for _, p in dly), "sign": sign, "size": size, "daily": dly}
    return out


def sleeve(per_pair: dict) -> dict:
    """The equal-weight mean of the pairs' months: {(y, m): {"ret", "daily": [(day, pnl)]}} over the months every pair has."""
    months = None
    for tm in per_pair.values():
        months = set(tm) if months is None else months & set(tm)
    out = {}
    for m in sorted(months or []):
        n = len(per_pair)
        dsum = {}
        for tm in per_pair.values():
            for d, p in tm[m]["daily"]:
                dsum[d] = dsum.get(d, 0.0) + p / n
        out[m] = {"ret": sum(tm[m]["ret"] for tm in per_pair.values()) / n, "daily": sorted(dsum.items())}
    return out


def grid_months(leg: dict, a: int, b: int) -> dict:
    """{(y, m): monthly change of the marked equity} of a leg {hours: [(epoch, floating, margin)], cycles: [(epoch, profit)]} over [a, b): marked equity = closed cycles up to the boundary + the floating of
    the last hour before it; the boundaries are the first day of each month 00:00 UTC; a month needs both of its boundaries inside the window."""
    hours = [h for h in leg["hours"] if a <= h[0] < b]
    cyc = sorted(c for c in leg["cycles"] if a <= c[0] < b)
    ce = [c[0] for c in cyc]
    cum = [0.0]
    for c in cyc:
        cum.append(cum[-1] + c[1])
    he = [h[0] for h in hours]

    def eq(boundary):
        i = bisect.bisect_left(he, boundary) - 1
        if i < 0:
            return None
        k = bisect.bisect_left(ce, boundary)
        return cum[k] + hours[i][1]
    out = {}
    d = dt.datetime.utcfromtimestamp(a).replace(day=1)
    while True:
        nxt = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        e0, e1 = int(d.replace(tzinfo=dt.timezone.utc).timestamp()), int(nxt.replace(tzinfo=dt.timezone.utc).timestamp())
        if e1 > b:
            break
        if e0 >= a:
            x0, x1 = eq(e0), eq(e1)
            if x0 is not None and x1 is not None:
                out[(d.year, d.month)] = x1 - x0
        d = nxt
    return out


def worst_share(grid: dict, sl: dict, share: float = 0.10) -> dict:
    """On the months both series have: the Spearman correlation over all of them and over the WORST `share` of the grid's months, the sleeve's mean return in those months against its mean over all, and n."""
    import rank_signal as RS
    ms = sorted(set(grid) & set(sl))
    g = [grid[m] for m in ms]
    s = [sl[m]["ret"] for m in ms]
    if len(ms) < 10:
        return {"n": len(ms)}
    k = max(3, int(round(share * len(ms))))
    worst = sorted(range(len(ms)), key=lambda i: g[i])[:k]
    return {"n": len(ms), "k": k, "rho_all": RS.spearman(g, s), "rho_worst": RS.spearman([g[i] for i in worst], [s[i] for i in worst]),
            "sleeve_worst_mean": sum(s[i] for i in worst) / k, "sleeve_all_mean": sum(s) / len(s), "grid_worst_mean": sum(g[i] for i in worst) / k, "grid_all_mean": sum(g) / len(g),
            "sleeve_vol": statistics.pstdev(s), "grid_vol": statistics.pstdev(g), "months": [ms[i] for i in worst]}


def sleeve_leg(sl: dict, scale: float, month_keys: list | None = None) -> dict:
    """The sleeve as a leg for the piggy machine: daily floating = the unrealised result since the last month end (scaled to account currency), a 'cycle' at every month end with the realised result;
    margin 0 (a small, optimistic simplification). `scale` = account currency per unit of sleeve return."""
    hours, cycles = [], []
    for m in sorted(sl):
        if month_keys is not None and m not in month_keys:
            continue
        run = 0.0
        for d, p in sl[m]["daily"]:
            run += p * scale
            hours.append((d * DAY, run, 0.0))
        if sl[m]["daily"]:
            last = sl[m]["daily"][-1][0]
            cycles.append(((last + 1) * DAY, run))
            hours.append(((last + 1) * DAY, 0.0, 0.0))
    return {"hours": sorted(hours), "cycles": sorted(cycles)}


def sleeve_leg_retained(sl: dict, scale: float, month_keys: list | None = None) -> dict:
    """The sleeve as an insurance CUSHION: nothing is realised or withdrawn, the account just carries the sleeve's cumulative result (scaled) as one floating column. The grid's own profits still leave
    at every take-profit (the piggy bank); the hedge's gains stay, because they are what pays for the grid's hang. margin 0."""
    hours, cum = [], 0.0
    for m in sorted(sl):
        if month_keys is not None and m not in month_keys:
            continue
        for d, p in sl[m]["daily"]:
            cum += p * scale
            hours.append((d * DAY, cum, 0.0))
    return {"hours": sorted(hours), "cycles": []}


def blend(grid_leg: dict, sl_leg: dict, a: int, b: int) -> dict:
    import t508_floor_levers as T
    sl_cut = T._cut(sl_leg, a, b)
    base = T.measure(T._cut(grid_leg, a, b))
    if not sl_cut["hours"]:
        return {"base": base, "blend": None}
    joint = T._joint_leg([T._cut(grid_leg, a, b), sl_cut])
    return {"base": base, "blend": T.measure(joint)}


def judge(stats: dict, bl: dict) -> list:
    """predict_1003b: stats = worst_share() pooled over the months; bl = {"mid": {"base","blend"}, "early": {...}} at mu = 1."""
    out = []
    t1 = stats.get("sleeve_worst_mean") is not None and stats["sleeve_worst_mean"] > stats["sleeve_all_mean"]
    out.append(("t1 средний месячный результат TSMOM в худшие 10% месяцев сетки выше его среднего по всем", "СБЫЛОСЬ" if t1 else "ПРОМАХ",
                "%+.4f против %+.4f" % (stats.get("sleeve_worst_mean", float("nan")), stats.get("sleeve_all_mean", float("nan")))))
    out.append(("t2 корреляция Спирмена в худшие 10% месяцев сетки ниже -0.15", "СБЫЛОСЬ" if stats.get("rho_worst", 0) < -0.15 else "ПРОМАХ", "%+.2f на %d месяцах" % (stats.get("rho_worst", float("nan")), stats.get("k", 0))))
    out.append(("t3 по всем месяцам корреляция в пределах от -0.30 до +0.10", "СБЫЛОСЬ" if -0.30 <= stats.get("rho_all", 9) <= 0.10 else "ПРОМАХ", "%+.2f на %d месяцах" % (stats.get("rho_all", float("nan")), stats.get("n", 0))))
    mid, early = bl.get("mid"), bl.get("early")
    if mid and mid.get("blend") and early and early.get("blend"):
        dfl = mid["blend"]["floor"] / mid["base"]["floor"] - 1.0
        dinc = early["blend"]["income"] / early["base"]["income"] - 1.0 if early["base"]["income"] else float("nan")
        ok = dfl <= -0.20 and dinc >= -0.25
        out.append(("t4 смесь по паритету риска снижает пол mid не менее чем на 20% ценой не более 25% дохода early", "СБЫЛОСЬ" if ok else "ПРОМАХ", "пол mid %+.0f%% (%.0f -> %.0f), доход early %+.0f%% (%.0f -> %.0f)" % (
            100 * dfl, mid["base"]["floor"], mid["blend"]["floor"], 100 * dinc, early["base"]["income"], early["blend"]["income"])))
        killed = not t1 or dfl > -0.05
        out.append(("УБИВАЕТ: средний результат TSMOM в худшие месяцы не выше среднего по всем, либо пол смеси снижается меньше чем на 5%", "СРАБОТАЛО" if killed else "не сработало", "t1 %s, пол mid %+.0f%%" % ("да" if t1 else "нет", 100 * dfl)))
    else:
        out.append(("t4 смесь по паритету риска снижает пол mid не менее чем на 20% ценой не более 25% дохода early", "НЕ СЧИТАЛОСЬ", "нет смеси"))
        out.append(("УБИВАЕТ: средний результат TSMOM в худшие месяцы не выше среднего по всем, либо пол смеси снижается меньше чем на 5%", "СРАБОТАЛО" if not t1 else "не сработало", "по t1"))
    return out


def report(daily_loader=None, control=None) -> str:
    import t508_floor_levers as T
    if control is None:
        from t532_swap_arm import control_doc as control
    L = ["T-535 ТРЕНД-НАДСТРОЙКА КАК СТРАХОВКА, ЭТАП 1: МЕСЯЧНЫЕ РЯДЫ (scripts/t535_trend_overlay.py --report, %s)" % time.strftime("%Y-%m-%d %H:%M"),
         "ПРОИСХОЖДЕНИЕ: дневные закрытия девяти пар из сохранённых почасовых баров Dukascopy; TSMOM: знак доходности за 12 месяцев на конец месяца, размер на 10%% годовой волатильности по последним 60 дням, держим следующий "
         "месяц, равные веса; сетка: девять чемпионов на одном счёте, общие окна T-508 с чистого счёта, месячное изменение капитала по рынку (закрытые циклы плюс плавающее); месяцы с 2011-06 (сигналу нужен год).", ""]
    per_pair = {}
    for s in LEGS9:
        per_pair[s] = tsmom(load_daily(s, daily_loader))
        L.append("  %-7s месяцев сигнала %d" % (s, len(per_pair[s])))
    sl = sleeve(per_pair)
    L.append("  сумма: месяцев у всех девяти пар %d (%s..%s)" % (len(sl), "%d-%02d" % min(sl), "%d-%02d" % max(sl)))
    L.append("")
    grid, legs, wins = {}, {}, {}
    for era in ("early", "mid"):
        d0, d1 = T.COMMON_ERA[era]
        a, b = T._ep(d0), T._ep(d1)
        docs = {s: control(s, era) for s in LEGS9}
        if any(d is None for d in docs.values()):
            L.append("эпоха %s: нет документов у всех девяти ног" % era)
            continue
        leg = T._joint_leg([T._cut(T._leg(d), a, b) for d in docs.values()])
        legs[era], wins[era] = leg, (a, b)
        gm = grid_months(leg, a, b)
        grid.update({m: v for m, v in gm.items()})
        L.append("эпоха %s: месяцев сетки %d" % (era, len(gm)))
    L.append("")
    pooled = worst_share(grid, sl)
    L.append("СВЯЗЬ МЕСЯЧНЫХ РЯДОВ (сетка в долларах счёта, сумма девяти ног; TSMOM на единицу номинала)")
    for name, ms in (("все месяцы", None), ("early", [m for m in grid if m < (2015, 1)]), ("mid", [m for m in grid if m >= (2015, 1)])):
        gsub = grid if ms is None else {m: grid[m] for m in ms}
        st = worst_share(gsub, sl)
        if st["n"] < 10:
            L.append("  %-10s месяцев %d: мало" % (name, st["n"]))
            continue
        L.append("  %-10s месяцев %3d: Спирмен по всем %+.2f, по худшим %d месяцам сетки %+.2f; средний месяц TSMOM: в худшие %+.4f, по всем %+.4f; сетка: в худшие %+.0f, в среднем %+.0f" % (
            name, st["n"], st["rho_all"], st["k"], st["rho_worst"], st["sleeve_worst_mean"], st["sleeve_all_mean"], st["grid_worst_mean"], st["grid_all_mean"]))
    L.append("  худшие месяцы сетки (все): %s" % ", ".join("%d-%02d" % m for m in sorted(pooled.get("months", []))))
    L.append("")
    L.append("СМЕСЬ: сетка + TSMOM, масштаб листа так, чтобы месячная волатильность листа была mu x волатильность сетки; пол - машина копилки на сумме. ДВА УЧЁТА ЛИСТА: 'копилка' - листовые месяцы реализуются на конце "
             "месяца и прибыль уходит, как у сетки (это учёт ПРЕДСКАЗАНИЯ, записанного до счёта); 'подушка' - прибыль листа остаётся на счёте как запас (добавлено ПОСЛЕ первого результата, в предсказание не входит).")
    bl = {}
    for mu in MUS:
        for era in ("early", "mid"):
            if era not in legs:
                continue
            a, b = wins[era]
            gm = grid_months(legs[era], a, b)
            st = worst_share(gm, sl)
            if st["n"] < 10 or not st["sleeve_vol"]:
                continue
            scale = mu * st["grid_vol"] / st["sleeve_vol"]
            r = blend(legs[era], sleeve_leg(sl, scale, [m for m in gm]), a, b)
            rr = blend(legs[era], sleeve_leg_retained(sl, scale, [m for m in gm]), a, b)
            if mu == 1.0:
                bl[era] = r
            for tag, x in (("копилка (лист реализуется и уходит)", r), ("подушка (лист копится)", rr)):
                if x["blend"]:
                    L.append("  mu=%.2f %-5s %-38s: сетка доход %.0f пол %.0f; смесь доход %.0f (%+.0f%%) пол %.0f (%+.0f%%); масштаб листа %.0f" % (
                        mu, era, tag, x["base"]["income"], x["base"]["floor"], x["blend"]["income"], 100 * (x["blend"]["income"] / x["base"]["income"] - 1.0) if x["base"]["income"] else float("nan"),
                        x["blend"]["floor"], 100 * (x["blend"]["floor"] / x["base"]["floor"] - 1.0), scale))
    L.append("")
    L.append("ПРЕДСКАЗАНИЯ T-535 (predict_1003b, записаны до счёта) ПРОТИВ ЧИСЕЛ:")
    for what, verdict, num in judge(pooled, bl):
        L.append("   (%s) - %s: %s" % (what, verdict, num))
    L.append("ГРАНИЦА КОРПУСА: один ряд из %d месяцев, две эпохи, девять пар с общими валютами; худшие 10%% - это %d месяцев, корреляция на них шумна. Лист без маржи и без издержек (спред и своп на конце месяца для 9 пар x 12 "
             "смен в год малы, но не нулевые). Это ЭТАП 1: смесь на настоящем счёте требует решения о другом продукте." % (pooled.get("n", 0), pooled.get("k", 0)))
    return "\n".join(L) + "\n"


def self_test() -> int:
    # daily series: day numbers from 2000-01-03 on (Mon..Fri only), a steady uptrend with tiny noise: the sleeve is positive after the warm-up year, size = target / vol
    base = (dt.date(2000, 1, 3) - dt.date(1970, 1, 1)).days
    days, price = [], 1.0
    d = 0
    n = 0
    while n < 900:
        dayno = base + d
        if (dt.date(1970, 1, 1) + dt.timedelta(days=dayno)).weekday() < 5:
            price *= math.exp(0.0006 + (0.0004 if n % 2 else -0.0004))
            days.append((dayno, price))
            n += 1
        d += 1
    tm = tsmom(days)
    assert tm and all(v["sign"] == 1.0 for v in tm.values()) and all(v["ret"] > 0 for v in tm.values()), tm
    first = min(tm)
    assert first[0] >= 2001, first                               # the first signal needs a year of closes: no month of the first year is earned
    v = next(iter(tm.values()))
    assert abs(v["ret"] - sum(p for _, p in v["daily"])) < 1e-12
    assert abs(v["size"] - TARGET_VOL / (0.0004 * math.sqrt(252.0))) < 1e-6, v["size"]            # the daily log returns alternate 0.001 and 0.0002: stdev 0.0004, size = target / annualised stdev
    # a falling trend gives sign -1 and a positive result: the sleeve is long gamma both ways
    down = [(dd, 1.0 / p) for dd, p in days]
    td = tsmom(down)
    assert all(v["sign"] == -1.0 and v["ret"] > 0 for v in td.values()), td
    # no look-ahead: change every close AFTER a month end, the sign and the size decided at that month end do not move
    ends = month_ends(days)
    i = ends[14]
    cut = [(dd, p) if k <= i else (dd, p * 3.0) for k, (dd, p) in enumerate(days)]
    t0, t1 = tsmom(days), tsmom(cut)
    key = month_of(days[ends[15]][0])
    assert t0[key]["sign"] == t1[key]["sign"] and abs(t0[key]["size"] - t1[key]["size"]) < 1e-12 and abs(t0[key]["ret"] - t1[key]["ret"]) > 1e-6, (t0[key], t1[key])
    # a REVERSAL is where a trend follower pays: a one-day drop of 25% in the middle of an uptrend, decided on the sign of the month before, is a loss that month
    ik = ends[20] + 3
    crash = [(dd, p if k < ik else p * 0.75) for k, (dd, p) in enumerate(days)]
    tc = tsmom(crash)[month_of(days[ik][0])]
    assert tc["sign"] == 1.0 and tc["ret"] < 0 and tsmom(days)[month_of(days[ik][0])]["ret"] > 0, tc
    # sleeve: the equal-weight mean over the months every pair has
    two = sleeve({"A": tm, "B": td})
    assert set(two) == set(tm) & set(td) and abs(two[first]["ret"] - (tm[first]["ret"] + td[first]["ret"]) / 2) < 1e-12 if first in td else True
    # grid_months: a leg with closed cycles and floating, the change of the marked equity over complete months only
    def ep(y, m, dday=1):
        return int(dt.datetime(y, m, dday, tzinfo=dt.timezone.utc).timestamp())
    hours = [(ep(2020, 1, 1) + 3600 * k, -5.0 if k < 400 else -20.0, 0.0) for k in range(24 * 90)]
    leg = {"hours": hours, "cycles": [(ep(2020, 1, 10), 7.0), (ep(2020, 2, 15), 3.0)]}
    gm = grid_months(leg, ep(2020, 1, 1), ep(2020, 4, 1))
    assert set(gm) == {(2020, 2), (2020, 3)}, gm              # January has no mark at its own start (no hour before Jan 1): it is not a month of the series
    assert abs(gm[(2020, 2)] - ((7.0 + 3.0 + hours[24 * 60 - 1][1]) - (7.0 + hours[24 * 31 - 1][1]))) < 1e-9, gm
    # worst_share: the sleeve high exactly when the grid is low -> negative rho in the worst months, a higher sleeve mean there
    g = {(2015, m): float(m) - 6.5 for m in range(1, 13)}
    g.update({(2016, m): float(m) - 6.5 for m in range(1, 13)})
    s = {m: {"ret": -(g[m]) * 0.01} for m in g}
    ws = worst_share(g, s)
    assert ws["n"] == 24 and ws["rho_all"] < -0.99 and ws["sleeve_worst_mean"] > ws["sleeve_all_mean"] and ws["k"] == 3, ws
    # sleeve_leg: daily floating resets to 0 at the month end, the realised result is a cycle at the next day
    sl_leg = sleeve_leg({(2020, 1): {"daily": [(18262, 1.0), (18263, 2.0)]}}, 10.0)
    assert sl_leg["hours"][0][1] == 10.0 and sl_leg["hours"][1][1] == 30.0 and sl_leg["hours"][-1][1] == 0.0 and sl_leg["cycles"] == [(18264 * DAY, 30.0)], sl_leg
    # the retained sleeve: one floating column of the CUMULATIVE scaled result across months, no cycles
    rl = sleeve_leg_retained({(2020, 1): {"daily": [(18262, 1.0), (18263, -3.0)]}, (2020, 2): {"daily": [(18293, 2.0)]}}, 10.0)
    assert [h[1] for h in rl["hours"]] == [10.0, -20.0, 0.0] and rl["cycles"] == [], rl
    # judge words
    st = {"sleeve_worst_mean": 0.02, "sleeve_all_mean": 0.001, "rho_worst": -0.3, "rho_all": -0.1, "n": 100, "k": 10}
    mid = {"base": {"floor": 100.0, "income": 1.0}, "blend": {"floor": 70.0, "income": 1.0}}
    early = {"base": {"floor": 100.0, "income": 100.0}, "blend": {"floor": 100.0, "income": 90.0}}
    assert [v for _, v, _ in judge(st, {"mid": mid, "early": early})] == ["СБЫЛОСЬ"] * 4 + ["не сработало"]
    bad = dict(st, sleeve_worst_mean=-0.01, rho_worst=0.2, rho_all=0.5)
    assert [v for _, v, _ in judge(bad, {"mid": dict(mid, blend={"floor": 99.0, "income": 1.0}), "early": early})] == ["ПРОМАХ"] * 4 + ["СРАБОТАЛО"]
    print("t535_trend_overlay self-test: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--write", default=None)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.report:
        text = report()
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
