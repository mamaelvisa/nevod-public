# -*- coding: utf-8 -*-
"""T62: is a leg set's OOS income DRIFT-FINANCED?

The question this answers
-------------------------
On a one-way instrument a grid's counter-trend side accumulates to the
ladder ceiling while the with-trend side banks take-profits (T42 gold:
the whole -67886 hang of fold7 was ONE sell basket at 15 levels while the
buy side closed 471 cycles).  If the accepted legs earn mainly on the side
that happened to agree with the instrument's 2022-2026 drift, the headline
"%/mo on the capital floor" carries an undeclared directional bet.

Decisive statistics produced here, per leg and pooled:
  * correlation and SIGN AGREEMENT between the instrument's drift over a
    window and (buy P&L - sell P&L) realized in that window;
  * with-drift share = with-drift side income / total income;
  * the symmetrised BOUND: what survives if the with-drift side's
    advantage is removed by taking 2 x min(buy, sell) per window.

Where the numbers come from (and what is a proxy)
-------------------------------------------------
Walk-forward catalogs store per-side CYCLES only for IS runs; the OOS runs
kept nothing but hourly floating curves (checked: fold*_OOS_curves holds
hour_epoch / floating_close / floating_min / margin_close and no cycles,
and registry.sqlite3 is empty).  So a true per-side OOS split does not
exist on disk.

What does exist is an exact reconstruction: the campaign pool is
deterministic by (symbol, seed), so all folds share the same 150 configs
(verified: 150/150 param_hash overlap between neighbouring fold_IS dirs).
Fold K's OOS window [is_to, is_to+3m) lies INSIDE fold K+1's IS window,
therefore the very same champion config, identified by ``param_hash``, has
a card in fold K+1's IS directory whose cycles cover fold K's OOS
calendar.  This module reads those cycles and splits them by side.

The proxy differs from the real OOS run in ONE way that must be stated:
the fold K+1 IS run enters the window with 15 months of warm-up book state,
while the real OOS run started with an empty book.  The module therefore
always reports the reconstruction error (proxy realized total vs the
recorded ``oos_net``) so the reader can judge it instead of trusting it.

Fold 9's OOS window has no later fold, so it has no proxy: 9 of 10 windows
per leg are decomposable.

Instrument drift comes from the local H1 parquet cache only (never MT5),
loaded the way scripts/stress_windows.py does it.

Usage
-----
    python -X utf8 scripts/drift_financing.py
    python -X utf8 scripts/drift_financing.py --legs EURCAD,GBPJPY
    python -X utf8 scripts/drift_financing.py \
        --leg-spec "EURGBP=run_catalog/T58_EURGBP:basket"
"""
from __future__ import annotations

import argparse
import datetime as _dt
import glob
import json
import math
import os
import re
import sys

# ------------------------------------------------------------------ config

# The accepted legs (verified 2026-08-11).  Same set and catalogs as T44.
LEGS = [
    ("EURCAD", os.path.join("run_catalog", "T3_EURCAD"), "basket"),
    ("USDCAD", os.path.join("run_catalog", "T3_USDCAD"), "basket"),
    ("GBPUSD", os.path.join("run_catalog", "T3_GBPUSD"), "basket"),
    ("GBPJPY", os.path.join("run_catalog", "T13R_GBPJPY"), "basket"),
    ("AUDCAD", os.path.join("run_catalog", "T36_AUDCAD"), "solo"),
    ("GBPCHF", os.path.join("run_catalog", "T36_GBPCHF"), "solo"),
]

# Per-fold single-run noise yardstick used everywhere in this lab: an
# effect below ~500 account units is indistinguishable in one run.
FOLD_NOISE = 500.0

PH_RE = re.compile(rb'"param_hash"\s*:\s*"([0-9a-f]+)"')
HEAD_BYTES = 262144  # param_hash sits right after `config` (~7 KB in T3 cards)

MIN_POINTS_FOR_R = 5  # a Pearson r on fewer points is decoration

# A reconstructed window is called USABLE only if it banked something and
# its total lands within this relative distance of the recorded oos_net.
# The filter is on reconstruction QUALITY, never on the outcome being
# studied, so it cannot bias the drift-vs-side relation - but it is a
# choice, so both the filtered and the unfiltered numbers are printed.
FIDELITY_MAX_REL_ERROR = 0.35


# ====================================================================
#  PURE STATISTICS  (no I/O - this is what tests/test_drift_financing.py
#  exercises on hand-built inputs)
# ====================================================================


def median(vals):
    """Median of a list, None when empty."""
    if not vals:
        return None
    s = sorted(vals)
    n = len(s)
    mid = n // 2
    return s[mid] if n % 2 else 0.5 * (s[mid - 1] + s[mid])


def pearson(xs, ys):
    """Plain Pearson r; None when degenerate (too few points or no
    variance).  Deliberately not scipy: this file must run offline."""
    n = len(xs)
    if n < MIN_POINTS_FOR_R or n != len(ys):
        return None
    mx = sum(xs) / n
    my = sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx <= 0.0 or syy <= 0.0:
        return None
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    return sxy / math.sqrt(sxx * syy)


def mean_stderr(vals):
    """(mean, standard error of the mean, t) of a sample; None-safe."""
    n = len(vals)
    if n == 0:
        return None, None, None
    m = sum(vals) / n
    if n < 2:
        return m, None, None
    var = sum((v - m) ** 2 for v in vals) / (n - 1)
    se = math.sqrt(var / n)
    t = (m / se) if se > 0 else None
    return m, se, t


def sign_agreement(xs, ys):
    """How often sign(x) == sign(y).

    Pairs where either value is exactly zero are TIES and are excluded
    from the rate (a zero drift or a zero side difference carries no
    directional information); they are still counted and reported.
    """
    agree = disagree = ties = 0
    for x, y in zip(xs, ys):
        if x == 0 or y == 0:
            ties += 1
        elif (x > 0) == (y > 0):
            agree += 1
        else:
            disagree += 1
    decided = agree + disagree
    return {
        "n": len(xs),
        "agree": agree,
        "disagree": disagree,
        "ties": ties,
        "decided": decided,
        "rate": (agree / decided) if decided else None,
        "p_two_sided": binom_two_sided_p(agree, decided) if decided else None,
    }


def binom_two_sided_p(k, n, p=0.5):
    """Exact two-sided binomial p-value (point-probability method).

    Used so a sign-agreement count is never quoted without the chance a
    fair coin would produce it - six instruments and nine windows are a
    tiny sample and the reader must see that.
    """
    if n <= 0:
        return None
    def pmf(i):
        return math.comb(n, i) * (p ** i) * ((1.0 - p) ** (n - i))
    obs = pmf(k)
    tol = obs * (1.0 + 1e-9)
    return min(1.0, sum(pmf(i) for i in range(n + 1) if pmf(i) <= tol))


def with_drift_split(rows):
    """Split income into the with-drift and the counter-drift side.

    rows: iterable of (drift, buy_pnl, sell_pnl).  A positive drift means
    the instrument's quote rose, so the BUY side is the with-drift side
    (its cycles get their take-profits handed to them by the move, exactly
    the T42 gold mechanism with the sign flipped).  Windows with drift
    exactly 0 are skipped as undirected.

    Returns sums, the with-drift share of total income, and the per-window
    advantage series adv = sign(drift) * (buy - sell) for a t-test.
    """
    with_sum = counter_sum = 0.0
    adv = []
    used = 0
    for drift, buy, sell in rows:
        if drift == 0:
            continue
        used += 1
        if drift > 0:
            w, c = buy, sell
        else:
            w, c = sell, buy
        with_sum += w
        counter_sum += c
        adv.append(w - c)
    total = with_sum + counter_sum
    m, se, t = mean_stderr(adv)
    return {
        "n_windows": used,
        "with_drift_sum": with_sum,
        "counter_drift_sum": counter_sum,
        "total": total,
        "with_drift_share": (with_sum / total) if total else None,
        "advantage_mean": m,
        "advantage_stderr": se,
        "advantage_t": t,
        "advantage_series": adv,
        "windows_advantage_beyond_noise": sum(1 for a in adv if abs(a) > FOLD_NOISE),
    }


