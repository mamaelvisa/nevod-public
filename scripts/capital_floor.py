# -*- coding: utf-8 -*-
"""T38: canonical capital-floor estimation + floor/efficiency report.

CANONICAL FUNCTIONS (design for reuse - the T60 composition judge and the
future launch guard import from here):

  floor_estimate(floating_curve, margin=..., reserve_rule=..., reserve_mult=...)
      The 10.08 method as referenced in the STATE.md 11.08 header:
          floor = (|worst floating minimum| + margin component) x reserve_mult
      The margin component depends on reserve_rule:
        "so50" (PROJECT DEFAULT, operator decision 2026-08-11) - half the
            margin peak: equity at the worst hour sits exactly on the 50%
            stop-out line. Reproduces the published 4-leg reference
            ((4641 + 677*0.5) x 1.25 = 6225 ~ the "$6200" of STATE 11.08).
            It answers the question the floor is FOR - "what deposit
            survives the worst hour seen" - and not the softer "what
            deposit keeps free margin positive there".
        "margin_full" - full margin peak: free margin stays positive at
            the worst hour, so the ladder could still add orders. Same
            curve, a stricter question, ~7% higher ((4641 + 677) x 1.25 =
            6648). Kept because the T60 judge and the Alfa verdict were
            computed with it - a number quoted from those must say so.
        a float w - w x margin peak (custom weight);
        a callable f(fmin_abs, margin_peak) -> base (custom rule).
      The two published references disagreed (~6200 vs 6648) until the
      default was pinned; every result now carries reserve_rule in its
      label, so a mixed comparison is visible instead of silent.

  floor_worst_dd(worst_dd) - the simpler scripts/xau_phase1.py variant:
      worst OBSERVED drawdown x 1.25, no margin term. Kept for
      comparability with Phase 0/1 gold numbers (floor_est $312k etc).

MEASURED CORRECTION TO THE so50 DESCRIPTION (T-403, 2026-09-21). The line
above says equity at the worst hour "sits exactly on the 50% stop-out line".
That holds only while the margin peak is comparable to the floating drawdown,
as in the published 4-leg reference (677 against 4641, i.e. 15%). At leverage
1:500 on our FX baskets it is not: the margin peak is 7-10% of the floating
drawdown (816 vs -8677, 1177 vs -12351, 2156 vs -32665), and the two extrema
fall 260, 123 and 1 days apart. Measured worst margin LEVEL at capital equal
to the floor: 385%, 393% and 443% - eight to nine times away from the stop-out
line, not on it. So at this leverage the floor is effectively
1.25 x |worst floating|, and what it buys is a positive equity with a quarter
of the drawdown to spare, NOT proximity to the broker's liquidation level.
The arithmetic below is unchanged and still the project default; only its
justification is restated. Evidence: docs/reports/T403_withdrawable.txt.

HONESTY (task's ОГОВОРКА, applies to BOTH variants): the worst observed
point of ONE realized path UNDERESTIMATES the tail. Cross-checking with
the T4 block bootstrap is FUTURE work; until then every floor printed
here is a lower-bound-flavoured estimate, not a guarantee.

SAMPLE PROVENANCE (T-024, 2026-08-15). A floor is a TAIL statistic, so
the number is meaningless without the sample behind it: "floor 122 799 by
18 quarters 2022-01..2026-07" and "floor 35 041 by 9 folds 2023-12..
2026-06 with a hole" are different claims that used to print identically.
The gold gate quoted the second and was 3.5x under the first - not a
method error, a SAMPLE error: the walk-forward folds never covered
2022 at all and skip 2025-12..2026-03, the exact quarter holding the
-97 702 floating minimum. So every FloorEstimate now carries n_obs /
obs_kind / coverage / gaps, `sample_text()` renders them, and no caller
may print a floor without printing its sample. `floor_from_windows()` is
the canonical way to build one from per-window observations (the quarter
census / floor_ab rows), and `pick_widest()` is the rule that chooses
between competing samples: MORE OBSERVATIONS BEAT FRESHER OBSERVATIONS,
because a run that missed the bad quarter quotes a floor never tested.

REPORT (offline half of T38):
  python -X utf8 scripts/capital_floor.py
writes run_catalog/T38_FLOOR/report.txt + floors.json: per accepted leg
(4-leg basket + AUDCAD + GBPCHF) and the gold T42 champions - estimated
floor, deploy-honest OOS income, income per dollar of floor (the T38
comparison metric) and income per dollar at the shared $10k / $1M
deposits for contrast, plus the motivating "kamikaze" gap of gold judged
at $10k. Data: deploy-honest champion (FIRST entry of is_top per fold in
wf_state.json) and its <fold>_OOS_curves/<run_id>.json hourly curves.
The launch-guard (code that refuses to start a campaign below the
estimated floor without an explicit flag) touches live campaign paths and
is deliberately NOT here - see the design sketch in the report.
"""
from __future__ import annotations

