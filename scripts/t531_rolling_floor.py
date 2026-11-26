# -*- coding: utf-8 -*-
"""T-531: THE FLOOR AND THE YEARLY RATIO OF THE NINE CHAMPIONS OVER ROLLING CLEAN-START WINDOWS OF THE LONG HISTORY - THE HONEST DENOMINATOR.

WHY. The long-history floors of T-508 (early 162 388, mid 262 607) are ONE clean-start window each; the windows skip 2008-2010 and the seven weeks around the SNB day (2014-12-01..2015-01-20), and
moving the start by a few weeks moves a crisis capital 1.02-4.5 times (T-470.4). The 0.8-1.0 target therefore has no honest denominator. Here every leg's champion runs from a CLEAN account over
windows of 4.1 years (our own tape's length) started every six months, wherever a SIGNED Dukascopy window covers the whole run (plus the 21-day tail); the report is the DISTRIBUTION of the floor and
of the yearly ratio per leg and, where windows line up, per portfolio of legs on one account (piggy bank, T-508 machinery).

WHAT IT DOES. plan: starts on the 20th of Jan and Jul 2008..2018 (and the T-508 early start 2010-05-20), a cell exists only when the smallest suitable covering window is signed and starts at least 19
days before the run (the pre-roll every T-508 window had). run: one fresh process per cell (a 4-year run peaks at ~12-20 GB), `--workers` at a time, a new one only when the machine has the memory,
resumable; documents live in logs/t485_hist/roll (a side directory nobody globs as history). report: per leg and per portfolio, with the numerator, the denominator and the trades beside every row,
the events (Lehman 2008-10, the euro crisis 2011-08, the SNB day 2015-01, covid 2020-03) marked, and predict_1002h judged.

    python -X utf8 scripts/t531_rolling_floor.py --plan
    python -X utf8 scripts/t531_rolling_floor.py --mini                    # USDJPY, 8 cells, 2 workers; judged (a start shift moves the floor; the 2015-01-20 cell equals the cut of the long run)
    python -X utf8 scripts/t531_rolling_floor.py --run --workers 2         # every planned cell that has no document yet
    python -X utf8 scripts/t531_rolling_floor.py --report --write docs/reports/T531_rolling_floor.txt
    python -X utf8 scripts/t531_rolling_floor.py --self-test
"""
# table:ok - the rows are a distribution of floors and ratios over start dates, not a lever verdict; the numerator, the denominator and the trades stand in every row
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import io
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

LEGS9 = ("USDJPY", "NZDCHF", "GBPCAD", "EURCAD", "USDCAD", "NZDUSD", "GBPCHF", "AUDCAD", "GBPNZD")
WINDOW_DAYS = 1497                    # 4.1 years, the length of our own tape's window (2022-06-01..2026-07-15 is 4.12)
TAIL_DAYS = 21                        # the grace tail of every history run (t470_history.GRACE_DAYS)
PREROLL_DAYS = 19                     # every T-508 window started 19 days after its signed window did (2010-05-01 -> 2010-05-20, 2015-01-01 -> 2015-01-20)
EXTRA_STARTS = ("2010-05-20",)        # the early start of T-508, so the first cell of every pair is comparable with the published early window
SUB = "roll"
LOGDIR = os.path.join(ROOT, "logs", "t531")
RESERVE_MB = 6000.0
NEED_MB = 20000.0
EVENTS = (("2008-10 Lehman", "2008-10-15"), ("2011-08 евро-кризис", "2011-08-15"), ("2015-01 SNB", "2015-01-15"), ("2020-03 ковид", "2020-03-15"))
BAR = 0.8                             # the operator's target (yearly income over the floor)
LOW = 0.25


def grid() -> list:
    """The start dates: the 20th of January and July from 2008 to 2018, plus the T-508 early start."""
    out = ["%d-%02d-20" % (y, m) for y in range(2008, 2019) for m in (1, 7)] + list(EXTRA_STARTS)
    return sorted(set(out))


def window_of(d0: str) -> str:
    return (dt.date.fromisoformat(d0) + dt.timedelta(days=WINDOW_DAYS)).isoformat()


