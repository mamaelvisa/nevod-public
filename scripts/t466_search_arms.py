# -*- coding: utf-8 -*-
"""T-466: searcher against reward - peak, plateau, forest, random, worst year, genetic.

WHY. Operator 25.09: "стоит ли доверить поиск лучших параметров сеток ... random forest или
другой архитектуре?" and, on the answer that a stronger searcher overfits harder: "а если
целью поставить не поиск выброса, а робастного плато? Это же вопрос настройки
вознаграждения". Measured before (CLAUDE.md, ranking rule): a leg's GEOMETRY ranking does not
transfer between halves of the window, often it inverts (T-274, T-464). This instrument puts
the question to six arms under an EQUAL budget in RUNS - an arm whose reward costs several
runs per candidate simply sees fewer candidates, which is the honest price of machine time.

LEGS - the mother's basket legs by ROLE, not by any metric: NZDCHF (thin ice, T-463), USDJPY
(core, the widest champion gap of the basket, T-452), GBPCAD (the basket's only coin flip,
T-452: champion 1.01x the runner-up).
SPACE - the champion's geometry, both sides: grid step, take, multiplier start and span, lot
factor, knees (12 fields); invalid combinations are refused by the EA's own rules
(t463_worst_case.validate) before any run is spent.
ARMS (reward = income per piggy floor, t411 judge_card; stopped out = PENALTY):
  peak       TPE on one run in the base world (pad 0.3) - what the campaigns do;
  plateau    TPE on the WORST of four runs: candidate at 0.3 and +2 pips, two random one-step
             neighbours at 0.3 - 8 candidates for the budget;
  forest     31 random configs, a random forest fitted on them, the pick = argmax of the
             forest's (tree-averaged) prediction over 20000 random valid configs, 1 run for it;
  random     32 random configs, pick the best - the control built exactly like the others;
  worstyear  TPE on the worse of the two 12-month slices of the half (slice income over the
             half's piggy floor) - time robustness instead of the sum;
  genetic    Optuna's NSGA-II sampler as a plain GA (population 8, 4 generations). Not the binary
             BGA of mql5 article 14040 - the same family of searcher, named as such.
JUDGEMENT. Search on half A, judge on B, and the other way round. EVERY candidate of every arm is
re-run on the judging half with the arm's own reward (plateau: the same neighbours) - that gives
each arm's ranking transfer (rank_signal: ranking allowed at rho above 0.4 and drift below spread).
The picks are compared on the judging half PAIRWISE against the random arm's pick (the comparator
built on the same half, CLAUDE.md), income and floor apart, trades, and again at +2 pips. The
champion on the judging half is a reference only: it was chosen on the whole window.

    python -X utf8 scripts/t466_search_arms.py --plan
    python -X utf8 scripts/t466_search_arms.py --mini            # NZDCHF, half A, every arm tiny
    python -X utf8 scripts/t466_search_arms.py --judge-mini
    python -X utf8 scripts/t466_search_arms.py --search          # all legs, both halves
    python -X utf8 scripts/t466_search_arms.py --cross
    python -X utf8 scripts/t466_search_arms.py --report
    python -X utf8 scripts/t466_search_arms.py --self-test
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import os
import random
import sys
import time
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
CATALOG = os.path.join(ROOT, "run_catalog", "T466_SEARCH_ARMS")
MANIFEST_DIR = os.path.join(CATALOG, "_manifest")
DB = os.path.join(ROOT, "logs", "t466_optuna.db")
LOCK = os.path.join(ROOT, "logs", "t466_search_arms.lock")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T466_search_arms.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T466_search_arms.json")

LEGS = ("NZDCHF", "USDJPY", "GBPCAD")
ROLE = {"NZDCHF": "тонкий лёд T-463", "USDJPY": "ядро, отрыв 2.19x T-452", "GBPCAD": "монетка T-452"}
HALVES = {"A": ("2022-06-01", "2024-06-30"), "B": ("2024-07-01", "2026-07-15")}
OTHER = {"A": "B", "B": "A"}
SLICES = {"A": ("2022-06-01", "2023-06-01", "2024-06-30"), "B": ("2024-07-01", "2025-07-01", "2026-07-15")}
BASE_PAD, PLUS2_PAD = 0.3, 2.3
TAG_PAD = {"b": BASE_PAD, "p2": PLUS2_PAD, "n1": BASE_PAD, "n2": BASE_PAD}
SIDES = ("buy", "sell")
ARMS = ("peak", "plateau", "forest", "random", "worstyear", "genetic")
ARM_NAME = {"peak": "пик (TPE)", "plateau": "плато (TPE)", "forest": "лес-суррогат", "random": "случайная",
            "worstyear": "худший год (TPE)", "genetic": "генетический"}
RUNS_PER_TRIAL = {"plateau": 4}
BUDGET = 32
BATCH_RUNS = 8
STARTUP = 8
FOREST_POOL = 20000
PENALTY = -5.0
TIE = 0.05
SEED = 466
MEM_FLOOR_MB = 11000
LOCK_BUSY = 3
KNOBS = ("grid_step_base_pips", "take_proffit_base_pips", "mult_start_base", "mult_stop_base",
         "multi_lots_factor_base", "max_open_orders_base")


# ------------------------------------------------------------------ space

def ranges(champ: dict) -> dict:
    """Per side: the range each geometry knob is searched in, around the champion."""
    out = {}
    for sd in SIDES:
        st = int(champ["grid_step_base_pips_%s" % sd])
        tp = int(champ["take_proffit_base_pips_%s" % sd])
        out[sd] = {"step": (max(3, st // 2), max(4, 2 * st)), "tp": (max(3, tp // 2), max(4, 2 * tp)),
                   "mstart": (2, 10), "mspan": (0, 12), "lots": (1.0, 3.0), "knees": (8, 15)}
    return out


#: fields that are not searched but must follow the searched ones to stay inside the EA's
#: OnInit rules (t463_worst_case.validate): a level-2 start is 0 or deeper than its level-1
#: start and not deeper than the last knee. Measured 27.09 before the long run: without the
#: repair only 4-9% of random configs were valid, and the genetic arm's population of 8 had
#: almost nothing to breed from.
DEPENDENT = ("multi_lots_level2_start_base", "grid_level2_start_base")


def params_to_cfg(champ: dict, p: dict) -> dict:
    """{'buy.step': .., ...} -> a full config: the champion's with the 12 searched fields
    replaced and the dependent level-2 starts repaired with the champion's own offsets."""
    cfg = dict(champ)
    for sd in SIDES:
        knees = int(p["%s.knees" % sd])
        ms = min(max(2, int(p["%s.mstart" % sd])), knees)
        cfg["grid_step_base_pips_%s" % sd] = int(p["%s.step" % sd])
        cfg["take_proffit_base_pips_%s" % sd] = int(p["%s.tp" % sd])
        cfg["mult_start_base_%s" % sd] = ms
        cfg["mult_stop_base_%s" % sd] = min(knees, ms + int(p["%s.mspan" % sd]))
        cfg["multi_lots_factor_base_%s" % sd] = round(float(p["%s.lots" % sd]), 2)
        cfg["max_open_orders_base_%s" % sd] = knees
        c_ms = int(champ.get("mult_start_base_%s" % sd) or 0)
        c_ml2 = int(champ.get("multi_lots_level2_start_base_%s" % sd) or 0)
        if c_ml2:
            ml2 = ms + max(1, c_ml2 - c_ms)
            cfg["multi_lots_level2_start_base_%s" % sd] = ml2 if ml2 <= knees else (knees if knees > ms else 0)
        gl = int(champ.get("grid_level_base_%s" % sd) or 0)
        gl2 = int(champ.get("grid_level2_start_base_%s" % sd) or 0)
        if gl2:
            cfg["grid_level2_start_base_%s" % sd] = gl2 if gl2 <= knees else (knees if 0 < gl < knees else 0)
    return cfg


