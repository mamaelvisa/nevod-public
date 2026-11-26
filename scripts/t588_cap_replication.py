# -*- coding: utf-8 -*-
"""T-588: THE ONE POSITIVE LEVER REPLICATED - the ladder ONE KNEE SHORTER (arm `cap` of scripts/t514_lever_tournament.py) on 12 cells it never saw, judged PAIRED per cell by the rule registered BEFORE the first run.

WHY. T-514 judged seven protections of the champion's ladder cell by cell (leg x era) against the champion's own run on the same clean-started window. One lever was positive: `cap`,
max_open_orders one lower on both sides (a config patch, NO engine change). After the T-522 carry of the last live floating it reads 9 won / 3 lost / 8 tied of 20 cells, 7-1-5 of the 13
cells outside the period the champions were fitted to, a median ratio +3.6%; after the count of trials (T-585) its family p is 0.98. T-588 repeats it on cells the lever never saw to CLOSE
the question, not to look for an edge (docs/tasks.yaml T-588 why, note_1011b). Confirmation is possible only on NEW events (FX 2003-2007, the second wave of T-583): the outcome is worded
'not refuted' or 'removed' (accept 4).

WHAT.
  6 CLEAN cells    AUDCAD, GBPNZD, EURUSD x early (2010-05-20..2014-12-01) and mid (2015-01-20..2022-05-01), the Dukascopy history, a clean-started account.
                   BASE = the saved champion run (logs/t485_hist, made 02-03.10 on the engine BEFORE the T-523 merge of 04.10; the T-523 census: income differs by at most 0.33%, floor not at all).
                   CAP  = `scripts/t514_lever_tournament.py --run SYM --arms cap --eras early,mid` (started by the lab session, never by this file) -> logs/t485_hist/t514/<SYM>_cap_<d0>_<d1>.json.gz.
  6 FOREIGN cells  EURCAD, GBPCAD, GBPNZD, NZDCHF, NZDUSD, USDCAD on the Dukascopy tape 2022-06-20..2026-06-24, the recipe of T-414 / T-576 E4 (deposit 90000, the champion's card, the conversion
                   pair of the profit on OUR tape in both arms). BASE = the Dukascopy arm of docs/reports/T414_tape_swap_<LEG>.json (+ its .cycles.gz), run 11.10 on the current engine.
                   CAP  = `--run-foreign` of THIS file: t414_tape_swap.one_arm("cap", mixed cache, patch) in a child process with the E4 environment -> logs/t588/foreign_<LEG>_cap.json.gz.
  THE RULE (docs/tasks.yaml T-588 accept (1), registered 11.10 19:08) AND ITS IMPLEMENTATION CHOICES (note_1011c, written BEFORE the first cap run of the new cells):
    (1) a cell is WON when the yearly ratio of the lever is STRICTLY higher than the base AND the floor of the lever is NOT higher than the floor of the base; LOST otherwise when the ceiling
        binds. Yearly ratio = income per year / floor, the money being the piggy bank of T-411/T-508 on the hourly legs (scripts/t514_lever_tournament.cell_metric); income and floor are printed apart.
    (2) next to it the t514 verdict with its tie band (K.verdict: 2% of the larger ratio, at least 0.005) for comparability with the 7-1-5 of T-522.1; predict_1011r (a)-(d) and the kill
        condition (at most 2 wins of the 6 clean cells) are counted by (1).
    (3) NON-BINDING = the ceiling is not reached inside the window (no cycle with 15 knees): neither won nor lost, listed apart. Reading used here (see ceiling_cycles): a cycle counts when it
        OPENED inside [a, b) and reached the ceiling; one that opens inside and closes outside the window (or never closes) is 'straddling' - its 15th knee may have opened after b, which the
        documents cannot say - and it makes the cell binding, flagged. Driver-level addition: a cell whose cap run is IDENTICAL to its base inside the window (measured) is non-binding too.
    (4) a negative base income does not exclude a cell; it is flagged and the ratios are compared as they are.
    (5) BASES (changed by note_1011e of docs/tasks.yaml, registered 11.10 22:52 BEFORE the noop runs and before any foreign cap run): the clean cells are judged against the fresh `noop` arm of the CURRENT
        engine (`t514_lever_tournament.py --run SYM --arms noop --eras early,mid`), because three of the six saved bases (02-03.10) predate the T-523 merge and differ from the cap run before the lever acts;
        the saved documents are the sensitivity (rec["saved"], printed beside, a cell whose two verdicts differ is flagged DEPENDS ON THE BASE); the foreign cells are judged against the E4 arms (11.10, current engine).
    (6) known-answer control: `--control13` feeds the SAME judging code the 13 original early/mid cap cells (saved documents only); the t514 verdict must give 7 wins, 1 loss, 5 ties.
  DRIVER-LEVEL CHOICES the note does not name (named here, flagged in the report): the ceiling of a cell is the champion's own max_open_orders per side (15 for all eight cards); the median of
  predict (d) is taken over the binding cells with a positive base ratio (a relative change needs a positive base, as in t514.summarize); a cap document whose config_patch, champion or
  window does not match what is computed now is STALE and not judged; a foreign cap run whose tick count or tape sha256 differs from the base arm is refused (kept as .MISMATCH).
  PAIRING QUALITY: the lever cannot act before the first cycle that reaches the ceiling, so the base and the cap run must be the same run up to the open time of that cycle (cycles and hourly rows,
  prefix_report). Where they are not AND the base file is older than the last commit in python_bridge/engine (git commit time, the T-523 merge of 04.10) while the cap run is not, the cell is flagged
  'BASE OLDER THAN THE ENGINE' (DRIFT in --mini-check): not an error of the cap run, but not strictly paired - the cure is a base of the current engine, `t514_lever_tournament.py --run SYM --arms noop
  --eras ERA` (shown beside the verdict when it exists; the noop arm of a foreign leg, `--run-foreign --arm noop`, is the route check: it must reproduce the E4 base arm exactly).

NOT DONE HERE: no ranking and no selection (a fixed lever on fixed cells; the rank pre-check of scripts/rank_signal.py does not apply). The foreign runs never touch the Dukascopy feed: the mixed cache
is rebuilt from hard links of windows that are already swept and signed (e4_leg_pipeline), and t414_tape_swap.main() - whose sign_theirs() may ask the feed - is never called.

    python -X utf8 scripts/t588_cap_replication.py --self-test
    python -X utf8 scripts/t588_cap_replication.py --cells                          # the 12 cells: documents, ceiling cycles, data, what is left to run
    python -X utf8 scripts/t588_cap_replication.py --mini-check AUDCAD:early EURUSD:early NZDUSD:foreign
    python -X utf8 scripts/t588_cap_replication.py --control13                      # known-answer control on the saved documents of T-514 (minutes of CPU, no engine)
    python -X utf8 scripts/t588_cap_replication.py --prepare-foreign [--legs EURCAD,GBPCAD,NZDCHF,NZDUSD]       # mixed caches from hard links, no feed
    python -X utf8 scripts/t588_cap_replication.py --run-foreign [--legs ...] [--arm cap|noop] [--also-nonbinding] [--workers 1]    # HEAVY: engine runs of 2.5-4.5 min, 12-18 GB each
    python -X utf8 scripts/t588_cap_replication.py --report --write                 # docs/reports/T588_cap_replication.txt
    (a long run goes through scripts/detach_run.py; the worker is `--one LEG [--arm noop]`, which scripts/heavy_gate.py recognises as a heavy lab driver)
"""
# table:ok - the verdict table is PAIRED per cell, decomposed (income and floor of the base and of the lever apart) and carries the trades; it is built from the hourly legs of the piggy machine (T-411/T-508), not from engine cards, so scripts/verdict_table.py cannot take it (the same valve as scripts/t514_lever_tournament.py)
# book:ok - both arms of every pair run in ONE cost world (the tape's own bid/ask, no book pad: the history cells like T-508 and T-514 early/mid, the foreign cells like the T-414/E4 base arms); the lever is judged against its own base and the world is named in the report header
# cards:ok - the JSON read here are run documents (logs/t485_hist, logs/t588) and the E4 reports (docs/reports), not catalog cards; the champion card is read through K.champion_card_config
from __future__ import annotations

import argparse
import copy
import datetime as dt
import gzip
import io
import json
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t508_floor_levers as T  # noqa: E402
import t514_lever_tournament as K  # noqa: E402

STORE = os.path.join(ROOT, "logs", "t588")
REPORTS = os.path.join(ROOT, "docs", "reports")
OUT_TXT = os.path.join(REPORTS, "T588_cap_replication.txt")

CLEAN_LEGS = ("AUDCAD", "GBPNZD", "EURUSD")
CLEAN_ERAS = ("early", "mid")
FOREIGN_LEGS = ("EURCAD", "GBPCAD", "GBPNZD", "NZDCHF", "NZDUSD", "USDCAD")
FOREIGN_WINDOW = ("2022-06-20", "2026-06-24")           # e4_leg_pipeline.RUN_FROM / RUN_TO: the start leaves 17 days of bar warm-up on Dukascopy ticks, the end 21 days of tail
FOREIGN_CARDS = {                                       # leg -> (champion card, catalog): e4_leg_pipeline.CARDS, checked against it by e4_consistency()
    "EURCAD": ("402c713f", "V9_EURCAD_CONS"),
    "GBPCAD": ("332e5752", "T215_PASSPORT_GBPCAD"),
    "GBPNZD": ("992cc13f", "T215_PASSPORT_GBPNZD"),
    "NZDCHF": ("a5a887d7", "T215_PASSPORT_NZDCHF"),
    "NZDUSD": ("b9557d17", "T215_PASSPORT_NZDUSD"),
    "USDCAD": ("f30b7270", "T215_PASSPORT_USDCAD"),
}
CEILING = 15                                            # knees of every champion card here; the real per-side ceiling is read from the card (cap_levels_of)
GRACE_DAYS = 21

WON, LOST, NONBINDING, PENDING, UNMEASURED, NOBASE = "WON", "LOST", "NONBINDING", "PENDING", "UNMEASURED", "NOBASE"
STATUSES = (WON, LOST, NONBINDING, PENDING, UNMEASURED, NOBASE)

# predict_1011r (docs/tasks.yaml T-588, written 11.10 19:08 BEFORE any run)
PRED_CLEAN_WINS, PRED_FOREIGN_WINS, PRED_ALL_WINS = 4, 4, 9
PRED_D_BAND = (0.01, 0.06)                              # (d) the median change of the yearly ratio
KILL_CLEAN_WINS = 2                                     # kill condition: at most this many wins of the 6 clean cells - the lever is removed for good
KNOWN_13 = {"win": 7, "loss": 1, "tie": 5}              # T-522.1: the 13 original early/mid cap cells by the t514 verdict


# ------------------------------------------------------------------ small helpers

def _read_json(path: str):
    """The parsed JSON file, None when it is not there; a file that is there and does not parse is SAID, then None."""
    if not os.path.exists(path):
        return None
    try:
        with io.open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        print("[T-588] cannot read %s: %s" % (path, str(e)[:100]))
        return None


def _read_gz(path: str):
    """The parsed gzipped JSON file, None when it is not there; unreadable is said, then None."""
    if not os.path.exists(path):
        return None
    try:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError, EOFError) as e:
        print("[T-588] cannot read %s: %s" % (path, str(e)[:100]))
        return None


def _write_gz(path: str, doc: dict) -> None:
    """Atomic: a temporary file next to the target, then os.replace."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with gzip.open(tmp, "wt", encoding="utf-8") as f:
        json.dump(doc, f, default=_json_default)
    os.replace(tmp, path)


def _json_default(o):
    if hasattr(o, "tolist"):
        return o.tolist()
    return str(o)


def _ts(s):
    """Epoch seconds of 'YYYY-MM-DDTHH:MM:SS[.fraction]' read as UTC (the clock of the run documents); None when unreadable."""
    try:
        return int(dt.datetime.strptime(str(s)[:19].replace("T", " "), "%Y-%m-%d %H:%M:%S").replace(tzinfo=dt.timezone.utc).timestamp())
    except (TypeError, ValueError):
        return None


def _norm(v):
    return json.loads(json.dumps(v, sort_keys=True, default=str))


def run_window_of(doc: dict) -> list:
    """The window a run document was MADE for: the dates in the name of its file when it has one (a base cut to the common window by t508._common_view keeps the window label of the cell but the
    tick count of the LONGER run), else its window field."""
    m = re.search(r"_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})\.json\.gz$", str(doc.get("_path") or ""))
    return [m.group(1), m.group(2)] if m else list(doc.get("window") or [])


def _median(vals: list):
    v = sorted(x for x in vals if x is not None)
    if not v:
        return None
    n = len(v)
    return v[n // 2] if n % 2 else 0.5 * (v[n // 2 - 1] + v[n // 2])


def pct_change(new, base):
    """(new - base) / base as a fraction, only on a positive base (a relative change of a loss is not a number); None otherwise."""
    if new is None or base is None or base != base or new != new or base <= 0:
        return None
    return (new - base) / base


def rel(path: str) -> str:
    try:
        return os.path.relpath(path, ROOT)
    except ValueError:
        return path


# ------------------------------------------------------------------ the cells

def cells() -> list:
    """The 12 cells: six clean (leg x era, the Dukascopy history) and six foreign-tape (leg, 2022-06-20..2026-06-24 on the Dukascopy tape). Pure, no disk."""
    out = []
    for sym in CLEAN_LEGS:
        for era in CLEAN_ERAS:
            out.append({"id": "%s:%s" % (sym, era), "kind": "clean", "sym": sym, "era": era, "window": tuple(T.COMMON_ERA[era])})
    for leg in FOREIGN_LEGS:
        out.append({"id": "%s:foreign" % leg, "kind": "foreign", "sym": leg, "era": "foreign", "window": tuple(FOREIGN_WINDOW)})
    return out


def parse_cell_ids(text) -> list:
    """['AUDCAD:early', 'nzdusd:foreign'] (a list, or one comma-separated string) -> the cell dicts; an unknown id is an error, not a skip."""
    ids = text.split(",") if isinstance(text, str) else list(text)
    by_id = {c["id"]: c for c in cells()}
    out = []
    for raw in ids:
        cid = raw.strip()
        if not cid:
            continue
        sym, _, era = cid.partition(":")
        key = "%s:%s" % (sym.upper(), era.lower())
        if key not in by_id:
            raise SystemExit("[T-588] unknown cell %r (the cells are %s)" % (raw, ", ".join(by_id)))
        out.append(by_id[key])
    return out


def window_epochs(cell: dict) -> tuple:
    d0, d1 = cell["window"]
    return T._ep(d0), T._ep(d1)


# ------------------------------------------------------------------ the ceiling and the patch

def cap_levels_of(cfg: dict) -> dict:
    """{1: ceiling of the buy side, -1: ceiling of the sell side} from the champion's config (0 = no ceiling)."""
    return {1: int(cfg.get("max_open_orders_base_buy") or 0), -1: int(cfg.get("max_open_orders_base_sell") or 0)}


def screen_levels(levels, below: int = 0):
    """The ceilings of cap_levels_of ({1: buy, -1: sell}, or one number for both sides as ceiling_cycles takes it) lowered by `below` knees (a side with no ceiling stays 0). T-592: the cap arm lowers the ceiling by one, and the limit counts the PENDING stops with the filled knees
    (tick_core.py:3782, _all_order_count), so a cycle that reached only C-1 knees can still be stopped one knee short: GBPNZD on the Dukascopy tape had no cycle at 15 and its cap run still differed from
    the base from 2023-08-16 17:00 UTC (the sell side alone, `t588_cap_replication.py --isolate-check GBPNZD`). The screen that skips a leg without a run reads `below=1` in the repeat."""
    if not isinstance(levels, dict):
        return levels - below if levels else 0
    return {side: (v - below if v else 0) for side, v in levels.items()}


def ceiling_cycles(doc: dict, a: int, b: int, cap=CEILING) -> dict:
    """The cycles of a run document that reached the ladder ceiling and belong to the window [a, b) (epoch seconds). `cap` is the ceiling in knees: one number for both sides or {1: buy, -1: sell}
    (a side with ceiling 0 has none). A cycle with levels >= ceiling is COUNTED when it overlaps the window: it opened before b and did not close at or before a.
      whole      opened at or after a AND closed before b - its whole life, so its 15th knee, lies inside the window;
      straddling opened before a, or closes at or after b, or never closed (a hung ladder) - its 15th knee may lie outside the window (the document keeps only the deepest level, not its time),
                 so it is counted as binding and flagged; the measured identity of the cap run (identical_inside) takes the false alarms out.
    A cycle that opens exactly at b is outside, one that closes exactly at b straddles (cycles are booked by close time in [a, b), as in t508._cut).
    Returns {n, whole, straddling, first_open (epoch of the earliest counted cycle or None), items [(direction, levels, open, close or None)]}."""
    whole = straddling = 0
    first = None
    items = []
    for c in doc.get("cycles_raw") or []:
        lim = cap.get(c.get("direction")) if isinstance(cap, dict) else cap
        if not lim:
            continue
        if int(c.get("levels") or 0) < lim:
            continue
        o = _ts(c.get("open_time"))
        if o is None or o >= b:
            continue
        cl = _ts(c.get("close_time")) if (c.get("closed") and c.get("close_time")) else None
        if cl is not None and cl <= a:
            continue
        if o >= a and cl is not None and cl < b:
            whole += 1
        else:
            straddling += 1
        first = o if first is None else min(first, o)
        items.append((c.get("direction"), int(c.get("levels") or 0), o, cl))
    return {"n": whole + straddling, "whole": whole, "straddling": straddling, "first_open": first, "items": items}


def cap_patch(sym: str, cfg: dict = None, problems=None) -> dict:
    """The patch of the arm `cap` for the champion of `sym`: scripts/t514_lever_tournament.patch_for (max_open_orders one lower on both sides, stops and tiers above the new ceiling follow it) checked
    by the engine's own validation of the patched config (K.config_problems) BEFORE any run. `cfg` and `problems` can be injected."""
    cfg = cfg if cfg is not None else K.champion_card_config(sym)
    patch = K.patch_for("cap", cfg, {})
    bad = (problems or K.config_problems)(sym, dict(cfg, **patch))
    if bad:
        raise ValueError("[T-588] %s: the patched config is invalid for the engine: %s" % (sym, "; ".join(str(x) for x in bad)[:300]))
    return patch


ISOLATING_ARMS = {"cap_sell": "_sell", "cap_buy": "_buy"}               # T-592: ONE side of the cap patch at a time (the suffix of the fields that belong to the side)
ARMS_OF_ISOLATION = ("cap", "cap_sell", "cap_buy")


def arm_patch(sym: str, arm: str, cfg: dict = None, problems=None) -> dict:
    """The config patch of a foreign arm. cap = the whole patch of t514's arm cap (validated by the engine's own check); cap_sell / cap_buy = ONLY the fields of one side of that same patch, the other side
    stays the champion's (T-592: which side of the cap makes the run diverge); noop = the route check. ValueError for an unknown arm or for an isolating arm whose side has no field in the cap patch."""
    if arm == "noop":
        return K.patch_for("noop", cfg if cfg is not None else K.champion_card_config(sym), {})
    if arm != "cap" and arm not in ISOLATING_ARMS:
        raise ValueError("[T-588] unknown foreign arm %r" % (arm,))
    full = cap_patch(sym, cfg, problems=problems)
    if arm == "cap":
        return full
    assert all(k.endswith(("_buy", "_sell")) for k in full), "a cap field that belongs to no side: %s" % sorted(full)
    part = {k: v for k, v in full.items() if k.endswith(ISOLATING_ARMS[arm])}
    if not part:
        raise ValueError("[T-588] %s: the cap patch has no field on the side of the arm %s" % (sym, arm))
    return part


# ------------------------------------------------------------------ the judgement

def judge(rec: dict, bind_if_differs: bool = False, identity_clause: bool = True) -> str:
    """The registered rule on one cell record {base, cap (K.cell_metric dicts or None), ceil_base ({n}), identical}. The two keyword switches are the OTHER READINGS that the report prints for the reader
    (never used for the verdict): `bind_if_differs` reads a cell with no cycle at the ceiling as binding when its cap run differs from the base; `identity_clause=False` switches off the rule that a cap run
    identical to the base counts as without ceiling. Order:
      no base                                  -> NOBASE
      no cycle at the ceiling inside the window -> NONBINDING (neither won nor lost; with or without a cap run)
      no cap run yet                           -> PENDING
      the cap run is identical to the base     -> NONBINDING (measured: the lever did nothing inside the window)
      a ratio cannot be formed                 -> UNMEASURED
      ratio of the lever STRICTLY higher AND floor of the lever NOT higher -> WON, else LOST."""
    base, cap, cb = rec.get("base"), rec.get("cap"), rec.get("ceil_base")
    if base is None or cb is None:
        return NOBASE
    if cb["n"] == 0 and not (bind_if_differs and cap is not None and rec.get("identical") is False):
        return NONBINDING
    if cap is None:
        return PENDING
    if identity_clause and rec.get("identical") is True:
        return NONBINDING
    r0, r1, f0, f1 = base.get("yearly"), cap.get("yearly"), base.get("floor"), cap.get("floor")
    if r0 is None or r1 is None or f0 is None or f1 is None or r0 != r0 or r1 != r1:
        return UNMEASURED
    return WON if (r1 > r0 and f1 <= f0) else LOST


def changes(rec: dict) -> dict:
    """Relative changes of the lever against the base (fractions; only on a positive base): income, floor, yearly ratio."""
    b, c = rec.get("base"), rec.get("cap")
    if b is None or c is None:
        return {"d_inc": None, "d_floor": None, "d_ratio": None}
    return {"d_inc": pct_change(c.get("income"), b.get("income")), "d_floor": pct_change(c.get("floor"), b.get("floor")), "d_ratio": pct_change(c.get("yearly"), b.get("yearly"))}


def legs_equal(l1: dict, l2: dict, tol: float = 1e-6) -> bool:
    """Two legs (hours (epoch, floating, margin) and cycles (epoch, profit), as K.adjusted_leg returns them) are the same run."""
    if len(l1["hours"]) != len(l2["hours"]) or len(l1["cycles"]) != len(l2["cycles"]):
        return False
    for x, y in zip(l1["hours"], l2["hours"]):
        if x[0] != y[0] or abs(x[1] - y[1]) > tol or abs(x[2] - y[2]) > tol:
            return False
    for x, y in zip(l1["cycles"], l2["cycles"]):
        if x[0] != y[0] or abs(x[1] - y[1]) > tol:
            return False
    return True


def identical_inside(doc1: dict, doc2: dict, a: int, b: int) -> bool:
    """The two run documents give the same hourly floating, margin and closed cycles inside [a, b): the lever did nothing there."""
    return legs_equal(K.adjusted_leg(doc1, a, b), K.adjusted_leg(doc2, a, b))


def leg_difference(l1: dict, l2: dict, tol: float = 1e-6) -> dict:
    """How two legs (K.adjusted_leg: hours (epoch, floating, margin), cycles (epoch, profit)) differ, row by row: {same, hours_diff, cycles_diff, first_epoch}. A row of one leg with no partner counts as a
    difference; first_epoch is the earliest epoch among the differing rows (None when the legs are the same). legs_equal says only yes or no."""
    out = {"same": True, "hours_diff": 0, "cycles_diff": 0, "first_epoch": None}
    for key, width, name in (("hours", 3, "hours_diff"), ("cycles", 2, "cycles_diff")):
        a_, b_ = l1[key], l2[key]
        for i in range(max(len(a_), len(b_))):
            if i >= len(a_) or i >= len(b_):
                bad, ep = True, (a_[i] if i < len(a_) else b_[i])[0]
            else:
                x, y = a_[i], b_[i]
                bad, ep = (x[0] != y[0] or any(abs(x[j] - y[j]) > tol for j in range(1, width))), min(x[0], y[0])
            if bad:
                out[name] += 1
                out["first_epoch"] = ep if out["first_epoch"] is None else min(out["first_epoch"], ep)
    out["same"] = out["hours_diff"] == 0 and out["cycles_diff"] == 0
    return out


def _utc(ep) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.gmtime(ep))


def _diff_text(d: dict) -> str:
    return "IDENTICAL" if d["same"] else "DIFFERENT (%d hour row(s), %d cycle(s), first at %s UTC)" % (d["hours_diff"], d["cycles_diff"], _utc(d["first_epoch"]))


ISOLATION_TEXT = {(): "NEITHER side alone reproduces the cap run: it needs both sides together (or an interaction of them)",
                  ("cap_sell",): "THE SELL SIDE ALONE reproduces the cap run",
                  ("cap_buy",): "THE BUY SIDE ALONE reproduces the cap run",
                  ("cap_sell", "cap_buy"): "EACH side alone reproduces the cap run (one shared cause)"}


def isolation_verdict(legs: dict) -> dict:
    """T-592: which side of the cap patch reproduces the cap run. legs = {name: adjusted leg or None} for base, cap, cap_sell, cap_buy (None = not run yet). Returns {lines, reproduces (the isolating arms
    whose run is the same as the cap run), missing, verdict}. The verdict needs the base and all three arms; a cap run that is a copy of the base has nothing to isolate."""
    lines, diff_base, diff_cap = [], {}, {}
    base = legs.get("base")
    for arm in ARMS_OF_ISOLATION:
        lg = legs.get(arm)
        if lg is None:
            lines.append("  %-9s not run yet" % arm)
            continue
        parts = []
        if base is not None:
            diff_base[arm] = leg_difference(base, lg)
            parts.append("against the base: " + _diff_text(diff_base[arm]))
        if arm != "cap" and legs.get("cap") is not None:
            diff_cap[arm] = leg_difference(legs["cap"], lg)
            parts.append("against the cap run: " + _diff_text(diff_cap[arm]))
        lines.append("  %-9s %s" % (arm, "; ".join(parts) if parts else "no base to compare with"))
    missing = [a for a in ("base",) + ARMS_OF_ISOLATION if legs.get(a) is None]
    reproduces = tuple(a for a in ISOLATING_ARMS if a in diff_cap and diff_cap[a]["same"])
    if missing:
        verdict = "INCOMPLETE: not run yet: " + ", ".join(missing)
    elif diff_base["cap"]["same"]:
        verdict = "THE CAP RUN IS A COPY OF THE BASE inside the window: nothing to isolate"
    else:
        verdict = ISOLATION_TEXT[reproduces]
    return {"lines": lines, "reproduces": list(reproduces), "missing": missing, "verdict": verdict}