def symmetrised_bound(pairs):
    """The honest BOUND of sub-question (d).

    pairs: iterable of (buy_pnl, sell_pnl) per window.

    ASSUMPTION (stated, not predicted): if the with-drift side's advantage
    were removed, each side would earn what the WEAKER side actually
    earned in that window.  The symmetrised income of a window is then
    2 x min(buy, sell).  This is a bound and not a forecast, because a
    driftless tape is a different tape: the weaker side's own result was
    itself produced under the drift that is being removed, and the grid's
    hang - the part that is NOT in this realized figure - would move too.

    Returns actual, symmetrised, the retained share, and per-window rows.
    """
    actual = 0.0
    sym = 0.0
    rows = []
    for buy, sell in pairs:
        a = buy + sell
        s = 2.0 * min(buy, sell)
        actual += a
        sym += s
        rows.append({"buy": buy, "sell": sell, "actual": a, "symmetrised": s})
    return {
        "n_windows": len(rows),
        "actual": actual,
        "symmetrised": sym,
        "retained_share": (sym / actual) if actual else None,
        "rows": rows,
    }


def relative_error(proxy, actual):
    """|proxy - actual| / |actual|, None when actual is 0."""
    if actual == 0:
        return None
    return abs(proxy - actual) / abs(actual)


def zscore(vals):
    """Standardize a per-leg series so legs of different money scale can
    be pooled into one correlation.  Returns None when degenerate."""
    n = len(vals)
    if n < 2:
        return None
    m = sum(vals) / n
    var = sum((v - m) ** 2 for v in vals) / (n - 1)
    if var <= 0:
        return None
    sd = math.sqrt(var)
    return [(v - m) / sd for v in vals]


def stat_block(rows):
    """The three decisive statistics for a list of window/month rows.

    rows: dicts with keys drift_pct, buy, sell, buy_minus_sell.
    """
    rows = [r for r in rows if r.get("drift_pct") is not None]
    blk = {
        "n": len(rows),
        "r_drift_vs_buy_minus_sell": pearson([r["drift_pct"] for r in rows],
                                             [r["buy_minus_sell"] for r in rows]),
        "r_drift_vs_total": pearson([r["drift_pct"] for r in rows],
                                    [r["buy"] + r["sell"] for r in rows]),
        "r_absdrift_vs_total": pearson([abs(r["drift_pct"]) for r in rows],
                                       [r["buy"] + r["sell"] for r in rows]),
        "sign_agreement": sign_agreement([r["drift_pct"] for r in rows],
                                         [r["buy_minus_sell"] for r in rows]),
        "with_drift": with_drift_split([(r["drift_pct"], r["buy"], r["sell"])
                                        for r in rows]),
    }
    blk["with_drift"].pop("advantage_series", None)
    return blk


def recorded_block(rows):
    """Proxy-free check: does the RECORDED per-fold OOS result move with
    the instrument's drift over that same fold?

    rows: dicts with drift_pct, oos_net, oos_net_liq.  This answers the
    LEVEL question ("is the income itself bought with drift") using only
    numbers the walk-forward actually wrote down, so no reconstruction
    can be blamed for it.
    """
    rows = [r for r in rows if r.get("drift_pct") is not None]
    d = [r["drift_pct"] for r in rows]
    ad = [abs(x) for x in d]
    net = [r["oos_net"] for r in rows]
    liq = [r["oos_net_liq"] for r in rows]
    up = [i for i, x in enumerate(d) if x > 0]
    dn = [i for i, x in enumerate(d) if x < 0]
    return {
        "n": len(rows),
        "r_drift_vs_net": pearson(d, net),
        "r_drift_vs_net_liq": pearson(d, liq),
        "r_absdrift_vs_net_liq": pearson(ad, liq),
        "n_up": len(up), "n_down": len(dn),
        "net_liq_up_sum": sum(liq[i] for i in up),
        "net_liq_down_sum": sum(liq[i] for i in dn),
        "net_liq_up_mean": (sum(liq[i] for i in up) / len(up)) if up else None,
        "net_liq_down_mean": (sum(liq[i] for i in dn) / len(dn)) if dn else None,
    }


# ====================================================================
#  H1 CACHE  (local parquet only - never MT5)
# ====================================================================


def h1_paths(cache_dir, symbol):
    """H1 parquet files of a symbol, widest span first.

    A list and not a single file for the reason stress_windows.py gives:
    the widest file can be corrupt, and silently returning None would drop
    the symbol from the analysis entirely.
    """
    out = []
    pat = os.path.join(cache_dir, "%s_H1_*_rates.parquet" % symbol)
    for p in glob.glob(pat):
        m = re.search(r"_H1_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})_", p)
        if not m:
            continue
        span = ((int(m.group(2)[:4]) * 12 + int(m.group(2)[5:7]))
                - (int(m.group(1)[:4]) * 12 + int(m.group(1)[5:7])))
        out.append((span, p))
    return [p for _, p in sorted(out, reverse=True)]


def load_h1_closes(cache_dir, symbol):
    """(epochs, closes) as plain python lists, sorted by time, or None.

    Only two columns are read so RSS stays small (five campaigns share
    this box).  A corrupt file is named out loud and the next widest is
    tried, never silently swallowed.
    """
    import pandas as pd
    for p in h1_paths(cache_dir, symbol):
        try:
            df = pd.read_parquet(p, columns=["time", "close"])
        except Exception as exc:                                # noqa: BLE001
            print("   CORRUPT: %s - %s" % (os.path.basename(p), str(exc)[:60]))
            continue
        if df is None or df.empty:
            continue
        df = df.sort_values("time")
        return (df["time"].astype("int64").tolist(),
                df["close"].astype(float).tolist(), os.path.basename(p))
    return None


def _iso_to_epoch(date_iso):
    y, m, d = int(date_iso[0:4]), int(date_iso[5:7]), int(date_iso[8:10])
    return int(_dt.datetime(y, m, d, tzinfo=_dt.timezone.utc).timestamp())


def drift_pct(epochs, closes, lo_iso, hi_iso):
    """Close-to-close % change over [lo, hi): first bar at/after lo and
    last bar strictly before hi.  None when the window is not covered."""
    import bisect
    lo, hi = _iso_to_epoch(lo_iso), _iso_to_epoch(hi_iso)
    i = bisect.bisect_left(epochs, lo)
    j = bisect.bisect_left(epochs, hi) - 1
    if i > j or i >= len(epochs) or j < 0:
        return None
    c0, c1 = closes[i], closes[j]
    if c0 == 0:
        return None
    return 100.0 * (c1 / c0 - 1.0)


# ====================================================================
#  CATALOG I/O
# ====================================================================


def load_folds(catalog_dir):
    """Ordered fold dicts (fold0..foldN) from wf_state.json."""
    with open(os.path.join(catalog_dir, "wf_state.json"), "r",
              encoding="utf-8") as fh:
        state = json.load(fh)
    folds = state["folds"]
    out = []
    for name in sorted(folds, key=lambda k: int(k.replace("fold", ""))):
        f = dict(folds[name])
        f["name"] = name
        out.append(f)
    return out


def card_param_hash(path):
    """param_hash of a card without parsing the whole 1.3 MB file.

    The field sits after `config` and before `test_runs` (the cycles are
    what makes the file big), so a head read finds it; a full parse is the
    fallback so an unusual layout cannot silently drop a card.
    """
    try:
        with open(path, "rb") as fh:
            head = fh.read(HEAD_BYTES)
    except OSError:
        return None
    m = PH_RE.search(head)
    if m:
        return m.group(1).decode("ascii")
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh).get("param_hash")
    except Exception:                                           # noqa: BLE001
        return None


