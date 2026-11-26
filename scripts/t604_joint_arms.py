"""T-604 (A6 of T-599): THE JOINT-FLOOR VIEW OF THE T-602 ARMS - do the single-leg verdicts survive on ONE account?

Every lever verdict of this project is single-leg (income over the leg's own piggy floor), but the capital the operator buys is the
JOINT floor (T-422.1: 44 percent below the sum of the single floors; 0.86 of it is set by 2024-08-05). T-602 left 21 champion legs on the
same tape and core, each with a control card and up to five arm cards (run_catalog/T514_POOL/<leg>/champion, lst2, lc4H, lc4F, lt7H, lt7F;
per-side hourly curves and cycles inside). Nothing is run here: no engine, no farm, no new card.

The joint account is built the way scripts/t508_floor_levers.py --portfolio builds it (the SUM of the legs on the union of their hours, a
leg carries its last floating and margin over an hour it has no row for, margins add, cycles pooled, the piggy machine t268 mode tp, the
floor by bisection on the machine) from legs built exactly as the single-leg verdict builds them (t514 adjusted_leg, cycles at their exact
close times). Against the joint control J0 (the 21 control cards) it compares
  ALL     every leg on its arm card at once (a leg without a card for the arm keeps its control)
  ONE(i)  only leg i on its arm card, the others on their controls
and prints, per variant, the joint income, the joint floor, the joint trades and the yearly ratio with the t514 verdict (tie band 2 percent),
next to the leg's own single-leg numbers. Three views: the lab one (leverage 500, margin additive) and the robo and alfa books
(scripts/t508_floor_levers.py BOOK: the book's leverage, hedge rule and stop-out).

    python -X utf8 scripts/t604_joint_arms.py --compute --books lab        # about 10 minutes a view, one core; writes logs/t604/<book>.json
    python -X utf8 scripts/t604_joint_arms.py --report --write docs/reports/T604_joint_arms.txt
    python -X utf8 scripts/t604_joint_arms.py --self-test
"""
import argparse
import bisect
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t354_short_ladder as S354  # noqa: E402
import t508_floor_levers as F  # noqa: E402
import t514_lever_tournament as T  # noqa: E402

ARMS = ("lst2", "lc4H", "lc4F", "lt7H", "lt7F")
BOOKS = {"lab": None, "robo": "robo", "alfa": "alfa"}
STORE = os.path.join(ROOT, "logs", "t604")
MOVE = 0.01                  # a substitution 'moves the joint floor' when the floor ratio differs from 1 by more than this


