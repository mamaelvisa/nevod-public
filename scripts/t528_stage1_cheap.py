# -*- coding: utf-8 -*-
"""T-547: STAGE 1 OF THE T-528 CAMPAIGN IN ITS CHEAP FORM B (operator, 04.10.2026): SEVEN UNTOUCHED PAIRS, EARLY FIRST, MID ONLY WHERE THE ORDER REPEATS - AND IT SURVIVES A BLACKOUT.

QUESTION. Pilot 0b (T-528.1) found ONE pair of three where the order of a fresh wide random set of configs repeats between eras (USDJPY); design dn-05 expected 2-4 of 10. Does it repeat for the other
seven pairs of the design? "Repeats" = scripts/rank_signal.py allows the ranking: Spearman rho > 0.4 AND drift/spread < 1.0 (CLAUDE.md, "ask whether the RANKING carries signal, before you rank").

WHAT RUNS, per pair (design dn-05 3.6 "cheapest cut", variant B of the operator's choice):
  1. PREPARE  100 fresh configs (seed 1004, take >= 5 pips, no gate, no search: t509_rank_transfer.fresh_pick). The set of a pair is the same on every call.
  2. EARLY    the 100 on the early era 2010-05-20..2014-12-01, locally (2 workers, clean-started account), one pair after another.
  3. OURS     the same 100 and the champion on OUR tape 2022-06-01..2026-07-15 on the farm (book pad on, as the campaign runs them).
  4. SCREEN   rho(early, ours) and the rank_signal gate in both directions, per pair. LAWFUL = rho > 0.4 and drift/spread < 1.0 early->ours. LAX = rho >= 0.2 (design 3.6: a pair below 0.2 is
              dropped before the mid era is paid for). STOP RULE (named to the operator beforehand): fewer than 2 lawful pairs of the seven -> the campaign stops, no mid, "keep the incumbents".
  5. MID      the 100 on the mid era 2014-04-01..2022-05-01 locally, only for the LAX pairs (at most 4, descending rho).
  6. FINAL    the early<->mid gate (the design's own gate) in both directions, the mid->ours gate, the 0.8 ceiling count, and the registry prediction (T-547 predict_1004s) judged item by item.

BLACKOUT. Every phase is a STEP of one of two chains (scripts/after_job.py plans logs/chains/T547_local.json and T547_farm.json) that scripts/detach_run.py starts with a marker; scripts/boot_recovery.ps1
re-runs a chain whose marker survived the death of the machine, FROM ITS FIRST STEP. So every step is idempotent and resumes by KEYS: a run document of a candidate is skipped when it exists (run_pair), a
farm card when it exists (dispatch_configs), the screen and the final are recomputed from the documents, the candidate files are the same draw. The state is in logs/t528_stage1/*.json (--status reads it).

THE MINI-RUN INTERLOCK (CLAUDE.md, "after ANY code edit, a mini-run BEFORE the long one"). --mini runs the REAL path on a slice (first pair: 2 candidates on early locally, the champion and 1 candidate on the
farm) and records the code identity (this file, the rank-transfer driver, the engine's run path, the metric, the core sha); the first step of each chain is --check-mini, which refuses to go on when
the identity changed after the mini-run.

    python -X utf8 scripts/t528_stage1_cheap.py --prepare
    python -X utf8 scripts/t528_stage1_cheap.py --mini
    python -X utf8 scripts/t528_stage1_cheap.py --write-plans
    python -X utf8 scripts/t528_stage1_cheap.py --status [--json]
    python -X utf8 scripts/t528_stage1_cheap.py --watch [--interval 600]
    (chain steps)  --check-mini  --run early  --farm  --screen --wait-farm  --run mid  --final
    (the local steps are spelled "--run ERA" ON PURPOSE: scripts/heavy_gate.py recognises a heavy driver by exactly that flag, so the machine's one heavy slot is held for the whole life of the step)
    python -X utf8 scripts/t528_stage1_cheap.py --self-test
"""
# table:ok - the tables are descriptive of a ranking measure (rho, gates), not a lever verdict
from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import math
import os
import statistics
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

STORE = os.path.join(ROOT, "logs", "t528_stage1")
CHAINS = os.path.join(ROOT, "logs", "chains")
SCREEN_REPORT = os.path.join(ROOT, "docs", "reports", "T528_stage1_screen.txt")
FINAL_REPORT = os.path.join(ROOT, "docs", "reports", "T528_stage1_final.txt")

#: the seven pairs of the design that the pilot did not touch, the likelier-lawful first (pool T-509 early->ours rho: +0.65, +0.69, +0.57, +0.37, +0.21, -0.01, -0.07): a partial result is then the informative one
PAIRS = ("USDCAD", "GBPCHF", "EURCAD", "NZDUSD", "EURUSD", "AUDCAD", "GBPNZD")
N = 100                       # fresh configs a pair (design 3.6 stage 1)
SEED = 1004                   # the T-528 draw of 04.10.2026, the pilot's seed: N = 60 of the pilot is a prefix of N = 100
TP_FLOOR = 5                  # pips, the pilot's floor
WORKERS = 2                   # local workers: the disk, not the cores, is the ceiling (INFRA_LESSONS)
LAX_RHO = 0.2                 # design 3.6: below this the pair is dropped before the mid era is paid for
MIN_BOTH = 60                 # candidates with BOTH eras needed to judge a pair; fewer = "not judged", never guessed
STOP_BELOW = 2                # fewer lawful pairs than this: the campaign stops (named to the operator beforehand)
MID_CAP = 4                   # at most this many pairs go on to the mid era (cost: ~5 h of local machine each)
LOCAL_PASSES = 2              # a pair's missing cells are retried once after the first pass
LOCAL_TOLERANCE = 0.05        # a pass with at most this share of its cells missing (and every pair at MIN_BOTH or more) is COMPLETE: one crashed cell must not stop the night
FARM_PATIENCE_S = 12 * 3600.0 # a farm that keeps refusing is retried for this long, then the chain finishes with the failures written
FARM_RETRY_GAP_S = 600.0
SCREEN_WAIT_S = 14 * 3600.0   # how long --screen --wait-farm waits for the farm chain
LOCAL_JOB, FARM_JOB = "T547_local", "T547_farm"      # the marker names of the two chains
FILES = ("scripts/t528_stage1_cheap.py", "scripts/t509_rank_transfer.py", "scripts/t485_reserve.py", "scripts/t508_floor_levers.py", "scripts/rank_signal.py", "scripts/t528_judge_0b.py")


# ----------------------------------------------------------------------------------------------------------------------------------------------------------- small helpers
def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _read(path: str, default=None):
    try:
        with io.open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _write(path: str, obj) -> None:
    """Atomic: a reader (--status, the watcher) never sees half a file, and a blackout in the middle leaves the old one. Windows refuses to replace a file that a reader holds open for an instant: retried."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1, sort_keys=True)
    for k in range(5):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if k == 4:
                raise
            time.sleep(0.2)


def _sha(names) -> str:
    return hashlib.sha1("\n".join(names).encode("utf-8")).hexdigest()[:12]


def _num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and x == x and abs(x) != math.inf


def _f(x, spec: str = "%.2f") -> str:
    return "-" if x is None else spec % x


def _t():
    import t509_rank_transfer as T
    return T


def candidate_names(sym: str, loader=None) -> list:
    """The names of a pair's fresh candidates (the champion and the no-op are never candidates)."""
    d = (loader or (lambda s: _t().load_cands(s, "fresh")))(sym)
    return [nm for nm in d["chosen"] if nm not in ("champion", "noop")]


# ----------------------------------------------------------------------------------------------------------------------------------------------------------- progress of the documents
def local_progress(sym: str, era: str, names=None, path_of=None, exists=os.path.exists) -> dict:
    """How many of the pair's candidates have a saved run document on the era (existence only: run_pair itself decides by identity when it starts)."""
    names = names if names is not None else candidate_names(sym)
    path_of = path_of or (lambda e, nm: _t().run_path(sym, e, nm))
    have = {nm for nm in names if exists(path_of(era, nm))}
    return {"done": len(have), "total": len(names), "missing": [nm for nm in names if nm not in have]}


def farm_progress(sym: str, names=None, catalog=None, exists=os.path.exists) -> dict:
    """How many of the pair's farm cards exist (the candidates plus the champion): cards are .json.gz or .json."""
    catalog = catalog or _t().farm_catalog("fresh")
    names = list(names if names is not None else candidate_names(sym)) + ["champion"]
    from python_bridge.catalog import cardfile                      # a card is .json or .json.gz (compaction): the project's own resolver finds either twin
    have = {nm for nm in names if exists(cardfile.resolve(os.path.join(catalog, sym, nm + ".json")))}
    return {"done": len(have), "total": len(names), "missing": [nm for nm in names if nm not in have]}


# ----------------------------------------------------------------------------------------------------------------------------------------------------------- 1. prepare
def prepare(pairs=PAIRS, n: int = N, seed: int = SEED, picker=None, log=print, store: str = STORE) -> int:
    """The fresh candidate files of every pair (the same draw on every call; a saved file of ANOTHER draw is refused by fresh_pick and left as it is), and the manifest the chains check."""
    pick = picker or (lambda sym: _t().fresh_pick(sym, n, seed, TP_FLOOR, log=log))
    out, short = {}, []
    for sym in pairs:
        doc = pick(sym)
        names = [nm for nm in doc["chosen"] if nm not in ("champion", "noop")]
        out[sym] = {"candidates": len(names), "names_sha": _sha(names)}
        if len(names) < n:
            short.append(sym)
    _write(os.path.join(store, "prepared.json"), {"n": n, "seed": seed, "tp_floor": TP_FLOOR, "pairs": out, "at": _now()})
    if short:
        log("[T-547] prepare: меньше %d кандидатов у %s" % (n, ", ".join(short)))
        return 2
    log("[T-547] prepare: %d пар по %d кандидатов, манифест записан" % (len(pairs), n))
    return 0


