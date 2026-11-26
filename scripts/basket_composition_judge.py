# -*- coding: utf-8 -*-
"""T60 directions 1+3: offline combinatorial judge of basket COMPOSITIONS.

Direction 1 (combinatorial search of compositions). Enumerate ALL subsets
of size 2..N of the accepted legs and judge every one on the FULL shared
history of saved per-leg hourly floating curves: total realized champion
income, joint hourly floating minimum (sum of per-leg floating_min aligned
by hour - the same construction as scripts/joint_drawdown.py), the
income/|joint floating min| ratio, worst month and worst fold. Rank by the
ratio. BINDING LESSON OF T52: composition choice does NOT transfer forward
(train-best == test-best 0/7, median pick percentile 46%), so this tool
judges STATIC compositions on full history and never retrains anything;
gaps between neighbouring compositions are compared against the T52 noise
IQR (~1.1) - a smaller gap is a tie and is reported as such.

Direction 3 (CADCHF-class). For every REJECTED leg (solo gates said no)
correlate its floating curve against each top composition's curve inside
the composition's WORST hours (worst-tail selection in the spirit of
scripts/excursion_census.py episode triggers). A candidate that is
anti-correlated exactly where the basket suffers has never been judged BY
THE BASKET - it is flagged as a candidate for that separate trial, nothing
more (this screen is not an admission).

Capital floor per composition follows the 10.08 method as recorded in the
STATE.md 11.08 header for the 4-leg basket (float -4641 + margin 677 +
reserve, x1.25; the Alfa verdict applies the same arithmetic:
(4641 + 8460) x 1.25 = ~16400):

    floor = (|joint floating min| + margin peak) * 1.25

where margin peak is the hourly peak of summed per-leg margin_close if the
curves carry it, else n_legs * --margin-per-leg (documented default
169.25 = 677/4, the per-leg share of the 4-leg reference margin).

Data: run_catalog/<RUN>/wf_state.json -> folds -> is_top[0] champion ->
oos_rows.oos_net_liq (deploy-honest realized fold result) and
<fold>_OOS_curves/<run_id>.json -> hour_epoch / floating_min / margin_close.
The loader is a tolerant copy of scripts/basket_walk_forward.py::load_leg +
scripts/joint_drawdown.py::leg_curves (see load_leg_curves docstring for
why it is copied, not imported).

Wave-1 legs (T58_EURGBP/T58_EURCHF/T58_GBPCAD/T58_NZDCAD) are still
computing: when their curves are complete, including them is a single
re-run with --accepted extended by the new run names.

    python -X utf8 scripts/basket_composition_judge.py
    python -X utf8 scripts/basket_composition_judge.py --accepted \
        T3_EURCAD T3_USDCAD T3_GBPUSD T13R_GBPJPY T36_AUDCAD T36_GBPCHF \
        T58_EURGBP T58_EURCHF T58_GBPCAD T58_NZDCAD
"""
from __future__ import annotations

import argparse
import itertools
import json
import os
from datetime import datetime, timezone

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Accepted legs as of the STATE.md 09-11.08 header: the 4-leg basket
# (EURCAD, USDCAD, GBPUSD, GBPJPY) + solo-accepted AUDCAD and GBPCHF.
DEFAULT_ACCEPTED = [
    "T3_EURCAD", "T3_USDCAD", "T3_GBPUSD", "T13R_GBPJPY",
    "T36_AUDCAD", "T36_GBPCHF",
]
# Rejected legs (solo gates / verdicts 09-11.08): CADJPY (trend-prone,
# T13 -4698), CADCHF (-2048 on one quarter with 9 positive folds),
# AUDNZD (quiet-trio member, zero-income gap, not accepted solo).
DEFAULT_REJECTED = ["T13R_CADJPY", "T36_CADCHF", "T36_AUDNZD"]