def isolating_report(leg: str, docs=None, adjust=None) -> list:
    """The printed answer of T-592 item 2 for one foreign leg: the cap run and its two one-sided arms (documents logs/t588/foreign_<LEG>_<arm>.json.gz) against the E4 base arm and against each other,
    hour by hour and cycle by cycle inside the window. `docs` (DiskDocs) and `adjust` (K.adjusted_leg) can be injected."""
    docs = docs or DiskDocs()
    adjust = adjust or K.adjusted_leg
    cell = {"id": "%s:foreign" % leg, "kind": "foreign", "sym": leg, "era": "foreign", "window": tuple(FOREIGN_WINDOW)}
    got = docs.base(cell)
    if got is None:
        return ["ISOLATING ARMS %s: no base arm in the E4 report" % leg]
    bdoc, a, b = got
    legs, pats, mets = {"base": adjust(bdoc, a, b)}, {}, {}
    mets["base"] = docs.metric(bdoc, a, b)
    for arm in ARMS_OF_ISOLATION:
        g = docs._arm(cell, arm)
        legs[arm] = None if g is None else adjust(g[0], g[1], g[2])
        if g is not None:
            pats[arm] = g[0].get("config_patch")
            mets[arm] = docs.metric(g[0], g[1], g[2])
    ver = isolation_verdict(legs)
    out = ["ISOLATING ARMS %s (T-592 item 2): window %s..%s UTC, base = the E4 Dukascopy arm; every arm is compared with the base and with the cap run hour by hour and cycle by cycle inside the window" % (
        leg, _utc(a), _utc(b))]
    for arm in ARMS_OF_ISOLATION:
        if arm in pats:
            out.append("  %-9s patch %s" % (arm, json.dumps(pats[arm], sort_keys=True)))
    out.extend(ver["lines"])
    for name in ("base",) + ARMS_OF_ISOLATION:
        m = mets.get(name)
        if m:
            out.append("  %-9s income %s, floor %s, yearly ratio %s" % (name, m.get("income"), m.get("floor"), m.get("yearly")))
    out.append("VERDICT: " + ver["verdict"])
    return out


def flags_of(rec: dict) -> list:
    out = []
    b, c = rec.get("base"), rec.get("cap")
    cb, cc = rec.get("ceil_base"), rec.get("ceil_cap")
    if b is not None and b.get("income") is not None and b["income"] < 0:
        out.append("base income < 0")
    if cb and cb["straddling"]:
        out.append("%d ceiling cycle(s) straddle the window" % cb["straddling"])
    if cb and any(it[3] is None for it in cb["items"]):
        out.append("ceiling cycle never closed")
    if c is None and rec.get("status") == PENDING:
        out.append("no cap document yet")
    if cc and cc["n"]:
        out.append("PATCH DID NOT BITE: the cap run has %d cycle(s) at the ceiling" % cc["n"])
    pf = rec.get("prefix")
    if pf and not (pf["cycles_equal"] and pf["hours_equal"]):
        what = ("%d cycle profit(s) differ, largest %.3f" % (pf["profit_diffs"], pf["max_profit_diff"])) if pf["drift"] else str(pf["first_diff"])[:70]
        if pf.get("engine_between"):
            out.append("BASE OLDER THAN THE ENGINE: it differs from the cap run before the lever acts (%s)" % what)
        else:
            out.append("RUNS DIFFER before the lever acts (%s)%s" % (what, "" if pf.get("engine_between") is False else ", engine age unknown"))
    if rec.get("status") == NONBINDING and c is not None:
        if rec.get("identical") is True and cb and cb["n"]:
            out.append("ceiling cycles in the base but the cap run is identical inside the window")
        elif rec.get("identical") is False:
            out.append("CAP RUN DIFFERS from the base although no cycle reached the ceiling: look (DEBT T-592)")
    return out


def evaluate_cell(cell: dict, docs, check_identity: bool = True, prefer_noop: bool = False) -> dict:
    """One judged record. `docs` is the document source (DiskDocs, or a fake with the same methods): base(cell), cap(cell), noop(cell) -> (doc, a, b) or None; metric(doc, a, b); cap_level(cell);
    identity_problem(cell, doc)."""
    rec = {"cell": cell, "base": None, "cap": None, "noop": None, "ceil_base": None, "ceil_cap": None, "identical": None, "t514": None, "prefix": None, "status": NOBASE, "flags": [], "d": {},
           "base_kind": "E4" if cell["kind"] == "foreign" else "saved", "saved": None}
    try:
        got = docs.base(cell)
    except T.NoCommonRun as e:
        rec["flags"].append("no clean-start base: %s" % str(e)[:90])
        return rec
    if got is None:
        rec["flags"].append("base document missing")
        return rec
    bdoc, a, b = got
    level = docs.cap_level(cell)
    rec["base"] = docs.metric(bdoc, a, b)
    rec["ceil_base"] = ceiling_cycles(bdoc, a, b, level)
    cgot = docs.cap(cell)
    if cgot is not None:
        cdoc, ca, cb_ = cgot
        why = docs.identity_problem(cell, cdoc) if check_identity else None
        if why:
            rec["flags"].append("cap document is STALE (%s): not judged" % why)
        else:
            rec["cap"] = docs.metric(cdoc, ca, cb_)
            rec["ceil_cap"] = ceiling_cycles(cdoc, ca, cb_, level)
            rec["identical"] = identical_inside(bdoc, cdoc, a, b)
            rec["t514"] = K.verdict(rec["base"]["yearly"], rec["cap"]["yearly"])
            if rec["ceil_base"]["first_open"] is not None:
                rec["prefix"] = prefix_report(bdoc, cdoc, rec["ceil_base"]["first_open"])
                rec["prefix"]["engine_between"] = pair_engine_between(docs, bdoc, cdoc)
    ngot = docs.noop(cell)
    if ngot is not None:
        ndoc, na, nb = ngot
        nm = docs.metric(ndoc, na, nb)
        sub = {"base": nm, "cap": rec["cap"], "ceil_base": ceiling_cycles(ndoc, na, nb, level),
               "identical": identical_inside(ndoc, cgot[0], a, b) if cgot is not None and rec["cap"] is not None else None}
        rec["noop"] = {"metric": nm, "same_as_base": identical_inside(bdoc, ndoc, a, b), "status": judge(sub) if rec["cap"] is not None else None}
    rec["status"] = judge(rec)
    if prefer_noop and cell["kind"] == "clean":
        if ngot is None:
            rec["flags"].append("no noop base of the current engine yet: judged against the saved base")
        else:
            # the judged base is the fresh noop arm; the verdict against the saved base is kept as the sensitivity
            rec["saved"] = {"base": rec["base"], "ceil_base": rec["ceil_base"], "identical": rec["identical"], "t514": rec["t514"], "prefix": rec["prefix"], "status": rec["status"]}
            rec["base_kind"] = "noop"
            rec["base"], rec["ceil_base"] = nm, ceiling_cycles(ndoc, na, nb, level)
            if rec["cap"] is not None:
                rec["identical"] = identical_inside(ndoc, cgot[0], a, b)
                rec["t514"] = K.verdict(nm["yearly"], rec["cap"]["yearly"])
                rec["prefix"] = None
                if rec["ceil_base"]["first_open"] is not None:
                    rec["prefix"] = prefix_report(ndoc, cgot[0], rec["ceil_base"]["first_open"])
                    rec["prefix"]["engine_between"] = pair_engine_between(docs, ndoc, cgot[0])
            rec["status"] = judge(rec)
            if rec["saved"]["status"] != rec["status"]:
                rec["flags"].append("DEPENDS ON THE BASE: the saved base gives %s, the noop base %s" % (rec["saved"]["status"], rec["status"]))
    rec["flags"] += flags_of(rec)
    rec["d"] = changes(rec)
    return rec


# ------------------------------------------------------------------ the counts and the prediction

def tally(records: list) -> dict:
    t = {s: 0 for s in STATUSES}
    for r in records:
        t[r["status"]] += 1
    return t


def t514_tally(records: list) -> dict:
    """Win / loss / tie of the t514 verdict over the records that have a cap run (the verdict is a function of the two ratios, whatever the status says)."""
    t = {"win": 0, "loss": 0, "tie": 0}
    for r in records:
        if r.get("t514") in t:
            t[r["t514"]] += 1
    return t


def at_least(won: int, pending: int, need: int) -> str:
    """'won at least `need`': HIT when it is already so, MISS when even every pending cell winning cannot reach it, else OPEN."""
    if won >= need:
        return "HIT"
    if won + pending < need:
        return "MISS"
    return "OPEN"


def at_most(won: int, pending: int, limit: int) -> str:
    """'won at most `limit`' (the kill condition): TRIGGERED / NOT TRIGGERED when no pending cell can change it, else OPEN."""
    if pending == 0:
        return "TRIGGERED" if won <= limit else "NOT TRIGGERED"
    if won + pending <= limit:
        return "TRIGGERED"
    if won > limit:
        return "NOT TRIGGERED"
    return "OPEN"


def group_counts(records: list) -> dict:
    t = tally(records)
    ds = [r["d"].get("d_ratio") for r in records if r["status"] in (WON, LOST) and r.get("d")]
    return {"n": len(records), "status": t, "t514": t514_tally(records), "d_ratio": [x for x in ds if x is not None], "possible": t[WON] + t[PENDING]}


def predictions(records: list) -> dict:
    """predict_1011r (a)-(d) and the kill condition against the records. Each item {name, text, state (HIT/MISS/OPEN or TRIGGERED...), detail}."""
    gc = {"clean": group_counts([r for r in records if r["cell"]["kind"] == "clean"]),
          "foreign": group_counts([r for r in records if r["cell"]["kind"] == "foreign"]),
          "all": group_counts(records)}
    out = []
    for name, grp, need, text in (("a", "clean", PRED_CLEAN_WINS, "on the 6 clean cells at least %d wins" % PRED_CLEAN_WINS),
                                  ("b", "foreign", PRED_FOREIGN_WINS, "on the 6 foreign-tape cells at least %d wins" % PRED_FOREIGN_WINS),
                                  ("c", "all", PRED_ALL_WINS, "together at least %d of 12" % PRED_ALL_WINS)):
        g = gc[grp]
        st = g["status"]
        state = at_least(st[WON], st[PENDING], need)
        detail = "won %d, lost %d, non-binding %d, pending %d of %d (wins possible at most %d)" % (st[WON], st[LOST], st[NONBINDING], st[PENDING], g["n"], g["possible"])
        if state == "MISS":
            detail += "; MISS by %d win(s)" % (need - st[WON])
        out.append({"name": name, "text": text, "state": state, "detail": detail})
    allg = gc["all"]
    med = _median(allg["d_ratio"])
    lo, hi = PRED_D_BAND
    pend = allg["status"][PENDING]
    if med is None:
        state, detail = "OPEN", "no judged binding cell with a positive base ratio yet"
    else:
        inside = lo <= med <= hi
        if pend:
            state = "OPEN"
            detail = "provisional median %+.1f%% over %d cells, %d pending" % (100 * med, len(allg["d_ratio"]), pend)
        else:
            state = "HIT" if inside else "MISS"
            detail = "median %+.1f%% over %d binding cells with a positive base ratio" % (100 * med, len(allg["d_ratio"]))
            if not inside:
                detail += "; MISS by %.1f points (band %+.0f%%..%+.0f%%)" % (100 * ((lo - med) if med < lo else (med - hi)), 100 * lo, 100 * hi)
    out.append({"name": "d", "text": "the median change of the yearly ratio lies in %+.0f%%..%+.0f%%" % (100 * lo, 100 * hi), "state": state, "detail": detail})
    cs = gc["clean"]["status"]
    kstate = at_most(cs[WON], cs[PENDING], KILL_CLEAN_WINS)
    out.append({"name": "kill", "text": "KILL CONDITION: at most %d wins of the 6 clean cells -> the lever is removed for good" % KILL_CLEAN_WINS, "state": kstate,
                "detail": "clean wins %d, pending %d" % (cs[WON], cs[PENDING])})
    return {"groups": gc, "items": out}


counts = predictions                                   # the name asked for in the task: the counts of every group and predict_1011r (a)-(d) with the kill condition, judged by number


# ------------------------------------------------------------------ the E4 side: the foreign base arms and cap documents

def _e4():
    import e4_leg_pipeline as E
    return E


def e4_consistency() -> list:
    """What differs between the constants of this file and scripts/e4_leg_pipeline.py / scripts/t576_e4_table.py (the cards, the window, the legs); [] = they agree."""
    out = []
    E = _e4()
    import t576_e4_table as E4T
    if dict(E.CARDS) != dict(FOREIGN_CARDS):
        out.append("cards differ: e4 %s, here %s" % (sorted(E.CARDS.items()), sorted(FOREIGN_CARDS.items())))
    if (E.RUN_FROM, E.RUN_TO) != tuple(FOREIGN_WINDOW):
        out.append("run window differs: e4 %s..%s, here %s..%s" % ((E.RUN_FROM, E.RUN_TO) + tuple(FOREIGN_WINDOW)))
    if tuple(E4T.LEGS) != tuple(FOREIGN_LEGS):
        out.append("legs differ: t576_e4_table %s, here %s" % (E4T.LEGS, FOREIGN_LEGS))
    return out


def foreign_json_path(leg: str) -> str:
    return os.path.join(REPORTS, "T414_tape_swap_%s.json" % leg)


def foreign_cap_path(leg: str, arm: str = "cap") -> str:
    return os.path.join(STORE, "foreign_%s_%s.json.gz" % (leg, arm))


def stopped_out(so) -> bool:
    """The stop-out record of an E4 arm (a dict {outcome: {stopped_out: bool}} or a bool)."""
    if isinstance(so, dict):
        return bool((so.get("outcome") or {}).get("stopped_out"))
    return bool(so)


def foreign_bundle(leg: str, read_json=None, read_cycles=None):
    """The BASE of a foreign cell from the E4 report of the leg: {doc, meta}. doc is a run document (hourly sides, cycles_raw) built by t508._doc_of_card from the Dukascopy arm's hourly curves and its
    cycles; meta is the arm's input record (tick count, tape sha256, seconds, peak memory, stop-out). None when the report or the arm is not there. The arm is picked by its name (t576_e4_table.FOREIGN), else the last."""
    read_json = read_json or _read_json
    read_cycles = read_cycles or _read_gz
    path = foreign_json_path(leg)
    d = read_json(path)
    if not d:
        return None
    arms = d.get("arms") or []
    import t576_e4_table as E4T
    arm = next((x for x in arms if x.get("name") == E4T.FOREIGN), None) or (arms[-1] if arms else None)
    if arm is None:
        return None
    m = arm.get("metrics") or {}
    hc = m.get("hourly_curves")
    cyc = (read_cycles(path + ".cycles.gz") or {}).get(arm.get("name")) or []
    window = d.get("window") or list(FOREIGN_WINDOW)
    doc = T._doc_of_card({"symbol": leg, "window": window, "payload": {"hourly_curves": hc, "cycles": cyc}}, path)
    if doc is None:
        return None
    doc["ticks"] = arm.get("tick_count")
    doc["tick_cache_sha256"] = arm.get("tick_cache_sha256")
    meta = {"name": arm.get("name"), "tick_count": arm.get("tick_count"), "tick_cache_sha256": arm.get("tick_cache_sha256"), "seconds": arm.get("seconds"),
            "peak_memory_mb": m.get("_peak_memory_mb"), "stopped_out": stopped_out(arm.get("stop_out")), "deposit": d.get("deposit"), "window": window,
            "liquidation": m.get("net_profit_liquidation"), "max_drawdown": m.get("equity_max_drawdown")}
    return {"doc": doc, "meta": meta}


def foreign_cap_doc(leg: str, arm: str = "cap", read=None):
    """A run document from logs/t588/foreign_<LEG>_<arm>.json.gz (same shape as foreign_bundle's doc, plus the identity fields catalog, run_id, config_patch); None when not there."""
    path = foreign_cap_path(leg, arm)
    raw = (read or _read_gz)(path)
    if not raw:
        return None
    card = {"symbol": leg, "window": raw.get("window") or list(FOREIGN_WINDOW), "payload": {"hourly_curves": raw.get("hourly_curves"), "cycles": raw.get("cycles") or []}}
    doc = T._doc_of_card(card, path)
    if doc is None:
        return None
    for k in ("catalog", "run_id", "config_patch", "tick_cache_sha256"):
        doc[k] = raw.get(k)
    doc["ticks"] = raw.get("tick_count")
    doc["seconds"], doc["peak_memory_mb"] = raw.get("seconds"), raw.get("peak_memory_mb")
    return doc


def same_tape(base_meta: dict, new: dict) -> list:
    """Why a foreign cap run did NOT read the same tape as the base arm; [] = the same. Compared: the tick count and the sha256 of the covering window (a missing sha256 on the base side is said)."""
    out = []
    if base_meta.get("tick_count") != new.get("tick_count"):
        out.append("tick count differs: base %s, new %s" % (base_meta.get("tick_count"), new.get("tick_count")))
    bs, ns = base_meta.get("tick_cache_sha256"), new.get("tick_cache_sha256")
    if bs is None:
        out.append("the base arm carries no tape sha256: only the tick count could be compared")
    elif bs != ns:
        out.append("tape sha256 differs: base %s, new %s" % (str(bs)[:90], str(ns)[:90]))
    return out


def env_problems(env=None) -> list:
    """What is wrong with the environment of an engine child (the E4 recipe, e4_leg_pipeline.env_run): the slices must stay in memory and no default cache may point at another tape."""
    env = os.environ if env is None else env
    out = []
    if env.get("NEVOD_NO_SLICE_CACHE") != "1":
        out.append("NEVOD_NO_SLICE_CACHE is not 1: the slices of the run would be written to the cache drive")
    if env.get("NEVOD_TICK_CACHE_DIR"):
        out.append("NEVOD_TICK_CACHE_DIR is set (%s): a stray lookup could read another tape" % env.get("NEVOD_TICK_CACHE_DIR"))
    return out


def worker_cmd(leg: str, arm: str = "cap") -> list:
    """The command line of one foreign run. `--one LEG` is what scripts/heavy_gate.py recognises as a heavy lab driver (t<digits>_name.py ... --one)."""
    return [sys.executable, "-u", "-X", "utf8", os.path.abspath(__file__), "--one", leg, "--arm", arm]


def foreign_cap_state(leg: str, arm: str, patch: dict, read=None, path: str = None) -> str:
    """'missing', 'fresh' (a document of THIS patch on THIS champion) or 'stale: <reason>' (t485_reserve.stale_reason)."""
    raw = (read or _read_gz)(path or foreign_cap_path(leg, arm))
    if raw is None:
        return "missing"
    import t485_reserve as R
    card, catalog = FOREIGN_CARDS[leg]
    why = R.stale_reason(raw, {"catalog": catalog, "run_id": card, "config_patch": patch})
    return "fresh" if why is None else "stale: " + why


def build_foreign_doc(leg: str, arm: str, patch: dict, res: dict, cache_dir: str, deposit) -> dict:
    """The document of a foreign cap (or noop) run from what t414_tape_swap.one_arm returned (metrics with hourly_curves, cycles, tick count, tape sha256, seconds, stop-out)."""
    card, catalog = FOREIGN_CARDS[leg]
    m = res.get("metrics") or {}
    return {"leg": leg, "kind": "t588_foreign", "arm": arm, "catalog": catalog, "run_id": card, "window": list(FOREIGN_WINDOW), "deposit": deposit, "config_patch": patch, "cache_dir": cache_dir,
            "tick_count": res.get("tick_count"), "tick_cache_sha256": res.get("tick_cache_sha256"), "spread_pad_pips": res.get("spread_pad_pips"), "seconds": res.get("seconds"),
            "peak_memory_mb": m.get("_peak_memory_mb"), "stop_out": res.get("stop_out"), "liquidation": m.get("net_profit_liquidation"), "max_drawdown": m.get("equity_max_drawdown"),
            "trades": m.get("trades"), "hourly_curves": m.get("hourly_curves") or res.get("hourly_curves"), "cycles": res.get("cycles") or [], "written": time.strftime("%Y-%m-%d %H:%M:%S")}


def foreign_plan(legs: list, ceilings: dict, states: dict, also_nonbinding: bool = False, arm: str = "cap") -> list:
    """What `--run-foreign` would do per leg: [{leg, state ('run' / 'done' / 'skip'), why}]. ceilings = {leg: ceiling cycles in the base window or None (no base)}, states = {leg: foreign_cap_state}.
    The cap arm of a leg with no cycle at the ceiling is a copy of the base: skipped unless `also_nonbinding` (which then VALIDATES the copy claim). The noop arm is a route check and runs for any leg."""
    out = []
    for leg in legs:
        n = ceilings.get(leg)
        st = states.get(leg, "missing")
        if n is None:
            out.append({"leg": leg, "state": "skip", "why": "no base arm in the E4 report"})
        elif arm == "cap" and n == 0 and not also_nonbinding:
            out.append({"leg": leg, "state": "skip", "why": "non-binding: no cycle at the ceiling (use --also-nonbinding to run the copy)"})
        elif st == "fresh":
            out.append({"leg": leg, "state": "done", "why": "document of this patch exists"})
        elif st.startswith("stale"):
            out.append({"leg": leg, "state": "run", "why": "existing document is " + st})
        else:
            out.append({"leg": leg, "state": "run", "why": "no document yet" + ("" if arm != "cap" else "; %d cycle(s) at the ceiling" % n)})
    return out


def prepare_blockers(leg: str, E=None) -> list:
    """Why the mixed cache of a leg cannot be rebuilt from hard links alone: a step of e4_leg_pipeline.prepare that is NOT done (and would ask the feed or the disk). [] = only the links are left."""
    E = E or _e4()
    out = []
    win = E.window_path(leg, E.CACHE)
    if win is None:
        return ["no merged Dukascopy window of %s in %s" % (leg, E.CACHE)]
    if not E._swept(E.sweep_marker(leg), win):
        out.append("the window is not swept (logs/e4_%s_sweep.json does not match the file)" % leg)
    if not E.window_signed(leg):
        out.append("the window is not signed as reviewed")
    if not os.path.exists(E.bars_path(leg)):
        out.append("the H1 bars of the run window are not built")
    plan, why_not = E.current_plan(leg)
    if why_not:
        out.append(why_not)
    return out


def prepare_foreign(legs: list, log=print, E=None) -> int:
    """Rebuild the mixed cache of each leg from hard links of the swept and signed Dukascopy window and bars (+ the Robo window of the conversion pair, + specs): the tail of e4_leg_pipeline.prepare,
    WITHOUT its merge / sweep / sign steps - when any of them is not done this says so and stops: that is the step that may ask the feed, and only the operator's session runs it."""
    E = E or _e4()
    rc = 0
    for leg in legs:
        why = prepare_blockers(leg, E)
        if why:
            log("[T-588] %s: mixed cache NOT built - %s. Run `python -X utf8 scripts/e4_leg_pipeline.py --prepare %s` yourself (that step may ask the Dukascopy feed; this file never does)." % (leg, "; ".join(why), leg))
            rc = 1
            continue
        plan, _why_not = E.current_plan(leg)
        made = E.apply_plan(plan)
        readme = os.path.join(E.mix_dir(leg), "README.txt")
        if not os.path.exists(readme):
            os.makedirs(E.mix_dir(leg), exist_ok=True)
            with io.open(readme, "w", encoding="utf-8") as fh:
                fh.write(E.readme_text(leg, E.conv_pair(leg)))
        left = E.mix_problems(leg)
        if left:
            log("[T-588] %s: the mixed cache is still not fit for the data gate: %s" % (leg, "; ".join(left)))
            rc = 1
        else:
            log("[T-588] %s: mixed cache ready (%d files placed in %s)" % (leg, len(made), E.mix_dir(leg)))
    return rc


def expected_peak_mb(leg: str, bundle: dict = None) -> float:
    """What a foreign run is likely to need: the peak of the base arm with a quarter on top (20000 MB when unknown)."""
    b = bundle if bundle is not None else foreign_bundle(leg)
    pk = ((b or {}).get("meta") or {}).get("peak_memory_mb")
    return float(pk) * 1.25 if pk else 20000.0


