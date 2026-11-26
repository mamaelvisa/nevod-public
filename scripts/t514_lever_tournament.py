# -*- coding: utf-8 -*-
"""T-514: THE SELECTIVE LEVER TOURNAMENT - the gate (market alarm of T-511) AND a heavy side, against the champion, the shorter ladder, the entry pause and RANDOM windows of the same burden.

WHY. After T-513.1 the ceiling of a protection that acts only when the market alarm is on AND the book is heavy is cheap (0.02-0.07 of yearly income per unit of floor against 0.17 for scaling the lot) - but a ceiling ignores realized
losses. The only honest test is an engine run with the reaction in it, judged PAIRED per (leg, era) cell against the champion on the SAME clean-started window, with the income half and the floor half named separately, the trades
counted, and a control that carries the same burden without the information (random windows of the same number of days, the precedent of scripts/vol_windows.py).

CELLS: 7 legs (scripts/t510_regime_markers.LEGS) x 3 eras (early 2010-05-20..2014-12-01 and mid 2015-01-20..2022-05-01 on the Dukascopy history, locally; ours 2022-06-01..2026-07-15 on the farm).
ARMS (every arm is the champion's config plus ONE patch; the lots are the unit x the smaller first lot of the champion):
  cap    max_open_orders one lower on both sides - the simple shortening of what the lever shortens (T-351.2: without this control two legs of five would have read the opposite way). NO ENGINE CHANGE.
  cap2, cap3  the same, two and three knees lower (T-516, the depth of the one lever that paid in T-514: where does the ladder-shortening stop paying). NO ENGINE CHANGE.
  pause  new_position_pauses = the gate windows: no new basket while the alarm is on. NO ENGINE CHANGE.
  tpause trade_pauses = the gate windows: no new basket AND no new knee while the alarm is on - a growth halt that realizes nothing (added 02.10 after the mini-run of the first two arms and BEFORE any run of this one, predict_1002b). NO ENGINE CHANGE.
  gF     riskoff: the gate windows, a side with >= 64 units open is closed whole (keep 0).                       ENGINE (T-514 worktree)
  gH     riskoff: the same windows and trigger, the side is drained to 32 units by closing the outermost knees.  ENGINE
  rF/rH  gF / gH on RANDOM windows with the same number of days: does the ALARM carry information, or did we only react more?
  bF     gF with the window = the whole era: the book alone, no alarm (the class of T-343.4).
The floor is the piggy-bank machine of T-411/T-508 on the hourly curves (scripts/t508_floor_levers.measure); a drained chunk of mode H is returned to the books at its own time (the engine writes the events of the reaction;
a chunk realized inside a cycle would otherwise reach the balance only when the cycle closes - an optimistic floor, found by reading the core, T-514).

    python -X utf8 scripts/t514_lever_tournament.py --self-test
    python -X utf8 scripts/t514_lever_tournament.py --windows USDJPY            # the gate, random and book windows of the three eras
    python -X utf8 scripts/t514_lever_tournament.py --run USDJPY --arms cap,pause --eras early,mid --workers 2
    python -X utf8 scripts/t514_lever_tournament.py --farm USDJPY --arms cap,pause
    python -X utf8 scripts/t514_lever_tournament.py --report USDJPY,USDCAD --write docs/reports/T514_lever_tournament.txt
"""
# table:ok - the verdict table below is PAIRED per cell, decomposed (income and floor) and carries the trades; it is built from the hourly legs of the piggy machine, not from cards, so scripts/verdict_table.py cannot take it
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import io
import json
import math
import os
import random
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

STORE = os.path.join(ROOT, "logs", "t514")
SUB = "t514"                                    # logs/t485_hist/t514: the run documents of the arms
FARM_CATALOG = os.path.join(ROOT, "run_catalog", "T514_POOL")
OURS = ("2022-06-01", "2026-07-15")
ERAS = ("early", "mid", "ours")
LEGS = ("USDJPY", "USDCAD", "NZDUSD", "GBPCHF", "EURCAD", "GBPCAD", "NZDCHF")
UNITS_BOOK = 64.0               # a side is heavy from this many units (T-511); the unit is the smaller first lot of the champion
UNITS_KEEP = 32.0               # mode H keeps this many
SEED = 514
TIE = 0.02                      # a paired ratio within 2% of the control's is a tie (as T-510)
ENGINE_ARMS = ("gF", "gH", "rF", "rH", "bF")
FREE_ARMS = ("cap", "pause", "tpause")
AGE_DAYS = {"age365": 365, "age730": 730, "age1460": 1460}          # T-594: close the basket AT MARKET at this age (close_basket_at_age_hours, T-362) on both sides - on the HISTORY cells where the champions' multi-year hangs live; NO ENGINE CHANGE
AGE_ARMS = tuple(AGE_DAYS)
DECAY_DAYS = {"dec365": 365, "dec730": 730}                              # T-594: shrink the take of a basket this old to breakeven (take_profit_decay_after_hours / _frac 1.0, T-134) on both sides - it sets the exit bar of an old basket to breakeven (it books the swap accumulated and RAISES the bar on a side whose tier take is negative at its knee count, reader round 3); per-side driver; NO ENGINE CHANGE
DECAY_ARMS = tuple(DECAY_DAYS)
GEOM_SCALE = {"tp70": ("take_proffit_base_pips", 0.7, 5), "st130": ("grid_step_base_pips", 1.3, 2)}   # T-595: the BASE take scaled by 0.7 / the BASE step by 1.3 on both sides (rounded, never below the floor 5 / 2 pips; tiers, lots, ceilings untouched): the geometry levers the pool of T-594.2 points at (a nearer take and a wider step hang less) - paid for with income per cycle; per-side driver; NO ENGINE CHANGE
GEOM_ARMS = tuple(GEOM_SCALE)
INTERLEAVED_ARMS = AGE_ARMS + ("noopI",)                                # T-594: the arms the INTERLEAVED driver runs (T-477: the per-side engine refuses the age close); noopI = the no-op patch on that same driver, the control of the age arms
DEPTH = {"cap": 1, "cap2": 2, "cap3": 3, "cap4": 4, "cap5": 5, "cap6": 6, "cap7": 7}        # the ladder-depth arms (T-516, T-517): the knee cap of the champion lowered by this many knees on both sides
DEPTH_ARMS = ("cap2", "cap3", "cap4", "cap5", "cap6", "cap7")
LOT_CAP = {"lc2": 2.0, "lc4": 4.0}                   # T-434 (16.10): the lot CAP raised - max_lot_base is a COEFFICIENT of the first lot (docs/fields.yaml); the champions' cap binds at knee 5-12, the median 7 (core-digger census 16.10), and
                                                     # from there the ladder of lots is FLAT, so a bigger multiplier on the senior knees is inert until the cap is raised; T-479 lowered the cap (x0.75, x0.5, x0.25) and lost, nothing raised it
LOT_SHIFT = {"ls2": 2}                               # the whole lot chain (mult_start, the tier starts, mult_stop) pushed LATER by this many knees: a longer flat head, the compounding starts later (T-433: only a late start can lower the required rebound)
LOT_TAIL = {"lt7": (7, 4.0)}                         # 'flat in the middle, the multiplier only on the last knees': the compounding starts at knee 7 (chain shifted by 7 - mult_start, never earlier) AND the cap x4, so the tail has room to grow
LOT_ARMS = tuple(LOT_CAP) + tuple(LOT_SHIFT) + tuple(LOT_TAIL)
LOT_CHAIN = ("multi_lots_level2_start_base", "multi_lots_level3_base", "mult4_base")       # the tier starts of the lot chain, each above mult_start and within max_open_orders (python_bridge/config.py validate())
LOT_CAP_MAX = 50.0                                   # the optimizer/adaptive clamp of max_lot (python_bridge/engine/settings.py:30-35): stay inside it
STOP_FIELDS = ("mult_stop_base", "grid_stop_base")          # stops: a value above the lowered cap is brought down to it
TIER_FIELDS = ("grid_level_base",                                          # T-521 (dw-09 F1): the engine wants it 0 or above 1 and at or below max_open_orders; a champion value above the lowered cap goes to 0 = off
               "multi_lots_level2_start_base", "multi_lots_level3_base", "mult4_base", "grid_level2_start_base", "grid_level3_base",
               "take_proffit_level1_base", "take_proffit_level2_base", "take_proffit_level3_base")      # tiers: a start above the lowered cap is never reached, 0 = off (the chains are increasing, so a later tier above it follows)
ARMS = FREE_ARMS + AGE_ARMS + DECAY_ARMS + GEOM_ARMS + DEPTH_ARMS + LOT_ARMS + ENGINE_ARMS
MINI_ARMS = ARMS + ("noop", "noopI")                      # noop: a no-op patch, only for the judged mini-run (the OFF-equality against the champion's own run)
TOTAL_CELLS = 21                # the cells the pre-registered thresholds were written for: 7 legs x 3 eras
WINDOW_FMT = "%Y-%m-%d %H:%M"   # the format of trade_pauses / new_position_pauses (scripts/vol_windows.py)


# ------------------------------------------------------------------ windows

def iso(epoch: int) -> str:
    return dt.datetime.utcfromtimestamp(int(epoch)).strftime(WINDOW_FMT)


def to_windows(iv: list) -> list:
    return [[iso(s), iso(e)] for s, e in iv]


def era_epochs(era: str) -> tuple:
    import t508_floor_levers as T
    d0, d1 = OURS if era == "ours" else T.COMMON_ERA[era]
    return T._ep(d0), T._ep(d1)


def place_random(iv: list, lo: int, hi: int, rng: random.Random, grid: int = 86400) -> list:
    """The SAME NUMBER of windows with the SAME LENGTHS as `iv` (epoch-second pairs), placed at random on the day grid inside [lo, hi) without overlapping each other: the control carries the burden and the number
    of episodes of the gate and nothing of its information. (vol_windows --random draws single random DAYS: for a PAUSE the burden is the days, but a reaction fires at the START of a window, and scattered single days
    would give it far more starts than the gate has.) A window that finds no free place in 400 draws is dropped and the drop is visible in the count."""
    out = []
    for s, e in sorted(iv, key=lambda w: -(w[1] - w[0])):                  # the longest first: they are the hardest to place
        n = e - s
        if n <= 0 or hi - lo < n:
            continue
        slots = (hi - lo - n) // grid
        for _try in range(400):
            st = lo + rng.randint(0, max(slots, 0)) * grid
            if all(st + n <= a or st >= b for a, b in out):
                out.append([st, st + n])
                break
    return sorted(out)


