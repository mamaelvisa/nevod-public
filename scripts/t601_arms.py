"""T-601 step 2: the PER-KNEE LOT PROFILES D1 (constant rebound) and D2 (barbell) laid over the STATIC TWINS of unselected candidates (the operator's word 'ставим' of 18.10.2026).

What. The first N candidates of a pair (logs/t509/fresh_<SYM>.json, saved order, the same first N as the static twin of T-596) are run again under the static route, locally and in ONE process per run, with the
lot of every knee taken from a TABLE (scripts/t601_knee_table.py swaps tiers.lot_multiplier for the length of the run and restores it).  The twin is the candidate's own static document of T-596 (logs/t485_hist/static);
an arm document lands in logs/t485_hist/t601 beside a sidecar `<document>.t601.json` that records the tables and what the injector saw.  Nothing under python_bridge changes.

  rule  the IDENTITY arm: the table is the twin's own rounded lot ladder with the cap switched off.  It must reproduce the twin cycle for cycle (it is the judged mini-run, not an experiment).
  d1    CONSTANT REBOUND: every knee at least one first lot, each knee adds S(n-1) x step(n) / R* lots, R* solved so that the accumulated lot equals the twin's (a back-loaded ladder at EQUAL volume).
  d2    BARBELL: half of the lot of knee 7 moves to knees 4 and 11 in the proportions that keep the reach-weighted mean of the volume (so the accumulated lot and the last-knee rebound stay the twin's).

All lots are integers of 0.01 lot (the engine rounds every lot to 0.01, so a ladder in fractions would be rounded away); the volume mismatch left by the integers is printed per unit.  A side on which an arm cannot be built (the
twin's ladder is flat for d1, the lot of knee 7 is under two first lots for d2, fewer than 11 knees) keeps the twin's rule and the unit is judged on the other side; a unit whose both sides are unbuildable is SKIPPED and said so.
The predictions of the profiles are in docs/tasks.yaml T-601 (predict_1018profiles, written 18.10 01:30 before any arm ran); the report scores them by their own text.

    python -X utf8 scripts/t601_arms.py --mini                       # the judged mini-run: the identity arm, then one d1 unit, both in children; writes logs/T601_mini.log
    python -X utf8 scripts/t601_arms.py --one EURCAD early f_13b857df d1
    python -X utf8 scripts/t601_arms.py --cmds EURCAD,USDJPY --arms d1,d2 --write logs/T601_arms_cmds.txt
    python -X utf8 scripts/t601_arms.py --status EURCAD,USDJPY
    python -X utf8 scripts/t601_arms.py --report EURCAD,USDJPY --write docs/reports/T601_knee_arms.txt
    python -X utf8 scripts/t601_arms.py --self-test
"""
# table:ok - the rows are paired unit by unit against the static twin of the same candidate and window and carry the numerator (income), the denominator (the piggy floor) and the trades
from __future__ import annotations

import argparse
import gzip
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

SIDES = ("buy", "sell")
ARMS = ("rule", "d1", "d2")
SUB = "t601"
N_PER = 8                                   # the first 8 unselected candidates of a pair (the frame of predict_1018profiles)
ERAS = ("early", "mid")
KNEE_FROM, KNEE_TO, KNEE_MID = 4, 11, 7     # the barbell: half of knee 7 moves to knees 4 and 11
MINI_LOG = os.path.join(ROOT, "logs", "T601_mini.log")
MINI_OK = "ALL HIT"
CHILD_TIMEOUT_S = 3 * 3600


# ----------------------------------------------------------------------------------------------------------------
# the profiles, as pure functions of the twin's ladder (integers of 0.01 lot)
# ----------------------------------------------------------------------------------------------------------------
def lot_units(cfg: dict, side: str) -> list:
    """The twin's lots of knees 1..N in integers of 0.01 lot (the engine's own rounding, scripts/t599_side_split.lot_ladder)."""
    import t599_side_split as SS
    return [int(round(x * 100)) for x in SS.lot_ladder(cfg, side)]


def first_unit(cfg: dict, side: str) -> int:
    """The cycle's first lot in integers of 0.01 lot."""
    return int(round(float(cfg.get("lots_base_%s" % side, 0.01) or 0.01) * 100))


def steps_of(cfg: dict, side: str) -> dict:
    import t599_side_split as SS
    return SS.step_ladder(cfg, side)


def reach_of(steps: dict, n_knees: int) -> list:
    """r[n] = pips from the first order to knee n (r[1] = 0)."""
    r = [0, 0]
    for n in range(2, n_knees + 1):
        r.append(r[-1] + int(steps[n]))
    return r


def d1_ladder(twin: list, steps: dict, unit: int):
    """CONSTANT REBOUND at the twin's own accumulated lot.  Knee 1 keeps the twin's first lot; knee n takes max(unit, round(S(n-1) x step(n) / R)); R is the smallest on a log grid for which the total does not exceed the twin's, and
    the rest goes to the LAST knee.  Returns (ladder, R) or (None, reason) when the twin is already flat (every knee at one first lot) or no R exists."""
    n_knees, total = len(twin), sum(twin)
    if n_knees < 3 or total <= n_knees * unit:
        return None, "flat twin"
    if twin[0] != unit:
        return None, "the twin's first lot is not the config's"

    def build(r):
        out, s = [twin[0]], twin[0]
        for n in range(2, n_knees + 1):
            x = max(unit, int(round(s * steps[n] / r)))
            out.append(x)
            s += x
        return out

    lo, hi = 1e-4, 1e9                                   # the total falls as R grows: lo gives a huge total, hi gives all ones (n_knees x unit, under the twin's total by the guard above)
    for _ in range(200):
        mid = (lo * hi) ** 0.5
        if sum(build(mid)) > total:
            lo = mid
        else:
            hi = mid
    out = build(hi)
    out[-1] += total - sum(out)
    if out[-1] < unit:
        return None, "the residual cannot be placed"
    return out, hi


def d2_ladder(twin: list, reach: list, unit: int):
    """BARBELL: h = floor(lot7 / 2) leaves knee 7 and goes to knees 4 and 11 as a = round(h (r11 - r7) / (r11 - r4)) and h - a, which keeps the reach-weighted volume (up to the integers).  Returns (ladder, h) or (None, reason)."""
    if len(twin) < KNEE_TO or len(reach) <= KNEE_TO:
        return None, "fewer than %d knees" % KNEE_TO
    l7 = twin[KNEE_MID - 1]
    h = l7 // 2
    if h < 1 or l7 - h < unit:
        return None, "the lot of knee %d (%d) is under two first lots" % (KNEE_MID, l7)
    r4, r7, r11 = reach[KNEE_FROM], reach[KNEE_MID], reach[KNEE_TO]
    if not (r4 < r7 < r11):
        return None, "the reach does not grow from knee %d to knee %d" % (KNEE_FROM, KNEE_TO)
    a = int(round(h * (r11 - r7) / float(r11 - r4)))
    out = list(twin)
    out[KNEE_FROM - 1] += a
    out[KNEE_MID - 1] -= h
    out[KNEE_TO - 1] += h - a
    return out, h