import argparse
import json
import os
from dataclasses import dataclass, asdict
from datetime import datetime

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DEFAULT_RESERVE_MULT = 1.25   # the x1.25 safety of the 10.08 method
XAU_PHASE1_SAFETY = 1.25      # FLOOR_SAFETY of scripts/xau_phase1.py

# Accepted legs per the STATE.md 09-11.08 header (same as the T60 judge).
BASKET4 = ["T3_EURCAD", "T3_USDCAD", "T3_GBPUSD", "T13R_GBPJPY"]
SOLO_ACCEPTED = ["T36_AUDCAD", "T36_GBPCHF"]
GOLD_RUN = "T42_XAUUSD_1M"

# Historical motivating incident (task text): gold ran as a 4th leg at a
# $10k deposit while its Phase-1 floor estimate was $312k.
PHASE1_GOLD_FLOOR = 312_000.0
KAMIKAZE_DEPOSIT = 10_000.0

_EPS = 1e-9


@dataclass
class FloorEstimate:
    """One floor estimate with its full provenance (no silent knobs)."""
    fmin: float           # worst (most negative) floating point, <= 0
    margin_peak: float    # peak of the margin series / const used
    margin_source: str    # "data" | "const" | "none"
    reserve_rule: str     # label of the rule applied
    reserve_mult: float
    base: float           # |fmin| + margin component, before the multiplier
    floor: float          # final estimate
    # --- sample provenance (T-024): a floor without its sample is a number
    # nobody can either believe or disbelieve.
    n_obs: int | None = None      # independent observations behind the tail
    obs_kind: str = "наблюдениям"  # dative plural: "по 18 кварталам"
    coverage: list | None = None  # [from, to] ISO dates actually covered
    gaps: int = 0                 # holes inside that coverage

    def as_dict(self) -> dict:
        return asdict(self)

    def sample_text(self) -> str:
        """The half of the estimate that used to be missing, in Russian.

        A caller that prints `floor` and not this is exactly the failure
        T-024 was opened for, so it is deliberately loud when n_obs is
        absent: "выборка НЕ УКАЗАНА" reads as a defect, not as a detail.
        """
        if not self.n_obs:
            return "ВЫБОРКА НЕ УКАЗАНА"
        span = (f", охват {self.coverage[0]}..{self.coverage[1]}"
                if self.coverage else "")
        gap = f", разрывов внутри охвата {self.gaps}" if self.gaps else ""
        return f"по {self.n_obs} {self.obs_kind}{span}{gap}"


def _margin_peak(margin, margin_const):
    """(peak, source) from a series (NaN-tolerant) or a scalar fallback."""
    if margin is not None:
        arr = np.asarray(
            [np.nan if v is None else float(v) for v in np.ravel(margin)],
            dtype=np.float64)
        if arr.size and np.isfinite(arr).any():
            return float(np.nanmax(arr)), "data"
    if margin_const is not None:
        return float(margin_const), "const"
    return 0.0, "none"