def windows_for(sym: str, era: str, seed: int = SEED) -> dict:
    """{gate, rand, book, gate_days, share}: the alarm days of the cell as windows; RANDOM windows with the same number of days drawn among the days the vote is defined (precedent: vol_windows --random); the
    whole era as one window for the book-alone arm."""
    import lever_gate as G
    import t510_regime_markers as M
    a, b = era_epochs(era)
    days, votes = G.gate_days(sym, M.tape_of(era))
    if days is None:
        return {"gate": [], "rand": [], "book": [[iso(a), iso(b)]], "gate_days": 0, "share": 0.0}
    inside = (days * 86400 >= a) & (days * 86400 < b)
    defined = inside & (votes >= 0)
    on = defined & (votes >= G.MIN_VOTES)
    gate = G.clip(G.intervals(days, votes), a, b)
    rng = random.Random("%s:%s:%d" % (sym, era, seed))
    first_def = int(days[defined][0]) * 86400 if defined.any() else a                  # a random window may not start before the votes exist (the warm-up of the ranks)
    rand = place_random(gate, max(first_def, a), b, rng)
    return {"gate": to_windows(gate), "rand": to_windows(rand), "book": [[iso(a), iso(b)]], "gate_days": int(on.sum()), "share": float(on.sum()) / max(int(defined.sum()), 1)}


# ------------------------------------------------------------------ arms: the champion's config plus ONE patch

def reaches(levels: int, cap: int, k: int = 1) -> bool:
    """Would a cycle of this depth be cut by the cap lowered by k knees? A cycle that had `levels` knees open was refused by the new cap (cap - k) iff it went deeper than it: levels >= cap - k + 1.
    For k = 1 that is the old test (levels >= cap)."""
    return bool(cap) and int(levels or 0) >= cap - k + 1


def cap_binds(sym: str, era: str, cfg: dict, k: int = 1) -> bool:
    """Does the shorter ladder change anything in this cell? Only if some cycle of a side went deeper than the lowered cap: otherwise the arm is a byte copy of the control and a full job for nothing
    (t351_partial_sweep: 'ставятся ТОЛЬКО там, где потолок вообще связывает'). Read from the champion's own control document of the era."""
    import t508_floor_levers as T
    docs = T.era_docs(sym, True)
    try:
        views = T._era_views(docs)
    except T.NoCommonRun:                                                   # dw-11 M6: only the cycles' depths are read here, no measure at the common dates - the own window serves
        views = T._era_pick(docs)
    d = views.get(era) or {}
    caps = {1: int(cfg.get("max_open_orders_base_buy") or 0), -1: int(cfg.get("max_open_orders_base_sell") or 0)}
    for c in d.get("cycles_raw") or []:
        if reaches(c.get("levels"), caps.get(c.get("direction")), k):
            return True
    return False


def skip_reason(sym: str, era: str, arm: str, cfg: dict = None):
    """Why an arm is not run in a cell (None = it is run)."""
    if arm in DEPTH:
        cfg = cfg if cfg is not None else champion_card_config(sym)
        if not cap_binds(sym, era, cfg, DEPTH[arm]):
            return "потолок колен не связывает: рука была бы побайтной копией контроля"
        for side in ("buy", "sell"):                                         # T-521 (dw-09 F1): the multiplier cannot be switched off through mult_start_base (the EA rejects 0 and 1)
            cap = int(cfg.get("max_open_orders_base_%s" % side) or 0)
            if cap and int(cfg.get("mult_start_base_%s" % side) or 0) > cap - DEPTH[arm]:
                return "mult_start_base выше нового потолка: множитель этим полем не выключить"
    return None


def config_problems(sym: str, cfg: dict) -> list:
    """The engine's OWN validation of a patched config, asked BEFORE any run: run_one_trial refuses an invalid config only after the tape is loaded (49 s lost locally per run, a whole job on the farm; the
    depth arms of USDJPY died that way on 02.10). Fields the engine does not know are dropped here exactly as the worker drops them."""
    import dataclasses
    from python_bridge.config import SupervisorConfig
    names = {f.name for f in dataclasses.fields(SupervisorConfig)}
    return list(SupervisorConfig(symbol=sym, **{k: v for k, v in cfg.items() if k in names}).validate() or [])


def champion_card_config(sym: str) -> dict:
    """The champion's own card config - what R.run_history patches (the Dukascopy eras)."""
    from python_bridge.catalog import cardfile
    import t215_realmoney as rm
    rm.set_profile("robo")
    return dict(cardfile.read_json(str(cardfile.resolve(rm.champion_of(sym)["source"])))["config"])


def unit_lots(cfg: dict) -> float:
    lots = [float(cfg.get("lots_base_buy") or 0.0), float(cfg.get("lots_base_sell") or 0.0)]
    lots = [x for x in lots if x > 0]
    return min(lots) if lots else 0.0


def lot_shift_chain(cfg: dict, side: str, d: int) -> dict:
    """The lot chain of one side pushed `d` knees later: mult_start, the tier starts and a mult_stop that sits at or above the start (a stop BELOW the start keeps the ladder flat by construction and stays). A tier whose
    start would fall beyond max_open_orders is switched off (0, as the depth arms do). A start of 0 or 1 is no compounding start (the EA rejects it): the chain is left alone."""
    out = {}
    mo = int(cfg.get("max_open_orders_base_%s" % side) or 15)
    st = int(cfg.get("mult_start_base_%s" % side) or 0)
    d = min(d, mo - st)                                                             # the whole chain moves by the same number of knees, so its order is kept
    if d <= 0 or st < 2:
        return out
    out["mult_start_base_%s" % side] = st + d
    for fld in LOT_CHAIN:
        v = int(cfg.get("%s_%s" % (fld, side)) or 0)
        if v > 0:
            out["%s_%s" % (fld, side)] = v + d if v + d <= mo else 0
    sp = int(cfg.get("mult_stop_base_%s" % side) or 0)
    if sp >= st:
        out["mult_stop_base_%s" % side] = min(sp + d, mo)
    return out


def lot_cap_raised(cfg: dict, side: str, k: float) -> dict:
    """max_lot_base of one side times k, inside the clamp; 0 means uncapped and stays."""
    cap = float(cfg.get("max_lot_base_%s" % side) or 0.0)
    if cap <= 0.0:
        return {}
    new = min(LOT_CAP_MAX, round(cap * k, 2))
    return {"max_lot_base_%s" % side: new} if new > cap else {}


def lot_patch(arm: str, cfg: dict) -> dict:
    """The patch of a lot-ladder shape arm (T-434): the cap raised (lc2, lc4), the chain pushed later (ls2), or the tail (lt7: the compounding starts at knee 7 and the cap x4)."""
    out = {}
    for side in ("buy", "sell"):
        if arm in LOT_CAP:
            out.update(lot_cap_raised(cfg, side, LOT_CAP[arm]))
        elif arm in LOT_SHIFT:
            out.update(lot_shift_chain(cfg, side, LOT_SHIFT[arm]))
        else:
            knee, k = LOT_TAIL[arm]
            st = int(cfg.get("mult_start_base_%s" % side) or 0)
            out.update(lot_shift_chain(cfg, side, max(0, knee - st)))
            out.update(lot_cap_raised(cfg, side, k))
    if not out:
        raise SystemExit("[T-434] the arm %s changes nothing in this config (no cap to raise and no chain to push): it would be a second control" % arm)
    return out


def patch_for(arm: str, cfg: dict, win: dict) -> dict:
    """The patch of an arm against the champion's config (the farm adds it to the padded config)."""
    if arm in ("noop", "noopI"):                                                       # the judged mini-run: the champion with a field set to its own value - the patch path with NO change of behaviour
        return {"max_spread": cfg.get("max_spread", 50)}
    if arm in DEPTH:
        out = {}
        for side in ("buy", "sell"):
            k = "max_open_orders_base_%s" % side
            if cfg.get(k):
                assert int(cfg[k]) - DEPTH[arm] >= 2, "a ladder of fewer than two knees is not a ladder of the champion any more"
                assert int(cfg.get("mult_start_base_%s" % side) or 0) <= int(cfg[k]) - DEPTH[arm],                     "mult_start_base above the lowered cap: the EA rejects 0 and 1, so the multiplier cannot be switched off through this field and a clamp would multiply the last knee (T-521, dw-09 F1)"
                out[k] = int(cfg[k]) - DEPTH[arm]
                # EVERY LEVEL FIELD THAT SITS ABOVE THE LOWERED CAP GOES WITH IT. The engine refuses a config whose level fields exceed max_open_orders (python_bridge/config.py validate(), the real EA's OnInit
                # chains): the multiplier and grid tiers and the take-profit tiers "can never actually be reached". A STOP field (mult_stop, grid_stop) goes down to the cap - t351_partial_sweep does the same (three NZDUSD
                # control arms burned on 19.09; here the NZDUSD and GBPCAD farm jobs and the local NZDUSD run burned on 02.10 because that file was not read first). A TIER that starts beyond the cap is never reached,
                # and 0 is what 'tier off' means: the arm is then the control truncated knee for knee, not a control whose last knee changed its step or multiplier (T-516: USDJPY cap2 and cap3 died at validation
                # on 02.10 because grid_level2_start 14 and multi_lots_level2_start 13 stood above caps 13 and 12).
                for fld in STOP_FIELDS:
                    if int(cfg.get("%s_%s" % (fld, side)) or 0) > out[k]:
                        out["%s_%s" % (fld, side)] = out[k]
                for fld in TIER_FIELDS:
                    if int(cfg.get("%s_%s" % (fld, side)) or 0) > out[k]:
                        out["%s_%s" % (fld, side)] = 0
        return out
    if arm in LOT_ARMS:
        return lot_patch(arm, cfg)
    if arm in AGE_DAYS:
        hours = float(AGE_DAYS[arm]) * 24.0
        return {"close_basket_at_age_hours_base_buy": hours, "close_basket_at_age_hours_base_sell": hours}
    if arm in GEOM_SCALE:
        fld, k, lo = GEOM_SCALE[arm]
        return {"%s_%s" % (fld, side): max(lo, int(round(float(cfg["%s_%s" % (fld, side)]) * k))) for side in ("buy", "sell") if cfg.get("%s_%s" % (fld, side))}
    if arm in DECAY_DAYS:
        hours = float(DECAY_DAYS[arm]) * 24.0
        return {"take_profit_decay_after_hours_base_buy": hours, "take_profit_decay_after_hours_base_sell": hours, "take_profit_decay_frac_base_buy": 1.0, "take_profit_decay_frac_base_sell": 1.0}
    if arm == "pause":
        return {"new_position_pauses": list(cfg.get("new_position_pauses") or []) + list(win["gate"])}
    if arm == "tpause":                                                     # trade_pauses forbids the first basket AND the adding of knees (docs/fields.yaml): a growth halt in the alarm windows that realizes nothing
        return {"trade_pauses": list(cfg.get("trade_pauses") or []) + list(win["gate"])}
    u = unit_lots(cfg)
    if u <= 0:
        raise SystemExit("[T-514] у чемпиона нет положительных первых лотов")
    book = round(UNITS_BOOK * u, 6)
    assert book >= 4 * u, "book must be well above the first lot: a reaction on a book of a couple of first lots thrashes (the review of the core)"
    keep = round(UNITS_KEEP * u, 6) if arm in ("gH", "rH") else 0.0
    wk = {"gF": "gate", "gH": "gate", "rF": "rand", "rH": "rand", "bF": "book"}[arm]
    return {"riskoff_windows": win[wk], "riskoff_book_lots_base_buy": book, "riskoff_book_lots_base_sell": book, "riskoff_keep_lots_base_buy": keep, "riskoff_keep_lots_base_sell": keep}


