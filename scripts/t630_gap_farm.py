# -*- coding: utf-8 -*-
# table:ok - history arms are farm DOCUMENTS (no card metrics); the paired table here prints income, piggy floor, yearly income/floor, trades and which half moved, and every (leg, era) with a differing arm is ALSO rendered through scripts/verdict_table.py on the same piggy numbers
# leg:ok - the per-leg question is asked: leg_or_law.judge per (era, arm) over the seven legs, identical cells counted as a zero effect
# rank:ok - nothing is ranked to be selected: the arms are a fixed design from the T-630 accept (4), sorted only for display
# money:ok - no money rule of its own: income and floor come from t508_floor_levers._row_of (liquidation income, the piggy machine floor)
"""T-630 STAGE 1: THE GAP-BLOCK ARMS OF THE SEVEN LIVE LEGS ON THE FARM (op_stop base vs no_gap / inc_lot / op_stop x6 / the author's threshold).

WHY (docs/tasks.yaml T-630, accept (3)-(7), predictions P1-P7 in predict_1102, stage0_1103: a jump inside a live basket on 21 of 21 cells, so
stage 1 is lawful). The EA's gap block (GapControl): when price jumps past a knee level by GapMinPips (10) without the knee opening, op_stop
(the champions' setting) puts up to GapMaxStopOrders (3) stop orders on the skipped levels; no_gap opens one knee at market with its ordinary lot;
inc_lot one enlarged knee. Fill semantics of these paths: T-646 core_1103 (the engine fills at the FIRST tick past the level; verified for
weekend gaps only; a mid-session data hole followed by a jump is UNVERIFIED) - every number here carries DEBT T-646.

THE ARMS (one config field family differs from the base, proven by scripts/experiment_manifest.py for every leg, era kind and arm):
  nogap  {"gap_control": "no_gap"}
  inclot {"gap_control": "inc_lot"}            the port's INTENT: calc_lot.mqh:81 (BUY always a gap) is UNVERIFIED against MT5 (T-501, T-243)
  ms6    {"gap_max_stop_orders": 6}
  gminN  {"gap_min_pips_base_buy": N, "gap_min_pips_base_sell": N}, N = min(base step buy, sell) - 2, only where N < 10 (EURCAD 2, NZDCHF 6).
         CHOSEN (the accept names one number): both sides get the same N, the author's rule "GapMinPips at least 2 pips below ANY step";
         N = 2 is below the author's harvested range 5..600 (AUTHOR_RANGES) - the engine's validate() accepts it (>= 0).
CONTROLS (not re-run, the T-629 controls on the same code): history = logs/t614_farm_pool/t629/<SYM>_noop_<window>.farm.json.gz (the champion
with its noop patch, adaptive route, era window, tree c0842dd18b36); ours = run_catalog/T629_SIDEOFF_<SYM>/<sym>_control_pad0p30_p<champ>.json
(robo realmoney flags, deposit 90000, pad 0.30, 2022-06-01..2026-07-15, core 41c36b9f). The mini-run RE-RUNS the GBPCAD mid control under
sub t630 and gates the reuse on it being bit-identical to the T-629 document.

    python -X utf8 scripts/t630_gap_farm.py --plan [--write]          # rows, manifests (all fields), lint, tapes on the farm
    python -X utf8 scripts/t630_gap_farm.py --submit mini|full [--max-workers N]   # check-code, lint, then t614 run_jobs (no wait)
    python -X utf8 scripts/t630_gap_farm.py --collect                  # t614 collect of finished farm results
    python -X utf8 scripts/t630_gap_farm.py --judge-mini [--stamp "`date`"]       # writes docs/reports/T630_gap_mini.txt
    python -X utf8 scripts/t630_gap_farm.py --ours [--symbols GBPCAD]  # dispatch_configs to the farm (T-629 ours path), arms only
    python -X utf8 scripts/t630_gap_farm.py --score [--write] [--stamp "`date`"]  # docs/reports/T630_gap_arms.txt
    python -X utf8 scripts/t630_gap_farm.py --self-test
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t629_side_burden as B                      # noqa: E402 - window_leg, row, joint, verdict, TIE, MATERIAL
import t629_farm as F                             # noqa: E402 - the T-629 controls, names, card_to_doc, noop_patch
import t623_lotform as L                          # noqa: E402 - read_doc, write_json, write_text, rel

TASK = "T-630"
PROV = "ПРОИСХОЖДЕНИЕ"
BORDER = "ГРАНИЦА КОРПУСА"
LEGS = B.LIVE
HIST = ("early", "mid")
ERAS = ("early", "mid", "ours")
SUB = "t630"
ROUTE = "adaptive"
BASE_ARMS = (("nogap", {"gap_control": "no_gap"}), ("inclot", {"gap_control": "inc_lot"}), ("ms6", {"gap_max_stop_orders": 6}))
ARM_ORDER = ("nogap", "inclot", "ms6", "gmin")
MINI = ("GBPCAD", "mid")
OURS_STUDY = "t630_gap"
HALF_EPS = 0.005                                   # a half 'moved' when it changed by more than 0.5 percent of the base
NAMED = {"NZDCHF": ("2015-01-15",), "GBPCAD": ("2016-10-07",), "USDJPY": ("2019-01-03",), "AUDCAD": ("2019-01-03",)}   # P1/P3 dates
EVENTS = {"2015-05-08": "UK general election exit poll (2015-05-07 22:00 London)", "2022-12-20": "BoJ widens the YCC band", "2025-04-09": "US tariff pause", "2025-04-10": "US tariff pause (day after)",
          "2016-06-27": "Brexit vote, the Monday after", "2016-02-22": "Johnson backs Leave: the GBP weekend gap", "2020-03-08": "COVID oil-price-war weekend", "2011-08-08": "US downgrade sell-off", "2011-09-06": "SNB EUR/CHF floor", "2015-01-15": "SNB floor removal", "2016-06-24": "Brexit referendum",
          "2016-10-07": "GBP flash crash", "2016-11-09": "US election night", "2019-01-03": "JPY flash crash", "2019-12-13": "UK election exit poll",
          "2020-03-09": "COVID crash week", "2020-03-16": "COVID crash week", "2020-03-19": "COVID crash week", "2022-09-23": "UK mini-budget",
          "2022-09-26": "GBP mini-budget crash", "2024-08-05": "yen carry unwind", "2013-04-04": "BoJ QQE", "2014-10-31": "BoJ QQE expansion",
          "2010-05-06": "flash crash"}

LOG_DIR = os.path.join(ROOT, "logs", "t630")
PLAN_PATH = os.path.join(LOG_DIR, "plan_farm.json")
MINI_PLAN = os.path.join(LOG_DIR, "plan_mini.json")
MANIFEST_DIR = os.path.join(LOG_DIR, "manifests")
MINI_REPORT = os.path.join(ROOT, "docs", "reports", "T630_gap_mini.txt")
REPORT = os.path.join(ROOT, "docs", "reports", "T630_gap_arms.txt")
REPORT_JSON = os.path.join(ROOT, "docs", "reports", "T630_gap_arms.json")
MINI_FIRED = "SUMMARY: MINI FIRED"


def say(msg):
    print(msg, flush=True)


rel = L.rel


def _f(v, spec="%.0f", none="-"):
    return none if v is None or (isinstance(v, float) and v != v) else spec % v


# ============================================================================== the design

def gmin_of(cfg: dict):
    """The author's threshold: min(base step) - 2, applied when it is below the champion's gap_min_pips (10); else None (no arm)."""
    n = min(int(cfg["grid_step_base_pips_buy"]), int(cfg["grid_step_base_pips_sell"])) - 2
    cur = min(int(cfg.get("gap_min_pips_base_buy", 10)), int(cfg.get("gap_min_pips_base_sell", 10)))
    return n if 0 <= n < 10 and n < cur else None


def arms_of(cfg: dict) -> list:
    """[(arm name, patch)] for one leg: the three common arms and, where the author's rule lowers the threshold, gmin<N>."""
    out = [(a, dict(p)) for a, p in BASE_ARMS]
    n = gmin_of(cfg)
    if n is not None:
        out.append(("gmin%d" % n, {"gap_min_pips_base_buy": n, "gap_min_pips_base_sell": n}))
    return out


def kind_of(arm: str) -> str:
    return "gmin" if arm.startswith("gmin") else arm


def build_plan(cfg_of=None, champ_of=F.champion_name, legs=LEGS) -> list:
    import t613_stage1 as S1
    import t514_lever_tournament as K
    cfg_of = cfg_of or K.champion_card_config
    rows = []
    for sym in legs:
        cfg, champ = cfg_of(sym), champ_of(sym)
        for era in HIST:
            for arm, patch in arms_of(cfg):
                rows.append(S1.row(sym, era, arm, patch, False, SUB, "gap", lever=kind_of(arm), route=ROUTE, stage=1, champion=champ, fields=sorted(patch)))
    return rows


def mini_rows(cfg_of=None, champ_of=F.champion_name) -> list:
    """The judged mini-run: GBPCAD mid, the control RE-RUN (noop patch, sub t630) and the nogap arm - two farm jobs, two workers."""
    import t613_stage1 as S1
    import t514_lever_tournament as K
    cfg_of = cfg_of or K.champion_card_config
    sym, era = MINI
    cfg, champ = cfg_of(sym), champ_of(sym)
    np_ = F.noop_patch(cfg)
    return [S1.row(sym, era, "noop", np_, False, SUB, "gap", lever="noop", route=ROUTE, stage=1, champion=champ, fields=sorted(np_)),
            S1.row(sym, era, "nogap", dict(BASE_ARMS[0][1]), False, SUB, "gap", lever="nogap", route=ROUTE, stage=1, champion=champ, fields=["gap_control"])]