def covered(sym: str, d0: str, d1: str) -> tuple:
    """(ok, why): the smallest suitable covering tick window of [d0, d1 + tail] is signed (verified, or with no holes) and starts at least PREROLL_DAYS before d0. The same finder the run itself uses
    (tick_cache._find_covering_window, which prefers a signed window), asked WITHOUT side effects: a window that would need signing is not planned (that is a network job, T-531 phase 2)."""
    import t470_history as H
    from python_bridge import tick_cache
    lo = dt.datetime.combine(dt.date.fromisoformat(d0), dt.time())
    hi = dt.datetime.combine(dt.date.fromisoformat(d1) + dt.timedelta(days=TAIL_DAYS), dt.time())
    path = tick_cache._find_covering_window(sym, lo, hi, H.CACHE)
    if path is None:
        return False, "покрывающего окна нет"
    try:
        with io.open(path + ".quality.json", encoding="utf-8") as f:
            q = json.load(f)
    except (OSError, ValueError):
        return False, "у окна нет отчёта о качестве"
    if not (q.get("verified") or not (q.get("gaps") or [])):
        return False, "покрывающее окно %s..%s не подписано" % (str(q.get("date_from"))[:10], str(q.get("date_to"))[:10])
    if dt.date.fromisoformat(str(q["date_from"])[:10]) > dt.date.fromisoformat(d0) - dt.timedelta(days=PREROLL_DAYS):
        return False, "окно %s начинается позже, чем за %d дней до старта" % (str(q["date_from"])[:10], PREROLL_DAYS)
    return True, "%s..%s" % (str(q["date_from"])[:10], str(q["date_to"])[:10])


def plan(syms=LEGS9, cover=covered) -> dict:
    """{sym: [(d0, d1)]} of the cells whose run fits a signed window, and {sym: [(d0, why)]} of the starts that do not."""
    cells, skipped = {}, {}
    for s in syms:
        cells[s], skipped[s] = [], []
        for d0 in grid():
            d1 = window_of(d0)
            ok, why = cover(s, d0, d1)
            (cells[s] if ok else skipped[s]).append((d0, d1) if ok else (d0, why))
    return {"cells": cells, "skipped": skipped}


def doc_path(sym: str, d0: str, d1: str) -> str:
    import t485_reserve as R
    return R.hist_path(sym, d0, d1, sub=SUB)


def load_doc(sym: str, d0: str, d1: str) -> dict | None:
    p = doc_path(sym, d0, d1)
    if not os.path.exists(p):
        return None
    try:
        with gzip.open(p, "rt", encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError, EOFError):
        return None
    return doc if doc.get("sides") and doc.get("leg", {}).get("hours") else None


def numbers(doc: dict, window: tuple | None = None) -> dict:
    """income (liquidation), the piggy floor, the trades and the yearly ratio of one document on its own window (or on `window`: a long run cut at the short run's dates)."""
    import t508_floor_levers as T
    d0, d1 = window or tuple(doc["window"])
    a, b = T._ep(d0), T._ep(d1)
    m = T.measure(T._cut(T._leg(doc), a, b))
    years = (b - a) / T._YEAR
    return {"income": m["income"], "floor": m["floor"], "trades": m["trades"], "years": years,
            "yearly": (m["income"] / years) / m["floor"] if m["floor"] > 0 else None}


def one(sym: str, d0: str, d1: str, log=print) -> str:
    import t485_reserve as R
    path = doc_path(sym, d0, d1)
    if R.resume(path, R.doc_identity(sym), log=log):
        log("[T-531] %s %s..%s уже посчитано" % (sym, d0, d1))
        return path
    return R.run_history(sym, d0, d1, log=log, sub=SUB)


def _mem_ok(need_mb: float) -> bool:
    import psutil
    return psutil.virtual_memory().available / 2 ** 20 >= need_mb + RESERVE_MB


def run_all(cells: dict, workers: int = 2, loader=load_doc, popen=subprocess.Popen, mem_ok=None, log=print, sleep=time.sleep, poll: float = 15.0, max_wait: float = 8 * 3600.0, logdir: str | None = None) -> int:
    """Every planned cell without a document, `workers` at a time, a new one only when the machine has the memory. A failed cell is logged and left (resumable); returns 0, 2 (some failed), 3 (no memory for too long)."""
    mem_ok = mem_ok or _mem_ok
    logdir = logdir or LOGDIR
    os.makedirs(logdir, exist_ok=True)
    todo = [(s, d0, d1) for s in cells for (d0, d1) in cells[s] if loader(s, d0, d1) is None]
    log("[T-531] к счёту %d окон из %d" % (len(todo), sum(len(v) for v in cells.values())))
    running, failed, waited = [], 0, 0.0
    while todo or running:
        for p, key, lf in list(running):
            rc = p.poll()
            if rc is not None:
                running.remove((p, key, lf))
                lf.close()
                log("[T-531] %s %s..%s: код %s" % (key[0], key[1], key[2], rc))
                failed += 0 if rc == 0 else 1
        while todo and len(running) < workers and mem_ok(NEED_MB):
            s, d0, d1 = todo.pop(0)
            lf = io.open(os.path.join(logdir, "%s_%s.log" % (s, d0)), "a", encoding="utf-8")
            p = popen([sys.executable, "-u", "-X", "utf8", os.path.abspath(__file__), "--one", s, d0, d1], cwd=ROOT, stdout=lf, stderr=subprocess.STDOUT)
            running.append((p, (s, d0, d1), lf))
            log("[T-531] запущено %s %s..%s (в работе %d)" % (s, d0, d1, len(running)))
            waited = 0.0
        if todo or running:
            if todo and not running and not mem_ok(NEED_MB):
                waited += poll
                if waited >= max_wait:
                    log("[T-531] памяти нет дольше %.0f с - остановка" % max_wait)
                    return 3
            sleep(poll)
    return 0 if failed == 0 else 2