# ------------------------------------------------------------------ the evaluation: the leg of a run document, the events of the reaction returned to the books at their time

def adjusted_leg(doc: dict, a: int, b: int) -> dict:
    """The hourly leg of a run document cut to [a, b) for the piggy machine, the cycles booked at their EXACT close times. (scripts/t508_floor_levers._ep truncates a close time to its DAY: harmless for the champions,
    whose cycles are profits - the floor of the 21 control cells is the same to 4 units of 559 330 - but a reaction realizes LOSSES, and a loss booked at the start of its day would be counted twice against the floating of the
    hours before the close.) A drain event of mode H (a chunk of knees closed inside a cycle) is added as a cycle of its own at ITS time and subtracted from the profit of the cycle of that side that holds it (the engine folds
    the chunk into the cycle's profit at the cycle's close, so the balance would otherwise miss the deficit until then). Without events the leg is the plain one."""
    import t354_short_ladder as S
    import t508_floor_levers as T
    leg = T._leg(doc)
    raw = doc.get("cycles_raw") or []
    if not (doc.get("sides") and raw):
        return T._cut(leg, a, b)
    ev = ((doc.get("riskoff_stats") or {}).get("events")) or []
    drains = [(S._ep(e[0]), 1 if str(e[1]).lower() in ("buy", "long", "1") else -1, float(e[5])) for e in ev if len(e) >= 6 and e[2] == "drain" and S._ep(e[0]) is not None]
    sub, extra = {}, []
    if drains:
        spans = []
        for i, c in enumerate(raw):
            o = S._ep(c.get("open_time"))
            if o is None:
                continue
            cl = S._ep(c.get("close_time")) if (c.get("closed") and c.get("close_time")) else None
            spans.append((i, c.get("direction"), o, cl))
        for t, d, pnl in drains:
            for i, dr, o, cl in spans:
                if dr == d and o <= t and (cl is None or t <= cl):
                    if cl is not None:
                        sub[i] = sub.get(i, 0.0) + pnl
                    break
            extra.append((t, pnl))
    cyc = []
    for i, c in enumerate(raw):
        if c.get("closed") and c.get("profit") is not None and c.get("close_time"):
            t = S._ep(c["close_time"])
            if t is not None:
                cyc.append((t, float(c["profit"]) - sub.get(i, 0.0)))
    cyc += extra
    cyc.sort()
    return T._cut({"hours": leg["hours"], "cycles": cyc}, a, b)


def leak_count(doc: dict, short_s: float = 5.0) -> int:
    """The reviewer's signature of a possible F defect (T-514, independent read of the core): after a basket CLOSED BY THE REACTION the next cycle of the same side is a 1-level cycle that lives only a few
    seconds - the first knee force-closed by an 'Invalid stops' fallback stage left armed by the flattened basket. 0 on a healthy run; the control has none either."""
    import datetime as dtm
    import t354_short_ladder as S

    import t515_exposure as X

    def life(c):
        f = X._ts                                                           # T-521 (dw-09 F3): with or without a fraction of a second (a fraction-less stamp used to parse as None and the leak went uncounted)
        try:
            return (f(c["close_time"]) - f(c["open_time"])).total_seconds()
        except (KeyError, TypeError, ValueError):
            return None
    raw = doc.get("cycles_raw") or []
    n = 0
    for c in raw:
        if c.get("close_reason") != "riskoff":
            continue
        cl = S._ep(c.get("close_time"))
        if cl is None:
            continue
        nxt = [x for x in raw if x is not c and x.get("direction") == c.get("direction") and S._ep(x.get("open_time")) is not None and S._ep(x["open_time"]) >= cl]
        nxt.sort(key=lambda x: str(x["open_time"]))
        if nxt and nxt[0].get("levels") == 1 and nxt[0].get("closed") and (life(nxt[0]) or 1e9) < short_s:
            n += 1
    return n


def cell_metric(doc: dict, a: int, b: int) -> dict:
    """{income, floor, yearly (income per year / floor), trades, fires} of one run document over the cell's window."""
    import t508_floor_levers as T
    m = T.measure(adjusted_leg(doc, a, b))
    years = (b - a) / T._YEAR
    st = doc.get("riskoff_stats") or {}
    fires = sum((st.get("fired_flatten") or {}).values()) + sum((st.get("fired_drain") or {}).values()) if st else None
    return {"income": m["income"], "floor": m["floor"], "yearly": (m["income"] / years) / m["floor"] if m["floor"] > 0 else None, "trades": m["trades"], "years": years, "fires": fires,
            "leaks": leak_count(doc) if st else None}


def verdict(r0, r1, tie: float = TIE):
    if r0 is None or r1 is None or r0 != r0 or r1 != r1:          # T-525 (dw-12 B-L8): a NaN ratio is not a measured tie
        return None
    tol = max(tie * max(abs(r0), abs(r1)), 0.005)                           # T-521 (dw-09 F2): the band is relative to the LARGER of the two ratios, so verdict(a, b) is the mirror of verdict(b, a); it was relative to the first argument (17 pairs of 2000 near the edge were asymmetric)
    return "win" if r1 - r0 > tol else "loss" if r0 - r1 > tol else "tie"


# ------------------------------------------------------------------ the runs

def run_path(sym: str, era: str, arm: str) -> str:
    import t485_reserve as R
    import t508_floor_levers as T
    d0, d1 = T.COMMON_ERA[era]
    return R.hist_path(sym, d0, d1, arm=arm, sub=SUB)


def run_one(sym: str, era: str, arm: str, log=print) -> str:
    """One arm on one Dukascopy era from a clean account (t485_reserve.run_history with the patch). The control is the champion's common-window run (T-508)."""
    import t485_reserve as R
    import t508_floor_levers as T
    cfg = champion_card_config(sym)
    win = windows_for(sym, era)
    patch = patch_for(arm, cfg, win)
    if not patch:
        raise SystemExit("[T-514] %s %s %s: пустая правка" % (sym, era, arm))
    # dw-11 M5: resume only a document of THIS arm's current patch on THIS champion (a re-defined arm used to be answered by its old file)
    if R.resume(run_path(sym, era, arm), R.doc_identity(sym, patch), log=log):
        return run_path(sym, era, arm)
    bad = config_problems(sym, dict(cfg, **patch))
    if bad:
        raise SystemExit("[T-514] %s %s %s: конфиг руки недействителен для движка, прогон не начат: %s" % (sym, era, arm, "; ".join(bad)[:400]))
    d0, d1 = T.COMMON_ERA[era]
    out = R.run_history(sym, d0, d1, log=log, config_patch=patch, arm=arm, sub=SUB, interleaved=arm in INTERLEAVED_ARMS)
    if arm in ENGINE_ARMS:
        with gzip.open(out, "rt", encoding="utf-8") as f:
            has = (json.load(f).get("riskoff_stats") or {}).get("armed") is not None
        if not has:
            os.replace(out, out + ".NO_RISKOFF_STATS")
            raise SystemExit("[T-514] %s %s %s: у документа нет riskoff_stats - движок без рычага молча отбросил поля и вернул контроль; документ отложен (*.NO_RISKOFF_STATS), "
                             "engine arms must be launched through the worktree/merged engine (T514_ENGINE_LAUNCHER)" % (sym, era, arm))
    return out


