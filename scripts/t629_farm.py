# -*- coding: utf-8 -*-
# table:ok - the cell tables here compare a curve ESTIMATE with a real arm document (income, floor, trades, the switch check), which scripts/verdict_table.py (card metrics) cannot render; every verdict row prints the decomposition (income delta, floor delta) and the trades
# leg:ok - the per-leg question is asked: leg_or_law.judge per (era, removed side) on the real arms, beside the estimate's word
# rank:ok - nothing is ranked to be selected: the 42 arms are a fixed design (7 live legs x 2 sides x 3 eras), sorted only for display
"""T-629 FARM CHECK: the 42 REAL side-off arms of the seven live legs against the curve estimate of scripts/t629_side_burden.py.

WHY (docs/tasks.yaml T-629, predict_farm_1102; the operator's word in the chat 02.11 08:06: "if needed run on the farm - switching a side off changes
the balance curve on the history and re-runs may be needed"). scripts/t629_side_burden.py estimates a leg WITHOUT one side as the other side's hourly
curves and cycles alone (t508_floor_levers._leg(keep=...)): it assumes the two sides of the engine do not interact. Here the switch is thrown for real.

THE ARMS. nobuy = {"trade_buy": false}, nosell = {"trade_sell": false} - the master switch, as scripts/t274_side_doctor.py run_off throws it (a zero lot
would be another refusal, the broker's minimum volume). One field differs from the base, and the experiment manifest (scripts/experiment_manifest.py,
refuse mode) proves it for every leg before the plan is written.

  * history eras (28 arms + 14 noop controls: early 2010-05-20..2014-12-01, mid 2015-01-20..2022-05-01): the T-623 farm path (t485_reserve.run_history =
    the farm worker's run_fixed_pass call, t614_farm_worker.run_job), ADAPTIVE route (static False), the champion of the registry, the era window. The base
    t629 read is the view document (logs/t485_hist common or own runs: adaptive, config_patch {}, the same champion); --plan prints for every cell the base
    identity of that view against the older farm noop document of the cell (s1d / t619i), to the cent (02.11: 13 of 14 equal, AUDCAD mid income 3735.43
    against 3717.53). The noop control is RE-RUN beside the arms (the mini showed a re-run is not to be assumed equal), and the like-for-like estimate is
    built on it; the published estimate is printed beside.
  * our tape (14 arms + 7 PAID controls): the T-274 run_off path (python_bridge.study.dispatch_configs to the farm, robo realmoney flags, deposit 90000,
    the book's spread pad in the config, window 2022-06-01..2026-07-15 = the T215 card window). THE CONTROL t629 READS IS NOT THIS PROFILE: the T215
    robo control.json is the FREE tape (spread_pad_pips 0.0 where recorded) and its cards were run on older engine cores (2bb09ee4 / 009cb538, today
    41c36b9f). So the control is run too, the same way as the arms (champion + pad, no switch), and the estimate of our era is computed TWICE: on the
    t629 control (the published numbers) and on the paid control (the like-for-like test of "the sides do not interact").

THE MINI-RUN (--mini, local, 2 workers, through scripts/heavy_gate.py): GBPCAD mid nobuy on the short window 2015-01-20..2016-07-01 (it holds the buy
basket of 2016-02-19 that t629 names) and the control re-run on the same window. GATES: the control runs the champion with no patch, the arm carries the
patch, has no buy cycle and a zero buy curve and moves the floor. MEASURED (never gates): the control against the stored view inside the window, and the
comparison number twice - like for like (estimate on the control re-run) and as published (estimate on the stored view). The launcher refuses until docs/reports/T629_farm_mini.txt holds the PASS line. The ours path is judged ON THE FARM
by the chain: EURUSD first (--ours --symbols EURUSD), then --ours-check EURUSD writes docs/reports/T629_farm_ours_mini.txt, and the other six legs need
its PASS line.

    python -X utf8 scripts/t629_farm.py --plan [--write]            # rows, manifests, lint, base identity, tapes on the farm
    python -X utf8 scripts/t629_farm.py --mini [--stamp "date output"]
    python -X utf8 scripts/t629_farm.py --chain [--write]
    python -X utf8 scripts/t629_farm.py --launch [--era early|mid] [--dry] [--wait-hours H]
    python -X utf8 scripts/t629_farm.py --ours [--symbols EURUSD,...]
    python -X utf8 scripts/t629_farm.py --ours-check EURUSD
    python -X utf8 scripts/t629_farm.py --score [--write] [--stamp "date output"]
    python -X utf8 scripts/t629_farm.py --self-test
"""
from __future__ import annotations

import argparse
import io
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t629_side_burden as B                      # noqa: E402 - the estimate: window_leg, row, joint, verdict, transfer, floor_side
import t623_lotform as L                          # noqa: E402 - the farm campaign machinery (read_doc, write_json, mini_guard shape, _patched)

TASK = "T-629"
PROV = "ПРОИСХОЖДЕНИЕ"
BORDER = "ГРАНИЦА КОРПУСА"
LEGS = B.LIVE
HIST = ("early", "mid")
ERAS = B.ERAS
SIDES = B.SIDES
NAME = B.NAME
ARMS = {"nobuy": {"trade_buy": False}, "nosell": {"trade_sell": False}}
ARM_ORDER = ("nobuy", "nosell")
OFF = {"nobuy": "long", "nosell": "short"}                      # the side the arm switches off
ARM_OF = {v: k for k, v in OFF.items()}
KEEP = {"nobuy": ("short",), "nosell": ("long",)}               # the side the estimate keeps
SUB = "t629"
ROUTE = "adaptive"
MINI_SUB = "t629mini"
MINI = ("GBPCAD", "2015-01-20", "2016-07-01", "nobuy", "mid")
OURS_FROM, OURS_TO, OURS_DEPOSIT = "2022-06-01", "2026-07-15", 90000.0
OURS_STUDY = "t629_side_off"
BAND_HIST = (0.01, 50.0)        # F1: within 1 percent or 50 USD
BAND_OURS = 0.02                # F2: within 2 percent
NEVER_LOSE = (("EURCAD", "long"), ("EURUSD", "long"), ("USDJPY", "short"))   # F3: the three removals the estimate never saw lose

LOG_DIR = os.path.join(ROOT, "logs", "t629")
PLAN_PATH = os.path.join(LOG_DIR, "plan.json")
MANIFEST_DIR = os.path.join(LOG_DIR, "manifests")
CHAIN_PATH = os.path.join(ROOT, "logs", "chains", "T629_farm_plan.json")
MINI_REPORT = os.path.join(ROOT, "docs", "reports", "T629_farm_mini.txt")
OURS_MINI_REPORT = os.path.join(ROOT, "docs", "reports", "T629_farm_ours_mini.txt")
SCORE_REPORT = os.path.join(ROOT, "docs", "reports", "T629_farm_score.txt")
SCORE_JSON = os.path.join(ROOT, "docs", "reports", "T629_farm_score.json")
T629_JSON = os.path.join(ROOT, "docs", "reports", "T629_side_burden.json")
MINI_PASS = "SUMMARY: MINI PASS"
OURS_PASS = "SUMMARY: OURS MINI PASS"

MINI_PRED = (
    "M0 (control re-run, GBPCAD 2015-01-20..2016-07-01, no patch): inside the window its hourly floating per side and its closed cycles equal the stored view "
    "document logs/t485_hist/common/GBPCAD_2015-01-20_2022-05-01 (p=0.80: the core moved from the stored document's to 41c36b9f, the parity proof says it does not move the champion).",
    "M1 (nobuy, the same window): the document carries {trade_buy: false}, 0 buy cycles, a zero buy curve; sell cycles > 0 (p=0.95).",
    "M2 (the comparison): the real arm's liquidation income and piggy floor are within 1 percent or 50 USD of the estimate (the sell side of the stored document alone) (p=0.70).",
)


def say(msg):
    print(msg, flush=True)


rel = L.rel
write_json = L.write_json
write_text = L.write_text


def _f(v, spec="%.0f", none="-"):
    return none if v is None or (isinstance(v, float) and v != v) else spec % v


def pct(a, b):
    return (100.0 * (a - b) / abs(b)) if b else None


# ============================================================================== documents

def champion_name(sym: str) -> str:
    return L.champion_name(sym)


def arm_doc_path(sym: str, era: str, arm: str) -> str:
    import t614_farm_hist as T14
    d0, d1 = T14.era_window(era)
    return T14.farm_doc_path(SUB, sym, arm, d0, d1)


def noop_doc_path(sym: str, era: str) -> str:
    return L.ref_path(sym, era, ROUTE)


def ours_catalog(sym: str) -> str:
    return os.path.join(ROOT, "run_catalog", "T629_SIDEOFF_%s" % sym.upper())


def ours_name(sym: str, arm: str, pad: float, champ: str) -> str:
    """control / nobuy / nosell, the pad and the champion in the name (the T-274 lesson: a free and a paid card never share a name)."""
    return "%s_%s_pad%s_p%s" % (sym.lower(), arm, ("%.2f" % pad).replace(".", "p"), str(champ)[:8])


def card_to_doc(path: str) -> dict | None:
    import t508_floor_levers as F
    from python_bridge.catalog import cardfile
    try:
        c = cardfile.read_json(path)
    except (OSError, ValueError, EOFError):
        return None
    d = F._doc_of_card(c, path)
    if d is not None:
        d["config"] = c.get("config") or {}
        d["spread_pad_pips"] = (c.get("payload") or {}).get("spread_pad_pips")
        d["core"] = ((c.get("payload") or {}).get("provenance") or {}).get("core_sha256", "")[:8]
    return d


def ours_card_path(sym: str, arm: str) -> str | None:
    import glob
    import t274_side_doctor as SD
    pad = SD.pad_of(sym, "robo")
    want = ours_name(sym, arm, pad, SD.champion_id(sym, "robo"))
    for p in sorted(glob.glob(os.path.join(ours_catalog(sym), want + ".json*"))):
        return p
    return None


# ============================================================================== the history plan

