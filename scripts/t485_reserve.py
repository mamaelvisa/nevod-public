# -*- coding: utf-8 -*-
"""T-485: THE EVERYDAY DEPOSIT, THE CRISIS STASH AND WHERE THE BOUNDARY BETWEEN THEM CAN SIT.

The operator's question (28.09 22:31): can a basket run on an everyday deposit sized for a normal market, with a
crisis stash kept aside and a rule for when the stash goes in? And (22:52): count ALL the variants of the "normal
market" boundary and find the frames where the deposit and the stash can or cannot be saved on; USDJPY and GBPCHF
are studied as "shit happens" outsiders and published APART from the anchor legs.

WHAT IS MEASURED. The need of a leg (or of the basket on one account) over a 12-month window is the piggy capital
of that window: t354.piggy_capital, a bisection on the money machine t268.withdrawal_machine in mode tp - no second
copy of the rule here. Windows roll by one month over a CONTINUOUS run's hourly curves (t354.cut): the account at
the window's start carries whatever the running grid holds at that moment. That is the need of a basket which is
already trading; the yearly clean starts of T-470 answer the other question (a fresh account) and stay beside it.

THE BOUNDARY VARIANTS (D is the everyday deposit; the stash is S = worst - D on the SAME object):
  * q50 / q75 / q90 - a quantile of the window needs;
  * rpN - a return period: the least D whose exceedances (runs of consecutive windows above D count as ONE event)
    happen at most once per N years of the window;
  * без кризисов - the worst need among windows whose BINDING hour lies outside the named market crises;
  * the economic optimum and the structural bound need the pour/cut rules of item 2 (the T-366 re-run) and are
    named in the report as not computed, never left out silently.
THE FRAMES: for every D - the stash, events per year, the largest pour, the share of windows above D; for each leg
alone and for the JOINT basket, and the joint stash against the sum of the legs' stashes (what one account saves).
Both halves of the window are printed beside the whole: an everyday deposit that differs twice between the halves
is not an everyday deposit.

    python -X utf8 scripts/t485_reserve.py --self-test
    python -X utf8 scripts/t485_reserve.py                # the plank curves 2022-06..2026-07, robo and alfa
"""
# table:ok - capital frames of one money rule over windows, no arms and no income verdict
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import io
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

#: the mother basket as it trades (T-450/T-474); USDJPY is the outsider by the operator's word (28.09 22:52)
BOOKS = {"robo": {"anchors": ("NZDCHF", "EURCAD", "GBPCAD", "NZDUSD"), "outsiders": ("USDJPY",)},
         "alfa": {"anchors": ("GBPCAD", "NZDUSD", "EURCAD"), "outsiders": ("USDJPY",)}}
WINDOW_MONTHS = 12
STEP_MONTHS = 1
QUANTILES = (0.50, 0.75, 0.90)
RETURN_YEARS = (2, 3, 4)
BIND_SHARE = 0.999                  # the capital just below the need dies at the binding hour (T-470 gauntlet)
SPLIT = "2024-06-22"                # the T-340 split of the plank window: both halves carry ~2 years
#: named market crises inside the plank window: a window whose need BINDS inside one of them is a crisis window
CRISES_2226 = {
    "2022-09 британский мини-бюджет": ("2022-09-22", "2022-10-15"),
    "2022-10 интервенция BoJ": ("2022-10-20", "2022-10-25"),
    "2023-03 SVB и Credit Suisse": ("2023-03-09", "2023-03-24"),
    "2024-08 разворот иенового кэрри": ("2024-07-31", "2024-08-16"),
    "2025-04 тарифный шок": ("2025-04-02", "2025-04-18"),
}
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T485_reserve.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T485_reserve.json")

# ---- the long history (Dukascopy, 2008-2022): continuous runs, one per merged tape window
HIST_DIR = os.path.join(ROOT, "logs", "t485_hist")
HIST_DEPOSIT = 1.0e7                # no stop-out anywhere: the curve runs whole. At the 90 000 of T-470 GBPCHF 2008
                                    # stopped out and its 130 506 is a floor of the need, not the need
#: anchors as the mother basket trades them; the outsiders studied APART (operator 28.09 22:52); the live
#: basket carries USDJPY, so the basket-with-outsider line is anchors + USDJPY and GBPCHF stands alone
HIST_BOOKS = {"история": {"anchors": ("NZDUSD", "EURCAD", "GBPCAD", "NZDCHF"), "outsiders": ("USDJPY", "GBPCHF"),
                          "basket_outsiders": ("USDJPY",)}}
HIST_SPLIT = "2015-01-01"           # two halves of seven years each
#: named crises of the history (T-470's list plus the 2010 flash crash); a window binding inside one is a crisis window
CRISES_HIST = {
    "2008 Lehman": ("2008-09-15", "2009-01-15"),
    "2010 флэш-крэш": ("2010-05-06", "2010-06-30"),
    "2011 август-октябрь": ("2011-08-01", "2011-12-01"),
    "2015 отмена потолка SNB": ("2015-01-15", "2015-05-15"),
    "2015 август": ("2015-08-15", "2015-12-15"),
    "2016 брексит": ("2016-06-20", "2016-10-20"),
    "2020 ковид": ("2020-02-20", "2020-06-20"),
}
OUT_HIST_TXT = os.path.join(ROOT, "docs", "reports", "T485_reserve_history.txt")
OUT_STASH_TXT = os.path.join(ROOT, "docs", "reports", "T485_stash.txt")
OUT_STASH_JSON = os.path.join(ROOT, "docs", "reports", "T485_stash.json")
OUT_STASH_HIST_TXT = os.path.join(ROOT, "docs", "reports", "T485_stash_history.txt")
OUT_CAPS_TXT = os.path.join(ROOT, "docs", "reports", "T485_stash_caps.txt")
OUT_STASH_HIST_JSON = os.path.join(ROOT, "docs", "reports", "T485_stash_history.json")
OUT_HIST_JSON = os.path.join(ROOT, "docs", "reports", "T485_reserve_history.json")


def _ep(s: str) -> int:
    return int(dt.datetime.strptime(s[:10], "%Y-%m-%d").replace(tzinfo=dt.timezone.utc).timestamp())


def _d(e) -> str:
    return dt.datetime.fromtimestamp(int(e), dt.timezone.utc).strftime("%Y-%m-%d") if e else "-"