def table_of(ladder: list, pad: int) -> list:
    """The multiples of the first lot the injector wants: index 0 and 1 are 1.0, then ladder[n-1] / ladder[0], padded with the last value up to knee N + pad."""
    base = float(ladder[0])
    tab = [1.0, 1.0] + [x / base for x in ladder[1:]]
    return tab + [tab[-1]] * (len(ladder) + pad + 1 - len(tab))


def side_ladders(cfg: dict, side: str, arm: str) -> dict:
    """{'twin', 'arm', 'live', 'why', ...} of one side.  `rule` is the twin's own ladder (identity, live); d1 / d2 as above."""
    twin = lot_units(cfg, side)
    unit = first_unit(cfg, side)
    out = {"twin": twin, "unit": unit, "arm": None, "live": False, "why": None, "param": None}
    if arm == "rule":
        out.update(arm=list(twin), live=True)
        return out
    if arm == "d1":
        lad, p = d1_ladder(twin, steps_of(cfg, side), unit)
    elif arm == "d2":
        lad, p = d2_ladder(twin, reach_of(steps_of(cfg, side), len(twin)), unit)
    else:
        raise ValueError("unknown arm %r" % (arm,))
    if lad is None:
        out["why"] = p
        return out
    out.update(arm=lad, live=lad != twin, param=p, why=None if lad != twin else "the arm equals the twin")
    return out


def build_arm(cfg: dict, arm: str):
    """(tables or None, extra patch, info): the lot tables of the live sides, max_lot_base_<side> = 0 on exactly those sides (a lot table needs no cap), and the per-side ladders for the sidecar."""
    import t601_knee_table as KT
    lots, extra, info = {}, {}, {"arm": arm, "sides": {}}
    for sd in SIDES:
        s = side_ladders(cfg, sd, arm)
        info["sides"][sd] = s
        if s["live"]:
            lots[sd] = table_of(s["arm"], KT.TABLE_PAD)
            extra["max_lot_base_%s" % sd] = 0
    info["live"] = sorted(lots)
    if not lots:
        return None, {}, info
    return KT.KneeTables(lots=lots), extra, info


# ----------------------------------------------------------------------------------------------------------------
# the units
# ----------------------------------------------------------------------------------------------------------------
def arm_label(arm: str, name: str) -> str:
    return "%s_%s" % (arm, name)


def arm_path(sym: str, era: str, arm: str, name: str) -> str:
    import t485_reserve as R
    import t508_floor_levers as T8
    d0, d1 = T8.COMMON_ERA[era]
    return R.hist_path(sym, d0, d1, arm=arm_label(arm, name), sub=SUB)


def sidecar_path(doc_path: str) -> str:
    return doc_path + ".t601.json"


def unit_config(sym: str, patch: dict) -> dict:
    """The champion's card config with the candidate's patch and the static twin's ADX switch: the config the twin ran."""
    import t514_lever_tournament as T14
    import t596_static_twin as TW
    cfg = dict(T14.champion_card_config(sym))
    cfg.update(TW.static_patch(patch))
    return cfg


def one(sym: str, era: str, name: str, arm: str, log=print, runner=None) -> str:
    """One run of the arm on one candidate and window; the path of the document, or None for a skipped unit.  `runner(sym, d0, d1, patch, label)` is injectable (the self-test)."""
    import t485_reserve as R
    import t508_floor_levers as T8
    import t596_static_twin as TW
    import t601_knee_table as KT
    names, patches = TW.candidates(sym, N_PER)
    if name not in patches:
        raise SystemExit("[T-601] %s: candidate %s is not among the first %d" % (sym, name, N_PER))
    cfg = unit_config(sym, patches[name])
    tabs, extra, info = build_arm(cfg, arm)
    path = arm_path(sym, era, arm, name)
    side = sidecar_path(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if tabs is None:
        _write_json(side, {"skipped": True, "info": info})
        log("[T-601] %s %s %s %s: SKIPPED (%s)" % (sym, era, name, arm, "; ".join("%s: %s" % (sd, info["sides"][sd]["why"]) for sd in SIDES)))
        return None
    patch = dict(patches[name], **extra)
    ident = R.doc_identity(sym, dict(patch, use_adx_gate=False))
    if R.resume(path, ident, log=log) and os.path.exists(side):
        log("[T-601] %s %s %s %s: the document stands" % (sym, era, name, arm))
        return path
    d0, d1 = T8.COMMON_ERA[era]
    run = runner or (lambda s, a, b, p, lab: R.run_history(s, a, b, log=log, config_patch=p, arm=lab, sub=SUB, static=True))
    with KT.knee_table(tabs) as rep:
        out = run(sym, d0, d1, patch, arm_label(arm, name))
    served = {}
    for (kind, sd, idx), cnt in rep.served.items():
        if kind == "lot":
            served.setdefault(sd, {})[idx] = served.get(sd, {}).get(idx, 0) + cnt
    _write_json(side, {"skipped": False, "info": info, "fingerprint": tabs.fingerprint(), "engines": rep.engines, "fell": dict(rep.fell),
                       "lot_served": {sd: {str(k): v for k, v in sorted(m.items())} for sd, m in served.items()},
                       "max_knee_served": {sd: max(m) for sd, m in served.items()}, "tables": tabs.lots})
    return out


def _write_json(path: str, obj) -> None:
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, sort_keys=True)
    os.replace(tmp, path)


def _read_json(path: str):
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


def child_argv(sym: str, era: str, name: str, arm: str) -> list:
    return [sys.executable, "-u", "-X", "utf8", os.path.abspath(__file__), "--one", sym, era, name, arm]


def unit_list(syms, arms, eras=ERAS, n=N_PER, loader=None) -> list:
    """[(sym, era, name, arm)] in the order the chain runs them: pair, candidate, era, arm."""
    import t596_static_twin as TW
    out = []
    for sym in syms:
        names, _p = TW.candidates(sym, n, loader=loader)
        for nm in names:
            for e in eras:
                for a in arms:
                    out.append((sym, e, nm, a))
    return out


def cmds_text(units) -> str:
    """The chain file: one command per unit, cut at --then (scripts/chain_from_file.py).  Every command resumes by itself, so a stopped chain is started again with the same file."""
    lines = []
    for sym, e, nm, a in units:
        lines.append("python -u -X utf8 scripts/t601_arms.py --one %s %s %s %s" % (sym, e, nm, a))
    return " --then ".join(lines) + "\n"


# ----------------------------------------------------------------------------------------------------------------
# judging: the identity arm and the arm that must have fired
# ----------------------------------------------------------------------------------------------------------------
def cycles_equal(a: list, b: list) -> tuple:
    """(True, '') when the two raw cycle lists agree cycle for cycle (direction, open and close time, profit, levels), else (False, the first difference)."""
    if len(a) != len(b):
        return False, "%d cycles against %d" % (len(a), len(b))
    for i, (x, y) in enumerate(zip(a, b)):
        for k in ("direction", "open_time", "close_time", "levels"):
            if x.get(k) != y.get(k):
                return False, "cycle %d: %s %r against %r" % (i, k, x.get(k), y.get(k))
        if abs((x.get("profit") or 0.0) - (y.get("profit") or 0.0)) > 1e-9:
            return False, "cycle %d: profit %r against %r" % (i, x.get("profit"), y.get("profit"))
    return True, ""