def check_prepared(pairs=PAIRS, n: int = N, store: str = STORE, loader=None, log=print) -> int:
    """0 when every pair's candidate file is the draw the manifest recorded (same names, at least n of them); 2 otherwise - the chains do not start on a set nobody prepared."""
    man = _read(os.path.join(store, "prepared.json"))
    if not man or man.get("n") != n:
        log("[T-547] нет манифеста подготовки (logs/t528_stage1/prepared.json) или другое n: запустить --prepare")
        return 2
    for sym in pairs:
        want = (man.get("pairs") or {}).get(sym)
        try:
            names = candidate_names(sym, loader)
        except (OSError, ValueError, KeyError) as exc:
            log("[T-547] %s: файл кандидатов не читается (%s)" % (sym, exc))
            return 2
        if not want or want.get("names_sha") != _sha(names) or len(names) < n:
            log("[T-547] %s: набор кандидатов не тот, что в манифесте (или меньше %d)" % (sym, n))
            return 2
    return 0


# ----------------------------------------------------------------------------------------------------------------------------------------------------------- 2. the mini-run and its interlock
def code_identity(root: str = ROOT) -> dict:
    """The identity of the code a mini-run vouches for: the files of the path (this driver, the rank-transfer driver, the engine's run path, the metric, the gate, the judge) and the core."""
    import code_stamp as C
    ident = {os.path.basename(p): C.sha_file(os.path.join(root, p)) for p in FILES}
    ident["core"] = C.core_sha(root)
    return ident


def check_mini(store: str = STORE, identity=None, log=print) -> int:
    """The first step of each chain: 0 only when the judged mini-run passed AND the code is the code it ran on. A refusal names what changed."""
    rec = _read(os.path.join(store, "mini.json"))
    if not rec or not rec.get("ok"):
        log("[T-547] мини-прогон не пройден или не было (logs/t528_stage1/mini.json): запустить --mini и судить его")
        return 2
    now = (identity or code_identity)()
    moved = sorted(k for k in set(now) | set(rec.get("identity") or {}) if (rec.get("identity") or {}).get(k) != now.get(k))
    if moved:
        log("[T-547] код правился ПОСЛЕ мини-прогона (%s): мини-прогон заново, потом цепочка (CLAUDE.md: после любой правки кода сначала мини-прогон)" % ", ".join(moved))
        return 2
    log("[T-547] мини-прогон %s пройден %s, код тот же" % (rec.get("pair"), rec.get("at")))
    return 0


@contextlib.contextmanager
def _limited(T, sym: str, k=None, farm_k=None):
    """The mini-run's slice: the pair's candidate list cut to its first k (the champion stays), the farm's job table cut to the champion and the first farm_k candidates. The REAL functions run on the
    slice; the module's own are put back whatever happens. (Worker children read the full document themselves and run the one candidate they were named after.)"""
    real_c, real_j = T._cands, T.farm_jobs

    def cands(s, source):
        d = real_c(s, source)
        return dict(d, chosen=d["chosen"][:1 + k]) if (k is not None and s == sym) else d

    def jobs(c, pad=None):
        j = real_j(c, pad)
        if farm_k is None:
            return j
        keep = ["champion"] + [nm for nm in j if nm != "champion"][:farm_k]
        return {nm: j[nm] for nm in keep}
    T._cands, T.farm_jobs = cands, jobs
    try:
        yield
    finally:
        T._cands, T.farm_jobs = real_c, real_j


def judge_mini(local: dict, farm: dict) -> tuple:
    """(ok, reasons) from the numbers of the mini-run. The changed path FIRED only if: every candidate's early run exists, finite, with trades, and differs from the champion's early run and from each other
    (a patch that did not apply would return the champion's number); the farm cards of the champion and of the candidate exist, finite; the champion's number on our tape reproduces the T-509 farm run of the same
    config (the farm is the code the pilot ran, and the cost world is the same). `local`: {early: {name: yearly}, champion_early, trades: {name: n}}; `farm`: {ours: {name: yearly}, champion_pool: x or None}."""
    why = []
    early = local.get("early") or {}
    if not early:
        why.append("нет ни одного прогона early")
    for nm, y in early.items():
        if not _num(y):
            why.append("early %s: число не конечное (%r)" % (nm, y))
        if not (local.get("trades") or {}).get(nm):
            why.append("early %s: нет сделок" % nm)
    ch = local.get("champion_early")
    if _num(ch):
        same = [nm for nm, y in early.items() if _num(y) and abs(y - ch) < 1e-12]
        if same:
            why.append("early %s совпал с чемпионом до единицы: правка конфига не сработала" % ", ".join(same))
    vals = [y for y in early.values() if _num(y)]
    if len(vals) >= 2 and len({round(v, 12) for v in vals}) < len(vals):
        why.append("два кандидата дали одно и то же число early: правки не различимы")
    ours = farm.get("ours") or {}
    for nm in ("champion",):
        if not _num(ours.get(nm)):
            why.append("ферма: нет конечного числа чемпиона на нашей ленте")
    if len(ours) < 2:
        why.append("ферма: карточек меньше двух (нужны чемпион и кандидат)")
    for nm, y in ours.items():
        if not _num(y):
            why.append("ферма %s: число не конечное (%r)" % (nm, y))
    ref = farm.get("champion_pool")
    if _num(ref) and _num(ours.get("champion")) and abs(ours["champion"] - ref) > 1e-6 * max(1.0, abs(ref)):
        why.append("чемпион на нашей ленте %.6f не воспроизводит прогон T-509 %.6f (код фермы или мир издержек другой)" % (ours["champion"], ref))
    return (not why), why


def mini(sym: str = PAIRS[0], k: int = 2, store: str = STORE, log=print, runner=None, farmer=None, reader=None, identity=None, T=None, names=None) -> int:
    """The judged mini-run of the real path (see the module doc). Writes logs/t528_stage1/mini.json and prints ПУТЬ СРАБОТАЛ or ПУТЬ НЕ СРАБОТАЛ with the numbers that decided it."""
    T = T or _t()
    ident = identity or code_identity
    ident0 = ident()                                                 # the code the mini-run STARTS on; an edit while it runs must not be vouched for
    names = names if names is not None else candidate_names(sym)[:k]
    run = runner or (lambda: T.run_pair(sym, ["early"], WORKERS, log=log, source="fresh"))
    farm = farmer or (lambda: T.farm_ours(sym, log=log, source="fresh"))
    read = reader or (lambda: T.metrics(sym, log=lambda m: None, source="fresh"))
    t0 = time.time()
    with _limited(T, sym, k=k):
        rc_local = run()
    t_local = time.time() - t0
    t0 = time.time()
    with _limited(T, sym, farm_k=1):
        rc_farm = farm()
    t_farm = time.time() - t0
    with _limited(T, sym, k=k):                                      # the table of the SLICE only: every cell the campaign has made since would cost ~3.5 s of one core each, minutes at mid-campaign
        table = read()
    local = {"early": {nm: (table.get(nm, {}).get("early") or {}).get("yearly") for nm in names},
             "trades": {nm: (table.get(nm, {}).get("early") or {}).get("trades") for nm in names},
             "champion_early": (table.get("champion", {}).get("early") or {}).get("yearly")}
    ours = {nm: (v.get("ours") or {}).get("yearly") for nm, v in table.items() if v.get("ours")}
    ours = {nm: y for nm, y in ours.items() if nm == "champion" or nm in names[:1]}
    try:
        ref = T.ours_yearly(sym, ["champion"], T.FARM_CATALOG).get("champion")
    except Exception as exc:                                         # noqa: BLE001
        log("[T-547] мини: прогон T-509 того же чемпиона не прочитан (%s)" % exc)
        ref = None
    ok, why = judge_mini(local, {"ours": ours, "champion_pool": ref})
    if rc_local not in (0, None) or rc_farm not in (0, None):
        ok = False
        why.append("коды возврата: локально %s, ферма %s" % (rc_local, rc_farm))
    ident1 = ident()
    moved = sorted(k2 for k2 in set(ident0) | set(ident1) if ident0.get(k2) != ident1.get(k2))
    if moved:
        ok = False
        why.append("код правился ВО ВРЕМЯ мини-прогона (%s): он шёл на старом коде, повторить" % ", ".join(moved))
    rec = {"ok": ok, "pair": sym, "at": _now(), "identity": ident0, "local": local, "farm": {"ours": ours, "champion_pool": ref},
           "seconds": {"local": round(t_local), "farm": round(t_farm)}, "why": why}
    _write(os.path.join(store, "mini.json"), rec)
    log("[T-547] МИНИ-ПРОГОН %s: %s. early (имя: годовое отношение): %s; чемпион early %s; ферма (имя: отношение): %s; чемпион по прогону T-509 %s; время локально %d с, ферма %d с"
        % (sym, "ПУТЬ СРАБОТАЛ" if ok else "ПУТЬ НЕ СРАБОТАЛ", ", ".join("%s: %s" % (nm, _f(y, "%+.3f")) for nm, y in local["early"].items()), _f(local["champion_early"], "%+.3f"),
           ", ".join("%s: %s" % (nm, _f(y, "%+.3f")) for nm, y in ours.items()), _f(ref, "%+.3f"), t_local, t_farm))
    for w in why:
        log("[T-547] мини: " + w)
    return 0 if ok else 2


# ----------------------------------------------------------------------------------------------------------------------------------------------------------- 3. the local steps (early, mid)
def _warm_metrics(sym: str) -> None:
    _t().metrics(sym, log=lambda m: None, source="fresh")