def one_foreign(leg: str, arm: str = "cap", log=print, E=None, S=None, cfg: dict = None, bundle_fn=None, env=None, problems=None, path: str = None) -> int:
    """THE WORKER: one foreign run (cap or noop) of a leg in THIS process, which must have been started with the E4 environment. 0 = the document is written (or was fresh), 2 = inputs not ready,
    3 = disk, 6 = the tape differs from the base arm (the document is kept beside as .MISMATCH), 7 = wrong environment, 8 = the patch is invalid. Never calls t414_tape_swap.main() (its sign_theirs()
    may ask the Dukascopy feed). The dependencies (E = e4_leg_pipeline, S = t414_tape_swap, the champion config, the base bundle, the environment, the target path) can be injected."""
    bad = env_problems(env)
    if bad:
        log("[T-588] %s: refused - %s" % (leg, "; ".join(bad)))
        return 7
    E = E or _e4()
    try:
        cfg = cfg if cfg is not None else K.champion_card_config(leg)
        patch = arm_patch(leg, arm, cfg, problems=problems)
    except (ValueError, AssertionError) as e:
        log("[T-588] %s: the %s patch is not usable: %s" % (leg, arm, str(e)[:200]))
        return 8
    bundle = (bundle_fn or foreign_bundle)(leg)
    if bundle is None:
        log("[T-588] %s: no base arm in %s" % (leg, rel(foreign_json_path(leg))))
        return 2
    readme = os.path.join(E.mix_dir(leg), "README.txt")
    mix_left = list(E.mix_problems(leg)) + ([] if os.path.exists(readme) else ["the mixed cache has no README.txt"])
    if mix_left:
        log("[T-588] %s: the mixed cache is not fit - %s. Run --prepare-foreign first." % (leg, "; ".join(mix_left)))
        return 2
    free = E.free_gb(os.path.dirname(E.CACHE) or E.CACHE)
    if free < E.MIN_FREE_GB:
        log("[T-588] %s: %.1f GB free on the cache drive, %.1f needed - the operator decides what to free" % (leg, free, E.MIN_FREE_GB))
        return 3
    path = path or foreign_cap_path(leg, arm)
    state = foreign_cap_state(leg, arm, patch, path=path)
    if state == "fresh":
        log("[T-588] %s: the %s document exists and is fresh: %s" % (leg, arm, rel(path)))
        return 0
    if state.startswith("stale"):
        import t485_reserve as R
        dst = R.beside(path, "stale")
        os.replace(path, dst)
        log("[T-588] %s: the old %s document is %s -> moved to %s" % (leg, arm, state, os.path.basename(dst)))
    if S is None:
        import t414_tape_swap as S
    card, catalog = FOREIGN_CARDS[leg]
    S.configure(leg, card, catalog, theirs=E.mix_dir(leg), d_from=E.RUN_FROM, d_to=E.RUN_TO, tag="t588")
    log("[T-588] %s: arm %s, patch %s, window %s..%s, tape %s" % (leg, arm, json.dumps(patch, sort_keys=True), S.D_FROM, S.D_TO, S.THEIRS))
    res = S.one_arm(arm, S.THEIRS, patch=patch)
    doc = build_foreign_doc(leg, arm, patch, res, S.THEIRS, S.DEPOSIT)
    mism = same_tape(bundle["meta"], doc)
    doc["tape_check"] = mism or ["same tick count and tape sha256 as the base arm"]
    if any(not x.startswith("the base arm carries no") for x in mism):
        _write_gz(path + ".MISMATCH", doc)
        log("[T-588] %s: REFUSED - the run did not read the tape of the base arm: %s (document kept as %s.MISMATCH)" % (leg, "; ".join(mism), os.path.basename(path)))
        return 6
    _write_gz(path, doc)
    log("[T-588] %s: %s run done in %s s, %s ticks, peak %s MB -> %s" % (leg, arm, doc.get("seconds"), doc.get("tick_count"), doc.get("peak_memory_mb"), rel(path)))
    return 0


def _open_run_log(leg: str, arm: str):
    """The log of one worker, appended: logs/t588/run_<LEG>_<arm>.log (DEVNULL when the file cannot be opened - said)."""
    try:
        os.makedirs(STORE, exist_ok=True)
        return open(os.path.join(STORE, "run_%s_%s.log" % (leg, arm)), "a", encoding="utf-8")
    except OSError as e:
        print("[T-588] cannot open the log of %s: %s - the worker's output is dropped" % (leg, e))
        return subprocess.DEVNULL


def run_foreign(legs: list, arm: str = "cap", also_nonbinding: bool = False, screen_below: int = 0, workers: int = 1, wait_heavy: bool = True, log=print, popen=None, sleep=time.sleep, clock=time.time,
                env_fn=None, mem_ok=None, yielding=None, wait_free=None, docs=None, poll: float = 15.0, max_hours: float = 12.0, open_log=None) -> int:
    """THE LAUNCHER: the foreign runs of the plan, `workers` at a time (default one: 12-18 GB each), each in its own child process (--one) with the E4 environment, the memory and the heavy gate asked
    before each start. Resumable (a fresh document is not repeated). 0 = all done, 2 = a mixed cache is not fit, 4 = the heavy gate did not free, 5 = the time ceiling, 3 = a child failed."""
    docs = docs or DiskDocs()
    popen = popen or subprocess.Popen
    open_log = open_log or _open_run_log
    E = _e4()
    env_fn = env_fn or E.env_run
    if mem_ok is None or yielding is None:
        import t509_rank_transfer as K9
        mem_ok = mem_ok or K9.mem_ok
        yielding = yielding or K9.yielding
    ceilings, states, bundles = {}, {}, {}
    for leg in legs:
        cell = {"id": "%s:foreign" % leg, "kind": "foreign", "sym": leg, "era": "foreign", "window": tuple(FOREIGN_WINDOW)}
        got = docs.base(cell)
        ceilings[leg] = None if got is None else ceiling_cycles(got[0], got[1], got[2], screen_levels(docs.cap_level(cell), screen_below))["n"]
        bundles[leg] = docs.foreign_bundle(leg) if hasattr(docs, "foreign_bundle") else None
        cfg = docs.cfg(leg)
        patch = arm_patch(leg, arm, cfg, problems=lambda *_a: [])                                       # the state of the document only: the engine's validation is the worker's job
        states[leg] = foreign_cap_state(leg, arm, patch)
    plan = foreign_plan(legs, ceilings, states, also_nonbinding, arm)
    for p in plan:
        log("[T-588] %-7s %-5s %s" % (p["leg"], p["state"], p["why"]))
    todo = [p["leg"] for p in plan if p["state"] == "run"]
    if not todo:
        return 0
    bad = {leg: E.mix_problems(leg) for leg in todo}
    if any(bad.values()):
        for leg, pr in bad.items():
            if pr:
                log("[T-588] %s: the mixed cache is not fit (%s) - run --prepare-foreign" % (leg, "; ".join(pr)))
        return 2
    live, failed = [], []
    t0 = clock()
    while todo or live:
        for item in list(live):
            p, leg = item
            rc = p.poll()
            if rc is not None:
                live.remove(item)
                if rc != 0:
                    failed.append((leg, rc))
                    log("[T-588] %s: the worker returned %d" % (leg, rc))
                else:
                    log("[T-588] %s: the worker finished" % leg)
        while todo and len(live) < workers:
            need = expected_peak_mb(todo[0], bundles.get(todo[0]))
            if yielding() or not mem_ok(need, None):
                break
            if wait_heavy and not live:
                ok = (wait_free or _wait_heavy_free)("t588 foreign %s" % todo[0])
                if not ok:
                    log("[T-588] the heavy gate did not free within its ceiling - leaving %d leg(s) undone (resumable)" % len(todo))
                    return 4
            leg = todo.pop(0)
            lf = open_log(leg, arm)
            live.append((popen(worker_cmd(leg, arm), cwd=ROOT, env=env_fn(), stdout=lf, stderr=subprocess.STDOUT), leg))
            log("[T-588] %s: worker started (%s)" % (leg, arm))
        if clock() - t0 > max_hours * 3600.0:
            log("[T-588] time ceiling of %.0f h: %d leg(s) not started, %d running - leaving (resumable)" % (max_hours, len(todo), len(live)))
            return 5
        if todo or live:
            sleep(poll)
    log("[T-588] foreign runs done; failed %d" % len(failed))
    return 3 if failed else 0


def _wait_heavy_free(label: str) -> bool:
    import heavy_gate as HG
    return HG.wait_until_free(label, max_wait_h=6.0)


# ------------------------------------------------------------------ the documents on disk

class DiskDocs:
    """The documents of the cells on disk, memoized per process. The interface (base, cap, noop, metric, cap_level, identity_problem, ...) is what evaluate_cell, mini_check and the plan use; the self-test
    injects a fake with the same methods. identity=False (the control of the 13 original cells) accepts the saved cap documents as they were published."""

    def __init__(self, identity: bool = True):
        self.identity = identity
        self._picks, self._cfg, self._fb, self._m, self._keep = {}, {}, {}, {}, []

    def cfg(self, sym: str) -> dict:
        if sym not in self._cfg:
            self._cfg[sym] = K.champion_card_config(sym)
        return self._cfg[sym]

    def cap_level(self, cell: dict) -> dict:
        return cap_levels_of(self.cfg(cell["sym"]))

    def foreign_bundle(self, leg: str):
        if leg not in self._fb:
            self._fb[leg] = foreign_bundle(leg)
        return self._fb[leg]

    def _clean_pick(self, sym: str, era: str):
        if sym not in self._picks:
            self._picks[sym] = T._era_pick(T.era_docs(sym, False))
        return self._picks[sym].get(era)

    def base(self, cell: dict):
        a, b = window_epochs(cell)
        if cell["kind"] == "foreign":
            bd = self.foreign_bundle(cell["sym"])
            return None if bd is None else (bd["doc"], a, b)
        pick = self._clean_pick(cell["sym"], cell["era"])
        if pick is None:
            return None
        return T._common_view(pick, cell["era"]), a, b

    def base_ref(self, cell: dict) -> str:
        if cell["kind"] == "foreign":
            return rel(foreign_json_path(cell["sym"])) + " (Dukascopy arm)"
        try:
            got = self.base(cell)
        except T.NoCommonRun:
            return "NO CLEAN-START BASE"
        return "-" if got is None else rel(got[0].get("_path", "?"))

    def cap_path(self, cell: dict, arm: str = "cap") -> str:
        if cell["kind"] == "foreign":
            return foreign_cap_path(cell["sym"], arm)
        return K.run_path(cell["sym"], cell["era"], arm)

    def _arm(self, cell: dict, arm: str):
        p = self.cap_path(cell, arm)
        if not os.path.exists(p):
            return None
        doc = foreign_cap_doc(cell["sym"], arm) if cell["kind"] == "foreign" else _read_gz(p)
        if doc is None:
            return None
        doc.setdefault("_path", p)
        a, b = window_epochs(cell)
        return doc, a, b

    def cap(self, cell: dict):
        return self._arm(cell, "cap")

    def doc_time(self, doc: dict):
        """When the file of a run document was written (epoch), None when it has no file."""
        p = doc.get("_path")
        try:
            return os.path.getmtime(p) if p else None
        except OSError:
            return None

    def engine_time(self):
        return engine_commit_time()

    def noop(self, cell: dict):
        return self._arm(cell, "noop")

    def metric(self, doc: dict, a: int, b: int) -> dict:
        key = (id(doc), a, b)
        if key not in self._m:
            self._keep.append(doc)
            self._m[key] = K.cell_metric(doc, a, b)
        return self._m[key]

    def identity_problem(self, cell: dict, doc: dict):
        """Why a cap document is not THIS patch on THIS champion (t485_reserve.stale_reason); None = it is."""
        if not self.identity:
            return None
        import t485_reserve as R
        sym = cell["sym"]
        patch = cap_patch(sym, self.cfg(sym), problems=lambda *_a: [])
        if cell["kind"] == "foreign":
            card, catalog = FOREIGN_CARDS[sym]
            want = {"catalog": catalog, "run_id": card, "config_patch": patch}
        else:
            want = R.doc_identity(sym, patch)
        return R.stale_reason(doc, want)

    def tape_check(self, cell: dict, cdoc: dict) -> list:
        """[(tag, text)] about the input of the cap run: foreign = the tick count and the tape sha256 against the base arm (hard); clean = the tick counts (hard only when the windows are the same)."""
        if cell["kind"] == "foreign":
            bd = self.foreign_bundle(cell["sym"])
            if bd is None:
                return [("FAIL", "no base arm to compare the tape with")]
            probs = same_tape(bd["meta"], {"tick_count": cdoc.get("ticks"), "tick_cache_sha256": cdoc.get("tick_cache_sha256")})
            hard = [x for x in probs if not x.startswith("the base arm carries no")]
            if hard:
                return [("FAIL", x) for x in hard]
            return [("PASS", "tape: tick count %s and sha256 equal to the base arm" % cdoc.get("ticks"))] + [("INFO", x) for x in probs]
        got = self.base(cell)
        bdoc = got[0] if got else {}
        bw, cw = run_window_of(bdoc), run_window_of(cdoc)
        txt = "ticks: base %s (run %s), cap run %s (run %s)" % (bdoc.get("ticks"), "..".join(map(str, bw)), cdoc.get("ticks"), "..".join(map(str, cw)))
        if bw == cw:
            return [("PASS" if bdoc.get("ticks") == cdoc.get("ticks") else "FAIL", txt + " - the same run window: the tick counts must be equal")]
        return [("INFO", txt + " - the base run is longer than the cell window, the counts are not comparable")]


# ------------------------------------------------------------------ the mini-run judgement

_ENGINE_T: dict = {}


def engine_commit_time(root: str = ROOT, run=None):
    """Epoch (UTC) of the last commit that touched python_bridge/engine, asked from git (read-only, the commit time only - no source is read); None when git cannot say (said). The base documents of the
    clean cells were made before the T-523 merge of 04.10 (e3ee6f2b), the cap runs after it."""
    key = (root, run is None)
    if run is None and key in _ENGINE_T:
        return _ENGINE_T[key]
    try:
        from gitenv import clean_env
        r = (run or subprocess.run)(["git", "-C", root, "log", "-1", "--format=%ct", "--", "python_bridge/engine"], capture_output=True, text=True, timeout=60, env=clean_env())
        out = (r.stdout or "").strip()
        val = int(out) if out else None
    except (OSError, ValueError, subprocess.SubprocessError, ImportError) as e:
        print("[T-588] cannot ask git for the last engine commit: %s" % str(e)[:100])
        val = None
    if run is None:
        _ENGINE_T[key] = val
    return val


def engine_between(older_t, newer_t, engine_t):
    """True when the engine changed between the making of two documents: the older was made BEFORE the last engine commit and the newer AT or after it; None when a time is unknown."""
    if older_t is None or newer_t is None or engine_t is None:
        return None
    return older_t < engine_t <= newer_t


def pair_engine_between(docs, older_doc: dict, newer_doc: dict):
    """engine_between for two run documents through the document source (doc_time / engine_time); None when the source cannot tell."""
    dtf, etf = getattr(docs, "doc_time", None), getattr(docs, "engine_time", None)
    if dtf is None or etf is None:
        return None
    return engine_between(dtf(older_doc), dtf(newer_doc), etf())


def fmt_t(t) -> str:
    return "?" if t is None else dt.datetime.utcfromtimestamp(t).strftime("%Y-%m-%d %H:%M UTC")


def prefix_report(base_doc: dict, cap_doc: dict, t1: int) -> dict:
    """Everything that happened before epoch t1 (the open time of the first ceiling cycle of the base: the lever cannot have acted before it) compared between the base and the cap run:
    the cycles that CLOSED before t1 (side, levels, open, close, profit) and the hourly rows that ended at or before t1 (floating and margin of both sides).
    {cycles_n, cycles_equal, cycles_same_shape (the same cycles by side, depth, open and close), profit_diffs (their profits that differ), max_profit_diff, hours_n, hours_equal, first_diff,
    drift}. DRIFT = the same cycles and the same hourly rows but another profit on some of them: the two documents were made by different engine versions (the T-523 merge of 04.10 moved a few
    cycle profits of AUDCAD mid), not by the lever; any other difference before t1 is a different run."""
    def shapes(doc):
        out = {}
        for c in doc.get("cycles_raw") or []:
            if c.get("closed") and c.get("close_time"):
                cl = _ts(c["close_time"])
                if cl is not None and cl < t1:
                    out.setdefault((c.get("direction"), c.get("levels"), str(c.get("open_time")), str(c.get("close_time"))), []).append(float(c.get("profit") or 0.0))
        return out

    def rows(doc):
        out = {}
        for side in ("long", "short"):
            sd = (doc.get("sides") or {}).get(side) or {}
            ep, fl, mg = sd.get("hour_epoch") or [], sd.get("floating_close") or [], sd.get("margin_close") or []
            for i, e in enumerate(ep):
                if e + 3600 <= t1:
                    out[(side, e)] = (fl[i] if i < len(fl) else None, mg[i] if i < len(mg) else None)
        return out

    def same(x, y):
        if x is None or y is None:
            return x is None and y is None
        return abs(x - y) <= 1e-6

    s1, s2 = shapes(base_doc), shapes(cap_doc)
    same_shape = set(s1) == set(s2) and all(len(s1[k]) == len(s2[k]) for k in s1)
    diffs = []
    first = None
    if same_shape:
        for k in s1:
            for x, y in zip(sorted(s1[k]), sorted(s2[k])):
                if abs(x - y) > 1e-6:
                    diffs.append((k, x, y))
        if diffs:
            k0, x0, y0 = diffs[0]
            first = "%d cycle(s) closed before the first ceiling cycle have the same side, depth, open and close but another profit (largest difference %.6f; first %s: base %.6f, cap run %.6f)" % (
                len(diffs), max(abs(x - y) for _k, x, y in diffs), k0, x0, y0)
    else:
        only1 = [k for k in s1 if k not in s2]
        only2 = [k for k in s2 if k not in s1]
        first = "cycles closed before the first ceiling cycle differ: %d only in the base (first %s), %d only in the cap run (first %s)" % (len(only1), only1[:1], len(only2), only2[:1])
    h1, h2 = rows(base_doc), rows(cap_doc)
    hours_equal = set(h1) == set(h2)
    if hours_equal:
        for k in h1:
            if not (same(h1[k][0], h2[k][0]) and same(h1[k][1], h2[k][1])):
                hours_equal = False
                first = first or "hourly row %s differs: base %s, cap run %s" % (k, h1[k], h2[k])
                break
    else:
        first = first or "the hourly rows before the first ceiling cycle are not the same set (base %d, cap run %d)" % (len(h1), len(h2))
    return {"cycles_n": sum(len(v) for v in s1.values()), "cycles_equal": same_shape and not diffs, "cycles_same_shape": same_shape, "profit_diffs": len(diffs),
            "max_profit_diff": max([abs(x - y) for _k, x, y in diffs] or [0.0]), "hours_n": len(h1), "hours_equal": hours_equal, "first_diff": first,
            "drift": bool(diffs and hours_equal)}      # diffs is filled only when the cycles are the same ones


def mini_check(cell: dict, docs, patch_of=cap_patch) -> dict:
    """The judgement of a mini-run on one cell: the numbers that could only appear if the patch fired. {lines, ok (True / False / None when the cap document is not there yet), drift}.
    FAIL = the cap run is not what it should be (patch, champion, window, ceiling cycles left, a different tape, a divergence before the lever could act that nothing explains); DRIFT = the base
    document differs from the cap run before the lever acts AND the base is older than the last commit in python_bridge/engine while the cap run is not (another engine version made it): not an error
    of the cap run, but the pair is not strictly paired and a base of the current engine (the noop arm) is the cure."""
    L, fails, drift = [], [], []

    def add(tag, text):
        L.append("  [%-4s] %s" % (tag, text))
        if tag == "FAIL":
            fails.append(text)
        elif tag == "DRIFT":
            drift.append(text)
    L.append("MINI-CHECK %s (%s)" % (cell["id"], cell["kind"]))
    try:
        bgot = docs.base(cell)
    except T.NoCommonRun as e:
        bgot = None
        add("FAIL", "no clean-start base: %s" % str(e)[:100])
    if bgot is None:
        if not fails:
            add("FAIL", "base document missing")
        return {"lines": L, "ok": False, "drift": False}
    bdoc, a, b = bgot
    level = docs.cap_level(cell)
    cb = ceiling_cycles(bdoc, a, b, level)
    add("INFO", "base: %d ceiling cycle(s) in the window (%d whole, %d straddling)%s" % (cb["n"], cb["whole"], cb["straddling"],
        "; first opened %s" % dt.datetime.utcfromtimestamp(cb["first_open"]).strftime("%Y-%m-%d %H:%M:%S") if cb["first_open"] else ""))
    cgot = docs.cap(cell)
    if cgot is None:
        L.append("  [NA  ] cap document not there yet: %s" % rel(docs.cap_path(cell)))
        return {"lines": L, "ok": None, "drift": False}
    cdoc, ca, cbb = cgot
    want = patch_of(cell["sym"])
    have = cdoc.get("config_patch")
    add("PASS" if _norm(have) == _norm(want) else "FAIL", "config_patch in the document %s, computed now %s" % (json.dumps(have, sort_keys=True), json.dumps(want, sort_keys=True)))
    why = docs.identity_problem(cell, cdoc)
    add("PASS" if why is None else "FAIL", "champion and patch identity (t485_reserve.stale_reason)" + ("" if why is None else ": " + why))
    wanted_window = list(cell["window"])
    add("PASS" if list(cdoc.get("window") or []) == wanted_window else "FAIL", "window %s, wanted %s" % (cdoc.get("window"), wanted_window))
    cc = ceiling_cycles(cdoc, ca, cbb, level)
    if cb["n"] == 0:
        add("NA", "non-binding in the base (no cycle at the ceiling): nothing can fire; the cap run should be a copy (identical inside the window: %s)" % identical_inside(bdoc, cdoc, a, b))
    else:
        add("PASS" if cc["n"] == 0 else "FAIL", "ceiling cycles: base %d -> cap run %d (must be 0: the number that could only appear if the patch fired)" % (cb["n"], cc["n"]))
        if cb["first_open"] is not None:
            pr = prefix_report(bdoc, cdoc, cb["first_open"])
            eb = pair_engine_between(docs, bdoc, cdoc)
            when = dt.datetime.utcfromtimestamp(cb["first_open"]).strftime("%Y-%m-%d %H:%M:%S")
            if pr["cycles_equal"] and pr["hours_equal"]:
                add("PASS", "before the first ceiling cycle (%s) the runs are the same: %d cycles closed before it and %d hourly rows equal" % (when, pr["cycles_n"], pr["hours_n"]))
            elif eb:
                add("DRIFT", "before the first ceiling cycle (%s) the runs are NOT the same - %s. The base was made %s, the last commit in python_bridge/engine is of %s, the cap run was made %s: ENGINE DRIFT of "
                    "the base, not an error of the cap run. A base of the current engine: `python -X utf8 scripts/t514_lever_tournament.py --run %s --arms noop --eras %s`" % (
                        when, pr["first_diff"], fmt_t(docs.doc_time(bdoc)), fmt_t(docs.engine_time()), fmt_t(docs.doc_time(cdoc)), cell["sym"], cell["era"]))
            else:
                add("FAIL", "before the first ceiling cycle (%s) the runs are NOT the same - %s%s" % (when, pr["first_diff"], "" if eb is False else " (the age of the documents against the engine could not be told)"))
        add("INFO", "inside the window the cap run is %s the base" % ("IDENTICAL to" if identical_inside(bdoc, cdoc, a, b) else "different from"))
    for tag, text in docs.tape_check(cell, cdoc):
        add(tag, text)
    ngot = docs.noop(cell)
    if ngot is not None:
        ndoc, na, nb = ngot
        same = identical_inside(bdoc, ndoc, a, b)
        ebn = pair_engine_between(docs, bdoc, ndoc)
        if same:
            add("PASS", "OFF-equality of the route: the noop arm is IDENTICAL to the base inside the window")
        elif ebn:
            add("DRIFT", "the noop arm differs from the base inside the window and the base is older than the last commit in python_bridge/engine: engine drift of the base (the noop arm is the base of the current engine)")
        else:
            add("FAIL", "OFF-equality of the route: the noop arm is DIFFERENT from the base inside the window and no engine commit lies between them")
        if cb["first_open"] is not None:
            pn = prefix_report(ndoc, cdoc, cb["first_open"])
            okn = pn["cycles_equal"] and pn["hours_equal"]
            add("PASS" if okn else "FAIL", "the noop arm and the cap run (one engine) agree before the first ceiling cycle: %d cycles closed before it and %d hourly rows%s" % (pn["cycles_n"], pn["hours_n"], "" if okn else " - " + str(pn["first_diff"])))
    add("INFO", "cap run: %s s, peak %s MB, %s ticks" % (cdoc.get("seconds"), cdoc.get("peak_memory_mb"), cdoc.get("ticks")))
    L.append("MINI-CHECK %s: %s" % (cell["id"], ("PASS" if not drift else "PASS with DRIFT of the base (%d)" % len(drift)) if not fails else "FAIL (%d)" % len(fails)))
    return {"lines": L, "ok": not fails, "drift": bool(drift)}


# ------------------------------------------------------------------ the known-answer control and the plan

def original_cells() -> list:
    """The 13 original early/mid cap cells of T-514 (7 legs x 2 eras; USDCAD early did not bind and was never run)."""
    out = []
    for sym in K.LEGS:
        for era in ("early", "mid"):
            if sym == "USDCAD" and era == "early":
                continue
            out.append({"id": "%s:%s" % (sym, era), "kind": "orig", "sym": sym, "era": era, "window": tuple(T.COMMON_ERA[era])})
    return out


def control13(docs=None, out=print) -> dict:
    """The known-answer control: the judging code fed the 13 original cells (saved documents only). The t514 verdict must give KNOWN_13; the literal rule is printed beside it."""
    docs = docs or DiskDocs(identity=False)
    recs = []
    for c in original_cells():
        r = evaluate_cell(c, docs, check_identity=False)
        recs.append(r)
        m, b = r["cap"], r["base"]
        out("  %-15s base ratio %8.3f floor %8.0f | cap ratio %8s floor %8s | t514 %-4s | rule %-10s | ceiling cycles %s%s" % (
            c["id"], b["yearly"] if b and b["yearly"] is not None else float("nan"), b["floor"] if b else float("nan"),
            "-" if not m or m["yearly"] is None else "%8.3f" % m["yearly"], "-" if not m else "%.0f" % m["floor"], r["t514"] or "-", r["status"],
            r["ceil_base"]["n"] if r["ceil_base"] else "-", ("  " + "; ".join(r["flags"])) if r["flags"] else ""))
    got = t514_tally(recs)
    st = tally(recs)
    ok = (got == KNOWN_13 and len(recs) == 13)
    out("KNOWN-ANSWER CONTROL: t514 verdict over %d cells = %d win, %d loss, %d tie; expected %d-%d-%d (T-522.1) -> %s" % (
        len(recs), got["win"], got["loss"], got["tie"], KNOWN_13["win"], KNOWN_13["loss"], KNOWN_13["tie"], "OK" if ok else "RED - the judging code is rejected, do not publish its numbers"))
    out("  the registered literal rule on the same cells: %d won, %d lost, %d non-binding, %d other (the lenient scale: no tie band)" % (
        st[WON], st[LOST], st[NONBINDING], st[PENDING] + st[UNMEASURED] + st[NOBASE]))
    return {"ok": ok, "t514": got, "status": st, "records": recs}


