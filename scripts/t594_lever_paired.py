"""T-595 (reader round 6, B3): the PAIRED LEVER comparison on UNSELECTED geometries - the SAME random candidates run with the base take x0.7 (tp70) or the base step x1.3 (st130), on the 2010-2022 histories.

Why. The levers of T-595 were tested on the champions (T-595.1: 20 history cells, 4 of them with a multi-year basket, two price episodes; T-595.2: 2022-2026, where the champion is in-sample and nothing hangs).
The champions are tuned, so 'a lever costs income' and 'a lever wins in two cells' are both statements about THREE-FOUR episodes of tuned geometry. The pool's random candidates (logs/t509/fresh_<SYM>.json, the
first 8 per pair, unselected, 'БЕЗ ОТБОРА') hang far more often (T-594.2: 2874 year-long baskets of 5.2 million), and their ceiling-15 TWINS p15_<hex> (scripts/t594_ceiling_paired.py, run on today's core) are
the base of the comparison: a lever test with a causal pairing (same geometry, same tape, same core, one scaled field pair).

What. For a pair and a candidate with the patch P over the champion's baseline the arm's patch is P plus t514_lever_tournament.patch_for(arm, baseline + P) - take x0.7 rounded, never below 5 pips (both
sides) or step x1.3 rounded - validated over the config the RUN builds. Names q70_<hex of the parent> and w13_<hex>. The runs are the rank-transfer tournament's (t509.run_pair / run_one, local, the two history
windows) with the candidate source 'levp' routed to logs/t509/levp_<SYM>.json; the documents land beside the pool's, their names do not match scripts/t594_geometry_hangs.py's pattern. The comparison reads each
arm document next to its twin (else its f_ parent): hang yardsticks that are additive over the stream (days beyond day 180, baskets of a year or more, the churn of long baskets), the money by the yearly ratio.

    python -X utf8 scripts/t594_lever_paired.py --candidates EURCAD --n 8
    python -X utf8 scripts/t594_lever_paired.py --run EURCAD --eras early,mid --workers 2
    python -X utf8 scripts/t594_lever_paired.py --one EURCAD early q70_13b857df          # what the runner starts (one run)
    python -X utf8 scripts/t594_lever_paired.py --smoke EURCAD early q70_13b857df        # the mini-run judged by number
    python -X utf8 scripts/t594_lever_paired.py --status EURCAD
    python -X utf8 scripts/t594_lever_paired.py --score --legs EURCAD,USDJPY
    python -X utf8 scripts/t594_lever_paired.py --self-test

The LOT family (T-434, 17.10, the operator's 'why only the champions?'): the same module with --family lot - the same first 8 random candidates, the arms of t514_lever_tournament.LOT_ARMS (lc4 = the lot cap x4,
lt7 = the multiplier from knee 7 and the cap x4, ls2 = the lot chain two knees later, lc2 = the cap x2) against the same ceiling-15 twins; names lc4_<hex> ..., source 'lotp' (logs/t509/lotp_<SYM>.json). An arm that
leaves the candidate's lot ladder as it is, or repeats an earlier arm's patch (lt7 equals lc4 where the compounding already starts at knee 7), is recorded as skipped and not run.

    python -X utf8 scripts/t594_lever_paired.py --family lot --candidates GBPCHF --n 8
    python -X utf8 scripts/t594_lever_paired.py --family lot --run GBPCHF --eras early,mid --workers 2
    python -X utf8 scripts/t594_lever_paired.py --family lot --smoke GBPCHF early lt7_<hex>
    python -X utf8 scripts/t594_lever_paired.py --family lot --score --legs GBPCHF,GBPCAD
"""
from __future__ import annotations

import argparse
import dataclasses
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

SOURCE = "levp"
ARMS = ("tp70", "st130")
TAG = {"tp70": "q70", "st130": "w13"}
LOT_ARMS = ("lc4", "lt7", "ls2", "lc2")               # T-434: the lot-ladder shape arms of t514_lever_tournament, in the order of the questions asked (a chain cut short loses the last): the cap x4, 'flat in the middle, the
                                                      # multiplier only on the last knees', the chain two knees later, the cap x2
TAG.update({a: a for a in LOT_ARMS})                  # the arm's own name is its tag: lc4_<hex>
FAMILIES = {"lever": ("levp", ("tp70", "st130"), "T-595", "lever"), "lot": ("lotp", LOT_ARMS, "T-434", "lot-shape")}       # family -> (candidate source, arms, task label, noun)
FAMILY = "lever"
TASK = "T-595"
NOUN = "lever"
ARM_TEXT = {"tp70": "base take x0.7", "st130": "base step x1.3", "lc4": "lot cap x4", "lt7": "multiplier from knee 7 and lot cap x4", "ls2": "lot chain 2 knees later", "lc2": "lot cap x2"}
N = 8
ERA_WINDOW = {"early": "2010-05-20_2014-12-01", "mid": "2015-01-20_2022-05-01"}
MAX_WALL_H = 5.0
STUCK_TP = 0.10                                     # predict_1014a (2): days beyond day 180 lower than the base by at least 10% for tp70 ...
STUCK_ST = 0.20                                     # ... and by at least 20% for st130
WIN_TP = 0.40                                       # (4): tp70 wins in at most 40% of the units ...
WIN_ST = 0.40                                       # ... st130 in at least 40%
TRADES_TP = 1.10                                    # (5): median trades ratio of tp70 at least ...
TRADES_ST = 0.95                                    # ... of st130 at most
LOT_FIRE = 0.90                                     # predict_1017a (1): every lot arm changes the cycle list of at least this share of its units
LOT_STUCK = {"lc4": 0.08, "lt7": 0.08, "lc2": 0.04}  # (2): days beyond day 180 lower than the twin's by at least this share ...
LOT_STUCK_LS2 = 0.03                                # ... and for ls2 lower by LESS than this share (it may be higher)
LOT_FLOOR = {"lc4": 1.15, "lt7": 1.10, "lc2": 1.0}  # (4): the median floor ratio (arm over twin) above these; ls2 below 1.0
LOT_WIN = {"lc4": 0.45, "lc2": 0.45, "lt7": 0.50}   # (5): the arm wins in at most this share of its decided units; ls2 within LOT_LS2_BAND
LOT_LS2_BAND = (0.35, 0.65)
LOT_CELL_MIN = 4                                    # (8): a cell (leg x window) counts when it holds at least this many decided units of lc4
LOT_HOURS = 60.0                                    # (9): worker-hours of the lot documents (the sum of their seconds)


def use_family(name: str) -> None:
    """Switches the module to a family of arms - 'lever' (T-595, the default) or 'lot' (T-434, the lot-ladder shapes): the candidate source, the arms and the labels. Every function reads them at call time."""
    global SOURCE, ARMS, FAMILY, TASK, NOUN
    if name not in FAMILIES:
        raise ValueError("unknown family %r (known: %s)" % (name, ", ".join(sorted(FAMILIES))))
    FAMILY = name
    SOURCE, ARMS, TASK, NOUN = FAMILIES[name]


def levp_file(sym: str, store: str = None) -> str:
    import t509_rank_transfer as T
    return os.path.join(store or T.STORE, "%s_%s.json" % (SOURCE, sym))


def lname(arm: str, parent: str) -> str:
    """q70_<hex> / w13_<hex>: the arm's tag and the hex of the pool's f_ candidate it scales."""
    if not parent.startswith("f_") or arm not in TAG:
        raise ValueError("a lever arm %r of an f_ candidate is expected, got %r" % (arm, parent))
    return "%s_%s" % (TAG[arm], parent[2:])


def parent_name(name: str) -> str:
    return "f_" + name.split("_", 1)[1]


def twin_name(name: str) -> str:
    return "p15_" + name.split("_", 1)[1]


def lever_patch(base, parent_patch: dict, arm: str) -> dict:
    """The parent's patch plus the lever of `arm` computed on the parent's own full config (t514 patch_for: take x0.7 never below 5 pips, step x1.3), validated over the config the run builds."""
    import t514_lever_tournament as K
    cfg = dataclasses.asdict(base)
    cfg.update(parent_patch)
    p = dict(parent_patch)
    p.update(K.patch_for(arm, cfg, None))
    bad = dataclasses.replace(base, **p).validate()
    if bad:
        raise ValueError("%s: the scaled candidate is invalid: %s" % (arm, "; ".join(bad)[:600]))
    return p


def ladder_same(base, parent_patch: dict, patch: dict) -> bool:
    """True when `patch` leaves the lot ladder of both sides - the lot of every knee 1..max_open by the engine's own formula (t363_geometry.ladder: the multiplier chain, the cap from knee 2, the rounding to 0.01) - as the
    parent's patch has it: such a run must reproduce its twin cycle for cycle, so it is not run."""
    import t363_geometry as T3
    c0, c1 = dict(dataclasses.asdict(base), **parent_patch), dict(dataclasses.asdict(base), **patch)
    return all(T3.ladder(T3.eng_of(c0, side))["lots"] == T3.ladder(T3.eng_of(c1, side))["lots"] for side in ("buy", "sell"))


def levers_doc(sym: str, base, parents: list, ref: tuple, arms: tuple = None) -> dict:
    """The candidates document in the shape t509.run_pair / run_one read (chosen, patch) plus arm_of and parent_of: `parents` = [(f_ name, its patch)]. The LOT family records instead of failing every (arm, candidate)
    it does not run in `skipped`: the arm changes nothing in the config, the scaled config is invalid, the patch repeats an earlier arm's on the same candidate, the lot ladder stays as the candidate's own."""
    arms = tuple(arms or ARMS)
    names, patch, arm_of, parent_of, skipped = [], {}, {}, {}, []
    for arm in arms:
        for pn, pp in parents:
            nm = lname(arm, pn)
            if FAMILY != "lot":
                p = lever_patch(base, pp, arm)
            else:
                try:
                    p = lever_patch(base, pp, arm)
                except (SystemExit, ValueError) as e:
                    skipped.append({"name": nm, "arm": arm, "parent": pn, "why": ("the arm changes nothing: " if isinstance(e, SystemExit) else "invalid: ") + str(e)[:160]})
                    continue
                dup = next((on for on in names if parent_of[on] == pn and patch[on] == p), None)
                if dup is not None:
                    skipped.append({"name": nm, "arm": arm, "parent": pn, "why": "the same patch as %s" % arm_of[dup]})
                    continue
                if ladder_same(base, pp, p):
                    skipped.append({"name": nm, "arm": arm, "parent": pn, "why": "the lot ladder stays as the candidate's own"})
                    continue
            names.append(nm)
            patch[nm] = p
            arm_of[nm] = arm
            parent_of[nm] = pn
    doc = {"symbol": sym, "source": SOURCE, "seed": None, "n": len(parents), "tp_floor": None, "arms": list(arms), "champion_ref": {"catalog": ref[0], "run_id": ref[1]},
           "note": "%s paired %s: the first %d candidates of the fresh set with %s" % (TASK, "levers" if FAMILY == "lever" else "lot-ladder shapes", len(parents), ", ".join("%s (%s)" % (a, ARM_TEXT[a]) for a in arms)),
           "champion": "champion", "chosen": ["champion"] + names, "patch": patch, "arm_of": arm_of, "parent_of": parent_of}
    if FAMILY == "lot":
        doc["skipped"] = skipped
    return doc


def candidates(sym: str, n: int, log=print) -> dict:
    import t594_ceiling_corpus as CC
    import t594_ceiling_paired as P
    base, ref = P.real_base(sym)
    doc = levers_doc(sym, base, P.parents_of(sym, n), ref)
    CC.save_doc(doc, levp_file(sym))
    sk = doc.get("skipped") or []
    log("[%s] %s: %s; %d candidates saved to %s%s" % (TASK, sym, doc["note"], len(doc["chosen"]) - 1, os.path.basename(levp_file(sym)),
                                                     ("; skipped %d (%s)" % (len(sk), ", ".join("%s %d" % (a, sum(1 for x in sk if x["arm"] == a)) for a in ARMS if any(x["arm"] == a for x in sk)))) if sk else ""))
    return doc


def install() -> None:
    """Routes the rank-transfer tournament's candidate source 'levp' to this module's file and its one-run worker to this script (in this process and, through child_argv, in every child)."""
    import t509_rank_transfer as T
    if SOURCE not in T.SOURCES:
        T.SOURCES = tuple(T.SOURCES) + (SOURCE,)
    orig = T.cand_path
    if not getattr(orig, "_levp_patched", False):
        def cand_path(sym, source="pool"):
            return levp_file(sym) if source == SOURCE else orig(sym, source)
        cand_path._levp_patched = True
        T.cand_path = cand_path
    orig_child = T.child_argv
    if not getattr(orig_child, "_levp_patched", False):
        def child_argv(sym, era, name, source="pool"):
            if source != SOURCE:
                return orig_child(sym, era, name, source)
            return [sys.executable, "-u", "-X", "utf8", os.path.abspath(__file__)] + (["--family", FAMILY] if FAMILY != "lever" else []) + ["--one", sym, era, name]
        child_argv._levp_patched = True
        T.child_argv = child_argv