# The currently deployed 4-leg basket, by symbol label (crown check).
STATIC_BASKET = frozenset({"EURCAD", "USDCAD", "GBPUSD", "GBPJPY"})

# Reference margin of the 4-leg basket from the STATE.md 11.08 header
# (677 for 4 legs) -> per-leg proxy default.
DEFAULT_MARGIN_PER_LEG = 677.0 / 4.0

EPS = 1e-9


def leg_label(run: str) -> str:
    """Short symbol label: T3_EURCAD -> EURCAD (as in basket_walk_forward)."""
    return run.split("_", 1)[1] if "_" in run else run


def load_leg_curves(catalog: str, run: str) -> dict:
    """window_key -> {hours, fmin, margin, realized} for one leg.

    Minimal tolerant loader. The format follows
    scripts/basket_walk_forward.py::load_leg (champion = is_top[0].run_id,
    realized = the champion's oos_net_liq row, curve =
    <fold>_OOS_curves/<run_id>.json) and scripts/joint_drawdown.py::
    leg_curves (window-keyed dict). Copied rather than imported because
    both sources hard-fail (SystemExit) on incomplete fold geometry, while
    T60 must tolerate wave-1 legs whose folds are still computing: here an
    incomplete fold is silently skipped and the shared-window intersection
    handles the rest.
    """
    out: dict = {}
    state_path = os.path.join(catalog, run, "wf_state.json")
    try:
        with open(state_path, encoding="utf-8") as fh:
            state = json.load(fh)
    except (OSError, ValueError):
        return out
    for fk, fold in (state.get("folds") or {}).items():
        oos = fold.get("oos") or []
        top = fold.get("is_top") or []
        if len(oos) != 2 or not top:
            continue
        rid = top[0].get("run_id")
        row = next((r for r in fold.get("oos_rows") or []
                    if r.get("run_id") == rid), None)
        if rid is None or row is None or row.get("oos_net_liq") is None:
            continue
        curve_path = os.path.join(catalog, run, f"{fk}_OOS_curves",
                                  f"{rid}.json")
        try:
            with open(curve_path, encoding="utf-8") as fh:
                curve = json.load(fh)
        except (OSError, ValueError):
            continue
        hours = np.asarray(curve.get("hour_epoch") or [], dtype=np.int64)
        fmin = np.asarray(
            [np.nan if v is None else float(v)
             for v in curve.get("floating_min") or []], dtype=np.float64)
        if hours.size == 0 or hours.shape != fmin.shape:
            continue
        mc_raw = curve.get("margin_close") or []
        margin = None
        if len(mc_raw) == len(hours):
            margin = np.asarray(
                [np.nan if v is None else float(v) for v in mc_raw],
                dtype=np.float64)
        order = np.argsort(hours)
        out[(oos[0], oos[1])] = {
            "hours": hours[order],
            "fmin": fmin[order],
            "margin": margin[order] if margin is not None else None,
            "realized": float(row["oos_net_liq"]),
        }
    return out