# ------------------------------------------------------------------ the distribution ------

def quantile(xs: list, p: float) -> float:
    s = sorted(xs)
    if not s:
        raise ValueError("пустой список")
    k = (len(s) - 1) * p
    i = int(k)
    return s[i] if i + 1 >= len(s) else s[i] + (s[i + 1] - s[i]) * (k - i)


def events_in(d0: str, d1: str) -> list:
    return [name for name, day in EVENTS if d0 <= day <= d1]


def leg_stats(rows: list) -> dict:
    """rows = [{d0, d1, income, floor, trades, yearly}] of one leg. The distribution of the floor and of the yearly ratio, the share of windows at the bar, and the event windows."""
    fl = [r["floor"] for r in rows if r["floor"] > 0]
    ys = [r["yearly"] for r in rows if r["yearly"] is not None]
    ev = [r for r in rows if events_in(r["d0"], r["d1"]) and r["yearly"] is not None]
    out = {"n": len(rows), "floor_med": quantile(fl, 0.5) if fl else None, "floor_q75": quantile(fl, 0.75) if fl else None, "floor_q90": quantile(fl, 0.9) if fl else None,
           "floor_max": max(fl) if fl else None, "yearly_med": quantile(ys, 0.5) if ys else None, "share_bar": (sum(1 for y in ys if y >= BAR) / float(len(ys))) if ys else None,
           "ev_n": len(ev), "ev_low": sum(1 for r in ev if r["yearly"] < LOW)}
    out["spread"] = out["floor_q90"] / out["floor_med"] if out["floor_med"] else None
    return out


MULTS = (1, 2, 3, 5, 8)               # deposits as multiples of the floor of OUR tape (the champion's 2022-2026 floor from a clean account)


def survival(floors: list, ref: float, mults: tuple = MULTS) -> list:
    """For each multiple m: the share of windows whose floor is at most m x ref (the account would have survived that start with a deposit of m x ref). [] when there is no reference or no window."""
    if not ref or ref <= 0 or not floors:
        return []
    return [sum(1 for f in floors if f <= m * ref) / float(len(floors)) for m in mults]


def judge(stats: dict, ev_pool: tuple, share_pool: tuple) -> list:
    """predict_1002h against the numbers. stats = {sym: leg_stats}; ev_pool = (event windows below LOW, event windows); share_pool = (windows at the bar, windows). [(text, verdict, numbers)]"""
    legs = [s for s in stats if stats[s]["n"] >= 3]
    n = len(legs)
    p1 = sum(1 for s in legs if stats[s]["yearly_med"] is not None and stats[s]["yearly_med"] < 0.3)
    p4 = sum(1 for s in legs if stats[s]["spread"] is not None and stats[s]["spread"] >= 1.5)
    kill_med = sum(1 for s in legs if stats[s]["yearly_med"] is not None and stats[s]["yearly_med"] >= BAR)
    kill_spread = sum(1 for s in legs if stats[s]["spread"] is not None and stats[s]["spread"] <= 1.15)
    ev_share = ev_pool[0] / float(ev_pool[1]) if ev_pool[1] else None
    bar_share = share_pool[0] / float(share_pool[1]) if share_pool[1] else None
    killed = kill_med >= 5 or (bar_share is not None and bar_share > 0.4) or kill_spread >= 7
    return [("p1 медианное годовое отношение окон ниже 0.3 у не менее 7 ног из 9", "СБЫЛОСЬ" if p1 >= 7 else "ПРОМАХ", "у %d из %d ног" % (p1, n)),
            ("p2 окна с 2008-10, 2011-08, 2015-01 или 2020-03 дают отношение ниже 0.25 не менее чем в 80%", "СБЫЛОСЬ" if ev_share is not None and ev_share >= 0.8 else "ПРОМАХ" if ev_share is not None else "НЕ СЧИТАЛОСЬ",
             "%s из %s" % (ev_pool[0], ev_pool[1]) + ("" if ev_share is None else " (%.0f%%)" % (100 * ev_share))),
            ("p3 доля окон с отношением не ниже 0.8, слитая по ногам, меньше 15%", "СБЫЛОСЬ" if bar_share is not None and bar_share < 0.15 else "ПРОМАХ" if bar_share is not None else "НЕ СЧИТАЛОСЬ",
             "%s из %s" % (share_pool[0], share_pool[1]) + ("" if bar_share is None else " (%.0f%%)" % (100 * bar_share))),
            ("p4 q90 пола на медиану пола не менее 1.5 у не менее чем 6 ног из 9", "СБЫЛОСЬ" if p4 >= 6 else "ПРОМАХ", "у %d из %d ног" % (p4, n)),
            ("УБИВАЕТ: медиана не ниже 0.8 у 5 ног и более, либо доля окон не ниже 0.8 выше 40%, либо q90 на медиану не выше 1.15 у 7 ног", "СРАБОТАЛО" if killed else "не сработало",
             "медиана не ниже 0.8 у %d, q90/медиана не выше 1.15 у %d" % (kill_med, kill_spread))]