def floor_estimate(floating_curve, margin=None, *, margin_const=None,
                   reserve_rule="so50",
                   reserve_mult: float = DEFAULT_RESERVE_MULT,
                   n_obs: int | None = None,
                   obs_kind: str = "наблюдениям",
                   coverage=None, gaps: int = 0,
                   ) -> FloorEstimate:
    """Canonical 10.08 capital floor of one floating curve.

    floating_curve : sequence of hourly floating minima (may hold None/NaN).
    margin         : optional matching series of margin_close values.
    margin_const   : scalar margin used when the series is absent/empty.
    reserve_rule   : "margin_full" | "so50" | float weight | callable
                     f(fmin_abs, margin_peak) -> base.
    reserve_mult   : the x1.25 safety multiplier of the 10.08 method.
    n_obs/obs_kind/coverage/gaps : sample provenance, carried through
                     untouched (T-024). They change no arithmetic - they
                     make the estimate quotable.

    A curve that never goes negative needs no drawdown capital: fmin is
    clamped to <= 0. An empty / all-NaN curve raises ValueError (loudly:
    "no data" must never look like "no drawdown", the T15 lesson).
    """
    arr = np.asarray(
        [np.nan if v is None else float(v) for v in np.ravel(floating_curve)],
        dtype=np.float64)
    if arr.size == 0 or not np.isfinite(arr).any():
        raise ValueError("floor_estimate: empty or all-NaN floating curve")
    fmin = min(0.0, float(np.nanmin(arr)))
    peak, source = _margin_peak(margin, margin_const)
    if callable(reserve_rule):
        base = float(reserve_rule(abs(fmin), peak))
        label = getattr(reserve_rule, "__name__", "callable")
    elif reserve_rule == "margin_full":
        base = abs(fmin) + peak
        label = "margin_full"
    elif reserve_rule == "so50":
        base = abs(fmin) + 0.5 * peak
        label = "so50"
    elif isinstance(reserve_rule, (int, float)) and not isinstance(
            reserve_rule, bool):
        base = abs(fmin) + float(reserve_rule) * peak
        label = f"margin_x{float(reserve_rule):g}"
    else:
        raise ValueError(f"floor_estimate: unknown reserve_rule "
                         f"{reserve_rule!r}")
    if reserve_mult <= 0:
        raise ValueError("floor_estimate: reserve_mult must be positive")
    return FloorEstimate(fmin=fmin, margin_peak=peak, margin_source=source,
                         reserve_rule=label, reserve_mult=float(reserve_mult),
                         base=base, floor=base * float(reserve_mult),
                         n_obs=(None if n_obs is None else int(n_obs)),
                         obs_kind=obs_kind,
                         coverage=(list(coverage) if coverage else None),
                         gaps=int(gaps))


# --------------------------------------------------------------------------
# Sample-aware construction (T-024). One observation = one closed window.
# --------------------------------------------------------------------------

def window_coverage(windows) -> tuple[list | None, int]:
    """([earliest_from, latest_to], holes) of a list of (from, to) pairs.

    A hole is any place where the sorted chain of windows does not touch:
    the T42 gold walk-forward runs fold7 to 2025-12-01 and picks up again
    at 2026-03-01, so its "9 folds" silently exclude the single worst
    quarter the census knows about. One number, printed, kills that class
    of surprise. Overlapping windows are not holes.
    """
    ws = sorted((str(a), str(b)) for a, b in windows if a and b)
    if not ws:
        return None, 0
    holes = 0
    edge = ws[0][1]
    for a, b in ws[1:]:
        if a > edge:
            holes += 1
        edge = max(edge, b)
    return [ws[0][0], max(b for _, b in ws)], holes


def floor_from_windows(rows, *, reserve_rule="so50",
                       reserve_mult: float = DEFAULT_RESERVE_MULT,
                       obs_kind: str = "кварталам",
                       floating_key: str = "worst_floating",
                       margin_key: str = "margin_peak") -> FloorEstimate:
    """Canonical floor over a SAMPLE OF WINDOWS, sample provenance included.

    rows: dicts carrying "window": [from, to] plus a worst floating value
    and (optionally) a margin peak - the row shape written by
    scripts/floor_ab.py, scripts/wf_floor_oos.py and the quarter census.
    Rows with an "error", or without a floating value, are dropped and do
    NOT count as observations: a failed quarter is not a calm quarter.

    Deliberately NOT an intersection of anything. floor_ab.py used to
    judge every arm on the windows COMMON to all arms, so adding a third,
    still-incomplete arm silently shortened the sample of the other two
    and took the worst quarter out with it (measured 2026-08-15: gold base
    122 799 on its own 18 quarters against 94 926 on the 15 common ones,
    levels40 286 952 against 23 730 - a factor of 12). Comparing arms
    needs a common set; ESTIMATING A FLOOR needs everything the arm saw.
    """
    good = [r for r in rows
            if not r.get("error") and r.get(floating_key) is not None]
    if not good:
        raise ValueError("floor_from_windows: no usable observations")
    fl = [float(r[floating_key]) for r in good]
    mg = [float(r[margin_key]) for r in good if r.get(margin_key) is not None]
    coverage, gaps = window_coverage(
        [tuple(r.get("window") or (None, None)) for r in good])
    return floor_estimate([min(fl)], margin_const=(max(mg) if mg else 0.0),
                          reserve_rule=reserve_rule,
                          reserve_mult=reserve_mult,
                          n_obs=len(good), obs_kind=obs_kind,
                          coverage=coverage, gaps=gaps)


#: filename every floor-producing driver drops next to its report so the
#: launch gate can read a WIDER sample than the walk-forward curves it
#: happens to find. A tool nothing calls is the same as no tool.
FLOOR_SAMPLE_FILE = "floor.json"