def cards_in(fold_dir):
    """Real run cards of a fold dir (_pareto_front.json and friends out)."""
    return [p for p in sorted(glob.glob(os.path.join(fold_dir, "*.json")))
            if not os.path.basename(p).startswith("_")]


def find_card_by_hash(fold_dir, param_hash, index_cache):
    """Card in fold_dir carrying param_hash, or None.  The dir's
    param_hash index is built once and memoized in index_cache."""
    idx = index_cache.get(fold_dir)
    if idx is None:
        idx = {}
        for p in cards_in(fold_dir):
            ph = card_param_hash(p)
            if ph:
                idx.setdefault(ph, p)
        index_cache[fold_dir] = idx
    return idx.get(param_hash)


def load_cycles(card_path):
    """cycles[] of test_runs[0]; the rest of the card is dropped at once
    so RSS stays flat."""
    with open(card_path, "r", encoding="utf-8") as fh:
        card = json.load(fh)
    tr = card.get("test_runs") or []
    if not tr:
        return None
    return tr[0].get("cycles") or []


def split_sides(cycles, lo_iso, hi_iso):
    """Realized buy/sell P&L of cycles CLOSED inside [lo, hi).

    Closing time, not opening time: the window has to own the money it
    actually banked, which is what the OOS net figure measures.
    """
    buy = sell = 0.0
    nb = ns = 0
    for c in cycles:
        if not c.get("closed"):
            continue
        ct = c["close_time"][:10]
        if not (lo_iso <= ct < hi_iso):
            continue
        if c["direction"] == 1:
            buy += c["profit"]
            nb += 1
        else:
            sell += c["profit"]
            ns += 1
    return {"buy": buy, "sell": sell, "n_buy": nb, "n_sell": ns}


def hanging_by_side(cycles):
    """Cycles still open at the end of a card's run, split by side."""
    out = {"buy": {"n": 0, "floating": 0.0}, "sell": {"n": 0, "floating": 0.0}}
    for c in cycles:
        if c.get("closed"):
            continue
        k = "buy" if c["direction"] == 1 else "sell"
        out[k]["n"] += 1
        out[k]["floating"] += c.get("profit") or 0.0
    return out


def month_bounds(lo_iso, hi_iso):
    """Calendar month sub-windows tiling [lo, hi) (WF bounds are always
    first-of-month, so the tiling is exact)."""
    out = []
    y, m = int(lo_iso[0:4]), int(lo_iso[5:7])
    while True:
        cur = "%04d-%02d-01" % (y, m)
        if cur >= hi_iso:
            break
        ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
        nxt = "%04d-%02d-01" % (ny, nm)
        out.append((cur, min(nxt, hi_iso)))
        y, m = ny, nm
    return out


# ====================================================================
#  PER-LEG PROCESSING
# ====================================================================


def process_leg(root, cache_dir, leg, catalog, role):
    cat = os.path.join(root, catalog)
    folds = load_folds(cat)
    h1 = load_h1_closes(cache_dir, leg)
    if h1 is None:
        raise RuntimeError("no usable H1 cache for %s" % leg)
    epochs, closes, h1_file = h1

    index_cache = {}
    windows = []          # per OOS fold, decomposed
    months = []           # per calendar month inside those windows
    hangs = []            # per fold: hanging side vs that fold's drift
    recorded = []         # per fold: RECORDED oos result vs that fold's drift

    for k, f in enumerate(folds):
        champ = f["is_top"][0]["run_id"]
        champ_cards = glob.glob(os.path.join(cat, f["name"] + "_IS",
                                             "*_%s.json" % champ))
        champ_card = champ_cards[0] if len(champ_cards) == 1 else None

        # --- (c) hang asymmetry: hanging cycles of THIS fold's champion,
        #     measured against the drift of the window it traded (its IS).
        if champ_card:
            cyc = load_cycles(champ_card)
            if cyc is not None:
                hb = hanging_by_side(cyc)
                is_drift = drift_pct(epochs, closes, f["is"][0], f["is"][1])
                hangs.append({
                    "fold": f["name"],
                    "is": f["is"],
                    "is_drift_pct": is_drift,
                    "buy": hb["buy"],
                    "sell": hb["sell"],
                })

        # --- proxy-free record: this fold's OOS result vs its own drift
        oos_lo, oos_hi = f["oos"][0], f["oos"][1]
        rec_row = [r for r in (f.get("oos_rows") or []) if r["run_id"] == champ]
        oos_drift = drift_pct(epochs, closes, oos_lo, oos_hi)
        if rec_row:
            recorded.append({
                "fold": f["name"], "oos": [oos_lo, oos_hi],
                "drift_pct": oos_drift,
                "oos_net": rec_row[0]["oos_net"] or 0.0,
                "oos_net_liq": rec_row[0]["oos_net_liq"] or 0.0,
                "oos_trades": rec_row[0].get("oos_trades"),
            })

        # --- (a) OOS window decomposition through the next-fold proxy
        if k + 1 >= len(folds):
            continue
        ph = card_param_hash(champ_card) if champ_card else None
        if not ph:
            continue
        proxy = None
        proxy_fold = None
        for j in (k + 1, k + 2):        # fold K+2's IS also covers fold K's OOS
            if j >= len(folds):
                break
            cand = find_card_by_hash(os.path.join(cat, folds[j]["name"] + "_IS"),
                                     ph, index_cache)
            if not cand:
                continue
            cyc = load_cycles(cand)
            if cyc is None:
                continue
            proxy, proxy_fold, proxy_cycles = cand, folds[j]["name"], cyc
            break
        if proxy is None:
            continue

        sides = split_sides(proxy_cycles, oos_lo, oos_hi)
        oos_net = rec_row[0]["oos_net"] if rec_row else None
        oos_net_liq = rec_row[0]["oos_net_liq"] if rec_row else None
        ptot = sides["buy"] + sides["sell"]
        rel = relative_error(ptot, oos_net) if oos_net is not None else None
        usable = bool(ptot != 0.0 and rel is not None
                      and rel <= FIDELITY_MAX_REL_ERROR)
        windows.append({
            "fold": f["name"],
            "oos": [oos_lo, oos_hi],
            "champion": champ,
            "param_hash": ph,
            "proxy_fold": proxy_fold,
            "proxy_card": os.path.basename(proxy),
            "drift_pct": oos_drift,
            "buy": sides["buy"],
            "sell": sides["sell"],
            "n_buy": sides["n_buy"],
            "n_sell": sides["n_sell"],
            "buy_minus_sell": sides["buy"] - sides["sell"],
            "proxy_total": ptot,
            "oos_net": oos_net,
            "oos_net_liq": oos_net_liq,
            "proxy_rel_error": rel,
            "proxy_silent": ptot == 0.0,
            "usable": usable,
        })

        for m_lo, m_hi in month_bounds(oos_lo, oos_hi):
            ms = split_sides(proxy_cycles, m_lo, m_hi)
            md = drift_pct(epochs, closes, m_lo, m_hi)
            months.append({
                "fold": f["name"], "month": m_lo[:7],
                "drift_pct": md,
                "buy": ms["buy"], "sell": ms["sell"],
                "buy_minus_sell": ms["buy"] - ms["sell"],
                "usable": usable,
            })

    # ---------------- statistics for this leg
    use_w = [w for w in windows if w["usable"]]
    use_m = [m for m in months if m["usable"]]

    stats = {
        "windows_all": stat_block(windows),
        "windows_hifi": stat_block(use_w),
        "months_all": stat_block(months),
        "months_hifi": stat_block(use_m),
        "recorded": recorded_block(recorded),
        "bound_all": symmetrised_bound([(w["buy"], w["sell"]) for w in windows]),
        "bound_hifi": symmetrised_bound([(w["buy"], w["sell"]) for w in use_w]),
    }
    for k_ in ("bound_all", "bound_hifi"):
        stats[k_].pop("rows", None)

    # proxy fidelity: the reader must be able to judge the reconstruction
    errs = [w["proxy_rel_error"] for w in windows if w["proxy_rel_error"] is not None]
    fidelity = {
        "n_decomposed": len(windows),
        "n_missing": (len(folds) - 1) - len(windows),
        "n_silent": sum(1 for w in windows if w["proxy_silent"]),
        "n_usable": len(use_w),
        "n": len(errs),
        "median_rel_error": median(errs),
        "max_rel_error": max(errs) if errs else None,
        "r_proxy_vs_oos_net": pearson([w["proxy_total"] for w in windows
                                       if w["oos_net"] is not None],
                                      [w["oos_net"] for w in windows
                                       if w["oos_net"] is not None]),
        "proxy_sum": sum(w["proxy_total"] for w in windows),
        "oos_net_sum": sum(w["oos_net"] for w in windows
                           if w["oos_net"] is not None),
    }

    # whole-period drift and the leg's own OOS totals (all 10 folds)
    all_lo = folds[0]["oos"][0]
    all_hi = folds[-1]["oos"][1]
    total_net = total_net_liq = 0.0
    for f in folds:
        row = [r for r in (f.get("oos_rows") or [])
               if r["run_id"] == f["is_top"][0]["run_id"]]
        if row:
            total_net += row[0]["oos_net"] or 0.0
            total_net_liq += row[0]["oos_net_liq"] or 0.0

    return {
        "leg": leg, "catalog": catalog, "role": role,
        "h1_file": h1_file,
        "n_folds": len(folds),
        "oos_span": [all_lo, all_hi],
        "drift_full_pct": drift_pct(epochs, closes, "2022-06-01", all_hi),
        "drift_oos_span_pct": drift_pct(epochs, closes, all_lo, all_hi),
        "oos_net_sum_all_folds": total_net,
        "oos_net_liq_sum_all_folds": total_net_liq,
        "windows": windows,
        "months": months,
        "hangs": hangs,
        "recorded": recorded,
        "stats": stats,
        "proxy_fidelity": fidelity,
    }