def collect(cells: dict, loader=load_doc) -> dict:
    """{sym: [row]} from the saved documents of the planned cells."""
    out = {}
    for s in cells:
        rows = []
        for d0, d1 in cells[s]:
            doc = loader(s, d0, d1)
            if doc is None:
                continue
            n = numbers(doc)
            rows.append(dict(n, d0=d0, d1=d1))
        out[s] = rows
    return out


def report(cells: dict | None = None, skipped: dict | None = None, loader=load_doc) -> str:
    import t508_floor_levers as T
    if cells is None:
        p = plan()
        cells, skipped = p["cells"], p["skipped"]
    skipped = skipped or {}
    data = collect(cells, loader)
    L = ["T-531 ПОЛ И ГОДОВОЕ ОТНОШЕНИЕ ЧЕМПИОНОВ ПО СКОЛЬЗЯЩИМ ОКНАМ ДЛИННОЙ ИСТОРИИ С ЧИСТОГО СЧЁТА (scripts/t531_rolling_floor.py --report, %s)" % time.strftime("%Y-%m-%d %H:%M"),
         "ПРОИСХОЖДЕНИЕ: окна по %d дней (4.1 года), старт каждые полгода (20 января и 20 июля 2008-2018 и 2010-05-20) там, где подписанное окно ленты Dukascopy покрывает прогон и хвост %d дней и начинается не позже, чем за "
         "%d дней до старта; чемпионы T215, чистый счёт, копилка (T-508); документы logs/t485_hist/roll. Строка - окно: числитель (доход ликвидации), знаменатель (пол копилки), годовое отношение, сделок." % (WINDOW_DAYS, TAIL_DAYS, PREROLL_DAYS), ""]
    stats, ev_low, ev_n, bar_n, all_n = {}, 0, 0, 0, 0
    for s in LEGS9:
        rows = data.get(s, [])
        if not rows:
            L += ["%s: окон нет (спланировано %d)" % (s, len(cells.get(s, []))), ""]
            continue
        st = leg_stats(rows)
        stats[s] = st
        L.append("%s: окон %d из %d спланированных; пол: медиана %.0f, q75 %.0f, q90 %.0f, максимум %.0f (q90 на медиану %.2f); годовое отношение: медиана %.2f, доля окон не ниже %.1f - %.0f%%; окон с событиями %d, из них ниже %.2f - %d" % (
            s, st["n"], len(cells.get(s, [])), st["floor_med"], st["floor_q75"], st["floor_q90"], st["floor_max"], st["spread"] or 0.0, st["yearly_med"], BAR, 100 * (st["share_bar"] or 0.0), st["ev_n"], LOW, st["ev_low"]))
        L.append("   %-10s %-10s %10s %10s %8s %7s  %s" % ("старт", "конец", "доход", "пол", "год", "сделок", "события в окне"))
        for r in rows:
            L.append("   %-10s %-10s %10.0f %10.0f %8s %7d  %s" % (r["d0"], r["d1"], r["income"], r["floor"], "-" if r["yearly"] is None else "%.2f" % r["yearly"], r["trades"], ", ".join(events_in(r["d0"], r["d1"])) or "-"))
        L.append("")
        ev_low += st["ev_low"]
        ev_n += st["ev_n"]
        bar_n += sum(1 for r in rows if r["yearly"] is not None and r["yearly"] >= BAR)
        all_n += sum(1 for r in rows if r["yearly"] is not None)
    # the price of capital: what share of the historical starts a deposit of m x the floor of OUR tape would have survived
    import t509_rank_transfer as T509
    ours = {}
    for s in LEGS9:
        try:
            ours[s] = T509.metrics(s, log=lambda *a, **k: None)["champion"]["ours"]["floor"]
        except (OSError, KeyError, ValueError):
            ours[s] = None
    L.append("ЦЕНА КАПИТАЛА: доля окон, которые счёт пережил бы при депозите m x пол НАШЕЙ ленты (пол чемпиона 2022-2026 с чистого счёта; депозит = чистый пол, без запаса)")
    L.append("   %-8s %9s | %s | %s" % ("нога", "пол ours", " ".join("%6s" % ("x%d" % m) for m in MULTS), "q90 пола в долях пола ours"))
    for s in LEGS9:
        rows = data.get(s, [])
        sv = survival([r["floor"] for r in rows], ours.get(s) or 0.0)
        if not sv:
            continue
        q90 = quantile([r["floor"] for r in rows], 0.9)
        L.append("   %-8s %9.0f | %s | x%.1f" % (s, ours[s], " ".join("%5.0f%%" % (100 * x) for x in sv), q90 / ours[s]))
    L.append("")
    # portfolios: every start where at least three legs have a document, the legs on ONE account
    L.append("ПОРТФЕЛИ (ноги на одном счёте, копилка; старт - где окна совпали у не менее чем трёх ног)")
    L.append("   %-10s %4s %10s %10s %8s %12s %7s  %s" % ("старт", "ног", "доход", "пол", "год", "сумма полов", "во сколько", "события"))
    starts = sorted({r["d0"] for rows in data.values() for r in rows})
    port_rows = []
    for d0 in starts:
        docs = {}
        for s in LEGS9:
            for (a, b) in cells.get(s, []):
                if a == d0:
                    d = loader(s, a, b)
                    if d is not None:
                        docs[s] = d
        if len(docs) < 3:
            continue
        pr = T.portfolio_era(docs, ks=())
        if pr is None:
            continue
        al = pr["all"]
        sf = sum(x["floor"] for x in pr["rows"].values())
        port_rows.append((d0, len(docs), al))
        L.append("   %-10s %4d %10.0f %10.0f %8s %12.0f %7s  %s" % (d0, len(docs), al["income"], al["floor"], "-" if al["yearly"] is None else "%.2f" % al["yearly"], sf, "%.2f" % (sf / al["floor"]) if al["floor"] > 0 else "-",
                                                                   ", ".join(events_in(d0, window_of(d0))) or "-"))
    L.append("")
    full = [x for x in port_rows if x[1] == len(LEGS9)]
    if full:
        fl = [x[2]["floor"] for x in full]
        ys = [x[2]["yearly"] for x in full if x[2]["yearly"] is not None]
        L.append("ПОРТФЕЛЬ ДЕВЯТИ НОГ: стартов %d; пол: медиана %.0f, максимум %.0f; годовое отношение: медиана %.2f, лучшее %.2f, худшее %.2f" % (len(full), quantile(fl, 0.5), max(fl), quantile(ys, 0.5), max(ys), min(ys)))
        OURS_PORT = 25874.0                          # the floor of the nine on one account on our tape (docs/reports/T508_portfolio_duka9.txt)
        sv = survival(fl, OURS_PORT)
        L.append("   доля стартов, которые девять ног на одном счёте пережили бы при депозите m x %.0f (пол нашей ленты): %s" % (OURS_PORT, ", ".join("x%d %.0f%%" % (m, 100 * x) for m, x in zip(MULTS, sv))))
    L.append("")
    L.append("ПРЕДСКАЗАНИЯ T-531 (predict_1002h, записаны до счёта) ПРОТИВ ЧИСЕЛ:")
    for what, verdict, num in judge(stats, (ev_low, ev_n), (bar_n, all_n)):
        L.append("   (%s) - %s: %s" % (what, verdict, num))
    L.append("")
    miss = {s: v for s, v in skipped.items() if v}
    if miss:
        L.append("СТАРТЫ БЕЗ ОКНА (подписанной ленты, покрывающей прогон, нет): " + "; ".join("%s %d" % (s, len(v)) for s, v in miss.items()))
        sample = next(iter(miss.values()))
        L.append("   пример причин (%s): %s" % (next(iter(miss)), "; ".join("%s: %s" % (d, w) for d, w in sample[:4])))
    L.append("ГРАНИЦА КОРПУСА: окна лежат только внутри подписанных склеек (2008-01..2015-03, 2010-05..2015-03, 2011-01..2018-06 у девяти ног и у USDCHF (фаза 2, 03.10), 2014-03..2022-06, у USDJPY 2009-07..2016-02, у GBPCHF 2008-01..2015-01 и 2015-01..2022-06); окна с днём SNB (15.01.2015) есть у всех девяти ног. "
             "Старты 2008-2010 есть только у USDCAD, NZDUSD, GBPCHF и USDJPY: у остальных пар лента до 2010-05-20 с дырами, правило оператора 28.09: окно с дырой не подписывается.")
    L.append("СВОП: числа этого отчёта посчитаны с нынешней спецификацией свопа. Поправка ставками центробанков тех лет измерена на двух эпохах портфеля девяти (T-537.1: доход early на 22% ниже, убыток mid на 17% меньше) "
             "и вывод не двигает: для отношения 0.8 нужен рост дохода в разы, а не на пятую часть. Пересчёта каждого скользящего окна в мире свопа тех лет нет.")
    L.append("ЧИТАТЬ ТАК: окно - счёт, открытый в день старта с нуля; пол окна - капитал, который он выдержал. Распределение по стартам - цена капитала, которую один пол одного окна (T-508) не показывал.")
    return "\n".join(L) + "\n"