def manifest_of(sym: str, cfg: dict, arm: str, patch: dict, ours: bool = False, pad: float = 0.0) -> dict:
    """base = the champion (+ the book pad on our tape), arm = base + the gap patch: ONLY the gap fields may differ (all class fields compared)."""
    import experiment_manifest as EM
    import t614_farm_hist as T14
    base = dict(cfg, symbol=sym)
    if ours and pad > 0.0:
        base["spread_pad_pips"] = pad
    armcfg = dict(base, **patch)
    recipe = ({"route": "dispatch_configs (T-274 run_off path), robo realmoney flags", "deposit": F.OURS_DEPOSIT, "date_from": F.OURS_FROM, "date_to": F.OURS_TO,
               "spread_pad_pips": pad, "control": "the T-629 paid control card %s" % rel(F.ours_card_path(sym, "control") or "MISSING")} if ours else
              {"route": ROUTE, "sub": SUB, "driver": "run_fixed_pass via t614_farm_worker.run_job", "deposit": T14.HIST_DEPOSIT, "windows": dict(T14.ERAS),
               "control": "the T-629 noop farm documents logs/t614_farm_pool/t629/%s_noop_<window>.farm.json.gz" % sym})
    return EM.build(base, armcfg, sorted(patch), task=TASK, legs=list(LEGS),
                    legs_measure="the 7 live legs of the T215 registry (the operator's live set) - fixed before the experiment, not chosen by any metric", recipe=recipe)


def lint_plan(rows: list, cfg_of=None, champ_of=F.champion_name, problems=None, make_jobs=None, files_of=None, manifest=None, written=None, manifests=None,
              check_tapes=None) -> dict:
    import t514_lever_tournament as K
    import t614_farm_hist as T14
    import t614_farm_worker as W
    cfg_of = cfg_of or K.champion_card_config
    problems = problems or K.config_problems
    make_jobs = make_jobs or T14.plan_jobs
    files_of = files_of or T14.job_files
    written = written or T14.already_written
    check_tapes = check_tapes or T14.check_tapes_on_farm
    bad, cfgs = [], {}
    for i, r in enumerate(rows):
        miss = [k for k in ("sym", "era", "arm", "config_patch", "static", "sub", "route", "champion") if k not in r]
        if miss:
            bad.append("row %d lacks %s" % (i, ",".join(miss)))
            continue
        if r["sym"] not in LEGS or r["era"] not in HIST or r["sub"] != SUB or r["static"] or r["route"] != ROUTE:
            bad.append("row %d (%s %s %s): outside the design" % (i, r["sym"], r["era"], r["arm"]))
            continue
        cfg = cfgs.setdefault(r["sym"], cfg_of(r["sym"]))
        want = dict(arms_of(cfg)).get(r["arm"]) if r["arm"] != "noop" else F.noop_patch(cfg)
        if want is None or W.canon(r["config_patch"]) != W.canon(want):
            bad.append("%s %s %s: the patch %s is not the design's %s" % (r["sym"], r["era"], r["arm"], r["config_patch"], want))
        if r["champion"] != champ_of(r["sym"]):
            bad.append("%s: the champion of today is %s, the plan was built around %s" % (r["sym"], champ_of(r["sym"]), r["champion"]))
        for p in problems(r["sym"], dict(cfg, **r["config_patch"])):
            bad.append("%s %s %s: validate(): %s" % (r["sym"], r["era"], r["arm"], str(p)[:160]))
    for key, man in sorted((manifests or {}).items()):
        if man.get("verdict") != "ПРИНЯТ":
            bad.append("manifest %s: %s" % (key, "; ".join(man.get("blocking") or man.get("reasons") or ["refused"])[:200]))
    jobs = make_jobs(rows) if not bad else []
    keys = [j["key"] for j in jobs]
    dup = sorted({k for k in keys if keys.count(k) > 1})
    if dup:
        bad.append("%d duplicate job keys, first: %s" % (len(dup), dup[0]))
    if jobs:
        man = manifest if manifest is not None else T14.load_manifest()
        cells = {}
        for j in jobs:
            cells.setdefault((j["sym"], j["d0"], j["d1"]), j)
        for cell, j in sorted(cells.items()):
            try:
                miss = check_tapes([files_of(j)], man)
            except Exception as e:                                   # noqa: BLE001 - a lint reports, it does not die
                bad.append("%s %s..%s: the tape files cannot be resolved: %s" % (cell[0], cell[1], cell[2], str(e)[:120]))
                continue
            if miss:
                bad.append("%s %s..%s: tape files not verified on the farm: %s" % (cell[0], cell[1], cell[2], ", ".join(miss[:3])))
    to_run = sum(1 for j in jobs if not written(j)) if jobs else 0
    return {"n": len(rows), "problems": bad, "to_run": to_run, "keys": keys, "jobs": jobs}


def all_manifests(cfg_of=None) -> dict:
    import t514_lever_tournament as K
    import t274_side_doctor as SD
    cfg_of = cfg_of or K.champion_card_config
    out = {}
    for sym in LEGS:
        cfg = cfg_of(sym)
        pad = SD.pad_of(sym, "robo")
        for arm, patch in arms_of(cfg):
            out["%s_%s_hist" % (sym, arm)] = manifest_of(sym, cfg, arm, patch)
            out["%s_%s_ours" % (sym, arm)] = manifest_of(sym, cfg, arm, patch, ours=True, pad=pad)
    return out


def manifest_lines(mans: dict) -> list:
    import experiment_manifest as EM
    out = []
    for key in sorted(mans):
        m = mans[key]
        d = "; ".join("%s %s -> %s" % (n, a, b) for n, (a, b) in sorted(m["diff"].items()))
        out.append("  %-20s %s  %d class fields compared, %d differ: %s%s  core %s" % (
            key, m["verdict"], m["n_fields"], len(m["diff"]), d or "none", ("  OUTSIDE THE CLASS: %s" % sorted(m["outside"])) if m["outside"] else "",
            str(m["recipe"].get("core_sha256", ""))[:8]))
    one = sorted(mans)[0] if mans else None
    if one:
        out += ["", "  the full scripts/experiment_manifest.py render of one of them (%s; every one is written to %s/<key>.txt):" % (one, rel(MANIFEST_DIR))]
        out += ["    " + x for x in EM.render(mans[one]).rstrip().splitlines()]
    return out


def cmd_plan(write: bool, out=say) -> int:
    rows = build_plan()
    mans = all_manifests()
    out("[T-630] plan: %d history jobs (sub %s, route %s) + the mini (2 jobs)" % (len(rows), SUB, ROUTE))
    for line in manifest_lines(mans):
        out(line)
    rep = lint_plan(rows, manifests=mans)
    rep_m = lint_plan(mini_rows())
    for p in rep["problems"] + rep_m["problems"]:
        out("  PROBLEM: " + p)
    out("[T-630] lint: %d problems; %d of %d plan jobs to run; mini %d of %d to run" % (len(rep["problems"]) + len(rep_m["problems"]), rep["to_run"], rep["n"], rep_m["to_run"], rep_m["n"]))
    if write and not rep["problems"] and not rep_m["problems"]:
        import experiment_manifest as EM
        L.write_json(rows, PLAN_PATH)
        L.write_json(mini_rows(), MINI_PLAN)
        os.makedirs(MANIFEST_DIR, exist_ok=True)
        for key, m in mans.items():
            L.write_json(m, os.path.join(MANIFEST_DIR, key + ".json"))
            L.write_text(EM.render(m), os.path.join(MANIFEST_DIR, key + ".txt"))
        out("[T-630] written %s, %s and %d manifests under %s" % (rel(PLAN_PATH), rel(MINI_PLAN), len(mans), rel(MANIFEST_DIR)))
    return 0 if not (rep["problems"] or rep_m["problems"]) else 2


def cmd_submit(which: str, max_workers: int, out=say) -> int:
    """check-code, lint, then t614 run_jobs WITHOUT waiting (the scheduler on the farm admits by memory). The full plan refuses until the mini says FIRED."""
    import t614_farm_hist as T14
    path = MINI_PLAN if which == "mini" else PLAN_PATH
    if not os.path.exists(path):
        out("[T-630] REFUSED: no plan file %s (run --plan --write)" % rel(path))
        return 2
    if which == "full":
        ok, why = F.guard_of(MINI_REPORT, MINI_FIRED)
        if not ok:
            out("[T-630] REFUSED: " + why)
            return 2
    if T14.cmd_check_code(out=out) != 0:
        out("[T-630] REFUSED: --check-code")
        return 2
    with io.open(path, encoding="utf-8") as f:
        rows = json.load(f)
    rep = lint_plan(rows)
    if rep["problems"]:
        out("[T-630] REFUSED: lint: %s" % rep["problems"][0])
        return 2
    mw = max(1, min(6, int(max_workers)))
    out("[T-630] submit %s: %d jobs, %d to run, max workers %d" % (which, rep["n"], rep["to_run"], mw))
    return T14.run_jobs(rep["jobs"], mw, False, out=out)


def plan_keys() -> list:
    """The job keys of this task's plans only. collect() with keys=None rebuilds EVERY document whose raw pickle is local (found 03.11: 147 documents
    of par / pool / s19 rewritten from their own pickles by the first collect of the mini, same builder since 19.10) - so the keys are always passed."""
    import t614_farm_hist as T14
    keys = []
    for p in (MINI_PLAN, PLAN_PATH):
        if os.path.exists(p):
            with io.open(p, encoding="utf-8") as f:
                keys += [j["key"] for j in T14.plan_jobs(json.load(f))]
    return sorted(set(keys))


def cmd_collect(out=say) -> int:
    import t614_farm_hist as T14
    farm = T14.SshFarm()
    probs = {}
    keys = plan_keys()
    got = T14.collect(farm, keys=keys, out=out, problems=probs)
    out("[T-630] collected %d documents; problems %s" % (len(got), probs or "none"))
    return 0 if not probs else 1


# ============================================================================== documents

def hist_window(era: str) -> tuple:
    import t614_farm_hist as T14
    return T14.era_window(era)


def hist_arm_path(sym: str, era: str, arm: str) -> str:
    import t614_farm_hist as T14
    d0, d1 = hist_window(era)
    return T14.farm_doc_path(SUB, sym, arm, d0, d1)


def ours_catalog(sym: str) -> str:
    return os.path.join(ROOT, "run_catalog", "T630_GAP_%s" % sym.upper())