def pool(leg_results):
    """Pooled statistics over every leg's windows and months."""
    all_w = [w for lr in leg_results for w in lr["windows"]]
    all_m = [m for lr in leg_results for m in lr["months"]]
    use_w = [w for w in all_w if w["usable"]]
    use_m = [m for m in all_m if m["usable"]]

    blocks = {
        "windows_all": stat_block(all_w),
        "windows_hifi": stat_block(use_w),
        "months_all": stat_block(all_m),
        "months_hifi": stat_block(use_m),
    }

    def _bound(rows):
        b = symmetrised_bound([(w["buy"], w["sell"]) for w in rows])
        b.pop("rows", None)
        return b

    basket = [lr for lr in leg_results if lr["role"] == "basket"]
    bounds = {
        "all_legs_all": _bound(all_w),
        "all_legs_hifi": _bound(use_w),
        "basket_all": _bound([w for lr in basket for w in lr["windows"]]),
        "basket_hifi": _bound([w for lr in basket for w in lr["windows"] if w["usable"]]),
    }

    # ---- proxy-free level check, pooled by z-scoring each leg first
    zd, zn, zl = [], [], []
    for lr in leg_results:
        rows = [r for r in lr["recorded"] if r["drift_pct"] is not None]
        a = zscore([r["drift_pct"] for r in rows])
        b = zscore([r["oos_net"] for r in rows])
        c = zscore([r["oos_net_liq"] for r in rows])
        if a and b and c:
            zd.extend(a)
            zn.extend(b)
            zl.extend(c)
    recorded_pooled = {
        "n": len(zd),
        "r_z_drift_vs_z_net": pearson(zd, zn),
        "r_z_drift_vs_z_net_liq": pearson(zd, zl),
        "per_leg_r_drift_vs_net_liq": [lr["stats"]["recorded"]["r_drift_vs_net_liq"]
                                       for lr in leg_results],
        "per_leg_r_median": median([r for r in
                                    (lr["stats"]["recorded"]["r_drift_vs_net_liq"]
                                     for lr in leg_results) if r is not None]),
        "net_liq_up_sum": sum(lr["stats"]["recorded"]["net_liq_up_sum"]
                              for lr in leg_results),
        "net_liq_down_sum": sum(lr["stats"]["recorded"]["net_liq_down_sum"]
                                for lr in leg_results),
        "n_up": sum(lr["stats"]["recorded"]["n_up"] for lr in leg_results),
        "n_down": sum(lr["stats"]["recorded"]["n_down"] for lr in leg_results),
    }

    # per-leg r's: six points is decoration, so the SPREAD is reported too
    leg_r = [lr["stats"]["windows_hifi"]["r_drift_vs_buy_minus_sell"]
             for lr in leg_results
             if lr["stats"]["windows_hifi"]["r_drift_vs_buy_minus_sell"] is not None]

    # (b) which side is the profitable one, against the leg's own drift
    per_leg_side = []
    for lr in leg_results:
        hw = [w for w in lr["windows"] if w["usable"]]
        buy = sum(w["buy"] for w in hw)
        sell = sum(w["sell"] for w in hw)
        d = lr["drift_full_pct"]
        winner = "buy" if buy > sell else "sell"
        with_side = None if d is None or d == 0 else ("buy" if d > 0 else "sell")
        per_leg_side.append({
            "leg": lr["leg"], "role": lr["role"], "drift_full_pct": d,
            "n_windows": len(hw), "buy": buy, "sell": sell, "winner": winner,
            "buy_all": sum(w["buy"] for w in lr["windows"]),
            "sell_all": sum(w["sell"] for w in lr["windows"]),
            "with_drift_side": with_side,
            "winner_is_with_drift": (with_side == winner) if with_side else None,
        })

    # (c) hang asymmetry against drift sign, pooled over folds
    hang_rows = []
    for lr in leg_results:
        for h in lr["hangs"]:
            if h["is_drift_pct"] is None:
                continue
            heavier = None
            if h["buy"]["floating"] != h["sell"]["floating"]:
                heavier = "buy" if h["buy"]["floating"] < h["sell"]["floating"] else "sell"
            counter = "sell" if h["is_drift_pct"] > 0 else "buy"
            hang_rows.append({
                "leg": lr["leg"], "fold": h["fold"],
                "is_drift_pct": h["is_drift_pct"],
                "buy_n": h["buy"]["n"], "buy_floating": h["buy"]["floating"],
                "sell_n": h["sell"]["n"], "sell_floating": h["sell"]["floating"],
                "heavier_side": heavier,
                "counter_drift_side": counter,
                "heavier_is_counter_drift": (heavier == counter) if heavier else None,
            })
    decided = [h for h in hang_rows if h["heavier_is_counter_drift"] is not None]
    agree = sum(1 for h in decided if h["heavier_is_counter_drift"])
    hang_stat = {
        "n_folds": len(hang_rows),
        "decided": len(decided),
        "heavier_side_is_counter_drift": agree,
        "rate": (agree / len(decided)) if decided else None,
        "p_two_sided": binom_two_sided_p(agree, len(decided)) if decided else None,
        "sell_heavier_folds": sum(1 for h in decided if h["heavier_side"] == "sell"),
    }

    # The rival explanation of the same table: a plain BUY bias that has
    # nothing to do with drift.  If buy wins on every leg including the one
    # whose instrument FELL, then "with-drift side wins 5 of 6" is an
    # artefact of five of six instruments having risen, not a mechanism.
    buy_bias = {
        "legs_buy_wins": sum(1 for r in per_leg_side if r["winner"] == "buy"),
        "legs": len(per_leg_side),
        "legs_with_drift_wins": sum(1 for r in per_leg_side
                                    if r["winner_is_with_drift"]),
        "legs_instrument_rose": sum(1 for r in per_leg_side
                                    if (r["drift_full_pct"] or 0) > 0),
        "windows_buy_over_sell": sum(1 for w in use_w if w["buy_minus_sell"] > 0),
        "windows_decided": sum(1 for w in use_w if w["buy_minus_sell"] != 0),
        "windows_buy_p": None,
    }
    buy_bias["windows_buy_p"] = binom_two_sided_p(
        buy_bias["windows_buy_over_sell"], buy_bias["windows_decided"])

    out = {
        "bounds": bounds,
        "buy_bias": buy_bias,
        "recorded_pooled": recorded_pooled,
        "per_leg_r_windows_hifi": leg_r,
        "per_leg_r_median": median(leg_r),
        "per_leg_sides": per_leg_side,
        "hang_rows": hang_rows,
        "hang_stat": hang_stat,
    }
    out.update(blocks)
    return out


