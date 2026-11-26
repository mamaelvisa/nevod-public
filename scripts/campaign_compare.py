# -*- coding: utf-8 -*-
"""Campaign comparison: importances / plateaus / symmetry / pits, straight
from the optuna journals + catalog cards (2026-07-28, the flat-vs-ladder
EURUSD comparison; python_bridge.sensitivity_analysis predates the buy/sell
split schema and sees only NULL param columns, so this reads the journals).

    python -X utf8 scripts/campaign_compare.py run_catalog/A [run_catalog/B ...]
        [--out report.md] [--top-frac 0.1]

Per catalog: completed-trial stats, optuna param importances (default
evaluator), per-param quantile dependence (plateau vs cliff vs slope lite),
buy/sell symmetry over the top decile, top-10 with pit_profile columns.
Multiple catalogs print side by side for eyeballing; conclusions stay HUMAN
work - this tool only lays out the measurements."""
import argparse
import glob
import json
import os
import sys
import warnings

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from python_bridge.pit_profile import profile_card  # noqa: E402

warnings.filterwarnings("ignore")


def load_study(cat_dir):
    import optuna
    from optuna.storages.journal import JournalFileBackend
    optuna.logging.set_verbosity(optuna.logging.ERROR)
    path = os.path.join(cat_dir, "optuna_journal.log")
    return optuna.load_study(study_name="campaign",
                             storage=optuna.storages.JournalStorage(JournalFileBackend(path)))


def analyze(cat_dir, top_frac=0.1):
    import optuna
    study = load_study(cat_dir)
    done = [t for t in study.trials if t.state.name == "COMPLETE" and t.value is not None
            and t.value > -999]  # drop the -1000 sentinel objectives
    out = {"catalog": cat_dir, "n_complete": len(done)}
    if len(done) < 20:
        out["note"] = "too few completed trials"
        return out
    vals = np.array([t.value for t in done])
    out["best"] = float(vals.max())
    out["median"] = float(np.median(vals))
    out["p90"] = float(np.percentile(vals, 90))

    # importances (default evaluator handles conditional/dynamic spaces)
    try:
        imp = optuna.importance.get_param_importances(study)
        out["importances"] = {k: round(v, 4) for k, v in list(imp.items())[:14]}
    except Exception as e:  # noqa: BLE001
        out["importances"] = {"error": f"{type(e).__name__}: {e}"}

    # per-param quantile dependence + buy/sell symmetry over the top decile
    k = max(5, int(len(done) * top_frac))
    top = sorted(done, key=lambda t: t.value, reverse=True)[:k]
    dep = {}
    params = sorted({p for t in done for p in t.params})
    for p in params:
        rows = [(t.params[p], t.value) for t in done if p in t.params
                and isinstance(t.params[p], (int, float))]
        if len(rows) < 30:
            continue
        x = np.array([r[0] for r in rows], dtype=float)
        y = np.array([r[1] for r in rows], dtype=float)
        if np.ptp(x) == 0:
            continue
        qs = np.quantile(x, [0, .25, .5, .75, 1.0])
        binm = []
        for lo, hi in zip(qs[:-1], qs[1:]):
            m = (x >= lo) & (x <= hi)
            binm.append(float(y[m].mean()) if m.sum() >= 5 else None)
        tvals = [t.params[p] for t in top if p in t.params
                 and isinstance(t.params[p], (int, float))]
        dep[p] = {"bin_means": [round(b, 3) if b is not None else None for b in binm],
                  "top_range": [round(float(min(tvals)), 3), round(float(max(tvals)), 3)] if tvals else None}
    out["dependence"] = dep

    sym = {}
    for p in params:
        if not p.endswith("_buy"):
            continue
        q = p[:-4] + "_sell"
        pairs = [(t.params[p], t.params[q]) for t in top if p in t.params and q in t.params
                 and isinstance(t.params[p], (int, float)) and isinstance(t.params[q], (int, float))]
        if len(pairs) < 5:
            continue
        a = np.array([r[0] for r in pairs], dtype=float)
        b = np.array([r[1] for r in pairs], dtype=float)
        denom = (np.abs(a) + np.abs(b)).mean() or 1.0
        sym[p[:-4]] = {"mean_abs_diff_rel": round(float(np.abs(a - b).mean() / denom), 3),
                       "top_n": len(pairs)}
    out["symmetry_top"] = sym

    # top-10 with pits
    rows = []
    df = None
    try:
        from python_bridge.catalog.store import RunCatalog
        cat = RunCatalog(cat_dir)
        df = cat.query("SELECT run_id, MAX(recovery_factor) rf, MAX(profit) np, MAX(trades) tr "
                       "FROM test_runs WHERE recovery_factor IS NOT NULL "
                       "GROUP BY run_id ORDER BY rf DESC LIMIT 10")
    except Exception:  # noqa: BLE001
        pass
    if df is not None:
        for _, r in df.iterrows():
            card = next(iter(glob.glob(os.path.join(cat_dir, f"*_{r['run_id']}.json"))), None)
            p = profile_card(card) if card else None
            rows.append({"run_id": r["run_id"], "recf": round(float(r["rf"]), 3),
                         "net_profit": round(float(r["np"]), 2), "trades": int(r["tr"]),
                         "pit_score": p.pit_score if p else None,
                         "worst_pit_pct": p.worst_pit_pct if p else None})
    out["top10"] = rows
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("catalogs", nargs="+")
    ap.add_argument("--out")
    ap.add_argument("--top-frac", type=float, default=0.1)
    args = ap.parse_args()
    results = [analyze(c, args.top_frac) for c in args.catalogs]
    text = json.dumps(results, ensure_ascii=False, indent=1)
    print(text)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)


if __name__ == "__main__":
    main()
