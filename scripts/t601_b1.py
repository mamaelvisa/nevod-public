"""T-601 / B1: THE UNCAPPED SHORT LADDER AT MATCHED VOLUME, STATIC (arm A1 of docs/reports/T599_white_spots.txt, B1; the operator's word 'ставим' of 18.10.2026).

What. The champion-derived cap of a candidate (max_lot_base) clips the lot of every knee past some knee c.  The arm switches the cap OFF (max_lot_base = 0, the community's dominant value) and cuts the ladder to K' knees
(max_open_orders_base = K'), K' being the LARGEST knee count for which the uncapped ladder's accumulated lot does not exceed the twin's accumulated lot (matched volume, never above it).  One config patch per side,
no injector: the engine runs it as written.  A side where the cap never binds, or where no K' of at least 2 lies below the twin's ceiling, keeps the twin's rule; a unit with no such side is SKIPPED and said so.
A side whose cap binds at a knee c at or beyond K' is labelled `existing`: its first K' knees are the capped ladder's own, so the arm is the twin with a ceiling of K' knees (an old T-594 ceiling document); `new`
where the cap clips inside the first K' knees.

The arm documents land in logs/t485_hist/t601b beside a sidecar `<document>.t601.json`; the twins are the static documents of T-596 (logs/t485_hist/static), the same ones the profiles of scripts/t601_arms.py use.
This script imports scripts/t601_arms.py and does not edit it (the chain of the profiles imports it on every run).  The prediction is in docs/tasks.yaml T-601 (predict_1018b1, written before this script existed).

    python -X utf8 scripts/t601_b1.py --mini                       # the judged mini-run: one unit, judged by number; writes logs/T601_b1_mini.log
    python -X utf8 scripts/t601_b1.py --one EURCAD early f_13b857df
    python -X utf8 scripts/t601_b1.py --cmds EURCAD,USDJPY --write logs/T601_b1_cmds.txt
    python -X utf8 scripts/t601_b1.py --status EURCAD,USDJPY
    python -X utf8 scripts/t601_b1.py --report EURCAD,USDJPY --write docs/reports/T601_b1_uncapped.txt
    python -X utf8 scripts/t601_b1.py --self-test
"""
# table:ok - the rows are paired unit by unit against the static twin of the same candidate and window and carry the numerator (income), the denominator (the piggy floor) and the trades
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

import t601_arms as A  # noqa: E402

SUB = "t601b"
ARM = "b1"
MINI_LOG = os.path.join(ROOT, "logs", "T601_b1_mini.log")
MINI_OK = "ALL HIT"


# ----------------------------------------------------------------------------------------------------------------
# the arm: a pure function of the candidate's config
# ----------------------------------------------------------------------------------------------------------------
def repair_side(cfg: dict, side: str, k: int) -> dict:
    """The fields that lowering the ladder ceiling of ONE side to k forces, the least way (scripts/t594_ceiling_corpus.repair_changes does the same for both sides at once): the ceiling itself, a lot-multiplier stop above k cut
    to k, a second-tier start (grid or lot) above k switched off (0), a lot-multiplier start above k cut to k.  Values come from the config the twin ran, so a drawn value equal to the repaired one is not dropped."""
    s = "_" + side
    ch = {"max_open_orders_base" + s: k}
    if (cfg.get("mult_stop_base" + s) or 0) > k:
        ch["mult_stop_base" + s] = k
    for f in ("grid_level2_start_base", "multi_lots_level2_start_base"):
        if (cfg.get(f + s) or 0) > k:
            ch[f + s] = 0
    if (cfg.get("mult_start_base" + s) or 0) > k:
        ch["mult_start_base" + s] = k
    return ch


def validate_cfg(cfg: dict) -> list:
    """validate() messages of the SupervisorConfig the run would build from this config dict ([] = valid).  Injectable for the self-test: the module attribute VALIDATE."""
    import dataclasses
    from python_bridge.config import SupervisorConfig
    names = {f.name for f in dataclasses.fields(SupervisorConfig)}
    return list(SupervisorConfig(symbol=cfg.get("symbol", "EURCAD"), **{k: v for k, v in cfg.items() if k in names and k != "symbol"}).validate())


VALIDATE = validate_cfg


def side_b1(cfg: dict, side: str) -> dict:
    """The B1 patch of one side: {'twin', 'uncapped', 'live', 'why', 'k', 'mismatch', 'cap_knee', 'class'}.  K' = the largest knee count (2 .. N-1) whose uncapped accumulated lot does not exceed the twin's."""
    twin = A.lot_units(cfg, side)
    unc = A.lot_units(dict(cfg, **{"max_lot_base_%s" % side: 0}), side)
    out = {"twin": twin, "uncapped": unc, "live": False, "why": None, "k": None, "mismatch": None, "cap_knee": None, "class": None, "repair": {}, "repair_shifts_ladder": False}
    if unc == twin:
        out["why"] = "the cap never binds"
        return out
    out["cap_knee"] = next(i + 1 for i, (x, y) in enumerate(zip(twin, unc)) if x != y)
    total, acc, k = sum(twin), 0, 0
    for i, x in enumerate(unc):
        if acc + x > total:
            break
        acc += x
        k = i + 1
    if k < 2:
        out["why"] = "no K' of at least 2 fits the twin's volume"
        return out
    # the ceiling travels with the least repair of the coupled tier fields; the ladder the REPAIRED config really has is read back (a mult_start above k cut to k moves the lot of the last knee: printed apart, as in T-594)
    rep = repair_side(cfg, side, k)
    cfg2 = dict(cfg, **{"max_lot_base_%s" % side: 0}, **rep)
    bad = VALIDATE(cfg2)
    if bad:
        out["why"] = "invalid after the repair: %s" % "; ".join(bad)[:240]
        return out
    real = list(A.lot_units(cfg2, side))[:k]
    if sum(real) > total:
        out["why"] = "the repair of the tier fields raises the volume above the twin's"
        return out
    out.update(live=True, k=k, mismatch=sum(real) / float(total) - 1.0, repair=rep, repair_shifts_ladder=(list(real) != list(unc[:k])), **{"class": "new" if out["cap_knee"] <= k else "existing"})
    return out