def mini_cells(cells: dict, sym: str = "USDJPY", n: int = 8) -> list:
    """n cells of one leg spread over its planned starts, the 2015-01-20 one always among them (it has a long run to be cut and compared with)."""
    cs = cells.get(sym, [])
    if len(cs) <= n:
        return list(cs)
    step = (len(cs) - 1) / float(n - 1)
    pick = sorted({int(round(i * step)) for i in range(n)})
    out = [cs[i] for i in pick]
    for c in cs:
        if c[0] == "2015-01-20" and c not in out:
            out[-1] = c
    return sorted(set(out))


def judge_mini(rows: list, short: dict | None, cut: dict | None, tol: float = 1e-6) -> list:
    """[(ok, what)]: all cells have a document; a start shift moves the floor (at least three distinct values, and not all equal); the 2015-01-20 window run equals the same run's long sibling cut at the
    window's end (income, floor and trades, to the unit) - the engine is deterministic and the start state is clean, so the only way to differ is a wrong window or a wrong cut."""
    out = [(all(r is not None for r in rows) and bool(rows), "документы всех %d окон есть" % len(rows))]
    fl = sorted({round(r["floor"], 2) for r in rows if r is not None})
    out.append((len(fl) >= min(3, len(rows)) and len(fl) > 1, "сдвиг старта сработал: различных полов %d из %d окон" % (len(fl), len(rows))))
    if short is None or cut is None:
        out.append((False, "точная сверка: у окна со стартом 2015-01-20 или у его длинного прогона нет документа"))
    else:
        close = lambda a, b: abs(a - b) <= max(tol, tol * max(abs(a), abs(b)))              # noqa: E731
        out.append((close(short["income"], cut["income"]) and close(short["floor"], cut["floor"]) and short["trades"] == cut["trades"],
                    "окно 2015-01-20 равно срезу длинного прогона до единицы (доход %.2f / %.2f, пол %.2f / %.2f, сделок %s / %s)" % (
                        short["income"], cut["income"], short["floor"], cut["floor"], short["trades"], cut["trades"])))
    return out