def ours_arm_path(sym: str, arm: str):
    import glob
    import t274_side_doctor as SD
    want = F.ours_name(sym, arm, SD.pad_of(sym, "robo"), SD.champion_id(sym, "robo"))
    for p in sorted(glob.glob(os.path.join(ours_catalog(sym), want + ".json*"))):
        return p
    return None


def control_doc(sym: str, era: str):
    if era == "ours":
        p = F.ours_card_path(sym, "control")
        return (F.card_to_doc(p) if p else None), p
    p = F.arm_doc_path(sym, era, "noop")
    return (L.read_doc(p) if os.path.exists(p) else None), p


def arm_doc(sym: str, era: str, arm: str):
    if era == "ours":
        p = ours_arm_path(sym, arm)
        return (F.card_to_doc(p) if p else None), p
    p = hist_arm_path(sym, era, arm)
    return (L.read_doc(p) if os.path.exists(p) else None), p


def era_years(era: str) -> tuple:
    d0, d1 = (F.OURS_FROM, F.OURS_TO) if era == "ours" else hist_window(era)
    return d0, d1, (B._ep(d1) - B._ep(d0)) / B.YEAR


# ============================================================================== identity, divergence, the event

def cyc_key(c: dict) -> tuple:
    return (str(c.get("open_time"))[:19], int(c.get("direction") or 0), str(c.get("close_time"))[:19] if c.get("close_time") else "", int(c.get("levels") or 0),
            round(float(c.get("profit") or 0.0), 2), bool(c.get("closed")))


def identity(ctrl: dict, arm: dict, d0: str, d1: str, yrs: float) -> dict:
    """bit = cycles_raw and the per-side curves are the same canonical JSON; cent = income, piggy floor and trades within half a cent / equal and
    every cycle equal to the cent; else DIFFERS with the number of differing cycles and the first one (by open time)."""
    import t614_farm_worker as W
    bit = W.canon(ctrl.get("cycles_raw")) == W.canon(arm.get("cycles_raw")) and W.canon(ctrl.get("sides")) == W.canon(arm.get("sides"))
    rb = B.row(B.window_leg(dict(ctrl, window=[d0, d1])), yrs)
    ra = B.row(B.window_leg(dict(arm, window=[d0, d1])), yrs)
    ca = sorted(cyc_key(c) for c in ctrl.get("cycles_raw") or [])
    cb = sorted(cyc_key(c) for c in arm.get("cycles_raw") or [])
    sa, sb = set(ca), set(cb)
    only_c, only_a = sorted(sa - sb), sorted(sb - sa)
    cent = (abs(rb["income"] - ra["income"]) < 0.005 and abs(rb["floor"] - ra["floor"]) < 0.005 and rb["trades"] == ra["trades"] and not only_c and not only_a)
    first = None
    if only_c or only_a:
        cand = [("base", c) for c in only_c[:1]] + [("arm", c) for c in only_a[:1]]
        first = min(cand, key=lambda t: t[1][0])
    return {"bit": bool(bit), "cent": bool(cent or bit), "base": rb, "arm": ra, "n_only_base": len(only_c), "n_only_arm": len(only_a),
            "first": first, "only_base": only_c[:3], "only_arm": only_a[:3]}


def census_cells(log=lambda *_a: None):
    """The stage-0 census (scripts/t630_gap_census.py build over logs/t630/res): {(sym, era): cell with its jump rows}."""
    import t630_gap_census as C
    R = C.build(os.path.join(LOG_DIR, "res"), log=log)
    return R


def tie_event(first, census_cell: dict | None, ctrl: dict, arm: dict | None = None) -> dict:
    """The jump behind the first divergence: the control basket of the same side alive at the divergence, and the census jumps (>= 10 pips) against
    that side inside its lifetime; the largest and the first such jump, the named market event of its date. No jump = not a gap reaction."""
    import t630_gap_census as C
    if first is None:
        return {}
    who, c = first
    o, dirn = c[0], c[1]
    side = "down" if dirn == 1 else "up"
    o_ep = B._ep(o)
    life = None
    same = [x for x in ctrl.get("cycles_raw") or [] if int(x.get("direction") or 0) == dirn and x.get("open_time")]
    exact = [x for x in same if str(x["open_time"])[:19] == o]          # the control's own basket opened at the divergence (a basket closing AT o is the previous one)
    for x in exact + same:
        a = B._ep(x["open_time"])
        b = B._ep(x["close_time"]) if x.get("close_time") else 10 ** 11
        if x in exact or a <= o_ep < b:
            life = (a, b, str(x["open_time"])[:19], int(x.get("levels") or 0))
            break
    win = life if life else (o_ep, o_ep + 3 * 86400, o, 0)
    end = win[1]
    for x in (arm or {}).get("cycles_raw") or []:                   # the two versions of the basket part at the latest when the first of them closes
        if int(x.get("direction") or 0) == dirn and str(x.get("open_time"))[:19] == win[2] and x.get("close_time"):
            end = min(end, B._ep(x["close_time"]))
    rows = [r for r in (census_cell or {}).get("rows") or [] if r["side"] == side and win[0] * 10 ** 9 <= r["t"] <= max(end, o_ep) * 10 ** 9]
    big = max(rows, key=lambda r: r["exec"]) if rows else None

    def name(r):
        if r is None:
            return None
        day = C.stamp(r["t"])[:10]
        ev = EVENTS.get(day)
        if ev is None:
            for k, v in EVENTS.items():
                if abs(B._ep(k) - B._ep(day)) <= 3 * 86400:
                    ev = v + " (+-3 days)"
                    break
        return {"when": C.stamp(r["t"]), "exec": r["exec"], "mid": r["mid"], "cls": r["cls"], "event": ev or ("weekend reopen" if r["cls"] == "weekend" else "no named event")}
    return {"who": who, "open": o, "dir": dirn, "levels": c[3], "basket": life, "until": end, "n_jumps": len(rows), "largest": name(big),
            "first_jump": name(min(rows, key=lambda r: r["t"])) if rows else None}


# ============================================================================== the mini

def judge_mini(ref: dict, m0: dict, m1: dict, cell: dict | None = None) -> dict:
    """GATES: the re-run control is bit-identical to the T-629 control (else the T-629 controls cannot be reused); the arm carries the patch;
    the gap path FIRED = the nogap arm differs from the control (a number that exists only if it did: differing cycles, the first one tied to a jump).
    If nogap equals the control to the cent the mini says NOT FIRED and the full plan is not run."""
    import t614_farm_hist as T14
    sym, era = MINI
    d0, d1, yrs = era_years(era)
    j = {"items": [], "fired": False, "reuse": False, "numbers": {}}

    def item(text, ok, gate=True):
        j["items"].append({"text": text, "ok": bool(ok), "gate": gate})
    if ref is None or m0 is None or m1 is None:
        item("documents: T-629 control %s, re-run %s, nogap %s" % (ref is not None, m0 is not None, m1 is not None), False)
        j["incomplete"] = True
        return j
    cmp = T14.compare_docs(ref, m0)
    j["reuse"] = bool(cmp["identical"])
    item("REUSE: the control re-run (sub t630) against the T-629 control: %s; whole-document digest %s / %s; cycles %d / %d" % (
        "BIT-IDENTICAL" if cmp["identical"] else "DIFFERENT", cmp["whole"]["local"], cmp["whole"]["farm"], len(ref.get("cycles_raw") or []), len(m0.get("cycles_raw") or [])), cmp["identical"])
    item("ARM: config_patch %s (want {'gap_control': 'no_gap'})" % m1.get("config_patch"), m1.get("config_patch") == {"gap_control": "no_gap"})
    idt = identity(m0, m1, d0, d1, yrs)
    j["numbers"]["identity"] = {k: v for k, v in idt.items() if k in ("bit", "cent", "base", "arm", "n_only_base", "n_only_arm")}
    j["fired"] = not idt["cent"]
    ev = tie_event(idt["first"], cell, m0, m1) if j["fired"] else {}
    j["numbers"]["event"] = ev
    b, a = idt["base"], idt["arm"]
    item("FIRED: nogap vs the control: %s; cycles only in the control %d, only in nogap %d; income %.2f -> %.2f, piggy floor %.2f -> %.2f, trades %d -> %d" % (
        "DIFFERS" if j["fired"] else "EQUAL TO THE CENT", idt["n_only_base"], idt["n_only_arm"], b["income"], a["income"], b["floor"], a["floor"], b["trades"], a["trades"]), j["fired"])
    if idt["first"]:
        o, dn = idt["first"][1][0], idt["first"][1][1]
        pair = []
        for nm, d in (("control", m0), ("nogap", m1)):
            pair += ["%s %s" % (nm, "; ".join("closed %s levels %s profit %.2f" % (str(c.get("close_time"))[:19], c.get("levels"), float(c.get("profit") or 0.0))
                                              for c in d.get("cycles_raw") or [] if str(c.get("open_time"))[:19] == o and int(c.get("direction") or 0) == dn) or "no such basket")]
        item("FIRST DIVERGENCE: the basket opened %s dir %+d: %s; census jumps against it in the control basket's life %d; largest %s; first %s" % (
            o, dn, " | ".join(pair), ev.get("n_jumps", 0), ev.get("largest"), ev.get("first_jump")), True, gate=False)
    for tag, day in (("2016-10-07 flash crash", "2016-10-0"), ("2019-12-13 exit poll", "2019-12-1")):
        cs = [c for c in m0.get("cycles_raw") or [] if c.get("close_time") and str(c["close_time"])[:9] == day]
        an = [c for c in m1.get("cycles_raw") or [] if c.get("close_time") and str(c["close_time"])[:9] == day]
        item("AROUND %s: control cycles closed %d (%s) | nogap %d (%s)" % (tag, len(cs), "; ".join("%s->%s %+d L%d %.2f" % (str(c["open_time"])[:16], str(c["close_time"])[:16], c["direction"], c.get("levels") or 0, c["profit"]) for c in cs[:3]),
                                                                       len(an), "; ".join("%s->%s %+d L%d %.2f" % (str(c["open_time"])[:16], str(c["close_time"])[:16], c["direction"], c.get("levels") or 0, c["profit"]) for c in an[:3])), True, gate=False)
    return j