def suggest(trial, rg: dict) -> dict:
    p = {}
    for sd in SIDES:
        r = rg[sd]
        p["%s.step" % sd] = trial.suggest_int("%s.step" % sd, *r["step"])
        p["%s.tp" % sd] = trial.suggest_int("%s.tp" % sd, *r["tp"])
        p["%s.mstart" % sd] = trial.suggest_int("%s.mstart" % sd, *r["mstart"])
        p["%s.mspan" % sd] = trial.suggest_int("%s.mspan" % sd, *r["mspan"])
        p["%s.lots" % sd] = trial.suggest_float("%s.lots" % sd, r["lots"][0], r["lots"][1], step=0.05)
        p["%s.knees" % sd] = trial.suggest_int("%s.knees" % sd, *r["knees"])
    return p


def random_params(rng: random.Random, rg: dict) -> dict:
    p = {}
    for sd in SIDES:
        r = rg[sd]
        for k in ("step", "tp", "mstart", "mspan", "knees"):
            p["%s.%s" % (sd, k)] = rng.randint(*r[k])
        p["%s.lots" % sd] = round(r["lots"][0] + 0.05 * rng.randint(0, int(round((r["lots"][1] - r["lots"][0]) / 0.05))), 2)
    return p


def vector(p: dict) -> list:
    return [float(p["%s.%s" % (sd, k)]) for sd in SIDES for k in ("step", "tp", "mstart", "mspan", "lots", "knees")]


def neighbour(p: dict, rg: dict, rng: random.Random) -> dict:
    """One random knob of one random side moved by one step (lots by 0.05), inside its range."""
    for _ in range(50):
        q = dict(p)
        sd = rng.choice(SIDES)
        k = rng.choice(("step", "tp", "mstart", "mspan", "lots", "knees"))
        name = "%s.%s" % (sd, k)
        lo, hi = rg[sd][k]
        d = rng.choice((-1, 1))
        v = round(q[name] + d * (0.05 if k == "lots" else 1), 2)
        if lo <= v <= hi:
            q[name] = v if k == "lots" else int(v)
            return q
    return dict(p)


def validate(sym: str, cfg: dict) -> list:
    import t463_worst_case as W
    return W.validate(sym, cfg)


def champion_cfg(sym: str) -> dict:
    import t464_tp_speed as T
    return T.champion_cfg(sym)            # the passport config, pad 0.3


def champion_params(champ: dict) -> dict:
    p = {}
    for sd in SIDES:
        ms = int(champ["mult_start_base_%s" % sd])
        p.update({"%s.step" % sd: int(champ["grid_step_base_pips_%s" % sd]),
                  "%s.tp" % sd: int(champ["take_proffit_base_pips_%s" % sd]),
                  "%s.mstart" % sd: ms,
                  "%s.mspan" % sd: max(0, int(champ["mult_stop_base_%s" % sd]) - ms),
                  "%s.lots" % sd: round(float(champ["multi_lots_factor_base_%s" % sd]), 2),
                  "%s.knees" % sd: int(champ["max_open_orders_base_%s" % sd])})
    return p


# ------------------------------------------------------------------ measures

def ts(day: str) -> float:
    return dt.datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=dt.timezone.utc).timestamp()


def metrics(card: dict) -> dict:
    import t464_tp_speed as T
    return T.card_metrics(card)


def roc(x: dict):
    if x is None:
        return None
    if x.get("stopped"):
        return PENALTY
    if x.get("income") is None or not x.get("floor_piggy"):
        return None
    return x["income"] / x["floor_piggy"]


def slice_incomes(card: dict, edges) -> list:
    """Income inside each slice: closed-cycle profit by close time plus the change of the
    total floating (long plus short, hourly curves) between the slice edges."""
    pl = card.get("payload") or {}
    hc = pl.get("hourly_curves") or {}
    ep = (hc.get("long") or {}).get("hour_epoch") or []
    import closed_hours as CH                      # T-525: a slice edge on a closed hour must see the standing floating (T-522), so a closed hour carries the last live value
    tot = CH.sum_sides((hc.get("long") or {}).get("floating_close"), (hc.get("short") or {}).get("floating_close"), len(ep))

    def floating_at(t):
        v = 0.0
        for e, f in zip(ep, tot):
            if e > t:
                break
            v = f
        return v
    marks = [ts(e) for e in edges]
    out = []
    for a, b in zip(marks, marks[1:]):
        closed = 0.0
        for c in pl.get("cycles") or []:
            if not c.get("closed") or not c.get("close_time"):
                continue
            t = dt.datetime.strptime(str(c["close_time"])[:19].replace("T", " "),
                                     "%Y-%m-%d %H:%M:%S").replace(tzinfo=dt.timezone.utc).timestamp()
            if a <= t < b:
                closed += float(c.get("profit") or 0.0)
        out.append(closed + floating_at(b) - floating_at(a))
    return out