def mini(cells: dict | None = None, workers: int = 2, runner=run_all, loader=load_doc, log=print) -> int:
    """The judged mini-run (CLAUDE.md: after a code edit, a mini-run BEFORE the long one): USDJPY, eight cells spread over its starts, `workers` at a time."""
    if cells is None:
        cells = plan(("USDJPY",))["cells"]
    mc = mini_cells(cells)
    log("[T-531] мини-прогон: USDJPY, окон %d: %s" % (len(mc), ", ".join(d0 for d0, _ in mc)))
    t0 = time.time()
    rc = runner({"USDJPY": mc}, workers=workers, log=log)
    log("[T-531] мини-прогон: счёт занял %.1f мин, код %s" % ((time.time() - t0) / 60.0, rc))
    docs = [loader("USDJPY", d0, d1) for d0, d1 in mc]
    rows = [None if d is None else numbers(d) for d in docs]
    short = cut = None
    for (d0, d1), d, r in zip(mc, docs, rows):
        if d0 == "2015-01-20" and d is not None:
            short = r
            from t532_swap_arm import control_doc               # the long run of the same window start: USDJPY mid 2015-01-20..2022-05-01 (the T-508 control)
            long_doc = control_doc("USDJPY", "mid")
            cut = numbers(long_doc, (d0, d1)) if long_doc is not None else None
    for ok, what in judge_mini(rows, short, cut):
        log("   [%s] %s" % ("ОК" if ok else "НЕТ", what))
    secs = [d.get("seconds") for d in docs if d is not None and d.get("seconds")]
    if secs:
        log("[T-531] время одного окна USDJPY: среднее %.1f мин, наибольшее %.1f мин" % (sum(secs) / len(secs) / 60.0, max(secs) / 60.0))
    bad = [what for ok, what in judge_mini(rows, short, cut) if not ok]
    log("[T-531] мини-прогон: %s" % ("ПУТЬ СРАБОТАЛ" if not bad and rc == 0 else "ЕСТЬ ПРОВАЛЫ (%d) - полный счёт не запускать" % (len(bad) + (1 if rc else 0))))
    return 0 if not bad and rc == 0 else 2


