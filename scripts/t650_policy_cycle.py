# -*- coding: utf-8 -*-
"""T-650 POLICY-CYCLE DIVERGENCE: does the currency whose central bank raised more (or cut less) over the last 6 months
drift up against the other over the next 1 / 3 months? Zero engine, no ticks: daily closes and the policy-rate table only.

WHY. T-577.3 (carry LEVEL fails the sieve) and T-347.1 (swap-rate side choice transfers on 4 legs of 6 with a counterexample)
tested the LEVEL of the policy rate; the DIRECTION of the policy cycle was never tested. A one-sided grid rule is lawful only if
its direction does not come from the pair's own past sign; the policy table is ex-ante and structural. Predictions D1-D5 are in
docs/tasks.yaml T-650 predict_1103 (written before any number; not changed here).

PROTOCOL. The definition below (DEFINITION) is stamped by `date` with its sha1 into logs/t650/definition.json BEFORE any forward
return is read (--fix-definition); --report refuses to run if the text changed after the stamp.

MACHINERY REUSED BY IMPORT (never edited): t577_sieve.scan_rates / fx_series (the daily closes of the T-577 sieve: Dukascopy H1
history, then the widest Robo file after the last old day), t577_sieve.load_rates / rate_at (the policy rates: a step function valid
from its effective date, the euro on the deposit-facility series), t577_sieve.month_index / mi / to_day, t647.now_stamp (time by
date), leg_or_law.judge (the per-leg word, reference only: the 28 crosses are not independent).

    python -X utf8 scripts/t650_policy_cycle.py --self-test
    python -X utf8 scripts/t650_policy_cycle.py --fix-definition     # once, before any return is read
    python -X utf8 scripts/t650_policy_cycle.py --report [--no-write]

table:ok - no engine lever and no baseline arm in part (1): every row is a pre-registered statistic of a pre-registered signal on a
  fixed universe and half, with n (observations / months) printed; part (2) (the side rule) runs only if D1 or D2 passes.
rank:ok - nothing is selected: every pair, half and horizon is printed; the signal, the tree and the halves were fixed before.
money:ok - no account and no money rule: the statistic is a mean signed log return in percent of price.
leg:ok - per-pair numbers are printed for every pair and leg_or_law.judge is called on them (reference: 28 crosses share 8 currencies).
"""
from __future__ import annotations

import os

os.environ.setdefault("OMP_NUM_THREADS", "2")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "2")
os.environ.setdefault("MKL_NUM_THREADS", "2")

import argparse  # noqa: E402
import calendar  # noqa: E402
import datetime as dt  # noqa: E402
import hashlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
import sys  # noqa: E402

import numpy as np  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t577_sieve as S  # noqa: E402

WORK = os.path.join(ROOT, "logs", "t650")
DEF_JSON = os.path.join(WORK, "definition.json")
RES_JSON = os.path.join(WORK, "result.json")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T650_policy_cycle.txt")
RATES_CSV = os.path.join(ROOT, "docs", "data", "cb_policy_rates.csv")

CCYS = ("AUD", "CAD", "CHF", "EUR", "GBP", "JPY", "NZD", "USD")
PAIRS28 = S.FX28
LEGS10 = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "GBPCHF", "GBPNZD", "NZDCHF", "NZDUSD", "USDCAD", "USDJPY")
LIVE7 = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
# value of each currency in USD (log of USD per unit) as a signed sum of log closes of the long-history legs: the BFS tree from USD
# over the 10 legs, shortest path, the USD route first, then symbol order (the t631_crosses.paths rule)
TREE = {"USD": (), "EUR": (("EURUSD", +1),), "NZD": (("NZDUSD", +1),), "CAD": (("USDCAD", -1),), "JPY": (("USDJPY", -1),),
        "AUD": (("AUDCAD", +1), ("USDCAD", -1)), "GBP": (("GBPCAD", +1), ("USDCAD", -1)), "CHF": (("NZDUSD", +1), ("NZDCHF", -1))}
LOOKBACK = 6
HORIZONS = (1, 3)
MONTH_END_SLACK = 4        # a month-end close is usable when its day is within the last 4 calendar days of the month
FIRST_T = (2010, 6)        # tau(t - 6m) = 2009-12-31 = the first row of the rate table: no earlier t is defined
LAST_T = (2026, 6)
HALVES = (("H1", (2010, 6), (2015, 12)), ("H2", (2016, 1), (2022, 5)), ("H12", (2010, 6), (2022, 5)),
          ("H3", (2022, 6), (2026, 6)), ("ALL", (2010, 6), (2026, 6)))
BLOCK = 12                 # months: the block of the circular block bootstrap (decides); 6 is printed as a sensitivity
BLOCK_ALT = 6
BOOT = 2000
SEED = 6501
CTRL_REPS = 400
PLANT_DELTAS = (0.25, 0.5, 1.0)     # percent of price per 3 months, planted as delta * h / 3 * s
T_PASS = 2.0
D3_LIMIT = 1.0                      # percent per 3 months

DEFINITION = """T-650 DEFINITION (fixed before any forward return is read)
  SIGNAL. Month index m; tau(m) = the last weekday (Mon-Fri) of calendar month m. rate_c(day) = the policy rate of currency c in
    force on that day (docs/data/cb_policy_rates.csv through t577_sieve.rate_at: a change applies from its effective date; EUR =
    the deposit facility). D_c(m) = rate_c(tau(m)) - rate_c(tau(m-6)). For a pair BQ: s(m) = sign(D_B(m) - D_Q(m)), the difference
    rounded to 1e-6 points, 0 when equal. Defined for m = 2010-06 .. 2026-06 (tau(2009-12) = 2009-12-31 is the first table row).
  PRICES. Daily closes of t577_sieve.fx_series (Dukascopy H1 history to 2022-05, the widest Robo file after). Locally only 10 legs
    have pre-2022 history: AUDCAD EURCAD EURUSD GBPCAD GBPCHF GBPNZD NZDCHF NZDUSD USDCAD USDJPY (all 8 currencies). The month-end
    close of a leg = its last daily close in month m, usable only if that day >= the last calendar day of m minus 4, else missing.
    PRIMARY UNIVERSE = the 28 crosses of the 8 currencies built from the currency values v_c (log USD per unit of c) over the fixed
    BFS tree from USD: EUR=EURUSD, NZD=NZDUSD, CAD=-USDCAD, JPY=-USDJPY, AUD=AUDCAD-USDCAD, GBP=GBPCAD-USDCAD, CHF=NZDUSD-NZDCHF
    (logs); log BQ = v_B - v_Q. Same universe in every half. SECONDARY (reference) = every pair's own direct series where it exists.
  RETURN. r_h(m) = 100 * (log BQ(m + h) - log BQ(m)), h = 1 and 3 months, missing if either close is missing.
  STATISTIC. Over the observations (pair, m) of a half with s != 0 and r finite: M_h = mean of s * r_h (percent of price);
    HIT_h = share with s * r_h > 0. Reference: A_h = sum of s * r_h over all finite (pair, m) including s = 0, divided by their count.
    Pooled over the 28 crosses and per cross.
  INFERENCE. Circular block bootstrap over MONTHS of the half, block 12 months (6 printed as a sensitivity), 2000 draws, seed 6501:
    a draw takes whole months, i.e. all 28 crosses of that month together, so the cross-pair dependence (28 crosses of 8 currencies,
    7 free values) and the overlap of 3-month windows (lag <= 2 < block) are kept inside a draw. t(M) = M / sd*(M);
    t(HIT) = (HIT - 0.5) / sd*(HIT). Per cross the same draws.
  CURRENCY CHECK. With all 8 values present, sum over crosses of s * r = sum over currencies of n_c * (dv_c - mean_c dv), where
    n_c = sum over the other currencies of sign(D_c - D_other): the contribution of each currency is printed (it sums to M on the
    months where all values exist), and M is recomputed leaving out the 7 crosses of each currency in turn.
  HALVES by the signal month m: H1 2010-06..2015-12, H2 2016-01..2022-05, H12 = H1 + H2, H3 2022-06..2026-06, ALL; an observation
    is used only if its forward close exists (data ends 2026-07, so H3 ends earlier for h = 3).
  CONTROLS. (a) random sign: s permuted within each cross over the months of the half, 400 draws, each judged by the same bootstrap:
    the share of t > 2 and t < -2; (b) shifted sign: the whole s matrix shifted circularly by a random 24..n-24 months (keeps the
    cross-section and the persistence of s); (c) planted: r_h + delta * h / 3 * s for delta = 0.25 / 0.5 / 1.0 percent per 3 months;
    (d) flat share: the share of (cross, m) with s = 0 over 2010-06..2026-06, and the share with D_B = D_Q = 0.
  SCORING. D1 = t(HIT_3) > 2 on H12 (primary universe). D2 = t(HIT_3) > 2 on H3. D3 = |M_3| < 1.0 on H12 and on H3.
    D4 = the per-leg word of the side rule (part 2, run only if D1 or D2 passes). D5 = flat share > 0.5 over 2010-06..2026-06.
"""