def reward(arm: str, cards: dict, half: str):
    """The arm's own reward from its runs {tag: card} on one half; None = cannot be computed."""
    if arm == "plateau":
        if not all(t in cards for t in ("b", "p2", "n1", "n2")):
            return None
        vals = [roc(metrics(cards[t])) for t in ("b", "p2", "n1", "n2")]
        return None if any(v is None for v in vals) else min(vals)
    if "b" not in cards:
        return None
    x = metrics(cards["b"])
    if arm == "worstyear":
        if x.get("stopped"):
            return PENALTY
        if not x.get("floor_piggy"):
            return None
        return min(slice_incomes(cards["b"], SLICES[half])) / x["floor_piggy"]
    return roc(x)


# ------------------------------------------------------------------ farm

def key_of(sym, arm, sel_half, number, tag, run_half, study_tag="") -> str:
    return "%s__%s%s__%s__t%03d__%s__%s" % (sym, arm, study_tag, sel_half, number, tag, run_half)


def champ_key(sym, run_half, tag) -> str:
    return "%s__champ__%s__%s" % (sym, run_half, tag)


DISK_TRIES, DISK_WAIT_S = 12, 300


def wait_for_disk(measure, tries: int = DISK_TRIES, wait_s: float = DISK_WAIT_S, sleep=time.sleep) -> dict:
    """The farm disk guard, with patience. 27.09 the T-464 chain was refused twice in 15 minutes
    and passed on the third try: free space on /data swings by 10-16 GB while other experiments'
    jobs build and drop their tape copies, and the guard (sized for the 4-year window) asks for
    more than a half-window run needs. A refusal is a reason to wait, not to end a night's search;
    only a refusal that holds for an hour stops it."""
    for i in range(tries):
        disk = measure()
        if disk.get("ok"):
            return disk
        print("[t466] места на ферме мало (останется %s ГБ), жду %d с, попытка %d из %d" % (
            disk.get("left_gb"), wait_s, i + 1, tries), flush=True)
        if i < tries - 1:
            sleep(wait_s)
    raise SystemExit("[t466] места на ферме не хватает час подряд: %s" % disk.get("missing"))


def dispatch(jobs: dict, half: str, slots: int) -> int:
    """One half's jobs to the farm; a repeated dispatch skips the cards that exist."""
    if not jobs:
        return 0
    import t463_worst_case as W
    from python_bridge.study import dispatch_multi_symbol, study_exit
    from python_bridge.fleet_policy import mem_per_worker_for
    d0, d1 = HALVES[half]
    syms = sorted({s for s, _c in jobs.values()})
    wait_for_disk(lambda: W.farm_disk(syms, [BASE_PAD, PLUS2_PAD]))
    # a family of its own per dispatch: the pool learns memory ceilings per family (T-471)
    study = "t466u%s%d" % (half, int(time.time()) % 1000000)
    res, fail = dispatch_multi_symbol(
        study, jobs, d0, d1, W.passport_flags(), CATALOG, remote_max_workers=slots,
        mem_per_worker_mb=max([MEM_FLOOR_MB] + [mem_per_worker_for(s, d0, d1) for s in syms]),
        job_timeout=10800, allow_local_fallback=False)
    return study_exit(study, res, fail)


def read_cards(keys) -> dict:
    from python_bridge.catalog import cardfile
    want = set(keys)
    out = {}
    if not os.path.isdir(CATALOG):
        return out
    for p in cardfile.card_paths(CATALOG):
        k = os.path.basename(p).split(".")[0]
        if k in want:
            out[k] = cardfile.read_json(p)
    return out


def manifest_gate(legs) -> None:
    """T-320: an arm differs from the champion only in the declared geometry and the pad."""
    import experiment_manifest as EM
    lever = (["%s_%s" % (k, sd) for k in KNOBS for sd in SIDES] + ["%s_%s" % (k, sd) for k in DEPENDENT
                                                                         for sd in SIDES] + ["spread_pad_pips"])
    rng = random.Random(SEED)
    for sym in legs:
        champ = champion_cfg(sym)
        rg = ranges(champ)
        for _ in range(200):
            arm = params_to_cfg(champ, random_params(rng, rg))
            if not validate(sym, arm):
                break
        arm["spread_pad_pips"] = PLUS2_PAD
        os.makedirs(MANIFEST_DIR, exist_ok=True)
        EM.check_or_die(dict(champ, symbol=sym), dict(arm, symbol=sym), lever, mode="refuse", task="T-466",
                        legs=list(legs), legs_measure=("ноги корзины матери по роли: тонкий лёд T-463 (NZDCHF), "
                                                       "ядро с наибольшим отрывом T-452 (USDJPY), единственная "
                                                       "монетка корзины T-452 (GBPCAD) - не по метрике"),
                        catalog=CATALOG, out=os.path.join(MANIFEST_DIR, "experiment_%s.json" % sym))


# ------------------------------------------------------------------ search

def study_seed(name: str) -> int:
    return SEED + zlib.crc32(name.encode()) % 100000


def open_study(sym, arm, half, study_tag=""):
    import optuna
    optuna.logging.set_verbosity(optuna.logging.WARNING)
    name = "t466_%s_%s%s_%s" % (sym, arm, study_tag, half)
    seed = study_seed(name)
    if arm in ("peak", "plateau", "worstyear"):
        sampler = optuna.samplers.TPESampler(seed=seed, n_startup_trials=STARTUP, multivariate=True,
                                             group=True, constant_liar=True)
    elif arm == "genetic":
        sampler = optuna.samplers.NSGAIISampler(population_size=8, seed=seed)
    else:
        sampler = optuna.samplers.RandomSampler(seed=seed)
    return optuna.create_study(study_name=name, direction="maximize", sampler=sampler,
                               storage="sqlite:///" + DB.replace(os.sep, "/"), load_if_exists=True)