def judge_identity(twin_doc: dict, rule_doc: dict, side_doc: dict) -> list:
    """The identity arm, judged by number: HIT lines only when the table was consulted AND the run equals the twin."""
    ok, why = cycles_equal(twin_doc.get("cycles_raw") or [], rule_doc.get("cycles_raw") or [])
    served = side_doc.get("lot_served") or {}
    n_served = sum(sum(m.values()) for m in served.values())
    return ["%s: the table was consulted (%d lot calls answered from it, sides %s)" % ("HIT " if n_served > 0 else "MISS", n_served, ",".join(sorted(served)) or "none"),
            "%s: the identity arm reproduces the twin cycle for cycle (%d cycles)%s" % ("HIT " if ok else "MISS", len(rule_doc.get("cycles_raw") or []), "" if ok else " - " + why)]


def judge_fired(twin_doc: dict, arm_doc: dict, side_doc: dict) -> list:
    """The profile arm, judged by number: the cycle list differs, and a lot was served at a knee where the table differs from the rule (a number that can only appear if the table fired)."""
    ok, _why = cycles_equal(twin_doc.get("cycles_raw") or [], arm_doc.get("cycles_raw") or [])
    served = side_doc.get("lot_served") or {}
    info = (side_doc.get("info") or {}).get("sides") or {}
    deep = []
    for sd, m in served.items():
        s = info.get(sd) or {}
        tw, ar = s.get("twin") or [], s.get("arm") or []
        for k, cnt in m.items():
            n = int(k)
            if cnt > 0 and 2 <= n <= len(tw) and n <= len(ar) and ar[n - 1] != tw[n - 1]:
                deep.append((sd, n, tw[n - 1], ar[n - 1], cnt))
    deep.sort(key=lambda t: -t[1])
    top = deep[0] if deep else None
    return ["%s: the arm changed the cycle list (%d cycles in the arm against %d in the twin)" % ("HIT " if not ok else "MISS", len(arm_doc.get("cycles_raw") or []), len(twin_doc.get("cycles_raw") or [])),
            "%s: a lot was served at a knee where the table differs from the twin%s" % ("HIT " if top else "MISS", " (deepest: %s knee %d, twin %d -> arm %d hundredths of a lot, %d calls)" % top if top else "")]


def _load_doc(path: str) -> dict:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def pick_mini_unit(syms=("EURCAD", "USDJPY"), era="early", loader=None, builder=None, cfg_of=None) -> tuple:
    """The first candidate (pair order, saved order) for which d1 has a live side: (sym, era, name) or None."""
    import t596_static_twin as TW
    builder = builder or build_arm
    cfg_of = cfg_of or unit_config
    for sym in syms:
        names, patches = TW.candidates(sym, N_PER, loader=loader)
        for nm in names:
            tabs, _x, _i = builder(cfg_of(sym, patches[nm]), "d1")
            if tabs is not None:
                return sym, era, nm
    return None


def mini(log=print, runner=None, loader=None) -> int:
    """THE JUDGED MINI-RUN: one identity run and one d1 run of the same unit, each in its own child; both judged by number.  Writes logs/T601_mini.log (rewritten) and returns 0 only when every line is a HIT."""
    import t596_static_twin as TW
    lines = []
    unit = pick_mini_unit(loader=loader)
    if unit is None:
        lines.append("MISS: no candidate of the frame has a live d1 side")
    else:
        sym, era, nm = unit
        run = runner or (lambda argv: subprocess.call(argv, cwd=ROOT, timeout=CHILD_TIMEOUT_S))
        lines.append("unit: %s %s %s (the first candidate of the frame for which d1 has a live side)" % (sym, era, nm))
        twin_path = TW.path_of(sym, era, nm)
        if not os.path.exists(twin_path):
            lines.append("MISS: the static twin %s does not exist" % os.path.basename(twin_path))
        else:
            twin_doc = _load_doc(twin_path)
            for arm, judge in (("rule", judge_identity), ("d1", judge_fired)):
                code = run(child_argv(sym, era, nm, arm))
                p = arm_path(sym, era, arm, nm)
                if code != 0 or not os.path.exists(p):
                    lines.append("MISS: the %s child ended with code %s and %s" % (arm, code, "a document" if os.path.exists(p) else "no document"))
                    continue
                lines.append("-- %s arm %s" % (arm, os.path.basename(p)))
                lines.extend(judge(twin_doc, _load_doc(p), _read_json(sidecar_path(p))))
    ok = all(not ln.startswith("MISS") for ln in lines) and unit is not None
    lines.append("MINI-RUN JUDGED: %s" % (MINI_OK if ok else "MISSED - the long run does not start"))
    text = "\n".join(lines)
    os.makedirs(os.path.dirname(MINI_LOG), exist_ok=True)
    with io.open(MINI_LOG, "w", encoding="utf-8") as f:
        f.write(text + "\n")
    log(text)
    return 0 if ok else 1


# ----------------------------------------------------------------------------------------------------------------
# the paired comparison and the scored predictions
# ----------------------------------------------------------------------------------------------------------------
def default_unit(twin_doc: dict, arm_doc: dict, sym: str, era: str) -> dict:
    """The numbers of one unit: the hang yardsticks of scripts/t594_lever_paired (days beyond day 180, baskets of a year or more), the yearly ratio, the floor, the trades, all against the twin of the same window."""
    import t594_age_report as AR
    import t594_ceiling_paired as P
    import t594_geometry_hangs as G
    import t594_lever_paired as LP
    win = LP.ERA_WINDOW[era]
    base = G.real_base_of()
    ra, _ea = G.rows_of_doc(arm_doc, dict(base(sym), **(arm_doc.get("config_patch") or {})), sym, "q", win[:4])
    rt, _et = G.rows_of_doc(twin_doc, dict(base(sym), **(twin_doc.get("config_patch") or {})), sym, "f", win[:4])
    ma, mt = LP.real_metric(arm_doc, era), LP.real_metric(twin_doc, era)
    return {"stuck": (LP.stuck_days(ra, G), LP.stuck_days(rt, G)), "blk365": (P.long_blocks(arm_doc, 365), P.long_blocks(twin_doc, 365)),
            "yearly": (ma["yearly"], mt["yearly"]), "income": (ma["income"], mt["income"]), "verdict": AR.tie_verdict(mt["yearly"], ma["yearly"]),
            "floor_ratio": (ma["floor"] / float(mt["floor"])) if mt["floor"] else None, "trades_ratio": (ma["trades"] / float(mt["trades"])) if mt["trades"] else None,
            "changed": not P.same_cycles(arm_doc, twin_doc)}


def compare_units(syms, arms, eras=ERAS, n=N_PER, unit_fn=None, reader=None, loader=None) -> tuple:
    """(units, skipped, missing): one unit per (pair, window, candidate, arm) whose arm document and twin both exist."""
    import t596_static_twin as TW
    unit_fn = unit_fn or default_unit
    reader = reader or _load_doc
    units, skipped, missing = [], [], []
    for sym, e, nm, a in unit_list(syms, arms, eras, n, loader=loader):
        p = arm_path(sym, e, a, nm)
        sc = sidecar_path(p)
        if os.path.exists(sc) and _read_json(sc).get("skipped"):
            skipped.append((sym, e, nm, a, _read_json(sc)["info"]))
            continue
        tp = TW.path_of(sym, e, nm)
        if not (os.path.exists(p) and os.path.exists(tp) and os.path.exists(sc)):
            missing.append((sym, e, nm, a))
            continue
        u = unit_fn(reader(tp), reader(p), sym, e)
        s = _read_json(sc)
        u.update({"sym": sym, "era": e, "name": nm, "arm": a, "live": s["info"]["live"],
                  "mismatch": sum(abs(sum(v["arm"]) - sum(v["twin"])) for v in s["info"]["sides"].values() if v.get("live")), "volume": sum(sum(v["twin"]) for v in s["info"]["sides"].values() if v.get("live"))})
        units.append(u)
    return units, skipped, missing