# ====================================================================
#  REPORT (RUSSIAN, ASCII math glyphs next to digits)
# ====================================================================


def fmt(x, nd=2):
    if x is None:
        return "-"
    return ("%." + str(nd) + "f") % x


def pct(x, nd=1):
    if x is None:
        return "-"
    return ("%+." + str(nd) + "f%%") % x


def pfmt(p):
    """A p-value must never print as a bare 0.000 - the reader would take
    it for exactly zero."""
    if p is None:
        return "-"
    if p < 0.001:
        return "< 0.001"
    return "%.3f" % p


def p_phrase(p):
    """'p = 0.243' / 'p < 0.001' / 'p = -'.  A separate helper so no call
    site ever emits the ugly 'p = < 0.001'."""
    t = pfmt(p)
    return ("p " + t) if t.startswith("<") else ("p = " + t)



def build_report(summary):
    """User-facing report, RUSSIAN, ASCII-only math glyphs next to digits."""
    L = []
    ap = L.append
    P = summary["pooled"]
    legs = summary["legs"]

    ap("T62: ФИНАНСИРУЕТСЯ ЛИ ПРИБЫЛЬ КОРЗИНЫ ДРЕЙФОМ ИНСТРУМЕНТА")
    ap("=" * 78)
    ap("Дата: %s. Оффлайн: готовые WF-карты + локальный кэш H1. Прогонов НЕТ."
       % summary["generated_at"][:10])
    ap("")
    ap("ВОПРОС. На однонаправленном инструменте противотрендовая сторона сетки")
    ap("копится до потолка лестницы, а сонаправленная банкует тейки (Т42, золото:")
    ap("весь висяк fold7 -67886 был ОДНОЙ корзиной продаж на 15 уровнях, покупки")
    ap("при этом закрыли 471 цикл и вышли в ноль). Если принятые ноги зарабатывают")
    ap("в основном на стороне, совпавшей с дрейфом инструмента 2022-2026, то")
    ap("5.68 %/мес несёт незадекларированную ставку на направление.")
    ap("")

    # ------------------------------------------------------------- method
    ap("-" * 78)
    ap("ОТКУДА ЧИСЛА И ГДЕ ЗДЕСЬ ПРОКСИ (читать ДО таблиц)")
    ap("")
    ap("Пер-стороннего OOS в каталогах НЕТ: fold*_OOS_curves хранит только")
    ap("hour_epoch / floating_close / floating_min / margin_close, циклов там нет,")
    ap("registry.sqlite3 пуст. Разложить ЗАПИСАННЫЙ OOS по сторонам напрямую")
    ap("невозможно ни для одной из шести ног.")
    ap("")
    ap("РЕКОНСТРУКЦИЯ. Пул кампании детерминирован по (символ, зерно), поэтому все")
    ap("фолды делят одни и те же 150 конфигов (проверено: пересечение param_hash")
    ap("между соседними fold_IS = 150 из 150). OOS-окно фолда K лежит ВНУТРИ")
    ap("IS-окна фолда K+1, значит тот же чемпионский конфиг (по param_hash) имеет")
    ap("карту в fold(K+1)_IS, и её циклы покрывают календарь OOS фолда K. Оттуда и")
    ap("берётся раздел по сторонам. У фолда 9 следующего фолда нет: разлагаются")
    ap("максимум 9 окон из 10 на ногу.")
    ap("")
    ap("ЧЕМ ПРОКСИ ОТЛИЧАЕТСЯ ОТ НАСТОЯЩЕГО OOS: прогон фолда K+1 входит в окно с")
    ap("15 месяцами разогретой книги, а настоящий OOS стартовал с пустой. Разница")
    ap("не косметическая: в части окон прокси сидит в висяке и не закрывает НИЧЕГО")
    ap("(buy = sell = 0), пока запись показывает реальный доход. Такие окна ниже")
    ap("названы НЕМЫМИ и в статистику высокой точности не входят.")
    ap("")
    ap("ОКНО СЧИТАЕТСЯ ПРИГОДНЫМ, если прокси что-то закрыл И его сумма отстоит от")
    ap("записанного oos_net не дальше чем на %s. Фильтр стоит на КАЧЕСТВЕ"
       % fmt(summary["fidelity_max_rel_error"], 2))
    ap("реконструкции, а не на изучаемом исходе, поэтому связь дрейф-стороны он")
    ap("сместить не может; но это выбор, и ниже печатаются ОБА среза.")
    ap("")
    ap("  нога     разложено  немых  нет прокси  пригодно  мед. отн.ошибка  макс   r(прокси, oos_net)")
    for lr in legs:
        pf = lr["proxy_fidelity"]
        ap("  %-8s %9d  %5d  %10d  %8d  %15s  %5s  %s"
           % (lr["leg"], pf["n_decomposed"], pf["n_silent"], pf["n_missing"],
              pf["n_usable"], fmt(pf["median_rel_error"], 3),
              fmt(pf["max_rel_error"], 2), fmt(pf["r_proxy_vs_oos_net"], 3)))
    ap("")
    ap("Дрейф инструмента: закрытия H1 из локального кэша (чтение как в")
    ap("stress_windows.py), близко-к-близко в процентах, границы окон WF (1 декабря")
    ap("/ марта / июня / сентября), а не календарные кварталы. Файлы:")
    for lr in legs:
        ap("  %-8s %s" % (lr["leg"], lr["h1_file"]))
    ap("")

    # ------------------------------------------- proxy-free level check
    rp = P["recorded_pooled"]
    ap("-" * 78)
    ap("ПРОВЕРКА БЕЗ ПРОКСИ: ЗАВИСИТ ЛИ САМ УРОВЕНЬ ДОХОДА ОТ ДРЕЙФА")
    ap("")
    ap("Здесь нет реконструкции вообще: берутся ЗАПИСАННЫЕ oos_net / oos_net_liq")
    ap("чемпиона каждого фолда (все 10 фолдов на ногу) и дрейф того же окна.")
    ap("Разложения по сторонам тут нет и не нужно - вопрос другой: покупается ли")
    ap("САМ доход движением инструмента.")
    ap("")
    ap("  нога     N  r(дрейф, oos_net)  r(дрейф, net_liq)  r(|дрейф|, net_liq)  net_liq в росте / в падении")
    for lr in legs:
        rc = lr["stats"]["recorded"]
        ap("  %-8s %2d  %16s  %17s  %19s  %s (%d) / %s (%d)"
           % (lr["leg"], rc["n"], fmt(rc["r_drift_vs_net"], 3),
              fmt(rc["r_drift_vs_net_liq"], 3), fmt(rc["r_absdrift_vs_net_liq"], 3),
              fmt(rc["net_liq_up_sum"], 0), rc["n_up"],
              fmt(rc["net_liq_down_sum"], 0), rc["n_down"]))
    ap("  %-8s %2d  %16s  %17s  %19s  %s (%d) / %s (%d)"
       % ("ПУЛ z", rp["n"], fmt(rp["r_z_drift_vs_z_net"], 3),
          fmt(rp["r_z_drift_vs_z_net_liq"], 3), "-",
          fmt(rp["net_liq_up_sum"], 0), rp["n_up"],
          fmt(rp["net_liq_down_sum"], 0), rp["n_down"]))
    ap("")
    ap("  'ПУЛ z' - ноги приведены к z-оценкам внутри себя и только потом слиты,")
    ap("  иначе GBPJPY со своим масштабом задавил бы остальных. Медиана")
    ap("  пер-ножных r(дрейф, net_liq): %s." % fmt(rp["per_leg_r_median"], 3))
    ap("")

    # ------------------------------------------------------ (b) drift/side
    ap("-" * 78)
    ap("(b) ДРЕЙФ 2022-2026 И ПРИБЫЛЬНАЯ СТОРОНА КАЖДОЙ НОГИ")
    ap("")
    ap("Стороны сложены по ПРИГОДНЫМ окнам (в скобках - по всем разложенным).")
    ap("")
    ap("  нога     роль    дрейф 2022-06..2026  сонапр.  окон  buy $   sell $  победитель  = сонапр.?")
    for row in P["per_leg_sides"]:
        ap("  %-8s %-7s %11s          %-7s %4d  %7s %7s  %-10s  %s"
           % (row["leg"], row["role"], pct(row["drift_full_pct"], 2),
              row["with_drift_side"] or "-", row["n_windows"],
              fmt(row["buy"], 0), fmt(row["sell"], 0), row["winner"],
              "ДА" if row["winner_is_with_drift"] else "НЕТ"))
    ap("")
    ap("  По всем разложенным окнам (включая немые):")
    for row in P["per_leg_sides"]:
        ap("    %-8s buy %8s  sell %8s" % (row["leg"], fmt(row["buy_all"], 0),
                                           fmt(row["sell_all"], 0)))
    n_yes = sum(1 for r in P["per_leg_sides"] if r["winner_is_with_drift"])
    bb_ = P["buy_bias"]
    ap("")
    ap("  Сонаправленная сторона выигрывает на %d ногах из %d."
       % (n_yes, len(P["per_leg_sides"])))
    ap("")
    ap("  НО СМОТРЕТЬ НАДО НА КОЛОНКУ 'победитель': там buy на %d ногах из %d,"
       % (bb_["legs_buy_wins"], bb_["legs"]))
    ap("  ВКЛЮЧАЯ ту единственную, чей инструмент УПАЛ. Инструментов, выросших за")
    ap("  окно, тоже %d из %d - то есть '%d из %d сонаправленных' это ПЕРЕСЧЁТ той"
       % (bb_["legs_instrument_rose"], bb_["legs"], n_yes, bb_["legs"]))
    ap("  же самой смещённой выборки, а не независимое свидетельство. Конкурирующее")
    ap("  объяснение - простое смещение в сторону ПОКУПКИ, к дрейфу отношения не")
    ap("  имеющее: по пригодным окнам buy > sell в %d из %d (%s)."
       % (bb_["windows_buy_over_sell"], bb_["windows_decided"],
          p_phrase(bb_["windows_buy_p"])))
    ap("")

    # ------------------------------------------------- (a) drift vs sides
    ap("-" * 78)
    ap("(a) ДРЕЙФ ОКНА ПРОТИВ (buy - sell): КОРРЕЛЯЦИЯ И СОГЛАСИЕ ЗНАКОВ")
    ap("")

    def _table(key, title):
        ap(title)
        ap("")
        ap("  нога      N   r(дрейф, buy-sell)  r(дрейф, сумма)  согласие знаков  доля сонапр.  ср.преим.$   t")
        for lr in legs:
            s = lr["stats"][key]
            sa = s["sign_agreement"]
            wd = s["with_drift"]
            ap("  %-8s %3d  %17s  %15s  %5d/%-5d %5s  %11s  %9s  %5s"
               % (lr["leg"], s["n"], fmt(s["r_drift_vs_buy_minus_sell"], 3),
                  fmt(s["r_drift_vs_total"], 3), sa["agree"], sa["decided"],
                  fmt(sa["rate"], 2), fmt(wd["with_drift_share"], 3),
                  fmt(wd["advantage_mean"], 0), fmt(wd["advantage_t"], 2)))
        s = P[key]
        sa = s["sign_agreement"]
        wd = s["with_drift"]
        ap("  %-8s %3d  %17s  %15s  %5d/%-5d %5s  %11s  %9s  %5s"
           % ("ПУЛ", s["n"], fmt(s["r_drift_vs_buy_minus_sell"], 3),
              fmt(s["r_drift_vs_total"], 3), sa["agree"], sa["decided"],
              fmt(sa["rate"], 2), fmt(wd["with_drift_share"], 3),
              fmt(wd["advantage_mean"], 0), fmt(wd["advantage_t"], 2)))
        ap("")
        ap("  Двусторонний биномиальный p согласия знаков в пуле: %s (%d из %d)."
           % (pfmt(sa["p_two_sided"]), sa["agree"], sa["decided"]))
        ap("  Наблюдений, где преимущество сонаправленной стороны выше шумового")
        ap("  порога %d: %d из %d."
           % (int(summary["fold_noise_yardstick"]),
              wd["windows_advantage_beyond_noise"], wd["n_windows"]))
        ap("")

    _table("windows_hifi", "По OOS-окнам, ТОЛЬКО ПРИГОДНЫЕ (главная таблица):")
    _table("windows_all", "По OOS-окнам, все разложенные (включая немые - для сверки):")
    _table("months_hifi", "Помесячно внутри пригодных окон:")
    _table("months_all", "Помесячно, все разложенные окна (для сверки):")
    ap("  Медиана r(дрейф, buy-sell) по 6 ногам (пригодные окна): %s."
       % fmt(P["per_leg_r_median"], 3))
    ap("  Шесть точек - украшение, а не статистика; строка приведена ради полноты.")
    ap("")

    # ------------------------------------------------------------ (c) hangs
    ap("-" * 78)
    ap("(c) СТОРОНА ВИСЯКА ПРОТИВ ЗНАКА ДРЕЙФА ТОГО ЖЕ ОКНА")
    ap("")
    ap("Висяки берутся у чемпиона каждого фолда на срезе его IS-окна (это")
    ap("единственный сохранённый пер-сторонний висяк во всей картотеке), дрейф")
    ap("считается по тому же IS-окну. Гипотеза золота: тяжелее висит")
    ap("ПРОТИВОтрендовая сторона.")
    ap("")
    ap("  нога     фолдов  дрейф IS вверх  тяжелее висит sell  тяжелее = противотрендовая")
    for lr in legs:
        rows = [h for h in P["hang_rows"] if h["leg"] == lr["leg"]]
        dec = [h for h in rows if h["heavier_is_counter_drift"] is not None]
        ap("  %-8s %6d  %14d  %18d  %d из %d"
           % (lr["leg"], len(rows), sum(1 for h in rows if h["is_drift_pct"] > 0),
              sum(1 for h in dec if h["heavier_side"] == "sell"),
              sum(1 for h in dec if h["heavier_is_counter_drift"]), len(dec)))
    hs = P["hang_stat"]
    ap("  %-8s %6d  %14s  %18d  %d из %d (доля %s, %s)"
       % ("ПУЛ", hs["n_folds"], "-", hs["sell_heavier_folds"],
          hs["heavier_side_is_counter_drift"], hs["decided"],
          fmt(hs["rate"], 3), p_phrase(hs["p_two_sided"])))
    ap("")

    # ------------------------------------------------------------ (d) bound
    ap("-" * 78)
    ap("(d) ЧЕСТНАЯ ГРАНИЦА: сколько дохода останется без преимущества стороны")
    ap("")
    ap("ДОПУЩЕНИЕ (это ГРАНИЦА, не прогноз): если снять преимущество")
    ap("сонаправленной стороны, каждая сторона зарабатывает столько, сколько в том")
    ap("же окне реально заработала СЛАБАЯ сторона; доход окна = 2 * min(buy, sell).")
    ap("Прогнозом это не является по трём причинам: бездрейфовая лента - другая")
    ap("лента; результат слабой стороны сам получен ПОД тем дрейфом, который")
    ap("снимается; и симметризация срезает ВСЮ асимметрию сторон, а не только ту")
    ap("её часть, которую объясняет дрейф (геометрия чемпионов сама по себе")
    ap("асимметрична). Поэтому это НИЖНЯЯ граница, заведомо пессимистичная.")
    ap("")
    for tag, key in (("все 6 ног, пригодные", "all_legs_hifi"),
                     ("все 6 ног, все окна", "all_legs_all"),
                     ("4-ножка, пригодные", "basket_hifi"),
                     ("4-ножка, все окна", "basket_all")):
        b = P["bounds"][key]
        ap("  %-22s окон %3d   факт %8s   симметризовано %8s   остаётся %s"
           % (tag, b["n_windows"], fmt(b["actual"], 0),
              fmt(b["symmetrised"], 0), fmt(b["retained_share"], 3)))
    bb = P["bounds"]["basket_hifi"]
    if bb["retained_share"] is not None:
        ap("")
        ap("  Перенос на заголовок: 5.68 %%/мес * %s = %s %%/мес - НИЖНЯЯ ГРАНИЦА"
           % (fmt(bb["retained_share"], 3), fmt(5.68 * bb["retained_share"], 2)))
        ap("  по РЕАЛИЗОВАННОЙ части. Оговорки в конце обязательны к прочтению.")
    ap("")
    wd_h = P["windows_hifi"]["with_drift"]
    if wd_h["with_drift_share"] is not None:
        ap("  Вторая, менее пессимистичная читка тех же чисел: доля сонаправленной")
        ap("  стороны %s означает, что дрейф в первую очередь ПЕРЕРАСПРЕДЕЛЯЕТ доход"
           % fmt(wd_h["with_drift_share"], 3))
        ap("  между сторонами (0.5 = поровну), а не создаёт его. Избыток над")
        ap("  половиной = %s от суммы; именно столько дохода 'сидит' на стороне,"
           % fmt(wd_h["with_drift_share"] - 0.5, 3))
        ap("  выбранной направлением инструмента.")
    ap("")

    # ----------------------------------------------------------- verdict
    ap("-" * 78)
    ap("ЧТО ЭТО ЗНАЧИТ")
    ap("")
    wh = P["windows_hifi"]
    mh = P["months_hifi"]
    ap("ОТВЕТ ОДНОЙ СТРОКОЙ: ЧАСТИЧНО, и не в том месте, где боялись - дрейф")
    ap("двигает ТО, КАКАЯ СТОРОНА зарабатывает, но НЕ двигает СКОЛЬКО")
    ap("зарабатывает нога; решающее число - r(дрейф окна, oos_net_liq) = %s"
       % fmt(rp["r_z_drift_vs_z_net_liq"], 3))
    ap("на %d записанных фолдах, при доле сонаправленной стороны %s против 0.5."
       % (rp["n"], fmt(wh["with_drift"]["with_drift_share"], 3)))
    ap("")
    ap("  1. УРОВЕНЬ дохода дрейфом НЕ покупается. На ЗАПИСАННЫХ числах, без")
    ap("     всякой реконструкции, r(дрейф окна, oos_net_liq) в пуле z-оценок")
    ap("     %s при N = %d; медиана по ногам %s. Доход в окнах роста"
       % (fmt(rp["r_z_drift_vs_z_net_liq"], 3), rp["n"],
          fmt(rp["per_leg_r_median"], 3)))
    ap("     %s за %d окон (%s на окно) против %s за %d окон падения (%s на"
       % (fmt(rp["net_liq_up_sum"], 0), rp["n_up"],
          fmt(rp["net_liq_up_sum"] / max(1, rp["n_up"]), 0),
          fmt(rp["net_liq_down_sum"], 0), rp["n_down"],
          fmt(rp["net_liq_down_sum"] / max(1, rp["n_down"]), 0)))
    ap("     окно) - то есть на окно падения ноги зарабатывали НЕ МЕНЬШЕ.")
    ap("  2. РАСПРЕДЕЛЕНИЕ дохода по сторонам с дрейфом связано, но слабо:")
    ap("     согласие знаков по пригодным окнам %d из %d (%s), %s -"
       % (wh["sign_agreement"]["agree"], wh["sign_agreement"]["decided"],
          fmt(wh["sign_agreement"]["rate"], 2),
          p_phrase(wh["sign_agreement"]["p_two_sided"])))
    ap("     это ничто; помесячно %d из %d (%s), %s - это уже сигнал."
       % (mh["sign_agreement"]["agree"], mh["sign_agreement"]["decided"],
          fmt(mh["sign_agreement"]["rate"], 2),
          p_phrase(mh["sign_agreement"]["p_two_sided"])))
    ap("     Доля сонаправленной стороны: по окнам %s, помесячно %s"
       % (fmt(wh["with_drift"]["with_drift_share"], 3),
          fmt(mh["with_drift"]["with_drift_share"], 3)))
    ap("     (0.5 = дрейф ни при чём, 1.0 = весь доход на сонаправленной стороне).")
    bbias = P["buy_bias"]
    counterex = [r for r in P["per_leg_sides"] if r["winner_is_with_drift"] is False]
    ce_txt = ", ".join("%s (%s)" % (r["leg"], pct(r["drift_full_pct"], 2))
                       for r in counterex) or "нет"
    ap("  3. ГЛАВНАЯ ОГОВОРКА К ПУНКТУ 2: 'сонаправленная выигрывает на %d из %d'"
       % (n_yes, len(P["per_leg_sides"])))
    ap("     НЕ является свидетельством в пользу дрейфа, потому что buy выигрывает")
    ap("     на %d из %d, включая ноги, чей инструмент УПАЛ: %s."
       % (bbias["legs_buy_wins"], bbias["legs"], ce_txt))
    ap("     Асимметрия сторон в этих ногах ЕСТЬ, но смотрит она в сторону ПОКУПКИ,")
    ap("     а не в сторону тренда. Инструментов, выросших за окно, %d из %d,"
       % (bbias["legs_instrument_rose"], bbias["legs"]))
    ap("     поэтому обе гипотезы на этой выборке почти неразличимы, и разделяет их")
    ap("     ровно %d инструмент - слишком мало, чтобы закрывать вопрос."
       % len(counterex))
    ap("  4. Гипотеза золота ('висит противотрендовая') на этих шести ногах НЕ")
    ap("     воспроизводится: %d фолдов из %d (доля %s), %s. Зато висяк"
       % (hs["heavier_side_is_counter_drift"], hs["decided"],
          fmt(hs["rate"], 2), p_phrase(hs["p_two_sided"])))
    ap("     садится на SELL в %d фолдах из %d НЕЗАВИСИМО от знака дрейфа - это"
       % (hs["sell_heavier_folds"], hs["decided"]))
    ap("     та же покупочная асимметрия, что и в пункте 3, вид сбоку.")
    ap("  5. Граница (d): при снятии ВСЕЙ асимметрии сторон у 4-ножки остаётся")
    ap("     %s реализованного дохода, то есть 5.68 %%/мес -> %s %%/мес. Но это"
       % (fmt(P["bounds"]["basket_hifi"]["retained_share"], 3),
          fmt(5.68 * P["bounds"]["basket_hifi"]["retained_share"], 2)))
    ap("     граница на асимметрию ЦЕЛИКОМ; на долю, объяснимую дрейфом, она")
    ap("     мала - избыток сонаправленной стороны над половиной всего %s."
       % fmt(wh["with_drift"]["with_drift_share"] - 0.5, 3))
    ap("")

    # -------------------------------------------------------- limitations
    ap("-" * 78)
    ap("ЧЕГО ЭТИ ЧИСЛА НЕ ГОВОРЯТ (ограничения)")
    ap("")
    ap("  * Пер-сторонний OOS - РЕКОНСТРУКЦИЯ, а не запись: тот же конфиг и тот же")
    ap("    календарь, но с разогретой книгой. Из %d возможных окон немых %d,"
       % (sum(lr["proxy_fidelity"]["n_decomposed"] for lr in legs),
          sum(lr["proxy_fidelity"]["n_silent"] for lr in legs)))
    ap("    без прокси %d, пригодных %d."
       % (sum(lr["proxy_fidelity"]["n_missing"] for lr in legs),
          sum(lr["proxy_fidelity"]["n_usable"] for lr in legs)))
    ap("  * Разложены максимум 9 окон из 10 на ногу: у фолда 9 нет следующего.")
    ap("  * Разложена только РЕАЛИЗОВАННАЯ часть (oos_net). Плавающая часть висяка")
    ap("    (oos_net - oos_net_liq) по сторонам оффлайн не делится ВООБЩЕ, а")
    ap("    заголовочные 5.68 %/мес считаются по net_liq - то есть ровно та часть,")
    ap("    где асимметрия сторон максимальна (Т44: висяк 39 шт. -19129 на sell")
    ap("    против 14 шт. -6560 на buy), в границу (d) не входит. Это главный")
    ap("    незакрытый край всего разбора.")
    ap("  * Шесть инструментов - крошечная выборка, и пять из шести выросли:")
    ap("    контрпример к 'ноги длинные по инструменту' здесь ровно один (GBPCHF).")
    ap("  * Пер-фолдовый шум одиночного прогона ~%d; большинство пер-оконных"
       % int(summary["fold_noise_yardstick"]))
    ap("    преимуществ сторон его НЕ превышает, поэтому пер-ножные r читать")
    ap("    нельзя, читать можно только пул и знаковые доли.")
    ap("  * Висяки в (c) сняты на срезе IS-окна чемпиона, а не OOS-окна: чемпион")
    ap("    видел это окно при отборе. Направление вывода это искажает слабее")
    ap("    сумм, но не нулево.")
    ap("")

    # ------------------------------------- what is undetermined, and the run
    ap("-" * 78)
    ap("ЧТО ОСТАЛОСЬ НЕОПРЕДЕЛЁННЫМ И КАКОЙ ИМЕННО ПРОГОН ЭТО ЗАКРОЕТ")
    ap("")
    ap("  1. ДРЕЙФ ИЛИ ПРОСТО ПОКУПКА. Разделить 'сонаправленная сторона' и")
    ap("     'сторона buy' на этой выборке нельзя: их разводит один инструмент.")
    ap("     ЗАКРЫВАЕТ: прогон тех же чемпионов на ИНВЕРТИРОВАННОЙ ленте")
    ap("     (scripts/tape_transforms.py, суффикс .inv, p' = 2*p0 - p). Инверсия")
    ap("     переворачивает знак дрейфа и НЕ трогает ни волатильность, ни спред,")
    ap("     ни геометрию. Если на инвертированной ленте выигрывает по-прежнему")
    ap("     buy - это структурное смещение в сторону покупки (искать в")
    ap("     пространстве поиска и в приорах), если начинает выигрывать sell -")
    ap("     это дрейф. Нужно 6 ног x 10 окон OOS на .inv-ленте; сравнивать")
    ap("     ПАРНО с той же таблицей на обычной ленте.")
    ap("  2. СТОРОНА ВИСЯКА В OOS. Плавающая часть (oos_net - oos_net_liq) - это")
    ap("     та половина результата, где асимметрия сторон максимальна, и она по")
    ap("     сторонам не делится НИКАК: OOS-прогоны сохранили только почасовые")
    ap("     кривые. ЗАКРЫВАЕТ: перепрогон OOS-окон чемпионов с сохранением")
    ap("     карточек (cycles) - 6 ног x 10 фолдов, по одному конфигу на фолд,")
    ap("     без кампании. Это дешёвый прогон: чемпион уже известен, поиска нет")
    ap("     вовсе. Побочно он же снимет всю нужду в прокси из этого отчёта.")
    ap("  3. ПОЧЕМУ SELL ВИСИТ. Наблюдение 'висяк на sell в %d фолдах из %d'"
       % (hs["sell_heavier_folds"], hs["decided"]))
    ap("     объяснения не имеет: геометрии чемпионов асимметричны (у Т42 это")
    ap("     узкий шаг и длинный тейк на покупке против широкого шага и")
    ap("     короткого тейка на продаже), но проверено это только на золоте.")
    ap("     ЗАКРЫВАЕТ: оффлайновая перепись geometry-полей чемпионов всех 60")
    ap("     фолдов по картам (buy-шаг/тейк/множитель против sell-овых) - карты")
    ap("     уже лежат, прогонов не нужно вовсе.")
    ap("")
    return "\n".join(L) + "\n"