def noop_patch(cfg: dict) -> dict:
    """The champion's noop patch (max_spread set to its own value: the patch path with no change of behaviour, t514.patch_for) - the CONTROL run beside
    the arms on today's code and the era's farm tape. Added after the mini of 02.11: a re-run on a SHORTER window is not the prefix of the stored long
    run (GBPCAD, first difference 2015-02-23, a close time - the tape of another merged window), so the base of the like-for-like estimate is re-run
    on the very window and tape of the arms instead of being assumed."""
    import t514_lever_tournament as K
    return K.patch_for("noop", cfg, None)


def build_plan(champ_of=champion_name, legs=LEGS, base_of=None) -> list:
    import t613_stage1 as S1
    import t514_lever_tournament as K
    base_of = base_of or K.champion_card_config
    rows = []
    for sym in legs:
        champ = champ_of(sym)
        np_ = noop_patch(base_of(sym))
        for era in HIST:
            rows.append(S1.row(sym, era, "noop", np_, False, SUB, "sideoff", lever="noop", route=ROUTE, stage=1, champion=champ, fields=sorted(np_)))
            for arm in ARM_ORDER:
                rows.append(S1.row(sym, era, arm, ARMS[arm], False, SUB, "sideoff", lever=arm, route=ROUTE, stage=1, champion=champ, fields=sorted(ARMS[arm])))
    return rows


def manifest_of(sym: str, cfg: dict, arm: str, ours: bool = False, pad: float = 0.0) -> dict:
    """base = the champion (+ the book pad on our tape), arm = base + the switch: ONLY the switch may differ."""
    import experiment_manifest as EM
    import t614_farm_hist as T14
    base = dict(cfg, symbol=sym)
    if ours and pad > 0.0:
        base["spread_pad_pips"] = pad
    armcfg = dict(base, **ARMS[arm])
    recipe = ({"route": "dispatch_configs (T-274 run_off path), robo realmoney flags", "deposit": OURS_DEPOSIT, "window": [OURS_FROM, OURS_TO], "pad": pad,
               "control": "the same config without the switch, run beside the arms"} if ours else
              {"route": ROUTE, "sub": SUB, "driver": "run_fixed_pass via t485_reserve.run_history / t614_farm_worker.run_job", "deposit": T14.HIST_DEPOSIT,
               "windows": dict(T14.ERAS), "baseline": "the t629 view document of the cell (logs/t485_hist), base identity against %s" % rel(noop_doc_path(sym, "mid"))})
    return EM.build(base, armcfg, sorted(ARMS[arm]), task=TASK, legs=list(LEGS),
                    legs_measure="the 7 live legs of the T215 registry (the operator's live set) - a list fixed before the campaign, not chosen by any metric", recipe=recipe)


def lint_plan(rows: list, base_of=None, champ_of=champion_name, problems=None, make_jobs=None, files_of=None, manifest=None, written=None, manifests=None) -> dict:
    import t514_lever_tournament as K
    import t614_farm_hist as T14
    import t614_farm_worker as W
    base_of = base_of or K.champion_card_config
    problems = problems or K.config_problems
    make_jobs = make_jobs or T14.plan_jobs
    files_of = files_of or T14.job_files
    written = written or T14.already_written
    bad, warn, cfgs, champs = [], [], {}, {}
    for i, r in enumerate(rows):
        miss = [k for k in ("sym", "era", "arm", "config_patch", "static", "sub", "route", "stage", "champion") if k not in r]
        if miss:
            bad.append("row %d lacks %s" % (i, ",".join(miss)))
            continue
        if r["sym"] not in LEGS or r["era"] not in HIST or (r["arm"] not in ARMS and r["arm"] != "noop") or r["sub"] != SUB or r["static"] or r["route"] != ROUTE:
            bad.append("row %d (%s %s %s): outside the design" % (i, r["sym"], r["era"], r["arm"]))
            continue
        cfg = cfgs.setdefault(r["sym"], base_of(r["sym"]))
        want = noop_patch(cfg) if r["arm"] == "noop" else ARMS[r["arm"]]
        if W.canon(r["config_patch"]) != W.canon(want):
            bad.append("%s %s %s: the patch is not %s" % (r["sym"], r["era"], r["arm"], "the noop of the champion" if r["arm"] == "noop" else "the switch %s" % ARMS[r["arm"]]))
        champ = champs.setdefault(r["sym"], champ_of(r["sym"]))
        if r["champion"] != champ:
            bad.append("%s: the champion of today is %s, the plan was built around %s" % (r["sym"], champ, r["champion"]))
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
                miss = T14.check_tapes_on_farm([files_of(j)], man)
            except Exception as e:                                   # noqa: BLE001 - a lint reports, it does not die
                bad.append("%s %s..%s: the tape files cannot be resolved: %s" % (cell[0], cell[1], cell[2], str(e)[:120]))
                continue
            if miss:
                bad.append("%s %s..%s: tape files not verified on the farm: %s" % (cell[0], cell[1], cell[2], ", ".join(miss[:3])))
    if not bad and len(rows) != len(LEGS) * len(HIST) * (len(ARMS) + 1):
        warn.append("%d rows, a complete plan has %d" % (len(rows), len(LEGS) * len(HIST) * (len(ARMS) + 1)))
    to_run = sum(1 for j in jobs if not written(j)) if jobs else 0
    return {"n": len(rows), "problems": bad, "warnings": warn, "to_run": to_run, "keys": keys, "jobs": jobs}


def base_identity(views: dict, reader=None) -> list:
    """Per history cell: the t629 view document (the estimate's base) against the farm noop document of the same cell, money of both sides and of each
    side alone, to the cent. A match proves the route, the champion and the window of the farm path are the base's - so a real arm differs by the switch."""
    reader = reader or L.read_doc
    out = []
    for sym in LEGS:
        for era in HIST:
            v = (views.get(sym) or {}).get(era)
            ref = reader(noop_doc_path(sym, era))
            if v is None or ref is None:
                out.append({"sym": sym, "era": era, "ok": False, "why": "no view" if v is None else "no farm noop document"})
                continue
            ref = dict(ref, window=list(v["window"]))
            a, b = B._ep(v["window"][0]), B._ep(v["window"][1])
            yrs = (b - a) / B.YEAR
            parts, ok = [], True
            for keep in (SIDES, ("long",), ("short",)):
                r1, r2 = B.row(B.window_leg(v, keep), yrs), B.row(B.window_leg(ref, keep), yrs)
                same = abs(r1["income"] - r2["income"]) < 0.01 and abs(r1["floor"] - r2["floor"]) < 0.01 and r1["trades"] == r2["trades"]
                ok = ok and same
                parts.append({"keep": "+".join(keep), "view": r1, "noop": r2, "same": same})
            out.append({"sym": sym, "era": era, "ok": ok, "parts": parts, "view_path": rel(v.get("_path", "")), "noop_path": rel(noop_doc_path(sym, era))})
    return out


def identity_lines(ids: list) -> list:
    L_ = ["BASE IDENTITY (the t629 view document vs the farm noop document of the cell, adaptive route; both sides / buy alone / sell alone; income, floor, trades):"]
    for c in ids:
        if not c.get("parts"):
            L_.append("  %-7s %-5s NOT CHECKED: %s" % (c["sym"], c["era"], c["why"]))
            continue
        L_.append("  %-7s %-5s %s  " % (c["sym"], c["era"], "SAME" if c["ok"] else "DIFFERS") + " | ".join(
            "%s %s/%s %s/%s %d/%d" % (p["keep"], _f(p["view"]["income"], "%.2f"), _f(p["noop"]["income"], "%.2f"), _f(p["view"]["floor"], "%.2f"),
                                     _f(p["noop"]["floor"], "%.2f"), p["view"]["trades"], p["noop"]["trades"]) for p in c["parts"]))
    n = sum(1 for c in ids if c["ok"])
    L_.append("  %d of %d cells identical" % (n, len(ids)))
    return L_


def cmd_plan(write: bool, out=say, identity: bool = True) -> int:
    import t514_lever_tournament as K
    import t274_side_doctor as SD
    rows = build_plan()
    out("[T-629] plan: %d history jobs (7 legs x 2 eras x (noop control + 2 arms)), sub %s, route %s" % (len(rows), SUB, ROUTE))
    manifests = {}
    for sym in LEGS:
        cfg = K.champion_card_config(sym)
        pad = SD.pad_of(sym, "robo")
        for arm in ARM_ORDER:
            manifests["%s_%s_hist" % (sym, arm)] = manifest_of(sym, cfg, arm)
            manifests["%s_%s_ours" % (sym, arm)] = manifest_of(sym, cfg, arm, ours=True, pad=pad)
    for key in sorted(manifests):
        m = manifests[key]
        out("  manifest %-22s %s diff %s%s" % (key, m["verdict"], sorted(m["diff"]), ("  blocking: " + "; ".join(m["blocking"])[:160]) if m["blocking"] else ""))
    rep = lint_plan(rows, manifests=manifests)
    for p in rep["problems"]:
        out("  PROBLEM: " + p)
    for w in rep["warnings"]:
        out("  warning: " + w)
    ids = []
    if identity:
        views = B.load(LEGS, log=lambda *_a: None)
        ids = base_identity(views)
        for line in identity_lines(ids):
            out(line)
    out("[T-629] lint: %d problems, %d warnings, %d of %d jobs to run" % (len(rep["problems"]), len(rep["warnings"]), rep["to_run"], rep["n"]))
    if write and not rep["problems"]:
        write_json(rows, PLAN_PATH)
        for key, m in manifests.items():
            write_json(m, os.path.join(MANIFEST_DIR, key + ".json"))
        if ids:
            write_json(ids, os.path.join(LOG_DIR, "base_identity.json"))
        out("[T-629] written %s and %d manifests under %s" % (rel(PLAN_PATH), len(manifests), rel(MANIFEST_DIR)))
    return 0 if not rep["problems"] else 2


# ============================================================================== the chain and the launch