def load_floor_samples(catalog_root: str, symbol: str) -> list[dict]:
    """Every published floor sample of one symbol, newest file first."""
    import glob as _glob
    sym = str(symbol).upper()
    out = []
    for path in _glob.glob(os.path.join(catalog_root, "*",
                                        FLOOR_SAMPLE_FILE)):
        try:
            with open(path, encoding="utf-8") as fh:
                doc = json.load(fh)
            mtime = os.path.getmtime(path)
        except (OSError, ValueError):
            continue
        if str(doc.get("symbol", "")).upper() != sym:
            continue
        for entry in doc.get("floors") or []:
            rec = dict(entry)
            rec.setdefault("run", os.path.basename(os.path.dirname(path)))
            rec["path"] = path
            rec["mtime"] = mtime
            rec["primary"] = bool(entry.get("arm") == doc.get("primary_arm"))
            out.append(rec)
    return sorted(out, key=lambda r: -r["mtime"])


def money_ascii(x: float) -> str:
    """ASCII-only money rendering (CLAUDE.md standing rule), space-grouped."""
    return f"{float(x):,.0f}".replace(",", " ")


def merge_floor_candidates(candidates) -> dict | None:
    """Choose between competing floor estimates of ONE symbol and say why.

    Lives here rather than in the launch gate on purpose: this is the only
    genuinely new decision T-024 introduced, and python_bridge/ was closed
    for writing when it was made, so the gate keeps a three-line
    delegation and the logic stays under test.

    The widest sample wins, and when a NARROWER candidate would have
    quoted a LOWER floor the winner's source string says so out loud -
    that gap (35 041 against 122 799 for gold) is the finding itself and
    must not vanish into the choice.
    """
    best = pick_widest(candidates)
    if best is None:
        return None
    weaker = [c for c in candidates
              if c is not best and c
              and float(c.get("floor") or 0.0) < float(best["floor"])]
    if not weaker:
        return best
    w = min(weaker, key=lambda c: float(c["floor"]))
    out = dict(best)
    out["source"] = (
        f"{out.get('source', '?')}; более узкая выборка "
        f"({w.get('sample') or 'без выборки'}) дала бы "
        f"{money_ascii(float(w['floor']))} $ - отвергнута как более бедная")
    out["rejected"] = {"floor": float(w["floor"]), "sample": w.get("sample"),
                       "run": w.get("run"), "n_obs": w.get("n_obs")}
    return out


def pick_widest(candidates):
    """The choosing rule, pure and testable: MORE OBSERVATIONS WIN.

    Order: n_obs desc, then fewer holes, then the deeper floor, then
    newer. Recency deliberately comes LAST - T-024 is exactly the case
    where the newest run carried the thinnest sample and its floor had
    never been tested against the worst quarter on record.
    """
    good = [c for c in candidates if c and c.get("floor") is not None]
    if not good:
        return None
    return max(good, key=lambda c: (int(c.get("n_obs") or 0),
                                    -int(c.get("gaps") or 0),
                                    float(c.get("floor") or 0.0),
                                    float(c.get("mtime") or 0.0)))


def floor_worst_dd(worst_dd: float,
                   safety: float = XAU_PHASE1_SAFETY) -> float:
    """The scripts/xau_phase1.py variant: worst observed drawdown x 1.25.

    worst_dd is a magnitude (xau_phase1 feeds max(equity_max_drawdown,
    initial_equity_drawdown_max)); a negative input is taken by absolute
    value so a raw floating minimum can be passed directly. No margin
    term - that is exactly why it under-shoots the canonical estimate.
    """
    return abs(float(worst_dd)) * float(safety)


def pct_per_month(total_income: float, months: float,
                  capital: float) -> float:
    """Income as % of capital per month (the comparison metric of T38)."""
    if months <= 0 or capital <= 0:
        return float("nan")
    return total_income / months / capital * 100.0


# --------------------------------------------------------------------------
# Report half: loaders (tolerant copy of the basket_composition_judge /
# basket_walk_forward pattern - deploy-honest champion = is_top[0]).
# --------------------------------------------------------------------------

def load_leg_curves(catalog: str, run: str) -> dict:
    """window_key -> {hours, fmin, margin, realized, run_id, fold} for the
    deploy-honest champion of each COMPLETE fold of one WF run. Incomplete
    folds (still computing) are skipped silently - same tolerance as the
    T60 judge, for the same reason (wave legs / gold folds still running).
    """
    out: dict = {}
    state_path = os.path.join(catalog, run, "wf_state.json")
    try:
        with open(state_path, encoding="utf-8") as fh:
            state = json.load(fh)
    except (OSError, ValueError):
        return out
    for fk, fold in sorted((state.get("folds") or {}).items()):
        oos = fold.get("oos") or []
        top = fold.get("is_top") or []
        if len(oos) != 2 or not top:
            continue
        rid = top[0].get("run_id")   # FIRST entry = deploy-honest champion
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
            "run_id": rid,
            "fold": fk,
        }
    return out