def render_mini(j: dict, stamp: str) -> str:
    sym, era = MINI
    Lr = ["T-630: THE JUDGED MINI-RUN OF STAGE 1 (farm, 2 workers: %s %s, the control re-run and the nogap arm)" % (sym, era),
          "%s: written %s by `python -X utf8 scripts/t630_gap_farm.py --judge-mini` from logs/t614_farm_pool/%s/ against logs/t614_farm_pool/t629/ (tree c0842dd18b36)" % (PROV, stamp, SUB),
          "", "EXPECTATION (written before the run): the census names GBPCAD mid 2019-12-13 00:06 +355.1 pips against the 13-knee sell basket of 2019-10-10 and the",
          "2016-10-07 flash crash; if the gap path acts anywhere on this cell, nogap differs from the control and the first divergence sits on a census jump.", "",
          "VERDICT BY NUMBER ([gate] decides; [meas] is printed only):"]
    Lr += ["  [%s] [%s] %s" % ("ok" if it["ok"] else ("FAIL" if it["gate"] else "miss"), "gate" if it["gate"] else "meas", it["text"]) for it in j["items"]]
    if j.get("incomplete"):
        return "\n".join(Lr + ["", "SUMMARY: MINI INCOMPLETE - a document is missing; nothing is judged"]) + "\n"
    Lr += ["", (MINI_FIRED if j["fired"] else "SUMMARY: MINI NOT FIRED - nogap equals the control to the cent; the full plan is NOT run (that is the finding)") +
           ("; the T-629 controls %s" % ("REUSABLE (bit-identical re-run)" if j["reuse"] else "NOT REUSABLE - re-run the controls beside the arms")), "",
           "CAVEATS: DEBT T-646: the gap path fills at the first tick past the level; mid-session hole + jump unverified against MT5.",
           "  %s: one cell proves the path fires, not how often; the frequency is the identity column of the full report." % BORDER]
    return "\n".join(Lr) + "\n"


def cmd_judge_mini(stamp: str = "", out=say) -> int:
    sym, era = MINI
    ref, _ = control_doc(sym, era)
    m0p, m1p = hist_arm_path(sym, era, "noop"), hist_arm_path(sym, era, "nogap")
    m0 = L.read_doc(m0p) if os.path.exists(m0p) else None
    m1 = L.read_doc(m1p) if os.path.exists(m1p) else None
    R = census_cells()
    j = judge_mini(ref, m0, m1, R["cells"].get((sym, era)))
    text = render_mini(j, stamp or time.strftime("%d.%m.%Y %H:%M (local clock)"))
    L.write_text(text, MINI_REPORT)
    L.write_json({"fired": j["fired"], "reuse": j["reuse"], "items": j["items"], "numbers": j["numbers"]}, os.path.join(LOG_DIR, "mini_state.json"))
    out(text)
    return 0 if j["fired"] else 1


# ============================================================================== our tape

def ours_jobs(sym: str) -> tuple:
    import t514_lever_tournament as K
    jobs, pad, champ = F.ours_configs(sym)
    ctrl = jobs[F.ours_name(sym, "control", pad, champ)]
    out = {}
    for arm, patch in arms_of(K.champion_card_config(sym)):
        out[F.ours_name(sym, arm, pad, champ)] = dict(ctrl, **patch)
    return out, pad, champ, ctrl


def cmd_ours(symbols: list, out=say, dispatch=None) -> int:
    import t215_realmoney as rm
    import t274_side_doctor as SD
    rm.set_profile("robo")
    rc = 0
    for sym in symbols:
        jobs, pad, champ, _ctrl = ours_jobs(sym)
        out("[T-630] ours %s: pad %.2f, champion %s, %d arm configs -> %s" % (sym, pad, champ, len(jobs), rel(ours_catalog(sym))))
        if dispatch is None:
            from python_bridge.study import dispatch_configs
            dispatch = dispatch_configs
        res, fail = dispatch(OURS_STUDY, jobs, sym, F.OURS_FROM, F.OURS_TO, rm.flags_for("realmoney", F.OURS_DEPOSIT), ours_catalog(sym),
                             mem_per_worker_mb=SD.slot_mb(sym), remote_max_workers=16, local_per_worker_gb=3.0, job_timeout=21600,
                             allow_local_fallback=False, local_cap=0)
        if fail:
            out("[T-630] ours %s: %d failures: %s" % (sym, len(fail), str(fail)[:300]))
            rc = 1
            continue
        import t294_live_passport_run as T294
        for name, cfg in jobs.items():
            try:
                T294.stamp_config(ours_catalog(sym), name, cfg, sym)
            except Exception as exc:                                   # noqa: BLE001
                out("[T-630] the config was not stamped into %s (%s)" % (name, str(exc)[:80]))
        out("[T-630] ours %s: done (%d)" % (sym, len(res or {})))
    return rc


# ============================================================================== the score

def half_moved(b: dict, a: dict) -> str:
    def moved(x, y):
        return abs(y - x) > HALF_EPS * max(abs(x), 1.0)
    i, f = moved(b["income"], a["income"]), moved(b["floor"], a["floor"])
    return {(True, True): "both", (True, False): "income", (False, True): "floor", (False, False): "neither"}[(i, f)]


def collect_cells(arm_names: dict, R: dict | None, log=say) -> dict:
    """{(sym, era, arm): cell} with the identity, the rows, the event; plus the control legs for the portfolio."""
    out = {"cells": {}, "missing": [], "base_leg": {}, "arm_leg": {}, "years": {}, "patch_ok": {}}
    for sym in LEGS:
        for era in ERAS:
            d0, d1, yrs = era_years(era)
            out["years"][era] = yrs
            ctrl, cp = control_doc(sym, era)
            if ctrl is None:
                out["missing"].append((sym, era, "control"))
                continue
            out["base_leg"][(sym, era)] = B.window_leg(dict(ctrl, window=[d0, d1]))
            for arm, patch in arm_names[sym]:
                d, p = arm_doc(sym, era, arm)
                if d is None:
                    out["missing"].append((sym, era, arm))
                    continue
                if era == "ours":
                    diff = sorted(k for k in set(d.get("config") or {}) | set(ctrl.get("config") or {}) if (d.get("config") or {}).get(k) != (ctrl.get("config") or {}).get(k))
                    ok = diff == sorted(patch) and all((d.get("config") or {}).get(k) == v for k, v in patch.items()) and d.get("core") == ctrl.get("core") \
                        and abs(float(d.get("spread_pad_pips") or 0) - float(ctrl.get("spread_pad_pips") or 0)) < 1e-9
                else:
                    diff = sorted(k for k in set(d.get("config_patch") or {}) | set(patch) if (d.get("config_patch") or {}).get(k) != patch.get(k))
                    ok = not diff
                out["patch_ok"][(sym, era, arm)] = (ok, diff)
                idt = identity(ctrl, d, d0, d1, yrs)
                ev = tie_event(idt["first"], (R or {}).get("cells", {}).get((sym, era)), ctrl, d) if not idt["cent"] else {}
                out["arm_leg"][(sym, era, kind_of(arm))] = B.window_leg(dict(d, window=[d0, d1]))
                out["cells"][(sym, era, kind_of(arm))] = dict(idt, arm_name=arm, event=ev, census_cell=(R or {}).get("cells", {}).get((sym, era)), path=rel(p), control=rel(cp), verdict=B.verdict(idt["base"]["yearly"], idt["arm"]["yearly"]),
                                                             half=half_moved(idt["base"], idt["arm"]), window=(d0, d1), d0=d0, d1=d1, cycles_ctrl=ctrl.get("cycles_raw") or [],
                                                             cycles_arm=d.get("cycles_raw") or [])
                log("[T-630] %s %s %s: %s, income %.0f -> %.0f, floor %.0f -> %.0f" % (sym, era, arm, "BIT" if idt["bit"] else ("CENT" if idt["cent"] else "DIFFERS"),
                                                                                 idt["base"]["income"], idt["arm"]["income"], idt["base"]["floor"], idt["arm"]["floor"]))
    return out


def judge_words(cells: dict) -> dict:
    import leg_or_law as LL
    W = {}
    for era in ERAS:
        for k in ARM_ORDER:
            eff = {}
            for sym in LEGS:
                c = cells.get((sym, era, k))
                if c is None or c["base"]["yearly"] is None or c["arm"]["yearly"] is None:
                    continue
                eff[sym] = 0.0 if c["cent"] else c["arm"]["yearly"] - c["base"]["yearly"]
            if eff:
                W[(era, k)] = LL.judge(eff, material=B.MATERIAL, name="%s, %s" % (k, era))
    return W


def portfolio(C: dict) -> dict:
    P = {}
    for era in ERAS:
        syms = [s for s in LEGS if (s, era) in C["base_leg"]]
        if len(syms) < len(LEGS):
            continue
        yrs = C["years"][era]
        base = B.row(B.joint([C["base_leg"][(s, era)] for s in syms]), yrs)
        arms = {}
        for k in ARM_ORDER:
            have = [s for s in syms if (s, era, k) in C["arm_leg"]]
            if not have:
                continue
            arms[k] = (B.row(B.joint([C["arm_leg"][(s, era, k)] if s in have else C["base_leg"][(s, era)] for s in syms]), yrs), have)
        P[era] = {"base": base, "arms": arms}
    return P