# ============================================================================== definition stamp
def def_sha(text: str = None) -> str:
    return hashlib.sha1((DEFINITION if text is None else text).encode("utf-8")).hexdigest()


def now_stamp() -> str:
    import t647_month_end_continuation as F647
    return F647.now_stamp()


def fix_definition(path: str = DEF_JSON, stamp: str = None) -> dict:
    """Write the definition with its sha1 and the `date` stamp; refuse to overwrite a DIFFERENT stamped definition."""
    if os.path.exists(path):
        with io.open(path, encoding="utf-8") as f:
            old = json.load(f)
        if old.get("sha1") != def_sha():
            raise SystemExit("REFUSED: %s holds a different definition (sha1 %s)" % (path, old.get("sha1")))
        return old
    os.makedirs(os.path.dirname(path), exist_ok=True)
    rec = {"task": "T-650", "stamp": stamp or now_stamp(), "sha1": def_sha(), "text": DEFINITION,
           "note": "stamped before any forward return was read"}
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(rec, f, ensure_ascii=False, indent=1)
    return rec


def check_definition(path: str = DEF_JSON) -> dict:
    if not os.path.exists(path):
        raise SystemExit("REFUSED: run --fix-definition first")
    with io.open(path, encoding="utf-8") as f:
        rec = json.load(f)
    if rec.get("sha1") != def_sha() or rec.get("text") != DEFINITION:
        raise SystemExit("REFUSED: the definition changed after the stamp (%s)" % rec.get("stamp"))
    return rec


# ============================================================================== calendar
def ym(m: int) -> tuple:
    return 1970 + m // 12, m % 12 + 1


def ym_str(m: int) -> str:
    y, mo = ym(m)
    return "%04d-%02d" % (y, mo)


def last_cal_day(m: int) -> int:
    y, mo = ym(m)
    return S.to_day("%04d-%02d-%02d" % (y, mo, calendar.monthrange(y, mo)[1]))


def tau(m: int) -> int:
    """The last weekday (Mon-Fri) of month m as a day number."""
    d = last_cal_day(m)
    while (d + 3) % 7 >= 5:          # 1970-01-01 (day 0) was a Thursday: (d + 3) % 7 = 0 on Mondays
        d -= 1
    return d


# ============================================================================== signal
def deltas(rates: dict, months, lookback: int = LOOKBACK) -> dict:
    """{currency: array of D_c(m)} = rate(tau(m)) - rate(tau(m - lookback))."""
    t_now = np.array([tau(m) for m in months], dtype="int64")
    t_old = np.array([tau(m - lookback) for m in months], dtype="int64")
    return {c: S.rate_at(rates, c, t_now) - S.rate_at(rates, c, t_old) for c in CCYS}


def pair_signal(D: dict, pair: str) -> np.ndarray:
    d = np.round(D[pair[:3]] - D[pair[3:]], 6)
    return np.sign(d).astype("int8")


def signals(D: dict, pairs=PAIRS28) -> np.ndarray:
    return np.stack([pair_signal(D, p) for p in pairs])


def n_score(D: dict, ccys=CCYS) -> dict:
    """n_c(m) = sum over the other currencies of sign(D_c - D_other)."""
    out = {}
    for c in ccys:
        acc = np.zeros(len(D[c]), dtype="int64")
        for o in ccys:
            if o != c:
                acc += np.sign(np.round(D[c] - D[o], 6)).astype("int64")
        out[c] = acc
    return out


# ============================================================================== prices
def month_closes(day, close, months, slack: int = MONTH_END_SLACK) -> np.ndarray:
    """log close of the last daily close of every month of `months`; nan when the month has none or it is earlier than the last
    calendar day minus slack."""
    day = np.asarray(day, dtype="int64")
    close = np.asarray(close, dtype="float64")
    mi = S.month_index(day)
    out = np.full(len(months), np.nan)
    for k, m in enumerate(months):
        i = int(np.searchsorted(mi, m, side="right")) - 1
        if i >= 0 and mi[i] == m and day[i] >= last_cal_day(m) - slack and close[i] > 0:
            out[k] = math.log(close[i])
    return out


def currency_values(leg_logs: dict, tree: dict = TREE) -> dict:
    """{currency: log USD per unit} from the month-end log closes of the tree legs (nan where a leg is missing)."""
    n = len(next(iter(leg_logs.values())))
    out = {}
    for c, path in tree.items():
        v = np.zeros(n)
        for sym, g in path:
            v = v + g * leg_logs[sym]
        out[c] = v
    return out


def cross_logs(values: dict, pairs=PAIRS28) -> np.ndarray:
    return np.stack([values[p[:3]] - values[p[3:]] for p in pairs])


def forward(L: np.ndarray, h: int) -> np.ndarray:
    """100 * (L[:, k + h] - L[:, k]); nan past the end."""
    R = np.full(L.shape, np.nan)
    if h < L.shape[1]:
        R[:, :-h] = 100.0 * (L[:, h:] - L[:, :-h])
    return R


# ============================================================================== statistics
def month_aggregates(s: np.ndarray, R: np.ndarray) -> dict:
    """Per month (column) sums over pairs (rows): sr = sum s*r over active finite, na = active finite count, nh = hits,
    nall = finite count."""
    fin = np.isfinite(R)
    act = fin & (s != 0)
    sr = np.where(act, s * np.where(fin, R, 0.0), 0.0)
    hit = act & (sr > 0)
    return {"sr": sr.sum(0), "na": act.sum(0).astype(float), "nh": hit.sum(0).astype(float), "nall": fin.sum(0).astype(float),
            "sr_p": sr, "na_p": act.astype(float), "nh_p": hit.astype(float), "nall_p": fin.astype(float)}