def months_of(windows) -> int:
    """Total calendar months covered by a list of (from, to) date strings."""
    total = 0
    for a, b in windows:
        da = datetime.strptime(a, "%Y-%m-%d")
        db = datetime.strptime(b, "%Y-%m-%d")
        total += (db.year - da.year) * 12 + (db.month - da.month)
    return total


def concat_curves(per_win: dict, key: str) -> np.ndarray:
    """Concatenate one field of all windows in sorted-window order."""
    parts = []
    for w in sorted(per_win):
        v = per_win[w][key]
        if v is not None:
            parts.append(v)
    return np.concatenate(parts) if parts else np.empty(0)


def joint_curves(legs: dict[str, dict]):
    """Align member legs on shared windows/hours and sum their curves.

    Same construction as the T60 judge's build_panel for one composition:
    hourly floating minima are summed (worst intra-hour moments treated as
    coincident - conservative), margins are summed. Returns
    (windows, fmin_sum, margin_sum, realized_total) or None when there are
    no shared windows.
    """
    names = list(legs)
    shared = set.intersection(*(set(legs[n]) for n in names)) if names else set()
    if not shared:
        return None
    fm_parts, mg_parts, realized = [], [], 0.0
    for w in sorted(shared):
        grid = legs[names[0]][w]["hours"]
        for n in names[1:]:
            grid = np.intersect1d(grid, legs[n][w]["hours"],
                                  assume_unique=True)
        fm = np.zeros(grid.shape)
        mg = np.zeros(grid.shape)
        for n in names:
            d = legs[n][w]
            idx = np.searchsorted(d["hours"], grid)
            fm += d["fmin"][idx]
            mg += (d["margin"][idx] if d["margin"] is not None
                   else np.full(grid.shape, np.nan))
        realized += sum(legs[n][w]["realized"] for n in names)
        fm_parts.append(fm)
        mg_parts.append(mg)
    return (sorted(shared), np.concatenate(fm_parts),
            np.concatenate(mg_parts), realized)


def leg_row(run: str, per_win: dict, deposits) -> dict:
    """All report numbers of one leg/run."""
    fm = concat_curves(per_win, "fmin")
    mg_parts = [per_win[w]["margin"] for w in sorted(per_win)
                if per_win[w]["margin"] is not None]
    mg = np.concatenate(mg_parts) if mg_parts else None
    total = sum(d["realized"] for d in per_win.values())
    months = months_of(list(per_win))
    coverage, gaps = window_coverage(list(per_win))
    prov = dict(n_obs=len(per_win), obs_kind="фолдам", coverage=coverage,
                gaps=gaps)
    est_full = floor_estimate(fm, mg, reserve_rule="margin_full", **prov)
    est_so50 = floor_estimate(fm, mg, reserve_rule="so50", **prov)
    dd_floor = floor_worst_dd(float(np.nanmin(fm))) if fm.size else float("nan")
    row = {
        "run": run,
        "folds": len(per_win),
        "months": months,
        "sample": est_so50.sample_text(),
        "coverage": coverage,
        "coverage_gaps": gaps,
        "total_oos_net_liq": total,
        "worst_floating_min": est_full.fmin,
        "margin_peak": est_full.margin_peak,
        "margin_source": est_full.margin_source,
        "floor_margin_full": est_full.floor,
        "floor_so50": est_so50.floor,
        "floor_worst_dd_x125": dd_floor,
        "income_per_floor_dollar": total / max(est_full.floor, _EPS),
        "pct_mo_on_floor": pct_per_month(total, months, est_full.floor),
        "pct_mo_on_floor_so50": pct_per_month(total, months, est_so50.floor),
    }
    for dep in deposits:
        row[f"pct_mo_at_{int(dep)}"] = pct_per_month(total, months, dep)
        row[f"income_per_dollar_at_{int(dep)}"] = total / dep
    return row