def self_test() -> int:
    # survival: the share of floors at most m x the reference; no reference or no windows is an empty answer
    assert survival([100.0, 200.0, 300.0, 400.0], 100.0) == [0.25, 0.5, 0.75, 1.0, 1.0] and survival([], 100.0) == [] and survival([1.0], 0.0) == []
    assert survival([100.0, 250.0], 100.0, (1, 2, 3)) == [0.5, 0.5, 1.0]
    # grid and windows: 20 Jan / 20 Jul 2008..2018 plus 2010-05-20, sorted, no duplicates; a window is 1497 days
    g = grid()
    assert g[0] == "2008-01-20" and g[-1] == "2018-07-20" and "2010-05-20" in g and len(g) == len(set(g)) == 11 * 2 + 1 and g == sorted(g), g
    assert window_of("2015-01-20") == "2019-02-25" and window_of("2010-05-20") == "2014-06-25", (window_of("2015-01-20"), window_of("2010-05-20"))
    # plan: a start is a cell only when the cover says ok; the reason of a refusal is kept
    pl = plan(("AAA",), cover=lambda s, d0, d1: (d0 >= "2015-01-01" and d1 <= "2022-05-01", "тест"))
    assert all(d0 >= "2015-01-01" for d0, _ in pl["cells"]["AAA"]) and pl["cells"]["AAA"][0][0] == "2015-01-20" and pl["cells"]["AAA"][-1][0] == "2018-01-20", pl["cells"]["AAA"]
    assert all(why == "тест" for _, why in pl["skipped"]["AAA"]) and len(pl["cells"]["AAA"]) + len(pl["skipped"]["AAA"]) == len(g)
    # quantile: linear between order statistics
    assert quantile([1, 2, 3, 4], 0.5) == 2.5 and quantile([5], 0.9) == 5 and quantile([1, 3], 0.25) == 1.5
    try:
        quantile([], 0.5)
        raise AssertionError("an empty list must be refused")
    except ValueError:
        pass
    # events: a window holds an event when its start is not after the day and its end is not before it
    assert events_in("2014-07-20", "2018-08-28") == ["2015-01 SNB", "2020-03 ковид"][:1] and events_in("2008-01-20", "2012-02-27") == ["2008-10 Lehman", "2011-08 евро-кризис"]
    assert events_in("2015-01-20", "2019-02-25") == [], "the T-508 mid start is five days AFTER the SNB day"
    # leg_stats on a synthetic leg
    rows = [{"d0": "2014-07-20", "d1": "2018-08-28", "floor": 100.0, "yearly": 0.1}, {"d0": "2016-01-20", "d1": "2020-02-27", "floor": 200.0, "yearly": 0.9},
            {"d0": "2017-07-20", "d1": "2021-08-27", "floor": 400.0, "yearly": 0.2}, {"d0": "2018-01-20", "d1": "2022-02-27", "floor": 100.0, "yearly": 1.2}]
    st = leg_stats(rows)
    assert st["n"] == 4 and st["floor_med"] == 150.0 and st["floor_max"] == 400.0 and abs(st["spread"] - st["floor_q90"] / 150.0) < 1e-12 and st["share_bar"] == 0.5, st
    assert st["ev_n"] == 3 and st["ev_low"] == 2, st          # windows 1 (SNB), 3 and 4 (covid; window 2 ends a fortnight BEFORE it); the first and the third are below 0.25
    # judge: 9 legs with median under 0.3 and wide floors holds p1 and p4, events low holds p2, a small share at the bar holds p3, nothing is killed
    good = {"L%d" % i: {"n": 10, "yearly_med": 0.1, "spread": 2.0} for i in range(9)}
    v = [x[1] for x in judge(good, (9, 10), (3, 100))]
    assert v == ["СБЫЛОСЬ", "СБЫЛОСЬ", "СБЫЛОСЬ", "СБЫЛОСЬ", "не сработало"], v
    bad = {"L%d" % i: {"n": 10, "yearly_med": 0.9, "spread": 1.1} for i in range(9)}
    v = [x[1] for x in judge(bad, (1, 10), (60, 100))]
    assert v == ["ПРОМАХ", "ПРОМАХ", "ПРОМАХ", "ПРОМАХ", "СРАБОТАЛО"], v
    assert [x[1] for x in judge(good, (0, 0), (0, 0))][1:3] == ["НЕ СЧИТАЛОСЬ", "НЕ СЧИТАЛОСЬ"]
    # mini_cells: eight of the planned starts, the 2015-01-20 one included
    cs = {"U": [("%d-%02d-20" % (y, m), window_of("%d-%02d-20" % (y, m))) for y in range(2009, 2019) for m in (1, 7)][1:14]}
    cs["U"].append(("2015-01-20", window_of("2015-01-20")))
    mc = mini_cells(cs, "U", 8)
    assert len(mc) <= 8 and any(d0 == "2015-01-20" for d0, _ in mc) and mc == sorted(mc), mc
    # judge_mini: each failure is caught
    ok = [{"floor": 100.0}, {"floor": 150.0}, {"floor": 90.0}]
    sh, ct = {"income": 10.0, "floor": 5.0, "trades": 7}, {"income": 10.0, "floor": 5.0, "trades": 7}
    assert all(x[0] for x in judge_mini(ok, sh, ct))
    assert not judge_mini([{"floor": 100.0}, None], sh, ct)[0][0]                                            # a missing document
    assert not judge_mini([{"floor": 100.0}, {"floor": 100.0}, {"floor": 100.0}], sh, ct)[1][0]             # the same floor everywhere: the start shift did not fire
    assert not judge_mini(ok, sh, dict(ct, income=11.0))[2][0] and not judge_mini(ok, sh, dict(ct, trades=8))[2][0] and not judge_mini(ok, None, ct)[2][0]
    # run_all on stubs: only cells without a document run, at most `workers` at once, a failure is counted, no memory for too long stops it
    class P:
        def __init__(self, rc, ticks):
            self.rc, self.ticks = rc, ticks

        def poll(self):
            self.ticks -= 1
            return self.rc if self.ticks <= 0 else None
    started = []
    cells = {"A": [("2015-01-20", "x"), ("2015-07-20", "y")], "B": [("2015-01-20", "z")]}
    docs = {("A", "2015-01-20", "x"): {}}
    peak = [0]
    alive = []

    def fake_popen(cmd, cwd=None, stdout=None, stderr=None):
        started.append(tuple(cmd[-3:]))
        p = P(0 if cmd[-3] == "A" else 1, 2)
        alive.append(p)
        return p
    import tempfile
    td = tempfile.mkdtemp(prefix="t531_")
    rc = run_all(cells, workers=2, loader=lambda s, a, b: docs.get((s, a, b)), popen=fake_popen, mem_ok=lambda need: True, log=lambda *a: None, sleep=lambda s: peak.__setitem__(0, max(peak[0], sum(1 for p in alive if p.ticks > 0))), poll=1.0, logdir=td)
    assert started == [("A", "2015-07-20", "y"), ("B", "2015-01-20", "z")] and rc == 2 and peak[0] <= 2, (started, rc, peak)
    assert run_all(cells, workers=2, loader=lambda s, a, b: None, popen=fake_popen, mem_ok=lambda need: False, log=lambda *a: None, sleep=lambda s: None, poll=10.0, max_wait=30.0, logdir=td) == 3
    print("t531_rolling_floor self-test: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--one", nargs=3, metavar=("SYM", "D0", "D1"), help="one window in this process")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--write", default=None)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.one:
        one(*a.one)
        return 0
    if a.plan:
        p = plan()
        for s in LEGS9:
            print("%-7s окон %2d: %s" % (s, len(p["cells"][s]), ", ".join(d0 for d0, _ in p["cells"][s])))
        print("ВСЕГО окон %d; без окна %d" % (sum(len(v) for v in p["cells"].values()), sum(len(v) for v in p["skipped"].values())))
        return 0
    if a.mini:
        return mini(workers=a.workers)
    if a.run:
        return run_all(plan()["cells"], workers=a.workers)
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