def predictions(C: dict, W: dict) -> list:
    cells = C["cells"]

    def of(k):
        return [c for (s, e, kk), c in cells.items() if kk == k]
    out = []
    ng = of("nogap")
    eq = sum(1 for c in ng if c["cent"])
    out.append(("P2", "no_gap equals the base to the cent on >= 15 of 21 cells", "%d of %d" % (eq, len(ng)), (eq >= 15) if len(ng) == 21 else None))
    diff = [((s, e), c) for (s, e, k), c in cells.items() if k == "nogap" and not c["cent"]]
    on_named = 0
    floor_better = inc_better = 0
    for (s, e), c in diff:
        ev = c.get("event") or {}
        day = ((ev.get("largest") or {}).get("when") or "")[:10]
        life = (ev.get("basket") or (None, None))[:2]
        lo, hi = (life[0], ev.get("until") or life[1]) if life[0] is not None else (None, None)
        covered = lo is not None and any(lo <= B._ep(n) + 86400 and B._ep(n) <= hi for n in NAMED.get(s, ()))        # the first differing basket was alive on a P1 date
        if covered or any(day and abs(B._ep(day) - B._ep(n)) <= 3 * 86400 for n in NAMED.get(s, ())):
            on_named += 1
        floor_better += 1 if c["base"]["floor"] < c["arm"]["floor"] - 0.005 else 0
        inc_better += 1 if c["base"]["income"] > c["arm"]["income"] + 0.005 else 0
    hit3 = (on_named == len(diff) and floor_better > len(diff) / 2.0) if diff else None
    out.append(("P3", "where no_gap differs, the divergence sits on the P1 dates and op_stop beats no_gap on floor, not on income",
                "%d differing cells; the first differing basket alive on (or its largest jump within 3 days of) a P1 date %d; base floor lower %d; base income higher %d; first divergences: %s" % (
                    len(diff), on_named, floor_better, inc_better, ", ".join("%s %s %s" % (s_, e_, ((c_.get("event") or {}).get("open") or "")[:10]) for (s_, e_), c_ in sorted(diff))), hit3))
    il = of("inclot")
    d4 = [c for c in il if not c["cent"]]
    lose = sum(1 for c in d4 if c["arm"]["floor"] > c["base"]["floor"] + 0.005)
    out.append(("P4", "inc_lot differs on >= 10 of 21 and loses the floor on most of them (port intent, UNVERIFIED T-501)",
                "differs %d of %d; floor higher (lost) on %d of %d" % (len(d4), len(il), lose, len(d4)), (len(d4) >= 10 and lose > len(d4) / 2.0) if len(il) == 21 else None))
    m6 = of("ms6")
    e6 = sum(1 for c in m6 if c["cent"])
    out.append(("P5", "gap_max_stop_orders 6 equals the base to the cent on >= 18 of 21", "%d of %d" % (e6, len(m6)), (e6 >= 18) if len(m6) == 21 else None))
    gm = of("gmin")
    dg = [c for c in gm if not c["cent"]]
    big = [c for c in gm if c["base"]["floor"] > 0 and abs(c["arm"]["floor"] - c["base"]["floor"]) / c["base"]["floor"] > 0.05]
    out.append(("P6", "the author's threshold arm differs on all 6 cells and moves the floor by > 5 percent on >= 2",
                "differs %d of %d; floor moved > 5 percent on %d (%s)" % (len(dg), len(gm), len(big), ", ".join("%s %s %+.1f%%" % (c["arm_name"], k_[1], 100.0 * (c["arm"]["floor"] / c["base"]["floor"] - 1))
                                                                                                         for k_, c in cells.items() if k_[2] == "gmin" and c in big)),
                (len(dg) == 6 and len(big) >= 2) if len(gm) == 6 else None))
    words = sorted(set(w["verdict"] for w in W.values()))
    out.append(("P7", "the per-leg word is НИЧЕГО or СВОЙСТВО ПАРЫ for every arm", "words: %s" % "; ".join("%s %s %s" % (e, k, w["verdict"]) for (e, k), w in sorted(W.items())),
                all(w in ("НИЧЕГО", "СВОЙСТВО ПАРЫ") for w in words) if W else None))
    return out


def summary_lines(C: dict, W: dict) -> list:
    """Identity per arm and era, the paired verdicts of the differing cells, the per-leg words, and every MATERIAL cell (|d yearly| >= the
    leg_or_law material threshold or the floor moved > 5 percent) with the basket that decides it."""
    cells = C["cells"]
    out = []
    for k in ARM_ORDER:
        cs = {key: c for key, c in cells.items() if key[2] == k}
        if not cs:
            continue
        per = []
        for e in ERAS:
            ce = [c for key, c in cs.items() if key[1] == e]
            d = [c for c in ce if not c["cent"]]
            per.append("%s %d/%d equal, differing won %d tie %d lost %d" % (e, len(ce) - len(d), len(ce), sum(1 for c in d if c["verdict"] == "won"),
                                                                           sum(1 for c in d if c["verdict"] == "tie"), sum(1 for c in d if c["verdict"] == "lost")))
        words = "; ".join("%s %s" % (e, W[(e, k)]["verdict"]) for e in ERAS if (e, k) in W)
        out.append("%-6s identical to the base on %d of %d cells | %s | per-leg word: %s" % (k, sum(1 for c in cs.values() if c["cent"]), len(cs), "; ".join(per), words))
    mat = []
    for key, c in sorted(cells.items(), key=lambda kv: (ARM_ORDER.index(kv[0][2]), LEGS.index(kv[0][0]), ERAS.index(kv[0][1]))):
        if c["cent"] or c["base"]["yearly"] is None or c["arm"]["yearly"] is None:
            continue
        dy = c["arm"]["yearly"] - c["base"]["yearly"]
        dfl = (c["arm"]["floor"] / c["base"]["floor"] - 1.0) if c["base"]["floor"] > 0 else 0.0
        if abs(dy) >= B.MATERIAL or abs(dfl) > 0.05:
            mat.append("%s %s %s: yearly %.3f -> %.3f (%+.3f), income %.0f -> %.0f, floor %.0f -> %.0f (%+.1f%%), trades %d -> %d, %s; %s" % (
                key[0], key[1], c["arm_name"], c["base"]["yearly"], c["arm"]["yearly"], dy, c["base"]["income"], c["arm"]["income"], c["base"]["floor"], c["arm"]["floor"],
                100.0 * dfl, c["base"]["trades"], c["arm"]["trades"], c["verdict"], worst_pair(c)))
    out.append("MATERIAL CELLS (|d yearly| >= %.2f or the floor moved > 5 percent): %d of %d differing" % (B.MATERIAL, len(mat), sum(1 for c in cells.values() if not c["cent"])))
    out += ["  " + m for m in mat]
    return out


def first_pair(c: dict) -> str:
    """The basket opened at the first divergence, in the control and in the arm: levels, close, profit - the lever's LOCAL effect. After it the two runs
    are different paths, so the cell's totals are the lever's effect PLUS the path it chose."""
    if not c.get("first"):
        return "-"
    o, dn = c["first"][1][0], c["first"][1][1]
    out = []
    for nm, cyc in (("base", c.get("cycles_ctrl") or []), ("arm", c.get("cycles_arm") or [])):
        hit = [x for x in cyc if str(x.get("open_time"))[:19] == o and int(x.get("direction") or 0) == dn]
        out.append("%s %s" % (nm, "; ".join("L%s closed %s profit %.2f" % (x.get("levels"), str(x.get("close_time"))[:16] if x.get("close_time") else "OPEN", float(x.get("profit") or 0.0))
                                            for x in hit) or "no basket opened then"))
    return "opened %s dir %+d: %s" % (o, dn, " | ".join(out))


def worst_pair(c: dict) -> str:
    """The deepest basket of the control and of the arm inside the window (most negative profit; an open basket by its last profit)."""
    a, b = B._ep(c["d0"]), B._ep(c["d1"])
    out = []
    for nm, cyc in (("base", c.get("cycles_ctrl") or []), ("arm", c.get("cycles_arm") or [])):
        ins = [x for x in cyc if x.get("open_time") and B._ep(x["open_time"]) < b and (not x.get("close_time") or B._ep(x["close_time"]) >= a)]
        if not ins:
            out.append("%s none" % nm)
            continue
        w = min(ins, key=lambda x: float(x.get("profit") or 0.0))          # rank:ok - names the deepest basket of a run for the reader, selects nothing
        out.append("%s %s opened %s L%s %s profit %.2f" % (nm, "buy" if int(w.get("direction") or 0) == 1 else "sell", str(w["open_time"])[:16], w.get("levels"),
                                                         ("closed " + str(w["close_time"])[:10]) if w.get("closed") and w.get("close_time") else "OPEN at the end", float(w.get("profit") or 0.0)))
    ws = [x for x in (c.get("cycles_ctrl") or []) if x.get("open_time") and B._ep(x["open_time"]) < b and (not x.get("close_time") or B._ep(x["close_time"]) >= a)]
    if ws:
        w = min(ws, key=lambda x: float(x.get("profit") or 0.0))           # rank:ok - the same deepest basket, to look for its twin in the arm
        twin = [x for x in c.get("cycles_arm") or [] if str(x.get("open_time"))[:19] == str(w["open_time"])[:19] and x.get("direction") == w.get("direction")]
        out.append("the base's worst basket %s in the arm" % ("EXISTS (L%s, %s, profit %.2f)" % (
            twin[0].get("levels"), ("closed " + str(twin[0]["close_time"])[:16]) if twin[0].get("closed") and twin[0].get("close_time") else "OPEN at the end", float(twin[0].get("profit") or 0.0))
            if twin else "DOES NOT EXIST - the paths parted before it opened (a path effect, not the gap reaction on that basket)"))
        if twin and c.get("census_cell") is not None and abs(float(twin[0].get("profit") or 0.0) - float(w.get("profit") or 0.0)) > 0.005:
            ev = tie_event(("base", (str(w["open_time"])[:19], int(w.get("direction") or 0), "", int(w.get("levels") or 0), 0.0, False)), c["census_cell"],
                           {"cycles_raw": c.get("cycles_ctrl") or []}, {"cycles_raw": c.get("cycles_arm") or []})
            lg, fj = ev.get("largest"), ev.get("first_jump")
            out.append("jumps against it before the two versions part %d; first %s; largest %s" % (
                ev.get("n_jumps", 0), ("%s %.1f pips (mid %.1f, %s) - %s" % (fj["when"], fj["exec"], fj["mid"], fj["cls"], fj["event"])) if fj else "none",
                ("%s %.1f pips (mid %.1f, %s) - %s" % (lg["when"], lg["exec"], lg["mid"], lg["cls"], lg["event"])) if lg else "none"))
    return " | ".join(out)


