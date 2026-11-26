# -*- coding: utf-8 -*-
"""T-658: THE GRID AS AN INSURANCE SELLER - premium, claims, loss ratio, reserve, and whether the loss ratio can be priced in advance.

WHY (operator, 04.11.2026 20:51). A grid sells insurance against a continued move: frequent small takes are the premium, a rare deep basket is
the claim (FINDINGS T-632.2: on a driftless walk the premium equals the expected claim). Predictions I1-I4 are in docs/tasks.yaml T-658
predict_1104 (written before any number; not changed here).

ZERO ENGINE, EXISTING DOCUMENTS. early 2010-05-20..2014-12-01 and mid 2015-01-20..2022-05-01: logs/t614_farm_pool/t629/<SYM>_noop_<window>.farm.json.gz
(driver per_side, read as scripts/t653_toy_fidelity.real_doc reads them); ours 2022-06-01..2026-07-15: the T215 robo champion control cards
(scripts/t508_floor_levers.load_card_docs). Money path = scripts/t629_side_burden.window_leg / row (t508 measure: liquidation income, piggy
floor = t354_short_ladder.piggy_capital on t268_mutual_aid.withdrawal_machine mode tp). Prices for the ex-ante signs: the hourly rate files of
scripts/t577_sieve.scan_rates (Dukascopy history to 2022-05, the widest Robo file after), policy rates docs/data/cb_policy_rates.csv
(t577_sieve.load_rates / rate_at).

DEFINITIONS (fixed before the money numbers; the census of close reasons was read first - every closed basket of the 7 legs closes at its take,
a LOSING closed basket is a take that swap ate - and the second concentration denominator was added because of it):
  BASKET      a cycle of the document: closed inside [a, b) by its close hour (t508 _close_ep) -> value = its booked profit (swap and commission
              included); open at b (opened before b, not closed before b) -> value = the END MARK = its side's floating at the last curve hour
              before b (the t508 terminal; swap NOT included - the curve has none). One basket per side, so the side's mark is the basket's.
  PREMIUM     sum of values of closed baskets with value > 0.
  CLAIMS      minus the sum of losing closed baskets + minus the end mark of open baskets whose mark is negative.
              (A positive end mark is neither: printed as 'unearned'. Identity: premium - claims + unearned = t508 liquidation income, checked.)
  LOSS RATIO  claims / premium, per leg x era x side, per leg x era (both sides), per era pooled over 7 legs (sum / sum), the 7-leg portfolio.
  CONC        C5all = share of the claims carried by the top ceil(5% of ALL baskets of the cell) baskets ranked by loss (the policies);
              C5cl  = the same over the top ceil(5% of the CLAIM baskets) (value < 0); top1 = the largest single claim's share.
  RESERVE     the piggy floor of the cell (that side alone for a side row) per unit premium per year = floor / (premium / years).
  SWAP SENS.  LRsw: the open baskets' end mark plus their accrued swap and commission, estimated as (record profit - curve floating) at the run
              end, pro rata in time to b (the run documents end 12-19 days after b). An estimate, printed beside, never instead.
EX-ANTE SIGNS (known before the era starts, s = era start, prior window [s - 365 d, s)):
  vol12       annualized std of daily log returns of the leg's daily closes (t577_sieve.daily_closes, >= 12 hourly bars a day), >= 120 days required;
  drift12     log(last close before s / first close in the window), side-signed (buy: +, sell: -);
  carry       policy differential base - quote at s (percent), side-signed;
  side        buy 1, sell 0;
  prior LR    the leg-side's loss ratio on the other era (persistence).
  EURCAD early: own hourly files end 2009-06-01, the prior window is filled with the synthetic EURUSD x USDCAD daily closes; AUDCAD early has no
  AUD source in the prior window (files 2008-01..2008-11, then 2010-05) - missing, the AUDCAD early rows leave the sign tests (DEBT T-658).
  Per basket at birth: hv24 = std of the 24 hourly log returns of the bars completed before the birth hour (the 25 closes within 72 h);
  dist200 = side-signed (price at birth / mean of the last 200 daily closes before the birth day - 1); a basket without the history is left out.
THE PRICING TEST (CLAUDE.md ranking rule, scripts/rank_signal.py):
  per leg-side sign: candidates = the 14 leg-sides (7 x 2) present in both eras. Selection era X: orient = sign of spearman(sign_X, LR_X);
    judging era Y: rank_signal.signal(percentile ranks of orient x sign_Y, percentile ranks of LR_Y). Persistence: signal(LR_X, LR_Y).
    Six ordered era pairs (early->mid, mid->early, early->ours, ours->early, mid->ours, ours->mid); a sign PREDICTS when the forward
    transfers early->mid AND mid->ours both show rho > 0.4 (I3); 'allowed' is rank_signal's own gate (rho > 0.4 and drift/spread < 1).
  per leg (7 candidates, sides pooled): vol12, |carry|, |drift12|, the same protocol.
  per basket at birth: candidates = (leg, side, quintile of the sign within the cell); metric = the bin's loss ratio / the cell's loss ratio
    (cells without claims leave); signal(metric_X, metric_Y) over the six era pairs. The quintile edges are the cell's own (a property of
    the leg's own tape inside the era - stated, not hidden).
SCORING. I1: pooled LR over the 21 leg-eras in [0.8, 1.2]. I2: pooled LR ours < 0.8 AND mid > 1.0 AND the per-leg word (leg_or_law) on
  LR_ours - LR_mid is a law (either form). I3: no sign predicts (above). I4: C5all > 0.70 on more than half of the leg-eras with claims.

    python -X utf8 scripts/t658_loss_ratio.py --mini                          # the judged mini-run: 2 legs, all eras, all sections
    python -X utf8 scripts/t658_loss_ratio.py --report --write docs/reports/T658_loss_ratio.txt
    python -X utf8 scripts/t658_loss_ratio.py --self-test

table:ok - the tables are an insurance ledger of control documents (no lever, no arm against a baseline); every row carries its baskets (trades).
leg:ok - every number is printed per leg x era x side first; pooled numbers are labelled reference; leg_or_law is called on the era differences.
money:ok - no second money rule: the floor is t629_side_burden.row (t508 measure -> t354 piggy_capital -> t268 withdrawal_machine mode tp).
rank:ok - nothing is selected; every ranking is measured with scripts/rank_signal.py in both directions of every era split.
"""
from __future__ import annotations

import os

for _v in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS", "NUMBA_NUM_THREADS"):
    os.environ.setdefault(_v, "1")

import argparse  # noqa: E402
import gzip  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402

import numpy as np  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

LIVE = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
ERAS = ("early", "mid", "ours")
WINDOWS = {"early": ("2010-05-20", "2014-12-01"), "mid": ("2015-01-20", "2022-05-01"), "ours": ("2022-06-01", "2026-07-15")}
SIDES = ("long", "short")
SD = {"long": "buy", "short": "sell"}
DIR = {"long": 1, "short": -1}
DOCS = os.path.join(ROOT, "logs", "t614_farm_pool", "t629")
RATES_CSV = os.path.join(ROOT, "docs", "data", "cb_policy_rates.csv")
YEAR = 365.25 * 86400.0
TOP = 0.05
PRIOR_DAYS = 365
MIN_PRIOR_DAYS = 120
SYNTH = {"EURCAD": ("EURUSD", "USDCAD")}           # daily closes of a cross rebuilt where its own files have a hole
PAIRS = (("early", "mid"), ("mid", "early"), ("early", "ours"), ("ours", "early"), ("mid", "ours"), ("ours", "mid"))
FORWARD = (("early", "mid"), ("mid", "ours"))
MATERIAL = 0.20                                    # a leg's loss-ratio difference of 0.20 or more is large (leg_or_law threshold, named here)
NQ = 5
I3_SIGNS = ("vol12", "drift12", "carry")             # the signs the prediction I3 names (volatility level, carry sign, prior-year drift)
ENDS_MONTHS = (0, 3, 6, 12)                        # sensitivity: the ledger at earlier window ends (b minus these months)