def point(sr, na, nh, nall) -> dict:
    tna = float(np.sum(na))
    return {"M": float(np.sum(sr) / tna) if tna else float("nan"), "HIT": float(np.sum(nh) / tna) if tna else float("nan"),
            "A": float(np.sum(sr) / np.sum(nall)) if np.sum(nall) else float("nan"), "n_obs": int(tna), "n_all": int(np.sum(nall))}


def block_index(n: int, block: int, draws: int, seed: int) -> np.ndarray:
    """draws x n month positions of a circular block bootstrap (start uniform, `block` consecutive, wrapped)."""
    rng = np.random.default_rng(seed)
    nb = int(math.ceil(n / float(block)))
    starts = rng.integers(0, n, size=(draws, nb))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]) % n
    return idx.reshape(draws, nb * block)[:, :n]


def boot_stats(sr, na, nh, idx) -> dict:
    """bootstrap sd of M and HIT from per-month aggregates (1-d arrays over the half's months) and index draws."""
    SR, NA, NH = sr[idx].sum(1), na[idx].sum(1), nh[idx].sum(1)
    ok = NA > 0
    M = SR[ok] / NA[ok]
    H = NH[ok] / NA[ok]
    return {"sdM": float(np.std(M, ddof=1)) if len(M) > 2 else float("nan"), "sdH": float(np.std(H, ddof=1)) if len(H) > 2 else float("nan")}


def tstats(pt: dict, bs: dict) -> dict:
    tM = pt["M"] / bs["sdM"] if bs["sdM"] and bs["sdM"] == bs["sdM"] and bs["sdM"] > 0 else float("nan")
    tH = (pt["HIT"] - 0.5) / bs["sdH"] if bs["sdH"] and bs["sdH"] == bs["sdH"] and bs["sdH"] > 0 else float("nan")
    return {"tM": tM, "tH": tH}


def judge_half(s, R, cols, idx) -> dict:
    """Pooled point + t for the columns `cols` of s / R with bootstrap draws idx (over positions of cols)."""
    ag = month_aggregates(s[:, cols], R[:, cols])
    pt = point(ag["sr"], ag["na"], ag["nh"], ag["nall"])
    bs = boot_stats(ag["sr"], ag["na"], ag["nh"], idx)
    out = dict(pt)
    out.update(bs)
    out.update(tstats(pt, bs))
    out["n_months"] = int(np.sum(ag["nall"] > 0))
    return out, ag


def per_pair(ag: dict, idx, pairs) -> dict:
    out = {}
    for k, p in enumerate(pairs):
        pt = point(ag["sr_p"][k], ag["na_p"][k], ag["nh_p"][k], ag["nall_p"][k])
        bs = boot_stats(ag["sr_p"][k], ag["na_p"][k], ag["nh_p"][k], idx)
        pt.update(tstats(pt, bs))
        out[p] = pt
    return out


def decompose(D: dict, values: dict, cols, h: int, pairs=PAIRS28) -> dict:
    """Currency contributions to the pooled sum on months where all 8 values exist at m and m + h:
    sum_pairs s * r = sum_c n_c * (dv_c - mean dv). Returns {c: contribution / n_active}, the pooled M on those months, n months."""
    n = n_score(D)
    V = np.stack([values[c] for c in CCYS])
    dV = np.full(V.shape, np.nan)
    dV[:, :-h] = 100.0 * (V[:, h:] - V[:, :-h])
    cols = np.asarray(cols)
    ok = np.all(np.isfinite(dV[:, cols]), axis=0)
    use = cols[ok]
    dmean = dV[:, use].mean(0)
    contrib = {}
    for k, c in enumerate(CCYS):
        contrib[c] = float(np.sum(n[c][use] * (dV[k, use] - dmean)))
    s = signals(D, pairs)
    act = float(np.sum(s[:, use] != 0))
    total_pairs = 0.0
    for j, p in enumerate(pairs):
        r = 100.0 * (values[p[:3]] - values[p[3:]])
        rr = np.full(len(r), np.nan)
        rr[:-h] = r[h:] - r[:-h]
        total_pairs += float(np.sum(s[j, use] * rr[use]))
    return {"contrib": {c: v / act for c, v in contrib.items()}, "M_pairs": total_pairs / act if act else float("nan"),
            "sum_contrib": sum(contrib.values()) / act if act else float("nan"), "n_months": int(len(use)), "n_dropped": int(np.sum(~ok))}


# ============================================================================== controls
def perm_within(s: np.ndarray, rng) -> np.ndarray:
    out = s.copy()
    for k in range(out.shape[0]):
        out[k] = out[k, rng.permutation(out.shape[1])]
    return out


