#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-576 / E1: THE SHARE OF FITTING (selection) in the gap between our tape and the older eras (09.10.2026). ZERO engine runs: the metric caches of T-509 and the T-508 table are read.

QUESTION. The champions were chosen by income on floor on THIS window (2022-2026), so on it they look best by construction. How much of the gap between the champion of our era and the champion of
an older era is the ERA (it shows on settings nobody selected) and how much is the SELECTION (it shows only on the chosen)?

METHOD, written into docs/ERA_STUDY_PLAN.md and docs/tasks.yaml T-576 (predict_1009c, 09.10 00:5x) BEFORE this file and before any number:
 * the unselected: the 100 fresh settings per pair (60 for three pairs) of logs/t509/metrics_fresh_<PAIR>.json, the same ids on every era (paired by id);
 * the selected: the pool of the campaign (c_* ids of logs/t509/metrics_<PAIR>.json) and the champion (T-508 table for early / mid / ours, the cache cell for the percentile on ours);
 * method A (champion): gap = champion(ours) - champion(era); ERA part = median fresh(ours) - median fresh(era); SELECTION part = the rest. The same in the log of the floor.
 * method B (pool): the pool premium over the fresh settings on each era; SELECTION part = premium(ours) - premium(era).
 * ties: a difference of the log of the floor below 0.05 is a tie; a gap below 0.05 of yearly ratio (below ln 1.05 in the log floor) has no share.
 * the decisive rule: 'selection dominates' when its share is above 0.6 for at least 6 pairs, 'era dominates' when below 0.4 for at least 6 pairs, else 'mixed'.

    python -X utf8 scripts/t576_selection_share.py --report [--no-write] [--pair EURCAD]   # print; docs/reports/T576_selection_share.txt unless --no-write or --pair
    python -X utf8 scripts/t576_selection_share.py --self-test
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import io
import json
import math
import os
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.join(ROOT, "scripts") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "scripts"))

import era_decomposition as ED                                                               # noqa: E402

CACHE_DIR = os.path.join(ROOT, "logs", "t509")
SRC_PORTFOLIO = ED.SRC_PORTFOLIO
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T576_selection_share.txt")
ERAS = ("early", "mid", "ours")
OLD = ("early", "mid")
CHAMP = "champion"              # the id of the champion cell in the caches (only on our tape)
YEAR_S = 365.25 * 86400.0
TIE_LN = 0.05                   # ties in the log of the floor
MIN_GAP = 0.05                  # the smallest gap of the yearly ratio that has a share
MIN_LN = math.log(1.05)         # the smallest gap of the log floor that has a share
HIT = 0.8                       # the target of the project: yearly ratio at least 0.8
DOM_HI, DOM_LO, DOM_N = 0.6, 0.4, 6
# the thresholds of the prediction predict_1009c (registered before the count)
P_A1_PAIRS, P_A2_RATIO = 8, 1.8
P_B_LO, P_B_HI = 0.6, 1.6
P_C1_PCT, P_C1_PAIRS = 90.0, 7
P_C2_PCT, P_C2_PAIRS = 80.0, 6
P_D_LO, P_D_HI = 0.2, 0.7


def load_cells(obj: dict):
    """({era: {cfg_id: {yearly, income, floor, trades}}}, {era: years}) from a metric cache (ids are 'id|era|from|to')."""
    out, years = {}, {}
    for k, v in obj["cells"].items():
        cid, era, a, b = k.split("|")
        out.setdefault(era, {})[cid] = dict(v["m"])
        years[era] = (int(b) - int(a)) / YEAR_S
    return out, years


