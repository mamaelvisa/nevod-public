#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-158: DOSE-RESPONSE of per-pair optimization - how many trials pay off.

THE QUESTION. Campaigns are run at 2500 trials per symbol (the V6 v2
rollout) and at 35-350 trials per fold (the walk-forward roster). T-033 and
T-152 already measured that per-pair optimization does not pay off AT ALL
against a median family (151/234 = 64.5% of folds, sums x4.1). The exact
remaining question: where does the marginal value of the search die - at 5
trials, at 25, at 250? If it dies early the campaign pipeline shrinks by one
or two orders of magnitude and the farm is freed.

THE METHOD. Take the PREFIX of the first N trials of a fold's own IS
campaign, pick the champion inside that prefix by the SAME criterion the
real driver uses, and evaluate that champion out of sample. The curve
"N against OOS quality" is the answer.

WHERE THE CHRONOLOGY COMES FROM - the source that MUST answer.
Cards do NOT carry the trial number; the campaign's `optuna_journal.log`
does, and it is the only artifact that does:
  * op_code 8 lines carry `trial_id` plus `user_attr.run_id` - this is the
    map from the campaign's own trial numbering to the card;
  * op_code 6 lines carry `state` and `datetime_complete` - the COMPLETION
    order, which differs from the creation order under parallel workers
    (measured: 148 of 153 positions differ in T3_GBPUSD/fold0). `--order
    complete` runs the whole instrument on that alternative order, so the
    answer can be shown not to depend on which of the two is meant by
    "the first N trials".
The RANKING METRIC is NOT taken from the journal's objective values: the
driver ranks by `recovery_factor` out of the fold's `registry.sqlite3`
(scripts/walk_forward.py:380, `_top_runs`), and for three campaigns the
journal's first objective is a different quantity entirely. Taking the
metric from the driver's own column is what makes the full-prefix champion
reproduce the real champion in 364 folds out of 364 - the mechanism check
that `--self-test` re-runs.

FAIRNESS BY CONSTRUCTION. Every leg on the curve - including the full-N
champion - is run FRESH by this instrument on one path with one recipe.
wf_state's stored `oos_rows` are NOT reused as curve points: they come from
walk_forward's per-side pool while this instrument dispatches interleaved,
and T-136 measured those two paths apart by up to 0.32 eff (the same reason
t033_family_pool refuses to reuse them). They are used only as an
independent CROSS-CHECK of the full-N rung, printed by --judge.

The prediction was written into docs/tasks.yaml (T-158 detail) BEFORE the
first run, per the standing rule.

    python -X utf8 scripts/t158_dose_response.py --self-test
    python -X utf8 scripts/t158_dose_response.py --plan
    python -X utf8 scripts/t158_dose_response.py --mini --remote
    python -X utf8 scripts/t158_dose_response.py --run --remote
    python -X utf8 scripts/t158_dose_response.py --judge
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sqlite3
import statistics as st
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

OUT_DIR = os.path.join(ROOT, "run_catalog", "T158_DOSE")
STATE = os.path.join(OUT_DIR, "runs.json")
DEPOSIT = 10000.0
JOB_TIMEOUT = 1800
GOLD = {"XAUUSD", "XAGUSD"}

#: WF population - folds carry 35..470 trials, so the ladder stops there.
#: The last rung is the WHOLE campaign (the real champion).
LADDER_WF = [5, 10, 25, 50, 100, 250, 10 ** 9]
#: V6 population - 2500-trial flat campaigns, the ladder the operator asked
#: about. 2500 is the whole campaign.
LADDER_V6 = [100, 250, 500, 1000, 2500]

#: V6 campaigns optimize 2025-01-01..2025-06-01; these are the four quarters
#: after it that the local tick cache covers (data runs to 2026-07-15).
V6_IS = ("2025-01-01", "2025-06-01")
V6_OOS = [("2025-06-01", "2025-09-01"), ("2025-09-01", "2025-12-01"),
          ("2025-12-01", "2026-03-01"), ("2026-03-01", "2026-06-01")]

MIN_FOLDS_JUDGE = 30      # fewer paired folds than this = refuse to judge


# ------------------------------------------------------------- chronology --