def vt_rows(c_base: dict, c_arms: list, d1: str, cards=None) -> str:
    """scripts/verdict_table.py on the piggy numbers of one (leg, era): control + its differing arms."""
    import verdict_table as VT

    def m_of(row, cyc):
        return {"net_profit_liquidation": row["income"], "equity_max_drawdown": row["floor"], "trades": row["trades"], "cycles": row["trades"]}

    def cyc_of(raw, a, b):
        return [x for x in raw if x.get("open_time") and a <= B._ep(x["open_time"]) < b]
    first = c_arms[0]
    a, b = B._ep(first["d0"]), B._ep(first["d1"])
    rows = [("control", m_of(first["base"], None), cyc_of(first["cycles_ctrl"], a, b))]
    for c in c_arms:
        rows.append((c["arm_name"], m_of(c["arm"], None), cyc_of(c["cycles_arm"], a, b)))
    return VT.render(rows, date_to=d1, deposit=1.0e12, title="", cards=cards if cards is not None else [])


def render(C: dict, W: dict, P: dict, preds: list, mans: dict, mini_text: str, stamp: str, digest: str) -> str:
    o = io.StringIO()
    p = lambda *a: print(*a, file=o)                              # noqa: E731
    cells = C["cells"]
    p("%s: written %s (date by `date`) by `python -X utf8 scripts/t630_gap_farm.py --score --write`; code tree digest %s (t614 --check-code: local = farm = parity report);" % (PROV, stamp, digest))
    p("  history arms logs/t614_farm_pool/%s/ against the T-629 noop controls logs/t614_farm_pool/t629/ (adaptive, era window); our tape run_catalog/T630_GAP_<leg>/ against" % SUB)
    p("  run_catalog/T629_SIDEOFF_<leg>/<leg>_control_pad0p30_p<champ> (robo realmoney, deposit 90000, pad 0.30, 2022-06-01..2026-07-15, core 41c36b9f); money = liquidation")
    p("  income minus carried-in floating, PIGGY floor (t508_floor_levers._row_of); yearly = income per year / floor; tie band %.0f percent of the base yearly." % (B.TIE * 100))
    p("")
    p("T-630 STAGE 1: THE GAP-BLOCK ARMS ON THE SEVEN LIVE LEGS (base op_stop x3 at 10 pips; arms nogap, inclot, ms6, gmin = min(step) - 2 on EURCAD and NZDCHF)")
    p("EVERY NUMBER CARRIES DEBT T-646 (the gap path fills at the first tick past the level; a mid-session hole + jump is not verified against MT5);")
    p("EVERY inclot NUMBER IS THE PORT'S INTENT, UNVERIFIED (T-501: calc_lot.mqh:81 BUY always a gap; T-243 has no MT5 tester).")
    p("")
    p("SUMMARY BY NUMBER (everything below is the evidence for these lines):")
    for line in summary_lines(C, W):
        p("  " + line)
    p("")
    p("0. THE JUDGED MINI-RUN (docs/reports/T630_gap_mini.txt, copied):")
    for line in mini_text.rstrip().splitlines():
        p("   | " + line)
    p("")
    p("1. THE MANIFEST of every arm against its base (scripts/experiment_manifest.py build, all class fields, --lever = the gap fields, --task T-630):")
    for line in manifest_lines(mans):
        p(line)
    bad_patch = {k: v for k, v in C["patch_ok"].items() if not v[0]}
    p("  the documents themselves: config difference arm vs control = the patch only on %d of %d%s" % (len(C["patch_ok"]) - len(bad_patch), len(C["patch_ok"]),
                                                                                                       ("; NOT: " + "; ".join("%s %s %s %s" % (k + (v[1],)) for k, v in sorted(bad_patch.items()))) if bad_patch else ""))
    if C["missing"]:
        p("  MISSING (%d): %s" % (len(C["missing"]), ", ".join("%s %s %s" % m for m in C["missing"])))
    p("")
    p("2. THE IDENTITY COLUMN FIRST (BIT = cycles and per-side curves the same JSON; CENT = income, floor, trades and every cycle equal to the cent; DIFF = otherwise)")
    p("%-7s %-5s | %-6s %-6s %-6s %-6s" % ("leg", "era", "nogap", "inclot", "ms6", "gmin"))
    for sym in LEGS:
        for era in ERAS:
            p("%-7s %-5s | %s" % (sym, era, " ".join("%-6s" % ("-" if (sym, era, k) not in cells else ("BIT" if cells[(sym, era, k)]["bit"] else ("CENT" if cells[(sym, era, k)]["cent"] else "DIFF")))
                                                     for k in ARM_ORDER)))
    for k in ARM_ORDER:
        cs = [(key, c) for key, c in cells.items() if key[2] == k]
        if not cs:
            continue
        per = {e: (sum(1 for key, c in cs if key[1] == e and c["cent"]), sum(1 for key, c in cs if key[1] == e)) for e in ERAS}
        p("  %-6s equal to the base to the cent on %d of %d cells (%s)" % (k, sum(1 for _k, c in cs if c["cent"]), len(cs), ", ".join("%s %d/%d" % (e, a, b) for e, (a, b) in per.items())))
    p("")
    p("3. THE DIFFERING CELLS: paired verdict per leg and era (yearly income/floor against the base on the SAME window), decomposed, trades; the first divergence")
    p("   and the jump behind it (stage-0 census rows: jumps >= 10 pips against the side, inside the control basket's life, tape server clock)")
    p("%-7s %-5s %-6s | %9s %9s %8s | %9s %9s %8s | %6s %6s | %6s %6s | %-5s %-7s" % ("leg", "era", "arm", "inc base", "inc arm", "d inc", "flr base", "flr arm", "d flr", "yr b", "yr a",
                                                                                 "tr b", "tr a", "verd", "moved"))
    order = lambda kv: (LEGS.index(kv[0][0]), ERAS.index(kv[0][1]), ARM_ORDER.index(kv[0][2]))    # noqa: E731
    for key, c in sorted(cells.items(), key=order):
        if c["cent"]:
            continue
        b, a = c["base"], c["arm"]
        p("%-7s %-5s %-6s | %9.0f %9.0f %+8.0f | %9.0f %9.0f %+8.0f | %6s %6s | %6d %6d | %-5s %-7s" % (key[0], key[1], c["arm_name"], b["income"], a["income"], a["income"] - b["income"],
                                                                                              b["floor"], a["floor"], a["floor"] - b["floor"], _f(b["yearly"], "%.3f"), _f(a["yearly"], "%.3f"),
                                                                                              b["trades"], a["trades"], c["verdict"], c["half"]))
        ev = c.get("event") or {}
        lg = ev.get("largest")
        fp = first_pair(c)
        p("      the first differing basket itself (the local effect, before the paths part): %s" % fp)
        p("      the worst basket of each run (where the money of the cell is decided): %s" % worst_pair(c))
        p("      first divergence: %s cycle opened %s dir %+d levels %d (cycles only in base %d, only in arm %d); control basket %s; jumps against it %d; largest %s" % (
            ev.get("who"), ev.get("open"), ev.get("dir") or 0, ev.get("levels") or 0, c["n_only_base"], c["n_only_arm"],
            ("opened %s levels %d" % (ev["basket"][2], ev["basket"][3])) if ev.get("basket") else "none alive", ev.get("n_jumps", 0),
            ("%s %.1f pips (mid %.1f, %s) - %s" % (lg["when"], lg["exec"], lg["mid"], lg["cls"], lg["event"])) if lg else "NONE (not a jump: %s)" % (
                "the port's always-on lot rule, T-163" if key[2] == "inclot" else ("a jump under 10 pips, below the census threshold" if key[2] == "gmin" else "no census jump in the basket's life"))) +
            {"inclot": " [inclot is an always-on lot rule in the port (T-163): a jump in the basket's life is not proven to be the trigger]",
             "gmin": " [gmin triggers on jumps of %s..10 pips, below the census threshold: the census jump is not proven to be the trigger]" % c["arm_name"][4:]}.get(key[2], ""))
    nd = sum(1 for c in cells.values() if not c["cent"])
    p("  %d differing cells; verdicts: %s" % (nd, ", ".join("%s %d" % (w, sum(1 for c in cells.values() if not c["cent"] and c["verdict"] == w)) for w in ("won", "tie", "lost"))))
    p("")
    p("4. THE PER-LEG WORD (scripts/leg_or_law.judge, effect = arm yearly - base yearly per leg, identical cells = 0, material %.2f), per era - no pooled verdict:" % B.MATERIAL)
    for (era, k), w in sorted(W.items(), key=lambda kv: (ERAS.index(kv[0][0]), ARM_ORDER.index(kv[0][1]))):
        p("  %-5s %-6s %-40s signed %d (+%d), p %.3f, strongest %s %+.3f; effects %s" % (era, k, w["verdict"], w["n_signed"], w["pos"], w["p_sign"] if w["p_sign"] == w["p_sign"] else float("nan"),
                                                                                w["top_leg"], w["top_effect"], ", ".join("%s %+.3f" % (s, v) for s, v in sorted(w["effects"].items()) if abs(v) > 0)))
    p("")
    p("5. THE 7-LEG PORTFOLIO PER ERA (reference only - the verdict is the leg's): every leg that has the arm runs it, the others the base")
    for era in ERAS:
        if era not in P:
            continue
        b = P[era]["base"]
        p("  %-5s base   income %9.0f floor %9.0f yearly %6s trades %6d" % (era, b["income"], b["floor"], _f(b["yearly"], "%.3f"), b["trades"]))
        for k in ARM_ORDER:
            if k not in P[era]["arms"]:
                continue
            a, have = P[era]["arms"][k]
            p("  %-5s %-6s income %9.0f floor %9.0f yearly %6s trades %6d | d income %+8.0f d floor %+8.0f | %s (legs with the arm: %d)" % (
                era, k, a["income"], a["floor"], _f(a["yearly"], "%.3f"), a["trades"], a["income"] - b["income"], a["floor"] - b["floor"], B.verdict(b["yearly"], a["yearly"]), len(have)))
    p("")
    p("6. PREDICTIONS predict_1102 (the registry field is not edited here; P1 was scored at stage 0: MISS):")
    for pid, text, val, hit in preds:
        p("  %s %s: %s -> %s" % (pid, {True: "HIT", False: "MISS", None: "NOT SCORED"}[hit], text, val))
    p("")
    p("7. CAVEATS, each typed:")
    p("  DEBT T-646: the engine fills the gap path (take, market knee, pending rung) at the first tick past the level; verified for weekend gaps only, a mid-session data")
    p("    hole followed by a jump (2019-12-13 00:06 after a 7-minute hole, 2016-10-07, 2019-01-03) is unverified - every differing cell above rests on it.")
    p("    The one material nogap cell (GBPCAD mid) is decided on a WEEKEND gap (2016-02-22 00:00, 182.6 pips): T-646 verified the take past the level on weekend")
    p("    gaps, NOT the op_stop pending ladder placed after one - the money of that cell rests on the unverified half (DEBT T-646).")
    p("  DEBT T-501: inclot is the port's reading of calc_lot.mqh; the EA source has a defect (BUY always a gap) unverified against MT5 (T-243).")
    p("  DEBT T-646: our-tape cards run the dispatch_configs worker, history the run_fixed_pass route; the gmin arm is BIT-identical on both our-tape cells while it differs")
    p("    on 3 of 4 history cells - consistent with the 2..10-pip knee-skipping jumps being rarer on the dense Robo tape, NOT proven that the worker honours")
    p("    gap_min_pips_base_* (the cards carry the field; whether the engine path reads it is the core question T-646 owns).")
    p("  %s: a seven-year cell can be decided by ONE basket (GBPCAD mid: the 2016-02-19 buy basket, -66838 open to the end in the base, +367 in nogap):" % BORDER)
    p("    after the first divergence the two runs are different paths, so a cell's totals are the lever's effect plus the path it chose; the first differing basket")
    p("    and the worst basket of each run are printed under every differing cell for that reason.")
    p("  %s: three eras are three observations per leg; the seven legs share currencies and dates (GBPCAD and EURCAD share CAD days, NZDCHF and USDJPY flash days)." % BORDER)
    p("  %s: history counts of the census are inflated by one-quote spread blow-outs; a jump on one quote is still a jump the engine sees." % BORDER)
    p("")
    p("APPENDIX. scripts/verdict_table.py on the same piggy numbers, every (leg, era) with a differing arm (deposit column not used: 1e12; book: history Dukascopy with no card - the helper says so loudly -, ours the cards' own book;")
    p("  the helper has no tie band - its word is 'better under both extremes', the paired verdict with the 2 percent band is section 3):")
    for sym in LEGS:
        for era in ERAS:
            ds = [cells[(sym, era, k)] for k in ARM_ORDER if (sym, era, k) in cells and not cells[(sym, era, k)]["cent"]]
            if not ds:
                continue
            p("  --- %s %s" % (sym, era))
            cards = None
            if era == "ours":
                from python_bridge.catalog import cardfile
                cards = []
                for path in [ds[0]["control"]] + [c["path"] for c in ds]:
                    try:
                        cards.append(cardfile.read_json(os.path.join(ROOT, path)))
                    except (OSError, ValueError, EOFError):
                        pass
            for line in vt_rows(None, ds, ds[0]["d1"], cards=cards).rstrip().splitlines():
                p("    " + line)
    return o.getvalue()