def chain_plan(after: str = "T629_farm_prev") -> dict:
    py = ["python", "-u", "-X", "utf8", "scripts/t629_farm.py"]
    need = [rel(MINI_REPORT) + ":" + MINI_PASS]
    return {"job": after, "max_wait_h": 20, "then": [
        {"cmd": py + ["--launch", "--wait-hours", "4"], "heavy": False, "name": "T629 history: 14 noop controls + 28 arms (42 farm jobs, adaptive)", "needs": need},
        {"cmd": py + ["--ours", "--symbols", "EURUSD"], "heavy": False, "name": "T629 ours EURUSD (control + 2 arms on the farm: the judged first leg)", "needs": need},
        {"cmd": py + ["--ours-check", "EURUSD"], "heavy": False, "name": "T629 ours mini check (EURUSD)", "needs": need},
        {"cmd": py + ["--ours", "--symbols", ",".join(s for s in LEGS if s != "EURUSD")], "heavy": False, "name": "T629 ours other six legs (18 farm runs)",
         "needs": need + [rel(OURS_MINI_REPORT) + ":" + OURS_PASS]},
        {"cmd": py + ["--score", "--write"], "heavy": True, "name": "T629 score (local, curves only)", "needs": need},
    ]}


def cmd_chain(write: bool, after: str, out=say) -> int:
    plan = chain_plan(after)
    out("[T-629] chain %s (job %s, %d steps):" % (rel(CHAIN_PATH), plan["job"], len(plan["then"])))
    for s in plan["then"]:
        out("  %s: %s  needs %s" % (s["name"], " ".join(s["cmd"]), s["needs"]))
    if write:
        write_json(plan, CHAIN_PATH)
        out("[T-629] written %s" % rel(CHAIN_PATH))
    return 0


def guard_of(path: str, line: str, read_text=None) -> tuple:
    read_text = read_text or (lambda p: io.open(p, encoding="utf-8").read() if os.path.exists(p) else None)
    text = read_text(path)
    if text is None:
        return False, "%s does not exist" % rel(path)
    if line not in text:
        return False, "%s does not hold the line '%s'" % (rel(path), line)
    return True, "%s holds '%s'" % (rel(path), line)


def cmd_launch(era=None, dry: bool = False, wait_hours: float = 0.0, launcher=None, farm_factory=None, guard=None, wait_mem=None, out=say) -> int:
    import t613_stage1 as S1
    import t613_variants as V
    import t614_farm_hist as T14
    if not os.path.exists(PLAN_PATH):
        out("[T-629] REFUSED: no plan file %s (run --plan --write)" % rel(PLAN_PATH))
        return 2
    if not dry:
        ok, why = (guard or (lambda: guard_of(MINI_REPORT, MINI_PASS)))()
        if not ok:
            out("[T-629] REFUSED: " + why)
            return 2
    farm = (farm_factory or T14.SshFarm)()
    ok, gb = (wait_mem or V.wait_for_memory)(farm, V.MIN_AVAIL_GB, wait_hours * 3600.0, out=out)
    if not ok:
        out("[T-629] REFUSED: MemAvailable %s GB is under the %.0f GB the launch needs" % (_f(gb, "%.1f"), V.MIN_AVAIL_GB))
        return 3
    out("[T-629] MemAvailable %.1f GB: the launcher (t613_stage1.launch: --check-code, lint, fleet by memory)" % gb)
    return (launcher or S1.launch)(PLAN_PATH, 1, era, farm=farm, dry=dry, hooks={"lint": lambda rows: lint_plan(rows), "make_jobs": T14.plan_jobs})


# ============================================================================== our tape (the T-274 run_off path, with the paid control run beside)

def ours_configs(sym: str) -> tuple:
    """({name: cfg}, pad, champ): the champion's card config with the book pad (control), and the same with each switch (the arms)."""
    from python_bridge.catalog import cardfile
    import t215_realmoney as rm
    import t274_side_doctor as SD
    rm.set_profile("robo")
    cfg = dict(cardfile.read_json(cardfile.resolve(rm.champion_of(sym)["source"]))["config"])
    cfg.pop("symbol", None)
    pad = SD.pad_of(sym, "robo")
    if pad > 0.0:
        cfg["spread_pad_pips"] = pad
    champ = SD.champion_id(sym, "robo")
    jobs = {ours_name(sym, "control", pad, champ): dict(cfg)}
    for arm in ARM_ORDER:
        jobs[ours_name(sym, arm, pad, champ)] = dict(cfg, **ARMS[arm])
    return jobs, pad, champ


def cmd_ours(symbols: list, out=say, dispatch=None) -> int:
    import t215_realmoney as rm
    import t274_side_doctor as SD
    rm.set_profile("robo")
    rc = 0
    for sym in symbols:
        jobs, pad, champ = ours_configs(sym)
        out("[T-629] ours %s: pad %.2f pips, champion %s, %d configs -> %s" % (sym, pad, champ, len(jobs), rel(ours_catalog(sym))))
        if dispatch is None:
            from python_bridge.study import dispatch_configs
            dispatch = dispatch_configs
        res, fail = dispatch(OURS_STUDY, jobs, sym, OURS_FROM, OURS_TO, rm.flags_for("realmoney", OURS_DEPOSIT), ours_catalog(sym),
                             mem_per_worker_mb=SD.slot_mb(sym), remote_max_workers=16, local_per_worker_gb=3.0, job_timeout=21600,
                             allow_local_fallback=False, local_cap=0)              # local_cap=0: the T-333 lesson of run_off, all heavy work is the farm's
        if fail:
            out("[T-629] ours %s: %d failures: %s" % (sym, len(fail), str(fail)[:300]))
            rc = 1
            continue
        import t294_live_passport_run as T294
        for name, cfg in jobs.items():
            try:
                T294.stamp_config(ours_catalog(sym), name, cfg, sym)
            except Exception as exc:                                   # noqa: BLE001
                out("[T-629] the config was not stamped into %s (%s)" % (name, str(exc)[:80]))
        out("[T-629] ours %s: done (%d run now)" % (sym, len(res or {})))
    return rc


def judge_switch(doc: dict, arm: str) -> dict:
    """Did the switch fire: no cycle of the off side, the off side's floating and margin zero at every hour, cycles of the kept side present."""
    off = OFF[arm]
    want = 1 if off == "long" else -1
    raw = doc.get("cycles_raw") or []
    n_off = sum(1 for c in raw if c.get("direction") == want)
    n_kept = sum(1 for c in raw if c.get("direction") == -want)
    sd = (doc.get("sides") or {}).get(off) or {}
    fl = [abs(x) for x in (sd.get("floating_close") or []) if x is not None]
    mg = [abs(x) for x in (sd.get("margin_close") or []) if x is not None]
    max_fl, max_mg = (max(fl) if fl else 0.0), (max(mg) if mg else 0.0)
    return {"off_cycles": n_off, "kept_cycles": n_kept, "off_max_floating": max_fl, "off_max_margin": max_mg,
            "fired": n_off == 0 and max_fl < 1e-9 and max_mg < 1e-9 and n_kept > 0}


def cmd_ours_check(sym: str, stamp: str = "", out=say) -> int:
    """The judged first leg of our tape, on the farm: the three cards exist, the arms carry the switch and it fired, the control carries the pad and
    no switch, and the comparison numbers (estimate on the paid control vs the real arm) are printed. Writes OURS_MINI_REPORT."""
    items, nums = [], {}

    def item(text, ok):
        items.append(("ok" if ok else "FAIL", text))
    jobs, pad, champ = ours_configs(sym)
    ctrl_p = ours_card_path(sym, "control")
    ctrl = card_to_doc(ctrl_p) if ctrl_p else None
    item("%s control card %s" % (sym, rel(ctrl_p) if ctrl_p else "MISSING"), ctrl is not None)
    if ctrl is not None:
        item("control: spread_pad_pips %s = the book pad %.2f, no switch in its config (trade_buy %s, trade_sell %s)" % (
            ctrl.get("spread_pad_pips"), pad, ctrl["config"].get("trade_buy"), ctrl["config"].get("trade_sell")),
            abs(float(ctrl.get("spread_pad_pips") or 0.0) - pad) < 1e-9 and ctrl["config"].get("trade_buy", True) is not False and ctrl["config"].get("trade_sell", True) is not False)
        a, b = B._ep(ctrl["window"][0]), B._ep(ctrl["window"][1])
        yrs = (b - a) / B.YEAR
        rb = B.row(B.window_leg(ctrl), yrs)
        nums["control"] = rb
        for arm in ARM_ORDER:
            p = ours_card_path(sym, arm)
            d = card_to_doc(p) if p else None
            item("%s card %s" % (arm, rel(p) if p else "MISSING"), d is not None)
            if d is None:
                continue
            sw = judge_switch(d, arm)
            item("%s: config %s = %s; %d %s cycles, max |floating| %.6f, max margin %.6f on the off side; %d kept-side cycles" % (
                arm, sorted(ARMS[arm])[0], d["config"].get(sorted(ARMS[arm])[0]), sw["off_cycles"], NAME[OFF[arm]], sw["off_max_floating"], sw["off_max_margin"], sw["kept_cycles"]),
                sw["fired"] and d["config"].get(sorted(ARMS[arm])[0]) is False)
            item("%s: the same pad %.2f and core %s as the control (%s)" % (arm, float(d.get("spread_pad_pips") or 0.0), d.get("core"), ctrl.get("core")),
                 abs(float(d.get("spread_pad_pips") or 0.0) - pad) < 1e-9 and d.get("core") == ctrl.get("core"))
            est = B.row(B.window_leg(ctrl, KEEP[arm]), yrs)
            real = B.row(B.window_leg(dict(d, window=ctrl["window"])), yrs)
            nums[arm] = {"est": est, "real": real}
            item("%s: estimate (the paid control's %s side alone) income %.2f floor %.2f trades %d | real income %.2f floor %.2f trades %d | d income %s percent, d floor %s percent (measurement, not a gate)" % (
                arm, NAME[KEEP[arm][0]], est["income"], est["floor"], est["trades"], real["income"], real["floor"], real["trades"],
                _f(pct(real["income"], est["income"]), "%+.2f"), _f(pct(real["floor"], est["floor"]), "%+.2f")), True)
    ok = all(s == "ok" for s, _t in items)
    stamp = stamp or (time.strftime("%d.%m.%Y %H:%M") + " (local clock)")
    text = "\n".join(["T-629: THE JUDGED FIRST LEG OF OUR TAPE ON THE FARM (%s: paid control + nobuy + nosell, %s..%s, robo realmoney flags, deposit %.0f)" % (sym, OURS_FROM, OURS_TO, OURS_DEPOSIT),
                      "%s: written %s by `python -X utf8 scripts/t629_farm.py --ours-check %s` from %s" % (PROV, stamp, sym, rel(ours_catalog(sym))), "", "VERDICT BY NUMBER:"] +
                     ["  [%s] %s" % it for it in items] + ["", "%s %d of %d checks" % (OURS_PASS if ok else "SUMMARY: OURS MINI FAIL", sum(1 for s, _ in items if s == "ok"), len(items))]) + "\n"
    write_text(text, OURS_MINI_REPORT)
    write_json(nums, os.path.join(LOG_DIR, "ours_mini_%s.json" % sym))
    out(text)
    return 0 if ok else 1


