# -*- coding: utf-8 -*-
"""T-632: the TAIL PASSPORT of each live leg - the tail index of the one-way excursion of price per leg and era, its controls, the
champion ladder's reach against it, and a validation against the baskets the grid actually lived (02.11.2026). ZERO engine.

WHY (operator 02.11, idea 2 of 6). The tail index of the one-way excursion was measured only on gold (2026-08-13,
scripts/reach_requirement.py, Hill 1.31-1.37). With alpha per leg and era the worst case gets a passport in numbers: the yearly chance
that a move outruns the champion's ladder, the expected travel once it has, and the analytic tail cost of a ladder shape.

THE EXCURSION (accept (1)). reach_requirement's definition, ONE implementation: from an anchor, the side is the first move, the trip
ends when price comes back to the anchor (REVERSAL THRESHOLD = 0 pips = 0 base steps of the champion: no retracement short of the
anchor ends a trip), its size is the farthest point reached; a trip the tape ends first is kept with its peak so far. The price path is
the MINUTE mid of the t584 grid (scripts/t631_samples.py; the minute has no intra-minute range, so high = low = close = the minute mid).
TWO anchor schemes, both reported:
  * SEQUENTIAL (reach_requirement.excursion_trips verbatim: the next anchor is where the last trip ended). On a mid path this gives
    only 150-1900 trips per era - a martingale returns to its start a number of times that grows like the square root of the length -
    so its top 1/2/5 percent are mostly under the k >= 20 floor of reach_requirement.hill_tail. Printed as the definitional reference.
  * HOURLY ANCHORS (the measured one): every clock hour's last grid minute is an anchor and walks the same rule on the minute path
    (next_le / next_ge + a range max; proven equal to the reach_requirement walk anchor by anchor in --self-test). Trips overlap, so
    the Hill band is a BLOCK bootstrap over 30-day blocks of anchors, never an iid one.
Hill (reach_requirement.hill_tail, k >= 20) at the top 1 / 2 / 5 percent; alpha_med = the median of the available cut-offs; stable =
max - min across them <= 0.3.

WHAT ALPHA MEANS HERE - the yardstick is NOT the Gaussian textbook. For ANY driftless martingale (Gaussian or fat, clustered or not),
the chance that a trip from the anchor reaches m before it comes back is about delta / m (gambler's ruin, optional stopping), so the
excursion tail index of a fair random walk is 1 at moderate depth, not 'exponential'; deeper, the finite tape bends the tail down (a
trip cannot outlast the window) and Hill RISES with depth - on a fair walk too (self-test: top-5 percent 1.0-1.2, top-1 percent noisy
0.8-2.0 on 300 000 steps). So the yardstick is the Gaussian control ON THE SAME LENGTH, not the number 1: a real alpha above the
control = more coming back than a fair walk (reversion), below = more running away (trend).

CONTROLS (accept (2)), on the same anchors and the same length, DRAWS = 5 draws each (per cut the median alpha over the draws, with its
min and max): GAUSS = a Gaussian walk with the leg's minute standard deviation; SHUFFLED = the leg's own minute moves in random order
(fat moves kept, clustering and any reversion destroyed). Seed fixed per cell.

THE PASSPORT per leg, era and side (accept (3)). The champion's ladder: the T-629 control card run_catalog/T629_SIDEOFF_<LEG>/
<leg>_control_pad0p30_p<id>.json, whose run id is the one of the era documents the validation reads; reach = reach_requirement.
ladder_reach_pips at knee = max_open_orders (the sum of the per-level steps over levels 1..N - the project's only reach
implementation; static ladder, the champions carry no adaptive step). A BUY ladder breaks on a DOWN trip, a SELL ladder on an UP one.
  episodes beyond reach (tape) = the side's trips that exceeded reach, overlapping spans [anchor, return] merged into one episode;
  predicted episodes (Hill) = the side's episodes beyond the cut u x (reach / u) ^ (-alpha) at the deepest cut with k >= 20;
  P(break within a year) = 1 - exp(-predicted episodes per year);
  E[travel | beyond reach] = reach x alpha / (alpha - 1) (infinite at alpha <= 1), with the bootstrap band of alpha;
  tail exposure of three ladder SHAPES on the champion's own levels, total lot normalized to 1: geometric (the champion's
  multi_lots_factor from knee 1), flat, decreasing (1 / factor): loss per break = E[travel | beyond reach] - o_bar (o_bar = the
  lot-weighted mean level offset), per year = predicted episodes per year x that, in pips x unit total lot.

VALIDATION, not tuning (accept (4)): the predicted episodes per era and side against the era documents' baskets of that side opened
inside the window (scripts/t629_side_burden.load: logs/t485_hist for early / mid, the T215 robo control card for ours): those that
reached max knees (levels >= max_open_orders) and those that lived 365 days or more (t629_side_burden.hangs).

    python -X utf8 scripts/t632_tail_passport.py --self-test
    python -X utf8 scripts/t632_tail_passport.py --cells [--legs A,B] [--eras early]     # per-cell numbers into logs/t632 (needs logs/t631)
    python -X utf8 scripts/t632_tail_passport.py --report [--write docs/reports/T632_tail_passport.txt]

table:ok - the tables are tail statistics per leg and era, not run results of a lever; no income/floor is printed.
rank:ok - nothing is selected: the legs are listed in a fixed order and 'the lowest alpha' only scores prediction (P6).
leg:ok - no lever verdict is built; every number is per leg and era, the pooled line exists only because prediction (P5) asks for it.
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import math
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

CACHE = os.path.join(ROOT, "logs", "t632")
REPORT = os.path.join(ROOT, "docs", "reports", "T632_tail_passport.txt")
LIVE = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
ERA_ORDER = ("early", "mid", "ours")
SHARES = (0.01, 0.02, 0.05)
STABLE = 0.3
BLOCK_DAYS = 30
REPS = 200
SEED = 632
DRAWS = 5                                  # draws per control (one draw's top-1 percent is noisy: 0.82..1.96 on three seeds of a fair walk)
SIDES = ("buy", "sell")
SIDE_DIR = {"buy": -1, "sell": 1}          # a buy ladder breaks on a DOWN trip, a sell ladder on an UP one
DOC_SIDE = {"buy": "long", "sell": "short"}

PRED = [
    ("P1", 0.65, "the excursion tail index of the FX legs lies between 1.5 and 3.0 on at least 15 of 21 cells (7 legs x 3 eras)"),
    ("P2", 0.70, "the Gaussian control shows a Hill estimate rising with depth, while the real legs are stable within 0.3 across top "
                 "1/2/5 percent on at least 14 of 21 cells"),
    ("P3", 0.55, "the shuffled-returns control gives alpha at least 0.5 higher than the real tape on most cells"),
    ("P4", 0.50, "alpha is lower in mid 2015-22 than in early 2010-14 on at least 5 of 7 legs"),
    ("P5", 0.50, "the predicted number of ladder breaks is within a factor of 2 of the observed baskets of a year or more on the "
                 "pooled history"),
    ("P6", 0.60, "GBPCAD is NOT the leg with the lowest alpha"),
]


# ============================================================================== the walk
def next_le(x) -> np.ndarray:
    """nxt[i] = the first k > i with x[k] <= x[i]; n when there is none (monotonic stack, O(n))."""
    xs = np.asarray(x, dtype=float).tolist()
    n = len(xs)
    out = [n] * n
    st = []
    for i in range(n - 1, -1, -1):
        v = xs[i]
        while st and xs[st[-1]] > v:
            st.pop()
        out[i] = st[-1] if st else n
        st.append(i)
    return np.asarray(out, dtype=np.int64)


def next_ge(x) -> np.ndarray:
    """nxt[i] = the first k > i with x[k] >= x[i]; n when there is none."""
    return next_le(-np.asarray(x, dtype=float))


class RangeExt:
    """Range max / min over a long array: blocks of B with a sparse table over the block extremes, exact (no rounding)."""

    def __init__(self, x, block: int = 1024):
        self.x = np.asarray(x, dtype=float)
        self.B = block
        n = self.x.size
        nb = max(1, (n + block - 1) // block)
        pad = nb * block - n
        xm = np.concatenate([self.x, np.full(pad, -np.inf)]).reshape(nb, block).max(axis=1)
        xn = np.concatenate([self.x, np.full(pad, np.inf)]).reshape(nb, block).min(axis=1)
        self.mx, self.mn = [xm], [xn]
        j = 1
        while (1 << j) <= nb:
            h = 1 << (j - 1)
            self.mx.append(np.maximum(self.mx[-1][:-h], self.mx[-1][h:]))
            self.mn.append(np.minimum(self.mn[-1][:-h], self.mn[-1][h:]))
            j += 1

    def _tab(self, tab, lo, hi, fn):
        k = (hi - lo + 1).bit_length() - 1
        return fn(tab[k][lo], tab[k][hi - (1 << k) + 1])

    def max(self, l: int, r: int) -> float:
        l, r = int(l), int(r)
        B = self.B
        bl, br = l // B, r // B
        if br - bl <= 1:
            return float(self.x[l:r + 1].max())
        m = max(float(self.x[l:(bl + 1) * B].max()), float(self.x[br * B:r + 1].max()))
        return max(m, float(self._tab(self.mx, bl + 1, br - 1, max)))

    def min(self, l: int, r: int) -> float:
        l, r = int(l), int(r)
        B = self.B
        bl, br = l // B, r // B
        if br - bl <= 1:
            return float(self.x[l:r + 1].min())
        m = min(float(self.x[l:(bl + 1) * B].min()), float(self.x[br * B:r + 1].min()))
        return min(m, float(self._tab(self.mn, bl + 1, br - 1, min)))


def anchor_trips(x, anchors) -> dict:
    """The reach_requirement walk started at every anchor of `anchors` (indices into x; high = low = close = x). An anchor whose next
    value equals it gives no trip (the reach_requirement rule: a zero peak is not a trip). Returns arrays over the anchors that made a
    trip: anchor, side (+1 up / -1 down), end (the index that came back, n when the tape ended first) and peak (price units)."""
    x = np.asarray(x, dtype=float)
    n = x.size
    nle, nge = next_le(x), next_ge(x)
    R = RangeExt(x)
    A, D, E, P = [], [], [], []
    for i in np.asarray(anchors, dtype=np.int64).tolist():
        if i >= n - 1:
            continue
        a, b = x[i], x[i + 1]
        if b > a:
            e = int(nle[i])
            p = R.max(i + 1, min(e, n - 1)) - a
            d = 1
        elif b < a:
            e = int(nge[i])
            p = a - R.min(i + 1, min(e, n - 1))
            d = -1
        else:
            continue
        A.append(i)
        D.append(d)
        E.append(e)
        P.append(p)
    return {"anchor": np.asarray(A, dtype=np.int64), "dir": np.asarray(D, dtype=np.int8), "end": np.asarray(E, dtype=np.int64),
            "peak": np.asarray(P, dtype=float)}


def hourly_anchors(epoch_min) -> np.ndarray:
    """The last grid minute of every clock hour."""
    hour = np.asarray(epoch_min, dtype=np.int64) // 60
    return np.append(np.flatnonzero(np.diff(hour)), hour.size - 1).astype(np.int64)


# ============================================================================== tail statistics
def hill(peaks) -> dict:
    import reach_requirement as RR
    return RR.hill_tail(np.asarray(peaks, dtype=float), SHARES)


def alpha_med(h: dict):
    v = [h[k]["alpha"] for k in h]
    return float(np.median(v)) if v else None


def alpha_span(h: dict):
    v = [h[k]["alpha"] for k in h]
    return float(max(v) - min(v)) if len(v) >= 2 else None


def deepest(h: dict):
    """The deepest cut with k >= 20: (share key, alpha, cut)."""
    for s in sorted(h, key=float):
        return s, h[s]["alpha"], h[s]["cut_at"]
    return None


def block_boot(peaks, epochs_min, reps: int = REPS, block_days: int = BLOCK_DAYS, seed: int = SEED) -> dict:
    """Block bootstrap of the Hill estimates: 30-day blocks of anchors drawn with replacement up to the same number of blocks.
    Returns {share: (p5, p95)} over the replicates where the cut had k >= 20, plus 'alpha_med': (p5, p95)."""
    peaks = np.asarray(peaks, dtype=float)
    ep = np.asarray(epochs_min, dtype=np.int64)
    if peaks.size == 0:
        return {}
    bid = (ep - ep[0]) // (block_days * 1440)
    uniq, inv = np.unique(bid, return_inverse=True)
    groups = [np.flatnonzero(inv == g) for g in range(uniq.size)]
    rng = np.random.default_rng(seed)
    acc = {str(s): [] for s in SHARES}
    acc["alpha_med"] = []
    for _ in range(reps):
        pick = rng.integers(0, len(groups), len(groups))
        sample = peaks[np.concatenate([groups[g] for g in pick])]
        h = hill(sample)
        for s in h:
            acc[s].append(h[s]["alpha"])
        m = alpha_med(h)
        if m is not None:
            acc["alpha_med"].append(m)
    return {k: (round(float(np.percentile(v, 5)), 3), round(float(np.percentile(v, 95)), 3)) for k, v in acc.items() if len(v) >= 10}


def episodes(trips: dict, side_dir: int, level: float) -> int:
    """Distinct EPISODES among the trips of one side whose peak exceeded `level`: trips whose [anchor, end] spans overlap are one
    episode (one big move seen from many hourly anchors), a trip still open at the tape end included."""
    sel = np.flatnonzero((trips["dir"] == side_dir) & (trips["peak"] > level))
    if sel.size == 0:
        return 0
    order = sel[np.argsort(trips["anchor"][sel], kind="stable")]
    n, cur = 0, None
    for a, e in zip(trips["anchor"][order].tolist(), trips["end"][order].tolist()):
        if cur is None or a > cur:
            n += 1
            cur = e
        else:
            cur = max(cur, e)
    return n


def e_travel(reach: float, alpha):
    if alpha is None:
        return None
    return math.inf if alpha <= 1.0 else reach * alpha / (alpha - 1.0)


def shape_lots(n: int, factor: float, shape: str) -> np.ndarray:
    f = {"geometric": factor, "flat": 1.0, "decreasing": 1.0 / factor}[shape]
    l = f ** np.arange(n, dtype=float)
    return l / l.sum()


def exposure(offsets, reach: float, alpha, factor: float) -> dict:
    """Per ladder shape: o_bar (lot-weighted mean level offset, pips), loss per break = E[travel | beyond reach] - o_bar (pips x unit
    total lot; infinite at alpha <= 1)."""
    out = {}
    et = e_travel(reach, alpha)
    for shape in ("geometric", "flat", "decreasing"):
        l = shape_lots(len(offsets), factor, shape)
        ob = float((l * np.asarray(offsets, dtype=float)).sum())
        out[shape] = {"o_bar": ob, "loss_at_reach": reach - ob, "loss_per_break": (None if et is None else (math.inf if math.isinf(et) else et - ob))}
    return out


# ============================================================================== the champion ladder
def champion_card(leg: str) -> tuple:
    paths = sorted(glob.glob(os.path.join(ROOT, "run_catalog", "T629_SIDEOFF_%s" % leg, "%s_control_pad0p30_*.json" % leg.lower())))
    if not paths:
        raise FileNotFoundError("no T-629 control card for %s" % leg)
    with io.open(paths[0], encoding="utf-8") as f:
        card = json.load(f)
    return paths[0], card


def ladder(leg: str) -> dict:
    import reach_requirement as RR
    path, card = champion_card(leg)
    cfg = dict(card["config"])
    cfg.pop("symbol", None)
    out = {"card": os.path.relpath(path, ROOT).replace("\\", "/")}
    for side in SIDES:
        n = int(cfg["max_open_orders_base_%s" % side])
        dist = RR.ladder_reach_pips(cfg, leg, side, list(range(1, n + 1)))
        offsets = [0.0] + [float(dist[k]) for k in range(1, n)]
        out[side] = {"knees": n, "step": float(cfg["grid_step_base_pips_%s" % side]), "reach": float(dist[n]), "offsets": offsets,
                     "factor": float(cfg["multi_lots_factor_base_%s" % side])}
    return out


# ============================================================================== observed baskets (validation)
def observed(log=print) -> dict:
    """{leg: {era: {side: {"maxknee": n, "hang365": n}}}} from the era documents of scripts/t629_side_burden.load (run ids checked against
    the T-629 control cards by the caller)."""
    import t629_side_burden as S
    views = S.load(LIVE, log=log)
    out = {}
    for leg, eras in views.items():
        lad = ladder(leg)
        out[leg] = {}
        for era, doc in eras.items():
            a, b = S._ep(doc["window"][0]), S._ep(doc["window"][1])
            row = {"window": list(doc["window"]), "run_id": doc.get("run_id"), "source": os.path.relpath(str(doc.get("_path")), ROOT).replace("\\", "/")}
            for side in SIDES:
                want = 1 if side == "buy" else -1
                n = lad[side]["knees"]
                mk = 0
                for c in doc.get("cycles_raw") or []:
                    if c.get("direction") != want or not c.get("open_time"):
                        continue
                    if a <= S._ep(c["open_time"]) < b and int(c.get("levels") or 0) >= n:
                        mk += 1
                hg = S.hangs(doc, DOC_SIDE[side], a, b)
                row[side] = {"maxknee": mk, "hang365": hg["total"]}
            out[leg][era] = row
    return out


# ============================================================================== one cell
def cell_json(leg: str, era: str) -> str:
    return os.path.join(CACHE, "cell_%s_%s.json" % (leg, era))


def tail_block(trips: dict, ep_min, pip: float, boot: bool = True, seed: int = SEED) -> dict:
    pk = trips["peak"] / pip
    h = hill(pk)
    out = {"trips": int(pk.size), "up_share": round(float((trips["dir"] > 0).mean()), 3) if pk.size else None,
           "hill": h, "alpha_med": alpha_med(h), "span": alpha_span(h),
           "q99_pips": round(float(np.percentile(pk, 99)), 1) if pk.size else None,
           "max_pips": round(float(pk.max()), 1) if pk.size else None}
    if boot:
        out["band"] = block_boot(pk, np.asarray(ep_min)[trips["anchor"]], seed=seed)
    return out


def control_block(make_path, anchors, pip: float, draws: int = DRAWS) -> dict:
    """A control drawn `draws` times on the same anchors: per cut the median alpha over the draws (with min and max), alpha_med = the
    median over cuts of those medians; the draws' own alpha_med values are kept for the rank of the real tape among them."""
    per = []
    for _ in range(draws):
        tr = anchor_trips(make_path(), anchors)
        per.append(hill(tr["peak"] / pip))
    hill_med = {}
    for s in (str(v) for v in SHARES):
        v = [h[s]["alpha"] for h in per if s in h]
        if len(v) >= max(1, draws // 2 + 1):
            hill_med[s] = {"alpha": round(float(np.median(v)), 3), "min": round(min(v), 3), "max": round(max(v), 3), "draws": len(v),
                           "cut_at": round(float(np.median([h[s]["cut_at"] for h in per if s in h])), 4)}
    return {"draws": draws, "hill": hill_med, "alpha_med": alpha_med(hill_med), "span": alpha_span(hill_med),
            "draw_alpha_med": [alpha_med(h) for h in per]}


def run_cell(leg: str, era: str, log=print) -> dict:
    import t631_samples as DS
    t0 = time.time()
    c = DS.load_cell(leg, era)
    x, ep = c["m_mid"].astype(float), c["m_epoch"].astype(np.int64)
    pip = DS.pip_of(leg)
    years = DS.years_of(ep)
    anchors = hourly_anchors(ep)
    trips = anchor_trips(x, anchors)
    real = tail_block(trips, ep, pip)
    seq = {"trips": int(c["x_peak"].size), "hill": hill(c["x_peak"] / pip)}
    seq["alpha_med"] = alpha_med(seq["hill"])
    rng = np.random.default_rng(SEED + 1000 * LIVE.index(leg) + ERA_ORDER.index(era) if leg in LIVE else SEED)
    dx = np.diff(x)
    sig = float(dx.std())
    gauss = control_block(lambda: x[0] + np.concatenate(([0.0], np.cumsum(rng.normal(0.0, sig, dx.size)))), anchors, pip)
    shuf = control_block(lambda: x[0] + np.concatenate(([0.0], np.cumsum(rng.permutation(dx)))), anchors, pip)
    lad = ladder(leg)
    deep = deepest(real["hill"])
    sides = {}
    for side in SIDES:
        L = lad[side]
        r = L["reach"]
        sd = SIDE_DIR[side]
        tp_peak_pips = trips["peak"] / pip
        tp = {"dir": trips["dir"], "anchor": trips["anchor"], "end": trips["end"], "peak": tp_peak_pips}
        row = {"reach": r, "step": L["step"], "knees": L["knees"], "reach_steps": r / L["step"],
               "anchors_beyond": int(((trips["dir"] == sd) & (tp_peak_pips > r)).sum()),
               "episodes_beyond": episodes(tp, sd, r)}
        if deep is not None:
            s, a, u = deep
            band = real.get("band", {}).get(s)
            e_u = episodes(tp, sd, u)
            # a reach INSIDE the cut needs no tail model: the tape's own episodes beyond the reach are the prediction ("emp")
            pred = e_u * (r / u) ** (-a) if r > u else float(row["episodes_beyond"])
            row.update({"cut_share": s, "cut_pips": u, "alpha": a, "alpha_band": band, "episodes_above_cut": e_u, "pred_episodes": pred,
                        "pred_kind": "hill" if r > u else "emp",
                        "pred_band": ([e_u * (r / u) ** (-band[1]), e_u * (r / u) ** (-band[0])] if band and r > u else None),
                        "pred_per_year": pred / years if years else None,
                        "p_year": 1.0 - math.exp(-pred / years) if years else None,
                        "e_travel": e_travel(r, a), "e_travel_band": ([e_travel(r, band[1]), e_travel(r, band[0])] if band else None),
                        "exposure": exposure(L["offsets"], r, a, L["factor"])})
            for shape, v in row["exposure"].items():
                lpb = v["loss_per_break"]
                v["per_year"] = (None if lpb is None else (math.inf if math.isinf(lpb) else lpb * pred / years))
        sides[side] = row
    out = {"leg": leg, "era": era, "years": round(years, 3), "minutes": int(x.size), "anchors": int(anchors.size), "pip": pip,
           "minute_sd_pips": sig / pip, "real": real, "sequential": seq, "gauss": gauss, "shuffled": shuf, "ladder_card": lad["card"],
           "sides": sides, "cell_meta": {k: c["meta"][k] for k in ("n_files", "first_file", "last_file", "ticks", "span", "trips")},
           "seconds": round(time.time() - t0, 1)}
    os.makedirs(CACHE, exist_ok=True)
    with io.open(cell_json(leg, era), "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1, default=_json_default)
    log("[T-632] %s %s: %d anchors, %d trips, alpha_med real %s (span %s) seq %s gauss %s shuffled %s, %.0f s" % (
        leg, era, anchors.size, real["trips"], _f(real["alpha_med"], 2), _f(real["span"], 2), _f(seq["alpha_med"], 2),
        _f(gauss["alpha_med"], 2), _f(shuf["alpha_med"], 2), out["seconds"]))
    return out


def _json_default(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    raise TypeError(type(o))


def _f(v, nd=2):
    if v is None:
        return "-"
    if isinstance(v, float) and math.isinf(v):
        return "inf"
    return ("%." + str(nd) + "f") % v


def cells(legs=LIVE, eras=ERA_ORDER, force: bool = False, log=print) -> int:
    n = 0
    for leg in legs:
        for era in eras:
            if not force and os.path.exists(cell_json(leg, era)):
                continue
            run_cell(leg, era, log=log)
            n += 1
    return n


def load_cells(legs=LIVE, eras=ERA_ORDER) -> dict:
    out = {}
    for leg in legs:
        for era in eras:
            p = cell_json(leg, era)
            if os.path.exists(p):
                with io.open(p, encoding="utf-8") as f:
                    out[(leg, era)] = json.load(f)
    return out


# ============================================================================== scoring and report
def _hl(h: dict, s: str):
    v = h.get(s)
    return v["alpha"] if v else None


def rising(h: dict) -> bool | None:
    a1, a2, a5 = _hl(h, "0.01"), _hl(h, "0.02"), _hl(h, "0.05")
    if None in (a1, a2, a5):
        return None
    return a1 > a2 > a5


def vs_gauss(c: dict) -> str:
    """Where the real alpha_med sits against the Gaussian draws' alpha_med values: above all / below all / inside their range."""
    d = [v for v in c["gauss"].get("draw_alpha_med", []) if v is not None]
    a = c["real"]["alpha_med"]
    if not d or a is None:
        return "-"
    return "ABOVE all %d" % len(d) if a > max(d) else ("BELOW all %d" % len(d) if a < min(d) else "inside [%.2f, %.2f]" % (min(d), max(d)))


def score(C: dict, obs: dict) -> list:
    keys = [(l, e) for l in LIVE for e in ERA_ORDER if (l, e) in C]
    res = []
    n_in = sum(1 for k in keys if C[k]["real"]["alpha_med"] is not None and 1.5 <= C[k]["real"]["alpha_med"] <= 3.0)
    res.append(("P1", "HIT" if n_in >= 15 else "MISS", "alpha_med in [1.5, 3.0] on %d of %d cells (needs 15)" % (n_in, len(keys))))
    g_r = sum(1 for k in keys if rising(C[k]["gauss"]["hill"]))
    stab = sum(1 for k in keys if C[k]["real"]["span"] is not None and C[k]["real"]["span"] <= STABLE)
    res.append(("P2", "HIT" if (g_r >= 15 and stab >= 14) else "MISS",
                "Gaussian control rising with depth (alpha 1%% > 2%% > 5%%) on %d of %d cells (read as needing 15); real stable within 0.3 on %d of %d (needs 14)."
                " By the letter; the mechanism differs from the prediction's: the Gaussian walk's excursion tail is a power law of index"
                " 1 bent by the finite tape (self-test), not an exponential tail" % (g_r, len(keys), stab, len(keys))))
    d = [C[k]["shuffled"]["alpha_med"] - C[k]["real"]["alpha_med"] for k in keys
         if C[k]["shuffled"]["alpha_med"] is not None and C[k]["real"]["alpha_med"] is not None]
    n_up = sum(1 for v in d if v >= 0.5)
    res.append(("P3", "HIT" if n_up > len(keys) / 2 else "MISS", "shuffled alpha_med - real alpha_med >= 0.5 on %d of %d cells (needs a majority); median difference %s"
                % (n_up, len(keys), _f(float(np.median(d)) if d else None, 2))))
    low = []
    for l in LIVE:
        a_e, a_m = (C.get((l, "early")) or {}).get("real", {}).get("alpha_med"), (C.get((l, "mid")) or {}).get("real", {}).get("alpha_med")
        if a_e is not None and a_m is not None and a_m < a_e:
            low.append(l)
    res.append(("P4", "HIT" if len(low) >= 5 else "MISS", "alpha_med lower in mid than in early on %d of 7 legs (%s; needs 5)" % (len(low), " ".join(low) or "none")))
    pred = obs_h = 0.0
    for l in LIVE:
        for e in ("early", "mid"):
            c = C.get((l, e))
            if not c:
                continue
            for s in SIDES:
                pred += c["sides"][s].get("pred_episodes") or 0.0
                obs_h += ((obs.get(l) or {}).get(e) or {}).get(s, {}).get("hang365", 0)
    ratio = pred / obs_h if obs_h else None
    res.append(("P5", "HIT" if ratio is not None and 0.5 <= ratio <= 2.0 else "MISS",
                "pooled history (early + mid, 7 legs, both sides): predicted episodes beyond reach %.1f against %d observed baskets of 365 days or more, ratio %s (needs 0.5..2.0)"
                % (pred, obs_h, _f(ratio, 2))))
    means = {}
    for l in LIVE:
        v = [C[(l, e)]["real"]["alpha_med"] for e in ERA_ORDER if (l, e) in C and C[(l, e)]["real"]["alpha_med"] is not None]
        if v:
            means[l] = float(np.mean(v))
    lowest = min(means, key=means.get) if means else None
    per_era = []
    for e in ERA_ORDER:
        v = {l: C[(l, e)]["real"]["alpha_med"] for l in LIVE if (l, e) in C and C[(l, e)]["real"]["alpha_med"] is not None}
        if v:
            per_era.append("%s %s" % (e, min(v, key=v.get)))
    res.append(("P6", "HIT" if lowest and lowest != "GBPCAD" else "MISS",
                "lowest mean alpha_med over the three eras: %s (%s); lowest per era: %s" % (lowest, _f(means.get(lowest), 2) if lowest else "-", ", ".join(per_era))))
    return res


def render(C: dict, obs: dict) -> str:
    L = ["T-632 TAIL PASSPORT OF THE LIVE LEGS: ONE-WAY EXCURSION TAIL INDEX, CONTROLS, CHAMPION LADDER REACH, VALIDATION (zero engine)",
         "ПРОИСХОЖДЕНИЕ: scripts/t632_tail_passport.py --report, %s; minute mids of scripts/t631_samples.py (t584 grids: Dukascopy ticks "
         "D:/Nevod_tick_cache_duka_hist for early 2010-05-20..2014-12-01 and mid 2015-01-20..2022-05-01, the Robo tape D:/Nevod_tick_cache for "
         "ours 2022-06-01..2026-07-15); excursion = scripts/reach_requirement.py rule (reversal threshold 0 pips = 0 base steps: a trip ends "
         "only back at its anchor), hourly anchors walked on the minute path; Hill = reach_requirement.hill_tail (k >= 20) at top 1/2/5 percent, "
         "block bootstrap 30-day blocks x %d; reach = reach_requirement.ladder_reach_pips on the T-629 control cards (run ids = the era "
         "documents'); validation = scripts/t629_side_burden.load documents (logs/t485_hist, T215 robo control cards)." % (time.strftime("%Y-%m-%d %H:%M"), REPS),
         ""]
    L.append("THE YARDSTICK. For any driftless martingale the excursion tail index is 1 at moderate depth (gambler's ruin: P(trip reaches m)")
    L.append("~ delta / m), whatever the shape of the single moves; deeper, the finite tape bends the tail and Hill rises with depth on a fair")
    L.append("walk too. So the Gaussian control of the SAME length (g columns, median of %d draws) is the yardstick, not the number 1." % DRAWS)
    L.append("")
    L.append("1. TAIL INDEX PER LEG AND ERA (hourly anchors; alpha at top 1 / 2 / 5 percent, the 5-95 block-bootstrap band of alpha_med,")
    L.append("   the span across cut-offs; the controls on the same anchors; the sequential reach_requirement walk as the definitional reference)")
    L.append("%-7s %-5s %6s %6s %6s %6s %6s %13s %5s | %6s %6s %6s %5s | %6s %6s %6s %5s | %5s %6s | %s" % (
        "leg", "era", "trips", "a1%", "a2%", "a5%", "a_med", "band", "span", "g1%", "g2%", "g5%", "g_med", "s1%", "s2%", "s5%", "s_med", "seqN", "seq_a", "vs gauss draws"))
    for l in LIVE:
        for e in ERA_ORDER:
            c = C.get((l, e))
            if not c:
                L.append("%-7s %-5s (no cell)" % (l, e))
                continue
            r, g, s, q = c["real"], c["gauss"], c["shuffled"], c["sequential"]
            band = r.get("band", {}).get("alpha_med")
            L.append("%-7s %-5s %6d %6s %6s %6s %6s %13s %5s | %6s %6s %6s %5s | %6s %6s %6s %5s | %5s %6s | %s" % (
                l, e, r["trips"], _f(_hl(r["hill"], "0.01")), _f(_hl(r["hill"], "0.02")), _f(_hl(r["hill"], "0.05")), _f(r["alpha_med"]),
                ("[%s, %s]" % (_f(band[0]), _f(band[1]))) if band else "-", _f(r["span"]),
                _f(_hl(g["hill"], "0.01")), _f(_hl(g["hill"], "0.02")), _f(_hl(g["hill"], "0.05")), _f(g["alpha_med"]),
                _f(_hl(s["hill"], "0.01")), _f(_hl(s["hill"], "0.02")), _f(_hl(s["hill"], "0.05")), _f(s["alpha_med"]),
                str(q["trips"]), _f(q["alpha_med"]), vs_gauss(c)))
    vg = [vs_gauss(C[k]).split(" ")[0] for k in C]
    L.append("   real alpha_med against the 5 Gaussian draws of the same length: ABOVE all %d, inside %d, BELOW all %d of %d cells"
             % (vg.count("ABOVE"), vg.count("inside"), vg.count("BELOW"), len(vg)))
    L.append("   cut-offs (pips, real): " + "; ".join("%s %s %s" % (l, e[:1], "/".join(_f(C[(l, e)]["real"]["hill"][k]["cut_at"], 0) for k in ("0.01", "0.02", "0.05") if k in C[(l, e)]["real"]["hill"]))
                                            for l in LIVE for e in ERA_ORDER if (l, e) in C))
    L.append("")
    L.append("2. THE PASSPORT PER SIDE (a BUY ladder breaks on a DOWN trip, a SELL ladder on an UP one). reach in pips and in base steps;")
    L.append("   beyond = episodes on the tape (overlapping trips merged) beyond reach; pred = Hill-extrapolated episodes from the deepest cut")
    L.append("   (band from the alpha band); P(yr) = chance of a break within a year; E[travel|beyond] = reach x a/(a-1); OBSERVED = the era")
    L.append("   document's baskets of that side opened in the window: at max knees / lived 365 days or more")
    L.append("%-7s %-5s %-4s %6s %5s %6s %7s %6s %15s %6s %16s | %5s %5s" % (
        "leg", "era", "side", "reach", "steps", "beyond", "cut", "pred", "pred band", "P(yr)", "E[travel|beyond]", "maxK", "1y+"))
    for l in LIVE:
        for e in ERA_ORDER:
            c = C.get((l, e))
            if not c:
                continue
            for sd in SIDES:
                v = c["sides"][sd]
                ob = ((obs.get(l) or {}).get(e) or {}).get(sd) or {}
                pb = v.get("pred_band")
                L.append("%-7s %-5s %-4s %6.0f %5.1f %6d %7s %6s %15s %6s %16s | %5s %5s" % (
                    l, e, sd, v["reach"], v["reach_steps"], v["episodes_beyond"], ("%s@%s" % (_f(v.get("cut_pips"), 0), v.get("cut_share", "-"))),
                    _f(v.get("pred_episodes"), 1), ("[%s, %s]" % (_f(pb[0], 1), _f(pb[1], 1))) if pb else ("tape: reach<cut" if v.get("pred_kind") == "emp" else "-"), _f(v.get("p_year"), 2),
                    _f(v.get("e_travel"), 0), ob.get("maxknee", "-"), ob.get("hang365", "-")))
    L.append("   per era, all 7 legs x 2 sides (reference sums; the verdict is per row): predicted / tape episodes / max-knee baskets / 1y+ baskets")
    for e in ERA_ORDER:
        pr = tp = mk = hy = 0.0
        for l in LIVE:
            c = C.get((l, e))
            if not c:
                continue
            for sd in SIDES:
                pr += c["sides"][sd].get("pred_episodes") or 0.0
                tp += c["sides"][sd]["episodes_beyond"]
                ob = ((obs.get(l) or {}).get(e) or {}).get(sd) or {}
                mk += ob.get("maxknee", 0)
                hy += ob.get("hang365", 0)
        L.append("     %-5s %6.1f / %3d / %3d / %3d" % (e, pr, tp, mk, hy))
    rows = [(c["sides"][sd].get("pred_episodes") or 0.0, ((obs.get(l) or {}).get(e) or {}).get(sd, {}).get("maxknee", 0))
            for (l, e), c in C.items() for sd in SIDES]
    w2 = sum(1 for p, m in rows if (p == 0 and m == 0) or (p > 0 and m > 0 and 0.5 <= p / m <= 2.0))
    zero_m = sum(1 for p, m in rows if m == 0)
    L.append("   rows where predicted episodes are within x2 of the max-knee baskets: %d of %d (%d rows had no max-knee basket; a row with"
             " both zero counts as within)" % (w2, len(rows), zero_m))
    L.append("")
    L.append("3. ANALYTIC TAIL EXPOSURE OF THREE LADDER SHAPES on the champion's own levels, total lot = 1: o_bar = lot-weighted mean level")
    L.append("   offset (pips); loss per break = E[travel|beyond] - o_bar; per year = predicted episodes per year x loss per break (pips x lot)")
    L.append("%-7s %-5s %-4s | %8s %8s %8s | %10s %10s %10s | %9s %9s %9s" % (
        "leg", "era", "side", "obar_geo", "obar_flt", "obar_dec", "brk_geo", "brk_flat", "brk_dec", "yr_geo", "yr_flat", "yr_dec"))
    for l in LIVE:
        for e in ERA_ORDER:
            c = C.get((l, e))
            if not c:
                continue
            for sd in SIDES:
                x = c["sides"][sd].get("exposure")
                if not x:
                    continue
                L.append("%-7s %-5s %-4s | %8.0f %8.0f %8.0f | %10s %10s %10s | %9s %9s %9s" % (
                    l, e, sd, x["geometric"]["o_bar"], x["flat"]["o_bar"], x["decreasing"]["o_bar"],
                    _f(x["geometric"]["loss_per_break"], 0), _f(x["flat"]["loss_per_break"], 0), _f(x["decreasing"]["loss_per_break"], 0),
                    _f(x["geometric"]["per_year"], 0), _f(x["flat"]["per_year"], 0), _f(x["decreasing"]["per_year"], 0)))
    L.append("")
    L.append("4. PREDICTIONS (registered 02.11.2026 before any number; docs/tasks.yaml T-632 predict_1102)")
    for (pid, p, text), (pid2, word, why) in zip(PRED, score(C, obs)):
        L.append("  (%s) p=%.2f %s" % (pid, p, text))
        L.append("       -> %s: %s" % (word, why))
    L.append("")
    L.append("5. LIMITS")
    L.append("  ГРАНИЦА КОРПУСА: three eras are three observations per leg, and the seven legs share currencies and dates; hourly anchors overlap,")
    L.append("    so the trips are dependent - the band is a 30-day block bootstrap, the trip count is not the number of independent draws.")
    L.append("  ГРАНИЦА КОРПУСА: the minute grid keeps the minute's LAST mid, not its range, so a trip's extreme inside a minute is missed (a peak")
    L.append("    is short by less than one minute's range) and a return inside a minute that does not show at its end is missed too.")
    L.append("  ГРАНИЦА КОРПУСА: the Hill extrapolation from the cut to the reach is a model; section 2 tests it against the documents, it is")
    L.append("    not fitted to them.")
    L.append("  DEBT T-629: the observed counts of era ours come from the T215 robo control card run on older cores (T-629 restates that era on the")
    L.append("    paid control run); the history eras are the logs/t485_hist runs of the same run ids.")
    return "\n".join(L) + "\n"


def to_json(C: dict, obs: dict) -> dict:
    return {"cells": {"%s_%s" % k: v for k, v in C.items()}, "observed": obs,
            "scores": [{"id": a, "word": b, "why": c} for a, b, c in score(C, obs)], "built": time.strftime("%Y-%m-%d %H:%M")}


# ============================================================================== self-test
def self_test() -> int:
    import reach_requirement as RR
    fails = []

    def check(ok, what):
        print(("  ok   " if ok else "  FAIL ") + what)
        if not ok:
            fails.append(what)

    rng = np.random.default_rng(7)
    # Hill on a Pareto sample with alpha 1.5: every cut-off within 0.15
    par = (1.0 - rng.random(40000)) ** (-1.0 / 1.5)
    h = hill(par)
    check(all(abs(h[s]["alpha"] - 1.5) < 0.15 for s in h) and len(h) == 3, "Hill: a Pareto(1.5) sample reads 1.5 at top 1/2/5 percent (%s)"
          % ", ".join("%.2f" % h[s]["alpha"] for s in sorted(h)))
    check(alpha_span(h) < STABLE, "Hill: the Pareto sample is stable across cut-offs (span < 0.3)")
    # an exponential tail: Hill RISES with depth
    ex = rng.exponential(1.0, 40000)
    he = hill(ex)
    check(rising(he) is True, "Hill: an exponential tail reads higher the deeper the cut (%s)" % ", ".join("%.2f" % he[s]["alpha"] for s in sorted(he)))
    # next_le / next_ge / range extremes against brute force, with ties
    y = np.round(np.cumsum(rng.normal(0, 1, 3000)))
    nle, nge = next_le(y), next_ge(y)
    ok = True
    for i in range(0, 3000, 7):
        k = next((k for k in range(i + 1, 3000) if y[k] <= y[i]), 3000)
        k2 = next((k for k in range(i + 1, 3000) if y[k] >= y[i]), 3000)
        ok &= (nle[i] == k) and (nge[i] == k2)
    check(ok, "walk: next_le / next_ge equal the brute-force search (ties included)")
    R = RangeExt(y, block=16)
    ok = all(abs(R.max(a, b) - y[a:b + 1].max()) < 1e-12 and abs(R.min(a, b) - y[a:b + 1].min()) < 1e-12
             for a, b in [tuple(sorted(rng.integers(0, 3000, 2))) for _ in range(400)])
    check(ok, "walk: the block range max / min equal numpy over the slice")
    # the anchored walk is the reach_requirement walk, anchor by anchor
    anchors = np.arange(0, 2990, 13)
    tr = anchor_trips(y, anchors)
    ok, n_cmp = True, 0
    got = {int(a): (int(d), int(e), float(p)) for a, d, e, p in zip(tr["anchor"], tr["dir"], tr["end"], tr["peak"])}
    for i in anchors.tolist():
        pk, dr, st, en = RR.excursion_trips(y[i:], y[i:], y[i:])
        first = None if (pk.size == 0 or st[0] != 0) else (int(dr[0]), int(en[0]) + i, float(pk[0]))
        ok &= (got.get(i) == first)
        n_cmp += 1
    check(ok, "walk: anchor_trips equals reach_requirement.excursion_trips started at each of %d anchors (side, end, peak)" % n_cmp)
    # gambler's ruin: hourly anchors on a fair Gaussian walk read alpha near 1 at the moderate (top 5 percent) cut; deeper the finite
    # tape bends the tail and the deep cuts are noisy (seeds 7 / 8 / 9 give top-1 percent 1.74 / 1.96 / 0.82, top-5 1.14 / 1.22 / 1.00)
    g = 1.0 + np.cumsum(rng.normal(0, 1e-4, 300000))
    gt = anchor_trips(g, np.arange(59, g.size, 60))
    hg = hill(gt["peak"])
    check(0.8 < hg["0.05"]["alpha"] < 1.35, "yardstick: a fair Gaussian walk's excursion tail index is near 1 at the top-5 percent cut (%s)"
          % ", ".join("%.2f" % hg[s]["alpha"] for s in sorted(hg)))
    # a reverting (OU) path reads a much thinner tail
    ou = np.zeros(300000)
    phi = 0.5 ** (1.0 / 200.0)
    eps = rng.normal(0, 1e-4, ou.size)
    for i in range(1, ou.size):
        ou[i] = phi * ou[i - 1] + eps[i]
    ho = hill(anchor_trips(ou, np.arange(59, ou.size, 60))["peak"])
    check((alpha_med(ho) or 0) > (alpha_med(hg) or 0) + 1.0, "yardstick: an OU path (half-life 200 steps) reads alpha above the fair walk by more than 1 (%.2f vs %.2f)"
          % (alpha_med(ho) or 0, alpha_med(hg) or 0))
    # block bootstrap: the band holds the point estimate
    bb = block_boot(par, np.arange(par.size) * 60, reps=60)
    check(bb.get("0.05") and bb["0.05"][0] <= h["0.05"]["alpha"] <= bb["0.05"][1], "bootstrap: the 5-95 band of the top-5 percent alpha holds the point estimate")
    # episodes and the extrapolation
    trips = {"dir": np.array([1, 1, 1, -1, -1, 1]), "anchor": np.array([0, 3, 12, 20, 25, 50]), "end": np.array([10, 8, 20, 30, 40, 60]),
             "peak": np.array([5.0, 6.0, 7.0, 9.0, 1.0, 8.0])}
    check(episodes(trips, 1, 4.0) == 3 and episodes(trips, -1, 4.0) == 1 and episodes(trips, 1, 6.5) == 2 and episodes(trips, 1, 9.0) == 0,
          "episodes: overlapping trips of a side above the level are one episode ([0,10] holds [3,8]; [12,20] and [50,60] are separate)")
    check(e_travel(100.0, 2.0) == 200.0 and math.isinf(e_travel(100.0, 1.0)) and math.isinf(e_travel(100.0, 0.8)),
          "E[travel | beyond reach] = reach x a/(a-1), infinite at a <= 1")
    offs = [0.0, 10.0, 20.0, 30.0]
    xp = exposure(offs, 40.0, 2.0, 2.0)
    check(abs(xp["flat"]["o_bar"] - 15.0) < 1e-9 and xp["geometric"]["o_bar"] > xp["flat"]["o_bar"] > xp["decreasing"]["o_bar"],
          "shapes: flat o_bar = the mean offset; geometric sits deeper, decreasing shallower")
    check(abs(xp["flat"]["loss_per_break"] - (80.0 - 15.0)) < 1e-9 and xp["geometric"]["loss_per_break"] < xp["decreasing"]["loss_per_break"],
          "shapes: loss per break = E[travel] - o_bar; per unit total lot the geometric ladder loses least at a break")
    check(abs(shape_lots(4, 2.0, "geometric").sum() - 1.0) < 1e-12 and abs(shape_lots(4, 2.0, "geometric")[3] / shape_lots(4, 2.0, "geometric")[0] - 8.0) < 1e-9,
          "shapes: lots normalized to 1, geometric ratio = factor per knee")
    check(list(hourly_anchors(np.array([0, 1, 59, 60, 61, 125]))) == [2, 4, 5], "anchors: the last grid minute of each clock hour")
    # scoring on fake cells
    fake = {}
    for i, l in enumerate(LIVE):
        for j, e in enumerate(ERA_ORDER):
            a = 2.0 if l != "GBPCAD" else 1.6
            hh = {"0.01": {"alpha": a + 0.1}, "0.02": {"alpha": a}, "0.05": {"alpha": a - 0.1}}
            gg = {"0.01": {"alpha": 1.3}, "0.02": {"alpha": 1.1}, "0.05": {"alpha": 1.0}}
            fake[(l, e)] = {"real": {"alpha_med": a - (0.1 if e == "mid" else 0.0), "span": 0.2, "hill": hh},
                            "gauss": {"hill": gg}, "shuffled": {"alpha_med": a + 0.6},
                            "sides": {"buy": {"pred_episodes": 1.0}, "sell": {"pred_episodes": 1.0}}}
    obs = {l: {e: {"buy": {"hang365": 1}, "sell": {"hang365": 1}} for e in ERA_ORDER} for l in LIVE}
    sc = dict((a, b) for a, b, _c in score(fake, obs))
    check(sc == {"P1": "HIT", "P2": "HIT", "P3": "HIT", "P4": "HIT", "P5": "HIT", "P6": "MISS"},
          "scoring: a fake world built to hit P1-P5 and to make GBPCAD the lowest scores exactly so (%s)" % sc)
    print("T-632 self-test: %s (%d failed)" % ("PASS" if not fails else "FAIL", len(fails)))
    return 0 if not fails else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--cells", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--legs", default=",".join(LIVE))
    ap.add_argument("--eras", default=",".join(ERA_ORDER))
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--write", default=None)
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    legs = [s for s in a.legs.split(",") if s]
    eras = [e for e in a.eras.split(",") if e]
    if a.cells:
        n = cells(legs, eras, force=a.force, log=lambda s: print(s, flush=True))
        print("[T-632] computed %d cells" % n, flush=True)
    if a.report:
        C = load_cells()
        obs = observed(log=lambda s: None)
        txt = render(C, obs)
        print(txt)
        if a.write:
            out = a.write if os.path.isabs(a.write) else os.path.join(ROOT, a.write)
            io.open(out, "w", encoding="utf-8", newline="\n").write(txt)
            with io.open(os.path.splitext(out)[0] + ".json", "w", encoding="utf-8", newline="\n") as f:
                json.dump(to_json(C, obs), f, indent=1, default=_json_default, ensure_ascii=False)
            print("[T-632] written %s and .json" % out)
    if not (a.cells or a.report):
        ap.print_help()
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