def build_panel(per_leg: dict[str, dict]):
    """Align all legs on the intersection of windows and hours.

    Returns (windows, hours, FM, MG, R, dropped) where
      windows: sorted list of shared (oos0, oos1) window keys
      hours:   int64 array, the global shared hour grid (concatenated)
      FM:      (n_legs, n_hours) floating_min matrix
      MG:      (n_legs, n_hours) margin_close matrix (NaN where absent)
      R:       (n_legs, n_windows) realized champion oos_net_liq
      dropped: legs dropped for having no shared windows at all
    Leg order = iteration order of per_leg.
    """
    legs = list(per_leg)
    have = {r: set(per_leg[r]) for r in legs}
    non_empty = [r for r in legs if have[r]]
    dropped = [r for r in legs if not have[r]]
    if not non_empty:
        return [], np.empty(0, dtype=np.int64), None, None, None, dropped, []
    shared = set.intersection(*(have[r] for r in non_empty))
    # A leg whose windows do not intersect the rest would erase the whole
    # history - drop it loudly instead (reported by the caller).
    while shared == set() and len(non_empty) > 1:
        # drop the leg with the fewest windows and retry
        worst = min(non_empty, key=lambda r: len(have[r]))
        non_empty.remove(worst)
        dropped.append(worst)
        shared = set.intersection(*(have[r] for r in non_empty))
    windows = sorted(shared)
    hour_chunks, fm_chunks, mg_chunks = [], [], []
    for w in windows:
        grid = per_leg[non_empty[0]][w]["hours"]
        for r in non_empty[1:]:
            grid = np.intersect1d(grid, per_leg[r][w]["hours"],
                                  assume_unique=True)
        hour_chunks.append(grid)
        fm_rows, mg_rows = [], []
        for r in non_empty:
            d = per_leg[r][w]
            idx = np.searchsorted(d["hours"], grid)
            fm_rows.append(d["fmin"][idx])
            mg_rows.append(d["margin"][idx] if d["margin"] is not None
                           else np.full(grid.shape, np.nan))
        fm_chunks.append(np.vstack(fm_rows))
        mg_chunks.append(np.vstack(mg_rows))
    hours = np.concatenate(hour_chunks) if hour_chunks else np.empty(
        0, dtype=np.int64)
    FM = np.hstack(fm_chunks) if fm_chunks else None
    MG = np.hstack(mg_chunks) if mg_chunks else None
    R = np.array([[per_leg[r][w]["realized"] for w in windows]
                  for r in non_empty]) if windows else None
    return windows, hours, FM, MG, R, dropped, non_empty


def enumerate_subsets(n_legs: int, size_min: int, size_max: int):
    """All index tuples of size size_min..size_max, canonical order."""
    subs = []
    for size in range(size_min, min(size_max, n_legs) + 1):
        subs.extend(itertools.combinations(range(n_legs), size))
    return subs


def month_labels(hours: np.ndarray) -> np.ndarray:
    """UTC 'YYYY-MM' label per hour epoch."""
    return np.array([datetime.fromtimestamp(int(h), tz=timezone.utc)
                     .strftime("%Y-%m") for h in hours])


def composition_metrics(idx, FM, MG, R, hours, months, windows,
                        reserve_mult: float, margin_per_leg: float) -> dict:
    """All direction-1 metrics of one composition (tuple of leg indices)."""
    sel = list(idx)
    joint = FM[sel].sum(axis=0)
    jmin = float(joint.min())
    jmin_hour = int(hours[int(np.argmin(joint))])
    total = float(R[sel].sum())
    ratio = total / max(abs(jmin), EPS)
    # worst month: deepest joint hourly floating within a calendar month
    worst_month, worst_month_val = "-", 0.0
    for m in np.unique(months):
        v = float(joint[months == m].min())
        if v < worst_month_val:
            worst_month_val, worst_month = v, str(m)
    # worst fold by realized sum of the members
    per_fold = R[sel].sum(axis=0)
    wf_i = int(np.argmin(per_fold))
    worst_fold_val = float(per_fold[wf_i])
    worst_fold_win = f"{windows[wf_i][0][:7]}"
    # margin peak: hourly peak of summed margin_close; proxy if any NaN
    mg_sum = MG[sel].sum(axis=0)  # NaN propagates -> detects missing data
    if np.isnan(mg_sum).any():
        margin_peak = margin_per_leg * len(sel)
        margin_src = "proxy"
    else:
        margin_peak = float(mg_sum.max())
        margin_src = "data"
    # ONE formula, imported - not a second copy of it (T-024 audit): the
    # canonical module also stamps the sample onto the estimate, so the
    # floor and the windows it was measured over travel together.
    from scripts.capital_floor import floor_estimate, window_coverage
    coverage, gaps = window_coverage(windows)
    est = floor_estimate([jmin], margin_const=margin_peak,
                         reserve_rule="margin_full",
                         reserve_mult=reserve_mult,
                         n_obs=len(windows), obs_kind="общим OOS-окнам",
                         coverage=coverage, gaps=gaps)
    floor = est.floor
    n_months = len(np.unique(months))
    pct_month = (total / max(n_months, 1)) / max(floor, EPS) * 100.0
    return {
        "legs_idx": sel,
        "n_legs": len(sel),
        "total_net": total,
        "joint_floating_min": jmin,
        "joint_min_hour_utc": datetime.fromtimestamp(
            jmin_hour, tz=timezone.utc).strftime("%Y-%m-%d %H:%M"),
        "ratio": ratio,
        "worst_month": worst_month,
        "worst_month_floating": worst_month_val,
        "worst_fold_window": worst_fold_win,
        "worst_fold_net": worst_fold_val,
        "margin_peak": margin_peak,
        "margin_source": margin_src,
        "capital_floor": floor,
        "floor_sample": est.sample_text(),
        "floor_n_obs": est.n_obs,
        "floor_coverage": est.coverage,
        "pct_per_month_on_floor": pct_month,
    }