def quantile(vals: list, p: float) -> float:
    """Linear interpolation between order statistics (p in [0, 1])."""
    s = sorted(vals)
    if len(s) == 1:
        return float(s[0])
    pos = p * (len(s) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def era_stats(cfgs: dict, years: float) -> dict:
    """Distribution of the unselected settings on one era."""
    v = list(cfgs.values())
    ys = [c["yearly"] for c in v]
    return {"n": len(v), "yearly_med": statistics.median(ys), "yearly_q10": quantile(ys, 0.1), "yearly_q90": quantile(ys, 0.9),
            "profit_share": sum(1 for c in v if c["income"] > 0) / len(v), "hit_share": sum(1 for y in ys if y >= HIT) / len(v),
            "income_yr_med": statistics.median(c["income"] / years for c in v), "floor_med": statistics.median(c["floor"] for c in v),
            "trades_med": statistics.median(c["trades"] for c in v)}


def paired(ours: dict, other: dict) -> dict:
    """The same ids on two eras: the median difference of the yearly ratio (ours - other), the median of ln(floor other / floor ours) (positive: the floor is smaller on ours) and the counts."""
    ids = sorted(set(ours) & set(other))
    ids = [i for i in ids if ours[i]["floor"] > 0 and other[i]["floor"] > 0]
    if not ids:
        return {"n": 0}
    dy = [ours[i]["yearly"] - other[i]["yearly"] for i in ids]
    lf = [math.log(other[i]["floor"] / ours[i]["floor"]) for i in ids]
    return {"n": len(ids), "dyearly_med": statistics.median(dy), "lnfloor_med": statistics.median(lf), "smaller": sum(1 for x in lf if x > TIE_LN),
            "larger": sum(1 for x in lf if x < -TIE_LN), "ties": sum(1 for x in lf if abs(x) <= TIE_LN)}


def pct_of(value: float, vals: list) -> float:
    """Percentile of a value among the values: the share of the values below it plus half of the equal ones, in percent."""
    n = len(vals)
    return 100.0 * (sum(1 for x in vals if x < value) + 0.5 * sum(1 for x in vals if x == value)) / n


def gap_row(champ_ours: dict, champ_era: dict, fresh_ours: dict, fresh_era: dict, pool_ours: dict | None, pool_era: dict | None) -> dict:
    """The gap between the champion of OUR era and of an older era, split into the ERA part (medians of the unselected) and the SELECTION part (the rest), by two methods.
    champ_*: {ratio, floor}; fresh_* / pool_*: {yearly_med, floor_med}. Shares are None for a gap too small to share."""
    total = champ_ours["ratio"] - champ_era["ratio"]
    era = fresh_ours["yearly_med"] - fresh_era["yearly_med"]
    out = {"total": total, "era": era, "sel": total - era, "share": ((total - era) / total) if total > MIN_GAP else None}
    ok_f = champ_era["floor"] > 0 and champ_ours["floor"] > 0 and fresh_era["floor_med"] > 0 and fresh_ours["floor_med"] > 0
    if ok_f:
        total_lf = math.log(champ_era["floor"] / champ_ours["floor"])
        era_lf = math.log(fresh_era["floor_med"] / fresh_ours["floor_med"])
        out.update({"total_lf": total_lf, "era_lf": era_lf, "sel_lf": total_lf - era_lf, "share_lf": ((total_lf - era_lf) / total_lf) if total_lf > MIN_LN else None})
    else:
        out.update({"total_lf": None, "era_lf": None, "sel_lf": None, "share_lf": None})
    out.update({"share_pool": None, "share_pool_lf": None})
    if pool_ours and pool_era:
        sel_pool = (pool_ours["yearly_med"] - fresh_ours["yearly_med"]) - (pool_era["yearly_med"] - fresh_era["yearly_med"])
        out["share_pool"] = (sel_pool / total) if total > MIN_GAP else None
        if ok_f and pool_ours["floor_med"] > 0 and pool_era["floor_med"] > 0:
            sel_pool_lf = math.log(fresh_ours["floor_med"] / pool_ours["floor_med"]) - math.log(fresh_era["floor_med"] / pool_era["floor_med"])
            out["share_pool_lf"] = (sel_pool_lf / out["total_lf"]) if out["total_lf"] > MIN_LN else None
    return out


def classify(shares: list) -> str:
    """The decisive rule: 'selection dominates' / 'era dominates' / 'mixed' from the shares of the pairs (None are not counted)."""
    s = [x for x in shares if x is not None]
    if sum(1 for x in s if x > DOM_HI) >= DOM_N:
        return "подгонка доминирует"
    if sum(1 for x in s if x < DOM_LO) >= DOM_N:
        return "эпоха доминирует"
    return "смешано"


def med(vals: list):
    v = [x for x in vals if x is not None]
    return statistics.median(v) if v else None


def analyse(sym: str, fresh_obj: dict, pool_obj: dict | None, champs: dict | None) -> dict:
    """Everything E1 says about one pair. champs: {era: {ratio, floor}} from the T-508 table (None: no champion of the old eras)."""
    cells, years = load_cells(fresh_obj)
    fresh = {e: {k: v for k, v in cells[e].items() if not k.startswith(CHAMP)} for e in cells}
    champ_cache = {e: next((v for k, v in cells[e].items() if k.startswith(CHAMP)), None) for e in cells}
    pool, pool_years = None, {}
    if pool_obj:
        pc, pool_years = load_cells(pool_obj)           # the pool file may hold an era the fresh file lacks (mid for three pairs): its own windows
        pool = {e: {k: v for k, v in pc[e].items() if not k.startswith(CHAMP)} for e in pc}
    stats = {e: era_stats(fresh[e], years[e]) for e in fresh}
    pool_stats = {e: era_stats(pool[e], pool_years[e]) for e in pool} if pool else {}
    pairs = {e: paired(fresh["ours"], fresh[e]) for e in OLD if e in fresh and "ours" in fresh}
    pct = {}
    if champ_cache.get("ours"):
        pct["ours_cache"] = pct_of(champ_cache["ours"]["yearly"], [c["yearly"] for c in fresh["ours"].values()])
    for e in ERAS:
        if champs and e in champs and e in fresh:
            pct[e] = pct_of(champs[e]["ratio"], [c["yearly"] for c in fresh[e].values()])
    gaps = {}
    if champs and "ours" in champs:
        for e in OLD:
            if e in champs and e in stats and "ours" in stats:
                gaps[e] = gap_row(champs["ours"], champs[e], stats["ours"], stats[e], pool_stats.get("ours"), pool_stats.get(e))
    return {"sym": sym, "stats": stats, "pool_stats": pool_stats, "paired": pairs, "pct": pct, "gaps": gaps, "years": years}


def judge(res: dict) -> dict:
    """The prediction predict_1009c against the numbers: each item True / False / None (not judged)."""
    syms = sorted(res)
    n_floor = [s for s in syms if "early" in res[s]["stats"] and "ours" in res[s]["stats"]]
    less = [s for s in n_floor if res[s]["stats"]["ours"]["floor_med"] < res[s]["stats"]["early"]["floor_med"]]
    a1 = len(less) >= P_A1_PAIRS
    ratios = [res[s]["stats"]["early"]["floor_med"] / res[s]["stats"]["ours"]["floor_med"] for s in n_floor if res[s]["stats"]["ours"]["floor_med"] > 0]
    a2_val = med(ratios)
    inc = [res[s]["stats"]["ours"]["income_yr_med"] / res[s]["stats"]["early"]["income_yr_med"] for s in n_floor if res[s]["stats"]["early"]["income_yr_med"] > 0]
    b_val = med(inc)
    c1 = [s for s in syms if "ours_cache" in res[s]["pct"] and res[s]["pct"]["ours_cache"] >= P_C1_PCT]
    c2_set = [s for s in syms if "early" in res[s]["pct"]]
    c2 = [s for s in c2_set if res[s]["pct"]["early"] <= P_C2_PCT]
    shares = [res[s]["gaps"]["early"]["share_lf"] for s in syms if "early" in res[s]["gaps"]]
    d_val = med(shares)
    return {
        "a1": (a1, len(less), len(n_floor)),
        "a2": (a2_val is not None and a2_val >= P_A2_RATIO, a2_val),
        "b": (b_val is not None and P_B_LO <= b_val <= P_B_HI, b_val),
        "c1": (len(c1) >= P_C1_PAIRS, len(c1), len([s for s in syms if "ours_cache" in res[s]["pct"]])),
        "c2": (len(c2) >= P_C2_PAIRS, len(c2), len(c2_set)),
        "d": (d_val is not None and P_D_LO <= d_val <= P_D_HI, d_val),
        "verdict_early": classify(shares), "verdict_mid": classify([res[s]["gaps"]["mid"]["share_lf"] for s in syms if "mid" in res[s]["gaps"]]),
        "verdict_ratio_early": classify([res[s]["gaps"]["early"]["share"] for s in syms if "early" in res[s]["gaps"]]),
        "n_gap_early": len(shares),
    }


def _f(v, spec="%.2f", none="-"):
    """A number in a table cell; a tiny float error never prints as '-0.000'."""
    if v is None:
        return none
    return spec % (round(v, 9) + 0.0)


def _n(v) -> str:
    return "{:,.0f}".format(v).replace(",", " ")


def render(res: dict, now: str) -> str:
    from provenance import stamp
    syms = sorted(res)
    J = judge(res)
    L = ["T-576 / E1: ДОЛЯ ПОДГОНКИ В РАЗРЫВЕ МЕЖДУ НАШЕЙ ЛЕНТОЙ И СТАРЫМИ ЭПОХАМИ (scripts/t576_selection_share.py --report, %s)" % now,
         stamp(profile="нет (кэши метрик T-509 и таблица T-508, прогонов движка не было)", units={"пар": len(syms), "неотобранных настроек на пару (наибольшее)": max(res[s]["stats"]["ours"]["n"] for s in syms), "эпох": 3},
               window="2010-05-20..2026-07-15",
               source="logs/t509/metrics_fresh_*.json, logs/t509/metrics_*.json, docs/reports/T508_portfolio_duka9.txt"),
         "",
         "ВОПРОС: сколько разрыва между чемпионом нашей эпохи и чемпионом старой эпохи - это ЭПОХА (видно на настройках, которые никто не отбирал), а сколько - ПОДГОНКА (видно только на отобранных).",
         "Неотобранные: 100 свежих настроек на пару (60 у GBPCAD, NZDCHF, USDJPY), одни и те же номера во всех эпохах. Отобранные: пул кампании (27-29 кандидатов) и чемпион.",
         "",
         "1. НЕОТОБРАННЫЕ НАСТРОЙКИ ПО ЭПОХАМ (годовое отношение, доход в год и пол в деньгах отчёта; сделок - медиана за окно)",
         "   пара     эпоха  n    медиана  q10     q90     прибыльных  >=0.8   доход/год   пол        сделок"]
    for s in syms:
        for e in ERAS:
            if e not in res[s]["stats"]:
                continue
            t = res[s]["stats"][e]
            L.append("   %-7s  %-5s  %3d  %7.3f  %6.3f  %6.3f  %9.0f%%  %5.0f%%  %10s  %9s  %6.0f" % (
                s, e, t["n"], t["yearly_med"], t["yearly_q10"], t["yearly_q90"], 100 * t["profit_share"], 100 * t["hit_share"], _n(t["income_yr_med"]), _n(t["floor_med"]), t["trades_med"]))
    L += ["", "2. ПАРНО ПО НОМЕРУ НАСТРОЙКИ: ours против эпохи (пол меньше на ours: число настроек, где ln(пол эпохи / пол ours) выше 0.05; ничья - в пределах 0.05)",
          "   пара     против  n    разность отношения (медиана)  ln(пол эпохи/пол ours) медиана  пол меньше на ours  больше  ничьих"]
    for s in syms:
        for e in OLD:
            p = res[s]["paired"].get(e)
            if p and p["n"]:
                L.append("   %-7s  %-5s  %3d  %28.3f  %30.3f  %18d  %6d  %6d" % (s, e, p["n"], p["dyearly_med"], p["lnfloor_med"], p["smaller"], p["larger"], p["ties"]))
    L += ["", "3. МЕСТО ЧЕМПИОНА СРЕДИ НЕОТОБРАННЫХ (процентиль годового отношения; ours_cache - чемпион из кэша, остальные - из таблицы T-508) И ПРЕМИЯ ПУЛА (медиана пула минус медиана неотобранных)",
          "   пара     ours_cache  ours(T-508)  early    mid     премия пула: ours  early   mid"]
    for s in syms:
        r = res[s]
        prem = {e: (r["pool_stats"][e]["yearly_med"] - r["stats"][e]["yearly_med"]) if e in r["pool_stats"] and e in r["stats"] else None for e in ERAS}
        L.append("   %-7s  %9s  %11s  %6s  %6s  %17s  %6s  %6s" % (s, _f(r["pct"].get("ours_cache"), "%.0f"), _f(r["pct"].get("ours"), "%.0f"), _f(r["pct"].get("early"), "%.0f"),
                                                                 _f(r["pct"].get("mid"), "%.0f"), _f(prem["ours"], "%+.3f"), _f(prem["early"], "%+.3f"), _f(prem["mid"], "%+.3f")))
    L += ["", "4. РАЗРЫВ ЧЕМПИОНА ours - эпоха И ЕГО ДОЛИ (метод A - по чемпиону, метод B - по премии пула; доля подгонки = подгонка / весь разрыв; пусто - разрыв меньше порога)",
          "   пара     против  разрыв отношения  эпоха   подгонка  доля A   доля B   ln разрыв пола  эпоха   подгонка  доля A   доля B"]
    for s in syms:
        for e in OLD:
            g = res[s]["gaps"].get(e)
            if g:
                L.append("   %-7s  %-5s  %16.3f  %6.3f  %8.3f  %7s  %7s  %14s  %6s  %8s  %7s  %7s" % (
                    s, e, g["total"], g["era"], g["sel"], _f(g["share"]), _f(g["share_pool"]), _f(g["total_lf"], "%.3f"), _f(g["era_lf"], "%.3f"), _f(g["sel_lf"], "%.3f"),
                    _f(g["share_lf"]), _f(g["share_pool_lf"])))
    L += ["   медианы по парам, ours против early (пар %d): доля подгонки в отношении A %s, B %s; в логарифме пола A %s, B %s" % (
        J["n_gap_early"], _f(med([res[s]["gaps"]["early"]["share"] for s in syms if "early" in res[s]["gaps"]])), _f(med([res[s]["gaps"]["early"]["share_pool"] for s in syms if "early" in res[s]["gaps"]])),
        _f(med([res[s]["gaps"]["early"]["share_lf"] for s in syms if "early" in res[s]["gaps"]])), _f(med([res[s]["gaps"]["early"]["share_pool_lf"] for s in syms if "early" in res[s]["gaps"]]))),
          "   медианы по парам, ours против mid: в отношении A %s, B %s; в логарифме пола A %s, B %s" % (
        _f(med([res[s]["gaps"]["mid"]["share"] for s in syms if "mid" in res[s]["gaps"]])), _f(med([res[s]["gaps"]["mid"]["share_pool"] for s in syms if "mid" in res[s]["gaps"]])),
        _f(med([res[s]["gaps"]["mid"]["share_lf"] for s in syms if "mid" in res[s]["gaps"]])), _f(med([res[s]["gaps"]["mid"]["share_pool_lf"] for s in syms if "mid" in res[s]["gaps"]]))),
          "   РЕШАЮЩЕЕ ПРАВИЛО (доля выше %.1f у не менее %d пар - подгонка доминирует; ниже %.1f - эпоха доминирует): лог пола, early: %s; лог пола, mid: %s; отношение, early: %s" % (
        DOM_HI, DOM_N, DOM_LO, J["verdict_early"], J["verdict_mid"], J["verdict_ratio_early"]),
          "", "5. ПРЕДСКАЗАНИЕ predict_1009c (записано 09.10 до счёта) ПРОТИВ ЧИСЕЛ"]
    mark = {True: "СБЫЛОСЬ", False: "ПРОМАХ", None: "НЕ СУДИТСЯ"}
    L.append("   (а1) пол неотобранных на ours ниже, чем на early, у %d пар из %d и более: %s (у %d из %d)" % (P_A1_PAIRS, J["a1"][2], mark[J["a1"][0]], J["a1"][1], J["a1"][2]))
    L.append("   (а2) медиана по парам отношения (пол early / пол ours) не ниже %.1f: %s (%s)" % (P_A2_RATIO, mark[J["a2"][0]], _f(J["a2"][1], "%.2f")))
    L.append("   (б) медиана по парам отношения (доход в год ours / early) в пределах %.1f-%.1f: %s (%s)" % (P_B_LO, P_B_HI, mark[J["b"][0]], _f(J["b"][1], "%.2f")))
    L.append("   (в1) процентиль чемпиона на ours не ниже %.0f у %d пар из %d и более: %s (у %d из %d)" % (P_C1_PCT, P_C1_PAIRS, J["c1"][2], mark[J["c1"][0]], J["c1"][1], J["c1"][2]))
    L.append("   (в2) процентиль чемпиона на early не выше %.0f у %d пар из %d и более: %s (у %d из %d)" % (P_C2_PCT, P_C2_PAIRS, J["c2"][2], mark[J["c2"][0]], J["c2"][1], J["c2"][2]))
    L.append("   (г) медиана доли подгонки в логарифме пола (early) в пределах %.1f-%.1f: %s (%s)" % (P_D_LO, P_D_HI, mark[J["d"][0]], _f(J["d"][1], "%.2f")))
    L += ["",
          "ЧИТАТЬ ТАК. 'Эпоха' - разность медиан неотобранных настроек (одни и те же номера на двух лентах); 'подгонка' - остаток разрыва чемпиона. Метод B не использует одного чемпиона: он сравнивает премию",
          "пула кампании над неотобранными на ours (пул отбирали на ours) и на старой эпохе (там он не отбирался). Доли могут быть меньше нуля или больше единицы: это значит, что разрыв по другой причине.",
          "ГРАНИЦА КОРПУСА: пары зависимы (общие валюты и общие события), поэтому медиана по десяти парам - не десять наблюдений; чемпионы early и mid считаны конвейером T-485, чемпион ours в кэше - конвейером T-509,",
          "их числа различаются на 5-10% (EURCAD 0.96 против 0.92); ленты Dukascopy и Робо смешаны с эпохой. ДОЛГ T-576: пол и доход чемпиона early и mid в кэше T-509 не посчитаны; контроль ленты E4 ждёт 'да' на скачивание."]
    return "\n".join(L) + "\n"


def run(write: bool = True, only: str | None = None, cache_dir: str | None = None, portfolio_path: str | None = None, out_path: str | None = None):
    """(text, written). A pair without its fresh cache is skipped and named."""
    cd = cache_dir or CACHE_DIR
    with io.open(portfolio_path or SRC_PORTFOLIO, encoding="utf-8") as f:
        eras = ED.parse_portfolio(f.read())
    res, skipped = {}, []
    for p in sorted(glob.glob(os.path.join(cd, "metrics_fresh_*.json"))):
        sym = os.path.basename(p)[len("metrics_fresh_"):-len(".json")]
        if only and sym != only:
            continue
        with io.open(p, encoding="utf-8") as f:
            fresh = json.load(f)
        pp = os.path.join(cd, "metrics_%s.json" % sym)
        pool = None
        if os.path.exists(pp):
            with io.open(pp, encoding="utf-8") as f:
                pool = json.load(f)
        champs = {e: {"ratio": eras[e]["legs"][sym]["ratio"], "floor": eras[e]["legs"][sym]["floor"]} for e in ERAS if e in eras and sym in eras[e]["legs"]} or None
        if "ours" not in load_cells(fresh)[0]:
            skipped.append(sym)
            continue
        res[sym] = analyse(sym, fresh, pool, champs)
    if not res:
        return "НЕТ ДАННЫХ: ни одной пары с кэшем неотобранных настроек на ours (пропущены %s)\n" % ", ".join(skipped), False
    text = render(res, dt.datetime.now().strftime("%d.%m.%Y %H:%M"))
    if skipped:
        text += "ПРОПУЩЕНЫ (нет эпохи ours в кэше): %s\n" % ", ".join(skipped)
    do_write = write and not only
    if do_write:
        with io.open(out_path or OUT_TXT, "w", encoding="utf-8") as f:
            f.write(text)
    return text, do_write


def _cache(cfgs: dict, a: int, b: int) -> dict:
    """A synthetic metric cache: cfgs = {era: {id: (yearly, income, floor, trades)}}; every era has the window [a, b) of the given length."""
    cells = {}
    for era, d in cfgs.items():
        for cid, (y, inc, flo, tr) in d.items():
            cells["%s|%s|%d|%d" % (cid, era, a, b)] = {"stamp": [1, 2], "m": {"yearly": y, "income": inc, "floor": flo, "trades": tr}}
    return {"v": 2, "cells": cells}


def self_test() -> int:
    import contextlib
    import tempfile
    n = [0]
    bad = []

    def check(cond, msg):
        n[0] += 1
        if not cond:
            bad.append(msg)

    Y = int(YEAR_S)
    # quantile / percentile / formatting helpers
    check(quantile([1.0, 2.0, 3.0, 4.0, 5.0], 0.5) == 3.0 and quantile([5.0, 1.0, 3.0], 0.0) == 1.0 and quantile([5.0, 1.0, 3.0], 1.0) == 5.0, "quantile: median, minimum and maximum of an unsorted list")
    check(abs(quantile([0.0, 10.0], 0.25) - 2.5) < 1e-12 and quantile([7.0], 0.9) == 7.0, "quantile: linear interpolation between two points, a single value is itself")
    check(pct_of(3.0, [1.0, 2.0, 3.0, 4.0]) == 62.5 and pct_of(10.0, [1.0, 2.0]) == 100.0 and pct_of(0.0, [1.0, 2.0]) == 0.0, "pct_of: half of the equal ones, 100 above everything, 0 below everything")
    check(_f(None) == "-" and _f(0.5) == "0.50" and _f(-1e-17, "%+.3f") == "+0.000" and _f(2.0, "%.0f") == "2", "_f: None is a dash, a tiny negative number is a plain zero (no '-0.000')")
    check(_n(1234567.0) == "1 234 567" and _n(-11160.4) == "-11 160", "_n: thousands with a plain space, the sign kept")
    # load_cells
    obj = _cache({"early": {"f_1": (0.1, 100.0, 1000.0, 10), "f_2": (0.3, 300.0, 2000.0, 20)}, "ours": {"f_1": (0.5, 500.0, 500.0, 11), "f_2": (0.7, 700.0, 400.0, 21), "champion": (1.5, 900.0, 300.0, 30)}}, 0, 2 * Y)
    cells, years = load_cells(obj)
    check(set(cells) == {"early", "ours"} and set(cells["ours"]) == {"f_1", "f_2", "champion"} and cells["ours"]["f_2"]["floor"] == 400.0, "load_cells groups the cells by era and id")
    check(abs(years["early"] - 2.0) < 1e-9, "load_cells: years of the window from its epochs (2.0)")
    # era_stats: four settings, one with income exactly zero, one at exactly 0.8
    four = {"a": {"yearly": 0.0, "income": -10.0, "floor": 100.0, "trades": 5}, "b": {"yearly": 0.8, "income": 40.0, "floor": 300.0, "trades": 15},
            "c": {"yearly": 2.0, "income": 80.0, "floor": 500.0, "trades": 25}, "d": {"yearly": 0.5, "income": 0.0, "floor": 200.0, "trades": 10}}
    st = era_stats(four, 2.0)
    check(st["n"] == 4 and abs(st["yearly_med"] - 0.65) < 1e-12 and st["floor_med"] == 250.0 and st["trades_med"] == 12.5 and st["income_yr_med"] == 10.0, "era_stats: medians of the yearly ratio, floor, trades and income per year (4 settings)")
    check(st["profit_share"] == 0.5, "era_stats: a setting with income exactly zero is NOT profitable (2 of 4)")
    check(st["hit_share"] == 0.5, "era_stats: 0.8 itself reaches the target (0.8 and 2.0 of four)")
    check(abs(st["yearly_q10"] - 0.15) < 1e-9 and abs(st["yearly_q90"] - 1.64) < 1e-9, "era_stats: q10 and q90 by linear interpolation (0.15 and 1.64)")
    # paired
    ours = {"i1": {"yearly": 0.5, "floor": 100.0}, "i2": {"yearly": 0.5, "floor": 200.0}, "i3": {"yearly": 0.5, "floor": 300.0}, "i4": {"yearly": 0.5, "floor": 0.0}, "i5": {"yearly": 0.5, "floor": 10.0},
            "i6": {"yearly": 0.5, "floor": 200.0}, "only": {"yearly": 0.5, "floor": 9.0}}
    other = {"i1": {"yearly": 0.1, "floor": 400.0}, "i2": {"yearly": 0.4, "floor": 204.0}, "i3": {"yearly": 0.9, "floor": 150.0}, "i4": {"yearly": 0.0, "floor": 50.0}, "i5": {"yearly": 0.0, "floor": 0.0},
             "i6": {"yearly": 0.2, "floor": 196.0}}
    pr = paired(ours, other)
    check(pr["n"] == 4, "paired: only ids on both eras with a positive floor on both (i4 zero on ours, i5 zero on the other, 'only' dropped)")
    check(pr["smaller"] == 1 and pr["larger"] == 1 and pr["ties"] == 2, "paired: smaller (400 -> 100), larger (150 -> 300), two ties (204 -> 200 is +2%, 196 -> 200 is -2%)")
    check(abs(pr["dyearly_med"] - 0.2) < 1e-12 and abs(pr["lnfloor_med"] - 0.5 * (math.log(204.0 / 200.0) + math.log(196.0 / 200.0))) < 1e-12,
          "paired: the median difference of the yearly ratio (ours - other: 0.4, 0.1, -0.4, 0.3 -> 0.2) and of ln(floor other / floor ours)")
    check(paired({"x": {"yearly": 1.0, "floor": 1.0}}, {"y": {"yearly": 1.0, "floor": 1.0}}) == {"n": 0}, "paired: no common id gives n = 0")
    # gap_row: champion ours 1.5 floor 100, era 0.5 floor 1000; fresh medians ours 0.3 / 200, era 0.1 / 400
    CO, CE = {"ratio": 1.5, "floor": 100.0}, {"ratio": 0.5, "floor": 1000.0}
    FO, FE = {"yearly_med": 0.3, "floor_med": 200.0}, {"yearly_med": 0.1, "floor_med": 400.0}
    g = gap_row(CO, CE, FO, FE, None, None)
    check(abs(g["total"] - 1.0) < 1e-12 and abs(g["era"] - 0.2) < 1e-12 and abs(g["sel"] - 0.8) < 1e-12 and abs(g["share"] - 0.8) < 1e-12, "gap_row: total 1.0 = era 0.2 + selection 0.8, share 0.8")
    check(abs(g["total_lf"] - math.log(10.0)) < 1e-12 and abs(g["era_lf"] - math.log(2.0)) < 1e-12 and abs(g["sel_lf"] - (math.log(10.0) - math.log(2.0))) < 1e-12, "gap_row: the log floor gap ln 10, the era part ln 2, the selection part the rest")
    check(abs(g["share_lf"] - (math.log(10.0) - math.log(2.0)) / math.log(10.0)) < 1e-12, "gap_row: the share of selection in the log floor")
    check(g["share_pool"] is None and g["share_pool_lf"] is None, "gap_row: without pools there is no method B")
    PO, PE = {"yearly_med": 0.9, "floor_med": 100.0}, {"yearly_med": 0.2, "floor_med": 380.0}
    gp = gap_row(CO, CE, FO, FE, PO, PE)
    check(abs(gp["share_pool"] - ((0.9 - 0.3) - (0.2 - 0.1))) < 1e-12, "gap_row method B: premium of the pool on ours (0.6) minus on the era (0.1) over the gap 1.0")
    sel_pool_lf = math.log(200.0 / 100.0) - math.log(400.0 / 380.0)
    check(abs(gp["share_pool_lf"] - sel_pool_lf / math.log(10.0)) < 1e-12, "gap_row method B in the log floor: ln(fresh/pool floor) on ours minus the same on the era, over the gap")
    gz = gap_row(CO, CE, FO, FE, {"yearly_med": 0.9, "floor_med": 0.0}, PE)
    check(gz["share_pool"] is not None and gz["share_pool_lf"] is None, "gap_row: a zero pool floor on ours leaves method B in the log floor empty, the ratio part intact")
    gz2 = gap_row(CO, CE, FO, FE, PO, {"yearly_med": 0.2, "floor_med": 0.0})
    check(gz2["share_pool"] is not None and gz2["share_pool_lf"] is None, "gap_row: a zero pool floor on the era leaves method B in the log floor empty")
    small = gap_row({"ratio": 0.52, "floor": 100.0}, {"ratio": 0.50, "floor": 101.0}, FO, FE, None, None)
    check(small["share"] is None and small["share_lf"] is None, "gap_row: a gap below 0.05 of the ratio or below ln 1.05 of the floor has no share")
    small_pool = gap_row({"ratio": 0.52, "floor": 100.0}, {"ratio": 0.50, "floor": 101.0}, FO, FE, PO, PE)
    check(small_pool["share_pool"] is None and small_pool["share_pool_lf"] is None, "gap_row: a gap too small to share has no share by method B either (ratio and log floor)")
    neg = gap_row(CO, CE, {"yearly_med": 1.8, "floor_med": 20.0}, FE, None, None)
    check(neg["share"] < 0 and neg["share_lf"] < 0, "gap_row: an era effect larger than the gap gives a negative share of selection, not a clipped one")
    for label, args in (("champion floor on ours", ({"ratio": 1.5, "floor": 0.0}, CE, FO, FE)), ("champion floor on the era", (CO, {"ratio": 0.5, "floor": 0.0}, FO, FE)),
                        ("fresh floor on ours", (CO, CE, {"yearly_med": 0.3, "floor_med": 0.0}, FE)), ("fresh floor on the era", (CO, CE, FO, {"yearly_med": 0.1, "floor_med": 0.0}))):
        zf = gap_row(*args, None, None)
        check(zf["total_lf"] is None and zf["share_lf"] is None and zf["share"] is not None, "gap_row: a zero %s leaves the log floor empty and the ratio part intact" % label)
    # classify and med
    check(classify([0.7] * 6 + [0.2] * 4) == "подгонка доминирует" and classify([0.2] * 6 + [0.7] * 4) == "эпоха доминирует" and classify([0.5] * 10) == "смешано", "classify: six pairs above 0.6, six below 0.4, else mixed")
    check(classify([0.7] * 5 + [None] * 5) == "смешано" and classify([0.6] * 10) == "смешано" and classify([0.4] * 10) == "смешано", "classify: None is not counted; exactly 0.6 or 0.4 is not above or below")
    check(classify([0.2] * 5 + [0.7] * 5) == "смешано" and classify([0.7] * 6 + [None] * 4) == "подгонка доминирует", "classify: five below is not six; six above with the rest empty counts")
    check(med([1.0, None, 3.0]) == 2.0 and med([None]) is None, "med: None values are skipped, an empty list gives None")
    # analyse on a synthetic pair
    fresh = _cache({"early": {"f_%d" % i: (0.1 * i, 100.0 * i, 1000.0, 10 + i) for i in range(1, 6)},
                    "ours": {**{"f_%d" % i: (0.2 * i, 100.0 * i, 400.0, 10 + i) for i in range(1, 6)}, "champion": (1.5, 900.0, 100.0, 30)}}, 0, 2 * Y)
    pool = _cache({"early": {"c_%d" % i: (0.3, 100.0, 900.0, 10) for i in range(1, 4)}, "ours": {"c_%d" % i: (0.9, 100.0, 300.0, 10) for i in range(1, 4)}}, 0, 2 * Y)
    CH = {"early": {"ratio": 0.5, "floor": 1000.0}, "ours": {"ratio": 1.6, "floor": 110.0}}
    a = analyse("TEST", fresh, pool, CH)
    check(a["stats"]["ours"]["n"] == 5 and a["stats"]["early"]["n"] == 5, "analyse: the champion cell is not among the unselected")
    check(a["pct"]["ours_cache"] == 100.0 and abs(a["pct"]["ours"] - 100.0) < 1e-9 and a["pct"]["early"] == 90.0, "analyse: the champion is above all five unselected on ours (100); on early it ties the best of five (4 below, 1 equal: 90)")
    check(set(a["gaps"]) == {"early"} and abs(a["gaps"]["early"]["total"] - 1.1) < 1e-12, "analyse: the gap against early only (no mid cells), champion ours 1.6 minus early 0.5")
    check(abs(a["gaps"]["early"]["era"] - (0.6 - 0.3)) < 1e-12, "analyse: the era part is the difference of the medians of the unselected (0.6 on ours, 0.3 on early)")
    check(abs(a["paired"]["early"]["lnfloor_med"] - math.log(1000.0 / 400.0)) < 1e-12 and a["paired"]["early"]["smaller"] == 5, "analyse: paired floors, 1000 -> 400 for all five")
    check(a["pool_stats"]["ours"]["yearly_med"] == 0.9 and abs(a["gaps"]["early"]["share_pool"] - ((0.9 - 0.6) - (0.3 - 0.3)) / 1.1) < 1e-12, "analyse: the pool premium enters method B")
    mid_champ = dict(CH, mid={"ratio": 0.2, "floor": 900.0})
    check(set(analyse("TEST", fresh, pool, mid_champ)["gaps"]) == {"early"}, "analyse: a champion of an era that the caches lack gives no gap")
    pool_mid = _cache({"early": {"c_1": (0.3, 100.0, 900.0, 10)}, "mid": {"c_1": (0.2, 50.0, 700.0, 9), "c_2": (0.4, 90.0, 800.0, 9)}, "ours": {"c_1": (0.9, 100.0, 300.0, 10)}}, 0, 2 * Y)
    am = analyse("TEST", fresh, pool_mid, CH)
    check("mid" in am["pool_stats"] and am["pool_stats"]["mid"]["n"] == 2 and "mid" not in am["stats"] and "mid" not in am["gaps"], "analyse: a pool era that the fresh cache lacks is read with its own window and gives no gap")
    mid_rank = _cache({"early": {"f_%d" % i: (0.1 * i, 100.0 * i, 1000.0, 10 + i) for i in range(1, 6)},
                       "ours": {**{"f_%d" % i: (0.2 * i, 100.0 * i, 400.0, 10 + i) for i in range(1, 6)}, "champion": (0.5, 900.0, 100.0, 30)}}, 0, 2 * Y)
    check(analyse("TEST", mid_rank, None, None)["pct"]["ours_cache"] == 40.0, "analyse: the percentile of the cache champion uses its YEARLY ratio (0.5 among 0.2 0.4 0.6 0.8 1.0 is 40), not its income")
    pool_ours_only = _cache({"ours": {"c_1": (0.9, 100.0, 300.0, 10)}}, 0, 2 * Y)
    ao = analyse("TEST", fresh, pool_ours_only, CH)
    check(ao["gaps"]["early"]["share_pool"] is None and ao["gaps"]["early"]["share_pool_lf"] is None and ao["gaps"]["early"]["share"] is not None,
          "analyse: a pool without the old era gives no method B, method A stays")
    a2 = analyse("TEST", fresh, None, None)
    check(a2["gaps"] == {} and a2["pool_stats"] == {} and "ours_cache" in a2["pct"] and "ours" not in a2["pct"], "analyse: without champions and pool there are no gaps, the cache champion still has a percentile")
    # judge on two synthetic pairs: the second earns twice as much on ours
    fresh2 = _cache({"early": {"f_%d" % i: (0.1 * i, 100.0 * i, 1000.0, 10 + i) for i in range(1, 6)},
                     "ours": {**{"f_%d" % i: (0.2 * i, 200.0 * i, 400.0, 10 + i) for i in range(1, 6)}, "champion": (1.5, 900.0, 100.0, 30)}}, 0, 2 * Y)
    res = {"P1": a, "P2": analyse("P2", fresh2, pool, CH)}
    J = judge(res)
    check(J["a1"] == (False, 2, 2) and J["a2"][0] is True and abs(J["a2"][1] - 2.5) < 1e-12, "judge (а): two pairs have a smaller floor on ours (not the 8 needed), the median floor ratio early / ours is 2.5 (needs 1.8)")
    check(J["b"][0] is True and abs(J["b"][1] - 1.5) < 1e-12, "judge (б): income per year ours / early is 1.0 and 2.0 for the two pairs, the median 1.5, inside 0.6-1.6")
    check(J["c1"] == (False, 2, 2) and J["c2"] == (False, 0, 2), "judge (в): 2 of 2 pairs at the 90th percentile (7 needed); none with early at or below 80")
    check(judge(dict(res, P3=a2))["n_gap_early"] == 2, "judge: a pair without champions does not enter the count of gaps")
    check(J["verdict_early"] == "смешано" and J["n_gap_early"] == 2 and J["verdict_mid"] == "смешано", "judge: with two pairs the verdict is 'mixed', two pairs enter the early count")
    check(abs(J["d"][1] - (a["gaps"]["early"]["share_lf"])) < 1e-12 and J["d"][0] is True, "judge (г): the median share in the log floor, inside 0.2-0.7")
    saved = {k: globals()[k] for k in ("P_A1_PAIRS", "P_A2_RATIO", "P_B_LO", "P_B_HI", "P_C1_PCT", "P_C1_PAIRS", "P_C2_PCT", "P_C2_PAIRS", "P_D_LO", "P_D_HI")}
    try:
        globals().update({"P_A1_PAIRS": 2, "P_A2_RATIO": 2.5, "P_B_LO": 1.5, "P_B_HI": 1.5, "P_C1_PCT": 100.0, "P_C1_PAIRS": 2, "P_C2_PCT": 90.0, "P_C2_PAIRS": 2,
                          "P_D_LO": J["d"][1], "P_D_HI": J["d"][1]})
        Jb = judge(res)
        check(Jb["a1"][0] is True and Jb["a2"][0] is True and Jb["b"][0] is True and Jb["c1"][0] is True and Jb["c2"][0] is True and Jb["d"][0] is True,
              "judge: every threshold is inclusive at its boundary (2 pairs of 2, ratio 2.5, 1.5 inside [1.5, 1.5], percentile 100 and 90, the share inside [d, d])")
    finally:
        globals().update(saved)
    # render: the stamp, the rows with their formats and numbers, the verdict lines
    text = render(res, "01.01.2026 00:00")
    check(any("ПРОИСХОЖДЕНИЕ:" in h for h in text.split("\n")[:8]), "the provenance stamp is in the first 8 lines (T-279)")
    for row in ("   P1       early    5    0.300   0.140   0.460        100%      0%         150      1 000      13",
                "   P1       ours     5    0.600   0.280   0.920        100%     40%         150        400      13",
                "   P1       early    5                         0.300                           0.916                   5       0       0",
                "   P1             100          100      90       -             +0.300  +0.000       -",
                "   P1       early             1.100   0.300     0.800     0.73     0.27           2.207   0.916     1.291     0.58     0.08",
                "   медианы по парам, ours против early (пар 2): доля подгонки в отношении A 0.73, B 0.27; в логарифме пола A 0.58, B 0.08",
                "   медианы по парам, ours против mid: в отношении A -, B -; в логарифме пола A -, B -",
                "(а2) медиана по парам отношения (пол early / пол ours) не ниже 1.8: СБЫЛОСЬ (2.50)",
                "(б) медиана по парам отношения (доход в год ours / early) в пределах 0.6-1.6: СБЫЛОСЬ (1.50)",
                "(г) медиана доли подгонки в логарифме пола (early) в пределах 0.2-0.7: СБЫЛОСЬ (0.58)",
                "(а1) пол неотобранных на ours ниже, чем на early, у 8 пар из 2 и более: ПРОМАХ (у 2 из 2)"):
        check(row in text, "the rendered row is exactly: %s" % row[:70].strip())
    check("доход в год ours / early" in text and "ГРАНИЦА КОРПУСА" in text and "ДОЛГ T-576" in text, "the caveat is a border of the corpus or a debt with a task id (caveat rule)")
    check("доход/пол" not in text, "the words of the table lint are not printed outside the helper")
    # run(): temp caches, only, write, no data
    with tempfile.TemporaryDirectory() as d:
        cd = os.path.join(d, "t509")
        os.makedirs(cd)

        def put(path, o):
            with io.open(path, "w", encoding="utf-8") as f:
                json.dump(o, f)

        put(os.path.join(cd, "metrics_fresh_AAABBB.json"), fresh)
        put(os.path.join(cd, "metrics_AAABBB.json"), pool)
        put(os.path.join(cd, "metrics_fresh_NOOURS.json"), _cache({"early": {"f_1": (0.1, 1.0, 1.0, 1)}}, 0, Y))
        pp = os.path.join(d, "port.txt")
        with io.open(pp, "w", encoding="utf-8") as f:
            f.write(ED._SAMPLE_PORT)
        op = os.path.join(d, "out.txt")
        t1, w1 = run(write=True, cache_dir=cd, portfolio_path=pp, out_path=op)
        with io.open(op, encoding="utf-8") as f:
            wrote = f.read()
        check(w1 is True and wrote == t1 and "ПРОПУЩЕНЫ (нет эпохи ours в кэше): NOOURS" in t1, "run(): writes the report and names the pair without our era")
        check("AAABBB   early" in t1 and "NOOURS" not in t1.split("ПРОПУЩЕНЫ")[0], "run(): the pair with all data is in the tables, the one without our era is not")
        os.remove(op)
        t2, w2 = run(write=True, only="AAABBB", cache_dir=cd, portfolio_path=pp, out_path=op)
        check(w2 is False and not os.path.exists(op) and "AAABBB" in t2, "run(only=...) prints one pair and never writes the report file")
        t2b, w2b = run(write=False, cache_dir=cd, portfolio_path=pp, out_path=op)
        check(w2b is False and not os.path.exists(op) and "AAABBB" in t2b, "run(write=False) writes nothing")
        t3, w3 = run(write=True, only="NOPE", cache_dir=cd, portfolio_path=pp, out_path=op)
        check(w3 is False and t3.startswith("НЕТ ДАННЫХ") and not os.path.exists(op), "run(): no pair at all - no table and no file")
    # main()
    saved_run = globals()["run"]
    try:
        buf = io.StringIO()
        seen = []
        with contextlib.redirect_stdout(buf):
            globals()["run"] = lambda write=True, only=None, **kw: (seen.append((write, only)) or "REPORT\n", write and not only)
            rc_a = main(["--report", "--no-write"])
            rc_b = main(["--report"])
            rc_c = main(["--report", "--pair", "EURCAD"])
        out = buf.getvalue()
        check(rc_a == 0 and rc_b == 0 and rc_c == 0 and seen == [(False, None), (True, None), (True, "EURCAD")], "main(): --no-write and --pair reach run() as the write flag and the pair")
        check(out.count("(записано:") == 1, "main(): the 'written' line only when a file was written")
    finally:
        globals()["run"] = saved_run
    print("t576_selection_share self-test: %s (%d checks)" % ("OK" if not bad else "FAILED", n[0]))
    for b in bad:
        print("  - %s" % b)
    return 1 if bad else 0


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


if __name__ == "__main__":
    sys.exit(main())
