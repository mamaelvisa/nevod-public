#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# table:ok - a bit-for-bit comparison of document pairs (a farm replay against the old local twin): no lever verdict, no income claim, no money column
"""T-595 DEBT (queue row Q88): THE TWIN REPLAY - the 80 ceiling-15 twins of the five lever legs re-run on the CURRENT core on the farm and compared with the old twins BIT FOR BIT.

WHY.  docs/reports/T595_lever_paired_5legs.txt judges the lever arms tp70 / st130 (160 documents, run 18-19.10) against ceiling-15 TWINS (p15_<hex>, run 16-17.10).  The engine files changed
on 18.10 12:48 (commit 22d4f45c, T-600 / T-515: the stale 'Invalid stops' fallback reset at basket birth and in _close_all, the PauseOnClose unit, the depth re-entry gate sign, the in-run
sweep switch of the interleaved drivers).  So the twins ran on the core BEFORE that window and the arms AFTER it, and nobody proved the twins would be the same on today's core (the independent
reader, docs/reports/T595_reader_recount.txt, wording U1; FINDINGS T-595.5).  This script is the paired no-op control: the same twin documents, the same run, on today's core, and a bit comparison.

THE SET.  Legs AUDCAD EURUSD NZDCHF NZDUSD USDCAD; per leg the candidates of logs/t509/levp_<SYM>.json (the parents f_<hex> of its chosen arms, 8 a leg); per candidate the twin document
logs/t485_hist/pool/<SYM>_p15_<hex>_<window>.json.gz in both windows (early 2010-05-20..2014-12-01, mid 2015-01-20..2022-05-01).  Exactly the twins that exist are emitted (80 on 19.10).

THE SAME RUN.  Every row takes catalog, run_id, config_patch, static, driver (interleaved or per_side), swap and the arm name from the LOCAL DOCUMENT; the champion card of the document must be the
champion of today (else t614 --run, which resolves the champion by pair, would run another base: the emitter refuses).  The row also carries the digest of the local document, so a twin rewritten
after the plan was emitted is caught at comparison time and never counted as identical.  The sub-directory is 'pool' (where the local twin lives): farm documents land in
logs/t614_farm_pool/pool/<SYM>_p15_<hex>_<window>.farm.json.gz, and the keys of the jobs start with 'pool__' - which sorts BEFORE the keys of the T-613 stage-1 fleet (s1a__ .. s1d__), so a job of this
tool does not wait behind the whole of that fleet's queue on the farm (the scheduler takes pending jobs in key order).

THE PLAN IS ALSO A t614 PLAN.  The rows hold {sym, era, arm, config_patch, static, interleaved, sub, swap} - the schema `t614_farm_hist.py --run` takes - plus extra keys it ignores
(kind, cand, catalog, run_id, champion, local_ref, local_digest, local_cycles, local_micro, local_ticks).  --launch builds its jobs from the rows' own catalog and run_id (the same keys and the same
memory price as t614's plan_jobs when the champion is unchanged: the self-test proves it).

DEFINITIONS (fixed before any result was read).
  BIT-IDENTICAL   every key the two documents share, except the machine's own (seconds, peak_memory_mb), has the same canonical JSON (sorted keys, repr floats), AND the two key sets are equal.
                  The comparison is t614_farm_hist.compare_docs (sections, first differing cycle by index, first differing hour) plus a check over ALL keys, so a key that only one side carries is a difference.
  MICRO-CYCLE     a closed one-knee cycle that lived 10 seconds or less: the signature of the stale 'Invalid stops' fallback (T-515), counted from the LOCAL twin; it is the EXPOSURE of a twin to the
                  changed core path, and a replay that is identical on a twin with many micro-cycles is stronger evidence than on a twin with none.
  THE MINI-RUN    two twins of two different legs, one early and one mid, chosen by the rule below, run through the SAME launcher as the full replay (--launch), judged by the same comparison.

COMMANDS.
    python -X utf8 scripts/t595_twin_replay.py --self-test
    python -X utf8 scripts/t595_twin_replay.py --emit [--write logs/t595/plan_twin_replay.json]   # reads the local twins, writes the plan (refuses on a problem)
    python -X utf8 scripts/t595_twin_replay.py --check-plan [PLAN]                                  # the lint: shape, champion of today, one key per job, tapes verified on the farm, local twins present
    python -X utf8 scripts/t595_twin_replay.py --mini [--dry]                                       # two twins on the farm, judged; writes docs/reports/T595_twin_replay_mini.txt
    python -X utf8 scripts/t595_twin_replay.py --launch [PLAN] [--legs A,B] [--era early|mid] [--dry] [--poll-s 300]
                                                                                                    # refuses unless `t614_farm_hist.py --check-code` exits 0 and the lint is clean; resumes by key
    python -X utf8 scripts/t595_twin_replay.py --compare [PLAN] [--legs A,B] [--era early|mid] [--out PATH]   # every replayed twin against the old one; writes docs/reports/T595_twin_replay.txt

THE MINI-RUN RULE.  Among the rows whose tapes are verified on the farm, the early twin with the most micro-cycles (ties: more cycles, then plan order), and the mid twin with the most micro-cycles of a
DIFFERENT leg.  PREDICTION (written before the first run; the miss is named with a number): both twins are bit-identical to their old documents.  Grounds: T-600.1 reports no champion number moved over the
window of 18.10; 64 of 64 twins equal their f_ parents of 04-06.10 across the window of 11.10; the T-614 parity of 19.10 is bit-identical on 6 of 6 triples, among them documents written before the
18.10 window.  THE MISS: ONE differing bit in ONE of the two documents (the first differing cycle is then named by index and printed with both cycles).

WHAT EACH OUTCOME MEANS FOR THE T-595.5 CLAIM ('the twins and the lever arms ran on the same code'), as the queue row Q88 sets it:
  80 of 80 identical     the claim is PROVEN: close the debt in T-595 (a note, and a FINDINGS correction line to T-595.5).
  any twin different     the claim is NOT proven: the first differing cycle of each is named; restate the five-leg lever numbers against the NEW twins (the arms ran 18-19.10, after the 18.10 12:48 window).
  fewer than 80 compared INCOMPLETE: nothing is closed and nothing is restated; the missing twins are listed.

Nothing in python_bridge or in an existing script is edited.  The farm side is scripts/t614_farm_hist.py (shipped code tree, tapes, scheduler); this script reads and writes only logs/t595, the two
reports under docs/reports and (through t614) logs/t614_farm_pool/pool.

Provenance: written 19.10.2026, task T-595 (builder brief of the duty session, queue row Q88).
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t614_farm_hist as T14                   # noqa: E402 - the farm path: make_job, run_jobs, collect, compare_docs, check-code (never edited)
import t614_farm_worker as W                   # noqa: E402 - effective_patch, canon

PROV = T14.PROV                                # the Cyrillic word the T-612 report opens its second line with
LEGS = ("AUDCAD", "EURUSD", "NZDCHF", "NZDUSD", "USDCAD")
ERAS = ("early", "mid")
TWIN_PREFIX = "p15_"
SUB = "pool"
MICRO_SECONDS = 10.0                           # a one-knee cycle closed within 10 seconds: the signature of the stale fallback (the reader of T-595, section (8))
LOG_DIR = os.path.join(ROOT, "logs", "t595")
PLAN_PATH = os.path.join(LOG_DIR, "plan_twin_replay.json")
REPORT = os.path.join(ROOT, "docs", "reports", "T595_twin_replay.txt")
MINI_REPORT = os.path.join(ROOT, "docs", "reports", "T595_twin_replay_mini.txt")
LEVP_PATH = os.path.join(ROOT, "logs", "t509", "levp_%s.json")
HIST_DIR = os.path.join(ROOT, "logs", "t485_hist")
ROW_KEYS = ("sym", "era", "arm", "config_patch", "static", "interleaved", "sub", "swap", "kind", "cand", "catalog", "run_id", "champion", "local_ref", "local_digest")
ST_IDENTICAL, ST_DIFFERENT, ST_PENDING, ST_UNREADABLE, ST_STALE = "identical", "different", "pending", "unreadable", "stale_local"
EXPECTED_TWINS = 80                            # 5 legs x 8 candidates x 2 windows on 19.10: the number the full replay is named by in the outcome text


def say(msg):
    print("%s %s" % (time.strftime("%H:%M:%S"), msg))
    sys.stdout.flush()


def live_champion(sym: str) -> tuple:
    """(catalog, run id) of the champion of today, by the resolver run_history uses (imported late: the self-test never loads the engine's modules)."""
    import t485_reserve as R
    return R.champion_ref(sym)


def stage1_module():
    """scripts/t613_stage1.py, imported late: its launcher pattern (fleet by memory, chunked collection with a scheduler restart) is reused, not copied."""
    import t613_stage1
    return t613_stage1


# ============================================================================== files

def sha_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def file_sha(path: str) -> str:
    with open(path, "rb") as f:
        return sha_bytes(f.read())


def write_json(obj, path: str) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=True, indent=1, sort_keys=True)
    os.replace(tmp, path)
    return path


def write_text(text: str, path: str) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return path


def load_plan(path: str) -> list:
    with io.open(path, encoding="utf-8") as f:
        obj = json.load(f)
    if not isinstance(obj, list):
        raise SystemExit("[T-595] %s is not a plan (a list of jobs)" % path)
    return obj


def read_levp(sym: str, pattern: str = LEVP_PATH) -> dict:
    with io.open(pattern % sym, encoding="utf-8") as f:
        return json.load(f)


# ============================================================================== the set of twins and the rows

def candidates_of(levp: dict) -> list:
    """The candidate hex ids of a levp document, in chosen order, each once: the f_<hex> parents of its chosen arms (the twin of a candidate is p15_<hex>)."""
    out = []
    for nm in levp["chosen"]:
        if nm == "champion":
            continue
        parent = (levp.get("parent_of") or {}).get(nm) or ("f_" + nm.split("_", 1)[1])
        hexid = parent.split("_", 1)[1]
        if hexid not in out:
            out.append(hexid)
    return out


def twin_rel(sym: str, hexid: str, era: str) -> str:
    """The twin document relative to logs/t485_hist: pool/<SYM>_p15_<hex>_<d0>_<d1>.json.gz."""
    d0, d1 = T14.era_window(era)
    return "pool/" + T14.doc_stem(sym, TWIN_PREFIX + hexid, d0, d1) + ".json.gz"


def is_micro(c: dict) -> bool:
    """A closed one-knee cycle that lived MICRO_SECONDS seconds or less."""
    return bool(c.get("closed")) and c.get("levels") == 1 and (c.get("lifetime_hours") or 0.0) <= MICRO_SECONDS / 3600.0


def micro_count(cycles) -> int:
    return sum(1 for c in (cycles or []) if is_micro(c))


def champion_text(ref) -> str:
    return "%s/%s" % (ref[0], str(ref[1])[:8])


def twin_row(sym: str, era: str, hexid: str, doc: dict, rel: str, champion) -> tuple:
    """(row, problems) of one local twin document.  A problem means the document is not a faithful basis of a replay (another window, symbol, champion, deposit, or a document that does not say
    swap / static / driver, which only documents older than T-582 / T-594 lack)."""
    d0, d1 = T14.era_window(era)
    bad = []
    arm = doc.get("arm") or ""
    if arm != TWIN_PREFIX + hexid:
        bad.append("%s: arm is %r, the candidate is %s" % (rel, arm, TWIN_PREFIX + hexid))
    if doc.get("symbol") != sym:
        bad.append("%s: symbol is %r" % (rel, doc.get("symbol")))
    if list(doc.get("window") or []) != [d0, d1]:
        bad.append("%s: window is %r, the era is %s..%s" % (rel, doc.get("window"), d0, d1))
    if (doc.get("catalog"), str(doc.get("run_id"))[:8]) != (champion[0], str(champion[1])[:8]):
        bad.append("%s: the document ran on %s/%s, the champion of today is %s (t614 --run would run another base)" % (rel, doc.get("catalog"), str(doc.get("run_id"))[:8], champion_text(champion)))
    if doc.get("deposit") != T14.HIST_DEPOSIT:
        bad.append("%s: deposit is %r, run_history's is %r" % (rel, doc.get("deposit"), T14.HIST_DEPOSIT))
    if not doc.get("config_patch"):
        bad.append("%s: no config_patch (an arm and its patch come together)" % rel)
    for k in T14.SOFT:
        if k not in doc:
            bad.append("%s: the document does not carry %r (older than T-582 / T-594): the replay cannot know it" % (rel, k))
    if doc.get("driver") not in (None, "per_side", "interleaved"):
        bad.append("%s: unknown driver %r" % (rel, doc.get("driver")))
    cycles = doc.get("cycles_raw") or []
    row = {"sym": sym, "era": era, "arm": arm, "config_patch": dict(doc.get("config_patch") or {}), "static": bool(doc.get("static")), "interleaved": doc.get("driver") == "interleaved",
           "sub": SUB, "swap": doc.get("swap") or "on", "kind": "twin", "cand": hexid, "catalog": doc.get("catalog"), "run_id": str(doc.get("run_id"))[:8], "champion": champion_text(champion),
           "local_ref": rel, "local_digest": T14.digest(doc)[:16], "local_cycles": len(cycles), "local_micro": micro_count(cycles), "local_ticks": doc.get("ticks")}
    return row, bad


def build_rows(legs, levp_of, read_doc, exists, champion_of, hist_dir=HIST_DIR, sidecars_of=None) -> tuple:
    """(rows, problems, notes) for the legs: every twin that exists, in leg / era / candidate order.  A twin that does not exist is a NOTE (exactly the twins that exist are emitted); a document
    that cannot be a basis of the replay, a levp built around another champion, an injected run or an empty set is a PROBLEM."""
    sidecars_of = sidecars_of or T14.injection_sidecars
    rows, problems, notes = [], [], []
    for sym in legs:
        champion = champion_of(sym)
        levp = levp_of(sym)
        ref = levp.get("champion_ref") or {}
        if (ref.get("catalog"), str(ref.get("run_id"))[:8]) != (champion[0], str(champion[1])[:8]):
            problems.append("%s: logs/t509/levp_%s.json was built around %s/%s, the champion of today is %s" % (sym, sym, ref.get("catalog"), str(ref.get("run_id"))[:8], champion_text(champion)))
        n_leg = 0
        for era in ERAS:
            for hexid in candidates_of(levp):
                rel = twin_rel(sym, hexid, era)
                path = os.path.join(hist_dir, *rel.split("/"))
                if not exists(path):
                    notes.append("absent, not emitted: %s" % rel)
                    continue
                side = sidecars_of(path)
                if side:
                    problems.append("%s has a sidecar (%s): the run was changed in process, a config_patch does not carry it" % (rel, os.path.basename(side[0])))
                    continue
                row, bad = twin_row(sym, era, hexid, read_doc(path), rel, champion)
                problems += bad
                rows.append(row)
                n_leg += 1
        if n_leg == 0:
            problems.append("%s: no twin document exists in either window" % sym)
    seen = {}
    for r in rows:
        k = (r["sym"], r["era"], r["cand"])
        if k in seen:
            problems.append("duplicate row %s" % (k,))
        seen[k] = True
    return rows, problems, notes