def data_status_clean(sym: str, d0: str, d1: str) -> str:
    """Are the signed tick windows of the leg and of its conversion pair there for [d0, d1 + grace] (the Dukascopy history cache)?"""
    try:
        import t470_history as H
        from python_bridge import tick_cache
        lo = dt.datetime.strptime(d0, "%Y-%m-%d")
        hi = dt.datetime.strptime(d1, "%Y-%m-%d") + dt.timedelta(days=H.GRACE_DAYS)
        conv = H.conv_pair(sym)
        parts = []
        for s in [sym] + ([conv] if conv else []):
            p = tick_cache._find_covering_window(s, lo, hi, H.CACHE)
            if p is None:
                parts.append("%s window MISSING" % s)
                continue
            q = _read_json(p + ".quality.json") or {}
            parts.append("%s window %s" % (s, "signed" if q.get("verified") else "UNSIGNED"))
        return "; ".join(parts)
    except Exception as e:                                             # noqa: BLE001 - a status line must not kill the plan, but it says why it is missing
        print("[T-588] data status of %s not checked: %s: %s" % (sym, type(e).__name__, str(e)[:80]))
        return "not checked"


def data_status_foreign(leg: str) -> str:
    try:
        E = _e4()
        win = E.window_path(leg, E.CACHE)
        parts = ["window %s" % ("-" if win is None else ("signed" if E.window_signed(leg) else "UNSIGNED")), "bars %s" % ("ok" if os.path.exists(E.bars_path(leg)) else "MISSING")]
        if os.path.exists(os.path.join(E.mix_dir(leg), "README.txt")):
            pr = E.mix_problems(leg)
            parts.append("mix %s" % ("READY" if not pr else "PROBLEMS(%d)" % len(pr)))
        else:
            parts.append("mix ABSENT (--prepare-foreign)")
        return "; ".join(parts)
    except Exception as e:                                             # noqa: BLE001
        print("[T-588] data status of %s not checked: %s: %s" % (leg, type(e).__name__, str(e)[:80]))
        return "not checked"


def plan_row(cell: dict, docs, with_data: bool = True) -> dict:
    row = {"cell": cell, "base": "MISSING", "cap": "-", "ceil": None, "plan": "?", "data": ""}
    try:
        got = docs.base(cell)
    except T.NoCommonRun as e:
        got = None
        row["base"] = "NO CLEAN-START BASE (%s)" % str(e)[:60]
    if got is not None:
        row["base"] = docs.base_ref(cell)
        row["ceil"] = ceiling_cycles(got[0], got[1], got[2], docs.cap_level(cell))
    cgot = docs.cap(cell)
    if cgot is not None:
        why = docs.identity_problem(cell, cgot[0])
        row["cap"] = rel(docs.cap_path(cell)) + (" (STALE: %s)" % why if why else "")
    if row["ceil"] is None:
        row["plan"] = "NO BASE"
    elif row["ceil"]["n"] == 0:
        row["plan"] = "SKIP (non-binding)"
    elif cgot is not None and row["cap"].find("(STALE") < 0:
        row["plan"] = "DONE"
    else:
        row["plan"] = "RUN" if cgot is None else "RERUN (stale)"
    if with_data:
        row["data"] = data_status_foreign(cell["sym"]) if cell["kind"] == "foreign" else data_status_clean(cell["sym"], cell["window"][0], cell["window"][1])
    return row


def render_plan(rows: list) -> str:
    L = ["T-588 PLAN: the 12 cells", "%-15s %-8s %-23s %-6s %-20s %s" % ("cell", "kind", "window", "ceil", "plan", "data")]
    for r in rows:
        c = r["cell"]
        ce = r["ceil"]
        L.append("%-15s %-8s %-23s %-6s %-20s %s" % (c["id"], c["kind"], "%s..%s" % c["window"], "-" if ce is None else "%d%s" % (ce["n"], ("(%ds)" % ce["straddling"]) if ce["straddling"] else ""), r["plan"], r["data"]))
    L.append("")
    for r in rows:
        L.append("  %-15s base: %s" % (r["cell"]["id"], r["base"]))
        L.append("  %-15s cap : %s" % ("", r["cap"]))
    L.append("")
    L.append("ceil = cycles that reached the ceiling inside the window ((Ns) = of them straddling the window edge); non-binding cells need no cap run (a copy of the base).")
    return "\n".join(L) + "\n"


# ------------------------------------------------------------------ the report

def fnum(v, fmt="%.0f") -> str:
    return "-" if v is None or v != v else fmt % v


def fch(v) -> str:
    return "-" if v is None else "%+.1f%%" % (100.0 * v)


def row_text(rec: dict) -> str:
    c = rec["cell"]
    b, m = rec["base"], rec["cap"]
    d = rec["d"] or {}
    ce = rec["ceil_base"]
    cc = rec["ceil_cap"]
    ceil = "-" if ce is None else "%d/%s" % (ce["n"], "-" if cc is None else cc["n"])
    return "%-15s %-9s %-23s | %9s %8s %7s %6s | %9s %8s %7s %6s | %7s %7s %7s | %-7s %-10s %-4s %-5s | %s" % (
        c["id"], c["kind"], "%s..%s" % tuple(c["window"]),
        fnum(None if b is None else b["income"] / b["years"]), fnum(None if b is None else b["floor"]), fnum(None if b is None else b["yearly"], "%.3f"), "-" if b is None else b["trades"],
        fnum(None if m is None else m["income"] / m["years"]), fnum(None if m is None else m["floor"]), fnum(None if m is None else m["yearly"], "%.3f"), "-" if m is None else m["trades"],
        fch(d.get("d_inc")), fch(d.get("d_floor")), fch(d.get("d_ratio")), ceil, rec["status"], rec["t514"] or "-", rec.get("base_kind", "saved"), "; ".join(rec["flags"]) or "-")


READINGS = (("R1", "as registered and reported", dict(), False),
            ("R2", "a cell whose cap run differs from the base is read as binding although no cycle reached the ceiling", dict(bind_if_differs=True), False),
            ("R3", "the identity clause of note_1011e (4) switched off (a cap run identical to the base is LOST on an equal ratio)", dict(identity_clause=False), False),
            ("R4", "R2 and R3 together", dict(bind_if_differs=True, identity_clause=False), False),
            ("R5", "the 2% band of t514 applied to the won cells (a won cell the band calls a tie is a TIE, not a win)", dict(), True))


def reading_counts(records: list, kw: dict, band: bool = False) -> dict:
    """{group: {WON, LOST, NONBINDING, 'tie', 'other'}} of the records under one reading (`band`: a WON cell the t514 band does not call a win is counted as a tie)."""
    out = {}
    for key, grp in (("clean", [r for r in records if r["cell"]["kind"] == "clean"]), ("foreign", [r for r in records if r["cell"]["kind"] == "foreign"]), ("all", records)):
        c = {WON: 0, LOST: 0, NONBINDING: 0, "tie": 0, "other": 0}
        for r in grp:
            s = judge(r, **kw)
            if band and s == WON and r.get("t514") != "win":
                c["tie"] += 1
            elif s in (WON, LOST, NONBINDING):
                c[s] += 1
            else:
                c["other"] += 1
        out[key] = c
    return out


def readings_text(records: list) -> list:
    """The lines 'READINGS THAT CHANGE A VERDICT': counts and the verdicts of predict_1011r (a), (b), (c) under every reading (the registered one is R1)."""
    L = ["", "READINGS THAT CHANGE A VERDICT (R1 is the registered reading and the only one used; the others are printed for the reader): won / lost / non-binding (+ ties) | predict_1011r (a), (b), (c)"]
    for name, text, kw, band in READINGS:
        rc = reading_counts(records, kw, band)

        def cell_(k):
            c = rc[k]
            return "%d/%d/%d%s" % (c[WON], c[LOST], c[NONBINDING], ("+%d" % c["tie"]) if band else "")
        st = ["HIT" if rc[k][WON] >= need else "MISS" for k, need in (("clean", PRED_CLEAN_WINS), ("foreign", PRED_FOREIGN_WINS), ("all", PRED_ALL_WINS))]
        L.append("  %s  clean %-6s foreign %-6s together %-7s | (a) %-4s (b) %-4s (c) %-4s  %s" % (name, cell_("clean"), cell_("foreign"), cell_("all"), st[0], st[1], st[2], text))
    return L


def decomposition_text(records: list) -> list:
    """Which half of the ratio moved, and how the events are spread (the project rule: say it, do not leave it to the columns)."""
    ch = [r for r in records if r.get("cap") is not None and r.get("base") is not None and r.get("identical") is False]
    L = []
    if not ch:
        return L
    dfl = [100.0 * r["d"]["d_floor"] for r in ch if r["d"].get("d_floor") is not None]
    higher = sum(1 for r in ch if r["cap"]["yearly"] is not None and r["base"]["yearly"] is not None and r["cap"]["yearly"] > r["base"]["yearly"])
    bind = [r for r in records if r["status"] in (WON, LOST)]
    pos = [r for r in bind if r["base"]["income"] is not None and r["base"]["income"] > 0 and r["cap"] is not None]
    inc_down = sum(1 for r in pos if r["cap"]["income"] < r["base"]["income"])
    L.append("")
    L.append("DECOMPOSITION (which half moved): the cap run differs from the base in %d cells; the floor of the lever is lower in %d of them (from %+.1f%% to %+.1f%%), the yearly ratio is higher in %d of them; "
             "income of the lever is lower in %d and higher in %d of the %d binding cells with a positive base income." % (
                 len(ch), sum(1 for x in dfl if x < 0), min(dfl), max(dfl), higher, inc_down, len(pos) - inc_down, len(pos)))
    n_all = sum(r["ceil_base"]["n"] for r in bind)
    if n_all:
        top = max(bind, key=lambda r: r["ceil_base"]["n"])
        wr = [(r["ceil_base"]["n"], r["d"]["d_ratio"]) for r in bind if r["d"].get("d_ratio") is not None]
        wmean = (sum(n * d for n, d in wr) / float(sum(n for n, _d in wr))) if wr else None
        med = _median([d for _n, d in wr])
        L.append("EVENTS: the binding cells hold %d cycles at the ceiling, %d of them (%.0f%%) in %s; the change of the yearly ratio over the binding cells with a positive base ratio is %s unweighted (median) and %s "
                 "weighted by the number of ceiling cycles." % (n_all, top["ceil_base"]["n"], 100.0 * top["ceil_base"]["n"] / n_all, top["cell"]["id"],
                                                                 "%+.1f%%" % (100.0 * med) if med is not None else "-", "%+.1f%%" % (100.0 * wmean) if wmean is not None else "-"))
    return L


GBPNZD_NOTE = ("GBPNZD:foreign (non-binding, cap run different): the independent reader (docs/reports/T588_reader_recount.txt, section D) found the first difference in one SELL cycle opened 2023-05-23 03:15: "
               "14 knees in the base, 13 in the cap run; 752 cycles before it are identical, the whole effect of the cell (ratio +3.1%, floor -2.5%) is that one cycle; 20 other cycles with 14 knees pass unchanged. "
               "The hypothesis 'stops and tiers follow the ceiling' does NOT fit: on the sell side the patch changes only max_open_orders. The mechanism is not traced (the engine is closed to a lab session): DEBT T-592.")


def render(records: list, now: str = None) -> str:
    """The report text. Line 2 is the provenance line (the lab's provenance check wants the marker in the head of the file)."""
    now = now or time.strftime("%Y-%m-%d %H:%M")
    pr = predictions(records)
    gc = pr["groups"]
    L = ["T-588: THE LADDER ONE KNEE SHORTER (arm cap of T-514) REPLICATED ON 12 CELLS - 7 NEVER SEEN BY THE TOURNAMENT (6 CLEAN + GBPNZD ON THE DUKASCOPY TAPE) AND 5 LEGS SEEN IN T-514 ON THE BROKER TAPE OF THE SAME PERIOD - PAIRED PER CELL AGAINST THE BASE OF THE SAME WINDOW",
         "ПРОИСХОЖДЕНИЕ: scripts/t588_cap_replication.py --report, %s; saved run documents (logs/t485_hist, logs/t588, docs/reports/T414_tape_swap_<LEG>.json); money = the piggy bank of T-411/T-508 on the hourly legs "
         "(t514.cell_metric: income = closed cycles + the floating at the end of the window, floor = the least capital the machine lives through); both arms of a pair run in one cost world "
         "(the tape's own bid/ask, no book pad); the window of every cell is in its row" % now,
         "",
         "RULE (registered 11.10 19:08, implementation choices note_1011c before the first cap run of the new cells): (1) WON = the yearly ratio of the lever STRICTLY higher than the base AND its floor NOT higher; "
         "LOST otherwise when the ceiling binds. (2) the t514 verdict (tie band 2% of the larger ratio, at least 0.005) is printed beside it for comparability with the 7-1-5 of T-522.1. "
         "(3) NON-BINDING = no cycle with 15 knees inside the window (or a cap run identical to the base inside it): neither won nor lost; a cycle that opens inside and closes outside the window, or never, "
         "counts as binding and is flagged (s). (4) a negative base income does not exclude a cell, it is flagged. (5) bases (note_1011e, registered 22:52 before the noop runs): the clean cells are judged against the fresh noop arm of the CURRENT engine "
         "(the saved documents of 02-03.10 are the sensitivity), the foreign cells against the E4 arms of 11.10.",
         "",
         "%-15s %-9s %-23s | %9s %8s %7s %6s | %9s %8s %7s %6s | %7s %7s %7s | %-7s %-10s %-4s %-5s | %s" % (
             "cell", "kind", "window", "inc/yr", "floor", "ratio", "trades", "inc/yr", "floor", "ratio", "trades", "d inc", "d floor", "d ratio", "ceil b/c", "T-588", "t514", "base", "flags"),
         "%-15s %-9s %-23s | %-34s | %-34s | %-23s |" % ("", "", "", "BASE (noop now / E4 arm / saved)", "LEVER (cap: ceiling one knee lower)", "change of the lever")]
    for r in records:
        L.append(row_text(r))
    L.append("")
    L.append("ceil b/c = cycles at the ceiling inside the window, base / cap run (the cap run must have 0). inc/yr = income per year of the window. The percentages are relative to the base and exist only on a positive base.")
    nb = [r["cell"]["id"] for r in records if r["status"] == NONBINDING]
    pe = [r["cell"]["id"] for r in records if r["status"] == PENDING]
    L.append("NON-BINDING CELLS (neither won nor lost): %s" % (", ".join(nb) or "none"))
    L.append("PENDING CELLS (binding, no cap document yet): %s" % (", ".join(pe) or "none"))
    old_base = [r["cell"]["id"] for r in records if (r.get("prefix") or {}).get("engine_between") and not (r["prefix"]["cycles_equal"] and r["prefix"]["hours_equal"])]
    L.append("BASE OLDER THAN THE ENGINE (not strictly paired; a noop base of the current engine is the cure): %s" % (", ".join(old_base) or "none"))
    L.append("")
    sens = [r for r in records if r.get("saved")]
    if sens:
        L.append("")
        L.append("SENSITIVITY TO THE BASE (the clean cells are judged against the fresh noop arm; the saved base of 02-03.10 is shown beside it):")
        for r in sens:
            s = r["saved"]
            L.append("  %-15s noop base: %-10s | saved base: %-10s | t514 %-4s / %-4s | %s" % (r["cell"]["id"], r["status"], s["status"], r["t514"] or "-", s["t514"] or "-", "DEPENDS ON THE BASE" if r["status"] != s["status"] else "same"))
        sc = {k_: sum(1 for r in sens if r["saved"]["status"] == k_) for k_ in (WON, LOST, NONBINDING, PENDING)}
        L.append("  the clean cells against the SAVED bases (the count written in note_1011d before the noop runs): %d won / %d lost / %d non-binding / %d pending of %d" % (sc[WON], sc[LOST], sc[NONBINDING], sc[PENDING], len(sens)))
    L.append("")
    L.append("COUNTS BY THE REGISTERED RULE (won / lost / non-binding / pending of the group):")
    for name, key in (("clean (6)", "clean"), ("foreign (6)", "foreign"), ("together (12)", "all")):
        s = gc[key]["status"]
        t = gc[key]["t514"]
        L.append("  %-14s %d / %d / %d / %d of %d   | t514 verdict (2%% band): win %d, loss %d, tie %d" % (name, s[WON], s[LOST], s[NONBINDING], s[PENDING], gc[key]["n"], t["win"], t["loss"], t["tie"]))
    bt = t514_tally([r for r in records if r["status"] in (WON, LOST)])
    L.append("  t514 verdict over the BINDING cells only (the 13 cells of T-522.1 all bind, so this is the figure to put beside its 7-1-5): win %d, loss %d, tie %d of %d; the all-cells line above counts the cells that are copies of the base as ties" % (
        bt["win"], bt["loss"], bt["tie"], sum(bt.values())))
    L.append("  reference (T-522.1): the 13 original early/mid cap cells read 7 win, 1 loss, 5 tie by the t514 verdict; all 20 cells 9-3-8; the same 13 cells by the literal rule read 11 won, 2 lost (--control13).")
    L.append("")
    L.append("PREDICTION predict_1011r (docs/tasks.yaml T-588, written before any run) AGAINST THE NUMBERS:")
    for it in pr["items"]:
        L.append("  (%s) %s: %s - %s" % (it["name"], it["text"], it["state"], it["detail"]))
    fb = gc["foreign"]["status"]
    L.append("  note: non-binding cells cannot win, so the foreign wins possible are at most %d of 6; (b) needs all of them." % (6 - fb[NONBINDING]))
    L += readings_text(records)
    L += decomposition_text(records)
    differs = [r for r in records if r["status"] == NONBINDING and r.get("identical") is False]
    for r in differs:
        L.append("")
        L.append(GBPNZD_NOTE if r["cell"]["id"] == "GBPNZD:foreign" else "%s (non-binding, cap run different): no cycle reached the ceiling but the cap run differs from the base (DEBT T-592)." % r["cell"]["id"])
    noops = [r for r in records if r.get("noop")]
    if noops:
        L.append("")
        L.append("FRESH-BASE CROSS-CHECK (noop arm run on the current engine; (5) of note_1011c):")
        for r in noops:
            n = r["noop"]
            L.append("  %-15s %s: %s; income/yr %s, floor %s; the cap run judged against the noop base (its own ceiling cycles and identity): %s (against the %s base: %s)" % (
                r["cell"]["id"], "noop vs E4 arm" if r["cell"]["kind"] == "foreign" else "noop vs saved base", "IDENTICAL inside the window" if n["same_as_base"] else "DIFFERENT",
                fnum(n["metric"]["income"] / n["metric"]["years"]), fnum(n["metric"]["floor"]), n["status"] or "-", "E4" if r["cell"]["kind"] == "foreign" else "saved", (r.get("saved") or {}).get("status", r["status"])))
    L.append("")
    L.append("FLAG 'BASE OLDER THAN THE ENGINE' = the base document was made before the last commit in python_bridge/engine (the T-523 merge of 04.10) and differs from the cap run already BEFORE the first ceiling cycle, "
             "where the lever cannot have acted: the cell is not strictly paired and a base of the current engine (`t514_lever_tournament.py --run SYM --arms noop --eras ERA`) is the cure; "
             "'RUNS DIFFER' with no engine commit between the two documents is not explained by the engine and needs a look.")
    L.append("BASE PROVENANCE: the clean bases were made on 02-03.10, before the merge of the T-523 core fixes (04.10, e3ee6f2b); the T-523 census on the early windows and the 2014-2022 window of five legs found cycles "
             "and money identical in 5 of 10 cells and a difference of at most 0.33% of income (AUDCAD mid, the window of the census 2014-04-01..2022-05-01) with the floor unchanged (the differences on THIS report's cells are printed below); the cap runs use the current master. The foreign bases are the E4 arms of 11.10 "
             "(no engine commit since 04.10 touched the backtest), run with deposit 90000 and no stop-out in any arm; the clean cells use the history recipe (deposit 1e7, no stop-out).")
    for r in [r for r in records if r.get("saved") and r["saved"].get("base") and r.get("base")]:
        sb, nb_ = r["saved"]["base"], r["base"]
        if sb.get("income") is not None and nb_.get("income") is not None and (abs(sb["income"] - nb_["income"]) > 1e-9 or abs(sb["floor"] - nb_["floor"]) > 1e-9):
            L.append("  BASE DIFFERENCE %-13s noop against saved base: income per year %s -> %s (%s of income), floor %s -> %s" % (
                r["cell"]["id"], fnum(sb["income"] / sb["years"], "%.2f"), fnum(nb_["income"] / nb_["years"], "%.2f"), ("%+.2f%%" % (100.0 * (nb_["income"] - sb["income"]) / abs(sb["income"]))) if sb["income"] else "-",
                fnum(sb["floor"], "%.2f"), fnum(nb_["floor"], "%.2f")))
    L.append("ГРАНИЦА КОРПУСА: the 12 cells are not 12 independent observations - the legs share currencies and calendar years with the 20 cells of T-514, each clean cell rests on 1-3 cycles at the ceiling, "
             "and 5 of the 6 foreign legs are tournament legs whose window is the period the champions were fitted to (their ours-tape cap cells read tie, loss, loss, win, tie; the independent reader compared the verdicts of these five legs on the broker tape and on the Dukascopy tape: they agree on 2 of 5, NZDUSD and USDCAD). One Dukascopy tape per era.")
    L.append("ГРАНИЦА КОРПУСА: confirmation is possible only on NEW events (FX 2003-2007 tapes, the second wave of T-583); the outcome is worded 'not refuted' or 'removed', never 'confirmed' (accept 4).")
    L.append("No ranking and no selection happens here (a fixed lever on fixed cells): the pre-check of scripts/rank_signal.py does not apply.")
    return "\n".join(L) + "\n"


def build_records(docs=None, cells_=None, prefer_noop: bool = False) -> list:
    docs = docs or DiskDocs()
    return [evaluate_cell(c, docs, prefer_noop=prefer_noop) for c in (cells_ or cells())]


# ------------------------------------------------------------------ self-test