def run_pair(sym: str, eras: list, arms: list, workers: int, log=print, poll: float = 15.0, sleep=time.sleep) -> int:
    """All (era, arm) runs of the leg locally, `workers` at a time, a new one only when the machine has the memory and the orchestrator of the extra legs does not hold the machine (the flag of T-509)."""
    import t509_rank_transfer as K
    os.makedirs(STORE, exist_ok=True)
    cfg0 = champion_card_config(sym)
    skipped = [(e, a, skip_reason(sym, e, a, cfg0)) for e in eras for a in arms]
    for e, a, why in skipped:
        if why:
            log("[T-514] %s %s %s: не считается - %s" % (sym, e, a, why))
    import t485_reserve as R
    cat, rid = R.champion_ref(sym)

    def done(e, a):
        """dw-11 M5: a saved run is done only when it carries the arm's CURRENT patch on this champion (a stale one is moved aside)."""
        try:
            patch = patch_for(a, cfg0, windows_for(sym, e))
        except Exception:                                               # noqa: BLE001 - not provably fresh: run_one is launched and names the reason
            return False
        return R.resume(run_path(sym, e, a), {"catalog": cat, "run_id": rid, "config_patch": patch or {}}, log=log)
    todo = [(e, a) for e in eras for a in arms if not skip_reason(sym, e, a, cfg0) and not done(e, a)]
    log("[T-514] %s: прогонов осталось %d из %d" % (sym, len(todo), len(eras) * len(arms)))
    live, failed = [], []
    t_idle = time.time()

    launcher = os.environ.get("T514_ENGINE_LAUNCHER")                       # a script that imports python_bridge from the engine under test, then runs the script named by its first argument

    def start(e, a):
        cmd = [sys.executable, "-u", "-X", "utf8"] + ([launcher, "t514_lever_tournament.py"] if launcher else [os.path.abspath(__file__)]) + ["--one", sym, e, a]
        return subprocess.Popen(cmd, cwd=ROOT,
                                stdout=open(os.path.join(STORE, "run_%s_%s_%s.log" % (sym, e, a)), "a", encoding="utf-8"), stderr=subprocess.STDOUT)
    while todo or live:
        for p, e, a in list(live):
            rc = p.poll()
            if rc is not None:
                live.remove((p, e, a))
                if rc != 0:
                    failed.append((e, a, rc))
                    log("[T-514] %s %s %s: код %d" % (sym, e, a, rc))
        while todo and len(live) < workers and not K.yielding() and K.mem_ok(K.expected_peak_mb(sym, todo[0][0]), None):
            e, a = todo.pop(0)
            live.append((start(e, a), e, a))
            t_idle = time.time()
        if todo and not live and time.time() - t_idle > 3 * 3600.0:
            log("[T-514] %s: три часа нет памяти под прогон, осталось %d - выхожу (резюмируемо)" % (sym, len(todo)))
            return 5
        if todo or live:
            sleep(poll)
    log("[T-514] %s: готово, не прошло %d" % (sym, len(failed)))
    return 3 if failed else 0


def farm_ours(sym: str, arms: list, log=print) -> int:
    """The control and the arms on OUR tape on the farm, with the book pad and per-side curves, one driver and one world."""
    import t215_realmoney as rm
    import farm_cache_warm as FW
    import t509_rank_transfer as K
    from python_bridge.fleet_policy import mem_per_worker_for
    from python_bridge.study import dispatch_configs
    rm.set_profile("robo")
    base = dict(rm.champion_config(sym, "robo"))
    win = windows_for(sym, "ours")
    jobs = {"champion": base}
    for a in arms:
        why = skip_reason(sym, "ours", a, base)
        if why:
            log("[T-514] %s ours %s: не считается - %s" % (sym, a, why))
            continue
        cfg = dict(base)
        cfg.update(patch_for(a, base, win))
        bad = config_problems(sym, cfg)
        if bad:
            raise SystemExit("[T-514] %s ours %s: конфиг руки недействителен для движка, задание не подано: %s" % (sym, a, "; ".join(bad)[:400]))
        jobs[a] = cfg
    cat = os.path.join(FARM_CATALOG, sym)
    os.makedirs(cat, exist_ok=True)

    def warm():
        ok, lines = FW.warm(sym, OURS[0], OURS[1])
        for ln in lines:
            log("[прогрев] %s" % ln)
    warm()
    res, fail = K.dispatch_retry(lambda: dispatch_configs("t514_lever", jobs, sym, OURS[0], OURS[1], rm.flags_for("control"), cat, mem_per_worker_mb=mem_per_worker_for(sym, OURS[0], OURS[1]),
                                                          local_per_worker_gb=3.0, local_cap=0, job_timeout=14400, allow_local_fallback=False, remote_max_workers=10), log=log, between=warm)
    if fail:
        log("[T-514] ферма: отказ %s" % fail)
        return 2
    log("[T-514] ферма %s: %d карточек в %s" % (sym, len(jobs), cat))
    return 0


# ------------------------------------------------------------------ the report

def _load_gz(path: str):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def cell_docs(sym: str) -> dict:
    """{era: {name: (doc, a, b)}} of the control and of every arm that has its run."""
    import t508_floor_levers as T
    from python_bridge.catalog import cardfile
    out = {e: {} for e in ERAS}
    picks = T._era_pick(T.era_docs(sym, False))
    for era in ("early", "mid"):
        d0, d1 = T.COMMON_ERA[era]
        a, b = T._ep(d0), T._ep(d1)
        if era in picks:
            out[era]["control"] = (T._common_view(picks[era], era), a, b)
        for arm in ARMS:
            p = run_path(sym, era, arm)
            if os.path.exists(p):
                out[era][arm] = (_load_gz(p), a, b)
    a, b = T._ep(OURS[0]), T._ep(OURS[1])
    for name in ("champion",) + ARMS:
        for ext in (".json.gz", ".json"):
            q = os.path.join(FARM_CATALOG, sym, name + ext)
            if os.path.exists(q):
                doc = T._doc_of_card(cardfile.read_json(q), q)
                if doc:
                    out["ours"]["control" if name == "champion" else name] = (doc, a, b)
                break
    return out


def collect(symbols: list, log=print) -> list:
    """[{sym, era, arm, metric, control}] for every arm run that has its control in the same cell."""
    rows = []
    for sym in symbols:
        docs = cell_docs(sym)
        for era in ERAS:
            cd = docs[era]
            if "control" not in cd:
                continue
            ctl = cell_metric(*cd["control"])
            for arm in ARMS:
                if arm in cd:
                    m = cell_metric(*cd[arm])
                    if arm in ENGINE_ARMS and m["fires"] is None:
                        log("[T-514] %s %s %s: документ без riskoff_stats - не считается (движок без рычага)" % (sym, era, arm))
                        continue
                    rows.append({"sym": sym, "era": era, "arm": arm, "m": m, "ctl": ctl})
        log("[T-514] %s: собрано" % sym)
    return rows