# ============================================================================== jobs, lint

@contextlib.contextmanager
def cached_cards():
    """Memoises t614.card_of for the duration of a command: a champion card is read and digested in about a second and the lint, the jobs and run_jobs ask for it once per JOB.  Restored on exit."""
    orig = T14.card_of
    memo = {}

    def card_of(catalog, run_id):
        k = (catalog, str(run_id)[:8])
        if k not in memo:
            memo[k] = orig(catalog, run_id)
        return memo[k]
    T14.card_of = card_of
    try:
        yield
    finally:
        T14.card_of = orig


def jobs_of(rows: list, card_fn=None) -> list:
    """The t614 jobs of the rows, each from the row's OWN catalog and run id (not the champion resolver), priced at t614's default for its window (14964 MB early, 27369 MB mid)."""
    card_fn = card_fn or T14.card_of
    jobs = []
    for r in rows:
        d0, d1 = T14.era_window(r["era"])
        jobs.append(T14.make_job(r["sym"], d0, d1, arm=r["arm"], config_patch=r["config_patch"], static=bool(r["static"]), interleaved=bool(r["interleaved"]), swap=r.get("swap", "on"),
                                 sub=r["sub"], catalog=r["catalog"], run_id=r["run_id"], est_mb=T14.default_est_mb(d0, d1), card=card_fn(r["catalog"], r["run_id"])))
    return jobs


def tape_gaps(rows: list, jobs: list, files_of, manifest) -> dict:
    """{(sym, era): [tape files not verified on the farm]} - one job per (pair, era) cell is enough, the tapes of a cell do not depend on the candidate."""
    cells = {}
    for r, j in zip(rows, jobs):
        cells.setdefault((r["sym"], r["era"]), j)
    gaps = {}
    for cell, j in sorted(cells.items()):
        miss = T14.check_tapes_on_farm([files_of(j)], manifest)
        if miss:
            gaps[cell] = miss
    return gaps


def check_plan(rows: list, champion_of, card_fn=None, files_of=None, manifest=None, written=None, exists=os.path.exists, hist_dir=HIST_DIR) -> dict:
    """The lint of a plan, with nothing sent anywhere.  {'n', 'problems', 'warnings', 'to_run', 'keys', 'jobs', 'gaps'}."""
    files_of = files_of or T14.job_files
    manifest = manifest if manifest is not None else T14.load_manifest()
    written = written or T14.already_written
    bad, warn = [], []
    shaped = []
    for i, r in enumerate(rows):
        miss = [k for k in ROW_KEYS if k not in r]
        if miss:
            bad.append("row %d lacks %s" % (i, ",".join(miss)))
            continue
        if r["era"] not in ERAS or r["sym"] not in LEGS or r["kind"] != "twin" or not str(r["arm"]).startswith(TWIN_PREFIX):
            bad.append("row %d (%s %s %s): pair, era, kind or arm outside the design" % (i, r["sym"], r["era"], r["arm"]))
            continue
        try:
            W.effective_patch(r["config_patch"], r["arm"], r.get("static"))
        except ValueError as e:
            bad.append("row %d (%s %s): %s" % (i, r["sym"], r["arm"], e))
            continue
        shaped.append(r)
    nows = {}
    for r in shaped:
        if r["sym"] not in nows:
            nows[r["sym"]] = champion_text(champion_of(r["sym"]))
        if r["champion"] != nows[r["sym"]] or "%s/%s" % (r["catalog"], str(r["run_id"])[:8]) != nows[r["sym"]]:
            bad.append("%s %s %s: the champion of today is %s, the row was built around %s (re-emit the plan)" % (r["sym"], r["era"], r["arm"], nows[r["sym"]], r["champion"]))
    jobs = jobs_of(shaped, card_fn) if shaped and not bad else []
    keys = [j["key"] for j in jobs]
    dup = sorted({k for k in keys if keys.count(k) > 1})
    if dup:
        bad.append("%d duplicate job keys, first: %s" % (len(dup), dup[0]))
    gaps = {}
    if jobs:
        try:
            gaps = tape_gaps(shaped, jobs, files_of, manifest)
        except Exception as e:                                       # noqa: BLE001 - a lint reports, it does not die
            bad.append("the tape files cannot be resolved: %s" % str(e)[:160])
    for (sym, era), miss in sorted(gaps.items()):
        bad.append("%s %s: tape files not verified on the farm: %s" % (sym, era, ", ".join(miss[:3])))
    if gaps:
        syms = sorted({s for s, _e in gaps})
        warn.append("the tapes of %s are not on the farm: python -X utf8 scripts/t614_farm_hist.py --tapes %s   (then check again)" % (",".join(syms), ",".join(syms)))
    nref = 0
    for r in shaped:
        if not exists(os.path.join(hist_dir, *r["local_ref"].split("/"))):
            nref += 1
            if nref <= 3:
                bad.append("the local twin is missing: %s" % r["local_ref"])
    if nref > 3:
        bad.append("%d local twins missing in all" % nref)
    to_run = sum(1 for j in jobs if not written(j)) if jobs else 0
    return {"n": len(rows), "problems": bad, "warnings": warn, "to_run": to_run, "keys": keys, "jobs": jobs, "gaps": gaps}


def plan_summary(rows: list) -> str:
    by = {}
    for r in rows:
        by[(r.get("sym"), r.get("era"))] = by.get((r.get("sym"), r.get("era")), 0) + 1
    return "%d twins: %s" % (len(rows), ", ".join("%s %s %d" % (s, e, n) for (s, e), n in sorted(by.items(), key=lambda kv: (str(kv[0][0]), 0 if kv[0][1] == "early" else 1))))


def select_rows(rows: list, legs=None, era=None) -> list:
    out = [r for r in rows if (not legs or r["sym"] in legs) and (not era or r["era"] == era)]
    return out


# ============================================================================== the mini-run

def pick_mini(rows: list, gaps: dict) -> list:
    """[(tag, row, why)]: the early twin with the most micro-cycles among the cells whose tapes are on the farm (ties: more cycles, then plan order), and the mid twin with the most micro-cycles of a
    different leg.  Raises ValueError when no such pair exists."""
    ready = [r for r in rows if (r["sym"], r["era"]) not in gaps]

    def best(cands):
        top = None
        for r in cands:
            if top is None or (r["local_micro"], r["local_cycles"]) > (top["local_micro"], top["local_cycles"]):
                top = r
        return top
    early = best([r for r in ready if r["era"] == "early"])
    if early is None:
        raise ValueError("no early twin has its tapes on the farm")
    mid = best([r for r in ready if r["era"] == "mid" and r["sym"] != early["sym"]])
    if mid is None:
        raise ValueError("no mid twin of another leg has its tapes on the farm")
    why = "the most micro-cycles (%d, the stale-fallback signature) of its era among the legs with tapes on the farm; %d cycles"
    return [("M1", early, why % (early["local_micro"], early["local_cycles"])), ("M2", mid, why % (mid["local_micro"], mid["local_cycles"]))]


# ============================================================================== the comparison

def shared_key_diff(local: dict, farm: dict) -> tuple:
    """(keys both documents carry whose canonical JSON differs, keys only the local one carries, keys only the farm one carries); the machine's own keys are left out."""
    machine = set(T14.MACHINE)
    kl, kf = set(local) - machine, set(farm) - machine
    diff = sorted(k for k in (kl & kf) if W.canon(local[k]) != W.canon(farm[k]))
    return diff, sorted(kl - kf), sorted(kf - kl)


def positions_differ(a: list, b: list) -> int:
    """Positions where two cycle lists differ (canonical JSON), plus the length gap."""
    n = min(len(a), len(b))
    return sum(1 for i in range(n) if W.canon(a[i]) != W.canon(b[i])) + abs(len(a) - len(b))


def judge_pair(local: dict, farm: dict) -> dict:
    """The verdict on one pair of documents: IDENTICAL only when no shared key differs and the key sets are equal."""
    c = T14.compare_docs(local, farm)
    diff, only_l, only_f = shared_key_diff(local, farm)
    return {"identical": not (diff or only_l or only_f), "keys_differ": diff, "only_local": only_l, "only_farm": only_f,
            "sections": [k for k, v in c["sections"].items() if not v["equal"]], "first_cycle": c["first_cycle"], "first_hour": c["first_hour"], "n_cycles": c["n_cycles"],
            "n_pos_differ": positions_differ(local.get("cycles_raw") or [], farm.get("cycles_raw") or []), "machine": c["machine"], "whole": c["whole"]}


def row_paths(r: dict, hist_dir=HIST_DIR, farm_base=None) -> tuple:
    """(local twin path, farm document path) of a row."""
    patch, arm = W.effective_patch(r["config_patch"], r["arm"], r.get("static"))
    d0, d1 = T14.era_window(r["era"])
    farm = T14.farm_doc_path(r["sub"], r["sym"], arm, d0, d1, farm_base or T14.POOL_DIR)
    return os.path.join(hist_dir, *r["local_ref"].split("/")), farm