def _med(v: list):
    v = sorted(x for x in v if x is not None)
    if not v:
        return None
    k = len(v)
    return v[k // 2] if k % 2 else 0.5 * (v[k // 2 - 1] + v[k // 2])


def _share(a: float, b: float):
    return (a / b) if b else None


def arm_summary(units: list, arm: str) -> dict:
    """The numbers the predictions are written in, for the live units of one arm."""
    U = [u for u in units if u["arm"] == arm]
    st = (sum(u["stuck"][0] for u in U), sum(u["stuck"][1] for u in U))
    bk = (sum(u["blk365"][0] for u in U), sum(u["blk365"][1] for u in U))
    won = sum(1 for u in U if u["verdict"] == "win")
    lost = sum(1 for u in U if u["verdict"] == "loss")
    tied = len(U) - won - lost
    cells = {}
    for u in U:
        c = cells.setdefault((u["sym"], u["era"]), [0, 0, 0.0, 0.0])
        c[0] += u["blk365"][0]
        c[1] += u["blk365"][1]
        c[2] += u["stuck"][0]
        c[3] += u["stuck"][1]
    return {"n": len(U), "fired": sum(1 for u in U if u["changed"]), "stuck": st, "stuck_ratio": _share(*st), "blk365": bk, "blk_ratio": _share(*bk), "won": won, "lost": lost, "tied": tied,
            "trades_med": _med([u["trades_ratio"] for u in U]), "floor_med": _med([u["floor_ratio"] for u in U]), "cells": cells,
            "volume_mismatch": _med([_share(u["mismatch"], u["volume"]) for u in U if u["volume"]])}


def score(summary: dict, arm: str) -> list:
    """The predictions of predict_1018profiles, scored by their own text: 'HIT  (n) text: value' per item."""
    s = summary
    out = []

    def item(k, text, ok, val):
        out.append("%s (%d) %s: %s" % ("HIT " if ok else "MISS", k, text, val))

    f = lambda v, spec="%.3f": ("n/a" if v is None else spec % v)       # noqa: E731
    fire = _share(s["fired"], s["n"])
    if arm == "d1":
        item(1, "the arm fires on at least 90 percent of the units", fire is not None and fire >= 0.90, "%s of %d units" % (f(fire, "%.0f%%" if fire is None else "%.0f%%") if fire is None else "%.0f%%" % (100 * fire), s["n"]))
        item(2, "baskets of 365 days or more down by at least 25 percent", s["blk_ratio"] is not None and s["blk_ratio"] <= 0.75, "%d -> %d (x%s)" % (s["blk365"][1], s["blk365"][0], f(s["blk_ratio"], "%.2f")))
        item(3, "days beyond day 180 down by at least 20 percent", s["stuck_ratio"] is not None and s["stuck_ratio"] <= 0.80, "%.0f -> %.0f (x%s)" % (s["stuck"][1], s["stuck"][0], f(s["stuck_ratio"], "%.2f")))
        item(4, "the median trades ratio is at most 1.0", s["trades_med"] is not None and s["trades_med"] <= 1.0, "x%s" % f(s["trades_med"], "%.3f"))
        item(5, "the median floor ratio is at most 1.0", s["floor_med"] is not None and s["floor_med"] <= 1.0, "x%s" % f(s["floor_med"], "%.3f"))
        dec = s["won"] + s["lost"]
        item(6, "the yearly ratio is won by at least 55 percent of the decided units", dec > 0 and s["won"] / float(dec) >= 0.55, "won %d / lost %d / tied %d" % (s["won"], s["lost"], s["tied"]))
    elif arm == "d2":
        item(1, "the arm fires on at least 90 percent of the units", fire is not None and fire >= 0.90, "%s of %d units" % ("n/a" if fire is None else "%.0f%%" % (100 * fire), s["n"]))
        item(2, "the yearly ratio is tied on at least 60 percent of the units", s["n"] > 0 and s["tied"] / float(s["n"]) >= 0.60, "won %d / lost %d / tied %d" % (s["won"], s["lost"], s["tied"]))
        cell_ok = all(abs(c[0] - c[1]) <= 3 for c in s["cells"].values())
        item(3, "days beyond day 180 within plus or minus 10 percent and baskets of 365 days or more within plus or minus 3 per (pair, window) cell",
             s["stuck_ratio"] is not None and 0.90 <= s["stuck_ratio"] <= 1.10 and cell_ok, "days x%s; cells %s" % (f(s["stuck_ratio"], "%.2f"), ", ".join("%s %s %d->%d" % (k[0], k[1], v[1], v[0]) for k, v in sorted(s["cells"].items()))))
        item(4, "the median floor ratio is within 0.9-1.1", s["floor_med"] is not None and 0.9 <= s["floor_med"] <= 1.1, "x%s" % f(s["floor_med"], "%.3f"))
        item(5, "the median trades ratio is within 0.97-1.03", s["trades_med"] is not None and 0.97 <= s["trades_med"] <= 1.03, "x%s" % f(s["trades_med"], "%.3f"))
    return out


def render(units: list, skipped: list, missing: list, arms=("d1", "d2"), when: str = None) -> str:
    when = when or time.strftime("%d.%m.%Y %H:%M")
    L = ["T-601 STEP 2: PER-KNEE LOT PROFILES D1 (constant rebound) AND D2 (barbell) AGAINST THE STATIC TWIN OF THE SAME CANDIDATE AND WINDOW",
         "ПРОИСХОЖДЕНИЕ: written %s (by date) by `python -X utf8 scripts/t601_arms.py --report ...` from the arm documents in logs/t485_hist/t601 (and their .t601.json sidecars) and the static twins in logs/t485_hist/static; "
         "the predictions are those of docs/tasks.yaml T-601 predict_1018profiles (written 18.10 01:30 before any arm ran). STATIC route, local, in-process table injection (scripts/t601_knee_table.py); the lots are integers of 0.01 lot; "
         "nothing here is a measurement of the live EA: the broker-side items are typed UNVERIFIED (T-328: volume_max and the free-margin gate on the per-side route; T-243: no MT5 oracle for a table)." % when, ""]
    for arm in arms:
        s = arm_summary(units, arm)
        L.append("ARM %s: %d live units run, %d skipped (no buildable side), %d missing" % (arm, s["n"], sum(1 for k in skipped if k[3] == arm), sum(1 for k in missing if k[3] == arm)))
        if not s["n"]:
            L.append("  no unit to score")
            L.append("")
            continue
        L.append("  fired %d of %d | days beyond day 180 %.0f -> %.0f | baskets >= 365 days %d -> %d | yearly ratio won %d / lost %d / tied %d | median floor x%s | median trades x%s | median volume mismatch %s"
                 % (s["fired"], s["n"], s["stuck"][1], s["stuck"][0], s["blk365"][1], s["blk365"][0], s["won"], s["lost"], s["tied"],
                    "n/a" if s["floor_med"] is None else "%.3f" % s["floor_med"], "n/a" if s["trades_med"] is None else "%.3f" % s["trades_med"],
                    "n/a" if s["volume_mismatch"] is None else "%.2f%%" % (100 * s["volume_mismatch"])))
        L.extend("  " + x for x in score(s, arm))
        L.append("  %-7s %-5s %-12s %-5s | days>180 twin -> arm | >=365d twin -> arm | yearly ratio twin -> arm | verdict | floor x | trades x | mismatch" % ("pair", "era", "candidate", "sides"))
        for u in sorted((x for x in units if x["arm"] == arm), key=lambda x: (x["sym"], x["era"], x["name"])):
            L.append("  %-7s %-5s %-12s %-5s | %8.0f -> %-8.0f | %5d -> %-5d | %8.3f -> %-8.3f | %-7s | %s | %s | %.1f%%" % (
                u["sym"], u["era"], u["name"], "+".join(x[0] for x in u["live"]), u["stuck"][1], u["stuck"][0], u["blk365"][1], u["blk365"][0], u["yearly"][1], u["yearly"][0], u["verdict"],
                "n/a" if u["floor_ratio"] is None else "%.2f" % u["floor_ratio"], "n/a" if u["trades_ratio"] is None else "%.3f" % u["trades_ratio"], 100.0 * (u["mismatch"] / float(u["volume"]) if u["volume"] else 0.0)))
        L.append("")
    if skipped:
        L.append("SKIPPED UNITS (no buildable side): " + "; ".join("%s %s %s %s" % k[:4] for k in skipped))
    if missing:
        L.append("MISSING (a document or its twin does not exist yet): %d units" % len(missing))
    return "\n".join(L)


def status(syms, arms, eras=ERAS, log=print, n=N_PER, loader=None) -> dict:
    import t596_static_twin as TW
    st = {"done": 0, "skipped": 0, "todo": 0, "no_twin": 0}
    for sym, e, nm, a in unit_list(syms, arms, eras, n, loader=loader):
        p = arm_path(sym, e, a, nm)
        sc = sidecar_path(p)
        if not os.path.exists(TW.path_of(sym, e, nm)):
            st["no_twin"] += 1
        elif os.path.exists(sc) and _read_json(sc).get("skipped"):
            st["skipped"] += 1
        elif os.path.exists(p) and os.path.exists(sc):
            st["done"] += 1
        else:
            st["todo"] += 1
    log("[T-601] status %s arms %s: %s" % (",".join(syms), ",".join(arms), st))
    return st


# ----------------------------------------------------------------------------------------------------------------
def self_test() -> int:
    import tempfile
    import t601_knee_table as KT
    bad = []

    def check(cond, msg):
        if not cond:
            bad.append(msg)

    steps = {n: 20 + 3 * n for n in range(2, 16)}
    reach = reach_of(steps, 15)
    check(reach[1] == 0 and reach[2] == 26 and reach[3] == 26 + 29, "reach_of sums the steps from knee 2: %r" % reach[:4])
    twin = [1, 1, 1, 1, 1, 1, 2, 2, 2, 3, 3, 4, 4, 5, 7]                       # integers of 0.01 lot, unit 1
    # d1: the total is the twin's, every knee at least one unit, the first knee is the twin's, the head is flat, the tail is heavier than the twin's
    lad, R = d1_ladder(twin, steps, 1)
    check(lad is not None and sum(lad) == sum(twin) and len(lad) == len(twin), "d1 keeps the twin's total volume: %r" % (lad,))
    check(lad is not None and lad[0] == twin[0] and min(lad) >= 1, "d1 keeps the first lot and the floor of one first lot")
    check(lad is not None and lad[-1] > twin[-1] and lad[1] == 1, "d1 is back-loaded (the last knee heavier, the head flat): %r" % (lad,))
    # the rebound is constant where the floor does not bind: R_n = S(n-1) (R + step(n)) / (S(n-1) + l(n)) stays within the rounding of the integers
    if lad is not None:
        # the constant-rebound law lot(n) = S(n-1) x step(n) / R on a twin in finer units (x10), where the integers cannot hide a wrong S(n-1): every unfloored knee but the last (which carries the residual) within half a unit
        tw10 = [10 * x for x in twin]
        l10, r10 = d1_ladder(tw10, steps, 10)
        s_acc, laws = l10[0], []
        for n in range(2, len(l10)):
            if l10[n - 1] > 10:
                laws.append(abs(l10[n - 1] - s_acc * steps[n] / r10) <= 0.5 + 1e-9)
            s_acc += l10[n - 1]
        check(l10 is not None and sum(l10) == sum(tw10) and len(laws) >= 3 and all(laws), "d1: lot(n) = S(n-1) x step(n) / R at the unfloored knees: %r" % (laws,))
    flat, why = d1_ladder([1] * 15, steps, 1)
    check(flat is None and why == "flat twin", "d1 refuses a flat twin: %r" % (why,))
    check(d1_ladder([2] + twin[1:], steps, 1)[1] == "the twin's first lot is not the config's", "d1 refuses a ladder whose first lot is not the config's")
    check(d1_ladder([1, 2], steps, 1)[0] is None, "d1 refuses fewer than three knees")
    # d1 on a coarser first lot: the floor is the unit, not 1
    lad3, _r3 = d1_ladder([3, 3, 3, 6, 6, 9, 9, 12, 15, 15, 21], {n: 25 for n in range(2, 12)}, 3)
    check(lad3 is not None and min(lad3) >= 3 and sum(lad3) == 102, "d1 floor is the first lot (3): %r" % (lad3,))
    # d2: the total is the twin's, knee 7 loses its half, knees 4 and 11 gain it, the reach-weighted volume is kept within one integer's reach
    tw2 = [1, 1, 1, 1, 1, 1, 8, 2, 2, 3, 3, 4, 4, 5, 7]
    l2, h = d2_ladder(tw2, reach, 1)
    check(l2 is not None and h == 4 and sum(l2) == sum(tw2), "d2 keeps the total and moves floor(lot7/2): %r h=%r" % (l2, h))
    check(l2 is not None and l2[KNEE_MID - 1] == 4 and l2[KNEE_FROM - 1] > tw2[KNEE_FROM - 1] and l2[KNEE_TO - 1] > tw2[KNEE_TO - 1], "d2 takes from knee 7 and gives to knees 4 and 11: %r" % (l2,))
    if l2 is not None:
        w0 = sum(x * reach[i + 1] for i, x in enumerate(tw2))
        w1 = sum(x * reach[i + 1] for i, x in enumerate(l2))
        check(abs(w1 - w0) <= 0.5 * (reach[KNEE_TO] - reach[KNEE_FROM]) + 1, "d2 keeps the reach-weighted volume to within half an integer's weight span: %r vs %r" % (w1, w0))
        check(all(l2[i] == tw2[i] for i in range(len(tw2)) if i not in (KNEE_FROM - 1, KNEE_MID - 1, KNEE_TO - 1)), "d2 touches only knees 4, 7 and 11")
    l_two, h_two = d2_ladder(twin, reach, 1)
    check(l_two is not None and h_two == 1 and l_two[KNEE_MID - 1] == 1, "d2 with lot 2 at knee 7 moves one unit and leaves one first lot: %r" % (l_two,))
    check(d2_ladder([1] * 15, reach, 1)[0] is None and d2_ladder([1] * 10, reach_of(steps, 10), 1)[0] is None, "d2 refuses a flat head and a ladder under 11 knees")
    check(d2_ladder([1] * 9 + [8], reach, 1) == (None, "fewer than 11 knees"), "d2 refuses a twin of 10 knees even when the reach list is longer")
    check(d2_ladder(tw2, reach, 5)[0] is None, "d2 refuses when the remaining lot would fall under one (coarse) first lot")
    # table_of: multiples of the first lot, index 0 and 1 are 1.0, padded
    tab = table_of([2, 2, 4, 6], 3)
    check(tab[:5] == [1.0, 1.0, 1.0, 2.0, 3.0] and len(tab) == 4 + 3 + 1 + 0 and tab[-1] == 3.0, "table_of: multiples, padded to N + pad: %r" % (tab,))
    # the whole tables go through the injector's own validation
    try:
        KT.KneeTables(lots={"buy": table_of(lad or twin, KT.TABLE_PAD)})
    except KT.Refusal as e:
        check(False, "the d1 table is refused by the injector: %s" % e)
    # build_arm: the live sides get a table and a zero cap, the others nothing
    cfg = {"lots_base_buy": 0.01, "lots_base_sell": 0.01, "max_open_orders_base_buy": 15, "max_open_orders_base_sell": 15, "mult_start_base_buy": 3, "mult_start_base_sell": 3,
           "multi_lots_factor_base_buy": 1.4, "multi_lots_factor_base_sell": 1.4, "grid_step_base_pips_buy": 25, "grid_step_base_pips_sell": 25, "grid_level_base_buy": 6, "grid_level_base_sell": 6,
           "grid_add_pips_base_buy": 1, "grid_add_pips_base_sell": 1, "max_lot_base_buy": 0, "max_lot_base_sell": 0, "mult_stop_base_buy": 0, "mult_stop_base_sell": 0}
    tabs, extra, info = build_arm(cfg, "rule")
    check(tabs is not None and info["live"] == ["buy", "sell"] and extra == {"max_lot_base_buy": 0, "max_lot_base_sell": 0}, "the identity arm is live on both sides with the cap off: %r %r" % (info["live"], extra))
    check(all(info["sides"][sd]["arm"] == info["sides"][sd]["twin"] for sd in SIDES), "the identity arm's ladder is the twin's")
    flat_cfg = dict(cfg, mult_start_base_buy=99, multi_lots_factor_base_buy=1.0)
    t_flat, x_flat, i_flat = build_arm(flat_cfg, "d1")
    check(i_flat["sides"]["buy"]["live"] is False and i_flat["sides"]["buy"]["why"] == "flat twin" and "max_lot_base_buy" not in x_flat, "a flat side stays the twin's and keeps its cap: %r %r" % (i_flat["sides"]["buy"]["why"], x_flat))
    check(build_arm(dict(flat_cfg, mult_start_base_sell=99, multi_lots_factor_base_sell=1.0), "d1")[0] is None, "both sides flat: no table (the unit is skipped)")
    try:
        side_ladders(cfg, "buy", "nope")
        check(False, "an unknown arm is refused")
    except ValueError:
        pass
    # an arm that EQUALS the twin (d1 applied to its own output is a fixed point) is not live: no table, no zero cap, the unit is skipped
    if lad is not None:
        fix, _rfix = d1_ladder(lad, steps, 1)
        check(fix == lad, "d1 is idempotent on its own output (the fixed point the next check needs): %r vs %r" % (fix, lad))
        g = globals()
        saved = (g["lot_units"], g["first_unit"], g["steps_of"])
        g["lot_units"], g["first_unit"], g["steps_of"] = (lambda c, sd: list(lad)), (lambda c, sd: 1), (lambda c, sd: steps)
        try:
            s_fix = side_ladders({}, "buy", "d1")
            t_fix, x_fix, i_fix = build_arm({}, "d1")
        finally:
            g["lot_units"], g["first_unit"], g["steps_of"] = saved
        check(s_fix["live"] is False and s_fix["why"] == "the arm equals the twin" and s_fix["arm"] == lad, "an arm equal to the twin is not live: %r" % ({k: s_fix[k] for k in ("live", "why")},))
        check(t_fix is None and x_fix == {} and i_fix["live"] == [], "build_arm installs no table and no zero cap for an arm equal to the twin: %r %r" % (x_fix, i_fix["live"]))
    # the judging of the identity arm and of a fired arm
    mk = lambda profits: [{"direction": 1, "open_time": "t%d" % i, "close_time": "u%d" % i, "levels": 2, "profit": p} for i, p in enumerate(profits)]     # noqa: E731
    same, diff = {"cycles_raw": mk([1.0, 2.0])}, {"cycles_raw": mk([1.0, 2.5])}
    served = {"lot_served": {"buy": {"2": 4, "5": 3}}, "info": {"sides": {"buy": {"twin": [1, 1, 1, 1, 2], "arm": [1, 2, 1, 1, 3]}}}}
    check(all(x.startswith("HIT") for x in judge_identity(same, same, served)), "the identity arm that equals the twin and was consulted is HIT: %r" % judge_identity(same, same, served))
    check(any(x.startswith("MISS") for x in judge_identity(same, diff, served)), "an identity arm that differs from the twin is MISS")
    check(judge_identity(same, same, {"lot_served": {}})[0].startswith("MISS"), "an identity arm whose table was never consulted is MISS")
    jf = judge_fired(same, diff, served)
    check(all(x.startswith("HIT") for x in jf) and "deepest: buy knee 5, twin 2 -> arm 3" in jf[1], "a fired arm with a lot served where the table differs is HIT, deepest knee named: %r" % jf)
    check(judge_fired(same, same, served)[0].startswith("MISS"), "a d1 run that equals the twin did not fire")
    check(judge_fired(same, diff, {"lot_served": {"buy": {"3": 5}}, "info": served["info"]})[1].startswith("MISS"), "a lot served only at knees where the table equals the twin is MISS")
    # cycles_equal names the first difference
    check(cycles_equal(mk([1.0]), mk([1.0, 2.0])) == (False, "1 cycles against 2"), "cycles_equal: counts first")
    check(cycles_equal(mk([1.0, 2.0]), mk([1.0, 2.0000000001]))[0], "cycles_equal: a profit difference under 1e-9 is the same")
    check("profit" in cycles_equal(mk([1.0, 2.0]), mk([1.0, 2.1]))[1], "cycles_equal names the profit")
    # the chain file and the unit order
    fake = lambda sym: {"chosen": ["champion", "noop", "f_aa", "f_bb", "f_cc"], "patch": {"f_aa": {}, "f_bb": {}, "f_cc": {}}}      # noqa: E731
    ul = unit_list(["EURCAD"], ("d1", "d2"), eras=("early", "mid"), n=2, loader=fake)
    check(ul == [("EURCAD", "early", "f_aa", "d1"), ("EURCAD", "early", "f_aa", "d2"), ("EURCAD", "mid", "f_aa", "d1"), ("EURCAD", "mid", "f_aa", "d2"),
                 ("EURCAD", "early", "f_bb", "d1"), ("EURCAD", "early", "f_bb", "d2"), ("EURCAD", "mid", "f_bb", "d1"), ("EURCAD", "mid", "f_bb", "d2")], "unit order: candidate, era, arm: %r" % (ul,))
    ct = cmds_text(ul[:2])
    check(ct == "python -u -X utf8 scripts/t601_arms.py --one EURCAD early f_aa d1 --then python -u -X utf8 scripts/t601_arms.py --one EURCAD early f_aa d2\n", "the chain file: one --one per unit cut at --then: %r" % ct)
    # the paired summary and the scoring by the prediction's own text
    U = lambda **k: dict({"sym": "EURCAD", "era": "early", "name": "f_aa", "arm": "d1", "stuck": (60.0, 100.0), "blk365": (3, 5), "yearly": (1.0, 0.9), "verdict": "win", "floor_ratio": 0.9,
                         "trades_ratio": 0.98, "changed": True, "live": ["buy"], "mismatch": 1, "volume": 100}, **k)     # noqa: E731
    units = [U(), U(name="f_bb", verdict="loss", stuck=(70.0, 100.0), blk365=(2, 5)), U(name="f_cc", verdict="tie", changed=False, stuck=(100.0, 100.0), blk365=(5, 5)),
             U(arm="d2", name="f_aa", verdict="tie", stuck=(100.0, 100.0), blk365=(5, 5), floor_ratio=1.0, trades_ratio=1.0)]
    s1, s2 = arm_summary(units, "d1"), arm_summary(units, "d2")
    check(s1["n"] == 3 and s1["fired"] == 2 and s1["stuck"] == (230.0, 300.0) and s1["blk365"] == (10, 15) and (s1["won"], s1["lost"], s1["tied"]) == (1, 1, 1), "arm_summary d1: %r" % (s1,))
    check(abs(s1["blk_ratio"] - 10 / 15.0) < 1e-12 and abs(s1["stuck_ratio"] - 230 / 300.0) < 1e-12 and s1["floor_med"] == 0.9, "arm_summary ratios")
    sc1 = score(s1, "d1")
    check(len(sc1) == 6 and sc1[0].startswith("MISS (1)") and sc1[1].startswith("HIT  (2)") and sc1[2].startswith("HIT  (3)") and sc1[3].startswith("HIT  (4)") and sc1[4].startswith("HIT  (5)") and sc1[5].startswith("MISS (6)"),
          "d1 scored by its own text (fires 67 percent: miss; blocks x0.67 hit; days x0.77 hit; trades hit; floor hit; won 1 of 2 decided: miss): %r" % (sc1,))
    sc2 = score(s2, "d2")
    check(len(sc2) == 5 and sc2[0].startswith("HIT ") and all(x.startswith("HIT") for x in sc2), "d2 scored: all inside the bands on the tied unit: %r" % (sc2,))
    # the boundaries of the predictions' own text (a threshold moved by a hair must flip a line): d1 (2) <= 0.75, (3) <= 0.80, (4) <= 1.0, (5) <= 1.0, (6) won share >= 0.55; (1) fires >= 0.90
    base = {"n": 20, "fired": 18, "blk_ratio": 0.75, "blk365": (15, 20), "stuck_ratio": 0.80, "stuck": (80.0, 100.0), "trades_med": 1.0, "floor_med": 1.0, "won": 11, "lost": 9, "tied": 0, "cells": {}}
    on = score(base, "d1")
    check(all(x.startswith("HIT") for x in on), "d1 on every boundary value is HIT: %r" % (on,))
    for key, val, idx in (("fired", 17, 0), ("blk_ratio", 0.7501, 1), ("stuck_ratio", 0.8001, 2), ("trades_med", 1.0001, 3), ("floor_med", 1.0001, 4), ("won", 10, 5)):
        off = score(dict(base, **{key: val}), "d1")
        check(off[idx].startswith("MISS") and sum(1 for x in off if x.startswith("MISS")) == 1, "d1 item %d flips alone when %s = %r: %r" % (idx + 1, key, val, off))
    check(score(dict(base, won=0, lost=0, tied=20), "d1")[5].startswith("MISS"), "d1 (6) with no decided unit is MISS")
    # d2: (1) fires >= 0.90, (2) tied >= 0.60, (3) days 0.90-1.10 and every cell within 3 baskets, (4) floor 0.9-1.1, (5) trades 0.97-1.03
    b2 = {"n": 20, "fired": 18, "stuck_ratio": 0.90, "floor_med": 0.9, "trades_med": 0.97, "won": 4, "lost": 4, "tied": 12, "cells": {("EURCAD", "early"): [8, 5, 100.0, 100.0]}}
    on2 = score(b2, "d2")
    check(all(x.startswith("HIT") for x in on2), "d2 on every boundary value is HIT: %r" % (on2,))
    for key, val, idx in (("fired", 17, 0), ("tied", 11, 1), ("stuck_ratio", 0.8999, 2), ("stuck_ratio", 1.1001, 2), ("floor_med", 0.8999, 3), ("floor_med", 1.1001, 3), ("trades_med", 0.9699, 4), ("trades_med", 1.0301, 4)):
        off = score(dict(b2, **{key: val}), "d2")
        check(off[idx].startswith("MISS") and sum(1 for x in off if x.startswith("MISS")) == 1, "d2 item %d flips alone when %s = %r: %r" % (idx + 1, key, val, off))
    check(score(dict(b2, cells={("EURCAD", "early"): [9, 5, 100.0, 100.0]}), "d2")[2].startswith("MISS"), "d2 (3) fails when one cell moves by more than 3 baskets")
    txt = render(units, [], [("EURCAD", "mid", "f_aa", "d1")], when="01.01.2026 00:00")
    check("ПРОИСХОЖДЕНИЕ" in txt and "ARM d1: 3 live units run" in txt and "1 missing" in txt and "ARM d2: 1 live units run" in txt, "the report names its origin and the counts")
    # compare_units on injected documents, skipped and missing units, sidecars
    with tempfile.TemporaryDirectory() as td:
        global SUB
        old_sub = SUB
        try:
            import t485_reserve as R
            import t596_static_twin as TW
            real_hp = R.hist_path
            R.hist_path = lambda sym, d0, d1, arm="", sub="": os.path.join(td, sub or "x", "%s_%s_%s_%s.json.gz" % (sym, arm, d0, d1))
            for sub_name in (SUB, TW.SUB):
                os.makedirs(os.path.join(td, sub_name), exist_ok=True)
            for nm in ("f_aa", "f_bb"):
                for e in ("early",):
                    for p in (TW.path_of("EURCAD", e, nm),):
                        with gzip.open(p, "wt", encoding="utf-8") as f:
                            json.dump({"cycles_raw": mk([1.0])}, f)
            pa = arm_path("EURCAD", "early", "d1", "f_aa")
            with gzip.open(pa, "wt", encoding="utf-8") as f:
                json.dump({"cycles_raw": mk([2.0])}, f)
            _write_json(sidecar_path(pa), {"skipped": False, "info": {"live": ["buy"], "sides": {"buy": {"live": True, "twin": [1, 2], "arm": [1, 2]}}}})
            _write_json(sidecar_path(arm_path("EURCAD", "early", "d1", "f_bb")), {"skipped": True, "info": {"live": [], "sides": {}}})
            fu = lambda tw, ar, sym, e: {"stuck": (1.0, 2.0), "blk365": (0, 1), "yearly": (1.0, 1.0), "verdict": "tie", "floor_ratio": 1.0, "trades_ratio": 1.0, "changed": True}     # noqa: E731
            un, sk, ms = compare_units(["EURCAD"], ("d1",), eras=("early",), n=2, unit_fn=fu, loader=fake)
            check(len(un) == 1 and un[0]["name"] == "f_aa" and un[0]["live"] == ["buy"] and len(sk) == 1 and sk[0][2] == "f_bb" and not ms, "compare_units: one unit, one skipped, none missing: %r %r %r" % (len(un), len(sk), ms))
            os.remove(sidecar_path(pa))
            un2, sk2, ms2 = compare_units(["EURCAD"], ("d1",), eras=("early",), n=2, unit_fn=fu, loader=fake)
            check(not un2 and len(ms2) == 1, "an arm document without its sidecar is MISSING, not scored: %r" % (ms2,))
            st = status(["EURCAD"], ("d1",), eras=("early",), log=lambda *a: None, n=2, loader=fake)
            check(st == {"done": 0, "skipped": 1, "todo": 1, "no_twin": 0}, "status counts the skipped and the unfinished unit: %r" % (st,))
        finally:
            R.hist_path = real_hp
            SUB = old_sub
    # the injected run of one(): the tables are installed while the runner runs and restored after it; a skipped unit writes a sidecar without running
    from python_bridge.engine import tiers
    seen = {}
    with tempfile.TemporaryDirectory() as td:
        import t485_reserve as R
        import t596_static_twin as TW
        import t601_arms as ME
        real_hp, real_cands, real_cfg = R.hist_path, TW.candidates, ME.unit_config
        real_resume, real_ident = R.resume, R.doc_identity
        try:
            R.hist_path = lambda sym, d0, d1, arm="", sub="": os.path.join(td, sub or "x", "%s_%s_%s_%s.json.gz" % (sym, arm, d0, d1))
            R.resume = lambda path, want, log=print: False
            R.doc_identity = lambda sym, patch=None: {"catalog": "c", "run_id": "r", "config_patch": patch or {}}
            TW.candidates = lambda sym, n, loader=None: (["f_aa"], {"f_aa": {"mult_start_base_buy": 3}})
            ME.unit_config = lambda sym, patch: dict(cfg)

            def runner(sym, d0, d1, patch, lab):
                seen["lm_swapped"] = tiers.lot_multiplier.__name__ != "lot_multiplier" or tiers.lot_multiplier.__module__ != tiers.__name__
                seen["patch"], seen["label"] = patch, lab
                s = type("S", (), {})()
                s.lots, s.max_lot, s.max_open_orders, s.gap_control = 0.01, 0.0, 15, "op_stop"
                return "doc"
            orig = tiers.lot_multiplier
            try:
                ME.one("EURCAD", "early", "f_aa", "d1", log=lambda *a: None, runner=runner)
            except KT.Refusal:
                pass                                                             # the runner built no engine inside the block: the injector refuses, which is exactly its post-run check
            check(tiers.lot_multiplier is orig, "the injector restores tiers.lot_multiplier after the run (even after a refusal)")
            check(seen.get("label") == "d1_f_aa" and seen.get("patch", {}).get("max_lot_base_buy") == 0 and seen["patch"].get("mult_start_base_buy") == 3, "the runner gets the candidate's patch plus the zero cap and the arm label: %r" % (seen,))
            ME.unit_config = lambda sym, patch: dict(cfg, mult_start_base_buy=99, multi_lots_factor_base_buy=1.0, mult_start_base_sell=99, multi_lots_factor_base_sell=1.0)
            seen.clear()
            r = ME.one("EURCAD", "early", "f_aa", "d1", log=lambda *a: None, runner=runner)
            sc = sidecar_path(arm_path("EURCAD", "early", "d1", "f_aa"))
            check(r is None and not seen and _read_json(sc).get("skipped") is True, "a unit with no buildable side is skipped without running")
        finally:
            R.hist_path, TW.candidates, ME.unit_config = real_hp, real_cands, real_cfg
            R.resume, R.doc_identity = real_resume, real_ident
    # the mini-run's choice of unit and its verdict line
    fake_cfg = lambda sym, patch: dict(cfg, **patch)                                   # noqa: E731
    pick = pick_mini_unit(syms=("EURCAD",), loader=lambda s: {"chosen": ["champion", "f_flat", "f_live"], "patch": {"f_flat": {"mult_start_base_buy": 99, "multi_lots_factor_base_buy": 1.0, "mult_start_base_sell": 99, "multi_lots_factor_base_sell": 1.0}, "f_live": {}}},
                          cfg_of=fake_cfg)
    check(pick == ("EURCAD", "early", "f_live"), "the mini-run takes the first candidate with a live d1 side: %r" % (pick,))
    if bad:
        for m in bad:
            print("t601_arms self-test FAILED: " + m)
        return 1
    print("self-test t601_arms: OK (d1 total / floor / back-loading / constant rebound, d2 total / only knees 4-7-11 / refusals, tables through the injector, live sides and zero cap, identity and fired judging, chain file, paired summary scored by the prediction's text, compare_units with skipped and missing, one() with an injected runner and a skipped unit, mini-run unit choice)")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--mini", action="store_true", help="the judged mini-run (identity arm, then one d1 unit); writes logs/T601_mini.log")
    ap.add_argument("--one", nargs=4, metavar=("SYM", "ERA", "NAME", "ARM"))
    ap.add_argument("--cmds", metavar="SYMS", help="the chain file text for these pairs")
    ap.add_argument("--status", metavar="SYMS")
    ap.add_argument("--report", metavar="SYMS")
    ap.add_argument("--arms", default="d1,d2")
    ap.add_argument("--eras", default=",".join(ERAS))
    ap.add_argument("--write", default=None)
    return ap


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    arms = tuple(x for x in a.arms.split(",") if x)
    eras = tuple(x for x in a.eras.split(",") if x)
    if a.self_test:
        return self_test()
    if a.mini:
        return mini()
    if a.one:
        sym, era, name, arm = a.one
        if arm not in ARMS or era not in ERAS:
            raise SystemExit("[T-601] arm %r / era %r not known" % (arm, era))
        one(sym, era, name, arm)
        return 0
    if a.cmds:
        text = cmds_text(unit_list(a.cmds.split(","), arms, eras))
        if a.write:
            with io.open(a.write, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            print("[T-601] chain file %s: %d commands" % (a.write, text.count("--one")))
        else:
            sys.stdout.write(text)
        return 0
    if a.status:
        status(a.status.split(","), arms, eras)
        return 0
    if a.report:
        units, skipped, missing = compare_units(a.report.split(","), arms, eras)
        text = render(units, skipped, missing, arms)
        if a.write:
            with io.open(a.write, "w", encoding="utf-8", newline="\n") as f:
                f.write(text + "\n")
            print("[T-601] report written: %s" % a.write)
        else:
            print(text)
        return 0
    build_parser().print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