# ============================================================================== the mini-run (local, 2 workers)

def mini_paths() -> dict:
    import t485_reserve as R
    sym, d0, d1, arm, _era = MINI
    return {"M0": R.hist_path(sym, d0, d1, "", MINI_SUB), "M1": R.hist_path(sym, d0, d1, arm, MINI_SUB)}


def run_one_local(tag: str, log=print) -> str:
    import t485_reserve as R
    sym, d0, d1, arm, _era = MINI
    if tag == "M0":
        return R.run_history(sym, d0, d1, log=log, sub=MINI_SUB)
    return R.run_history(sym, d0, d1, log=log, config_patch=ARMS[arm], arm=arm, sub=MINI_SUB)


def start_local(tag: str):
    os.makedirs(LOG_DIR, exist_ok=True)
    cmd = [sys.executable, "-u", "-X", "utf8", os.path.abspath(__file__), "--one-local", tag]
    log = open(os.path.join(LOG_DIR, "mini_%s.log" % tag), "a", encoding="utf-8")
    return subprocess.Popen(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)


def read_hist(path: str):
    import gzip
    if not os.path.exists(path):
        return None
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def hours_equal(d1: dict, d2: dict, a: int, b: int) -> dict:
    """Per side: hours inside [a, b) of both documents, how many differ in floating or margin (1e-6), the first such hour."""
    out = {}
    for s in SIDES:
        x, y = d1["sides"][s], d2["sides"][s]

        def table(sd):
            return {int(e): (sd["floating_close"][i], sd["margin_close"][i]) for i, e in enumerate(sd["hour_epoch"]) if a <= int(e) < b and i < len(sd["floating_close"])}
        tx, ty = table(x), table(y)
        keys = sorted(set(tx) | set(ty))
        diff = [e for e in keys if e not in tx or e not in ty or abs((tx[e][0] or 0.0) - (ty[e][0] or 0.0)) > 1e-6 or abs((tx[e][1] or 0.0) - (ty[e][1] or 0.0)) > 1e-6]
        out[s] = {"n": len(keys), "differ": len(diff), "first": B._day(diff[0]) if diff else None}
    return out


def cycles_equal(d1: dict, d2: dict, b: int) -> dict:
    def closed(d):
        return sorted((str(c.get("open_time"))[:19], str(c.get("close_time"))[:19], int(c.get("direction") or 0), round(float(c.get("profit") or 0.0), 2))
                      for c in d.get("cycles_raw") or [] if c.get("closed") and c.get("close_time") and B._ep(c["close_time"]) < b)
    x, y = closed(d1), closed(d2)
    n = sum(1 for i in range(min(len(x), len(y))) if x[i] != y[i]) + abs(len(x) - len(y))
    sx, sy = set(x), set(y)
    only = sorted([("re-run",) + c for c in sx - sy] + [("stored",) + c for c in sy - sx], key=lambda t: t[1])
    first = None if not only else "%s: opened %s closed %s dir %+d profit %.2f" % only[0]
    return {"n_a": len(x), "n_b": len(y), "differ": n, "first": first, "only": len(only)}


def judge_mini(docs: dict, view: dict) -> dict:
    """GATES: the control ran on the champion with no patch; the arm carries the switch and it fired; the switch moved the floor against the control.
    MEASUREMENTS (printed, never gates): the control against the stored view (prediction M0), and the comparison number twice - like for like (the
    estimate on the control re-run on the SAME window and code) and as t629 published it (the estimate on the stored long-window view)."""
    sym, d0, d1, arm, _era = MINI
    a, b = B._ep(d0), B._ep(d1)
    yrs = (b - a) / B.YEAR
    j = {"items": [], "ok": True, "numbers": {}}

    def item(tag, text, ok, gate=True):
        j["items"].append({"tag": tag, "text": text, "ok": bool(ok), "gate": gate})
        if gate and not ok:
            j["ok"] = False
    if view is None:
        item("REF", "the stored view document of %s %s cannot be read" % (sym, MINI[4]), False)
        return j
    vcut = dict(view, window=[d0, d1])
    ctrl, armd = docs.get("M0"), docs.get("M1")
    rc = None
    if ctrl is None:
        item("M0", "no control document", False)
    else:
        item("M0", "control: config_patch %s, champion %s/%s (the view's %s/%s), ticks %s, %s s" % (
            ctrl.get("config_patch"), ctrl.get("catalog"), str(ctrl.get("run_id"))[:8], view.get("catalog"), str(view.get("run_id"))[:8], ctrl.get("ticks"), ctrl.get("seconds")),
             not ctrl.get("config_patch") and "%s/%s" % (ctrl.get("catalog"), str(ctrl.get("run_id"))[:8]) == "%s/%s" % (view.get("catalog"), str(view.get("run_id"))[:8]))
        he = hours_equal(ctrl, view, a, b)
        ce = cycles_equal(ctrl, view, b)
        same = he["long"]["differ"] == 0 and he["short"]["differ"] == 0 and ce["differ"] == 0
        rc, rv = B.row(B.window_leg(ctrl), yrs), B.row(B.window_leg(vcut), yrs)
        j["numbers"]["control"], j["numbers"]["view"], j["numbers"]["reproduced"] = rc, rv, same
        item("M0", "PREDICTION M0 %s: the control re-run vs the stored view %s inside %s..%s: hours differ buy %d of %d, sell %d of %d (first %s / %s); closed cycles %d vs %d "
             "(first differing: %s); income %.2f vs %.2f, floor %.2f vs %.2f, trades %d vs %d" % (
                 "HIT" if same else "MISSED", rel(view.get("_path", "")), d0, d1, he["long"]["differ"], he["long"]["n"], he["short"]["differ"], he["short"]["n"],
                 he["long"]["first"], he["short"]["first"], ce["n_a"], ce["n_b"], ce["first"], rc["income"], rv["income"], rc["floor"], rv["floor"], rc["trades"], rv["trades"]),
             same, gate=False)
    if armd is None:
        item("M1", "no arm document", False)
    else:
        sw = judge_switch(armd, arm)
        item("M1", "%s: config_patch %s; %d buy cycles, max |buy floating| %.6f, max buy margin %.6f; %d sell cycles - the switch %s" % (
            arm, armd.get("config_patch"), sw["off_cycles"], sw["off_max_floating"], sw["off_max_margin"], sw["kept_cycles"], "FIRED" if sw["fired"] else "DID NOT FIRE"),
            sw["fired"] and armd.get("config_patch") == ARMS[arm])
        real = B.row(B.window_leg(dict(armd, window=[d0, d1])), yrs)
        j["numbers"]["real"] = real
        for tag, src, label in (("M2", ctrl, "LIKE FOR LIKE (the control re-run on this window, sell side alone)"), ("M2p", vcut, "AS PUBLISHED (the stored long-window view cut here, sell side alone)")):
            if src is None:
                continue
            est = B.row(B.window_leg(dict(src, window=[d0, d1]), KEEP[arm]), yrs)
            within = in_band(est, real, BAND_HIST)
            j["numbers"]["est" if tag == "M2" else "est_pub"] = est
            j["numbers"]["in_band" if tag == "M2" else "in_band_pub"] = within
            item(tag, "ESTIMATE %s income %.2f floor %.2f trades %d | REAL %s income %.2f floor %.2f trades %d | d income %+.2f (%s percent), d floor %+.2f (%s percent) -> %s the F1 band" % (
                label, est["income"], est["floor"], est["trades"], arm, real["income"], real["floor"], real["trades"], real["income"] - est["income"], _f(pct(real["income"], est["income"]), "%+.2f"),
                real["floor"] - est["floor"], _f(pct(real["floor"], est["floor"]), "%+.2f"), "INSIDE" if within else "OUTSIDE"), within, gate=False)
        base = rc or B.row(B.window_leg(vcut), yrs)
        item("M3", "the control with both sides: income %.2f floor %.2f trades %d - the switch moved the floor by %+.2f" % (base["income"], base["floor"], base["trades"], real["floor"] - base["floor"]),
             abs(real["floor"] - base["floor"]) > 0.005)
    return j