def read_meta(path: str):
    try:
        with io.open(path + ".meta.json", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def compare_rows(rows: list, hist_dir=HIST_DIR, farm_base=None, read_doc=None, exists=os.path.exists, meta_of=read_meta, tags=None) -> list:
    """One result per row, one pair of documents in memory at a time.  status: identical / different / pending (no farm document yet) / unreadable / stale_local (the local twin is not the one the
    plan was emitted from).  Neither of the last three is ever counted as identical."""
    read_doc = read_doc or T14.read_document
    out = []
    for i, r in enumerate(rows):
        lp, fp = row_paths(r, hist_dir, farm_base)
        res = {"tag": (tags or {}).get(i, ""), "sym": r["sym"], "era": r["era"], "cand": r["cand"], "arm": r["arm"], "status": ST_PENDING, "micro": r["local_micro"], "local_cycles": r["local_cycles"],
               "local_ref": r["local_ref"], "farm_path": fp, "meta": None, "verdict": None, "note": ""}
        if not exists(fp):
            res["note"] = "no farm document yet"
            out.append(res)
            continue
        try:
            ldoc, fdoc = read_doc(lp), read_doc(fp)
        except (OSError, ValueError, EOFError) as e:
            res["status"], res["note"] = ST_UNREADABLE, "%s: %s" % (type(e).__name__, str(e)[:100])
            out.append(res)
            continue
        res["meta"] = meta_of(fp)
        if T14.digest(ldoc)[:16] != r["local_digest"]:
            res["status"], res["note"] = ST_STALE, "the local twin changed after the plan was emitted (digest %s, the plan holds %s)" % (T14.digest(ldoc)[:16], r["local_digest"])
            out.append(res)
            continue
        v = judge_pair(ldoc, fdoc)
        res["verdict"], res["status"] = v, ST_IDENTICAL if v["identical"] else ST_DIFFERENT
        out.append(res)
    return out


def tally(results: list) -> dict:
    t = {s: 0 for s in (ST_IDENTICAL, ST_DIFFERENT, ST_PENDING, ST_UNREADABLE, ST_STALE)}
    for r in results:
        t[r["status"]] += 1
    t["n"] = len(results)
    t["compared"] = t[ST_IDENTICAL] + t[ST_DIFFERENT]
    return t


def outcome(results: list, full: bool) -> str:
    """'proven' / 'not_proven' / 'incomplete' (a full run: the whole plan file, nothing filtered) or 'part_ok' / 'part_differs' / 'incomplete' (a mini-run or a filtered run).  A full outcome needs
    all EXPECTED_TWINS judged; a partial run never closes the debt."""
    t = tally(results)
    if t[ST_DIFFERENT]:
        return "not_proven" if full else "part_differs"
    if t[ST_PENDING] or t[ST_UNREADABLE] or t[ST_STALE] or not t["n"]:
        return "incomplete"
    if full:
        return "proven" if t["n"] == EXPECTED_TWINS else "incomplete"
    return "part_ok"


def fmt_cycle(c) -> str:
    return T14.fmt_cycle(c)


def result_lines(r: dict) -> list:
    head = "%s %-6s %-5s %s" % (r["tag"] or "  ", r["sym"], r["era"], r["arm"])
    if r["status"] == ST_PENDING:
        return ["%s : NOT REPLAYED YET (%s)" % (head, r["note"])]
    if r["status"] in (ST_UNREADABLE, ST_STALE):
        return ["%s : NOT JUDGED - %s (%s)" % (head, r["status"], r["note"])]
    v, m = r["verdict"], r["meta"] or {}
    mach = v["machine"]
    timing = "local %s s / farm run %s s, farm wall %s s, farm peak %s MB" % (mach["seconds"][0], mach["seconds"][1], m.get("wall_s", "n/a"), m.get("maxrss_mb", "n/a"))
    if v["identical"]:
        return ["%s : IDENTICAL  (%d cycles, %d micro-cycles in the old twin; %s)" % (head, v["n_cycles"][0], r["micro"], timing)]
    L = ["%s : DIFFERENT  (cycles local %d / farm %d, %d positions differ, %d micro-cycles in the old twin; %s)" % (head, v["n_cycles"][0], v["n_cycles"][1], v["n_pos_differ"], r["micro"], timing)]
    L.append("      sections that differ: %s" % (", ".join(v["sections"]) or "none (only the key set differs)"))
    if v["only_local"] or v["only_farm"]:
        L.append("      keys only in the old twin: %s; keys only in the farm document: %s" % (", ".join(v["only_local"]) or "none", ", ".join(v["only_farm"]) or "none"))
    fc = v["first_cycle"]
    if fc:
        L.append("      FIRST DIFFERING CYCLE: index %d" % fc["index"])
        L.append("        old twin : %s" % fmt_cycle(fc["local"]))
        L.append("        farm     : %s" % fmt_cycle(fc["farm"]))
    else:
        L.append("      the cycle lists are equal")
    fh = v["first_hour"]
    if fh:
        L.append("      first differing hour of the summed curve: index %d  old twin %s  farm %s" % (fh["index"], fh["local"], fh["farm"]))
    return L


MEANING = (
    "WHAT EACH OUTCOME MEANS FOR THE T-595.5 CLAIM ('the twins and the lever arms ran on the same code'; queue row Q88):",
    "  80 of 80 identical     the claim is PROVEN: the twins re-run on the CURRENT core equal the twins of 16-17.10 bit for bit, so twins and arms ran on the same code in effect; close the debt in T-595",
    "                         (a note, and a FINDINGS correction line to T-595.5).",
    "  any twin different     the claim is NOT proven: the first differing cycle of each twin is named above; restate the five-leg lever numbers (docs/reports/T595_lever_paired_5legs.txt) against the NEW twins",
    "                         (the farm documents, which ran on the core of the arms: the arms ran 18-19.10, after the core window of 18.10 12:48, commit 22d4f45c); do not close the debt.",
    "  fewer than 80 judged   INCOMPLETE: nothing is closed and nothing is restated; the twins not replayed (or not judged) are listed above.",
)


def this_run_lines(results: list, code: str, label: str = "partial") -> list:
    t = tally(results)
    if code == "proven":
        return ["THIS RUN: PROVEN - %d of %d twins bit-identical on the current core.  Close the debt in T-595 (a note and a FINDINGS correction line to T-595.5: the twins re-run on today's core are the same)." % (t[ST_IDENTICAL], t["n"])]
    if code == "not_proven":
        first = next((r for r in results if r["status"] == ST_DIFFERENT), None)
        where = ""
        if first and first["verdict"]["first_cycle"]:
            where = " (the first listed: %s %s %s, cycle index %d)" % (first["sym"], first["era"], first["arm"], first["verdict"]["first_cycle"]["index"])
        return ["THIS RUN: NOT PROVEN - %d of %d twins differ%s.  Restate the five-leg lever numbers against the new twins; the debt stays open." % (t[ST_DIFFERENT], t["n"], where)]
    if code == "part_ok":
        return ["THIS RUN (%s): %d of %d twins bit-identical.  The replay path works and, for these twins, the changed core path made no difference; the debt stays open until the full replay of %d twins is judged." % (label, t[ST_IDENTICAL], t["n"], EXPECTED_TWINS)]
    if code == "part_differs":
        return ["THIS RUN (%s): %d of %d twins DIFFER.  The twins do depend on the core window of 18.10 (or the farm path is not the local path for this document: the T-614 parity says it is): read the first differing cycle above before the full replay." % (label, t[ST_DIFFERENT], t["n"])]
    return ["THIS RUN: INCOMPLETE - %d identical, %d different, %d not replayed, %d unreadable, %d with a changed local twin, of %d planned.  Nothing is closed and nothing is restated." % (
        t[ST_IDENTICAL], t[ST_DIFFERENT], t[ST_PENDING], t[ST_UNREADABLE], t[ST_STALE], t["n"])]


def render_report(results: list, info: dict, full: bool) -> str:
    """The text of the report.  info: title, prov (the production note), label (mini / partial), pred (lines, optional), tail (lines, optional)."""
    code = outcome(results, full)
    t = tally(results)
    L = [info["title"], "%s: %s" % (PROV, info["prov"]), ""]
    L += info.get("pred", [])
    if info.get("pred"):
        L.append("")
    L.append("DEFINITIONS: BIT-IDENTICAL = every key the twin and its replay share, except seconds and peak_memory_mb, has the same canonical JSON (sorted keys, repr floats) and the two key sets are equal; a micro-cycle is a closed")
    L.append("  one-knee cycle of 10 seconds or less (the stale-fallback signature, T-515), counted in the OLD twin: the exposure of that twin to the changed core path.")
    L.append("")
    for r in results:
        L += result_lines(r)
    L.append("")
    L.append("SUMMARY: %d identical of %d compared (plan %d; not replayed %d, unreadable %d, local twin changed %d)." % (t[ST_IDENTICAL], t["compared"], t["n"], t[ST_PENDING], t[ST_UNREADABLE], t[ST_STALE]))
    if t[ST_DIFFERENT]:
        by = {}
        for r in results:
            if r["status"] == ST_DIFFERENT:
                by[(r["sym"], r["era"])] = by.get((r["sym"], r["era"]), 0) + 1
        L.append("  twins that differ by leg and window: " + ", ".join("%s %s %d" % (s, e, n) for (s, e), n in sorted(by.items())))
    L.append("")
    L += list(MEANING)
    L.append("")
    L += this_run_lines(results, code, info.get("label", "partial"))
    for line in info.get("tail", []):
        L.append(line)
    return "\n".join(L) + "\n"


MINI_PRED = ("PREDICTION (written into this script before the first run; the miss is named with a number): BOTH twins are bit-identical to their old documents.",
             "  Grounds: T-600.1 reports no champion number moved over the window of 18.10; 64 of 64 twins equal their f_ parents of 04-06.10 across the window of 11.10; the T-614 parity of 19.10 is bit-identical on 6 of 6",
             "  triples, among them documents written before the 18.10 window.  THE MISS: ONE differing bit in ONE of the two documents (then the first differing cycle is named by index with both cycles).")


def script_md5() -> str:
    with open(os.path.abspath(__file__), "rb") as f:
        return hashlib.md5(f.read()).hexdigest()[:12]


def prov_text(command: str, plan_path: str, n: int, results: list) -> str:
    metas = [r["meta"] for r in results if r.get("meta")]
    host = next((m.get("host") for m in metas if m.get("host")), "?")
    ver = next((m.get("versions") for m in metas if m.get("versions")), {}) or {}
    try:
        tree = T14.tree_digest(T14.local_code_hashes())[:12]
    except OSError:
        tree = "unreadable"
    plan_sha = file_sha(plan_path)[:12] if os.path.exists(plan_path) else "no plan file"
    return ("written %s (by date) by `python -X utf8 scripts/t595_twin_replay.py %s` from %d rows of %s (sha256 %s), the old twins of logs/t485_hist/pool and the farm documents of logs/t614_farm_pool/pool "
            "(host %s, farm Python %s, numpy %s, pandas %s, pyarrow %s); local code tree digest %s; script md5 %s; the prediction is in the script and in the docstring of the plan's maker." % (
                time.strftime("%d.%m.%Y %H:%M"), command, n, os.path.relpath(plan_path, ROOT) if plan_path.startswith(ROOT) else plan_path, plan_sha, host, ver.get("python"), ver.get("numpy"),
                ver.get("pandas"), ver.get("pyarrow"), tree, script_md5()))


def compare_exit(results: list, full: bool) -> int:
    """0 = every planned twin judged identical; 1 = a twin differs; 3 = nothing differs but not everything was judged."""
    code = outcome(results, full)
    if code in ("proven", "part_ok"):
        return 0
    if code in ("not_proven", "part_differs"):
        return 1
    return 3


def cmd_compare(plan_path=PLAN_PATH, legs=None, era=None, out_path=None, log=say, hist_dir=HIST_DIR, farm_base=None) -> int:
    rows_all = load_plan(plan_path)
    rows = select_rows(rows_all, legs, era)
    if not rows:
        raise SystemExit("[T-595] no row of %s matches the filter" % plan_path)
    results = compare_rows(rows, hist_dir, farm_base)
    full = len(rows) == len(rows_all) and len(rows_all) == EXPECTED_TWINS
    info = {"title": "T-595 DEBT: THE %d CEILING-15 TWINS OF THE FIVE LEVER LEGS RE-RUN ON THE CURRENT CORE ON THE FARM, COMPARED WITH THE OLD TWINS BIT FOR BIT" % len(rows),
            "prov": prov_text("--compare" + ((" --legs " + ",".join(legs)) if legs else "") + ((" --era " + era) if era else ""), plan_path, len(rows), results)}
    text = render_report(results, info, full)
    write_text(text, out_path or REPORT)
    print(text)
    log("[T-595] report written: %s" % (out_path or REPORT))
    return compare_exit(results, full)


# ============================================================================== launching: the same launcher for the mini-run and the full replay

def launch(rows: list, plan_path: str, hooks=None, out=say, poll_s: float = 300.0, dry: bool = False, label: str = "replay") -> int:
    """Refuses unless `t614_farm_hist.py --check-code` exits 0 and the lint is clean; then per era (early, then mid) ships the jobs that have no farm document yet (resume by key), starts the
    memory-admission scheduler and collects the results in chunks.  Returns 0 (every job has its document), 1 (a job failed or is unfinished) or 2 (refused)."""
    hooks = hooks or {}
    out("[T-595] %s: plan %s sha256 %s, %d rows" % (label, os.path.relpath(plan_path, ROOT) if plan_path.startswith(ROOT) else plan_path, file_sha(plan_path)[:16] if os.path.exists(plan_path) else "-", len(rows)))
    rc = hooks["check_code"]() if "check_code" in hooks else T14.cmd_check_code()
    if rc != 0:
        out("[T-595] REFUSED: --check-code exited %s (the farm does not run this code, or the parity report does not cover it)" % rc)
        return 2
    lint = hooks["lint"](rows) if "lint" in hooks else check_plan(rows, live_champion)
    for w in lint["warnings"]:
        out("[T-595] warning: " + w)
    if lint["problems"]:
        out("[T-595] REFUSED: the lint found %d problems, first: %s" % (len(lint["problems"]), lint["problems"][0]))
        return 2
    s1 = None if all(k in hooks for k in ("fleet", "drive")) else stage1_module()        # the launcher pattern of the T-613 stage-1 fleet: fleet by memory, chunked collection with a restart
    farm = hooks.get("farm") or T14.SshFarm()
    rc_all = 0
    for era in ERAS:
        grp = [r for r in rows if r["era"] == era]
        if not grp:
            continue
        jobs = hooks["jobs"](grp) if "jobs" in hooks else jobs_of(grp)
        todo = [j for j in jobs if not (hooks["written"] if "written" in hooks else T14.already_written)(j)]
        out("[T-595] %s era %s: %d jobs, %d to run" % (label, era, len(jobs), len(todo)))
        if not todo:
            continue
        mw = hooks["fleet"](era, farm) if "fleet" in hooks else s1.fleet_for(era, farm)
        out("[T-595] fleet %d workers (memory arithmetic of t614, price %d MB per job)" % (mw, todo[0]["est_mb"]))
        if dry:
            out("[T-595] DRY: would ship %d job files and start the scheduler with %d workers; nothing was sent" % (len(todo), mw))
            continue
        run = hooks.get("runner") or (lambda js, w: T14.run_jobs(js, w, False, out=out))
        run(todo, mw)
        keys = [j["key"] for j in todo]
        drive = hooks.get("drive") or s1.drive
        collector = hooks.get("collector") or (lambda ks, pr: T14.collect(farm, keys=ks, out=out, problems=pr))
        res = drive(farm, keys, collector, restart_fn=lambda waiting, mw=mw, todo=todo: run([j for j in todo if j["key"] in set(waiting)], mw), poll_s=poll_s, out=out)
        for k in sorted(res["failed"]):
            out(T14.failure_line(farm, k) if "failure" not in hooks else hooks["failure"](k))
        for k, why in sorted(res["bad"].items()):
            out("FAILED %s (%s)" % (k, why))
        absent = [j["key"] for j in todo if j["key"] in res["got"] and not (hooks["verify"] if "verify" in hooks else T14.already_written)(j)]
        if absent:
            out("[T-595] %s era %s: %d collected jobs have no local farm document, first: %s" % (label, era, len(absent), absent[0]))
            rc_all = 1
        if res["failed"] or res["bad"] or res["unfinished"]:
            out("[T-595] %s era %s: %d failed, %d bad results, %d unfinished" % (label, era, len(res["failed"]), len(res["bad"]), len(res["unfinished"])))
            rc_all = 1
    return rc_all


def cmd_launch(plan_path=PLAN_PATH, legs=None, era=None, dry=False, poll_s=300.0, hooks=None, log=say) -> int:
    rows = select_rows(load_plan(plan_path), legs, era)
    if not rows:
        raise SystemExit("[T-595] no row of %s matches the filter" % plan_path)
    with cached_cards():
        rc = launch(rows, plan_path, hooks=hooks, out=log, dry=dry, poll_s=poll_s)
    if rc == 0 and not dry:
        log("[T-595] every job has its farm document; next: python -X utf8 scripts/t595_twin_replay.py --compare")
    return rc


def cmd_mini(plan_path=PLAN_PATH, dry=False, log=say, hooks=None, hist_dir=HIST_DIR, farm_base=None, report_path=MINI_REPORT) -> int:
    """Two twins through the SAME launcher as the full replay, then the same comparison.  Exit 0 both identical, 1 a twin differs (the report names the first cycle), 2 the launcher refused (nothing is
    written) or the run did not finish, 3 not every twin was judged."""
    if not os.path.exists(plan_path):
        raise SystemExit("[T-595] the plan %s is missing: run --emit first" % plan_path)
    rows = load_plan(plan_path)
    hooks = dict(hooks or {})
    lint_fn = hooks.get("lint") or (lambda rs: check_plan(rs, live_champion))
    with cached_cards():
        picked = pick_mini(rows, lint_fn(rows)["gaps"])
        pr = [r for _t, r, _w in picked]
        for t, r, w in picked:
            log("[T-595] mini %s: %s %s %s (%s)" % (t, r["sym"], r["era"], r["arm"], w))
        if dry:
            return 0
        rc_launch = launch(pr, plan_path, hooks=dict(hooks, lint=lint_fn), out=log, poll_s=60.0, label="mini")
    if rc_launch == 2:
        log("[T-595] the launcher refused: the mini-run did not run and no report is written")
        return 2
    results = compare_rows(pr, hist_dir, farm_base, tags={i: t for i, (t, _r, _w) in enumerate(picked)})
    pred = list(MINI_PRED) + ["", "MINI TWINS (the rule: the early twin with the most micro-cycles, and the mid twin with the most micro-cycles of another leg, among the legs whose tapes are verified on the farm):"]
    pred += ["  %s %s %s %s: %s" % (t, r["sym"], r["era"], r["arm"], w) for t, r, w in picked]
    info = {"title": "T-595 DEBT, THE JUDGED MINI-RUN: TWO CEILING-15 TWINS (ONE EARLY, ONE MID, TWO LEGS) RE-RUN ON THE CURRENT CORE ON THE FARM AND COMPARED WITH THE OLD TWINS BIT FOR BIT",
            "prov": prov_text("--mini", plan_path, len(pr), results), "pred": pred, "label": "mini-run"}
    text = render_report(results, info, False)
    write_text(text, report_path)
    print(text)
    if rc_launch != 0:
        log("[T-595] the launcher ended with rc=%s: the mini-run did not finish" % rc_launch)
        return 2
    return compare_exit(results, False)


def cmd_check_plan(plan_path=PLAN_PATH, log=say, hooks=None) -> int:
    rows = load_plan(plan_path)
    hooks = hooks or {}
    with cached_cards():
        lint = hooks["lint"](rows) if "lint" in hooks else check_plan(rows, live_champion)
    log("[T-595] plan %s (sha256 %s): %s" % (os.path.relpath(plan_path, ROOT) if plan_path.startswith(ROOT) else plan_path, file_sha(plan_path)[:12], plan_summary(rows)))
    log("[T-595] lint: %d problems, %d warnings, %d of %d jobs still to run (the rest have a farm document)" % (len(lint["problems"]), len(lint["warnings"]), lint["to_run"], lint["n"]))
    for p in lint["problems"][:30]:
        log("  PROBLEM " + p)
    for w in lint["warnings"][:10]:
        log("  warning " + w)
    est = {}
    for j in lint["jobs"]:
        est[j["est_mb"]] = est.get(j["est_mb"], 0) + 1
    log("[T-595] memory prices of the jobs (MB: count): %s" % (", ".join("%d: %d" % kv for kv in sorted(est.items())) or "none"))
    return 1 if lint["problems"] else 0


def cmd_emit(write=PLAN_PATH, legs=LEGS, log=say, hooks=None, hist_dir=HIST_DIR) -> int:
    """Reads the local twins and writes the plan; refuses (exit 2, nothing written) on any problem.  The lint after the write is advice (tapes on the farm are a deployment step), not a condition."""
    hooks = hooks or {}
    champion_of = hooks.get("champion_of") or live_champion
    with cached_cards():
        rows, problems, notes = build_rows(legs, hooks.get("levp_of") or read_levp, hooks.get("read_doc") or T14.read_document, hooks.get("exists") or os.path.exists, champion_of, hist_dir)
        log("[T-595] emit: %s" % plan_summary(rows))
        for n in notes[:12]:
            log("  note: " + n)
        if len(notes) > 12:
            log("  note: %d more absent twins" % (len(notes) - 12))
        for p in problems:
            log("  PROBLEM " + p)
        if problems:
            log("[T-595] REFUSED: %d problems, no plan written" % len(problems))
            return 2
        path = write_json(rows, write)
        log("[T-595] plan written: %s (sha256 %s)" % (path, file_sha(path)[:16]))
        lint = hooks["lint"](rows) if "lint" in hooks else check_plan(rows, champion_of)
        micro = sum(r["local_micro"] for r in rows)
        log("[T-595] exposure: %d micro-cycles (one-knee cycles of 10 s or less) in the %d old twins; the most exposed: %s" % (
            micro, len(rows), ", ".join("%s %s %s %d" % (r["sym"], r["era"], r["arm"], r["local_micro"]) for r in sorted(rows, key=lambda r: -r["local_micro"])[:3])))
        log("[T-595] lint: %d problems, %d jobs to run" % (len(lint["problems"]), lint["to_run"]))
        for w in lint["warnings"]:
            log("  warning " + w)
        for p in lint["problems"][:8]:
            log("  lint: " + p)
    return 0


# ============================================================================== self-test

def _cyc(i, levels=2, hours=5.0, closed=True):
    return {"direction": 1 if i % 2 else -1, "levels": levels, "open_time": "2010-05-%02dT01:00:00" % (1 + i % 28), "close_time": "2010-05-%02dT05:00:00" % (1 + i % 28), "lifetime_hours": hours, "profit": 1.0 + i / 8.0,
            "closed": closed, "close_reason": "tp" if closed else None}


def _doc(sym="AUDCAD", hexid="aaaa0001", era="early", n=6, micro=0, **kw):
    d0, d1 = T14.era_window(era)
    cycles = [_cyc(i) for i in range(n)]
    for i in range(micro):
        cycles[i] = _cyc(i, levels=1, hours=4.0 / 3600.0)
    hours = [[1274313600 + 3600 * i, -0.1 * i, 6.0] for i in range(5)]
    doc = {"symbol": sym, "window": [d0, d1], "catalog": "T215_PASSPORT_" + sym, "run_id": "abcd1234", "deposit": 1.0e7, "arm": TWIN_PREFIX + hexid, "config_patch": {"grid_step_base_pips_buy": 11, "x": 1.5},
           "swap": "on", "static": False, "driver": "per_side", "stop_out": {"outcome": {"stopped_out": False}}, "ticks": 1000, "seconds": 100.0, "peak_memory_mb": 9000.0, "cycles_n": n,
           "leg": {"hours": hours, "cycles": [[1, 2.0]]}, "leg_min": {"hours": hours, "cycles": []}, "sides": {"long": {"hour_epoch": [1, 2]}, "short": {}}, "cycles_raw": cycles, "riskoff_stats": None}
    doc.update(kw)
    return doc


def _levp(sym="AUDCAD", hexes=("aaaa0001", "bbbb0002"), champion=("T215_PASSPORT_AUDCAD", "abcd1234")):
    chosen = ["champion"] + ["q70_" + h for h in hexes] + ["w13_" + h for h in hexes]
    return {"symbol": sym, "chosen": chosen, "parent_of": {"q70_" + h: "f_" + h for h in hexes}, "champion_ref": {"catalog": champion[0], "run_id": champion[1]}}


def self_test() -> int:
    """The self-test never starts a process: subprocess.run / Popen are replaced by a raiser for its whole duration, so no mutant of this script can reach ssh or an engine run; the farm is
    exercised through fakes and the pure functions only, and every path goes through a temporary directory."""
    real = (subprocess.run, subprocess.Popen)

    def _no_process(*_a, **_k):
        raise AssertionError("t595 self-test: a process start (ssh / engine) was attempted")
    subprocess.run = subprocess.Popen = _no_process
    try:
        return _self_test_body()
    finally:
        subprocess.run, subprocess.Popen = real


def _self_test_body() -> int:
    import copy
    import gzip
    import types
    bad = []

    def check(cond, msg):
        if not cond:
            bad.append(msg)
    t0 = time.time()
    # ---- the guard itself: a process start must fail inside the self-test
    try:
        subprocess.run(["true"])
        started = True
    except AssertionError:
        started = False
    check(not started, "the self-test cannot start a process (ssh and the engine are out of reach)")
    check(os.path.basename(__file__) == "t595_twin_replay.py", "the script keeps its own name")
    # ---- the word of the provenance line is the one the T-612 report opens its second line with
    t612 = os.path.join(T14.ROOT, "docs", "reports", "T612_hangfree_rules.txt")
    try:
        with io.open(t612, encoding="utf-8") as f:
            second = f.read().split("\n")[1]
    except (OSError, IndexError):
        second = ""
    check(second.startswith(PROV + ":") and len(PROV) == 13 and not PROV.isascii(), "PROV is the Cyrillic word copied from the head of docs/reports/T612_hangfree_rules.txt")
    # ---- candidates and names
    lv = _levp(hexes=("aaaa0001", "bbbb0002", "aaaa0001"))
    check(candidates_of(lv) == ["aaaa0001", "bbbb0002"], "candidates: the parents of the chosen arms, champion skipped, each once, in chosen order")
    lv2 = {"chosen": ["champion", "q70_cccc0003"], "parent_of": {}}
    check(candidates_of(lv2) == ["cccc0003"], "candidates: without parent_of the hex is the arm's own")
    lv3 = {"chosen": ["champion", "q70_x1", "w13_x1", "q70_x2"], "parent_of": {"q70_x1": "f_aaaa0001", "w13_x1": "f_aaaa0001", "q70_x2": "f_bbbb0002"}}
    check(candidates_of(lv3) == ["aaaa0001", "bbbb0002"], "candidates: the hex comes from parent_of when it names one, not from the arm's own name")
    check(twin_rel("AUDCAD", "10da8e86", "early") == "pool/AUDCAD_p15_10da8e86_2010-05-20_2014-12-01.json.gz", "the twin's relative name is the local document's")
    check(twin_rel("EURUSD", "76a9f7ef", "mid") == "pool/EURUSD_p15_76a9f7ef_2015-01-20_2022-05-01.json.gz", "the mid twin's relative name")
    # ---- micro-cycles at their boundary
    ten = 10.0 / 3600.0
    check(is_micro(_cyc(0, levels=1, hours=ten)), "a one-knee cycle of exactly 10 s is a micro-cycle")
    check(not is_micro(_cyc(0, levels=1, hours=10.001 / 3600.0)), "10.001 s is not")
    check(not is_micro(_cyc(0, levels=2, hours=1.0 / 3600.0)), "a two-knee cycle is not")
    check(not is_micro(_cyc(0, levels=1, hours=1.0 / 3600.0, closed=False)), "an open cycle is not")
    check(micro_count([_cyc(0, 1, 1.0 / 3600.0), _cyc(1), _cyc(2, 1, 20.0 / 3600.0), _cyc(3, 1, 0.0)]) == 2 and micro_count(None) == 0, "micro_count counts the micro-cycles of a list")
    # ---- one row
    champ = ("T215_PASSPORT_AUDCAD", "abcd1234")
    doc = _doc(micro=2)
    row, prob = twin_row("AUDCAD", "early", "aaaa0001", doc, "pool/x.json.gz", champ)
    check(not prob and row["arm"] == "p15_aaaa0001" and row["sub"] == "pool" and row["kind"] == "twin" and row["interleaved"] is False and row["static"] is False and row["swap"] == "on", "a good twin gives a clean row")
    check(row["catalog"] == "T215_PASSPORT_AUDCAD" and row["run_id"] == "abcd1234" and row["champion"] == "T215_PASSPORT_AUDCAD/abcd1234" and row["config_patch"] == doc["config_patch"], "the row takes catalog, run id and patch from the document")
    check(row["local_cycles"] == 6 and row["local_micro"] == 2 and row["local_ticks"] == 1000 and row["local_digest"] == T14.digest(doc)[:16] and row["config_patch"] is not doc["config_patch"], "the row records cycles, micro-cycles, ticks and the digest of the local document")
    check(all(k in row for k in ROW_KEYS), "a row carries every key the lint demands")
    check(twin_row("AUDCAD", "early", "aaaa0001", _doc(driver="interleaved"), "r", champ)[0]["interleaved"] is True, "an interleaved document gives an interleaved row")
    for label, dd in (("arm", _doc(arm="p15_zzzz0009")), ("symbol", _doc(symbol="EURUSD")), ("window", _doc(era="mid")), ("champion run id", _doc(run_id="ffff0000")),
                      ("champion catalog", _doc(catalog="T215_PASSPORT_OTHER")), ("deposit", _doc(deposit=5.0e6)), ("patch", _doc(config_patch={})), ("driver", _doc(driver="weird"))):
        check(twin_row("AUDCAD", "early", "aaaa0001", dd, "r", champ)[1], "a document with a wrong %s is a problem" % label)
    nos = _doc()
    del nos["swap"]
    check(len(twin_row("AUDCAD", "early", "aaaa0001", nos, "r", champ)[1]) == 1, "a document without swap is a problem")
    # ---- build_rows on a fake file system
    fs = {}
    for era in ERAS:
        for h, m in (("aaaa0001", 3), ("bbbb0002", 0)):
            fs[os.path.join("H", *twin_rel("AUDCAD", h, era).split("/"))] = _doc("AUDCAD", h, era, micro=m)
    del fs[os.path.join("H", *twin_rel("AUDCAD", "bbbb0002", "mid").split("/"))]
    rows, problems, notes = build_rows(["AUDCAD"], lambda s: _levp(), lambda p: fs[p], lambda p: p in fs, lambda s: champ, "H", lambda p: [])
    check(not problems and [(r["era"], r["cand"]) for r in rows] == [("early", "aaaa0001"), ("early", "bbbb0002"), ("mid", "aaaa0001")], "build_rows: the twins that exist, early first, in candidate order: %s %s" % (problems, [(r["era"], r["cand"]) for r in rows]))
    check(len(notes) == 1 and "bbbb0002_2015-01-20" in notes[0], "build_rows: the absent twin is a note, not a row and not a problem")
    r2, p2, _n2 = build_rows(["AUDCAD"], lambda s: _levp(champion=("T215_PASSPORT_AUDCAD", "00000000")), lambda p: fs[p], lambda p: p in fs, lambda s: champ, "H", lambda p: [])
    check(any("levp_AUDCAD.json was built around" in x for x in p2), "build_rows: a levp built around another champion is a problem")
    r3, p3, _n3 = build_rows(["AUDCAD"], lambda s: _levp(), lambda p: fs[p], lambda p: p in fs, lambda s: ("T215_PASSPORT_AUDCAD", "11112222"), "H", lambda p: [])
    check(any("champion of today" in x for x in p3), "build_rows: a document whose champion is not today's is a problem")
    r4, p4, _n4 = build_rows(["AUDCAD"], lambda s: _levp(), lambda p: fs[p], lambda p: p in fs, lambda s: champ, "H", lambda p: ["x.t601.json"] if "aaaa0001_2010" in p else [])
    check(any("sidecar" in x for x in p4) and not any(r["cand"] == "aaaa0001" and r["era"] == "early" for r in r4), "build_rows: an injected run is a problem and is not emitted")
    r6, p6, _n6 = build_rows(["AUDCAD"], lambda s: _levp(), lambda p: dict(fs[p], symbol="EURUSD"), lambda p: p in fs, lambda s: champ, "H", lambda p: [])
    check(len(r6) == 3 and sum(1 for x in p6 if "symbol is 'EURUSD'" in x) == 3, "build_rows: the problems of each document are carried up, the rows are still built")
    r5, p5, _n5 = build_rows(["AUDCAD"], lambda s: _levp(), lambda p: fs[p], lambda p: False, lambda s: champ, "H", lambda p: [])
    check(not r5 and any("no twin document exists" in x for x in p5), "build_rows: a leg with no twin at all is a problem")
    # ---- jobs: the same job (key, price) as t614's plan_jobs when the champion is unchanged
    cards = {("T215_PASSPORT_AUDCAD", "abcd1234"): {"doc": {}, "path": "p", "name": "card.json", "sha": "c" * 64}}
    jobs = jobs_of(rows, lambda c, r: cards[(c, r)])
    j0 = jobs[0]
    check(j0["key"].startswith("pool__AUDCAD_p15_aaaa0001_2010-05-20_2014-12-01_") and j0["sub"] == "pool" and j0["catalog"] == "T215_PASSPORT_AUDCAD" and j0["run_id"] == "abcd1234", "job: sub pool, key and card from the row")
    check(jobs[0]["est_mb"] == 14964 and jobs[2]["est_mb"] == 27369, "job: the price is t614's default, 14964 MB early and 27369 MB mid")
    check(j0["arm"] == "p15_aaaa0001" and j0["config_patch"] == rows[0]["config_patch"] and j0["static"] is False and j0["interleaved"] is False and j0["swap"] == "on" and j0["card_sha"] == "c" * 64, "job: arm, patch, driver and swap are the row's")
    def via_plan_jobs(rs):
        saved_mod, saved_card = sys.modules.get("t485_reserve"), T14.card_of
        sys.modules["t485_reserve"] = types.SimpleNamespace(champion_ref=lambda s_: champ)
        T14.card_of = lambda c, r: cards[(c, r)]
        try:
            return T14.plan_jobs(rs)
        finally:
            T14.card_of = saved_card
            if saved_mod is None:
                del sys.modules["t485_reserve"]
            else:
                sys.modules["t485_reserve"] = saved_mod
    theirs = via_plan_jobs(rows)
    check([j["key"] for j in theirs] == [j["key"] for j in jobs] and [j["est_mb"] for j in theirs] == [j["est_mb"] for j in jobs] and theirs == jobs, "the plan runs the same through `t614 --run` (plan_jobs) as through this launcher")
    var_rows = [dict(rows[0], swap="off", static=True, interleaved=True, config_patch=dict(rows[0]["config_patch"], use_adx_gate=False)), dict(rows[1], swap="off")]
    var_jobs = jobs_of(var_rows, lambda c, r: cards[(c, r)])
    check(var_jobs == via_plan_jobs(var_rows) and var_jobs[0]["static"] is True and var_jobs[0]["interleaved"] is True and var_jobs[0]["swap"] == "off" and var_jobs[1]["swap"] == "off" and var_jobs[1]["static"] is False and var_jobs[1]["interleaved"] is False,
          "a static, interleaved, swap-off row gives the job t614's plan_jobs gives: static, driver and swap are the row's")
    check(len({j["key"] for j in var_jobs} | {j["key"] for j in jobs}) == 5, "the key tells swap, static and driver apart: five different jobs")
    check(twin_row("AUDCAD", "early", "aaaa0001", _doc(swap="off"), "r", champ)[0]["swap"] == "off", "a swap-off document gives a swap-off row")
    check(twin_row("AUDCAD", "early", "aaaa0001", _doc(static=True), "r", champ)[0]["static"] is True, "a static document gives a static row")
    # ---- cached_cards: one read per (catalog, run id 8), restored on exit
    calls_cc = []
    stub_card = lambda c, r: calls_cc.append((c, r)) or {"name": c}                                              # noqa: E731
    saved_card2 = T14.card_of
    T14.card_of = stub_card
    try:
        with cached_cards():
            wrapped = T14.card_of
            a1, b1, c1 = T14.card_of("C", "12345678xx"), T14.card_of("C", "12345678yy"), T14.card_of("D", "12345678")
        after = T14.card_of
        try:
            with cached_cards():
                raise KeyError("boom")
        except KeyError:
            pass
        after_raise = T14.card_of
    finally:
        T14.card_of = saved_card2
    check(len(calls_cc) == 2 and a1 is b1 and a1 is not c1 and wrapped is not stub_card, "cached_cards: a card is read once per (catalog, run id 8): %s" % calls_cc)
    check(after is stub_card and after_raise is stub_card, "cached_cards: the original is restored on exit, also after an exception")
    # ---- the lint
    man_ok = {"files": {}}
    files_of = lambda j: [{"rel": "T_%s_%s.parquet" % (j["sym"], j["d0"][:4]), "kind": "ticks", "bytes": 1}]       # noqa: E731
    for s in ("AUDCAD",):
        for y in ("2010", "2015"):
            man_ok["files"]["T_%s_%s.parquet" % (s, y)] = {"verified": True}
    cf = lambda s: champ                                                                                           # noqa: E731
    ex = lambda p: True                                                                                            # noqa: E731
    lint = check_plan(rows, cf, lambda c, r: cards[(c, r)], files_of, man_ok, lambda j: None, ex, "H")
    check(not lint["problems"] and lint["to_run"] == 3 and len(lint["keys"]) == 3 and not lint["gaps"] and not lint["warnings"], "lint: a clean plan has no problem and three jobs to run: %s" % lint["problems"])
    lint2 = check_plan(rows, cf, lambda c, r: cards[(c, r)], files_of, man_ok, lambda j: "doc", ex, "H")
    check(lint2["to_run"] == 0, "lint: a job with a farm document is not to run (resume by key)")
    broken = [dict(rows[0])]
    del broken[0]["local_digest"]
    check(any("lacks local_digest" in p for p in check_plan(broken, cf, None, files_of, man_ok, lambda j: None, ex, "H")["problems"]), "lint: a row without a key is named")
    odd = [dict(rows[0], era="late")]
    check(any("outside the design" in p for p in check_plan(odd, cf, None, files_of, man_ok, lambda j: None, ex, "H")["problems"]), "lint: an era outside the design is refused")
    odd2 = [dict(rows[0], arm="f_aaaa0001")]
    check(any("outside the design" in p for p in check_plan(odd2, cf, None, files_of, man_ok, lambda j: None, ex, "H")["problems"]), "lint: an arm that is not a ceiling-15 twin is refused")
    odd3 = [dict(rows[0], arm="")]
    check(check_plan(odd3, cf, None, files_of, man_ok, lambda j: None, ex, "H")["problems"], "lint: an empty arm is refused")
    odd4 = [dict(rows[0], kind="arm")]
    check(any("outside the design" in p for p in check_plan(odd4, cf, None, files_of, man_ok, lambda j: None, ex, "H")["problems"]), "lint: a kind other than twin is refused")
    odd5 = [dict(rows[0], sym="GBPJPY")]
    check(any("outside the design" in p for p in check_plan(odd5, cf, None, files_of, man_ok, lambda j: None, ex, "H")["problems"]), "lint: a pair outside the five legs is refused")
    drift = check_plan(rows, lambda s: ("T215_PASSPORT_AUDCAD", "99999999"), lambda c, r: cards[(c, r)], files_of, man_ok, lambda j: None, ex, "H")
    check(any("champion of today is T215_PASSPORT_AUDCAD/99999999" in p for p in drift["problems"]), "lint: a champion that changed since the plan was emitted is refused")
    drift2 = check_plan([dict(rows[0], champion="T215_PASSPORT_AUDCAD/99999999")], cf, lambda c, r: cards[(c, r)], files_of, man_ok, lambda j: None, ex, "H")
    check(any("built around" in p for p in drift2["problems"]), "lint: a row built around another champion is refused")
    dupe = check_plan([rows[0], dict(rows[0])], cf, lambda c, r: cards[(c, r)], files_of, man_ok, lambda j: None, ex, "H")
    check(any("duplicate job keys" in p for p in dupe["problems"]), "lint: one key per job")
    man_no = {"files": {"T_AUDCAD_2010.parquet": {"verified": True}}}
    gap = check_plan(rows, cf, lambda c, r: cards[(c, r)], files_of, man_no, lambda j: None, ex, "H")
    check(("AUDCAD", "mid") in gap["gaps"] and ("AUDCAD", "early") not in gap["gaps"] and any("tape files not verified on the farm" in p for p in gap["problems"]), "lint: a cell whose tapes are not verified on the farm is named")
    check(any("t614_farm_hist.py --tapes AUDCAD" in w for w in gap["warnings"]), "lint: the warning names the command that ships the tapes")
    man_unver = {"files": {"T_AUDCAD_2010.parquet": {"verified": False}, "T_AUDCAD_2015.parquet": {"verified": True}}}
    check(("AUDCAD", "early") in check_plan(rows, cf, lambda c, r: cards[(c, r)], files_of, man_unver, lambda j: None, ex, "H")["gaps"], "lint: a file present but not verified is a gap")
    nolocal = check_plan(rows, cf, lambda c, r: cards[(c, r)], files_of, man_ok, lambda j: None, lambda p: False, "H")
    check(sum(1 for p in nolocal["problems"] if "local twin is missing" in p) == 3, "lint: a missing local twin is named (3 of 3)")
    many = [dict(rows[i % 3], cand="c%d" % i) for i in range(5)]
    nolocal2 = check_plan(many, cf, lambda c, r: cards[(c, r)], files_of, man_ok, lambda j: None, lambda p: False, "H")
    check(sum(1 for p in nolocal2["problems"] if "local twin is missing" in p) == 3 and any("5 local twins missing in all" in p for p in nolocal2["problems"]), "lint: after three, the count of missing local twins")
    check(not any("missing in all" in p for p in nolocal["problems"]), "lint: no 'in all' line when exactly three local twins are missing")
    odd6 = [dict(rows[0], config_patch={})]
    check(any("given together" in p for p in check_plan(odd6, cf, None, files_of, man_ok, lambda j: None, ex, "H")["problems"]), "lint: an arm without its patch is refused (effective_patch)")
    odd7 = [dict(rows[0], run_id="ffff0000")]
    check(any("champion of today" in p for p in check_plan(odd7, cf, None, files_of, man_ok, lambda j: None, ex, "H")["problems"]), "lint: a row whose catalog / run id are not the champion's is refused even when its champion text is")
    check(drift["jobs"] == [] and drift["gaps"] == {} and drift["to_run"] == 0 and drift["keys"] == [], "lint: with a problem in the rows no job is built and no tape is looked for")

    def boom(j):
        raise FileNotFoundError("no tape for x")
    tf = check_plan(rows, cf, lambda c, r: cards[(c, r)], boom, man_ok, lambda j: None, ex, "H")
    check(any("the tape files cannot be resolved: no tape for x" in p for p in tf["problems"]), "lint: a tape that cannot be resolved is a problem, not a crash")
    check(plan_summary(rows) == "3 twins: AUDCAD early 2, AUDCAD mid 1", "plan_summary: counts by leg and window, early first")
    check(len(select_rows(rows, ["AUDCAD"], "early")) == 2 and len(select_rows(rows, ["EURUSD"], None)) == 0 and len(select_rows(rows, None, "mid")) == 1 and len(select_rows(rows)) == 3, "select_rows: legs and era filters")
    # ---- the mini-run rule
    pool = []
    for sym, era, micro, cyc in (("AUDCAD", "early", 12, 500), ("NZDCHF", "early", 18, 400), ("USDCAD", "early", 18, 900), ("NZDUSD", "early", 18, 900), ("EURUSD", "early", 99, 100),
                                 ("AUDCAD", "mid", 22, 600), ("USDCAD", "mid", 46, 500), ("AUDCAD", "mid", 46, 300), ("NZDCHF", "mid", 46, 300), ("EURUSD", "mid", 126, 700)):
        pool.append({"sym": sym, "era": era, "cand": "x%d" % len(pool), "arm": "p15_x%d" % len(pool), "local_micro": micro, "local_cycles": cyc})
    pk = pick_mini(pool, {("EURUSD", "early"): ["t"], ("EURUSD", "mid"): ["t"]})
    check([t for t, _r, _w in pk] == ["M1", "M2"] and pk[0][1]["sym"] == "USDCAD" and pk[0][1]["era"] == "early" and pk[0][1]["local_cycles"] == 900, "pick_mini: the early twin with the most micro-cycles, ties by cycles, legs without tapes excluded")
    check(pk[0][1]["arm"] == "p15_x2", "pick_mini: an exact tie (micro-cycles and cycles) goes to the first row in plan order, early")
    check(pk[1][1]["era"] == "mid" and pk[1][1]["sym"] == "AUDCAD" and pk[1][1]["local_micro"] == 46 and pk[1][1]["local_cycles"] == 300 and pk[1][1]["sym"] != pk[0][1]["sym"], "pick_mini: the mid twin of ANOTHER leg (USDCAD is taken), an exact tie goes to the first row in plan order")
    check("(46, the stale-fallback signature)" in pk[1][2] and pk[1][2].endswith("; 300 cycles") and "(18, the stale-fallback signature)" in pk[0][2] and pk[0][2].endswith("; 900 cycles"), "pick_mini: the reason names the exposure and the cycles of each pick")
    pk2 = pick_mini(pool, {})
    check(pk2[0][1]["sym"] == "EURUSD" and pk2[0][1]["era"] == "early" and pk2[1][1]["sym"] == "USDCAD" and pk2[1][1]["local_micro"] == 46 and pk2[1][1]["local_cycles"] == 500, "pick_mini: with every tape on the farm the most exposed early twin leads (EURUSD) and the mid twin is the most exposed of ANOTHER leg (USDCAD, 46; EURUSD's 126 is excluded)")
    try:
        pick_mini(pool, {(s, "early"): ["t"] for s in ("AUDCAD", "NZDCHF", "USDCAD", "NZDUSD", "EURUSD")})
        raised = False
    except ValueError:
        raised = True
    check(raised, "pick_mini: no early twin with tapes is an error")
    try:
        pick_mini([p for p in pool if p["sym"] == "USDCAD"], {})
        raised = False
    except ValueError:
        raised = True
    check(raised, "pick_mini: no mid twin of another leg is an error")
    # ---- the comparison of two documents
    base = _doc(micro=1)
    far = copy.deepcopy(base)
    far["seconds"], far["peak_memory_mb"] = 190.0, 12000.0
    v = judge_pair(base, far)
    check(v["identical"] and not v["keys_differ"] and not v["only_local"] and not v["only_farm"] and v["first_cycle"] is None and v["n_pos_differ"] == 0 and v["machine"]["seconds"] == (100.0, 190.0), "identical documents (the machine's numbers differ) are IDENTICAL")
    far2 = copy.deepcopy(base)
    far2["cycles_raw"][3]["profit"] = far2["cycles_raw"][3]["profit"] + 2.0 ** -40
    v2 = judge_pair(base, far2)
    check(not v2["identical"] and v2["keys_differ"] == ["cycles_raw"] and v2["first_cycle"]["index"] == 3 and v2["n_pos_differ"] == 1 and "cycles_raw" in v2["sections"], "one differing bit in cycle 3 is DIFFERENT and named by index 3")
    far3 = copy.deepcopy(base)
    far3["cycles_raw"].append(dict(base["cycles_raw"][0]))
    v3 = judge_pair(base, far3)
    check(not v3["identical"] and v3["first_cycle"]["index"] == 6 and v3["first_cycle"]["local"] is None and v3["n_pos_differ"] == 1 and v3["n_cycles"] == (6, 7), "an extra cycle differs at the length of the shorter list")
    far4 = copy.deepcopy(base)
    far4["leg"]["hours"][2][1] = -9.0
    v4 = judge_pair(base, far4)
    check(not v4["identical"] and v4["first_cycle"] is None and v4["first_hour"]["index"] == 2 and "leg" in v4["sections"] and v4["n_pos_differ"] == 0, "a differing hour is named by index and invents no cycle difference")
    far5 = copy.deepcopy(base)
    far5["extra_key"] = 1
    v5 = judge_pair(base, far5)
    check(not v5["identical"] and v5["only_farm"] == ["extra_key"] and not v5["keys_differ"], "a key only the farm document carries is a difference of the key set")
    far6 = {k: v_ for k, v_ in base.items() if k != "riskoff_stats"}
    v6 = judge_pair(base, far6)
    check(not v6["identical"] and v6["only_local"] == ["riskoff_stats"], "a key only the old twin carries is a difference of the key set")
    far7 = copy.deepcopy(base)
    far7["deposit"] = 10000000
    check(not judge_pair(base, far7)["identical"], "1.0e7 and 10000000 are different JSON: the type is part of the identity")
    check(shared_key_diff(base, far) == ([], [], []) and shared_key_diff({"seconds": 1, "a": 1}, {"seconds": 2, "a": 1}) == ([], [], []), "shared_key_diff leaves out the machine's own keys")
    check(positions_differ([1, 2, 3], [1, 9, 3, 4]) == 2 and positions_differ([], []) == 0, "positions_differ counts differing positions plus the length gap")

    def res_of(v_, **kw):
        r_ = {"tag": "", "sym": "AUDCAD", "era": "early", "cand": "x", "arm": "p15_x", "status": ST_DIFFERENT, "micro": 1, "local_cycles": 6, "local_ref": "r", "farm_path": "f", "meta": None, "verdict": v_, "note": ""}
        r_.update(kw)
        return r_
    ln2 = result_lines(res_of(v2))
    old_line = next(x for x in ln2 if x.strip().startswith("old twin :"))
    farm_line = next(x for x in ln2 if x.strip().startswith("farm     :"))
    check(json.loads(old_line.split(" : ", 1)[1]) == base["cycles_raw"][3] and json.loads(farm_line.split(" : ", 1)[1]) == far2["cycles_raw"][3], "result_lines: the old twin's cycle is on the old twin's line, the farm's on the farm's")
    ln4 = result_lines(res_of(v4))
    check(any("the cycle lists are equal" in x for x in ln4) and any("first differing hour of the summed curve: index 2" in x for x in ln4) and not any("FIRST DIFFERING CYCLE" in x for x in ln4), "result_lines: equal cycle lists and a differing hour are said so")
    check(not any("the cycle lists are equal" in x for x in ln2) and not any("first differing hour" in x for x in ln2), "result_lines: a differing cycle prints neither of those")
    ln5, ln6 = result_lines(res_of(v5)), result_lines(res_of(v6))
    check(any("keys only in the old twin: none; keys only in the farm document: extra_key" in x for x in ln5) and any("keys only in the old twin: riskoff_stats; keys only in the farm document: none" in x for x in ln6) and not any("keys only" in x for x in ln2),
          "result_lines: the keys only one side carries, in both directions")
    check(any("cycles local 6 / farm 7, 1 positions differ" in x for x in result_lines(res_of(v3))), "result_lines: the cycle counts, the old twin's first")
    two = render_report([res_of(v2), res_of(v2, arm="p15_y"), res_of(v2, sym="NZDCHF", era="mid")], {"title": "T", "prov": "P"}, False)
    check("twins that differ by leg and window: AUDCAD early 2, NZDCHF mid 1" in two, "report: the differing twins are counted by leg and window")
    # ---- compare_rows on temporary directories: identical, different, pending, stale, unreadable
    with tempfile.TemporaryDirectory() as td:
        hist, farm_base = os.path.join(td, "hist"), os.path.join(td, "farm")
        docs = {}
        rows2 = []
        for i, (sym, era, h) in enumerate((("AUDCAD", "early", "aaaa0001"), ("AUDCAD", "mid", "aaaa0001"), ("NZDCHF", "early", "bbbb0002"), ("USDCAD", "mid", "cccc0003"), ("USDCAD", "early", "cccc0003"))):
            d = _doc(sym, h, era, n=6 + i, micro=i)
            rel = twin_rel(sym, h, era)
            lp = os.path.join(hist, *rel.split("/"))
            os.makedirs(os.path.dirname(lp), exist_ok=True)
            with gzip.open(lp, "wt", encoding="utf-8") as f:
                json.dump(d, f)
            rw, pb = twin_row(sym, era, h, d, rel, ("T215_PASSPORT_" + sym, "abcd1234"))
            rows2.append(rw)
            docs[i] = d
        def put_farm(i, d_, meta=None):
            _lp, fp = row_paths(rows2[i], hist, farm_base)
            os.makedirs(os.path.dirname(fp), exist_ok=True)
            with gzip.open(fp, "wt", encoding="utf-8") as f:
                json.dump(d_, f)
            if meta is not None:
                with io.open(fp + ".meta.json", "w", encoding="utf-8") as f:
                    json.dump(meta, f)
        put_farm(0, dict(docs[0], seconds=190.5, peak_memory_mb=12000.0), {"wall_s": 321.5, "maxrss_mb": 9999.0, "host": "farmhost", "versions": {"python": "3.12", "numpy": "2.0", "pandas": "2.2", "pyarrow": "17"}})
        bitflip = copy.deepcopy(docs[1])
        bitflip["cycles_raw"][4]["profit"] += 2.0 ** -40
        put_farm(1, bitflip)
        # row 2 (NZDCHF early): no farm document -> pending
        put_farm(3, docs[3])
        stale = copy.deepcopy(docs[4])
        stale["ticks"] = 4242
        lp4, _fp4 = row_paths(rows2[4], hist, farm_base)
        put_farm(4, docs[4])
        with gzip.open(lp4, "wt", encoding="utf-8") as f:                           # the local twin is rewritten after the plan was emitted
            json.dump(stale, f)
        res = compare_rows(rows2, hist, farm_base, tags={0: "M1"})
        st = [r["status"] for r in res]
        check(st == [ST_IDENTICAL, ST_DIFFERENT, ST_PENDING, ST_IDENTICAL, ST_STALE], "compare_rows: identical / different / pending / identical / stale local: %s" % st)
        check(res[0]["tag"] == "M1" and res[0]["meta"]["wall_s"] == 321.5 and res[1]["meta"] is None and res[1]["verdict"]["first_cycle"]["index"] == 4, "compare_rows: the tag, the sidecar and the first differing cycle")
        check(res[2]["verdict"] is None and res[4]["verdict"] is None, "compare_rows: a pending or stale twin carries no verdict (never counted as identical)")
        t = tally(res)
        check(t[ST_IDENTICAL] == 2 and t[ST_DIFFERENT] == 1 and t[ST_PENDING] == 1 and t[ST_STALE] == 1 and t["compared"] == 3 and t["n"] == 5, "tally: the counts, compared = identical + different")
        broken_path = row_paths(rows2[0], hist, farm_base)[1]
        with io.open(broken_path, "wb") as f:
            f.write(b"not a gzip")
        res_b = compare_rows(rows2[:1], hist, farm_base)
        check(res_b[0]["status"] == ST_UNREADABLE and res_b[0]["verdict"] is None, "compare_rows: an unreadable farm document is NOT JUDGED, not identical")
        # ---- report text
        res[0]["meta"] = res[0]["meta"] or {}
        txt = render_report(res, {"title": "TITLE", "prov": "PROVENANCE-TEXT", "tail": ["TAIL-LINE"]}, False)
        lines = txt.split("\n")
        check(lines[0] == "TITLE" and lines[1] == PROV + ": PROVENANCE-TEXT", "report: the title, then the provenance line opening with the Cyrillic word")
        check("SUMMARY: 2 identical of 3 compared (plan 5; not replayed 1, unreadable 0, local twin changed 1)." in txt, "report: the summary line says N identical of M compared")
        check("local 100.0 s / farm run 190.5 s, farm wall 321.5 s, farm peak 9999.0 MB" in txt, "report: the timing line puts the old twin's seconds first and the farm's second, then the sidecar's wall time and peak")
        check("FIRST DIFFERING CYCLE: index 4" in txt and "old twin :" in txt and "farm     :" in txt and "cycles_raw" in txt, "report: the differing twin names its first cycle by index with both cycles and the sections")
        check("NOT REPLAYED YET" in txt and "NOT JUDGED - stale_local" in txt, "report: pending and stale twins are named, not hidden")
        check("twins that differ by leg and window: AUDCAD mid 1" in txt, "report: the differing twins by leg and window")
        check(all(m in txt for m in MEANING) and txt.rstrip().endswith("TAIL-LINE"), "report: the meaning of each outcome and the tail are printed")
        check("THIS RUN (partial): 1 of 5 twins DIFFER" in txt and "THIS RUN (mini): 1 of 5 twins DIFFER" in render_report(res, {"title": "T", "prov": "P", "label": "mini"}, False), "report: the outcome line for a difference carries the label of the run")
        check(all(ord(ch) < 128 for ch in txt.replace(PROV, "")), "report: ASCII only apart from the Cyrillic word")
        check("\r" not in txt and txt.endswith("\n") and not txt.endswith("\n\n"), "report: LF only, one newline at the end")
        out_path = os.path.join(td, "r", "rep.txt")
        write_text(txt, out_path)
        with io.open(out_path, encoding="utf-8", newline="") as f:
            check(f.read() == txt, "write_text: the report is written byte for byte, LF only")
    # ---- outcome and the meaning of each
    def fake(status, n=1):
        return [{"status": status, "sym": "AUDCAD", "era": "early", "arm": "p15_a", "verdict": {"first_cycle": {"index": 7}} if status == ST_DIFFERENT else None} for _ in range(n)]
    check(outcome(fake(ST_IDENTICAL, EXPECTED_TWINS), True) == "proven", "outcome: 80 of 80 identical (full) is PROVEN")
    check(outcome(fake(ST_IDENTICAL, EXPECTED_TWINS - 1), True) == "incomplete", "outcome: 79 of 79 identical is INCOMPLETE (the debt needs the whole set)")
    check(outcome(fake(ST_IDENTICAL, EXPECTED_TWINS - 1) + fake(ST_PENDING), True) == "incomplete", "outcome: one twin not replayed is INCOMPLETE")
    check(outcome(fake(ST_IDENTICAL, EXPECTED_TWINS - 1) + fake(ST_STALE), True) == "incomplete" and outcome(fake(ST_IDENTICAL, EXPECTED_TWINS - 1) + fake(ST_UNREADABLE), True) == "incomplete", "outcome: a stale or unreadable twin is INCOMPLETE")
    check(outcome(fake(ST_IDENTICAL, EXPECTED_TWINS - 1) + fake(ST_DIFFERENT), True) == "not_proven", "outcome: one different twin is NOT PROVEN")
    check(outcome(fake(ST_DIFFERENT) + fake(ST_PENDING), True) == "not_proven", "outcome: a difference outranks a missing twin")
    check(outcome(fake(ST_IDENTICAL, 2), False) == "part_ok" and outcome(fake(ST_IDENTICAL) + fake(ST_DIFFERENT), False) == "part_differs" and outcome(fake(ST_IDENTICAL) + fake(ST_PENDING), False) == "incomplete", "outcome: the partial and mini-run outcomes")
    check(outcome(fake(ST_IDENTICAL, 80), False) == "part_ok", "outcome: all 80 identical in a FILTERED run is only part_ok - the debt is never closed by a filter")
    check(outcome([], True) == "incomplete" and outcome([], False) == "incomplete", "outcome: an empty set proves nothing, filtered or not")
    check("PROVEN - 80 of 80" in this_run_lines(fake(ST_IDENTICAL, 80), "proven")[0] and "Close the debt" in this_run_lines(fake(ST_IDENTICAL, 80), "proven")[0], "this_run: PROVEN says to close the debt")
    nl = this_run_lines(fake(ST_IDENTICAL, 79) + fake(ST_DIFFERENT), "not_proven")[0]
    check("NOT PROVEN - 1 of 80 twins differ" in nl and "cycle index 7" in nl and "Restate the five-leg lever numbers" in nl and "stays open" in nl, "this_run: NOT PROVEN names the first differing cycle and says to restate")
    check("INCOMPLETE - 79 identical, 0 different, 1 not replayed" in this_run_lines(fake(ST_IDENTICAL, 79) + fake(ST_PENDING), "incomplete")[0], "this_run: INCOMPLETE counts")
    check([compare_exit(fake(ST_IDENTICAL, 80), True), compare_exit(fake(ST_DIFFERENT), True), compare_exit(fake(ST_PENDING), True), compare_exit(fake(ST_IDENTICAL, 2), False), compare_exit(fake(ST_DIFFERENT), False)] == [0, 1, 3, 0, 1], "compare_exit: 0 identical, 1 different, 3 incomplete")
    # ---- the launcher with fakes: refusals, order, resume, failures, dry
    calls = []
    class Farm:
        root = "/farm"
    lrows = [dict(r_) for r_ in rows]
    lrows.append(dict(rows[0], era="mid", cand="zzzz9999", arm="p15_zzzz9999"))
    hk = {"check_code": lambda: 0, "lint": lambda rs: {"problems": [], "warnings": ["w1"], "gaps": {}}, "farm": Farm(), "jobs": lambda grp: [{"key": "%s__%s" % (r_["era"], r_["cand"]), "est_mb": 14964} for r_ in grp],
          "written": lambda j: j["key"] == "early__bbbb0002", "fleet": lambda era, farm: 10 if era == "early" else 5, "runner": lambda js, w: calls.append(("run", [j["key"] for j in js], w)),
          "drive": lambda farm, keys, coll, restart_fn=None, poll_s=0, out=None: calls.append(("drive", list(keys), poll_s)) or {"got": set(keys), "bad": {}, "failed": set(), "unfinished": []},
          "verify": lambda j: True}
    msgs = []
    plan_file = os.path.join(tempfile.gettempdir(), "t595_selftest_no_such_plan.json")
    rc = launch(lrows, plan_file, hk, out=msgs.append, poll_s=7.0)
    check(rc == 0 and [c[0] for c in calls] == ["run", "drive", "run", "drive"], "launch: per era, run then drive, early first: %s" % calls)
    check(calls[0] == ("run", ["early__aaaa0001"], 10) and calls[2][0] == "run" and calls[2][1] == ["mid__aaaa0001", "mid__zzzz9999"] and calls[2][2] == 5, "launch: a job with a farm document is skipped (resume by key), the fleet is per era")
    check(calls[1][2] == 7.0, "launch: the poll interval reaches the drive")
    check(any("warning: w1" in m for m in msgs), "launch: lint warnings are printed")
    calls.clear()
    msgs.clear()
    check(launch(lrows, plan_file, dict(hk, check_code=lambda: 1), out=msgs.append) == 2 and not calls and any("REFUSED: --check-code exited 1" in m for m in msgs), "launch: REFUSED, runs nothing, unless --check-code exits 0")
    msgs.clear()
    check(launch(lrows, plan_file, dict(hk, lint=lambda rs: {"problems": ["p1", "p2"], "warnings": [], "gaps": {}}), out=msgs.append) == 2 and not calls and any("REFUSED: the lint found 2 problems, first: p1" in m for m in msgs), "launch: REFUSED, runs nothing, when the lint finds a problem")
    msgs.clear()
    check(launch(lrows, plan_file, hk, out=msgs.append, dry=True) == 0 and not calls and sum(1 for m in msgs if "DRY: would ship" in m) == 2, "launch: --dry ships nothing and runs nothing")
    msgs.clear()
    check(launch(lrows, plan_file, dict(hk, written=lambda j: True), out=msgs.append) == 0 and not calls, "launch: every job written means nothing to run")
    check(launch(lrows, plan_file, dict(hk, drive=lambda farm, keys, coll, restart_fn=None, poll_s=0, out=None: {"got": set(), "bad": {}, "failed": {keys[0]}, "unfinished": []}, failure=lambda k: "FAILED " + k), out=msgs.append) == 1, "launch: a failed job gives exit 1")
    check(launch(lrows, plan_file, dict(hk, drive=lambda farm, keys, coll, restart_fn=None, poll_s=0, out=None: {"got": set(keys), "bad": {keys[0]: "sha mismatch"}, "failed": set(), "unfinished": []}), out=msgs.append) == 1, "launch: a bad result gives exit 1")
    check(launch(lrows, plan_file, dict(hk, drive=lambda farm, keys, coll, restart_fn=None, poll_s=0, out=None: {"got": set(), "bad": {}, "failed": set(), "unfinished": list(keys)}), out=msgs.append) == 1, "launch: an unfinished job gives exit 1")
    check(launch(lrows, plan_file, dict(hk, verify=lambda j: False), out=msgs.append) == 1 and any("have no local farm document" in m for m in msgs), "launch: a collected job with no local farm document gives exit 1")
    msgs.clear()
    launch(lrows, plan_file, dict(hk, drive=lambda farm, keys, coll, restart_fn=None, poll_s=0, out=None: {"got": set(keys), "bad": {keys[0]: "sha mismatch"}, "failed": set(), "unfinished": []}), out=msgs.append)
    check("FAILED early__aaaa0001 (sha mismatch)" in msgs and any("0 failed, 1 bad results, 0 unfinished" in m for m in msgs), "launch: a bad result prints its key and its reason, and the group line counts it")
    # the farm and the restart function the launcher hands on
    farm_obj = hk["farm"]
    seen_f, restarts = [], []

    def rec_fleet(era, farm):
        seen_f.append(farm)
        return 10 if era == "early" else 5

    def rec_drive(farm, keys, coll, restart_fn=None, poll_s=0, out=None):
        seen_f.append(farm)
        restarts.append(restart_fn)
        return {"got": set(keys), "bad": {}, "failed": set(), "unfinished": []}
    calls.clear()
    launch(lrows, plan_file, dict(hk, fleet=rec_fleet, drive=rec_drive), out=msgs.append)
    check(len(seen_f) == 4 and all(f is farm_obj for f in seen_f), "launch: the farm handed to the fleet and to the drive is the launcher's own")
    calls.clear()
    restarts[0](["early__aaaa0001"])
    restarts[1](["mid__zzzz9999"])
    check(calls == [("run", ["early__aaaa0001"], 10), ("run", ["mid__zzzz9999"], 5)], "launch: the restart function ships again only the jobs still waiting, at the fleet of its era: %s" % calls)
    # without hooks the launcher uses t614's own jobs, collector and failure line, and t613's fleet and drive
    saved_t14 = (T14.card_of, T14.collect, T14.failure_line)
    T14.card_of = lambda c, r: cards[(c, r)]
    coll_calls = []
    T14.collect = lambda farm, keys=None, out=None, problems=None: coll_calls.append((farm, keys, problems)) or []
    T14.failure_line = lambda farm, k: "FAILURE-LINE " + k

    def drive_with_coll(farm, keys, coll, restart_fn=None, poll_s=0, out=None):
        coll({"k1"}, {"p": 1})
        return {"got": set(), "bad": {"kb": "sha mismatch"}, "failed": {"kf"}, "unfinished": []}
    hk2 = {k: v for k, v in hk.items() if k not in ("jobs", "failure")}
    hk2["drive"] = drive_with_coll
    calls.clear()
    msgs.clear()
    try:
        rc_d = launch(lrows[:1], plan_file, hk2, out=msgs.append)
    finally:
        T14.card_of, T14.collect, T14.failure_line = saved_t14
    check(rc_d == 1 and len(calls) == 1 and calls[0][0] == "run" and calls[0][1][0].startswith("pool__AUDCAD_p15_aaaa0001_2010-05-20_2014-12-01_"), "launch: without a jobs hook the jobs are the rows' own: %s" % calls)
    check(coll_calls == [(farm_obj, {"k1"}, {"p": 1})], "launch: the collector is t614's collect on the launcher's farm, with the keys and the problems dict it is given")
    check("FAILURE-LINE kf" in msgs and "FAILED kb (sha mismatch)" in msgs, "launch: a failed job prints t614's failure line, a bad result prints its reason")
    s1_calls = []
    fake_s1 = types.SimpleNamespace(fleet_for=lambda era, farm: s1_calls.append(("fleet", era)) or 3,
                                    drive=lambda farm, keys, coll, restart_fn=None, poll_s=0, out=None: s1_calls.append(("drive", list(keys))) or {"got": set(keys), "bad": {}, "failed": set(), "unfinished": []})
    saved_s1 = globals()["stage1_module"]
    globals()["stage1_module"] = lambda: fake_s1
    try:
        calls.clear()
        rc_s1 = launch(lrows[:1], plan_file, {k: v for k, v in hk.items() if k not in ("fleet", "drive")}, out=msgs.append)
        snap1 = (list(s1_calls), list(calls))
        calls.clear()
        s1_calls.clear()
        rc_s2 = launch(lrows[:1], plan_file, {k: v for k, v in hk.items() if k != "drive"}, out=msgs.append)
        snap2 = (list(s1_calls), list(calls))
    finally:
        globals()["stage1_module"] = saved_s1
    check(rc_s1 == 0 and snap1 == ([("fleet", "early"), ("drive", ["early__aaaa0001"])], [("run", ["early__aaaa0001"], 3)]), "launch: without hooks the fleet and the drive are t613's: %s" % (snap1,))
    check(rc_s2 == 0 and snap2 == ([("drive", ["early__aaaa0001"])], [("run", ["early__aaaa0001"], 10)]), "launch: a fleet hook alone still takes the drive from t613: %s" % (snap2,))
    # ---- the mini-run end to end with fakes: the launcher is the one the full replay uses
    with tempfile.TemporaryDirectory() as td2:
        hist2, farm2 = os.path.join(td2, "hist"), os.path.join(td2, "farm")
        mrows = []
        for sym, era, h, m in (("AUDCAD", "early", "aaaa0001", 7), ("NZDCHF", "early", "bbbb0002", 5), ("USDCAD", "mid", "cccc0003", 9), ("NZDCHF", "mid", "bbbb0002", 1)):
            d = _doc(sym, h, era, n=10, micro=m)
            rel = twin_rel(sym, h, era)
            lp = os.path.join(hist2, *rel.split("/"))
            os.makedirs(os.path.dirname(lp), exist_ok=True)
            with gzip.open(lp, "wt", encoding="utf-8") as f:
                json.dump(d, f)
            mrows.append(twin_row(sym, era, h, d, rel, ("T215_PASSPORT_" + sym, "abcd1234"))[0])
        plan2 = write_json(mrows, os.path.join(td2, "plan.json"))
        shipped = []

        def mini_runner(js, w):
            shipped.extend(j["key"] for j in js)

        polls = []

        def mini_drive(farm, keys, coll, restart_fn=None, poll_s=0, out=None):
            polls.append(poll_s)
            for r_ in mrows:
                if r_["era"] + r_["cand"] not in keys:
                    continue                                                        # only the jobs the launcher shipped come back
                d = _doc(r_["sym"], r_["cand"], r_["era"], n=10, micro=r_["local_micro"])
                if r_["sym"] == "USDCAD":
                    d["cycles_raw"][5]["profit"] += 2.0 ** -40                      # the mid twin comes back with one differing bit
                _lp, fp = row_paths(r_, hist2, farm2)
                os.makedirs(os.path.dirname(fp), exist_ok=True)
                with gzip.open(fp, "wt", encoding="utf-8") as f:
                    json.dump(d, f)
            return {"got": set(keys), "bad": {}, "failed": set(), "unfinished": []}
        mini_hooks = {"check_code": lambda: 0, "farm": Farm(), "fleet": lambda era, farm: 1, "drive": mini_drive, "runner": mini_runner, "written": lambda j: False, "verify": lambda j: True,
                      "jobs": lambda grp: [{"key": r_["era"] + r_["cand"], "est_mb": 1} for r_ in grp],
                      "lint": lambda rs: {"problems": [], "warnings": [], "gaps": {("AUDCAD", "early"): ["t"]}}}
        rep_path = os.path.join(td2, "mini.txt")
        saved_stdout = sys.stdout
        sys.stdout = io.StringIO()
        try:
            rc_m = cmd_mini(plan2, False, log=lambda m: None, hooks=mini_hooks, hist_dir=hist2, farm_base=farm2, report_path=rep_path)
        finally:
            printed = sys.stdout.getvalue()
            sys.stdout = saved_stdout
        with io.open(rep_path, encoding="utf-8") as f:
            mtxt = f.read()
        check(rc_m == 1, "mini: a differing twin gives exit 1 (the report is the verdict): rc=%s" % rc_m)
        check(shipped == ["earlybbbb0002", "midcccc0003"], "mini: exactly two jobs are shipped, the early one first: the most exposed early twin whose tapes are on the farm (AUDCAD early, 7, is excluded by its gap), then the mid twin of another leg: %s" % shipped)
        check("M1 NZDCHF early p15_bbbb0002 : IDENTICAL" in mtxt and "M2 USDCAD mid   p15_cccc0003 : DIFFERENT" in mtxt, "mini: M1 identical, M2 different, each with its tag")
        check("FIRST DIFFERING CYCLE: index 5" in mtxt, "mini: the first differing cycle of the mid twin is named by index")
        check(polls == [60.0, 60.0], "mini: the farm is polled every 60 s, not every 300 s: %s" % polls)
        rep_fail = os.path.join(td2, "fail.txt")
        sys.stdout = io.StringIO()
        try:
            rc_fail = cmd_mini(plan2, False, log=lambda m: None, hooks=dict(mini_hooks, drive=lambda farm, keys, coll, restart_fn=None, poll_s=0, out=None: {"got": set(), "bad": {}, "failed": set(keys), "unfinished": []},
                                                                               failure=lambda k: "F " + k), hist_dir=hist2, farm_base=os.path.join(td2, "farm_empty"), report_path=rep_fail)
        finally:
            sys.stdout = saved_stdout
        with io.open(rep_fail, encoding="utf-8") as f:
            ftxt0 = f.read()
        check(rc_fail == 2 and "NOT REPLAYED YET" in ftxt0 and "THIS RUN: INCOMPLETE" in ftxt0, "mini: a launcher that ends with a failure writes what exists (not replayed) and exits 2")
        check(printed == mtxt + "\n" and "PREDICTION" in mtxt and "THE MISS" in mtxt and "THIS RUN (mini-run): 1 of 2 twins DIFFER" in mtxt, "mini: the report carries the prediction and is also printed")
        check("MINI TWINS (the rule" in mtxt and "M1 NZDCHF early p15_bbbb0002: the most micro-cycles (5, the stale-fallback signature)" in mtxt, "mini: the picked twins and the rule are listed")
        shipped.clear()
        check(cmd_mini(plan2, True, log=lambda m: None, hooks=mini_hooks, hist_dir=hist2, farm_base=farm2, report_path=os.path.join(td2, "dry.txt")) == 0 and not shipped and not os.path.exists(os.path.join(td2, "dry.txt")), "mini: --dry ships nothing, judges nothing, writes nothing")
        before = os.path.getmtime(rep_path)
        check(cmd_mini(plan2, False, log=lambda m: None, hooks=dict(mini_hooks, check_code=lambda: 1), hist_dir=hist2, farm_base=farm2, report_path=rep_path) == 2 and os.path.getmtime(rep_path) == before and not shipped,
              "mini: a refused launch is exit 2, ships nothing and leaves the earlier report alone")
        try:
            cmd_mini(os.path.join(td2, "missing.json"), True, log=lambda m: None)
            raised = False
        except SystemExit:
            raised = True
        check(raised, "mini: a missing plan says to run --emit first")
        # ---- compare end to end on the same plan: two of four twins were replayed
        sys.stdout = io.StringIO()
        try:
            rc_c = cmd_compare(plan2, None, None, os.path.join(td2, "cmp.txt"), log=lambda m: None, hist_dir=hist2, farm_base=farm2)
            rc_c2 = cmd_compare(plan2, ["USDCAD"], "mid", os.path.join(td2, "cmp2.txt"), log=lambda m: None, hist_dir=hist2, farm_base=farm2)
            rc_c3 = cmd_compare(plan2, ["NZDCHF"], "early", os.path.join(td2, "cmp3.txt"), log=lambda m: None, hist_dir=hist2, farm_base=farm2)
        finally:
            sys.stdout = saved_stdout
        with io.open(os.path.join(td2, "cmp.txt"), encoding="utf-8") as f:
            ctxt = f.read()
        check(rc_c == 1 and "SUMMARY: 1 identical of 2 compared (plan 4; not replayed 2, unreadable 0, local twin changed 0)." in ctxt and "THIS RUN (partial): 1 of 4 twins DIFFER" in ctxt, "compare: a partial plan with a difference is exit 1 and says so: %s" % rc_c)
        check(rc_c2 == 1 and rc_c3 == 0, "compare: the filters reach the rows (USDCAD mid differs: exit 1; NZDCHF early is identical: exit 0)")
        with io.open(os.path.join(td2, "cmp3.txt"), encoding="utf-8") as f:
            second3 = f.read().split("\n")[1]
        check("`python -X utf8 scripts/t595_twin_replay.py --compare --legs NZDCHF --era early`" in second3, "compare: the provenance line carries the command line with its filters")
        # the whole set of the design judged identical proves the claim; the same rows filtered never do (the size of the design is patched to 4 for this check)
        farm4 = os.path.join(td2, "farm4")
        for r_ in mrows:
            _lp4, fp4 = row_paths(r_, hist2, farm4)
            os.makedirs(os.path.dirname(fp4), exist_ok=True)
            with gzip.open(fp4, "wt", encoding="utf-8") as f:
                json.dump(_doc(r_["sym"], r_["cand"], r_["era"], n=10, micro=r_["local_micro"]), f)
        saved_expected = EXPECTED_TWINS
        globals()["EXPECTED_TWINS"] = 4
        sys.stdout = io.StringIO()
        try:
            rc_f = cmd_compare(plan2, None, None, os.path.join(td2, "full.txt"), log=lambda m: None, hist_dir=hist2, farm_base=farm4)
            rc_g = cmd_compare(plan2, ["NZDCHF"], None, os.path.join(td2, "part.txt"), log=lambda m: None, hist_dir=hist2, farm_base=farm4)
            rc_h = cmd_compare(plan2, None, None, os.path.join(td2, "short.txt"), log=lambda m: None, hist_dir=hist2, farm_base=farm2)
        finally:
            globals()["EXPECTED_TWINS"] = saved_expected
            sys.stdout = saved_stdout
        with io.open(os.path.join(td2, "full.txt"), encoding="utf-8") as f:
            ftxt = f.read()
        with io.open(os.path.join(td2, "part.txt"), encoding="utf-8") as f:
            ptxt = f.read()
        check(rc_f == 0 and "THIS RUN: PROVEN - 4 of 4 twins bit-identical" in ftxt and "SUMMARY: 4 identical of 4 compared (plan 4;" in ftxt, "compare: the whole design judged identical is PROVEN (exit 0)")
        check(rc_g == 0 and "THIS RUN (partial): 2 of 2 twins bit-identical" in ptxt and "THIS RUN: PROVEN" not in ptxt, "compare: the same rows filtered to two legs are only a partial result, never PROVEN")
        check(rc_h == 1, "compare: a plan with a different twin is exit 1 even when it is the whole design")
        try:
            cmd_compare(plan2, ["EURUSD"], None, os.path.join(td2, "x.txt"), log=lambda m: None, hist_dir=hist2, farm_base=farm2)
            raised = False
        except SystemExit:
            raised = True
        check(raised and not os.path.exists(os.path.join(td2, "x.txt")), "compare: a filter that matches no row is refused and writes nothing")
    # ---- the plan on disk is a t614 plan: the fields plan_jobs reads are in every row, and the file round-trips floats
    with tempfile.TemporaryDirectory() as td3:
        pth = write_json(rows, os.path.join(td3, "sub", "p.json"))
        back = load_plan(pth)
        check(back == rows and all(k in back[0] for k in ("sym", "era", "arm", "config_patch", "static", "interleaved", "sub", "swap")), "plan file: round-trips (floats, bools) and holds the schema t614 --run takes")
        bad_plan = os.path.join(td3, "bad.json")
        with io.open(bad_plan, "w", encoding="utf-8") as f:
            f.write('{"a": 1}')
        try:
            load_plan(bad_plan)
            raised = False
        except SystemExit:
            raised = True
        check(raised, "plan file: an object that is not a list is refused")
        check(not os.path.exists(os.path.join(td3, "sub", "p.json.tmp")), "plan file: no temporary file is left behind")
    # ---- small readers
    with tempfile.TemporaryDirectory() as td4:
        mp = os.path.join(td4, "d.json.gz")
        check(read_meta(mp) is None, "read_meta: no sidecar gives None")
        with io.open(mp + ".meta.json", "w", encoding="utf-8") as f:
            f.write("{broken")
        check(read_meta(mp) is None, "read_meta: a broken sidecar gives None")
        with io.open(mp + ".meta.json", "w", encoding="utf-8") as f:
            f.write('{"wall_s": 5.5}')
        check(read_meta(mp) == {"wall_s": 5.5}, "read_meta: reads the sidecar of a document")
        lp = os.path.join(td4, "levp_%s.json")
        with io.open(lp % "AUDCAD", "w", encoding="utf-8") as f:
            json.dump(_levp(), f)
        check(read_levp("AUDCAD", lp) == _levp(), "read_levp: the file of the leg")
    # ---- the commands, with their inputs injected: emit, check-plan, launch
    with tempfile.TemporaryDirectory() as td5:
        logs5 = []
        out5 = os.path.join(td5, "x", "plan.json")
        hk5 = {"champion_of": lambda s_: champ, "levp_of": lambda s_: _levp(), "read_doc": lambda pth: fs[pth], "exists": lambda pth: pth in fs,
               "lint": lambda rs: {"problems": ["tape x"], "warnings": ["warn y"], "to_run": 3, "jobs": [], "n": 3}}
        rc_e = cmd_emit(out5, ["AUDCAD"], logs5.append, hk5, "H")
        txt5 = "\n".join(logs5)
        check(rc_e == 0 and load_plan(out5) == rows, "emit: writes the plan the rows make")
        check("emit: 3 twins: AUDCAD early 2, AUDCAD mid 1" in txt5 and "note: absent, not emitted: pool/AUDCAD_p15_bbbb0002_2015-01-20_2022-05-01.json.gz" in txt5 and "plan written" in txt5, "emit: the summary, the absent twin as a note, the written plan")
        check("exposure: 6 micro-cycles" in txt5 and "the most exposed: AUDCAD early p15_aaaa0001 3, AUDCAD mid p15_aaaa0001 3, AUDCAD early p15_bbbb0002 0" in txt5, "emit: the exposure and the three most exposed twins, stable order")
        check("lint: 1 problems, 3 jobs to run" in txt5 and "warning warn y" in txt5 and "lint: tape x" in txt5, "emit: the lint after the write is shown as advice")
        logs6 = []
        out6 = os.path.join(td5, "y", "plan.json")
        rc_e2 = cmd_emit(out6, ["AUDCAD"], logs6.append, dict(hk5, champion_of=lambda s_: ("T215_PASSPORT_AUDCAD", "99999999")), "H")
        check(rc_e2 == 2 and not os.path.exists(out6) and any("REFUSED: " in m and "problems, no plan written" in m for m in logs6) and any("PROBLEM" in m for m in logs6), "emit: a problem refuses (exit 2) and writes no plan")
        logs7 = []
        check(cmd_check_plan(out5, logs7.append, hk5) == 1 and any("lint: 1 problems, 1 warnings, 3 of 3 jobs still to run" in m for m in logs7), "check-plan: problems give exit 1 and the counts are logged: %s" % logs7)
        logs8 = []
        ok5 = dict(hk5, lint=lambda rs: {"problems": [], "warnings": [], "to_run": 3, "jobs": [{"est_mb": 14964}, {"est_mb": 14964}, {"est_mb": 27369}], "n": 3})
        check(cmd_check_plan(out5, logs8.append, ok5) == 0 and any("memory prices of the jobs (MB: count): 14964: 2, 27369: 1" in m for m in logs8) and any("3 twins: AUDCAD early 2, AUDCAD mid 1" in m for m in logs8), "check-plan: a clean plan gives exit 0 and the prices")
        hl = dict(hk, runner=lambda js, w: calls.append(("run", [j["key"] for j in js], w)))
        calls.clear()
        logs9 = []
        rc_l = cmd_launch(out5, ["AUDCAD"], "mid", False, 9.0, hl, logs9.append)
        check(rc_l == 0 and [c[0] for c in calls] == ["run", "drive"] and calls[0][1] == ["mid__aaaa0001"] and calls[1][2] == 9.0 and any("every job has its farm document; next:" in m for m in logs9), "launch command: the filters pick the row, the poll interval reaches the drive, the next step is named")
        calls.clear()
        logs10 = []
        check(cmd_launch(out5, None, None, True, 9.0, hl, logs10.append) == 0 and not calls and not any("next:" in m for m in logs10), "launch command: --dry ships nothing and names no next step")
        try:
            cmd_launch(out5, ["EURUSD"], None, False, 9.0, hl, logs10.append)
            raised = False
        except SystemExit:
            raised = True
        check(raised, "launch command: a filter that matches no row is refused")
    # ---- main: the arguments reach the commands
    seen = []
    names = ("cmd_emit", "cmd_check_plan", "cmd_mini", "cmd_launch", "cmd_compare", "self_test")
    saved_fn = {n_: globals()[n_] for n_ in names}
    for n_ in names:
        globals()[n_] = (lambda n2: (lambda *a_, **k_: seen.append((n2, a_)) or 7))(n_)
    try:
        r1 = main(["--emit", "--write", "W.json", "--legs", "audcad, eurusd,nzdchf , nzdusd,usdcad"])
        r2 = main(["--emit"])
        r3 = main(["--check-plan"])
        r4 = main(["--check-plan", "P.json"])
        r5 = main(["--mini", "--dry"])
        r6 = main(["--launch", "--legs", "NZDCHF", "--era", "mid", "--dry", "--poll-s", "5"])
        r7 = main(["--launch"])
        r8 = main(["--compare", "P.json", "--legs", "usdcad", "--era", "mid", "--out", "O.txt"])
        r9 = main(["--compare"])
        r10 = main(["--self-test"])
        try:
            main(["--emit", "--legs", "GBPJPY"])
            raised = False
        except SystemExit:
            raised = True
        saved_out = sys.stdout
        sys.stdout = io.StringIO()
        try:
            r11 = main([])
        finally:
            sys.stdout = saved_out
    finally:
        for n_ in names:
            globals()[n_] = saved_fn[n_]
    check(seen[0] == ("cmd_emit", ("W.json", ("AUDCAD", "EURUSD", "NZDCHF", "NZDUSD", "USDCAD"))) and seen[1] == ("cmd_emit", (PLAN_PATH, LEGS)), "main: --emit takes --write and --legs (upper-cased), all five legs by default")
    check(seen[2] == ("cmd_check_plan", (PLAN_PATH,)) and seen[3] == ("cmd_check_plan", ("P.json",)), "main: --check-plan takes the default plan or the one named")
    check(seen[4] == ("cmd_mini", (PLAN_PATH, True)), "main: --mini --dry")
    check(seen[5] == ("cmd_launch", (PLAN_PATH, ("NZDCHF",), "mid", True, 5.0)) and seen[6] == ("cmd_launch", (PLAN_PATH, (), None, False, 300.0)), "main: --launch passes plan, legs, era, dry and the poll interval (default 300 s)")
    check(seen[7] == ("cmd_compare", ("P.json", ("USDCAD",), "mid", "O.txt")) and seen[8] == ("cmd_compare", (PLAN_PATH, (), None, None)), "main: --compare passes plan, legs, era and --out")
    check(seen[9] == ("self_test", ()) and r1 == r2 == r3 == r4 == r5 == r6 == r7 == r8 == r9 == r10 == 7 and len(seen) == 10, "main: the exit code of the command is the exit code of main, one command per call")
    check(raised and r11 == 0, "main: a pair outside the five legs is refused; no argument prints the help and exits 0")
    # ---- provenance text
    pt = prov_text("--compare", os.path.join(ROOT, "no_such_plan.json"), 80, [{"meta": {"host": "farmnode", "versions": {"python": "3.12", "numpy": "2.0", "pandas": "2.2", "pyarrow": "17"}}}])
    check("by `python -X utf8 scripts/t595_twin_replay.py --compare`" in pt and "host farmnode" in pt and "from 80 rows" in pt and "no plan file" in pt and "script md5 " in pt and "(by date)" in pt, "prov_text: command, rows, host, versions, md5")
    check(len(script_md5()) == 12 and len(file_sha(os.path.abspath(__file__))) == 64, "script_md5 and file_sha")
    with tempfile.TemporaryDirectory() as td6:
        pf = write_json([{"a": 1}], os.path.join(td6, "p.json"))
        check(("(sha256 %s)" % file_sha(pf)[:12]) in prov_text("--mini", pf, 2, []) and "no plan file" not in prov_text("--mini", pf, 2, []), "prov_text: the first 12 characters of the plan file's sha256")
    if bad:
        print("self-test t595_twin_replay: FAILED")
        for m in bad:
            print("  - " + m)
        print("t595_twin_replay self-test FAILED: %d checks" % len(bad))
        return 1
    print("self-test t595_twin_replay: OK (%.1f s: the candidates and names of the twins, the micro-cycle boundary, the rows and their problems, the jobs against t614's plan_jobs, the lint, the mini-run rule, the comparison "
          "with a one-bit, an extra-cycle, a key-set and a stale-local case, the report and the outcome of each case, the launcher's refusals, order, resume and failures, the mini-run end to end; no process started)" % (time.time() - t0))
    return 0


# ============================================================================== main

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--emit", action="store_true")
    ap.add_argument("--write", default=PLAN_PATH)
    ap.add_argument("--check-plan", nargs="?", const=PLAN_PATH, metavar="PLAN")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--launch", nargs="?", const=PLAN_PATH, metavar="PLAN")
    ap.add_argument("--compare", nargs="?", const=PLAN_PATH, metavar="PLAN")
    ap.add_argument("--legs", default="")
    ap.add_argument("--era", choices=ERAS)
    ap.add_argument("--out", default=None)
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--poll-s", type=float, default=300.0)
    a = ap.parse_args(argv)
    legs = tuple(s.strip().upper() for s in a.legs.split(",") if s.strip())
    for s in legs:
        if s not in LEGS:
            raise SystemExit("[T-595] %s is not one of the five legs %s" % (s, ",".join(LEGS)))
    if a.self_test:
        return self_test()
    if a.emit:
        return cmd_emit(a.write, legs or LEGS)
    if a.check_plan:
        return cmd_check_plan(a.check_plan)
    if a.mini:
        return cmd_mini(PLAN_PATH, a.dry)
    if a.launch:
        return cmd_launch(a.launch, legs, a.era, a.dry, a.poll_s)
    if a.compare:
        return cmd_compare(a.compare, legs, a.era, a.out)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
