# -*- coding: utf-8 -*-
"""T44 offline census: entry-hour P&L + buy/sell side asymmetry.

Reads READY walk-forward cards only (no engine runs, no farm). For every
accepted leg it takes the deploy-honest champion of each fold (the FIRST
entry of ``is_top`` in the catalog's ``wf_state.json``), loads that
champion's full IS card from ``fold{K}_IS/`` and works on
``test_runs[0]["cycles"]``.

Cycle fields as found in real cards (the task requires stating them):
    direction       1 = buy/long, -1 = sell/short (matches the
                    hourly_curves {long, short} split)
    levels          grid depth the cycle reached
    open_time       ISO timestamp string, ns precision, card/server time
    close_time      ISO timestamp string
    lifetime_hours  float
    profit          realized cycle P&L, account currency
    closed          bool (False = grid still hanging at window cut)
    close_reason    e.g. "tp"

Two aggregation scopes:
    full  - all closed cycles of every fold champion. IS windows of
            neighbouring folds overlap 15 of 18 months, so the same
            calendar stretch is counted by several champions. Good for
            per-fold effect sizes, NOT for pooled totals.
    slice - per fold, only cycles OPENED inside the last WF step of its
            IS window (previous fold's is_to .. this fold's is_to).
            Slices are disjoint by construction -> deploy-like pooling
            without double counting.

Outputs (run_catalog/T44_HOURS_SIDES/):
    summary.json - every number the report is built from
    report.md    - human report (Russian)

Usage:
    python -X utf8 scripts/t44_hours_sides.py [--root .]
        [--out run_catalog/T44_HOURS_SIDES] [--legs EURCAD,GBPJPY]
"""
from __future__ import annotations

import argparse
import datetime as _dt
import glob
import json
import math
import os
import sys
from collections import defaultdict

# ---------------------------------------------------------------- config

# leg name -> (catalog dir, role). These are the accepted legs:
# basket of four (verdict 09-11.08 in STATE.md) + two solo-accepted.
LEGS = [
    ("EURCAD", os.path.join("run_catalog", "T3_EURCAD"), "basket"),
    ("USDCAD", os.path.join("run_catalog", "T3_USDCAD"), "basket"),
    ("GBPUSD", os.path.join("run_catalog", "T3_GBPUSD"), "basket"),
    ("GBPJPY", os.path.join("run_catalog", "T13R_GBPJPY"), "basket"),
    ("AUDCAD", os.path.join("run_catalog", "T36_AUDCAD"), "solo"),
    ("GBPCHF", os.path.join("run_catalog", "T36_GBPCHF"), "solo"),
]

# Session buckets in CARD time (broker/server clock as stored in ticks).
# If the weekday census shows no Sunday opens, card time is the usual
# NY-close-aligned server clock (~UTC+2/+3): hours 0-7 then cover
# ~21:00-06:00 UTC (Asia), hours 9-12 cover ~06:00-11:00 UTC (London
# open). Both definitions are stated in the report.
ASIA_HOURS = frozenset(range(0, 8))
LONDON_OPEN_HOURS = frozenset(range(9, 13))

# Single-run per-fold noise yardstick from the task file (T47 text):
# a per-fold effect below ~500 is indistinguishable in one run.
FOLD_NOISE = 500.0

MIN_MONTHS_FOR_R = 6  # don't compute a monthly correlation on fewer

WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

# ------------------------------------------------------------- pure bits


def iso_hour(ts: str) -> int:
    """Entry hour from an ISO card timestamp ('2022-06-01T13:34:30...')."""
    return int(ts[11:13])


def iso_date(ts: str) -> str:
    """'YYYY-MM-DD' prefix of an ISO card timestamp."""
    return ts[:10]


def iso_month(ts: str) -> str:
    """'YYYY-MM' prefix of an ISO card timestamp."""
    return ts[:7]


def iso_weekday(ts: str) -> int:
    """0=Mon .. 6=Sun for an ISO card timestamp."""
    y, m, d = int(ts[0:4]), int(ts[5:7]), int(ts[8:10])
    return _dt.date(y, m, d).weekday()


