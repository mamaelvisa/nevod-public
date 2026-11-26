"""Shared helpers of the dw-08 tests: seeded synthetic series and naive O(n^2) references."""
import math
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

SEEDS = (1, 2, 3, 4, 5)


def series(seed, n=420, nan_frac=0.0, tie_frac=0.0, constant=False):
    """Positive random series with optional NaN holes and tied blocks (values rounded to a coarse grid)."""
    rs = np.random.default_rng(seed)
    x = np.abs(rs.standard_normal(n)) * 0.3 + 0.6
    if constant:
        x = np.full(n, 0.7)
    if tie_frac > 0:
        x = np.round(x, 1)
        x[rs.random(n) < tie_frac] = 0.7
    if nan_frac > 0:
        x[rs.random(n) < nan_frac] = np.nan
    return x


def naive_rank(v, window, min_hist):
    """Plain-Python percentile rank against the trailing window, ties split."""
    out = []
    for i, x in enumerate(v):
        if math.isnan(x):
            out.append(math.nan)
            continue
        h = [y for y in v[max(0, i - window):i] if not math.isnan(y)]
        if len(h) < min_hist:
            out.append(math.nan)
            continue
        lt = sum(1 for y in h if y < x)
        eq = sum(1 for y in h if y == x)
        out.append(100.0 * (lt + 0.5 * eq) / len(h))
    return np.array(out)


def naive_prior_mean(x, k):
    out = []
    for i in range(len(x)):
        w = list(x[i - k:i]) if i >= k else []
        out.append(math.nan if len(w) < k or any(math.isnan(y) for y in w) else sum(w) / k)
    return np.array(out)


def naive_prior_range(high, low, k):
    out = []
    for i in range(len(high)):
        if i < k:
            out.append(math.nan)
            continue
        h, l = max(high[i - k:i]), min(low[i - k:i])
        out.append((h - l) / ((h + l) / 2.0) * 100.0)
    return np.array(out)


def naive_cusum(rng, k, window, min_hist):
    x = [math.log(max(r, 1e-12)) for r in rng]
    n = len(x)
    z = [math.nan] * n
    for j in range(n):
        h = [y for y in x[max(0, j - window):j] if not math.isnan(y)]
        if len(h) < min_hist or math.isnan(x[j]):
            continue
        med = float(np.median(h))
        mad = 1.4826 * float(np.median([abs(y - med) for y in h]))
        if mad > 0:
            z[j] = (x[j] - med) / mad
    state, s, seen = [], 0.0, False
    for i in range(n):
        state.append(s if seen else math.nan)
        if not math.isnan(z[i]):
            s = max(0.0, s + z[i] - k)
            seen = True
    return np.array(state)


def same(a, b):
    """Array equality with NaN == NaN."""
    return np.array_equal(np.asarray(a, dtype=float), np.asarray(b, dtype=float), equal_nan=True)


def tail_perturbed(x, i, seed):
    """Copy of x with every element after index i replaced by fresh random values (NaN holes included)."""
    rs = np.random.default_rng(seed)
    y = np.array(x, dtype=float)
    y[i + 1:] = np.abs(rs.standard_normal(len(y) - i - 1)) * 5.0 + 0.1
    if len(y) - i - 1 > 3:
        y[i + 2] = np.nan
    return y


def close(a, b, tol=1e-9):
    """NaN pattern identical and values equal to tol (cumsum differences are not bit-identical to a direct sum)."""
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    return a.shape == b.shape and np.array_equal(np.isnan(a), np.isnan(b)) and np.allclose(a[~np.isnan(a)], b[~np.isnan(b)], rtol=tol, atol=tol)