def trial_order(catalog: str, order: str = "created") -> list:
    """[run_id] in the campaign's own trial order.

    `created`  - by trial_id, the order optuna handed the trials out (ask
                 order). This is what "the first N trials" means for a
                 campaign that was simply stopped early.
    `complete` - by datetime_complete of the COMPLETE/PRUNED record. Under
                 parallel workers this reorders almost everything, so it is
                 the robustness variant, not a second opinion.
    Trials with no run_id attribute never produced a card and cannot be a
    champion, so they are absent from the list and do NOT consume a slot in
    the prefix - the prefix counts trials that actually ran."""
    jp = os.path.join(catalog, "optuna_journal.log")
    if not os.path.exists(jp):
        return []
    runid, done = {}, {}
    with open(jp, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if '"op_code":8' in line:
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                r = (d.get("user_attr") or {}).get("run_id")
                if r:
                    runid[d["trial_id"]] = str(r)
            elif '"op_code":6' in line:
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                done[d["trial_id"]] = d.get("datetime_complete") or ""
    ids = sorted(runid)
    if order == "complete":
        # trials never completed sort last, keeping their creation order
        ids.sort(key=lambda t: (done.get(t) is None, done.get(t) or "~", t))
    return [runid[t] for t in ids]


def metric_map(catalog: str) -> dict:
    """{run_id: recovery_factor} - the driver's own column and aggregation.

    Mirrors scripts/walk_forward.py `_top_runs`: MAX(recovery_factor) per
    run_id over test_runs, NULLs excluded. The param_hash dedup of _top_runs
    matters only for a top-K listing (two cards of one config would take two
    of the three slots); the argmax of a prefix is unaffected by it."""
    db = os.path.join(catalog, "registry.sqlite3")
    if not os.path.exists(db):
        return {}
    con = sqlite3.connect(db)
    out = {}
    try:
        for rid, m in con.execute(
                "SELECT run_id, MAX(recovery_factor) FROM test_runs "
                "WHERE recovery_factor IS NOT NULL GROUP BY run_id"):
            out[str(rid)] = float(m)
    except sqlite3.Error:
        return {}
    finally:
        con.close()
    return out


def prefix_champion(order: list, metric: dict, n: int):
    """(run_id, metric) - best of the FIRST N trials, or None.

    THE WHOLE MECHANISM. It reads `order[:n]` and nothing else, so a trial
    at position >= n cannot influence the answer whatever its metric is.
    --self-test proves that by rewriting the tail and re-checking."""
    best = None
    for rid in order[:max(0, int(n))]:
        v = metric.get(rid)
        if v is None:
            continue
        if best is None or v > best[1]:
            best = (rid, v)
    return best


def card_path(catalog: str, run_id: str):
    hits = cardfile.card_paths(catalog, f"*_{run_id}")
    return hits[0] if hits else None


def card_config(catalog: str, run_id: str):
    p = card_path(catalog, run_id)
    if not p:
        return None
    try:
        return cardfile.read_json(p)["config"]
    except (OSError, ValueError, KeyError):
        return None


def catalog_symbol(catalog: str):
    for p in cardfile.card_paths(catalog):
        m = re.match(r"^([A-Z]{6})_", os.path.basename(p))
        if m:
            return m.group(1)
    return None


# ------------------------------------------------------------ populations --

def wf_population(min_folds: int = 8, order: str = "created") -> list:
    """Fold records of the T-152 roster: non-gold walk-forwards with enough
    done folds, each carrying its own leak-free OOS window (the fold's IS
    ends exactly where its OOS begins, so no prefix can see the future)."""
    out = []
    for sp in sorted(glob.glob(os.path.join(ROOT, "run_catalog", "*",
                                            "wf_state.json"))):
        camp = os.path.basename(os.path.dirname(sp))
        try:
            stt = json.load(open(sp, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if ((stt.get("aggregate") or {}).get("folds_done") or 0) < min_folds:
            continue
        for fk in sorted(stt.get("folds", {}),
                         key=lambda x: int(re.sub(r"\D", "", x) or 0)):
            f = stt["folds"][fk]
            top, oos = f.get("is_top") or [], f.get("oos")
            if not top or not oos:
                continue
            cat = (f.get("catalog") or "").replace("\\", os.sep).replace("/", os.sep)
            if not os.path.isabs(cat):
                cat = os.path.join(ROOT, cat)
            sym = catalog_symbol(cat)
            if sym is None or sym in GOLD:
                continue
            ordr, met = trial_order(cat, order), metric_map(cat)
            if not ordr or not met:
                continue
            stored = {r["run_id"]: r for r in (f.get("oos_rows") or [])
                      if not r.get("error") and r.get("oos_net_liq") is not None}
            out.append({"pop": "wf", "campaign": camp, "fold": fk,
                        "symbol": sym, "catalog": cat,
                        "window": [oos[0], oos[1]], "order": ordr,
                        "metric": met, "trials": len(ordr),
                        "real_champ": top[0]["run_id"], "stored": stored,
                        "is": list(f.get("is") or []),
                        "champ_recf": round(top[0]["is_recf"], 4)})
    return _dedup_folds(out)


def _dedup_folds(recs: list) -> list:
    """Two campaigns that are the same search on the same window are ONE fold.

    Found by the mini run: REOPT_CADENCE_EURUSD_O3 and T12_RISK_EURUSD carry
    identical IS windows and identical champion recF to four decimals in
    every fold - the second is a re-run of the first under a new name, and
    its cards are fresh copies with new run_ids. Nineteen such fold pairs
    exist in the roster (234 rows, 215 distinct folds). Counted twice they
    would put a thumb on the median for whichever symbol happened to be
    re-run, so the duplicate is dropped and the loss is printed."""
    seen, out, dropped = {}, [], []
    for r in recs:
        k = (r["symbol"], tuple(r["is"]), tuple(r["window"]), r["champ_recf"])
        if k in seen:
            dropped.append(f"{r['campaign']}/{r['fold']} = {seen[k]}")
            continue
        seen[k] = f"{r['campaign']}/{r['fold']}"
        out.append(r)
    if dropped:
        print(f"дублей фолдов снято {len(dropped)} (та же кампания под другим "
              f"именем): {', '.join(dropped[:4])}"
              + (" ..." if len(dropped) > 4 else ""))
    return out


def v6_population(order: str = "created") -> list:
    """The 2500-trial v2 rollout campaigns, one record per (campaign, quarter).

    They are FLAT campaigns - no folds - so the out-of-sample windows are the
    four quarters after their common IS window; every one of them is strictly
    after 2025-06-01, so no prefix can see them."""
    out = []
    for cat in sorted(glob.glob(os.path.join(ROOT, "run_catalog", "V6_*_V2"))):
        name = os.path.basename(cat)
        m = re.match(r"^V6_([A-Z]{6})_V2$", name)
        if not m:
            continue                       # search-space variants stay out
        sym = m.group(1)
        if sym in GOLD:
            continue
        ordr, met = trial_order(cat, order), metric_map(cat)
        if not ordr or not met:
            continue
        # A STILL-RUNNING CAMPAIGN MUST NOT ENTER, and its shortfall is not
        # visible from anything but the count. Caught 26.08: V6_CADJPY_V2 had
        # 258 trials while the other fourteen had ~2500 - a neighbour session
        # was optimizing it at that very moment. Admitted, its top rung would
        # have been labelled "N=2500" and silently been N=258, which is
        # precisely the number the whole measurement is about.
        # The floor is 90%, not 2500 exactly: a FINISHED campaign still lands
        # a little short because a few trials never got a run_id attribute
        # (V6_AUDCAD_V2 2499, V6_EURCHF_V2 2449 - both done).
        if len(ordr) < 0.9 * LADDER_V6[-1]:
            print(f"вне суда {name}: испытаний {len(ordr)}, меньше 90% от "
                  f"{LADDER_V6[-1]} (кампания не закончена)")
            continue
        for w0, w1 in V6_OOS:
            out.append({"pop": "v6", "campaign": name, "fold": f"{w0}",
                        "symbol": sym, "catalog": cat, "window": [w0, w1],
                        "order": ordr, "metric": met, "trials": len(ordr),
                        "real_champ": None, "stored": {},
                        "is": list(V6_IS), "champ_recf": None})
    return out


def ladder_for(rec: dict) -> list:
    return LADDER_WF if rec["pop"] == "wf" else LADDER_V6


def cells(pop: list) -> list:
    """[(rec, n, run_id, is_metric)] - one row per (fold/quarter, rung).

    A rung whose N exceeds the campaign's trial count collapses onto the full
    campaign; that is kept, not dropped, because the collapse is itself part
    of the answer (a 35-trial fold has no tail to sell)."""
    out = []
    for rec in pop:
        for n in ladder_for(rec):
            ch = prefix_champion(rec["order"], rec["metric"], n)
            if ch:
                out.append((rec, n, ch[0], ch[1]))
    return out


def job_key(rec: dict, run_id: str) -> str:
    return f"{rec['pop']}__{rec['campaign']}__{rec['fold']}__{run_id}"


# ------------------------------------------------------------------ runs ---

def _persist(rows):
    os.makedirs(OUT_DIR, exist_ok=True)
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE)


def load_rows() -> list:
    if not os.path.exists(STATE):
        return []
    try:
        return json.load(open(STATE, encoding="utf-8"))
    except (OSError, ValueError):
        return []


def plan(pop: list) -> dict:
    """{(pop, symbol): {key: (cfg, w0, w1, meta)}} - legs still to run.

    Grouped by POPULATION as well as symbol, not by symbol alone: the WF
    folds sit in 2022-2025 and the V6 quarters in 2025-2026, so one shared
    session per symbol would ask the dispatcher to stage four years of ticks
    to run a three-month leg. Disk is this machine's ceiling (measured: five
    of six workers waiting on parquet), so the narrower each session's span,
    the better."""
    done = {r.get("key") for r in load_rows() if not r.get("error")}
    by_group, missing_cards = {}, []
    for rec, n, rid, isv in cells(pop):
        key = job_key(rec, rid)
        if key in done:
            continue
        grp = by_group.setdefault((rec["pop"], rec["symbol"]), {})
        if key in grp:
            continue
        cfg = card_config(rec["catalog"], rid)
        if cfg is None:
            missing_cards.append((rec["campaign"], rec["fold"], rid))
            continue
        grp[key] = (cfg, rec["window"][0], rec["window"][1],
                    {"kind": "dose", "pop": rec["pop"],
                     "campaign": rec["campaign"], "fold": rec["fold"],
                     "symbol": rec["symbol"], "window": list(rec["window"]),
                     "run_id": rid, "is_recf": isv, "trials": rec["trials"]})
    return by_group, missing_cards


def run(pop: list, local_workers: int, remote: bool) -> int:
    import config_ab as cab
    from python_bridge.dispatch import LostJobsError, RemoteSpec, run_jobs
    by_group, missing = plan(pop)
    total = sum(len(g) for g in by_group.values())
    print(f"к прогону ног {total} по {len(by_group)} парам популяция-символ; "
          f"карточек не найдено {len(missing)}", flush=True)
    for row in missing[:10]:
        print(f"  БЕЗ КАРТОЧКИ: {row}")
    if not total:
        print("всё уже посчитано")
        return 0
    rows = [r for r in load_rows() if not r.get("error")]
    lock = threading.Lock()
    for (popname, symbol), grp in sorted(by_group.items()):
        w_from = min(v[1] for v in grp.values())
        w_to = max(v[2] for v in grp.values())
        dispatch_jobs, meta_by_key = {}, {}
        for key, (cfg, w0, w1, meta) in grp.items():
            job = dict(cfg)
            job["__date_from__"], job["__date_to__"] = w0, w1
            dispatch_jobs[key] = job
            meta_by_key[key] = meta

        def on_result(key, payload, _mbk=meta_by_key):
            meta = _mbk[key]
            row = cab.payload_row("dose", meta["window"][0], meta["window"][1],
                                  payload, [], time.time())
            row.update(meta)
            row["key"] = key
            with lock:
                rows[:] = [r for r in rows if r.get("key") != key] + [row]
                _persist(rows)

        print(f"[{popname}/{symbol}] ног {len(grp)}, окна {w_from}..{w_to}",
              flush=True)
        scratch = os.path.join(ROOT, "scratch", f"t158_{popname}_{symbol}")
        try:
            _res, failures = run_jobs(
                dispatch_jobs, symbol, w_from, w_to,
                worker_flags=cab._worker_flags(DEPOSIT, True),
                scratch=scratch, local_workers=local_workers,
                remote=RemoteSpec(job_timeout_sec=JOB_TIMEOUT) if remote else None,
                job_timeout=JOB_TIMEOUT, on_result=on_result)
        except LostJobsError as e:
            print(f"  [remote] КАНАЛ УМЕР: {e} - готовое сохранено", flush=True)
            failures = e.failures
        for key, err in failures.items():
            with lock:
                rows.append({"key": key, "error": str(err)[:200],
                             **meta_by_key[key]})
                _persist(rows)
    return 0


# ----------------------------------------------------------------- judge ---

def _med(xs):
    return st.median(xs) if xs else None


def judge(pop: list, quiet: bool = False,
          min_units: int = MIN_FOLDS_JUDGE) -> int:
    """Median and sign over folds - NEVER the sum.

    The tail index of the excursion distribution is ~1.35 (FINDINGS): the
    mean exists, the variance does not, so a sum over folds is a report on
    the single worst fold. Sums are printed last, as a footnote, and never
    used to decide."""
    rows = {r["key"]: r for r in load_rows()
            if not r.get("error") and r.get("net_profit_liquidation") is not None}
    if not rows:
        print("ОТКАЗ СУДИТЬ: прогонов ещё нет")
        return 2
    by_pop = {}
    for rec, n, rid, isv in cells(pop):
        r = rows.get(job_key(rec, rid))
        if r is None:
            continue
        by_pop.setdefault(rec["pop"], {}).setdefault(
            (rec["campaign"], rec["fold"]), {})[n] = (
                float(r["net_profit_liquidation"]), r.get("trades"), rid, isv)
    rc = 0
    for popname in ("wf", "v6"):
        cellmap = by_pop.get(popname)
        if not cellmap:
            continue
        ladder = LADDER_WF if popname == "wf" else LADDER_V6
        full = ladder[-1]
        # only units where EVERY rung landed - a ragged unit would let the
        # ladder be judged on a different set of folds at every N
        units = {k: v for k, v in cellmap.items()
                 if all(n in v for n in ladder)}
        title = ("WF-фолды (пер-парные кампании ростера)" if popname == "wf"
                 else "V6-кампании 2500 испытаний, кварталы вне окна")
        print()
        print(f"=== {title}: полных единиц суда {len(units)} "
              f"(частичных {len(cellmap) - len(units)})")
        if len(units) < min_units:
            print(f"  ОТКАЗ СУДИТЬ: единиц {len(units)} < {min_units}")
            rc = max(rc, 2)
            continue
        base = [units[k][full][0] for k in units]
        base_med = _med(base)
        print()
        print("  N        единиц  медиана OOS   доля>=0   бьёт полного   "
              "сделок(мед)  уник.чемп")
        curve = []
        for n in ladder:
            vals = [units[k][n][0] for k in units]
            trades = [units[k][n][1] for k in units if units[k][n][1] is not None]
            wins = sum(1 for k in units if units[k][n][0] >= units[k][full][0])
            uniq = len({units[k][n][2] for k in units})
            med = _med(vals)
            pos = sum(1 for v in vals if v >= 0) / len(vals)
            label = "полный" if n >= 10 ** 9 else str(n)
            print(f"  {label:8s} {len(vals):5d}  {med:+11.1f}   {pos:6.1%}   "
                  f"{wins:4d}/{len(units)} = {wins / len(units):5.1%}   "
                  f"{(_med(trades) or 0):9.0f}   {uniq:5d}")
            curve.append((n, med, wins / len(units), _med(trades)))
        # plateau: the first rung from which no later rung improves the
        # median by more than PLATEAU_EPS of the full-N median
        eps = 0.02 * abs(base_med) if base_med else 0.0
        plateau = None
        for i, (n, med, _w, _t) in enumerate(curve):
            if all(later[1] <= med + eps for later in curve[i:]):
                plateau = n
                break
        pl = "полный" if plateau is not None and plateau >= 10 ** 9 else plateau
        print()
        print(f"  ПЛАТО: с N = {pl} ни одна следующая ступень не поднимает "
              f"медиану больше чем на 2% полной ({eps:+.1f})")
        # paired price of cutting the ladder at each rung
        for n, med, _w, _t in curve[:-1]:
            diffs = [units[k][full][0] - units[k][n][0] for k in units]
            gain = _med(diffs)
            rel = (100.0 * (med - base_med) / abs(base_med)) if base_med else 0.0
            better = sum(1 for d in diffs if d > 0)
            print(f"    N={n if n < 10**9 else 'полный':>6}: медиана "
                  f"{med:+9.1f} = {rel:+6.1f}% полной; парная медиана "
                  f"(полный - N) {gain:+9.1f}; полный строго лучше в "
                  f"{better}/{len(units)} = {better / len(units):.1%}")
        print(f"    СУММЫ (сноска, решения не принимают - alpha ~1.35): "
              + ", ".join(f"N={n if n < 10**9 else 'полн'}:"
                          f"{sum(units[k][n][0] for k in units):+,.0f}"
                          for n in ladder))
        _by_symbol_court(units, pop, ladder, full, popname)
        if popname == "wf" and not quiet:
            _crosscheck_stored(units, pop, full)
    return rc


def mini_verdict(pop: list) -> int:
    """Judge the MINI slice by ASSERTIONS about the changed path, not by the
    court (the court refuses under 30 units, and rightly).

    The failure this exists to catch is the T76 pilot's: a run that finishes
    and quietly returns a copy of the baseline in every arm. So the questions
    are - did the prefix actually select DIFFERENT configs at different N, is
    there a number that could only appear if it did, and did those configs
    actually trade."""
    rows = {r["key"]: r for r in load_rows() if not r.get("error")}
    bad, ladders = [], {}
    for rec, n, rid, isv in cells(pop):
        r = rows.get(job_key(rec, rid))
        if r is None:
            continue
        ladders.setdefault((rec["pop"], rec["campaign"], rec["fold"]), {})[n] = (
            rid, isv, r.get("net_profit_liquidation"), r.get("trades"),
            r.get("silent_zero"))
    if not ladders:
        print("МИНИ ПРОВАЛЕН: ни одной посчитанной ноги")
        return 1
    n_diff_cfg = n_diff_oos = n_units = 0
    for key, rung in sorted(ladders.items()):
        ns = sorted(rung)
        ids = [rung[n][0] for n in ns]
        isvs = [rung[n][1] for n in ns]
        oos = [rung[n][2] for n in ns]
        n_units += 1
        if len(set(ids)) > 1:
            n_diff_cfg += 1
        if len({round(v, 2) for v in oos if v is not None}) > 1:
            n_diff_oos += 1
        for a, b in zip(isvs, isvs[1:]):
            if b + 1e-9 < a:
                bad.append(f"{key}: IS-recF префикса упал {a:.4f} -> {b:.4f}")
        for n in ns:
            if rung[n][4]:
                bad.append(f"{key} N={n}: silent_zero - сделки есть, корзин нет")
            if rung[n][3] in (None, 0):
                bad.append(f"{key} N={n}: ноль сделок")
        print(f"  {key[0]}/{key[1]}/{key[2]}: "
              + ", ".join(f"N={'полн' if n >= 10 ** 9 else n}:"
                          f"{rung[n][0]} recF {rung[n][1]:.3f} OOS "
                          f"{rung[n][2]:+.1f} сделок {rung[n][3]}" for n in ns))
    print(f"  единиц {n_units}; лестница выбрала РАЗНЫЕ конфиги в "
          f"{n_diff_cfg}, дала РАЗНЫЕ OOS в {n_diff_oos}")
    if n_diff_cfg == 0:
        bad.append("ни в одной единице префикс не выбрал другой конфиг - "
                   "лестница неотличима от базы (класс отказа T76)")
    if n_diff_oos == 0:
        bad.append("OOS одинаков во всех ступенях - нет числа, которое могло "
                   "появиться только от сработавшего пути")
    if bad:
        print("МИНИ ПРОВАЛЕН:")
        for b in bad:
            print("  -", b)
        return 1
    print("МИНИ ОТСУЖЕН: путь префикса сработал и виден числами")
    return 0


def _by_symbol_court(units, pop, ladder, full, popname):
    """The SYMBOL is the independent unit, not the window.

    In the V6 population one campaign's prefix champion at a given N is the
    SAME config in all four quarters, so the four quarter-rows are four
    readings of one draw, not four draws: a sign test over 60 of them claims
    four times the evidence it has. In the WF population folds roll with
    overlapping IS windows and several campaigns share a symbol, so the same
    inflation is there in a milder form. Collapsing to one median per symbol
    first, then counting signs over symbols, is the conservative reading -
    and it is the one that decides."""
    sym_of = {(r["campaign"], r["fold"]): r["symbol"] for r in pop}
    bysym = {}
    for k, rung in units.items():
        s = sym_of.get(k)
        if s:
            bysym.setdefault(s, []).append(rung)
    if len(bysym) < 5:
        return
    print(f"  ПО СИМВОЛАМ (независимая единица - символ, их {len(bysym)}):")
    print("    N        символов  медиана символьных медиан  сделок(мед)  "
          "полный строго лучше")
    for n in ladder:
        meds = []
        trs = []
        wins = 0
        for s, rungs in bysym.items():
            m = _med([r[n][0] for r in rungs])
            f = _med([r[full][0] for r in rungs])
            meds.append(m)
            t = [r[n][1] for r in rungs if r[n][1] is not None]
            if t:
                trs.append(_med(t))
            if f > m:
                wins += 1
        label = "полный" if n >= 10 ** 9 else str(n)
        print(f"    {label:8s} {len(meds):7d}  {_med(meds):+22.1f}  "
              f"{(_med(trs) or 0):10.0f}  {wins:6d}/{len(bysym)} = "
              f"{wins / len(bysym):5.1%}")


def _crosscheck_stored(units, pop, full):
    """Independent check of the full-N rung against wf_state's own OOS rows.

    Not a curve point (different path - see the module header), but if this
    instrument's full-N leg and the driver's stored leg disagreed in SIGN on
    a large share of folds, the whole curve would be suspect."""
    rows = {r["key"]: r for r in load_rows() if not r.get("error")}
    same_sign = both = 0
    rels = []
    for rec in pop:
        if rec["pop"] != "wf":
            continue
        k = (rec["campaign"], rec["fold"])
        if k not in units:
            continue
        r = rows.get(job_key(rec, units[k][full][2]))
        stored = rec["stored"].get(units[k][full][2])
        if r is None or stored is None:
            continue
        mine, theirs = float(r["net_profit_liquidation"]), float(stored["oos_net_liq"])
        both += 1
        if (mine >= 0) == (theirs >= 0):
            same_sign += 1
        if theirs:
            rels.append(100.0 * (mine - theirs) / abs(theirs))
    if both:
        print(f"  СВЕРКА с wf_state (другой путь, НЕ точка кривой): пар "
              f"{both}, знак совпал {same_sign}/{both} = {same_sign / both:.1%}, "
              f"медиана относительной разницы {(_med(rels) or 0):+.1f}%")


# ------------------------------------------------------------- self-test ---

def self_test() -> int:
    bad = []

    def ck(cond, msg):
        if not cond:
            bad.append(msg)

    # 1. THE PREFIX MECHANISM: the champion of the first N cannot depend on
    #    anything after N. Rewrite the whole tail to absurd values and demand
    #    the same answer.
    order = [f"r{i}" for i in range(20)]
    metric = {f"r{i}": float(i % 7) for i in range(20)}
    for n in (1, 3, 5, 10, 19):
        before = prefix_champion(order, metric, n)
        tail = dict(metric)
        for i in range(n, 20):
            tail[f"r{i}"] = 1e9 + i          # every later trial now a "record"
        after = prefix_champion(order, tail, n)
        ck(before == after,
           f"префикс N={n} изменился от правки хвоста: {before} -> {after}")
        drop = dict(metric)
        for i in range(n, 20):
            drop.pop(f"r{i}")                # and now they do not exist at all
        ck(before == prefix_champion(order, drop, n),
           f"префикс N={n} изменился от УДАЛЕНИЯ хвоста")

    # 2. best-so-far is non-decreasing in N, and the last rung is the argmax
    prev = None
    for n in range(1, 21):
        c = prefix_champion(order, metric, n)
        ck(c is not None, f"префикс N={n} пуст на непустом журнале")
        ck(prev is None or c[1] >= prev, f"метрика префикса упала на N={n}")
        prev = c[1]
    ck(prefix_champion(order, metric, 10 ** 9)[1] == max(metric.values()),
       "полный префикс не равен argmax по всей кампании")

    # 3. holes: a trial with no metric (pruned) must be skipped, not crash,
    #    and must not shift the position of later trials
    holey = {"r0": 1.0, "r3": 5.0}
    ck(prefix_champion(order, holey, 2) == ("r0", 1.0), "дырявый префикс N=2")
    ck(prefix_champion(order, holey, 4) == ("r3", 5.0), "дырявый префикс N=4")
    ck(prefix_champion(order, {}, 5) is None, "пустая метрика не дала None")
    ck(prefix_champion(order, metric, 0) is None, "N=0 не дал None")

    # 4. THE MECHANISM AGAINST REALITY. The full prefix must reproduce the
    #    champion the walk-forward driver actually picked, in every fold that
    #    has both a journal and a registry. This is the check that proves the
    #    order map and the metric column are the right ones - a synthetic test
    #    cannot say that.
    checked = agree = 0
    for sp in sorted(glob.glob(os.path.join(ROOT, "run_catalog", "*",
                                            "wf_state.json"))):
        try:
            stt = json.load(open(sp, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for fk, f in stt.get("folds", {}).items():
            top = f.get("is_top") or []
            if not top:
                continue
            cat = (f.get("catalog") or "").replace("\\", os.sep).replace("/", os.sep)
            if not os.path.isabs(cat):
                cat = os.path.join(ROOT, cat)
            ordr, met = trial_order(cat), metric_map(cat)
            if not ordr or not met:
                continue
            checked += 1
            ch = prefix_champion(ordr, met, 10 ** 9)
            if ch and ch[0] == top[0]["run_id"]:
                agree += 1
    if checked:
        print(f"  сверка с реальностью: полный префикс воспроизвёл чемпиона "
              f"драйвера в {agree}/{checked} фолдах")
        ck(agree == checked,
           f"полный префикс НЕ воспроизвёл чемпиона в {checked - agree} фолдах")
    else:
        print("  сверка с реальностью пропущена: журналов фолдов не видно")

    # 5. the two chronologies must be different objects on real data - if
    #    they were identical the --order switch would be a no-op posing as a
    #    robustness check
    probe = os.path.join(ROOT, "run_catalog", "T3_GBPUSD", "fold0_IS")
    if os.path.exists(os.path.join(probe, "optuna_journal.log")):
        a, b = trial_order(probe, "created"), trial_order(probe, "complete")
        ck(len(a) == len(b), "порядки разной длины")
        ck(sorted(a) == sorted(b), "порядки несут разные множества испытаний")
        moved = sum(1 for x, y in zip(a, b) if x != y)
        print(f"  две хронологии на T3_GBPUSD/fold0: расходятся в "
              f"{moved}/{len(a)} позициях")
        ck(moved > 0, "порядок создания совпал с порядком завершения")

    if bad:
        print("SELF-TEST ПРОВАЛЕН:")
        for b in bad:
            print("  -", b)
        return 1
    print("SELF-TEST OK")
    return 0


# ------------------------------------------------------------------ main ---

def build_pop(args):
    pop = []
    if args.pop in ("wf", "both"):
        pop += wf_population(order=args.order)
    if args.pop in ("v6", "both"):
        pop += v6_population(order=args.order)
    if args.mini:
        # MINI SLICE: two campaigns of each population, two units each. Small
        # enough to watch, wide enough to exercise every changed path -
        # journal, registry, card lookup, dispatch, persist, judge.
        keep, seen = [], {}
        for rec in pop:
            k = (rec["pop"], rec["campaign"])
            if len(seen.setdefault(rec["pop"], set())) >= 2 and k[1] not in seen[rec["pop"]]:
                continue
            seen[rec["pop"]].add(k[1])
            if sum(1 for r in keep if (r["pop"], r["campaign"]) == k) >= 2:
                continue
            keep.append(rec)
        pop = keep
    return pop


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--judge", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--mini", action="store_true",
                    help="узкий срез: по 2 кампании на популяцию, 2 единицы")
    ap.add_argument("--pop", choices=("wf", "v6", "both"), default="both")
    ap.add_argument("--order", choices=("created", "complete"),
                    default="created")
    ap.add_argument("--remote", action="store_true")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--min-units", type=int, default=MIN_FOLDS_JUDGE,
                    help="порог отказа судить; ниже 30 только для дымовой проверки самой таблицы")
    args = ap.parse_args()

    if args.self_test:
        return self_test()
    pop = build_pop(args)
    if not pop:
        print("ОТКАЗ: популяция пуста")
        return 2
    if args.plan or not (args.run or args.judge):
        by_group, missing = plan(pop)
        cs = cells(pop)
        units = len({(r["pop"], r["campaign"], r["fold"]) for r in pop})
        print(f"популяция: единиц {units}, ячеек лестницы {len(cs)}, "
              f"ног к прогону {sum(len(g) for g in by_group.values())} "
              f"по {len(by_group)} парам популяция-символ, карточек не "
              f"найдено {len(missing)}")
        for (pn, sym), g in sorted(by_group.items()):
            print(f"  {pn}/{sym}: {len(g)}")
        return 0
    rc = 0
    if args.run:
        rc = run(pop, args.workers, args.remote)
    if args.judge or args.run:
        rc = max(rc, mini_verdict(pop) if args.mini
                 else judge(pop, min_units=args.min_units))
    return rc


if __name__ == "__main__":
    sys.exit(main())