def run_local(era: str, pairs=PAIRS, workers: int = WORKERS, runner=None, progress=None, warm=None, log=print, store: str = STORE, min_pair: int = MIN_BOTH,
              tolerance: float = LOCAL_TOLERANCE) -> int:
    """All candidate runs of the pairs on one era, a pair after another (run_pair: `workers` at a time, a new one only when the machine has the memory). A pair's missing cells are retried
    (LOCAL_PASSES); what still fails is RECORDED and the next pair goes on (the screen judges a pair on what exists, MIN_BOTH). Idempotent: a finished cell is never run again. After a pair the metric
    cache is warmed IN A BACKGROUND THREAD while the next pair's workers run (~3 s of one core a cell, 100 cells a pair: done in line it would idle the workers for 5 minutes a pair, and left to the
screen it would be an hour of serial work; this process is the only writer of the pair's cache file). Returns 0 when the pass is COMPLETE: nothing missing, or at most `tolerance` of all cells missing with every pair
at `min_pair` cells or more (the missing ones stay recorded in logs/t528_stage1/local.json and the screen shows each pair's n); 3 otherwise (the chain stops there, loudly)."""
    runner = runner or (lambda sym: _t().run_pair(sym, [era], workers, log=log, source="fresh"))
    progress = progress or (lambda sym: local_progress(sym, era))
    warm = _warm_metrics if warm is None else warm
    path = os.path.join(store, "local.json")
    st = _read(path, {}) or {}
    st.setdefault("eras", {}).setdefault(era, {"pairs": {}})
    st["eras"][era].setdefault("started", _now())
    st["eras"][era]["pairs"] = st["eras"][era].get("pairs") or {}
    left, total, dones, threads = 0, 0, [], []

    def warm_one(sym):
        try:
            warm(sym)
        except Exception as exc:                                     # noqa: BLE001
            log("[T-547] %s: метрики не прогрелись (%s: %s) - их посчитает сито" % (sym, type(exc).__name__, str(exc)[:160]))
    for sym in pairs:
        pr = progress(sym)
        passes = 0
        while pr["missing"] and passes < LOCAL_PASSES:
            passes += 1
            log("[T-547] %s %s: осталось %d из %d, проход %d" % (sym, era, len(pr["missing"]), pr["total"], passes))
            try:
                rc = runner(sym)
            except Exception as exc:                                 # noqa: BLE001
                rc = "исключение %s: %s" % (type(exc).__name__, str(exc)[:200])
            log("[T-547] %s %s: проход %d закончен, код %s" % (sym, era, passes, rc))
            pr = progress(sym)
        st["eras"][era]["pairs"][sym] = {"done": pr["done"], "total": pr["total"], "missing": pr["missing"], "passes": passes, "at": _now()}
        _write(path, st)
        left += len(pr["missing"])
        total += pr["total"]
        dones.append(pr["done"])
        if pr["done"]:
            th = threading.Thread(target=warm_one, args=(sym,), daemon=True)
            th.start()
            threads.append(th)
    for th in threads:                                               # the screen must start on a warm cache: the last pair's warm-up is the only wait
        th.join()
    st["eras"][era]["finished"] = _now()
    st["eras"][era]["missing_total"] = left
    _write(path, st)
    complete = left == 0 or (left <= tolerance * total and all(d >= min_pair for d in dones))
    log("[T-547] %s: проход по %d парам закончен, не хватает %d ячеек из %d (%s)" % (era, len(pairs), left, total, "проход полный" if complete else "ПРОХОД НЕ ПОЛНЫЙ"))
    return 0 if complete else 3


# ----------------------------------------------------------------------------------------------------------------------------------------------------------- 4. the farm step
def run_farm(pairs=PAIRS, farmer=None, progress=None, log=print, store: str = STORE, sleep=time.sleep, clock=time.time, patience_s: float = FARM_PATIENCE_S,
             retry_gap_s: float = FARM_RETRY_GAP_S) -> int:
    """Our tape for every pair on the farm (t509 farm_ours: warm-up, the resumable dispatch, its own retries). A pair that fails is retried after the others, and again after a pause, while the farm keeps
    refusing and `patience_s` has not run out. ALWAYS ends by writing farm_done.json (what exists, what failed): the local chain's screen waits for that file, not for a miracle."""
    farmer = farmer or (lambda sym: _t().farm_ours(sym, log=log, source="fresh"))
    progress = progress or (lambda sym: farm_progress(sym))
    path = os.path.join(store, "farm.json")
    st = _read(path, {}) or {}
    st["started"] = st.get("started") or _now()
    t0 = clock()
    todo, results, attempt = list(pairs), {}, 0
    while todo:
        attempt += 1
        failed = []
        for sym in todo:
            try:
                rc = farmer(sym)
            except Exception as exc:                                 # noqa: BLE001
                rc = "исключение %s: %s" % (type(exc).__name__, str(exc)[:200])
            pr = progress(sym)
            results[sym] = {"rc": rc, "done": pr["done"], "total": pr["total"], "missing": pr["missing"], "attempt": attempt, "at": _now()}
            log("[T-547] ферма %s: код %s, карточек %d из %d (попытка %d)" % (sym, rc, pr["done"], pr["total"], attempt))
            if rc != 0:
                failed.append(sym)
            st["pairs"] = results
            _write(path, st)
        todo = failed
        if todo:
            if clock() - t0 > patience_s:
                log("[T-547] ферма: терпение вышло, отказ у %s" % ", ".join(todo))
                break
            log("[T-547] ферма: отказ у %s, пауза %d с и повтор" % (", ".join(todo), retry_gap_s))
            sleep(retry_gap_s)
    st["finished"] = _now()
    st["failed"] = todo
    _write(path, st)
    _write(os.path.join(store, "farm_done.json"), {"at": _now(), "pairs": results, "failed": todo})
    return 2 if todo else 0


# ----------------------------------------------------------------------------------------------------------------------------------------------------------- 5. the screen (early -> ours)
def screen_pair(sym: str, table: dict, min_both: int = MIN_BOTH) -> dict:
    """The numbers of one pair: rho(early, ours) over the candidates with BOTH (the champion and the no-op never count: the champion was picked on ours), the rank_signal gate in both directions,
    the halves of the ratio (the ratio is split before it is claimed), the count at the 0.8 target and the median trades. LAWFUL = the gate early->ours allows; LAX = rho >= LAX_RHO."""
    import rank_signal as RS
    import t528_judge_0b as J
    early, ours = J._values(table, "early"), J._values(table, "ours")
    both = [nm for nm in early if nm in ours]
    champ = table.get("champion") or {}
    row = {"symbol": sym, "n_early": len(early), "n_ours": len(ours), "n": len(both), "judged": len(both) >= min_both, "rho": None, "gates": {}, "lawful": False, "lax": False,
           "rho_income": None, "rho_floor": None, "champion": {era: (champ.get(era) or {}).get("yearly") for era in ("early", "mid", "ours")},
           "ge08": {"early": sum(1 for v in early.values() if v >= 0.8), "ours": sum(1 for v in ours.values() if v >= 0.8)}, "trades": {}}
    for era in ("early", "ours"):
        tr = [v[era]["trades"] for nm, v in table.items() if nm not in ("champion", "noop") and era in v and _num(v[era].get("trades"))]
        row["trades"][era] = statistics.median(tr) if tr else None
    if not row["judged"]:
        return row
    a, b = [early[nm] for nm in both], [ours[nm] for nm in both]
    row["rho"] = RS.spearman(a, b)
    row["gates"] = {"early->ours": RS.signal(a, b, "early->ours"), "ours->early": RS.signal(b, a, "ours->early")}
    row["lawful"] = bool(row["gates"]["early->ours"].get("allowed"))
    row["lax"] = row["rho"] >= LAX_RHO
    row["rho_income"], row["rho_floor"] = J._rho_of(table, "early", "ours", "income"), J._rho_of(table, "early", "ours", "floor")
    return row


def decide(rows: list, stop_below: int = STOP_BELOW, cap: int = MID_CAP) -> dict:
    """The stop rule and the choice of the pairs for the mid era. verdict: 'go' (>= stop_below lawful pairs), 'stop' (fewer, and the pairs that could not be judged cannot change that), 'incomplete' (fewer, but
    the unjudged pairs could still bring it to the rule - the data is missing, the rule is NOT applied and nothing is paid for). The pairs for mid are the LAX ones in descending rho, at most `cap`."""
    unjudged = [r["symbol"] for r in rows if not r.get("judged")]
    lawful = [r["symbol"] for r in rows if r.get("judged") and r.get("lawful")]
    lax = [r for r in rows if r.get("judged") and r.get("lax")]
    if len(lawful) >= stop_below:
        verdict = "go"
    elif len(lawful) + len(unjudged) >= stop_below:
        verdict = "incomplete"
    else:
        verdict = "stop"
    order = sorted(lax, key=lambda r: (-r["rho"], r["symbol"]))                 # rank:ok - pairs are ordered by the pre-check's own rho, a pair-level structural signal; the candidates inside are not ranked
    return {"verdict": verdict, "lawful": lawful, "lax": [r["symbol"] for r in order], "unjudged": unjudged,
            "mid_pairs": [r["symbol"] for r in order[:cap]] if verdict == "go" else [], "cut_by_cap": [r["symbol"] for r in order[cap:]] if verdict == "go" else [],
            "stop_below": stop_below, "cap": cap}


def _gate_text(g) -> str:
    if not g:
        return "-"
    return "%s (%s)" % ("разрешено" if g.get("allowed") else "запрещено", "-" if g.get("ratio") is None else "%.2f" % g["ratio"])