def status(sym: str, log=print, store: str = None, run_path=None) -> dict:
    """The candidates of the pair and how many of their two run documents exist."""
    import t509_rank_transfer as T
    run_path = run_path or T.run_path
    with io.open(levp_file(sym, store), encoding="utf-8") as f:
        c = json.load(f)
    done = {e: sum(1 for nm in c["chosen"] if nm != "champion" and os.path.exists(run_path(sym, e, nm))) for e in ("early", "mid")}
    log("[%s] %s: %d %s candidates (arms %s), documents done: early %d, mid %d" % (TASK, sym, len(c["chosen"]) - 1, NOUN, c["arms"], done["early"], done["mid"]))
    return done


def stuck_days(rows: list, G) -> float:
    """Days beyond day 180 of the baskets of 180 days or more (additive over the stream, so the churn of baskets nets out)."""
    return sum(r[G.LIFE] - 180.0 for r in rows if r[G.LIFE] >= 180.0)


def real_metric(doc: dict, era: str) -> dict:
    """{income, floor, yearly, trades} of a run document over its history window (t514 cell_metric: the piggy floor on the hourly curves) plus the two parts of the income as t508 measure() defines them: `closed` = the
    profit of the cycles closed in the window, `terminal` = the floating result of the last hour (the END MARK of the baskets still open). A part sum that does not give the income is refused (a definition drift)."""
    import t508_floor_levers as T8
    import t514_lever_tournament as K
    d0, d1 = T8.COMMON_ERA[era]
    a, b = T8._ep(d0), T8._ep(d1)
    m = K.cell_metric(doc, a, b)
    leg = K.adjusted_leg(doc, a, b)
    m["closed"] = sum(p for _t, p in leg["cycles"])
    m["terminal"] = leg["hours"][-1][1] if leg["hours"] else 0.0
    if abs(m["closed"] + m["terminal"] - m["income"]) > 1e-6 * max(1.0, abs(m["income"])):
        raise ValueError("the income %r is not the closed part %r plus the end mark %r" % (m["income"], m["closed"], m["terminal"]))
    return m


def compare(syms, eras=("early", "mid"), pool: str = None, reader=None, base_of=None, metric=None, store: str = None, log=print) -> tuple:
    """(units, missing): one unit per (pair, window, lever document) against its BASE document - the ceiling-15 twin p15_<hex> when it exists, else the f_ parent; `ceiling` of a unit holds the ARM label so that
    the block functions of t594_ceiling_paired read the arms as groups."""
    import gzip
    import t594_age_report as AR
    import t594_ceiling_paired as P
    import t594_geometry_hangs as G
    pool = pool or G.POOL
    base_of = base_of or G.real_base_of()
    metric = metric or real_metric
    reader = reader or (lambda p: json.load(gzip.open(p, "rt", encoding="utf-8")))
    units, missing = [], []
    for sym in syms:
        with io.open(levp_file(sym, store), encoding="utf-8") as f:
            c = json.load(f)
        for e in eras:
            win = ERA_WINDOW[e]
            for nm in c["chosen"]:
                if nm == "champion":
                    continue
                par = c["parent_of"][nm]
                l_path = os.path.join(pool, "%s_%s_%s.json.gz" % (sym, nm, win))
                t_path = os.path.join(pool, "%s_%s_%s.json.gz" % (sym, twin_name(nm), win))
                f_path = os.path.join(pool, "%s_%s_%s.json.gz" % (sym, par, win))
                basis = "twin" if os.path.exists(t_path) else "parent"
                b_path = t_path if basis == "twin" else f_path
                if not (os.path.exists(l_path) and os.path.exists(b_path)):
                    missing.append((sym, e, nm, par))
                    continue
                dl, db = reader(l_path), reader(b_path)
                rl, _el = G.rows_of_doc(dl, dict(base_of(sym), **(dl.get("config_patch") or {})), sym, "q", win[:4])
                rb, _eb = G.rows_of_doc(db, dict(base_of(sym), **(db.get("config_patch") or {})), sym, "f", win[:4])
                ml, mb = metric(dl, e), metric(db, e)
                u = {"sym": sym, "era": e, "name": nm, "parent": par, "ceiling": c["arm_of"][nm], "arm": c["arm_of"][nm], "basis": basis, "side_years": sum(x[G.LIFE] for x in _el), "path": l_path,
                     "low": P.unit_counts(rl, G), "par": P.unit_counts(rb, G), "stuck": (stuck_days(rl, G), stuck_days(rb, G)), "churn": AR.long_churn(db, dl, AR.real_ep),
                     "blk365": (P.long_blocks(dl, 365), P.long_blocks(db, 365)), "blk730": (P.long_blocks(dl, 730), P.long_blocks(db, 730)),
                     "m_low": ml, "m_par": mb, "verdict": AR.tie_verdict(mb["yearly"], ml["yearly"]), "trades_ratio": (ml["trades"] / float(mb["trades"])) if mb["trades"] else None,
                     "floor_ratio": (ml["floor"] / float(mb["floor"])) if mb["floor"] else None, "seconds": dl.get("seconds") or 0.0, "mtime": os.path.getmtime(l_path),
                     "changed": not P.same_cycles(dl, db), "stop_low": P.stopped_out(dl), "stop_par": P.stopped_out(db)}
                units.append(u)
    return units, missing