def runs_used(st) -> int:
    import optuna
    per = int(st.user_attrs.get("runs_per_trial", 1))
    return sum(per for t in st.get_trials(deepcopy=False)
               if t.state in (optuna.trial.TrialState.COMPLETE, optuna.trial.TrialState.FAIL)
               and t.user_attrs.get("dispatched"))


def forest_pick(st, sym: str, champ: dict, rg: dict) -> dict:
    """The forest arm's pick: argmax of a random forest's prediction over a random valid pool."""
    import numpy as np
    import optuna
    from sklearn.ensemble import RandomForestRegressor
    done = [t for t in st.get_trials(deepcopy=False) if t.state == optuna.trial.TrialState.COMPLETE]
    X = np.array([vector(t.params) for t in done])
    y = np.array([t.value for t in done])
    rf = RandomForestRegressor(n_estimators=300, min_samples_leaf=2, random_state=SEED, n_jobs=2).fit(X, y)
    rng = random.Random(study_seed(st.study_name) + 1)
    pool = []
    while len(pool) < FOREST_POOL:
        p = random_params(rng, rg)
        if not validate(sym, params_to_cfg(champ, p)):
            pool.append(p)
    pred = rf.predict(np.array([vector(p) for p in pool]))
    best = int(pred.argmax())
    st.set_user_attr("forest_pred", float(pred[best]))
    return pool[best]


def plan_trial_jobs(arm, sym, champ, rg, p, number, sel_half, run_half, study_tag, rng) -> tuple:
    """{key: (sym, cfg)} for one trial on one half, and the neighbours used (plateau)."""
    base = params_to_cfg(champ, p)
    jobs, nb = {}, {}
    tags = ("b", "p2", "n1", "n2") if arm == "plateau" else ("b",)
    for tag in tags:
        if tag in ("n1", "n2"):
            q = neighbour(p, rg, rng)
            nb[tag] = q
            cfg = params_to_cfg(champ, q)
        else:
            cfg = dict(base)
        cfg["spread_pad_pips"] = TAG_PAD[tag]
        jobs[key_of(sym, arm, sel_half, number, tag, run_half, study_tag)] = (sym, cfg)
    return jobs, nb


