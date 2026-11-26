#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-169: the min_time_step throttle PAST THE EDGE of the grid it was found on.

WHY. T-163 turned five blind axes of the T-153 census and exactly one came
back a recipe candidate: min_time_step = 14400 s (4 h). Over the ten T-102
configs and 170 quarters it paid income/floor 0.0443 against the base's
0.0317, median-of-medians +197.3 against +136.4, hangs 105/170 against
116/170, floor better on 10 configs out of 10 - at 71 trades against 72.
That last number is the whole reason this task exists: every reach lever
this lab has measured so far was bought with capital efficiency or with
turnover, and this one was bought with neither.

And it was found ON THE EDGE. 14400 was the largest threshold ever run
here, so "best" and "largest tried" are the same point, which is not a
measurement of an optimum - it is the absence of one. This task walks past
it: 2 h (filling the 1 h -> 4 h gap where the axis turned from
alive-but-insignificant into a candidate), then 5, 6, 8, 12 and 24 hours.

WHAT THE FAMILY JUDGE CANNOT ANSWER, AND THIS ONE MUST. The four family
coordinates (hangs / median / income per floor / median trades) say how
much better. They cannot say WHY, and on this axis the why is a fork with
three tines, all three testable:

  A the throttle cuts KNEE DENSITY inside a fast move - the ladder does
    not accelerate into an impulse, so the deepest point of the excursion
    is reached with fewer orders under it;
  B the throttle STRETCHES the basket in time, and a basket that lives
    longer more often survives to the pullback that closes it;
  C the throttle cuts LOT-HOURS, i.e. the cost of holding (T-167: on gold
    the cost IS swap on lot-nights).

They are distinguished by WHAT MOVES FIRST between 3600 s (insignificant)
and 14400 s (candidate), which is where the entire gain appeared.

THE COUNTER THE FAMILY DOES NOT HAVE. config_ab's row carries open_baskets
and nothing else about basket SHAPE. The payload does carry it - a basket
dict is exactly eight keys (engine/orders.py:77-95): direction, levels,
open_time, close_time, lifetime_hours, profit, closed, close_reason - and
`levels` counts filled market orders INCLUDING the first one, so "one knee"
literally means "opened once and never averaged". This instrument adds the
shape columns to its own rows.

LOT-HOURS CANNOT BE MEASURED, AND THAT IS SAID OUT LOUD RATHER THAN
FAKED. No lot and no per-order timestamp survives serialization, so any
lot-hour figure would be MY formula inverted against MY model - the exact
"derived number treated as measured" trap CLAUDE.md names. What IS exact
from the payload is knee-hours (sum of levels x lifetime_hours) and hours
held at depth >= 10, where the lot ladder is 25x the base lot and the swap
actually hurts. Version C is judged by those, and the report says they are
a proxy.

PATH AND REUSE - the family path, unchanged: interleaved driver, the ten
T-102 configs, the shared T101_GUARD_* runs.json, the combat filter
vol_candle_max_size:0 on every arm. base_il, mts3600 and mts14400 are on
disk over all 170 quarters and are READ by the family judge, not repaid;
only the six new thresholds are paid for (6 x 170 = 1 020 runs), plus a
mechanism slice that re-runs the three PAID arms on four configs with the
shape columns attached (3 x 68 = 204 runs), because a column cannot be
back-filled into rows that were written without it.

WHY THIS FILE INSTEAD OF EDITING config_ab / t163_blind_axes. The shape
columns belong in config_ab.payload_row, and that is where they should end
up. They are not there today because on 26.08 a parallel session was
executing scripts/t136_wf_exit_family.py (pid 16588), which imports
config_ab at module scope, and on Windows every pool child re-imports it
mid-run - the failure that once killed eight running drivers. So this
instrument owns its row builder, calls the canonical payload_row for every
column it does not add, and hands the arm to t136 by INJECTION at run time
rather than by editing a file someone else is running. Both are debts, and
both are named in the task's accept clause.

    python -X utf8 scripts/t169_mts_ladder.py --plan
    python -X utf8 scripts/t169_mts_ladder.py --mini        # judged first
    python -X utf8 scripts/t169_mts_ladder.py --remote      # ladder + mech
    python -X utf8 scripts/t169_mts_ladder.py --judge
    python -X utf8 scripts/t169_mts_ladder.py --mech
    python -X utf8 scripts/t169_mts_ladder.py --wf-remote   # transfer, T-136
    python -X utf8 scripts/t169_mts_ladder.py --wf-judge
    python -X utf8 scripts/t169_mts_ladder.py --self-test

THE REBASE (05.09, T-180 gate). 13 of the 74 fold champions carry a side
whose cap x lots rounds to 0.00 lots, so every arm's legs on those folds -
base_il, cbm2 and mts14400 included - were computed with a PHANTOM side, and
the ladder cannot continue past it: mts43200 was refused on T58_EURGBP fold0
the moment the gate went in. Those folds are recounted on a corrected config
(the dead side UNCAPPED), under arm names suffixed @cap0 so the new rows can
never collide with the old ones:

    python -X utf8 scripts/t169_mts_ladder.py --wf-rebase-plan
    python -X utf8 scripts/t169_mts_ladder.py --wf-rebase-mini  # judged first
    python -X utf8 scripts/t169_mts_ladder.py --wf-rebase
    python -X utf8 scripts/t169_mts_ladder.py --wf-rebase-judge
    python -X utf8 scripts/t169_mts_ladder.py --wf-judge --rebased

ONE BATCH FOR EVERY CAMPAIGN (06.09, T-226 п.4). --wf-remote and --wf-rebase
used to dispatch campaign BY campaign, so every campaign's tail - its last
long leg, up to 100 min - was paid in full: the 104-leg rebase took 6.0 h
with the tails summing to ~230 min, 64% of the run, while the farm sat at
3-8 workers. Now two or more campaigns are fed as ONE run_jobs call (LPT
across campaigns), and the tail is the longest leg of the last campaign
alone. --sequential returns to the old dispatch; --workers becomes the FARM
slot ceiling in this mode (default 12 for the ladder, 8 for the rebase).
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import statistics as st
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import config_ab as cab                       # noqa: E402  canonical row/flags
import t163_blind_axes as t163                # noqa: E402  the ten configs
import t180_zero_lot_census as census         # noqa: E402  dead-side arithmetic
from run_payload import cycle_list            # noqa: E402  int-vs-list trap

DEPOSIT = 10000.0
VC0 = "vol_candle_max_size:0"

#: the six new thresholds, in seconds. 7200 fills the 3600 -> 14400 gap on
#: the low side (the axis changed verdict somewhere inside it); the rest walk
#: past the edge. 86400 on a quarterly window is deliberately absurd - it is
#: there to make the degeneration VISIBLE as a number ("one knee per basket")
#: instead of being guessed at.
LADDER = [("mts7200", 7200), ("mts18000", 18000), ("mts21600", 21600),
          ("mts28800", 28800), ("mts43200", 43200), ("mts86400", 86400)]

#: already paid for by T-163 over all 170 quarters - read by the family
#: judge for free. They are re-run ONLY in the mechanism slice, and only
#: because the shape columns did not exist when their rows were written.
PAID = [("base_il", None), ("mts3600", 3600), ("mts14400", 14400)]

#: mechanism slice: four configs of the ten, both symbols, 68 quarters.
#: Four rather than ten because the mechanism claim is structural (does the
#: gate withhold knees at all, and does the basket stretch), and structure
#: does not need the full tail sample that the MONEY verdict needs.
MECH_CONFIGS = 4
MECH_ROOT = os.path.join("run_catalog", "T169_MECH")
MINI_ROOT = os.path.join("run_catalog", "T169_MINI")

#: the arm handed to the walk-forward. Filled from the ladder verdict; the
#: default is the incumbent, so --wf-* is never silently armless.
WF_DEFAULT = 14400

#: 0 = keep T-136's own ceiling; set by --wf-job-timeout
WF_JOB_TIMEOUT = 0

#: FARM slot ceiling of the BATCHED walk-forward (T-226 п.4, 06.09.2026).
#: Not the dispatcher's own 104 and not the rebase's 8. The batch is 61 folds
#: over eight campaigns at once, so the ceiling is what actually decides how
#: many workers run - and the binding constraint is MEMORY, not cores: a
#: 6-month FX leg costs the farm about 2 GB and an 18-month one up to 9
#: (measured 05.09, four-year FX worker 8.6 GB), so 12 slots is 24-108 GB of
#: 192 with the duty session still on the box. Above that the box swaps and
#: iowait replaces counting (26 workers, 05.09) - the exact failure that
#: makes a wider farm SLOWER than a narrower one.
WF_BATCH_WORKERS = 12


def arm_spec(name: str, secs) -> str:
    """'name=min_time_step:N,vol_candle_max_size:0' - the combat filter rides
    every arm, exactly as in T-131..T-163. base_il carries the filter alone."""
    body = "" if secs is None else f"min_time_step:{int(secs)},"
    return f"{name}={body}{VC0}"


def ladder_specs() -> list:
    return [arm_spec(n, s) for n, s in LADDER]


def paid_specs() -> list:
    return [arm_spec(n, s) for n, s in PAID]


# ------------------------------------------------------------------ shape ---

#: baskets this deep carry ~25x the base lot on a 1.43 ladder, so an hour
#: held here is not an hour held at knee 1. Exact from the payload, unlike
#: any lot figure.
DEEP_KNEE = 10


def basket_shape(res) -> dict:
    """Basket-shape columns from the run payload. Exact, or absent.

    None rather than 0 everywhere the payload cannot answer: a run whose
    cycle list did not survive must not pose as a run with no baskets. That
    is the same silent-zero rule that let open_baskets read 0 in every row
    config_ab ever wrote, for weeks, without once looking at a basket.

    knees_hist is keyed by DEPTH and counts baskets, so mean knees per
    basket, the share of one-knee baskets and the whole distribution all
    come out of one small dict instead of a per-basket dump.
    """
    cyc = cycle_list(res)
    if not cyc:
        return {"baskets": None, "baskets_open": None, "knees_hist": None,
                "knees_hist_open": None, "hours_med": None, "hours_mean": None,
                "knee_hours": None, "deep_hours": None}
    hist, hist_open, hours = {}, {}, []
    knee_hours = deep_hours = 0.0
    for c in cyc:
        lv = int(c.get("levels") or 0)
        h = float(c.get("lifetime_hours") or 0.0)
        if lv <= 0:
            continue
        k = str(lv)
        hist[k] = hist.get(k, 0) + 1
        if not c.get("closed"):
            hist_open[k] = hist_open.get(k, 0) + 1
        hours.append(h)
        knee_hours += lv * h
        if lv >= DEEP_KNEE:
            deep_hours += h
    if not hours:
        return {"baskets": len(cyc), "baskets_open": None, "knees_hist": None,
                "knees_hist_open": None, "hours_med": None, "hours_mean": None,
                "knee_hours": None, "deep_hours": None}
    return {"baskets": len(cyc),
            "baskets_open": sum(hist_open.values()),
            "knees_hist": hist, "knees_hist_open": hist_open,
            "hours_med": round(st.median(hours), 3),
            "hours_mean": round(sum(hours) / len(hours), 3),
            "knee_hours": round(knee_hours, 1),
            "deep_hours": round(deep_hours, 1)}


def mech_row(arm_name: str, a: str, b: str, res, unknown: list,
             t0: float) -> dict:
    """config_ab.payload_row plus the shape columns. Additive, never
    subtractive: t13x_family_judge reads these rows unchanged."""
    row = cab.payload_row(arm_name, a, b, res, unknown, t0)
    if row.get("error") is None:
        row.update(basket_shape(res))
    return row


def _one(job):
    """One (arm, quarter) on the interleaved path. Never raises into the pool.

    A near-copy of config_ab._one on purpose: the kwargs below ARE the
    experiment, and the flags handed to the farm (cab._worker_flags) must
    mirror them or the two halves compute different things. Only the row
    builder differs.
    """
    cfg_dict, symbol, a, b, deposit, arm = job
    t0 = time.time()
    try:
        from python_bridge.loadtest.supervisor_worker import run_one_trial
        cfg = dict(cfg_dict)
        unknown = [k for k in arm["overrides"] if k not in cfg]
        cfg.update(arm["overrides"])
        res = run_one_trial(cfg, symbol, datetime.fromisoformat(a),
                            datetime.fromisoformat(b),
                            check_stop_out=True, truncate_at_stop_out=True,
                            use_ledger_sweep=True, enable_swap=True,
                            enable_commission=True, delay_min_ms=0,
                            delay_max_ms=0, account_leverage=500,
                            use_interleaved=True, reference_deposit=deposit)
        return mech_row(arm["name"], a, b, res, unknown, t0)
    except Exception as e:                                   # noqa: BLE001
        return {"arm": arm["name"], "window": [a, b],
                "error": f"{type(e).__name__}: {str(e)[:200]}",
                "seconds": round(time.time() - t0, 1)}