def _med(v: list):
    v = sorted(x for x in v if x is not None)
    if not v:
        return None
    n = len(v)
    return v[n // 2] if n % 2 else 0.5 * (v[n // 2 - 1] + v[n // 2])


def table(units: list, arms: tuple = None) -> list:
    """Per arm: units, days beyond day 180 and baskets of a year or more (base -> arm), the churn of long baskets, the money by the yearly ratio (won / lost / tied), the sum of the change of income, the median trades and floor ratios."""
    arms = tuple(arms or ARMS)
    L = ["arm   | units | days beyond day 180: base -> arm | baskets >= 365 d: base -> arm | long baskets out / in | yearly ratio won / lost / tied | sum d income | median trades x | median floor x"]
    for arm in arms:
        U = [u for u in units if u["arm"] == arm]
        if not U:
            continue
        sb, sa = sum(u["stuck"][1] for u in U), sum(u["stuck"][0] for u in U)
        yb, ya = sum(u["par"]["n365"] for u in U), sum(u["low"]["n365"] for u in U)
        out, inn = sum(u["churn"]["out"] for u in U), sum(u["churn"]["in"] for u in U)
        w, lo, ti = (sum(1 for u in U if u["verdict"] == v) for v in ("win", "loss", "tie"))
        d_inc = sum(u["m_low"]["income"] - u["m_par"]["income"] for u in U)
        tr, fl = _med([u["trades_ratio"] for u in U]), _med([u["floor_ratio"] for u in U])
        L.append("%-5s | %5d | %9.0f -> %-9.0f %5s | %6d -> %-6d | %9d / %-4d | %12d / %d / %d | %12.0f | %15s | %14s" % (
            arm, len(U), sb, sa, ("%+.0f%%" % (100.0 * (sa - sb) / sb)) if sb else "-", yb, ya, out, inn, w, lo, ti, d_inc, ("x%.2f" % tr) if tr is not None else "-", ("x%.2f" % fl) if fl is not None else "-"))
    return L


def episode_lines(units: list) -> list:
    """The block reading per arm (blocks = pair x window x half-year of the open date), year-long and two-year baskets, with the direction of the blocks."""
    import t594_ceiling_paired as P
    L = ["EPISODE BLOCKS (blocks = pair x window x half-year of the open date, %d resamples, seed %d; ratio = arm baskets over base baskets):" % (P.BOOT_N, P.BOOT_SEED)]
    for arm in ARMS:
        for what, key in (("year-long", "blk365"), ("two-year", "blk730")):
            r, lo, hi, nb = P.block_ratio(units, (arm,), key)
            up, same, down = P.block_signs(units, (arm,), key)
            L.append("  %-5s %-9s ratio %.2f [%.2f, %.2f] over %d blocks; arm above / equal / below the base in %d / %d / %d blocks" % (arm, what, r, lo, hi, nb, up, same, down))
    return L


def score(units: list, missing: list) -> list:
    """predict_1014a as lines, HIT or MISS with the number."""
    L = []
    ch = [u for u in units if u["changed"]]
    a = len(ch) / float(len(units)) if units else 0.0
    L.append("%s (1) the lever fires: %d of %d lever documents differ from their base (%.1f%%; hit at least 95%%); %d documents missing" % ("HIT " if a >= 0.95 else "MISS", len(ch), len(units), 100 * a, len(missing)))
    for k, (arm, need) in enumerate((("tp70", STUCK_TP), ("st130", STUCK_ST)), 2):
        U = [u for u in units if u["arm"] == arm]
        sb, sa = sum(u["stuck"][1] for u in U), sum(u["stuck"][0] for u in U)
        red = (sb - sa) / sb if sb else float("nan")
        L.append("%s (%d) days beyond day 180, %s: %.0f -> %.0f, %s lower (hit: at least %.0f%% lower; blocks below / equal / above the base on the year-long baskets in the EPISODE lines)" % (
            "HIT " if (red == red and red >= need) else "MISS", k, arm, sb, sa, ("%.1f%%" % (100 * red)) if red == red else "nan", 100 * need))
    parts, ok = [], True
    for arm, lim, hi_ok in (("tp70", WIN_TP, False), ("st130", WIN_ST, True)):
        U = [u for u in units if u["arm"] == arm]
        w = sum(1 for u in U if u["verdict"] == "win")
        share = w / float(len(U)) if U else float("nan")
        good = (share == share) and (share >= lim if hi_ok else share <= lim)
        ok = ok and good
        parts.append("%s wins in %d of %d units (%.1f%%; hit: %s %.0f%%)" % (arm, w, len(U), 100 * share if share == share else float("nan"), "at least" if hi_ok else "at most", 100 * lim))
    L.append("%s (4) money by the yearly ratio, base = the twin: %s" % ("HIT " if ok else "MISS", "; ".join(parts)))
    tp, st = _med([u["trades_ratio"] for u in units if u["arm"] == "tp70"]), _med([u["trades_ratio"] for u in units if u["arm"] == "st130"])
    L.append("%s (5) median trades ratio: tp70 %s (hit: at least %.2f), st130 %s (hit: at most %.2f)" % ("HIT " if (tp is not None and tp >= TRADES_TP and st is not None and st <= TRADES_ST) else "MISS",
                                                                                                   ("%.2f" % tp) if tp is not None else "-", TRADES_TP, ("%.2f" % st) if st is not None else "-", TRADES_ST))
    wall = ((max(u["mtime"] for u in units) - min(u["mtime"] for u in units) + min(u["seconds"] for u in units)) / 3600.0) if units else 0.0
    work = sum(u["seconds"] for u in units) / 3600.0
    L.append("%s (6) cost: %d documents, %.2f worker-hours, wall time about %.2f h (first to last file plus the shortest run; hit: at most %.0f h)" % ("HIT " if wall <= MAX_WALL_H else "MISS", len(units), work, wall, MAX_WALL_H))
    return L


def _share(w: int, lo: int) -> float:
    return w / float(w + lo) if (w + lo) else float("nan")


def window_lines(units: list) -> list:
    """Both halves of the history, per arm (a conclusion drawn on halves is stated on BOTH): units, the yearly ratio won / lost / tied, the sum of the change of income, the median floor and trades ratios."""
    L = ["BY WINDOW (arm | window | units | yearly ratio won / lost / tied | sum d income | median floor x | median trades x):"]
    for arm in ARMS:
        for e in ("early", "mid"):
            U = [u for u in units if u["arm"] == arm and u["era"] == e]
            if not U:
                continue
            w, lo, ti = (sum(1 for u in U if u["verdict"] == v) for v in ("win", "loss", "tie"))
            fl, tr = _med([u["floor_ratio"] for u in U]), _med([u["trades_ratio"] for u in U])
            L.append("  %-5s %-5s %4d | %3d / %3d / %3d | %12.0f | %7s | %7s" % (arm, e, len(U), w, lo, ti, sum(u["m_low"]["income"] - u["m_par"]["income"] for u in U),
                                                                              ("x%.2f" % fl) if fl is not None else "-", ("x%.2f" % tr) if tr is not None else "-"))
    return L


def leg_lines(units: list) -> list:
    """The yearly ratio won / lost / tied per leg and arm (the legs are separate tapes: a verdict that lives on one leg is one episode)."""
    L = ["BY LEG (yearly ratio won / lost / tied per arm):"]
    for sym in sorted({u["sym"] for u in units}):
        bits = []
        for arm in ARMS:
            U = [u for u in units if u["sym"] == sym and u["arm"] == arm]
            if U:
                bits.append("%s %d / %d / %d" % (arm, sum(1 for u in U if u["verdict"] == "win"), sum(1 for u in U if u["verdict"] == "loss"), sum(1 for u in U if u["verdict"] == "tie")))
        L.append("  %-7s %s" % (sym, " | ".join(bits)))
    return L


def skipped_of(syms: list, store: str = None) -> list:
    """The (arm, candidate) pairs the candidate documents of the legs record as not run, each with its leg."""
    out = []
    for sym in syms:
        with io.open(levp_file(sym, store), encoding="utf-8") as f:
            c = json.load(f)
        out.extend(dict(x, sym=sym) for x in (c.get("skipped") or []))
    return out


def skip_lines(skipped: list) -> list:
    """The pairs that were not run, per arm and reason."""
    if not skipped:
        return ["SKIPPED BEFORE THE RUN: none"]
    cnt = {}
    for x in skipped:
        key = (x["arm"], x["why"].split(":")[0])
        cnt[key] = cnt.get(key, 0) + 1
    return ["SKIPPED BEFORE THE RUN (%d pairs; an arm that leaves the candidate's lot ladder as it is, or repeats an earlier arm's patch, is not run - lt7 is then read only where it differs from lc4):" % len(skipped)] + [
        "  %-5s %3d  %s" % (a, n, why) for (a, why), n in sorted(cnt.items())]


def split_lines(units: list) -> list:
    """The two parts of the income per arm (arm minus twin, summed over the units): the closed profit of the window and the floating result of the last hour. A hanging basket is valued at its end mark, so an income that
    moves only through the end mark is paper and one that moves through the closed part is cash; the units whose documents carry no split are left out and counted in the last column."""
    L = ["CLOSED PART AND END MARK (income = closed profit of the window + floating result of the last hour; arm minus twin, summed over the units):",
         "  arm   | units | d income | d closed | d end mark | closed higher in | end mark higher in | without the split"]
    for arm in ARMS:
        U = [u for u in units if u["arm"] == arm]
        if not U:
            continue
        S = [u for u in U if u["m_low"].get("closed") is not None and u["m_par"].get("closed") is not None]
        di = sum(u["m_low"]["income"] - u["m_par"]["income"] for u in S)
        dc = sum(u["m_low"]["closed"] - u["m_par"]["closed"] for u in S)
        dt = sum(u["m_low"]["terminal"] - u["m_par"]["terminal"] for u in S)
        hc = sum(1 for u in S if u["m_low"]["closed"] > u["m_par"]["closed"])
        ht = sum(1 for u in S if u["m_low"]["terminal"] > u["m_par"]["terminal"])
        L.append("  %-5s | %5d | %8.0f | %8.0f | %10.0f | %16d | %18d | %d" % (arm, len(S), di, dc, dt, hc, ht, len(U) - len(S)))
    return L


def unit_lines(units: list) -> list:
    """One line per unit (candidate x window), the appendix of a report: the verdict, the ratios against the twin, the change of income with its two parts, the days beyond day 180 and the baskets of a year or more (arm / twin)."""
    def part(u, k):
        a, b = u["m_low"].get(k), u["m_par"].get(k)
        return ("%10.0f" % (a - b)) if (a is not None and b is not None) else "         -"
    L = ["UNITS (sym era name | verdict | trades x | floor x | d income | d closed | d end mark | days beyond 180 arm / twin | baskets >= 365 d arm / twin | cycles changed):"]
    for u in sorted(units, key=lambda u: (u["sym"], u["era"], ARMS.index(u["arm"]) if u["arm"] in ARMS else len(ARMS), u["name"])):
        L.append("  %-7s %-5s %-13s | %-4s | %7s | %7s | %s | %s | %s | %7.0f / %-7.0f | %3d / %-3d | %s" % (
            u["sym"], u["era"], u["name"], u["verdict"], ("x%.3f" % u["trades_ratio"]) if u["trades_ratio"] is not None else "-", ("x%.3f" % u["floor_ratio"]) if u["floor_ratio"] is not None else "-",
            part(u, "income"), part(u, "closed"), part(u, "terminal"), u["stuck"][0], u["stuck"][1], u["low"]["n365"], u["par"]["n365"], "yes" if u["changed"] else "no"))
    return L


def score_lot(units: list, missing: list, skipped: list = None) -> list:
    """predict_1017a as lines, HIT or MISS with the number; the claims are the prediction's, scored one by one."""
    L = []
    by = {a: [u for u in units if u["arm"] == a] for a in LOT_ARMS}
    nan = float("nan")

    def line(ok, item, arm, text):
        L.append("%s %s %-4s %s" % ("HIT " if ok else "MISS", item, arm, text))

    for a in LOT_ARMS:
        U = by[a]
        ch = sum(1 for u in U if u["changed"])
        sh = ch / float(len(U)) if U else nan
        line(sh == sh and sh >= LOT_FIRE, "(1)", a, "fires: %d of %d units differ from the twin (%s; hit: at least %.0f%%)%s" % (
            ch, len(U), ("%.1f%%" % (100 * sh)) if sh == sh else "-", 100 * LOT_FIRE, ("; %d documents missing, %d pairs skipped before the run" % (len(missing), len(skipped or []))) if a == LOT_ARMS[0] else ""))
    for a in LOT_ARMS:
        U = by[a]
        sb, sa = sum(u["stuck"][1] for u in U), sum(u["stuck"][0] for u in U)
        red = (sb - sa) / sb if sb else nan
        if a == "ls2":
            good, need = red == red and red < LOT_STUCK_LS2, "lower by less than %.0f%%" % (100 * LOT_STUCK_LS2)
        else:
            good, need = red == red and red >= LOT_STUCK[a], "lower by at least %.0f%%" % (100 * LOT_STUCK[a])
        line(good, "(2)", a, "days beyond day 180, twin -> arm: %.0f -> %.0f, %s lower (hit: %s)" % (sb, sa, ("%.1f%%" % (100 * red)) if red == red else "nan", need))
    for a in ("lc4", "lt7"):
        U = by[a]
        yb, ya = sum(u["par"]["n365"] for u in U), sum(u["low"]["n365"] for u in U)
        line(bool(U) and ya <= yb, "(3)", a, "baskets of 365 days or more, twin -> arm: %d -> %d (hit: not more than the twin's)" % (yb, ya))
    for a in LOT_ARMS:
        fl = _med([u["floor_ratio"] for u in by[a]])
        if a == "ls2":
            good, need = fl is not None and fl < 1.0, "below 1.0"
        else:
            good, need = fl is not None and fl > LOT_FLOOR[a], "above %.2f" % LOT_FLOOR[a]
        line(good, "(4)", a, "median floor ratio %s (hit: %s)" % (("x%.3f" % fl) if fl is not None else "-", need))
    for a in LOT_ARMS:
        w, lo = sum(1 for u in by[a] if u["verdict"] == "win"), sum(1 for u in by[a] if u["verdict"] == "loss")
        ti = sum(1 for u in by[a] if u["verdict"] == "tie")
        sh = _share(w, lo)
        if a == "ls2":
            good, need = sh == sh and LOT_LS2_BAND[0] <= sh <= LOT_LS2_BAND[1], "between %.0f%% and %.0f%%" % (100 * LOT_LS2_BAND[0], 100 * LOT_LS2_BAND[1])
        else:
            good, need = sh == sh and sh <= LOT_WIN[a], "at most %.0f%%" % (100 * LOT_WIN[a])
        line(good, "(5)", a, "wins %d, loses %d, ties %d of %d units: %s of the decided (hit: %s)" % (w, lo, ti, len(by[a]), ("%.1f%%" % (100 * sh)) if sh == sh else "-", need))
    for a in ("lc4", "lt7"):
        U = by[a]
        d = sum(u["m_low"]["income"] - u["m_par"]["income"] for u in U)
        line(bool(U) and d > 0, "(6)", a, "sum of the change of income over %d units: %+.0f (hit: positive)" % (len(U), d))
    tr4, trs = _med([u["trades_ratio"] for u in by["lc4"]]), _med([u["trades_ratio"] for u in by["ls2"]])
    line(tr4 is not None and tr4 >= 1.0, "(7)", "lc4", "median trades ratio %s (hit: at least 1.0)" % (("%.3f" % tr4) if tr4 is not None else "-"))
    line(trs is not None and trs <= 1.0, "(7)", "ls2", "median trades ratio %s (hit: at most 1.0)" % (("%.3f" % trs) if trs is not None else "-"))
    cells = {}
    for u in by["lc4"]:
        c = cells.setdefault((u["sym"], u["era"]), [0, 0])
        c[0] += 1 if u["verdict"] == "win" else 0
        c[1] += 1 if u["verdict"] == "loss" else 0
    qual = {k: v for k, v in cells.items() if v[0] + v[1] >= LOT_CELL_MIN}
    won = sum(1 for v in qual.values() if v[0] > v[1])
    line(bool(qual) and 2 * won <= len(qual), "(8)", "lc4", "cell majorities: lc4 wins the majority in %d of the %d cells (leg x window) with at least %d decided units (hit: at most half)" % (won, len(qual), LOT_CELL_MIN))
    work = sum(u["seconds"] for u in units) / 3600.0
    line(work <= LOT_HOURS, "(9)", "all", "cost: %d documents, %.2f worker-hours (hit: at most %.0f)" % (len(units), work, LOT_HOURS))
    so = {a: sum(1 for u in by[a] if u["stop_low"] and not u["stop_par"]) for a in LOT_ARMS}
    L.append("INFO  new stop-outs (the arm stopped out, the twin did not): %s" % ", ".join("%s %d" % (a, so[a]) for a in LOT_ARMS))
    return L


def smoke(sym: str, era: str, name: str, base, c: dict, dl: dict, db: dict) -> list:
    """The mini-run JUDGED BY NUMBER. `c` = the pair's levp document, `dl` / `db` = the lever run document and its base document (twin or parent). Each line is HIT or MISS: the drawn patch is in the document, the
    config the run builds validates, the scaled fields are the parent's scaled by the arm's factor (printed), and the cycles differ from the base's (a document equal to its base means the lever did nothing)."""
    import t514_lever_tournament as K
    arm = c["arm_of"][name]
    cp = dl.get("config_patch") or {}
    want = c["patch"][name]
    miss = {k: (cp.get(k), v) for k, v in want.items() if cp.get(k) != v}
    bcfg = dict(dataclasses.asdict(base), **(db.get("config_patch") or {}))
    exp = K.patch_for(arm, bcfg, None)
    bad_scale = {k: (cp.get(k), v) for k, v in exp.items() if cp.get(k) != v}
    bad = dataclasses.replace(base, **cp).validate()
    from_to = ", ".join("%s %s -> %s" % (k.replace("_base_pips", ""), bcfg.get(k), cp.get(k)) for k in sorted(exp))
    ca, cb = dl["cycles_raw"], db["cycles_raw"]
    same = len(ca) == len(cb) and all(abs((x.get("profit") or 0) - (y.get("profit") or 0)) < 1e-9 for x, y in zip(ca, cb))
    n365 = lambda cy: sum(1 for x in cy if (x.get("lifetime_hours") or 0) / 24.0 >= 365)                                                  # noqa: E731
    return ["%s: the document's config_patch carries the drawn patch (%d fields; differing: %s)" % ("HIT " if not miss else "MISS", len(want), miss or "none"),
            "%s: the config the run builds validates (%s)" % ("HIT " if not bad else "MISS", "; ".join(bad)[:200] or "no problems"),
            "%s: the %s fields are the base's scaled (%s; differing: %s)" % ("HIT " if (not bad_scale and exp) else "MISS", arm, from_to or "no field", bad_scale or "none"),
            "%s: %d cycles against the base's %d (year-long %d against %d)%s" % ("HIT " if not same else "MISS", len(ca), len(cb), n365(ca), n365(cb), " (IDENTICAL profits: the lever did nothing)" if same else "")]


def header(now: str = None, legs: str = None) -> list:
    """The two head lines of a --score report: the title and the provenance stamp (a report cited by a finding must carry one)."""
    import datetime as dt
    import provenance
    now = now or dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    if FAMILY == "lot":
        return ["T-434: THE PAIRED LOT-SHAPE COMPARISON ON UNSELECTED CANDIDATES (scripts/t594_lever_paired.py --family lot --score, %s)" % now,
                provenance.stamp(profile="те же первые 8 неотобранных кандидатов пула на пару (" + (legs or "EURCAD, USDJPY") + ") с формами лестницы лотов (кап x4; множитель с 7-го колена и кап x4; цепочка лотов на два колена позже; кап x2) против близнецов при потолке 15 на нынешнем ядре; драйвер по сторонам, история без стоп-аута, депозит 1e7",
                                 units={"деньги": "единицы счёта документов; пол копилкой по часовым кривым (T-411)"}, window="2010-05-20..2022-05-01",
                                 source="документы logs/t485_hist/pool (имена lc4_, lt7_, ls2_, lc2_ и близнецы p15_, родители f_; в gitignore): числа выписаны сюда")]
    return ["T-595: THE PAIRED LEVER COMPARISON (scripts/t594_lever_paired.py --score, %s)" % now,
            provenance.stamp(profile="те же первые 8 неотобранных кандидатов пула на пару (" + (legs or "EURCAD, USDJPY") + ") с базовым тейком x0.7 или базовым шагом x1.3 против близнецов при потолке 15 на нынешнем ядре; драйвер по сторонам, история без стоп-аута, депозит 1e7",
                             units={"деньги": "единицы счёта документов; пол копилкой по часовым кривым (T-411)"}, window="2010-05-20..2022-05-01",
                             source="документы logs/t485_hist/pool (имена q70_, w13_ и близнецы p15_, родители f_; в gitignore): числа выписаны сюда")]


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--family", choices=sorted(FAMILIES), default="lever", help="lever = T-595 (tp70, st130); lot = T-434 (the lot-ladder shape arms)")
    ap.add_argument("--candidates", metavar="SYM")
    ap.add_argument("--n", type=int, default=N)
    ap.add_argument("--run", metavar="SYM")
    ap.add_argument("--eras", default="early,mid")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--one", nargs=3, metavar=("SYM", "ERA", "NAME"))
    ap.add_argument("--status", metavar="SYM")
    ap.add_argument("--smoke", nargs=3, metavar=("SYM", "ERA", "NAME"))
    ap.add_argument("--score", action="store_true")
    ap.add_argument("--legs", default=",".join(("EURCAD", "USDJPY")))
    ap.add_argument("--units", action="store_true", help="with --score of the lot family: append one line per unit")
    ap.add_argument("--self-test", action="store_true")
    return ap


def _self_test_lot(check, base) -> None:
    """The lot family of the self-test (T-434): the switch, the names, the source, the document with its skipped pairs, compare, the lines and the scorecard of predict_1017a. Every expected number is worked out by hand
    from the arithmetic of the ladder (factor 1.6 from knee 3 on a 0.01 head lot, the cap 8.0 x 0.01 first binding at knee 7), not read back from the code."""
    import contextlib
    import gzip
    import tempfile
    import t363_geometry as T3
    import t509_rank_transfer as T509
    fam0 = FAMILY
    try:
        try:
            use_family("nope")
            check(False, "an unknown family is refused")
        except ValueError:
            pass
        check(FAMILY == fam0 and ARMS == FAMILIES[fam0][1], "a refused switch changes nothing")
        use_family("lot")
        check(FAMILY == "lot" and SOURCE == "lotp" and ARMS == ("lc4", "lt7", "ls2", "lc2") and TASK == "T-434" and NOUN == "lot-shape", (FAMILY, SOURCE, ARMS, TASK, NOUN))
        check(lname("lc4", "f_13b857df") == "lc4_13b857df" and lname("lt7", "f_00000001") == "lt7_00000001" and parent_name("ls2_13b857df") == "f_13b857df" and twin_name("lc2_13b857df") == "p15_13b857df", "lot names")
        check(levp_file("S", "X").endswith(os.path.join("X", "lotp_S.json")) and levp_file("S").startswith(T509.STORE) and levp_file("S").endswith("lotp_S.json"), "lot file")
        saved_t = (T509.SOURCES, T509.cand_path, T509.child_argv)
        try:
            install()
            check("lotp" in T509.SOURCES and T509.cand_path("EURCAD", "lotp") == levp_file("EURCAD") and os.path.basename(T509.cache_path("EURCAD", "lotp")) == "metrics_lotp_EURCAD.json", "the lot source is routed")
            check(T509.child_argv("EURCAD", "early", "lc4_x", "lotp") == [sys.executable, "-u", "-X", "utf8", os.path.abspath(__file__), "--family", "lot", "--one", "EURCAD", "early", "lc4_x"], "the child gets the family")
        finally:
            T509.SOURCES, T509.cand_path, T509.child_argv = saved_t
        # the ladder the design below relies on: a 0.01 head lot, factor 1.6 from knee 3 (lot 3 = 0.016 -> 0.02, ...), the cap 8.0 x 0.01 = 0.08 first binds at knee 7 (0.1049 -> 0.08)
        lbase = dataclasses.replace(base, multi_lots_factor_base_buy=1.6, multi_lots_factor_base_sell=1.6, max_lot_base_buy=8.0, max_lot_base_sell=8.0, mult_start_base_buy=3, mult_start_base_sell=3,
                                    mult_stop_base_buy=15, mult_stop_base_sell=15, multi_lots_level2_start_base_buy=0, multi_lots_level2_start_base_sell=0, lots_base_buy=0.01, lots_base_sell=0.01)
        check(lbase.validate() == [], lbase.validate())
        lots0 = T3.ladder(T3.eng_of(dataclasses.asdict(lbase), "buy"))["lots"]
        check(lots0[:8] == [0.01, 0.01, 0.02, 0.03, 0.04, 0.07, 0.08, 0.08] and len(lots0) == 15 and lots0[-1] == 0.08, lots0)
        check(not ladder_same(lbase, {}, {"max_lot_base_buy": 32.0, "max_lot_base_sell": 32.0}) and ladder_same(lbase, {}, {"max_lot_base_buy": 8.0}) and ladder_same(lbase, {}, {}), "the cap x4 changes lots, the same cap does not")
        flat = {"mult_start_base_buy": 5, "mult_start_base_sell": 5, "mult_stop_base_buy": 2, "mult_stop_base_sell": 2}                   # a stop below the start: a flat ladder (every lot is the head lot)
        check(ladder_same(lbase, flat, dict(flat, max_lot_base_buy=32.0, max_lot_base_sell=32.0)) and ladder_same(lbase, flat, dict(flat, mult_start_base_buy=7, mult_start_base_sell=7)), "a flat ladder never reaches a cap")
        check(not ladder_same(lbase, {}, {"mult_start_base_sell": 5}), "one side is enough to differ")
        # the document: five parents; P1 runs every arm, P2 is a flat ladder (nothing changes), P3 starts at knee 7 (lt7 repeats lc4), P4 has the cap at the clamp (lc4 and lc2 change nothing), P5 is invalid
        p3 = {"mult_start_base_buy": 7, "mult_start_base_sell": 7, "multi_lots_factor_base_buy": 2.0, "multi_lots_factor_base_sell": 2.0, "max_lot_base_buy": 4.0, "max_lot_base_sell": 4.0}
        lparents = [("f_00000001", {}), ("f_00000002", flat), ("f_00000003", p3), ("f_00000004", {"max_lot_base_buy": 50.0, "max_lot_base_sell": 50.0}), ("f_00000005", {"close_all_orders_daily_minute": 99}), ("f_00000006", {})]
        ld = levers_doc("EURCAD", lbase, lparents, ("cat", "run"))
        check(ld["chosen"] == ["champion", "lc4_00000001", "lc4_00000003", "lc4_00000006", "lt7_00000001", "lt7_00000004", "lt7_00000006", "ls2_00000001", "ls2_00000003", "ls2_00000004", "ls2_00000006", "lc2_00000001", "lc2_00000003", "lc2_00000006"], ld["chosen"])
        check(all(ld["patch"][a + "_00000006"] == ld["patch"][a + "_00000001"] for a in ("lc4", "lt7", "ls2", "lc2")), "a repeated patch is a duplicate only within one parent: the sixth parent equals the first and runs all four arms")
        check(ld["source"] == "lotp" and ld["arms"] == ["lc4", "lt7", "ls2", "lc2"] and ld["n"] == 6 and ld["arm_of"]["lt7_00000004"] == "lt7" and ld["parent_of"]["ls2_00000003"] == "f_00000003" and set(ld["patch"]) == set(ld["chosen"][1:]), ld["chosen"])
        check(ld["note"] == "T-434 paired lot-ladder shapes: the first 6 candidates of the fresh set with lc4 (lot cap x4), lt7 (multiplier from knee 7 and lot cap x4), ls2 (lot chain 2 knees later), lc2 (lot cap x2)", ld["note"])
        check(ld["patch"]["lc4_00000001"] == {"max_lot_base_buy": 32.0, "max_lot_base_sell": 32.0} and ld["patch"]["lc2_00000001"] == {"max_lot_base_buy": 16.0, "max_lot_base_sell": 16.0}, "the cap x4 and x2 of the baseline's 8.0")
        check(ld["patch"]["lt7_00000001"] == {"mult_start_base_buy": 7, "mult_start_base_sell": 7, "mult_stop_base_buy": 15, "mult_stop_base_sell": 15, "max_lot_base_buy": 32.0, "max_lot_base_sell": 32.0}
              and ld["patch"]["ls2_00000001"] == {"mult_start_base_buy": 5, "mult_start_base_sell": 5, "mult_stop_base_buy": 15, "mult_stop_base_sell": 15}, "the tail and the shifted chain")
        check(ld["patch"]["lc4_00000003"] == dict(p3, max_lot_base_buy=16.0, max_lot_base_sell=16.0) and ld["patch"]["ls2_00000003"] == dict(p3, mult_start_base_buy=9, mult_start_base_sell=9, mult_stop_base_buy=15, mult_stop_base_sell=15),
              "the parent's own fields stay under the arm's")
        check(ld["patch"]["lt7_00000004"] == {"max_lot_base_buy": 50.0, "max_lot_base_sell": 50.0, "mult_start_base_buy": 7, "mult_start_base_sell": 7, "mult_stop_base_buy": 15, "mult_stop_base_sell": 15}, ld["patch"]["lt7_00000004"])
        sk = {x["name"]: x["why"] for x in ld["skipped"]}
        check(len(ld["skipped"]) == 11 and len(sk) == 11 and sk["lt7_00000003"] == "the same patch as lc4" and all(sk[n] == "the lot ladder stays as the candidate's own" for n in ("lc4_00000002", "lt7_00000002", "ls2_00000002", "lc2_00000002"))
              and sk["lc4_00000004"].startswith("the arm changes nothing: ") and sk["lc2_00000004"].startswith("the arm changes nothing: ")
              and all(sk[n].startswith("invalid: ") and "close_all_orders_daily_minute" in sk[n] for n in ("lc4_00000005", "lt7_00000005", "ls2_00000005", "lc2_00000005")), sk)
        check(all(x["arm"] == x["name"].split("_")[0] and x["parent"] == "f_" + x["name"].split("_")[1] for x in ld["skipped"]), "a skipped record names its arm and parent")
        lev = dataclasses.replace(lbase)
        check(levers_doc("EURCAD", lev, lparents[:1], ("cat", "run"), arms=("lc4",))["chosen"] == ["champion", "lc4_00000001"], "an explicit arms tuple is honoured")
        sl = skip_lines(ld["skipped"])
        check(sl[0].startswith("SKIPPED BEFORE THE RUN (11 pairs;") and len(sl) == 12 and sum(int(x.split()[1]) for x in sl[1:]) == 11 and "  lt7     1  the same patch as lc4" in sl and "  lc4     1  invalid" in sl and "  lc4     1  the arm changes nothing" in sl and "  ls2     1  the lot ladder stays as the candidate's own" in sl and skip_lines([]) == ["SKIPPED BEFORE THE RUN: none"], sl)
        with tempfile.TemporaryDirectory() as td:
            with io.open(levp_file("SYM", td), "w", encoding="utf-8") as f:
                json.dump(ld, f)
            so = skipped_of(["SYM"], store=td)
            check(len(so) == 11 and all(x["sym"] == "SYM" for x in so) and so[0]["name"] == ld["skipped"][0]["name"], so[:1])
        # compare() in the lot family: a twin, a lot document with a stop-out, an unchanged document and a parent as the base
        with tempfile.TemporaryDirectory() as td:
            cd = {"chosen": ["champion", "lc4_aaaaaaaa", "lt7_aaaaaaaa", "ls2_bbbbbbbb"], "arm_of": {"lc4_aaaaaaaa": "lc4", "lt7_aaaaaaaa": "lt7", "ls2_bbbbbbbb": "ls2"},
                  "parent_of": {"lc4_aaaaaaaa": "f_aaaaaaaa", "lt7_aaaaaaaa": "f_aaaaaaaa", "ls2_bbbbbbbb": "f_bbbbbbbb"}}
            os.makedirs(os.path.join(td, "store"))
            with io.open(levp_file("SYM", os.path.join(td, "store")), "w", encoding="utf-8") as f:
                json.dump(cd, f)

            def cyc(life_days, levels, o="2010-06-01T00:00:00", profit=1.0):
                return {"direction": 1, "open_time": o, "close_time": "2010-12-01T00:00:00", "lifetime_hours": life_days * 24.0, "closed": True, "levels": levels, "profit": profit}

            def put(name, cycles, extra=None):
                d = {"cycles_raw": cycles, "config_patch": {}, "seconds": 10.0}
                d.update(extra or {})
                with gzip.open(os.path.join(td, "SYM_%s_2010-05-20_2014-12-01.json.gz" % name), "wt", encoding="utf-8") as f:
                    json.dump(d, f)
            long_ = [cyc(400, 12), cyc(10, 2, "2012-06-01T00:00:00")]
            put("p15_aaaaaaaa", long_)
            put("lc4_aaaaaaaa", [cyc(200, 12, profit=2.0), cyc(10, 2, "2012-06-01T00:00:00")], {"stop_out": {"outcome": {"stopped_out": True}}})        # a different profit: same_cycles reads open time, close time and profit, not the life
            put("lt7_aaaaaaaa", long_)
            put("f_bbbbbbbb", [cyc(300, 9)])
            put("ls2_bbbbbbbb", [cyc(300, 9)])
            base_of = lambda sym: {"grid_step_base_pips_buy": 10, "grid_step_base_pips_sell": 10, "take_proffit_base_pips_buy": 20, "take_proffit_base_pips_sell": 20,        # noqa: E731
                                   "max_open_orders_base_buy": 15, "max_open_orders_base_sell": 15, "multi_lots_factor_base_buy": 1.5, "multi_lots_factor_base_sell": 1.5}
            mets = {"lc4_aaaaaaaa": {"income": 150.0, "floor": 30.0, "yearly": 0.9, "trades": 20}, "p15_aaaaaaaa": {"income": 100.0, "floor": 40.0, "yearly": 0.5, "trades": 10}, "lt7_aaaaaaaa": {"income": 100.0, "floor": 40.0, "yearly": 0.5, "trades": 10},
                    "ls2_bbbbbbbb": {"income": 7.0, "floor": 5.0, "yearly": 0.2, "trades": 4}, "f_bbbbbbbb": {"income": 7.0, "floor": 5.0, "yearly": 0.2, "trades": 4}}
            seen = {}

            def reader(path):
                doc = json.load(gzip.open(path, "rt", encoding="utf-8"))
                seen[os.path.basename(path).split("_", 1)[1].rsplit("_2010", 1)[0]] = doc
                return doc
            un, ms = compare(["SYM"], eras=("early",), pool=td, reader=reader, base_of=base_of, metric=lambda doc, era: mets[next(k for k, v in seen.items() if v is doc)], store=os.path.join(td, "store"), log=None)
            check(len(un) == 3 and ms == [], (len(un), ms))
            a4, a7, a2 = un
            check(a4["arm"] == "lc4" and a4["ceiling"] == "lc4" and a4["basis"] == "twin" and a4["verdict"] == "win" and a4["stuck"] == (20.0, 220.0) and a4["changed"] and a4["stop_low"] is True and a4["stop_par"] is False
                  and abs(a4["floor_ratio"] - 0.75) < 1e-12 and abs(a4["trades_ratio"] - 2.0) < 1e-12, a4)
            check(a7["arm"] == "lt7" and not a7["changed"] and a7["verdict"] == "tie" and a7["stuck"] == (220.0, 220.0) and a7["stop_low"] is False and a2["basis"] == "parent" and a2["verdict"] == "tie" and not a2["changed"], (a7, a2))
        # the lines and the scorecard of predict_1017a on units built by hand
        def lu(arm, sym, era, verdict="win", stuck=(100.0, 100.0), n365=(1, 1), trades=1.0, floor=1.0, d_inc=0.0, changed=True, sec=3600.0, stop=False, stop_par=False):
            return {"sym": sym, "era": era, "name": "%s_x" % arm, "parent": "f_x", "ceiling": arm, "arm": arm, "basis": "twin", "side_years": 14.0, "path": "x", "low": {"n365": n365[0], "n730": 0}, "par": {"n365": n365[1], "n730": 0},
                    "stuck": stuck, "churn": {"out": 0, "in": 0}, "blk365": ({}, {}), "blk730": ({}, {}), "m_low": {"income": 100.0 + d_inc, "floor": 50.0, "yearly": 0.5, "trades": 10}, "m_par": {"income": 100.0, "floor": 50.0, "yearly": 0.5, "trades": 10},
                    "verdict": verdict, "trades_ratio": trades, "floor_ratio": floor, "seconds": sec, "mtime": 1000.0, "changed": changed, "stop_low": stop, "stop_par": stop_par}
        lc4 = ([lu("lc4", "S1", "early", v, stuck=(90.0, 100.0), n365=(1, 2), floor=1.5, d_inc=2.0) for v in ("loss", "loss", "loss", "win", "tie")]
               + [lu("lc4", "S1", "mid", v, stuck=(90.0, 100.0), n365=(1, 2), floor=1.0, d_inc=2.0) for v in ("win", "win", "win", "loss", "tie")])
        lc4[0] = dict(lc4[0], changed=False)
        lc4[1] = dict(lc4[1], stop_low=True)
        lt7 = [lu("lt7", "S2", "mid", v, stuck=(100.0, 100.0), n365=(3, 2), floor=1.0, d_inc=-1.0) for v in ("win", "win", "loss", "tie")]
        ls2 = [lu("ls2", "S2", "early", v, stuck=(98.0, 100.0), n365=(1, 1), floor=0.75, trades=0.9) for v in ("win", "loss", "win", "loss")]
        lc2 = [lu("lc2", "S1", "mid", "loss", stuck=(95.0, 100.0), floor=1.0, changed=True), lu("lc2", "S1", "mid", "loss", stuck=(95.0, 100.0), floor=1.0, changed=False)]
        LU = lc4 + lt7 + ls2 + lc2
        sc = score_lot(LU, [])
        check(len(sc) == 25 and sc[24].startswith("INFO"), len(sc))
        want = [True, True, True, False,                                 # (1) 9 of 10 is exactly 90%; lc2 fires on 1 of 2
                True, False, True, True,                                 # (2) lc4 10% lower, lt7 0%, ls2 2% lower (less than 3%), lc2 5% lower
                True, False,                                             # (3) lc4 10 against 20, lt7 12 against 8
                True, False, True, False,                                # (4) lc4 median 1.25, lt7 1.0, ls2 0.75, lc2 1.0 (not above 1.0)
                False, False, True, True,                                # (5) lc4 4 of 8 = 50%, lt7 2 of 3, ls2 2 of 4, lc2 0 of 2
                True, False,                                             # (6) lc4 +20, lt7 -4
                True, True,                                              # (7) lc4 median 1.0, ls2 0.9
                True, True]                                              # (8) 1 of 2 cells, (9) 20 worker-hours
        check([x.startswith("HIT ") for x in sc[:24]] == want and all(x.startswith("HIT ") or x.startswith("MISS") for x in sc[:24]), [x[:30] for x in sc[:24]])
        check(sc[0] == "HIT  (1) lc4  fires: 9 of 10 units differ from the twin (90.0%; hit: at least 90%); 0 documents missing, 0 pairs skipped before the run", sc[0])
        check(sc[4] == "HIT  (2) lc4  days beyond day 180, twin -> arm: 1000 -> 900, 10.0% lower (hit: lower by at least 8%)" and sc[6] == "HIT  (2) ls2  days beyond day 180, twin -> arm: 400 -> 392, 2.0% lower (hit: lower by less than 3%)", (sc[4], sc[6]))
        check(sc[10] == "HIT  (4) lc4  median floor ratio x1.250 (hit: above 1.15)" and sc[13] == "MISS (4) lc2  median floor ratio x1.000 (hit: above 1.00)", (sc[10], sc[13]))
        check(sc[14] == "MISS (5) lc4  wins 4, loses 4, ties 2 of 10 units: 50.0% of the decided (hit: at most 45%)" and sc[16] == "HIT  (5) ls2  wins 2, loses 2, ties 0 of 4 units: 50.0% of the decided (hit: between 35% and 65%)", (sc[14], sc[16]))
        check(sc[18] == "HIT  (6) lc4  sum of the change of income over 10 units: +20 (hit: positive)" and sc[19] == "MISS (6) lt7  sum of the change of income over 4 units: -4 (hit: positive)", (sc[18], sc[19]))
        check(sc[22] == "HIT  (8) lc4  cell majorities: lc4 wins the majority in 1 of the 2 cells (leg x window) with at least 4 decided units (hit: at most half)" and sc[23] == "HIT  (9) all  cost: 20 documents, 20.00 worker-hours (hit: at most 60)", (sc[22], sc[23]))
        check(sc[24] == "INFO  new stop-outs (the arm stopped out, the twin did not): lc4 1, lt7 0, ls2 0, lc2 0", sc[24])
        # the edges: the shares at the band limits, the cell minimum, the cost limit, and an empty input
        def share(arm, w, lo):
            return [lu(arm, "S", "mid", "win") for _ in range(w)] + [lu(arm, "S", "mid", "loss") for _ in range(lo)]
        check(score_lot(share("ls2", 7, 13), [])[16].startswith("HIT ") and score_lot(share("ls2", 13, 7), [])[16].startswith("HIT ") and score_lot(share("ls2", 6, 14), [])[16].startswith("MISS")
              and score_lot(share("ls2", 14, 6), [])[16].startswith("MISS"), "ls2 band 35%..65% inclusive")
        check(score_lot(share("lc4", 9, 11), [])[14].startswith("HIT ") and score_lot(share("lc4", 10, 11), [])[14].startswith("MISS") and score_lot(share("lt7", 10, 10), [])[15].startswith("HIT ") and score_lot(share("lt7", 11, 10), [])[15].startswith("MISS"),
              "lc4 at most 45% of the decided, lt7 at most 50%")
        cells = [lu("lc4", "S1", "early", "loss") for _ in range(3)] + [lu("lc4", "S1", "mid", "win") for _ in range(4)]
        check(score_lot(cells, [])[22].startswith("MISS") and "wins the majority in 1 of the 1 cells" in score_lot(cells, [])[22], score_lot(cells, [])[22])   # the 3-unit cell does not count: 1 of 1 won is more than half
        check(score_lot([lu("lc4", "S1", "early", "win") for _ in range(4)], [])[22].startswith("MISS") and score_lot([lu("lc4", "S1", "early", "loss") for _ in range(4)], [])[22].startswith("HIT "), "a won cell against a lost cell")
        check(score_lot([lu("lc4", "S1", "early", sec=60 * 3600.0)], [])[23].startswith("HIT ") and score_lot([lu("lc4", "S1", "early", sec=61 * 3600.0)], [])[23].startswith("MISS"), "60 worker-hours is the limit")
        es = score_lot([], [])
        # the limits of every threshold of predict_1017a: a claim sitting exactly on its limit is a hit or a miss by the word of the prediction ('at least' / 'at most' include it, 'above' / 'below' / 'less than' do not)
        def hit(arm_units, idx):
            return score_lot(arm_units, [])[idx].startswith("HIT ")
        check(hit([lu("lc4", "S", "mid", stuck=(92.0, 100.0))], 4) and not hit([lu("lc4", "S", "mid", stuck=(92.5, 100.0))], 4) and hit([lu("lt7", "S", "mid", stuck=(92.0, 100.0))], 5) and not hit([lu("lt7", "S", "mid", stuck=(92.5, 100.0))], 5)
              and hit([lu("lc2", "S", "mid", stuck=(96.0, 100.0))], 7) and not hit([lu("lc2", "S", "mid", stuck=(96.5, 100.0))], 7), "(2) at least 8% / 8% / 4% lower includes the limit")
        check(not hit([lu("ls2", "S", "mid", stuck=(97.0, 100.0))], 6) and hit([lu("ls2", "S", "mid", stuck=(97.5, 100.0))], 6) and hit([lu("ls2", "S", "mid", stuck=(105.0, 100.0))], 6), "(2) ls2 lower by LESS than 3%: the limit is a miss, higher is a hit")
        check(hit([lu("lc4", "S", "mid", n365=(2, 2))], 8) and not hit([lu("lc4", "S", "mid", n365=(3, 2))], 8) and hit([lu("lt7", "S", "mid", n365=(2, 2))], 9) and not hit([lu("lt7", "S", "mid", n365=(3, 2))], 9), "(3) not more than the twin's includes equal")
        check(not hit([lu("lc4", "S", "mid", floor=1.15)] * 2, 10) and hit([lu("lc4", "S", "mid", floor=1.25)] * 2, 10) and not hit([lu("lt7", "S", "mid", floor=1.1)] * 2, 11) and hit([lu("lt7", "S", "mid", floor=1.25)] * 2, 11)
              and not hit([lu("ls2", "S", "mid", floor=1.0)] * 2, 12) and hit([lu("ls2", "S", "mid", floor=0.5)] * 2, 12) and not hit([lu("lc2", "S", "mid", floor=1.0)] * 2, 13) and hit([lu("lc2", "S", "mid", floor=1.5)] * 2, 13), "(4) above / below exclude the limit")
        check(hit(share("lc2", 9, 11), 17) and not hit(share("lc2", 10, 11), 17), "(5) lc2 at most 45% of the decided")
        check(not hit([lu("lc4", "S", "mid", d_inc=0.0)], 18) and hit([lu("lc4", "S", "mid", d_inc=0.5)], 18) and not hit([lu("lt7", "S", "mid", d_inc=0.0)], 19) and hit([lu("lt7", "S", "mid", d_inc=0.5)], 19), "(6) positive excludes zero")
        check(hit([lu("lc4", "S", "mid", trades=1.0)], 20) and not hit([lu("lc4", "S", "mid", trades=0.99)], 20) and hit([lu("ls2", "S", "mid", trades=1.0)], 21) and not hit([lu("ls2", "S", "mid", trades=1.01)], 21), "(7) at least / at most 1.0 include it")
        check(hit([lu("lc4", "S", "mid", floor=1.16)] * 2, 10) and hit([lu("lt7", "S", "mid", floor=1.11)] * 2, 11) and hit([lu("lc2", "S", "mid", floor=1.01)] * 2, 13) and hit([lu("ls2", "S", "mid", floor=0.99)] * 2, 12), "(4) just past the limit is a hit")
        check(hit([lu("lc4", "S", "mid", changed=True)] * 9 + [lu("lc4", "S", "mid", changed=False)], 0) and not hit([lu("lc4", "S", "mid", changed=True)] * 8 + [lu("lc4", "S", "mid", changed=False)] * 2, 0)
              and hit([lu("ls2", "S", "mid", changed=True)] * 9 + [lu("ls2", "S", "mid", changed=False)], 2) and not hit([lu("ls2", "S", "mid", changed=True)] * 8 + [lu("ls2", "S", "mid", changed=False)] * 2, 2), "(1) 90% fires is a hit, 80% is not")
        tie_cell = [lu("lc4", "S1", "early", "win") for _ in range(2)] + [lu("lc4", "S1", "early", "loss") for _ in range(2)]
        check(hit(tie_cell, 22) and "wins the majority in 0 of the 1 cells" in score_lot(tie_cell, [])[22], "a cell with equal wins and losses is not won")
        so2 = score_lot([lu("lc4", "S", "mid", stop=True, stop_par=True), lu("lc4", "S", "mid", stop=True)], [])[24]
        check(so2.endswith("lc4 1, lt7 0, ls2 0, lc2 0"), so2)                                                          # the twin stopped out too: not a NEW stop-out
        # the split of the income: arm minus twin, closed part and end mark; a unit without the split is counted apart
        def sp(closed, terminal):
            return {"income": closed + terminal, "floor": 50.0, "yearly": 0.5, "trades": 10, "closed": closed, "terminal": terminal}
        su1 = dict(lu("lc4", "S1", "early", "win", d_inc=0.0), m_low=sp(5.0, -2.0), m_par=sp(1.0, -4.0))              # closed +4, end mark +2, income +6
        su2 = dict(lu("lc4", "S1", "mid", "loss", d_inc=0.0), m_low=sp(-1.0, 3.0), m_par=sp(2.0, 1.0))               # closed -3, end mark +2, income -1
        su3 = lu("lt7", "S2", "mid", "win")                                                                           # the fake documents carry no closed / terminal keys
        su4 = dict(lu("lc4", "S1", "mid", "tie", d_inc=0.0), m_low=sp(1.0, 0.0), m_par=sp(1.0, 0.0))                  # equal parts: higher in neither
        su5 = dict(lu("lt7", "S2", "early", "win"), m_low=sp(1.0, 1.0))                                              # one document carries the split, its twin's does not: left out and counted
        su6 = dict(lu("lc4", "S1", "mid", "win", d_inc=0.0), m_low=sp(9.0, 0.0), m_par=sp(0.0, 0.0))                  # closed +9, end mark equal
        sl2 = split_lines([su1, su2, su3, su4, su5, su6])
        check(sl2[0].startswith("CLOSED PART AND END MARK (income = closed profit") and sl2[1].split() == ["arm", "|", "units", "|", "d", "income", "|", "d", "closed", "|", "d", "end", "mark", "|", "closed", "higher", "in", "|", "end", "mark", "higher", "in", "|", "without", "the", "split"]
              and sl2[2] == "  lc4   |     4 |       14 |       10 |          4 |                2 |                  2 | 0" and sl2[3] == "  lt7   |     0 |        0 |        0 |          0 |                0 |                  0 | 2" and len(sl2) == 4, sl2)
        ul = unit_lines([su2, su1, su3])
        check(ul[0].startswith("UNITS (sym era name |") and len(ul) == 4 and ul[1].split("|")[0].split() == ["S1", "early", "lc4_x"] and ul[2].split("|")[0].split() == ["S1", "mid", "lc4_x"] and ul[3].split("|")[0].split() == ["S2", "mid", "lt7_x"], ul)
        check(ul[1].split("|")[1].strip() == "win" and [x.strip() for x in ul[1].split("|")[4:7]] == ["6", "4", "2"] and [x.strip() for x in ul[2].split("|")[4:7]] == ["-1", "-3", "2"] and [x.strip() for x in ul[3].split("|")[4:7]] == ["0", "-", "-"]
              and ul[1].split("|")[7].split() == ["100", "/", "100"] and ul[1].split("|")[8].split() == ["1", "/", "1"] and ul[1].split("|")[9].strip() == "yes", ul[1:])
        ua, ub = lu("lt7", "S1", "early", "win"), lu("lc4", "S1", "early", "win", changed=False)
        uc, ud = dict(lu("lc4", "S1", "early"), name="lc4_a"), dict(lu("lc4", "S1", "early"), name="lc4_b")
        ue, uf, ug = lu("ls2", "S1", "early", "win"), lu("lc4", "S1", "mid", "win"), lu("lc4", "S2", "early", "win")
        order = [tuple(x.split("|")[0].split()) for x in unit_lines([ug, ue, ua, ud, uf, ub, uc])[1:]]
        check(order == [("S1", "early", "lc4_a"), ("S1", "early", "lc4_b"), ("S1", "early", "lc4_x"), ("S1", "early", "lt7_x"), ("S1", "early", "ls2_x"), ("S1", "mid", "lc4_x"), ("S2", "early", "lc4_x")], order)   # lt7 stands before ls2 in the family although the names sort the other way                  # sym, era, the arm's place in the family, then the name
        check(unit_lines([ub])[1].split("|")[9].strip() == "no" and unit_lines([ua])[1].split("|")[9].strip() == "yes", "the changed flag is printed")
        up = dict(lu("lc4", "S1", "early", "win", stuck=(90.0, 100.0), n365=(2, 3), trades=1.5, floor=0.5), m_low=sp(5.0, -2.0), m_par=sp(1.0, -4.0))
        pl = unit_lines([up])[1].split("|")
        check(pl[1].strip() == "win" and pl[2].strip() == "x1.500" and pl[3].strip() == "x0.500" and pl[7].split() == ["90", "/", "100"] and pl[8].split() == ["2", "/", "3"], pl)         # arm / twin in this order, trades before floor
        check(unit_lines([su5])[1].split("|")[5].strip() == "-", "a split carried by one document only prints a dash")
        # real_metric: the parts come from the leg of t514 adjusted_leg, and a split that does not add up to the income is refused
        import t508_floor_levers as T8
        import t514_lever_tournament as K
        saved_k = (K.cell_metric, K.adjusted_leg)
        try:
            K.cell_metric = lambda doc, a, b: {"income": 1.5 + 3.0, "floor": 9.0, "yearly": 0.1, "trades": 2} if a < b else {"income": 99.0, "floor": 9.0, "yearly": 0.1, "trades": 2}
            K.adjusted_leg = lambda doc, a, b: {"cycles": [(10, 2.0), (20, -0.5)], "hours": [(0, 1.0), (1, 3.0)]} if a < b else {"cycles": [], "hours": []}
            rm = real_metric({}, "early")
            check(rm["closed"] == 1.5 and rm["terminal"] == 3.0 and rm["income"] == 4.5 and rm["floor"] == 9.0, rm)
            K.adjusted_leg = lambda doc, a, b: {"cycles": [(10, 2.0)], "hours": []}
            try:
                real_metric({}, "early")
                check(False, "a split that does not add up is refused")
            except ValueError:
                pass
            K.cell_metric = lambda doc, a, b: {"income": 2.0, "floor": 9.0, "yearly": 0.1, "trades": 1}
            rm2 = real_metric({}, "mid")
            check(rm2["closed"] == 2.0 and rm2["terminal"] == 0.0, rm2)                                         # no hourly curve: the end mark is 0.0
        finally:
            K.cell_metric, K.adjusted_leg = saved_k
        check(build_parser().parse_args(["--score", "--units"]).units and not build_parser().parse_args(["--score"]).units, "parser --units")
        check(table(LU) == table(LU, LOT_ARMS), "table() reads the arms of the family at call time")
        check(len(es) == 25 and sum(1 for x in es[:24] if x.startswith("MISS")) == 23 and es[23].startswith("HIT ") and "0 of 0 units differ" in es[0], es[:2])
        check("3 documents missing, 5 pairs skipped" in score_lot(LU, [1, 2, 3], [1, 2, 3, 4, 5])[0], "missing and skipped are counted")
        # the tables
        tb = table(LU, LOT_ARMS)
        check(tb[1].split()[:8] == ["lc4", "|", "10", "|", "1000", "->", "900", "-10%"] and [x.split()[0] for x in tb[1:]] == ["lc4", "lt7", "ls2", "lc2"], tb)
        wl = window_lines(LU)
        check(len(wl) == 6 and wl[0].startswith("BY WINDOW (") and wl[1].split() == ["lc4", "early", "5", "|", "1", "/", "3", "/", "1", "|", "10", "|", "x1.50", "|", "x1.00"]
              and wl[2].split()[:3] == ["lc4", "mid", "5"] and wl[2].split()[4:9] == ["3", "/", "1", "/", "1"], wl)
        gl = leg_lines(LU)
        check(gl == ["BY LEG (yearly ratio won / lost / tied per arm):", "  S1      lc4 4 / 4 / 2 | lc2 0 / 2 / 0", "  S2      lt7 2 / 1 / 1 | ls2 2 / 2 / 0"], gl)
        hl = header(now="2026-10-17 00:00", legs="GBPCHF, GBPCAD")
        check(hl[0] == "T-434: THE PAIRED LOT-SHAPE COMPARISON ON UNSELECTED CANDIDATES (scripts/t594_lever_paired.py --family lot --score, 2026-10-17 00:00)" and hl[1].startswith("ПРОИСХОЖДЕНИЕ:")
              and "на пару (GBPCHF, GBPCAD)" in hl[1] and "кап x4" in hl[1] and "lt7_" in hl[1] and "окно 2010-05-20..2022-05-01" in hl[1], hl)
        # the parser and main: --family reaches the module (a status line of a temporary store carries the lot label)
        check(build_parser().parse_args(["--family", "lot", "--score"]).family == "lot" and build_parser().parse_args([]).family == "lever", "parser")
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                build_parser().parse_args(["--family", "nope"])
            check(False, "an unknown family is refused by the parser")
        except SystemExit:
            pass
        with tempfile.TemporaryDirectory() as td3:
            with io.open(os.path.join(td3, "lotp_SYMX.json"), "w", encoding="utf-8") as f:
                json.dump({"chosen": ["champion", "lc4_a", "lt7_a"], "arms": ["lc4", "lt7"]}, f)
            use_family("lever")
            saved_store, saved_t3 = T509.STORE, (T509.SOURCES, T509.cand_path, T509.child_argv)
            buf = io.StringIO()
            try:
                T509.STORE = td3
                with contextlib.redirect_stdout(buf):
                    rc = main(["--family", "lot", "--status", "symx"])
            finally:
                T509.STORE = saved_store
                T509.SOURCES, T509.cand_path, T509.child_argv = saved_t3
            check(rc == 0 and FAMILY == "lot" and buf.getvalue().startswith("[T-434] SYMX: 2 lot-shape candidates (arms ['lc4', 'lt7']), documents done: early "), (rc, FAMILY, buf.getvalue()))
    finally:
        use_family(fam0)
    check(FAMILY == fam0 and SOURCE == FAMILIES[fam0][0] and ARMS == FAMILIES[fam0][1], "the self-test restores the family")


def self_test() -> int:
    def check(cond, msg):
        if not cond:
            raise AssertionError(msg)
    from python_bridge.config import SupervisorConfig
    import t594_geometry_hangs as G
    base = SupervisorConfig(symbol="EURCAD", max_open_orders_base_buy=15, max_open_orders_base_sell=15, mult_stop_base_buy=10, mult_stop_base_sell=7, mult_start_base_buy=4, mult_start_base_sell=2,
                            grid_level2_start_base_buy=0, grid_level2_start_base_sell=0, multi_lots_level2_start_base_buy=0, multi_lots_level2_start_base_sell=0,
                            grid_step_base_pips_buy=10, grid_step_base_pips_sell=10, take_proffit_base_pips_buy=20, take_proffit_base_pips_sell=20)
    check(base.validate() == [], base.validate())
    import t509_rank_transfer as T509
    check(levp_file("S", "X").endswith(os.path.join("X", "levp_S.json")) and levp_file("S").startswith(T509.STORE) and levp_file("S").endswith("levp_S.json"), "levp_file")
    check(lname("tp70", "f_13b857df") == "q70_13b857df" and lname("st130", "f_00000001") == "w13_00000001" and parent_name("q70_13b857df") == "f_13b857df" and twin_name("w13_13b857df") == "p15_13b857df", "names")
    for bad_args in (("tp70", "c_13b857df"), ("nope", "f_13b857df")):
        try:
            lname(*bad_args)
            check(False, "refused: %r" % (bad_args,))
        except ValueError:
            pass
    # the patch: the parent's own fields stay, the scaled fields follow t514's patch_for on the parent's FULL config (the baseline fills the fields the parent does not patch)
    parent = {"grid_step_base_pips_buy": 23, "grid_step_base_pips_sell": 2, "take_proffit_base_pips_buy": 36, "take_proffit_base_pips_sell": 8, "mult_stop_base_buy": 7}
    saved = dict(parent)
    pt = lever_patch(base, parent, "tp70")
    check(parent == saved, "the parent's patch is untouched")
    check(pt["take_proffit_base_pips_buy"] == 25 and pt["take_proffit_base_pips_sell"] == 6 and pt["grid_step_base_pips_buy"] == 23 and pt["grid_step_base_pips_sell"] == 2 and pt["mult_stop_base_buy"] == 7, pt)          # 36 x 0.7 = 25.2 -> 25; 8 x 0.7 = 5.6 -> 6
    ps = lever_patch(base, parent, "st130")
    check(ps["grid_step_base_pips_buy"] == 30 and ps["grid_step_base_pips_sell"] == 3 and ps["take_proffit_base_pips_buy"] == 36, ps)                                                                        # 23 x 1.3 = 29.9 -> 30; 2 x 1.3 = 2.6 -> 3
    pn = lever_patch(base, {"mult_stop_base_buy": 7}, "tp70")
    check(pn["take_proffit_base_pips_buy"] == 14 and pn["take_proffit_base_pips_sell"] == 14 and "grid_step_base_pips_buy" not in pn, pn)                                                                  # the baseline's own take 20 x 0.7 = 14 on both sides
    pf = lever_patch(base, {"take_proffit_base_pips_buy": 6, "take_proffit_base_pips_sell": 7}, "tp70")
    check(pf["take_proffit_base_pips_buy"] == 5 and pf["take_proffit_base_pips_sell"] == 5, pf)                                                                                                            # never below 5 pips
    check(dataclasses.replace(base, **pt).validate() == [], "validates")
    # the document
    d = levers_doc("EURCAD", base, [("f_00000001", parent), ("f_00000002", {"grid_step_base_pips_buy": 9})], ("cat", "run"))
    check(d["chosen"] == ["champion", "q70_00000001", "q70_00000002", "w13_00000001", "w13_00000002"] and d["arm_of"]["w13_00000002"] == "st130" and d["parent_of"]["q70_00000002"] == "f_00000002"
          and d["source"] == SOURCE and d["n"] == 2 and d["arms"] == ["tp70", "st130"] and d["champion_ref"] == {"catalog": "cat", "run_id": "run"} and set(d["patch"]) == set(d["chosen"][1:]), d["chosen"])
    check(d["note"] == "T-595 paired levers: the first 2 candidates of the fresh set with tp70 (base take x0.7), st130 (base step x1.3)", d["note"])
    check(d["patch"]["w13_00000002"]["grid_step_base_pips_buy"] == 12 and d["patch"]["w13_00000002"]["grid_step_base_pips_sell"] == 13 and d["patch"]["q70_00000002"]["grid_step_base_pips_buy"] == 9, d["patch"])   # 9 x 1.3 = 11.7 -> 12; the baseline's own sell step 10 x 1.3 = 13
    # stuck days, the money helper, the table and the score on units built by hand
    def row(life):
        return ("S", "q", "2010", "buy", 5, float(life), True, 10, 20, 15, 1.5, 2000.0, None, None)
    check(stuck_days([row(179.9), row(180), row(365), row(400)], G) == 0 + 185 + 220 and stuck_days([], G) == 0 and stuck_days([row(200.5)], G) == 20.5, "stuck days")

    def unit(arm, stuck_arm, stuck_base, n365_arm, n365_base, verdict="win", trades=1.0, floor=1.0, d_inc=10.0, out=0, inn=0, changed=True, mt=1000.0, sec=3600.0):
        return {"sym": "S", "era": "mid", "name": "%s_x" % TAG[arm], "parent": "f_x", "ceiling": arm, "arm": arm, "basis": "twin", "side_years": 14.0, "path": "x", "low": {"n365": n365_arm, "n730": 0}, "par": {"n365": n365_base, "n730": 0},
                "stuck": (stuck_arm, stuck_base), "churn": {"out": out, "in": inn}, "blk365": ({(2015, 1): n365_arm}, {(2015, 1): n365_base}), "blk730": ({}, {}),
                "m_low": {"income": 100.0 + d_inc, "floor": 50.0, "yearly": 0.5, "trades": 10}, "m_par": {"income": 100.0, "floor": 50.0, "yearly": 0.5, "trades": 10}, "verdict": verdict, "trades_ratio": trades, "floor_ratio": floor,
                "seconds": sec, "mtime": mt, "changed": changed}
    U = [unit("tp70", 80.0, 100.0, 1, 2, "loss", 1.5, 1.0, -5.0, 2, 1), unit("tp70", 100.0, 100.0, 2, 2, "tie", 1.2, 1.1, 0.0), unit("tp70", 50.0, 100.0, 0, 1, "win", 1.1, 0.9, 20.0, 1, 0),
         unit("st130", 40.0, 100.0, 1, 3, "win", 0.9, 0.8, 30.0), unit("st130", 90.0, 100.0, 2, 2, "loss", 0.8, 0.9, -10.0)]
    tb = table(U)
    check(tb[0].startswith("arm   | units |") and tb[1] == "tp70  |     3 |       300 -> 230        -23% |      5 -> 3      |         3 / 1    |            1 / 1 / 1 |           15 |           x1.20 |          x1.00", tb[1])
    check(tb[2] == "st130 |     2 |       200 -> 130        -35% |      5 -> 3      |         0 / 0    |            1 / 1 / 0 |           20 |           x0.85 |          x0.85", tb[2])        # medians: tp70 trades 1.5 / 1.2 / 1.1, floor 1.0 / 1.1 / 0.9; st130 trades 0.9 / 0.8, floor 0.8 / 0.9; d income -5 + 0 + 20 and 30 - 10
    check(len(table(U, ("tp70",))) == 2 and len(table([], ARMS)) == 1 and table([u for u in U if u["arm"] == "st130"])[1].startswith("st130 |") and len(table([u for u in U if u["arm"] == "st130"])) == 2, "arms without units are left out")
    check(_med([]) is None and _med([None, 2.0]) == 2.0 and _med([1.0, 2.0]) == 1.5 and _med([3.0, 1.0, 2.0]) == 2.0 and _med([3.0, 1.0, 2.0, 5.0, 4.0]) == 3.0 and _med([4.0, 1.0, 3.0, 2.0]) == 2.5 and _med([None]) is None, "median")
    sc = score(U, [("S", "mid", "q70_y", "f_y")])
    check(len(sc) == 6 and sc[0].startswith("HIT  (1)") and "5 of 5" in sc[0] and "1 documents missing" in sc[0], sc[0])
    check(sc[0] == "HIT  (1) the lever fires: 5 of 5 lever documents differ from their base (100.0%; hit at least 95%); 1 documents missing", sc[0])
    check(sc[1] == "HIT  (2) days beyond day 180, tp70: 300 -> 230, 23.3% lower (hit: at least 10% lower; blocks below / equal / above the base on the year-long baskets in the EPISODE lines)", sc[1])      # tp70: 23.3% lower, needed 10%
    check(sc[2] == "HIT  (3) days beyond day 180, st130: 200 -> 130, 35.0% lower (hit: at least 20% lower; blocks below / equal / above the base on the year-long baskets in the EPISODE lines)", sc[2])     # st130: 35% lower, needed 20%
    check(sc[3].startswith("HIT  (4)") and "tp70 wins in 1 of 3 units (33.3%; hit: at most 40%)" in sc[3] and "st130 wins in 1 of 2 units (50.0%; hit: at least 40%)" in sc[3], sc[3])
    check(sc[4].startswith("HIT  (5)") and "tp70 1.20 (hit: at least 1.10), st130 0.85 (hit: at most 0.95)" in sc[4], sc[4])
    check(sc[5].startswith("HIT  (6)") and "5 documents, 5.00 worker-hours" in sc[5], sc[5])
    # the edges: exactly 10% / 20% lower is a hit, 40% wins for tp70 is a hit, 40% for st130 is a hit, a trades median exactly at its limit is a hit
    e = score([unit("tp70", 90.0, 100.0, 1, 1, "win", 1.10), unit("st130", 80.0, 100.0, 1, 1, "win", 0.95)], [])
    check(e[1].startswith("HIT  (2)") and e[2].startswith("HIT  (3)") and e[4].startswith("HIT  (5)"), e)
    e3 = score([unit("tp70", 90.0, 100.0, 1, 1, "win", 1.2), unit("st130", 80.0, 100.0, 1, 1, "win", 0.96)], [])
    e4 = score([unit("tp70", 90.0, 100.0, 1, 1, "win", 1.09), unit("st130", 80.0, 100.0, 1, 1, "win", 0.9)], [])
    check(e3[4].startswith("MISS (5)") and e4[4].startswith("MISS (5)"), (e3[4], e4[4]))                                                      # both conditions are needed, either one failing is a miss
    e2 = score([unit("tp70", 90.1, 100.0, 1, 1, "win", 1.09), unit("tp70", 90.1, 100.0, 1, 1, "loss", 1.09), unit("st130", 80.1, 100.0, 1, 1, "loss", 0.96)], [])
    check(e2[1].startswith("MISS (2)") and e2[2].startswith("MISS (3)") and e2[3].startswith("MISS (4)") and e2[4].startswith("MISS (5)"), e2)
    five = score([unit("tp70", 90.0, 100.0, 1, 1, "win")] * 2 + [unit("tp70", 90.0, 100.0, 1, 1, "loss")] * 3 + [unit("st130", 80.0, 100.0, 1, 1, "win")] * 2 + [unit("st130", 80.0, 100.0, 1, 1, "loss")] * 3, [])
    check(five[3].startswith("HIT  (4)") and "tp70 wins in 2 of 5 units (40.0%" in five[3] and "st130 wins in 2 of 5 units (40.0%" in five[3], five[3])               # exactly 40% on both sides
    rnd = score([unit("tp70", 40159.6, 44932.33, 1, 1), unit("st130", 37447.57, 44932.33, 1, 1)], [])
    check("44932 -> 40160," in rnd[1] and "44932 -> 37448," in rnd[2], (rnd[1], rnd[2]))                                                       # the sums are rounded, not truncated (the first report printed 37447 for 37447.57)
    nothing = score([], [])
    check(nothing[0].startswith("MISS (1)") and nothing[1].startswith("MISS (2)") and nothing[3].startswith("MISS (4)") and nothing[5].startswith("HIT  (6)") and "wall time about 0.00 h" in nothing[5], nothing)
    check(score([unit("tp70", 90.0, 100.0, 1, 1, changed=False)] * 1 + [unit("tp70", 90.0, 100.0, 1, 1)] * 19, [])[0].startswith("HIT  (1)")
          and score([unit("tp70", 90.0, 100.0, 1, 1, changed=False)] * 2 + [unit("tp70", 90.0, 100.0, 1, 1)] * 18, [])[0].startswith("MISS (1)"), "95% of the documents must differ: 19 of 20 is a hit, 18 of 20 is not")
    check(score([unit("tp70", 90.0, 100.0, 1, 1, mt=1000.0), unit("st130", 80.0, 100.0, 1, 1, mt=1000.0 + 4 * 3600.0)], [])[5].startswith("HIT  (6)") and score([unit("tp70", 90.0, 100.0, 1, 1, mt=1000.0), unit("st130", 80.0, 100.0, 1, 1, mt=1000.0 + 4.1 * 3600.0)], [])[5].startswith("MISS (6)"), "wall: 4 h + the shortest run (1 h) is 5 h")
    el = episode_lines(U)
    check(el[0].startswith("EPISODE BLOCKS (") and len(el) == 5 and el[1] == "  tp70  year-long ratio 0.60 [0.60, 0.60] over 1 blocks; arm above / equal / below the base in 0 / 0 / 1 blocks"
          and el[2] == "  tp70  two-year  ratio nan [nan, nan] over 0 blocks; arm above / equal / below the base in 0 / 0 / 0 blocks" and el[3].startswith("  st130 year-long ratio 0.60 [0.60, 0.60] over 1 blocks"), el)    # tp70 blocks: arm 3, base 5 -> 0.60
    # compare() on a temporary pool: lever documents with a twin, a parent only, and a missing base
    import gzip
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        cd = {"chosen": ["champion", "q70_aaaaaaaa", "q70_bbbbbbbb", "w13_aaaaaaaa", "w13_cccccccc"], "arm_of": {"q70_aaaaaaaa": "tp70", "q70_bbbbbbbb": "tp70", "w13_aaaaaaaa": "st130", "w13_cccccccc": "st130"},
              "parent_of": {"q70_aaaaaaaa": "f_aaaaaaaa", "q70_bbbbbbbb": "f_bbbbbbbb", "w13_aaaaaaaa": "f_aaaaaaaa", "w13_cccccccc": "f_cccccccc"}}
        os.makedirs(os.path.join(td, "store"))
        with io.open(levp_file("SYM", os.path.join(td, "store")), "w", encoding="utf-8") as f:
            json.dump(cd, f)

        def cyc(life_days, levels, o="2010-06-01T00:00:00", profit=1.0):
            return {"direction": 1, "open_time": o, "close_time": "2010-12-01T00:00:00", "lifetime_hours": life_days * 24.0, "closed": True, "levels": levels, "profit": profit}

        def put(name, cycles, patch, secs=10.0):
            with gzip.open(os.path.join(td, "SYM_%s_2010-05-20_2014-12-01.json.gz" % name), "wt", encoding="utf-8") as f:
                json.dump({"cycles_raw": cycles, "config_patch": patch, "seconds": secs}, f)
        put("p15_aaaaaaaa", [cyc(400, 12), cyc(800, 12, "2011-06-01T00:00:00"), cyc(10, 2, "2012-06-01T00:00:00")], {})                       # the twin of aaaaaaaa: two baskets of 180 days or more, 400 and 800
        put("f_aaaaaaaa", [cyc(10, 2)], {})                                                                                                  # the parent: NOT used, the twin exists
        put("q70_aaaaaaaa", [cyc(200, 5, "2011-06-01T00:00:00", 2.0), cyc(10, 2, "2012-06-01T00:00:00")], {"take_proffit_base_pips_buy": 14})
        put("w13_aaaaaaaa", [cyc(900, 5, "2013-06-01T00:00:00")], {"grid_step_base_pips_buy": 13})
        put("q70_bbbbbbbb", [cyc(5, 2)], {})                                                                                                  # the base f_bbbbbbbb and the twin are both missing
        put("f_cccccccc", [cyc(365, 9), cyc(5, 2, "2012-01-01T00:00:00"), cyc(730, 9, "2012-03-01T00:00:00")], {})                           # no twin: the parent is the base; lives of exactly 365 and 730 days
        put("w13_cccccccc", [cyc(365, 9), cyc(5, 2, "2012-01-01T00:00:00"), cyc(730, 9, "2012-03-01T00:00:00")], {"grid_step_base_pips_buy": 13}, secs=None)   # identical to its parent: the lever did nothing; no seconds recorded
        base_of = lambda sym: {"grid_step_base_pips_buy": 10, "grid_step_base_pips_sell": 10, "take_proffit_base_pips_buy": 20, "take_proffit_base_pips_sell": 20,        # noqa: E731
                               "max_open_orders_base_buy": 15, "max_open_orders_base_sell": 15, "multi_lots_factor_base_buy": 1.5, "multi_lots_factor_base_sell": 1.5}
        mets = {"q70_aaaaaaaa": {"income": 150.0, "floor": 30.0, "yearly": 0.9, "trades": 20}, "p15_aaaaaaaa": {"income": 100.0, "floor": 40.0, "yearly": 0.5, "trades": 10},
                "w13_aaaaaaaa": {"income": 80.0, "floor": 40.0, "yearly": 0.3, "trades": 8}, "w13_cccccccc": {"income": 5.0, "floor": 5.0, "yearly": 0.2, "trades": 4}, "f_cccccccc": {"income": 5.0, "floor": 5.0, "yearly": 0.2, "trades": 4}}
        seen = {}

        def fake_metric(doc, era):
            return mets[next(k for k, v in seen.items() if v is doc)]

        def reader(path):
            doc = json.load(gzip.open(path, "rt", encoding="utf-8"))
            seen[os.path.basename(path).split("_", 1)[1].rsplit("_2010", 1)[0]] = doc
            return doc
        un, ms = compare(["SYM"], eras=("early",), pool=td, reader=reader, base_of=base_of, metric=fake_metric, store=os.path.join(td, "store"), log=None)
        check(len(un) == 3 and ms == [("SYM", "early", "q70_bbbbbbbb", "f_bbbbbbbb")], (len(un), ms))
        u0, u1, u2 = un
        check(u0["name"] == "q70_aaaaaaaa" and u0["arm"] == "tp70" and u0["ceiling"] == "tp70" and u0["basis"] == "twin" and u0["verdict"] == "win" and abs(u0["trades_ratio"] - 2.0) < 1e-12 and abs(u0["floor_ratio"] - 0.75) < 1e-12, u0)
        check(u0["stuck"] == (20.0, 220.0 + 620.0) and u0["low"]["n365"] == 0 and u0["par"]["n365"] == 2 and u0["blk365"] == ({}, {(2010, 1): 1, (2011, 1): 1}) and u0["changed"], (u0["stuck"], u0["low"], u0["par"], u0["blk365"]))     # twin: 400 d -> 220, 800 d -> 620; arm: 200 d -> 20
        check(u0["churn"] == {"out": 1, "in": 0} or u0["churn"] == {"out": 2, "in": 1}, u0["churn"])
        check(u1["name"] == "w13_aaaaaaaa" and u1["arm"] == "st130" and u1["verdict"] == "loss" and u1["stuck"] == (720.0, 840.0) and u1["low"]["n365"] == 1 and u1["basis"] == "twin", u1)
        check(u2["name"] == "w13_cccccccc" and u2["basis"] == "parent" and not u2["changed"] and u2["verdict"] == "tie" and u2["stuck"] == (185.0 + 550.0, 185.0 + 550.0), u2)
        check(u2["blk365"] == ({(2010, 1): 1, (2012, 1): 1}, {(2010, 1): 1, (2012, 1): 1}) and u2["blk730"] == ({(2012, 1): 1}, {(2012, 1): 1}) and u2["seconds"] == 0.0 and u2["mtime"] > 0, (u2["blk365"], u2["blk730"], u2["seconds"]))   # 365 and 730 days count
    # status
    with tempfile.TemporaryDirectory() as td2:
        with io.open(levp_file("SYM", td2), "w", encoding="utf-8") as f:
            json.dump({"chosen": ["champion", "q70_a", "w13_b"], "arms": ["tp70", "st130"]}, f)
        msgs = []
        got = status("SYM", log=msgs.append, store=td2, run_path=lambda sym, e, nm: __file__ if (e == "early" and nm == "q70_a") else os.path.join(td2, "nothing"))
        check(got == {"early": 1, "mid": 0} and msgs == ["[T-595] SYM: 2 lever candidates (arms ['tp70', 'st130']), documents done: early 1, mid 0"], (got, msgs))
    # the judged mini-run
    cdoc = {"arm_of": {"q70_x": "tp70"}, "patch": {"q70_x": dict(pt)}}
    bdoc = {"cycles_raw": [{"levels": 12, "profit": 2.0, "lifetime_hours": 24.0 * 400}], "config_patch": dict(parent)}
    good = {"config_patch": dict(pt), "cycles_raw": [{"levels": 9, "profit": 1.0, "lifetime_hours": 24.0 * 20}, {"levels": 3, "profit": 1.0, "lifetime_hours": 24.0}]}
    sm = smoke("EURCAD", "early", "q70_x", base, cdoc, good, bdoc)
    check(len(sm) == 4 and all(x.startswith("HIT ") for x in sm), sm)
    check("(%d fields; differing: none)" % len(pt) in sm[0] and "validates (no problems)" in sm[1] and "take_proffit_buy 36 -> 25" in sm[2] and "take_proffit_sell 8 -> 6" in sm[2] and "differing: none" in sm[2] and "2 cycles against the base's 1 (year-long 0 against 1)" in sm[3], sm)
    s1 = smoke("EURCAD", "early", "q70_x", base, cdoc, dict(good, config_patch={k: v for k, v in pt.items() if k != "grid_step_base_pips_buy"}), bdoc)
    check(s1[0].startswith("MISS") and "'grid_step_base_pips_buy': (None, 23)" in s1[0] and s1[2].startswith("HIT "), s1)
    s2 = smoke("EURCAD", "early", "q70_x", base, cdoc, dict(good, config_patch=dict(pt, take_proffit_base_pips_buy=36)), bdoc)
    check(s2[2].startswith("MISS") and "'take_proffit_base_pips_buy': (36, 25)" in s2[2] and s2[0].startswith("MISS"), s2[:3])
    s3 = smoke("EURCAD", "early", "q70_x", base, cdoc, dict(good, config_patch=dict(pt, mult_start_base_buy=20)), bdoc)
    check(s3[1].startswith("MISS") and s3[0].startswith("HIT "), s3[:2])
    s4 = smoke("EURCAD", "early", "q70_x", base, cdoc, dict(good, cycles_raw=[{"levels": 12, "profit": 2.0, "lifetime_hours": 24.0 * 400}]), bdoc)
    check(s4[3].startswith("MISS") and "IDENTICAL profits" in s4[3], s4[3])
    check(smoke("EURCAD", "early", "q70_x", base, cdoc, dict(good, cycles_raw=[{"levels": 12, "profit": 2.0 + 1e-8, "lifetime_hours": 24.0 * 400}]), bdoc)[3].startswith("HIT ") and smoke("EURCAD", "early", "q70_x", base, cdoc, dict(good, cycles_raw=[{"levels": 12, "profit": 2.0 + 1e-12, "lifetime_hours": 24.0 * 400}]), bdoc)[3].startswith("MISS"), "profits within 1e-9 are the same")
    nl_ = {"levels": None, "profit": None, "lifetime_hours": 24.0}
    sn = smoke("EURCAD", "early", "q70_x", base, cdoc, dict(good, cycles_raw=[dict(nl_)]), dict(bdoc, cycles_raw=[dict(nl_)]))
    check(sn[3].startswith("MISS") and "IDENTICAL" in sn[3], sn[3])                                                                              # two documents with a missing profit are the same
    cy_ = lambda p, d: {"levels": 3, "profit": p, "lifetime_hours": 24.0 * d}                                                                    # noqa: E731
    check(smoke("EURCAD", "early", "q70_x", base, cdoc, dict(good, cycles_raw=[cy_(1e-9, 1)]), dict(bdoc, cycles_raw=[cy_(0.0, 1)]))[3].startswith("HIT ") and smoke("EURCAD", "early", "q70_x", base, cdoc, dict(good, cycles_raw=[cy_(1.5e-9, 1)]), dict(bdoc, cycles_raw=[cy_(0.0, 1)]))[3].startswith("HIT ")
          and smoke("EURCAD", "early", "q70_x", base, cdoc, dict(good, cycles_raw=[cy_(0.5e-9, 1)]), dict(bdoc, cycles_raw=[cy_(0.0, 1)]))[3].startswith("MISS"), "a profit differing by 1e-9 or more is a different cycle")
    sy = smoke("EURCAD", "early", "q70_x", base, cdoc, dict(good, cycles_raw=[cy_(1.0, 365), cy_(1.0, 364.9)]), dict(bdoc, cycles_raw=[cy_(2.0, 365), cy_(2.0, 366), cy_(2.0, 10)]))
    check("2 cycles against the base's 3 (year-long 1 against 2)" in sy[3], sy[3])                                                               # 365 days counts, 364.9 does not
    # install: routed, the pool untouched, a second call wraps nothing again, the metric cache of the source has its own file
    import t509_rank_transfer as T
    saved_t = (T.SOURCES, T.cand_path, T.child_argv)
    try:
        before_cand, before_child = T.cand_path("EURCAD", "pool"), T.child_argv("EURCAD", "early", "f_x", "pool")
        install()
        check(os.path.basename(T.cache_path("EURCAD", SOURCE)) == "metrics_levp_EURCAD.json" and os.path.basename(T.cache_path("EURCAD", "pool")) == "metrics_EURCAD.json", "own metric cache")
        wrapped = (T.cand_path, T.child_argv)
        check(SOURCE in T.SOURCES and T.cand_path("EURCAD", SOURCE) == levp_file("EURCAD") and T.cand_path("EURCAD", "pool") == before_cand, "cand_path routed")
        check(T.child_argv("EURCAD", "early", "q70_x", SOURCE) == [sys.executable, "-u", "-X", "utf8", os.path.abspath(__file__), "--one", "EURCAD", "early", "q70_x"] and T.child_argv("EURCAD", "early", "f_x", "pool") == before_child, "child_argv routed")
        install()
        check((T.cand_path, T.child_argv) == wrapped and T.SOURCES.count(SOURCE) == 1, "a second install wraps nothing again")
    finally:
        T.SOURCES, T.cand_path, T.child_argv = saved_t
    hd = header(now="2026-10-14 00:00")
    check(hd[0] == "T-595: THE PAIRED LEVER COMPARISON (scripts/t594_lever_paired.py --score, 2026-10-14 00:00)" and hd[1].startswith("ПРОИСХОЖДЕНИЕ:") and "окно 2010-05-20..2022-05-01" in hd[1], hd)
    h2 = header(now="2026-10-16 00:00", legs="GBPCAD, GBPNZD")
    check("на пару (GBPCAD, GBPNZD) с базовым тейком" in h2[1] and "EURCAD" not in h2[1] and "на пару (EURCAD, USDJPY) с базовым тейком" in hd[1], h2[1][:160])                  # the stamp names the pairs of the report; the default is unchanged
    pa = build_parser().parse_args(["--score", "--legs", "EURCAD"])
    check(pa.score and pa.legs == "EURCAD" and build_parser().parse_args([]).n == N and build_parser().parse_args([]).workers == 2 and build_parser().parse_args(["--smoke", "A", "early", "q70_x"]).smoke == ["A", "early", "q70_x"], "parser")
    _self_test_lot(check, base)
    print("t594_lever_paired self-test: OK")
    return 0


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    use_family(a.family)
    if a.self_test:
        return self_test()
    if a.candidates:
        candidates(a.candidates.upper(), a.n)
        return 0
    if a.status:
        install()
        status(a.status.upper())
        return 0
    if a.smoke:
        import gzip
        import t594_ceiling_paired as P
        import t594_geometry_hangs as G
        sym, era, name = a.smoke[0].upper(), a.smoke[1], a.smoke[2]
        with io.open(levp_file(sym), encoding="utf-8") as f:
            c = json.load(f)
        win = ERA_WINDOW[era]
        with gzip.open(os.path.join(G.POOL, "%s_%s_%s.json.gz" % (sym, name, win)), "rt", encoding="utf-8") as f:
            dl = json.load(f)
        b_path = os.path.join(G.POOL, "%s_%s_%s.json.gz" % (sym, twin_name(name), win))
        if not os.path.exists(b_path):
            b_path = os.path.join(G.POOL, "%s_%s_%s.json.gz" % (sym, c["parent_of"][name], win))
        with gzip.open(b_path, "rt", encoding="utf-8") as f:
            db = json.load(f)
        lines = smoke(sym, era, name, P.real_base(sym)[0], c, dl, db)
        print("\n".join(lines))
        return 1 if any(x.startswith("MISS") for x in lines) else 0
    if a.score:
        try:
            import psutil
            psutil.Process().nice(psutil.IDLE_PRIORITY_CLASS)
        except Exception:
            pass
        units, missing = compare([x.upper() for x in a.legs.split(",") if x])
        print("\n".join(header(legs=", ".join(x.upper() for x in a.legs.split(",") if x))))
        print("BASIS: %d units against ceiling-15 twins (today's core), %d against the f_ parents of the pool" % (sum(1 for u in units if u["basis"] == "twin"), sum(1 for u in units if u["basis"] == "parent")))
        print("\n".join(table(units)))
        print("\n".join(episode_lines(units)))
        if FAMILY == "lot":
            legs = [x.upper() for x in a.legs.split(",") if x]
            sk = skipped_of(legs)
            print("\n".join(window_lines(units)))
            print("\n".join(leg_lines(units)))
            print("\n".join(split_lines(units)))
            print("\n".join(skip_lines(sk)))
            print("\n".join(score_lot(units, missing, sk)))
            if a.units:
                print("\n".join(unit_lines(units)))
        else:
            print("\n".join(score(units, missing)))
        return 0
    if a.one or a.run:
        install()
        import t509_rank_transfer as T
        if a.one:
            sym, era, name = a.one
            T.run_one(sym.upper(), era, name, source=SOURCE)
            return 0
        return T.run_pair(a.run.upper(), [e for e in a.eras.split(",") if e], a.workers, source=SOURCE)
    build_parser().print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