def _med(v: list):
    v = sorted(x for x in v if x is not None)
    if not v:
        return None
    n = len(v)
    return v[n // 2] if n % 2 else 0.5 * (v[n // 2 - 1] + v[n // 2])


def summarize(rows: list, arm: str, eras=ERAS) -> dict:
    rs = [r for r in rows if r["arm"] == arm and r["era"] in eras]
    out = {"n": len(rs), "win": 0, "loss": 0, "tie": 0, "unmeasured": 0, "d_inc": [], "d_fl": [], "d_ratio": [], "trades": [], "fires": [], "lost": 0.0, "saved": 0.0, "base_inc": 0.0, "base_fl": 0.0}
    for r in rs:
        m, c = r["m"], r["ctl"]
        v = verdict(c["yearly"], m["yearly"])
        if v is None:
            out["unmeasured"] += 1
            continue
        out[v] += 1
        if c["income"] > 0:
            out["d_inc"].append((m["income"] - c["income"]) / c["income"])
        if c["floor"] > 0:
            out["d_fl"].append((m["floor"] - c["floor"]) / c["floor"])
        if c["yearly"] and c["yearly"] > 0:
            out["d_ratio"].append(m["yearly"] / c["yearly"] - 1.0)
        out["trades"].append(m["trades"] / c["trades"] if c["trades"] else None)
        if m["fires"] is not None:
            out["fires"].append(m["fires"])
        if m["floor"] < c["floor"]:
            out["lost"] += (c["income"] - m["income"]) / c["years"]
            out["saved"] += c["floor"] - m["floor"]
            out["base_inc"] += c["income"] / c["years"]
            out["base_fl"] += c["floor"]
    out["price"] = (out["lost"] / out["saved"]) if out["saved"] > 0 else None
    out["scale_price"] = (out["base_inc"] / out["base_fl"]) if out["base_fl"] > 0 else None
    return out


def paired(rows: list, a: str, b: str) -> dict:
    """Arm a against arm b on the SAME cell (both on the control's window): win/loss/tie of a's ratio against b's."""
    by = {}
    for r in rows:
        by.setdefault((r["sym"], r["era"]), {})[r["arm"]] = r["m"]
    w = l = t = 0
    for _k, d in by.items():
        if a in d and b in d:
            v = verdict(d[b]["yearly"], d[a]["yearly"])
            if v == "win":
                w += 1
            elif v == "loss":
                l += 1
            elif v == "tie":
                t += 1
    return {"win": w, "loss": l, "tie": t, "n": w + l + t}


def render(rows: list) -> str:
    depth_only = bool(rows) and all(r["arm"] in DEPTH for r in rows)                 # T-516: only cap, cap2 and cap3 -> the report of the depth sweep, without the gate, stage-2 and predict_1002/b blocks
    L = ["T-516: ГЛУБИНА ЛЕСТНИЦЫ (потолок колен на 1, 2 и 3 ниже у обеих сторон): ПАРНЫЙ ПРОГОН ПРОТИВ КОНТРОЛЯ ПО ЯЧЕЙКАМ НОГА-ЭПОХА" if depth_only else
         "T-514: ИЗБИРАТЕЛЬНЫЙ РЫЧАГ ПО ГЕЙТУ (тревога T-511 И тяжёлая книга): ПАРНЫЙ ПРОГОН ПРОТИВ КОНТРОЛЯ ПО ЯЧЕЙКАМ НОГА-ЭПОХА",
         "ПРОИСХОЖДЕНИЕ: scripts/t514_lever_tournament.py --report, %s; пол - машина копилки (T-411) на часовых кривых, снятые куски режима H возвращены в книги в свой час; вердикт парный по годовому доходу на пол, ничья в пределах %d%%" % (
             time.strftime("%Y-%m-%d %H:%M"), int(100 * TIE)), ""]
    L.append("%-8s %-5s %-6s | %10s %10s %8s | %9s %9s %8s | %6s %7s  %s" % ("нога", "эпоха", "рука", "доход/год", "пол", "ратио", "d доход", "d пол", "d ратио", "сделок", "срабат.", "вердикт"))
    for r in sorted(rows, key=lambda x: (x["sym"], ERAS.index(x["era"]), ARMS.index(x["arm"]))):
        m, c = r["m"], r["ctl"]
        v = verdict(c["yearly"], m["yearly"])
        dinc = ("%+.0f%%" % (100 * (m["income"] - c["income"]) / c["income"])) if c["income"] > 0 else "%+.0f" % (m["income"] - c["income"])
        dfl = ("%+.0f%%" % (100 * (m["floor"] - c["floor"]) / c["floor"])) if c["floor"] > 0 else "-"
        drt = ("%+.0f%%" % (100 * (m["yearly"] / c["yearly"] - 1))) if c["yearly"] and c["yearly"] > 0 and m["yearly"] is not None else "-"
        L.append("%-8s %-5s %-6s | %10.0f %10.0f %8s | %9s %9s %8s | %6s %7s  %s" % (r["sym"], r["era"], r["arm"], m["income"] / m["years"], m["floor"], "-" if m["yearly"] is None else "%.3f" % m["yearly"], dinc, dfl, drt,
                                                                                    "%d/%d" % (m["trades"], c["trades"]), "-" if m["fires"] is None else str(m["fires"]), v or "нет пола"))
    leaks = [(r["sym"], r["era"], r["arm"], r["m"]["leaks"]) for r in rows if r["m"].get("leaks")]
    L.append("")
    if not depth_only:
        L.append("ПРИЗНАК УТЕЧКИ РЕЖИМА F (независимое чтение ядра: после корзины, закрытой реакцией, следующий цикл стороны на 1 колено живёт меньше 5 с): %s" % (
            "не найден ни в одной ячейке" if not leaks else "НАЙДЕН: " + "; ".join("%s %s %s: %d" % x for x in leaks)))
        L.append("")
    L.append("ИТОГ ПО РУКАМ (парно против контроля; d - медианы; цена - годового дохода за единицу снятого пола в ячейках, где пол упал; масштаб лота - средний годовой доход на пол этих ячеек):")
    L.append("  %-6s %5s %5s %6s %5s | %8s %8s %8s | %8s %8s | %7s" % ("рука", "ячеек", "выигр", "проигр", "ничья", "d доход", "d пол", "d ратио", "цена", "масштаб", "сделок"))
    summ = {}
    for arm in ARMS:
        s = summarize(rows, arm)
        if not s["n"]:
            continue
        summ[arm] = s
        f = lambda v: "-" if v is None else "%+.0f%%" % (100 * v)                                  # noqa: E731
        L.append("  %-6s %5d %5d %6d %5d | %8s %8s %8s | %8s %8s | %7s" % (arm, s["n"], s["win"], s["loss"], s["tie"], f(_med(s["d_inc"])), f(_med(s["d_fl"])), f(_med(s["d_ratio"])),
                                                                         "-" if s["price"] is None else "%.2f" % s["price"], "-" if s["scale_price"] is None else "%.2f" % s["scale_price"],
                                                                         "-" if _med(s["trades"]) is None else "%.0f%%" % (100 * _med(s["trades"]))))
    L.append("")
    L.append("ПО ЭПОХАМ (выигр-проигр-ничья): " + "; ".join("%s: %s" % (arm, ", ".join("%s %d-%d-%d" % (e, *(summarize(rows, arm, (e,))[k] for k in ("win", "loss", "tie"))) for e in ERAS)) for arm in summ))
    L.append("")
    if not depth_only:
        L.append("ГЕЙТ ПРОТИВ СЛУЧАЙНЫХ ОКОН (рука против руки на той же ячейке, ничья в пределах %d%%): gF против rF: %s; gH против rH: %s; gF против bF (книга без гейта): %s" % (
            int(100 * TIE), _fmt(paired(rows, "gF", "rF")), _fmt(paired(rows, "gH", "rH")), _fmt(paired(rows, "gF", "bF"))))
        L.append("ГЕЙТ ПРОТИВ УКОРОЧЕНИЯ ЛЕСТНИЦЫ: gH против cap: %s; gF против cap: %s" % (_fmt(paired(rows, "gH", "cap")), _fmt(paired(rows, "gF", "cap"))))
    if any(a in summ for a in DEPTH_ARMS):
        L.append("ГЛУБИНА ЛЕСТНИЦЫ (T-516), парно на общих ячейках, ничья в пределах %d%%: cap2 против cap: %s; cap3 против cap2: %s; cap3 против cap: %s" % (
            int(100 * TIE), _fmt(paired(rows, "cap2", "cap")), _fmt(paired(rows, "cap3", "cap2")), _fmt(paired(rows, "cap3", "cap"))))
        L.append("ПРЕДПРОВЕРКА РАНГА не нужна: руки глубины - фиксированные сдвиги одного поля конфига на 1, 2 и 3 колена, а не выбор из набора по рангу (selection_audit не применяется).")
    if not depth_only:
        L.append(stage2_line(rows, summ))
        L += judge(rows, summ)
    L += judge_depth(rows, summ)
    return "\n".join(L) + "\n"


def _fmt(p: dict) -> str:
    return "выигр %d, проигр %d, ничья %d из %d" % (p["win"], p["loss"], p["tie"], p["n"])


def _th(literal: int, n: int, up: bool) -> int:
    """A threshold written for the 21 cells of predict_1002 / predict_1002b restated for the n cells an arm really has (the slow pause arms are not run in every Dukascopy cell: a price of the run, named in the report and
    in the task). 'At least' rounds up, 'at most' rounds down; n = 21 returns the literal number."""
    x = literal * n / TOTAL_CELLS
    return int(math.ceil(x - 1e-9)) if up else int(math.floor(x + 1e-9))


def gate_wins(rows: list) -> dict:
    """The cells where a gate arm beat the control: {gF, gH, any (distinct cells)} - the quantity of the stage-2 rule."""
    cells = {"gF": set(), "gH": set()}
    for r in rows:
        if r["arm"] in cells and verdict(r["ctl"]["yearly"], r["m"]["yearly"]) == "win":
            cells[r["arm"]].add((r["sym"], r["era"]))
    return {"gF": len(cells["gF"]), "gH": len(cells["gH"]), "any": len(cells["gF"] | cells["gH"])}


def stage2_line(rows: list, summ: dict) -> str:
    """The stage-2 rule, recorded in T-514 BEFORE the numbers of stage 1: rF, rH, bF are run only if the gate arms (gF, gH) beat the control paired in at least 4 cells of stage 1; otherwise the controls have no subject.
    The widest reading is used (the cells where AT LEAST ONE gate arm won): if even that is below 4, no reading runs stage 2."""
    gw = gate_wins(rows)
    n_f, n_h = summ.get("gF", {}).get("n", 0), summ.get("gH", {}).get("n", 0)
    st = stage2_state(rows, summ)
    return ("ПРАВИЛО СТУПЕНИ 2 (записано до чисел ступени 1): rF, rH, bF считаются только если руки гейта выигрывают парно не менее чем в 4 ячейках. Посчитано: gF %d ячеек, gH %d из 21; выигрыши: gF %d, gH %d, хотя бы одна из них %d (самое широкое чтение) - %s" % (
        n_f, n_h, gw["gF"], gw["gH"], gw["any"],
        ("СТУПЕНЬ 2 СЧИТАТЬ" + ("" if max(gw["gF"], gw["gH"]) >= 4 else " (спорно: по объединению да, по одной руке нет; ошибка в эту сторону дешевле)")) if st == "run" else
        ("не считать: гипотеза не прошла ступень 1 (контроли rF, rH, bF не считались)" if st == "skip" else "ступень 1 не закончена: по посчитанным ячейкам пока не считать, решение после всех 21 ячеек")))


def stage2_state(rows: list, summ: dict) -> str:
    """'run' (the gate arms beat the control in >= 4 cells, widest reading), 'skip' (they did not and every cell of both arms is in) or 'pending' (stage 1 is not finished)."""
    if gate_wins(rows)["any"] >= 4:
        return "run"
    return "skip" if summ.get("gF", {}).get("n", 0) + summ.get("gH", {}).get("n", 0) >= 2 * TOTAL_CELLS else "pending"


def judge(rows: list, summ: dict) -> list:
    """The nine items of predict_1002 and the four of predict_1002b (T-514, written before the first run of the arm they name) against the numbers; a miss is named by its number. Thresholds are restated for the cells an arm has."""
    L = ["", "ПРЕДСКАЗАНИЯ T-514 (predict_1002 и predict_1002b, записаны до прогонов; пороги на 21 ячейке пересчитаны пропорционально числу посчитанных ячеек руки, n=21 даёт буквальные) ПРОТИВ ЧИСЕЛ:"]

    def g(arm, k, d=None):
        return summ.get(arm, {}).get(k, d)
    if "pause" in summ:
        n_p = g("pause", "n")
        lo_p, hi_p = _th(14, n_p, True), _th(4, n_p, False)
        L.append("  (p1) пауза входов: проигрывает не менее чем в 14 и выигрывает не более чем в 4 (ячеек посчитано %d из 21, пороги %d и %d): проигр %d, выигр %d; укорочение лестницы не-ничья не более чем в 13 ячейках и выигрывает в 4-9: не-ничья %d, выигр %d - %s" % (
            n_p, lo_p, hi_p, g("pause", "loss"), g("pause", "win"), g("cap", "win", 0) + g("cap", "loss", 0), g("cap", "win", 0),
            "СБЫЛОСЬ" if g("pause", "loss") >= lo_p and g("pause", "win") <= hi_p and g("cap", "win", 0) + g("cap", "loss", 0) <= 13 and 4 <= g("cap", "win", 0) <= 9 else "НЕ СБЫЛОСЬ"))
    if "gF" in summ:
        fires = summ["gF"]["fires"]
        n_f = g("gF", "n")
        L.append("  (p2) F: выигрывает не более чем в 7 и проигрывает не менее чем в 8; срабатывает хоть раз не менее чем в 17 ячейках, медиана срабатываний 5-40 (ячеек %d из 21, пороги %d, %d, %d): выигр %d, проигр %d, ячеек со срабатыванием %d из %d, медиана %s - %s" % (
            n_f, _th(7, n_f, False), _th(8, n_f, True), _th(17, n_f, True),
            g("gF", "win"), g("gF", "loss"), sum(1 for f in fires if f), len(fires), "-" if not fires else "%.0f" % _med(fires),
            "СБЫЛОСЬ" if g("gF", "win") <= _th(7, n_f, False) and g("gF", "loss") >= _th(8, n_f, True) and sum(1 for f in fires if f) >= _th(17, n_f, True) and fires and 5 <= _med(fires) <= 40 else "НЕ СБЫЛОСЬ"))
    if "gH" in summ and "gF" in summ:
        L.append("  (p3) H выигрывает не меньше ячеек, чем F: %d против %d - %s" % (g("gH", "win"), g("gF", "win"), "СБЫЛОСЬ" if g("gH", "win") >= g("gF", "win") else "НЕ СБЫЛОСЬ"))
    pf, ph = paired(rows, "gF", "rF"), paired(rows, "gH", "rH")
    if pf["n"] or ph["n"]:
        L.append("  (p4) окна гейта лучше случайных не менее чем в 11 ячейках у каждого режима (пороги на посчитанных ячейках %d и %d): F %d, H %d - %s" % (
            _th(11, pf["n"], True), _th(11, ph["n"], True), pf["win"], ph["win"], "СБЫЛОСЬ" if pf["win"] >= _th(11, pf["n"], True) and ph["win"] >= _th(11, ph["n"], True) else "НЕ СБЫЛОСЬ"))
    if "bF" in summ:
        L.append("  (p5) F по книге без гейта проигрывает не менее чем в 14 ячейках (ячеек %d из 21, порог %d): %d - %s" % (
            g("bF", "n"), _th(14, g("bF", "n"), True), g("bF", "loss"), "СБЫЛОСЬ" if g("bF", "loss") >= _th(14, g("bF", "n"), True) else "НЕ СБЫЛОСЬ"))
    if not any(a in summ for a in ("rF", "rH", "bF")):
        L.append("  (p4, p5) не судятся: контроли ступени 2 (rF, rH, bF) не считались - %s" % {"run": "ждут прогона ступени 2 (правило выполнено)", "skip": "гипотеза не прошла ступень 1 (правило записано до чисел)",
                                                                                                "pending": "ступень 1 не закончена"}[stage2_state(rows, summ)])
    if "gH" in summ:
        s = summ["gH"]
        trig = [r for r in rows if r["arm"] == "gH" and r["m"]["fires"]]
        down = [r for r in trig if r["m"]["floor"] < r["ctl"]["floor"]]
        dfl = _med([(r["m"]["floor"] - r["ctl"]["floor"]) / r["ctl"]["floor"] for r in trig if r["ctl"]["floor"] > 0])
        dinc = _med([(r["m"]["income"] - r["ctl"]["income"]) / r["ctl"]["income"] for r in trig if r["ctl"]["income"] > 0])
        ok6 = bool(trig) and len(down) >= 0.75 * len(trig) and dfl is not None and dfl <= -0.10 and dinc is not None and dinc <= -0.03
        L.append("  (p6) в ячейках, где H сработал: пол падает не менее чем в 75%% из них, медианное изменение пола не больше -10%%, дохода не больше -3%%: сработал в %d, пол упал в %d, медиана пола %s, дохода %s - %s" % (
            len(trig), len(down), "-" if dfl is None else "%+.0f%%" % (100 * dfl), "-" if dinc is None else "%+.0f%%" % (100 * dinc), "СБЫЛОСЬ" if ok6 else "НЕ СБЫЛОСЬ"))
        pr = s["price"]
        L.append("  (p7) цена H за единицу снятого пола между 0.08 и 0.30 (масштаб лота %s): %s - %s" % ("-" if s["scale_price"] is None else "%.2f" % s["scale_price"], "-" if pr is None else "%.2f" % pr,
                                                                                                    "СБЫЛОСЬ" if pr is not None and 0.08 <= pr <= 0.30 else "НЕ СБЫЛОСЬ"))
        tr_f = [r["m"]["trades"] / r["ctl"]["trades"] for r in rows if r["arm"] == "gF" and r["ctl"]["trades"]]
        tr_h = [r["m"]["trades"] / r["ctl"]["trades"] for r in rows if r["arm"] == "gH" and r["ctl"]["trades"]]
        nf8, nh8 = sum(1 for x in tr_f if x >= 1.0), sum(1 for x in tr_h if abs(x - 1.0) <= 0.03)
        L.append("  (p8) сделки: F не меньше контроля не менее чем в 15 ячейках (%d из %d, порог %d), H в пределах +-3%% не менее чем в 15 ячейках (%d из %d, порог %d) - %s" % (
            nf8, len(tr_f), _th(15, len(tr_f), True), nh8, len(tr_h), _th(15, len(tr_h), True), "СБЫЛОСЬ" if nf8 >= _th(15, len(tr_f), True) and nh8 >= _th(15, len(tr_h), True) else "НЕ СБЫЛОСЬ"))
        so = summarize(rows, "gH", ("ours",))
        L.append("  (p9) на нашей ленте H выигрывает не менее чем в 2 ячейках: %d - %s" % (so["win"], "СБЫЛОСЬ" if so["win"] >= 2 else "НЕ СБЫЛОСЬ"))
    if "tpause" in summ:
        n_t = g("tpause", "n")
        lo_t, hi_t = _th(12, n_t, True), _th(6, n_t, False)
        L.append("  (t1) tpause проигрывает не менее чем в 12 ячейках и выигрывает не более чем в 6 (ячеек посчитано %d из 21, пороги %d и %d): проигр %d, выигр %d - %s" % (
            n_t, lo_t, hi_t, g("tpause", "loss"), g("tpause", "win"), "СБЫЛОСЬ" if g("tpause", "loss") >= lo_t and g("tpause", "win") <= hi_t else "НЕ СБЫЛОСЬ"))
        both = {(r["sym"], r["era"]) for r in rows if r["arm"] == "tpause"} & {(r["sym"], r["era"]) for r in rows if r["arm"] == "pause"}

        def dfl_of(arm):
            return _med([(r["m"]["floor"] - r["ctl"]["floor"]) / r["ctl"]["floor"] for r in rows if r["arm"] == arm and (r["sym"], r["era"]) in both and r["ctl"]["floor"] > 0])
        ft, fp = dfl_of("tpause"), dfl_of("pause")
        L.append("  (t2) медианное изменение пола у tpause ниже (глубже вниз), чем у pause, на тех же %d ячейках: tpause %s, pause %s - %s" % (
            len(both), "-" if ft is None else "%+.0f%%" % (100 * ft), "-" if fp is None else "%+.0f%%" % (100 * fp), "СБЫЛОСЬ" if ft is not None and fp is not None and ft < fp else "НЕ СБЫЛОСЬ"))
        it = _med(summ["tpause"]["d_inc"])
        L.append("  (t3) медианное изменение дохода у tpause не лучше -5%%: %s - %s" % ("-" if it is None else "%+.0f%%" % (100 * it), "СБЫЛОСЬ" if it is not None and it <= -0.05 else "НЕ СБЫЛОСЬ"))
        sh = lambda arm: (g(arm, "win", 0) / g(arm, "n")) if g(arm, "n") else 0.0                  # noqa: E731
        L.append("  (t4) tpause не лучше cap по числу выигранных ячеек: tpause %d из %d (доля %.0f%%), cap %d из %d (доля %.0f%%; число ячеек у рук разное, доля справочно) - %s" % (
            g("tpause", "win"), n_t, 100 * sh("tpause"), g("cap", "win", 0), g("cap", "n", 0), 100 * sh("cap"), "СБЫЛОСЬ" if g("tpause", "win") <= g("cap", "win", 0) else "НЕ СБЫЛОСЬ"))
    return L


def price_below_scale(rows: list, arm: str) -> tuple:
    """(cells where the floor fell, of them where the arm's price per unit of floor removed is below that cell's own scale): the price is the yearly income given up per unit of floor taken off, the scale is the
    control's yearly income per floor of the same cell - what shrinking the lot would pay for the same floor."""
    fell = below = 0
    for r in rows:
        if r["arm"] != arm:
            continue
        m, c = r["m"], r["ctl"]
        if not (c["floor"] > 0 and m["floor"] < c["floor"] and c["years"]):
            continue
        fell += 1
        price = ((c["income"] - m["income"]) / c["years"]) / (c["floor"] - m["floor"])
        scale = (c["income"] / c["years"]) / c["floor"]
        if price < scale:
            below += 1
    return fell, below


def judge_depth(rows: list, summ: dict) -> list:
    """The three items of predict_1002c (T-516, written before the first run of cap2 and cap3) against the numbers; a miss is named by its number. Empty until the arms have rows."""
    if not any(a in summ for a in DEPTH_ARMS):
        return []

    def g(arm, k, d=None):
        return summ.get(arm, {}).get(k, d)
    L = ["", "ПРЕДСКАЗАНИЯ T-516 (predict_1002c, записаны до прогонов рук cap2 и cap3) ПРОТИВ ЧИСЕЛ:"]
    sh = lambda arm: (g(arm, "win", 0) / g(arm, "n")) if g(arm, "n") else 0.0                  # noqa: E731
    if "cap2" in summ:
        L.append("  (c1) cap2 выигрывает не больше ячеек, чем cap: cap2 %d из %d (доля %.0f%%), cap %d из %d (доля %.0f%%; число ячеек у рук разное, доля справочно) - %s" % (
            g("cap2", "win"), g("cap2", "n"), 100 * sh("cap2"), g("cap", "win", 0), g("cap", "n", 0), 100 * sh("cap"), "СБЫЛОСЬ" if g("cap2", "win") <= g("cap", "win", 0) else "НЕ СБЫЛОСЬ"))
    if "cap3" in summ and "cap2" in summ:
        m2, m3, m1 = _med(g("cap2", "d_ratio", [])), _med(g("cap3", "d_ratio", [])), _med(g("cap", "d_ratio", []))
        f = lambda v: "-" if v is None else "%+.1f%%" % (100 * v)                                   # noqa: E731
        ok = m2 is not None and m3 is not None and m1 is not None and m3 < m2 and m2 < m1 and m3 < m1
        L.append("  (c2) медианное изменение ратио: cap3 %s ниже, чем cap2 %s, и оба ниже cap %s - %s" % (f(m3), f(m2), f(m1), "СБЫЛОСЬ" if ok else "НЕ СБЫЛОСЬ"))
    if "cap2" in summ:
        fell, below = price_below_scale(rows, "cap2")
        L.append("  (c3) цена cap2 за единицу снятого пола меньше масштаба лота той же ячейки не менее чем в половине ячеек, где пол упал: %d из %d - %s" % (
            below, fell, "СБЫЛОСЬ" if fell and 2 * below >= fell else "НЕ СБЫЛОСЬ"))
    return L


# ------------------------------------------------------------------ self-test

def self_test() -> int:
    import numpy as np
    # the patches: the champion's config plus one change
    cfg = {"lots_base_buy": 0.02, "lots_base_sell": 0.01, "max_open_orders_base_buy": 15, "max_open_orders_base_sell": 12, "new_position_pauses": []}
    win = {"gate": [["2020-01-01 00:00", "2020-01-02 00:00"]], "rand": [["2020-03-01 00:00", "2020-03-02 00:00"]], "book": [["2020-01-01 00:00", "2021-01-01 00:00"]]}
    assert patch_for("noop", dict(cfg, max_spread=50), win) == {"max_spread": 50}
    assert patch_for("cap", cfg, win) == {"max_open_orders_base_buy": 14, "max_open_orders_base_sell": 11}
    assert patch_for("cap", dict(cfg, mult_stop_base_buy=15, mult_stop_base_sell=5), win) == {"max_open_orders_base_buy": 14, "mult_stop_base_buy": 14, "max_open_orders_base_sell": 11}      # mult_stop above the new cap goes down with it
    # the depth arms (T-516): two and three knees lower, mult_stop clamped to the new cap, and the binding test moves with the depth (a cycle is cut iff it went deeper than the lowered cap)
    assert patch_for("cap2", cfg, win) == {"max_open_orders_base_buy": 13, "max_open_orders_base_sell": 10}
    assert patch_for("cap3", dict(cfg, mult_stop_base_buy=14), win) == {"max_open_orders_base_buy": 12, "mult_stop_base_buy": 12, "max_open_orders_base_sell": 9}
    assert reaches(15, 15, 1) and not reaches(14, 15, 1) and reaches(14, 15, 2) and not reaches(13, 15, 2) and reaches(13, 15, 3) and not reaches(12, 15, 3) and not reaches(5, 0, 1) and not reaches(None, 15, 1)
    assert patch_for("pause", cfg, win) == {"new_position_pauses": win["gate"]}
    assert patch_for("noopI", dict(cfg, max_spread=50), win) == {"max_spread": 50} and INTERLEAVED_ARMS == ("age365", "age730", "age1460", "noopI") and "noopI" in MINI_ARMS and "noopI" not in ARMS
    assert patch_for("age365", cfg, win) == {"close_basket_at_age_hours_base_buy": 8760.0, "close_basket_at_age_hours_base_sell": 8760.0}, "T-594: one year in hours on both sides"
    assert patch_for("age730", cfg, win)["close_basket_at_age_hours_base_sell"] == 17520.0 and patch_for("age1460", cfg, win)["close_basket_at_age_hours_base_buy"] == 35040.0 and AGE_ARMS == ("age365", "age730", "age1460") and all(a in ARMS for a in AGE_ARMS)
    gcfg = {"take_proffit_base_pips_buy": 20, "take_proffit_base_pips_sell": 6, "grid_step_base_pips_buy": 10, "grid_step_base_pips_sell": 3}
    assert patch_for("tp70", gcfg, win) == {"take_proffit_base_pips_buy": 14, "take_proffit_base_pips_sell": 5}, "T-595: take x0.7 rounded, never below 5 pips (6 x 0.7 = 4.2 -> 5)"
    assert patch_for("st130", gcfg, win) == {"grid_step_base_pips_buy": 13, "grid_step_base_pips_sell": 4}, "T-595: step x1.3 rounded (3 x 1.3 = 3.9 -> 4)"
    assert patch_for("tp70", {"take_proffit_base_pips_buy": 20}, win) == {"take_proffit_base_pips_buy": 14} and patch_for("st130", {"grid_step_base_pips_sell": 50, "grid_step_base_pips_buy": 0}, win) == {"grid_step_base_pips_sell": 65}, "a side without the field is left alone"
    assert GEOM_ARMS == ("tp70", "st130") and all(a in ARMS and a not in INTERLEAVED_ARMS for a in GEOM_ARMS)
    # T-434: the lot-ladder shape arms - cap raised, chain pushed later, the tail; a buy side with a live tier 2, a sell side with a dead tier 2 and a stop at the start, and an uncapped side
    lcfg = {"max_open_orders_base_buy": 15, "max_open_orders_base_sell": 15, "mult_start_base_buy": 4, "mult_start_base_sell": 5, "mult_stop_base_buy": 10, "mult_stop_base_sell": 5,
            "multi_lots_level2_start_base_buy": 6, "multi_lots_level2_start_base_sell": 14, "max_lot_base_buy": 9.19, "max_lot_base_sell": 13.82}
    assert LOT_ARMS == ("lc2", "lc4", "ls2", "lt7") and all(a in ARMS and a in MINI_ARMS and a not in INTERLEAVED_ARMS for a in LOT_ARMS)
    assert patch_for("lc2", lcfg, win) == {"max_lot_base_buy": 18.38, "max_lot_base_sell": 27.64}, "T-434: the cap x2"
    assert patch_for("lc4", lcfg, win) == {"max_lot_base_buy": 36.76, "max_lot_base_sell": 50.0}, "T-434: the cap x4, inside the clamp of 50"
    assert patch_for("ls2", lcfg, win) == {"mult_start_base_buy": 6, "multi_lots_level2_start_base_buy": 8, "mult_stop_base_buy": 12, "mult_start_base_sell": 7, "multi_lots_level2_start_base_sell": 0, "mult_stop_base_sell": 7}, "T-434: the chain two knees later"
    assert patch_for("lt7", lcfg, win) == {"mult_start_base_buy": 7, "multi_lots_level2_start_base_buy": 9, "mult_stop_base_buy": 13, "max_lot_base_buy": 36.76, "mult_start_base_sell": 7, "multi_lots_level2_start_base_sell": 0, "mult_stop_base_sell": 7,
                                           "max_lot_base_sell": 50.0}, "T-434: the tail, compounding from knee 7 and the cap x4"
    flat = dict(lcfg, mult_stop_base_sell=3)                                          # a stop BELOW the start is a flat ladder by construction: the shift leaves the stop alone
    assert "mult_stop_base_sell" not in patch_for("ls2", flat, win) and patch_for("ls2", flat, win)["mult_start_base_sell"] == 7, "T-434: a flat ladder stays flat"
    assert patch_for("lc2", dict(lcfg, max_lot_base_sell=0), win) == {"max_lot_base_buy": 18.38}, "T-434: an uncapped side has no cap to raise"
    try:
        patch_for("lc2", dict(lcfg, max_lot_base_buy=50.0, max_lot_base_sell=50.0), win)
        raise AssertionError("a cap already at the clamp changes nothing: the arm must refuse")
    except SystemExit:
        pass
    assert patch_for("ls2", dict(lcfg, mult_start_base_buy=14, multi_lots_level2_start_base_buy=0, mult_stop_base_buy=0), win)["mult_start_base_buy"] == 15, "T-434: the start never goes beyond max_open_orders"
    try:
        patch_for("ls2", dict(lcfg, mult_start_base_buy=1, mult_start_base_sell=0), win)
        raise AssertionError("a start of 0 or 1 is no compounding start: the chain is left alone and the arm must refuse")
    except SystemExit:
        pass
    assert patch_for("lt7", dict(lcfg, mult_start_base_buy=9, mult_start_base_sell=9), win) == {"max_lot_base_buy": 36.76, "max_lot_base_sell": 50.0}, "T-434: the tail never moves a start earlier"
    assert patch_for("dec365", cfg, win) == {"take_profit_decay_after_hours_base_buy": 8760.0, "take_profit_decay_after_hours_base_sell": 8760.0, "take_profit_decay_frac_base_buy": 1.0, "take_profit_decay_frac_base_sell": 1.0}, "T-594: decay from one year, to breakeven"
    assert patch_for("dec730", cfg, win)["take_profit_decay_after_hours_base_buy"] == 17520.0 and DECAY_ARMS == ("dec365", "dec730") and all(a in ARMS and a not in INTERLEAVED_ARMS for a in DECAY_ARMS)
    assert patch_for("tpause", cfg, win) == {"trade_pauses": win["gate"]}
    p = patch_for("gF", cfg, win)
    assert p["riskoff_windows"] == win["gate"] and abs(p["riskoff_book_lots_base_buy"] - 0.64) < 1e-9 and p["riskoff_keep_lots_base_sell"] == 0.0
    p = patch_for("gH", cfg, win)
    assert abs(p["riskoff_keep_lots_base_buy"] - 0.32) < 1e-9 and p["riskoff_windows"] == win["gate"]
    assert patch_for("rH", cfg, win)["riskoff_windows"] == win["rand"] and patch_for("bF", cfg, win)["riskoff_windows"] == win["book"]
    assert unit_lots(cfg) == 0.01 and unit_lots({"lots_base_buy": 0.0, "lots_base_sell": 0.03}) == 0.03 and unit_lots({}) == 0.0
    iv0 = [[10 * 86400, 12 * 86400], [30 * 86400, 31 * 86400], [50 * 86400, 55 * 86400]]
    pl = place_random(iv0, 0, 200 * 86400, random.Random(3))
    assert sorted(w[1] - w[0] for w in pl) == sorted(w[1] - w[0] for w in iv0) and len(pl) == 3, pl                  # the same number and the same lengths
    assert all(0 <= w[0] and w[1] <= 200 * 86400 for w in pl) and all(pl[i][1] <= pl[i + 1][0] for i in range(len(pl) - 1)), pl      # inside the era, no overlap
    assert pl == place_random(iv0, 0, 200 * 86400, random.Random(3)) and pl != iv0                                      # reproducible from the seed
    assert place_random([[0, 90 * 86400]], 0, 50 * 86400, random.Random(1)) == []                                      # a window longer than the era is not placed
    assert iso(1274313600) == "2010-05-20 00:00" and to_windows([[1274313600, 1274400000]]) == [["2010-05-20 00:00", "2010-05-21 00:00"]]
    # the verdict: a tie inside 2% of the control's ratio, a floor of 0 is not a measurement
    assert verdict(1.0, 1.05) == "win" and verdict(1.0, 0.95) == "loss" and verdict(1.0, 1.015) == "tie" and verdict(None, 1.0) is None and verdict(1.0, None) is None
    # a drain event returns the chunk to the books at its own time and takes it out of the cycle that holds it
    ep = (np.arange(0, 6) * 3600 + 1274313600).tolist()
    side = {"hour_epoch": ep, "floating_min": [0.0] * 6, "floating_close": [0.0, -50.0, -50.0, -20.0, 0.0, 0.0], "margin_close": [0.0, 10.0, 10.0, 10.0, 0.0, 0.0]}
    zero = {"hour_epoch": ep, "floating_min": [0.0] * 6, "floating_close": [0.0] * 6, "margin_close": [0.0] * 6}
    t0 = dt.datetime.utcfromtimestamp(ep[1] + 600).strftime("%Y-%m-%dT%H:%M:%S")
    tc = dt.datetime.utcfromtimestamp(ep[4] + 600).strftime("%Y-%m-%dT%H:%M:%S")
    to = dt.datetime.utcfromtimestamp(ep[1]).strftime("%Y-%m-%dT%H:%M:%S")
    doc = {"sides": {"long": side, "short": zero}, "cycles_raw": [{"direction": 1, "levels": 5, "open_time": to, "close_time": tc, "profit": 4.0, "closed": True}],
           "riskoff_stats": {"events": [[t0, "buy", "drain", 0.5, 0.3, -30.0]]}}
    plain = dict(doc)
    plain.pop("riskoff_stats")
    a, b = ep[0], ep[5] + 3600
    leg_plain = adjusted_leg(plain, a, b)
    leg_adj = adjusted_leg(doc, a, b)
    assert [round(p, 6) for _t, p in leg_plain["cycles"]] == [4.0]
    assert sorted(round(p, 6) for _t, p in leg_adj["cycles"]) == [-30.0, 34.0] and abs(sum(p for _t, p in leg_adj["cycles"]) - 4.0) < 1e-9, leg_adj["cycles"]   # same total, the loss earlier
    assert leg_adj["cycles"][0][0] < leg_adj["cycles"][1][0] and leg_adj["cycles"][0][1] == -30.0
    # the leak signature: after a riskoff-closed basket the next cycle of the same side is a 1-level cycle that lives 2 s -> one leak; a normal next cycle -> none; a cycle of the other side does not count
    base = {"direction": 1, "levels": 4, "open_time": "2020-01-01T00:00:00.000000000", "close_time": "2020-01-01T10:00:00.000000000", "profit": -50.0, "closed": True, "close_reason": "riskoff"}
    bad = {"direction": 1, "levels": 1, "open_time": "2020-01-01T10:00:01.000000000", "close_time": "2020-01-01T10:00:03.000000000", "profit": -0.1, "closed": True, "close_reason": "tp"}
    good = dict(bad, close_time="2020-01-01T15:00:00.000000000")
    other = dict(bad, direction=-1)
    assert leak_count({"cycles_raw": [base, bad]}) == 1 and leak_count({"cycles_raw": [base, good]}) == 0 and leak_count({"cycles_raw": [base, other]}) == 0 and leak_count({"cycles_raw": [bad]}) == 0
    # the summary and the paired count
    rows = [{"sym": "S", "era": "early", "arm": "gF", "m": {"income": 80.0, "floor": 50.0, "yearly": 1.6, "trades": 12, "years": 1.0, "fires": 3}, "ctl": {"income": 100.0, "floor": 100.0, "yearly": 1.0, "trades": 10, "years": 1.0, "fires": None}},
            {"sym": "S", "era": "early", "arm": "rF", "m": {"income": 90.0, "floor": 100.0, "yearly": 0.9, "trades": 10, "years": 1.0, "fires": 3}, "ctl": {"income": 100.0, "floor": 100.0, "yearly": 1.0, "trades": 10, "years": 1.0, "fires": None}}]
    s = summarize(rows, "gF")
    assert s["win"] == 1 and s["n"] == 1 and abs(s["price"] - 0.4) < 1e-9 and abs(s["scale_price"] - 1.0) < 1e-9, s     # 20 of income given up for 50 of floor saved
    assert paired(rows, "gF", "rF") == {"win": 1, "loss": 0, "tie": 0, "n": 1}
    txt = render(rows)
    assert "ПРЕДСКАЗАНИЯ T-514" in txt and "gF" in txt
    # thresholds restated for the cells an arm has: 21 gives the literal number back, 8 cells scale proportionally (at-least rounds up, at-most rounds down)
    assert _th(14, 21, True) == 14 and _th(4, 21, False) == 4 and _th(14, 8, True) == 6 and _th(4, 8, False) == 1 and _th(17, 14, True) == 12 and _th(15, 14, True) == 10 and _th(7, 14, False) == 4 and _th(8, 14, True) == 6
    # the stage-2 rule: the cells where a gate arm won, the union of both arms (the widest reading)
    def mk(arm, sym, era, yearly):
        return {"sym": sym, "era": era, "arm": arm, "m": {"income": 10.0, "floor": 10.0, "yearly": yearly, "trades": 10, "years": 1.0, "fires": 3}, "ctl": {"income": 10.0, "floor": 10.0, "yearly": 1.0, "trades": 10, "years": 1.0, "fires": None}}
    gw = gate_wins([mk("gF", "A", "early", 1.5), mk("gF", "A", "mid", 0.5), mk("gH", "A", "early", 1.5), mk("gH", "B", "early", 1.5), mk("gH", "A", "mid", 1.0)])
    assert gw == {"gF": 1, "gH": 2, "any": 2}, gw                                      # A early is counted once for the union
    no2 = stage2_line([mk("gF", "A", "early", 0.5)], {"gF": {"n": 21}, "gH": {"n": 21}})
    assert "не считать: гипотеза не прошла" in no2, no2
    pend2 = stage2_line([mk("gF", "A", "early", 0.5)], {"gF": {"n": 4}, "gH": {"n": 4}})
    assert "ступень 1 не закончена" in pend2 and "не считать: гипотеза" not in pend2, pend2        # no verdict on stage 2 before every cell of both gate arms is in
    yes2 = stage2_line([mk(a, s, "early", 1.5) for a in ("gF", "gH") for s in "ABCD"], {"gF": {"n": 21}, "gH": {"n": 21}})
    assert "СТУПЕНЬ 2 СЧИТАТЬ" in yes2 and "спорно" not in yes2, yes2
    # the tpause items t1-t4 and the pause item p1 are judged on the cells the arms have
    rows2 = [mk("cap", "S", "ours", 1.5), mk("pause", "S", "ours", 0.5), mk("tpause", "S", "ours", 0.5)]
    for r in rows2:
        r["m"]["floor"] = 5.0 if r["arm"] == "tpause" else 9.0
    txt2 = render(rows2)
    assert "(t1)" in txt2 and "(t2)" in txt2 and "(t3)" in txt2 and "(t4)" in txt2 and "ПРАВИЛО СТУПЕНИ 2" in txt2 and "пороги" in txt2, txt2
    assert "tpause -50%, pause -10% - СБЫЛОСЬ" in txt2, txt2                           # the floor of tpause fell deeper than the floor of pause on the same cell
    # the depth items c1-c3 and the paired depth line: one synthetic cell where cap, cap2 and cap3 all took 2 of floor for 1 of income (price 0.5 against the scale 1.0)
    rows3 = [mk("cap", "S", "early", 1.2), mk("cap2", "S", "early", 1.3), mk("cap3", "S", "early", 1.1)]
    for r in rows3:
        r["m"]["floor"], r["m"]["income"] = 8.0, 9.0
    txt3 = render(rows3)
    assert "(c1)" in txt3 and "(c2)" in txt3 and "(c3)" in txt3 and "ГЛУБИНА ЛЕСТНИЦЫ" in txt3 and "ПРЕДПРОВЕРКА РАНГА не нужна" in txt3, txt3
    assert txt3.startswith("T-516:") and "ПРАВИЛО СТУПЕНИ 2" not in txt3 and "ПРИЗНАК УТЕЧКИ" not in txt3 and "(p1)" not in txt3, txt3        # the depth-only report has its own title and none of the gate blocks
    assert price_below_scale(rows3, "cap2") == (1, 1) and price_below_scale(rows3, "gF") == (0, 0) and judge_depth([], {}) == []
    print("t514_lever_tournament self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--windows", metavar="SYM")
    ap.add_argument("--run", metavar="SYM")
    ap.add_argument("--one", nargs=3, metavar=("SYM", "ERA", "ARM"))
    ap.add_argument("--farm", metavar="SYM")
    ap.add_argument("--report", metavar="SYM1,SYM2")
    ap.add_argument("--arms", default=",".join(FREE_ARMS))
    ap.add_argument("--eras", default="early,mid")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--write", metavar="PATH")
    ap.add_argument("--only", metavar="ARMS", help="report: keep only these arms (comma-separated); cap,cap2,cap3 gives the depth-only report of T-516")
    a = ap.parse_args(argv)
    arms = [x for x in a.arms.split(",") if x]
    for x in arms:
        if x not in MINI_ARMS:                                              # noop is allowed everywhere an arm is named: the farm run of the champion under the merged engine (the interleaved-driver OFF check)
            raise SystemExit("неизвестная рука %s (есть %s)" % (x, ", ".join(MINI_ARMS)))
    if a.self_test:
        return self_test()
    if a.windows:
        os.makedirs(STORE, exist_ok=True)
        out = {era: windows_for(a.windows, era) for era in ERAS}
        with io.open(os.path.join(STORE, "windows_%s.json" % a.windows), "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False)
        for era, w in out.items():
            print("%s %-5s: гейт %d окон, %d дней (%.1f%% дней с определённым голосом), случайных окон %d" % (a.windows, era, len(w["gate"]), w["gate_days"], 100 * w["share"], len(w["rand"])))
        return 0
    if a.one:
        if a.one[2] not in MINI_ARMS:
            raise SystemExit("неизвестная рука %s" % a.one[2])
        run_one(*a.one)
        return 0
    if a.run:
        return run_pair(a.run, [e for e in a.eras.split(",") if e], arms, a.workers)
    if a.farm:
        return farm_ours(a.farm, arms)
    if a.report:
        rows_all = collect([s for s in a.report.split(",") if s])
        keep = [x for x in (a.only or "").split(",") if x]
        for x in keep:
            if x not in ARMS:
                raise SystemExit("неизвестная рука %s в --only (есть %s)" % (x, ", ".join(ARMS)))
        txt = render([r for r in rows_all if r["arm"] in keep] if keep else rows_all)
        if a.write:
            with io.open(a.write, "w", encoding="utf-8") as f:
                f.write(txt)
        print(txt)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