def self_test() -> int:
    A = 1578268800                                       # 2020-01-06 00:00:00 UTC, a Monday (date -u -d)
    iso = lambda e: dt.datetime.utcfromtimestamp(e).strftime("%Y-%m-%dT%H:%M:%S")      # noqa: E731

    # ---- the cells: 3 clean legs x 2 eras then the six foreign legs, windows from the common windows of T-508 and the E4 run window
    cs = cells()
    assert [c["id"] for c in cs] == ["AUDCAD:early", "AUDCAD:mid", "GBPNZD:early", "GBPNZD:mid", "EURUSD:early", "EURUSD:mid",
                                     "EURCAD:foreign", "GBPCAD:foreign", "GBPNZD:foreign", "NZDCHF:foreign", "NZDUSD:foreign", "USDCAD:foreign"], [c["id"] for c in cs]
    assert [c["kind"] for c in cs] == ["clean"] * 6 + ["foreign"] * 6
    assert cs[0]["window"] == ("2010-05-20", "2014-12-01") and cs[1]["window"] == ("2015-01-20", "2022-05-01") and cs[6]["window"] == ("2022-06-20", "2026-06-24")
    assert window_epochs(cs[0]) == (1274313600, 1417392000) and window_epochs(cs[6]) == (1655683200, 1782259200)    # date -u -d
    assert [c["id"] for c in parse_cell_ids("audcad:EARLY, NZDUSD:foreign")] == ["AUDCAD:early", "NZDUSD:foreign"] and parse_cell_ids(["GBPNZD:mid"])[0]["kind"] == "clean"
    try:
        parse_cell_ids("GBPNZD")
        raise AssertionError("an id without an era must be refused")
    except SystemExit:
        pass
    assert e4_consistency() == [], e4_consistency()                       # the cards, the run window and the legs here are the ones of e4_leg_pipeline / t576_e4_table

    # ---- the epoch parser: a nanosecond fraction is cut, a space works as well as T, junk is None
    assert _ts("2013-04-25T14:34:26.123456789") == 1366900466 and _ts("2013-04-25 14:34:26") == 1366900466 and _ts(None) is None and _ts("junk") is None

    # ---- the ceiling cycles in the window [A, B): every boundary of the reading
    B = A + 10 * 86400

    def cy(direction, levels, o, c=None):
        return {"direction": direction, "levels": levels, "open_time": iso(o), "close_time": iso(c) if c is not None else None, "closed": c is not None}
    cyc = [cy(1, 15, A + 100, A + 5000),            # 1 whole
           cy(-1, 16, A + 200, A + 300),            # 2 whole (levels above the ceiling count)
           cy(1, 14, A + 100, A + 150),             # 3 below the ceiling: not counted
           cy(1, 15, A + 400, B + 10),              # 4 closes after b: straddling
           cy(-1, 15, A + 500),                     # 5 never closed: straddling
           cy(1, 15, B, B + 5),                     # 6 opens exactly at b: outside
           cy(1, 15, A - 100, A + 50),              # 7 opened before a, closes inside: straddling
           cy(1, 15, A - 200, A - 100),             # 8 closed before a: outside
           cy(1, 15, A, A + 10),                    # 9 opens exactly at a: whole
           cy(1, 15, A + 600, B),                   # 10 closes exactly at b: straddling (booked at b, outside [a, b))
           cy(1, 15, A - 300, A)]                   # 11 closes exactly at a: outside (nothing of it is booked inside [a, b))
    r = ceiling_cycles({"cycles_raw": cyc}, A, B, 15)
    assert (r["whole"], r["straddling"], r["n"]) == (3, 4, 7) and r["first_open"] == A - 100, r
    r2 = ceiling_cycles({"cycles_raw": cyc}, A, B, {1: 15, -1: 16})              # a sell ceiling of 16: cycle 5 (sell, 15 knees) drops out, cycle 2 (16) stays
    assert (r2["whole"], r2["straddling"], r2["n"]) == (3, 3, 6), r2
    assert ceiling_cycles({"cycles_raw": cyc}, A, B, {1: 0, -1: 0})["n"] == 0 and ceiling_cycles({"cycles_raw": []}, A, B)["n"] == 0 and ceiling_cycles({}, A, B)["first_open"] is None
    assert cap_levels_of({"max_open_orders_base_buy": 15, "max_open_orders_base_sell": 13}) == {1: 15, -1: 13} and cap_levels_of({}) == {1: 0, -1: 0}

    # ---- the patch: one knee lower on both sides, a stop above the new ceiling goes down with it, the engine's refusal is raised, a ceiling of 2 cannot be shortened
    cfg = {"lots_base_buy": 0.01, "lots_base_sell": 0.01, "max_open_orders_base_buy": 15, "max_open_orders_base_sell": 15, "mult_start_base_buy": 4, "mult_start_base_sell": 2,
           "mult_stop_base_buy": 15, "mult_stop_base_sell": 2}
    assert cap_patch("S", cfg, problems=lambda s, c: []) == {"max_open_orders_base_buy": 14, "mult_stop_base_buy": 14, "max_open_orders_base_sell": 14}
    try:
        cap_patch("S", cfg, problems=lambda s, c: ["bad field"])
        raise AssertionError("an invalid patched config must raise")
    except ValueError as e:
        assert "bad field" in str(e)
    try:
        cap_patch("S", dict(cfg, max_open_orders_base_buy=2), problems=lambda s, c: [])
        raise AssertionError("a ladder of two knees cannot be shortened")
    except AssertionError as e:
        assert "ladder" in str(e), e

    # ---- the rule: every comparison at its boundary
    def rec(b_y, b_f, c_y, c_f, nceil=1, ident=None, with_cap=True):
        mb = {"yearly": b_y, "floor": b_f, "income": 1.0, "trades": 1, "years": 1.0}
        mc = {"yearly": c_y, "floor": c_f, "income": 1.0, "trades": 1, "years": 1.0} if with_cap else None
        return {"base": mb, "cap": mc, "ceil_base": {"n": nceil}, "identical": ident}
    assert judge(rec(0.10, 100.0, 0.11, 95.0)) == WON
    assert judge(rec(0.10, 100.0, 0.11, 100.0)) == WON                         # an equal floor is 'not higher'
    assert judge(rec(0.10, 100.0, 0.11, 100.0001)) == LOST                     # a floor higher by a hair is higher
    assert judge(rec(0.10, 100.0, 0.10, 90.0)) == LOST                         # an equal ratio is not STRICTLY higher
    assert judge(rec(0.10, 100.0, 0.09, 90.0)) == LOST
    assert judge(rec(0.10, 100.0, 0.1000001, 100.0)) == WON                    # strictly higher by any amount: no tie band in the registered rule
    assert judge(rec(-0.05, 100.0, -0.04, 95.0)) == WON and judge(rec(-0.05, 100.0, -0.06, 95.0)) == LOST       # a negative base is compared as it is
    assert judge(rec(0.10, 100.0, 0.20, 50.0, nceil=0)) == NONBINDING and judge(rec(0.10, 100.0, 0.20, 50.0, nceil=0, with_cap=False)) == NONBINDING
    assert judge(rec(0.10, 100.0, 0.0, 0.0, with_cap=False)) == PENDING
    assert judge(rec(0.10, 100.0, 0.10, 100.0, ident=True)) == NONBINDING and judge(rec(0.10, 100.0, 0.10, 100.0, ident=False)) == LOST
    assert judge(rec(None, 100.0, 0.1, 90.0)) == UNMEASURED and judge(rec(0.1, 100.0, float("nan"), 90.0)) == UNMEASURED
    assert judge({"base": None, "cap": None, "ceil_base": None}) == NOBASE
    assert judge({"base": {"yearly": 0.1, "floor": 1.0}, "cap": None, "ceil_base": None}) == NOBASE
    # the two verdicts disagree where they should: a ratio higher by 1.5% is a tie for t514 and a win for the registered rule; a higher ratio with a higher floor is a win for t514 and a loss here
    assert K.verdict(1.0, 1.015) == "tie" and judge(rec(1.0, 100.0, 1.015, 90.0)) == WON
    assert K.verdict(1.0, 1.5) == "win" and judge(rec(1.0, 100.0, 1.5, 120.0)) == LOST
    assert pct_change(110.0, 100.0) == 0.1 and pct_change(1.0, -2.0) is None and pct_change(1.0, 0.0) is None and pct_change(None, 1.0) is None
    assert _median([0.03, 0.01, 0.02]) == 0.02 and _median([0.01, 0.03]) == 0.02 and _median([]) is None and _median([None, 1.0]) == 1.0

    # ---- the end-to-end path on synthetic run documents with hand-computed money. One hour = one row, 24 hours; the long side floats -100 in hours 5-9 with margin 20, one cycle opens in hour 5 and
    # closes in hour 10 with +30, an earlier short cycle closes in hour 3 with +5. The piggy machine dies below a margin level of 50%: equity C - 100 must stay >= 10 -> floor 110 (the bisection
    # returns a value up to 0.5 above the exact one). Income = closed 35 + floating at the end 0. The lever run floats -60 and closes +25 at 14 knees: floor 70, income 30.
    def synth(float_long, closes_profit, levels, with_early=True, close_hour=10):
        n = 24
        ep = [A + 3600 * i for i in range(n)]
        z = [0.0] * n
        mg = [20.0 if 5 <= i <= 9 else 0.0 for i in range(n)]
        cycles = ([{"direction": -1, "levels": 3, "open_time": iso(A + 3600), "close_time": iso(A + 3 * 3600), "profit": 5.0, "closed": True, "close_reason": "tp"}] if with_early else []) + \
                 [{"direction": 1, "levels": levels, "open_time": iso(A + 5 * 3600), "close_time": iso(A + close_hour * 3600), "profit": closes_profit, "closed": True, "close_reason": "tp"}]
        return {"symbol": "S", "window": ["2020-01-06", "2020-01-07"], "sides": {"long": {"hour_epoch": ep, "floating_min": list(float_long), "floating_close": list(float_long), "margin_close": mg},
                                                                                  "short": {"hour_epoch": ep, "floating_min": list(z), "floating_close": list(z), "margin_close": list(z)}},
                "cycles_raw": cycles, "leg": {"hours": [], "cycles": []}, "riskoff_stats": None, "ticks": 1000, "config_patch": {}}
    fl_base = [0.0] * 5 + [-100.0] * 5 + [0.0] * 14
    fl_cap = [0.0] * 5 + [-60.0] * 5 + [0.0] * 14
    fl_bad = [0.0] * 5 + [-120.0] * 5 + [0.0] * 14
    a_, b_ = A, A + 24 * 3600
    cell = {"id": "S:early", "kind": "clean", "sym": "S", "era": "early", "window": ("2020-01-06", "2020-01-07")}

    class FakeDocs:
        def __init__(self, base=None, cap=None, noop=None, engine=None):
            self._b, self._c, self._n, self._e = base, cap, noop, engine

        def doc_time(self, doc):
            return doc.get("_t")

        def engine_time(self):
            return self._e

        def base(self, c):
            return None if self._b is None else (self._b, a_, b_)

        def cap(self, c):
            return None if self._c is None else (self._c, a_, b_)

        def noop(self, c):
            return None if self._n is None else (self._n, a_, b_)

        def metric(self, doc, a, b):
            return K.cell_metric(doc, a, b)

        def cap_level(self, c):
            return 15

        def identity_problem(self, c, doc):
            return None

        def cap_path(self, c, arm="cap"):
            return "fake/%s_%s.json.gz" % (c["id"], arm)

        def tape_check(self, c, doc):
            return [("INFO", "fake tape")]
    base_doc = synth(fl_base, 30.0, 15)
    cap_doc = synth(fl_cap, 25.0, 14)
    bad_doc = synth(fl_bad, 40.0, 14)
    r1 = evaluate_cell(cell, FakeDocs(base_doc, cap_doc))
    mb, mc = r1["base"], r1["cap"]
    assert abs(mb["income"] - 35.0) < 1e-9 and abs(mc["income"] - 30.0) < 1e-9 and mb["trades"] == 2 and mc["trades"] == 2, (mb, mc)
    assert 110.0 <= mb["floor"] <= 110.5 and 70.0 <= mc["floor"] <= 70.5, (mb["floor"], mc["floor"])
    assert r1["ceil_base"]["n"] == 1 and r1["ceil_cap"]["n"] == 0 and r1["identical"] is False and r1["status"] == WON and r1["t514"] == "win", r1
    assert abs(r1["d"]["d_inc"] - (30.0 - 35.0) / 35.0) < 1e-9 and r1["d"]["d_floor"] < 0 and r1["d"]["d_ratio"] > 0
    r2_ = evaluate_cell(cell, FakeDocs(base_doc, bad_doc))                                  # ratio up (income 45 on floor 130 beats 35 on 110) but the floor is higher: LOST by the rule, win for t514
    assert 130.0 <= r2_["cap"]["floor"] <= 130.5 and r2_["status"] == LOST and r2_["t514"] == "win", r2_
    r3 = evaluate_cell(cell, FakeDocs(base_doc, copy.deepcopy(base_doc)))                    # a cap run identical to the base: the lever did nothing -> non-binding, loudly
    assert r3["identical"] is True and r3["status"] == NONBINDING and r3["t514"] == "tie" and any("identical" in f for f in r3["flags"]), r3
    r4 = evaluate_cell(cell, FakeDocs(base_doc))
    assert r4["status"] == PENDING and r4["cap"] is None and "no cap document yet" in r4["flags"]
    r5 = evaluate_cell(cell, FakeDocs(synth(fl_base, 30.0, 14), None))                      # 14 knees at most: the ceiling is never reached -> non-binding without any cap run
    assert r5["status"] == NONBINDING and r5["ceil_base"]["n"] == 0
    r6 = evaluate_cell(cell, FakeDocs(None, None))
    assert r6["status"] == NOBASE
    neg = synth([0.0] * 5 + [-100.0] * 19, 30.0, 15)                                         # the floating stays -100 to the end: income 35 - 100 < 0 -> flagged, still judged
    r7 = evaluate_cell(cell, FakeDocs(neg, cap_doc))
    assert r7["base"]["income"] < 0 and "base income < 0" in r7["flags"] and r7["status"] in (WON, LOST)
    rs = evaluate_cell(cell, FakeDocs(synth(fl_base, 30.0, 15, close_hour=30), cap_doc))     # the ceiling cycle closes after the window (hour 30 of a 24-hour window): straddling, flagged
    assert rs["ceil_base"]["straddling"] == 1 and rs["ceil_base"]["whole"] == 0 and any("straddle" in f for f in rs["flags"]) and not any("straddle" in f for f in r1["flags"]), rs["flags"]
    r8 = evaluate_cell(cell, FakeDocs(base_doc, synth(fl_cap, 25.0, 15)))                    # a 'cap' run that still has a 15-knee cycle: the patch did not bite
    assert any("PATCH DID NOT BITE" in f for f in r8["flags"])
    r9 = evaluate_cell(cell, FakeDocs(base_doc, cap_doc, noop=copy.deepcopy(base_doc)))      # a noop arm identical to the base: the route is clean, the cap judged against it the same way
    assert r9["noop"]["same_as_base"] is True and r9["noop"]["status"] == WON
    assert tally([r1, r2_, r3, r4, r5, r6])[WON] == 1 and tally([r1, r2_, r3, r4, r5, r6])[LOST] == 1 and tally([r1, r2_, r3, r4, r5, r6])[NONBINDING] == 2
    assert t514_tally([r1, r2_, r3, r4]) == {"win": 2, "loss": 0, "tie": 1}                  # r4 has no cap run: no verdict

    # ---- the clean cells against the fresh noop arm (note_1011e): the judged base, the sensitivity, the foreign cells untouched
    base_old2 = synth([0.0] * 5 + [-30.0] * 5 + [0.0] * 14, 40.0, 15)                       # an old base better than the cap run: income 45 on a floor of 40
    rn = evaluate_cell(cell, FakeDocs(base_old2, cap_doc, noop=base_doc), prefer_noop=True)
    assert rn["base_kind"] == "noop" and rn["status"] == WON and rn["saved"]["status"] == LOST and any("DEPENDS ON THE BASE: the saved base gives LOST, the noop base WON" in f for f in rn["flags"]), rn
    assert abs(rn["base"]["income"] - 35.0) < 1e-9 and 110.0 <= rn["base"]["floor"] <= 110.5 and abs(rn["saved"]["base"]["income"] - 45.0) < 1e-9 and 40.0 <= rn["saved"]["base"]["floor"] <= 40.5, rn
    assert rn["t514"] == "win" and rn["saved"]["t514"] == "loss" and rn["identical"] is False and rn["ceil_base"]["n"] == 1 and rn["d"]["d_ratio"] > 0, rn
    assert rn["noop"]["same_as_base"] is False                                                # the noop arm differs from the old base: that is why it is the judged one
    rn_same = evaluate_cell(cell, FakeDocs(base_doc, cap_doc, noop=copy.deepcopy(base_doc)), prefer_noop=True)
    assert rn_same["base_kind"] == "noop" and rn_same["status"] == WON and rn_same["saved"]["status"] == WON and not any("DEPENDS" in f for f in rn_same["flags"]), rn_same
    rn2 = evaluate_cell(cell, FakeDocs(base_old2, cap_doc), prefer_noop=True)                 # no noop arm yet: the saved base judges, and it is said
    assert rn2["base_kind"] == "saved" and rn2["status"] == LOST and rn2["saved"] is None and any("no noop base of the current engine yet" in f for f in rn2["flags"]), rn2
    fcell = dict(cell, kind="foreign", id="F:foreign")
    rn3 = evaluate_cell(fcell, FakeDocs(base_old2, cap_doc, noop=base_doc), prefer_noop=True)   # a foreign cell keeps its E4 base whatever noop document exists
    assert rn3["base_kind"] == "E4" and rn3["status"] == LOST and rn3["saved"] is None, rn3
    rn4 = evaluate_cell(cell, FakeDocs(base_old2, cap_doc, noop=base_doc))                    # the default is unchanged
    assert rn4["base_kind"] == "saved" and rn4["saved"] is None and rn4["status"] == LOST and rn4["noop"]["status"] == WON
    rn5 = evaluate_cell(cell, FakeDocs(base_old2, None, noop=base_doc), prefer_noop=True)       # a binding noop base and no cap run yet: pending, judged on the noop base
    assert rn5["status"] == PENDING and rn5["base_kind"] == "noop" and rn5["saved"]["status"] == PENDING and rn5["identical"] is None, rn5
    rn6 = evaluate_cell(cell, FakeDocs(base_old2, cap_doc, noop=synth(fl_base, 30.0, 14)), prefer_noop=True)   # the noop base has no ceiling cycle: the cell is non-binding on the judged base
    assert rn6["status"] == NONBINDING and rn6["ceil_base"]["n"] == 0 and rn6["saved"]["status"] == LOST, rn6
    rn_c = dict(rn, cell=dict(cell, id="N:early"))
    rn2_c = dict(rn2, cell=dict(cell, id="M:early"))
    txn = render([rn_c, rn2_c], now="2026-10-11 23:00")
    assert "SENSITIVITY TO THE BASE" in txn and "N:early" in [ln.split()[0] for ln in txn.split("\n") if "noop base:" in ln] and "DEPENDS ON THE BASE" in txn and "against the SAVED bases (the count written in note_1011d before the noop runs): 0 won / 1 lost / 0 non-binding / 0 pending of 1" in txn, txn
    rowN = [ln for ln in txn.split("\n") if ln.startswith("N:early")][0]
    assert " noop " in rowN and "WON" in rowN and "loss saved |" in [ln for ln in txn.split("\n") if ln.startswith("M:early")][0], rowN
    assert "(5) bases (note_1011e, registered 22:52 before the noop runs)" in txn and "BASE (noop now / E4 arm / saved)" in txn
    assert build_parser().parse_args(["--report"]).base == "noop" and build_parser().parse_args(["--report", "--base", "saved"]).base == "saved"
    # ---- the legs-equality helper and the prefix of a mini-run
    la = K.adjusted_leg(base_doc, a_, b_)
    assert legs_equal(la, K.adjusted_leg(copy.deepcopy(base_doc), a_, b_)) and not legs_equal(la, K.adjusted_leg(cap_doc, a_, b_))
    lg = {"hours": [(1, 0.0, 5.0), (2, -3.0, 5.0)], "cycles": [(2, 4.0)]}
    cp = lambda **ch: dict(copy.deepcopy(lg), **ch)                                            # noqa: E731
    assert legs_equal(lg, cp()) and legs_equal(lg, cp(hours=[(1, 0.0, 5.0), (2, -3.0 + 1e-9, 5.0)]))     # inside the tolerance
    assert not legs_equal(lg, cp(hours=[(1, 0.0, 5.0), (2, -3.001, 5.0)])) and not legs_equal(lg, cp(hours=[(1, 0.0, 5.0), (2, -3.0, 5.001)]))      # floating, margin
    assert not legs_equal(lg, cp(hours=[(1, 0.0, 5.0)])) and not legs_equal(lg, cp(hours=[(1, 0.0, 5.0), (3, -3.0, 5.0)]))                        # hours: count, epoch
    assert not legs_equal(lg, cp(cycles=[])) and not legs_equal(lg, cp(cycles=[(2, 4.5)])) and not legs_equal(lg, cp(cycles=[(3, 4.0)]))         # cycles: count, profit, time
    t1 = ceiling_cycles(base_doc, a_, b_)["first_open"]
    assert t1 == A + 5 * 3600
    pr = prefix_report(base_doc, cap_doc, t1)
    assert pr["cycles_n"] == 1 and pr["cycles_equal"] and pr["hours_n"] == 10 and pr["hours_equal"] and pr["first_diff"] is None, pr    # hours 0-4 of both sides
    broken = copy.deepcopy(cap_doc)
    broken["cycles_raw"][0]["profit"] = 6.0
    assert not prefix_report(base_doc, broken, t1)["cycles_equal"]
    broken2 = copy.deepcopy(cap_doc)
    broken2["sides"]["long"]["floating_close"][2] = -1.0
    pr2 = prefix_report(base_doc, broken2, t1)
    assert not pr2["hours_equal"] and "differs" in pr2["first_diff"], pr2
    def mini(cycles, fl):
        ep = [A, A + 3600, A + 7200]
        return {"cycles_raw": cycles, "sides": {"long": {"hour_epoch": ep, "floating_close": fl, "margin_close": [0.0, 0.0, 0.0]}, "short": {"hour_epoch": [], "floating_close": [], "margin_close": []}}}
    tt = A + 7200                                                                                  # two rows end at or before tt - the third row [A+2h, A+3h) does not
    cyc7 = {"direction": 1, "levels": 3, "open_time": iso(A), "close_time": iso(tt), "profit": 7.0, "closed": True}
    assert prefix_report(mini([cyc7], [0.0, 0.0, 0.0]), mini([dict(cyc7, profit=8.0)], [0.0, 0.0, 0.0]), tt)["cycles_equal"]      # it closes AT tt: not before it, not compared
    assert not prefix_report(mini([dict(cyc7, close_time=iso(tt - 1))], [0.0, 0.0, 0.0]), mini([dict(cyc7, close_time=iso(tt - 1), profit=8.0)], [0.0, 0.0, 0.0]), tt)["cycles_equal"]
    assert prefix_report(mini([], [None, 0.0, 9.0]), mini([], [None, 0.0, -9.0]), tt)["hours_equal"]                               # a closed hour (None) on both sides is the same hour; the third row is after tt
    assert not prefix_report(mini([], [None, 0.0, 9.0]), mini([], [0.0, 0.0, 9.0]), tt)["hours_equal"] and not prefix_report(mini([], [0.0, 0.0, 9.0]), mini([], [None, 0.0, 9.0]), tt)["hours_equal"]
    assert not prefix_report(mini([], [0.0, 0.001, 9.0]), mini([], [0.0, 0.0, 9.0]), tt)["hours_equal"] and prefix_report(mini([], [0.0, 1e-9, 9.0]), mini([], [0.0, 0.0, 9.0]), tt)["hours_equal"]
    # DRIFT: the same cycles and hourly rows but another profit before tt is the mark of another engine version, not of the lever; a different cycle or a different hour is a different run
    d1 = prefix_report(mini([dict(cyc7, close_time=iso(tt - 1))], [0.0, 0.0, 0.0]), mini([dict(cyc7, close_time=iso(tt - 1), profit=7.5)], [0.0, 0.0, 0.0]), tt)
    assert d1["drift"] and not d1["cycles_equal"] and d1["cycles_same_shape"] and d1["profit_diffs"] == 1 and abs(d1["max_profit_diff"] - 0.5) < 1e-9 and d1["hours_equal"] and "another profit" in d1["first_diff"], d1
    d2 = prefix_report(mini([dict(cyc7, close_time=iso(tt - 1))], [0.0, 0.0, 0.0]), mini([dict(cyc7, close_time=iso(tt - 2), profit=7.5)], [0.0, 0.0, 0.0]), tt)
    assert not d2["drift"] and not d2["cycles_same_shape"] and "only in the base" in d2["first_diff"], d2                       # another close time: another cycle, not a drift
    d3 = prefix_report(mini([dict(cyc7, close_time=iso(tt - 1))], [0.0, 0.0, 0.0]), mini([dict(cyc7, close_time=iso(tt - 1), profit=7.5)], [0.0, 0.5, 0.0]), tt)
    assert not d3["drift"] and not d3["hours_equal"], d3                                                                          # the profit differs AND an hour differs: not a drift
    d4 = prefix_report(mini([dict(cyc7, close_time=iso(tt - 1))], [0.0, 0.0, 0.0]), mini([dict(cyc7, close_time=iso(tt - 1), profit=7.0 + 1e-9)], [0.0, 0.0, 0.0]), tt)
    assert d4["cycles_equal"] and not d4["drift"] and d4["profit_diffs"] == 0 and d4["max_profit_diff"] == 0.0, d4
    two = prefix_report(mini([dict(cyc7, close_time=iso(tt - 1)), dict(cyc7, open_time=iso(A + 1), close_time=iso(tt - 2), profit=3.0)], [0.0, 0.0, 0.0]),
                        mini([dict(cyc7, close_time=iso(tt - 1), profit=7.5), dict(cyc7, open_time=iso(A + 1), close_time=iso(tt - 2), profit=3.2)], [0.0, 0.0, 0.0]), tt)
    assert two["drift"] and two["profit_diffs"] == 2 and abs(two["max_profit_diff"] - 0.5) < 1e-9, two                      # the LARGEST of the differences is reported
    d5 = prefix_report(mini([dict(cyc7, close_time=iso(tt - 1))] * 2, [0.0, 0.0, 0.0]), mini([dict(cyc7, close_time=iso(tt - 1))], [0.0, 0.0, 0.0]), tt)
    assert not d5["cycles_same_shape"] and not d5["drift"], d5                                                                    # two cycles against one with the same key: not the same run
    assert run_window_of({"_path": "logs/t485_hist/AUDCAD_2010-05-20_2015-02-01.json.gz", "window": ["x", "y"]}) == ["2010-05-20", "2015-02-01"]
    assert run_window_of({"_path": "C:\\a\\t514\\AUDCAD_cap_2010-05-20_2014-12-01.json.gz"}) == ["2010-05-20", "2014-12-01"]
    assert run_window_of({"window": ["2015-01-20", "2022-05-01"]}) == ["2015-01-20", "2022-05-01"] and run_window_of({}) == [] and run_window_of({"_path": "nodates.json.gz", "window": ["a", "b"]}) == ["a", "b"]

    import contextlib
    import tempfile
    with tempfile.TemporaryDirectory() as td:                                                        # the file helpers and the document of a clean cap arm, in a temporary directory outside the repository
        class Arr:                                                                                   # something numpy-like
            def tolist(self):
                return [1, 2]
        pth = os.path.join(td, "sub", "x.json.gz")
        _write_gz(pth, {"a": 1, "arr": Arr(), "when": dt.date(2020, 1, 1)})
        assert _read_gz(pth) == {"a": 1, "arr": [1, 2], "when": "2020-01-01"} and not os.path.exists(pth + ".tmp")
        assert _read_gz(os.path.join(td, "nope.json.gz")) is None and _read_json(os.path.join(td, "nope.json")) is None
        with open(os.path.join(td, "bad.json.gz"), "wb") as fh:
            fh.write(b"not gzip")
        with open(os.path.join(td, "bad.json"), "w") as fh:
            fh.write("{broken")
        with contextlib.redirect_stdout(io.StringIO()) as said:                                      # an unreadable file is said, then None
            assert _read_gz(os.path.join(td, "bad.json.gz")) is None and _read_json(os.path.join(td, "bad.json")) is None
        assert said.getvalue().count("cannot read") == 2, said.getvalue()
        capf = os.path.join(td, "AUDCAD_cap_2010-05-20_2014-12-01.json.gz")
        _write_gz(capf, {"config_patch": {}, "window": ["2010-05-20", "2014-12-01"]})

        class TD2(DiskDocs):
            def cap_path(self, c, arm="cap"):
                return capf if arm == "cap" else os.path.join(td, "none.json.gz")
        ce0 = {"id": "AUDCAD:early", "kind": "clean", "sym": "AUDCAD", "era": "early", "window": ("2010-05-20", "2014-12-01")}
        got = TD2()._arm(ce0, "cap")
        assert got[0]["_path"] == capf and run_window_of(got[0]) == ["2010-05-20", "2014-12-01"] and got[1:] == window_epochs(ce0) and TD2().noop(ce0) is None, got
        d_ = DiskDocs()
        assert d_.doc_time({"_path": capf}) == os.path.getmtime(capf) and d_.doc_time({}) is None and d_.doc_time({"_path": os.path.join(td, "gone.json.gz")}) is None

    class TD(DiskDocs):                                                                            # a DiskDocs whose base is injected: the tape check reads nothing else
        def __init__(self, bdoc, bundle=None):
            DiskDocs.__init__(self)
            self._bd, self._bundle = bdoc, bundle

        def base(self, c):
            return (self._bd, 0, 1)

        def foreign_bundle(self, leg):
            return self._bundle
    ce = {"id": "AUDCAD:early", "kind": "clean", "sym": "AUDCAD", "era": "early", "window": ("2010-05-20", "2014-12-01")}
    long_base = {"_path": "x/AUDCAD_2010-05-20_2015-02-01.json.gz", "ticks": 100, "window": ["2010-05-20", "2014-12-01"]}
    assert TD(long_base).tape_check(ce, {"_path": "t514/AUDCAD_cap_2010-05-20_2014-12-01.json.gz", "ticks": 90})[0][0] == "INFO"          # the base ran longer: the counts cannot be compared
    same_base = {"_path": "x/common/AUDCAD_2015-01-20_2022-05-01.json.gz", "ticks": 100, "window": ["2015-01-20", "2022-05-01"]}
    cm = {"_path": "t514/AUDCAD_cap_2015-01-20_2022-05-01.json.gz", "ticks": 100}
    assert TD(same_base).tape_check(ce, cm)[0][0] == "PASS" and TD(same_base).tape_check(ce, dict(cm, ticks=99))[0][0] == "FAIL"
    fe = {"id": "EURCAD:foreign", "kind": "foreign", "sym": "EURCAD", "era": "foreign", "window": ("2022-06-20", "2026-06-24")}
    bun = {"meta": {"tick_count": 5, "tick_cache_sha256": "covering:x"}}
    assert TD({}, bun).tape_check(fe, {"ticks": 5, "tick_cache_sha256": "covering:x"})[0][0] == "PASS"
    assert [t for t, _x in TD({}, bun).tape_check(fe, {"ticks": 6, "tick_cache_sha256": "covering:x"})] == ["FAIL"] and [t for t, _x in TD({}, bun).tape_check(fe, {"ticks": 5, "tick_cache_sha256": "covering:y"})] == ["FAIL"]
    assert TD({}, {"meta": {"tick_count": 5, "tick_cache_sha256": None}}).tape_check(fe, {"ticks": 5, "tick_cache_sha256": "q"})[0][0] == "PASS" and TD({}, None).tape_check(fe, {"ticks": 5})[0][0] == "FAIL"
    mc_ok = mini_check(cell, FakeDocs(base_doc, cap_doc), patch_of=lambda sym: {"max_open_orders_base_buy": 14})
    assert mc_ok["ok"] is None or mc_ok["ok"] is False                                        # the fake cap document carries no config_patch equal to the computed one
    good = copy.deepcopy(cap_doc)
    good["config_patch"] = {"max_open_orders_base_buy": 14}
    good["window"] = ["2020-01-06", "2020-01-07"]
    mc_ok = mini_check(cell, FakeDocs(base_doc, good), patch_of=lambda sym: {"max_open_orders_base_buy": 14})
    assert mc_ok["ok"] is True and any("PASS" in x and "ceiling cycles: base 1 -> cap run 0" in x for x in mc_ok["lines"]) and mc_ok["lines"][-1].endswith("PASS"), "\n".join(mc_ok["lines"])
    drifted = dict(copy.deepcopy(good))
    drifted["cycles_raw"][0]["profit"] = 5.5                                                      # the short cycle that closed in hour 3 (+5 in the base) closes +5.5 in the cap run
    base_old = dict(copy.deepcopy(base_doc), _t=100)                                              # made at t=100, the last engine commit at t=200, the cap run at t=300
    drifted["_t"] = 300
    mc_dr = mini_check(cell, FakeDocs(base_old, drifted, engine=200), patch_of=lambda sym: {"max_open_orders_base_buy": 14})
    assert mc_dr["ok"] is True and mc_dr["drift"] is True and any(x.startswith("  [DRIFT]") and "t514_lever_tournament.py --run S --arms noop --eras early" in x for x in mc_dr["lines"]), "\n".join(mc_dr["lines"])
    assert mc_dr["lines"][-1].endswith("PASS with DRIFT of the base (1)") and mc_ok["drift"] is False, mc_dr["lines"][-1]
    mc_dr2 = mini_check(cell, FakeDocs(base_old, drifted, engine=50), patch_of=lambda sym: {"max_open_orders_base_buy": 14})                  # no engine commit between the documents: the difference is NOT explained
    assert mc_dr2["ok"] is False and mc_dr2["drift"] is False and any(x.startswith("  [FAIL]") and "NOT the same" in x and "could not be told" not in x for x in mc_dr2["lines"]), mc_dr2["lines"]
    mc_dr3 = mini_check(cell, FakeDocs(base_doc, drifted, engine=200), patch_of=lambda sym: {"max_open_orders_base_buy": 14})              # the ages are unknown: FAIL, and it says so
    assert mc_dr3["ok"] is False and any("could not be told" in x for x in mc_dr3["lines"]), mc_dr3["lines"]
    rdr = evaluate_cell(cell, FakeDocs(base_old, drifted, engine=200))
    assert rdr["prefix"]["drift"] and rdr["prefix"]["engine_between"] is True and any(f.startswith("BASE OLDER THAN THE ENGINE") for f in rdr["flags"]) and not any("OLDER" in f or "DIFFER" in f for f in r1["flags"]), rdr["flags"]
    rdr2 = evaluate_cell(cell, FakeDocs(base_old, drifted, engine=50))
    assert any(f.startswith("RUNS DIFFER") and "engine age unknown" not in f for f in rdr2["flags"]) and not any("OLDER" in f for f in rdr2["flags"]), rdr2["flags"]
    rdr3 = evaluate_cell(cell, FakeDocs(base_doc, drifted))
    assert any(f.startswith("RUNS DIFFER") and "engine age unknown" in f for f in rdr3["flags"]), rdr3["flags"]
    # the noop arm is the same-engine pair: identical to a fresh base, equal to the cap run before the lever acts; against an old base it is a DRIFT
    noop_ok = dict(copy.deepcopy(base_doc), _t=300)
    mc_nz = mini_check(cell, FakeDocs(base_old, good, noop=noop_ok, engine=200), patch_of=lambda sym: {"max_open_orders_base_buy": 14})
    assert mc_nz["ok"] is True and any("[PASS]" in x and "OFF-equality of the route: the noop arm is IDENTICAL" in x for x in mc_nz["lines"]) and any("[PASS]" in x and "noop arm and the cap run (one engine) agree" in x for x in mc_nz["lines"]), mc_nz["lines"]
    noop_dr = copy.deepcopy(noop_ok)
    noop_dr["sides"]["long"]["floating_close"][2] = -1.0
    mc_nd = mini_check(cell, FakeDocs(base_old, good, noop=noop_dr, engine=200), patch_of=lambda sym: {"max_open_orders_base_buy": 14})
    assert any("[DRIFT]" in x and "noop arm differs from the base" in x for x in mc_nd["lines"]) and any("[FAIL]" in x and "noop arm and the cap run (one engine) agree" in x for x in mc_nd["lines"]) and mc_nd["ok"] is False, mc_nd["lines"]
    mc_nf = mini_check(cell, FakeDocs(base_old, good, noop=noop_dr, engine=50), patch_of=lambda sym: {"max_open_orders_base_buy": 14})
    assert any("[FAIL]" in x and "no engine commit lies between them" in x for x in mc_nf["lines"]), mc_nf["lines"]
    # the age of the documents against the engine: the older BEFORE the last commit, the newer AT or after it
    assert engine_between(100, 300, 200) is True and engine_between(100, 300, 300) is True and engine_between(200, 300, 200) is False and engine_between(100, 150, 200) is False
    assert engine_between(250, 300, 200) is False and engine_between(None, 300, 200) is None and engine_between(100, None, 200) is None and engine_between(100, 300, None) is None
    half = type("Half", (), {"doc_time": lambda self, d: 1})()                                      # a source that knows the time of a document but not of the engine
    assert pair_engine_between(half, {}, {}) is None and pair_engine_between(object(), {}, {}) is None and pair_engine_between(FakeDocs(engine=200), {"_t": 100}, {"_t": 300}) is True and fmt_t(None) == "?" and fmt_t(1578268800) == "2020-01-06 00:00 UTC"

    class Run:
        def __init__(self, out=None, err=None):
            self.out, self.err = out, err

        def __call__(self, cmd, **kw):
            if self.err:
                raise self.err
            assert cmd[:3] == ["git", "-C", ROOT] and cmd[-2:] == ["--", "python_bridge/engine"] and "env" in kw           # the question is about the engine directory of THIS repository, with a scrubbed environment
            return type("R", (), {"stdout": self.out})()
    assert engine_commit_time(run=Run("1791090635\n")) == 1791090635 and engine_commit_time(run=Run("")) is None
    with contextlib.redirect_stdout(io.StringIO()) as said2:
        assert engine_commit_time(run=Run(err=OSError("no git"))) is None and engine_commit_time(run=Run("junk")) is None
    assert said2.getvalue().count("cannot ask git") == 2, said2.getvalue()
    mc_bad = mini_check(cell, FakeDocs(base_doc, broken2 | {"config_patch": {"max_open_orders_base_buy": 14}, "window": ["2020-01-06", "2020-01-07"]}), patch_of=lambda sym: {"max_open_orders_base_buy": 14})
    assert mc_bad["ok"] is False and any("FAIL" in x and "before the first ceiling cycle" in x for x in mc_bad["lines"])
    mc_win = mini_check(cell, FakeDocs(base_doc, dict(good, window=["2020-01-06", "2020-01-08"])), patch_of=lambda sym: {"max_open_orders_base_buy": 14})
    assert mc_win["ok"] is False and any("FAIL" in x and "window" in x for x in mc_win["lines"]), mc_win["lines"]
    mc_none = mini_check(cell, FakeDocs(base_doc, None), patch_of=lambda sym: {})
    assert mc_none["ok"] is None and mc_none["drift"] is False and any("not there yet" in x for x in mc_none["lines"])
    mc_nb = mini_check(cell, FakeDocs(None, good), patch_of=lambda sym: {"max_open_orders_base_buy": 14})
    assert mc_nb["ok"] is False and mc_nb["drift"] is False and any("FAIL" in x and "base document missing" in x for x in mc_nb["lines"]), mc_nb

    class NoRunDocs(FakeDocs):
        def base(self, c):
            raise T.NoCommonRun("no common run")
    mc_nr = mini_check(cell, NoRunDocs(base_doc, good), patch_of=lambda sym: {"max_open_orders_base_buy": 14})
    assert mc_nr["ok"] is False and mc_nr["drift"] is False and any("FAIL" in x and "no clean-start base: no common run" in x for x in mc_nr["lines"]) and not any("base document missing" in x for x in mc_nr["lines"]), mc_nr
    mc_patch = mini_check(cell, FakeDocs(base_doc, good), patch_of=lambda sym: {"max_open_orders_base_buy": 13})
    assert mc_patch["ok"] is False and any("FAIL" in x and "config_patch" in x for x in mc_patch["lines"])

    # ---- the prediction: hand-counted scenarios. Scenario 1: clean 4 won, 1 lost, 1 non-binding; foreign 3 won, 1 lost, 2 non-binding.
    def pseudo(kind, status, d_ratio=None):
        return {"cell": {"kind": kind, "id": "x"}, "status": status, "t514": None, "d": {"d_ratio": d_ratio}, "base": None, "cap": None, "ceil_base": None, "ceil_cap": None, "flags": [], "noop": None}
    s1 = [pseudo("clean", WON, 0.02), pseudo("clean", WON, 0.04), pseudo("clean", WON, 0.06), pseudo("clean", WON, 0.03), pseudo("clean", LOST, -0.01), pseudo("clean", NONBINDING, 9.9),
          pseudo("foreign", WON, 0.05), pseudo("foreign", WON, 0.01), pseudo("foreign", WON, 0.07), pseudo("foreign", LOST, -0.02), pseudo("foreign", NONBINDING), pseudo("foreign", NONBINDING)]
    p1 = {it["name"]: it for it in predictions(s1)["items"]}
    assert p1["a"]["state"] == "HIT" and p1["b"]["state"] == "MISS" and "MISS by 1 win" in p1["b"]["detail"] and p1["c"]["state"] == "MISS" and "MISS by 2 win" in p1["c"]["detail"], p1
    assert p1["d"]["state"] == "HIT" and "+3.0%" in p1["d"]["detail"] and "over 9 binding cells" in p1["d"]["detail"], p1["d"]          # nine values, the fifth sorted is 0.03
    assert p1["kill"]["state"] == "NOT TRIGGERED"
    # Scenario 2: clean 1 won, 1 pending, 4 lost; foreign all six pending -> (a) cannot be met, kill triggered for sure, (b) open, (c) cannot be met (1 + 7 pending < 9? no: 1 + 1 + 6 = 8 < 9)
    s2 = [pseudo("clean", WON, 0.05), pseudo("clean", PENDING)] + [pseudo("clean", LOST, -0.1)] * 4 + [pseudo("foreign", PENDING)] * 6
    p2 = {it["name"]: it for it in predictions(s2)["items"]}
    assert p2["a"]["state"] == "MISS" and p2["b"]["state"] == "OPEN" and p2["c"]["state"] == "MISS" and p2["d"]["state"] == "OPEN" and p2["kill"]["state"] == "TRIGGERED", p2
    # Scenario 3: (d) out of the band with everything decided: median +7.0% -> MISS by 1.0 points
    s3 = [pseudo("clean", WON, 0.07)] * 6 + [pseudo("foreign", WON, 0.07)] * 6
    p3 = {it["name"]: it for it in predictions(s3)["items"]}
    assert p3["a"]["state"] == "HIT" and p3["c"]["state"] == "HIT" and p3["d"]["state"] == "MISS" and "MISS by 1.0 points" in p3["d"]["detail"] and p3["kill"]["state"] == "NOT TRIGGERED", p3["d"]
    for v, want in ((0.01, "HIT"), (0.06, "HIT"), (0.015, "HIT"), (0.0099, "MISS"), (0.0601, "MISS")):         # the band is closed at both ends; a value just inside the lower end is a hit
        pv = {it["name"]: it for it in predictions([pseudo("clean", WON, v)] * 6 + [pseudo("foreign", WON, v)] * 6)["items"]}
        assert pv["d"]["state"] == want, (v, pv["d"])
    pk = {it["name"]: it for it in predictions([pseudo("clean", WON, 0.02)] * 3 + [pseudo("clean", LOST, -0.01)] * 3 + [pseudo("foreign", NONBINDING)] * 6)["items"]}
    assert pk["kill"]["state"] == "NOT TRIGGERED" and pk["a"]["state"] == "MISS", pk                          # three wins of six clean cells: the kill condition (at most two) does not fire
    pk2 = {it["name"]: it for it in predictions([pseudo("clean", WON, 0.02)] * 2 + [pseudo("clean", LOST, -0.01)] * 4 + [pseudo("foreign", NONBINDING)] * 6)["items"]}
    assert pk2["kill"]["state"] == "TRIGGERED", pk2
    assert at_least(4, 0, 4) == "HIT" and at_least(3, 0, 4) == "MISS" and at_least(3, 1, 4) == "OPEN" and at_least(2, 1, 4) == "MISS"
    assert at_most(2, 0, 2) == "TRIGGERED" and at_most(3, 0, 2) == "NOT TRIGGERED" and at_most(1, 1, 2) == "TRIGGERED" and at_most(3, 1, 2) == "NOT TRIGGERED" and at_most(1, 2, 2) == "OPEN" and at_most(2, 1, 2) == "OPEN"
    # the known-answer bookkeeping: 13 synthetic ratios that give 7 wins, 1 loss, 5 ties by the t514 verdict
    kn = [dict(pseudo("orig", WON), t514=w) for w in ["win"] * 7 + ["loss"] + ["tie"] * 5]
    assert t514_tally(kn) == KNOWN_13 and len(kn) == 13
    assert counts is predictions and counts(s1)["groups"]["clean"]["status"][WON] == 4
    assert [c["id"] for c in original_cells()][:3] == ["USDJPY:early", "USDJPY:mid", "USDCAD:mid"] and len(original_cells()) == 13

    # ---- the foreign base from an E4 report: the Dukascopy arm is picked by NAME, its curves and cycles become a run document; without the name the last arm is used
    import t576_e4_table as E4T

    def arm(name, ticks, sha, fl):
        ep = [A, A + 3600, A + 7200]
        side = {"hour_epoch": ep, "floating_min": fl, "floating_max": fl, "floating_close": fl, "margin_close": [0.0, 10.0, 0.0]}
        return {"name": name, "tick_count": ticks, "tick_cache_sha256": sha, "seconds": 12.5, "stop_out": {"outcome": {"stopped_out": False}},
                "metrics": {"hourly_curves": {"long": side, "short": dict(side, floating_close=[0.0, 0.0, 0.0])}, "_peak_memory_mb": 9000.0, "net_profit_liquidation": 7.0, "equity_max_drawdown": 3.0}}
    rep = {"window": ["2022-06-20", "2026-06-24"], "deposit": 90000.0, "arms": [arm(E4T.CONTROL, 111, "covering:robo", [0.0, -1.0, 0.0]), arm(E4T.FOREIGN, 222, "covering:duka", [0.0, -5.0, -2.0])]}
    cycles_all = {E4T.CONTROL: [], E4T.FOREIGN: [{"direction": 1, "levels": 3, "open_time": iso(A), "close_time": iso(A + 3600), "profit": 4.0, "closed": True, "close_reason": "tp"}]}
    fb = foreign_bundle("EURCAD", read_json=lambda p: rep, read_cycles=lambda p: cycles_all)
    assert fb["meta"]["tick_count"] == 222 and fb["meta"]["tick_cache_sha256"] == "covering:duka" and fb["meta"]["peak_memory_mb"] == 9000.0 and fb["meta"]["stopped_out"] is False
    assert fb["doc"]["sides"]["long"]["floating_close"] == [0.0, -5.0, -2.0] and len(fb["doc"]["cycles_raw"]) == 1 and fb["doc"]["cycles_raw"][0]["profit"] == 4.0 and fb["doc"]["ticks"] == 222
    rep2 = {"window": ["2022-06-20", "2026-06-24"], "arms": [arm("other", 5, "s5", [0.0, 0.0, 0.0]), arm("another", 6, "s6", [0.0, -3.0, 0.0])]}
    assert foreign_bundle("EURCAD", read_json=lambda p: rep2, read_cycles=lambda p: {})["meta"]["tick_count"] == 6                  # no arm of that name: the last one
    assert foreign_bundle("EURCAD", read_json=lambda p: None, read_cycles=lambda p: {}) is None and foreign_bundle("EURCAD", read_json=lambda p: {"arms": []}, read_cycles=lambda p: {}) is None
    assert stopped_out({"outcome": {"stopped_out": True}}) is True and stopped_out({"outcome": {"stopped_out": False}}) is False and stopped_out(None) is False
    # the tape of a cap run against the base arm
    assert same_tape({"tick_count": 5, "tick_cache_sha256": "x"}, {"tick_count": 5, "tick_cache_sha256": "x"}) == []
    assert "tick count differs" in same_tape({"tick_count": 5, "tick_cache_sha256": "x"}, {"tick_count": 6, "tick_cache_sha256": "x"})[0]
    assert "sha256 differs" in same_tape({"tick_count": 5, "tick_cache_sha256": "x"}, {"tick_count": 5, "tick_cache_sha256": "y"})[0]
    assert len(same_tape({"tick_count": 5, "tick_cache_sha256": None}, {"tick_count": 5, "tick_cache_sha256": "y"})) == 1 and "no tape sha256" in same_tape({"tick_count": 5, "tick_cache_sha256": None}, {"tick_count": 5})[0]
    # the environment of an engine child
    assert len(env_problems({})) == 1 and env_problems({"NEVOD_NO_SLICE_CACHE": "1"}) == [] and "NEVOD_TICK_CACHE_DIR" in env_problems({"NEVOD_NO_SLICE_CACHE": "1", "NEVOD_TICK_CACHE_DIR": "D:/x"})[0]
    assert len(env_problems({"NEVOD_TICK_CACHE_DIR": "D:/x"})) == 2
    # the foreign document: identity fields for stale_reason, the arm's curves, nothing that the run did not return
    res = {"metrics": {"hourly_curves": {"long": {}, "short": {}}, "_peak_memory_mb": 1.0, "net_profit_liquidation": 2.0, "equity_max_drawdown": 3.0, "trades": 4}, "cycles": [], "tick_count": 9, "tick_cache_sha256": "covering:q"}
    fd = build_foreign_doc("EURCAD", "cap", {"max_open_orders_base_buy": 14}, res, "D:/mix", 90000.0)
    assert fd["catalog"] == "V9_EURCAD_CONS" and fd["run_id"] == "402c713f" and fd["window"] == ["2022-06-20", "2026-06-24"] and fd["tick_count"] == 9 and fd["config_patch"] == {"max_open_orders_base_buy": 14} and fd["arm"] == "cap"
    import t485_reserve as R0
    assert R0.stale_reason(fd, {"catalog": "V9_EURCAD_CONS", "run_id": "402c713f", "config_patch": {"max_open_orders_base_buy": 14}}) is None
    assert R0.stale_reason(fd, {"catalog": "V9_EURCAD_CONS", "run_id": "402c713f", "config_patch": {"max_open_orders_base_buy": 13}}) is not None
    assert foreign_cap_state("EURCAD", "cap", {"max_open_orders_base_buy": 14}, read=lambda p: fd) == "fresh" and foreign_cap_state("EURCAD", "cap", {"x": 1}, read=lambda p: fd).startswith("stale: ")
    assert foreign_cap_state("EURCAD", "cap", {}, read=lambda p: None) == "missing"
    assert foreign_cap_path("EURCAD", "cap").endswith(os.path.join("logs", "t588", "foreign_EURCAD_cap.json.gz"))
    # the curves come from the metrics (the shape of one_arm), and from the payload level when a runner puts them NEXT TO the metrics (the guard of tests/test_payload_level_guard.py)
    assert fd["hourly_curves"] == {"long": {}, "short": {}}
    side = {"long": {"floating_close": [1.0]}, "short": {}}
    fd2 = build_foreign_doc("EURCAD", "cap", {}, {"metrics": {"trades": 4}, "hourly_curves": side, "cycles": []}, "D:/mix", 90000.0)
    assert fd2["hourly_curves"] == side and build_foreign_doc("EURCAD", "cap", {}, {"metrics": {"trades": 4}, "cycles": []}, "D:/mix", 90000.0)["hourly_curves"] is None
    # the worker on fakes: the order of the refusals, the tape assertion, the resume, the stale document moved aside
    import contextlib
    import tempfile
    with tempfile.TemporaryDirectory() as wd:
        mixd = os.path.join(wd, "mix")
        os.makedirs(mixd)
        with open(os.path.join(mixd, "README.txt"), "w") as fh:
            fh.write("x")
        wcfg = {"max_open_orders_base_buy": 15, "max_open_orders_base_sell": 15, "mult_start_base_buy": 4, "mult_start_base_sell": 2}

        class WE:
            CACHE = os.path.join(wd, "cache")
            MIN_FREE_GB = 20.0
            RUN_FROM, RUN_TO = "2022-06-20", "2026-06-24"
            left, free = [], 99.0

            @staticmethod
            def mix_dir(leg):
                return mixd

            @classmethod
            def mix_problems(cls, leg):
                return list(cls.left)

            @classmethod
            def free_gb(cls, path):
                return cls.free

        class WS:
            D_FROM = D_TO = THEIRS = None
            DEPOSIT = 90000.0
            calls, sha, ticks = [], "covering:q", 5

            @classmethod
            def configure(cls, leg, card, catalog, theirs=None, d_from=None, d_to=None, tag=""):
                cls.calls.append(("configure", leg, card, catalog, theirs, d_from, d_to, tag))
                cls.D_FROM, cls.D_TO, cls.THEIRS = d_from, d_to, theirs

            @classmethod
            def one_arm(cls, name, cache_dir, patch=None):
                cls.calls.append(("one_arm", name, cache_dir, patch))
                return {"metrics": {"hourly_curves": {"long": {}, "short": {}}, "_peak_memory_mb": 7.0}, "cycles": [], "tick_count": cls.ticks, "tick_cache_sha256": cls.sha, "seconds": 3.0}
        bun = lambda leg: {"meta": {"tick_count": 5, "tick_cache_sha256": "covering:q"}}                       # noqa: E731
        tgt = os.path.join(wd, "out", "foreign_EURCAD_cap.json.gz")
        logs2 = []
        okc = dict(E=WE, S=WS, cfg=wcfg, bundle_fn=bun, env={"NEVOD_NO_SLICE_CACHE": "1"}, problems=lambda sy, c: [], path=tgt, log=logs2.append)
        assert one_foreign("EURCAD", "cap", E=WE, S=WS, cfg=wcfg, bundle_fn=bun, env={}, path=tgt, log=logs2.append) == 7 and WS.calls == []                    # the environment of the child is wrong: refused first
        assert one_foreign("EURCAD", "cap", **dict(okc, cfg=dict(wcfg, max_open_orders_base_buy=2))) == 8 and WS.calls == []                                  # a ladder of two knees cannot be shortened
        assert one_foreign("EURCAD", "cap", **dict(okc, problems=lambda sy, c: ["bad"])) == 8 and WS.calls == []                                              # the engine refuses the patched config
        assert one_foreign("EURCAD", "cap", **dict(okc, bundle_fn=lambda leg: None)) == 2 and WS.calls == []                                                   # no base arm
        WE.left = ["window is not stamped"]
        assert one_foreign("EURCAD", "cap", **okc) == 2 and WS.calls == []                                                                                      # the mixed cache is not fit
        os.remove(os.path.join(mixd, "README.txt"))
        assert one_foreign("EURCAD", "cap", **okc) == 2 and WS.calls == [] and any("no README.txt" in x for x in logs2)                                       # a mixed cache without its README was never prepared
        with open(os.path.join(mixd, "README.txt"), "w") as fh:
            fh.write("x")
        WE.left, WE.free = [], 5.0
        assert one_foreign("EURCAD", "cap", **okc) == 3 and WS.calls == []                                                                                      # the disk is short
        WE.free = 19.99
        assert one_foreign("EURCAD", "cap", **okc) == 3 and WS.calls == []                                                                                      # the rule is 20 GB: 19.99 is short
        WE.free = 20.0
        assert one_foreign("EURCAD", "noop", **dict(okc, path=os.path.join(wd, "out", "edge.json.gz"))) == 0 and [c[0] for c in WS.calls] == ["configure", "one_arm"]    # exactly 20.0 is enough
        WS.calls.clear()
        WE.free = 99.0
        assert one_foreign("EURCAD", "cap", **okc) == 0 and [c[0] for c in WS.calls] == ["configure", "one_arm"], WS.calls
        assert WS.calls[0][1:] == ("EURCAD", "402c713f", "V9_EURCAD_CONS", mixd, "2022-06-20", "2026-06-24", "t588") and WS.calls[1][1:] == ("cap", mixd, {"max_open_orders_base_buy": 14, "max_open_orders_base_sell": 14})
        doc_w = _read_gz(tgt)
        assert doc_w["arm"] == "cap" and doc_w["config_patch"] == {"max_open_orders_base_buy": 14, "max_open_orders_base_sell": 14} and doc_w["tick_count"] == 5 and doc_w["catalog"] == "V9_EURCAD_CONS" \
            and doc_w["tape_check"] == ["same tick count and tape sha256 as the base arm"] and doc_w["peak_memory_mb"] == 7.0 and not os.path.exists(tgt + ".MISMATCH"), doc_w
        for i_arm, i_want in (("cap_sell", {"max_open_orders_base_sell": 14}), ("cap_buy", {"max_open_orders_base_buy": 14})):                                  # T-592: one side of the cap patch only
            i_path = os.path.join(wd, "out", "foreign_EURCAD_%s.json.gz" % i_arm)
            assert one_foreign("EURCAD", i_arm, **dict(okc, path=i_path)) == 0 and WS.calls[-1][1:] == (i_arm, mixd, i_want), (i_arm, WS.calls[-1])
            i_doc = _read_gz(i_path)
            assert i_doc["arm"] == i_arm and i_doc["config_patch"] == i_want, i_doc
        n_calls = len(WS.calls)
        assert one_foreign("EURCAD", "cap", **okc) == 0 and len(WS.calls) == n_calls                                                                           # the document is fresh: no second run
        # a document of another patch is stale: moved aside, the run is made again
        _write_gz(tgt, dict(doc_w, config_patch={"max_open_orders_base_buy": 13}))
        assert one_foreign("EURCAD", "cap", **okc) == 0 and len(WS.calls) == n_calls + 2 and any(f.startswith("foreign_EURCAD_cap.json.gz.stale") for f in os.listdir(os.path.dirname(tgt))), os.listdir(os.path.dirname(tgt))
        assert _read_gz(tgt)["config_patch"] == {"max_open_orders_base_buy": 14, "max_open_orders_base_sell": 14}
        # the tape of the run is not the tape of the base arm: refused, the document kept beside, the target untouched
        tgt2 = os.path.join(wd, "out", "foreign_EURCAD_noop.json.gz")
        WS.sha = "covering:other"
        assert one_foreign("EURCAD", "noop", **dict(okc, path=tgt2)) == 6 and os.path.exists(tgt2 + ".MISMATCH") and not os.path.exists(tgt2), os.listdir(os.path.dirname(tgt))
        assert _read_gz(tgt2 + ".MISMATCH")["config_patch"] == K.patch_for("noop", wcfg, {}) and "sha256 differs" in _read_gz(tgt2 + ".MISMATCH")["tape_check"][0]
        WS.sha, WS.ticks = "covering:q", 6
        assert one_foreign("EURCAD", "noop", **dict(okc, path=os.path.join(wd, "out", "n2.json.gz"))) == 6                                                        # another tick count is refused too
        # a base arm without a recorded sha256 compares the tick counts only: allowed, and said
        WS.ticks = 5
        no_sha = lambda leg: {"meta": {"tick_count": 5, "tick_cache_sha256": None}}                       # noqa: E731
        assert one_foreign("EURCAD", "noop", **dict(okc, path=os.path.join(wd, "out", "n3.json.gz"), bundle_fn=no_sha)) == 0
        assert "carries no tape sha256" in _read_gz(os.path.join(wd, "out", "n3.json.gz"))["tape_check"][0]
        # the preparation: only the links are made when every other step is done; a step that is not done stops it BEFORE anything is placed (that step may ask the feed)
        bars = os.path.join(wd, "bars.parquet")
        with open(bars, "w") as fh:
            fh.write("b")

        class PE:
            placed, state = [], {"win": "w.parquet", "swept": True, "signed": True, "bars": bars, "why": None, "left": []}
            CACHE = "c"

            @classmethod
            def window_path(cls, leg, cache):
                return cls.state["win"]

            @staticmethod
            def sweep_marker(leg):
                return "m.json"

            @classmethod
            def _swept(cls, marker, win):
                return cls.state["swept"]

            @classmethod
            def window_signed(cls, leg):
                return cls.state["signed"]

            @classmethod
            def bars_path(cls, leg):
                return cls.state["bars"]

            @classmethod
            def current_plan(cls, leg):
                return [("link", "a", "b")], cls.state["why"]

            @classmethod
            def apply_plan(cls, plan):
                cls.placed.append(plan)
                return ["b"]

            @staticmethod
            def mix_dir(leg):
                return os.path.join(wd, "pmix_" + leg)

            @staticmethod
            def readme_text(leg, conv):
                return "README of %s" % leg

            @staticmethod
            def conv_pair(leg):
                return None

            @classmethod
            def mix_problems(cls, leg):
                return list(cls.state["left"])
        pl_log = []
        assert prepare_foreign(["NZDUSD"], log=pl_log.append, E=PE) == 0 and PE.placed == [[("link", "a", "b")]] and open(os.path.join(wd, "pmix_NZDUSD", "README.txt")).read() == "README of NZDUSD" and "ready" in pl_log[-1]
        for key, val in (("swept", False), ("signed", False), ("bars", os.path.join(wd, "nope.parquet")), ("win", None), ("why", "no Robo window of the conversion pair")):
            PE.placed.clear()
            PE.state = dict(PE.state, **{"swept": True, "signed": True, "bars": bars, "win": "w.parquet", "why": None, key: val})
            pl_log.clear()
            assert prepare_foreign(["GBPNZD"], log=pl_log.append, E=PE) == 1 and PE.placed == [] and "NOT built" in pl_log[0] and "e4_leg_pipeline.py --prepare GBPNZD" in pl_log[0], (key, pl_log)
        PE.state = dict(PE.state, swept=True, signed=True, bars=bars, win="w.parquet", why=None, left=["window is not stamped"])
        PE.placed.clear()
        pl_log.clear()
        assert prepare_foreign(["USDCAD"], log=pl_log.append, E=PE) == 1 and "not fit" in pl_log[-1]
    # the plan: a binding leg is run, a done one is not, a non-binding one is skipped unless asked, a stale one is rerun, the noop route check runs for any leg
    pl = foreign_plan(["A", "B", "C", "D", "E"], {"A": 2, "B": 3, "C": 0, "D": 1, "E": None}, {"A": "missing", "B": "fresh", "C": "missing", "D": "stale: patch", "E": "missing"})
    assert [(p["leg"], p["state"]) for p in pl] == [("A", "run"), ("B", "done"), ("C", "skip"), ("D", "run"), ("E", "skip")], pl
    assert "stale" in pl[3]["why"] and "cycle(s) at the ceiling" in pl[0]["why"] and "non-binding" in pl[2]["why"]
    assert foreign_plan(["C"], {"C": 0}, {"C": "missing"}, also_nonbinding=True)[0]["state"] == "run" and foreign_plan(["C"], {"C": 0}, {"C": "missing"}, arm="noop")[0]["state"] == "run"
    # the worker command is what the heavy gate recognises as a heavy lab driver; the launcher itself is not
    import heavy_gate as HG
    wc = worker_cmd("NZDUSD", "cap")
    assert HG.classify("python.exe", " ".join(wc)) == "t588_cap_replication" and wc[wc.index("--one") + 1] == "NZDUSD" and wc[-2:] == ["--arm", "cap"]
    assert HG.classify("python.exe", " ".join(wc[:5] + ["--run-foreign"])) is None
    assert expected_peak_mb("X", {"meta": {"peak_memory_mb": 1000.0}}) == 1250.0 and expected_peak_mb("X", {"meta": {}}) == 20000.0

    # ---- the launcher on fakes: one worker at a time, the E4 environment for each child, memory and the heavy gate asked before each start, a refusal while a mixed cache is unfit
    class FakeProc:
        rc = 0

        def __init__(self, polls):
            self.polls = polls

        def poll(self):
            self.polls -= 1
            return None if self.polls > 0 else FakeProc.rc

    class LaunchDocs:
        def base(self, c):
            n = {"AAAAAA": 2, "BBBBBB": 0, "CCCCCC": 5}[c["sym"]]
            return {"cycles_raw": [cy(1, 15, A + 100 + i, A + 200 + i) for i in range(n)]}, a_, b_

        def cap_level(self, c):
            return 15

        def cfg(self, leg):
            return cfg

        def foreign_bundle(self, leg):
            return {"meta": {"peak_memory_mb": 1000.0}}
    started, gate_calls = [], []
    clk = [0.0]
    fake_E = type("E", (), {"env_run": staticmethod(lambda: {"NEVOD_NO_SLICE_CACHE": "1"}), "mix_problems": staticmethod(lambda leg: [])})
    import sys as _sys
    me = _sys.modules[__name__]
    saved = (me.FOREIGN_CARDS, me._e4, me.foreign_cap_state)
    me.FOREIGN_CARDS = dict(FOREIGN_CARDS, AAAAAA=("c1", "cat"), BBBBBB=("c2", "cat"), CCCCCC=("c3", "cat"))
    me._e4 = lambda: fake_E
    me.foreign_cap_state = lambda leg, arm, patch, read=None: "missing"
    try:
        logs = []
        rc = run_foreign(["AAAAAA", "BBBBBB", "CCCCCC"], workers=1, log=logs.append, docs=LaunchDocs(), popen=lambda cmd, **kw: (started.append((cmd[cmd.index("--one") + 1], kw["env"])), FakeProc(2))[1],
                         sleep=lambda s: clk.__setitem__(0, clk[0] + s), clock=lambda: clk[0], mem_ok=lambda need, avail: True, yielding=lambda: False, wait_free=lambda label: (gate_calls.append(label), True)[1], open_log=lambda leg, arm: None)
        assert rc == 0 and [s[0] for s in started] == ["AAAAAA", "CCCCCC"], (rc, started, logs)                       # BBBBBB has no cycle at the ceiling: skipped
        assert all(s[1] == {"NEVOD_NO_SLICE_CACHE": "1"} for s in started) and len(gate_calls) == 2 and "non-binding" in " ".join(logs)
        started.clear()
        rc = run_foreign(["BBBBBB"], workers=1, log=logs.append, docs=LaunchDocs(), popen=lambda cmd, **kw: started.append(cmd), sleep=lambda s: None, clock=lambda: 0.0,
                         mem_ok=lambda n, a: True, yielding=lambda: False, wait_free=lambda l: True, also_nonbinding=False, open_log=lambda leg, arm: None)
        assert rc == 0 and started == []                                                                                 # nothing to run
        # T-592: a leg whose cycles stop one knee short of the ceiling is skipped by the registered screen and run by the lowered one
        class LaunchDocs14(LaunchDocs):
            def base(self, c):
                return {"cycles_raw": [cy(1, 14, A + 100 + i, A + 200 + i) for i in range(3)]}, a_, b_
        started.clear()
        rc0 = run_foreign(["BBBBBB"], workers=1, log=logs.append, docs=LaunchDocs14(), popen=lambda cmd, **kw: (started.append(cmd), FakeProc(2))[1], sleep=lambda s: None, clock=lambda: 0.0,
                          mem_ok=lambda n, a: True, yielding=lambda: False, wait_free=lambda l: True, open_log=lambda leg, arm: None)
        assert rc0 == 0 and started == [], (rc0, started)                                                                # the registered screen: no cycle at 15
        rc1 = run_foreign(["BBBBBB"], workers=1, screen_below=1, log=logs.append, docs=LaunchDocs14(), popen=lambda cmd, **kw: (started.append(cmd), FakeProc(2))[1], sleep=lambda s: None, clock=lambda: 0.0,
                          mem_ok=lambda n, a: True, yielding=lambda: False, wait_free=lambda l: True, open_log=lambda leg, arm: None)
        assert rc1 == 0 and len(started) == 1 and started[0][started[0].index("--one") + 1] == "BBBBBB", (rc1, started)    # the lowered screen runs it
        assert screen_levels({1: 15, -1: 15}, 1) == {1: 14, -1: 14} and screen_levels({1: 15, -1: 0}, 1) == {1: 14, -1: 0} and screen_levels({1: 15, -1: 12}) == {1: 15, -1: 12} and screen_levels(15, 1) == 14 and screen_levels(0, 1) == 0 and screen_levels(15) == 15, "screen_levels"
        assert build_parser().parse_args(["--run-foreign", "--screen-below", "1"]).screen_below == 1 and build_parser().parse_args(["--run-foreign"]).screen_below == 0
        started.clear()
        fake_E.mix_problems = staticmethod(lambda leg: ["window is not stamped"])
        rc = run_foreign(["AAAAAA"], workers=1, log=logs.append, docs=LaunchDocs(), popen=lambda cmd, **kw: started.append(cmd), sleep=lambda s: None, clock=lambda: 0.0,
                         mem_ok=lambda n, a: True, yielding=lambda: False, wait_free=lambda l: True, open_log=lambda leg, arm: None)
        assert rc == 2 and started == []                                                                                 # an unfit mixed cache refuses BEFORE any start
        fake_E.mix_problems = staticmethod(lambda leg: [])
        rc = run_foreign(["AAAAAA"], workers=1, log=logs.append, docs=LaunchDocs(), popen=lambda cmd, **kw: FakeProc(1), sleep=lambda s: clk.__setitem__(0, clk[0] + s), clock=lambda: clk[0],
                         mem_ok=lambda n, a: False, yielding=lambda: False, wait_free=lambda l: True, max_hours=0.01, open_log=lambda leg, arm: None)
        assert rc == 5                                                                                                   # no memory ever: the time ceiling ends it, resumable
        rc = run_foreign(["AAAAAA"], workers=1, log=logs.append, docs=LaunchDocs(), popen=lambda cmd, **kw: FakeProc(1), sleep=lambda s: None, clock=lambda: 0.0,
                         mem_ok=lambda n, a: True, yielding=lambda: False, wait_free=lambda l: False, open_log=lambda leg, arm: None)
        assert rc == 4
        FakeProc.rc = 5
        rc = run_foreign(["AAAAAA"], workers=1, log=logs.append, docs=LaunchDocs(), popen=lambda cmd, **kw: FakeProc(1), sleep=lambda s: None, clock=lambda: 0.0,
                         mem_ok=lambda n, a: True, yielding=lambda: False, wait_free=lambda l: True, open_log=lambda leg, arm: None)
        assert rc == 3 and any("returned 5" in x for x in logs)                                                      # a worker that fails is said and counted
        FakeProc.rc = 0                                                                                                   # the heavy gate never freed
    finally:
        me.FOREIGN_CARDS, me._e4, me.foreign_cap_state = saved

    # ---- the report: the provenance marker in the head, income and floor apart for the base and the lever, the prediction block, and none of the glyphs the ASCII rule forbids next to a number
    recs = [r1, r2_, r3, r4]
    for k, r in enumerate(recs):
        r["cell"] = dict(cell, id="X%d:early" % k)
    txt = render(recs, now="2026-10-11 22:00")
    lines = txt.split("\n")
    assert lines[1].startswith("ПРОИСХОЖДЕНИЕ:") and "t588_cap_replication.py --report" in lines[1] and lines[0].startswith("T-588:"), lines[:2]
    row0 = [ln for ln in lines if ln.startswith("X0:early")][0]
    assert "WON" in row0 and " win " in row0, row0
    assert ("%.0f" % mb["floor"]) in row0 and ("%.0f" % mc["floor"]) in row0 and "1/0" in row0, row0
    assert any(ln.startswith("X3:early") and "PENDING" in ln for ln in lines) and "predict_1011r" in txt and "(a) on the 6 clean cells at least 4 wins" in txt and "KILL CONDITION" in txt
    assert "NON-BINDING CELLS (neither won nor lost): X2:early" in txt and "PENDING CELLS (binding, no cap document yet): X3:early" in txt and "BASE PROVENANCE" in txt and "ГРАНИЦА КОРПУСА" in txt
    forbidden = "".join(chr(c) for c in (0x2212, 0x00d7, 0x2248, 0x2264, 0x2265, 0x00b1, 0x2013, 0x2014))
    assert not any(ch in forbidden for ch in txt), "a glyph the ASCII rule forbids is in the report"
    assert not any(ch in forbidden for ch in render_plan([{"cell": cs[0], "base": "x", "cap": "y", "ceil": {"n": 1, "straddling": 1}, "plan": "RUN", "data": "ok"}]))
    rdr_txt = render([dict(rdr, cell=dict(cell, id="Y:early"))], now="2026-10-11 22:00")
    assert "BASE OLDER THAN THE ENGINE (not strictly paired; a noop base of the current engine is the cure): Y:early" in rdr_txt and "cure): none" in txt, rdr_txt
    # ---- the survivors of the strict mutants (11.10 night): the guards of the relative change, the unmeasured cases, the flags, the prefix boundaries, the exact details of the prediction
    import inspect
    nan_ = float("nan")
    assert pct_change(nan_, 1.0) is None and pct_change(1.0, nan_) is None and pct_change(None, None) is None and pct_change(1.0, None) is None
    assert abs(pct_change(3.0, 0.5) - 5.0) < 1e-12 and abs(pct_change(1.0, 1e-9) - (1e9 - 1.0)) < 1.0 and pct_change(1.0, 0.0) is None and pct_change(0.5, -0.5) is None
    full = {"yearly": 0.1, "floor": 100.0}
    um = lambda **kw: judge({"base": dict(full, **kw.get("b", {})), "cap": dict(full, **kw.get("c", {})), "ceil_base": {"n": 1}, "identical": None})      # noqa: E731
    assert um() == LOST and um(b={"floor": None}) == UNMEASURED and um(c={"floor": None}) == UNMEASURED and um(b={"yearly": nan_}) == UNMEASURED and um(c={"yearly": None}) == UNMEASURED
    cyc_none = {"direction": 1, "levels": None, "open_time": iso(A), "close_time": iso(A + 3600), "closed": True}
    assert ceiling_cycles({"cycles_raw": [cyc_none]}, A, A + 7200, 1)["n"] == 0                                           # no depth counts as depth 0
    cyc_open_t = {"direction": 1, "levels": 15, "open_time": iso(A), "close_time": iso(A + 3600), "closed": False}
    cyc_closed_no_t = {"direction": 1, "levels": 15, "open_time": iso(A), "close_time": None, "closed": True}
    for cy_ in (cyc_open_t, cyc_closed_no_t):
        got_ = ceiling_cycles({"cycles_raw": [cy_]}, A - 7200, A + 7200, 15)
        assert got_["n"] == 1 and got_["items"][0][3] is None and got_["straddling"] == 1, got_                              # a cycle is closed only if it says so AND has a close time
    assert ceiling_cycles({"cycles_raw": [dict(cyc_none, levels=15)]}, A - 7200, A + 7200, 15)["items"][0][1] == 15
    ff = lambda **kw: flags_of(dict({"base": {"income": 1.0}, "cap": None, "ceil_base": None, "ceil_cap": None, "prefix": None, "status": "X", "identical": None}, **kw))      # noqa: E731
    assert ff() == [] and ff(base={"income": -0.01}) == ["base income < 0"] and ff(base={"income": 0.0}) == [] and ff(base={"income": None}) == [] and ff(base=None) == []
    assert "ceiling cycle never closed" in ff(ceil_base={"n": 1, "straddling": 0, "items": [(1, 15, 5, None)]}) and ff(ceil_base={"n": 1, "straddling": 0, "items": [(1, 15, 5, 9)]}) == [] and ff(ceil_base={"n": 0, "straddling": 0, "items": []}) == []
    assert ff(status=PENDING) == ["no cap document yet"] and ff(status=PENDING, cap={"income": 1.0}) == [] and ff(status=WON) == []
    assert "PATCH DID NOT BITE: the cap run has 2 cycle(s) at the ceiling" in ff(ceil_cap={"n": 2}) and ff(ceil_cap={"n": 0}) == []
    nb_ = dict(status=NONBINDING, cap={"income": 1.0})
    assert "ceiling cycles in the base but the cap run is identical inside the window" in ff(identical=True, ceil_base={"n": 2, "straddling": 0, "items": []}, **nb_) and ff(identical=True, ceil_base={"n": 0, "straddling": 0, "items": []}, **nb_) == []
    assert ff(identical=False, **nb_) == ["CAP RUN DIFFERS from the base although no cycle reached the ceiling: look (DEBT T-592)"] and ff(identical=None, **nb_) == [] and ff(identical=False, status=WON, cap={"income": 1.0}) == []
    # the prefix of a mini-run at its boundaries
    sdd = lambda hs: {"hour_epoch": [h[0] for h in hs], "floating_close": [h[1] for h in hs], "margin_close": [h[2] for h in hs]}      # noqa: E731
    pdoc = lambda cycles, hl=(), hs=(): {"cycles_raw": cycles, "sides": {"long": sdd(hl), "short": sdd(hs)}}                         # noqa: E731
    pcy = lambda o, c, pr, closed=True, d=1, lv=3: {"direction": d, "levels": lv, "open_time": iso(o), "close_time": iso(c) if c is not None else None, "profit": pr, "closed": closed}      # noqa: E731
    T1 = A + 10 * 3600
    p0 = prefix_report(pdoc([pcy(A, A + 3600, 5.0)], [(A, 0.0, 5.0)]), pdoc([pcy(A, A + 3600, 5.0)], [(A, 0.0, 5.0)]), T1)
    assert p0["cycles_equal"] and p0["hours_equal"] and p0["profit_diffs"] == 0 and p0["first_diff"] is None and p0["drift"] is False and p0["cycles_n"] == 1 and p0["hours_n"] == 1 and p0["max_profit_diff"] == 0.0, p0
    pd1 = prefix_report(pdoc([pcy(A, A + 3600, 5.0)], [(A, 0.0, 5.0)]), pdoc([pcy(A, A + 3600, 5.0000011)], [(A, 0.0, 5.0)]), T1)
    assert pd1["drift"] is True and pd1["profit_diffs"] == 1 and 1.0e-6 < pd1["max_profit_diff"] < 1.2e-6 and "another profit (largest difference 0.000001" in pd1["first_diff"], pd1
    pd2 = prefix_report(pdoc([pcy(A, A + 3600, 5.0)], [(A, 0.0, 5.0)]), pdoc([pcy(A, A + 3600, 5.0000009)], [(A, 0.0, 5.0)]), T1)
    assert pd2["cycles_equal"] and pd2["drift"] is False and pd2["profit_diffs"] == 0, pd2                                          # inside the tolerance
    edge = prefix_report(pdoc([pcy(A, T1, 5.0)]), pdoc([pcy(A, T1, 99.0)]), T1)
    assert edge["cycles_equal"] and edge["cycles_n"] == 0, edge                                                                       # a cycle that closes AT t1 is not before it
    edge2 = prefix_report(pdoc([pcy(A, T1 - 1, 5.0)]), pdoc([pcy(A, T1 - 1, 99.0)]), T1)
    assert edge2["cycles_n"] == 1 and edge2["drift"] is True, edge2
    for odd in (pcy(A, A + 3600, 5.0, closed=False), pcy(A, None, 5.0)):
        assert prefix_report(pdoc([odd]), pdoc([]), T1)["cycles_equal"], odd                                                           # not closed, or no close time: not a closed cycle
    sh = prefix_report(pdoc([]), pdoc([pcy(A, A + 3600, 5.0)]), T1)
    assert sh["cycles_same_shape"] is False and sh["first_diff"] == "cycles closed before the first ceiling cycle differ: 0 only in the base (first []), 1 only in the cap run (first [(1, 3, '%s', '%s')])" % (iso(A), iso(A + 3600)), sh["first_diff"]
    h_end = prefix_report(pdoc([], [(T1 - 3600, 0.0, 5.0)]), pdoc([], [(T1 - 3600, 0.0, 5.0)]), T1)
    h_out = prefix_report(pdoc([], [(T1 - 3599, 0.0, 5.0)]), pdoc([], [(T1 - 3599, 99.0, 5.0)]), T1)
    assert h_end["hours_n"] == 1 and h_out["hours_n"] == 0 and h_out["hours_equal"] is True, (h_end, h_out)                        # a row counts when it ENDED at or before t1
    hd = prefix_report(pdoc([], [(A, 0.0, 5.0)]), pdoc([], [(A, 0.000002, 5.0)]), T1)
    assert hd["hours_equal"] is False and hd["first_diff"].startswith("hourly row ('long', %d) differs" % A) and hd["drift"] is False, hd
    assert prefix_report(pdoc([], [(A, 0.0, 5.0)]), pdoc([], [(A, 0.0000009, 5.0)]), T1)["hours_equal"] is True and prefix_report(pdoc([], [(A, 0.0, 5.0)]), pdoc([], [(A, 0.0, 5.000002)]), T1)["hours_equal"] is False
    assert prefix_report(pdoc([], [(A, None, 5.0)]), pdoc([], [(A, None, 5.0)]), T1)["hours_equal"] is True and prefix_report(pdoc([], [(A, None, 5.0)]), pdoc([], [(A, 0.0, 5.0)]), T1)["hours_equal"] is False
    hs_ = prefix_report(pdoc([], [(A, 0.0, 5.0)]), pdoc([], [(A, 0.0, 5.0), (A + 3600, 0.0, 5.0)]), T1)
    assert hs_["hours_equal"] is False and hs_["first_diff"] == "the hourly rows before the first ceiling cycle are not the same set (base 1, cap run 2)", hs_
    # the counts of a group and the exact text of the prediction (d)
    assert group_counts([pseudo("clean", WON, 0.02), pseudo("clean", PENDING), pseudo("clean", LOST, -0.01), pseudo("clean", NONBINDING)])["possible"] == 2
    pdx = {it["name"]: it for it in predictions([pseudo("clean", WON, 0.03)] * 6 + [pseudo("foreign", WON, 0.03)] * 5 + [pseudo("foreign", PENDING)])["items"]}
    assert pdx["d"]["state"] == "OPEN" and pdx["d"]["detail"] == "provisional median +3.0% over 11 cells, 1 pending" and pdx["d"]["text"] == "the median change of the yearly ratio lies in +1%..+6%", pdx["d"]
    pdy = {it["name"]: it for it in predictions([pseudo("clean", WON, 0.03)] * 6 + [pseudo("foreign", WON, 0.03)] * 6)["items"]}
    assert pdy["d"]["state"] == "HIT" and pdy["d"]["detail"] == "median +3.0% over 12 binding cells with a positive base ratio", pdy["d"]
    pdz = {it["name"]: it for it in predictions([pseudo("clean", WON, 0.10)] * 6 + [pseudo("foreign", WON, 0.10)] * 6)["items"]}
    assert pdz["d"]["state"] == "MISS" and pdz["d"]["detail"] == "median +10.0% over 12 binding cells with a positive base ratio; MISS by 4.0 points (band +1%..+6%)", pdz["d"]
    pdl = {it["name"]: it for it in predictions([pseudo("clean", WON, -0.02)] * 6 + [pseudo("foreign", WON, -0.02)] * 6)["items"]}
    assert pdl["d"]["state"] == "MISS" and pdl["d"]["detail"].endswith("; MISS by 3.0 points (band +1%..+6%)"), pdl["d"]
    assert {k: v.default for k, v in inspect.signature(run_foreign).parameters.items() if k in ("poll", "max_hours", "workers", "also_nonbinding", "wait_heavy")} == dict(workers=1, wait_heavy=True, also_nonbinding=False, poll=15.0, max_hours=12.0)
    # T-592 item 2: the patches of the isolating arms, the pure comparison of the documents, the printed report, the flags
    i_cfg = {"max_open_orders_base_buy": 15, "max_open_orders_base_sell": 15, "mult_start_base_buy": 4, "mult_start_base_sell": 2, "mult_stop_base_buy": 15}
    i_nov = lambda *_a: []                                                                                                           # noqa: E731
    assert arm_patch("X", "cap", i_cfg, i_nov) == {"max_open_orders_base_buy": 14, "max_open_orders_base_sell": 14, "mult_stop_base_buy": 14}
    assert arm_patch("X", "cap_sell", i_cfg, i_nov) == {"max_open_orders_base_sell": 14} and arm_patch("X", "cap_buy", i_cfg, i_nov) == {"max_open_orders_base_buy": 14, "mult_stop_base_buy": 14}
    assert arm_patch("X", "noop", i_cfg) == K.patch_for("noop", i_cfg, {})
    for bad_arm, bad_cfg in (("nonsense", i_cfg), ("cap_sell", dict(i_cfg, max_open_orders_base_sell=0))):
        try:
            arm_patch("X", bad_arm, bad_cfg, i_nov)
        except ValueError:
            pass
        else:
            raise AssertionError("arm_patch accepted %r" % (bad_arm,))
    assert foreign_plan(["C"], {"C": 0}, {"C": "missing"}, arm="cap_sell")[0]["state"] == "run" and foreign_plan(["C"], {"C": 0}, {"C": "missing"})[0]["state"] == "skip", "an isolating arm runs on a leg that never reached the ceiling"
    i_hr = lambda *v: [(1000 + 3600 * i, x, 5.0) for i, x in enumerate(v)]                                                         # noqa: E731
    L0 = {"hours": i_hr(1.0, 2.0, 3.0), "cycles": [(1100, 4.0), (9000, 5.0)]}
    assert leg_difference(L0, copy.deepcopy(L0)) == {"same": True, "hours_diff": 0, "cycles_diff": 0, "first_epoch": None}
    L1 = {"hours": i_hr(1.0, 2.5, 3.5), "cycles": [(1100, 4.0), (9000, 5.0)]}
    assert leg_difference(L0, L1) == {"same": False, "hours_diff": 2, "cycles_diff": 0, "first_epoch": 1000 + 3600}, leg_difference(L0, L1)
    L2 = {"hours": i_hr(1.0, 2.0, 3.0), "cycles": [(1100, 4.0), (9000, 5.0), (9500, 1.0)]}
    assert leg_difference(L0, L2) == {"same": False, "hours_diff": 0, "cycles_diff": 1, "first_epoch": 9500}, "an extra cycle is a difference, at its epoch"
    L3 = {"hours": i_hr(1.0, 2.0, 3.0), "cycles": [(1100, 4.0), (9000, 5.0 + 1e-9)]}
    assert leg_difference(L0, L3)["same"] is True and legs_equal(L0, L3), "inside the tolerance"
    L5 = {"hours": i_hr(1.0, 2.0, 3.0), "cycles": [(1100, 4.0), (9000, 5.0 + 1.5e-6)]}
    assert leg_difference(L0, L5)["same"] is False and leg_difference(L0, L5, tol=2e-6)["same"] is True, "the default tolerance is 1e-6"
    assert leg_difference(L0, L1, tol=0.5)["same"] is True and leg_difference(L0, L1, tol=0.49)["same"] is False, "a difference of exactly the tolerance is no difference"
    L4 = {"hours": i_hr(1.0, 2.0, 3.0), "cycles": [(1100, 4.0), (9001, 5.0)]}
    assert leg_difference(L0, L4) == {"same": False, "hours_diff": 0, "cycles_diff": 1, "first_epoch": 9000}, "a cycle at another epoch"
    assert all(leg_difference(x, y)["same"] == legs_equal(x, y) for x in (L0, L1, L2, L3, L4) for y in (L0, L1, L2, L3, L4)), "the detailed form agrees with the yes/no form"
    i_cap = copy.deepcopy(L1)
    sell_only = isolation_verdict({"base": L0, "cap": i_cap, "cap_sell": copy.deepcopy(L1), "cap_buy": copy.deepcopy(L0)})
    assert sell_only["reproduces"] == ["cap_sell"] and sell_only["verdict"] == "THE SELL SIDE ALONE reproduces the cap run" and sell_only["missing"] == [], sell_only
    assert isolation_verdict({"base": L0, "cap": i_cap, "cap_sell": copy.deepcopy(L0), "cap_buy": copy.deepcopy(L1)})["verdict"] == "THE BUY SIDE ALONE reproduces the cap run"
    assert isolation_verdict({"base": L0, "cap": i_cap, "cap_sell": copy.deepcopy(L1), "cap_buy": copy.deepcopy(L1)})["reproduces"] == ["cap_sell", "cap_buy"]
    assert isolation_verdict({"base": L0, "cap": i_cap, "cap_sell": copy.deepcopy(L0), "cap_buy": copy.deepcopy(L2)})["verdict"].startswith("NEITHER side alone")
    assert isolation_verdict({"base": L0, "cap": copy.deepcopy(L0), "cap_sell": copy.deepcopy(L0), "cap_buy": copy.deepcopy(L0)})["verdict"].startswith("THE CAP RUN IS A COPY OF THE BASE")
    i_inc = isolation_verdict({"base": L0, "cap": i_cap, "cap_sell": copy.deepcopy(L1), "cap_buy": None})
    assert i_inc["verdict"] == "INCOMPLETE: not run yet: cap_buy" and i_inc["missing"] == ["cap_buy"] and any(x.startswith("  cap_buy   not run yet") for x in i_inc["lines"]), i_inc
    assert isolation_verdict({"base": None, "cap": i_cap, "cap_sell": i_cap, "cap_buy": i_cap})["verdict"] == "INCOMPLETE: not run yet: base"

    class IsoDocs:
        def __init__(self, base_leg, arms):
            self.bl, self.arms = base_leg, arms

        def base(self, cell):
            return {"leg": self.bl, "name": "base"}, 1000, 40000

        def _arm(self, cell, arm):
            return None if arm not in self.arms else ({"leg": self.arms[arm], "name": arm, "config_patch": {"z": 1, "p": arm}}, 1000, 40000)

        def metric(self, doc, a, b):
            i_calls.append(("metric", doc["name"], a, b))
            return {"income": 100.0 + len(doc["name"]), "floor": 7.0, "yearly": 0.5}
    i_calls = []
    i_rep = isolating_report("GBPNZD", docs=IsoDocs(L0, {"cap": L1, "cap_sell": L1, "cap_buy": L0}), adjust=lambda doc, a, b: (i_calls.append(("adjust", doc["name"], a, b)), doc["leg"])[1])
    assert sorted(c[:2] for c in i_calls) == sorted([("adjust", n) for n in ("base", "cap", "cap_sell", "cap_buy")] + [("metric", n) for n in ("base", "cap", "cap_sell", "cap_buy")]), i_calls
    assert all(c[2:] == (1000, 40000) for c in i_calls), "the injected adjust and the metric get the window of the base: %r" % (i_calls,)
    assert "  cap       against the base: DIFFERENT (2 hour row(s), 0 cycle(s), first at 1970-01-01 01:16 UTC)" in i_rep, "the cap line has no comparison with itself"
    txt_i = "\n".join(i_rep)
    assert i_rep[-1] == "VERDICT: THE SELL SIDE ALONE reproduces the cap run" and i_rep[0].startswith("ISOLATING ARMS GBPNZD (T-592 item 2): window 1970-01-01 00:16..1970-01-01 11:06 UTC"), i_rep[0]
    assert 'cap_sell  patch {"p": "cap_sell", "z": 1}' in txt_i and "cap_sell  against the base: DIFFERENT (2 hour row(s), 0 cycle(s), first at 1970-01-01 01:16 UTC); against the cap run: IDENTICAL" in txt_i, txt_i
    assert "cap_buy   against the base: IDENTICAL; against the cap run: DIFFERENT" in txt_i and "base      income 104.0, floor 7.0, yearly ratio 0.5" in txt_i and "cap_sell  income 108.0" in txt_i, txt_i
    assert isolating_report("GBPNZD", docs=IsoDocs(L0, {}), adjust=lambda doc, a, b: doc["leg"])[-1] == "VERDICT: INCOMPLETE: not run yet: cap, cap_sell, cap_buy"
    assert build_parser().parse_args(["--isolate-check", "GBPNZD"]).isolate_check == "GBPNZD" and build_parser().parse_args(["--run-foreign", "--arm", "cap_sell"]).arm == "cap_sell" and build_parser().parse_args(["--one", "GBPNZD", "--arm", "cap_buy"]).arm == "cap_buy"
    # the parser: the flags exist and --write is optional with a default path
    ap = build_parser()
    ns = ap.parse_args(["--report", "--write"])
    assert ns.report and ns.write == OUT_TXT and ap.parse_args(["--report"]).write is None and ap.parse_args(["--mini-check", "AUDCAD:early", "EURUSD:early"]).mini_check == ["AUDCAD:early", "EURUSD:early"]
    assert ap.parse_args(["--run-foreign", "--legs", "EURCAD,NZDUSD", "--arm", "noop", "--also-nonbinding"]).arm == "noop" and ap.parse_args(["--one", "NZDUSD"]).one == "NZDUSD"
    assert ap.parse_args(["--report"]).base == "noop" and ap.parse_args(["--report", "--base", "saved"]).base == "saved", "the judged base is the fresh noop arm unless asked otherwise"
    # the printed row of a cell, by hand with distinct numbers so that no two columns can swap: base | lever | change | ceiling, status, t514, base kind | flags
    rec_t = {"cell": {"id": "T:early", "kind": "clean", "window": ["2010-05-20", "2014-12-01"]}, "base": {"income": 3300.0, "years": 3.0, "floor": 1000.0, "yearly": 0.5, "trades": 10},
             "cap": {"income": 2400.0, "years": 3.0, "floor": 900.0, "yearly": 0.6, "trades": 9}, "d": {"d_inc": -0.2727, "d_floor": -0.1, "d_ratio": 0.2}, "ceil_base": {"n": 2}, "ceil_cap": {"n": 0},
             "status": WON, "t514": "win", "flags": ["f1", "f2"]}
    cols_t = [x.split() for x in row_text(rec_t).split("|")]
    assert cols_t[1] == ["1100", "1000", "0.500", "10"] and cols_t[2] == ["800", "900", "0.600", "9"] and cols_t[3] == ["-27.3%", "-10.0%", "+20.0%"], cols_t
    assert cols_t[4] == ["2/0", WON, "win", "saved"] and " ".join(cols_t[5]) == "f1; f2" and cols_t[0][:3] == ["T:early", "clean", "2010-05-20..2014-12-01"], cols_t
    assert row_text(dict(rec_t, base=None, cap=None, d=None, ceil_base=None, ceil_cap=None, t514=None, flags=[], base_kind="noop")).split("|")[1:3] == [" " + "-".rjust(9) + " " + "-".rjust(8) + " " + "-".rjust(7) + " " + "-".rjust(6) + " ", " " + "-".rjust(9) + " " + "-".rjust(8) + " " + "-".rjust(7) + " " + "-".rjust(6) + " "], "a missing document prints dashes"
    # ---- the readings, the decomposition and the events, by hand (the independent reader, 12.10) ----
    def mk(kind, cid, b_inc, b_fl, b_ratio, c_inc, c_fl, c_ratio, n_ceil, identical, t514, years=1.0):
        base = {"income": b_inc, "years": years, "floor": b_fl, "yearly": b_ratio, "trades": 10}
        cap = {"income": c_inc, "years": years, "floor": c_fl, "yearly": c_ratio, "trades": 9}
        rec_ = {"cell": {"kind": kind, "id": cid, "window": ("2020-01-01", "2021-01-01")}, "base": base, "cap": cap, "noop": None, "ceil_base": {"n": n_ceil}, "ceil_cap": {"n": 0}, "identical": identical, "t514": t514, "flags": [], "saved": None, "base_kind": "saved"}
        rec_["status"] = judge(rec_)
        rec_["d"] = changes(rec_)
        return rec_
    rA = mk("clean", "A:early", 100.0, 50.0, 2.0, 90.0, 40.0, 2.25, 2, False, "win")
    rB = mk("clean", "B:early", 200.0, 100.0, 2.0, 150.0, 100.0, 1.5, 6, False, "loss")
    rD = mk("clean", "D:mid", 80.0, 40.0, 2.0, 80.0, 40.0, 2.0, 1, True, "tie")
    rC = mk("foreign", "C:foreign", 10.0, 10.0, 1.0, 11.0, 9.0, 1.1, 0, False, "win")
    assert [rA["status"], rB["status"], rD["status"], rC["status"]] == [WON, LOST, NONBINDING, NONBINDING]
    assert judge(rC, bind_if_differs=True) == WON and judge(rD, identity_clause=False) == LOST and judge(rD, bind_if_differs=True) == NONBINDING and judge(rA, identity_clause=False) == WON
    assert judge(dict(rC, identical=None), bind_if_differs=True) == NONBINDING and judge(dict(rC, cap=None), bind_if_differs=True) == NONBINDING and judge(dict(rC, identical=True), bind_if_differs=True) == NONBINDING
    rc1 = reading_counts([rA, rB, rD, rC], dict())
    assert rc1["clean"][WON] == 1 and rc1["clean"][LOST] == 1 and rc1["clean"][NONBINDING] == 1 and rc1["foreign"][NONBINDING] == 1 and rc1["all"][WON] == 1 and rc1["all"][NONBINDING] == 2, rc1
    rc4 = reading_counts([rA, rB, rD, rC], dict(bind_if_differs=True, identity_clause=False))
    assert (rc4["clean"][WON], rc4["clean"][LOST], rc4["clean"][NONBINDING]) == (1, 2, 0) and (rc4["foreign"][WON], rc4["foreign"][NONBINDING]) == (1, 0) and rc4["all"][WON] == 2 and rc4["all"][LOST] == 2, rc4
    rc5 = reading_counts([dict(rA, t514="tie"), rB], dict(), True)
    assert rc5["clean"]["tie"] == 1 and rc5["clean"][WON] == 0 and rc5["clean"][LOST] == 1, rc5
    rtxt = "\n".join(readings_text([rA, rB, rD, rC]))
    assert "  R1  clean 1/1/1  foreign 0/0/1  together 1/1/2" in rtxt and "  R2  clean 1/1/1  foreign 1/0/0  together 2/1/1" in rtxt and "  R3  clean 1/2/0  foreign 0/0/1  together 1/2/1" in rtxt and "  R4  clean 1/2/0  foreign 1/0/0  together 2/2/0" in rtxt, rtxt
    assert "  R5  clean 1/1/1+0" in rtxt and "(a) MISS (b) MISS (c) MISS" in rtxt and rtxt.count("(a) ") == 5, rtxt
    big = [mk("clean", "E%d:early" % k, 100.0, 50.0, 2.0, 90.0, 40.0, 2.25, 1, False, "win") for k in range(4)] + [mk("foreign", "F%d:foreign" % k, 100.0, 50.0, 2.0, 90.0, 40.0, 2.25, 1, False, "win") for k in range(4)]
    assert "(a) HIT  (b) HIT  (c) MISS" in "\n".join(readings_text(big)), "\n".join(readings_text(big))
    dtxt = decomposition_text([rA, rB, rD, rC])
    assert dtxt[1].startswith("DECOMPOSITION (which half moved): the cap run differs from the base in 3 cells; the floor of the lever is lower in 2 of them (from -20.0% to +0.0%), the yearly ratio is higher in 2 of them; income of the lever is lower in 2 and higher in 0 of the 2 binding cells"), dtxt
    assert dtxt[2] == "EVENTS: the binding cells hold 8 cycles at the ceiling, 6 of them (75%) in B:early; the change of the yearly ratio over the binding cells with a positive base ratio is -6.2% unweighted (median) and -15.6% weighted by the number of ceiling cycles."   # by hand: (2 x +12.5 + 6 x -25) / 8 = -15.625; the median of +12.5 and -25 is -6.25, dtxt[2]
    assert decomposition_text([rD]) == [] and decomposition_text([]) == []
    full = render([rA, rB, rD, rC], now="now")
    assert "READINGS THAT CHANGE A VERDICT" in full and "DECOMPOSITION (which half moved)" in full and "C:foreign (non-binding, cap run different)" in full and "DEBT T-592" in full and "7 NEVER SEEN BY THE TOURNAMENT" in full
    assert render([rA, rB, rD], now="now").count("non-binding, cap run different") == 0
    assert "t514 verdict over the BINDING cells only" in full and "win 1, loss 1, tie 0 of 2;" in full, full
    print("t588_cap_replication self-test: OK")
    return 0


