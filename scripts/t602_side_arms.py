"""T-602: lot arms on ONE side of the champion, and the multiplier onset at knee 2, on the farm (the T-514 stage-1 frame).

Every arm is the champion's own config plus ONE patch of config fields (nothing in python_bridge changes), run on the
farm on OUR tape beside the champion's control, one driver and one world (scripts/t514_lever_tournament.py farm_ours
is the model; this script has its own copy of that body because a per-side arm needs the control of the leg).

  lst2          mult_start_base pulled DOWN to 2 on each side where it is above 2 and the ladder is not flat
                (every shift arm of T-434 moved the chain LATER; the mirror was never run)
  lc4H / lc4F   lc4 (max_lot_base x4 inside the lab clamp) on the HEAVY / the FREE side only
  lt7H / lt7F   lt7 (the compounding from knee 7 and the cap x4) on the HEAVY / the FREE side only

HEAVY side = the side whose hourly floating minimum in the champion's OWN control document is the lower; FREE side = the
other.  The rule is recomputed from the control at decision time and recorded in logs/t602/heavy_<SYM>.json - never a list
of names (the side split of 17.10 found the lot relief on the BUY side of three GBP pairs and the cheap income on the SELL
side; on another leg the sides may be the other way round).  An arm that changes nothing in a leg's config is skipped and
said so.

    python -X utf8 scripts/t602_side_arms.py --farm USDJPY --arms lst2,lc4H,lc4F,lt7H,lt7F
    python -X utf8 scripts/t602_side_arms.py --report USDJPY,USDCAD
    python -X utf8 scripts/t602_side_arms.py --judge USDJPY
    python -X utf8 scripts/t602_side_arms.py --self-test
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t514_lever_tournament as T  # noqa: E402

ARMS = ("lst2", "lc4H", "lc4F", "lt7H", "lt7F")
SIDES = ("buy", "sell")
SIDE_KEY = {"buy": "long", "sell": "short"}
STORE = os.path.join(ROOT, "logs", "t602")


def other(side):
    return "sell" if side == "buy" else "buy"


def median(v):
    """The usual median: the middle value, the mean of the two middle ones for an even count (the first edition took index len // 2, the UPPER middle, on 14 legs - reader round 20)."""
    v = sorted(v)
    n = len(v)
    if not n:
        return float("nan")
    return v[n // 2] if n % 2 else 0.5 * (v[n // 2 - 1] + v[n // 2])


def heavy_side(doc):
    """(side, {side: lowest hourly floating minimum}) from a control document; None when the curves are missing."""
    mins = {}
    for side in SIDES:
        cur = ((doc.get("sides") or {}).get(SIDE_KEY[side]) or {}).get("floating_min") or []
        vals = [float(x) for x in cur if x is not None]
        if not vals:
            return None, mins
        mins[side] = min(vals)
    # the lower (more negative) minimum is the heavy side; an exact tie goes to buy (named, not hidden)
    return ("buy" if mins["buy"] <= mins["sell"] else "sell"), mins


def is_flat(cfg, side):
    """A ladder whose mult_stop sits below mult_start is flat by construction (every lot arm is a no-op there)."""
    ms = int(cfg.get("mult_start_base_%s" % side) or 0)
    stop = int(cfg.get("mult_stop_base_%s" % side) or 0)
    return bool(stop) and stop < ms


def onset_patch(cfg):
    out = {}
    for side in SIDES:
        ms = int(cfg.get("mult_start_base_%s" % side) or 0)
        if ms > 2 and not is_flat(cfg, side):
            out["mult_start_base_%s" % side] = 2
    return out


def side_patch(arm, cfg, heavy):
    """The patch of a one-side lot arm: lc4 or lt7 of scripts/t514_lever_tournament.py applied to the heavy (H) or the free (F) side only."""
    base, which = arm[:-1], arm[-1]
    side = heavy if which == "H" else other(heavy)
    out = {}
    if base in T.LOT_CAP:
        out.update(T.lot_cap_raised(cfg, side, T.LOT_CAP[base]))
    else:
        knee, k = T.LOT_TAIL[base]
        st = int(cfg.get("mult_start_base_%s" % side) or 0)
        out.update(T.lot_shift_chain(cfg, side, max(0, knee - st)))
        out.update(T.lot_cap_raised(cfg, side, k))
    return out


def arm_patch(arm, cfg, heavy):
    """{patch} of an arm against the champion's config; {} means the arm changes nothing in this leg (skipped)."""
    if arm == "lst2":
        return onset_patch(cfg)
    if arm in ("lc4H", "lc4F", "lt7H", "lt7F"):
        if heavy is None:
            raise ValueError("a one-side arm needs the heavy side of the leg")
        return side_patch(arm, cfg, heavy)
    raise ValueError("unknown arm %r" % (arm,))


def control_doc(sym):
    import t508_floor_levers as F
    from python_bridge.catalog import cardfile
    for ext in (".json.gz", ".json"):
        q = os.path.join(T.FARM_CATALOG, sym, "champion" + ext)
        if os.path.exists(q):
            return F._doc_of_card(cardfile.read_json(q), q), q
    return None, None


def decide_heavy(sym, log=print):
    doc, q = control_doc(sym)
    if not doc:
        log("[T-602] %s: no control document in %s - the one-side arms cannot be placed" % (sym, T.FARM_CATALOG))
        return None
    heavy, mins = heavy_side(doc)
    os.makedirs(STORE, exist_ok=True)
    with open(os.path.join(STORE, "heavy_%s.json" % sym), "w", encoding="utf-8") as fh:
        json.dump({"sym": sym, "heavy": heavy, "floating_min": mins, "source": q, "mtime": os.path.getmtime(q)}, fh, sort_keys=True)
    log("[T-602] %s: heavy side %s (lowest hourly floating buy %.0f, sell %.0f) from %s" % (sym, heavy, mins.get("buy", float("nan")), mins.get("sell", float("nan")), os.path.basename(q)))
    return heavy


def farm_arms(sym, arms, log=print):
    """The control and the arms on OUR tape on the farm - the body of t514 farm_ours with this script's arms."""
    import t215_realmoney as rm
    import farm_cache_warm as FW
    import t509_rank_transfer as K
    from python_bridge.fleet_policy import mem_per_worker_for
    from python_bridge.study import dispatch_configs
    rm.set_profile("robo")
    base = dict(rm.champion_config(sym, "robo"))
    heavy = decide_heavy(sym, log) if any(a != "lst2" for a in arms) else None
    jobs = {"champion": base}
    skipped = {}
    for a in arms:
        if a != "lst2" and heavy is None:
            skipped[a] = "no heavy side"
            continue
        patch = arm_patch(a, base, heavy)
        if not patch:
            skipped[a] = "changes nothing in this config"
            continue
        cfg = dict(base)
        cfg.update(patch)
        bad = T.config_problems(sym, cfg)
        if bad:
            skipped[a] = "invalid for the engine: %s" % "; ".join(bad)[:200]
            continue
        jobs[a] = cfg
    for a, why in sorted(skipped.items()):
        log("[T-602] %s %s: not run - %s" % (sym, a, why))
    if len(jobs) == 1 and arms:
        log("[T-602] %s: no arm left to run" % sym)
        return 0
    os.makedirs(STORE, exist_ok=True)
    with open(os.path.join(STORE, "jobs_%s.json" % sym), "w", encoding="utf-8") as fh:
        json.dump({"sym": sym, "heavy": heavy, "arms": {a: {k: v for k, v in c.items() if base.get(k) != v} for a, c in jobs.items() if a != "champion"}, "skipped": skipped}, fh, sort_keys=True, default=str)
    cat = os.path.join(T.FARM_CATALOG, sym)
    os.makedirs(cat, exist_ok=True)

    def warm():
        ok, lines = FW.warm(sym, T.OURS[0], T.OURS[1])
        for ln in lines:
            log("[warm] %s" % ln)
    warm()
    res, fail = K.dispatch_retry(lambda: dispatch_configs("t602_side", jobs, sym, T.OURS[0], T.OURS[1], rm.flags_for("control"), cat, mem_per_worker_mb=mem_per_worker_for(sym, T.OURS[0], T.OURS[1]),
                                                          local_per_worker_gb=3.0, local_cap=0, job_timeout=14400, allow_local_fallback=False, remote_max_workers=10), log=log, between=warm)
    if fail:
        log("[T-602] farm: failure %s" % fail)
        return 2
    log("[T-602] farm %s: %d cards in %s" % (sym, len(jobs), cat))
    return 0


def _card(sym, name):
    import t508_floor_levers as F
    from python_bridge.catalog import cardfile
    for ext in (".json.gz", ".json"):
        q = os.path.join(T.FARM_CATALOG, sym, name + ext)
        if os.path.exists(q):
            return F._doc_of_card(cardfile.read_json(q), q), q
    return None, None


def judge(sym, log=print):
    """The judged mini-run: did the changed path fire?  For every arm card of the leg: the patch is in its config, the patched side's cycles differ from the control's, the other side's cycle count stays near the control's."""
    ctl, _q = _card(sym, "champion")
    if not ctl:
        log("[T-602] %s: no control card" % sym)
        return 2
    heavy = decide_heavy(sym, lambda m: None)
    jobs = {}
    jp = os.path.join(STORE, "jobs_%s.json" % sym)
    if os.path.exists(jp):
        with open(jp, encoding="utf-8") as fh:
            jobs = json.load(fh).get("arms", {})

    def side_stats(doc, side):
        d = 1 if side == "buy" else -1
        cs = [c for c in doc.get("cycles_raw") or [] if c.get("direction") == d]
        return len(cs), sum(float(c.get("profit") or 0.0) for c in cs if c.get("closed")), max([int(c.get("levels") or 0) for c in cs] or [0])
    log("[T-602] judge %s (heavy %s)" % (sym, heavy))
    bad = 0
    for arm in ARMS:
        doc, q = _card(sym, arm)
        if not doc:
            log("  %-5s no card" % arm)
            continue
        want = jobs.get(arm) or {}
        row = []
        for side in SIDES:
            c0, c1 = side_stats(ctl, side), side_stats(doc, side)
            row.append("%s: cycles %d -> %d, closed profit %.0f -> %.0f, deepest %d -> %d" % ((side,) + (c0[0], c1[0], c0[1], c1[1], c0[2], c1[2])))
        touched = sorted(set(k.rsplit("_", 1)[-1] for k in want))
        fired = any(side_stats(ctl, s) != side_stats(doc, s) for s in touched) if touched else False
        if not fired:
            bad += 1
        log("  %-5s patch on %s: %s | %s" % (arm, touched or "-", "FIRED" if fired else "NO CHANGE on the patched side", " | ".join(row)))
    return 0 if not bad else 1


def report(symbols, log=print):
    """Per leg and arm: the paired verdict of the yearly ratio against the control, the change of income and floor, trades; a summary per arm."""
    import t508_floor_levers as F
    rows = []
    for sym in symbols:
        ctl, _q = _card(sym, "champion")
        if not ctl:
            continue
        a, b = F._ep(T.OURS[0]), F._ep(T.OURS[1])
        c0 = T.cell_metric(ctl, a, b)
        rec = os.path.join(STORE, "heavy_%s.json" % sym)
        if os.path.exists(rec):                                      # the arms were placed by an earlier control: say so when this control disagrees
            with open(rec, encoding="utf-8") as fh:
                was = json.load(fh).get("heavy")
            now_h = heavy_side(ctl)[0]
            if was and now_h and was != now_h:
                log("[T-602] %s: HEAVY SIDE CHANGED: the arms were placed for %s, this control says %s" % (sym, was, now_h))
        for arm in ARMS:
            doc, _q2 = _card(sym, arm)
            if not doc:
                continue
            m = T.cell_metric(doc, a, b)
            rows.append({"sym": sym, "arm": arm, "m": m, "ctl": c0, "v": T.verdict(c0["yearly"], m["yearly"])})
    log("T-602 on the champions' tape (the farm, the interleaved driver): arm against the champion's control of the same leg")
    log("%-7s %-5s %9s %9s %8s %8s %7s %7s  %s" % ("leg", "arm", "income0", "income", "floor0", "floor", "trades", "ratio", "verdict"))
    for r in rows:
        m, c = r["m"], r["ctl"]
        log("%-7s %-5s %9.0f %9.0f %8.0f %8.0f %7.3f %7.3f  %s" % (r["sym"], r["arm"], c["income"], m["income"], c["floor"], m["floor"], (m["trades"] / c["trades"]) if c["trades"] else float("nan"),
                                                                   (m["yearly"] / c["yearly"]) if c["yearly"] else float("nan"), r["v"] or "-"))
    log("")
    for arm in ARMS:
        rs = [r for r in rows if r["arm"] == arm]
        if not rs:
            continue
        w = sum(1 for r in rs if r["v"] == "win")
        l = sum(1 for r in rs if r["v"] == "loss")
        t = sum(1 for r in rs if r["v"] == "tie")
        di = sorted((r["m"]["income"] - r["ctl"]["income"]) / r["ctl"]["income"] for r in rs if r["ctl"]["income"] > 0)
        df = sorted(r["m"]["floor"] / r["ctl"]["floor"] for r in rs if r["ctl"]["floor"] > 0)
        log("%-5s legs %d | yearly ratio won / lost / tied %d / %d / %d | median d income %.1f%% | median floor x%.2f" % (
            arm, len(rs), w, l, t, 100.0 * median(di), median(df)))
    return rows


def self_test():
    # heavy side: the lower floating minimum; a tie goes to buy; missing curves give None
    def doc(lm, sm):
        return {"sides": {"long": {"floating_min": lm}, "short": {"floating_min": sm}}}
    assert heavy_side(doc([0, -5, -2], [0, -3, -1]))[0] == "buy"
    assert heavy_side(doc([0, -2], [0, -9]))[0] == "sell"
    assert heavy_side(doc([-4], [-4]))[0] == "buy", "an exact tie is named buy"
    assert heavy_side(doc([None, -1, None], [None, -2, 5]))[0] == "sell" and heavy_side(doc([None, -1], [None, -2]))[1] == {"buy": -1.0, "sell": -2.0}
    assert heavy_side(doc([None, 3.0, 4.0], [None, 5.0, 6.0]))[1] == {"buy": 3.0, "sell": 5.0}, "an hour without a value is skipped, never read as zero"
    assert heavy_side({"sides": {}})[0] is None and heavy_side(doc([], [1]))[0] is None, "missing curves must not invent a side"
    assert other("buy") == "sell" and other("sell") == "buy"
    # the median is the middle value, the mean of the two middle ones for an even count
    assert median([3, 1, 2]) == 2 and median([4, 1, 3, 2]) == 2.5 and median([5]) == 5 and median([1, 2]) == 1.5 and median([]) != median([]), "median"
    # flat ladders
    assert is_flat({"mult_start_base_buy": 5, "mult_stop_base_buy": 3}, "buy") and not is_flat({"mult_start_base_buy": 5, "mult_stop_base_buy": 0}, "buy")
    assert not is_flat({"mult_start_base_buy": 5, "mult_stop_base_buy": 5}, "buy") and not is_flat({}, "buy")
    # the onset: only sides above 2 and not flat
    cfg = {"mult_start_base_buy": 4, "mult_stop_base_buy": 10, "mult_start_base_sell": 2, "mult_stop_base_sell": 0}
    assert onset_patch(cfg) == {"mult_start_base_buy": 2}
    assert onset_patch({"mult_start_base_buy": 6, "mult_stop_base_buy": 3, "mult_start_base_sell": 3}) == {"mult_start_base_sell": 2}, "a flat side is never revived"
    assert onset_patch({"mult_start_base_buy": 2, "mult_start_base_sell": 2}) == {} and onset_patch({}) == {}
    assert onset_patch({"mult_start_base_buy": 3, "mult_start_base_sell": 8}) == {"mult_start_base_buy": 2, "mult_start_base_sell": 2}
    # one-side arms: H takes the heavy side, F the other; lc4 raises only that side's cap; lt7 moves only that side's chain
    c2 = {"max_lot_base_buy": 5.0, "max_lot_base_sell": 6.0, "mult_start_base_buy": 3, "mult_start_base_sell": 4, "multi_lots_level2_start_base_buy": 6, "multi_lots_level2_start_base_sell": 7,
          "mult_stop_base_buy": 10, "mult_stop_base_sell": 11, "max_open_orders_base_buy": 15, "max_open_orders_base_sell": 15}
    ph = arm_patch("lc4H", c2, "buy")
    pf = arm_patch("lc4F", c2, "buy")
    assert ph == {"max_lot_base_buy": 20.0} and pf == {"max_lot_base_sell": 24.0}, (ph, pf)
    assert arm_patch("lc4H", c2, "sell") == {"max_lot_base_sell": 24.0} and arm_patch("lc4F", c2, "sell") == {"max_lot_base_buy": 20.0}
    th, tf = arm_patch("lt7H", c2, "buy"), arm_patch("lt7F", c2, "buy")
    assert set(k.rsplit("_", 1)[-1] for k in th) == {"buy"} and set(k.rsplit("_", 1)[-1] for k in tf) == {"sell"}, (th, tf)
    assert th["mult_start_base_buy"] == 7 and th["max_lot_base_buy"] == 20.0 and tf["mult_start_base_sell"] == 7 and tf["max_lot_base_sell"] == 24.0, (th, tf)
    # an uncapped side has no cap to raise: lc4 changes nothing there
    assert arm_patch("lc4H", {"max_lot_base_buy": 0, "max_lot_base_sell": 6.0}, "buy") == {}
    assert arm_patch("lst2", c2, None) == {"mult_start_base_buy": 2, "mult_start_base_sell": 2}
    for bad_call in (lambda: arm_patch("lc4H", c2, None), lambda: arm_patch("zzz", c2, "buy")):
        try:
            bad_call()
        except ValueError:
            pass
        else:
            raise AssertionError("a bad call must be refused")
    assert len(set(ARMS)) == len(ARMS) == 5
    print("t602_side_arms self-test: OK (heavy side by the lower floating minimum, tie and missing curves named; the onset skips flat sides and sides at 2; H / F take opposite sides and touch only their own fields; lt7 moves only its side's chain)")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--farm", metavar="SYM")
    ap.add_argument("--arms", default=",".join(ARMS))
    ap.add_argument("--judge", metavar="SYM")
    ap.add_argument("--report", metavar="SYM1,SYM2")
    ap.add_argument("--write", metavar="PATH")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.farm:
        arms = [x for x in a.arms.split(",") if x and x != "none"]          # --arms none = the control alone (the first stage of a leg that has no control card yet)
        bad = [x for x in arms if x not in ARMS]
        if bad:
            raise SystemExit("unknown arms %s" % bad)
        done, failed = 0, []
        for sym in a.farm.split(","):
            try:
                r = farm_arms(sym, arms)
            except (Exception, SystemExit) as e:                 # a banned symbol (docs/symbol_bans.yaml), a tape without a quality report, a refused config: say so and go on with the next leg
                failed.append("%s: %s: %s" % (sym, type(e).__name__, str(e)[:140]))
                print("[T-602] %s FAILED: %s" % (sym, failed[-1]))
                continue
            if r == 0:
                done += 1
            else:
                failed.append("%s: the farm run returned %s" % (sym, r))
        if failed:
            print("[T-602] FAILED LEGS (%d of %d): %s" % (len(failed), len(failed) + done, " | ".join(failed)))
        return 0 if done else 2                                   # a chain goes on to its next command while at least one leg ran
    if a.judge:
        return judge(a.judge)
    if a.report:
        lines = []
        report(a.report.split(","), log=lambda m: (lines.append(m), print(m)))
        if a.write:
            with open(a.write, "w", encoding="utf-8") as fh:
                fh.write("\n".join(lines) + "\n")
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