def add_months(epoch: int, k: int) -> int:
    t = dt.datetime.fromtimestamp(int(epoch), dt.timezone.utc)
    m = t.month - 1 + k
    return int(t.replace(year=t.year + m // 12, month=m % 12 + 1, day=1, hour=0, minute=0, second=0).timestamp())


def segments(legs: dict) -> dict:
    """{symbol: leg} -> {symbol: [segment]}: one continuous run is one segment {from, to, leg}. The history
    has several runs per symbol (one per merged tape window), the plank one."""
    return {s: [{"from": v["hours"][0][0], "to": v["hours"][-1][0], "leg": v}] for s, v in legs.items() if v["hours"]}


def span(segs: dict, syms=None) -> tuple:
    """(first, last) hour that EVERY symbol of the object covers with some segment."""
    syms = [s for s in (syms or segs) if s in segs]
    if not syms:
        return (None, None)
    return (max(min(g["from"] for g in segs[s]) for s in syms), min(max(g["to"] for g in segs[s]) for s in syms))


def pick(segs: dict, syms, a: int, b: int):
    """{symbol: leg} for the window [a, b): per symbol the segment that holds the whole window, the one that
    started earliest (the grid has run longest - a window must not begin at a run's fresh start when an older
    run covers it); None when a symbol has no such segment (the window is skipped for this object)."""
    out = {}
    for s in syms:
        ok = [g for g in segs.get(s, []) if g["from"] <= a and g["to"] >= b]
        if not ok:
            return None
        out[s] = min(ok, key=lambda g: g["from"])["leg"]
    return out


def windows(t0: int, t1: int, months: int = WINDOW_MONTHS, step: int = STEP_MONTHS) -> list:
    """[(a, b)] - 12-month windows starting on month firsts inside [t0, t1]."""
    a = add_months(t0, 1) if dt.datetime.fromtimestamp(t0, dt.timezone.utc).day != 1 else t0
    out = []
    while add_months(a, months) <= t1:
        out.append((a, add_months(a, months)))
        a = add_months(a, step)
    return out


#: the broker's stop-out level for the run in progress (T-488, 29.09): None = the machine's default 50. Set by
#: t485_accounts around one account's calculation (Alfa is 81%) and ALWAYS reset in a finally - a module global that
#: outlived its account would silently restate the next one.
STOP_OUT = None


def _stop_out() -> float:
    import t268_mutual_aid as M
    return float(STOP_OUT) if STOP_OUT is not None else M.STOP_OUT_PCT       # 0 is a value (a broker without a stop-out)


def _machine(legs: dict):
    import t268_mutual_aid as M
    return lambda _ignored, c: M.withdrawal_machine(legs, capital=c, mode="tp", stop_out_pct=_stop_out())


@contextlib.contextmanager
def stop_out_level(pct):
    """The ONE setter of STOP_OUT (cloud review of the fixes, 29.09, 6.4: t485_accounts used to set the global directly,
    beside broker()): the level holds for the block and the previous one is ALWAYS restored, also when the body raises."""
    global STOP_OUT
    prev = STOP_OUT
    STOP_OUT = pct
    try:
        yield
    finally:
        STOP_OUT = prev


@contextlib.contextmanager
def broker(book: str):
    """T-488 (29.09): run the money machine at the BOOK's own stop-out level and hedge rule, read from the terminals'
    baseline (t268.broker_terms refuses without one - never a silent 50 / additive margin). The level is a module
    global for the duration of the block and is ALWAYS reset, also when the body raises."""
    import t268_mutual_aid as M
    terms = M.broker_terms(book)
    with stop_out_level(terms["stop_out"]):
        yield terms


#: the history report's margin note (6.2): what is and is not applied of the broker's terms
HIST_MARGIN_NOTE = ("; маржа СУММА СТОРОН: прогоны истории не хранят маржу по сторонам, правило хеджа не применено "
                    "(у Робо на планке 0.06%, T-488.1) - ДОЛГ T-488 п.3")


def terms_text(terms: dict) -> str:
    return "стоп-аут %.0f%%, margin_hedged/контракт %.2f (T-488)" % (terms["stop_out"], terms["x_over_c"])


def need_of(legs: dict, a: int, b: int) -> dict:
    """The piggy capital of [a, b) for the legs on ONE account, and the hour it binds."""
    import t354_short_ladder as S
    sl = {s: S.cut(v, a, b) for s, v in legs.items()}
    sl = {s: v for s, v in sl.items() if v["hours"]}
    if not sl:
        return {"need": 0.0, "bind_at": None}
    mach = _machine(sl)
    need = S.piggy_capital(next(iter(sl.values())), machine=mach)
    wm = mach(None, need * BIND_SHARE)
    # CEIL, never round (cloud review 29.09, reproduced on the real Robo curves): the bisection returns the ALIVE side,
    # up to half a dollar above the true threshold, and rounding it to the nearest dollar landed BELOW the threshold in
    # 22 of 38 windows (the worst: 11029.297 -> 11029, which dies). The "16 of 38 accounts die at the worst window's
    # deposit" of T-485.6 was that rounding, not the market: at 11030 none die (T-485.7).
    return {"need": need if math.isinf(need) else float(math.ceil(need)), "bind_at": wm.get("dead_at")}


def min_leg(hourly_curves: dict, cycles: list, x_over_c=None) -> dict:
    """The leg with the floating at the hour's MINIMUM (both sides' minimums summed) instead of its close - the
    pessimistic bound: the two sides' worst moments inside one hour need not coincide. The machine judges hour
    closes; the truth lies between the two (28.09: the operator asked how adequate curves computed at a huge
    engine deposit are, and the hour close is the one optimism the deposit does not explain)."""
    import t354_short_ladder as S
    hc = dict(hourly_curves)
    for side in ("long", "short"):
        sd = dict(hc.get(side) or {})
        if sd.get("floating_min"):
            sd["floating_close"] = sd["floating_min"]
        hc[side] = sd
    leg = S.leg_of({"payload": {"hourly_curves": hc, "cycles": cycles}})
    if x_over_c is not None:            # the close legs are joined by the book's hedge rule; the minimum legs must be too
        import closed_hours as CH                  # T-525: the margin of a closed hour is the last live margin (the standing basket holds it), not 0.0
        import t268_mutual_aid as M
        ml, ms = CH.margins_of(hc, len(leg["hours"]))
        leg["hours"] = [(e, fl, M.joint_margin(ml[i], ms[i], x_over_c)) for i, (e, fl, _mg) in enumerate(leg["hours"])]
    return leg


def plank_min_legs(profile: str, symbols, x_over_c=None) -> dict:
    """{symbol: leg by the hour's minimum} from the plank cards of the profile (t268.PROFILES)."""
    import glob
    import t268_mutual_aid as M
    from python_bridge.catalog import cardfile
    mask = os.path.join(ROOT, M.PROFILES[profile][1])
    out = {}
    for sym in symbols:
        hits = glob.glob(mask.replace("_*__p*", "_%s__p*" % sym, 1) + "*")
        if not hits:
            continue
        pl = cardfile.read_json(hits[0]).get("payload") or {}
        if pl.get("hourly_curves"):
            out[sym] = min_leg(pl["hourly_curves"], pl.get("cycles") or [], x_over_c)
    return out


def hour_bracket(legs_close: dict, legs_min: dict, objects: dict) -> dict:
    """{object: (need by close, need by minimum)} over the whole common window - how much the hour close hides."""
    out = {}
    for name, syms in objects.items():
        if not syms or any(s not in legs_close or s not in legs_min for s in syms):
            continue
        t0 = max(legs_close[s]["hours"][0][0] for s in syms)
        t1 = min(legs_close[s]["hours"][-1][0] for s in syms)
        a = need_of({s: legs_close[s] for s in syms}, t0, t1 + 1)["need"]
        b = need_of({s: legs_min[s] for s in syms}, t0, t1 + 1)["need"]
        out[name] = (a, b)
    return out


def quantile(values, p):
    import t450_best_basket as B
    return B.quantile(values, p)


EVENT_GAP_DAYS = 30                 # two deaths closer than this are ONE market event seen from two windows


class Need(object):
    """One object (a leg or the joint basket on one account): its window rows, and - lazily, cached by
    (window start, level) - the hour an account holding `level` dies in every window that needs more."""

    def __init__(self, segs: dict, syms, rows: list, cache: dict = None):
        self.segs, self.syms, self.rows = segs, list(syms), rows
        self.cache = {} if cache is None else cache

    def deaths(self, level: float) -> list:
        import t354_short_ladder as S
        out = []
        for r in self.rows:
            if r["need"] <= level:
                continue
            key = (r["a"], level)
            if key not in self.cache:
                sl = {s: S.cut(v, r["a"], r["b"]) for s, v in pick(self.segs, self.syms, r["a"], r["b"]).items()}
                sl = {s: v for s, v in sl.items() if v["hours"]}
                self.cache[key] = _machine(sl)(None, level).get("dead_at")
            if self.cache[key]:
                out.append((self.cache[key], r))
        return sorted(out, key=lambda x: x[0])

    def years(self) -> float:
        return (self.rows[-1]["b"] - self.rows[0]["a"]) / (365.25 * 86400) if self.rows else 0.0


def events(obj: Need, level: float) -> list:
    """The market events an account holding `level` would have needed a pour in: its death hours over all
    windows, clustered - deaths within EVENT_GAP_DAYS of each other are one event seen from several windows.
    [{first, last, peak, windows}] - peak is the largest need among the windows that died in it."""
    out, cur = [], None
    for e, r in obj.deaths(level):
        if cur is not None and e - cur["last"] <= EVENT_GAP_DAYS * 86400:
            cur["last"] = e
            cur["peak"] = max(cur["peak"], r["need"])
            cur["windows"] += 1
        else:
            cur = {"first": e, "last": e, "peak": r["need"], "windows": 1}
            out.append(cur)
    return out


def return_level(obj: Need, n_years: float) -> float:
    """The least level whose events happen at most once per n_years over the object's calendar span."""
    allowed = int(obj.years() / n_years)
    for lvl in sorted({r["need"] for r in obj.rows}):
        if len(events(obj, lvl)) <= allowed:
            return lvl
    return max(r["need"] for r in obj.rows)


def in_crisis(epoch, crises: dict) -> str:
    if not epoch:
        return ""
    for name, (c0, c1) in crises.items():
        if _ep(c0) <= epoch < _ep(c1) + 86400:
            return name
    return ""


def boundaries(obj: Need, crises: dict) -> dict:
    """{variant: D} over the rows of ONE object (a leg or the joint basket)."""
    if not obj.rows:
        return {}
    needs = [r["need"] for r in obj.rows]
    out = {"q%d" % int(p * 100): quantile(needs, p) for p in QUANTILES}
    for n in RETURN_YEARS:
        out["rp%d" % n] = return_level(obj, n)
    calm = [r["need"] for r in obj.rows if not in_crisis(r.get("bind_at"), crises)]
    out["без кризисов"] = max(calm) if calm else None
    out["худшее"] = max(needs)
    return out


def frame(obj: Need, level: float) -> dict:
    if level is None or not obj.rows:
        return {}
    worst = max(r["need"] for r in obj.rows)
    ev = events(obj, level)
    return {"deposit": level, "stash": worst - level, "events": len(ev), "per_year": len(ev) / obj.years(),
            "max_pour": max((e["peak"] - level for e in ev), default=0.0),
            "share_above": sum(1 for r in obj.rows if r["need"] > level) / len(obj.rows),
            "event_list": [{"first": _d(e["first"]), "last": _d(e["last"]), "peak": e["peak"],
                            "windows": e["windows"]} for e in ev]}


def scan(segs: dict, objects: dict, step: int = STEP_MONTHS, log=print) -> dict:
    """objects: {name: [symbols]} -> {name: [{a, b, need, bind_at}]} over the windows every symbol of the object
    covers with one segment."""
    out = {}
    for name, syms in objects.items():
        t0, t1 = span(segs, syms)
        rows = []
        for a, b in (windows(t0, t1, step=step) if t0 is not None else []):
            sub = pick(segs, syms, a, b)
            if sub is None:
                continue
            n = need_of(sub, a, b)
            rows.append({"a": a, "b": b, "need": n["need"], "bind_at": n["bind_at"]})
        out[name] = rows
        log("[T-485] %-28s окон %d, потребность: медиана %.0f, худшее %.0f" % (
            name, len(rows), quantile([r["need"] for r in rows], 0.5) or 0.0, max([r["need"] for r in rows] or [0])))
    return out


def halves(rows: list, split: str = SPLIT) -> tuple:
    """(first half, second half) of the windows. A window belongs to the half its END falls in (dw-11 M7, 02.10.2026):
    a window ENDING at or before the split is the first half, every other window the second. Until dw-11 a window was
    assigned by its START, so 12-month windows starting before 2024-06-22 ran up to 2025-06-01 and 10 of the 25
    first-half windows of the plank window held 2024-08-05 - the second half's crisis set the first half's bound."""
    s = _ep(split)
    return [r for r in rows if r["b"] <= s], [r for r in rows if r["b"] > s]


def book_report(book: str, segs: dict, crises: dict, step: int = STEP_MONTHS, log=print,
                books: dict = None, split: str = SPLIT, min_legs: dict = None) -> dict:
    spec = (books or BOOKS)[book]
    anchors = [s for s in spec["anchors"] if s in segs]
    outs = [s for s in spec["outsiders"] if s in segs]
    in_basket = [s for s in spec.get("basket_outsiders", spec["outsiders"]) if s in segs]
    # an object without symbols is not an object (29.09: the history before the anchors are downloaded printed an
    # empty basket of zeros), and a basket of the outsider alone is the outsider's own line twice
    objects = {"КОРЗИНА ОПОРНЫХ (%s)" % "+".join(anchors): anchors} if anchors else {}
    objects.update({s: [s] for s in anchors})
    if in_basket and anchors:
        objects["КОРЗИНА С АУТСАЙДЕРОМ (%s)" % "+".join(anchors + in_basket)] = anchors + in_basket
    objects.update({"аутсайдер %s" % s: [s] for s in outs})
    rows = scan(segs, objects, step=step, log=log)
    bracket = {}
    if min_legs:
        close = {s: v[0]["leg"] for s, v in segs.items() if len(v) == 1}
        bracket = hour_bracket(close, min_legs, objects)
    res = {"book": book, "anchors": anchors, "outsiders": outs, "hour_bracket": bracket,
           "missing": [s for s in spec["anchors"] + spec["outsiders"] if s not in segs], "objects": {}}
    for name, rs in rows.items():
        cache = {}
        obj = Need(segs, objects[name], rs, cache)
        bd = boundaries(obj, crises)
        h1, h2 = halves(rs, split)
        res["objects"][name] = {
            "symbols": list(objects[name]),
            "rows": [dict(r, a_s=_d(r["a"]), bind_s=_d(r["bind_at"]), crisis=in_crisis(r["bind_at"], crises))
                     for r in rs],
            "bounds": bd, "frames": {k: frame(obj, v) for k, v in bd.items()},
            "halves": [boundaries(Need(segs, objects[name], h, cache), crises) for h in (h1, h2)]}
        log("[T-485] %-28s границы посчитаны" % name)
    joint = next((n for n in res["objects"] if n.startswith("КОРЗИНА ОПОРНЫХ") and res["objects"][n]["rows"]), None)
    if joint is None:
        res["joint_vs_sum"] = {}
        return res
    res["joint_vs_sum"] = {k: {"joint_stash": res["objects"][joint]["frames"][k].get("stash"),
                               "sum_stash": sum(res["objects"][s]["frames"][k].get("stash") or 0.0 for s in anchors),
                               "joint_deposit": res["objects"][joint]["bounds"].get(k),
                               "sum_deposit": sum(res["objects"][s]["bounds"].get(k) or 0.0 for s in anchors)}
                           for k in res["objects"][joint]["bounds"]}
    return res


def hist_path(sym: str, d0: str, d1: str, arm: str = "", sub: str = "") -> str:
    """The saved run of a window. A lever ARM (T-508) lives in logs/t485_hist/arms/ under its own name: load_history globs only the
    top directory, so an arm can never be read as one more segment of the control's history. `sub` names another side directory
    (T-508: logs/t485_hist/common/ holds the runs of the portfolio's COMMON window, clean-started for every leg) with the same property."""
    if arm:                                  # an arm of a lever (T-508) lives in arms/, a candidate config of the rank pre-check (T-509) in its own side directory
        return os.path.join(HIST_DIR, sub or "arms", "%s_%s_%s_%s.json.gz" % (sym, arm, d0, d1))
    if sub:
        return os.path.join(HIST_DIR, sub, "%s_%s_%s.json.gz" % (sym, d0, d1))
    return os.path.join(HIST_DIR, "%s_%s_%s.json.gz" % (sym, d0, d1))


def champion_ref(sym: str) -> tuple:
    """(catalog, run_id8) of the symbol's champion - THE one resolver of the run store (dw-11 M8, 02.10.2026).
    The patch of a T-509 candidate or a T-514 arm is computed against the card of t215_realmoney.champion_of
    (scripts/champions.effective: T215 list, then T187); until dw-11 run_history applied that patch to the card of
    t470_tape_overlap.champion (t463 champion_card, the T215 passport registry only), so where the two disagreed a
    candidate was a hybrid config. Now both the patch base and the run use this resolver."""
    import t215_realmoney as rm
    e = rm.champion_of(sym) or {}
    cat, rid = e.get("catalog") or "", str(e.get("run_id") or "")[:8]
    if not cat or not rid:
        # dw-12 A-F3: a registry that names no champion must STOP the run, not become ('', ''): resume would then call every good saved document stale and move it aside
        raise RuntimeError("champion_ref(%s): the champion registry names no catalog or run_id (%r) - refusing to compare saved documents against nothing" % (sym, e))
    return cat, rid


def doc_identity(sym: str, config_patch: dict | None = None) -> dict:
    """What a saved run document must carry to answer a request for (symbol's champion, config_patch): the fields
    run_history writes (catalog, run_id, config_patch). The window is in the file name already."""
    cat, rid = champion_ref(sym)
    return {"catalog": cat, "run_id": rid, "config_patch": config_patch or {}}


def _norm(v):
    return json.loads(json.dumps(v, sort_keys=True))


def stale_reason(doc: dict, want: dict) -> str | None:
    """None when the document answers `want` (see doc_identity), else a one-line reason naming the first field that differs."""
    for k in ("catalog", "run_id", "config_patch"):
        have, need = doc.get(k), want.get(k)
        if k == "run_id":
            have, need = str(have or "")[:8], str(need or "")[:8]
        elif k == "config_patch":
            have, need = _norm(have or {}), _norm(need or {})
        if have != need:
            return "%s: в документе %s, нужно %s" % (k, json.dumps(have, ensure_ascii=False, sort_keys=True)[:160],
                                                     json.dumps(need, ensure_ascii=False, sort_keys=True)[:160])
    return None


def beside(path: str, tag: str) -> str:
    """A free path NEXT TO `path` (path.<tag>, path.<tag>-2, ...). The suffix keeps the name from ending in .json.gz, so
    no glob of the run store (load_history, rerun_history: '<SYM>_*.json.gz') ever reads it as one more segment."""
    out, k = "%s.%s" % (path, tag), 2
    while os.path.exists(out):
        out, k = "%s.%s-%d" % (path, tag, k), k + 1
    return out


def resume(path: str, want: dict, log=print) -> bool:
    """True when a saved document at `path` answers `want` and may be reused. The run store resumed by FILE NAME alone
    until dw-11 (M5, 02.10.2026): a document left by an old patch or an old champion answered a new request silently.
    A document that does not match is STALE: it is moved aside (never overwritten, never deleted) with a one-line reason,
    and False is returned so the caller runs it afresh."""
    if not os.path.exists(path):
        return False
    import gzip
    try:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            doc = json.load(f)
        why = stale_reason(doc, want)
    except (OSError, ValueError, EOFError) as e:
        why = "документ не читается: %s" % str(e)[:120]
    if why is None:
        return True
    dst = beside(path, "stale")
    os.replace(path, dst)
    log("[T-485] УСТАРЕЛ %s (%s) -> отложен в %s, прогон заново" % (os.path.basename(path), why, os.path.basename(dst)))
    return False


SIGN_MAX_DAYS = 1200                # a seam glued for one run is signed here; a longer unsigned merge is refused


def ensure_signed(sym: str, d_from: dt.date, d_to: dt.date, log=print) -> str:
    """The covering tick window of [d_from, d_to] must be SIGNED: with no slice file (NEVOD_NO_SLICE_CACHE) the data
    gate judges a run by the covering window's report. A window glued from the monthly files for this run (a seam
    between two merged windows, t470_gauntlet.ensure_window) is new and unsigned; it goes through the T-470
    procedure - the feed is asked about its holes twice (duka_repair_gaps.repair) and the window is stamped by
    t470_history.verify_window, never with allow_large. Returns the covering window's file name."""
    import duka_repair_gaps as R
    import t470_history as H
    from python_bridge import tick_cache
    lo, hi = (dt.datetime.combine(x, dt.time()) for x in (d_from, d_to))
    path = tick_cache._find_covering_window(sym, lo, hi, H.CACHE)
    if path is None:
        raise SystemExit("[T-485] %s %s..%s: покрывающего окна нет" % (sym, d_from, d_to))
    with io.open(path + ".quality.json", encoding="utf-8") as f:
        q = json.load(f)
    if q.get("verified") or not (q.get("gaps") or []):
        return os.path.basename(path)
    w0, w1 = str(q["date_from"])[:10], str(q["date_to"])[:10]
    if (dt.date.fromisoformat(w1) - dt.date.fromisoformat(w0)).days > SIGN_MAX_DAYS:
        # 28.09 23:40: a USDJPY run reaching 2009-06-10 found only the 7-year window, which is unsigned ON PURPOSE -
        # it holds the June 2009 hole the operator threw out - and went to re-ask the feed about 19 holes before a
        # refusal that was certain. A long unsigned merge is a decision, not a chore: the run has to fit a signed one.
        raise SystemExit("[T-485] %s %s..%s: покрывает только длинное НЕподписанное окно %s..%s (дыр %d) - отрезок "
                         "должен лечь в подписанную склейку" % (sym, d_from, d_to, w0, w1, len(q.get("gaps") or [])))
    log("[T-485] окно %s %s..%s не подписано (дыр %d) - переспрашиваю фид и подписываю" % (
        sym, w0, w1, len(q.get("gaps") or [])))
    a, b = (dt.datetime.strptime(x, "%Y-%m-%d") for x in (w0, w1))
    R.repair_until_answered(sym, a, b, H.CACHE)          # raises while the feed still REFUSES hours: no stamp on them
    if H.verify_window(sym, w0, w1) != 0:
        raise SystemExit("[T-485] окно %s %s..%s не подписано" % (sym, w0, w1))
    return os.path.basename(path)


SIDE_KEYS = ("hour_epoch", "floating_close", "floating_min", "margin_close")
CYCLE_KEYS = ("direction", "levels", "open_time", "close_time", "lifetime_hours", "profit", "closed", "close_reason")        # close_reason (T-514): a basket closed by the reaction is "riskoff"


def sides_of(curves: dict) -> dict:
    """The PER-SIDE hourly curves of a run ({long|short: {hour_epoch, floating_close, floating_min, margin_close}}), kept next to
    the summed `leg` (T-508, 30.09): the sum cannot say which side holds the floor, which side is the weak one, or what the
    floor would be with one side off - and those are the questions of T-508. Small: ~60 000 hours x 4 arrays a side for 7 years."""
    out = {}
    for side in ("long", "short"):
        sd = (curves or {}).get(side) or {}
        out[side] = {k: [None if v is None else (float(v) if k != "hour_epoch" else int(v)) for v in (sd.get(k) or [])]
                     for k in SIDE_KEYS}
    return out


def cycles_raw(cycles) -> list:
    """The run's cycles with side, times, depth and profit (T-508): what `leg` drops (it keeps only the close epoch and profit)."""
    out = []
    for c in cycles or []:
        if isinstance(c, dict):
            row = {}
            for k in CYCLE_KEYS:
                v = c.get(k)
                row[k] = v if (v is None or isinstance(v, (bool, int, float, str))) else str(v)
            out.append(row)
    return out


def run_history(sym: str, d0: str, d1: str, log=print, config_patch: dict | None = None, arm: str = "", sub: str = "", enable_swap: bool = True, static: bool = False, interleaved: bool = False) -> str:
    """ONE continuous run of the symbol's champion over [d0, d1) on the Dukascopy history; its leg (hourly floating
    and margin of both sides, closed cycles) is saved gzipped for slicing.

    NO FILE PER RUN: NEVOD_NO_SLICE_CACHE=1 hands the run its slice in memory. Materialising it would cost ~1.5 GB
    a year of ticks (T-470 left 71 GB of such slices and sidecars on D:), and the data gate then judges the run
    by the report of the COVERING merged window (tick_cache._covering_quality), which is the signed one.
    The run's tape window has to be merged and signed beforehand (t470_history.verify_window); bars are built
    here by the gauntlet's ensure_bars, and the conversion pair's window is ensured the same way."""
    os.environ["NEVOD_NO_SLICE_CACHE"] = "1"
    import gzip
    import time
    import t354_short_ladder as S
    import t470_gauntlet as G
    import t470_history as H
    from python_bridge.catalog.store import RunCatalog
    from run_fixed_pass import run_fixed_pass
    a = dt.date.fromisoformat(d0)
    b = dt.date.fromisoformat(d1)
    G.ensure_bars(sym, a, b)
    tail = b + dt.timedelta(days=H.GRACE_DAYS)
    tape = ensure_signed(sym, a, tail, log=log)
    conv = H.conv_pair(sym)
    if conv:
        G.ensure_window(conv, a, tail)
        tape += " + " + ensure_signed(conv, a, tail, log=log)
    log("[T-485] история %s %s..%s: лента %s" % (sym, d0, d1, tape))
    cat, rid = champion_ref(sym)                       # dw-11 M8: the resolver the patches are computed against
    t0 = time.time()
    sink = {}
    if static:
        # T-582 (11.10.2026): the STATIC twin of the champion - the schedule is OFF (run_fixed_pass force_static), the ADX field off as the twin of T-556 has it;
        # the arm is named, so the document can never be read as the control's.
        config_patch = dict(config_patch or {}, use_adx_gate=False)
        arm = arm or "static"
    if bool(config_patch) != bool(arm):
        raise SystemExit("[T-485] рука и её правка конфига задаются вместе (arm=%r, config_patch=%r)" % (arm, config_patch))
    # T-508: a lever ARM is the champion with ONE config field changed (config_patch is applied to a copy, the card is untouched)
    m = run_fixed_pass(RunCatalog(os.path.join(ROOT, "run_catalog", cat)), rid, sym, HIST_DEPOSIT, "none",
                       date_from=d0, date_to=d1, save=False, require_cache=True, cache_dir=H.CACHE, sink=sink,
                       config_patch=config_patch or None, enable_swap=enable_swap, force_static=bool(static), use_interleaved=bool(interleaved))
    curves = sink.get("hourly_curves") or m.get("hourly_curves")
    cycles = sink.get("cycles") if isinstance(sink.get("cycles"), list) else m.get("cycles")
    leg = S.leg_of({"payload": {"hourly_curves": curves, "cycles": cycles}})
    leg_min = min_leg(curves, cycles)
    if not leg["hours"]:
        raise SystemExit("[T-485] %s %s..%s: у прогона нет часовых кривых" % (sym, d0, d1))
    out = hist_path(sym, d0, d1, arm, sub)
    if os.path.exists(out):
        # dw-11 L11: a saved document is EVIDENCE - a re-run is written beside it and never replaces it here; the
        # caller replaces the old file only when the two agree (t508 rerun_history), a stale one is moved aside by resume()
        out = beside(out, "rerun")
        log("[T-485] %s уже есть - новый прогон пишется рядом: %s" % (os.path.basename(hist_path(sym, d0, d1, arm, sub)), os.path.basename(out)))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    doc = {"symbol": sym, "window": [d0, d1], "catalog": cat, "run_id": rid, "deposit": HIST_DEPOSIT,
           "arm": arm or "control", "config_patch": config_patch or {}, "swap": "on" if enable_swap else "off",           # T-532: the swap-off world of the long-history question
           "static": bool(static),                                                                                         # T-582: the schedule was switched OFF for this run
           "driver": "interleaved" if interleaved else "per_side",                                                              # T-594: which local driver made the document
           "stop_out": sink.get("stop_out"), "ticks": sink.get("tick_count"), "seconds": round(time.time() - t0, 1),
           "peak_memory_mb": sink.get("peak_memory_mb"), "cycles_n": len(leg["cycles"]), "leg": leg,
           "leg_min": leg_min,
           # T-508: per-side curves and raw cycles; every reader of this file takes `leg`, so extra keys change nothing
           "sides": sides_of(curves), "cycles_raw": cycles_raw(cycles),
           # T-514: the counters and the events of the risk-off reaction (None for an engine without it): the lab returns a drained chunk to the books at its own time
           "riskoff_stats": sink.get("riskoff_stats")}
    with gzip.open(out + ".tmp", "wt", encoding="utf-8") as f:
        json.dump(doc, f)
    os.replace(out + ".tmp", out)
    log("[T-485] история %s %s..%s: часов %d, циклов %d, стоп-аут %s, тиков %s, пик памяти %s МБ, %.0f с -> %s" % (
        sym, d0, d1, len(leg["hours"]), len(leg["cycles"]), "ДА" if stopped_out(doc["stop_out"]) else "нет",
        doc["ticks"], doc["peak_memory_mb"], doc["seconds"], os.path.basename(out)))
    return out


def stopped_out(so) -> bool:
    """The run's stop-out record: a dict {outcome: {stopped_out: bool, ...}} from the engine, a bool from older
    drivers. A non-empty dict is NOT a stop-out (28.09 mini-run: the record of a clean run is a dict)."""
    if isinstance(so, dict):
        return bool((so.get("outcome") or {}).get("stopped_out"))
    return bool(so)


def load_history(symbols) -> dict:
    """{symbol: [segment]} from the saved history runs (every run of a symbol is one segment). A segment ends at
    the run's own date_to: the curves go on through the 21-day grace tail, where no new cycle opens, and a window
    reaching into it would read the grace as ordinary trading (28.09 mini-run: 1896 hours for two months)."""
    import glob
    import gzip
    out = {}
    for sym in symbols:
        for p in sorted(glob.glob(os.path.join(HIST_DIR, "%s_*.json.gz" % sym))):
            with gzip.open(p, "rt", encoding="utf-8") as f:
                doc = json.load(f)
            if stopped_out(doc.get("stop_out")):
                raise SystemExit("[T-485] %s: прогон со стоп-аутом при вкладе %.0f - кривая оборвана" % (p, doc["deposit"]))
            seg = segments({sym: doc["leg"]})[sym][0]
            seg["from"], seg["to"] = _ep(doc["window"][0]), _ep(doc["window"][1])
            out.setdefault(sym, []).append(seg)
    return out


# ---- П.2 ПО СХЕМЕ ОПЕРАТОРА (28.09 "берём мою схему и пересчитываем по ней"): заначка - заём счёту,
# долив до черты, возврат на тейке, когда счёт и без займа здоров (правило - в машине t268, здесь только счёт).
#: when the stash pours: at the stop-out edge (the least stash, the one п.1 measured) and at the line of 70%
#: drawdown (where the T-366 guard g70 cuts: the money moves before the account is on the edge)
STASH_ALARMS = (("на краю", 0.0), ("черта 70%", 0.30))
MIN_POUR = 1.0                      # a pour under a dollar is the edge's rounding, not an event


def birthdays(segs: dict, syms, step: int = STEP_MONTHS) -> list:
    """[(a, end, legs)] - the account is born on a month's first and lives to the end of the run that holds it
    (not 12 months: the loan returns AFTER the event, and a window would cut the return off)."""
    t0, t1 = span(segs, syms)
    out = []
    for a, b in (windows(t0, t1, step=step) if t0 is not None else []):
        legs = pick(segs, syms, a, b)
        if legs is None:
            continue
        end = min(g["to"] for s in syms for g in segs[s] if g["leg"] is legs[s])
        out.append((a, end, legs))
    return out


def loan_story(log: list, end: int) -> dict:
    """Pour events (pours of MIN_POUR and more, 30 days apart = one event) and the time the loan was out."""
    pours = [e for kind, e, amt, _l in log if kind == "pour" and amt >= MIN_POUR]
    events, last = 0, None
    for e in pours:
        if last is None or e - last > EVENT_GAP_DAYS * 86400:
            events += 1
        last = e
    out_s, start, prev = 0, None, 0.0
    for kind, e, _amt, loan_after in log:
        if kind == "pour" and prev <= 1e-9 < loan_after:
            start = e
        elif kind == "return" and loan_after <= 1e-9 and start is not None:
            out_s += e - start
            start = None
        prev = loan_after
    if start is not None:
        out_s += end - start
    return {"events": events, "loan_days": out_s / 86400.0}


def stash_run(legs: dict, a: int, end: int, deposit: float, alarm: float, rule: str,
              stash_amount: float = float("inf")) -> dict:
    import t268_mutual_aid as M
    import t354_short_ladder as S
    sl = {s: S.cut(v, a, end) for s, v in legs.items()}
    sl = {s: v for s, v in sl.items() if v["hours"]}
    log = []
    w = M.withdrawal_machine(sl, deposit, stash=stash_amount, stash_rule=rule, alarm=alarm, stash_log=log,
                             stop_out_pct=_stop_out())
    st = w["stash"]
    story = loan_story(log, end)
    return {"alive": bool(w["alive"]), "loan_peak": st["loan_peak"], "poured": st["poured"],
            "loan_end": st["loan_end"], "deposit_end": st["deposit_end"], "cash": w["cash"],
            "years": w["years"], "events": story["events"], "loan_days": story["loan_days"]}


CAP_FRACS = (0.0, 0.25, 0.5, 0.75, 1.0)
CAP_KEYS = ("q50", "rp3", "худшее")


def cap_curve(res: dict, segs: dict, step: int = STEP_MONTHS, alarm: float = 0.30, fracs=CAP_FRACS,
              keys=CAP_KEYS, log=print, name: str = None) -> list:
    """RULE (г) - A POUR WITH A CEILING: the stash is a loan that comes back (the operator's scheme), so a ceiling
    per event is simply the stash's SIZE. For the joint anchor basket and a few boundary deposits: the stash the
    scheme needs at most (an infinite stash, the largest loan over all birthdays), then the same birthdays with a
    stash of a fraction of it - how many accounts die for want of the rest. 0 is the account without any stash."""
    name = name or next((n for n, o in res["objects"].items() if n.startswith("КОРЗИНА ОПОРНЫХ") and o.get("rows")),
                        None)
    if name is None:
        return []
    o = res["objects"][name]
    births = birthdays(segs, o["symbols"], step=step)
    out = []
    for k in keys:
        dep = o["bounds"].get(k)
        if not dep:
            continue
        need = max(stash_run(legs, a, end, dep, alarm, "return")["loan_peak"] for a, end, legs in births)
        for f in fracs:
            runs = [stash_run(legs, a, end, dep, alarm, "return", stash_amount=f * need) for a, end, legs in births]
            cash = sorted(r["cash"] / max(r["years"], 1e-9) for r in runs)
            out.append({"object": name, "bound": k, "deposit": dep, "need": need, "frac": f, "stash": f * need,
                        "births": len(runs), "dead": sum(1 for r in runs if not r["alive"]),
                        "cash_year_median": cash[len(cash) // 2] if cash else 0.0})
        log("[T-485] потолок заначки: %s %s = %.0f, нужно %.0f" % (name, k, dep, need))
    return out


def render_caps(rows: list, window: str) -> str:
    import provenance
    L = ["T-485 П.2(г): ДОЛИВ С ПОТОЛКОМ - СКОЛЬКО МОЖНО НЕДОДЕРЖАТЬ В ЗАНАЧКЕ И ЧЕМ ЭТО ГРОЗИТ",
         provenance.stamp(profile="машина копилки t268 с займом, заначка конечная, долив у черты 70%",
                          units={"строк": len(rows)}, window=window, source="t268.withdrawal_machine(stash=...)"), "",
         "Заём оборотный (схема оператора), поэтому потолок на событие - это просто размер заначки. 'нужно' - наибольший",
         "заём по всем дням рождения при заначке без предела; дальше те же дни рождения с долей этой суммы. Доля 0 -",
         "счёт вовсе без заначки. Кэш в год - медиана по дням рождения, у погибших до их гибели.", ""]
    L.append("  %-12s %9s %9s %6s %10s %14s %14s" % ("граница", "депозит", "нужно", "доля", "заначка", "погибло",
                                                     "кэш в год (мед.)"))
    for r in rows:
        L.append("  %-12s %9.0f %9.0f %5.0f%% %10.0f %9d из %-3d %14.0f" % (
            r["bound"], r["deposit"], r["need"], 100.0 * r["frac"], r["stash"], r["dead"], r["births"],
            r["cash_year_median"]))
    return "\n".join(L) + "\n"


def stash_pass(res: dict, segs: dict, step: int = STEP_MONTHS, log=print) -> dict:
    """For every object of a book report and every DISTINCT boundary deposit: the scheme at both alarm lines
    (infinite stash - the answer is how much it lends at most) and the control arm "keep" at the 70% line."""
    out = {}
    for name, o in res["objects"].items():
        if not o.get("rows"):
            continue
        bd = o["bounds"]
        births = birthdays(segs, o["symbols"], step=step)
        per_d = {}
        for dep in sorted({v for v in bd.values() if v}):
            row = {"deposit": dep, "births": len(births)}
            for label, alarm in STASH_ALARMS:
                runs = [stash_run(legs, a, end, dep, alarm, "return") for a, end, legs in births]
                years = sum(r["years"] for r in runs) or 1e-9
                row[label] = {"stash": max(r["loan_peak"] for r in runs),
                              "needed_births": sum(1 for r in runs if r["loan_peak"] >= MIN_POUR),
                              "events_per_year": sum(r["events"] for r in runs) / years,
                              "loan_share": sum(r["loan_days"] for r in runs) / (years * 365.25),
                              "unreturned": sum(1 for r in runs if r["loan_end"] >= MIN_POUR),
                              "dead": sum(1 for r in runs if not r["alive"])}
            keep = [stash_run(legs, a, end, dep, STASH_ALARMS[1][1], "keep") for a, end, legs in births]
            row["остаётся"] = {"spent_max": max(r["poured"] for r in keep),
                               "spent_median": quantile([r["poured"] for r in keep], 0.5),
                               "deposit_end_max": max(r["deposit_end"] for r in keep)}
            per_d[dep] = row
        out[name] = {"births": len(births), "by_deposit": per_d,
                     "first_birth": _d(births[0][0]) if births else "-", "last_birth": _d(births[-1][0]) if births else "-"}
        log("[T-485] заначка по схеме оператора: %-28s дней рождения %d, депозитов %d" % (name, len(births), len(per_d)))
    return out


def render_stash(results: list, passes: list, window: str, history: bool = False) -> str:
    import provenance
    L = ["T-485 П.2 ПО СХЕМЕ ОПЕРАТОРА: ЗАНАЧКА - ЗАЁМ СЧЁТУ, ВОЗВРАТ НА ТЕЙКЕ, КОГДА СЧЁТ И БЕЗ НЕГО ВЫШЕ ЧЕРТЫ",
         provenance.stamp(profile="машина копилки t268 с займом из заначки (stash, правило return/keep)",
                          units={"книг": len(results)}, window=window,
                          source="t268.withdrawal_machine(stash=...), %s, границы п.1" % (
                              "прогоны истории Dukascopy (logs/t485_hist)" if history else "кривые планки")), "",
         "Счёт рождается в первый день каждого месяца и живёт до конца данных. Заначка без предела: ответ - сколько",
         "она дала взаймы в худший момент. Долив - до черты: 'на краю' - только чтобы не было стоп-аута (минимум, это",
         "и мерил п.1), 'черта 70%' - как только эквити ниже 30% депозита (там режет гард T-366 g70). Возврат - на тейке,",
         "как только счёт и без займа снова выше той же черты (одобрено 28.09); долг за убыток, закрытый в заём, гасят",
         "следующие тейки раньше вывода. 'Остаётся' - контрольная рука: долив у черты 70% остаётся на счёте насовсем.",
         "Доход в копилку при схеме не зависит от депозита, пока счёт жив: копилка забирает каждый тейк сверх",
         "депозита и займа, поэтому колонки дохода нет - различаются только деньги, которые держат счёт.", ""]
    for res, ps in zip(results, passes):
        L.append("=" * 100)
        L.append("КНИГА %s" % res["book"].upper())
        for name, o in ps.items():
            fr = res["objects"][name]["frames"]
            L.append("")
            L.append("%s - дней рождения %d (%s..%s)" % (name, o["births"], o["first_birth"], o["last_birth"]))
            L.append("  %-13s %8s %9s | %9s %9s %8s %8s %6s | %11s %11s" % (
                "граница", "депозит", "заначка", "на краю", "черта70", "событий", "заём на", "не", "остаётся:",
                "депозит"))
            L.append("  %-13s %8s %9s | %9s %9s %8s %8s %6s | %11s %11s" % (
                "", "", "п.1", "заначка", "заначка", "в год", "счёте", "верн.", "потрачено", "к концу"))
            for k in ORDER:
                dep = res["objects"][name]["bounds"].get(k)
                r = o["by_deposit"].get(dep)
                if r is None:
                    continue
                e, l, kp = r["на краю"], r["черта 70%"], r["остаётся"]
                L.append("  %-13s %8.0f %9s | %9.0f %9.0f %8.2f %7.0f%% %6d | %11.0f %11.0f" % (
                    k, dep, _f((fr.get(k) or {}).get("stash")), e["stash"], l["stash"], l["events_per_year"],
                    100.0 * l["loan_share"], l["unreturned"], kp["spent_max"], kp["deposit_end_max"]))
        L.append("")
    return "\n".join(L) + "\n"


ORDER = ("q50", "q75", "q90", "rp2", "rp3", "rp4", "без кризисов", "худшее")


def _f(x) -> str:
    return "-" if x is None else "%.0f" % x


def render(results: list, window: str, step: int = STEP_MONTHS, crises: dict = None, history: bool = False) -> str:
    import provenance
    crises = CRISES_2226 if crises is None else crises
    L = ["T-485 П.1: ПОВСЕДНЕВНЫЙ ДЕПОЗИТ И КРИЗИСНАЯ ЗАНАЧКА - ВСЕ ВАРИАНТЫ ГРАНИЦЫ НА ОДНИХ ОКНАХ" +
         (" (ДЛИННАЯ ИСТОРИЯ)" if history else ""),
         provenance.stamp(profile="копилка t268 (режим tp) на срезах непрерывных кривых %s, окно 12 мес, шаг %d мес" % (
                              "прогонов истории Dukascopy, вклад 1e7" if history else "планки", step),
                          units={"книг": len(results)}, window=window,
                          source=("logs/t485_hist/*.json.gz (run_history)" if history
                                  else "t268.load_legs (T215_plank_<книга>)") + ", t354.piggy_capital"), "",
         "Потребность окна - наименьший капитал копилки, с которым счёт проживает 12 месяцев, начав их с тем, что сетка",
         "держит в этот день (не с чистого листа). Заначка = худшее окно минус депозит, на ТОМ ЖЕ объекте. Событие -",
         "подряд идущие окна выше депозита (одно событие видят много перекрывающихся окон и считается оно один раз).",
         "Кризисное окно - то, где потребность ЗАДАНА часом внутри названного кризиса (%s)." % "; ".join(
             "%s %s..%s" % (k, v[0], v[1]) for k, v in crises.items()),
         "Не посчитаны здесь: экономический оптимум и структурная граница - им нужны правила долива и отсечки п.2",
         "(досчёт T-366), без них оптимум вырождается: при доливе всегда депозит + заначка = худшее окно при любом делении.",
         ("ГРАНИЦА КОРПУСА: четырнадцать лет истории - это несколько кризисов, а не их распределение; период возврата"
          " длиннее трёх-четырёх лет на ней не различим." if history else
          "ДОЛГ (T-485, история якорей качается с 28.09 22:49): на планке 2022-2026 независимых годовых окон около четырёх,"),
         ("" if history else
          "перекрывающиеся окна не добавляют событий - квантили и периоды возврата здесь прикидка, суд будет на длинной истории."),
         ""]
    for res in results:
        L.append("=" * 100)
        L.append("КНИГА %s: опорные %s; аутсайдер %s%s" % (
            res["book"].upper(), ", ".join(res["anchors"]), ", ".join(res["outsiders"]) or "-",
            ("; нет кривых: %s" % ", ".join(res["missing"])) if res["missing"] else ""))
        for name, o in res["objects"].items():
            L.append("")
            L.append("%s - окон %d" % (name, len(o["rows"])))
            L.append("  %-13s %9s %9s %8s %8s %11s %13s   %s" % ("граница", "депозит", "заначка", "событий",
                                                             "в год", "макс.долив", "доля окон выше", "половины A | B"))
            for k in ORDER:
                fr = o["frames"].get(k) or {}
                ha, hb = (h.get(k) for h in o["halves"])
                L.append("  %-13s %9s %9s %8s %8s %11s %12.0f%%   %s | %s" % (
                    k, _f(o["bounds"].get(k)), _f(fr.get("stash")), fr.get("events", "-"),
                    "-" if not fr else "%.2f" % fr["per_year"], _f(fr.get("max_pour")),
                    100.0 * (fr.get("share_above") or 0.0), _f(ha), _f(hb)))
            worst = max(o["rows"], key=lambda r: r["need"]) if o["rows"] else None
            if worst:
                L.append("  худшее окно %s: потребность %.0f, задана %s%s" % (
                    worst["a_s"], worst["need"], worst["bind_s"],
                    (" - кризис: " + worst["crisis"]) if worst["crisis"] else " - вне названных кризисов"))
        if res.get("hour_bracket"):
            L.append("")
            L.append("ЗАКРЫТИЕ ЧАСА ПРОТИВ МИНИМУМА ЧАСА (потребность всего окна; минимум - пессимистичная граница:")
            L.append("минимумы обеих сторон сложены так, будто случились в одну минуту; правда между ними)")
            for name, (a, b) in res["hour_bracket"].items():
                L.append("  %-62s %9.0f -> %9.0f  (%+.1f%%)" % (name, a, b, 100.0 * (b / a - 1.0) if a else 0.0))
        L.append("")
        L.append("ОБЩИЙ СЧЁТ ПРОТИВ СУММЫ НОГ (опорные): депозит и заначка корзины против суммы тех же величин по ногам")
        L.append("  %-13s %14s %14s %14s %14s" % ("граница", "депозит общий", "сумма ног", "заначка общая", "сумма ног"))
        for k in ORDER:
            j = res["joint_vs_sum"].get(k) or {}
            L.append("  %-13s %14s %14s %14s %14s" % (k, _f(j.get("joint_deposit")), _f(j.get("sum_deposit")),
                                                   _f(j.get("joint_stash")), _f(j.get("sum_stash"))))
        L.append("")
    return "\n".join(L) + "\n"


def self_test() -> int:
    H = 3600
    day = 24 * H
    t0 = _ep("2022-01-01")
    n = 6 * 365                     # long enough for the dip windows to be a minority (13 of 61)
    # leg A: quiet (-100) with one deep dip (-5000) in days 400..430; leg B: quiet (-200) with a dip in 700..720
    def leg(dip_from, dip_to, depth, base):
        hours = [(t0 + i * day, (depth if dip_from <= i < dip_to else base), 50.0) for i in range(n)]
        cycles = [(t0 + i * day + 1, 1.0) for i in range(0, n, 7)]
        return {"hours": hours, "cycles": cycles}
    legs = {"A": leg(400, 430, -5000.0, -100.0), "B": leg(700, 720, -3000.0, -200.0)}
    segs = segments(legs)
    wins = windows(*span(segs))
    assert wins and all(add_months(a, 12) == b for a, b in wins), wins[:2]
    assert _d(wins[0][0]) == "2022-01-01" and _d(wins[1][0]) == "2022-02-01"
    rows = scan(segs, {"A": ["A"], "J": ["A", "B"]}, log=lambda *a: None)
    na = [r["need"] for r in rows["A"]]
    # the windows that contain A's dip need more than 4000; the quiet ones well under 1000
    assert max(na) > 4000 and min(na) < 1000, (min(na), max(na))
    objA = Need(segs, ["A"], rows["A"])
    bd = boundaries(objA, {})
    assert bd["q50"] <= bd["q75"] <= bd["q90"] <= bd["худшее"], bd
    fr = frame(objA, bd["q50"])
    assert fr["stash"] == bd["худшее"] - bd["q50"] and fr["events"] == 1, fr
    # one dip seen by ~13 overlapping windows is ONE event: every such window dies within the dip's days
    ev = events(objA, min(na) + 1.0)
    assert len(ev) == 1 and ev[0]["windows"] >= 12, ev
    # two dips three years apart are TWO events at a level below both, and the return level walks between them
    legD = leg(400, 430, -5000.0, -100.0)
    legD["hours"] = [(e, (-3000.0 if 1400 <= i < 1420 else fl), mg) for i, (e, fl, mg) in enumerate(legD["hours"])]
    segD = segments({"D": legD})
    objD = Need(segD, ["D"], scan(segD, {"D": ["D"]}, log=lambda *a: None)["D"])
    nd = sorted({r["need"] for r in objD.rows})
    assert len(events(objD, nd[0])) == 2, events(objD, nd[0])
    rp4 = return_level(objD, 4)                  # six years allow ONE event: above the smaller dip, below the big
    assert nd[0] < rp4 < nd[-1] and len(events(objD, rp4)) == 1, (nd, rp4)
    assert return_level(objD, 2) == nd[0]         # three events allowed: the quiet level itself
    # the joint basket never needs more than the sum of the legs alone
    rb = scan(segs, {"B": ["B"]}, log=lambda *a: None)["B"]
    assert all(j["need"] <= a["need"] + b["need"] + 1.0 for j, a, b in zip(rows["J"], rows["A"], rb))
    # two runs of one symbol: a window is read from the OLDER run that holds it whole; a window that no run holds
    # whole is skipped - never glued across two runs with two different grids
    hA = legs["A"]["hours"]
    run1 = {"hours": hA[:1495], "cycles": []}
    run2 = {"hours": hA[1095:], "cycles": []}
    two = {"A": segments({"A": run1})["A"] + segments({"A": run2})["A"]}
    assert pick(two, ["A"], t0 + 1100 * day, t0 + 1465 * day)["A"] is run1      # both hold it: the older run
    assert pick(two, ["A"], t0 + 1200 * day, t0 + 1565 * day)["A"] is run2      # only the younger holds it
    gap = {"A": segments({"A": {"hours": hA[:700], "cycles": []}})["A"]
                + segments({"A": {"hours": hA[900:], "cycles": []}})["A"]}
    assert pick(gap, ["A"], t0 + 500 * day, t0 + 865 * day) is None
    n_gap = len(scan(gap, {"A": ["A"]}, log=lambda *a: None)["A"])
    assert 0 < n_gap < len(wins), (n_gap, len(wins))
    # the loan story: two pours 10 days apart are one event, a third 40 days later another; the loan was out
    # from the first pour to the return that cleared it, and again from the third pour to the end
    lg = [("pour", 0, 5.0, 5.0), ("pour", 10 * day, 5.0, 10.0), ("return", 20 * day, 10.0, 0.0),
          ("pour", 60 * day, 0.5, 0.5), ("pour", 61 * day, 3.0, 3.5)]
    story = loan_story(lg, 100 * day)
    assert story["events"] == 2 and abs(story["loan_days"] - (20 + 40)) < 1e-9, story
    # the stash pass on leg A at twice its q50 (the synthetic q50 sits the quiet account exactly on the stop-out
    # edge - a constant floating is not a market): the scheme lends at most the п.1 stash at the edge, gets it
    # back, and the control arm keeps the same money on the account for good
    d2 = 2.0 * bd["q50"]
    fr2 = frame(objA, d2)
    resA = {"objects": {"A": {"symbols": ["A"], "rows": rows["A"], "bounds": {"q50x2": d2},
                              "frames": {"q50x2": fr2}}}}
    ps = stash_pass(resA, segs, step=6, log=lambda *a: None)["A"]["by_deposit"][d2]
    assert 0 < ps["на краю"]["stash"] <= fr2["stash"] + 1.0 and ps["на краю"]["dead"] == 0, (ps, fr2)
    assert ps["черта 70%"]["stash"] >= ps["на краю"]["stash"] and ps["черта 70%"]["unreturned"] == 0, ps
    assert ps["остаётся"]["spent_max"] >= ps["черта 70%"]["stash"] - 1.0, ps
    # rule (г): without a stash the dip kills some birthdays, with the whole needed stash none die, and a half
    # stash is never better than the whole one
    cc = cap_curve(resA, segs, step=6, keys=("q50x2",), log=lambda *a: None, name="A")
    by = {r["frac"]: r for r in cc}
    assert by[0.0]["dead"] > 0 and by[1.0]["dead"] == 0 and by[0.5]["dead"] >= by[1.0]["dead"], cc
    # the hour bracket: a leg whose minimum dips 300 below its close inside one hour needs more by the minimum
    hc = {"long": {"hour_epoch": [t0 + i * H for i in range(48)], "floating_close": [-100.0] * 48,
                   "floating_min": [-100.0] * 20 + [-400.0] + [-100.0] * 27, "margin_close": [10.0] * 48},
          "short": {"hour_epoch": [t0 + i * H for i in range(48)], "floating_close": [0.0] * 48,
                    "floating_min": [0.0] * 48, "margin_close": [0.0] * 48}}
    import t354_short_ladder as S
    lc = S.leg_of({"payload": {"hourly_curves": hc, "cycles": []}})
    lm = min_leg(hc, [])
    br = hour_bracket({"X": lc}, {"X": lm}, {"X": ["X"]})["X"]
    assert br[1] - br[0] >= 299.0, br
    # a clean run's stop-out record is a dict and is NOT a stop-out; a flagged one is
    assert not stopped_out({"outcome": {"stopped_out": False, "active_balance_at_breach": 1e7}})
    assert stopped_out({"outcome": {"stopped_out": True}}) and stopped_out(True) and not stopped_out(None)
    # the need must LIVE (cloud review 29.09, reproduced on the real Robo curves: need_of rounded the bisection's ALIVE
    # side to the nearest dollar and 22 of 38 windows then died at their own "need"): every tenth of a dollar of the
    # threshold, each need survives, and two dollars less does not
    for k in range(10):
        depth = 7000.05 + 0.1 * k
        toy = {"hours": [(t0 + i * H, -depth, 100.0) for i in range(48)], "cycles": [(t0 + 1, 1.0)]}
        nd_ = need_of({"X": toy}, t0, t0 + 48 * H)["need"]
        mach_ = _machine({"X": toy})
        assert mach_(None, nd_)["alive"] > 0 and not mach_(None, nd_ - 2.0)["alive"] > 0, (depth, nd_)
    # the broker block: the book's level for the duration, reset always - also when the body raises
    import t268_mutual_aid as M_
    real_terms = M_.broker_terms
    M_.broker_terms = lambda book, path=None: {"stop_out": 81.0, "x_over_c": 1.0}
    try:
        with broker("alfa") as tm_:
            assert tm_["x_over_c"] == 1.0 and STOP_OUT == 81.0 and _stop_out() == 81.0
        assert STOP_OUT is None
        try:
            with broker("alfa"):
                raise RuntimeError("body failed")
        except RuntimeError:
            pass
        assert STOP_OUT is None
    finally:
        M_.broker_terms = real_terms
    # the minimum leg joined by the book's hedge rule: two equal sides open at once pay X/C of one side (0.5 here),
    # not the additive sum of both (t268.joint_margin: the larger side minus (1 - X/C) of the smaller)
    hcx = {"long": {"hour_epoch": [t0 + i * H for i in range(4)], "floating_close": [-1.0] * 4, "floating_min": [-2.0] * 4,
                    "margin_close": [10.0] * 4},
           "short": {"hour_epoch": [t0 + i * H for i in range(4)], "floating_close": [-1.0] * 4, "floating_min": [-2.0] * 4,
                     "margin_close": [10.0] * 4}}
    assert min_leg(hcx, [])["hours"][0][2] == 20.0 and min_leg(hcx, [], 0.5)["hours"][0][2] == 5.0
    # crisis windows: a named period around A's dip removes the dip windows from the calm maximum
    cr = {"dip": (_d(t0 + 399 * day), _d(t0 + 431 * day))}
    assert boundaries(objA, cr)["без кризисов"] < 1000, boundaries(objA, cr)
    # cloud review of the fixes (29.09): 6.3 - a stop-out of 0 is a VALUE (a broker without one), not "not set"; 6.4 - ONE setter of
    # the global: nested blocks restore the level they found, also when the body raises
    import t268_mutual_aid as M0
    assert _stop_out() == M0.STOP_OUT_PCT
    with stop_out_level(0.0):
        assert _stop_out() == 0.0, "a stop-out of 0 was read as 'not set'"
        with stop_out_level(81.0):
            assert _stop_out() == 81.0
        assert _stop_out() == 0.0, "the inner block did not restore the level it found"
    assert _stop_out() == M0.STOP_OUT_PCT
    try:
        with stop_out_level(81.0):
            raise RuntimeError("boom")
    except RuntimeError:
        pass
    assert STOP_OUT is None and _stop_out() == M0.STOP_OUT_PCT, "an exception left the level set"
    # T-508: per-side curves and raw cycles keep both sides apart and stay JSON-clean
    import json as _json
    sd = sides_of({"long": {"hour_epoch": [3600, 7200], "floating_close": [-1.5, None], "margin_close": [2.0, 3.0]},
                   "short": {"hour_epoch": [3600], "floating_min": [-4.0]}})
    assert sd["long"]["hour_epoch"] == [3600, 7200] and sd["long"]["floating_close"] == [-1.5, None], sd
    assert sd["short"]["floating_min"] == [-4.0] and sd["short"]["floating_close"] == [], sd
    cr = cycles_raw([{"direction": 1, "levels": 3, "open_time": "2010-01-04T00:00:00", "close_time": dt.datetime(2010, 1, 5), "profit": 1.25,
                      "closed": True, "extra": 9}, None])
    assert len(cr) == 1 and cr[0]["close_time"] == "2010-01-05 00:00:00" and "extra" not in cr[0], cr
    _json.dumps({"sides": sd, "cycles_raw": cr})
    print("t485_reserve self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--books", default="robo,alfa")
    ap.add_argument("--step", type=int, default=STEP_MONTHS, help="months between window starts")
    ap.add_argument("--history-run", nargs=3, metavar=("SYM", "FROM", "TO"),
                    help="one continuous run on the Dukascopy history, saved to logs/t485_hist")
    ap.add_argument("--history-sub", default="", metavar="DIR", help="with --history-run: save into logs/t485_hist/DIR (a side directory the reports do not read as history)")
    ap.add_argument("--history", action="store_true", help="the report over the saved history runs")
    ap.add_argument("--stash", action="store_true", help="п.2 by the operator's scheme on the plank books")
    ap.add_argument("--caps", action="store_true", help="п.2(г): the stash cut to a fraction - how many die")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.history_run:
        run_history(*a.history_run, sub=a.history_sub)
        return 0
    if a.history:
        spec = HIST_BOOKS["история"]
        segs = load_history(spec["anchors"] + spec["outsiders"])
        # cloud review of the fixes (29.09, 6.2): the history book runs on the ROBO terms (the anchors' broker) and SAYS so; its
        # margin is the sum of the sides - the saved history runs keep no per-side margin, so the hedge rule cannot be applied
        # (the effect on the Robo anchors' need is 0.06% on the plank, T-488.1) - a DEBT of T-488 item 3, named in the header
        with broker("robo") as terms:
            res = book_report("история", segs, CRISES_HIST, step=a.step, books=HIST_BOOKS, split=HIST_SPLIT)
            have = "; ".join("%s: %s" % (s, ", ".join("%s..%s" % (_d(g["from"]), _d(g["to"])) for g in segs[s]))
                             for s in sorted(segs))
            have += "; " + terms_text(terms) + HIST_MARGIN_NOTE
            if a.stash:
                ps = stash_pass(res, segs, step=a.step)
                text = render_stash([res], [ps], have, history=True)
                io.open(OUT_STASH_HIST_TXT, "w", encoding="utf-8").write(text)
                io.open(OUT_STASH_HIST_JSON, "w", encoding="utf-8").write(json.dumps(ps, ensure_ascii=False, indent=1,
                                                                                    default=str))
                print(text)
                return 0
            text = render([res], have, step=a.step, crises=CRISES_HIST, history=True)
            io.open(OUT_HIST_TXT, "w", encoding="utf-8").write(text)
            io.open(OUT_HIST_JSON, "w", encoding="utf-8").write(json.dumps(res, ensure_ascii=False, indent=1, default=str))
            print(text)
            return 0
    import t268_mutual_aid as M
    if a.caps:
        rows, spans = [], []
        for b in [x.strip() for x in a.books.split(",") if x.strip()]:
            with broker(b) as terms:
                legs_all = M.load_legs(profile=b, margin_x_over_c=terms["x_over_c"])
                want = BOOKS[b]["anchors"] + BOOKS[b]["outsiders"]
                segs = segments({s: legs_all[s] for s in want if s in legs_all})
                t0, t1 = span(segs)
                spans.append("%s %s..%s, %s" % (b, _d(t0), _d(t1), terms_text(terms)))
                res = book_report(b, segs, CRISES_2226, step=a.step)
                rows += [dict(r, book=b) for r in cap_curve(res, segs, step=a.step)]
        text = render_caps(rows, "; ".join(spans))
        io.open(OUT_CAPS_TXT, "w", encoding="utf-8").write(text)
        io.open(OUT_CAPS_TXT.replace(".txt", ".json"), "w", encoding="utf-8").write(
            json.dumps(rows, ensure_ascii=False, indent=1, default=str))
        print(text)
        return 0
    if a.stash:
        results, passes, spans = [], [], []
        for b in [x.strip() for x in a.books.split(",") if x.strip()]:
            with broker(b) as terms:
                legs_all = M.load_legs(profile=b, margin_x_over_c=terms["x_over_c"])
                want = BOOKS[b]["anchors"] + BOOKS[b]["outsiders"]
                segs = segments({s: legs_all[s] for s in want if s in legs_all})
                t0, t1 = span(segs)
                spans.append("%s %s..%s, %s" % (b, _d(t0), _d(t1), terms_text(terms)))
                res = book_report(b, segs, CRISES_2226, step=a.step)
                results.append(res)
                passes.append(stash_pass(res, segs, step=a.step))
        text = render_stash(results, passes, "; ".join(spans))
        io.open(OUT_STASH_TXT, "w", encoding="utf-8").write(text)
        io.open(OUT_STASH_JSON, "w", encoding="utf-8").write(json.dumps(passes, ensure_ascii=False, indent=1,
                                                                       default=str))
        print(text)
        return 0
    results, spans = [], []
    for b in [x.strip() for x in a.books.split(",") if x.strip()]:
        with broker(b) as terms:
            legs_all = M.load_legs(profile=b, margin_x_over_c=terms["x_over_c"])
            want = BOOKS[b]["anchors"] + BOOKS[b]["outsiders"]
            segs = segments({s: legs_all[s] for s in want if s in legs_all})
            t0, t1 = span(segs)
            spans.append("%s %s..%s, %s" % (b, _d(t0), _d(t1), terms_text(terms)))
            results.append(book_report(b, segs, CRISES_2226, step=a.step,
                                       min_legs=plank_min_legs(b, want, terms["x_over_c"])))
    text = render(results, "; ".join(spans), step=a.step)
    io.open(OUT_TXT, "w", encoding="utf-8").write(text)
    io.open(OUT_JSON, "w", encoding="utf-8").write(json.dumps(results, ensure_ascii=False, indent=1, default=str))
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