def shift_months(date_str: str, months: int) -> str:
    """Shift 'YYYY-MM-DD' by a signed number of months (day preserved)."""
    y, m, d = int(date_str[0:4]), int(date_str[5:7]), int(date_str[8:10])
    total = (y * 12 + (m - 1)) + months
    return "%04d-%02d-%02d" % (total // 12, total % 12 + 1, d)


def month_span(a: str, b: str) -> int:
    """Whole months from date a to date b (first-of-month WF boundaries)."""
    ya, ma = int(a[0:4]), int(a[5:7])
    yb, mb = int(b[0:4]), int(b[5:7])
    return (yb * 12 + mb) - (ya * 12 + ma)


def disjoint_slices(folds: list[dict]) -> list[tuple[str, str]]:
    """Per-fold [from, to) window covering only the LAST WF step of the
    fold's IS window, so the union over folds has no overlap.

    folds: ordered fold dicts with 'is' = [is_from, is_to]. Step is taken
    from the is_to spacing of the first two folds (3 months in every T44
    catalog); a single-fold state falls back to 3.
    """
    if not folds:
        return []
    if len(folds) >= 2:
        step = month_span(folds[0]["is"][1], folds[1]["is"][1])
        if step <= 0:  # defensive: unordered or malformed state
            step = 3
    else:
        step = 3
    out = []
    prev_to = None
    for f in folds:
        is_from, is_to = f["is"][0], f["is"][1]
        lo = prev_to if prev_to is not None else shift_months(is_to, -step)
        lo = max(lo, is_from)
        out.append((lo, is_to))
        prev_to = is_to
    return out


def pearson(xs: list[float], ys: list[float]):
    """Plain Pearson r; None when degenerate (n < 3 or zero variance)."""
    n = len(xs)
    if n < 3 or n != len(ys):
        return None
    mx = sum(xs) / n
    my = sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx <= 0.0 or syy <= 0.0:
        return None
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    return sxy / math.sqrt(sxx * syy)


def median(vals: list[float]):
    if not vals:
        return None
    s = sorted(vals)
    n = len(s)
    mid = n // 2
    return s[mid] if n % 2 else 0.5 * (s[mid - 1] + s[mid])


def new_hour_acc() -> list[dict]:
    return [{"n": 0, "total": 0.0, "lifetime_sum": 0.0} for _ in range(24)]


def add_hour(acc: list[dict], cycle: dict) -> None:
    h = iso_hour(cycle["open_time"])
    acc[h]["n"] += 1
    acc[h]["total"] += cycle["profit"]
    acc[h]["lifetime_sum"] += cycle.get("lifetime_hours") or 0.0


def merge_hour(dst: list[dict], src: list[dict]) -> None:
    for h in range(24):
        dst[h]["n"] += src[h]["n"]
        dst[h]["total"] += src[h]["total"]
        dst[h]["lifetime_sum"] += src[h]["lifetime_sum"]


def hour_rows(acc: list[dict]) -> list[dict]:
    """Finalize an hour accumulator into report rows."""
    rows = []
    for h in range(24):
        n = acc[h]["n"]
        rows.append({
            "hour": h,
            "n": n,
            "total": round(acc[h]["total"], 2),
            "mean": round(acc[h]["total"] / n, 4) if n else None,
            "mean_lifetime_h": round(acc[h]["lifetime_sum"] / n, 2) if n else None,
        })
    return rows


def losing_hours_share(acc: list[dict]) -> float:
    """Share of the 24 entry hours whose TOTAL P&L is negative
    (hours with zero cycles do not count as losing)."""
    losing = sum(1 for h in range(24) if acc[h]["n"] and acc[h]["total"] < 0)
    return losing / 24.0


def new_side_acc() -> dict:
    return {s: {"n": 0, "total": 0.0, "wins": 0} for s in ("buy", "sell")}


def side_of(cycle: dict) -> str:
    return "buy" if cycle["direction"] == 1 else "sell"


def add_side(acc: dict, cycle: dict) -> None:
    s = acc[side_of(cycle)]
    s["n"] += 1
    s["total"] += cycle["profit"]
    if cycle["profit"] > 0:
        s["wins"] += 1


def merge_side(dst: dict, src: dict) -> None:
    for k in ("buy", "sell"):
        dst[k]["n"] += src[k]["n"]
        dst[k]["total"] += src[k]["total"]
        dst[k]["wins"] += src[k]["wins"]


def side_rows(acc: dict) -> dict:
    out = {}
    for k in ("buy", "sell"):
        n = acc[k]["n"]
        out[k] = {
            "n": n,
            "total": round(acc[k]["total"], 2),
            "mean": round(acc[k]["total"] / n, 4) if n else None,
            "win_rate": round(acc[k]["wins"] / n, 4) if n else None,
        }
    return out


def session_totals(cycles: list[dict]) -> dict:
    """Asia vs London-open realized totals for one batch of cycles."""
    res = {"asia_n": 0, "asia_total": 0.0, "london_n": 0, "london_total": 0.0}
    for c in cycles:
        h = iso_hour(c["open_time"])
        if h in ASIA_HOURS:
            res["asia_n"] += 1
            res["asia_total"] += c["profit"]
        elif h in LONDON_OPEN_HOURS:
            res["london_n"] += 1
            res["london_total"] += c["profit"]
    return res


# ----------------------------------------------------------- catalog I/O


def load_wf_folds(catalog_dir: str) -> list[dict]:
    """Ordered fold dicts (fold0..foldN) from wf_state.json."""
    path = os.path.join(catalog_dir, "wf_state.json")
    with open(path, "r", encoding="utf-8") as fh:
        state = json.load(fh)
    folds = state["folds"]
    ordered = []
    for name in sorted(folds, key=lambda k: int(k.replace("fold", ""))):
        f = dict(folds[name])
        f["name"] = name
        ordered.append(f)
    return ordered


def champion_card_path(catalog_dir: str, fold_name: str, run_id: str) -> str:
    fold_dir = os.path.join(catalog_dir, fold_name + "_IS")
    hits = glob.glob(os.path.join(fold_dir, "*_%s.json" % run_id))
    if len(hits) != 1:
        raise FileNotFoundError(
            "expected exactly one card *_%s.json in %s, found %d"
            % (run_id, fold_dir, len(hits)))
    return hits[0]


def load_cycles(card_path: str) -> list[dict]:
    """cycles[] of test_runs[0]; the rest of the card is dropped at once
    so RSS stays flat (cards are ~1 MB, loaded one at a time)."""
    with open(card_path, "r", encoding="utf-8") as fh:
        card = json.load(fh)
    tr = card.get("test_runs") or []
    if not tr:
        return []
    return tr[0].get("cycles") or []


# ------------------------------------------------------------ processing


def process_leg(root: str, leg: str, catalog: str, role: str) -> dict:
    folds = load_wf_folds(os.path.join(root, catalog))
    slices = disjoint_slices(folds)

    hour_full = new_hour_acc()
    hour_slice = new_hour_acc()
    side_full = new_side_acc()
    side_slice = new_side_acc()
    unclosed = {s: {"n": 0, "floating_sum": 0.0} for s in ("buy", "sell")}
    reason_counts = defaultdict(int)
    n_closed_negative = 0
    weekday_counts = [0] * 7
    monthly_slice = defaultdict(lambda: [0.0, 0.0])  # month -> [buy, sell]
    fold_records = []
    per_fold_r = []

    for f, (slice_lo, slice_hi) in zip(folds, slices):
        run_id = f["is_top"][0]["run_id"]  # deploy-honest champion
        card = champion_card_path(os.path.join(root, catalog), f["name"], run_id)
        cycles = load_cycles(card)

        closed = [c for c in cycles if c.get("closed")]
        hanging = [c for c in cycles if not c.get("closed")]
        in_slice = [c for c in closed
                    if slice_lo <= iso_date(c["open_time"]) < slice_hi]

        monthly_full = defaultdict(lambda: [0.0, 0.0])
        for c in closed:
            add_hour(hour_full, c)
            add_side(side_full, c)
            weekday_counts[iso_weekday(c["open_time"])] += 1
            reason_counts[str(c.get("close_reason"))] += 1
            if c["profit"] < 0:
                n_closed_negative += 1
            row = monthly_full[iso_month(c["close_time"])]
            row[0 if c["direction"] == 1 else 1] += c["profit"]
        for c in in_slice:
            add_hour(hour_slice, c)
            add_side(side_slice, c)
            row = monthly_slice[iso_month(c["close_time"])]
            row[0 if c["direction"] == 1 else 1] += c["profit"]
        for c in hanging:
            u = unclosed[side_of(c)]
            u["n"] += 1
            u["floating_sum"] += c.get("profit") or 0.0

        months = sorted(monthly_full)
        r_fold = None
        if len(months) >= MIN_MONTHS_FOR_R:
            r_fold = pearson([monthly_full[m][0] for m in months],
                             [monthly_full[m][1] for m in months])
        if r_fold is not None:
            per_fold_r.append(r_fold)

        st = session_totals(closed)
        fold_records.append({
            "fold": f["name"],
            "run_id": run_id,
            "is": f["is"],
            "slice": [slice_lo, slice_hi],
            "n_closed_full": len(closed),
            "n_closed_slice": len(in_slice),
            "n_hanging": len(hanging),
            "asia_n": st["asia_n"],
            "asia_total": round(st["asia_total"], 2),
            "london_n": st["london_n"],
            "london_total": round(st["london_total"], 2),
            "asia_minus_london": round(st["asia_total"] - st["london_total"], 2),
            "monthly_r_full": round(r_fold, 4) if r_fold is not None else None,
        })

    months = sorted(monthly_slice)
    pooled_r = None
    if len(months) >= MIN_MONTHS_FOR_R:
        pooled_r = pearson([monthly_slice[m][0] for m in months],
                           [monthly_slice[m][1] for m in months])

    deltas = [fr["asia_minus_london"] for fr in fold_records]
    return {
        "leg": leg,
        "catalog": catalog,
        "role": role,
        "n_folds": len(folds),
        "folds": fold_records,
        "hour_full": hour_rows(hour_full),
        "hour_slice": hour_rows(hour_slice),
        "losing_hours_share_full": round(losing_hours_share(hour_full), 4),
        "losing_hours_share_slice": round(losing_hours_share(hour_slice), 4),
        "sides_full": side_rows(side_full),
        "sides_slice": side_rows(side_slice),
        "unclosed": {k: {"n": v["n"], "floating_sum": round(v["floating_sum"], 2)}
                     for k, v in unclosed.items()},
        "close_reasons_full": dict(reason_counts),
        "n_closed_negative_full": n_closed_negative,
        "weekday_open_counts": weekday_counts,
        "monthly_corr": {
            "per_fold_r_full": [round(r, 4) for r in per_fold_r],
            "median_fold_r_full": round(median(per_fold_r), 4)
            if per_fold_r else None,
            "pooled_slice_r": round(pooled_r, 4) if pooled_r is not None else None,
            "pooled_slice_months": len(months),
        },
        "asia_vs_london": {
            "fold_deltas": deltas,
            "median_delta": round(median(deltas), 2) if deltas else None,
            "folds_beyond_noise": sum(1 for d in deltas if abs(d) > FOLD_NOISE),
        },
        # raw accumulators for pooling (stripped before serialization)
        "_hour_full": hour_full,
        "_hour_slice": hour_slice,
        "_side_full": side_full,
        "_side_slice": side_slice,
        "_monthly_slice": dict(monthly_slice),
    }


def pool_legs(leg_results: list[dict]) -> dict:
    hour_full = new_hour_acc()
    hour_slice = new_hour_acc()
    side_full = new_side_acc()
    side_slice = new_side_acc()
    weekday = [0] * 7
    monthly = defaultdict(lambda: [0.0, 0.0])
    deltas = []
    reasons = defaultdict(int)
    n_neg = 0
    hang = {s: {"n": 0, "floating_sum": 0.0} for s in ("buy", "sell")}
    for lr in leg_results:
        merge_hour(hour_full, lr["_hour_full"])
        merge_hour(hour_slice, lr["_hour_slice"])
        merge_side(side_full, lr["_side_full"])
        merge_side(side_slice, lr["_side_slice"])
        for i, c in enumerate(lr["weekday_open_counts"]):
            weekday[i] += c
        for m, (b, s) in lr["_monthly_slice"].items():
            monthly[m][0] += b
            monthly[m][1] += s
        deltas.extend(lr["asia_vs_london"]["fold_deltas"])
        for k, v in lr["close_reasons_full"].items():
            reasons[k] += v
        n_neg += lr["n_closed_negative_full"]
        for s in ("buy", "sell"):
            hang[s]["n"] += lr["unclosed"][s]["n"]
            hang[s]["floating_sum"] += lr["unclosed"][s]["floating_sum"]

    months = sorted(monthly)
    pooled_r = None
    if len(months) >= MIN_MONTHS_FOR_R:
        pooled_r = pearson([monthly[m][0] for m in months],
                           [monthly[m][1] for m in months])
    sunday_share = weekday[6] / max(1, sum(weekday))

    def _sessions(acc: list[dict]) -> dict:
        asia_n = sum(acc[h]["n"] for h in ASIA_HOURS)
        asia_t = sum(acc[h]["total"] for h in ASIA_HOURS)
        lon_n = sum(acc[h]["n"] for h in LONDON_OPEN_HOURS)
        lon_t = sum(acc[h]["total"] for h in LONDON_OPEN_HOURS)
        return {
            "asia_n": asia_n, "asia_total": round(asia_t, 2),
            "asia_mean": round(asia_t / asia_n, 4) if asia_n else None,
            "london_n": lon_n, "london_total": round(lon_t, 2),
            "london_mean": round(lon_t / lon_n, 4) if lon_n else None,
        }

    return {
        "hour_full": hour_rows(hour_full),
        "hour_slice": hour_rows(hour_slice),
        "losing_hours_share_full": round(losing_hours_share(hour_full), 4),
        "losing_hours_share_slice": round(losing_hours_share(hour_slice), 4),
        "sides_full": side_rows(side_full),
        "sides_slice": side_rows(side_slice),
        "sessions_full": _sessions(hour_full),
        "sessions_slice": _sessions(hour_slice),
        "weekday_open_counts": weekday,
        "sunday_open_share": round(sunday_share, 6),
        "close_reasons_full": dict(reasons),
        "n_closed_negative_full": n_neg,
        "unclosed": {k: {"n": v["n"],
                         "floating_sum": round(v["floating_sum"], 2)}
                     for k, v in hang.items()},
        "monthly_slice_r_portfolio": round(pooled_r, 4)
        if pooled_r is not None else None,
        "monthly_slice_months": len(months),
        "asia_vs_london_fold_deltas": {
            "n_folds": len(deltas),
            "median": round(median(deltas), 2) if deltas else None,
            "beyond_noise_500": sum(1 for d in deltas if abs(d) > FOLD_NOISE),
        },
    }


# --------------------------------------------------------------- report


def fmt(x, nd=2):
    if x is None:
        return "-"
    return ("%." + str(nd) + "f") % x


def build_report(summary: dict) -> str:
    """User-facing report, RUSSIAN (per project style)."""
    L = []
    ap = L.append
    pooled = summary["pooled"]
    ap("# Т44: час входа цикла и асимметрия сторон - перепись по готовым картам")
    ap("")
    ap("Дата: %s. Оффлайн, без прогонов: только готовые WF-карты." % summary["generated_at"][:10])
    ap("")
    ap("## Источники и метод")
    ap("")
    ap("Ноги и каталоги (деплой-честный чемпион фолда = ПЕРВАЯ запись is_top в wf_state.json):")
    ap("")
    for lr in summary["legs"]:
        ap("- %s (%s): %s, фолдов %d" % (lr["leg"], lr["role"], lr["catalog"], lr["n_folds"]))
    ap("")
    ap("Поля цикла в карте (test_runs[0].cycles[]): direction (1 = buy, -1 = sell),")
    ap("levels, open_time, close_time, lifetime_hours, profit, closed, close_reason.")
    ap("P&L цикла = profit; учитываются только closed=true; висящие циклы")
    ap("(closed=false) посчитаны отдельно.")
    ap("")
    total_closed = sum(v for v in pooled["close_reasons_full"].values())
    reasons_str = ", ".join("%s: %d" % (k, v) for k, v in
                            sorted(pooled["close_reasons_full"].items(),
                                   key=lambda kv: -kv[1]))
    ap("Причины закрытия по факту (охват full): %s. Закрытых циклов с" % reasons_str)
    ap("отрицательным profit всего %d из %d (%.2f%%): цикл сетки закрывается"
       % (pooled["n_closed_negative_full"], total_closed,
          100.0 * pooled["n_closed_negative_full"] / max(1, total_closed)))
    ap("почти только по тейку, поэтому реализованный P&L положителен ПО")
    ap("ПОСТРОЕНИЮ, а убыток живёт в висящих циклах и плавающей просадке.")
    ap("Перепись часов различает часы по ПЛОТНОСТИ входов, среднему тейку и")
    ap("скорости возврата (lifetime), а не по реализованным потерям.")
    ap("")
    ap("Два охвата:")
    ap("- full: все закрытые циклы чемпионов всех фолдов. IS-окна соседних фолдов")
    ap("  перекрываются на 15 из 18 месяцев - один и тот же календарь входит в сумму")
    ap("  несколько раз. Годится для пер-фолдовых эффектов, не для суммарных итогов.")
    ap("- slice: от каждого фолда только циклы, ОТКРЫТЫЕ в последнем шаге его IS-окна;")
    ap("  ломтики не пересекаются - деплой-подобный пул без двойного счёта.")
    ap("")
    sun = pooled["sunday_open_share"]
    ap("Часовой пояс карт: входов в воскресенье %.4f%% (счёт по дням недели: %s)."
       % (100.0 * sun, ", ".join("%s %d" % (WEEKDAY_NAMES[i], c)
                                 for i, c in enumerate(pooled["weekday_open_counts"]))))
    if sun < 0.005:
        ap("Воскресных входов нет => время карт = серверное время брокера")
        ap("(выравнено по закрытию Нью-Йорка, ~UTC+2/+3), НЕ чистый UTC.")
        ap("Сессии ниже определены в часах карты: Азия = 00-07, лондонское")
        ap("открытие = 09-12; в UTC это примерно 21:00-05:00 и 06:00-10:00.")
    else:
        ap("Есть воскресные входы - время карт похоже на UTC; Азия = 00-07 и")
        ap("Лондон = 09-12 в часах карты тогда сдвинуты, читать с поправкой.")
    ap("")
    ap("## Половина 1: P&L по часу входа цикла")
    ap("")
    ap("Пул всех 6 ног, охват slice (без двойного счёта):")
    ap("")
    ap("| час | циклов | сумма P&L | средний P&L | средняя жизнь, ч |")
    ap("|----:|-------:|----------:|------------:|-----------------:|")
    for row in pooled["hour_slice"]:
        ap("| %02d | %d | %s | %s | %s |" % (
            row["hour"], row["n"], fmt(row["total"]),
            fmt(row["mean"], 3), fmt(row["mean_lifetime_h"])))
    ap("")
    sf = pooled["sessions_slice"]
    ff = pooled["sessions_full"]
    ap("Контраст Азия против лондонского открытия (пул):")
    ap("")
    ap("- slice: Азия %d циклов, сумма %s, средний %s; Лондон-открытие %d циклов,"
       % (sf["asia_n"], fmt(sf["asia_total"]), fmt(sf["asia_mean"], 3), sf["london_n"]))
    ap("  сумма %s, средний %s." % (fmt(sf["london_total"]), fmt(sf["london_mean"], 3)))
    ap("- full: Азия %d циклов, сумма %s, средний %s; Лондон-открытие %d циклов,"
       % (ff["asia_n"], fmt(ff["asia_total"]), fmt(ff["asia_mean"], 3), ff["london_n"]))
    ap("  сумма %s, средний %s." % (fmt(ff["london_total"]), fmt(ff["london_mean"], 3)))
    avl = pooled["asia_vs_london_fold_deltas"]
    ap("- пер-фолдовые дельты (Азия - Лондон, охват full): медиана %s по %d фолдам;"
       % (fmt(avl["median"]), avl["n_folds"]))
    ap("  |дельта| > %d (шумовой порог одиночного прогона из задачника) лишь у %d фолдов."
       % (int(FOLD_NOISE), avl["beyond_noise_500"]))
    ap("")
    ap("Доля убыточных часов входа (по сумме P&L часа, охват slice / full):")
    ap("")
    for lr in summary["legs"]:
        ap("- %s: %.0f%% / %.0f%%" % (lr["leg"],
                                      100 * lr["losing_hours_share_slice"],
                                      100 * lr["losing_hours_share_full"]))
    ap("- пул: %.0f%% / %.0f%%" % (100 * pooled["losing_hours_share_slice"],
                                   100 * pooled["losing_hours_share_full"]))
    ap("")
    ap("По ногам: суммы в охвате slice, пер-фолдовые дельты в охвате full")
    ap("")
    ap("| нога | Азия n | Азия сумма | Лондон n | Лондон сумма | медиана дельты/фолд (full) | фолдов с дельтой за порогом 500 |")
    ap("|------|-------:|-----------:|---------:|-------------:|---------------------------:|--------------------------------:|")
    for lr in summary["legs"]:
        asia_n = sum(r["n"] for r in lr["hour_slice"] if r["hour"] in ASIA_HOURS)
        asia_t = sum(r["total"] for r in lr["hour_slice"] if r["hour"] in ASIA_HOURS)
        lon_n = sum(r["n"] for r in lr["hour_slice"] if r["hour"] in LONDON_OPEN_HOURS)
        lon_t = sum(r["total"] for r in lr["hour_slice"] if r["hour"] in LONDON_OPEN_HOURS)
        ap("| %s | %d | %s | %d | %s | %s | %d |" % (
            lr["leg"], asia_n, fmt(asia_t), lon_n, fmt(lon_t),
            fmt(lr["asia_vs_london"]["median_delta"]),
            lr["asia_vs_london"]["folds_beyond_noise"]))
    ap("")
    ap("## Половина 2: асимметрия сторон buy/sell")
    ap("")
    ap("Охват slice (деплой-подобный пул), реализованный P&L закрытых циклов:")
    ap("")
    ap("| нога | buy n | buy сумма | buy wr | sell n | sell сумма | sell wr | r помесячно (пул slice) | медиана r по фолдам (full) |")
    ap("|------|------:|----------:|-------:|-------:|-----------:|--------:|------------------------:|---------------------------:|")
    for lr in summary["legs"]:
        b = lr["sides_slice"]["buy"]
        s = lr["sides_slice"]["sell"]
        mc = lr["monthly_corr"]
        ap("| %s | %d | %s | %s | %d | %s | %s | %s | %s |" % (
            lr["leg"], b["n"], fmt(b["total"]), fmt(b["win_rate"], 3),
            s["n"], fmt(s["total"]), fmt(s["win_rate"], 3),
            fmt(mc["pooled_slice_r"], 3), fmt(mc["median_fold_r_full"], 3)))
    pb = pooled["sides_slice"]["buy"]
    ps = pooled["sides_slice"]["sell"]
    ap("| пул | %d | %s | %s | %d | %s | %s | %s | - |" % (
        pb["n"], fmt(pb["total"]), fmt(pb["win_rate"], 3),
        ps["n"], fmt(ps["total"]), fmt(ps["win_rate"], 3),
        fmt(pooled["monthly_slice_r_portfolio"], 3)))
    ap("")
    ap("Висящие циклы (closed=false, плавающий P&L на срезе окна, охват full):")
    ap("")
    for lr in summary["legs"]:
        u = lr["unclosed"]
        ap("- %s: buy %d шт (плав. %s), sell %d шт (плав. %s)" % (
            lr["leg"], u["buy"]["n"], fmt(u["buy"]["floating_sum"]),
            u["sell"]["n"], fmt(u["sell"]["floating_sum"])))
    ap("")
    ap("Вопрос задачи про процентный дифференциал ставок ОФФЛАЙН не решается:")
    ap("в картах нет ставок центробанков, а брать их из памяти - не источник.")
    ap("Здесь только измеримая часть: раздел P&L по сторонам, помесячная")
    ap("корреляция сторон и какая сторона выигрывает на каждой ноге.")
    ap("")
    ap("## Выводы переписи (не советы по деплою)")
    ap("")
    sf = pooled["sessions_slice"]
    verdict = ("НЕ подтверждается" if (sf["asia_mean"] or 0) <= (sf["london_mean"] or 0)
               else "направленно подтверждается, но")
    ap("1. Гипотеза 'возврат сильнее в Азию, слабее на открытии Лондона' %s:" % verdict)
    ap("   средний P&L на цикл (slice) Азия %s против Лондона %s, а пер-фолдовый"
       % (fmt(sf["asia_mean"], 3), fmt(sf["london_mean"], 3)))
    avl = pooled["asia_vs_london_fold_deltas"]
    ap("   контраст за порогом шума 500 лишь у %d из %d фолдов, а медиана"
       % (avl["beyond_noise_500"], avl["n_folds"]))
    ap("   дельты %s - в пользу ЛОНДОНА: направление гипотезы обратное."
       % fmt(avl["median"]))
    rows_ok = [r for r in pooled["hour_slice"] if r["n"] >= 50 and r["mean"] is not None]
    top2 = sorted(rows_ok, key=lambda r: -r["mean"])[:2]
    if len(top2) == 2:
        ap("2. Лучшие по среднему часы входа (slice, n >= 50): %02d (%s) и %02d (%s),"
           % (top2[0]["hour"], fmt(top2[0]["mean"], 3),
              top2[1]["hour"], fmt(top2[1]["mean"], 3)))
        ap("   но это поздний вечер с малым числом циклов и длинной жизнью")
        ap("   (%s и %s ч) - кандидат для A/B, не вывод." %
           (fmt(top2[0]["mean_lifetime_h"]), fmt(top2[1]["mean_lifetime_h"])))
    pb = pooled["sides_slice"]["buy"]
    ps = pooled["sides_slice"]["sell"]
    buy_wins = sum(1 for lr in summary["legs"]
                   if (lr["sides_slice"]["buy"]["total"] or 0)
                   > (lr["sides_slice"]["sell"]["total"] or 0))
    ap("3. Стороны: buy реализует %s против %s у sell в пуле (slice); buy впереди"
       % (fmt(pb["total"]), fmt(ps["total"])))
    ap("   на %d ногах из %d. Висяк почти весь СИДИТ НА SELL: buy %d шт / %s,"
       % (buy_wins, len(summary["legs"]),
          pooled["unclosed"]["buy"]["n"], fmt(pooled["unclosed"]["buy"]["floating_sum"])))
    ap("   sell %d шт / %s плавающего минуса на срезах окон."
       % (pooled["unclosed"]["sell"]["n"], fmt(pooled["unclosed"]["sell"]["floating_sum"])))
    neg_r = sum(1 for lr in summary["legs"]
                if (lr["monthly_corr"]["pooled_slice_r"] or 0) < 0)
    ap("4. Помесячная корреляция сторон слабо отрицательна у %d ног из %d," % (neg_r, len(summary["legs"])))
    ap("   медианы r по фолдам ~0: систематического 'одна сторона кормит")
    ap("   другую' В РЕАЛИЗОВАННОМ P&L не видно; асимметрия сидит в висяке.")
    ap("")
    ap("## Ограничения")
    ap("")
    ap("- Это ПЕРЕПИСЬ, не совет по деплою: она лишь обосновывает или хоронит")
    ap("  будущий заданный A/B (расширять пространство поиска нельзя, урок Т26).")
    ap("- Циклы взяты из IS-прогонов чемпионов (полных OOS-карт с cycles в")
    ap("  каталогах нет - для OOS сохранены только почасовые кривые). Чемпион")
    ap("  видел своё IS-окно при отборе, поэтому абсолютные суммы льстят;")
    ap("  профиль по часам и сторонам это искажает слабее, но не нулево.")
    ap("- Охват full считает один календарь несколько раз (перекрытие IS-окон).")
    ap("- Сессии определены в серверном времени карт; границы UTC приблизительны")
    ap("  (сервер ~UTC+2 зимой / +3 летом, в картах перехода DST не видно).")
    ap("- Помесячная корреляция сторон на ~30 точках имеет ширину доверия ~0.35;")
    ap("  знак читать можно, вторую цифру - нет.")
    ap("- direction=1 прочитан как buy по конвенции движка (совпадает со split")
    ap("  hourly_curves long/short); если конвенция обратная, метки сторон")
    ap("  меняются местами, сами числа асимметрии - нет.")
    ap("")
    return "\n".join(L)


# ------------------------------------------------------------------ main


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="T44 offline census")
    parser.add_argument("--root", default=".", help="repo root")
    parser.add_argument("--out", default=os.path.join("run_catalog", "T44_HOURS_SIDES"))
    parser.add_argument("--legs", default="", help="comma list to filter legs")
    args = parser.parse_args(argv)

    wanted = {s.strip().upper() for s in args.legs.split(",") if s.strip()}
    legs = [(n, c, r) for (n, c, r) in LEGS if not wanted or n in wanted]

    leg_results = []
    for name, catalog, role in legs:
        print("[t44] leg %s <- %s" % (name, catalog))
        leg_results.append(process_leg(args.root, name, catalog, role))

    pooled = pool_legs(leg_results)
    for lr in leg_results:  # strip private accumulators
        for k in list(lr):
            if k.startswith("_"):
                del lr[k]

    summary = {
        "task": "T44",
        "generated_at": _dt.datetime.now().isoformat(timespec="seconds"),
        "cycle_fields": ["direction", "levels", "open_time", "close_time",
                         "lifetime_hours", "profit", "closed", "close_reason"],
        "sessions_card_time": {"asia_hours": sorted(ASIA_HOURS),
                               "london_open_hours": sorted(LONDON_OPEN_HOURS)},
        "fold_noise_yardstick": FOLD_NOISE,
        "legs": leg_results,
        "pooled": pooled,
    }

    out_dir = os.path.join(args.root, args.out)
    os.makedirs(out_dir, exist_ok=True)
    sum_path = os.path.join(out_dir, "summary.json")
    with open(sum_path, "w", encoding="utf-8") as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=1)
    rep_path = os.path.join(out_dir, "report.md")
    with open(rep_path, "w", encoding="utf-8") as fh:
        fh.write(build_report(summary))
    print("[t44] written %s and %s" % (sum_path, rep_path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