def shift_all(s: np.ndarray, rng, min_shift: int = 24) -> np.ndarray:
    n = s.shape[1]
    if n <= 2 * min_shift:
        return np.roll(s, n // 2, axis=1)
    return np.roll(s, int(rng.integers(min_shift, n - min_shift + 1)), axis=1)


def control_run(s, R, idx, kind: str, reps: int, seed: int) -> dict:
    rng = np.random.default_rng(seed)
    tH, tM, H, M = [], [], [], []
    for _ in range(reps):
        sc = perm_within(s, rng) if kind == "perm" else shift_all(s, rng)
        ag = month_aggregates(sc, R)
        pt = point(ag["sr"], ag["na"], ag["nh"], ag["nall"])
        t = tstats(pt, boot_stats(ag["sr"], ag["na"], ag["nh"], idx))
        tH.append(t["tH"])
        tM.append(t["tM"])
        H.append(pt["HIT"])
        M.append(pt["M"])
    tH, tM = np.array(tH), np.array(tM)
    return {"reps": reps, "share_tH_gt2": float(np.mean(tH > T_PASS)), "share_tH_lt_m2": float(np.mean(tH < -T_PASS)),
            "share_tM_gt2": float(np.mean(tM > T_PASS)), "share_tM_lt_m2": float(np.mean(tM < -T_PASS)),
            "HIT_mean": float(np.mean(H)), "HIT_sd": float(np.std(H)), "M_mean": float(np.mean(M)), "M_sd": float(np.std(M)),
            "tH_sd": float(np.std(tH)), "tM_sd": float(np.std(tM))}


def plant(s, R, h: int, delta: float) -> np.ndarray:
    return R + delta * h / 3.0 * s


# ============================================================================== scoring
def score(res: dict) -> list:
    out = []
    p12 = res["primary"]["H12"]["h3"]
    p3 = res["primary"]["H3"]["h3"]
    d1 = p12["tH"] > T_PASS
    out.append(("D1", "СБЫЛОСЬ" if d1 else "ПРОМАХ", "H12 h=3: HIT %.4f t(HIT) %+.2f (M %+.3f%% t %+.2f), pass at t > 2" % (p12["HIT"], p12["tH"], p12["M"], p12["tM"])))
    d2 = p3["tH"] > T_PASS
    out.append(("D2", "СБЫЛОСЬ" if d2 else "ПРОМАХ", "H3 h=3: HIT %.4f t(HIT) %+.2f (M %+.3f%% t %+.2f), pass at t > 2" % (p3["HIT"], p3["tH"], p3["M"], p3["tM"])))
    d3 = abs(p12["M"]) < D3_LIMIT and abs(p3["M"]) < D3_LIMIT
    out.append(("D3", "СБЫЛОСЬ" if d3 else "ПРОМАХ", "|M_3| H12 %.3f%%, H3 %.3f%% against 1.0%% per 3 months" % (abs(p12["M"]), abs(p3["M"]))))
    if d1 or d2:
        out.append(("D4", res.get("D4", "НЕ ОЦЕНЕНО"), res.get("D4_text", "side rule pending")))
    else:
        out.append(("D4", "НЕ ПРОВЕРЯЛОСЬ", "neither D1 nor D2 passed, so part (2) (the side rule) was not run, as the accept says"))
    f = res["flat"]["share_s0"]
    out.append(("D5", "СБЫЛОСЬ" if f > 0.5 else "ПРОМАХ", "flat share (s = 0) %.3f over %d (cross, month); both changes zero %.3f" % (f, res["flat"]["n"], res["flat"]["share_both0"])))
    return out, (d1 or d2)


# ============================================================================== data and the run
def month_grid():
    a = S.mi(*FIRST_T)
    b = S.mi(*LAST_T) + max(HORIZONS) + 1
    return np.arange(a, b + 1, dtype="int64")


def load_series(pairs) -> dict:
    duka = S.scan_rates(S.DUKA)
    robo = S.scan_rates(S.ROBO)
    out = {}
    for p in pairs:
        s = S.fx_series(p, duka, robo)
        if s is not None:
            out[p] = s
    return out


def half_cols(months, a: tuple, b: tuple) -> np.ndarray:
    lo, hi = S.mi(*a), S.mi(*b)
    return np.flatnonzero((months >= lo) & (months <= hi))


def analyse_universe(s, L, months, pairs, with_controls: bool, log=print) -> dict:
    out = {}
    for name, a, b in HALVES:
        cols = half_cols(months, a, b)
        res_h = {}
        for h in HORIZONS:
            R = forward(L, h)
            # trim the half to the months whose forward close can exist in this universe
            fin_any = np.isfinite(R[:, cols]).any(0)
            c2 = cols[fin_any] if fin_any.any() else cols[:0]
            if len(c2) < 6:
                res_h["h%d" % h] = None
                continue
            idx = block_index(len(c2), BLOCK, BOOT, SEED + h)
            pooled, ag = judge_half(s, R, c2, idx)
            idx6 = block_index(len(c2), BLOCK_ALT, BOOT, SEED + 100 + h)
            alt = tstats(pooled, boot_stats(ag["sr"], ag["na"], ag["nh"], idx6))
            pooled["tM_b6"], pooled["tH_b6"] = alt["tM"], alt["tH"]
            pooled["first"], pooled["last"] = ym_str(int(months[c2[0]])), ym_str(int(months[c2[-1]]))
            pooled["pairs"] = per_pair(ag, idx, pairs)
            pooled["n_pairs"] = int(sum(1 for p in pooled["pairs"].values() if p["n_all"] > 0))
            if with_controls and name in ("H12", "H3"):
                sc, Rc = s[:, c2], R[:, c2]
                pooled["ctrl_perm"] = control_run(sc, Rc, idx, "perm", CTRL_REPS, SEED + 7 + h)
                pooled["ctrl_shift"] = control_run(sc, Rc, idx, "shift", CTRL_REPS, SEED + 11 + h)
                pl = {}
                for dlt in PLANT_DELTAS:
                    Rp = plant(sc, Rc, h, dlt)
                    agp = month_aggregates(sc, Rp)
                    ptp = point(agp["sr"], agp["na"], agp["nh"], agp["nall"])
                    ptp.update(tstats(ptp, boot_stats(agp["sr"], agp["na"], agp["nh"], idx)))
                    pl[str(dlt)] = ptp
                pooled["plant"] = pl
            res_h["h%d" % h] = pooled
            log("  %s h=%d done" % (name, h))
        out[name] = res_h
    return out


def run(series: dict = None, rates: dict = None, write: bool = True, out_path: str = None, log=print) -> tuple:
    rec = check_definition()
    months = month_grid()
    if rates is None:
        rates = S.load_rates(RATES_CSV)
    if series is None:
        series = load_series(PAIRS28)
    sig_months = months.copy()
    D = deltas(rates, sig_months)
    sig_ok = sig_months <= S.mi(*LAST_T)
    s_all = signals(D)
    s_all[:, ~sig_ok] = 0
    # primary universe
    leg_logs = {p: month_closes(series[p].day, series[p].close, months) for p in LEGS10}
    V = currency_values(leg_logs)
    Lp = cross_logs(V)
    res = {"definition_stamp": rec["stamp"], "definition_sha1": rec["sha1"], "months": [ym_str(int(months[0])), ym_str(int(months[-1]))]}
    cov = {}
    for p, s in series.items():
        lg = month_closes(s.day, s.close, months)
        cov[p] = {"first": str(dt.date(1970, 1, 1) + dt.timedelta(int(s.day[0]))), "last": str(dt.date(1970, 1, 1) + dt.timedelta(int(s.day[-1]))),
                  "months_ok": int(np.isfinite(lg).sum()), "months_ok_pre2022_06": int(np.isfinite(lg[months < S.mi(2022, 6)]).sum())}
    res["coverage"] = cov
    log("primary universe")
    res["primary"] = analyse_universe(s_all, Lp, months, PAIRS28, True, log)
    # secondary: direct pairs where they exist
    log("direct universe")
    dpairs = [p for p in PAIRS28 if p in series]
    Ld = np.stack([month_closes(series[p].day, series[p].close, months) for p in dpairs])
    sd = np.stack([s_all[PAIRS28.index(p)] for p in dpairs])
    res["direct"] = analyse_universe(sd, Ld, months, dpairs, False, log)
    # triangle / tree check: direct vs tree one-month returns
    tri = {}
    R1t = forward(Lp, 1)
    R1d = forward(Ld, 1)
    for k, p in enumerate(dpairs):
        j = PAIRS28.index(p)
        for nm, a, b in (("H12", (2010, 6), (2022, 5)), ("H3", (2022, 6), (2026, 6))):
            cols = half_cols(months, a, b)
            x, y = R1t[j, cols], R1d[k, cols]
            ok = np.isfinite(x) & np.isfinite(y)
            if ok.sum() >= 12:
                tri.setdefault(p, {})[nm] = {"n": int(ok.sum()), "rms_diff": float(np.sqrt(np.mean((x[ok] - y[ok]) ** 2))),
                                             "corr": float(np.corrcoef(x[ok], y[ok])[0, 1]), "sd": float(np.std(y[ok]))}
    res["tree_check"] = tri
    # currency decomposition and leave-one-currency-out, h = 3
    dec = {}
    for nm, a, b in (("H12", (2010, 6), (2022, 5)), ("H3", (2022, 6), (2026, 6))):
        cols = half_cols(months, a, b)
        d = decompose(D, V, cols, 3)
        R3 = forward(Lp, 3)
        fin_any = np.isfinite(R3[:, cols]).any(0)
        c2 = cols[fin_any]
        idx = block_index(len(c2), BLOCK, BOOT, SEED + 3)
        lo = {}
        for c in CCYS:
            keep = [i for i, p in enumerate(PAIRS28) if c not in (p[:3], p[3:])]
            pt, _ag = judge_half(s_all[keep], R3[keep], c2, idx)
            lo[c] = {"M": pt["M"], "tM": pt["tM"], "HIT": pt["HIT"], "tH": pt["tH"], "n_obs": pt["n_obs"]}
        d["leave_out"] = lo
        dec[nm] = d
    res["decomp"] = dec
    # signal census
    sc = s_all[:, sig_ok]
    Dm = np.stack([D[c] for c in CCYS])[:, sig_ok]
    both0 = np.zeros(sc.shape, dtype=bool)
    for k, p in enumerate(PAIRS28):
        both0[k] = (np.round(D[p[:3]][sig_ok], 6) == 0) & (np.round(D[p[3:]][sig_ok], 6) == 0)
    res["flat"] = {"n": int(sc.size), "share_s0": float(np.mean(sc == 0)), "share_both0": float(np.mean(both0)),
                   "share_pos": float(np.mean(sc > 0)), "share_neg": float(np.mean(sc < 0)),
                   "ccy_flat": {c: float(np.mean(np.round(Dm[k], 6) == 0)) for k, c in enumerate(CCYS)}}
    flips = []
    for k in range(sc.shape[0]):
        x = sc[k]
        flips.append(int(np.sum((x[1:] != x[:-1]))))
    res["flat"]["changes_per_year_median"] = float(np.median(flips)) / (sc.shape[1] / 12.0)
    by_half = {}
    for nm, a, b in HALVES:
        cols = half_cols(sig_months, a, b)
        x = s_all[:, cols]
        by_half[nm] = {"share_s0": float(np.mean(x == 0)), "n": int(x.size)}
    res["flat"]["by_half"] = by_half
    # per-leg word (reference)
    import leg_or_law as LL
    words = {}
    for nm in ("H12", "H3"):
        pr = res["primary"][nm]["h3"]
        if pr:
            eff = {p: v["M"] for p, v in pr["pairs"].items() if v["n_obs"] > 0}
            words[nm] = LL.judge(eff, material=D3_LIMIT, name="T-650 M_3 per cross %s" % nm)
    res["words"] = words
    # sign consistency of per-cross M_3 over H1, H2, H3 (chance with independent halves: 2 x (1/2)^3 = 1/4 of the crosses)
    same = {"pos": [], "neg": []}
    for p in PAIRS28:
        ms = []
        for nm in ("H1", "H2", "H3"):
            r = res["primary"][nm].get("h3")
            v = r["pairs"][p] if r else None
            ms.append(v["M"] if v and v["n_obs"] else float("nan"))
        if all(x == x and x > 0 for x in ms):
            same["pos"].append(p)
        elif all(x == x and x < 0 for x in ms):
            same["neg"].append(p)
    res["sign_consistency"] = same
    # look-ahead audit: rate changes effective after the earliest month-end close of the tree legs and on or before tau(m)
    eff = []
    for c in CCYS:
        key = "EURDFR" if c == "EUR" and "EURDFR" in rates else c
        eff += [(c, int(d)) for d in rates[key][0]]
    la = []
    for k, m in enumerate(months):
        if m > S.mi(*LAST_T):
            continue
        cds = []
        for sym in LEGS10:
            s = series[sym]
            mi_ = S.month_index(s.day)
            i = int(np.searchsorted(mi_, m, side="right")) - 1
            if i >= 0 and mi_[i] == m:
                cds.append(int(s.day[i]))
        if not cds:
            continue
        lo, hi = min(cds), tau(int(m))
        for c, d in eff:
            if lo < d <= hi:
                la.append((c, str(dt.date(1970, 1, 1) + dt.timedelta(d)), ym_str(int(m)), hi - lo))
    res["lookahead"] = la
    sc_rows, gate = score(res)
    res["score"] = sc_rows
    res["gate_part2"] = gate
    os.makedirs(WORK, exist_ok=True)
    with io.open(RES_JSON, "w", encoding="utf-8", newline="\n") as f:
        json.dump(res, f, ensure_ascii=False, indent=1, default=_jd)
    text = render(res, now_stamp())
    if write:
        with io.open(out_path or OUT_TXT, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    return text, res


def _jd(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, (dict,)):
        return o
    return str(o)


# ============================================================================== render
def _f(v, spec="%+.3f"):
    if v is None or (isinstance(v, float) and v != v):
        return "-"
    return spec % v


def render(res: dict, stamp: str) -> str:
    L = []
    w = L.append
    w("ПРОИСХОЖДЕНИЕ: scripts/t650_policy_cycle.py --report, %s (time by date); data: daily closes of t577_sieve.fx_series "
      "(D:/Nevod_tick_cache_duka_hist H1 to 2022-05, D:/Nevod_tick_cache Robo H1 after) and docs/data/cb_policy_rates.csv; "
      "zero engine; definition sha1 %s stamped %s before any return was read." % (stamp, res["definition_sha1"], res["definition_stamp"]))
    w("")
    w("T-650 POLICY-CYCLE DIVERGENCE: does the 6-month change of the policy-rate differential sign the next 1 / 3 months of the pair?")
    w("All math in ASCII. Percent = percent of price (100 x log return). t = statistic / bootstrap sd (block 12 months).")
    w("")
    w(DEFINITION)
    w("== 0. DATA ==")
    w("  pair     first day   last day    month-ends ok (all / before 2022-06)")
    for p in PAIRS28:
        c = res["coverage"].get(p)
        if c:
            w("  %-7s  %s  %s  %4d / %4d" % (p, c["first"], c["last"], c["months_ok"], c["months_ok_pre2022_06"]))
        else:
            w("  %-7s  MISSING (no series in the T-577 loaders)" % p)
    w("  Only the 10 legs have local history before 2022-06, so the PRIMARY universe (the same 28 crosses in every half) is built")
    w("  from them through the fixed tree; the direct series of the other pairs exist only from 2022-06 or 2024 (secondary table).")
    w("")
    w("  Tree check (one-month returns, tree-built cross against the pair's own series): rms of the difference vs the sd of the return")
    w("  pair     half  n     rms diff  sd      corr")
    for p, d in sorted(res["tree_check"].items()):
        for nm, v in d.items():
            w("  %-7s  %-4s %4d  %7.3f  %7.3f  %.4f" % (p, nm, v["n"], v["rms_diff"], v["sd"], v["corr"]))
    w("")
    w("== 1. THE SIGNAL ==")
    f = res["flat"]
    w("  (cross, month) 2010-06..2026-06: n %d; s = 0 share %.3f, s = +1 %.3f, s = -1 %.3f; both changes zero %.3f" % (f["n"], f["share_s0"], f["share_pos"], f["share_neg"], f["share_both0"]))
    w("  s = 0 share by half: " + ", ".join("%s %.4f (n %d)" % (k, v["share_s0"], v["n"]) for k, v in f["by_half"].items()))
    w("  share of months with no 6-month change, per currency: " + ", ".join("%s %.2f" % (c, v) for c, v in f["ccy_flat"].items()))
    w("  sign changes of s per cross, median per year: %.2f" % f["changes_per_year_median"])
    w("")
    for uni, title in (("primary", "PRIMARY: 28 tree-built crosses"), ("direct", "SECONDARY (reference): direct series where they exist")):
        w("== 2%s. KEY TABLE - %s ==" % ("a" if uni == "primary" else "b", title))
        w("  half h  months  first..last       pairs  n obs   M_h %     t(M)   t6(M)  HIT     t(HIT) t6(HIT) A_h %    per-pair M_h: min / median / max, M>0 of n, t(M)>2, t(M)<-2")
        for nm, _a, _b in HALVES:
            for h in HORIZONS:
                r = res[uni][nm].get("h%d" % h)
                if not r:
                    w("  %-4s %d  (too few months)" % (nm, h))
                    continue
                pm = [v["M"] for v in r["pairs"].values() if v["n_obs"] > 0]
                tp = [v["tM"] for v in r["pairs"].values() if v["n_obs"] > 0]
                pos = sum(1 for v in pm if v > 0)
                w("  %-4s %d  %5d   %s..%s  %3d   %6d  %+7.3f  %+6.2f %+6.2f  %.4f  %+6.2f %+6.2f  %+7.3f   %+.3f / %+.3f / %+.3f, %d of %d, %d, %d" % (
                    nm, h, r["n_months"], r["first"], r["last"], r["n_pairs"], r["n_obs"], r["M"], r["tM"], r["tM_b6"], r["HIT"], r["tH"], r["tH_b6"], r["A"],
                    min(pm), float(np.median(pm)), max(pm), pos, len(pm), sum(1 for t in tp if t > 2), sum(1 for t in tp if t < -2)))
        w("")
    w("== 3. PER CROSS, PRIMARY, h = 3 (M %, t(M), HIT, n obs) ==")
    w("  cross    H1                              H2                              H3")
    for p in PAIRS28:
        cells = []
        for nm in ("H1", "H2", "H3"):
            r = res["primary"][nm].get("h3")
            v = r["pairs"][p] if r else None
            cells.append("%+7.3f %+6.2f %.3f %4d" % (v["M"], v["tM"], v["HIT"], v["n_obs"]) if v and v["n_obs"] else "%30s" % "-")
        w("  %-7s  %s" % (p, "   ".join(cells)))
    w("")
    w("== 4. CURRENCY CHECK, PRIMARY, h = 3 ==")
    for nm, d in res["decomp"].items():
        w("  %s: months with all 8 values %d (dropped %d); M over the crosses %+.4f = sum of contributions %+.4f" % (nm, d["n_months"], d["n_dropped"], d["M_pairs"], d["sum_contrib"]))
        w("    contribution to M, percent: " + ", ".join("%s %+.3f" % (c, v) for c, v in d["contrib"].items()))
        w("    leave the 7 crosses of one currency out (21 crosses): " + "; ".join("-%s M %+.3f t %+.2f HIT %.3f t %+.2f" % (c, v["M"], v["tM"], v["HIT"], v["tH"]) for c, v in d["leave_out"].items()))
    w("")
    w("== 5. CONTROLS, PRIMARY ==")
    w("  half h  control  reps  share t(HIT)>2  t(HIT)<-2  t(M)>2  t(M)<-2  HIT mean (sd)     M mean (sd)       sd of t(HIT) / t(M)")
    for nm in ("H12", "H3"):
        for h in HORIZONS:
            r = res["primary"][nm].get("h%d" % h)
            if not r or "ctrl_perm" not in r:
                continue
            for key, lab in (("ctrl_perm", "perm"), ("ctrl_shift", "shift")):
                c = r[key]
                w("  %-4s %d  %-7s  %4d  %.3f           %.3f      %.3f   %.3f    %.4f (%.4f)   %+.4f (%.4f)   %.2f / %.2f" % (
                    nm, h, lab, c["reps"], c["share_tH_gt2"], c["share_tH_lt_m2"], c["share_tM_gt2"], c["share_tM_lt_m2"], c["HIT_mean"], c["HIT_sd"], c["M_mean"], c["M_sd"], c["tH_sd"], c["tM_sd"]))
    w("  planted (r_h + delta * h / 3 * s), delta percent per 3 months:")
    for nm in ("H12", "H3"):
        for h in HORIZONS:
            r = res["primary"][nm].get("h%d" % h)
            if not r or "plant" not in r:
                continue
            w("  %-4s %d  real M %+.3f t %+.2f HIT %.4f t %+.2f | " % (nm, h, r["M"], r["tM"], r["HIT"], r["tH"]) + " | ".join(
                "d %.2f: M %+.3f t %+.2f HIT %.4f t %+.2f" % (float(k), v["M"], v["tM"], v["HIT"], v["tH"]) for k, v in r["plant"].items()))
    w("")
    w("== 6. PER-LEG WORD (leg_or_law.judge on per-cross M_3, material 1.0 percent; REFERENCE: 28 crosses share 8 currencies) ==")
    for nm, j in res["words"].items():
        w("  %s: %s; crosses %d, M_3 > 0 on %d, sign-test p %.3f; top %s %+.3f (share %.3f, concentrated %s); without the top p %.3f, survives %s" % (
            nm, j["verdict"], j["n_legs"], j["pos"], j["p_sign"], j["top_leg"], j["top_effect"], j["share_top"], j["concentrated"], j["p_without_top"], j["survives_drop"]))
    w("  The word is mechanical: СВОЙСТВО ПАРЫ is given because one cross reaches 1 percent; the sign test is at chance on both halves.")
    sc = res["sign_consistency"]
    w("  Crosses whose M_3 keeps one sign on H1, H2 and H3: positive %d (%s), negative %d (%s); with independent halves chance is 28 / 4 = 7." % (
        len(sc["pos"]), " ".join(sc["pos"]), len(sc["neg"]), " ".join(sc["neg"])))
    w("")
    w("== 6b. LOOK-AHEAD AUDIT ==")
    w("  rate changes effective after the earliest month-end close of the 10 legs and on or before tau(m): %d" % len(res["lookahead"]))
    for c, d, m, gap in res["lookahead"]:
        w("    %s effective %s, signal month %s, close-to-tau gap %d days" % (c, d, m, gap))
    w("")
    w("== 6c. LIMITS ==")
    w("  ГРАНИЦА КОРПУСА: before 2022-06 only 10 legs exist locally; the 28 crosses are built from them (tree check above: rms of the")
    w("    difference 0.00-0.09 percent against a monthly sd of 1.1-3.5 percent) and are 7 free currency values a month, not 28 pairs;")
    w("    144 signal months on 2010-06..2022-05 and 47-49 on 2022-06..2026-06; the policy table starts 2009-12-31, so 2010-01..05 has")
    w("    no 6-month change and H1 starts 2010-06; the Dukascopy -> Robo seam sits in 2022-05 / 06 (both bid H1 bars).")
    w("  ГРАНИЦА КОРПУСА (instrument, fixed in the definition): the shifted-sign control is degenerate on H3 (47-49 months leave 1-2")
    w("    possible shifts of 24..n-24), its rows there are not a control; the permuted control on H3 h = 1 shows t(HIT) > 2 in 0.105")
    w("    of draws (nominal 0.025, sd of t 1.27): the 49-month bootstrap is anti-conservative there by about 1.3x; on H12 it is")
    w("    conservative (sd of t 0.7-1.0). Planted power: delta 0.5 percent per 3 months gives t ~ 1.8-2.0, delta 1.0 gives t ~ 3.4-3.7.")
    w("")
    w("== 7. PREDICTIONS (docs/tasks.yaml T-650 predict_1103) ==")
    for k, word, txt in res["score"]:
        w("  %s %s: %s" % (k, word, txt))
    w("")
    return "\n".join(L) + "\n"


# ============================================================================== self-test
def self_test() -> int:
    fails = []
    n_ok = [0]

    def check(name, cond):
        if cond:
            n_ok[0] += 1
        else:
            fails.append(name)
            print("FAIL", name)

    # calendar
    check("tau 2009-12 = Thu 31", tau(S.mi(2009, 12)) == S.to_day("2009-12-31"))
    check("tau 2026-05 = Fri 29 (31 is Sunday)", tau(S.mi(2026, 5)) == S.to_day("2026-05-29"))
    check("tau 2024-08 = Fri 30 (31 is Saturday)", tau(S.mi(2024, 8)) == S.to_day("2024-08-30"))
    check("last cal day Feb 2024", last_cal_day(S.mi(2024, 2)) == S.to_day("2024-02-29"))
    # signal on a stub table: effective dates, ties, float noise
    def stub(rows):
        r = {}
        for c, d, v in rows:
            r.setdefault(c, []).append((S.to_day(d), v))
        return {c: (np.array([d for d, _ in v], dtype="int64"), np.array([x for _, x in v])) for c, v in r.items()}
    base = [(c, "2009-12-31", 1.0) for c in CCYS]
    rows = base + [("USD", "2010-03-15", 1.25), ("EUR", "2010-03-15", 1.25), ("JPY", "2010-06-30", 0.875), ("AUD", "2010-07-01", 1.5),
                   ("GBP", "2010-02-01", 1.125), ("GBP", "2010-03-01", 1.375), ("CAD", "2010-04-01", 0.125 + 1.25), ("CAD", "2010-05-01", 1.0 + 0.375),
                   ("NZD", "2010-01-15", 1.25)]
    rt = stub(rows)
    m = np.array([S.mi(2010, 6)])
    D = deltas(rt, m)
    check("EURUSD equal hikes -> 0", pair_signal(D, "EURUSD")[0] == 0)
    check("USDJPY: JPY cut effective on tau -> +1", pair_signal(D, "USDJPY")[0] == 1)
    check("AUDUSD: AUD hike effective after tau not seen -> -1", pair_signal(D, "AUDUSD")[0] == -1)
    check("GBPUSD: 1.375 - 1 = 0.375 vs 0.25 -> +1", pair_signal(D, "GBPUSD")[0] == 1)
    check("CADCHF float path 0.125+1.25 then 1.375: 0.375 vs 0 -> +1", pair_signal(D, "CADCHF")[0] == 1)
    check("NZDUSD: a change inside the first month of the lookback counts, equal to USD -> 0", pair_signal(D, "NZDUSD")[0] == 0)
    rt2 = stub(base + [("USD", "2010-02-01", 1.0 + 0.1 + 0.1), ("EUR", "2010-02-01", 1.2)])
    check("float noise (1+0.1+0.1) vs 1.2 differ in binary", (1.0 + 0.1 + 0.1) - 1.0 != 1.2 - 1.0)
    check("float noise (1+0.1+0.1) vs 1.2 -> 0", pair_signal(deltas(rt2, m), "EURUSD")[0] == 0)
    nsc = n_score(D)
    check("n_score sums to zero", int(sum(v[0] for v in nsc.values())) == 0)
    check("n_score USD by hand", nsc["USD"][0] == sum(int(np.sign(round(D["USD"][0] - D[o][0], 6))) for o in CCYS if o != "USD"))
    # month closes
    days = np.array([S.to_day(x) for x in ("2020-01-30", "2020-01-31", "2020-02-20", "2020-03-27", "2020-04-30")])
    cl = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
    mc = month_closes(days, cl, np.array([S.mi(2020, k) for k in (1, 2, 3, 4, 5)]))
    check("month close last of month", abs(mc[0] - math.log(2.0)) < 1e-12)
    check("month close too early -> nan", math.isnan(mc[1]))
    check("month close 27 Mar within 4 days of 31", abs(mc[2] - math.log(4.0)) < 1e-12)
    check("missing month -> nan", math.isnan(mc[4]))
    # tree identities: synthetic currency values -> legs -> tree values
    rng = np.random.default_rng(1)
    n = 60
    v_true = {c: np.cumsum(rng.normal(0, 0.02, n)) for c in CCYS}
    v_true["USD"] = np.zeros(n)
    legs = {p: v_true[p[:3]] - v_true[p[3:]] for p in LEGS10}
    V = currency_values(legs)
    check("tree reproduces every currency value", all(np.allclose(V[c], v_true[c]) for c in CCYS))
    Lx = cross_logs(V)
    check("tree cross = traded leg (EURCAD, GBPCHF, GBPNZD)", all(np.allclose(Lx[PAIRS28.index(p)], legs[p]) for p in ("EURCAD", "GBPCHF", "GBPNZD")))
    check("tree covers 8 currencies through the 10 legs only", all(sym in LEGS10 for path in TREE.values() for sym, _g in path) and set(TREE) == set(CCYS))
    try:
        import t631_crosses as X
        ok = True
        for c in CCYS:
            if c == "USD":
                continue
            p0 = X.paths(c, "USD", LEGS10)[0]
            if sorted(p0) != sorted(TREE[c]):
                ok = False
        check("TREE = t631_crosses.paths(c, USD) first path", ok)
    except Exception as e:   # t631 not importable: the identity checks above stand
        print("note: t631_crosses not importable (%s)" % e)
    # forward
    L1 = np.array([[0.0, 0.01, 0.03, np.nan, 0.05]])
    F1 = forward(L1, 1)
    check("forward h=1", abs(F1[0, 0] - 1.0) < 1e-9 and abs(F1[0, 1] - 2.0) < 1e-9 and math.isnan(F1[0, 2]) and math.isnan(F1[0, 4]))
    F3 = forward(L1, 3)
    check("forward h=3 nan past end", math.isnan(F3[0, 3]) and math.isnan(F3[0, 2]) and math.isnan(F3[0, 0]) and abs(F3[0, 1] - 4.0) < 1e-9)
    # pooled stats = brute force
    s = rng.choice([-1, 0, 1], size=(5, 40)).astype("int8")
    R = rng.normal(0, 1, size=(5, 40))
    R[rng.random((5, 40)) < 0.1] = np.nan
    s[0, 0], R[0, 0] = 1, 0.0          # an exact zero return is not a hit
    ag = month_aggregates(s, R)
    pt = point(ag["sr"], ag["na"], ag["nh"], ag["nall"])
    obs = [(int(s[i, j]), R[i, j]) for i in range(5) for j in range(40) if s[i, j] != 0 and np.isfinite(R[i, j])]
    check("M brute", abs(pt["M"] - np.mean([a * b for a, b in obs])) < 1e-12)
    check("HIT brute", abs(pt["HIT"] - np.mean([a * b > 0 for a, b in obs])) < 1e-12)
    allf = [(int(s[i, j]), R[i, j]) for i in range(5) for j in range(40) if np.isfinite(R[i, j])]
    check("A brute", abs(pt["A"] - sum(a * b for a, b in allf) / len(allf)) < 1e-12)
    # bootstrap: shape, circular blocks, iid sd
    idx = block_index(10, 4, 3, 0)
    check("block index shape", idx.shape == (3, 10))
    check("block index consecutive mod n", all((idx[0, k + 1] - idx[0, k]) % 10 == 1 for k in (0, 1, 2)))
    x = rng.normal(0, 1, 400)
    bs = boot_stats(x, np.ones(400), (x > 0).astype(float), block_index(400, 1, 3000, 3))
    check("iid bootstrap sd of mean ~ 1/sqrt(n)", abs(bs["sdM"] - 1 / 20.0) < 0.008)
    check("iid bootstrap sd of hit ~ 0.5/sqrt(n)", abs(bs["sdH"] - 0.5 / 20.0) < 0.004)
    # block bootstrap widens on a persistent series (AR with phi 0.9): block 12 sd > iid sd
    e = rng.normal(0, 1, 600)
    y = np.zeros(600)
    for k in range(1, 600):
        y[k] = 0.9 * y[k - 1] + e[k]
    b12 = boot_stats(y, np.ones(600), (y > 0).astype(float), block_index(600, 12, 1500, 4))["sdM"]
    b1 = boot_stats(y, np.ones(600), (y > 0).astype(float), block_index(600, 1, 1500, 4))["sdM"]
    check("block bootstrap sees persistence", b12 > 2.0 * b1)
    # decomposition identity on synthetic values
    months = np.arange(S.mi(2010, 6), S.mi(2010, 6) + 60)
    Ds = {c: np.round(rng.normal(0, 0.3, 60), 2) for c in CCYS}
    Vs = {c: np.cumsum(rng.normal(0, 0.02, 60)) for c in CCYS}
    Vs["USD"] = np.zeros(60)
    dec = decompose(Ds, Vs, np.arange(0, 50), 3)
    check("decomposition sums to pooled M", abs(dec["M_pairs"] - dec["sum_contrib"]) < 1e-9)
    check("decomposition numeraire-free", abs(decompose(Ds, {c: v + 0.3 * np.arange(60) for c, v in Vs.items()}, np.arange(0, 50), 3)["M_pairs"] - dec["M_pairs"]) < 1e-9)
    # planted detection and quiet null on a synthetic currency world (28 crosses, persistent signal)
    nm = 150
    Dw = {}
    for c in CCYS:
        steps = np.zeros(nm)
        for k in range(0, nm, 6):
            steps[k] = rng.choice([-0.25, 0.0, 0.25])
        Dw[c] = np.round(np.convolve(steps, np.ones(6))[:nm], 6)
    nsw = n_score(Dw)
    sw = signals(Dw)
    vals = {}
    for c in CCYS:
        vals[c] = np.cumsum(rng.normal(0, 0.02, nm))
    vals["USD"] = np.zeros(nm)
    Lw = cross_logs(vals)
    R3w = forward(Lw, 3)
    cols = np.arange(0, nm - 3)
    idxw = block_index(len(cols), BLOCK, 1000, 5)
    q, _ = judge_half(sw, R3w, cols, idxw)
    check("null world |t(HIT)| < 3", abs(q["tH"]) < 3.0)
    drift = {}
    for c in CCYS:
        v = np.zeros(nm)
        eps = rng.normal(0, 0.02, nm)
        for k in range(1, nm):
            v[k] = v[k - 1] + 0.004 * nsw[c][k - 1] / 7.0 + eps[k]   # the drift decided at month end k-1 shows in (k-1, k]
        drift[c] = v
    qd, _ = judge_half(sw, forward(cross_logs(drift), 3), cols, idxw)
    check("planted world t(HIT) > 2 and t(M) > 2", qd["tH"] > 2 and qd["tM"] > 2)
    Rp = plant(sw[:, cols], R3w[:, cols], 3, 1.0)
    agp = month_aggregates(sw[:, cols], Rp)
    ag0 = month_aggregates(sw[:, cols], R3w[:, cols])
    check("plant adds delta to M exactly", abs(point(agp["sr"], agp["na"], agp["nh"], agp["nall"])["M"] - point(ag0["sr"], ag0["na"], ag0["nh"], ag0["nall"])["M"] - 1.0) < 1e-9)
    # controls keep the per-cross multiset of s; shift keeps the cross-section
    pr = perm_within(sw, np.random.default_rng(9))
    check("perm keeps per-cross counts", all(sorted(pr[k]) == sorted(sw[k]) for k in range(sw.shape[0])))
    sh = shift_all(sw, np.random.default_rng(9))
    check("shift keeps the month column intact", any(np.array_equal(sh[:, 0], sw[:, j]) for j in range(sw.shape[1])))
    cr = control_run(sw[:, cols], R3w[:, cols], idxw, "perm", 60, 3)
    check("random-sign control on a null world: share t(HIT) > 2 below 0.2", cr["share_tH_gt2"] < 0.2)
    # scoring both ways on a stub
    def stub_res(tH12, tH3, M12, M3, flat):
        mk = lambda tH, M: {"HIT": 0.5 + 0.01 * tH, "tH": tH, "M": M, "tM": tH}
        return {"primary": {"H12": {"h3": mk(tH12, M12)}, "H3": {"h3": mk(tH3, M3)}}, "flat": {"share_s0": flat, "n": 100, "share_both0": flat}}
    sc, g = score(stub_res(2.5, 0.3, 0.4, 0.2, 0.6))
    check("score D1 hit / D2 miss / D3 hit / D5 hit / gate open", [r[1] for r in sc] == ["СБЫЛОСЬ", "ПРОМАХ", "СБЫЛОСЬ", "НЕ ОЦЕНЕНО", "СБЫЛОСЬ"] and g)
    sc, g = score(stub_res(1.0, -3.0, 1.2, 0.2, 0.4))
    check("score D1 miss / D2 miss / D3 miss / D4 not run / D5 miss / gate shut", [r[1] for r in sc] == ["ПРОМАХ", "ПРОМАХ", "ПРОМАХ", "НЕ ПРОВЕРЯЛОСЬ", "ПРОМАХ"] and not g)
    # definition stamp
    check("definition is ASCII", all(ord(ch) < 128 for ch in DEFINITION))
    check("sha1 stable", def_sha() == def_sha(DEFINITION) and def_sha("x") != def_sha())
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "d.json")
        r1 = fix_definition(p, stamp="2026-11-03 00:00")
        r2 = fix_definition(p, stamp="later")
        check("fix_definition idempotent", r1["stamp"] == r2["stamp"] == "2026-11-03 00:00")
        with io.open(p, "w", encoding="utf-8") as f:
            json.dump({"sha1": "zzz", "text": "other"}, f)
        try:
            fix_definition(p)
            check("fix_definition refuses a different stamp", False)
        except SystemExit:
            check("fix_definition refuses a different stamp", True)
        try:
            check_definition(p)
            check("check_definition refuses a changed text", False)
        except SystemExit:
            check("check_definition refuses a changed text", True)
    print("t650 self-test: %d ok, %d failed" % (n_ok[0], len(fails)))
    return 1 if fails else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--fix-definition", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--no-write", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.fix_definition:
        rec = fix_definition()
        print("definition stamped %s sha1 %s -> %s" % (rec["stamp"], rec["sha1"], os.path.relpath(DEF_JSON, ROOT)))
        return 0
    if a.report:
        text, _res = run(write=not a.no_write)
        print(text)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