def worst_hours_mask(joint: np.ndarray, q_pct: float,
                     min_hours: int = 10) -> np.ndarray:
    """Boolean mask of the composition's worst hours: joint floating at or
    below its q-th percentile (worst-tail selection; excursion_census picks
    tail episodes the same way, by depth threshold)."""
    thr = np.percentile(joint, q_pct)
    mask = joint <= thr
    if mask.sum() < min_hours:  # degenerate flat curve - take N deepest
        order = np.argsort(joint)
        mask = np.zeros(joint.shape, dtype=bool)
        mask[order[:min_hours]] = True
    return mask


def pearson(a: np.ndarray, b: np.ndarray) -> float:
    """NaN-safe Pearson correlation; nan if either side is constant."""
    if a.size < 3 or float(a.std()) < EPS or float(b.std()) < EPS:
        return float("nan")
    return float(np.corrcoef(a, b)[0, 1])


def judge_candidate(comp_joint: np.ndarray, cand_fm: np.ndarray,
                    q_pct: float) -> dict:
    """Direction-3 numbers for one (composition, rejected candidate) pair.
    comp_joint/cand_fm are aligned on the same hour grid; cand_fm may hold
    NaN where the candidate has no coverage."""
    common = ~np.isnan(cand_fm)
    coverage = float(common.mean())
    joint_c = comp_joint[common]
    cand_c = cand_fm[common]
    if joint_c.size < 10:
        return {"coverage": coverage, "rho_worst": float("nan"),
                "cand_depth_worst": float("nan"),
                "cand_depth_all": float("nan"),
                "jmin_without": float("nan"), "jmin_with": float("nan"),
                "delta_jmin": float("nan")}
    mask = worst_hours_mask(joint_c, q_pct)
    rho = pearson(joint_c[mask], cand_c[mask])
    jmin_without = float(joint_c.min())
    jmin_with = float((joint_c + cand_c).min())
    return {
        "coverage": coverage,
        "rho_worst": rho,
        "cand_depth_worst": float(cand_c[mask].mean()),
        "cand_depth_all": float(cand_c.mean()),
        "jmin_without": jmin_without,
        "jmin_with": jmin_with,
        "delta_jmin": jmin_with - jmin_without,
    }


def align_candidate(per_cand: dict, windows: list, hours: np.ndarray):
    """Candidate floating curve on the panel's global hour grid, NaN where
    the candidate has no data. Returns (vector, realized_on_covered)."""
    vec = np.full(hours.shape, np.nan)
    realized = 0.0
    hour_index = {int(h): i for i, h in enumerate(hours)}
    for w in windows:
        d = per_cand.get(w)
        if d is None:
            continue
        realized += d["realized"]
        for h, v in zip(d["hours"], d["fmin"]):
            i = hour_index.get(int(h))
            if i is not None:
                vec[i] = v
    return vec, realized