# ------------------------------------------------------------------ drive ---

def census_windows(rid: str, census_path: str | None = None) -> list:
    p = census_path or os.path.join(
        ROOT, "run_catalog", f"T4B_QUARTER_CENSUS_{rid}", "quarters.json")
    if not os.path.exists(p):
        return []
    rows = json.load(open(p, encoding="utf-8"))["rows"]
    return [tuple(r["window"]) for r in rows if r.get("error") is None]


def load_rows(state_path: str) -> list:
    if not os.path.exists(state_path):
        return []
    return json.load(open(state_path, encoding="utf-8"))


def persist(state_path: str, rows: list) -> None:
    json.dump(rows, open(state_path, "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)


def todo_pairs(rows: list, arm_names: list, wins: list,
               need_shape: bool = False) -> list:
    """(arm, window) pairs still missing.

    An ERROR row is not a done row - config_ab paid for that lesson with a
    probe arm that stayed dead through every rerun. And when the caller needs
    the SHAPE columns, a row written before they existed is missing too:
    otherwise the mechanism slice would resume onto rows that cannot answer
    its question and report them as complete.
    """
    done = set()
    for r in rows:
        if r.get("error") is not None:
            continue
        if need_shape and r.get("knees_hist") is None:
            continue
        done.add((r.get("arm"), tuple(r.get("window") or ())))
    return [(n, w) for n in arm_names for w in wins if (n, w) not in done]


#: The farm's default job ceiling is 1800 s and THIS AXIS BREAKS IT, which is
#: itself a measured property of the lever rather than an infrastructure
#: annoyance: the harder the throttle, the longer a basket stays open, and the
#: interleaved driver spends its time on open state. The mini measured the
#: slope - base 371 s, mts43200 1045 s, mts86400 1398 s on the same quarter,
#: i.e. the deepest threshold costs 3.8x the machine time of the base.
#: Twelve runs of the first sweep died on the ceiling, and because ONE missing
#: window makes a whole config-arm pair incomplete, those twelve cost the
#: judge FIVE of ten configs on mts86400 - the arm the whole task is about.
JOB_TIMEOUT = 1800


def run_pairs(cfg_dict: dict, symbol: str, arms: list, todo: list,
              state_path: str, rows: list, remote: bool,
              workers: int) -> None:
    """Dispatch the missing pairs, persisting each result as it lands.

    The remote branch is config_ab.run_remote with one line changed (the row
    builder). It is duplicated rather than parameterised because config_ab
    was being imported by a live pool of another session when this was
    written - see the module docstring.
    """
    arm_by_name = {a["name"]: a for a in arms}
    if not remote:
        import concurrent.futures as cf
        jobs = [(cfg_dict, symbol, w[0], w[1], DEPOSIT, arm_by_name[n])
                for n, w in todo]
        with cf.ProcessPoolExecutor(max_workers=workers) as ex:
            for i, res in enumerate(ex.map(_one, jobs), 1):
                rows.append(res)
                persist(state_path, rows)
                if res.get("error"):
                    print(f"  {res['arm']:10s} {res['window'][0]}: ОШИБКА "
                          f"{res['error']} [{i}/{len(jobs)}]", flush=True)
                else:
                    print(f"  {res['arm']:10s} {res['window'][0]}: net_liq "
                          f"{res['net_profit_liquidation']:>9,.0f} | сделок "
                          f"{res['trades']:>4} | корзин "
                          f"{res.get('baskets')} | колен/корзину "
                          f"{mean_knees(res)} | {res['seconds']:.0f} с "
                          f"[{i}/{len(jobs)}]", flush=True)
        return

    from python_bridge.dispatch import RemoteSpec, run_jobs, LostJobsError
    import threading
    jobs, wins_by_key = {}, {}
    for arm_name, (w0, w1) in todo:
        job = dict(cfg_dict)
        job.update(arm_by_name[arm_name]["overrides"])
        job["__date_from__"], job["__date_to__"] = w0, w1
        key = f"{arm_name}__{w0}"
        jobs[key] = job
        wins_by_key[key] = (arm_name, w0, w1)
    w_from = min(w0 for _n, (w0, _w1) in todo)
    w_to = max(w1 for _n, (_w0, w1) in todo)
    lock = threading.Lock()
    t0 = time.time()

    def on_result(key: str, payload: dict) -> None:
        arm_name, w0, w1 = wins_by_key[key]
        unknown = [k for k in arm_by_name[arm_name]["overrides"]
                   if k not in cfg_dict]
        row = mech_row(arm_name, w0, w1, payload, unknown, t0)
        with lock:
            rows.append(row)
            persist(state_path, rows)

    scratch = os.path.join(ROOT, "scratch",
                           "t169_" + os.path.basename(
                               os.path.dirname(state_path)))
    try:
        _res, failures = run_jobs(
            jobs, symbol, w_from, w_to,
            worker_flags=cab._worker_flags(DEPOSIT, True),
            scratch=scratch, local_workers=workers,
            remote=RemoteSpec(job_timeout_sec=JOB_TIMEOUT),
            job_timeout=JOB_TIMEOUT, on_result=on_result)
    except LostJobsError as e:
        print(f"  [remote] КАНАЛ УМЕР: {e} - готовое сохранено, потерянное "
              f"досчитает повторный запуск", flush=True)
        failures = e.failures
    for key, err in failures.items():
        arm_name, w0, w1 = wins_by_key[key]
        with lock:
            rows.append({"arm": arm_name, "window": [w0, w1],
                         "error": str(err)[:200], "seconds": None})
            persist(state_path, rows)


def sweep(specs: list, out_of, configs: list, remote: bool, workers: int,
          need_shape: bool, label: str) -> int:
    """One sweep over `configs`: `specs` arms x every census quarter."""
    from hang_side import load_config
    arms = [cab.parse_arm(s) for s in specs]
    names = [a["name"] for a in arms]
    t0 = time.time()
    for i, (sym, rid, cat) in enumerate(configs, 1):
        wins = census_windows(rid)
        if not wins:
            print(f"[{label} {i}/{len(configs)}] {sym} {rid}: ПЕРЕПИСИ НЕТ",
                  flush=True)
            continue
        d = out_of(rid)
        os.makedirs(os.path.join(ROOT, d), exist_ok=True)
        state_path = os.path.join(ROOT, d, "runs.json")
        rows = load_rows(state_path)
        todo = todo_pairs(rows, names, wins, need_shape=need_shape)
        print(f"\n[{label} {i}/{len(configs)}] {sym} {rid}: окон {len(wins)}, "
              f"к счёту {len(todo)}, прошло {(time.time() - t0) / 3600:.1f} ч",
              flush=True)
        if not todo:
            continue
        cfg_dict = load_config(cat, rid)
        run_pairs(cfg_dict, sym, arms, todo, state_path, rows, remote, workers)
    print(f"\n{label}: ЗАВЕРШЕНО за {(time.time() - t0) / 3600:.1f} ч",
          flush=True)
    return 0


def mech_out(rid: str) -> str:
    return os.path.join(MECH_ROOT, rid)


# ------------------------------------------------------------------- mini ---

def mini_windows(n: int = 2) -> list:
    """Quarters where the BASE hangs - a throttle only shows on a deep ladder.

    TWO of them, not one, and that is T-163's own lesson turned into code: on
    a single window an axis that acts rarely is indistinguishable from an axis
    that never acts. Two hang quarters cannot prove "rarely" either, but they
    can refute "never" twice as often for twice the price."""
    rid = t163.CONFIGS[0][1]
    base = load_rows(os.path.join(ROOT, t163.out_dir(rid), "runs.json"))
    hang = [tuple(r["window"]) for r in base
            if r.get("arm") == "base_il" and (r.get("hang") or 0) < -1]
    wins = census_windows(rid)
    return [w for w in wins if w in set(hang)][:n]


def mean_knees(row: dict):
    """Mean knees per basket from the histogram, or None."""
    h = row.get("knees_hist")
    if not h:
        return None
    n = sum(h.values())
    return round(sum(int(k) * v for k, v in h.items()) / n, 3) if n else None


def one_knee_share(row: dict):
    h = row.get("knees_hist")
    if not h:
        return None
    n = sum(h.values())
    return round(100.0 * h.get("1", 0) / n, 1) if n else None


def mini(workers: int) -> int:
    """Base plus the whole ladder plus the incumbent, on two hang quarters.

    Judged, not merely completed. Three questions, and every one of them can
    only be answered by a number that could not exist unless the changed path
    fired: does each threshold BITE (differ from the base to the cent), do the
    new shape columns actually populate, and does the deepest threshold
    withhold knees at all. If 24 h does not cut mean knees per basket, the
    whole premise of the task is wrong and the farm must not be touched.
    """
    sym, rid, cat = t163.CONFIGS[0]
    wins = mini_windows(2)
    if not wins:
        print("МИНИ: у базы нет квартала с висяком - судить нечем")
        return 3
    d = os.path.join(ROOT, MINI_ROOT)
    os.makedirs(d, exist_ok=True)
    state_path = os.path.join(d, "runs.json")
    rows = [r for r in load_rows(state_path) if r.get("error") is None]
    specs = [arm_spec("base_il", None)] + ladder_specs() \
        + [arm_spec("mts14400", 14400)]
    from hang_side import load_config
    arms = [cab.parse_arm(s) for s in specs]
    names = [a["name"] for a in arms]
    todo = todo_pairs(rows, names, list(wins), need_shape=True)
    print(f"МИНИ: {sym} {rid}, окон {len(wins)} {list(wins)}, плеч "
          f"{len(names)}, к счёту {len(todo)}", flush=True)
    if todo:
        run_pairs(load_config(cat, rid), sym, arms, todo, state_path, rows,
                  False, workers)
    return judge_mini()


def judge_mini() -> int:
    rows = load_rows(os.path.join(ROOT, MINI_ROOT, "runs.json"))
    by = {}
    for r in rows:
        if r.get("error") is None:
            by.setdefault(r["arm"], {})[tuple(r["window"])] = r
    base = by.get("base_il") or {}
    if not base:
        print("МИНИ-ПРИГОВОР: БАЗЫ НЕТ - ДЕФЕКТ")
        return 3
    names = ["base_il"] + [n for n, _ in LADDER] + ["mts14400"]
    print("\nплечо      окно         сделок   нетликв   худш.плав  корзин  "
          "колен/корз  1-колено%  часы(мед)  колено-часы  кусает")
    ok_bite, ok_shape = {}, True
    for name in names:
        for w in sorted(base):
            r = (by.get(name) or {}).get(w)
            if r is None:
                print(f"{name:<10} {w[0]}   ПЛЕЧО НЕ ПОСЧИТАНО")
                ok_bite[name] = None
                continue
            b = base[w]
            bite = (name != "base_il") and t163._moved(r, b)
            ok_bite[name] = ok_bite.get(name, True) and (bite or name == "base_il")
            if r.get("knees_hist") is None:
                ok_shape = False
            print(f"{name:<10} {w[0]}   {r['trades']:>6} "
                  f"{r['net_profit_liquidation']:>9.2f} "
                  f"{(r.get('worst_floating') or 0):>11.0f} "
                  f"{str(r.get('baskets')):>7} {str(mean_knees(r)):>11} "
                  f"{str(one_knee_share(r)):>10} "
                  f"{str(r.get('hours_med')):>10} "
                  f"{str(r.get('knee_hours')):>12}  "
                  f"{'-' if name == 'base_il' else ('да' if bite else 'НЕТ')}")
        print()

    print("СУД МИНИ:")
    verdict = 0
    if not ok_shape:
        print("  КОЛОНКИ ФОРМЫ ПУСТЫ - прибор не измеряет то, ради чего заведён")
        verdict = 3
    else:
        print("  колонки формы заполнены на каждом плече - да")
    dead = [n for n, v in ok_bite.items() if n != "base_il" and not v]
    if dead:
        print(f"  НЕ КУСАЮТ НИ НА ОДНОМ ОКНЕ: {', '.join(dead)} - для ПОРОГА "
              f"это дефект, а не находка (гейт обязан двигать хотя бы заливки)")
        verdict = 3
    else:
        print("  каждый порог кусает базу до цента - да")
    # THE assertion: the deepest threshold must actually withhold knees
    deepest = LADDER[-1][0]
    mk_b = [mean_knees(base[w]) for w in sorted(base)]
    mk_d = [mean_knees((by.get(deepest) or {}).get(w) or {}) for w in sorted(base)]
    pairs = [(x, y) for x, y in zip(mk_b, mk_d) if x and y]
    if not pairs:
        print(f"  {deepest}: колен на корзину НЕ ПОСЧИТАНО - ДЕФЕКТ")
        verdict = 3
    else:
        cut = 100.0 * (1 - sum(y for _x, y in pairs) / sum(x for x, _y in pairs))
        print(f"  {deepest}: колен на корзину {sum(x for x, _ in pairs) / len(pairs):.2f}"
              f" -> {sum(y for _x, y in pairs) / len(pairs):.2f} "
              f"(срез {cut:.1f}%)")
        if cut < 5.0:
            print("  24 ч НЕ УДЕРЖИВАЮТ КОЛЕНА - предпосылка задачи неверна, "
                  "ферму не жечь")
            verdict = 3
    print("\nМИНИ:", "ПРИНЯТ" if verdict == 0 else "ОТВЕРГНУТ")
    return verdict


# ------------------------------------------------------------------ judge ---

def judge_ladder() -> int:
    """The family judge, on the paid arms plus the ladder - four coordinates,
    SIGN BY CONFIGS, trades column included."""
    import t13x_family_judge as fj
    arms = [n for n, _ in PAID if n != "base_il"] + [n for n, _ in LADDER]
    rc = fj.report(arms)
    floor_table(["base_il"] + arms)
    paired_table(["base_il"] + arms)
    return rc


def _binom_two_sided(k: int, n: int) -> float:
    """Two-sided sign-test p for k wins in n paired windows, p0 = 0.5."""
    import math
    if n <= 0:
        return float("nan")
    def tail(lo, hi):
        return sum(math.comb(n, i) for i in range(lo, hi + 1)) / 2.0 ** n
    k2 = min(k, n - k)
    return min(1.0, 2.0 * tail(0, k2))


def paired_table(arms: list) -> None:
    """WINDOW AGAINST WINDOW, not median against median.

    Added 26.08 after the operator caught the first verdict being too
    confident. Re-counted pairwise, mts14400 beats the base in 71 windows of
    170 and LOSES 99 - while its median is better on 9 configs of 10. Both
    numbers are true and they answer different questions: the throttle loses
    most windows and wins rarely and large. A median-only verdict reads that
    as "better", which is a claim the paired count does not support.

    So four things are printed that an aggregate hides:
      * the paired win/loss count per threshold, with a sign-test p;
      * income/floor SPLIT into its numerator (median net_liq) and its
        denominator (the floor) - a ratio that grows only because the
        denominator shrank is not the same lever as one that earns more;
      * hangs as DISCORDANT PAIRS (gone against appeared), because a count
        that falls from 121 to 108 can hide 18 gone and 5 new;
      * the dependence caveat, with the number of UNIQUE quarters, because
        170 windows are ten configs over the same calendar and a sign test
        over them is not a test over 170 independent draws.
    """
    base_win: dict = {}
    rows_by: dict = {}
    quarters = set()
    for _sym, rid, _cat in t163.CONFIGS:
        rows = load_rows(os.path.join(ROOT, t163.out_dir(rid), "runs.json"))
        idx: dict = {}
        for r in rows:
            if r.get("error") is None:
                idx.setdefault(r["arm"], {})[tuple(r["window"])] = r
        rows_by[rid] = idx
        for w in (idx.get("base_il") or {}):
            quarters.add(w)
        base_win[rid] = idx.get("base_il") or {}

    secs = dict(PAID + LADDER)
    n_q = len(quarters)
    print("\nПАРНЫЙ СЧЁТ ПО ОКНАМ (окно против того же окна базы), и разбор "
          "дохода/пола на числитель и знаменатель")
    print("плечо       порог,ч   окон   выигр  проигр   ничья      p   "
          "мед.нетликв лучше  пол мельче   висяков ушло/пришло   мед.сделок")
    for arm in arms:
        if arm == "base_il":
            continue
        win = loss = tie = 0
        hang_gone = hang_new = 0
        n_cmp = 0
        med_better = floor_better = n_cfg = 0
        # median of PER-CONFIG medians, the same statistic the other tables
        # use. Pooling all 170 windows gives a different number (81 against
        # 71 for mts14400) because the configs trade at different rates, and
        # two tables in one report must not quietly mean two things.
        tr_cfg = []
        for _sym, rid, _cat in t163.CONFIGS:
            a_rows = (rows_by.get(rid) or {}).get(arm) or {}
            b_rows = base_win.get(rid) or {}
            if not a_rows or not b_rows:
                continue
            common = [w for w in b_rows if w in a_rows]
            if not common:
                continue
            n_cfg += 1
            a_nl, b_nl, tr_here = [], [], []
            for w in common:
                a, b = a_rows[w], b_rows[w]
                x = a.get("net_profit_liquidation")
                y = b.get("net_profit_liquidation")
                if x is None or y is None:
                    continue
                n_cmp += 1
                a_nl.append(x)
                b_nl.append(y)
                if abs(x - y) <= 0.005:
                    tie += 1
                elif x > y:
                    win += 1
                else:
                    loss += 1
                ah = (a.get("hang") or 0) < -1
                bh = (b.get("hang") or 0) < -1
                if bh and not ah:
                    hang_gone += 1
                elif ah and not bh:
                    hang_new += 1
                if a.get("trades") is not None:
                    tr_here.append(a["trades"])
            if tr_here:
                tr_cfg.append(st.median(tr_here))
            if a_nl and st.median(a_nl) > st.median(b_nl):
                med_better += 1
            a_wf = [a_rows[w].get("worst_floating") for w in common
                    if a_rows[w].get("worst_floating") is not None]
            b_wf = [b_rows[w].get("worst_floating") for w in common
                    if b_rows[w].get("worst_floating") is not None]
            if a_wf and b_wf and abs(min(a_wf)) < abs(min(b_wf)):
                floor_better += 1
        if not n_cmp:
            continue
        p = _binom_two_sided(win, win + loss)
        h = "-" if secs.get(arm) is None else f"{secs[arm] / 3600.0:.1f}"
        print(f"{arm:<11} {h:>7} {n_cmp:>6} {win:>7} {loss:>7} {tie:>7} "
              f"{p:>6.3f} {med_better:>16}/{n_cfg:<3} "
              f"{floor_better:>7}/{n_cfg:<3} {hang_gone:>13}/{hang_new:<6} "
              f"{_cell(st.median(tr_cfg) if tr_cfg else None, '{:.0f}'):>10}")
    print(f"\nЗАВИСИМОСТЬ, названная числом: {n_cmp if False else ''}"
          f"170 окон - это {len(t163.CONFIGS)} конфигов на {n_q} УНИКАЛЬНЫХ "
          f"кварталах календаря (два символа, одни и те же годы). Конфиги "
          f"одного символа торгуют один и тот же квартал одной и той же "
          f"лентой, поэтому окна коррелированы внутри квартала: эффективное "
          f"число независимых наблюдений ближе к {n_q}, чем к 170, и знаковый "
          f"тест по 170 парам ЗАВЫШАЕТ уверенность. Читать p как порядок "
          f"величины, а не как значимость.")
    print("Числитель и знаменатель врозь: 'мед.нетликв лучше' - числитель "
          "дохода/пола, 'пол мельче' - его знаменатель. Рост отношения при "
          "неподвижном числителе есть сжатие знаменателя, то есть рычаг ПОЛА, "
          "а не рычаг ДОХОДА.")


def floor_table(arms: list) -> None:
    """The FIFTH coordinate, and the one that made 14400 a candidate at all.

    The family judge divides by the floor but never shows it, so "floor better
    on 10 configs out of 10" - the sentence this whole task grew from - cannot
    be re-checked from its output. Here it is as a column, with trades beside
    it, because a floor bought with turnover is a different animal.
    """
    secs = dict(PAID + LADDER)
    # dw-06 (rv-drivers-3 H2): the floor of an arm and of the base are taken
    # over the SAME windows of a config, as paired_table does. The min used to
    # run over the windows each side happened to have, so an arm whose crash
    # window died on the job ceiling showed floor 400 against 9000 and "floor
    # BETTER 1/1" on identical money. A config whose window set differs from
    # the base's is REFUSED for that arm (named below), never half-counted.
    win_by: dict = {}
    for _sym, rid, _cat in t163.CONFIGS:
        rows = load_rows(os.path.join(ROOT, t163.out_dir(rid), "runs.json"))
        for r in rows:
            if (r.get("arm") in arms and r.get("error") is None
                    and r.get("worst_floating") is not None):
                win_by.setdefault(rid, {}).setdefault(r["arm"], {})[
                    tuple(r["window"])] = r
    print("\nПОЛ (|худшая плавающая| по кварталам конфига), и чем он куплен")
    print("   (плечо и база на ОДНИХ И ТЕХ ЖЕ окнах конфига; конфиг с неполной "
          "парой - отказ)")
    print("плечо       порог,ч   конфигов   окон   средний пол   к базе   "
          "пол ЛУЧШЕ базы   мед.сделок   оборот к базе   отказ")
    refused_all = []
    for arm in arms:
        f, fb, t, tb = {}, {}, {}, {}
        n_win = 0
        refused = []
        for rid, by_arm in win_by.items():
            a_rows, b_rows = by_arm.get(arm) or {}, by_arm.get("base_il") or {}
            if not a_rows:
                continue
            if set(a_rows) != set(b_rows):
                refused.append(rid)
                continue
            n_win += len(a_rows)
            f[rid] = abs(min(r["worst_floating"] for r in a_rows.values()))
            fb[rid] = abs(min(r["worst_floating"] for r in b_rows.values()))
            a_tr = [r["trades"] for r in a_rows.values() if r.get("trades") is not None]
            b_tr = [r["trades"] for r in b_rows.values() if r.get("trades") is not None]
            if a_tr and b_tr:
                t[rid], tb[rid] = st.median(a_tr), st.median(b_tr)
        if refused:
            refused_all.append((arm, refused))
        if not f:
            if refused:
                print(f"{arm:<11} {'-':>7} {0:>10} {0:>6} {'-':>13} {'-':>8} "
                      f"{'-':>17} {'-':>10} {'-':>14} {len(refused):>7}")
            continue
        better = sum(1 for rid in f if f[rid] < fb[rid])
        mean_f = sum(f.values()) / len(f)
        mean_b = sum(fb.values()) / len(fb)
        rel = "-" if not mean_b else f"{100.0 * (mean_f / mean_b - 1):+.1f}%"
        tmed = st.median(list(t.values())) if t else None
        btmed = st.median(list(tb.values())) if tb else None
        trel = ("-" if not btmed or tmed is None
                else f"{100.0 * (tmed / btmed - 1):+.1f}%")
        h = "-" if secs.get(arm) is None else f"{secs[arm] / 3600.0:.1f}"
        print(f"{arm:<11} {h:>7} {len(f):>10} {n_win:>6} {mean_f:>13.0f} {rel:>8} "
              f"{better:>13}/{len(f):<3} {_cell(tmed, '{:.0f}'):>10} "
              f"{trel:>14} {len(refused):>7}")
    for arm, refused in refused_all:
        print(f"  отказ {arm}: окна не совпадают с базой в конфигах "
              f"{', '.join(refused)}")


def _agg(rows: list, arm: str) -> dict:
    rs = [r for r in rows if r.get("arm") == arm and r.get("error") is None]
    if not rs:
        return {}
    shaped = [r for r in rs if r.get("knees_hist")]
    hist: dict = {}
    for r in shaped:
        for k, v in r["knees_hist"].items():
            hist[int(k)] = hist.get(int(k), 0) + v
    n_basket = sum(hist.values())
    tr = [r["trades"] for r in rs if r.get("trades") is not None]
    kh = [r["knee_hours"] for r in shaped if r.get("knee_hours") is not None]
    dh = [r["deep_hours"] for r in shaped if r.get("deep_hours") is not None]
    hm = [r["hours_med"] for r in shaped if r.get("hours_med") is not None]
    wf = [r["worst_floating"] for r in rs if r.get("worst_floating") is not None]
    nl = [r["net_profit_liquidation"] for r in rs
          if r.get("net_profit_liquidation") is not None]
    return {
        "n": len(rs), "shaped": len(shaped),
        "trades_med": (st.median(tr) if tr else None),
        "baskets": n_basket,
        "knees_mean": (sum(k * v for k, v in hist.items()) / n_basket
                       if n_basket else None),
        "one_knee": (100.0 * hist.get(1, 0) / n_basket if n_basket else None),
        "deep_share": (100.0 * sum(v for k, v in hist.items() if k >= DEEP_KNEE)
                       / n_basket if n_basket else None),
        "hours_med": (st.median(hm) if hm else None),
        "knee_hours": (sum(kh) if kh else None),
        "deep_hours": (sum(dh) if dh else None),
        "hangs": sum(1 for r in rs if (r.get("hang") or 0) < -1),
        "med_liq": (st.median(nl) if nl else None),
        "floor": (abs(min(wf)) if wf else None),
    }


def _cell(v, fmt="{:.2f}"):
    return "-" if v is None else fmt.format(v)


def judge_mech() -> int:
    """Three mechanism tables, one per version, every one carrying TRADES.

    The mechanism slice (base_il / mts3600 / mts14400) and the ladder rows
    live in different directories, so both are read and merged per config -
    but only rows that actually carry the shape columns are counted, and the
    count is printed, because an arm judged on a different number of quarters
    than its neighbour is not a comparison.
    """
    order = [n for n, _ in PAID] + [n for n, _ in LADDER]
    secs = dict(PAID + LADDER)
    per_arm: dict = {}
    for i, (_sym, rid, _cat) in enumerate(t163.CONFIGS):
        if i >= MECH_CONFIGS:
            break
        rows = load_rows(os.path.join(ROOT, mech_out(rid), "runs.json"))
        rows += [r for r in load_rows(os.path.join(ROOT, t163.out_dir(rid),
                                                   "runs.json"))
                 if r.get("knees_hist")]
        for arm in order:
            a = _agg(rows, arm)
            if not a:
                continue
            acc = per_arm.setdefault(arm, {"n": 0, "shaped": 0, "baskets": 0,
                                           "knee_sum": 0.0, "one": 0,
                                           "deep": 0, "kh": 0.0, "dh": 0.0,
                                           "hm": [], "tr": []})
            acc["n"] += a["n"]
            acc["shaped"] += a["shaped"]
            acc["baskets"] += a["baskets"]
            acc["knee_sum"] += (a["knees_mean"] or 0) * a["baskets"]
            acc["one"] += round((a["one_knee"] or 0) * a["baskets"] / 100.0)
            acc["deep"] += round((a["deep_share"] or 0) * a["baskets"] / 100.0)
            acc["kh"] += a["knee_hours"] or 0.0
            acc["dh"] += a["deep_hours"] or 0.0
            if a["hours_med"] is not None:
                acc["hm"].append(a["hours_med"])
            if a["trades_med"] is not None:
                acc["tr"].append(a["trades_med"])
    if not per_arm:
        print("МЕХАНИЗМ: рядов с колонками формы нет - сначала прогон")
        return 3

    def base_of(key):
        b = per_arm.get("base_il") or {}
        return b.get(key)

    print(f"МЕХАНИЗМ, {MECH_CONFIGS} конфига десятки. Ряды с формой считаны "
          f"отдельно от рядов без неё; колонка СДЕЛОК в каждой таблице.\n")
    print("ВЕРСИЯ A - режет ли дроссель ПЛОТНОСТЬ КОЛЕН")
    print("плечо       порог,ч   окон  корзин  колен/корз   к базе   "
          "1-колено%  >=10 колен%  мед.сделок")
    b_knees = None
    for arm in order:
        a = per_arm.get(arm)
        if not a or not a["baskets"]:
            continue
        km = a["knee_sum"] / a["baskets"]
        if arm == "base_il":
            b_knees = km
        rel = "-" if not b_knees else f"{100.0 * (km / b_knees - 1):+.1f}%"
        h = "-" if secs[arm] is None else f"{secs[arm] / 3600.0:.1f}"
        print(f"{arm:<11} {h:>7} {a['shaped']:>6} {a['baskets']:>7} "
              f"{km:>11.3f} {rel:>8} "
              f"{100.0 * a['one'] / a['baskets']:>10.1f} "
              f"{100.0 * a['deep'] / a['baskets']:>12.2f} "
              f"{_cell(st.median(a['tr']) if a['tr'] else None, '{:.0f}'):>11}")

    print("\nВЕРСИЯ B - РАСТЯГИВАЕТ ли дроссель корзину во времени")
    print("плечо       порог,ч   окон  корзин  мед.часов   к базе   "
          "мед.сделок")
    b_hours = None
    for arm in order:
        a = per_arm.get(arm)
        if not a or not a["hm"]:
            continue
        hmed = st.median(a["hm"])
        if arm == "base_il":
            b_hours = hmed
        rel = "-" if not b_hours else f"{100.0 * (hmed / b_hours - 1):+.1f}%"
        h = "-" if secs[arm] is None else f"{secs[arm] / 3600.0:.1f}"
        print(f"{arm:<11} {h:>7} {a['shaped']:>6} {a['baskets']:>7} "
              f"{hmed:>10.2f} {rel:>8} "
              f"{_cell(st.median(a['tr']) if a['tr'] else None, '{:.0f}'):>11}")

    print("\nВЕРСИЯ C - УДЕРЖАНИЕ. Лот-часы из payload НЕ ИЗВЛЕКАЮТСЯ (лота и "
          "времени ордера там нет, orders.py:77-95), поэтому здесь ТОЧНЫЕ "
          "заменители: колено-часы и часы на глубине >= 10.")
    print("плечо       порог,ч   окон  колено-часы   к базе   "
          "часы>=10колен   к базе   мед.сделок")
    b_kh = b_dh = None
    for arm in order:
        a = per_arm.get(arm)
        if not a or not a["shaped"]:
            continue
        kh, dh = a["kh"] / a["shaped"], a["dh"] / a["shaped"]
        if arm == "base_il":
            b_kh, b_dh = kh, dh
        r1 = "-" if not b_kh else f"{100.0 * (kh / b_kh - 1):+.1f}%"
        r2 = "-" if not b_dh else f"{100.0 * (dh / b_dh - 1):+.1f}%"
        h = "-" if secs[arm] is None else f"{secs[arm] / 3600.0:.1f}"
        print(f"{arm:<11} {h:>7} {a['shaped']:>6} {kh:>12.0f} {r1:>8} "
              f"{dh:>14.1f} {r2:>8} "
              f"{_cell(st.median(a['tr']) if a['tr'] else None, '{:.0f}'):>11}")
    print("\nЧитать так: версия A выигрывает, если колен на корзину падает "
          "уже между 3600 и 14400 (там, где появился весь выигрыш по полу), а "
          "медианная длительность корзины почти не двинулась; версия B - при "
          "обратном; версия C есть произведение первых двух и отдельной "
          "причиной быть не может.")
    return 0


# --------------------------------------------------------------------- wf ---

def wf_arm_name(secs: int) -> str:
    return f"mts{int(secs)}"


def wf_inject(secs: int):
    """Hand the arm to T-136's walk-forward WITHOUT editing its file.

    A parallel session was executing t136_wf_exit_family.py when this was
    written, and its pool children re-import the module on Windows. Injection
    is a debt, not a design: when the file is free the arm becomes a normal
    line in t136.ARMS. The child never needs the dict - overrides travel
    inside the job tuple - so injection in the parent is enough.
    """
    import t136_wf_exit_family as wf
    name = wf_arm_name(secs)
    wf.ARMS[name] = {"min_time_step": int(secs)}
    wf.check_schema(wf.ARMS[name], {})
    # The ceiling has to travel with the arm. T-136 set 10800 s for 18-month
    # IS legs of the BASE; this axis multiplies run time by up to 3.8 (mini:
    # 371 s base against 1398 s at 24 h on the same quarter), and a timeout
    # does not merely lose a run - one missing leg makes a whole fold
    # unjudgeable, which is how twelve dead runs cost the ladder five configs.
    if WF_JOB_TIMEOUT:
        wf.JOB_TIMEOUT = int(WF_JOB_TIMEOUT)
    return wf, name


def use_batched(flag, n_campaigns: int) -> bool:
    """Подавать ли ноги ОДНОЙ пачкой (T-226 п.4, 06.09.2026).

    None - решает ЧИСЛО КАМПАНИЙ: одна кампания и так одна пачка, и мини
    (--wf-mini, --wf-rebase-mini) обязан остаться байт в байт прежним; две и
    больше - хвост каждой оплачивается отдельно, ровно то, ради чего п.4 и
    заведён. True/False - явное слово оператора (--batched / --sequential).
    """
    if flag is None:
        return n_campaigns >= 2
    return bool(flag)


def wf_run(secs: int, remote: bool, workers,
           campaigns: list | None = None, folds: list | None = None,
           batched=None, local_workers=None) -> int:
    """Плечо порога через walk-forward T-136.

    T-226 п.4: в ПАЧЕЧНОМ режиме `workers` меняет адресата - это потолок
    слотов ФЕРМЫ (умолчание WF_BATCH_WORKERS), а местные слоты берут
    `local_workers`. В последовательном - всё как было, `workers` это местные
    воркеры, а потолок фермы остаётся диспетчерским.
    """
    wf, name = wf_inject(secs)
    camps = [(c, s) for c, s in wf.CAMPAIGNS
             if not campaigns or c in campaigns]
    t0 = time.time()
    plan_by_camp: dict = {}
    for i, (campaign, sym) in enumerate(camps, 1):
        pin = wf.base_folds(campaign)
        if folds:
            pin = pin & set(folds)
        jobs = wf.campaign_jobs(campaign, [name], pin)
        print(f"\n[WF {i}/{len(camps)}] {campaign} ({sym}): к счёту "
              f"{len(jobs)}, прошло {(time.time() - t0) / 3600:.1f} ч",
              flush=True)
        if jobs:
            plan_by_camp[campaign] = (sym, jobs)
    if remote and use_batched(batched, len(plan_by_camp)):
        farm = WF_BATCH_WORKERS if workers is None else int(workers)
        loc = (REBASE_LOCAL_WORKERS if local_workers is None
               else int(local_workers))
        print(f"ПАЧКОЙ: потолок фермы {farm} слотов, местных воркеров "
              f"{loc}", flush=True)
        wf.run_remote_multi(plan_by_camp, loc, farm_workers=farm,
                            scratch_tag=f"wf_{name}")
    else:
        loc = WORKERS_DEFAULT if workers is None else int(workers)
        for campaign, (sym, jobs) in plan_by_camp.items():
            if remote:
                wf.run_remote(campaign, sym, jobs, loc)
            else:
                wf.run_local(campaign, sym, jobs, loc)
    print(f"\nWF ЗАВЕРШЁН за {(time.time() - t0) / 3600:.1f} ч", flush=True)
    return wf_judge(secs)


def wf_judge(secs: int, rebased: bool = False) -> int:
    wf, name = wf_inject(secs)
    arms = ["base_il", "cbm2", name]
    if not rebased:
        return wf.judge(arms)
    # THE REBASED READING of the same table: on a fold whose champion carried
    # a phantom side, the @cap0 row STANDS IN for the old one. Done by
    # patching the row reader rather than by re-implementing the judge, so
    # this table is the same table, computed by the same code, over rows that
    # differ on exactly 13 folds.
    n_folds = [0]

    def swap(rows: list) -> list:
        out, folds = substitute_cap0(rows)
        n_folds[0] += len(folds)
        return out

    with rows_filter(wf, swap):
        print("ПОДСТАВЛЕНЫ ПЕРЕСЧИТАННЫЕ ФОЛДЫ (--rebased): строка @cap0 "
              "заменяет старую строку того же (фолд, плечо, нога).")
        rc = wf.judge(arms)
    print(f"\nПодставлено фолдов: {n_folds[0]}. На них старый ряд считан с "
          f"фантомной стороной (кап x лот -> 0.00), новый - с капом 0 (без "
          f"капа). Фолды БЕЗ строк @cap0 остались старыми - смешанная "
          f"выборка, и это сказано вслух, а не спрятано в среднем.")
    return rc


# ----------------------------------------------------------------- rebase ---

#: T-180's gate (05.09.2026) refuses a config where
#: normalize(max_lot_base_<side> x lots_base_<side>) == 0.00: that side fills
#: its ladder with ZERO-volume orders - a real broker rejects them on
#: volume_min, while the engine still gives them slots of max_open_orders and
#: still counts them as levels, so the grid widens WITHOUT carrying risk and
#: the floor of the run is understated. 13 of the 74 fold champions of the
#: eight walk-forward campaigns carry exactly that (docs/FINDINGS.md, "13 ИЗ
#: 74 ЧЕМПИОНОВ ФОЛДОВ"): T58_EURGBP fold0/fold9, T58_EURCHF fold0 (buy),
#: T58_GBPCAD fold0/fold8, T58_NZDCAD fold0, T40A_GBPJPY fold0/1/4/5/6,
#: T40B_GBPJPY fold1/fold5 - every one of them sell but the EURCHF one.
#:
#: The operator's decision is NOT to drop those folds (that would judge the
#: throttle on a different, healthier sample and quietly change what "8
#: campaigns" means) but to REBASE them: the dead side is UNCAPPED -
#: max_lot_base_<side> = 0 is this project's "no cap", said so by validate()'s
#: own message and pinned by tests/test_config.py
#: ::test_accepts_zero_max_lot_as_uncapped - and the four arms are recounted
#: on the corrected config. 13 folds x 4 arms x 2 legs = 104 legs.
CAP0 = "@cap0"

#: The four arms the ladder needs on a corrected base: the base itself, the
#: best measured lever of the family (cbm2), the incumbent throttle (mts14400)
#: and the rung the gate stopped (mts43200).
REBASE_ARMS = ["base_il", "cbm2", "mts14400", "mts43200"]

#: The farm mini of this mode: ONE degenerate fold, all four arms, both legs -
#: 8 legs. T58_EURGBP fold0 is the fold that refused first (max_lot_base_sell
#: 0.46 x lots_base_sell 0.01 = 0.0046 -> 0.00 lots), so it is the one whose
#: correction has to be seen working before 104 legs are paid for.
REBASE_MINI = ("T58_EURGBP", "fold0")

#: FARM slot ceiling for this mode. Not 48 (the dispatcher's own default):
#: a four-year FX worker costs 8.6 GB on the farm, so 192 GB is about 20
#: processes and 26 already buys swap and iowait instead of throughput
#: (measured 05.09). These legs are 18 months, and 8 leaves the box room for
#: whatever the duty session is running on it.
REBASE_WORKERS = 8

#: ...and what the LOCAL box may take meanwhile. A separate number on purpose:
#: this machine is the operator's, an 18-month FX leg costs it minutes of a
#: core, and the farm is the entire point of the mode.
REBASE_LOCAL_WORKERS = 2

#: default for --workers outside the rebase mode, unchanged
WORKERS_DEFAULT = 2


def wf_module():
    """t136, with this instrument's job ceiling applied - and nothing else.

    Deliberately NOT wf_inject(): the rebase does not need an mts arm in
    t136.ARMS, and every write into another module is a debt. The file itself
    is still never edited from here - a parallel session executes it and pool
    children re-import it on Windows (see the module docstring)."""
    import t136_wf_exit_family as wf
    if WF_JOB_TIMEOUT:
        wf.JOB_TIMEOUT = int(WF_JOB_TIMEOUT)
    return wf


def cap0_name(arm: str) -> str:
    return arm if arm.endswith(CAP0) else arm + CAP0


def plain_name(arm: str) -> str:
    return arm[:-len(CAP0)] if arm.endswith(CAP0) else arm


def rebase_arms(wf) -> dict:
    """{arm@cap0: overrides} - the arm dictionary of the rebase.

    The overrides are the ORIGINALS: cbm2 comes from t136.ARMS (one definition
    of the lever, never a copy of its numbers) and mtsN is the same one-field
    injection --wf-secs uses. They ride ON TOP of the corrected config, so an
    arm that touched the cap itself would silently undo the correction - hence
    the refusal below rather than a comment about it.
    """
    out = {}
    for arm in REBASE_ARMS:
        over = ({"min_time_step": int(arm[3:])} if arm.startswith("mts")
                else dict(wf.ARMS[arm]))
        if over:
            wf.check_schema(over, {})
        if any(k.startswith("max_lot_base_") for k in over):
            raise SystemExit(f"ОТКАЗ: плечо {arm} само правит кап - поправка "
                             f"мёртвой стороны была бы им затёрта")
        out[cap0_name(arm)] = over
    return out


def corrected_config(cfg: dict) -> tuple:
    """(config with every phantom side uncapped, the sides that were fixed).

    The arithmetic is census.dead_sides_of - the same function the 13 were
    counted with, and deliberately not config.zero_lot_sides, which wants a
    SupervisorConfig OBJECT and answers "clean" for a card dict (that silence
    cost one wrong census on 05.09).
    """
    dead = census.dead_sides_of(cfg)
    fixed = dict(cfg)
    for side in dead:
        fixed[f"max_lot_base_{side}"] = 0
    return fixed, dead


def config_problems(cfg: dict, symbol: str) -> list:
    """SupervisorConfig.validate() on a CARD DICT, built exactly the way
    run_one_trial builds it (supervisor_worker.py:241-242).

    The gate that refuses a phantom side lives on that path, so the plan asks
    it HERE, before a farm slot is spent, instead of learning the answer from
    a worker traceback 40 minutes in.
    """
    import dataclasses
    from python_bridge.config import SupervisorConfig
    names = {f.name for f in dataclasses.fields(SupervisorConfig)}
    return SupervisorConfig(symbol=symbol,
                            **{k: v for k, v in cfg.items()
                               if k in names and k != "symbol"}).validate()


def rebase_plan(wf, campaign: str, symbol: str, folds=None) -> list:
    """Folds of one campaign whose champion carries a phantom side.

    Each entry carries the CORRECTED config, not the original, so nothing
    downstream can dispatch the phantom by accident. Two silences are refused
    out loud: a disagreement between the census arithmetic and the gate, and
    a "corrected" config the gate still will not take.
    """
    from hang_side import load_config
    out = []
    # run_catalog/ is gitignored and a git worktree has none of it, so this
    # says WHERE it looked instead of raising a bare FileNotFoundError
    p = os.path.join(wf.ROOT, "run_catalog", campaign, "wf_state.json")
    if not os.path.exists(p):
        print(f"  {campaign}: нет {p} - пропущена", flush=True)
        return out
    for fk, champ, cat, is_win, oos_win in wf.wf_folds(campaign):
        if folds and fk not in folds:
            continue
        cfg = load_config(cat, champ)
        fixed, dead = corrected_config(cfg)
        refused = [p for p in config_problems(cfg, symbol) if "T-180" in p]
        if not dead and not refused:
            continue
        if bool(dead) != bool(refused):
            print(f"  ВНИМАНИЕ {campaign} {fk}: перепись говорит "
                  f"{'+'.join(dead) or 'чисто'}, ворота говорят "
                  f"{'ОТКАЗ' if refused else 'чисто'} - расходятся ПРИБОРЫ, "
                  f"фолд не пересчитывается", flush=True)
            continue
        left = config_problems(fixed, symbol)
        if left:
            print(f"  ОТКАЗ {campaign} {fk}: исправленный конфиг всё равно не "
                  f"проходит ворота - {left[0][:160]}", flush=True)
            continue
        out.append({"fold": fk, "champ": champ, "dead": dead, "cfg": fixed,
                    "orig": cfg, "is": tuple(is_win), "oos": tuple(oos_win)})
    return out


def rebase_jobs(wf, campaign: str, plan_rows: list, arms: dict) -> list:
    """t136's own job tuples for the rebased folds - same shape, same
    (fold, arm, leg) resume key, same key-as-filename discipline.

    campaign_jobs is not reused because it loads the champion card and hands
    it over AS IS, and the corrected config is the whole point here.
    Everything else about the job is t136's, including load_done: an
    interrupted rebase resumes leg by leg like any other arm.
    """
    _d, state_path = wf.out_paths(campaign)
    done = wf.load_done(state_path)
    jobs = []
    for row in plan_rows:
        for arm, over in arms.items():
            wf.check_schema(over, row["cfg"])
            for leg, win in (("is", row["is"]), ("oos", row["oos"])):
                if (row["fold"], arm, leg) in done:
                    continue
                meta = {"fold": row["fold"], "arm": arm, "leg": leg,
                        "win": (win[0], win[1]), "champ": row["champ"],
                        "cap0_sides": list(row["dead"])}
                jobs.append((f"{row['fold']}__{arm}__{leg}",
                             row["cfg"], meta, over))
    return jobs


def side_baskets(payload) -> dict:
    """Baskets AND lot-seconds by direction (engine/orders.py:34 - 1 buy,
    -1 sell; lot_seconds is T-172's per-basket sum of lot x seconds held).

    This is the column that proves a rebased side actually traded, and the
    two halves are not interchangeable: a PHANTOM side opens baskets too -
    its zero-volume knees take slots and count as levels, that is the whole
    defect - but it cannot accumulate LOT-seconds, because its lot is 0.00.

    None, never 0, when the payload carries no basket list: a run whose
    cycles did not survive must not pose as a run whose sell side stayed
    flat, which is the exact claim this mode has to make.
    """
    cyc = cycle_list(payload)
    if not cyc:
        return {"cycles_buy": None, "cycles_sell": None,
                "lotsec_buy": None, "lotsec_sell": None}
    out = {"cycles_buy": 0, "cycles_sell": 0,
           "lotsec_buy": None, "lotsec_sell": None}
    for c in cyc:
        try:
            d = int(c.get("direction"))
        except (TypeError, ValueError):
            continue
        side = "buy" if d > 0 else "sell"
        out["cycles_" + side] += 1
        ls = c.get("lot_seconds")
        if ls is not None:
            k = "lotsec_" + side
            out[k] = round((out[k] or 0.0) + float(ls), 1)
    return out


@contextlib.contextmanager
def rebase_rows(wf):
    """Row builder for the rebased legs: t136's row plus the columns that
    prove the correction fired, and the sides that were uncapped.

    Injected, not edited into t136, for the reason the module docstring
    gives. It patches the PARENT's module attribute, which is why this mode
    is farm-only: on the local pool the row is built inside a child process
    that re-imports t136 clean, and half the rows would silently lack the
    proving columns.
    """
    orig = wf.make_row

    def build(meta, payload, unknown, t0):
        row = orig(meta, payload, unknown, t0)
        if row.get("error") is None:
            row.update(side_baskets(payload))
        row["cap0_sides"] = list(meta.get("cap0_sides") or [])
        return row

    wf.make_row = build
    try:
        yield
    finally:
        wf.make_row = orig


@contextlib.contextmanager
def farm_slots(n: int):
    """Cap the FARM's slot ceiling for one dispatch.

    t136.run_remote builds its own RemoteSpec(job_timeout_sec=...) and takes
    no ceiling argument; that file must not be edited from here (a parallel
    session executes it), so the ceiling is injected the same way the arm is -
    by substituting the class the function looks up at call time. The
    dispatcher's own default is 48 slots, sized on a box with nothing else on
    it; see REBASE_WORKERS for why this mode asks for fewer.
    """
    import python_bridge.dispatch as dp
    if not n:
        yield
        return
    orig = dp.RemoteSpec

    def spec(*a, **kw):
        kw.setdefault("max_workers", int(n))
        return orig(*a, **kw)

    dp.RemoteSpec = spec
    try:
        yield
    finally:
        dp.RemoteSpec = orig


@contextlib.contextmanager
def rows_filter(wf, fn):
    """Read every campaign file through `fn` for the duration of a judge.

    Only ever wrapped around READING: t136.persist also calls read_rows, and
    a filter alive during a run would write a filtered file back.
    """
    orig = wf.read_rows
    wf.read_rows = lambda p: fn(orig(p))
    try:
        yield
    finally:
        wf.read_rows = orig


def cap0_folds(rows: list) -> set:
    return {r.get("fold") for r in rows
            if (r.get("arm") or "").endswith(CAP0)
            and r.get("error") is None and r.get("fold")}


def cap0_view(rows: list, folds=None) -> list:
    """The @cap0 rows only, with base_il@cap0 re-labeled base_il.

    t136.judge_campaign pins every coordinate to the arm LITERALLY named
    base_il - its fold set, its paired median. Re-labeling is what makes it
    judge the rebased family against the REBASED base instead of against the
    old phantom-side one, and it is done on copies, so nothing on disk moves.
    """
    out = []
    base = cap0_name("base_il")
    for r in rows:
        arm = r.get("arm") or ""
        if not arm.endswith(CAP0):
            continue
        if folds and r.get("fold") not in folds:
            continue
        out.append(dict(r, arm=("base_il" if arm == base else arm)))
    return out


def substitute_cap0(rows: list) -> tuple:
    """(rows where every rebased leg stands in for its old one, folds swapped).

    The substitution IS t136.merge_rows - the same by-(fold, arm, leg)
    replacement the campaign file is written with - applied to copies whose
    suffix is stripped. So `mts14400` on T58_EURGBP fold0 becomes the row
    computed without the phantom side, and every other row is untouched.
    """
    wf = wf_module()
    keep = [r for r in rows if not (r.get("arm") or "").endswith(CAP0)]
    new = [dict(r, arm=plain_name(r["arm"])) for r in rows
           if (r.get("arm") or "").endswith(CAP0) and r.get("error") is None]
    return wf.merge_rows(keep, new), {r.get("fold") for r in new if r.get("fold")}


def rebase_run(campaigns=None, folds=None, workers: int = REBASE_WORKERS,
               local_workers: int = REBASE_LOCAL_WORKERS, batched=None) -> int:
    """Recount the degenerate folds under the @cap0 arms. Farm only.

    T-226 п.4: two or more campaigns go to the farm as ONE batch, so the
    tail of the run is the longest leg of the LAST campaign instead of the
    sum of every campaign's own tail (measured 06.09: ~230 min of 6.0 h).
    `--sequential` restores the per-campaign loop.
    """
    wf = wf_module()
    arms = rebase_arms(wf)
    camps = [(c, s) for c, s in wf.CAMPAIGNS if not campaigns or c in campaigns]
    t0 = time.time()
    total = 0
    plan_by_camp: dict = {}
    for i, (campaign, sym) in enumerate(camps, 1):
        plan_rows = rebase_plan(wf, campaign, sym, folds)
        if not plan_rows:
            print(f"[ПЕРЕСЧЁТ {i}/{len(camps)}] {campaign} ({sym}): фолдов с "
                  f"фантомной стороной нет", flush=True)
            continue
        jobs = rebase_jobs(wf, campaign, plan_rows, arms)
        total += len(jobs)
        shown = ", ".join(f"{r['fold']}:{'+'.join(r['dead'])}"
                          for r in plan_rows)
        print(f"\n[ПЕРЕСЧЁТ {i}/{len(camps)}] {campaign} ({sym}): фолдов "
              f"{len(plan_rows)} ({shown}), плеч {len(arms)}, к счёту "
              f"{len(jobs)} ног, прошло {(time.time() - t0) / 3600:.1f} ч",
              flush=True)
        if jobs:
            plan_by_camp[campaign] = (sym, jobs)
    if use_batched(batched, len(plan_by_camp)):
        # farm_slots здесь не нужен: потолок едет параметром, а не подменой
        # класса. rebase_rows остаётся - без него у строк не будет колонок,
        # которыми доказывается, что мёртвая сторона ожила.
        with rebase_rows(wf):
            wf.run_remote_multi(plan_by_camp, local_workers,
                                farm_workers=workers, scratch_tag="rebase")
    else:
        for campaign, (sym, jobs) in plan_by_camp.items():
            with rebase_rows(wf), farm_slots(workers):
                wf.run_remote(campaign, sym, jobs, local_workers)
    print(f"\nПЕРЕСЧЁТ ЗАВЕРШЁН: ног {total}, "
          f"{(time.time() - t0) / 3600:.1f} ч; потолок фермы {workers} слотов, "
          f"местных воркеров {local_workers}", flush=True)
    return 0


def rebase_mini(workers: int, local_workers: int) -> int:
    """One degenerate fold, all four arms, both legs - 8 legs on the farm.

    Judged, not merely completed: the question is not "did it run" but "did
    the dead side come alive", and the answer is a number that cannot exist
    unless it did - lot-seconds on the side whose cap was 0.0046 lots.
    """
    campaign, fold = REBASE_MINI
    wf = wf_module()
    sym = dict(wf.CAMPAIGNS)[campaign]
    plan_rows = rebase_plan(wf, campaign, sym, [fold])
    if not plan_rows:
        print(f"МИНИ ПЕРЕСЧЁТА: {campaign} {fold} не вырожден - судить нечем "
              f"(перепись и ворота согласны, что сторона живая)")
        return 3
    row = plan_rows[0]
    orig_bad = [p for p in config_problems(row["orig"], sym) if "T-180" in p]
    print(f"МИНИ ПЕРЕСЧЁТА: {campaign} {fold} ({sym}), чемпион "
          f"{row['champ']}, мёртвые стороны {'+'.join(row['dead'])}")
    for side in row["dead"]:
        cap = row["orig"].get(f"max_lot_base_{side}")
        lots = row["orig"].get(f"lots_base_{side}")
        print(f"  было: max_lot_base_{side} {cap} x lots_base_{side} {lots} = "
              f"{float(cap) * float(lots):.4g} -> 0.00 лота (фантом); "
              f"стало: max_lot_base_{side} 0 (без капа)")
    print(f"  ворота T-180 на ИСХОДНОМ конфиге: "
          f"{'ОТКАЗ' if orig_bad else 'ПРОПУСК - это уже дефект'}")
    print(f"  ворота на ИСПРАВЛЕННОМ конфиге: "
          f"{'чисто' if not config_problems(row['cfg'], sym) else 'ОТКАЗ'}")
    rebase_run([campaign], [fold], workers, local_workers)
    return judge_rebase_mini(campaign, fold)


def judge_rebase_mini(campaign: str, fold: str) -> int:
    wf = wf_module()
    _d, state_path = wf.out_paths(campaign)
    rows = wf.read_rows(state_path)
    idx = {}
    for r in rows:
        idx[(r.get("arm"), r.get("fold"), r.get("leg"))] = r
    names = [cap0_name(a) for a in REBASE_ARMS]
    print("\nплечо              нога   сделок    нетликв   корзин buy/sell  "
          "лот-часы buy/sell   кап-0")
    verdict = 0
    traded = {}
    for arm in names:
        for leg in ("is", "oos"):
            r = idx.get((arm, fold, leg))
            if r is None or r.get("error") is not None:
                print(f"{arm:<18} {leg:<4}   НЕТ СТРОКИ"
                      f"{'' if r is None else ' - ' + str(r.get('error'))[:80]}")
                verdict = 3
                continue
            ls_b, ls_s = r.get("lotsec_buy"), r.get("lotsec_sell")
            print(f"{arm:<18} {leg:<4} "
                  f"{_cell(r.get('trades'), '{:.0f}'):>8} "
                  f"{_cell(r.get('net_profit_liquidation'), '{:,.2f}'):>10} "
                  f"{str(r.get('cycles_buy')):>8}/{str(r.get('cycles_sell')):<7} "
                  f"{_cell(None if ls_b is None else ls_b / 3600.0, '{:.1f}'):>9}/"
                  f"{_cell(None if ls_s is None else ls_s / 3600.0, '{:.1f}'):<9} "
                  f"{'+'.join(r.get('cap0_sides') or []) or '-':>6}")
            for side in (r.get("cap0_sides") or []):
                n = r.get("cycles_" + side)
                ls = r.get("lotsec_" + side)
                # "the column is missing" and "the side is silent" are two
                # different failures and must not share one verdict line: the
                # first is the instrument, the second is the correction
                if n is None:
                    bad = "КОЛОНКИ НЕТ"
                elif not n or (ls is not None and ls <= 0):
                    bad = "МОЛЧИТ"
                else:
                    bad = ""
                traded[(arm, leg, side)] = bad

    print("\nСУД МИНИ ПЕРЕСЧЁТА:")
    if not traded:
        print("  НИ ОДНА СТРОКА НЕ НЕСЁТ ПОМЕТКИ cap0_sides - прибор не "
              "измеряет то, ради чего заведён")
        verdict = 3
    dead_legs = [(k, v) for k, v in traded.items() if v]
    if dead_legs:
        print(f"  ИСПРАВЛЕННАЯ СТОРОНА НЕ ДОКАЗАНА на {len(dead_legs)} ногах: "
              f"{', '.join('%s/%s/%s %s' % (k + (v,)) for k, v in dead_legs[:6])}"
              f" - ферму не жечь")
        verdict = 3
    elif traded:
        print(f"  исправленная сторона ТОРГУЕТ на всех {len(traded)} ногах "
              f"(корзины и лот-секунды > 0) - да")
    # the old row of the same leg is the reference: identity would mean the
    # corrected config never reached the worker (T-022's twelve wasted runs)
    for leg in ("is", "oos"):
        old = idx.get(("base_il", fold, leg))
        new = idx.get((cap0_name("base_il"), fold, leg))
        if old is None or new is None:
            print(f"  {leg}: старой строки base_il нет - сравнить не с чем "
                  f"(не приговор, справка)")
            continue
        same = (old.get("net_profit_liquidation")
                == new.get("net_profit_liquidation")
                and old.get("trades") == new.get("trades"))
        print(f"  {leg}: base_il было нетликв {old.get('net_profit_liquidation')} "
              f"/ сделок {old.get('trades')} -> стало "
              f"{new.get('net_profit_liquidation')} / {new.get('trades')} - "
              f"{'ТОЖДЕСТВО, поправка НЕ ДОЕХАЛА' if same else 'сдвинулось'}")
        if same:
            verdict = 3
    print("\nМИНИ ПЕРЕСЧЁТА:", "ПРИНЯТ" if verdict == 0 else "ОТВЕРГНУТ")
    return verdict


#: The five coordinates t136.judge counts by sign (t136_wf_exit_family.py
#: :541-549), repeated here because that loop lives INSIDE its printer and
#: its printer hardcodes a denominator of 9 folds - honest for a campaign,
#: a lie for a campaign of which 2 folds were rebased. The keys are asserted
#: against judge_campaign's own output in the self-test, so a rename there
#: cannot leave this copy quietly counting nothing.
SIGN_COORDS = (("висяков меньше", "hangs", lambda a, b: a < b),
               ("медиана лучше", "med_liq", lambda a, b: a > b),
               ("доход/пол лучше", "ipf", lambda a, b: a > b),
               ("wf_eff в пределах 0.1", "wf_eff", lambda a, b: abs(a - b) < 0.1),
               ("оборот выше базы", "med_trades", lambda a, b: a > b))


def sign_by_campaign(per_camp: dict, arms: list, base: str) -> None:
    for coord, key, better in SIGN_COORDS:
        line = []
        for arm in arms:
            if arm == base:
                continue
            n = w = 0
            for res in per_camp.values():
                a = (res.get(arm) or {}).get(key)
                b = (res.get(base) or {}).get(key)
                if a is None or b is None:
                    continue
                n += 1
                if better(a, b):
                    w += 1
            line.append(f"{arm} {w}/{n}")
        print(f"ЗНАК ПО КАМПАНИЯМ, {coord}: " + ", ".join(line))


def _med(rows: list, key: str):
    v = [r[key] for r in rows if r.get(key) is not None]
    return st.median(v) if v else None


def _hangs(rows: list) -> int:
    return sum(1 for r in rows if (r.get("hang") or 0) < -1)


def _phantom_line(head: str, arm: str, old: list, new: list) -> None:
    print(f"{head:<13} {arm:<10} {len(old):>7}/{len(new):<7} "
          f"{_cell(_med(old, 'net_profit_liquidation'), '{:,.0f}'):>14} "
          f"{_cell(_med(new, 'net_profit_liquidation'), '{:,.0f}'):>10}   "
          f"{_hangs(old):>12} {_hangs(new):>6}   "
          f"{_cell(_med(old, 'trades'), '{:.0f}'):>14} "
          f"{_cell(_med(new, 'trades'), '{:.0f}'):>6}")


def phantom_table(folds_by: dict) -> None:
    """What the phantom side was worth: the SAME folds' old rows beside the
    rebased ones, OOS legs, per campaign and arm.

    Reference, not a verdict: the two rows differ by the defect AND by
    nothing else, so the gap is the price of the phantom side on that fold -
    but it is a gap between two runs, not a paired count over a sample.
    """
    wf = wf_module()
    print("\nЧТО СТОИЛА ФАНТОМНАЯ СТОРОНА (те же фолды, нога OOS; было -> стало)")
    print("кампания      плечо      ног было/стало   мед.нетликв было      "
          "стало   висяков было  стало   мед.сделок было  стало")
    acc = {}
    for campaign, folds in sorted(folds_by.items()):
        _d, state_path = wf.out_paths(campaign)
        idx = {}
        for r in wf.read_rows(state_path):
            if r.get("error") is None and r.get("leg") == "oos":
                idx[(r.get("arm"), r.get("fold"))] = r
        for arm in ("base_il", "mts14400"):
            old = [idx[(arm, f)] for f in sorted(folds) if (arm, f) in idx]
            new = [idx[(cap0_name(arm), f)] for f in sorted(folds)
                   if (cap0_name(arm), f) in idx]
            if not old and not new:
                continue
            a = acc.setdefault(arm, {"old": [], "new": []})
            a["old"] += old
            a["new"] += new
            _phantom_line(campaign, arm, old, new)
    for arm, a in sorted(acc.items()):
        _phantom_line("ИТОГО", arm, a["old"], a["new"])
    print("Считаются ТОЛЬКО ноги, которые есть: пары «было/стало» неравной "
          "длины сравнивать медианами нельзя, поэтому их число стоит первым "
          "столбцом, а не подразумевается.")


def rebase_judge() -> int:
    """The sign-by-campaign judge over the @cap0 arms, against base_il@cap0."""
    wf = wf_module()
    arms = ["base_il"] + [cap0_name(a) for a in REBASE_ARMS if a != "base_il"]
    label = {"base_il": cap0_name("base_il")}
    per_camp, folds_by = {}, {}
    for campaign, _sym in wf.CAMPAIGNS:
        _d, state_path = wf.out_paths(campaign)
        if not os.path.exists(state_path):
            continue
        rows = wf.read_rows(state_path)
        folds = cap0_folds(rows)
        if not folds:
            continue
        folds_by[campaign] = folds
        per_camp[campaign] = wf.judge_campaign(cap0_view(rows, folds), arms)
    if not per_camp:
        print("ПЕРЕСЧЁТ: строк @cap0 на диске нет - сначала прогон "
              "(--wf-rebase-mini, затем --wf-rebase)")
        return 3
    n_folds = sum(len(f) for f in folds_by.values())
    print(f"ПЕРЕСЧЁТ ФОЛДОВ С ФАНТОМНОЙ СТОРОНОЙ: {n_folds} фолдов в "
          f"{len(per_camp)} кампаниях, плечи @cap0 на исправленном конфиге "
          f"(кап мёртвой стороны = 0, без капа), база {cap0_name('base_il')}.")
    print("Судятся ТОЛЬКО пересчитанные фолды - знаменатель у каждой "
          "кампании свой, и он в колонке 'фолдов'.")
    print("кампания      плечо           фолдов  folds_done(is<=0)   wf_eff  "
          "висяк/OOS  мед.нетликв  доход/пол  парная-мед  мед.сделок")
    for camp, res in per_camp.items():
        for arm in arms:
            s = res.get(arm) or {}
            if not s.get("oos_n"):
                continue
            print(f"{camp:<13} {label.get(arm, arm):<15} "
                  f"{len(folds_by[camp]):>6} "
                  f"{s['folds_done']:>10}/{len(folds_by[camp])} (-{s['neg_is']})  "
                  f"{_cell(s['wf_eff'], '{:.4f}'):>7} "
                  f"{s['hangs']:>5}/{s['oos_n']:<3} "
                  f"{_cell(s['med_liq'], '{:,.1f}'):>11} "
                  f"{_cell(s['ipf'], '{:.4f}'):>9} "
                  f"{_cell(s['paired_med'], '{:,.1f}'):>10} "
                  f"{_cell(s['med_trades'], '{:.0f}'):>10}")
        print()
    sign_by_campaign(per_camp, arms, "base_il")
    print("\nШумовой пол переноса 0.21-0.34 (T-072). Пол у каждой пары "
          "кампания-плечо СВОЙ. Вердикт по знаку кампаний, медианы - справка.")
    phantom_table(folds_by)
    return 0


def rebase_plan_report() -> int:
    """What --wf-rebase would count, without touching the farm."""
    wf = wf_module()
    arms = rebase_arms(wf)
    print(f"плечи: {', '.join(sorted(arms))}")
    print("кампания      фолдов  фолды:стороны"
          + " " * 42 + "ног к счёту")
    tot_f = tot_j = tot_skip = 0
    for campaign, sym in wf.CAMPAIGNS:
        plan_rows = rebase_plan(wf, campaign, sym)
        jobs = rebase_jobs(wf, campaign, plan_rows, arms) if plan_rows else []
        tot_f += len(plan_rows)
        tot_j += len(jobs)
        # THE CROSS-CHECK against the instrument that produced the number 13:
        # a fold wf_folds refuses (phase != done, no oos_rows) never reaches
        # the plan, so a plan quietly SHORT of the census would read as "fewer
        # folds were broken than we thought" - the silence this project keeps
        # paying for.
        missed = _census_gap(wf, campaign, {r["fold"] for r in plan_rows})
        tot_skip += len(missed)
        shown = " ".join(f"{r['fold']}:{'+'.join(r['dead'])}" for r in plan_rows)
        print(f"{campaign:<13} {len(plan_rows):>6}  {shown or '-':<54} "
              f"{len(jobs):>11}"
              + (f"   ПЕРЕПИСЬ ВИДИТ БОЛЬШЕ: {' '.join(sorted(missed))}"
                 if missed else ""))
    print(f"ИТОГО: фолдов {tot_f}, ног к счёту {tot_j} "
          f"(={tot_f} x {len(arms)} плеча x 2 ноги минус уже посчитанное)")
    if tot_skip:
        print(f"ВНИМАНИЕ: перепись T-180 насчитала на {tot_skip} вырожденных "
              f"фолдов больше, чем берёт план (фолд не в состоянии done или "
              f"без OOS-строк) - назвать «13» после этого нельзя")
    return 0


def _census_gap(wf, campaign: str, planned: set) -> set:
    """Degenerate folds the T-180 census sees and this plan does NOT take."""
    seen = set()
    for fold, _path, cfg in census.wf_fold_champions(wf.ROOT, campaign):
        if census.dead_sides_of(cfg):
            seen.add(fold)
    return seen - planned


# ---------------------------------------------------------------- selftest ---

def self_test() -> int:
    # the ladder is what the task says it is, and does not re-buy paid work
    assert [s for _n, s in LADDER] == sorted(s for _n, s in LADDER), LADDER
    assert len(LADDER) == 6, LADDER
    paid_secs = {s for _n, s in PAID if s is not None}
    assert not (paid_secs & {s for _n, s in LADDER}), "порог уже оплачен"
    assert min(s for _n, s in LADDER) > 3600, "ниже 3600 семья уже мерила"
    assert 14400 in paid_secs and 7200 in {s for _n, s in LADDER}
    # every arm carries the combat filter, and only touches its own field
    for spec in ladder_specs() + paid_specs():
        name, body = spec.split("=", 1)
        assert VC0 in body, name
        over = cab.parse_arm(spec)["overrides"]
        assert set(over) <= {"min_time_step", "vol_candle_max_size"}, over
        assert over["vol_candle_max_size"] == 0, over
        if name != "base_il":
            assert isinstance(over["min_time_step"], int), over
            assert over["min_time_step"] == int(name[3:]), (name, over)
    assert "min_time_step" not in cab.parse_arm(arm_spec("base_il", None))["overrides"]
    # the field exists in the schema - an arm that cannot bite must not run
    from python_bridge.config import SupervisorConfig
    known = set(getattr(SupervisorConfig, "__dataclass_fields__", {}) or {})
    assert "min_time_step" in known and known

    # --- basket_shape: the columns this task exists for
    pay = {"cycles": [
        {"levels": 1, "lifetime_hours": 2.0, "closed": True},
        {"levels": 3, "lifetime_hours": 4.0, "closed": True},
        {"levels": 12, "lifetime_hours": 10.0, "closed": False},
    ], "metrics": {"trades": 16, "cycles": 3}}
    sh = basket_shape(pay)
    assert sh["baskets"] == 3 and sh["baskets_open"] == 1, sh
    assert sh["knees_hist"] == {"1": 1, "3": 1, "12": 1}, sh
    assert sh["knees_hist_open"] == {"12": 1}, sh
    assert sh["hours_med"] == 4.0 and sh["hours_mean"] == round(16 / 3, 3), sh
    assert sh["knee_hours"] == 1 * 2 + 3 * 4 + 12 * 10, sh
    assert sh["deep_hours"] == 10.0, sh          # only the >= 10 basket counts
    # the int-vs-list trap: metrics carrying a COUNT must not hide the list
    assert basket_shape({"metrics": {"cycles": 7}})["baskets"] is None
    # absence must look like absence, never like a flat zero
    empty = basket_shape({"cycles": []})
    assert empty["baskets"] is None and empty["knees_hist"] is None, empty
    assert empty["knee_hours"] is None and empty["hours_med"] is None, empty
    assert basket_shape({"cycles": [{"levels": 0, "lifetime_hours": 1.0}]}
                        )["knees_hist"] is None
    row = {"knees_hist": {"1": 3, "5": 1}}
    assert mean_knees(row) == round((3 + 5) / 4, 3), mean_knees(row)
    assert one_knee_share(row) == 75.0, one_knee_share(row)
    assert mean_knees({}) is None and one_knee_share({"knees_hist": None}) is None

    # --- mech_row: canonical columns survive, shape columns are added
    r = mech_row("mts7200", "2022-01-01", "2022-04-01",
                 {"metrics": {"net_profit": 10.0,
                              "net_profit_liquidation": 5.0, "trades": 16},
                  "cycles": pay["cycles"]}, [], time.time())
    assert r["arm"] == "mts7200" and r["trades"] == 16 and r["hang"] == -5.0
    assert r["knees_hist"] == {"1": 1, "3": 1, "12": 1}, r
    assert r["open_baskets"] == 1, r
    bad = mech_row("x", "a", "b", None, [], time.time())
    assert bad.get("knees_hist") is None                  # errored row untouched

    # --- resume: an error row is not done, and a shapeless row is not done
    # either when the shape is what the caller came for
    wins = [("a", "b"), ("c", "d")]
    have = [{"arm": "mts7200", "window": ["a", "b"], "error": None,
             "knees_hist": {"1": 1}},
            {"arm": "mts7200", "window": ["c", "d"], "error": "boom"},
            {"arm": "base_il", "window": ["a", "b"], "error": None}]
    assert todo_pairs(have, ["mts7200"], wins) == [("mts7200", ("c", "d"))]
    assert todo_pairs(have, ["base_il"], wins, need_shape=True) == \
        [("base_il", ("a", "b")), ("base_il", ("c", "d"))]
    assert todo_pairs(have, ["base_il"], wins) == [("base_il", ("c", "d"))]

    # --- the aggregate the mechanism tables are built from
    rows = [{"arm": "q", "error": None, "trades": 10, "net_profit_liquidation": 1.0,
             "hang": 0.0, "worst_floating": -100.0, "knees_hist": {"1": 2, "10": 1},
             "knee_hours": 30.0, "deep_hours": 10.0, "hours_med": 3.0},
            {"arm": "q", "error": None, "trades": 20, "net_profit_liquidation": -9.0,
             "hang": -5.0, "worst_floating": -300.0, "knees_hist": {"2": 1},
             "knee_hours": 6.0, "deep_hours": 0.0, "hours_med": 5.0}]
    a = _agg(rows, "q")
    assert a["n"] == 2 and a["shaped"] == 2 and a["baskets"] == 4, a
    assert abs(a["knees_mean"] - (1 + 1 + 10 + 2) / 4) < 1e-9, a
    assert a["one_knee"] == 50.0 and a["deep_share"] == 25.0, a
    assert a["hangs"] == 1 and a["floor"] == 300.0 and a["trades_med"] == 15, a
    assert a["knee_hours"] == 36.0 and a["deep_hours"] == 10.0, a
    assert _agg(rows, "ghost") == {}
    # a row WITHOUT the shape columns must count in n and not in shaped -
    # otherwise the old base rows would silently pose as measured baskets
    a2 = _agg(rows + [{"arm": "q", "error": None, "trades": 30,
                       "net_profit_liquidation": 0.0}], "q")
    assert a2["n"] == 3 and a2["shaped"] == 2 and a2["baskets"] == 4, a2

    # --- the walk-forward arm is a real lever with a real field
    wf, name = wf_inject(21600)
    assert name == "mts21600" and wf.ARMS[name] == {"min_time_step": 21600}
    assert "base_il" in wf.ARMS and "cbm2" in wf.ARMS
    del wf.ARMS[name]
    # the ten configs and the shared catalogs come from T-163 unchanged
    assert len(t163.CONFIGS) == 10 and MECH_CONFIGS <= len(t163.CONFIGS)
    assert t163.out_dir("7c0a3368").endswith("T101_GUARD_MINI")
    assert mech_out("abc").endswith(os.path.join("T169_MECH", "abc"))
    # the judge is asked for exactly the arms named in the docstring commands
    import t13x_family_judge as fj
    assert callable(fj.report)
    # the paired sign test - the coordinate a median-only verdict hides
    assert abs(_binom_two_sided(5, 10) - 1.0) < 1e-12
    assert abs(_binom_two_sided(0, 10) - 2.0 / 1024) < 1e-12
    assert abs(_binom_two_sided(10, 10) - 2.0 / 1024) < 1e-12
    # 71 wins of 170 is the number that caught the first verdict: it must
    # come out SMALL, i.e. "loses most windows" is a real signal, not noise
    assert _binom_two_sided(71, 170) < 0.05, _binom_two_sided(71, 170)
    assert _binom_two_sided(85, 170) > 0.9

    # --- REBASE: the arms, the correction and the row that proves it fired
    wf = wf_module()
    arms = rebase_arms(wf)
    assert sorted(arms) == ["base_il@cap0", "cbm2@cap0", "mts14400@cap0",
                            "mts43200@cap0"], sorted(arms)
    assert arms["base_il@cap0"] == {}, arms
    assert arms["cbm2@cap0"] == wf.ARMS["cbm2"] and arms["cbm2@cap0"], arms
    assert arms["mts43200@cap0"] == {"min_time_step": 43200}, arms
    for name, over in arms.items():
        assert not any(k.startswith("max_lot_base_") for k in over), name
        assert plain_name(name) in REBASE_ARMS and cap0_name(name) == name
    assert plain_name("base_il") == "base_il"

    # the real T58_EURGBP fold0 champion numbers: 0.46 x 0.01 = 0.0046 lots
    card = {"lots_base_buy": 0.01, "lots_base_sell": 0.01,
            "max_lot_base_buy": 8.96, "max_lot_base_sell": 0.46}
    fixed, dead = corrected_config(card)
    assert dead == ["sell"] and fixed["max_lot_base_sell"] == 0, (dead, fixed)
    assert fixed["max_lot_base_buy"] == 8.96 and card["max_lot_base_sell"] == 0.46
    assert corrected_config({"lots_base_buy": 0.01, "max_lot_base_buy": 0})[1] == []
    # the GATE, not our arithmetic, is what refuses the run - and it agrees
    bad = [p for p in config_problems(card, "EURGBP") if "T-180" in p]
    assert bad and "max_lot_base_sell" in bad[0], bad
    assert config_problems(fixed, "EURGBP") == [], config_problems(fixed, "EURGBP")

    # side columns: a phantom side opens baskets but cannot hold lot-seconds
    sb = side_baskets({"cycles": [
        {"direction": 1, "lot_seconds": 7200.0},
        {"direction": -1, "lot_seconds": 3600.0},
        {"direction": -1, "lot_seconds": 1800.0}]})
    assert sb == {"cycles_buy": 1, "cycles_sell": 2,
                  "lotsec_buy": 7200.0, "lotsec_sell": 5400.0}, sb
    assert side_baskets({"metrics": {"cycles": 7}})["cycles_sell"] is None
    assert side_baskets({"cycles": []})["lotsec_buy"] is None
    # a legacy payload without lot_seconds must say "unknown", not "zero"
    assert side_baskets({"cycles": [{"direction": -1}]}) == {
        "cycles_buy": 0, "cycles_sell": 1,
        "lotsec_buy": None, "lotsec_sell": None}

    # the judge's two views: @cap0 only against the rebased base, and the
    # substitution that lets the MAIN judge read a rebased fold
    rows = [{"arm": "base_il", "fold": "fold0", "leg": "oos", "error": None,
             "net_profit_liquidation": -413.82, "trades": 23},
            {"arm": "mts14400", "fold": "fold0", "leg": "oos", "error": None,
             "net_profit_liquidation": -100.0, "trades": 20},
            {"arm": "base_il", "fold": "fold1", "leg": "oos", "error": None,
             "net_profit_liquidation": 5.0, "trades": 9},
            {"arm": "base_il@cap0", "fold": "fold0", "leg": "oos",
             "error": None, "net_profit_liquidation": -900.0, "trades": 31},
            {"arm": "mts43200@cap0", "fold": "fold0", "leg": "oos",
             "error": None, "net_profit_liquidation": -800.0, "trades": 28}]
    assert cap0_folds(rows) == {"fold0"}
    view = cap0_view(rows)
    assert {r["arm"] for r in view} == {"base_il", "mts43200@cap0"}, view
    assert [r["arm"] for r in rows if r["fold"] == "fold0"][0] == "base_il"
    swapped, folds = substitute_cap0(rows)
    assert folds == {"fold0"}
    got = {(r["arm"], r["fold"]): r["net_profit_liquidation"] for r in swapped}
    assert got[("base_il", "fold0")] == -900.0, got     # rebased row wins
    assert got[("base_il", "fold1")] == 5.0, got        # untouched fold
    assert got[("mts14400", "fold0")] == -100.0, got    # untouched arm
    assert got[("mts43200", "fold0")] == -800.0, got    # arm with no old row
    assert not any((r.get("arm") or "").endswith(CAP0) for r in swapped)

    # SIGN_COORDS names keys judge_campaign actually emits - a rename there
    # must not leave this copy counting nothing at all
    probe = wf.judge_campaign(
        [{"arm": "base_il", "fold": "fold0", "leg": "oos", "error": None,
          "recf": 1.0, "net_profit_liquidation": 1.0, "hang": 0.0,
          "worst_floating": -1.0, "trades": 1}], ["base_il"])["base_il"]
    for _coord, key, _better in SIGN_COORDS:
        assert key in probe, key

    # the farm ceiling is injected, and put back
    import python_bridge.dispatch as _dp
    _orig = _dp.RemoteSpec
    with farm_slots(8):
        assert _dp.RemoteSpec(job_timeout_sec=60).max_workers == 8
        assert _dp.RemoteSpec(max_workers=3).max_workers == 3
    assert _dp.RemoteSpec is _orig
    with farm_slots(0):
        assert _dp.RemoteSpec is _orig
    # the row builder and the row reader are put back too
    _mr, _rr = wf.make_row, wf.read_rows
    with rebase_rows(wf):
        assert wf.make_row is not _mr
        r = wf.make_row({"arm": "base_il@cap0", "fold": "fold0", "leg": "is",
                         "win": ("2022-06-01", "2023-12-01"),
                         "cap0_sides": ["sell"]},
                        {"metrics": {"net_profit": 1.0,
                                     "net_profit_liquidation": 2.0,
                                     "trades": 5},
                         "cycles": [{"direction": -1, "lot_seconds": 60.0}]},
                        [], time.time())
    assert wf.make_row is _mr
    assert r["cap0_sides"] == ["sell"] and r["cycles_sell"] == 1, r
    assert r["arm"] == "base_il@cap0" and r["fold"] == "fold0", r
    with rows_filter(wf, lambda rs: []):
        assert wf.read_rows("нет такого файла") == []
    assert wf.read_rows is _rr

    # T-226 п.4: когда драйвер подаёт ОДНОЙ пачкой, а когда по одной
    assert use_batched(None, 0) is False and use_batched(None, 1) is False
    assert use_batched(None, 2) is True and use_batched(None, 8) is True
    assert use_batched(False, 8) is False     # --sequential сильнее числа
    assert use_batched(True, 1) is True       # --batched тоже
    assert wf.run_remote_multi is not None    # пачечная подача есть у T-136
    assert WF_BATCH_WORKERS == 12, WF_BATCH_WORKERS

    print(f"самопроверка t169_mts_ladder: OK ({len(LADDER)} новых порогов "
          f"{[s for _n, s in LADDER]} с, {len(PAID)} оплаченных читаются, "
          f"каждое плечо везёт фильтр 0 и трогает только min_time_step, "
          f"колонки формы считаются из payload точно, счётчик колен на "
          f"корзину проверен, ряд без формы не выдаёт себя за измеренный, "
          f"плечо WF имеет поле в схеме; ПЕРЕСЧЁТ: {len(arms)} плеча @cap0, "
          f"кап мёртвой стороны 0 проходит ворота T-180, колонки стороны "
          f"считаются, подстановка @cap0 бьёт только свои строки, впрыски "
          f"снимаются)")
    return 0


def plan() -> int:
    total = 0
    for i, (sym, rid, _cat) in enumerate(t163.CONFIGS):
        wins = census_windows(rid)
        rows = load_rows(os.path.join(ROOT, t163.out_dir(rid), "runs.json"))
        need = len(todo_pairs(rows, [n for n, _ in LADDER], wins))
        m = 0
        if i < MECH_CONFIGS:
            mrows = load_rows(os.path.join(ROOT, mech_out(rid), "runs.json"))
            m = len(todo_pairs(mrows, [n for n, _ in PAID], wins,
                               need_shape=True))
        total += need + m
        print(f"  {sym} {rid}: окон {len(wins)}, лесенка {need}, механизм {m}")
    print(f"итого прогонов ~{total}; лесенка {len(LADDER)} плеч, механизм "
          f"{len(PAID)} плеч на {MECH_CONFIGS} конфигах, base_il/mts3600/"
          f"mts14400 по деньгам читаются из T101_GUARD_* даром")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--mini", action="store_true",
                    help="две квартала с висяком, вся лесенка - и СУДИТЬ")
    ap.add_argument("--judge-mini", action="store_true")
    ap.add_argument("--remote", action="store_true",
                    help="лесенка по десятке + механизменный срез, через ферму")
    ap.add_argument("--local", action="store_true", help="то же локально")
    ap.add_argument("--judge", action="store_true",
                    help="семейный судья по лесенке")
    ap.add_argument("--mech", action="store_true",
                    help="три таблицы механизма")
    ap.add_argument("--wf-remote", action="store_true",
                    help="перенос: лучший порог через t136_wf_exit_family")
    ap.add_argument("--wf-mini", action="store_true",
                    help="один фолд одной кампании - ферменный мини переноса")
    ap.add_argument("--wf-judge", action="store_true")
    ap.add_argument("--wf-secs", type=int, default=WF_DEFAULT,
                    help="порог, который едет в walk-forward")
    ap.add_argument("--wf-job-timeout", type=int, default=0,
                    help="потолок задания WF, с (0 - потолок самого T-136)")
    # --- пересчёт фолдов с фантомной стороной (T-180 ворота, 05.09)
    ap.add_argument("--wf-rebase", action="store_true",
                    help="пересчитать вырожденные фолды всех кампаний с капом "
                         "0 вместо фантома, плечи @cap0 (13 x 4 x 2 = 104 ноги)")
    ap.add_argument("--wf-rebase-mini", action="store_true",
                    help=f"{REBASE_MINI[0]} {REBASE_MINI[1]}, все четыре плеча "
                         f"(8 ног) - ферменный мини пересчёта, с судом")
    ap.add_argument("--wf-rebase-plan", action="store_true",
                    help="что посчитает --wf-rebase, БЕЗ фермы")
    ap.add_argument("--wf-rebase-judge", action="store_true",
                    help="знак по кампаниям на плечах @cap0 против base_il@cap0")
    ap.add_argument("--rebased", action="store_true",
                    help="--wf-judge: подставить строки @cap0 вместо старых "
                         "на пересчитанных фолдах")
    ap.add_argument("--campaigns", nargs="+", default=None,
                    help="--wf-rebase/--wf-remote: только эти кампании")
    ap.add_argument("--folds", nargs="+", default=None,
                    help="--wf-rebase/--wf-remote: только эти фолды")
    # --- подача одной пачкой (T-226 п.4, 06.09)
    ap.add_argument("--batched", action="store_true",
                    help="подать ноги ВСЕХ кампаний одной пачкой даже когда "
                         "кампания одна (по умолчанию пачкой идут две и более)")
    ap.add_argument("--sequential", action="store_true",
                    help="подавать кампании ПО ОДНОЙ, как до T-226 п.4: "
                         "хвост каждой кампании оплачивается отдельно")
    # None, не 2: в режиме пересчёта это ПОТОЛОК СЛОТОВ ФЕРМЫ (умолчание 8),
    # в остальных - местные воркеры (умолчание 2). Одно имя, два адресата -
    # поэтому умолчание выбирается по режиму, а не подменяется молча.
    # T-226 п.4: в ПАЧЕЧНОМ --wf-remote это тоже потолок фермы, умолчание 12.
    ap.add_argument("--workers", type=int, default=None,
                    help=f"воркеров; в --wf-rebase* и в пачечном --wf-remote "
                         f"это потолок слотов ФЕРМЫ (умолчание "
                         f"{REBASE_WORKERS} и {WF_BATCH_WORKERS}), иначе "
                         f"местных воркеров (умолчание {WORKERS_DEFAULT})")
    ap.add_argument("--local-workers", type=int, default=REBASE_LOCAL_WORKERS,
                    help="сколько заданий пересчёта берёт МЕСТНАЯ машина")
    ap.add_argument("--job-timeout", type=int, default=JOB_TIMEOUT,
                    help="потолок одного задания, с; глубокие пороги живут "
                         "дольше базы в 3.8 раза и рвут умолчательные 1800")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    globals()["JOB_TIMEOUT"] = int(a.job_timeout)
    globals()["WF_JOB_TIMEOUT"] = int(a.wf_job_timeout)
    rebase_mode = bool(a.wf_rebase or a.wf_rebase_mini)
    workers = a.workers if a.workers is not None else (
        REBASE_WORKERS if rebase_mode else WORKERS_DEFAULT)
    # T-226 п.4: None = решает число кампаний (см. use_batched). Два флага, а
    # не один: --sequential возвращает прежний путь целиком, --batched просит
    # пачку даже там, где кампания одна.
    batched = True if a.batched else (False if a.sequential else None)

    if a.self_test:
        return self_test()
    if a.plan:
        return plan()
    if a.judge_mini:
        return judge_mini()
    if a.mini:
        return mini(workers)
    if a.judge:
        return judge_ladder()
    if a.mech:
        return judge_mech()
    if a.wf_rebase_plan:
        return rebase_plan_report()
    if a.wf_rebase_judge:
        return rebase_judge()
    if a.wf_rebase_mini:
        return rebase_mini(workers, a.local_workers)
    if a.wf_rebase:
        return rebase_run(a.campaigns, a.folds, workers, a.local_workers,
                          batched=batched)
    if a.wf_judge:
        return wf_judge(a.wf_secs, a.rebased)
    if a.wf_mini:
        # мини - одна кампания и один фолд: пачки быть не может по построению,
        # и путь обязан остаться прежним байт в байт (workers = МЕСТНЫЕ слоты)
        return wf_run(a.wf_secs, True, workers, campaigns=["T58_EURGBP"],
                      folds=["fold0"], batched=False)
    if a.wf_remote:
        # СЫРОЙ a.workers, а не разрешённый: в пачечном режиме это потолок
        # ФЕРМЫ (умолчание WF_BATCH_WORKERS), в последовательном - местные
        # воркеры (умолчание WORKERS_DEFAULT). Одно имя, два адресата -
        # умолчание выбирает wf_run, когда режим уже известен.
        return wf_run(a.wf_secs, True, a.workers, campaigns=a.campaigns,
                      folds=a.folds, batched=batched,
                      local_workers=a.local_workers)
    if a.remote or a.local:
        remote = bool(a.remote)
        rc = sweep(ladder_specs(), t163.out_dir, t163.CONFIGS, remote,
                   workers, need_shape=False, label="ЛЕСЕНКА")
        if rc:
            return rc
        rc = sweep(paid_specs(), mech_out, t163.CONFIGS[:MECH_CONFIGS], remote,
                   workers, need_shape=True, label="МЕХАНИЗМ")
        judge_ladder()
        judge_mech()
        return rc
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