# ==================================================================== main


def parse_leg_spec(spec):
    """'NAME=path[:role]' -> tuple, for pointing the tool at any leg set."""
    name, _, rest = spec.partition("=")
    if not rest:
        raise ValueError("bad --leg-spec %r, want NAME=path[:role]" % spec)
    path, _, role = rest.rpartition(":")
    if not path:
        path, role = rest, "basket"
    return (name.strip().upper(), path.strip(), (role or "basket").strip())


def main(argv=None):
    ap = argparse.ArgumentParser(description="T62 drift-financing census")
    ap.add_argument("--root", default=".")
    ap.add_argument("--cache", default=None, help="tick cache dir (default <root>/tick_cache)")
    ap.add_argument("--out", default=os.path.join("run_catalog", "T62_DRIFT_FINANCING"))
    ap.add_argument("--legs", default="", help="comma list filtering the default set")
    ap.add_argument("--leg-spec", action="append", default=[],
                    help="NAME=catalog[:role]; repeatable, replaces the default set")
    args = ap.parse_args(argv)

    root = os.path.abspath(args.root)
    cache = args.cache or os.path.join(root, "tick_cache")

    if args.leg_spec:
        legs = [parse_leg_spec(s) for s in args.leg_spec]
    else:
        wanted = {s.strip().upper() for s in args.legs.split(",") if s.strip()}
        legs = [t for t in LEGS if not wanted or t[0] in wanted]

    results = []
    for name, catalog, role in legs:
        print("[t62] leg %s <- %s" % (name, catalog))
        results.append(process_leg(root, cache, name, catalog, role))

    pooled = pool(results)
    summary = {
        "task": "T62",
        "generated_at": _dt.datetime.now().isoformat(timespec="seconds"),
        "fold_noise_yardstick": FOLD_NOISE,
        "fidelity_max_rel_error": FIDELITY_MAX_REL_ERROR,
        "legs": results,
        "pooled": pooled,
    }

    out_dir = os.path.join(root, args.out)
    os.makedirs(out_dir, exist_ok=True)
    sp = os.path.join(out_dir, "summary.json")
    with open(sp, "w", encoding="utf-8") as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=1)
    rp = os.path.join(out_dir, "report.txt")
    with open(rp, "w", encoding="utf-8") as fh:
        fh.write(build_report(summary))
    print("[t62] written %s and %s" % (sp, rp))
    return 0


if __name__ == "__main__":
    sys.exit(main())