def render_mini(j: dict, stamp: str) -> str:
    sym, d0, d1, arm, era = MINI
    L_ = ["T-629: THE JUDGED MINI-RUN OF THE FARM CHECK (local, 2 workers: %s %s..%s, the control re-run and the %s arm)" % (sym, d0, d1, arm),
          "%s: written %s by `python -X utf8 scripts/t629_farm.py --mini` from logs/t485_hist/%s/ (t485_reserve.run_history = the farm worker's run_fixed_pass call) against the stored %s view of t629" % (PROV, stamp, MINI_SUB, era),
          "", "EXPECTATION, written before the run (this script, MINI_PRED):"]
    L_ += ["  " + p for p in MINI_PRED]
    L_ += ["", "VERDICT BY NUMBER ([gate] decides the PASS line; [meas] is a measurement and never decides it):"]
    L_ += ["  [%s] [%s] %s" % ("ok" if it["ok"] else ("FAIL" if it.get("gate", True) else "miss"), "gate" if it.get("gate", True) else "meas", it["text"]) for it in j["items"]]
    n_g = [it for it in j["items"] if it.get("gate", True)]
    L_ += ["", "%s %d of %d gates" % (MINI_PASS if j["ok"] else "SUMMARY: MINI FAIL", sum(1 for it in n_g if it["ok"]), len(n_g)), ""]
    if j["numbers"].get("reproduced") is False:
        L_ += ["WHAT THE M0 MISS CHANGED (written after the first verdict of this mini, 02.11.2026 by date): a run on a SHORTER window is not the prefix of the stored",
               "long run - the first differing cycle is a CLOSE TIME (the tape of another merged window: the re-run loaded the 2011-2018 merge, see logs/t629/mini_M0.log),",
               "while the T-623 mini of 01.11 re-ran a FULL era window and reproduced its stored document bit for bit. So the farm campaign runs the noop control of every",
               "history cell beside the arms (14 jobs, the arms' own window and farm tape), the like-for-like estimate is built on it, and the score prints the control",
               "against the base t629 read, cell by cell. DEBT T-629: whether the stored views reproduce on today's code is answered by those 14 controls.", ""]
    L_ += ["CAVEATS (each one typed):",
           "  %s: one cell on a short window proves the path and the switch, not the campaign; the campaign is 42 history jobs and 21 cards of our tape." % BORDER,
           "  %s: the short window ends inside the 2016 buy basket of GBPCAD, so the liquidation income carries its floating at 2016-07-01 - the same cut for the estimate and the real arm." % BORDER]
    return "\n".join(L_) + "\n"


def cmd_mini(stamp: str = "", report_only: bool = False, out=say, start=start_local, poll: float = 20.0, sleep=time.sleep, gate=None) -> int:
    paths = mini_paths()
    out("[T-629] mini: " + "; ".join("%s -> %s" % (t, rel(p)) for t, p in paths.items()))
    todo = [t for t, p in paths.items() if not os.path.exists(p)]
    if todo and not report_only:
        gate = gate or (lambda label: __import__("heavy_gate").wait_until_free(label, log=out))
        if not gate("T-629 mini"):
            out("[T-629] REFUSED: the heavy gate did not free the machine")
            return 3
        live = [(start(t), t) for t in todo]
        out("[T-629] started %d local jobs (2 workers): %s" % (len(live), ", ".join(t for _p, t in live)))
        t0 = time.time()
        while live:
            for p, t in list(live):
                rc = p.poll()
                if rc is not None:
                    live.remove((p, t))
                    out("[T-629] %s finished with code %s after %.0f s" % (t, rc, time.time() - t0))
            if live:
                sleep(poll)
    docs = {t: read_hist(p) for t, p in paths.items()}
    views = B.load((MINI[0],), log=lambda *_a: None)
    j = judge_mini(docs, (views.get(MINI[0]) or {}).get(MINI[4]))
    stamp = stamp or (time.strftime("%d.%m.%Y %H:%M") + " (local clock, no `date` stamp passed)")
    text = render_mini(j, stamp)
    write_text(text, MINI_REPORT)
    write_json({"numbers": j["numbers"], "ok": j["ok"], "stamp": stamp, "items": j["items"]}, os.path.join(LOG_DIR, "mini_state.json"))
    out(text)
    return 0 if j["ok"] else 1


# ============================================================================== the score

def in_band(est: dict, real: dict, band) -> bool:
    """band = (share, usd): within share of the estimate OR usd (the F1 form); band = share: within share only (F2)."""
    share, usd = (band if isinstance(band, tuple) else (band, None))

    def close(x, y):
        tol = share * abs(x)
        if usd is not None:
            tol = max(tol, usd)
        return abs(y - x) <= tol
    return close(est["income"], real["income"]) and close(est["floor"], real["floor"])


def study_on(base: dict, off: dict, years: dict, floor_sides: dict, eras=ERAS) -> dict:
    """Sections 2-5 of t629 on any set of legs. base[(sym, era)] = the leg with both sides; off[(sym, era, s)] = the leg WITHOUT side s (an estimate
    or a real arm); years[(sym, era)]; floor_sides[(sym, era)] = the side that carried the base leg's floor (a property of the base, not of the arm)."""
    import leg_or_law as LL
    R = {"legs": {}, "judge": {}, "port": {}, "transfer": [], "rule": []}
    for (sym, era), bl in base.items():
        if era not in eras:
            continue
        rb = B.row(bl, years[(sym, era)])
        o = {s: B.row(off[(sym, era, s)], years[(sym, era)]) for s in SIDES if (sym, era, s) in off}
        R["legs"][(sym, era)] = {"base": rb, "off": o, "verdict_off": {s: B.verdict(rb["yearly"], o[s]["yearly"]) for s in o}, "floor_side": floor_sides.get((sym, era))}
    for era in eras:
        for s in SIDES:
            eff = {sym: L_["off"][s]["yearly"] - L_["base"]["yearly"] for (sym, e), L_ in R["legs"].items()
                   if e == era and s in L_["off"] and L_["base"]["yearly"] is not None and L_["off"][s]["yearly"] is not None}
            if eff:
                R["judge"][(era, s)] = LL.judge(eff, material=B.MATERIAL, name="%s off, %s" % (NAME[s], era))
    effects, base_ratio = {}, {}
    for era in eras:
        syms = [sym for sym in LEGS if (sym, era) in base and all((sym, era, s) in off for s in SIDES)]
        if len(syms) < 2:
            continue
        yrs = max(years[(sym, era)] for sym in syms)
        legs = {sym: base[(sym, era)] for sym in syms}
        rb = B.row(B.joint(list(legs.values())), yrs)
        arms = {}
        for sym in syms:
            for s in SIDES:
                arms[(sym, s)] = B.row(B.joint([off[(sym, era, s)] if k == sym else lg for k, lg in legs.items()]), yrs)
        R["port"][era] = {"legs": syms, "base": rb, "arms": arms}
        effects[era] = {k: v["yearly"] for k, v in arms.items()}
        base_ratio[era] = rb["yearly"]
    R["transfer"] = B.transfer(effects, base_ratio)
    for X in eras:
        for Y in eras:
            if X == Y or Y not in effects:
                continue
            res = []
            for sym in LEGS:
                LX = R["legs"].get((sym, X))
                if not LX or LX["floor_side"] not in SIDES or (sym, LX["floor_side"]) not in effects[Y]:
                    continue
                res.append((sym, LX["floor_side"], B.verdict(base_ratio[Y], effects[Y][(sym, LX["floor_side"])])))
            R["rule"].append((X, Y, res))
    return R


def published() -> dict:
    """The t629 report's own numbers (docs/reports/T629_side_burden.json): per-leg base and off rows, portfolio base and arms - what 'the estimate said'."""
    with io.open(T629_JSON, encoding="utf-8") as f:
        d = json.load(f)
    legs = {tuple(k.split("|")): v for k, v in d["legs"].items()}
    port = {e: {"base": P["base"], "arms": {tuple(k.split("|")): a for k, a in P["arms"].items()}} for e, P in d["port"].items()}
    return {"legs": legs, "port": port}


def verdict_sets(R: dict) -> dict:
    """{('leg'|'port', era, sym, side): verdict} of a study (or of the published report shaped the same way)."""
    out = {}
    for (sym, era), L_ in R["legs"].items():
        for s in SIDES:
            if s in L_["off"]:
                out[("leg", era, sym, s)] = B.verdict(L_["base"]["yearly"], L_["off"][s]["yearly"])
    for era, P in R["port"].items():
        for (sym, s), a in P["arms"].items():
            out[("port", era, sym, s)] = B.verdict(P["base"]["yearly"], a["yearly"])
    return out


def collect(views: dict, log=say) -> dict:
    """Everything the score needs: per (sym, era, arm) the estimate, the real arm, the switch check; the bases of the three variants."""
    C = {"cells": {}, "missing": [], "base_t629": {}, "base_paid": {}, "years": {}, "off_est_t629": {}, "off_est_paid": {}, "off_real": {}, "floor_t629": {}, "floor_paid": {}}
    for sym in LEGS:
        for era in ERAS:
            v = (views.get(sym) or {}).get(era)
            if v is None:
                C["missing"].append((sym, era, "view"))
                continue
            a, b = B._ep(v["window"][0]), B._ep(v["window"][1])
            yrs = (b - a) / B.YEAR
            C["years"][(sym, era)] = yrs
            bl = B.window_leg(v)
            sl = {s: B.window_leg(v, (s,)) for s in SIDES}
            C["base_t629"][(sym, era)] = bl
            C["floor_t629"][(sym, era)] = B.floor_side(bl, sl)
            for arm in ARM_ORDER:
                C["off_est_t629"][(sym, era, OFF[arm])] = sl[KEEP[arm][0]]
            if era == "ours":
                p = ours_card_path(sym, "control")
                base_doc = card_to_doc(p) if p else None
                if base_doc is None:
                    C["missing"].append((sym, era, "paid control"))
                    continue
            else:
                p = arm_doc_path(sym, era, "noop")
                base_doc = L.read_doc(p) if os.path.exists(p) else None
                if base_doc is None:
                    C["missing"].append((sym, era, "noop control"))
                    continue
            base_doc = dict(base_doc, window=list(v["window"]))
            pbl = B.window_leg(base_doc)
            rb_view, rb_same = B.row(bl, yrs), B.row(pbl, yrs)
            C.setdefault("repro", {})[(sym, era)] = {"view": rb_view, "same": rb_same, "control": rel(p),
                                                     "equal": abs(rb_view["income"] - rb_same["income"]) < 0.01 and abs(rb_view["floor"] - rb_same["floor"]) < 0.01 and rb_view["trades"] == rb_same["trades"]}
            psl = {s: B.window_leg(base_doc, (s,)) for s in SIDES}
            C["base_paid"][(sym, era)] = pbl
            C["floor_paid"][(sym, era)] = B.floor_side(pbl, psl)
            for arm in ARM_ORDER:
                s_off = OFF[arm]
                C["off_est_paid"][(sym, era, s_off)] = psl[KEEP[arm][0]]
                if era == "ours":
                    p = ours_card_path(sym, arm)
                    d = card_to_doc(p) if p else None
                else:
                    p = arm_doc_path(sym, era, arm)
                    d = L.read_doc(p) if os.path.exists(p) else None
                if d is None:
                    C["missing"].append((sym, era, arm))
                    continue
                d = dict(d, window=list(v["window"]))
                rl = B.window_leg(d)
                C["off_real"][(sym, era, s_off)] = rl
                sw = judge_switch(d, arm)
                est_p, real = B.row(psl[KEEP[arm][0]], yrs), B.row(rl, yrs)
                est_t = B.row(sl[KEEP[arm][0]], yrs)
                cfg_diff = sorted(k for k in set((d.get("config_patch") or {})) | set(ARMS[arm]) if (d.get("config_patch") or {}).get(k) != ARMS[arm].get(k)) if era != "ours" else \
                    sorted(k for k in set(d.get("config") or {}) | set(base_doc.get("config") or {}) if (d.get("config") or {}).get(k) != (base_doc.get("config") or {}).get(k))
                C["cells"][(sym, era, arm)] = {"est": est_p, "est_t629": est_t, "real": real, "switch": sw, "path": rel(p), "config_diff": cfg_diff,
                                               "in_band": in_band(est_p, real, BAND_HIST if era != "ours" else BAND_OURS),
                                               "in_band_t629": in_band(est_t, real, BAND_HIST if era != "ours" else BAND_OURS)}
                log("[T-629] %s %s %s: est inc %.0f floor %.0f | real inc %.0f floor %.0f | switch %s" % (sym, era, arm, est_p["income"], est_p["floor"], real["income"], real["floor"], sw["fired"]))
    return C


