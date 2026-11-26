"""Parameter-stability census over walk-forward champion configs (T50).

Motivation
----------
T26 quantified the search-intensity tax: every extra tunable axis dilutes the
trial budget, and (per the 2026-08-07 prune-tax finding) campaigns historically
searched in a fraction of the nominal budget anyway. If a parameter's fold
champions cluster in a narrow region across folds AND across instruments, the
current wide prior wastes trials; if a parameter's champions jump all over the
band with no OOS payoff, it is a candidate for freezing or removal from the
search. This tool turns the run_catalog walk-forward history into data-driven
priors: per-run and cross-run stability scores for the 24 per-side grid/lot
axes, plus a (direction-only, ~10 data points) link between stability and OOS
net_liq.

What it computes
----------------
For each run and each of the 24 parameters (12 axes x buy/sell):
  - champion value per fold = config field of the fold's is_top[0] card;
  - band_iqr  = IQR(values) / (hi - lo of the current search band from
    python_bridge.search_space) -- the PRIMARY score: 0.0 = champions sit on
    one spot, 0.5 = they roam half the band. Band-normalized so scores are
    comparable across parameters and symbols (XAUUSD pip bands differ from FX).
  - niqr_med  = IQR / |median| -- the classic normalized dispersion, reported
    as a secondary column (misleading for bands that start at 0).
  - uniq      = number of distinct champion values / number of folds --
    the honest metric for small-integer axes.
Then: median band_iqr per parameter across runs (ranking stable vs jumpy),
per-parameter Spearman correlation of run-level stability vs run total OOS
net_liq (9-10 points -> direction only, stated as such in the report), and the
cross-instrument intersection of each run's top-K most stable parameters.

Usage
-----
  python -X utf8 scripts/param_stability_census.py
  python -X utf8 scripts/param_stability_census.py --runs T3_EURCAD,T36_AUDCAD \
      --out run_catalog/T50_PARAM_STABILITY/report.txt --top-k 5

Read-only with respect to the catalog; writes only the report file.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import statistics
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)

DEFAULT_RUNS = [
    "T3_EURCAD", "T3_USDCAD", "T3_GBPUSD",
    "T13R_GBPJPY", "T13R_CADJPY",
    "T36_AUDCAD", "T36_GBPCHF", "T36_CADCHF", "T36_AUDNZD",
    "T42_XAUUSD_1M",
]

AXES = [
    "grid_step_base_pips",
    "grid_add_pips_base",
    "grid_level2_start_base",
    "grid_level2_add_pips_base",
    "lots_base",
    "multi_lots_factor_base",
    "multi_lots_level2_start_base",
    "multi_lots_level2_corr_base",
    "max_lot_base",
    "mult_start_base",
    "mult_stop_base",
    "take_proffit_base_pips",
]
PARAMS = [f"{a}_{s}" for a in AXES for s in ("buy", "sell")]

# Bounds resolver: reuse the live search-space chain so "current prior" in the
# report is exactly what a campaign would sample today. Soft-fail to None so
# the census still runs if the import breaks (then ranking falls back to
# niqr_med and the report says so).
try:
    from python_bridge.search_space import _bounds_for  # type: ignore
except Exception:  # pragma: no cover
    _bounds_for = None


def fold_key(name: str) -> int:
    m = re.search(r"(\d+)$", name)
    return int(m.group(1)) if m else 0


def load_run(catalog: str, run: str) -> dict:
    """Collect per-fold champion configs and deploy-honest OOS net_liq."""
    ws_path = os.path.join(catalog, run, "wf_state.json")
    with open(ws_path, encoding="utf-8") as fh:
        ws = json.load(fh)
    folds = ws["folds"]
    out = {"run": run, "folds": [], "symbol": None, "skipped": []}
    for fname in sorted(folds, key=fold_key):
        f = folds[fname]
        is_top = f.get("is_top") or []
        if not is_top:
            out["skipped"].append(fname)
            continue
        rid = is_top[0]["run_id"]
        pat = os.path.join(catalog, run, f"{fname}_IS", f"*{rid[:8]}*.json")
        cards = glob.glob(pat)
        if not cards:
            out["skipped"].append(f"{fname} (no card for {rid[:8]})")
            continue
        with open(cards[0], encoding="utf-8") as fh:
            card = json.load(fh)
        cfg = card["config"]
        if out["symbol"] is None:
            out["symbol"] = card.get("symbol")
            out["max_open_orders"] = {
                s: cfg.get(f"max_open_orders_base_{s}") for s in ("buy", "sell")
            }
        oos_row = next(
            (r for r in (f.get("oos_rows") or []) if r.get("run_id") == rid),
            None,
        )
        out["folds"].append({
            "fold": fname,
            "run_id": rid,
            "params": {p: cfg.get(p) for p in PARAMS},
            "oos_net_liq": (oos_row or {}).get("oos_net_liq"),
        })
    return out


def iqr(vals: list[float]) -> float:
    if len(vals) < 2:
        return 0.0
    q = statistics.quantiles(vals, n=4, method="inclusive")
    return q[2] - q[0]


def stability_row(vals: list[float], lo: float | None, hi: float | None) -> dict:
    med = statistics.median(vals)
    spread = iqr(vals)
    niqr = (spread / abs(med)) if med else (0.0 if spread == 0 else float("inf"))
    band = None
    if lo is not None and hi is not None and hi > lo:
        band = spread / (hi - lo)
    uniq = len({round(float(v), 6) for v in vals}) / len(vals)
    return {
        "n": len(vals), "median": med, "iqr": spread,
        "niqr_med": niqr, "band_iqr": band, "uniq": uniq,
        "score": band if band is not None else niqr,
    }


def rankdata(xs: list[float]) -> list[float]:
    """Average ranks with tie handling (for Spearman)."""
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    ranks = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        avg = (i + j) / 2 + 1
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    return ranks


def spearman(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 3:
        return None
    rx, ry = rankdata(xs), rankdata(ys)
    mx, my = statistics.mean(rx), statistics.mean(ry)
    sx = sum((a - mx) ** 2 for a in rx) ** 0.5
    sy = sum((b - my) ** 2 for b in ry) ** 0.5
    if sx == 0 or sy == 0:
        return None
    return sum((a - mx) * (b - my) for a, b in zip(rx, ry)) / (sx * sy)


def fmt(v, width=8, prec=3):
    if v is None:
        return " " * (width - 2) + "--"
    if v == float("inf"):
        return " " * (width - 3) + "inf"
    return f"{v:{width}.{prec}f}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--catalog", default=os.path.join(REPO_ROOT, "run_catalog"))
    ap.add_argument("--runs", default=",".join(DEFAULT_RUNS),
                    help="comma-separated run_catalog subdirs")
    ap.add_argument("--out", default=None,
                    help="report path (default <catalog>/T50_PARAM_STABILITY/report.txt)")
    ap.add_argument("--top-k", type=int, default=5,
                    help="top-K most stable params per run for the intersection census")
    args = ap.parse_args()

    runs = [r.strip() for r in args.runs.split(",") if r.strip()]
    out_path = args.out or os.path.join(args.catalog, "T50_PARAM_STABILITY", "report.txt")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)

    data = []
    for run in runs:
        try:
            data.append(load_run(args.catalog, run))
        except FileNotFoundError as exc:
            print(f"[skip] {run}: {exc}", file=sys.stderr)
    if not data:
        print("no runs loaded", file=sys.stderr)
        return 2

    # stab[param][run] -> stability_row dict
    stab: dict[str, dict[str, dict]] = {p: {} for p in PARAMS}
    oos_total: dict[str, float] = {}
    for d in data:
        run = d["run"]
        sym = d["symbol"] or ""
        oos_total[run] = sum(
            f["oos_net_liq"] for f in d["folds"] if f["oos_net_liq"] is not None
        )
        for p in PARAMS:
            vals = [f["params"][p] for f in d["folds"] if f["params"][p] is not None]
            if len(vals) < 2:
                continue
            lo = hi = None
            if _bounds_for is not None:
                try:
                    lo, hi = _bounds_for(p, sym)
                except Exception:
                    pass
            # mult_stop/mult_start nominal hi (37) is wider than the effective
            # band: since the 2026-08-07 prune-tax fix samples are conditioned
            # on max_open_orders (15 in all these runs). Clamp the denominator
            # to the effective band so the score is not flattered.
            if hi is not None and (p.startswith("mult_stop_base")
                                   or p.startswith("mult_start_base")):
                side = p.rsplit("_", 1)[1]
                moo = d.get("max_open_orders", {}).get(side)
                if isinstance(moo, (int, float)) and moo > 0:
                    hi = min(hi, moo)
            row = stability_row([float(v) for v in vals], lo, hi)
            row["values"] = [float(v) for v in vals]
            row["lo"], row["hi"] = lo, hi
            stab[p][run] = row

    run_names = [d["run"] for d in data]
    med_score = {
        p: statistics.median([stab[p][r]["score"] for r in stab[p]])
        for p in PARAMS if stab[p]
    }
    ranking = sorted(med_score, key=med_score.get) # rank:ok - перепись ОПИСЫВАЕТ разброс параметров; решение о заморозке приора принимается по всей таблице, а не по верхушке, и конфиг отсюда не берётся

    # Per-run top-K stable params -> cross-instrument intersection census.
    topk_sets = {}
    for r in run_names:
        per_run = [(stab[p][r]["score"], p) for p in PARAMS if r in stab[p]]
        per_run.sort()
        topk_sets[r] = [p for _, p in per_run[: args.top_k]]
    appear = {}
    for r, ps in topk_sets.items():
        for p in ps:
            appear[p] = appear.get(p, 0) + 1

    # Per-param direction: stability score in run vs run total OOS net_liq.
    corr = {}
    for p in PARAMS:
        common = [r for r in run_names if r in stab[p]]
        xs = [stab[p][r]["score"] for r in common]
        ys = [oos_total[r] for r in common]
        corr[p] = (spearman(xs, ys), len(common))
    mean_stab_per_run = {
        r: statistics.mean([stab[p][r]["score"] for p in PARAMS if r in stab[p]])
        for r in run_names
    }
    overall_rho = spearman(
        [mean_stab_per_run[r] for r in run_names],
        [oos_total[r] for r in run_names],
    )

    # ---------------- report (Russian, ASCII hyphens only) ----------------
    L = []
    L.append("T50: перепись стабильности параметров чемпионов walk-forward")
    L.append("=" * 78)
    L.append("")
    L.append("Метрика стабильности (score): IQR значений чемпионов по фолдам,")
    L.append("нормированный на ширину ТЕКУЩЕЙ полосы поиска (band_iqr).")
    L.append("0.00 = чемпионы всех фолдов в одной точке; 0.50 = гуляют по половине")
    L.append("полосы. Вспомогательные: niqr_med = IQR/|медиана| (обманчив для полос")
    L.append("от нуля), uniq = доля уникальных значений (честна для целых).")
    if _bounds_for is None:
        L.append("ВНИМАНИЕ: search_space не импортировался, score = IQR/|медиана|.")
    L.append("")
    L.append("Прогоны и деплой-честный суммарный OOS net_liq (сумма по чемпионам фолдов):")
    for d in data:
        skip = f"  [пропущены: {', '.join(d['skipped'])}]" if d["skipped"] else ""
        L.append(f"  {d['run']:<16} {d['symbol'] or '?':<8} фолдов={len(d['folds']):<3}"
                 f" OOS_sum={oos_total[d['run']]:10.2f}{skip}")
    L.append("")

    L.append("-" * 78)
    L.append("1. ТАБЛИЦА: score (band_iqr) параметр x прогон, + медиана по прогонам")
    L.append("-" * 78)
    short = {r: r.replace("T13R_", "").replace("T36_", "").replace("T3_", "")
              .replace("T42_", "").replace("_1M", "")[:7] for r in run_names}
    header = f"{'параметр':<34}" + "".join(f"{short[r]:>8}" for r in run_names) + f"{'медиана':>9}"
    L.append(header)
    for p in ranking:
        row = f"{p:<34}"
        for r in run_names:
            row += fmt(stab[p].get(r, {}).get("score"), 8, 3)
        row += fmt(med_score[p], 9, 3)
        L.append(row)
    L.append("")

    L.append("-" * 78)
    L.append("2. РАНЖИРОВАНИЕ (по медианному score; меньше = стабильнее)")
    L.append("-" * 78)
    L.append(f"{'параметр':<34}{'score':>8}{'niqr_med':>10}{'uniq':>7}  вердикт")
    n_par = len(ranking)
    for i, p in enumerate(ranking):
        med_niqr = statistics.median([stab[p][r]["niqr_med"] for r in stab[p]])
        med_uniq = statistics.median([stab[p][r]["uniq"] for r in stab[p]])
        verdict = ("СТАБИЛЬНЫЙ (сузить прайор)" if i < 5 else
                   "ПРЫГАЮЩИЙ (фиксировать/выбросить?)" if i >= n_par - 5 else "")
        L.append(f"{p:<34}{fmt(med_score[p],8,3)}{fmt(med_niqr,10,3)}{fmt(med_uniq,7,2)}  {verdict}")
    L.append("")

    L.append("-" * 78)
    L.append("3. СВЯЗЬ СТАБИЛЬНОСТИ С OOS-УСПЕХОМ ПРОГОНА")
    L.append("-" * 78)
    L.append(f"Точек на корреляцию: {len(run_names)} прогонов. Это НАПРАВЛЕНИЕ, а не")
    L.append("доказательство: на 9-10 точках |rho| < ~0.55 неотличимо от шума,")
    L.append("значимость не заявляется нигде в этом отчёте.")
    L.append("")
    L.append("Spearman rho (score параметра в прогоне vs суммарный OOS net_liq прогона);")
    L.append("отрицательный rho = 'стабильнее параметр -> выше OOS' (в этой выборке):")
    for p in sorted(corr, key=lambda q: (corr[q][0] is None, corr[q][0] or 0)):
        rho, n = corr[p]
        L.append(f"  {p:<34} rho={fmt(rho,7,2)}  (n={n})")
    L.append("")
    L.append(f"Интегрально: средний score прогона vs OOS_sum: rho={fmt(overall_rho,6,2)}"
             f" (n={len(run_names)}) - только направление.")
    L.append("")

    L.append("-" * 78)
    L.append(f"4. ПЕРЕСЕЧЕНИЕ ТОП-{args.top_k} СТАБИЛЬНЫХ МЕЖДУ ИНСТРУМЕНТАМИ")
    L.append("-" * 78)
    for r in run_names:
        L.append(f"  {r:<16}: " + ", ".join(topk_sets[r]))
    L.append("")
    L.append(f"Частота попадания в топ-{args.top_k} (из {len(run_names)} прогонов):")
    for p, c in sorted(appear.items(), key=lambda kv: -kv[1]):
        L.append(f"  {p:<34} {c}/{len(run_names)}")
    L.append("")

    L.append("-" * 78)
    L.append("5. МЕДИАНЫ ЗНАЧЕНИЙ ЧЕМПИОНОВ (для сужения прайоров)")
    L.append("-" * 78)
    L.append("Медиана чемпионских значений по фолдам, по прогонам (FX и XAUUSD")
    L.append("отдельно там, где полосы посимвольные):")
    for p in ranking:
        meds_fx = [stab[p][r]["median"] for r in stab[p] if "XAUUSD" not in r]
        meds_xau = [stab[p][r]["median"] for r in stab[p] if "XAUUSD" in r]
        seg = f"{p:<34}"
        if meds_fx:
            seg += f" FX: med={statistics.median(meds_fx):9.4f}" \
                   f" (min={min(meds_fx):9.4f} max={max(meds_fx):9.4f})"
        if meds_xau:
            seg += f"  XAU: med={statistics.median(meds_xau):10.4f}"
        L.append(seg)
    L.append("")

    L.append("-" * 78)
    L.append("6. ВЫВОДЫ И РЕКОМЕНДАЦИИ ПО ПРАЙОРАМ")
    L.append("-" * 78)
    L.append("Оговорки честности:")
    L.append("  - lots_base_*: полоса 0.01..0.02 содержит ровно ДВА исполнимых значения")
    L.append("    (квантование 0.01), поэтому score бинарен (0.00 или ~1.00). Флип")
    L.append("    чемпионов между 0.01 и 0.02 без связи с OOS - признак слабой оси.")
    L.append("  - mult_stop/mult_start: знаменатель score - ЭФФЕКТИВНАЯ полоса (кламп")
    L.append("    до max_open_orders=15), а не номинальная 0..37.")
    L.append("  - Все корреляции секции 3 - направление на 9-10 точках, не значимость.")
    L.append("")
    L.append("Сужение прайоров для стабильных параметров: p10..p90 чемпионских значений")
    L.append("(пул по FX-прогонам; XAUUSD отдельно, где полосы посимвольные):")
    for p in ranking[:8]:
        if p.startswith("lots_base"):
            continue
        fx_vals = []
        lo = hi = None
        for r, row in stab[p].items():
            if "XAUUSD" in r:
                continue
            fx_vals.extend(row["values"])
            lo, hi = row["lo"], row["hi"]
        if len(fx_vals) < 10:
            continue
        q = statistics.quantiles(fx_vals, n=10, method="inclusive")
        p10, p90 = q[0], q[8]
        is_int = all(float(v).is_integer() for v in fx_vals)
        if is_int:
            cur = f"{int(lo)}..{int(hi)}" if lo is not None else "?"
            prop = f"{int(p10)}..{round(p90 + 0.499)}"
        else:
            cur = f"{lo:g}..{hi:g}" if lo is not None else "?"
            prop = f"{p10:.3f}..{p90:.3f}"
        L.append(f"  {p:<34} сейчас {cur:>12}  ->  предлагается {prop}")
    L.append("")
    L.append("Прыгающие параметры (низ таблицы 2): сужать НЕЛЬЗЯ - их чемпионы")
    L.append("посимвольны и пофолдово нестабильны; вместо сужения - либо оставить")
    L.append("широкими, либо (для lots_base) зафиксировать и убрать из поиска.")
    L.append("")

    report = "\n".join(L) + "\n"
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(report)
    print(report)
    print(f"[written] {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