def median(v):
    v = sorted(v)
    n = len(v)
    if not n:
        return float("nan")
    return v[n // 2] if n % 2 else 0.5 * (v[n // 2 - 1] + v[n // 2])


# ---------------------------------------------------------------------------------------------------------------- legs

def card_path(sym, name):
    for ext in (".json.gz", ".json"):
        q = os.path.join(T.FARM_CATALOG, sym, name + ext)
        if os.path.exists(q):
            return q
    return None


def pool_legs(syms):
    """The legs that have a control card, in the given order."""
    return [s for s in syms if card_path(s, "champion")]


def load_legs(syms, names, a, b, books, log=print):
    """{book: {sym: {card name: leg}}}. One read of a card feeds every book view (the margin of a leg depends on the book, F.BOOK, at the time the leg is built)."""
    from python_bridge.catalog import cardfile
    out = {bk: {s: {} for s in syms} for bk in books}
    for s in syms:
        for name in names:
            q = card_path(s, name)
            if not q:
                continue
            doc = F._doc_of_card(cardfile.read_json(q), q)
            if doc is None:
                log("[T-604] %s %s: the card has no curves" % (s, name))
                continue
            for bk in books:
                F.BOOK = BOOKS[bk]
                try:
                    out[bk][s][name] = T.adjusted_leg(doc, a, b)
                finally:
                    F.BOOK = None
            del doc
    return out


def same_leg(l0, l1):
    """An arm card whose leg equals the control's in every hour and every cycle: the variant IS the joint control (no computation)."""
    return l0["cycles"] == l1["cycles"] and l0["hours"] == l1["hours"]


# ------------------------------------------------------------------------------------------------------------ the rows

def yearly_of(income, floor, years):
    """Income per year over the floor: the yearly ratio of the verdict (None without a floor)."""
    return (income / years) / floor if floor > 0 else None


def stop_out_of(book, terms_fn=None):
    """The stop-out level of a view: the lab's own 50, or the book's from the terminals' baseline (scripts/t268_mutual_aid.broker_terms: Robo 50, Alfa 81). terms_fn replaces broker_terms in the self-test."""
    import t268_mutual_aid as M
    if book == "lab":
        return float(M.STOP_OUT_PCT)
    return float((terms_fn or M.broker_terms)(book)["stop_out"])


def floor_at(leg, stop_out):
    """The piggy floor of a leg (or a joint leg) at ONE stop-out level, the level passed to the machine EXPLICITLY. scripts/t508_floor_levers.measure runs its book view inside `with t485_reserve.broker(BOOK)`, which sets a
    module global that scripts/t354_short_ladder.piggy_capital's default machine never reads, so Alfa's stop-out of 81 percent was silently the lab's 50 (found by the independent reader of T-604, 18.10: GBPCHF in the
    Alfa view 22 021 at 50 against 24 552 at 81; the joint control of 21 legs 64 970 against 77 044)."""
    import t268_mutual_aid as M
    return S354.piggy_capital(leg, machine=lambda _ignored, c: M.withdrawal_machine({"X": leg}, capital=c, mode="tp", stop_out_pct=stop_out))


def measure_of(leg, book, terms_fn=None):
    """income, floor, trades of a leg or of a joint leg in a view. The lab view IS scripts/t508_floor_levers.measure (the identity with the single-leg verdicts of t514); the book views take the same income and trades
    and the floor at the book's own stop-out (floor_at)."""
    if book == "lab":
        return F.measure(leg)
    if not leg["hours"]:
        return {"income": 0.0, "floor": 0.0, "trades": 0, "closed": 0.0, "terminal": 0.0}
    closed = sum(p for _t, p in leg["cycles"])
    terminal = leg["hours"][-1][1]
    return {"income": closed + terminal, "floor": floor_at(leg, stop_out_of(book, terms_fn)), "trades": len(leg["cycles"]), "closed": closed, "terminal": terminal}


def row_of(leg, years, book):
    """income (closed + the floating at the end), the piggy floor, trades, yearly ratio of ONE leg or of a joint leg."""
    m = measure_of(leg, book)
    return {"income": m["income"], "floor": m["floor"], "trades": m["trades"], "yearly": yearly_of(m["income"], m["floor"], years)}


def joint_row(legs, years, book):
    F.BOOK = BOOKS[book] if book in BOOKS else book
    try:
        j = F._joint_leg(legs)
    finally:
        F.BOOK = None
    m = measure_of(j, book)
    return {"income": m["income"], "floor": m["floor"], "trades": m["trades"], "yearly": yearly_of(m["income"], m["floor"], years)}


def ratio(x, y):
    return (x / y) if y else float("nan")


def analyse(legs, syms, arms, years, book, log=print):
    """One book view. legs = {sym: {card name: leg}}. Returns the joint control, the single controls and, per arm, the ALL variant and the ONE(i) rows."""
    ctl = {s: legs[s]["champion"] for s in syms}
    cache = {}

    def own(leg):                                   # the single-leg row of a leg, computed once (the legs stay alive for the whole call, so id() is stable)
        if id(leg) not in cache:
            cache[id(leg)] = row_of(leg, years, book)
        return cache[id(leg)]
    j0 = joint_row([ctl[s] for s in syms], years, book)
    single0 = {s: own(ctl[s]) for s in syms}
    res = {"book": book, "syms": list(syms), "years": years, "j0": j0, "single0": single0, "sum_floor0": sum(r["floor"] for r in single0.values()), "arms": {}}
    log("[T-604] %s: J0 income %.0f floor %.0f trades %d (sum of single floors %.0f)" % (book, j0["income"], j0["floor"], j0["trades"], res["sum_floor0"]))
    for arm in arms:
        al = {s: legs[s].get(arm) for s in syms}
        mixed = [al[s] if al[s] is not None else ctl[s] for s in syms]
        jall = joint_row(mixed, years, book)
        sum_floor_all = sum(own(x)["floor"] for x in mixed)
        rows = []
        for s in syms:
            if al[s] is None:
                rows.append({"sym": s, "card": False})
                continue
            sr = own(al[s])
            same = same_leg(ctl[s], al[s])
            jo = j0 if same else joint_row([al[s] if t == s else ctl[t] for t in syms], years, book)
            rows.append({"sym": s, "card": True, "same": same, "single": sr, "single_v": T.verdict(single0[s]["yearly"], sr["yearly"]),
                         "joint": jo, "joint_v": T.verdict(j0["yearly"], jo["yearly"])})
        res["arms"][arm] = {"all": jall, "all_v": T.verdict(j0["yearly"], jall["yearly"]), "sum_floor_all": sum_floor_all, "rows": rows}
        log("[T-604] %s %s: ALL floor x%.2f ratio verdict %s; %d ONE rows" % (book, arm, ratio(jall["floor"], j0["floor"]), res["arms"][arm]["all_v"], len(rows)))
    return res


def moves_floor(fr):
    """The substitution moves the joint floor when the floor ratio differs from 1 by more than MOVE (1 percent)."""
    return abs(fr - 1.0) > MOVE


def summary(res, arm):
    """Counts of one arm in one view: single and joint verdicts, floor movers, income-only legs, the transfer of the single-leg verdict."""
    a = res["arms"][arm]
    j0 = res["j0"]
    rows = [r for r in a["rows"] if r["card"]]
    diff = [r for r in rows if not r["same"]]
    cnt = lambda key, rs: {w: sum(1 for r in rs if r[key] == w) for w in ("win", "loss", "tie")}          # noqa: E731
    out = {"cards": len(rows), "differ": len(diff), "single": cnt("single_v", rows), "joint": cnt("joint_v", rows)}
    out["moved"] = sum(1 for r in diff if moves_floor(ratio(r["joint"]["floor"], j0["floor"])))
    out["income_only"] = sum(1 for r in diff if not moves_floor(ratio(r["joint"]["floor"], j0["floor"])) and r["joint"]["income"] != j0["income"])
    lost = [r for r in rows if r["single_v"] == "loss"]
    won = [r for r in rows if r["single_v"] == "win"]
    out["lost_n"], out["lost_to_tie_or_win"] = len(lost), sum(1 for r in lost if r["joint_v"] in ("tie", "win"))
    out["won_n"], out["won_to_tie_or_loss"] = len(won), sum(1 for r in won if r["joint_v"] in ("tie", "loss"))
    return out


# -------------------------------------------------------------------------------------------------- where the floor is made

def floating_at(leg, epoch):
    """The leg's summed floating at the last hour row at or before `epoch` (0.0 before its first row): the carry rule of the joint account."""
    eps = [h[0] for h in leg["hours"]]
    i = bisect.bisect_right(eps, epoch) - 1
    return leg["hours"][i][1] if i >= 0 else 0.0


def worst_of(legs):
    """(epoch, floating) of the lowest hour of the joint account of these legs."""
    j = F._joint_leg(legs)
    h = min(j["hours"], key=lambda x: x[1])
    return h[0], h[1]


def events_of(legs, n=4, gap_days=30):
    """The n lowest SEPARATE events of the joint account: the lowest hours, taken in order of depth, each at least gap_days away from every event already taken."""
    j = F._joint_leg(legs)
    taken = []
    for e, fl, _mg in sorted(j["hours"], key=lambda h: h[1]):
        if all(abs(e - te) >= gap_days * 86400 for te, _tf in taken):
            taken.append((e, fl))
            if len(taken) == n:
                break
    return taken


def explain(legs, syms, arms):
    """Where the joint floor is made: the lowest joint hour of J0 and of every ALL variant, and what each arm does to the legs' floating AT J0's lowest hour."""
    ctl = {s: legs[s]["champion"] for s in syms}
    e0, f0 = worst_of([ctl[s] for s in syms])
    out = {"j0": {"epoch": e0, "floating": f0, "legs": {s: floating_at(ctl[s], e0) for s in syms}, "events": events_of([ctl[s] for s in syms])}, "arms": {}}
    for arm in arms:
        mixed = {s: (legs[s][arm] if legs[s].get(arm) is not None else ctl[s]) for s in syms}
        ea, fa = worst_of([mixed[s] for s in syms])
        out["arms"][arm] = {"epoch": ea, "floating": fa, "at_j0": {s: floating_at(mixed[s], e0) for s in syms}, "events": events_of([mixed[s] for s in syms])}
    return out


def render_explain(ex, arms, book):
    day = lambda e: time.strftime("%Y-%m-%d %H:%M", time.gmtime(e))          # noqa: E731
    L = ["WHERE THE JOINT FLOOR IS MADE (%s view): the lowest hour of the joint account" % book,
         "J0: the lowest joint floating is %.0f at %s UTC" % (ex["j0"]["floating"], day(ex["j0"]["epoch"]))]
    legs = sorted(ex["j0"]["legs"].items(), key=lambda kv: kv[1])
    L.append("  the legs at that hour, control floating, lowest first: %s (all %d legs sum to %.0f)" % (", ".join("%s %.0f" % kv for kv in legs[:8]), len(legs), sum(v for _k, v in legs)))
    ev = lambda es: "; ".join("%s %.0f" % (day(e)[:10], f) for e, f in es)          # noqa: E731
    L.append("  the lowest SEPARATE events (at least 30 days apart), J0: %s" % ev(ex["j0"].get("events", [])))
    for arm in arms:
        a = ex["arms"][arm]
        L.append("  ... %s ALL variant: %s" % (arm, ev(a.get("events", []))))
    for arm in arms:
        a = ex["arms"][arm]
        d = {s: a["at_j0"][s] - ex["j0"]["legs"][s] for s in a["at_j0"]}
        moved = sorted(((s, v) for s, v in d.items() if v != 0.0), key=lambda kv: kv[1])
        L.append("%-5s ALL variant: its own lowest joint floating %.0f at %s UTC; at J0's lowest hour the arm changes the legs' floating by %.0f in total: %s" % (
            arm, a["floating"], day(a["epoch"]), sum(d.values()), ", ".join("%s %+.0f" % kv for kv in moved)[:700] or "no leg changes"))
    return "\n".join(L)


def prefix_analysis(legs, syms, arms, a, cuts, book):
    """The joint account on the PREFIX windows [a, cut): an exact prefix of the same runs (a run that ended at the cut has the same trajectory up to it; the cycles still open at the cut
    count as the floating at the cut, the liquidation income of the project). Per cut: J0 and the ALL variant of every arm with the verdict against J0 on that window."""
    out = []
    for cut in cuts:
        yrs = (cut - a) / F._YEAR
        ctl = [F._cut(legs[s]["champion"], a, cut) for s in syms]
        j0 = joint_row(ctl, yrs, book)
        row = {"cut": cut, "years": yrs, "j0": j0, "arms": {}}
        for arm in arms:
            mixed = [F._cut(legs[s][arm] if legs[s].get(arm) is not None else legs[s]["champion"], a, cut) for s in syms]
            g = joint_row(mixed, yrs, book)
            row["arms"][arm] = {"joint": g, "verdict": T.verdict(j0["yearly"], g["yearly"])}
        out.append(row)
    return out


def render_prefix(rows, arms, book):
    day = lambda e: time.strftime("%Y-%m-%d", time.gmtime(e))          # noqa: E731
    L = ["PREFIX WINDOWS (%s view): the same legs on [2022-06-01, cut), an exact prefix of the same runs; income = closed + the floating at the cut" % book]
    for r in rows:
        j0 = r["j0"]
        L.append("cut %s (%.2f years): J0 income %.0f | joint floor %.0f | trades %d | yearly ratio %s" % (day(r["cut"]), r["years"], j0["income"], j0["floor"], j0["trades"], fmt(j0["yearly"])))
        L.append("  %-5s %9s %8s %8s %8s  %s" % ("arm", "income x", "floor x", "trades x", "ratio x", "verdict"))
        for arm in arms:
            g = r["arms"][arm]["joint"]
            L.append("  %-5s %9.3f %8.3f %8.3f %8.3f  %s" % (arm, ratio(g["income"], j0["income"]), ratio(g["floor"], j0["floor"]), ratio(g["trades"], j0["trades"]),
                                                          ratio(g["yearly"] or float("nan"), j0["yearly"] or float("nan")), r["arms"][arm]["verdict"] or "-"))
    return "\n".join(L)


# ----------------------------------------------------------------------------------------------------------- the report

def fmt(x, nd=2):
    return "-" if x is None or x != x else ("%.*f" % (nd, x))


def render(results, arms):
    L = []
    for bk, res in results.items():
        j0 = res["j0"]
        L.append("VIEW %s: %d legs, %.2f years" % (bk, len(res["syms"]), res["years"]))
        L.append("joint control J0: income %.0f | joint floor %.0f | trades %d | yearly ratio %s | sum of the single floors %.0f (joint / sum %.2f)" % (
            j0["income"], j0["floor"], j0["trades"], fmt(j0["yearly"]), res["sum_floor0"], ratio(j0["floor"], res["sum_floor0"])))
        L.append("")
        L.append("ALL AT ONCE (every leg on its arm card; a leg without a card keeps its control)")
        L.append("%-5s %8s %8s %7s %7s %8s %7s %6s  %s" % ("arm", "income", "floor", "floor x", "trades", "yearly", "ratio x", "joint/sum", "verdict"))
        for arm in arms:
            a = res["arms"][arm]
            g = a["all"]
            L.append("%-5s %8.0f %8.0f %7.2f %7.3f %8s %7.2f %6.2f  %s" % (arm, g["income"], g["floor"], ratio(g["floor"], j0["floor"]), ratio(g["trades"], j0["trades"]), fmt(g["yearly"]),
                                                                        ratio(g["yearly"] or float("nan"), j0["yearly"] or float("nan")), ratio(g["floor"], a["sum_floor_all"]), a["all_v"] or "-"))
        L.append("")
        for arm in arms:
            a = res["arms"][arm]
            L.append("ONE AT A TIME, arm %s (leg i on the arm, the others on their controls)" % arm)
            L.append("%-7s %-9s %6s %-6s | %7s %8s %7s %7s %-6s  %s" % ("leg", "card", "own fl x", "own v", "joint fl x", "d income", "trades x", "ratio x", "joint v", "note"))
            for r in a["rows"]:
                if not r["card"]:
                    L.append("%-7s no card" % r["sym"])
                    continue
                if r["same"]:
                    L.append("%-7s %-9s %6s %-6s | the card equals the control: the joint account is J0" % (r["sym"], "same", "1.00", r["single_v"]))
                    continue
                jo, sr, s0 = r["joint"], r["single"], res["single0"][r["sym"]]
                fr = ratio(jo["floor"], j0["floor"])
                note = ("moves the joint floor" if moves_floor(fr) else "joint floor within 1 percent")
                L.append("%-7s %-9s %6.2f %-6s | %7.3f %8.0f %7.3f %7.2f %-6s  %s" % (r["sym"], "arm", ratio(sr["floor"], s0["floor"]), r["single_v"] or "-", fr, jo["income"] - j0["income"], ratio(jo["trades"], j0["trades"]),
                                                                                     ratio(jo["yearly"] or float("nan"), j0["yearly"] or float("nan")), r["joint_v"] or "-", note))
            s = summary(res, arm)
            L.append("%-5s cards %d (differ from the control on %d) | single-leg won/lost/tied %d/%d/%d | joint won/lost/tied %d/%d/%d | moves the joint floor on %d | floor within 1 percent and income changed on %d | "
                     "single LOST %d -> joint tie or win %d | single WON %d -> joint tie or loss %d" % (
                         arm, s["cards"], s["differ"], s["single"]["win"], s["single"]["loss"], s["single"]["tie"], s["joint"]["win"], s["joint"]["loss"], s["joint"]["tie"], s["moved"],
                         s["income_only"], s["lost_n"], s["lost_to_tie_or_win"], s["won_n"], s["won_to_tie_or_loss"]))
            L.append("")
    return "\n".join(L)


def _coincidence_note(arms) -> str:
    """The sentence about arms that are the same run. T-606 reader (18.10): the 'five arms lc4H / lt7H / lc4F / lt7F' text had been pasted from T-604 into a report whose arms are other ones."""
    if "lc4H" in arms:
        return ("The five arms are not five independent trials: where mult_start is 7 or above lc4H and lt7H (lc4F and lt7F) are the same run, and a card equal to the control counts as a tie. ")
    return ("The arms are not independent trials: a card equal to the control (or to another arm) on a leg is the same run there and counts as a tie, and a leg's arms often share one card "
            "(the reader of T-606 found six identical cards on USDCAD: champion, champion_core1001, noop, cap, gF, gH). ")


def header(books, arms, syms, title=None):
    return ((title or "T-604: THE JOINT-FLOOR VIEW OF THE T-602 ARMS") + ", %d champion legs on one account (%s)\n"
            "ПРОИСХОЖДЕНИЕ: written %s (by date) by `python -X utf8 scripts/t604_joint_arms.py --report ...` from logs/t604/<view>.json, which `--compute` wrote from the cards in run_catalog/T514_POOL/<leg> "
            "(champion = the control, %s = the arms; gitignored, every number below is written out). Legs: %s. Joint account = the SUM of the per-leg runs "
            "(scripts/t508_floor_levers.py _joint_leg: the union of the legs' hours, a leg carries its last floating and margin over an hour it has no row for, margins add, cycles pooled), "
            "floor = the piggy machine t268 mode tp by bisection on the HOUR-CLOSE floating and margin (the project's floor convention; the intra-hour minima are deeper and are not used), income = closed + the floating at the end, "
            "verdict = t514 verdict() on the yearly ratio, tie band 2 percent. The book views apply the book's margin rule (leverage, hedge rule) AND its stop-out (Robo 50, Alfa 81; the first edition of the Alfa view ran the machine at 50: the independent reader found it and the view was recomputed). "
            "In the ONE tables a leg is a small part of the account (on average 1/%d of it, but its share of the income and of the hour that makes the floor varies a great deal), so a substitution is often a tie: read the all-at-once table first. "
            "%s"
            "The WHERE-THE-FLOOR-IS-MADE and PREFIX sections are computed for the lab view only. "
            "ГРАНИЦА КОРПУСА: a SUM of per-leg runs has no cross-symbol margin gate or shared timers (the same limit as T-422.1); the floor of the joint control is made at ONE event (2024-08-05) and the tape has only a handful of others "
            "(the WHERE section lists them; under some arms the floor is made at another one).\n"
            % (len(syms), ", ".join(books), time.strftime("%d.%m.%Y %H:%M"), ", ".join(arms), ", ".join(syms), len(syms), _coincidence_note(arms)))


# ------------------------------------------------------------------------------------------------------------ the driver

def compute(books, arms, log=print, legs_only=None, tag=""):
    syms = pool_legs(sorted(os.listdir(T.FARM_CATALOG)))
    if legs_only:
        syms = [s for s in syms if s in legs_only]
    a, b = F._ep(T.OURS[0]), F._ep(T.OURS[1])
    years = (b - a) / F._YEAR
    os.makedirs(STORE, exist_ok=True)
    t0 = time.time()
    legs = load_legs(syms, ("champion",) + tuple(arms), a, b, books, log)
    log("[T-604] %d legs, cards loaded in %.0f s" % (len(syms), time.time() - t0))
    for bk in books:
        t1 = time.time()
        res = analyse(legs[bk], syms, arms, years, bk, log)
        with open(os.path.join(STORE, "%s%s.json" % (bk, tag)), "w", encoding="utf-8") as fh:
            json.dump(res, fh, sort_keys=True)
        log("[T-604] view %s done in %.0f s" % (bk, time.time() - t1))
    return 0


def compute_explain(books, arms, log=print, legs_only=None, tag=""):
    syms = pool_legs(sorted(os.listdir(T.FARM_CATALOG)))
    if legs_only:
        syms = [s for s in syms if s in legs_only]
    a, b = F._ep(T.OURS[0]), F._ep(T.OURS[1])
    os.makedirs(STORE, exist_ok=True)
    legs = load_legs(syms, ("champion",) + tuple(arms), a, b, books, log)
    for bk in books:
        ex = explain(legs[bk], syms, arms)
        with open(os.path.join(STORE, "explain_%s%s.json" % (bk, tag)), "w", encoding="utf-8") as fh:
            json.dump(ex, fh, sort_keys=True)
        log("[T-604] explain %s: J0 lowest joint floating %.0f at epoch %d" % (bk, ex["j0"]["floating"], ex["j0"]["epoch"]))
    return 0


def compute_prefix(books, arms, cuts, log=print, legs_only=None, tag=""):
    syms = pool_legs(sorted(os.listdir(T.FARM_CATALOG)))
    if legs_only:
        syms = [s for s in syms if s in legs_only]
    a, b = F._ep(T.OURS[0]), F._ep(T.OURS[1])
    os.makedirs(STORE, exist_ok=True)
    legs = load_legs(syms, ("champion",) + tuple(arms), a, b, books, log)
    epochs = [F._ep(c) for c in cuts]
    for bk in books:
        rows = prefix_analysis(legs[bk], syms, arms, a, epochs, bk)
        with open(os.path.join(STORE, "prefix_%s%s.json" % (bk, tag)), "w", encoding="utf-8") as fh:
            json.dump(rows, fh, sort_keys=True)
        log("[T-604] prefix %s: %d cuts" % (bk, len(rows)))
    return 0


def report(books, arms, write=None, tag="", title=None):
    results = {}
    for bk in books:
        p = os.path.join(STORE, "%s%s.json" % (bk, tag))
        with open(p, encoding="utf-8") as fh:
            results[bk] = json.load(fh)
    syms = next(iter(results.values()))["syms"]
    text = header(books, arms, syms, title) + "\n" + render(results, arms)
    for bk in books:
        pe = os.path.join(STORE, "explain_%s%s.json" % (bk, tag))
        if os.path.exists(pe):
            with open(pe, encoding="utf-8") as fh:
                text += "\n" + render_explain(json.load(fh), arms, bk) + "\n"
    for bk in books:
        pp = os.path.join(STORE, "prefix_%s%s.json" % (bk, tag))
        if os.path.exists(pp):
            with open(pp, encoding="utf-8") as fh:
                text += "\n" + render_prefix(json.load(fh), arms, bk) + "\n"
    print(text)
    if write:
        with open(write, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text + "\n")
    return 0


def self_test():
    # synthetic legs: hours (epoch, floating, margin), cycles (epoch, profit); the real piggy machine runs on them
    def leg(dip_at, depth, n=400, profit=2.0, every=10, margin=100.0):          # a margin above zero: the machine dies only when equity falls below half the margin
        hours = [(3600 * i, (-depth if i == dip_at else 0.0), margin) for i in range(n)]
        cycles = [(3600 * i + 1, profit) for i in range(every, n, every)]
        return {"hours": hours, "cycles": cycles}
    years = 400 * 3600 / F._YEAR
    a, b = leg(50, 1000.0), leg(300, 1000.0)
    ra, rb = row_of(a, years, "lab"), row_of(b, years, "lab")
    assert ra["floor"] > 0 and abs(ra["floor"] - rb["floor"]) < 1e-6 * ra["floor"] + 1.0, (ra, rb)
    # the stop-out is a parameter of the floor: a margin of 100 and a dip of 1000 need 1000 + 0.5 x 100 at 50 and 1000 + 0.81 x 100 at 81
    f50, f81 = floor_at(a, 50.0), floor_at(a, 81.0)
    assert 1049.0 < f50 < 1051.5 and 1080.0 < f81 < 1082.5, (f50, f81)
    ml = measure_of(a, "lab")
    assert ml == F.measure(a) and abs(ml["floor"] - f50) < 1.0, (ml, f50)
    assert stop_out_of("lab") == 50.0
    fake = lambda b: {"stop_out": {"alfa": 81.0, "robo": 50.0}[b]}          # the terminals' baseline, injected so that the test needs no file
    assert stop_out_of("alfa", fake) == 81.0 and stop_out_of("robo", fake) == 50.0 and stop_out_of("lab", fake) == 50.0
    mr, ma = measure_of(a, "robo", fake), measure_of(a, "alfa", fake)
    assert abs(mr["floor"] - f50) < 1.0 and abs(ma["floor"] - f81) < 1.0 and mr["income"] == ml["income"] == ma["income"] and mr["trades"] == ml["trades"] == ma["trades"], (mr, ma, ml)
    a_end = {"hours": a["hours"][:-1] + [(a["hours"][-1][0], -7.0, 100.0)], "cycles": a["cycles"]}          # a nonzero floating at the last hour: the end mark counts
    assert measure_of(a_end, "alfa", fake)["income"] == F.measure(a_end)["income"] == ml["income"] - 7.0, (measure_of(a_end, "alfa", fake), F.measure(a_end))
    if os.path.exists(os.path.join(ROOT, "docs", "reports", "broker_account_probe.json")):          # the real baseline, when the tree has it: Alfa 81, Robo 50; the rows use it
        assert stop_out_of("alfa") == 81.0 and stop_out_of("robo") == 50.0
        assert row_of(a, years, "alfa")["floor"] == measure_of(a, "alfa")["floor"] and abs(joint_row([a], years, "alfa")["floor"] - f81) < 1.0, "rows and joint rows use the book's floor"
    assert measure_of({"hours": [], "cycles": []}, "alfa") == {"income": 0.0, "floor": 0.0, "trades": 0, "closed": 0.0, "terminal": 0.0}
    # identity: the joint account of ONE leg is that leg
    j1 = joint_row([a], years, "lab")
    assert (j1["income"], j1["floor"], j1["trades"]) == (ra["income"], ra["floor"], ra["trades"]), (j1, ra)
    assert yearly_of(10.0, 5.0, 2.0) == 1.0 and yearly_of(1.0, 0.0, 1.0) is None and yearly_of(1.0, -3.0, 1.0) is None
    assert abs(ra["yearly"] - (ra["income"] / years) / ra["floor"]) < 1e-9, ra
    # incomes add up on a common hour grid, trades pool
    jab = joint_row([a, b], years, "lab")
    assert abs(jab["income"] - (ra["income"] + rb["income"])) < 1e-9 and jab["trades"] == ra["trades"] + rb["trades"], (jab, ra, rb)
    # dips at different hours: the joint floor is below the sum of the floors; dips at the same hour: about the sum
    assert jab["floor"] < 0.75 * (ra["floor"] + rb["floor"]), (jab["floor"], ra["floor"], rb["floor"])
    c = leg(50, 1000.0)
    jac = joint_row([a, c], years, "lab")
    assert jac["floor"] > 0.9 * (ra["floor"] + row_of(c, years, "lab")["floor"]), jac
    # the substitution of leg i: the replaced list differs from the control list in that place only
    deep = leg(300, 3000.0)
    syms = ["A", "B"]
    b3 = leg(300, 1500.0)
    legs = {"A": {"champion": a, "x": a}, "B": {"champion": b3, "x": deep}}
    res = analyse(legs, syms, ("x",), years, "lab", log=lambda m: None)
    assert res["single0"]["B"]["floor"] == row_of(b3, years, "lab")["floor"] and res["single0"]["B"]["floor"] != res["single0"]["A"]["floor"], "each single control is its own leg"
    rows = {r["sym"]: r for r in res["arms"]["x"]["rows"]}
    assert rows["A"]["same"] and rows["A"]["joint"] is res["j0"], "a card equal to the control is the joint control"
    assert not rows["B"]["same"] and rows["B"]["joint"]["floor"] > res["j0"]["floor"], rows["B"]
    allj = res["arms"]["x"]["all"]
    assert abs(allj["floor"] - joint_row([a, deep], years, "lab")["floor"]) < 1e-9, "ALL = every leg on its arm"
    one_b = joint_row([a, deep], years, "lab")
    assert abs(rows["B"]["joint"]["floor"] - one_b["floor"]) < 1e-9, "ONE(B) = A on its control, B on the arm"
    assert abs(res["arms"]["x"]["sum_floor_all"] - (row_of(a, years, "lab")["floor"] + row_of(deep, years, "lab")["floor"])) < 1e-9, "the sum of the single floors of the ALL variant"
    txt = render({"lab": res}, ("x",))
    assert "VIEW lab" in txt and "ONE AT A TIME, arm x" in txt and "the card equals the control" in txt and "moves the joint floor" in txt, txt
    # a leg without a card keeps its control in ALL and has no ONE row
    legs2 = {"A": {"champion": a}, "B": {"champion": b3, "x": deep}}
    res2 = analyse(legs2, syms, ("x",), years, "lab", log=lambda m: None)
    assert res2["arms"]["x"]["rows"][0] == {"sym": "A", "card": False} and abs(res2["arms"]["x"]["all"]["floor"] - one_b["floor"]) < 1e-9
    # verdicts and the floor mover threshold
    assert T.verdict(1.0, 1.0) == "tie" and T.verdict(1.0, 1.5) == "win" and T.verdict(1.5, 1.0) == "loss"
    assert moves_floor(1.011) and moves_floor(0.989) and not moves_floor(1.0) and not moves_floor(1.009) and not moves_floor(0.991)
    # the summary counts: transfer of the single-leg verdict
    j0 = {"income": 100.0, "floor": 50.0, "trades": 10, "yearly": 1.0}
    def r(sym, sv, jv, jf, ji, same=False):
        return {"sym": sym, "card": True, "same": same, "single": {"floor": 1}, "single_v": sv, "joint": {"income": ji, "floor": jf, "trades": 10, "yearly": 1.0}, "joint_v": jv}
    fake = {"j0": j0, "arms": {"q": {"rows": [r("A", "loss", "tie", 50.0, 120.0), r("B", "loss", "loss", 80.0, 130.0), r("C", "win", "tie", 50.0, 100.0), r("D", "win", "win", 51.0, 140.0),
                                            r("E", "tie", "tie", 50.0, 100.0, same=True), {"sym": "F", "card": False}]}}}
    s = summary(fake, "q")
    assert (s["cards"], s["differ"]) == (5, 4), s
    assert s["single"] == {"win": 2, "loss": 2, "tie": 1} and s["joint"] == {"win": 1, "loss": 1, "tie": 3}, s
    assert s["moved"] == 2 and s["income_only"] == 1, s              # B (+60 percent) and D (+2 percent) move the floor; A changes income alone; C and E change nothing
    assert (s["lost_n"], s["lost_to_tie_or_win"], s["won_n"], s["won_to_tie_or_loss"]) == (2, 1, 2, 1), s
    assert median([3, 1, 2]) == 2 and median([4, 1, 3, 2]) == 2.5
    assert ratio(1.0, 0) != ratio(1.0, 0) and ratio(3.0, 2.0) == 1.5
    # where the floor is made: the lowest hour, the carry rule, the arm's change at J0's lowest hour
    assert floating_at(a, 50 * 3600) == -1000.0 and floating_at(a, 50 * 3600 - 1) == 0.0 and floating_at(a, 50 * 3600 + 1) == -1000.0 and floating_at(a, -5) == 0.0, "the last row at or before the epoch"
    ev2 = events_of([a, b3], n=2, gap_days=1)
    assert ev2 == [(300 * 3600, -1500.0), (50 * 3600, -1000.0)], ev2
    ev3 = events_of([a, b3], n=4, gap_days=30)
    assert ev3 == [(300 * 3600, -1500.0)], "two dips closer than the gap are one event"
    assert len(events_of([a, b3], n=2, gap_days=20)) == 1 and len(events_of([a, b3], n=2, gap_days=10)) == 2, "the dips are 10.4 days apart: a 20-day gap merges them, a 10-day gap does not"
    assert events_of([a], n=1)[0] == (50 * 3600, -1000.0) and len(events_of([a, b3], n=2, gap_days=1)) == 2, "n limits the list"
    # prefix windows: a cut before a dip does not see it, a cut after it does; the years are those of the prefix
    deep_a = {"hours": [(e, (-3000.0 if e == 300 * 3600 else f), m) for e, f, m in a["hours"]], "cycles": a["cycles"]}          # leg A with one more dip, at hour 300
    pl = {"A": {"champion": a, "x": deep_a}, "B": {"champion": b3, "x": b3}}
    pre = prefix_analysis(pl, ["A", "B"], ("x",), 0, [100 * 3600, 400 * 3600], "lab")
    assert abs(pre[0]["years"] - 100 * 3600 / F._YEAR) < 1e-12 and abs(pre[1]["years"] - 400 * 3600 / F._YEAR) < 1e-12, pre
    assert 1050.0 < pre[0]["j0"]["floor"] < 1150.0 and 1550.0 < pre[1]["j0"]["floor"] < 1650.0, "the short prefix sees the dip of 1000 only, the long one the dip of 1500 too"
    assert pre[0]["j0"]["trades"] < pre[1]["j0"]["trades"], "the later prefix holds more cycles"
    assert abs(pre[0]["arms"]["x"]["joint"]["floor"] - pre[0]["j0"]["floor"]) < 1e-9 and pre[0]["arms"]["x"]["verdict"] == "tie", "the arm's extra dip lies after the short cut: the same account"
    assert pre[1]["arms"]["x"]["joint"]["floor"] > pre[1]["j0"]["floor"] * 2.5 and pre[1]["arms"]["x"]["verdict"] == "loss", "on the long prefix the arm's dip adds up with the other leg's"
    ptxt = render_prefix(pre, ("x",), "lab")
    assert "PREFIX WINDOWS" in ptxt and "cut 1970-01-05" in ptxt and "cut 1970-01-17" in ptxt, ptxt
    first = {"hours": [(0, -7.0, 1.0), (3600, -3.0, 1.0)], "cycles": []}
    assert floating_at(first, 0) == -7.0 and floating_at(first, 3599) == -7.0 and floating_at(first, 3600) == -3.0 and floating_at(first, 10 ** 9) == -3.0, "the first row counts from its own epoch"
    assert worst_of([a, b3]) == (300 * 3600, -1500.0), worst_of([a, b3])
    ex = explain({"A": {"champion": a, "x": a}, "B": {"champion": b3, "x": deep}}, ["A", "B"], ("x",))
    assert ex["j0"]["epoch"] == 300 * 3600 and ex["j0"]["floating"] == -1500.0 and ex["j0"]["legs"] == {"A": 0.0, "B": -1500.0}, ex["j0"]
    assert ex["arms"]["x"]["floating"] == -3000.0 and ex["arms"]["x"]["at_j0"] == {"A": 0.0, "B": -3000.0}, ex["arms"]["x"]
    ex2 = explain({"A": {"champion": a}, "B": {"champion": b3, "x": deep}}, ["A", "B"], ("x",))
    assert ex2["arms"]["x"]["at_j0"]["A"] == 0.0 and ex2["arms"]["x"]["floating"] == -3000.0, "a leg without a card keeps its control"
    text = render_explain(ex, ("x",), "lab")
    assert "1970-01-13 12:00 UTC" in text and "B -1500" in text and "B -1500" in text.split("changes the legs")[1], text
    assert "A +0" not in text and "A -0" not in text, "a leg the arm does not move is not listed"
    assert "SEPARATE events" in text and "1970-01-13 -1500" in text and "... x ALL variant: 1970-01-13 -3000" in text, text
    assert header(["lab"], ["x"], ["A"]).startswith("T-604: THE JOINT-FLOOR VIEW OF THE T-602 ARMS, 1 champion legs") and header(["lab"], ["x"], ["A"], "T-606: OTHER").startswith("T-606: OTHER, 1 champion legs"), "the report title"
    print("t604_joint_arms self-test: OK (joint of one leg is the leg, incomes add, different dips diversify and equal dips do not, the substitution replaces one leg only, a missing card keeps the control, verdict and floor-mover bands, transfer counts)")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--compute", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--explain", action="store_true", help="the lowest hour of the joint account of J0 and of every ALL variant (writes logs/t604/explain_<view>.json, which --report then prints)")
    ap.add_argument("--prefix", default="", help="comma-separated cut dates: the joint account on the prefix windows [2022-06-01, cut) (writes logs/t604/prefix_<view>.json, which --report then prints)")
    ap.add_argument("--books", default="lab,robo,alfa")
    ap.add_argument("--arms", default=",".join(ARMS))
    ap.add_argument("--write", metavar="PATH")
    ap.add_argument("--legs", default="", help="only these legs (a mini-run); give --tag as well so that the full result is not overwritten")
    ap.add_argument("--tag", default="", help="suffix of the result file logs/t604/<view><tag>.json")
    ap.add_argument("--title", default=None, help="the first line of the report (default: the T-604 title)")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    books = [x for x in a.books.split(",") if x]
    arms = [x for x in a.arms.split(",") if x]
    bad = [x for x in books if x not in BOOKS]
    if bad:
        raise SystemExit("unknown views %s (lab, robo, alfa)" % bad)
    if a.legs and not a.tag:
        raise SystemExit("--legs needs --tag: a subset result must not overwrite the full one")
    if a.explain:
        return compute_explain(books, arms, legs_only=[x for x in a.legs.split(",") if x], tag=a.tag)
    if a.prefix:
        return compute_prefix(books, arms, [x for x in a.prefix.split(",") if x], legs_only=[x for x in a.legs.split(",") if x], tag=a.tag)
    if a.compute:
        return compute(books, arms, legs_only=[x for x in a.legs.split(",") if x], tag=a.tag)
    if a.report:
        return report(books, arms, a.write, tag=a.tag, title=a.title)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