def search(legs=LEGS, arms=ARMS, halves=("A", "B"), budget=BUDGET, batch_runs=BATCH_RUNS, slots=14,
           study_tag="") -> int:
    import optuna
    try:
        os.makedirs(LOCK)
    except FileExistsError:
        print("[t466] замок %s занят - другой экземпляр идёт, выхожу" % LOCK, flush=True)
        return LOCK_BUSY
    try:
        manifest_gate(legs)
        champs = {s: champion_cfg(s) for s in legs}
        rgs = {s: ranges(champs[s]) for s in legs}
        studies = {}
        for s in legs:
            for a in arms:
                for h in halves:
                    st = open_study(s, a, h, study_tag)
                    st.set_user_attr("runs_per_trial", RUNS_PER_TRIAL.get(a, 1))
                    st.set_user_attr("budget", budget)
                    studies[(s, a, h)] = st
        rnd, stuck = 0, 0
        while True:
            rnd += 1
            asked, pending = [], {}
            for (s, a, h), st in studies.items():
                per = RUNS_PER_TRIAL.get(a, 1)
                trials = st.get_trials(deepcopy=False)
                # unfinished trials of an interrupted run are dispatched again first
                for t in trials:
                    if t.state == optuna.trial.TrialState.RUNNING and t.user_attrs.get("jobs"):
                        jobs = {k: (s, v) for k, v in t.user_attrs["jobs"].items()}
                        pending.setdefault(h, {}).update(jobs)
                        asked.append(((s, a, h), optuna.trial.Trial(st, t._trial_id), list(jobs)))
                left = budget - runs_used(st) - sum(per for (sk, _tr, _k) in asked if sk == (s, a, h))
                n_new = max(0, min(batch_runs // per, left // per))
                if a == "forest":
                    done = sum(1 for t in trials if t.state == optuna.trial.TrialState.COMPLETE)
                    running = any(t.state == optuna.trial.TrialState.RUNNING for t in trials)
                    random_left = (budget - 1) - sum(1 for t in trials if t.user_attrs.get("dispatched")
                                                     and not t.user_attrs.get("forest_pick"))
                    if random_left <= 0:
                        if (not running and not any(t.user_attrs.get("forest_pick") for t in trials)
                                and done >= 2):
                            st.enqueue_trial(forest_pick(st, s, champs[s], rgs[s]),
                                             user_attrs={"forest_pick": True})
                            n_new = 1
                        else:
                            n_new = 0
                    else:
                        n_new = min(n_new, random_left)
                rng = random.Random(study_seed(st.study_name) + rnd)
                made = 0
                tries = 0
                while made < n_new and tries < 200:
                    tries += 1
                    tr = st.ask()
                    p = suggest(tr, rgs[s])
                    cfg = params_to_cfg(champs[s], p)
                    if validate(s, cfg):
                        st.tell(tr, state=optuna.trial.TrialState.FAIL)
                        continue
                    jobs, nb = plan_trial_jobs(a, s, champs[s], rgs[s], p, tr.number, h, h, study_tag, rng)
                    tr.set_user_attr("jobs", {k: c for k, (_s, c) in jobs.items()})
                    tr.set_user_attr("neighbours", nb)
                    tr.set_user_attr("dispatched", True)
                    pending.setdefault(h, {}).update(jobs)
                    asked.append(((s, a, h), tr, list(jobs)))
                    made += 1
            if not asked:
                break
            print("[t466] круг %d: попыток %d, прогонов %d" % (
                rnd, len(asked), sum(len(v) for v in pending.values())), flush=True)
            for h, jobs in pending.items():
                dispatch(jobs, h, slots)
            cards = read_cards(k for _sk, _tr, ks in asked for k in ks)
            told = 0
            for (s, a, h), tr, ks in asked:
                have = {k.split("__")[4]: cards[k] for k in ks if k in cards}
                if len(have) < len(ks):
                    continue
                r = reward(a, have, h)
                if r is None:
                    studies[(s, a, h)].tell(tr, state=optuna.trial.TrialState.FAIL)
                else:
                    tr.set_user_attr("base_metrics", metrics(have["b"]))
                    studies[(s, a, h)].tell(tr, r)
                told += 1
            stuck = stuck + 1 if told == 0 else 0
            if stuck >= 2:
                print("[t466] два круга подряд ни одной карточки - остановка", flush=True)
                return 1
    finally:
        try:
            os.rmdir(LOCK)
        except OSError:
            pass
    return 0


# ------------------------------------------------------------------ cross and judgement

def completed(st):
    import optuna
    return [t for t in st.get_trials(deepcopy=False) if t.state == optuna.trial.TrialState.COMPLETE]


def pick_of(arm: str, trials: list):
    if not trials:
        return None
    if arm == "forest":
        fp = [t for t in trials if t.user_attrs.get("forest_pick")]
        if fp:
            return fp[-1]
    # rank:ok - the arm's own choice rule is the object under test; its transfer is measured
    # by rank_signal on the same candidates and printed next to every pick
    return max(trials, key=lambda t: t.value)


def cross_jobs(legs=LEGS, arms=ARMS, halves=("A", "B"), study_tag="") -> dict:
    """Every completed trial on the other half with the same tags (plateau: same neighbours),
    the picks at +2 pips on the judging half, and the champion at 0.3 and +2 on both halves."""
    by_half = {}
    run_halves = sorted(set(halves) | {OTHER[h] for h in halves})
    for s in legs:
        champ = champion_cfg(s)
        for h in run_halves:
            for tag in ("b", "p2"):
                cfg = dict(champ, spread_pad_pips=TAG_PAD[tag])
                by_half.setdefault(h, {})[champ_key(s, h, tag)] = (s, cfg)
        for a in arms:
            for h in halves:
                st = open_study(s, a, h, study_tag)
                trials = completed(st)
                j = OTHER[h]
                for t in trials:
                    for k_sel, cfg in (t.user_attrs.get("jobs") or {}).items():
                        tag = k_sel.split("__")[4]
                        by_half.setdefault(j, {})[key_of(s, a, h, t.number, tag, j, study_tag)] = (s, cfg)
                pk = pick_of(a, trials)
                if pk is not None and a != "plateau":
                    cfg = dict(params_to_cfg(champ, pk.params), spread_pad_pips=PLUS2_PAD)
                    by_half.setdefault(j, {})[key_of(s, a, h, pk.number, "p2", j, study_tag)] = (s, cfg)
    return by_half


def cross(legs=LEGS, arms=ARMS, halves=("A", "B"), slots=14, study_tag="") -> int:
    worst = 0
    for h, jobs in cross_jobs(legs, arms, halves, study_tag).items():
        print("[t466] перекрёстный прогон на половине %s: %d" % (h, len(jobs)), flush=True)
        worst = max(worst, dispatch(jobs, h, slots))
    return worst


def collect(legs=LEGS, arms=ARMS, halves=("A", "B"), study_tag="") -> dict:
    """{(leg, arm, sel_half): rows + pick + champion references} from the studies and cards."""
    out = {}
    for s in legs:
        chc = read_cards(champ_key(s, h, tag) for h in halves for tag in ("b", "p2"))
        for a in arms:
            for h in halves:
                j = OTHER[h]
                st = open_study(s, a, h, study_tag)
                trials = completed(st)
                keys = {}
                for t in trials:
                    for k_sel in (t.user_attrs.get("jobs") or {}):
                        tag = k_sel.split("__")[4]
                        keys[(t.number, tag)] = key_of(s, a, h, t.number, tag, j, study_tag)
                pk = pick_of(a, trials)
                if pk is not None:
                    keys[(pk.number, "p2j")] = key_of(s, a, h, pk.number, "p2", j, study_tag)
                cards = read_cards(keys.values())
                rows = []
                for t in trials:
                    got = {tag: cards[k] for (n, tag), k in keys.items() if n == t.number and tag != "p2j"
                           and k in cards}
                    rj = reward(a, got, j)
                    bj = metrics(got["b"]) if "b" in got else None
                    rows.append({"trial": t.number, "sel": t.value, "judge": rj, "base_judge": bj,
                                 "base_sel": t.user_attrs.get("base_metrics")})
                pick = None
                if pk is not None:
                    row = next(r for r in rows if r["trial"] == pk.number)
                    p2k = keys.get((pk.number, "p2j")) if a != "plateau" else keys.get((pk.number, "p2"))
                    p2 = metrics(cards[p2k]) if p2k and p2k in cards else None
                    pick = dict(row, p2_judge=p2, params=pk.params, key_judge=keys.get((pk.number, "b")))
                out[(s, a, h)] = {"rows": rows, "pick": pick, "runs": runs_used(st),
                                  "champ_judge": metrics(chc[champ_key(s, j, "b")]) if champ_key(s, j, "b") in chc else None,
                                  "champ_judge_p2": metrics(chc[champ_key(s, j, "p2")]) if champ_key(s, j, "p2") in chc else None,
                                  "champ_key": champ_key(s, j, "b")}
    return out


def versus(x, ctl) -> str:
    """Pairwise on the judging half by income per piggy floor: ВЫИГРАЛ / НИЧЬЯ / ПРОИГРАЛ."""
    a, b = roc(x), roc(ctl)
    if a is None or b is None:
        return "НЕТ ДАННЫХ"
    if a > b + TIE * abs(b):
        return "ВЫИГРАЛ"
    if a < b - TIE * abs(b):
        return "ПРОИГРАЛ"
    return "НИЧЬЯ"


def judge(data: dict, legs=LEGS, arms=ARMS, halves=("A", "B")) -> dict:
    import rank_signal as RS
    res = {}
    for s in legs:
        for h in halves:
            ctl = (data.get((s, "random", h)) or {}).get("pick")
            for a in arms:
                d = data.get((s, a, h))
                if not d:
                    continue
                rows = [r for r in d["rows"] if r["sel"] is not None and r["judge"] is not None]
                rk = RS.signal([r["sel"] for r in rows], [r["judge"] for r in rows],
                               "%s %s %s->%s" % (s, a, h, OTHER[h])) if len(rows) >= 3 else {"verdict": "мало точек"}
                pk = d["pick"]
                res[(s, a, h)] = {
                    "rank": rk, "n": len(d["rows"]), "runs": d["runs"], "pick": pk,
                    "vs_random": versus(pk and pk["base_judge"], ctl and ctl["base_judge"]) if a != "random" else "-",
                    "vs_random_p2": versus(pk and pk.get("p2_judge"), ctl and ctl.get("p2_judge")) if a != "random" else "-",
                    "vs_champion": versus(pk and pk["base_judge"], d["champ_judge"])}
    return res


def _f(x, fmt="%.2f"):
    return "-" if x is None else fmt % x


def render(data: dict, verdicts: dict, legs=LEGS, arms=ARMS, halves=("A", "B")) -> list:
    from provenance import stamp
    L = ["T-466: ИСКАТЕЛЬ ПРОТИВ НАГРАДЫ - ПИК, ПЛАТО, ЛЕС, СЛУЧАЙ, ХУДШИЙ ГОД, ГЕНЕТИКА",
         stamp(profile="лента robo, флаги паспортной кампании T-215, надбавка 0.3 (+2 = 2.3)",
               window="A %s..%s, B %s..%s" % (HALVES["A"] + HALVES["B"]),
               units={"награда": "доход на единицу пола копилкой (t411 judge_card), стоп-аут = %.0f" % PENALTY,
                      "деньги": "USD, депозит 90000", "бюджет": "%d прогонов на руку, ногу и половину" % BUDGET},
               source="run_catalog/T466_SEARCH_ARMS, logs/t466_optuna.db"),
         "НОГИ по роли (не по метрике): " + ", ".join("%s - %s" % (s, ROLE[s]) for s in legs),
         "РУКИ: " + "; ".join("%s" % ARM_NAME[a] for a in arms) + ". Генетическая - NSGA-II Optuna как",
         "обычный ГА (популяция 8), НЕ бинарный BGA статьи mql5 14040: тот же класс искателя.",
         "СУД: каждая попытка - на другой половине с наградой своей руки; выбор руки - против выбора",
         "случайной руки на той же половине (соперник построен так же), доход и пол раздельно, сделки.",
         ""]
    tally = {a: {} for a in arms}
    allowed = {a: 0 for a in arms}
    for s in legs:
        for h in halves:
            L.append("%s (%s), поиск на %s, суд на %s:" % (s, ROLE[s], h, OTHER[h]))
            L.append("  %-18s %5s %5s %7s %7s %-26s | %7s %8s %7s %6s %7s | %-10s %-10s" % (
                "рука", "канд.", "прог.", "rho", "дрейф", "перенос ранжирования", "выбор:A", "доход", "пол",
                "сделок", "на +2", "против сл.", "на +2"))
            for a in arms:
                v = verdicts.get((s, a, h))
                if not v:
                    continue
                rk, pk = v["rank"], v["pick"] or {}
                bj = pk.get("base_judge") or {}
                allowed[a] += bool(rk.get("allowed"))
                if a != "random":
                    tally[a][v["vs_random"]] = tally[a].get(v["vs_random"], 0) + 1
                L.append("  %-18s %5d %5d %7s %7s %-26s | %7s %8s %7s %6s %7s | %-10s %-10s" % (
                    ARM_NAME[a], v["n"], v["runs"], _f(rk.get("rho"), "%+.2f"), _f(rk.get("ratio")),
                    str(rk.get("verdict"))[:26], _f(pk.get("sel")), _f(bj.get("income"), "%.0f"),
                    _f(bj.get("floor_piggy"), "%.0f"), bj.get("trades", "-"), _f(roc(pk.get("p2_judge"))),
                    v["vs_random"], v["vs_random_p2"]))
            d = data.get((s, "random", h)) or {}
            cj = d.get("champ_judge") or {}
            L.append("  %-18s чемпион на половине суда (ориентир, выбран на всём окне): доход %s, пол %s, "
                     "сделок %s, награда %s, на +2 %s" % ("", _f(cj.get("income"), "%.0f"),
                                                          _f(cj.get("floor_piggy"), "%.0f"), cj.get("trades", "-"),
                                                          _f(roc(cj)), _f(roc(d.get("champ_judge_p2")))))
            L.append("")
    L.append("ИТОГ ПО РУКАМ (%d пар нога-направление): перенос ранжирования пригоден / выбор против "
             "случайной руки на половине суда (выиграл-ничья-проиграл)" % (len(legs) * len(halves)))
    for a in arms:
        t = tally[a]
        L.append("  %-18s ранжирование пригодно %d из %d; %s" % (
            ARM_NAME[a], allowed[a], len(legs) * len(halves),
            "-" if a == "random" else "%d-%d-%d" % (t.get("ВЫИГРАЛ", 0), t.get("НИЧЬЯ", 0), t.get("ПРОИГРАЛ", 0))))
    L += ["", "ЧИТАТЬ ТАК: награда - доход на единицу пола копилкой на половине; rho и дрейф к разбросу -",
          "перенос порядка кандидатов руки с половины поиска на половину суда (rank_signal); ничья - в",
          "пределах 5%. Руки с дорогой наградой видят меньше кандидатов - это цена машинного времени."]
    return L


def verdict_tables(data: dict, legs=LEGS, arms=ARMS, halves=("A", "B")) -> list:
    """The project's paired tables on the judging half: the random arm's pick is the control."""
    from verdict_table import render as vt_render
    out = []
    for s in legs:
        for h in halves:
            ctl = (data.get((s, "random", h)) or {}).get("pick")
            if not ctl or not ctl.get("key_judge"):
                continue
            keys = [ctl["key_judge"]] + [((data.get((s, a, h)) or {}).get("pick") or {}).get("key_judge")
                                         for a in arms if a != "random"]
            cards = read_cards([k for k in keys if k])
            if ctl["key_judge"] not in cards:
                continue
            rows = [("control", cards[ctl["key_judge"]]["payload"]["metrics"],
                     cards[ctl["key_judge"]]["payload"].get("cycles") or [])]
            for a, k in zip([a for a in arms if a != "random"], keys[1:]):
                if k and k in cards:
                    pl = cards[k]["payload"]
                    rows.append((ARM_NAME[a], pl["metrics"], pl.get("cycles") or []))
            j = OTHER[h]
            out.append(vt_render(rows, date_to=HALVES[j][1], deposit=90000.0,
                                 title="%s: поиск на %s, суд на %s, контроль = выбор случайной руки" % (s, h, j),
                                 cards=[cards[k] for k in keys if k and k in cards]))
    return out


def report(study_tag="") -> int:
    data = collect(study_tag=study_tag)
    verdicts = judge(data)
    lines = render(data, verdicts) + ["", "ТАБЛИЦЫ ПО ПРАВИЛУ ПРОЕКТА (verdict_table):"] + verdict_tables(data)
    io.open(OUT_TXT, "w", encoding="utf-8", newline=NL).write(NL.join(lines) + NL)
    io.open(OUT_JSON, "w", encoding="utf-8").write(json.dumps(
        {"%s|%s|%s" % k: {"rank": v["rank"], "vs_random": v["vs_random"], "vs_random_p2": v["vs_random_p2"],
                          "vs_champion": v["vs_champion"], "runs": v["runs"], "n": v["n"],
                          "pick": {kk: vv for kk, vv in (v["pick"] or {}).items() if kk != "params"}}
         for k, v in verdicts.items()}, ensure_ascii=False, indent=1, default=str))
    print(NL.join(lines))
    return 0


# ------------------------------------------------------------------ mini-run

MINI_TAG = "_mini2"   # 27.09: rerun after the dependent-field repair (the first mini used "_mini")
MINI_BUDGET = {"peak": 2, "plateau": 4, "forest": 3, "random": 2, "worstyear": 2, "genetic": 2}


def mini(slots: int = 4) -> int:
    """NZDCHF, half A, every arm with a tiny budget (plateau: one candidate = 4 runs; forest: two
    random configs and its pick), then the cross runs of the same trials on half B."""
    worst = 0
    for a in ARMS:
        worst = max(worst, search(("NZDCHF",), arms=(a,), halves=("A",), budget=MINI_BUDGET[a],
                                  batch_runs=MINI_BUDGET[a], slots=slots, study_tag=MINI_TAG))
    worst = max(worst, cross(("NZDCHF",), halves=("A",), slots=slots, study_tag=MINI_TAG))
    return worst


def judge_mini() -> int:
    data = collect(("NZDCHF",), halves=("A",), study_tag=MINI_TAG)
    bad = []
    for a in ARMS:
        d = data.get(("NZDCHF", a, "A"))
        if not d or not d["rows"]:
            bad.append("%s: законченных попыток нет" % a)
            continue
        print("   %-18s попыток %d, прогонов %d, награды на A: %s, на B: %s" % (
            ARM_NAME[a], len(d["rows"]), d["runs"],
            ", ".join(_f(r["sel"]) for r in d["rows"]), ", ".join(_f(r["judge"]) for r in d["rows"])))
        if d["runs"] != MINI_BUDGET[a]:
            bad.append("%s: прогонов %d вместо бюджета %d" % (a, d["runs"], MINI_BUDGET[a]))
        if any(r["judge"] is None for r in d["rows"]):
            bad.append("%s: награда на половине суда не посчитана" % a)
    # the plateau reward must really come from four DIFFERENT runs
    import optuna
    st = open_study("NZDCHF", "plateau", "A", MINI_TAG)
    for t in completed(st):
        keys = list((t.user_attrs.get("jobs") or {}).keys())
        cards = read_cards(keys)
        vals = sorted({round(roc(metrics(c)) or 0.0, 6) for c in cards.values()})
        pads = sorted({metrics(c).get("pad_seen") for c in cards.values()})
        print("   плато, попытка %d: 4 прогона, награды %s, надбавки %s, итог %.4f" % (
            t.number, vals, pads, t.value))
        if len(cards) != 4 or len(vals) < 2 or pads != [BASE_PAD, PLUS2_PAD]:
            bad.append("плато: облако не из четырёх разных прогонов с надбавками 0.3 и 2.3")
    st = open_study("NZDCHF", "forest", "A", MINI_TAG)
    if not any(t.user_attrs.get("forest_pick") for t in completed(st)):
        bad.append("лес: выбора по предсказанию нет")
    st = open_study("NZDCHF", "worstyear", "A", MINI_TAG)
    for t in completed(st)[:1]:
        c = read_cards([k for k in (t.user_attrs.get("jobs") or {})])
        for card in c.values():
            print("   худший год, попытка %d: доход по срезам A %s" % (
                t.number, ["%.0f" % v for v in slice_incomes(card, SLICES["A"])]))
    for x in bad:
        print("   !! " + x)
    print("[t466] мини-прогон: %s" % ("СУД ПРОЙДЕН" if not bad else "СУД НЕ ПРОЙДЕН"))
    return 0 if not bad else 1


# ------------------------------------------------------------------ self-test

def self_test() -> int:
    import optuna
    optuna.logging.set_verbosity(optuna.logging.WARNING)
    champ = {}
    for sd, (st_, tp, ms, mstop, lots, kn) in (("buy", (8, 12, 3, 5, 2.17, 15)), ("sell", (28, 38, 7, 9, 1.57, 15))):
        champ.update({"grid_step_base_pips_%s" % sd: st_, "take_proffit_base_pips_%s" % sd: tp,
                      "mult_start_base_%s" % sd: ms, "mult_stop_base_%s" % sd: mstop,
                      "multi_lots_factor_base_%s" % sd: lots, "max_open_orders_base_%s" % sd: kn,
                      "multi_lots_level2_start_base_%s" % sd: ms + 3, "grid_level_base_%s" % sd: 6,
                      "grid_level2_start_base_%s" % sd: 12})
    rg = ranges(champ)
    p0 = champion_params(champ)
    back = params_to_cfg(champ, p0)
    for k, v in champ.items():
        assert abs(float(back[k]) - float(v)) < 0.006, (k, back[k], v)
    rng = random.Random(1)
    for _ in range(100):
        p = random_params(rng, rg)
        for sd in SIDES:
            for k, (lo, hi) in rg[sd].items():
                assert lo <= p["%s.%s" % (sd, k)] <= hi, (k, p)
        q = neighbour(p, rg, rng)
        diff = [k for k in p if abs(float(p[k]) - float(q[k])) > 1e-9]
        assert len(diff) <= 1, diff
    assert len(vector(p0)) == 12
    # the repair keeps every level-2 start inside the rules for any knees and start
    for _ in range(300):
        c = params_to_cfg(champ, random_params(rng, rg))
        for sd in SIDES:
            K, ms = c["max_open_orders_base_%s" % sd], c["mult_start_base_%s" % sd]
            ml2, gl2 = c["multi_lots_level2_start_base_%s" % sd], c["grid_level2_start_base_%s" % sd]
            assert 2 <= ms <= K and c["mult_stop_base_%s" % sd] <= K, c
            assert ml2 == 0 or ms < ml2 <= K, (ms, ml2, K)
            assert gl2 == 0 or 6 < gl2 <= K, (gl2, K)
    # rewards: the plateau takes the worst of its four runs; stopped out is the penalty
    fake = {"b": {"income": 100.0, "floor_piggy": 50.0}, "p2": {"income": 30.0, "floor_piggy": 60.0},
            "n1": {"income": 90.0, "floor_piggy": 45.0}, "n2": {"stopped": True}}
    vals = [roc(fake[t]) for t in ("b", "p2", "n1", "n2")]
    assert vals == [2.0, 0.5, 2.0, PENALTY], vals
    assert roc({"income": 1.0}) is None
    # slice incomes: closed cycles by close time plus the change of the floating between edges
    e0 = ts("2022-06-01")
    card = {"payload": {"hourly_curves": {"long": {"hour_epoch": [e0, e0 + 3600 * 24 * 300, ts("2024-06-30")],
                                                   "floating_close": [0.0, -30.0, 0.0]},
                                          "short": {"floating_close": [0.0, 0.0, 0.0]}},
                        "cycles": [{"closed": True, "close_time": "2022-07-01 10:00:00", "profit": 10.0},
                                   {"closed": True, "close_time": "2024-01-01 10:00:00", "profit": 50.0},
                                   {"closed": False, "close_time": None, "profit": 0.0}]}}
    si = slice_incomes(card, SLICES["A"])
    assert [round(x, 6) for x in si] == [-20.0, 80.0], si        # 10 - 30 and 50 + 30
    # the pairwise verdict with a 5% tie band
    assert versus({"income": 110.0, "floor_piggy": 50.0}, {"income": 100.0, "floor_piggy": 50.0}) == "ВЫИГРАЛ"
    assert versus({"income": 102.0, "floor_piggy": 50.0}, {"income": 100.0, "floor_piggy": 50.0}) == "НИЧЬЯ"
    assert versus({"stopped": True}, {"income": 100.0, "floor_piggy": 50.0}) == "ПРОИГРАЛ"
    # every sampler opens and suggests inside the ranges (in-memory, no farm)
    for arm in ARMS:
        st = optuna.create_study(direction="maximize", sampler=optuna.samplers.RandomSampler(seed=2))
        tr = st.ask()
        p = suggest(tr, rg)
        assert set(p) == set(p0), sorted(set(p) ^ set(p0))
    # the genetic arm: NSGA-II on ONE objective must ask and tell like the others
    ga = optuna.create_study(direction="maximize", sampler=optuna.samplers.NSGAIISampler(population_size=8, seed=3))
    for i in range(10):
        tr = ga.ask()
        p = suggest(tr, rg)
        ga.tell(tr, float(p["buy.tp"]) - 0.1 * i)
    assert len(ga.trials) == 10 and ga.best_value is not None
    # the disk guard waits instead of ending the search, and gives up only after all tries
    seq = iter([{"ok": False, "left_gb": 20.0}, {"ok": False, "left_gb": 22.0}, {"ok": True, "left_gb": 30.0}])
    naps = []
    assert wait_for_disk(lambda: next(seq), tries=5, wait_s=1, sleep=naps.append)["left_gb"] == 30.0
    assert naps == [1, 1], naps
    try:
        wait_for_disk(lambda: {"ok": False, "left_gb": 1.0, "missing": []}, tries=2, wait_s=0, sleep=lambda _s: None)
        raise AssertionError("a guard that never passes must stop the search")
    except SystemExit:
        pass
    # budget accounting: the plateau's four runs per trial
    assert RUNS_PER_TRIAL.get("plateau") * (BUDGET // 4) == BUDGET
    assert sum(MINI_BUDGET.values()) == 15
    print("t466 self-test: OK")
    return 0


def plan() -> int:
    per_arm = {a: BUDGET for a in ARMS}
    n_search = sum(per_arm.values()) * len(LEGS) * 2
    print("T-466 план: ноги %s; рук %d; бюджет %d прогонов на руку, ногу и половину" % (
        ", ".join(LEGS), len(ARMS), BUDGET))
    print("  поиск %d прогонов, перекрёстный столько же, плюс выбор на +2 (%d) и чемпион (%d)" % (
        n_search, (len(ARMS) - 1) * len(LEGS) * 2, len(LEGS) * 2 * 2))
    print("  плато: %d кандидатов по 4 прогона; лес: %d случайных и 1 по предсказанию" % (BUDGET // 4, BUDGET - 1))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split(NL)[0])
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--judge-mini", action="store_true")
    ap.add_argument("--search", action="store_true")
    ap.add_argument("--cross", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--slots", type=int, default=14)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.plan:
        return plan()
    if a.mini:
        return mini()
    if a.judge_mini:
        return judge_mini()
    if a.search:
        return search(slots=a.slots)
    if a.cross:
        return cross(slots=a.slots)
    if a.report:
        return report()
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