def build_b1(cfg: dict):
    """(extra patch, info): max_lot_base_<side> = 0 and max_open_orders_base_<side> = K' for every live side."""
    extra, info = {}, {"arm": ARM, "sides": {}}
    for sd in A.SIDES:
        s = side_b1(cfg, sd)
        info["sides"][sd] = s
        if s["live"]:
            extra["max_lot_base_%s" % sd] = 0
            extra.update(s["repair"])
    info["live"] = sorted(sd for sd in A.SIDES if info["sides"][sd]["live"])
    return extra, info


# ----------------------------------------------------------------------------------------------------------------
# the units
# ----------------------------------------------------------------------------------------------------------------
def arm_label(name: str) -> str:
    return "%s_%s" % (ARM, name)


def arm_path(sym: str, era: str, name: str) -> str:
    import t485_reserve as R
    import t508_floor_levers as T8
    d0, d1 = T8.COMMON_ERA[era]
    return R.hist_path(sym, d0, d1, arm=arm_label(name), sub=SUB)


def one(sym: str, era: str, name: str, log=print, runner=None) -> str:
    """One run of the B1 arm on one candidate and window; the path of the document, or None for a skipped unit.  `runner(sym, d0, d1, patch, label)` is injectable (the self-test)."""
    import t485_reserve as R
    import t508_floor_levers as T8
    import t596_static_twin as TW
    names, patches = TW.candidates(sym, A.N_PER)
    if name not in patches:
        raise SystemExit("[T-601/B1] %s: candidate %s is not among the first %d" % (sym, name, A.N_PER))
    cfg = A.unit_config(sym, patches[name])
    extra, info = build_b1(cfg)
    path = arm_path(sym, era, name)
    side = A.sidecar_path(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if not extra:
        A._write_json(side, {"skipped": True, "info": info})
        log("[T-601/B1] %s %s %s: SKIPPED (%s)" % (sym, era, name, "; ".join("%s: %s" % (sd, info["sides"][sd]["why"]) for sd in A.SIDES)))
        return None
    patch = dict(patches[name], **extra)
    ident = R.doc_identity(sym, dict(patch, use_adx_gate=False))
    if R.resume(path, ident, log=log) and os.path.exists(side):
        log("[T-601/B1] %s %s %s: the document stands" % (sym, era, name))
        return path
    d0, d1 = T8.COMMON_ERA[era]
    run = runner or (lambda s, a, b, p, lab: R.run_history(s, a, b, log=log, config_patch=p, arm=lab, sub=SUB, static=True))
    out = run(sym, d0, d1, patch, arm_label(name))
    A._write_json(side, {"skipped": False, "info": info, "patch": extra})
    return out


def child_argv(sym: str, era: str, name: str) -> list:
    return [sys.executable, "-u", "-X", "utf8", os.path.abspath(__file__), "--one", sym, era, name]


def unit_list(syms, eras=A.ERAS, n=A.N_PER, loader=None) -> list:
    """[(sym, era, name)] in the chain's order: pair, candidate, era."""
    import t596_static_twin as TW
    out = []
    for sym in syms:
        names, _p = TW.candidates(sym, n, loader=loader)
        for nm in names:
            for e in eras:
                out.append((sym, e, nm))
    return out


def cmds_text(units) -> str:
    return " --then ".join("python -u -X utf8 scripts/t601_b1.py --one %s %s %s" % u for u in units) + "\n"


# ----------------------------------------------------------------------------------------------------------------
# judging the mini-run
# ----------------------------------------------------------------------------------------------------------------
def max_levels(doc: dict, direction: int) -> int:
    return max([(c.get("levels") or 0) for c in (doc.get("cycles_raw") or []) if c.get("direction") == direction] or [0])


def judge_b1(twin_doc: dict, arm_doc: dict, side_doc: dict) -> list:
    """The B1 arm judged by number: the cycle list differs, the document carries the patch, and the deepest cycle of every live side stands at K' or less while the twin's went deeper."""
    ok, _why = A.cycles_equal(twin_doc.get("cycles_raw") or [], arm_doc.get("cycles_raw") or [])
    sides = (side_doc.get("info") or {}).get("sides") or {}
    cp = arm_doc.get("config_patch") or {}
    bad, deep = [], []
    for sd in A.SIDES:
        s = sides.get(sd) or {}
        if not s.get("live"):
            continue
        k = s["k"]
        if cp.get("max_lot_base_%s" % sd) != 0 or cp.get("max_open_orders_base_%s" % sd) != k:
            bad.append("%s: patch %r/%r, wanted 0/%d" % (sd, cp.get("max_lot_base_%s" % sd), cp.get("max_open_orders_base_%s" % sd), k))
        d = 1 if sd == "buy" else -1
        a_lv, t_lv = max_levels(arm_doc, d), max_levels(twin_doc, d)
        deep.append((sd, k, a_lv, t_lv))
    deep_ok = bool(deep) and all(a <= k and t > k for _sd, k, a, t in deep)
    return ["%s: the arm changed the cycle list (%d cycles in the arm against %d in the twin)" % ("HIT " if not ok else "MISS", len(arm_doc.get("cycles_raw") or []), len(twin_doc.get("cycles_raw") or [])),
            "%s: the document carries the patch (cap 0 and K' knees) on every live side%s" % ("HIT " if not bad else "MISS", "" if not bad else " - " + "; ".join(bad)),
            "%s: the deepest cycle of every live side stands at K' or less while the twin's went deeper (%s)" % ("HIT " if deep_ok else "MISS", "; ".join("%s K'=%d arm %d twin %d" % d for d in deep) or "no live side")]


def pick_mini_unit(syms=("EURCAD", "USDJPY"), era="early", loader=None, builder=None, cfg_of=None):
    """The first candidate (pair order, saved order) for which B1 has a live side: (sym, era, name) or None."""
    import t596_static_twin as TW
    builder = builder or build_b1
    cfg_of = cfg_of or A.unit_config
    for sym in syms:
        names, patches = TW.candidates(sym, A.N_PER, loader=loader)
        for nm in names:
            extra, _i = builder(cfg_of(sym, patches[nm]))
            if extra:
                return sym, era, nm
    return None


def mini(log=print, runner=None, loader=None) -> int:
    """THE JUDGED MINI-RUN: one B1 unit in its own child, judged by number.  Writes logs/T601_b1_mini.log (rewritten); 0 only when every line is a HIT."""
    import t596_static_twin as TW
    lines = []
    unit = pick_mini_unit(loader=loader)
    if unit is None:
        lines.append("MISS: no candidate of the frame has a live B1 side")
    else:
        sym, era, nm = unit
        run = runner or (lambda argv: subprocess.call(argv, cwd=ROOT, timeout=A.CHILD_TIMEOUT_S))
        lines.append("unit: %s %s %s (the first candidate of the frame for which B1 has a live side)" % (sym, era, nm))
        twin_path = TW.path_of(sym, era, nm)
        if not os.path.exists(twin_path):
            lines.append("MISS: the static twin %s does not exist" % os.path.basename(twin_path))
        else:
            code = run(child_argv(sym, era, nm))
            p = arm_path(sym, era, nm)
            if code != 0 or not os.path.exists(p):
                lines.append("MISS: the child ended with code %s and %s" % (code, "a document" if os.path.exists(p) else "no document"))
            else:
                lines.append("-- b1 arm %s" % os.path.basename(p))
                lines.extend(judge_b1(A._load_doc(twin_path), A._load_doc(p), A._read_json(A.sidecar_path(p))))
    ok = all(not ln.startswith("MISS") for ln in lines) and unit is not None
    lines.append("MINI-RUN JUDGED: %s" % (MINI_OK if ok else "MISSED - the long run does not start"))
    text = "\n".join(lines)
    os.makedirs(os.path.dirname(MINI_LOG), exist_ok=True)
    with io.open(MINI_LOG, "w", encoding="utf-8") as f:
        f.write(text + "\n")
    log(text)
    return 0 if ok else 1


# ----------------------------------------------------------------------------------------------------------------
# the paired comparison and the scored prediction
# ----------------------------------------------------------------------------------------------------------------
def unit_metrics(twin_doc: dict, arm_doc: dict, sym: str, era: str) -> dict:
    """A.default_unit plus the two parts of the income (the closed profit and the end mark of the last hour) for the twin and the arm."""
    import t594_lever_paired as LP
    u = A.default_unit(twin_doc, arm_doc, sym, era)
    ma, mt = LP.real_metric(arm_doc, era), LP.real_metric(twin_doc, era)
    u["closed"] = (ma["closed"], mt["closed"])
    u["terminal"] = (ma["terminal"], mt["terminal"])
    return u


def compare_units(syms, eras=A.ERAS, n=A.N_PER, unit_fn=None, reader=None, loader=None) -> tuple:
    """(units, skipped, missing): one unit per (pair, window, candidate) whose arm document, sidecar and twin all exist."""
    import t596_static_twin as TW
    unit_fn = unit_fn or unit_metrics
    reader = reader or A._load_doc
    units, skipped, missing = [], [], []
    for sym, e, nm in unit_list(syms, eras, n, loader=loader):
        p = arm_path(sym, e, nm)
        sc = A.sidecar_path(p)
        if os.path.exists(sc) and A._read_json(sc).get("skipped"):
            skipped.append((sym, e, nm, A._read_json(sc)["info"]))
            continue
        tp = TW.path_of(sym, e, nm)
        if not (os.path.exists(p) and os.path.exists(tp) and os.path.exists(sc)):
            missing.append((sym, e, nm))
            continue
        u = unit_fn(reader(tp), reader(p), sym, e)
        s = A._read_json(sc)
        sides = s["info"]["sides"]
        u.update({"sym": sym, "era": e, "name": nm, "live": s["info"]["live"], "k": {sd: sides[sd]["k"] for sd in s["info"]["live"]},
                  "class": {sd: sides[sd]["class"] for sd in s["info"]["live"]}, "mismatch": {sd: sides[sd]["mismatch"] for sd in s["info"]["live"]}})
        units.append(u)
    return units, skipped, missing


def summary(units: list) -> dict:
    """The numbers the prediction is written in, for the live units."""
    U = units
    cells = {}
    for u in U:
        c = cells.setdefault((u["sym"], u["era"]), [0, 0])
        c[0] += u["blk365"][0]
        c[1] += u["blk365"][1]
    open_end = [u for u in U if abs(u["terminal"][1]) > 1e-9]
    won = sum(1 for u in U if u["verdict"] == "win")
    lost = sum(1 for u in U if u["verdict"] == "loss")
    blk = (sum(u["blk365"][0] for u in U), sum(u["blk365"][1] for u in U))
    return {"n": len(U), "fired": sum(1 for u in U if u["changed"]), "blk365": blk, "blk_ratio": (blk[0] / float(blk[1])) if blk[1] else None, "cells": cells,
            "cells_down": sum(1 for c in cells.values() if c[0] < c[1]), "trades_med": A._med([u["trades_ratio"] for u in U]), "floor_med": A._med([u["floor_ratio"] for u in U]),
            "closed": (sum(u["closed"][0] for u in U), sum(u["closed"][1] for u in U)), "open_end_n": len(open_end),
            "terminal": (sum(u["terminal"][0] for u in open_end), sum(u["terminal"][1] for u in open_end)),
            "stuck": (sum(u["stuck"][0] for u in U), sum(u["stuck"][1] for u in U)), "won": won, "lost": lost, "tied": len(U) - won - lost}


def score(s: dict) -> list:
    """predict_1018b1 scored by its own text: 'HIT  (n) text: value' per item; (5) is reported, not scored."""
    out = []

    def item(k, text, ok, val):
        out.append("%s (%d) %s: %s" % ("HIT " if ok else "MISS", k, text, val))

    fire = (s["fired"] / float(s["n"])) if s["n"] else None
    item(1, "the arm fires on at least 90 percent of the live units", fire is not None and fire >= 0.90, "%s of %d units" % ("n/a" if fire is None else "%.0f%%" % (100 * fire), s["n"]))
    item(2, "baskets of 365 days or more down by at least 30 percent, and down in at least 3 of 4 cells",
         s["blk_ratio"] is not None and s["blk_ratio"] <= 0.70 and s["cells_down"] >= 0.75 * len(s["cells"]) and len(s["cells"]) > 0,
         "%d -> %d (x%s); cells down %d of %d" % (s["blk365"][1], s["blk365"][0], "n/a" if s["blk_ratio"] is None else "%.2f" % s["blk_ratio"], s["cells_down"], len(s["cells"])))
    item(3, "the median trades ratio is above 1.0", s["trades_med"] is not None and s["trades_med"] > 1.0, "x%s" % ("n/a" if s["trades_med"] is None else "%.3f" % s["trades_med"]))
    item(4, "the closed income is above the twin's, and the end mark is not below the twin's where the twin ends with an open basket",
         s["closed"][0] > s["closed"][1] and s["terminal"][0] >= s["terminal"][1], "closed %.0f -> %.0f; end mark %.0f -> %.0f over %d units that end open" % (s["closed"][1], s["closed"][0], s["terminal"][1], s["terminal"][0], s["open_end_n"]))
    out.append("NOTE (5) the sign of the yearly ratio is NOT predicted: won %d / lost %d / tied %d" % (s["won"], s["lost"], s["tied"]))
    return out


def render(units: list, skipped: list, missing: list, when: str = None) -> str:
    when = when or time.strftime("%d.%m.%Y %H:%M")
    L = ["T-601 / B1: THE UNCAPPED SHORT LADDER AT MATCHED VOLUME (cap off, ceiling K') AGAINST THE STATIC TWIN OF THE SAME CANDIDATE AND WINDOW",
         "ПРОИСХОЖДЕНИЕ: written %s (by date) by `python -X utf8 scripts/t601_b1.py --report ...` from the arm documents in logs/t485_hist/t601b (and their .t601.json sidecars) and the static twins in logs/t485_hist/static; "
         "the prediction is docs/tasks.yaml T-601 predict_1018b1 (written 18.10 before the driver existed). STATIC route, local, one config patch per side, no injector; K' is the largest knee count whose uncapped accumulated lot "
         "does not exceed the twin's. Broker-side items are typed UNVERIFIED (T-328: volume_max is not modelled and the uncapped lots are large; T-243: no MT5 oracle)." % when, ""]
    L.append("%d live units run, %d skipped (no live side), %d missing" % (len(units), len(skipped), len(missing)))
    if not units:
        L.append("no unit to score")
        return "\n".join(L)
    s = summary(units)
    L.append("fired %d of %d | baskets >= 365 days %d -> %d | days beyond day 180 %.0f -> %.0f | yearly ratio won %d / lost %d / tied %d | median floor x%s | median trades x%s" % (
        s["fired"], s["n"], s["blk365"][1], s["blk365"][0], s["stuck"][1], s["stuck"][0], s["won"], s["lost"], s["tied"],
        "n/a" if s["floor_med"] is None else "%.3f" % s["floor_med"], "n/a" if s["trades_med"] is None else "%.3f" % s["trades_med"]))
    mm = [m for u in units for m in u["mismatch"].values()]
    L.append("volume of the arm against the twin's, per live side (K' never exceeds the twin's volume, so every mismatch is a shortfall): median %+.1f%%, from %+.1f%% to %+.1f%% over %d sides - the floor of the arm is lower by arithmetic to that extent, read the floor with it" % (
        100 * A._med(mm), 100 * min(mm), 100 * max(mm), len(mm)))
    L.extend(score(s))
    L.append("%-7s %-5s %-12s %-9s %-8s | >=365d twin -> arm | yearly ratio twin -> arm | verdict | floor x | trades x | closed twin -> arm | mismatch" % ("pair", "era", "candidate", "sides", "K'"))
    for u in sorted(units, key=lambda x: (x["sym"], x["era"], x["name"])):
        L.append("%-7s %-5s %-12s %-9s %-8s | %5d -> %-5d | %8.3f -> %-8.3f | %-7s | %s | %s | %9.0f -> %-9.0f | %s" % (
            u["sym"], u["era"], u["name"], "+".join("%s:%s" % (sd[0], u["class"][sd]) for sd in u["live"]), "/".join(str(u["k"][sd]) for sd in u["live"]), u["blk365"][1], u["blk365"][0],
            u["yearly"][1], u["yearly"][0], u["verdict"], "n/a" if u["floor_ratio"] is None else "%.2f" % u["floor_ratio"], "n/a" if u["trades_ratio"] is None else "%.3f" % u["trades_ratio"],
            u["closed"][1], u["closed"][0], "/".join("%+.1f%%" % (100 * u["mismatch"][sd]) for sd in u["live"])))
    if skipped:
        L.append("SKIPPED UNITS (no live side): " + "; ".join("%s %s %s" % k[:3] for k in skipped))
    if missing:
        L.append("MISSING (a document or its twin does not exist yet): %d units" % len(missing))
    return "\n".join(L)


def status(syms, eras=A.ERAS, log=print, n=A.N_PER, loader=None) -> dict:
    import t596_static_twin as TW
    st = {"done": 0, "skipped": 0, "todo": 0, "no_twin": 0}
    for sym, e, nm in unit_list(syms, eras, n, loader=loader):
        p = arm_path(sym, e, nm)
        sc = A.sidecar_path(p)
        if not os.path.exists(TW.path_of(sym, e, nm)):
            st["no_twin"] += 1
        elif os.path.exists(sc) and A._read_json(sc).get("skipped"):
            st["skipped"] += 1
        elif os.path.exists(p) and os.path.exists(sc):
            st["done"] += 1
        else:
            st["todo"] += 1
    log("[T-601/B1] status %s: %s" % (",".join(syms), st))
    return st


# ----------------------------------------------------------------------------------------------------------------
def _t_repair() -> list:
    """Tests of the repair and of the validation; returns the list of failures."""
    bad = []

    def check(cond, msg):
        if not cond:
            bad.append(msg)

    # repair_side: only the fields ABOVE k change, only this side
    cfg = {"mult_stop_base_sell": 9, "grid_level2_start_base_sell": 7, "multi_lots_level2_start_base_sell": 8, "mult_start_base_sell": 9, "mult_stop_base_buy": 9, "grid_level2_start_base_buy": 7}
    r6 = repair_side(cfg, "sell", 6)
    check(r6 == {"max_open_orders_base_sell": 6, "mult_stop_base_sell": 6, "grid_level2_start_base_sell": 0, "multi_lots_level2_start_base_sell": 0, "mult_start_base_sell": 6}, "repair at k = 6 cuts every field above the ceiling: %r" % (r6,))
    r7 = repair_side(cfg, "sell", 7)
    check(r7 == {"max_open_orders_base_sell": 7, "mult_stop_base_sell": 7, "multi_lots_level2_start_base_sell": 0, "mult_start_base_sell": 7}, "a field equal to the ceiling is left alone (grid_level2_start 7 at k = 7): %r" % (r7,))
    check(repair_side({}, "buy", 5) == {"max_open_orders_base_buy": 5}, "a config without the fields needs only the ceiling")
    check(all(k.endswith("_sell") for k in r6), "the other side is untouched")
    r_eq = repair_side({"mult_stop_base_sell": 6, "grid_level2_start_base_sell": 6, "mult_start_base_sell": 6}, "sell", 6)
    check(r_eq == {"max_open_orders_base_sell": 6}, "fields EQUAL to the ceiling are not in the patch at all: %r" % (r_eq,))
    # side_b1 under a stubbed validator and a stubbed ladder source
    real_lu, real_val = A.lot_units, VALIDATE
    g = globals()
    try:
        A.lot_units = lambda c, sd: [1, 1, 1, 1] if c.get("max_lot_base_%s" % sd) else [1, 1, 2, 9]
        g["VALIDATE"] = lambda c: []
        s_ok = side_b1({"max_lot_base_buy": 1, "mult_stop_base_buy": 9, "grid_level2_start_base_buy": 7}, "buy")
        check(s_ok["live"] and s_ok["k"] == 3 and s_ok["repair"] == {"max_open_orders_base_buy": 3, "mult_stop_base_buy": 3, "grid_level2_start_base_buy": 0} and not s_ok["repair_shifts_ladder"], "the repair travels with a live side: %r" % ({k: s_ok[k] for k in ("live", "k", "repair", "repair_shifts_ladder")},))
        extra, info = build_b1({"max_lot_base_buy": 1, "mult_stop_base_buy": 9, "grid_level2_start_base_buy": 7})
        check(extra == {"max_lot_base_buy": 0, "max_open_orders_base_buy": 3, "mult_stop_base_buy": 3, "grid_level2_start_base_buy": 0}, "build_b1 carries the whole repair, the cap off and nothing of the other side: %r" % (extra,))
        g["VALIDATE"] = lambda c: ["grid_level2_start_base_buy (7) must be 0 ..."] if c.get("max_open_orders_base_buy") == 3 else []        # invalid only WITH the repaired ceiling in it
        s_bad = side_b1({"max_lot_base_buy": 1}, "buy")
        check(s_bad["live"] is False and s_bad["why"].startswith("invalid after the repair: grid_level2_start_base_buy (7)") and s_bad["k"] is None and build_b1({"max_lot_base_buy": 1})[0] == {}, "an invalid repaired config leaves the side alone: %r" % (s_bad["why"],))
        # the repaired ladder differs from the planned prefix but fits the twin: live, the flag is up, the mismatch is read from the REAL ladder
        g["VALIDATE"] = lambda c: []
        A.lot_units = lambda c, sd: [1, 1, 1, 1] if (c.get("max_lot_base_%s" % sd) == 1) else ([1, 1, 1] if c.get("mult_start_base_buy") == 3 else [1, 1, 2, 9])
        s_sh = side_b1({"max_lot_base_buy": 1, "mult_start_base_buy": 9}, "buy")
        check(s_sh["live"] and s_sh["repair_shifts_ladder"] and abs(s_sh["mismatch"] - (3 / 4.0 - 1.0)) < 1e-12 and s_sh["k"] == 3, "a repair that moves the ladder is flagged and priced on the real ladder: %r" % ({k: s_sh[k] for k in ("live", "k", "mismatch", "repair_shifts_ladder")},))
        # a repair that raises the volume above the twin's: the side is dropped
        A.lot_units = lambda c, sd: [1, 1, 1, 1] if (c.get("max_lot_base_%s" % sd) == 1) else ([1, 5, 5] if c.get("mult_start_base_buy") == 3 else [1, 1, 2, 9])
        s_hi = side_b1({"max_lot_base_buy": 1, "mult_start_base_buy": 9}, "buy")
        check(s_hi["live"] is False and s_hi["why"] == "the repair of the tier fields raises the volume above the twin's", "a repair that raises the volume is refused: %r" % (s_hi["why"],))
    finally:
        A.lot_units, g["VALIDATE"] = real_lu, real_val
    # the REAL validator catches the failure of 18.10 and passes a clean config
    try:
        ok = validate_cfg({})
        base6 = {"max_open_orders_base_sell": 6, "grid_level_base_sell": 6, "multi_lots_level2_start_base_sell": 0}
        bad_cfg = validate_cfg(dict(base6, grid_level2_start_base_sell=7))
        fixed = validate_cfg(dict(base6, grid_level2_start_base_sell=0))
        unrepaired = validate_cfg({"max_open_orders_base_sell": 6})
        check(ok == [] and len(bad_cfg) == 1 and "grid_level2_start_base_sell (7)" in bad_cfg[0] and fixed == [] and any("multi_lots_level2_start_base_sell" in m for m in unrepaired),
              "the real validator: defaults valid %r, the 18.10 failure caught alone %r, the repaired form valid %r, a ceiling lowered without the repair is refused %r" % (ok, bad_cfg, fixed, unrepaired))
    except Exception as e:                                                      # noqa: BLE001
        check(False, "the real validator could not be exercised: %r" % (e,))
    return bad


def _self_test_body() -> int:
    import gzip
    import tempfile
    bad = []

    def check(cond, msg):
        if not cond:
            bad.append(msg)

    # a candidate whose cap binds (cap x4 on a compounding ladder), one with no cap, one with a flat ladder
    cfg = {"lots_base_buy": 0.01, "lots_base_sell": 0.01, "max_open_orders_base_buy": 15, "max_open_orders_base_sell": 15, "mult_start_base_buy": 3, "mult_start_base_sell": 3,
           "multi_lots_factor_base_buy": 1.4, "multi_lots_factor_base_sell": 1.4, "grid_step_base_pips_buy": 25, "grid_step_base_pips_sell": 25, "grid_level_base_buy": 6, "grid_level_base_sell": 6,
           "grid_add_pips_base_buy": 1, "grid_add_pips_base_sell": 1, "max_lot_base_buy": 4, "max_lot_base_sell": 0, "mult_stop_base_buy": 0, "mult_stop_base_sell": 0}
    sb = side_b1(cfg, "buy")
    twin, unc = A.lot_units(cfg, "buy"), A.lot_units(dict(cfg, max_lot_base_buy=0), "buy")
    check(sb["twin"] == twin and sb["uncapped"] == unc and twin != unc and max(twin) <= 4 and unc[-1] > 4, "the twin is capped, the uncapped ladder is not: %r %r" % (twin, unc))
    # K' by brute force: the largest K whose uncapped prefix sum fits the twin's total, below the ceiling
    k_ref = max(k for k in range(2, len(twin)) if sum(unc[:k]) <= sum(twin))
    check(sb["live"] and sb["k"] == k_ref and sb["k"] < len(twin), "K' is the largest knee count that fits the twin's volume: %r vs %r" % (sb["k"], k_ref))
    check(sum(unc[:sb["k"]]) <= sum(twin) < sum(unc[:sb["k"] + 1]) and sb["mismatch"] <= 0 and abs(sb["mismatch"] - (sum(unc[:sb["k"]]) / float(sum(twin)) - 1.0)) < 1e-12, "the volume is matched from below and the mismatch is printed: %r" % (sb["mismatch"],))
    check(sb["cap_knee"] == next(i + 1 for i in range(len(twin)) if twin[i] != unc[i]) and sb["class"] in ("new", "existing"), "the cap knee is the first clipped knee: %r" % (sb["cap_knee"],))
    check(sb["class"] == ("new" if sb["cap_knee"] <= sb["k"] else "existing"), "class: new where the cap clips inside the first K' knees")
    ss = side_b1(cfg, "sell")
    check(ss["live"] is False and ss["why"] == "the cap never binds" and ss["k"] is None, "a side where the cap never binds is left alone: %r" % (ss["why"],))
    flat = dict(cfg, mult_start_base_buy=99, multi_lots_factor_base_buy=1.0)
    check(side_b1(flat, "buy")["why"] == "the cap never binds", "a flat ladder has nothing to cap")
    # the classes: the cap clipping AT knee K' is `new` (the arm's last knee is a capped one in the twin), the cap clipping at K' + 1 is `existing` (the first K' knees are the capped ladder's own)
    c_eq = side_b1(dict(cfg, max_lot_base_buy=3, multi_lots_factor_base_buy=3.0, mult_start_base_buy=4), "buy")
    check(c_eq["live"] and c_eq["cap_knee"] == c_eq["k"] and c_eq["class"] == "new", "cap knee == K' is new: %r" % ({k: c_eq[k] for k in ("k", "cap_knee", "class")},))
    c_ex = side_b1(dict(cfg, max_lot_base_buy=2, multi_lots_factor_base_buy=1.2, mult_start_base_buy=3, max_open_orders_base_buy=8), "buy")
    check(c_ex["live"] and c_ex["cap_knee"] == c_ex["k"] + 1 and c_ex["class"] == "existing", "cap knee == K' + 1 is existing: %r" % ({k: c_ex[k] for k in ("k", "cap_knee", "class")},))
    # K' under 2 knees: a ladder source whose second knee is as heavy as the whole twin (patched in, the real ladders cannot do it)
    real_lu = A.lot_units
    try:
        A.lot_units = lambda c, sd: [1, 1, 1, 1] if c.get("max_lot_base_%s" % sd) else [1, 9, 9, 9]
        s_lo = side_b1({"max_lot_base_buy": 1}, "buy")
    finally:
        A.lot_units = real_lu
    check(s_lo["live"] is False and s_lo["why"] == "no K' of at least 2 fits the twin's volume" and s_lo["k"] is None, "K' under 2 leaves the side alone: %r" % (s_lo["why"],))
    # a prefix of the uncapped ladder that is EXACTLY the twin's volume fits (the volume is matched, not exceeded): twin 4 hundredths in all, uncapped 1 + 1 + 2 = 4 then 9
    try:
        A.lot_units = lambda c, sd: [1, 1, 1, 1] if c.get("max_lot_base_%s" % sd) else [1, 1, 2, 9]
        s_eq = side_b1({"max_lot_base_buy": 1}, "buy")
    finally:
        A.lot_units = real_lu
    check(s_eq["live"] and s_eq["k"] == 3 and s_eq["mismatch"] == 0.0 and s_eq["cap_knee"] == 3, "an exactly matched prefix fits: %r" % ({k: s_eq[k] for k in ("live", "k", "mismatch", "cap_knee")},))
    # build_b1: the extra patch only for live sides
    extra, info = build_b1(cfg)
    check(extra == {"max_lot_base_buy": 0, "max_open_orders_base_buy": sb["k"]} and info["live"] == ["buy"], "build_b1 patches only the live side: %r" % (extra,))
    ex2, in2 = build_b1(dict(cfg, max_lot_base_buy=0))
    check(ex2 == {} and in2["live"] == [], "no live side, no patch (the unit is skipped)")
    # judging
    mk = lambda lv, d=1: [{"direction": d, "open_time": "t%d" % i, "close_time": "u%d" % i, "levels": x, "profit": 1.0} for i, x in enumerate(lv)]     # noqa: E731
    twin_doc = {"cycles_raw": mk([3, 9, 15])}
    arm_doc = {"cycles_raw": mk([3, 9, 9]), "config_patch": {"max_lot_base_buy": 0, "max_open_orders_base_buy": 9}}
    side_doc = {"info": {"sides": {"buy": {"live": True, "k": 9}, "sell": {"live": False}}}}
    jb = judge_b1(twin_doc, arm_doc, side_doc)
    check(all(x.startswith("HIT") for x in jb), "a B1 arm that fired, carries the patch and stands at K' is HIT: %r" % (jb,))
    check(judge_b1(twin_doc, twin_doc, side_doc)[0].startswith("MISS"), "an arm equal to the twin did not fire")
    check(judge_b1(twin_doc, dict(arm_doc, config_patch={"max_lot_base_buy": 0, "max_open_orders_base_buy": 12}), side_doc)[1].startswith("MISS"), "a wrong K' in the document is MISS")
    check(judge_b1(twin_doc, dict(arm_doc, cycles_raw=mk([3, 9, 12])), side_doc)[2].startswith("MISS"), "a cycle deeper than K' is MISS")
    check(judge_b1(dict(twin_doc, cycles_raw=mk([3, 5, 7])), arm_doc, side_doc)[2].startswith("MISS"), "a twin that never went deeper than K' proves nothing: MISS")
    check(judge_b1(dict(twin_doc, cycles_raw=mk([3, 5, 9])), arm_doc, side_doc)[2].startswith("MISS"), "a twin that went exactly to K' proves nothing either: MISS")
    check(max_levels({"cycles_raw": mk([2, 7]) + mk([11], -1)}, -1) == 11 and max_levels({"cycles_raw": []}, 1) == 0, "max_levels reads one direction")
    # units and the chain file
    fake = lambda sym: {"chosen": ["champion", "noop", "f_aa", "f_bb"], "patch": {"f_aa": {}, "f_bb": {}}}      # noqa: E731
    ul = unit_list(["EURCAD", "USDJPY"], eras=("early", "mid"), n=2, loader=fake)
    check(ul == [("EURCAD", "early", "f_aa"), ("EURCAD", "mid", "f_aa"), ("EURCAD", "early", "f_bb"), ("EURCAD", "mid", "f_bb"),
                 ("USDJPY", "early", "f_aa"), ("USDJPY", "mid", "f_aa"), ("USDJPY", "early", "f_bb"), ("USDJPY", "mid", "f_bb")], "unit order: pair, candidate, era: %r" % (ul,))
    check(cmds_text(ul[:2]) == "python -u -X utf8 scripts/t601_b1.py --one EURCAD early f_aa --then python -u -X utf8 scripts/t601_b1.py --one EURCAD mid f_aa\n", "the chain file: one --one per unit cut at --then")
    # summary and the scored prediction: the boundary values of the text
    U = lambda **k: dict({"sym": "EURCAD", "era": "early", "name": "f_aa", "stuck": (10.0, 20.0), "blk365": (2, 4), "yearly": (1.0, 0.9), "verdict": "win", "floor_ratio": 0.9, "trades_ratio": 1.1, "changed": True,
                         "closed": (110.0, 100.0), "terminal": (-50.0, -60.0)}, **k)     # noqa: E731
    units = [U(), U(era="mid", verdict="loss"), U(sym="USDJPY", verdict="tie", terminal=(0.0, 0.0)), U(sym="USDJPY", era="mid", blk365=(3, 3))]
    s = summary(units)
    check(s["n"] == 4 and s["fired"] == 4 and s["blk365"] == (9, 15) and s["cells_down"] == 3 and len(s["cells"]) == 4 and s["open_end_n"] == 3, "summary counts: %r" % ({k: s[k] for k in ("n", "fired", "blk365", "cells_down", "open_end_n")},))
    check(s["terminal"] == (-150.0, -180.0) and s["closed"] == (440.0, 400.0) and (s["won"], s["lost"], s["tied"]) == (2, 1, 1), "summary parts: %r %r" % (s["terminal"], s["closed"]))
    sc = score(s)
    check(all(x.startswith("HIT") for x in sc[:4]) and sc[4].startswith("NOTE"), "scored: baskets x0.60 with 3 of 4 cells down is a HIT, trades 1.1, closed and end mark up: %r" % (sc,))
    base = {"n": 20, "fired": 18, "blk_ratio": 0.70, "blk365": (14, 20), "cells": {("A", "e"): [1, 2], ("A", "m"): [1, 2], ("B", "e"): [1, 2], ("B", "m"): [2, 1]}, "cells_down": 3, "trades_med": 1.0001, "closed": (101.0, 100.0), "terminal": (-10.0, -10.0),
            "open_end_n": 3, "won": 1, "lost": 1, "tied": 18}
    on = score(base)
    check(all(x.startswith("HIT") for x in on[:4]), "every item on its boundary value is HIT: %r" % (on,))
    for key, val, idx in (("fired", 17, 0), ("blk_ratio", 0.7001, 1), ("cells_down", 2, 1), ("trades_med", 1.0, 2), ("closed", (100.0, 100.0), 3), ("terminal", (-10.01, -10.0), 3)):
        off = score(dict(base, **{key: val}))
        check(off[idx].startswith("MISS") and sum(1 for x in off[:4] if x.startswith("MISS")) == 1, "item %d flips alone when %s = %r: %r" % (idx + 1, key, val, off))
    # compare_units, status and one() on temporary files
    with tempfile.TemporaryDirectory() as td:
        import t485_reserve as R
        import t596_static_twin as TW
        real_hp, real_cands, real_cfg = R.hist_path, TW.candidates, A.unit_config
        real_resume, real_ident = R.resume, R.doc_identity
        try:
            R.hist_path = lambda sym, d0, d1, arm="", sub="": os.path.join(td, sub or "x", "%s_%s_%s_%s.json.gz" % (sym, arm, d0, d1))
            R.resume = lambda path, want, log=print: False
            R.doc_identity = lambda sym, patch=None: {"catalog": "c", "run_id": "r", "config_patch": patch or {}}
            for sub_name in (SUB, TW.SUB):
                os.makedirs(os.path.join(td, sub_name), exist_ok=True)
            for nm in ("f_aa", "f_bb"):
                with gzip.open(TW.path_of("EURCAD", "early", nm), "wt", encoding="utf-8") as f:
                    json.dump({"cycles_raw": mk([1])}, f)
            pa = arm_path("EURCAD", "early", "f_aa")
            with gzip.open(pa, "wt", encoding="utf-8") as f:
                json.dump({"cycles_raw": mk([2])}, f)
            A._write_json(A.sidecar_path(pa), {"skipped": False, "info": {"live": ["buy"], "sides": {"buy": {"live": True, "k": 9, "class": "new", "mismatch": -0.02}}}})
            A._write_json(A.sidecar_path(arm_path("EURCAD", "early", "f_bb")), {"skipped": True, "info": {"live": [], "sides": {}}})
            fu = lambda tw, ar, sym, e: {"stuck": (1.0, 2.0), "blk365": (0, 1), "yearly": (1.0, 1.0), "verdict": "tie", "floor_ratio": 1.0, "trades_ratio": 1.0, "changed": True, "closed": (1.0, 1.0), "terminal": (0.0, 0.0)}     # noqa: E731
            un, sk, ms = compare_units(["EURCAD"], eras=("early",), n=2, unit_fn=fu, loader=fake)
            check(len(un) == 1 and un[0]["name"] == "f_aa" and un[0]["k"] == {"buy": 9} and un[0]["class"] == {"buy": "new"} and len(sk) == 1 and sk[0][2] == "f_bb" and not ms, "compare_units: one unit, one skipped: %r %r %r" % (len(un), len(sk), ms))
            rt = render(un, sk, ms, when="01.01.2026 00:00")
            check("ПРОИСХОЖДЕНИЕ" in rt and "1 live units run, 1 skipped" in rt and "b:new" in rt and "-2.0%" in rt and "median -2.0% , from -2.0% to -2.0% over 1 sides".replace("% ,", "%,") in rt, "the report names its origin, the class and the mismatch")
            st = status(["EURCAD"], eras=("early",), log=lambda *a: None, n=2, loader=fake)
            check(st == {"done": 1, "skipped": 1, "todo": 0, "no_twin": 0}, "status counts: %r" % (st,))
            os.remove(A.sidecar_path(pa))
            un2, _sk2, ms2 = compare_units(["EURCAD"], eras=("early",), n=2, unit_fn=fu, loader=fake)
            check(not un2 and len(ms2) == 1, "an arm document without its sidecar is MISSING, not scored")
            # one(): the runner gets the candidate's patch plus the B1 patch; a unit with no live side is skipped without running
            seen = {}
            TW.candidates = lambda sym, n, loader=None: (["f_aa"], {"f_aa": {"mult_start_base_buy": 3}})
            A.unit_config = lambda sym, patch: dict(cfg)
            one("EURCAD", "early", "f_aa", log=lambda *a: None, runner=lambda s, a, b, p, lab: seen.update(patch=p, label=lab) or "doc")
            check(seen.get("label") == "b1_f_aa" and seen["patch"] == {"mult_start_base_buy": 3, "max_lot_base_buy": 0, "max_open_orders_base_buy": sb["k"]}, "the runner gets the candidate's patch plus the B1 patch and the label: %r" % (seen,))
            check(A._read_json(A.sidecar_path(arm_path("EURCAD", "early", "f_aa")))["patch"] == {"max_lot_base_buy": 0, "max_open_orders_base_buy": sb["k"]}, "the sidecar records the B1 patch")
            seen.clear()
            A.unit_config = lambda sym, patch: dict(cfg, max_lot_base_buy=0)
            r = one("EURCAD", "early", "f_aa", log=lambda *a: None, runner=lambda *a: seen.update(ran=True))
            check(r is None and not seen, "a unit with no live side is skipped without running")
            # the mini-run's choice of unit
            A.unit_config = lambda sym, patch: dict(cfg, **patch)
            TW.candidates = real_cands
            pick = pick_mini_unit(syms=("EURCAD",), loader=lambda s: {"chosen": ["champion", "f_dead", "f_live"], "patch": {"f_dead": {"max_lot_base_buy": 0}, "f_live": {}}})
            check(pick == ("EURCAD", "early", "f_live"), "the mini-run takes the first candidate with a live B1 side: %r" % (pick,))
        finally:
            R.hist_path, TW.candidates, A.unit_config = real_hp, real_cands, real_cfg
            R.resume, R.doc_identity = real_resume, real_ident
    bad.extend(_t_repair())
    if bad:
        for m in bad:
            print("t601_b1 self-test FAILED: " + m)
        return 1
    print("self-test t601_b1: OK (the repair of the coupled tier fields and the real validator, K' = the largest knee count that fits the twin's volume from below, cap-never-binds and no-fit sides left alone, class new/existing, the patch only on live sides, judging of the fired arm, the scored prediction on its boundaries, compare_units with skipped and missing, one() with an injected runner, mini-run unit choice)")
    return 0


def self_test() -> int:
    """The body runs with the validator stubbed (its synthetic configs are partial, not valid SupervisorConfigs); the repair tests call the real one."""
    g = globals()
    real = g["VALIDATE"]
    g["VALIDATE"] = lambda c: []
    try:
        return _self_test_body()
    finally:
        g["VALIDATE"] = real


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--mini", action="store_true", help="the judged mini-run (one B1 unit); writes logs/T601_b1_mini.log")
    ap.add_argument("--one", nargs=3, metavar=("SYM", "ERA", "NAME"))
    ap.add_argument("--cmds", metavar="SYMS", help="the chain file text for these pairs")
    ap.add_argument("--status", metavar="SYMS")
    ap.add_argument("--report", metavar="SYMS")
    ap.add_argument("--eras", default=",".join(A.ERAS))
    ap.add_argument("--write", default=None)
    return ap


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    eras = tuple(x for x in a.eras.split(",") if x)
    if a.self_test:
        return self_test()
    if a.mini:
        return mini()
    if a.one:
        sym, era, name = a.one
        if era not in A.ERAS:
            raise SystemExit("[T-601/B1] era %r not known" % era)
        one(sym, era, name)
        return 0
    if a.cmds:
        text = cmds_text(unit_list(a.cmds.split(","), eras))
        if a.write:
            with io.open(a.write, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            print("[T-601/B1] chain file %s: %d commands" % (a.write, text.count("--one")))
        else:
            sys.stdout.write(text)
        return 0
    if a.status:
        status(a.status.split(","), eras)
        return 0
    if a.report:
        units, skipped, missing = compare_units(a.report.split(","), eras)
        text = render(units, skipped, missing)
        if a.write:
            with io.open(a.write, "w", encoding="utf-8", newline="\n") as f:
                f.write(text + "\n")
            print("[T-601/B1] report written: %s" % a.write)
        else:
            print(text)
        return 0
    build_parser().print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
