# -*- coding: utf-8 -*-
"""T51: is the OOS outcome of a grid fold predictable from price features
of the window - computed either ON the OOS window itself (mode A, an
upper bound of explainability: nobody knows the window's prices before
it happens) or on the PREVIOUS quarter (mode B, an honest forecast that
could actually gate a live decision)?

Data. Outcomes come from run_catalog/*/wf_state.json: the champion of a
fold is is_top[0].run_id, its OOS result is the matching oos_net_liq in
oos_rows, normalized by the run's deposit. Features come from H1 bars in
tick_cache via scripts/stress_windows.py (_load_h1 / measure), extended
with day-level features computed here.

Features per (symbol, quarter):
    run         largest one-sided price move inside the window, %
    absret      |close_end / close_start - 1|, %
    ret         same, signed, %
    vol         realized hourly volatility, annualized, %
    trend_days  share of days with |close-open| > 0.7 * (high-low)
    gap_day     largest day-to-day gap (prev close -> next open), %

Honesty rules baked in (the lab has been burned by both):
  * One calendar window enters the sample once PER SYMBOL, and symbols
    share quarters, so observations cluster by quarter. Every p-value
    here is a permutation test that permutes QUARTERS as blocks (the
    feature-vs-outcome link is broken by re-pairing quarters, never by
    shuffling individual observations), and the CV is leave-one-QUARTER-
    out: all symbols of the held-out quarter leave together.
  * No model search. The predictive model is fixed a priori: logistic
    (sign) / linear (magnitude) regression on the three features named
    in --model-features, tiny ridge for numeric stability, nothing else
    is ever tried.

Usage:
  python -X utf8 scripts/fold_regime_regression.py
  python -X utf8 scripts/fold_regime_regression.py --runs T3_EURCAD T3_GBPUSD
  python -X utf8 scripts/fold_regime_regression.py --dump-rows
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATALOG = os.path.join(ROOT, "run_catalog")

DEFAULT_RUNS = [
    "T3_EURCAD", "T3_USDCAD", "T3_GBPUSD",
    "T13R_GBPJPY", "T13R_CADJPY",
    "T36_AUDCAD", "T36_GBPCHF", "T36_CADCHF", "T36_AUDNZD",
    "T42_XAUUSD_1M",
]
DEFAULT_DEPOSIT = 10000.0
DEFAULT_DEPOSIT_OVERRIDES = {"T42_XAUUSD_1M": 1000000.0}

FEATURES = ["run", "absret", "ret", "vol", "trend_days", "gap_day"]


def _load_stress_windows():
    """Import scripts/stress_windows.py by path (it is not a package)."""
    p = os.path.join(ROOT, "scripts", "stress_windows.py")
    spec = importlib.util.spec_from_file_location("stress_windows", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------- outcomes

def _symbol_of(run_name: str) -> str | None:
    m = re.search(r"_([A-Z]{6})(?=_|$)", run_name)
    return m.group(1) if m else None


def load_outcomes(runs: list[str], deposits: dict[str, float]) -> list[dict]:
    """One record per completed fold: symbol, quarter, normalized outcome.

    A fold counts only if the champion (is_top[0].run_id) has a non-null
    oos_net_liq in oos_rows. Anything else is reported out loud and
    skipped - a silently absorbed fold would bias the sample toward
    whatever finishes first.
    """
    out = []
    for name in runs:
        path = os.path.join(CATALOG, name, "wf_state.json")
        sym = _symbol_of(name)
        if sym is None:
            print(f"!! {name}: cannot parse symbol from run name, skipped")
            continue
        try:
            d = json.load(open(path, encoding="utf-8"))
        except Exception as e:                               # noqa: BLE001
            print(f"!! {name}: cannot read wf_state.json ({e}), skipped")
            continue
        dep = deposits.get(name, DEFAULT_DEPOSIT)
        for fk in sorted(d.get("folds") or {}):
            v = d["folds"][fk]
            oos = v.get("oos") or []
            rows = v.get("oos_rows") or []
            top = (v.get("is_top") or [{}])[0].get("run_id")
            if len(oos) != 2 or not rows or not top:
                print(f"   {name}/{fk}: no completed OOS, skipped")
                continue
            r = next((x for x in rows if x.get("run_id") == top), None)
            if r is None or r.get("oos_net_liq") is None:
                print(f"   {name}/{fk}: champion {top} has no oos_net_liq, skipped")
                continue
            out.append({
                "run": name, "symbol": sym, "fold": fk,
                "q_start": oos[0][:10], "q_end": oos[1][:10],
                "net_liq": float(r["oos_net_liq"]),
                "y": float(r["oos_net_liq"]) / dep * 100.0,   # % of deposit
            })
    return out


# ---------------------------------------------------------------- features

def window_features(sw, df, start: str, end: str) -> dict | None:
    """All six features for one [start, end) window of one symbol.

    vol / run come from stress_windows.measure (same math the lab already
    trusts); the rest are day-level and computed here.
    """
    import pandas as pd
    base = sw.measure(df, start, end)
    if base is None:
        return None
    g = df[(df["dt"] >= pd.Timestamp(start, tz="UTC")) &
           (df["dt"] < pd.Timestamp(end, tz="UTC"))]
    c = g["close"].to_numpy()
    ret = float((c[-1] / c[0] - 1) * 100)
    day = g.groupby(g["dt"].dt.date).agg(
        o=("open", "first"), h=("high", "max"),
        l=("low", "min"), c=("close", "last"))
    if len(day) < 30:
        return None
    rng = day["h"] - day["l"]
    body = (day["c"] - day["o"]).abs()
    ok = rng > 0
    trend_days = float((body[ok] > 0.7 * rng[ok]).mean())
    gaps = (day["o"] - day["c"].shift(1)).abs() / day["c"].shift(1)
    gap_day = float(gaps.max() * 100) if gaps.notna().any() else 0.0
    return {"run": base["run"], "absret": abs(ret), "ret": ret,
            "vol": base["vol"], "trend_days": trend_days, "gap_day": gap_day}


def attach_features(records: list[dict]) -> list[dict]:
    """Mode A (the OOS window itself) and mode B (previous quarter)."""
    import pandas as pd
    sw = _load_stress_windows()
    cache: dict[str, object] = {}
    kept = []
    for r in records:
        sym = r["symbol"]
        if sym not in cache:
            cache[sym] = sw._load_h1(sym)
        df = cache[sym]
        if df is None:
            print(f"!! {sym}: no usable H1 history, fold dropped")
            continue
        a = window_features(sw, df, r["q_start"], r["q_end"])
        p0 = pd.Timestamp(r["q_start"], tz="UTC") - pd.DateOffset(months=3)
        b = window_features(sw, df, str(p0.date()), r["q_start"])
        if a is None or b is None:
            print(f"!! {sym} {r['q_start']}: not enough bars, fold dropped")
            continue
        r["A"], r["B"] = a, b
        kept.append(r)
    return kept


# ---------------------------------------------------------------- statistics

def _ranks(x: list[float]) -> list[float]:
    """Average ranks (1-based), ties averaged."""
    order = sorted(range(len(x)), key=lambda i: x[i])
    ranks = [0.0] * len(x)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and x[order[j + 1]] == x[order[i]]:
            j += 1
        avg = (i + j) / 2 + 1
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    return ranks


def spearman(x: list[float], y: list[float]) -> float:
    rx, ry = _ranks(x), _ranks(y)
    n = len(x)
    mx = sum(rx) / n
    my = sum(ry) / n
    sxy = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    sx = math.sqrt(sum((a - mx) ** 2 for a in rx))
    sy = math.sqrt(sum((b - my) ** 2 for b in ry))
    if sx == 0 or sy == 0:
        return 0.0
    return sxy / (sx * sy)


def quarter_perm_pvalue(records: list[dict], mode: str, feat: str,
                        trials: int = 20000, seed: int = 20260810) -> tuple[float, float]:
    """Pooled Spearman rho and a quarter-block permutation p-value.

    The null is broken by re-pairing QUARTERS: feature of quarter q gets
    matched with outcomes of quarter pi(q), for every symbol at once.
    Shuffling individual observations instead would pretend that 10
    symbols in one quarter are 10 independent events - they are not
    (joint_tail_census: legs of a basket lose TOGETHER).
    """
    import random
    feats = {(r["symbol"], r["q_start"]): r[mode][feat] for r in records}
    outs = {(r["symbol"], r["q_start"]): r["y"] for r in records}
    quarters = sorted({r["q_start"] for r in records})
    xs = [feats[k] for k in sorted(feats)]
    ys = [outs[k] for k in sorted(feats)]
    obs = spearman(xs, ys)
    rnd = random.Random(seed)
    ge = 0
    for _ in range(trials):
        perm = quarters[:]
        rnd.shuffle(perm)
        remap = dict(zip(quarters, perm))
        px, py = [], []
        for (sym, q) in sorted(feats):
            k2 = (sym, remap[q])
            if k2 in outs:
                px.append(feats[(sym, q)])
                py.append(outs[k2])
        if len(px) > 4 and abs(spearman(px, py)) >= abs(obs):
            ge += 1
    return obs, (ge + 1) / (trials + 1)


def within_symbol_rho(records: list[dict], mode: str, feat: str) -> float:
    """Mean per-symbol Spearman - immune to symbol-level offsets."""
    by: dict[str, list[tuple[float, float]]] = {}
    for r in records:
        by.setdefault(r["symbol"], []).append((r[mode][feat], r["y"]))
    rhos = [spearman([a for a, _ in v], [b for _, b in v])
            for v in by.values() if len(v) >= 5]
    return sum(rhos) / len(rhos) if rhos else float("nan")


# ------------------------------------------------------------- fixed models

def _standardize(X, mu=None, sd=None):
    import numpy as np
    X = np.asarray(X, dtype=float)
    if mu is None:
        mu = X.mean(axis=0)
        sd = X.std(axis=0)
        sd[sd == 0] = 1.0
    return (X - mu) / sd, mu, sd


def _logit_fit(X, y, ridge: float = 1e-2):
    """Plain Newton-IRLS logistic regression with a tiny ridge. No search."""
    import numpy as np
    Xb = np.hstack([np.ones((X.shape[0], 1)), X])
    beta = np.zeros(Xb.shape[1])
    for _ in range(50):
        p = 1.0 / (1.0 + np.exp(-Xb @ beta))
        W = p * (1 - p)
        H = Xb.T @ (Xb * W[:, None]) + ridge * np.eye(Xb.shape[1])
        g = Xb.T @ (y - p) - ridge * beta
        step = np.linalg.solve(H, g)
        beta += step
        if np.abs(step).max() < 1e-8:
            break
    return beta


def _logit_predict(beta, X):
    import numpy as np
    Xb = np.hstack([np.ones((X.shape[0], 1)), X])
    return 1.0 / (1.0 + np.exp(-Xb @ beta))


def _linreg_fit(X, y, ridge: float = 1e-2):
    import numpy as np
    Xb = np.hstack([np.ones((X.shape[0], 1)), X])
    return np.linalg.solve(Xb.T @ Xb + ridge * np.eye(Xb.shape[1]), Xb.T @ y)


def _linreg_predict(beta, X):
    import numpy as np
    Xb = np.hstack([np.ones((X.shape[0], 1)), X])
    return Xb @ beta


def loqo_cv(records: list[dict], mode: str, feats: list[str]) -> dict:
    """Leave-one-QUARTER-out CV with the fixed model.

    Returns sign accuracy (logistic) vs the base rate, and the Spearman
    between out-of-fold linear predictions and actual outcomes.
    """
    import numpy as np
    quarters = sorted({r["q_start"] for r in records})
    y_true, y_sign_pred, y_lin_pred = [], [], []
    for q in quarters:
        tr = [r for r in records if r["q_start"] != q]
        te = [r for r in records if r["q_start"] == q]
        Xtr = [[r[mode][f] for f in feats] for r in tr]
        Xte = [[r[mode][f] for f in feats] for r in te]
        ytr = np.array([1.0 if r["y"] > 0 else 0.0 for r in tr])
        Xtr, mu, sd = _standardize(Xtr)
        Xte, _, _ = _standardize(Xte, mu, sd)
        bl = _logit_fit(Xtr, ytr)
        br = _linreg_fit(Xtr, np.array([r["y"] for r in tr]))
        pl = _logit_predict(bl, Xte)
        pr = _linreg_predict(br, Xte)
        for r, ps, pv in zip(te, pl, pr):
            y_true.append(r["y"])
            y_sign_pred.append(1.0 if ps > 0.5 else 0.0)
            y_lin_pred.append(float(pv))
    y_true_sign = [1.0 if v > 0 else 0.0 for v in y_true]
    acc = sum(1 for a, b in zip(y_sign_pred, y_true_sign) if a == b) / len(y_true)
    base = max(sum(y_true_sign), len(y_true) - sum(y_true_sign)) / len(y_true)
    rho = spearman(y_lin_pred, y_true)
    return {"acc": acc, "base": base, "rho_oof": rho, "n": len(y_true)}


def cv_perm_pvalue(records: list[dict], mode: str, feats: list[str],
                   obs: dict, trials: int = 2000,
                   seed: int = 20260812) -> tuple[float, float]:
    """Quarter-block permutation p-values for the CV metrics themselves.

    An out-of-fold Spearman of 0.4 on 96 clustered observations can still
    be luck of ten quarters. Null: outcomes are re-paired across quarters
    (features kept), the WHOLE leave-one-quarter-out CV is re-run, and we
    count how often the permuted CV matches the observed sign accuracy /
    OOF Spearman. One-sided, because only 'better than chance' matters.
    """
    import random
    outs = {(r["symbol"], r["q_start"]): r["y"] for r in records}
    quarters = sorted({r["q_start"] for r in records})
    rnd = random.Random(seed)
    ge_acc = ge_rho = 0
    for _ in range(trials):
        perm = quarters[:]
        rnd.shuffle(perm)
        remap = dict(zip(quarters, perm))
        prec = []
        for r in records:
            k2 = (r["symbol"], remap[r["q_start"]])
            if k2 in outs:
                prec.append({**r, "y": outs[k2]})
        cv = loqo_cv(prec, mode, feats)
        if cv["acc"] >= obs["acc"]:
            ge_acc += 1
        if cv["rho_oof"] >= obs["rho_oof"]:
            ge_rho += 1
    return (ge_acc + 1) / (trials + 1), (ge_rho + 1) / (trials + 1)


# ----------------------------------------------------------------- reporting

def main() -> int:
    ap = argparse.ArgumentParser(description="T51 fold-regime regression")
    ap.add_argument("--runs", nargs="*", default=DEFAULT_RUNS)
    ap.add_argument("--deposit", type=float, default=DEFAULT_DEPOSIT)
    ap.add_argument("--deposit-override", nargs="*", default=None,
                    metavar="RUN=VALUE",
                    help="per-run deposit, default: T42_XAUUSD_1M=1000000")
    ap.add_argument("--model-features", nargs="*",
                    default=["run", "vol", "trend_days"],
                    help="the FIXED feature set for CV models (no search)")
    ap.add_argument("--trials", type=int, default=20000)
    ap.add_argument("--cv-trials", type=int, default=2000,
                    help="permutations for the CV-metric p-values")
    ap.add_argument("--dump-rows", action="store_true",
                    help="print every (symbol, quarter) row with features")
    a = ap.parse_args()

    deposits = dict(DEFAULT_DEPOSIT_OVERRIDES)
    if a.deposit_override is not None:
        deposits = {}
        for kv in a.deposit_override:
            k, v = kv.split("=", 1)
            deposits[k] = float(v)

    recs = load_outcomes(a.runs, deposits)
    recs = attach_features(recs)
    if len(recs) < 20:
        raise SystemExit(f"only {len(recs)} usable folds - not enough to say anything")

    n_pos = sum(1 for r in recs if r["y"] > 0)
    quarters = sorted({r["q_start"] for r in recs})
    print(f"\nнаблюдений: {len(recs)} (символов: "
          f"{len({r['symbol'] for r in recs})}, кварталов: {len(quarters)})")
    print(f"положительных фолдов: {n_pos}/{len(recs)} "
          f"({n_pos / len(recs) * 100:.0f}%) - это базовая доля для CV по знаку")
    print("целевая переменная: oos_net_liq чемпиона / депозит, %")

    if a.dump_rows:
        print(f"\n{'символ':<8} {'квартал':<11} {'y%':>8}  "
              + " ".join(f"{f + '(A)':>10}" for f in FEATURES)
              + "  " + " ".join(f"{f + '(B)':>10}" for f in FEATURES))
        for r in sorted(recs, key=lambda r: (r["symbol"], r["q_start"])):
            print(f"{r['symbol']:<8} {r['q_start']:<11} {r['y']:>8.2f}  "
                  + " ".join(f"{r['A'][f]:>10.3f}" for f in FEATURES)
                  + "  " + " ".join(f"{r['B'][f]:>10.3f}" for f in FEATURES))

    print("\nСпирмен признак-исход (p - перестановка кварталов блоками, "
          f"{a.trials} перемешиваний; rho_sym - средний Спирмен внутри символа)")
    print(f"{'признак':<12} {'A: rho':>8} {'p':>7} {'rho_sym':>8}"
          f"   {'B: rho':>8} {'p':>7} {'rho_sym':>8}")
    for f in FEATURES:
        ra, pa = quarter_perm_pvalue(recs, "A", f, a.trials)
        rb, pb = quarter_perm_pvalue(recs, "B", f, a.trials, seed=20260811)
        wa = within_symbol_rho(recs, "A", f)
        wb = within_symbol_rho(recs, "B", f)
        print(f"{f:<12} {ra:>8.3f} {pa:>7.3f} {wa:>8.3f}"
              f"   {rb:>8.3f} {pb:>7.3f} {wb:>8.3f}")

    print(f"\nCV leave-one-QUARTER-out, фиксированная модель на признаках "
          f"{a.model_features} (логистическая - знак, линейная - величина):")
    for mode, label in [("A", "A (признаки самого OOS-окна, верхняя граница)"),
                        ("B", "B (признаки предыдущего квартала, честный прогноз)")]:
        cv = loqo_cv(recs, mode, a.model_features)
        p_acc, p_rho = cv_perm_pvalue(recs, mode, a.model_features, cv,
                                      trials=a.cv_trials)
        print(f"  режим {label}:")
        print(f"    знак: точность {cv['acc'] * 100:.1f}% против базовой "
              f"{cv['base'] * 100:.1f}% (n={cv['n']}, p={p_acc:.3f})")
        print(f"    величина: Спирмен OOF-прогноз vs факт = "
              f"{cv['rho_oof']:.3f} (p={p_rho:.3f})")

    print("\nсводка по кварталам (средний y% по символам):")
    print(f"{'квартал':<12} {'n':>3} {'ср. y%':>8} {'полож.':>7}")
    for q in quarters:
        g = [r for r in recs if r["q_start"] == q]
        pos = sum(1 for r in g if r["y"] > 0)
        print(f"{q:<12} {len(g):>3} {sum(r['y'] for r in g) / len(g):>8.2f} "
              f"{pos:>4}/{len(g)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