def now_stamp() -> str:
    try:
        s = subprocess.run(["date", "+%Y-%m-%d %H:%M"], capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:                                                    # noqa: BLE001
        s = ""
    return s or time.strftime("%Y-%m-%d %H:%M (python clock)")


# ----------------------------------------------------------------------------- documents
def era_doc(sym: str, era: str, cards: dict | None = None) -> dict | None:
    if era in ("early", "mid"):
        a, b = WINDOWS[era]
        p = os.path.join(DOCS, "%s_noop_%s_%s.farm.json.gz" % (sym, a, b))
        if not os.path.exists(p):
            return None
        with gzip.open(p, "rt", encoding="utf-8") as f:
            d = json.load(f)
        d["window"] = [a, b]
        d["_path"] = p
        return d
    return (cards or {}).get(sym)


def load_docs(symbols=LIVE, log=print) -> dict:
    import t508_floor_levers as F
    cards = {d["symbol"]: d for d in F.load_card_docs(set(symbols))}
    out = {}
    for sym in symbols:
        out[sym] = {}
        for era in ERAS:
            d = era_doc(sym, era, cards)
            if d is not None:
                out[sym][era] = d
        log("[t658] %s: eras %s" % (sym, ",".join(e for e in ERAS if e in out[sym])))
    return out


def _years(doc: dict) -> float:
    import t629_side_burden as B
    return (B._ep(doc["window"][1]) - B._ep(doc["window"][0])) / YEAR


def baskets(doc: dict) -> dict:
    """{side: [basket]} of the window [a, b) by the DEFINITIONS; plus 'flags'. A basket: open (epoch), value, kind (closed / open),
    levels, swap_est (open baskets only: the accrued swap + commission at b, estimated)."""
    import t508_floor_levers as F
    import t629_side_burden as B
    a, b = B._ep(doc["window"][0]), B._ep(doc["window"][1])
    out = {s: [] for s in SIDES}
    flags = {"opened_before_a": 0, "open_mark_without_basket": 0, "two_open_one_side": 0, "closed_after_b_no_swap": 0}
    open_at_b = {s: [] for s in SIDES}
    for c in doc.get("cycles_raw") or []:
        s = "long" if c.get("direction") == 1 else "short"
        o = F._close_ep(c["open_time"]) if c.get("open_time") else None
        ce = F._close_ep(c["close_time"]) if (c.get("closed") and c.get("close_time")) else None
        if ce is not None and c.get("profit") is not None and a <= ce < b:
            if o is not None and o < a:
                flags["opened_before_a"] += 1
            out[s].append({"open": o, "value": float(c["profit"]), "kind": "closed", "levels": int(c.get("levels") or 0), "swap_est": 0.0})
        elif o is not None and o < b and (ce is None or ce >= b):
            if o < a:
                flags["opened_before_a"] += 1
            open_at_b[s].append(c)
    side_curve = {}
    for s in SIDES:
        leg = B.window_leg(doc, (s,))
        mark = leg["hours"][-1][1] if leg["hours"] else 0.0
        full = F._leg(doc, keep=(s,))
        end_fl = full["hours"][-1][1] if full["hours"] else 0.0
        end_ep = full["hours"][-1][0] if full["hours"] else b
        side_curve[s] = (mark, end_fl, end_ep)
        ob = open_at_b[s]
        if not ob:
            if abs(mark) > 1e-9:
                flags["open_mark_without_basket"] += 1
                out[s].append({"open": None, "value": mark, "kind": "open", "levels": 0, "swap_est": 0.0})
            continue
        if len(ob) > 1:
            flags["two_open_one_side"] += 1
        for c in ob:
            o = F._close_ep(c["open_time"])
            swap = 0.0
            if not c.get("closed") and c.get("profit") is not None and end_ep > o:
                swap = (float(c["profit"]) - end_fl) * max(0.0, min(1.0, (b - o) / float(end_ep - o)))
            elif c.get("closed"):
                flags["closed_after_b_no_swap"] += 1
            out[s].append({"open": o, "value": mark / len(ob), "kind": "open", "levels": int(c.get("levels") or 0), "swap_est": swap / 1.0})
    out["flags"] = flags
    return out


def book(bs: list, swap: bool = False) -> dict:
    """The insurance ledger of a list of baskets (DEFINITIONS)."""
    vals = [(x["value"] + (x["swap_est"] if (swap and x["kind"] == "open") else 0.0), x["kind"]) for x in bs]
    prem = sum(v for v, k in vals if k == "closed" and v > 0)
    cl_closed = -sum(v for v, k in vals if k == "closed" and v < 0)
    cl_open = -sum(v for v, k in vals if k == "open" and v < 0)
    unearned = sum(v for v, k in vals if k == "open" and v > 0)
    claims = cl_closed + cl_open
    losses = sorted((-v for v, _k in vals if v < 0), reverse=True)
    n = len(vals)
    return {"n": n, "n_closed": sum(1 for _v, k in vals if k == "closed"), "n_claims": len(losses), "premium": prem,
            "claims_closed": cl_closed, "claims_open": cl_open, "claims": claims, "unearned": unearned,
            "lr": (claims / prem) if prem > 0 else None,
            "c5all": concentration(losses, n), "c5cl": concentration(losses, len(losses)),
            "top1": (losses[0] / claims) if claims > 0 else None}


def concentration(losses_desc: list, n_base: int, share: float = TOP) -> float | None:
    """Share of the total of `losses_desc` (sorted descending) in the top ceil(share x n_base) of them."""
    tot = sum(losses_desc)
    if tot <= 0 or n_base <= 0:
        return None
    k = int(math.ceil(share * n_base - 1e-9))
    return sum(losses_desc[:k]) / tot


def cell(doc: dict) -> dict:
    """Per side and both: ledger, swap-sensitive LR, floor, reserve per unit premium per year, income check."""
    import t629_side_burden as B
    years = _years(doc)
    bsk = baskets(doc)
    out = {"years": years, "flags": bsk["flags"], "window": doc["window"]}
    for key, keep in (("long", ("long",)), ("short", ("short",)), ("both", SIDES)):
        bs = [x for s in keep for x in bsk[s]]
        L = book(bs)
        L["lr_swap"] = book(bs, swap=True)["lr"]
        r = B.row(B.window_leg(doc, keep), years)
        L["floor"], L["income"], L["trades"] = r["floor"], r["income"], r["trades"]
        L["reserve"] = (r["floor"] / (L["premium"] / years)) if L["premium"] > 0 else None
        L["identity_gap"] = (L["premium"] - L["claims"] + L["unearned"]) - r["income"]
        L["baskets"] = bs
        out[key] = L
    return out


def portfolio(docs_era: dict) -> dict:
    import t629_side_burden as B
    syms = sorted(docs_era)
    years = max(_years(docs_era[s]) for s in syms)
    jl = B.joint([B.window_leg(docs_era[s]) for s in syms])
    r = B.row(jl, years)
    return {"legs": syms, "years": years, "floor": r["floor"], "income": r["income"], "trades": r["trades"]}


# ----------------------------------------------------------------------------- prices
class Prices:
    """Hourly closes (combined Dukascopy history + Robo after) and daily closes of a symbol; lazily loaded, cached."""

    def __init__(self):
        self._h, self._d = {}, {}
        self._idx = None

    def _index(self):
        if self._idx is None:
            import t577_sieve as S
            self._idx = (S.scan_rates(S.DUKA), S.scan_rates(S.ROBO))
        return self._idx

    def hourly(self, sym: str):
        if sym not in self._h:
            import t576_regime_profile as ET
            duka, robo = self._index()
            old = [ET.read_rates(p) for _d0, d1, p in duka.get(sym, []) if d1 <= "2022-06-30"]
            hs, cs = [], []
            last = None
            if old:
                bo = ET.merge_bars(old) if len(old) > 1 else old[0]
                hs.append(np.asarray(bo.h, dtype="int64"))
                cs.append(np.asarray(bo.c, dtype="float64"))
                last = int(bo.h[-1]) if len(bo.h) else None
            rf = sorted(robo.get(sym, []), key=lambda f: (np.datetime64(f[1]) - np.datetime64(f[0])).astype(int))
            if rf:
                br = ET.read_rates(rf[-1][2])
                k = np.asarray(br.h, dtype="int64") > (last if last is not None else -1)
                hs.append(np.asarray(br.h, dtype="int64")[k])
                cs.append(np.asarray(br.c, dtype="float64")[k])
            self._h[sym] = (np.concatenate(hs), np.concatenate(cs)) if hs else (np.zeros(0, "int64"), np.zeros(0))
        return self._h[sym]

    def daily(self, sym: str):
        """(days, closes, synthetic mask): own days, plus synthetic cross days (SYNTH) on the days the own series lacks."""
        if sym not in self._d:
            import t577_sieve as S
            h, c = self.hourly(sym)
            d, cl = S.daily_closes(h, c)
            syn = np.zeros(len(d), dtype=bool)
            if sym in SYNTH:
                (d1, c1), (d2, c2) = (S.daily_closes(*self.hourly(x)) for x in SYNTH[sym])
                common, i1, i2 = np.intersect1d(d1, d2, return_indices=True)
                miss = ~np.isin(common, d)
                if miss.any():
                    d = np.concatenate((d, common[miss]))
                    cl = np.concatenate((cl, (c1[i1] * c2[i2])[miss]))
                    syn = np.concatenate((syn, np.ones(int(miss.sum()), dtype=bool)))
                    o = np.argsort(d, kind="stable")
                    d, cl, syn = d[o], cl[o], syn[o]
            self._d[sym] = (d, cl, syn)
        return self._d[sym]


def prior_stats(days, closes, syn, start_day: int, span: int = PRIOR_DAYS, min_days: int = MIN_PRIOR_DAYS) -> dict:
    """vol12 (annualized std of daily log returns) and drift12 (log change) over days in [start - span, start)."""
    days, closes = np.asarray(days), np.asarray(closes, dtype="float64")
    k = (days >= start_day - span) & (days < start_day)
    n = int(k.sum())
    out = {"n_days": n, "synthetic_days": int(np.asarray(syn)[k].sum()) if len(syn) else 0, "vol12": None, "drift12": None}
    if n < min_days:
        return out
    c = closes[k]
    r = np.diff(np.log(c))
    out["vol12"] = float(np.std(r, ddof=1) * math.sqrt(252.0))
    out["drift12"] = float(math.log(c[-1] / c[0]))
    return out


def carry_at(rates: dict, sym: str, day: int) -> float:
    import t577_sieve as S
    return float(S.rate_at(rates, sym[:3], [day])[0] - S.rate_at(rates, sym[3:], [day])[0])


def birth_features(hourly, daily, opens: list, dirs: list) -> tuple:
    """(hv24, dist200) per basket birth (epoch seconds) - None where the history is missing."""
    h, c = hourly
    d, dc, _syn = daily
    lc = np.log(c) if len(c) else c
    csd = np.concatenate(([0.0], np.cumsum(dc)))
    hv, ds = [], []
    for o, sgn in zip(opens, dirs):
        if o is None:
            hv.append(None)
            ds.append(None)
            continue
        bh = int(o // 3600)
        i = int(np.searchsorted(h, bh, side="left")) - 1          # the last bar completed before the birth hour
        if i >= 24 and h[i] - h[i - 24] <= 72:
            hv.append(float(np.std(np.diff(lc[i - 24:i + 1]), ddof=1)))
        else:
            hv.append(None)
        j = int(np.searchsorted(d, int(o // 86400), side="left")) - 1
        if i >= 0 and j >= 199 and d[j] - d[j - 199] <= 400:
            sma = (csd[j + 1] - csd[j - 199]) / 200.0
            ds.append(float(sgn * (c[i] / sma - 1.0)))
        else:
            ds.append(None)
    return hv, ds


# ----------------------------------------------------------------------------- ranking
def pct(v: list) -> list:
    import rank_signal as R
    n = len(v)
    r = R._rank(v)
    return [x / (n - 1) if n > 1 else 0.5 for x in r]


def oriented(sx: dict, lx: dict, sy: dict, ly: dict, name: str = "") -> dict:
    """The sign learned on era X (orientation of spearman(sign, LR)), applied on era Y: rank_signal on percentile ranks."""
    import rank_signal as R
    kx = [k for k in sx if sx[k] is not None and lx.get(k) is not None]
    ky = [k for k in sy if sy[k] is not None and ly.get(k) is not None]
    rho_x = R.spearman([sx[k] for k in kx], [lx[k] for k in kx]) if len(kx) >= 3 else 0.0
    orient = 1.0 if rho_x >= 0 else -1.0
    a = pct([orient * sy[k] for k in ky])
    b = pct([ly[k] for k in ky])
    sig = R.signal(a, b, name)
    sig.update({"rho_x": round(rho_x, 3), "orient": orient, "n_x": len(kx)})
    return sig


def persistence(lx: dict, ly: dict, name: str = "") -> dict:
    import rank_signal as R
    k = [k for k in lx if lx[k] is not None and ly.get(k) is not None]
    return R.signal([lx[x] for x in k], [ly[x] for x in k], name)


def quintile_metric(bs: list, feat: list, nq: int = NQ) -> dict | None:
    """{q: bin LR / cell LR} over the baskets with the feature; None if the cell has no claims or premium."""
    pairs = [(f, x) for f, x in zip(feat, bs) if f is not None]
    if len(pairs) < 5 * nq:
        return None
    cellb = book([x for _f, x in pairs])
    if not cellb["lr"]:
        return None
    fs = np.array([f for f, _x in pairs])
    edges = np.quantile(fs, [i / nq for i in range(1, nq)])
    q = np.searchsorted(edges, fs, side="right")
    out = {}
    for i in range(nq):
        bb = book([x for (f, x), qq in zip(pairs, q) if qq == i])
        out[i] = (bb["lr"] / cellb["lr"]) if bb["lr"] is not None else None
    return out


# ----------------------------------------------------------------------------- the study
def study(docs: dict, log=print, prices: Prices | None = None) -> dict:
    import leg_or_law as LL
    import rank_signal as R
    import t577_sieve as S
    prices = prices or Prices()
    rates = S.load_rates(RATES_CSV)
    RES = {"cells": {}, "port": {}, "signs": {}, "births": {}}
    for sym, eras in docs.items():
        for era, doc in eras.items():
            t0 = time.time()
            RES["cells"][(sym, era)] = cell(doc)
            C = RES["cells"][(sym, era)]
            log("[t658] %s %s: premium %.0f claims %.0f LR %s floor %.0f (%.1f s)" % (
                sym, era, C["both"]["premium"], C["both"]["claims"], _f(C["both"]["lr"], 3), C["both"]["floor"], time.time() - t0))
    for era in ERAS:
        de = {s: docs[s][era] for s in docs if era in docs[s]}
        if len(de) >= 2:
            P = portfolio(de)
            P["premium"] = sum(RES["cells"][(s, era)]["both"]["premium"] for s in de)
            P["claims"] = sum(RES["cells"][(s, era)]["both"]["claims"] for s in de)
            P["lr"] = P["claims"] / P["premium"] if P["premium"] > 0 else None
            P["reserve"] = P["floor"] / (P["premium"] / P["years"]) if P["premium"] > 0 else None
            RES["port"][era] = P
            log("[t658] portfolio %s: LR %s floor %.0f" % (era, _f(P["lr"], 3), P["floor"]))
    # ex-ante signs per leg-era
    for sym in docs:
        for era in docs[sym]:
            st = S.to_day(WINDOWS[era][0])
            d, c, syn = prices.daily(sym)
            ps = prior_stats(d, c, syn, st)
            car = carry_at(rates, sym, st)
            RES["signs"][(sym, era)] = dict(ps, carry=car)
    # per-basket birth features
    for (sym, era), C in RES["cells"].items():
        hourly, daily = prices.hourly(sym), prices.daily(sym)
        for s in SIDES:
            bs = C[s]["baskets"]
            hv, ds = birth_features(hourly, daily, [x["open"] for x in bs], [DIR[s]] * len(bs))
            RES["births"][(sym, era, s)] = {"hv24": hv, "dist200": ds}
    RES["ends"] = {}
    for sym, eras in docs.items():
        for era, doc in eras.items():
            for m in ENDS_MONTHS:
                RES["ends"][(sym, era, m)] = book([x for k, v in baskets(_shift_end(doc, m)).items() if k in SIDES for x in v])
    RES["tests"] = tests(RES)
    # the per-leg word on the era differences of the leg loss ratio
    RES["words"] = []
    for X, Y in (("early", "mid"), ("mid", "ours"), ("early", "ours")):
        eff = {}
        for sym in docs:
            lx, ly = _lr(RES, sym, X, "both"), _lr(RES, sym, Y, "both")
            if lx is not None and ly is not None:
                eff[sym] = ly - lx
        if eff:
            RES["words"].append(LL.judge(eff, material=MATERIAL, name="LR %s - LR %s" % (Y, X)))
    _ = R
    return RES


def _shift_end(doc: dict, months: int) -> dict:
    """The document with its window end moved `months` x 30.4375 days earlier (the ledger sensitivity to where the window ends)."""
    if not months:
        return doc
    import datetime as dt
    b = dt.date.fromisoformat(doc["window"][1]) - dt.timedelta(days=int(round(months * 30.4375)))
    return dict(doc, window=[doc["window"][0], b.isoformat()])


def _lr(RES, sym, era, key):
    C = RES["cells"].get((sym, era))
    return C[key]["lr"] if C else None


def side_sign(RES, sym, era, side, name):
    sg = RES["signs"].get((sym, era)) or {}
    if name == "vol12":
        return sg.get("vol12")
    if name == "drift12":
        return None if sg.get("drift12") is None else DIR[side] * sg["drift12"]
    if name == "carry":
        return None if sg.get("carry") is None else DIR[side] * sg["carry"]
    if name == "side":
        return 1.0 if side == "long" else 0.0
    raise KeyError(name)


def tests(RES: dict) -> dict:
    syms = sorted({k[0] for k in RES["cells"]})
    T = {"side": [], "leg": [], "birth": [], "per_era": []}
    for name in ("vol12", "drift12", "carry", "side", "prior LR"):
        for X, Y in PAIRS:
            if name == "prior LR":
                lx = {(s, d): _lr(RES, s, X, d) for s in syms for d in SIDES}
                ly = {(s, d): _lr(RES, s, Y, d) for s in syms for d in SIDES}
                r = persistence(lx, ly, "%s %s->%s" % (name, X, Y))
                r.update({"rho_x": None, "orient": None})
            else:
                sx = {(s, d): side_sign(RES, s, X, d, name) for s in syms for d in SIDES}
                sy = {(s, d): side_sign(RES, s, Y, d, name) for s in syms for d in SIDES}
                lx = {(s, d): _lr(RES, s, X, d) for s in syms for d in SIDES}
                ly = {(s, d): _lr(RES, s, Y, d) for s in syms for d in SIDES}
                r = oriented(sx, lx, sy, ly, "%s %s->%s" % (name, X, Y))
            r.update({"sign": name, "X": X, "Y": Y})
            T["side"].append(r)
    import rank_signal as R
    for name in ("vol12", "drift12", "carry"):
        for era in ERAS:
            ks = [(s, d) for s in syms for d in SIDES if side_sign(RES, s, era, d, name) is not None and _lr(RES, s, era, d) is not None]
            T["per_era"].append({"sign": name, "era": era, "n": len(ks),
                                 "rho": R.spearman([side_sign(RES, s, era, d, name) for s, d in ks], [_lr(RES, s, era, d) for s, d in ks]) if len(ks) >= 3 else None})

    def legsign(sym, era, name):
        sg = RES["signs"].get((sym, era)) or {}
        v = sg.get({"vol12": "vol12", "|drift12|": "drift12", "|carry|": "carry"}[name])
        return None if v is None else (v if name == "vol12" else abs(v))
    for name in ("vol12", "|drift12|", "|carry|", "prior LR"):
        for X, Y in PAIRS:
            lx = {s: _lr(RES, s, X, "both") for s in syms}
            ly = {s: _lr(RES, s, Y, "both") for s in syms}
            if name == "prior LR":
                r = persistence(lx, ly, "%s %s->%s" % (name, X, Y))
                r.update({"rho_x": None, "orient": None})
            else:
                r = oriented({s: legsign(s, X, name) for s in syms}, lx, {s: legsign(s, Y, name) for s in syms}, ly, "%s %s->%s" % (name, X, Y))
            r.update({"sign": name, "X": X, "Y": Y})
            T["leg"].append(r)
    # per basket at birth
    QM = {}
    for (sym, era, s), F in RES["births"].items():
        bs = RES["cells"][(sym, era)][s]["baskets"]
        for name in ("hv24", "dist200"):
            QM[(name, sym, era, s)] = quintile_metric(bs, F[name])
    T["qm"] = QM
    for name in ("hv24", "dist200"):
        for X, Y in PAIRS:
            ax, by = [], []
            for sym in syms:
                for s in SIDES:
                    mx, my = QM.get((name, sym, X, s)), QM.get((name, sym, Y, s))
                    if not mx or not my:
                        continue
                    for q in range(NQ):
                        if mx.get(q) is not None and my.get(q) is not None:
                            ax.append(mx[q])
                            by.append(my[q])
            r = R.signal(ax, by, "%s %s->%s" % (name, X, Y))
            r.update({"sign": name, "X": X, "Y": Y})
            T["birth"].append(r)
    return T


# ----------------------------------------------------------------------------- scoring
def pooled(RES: dict, era: str | None = None) -> float | None:
    cs = [C["both"] for (s, e), C in RES["cells"].items() if era is None or e == era]
    p = sum(c["premium"] for c in cs)
    return (sum(c["claims"] for c in cs) / p) if p > 0 else None


def score(RES: dict) -> list:
    out = []
    p = pooled(RES)
    ok = p is not None and 0.8 <= p <= 1.2
    out.append(("I1", "СБЫЛОСЬ" if ok else "ПРОМАХ", "pooled LR over %d leg-eras = %s, band 0.8-1.2" % (len(RES["cells"]), _f(p, 3))))
    po, pm = pooled(RES, "ours"), pooled(RES, "mid")
    w = [x for x in RES.get("words", []) if x["name"] == "LR ours - LR mid"]
    word = w[0]["verdict"] if w else "-"
    a, b, c = (po is not None and po < 0.8), (pm is not None and pm > 1.0), word.startswith("ЗАКОН")
    out.append(("I2", "СБЫЛОСЬ" if (a and b and c) else "ПРОМАХ",
                "pooled LR ours %s (< 0.8: %s), mid %s (> 1.0: %s), per-leg word on LR ours - LR mid: %s" % (
                    _f(po, 3), "yes" if a else "no", _f(pm, 3), "yes" if b else "no", word)))
    T = RES["tests"]

    def predicts(name):
        rows = {(r["X"], r["Y"]): r for r in T["side"] if r["sign"] == name}
        fw = [rows.get(xy) for xy in FORWARD]
        return all(r is not None and r.get("rho") is not None and r["rho"] > 0.4 for r in fw)
    preds = [n for n in I3_SIGNS if predicts(n)]
    other = [n for n in ("side", "prior LR") if predicts(n)]
    out.append(("I3", "СБЫЛОСЬ" if not preds else "ПРОМАХ",
                "the signs named in I3 (vol12, carry, drift12) with rho > 0.4 on both forward transfers (early->mid, mid->ours) over the leg-sides: %s;"
                " outside I3 (not named by it): %s" % (", ".join(preds) or "none", ", ".join(other) or "none")))
    cells = [(k, C["both"]["c5all"]) for k, C in RES["cells"].items() if C["both"]["c5all"] is not None]
    n70 = sum(1 for _k, v in cells if v > 0.70)
    out.append(("I4", "СБЫЛОСЬ" if cells and n70 * 2 > len(cells) else "ПРОМАХ",
                "C5all > 0.70 on %d of %d leg-eras with claims" % (n70, len(cells))))
    return out


# ----------------------------------------------------------------------------- report
def _f(x, nd=0):
    return "-" if x is None else ("%.*f" % (nd, x))


def render(RES: dict, stamp: str, argv: str) -> str:
    o = io.StringIO()
    A = lambda *a: print(*a, file=o)                                    # noqa: E731
    A("ПРОИСХОЖДЕНИЕ: scripts/t658_loss_ratio.py %s, %s (by date); documents logs/t614_farm_pool/t629/<SYM>_noop_<window>.farm.json.gz (early, mid)" % (argv, stamp))
    A("  and the T215 robo control cards (ours) through scripts/t508_floor_levers.load_card_docs; money scripts/t629_side_burden.window_leg / row (t508")
    A("  measure, piggy floor t354_short_ladder.piggy_capital on t268_mutual_aid.withdrawal_machine mode tp); prices t577_sieve.scan_rates (Dukascopy")
    A("  H1 to 2022-05, Robo after), rates docs/data/cb_policy_rates.csv; scripts/rank_signal.py, scripts/leg_or_law.py. Nothing edited, no engine.")
    A("T-658: THE GRID AS AN INSURANCE SELLER - premium, claims, loss ratio, reserve; can the loss ratio be priced in advance?")
    A("  eras: early 2010-05-20..2014-12-01, mid 2015-01-20..2022-05-01 (T-629 farm noop controls), ours 2022-06-01..2026-07-15 (T215 controls).")
    A("")
    A("0. DEFINITIONS (fixed before the money numbers; see the script docstring for the full text)")
    A("  premium = sum of closed baskets with profit > 0; claims = losing closed baskets + negative END MARKS of baskets open at the window end")
    A("  (mark = the side's curve floating at the last hour before the end, no swap); LR = claims / premium. C5all / C5cl = share of claims in the")
    A("  top 5 percent of ALL baskets / of CLAIM baskets by loss; top1 = the largest claim's share. reserve = piggy floor / (premium per year).")
    A("  LRsw = LR with the open baskets' accrued swap + commission (estimated, pro rata to the window end) added to their marks.")
    A("  Every closed basket of the 7 legs closes at its take (close_reason tp); a losing closed basket is a take that swap ate.")
    A("")
    A("1. THE LEDGER: leg x era x side (money in the document's account currency, USD; baskets = trades)")
    A("%-7s %-5s %-4s %7s %10s %9s %9s %7s %7s %6s %6s %5s %9s %8s %7s" % (
        "leg", "era", "side", "baskets", "premium", "cl.closed", "cl.open", "LR", "LRsw", "C5all", "C5cl", "top1", "floor", "res/prem", "idgap"))
    for sym in LIVE:
        for era in ERAS:
            C = RES["cells"].get((sym, era))
            if not C:
                continue
            for key in ("long", "short", "both"):
                L = C[key]
                A("%-7s %-5s %-4s %7d %10.0f %9.0f %9.0f %7s %7s %6s %6s %5s %9.0f %8s %7.2f" % (
                    sym, era, {"long": "buy", "short": "sell", "both": "all"}[key], L["n"], L["premium"], L["claims_closed"], L["claims_open"],
                    _f(L["lr"], 3), _f(L["lr_swap"], 3), _f(L["c5all"], 2), _f(L["c5cl"], 2), _f(L["top1"], 2), L["floor"], _f(L["reserve"], 2),
                    L["identity_gap"]))
    A("  idgap = (premium - claims + unearned) - t508 liquidation income: the ledger closes on the project's own income to the cent when 0.00.")
    fl = {k: C["flags"] for k, C in RES["cells"].items() if any(C["flags"].values())}
    A("  document flags (baskets opened before the window, a side mark without an open basket, two open on one side, a basket closed after the")
    A("  window end whose swap at the end is not estimated): %s" % ("; ".join("%s %s %s" % (k[0], k[1], " ".join("%s %d" % (n, v) for n, v in f.items() if v))
                                                                           for k, f in sorted(fl.items())) or "none"))
    for era in ERAS:
        sw = [x["swap_est"] for (s_, e), C in RES["cells"].items() if e == era for x in C["both"]["baskets"] if x["kind"] == "open"]
        if sw:
            A("  %s: open baskets at the end %d, their estimated accrued swap + commission at the end %+.0f (positive %d, negative %d)" % (
                era, len(sw), sum(sw), sum(1 for v in sw if v > 0), sum(1 for v in sw if v < 0)))
    A("")
    A("2. PER ERA, POOLED OVER THE LEGS (reference: sum of claims / sum of premium) AND THE 7-LEG PORTFOLIO ON ONE ACCOUNT")
    A("%-6s %10s %10s %7s %7s %10s %9s %8s %8s" % ("era", "premium", "claims", "LR", "LRsw", "port.floor", "income", "res/prem", "baskets"))
    for era in ERAS:
        cs = [C for (s, e), C in RES["cells"].items() if e == era]
        if not cs:
            continue
        pr = sum(c["both"]["premium"] for c in cs)
        cl = sum(c["both"]["claims"] for c in cs)
        prs = sum(book(c["both"]["baskets"], swap=True)["premium"] for c in cs)
        cls = sum(book(c["both"]["baskets"], swap=True)["claims"] for c in cs)
        P = RES["port"].get(era, {})
        A("%-6s %10.0f %10.0f %7s %7s %10s %9s %8s %8d" % (era, pr, cl, _f(cl / pr if pr else None, 3), _f(cls / prs if prs else None, 3),
                                                         _f(P.get("floor"), 0), _f(P.get("income"), 0), _f(P.get("reserve"), 2), sum(c["both"]["n"] for c in cs)))
    A("  all 21 leg-eras pooled: LR %s; median of the 21 leg-era LRs %s (reference)." % (
        _f(pooled(RES), 3), _f(float(np.median([C["both"]["lr"] for C in RES["cells"].values() if C["both"]["lr"] is not None])), 3)))
    A("")
    A("2b. SENSITIVITY TO WHERE THE WINDOW ENDS: the ledger (both sides) with the window end moved back by 0 / 3 / 6 / 12 months")
    A("  (same documents, same definitions; the claims of a leg-era are mostly the end mark of the basket open at that end)")
    A("%-7s %-5s  %s" % ("leg", "era", "   ".join("LR b-%-2dm" % m for m in ENDS_MONTHS)))
    for era in ERAS:
        for sym in LIVE:
            if (sym, era, 0) in RES["ends"]:
                A("%-7s %-5s  %s" % (sym, era, "   ".join("%8s" % _f(RES["ends"][(sym, era, m)]["lr"], 3) for m in ENDS_MONTHS)))
        pe = []
        for m in ENDS_MONTHS:
            bs = [RES["ends"][(sym, era, m)] for sym in LIVE if (sym, era, m) in RES["ends"]]
            pr = sum(x["premium"] for x in bs)
            pe.append(_f(sum(x["claims"] for x in bs) / pr if pr else None, 3))
        A("%-7s %-5s  %s" % ("POOLED", era, "   ".join("%8s" % v for v in pe)))
    A("")
    A("3. THE PER-LEG WORD ON THE ERA DIFFERENCES OF THE LEG LOSS RATIO (leg_or_law, material %.2f)" % MATERIAL)
    for w in RES["words"]:
        A("  %-22s %s  (signed %d, positive %d, p %.3f, top leg %s %+.3f, share %.2f)  effects: %s" % (
            w["name"], w["verdict"], w["n_signed"], w["pos"], w["p_sign"], w["top_leg"], w["top_effect"], w["share_top"],
            " ".join("%s %+.2f" % (k, v) for k, v in sorted(w["effects"].items()))))
    A("")
    A("4. EX-ANTE SIGNS PER LEG-ERA (prior 365 days before the era start; carry = policy rate base - quote at the start, percent)")
    A("%-7s %-5s %6s %5s %7s %8s %7s   %s" % ("leg", "era", "days", "synth", "vol12", "drift12", "carry", "LR buy / sell"))
    for sym in LIVE:
        for era in ERAS:
            sg = RES["signs"].get((sym, era))
            if sg is None:
                continue
            A("%-7s %-5s %6d %5d %7s %8s %7.3f   %s / %s" % (sym, era, sg["n_days"], sg["synthetic_days"], _f(sg["vol12"], 4), _f(sg["drift12"], 4),
                                                      sg["carry"], _f(_lr(RES, sym, era, "long"), 3), _f(_lr(RES, sym, era, "short"), 3)))
    A("  drift12 is the pair's own log change (side-signed in the tests: buy +, sell -); carry is side-signed in the tests the same way.")
    A("  within-era rank correlation of the side-signed sign with the leg-side LR (descriptive, not a transfer):")
    for r in RES["tests"]["per_era"]:
        A("    %-8s %-5s n %2d  rho %s" % (r["sign"], r["era"], r["n"], _f(r["rho"], 3)))
    A("")
    A("5. THE PRICING TEST (rank_signal): the sign learned on X (orientation of its rho with LR on X) ranks the leg-sides on Y")
    A("%-9s %-12s %4s %7s %7s %7s %6s  %s" % ("sign", "X->Y", "n", "rho_X", "rho_Y", "drift", "ratio", "rank_signal verdict"))
    for r in RES["tests"]["side"]:
        A("%-9s %-12s %4d %7s %7s %7s %6s  %s" % (r["sign"], "%s->%s" % (r["X"], r["Y"]), r.get("n", 0), _f(r.get("rho_x"), 3),
                                                _f(r.get("rho"), 3), _f(r.get("drift"), 3), _f(r.get("ratio"), 2), r["verdict"]))
    A("  'prior LR' = persistence: rank_signal(LR on X, LR on Y) over the same leg-sides, drift and spread in loss-ratio units.")
    A("  legs, sides pooled (7 candidates):")
    for r in RES["tests"]["leg"]:
        A("%-9s %-12s %4d %7s %7s %7s %6s  %s" % (r["sign"], "%s->%s" % (r["X"], r["Y"]), r.get("n", 0), _f(r.get("rho_x"), 3),
                                                _f(r.get("rho"), 3), _f(r.get("drift"), 3), _f(r.get("ratio"), 2), r["verdict"]))
    A("")
    A("6. PER BASKET AT BIRTH: quintile of the birth sign inside each leg-era-side, metric = bin LR / cell LR")
    for name in ("hv24", "dist200"):
        rows = []
        for era in ERAS:
            acc = {q: [] for q in range(NQ)}
            n_cells = 0
            for sym in LIVE:
                for s in SIDES:
                    m = RES["tests"]["qm"].get((name, sym, era, s))
                    if m:
                        n_cells += 1
                        for q in range(NQ):
                            if m.get(q) is not None:
                                acc[q].append(m[q])
            rows.append("    %-5s cells %2d  median bin LR / cell LR by quintile (low -> high sign): %s" % (
                era, n_cells, "  ".join(_f(float(np.median(acc[q])) if acc[q] else None, 2) for q in range(NQ))))
        miss = sum(1 for (sym, era, s), F in RES["births"].items() for v in F[name] if v is None)
        tot = sum(len(F[name]) for F in RES["births"].values())
        A("  %s (baskets without the history: %d of %d)" % (name, miss, tot))
        for r in rows:
            A(r)
    A("  transfer of the bin metric between eras, candidates (leg, side, quintile):")
    for r in RES["tests"]["birth"]:
        A("%-9s %-12s %4d %7s %7s %6s  %s" % (r["sign"], "%s->%s" % (r["X"], r["Y"]), r.get("n", 0), _f(r.get("rho"), 3),
                                          _f(r.get("drift"), 3), _f(r.get("ratio"), 2), r["verdict"]))
    A("")
    A("6b. WHAT THE RANKING RULE PERMITS (rank_signal 'allowed' = rho > 0.4 AND drift/spread < 1.0), count of the 6 era directions")
    for grp, rows_ in (("leg-side", RES["tests"]["side"]), ("leg", RES["tests"]["leg"]), ("birth", RES["tests"]["birth"])):
        names = []
        for r in rows_:
            if r["sign"] not in names:
                names.append(r["sign"])
        for n in names:
            rr = [r for r in rows_ if r["sign"] == n]
            ok = [("%s->%s" % (r["X"], r["Y"])) for r in rr if r.get("allowed")]
            fw = all(any(r.get("allowed") for r in rr if (r["X"], r["Y"]) == xy) for xy in FORWARD)
            A("  %-8s %-9s allowed %d of %d%s%s" % (grp, n, len(ok), len(rr), "  (both forward)" if fw else "", ("  [" + ", ".join(ok) + "]") if ok else ""))
    A("")
    A("7. THE PREDICTIONS (docs/tasks.yaml T-658 predict_1104, scored by the rule in the docstring)")
    for k, v, why in score(RES):
        A("  %s %-8s %s" % (k, v, why))
    A("")
    A("8. CAVEATS, BY KIND")
    A("  ГРАНИЦА КОРПУСА: 7 legs x 3 eras; the 14 leg-sides of an era share 7 tapes and the eras share dates of the same currencies - fewer")
    A("    independent observations than candidates; the claims of a leg-era are one or two baskets, so its LR is one event, not a rate.")
    A("  ГРАНИЦА КОРПУСА: the end mark is the curve floating (no swap) - the project's liquidation convention; LRsw shows the swap estimate beside.")
    A("  DEBT T-661: the history documents (early, mid) book swap with the STATIC points of today's symbol spec (tick_cache/<SYM>/spec.json,")
    A("    2026-08: GBPCAD long +2.9 / short -16.2, USDJPY long +7.0 / short -22.3; the engine spec docs/reports/T653_engine_spec.txt A1), not the")
    A("    era's carry (known: T-532 swap arm, T-537 era swap). So the swap-eaten takes (cl.closed) and LRsw of early / mid are priced at 2026")
    A("    rates, and the carry sign of section 5 can act there only through the price, not through the booked swap. Cure: re-price every")
    A("    basket's swap at the era's policy rates (scripts/t537_era_swap.py machinery) and re-score; the end-mark claims (no swap) are unaffected.")
    A("  DEBT T-661: AUDCAD early has no AUD price in the prior 12 months on D: (files 2008-01..2008-11, then 2010-05); a Dukascopy download")
    A("    of AUDCAD H1 2009 (by the operator's word) cures it. EURCAD early's prior window is synthetic EURUSD x USDCAD (printed 'synth').")
    return o.getvalue()


# ----------------------------------------------------------------------------- self-test
def _synthetic_doc(a="2020-01-01", b="2020-01-11"):
    import t629_side_burden as B
    e0 = B._ep(a)
    n = 12 * 24
    ep = [e0 + 3600 * i for i in range(n)]
    fl_l = [0.0] * n
    fl_s = [0.0] * n
    for i in range(200, n):                  # a buy basket opened at hour 200 and still open at the end: -5 per hour deeper
        fl_l[i] = -5.0 * (i - 199)
    for i in range(50, 60):
        fl_s[i] = -3.0
    mg = [10.0] * n

    def iso(e):
        import datetime as dt
        return dt.datetime.fromtimestamp(e, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000000000")
    cyc = [
        {"direction": 1, "levels": 1, "open_time": iso(ep[1]), "close_time": iso(ep[3] + 100), "profit": 10.0, "closed": True, "close_reason": "tp"},
        {"direction": 1, "levels": 2, "open_time": iso(ep[5]), "close_time": iso(ep[9] + 100), "profit": -4.0, "closed": True, "close_reason": "tp"},
        {"direction": -1, "levels": 1, "open_time": iso(ep[50]), "close_time": iso(ep[60] + 10), "profit": 6.0, "closed": True, "close_reason": "tp"},
        {"direction": -1, "levels": 1, "open_time": iso(ep[70]), "close_time": iso(ep[72] + 10), "profit": 2.0, "closed": True, "close_reason": "tp"},
        {"direction": 1, "levels": 5, "open_time": iso(ep[200] + 60), "close_time": None, "profit": -500.0, "closed": False, "close_reason": None},
    ]
    sides = {"long": {"hour_epoch": ep, "floating_close": fl_l, "floating_min": fl_l, "margin_close": mg},
             "short": {"hour_epoch": ep, "floating_close": fl_s, "floating_min": fl_s, "margin_close": mg}}
    return {"symbol": "TEST", "window": [a, b], "sides": sides, "cycles_raw": cyc, "leg": {"hours": [], "cycles": []}}


def self_test() -> int:
    fails = []

    def check(c, what):
        print(("ok   " if c else "FAIL ") + what)
        if not c:
            fails.append(what)
    import t629_side_burden as B
    d = _synthetic_doc()
    b = B._ep(d["window"][1])
    a = B._ep(d["window"][0])
    nh = (b - a) // 3600                     # 240 hours inside the window; the last hour inside is 239
    bs = baskets(d)
    mark = -5.0 * (239 - 199)
    check(len(bs["long"]) == 3 and len(bs["short"]) == 2, "baskets: 2 closed + 1 open buy, 2 closed sell (window cut by close hour)")
    op = [x for x in bs["long"] if x["kind"] == "open"]
    check(len(op) == 1 and abs(op[0]["value"] - mark) < 1e-9, "the open basket's value = the side's curve floating at the last hour before b (%.0f)" % mark)
    # swap: record -500 at run end (hour 287, curve -5 x 88 = -440) -> -60 accrued, pro rata (b - o) / (end - o)
    o = op[0]["open"]
    end_ep = d["sides"]["long"]["hour_epoch"][-1]
    exp_sw = (-500.0 - (-5.0 * (287 - 199))) * (b - o) / (end_ep - o)
    check(abs(op[0]["swap_est"] - exp_sw) < 1e-6, "swap estimate = (record - curve) at the run end, pro rata to b (%.2f)" % exp_sw)
    L = book(bs["long"] + bs["short"])
    check(abs(L["premium"] - 18.0) < 1e-9 and abs(L["claims_closed"] - 4.0) < 1e-9 and abs(L["claims_open"] + mark) < 1e-9,
          "premium 10 + 6 + 2 = 18, closed claims 4, open claims %.0f" % -mark)
    check(abs(L["lr"] - (4.0 - mark) / 18.0) < 1e-12, "LR = claims / premium")
    check(L["n"] == 5 and L["n_claims"] == 2 and abs(L["c5all"] - (-mark) / (4.0 - mark)) < 1e-12,
          "C5all: ceil(5%% of 5) = 1 basket -> the largest claim's share")
    check(abs(concentration([50.0, 30.0, 15.0, 5.0], 40) - 0.8) < 1e-12 and abs(concentration([50.0, 30.0, 15.0, 5.0], 41) - 0.95) < 1e-12,
          "concentration: 40 baskets -> top 2, 41 -> top 3 (ceil)")
    check(concentration([], 10) is None, "no claims -> concentration None")
    C = cell(d)
    check(abs(C["both"]["identity_gap"]) < 1e-6, "premium - claims + unearned = t508 liquidation income (gap %.6f)" % C["both"]["identity_gap"])
    check(abs(C["long"]["identity_gap"]) < 1e-6 and abs(C["short"]["identity_gap"]) < 1e-6, "the identity holds per side")
    check(C["both"]["floor"] > 0 and abs(C["both"]["reserve"] - C["both"]["floor"] / (18.0 / C["years"])) < 1e-6, "reserve = floor / premium per year")
    Ls = book(bs["long"], swap=True)
    check(abs(Ls["claims_open"] - (-(mark + exp_sw))) < 1e-6, "LRsw adds the swap estimate to the open mark")
    # a positive open mark is unearned, neither premium nor claim
    L2 = book([{"value": 5.0, "kind": "open", "swap_est": 0.0}, {"value": 3.0, "kind": "closed", "swap_est": 0.0}])
    check(L2["premium"] == 3.0 and L2["claims"] == 0.0 and L2["unearned"] == 5.0 and L2["lr"] == 0.0, "a positive open mark is unearned")
    # prior stats
    days = np.arange(1000, 1400)
    rng = np.random.default_rng(7)
    r = rng.normal(0, 0.01, len(days))
    cl = 1.2 * np.exp(np.cumsum(r))
    ps = prior_stats(days, cl, np.zeros(len(days), bool), 1400)
    k = (days >= 1035)
    exp_vol = float(np.std(np.diff(np.log(cl[k])), ddof=1) * math.sqrt(252))
    check(ps["n_days"] == 365 and abs(ps["vol12"] - exp_vol) < 1e-12 and abs(ps["drift12"] - math.log(cl[-1] / cl[k][0])) < 1e-12,
          "prior_stats: 365 days before the start, annualized vol and log drift by hand")
    check(prior_stats(days, cl, np.zeros(len(days), bool), 1100)["vol12"] is None, "fewer than 120 prior days -> None")
    # birth features
    hh = np.arange(0, 24 * 300, dtype="int64")
    hc = np.exp(np.cumsum(rng.normal(0, 0.001, len(hh))))
    import t577_sieve as S
    dd, dcl = S.daily_closes(hh, hc)
    t = int(hh[24 * 250] * 3600 + 1800)
    hv, ds = birth_features((hh, hc), (dd, dcl, np.zeros(len(dd), bool)), [t, 3600 * 30], [1, -1])
    i = 24 * 250 - 1
    exp_hv = float(np.std(np.diff(np.log(hc[i - 24:i + 1])), ddof=1))
    j = 249                                  # the last daily close before the birth day 250
    exp_ds = hc[i] / float(np.mean(dcl[j - 199:j + 1])) - 1.0
    check(hv[0] is not None and abs(hv[0] - exp_hv) < 1e-12, "hv24 = std of the 24 hourly log returns completed before the birth hour")
    check(ds[0] is not None and abs(ds[0] - exp_ds) < 1e-12, "dist200 = price at birth / mean of the 200 daily closes before the birth day - 1 (buy +)")
    check(ds[1] is None and hv[1] is not None, "a birth without 200 prior days -> dist200 None")
    _hv2, ds2 = birth_features((hh, hc), (dd, dcl, np.zeros(len(dd), bool)), [t], [-1])
    check(abs(ds2[0] + exp_ds) < 1e-12, "dist200 is side-signed (sell = minus)")
    # ranking: a planted sign is allowed, noise and a flipped orientation are handled
    keys = list(range(14))
    lx = {k: float(k) for k in keys}
    sx = {k: float(k) + 0.1 for k in keys}
    ly = {k: float(k) * 2 for k in keys}
    sy = {k: -float(k) for k in keys}                         # on Y the sign is reversed in units but the X-learned orientation is +
    r1 = oriented(sx, lx, {k: float(k) for k in keys}, ly, "planted")
    check(r1["allowed"] and r1["rho"] > 0.99 and r1["orient"] == 1.0, "a planted sign transfers: rank_signal allows it")
    r2 = oriented(sx, lx, sy, ly, "flipped")
    check(not r2["allowed"] and r2["rho"] < -0.99, "a sign whose direction flips between eras is refused (rho -1)")
    r3 = oriented({k: -v for k, v in sx.items()}, lx, sy, ly, "learned negative")
    check(r3["orient"] == -1.0 and r3["allowed"], "the orientation is learned on X (negative rho) and applied on Y")
    noise = {k: float((k * 7) % 14) for k in keys}
    r4 = oriented(noise, lx, {k: float((k * 5) % 14) for k in keys}, ly, "noise")
    check(not r4["allowed"], "noise is refused")
    check(pct([3.0, 1.0, 2.0]) == [1.0, 0.0, 0.5], "percentile ranks")
    # quintile metric: claims only in the top quintile of the feature
    qb = [{"value": 1.0, "kind": "closed", "swap_est": 0.0} for _ in range(50)] + [{"value": -10.0, "kind": "open", "swap_est": 0.0}]
    qf = [float(i) for i in range(51)]
    qm = quintile_metric(qb, qf)
    check(qm is not None and qm[4] > 1.0 and qm[0] == 0.0, "quintile metric: the claim sits in the top quintile (bin LR / cell LR > 1, bottom 0)")
    check(quintile_metric(qb[:50], qf[:50]) is None, "a cell without claims leaves the quintile test")
    # scoring both ways on stubs
    def stub(lrs_by_era, c5):
        R = {"cells": {}, "words": [], "tests": {"side": []}}
        for era, lrs in lrs_by_era.items():
            for i, v in enumerate(lrs):
                R["cells"][("L%d" % i, era)] = {"both": {"premium": 100.0, "claims": 100.0 * v, "c5all": c5}}
        return R
    S1 = stub({"early": [1.0, 1.1], "mid": [1.2, 1.3], "ours": [0.5, 0.6]}, 0.9)
    S1["words"] = [{"name": "LR ours - LR mid", "verdict": "ЗАКОН"}]
    S1["tests"]["side"] = [{"sign": "vol12", "X": x, "Y": y, "rho": 0.9} for x, y in FORWARD]
    sc = dict((k, v) for k, v, _w in score(S1))
    check(sc == {"I1": "СБЫЛОСЬ", "I2": "СБЫЛОСЬ", "I3": "ПРОМАХ", "I4": "СБЫЛОСЬ"}, "scoring stub 1: I1 I2 I4 hit, I3 missed (vol12 predicts)")
    S2 = stub({"early": [3.0, 3.0], "mid": [0.5, 0.5], "ours": [0.9, 0.9]}, 0.5)
    S2["words"] = [{"name": "LR ours - LR mid", "verdict": "СВОЙСТВО ПАРЫ"}]
    S2["tests"]["side"] = [{"sign": "vol12", "X": "early", "Y": "mid", "rho": 0.9}, {"sign": "vol12", "X": "mid", "Y": "ours", "rho": 0.1}]
    sc2 = dict((k, v) for k, v, _w in score(S2))
    check(sc2 == {"I1": "ПРОМАХ", "I2": "ПРОМАХ", "I3": "СБЫЛОСЬ", "I4": "ПРОМАХ"}, "scoring stub 2: the mirror")
    S3 = stub({"early": [1.0], "mid": [1.0], "ours": [1.0]}, 0.9)
    S3["tests"]["side"] = [{"sign": "prior LR", "X": x, "Y": y, "rho": 0.9} for x, y in FORWARD]
    check(dict((k, v) for k, v, _w in score(S3))["I3"] == "СБЫЛОСЬ", "I3 is scored on the signs it names: persistence of LR does not decide it")
    check(_shift_end(d, 3)["window"] == [d["window"][0], "2019-10-12"] and _shift_end(d, 0) is d, "the window end moves back by round(3 x 30.4375) = 91 days")
    sh = book([x for k, v in baskets(_shift_end(d, 0)).items() if k in SIDES for x in v])
    check(abs(sh["lr"] - L["lr"]) < 1e-12, "the end-shift ledger at 0 months = the ledger")
    # the report text is ASCII math around numbers (no look-alike glyphs)
    bad = [ch for ch in (chr(0x2212), chr(0xD7), chr(0x2248), chr(0x2264), chr(0x2265), chr(0xB1))]
    src = io.open(os.path.abspath(__file__), encoding="utf-8").read()
    check(not any(ch in src for ch in bad), "no non-ASCII math glyph in the script")
    print("самопроверка t658_loss_ratio: %s" % ("OK" if not fails else "%d FAIL" % len(fails)))
    return 0 if not fails else 1


# ----------------------------------------------------------------------------- main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--mini", action="store_true", help="the judged mini-run: NZDUSD and GBPCAD, all eras")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--write", default="")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if not (a.mini or a.report):
        ap.print_help()
        return 1
    syms = ("NZDUSD", "GBPCAD") if a.mini else LIVE
    t0 = time.time()
    docs = load_docs(syms)
    RES = study(docs)
    txt = render(RES, now_stamp(), "--mini" if a.mini else "--report")
    print(txt)
    if a.write:
        with io.open(os.path.join(ROOT, a.write) if not os.path.isabs(a.write) else a.write, "w", encoding="utf-8", newline=chr(10)) as f:
            f.write(txt)
        print("[t658] written %s" % a.write)
    print("[t658] %.0f s" % (time.time() - t0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