def score(C: dict, pub: dict | None = None) -> dict:
    est = study_on(C["base_paid"], C["off_est_paid"], C["years"], C["floor_paid"])
    real = study_on(C["base_paid"], C["off_real"], C["years"], C["floor_paid"])
    pub = pub if pub is not None else published()
    v_pub, v_est, v_real = verdict_sets(pub), verdict_sets(est), verdict_sets(real)
    return {"est": est, "real": real, "pub": pub, "v_pub": v_pub, "v_est": v_est, "v_real": v_real}


def predictions(C: dict, S: dict) -> list:
    out = []
    hist = [c for (sym, era, arm), c in C["cells"].items() if era in HIST]
    k, kl = sum(1 for c in hist if c["in_band_t629"]), sum(1 for c in hist if c["in_band"])
    out.append({"id": "F1", "text": "early/mid: real within 1 percent or 50 USD of the published estimate on income AND floor, at least 26 of 28 cells (beside it: like for like = the estimate on the noop control run beside the arms)",
                "value": "published %d of %d; like for like %d of %d" % (k, len(hist), kl, len(hist)), "hit": (k >= 26) if len(hist) == 28 else None})
    ours = [c for (sym, era, arm), c in C["cells"].items() if era == "ours"]
    k2, k2l = sum(1 for c in ours if c["in_band_t629"]), sum(1 for c in ours if c["in_band"])
    out.append({"id": "F2", "text": "ours: within 2 percent of the published estimate on at least 12 of 14 cells (the published base is the FREE control on an older core; like for like = the estimate on the PAID control run beside the arms)",
                "value": "published %d of %d; like for like %d of %d" % (k2, len(ours), k2l, len(ours)), "hit": (k2 >= 12) if len(ours) == 14 else None})
    keys = [k_ for k_ in S["v_pub"] if k_[0] == "port"]
    same = sum(1 for k_ in keys if k_ in S["v_real"] and S["v_real"][k_] == S["v_pub"][k_])
    n_real = sum(1 for k_ in keys if k_ in S["v_real"])
    never = {k_: [S["v_real"].get(("port", e, k_[0], k_[1])) for e in ERAS] for k_ in NEVER_LOSE}
    still = all(v is not None and "lost" not in vs for vs in never.values() for v in vs)
    out.append({"id": "F3", "text": "portfolio verdicts with the real arms equal the published estimate's on at least 40 of 42, and EURCAD buy, EURUSD buy, USDJPY sell never lose",
                "value": "%d of %d equal (of %d published); never-losing: %s" % (same, n_real, len(keys), "; ".join("%s %s %s" % (s, NAME[d], "/".join(str(v) for v in vs)) for (s, d), vs in never.items())),
                "hit": (same >= 40 and still) if n_real == 42 else None})
    mism = ["%s %s %s" % k_ for k_, c in sorted(C["cells"].items()) if not c["in_band"]]
    out.append({"id": "F4", "text": "every mismatch above the bands sits in a config where the two sides share a rule - NOT SCORED HERE: needs core-digger (path:line) on the listed cells",
                "value": "%d cells outside the bands: %s" % (len(mism), ", ".join(mism) or "none"), "hit": None})
    return out


def render_score(C: dict, S: dict, stamp: str) -> str:
    o = io.StringIO()
    p = lambda *a: print(*a, file=o)
    p("T-629 FARM CHECK: THE 42 REAL SIDE-OFF ARMS AGAINST THE CURVE ESTIMATE (7 live legs x 2 sides x 3 eras)")
    p("%s: written %s by `python -X utf8 scripts/t629_farm.py --score --write`; history arms logs/t614_farm_pool/%s/ (adaptive, the era window, the switch only); our tape" % (PROV, stamp, SUB))
    p("  run_catalog/T629_SIDEOFF_<leg>/ (robo realmoney flags, deposit %.0f, the book pad, %s..%s, the PAID control run beside the arms); estimate = scripts/t629_side_burden.py" % (OURS_DEPOSIT, OURS_FROM, OURS_TO))
    p("  window_leg(keep=the other side) on the base; money = liquidation income minus carried-in floating, piggy floor; bands F1 1 percent or 50 USD, F2 2 percent.")
    p("")
    p("1. CELL BY CELL: the real arm against the estimate. 'est' = LIKE FOR LIKE (the other side of the control run beside the arms on today's code: history = the noop")
    p("   farm control, ours = the paid control); 'pub' = the estimate t629 PUBLISHED (history = the stored view document, ours = the free T215 control card)")
    p("%-7s %-5s %-6s | %9s %9s %9s %8s | %9s %9s %9s %8s | %6s %6s | %-6s %-4s %-4s" % ("leg", "era", "arm", "pub inc", "est inc", "real inc", "d% est", "pub floor", "est floor", "real flr", "d% est",
                                                                            "tr est", "tr re", "switch", "est", "pub"))
    for (sym, era, arm), c in sorted(C["cells"].items(), key=lambda kv: (LEGS.index(kv[0][0]), ERAS.index(kv[0][1]), kv[0][2])):
        e, r, t = c["est"], c["real"], c["est_t629"]
        p("%-7s %-5s %-6s | %9s %9s %9s %8s | %9s %9s %9s %8s | %6d %6d | %-6s %-4s %-4s" % (
            sym, era, arm, _f(t["income"]), _f(e["income"]), _f(r["income"]), _f(pct(r["income"], e["income"]), "%+.2f"), _f(t["floor"]), _f(e["floor"]), _f(r["floor"]),
            _f(pct(r["floor"], e["floor"]), "%+.2f"), e["trades"], r["trades"], "fired" if c["switch"]["fired"] else "NO", "in" if c["in_band"] else "OUT", "in" if c["in_band_t629"] else "OUT"))
    rep = C.get("repro") or {}
    if rep:
        p("  the control run beside the arms vs the base t629 read (income / floor / trades): %d of %d cells equal; differing: %s" % (
            sum(1 for x in rep.values() if x["equal"]), len(rep), "; ".join("%s %s %s/%s %s/%s %d/%d" % (k[0], k[1], _f(x["view"]["income"]), _f(x["same"]["income"]), _f(x["view"]["floor"]),
                                                                                                    _f(x["same"]["floor"]), x["view"]["trades"], x["same"]["trades"]) for k, x in sorted(rep.items()) if not x["equal"]) or "none"))
    bad_diff = [(k, c["config_diff"]) for k, c in C["cells"].items() if (k[1] != "ours" and c["config_diff"]) or (k[1] == "ours" and c["config_diff"] != sorted(ARMS[k[2]]))]
    p("  config diff of every arm against its base: %s" % ("only the switch" if not bad_diff else "; ".join("%s %s %s: %s" % (k + (d,)) for k, d in bad_diff)))
    if C["missing"]:
        p("  MISSING (%d): %s" % (len(C["missing"]), ", ".join("%s %s %s" % m for m in C["missing"])))
    p("")
    p("2-5. THE VERDICTS OF t629 RECOMPUTED WITH THE REAL ARMS (paired, tie band %.0f percent of the base ratio)" % (B.TIE * 100))
    for kind in ("leg", "port"):
        keys = sorted({k for k in S["v_real"] if k[0] == kind}, key=lambda k: (ERAS.index(k[1]), LEGS.index(k[2]), k[3]))
        ch_pub = [k for k in keys if S["v_pub"].get(k) != S["v_real"][k]]
        ch_est = [k for k in keys if S["v_est"].get(k) != S["v_real"][k]]
        p("  %s: %d removals; the real verdict differs from the PUBLISHED estimate on %d, from the like-for-like estimate on %d" % (
            "per leg (section 2)" if kind == "leg" else "7-leg portfolio (section 3)", len(keys), len(ch_pub), len(ch_est)))
        for k in ch_pub:
            p("    %s %-7s %-4s off: published %s -> real %s (like-for-like estimate %s)" % (k[1], k[2], NAME[k[3]], S["v_pub"].get(k), S["v_real"][k], S["v_est"].get(k)))
    for era in ERAS:
        P = S["real"]["port"].get(era)
        if not P:
            continue
        b = P["base"]
        p("  portfolio %s (real arms): base income %s floor %s yearly %s trades %d" % (era, _f(b["income"]), _f(b["floor"]), _f(b["yearly"], "%.3f"), b["trades"]))
        p("   %-7s %-4s | %-6s %6s %9s %9s %6s | published %-6s %6s" % ("leg", "off", "real", "yearly", "d income", "d floor", "trades", "", "yearly"))
        pubP = S["pub"]["port"].get(era) or {"arms": {}, "base": {}}
        for (sym, s), a in sorted(P["arms"].items(), key=lambda kv: (LEGS.index(kv[0][0]), kv[0][1])):
            pa = pubP["arms"].get((sym, s)) or {}
            p("   %-7s %-4s | %-6s %6s %9s %9s %6d | published %-6s %6s" % (sym, NAME[s], B.verdict(b["yearly"], a["yearly"]), _f(a["yearly"], "%.3f"), _f(a["income"] - b["income"]),
                                                                       _f(a["floor"] - b["floor"]), a["trades"], B.verdict((pubP.get("base") or {}).get("yearly"), pa.get("yearly")), _f(pa.get("yearly"), "%.3f")))
    p("")
    p("   per-leg word on the real arms (scripts/leg_or_law.judge, material %.2f):" % B.MATERIAL)
    for (era, s), j in sorted(S["real"]["judge"].items(), key=lambda kv: (ERAS.index(kv[0][0]), kv[0][1])):
        je = S["est"]["judge"].get((era, s)) or {}
        p("   %-5s %-4s off: real %s (strongest %s %+.3f) | like-for-like estimate %s" % (era, NAME[s], j["verdict"], j["top_leg"], j["top_effect"], je.get("verdict")))
    p("")
    p("   transfer (section 4, real arms): " + "; ".join("%s->%s %d/%d" % (X, Y, nb, nx) for X, Y, nx, nb, _k in S["real"]["transfer"]))
    p("   transfer (section 4, like-for-like estimate): " + "; ".join("%s->%s %d/%d" % (X, Y, nb, nx) for X, Y, nx, nb, _k in S["est"]["transfer"]))
    p("   floor-side rule (section 5, real arms): " + "; ".join("%s->%s %s" % (X, Y, "/".join(str(sum(1 for r in res if r[2] == w)) for w in ("won", "lost", "tie"))) for X, Y, res in S["real"]["rule"]) + "  (won/lost/tied)")
    p("   floor-side rule (section 5, like-for-like estimate): " + "; ".join("%s->%s %s" % (X, Y, "/".join(str(sum(1 for r in res if r[2] == w)) for w in ("won", "lost", "tie"))) for X, Y, res in S["est"]["rule"]))
    p("")
    p("PREDICTIONS predict_farm_1102 (the registry field is never edited here):")
    for pr in predictions(C, S):
        p("  %s %s: %s -> %s" % (pr["id"], {True: "HIT", False: "MISS", None: "NOT SCORED"}[pr["hit"]], pr["text"], pr["value"]))
    p("")
    p("LIMITS. %s: three eras are three observations per leg, the seven legs share currencies and dates. DEBT T-629: the published t629 ours era stands" % BORDER)
    p("on the free-tape control card on older cores; this score re-states it on the paid control run beside the arms - the t629 report itself is re-rendered from here.")
    return o.getvalue()