def render_screen(rows: list, dec: dict, farm_done=None, errors=None) -> str:
    L = ["T-547 / T-528 ЭТАП 1, ДЕШЁВАЯ ФОРМА Б: СИТО early -> ours (100 свежих настроек на пару)",
         "ПРОИСХОЖДЕНИЕ: scripts/t528_stage1_cheap.py --screen, %s; метрики scripts/t509_rank_transfer.py (--source fresh): early - прогоны logs/t485_hist/pool (Dukascopy, чистый старт, 2010-05-20..2014-12-01), "
         "ours - карточки фермы run_catalog/T528_FRESH (наша лента 2022-06-01..2026-07-15, надбавка книги); метрика: годовой доход ликвидации на пол копилки" % time.strftime("%Y-%m-%d %H:%M"),
         "",
         "  пара     n(early/ours/обе)  rho(early,ours)  ворота early->ours (drift/spread)  ours->early           законна  на mid   сделок early/ours (медиана)  чемпион early / ours"]
    for r in rows:
        g = r.get("gates") or {}
        c = r["champion"]
        L.append("  %-8s %3d/%3d/%3d       %-14s  %-33s %-21s %-8s %-8s %s / %s              %s / %s"
                 % (r["symbol"], r["n_early"], r["n_ours"], r["n"], _f(r["rho"], "%+.2f") if r.get("judged") else "не судится", _gate_text(g.get("early->ours")), _gate_text(g.get("ours->early")),
                    "да" if r.get("lawful") else "нет", "да" if r["symbol"] in dec["mid_pairs"] else "нет", _f(r["trades"].get("early"), "%.0f"), _f(r["trades"].get("ours"), "%.0f"),
                    _f(c.get("early")), _f(c.get("ours"))))
    L += ["", "  РАЗЛОЖЕНИЕ (rho между early и ours по половинам отношения; перенос несёт половина с rho выше 0.4):"]
    import t528_judge_0b as J
    for r in rows:
        if r.get("judged"):
            L.append("  %-8s rho дохода %s, rho пола %s: переносится %s" % (r["symbol"], _f(r.get("rho_income"), "%+.2f"), _f(r.get("rho_floor"), "%+.2f"), J.carried_by(r.get("rho_income"), r.get("rho_floor"))))
    L += ["", "  ЦЕЛЬ 0.8 (годовое отношение не ниже 0.8): " + "; ".join("%s early %d, ours %d" % (r["symbol"], r["ge08"]["early"], r["ge08"]["ours"]) for r in rows)]
    L += ["", "ПРАВИЛО ОСТАНОВКИ (названо оператору заранее): законных пар (rho > 0.4 и drift/spread < 1.0 в направлении early->ours) меньше %d из %d - кампания стоп, mid не считается." % (dec["stop_below"], len(rows)),
          "  законных: %d (%s); rho не ниже %.1f: %s; не судились: %s" % (len(dec["lawful"]), ", ".join(dec["lawful"]) or "-", LAX_RHO, ", ".join(dec["lax"]) or "-", ", ".join(dec["unjudged"]) or "нет")]
    word = {"go": "ИДЁМ НА MID: " + (", ".join(dec["mid_pairs"]) or "-") + ("; не пошли из-за потолка %d: %s" % (dec["cap"], ", ".join(dec["cut_by_cap"])) if dec["cut_by_cap"] else ""),
            "stop": "СТОП: законных меньше двух, mid не считается; вывод - ранг по истории не применим у семи пар, чемпионы остаются (кроме пары пилота USDJPY)",
            "incomplete": "НЕ СУДИТСЯ: законных меньше двух, но пар без данных %d - правило не применено, mid не считается, нужно достроить ячейки (docs/NIGHT_QUEUE.md, Q15)" % len(dec["unjudged"])}
    L.append("ВЕРДИКТ: " + word[dec["verdict"]])
    if farm_done:
        bad = farm_done.get("failed") or []
        L.append("ФЕРМА: цепочка закончила %s, отказ у пар: %s" % (farm_done.get("at"), ", ".join(bad) or "нет"))
    for sym, e in (errors or {}).items():
        L.append("  ОШИБКА %s: %s" % (sym, e))
    L += ["", "ЧИТАТЬ ТАК: rho - Spearman годового отношения между эпохами по кандидатам, у которых есть обе (чемпион и no-op не входят); ворота - мера scripts/rank_signal.py на сырых значениях (rho > 0.4 И drift/spread < 1.0), "
          "в обе стороны, как у пилота. ГРАНИЦА КОРПУСА: одна лента Dukascopy на эпоху и одна наша лента, настройки одной пары между собой зависимы, 100 настроек на пару отделяют rho 0.3 от 0.6 лишь грубо; "
          "семь пар - не десять."]
    return "\n".join(L) + "\n"


def family_state(base: str, markers_dir=None, alive=None) -> str:
    """'running' / 'failed' / 'done' over the marker FAMILY of a chain: <base>, <base>_r1, <base>_r2 ... detach_run.relaunch_markers gives a chain it re-launches after a blackout a NEW name
    (T547_farm -> T547_farm_r1 -> _r2: the scheduler task of the old name still exists) and removes the old marker, so a lookup by the original name alone would read 'done' (= no marker =
    finished clean) for a chain that is alive - and the screen would run on a half-built tape. Any live member = running; else any dead member with its marker = failed; no marker at all = done."""
    import re
    import after_job
    d = markers_dir or after_job.MARKERS
    pat = re.compile(r"^%s(_r\d+)?\.marker\.json$" % re.escape(base))
    names = sorted(fn[:-len(".marker.json")] for fn in os.listdir(d) if pat.match(fn))
    states = [after_job.job_state(nm, d, alive) for nm in names]
    return "running" if "running" in states else ("failed" if "failed" in states else "done")


def farm_chain_state(job: str = FARM_JOB, markers_dir=None, alive=None) -> str:
    try:
        return family_state(job, markers_dir, alive)
    except Exception:                                                # noqa: BLE001
        return "running"                                             # when in doubt the chain is alive: a screen that goes on too early reads a half-built tape