def to_json(C: dict, W: dict, P: dict, preds: list) -> dict:
    cells = {"%s|%s|%s" % k: {kk: vv for kk, vv in c.items() if kk not in ("cycles_ctrl", "cycles_arm", "census_cell")} for k, c in C["cells"].items()}
    return {"cells": cells, "missing": C["missing"], "words": {"%s|%s" % k: {kk: vv for kk, vv in w.items()} for k, w in W.items()},
            "portfolio": {e: {"base": v["base"], "arms": {k: {"row": a[0], "legs": a[1]} for k, a in v["arms"].items()}} for e, v in P.items()},
            "predictions": [{"id": a, "text": b, "value": c, "hit": d} for a, b, c, d in preds]}


def cmd_score(write: bool, stamp: str = "", out=say) -> int:
    import t514_lever_tournament as K
    import t614_farm_hist as T14
    names = {s: arms_of(K.champion_card_config(s)) for s in LEGS}
    R = census_cells()
    C = collect_cells(names, R, log=out)
    W = judge_words(C["cells"])
    P = portfolio(C)
    preds = predictions(C, W)
    mans = all_manifests()
    mini = io.open(MINI_REPORT, encoding="utf-8").read() if os.path.exists(MINI_REPORT) else "(no mini report)"
    digest = T14.tree_digest(T14.local_code_hashes())[:12]
    text = render(C, W, P, preds, mans, mini, stamp or time.strftime("%d.%m.%Y %H:%M (local clock)"), digest)
    out(text)
    if write:
        L.write_text(text, REPORT)
        L.write_json(to_json(C, W, P, preds), REPORT_JSON)
        out("[T-630] written %s and %s" % (rel(REPORT), rel(REPORT_JSON)))
    return 0 if not C["missing"] else 1


# ============================================================================== self-test (no engine, no ssh, no process)

def _cyc(o, c, d, lv, pr, closed=True):
    return {"open_time": o, "close_time": c, "direction": d, "levels": lv, "profit": pr, "closed": closed}


def _doc(cycles, n=96, start="2020-01-01T00:00:00", fl=1.0):
    e0 = B._ep(start)
    ep = [e0 + 3600 * i for i in range(n)]
    sides = {s: {"hour_epoch": ep, "floating_close": [-(i % 9) * fl for i in range(n)], "floating_min": [-(i % 9) * fl for i in range(n)], "margin_close": [1.0] * n} for s in B.SIDES}
    import datetime as dt
    end = dt.datetime.utcfromtimestamp(ep[-1] + 3600).strftime("%Y-%m-%d")
    return {"symbol": "TEST", "window": [start[:10], end], "sides": sides, "cycles_raw": cycles, "config_patch": {}, "catalog": "CAT", "run_id": "deadbeef"}