def to_json(C: dict, S: dict) -> dict:
    return {"cells": {"%s|%s|%s" % k: {kk: vv for kk, vv in c.items()} for k, c in C["cells"].items()}, "missing": C["missing"],
            "v_real": {"|".join(k): v for k, v in S["v_real"].items()}, "v_est": {"|".join(k): v for k, v in S["v_est"].items()},
            "v_pub": {"|".join(k): v for k, v in S["v_pub"].items()}}


def cmd_score(write: bool, stamp: str = "", out=say) -> int:
    views = B.load(LEGS, log=lambda *_a: None)
    C = collect(views, log=out)
    S = score(C)
    stamp = stamp or (time.strftime("%d.%m.%Y %H:%M") + " (local clock)")
    text = render_score(C, S, stamp)
    out(text)
    if write:
        write_text(text, SCORE_REPORT)
        write_json(to_json(C, S), SCORE_JSON)
        out("[T-629] written %s and %s" % (rel(SCORE_REPORT), rel(SCORE_JSON)))
    return 0 if not C["missing"] else 1


# ============================================================================== self-test (no engine, no ssh, no process)

def _syn_doc(seed: float, kill: str | None = None, n: int = 48, start: str = "2020-01-01T00:00:00") -> dict:
    d0 = B._ep(start)
    ep = [d0 + 3600 * i for i in range(n)]
    fl = {"long": [-(i % 13) * seed for i in range(n)], "short": [-(i % 7) * 0.5 * seed for i in range(n)]}
    if kill:
        fl[kill] = [0.0] * n
    sides = {s: {"hour_epoch": ep, "floating_close": fl[s], "floating_min": fl[s], "margin_close": ([0.0] * n if s == kill else [1.0] * n)} for s in SIDES}
    raw = []
    for i in range(0, n - 5, 5):
        for s, dirn in (("long", 1), ("short", -1)):
            if s == kill:
                continue
            raw.append({"direction": dirn, "open_time": B._day(ep[i]) + "T%02d:00:00" % (i % 24), "close_time": None, "profit": 1.0 * seed, "closed": False, "levels": 2})
            o = ep[i]
            raw[-1]["open_time"] = __import__("datetime").datetime.utcfromtimestamp(o).strftime("%Y-%m-%dT%H:%M:%S")
            raw[-1]["close_time"] = __import__("datetime").datetime.utcfromtimestamp(o + 3 * 3600).strftime("%Y-%m-%dT%H:%M:%S")
            raw[-1]["closed"] = True
    end = __import__("datetime").datetime.utcfromtimestamp(ep[-1] + 3600).strftime("%Y-%m-%d")
    return {"symbol": "TEST", "window": [start[:10], end], "sides": sides, "cycles_raw": raw, "config_patch": ARMS[ARM_OF[kill]] if kill else {}, "catalog": "CAT", "run_id": "deadbeef"}


