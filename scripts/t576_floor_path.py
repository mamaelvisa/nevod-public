#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-576 / E2: THE PATH OF THE FLOOR and the share of the SHOCK (09.10.2026). ZERO engine runs: the saved hourly curves and cycles of the champions are read.

QUESTION. The floor of an era is set by its worst episode. How is it built over time - gradually, or by one episode - and does that episode coincide with a named shock? What is the floor of the window
cut off just BEFORE the biggest episode (the cleanest counterfactual: the path before an event does not depend on it)? How deep do the cycles go in each era?

THE PATH, EXACTLY (no grid, one machine run). In the piggy-bank machine (t268_mutual_aid.withdrawal_machine, mode 'tp') a deposit D moves the equity by exactly D: the balance above the deposit
is withdrawn, so u = balance - deposit does not depend on D, and equity(D, t) = D + u(t) + floating(t). The deposit dies at the first hour with equity < stop-out% x margin / 100. Therefore
the smallest deposit that survives up to the hour t is the RUNNING MAXIMUM  r(t) = max over s <= t of ( stop/100 x margin(s) - (equity0(s) - D0) ),  with equity0 from ONE run at any deposit D0
(the hourly path comes from the machine's own `track`). r(T) is the floor of the window; the check against the bisection floor (t354_short_ladder.piggy_capital) and against the floors of the T-508
table is part of every run.

RULES, written into docs/ERA_STUDY_PLAN.md and docs/tasks.yaml T-576 (predict_1009d, 09.10 00:5x) BEFORE this file and before any number:
 * the list of named shocks: 2008-10 (the month), 2011-09-06, 2015-01-15, 2016-06-24, 2016-10-07, 2020-03 (the month), 2022-09-26, 2023-03 (the month), 2024-08-05; a record of the floor MATCHES a shock when it
   lies within 5 days of the date (or of the month);
 * the biggest EPISODE = the biggest rise of r(t) inside 5 days of the first record of the episode; the floor BEFORE it = r just before it; the share of the shock = (r after - r before) / floor;
 * ties: a difference below 5% of the value.

    python -X utf8 scripts/t576_floor_path.py --report [--no-write] [--pair AUDCAD]   # print; docs/reports/T576_floor_path.txt unless --no-write or --pair
    python -X utf8 scripts/t576_floor_path.py --self-test
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import os
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import era_decomposition as ED                                                               # noqa: E402

OUT_TXT = os.path.join(ROOT, "docs", "reports", "T576_floor_path.txt")
ERAS = ("early", "mid", "ours")
DAY = 86400
EPISODE_DAYS = 5                 # records within this many days of the first record of an episode belong to it
EVENT_PAD_DAYS = 5               # a record matches a named shock within this distance of its date (or of its month)
D0 = 1.0e9                       # the reference deposit of the single machine run (never dies; only the path is read)
CHECK_TOL = 0.005                # the floor of the path against the bisection floor and against the T-508 table: 0.5%
DEEP = (5, 8, 10, 12)            # cycle depths counted per year
TIE = 0.05
# the named shocks, registered before the count: (name, first day, last day)
EVENTS = (("2008-10", "2008-10-01", "2008-10-31"), ("2011-09-06 CHF", "2011-09-06", "2011-09-06"), ("2015-01-15 SNB", "2015-01-15", "2015-01-15"),
          ("2016-06-24 Brexit", "2016-06-24", "2016-06-24"), ("2016-10-07 GBP", "2016-10-07", "2016-10-07"), ("2020-03", "2020-03-01", "2020-03-31"),
          ("2022-09-26 GBP", "2022-09-26", "2022-09-26"), ("2023-03", "2023-03-01", "2023-03-31"), ("2024-08-05 yen", "2024-08-05", "2024-08-05"))
SHOCK_2024 = "2024-08-05 yen"


def _ep(s: str) -> int:
    return int(dt.datetime.strptime(s[:10], "%Y-%m-%d").replace(tzinfo=dt.timezone.utc).timestamp())


def _date(e: float) -> str:
    return dt.datetime.fromtimestamp(e, tz=dt.timezone.utc).strftime("%Y-%m-%d")


def match_event(t0: float, t1: float | None = None) -> str | None:
    """The first named shock whose interval, widened by EVENT_PAD_DAYS, meets [t0, t1] (t1 defaults to t0)."""
    t1 = t0 if t1 is None else t1
    for name, d0, d1 in EVENTS:
        lo, hi = _ep(d0) - EVENT_PAD_DAYS * DAY, _ep(d1) + DAY + EVENT_PAD_DAYS * DAY - 1
        if t0 <= hi and t1 >= lo:
            return name
    return None


def need_path(hours: list, equity: list, stop_pct: float) -> list:
    """[(epoch, need)] for every hour with an open margin: stop/100 x margin - (equity0 - D0). hours: [(epoch, floating, margin)], equity: [(epoch, eq, bal, cash)] of the machine's track."""
    mg = {h[0]: h[2] for h in hours}
    out = []
    for e, eq, _bal, _cash in equity:
        m = mg.get(e, 0.0)
        if m > 0:
            out.append((e, stop_pct / 100.0 * m - (eq - D0)))
    return out


def running_max(path: list) -> list:
    """[(epoch, r)] r(t) = the running maximum of the need path (never below 0: a deposit of nothing survives an empty account)."""
    out, cur = [], 0.0
    for e, v in path:
        cur = max(cur, v)
        out.append((e, cur))
    return out


def records(rm: list) -> list:
    """[(epoch, r_before, r_after)] at every hour where the running maximum rises."""
    out, prev = [], 0.0
    for e, r in rm:
        if r > prev + 1e-9:
            out.append((e, prev, r))
            prev = r
    return out


def episodes(recs: list, days: int = EPISODE_DAYS) -> list:
    """Episodes of the rises: a new one starts when a record lies more than `days` after the FIRST record of the current one. [{start, end, before, after, jump}]."""
    out = []
    for e, b, a in recs:
        if out and e <= out[-1]["start"] + days * DAY:
            out[-1]["end"] = e
            out[-1]["after"] = a
            out[-1]["jump"] = a - out[-1]["before"]
        else:
            out.append({"start": e, "end": e, "before": b, "after": a, "jump": a - b})
    return out


def r_at(rm: list, t: float) -> float:
    """The running maximum at the epoch t (the value of the last hour not after t; 0 before the first)."""
    cur = 0.0
    for e, r in rm:
        if e > t:
            break
        cur = r
    return cur


def depth_stats(cycles: list, years: float) -> dict:
    """Depth of the cycles of the run: per-year counts of cycles reaching DEEP levels, the maximum depth, how many reach it, open cycles."""
    lv = [int(c.get("levels") or 0) for c in cycles]
    mx = max(lv) if lv else 0
    out = {"n": len(lv), "per_year": len(lv) / years if years > 0 else 0.0, "max": mx, "at_max": sum(1 for x in lv if x == mx) if lv else 0,
           "open": sum(1 for c in cycles if not c.get("closed"))}
    for k in DEEP:
        out["ge%d" % k] = sum(1 for x in lv if x >= k) / years if years > 0 else 0.0
    return out


def open_at(cycles: list, t: float) -> dict:
    """Cycles open at the epoch t (opened not after it, closed after it or never): their number, the oldest age in days, the deepest level."""
    n, age, deep = 0, 0.0, 0
    for c in cycles:
        o = _ep_full(c.get("open_time"))
        cl = _ep_full(c.get("close_time")) if c.get("closed") and c.get("close_time") else None
        if o is not None and o <= t and (cl is None or cl > t):
            n += 1
            age = max(age, (t - o) / DAY)
            deep = max(deep, int(c.get("levels") or 0))
    return {"n": n, "age_days": age, "levels": deep}


def _ep_full(s) -> float | None:
    """Epoch of a timestamp like 2010-05-21T09:00:00.692000000 (UTC); None when absent."""
    if not s:
        return None
    return dt.datetime.strptime(str(s)[:19].replace("T", " "), "%Y-%m-%d %H:%M:%S").replace(tzinfo=dt.timezone.utc).timestamp()


def window_cycles(cycles: list, a: int, b: int) -> list:
    """The cycles of the run that were opened inside [a, b); one closed after b (or never) is OPEN at the end of the window (the run may be longer than the common window it is cut to)."""
    out = []
    for c in cycles:
        o = _ep_full(c.get("open_time"))
        if o is None or o < a or o >= b:
            continue
        cl = _ep_full(c.get("close_time")) if c.get("closed") and c.get("close_time") else None
        if cl is not None and cl >= b:
            c = dict(c, closed=False, close_time=None)
        out.append(c)
    return out


def analyse_leg(leg: dict, cycles: list, stop_pct: float, a: int, b: int, machine=None) -> dict:
    """Everything E2 says about one leg on one window. leg: {hours, cycles} cut to [a, b); cycles: cycles_raw of the same run."""
    import t268_mutual_aid as M
    track = []
    (machine or (lambda legs, cap, tr: M.withdrawal_machine(legs, capital=cap, mode="tp", track=tr)))({"X": leg}, D0, track)
    rm = running_max(need_path(leg["hours"], track, stop_pct))
    recs = records(rm)
    floor = rm[-1][1] if rm else 0.0
    years = (b - a) / (365.25 * DAY)
    eps = episodes(recs)
    top = max(eps, key=lambda x: x["jump"]) if eps else None                      # rank:ok - the biggest rise is reported, nothing is selected by it
    t_floor = next((e for e, r in rm if r >= floor - 1e-9), None) if rm else None
    res = {"floor": floor, "years": years, "t_floor": t_floor, "n_episodes": len(eps), "records": len(recs), "hours": len(leg["hours"]), "closed": len(leg["cycles"])}
    res["event_floor"] = match_event(t_floor) if t_floor else None
    if top:
        res.update({"top": top, "event_top": match_event(top["start"], top["end"]), "floor_pre": top["before"], "share_top": top["jump"] / floor if floor > 0 else None,
                    "open_top": open_at(cycles, top["start"])})
    else:
        res.update({"top": None, "event_top": None, "floor_pre": 0.0, "share_top": None, "open_top": {"n": 0, "age_days": 0.0, "levels": 0}})
    res["open_floor"] = open_at(cycles, t_floor) if t_floor else {"n": 0, "age_days": 0.0, "levels": 0}
    res["growth"] = {p: (r_at(rm, a + p * (b - a)) / floor if floor > 0 else None) for p in (0.25, 0.5, 0.75)}
    res["depth"] = depth_stats(cycles, years)
    return res


def clusters_of_dates(epochs: list, days: int = EPISODE_DAYS) -> list:
    """Groups of epochs within `days` of the first of the group (sorted); the largest group first. [(size, first, last)]."""
    out = []
    for e in sorted(epochs):
        if out and e <= out[-1][1] + days * DAY:
            out[-1][0] += 1
            out[-1][2] = e
        else:
            out.append([1, e, e])
    return sorted((tuple(g) for g in out), key=lambda g: (-g[0], g[1]))


def load_legs(sym: str):
    """{era: {leg, cycles, a, b, window, stop}} of the pair on the COMMON windows of T-508 (clean-started common runs, our control card), the way T-508 reads them."""
    import t508_floor_levers as F
    import t268_mutual_aid as M
    docs = F.era_docs(sym, True)
    views = F._era_views(docs, strict=True)
    out = {}
    for era in ERAS:
        d = views.get(era)
        if d is None:
            continue
        a, b = F._ep(d["window"][0]), F._ep(d["window"][1])
        out[era] = {"leg": F._cut(F._leg(d), a, b), "cycles": window_cycles(d.get("cycles_raw") or [], a, b), "a": a, "b": b, "window": d["window"], "stop": M.STOP_OUT_PCT}
    return out


def bisection_floor(leg: dict) -> float:
    import t354_short_ladder as S
    return S.piggy_capital(leg)


def run_pair(sym: str, table_floors: dict | None = None, check_bisection: bool = True) -> dict:
    """{era: analyse_leg + the controls (bisection floor, table floor)} for one pair."""
    out = {}
    for era, v in load_legs(sym).items():
        r = analyse_leg(v["leg"], v["cycles"], v["stop"], v["a"], v["b"])
        r.update({"window": v["window"], "a": v["a"], "b": v["b"]})
        r["bisect"] = bisection_floor(v["leg"]) if check_bisection else None
        r["table"] = (table_floors or {}).get(era)
        out[era] = r
    return out


def _f(v, spec="%.2f", none="-"):
    if v is None:
        return none
    return spec % (round(v, 9) + 0.0)


def _n(v) -> str:
    return "{:,.0f}".format(v).replace(",", " ")


def judge(res: dict) -> dict:
    """predict_1009d against the numbers; each item (verdict, count, of)."""
    syms = sorted(res)
    ours = [s for s in syms if "ours" in res[s]]
    a_match = [s for s in ours if res[s]["ours"]["event_top"]]
    a_2024 = [s for s in ours if res[s]["ours"]["event_top"] == SHOCK_2024]
    b = [s for s in ours if res[s]["ours"]["share_top"] is not None and res[s]["ours"]["share_top"] >= 0.5]
    c = {e: [s for s in syms if e in res[s] and res[s][e]["event_top"]] for e in ("early", "mid")}
    c_n = {e: len([s for s in syms if e in res[s]]) for e in ("early", "mid")}
    d = {}
    for e in ("early", "mid"):
        both = [s for s in syms if e in res[s] and "ours" in res[s] and res[s]["ours"]["floor_pre"] > 0]
        d[e] = ([s for s in both if res[s][e]["floor_pre"] / res[s]["ours"]["floor_pre"] >= 2.0], len(both))
    g = {}
    for e in ("early", "mid"):
        both = [s for s in syms if e in res[s] and "ours" in res[s]]
        g[e] = ([s for s in both if res[s][e]["depth"]["ge8"] > res[s]["ours"]["depth"]["ge8"] * (1 + TIE)], len(both))
    return {"a1": (len(a_match) >= 6, len(a_match), len(ours)), "a2": (len(a_2024) >= 4, len(a_2024), len(ours)), "b": (len(b) >= 5, len(b), len(ours)),
            "c_early": (len(c["early"]) >= 5, len(c["early"]), c_n["early"]), "c_mid": (len(c["mid"]) >= 5, len(c["mid"]), c_n["mid"]),
            "d_early": (len(d["early"][0]) >= 6, len(d["early"][0]), d["early"][1]), "d_mid": (len(d["mid"][0]) >= 6, len(d["mid"][0]), d["mid"][1]),
            "g_early": (len(g["early"][0]) >= 6, len(g["early"][0]), g["early"][1]), "g_mid": (len(g["mid"][0]) >= 6, len(g["mid"][0]), g["mid"][1])}


def render(res: dict, now: str) -> str:
    from provenance import stamp
    syms = sorted(res)
    J = judge(res)
    n_cells = sum(len(res[s]) for s in syms)
    L = ["T-576 / E2: ПУТЬ ПОЛА И ДОЛЯ ПОТРЯСЕНИЯ (scripts/t576_floor_path.py --report, %s)" % now,
         stamp(profile="нет (сохранённые часовые кривые и циклы чемпионов, прогонов движка не было)", units={"ног": len(syms), "ног-эпох": n_cells, "эпох": 3},
               window="2010-05-20..2026-07-15", source="logs/t485_hist/common, logs/t485_hist, run_catalog/T215_ROBO_*, docs/reports/T508_portfolio_duka9.txt"),
         "",
         "ВОПРОС: из чего собран пол каждой эпохи - постепенно или одним эпизодом, совпадает ли главный эпизод с названным потрясением, и каков пол окна, обрезанного ПЕРЕД главным эпизодом.",
         "Путь пола r(t) - наименьший депозит копилки, переживающий окно до часа t; считается точно одним прогоном машины (смещение депозита сдвигает капитал на ту же сумму) как бегущий максимум.",
         "Названные потрясения (записаны до счёта): %s; совпадение - в пределах %d суток." % ("; ".join(e[0] for e in EVENTS), EVENT_PAD_DAYS),
         "",
         "1. КОНТРОЛЬ ПРИБОРА: пол по пути против пола бисекции машины и против таблицы T-508 (допуск %.1f%%)" % (100 * CHECK_TOL),
         "   нога     эпоха  пол по пути  пол бисекции  отличие   пол таблицы T-508  отличие"]
    bad_ctrl = 0
    for s in syms:
        for e in ERAS:
            if e not in res[s]:
                continue
            r = res[s][e]
            d1 = (r["floor"] / r["bisect"] - 1) if r.get("bisect") else None
            d2 = (r["floor"] / r["table"] - 1) if r.get("table") else None
            flag = (d1 is not None and abs(d1) > CHECK_TOL) or (d2 is not None and abs(d2) > CHECK_TOL)
            bad_ctrl += 1 if flag else 0
            L.append("   %-7s  %-5s  %11s  %12s  %7s   %16s  %7s%s" % (s, e, _n(r["floor"]), _n(r["bisect"]) if r.get("bisect") else "-", _f(100 * d1 if d1 is not None else None, "%+.2f%%"),
                                                                       _n(r["table"]) if r.get("table") else "-", _f(100 * d2 if d2 is not None else None, "%+.2f%%"), "  <-- МИМО" if flag else ""))
    L.append("   контроль: расхождений выше допуска %d из %d" % (bad_ctrl, n_cells))
    L += ["", "2. ПОЛ ПО ЭПИЗОДАМ: час, когда пол достиг итога; главный эпизод (рост пола в пределах %d суток от первой записи), пол ДО него, доля потрясения; открытые циклы в начале главного эпизода" % EPISODE_DAYS,
          "   нога     эпоха  лет    пол        итог достигнут  событие итога       главный эпизод     пол до   пол/итог  доля    событие эпизода     открытых циклов  старейший (дн)  глубина"]
    for s in syms:
        for e in ERAS:
            if e not in res[s]:
                continue
            r = res[s][e]
            t = r["top"]
            L.append("   %-7s  %-5s  %4.2f  %9s  %-14s  %-18s  %-17s  %9s  %8s  %6s  %-18s  %15d  %14.0f  %7d" % (
                s, e, r["years"], _n(r["floor"]), _date(r["t_floor"]) if r["t_floor"] else "-", r["event_floor"] or "-",
                ("%s..%s" % (_date(t["start"]), _date(t["end"]))) if t else "-", _n(r["floor_pre"]), _f(r["floor_pre"] / r["floor"] if r["floor"] else None),
                _f(r["share_top"]), r["event_top"] or "-", r["open_top"]["n"], r["open_top"]["age_days"], r["open_top"]["levels"]))
    L += ["", "3. КАК РАСТЁТ ПОЛ: доля итогового пола, набранная к 25%, 50%, 75% окна",
          "   нога     эпоха  25%    50%    75%    эпизодов роста  записей"]
    for s in syms:
        for e in ERAS:
            if e in res[s]:
                g = res[s][e]["growth"]
                L.append("   %-7s  %-5s  %5s  %5s  %5s  %14d  %7d" % (s, e, _f(g[0.25]), _f(g[0.5]), _f(g[0.75]), res[s][e]["n_episodes"], res[s][e]["records"]))
    L += ["", "4. ГЛУБИНА ЦИКЛОВ: циклов в год, доля глубины не мельче 5, 8, 10, 12 колена (в год), наибольшая глубина и сколько циклов её достигли, открытых на конец",
          "   нога     эпоха  циклов  в год    >=5     >=8     >=10    >=12    макс  таких  открытых"]
    for s in syms:
        for e in ERAS:
            if e in res[s]:
                d = res[s][e]["depth"]
                L.append("   %-7s  %-5s  %6d  %6.0f  %6.1f  %6.1f  %6.1f  %6.1f  %4d  %5d  %8d" % (s, e, d["n"], d["per_year"], d["ge5"], d["ge8"], d["ge10"], d["ge12"], d["max"], d["at_max"], d["open"]))
    L += ["", "5. СИНХРОННОСТЬ: даты, когда пол ноги достиг итога; самая большая группа ног в пределах %d суток (общее потрясение) против разбросанных дат (свои висяки)" % EPISODE_DAYS]
    for e in ERAS:
        ts = [res[s][e]["t_floor"] for s in syms if e in res[s] and res[s][e]["t_floor"]]
        cl = clusters_of_dates(ts)
        L.append("   %-5s  ног %d, групп %d, самая большая %d ног (%s..%s); вторая %s" % (e, len(ts), len(cl), cl[0][0] if cl else 0, _date(cl[0][1]) if cl else "-", _date(cl[0][2]) if cl else "-",
                                                                               ("%d ног (%s)" % (cl[1][0], _date(cl[1][1]))) if len(cl) > 1 else "-"))
    L += ["", "6. ЭПОХА ПРОТИВ OURS ПО НОГАМ: пол до главного эпизода (во сколько раз эпоха выше ours) и глубокие циклы (не мельче 8, в год)",
          "   нога     pre early/ours  pre mid/ours   >=8 early  >=8 mid  >=8 ours"]
    for s in syms:
        if "ours" not in res[s]:
            continue
        o = res[s]["ours"]
        row = [_f(res[s][e]["floor_pre"] / o["floor_pre"], "%.1f") if e in res[s] and o["floor_pre"] > 0 else "-" for e in ("early", "mid")]
        L.append("   %-7s  %14s  %12s   %9s  %8s  %8s" % (s, row[0], row[1], _f(res[s]["early"]["depth"]["ge8"], "%.1f") if "early" in res[s] else "-",
                                                        _f(res[s]["mid"]["depth"]["ge8"], "%.1f") if "mid" in res[s] else "-", _f(o["depth"]["ge8"], "%.1f")))
    mark = {True: "СБЫЛОСЬ", False: "ПРОМАХ"}
    L += ["", "7. ПРЕДСКАЗАНИЕ predict_1009d (записано 09.10 до счёта) ПРОТИВ ЧИСЕЛ",
          "   (а1) на ours главный эпизод совпадает с названным потрясением у 6 ног и более: %s (у %d из %d)" % (mark[J["a1"][0]], J["a1"][1], J["a1"][2]),
          "   (а2) из них 2024-08-05 у 4 ног и более: %s (у %d из %d)" % (mark[J["a2"][0]], J["a2"][1], J["a2"][2]),
          "   (б) доля главного эпизода в полу ours не ниже 0.5 у 5 ног и более: %s (у %d из %d)" % (mark[J["b"][0]], J["b"][1], J["b"][2]),
          "   (в) главный эпизод совпадает с потрясением у 5 ног и более: early %s (у %d из %d); mid %s (у %d из %d)" % (
              mark[J["c_early"][0]], J["c_early"][1], J["c_early"][2], mark[J["c_mid"][0]], J["c_mid"][1], J["c_mid"][2]),
          "   (г) пол до главного эпизода не менее чем вдвое выше ours у 6 ног и более: early %s (у %d из %d); mid %s (у %d из %d)" % (
              mark[J["d_early"][0]], J["d_early"][1], J["d_early"][2], mark[J["d_mid"][0]], J["d_mid"][1], J["d_mid"][2]),
          "   (д) глубоких циклов (не мельче 8) в год больше, чем на ours (порог ничьей %.0f%%), у 6 ног и более: early %s (у %d из %d); mid %s (у %d из %d)" % (
              100 * TIE, mark[J["g_early"][0]], J["g_early"][1], J["g_early"][2], mark[J["g_mid"][0]], J["g_mid"][1], J["g_mid"][2]),
          "",
          "ЧИТАТЬ ТАК. Пол набирается рывками: каждая запись - час, когда нужный депозит вырос. Эпизод - рост в пределах %d суток; 'пол до' - пол окна, обрезанного перед самым большим эпизодом (чистый" % EPISODE_DAYS,
          "контрфакт). Доля потрясения = рост за эпизод / итоговый пол. Событие не названо, если рост не лежит в пределах %d суток от названной даты или месяца; список событий неполон (Brexit 2016 входит," % EVENT_PAD_DAYS,
          "но, например, обвал AUD 2013 и фунтовые висяки нет), поэтому 'нет события' - не 'нет потрясения'. Цикл открыт к началу эпизода - это тот самый 'цикл, открытый ДО события' (T-426.2).",
          "ГРАНИЦА КОРПУСА: чемпион одной настройки на ногу и на эпоху, девять ног связаны общими валютами; ленты Dukascopy (early, mid) и Робо (ours) смешаны с эпохой; список событий составлен до счёта и неполон.",
          "ДОЛГ T-576: полы по пути сверены с бисекцией и с таблицей T-508 в каждой клетке выше (строка 'контроль'); пол неотобранных настроек по времени не считается (кривые неотобранных не сохранены)."]
    return "\n".join(L) + "\n"


def run(write: bool = True, only: str | None = None, portfolio_path: str | None = None, out_path: str | None = None, pairs_fn=None):
    """(text, written). Pair-by-pair; a pair that cannot be loaded is named and skipped."""
    with io.open(portfolio_path or ED.SRC_PORTFOLIO, encoding="utf-8") as f:
        eras = ED.parse_portfolio(f.read())
    syms = sorted(eras["ours"]["legs"]) if "ours" in eras else []
    res, skipped = {}, []
    for sym in syms:
        if only and sym != only:
            continue
        table = {e: eras[e]["legs"][sym]["floor"] for e in ERAS if e in eras and sym in eras[e]["legs"]}
        try:
            res[sym] = (pairs_fn or run_pair)(sym, table)
        except Exception as ex:                                       # a pair that fails is named, the rest still count
            skipped.append("%s (%s: %s)" % (sym, type(ex).__name__, str(ex)[:80]))
    if not res:
        return "НЕТ ДАННЫХ: ни одной ноги не загружено (%s)\n" % ", ".join(skipped), False
    text = render(res, dt.datetime.now().strftime("%d.%m.%Y %H:%M"))
    if skipped:
        text += "ПРОПУЩЕНЫ: %s\n" % "; ".join(skipped)
    do_write = write and not only
    if do_write:
        with io.open(out_path or OUT_TXT, "w", encoding="utf-8") as f:
            f.write(text)
    return text, do_write


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--no-write", action="store_true")
    ap.add_argument("--pair")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.report:
        text, written = run(write=not a.no_write, only=a.pair)
        print(text)
        if written:
            print("(записано: %s)" % os.path.relpath(OUT_TXT, ROOT))
        return 0
    ap.print_help()
    return 0


def _synth_leg():
    """A synthetic leg of 60 days (hourly, margin 100 all the time, no cycles): floating 0, -50 for 5 hours on day 10, then on day 40 (2024-08-05) a fall to -100, -250, -400 in steps of 8 hours."""
    t0 = _ep("2024-06-26")
    hours = []
    for i in range(60 * 24):
        if 240 <= i < 245:
            fl = -50.0
        elif 960 <= i < 968:
            fl = -100.0
        elif 968 <= i < 976:
            fl = -250.0
        elif 976 <= i < 984:
            fl = -400.0
        elif 984 <= i < 1000:
            fl = -100.0
        else:
            fl = 0.0
        hours.append((t0 + i * 3600, fl, 100.0))
    return t0, {"hours": hours, "cycles": []}


def _fake(floor, event_top=None, share_top=None, floor_pre=0.0, ge8=0.0, bisect=None, table=None, t_floor=None, top=None):
    """A result of analyse_leg with the fields the report and the judge read."""
    return {"floor": floor, "bisect": bisect, "table": table, "years": 4.0, "t_floor": t_floor, "event_floor": None, "top": top, "event_top": event_top, "floor_pre": floor_pre, "share_top": share_top,
            "open_top": {"n": 2, "age_days": 8.0, "levels": 5}, "open_floor": {"n": 0, "age_days": 0.0, "levels": 0}, "growth": {0.25: 0.5, 0.5: 0.75, 0.75: 1.0}, "n_episodes": 3, "records": 7,
            "depth": {"n": 100, "per_year": 25.0, "ge5": 4.0, "ge8": ge8, "ge10": 1.0, "ge12": 0.5, "max": 12, "at_max": 1, "open": 0}, "window": ["2020-01-01", "2024-01-01"], "a": 0, "b": 1}


def self_test() -> int:
    import contextlib
    import tempfile
    import t268_mutual_aid as M
    n = [0]
    bad = []

    def check(cond, msg):
        n[0] += 1
        if not cond:
            bad.append(msg)

    # events: points and months, widened by 5 days
    check(match_event(_ep("2024-08-05")) == SHOCK_2024 and match_event(_ep("2024-08-10") + 80000) == SHOCK_2024, "match_event: the day itself and 5 days after (to the end of the 5th day) match 2024-08-05")
    check(match_event(_ep("2024-08-11")) is None and match_event(_ep("2024-07-30")) is None and match_event(_ep("2024-07-31")) == SHOCK_2024, "match_event: 6 days after and 6 days before do not match, 5 days before does")
    check(match_event(_ep("2020-03-31")) == "2020-03" and match_event(_ep("2020-04-05") + 80000) == "2020-03" and match_event(_ep("2020-04-07")) is None, "match_event: a month is widened by 5 days at the end too")
    check(match_event(_ep("2020-02-25")) == "2020-03" and match_event(_ep("2020-02-24")) is None, "match_event: and by 5 days at the start")
    check(match_event(_ep("2015-01-10"), _ep("2015-01-12")) == "2015-01-15 SNB" and match_event(_ep("2015-02-05"), _ep("2015-02-09")) is None, "match_event: an interval matches when it meets the widened date")
    check(match_event(_ep("2015-01-05"), _ep("2015-01-12")) == "2015-01-15 SNB", "match_event: an interval that starts before the widened date and ends inside it matches (the end counts)")
    check(match_event(_ep("2019-06-01")) is None, "match_event: a quiet date matches nothing")
    # need path, running maximum, records, episodes, r_at
    nd = need_path([(1, -5.0, 100.0), (2, -9.0, 0.0), (3, -20.0, 100.0)], [(1, D0 - 5.0, 0.0, 0.0), (2, D0 - 9.0, 0.0, 0.0), (3, D0 - 20.0, 0.0, 0.0)], 50.0)
    check(nd == [(1, 55.0), (3, 70.0)], "need_path: stop/100 x margin - (equity - D0); an hour without margin has no need (got %s)" % (nd,))
    nd2 = need_path([(1, -5.0, 100.0)], [(1, D0 - 5.0, 0.0, 0.0), (9, D0 - 50.0, 0.0, 0.0)], 50.0)
    check(nd2 == [(1, 55.0)], "need_path: an equity hour that is not among the hours of the leg has no margin, so no need")
    check(running_max([(1, 5.0), (2, 3.0), (3, 7.0), (4, -1.0)]) == [(1, 5.0), (2, 5.0), (3, 7.0), (4, 7.0)], "running_max: never falls")
    check(running_max([(1, -2.0), (2, 1.0)]) == [(1, 0.0), (2, 1.0)], "running_max: never below zero")
    check(records([(1, 5.0), (2, 5.0), (3, 7.0), (4, 7.0)]) == [(1, 0.0, 5.0), (3, 5.0, 7.0)], "records: only the hours where the maximum rises, with the value before and after")
    check(records([(1, 5.0), (2, 5.0 + 1e-12)]) == [(1, 0.0, 5.0)], "records: a rise below 1e-9 is a float error, not a record")
    eps = episodes([(0, 0.0, 10.0), (2 * DAY, 10.0, 30.0), (6 * DAY, 30.0, 31.0), (20 * DAY, 31.0, 100.0)])
    check(len(eps) == 3 and eps[0] == {"start": 0, "end": 2 * DAY, "before": 0.0, "after": 30.0, "jump": 30.0}, "episodes: records within 5 days of the FIRST one are one episode (jump 30)")
    check(eps[1]["start"] == 6 * DAY and eps[1]["jump"] == 1.0 and eps[2]["before"] == 31.0 and eps[2]["jump"] == 69.0, "episodes: a record at 6 days starts a new episode (not chained), the last one has before 31 and jump 69")
    check(len(episodes([(0, 0.0, 1.0), (5 * DAY, 1.0, 2.0)])) == 1 and len(episodes([(0, 0.0, 1.0), (5 * DAY + 1, 1.0, 2.0)])) == 2, "episodes: exactly 5 days is the same episode, one second more is not")
    check(episodes([]) == [], "episodes: no records, no episodes")
    rm = [(10, 1.0), (20, 5.0), (30, 9.0)]
    check(r_at(rm, 5) == 0.0 and r_at(rm, 10) == 1.0 and r_at(rm, 25) == 5.0 and r_at(rm, 99) == 9.0, "r_at: 0 before the first hour, the last value not after the epoch")
    # dates and clusters
    t = _ep("2024-01-01")
    cl = clusters_of_dates([t + 10 * DAY, t, t + 3 * DAY, t + 9 * DAY, t + DAY, t + 30 * DAY])
    check(cl[0] == (3, t, t + 3 * DAY) and cl[1] == (2, t + 9 * DAY, t + 10 * DAY) and cl[2][0] == 1, "clusters_of_dates: groups of dates within 5 days of the first, the largest group first")
    check([g[0] for g in clusters_of_dates([t, t + 4 * DAY, t + 8 * DAY])] == [2, 1], "clusters_of_dates: not chained (4 days and 8 days from the first make two groups)")
    check([g[0] for g in clusters_of_dates([t, t + 5 * DAY])] == [2] and [g[0] for g in clusters_of_dates([t, t + 5 * DAY + 1])] == [1, 1], "clusters_of_dates: exactly 5 days is one group, one second more is two")
    check(clusters_of_dates([]) == [], "clusters_of_dates: no dates, no groups")
    check(_date(_ep("2024-08-05")) == "2024-08-05" and _ep("2024-08-05") == 1722816000, "_ep and _date: UTC midnight round trip")
    # depth, open cycles
    cyc = [{"levels": x, "closed": True} for x in (1, 1, 2, 5, 8, 8, 10, 12, 12)] + [{"levels": 15, "closed": False}]
    ds = depth_stats(cyc, 2.0)
    check(ds["n"] == 10 and ds["per_year"] == 5.0 and ds["max"] == 15 and ds["at_max"] == 1 and ds["open"] == 1, "depth_stats: count, per year, maximum depth, how many reach it, open cycles")
    check(ds["ge5"] == 3.5 and ds["ge8"] == 3.0 and ds["ge10"] == 2.0 and ds["ge12"] == 1.5, "depth_stats: counts of cycles at or above 5, 8, 10, 12 levels per year (the depth itself counts)")
    check(depth_stats([], 2.0)["max"] == 0 and depth_stats([], 2.0)["at_max"] == 0 and depth_stats(cyc, 0.0)["per_year"] == 0.0, "depth_stats: no cycles and a zero span do not crash")
    tt = _ep("2024-08-05")
    oc = [{"open_time": "2024-08-01T00:00:00.000", "close_time": "2024-08-10T00:00:00.000", "closed": True, "levels": 4},
          {"open_time": "2024-08-05T00:00:00.000", "close_time": None, "closed": False, "levels": 7},
          {"open_time": "2024-08-06T00:00:00.000", "close_time": None, "closed": False, "levels": 9},
          {"open_time": "2024-07-01T00:00:00.000", "close_time": "2024-08-05T00:00:00.000", "closed": True, "levels": 11}]
    o = open_at(oc, tt)
    check(o["n"] == 2 and abs(o["age_days"] - 4.0) < 1e-9 and o["levels"] == 7, "open_at: opened not after the epoch and closed after it or never (one opened at the epoch counts, one closed at it does not)")
    check(open_at([], tt) == {"n": 0, "age_days": 0.0, "levels": 0}, "open_at: no cycles")
    a0, b0 = _ep("2024-01-01"), _ep("2024-02-01")
    wc_edge = window_cycles([{"open_time": "2024-01-01T00:00:00.000", "closed": True, "close_time": "2024-01-03T00:00:00.000"},
                             {"open_time": "2024-01-15T00:00:00.000", "closed": True, "close_time": "2024-02-01T00:00:00.000"}], a0, b0)
    check(len(wc_edge) == 2 and wc_edge[0]["closed"] is True and wc_edge[1]["closed"] is False, "window_cycles: a cycle opened exactly at the start is in; one closed exactly at the end is open at the end")
    wc = window_cycles([{"open_time": "2023-12-31T23:00:00.000", "closed": True, "close_time": "2024-01-02T00:00:00.000"},
                        {"open_time": "2024-01-10T00:00:00.000", "closed": True, "close_time": "2024-01-11T00:00:00.000"},
                        {"open_time": "2024-01-20T00:00:00.000", "closed": True, "close_time": "2024-02-05T00:00:00.000", "levels": 6},
                        {"open_time": "2024-02-01T00:00:00.000", "closed": True, "close_time": "2024-02-02T00:00:00.000"}], a0, b0)
    check(len(wc) == 2 and wc[0]["closed"] is True and wc[1]["closed"] is False and wc[1]["close_time"] is None and wc[1]["levels"] == 6,
          "window_cycles: opened before the window or at its end are out; one closed after the window end is open at the end")
    # the synthetic leg through the REAL machine: the exact path against the bisection and against hand numbers
    t0, leg = _synth_leg()
    a, b = t0, t0 + 60 * DAY
    cyc2 = [{"open_time": _date(t0 + 30 * DAY) + "T00:00:00.000", "close_time": _date(t0 + 40 * DAY) + "T06:00:00.000", "closed": True, "levels": 6}]
    r = analyse_leg(leg, cyc2, M.STOP_OUT_PCT, a, b)
    check(abs(r["floor"] - 450.0) < 1e-6 and abs(bisection_floor(leg) - 450.0) < 0.5, "analyse_leg: the floor of the path is 450 = 50 + 400, and it equals the floor of the machine's own bisection")
    check(r["records"] == 5 and r["n_episodes"] == 3 and r["hours"] == 1440, "analyse_leg: five records (the first hour, day 10, three steps on day 40) in three episodes; 1440 hours")
    check(r["top"] is not None and abs(r["top"]["before"] - 100.0) < 1e-6 and abs(r["top"]["after"] - 450.0) < 1e-6 and abs(r["top"]["jump"] - 350.0) < 1e-6, "analyse_leg: the biggest episode is the fall on day 40: before 100, after 450, jump 350")
    check(abs(r["floor_pre"] - 100.0) < 1e-6 and abs(r["share_top"] - 350.0 / 450.0) < 1e-9, "analyse_leg: the floor before the episode is 100, the share of the shock 350/450")
    check(r["event_top"] == SHOCK_2024 and r["event_floor"] == SHOCK_2024, "analyse_leg: the fall of day 40 is 2024-08-05, a named shock; the floor is reached on the same day")
    check(r["t_floor"] == t0 + 976 * 3600, "analyse_leg: the floor is reached at hour 976 (the first hour at -400)")
    g = r["growth"]
    check(abs(g[0.25] - 100.0 / 450.0) < 1e-9 and abs(g[0.5] - 100.0 / 450.0) < 1e-9 and abs(g[0.75] - 1.0) < 1e-9, "analyse_leg: the floor path at 25%, 50%, 75% of the window (100/450, 100/450, 1)")
    check(r["open_top"]["n"] == 1 and abs(r["open_top"]["age_days"] - 10.0) < 1e-9 and r["open_top"]["levels"] == 6, "analyse_leg: the cycle opened on day 30 is open when the big episode starts (10 days old, 6 levels)")
    check(abs(r["years"] - 60.0 / 365.25) < 1e-9 and r["depth"]["n"] == 1 and r["closed"] == 0, "analyse_leg: years of the window, depth of the given cycles, closed cycles of the leg")
    two = {"hours": [(t0 + i * 3600, -300.0 if 144 <= i < 960 else (-320.0 if 960 <= i < 970 else 0.0), 100.0) for i in range(60 * 24)], "cycles": []}
    r2 = analyse_leg(two, [], M.STOP_OUT_PCT, a, b)
    check(r2["top"] is not None and abs(r2["top"]["jump"] - 300.0) < 1e-6 and abs(r2["floor_pre"] - 50.0) < 1e-6 and abs(r2["floor"] - 370.0) < 1e-6,
          "analyse_leg: the biggest episode is the one with the biggest JUMP (day 6: 50 -> 350), not the one that ends highest (day 40: 350 -> 370)")
    flat = {"hours": [(t0 + i * 3600, 0.0, 0.0) for i in range(48)], "cycles": []}
    rf = analyse_leg(flat, [], M.STOP_OUT_PCT, t0, t0 + 2 * DAY)
    check(rf["floor"] == 0.0 and rf["top"] is None and rf["event_top"] is None and rf["share_top"] is None and rf["growth"][0.5] is None and rf["t_floor"] is None, "analyse_leg: a leg with no margin has no floor, no episode, no shares")
    # a leg WITH cycles: the exact path equals the bisection (the withdrawal of profit above the deposit does not break the shift of the deposit)
    cyc_leg = {"hours": [(t0 + i * 3600, -30.0 if 300 <= i < 320 else (-300.0 if 600 <= i < 610 else 0.0), 100.0) for i in range(1000)],
               "cycles": [(t0 + 100 * 3600, 40.0), (t0 + 200 * 3600, -25.0), (t0 + 400 * 3600, 60.0), (t0 + 500 * 3600, 35.0), (t0 + 700 * 3600, -10.0)]}
    rc = analyse_leg(cyc_leg, [], M.STOP_OUT_PCT, t0, t0 + 1000 * 3600)
    bc = bisection_floor(cyc_leg)
    check(rc["floor"] > 0 and abs(rc["floor"] / bc - 1) < CHECK_TOL, "analyse_leg: with closed cycles (profit withdrawn above the deposit, losses covered later) the exact path floor equals the bisection floor within 0.5%% (%.2f against %.2f)" % (rc["floor"], bc))
    # judge on fake results: nine legs, exact boundaries
    def nine(ours_events, ours_2024, shares, pres_ratio, ge8_ratio, early_events=5, mid_events=5):
        res = {}
        for i in range(9):
            name = "L%d" % i
            ev = (SHOCK_2024 if i < ours_2024 else "2020-03") if i < ours_events else None
            ours = _fake(100.0, event_top=ev, share_top=shares[i], floor_pre=10.0, ge8=20.0)
            early = _fake(500.0, event_top="2015-01-15 SNB" if i < early_events else None, floor_pre=10.0 * pres_ratio[i], ge8=20.0 * ge8_ratio[i])
            mid = _fake(500.0, event_top="2020-03" if i < mid_events else None, floor_pre=10.0 * pres_ratio[i], ge8=20.0 * ge8_ratio[i])
            res["L%d" % i] = {"early": early, "mid": mid, "ours": ours}
        return res
    ok_sh = [0.5] * 5 + [0.49] * 4
    J = judge(nine(6, 4, ok_sh, [2.0] * 6 + [1.9] * 3, [1.06] * 6 + [1.04] * 3))
    check(J["a1"] == (True, 6, 9) and J["a2"] == (True, 4, 9) and J["b"] == (True, 5, 9), "judge (а1, а2, б): exactly 6 matches, 4 of them 2024-08-05, 5 shares at 0.5 - each at its boundary and true")
    check(J["c_early"] == (True, 5, 9) and J["c_mid"] == (True, 5, 9), "judge (в): exactly 5 episodes matching a shock in each old era is enough")
    check(J["d_early"] == (True, 6, 9) and J["d_mid"] == (True, 6, 9), "judge (г): a floor before the episode of exactly twice ours counts (6 legs)")
    check(J["g_early"] == (True, 6, 9) and J["g_mid"] == (True, 6, 9), "judge (д): deep cycles 6% above ours count, 4% above are a tie (6 legs)")
    J2 = judge(nine(5, 3, [0.5] * 4 + [0.49] * 5, [2.0] * 5 + [1.9] * 4, [1.06] * 5 + [1.04] * 4, early_events=4, mid_events=4))
    check(J2["a1"][0] is False and J2["a2"][0] is False and J2["b"][0] is False and J2["c_early"][0] is False and J2["c_mid"][0] is False, "judge: one short of every boundary is false (5 matches, 3 in 2024, 4 shares, 4 episodes)")
    check(J2["d_early"][0] is False and J2["d_mid"][0] is False and J2["g_early"][0] is False and J2["g_mid"][0] is False, "judge: one short of the boundary in (г) and (д) is false (5 legs)")
    ours_only = {"L0": {"ours": _fake(100.0, event_top="2020-03", share_top=0.9, floor_pre=10.0)}}
    Jo = judge(ours_only)
    check(Jo["c_early"] == (False, 0, 0) and Jo["d_early"] == (False, 0, 0) and Jo["a1"] == (False, 1, 1), "judge: a pair with no old era is counted only where it has the data")
    nopre = nine(6, 4, ok_sh, [2.0] * 9, [1.06] * 9)
    nopre["L0"]["ours"]["floor_pre"] = 0.0
    check(judge(nopre)["d_early"][2] == 8, "judge (г): a leg whose floor before the episode on ours is zero is not compared (8 of 9)")
    # render: controls, rows, clusters, verdicts
    fake_res = {"AAA": {"early": _fake(1000.0, event_top="2015-01-15 SNB", share_top=0.4, floor_pre=400.0, ge8=6.0, bisect=1000.0, table=1000.0, t_floor=_ep("2013-08-01"),
                                       top={"start": _ep("2011-04-26"), "end": _ep("2011-04-29"), "before": 400.0, "after": 800.0, "jump": 400.0}),
                        "ours": _fake(250.0, event_top=SHOCK_2024, share_top=0.6, floor_pre=100.0, ge8=3.0, bisect=250.0, table=260.0, t_floor=_ep("2024-08-05"),
                                      top={"start": _ep("2024-08-05"), "end": _ep("2024-08-06"), "before": 100.0, "after": 250.0, "jump": 150.0})},
                "BBB": {"early": _fake(2000.0, floor_pre=1000.0, ge8=6.0, bisect=2000.0, table=2000.0, t_floor=_ep("2013-08-03")),
                        "ours": _fake(300.0, floor_pre=150.0, ge8=3.0, bisect=300.0, table=300.0, t_floor=_ep("2024-08-06"))}}
    text = render(fake_res, "01.01.2026 00:00")
    check(any("ПРОИСХОЖДЕНИЕ:" in h for h in text.split("\n")[:8]), "the provenance stamp is in the first 8 lines (T-279)")
    def row(marker, nth=0):
        hits = [ln.split() for ln in text.split("\n") if marker in ln]
        return hits[nth] if len(hits) > nth else []

    check("контроль: расхождений выше допуска 1 из 4" in text and text.count("<-- МИМО") == 1, "render: the control counts the cells beyond 0.5% (250 against the table 260 is 3.8%): 1 of 4, one flag")
    check(row("2024-08-05..2024-08-06") == ["AAA", "ours", "4.00", "250", "2024-08-05", "-", "2024-08-05..2024-08-06", "100", "0.40", "0.60", "2024-08-05", "yen", "2", "8", "5"],
          "render: the episode row of the ours leg - years, floor, date, episode, floor before, its share of the floor, share of the shock, shock, open cycles, age, depth (got %s)" % (row("2024-08-05..2024-08-06"),))
    check(["AAA", "ours", "0.50", "0.75", "1.00", "3", "7"] in [ln.split() for ln in text.split("\n")], "render: the growth row prints the fractions 0.50 0.75 1.00, the episodes 3 and the records 7")
    check(["AAA", "ours", "100", "25", "4.0", "3.0", "1.0", "0.5", "12", "1", "0"] in [ln.split() for ln in text.split("\n")], "render: the depth row prints cycles, per year, the counts at 5, 8, 10, 12 levels, the maximum, how many reach it, open")
    check(["AAA", "4.0", "-", "6.0", "-", "3.0"] in [ln.split() for ln in text.split("\n")] and ["BBB", "6.7", "-", "6.0", "-", "3.0"] in [ln.split() for ln in text.split("\n")],
          "render: the comparison with ours: floor before the episode early / ours (400/100 = 4.0, 1000/150 = 6.7) and the deep cycles")
    check("самая большая 2 ног (2013-08-01..2013-08-03)" in text and "самая большая 2 ног (2024-08-05..2024-08-06)" in text and "ног 0, групп 0, самая большая 0 ног (-..-)" in text,
          "render: the floor dates of two legs within 5 days make one group in each era; an era without legs prints dashes")
    check("(а1) на ours главный эпизод совпадает с названным потрясением у 6 ног и более: ПРОМАХ (у 1 из 2)" in text, "render: the prediction lines carry their verdict and counts")
    check("ГРАНИЦА КОРПУСА" in text and "ДОЛГ T-576" in text, "the caveat is a border of the corpus or a debt with a task id (caveat rule)")
    check("доход/пол" not in text, "the words of the table lint are not printed outside the helper")
    check(_f(None) == "-" and _f(0.5) == "0.50" and _f(-1e-17, "%+.3f") == "+0.000" and _n(1234567.0) == "1 234 567" and _n(-11160.4) == "-11 160", "_f and _n: a dash for None, no '-0.000', thousands with a plain space")
    # run(): fake loaders, temp files, skipped pairs, only, no data
    with tempfile.TemporaryDirectory() as d:
        pp, op = os.path.join(d, "port.txt"), os.path.join(d, "out.txt")
        with io.open(pp, "w", encoding="utf-8") as f:
            f.write(ED._SAMPLE_PORT)
        seen = []

        def fake_loader(sym, table):
            seen.append((sym, dict(table)))
            if sym == "GBPCAD":
                raise RuntimeError("no common run")
            return fake_res["AAA"]

        t1, w1 = run(write=True, portfolio_path=pp, out_path=op, pairs_fn=fake_loader)
        with io.open(op, encoding="utf-8") as f:
            wrote = f.read()
        check(w1 is True and wrote == t1 and "ПРОПУЩЕНЫ: GBPCAD (RuntimeError: no common run)" in t1, "run(): writes the report, names the pair that could not be loaded")
        check([x[0] for x in seen] == ["AAABBB", "GBPCAD"], "run(): the pairs are loaded in name order")
        check(dict(seen)["AAABBB"] == {"early": 1000, "mid": 1000, "ours": 100}, "run(): the table floors passed to the loader are the floors of the T-508 report by era (1000, 1000, 100)")
        os.remove(op)
        t2, w2 = run(write=True, only="AAABBB", portfolio_path=pp, out_path=op, pairs_fn=fake_loader)
        check(w2 is False and not os.path.exists(op) and "AAABBB" in t2, "run(only=...) prints one pair and never writes the report file")
        t2b, w2b = run(write=False, portfolio_path=pp, out_path=op, pairs_fn=fake_loader)
        check(w2b is False and not os.path.exists(op), "run(write=False) writes nothing")
        t3, w3 = run(write=True, only="NOPE", portfolio_path=pp, out_path=op, pairs_fn=fake_loader)
        check(w3 is False and t3.startswith("НЕТ ДАННЫХ") and not os.path.exists(op), "run(): no pair at all - no table and no file")
    # main()
    saved_run = globals()["run"]
    try:
        buf = io.StringIO()
        calls = []
        with contextlib.redirect_stdout(buf):
            globals()["run"] = lambda write=True, only=None, **kw: (calls.append((write, only)) or "REPORT\n", write and not only)
            rc_a = main(["--report", "--no-write"])
            rc_b = main(["--report"])
            rc_c = main(["--report", "--pair", "AUDCAD"])
        out = buf.getvalue()
        check(rc_a == 0 and rc_b == 0 and rc_c == 0 and calls == [(False, None), (True, None), (True, "AUDCAD")], "main(): --no-write and --pair reach run() as the write flag and the pair")
        check(out.count("(записано:") == 1, "main(): the 'written' line only when a file was written")
    finally:
        globals()["run"] = saved_run
    print("t576_floor_path self-test: %s (%d checks)" % ("OK" if not bad else "FAILED", n[0]))
    for b in bad:
        print("  - %s" % b)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