def fmt_set(legs: list, idx) -> str:
    return "+".join(leg_label(legs[i]) for i in idx)


def main() -> int:
    ap = argparse.ArgumentParser(
        description="T60: комбинаторный судья составов корзины "
                    "(направления 1+3, статично, по полной истории)")
    ap.add_argument("--catalog", default=os.path.join(ROOT, "run_catalog"))
    ap.add_argument("--accepted", nargs="+", default=DEFAULT_ACCEPTED,
                    help="принятые ноги (run-имена); волна 1 добавляется "
                         "сюда же одной командой, когда досчитается")
    ap.add_argument("--rejected", nargs="+", default=DEFAULT_REJECTED,
                    help="отклонённые ноги для направления 3")
    ap.add_argument("--size-min", type=int, default=2)
    ap.add_argument("--size-max", type=int, default=None,
                    help="по умолчанию все размеры до N принятых ног")
    ap.add_argument("--noise-iqr", type=float, default=1.1,
                    help="шумовой IQR метрики доход/|мин| (Т52: ~1.1); "
                         "разрыв меньше него = ничья")
    ap.add_argument("--reserve-mult", type=float, default=1.25,
                    help="множитель запаса до стоп-аута в поле капитала "
                         "(методика 10.08)")
    ap.add_argument("--margin-per-leg", type=float,
                    default=DEFAULT_MARGIN_PER_LEG,
                    help="пер-ножный прокси маржи, когда в кривых нет "
                         "margin_close (по умолчанию 677/4 от референсной "
                         "4-ножки, STATE 11.08)")
    ap.add_argument("--worst-q", type=float, default=5.0,
                    help="перцентиль худших часов состава для направления 3")
    ap.add_argument("--anti-corr-thr", type=float, default=0.0,
                    help="rho ниже порога = антикоррелирующий кандидат")
    ap.add_argument("--top-k", type=int, default=3,
                    help="сколько верхних составов судят кандидатов")
    ap.add_argument("--out-dir",
                    default=os.path.join(ROOT, "run_catalog",
                                         "T60_COMPOSITIONS"))
    args = ap.parse_args()

    # ---- load ----------------------------------------------------------
    per_leg = {run: load_leg_curves(args.catalog, run)
               for run in args.accepted}
    empty = [r for r, d in per_leg.items() if not d]
    windows, hours, FM, MG, R, dropped, legs = build_panel(per_leg)
    dropped = [r for r in dropped if r not in empty]  # report each once
    if FM is None or not windows:
        print("НЕТ общих окон у принятых ног - судить нечего.")
        for r in empty:
            print(f"  без кривых: {r}")
        return 1
    months = month_labels(hours)
    n_months = len(np.unique(months))

    size_max = args.size_max or len(legs)
    subsets = enumerate_subsets(len(legs), args.size_min, size_max)
    rows = [composition_metrics(s, FM, MG, R, hours, months, windows,
                                args.reserve_mult, args.margin_per_leg)
            for s in subsets]
    for r_ in rows:
        r_["composition"] = fmt_set(legs, r_["legs_idx"])
    rows.sort(key=lambda r_: -r_["ratio"])
    for rank, r_ in enumerate(rows, 1):
        r_["rank"] = rank

    # neighbour gaps vs the T52 noise IQR
    for i, r_ in enumerate(rows):
        r_["gap_to_next"] = (rows[i]["ratio"] - rows[i + 1]["ratio"]
                             if i + 1 < len(rows) else None)
        r_["tie_with_next"] = (r_["gap_to_next"] is not None
                               and r_["gap_to_next"] < args.noise_iqr)

    # crown check for the deployed 4-leg basket
    def _labels(r_):
        return frozenset(leg_label(legs[i]) for i in r_["legs_idx"])
    static_row = next((r_ for r_ in rows if _labels(r_) == STATIC_BASKET),
                      None)

    # ---- direction 3: rejected candidates vs top compositions ----------
    per_cand = {run: load_leg_curves(args.catalog, run)
                for run in args.rejected}
    cand_rows = []
    top_rows = rows[:args.top_k]
    for run, d in per_cand.items():
        if not d:
            cand_rows.append({"candidate": run, "note": "нет кривых"})
            continue
        vec, cand_realized = align_candidate(d, windows, hours)
        for r_ in top_rows:
            joint = FM[r_["legs_idx"]].sum(axis=0)
            j = judge_candidate(joint, vec, args.worst_q)
            j.update({
                "candidate": run,
                "candidate_label": leg_label(run),
                "composition": r_["composition"],
                "comp_rank": r_["rank"],
                "cand_realized": cand_realized,
                "flagged": (not np.isnan(j["rho_worst"])
                            and j["rho_worst"] < args.anti_corr_thr),
            })
            cand_rows.append(j)

    # ---- write JSON ------------------------------------------------------
    os.makedirs(args.out_dir, exist_ok=True)
    meta = {
        "accepted_legs": args.accepted,
        "legs_used": legs,
        "legs_dropped_no_shared_windows": dropped,
        "legs_without_curves": empty,
        "rejected_legs": args.rejected,
        "shared_windows": [list(w) for w in windows],
        "n_hours": int(hours.size),
        "n_months": n_months,
        "noise_iqr": args.noise_iqr,
        "reserve_mult": args.reserve_mult,
        "margin_per_leg_proxy": args.margin_per_leg,
        "worst_q_pct": args.worst_q,
        "floor_formula": "(|joint floating min| + margin peak) * "
                         f"{args.reserve_mult}",
        "t52_lesson": "static composition judged on full history; "
                      "no adaptive re-training (T52: 0/7, percentile 46%)",
    }
    json_rows = [{k: v for k, v in r_.items() if k != "legs_idx"}
                 for r_ in rows]
    with open(os.path.join(args.out_dir, "compositions.json"), "w",
              encoding="utf-8") as fh:
        json.dump({"meta": meta, "compositions": json_rows,
                   "candidates": cand_rows}, fh, ensure_ascii=False,
                  indent=1)

    # ---- report (Russian) ----------------------------------------------
    L: list[str] = []
    A = L.append
    A("Т60 (направления 1+3): комбинаторный судья составов корзины")
    A("=" * 78)
    A(f"Принятые ноги ({len(legs)}): "
      + ", ".join(leg_label(r) for r in legs))
    if empty:
        A("БЕЗ КРИВЫХ (пропущены, добавить одной перезапуском, когда "
          "досчитаются): " + ", ".join(empty))
    if dropped:
        A("ВЫБРОШЕНЫ (нет общих окон с остальными): " + ", ".join(dropped))
    A(f"Общая история: {len(windows)} OOS-окон, {windows[0][0]} .. "
      f"{windows[-1][1]}, {hours.size} часов, {n_months} мес")
    A(f"Подмножества: размеры {args.size_min}..{size_max}, всего "
      f"{len(rows)} составов; ранжирование по доход/|совместный плавающий "
      f"минимум| на ПОЛНОЙ общей истории")
    A("УРОК Т52 (обязателен): состав судится СТАТИЧНО на полной истории; "
      "никакого адаптивного ретрена (перенос выбора вперёд опровергнут: "
      "0/7, перцентиль 46%).")
    A("")
    A("-" * 78)
    A("НАПРАВЛЕНИЕ 1. Все составы, ранжированные по доход/|мин|:")
    A("")
    A(f"  {'#':>3} {'состав':<42}{'доход $':>9}{'jmin $':>8}"
      f"{'дох/|мин|':>10}{'худш.мес':>9}{'мес $':>7}{'пол $':>8}"
      f"{'%/мес':>6}")
    for r_ in rows:
        A(f"  {r_['rank']:>3} {r_['composition']:<42}"
          f"{r_['total_net']:>9.0f}{r_['joint_floating_min']:>8.0f}"
          f"{r_['ratio']:>10.2f}{r_['worst_month']:>9}"
          f"{r_['worst_month_floating']:>7.0f}"
          f"{r_['capital_floor']:>8.0f}"
          f"{r_['pct_per_month_on_floor']:>6.2f}")
    A("")
    A("  пол $ = (|jmin| + пик маржи) x " + f"{args.reserve_mult}"
      + " (методика 10.08; референс 4-ножки в STATE 11.08: плав. -4641,"
      " маржа 677)")
    # T-024: a floor is a tail statistic, so the sample behind it must be
    # printed next to it. This judge estimates its own floors from the legs'
    # own OOS windows - it does NOT inherit the gold gate's thin sample -
    # but until now the number and its sample stood in different sections.
    A(f"  ВЫБОРКА ПОД КАЖДЫМ ПОЛОМ: {len(windows)} общих OOS-окон, охват "
      f"{windows[0][0]}..{windows[-1][1]}, {n_months} мес "
      f"(правило margin_full, НЕ so50 - вердикт Альфы считан этим же)")
    proxy_used = [r_["composition"] for r_ in rows
                  if r_["margin_source"] == "proxy"]
    if proxy_used:
        A(f"  маржа-прокси ({args.margin_per_leg:.2f}/ногу) использована у "
          f"{len(proxy_used)} составов (в кривых нет margin_close)")
    else:
        A("  маржа у всех составов взята из данных (пик суммы margin_close)")
    A("")
    A("РАЗРЫВЫ МЕЖДУ СОСЕДЯМИ против шумового IQR "
      f"{args.noise_iqr:.2f} (Т52):")
    top_show = min(10, len(rows) - 1)
    for i in range(top_show):
        a, b = rows[i], rows[i + 1]
        gap = a["gap_to_next"]
        verdict = ("НИЧЬЯ (разрыв меньше шума)" if a["tie_with_next"]
                   else "разрыв БОЛЬШЕ шума")
        A(f"  #{a['rank']} {a['composition']} против #{b['rank']} "
          f"{b['composition']}: разрыв {gap:.2f} -> {verdict}")
    # The crown group is defined against the LEADER, not by chaining
    # neighbour gaps (chaining tiny gaps would transitively merge the
    # whole table into one "tie" - misleading).
    top_tie_block = [r_["composition"] for r_ in rows
                     if rows[0]["ratio"] - r_["ratio"] < args.noise_iqr]
    if len(top_tie_block) > 1:
        shown = top_tie_block[:12]
        tail = ("; ..." if len(top_tie_block) > len(shown) else "")
        A(f"  ГРУППА-НИЧЬЯ С ЛИДЕРОМ (в пределах IQR {args.noise_iqr:.2f} "
          f"от #1): {len(top_tie_block)} составов из {len(rows)}: "
          + "; ".join(shown) + tail)
        A("  Внутри неё ранг ratio ничего не решает - выбирать по "
          "вторичным осям (пол капитала, худший месяц, доход $).")
    A("")
    if static_row is not None:
        crown = "ДА" if static_row["rank"] == 1 else "НЕТ"
        A(f"КОРОНА 4-НОЖКИ (EURCAD+USDCAD+GBPUSD+GBPJPY): место "
          f"#{static_row['rank']} из {len(rows)}, доход/|мин| "
          f"{static_row['ratio']:.2f} -> корона: {crown}")
        if static_row["rank"] > 1:
            better = [r_ for r_ in rows if r_["rank"] < static_row["rank"]]
            real_gap = better[-1]["ratio"] - static_row["ratio"]
            beats = [r_ for r_ in better
                     if r_["ratio"] - static_row["ratio"] >= args.noise_iqr]
            if beats:
                A(f"  Составов выше шума над 4-ножкой: {len(beats)} "
                  f"(лучший: {beats[0]['composition']}, разрыв "
                  f"{beats[0]['ratio'] - static_row['ratio']:.2f})")
            else:
                A(f"  Но НИ ОДИН состав выше не отрывается от 4-ножки "
                  f"больше чем на шумовой IQR {args.noise_iqr:.2f} "
                  f"(ближайший разрыв {real_gap:.2f}) - смена состава "
                  "данными не оправдана.")
    A("")
    A("-" * 78)
    A("НАПРАВЛЕНИЕ 3. Отклонённые ноги против худших часов верхних "
      f"составов (худшие {args.worst_q:.0f}% часов; методика худшего "
      "хвоста как в excursion_census/joint_drawdown):")
    A("")
    A(f"  {'кандидат':<10}{'состав (ранг)':<40}{'rho':>7}"
      f"{'глуб.в W $':>11}{'глуб.всего $':>13}{'d jmin $':>9}"
      f"{'доход $':>9}  вердикт")
    for j in cand_rows:
        if j.get("note"):
            A(f"  {j['candidate']:<10}{j['note']}")
            continue
        verdict = ("КАНДИДАТ: суд корзиной не проводился"
                   if j["flagged"] else "коррелирует с ямами - не кандидат")
        rho = j["rho_worst"]
        rho_s = f"{rho:.2f}" if not np.isnan(rho) else "n/a"
        A(f"  {j['candidate_label']:<10}"
          f"{j['composition'] + ' (#' + str(j['comp_rank']) + ')':<40}"
          f"{rho_s:>7}{j['cand_depth_worst']:>11.0f}"
          f"{j['cand_depth_all']:>13.0f}{j['delta_jmin']:>9.0f}"
          f"{j['cand_realized']:>9.0f}  {verdict}")
    A("")
    A("  rho = Пирсон между совместной плавающей состава и плавающей "
      "кандидата")
    A(f"  в худших {args.worst_q:.0f}% часов состава; rho < "
      f"{args.anti_corr_thr:.2f} = антикорреляция.")
    A("  d jmin = насколько глубже станет совместный минимум, если ногу "
      "просто добавить")
    A("  (0 = яма не углубляется; флаг - это ЭКРАН для отдельного суда "
      "корзиной, не приёмка).")
    A("")
    A("-" * 78)
    A("ОГОВОРКИ (честность):")
    A("  * ноги считались КАЖДАЯ НА СВОЁМ счёте; сумма почасовых кривых - ")
    A("    нижняя граница требуемого капитала, а не ответ (реальность в")
    A("    стрессе хуже: маржа общая, стоп-аут одной ноги задевает "
      "остальные);")
    A("  * jmin суммирует почасовые минимумы ног - худшие моменты внутри")
    A("    часа считаются совпавшими (консервативно);")
    A("  * доход = реализованный oos_net_liq чемпионов по фолдам "
      "(деплой-честно);")
    A("  * худший месяц - по совместной ПЛАВАЮЩЕЙ (реализованный итог")
    A("    доступен только квартально);")
    A("  * кривые фолдов несут хвост ~3 недели за границей окна (лестница")
    A("    дожидается закрытия), соседние чанки перекрываются по часам - ")
    A("    та же методика, что у joint_drawdown/Т39 (каждое окно судится")
    A("    своей кривой целиком), jmin от этого не искажается;")
    A("  * волна 1 (EURGBP, EURCHF, GBPCAD, NZDCAD) ещё считается - когда")
    A("    кривые будут полными, добавить их = один перезапуск с "
      "--accepted.")
    text = "\n".join(L) + "\n"
    report_path = os.path.join(args.out_dir, "report.txt")
    with open(report_path, "w", encoding="utf-8") as fh:
        fh.write(text)
    print(text)
    print(f"[written] {report_path}")
    print(f"[written] {os.path.join(args.out_dir, 'compositions.json')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