def self_test() -> int:
    import subprocess
    n = [0]

    def check(cond, what):
        n[0] += 1
        if not cond:
            raise AssertionError("self-test %d: %s" % (n[0], what))
    real = (subprocess.run, subprocess.Popen)

    def _no_process(*a, **k):
        raise AssertionError("the self-test must start no process")
    subprocess.run = subprocess.Popen = _no_process
    try:
        # the design
        c_eurcad = {"grid_step_base_pips_buy": 4, "grid_step_base_pips_sell": 30, "gap_min_pips_base_buy": 10, "gap_min_pips_base_sell": 10}
        c_nzdchf = dict(c_eurcad, grid_step_base_pips_buy=8, grid_step_base_pips_sell=28)
        c_wide = dict(c_eurcad, grid_step_base_pips_buy=14, grid_step_base_pips_sell=41)
        check(gmin_of(c_eurcad) == 2 and gmin_of(c_nzdchf) == 6 and gmin_of(c_wide) is None, "the author's threshold: EURCAD 2, NZDCHF 6, AUDCAD none")
        check(gmin_of(dict(c_eurcad, grid_step_base_pips_buy=12)) is None, "min step 12 -> 10, not below 10: no arm")
        a = arms_of(c_eurcad)
        check([x[0] for x in a] == ["nogap", "inclot", "ms6", "gmin2"] and a[3][1] == {"gap_min_pips_base_buy": 2, "gap_min_pips_base_sell": 2}, "EURCAD arms %s" % a)
        check(len(arms_of(c_wide)) == 3 and arms_of(c_wide)[0][1] == {"gap_control": "no_gap"} and arms_of(c_wide)[1][1] == {"gap_control": "inc_lot"}
              and arms_of(c_wide)[2][1] == {"gap_max_stop_orders": 6}, "the three common arms carry exactly their field")
        cfgs = {s: (c_eurcad if s == "EURCAD" else c_nzdchf if s == "NZDCHF" else c_wide) for s in LEGS}
        rows = build_plan(cfg_of=lambda s: dict(cfgs[s], max_spread=50), champ_of=lambda s: "CAT/deadbeef")
        check(len(rows) == 46 and {r["era"] for r in rows} == set(HIST) and all(r["sub"] == SUB and not r["static"] and r["route"] == ROUTE for r in rows), "46 history rows (7 x 2 x 3 + 2 x 2)")
        check(sum(1 for r in rows if r["arm"].startswith("gmin")) == 4, "gmin rows only on EURCAD and NZDCHF")
        check(kind_of("gmin6") == "gmin" and kind_of("ms6") == "ms6", "kind")
        mr = mini_rows(cfg_of=lambda s: dict(cfgs[s], max_spread=50), champ_of=lambda s: "CAT/deadbeef")
        check([r["arm"] for r in mr] == ["noop", "nogap"] and mr[0]["config_patch"] == {"max_spread": 50} and mr[0]["sym"] == "GBPCAD" and mr[0]["era"] == "mid", "the mini: control re-run + nogap")
        # the lint (injected)
        fake_jobs = lambda rs: [{"key": "%s_%s_%s" % (r["sym"], r["era"], r["arm"]), "sym": r["sym"], "d0": "2010-05-20", "d1": "2014-12-01"} for r in rs]   # noqa: E731
        kw = dict(cfg_of=lambda s: dict(cfgs[s], max_spread=50), champ_of=lambda s: "CAT/deadbeef", problems=lambda s, c: [], make_jobs=fake_jobs, files_of=lambda j: [], manifest={},
                  written=lambda j: False, check_tapes=lambda f, m: [])
        rep = lint_plan(rows, **kw)
        check(rep["problems"] == [] and rep["to_run"] == 46, "clean lint %s" % rep["problems"][:2])
        bad = [dict(r, config_patch={"gap_control": "no_gap", "max_spread": 49}) if r["arm"] == "nogap" else r for r in rows]
        check(any("not the design" in p for p in lint_plan(bad, **kw)["problems"]), "a patch beyond the lever is caught")
        check(any("champion of today" in p for p in lint_plan(rows, **dict(kw, champ_of=lambda s: "CAT/other"))["problems"]), "a changed champion is caught")
        check(any("manifest" in p for p in lint_plan(rows, manifests={"x": {"verdict": "ОТКАЗ", "blocking": ["q"]}}, **kw)["problems"]), "a refused manifest blocks")
        check(any("validate" in p for p in lint_plan(rows, **dict(kw, problems=lambda s, c: ["bad"]))["problems"]), "validate() problems block")
        check(any("not verified" in p for p in lint_plan(rows, **dict(kw, check_tapes=lambda f, m: ["x.parquet"]))["problems"]), "an unverified tape blocks")
        check(lint_plan(mr, **kw)["problems"] == [], "the mini rows lint clean")
        # identity
        cyc = [_cyc("2020-01-01T02:00:00", "2020-01-01T05:00:00", 1, 2, 3.0), _cyc("2020-01-02T02:00:00", "2020-01-02T09:00:00", -1, 4, 5.5)]
        d_a = _doc([dict(c) for c in cyc])
        w0, w1 = d_a["window"]
        yrs = (B._ep(w1) - B._ep(w0)) / B.YEAR
        i0 = identity(d_a, _doc([dict(c) for c in cyc]), w0, w1, yrs)
        check(i0["bit"] and i0["cent"] and i0["first"] is None, "identical documents: BIT")
        cyc2 = [dict(cyc[0]), dict(cyc[1], levels=3, profit=4.0, close_time="2020-01-02T08:00:00")]
        i1 = identity(d_a, _doc(cyc2), w0, w1, yrs)
        check(not i1["bit"] and not i1["cent"] and i1["first"][1][0] == "2020-01-02T02:00:00" and i1["n_only_base"] == 1 and i1["n_only_arm"] == 1, "a differing basket: DIFF, first by open time %s" % (i1["first"],))
        cyc3 = [dict(cyc[0], profit=3.001), dict(cyc[1])]
        i2 = identity(d_a, _doc(cyc3), w0, w1, yrs)
        check(i2["cent"] and not i2["bit"], "a sub-cent difference is CENT, not BIT")
        check(half_moved({"income": 100.0, "floor": 50.0}, {"income": 110.0, "floor": 50.0}) == "income" and half_moved({"income": 100.0, "floor": 50.0}, {"income": 100.0, "floor": 60.0}) == "floor"
              and half_moved({"income": 100.0, "floor": 50.0}, {"income": 100.1, "floor": 50.1}) == "neither", "which half moved")
        # the event tie: a census jump against the buy side inside the control basket
        import t630_gap_census as CEN
        t_j = CEN.ns_of("2020-01-02") + 4 * 3600 * 10 ** 9
        cell = {"rows": [{"side": "up", "t": t_j, "exec": 55.0, "mid": 50.0, "cls": "intraday"}, {"side": "down", "t": t_j, "exec": 80.0, "mid": 70.0, "cls": "intraday"}]}
        ev = tie_event(i1["first"], cell, d_a)
        check(ev["n_jumps"] == 1 and ev["largest"]["exec"] == 55.0 and ev["dir"] == -1 and ev["basket"][3] == 4, "the jump against the SELL basket (up) is tied, the buy-side one is not: %s" % ev)
        cell2 = {"rows": [{"side": "up", "t": CEN.ns_of("2016-10-07") + 3600 * 10 ** 9, "exec": 300.0, "mid": 280.0, "cls": "intraday"}]}
        d_b = _doc([_cyc("2016-10-06T02:00:00", "2016-10-09T05:00:00", -1, 9, -50.0)], start="2016-10-06T00:00:00")
        ev2 = tie_event(("base", ("2016-10-06T02:00:00", -1, "x", 9, -50.0, True)), cell2, d_b)
        check(ev2["largest"]["event"] == "GBP flash crash", "a named event %s" % ev2)
        check(tie_event(None, cell, d_a) == {}, "no divergence, no event")
        d_c = _doc([_cyc("2020-01-01T02:00:00", "2020-01-02T02:00:00", -1, 2, 1.0), _cyc("2020-01-02T02:00:00", "2020-01-03T09:00:00", -1, 7, -9.0)])
        ev3 = tie_event(("base", ("2020-01-02T02:00:00", -1, "x", 7, -9.0, True)), cell, d_c)
        check(ev3["basket"][2] == "2020-01-02T02:00:00" and ev3["basket"][3] == 7, "the basket OPENED at the divergence is tied, not the one closing at it: %s" % (ev3["basket"],))
        # the mini judge
        import t614_farm_hist as T14
        ref = dict(_doc([dict(c) for c in cyc]), arm="noop", config_patch={"max_spread": 50})
        m0 = dict(_doc([dict(c) for c in cyc]), arm="noop", config_patch={"max_spread": 50})
        m1 = dict(_doc(cyc2), arm="nogap", config_patch={"gap_control": "no_gap"})
        global MINI
        old = MINI
        try:
            with L._patched(sys.modules[__name__], era_years=lambda e: (w0, w1, yrs)):
                j = judge_mini(ref, m0, m1, cell)
                check(j["fired"] and j["reuse"] and all(it["ok"] for it in j["items"] if it["gate"]), "a firing mini: %s" % [it["text"] for it in j["items"] if not it["ok"]])
                check(MINI_FIRED in render_mini(j, "x") and PROV in render_mini(j, "x") and "DEBT T-646" in render_mini(j, "x"), "the mini report shape")
                j2 = judge_mini(ref, m0, dict(m0, arm="nogap", config_patch={"gap_control": "no_gap"}), cell)
                check(not j2["fired"] and "MINI NOT FIRED" in render_mini(j2, "x"), "nogap equal to the control: NOT FIRED")
                j3 = judge_mini(ref, dict(m0, cycles_raw=cyc3), m1, cell)
                check(not j3["reuse"] and "NOT REUSABLE" in render_mini(j3, "x"), "a control re-run that is not bit-identical: the T-629 controls are not reused")
                check(not judge_mini(None, m0, m1)["fired"], "a missing document does not fire")
                txt_i = render_mini(judge_mini(ref, None, m1), "x")
                check("MINI INCOMPLETE" in txt_i and "NOT FIRED" not in txt_i and MINI_FIRED not in txt_i, "a missing document is INCOMPLETE, never 'not fired'")
        finally:
            MINI = old
        check(T14.compare_docs(ref, m0)["identical"], "compare_docs sanity")
        # the predictions on synthetic cells
        cells = {}
        base = {"income": 100.0, "floor": 50.0, "yearly": 0.5, "trades": 10}
        for s in LEGS:
            for e in ERAS:
                for k in ("nogap", "inclot", "ms6"):
                    eq = not (k == "inclot" or (k == "nogap" and s == "GBPCAD" and e == "mid"))
                    arm = dict(base) if eq else {"income": 90.0, "floor": 60.0, "yearly": 0.375, "trades": 11}
                    cells[(s, e, k)] = {"cent": eq, "base": base, "arm": arm, "arm_name": k, "event": {"largest": {"when": "2016-10-07 01:00:00"}} if not eq else {}}
                if s in ("EURCAD", "NZDCHF"):
                    cells[(s, e, "gmin")] = {"cent": False, "base": base, "arm": {"income": 100.0, "floor": 56.0, "yearly": 0.45, "trades": 12}, "arm_name": "gmin2", "event": {}}
        Wd = judge_words(cells)
        check(("mid", "nogap") in Wd and Wd[("mid", "nogap")]["n_legs"] == 7 and Wd[("mid", "nogap")]["n_signed"] == 1, "identical legs count as zero effects: %s" % Wd[("mid", "nogap")])
        pr = {x[0]: x for x in predictions({"cells": cells}, Wd)}
        check(pr["P2"][3] is True and pr["P2"][2] == "20 of 21", "P2 %s" % (pr["P2"],))
        check(pr["P3"][3] is True and "a P1 date 1;" in pr["P3"][2], "P3 %s" % (pr["P3"],))
        check(pr["P4"][3] is True and pr["P4"][2].startswith("differs 21 of 21; floor higher (lost) on 21"), "P4 %s" % (pr["P4"],))
        check(pr["P5"][3] is True and pr["P6"][3] is True and "on 6" in pr["P6"][2], "P5 / P6 %s %s" % (pr["P5"], pr["P6"]))
        check(pr["P7"][3] in (True, False), "P7 scored")
        # the verdict table helper renders a paired count
        c1 = dict(cells[("GBPCAD", "mid", "nogap")], d0=w0, d1=w1, cycles_ctrl=cyc, cycles_arm=cyc2)
        txt = vt_rows(None, [c1], w1)
        check("ПАРНЫЙ СЧЁТ" in txt and "nogap" in txt, "verdict_table renders")
        fp = first_pair(dict(i1, cycles_ctrl=cyc, cycles_arm=cyc2))
        check(worst_pair(dict(c1, d0=w0, d1=w1)).startswith("base buy opened 2020-01-01T02:00 L2 closed 2020-01-01 profit 3.00"), "the worst basket: %s" % worst_pair(dict(c1, d0=w0, d1=w1)))
        check("base L4 closed 2020-01-02T09:00 profit 5.50" in fp and "arm L3 closed 2020-01-02T08:00 profit 4.00" in fp, "the first differing basket in both runs: %s" % fp)
        check(_f(None) == "-" and _f(1.234, "%.2f") == "1.23", "helpers")
    finally:
        subprocess.run, subprocess.Popen = real
    print("[T-630] gap farm self-test: %d checks OK" % n[0])
    return 0


# ============================================================================== main

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="T-630 stage 1: the gap-block arms of the live legs on the farm")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--submit", choices=("mini", "full"))
    ap.add_argument("--max-workers", type=int, default=2)
    ap.add_argument("--collect", action="store_true")
    ap.add_argument("--judge-mini", action="store_true")
    ap.add_argument("--ours", action="store_true")
    ap.add_argument("--symbols", default=",".join(LEGS))
    ap.add_argument("--score", action="store_true")
    ap.add_argument("--stamp", default="")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.plan:
        return cmd_plan(a.write)
    if a.submit:
        return cmd_submit(a.submit, a.max_workers)
    if a.collect:
        return cmd_collect()
    if a.judge_mini:
        return cmd_judge_mini(a.stamp)
    if a.ours:
        return cmd_ours([s.strip().upper() for s in a.symbols.split(",") if s.strip()])
    if a.score:
        return cmd_score(a.write, a.stamp)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