def gold_kamikaze(per_win: dict, deposit: float) -> dict:
    """The T38 motivating failure in numbers: gold judged at $10k."""
    folds = []
    hours_below = 0
    n_hours = 0
    first_breach = None
    for w in sorted(per_win):
        d = per_win[w]
        fmin_w = float(np.nanmin(d["fmin"]))
        breach = fmin_w <= -deposit
        below = d["fmin"] <= -deposit
        hours_below += int(np.nansum(below))
        n_hours += int(d["fmin"].size)
        if breach and first_breach is None:
            i = int(np.argmax(below))
            first_breach = datetime.utcfromtimestamp(
                int(d["hours"][i])).strftime("%Y-%m-%d %H:%M")
        folds.append({"fold": d["fold"], "window": list(w),
                      "run_id": d["run_id"], "oos_net_liq": d["realized"],
                      "floating_min": fmin_w,
                      "wiped_at_deposit": bool(breach)})
    return {
        "deposit": deposit,
        "folds": folds,
        "folds_wiped": sum(f["wiped_at_deposit"] for f in folds),
        "hours_below_deposit": hours_below,
        "n_hours": n_hours,
        "first_breach_utc": first_breach,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Т38 (оффлайн): капитальный пол и эффективность "
                    "капитала принятых ног и золота Т42")
    ap.add_argument("--catalog", default=os.path.join(ROOT, "run_catalog"))
    ap.add_argument("--legs", nargs="+", default=BASKET4 + SOLO_ACCEPTED)
    ap.add_argument("--basket", nargs="+", default=BASKET4,
                    help="ноги совместной строки (референс 4-ножки)")
    ap.add_argument("--gold", default=GOLD_RUN)
    ap.add_argument("--deposits", nargs="+", type=float,
                    default=[10_000.0, 1_000_000.0],
                    help="общие депозиты для контраста")
    ap.add_argument("--reserve-mult", type=float, default=DEFAULT_RESERVE_MULT)
    ap.add_argument("--out-dir",
                    default=os.path.join(ROOT, "run_catalog", "T38_FLOOR"))
    args = ap.parse_args(argv)

    runs = list(dict.fromkeys(args.legs + [args.gold]))
    curves = {run: load_leg_curves(args.catalog, run) for run in runs}
    missing = [r for r, d in curves.items() if not d]
    rows = [leg_row(r, d, args.deposits) for r, d in curves.items() if d]

    # joint 4-leg reference row
    joint_row = None
    basket_avail = {r: curves[r] for r in args.basket if curves.get(r)}
    if len(basket_avail) == len(args.basket):
        j = joint_curves(basket_avail)
        if j is not None:
            windows, jfm, jmg, jreal = j
            coverage, gaps = window_coverage(windows)
            prov = dict(n_obs=len(windows), obs_kind="общим окнам",
                        coverage=coverage, gaps=gaps)
            est_full = floor_estimate(jfm, jmg, reserve_rule="margin_full",
                                      reserve_mult=args.reserve_mult, **prov)
            est_so50 = floor_estimate(jfm, jmg, reserve_rule="so50",
                                      reserve_mult=args.reserve_mult, **prov)
            months = months_of(windows)
            joint_row = {
                "run": "СОВМЕСТНО 4-ножки",
                "members": args.basket,
                "folds": len(windows),
                "months": months,
                "sample": est_so50.sample_text(),
                "coverage": coverage,
                "coverage_gaps": gaps,
                "total_oos_net_liq": jreal,
                "worst_floating_min": est_full.fmin,
                "margin_peak": est_full.margin_peak,
                "margin_source": est_full.margin_source,
                "floor_margin_full": est_full.floor,
                "floor_so50": est_so50.floor,
                "floor_worst_dd_x125": floor_worst_dd(float(np.nanmin(jfm))),
                "income_per_floor_dollar": jreal / max(est_full.floor, _EPS),
                "pct_mo_on_floor": pct_per_month(jreal, months,
                                                 est_full.floor),
                "pct_mo_on_floor_so50": pct_per_month(jreal, months,
                                                      est_so50.floor),
            }
            for dep in args.deposits:
                joint_row[f"pct_mo_at_{int(dep)}"] = pct_per_month(
                    jreal, months, dep)
                joint_row[f"income_per_dollar_at_{int(dep)}"] = jreal / dep

    kamikaze = (gold_kamikaze(curves[args.gold], KAMIKAZE_DEPOSIT)
                if curves.get(args.gold) else None)

    # ---- write ----------------------------------------------------------
    os.makedirs(args.out_dir, exist_ok=True)
    payload = {
        "method": {
            "canonical": "(|worst floating min| + margin component) x "
                         f"{args.reserve_mult} (методика 10.08)",
            "reserve_rules": {
                "margin_full": "маржа целиком (арифметика судьи Т60 и "
                               "вердикта Альфы)",
                "so50": "0.5 маржи (линия стоп-аута 50%; ближе к ~6200 "
                        "из STATE 11.08)",
            },
            "xau_phase1_variant": "худшая наблюдавшаяся просадка x 1.25 "
                                  "(без маржи)",
            "caveat": "худшая точка ОДНОГО пройденного пути занижает "
                      "хвост; сверка блочным бутстрепом Т4 - будущая "
                      "работа",
        },
        "legs": rows,
        "joint_basket4": joint_row,
        "gold_kamikaze": kamikaze,
        "runs_without_curves": missing,
    }
    with open(os.path.join(args.out_dir, "floors.json"), "w",
              encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)

    # ---- Russian report --------------------------------------------------
    L: list[str] = []
    A = L.append
    A("Т38 (оффлайн-половина): капитальный пол как ось отбора")
    A("=" * 78)
    A("Методика пола (10.08): (|мин. плавающей| + маржа) x "
      f"{args.reserve_mult}; две трактовки маржи:")
    A("  margin_full - маржа целиком (так считает судья Т60 и вердикт "
      "Альфы);")
    A("  so50        - половина маржи (линия стоп-аута 50%; референс "
      "4-ножки")
    A("                даёт ~6225, что ближе к ~6200 из STATE 11.08).")
    A("Обе колонки ниже; закрепить ОДНУ как проектный дефолт - дневное "
      "решение.")
    A("Вариант xau_phase1: худшая наблюдавшаяся просадка x 1.25, без "
      "маржи.")
    A("ОГОВОРКА (обязательная): все полы - оценка по ОДНОМУ пройденному "
      "пути;")
    A("хвост занижен; сверка блочным бутстрепом Т4 - будущая работа.")
    A("")
    A("-" * 78)
    A("ЭФФЕКТИВНОСТЬ КАПИТАЛА (деплой-честный чемпион = is_top[0] "
      "каждого фолда):")
    A("")
    hdr = (f"  {'нога':<18}{'фолд':>5}{'мес':>4}{'доход $':>9}"
           f"{'fmin $':>8}{'маржа $':>8}{'пол $':>8}{'пол50 $':>8}"
           f"{'$/долл':>7}{'%/мес':>7}{'%/м@10k':>8}{'%/м@1M':>8}")
    A(hdr)
    all_rows = rows + ([joint_row] if joint_row else [])
    for r in sorted(all_rows, key=lambda x: -x["pct_mo_on_floor"]):
        A(f"  {r['run']:<18}{r['folds']:>5}{r['months']:>4}"
          f"{r['total_oos_net_liq']:>9.0f}{r['worst_floating_min']:>8.0f}"
          f"{r['margin_peak']:>8.0f}{r['floor_margin_full']:>8.0f}"
          f"{r['floor_so50']:>8.0f}{r['income_per_floor_dollar']:>7.2f}"
          f"{r['pct_mo_on_floor']:>7.2f}"
          f"{r.get('pct_mo_at_10000', float('nan')):>8.3f}"
          f"{r.get('pct_mo_at_1000000', float('nan')):>8.4f}")
    A("")
    A("  пол $ = margin_full; пол50 $ = so50; $/долл = доход на доллар "
      "пола (margin_full);")
    A("  %/мес = доход в % пола в месяц; %/м@10k и %/м@1M - тот же доход "
      "на ОБЩИХ депозитах.")
    A("")
    A("ВЫБОРКА ПОД КАЖДОЙ ОЦЕНКОЙ (Т-024: пол - хвостовая статистика, "
      "число без выборки")
    A("не значит ничего; разрыв внутри охвата = квартал, которого оценка "
      "не видела):")
    for r in sorted(all_rows, key=lambda x: -x["pct_mo_on_floor"]):
        A(f"  {r['run']:<20}{r.get('sample', 'ВЫБОРКА НЕ УКАЗАНА')}")
    if missing:
        A("  БЕЗ КРИВЫХ (пропущены): " + ", ".join(missing))
    A("")
    A("ЧТО ЛОМАЕТ ОБЩИЙ ДЕПОЗИТ: ранжирование по абсолютному доходу на "
      "общем")
    A("депозите не видит, СКОЛЬКО капитала нога реально держит под "
      "риском.")
    if rows:
        by_floor = sorted((r for r in rows), key=lambda x: -x["pct_mo_on_floor"])
        by_abs = sorted((r for r in rows), key=lambda x: -x["total_oos_net_liq"])
        A(f"  по доходу на общем депозите лидер: {by_abs[0]['run']} "
          f"({by_abs[0]['total_oos_net_liq']:.0f} $);")
        A(f"  по доходу на доллар СВОЕГО пола лидер: {by_floor[0]['run']} "
          f"({by_floor[0]['pct_mo_on_floor']:.2f} %/мес на полу).")
    A("")
    A("-" * 78)
    if kamikaze:
        A("МОТИВИРУЮЩИЙ ПРОВАЛ Т38 В ЧИСЛАХ: золото, суженное на $10k "
          "(камикадзе-режим)")
        A("")
        A(f"  {'фолд':<7}{'окно OOS':<12}{'чемпион':<10}{'доход $':>9}"
          f"{'fmin $':>9}  на $10k")
        for f in kamikaze["folds"]:
            verdict = "СЛИВ (плавающая глубже депозита)" if f[
                "wiped_at_deposit"] else "выживает"
            A(f"  {f['fold']:<7}{f['window'][0][:7]:<12}{f['run_id']:<10}"
              f"{f['oos_net_liq']:>9.0f}{f['floating_min']:>9.0f}  {verdict}")
        gold = next((r for r in rows if r["run"] == args.gold), None)
        A("")
        if gold:
            k_own = gold["floor_margin_full"] / KAMIKAZE_DEPOSIT
            A(f"  Пол золота по кривым Т42 ({gold['folds']} фолдов, депозит "
              f"прогона $1M): "
              f"{gold['floor_margin_full']:.0f} $ = {k_own:.1f} x $10k.")
        A(f"  Фолдов со сливом на $10k: {kamikaze['folds_wiped']} из "
          f"{len(kamikaze['folds'])}; часов с плавающей глубже -10000: "
          f"{kamikaze['hours_below_deposit']} из {kamikaze['n_hours']}"
          + (f"; первый пробой {kamikaze['first_breach_utc']} UTC."
             if kamikaze["first_breach_utc"] else "."))
        A(f"  Историческая оценка пола золота (xau_phase1, Phase 1A): "
          f"{PHASE1_GOLD_FLOOR:.0f} $ = "
          f"{PHASE1_GOLD_FLOOR / KAMIKAZE_DEPOSIT:.0f} x $10k - кампания "
          "четвёртой ноги на $10k воспроизводила заведомо известный "
          "камикадзе-режим.")
        A("  Смысл: судить золото на общем $10k нельзя ВООБЩЕ - число "
          "«доход на $10k»")
        A("  относится к траектории, которая на $10k не существует "
          "(стоп-аут раньше).")
    A("")
    A("-" * 78)
    A("ЭСКИЗ ДНЕВНОЙ ПОЛОВИНЫ (пусковой гард; код НЕ трогался - живые "
      "кампании):")
    A("  1. campaign/walk_forward перед стартом зовут "
      "capital_floor.floor_estimate по")
    A("     последним сохранённым кривым символа (или floor_worst_dd по "
      "карте, если")
    A("     кривых нет); нет НИКАКИХ данных - гард требует флаг явно.")
    A("  2. deposit < floor => отказ запуска с текстом "
      "«депозит X ниже оценки пола Y».")
    A("  3. Обход только явным флагом --below-floor-ack (запись причины "
      "в тикет).")
    A("  4. Точка врезки - приёмка тикета менеджером (один вход для всех "
      "путей запуска),")
    A("     как у ворот Т41; сам walk_forward.py не менять до слияния с "
      "Т59.")
    A("  5. Тест: кампания на $10k при поле $312k не стартует без флага; "
      "с флагом -")
    A("     стартует и несёт пометку kamikaze_ack в wf_state.")
    A("")
    A("ОГРАНИЧЕНИЯ ДАННЫХ СЕГОДНЯ:")
    A("  * Т39 точный однокошельковый прогон ещё считается (PID 9528) - "
      "совместная")
    A("    строка = сумма почасовых кривых ног (нижняя граница, как в "
      "Т60);")
    A("  * золото Т42: 7 фолдов из 10 (fold7/8 в очереди), fold6 принёс "
      "-10629 -")
    A("    промежуточный итог золота изменился с +9924 (6 ф.) на -705 "
      "(7 ф.);")
    A("  * ноги волны 1 (EURGBP/EURCHF/GBPCAD/NZDCAD) ещё без полных "
      "кривых;")
    A("  * кривые покрывают только OOS-окна чемпионов, IS-периоды не "
      "входят.")
    text = "\n".join(L) + "\n"
    report_path = os.path.join(args.out_dir, "report.txt")
    with open(report_path, "w", encoding="utf-8") as fh:
        fh.write(text)
    print(text)
    print(f"[written] {report_path}")
    print(f"[written] {os.path.join(args.out_dir, 'floors.json')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