# ------------------------------------------------------------------ command line

def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--cells", action="store_true", help="the 12 cells: documents, ceiling cycles, data, what is left to run")
    ap.add_argument("--mini-check", nargs="*", default=None, metavar="CELL", help="judge the mini-run of cells (AUDCAD:early, NZDUSD:foreign ...); no cell = every cell that has a cap document")
    ap.add_argument("--control13", action="store_true", help="known-answer control on the 13 original early/mid cap cells (saved documents, minutes of CPU, no engine)")
    ap.add_argument("--prepare-foreign", action="store_true", help="rebuild the mixed caches of the foreign legs from hard links (no feed)")
    ap.add_argument("--run-foreign", action="store_true", help="HEAVY: the foreign engine runs, each in its own child process")
    ap.add_argument("--one", metavar="LEG", help="the worker of --run-foreign: one foreign run in this process (needs the E4 environment)")
    ap.add_argument("--legs", default="", help="comma-separated foreign legs (default: all six; non-binding ones are skipped for the cap arm)")
    ap.add_argument("--arm", choices=("cap", "noop") + tuple(ISOLATING_ARMS), default="cap", help="noop = the route check: the patch path with no change of behaviour must reproduce the base arm; cap_sell / cap_buy = only one side of the cap patch (T-592 item 2)")
    ap.add_argument("--isolate-check", metavar="LEG", help="T-592 item 2: the cap run and the two one-sided arms of a foreign leg against the base and each other (needs their documents)")
    ap.add_argument("--screen-below", type=int, default=0, metavar="K", help="--run-foreign: skip a leg only when it has no cycle at C-K knees (default 0 = at the champion's ceiling C as registered in T-588; the repeat uses 1, T-592)")
    ap.add_argument("--also-nonbinding", action="store_true", help="run the cap arm of legs with no cycle at the ceiling too (validates that the arm is a copy of the base)")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--no-wait-heavy", action="store_true", help="do not wait for the heavy gate (scripts/heavy_gate.py) before a start")
    ap.add_argument("--base", choices=("noop", "saved"), default="noop", help="--report: the base of the clean cells, the fresh noop arm of the current engine (default, note_1011e) or the saved documents of 02-03.10")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--write", nargs="?", const=OUT_TXT, default=None, metavar="PATH", help="write the report (default docs/reports/T588_cap_replication.txt)")
    return ap