def run_screen(pairs=PAIRS, wait_farm: bool = False, metrics_of=None, log=print, store: str = STORE, sleep=time.sleep, clock=time.time, poll: float = 300.0,
               max_wait: float = SCREEN_WAIT_S, chain_state=farm_chain_state, report: str = SCREEN_REPORT) -> int:
    """The screen over the pairs from the documents that exist. With wait_farm the screen first waits for farm_done.json (written by the farm step whatever happened) or for the farm chain to be gone."""
    done_path = os.path.join(store, "farm_done.json")
    if wait_farm:
        t0 = clock()
        while not os.path.exists(done_path):
            state = chain_state()
            if state != "running":
                log("[T-547] сито: цепочка фермы не идёт (маркер: %s), считаю по тому, что есть" % state)
                break
            if clock() - t0 > max_wait:
                log("[T-547] сито: ферма не закончила за %d ч, считаю по тому, что есть" % int(max_wait // 3600))
                break
            sleep(poll)
    read = metrics_of or (lambda sym: _t().metrics(sym, log=lambda m: None, source="fresh"))
    rows, errors = [], {}
    for sym in pairs:
        try:
            table = read(sym)
        except Exception as exc:                                     # noqa: BLE001
            errors[sym] = "%s: %s" % (type(exc).__name__, str(exc)[:200])
            table = {}
        rows.append(screen_pair(sym, table))
    dec = decide(rows)
    fd = _read(done_path)
    text = render_screen(rows, dec, fd, errors)
    _write(os.path.join(store, "screen.json"), {"at": _now(), "rows": rows, "decision": dec, "errors": errors})
    os.makedirs(os.path.dirname(report), exist_ok=True)
    with io.open(report, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(text)
    log("[T-547] сито: вердикт %s, на mid %s" % (dec["verdict"], ", ".join(dec["mid_pairs"]) or "никто"))
    return 0


# ----------------------------------------------------------------------------------------------------------------------------------------------------------- 6. mid and the final judge
def run_mid(store: str = STORE, log=print, runner=None, progress=None, warm=None, workers: int = WORKERS) -> int:
    """The mid era for the pairs the screen sent on. A screen that said stop or incomplete (or no screen at all) sends nobody: the step says so and ends cleanly."""
    scr = _read(os.path.join(store, "screen.json"))
    if not scr:
        log("[T-547] mid: сита нет (logs/t528_stage1/screen.json) - считать нечего")
        return 2
    dec = scr["decision"]
    if dec["verdict"] != "go" or not dec["mid_pairs"]:
        log("[T-547] mid: вердикт сита %s - mid не считается" % dec["verdict"])
        return 0
    return run_local("mid", dec["mid_pairs"], workers, runner=runner, progress=progress, warm=warm, log=log, store=store)


def final_pair(sym: str, table: dict, min_both: int = MIN_BOTH) -> dict:
    """The three eras of one pair: the pilot judge's early<->mid numbers (gates in both directions, the halves), the screen's early->ours, and the mid->ours gate."""
    import rank_signal as RS
    import t528_judge_0b as J
    j = J.judge_pair(sym, table, None)
    s = screen_pair(sym, table, min_both)
    mid, ours = J._values(table, "mid"), J._values(table, "ours")
    both = [nm for nm in mid if nm in ours]
    mo = {}
    if len(both) >= min_both:
        a, b = [mid[nm] for nm in both], [ours[nm] for nm in both]
        mo = {"rho": RS.spearman(a, b), "mid->ours": RS.signal(a, b, "mid->ours"), "ours->mid": RS.signal(b, a, "ours->mid")}
    g = j.get("gates") or {}
    history = bool(g.get("early->mid", {}).get("allowed")) and bool(g.get("mid->early", {}).get("allowed"))
    return {"symbol": sym, "early_mid": j, "early_ours": s, "mid_ours": mo, "n_mid": len(mid), "history_lawful": history,
            "ge08": {"early": s["ge08"]["early"], "mid": sum(1 for v in mid.values() if v >= 0.8), "ours": s["ge08"]["ours"]}}


def judge_prediction(rows: list, dec: dict, finals: list, durations: dict, farm_failed: int = 0) -> list:
    """The registry prediction predict_1004s judged by NUMBERS: [(item, text)]. Every item names its number, a miss is named as a miss."""
    out = []
    w = lambda ok: "СБЫЛОСЬ" if ok else "ПРОМАХ"                    # noqa: E731
    law = dec["lawful"]
    out.append(("(а) законных пар 3 из 7 (разброс 2-4); USDCAD, GBPCHF, EURCAD да, AUDCAD и GBPNZD нет",
                "законных %d (%s): %s; названные: %s" % (len(law), ", ".join(law) or "-", w(len(law) == 3) if len(law) != 2 and len(law) != 4 else "СБЫЛОСЬ В РАЗБРОСЕ (2-4), не в точке",
                                                          ", ".join("%s %s" % (s, "законна" if s in law else "не законна") for s in ("USDCAD", "GBPCHF", "EURCAD", "AUDCAD", "GBPNZD")))))
    below = [r["symbol"] for r in rows if r.get("judged") and not r.get("lax")]
    out.append(("(б) пар с rho < 0.2 две или три (AUDCAD, GBPNZD, возможно EURUSD)", "их %d (%s): %s" % (len(below), ", ".join(below) or "-", w(len(below) in (2, 3)))))
    out.append(("(в) правило остановки не сработает", "вердикт сита %s: %s" % (dec["verdict"], w(dec["verdict"] != "stop"))))
    if finals:
        ok_hist = [f["symbol"] for f in finals if f["history_lawful"]]
        usd, others = ("USDCAD" in ok_hist) if any(f["symbol"] == "USDCAD" for f in finals) else None, [f for f in finals if f["symbol"] in ("EURCAD", "GBPCHF")]
        out.append(("(г) ворота early<->mid в обе стороны пропускают 1-2 пары из дошедших до mid; USDCAD да, EURCAD и GBPCHF нет",
                    "пропускают %d из %d (%s): %s; USDCAD %s; EURCAD и GBPCHF среди дошедших: %s" % (
                        len(ok_hist), len(finals), ", ".join(ok_hist) or "-", w(1 <= len(ok_hist) <= 2), "не дошла" if usd is None else ("да" if usd else "нет"),
                        ", ".join("%s %s" % (f["symbol"], "пропущена" if f["history_lawful"] else "не пропущена") for f in others) or "не дошли")))
        mid08 = sum(f["ge08"]["mid"] for f in finals)
        out.append(("(д) на mid ни одной настройки не ниже 0.8", "на mid не ниже 0.8: %d: %s" % (mid08, w(mid08 == 0))))
    e08 = sum(r["ge08"]["early"] for r in rows)
    pairs08 = [r["symbol"] for r in rows if r["ge08"]["early"]]
    out.append(("(д) на early не ниже 0.8 не более 15 настроек из 700, у одной-двух пар", "на early не ниже 0.8: %d (пары: %s): %s" % (e08, ", ".join(pairs08) or "-", w(e08 <= 15 and len(pairs08) <= 2))))
    le, fe = durations.get("early_h"), durations.get("farm_h")
    out.append(("(е) локальная цепочка early 17 +- 4 ч, ферма 12 +- 4 ч, отказов фермы не более 3 из 707",
                "early %s ч: %s; ферма %s ч: %s; отказов фермы %d: %s" % (_f(le, "%.1f"), "не измерено" if le is None else w(13 <= le <= 21), _f(fe, "%.1f"), "не измерено" if fe is None else w(8 <= fe <= 16),
                                                                     farm_failed, w(farm_failed <= 3))))
    return out


def render_final(rows: list, dec: dict, finals: list, preds: list) -> str:
    L = ["T-547 / T-528 ЭТАП 1, ДЕШЁВАЯ ФОРМА Б: ИТОГ (early -> ours для семи пар, mid для дошедших)",
         "ПРОИСХОЖДЕНИЕ: scripts/t528_stage1_cheap.py --final, %s; метрики scripts/t509_rank_transfer.py (--source fresh), та же метрика во всех эпохах: годовой доход ликвидации на пол копилки; "
         "сито: docs/reports/T528_stage1_screen.txt" % time.strftime("%Y-%m-%d %H:%M"), ""]
    L.append("  пара     n(mid)  rho(early,mid)  ворота early->mid / mid->early (drift/spread)          законна по истории  rho(mid,ours)  ворота mid->ours  не ниже 0.8: early/mid/ours")
    for f in finals:
        j, mo = f["early_mid"], f["mid_ours"]
        g = j.get("gates") or {}
        L.append("  %-8s %4d    %-14s  %-23s / %-23s %-19s %-13s  %-16s  %d / %d / %d"
                 % (f["symbol"], f["n_mid"], _f(j.get("rho"), "%+.2f") if j.get("rho") is not None else "не судится", _gate_text(g.get("early->mid")), _gate_text(g.get("mid->early")),
                    "да" if f["history_lawful"] else "нет", _f(mo.get("rho"), "%+.2f") if mo else "-", _gate_text(mo.get("mid->ours")) if mo else "-", f["ge08"]["early"], f["ge08"]["mid"], f["ge08"]["ours"]))
    L += ["", "  РАЗЛОЖЕНИЕ early-mid (rho по половинам отношения):"]
    import t528_judge_0b as J
    for f in finals:
        j = f["early_mid"]
        L.append("  %-8s rho дохода %s, rho пола %s: переносится %s" % (f["symbol"], _f(j.get("rho_income"), "%+.2f"), _f(j.get("rho_floor"), "%+.2f"), J.carried_by(j.get("rho_income"), j.get("rho_floor"))))
    L += ["", "СИТО early -> ours: законных %d (%s); вердикт %s; на mid ушли: %s." % (len(dec["lawful"]), ", ".join(dec["lawful"]) or "-", dec["verdict"], ", ".join(dec["mid_pairs"]) or "никто"),
          "", "ПРЕДСКАЗАНИЕ predict_1004s (записано 04.10 21:24 до прогонов), по пунктам:"]
    for item, text in preds:
        L.append("  %s -> %s" % (item, text))
    L += ["", "ЧИТАТЬ ТАК: законна по истории = ворота rank_signal разрешены в ОБЕ стороны между early и mid (как у пилота). Решение по этапу 2 (папки F1/F3, отбор) за оператором: "
          "этот отчёт ничего не выбирает и не заменяет чемпионов. ГРАНИЦА КОРПУСА: одна лента на эпоху, настройки пары зависимы, 100 настроек на пару, семь пар."]
    return "\n".join(L) + "\n"


def _hours(a, b):
    try:
        t0 = time.mktime(time.strptime(a, "%Y-%m-%dT%H:%M:%S"))
        t1 = time.mktime(time.strptime(b, "%Y-%m-%dT%H:%M:%S"))
        return (t1 - t0) / 3600.0
    except (TypeError, ValueError):
        return None


def run_final(pairs=PAIRS, metrics_of=None, log=print, store: str = STORE, report: str = FINAL_REPORT) -> int:
    scr = _read(os.path.join(store, "screen.json"))
    if not scr:
        log("[T-547] итог: сита нет - сначала --screen")
        return 2
    rows, dec = scr["rows"], scr["decision"]
    read = metrics_of or (lambda sym: _t().metrics(sym, log=lambda m: None, source="fresh"))
    finals = []
    for sym in dec["mid_pairs"]:
        try:
            finals.append(final_pair(sym, read(sym)))
        except Exception as exc:                                     # noqa: BLE001
            log("[T-547] итог %s: %s: %s" % (sym, type(exc).__name__, str(exc)[:200]))
    loc, farm = _read(os.path.join(store, "local.json"), {}) or {}, _read(os.path.join(store, "farm.json"), {}) or {}
    early = (loc.get("eras") or {}).get("early") or {}
    dur = {"early_h": _hours(early.get("started"), early.get("finished")), "farm_h": _hours(farm.get("started"), farm.get("finished"))}
    preds = judge_prediction(rows, dec, finals, dur, len(farm.get("failed") or []))
    text = render_final(rows, dec, finals, preds)
    _write(os.path.join(store, "final.json"), {"at": _now(), "finals": finals, "decision": dec, "durations": dur, "prediction": preds})
    os.makedirs(os.path.dirname(report), exist_ok=True)
    with io.open(report, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(text)
    return 0


# ----------------------------------------------------------------------------------------------------------------------------------------------------------- 7. chains, status, watcher
def chain_plans(py: str = "python") -> dict:
    """The two after_job plans. Every step is idempotent (the module doc); `heavy` steps wait for the machine's one heavy-driver slot (scripts/heavy_gate.py)."""
    def step(name, *args, heavy=False):
        s = {"name": name, "cmd": [py, "-u", "-X", "utf8", "scripts/t528_stage1_cheap.py"] + list(args)}
        if heavy:
            s["heavy"] = True
        return s
    return {
        LOCAL_JOB: {"job": "T547_none_waits", "then": [
            step("T-547: мини-прогон судим и код тот же", "--check-mini"),
            step("T-547 локально: early, 100 свежих настроек x 7 пар, два воркера", "--run", "early", heavy=True),
            step("T-547 сито early -> ours (ждёт цепочку фермы)", "--screen", "--wait-farm"),
            step("T-547 локально: mid для пар, прошедших сито", "--run", "mid", heavy=True),
            step("T-547 итог", "--final")]},
        FARM_JOB: {"job": "T547_none_waits", "then": [
            step("T-547: мини-прогон судим и код тот же", "--check-mini"),
            step("T-547 ферма: наша лента, 101 задание x 7 пар", "--farm")]}}


def write_plans(chains_dir: str = CHAINS, py: str = "python", log=print) -> list:
    out = []
    for job, plan in chain_plans(py).items():
        path = os.path.join(chains_dir, job + ".json")
        _write(path, plan)
        out.append(path)
        log("[T-547] план цепочки записан: %s" % os.path.relpath(path, ROOT))
    return out


def status_data(pairs=PAIRS, store: str = STORE, progress_local=None, progress_farm=None, chain_state=None) -> dict:
    """A snapshot of the campaign: phases, cells per pair and era, the two chains' markers, the screen and the final verdict. Cheap: existence checks only."""
    pl = progress_local or (lambda sym, era: local_progress(sym, era))
    pf = progress_farm or (lambda sym: farm_progress(sym))
    state = chain_state or farm_chain_state
    pr = {}
    for sym in pairs:
        try:
            pr[sym] = {"early": pl(sym, "early")["done"], "mid": pl(sym, "mid")["done"], "ours": pf(sym)["done"]}
        except Exception as exc:                                     # noqa: BLE001
            pr[sym] = {"error": "%s: %s" % (type(exc).__name__, str(exc)[:120])}
    scr = _read(os.path.join(store, "screen.json")) or {}
    fin = _read(os.path.join(store, "final.json")) or {}
    mini_rec = _read(os.path.join(store, "mini.json")) or {}
    try:
        import shutil
        free = shutil.disk_usage(ROOT).free / 2 ** 30
    except OSError:
        free = None
    return {"at": _now(), "prepared": bool(_read(os.path.join(store, "prepared.json"))), "mini": {"ok": mini_rec.get("ok"), "at": mini_rec.get("at")},
            "chains": {"local": state(LOCAL_JOB), "farm": state(FARM_JOB)}, "farm_done": bool(_read(os.path.join(store, "farm_done.json"))), "pairs": pr,
            "screen": (scr.get("decision") or {}).get("verdict"), "mid_pairs": (scr.get("decision") or {}).get("mid_pairs"), "final": bool(fin), "disk_free_gb": free}


def render_status(d: dict) -> str:
    L = ["T-547 (T-528 этап 1, форма Б) на %s" % d["at"],
         "  подготовка: %s; мини-прогон: %s (%s); цепочки: локальная %s, ферма %s; farm_done: %s; сито: %s%s; итог: %s; диск свободно %s ГБ"
         % ("есть" if d["prepared"] else "НЕТ", {True: "пройден", False: "НЕ ПРОЙДЕН", None: "не было"}[d["mini"]["ok"]], d["mini"]["at"] or "-", d["chains"]["local"], d["chains"]["farm"],
            "да" if d["farm_done"] else "нет", d["screen"] or "ещё нет", (" -> mid: " + ", ".join(d["mid_pairs"])) if d.get("mid_pairs") else "", "есть" if d["final"] else "нет", _f(d["disk_free_gb"], "%.0f")),
         "  пара      early   mid   ours (готовых ячеек)"]
    for sym, p in d["pairs"].items():
        L.append("  %-8s %5s %5s %5s" % (sym, p.get("early", p.get("error", "?")), p.get("mid", "-"), p.get("ours", "-")))
    L.append("  как возобновить после блэкаута: ничего руками - boot_recovery поднимает маркеры; проверка: python -X utf8 scripts/detach_run.py --list-markers (T547_local, T547_farm)")
    return "\n".join(L)


def watch(interval: float = 600.0, stall_s: float = 3600.0, digest_s: float = 1800.0, log=print, sleep=time.sleep, clock=time.time, data=status_data, rounds=None, min_free_gb: float = 8.0) -> int:
    """The Monitor feed: ONE line per event (a digest at most every digest_s, alarms at once). Alarms: a chain that is gone with its work unfinished, no new cell for stall_s while the chain is alive (the
    silent-stall class), the disk below min_free_gb, the screen/final appearing. Quiet otherwise - a line every poll would bury the one that matters."""
    last_total, last_move, last_digest, seen, k = None, clock(), -1e18, set(), 0
    while rounds is None or k < rounds:
        k += 1
        d = data()
        cells = sum((p.get("early", 0) or 0) + (p.get("mid", 0) or 0) + (p.get("ours", 0) or 0) for p in d["pairs"].values() if isinstance(p, dict) and "error" not in p)
        now = clock()
        if cells != last_total:
            last_total, last_move = cells, now
        events = []
        for name in ("local", "farm"):
            if d["chains"][name] == "failed" and (name, "failed") not in seen and not (name == "local" and d["final"]) and not (name == "farm" and d["farm_done"]):
                seen.add((name, "failed"))
                events.append("!!! цепочка %s: маркер есть, процесса нет (упала или умерла машина); поднимет boot_recovery или: detach_run.py --relaunch-markers" % name)
        alive = "running" in d["chains"].values()
        if alive and now - last_move > stall_s and ("stall", int(last_move)) not in seen:
            seen.add(("stall", int(last_move)))
            events.append("!!! молчание: ни одной новой ячейки за %d мин при живой цепочке (сторож тихих зависаний)" % int((now - last_move) // 60))
        if d["disk_free_gb"] is not None and d["disk_free_gb"] < min_free_gb and "disk" not in seen:
            seen.add("disk")
            events.append("!!! диск: свободно %.1f ГБ, меньше %.0f" % (d["disk_free_gb"], min_free_gb))
        if d["screen"] and "screen" not in seen:
            seen.add("screen")
            events.append("СИТО ГОТОВО: вердикт %s, на mid %s (docs/reports/T528_stage1_screen.txt)" % (d["screen"], ", ".join(d.get("mid_pairs") or []) or "никто"))
        if d["final"] and "final" not in seen:
            seen.add("final")
            events.append("ИТОГ ГОТОВ: docs/reports/T528_stage1_final.txt - дальше FINDINGS T-547.1 и сводка оператору (docs/NIGHT_QUEUE.md, Q15)")
        if events or now - last_digest >= digest_s:
            last_digest = now
            log(("[T-547] ячеек готово %d; цепочки %s/%s; сито %s" % (cells, d["chains"]["local"], d["chains"]["farm"], d["screen"] or "-")) if not events else "\n".join(events))
        if d["final"]:
            return 0
        if rounds is None or k < rounds:
            sleep(interval)
    return 0


# ----------------------------------------------------------------------------------------------------------------------------------------------------------- command line
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for flag in ("--prepare", "--check-prepared", "--mini", "--check-mini", "--farm", "--screen", "--final", "--write-plans", "--status", "--watch", "--self-test", "--wait-farm", "--json"):
        ap.add_argument(flag, action="store_true")
    ap.add_argument("--run", choices=("early", "mid"), help="the LOCAL step: all candidate runs of the era (heavy_gate recognises this very spelling as a heavy driver)")
    ap.add_argument("--interval", type=float, default=600.0)
    ap.add_argument("--pairs", default=",".join(PAIRS))
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    pairs = tuple(s.strip().upper() for s in a.pairs.split(",") if s.strip())
    if a.prepare:
        return prepare(pairs)
    if a.check_prepared:
        return check_prepared(pairs)
    if a.mini:
        return mini(pairs[0])
    if a.check_mini:
        return check_mini()
    if a.run or a.farm:
        rc = check_mini()                                            # every step that RUNS something re-checks the interlock: a file edited since the mini-run (by any session) stops it here
        if rc:
            return rc
    if a.run == "early":
        return run_local("early", pairs)
    if a.farm:
        return run_farm(pairs)
    if a.screen:
        return run_screen(pairs, wait_farm=a.wait_farm)
    if a.run == "mid":
        return run_mid()
    if a.final:
        return run_final(pairs)
    if a.write_plans:
        write_plans()
        return 0
    if a.status:
        d = status_data(pairs)
        print(json.dumps(d, ensure_ascii=False, indent=1) if a.json else render_status(d))
        return 0
    if a.watch:
        return watch(a.interval)
    ap.print_help()
    return 0


def self_test() -> int:
    import tempfile
    import rank_signal as RS

    # ---- a synthetic table of one pair: names f0..f(n-1), the yearly ratio per era, the halves and trades; the champion and the no-op carry a poison value that must never count
    def table(early, ours, mid=None, champ=None):
        t = {}
        for i, (x, y) in enumerate(zip(early, ours)):
            t["f%d" % i] = {"early": {"yearly": x, "income": x, "floor": 10.0, "trades": 100 + i}, "ours": {"yearly": y, "income": y, "floor": 10.0, "trades": 200 + i}}
            if mid is not None:
                t["f%d" % i]["mid"] = {"yearly": mid[i], "income": mid[i], "floor": 10.0, "trades": 150}
        t["champion"] = {"early": {"yearly": champ or 99.0}, "ours": {"yearly": 99.0}, "mid": {"yearly": 99.0}}
        t["noop"] = {"early": {"yearly": -99.0}, "ours": {"yearly": -99.0}}
        return t
    up = [i / 10.0 for i in range(80)]
    r = screen_pair("USDCAD", table(up, [x * 1.5 for x in up], champ=0.5))
    assert r["judged"] and r["n"] == 80 and abs(r["rho"] - 1.0) < 1e-12 and r["lawful"] and r["lax"], r                  # a perfect order, a modest scale change: lawful
    assert r["trades"]["early"] == statistics.median([100 + i for i in range(80)]) and r["champion"]["early"] == 0.5, r  # the champion is read for the report only, never as a candidate
    assert r["gates"]["early->ours"]["allowed"] and r["gates"]["ours->early"]["allowed"], r
    # a high rho with a level shift larger than the spread: the order transfers but the price of the transfer is above the spread -> lax, NOT lawful (the gate's second half)
    shift = screen_pair("EURCAD", table(up, [x + 50.0 for x in up]))
    assert shift["lax"] and not shift["lawful"] and shift["rho"] > 0.99, shift
    rev = screen_pair("GBPNZD", table(up, list(reversed(up))))
    assert not rev["lax"] and not rev["lawful"] and rev["rho"] < -0.99, rev
    few = screen_pair("AUDCAD", table(up[:MIN_BOTH - 1], up[:MIN_BOTH - 1]))
    assert not few["judged"] and few["rho"] is None and few["n"] == MIN_BOTH - 1 and not few["lawful"], few            # fewer than MIN_BOTH: never guessed
    edge = screen_pair("EURUSD", table(up[:MIN_BOTH], up[:MIN_BOTH]))
    assert edge["judged"], edge                                                                                           # exactly MIN_BOTH is enough
    ge = screen_pair("NZDUSD", table([0.8, 0.79] + [0.1] * 70, [0.8, 0.9] + [0.1] * 70))
    assert ge["ge08"] == {"early": 1, "ours": 2}, ge                                                                     # the 0.8 target counts "not below": 0.8 is in, 0.79 is out
    gate_lo = screen_pair("X", table(up, [0.0 if i % 2 else 1.0 for i in range(80)]))
    assert not gate_lo["lawful"], gate_lo                                                                                 # noise: no rank
    # the two directions are read on THEIR selection half: x against 2x has drift/spread 1.01 forward (not allowed) and 0.5 backward (allowed); "lawful" is the FORWARD one (early->ours)
    asym = screen_pair("Y", table(up, [x * 2.0 for x in up]))
    assert not asym["lawful"] and not asym["gates"]["early->ours"]["allowed"] and asym["gates"]["ours->early"]["allowed"] and asym["lax"], asym
    # ---- the stop rule and the choice for mid
    def row(sym, rho, lawful, judged=True):
        return {"symbol": sym, "judged": judged, "rho": rho if judged else None, "lawful": lawful, "lax": judged and rho >= LAX_RHO}
    seven = [row("USDCAD", 0.6, True), row("GBPCHF", 0.5, True), row("EURCAD", 0.3, False), row("NZDUSD", 0.2, False), row("EURUSD", 0.19, False), row("AUDCAD", 0.0, False), row("GBPNZD", -0.1, False)]
    d = decide(seven)
    assert d["verdict"] == "go" and d["lawful"] == ["USDCAD", "GBPCHF"] and d["mid_pairs"] == ["USDCAD", "GBPCHF", "EURCAD", "NZDUSD"] and d["lax"][3] == "NZDUSD", d       # 0.2 itself is lax, 0.19 is not
    assert decide(seven[:1] + seven[2:])["verdict"] == "stop" and decide(seven[:1] + seven[2:])["mid_pairs"] == [], decide(seven[:1] + seven[2:])                              # one lawful of six: stop, nobody goes on
    inc = decide([row("USDCAD", 0.6, True), row("GBPCHF", 0.0, False, judged=False), row("EURCAD", 0.1, False)])
    assert inc["verdict"] == "incomplete" and inc["unjudged"] == ["GBPCHF"] and inc["mid_pairs"] == [], inc                                                                   # missing data could flip the rule: not applied
    assert decide([row("A", 0.9, True), row("B", 0.9, False, judged=False)] * 1)["verdict"] == "incomplete"
    many = [row("P%d" % i, 0.9 - i * 0.05, True) for i in range(6)]
    dm = decide(many)
    assert dm["mid_pairs"] == ["P0", "P1", "P2", "P3"] and dm["cut_by_cap"] == ["P4", "P5"], dm                                                                               # the cap, descending rho
    assert decide([row("B", 0.5, True), row("A", 0.5, True)])["mid_pairs"] == ["A", "B"]                                                                                      # ties by name
    assert decide([row("A", 0.9, True), row("B", 0.8, True)], stop_below=2)["verdict"] == "go" and decide([row("A", 0.9, True)], stop_below=2)["verdict"] == "stop"
    # ---- the interlock of the mini-run
    with tempfile.TemporaryDirectory() as tmp:
        msgs = []
        assert check_mini(tmp, identity=lambda: {"a": "1"}, log=msgs.append) == 2 and "мини-прогон не пройден" in msgs[0], msgs                                                  # no mini-run: refused
        _write(os.path.join(tmp, "mini.json"), {"ok": False, "identity": {"a": "1"}, "pair": "X", "at": "t"})
        assert check_mini(tmp, identity=lambda: {"a": "1"}, log=msgs.append) == 2                                                                                                 # a failed mini-run: refused
        _write(os.path.join(tmp, "mini.json"), {"ok": True, "identity": {"a": "1", "core": "c"}, "pair": "X", "at": "t"})
        assert check_mini(tmp, identity=lambda: {"a": "1", "core": "c"}, log=msgs.append) == 0
        msgs.clear()
        assert check_mini(tmp, identity=lambda: {"a": "2", "core": "c"}, log=msgs.append) == 2 and "a" in msgs[0] and "правился" in msgs[0], msgs                                    # the code moved after the mini-run
        assert check_mini(tmp, identity=lambda: {"a": "1", "core": "c", "new_file": "z"}, log=lambda m: None) == 2                                                               # a NEW file of the path counts as moved
        # ---- judge of the mini-run numbers
        good_l = {"early": {"f1": 0.31, "f2": 0.12}, "trades": {"f1": 900, "f2": 800}, "champion_early": 0.07}
        good_f = {"ours": {"champion": 1.56, "f1": 0.4}, "champion_pool": 1.56}
        assert judge_mini(good_l, good_f) == (True, []), judge_mini(good_l, good_f)
        assert not judge_mini(dict(good_l, early={"f1": 0.07, "f2": 0.12}), good_f)[0]                                                                                           # a candidate equal to the champion: the patch did not fire
        assert not judge_mini(dict(good_l, early={"f1": 0.3, "f2": 0.3}), good_f)[0]                                                                                             # two candidates alike
        assert not judge_mini(dict(good_l, trades={"f1": 900, "f2": 0}), good_f)[0]                                                                                              # no trades
        assert not judge_mini(good_l, {"ours": {"champion": 1.2, "f1": 0.4}, "champion_pool": 1.56})[0]                                                                          # the champion does not reproduce the T-509 farm run
        assert judge_mini(good_l, {"ours": {"champion": 1.2, "f1": 0.4}, "champion_pool": None})[0]                                                                              # no reference: not judged against it
        assert not judge_mini(good_l, {"ours": {"champion": 1.56}, "champion_pool": 1.56})[0]                                                                                    # the candidate's card is missing
        assert not judge_mini({"early": {}}, good_f)[0]
        assert not judge_mini(dict(good_l, early={"f1": float("nan"), "f2": 0.1}), good_f)[0]
        # ---- prepare and the manifest
        pk = lambda sym: {"chosen": ["champion"] + ["f_%s%d" % (sym, i) for i in range(5)]}                                                                                       # noqa: E731
        assert prepare(("A", "B"), n=5, picker=pk, log=lambda m: None, store=tmp) == 0
        assert check_prepared(("A", "B"), 5, tmp, loader=pk, log=lambda m: None) == 0
        assert check_prepared(("A", "B"), 6, tmp, loader=pk, log=lambda m: None) == 2                                                                                             # another n
        other = lambda sym: {"chosen": ["champion"] + ["g_%s%d" % (sym, i) for i in range(5)]}                                                                                    # noqa: E731
        assert check_prepared(("A", "B"), 5, tmp, loader=other, log=lambda m: None) == 2                                                                                          # another draw
        assert prepare(("A",), n=9, picker=pk, log=lambda m: None, store=tmp) == 2                                                                                                # a short draw
        # ---- the local step: idempotent, retried once, a persistent failure RECORDED and the next pair goes on; a pass with at most 5% of its cells missing is complete
        done = {"A": set(), "B": set()}
        names = {"A": ["a%d" % i for i in range(10)], "B": ["b%d" % i for i in range(10)]}
        never = {"b3"}
        calls = []

        def prog(sym):
            miss = [nm for nm in names[sym] if nm not in done[sym]]
            return {"done": len(names[sym]) - len(miss), "total": len(names[sym]), "missing": miss}

        def runner(sym):
            calls.append(sym)
            for nm in names[sym]:
                if nm not in never:                                                                                                                                              # a cell in `never` crashes every time
                    done[sym].add(nm)
            return 0
        warmed = []
        rc = run_local("early", ("A", "B"), runner=runner, progress=prog, warm=warmed.append, log=lambda m: None, store=tmp, min_pair=5)
        assert rc == 0 and calls == ["A", "B", "B"] and sorted(warmed) == ["A", "B"], (rc, calls, warmed)                                                                                # 1 cell of 20 (5%) never finished: complete; A once, B twice (the retry), both warmed
        st = _read(os.path.join(tmp, "local.json"))
        assert st["eras"]["early"]["pairs"]["B"]["missing"] == ["b3"] and st["eras"]["early"]["pairs"]["A"]["missing"] == [] and st["eras"]["early"]["missing_total"] == 1, st      # ... and it is RECORDED
        never.add("b4")
        done["B"].clear()
        calls.clear()
        assert run_local("early", ("A", "B"), runner=runner, progress=prog, warm=lambda s: None, log=lambda m: None, store=tmp, min_pair=5) == 3 and calls == ["B", "B"], calls    # 2 of 20 (10%): NOT complete, the chain stops
        never.clear()
        calls.clear()
        assert run_local("early", ("A", "B"), runner=runner, progress=prog, warm=lambda s: None, log=lambda m: None, store=tmp, min_pair=5) == 0 and calls == ["B"], calls         # resumed: only B's missing cells
        calls.clear()
        assert run_local("early", ("A", "B"), runner=runner, progress=prog, warm=lambda s: None, log=lambda m: None, store=tmp, min_pair=5) == 0 and calls == [], calls          # all done: nothing to run
        done3 = {"A": set(), "B": set()}
        pr3 = lambda sym: {"done": len(done3[sym]), "total": 10, "missing": [nm for nm in names[sym] if nm not in done3[sym]]}                                                     # noqa: E731
        run3 = lambda sym: (done3[sym].update(names[sym]) if sym == "A" else None, 0)[1]                                                                                             # noqa: E731
        assert run_local("early", ("A", "B"), runner=run3, progress=pr3, warm=lambda s: None, log=lambda m: None, store=tmp, min_pair=5, tolerance=0.5) == 3                        # 10 of 20 is within the tolerance, but B has no cell at all
        assert run_local("early", ("A", "B"), runner=run3, progress=pr3, warm=lambda s: None, log=lambda m: None, store=tmp, min_pair=0, tolerance=0.5) == 0                        # ... and with no per-pair floor the same pass is complete
        boom = lambda sym: (_ for _ in ()).throw(RuntimeError("tape unreadable"))                                                                                                  # noqa: E731
        done2 = {"A": set(), "B": set()}
        pr2 = lambda sym: {"done": len(done2[sym]), "total": 10, "missing": [nm for nm in names[sym] if nm not in done2[sym]]}                                                     # noqa: E731
        assert run_local("mid", ("A",), runner=boom, progress=pr2, warm=lambda s: None, log=lambda m: None, store=tmp) == 3                                                       # an exception is a recorded failure, not a crash
        # ---- the farm step: a refusal is retried after a pause, farm_done.json always written
        outcomes = {"A": [2, 0], "B": [0]}
        seq = []
        fo = lambda sym: (seq.append(sym), outcomes[sym].pop(0))[1]                                                                                                               # noqa: E731
        sleeps = []
        fp = lambda sym: {"done": 101, "total": 101, "missing": []}                                                                                                               # noqa: E731
        assert run_farm(("A", "B"), farmer=fo, progress=fp, log=lambda m: None, store=tmp, sleep=sleeps.append, retry_gap_s=7.0) == 0 and seq == ["A", "B", "A"] and sleeps == [7.0], (seq, sleeps)
        fd = _read(os.path.join(tmp, "farm_done.json"))
        assert fd["failed"] == [] and set(fd["pairs"]) == {"A", "B"} and fd["pairs"]["A"]["attempt"] == 2, fd
        clock = iter([0.0, 1.0, 2.0, 100000.0, 100001.0, 100002.0, 200000.0, 200001.0]).__next__
        stuck = lambda sym: 2                                                                                                                                                     # noqa: E731
        assert run_farm(("A",), farmer=stuck, progress=fp, log=lambda m: None, store=tmp, sleep=lambda s: None, clock=clock, patience_s=50.0) == 2                                 # patience runs out
        fd = _read(os.path.join(tmp, "farm_done.json"))
        assert fd["failed"] == ["A"], fd                                                                                                                                          # the failure is WRITTEN, the screen is not left waiting for a miracle
        # ---- the screen waits for the farm, goes on when the chain is gone or the file appears; an unreadable pair is an error, not a crash
        os.remove(os.path.join(tmp, "farm_done.json"))
        ticks = []

        def fake_sleep(s):
            ticks.append(s)
            if len(ticks) == 2:
                _write(os.path.join(tmp, "farm_done.json"), {"at": "t", "pairs": {}, "failed": []})
        up2 = [i / 10.0 for i in range(80)]

        def metrics_of(sym):
            if sym == "BAD":
                raise OSError("corrupt document")
            return table(up2, up2)
        rep = os.path.join(tmp, "screen.txt")
        import io as _io
        import contextlib as _cl
        with _cl.redirect_stdout(_io.StringIO()):
            assert run_screen(("A", "B", "BAD"), wait_farm=True, metrics_of=metrics_of, log=lambda m: None, store=tmp, sleep=fake_sleep, clock=lambda: 0.0, poll=5.0, chain_state=lambda: "running", report=rep) == 0
        assert ticks == [5.0, 5.0], ticks                                                                                                                                         # waited exactly until the file appeared
        scr = _read(os.path.join(tmp, "screen.json"))
        assert scr["decision"]["verdict"] == "go" and scr["decision"]["mid_pairs"] == ["A", "B"] and "BAD" in scr["errors"] and "OSError" in scr["errors"]["BAD"], scr
        text = open(rep, encoding="utf-8").read()
        assert "ПРОИСХОЖДЕНИЕ" in text.splitlines()[1] and "ВЕРДИКТ: ИДЁМ НА MID: A, B" in text and "ОШИБКА BAD" in text and "ГРАНИЦА КОРПУСА" in text, text
        ticks.clear()
        os.remove(os.path.join(tmp, "farm_done.json"))
        with _cl.redirect_stdout(_io.StringIO()):
            run_screen(("A",), wait_farm=True, metrics_of=metrics_of, log=lambda m: None, store=tmp, sleep=fake_sleep, clock=lambda: 0.0, poll=5.0, chain_state=lambda: "failed", report=rep)
        assert ticks == [], ticks                                                                                                                                                 # a dead farm chain is not waited for
        # ---- mid: only for the pairs the screen sent on; a stop sends nobody; no screen is refused
        mid_calls = []
        for bad_verdict in ("stop", "incomplete"):                                                                                                                                # the verdict alone decides: even a screen.json that still lists a pair sends nobody
            _write(os.path.join(tmp, "screen.json"), {"decision": {"verdict": bad_verdict, "mid_pairs": ["A"]}})
            assert run_mid(tmp, log=lambda m: None, runner=lambda s: mid_calls.append(s) or 0) == 0 and mid_calls == [], bad_verdict
        _write(os.path.join(tmp, "screen.json"), {"decision": {"verdict": "go", "mid_pairs": []}})
        assert run_mid(tmp, log=lambda m: None, runner=lambda s: mid_calls.append(s) or 0) == 0 and mid_calls == []                                                                # go with nobody to send: nothing runs
        _write(os.path.join(tmp, "screen.json"), {"decision": {"verdict": "go", "mid_pairs": ["A"]}})
        done3 = set()
        names3 = ["a%d" % i for i in range(4)]
        assert run_mid(tmp, log=lambda m: None, runner=lambda s: (mid_calls.append(s), done3.update(names3), 0)[2],
                       progress=lambda s: {"done": len(done3), "total": 4, "missing": [n for n in names3 if n not in done3]}, warm=lambda s: None) == 0 and mid_calls == ["A"]
        os.remove(os.path.join(tmp, "screen.json"))
        assert run_mid(tmp, log=lambda m: None) == 2
        # ---- the final: three eras, the history gate in both directions, the prediction judged by numbers
        mid_vals = [x * 1.5 for x in up2]                                                                                                                                         # 2x would put the drift over the spread (gate 1.01): the data of a lawful pair is a modest rescale
        fp3 = final_pair("USDCAD", table(up2, up2, mid=mid_vals))
        assert fp3["history_lawful"] and fp3["n_mid"] == 80 and fp3["mid_ours"]["mid->ours"]["allowed"] and fp3["ge08"]["mid"] == sum(1 for v in mid_vals if v >= 0.8), fp3
        fp4 = final_pair("EURCAD", table(up2, up2, mid=list(reversed(up2))))
        assert not fp4["history_lawful"] and fp4["early_mid"]["rho"] < -0.99, fp4
        fp5 = final_pair("GBPCHF", table(up2, up2, mid=[x * 2.0 for x in up2]))                                                                                                   # one direction allowed, the other not: "both directions" is AND, not OR
        assert fp5["early_mid"]["gates"]["mid->early"]["allowed"] and not fp5["early_mid"]["gates"]["early->mid"]["allowed"] and not fp5["history_lawful"], fp5
        rows3 = [screen_pair("USDCAD", table(up2, up2)), screen_pair("AUDCAD", table(up2, list(reversed(up2))))]
        pr = judge_prediction(rows3, decide(rows3), [fp3, fp4], {"early_h": 17.0, "farm_h": 20.0}, 5)
        txt = " ".join(t for _, t in pr)
        assert any("ПРОМАХ" in t for _, t in pr) and "СБЫЛОСЬ" in txt and any("отказов фермы 5: ПРОМАХ" in t for _, t in pr) and any("ферма 20.0 ч: ПРОМАХ" in t for _, t in pr), pr
        assert "early 17.0 ч: СБЫЛОСЬ" in txt, txt
        assert any("(в)" in i and "stop" in t for i, t in pr)                                                                                                                      # one lawful of two: the stop rule fired, so (в) is a miss
        ftxt = render_final(rows3, decide(rows3), [fp3, fp4], pr)
        assert "ПРОИСХОЖДЕНИЕ" in ftxt.splitlines()[1] and "ПРЕДСКАЗАНИЕ predict_1004s" in ftxt and "ГРАНИЦА КОРПУСА" in ftxt, ftxt
        # ---- plans: both chains check the mini-run first, the local heavy steps are heavy, the screen waits for the farm, the farm chain has no heavy step
        plans = chain_plans()
        loc, frm = plans[LOCAL_JOB]["then"], plans[FARM_JOB]["then"]
        assert [" ".join(s["cmd"][5:]) for s in loc] == ["--check-mini", "--run early", "--screen --wait-farm", "--run mid", "--final"], loc
        assert [bool(s.get("heavy")) for s in loc] == [False, True, False, True, False] and [s["cmd"][-1] for s in frm] == ["--check-mini", "--farm"] and not any(s.get("heavy") for s in frm), plans
        assert all(s["cmd"][:4] == ["python", "-u", "-X", "utf8"] for s in loc + frm)
        paths = write_plans(tmp, log=lambda m: None)
        assert sorted(os.path.basename(p) for p in paths) == [FARM_JOB + ".json", LOCAL_JOB + ".json"] and _read(paths[0])["then"], paths
        # ---- status and the watcher
        sd = status_data(("A", "B"), store=tmp, progress_local=lambda s, e: {"done": {"early": 10, "mid": 0}[e]}, progress_farm=lambda s: {"done": 101}, chain_state=lambda j: "running")
        assert sd["pairs"]["A"] == {"early": 10, "mid": 0, "ours": 101} and sd["chains"] == {"local": "running", "farm": "running"} and sd["mini"]["ok"] is True, sd
        assert "T-547" in render_status(sd) and "boot_recovery" in render_status(sd)
        bad = status_data(("A",), store=tmp, progress_local=lambda s, e: (_ for _ in ()).throw(OSError("no file")), progress_farm=lambda s: {"done": 0}, chain_state=lambda j: "done")
        assert "error" in bad["pairs"]["A"], bad
        feed = []
        snaps = [dict(sd, disk_free_gb=30.0), dict(sd, disk_free_gb=30.0), dict(sd, disk_free_gb=30.0, chains={"local": "running", "farm": "running"})]
        clk = iter([0.0, 100.0, 4000.0, 8000.0]).__next__                                                                                                                         # init, then the three polls: the cell count moves at 100 s only
        watch(interval=0, stall_s=3600.0, digest_s=1e9, log=feed.append, sleep=lambda s: None, clock=clk, data=iter(snaps).__next__, rounds=3)
        assert sum("молчание" in x for x in feed) == 1, feed                                                                                                                       # no new cell for over an hour with the chain alive: ONE alarm
        feed.clear()
        gone = dict(sd, chains={"local": "failed", "farm": "running"}, final=False, farm_done=False, disk_free_gb=3.0, screen="go", mid_pairs=["A"])
        watch(interval=0, log=feed.append, sleep=lambda s: None, clock=iter([0.0, 1.0, 2.0]).__next__, data=iter([gone, gone]).__next__, rounds=2)
        joined = "\n".join(feed)
        assert joined.count("цепочка local") == 1 and "диск: свободно 3.0" in joined and "СИТО ГОТОВО" in joined, feed                                                                # each alarm once, however many polls
        feed.clear()
        done_snap = dict(sd, final=True, chains={"local": "done", "farm": "done"}, farm_done=True)
        assert watch(interval=0, log=feed.append, sleep=lambda s: None, clock=lambda: 0.0, data=lambda: done_snap, rounds=None) == 0 and any("ИТОГ ГОТОВ" in x for x in feed), feed
    # ---- the progress counters read the file system the way the steps write it
    with tempfile.TemporaryDirectory() as tmp:
        for nm in ("f1", "f3"):
            open(os.path.join(tmp, nm + ".run"), "w").close()
        lp = local_progress("S", "early", names=["f1", "f2", "f3"], path_of=lambda e, nm: os.path.join(tmp, nm + ".run"))
        assert lp == {"done": 2, "total": 3, "missing": ["f2"]}, lp
        os.makedirs(os.path.join(tmp, "S"))
        open(os.path.join(tmp, "S", "champion.json"), "w").close()
        open(os.path.join(tmp, "S", "f1.json.gz"), "w").close()
        fp5 = farm_progress("S", names=["f1", "f2"], catalog=tmp)
        assert fp5 == {"done": 2, "total": 3, "missing": ["f2"]}, fp5                                                                                                              # .json and .json.gz both count, the champion is one more job
    assert RS.RHO_MIN == 0.4 and RS.RATIO_MAX == 1.0, "the gate this instrument calls is not the one the registry text names (rho > 0.4 and drift/spread < 1.0)"
    print("t528_stage1_cheap self-test: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