def self_test() -> int:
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
        rows = build_plan(champ_of=lambda s: "CAT/deadbeef", base_of=lambda s: {"max_spread": 50})
        check(len(rows) == 42 and {r["arm"] for r in rows} == set(ARMS) | {"noop"} and {r["era"] for r in rows} == set(HIST), "42 history rows (14 noop controls + 28 arms)")
        check(all(r["sub"] == SUB and r["static"] is False and r["route"] == ROUTE and r["config_patch"] == (ARMS[r["arm"]] if r["arm"] in ARMS else {"max_spread": 50}) for r in rows),
              "rows carry the switch only (or the noop of the champion), adaptive")
        check(ARMS["nobuy"] == {"trade_buy": False} and ARMS["nosell"] == {"trade_sell": False} and KEEP["nobuy"] == ("short",), "the switch and the kept side")
        import t508_floor_levers as F
        check(ARMS == F.ARMS, "the same arms as t508 (the lab's switch spelling)")
        # the lint (injected: no engine, no farm)
        fake_jobs = lambda rs: [{"key": "%s_%s_%s" % (r["sym"], r["era"], r["arm"]), "sym": r["sym"], "d0": "2010-05-20", "d1": "2014-12-01"} for r in rs]
        kw = dict(base_of=lambda s: {"max_spread": 50}, champ_of=lambda s: "CAT/deadbeef", problems=lambda s, c: [], make_jobs=fake_jobs, files_of=lambda j: [], manifest={}, written=lambda j: False)
        import t614_farm_hist as T14
        with L._patched(T14, check_tapes_on_farm=lambda files, man: []):
            rep = lint_plan(rows, **kw)
            check(rep["problems"] == [] and rep["to_run"] == 42, "clean lint %s" % rep["problems"][:2])
            bad = [dict(r, config_patch={"trade_buy": False, "max_spread": 50}) if r["arm"] == "nobuy" else r for r in rows]
            check(any("not the switch" in p for p in lint_plan(bad, **kw)["problems"]), "a patch beyond the switch is caught")
            check(any("champion of today" in p for p in lint_plan(rows, **dict(kw, champ_of=lambda s: "CAT/other000"))["problems"]), "a changed champion is caught")
            check(any("manifest" in p for p in lint_plan(rows, manifests={"x": {"verdict": "ОТКАЗ", "blocking": ["q"]}}, **kw)["problems"]), "a refused manifest blocks")
            check(any("duplicate" in p for p in lint_plan(rows, **dict(kw, make_jobs=lambda rs: [dict(j, key="k") for j in fake_jobs(rs)]))["problems"]), "duplicate keys")
        with L._patched(T14, check_tapes_on_farm=lambda files, man: ["x.parquet"]):
            check(any("tape files not verified" in p for p in lint_plan(rows, **kw)["problems"]), "an unverified tape is caught")
        # the chain
        ch = chain_plan("J")
        check(ch["job"] == "J" and len(ch["then"]) == 5 and all(rel(MINI_REPORT) + ":" + MINI_PASS in s["needs"] for s in ch["then"]), "chain needs the mini")
        check(rel(OURS_MINI_REPORT) + ":" + OURS_PASS in ch["then"][3]["needs"] and ch["then"][1]["cmd"][-1] == "EURUSD" and "EURUSD" not in ch["then"][3]["cmd"][-1], "the six legs wait for the farm judge of EURUSD")
        check(ch["then"][-1]["heavy"] is True and ch["then"][0]["heavy"] is False, "the local score waits on the heavy gate, the farm steps do not")
        check(guard_of("x", MINI_PASS, lambda p: None)[0] is False and guard_of("x", MINI_PASS, lambda p: "y")[0] is False and guard_of("x", MINI_PASS, lambda p: MINI_PASS)[0], "guard")
        outl = []
        with L._patched(sys.modules[__name__], PLAN_PATH=os.path.join(os.path.dirname(LOG_DIR), "no_such_t629_plan.json")):
            check(cmd_launch(out=outl.append) == 2 and "no plan file" in outl[-1], "launch without a plan")
        # names
        check(ours_name("EURUSD", "nobuy", 0.3, "6942bdb4xx") == "eurusd_nobuy_pad0p30_p6942bdb4", ours_name("EURUSD", "nobuy", 0.3, "6942bdb4xx"))
        # the switch judge
        d_on, d_off = _syn_doc(1.0), _syn_doc(1.0, kill="long")
        check(judge_switch(d_off, "nobuy")["fired"] and not judge_switch(d_on, "nobuy")["fired"], "the switch judge: a dead buy side fired, a live one did not")
        check(not judge_switch(_syn_doc(1.0, kill="short"), "nobuy")["fired"], "a dead SELL side is not a fired buy switch")
        # hours / cycles equality
        a, b = B._ep(d_on["window"][0]), B._ep(d_on["window"][1])
        he = hours_equal(d_on, _syn_doc(1.0), a, b)
        check(he["long"]["differ"] == 0 and he["long"]["n"] == 48, "identical hours %s" % he)
        check(hours_equal(d_on, _syn_doc(1.1), a, b)["long"]["differ"] > 0, "a different curve is caught")
        check(cycles_equal(d_on, _syn_doc(1.0), b)["differ"] == 0 and cycles_equal(d_on, _syn_doc(2.0), b)["differ"] > 0, "cycles equality")
        # the band
        e = {"income": 10000.0, "floor": 5000.0}
        check(in_band(e, {"income": 10090.0, "floor": 5040.0}, BAND_HIST) and not in_band(e, {"income": 10200.0, "floor": 5000.0}, BAND_HIST), "F1 band 1 percent")
        check(in_band({"income": 100.0, "floor": 500.0}, {"income": 140.0, "floor": 540.0}, BAND_HIST), "F1 band 50 USD on small numbers")
        check(in_band(e, {"income": 10150.0, "floor": 4950.0}, BAND_OURS) and not in_band({"income": 100.0, "floor": 500.0}, {"income": 140.0, "floor": 500.0}, BAND_OURS), "F2 band 2 percent, no USD floor")
        # the mini judge: a real arm that IS the sell side alone matches the estimate exactly; a missing switch fails
        global MINI
        old_mini = MINI
        MINI = ("TEST", d_on["window"][0], d_on["window"][1], "nobuy", "mid")
        try:
            view = dict(_syn_doc(1.0), _path="v.json.gz")
            j = judge_mini({"M0": _syn_doc(1.0), "M1": _syn_doc(1.0, kill="long")}, view)
            check(j["ok"], "a good mini passes: %s" % [it["text"] for it in j["items"] if not it["ok"]])
            check(j["numbers"]["in_band"] and abs(j["numbers"]["est"]["income"] - j["numbers"]["real"]["income"]) < 1e-9, "the synthetic real arm equals the estimate")
            j = judge_mini({"M0": _syn_doc(1.0), "M1": _syn_doc(1.0)}, view)
            check(not j["ok"] and any("DID NOT FIRE" in it["text"] for it in j["items"]), "an arm without the switch fails")
            j = judge_mini({"M0": _syn_doc(1.2), "M1": _syn_doc(1.0, kill="long")}, view)
            check(j["numbers"]["reproduced"] is False and any("PREDICTION M0 MISSED" in it["text"] for it in j["items"]), "a control that does not reproduce the view is a MEASURED miss, not a gate")
            check(j["numbers"]["in_band_pub"] is True and "est" in j["numbers"], "both comparison numbers are printed")
            j = judge_mini({"M0": dict(_syn_doc(1.0), run_id="other000"), "M1": _syn_doc(1.0, kill="long")}, view)
            check(not j["ok"], "a control on another champion fails the gate")
            check(MINI_PASS not in render_mini(j, "x") and "WHAT THE M0 MISS" not in render_mini(j, "x"), "a failing mini says FAIL")
            check("WHAT THE M0 MISS CHANGED" in render_mini(judge_mini({"M0": _syn_doc(1.2), "M1": _syn_doc(1.0, kill="long")}, view), "x"), "the miss note is printed")
            check(not judge_mini({}, None)["ok"], "no view fails")
            txt = render_mini(judge_mini({"M0": _syn_doc(1.0), "M1": _syn_doc(1.0, kill="long")}, view), "02.11.2026")
            check(MINI_PASS in txt and PROV in txt and BORDER in txt and "EXPECTATION" in txt, "mini report shape")
        finally:
            MINI = old_mini
        # study_on: with the real arm = the estimate, every verdict agrees with the estimate's; the portfolio has 2 legs x 2 sides
        docs = {("AUDCAD", "mid"): _syn_doc(1.0), ("EURCAD", "mid"): _syn_doc(0.7)}
        base, off_e, off_r, yrs, fs = {}, {}, {}, {}, {}
        for (sym, era), d in docs.items():
            a, b = B._ep(d["window"][0]), B._ep(d["window"][1])
            yrs[(sym, era)] = (b - a) / B.YEAR
            base[(sym, era)] = B.window_leg(d)
            fs[(sym, era)] = "long"
            for arm in ARM_ORDER:
                off_e[(sym, era, OFF[arm])] = B.window_leg(d, KEEP[arm])
                off_r[(sym, era, OFF[arm])] = B.window_leg(_syn_doc(1.0 if sym == "AUDCAD" else 0.7, kill=OFF[arm]))
        Re, Rr = study_on(base, off_e, yrs, fs, eras=("mid",)), study_on(base, off_r, yrs, fs, eras=("mid",))
        check(len(Re["port"]["mid"]["arms"]) == 4 and verdict_sets(Re) == verdict_sets(Rr), "real arms equal to the estimate give the same verdicts")
        check(abs(Rr["port"]["mid"]["base"]["income"] - Re["port"]["mid"]["base"]["income"]) < 1e-9, "the portfolio base is shared")
        # a real arm that is worse than the estimate flips a verdict
        off_w = dict(off_r)
        k = ("AUDCAD", "mid", "long")
        off_w[k] = {"hours": [(h[0], h[1] * 5.0, h[2]) for h in off_r[k]["hours"]], "cycles": off_r[k]["cycles"][:2], "fl0": 0.0, "carried": False}
        Rw = study_on(base, off_w, yrs, fs, eras=("mid",))
        check(verdict_sets(Rw)[("leg", "mid", "AUDCAD", "long")] != verdict_sets(Re)[("leg", "mid", "AUDCAD", "long")] or
              verdict_sets(Rw)[("leg", "mid", "AUDCAD", "long")] == "lost", "a worse real arm is judged on its own numbers")
        # the predictions on synthetic cells
        cells = {}
        for sym in LEGS:
            for era in ERAS:
                for arm in ARM_ORDER:
                    cells[(sym, era, arm)] = {"in_band": not (sym == "GBPCAD" and era == "mid"), "in_band_t629": era != "ours", "config_diff": [], "switch": {"fired": True}}
        vs = {("port", e, s, d): "won" for e in ERAS for s in LEGS for d in SIDES}
        pr = {p_["id"]: p_ for p_ in predictions({"cells": cells}, {"v_pub": vs, "v_real": dict(vs), "v_est": vs})}
        check(pr["F1"]["hit"] is True and pr["F1"]["value"] == "published 28 of 28; like for like 26 of 28", "F1 %s" % pr["F1"])
        check(pr["F2"]["hit"] is False and pr["F2"]["value"] == "published 0 of 14; like for like 14 of 14", "F2 scored on the published estimate %s" % pr["F2"])
        check(pr["F3"]["hit"] is True and pr["F3"]["value"].startswith("42 of 42"), "F3 %s" % pr["F3"])
        vr = dict(vs)
        vr[("port", "ours", "EURCAD", "long")] = "lost"
        check(predictions({"cells": cells}, {"v_pub": vs, "v_real": vr, "v_est": vs})[2]["hit"] is False, "a never-losing removal that loses on one era misses F3")
        check(pr["F4"]["hit"] is None and "GBPCAD mid nobuy" in pr["F4"]["value"], "F4 lists the cells for core-digger: %s" % pr["F4"]["value"])
        check(_f(None) == "-" and pct(110.0, 100.0) == 10.0 and pct(1.0, 0.0) is None, "helpers")
    finally:
        subprocess.run, subprocess.Popen = real
    print("[T-629] farm self-test: %d checks OK" % n[0])
    return 0


# ============================================================================== main

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="T-629 farm check: the 42 real side-off arms against the curve estimate")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--no-identity", action="store_true", help="--plan: skip the base identity table (it reads 14 documents and computes 42 floors)")
    ap.add_argument("--chain", action="store_true")
    ap.add_argument("--after", default="T629_farm_prev")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--report-only", action="store_true")
    ap.add_argument("--one-local", metavar="TAG", help="(the mini's worker) M0 = control, M1 = the arm")
    ap.add_argument("--launch", action="store_true")
    ap.add_argument("--era", choices=HIST)
    ap.add_argument("--wait-hours", type=float, default=0.0)
    ap.add_argument("--ours", action="store_true")
    ap.add_argument("--symbols", default=",".join(LEGS))
    ap.add_argument("--ours-check", metavar="SYM")
    ap.add_argument("--score", action="store_true")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--stamp", default="")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.one_local:
        say("[T-629] written %s" % rel(run_one_local(a.one_local)))
        return 0
    if a.plan:
        return cmd_plan(a.write, identity=not a.no_identity)
    if a.chain:
        return cmd_chain(a.write, a.after)
    if a.mini:
        return cmd_mini(stamp=a.stamp, report_only=a.report_only)
    if a.launch:
        return cmd_launch(a.era, dry=a.dry, wait_hours=a.wait_hours)
    if a.ours:
        return cmd_ours([s.strip().upper() for s in a.symbols.split(",") if s.strip()])
    if a.ours_check:
        return cmd_ours_check(a.ours_check.upper(), stamp=a.stamp)
    if a.score:
        return cmd_score(a.write, stamp=a.stamp)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