def _legs_of(a) -> list:
    legs = [x.strip().upper() for x in a.legs.split(",") if x.strip()] or list(FOREIGN_LEGS)
    for x in legs:
        if x not in FOREIGN_LEGS:
            raise SystemExit("[T-588] %s is not a foreign-tape leg (the legs are %s)" % (x, ", ".join(FOREIGN_LEGS)))
    return legs


def _binding_legs(legs: list, docs) -> list:
    out = []
    for leg in legs:
        cell = {"id": "%s:foreign" % leg, "kind": "foreign", "sym": leg, "era": "foreign", "window": tuple(FOREIGN_WINDOW)}
        got = docs.base(cell)
        if got is not None and ceiling_cycles(got[0], got[1], got[2], docs.cap_level(cell))["n"] > 0:
            out.append(leg)
    return out


def main(argv=None) -> int:
    ap = build_parser()
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:                                          # noqa: BLE001 - a stream without reconfigure keeps its encoding
            pass
    if a.self_test:
        return self_test()
    if a.cells:
        docs = DiskDocs()
        bad = e4_consistency()
        rows = [plan_row(c, docs) for c in cells()]
        print(render_plan(rows))
        print("E4 constants (cards, run window, legs) %s" % ("agree with scripts/e4_leg_pipeline.py" if not bad else "DIFFER: " + "; ".join(bad)))
        return 0
    if a.mini_check is not None:
        docs = DiskDocs()
        targets = parse_cell_ids(a.mini_check) if a.mini_check else [c for c in cells() if docs.cap(c) is not None]
        if not targets:
            print("[T-588] no cell has a cap document yet")
            return 0
        worst, drifted = 0, False
        for c in targets:
            res = mini_check(c, docs)
            print("\n".join(res["lines"]))
            worst = max(worst, 0 if res["ok"] in (True, None) else 1)
            drifted = drifted or res.get("drift")
        if drifted:
            print("\n[T-588] DRIFT: at least one base document differs from its cap run before the lever acts (see the DRIFT lines): the pair is not strictly paired; a fresh base of the same engine is the cure")
        return worst
    if a.isolate_check:
        leg = a.isolate_check.upper()
        if leg not in FOREIGN_LEGS:
            raise SystemExit("[T-588] %s is not a foreign-tape leg" % leg)
        print("\n".join(isolating_report(leg)))
        return 0
    if a.control13:
        res = control13()
        return 0 if res["ok"] else 1
    if a.prepare_foreign:
        legs = _legs_of(a)
        if not a.also_nonbinding:
            legs = _binding_legs(legs, DiskDocs())
        return prepare_foreign(legs)
    if a.run_foreign:
        legs = _legs_of(a)
        return run_foreign(legs, arm=a.arm, also_nonbinding=a.also_nonbinding, screen_below=a.screen_below, workers=max(1, a.workers), wait_heavy=not a.no_wait_heavy)
    if a.one:
        leg = a.one.upper()
        if leg not in FOREIGN_LEGS:
            raise SystemExit("[T-588] %s is not a foreign-tape leg" % leg)
        return one_foreign(leg, a.arm)
    if a.report:
        txt = render(build_records(prefer_noop=(a.base == "noop")))
        if a.write:
            with io.open(a.write, "w", encoding="utf-8") as f:
                f.write(txt)
        print(txt)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
