# -*- coding: utf-8 -*-
"""T-508: THE FLOOR AS A PROPERTY OF A PAIR, on the long Dukascopy history (the new ticks), by era.

Target (operator, 30.09): the ratio of the floor to the profit close to 1:1 or better, i.e. a YEARLY income/floor of about 1.0
and more. On the 4-year tape four legs are there (AUDCAD, USDJPY, EURUSD, GBPCAD), six are 1.7-4 times short of it. The floor is
set by ONE event, and the 14 years of Dukascopy hold six to eight of them where 2022-2026 holds one or two, so the target has to
be judged by ERA, with the crises inside the run.

What this instrument reads: the saved history runs of scripts/t485_reserve.py (logs/t485_hist/<SYM>_<from>_<to>.json.gz, one
continuous run of the pair's champion, deposit 1e7, no stop-out), which since 30.09 keep the PER-SIDE hourly curves and the raw
cycles next to the summed leg. A run of a lever ARM (the champion with one config field changed, t485_reserve.run_history with
config_patch) sits in logs/t485_hist/arms/ and is read the same way.

    python -X utf8 scripts/t508_floor_levers.py --structure              # pair x era: floor, income, yearly income/floor, sides, floor episode
    python -X utf8 scripts/t508_floor_levers.py --structure --write docs/reports/T508_structure.txt
    python -X utf8 scripts/t508_floor_levers.py --arm USDCAD nosell 2012-01-01 2013-01-01   # ONE lever arm on a window (the mini-run form)
    python -X utf8 scripts/t508_floor_levers.py --eras --symbols USDJPY,NZDUSD   # pair x era x direction of the side lots, the rank pre-check between eras, rules judged forward and backward
    python -X utf8 scripts/t508_floor_levers.py --pairs --symbols NZDUSD,EURCAD,...   # pair x era base and best direction, rank transfer of the PAIRS between eras
    python -X utf8 scripts/t508_floor_levers.py --verdicts --symbols NZDUSD,EURCAD,GBPCAD,NZDCHF,GBPCHF,USDJPY,USDCAD   # the predictions (a)-(e) of T-508 against the numbers
    python -X utf8 scripts/t508_floor_levers.py --common-runs early --symbols GBPCHF,NZDUSD,USDCAD,USDJPY   # clean-started runs of the portfolio's common window (side dir logs/t485_hist/common)
    python -X utf8 scripts/t508_floor_levers.py --all --symbols NZDUSD,EURCAD,GBPCAD,NZDCHF,GBPCHF,USDJPY,USDCAD [--write DIR]   # every report below into docs/reports/T508_*_duka.txt
    python -X utf8 scripts/t508_floor_levers.py --paired --symbols USDJPY,GBPCHF,...   # the side-off rules of ANOTHER era judged by calendar year against the same year's base
    python -X utf8 scripts/t508_floor_levers.py --portfolio --symbols NZDUSD,USDJPY,GBPCHF,...   # several pairs on ONE account by era: joint floor vs the sum of own floors, all subsets
    python -X utf8 scripts/t508_floor_levers.py --structure --cards        # the same view for our own tape 2022-2026: the 22 T215 champion control cards (per-side curves inside)
    python -X utf8 scripts/t508_floor_levers.py --rerun-hist USDJPY,GBPCHF   # re-run the saved windows of a pair on the CURRENT code (keeps the per-side curves), old vs new compared
    python -X utf8 scripts/t508_floor_levers.py --self-test

THE MONEY MEASURE is the project's own: income = closed cycles + the floating at the end of the run (liquidation income); floor =
the least capital with which the PIGGY machine (t268 mode tp: every take-profit leaves the account at once) lives through the leg
(t354_short_ladder.piggy_capital). A "side off" figure computed HERE from the curves is an ESTIMATE (the side that stays would open
the same baskets; T-274 measured that estimate against the runs: two legs within a few percent, the third better); only a run of
the arm is a measurement. Nothing here ranks pairs by a search: where a verdict needs a ranking, scripts/rank_signal.py is asked first.
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import gzip
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

HIST_DIR = os.path.join(ROOT, "logs", "t485_hist")
TARGET = 0.8                        # yearly income/floor counted as "close to 1:1" (operator's target, T-508)
ARMS = {"nobuy": {"trade_buy": False}, "nosell": {"trade_sell": False}}
# DIRECTIONS of the side lot weights (buy, sell) of the frontier estimate. Only the RATIO of the two matters for income/floor - scaling both
# lots by k scales income, margin, floating and the piggy floor by k - so the grid walks the ratio, (1, 0) and (0, 1) being a side off.
DIRECTIONS = ((1.0, 0.0), (1.0, 0.25), (1.0, 0.5), (1.0, 1.0), (0.5, 1.0), (0.25, 1.0), (0.0, 1.0))
_YEAR = 365.25 * 86400.0
# THE BOOK VIEW (--book). The runs are the lab's (leverage 500, margin additive over the two sides). None keeps that view; "robo" / "alfa"
# rescale the saved margin to the book's leverage, join the two sides by the book's hedge rule (t268.joint_margin with the terminals'
# X/C: Robo 0.5, Alfa 1.0) and run the piggy machine at the book's stop-out (50 / 81). Income and floating are the run's own.
BOOK = None
LAB_LEVERAGE = 500.0
BOOK_LEVERAGE = {"robo": 500.0, "alfa": 40.0}
_TERMS: dict = {}


def _margin(ml: float, ms: float) -> float:
    """The margin of the two sides together (see BOOK)."""
    if BOOK is None:
        return ml + ms
    import t268_mutual_aid as M
    if BOOK not in _TERMS:
        _TERMS[BOOK] = M.broker_terms(BOOK)
    k = LAB_LEVERAGE / BOOK_LEVERAGE[BOOK]
    return M.joint_margin(ml * k, ms * k, _TERMS[BOOK]["x_over_c"])


def _book_stop_out() -> float | None:
    """The stop-out level (percent) of the BOOK view from the terminals' baseline (Robo 50, Alfa 81); None in the lab view. T-607 (19.10): measure() used to run the piggy machine inside
    `with t485_reserve.broker(BOOK)`, which sets a module global that t354_short_ladder.piggy_capital's own default machine never reads, so Alfa's 81 percent was silently the lab's 50
    (found by the independent reader of T-604; GBPCHF Alfa 22 021 against 24 552 with the level passed). The level is now read here and handed to the machine EXPLICITLY."""
    if not BOOK:
        return None
    import t268_mutual_aid as M
    if BOOK not in _TERMS:
        _TERMS[BOOK] = M.broker_terms(BOOK)                    # refuses (SystemExit) without a baseline: never a silent 50
    return float(_TERMS[BOOK]["stop_out"])                     # 0 is a value (a broker without a stop-out), so no `or`


def _ep(s) -> int:
    """The epoch of a DATE (a window bound): only str(s)[:10] is read. Never used for a cycle's close time - that is _close_ep (T-651)."""
    return int(dt.datetime.strptime(str(s)[:10], "%Y-%m-%d").replace(tzinfo=dt.timezone.utc).timestamp())


HOUR = 3600


def _close_ep(s) -> int:
    """The epoch at which the piggy machine books a CLOSED CYCLE: the START of the curve hour that contains the close, floor(close / 3600) x 3600 (T-651).

    Why this rule and not the date or the exact second. The hourly curves of a run are on the UTC hour grid (hour_epoch % 3600 == 0, the hour's START)
    and floating_close is the floating at that hour's CLOSE, so the curve row of hour e already shows a basket that closed inside [e, e + 3600) as gone
    (scripts/closed_hours.py; memory 'hour bar contains the event'). The machine (t268_mutual_aid.withdrawal_machine) applies at row e every cycle
    stamped <= e and then reads the floating of row e: stamping the cycle at e books its profit in the same row its floating leaves - the one
    consistent rule. Until 03.11.2026 this read only the DATE (str(s)[:10]), booking every cycle at 00:00 of its close day, up to 24 hours BEFORE its
    floating left the curve (T-629 reader C2, T-630 reader check 2). The exact second (t354_short_ladder.leg_of, t268.load_legs) books it one row
    LATE: at row e the floating is already gone but the profit is not yet in the balance. A number (int / float) is read as an epoch and floored too."""
    if isinstance(s, (int, float)):
        t = int(s)
    else:
        txt = str(s)[:19].replace("T", " ")
        fmt = "%Y-%m-%d %H:%M:%S" if len(txt) == 19 else "%Y-%m-%d"
        t = int(dt.datetime.strptime(txt if len(txt) == 19 else txt[:10], fmt).replace(tzinfo=dt.timezone.utc).timestamp())
    return t - t % HOUR


def load_docs(sym: str, arm: str = "", need_sides: bool = False) -> list:
    """The saved runs of the pair, oldest window first. A run saved before 30.09 has no per-side curves: it is still read (the summed
    leg gives its income, its floor and its yearly ratio), its side columns stay empty; need_sides=True skips it."""
    pat = os.path.join(HIST_DIR, "arms", "%s_%s_*.json.gz" % (sym, arm)) if arm else os.path.join(HIST_DIR, "%s_*.json.gz" % sym)
    out = []
    for p in sorted(glob.glob(pat)):
        with gzip.open(p, "rt", encoding="utf-8") as f:
            doc = json.load(f)
        if (doc.get("sides") or not need_sides) and doc.get("leg", {}).get("hours"):
            doc["_path"] = p
            out.append(doc)
    out.sort(key=lambda d: d["window"][0])
    return out


def card_doc(path: str) -> dict | None:
    """A history-run document built from a study card that carries per-side hourly curves and cycles (the T215 champion control cards,
    window 2022-06..2026-07 on OUR tape), so that the same view reads both tapes. None when the card has no curves."""
    from python_bridge.catalog import cardfile
    return _doc_of_card(cardfile.read_json(path), path)


def _doc_of_card(c: dict, path: str = "") -> dict | None:
    """The document of a card already in memory (card_doc reads the file; the weight probe reads the cards it just dispatched)."""
    pl = (c.get("payload") or {}) if isinstance(c, dict) else {}
    hc = pl.get("hourly_curves") or {}
    if not (hc.get("long") or {}).get("hour_epoch") and not (hc.get("short") or {}).get("hour_epoch"):
        return None
    import t485_reserve as T
    sides = T.sides_of(hc)
    raw = T.cycles_raw(pl.get("cycles"))
    hours = []
    ep = sides["long"]["hour_epoch"] or sides["short"]["hour_epoch"]
    for i, e in enumerate(ep):
        fl = sum((sides[k]["floating_close"][i] or 0.0) for k in ("long", "short") if i < len(sides[k]["floating_close"]))
        mg = sum((sides[k]["margin_close"][i] or 0.0) for k in ("long", "short") if i < len(sides[k]["margin_close"]))
        hours.append((e, fl, mg))
    w = c.get("window") or [pl.get("date_from"), pl.get("date_to")]
    return {"symbol": c.get("symbol") or pl.get("symbol"), "window": [str(w[0])[:10], str(w[1])[:10]], "arm": "control", "tape": "наша",
            "leg": {"hours": hours, "cycles": [(_close_ep(x["close_time"]), x["profit"]) for x in raw if x.get("closed") and x.get("profit") is not None
                                              and x.get("close_time")]},
            "sides": sides, "cycles_raw": raw, "riskoff_stats": pl.get("riskoff_stats"), "_path": path}


def load_card_docs(symbols=None) -> list:
    """The T215 robo champion control cards as documents, pair order."""
    out = []
    for p in sorted(glob.glob(os.path.join(ROOT, "run_catalog", "T215_ROBO_*__p*", "control.json*"))):
        sym = os.path.basename(os.path.dirname(p)).split("_")[2]
        if symbols and sym not in symbols:
            continue
        d = card_doc(p)
        if d:
            d["symbol"] = sym
            out.append(d)
    return out


def _leg(doc: dict, keep=("long", "short")) -> dict:
    """{hours: [(epoch, floating, margin)], cycles: [(epoch, profit)]} of the run with only the `keep` sides (floating and margin of the
    other side removed, its cycles dropped) - the ESTIMATE of a side off."""
    if not doc.get("sides"):
        if tuple(keep) != ("long", "short"):
            raise ValueError("a run without per-side curves has no single-side leg")
        return {"hours": [tuple(h) for h in doc["leg"]["hours"]], "cycles": sorted((_close_ep(c[0]), c[1]) for c in doc["leg"]["cycles"])}   # T-651: the same hour rule
    sd = doc["sides"]
    ep = None
    for k in keep:
        ep = sd[k]["hour_epoch"] if sd[k]["hour_epoch"] else ep
    ep = ep or []

    import t354_short_ladder as S
    car = {k: S.carry_floating(sd[k]["floating_close"]) for k in keep}        # T-522 (dw-03 H1): a closed hour carries the last LIVE floating, it is not 0
    import closed_hours as CH
    mc = {k: CH.carried(sd[k]["margin_close"]) for k in ("long", "short")}    # T-525: the margin of a closed hour is the last live margin too

    def at(arr, i):                                # carried columns: only a dead side's missing tail is padded (with 0.0)
        return arr[i] if i < len(arr) else 0.0
    hours = [(int(e), sum(car[k][i] if i < len(car[k]) else 0.0 for k in keep),
              _margin(at(mc["long"], i) if "long" in keep else 0.0,
                      at(mc["short"], i) if "short" in keep else 0.0))
             for i, e in enumerate(ep)]
    want = {"long": 1, "short": -1}
    cycles = []
    for c in doc.get("cycles_raw") or []:
        if c.get("closed") and c.get("profit") is not None and c.get("direction") in [want[k] for k in keep] and c.get("close_time"):
            cycles.append((_close_ep(c["close_time"]), float(c["profit"])))
    cycles.sort()
    return {"hours": hours, "cycles": cycles}


def _leg_w(doc: dict, wb: float, ws: float) -> dict:
    """The run with the buy side's lot scaled by wb and the sell side's by ws (floating, margin and cycle profits scale linearly with
    the lot; the piggy floor is then recomputed on the scaled leg). An ESTIMATE: lot rounding to the broker step is not modelled."""
    sd = doc["sides"]
    ep = sd["long"]["hour_epoch"] or sd["short"]["hour_epoch"] or []

    import t354_short_ladder as S
    cl, cs = S.carry_floating(sd["long"]["floating_close"]), S.carry_floating(sd["short"]["floating_close"])      # T-522 (dw-03 H1): closed hours carry the last live floating
    import closed_hours as CH
    ml, ms = CH.carried(sd["long"]["margin_close"]), CH.carried(sd["short"]["margin_close"])                     # T-525: and the last live margin

    def at(arr, i):                                # carried columns: only a dead side's missing tail is padded (with 0.0)
        return arr[i] if i < len(arr) else 0.0
    hours = [(int(e), wb * (cl[i] if i < len(cl) else 0.0) + ws * (cs[i] if i < len(cs) else 0.0),
              _margin(wb * at(ml, i), ws * at(ms, i))) for i, e in enumerate(ep)]
    cycles = []
    for c in doc.get("cycles_raw") or []:
        if c.get("closed") and c.get("profit") is not None and c.get("close_time"):
            cycles.append((_close_ep(c["close_time"]), float(c["profit"]) * (wb if c.get("direction") == 1 else ws)))
    cycles.sort()
    return {"hours": hours, "cycles": cycles}


def frontier(doc: dict, directions=DIRECTIONS) -> list:
    """[(wb, ws, income, floor, yearly income/floor)] over the DIRECTIONS of the side lot weights, best yearly first. (1, 1) is the run."""
    a, b = _ep(doc["window"][0]), _ep(doc["window"][1])
    years = (b - a) / _YEAR
    out = []
    for wb, ws in directions:
        m = measure(_cut(_leg_w(doc, wb, ws), a, b))
        out.append((wb, ws, m["income"], m["floor"], (m["income"] / years) / m["floor"] if m["floor"] > 0 else None))
    out.sort(key=lambda r: -(r[4] if r[4] is not None else -1e9))
    return out


def _cut(leg: dict, a: int, b: int) -> dict:
    return {"hours": [h for h in leg["hours"] if a <= h[0] < b], "cycles": [c for c in leg["cycles"] if a <= c[0] < b]}


def measure(leg: dict) -> dict:
    """income (liquidation), piggy-machine floor, worst combined hour and its epoch, closed cycles (trades), for one leg."""
    import t354_short_ladder as S
    if not leg["hours"]:
        return {"income": 0.0, "floor": 0.0, "worst": 0.0, "worst_at": None, "closed": 0.0, "terminal": 0.0, "trades": 0}
    closed = sum(p for _t, p in leg["cycles"])
    terminal = leg["hours"][-1][1]
    worst_h = min(leg["hours"], key=lambda h: h[1])
    so = _book_stop_out()
    if so is not None:                             # the machine at the book's own stop-out level, passed EXPLICITLY (T-607; scripts/t604_joint_arms.floor_at is the model)
        import t268_mutual_aid as M
        floor = S.piggy_capital(leg, machine=lambda _ignored, c: M.withdrawal_machine({"X": leg}, capital=c, mode="tp", stop_out_pct=so))
    else:
        floor = S.piggy_capital(leg)
    return {"income": closed + terminal, "closed": closed, "terminal": terminal, "floor": floor,
            "worst": -worst_h[1], "worst_at": worst_h[0], "trades": len(leg["cycles"])}


def side_facts(doc: dict, a: int, b: int) -> dict:
    """Per side in [a, b): the worst floating, the closed income, and which side held the floor at the worst combined hour."""
    sd = doc["sides"]
    ep = sd["long"]["hour_epoch"] or sd["short"]["hour_epoch"]

    import closed_hours as CH
    cf = {k: CH.carried(sd[k]["floating_close"]) for k in ("long", "short")}                                      # T-525: a closed hour carries the last live floating

    def at(arr, i):                                # carried columns: only a dead side's missing tail is padded (with 0.0)
        return arr[i] if i < len(arr) else 0.0
    idx = [i for i, e in enumerate(ep) if a <= e < b]
    out = {}
    for k in ("long", "short"):
        fl = [at(cf[k], i) for i in idx]
        out[k] = {"worst_floating": -min(fl) if fl else 0.0}
    inc = {"long": 0.0, "short": 0.0}
    for c in doc.get("cycles_raw") or []:
        if c.get("closed") and c.get("profit") is not None and c.get("close_time") and a <= _close_ep(c["close_time"]) < b:
            inc["long" if c.get("direction") == 1 else "short"] += float(c["profit"])
    for k in inc:
        out[k]["closed_income"] = inc[k]
    if idx:
        w = min(idx, key=lambda i: at(cf["long"], i) + at(cf["short"], i))
        out["floor_side"] = "long" if at(cf["long"], w) <= at(cf["short"], w) else "short"
        out["weak_side"] = "long" if inc["long"] <= inc["short"] else "short"
    else:
        out["floor_side"] = out["weak_side"] = None
    return out


def era_row(doc: dict) -> dict:
    a, b = _ep(doc["window"][0]), _ep(doc["window"][1])
    full = _cut(_leg(doc), a, b)
    m = measure(full)
    years = (b - a) / _YEAR
    row = {"symbol": doc["symbol"], "window": doc["window"], "years": years, "arm": doc.get("arm", "control"), "tape": doc.get("tape", "duka"), **m,
           "yearly": (m["income"] / years) / m["floor"] if m["floor"] > 0 else None,
           "sides": side_facts(doc, a, b) if doc.get("sides") else {"floor_side": None, "weak_side": None}}
    if doc.get("sides"):
        fr = frontier(doc)
        base = next((r for r in fr if r[0] == 1.0 and r[1] == 1.0), None)
        row["frontier"] = {"best": fr[0] if fr else None, "base": base, "top3": fr[:3]}
        row["dirs"] = {(x[0], x[1]): x[4] for x in fr}
        row["dirs_if"] = {(x[0], x[1]): (x[2], x[3]) for x in fr}          # (income, floor) of every direction: the two halves of the ratio
    if row["sides"]["floor_side"]:
        for k, name in (("long", "nobuy"), ("short", "nosell")):
            keep = ("short",) if k == "long" else ("long",)
            e = measure(_cut(_leg(doc, keep), a, b))
            row["est_" + name] = {"income": e["income"], "floor": e["floor"], "trades": e["trades"],
                                  "yearly": (e["income"] / years) / e["floor"] if e["floor"] > 0 else None}
    return row


def _book_note() -> str:
    if BOOK is None:
        return "вид лаборатории: плечо 500, маржа сторон суммой, стоп-аут по умолчанию машины"
    t = _TERMS.get(BOOK) or {}
    return "вид книги %s: плечо %g, правило хеджа X/C %s, стоп-аут %s%%" % (BOOK, BOOK_LEVERAGE[BOOK], t.get("x_over_c", "?"), t.get("stop_out", "?"))


def render(rows: list) -> str:
    L = ["T-508 STRUCTURE OF THE FLOOR BY PAIR AND ERA (continuous runs of the champion on Dukascopy; money = piggy bank)",
         "ПРОИСХОЖДЕНИЕ: scripts/t508_floor_levers.py, %s, прогоны logs/t485_hist (с кривыми по сторонам), цель - годовой доход/пол >= %.1f; %s"
         % (dt.datetime.now().strftime("%Y-%m-%d %H:%M"), TARGET, _book_note()), ""]
    L.append("%-7s %-23s %-5s %5s %9s %9s %7s %8s %8s %8s %-6s %-6s %-10s %s" % ("пара", "окно", "лента", "лет", "доход", "пол", "циклов", "д/п окна", "год д/п",
                                                                               "до цели", "пол:", "слаб.:", "худший час",
                                                                               "оценка без стороны (год д/п (циклов): без buy / без sell)"))
    for r in rows:
        y = r["yearly"]
        est = ""
        if "est_nobuy" in r:
            f = lambda e: "-" if e["yearly"] is None else "%.2f (%d)" % (e["yearly"], e["trades"])            # noqa: E731
            est = "%s / %s" % (f(r["est_nobuy"]), f(r["est_nosell"]))
        L.append("%-7s %-23s %-5s %5.1f %9.0f %9.0f %7d %8s %8s %8s %-6s %-6s %-10s %s"
                 % (r["symbol"], "%s..%s" % tuple(r["window"]), r["tape"], r["years"], r["income"], r["floor"], r["trades"],
                    "-" if not r["floor"] else "%.2f" % (r["income"] / r["floor"]), "-" if y is None else "%.2f" % y, "-" if not y or y <= 0 else ("%.1fx" % (TARGET / y) if y < TARGET else "у цели"),
                    {"long": "buy", "short": "sell", None: "-"}[r["sides"]["floor_side"]],
                    {"long": "buy", "short": "sell", None: "-"}[r["sides"]["weak_side"]],
                    "-" if not r.get("worst_at") else dt.datetime.fromtimestamp(r["worst_at"], dt.timezone.utc).strftime("%Y-%m-%d"), est))
        fr = r.get("frontier")
        if fr and fr["best"]:
            bw = fr["best"]
            L.append("        рамка весов сторон (buy, sell): лучшая (%.1f, %.1f) год д/п %s%s; базовая (1, 1) %s"
                     % (bw[0], bw[1], "-" if bw[4] is None else "%.2f" % bw[4],
                        "" if not fr["base"] or not fr["base"][4] or bw[4] is None else " (в %.1f раза к базе)" % (bw[4] / fr["base"][4]) if fr["base"][4] > 0 else "",
                        "-" if not fr["base"] or fr["base"][4] is None else "%.2f" % fr["base"][4]))
    L += ["", "ЧИТАТЬ ТАК: д/п окна - доход ликвидации за ВСЁ окно на пол копилки (так считают таблицы проекта), год д/п - то же на год окна (цель 1:1 читается здесь: >= %.1f);" % TARGET,
          "год д/п - доход ликвидации за окно, делённый на годы окна и на пол копилки; 'до цели' - во сколько раз он короче %.1f;" % TARGET,
          "'пол:' - сторона, державшая худший общий час; 'слаб.:' - сторона с меньшим закрытым доходом; оценка без стороны - ОЦЕНКА по кривым,",
          "не замер (T-274: у двух ног из трёх совпала с прогоном до процентов); эпохи окон пересекаются на десять месяцев намеренно (день SNB)."]
    return "\n".join(L) + "\n"


def era_docs(sym: str, with_cards: bool = True) -> list:
    """The pair's eras with per-side curves: the Dukascopy runs (logs/t485_hist) and, when asked, our own tape (the T215 control card)."""
    docs = []
    for d in load_docs(sym, need_sides=True):
        d.setdefault("tape", "duka")
        docs.append(d)
    if with_cards:
        docs += load_card_docs({sym})
    docs.sort(key=lambda d: d["window"][0])
    return docs


TIE = 0.02                      # a rule's yearly income/floor within 2% of the base counts as a tie


def _direction_off(side: str | None) -> tuple:
    """(wb, ws) with the named side ('long' = buy, 'short' = sell) off; the base (1, 1) when there is nothing to switch off."""
    return {"long": (0.0, 1.0), "short": (1.0, 0.0)}.get(side, (1.0, 1.0))


def eras_report(symbols: list, with_cards: bool = True) -> str:
    """Pair x era x direction: the yearly income/floor of each direction of the side lots in every era, the rank pre-check between eras in
    BOTH directions, and two structural rules judged forward AND backward (the rule is recomputed from the OTHER era at each decision):
    'floor side off' (switch off the side that held the floor) and 'weak side off' (the side with the smaller closed income)."""
    import rank_signal as RS
    L = ["T-508 ERAS: YEARLY INCOME/FLOOR BY DIRECTION OF THE SIDE LOTS (buy, sell); money = piggy bank; * = at or above the %.1f target" % TARGET,
         "ПРОИСХОЖДЕНИЕ: scripts/t508_floor_levers.py --eras, %s, прогоны logs/t485_hist и карточки T215 control (наша лента); %s"
         % (dt.datetime.now().strftime("%Y-%m-%d %H:%M"), _book_note()), ""]
    for sym in symbols:
        docs = sorted(_era_views(era_docs(sym, with_cards), strict=False).values(), key=lambda d: d["window"][0])        # the eras on the COMMON windows (clean start for every pair); a pair without one is measured on its own window from its own start (dw-11 M6: never cut at the common dates)
        if not docs:
            continue
        tabs, facts = [], []
        for d in docs:
            a, b = _ep(d["window"][0]), _ep(d["window"][1])
            tabs.append({(r[0], r[1]): r[4] for r in frontier(d)})
            facts.append(side_facts(d, a, b))
        labels = ["%s %s..%s" % (d.get("tape", "duka")[:1], d["window"][0][:7], d["window"][1][:7]) for d in docs]
        L.append("%s   (d = Dukascopy, н = наша лента)" % sym)
        L.append("   %-14s " % "buy : sell" + " ".join("%-22s" % x for x in labels))
        for dirn in DIRECTIONS:
            cells = []
            for t in tabs:
                v = t.get(dirn)
                cells.append("%-22s" % ("-" if v is None else "%.2f%s" % (v, "*" if v >= TARGET else "")))
            L.append("   %-14s " % ("%g : %g%s" % (dirn[0], dirn[1], "  (база)" if dirn == (1.0, 1.0) else "")) + " ".join(cells))
        L.append("   пол держит / слабая:   " + " ".join("%-22s" % ("%s / %s" % ({"long": "buy", "short": "sell", None: "-"}[f["floor_side"]],
                                                                               {"long": "buy", "short": "sell", None: "-"}[f["weak_side"]])) for f in facts))
        # rank pre-check between eras, both directions (eras of at least 3 years only: a shorter window is one event)
        yrs = [(_ep(d["window"][1]) - _ep(d["window"][0])) / _YEAR for d in docs]
        pre = []
        for i in range(len(docs)):
            for j in range(len(docs)):
                if i == j or yrs[i] < 3 or yrs[j] < 3:
                    continue
                va = [tabs[i][d_] for d_ in DIRECTIONS if tabs[i].get(d_) is not None and tabs[j].get(d_) is not None]
                vb = [tabs[j][d_] for d_ in DIRECTIONS if tabs[i].get(d_) is not None and tabs[j].get(d_) is not None]
                r = RS.signal(va, vb, "%s %d->%d" % (sym, i, j))
                pre.append("%s -> %s: rho %s, drift/spread %s, %s" % (labels[i], labels[j], ("%+.2f" % r["rho"]) if "rho" in r else "-",
                                                                     ("%.2f" % r["ratio"]) if r.get("ratio") is not None else "-",
                                                                     "РАЗРЕШЕНО" if r.get("allowed") else "запрещено"))
        L.append("   предпроверка ранга направлений между эпохами (в обе стороны):" + ("" if pre else " нет пар эпох от трёх лет"))
        L += ["     " + x for x in pre]
        # rules judged forward and backward
        for name, key in (("выключить сторону ПОЛА другой эпохи", "floor_side"), ("выключить СЛАБУЮ сторону другой эпохи", "weak_side")):
            won = lost = tied = 0
            detail = []
            for j in range(len(docs)):
                for i in range(len(docs)):
                    if i == j or yrs[i] < 3 or yrs[j] < 3:
                        continue
                    base = tabs[j].get((1.0, 1.0))
                    got = tabs[j].get(_direction_off(facts[i][key]))
                    if base is None or got is None:
                        continue
                    if abs(got - base) <= TIE * abs(base):
                        tied += 1
                    elif got > base:
                        won += 1
                    else:
                        lost += 1
                    detail.append("%s->%s %s" % (labels[i][:1] + labels[i][2:9], labels[j][:1] + labels[j][2:9],
                                                 "%.2f" % got + ("*" if got >= TARGET else "")))
            L.append("   правило '%s': выиграло %d, проиграло %d, ничья %d (направления судимой эпохи: %s)"
                     % (name, won, lost, tied, "; ".join(detail) if detail else "-"))
        L.append("")
    L.append("ЧИТАТЬ ТАК: каждая клетка - годовой доход/пол эпохи при данном соотношении лотов сторон (доход и пол копилки пересчитаны по кривым сторон, ОЦЕНКА; "
             "масштаб обоих лотов на отношение не влияет). Правило пересчитывается из ДРУГОЙ эпохи при каждом решении; выигрыш - отношение выше базы эпохи "
             "более чем на %.0f%%. Эпохи короче трёх лет в правила и предпроверку не входят." % (TIE * 100))
    return "\n".join(L) + "\n"


def _era_of(doc: dict) -> str | None:
    """'ours' (our tape), 'mid' (a Dukascopy window that reaches 2021 or later), 'early' (a Dukascopy window of at least three years that
    starts before 2012); None for anything else (a short window is one event, not an era)."""
    a, b = _ep(doc["window"][0]), _ep(doc["window"][1])
    if doc.get("tape") == "наша":
        return "ours"
    if (b - a) / _YEAR < 3.0:
        return None
    if doc["window"][1] >= "2021-01-01":
        return "mid"
    if doc["window"][0] < "2012-01-01":
        return "early"
    return None


def pairs_report(symbols: list) -> str:
    """Pair x era (early / mid / ours): the base yearly income/floor and the best direction of the side lots, then the rank transfer of the
    PAIRS between eras in BOTH directions (rank_signal; a leg chosen by its income over a long window is a lawful ranking only where the
    pre-check allows it). The early window of a pair with two Dukascopy windows of the same kind is the longer one."""
    import rank_signal as RS
    table = {}
    for sym in symbols:
        for e, d in _era_views(era_docs(sym, True), strict=False).items():          # measured on d["window"], the window is in the table (dw-11 M6)
            a, b = _ep(d["window"][0]), _ep(d["window"][1])
            fr = frontier(d)
            base = next((r[4] for r in fr if r[0] == 1.0 and r[1] == 1.0), None)
            table.setdefault(sym, {})[e] = {"base": base, "best": fr[0][4] if fr else None, "dir": (fr[0][0], fr[0][1]) if fr else None,
                                            "window": d["window"], "span": b - a}
    L = ["T-508 PAIRS: BASE AND BEST-DIRECTION YEARLY INCOME/FLOOR BY ERA (early = Dukascopy window from before 2012, mid = Dukascopy window to 2021+, ours = 2022-2026)",
         "ПРОИСХОЖДЕНИЕ: scripts/t508_floor_levers.py --pairs, %s, прогоны logs/t485_hist и карточки T215 control; %s" % (dt.datetime.now().strftime("%Y-%m-%d %H:%M"), _book_note()), ""]
    L.append("%-7s  %-21s %-21s %-21s" % ("пара", "early: база / лучшее", "mid: база / лучшее", "ours: база / лучшее"))
    eras = ("early", "mid", "ours")
    for sym in symbols:
        if sym not in table:
            continue
        cells = []
        for e in eras:
            c = table[sym].get(e)
            cells.append("%-21s" % ("-" if not c or c["base"] is None else "%.2f / %.2f (%g:%g)" % (c["base"], c["best"], c["dir"][0], c["dir"][1])))
        L.append("%-7s  %s" % (sym, " ".join(cells)))
    L.append("")
    L.append("Перенос РАНГА ПАР между эпохами (база; рычаг в ранжировании не участвует), в обе стороны:")
    for i, ea in enumerate(eras):
        for eb in eras:
            if ea == eb:
                continue
            common = [s for s in symbols if table.get(s, {}).get(ea, {}).get("base") is not None and table.get(s, {}).get(eb, {}).get("base") is not None]
            if len(common) < 4:
                L.append("  %-5s -> %-5s: общих пар %d, меньше четырёх - мера не считается" % (ea, eb, len(common)))
                continue
            r = RS.signal([table[s][ea]["base"] for s in common], [table[s][eb]["base"] for s in common], "%s->%s" % (ea, eb))
            L.append("  %-5s -> %-5s: пар %d, rho %s, drift/spread %s, %s" % (ea, eb, r["n"], ("%+.2f" % r["rho"]) if "rho" in r else "-",
                                                                          ("%.2f" % r["ratio"]) if r.get("ratio") is not None else "-",
                                                                          "РАЗРЕШЕНО" if r.get("allowed") else "запрещено"))
    L.append("")
    L.append("ЧИТАТЬ ТАК: таблица - годовой доход/пол базы и лучшего направления лотов сторон (buy:sell) в каждой эпохе; перенос ранга пар судится мерой "
             "rank_signal (rho > 0.4 И drift/spread < 1.0), а не глазом. Пара с одной эпохой в ранжирование не входит.")
    return "\n".join(L) + "\n"


# ---- THE PREDICTIONS OF T-508 (docs/tasks.yaml, predict_0930), CHECKED BY CODE: a prediction is named by its number after the run ----------
ERAS = ("early", "mid", "ours")
DUKA_ERAS = ("early", "mid")
ANCHORS4 = ("NZDUSD", "EURCAD", "GBPCAD", "NZDCHF")      # the pairs whose eras nobody had seen when the predictions were written
SEEN_BEFORE = ("USDJPY", "GBPCHF")                       # their era tables were published (T508_eras_usdjpy_gbpchf.txt) before (a) was re-read
CUT_FACTOR, CUT_KEEP = 2.0, -0.15                        # (g): "a multiple cut" = floor /2 or more at an income not below -15%
MARGIN_CLASS = 1.5                                       # (e): a floor "consists of margin" when it is 1.5 times larger at 1:40 than at 1:500


class _book:
    """Switch the BOOK view for a block: the machine and the joint margin read the module's BOOK."""

    def __init__(self, name):
        self.name = name
        self.old = None

    def __enter__(self):
        global BOOK
        self.old, BOOK = BOOK, self.name
        if BOOK:
            _margin(0.0, 0.0)
        return self

    def __exit__(self, *exc):
        global BOOK
        BOOK = self.old


def _facts(doc: dict) -> dict:
    """The numbers of one (pair, era) that the prediction checks read."""
    r = era_row(doc)
    return {"symbol": doc["symbol"], "window": doc["window"], "tape": doc.get("tape", "duka"), "years": r["years"], "income": r["income"],
            "floor": r["floor"], "yearly": r["yearly"], "trades": r["trades"], "floor_side": r["sides"]["floor_side"],
            "weak_side": r["sides"]["weak_side"], "est": {n: r.get("est_" + n) for n in ("nobuy", "nosell")}, "dirs": r.get("dirs", {}), "dirs_if": r.get("dirs_if", {})}


# THE COMMON WINDOWS of the portfolio view (T-508, 01.10): the legs' own era windows start on different days, and a leg whose run began EARLIER than the common
# start carries open cycles into the window - their floating is marked to market inside it and flatters (or burdens) the window's income (GBPCHF early: 112 814
# against 19 386 on a clean start). Every leg is therefore re-run FROM the common start on a clean account (logs/t485_hist/common/, not read as history).
COMMON_ERA = {"early": ("2010-05-20", "2014-12-01"), "mid": ("2015-01-20", "2022-05-01")}


def _common_doc(sym: str, era: str) -> dict | None:
    """The clean-started run of the common window of the era, or None when it has not been run."""
    if era not in COMMON_ERA:
        return None
    p = os.path.join(HIST_DIR, "common", "%s_%s_%s.json.gz" % ((sym,) + COMMON_ERA[era]))
    if not os.path.exists(p):
        return None
    with gzip.open(p, "rt", encoding="utf-8") as f:
        doc = json.load(f)
    if not doc.get("sides") or not doc.get("leg", {}).get("hours"):
        return None
    doc["_path"] = p
    doc.setdefault("tape", "duka")
    return doc


class NoCommonRun(RuntimeError):
    """A pair's own run began BEFORE the common start and its clean-started common run is not saved (dw-11 M6)."""


def _common_view(pick: dict, era: str, strict: bool = True) -> dict:
    """The document of a pair on the COMMON window of the era: its clean-started common run when saved; else its own run when that already begins on the common
    start (cut to the common end); else its own run when it begins AFTER the common start (a clean start already, common_runs skips it for that reason).

    A pair whose own run began BEFORE the common start and has no common run is REFUSED (NoCommonRun, dw-11 M6, 02.10.2026). Until dw-11 the pair's own longer
    window came back silently; callers cut it at the common start and measure() took income = closed + terminal WITHOUT subtracting the floating carried in at
    that start, and the piggy floor started on open baskets - the champion's cell judged on another start state than the clean-started candidates and arms.
    strict=False keeps the old fallback for the ONE caller that measures the document on its OWN window from its own clean start (_era_facts: the window is
    printed beside every number); every caller that cuts at the common dates must stay strict."""
    if era not in COMMON_ERA:
        return pick
    d0, d1 = COMMON_ERA[era]
    cd = _common_doc(pick["symbol"], era)
    if cd is not None:
        return cd
    if pick["window"][0] == d0 and pick["window"][1] >= d1:
        return dict(pick, window=[d0, d1])
    if pick["window"][0] < d0 and strict:
        raise NoCommonRun("[T-508] %s %s: НЕ ОБЩЕЕ ОКНО - свой прогон начат %s, раньше общего старта %s, а чистый прогон общего окна не сохранён "
                          "(common_runs); чужое стартовое состояние не подставляется" % (pick["symbol"], era, pick["window"][0], d0))
    return pick


def _era_views(docs: list, strict: bool = True) -> dict:
    """{era: document on the COMMON window}: the pair's eras the way every comparison between pairs reads them (see _common_view; strict=False only for a
    caller that measures each document on its own window)."""
    return {e: _common_view(d, e, strict=strict) for e, d in _era_pick(docs).items()}


def _base_facts(doc: dict) -> dict:
    """The base run alone (one measure: income, floor, yearly) - what the book views need; the side-off estimates and the direction grid cost ten."""
    a, b = _ep(doc["window"][0]), _ep(doc["window"][1])
    m = measure(_cut(_leg(doc), a, b))
    return {"symbol": doc["symbol"], "window": doc["window"], "income": m["income"], "floor": m["floor"],
            "yearly": ((m["income"] / ((b - a) / _YEAR)) / m["floor"]) if m["floor"] > 0 else None}


def _era_pick(docs: list) -> dict:
    """{era: document}: the LONGEST window of each era (the choice of the pairs view); a run without per-side curves is skipped."""
    out = {}
    for d in docs:
        e = _era_of(d)
        if e is None or not d.get("sides"):
            continue
        if e in out and _ep(d["window"][1]) - _ep(d["window"][0]) <= _ep(out[e]["window"][1]) - _ep(out[e]["window"][0]):
            continue
        out[e] = d
    return out


def _era_facts(sym: str, view=None, light: bool = False, docs: list | None = None, common: bool = False) -> dict:
    """{era: facts} of the pair (see _era_pick). light=True keeps only the base numbers (for the book views); `docs` = the pair's era
    documents when the caller has loaded them already; common=True reads every pair on the COMMON window of the era (a clean start for all),
    so that pairs are compared on equal windows."""
    out = {}
    with _book(view):
        for e, d in _era_pick(era_docs(sym, True) if docs is None else docs).items():
            if common:
                d = _common_view(d, e, strict=False)          # measured on d["window"] from the run's own clean start (_base_facts/_facts), never cut at the common dates
            out[e] = dict(_base_facts(d) if light else _facts(d), span=_ep(d["window"][1]) - _ep(d["window"][0]))
    return out


def _same(seq) -> bool:
    return bool(seq) and all(seq) and len(set(seq)) == 1


def check_a(T: dict) -> dict:
    """(a) the weak side of a pair is the SAME side in all three eras and the floor side is not. The text of the prediction said 'two eras of
    three', which is true of ANY pair that has two sides (pigeonhole), so it is read as three of three; the pairs in SEEN_BEFORE are marked."""
    rows = []
    for sym in sorted(T):
        es = [T[sym][e] for e in ERAS if e in T[sym]]
        if len(es) < len(ERAS):
            continue
        w, f = [e["weak_side"] for e in es], [e["floor_side"] for e in es]
        rows.append({"symbol": sym, "weak": w, "floor": f, "weak_const": _same(w), "floor_const": _same(f)})
    return {"rows": rows}


def check_b(ctrl: dict, arm: dict | None = None) -> dict:
    """(b) USDCAD without sell: the floor 1.5-2.5 times lower and the income -10..+5% in BOTH Dukascopy eras. `arm` = {era: {income, floor}} of a
    MEASURED run of the arm; without it the estimate by the curves of the control run is read, and the row says which one."""
    rows = []
    for e in DUKA_ERAS:
        c = ctrl.get(e)
        if not c or not c["floor"]:
            continue
        src = "измерено"
        a = (arm or {}).get(e)
        if a is None:
            a, src = c["est"].get("nosell"), "оценка"
        if not a or not a["floor"]:
            continue
        ratio = c["floor"] / a["floor"]
        chg = (a["income"] - c["income"]) / abs(c["income"]) if c["income"] else 0.0
        rows.append({"era": e, "window": c["window"], "floor_side": c["floor_side"], "floor": c["floor"], "floor_arm": a["floor"], "ratio": ratio,
                     "income": c["income"], "income_arm": a["income"], "chg": chg, "src": src, "trades": c["trades"], "trades_arm": a.get("trades"),
                     "ok": 1.5 <= ratio <= 2.5 and -0.10 <= chg <= 0.05})
    return {"rows": rows, "ok": len(rows) == len(DUKA_ERAS) and all(r["ok"] for r in rows)}


def check_v(T: dict) -> dict:
    """(v) the floor of the long history against the floor of the 4-year window of our tape: per pair the ratio in each Dukascopy era."""
    rows = []
    for sym in sorted(T):
        ours = T[sym].get("ours")
        ds = [(e, T[sym][e]["floor"]) for e in DUKA_ERAS if e in T[sym]]
        if not ours or not ours["floor"] or not ds:
            continue
        r = [(e, fl / ours["floor"]) for e, fl in ds]
        rows.append({"symbol": sym, "ratios": r, "max": max(x[1] for x in r)})
    heavy = [r for r in rows if r["symbol"] in ("NZDCHF", "GBPCHF")]
    rest = [r for r in rows if r["symbol"] not in ("NZDCHF", "GBPCHF")]
    return {"rows": rows, "heavy_ok": bool(heavy) and all(r["max"] >= 3.0 for r in heavy), "heavy_n": len(heavy),
            "rest_n": len(rest), "rest_hit": sum(1 for r in rest if r["max"] >= 2.0)}


def check_g(T: dict) -> dict:
    """(g) a multiple cut - the floor /2 or more at an income not below -15% - by switching ONE side off (estimates by the curves), in BOTH
    Dukascopy eras with the SAME side. Where it exists: is the floor side the weak side in every era?"""
    rows = []
    for sym in sorted(T):
        qual = {}
        for e in DUKA_ERAS:
            f = T[sym].get(e)
            if not f or not f["floor"]:
                continue
            q = set()
            for name, side in (("nobuy", "long"), ("nosell", "short")):
                est = f["est"].get(name)
                if est and est["floor"] > 0 and f["floor"] / est["floor"] >= CUT_FACTOR and est["income"] >= f["income"] + CUT_KEEP * abs(f["income"]):
                    q.add(side)
            qual[e] = q
        if len(qual) < len(DUKA_ERAS):
            continue
        both = set.intersection(*qual.values())
        es = [T[sym][e] for e in ERAS if e in T[sym]]
        rows.append({"symbol": sym, "qual": qual, "stable": sorted(both), "diff_sides": all(qual.values()) and not both,
                     "floor_is_weak": bool(es) and all(x["floor_side"] and x["floor_side"] == x["weak_side"] for x in es)})
    return {"rows": rows}


def check_d(T: dict) -> dict:
    """(d) the pairs' selection transfers between eras? The pre-check of the RANK (rank_signal) of the pairs' base yearly income/floor in
    every direction between the three eras; the gain of a chosen portfolio in points is T-508 item 6 (t485_reserve --history), not here."""
    import rank_signal as RS
    rows = []
    for ea in ERAS:
        for eb in ERAS:
            if ea == eb:
                continue
            common = [s for s in sorted(T) if ea in T[s] and eb in T[s] and T[s][ea]["yearly"] is not None and T[s][eb]["yearly"] is not None]
            if len(common) < 4:
                rows.append({"from": ea, "to": eb, "n": len(common), "allowed": None, "rho": None, "ratio": None})
                continue
            r = RS.signal([T[s][ea]["yearly"] for s in common], [T[s][eb]["yearly"] for s in common], "%s->%s" % (ea, eb))
            rows.append({"from": ea, "to": eb, "n": r["n"], "allowed": bool(r.get("allowed")), "rho": r.get("rho"), "ratio": r.get("ratio")})
    done = [r for r in rows if r["allowed"] is not None]
    return {"rows": rows, "allowed_n": sum(1 for r in done if r["allowed"]), "done_n": len(done)}


def check_e(T: dict, T_robo: dict, T_alfa: dict) -> dict:
    """(e) the target 1:1 (yearly income/floor >= TARGET): how many pairs are below it in at least one Dukascopy era on the BASE; how many a lever
    (one direction of the side lots, the SAME in both eras, chosen after the fact) lifts to it in BOTH eras; and what the leverage 1:40 of the Alfa
    book takes from the yearly ratio (alfa view against robo view) of the pairs whose floor is margin (MARGIN_CLASS)."""
    below, lever, alfa = [], [], []
    for sym in sorted(T):
        ds = [T[sym][e] for e in DUKA_ERAS if e in T[sym]]
        if len(ds) < len(DUKA_ERAS):
            continue
        ys = [d["yearly"] for d in ds]
        if any(y is None or y < TARGET for y in ys):
            below.append(sym)
        common = [dirn for dirn in ds[0]["dirs"] if all((d["dirs"].get(dirn) or -1e9) >= TARGET for d in ds)]
        if common:
            lever.append((sym, sorted(common)))
        cells = []
        for e in DUKA_ERAS:
            r, a = (T_robo.get(sym) or {}).get(e), (T_alfa.get(sym) or {}).get(e)
            if r and a and r["yearly"] and a["yearly"] is not None and r["floor"]:
                cells.append({"era": e, "robo": r["yearly"], "alfa": a["yearly"], "floor_x": a["floor"] / r["floor"]})
        if len(cells) == len(DUKA_ERAS):
            alfa.append({"symbol": sym, "cells": cells, "margin": all(c["floor_x"] >= MARGIN_CLASS for c in cells),
                         "half": all(c["alfa"] <= 0.5 * c["robo"] for c in cells)})
    pairs = [s for s in sorted(T) if all(e in T[s] for e in DUKA_ERAS)]
    return {"pairs": pairs, "below": below, "lever": lever, "alfa": alfa}


def _side(s) -> str:
    return {"long": "buy", "short": "sell", None: "-"}.get(s, "-")


def hold_table(T: dict) -> dict:
    """WHO HOLDS THE TARGET: per pair and era the base yearly income/floor, the best direction of the side lots of that era (chosen after the fact,
    so an UPPER bound), the window and its length; then the pairs at or above TARGET on BOTH Dukascopy eras by the base, by the best direction of
    each era, and by ONE direction common to both eras."""
    rows, base_both, best_both, same_both = [], [], [], []
    for sym in sorted(T):
        cells = {}
        for e in ERAS:
            f = T[sym].get(e)
            if f and f["yearly"] is not None:
                vs = [(v, d) for d, v in f.get("dirs", {}).items() if v is not None]
                cells[e] = {"yearly": f["yearly"], "best": max(vs)[0] if vs else None, "best_dir": max(vs)[1] if vs else None, "window": f["window"], "years": f["years"],
                            "trades": f["trades"]}
        rows.append((sym, cells))
        if all(e in cells for e in DUKA_ERAS):
            if all(cells[e]["yearly"] >= TARGET for e in DUKA_ERAS):
                base_both.append(sym)
            if all(cells[e]["best"] is not None and cells[e]["best"] >= TARGET for e in DUKA_ERAS):
                best_both.append(sym)
            common = [d for d in T[sym]["early"].get("dirs", {}) if all((T[sym][e]["dirs"].get(d) or -1e9) >= TARGET for e in DUKA_ERAS)]
            if common:
                same_both.append(sym)
    return {"rows": rows, "base_both": base_both, "best_both": best_both, "same_both": same_both}


def verdicts_report(symbols: list) -> str:
    """Every prediction of T-508 (predict_0930) against the numbers of the pairs, each with the word СБЫЛОСЬ or ПРОМАХ and the miss as a number."""
    docs = {s: era_docs(s, True) for s in symbols}
    T = {s: _era_facts(s, docs=docs[s], common=True) for s in symbols}
    T = {s: v for s, v in T.items() if v}
    Tr = {s: _era_facts(s, "robo", light=True, docs=docs[s], common=True) for s in T}
    Ta = {s: _era_facts(s, "alfa", light=True, docs=docs[s], common=True) for s in T}
    L = ["T-508 ПРЕДСКАЗАНИЯ (predict_0930) ПРОТИВ ЧИСЕЛ: каждое называется по номеру, промах - числом",
         "ПРОИСХОЖДЕНИЕ: scripts/t508_floor_levers.py --verdicts, %s, прогоны logs/t485_hist (эпохи early/mid) и карточки T215 control (ours); пары: %s; цель - годовой "
         "доход/пол >= %.1f; деньги - копилка" % (dt.datetime.now().strftime("%Y-%m-%d %H:%M"), ", ".join(sorted(T)), TARGET), ""]
    # the headline: who holds the target on which era
    ht = hold_table(T)
    L.append("КТО ДЕРЖИТ ЦЕЛЬ 1:1 (годовой доход/пол >= %.1f): база [лучшее направление лотов сторон этой эры, выбрано после факта - верхняя граница], окно, лет, циклов; * - у цели" % TARGET)
    L.append("  %-7s %-44s %-44s %-44s" % ("пара", "early", "mid", "ours"))
    for sym, cells in ht["rows"]:
        L.append("  %-7s " % sym + " ".join("%-44s" % ("-" if e not in cells else "%.2f%s [%s] (%s..%s, %.1f г, %d ц)" % (
            cells[e]["yearly"], "*" if cells[e]["yearly"] >= TARGET else "", "-" if cells[e]["best"] is None else "%.2f%s" % (cells[e]["best"], "*" if cells[e]["best"] >= TARGET else ""),
            cells[e]["window"][0][:7], cells[e]["window"][1][:7], cells[e]["years"], cells[e]["trades"])) for e in ERAS))
    L.append("  у цели на ОБЕИХ эпохах Dukascopy: по базе - %s; по лучшему направлению каждой эры (верхняя граница) - %s; по ОДНОМУ направлению, общему для обеих эр - %s" % (
        ", ".join(ht["base_both"]) or "никто", ", ".join(ht["best_both"]) or "никто", ", ".join(ht["same_both"]) or "никто"))
    L.append("  окна: ЕДИНЫЕ для всех пар (early %s..%s, mid %s..%s; ours - окно карточек), нога стартует с чистого счёта с общей даты (прогон logs/t485_hist/common либо собственный прогон, начатый в эту дату); "
             "нога без общего прогона читается по своему окну, его длина видна в таблице" % (COMMON_ERA["early"] + COMMON_ERA["mid"]))
    L.append("")
    # (a)
    a = check_a(T)
    L.append("(а) слабая сторона пары - ОДНА И ТА ЖЕ во всех трёх эпохах, сторона пола - нет. Текст предсказания говорил 'в двух эпохах из трёх': у пары с двумя сторонами "
             "это верно всегда (принцип Дирихле), поэтому читается как три из трёх; порог масштабирован на четыре якоря, которых никто не видел (>= 3 из 4 слабая, <= 2 из 4 пол); "
             "пары со звёздочкой - их таблицы эпох были опубликованы до этой правки.")
    for r in a["rows"]:
        L.append("    %-7s слабая %-22s %s | пол %-22s %s%s" % (r["symbol"], " ".join(_side(x) for x in r["weak"]), "ОДНА" if r["weak_const"] else "меняется",
                                                               " ".join(_side(x) for x in r["floor"]), "ОДНА" if r["floor_const"] else "меняется",
                                                               "   *" if r["symbol"] in SEEN_BEFORE else ""))
    anc = [r for r in a["rows"] if r["symbol"] in ANCHORS4]
    if anc:
        w, f = sum(1 for r in anc if r["weak_const"]), sum(1 for r in anc if r["floor_const"])
        L.append("    якоря (не виденные): слабая постоянна у %d из %d, пол постоянен у %d из %d -> %s" % (
            w, len(anc), f, len(anc), "НЕ ПРОВЕРЯЕМО (якорей с тремя эпохами %d из 4)" % len(anc) if len(anc) < 4 else
            "СБЫЛОСЬ" if (w >= 3 and f <= 2) else "ПРОМАХ (названо: слабая >= 3, пол <= 2 из 4; вышло %d и %d)" % (w, f)))
    L.append("    все пары: слабая постоянна у %d из %d, пол постоянен у %d из %d" % (sum(1 for r in a["rows"] if r["weak_const"]), len(a["rows"]),
                                                                                    sum(1 for r in a["rows"] if r["floor_const"]), len(a["rows"])))
    L.append("")
    # (b)
    b = check_b(T.get("USDCAD", {}), None)
    L.append("(б) USDCAD без sell: пол ниже в 1.5-2.5 раза и доход -10..+5%% в ОБЕИХ эпохах Dukascopy (оценка по кривым контрольного прогона на ОБЩЕМ окне эры; "
             "оценка без стороны точна до единицы - сверка с настоящей рукой ниже)")
    for r in b["rows"]:
        L.append("    %-5s %s..%s: пол держит %s, пол %.0f -> %.0f (в %.2f раза), доход %.0f -> %.0f (%+.1f%%), сделок %d -> %s, %s -> %s" % (
            r["era"], r["window"][0], r["window"][1], _side(r["floor_side"]), r["floor"], r["floor_arm"], r["ratio"], r["income"], r["income_arm"], 100.0 * r["chg"],
            r["trades"], "-" if r["trades_arm"] is None else "%d" % r["trades_arm"], r["src"], "в пределах" if r["ok"] else "ВНЕ"))
    L.append("    -> %s" % ("НЕ ПРОВЕРЯЕМО: эпох Dukascopy у USDCAD %d из 2" % len(b["rows"]) if len(b["rows"]) < len(DUKA_ERAS) else "СБЫЛОСЬ" if b["ok"] else
                              "ПРОМАХ (%s)" % "; ".join("%s: пол в %.2f раза, доход %+.1f%%" % (r["era"], r["ratio"], 100.0 * r["chg"]) for r in b["rows"])))
    full = _era_pick(docs.get("USDCAD", []))
    for d in load_docs("USDCAD", "nosell", need_sides=True):                      # the real arm, on the FULL window it was run on, against the estimate of the same window
        e = _era_of(d)
        if e in full and full[e]["window"] == d["window"]:
            c, m, est = era_row(full[e]), era_row(d), era_row(full[e]).get("est_nosell")
            if est:
                L.append("    сверка с настоящей рукой на полном окне %s..%s: измерено пол %.0f, доход %.0f, циклов %d; оценка пол %.0f, доход %.0f; расхождение пола %+.1f%%, дохода %+.1f%%" % (
                    d["window"][0], d["window"][1], m["floor"], m["income"], m["trades"], est["floor"], est["income"],
                    100.0 * (est["floor"] - m["floor"]) / m["floor"] if m["floor"] else 0.0, 100.0 * (est["income"] - m["income"]) / abs(m["income"]) if m["income"] else 0.0))
    L.append("")
    # (v)
    v = check_v(T)
    L.append("(в) пол длинной истории против пола 4-летнего окна нашей ленты: NZDCHF и GBPCHF не меньше чем втрое, у двух из четырёх остальных не меньше чем вдвое")
    for r in v["rows"]:
        L.append("    %-7s %s -> максимум %.1f" % (r["symbol"], ", ".join("%s %.1fx" % x for x in r["ratios"]), r["max"]))
    L.append("    -> тяжёлые (NZDCHF, GBPCHF): %s; остальные: %d из %d не меньше чем вдвое (названо: 2 из 4) -> %s" % (
        "оба >= 3" if v["heavy_ok"] and v["heavy_n"] == 2 else "не оба >= 3 (с данными %d из 2)" % v["heavy_n"], v["rest_hit"], v["rest_n"],
        "НЕ ПРОВЕРЯЕМО (пар: тяжёлых %d из 2, остальных %d из 4)" % (v["heavy_n"], v["rest_n"]) if v["heavy_n"] < 2 or v["rest_n"] < 4 else
        "СБЫЛОСЬ" if v["heavy_ok"] and v["rest_hit"] >= 2 else "ПРОМАХ"))
    L.append("")
    # (g)
    g = check_g(T)
    L.append("(г) кратное снижение (пол в 2 раза и более при доходе не ниже -15%) отключением ОДНОЙ стороны - в обе эпохи Dukascopy С ТОЙ ЖЕ стороной - не более чем у двух пар из шести; "
             "где есть, сторона пола совпадает со слабой во всех эпохах (оценки по кривым)")
    for r in g["rows"]:
        L.append("    %-7s early: %-10s mid: %-10s -> %s%s" % (r["symbol"], "/".join(_side(x) for x in sorted(r["qual"].get("early", ()))) or "-",
                                                             "/".join(_side(x) for x in sorted(r["qual"].get("mid", ()))) or "-",
                                                             ("устойчиво (%s)" % "/".join(_side(x) for x in r["stable"])) if r["stable"] else
                                                             ("в обе эпохи, но РАЗНЫМИ сторонами" if r["diff_sides"] else "нет"),
                                                             ("; пол = слабая сторона во всех эпохах: %s" % ("да" if r["floor_is_weak"] else "нет")) if r["stable"] else ""))
    stab = [r for r in g["rows"] if r["stable"]]
    L.append("    -> устойчиво у %d из %d пар (названо: не более 2 из 6) -> %s" % (len(stab), len(g["rows"]), "НЕ ПРОВЕРЯЕМО (пар с двумя эпохами меньше шести)" if len(g["rows"]) < 6 else
                                                                                   "СБЫЛОСЬ" if len(stab) <= 2 and all(r["floor_is_weak"] for r in stab) else "ПРОМАХ"))
    L.append("")
    # (d)
    d = check_d(T)
    L.append("(д) отбор ног по первой эпохе НЕ переносится на вторую: предпроверка ранга пар (rank_signal) по годовому доходу/полу базы, все направления между эпохами")
    for r in d["rows"]:
        L.append("    %-5s -> %-5s: общих пар %d, %s" % (r["from"], r["to"], r["n"], "меньше четырёх - мера не считается" if r["allowed"] is None else
                                                      "rho %+.2f, drift/spread %s, %s" % (r["rho"] if r["rho"] is not None else float("nan"), "-" if r["ratio"] is None else "%.2f" % r["ratio"],
                                                                                         "РАЗРЕШЕНО" if r["allowed"] else "запрещено")))
    L.append("    -> ранжирование разрешено в %d из %d считанных направлений (названо: не переносится, то есть разрешено не более чем в половине) -> %s; перевес портфеля в пунктах "
             "не считается здесь - пункт 6 задачи T-508 (t485_reserve --history)" % (d["allowed_n"], d["done_n"], "НЕ ПРОВЕРЯЕМО (ни в одном направлении нет четырёх общих пар)" if not d["done_n"] else
                                                                        "СБЫЛОСЬ" if d["allowed_n"] * 2 <= d["done_n"] else "ПРОМАХ"))
    L.append("")
    # (e)
    e = check_e(T, Tr, Ta)
    L.append("(е) цель 1:1 (годовой доход/пол >= %.1f): база ниже цели хотя бы в одной эпохе Dukascopy у пяти пар из шести; рычаг (одно направление лотов сторон, ОДНО И ТО ЖЕ в обе эпохи, выбрано "
             "после факта) выводит на цель в ОБЕИХ эпохах не более чем у двух из шести; плечо 1:40 отнимает не меньше половины годового у трёх из четырёх пар, где пол - маржа" % TARGET)
    L.append("    пар с обеими эпохами Dukascopy: %d (%s)" % (len(e["pairs"]), ", ".join(e["pairs"])))
    L.append("    база ниже цели хотя бы в одной эпохе: %d из %d (%s) (названо: 5 из 6)" % (len(e["below"]), len(e["pairs"]), ", ".join(e["below"]) or "-"))
    L.append("    рычаг выводит на цель в обеих эпохах: %d из %d (%s) (названо: не более 2 из 6)" % (len(e["lever"]), len(e["pairs"]), "; ".join("%s %s" % (s, ", ".join("%g:%g" % x for x in ds[:3])) for s, ds in e["lever"]) or "-"))
    for sym, ds in e["lever"]:
        best = max(ds, key=lambda dirn: min((T[sym][era]["dirs"].get(dirn) or -1e9) for era in DUKA_ERAS))
        L.append("      рычаг %s %g:%g (доход / пол / сделок; база -> рычаг): %s" % (sym, best[0], best[1], "; ".join(
            "%s %.0f / %.0f / %d -> %.0f / %.0f / %d" % (era, T[sym][era]["income"], T[sym][era]["floor"], T[sym][era]["trades"],
                                                          *T[sym][era]["dirs_if"].get(best, (0.0, 0.0)), T[sym][era]["trades"]) for era in DUKA_ERAS)))
    for r in e["alfa"]:
        L.append("    %-7s %s -> %s%s" % (r["symbol"], "; ".join("%s: robo %.2f -> alfa %.2f (пол x%.2f)" % (c["era"], c["robo"], c["alfa"], c["floor_x"]) for c in r["cells"]),
                                        "пол - маржа" if r["margin"] else "пол не маржа", ", отнимает половину и больше в обеих" if r["half"] else ""))
    mc = [r for r in e["alfa"] if r["margin"]]
    L.append("    пар, где пол - маржа (пол на 1:40 >= %.1f раза выше, чем на 1:500, в обеих эпохах): %d; из них теряют половину и больше годового: %d (названо: 3 из 4)" % (
        MARGIN_CLASS, len(mc), sum(1 for r in mc if r["half"])))
    full = len(e["pairs"]) >= 6
    ok1, ok2 = len(e["below"]) >= 5, len(e["lever"]) <= 2
    ok3 = len(mc) >= 4 and sum(1 for r in mc if r["half"]) >= 3
    w = lambda ok, miss: "НЕ ПРОВЕРЯЕМО (пар с обеими эпохами %d из 6)" % len(e["pairs"]) if not full else "СБЫЛОСЬ" if ok else "ПРОМАХ (%s)" % miss     # noqa: E731
    L.append("    -> база: %s; рычаг: %s; плечо: %s" % (w(ok1, "%d из %d" % (len(e["below"]), len(e["pairs"]))), w(ok2, "%d пар" % len(e["lever"])),
                                                        w(ok3, "класс маржи: %d пар, теряют половину: %d" % (len(mc), sum(1 for r in mc if r["half"])))))
    L.append("")
    L.append("ЧИТАТЬ ТАК: эпохи early/mid - окна Dukascopy от трёх лет (до 2012 и до 2021+), ours - наша лента 2022-2026 (карточки T215); 'оценка' - по кривым сторон контрольного прогона "
             "(для выключения стороны она точна до единицы на USDJPY, T-508.1; для веса не 0 и не 1 - расхождение измерено пробой t508_weight_probe). Рычаг в (е) выбран ПОСЛЕ факта "
             "по эпохам: это верхняя граница, а не правило; правило выбирается только там, где предпроверка ранга разрешила.")
    return "\n".join(L) + "\n"


# ---- THE PAIRED VERDICT BY CALENDAR YEAR: a side-off rule judged window by window against the base of the SAME window (CLAUDE.md: paired) ----
def _year_slices(doc: dict) -> list:
    """[(year, start, end)] of the COMPLETE calendar years inside the run's window (a partial year is one event, not a window)."""
    a, b = _ep(doc["window"][0]), _ep(doc["window"][1])
    return [(y, _ep("%d-01-01" % y), _ep("%d-01-01" % (y + 1))) for y in range(int(doc["window"][0][:4]), int(doc["window"][1][:4]) + 1)
            if _ep("%d-01-01" % y) >= a and _ep("%d-01-01" % (y + 1)) <= b]


def _slice_stats(full: dict, s: int, e: int) -> dict | None:
    """One calendar year of a continuous leg: liquidation income (closed + the change of the floating across the year), closed income (the other
    extreme of the window edge, edge_columns), the piggy floor of the year and the trades. A position carried in from the year before is part of it."""
    before = [h for h in full["hours"] if h[0] < s]
    sl = _cut(full, s, e)
    if not sl["hours"]:
        return None
    closed = sum(p for _t, p in sl["cycles"])
    return {"liq": closed + sl["hours"][-1][1] - (before[-1][1] if before else 0.0), "closed": closed, "floor": measure(sl)["floor"], "trades": len(sl["cycles"])}


_YEAR_CACHE: dict = {}


def _year_stats(doc: dict, keep: tuple) -> dict:
    """{year: _slice_stats} of the run with only the `keep` sides, memoised per (run, sides, book view): a report asks the same arm many times."""
    import t354_short_ladder as S
    key = (doc["symbol"], tuple(doc["window"]), doc.get("tape"), tuple(keep), BOOK, id(S.carry_floating))      # T-525 (dw-12 A-F11): the reading is part of the key, a process that swaps it (t524_reprint) must not get the other one back
    if key not in _YEAR_CACHE:
        full = _leg(doc, keep)
        _YEAR_CACHE[key] = {y: _slice_stats(full, s, e) for y, s, e in _year_slices(doc)}
    return _YEAR_CACHE[key]


def paired_years(doc: dict, off: str | None) -> list:
    """Per complete calendar year of the run: the base leg against the leg with the side `off` ('long' = buy, 'short' = sell) switched off (the
    ESTIMATE by the curves, exact for a side off, T-508.1), judged by edge_columns.wins_both: the arm wins only if its income/floor is better under
    BOTH extremes of the window edge. [{year, base, arm, word}]."""
    from edge_columns import wins_both, verdict_word
    keep = tuple(k for k in ("long", "short") if k != off)
    sb, sa = _year_stats(doc, ("long", "short")), _year_stats(doc, keep)
    out = []
    for y, _s, _e in _year_slices(doc):
        b, a = sb.get(y), sa.get(y)
        if not b or not a or not b["floor"] or not a["floor"]:
            continue
        wl, wc = wins_both({"liquidation": a["liq"], "closed": a["closed"]}, {"liquidation": b["liq"], "closed": b["closed"]}, a["floor"], b["floor"])
        out.append({"year": y, "base": b, "arm": a, "word": verdict_word(wl, wc), "won": wl and wc, "lost": not (wl or wc)})
    return out


def paired_report(symbols: list) -> str:
    """Two structural rules - 'switch off the WEAK side of ANOTHER era' and 'switch off the side that held the FLOOR in ANOTHER era' - judged by
    calendar year inside every era, each against the base and against the control arm (the OTHER side off: separates the lever from 'trade less',
    T-311). The rule is recomputed from the other era at every decision (CLAUDE.md: rules, not lists)."""
    L = ["T-508 PAIRED BY CALENDAR YEAR: A SIDE-OFF RULE OF ANOTHER ERA, JUDGED YEAR BY YEAR AGAINST THE BASE OF THE SAME YEAR (piggy bank; win = better income/floor under BOTH edge readings)",
         "ПРОИСХОЖДЕНИЕ: scripts/t508_floor_levers.py --paired, %s, прогоны logs/t485_hist и карточки T215 control; пары: %s; %s" % (
             dt.datetime.now().strftime("%Y-%m-%d %H:%M"), ", ".join(symbols), _book_note()), ""]
    total = {}
    for sym in symbols:
        picks = _era_views(era_docs(sym, True), strict=False)          # measured on d["window"] (year slices subtract the carried-in floating), never cut at the common dates
        sf = {e: side_facts(d, _ep(d["window"][0]), _ep(d["window"][1])) for e, d in picks.items()}
        for ej, dj in picks.items():
            for ei in picks:
                if ei == ej:
                    continue
                for rule, side in (("слабая", sf[ei]["weak_side"]), ("пола", sf[ei]["floor_side"])):
                    if side is None:
                        continue
                    cells = {}
                    for arm_name, off in (("рычаг", side), ("контроль (другая сторона)", "short" if side == "long" else "long")):
                        yrs = paired_years(dj, off)
                        if not yrs:
                            continue
                        w, lo = sum(1 for y in yrs if y["won"]), sum(1 for y in yrs if y["lost"])
                        cells[arm_name] = (w, len(yrs) - w - lo, lo, len(yrs), sum(y["base"]["liq"] for y in yrs), sum(y["arm"]["liq"] for y in yrs),
                                           sorted(y["base"]["floor"] for y in yrs)[len(yrs) // 2], sorted(y["arm"]["floor"] for y in yrs)[len(yrs) // 2],
                                           sum(y["base"]["trades"] for y in yrs), sum(y["arm"]["trades"] for y in yrs))
                        tot = total.setdefault((rule, arm_name), [0, 0, 0])
                        tot[0] += w
                        tot[1] += len(yrs) - w - lo
                        tot[2] += lo
                    if cells:
                        L.append("%-7s эра %-5s по правилу '%s сторона эры %-5s' (выключается %s):" % (sym, ej, rule, ei, _side(side)))
                        for arm_name, c in cells.items():
                            L.append("    %-26s лет %d: выиграла %d, зависит от среза %d, проиграла %d | доход %+.0f -> %+.0f (%s) | медианный пол %.0f -> %.0f (%s) | сделок %d -> %d" % (
                                arm_name, c[3], c[0], c[1], c[2], c[4], c[5], "%+.0f%%" % (100.0 * (c[5] - c[4]) / c[4]) if c[4] > 0 else "-",
                                c[6], c[7], "%+.0f%%" % (100.0 * (c[7] - c[6]) / c[6]) if c[6] > 0 else "-", c[8], c[9]))
        L.append("")
    L.append("ИТОГО по всем парам, эпохам и источникам правила (годовые окна): " + "; ".join(
        "%s / %s: выиграла %d, зависит %d, проиграла %d" % (k[0], k[1], v[0], v[1], v[2]) for k, v in sorted(total.items())))
    L += ["", "ЧИТАТЬ ТАК: окно - целый календарный год внутри эры (неполные годы не судятся); доход - ликвидация (закрытые + изменение плавающего за год), вердикт парный на том же годе и "
              "только в обеих крайностях среза (закрытый доход и ликвидация); 'доход' и 'пол' - две половины отношения отдельно, сделки - цена оборота; рука без стороны - ОЦЕНКА по кривым "
              "(точна до единицы, T-508.1); 'контроль' - выключена ДРУГАЯ сторона: если он выигрывает так же, рычаг - это 'торговать меньше'."]
    return "\n".join(L) + "\n"


# ---- THE PORTFOLIO VIEW: the floor of several legs on ONE account against the sum of their own floors (the diversification) ------------------
def _window_leg(doc: dict, a: int, b: int) -> dict:
    """The leg of a run cut to [a, b): hours, cycles, and the floating carried in at `a` (0 for a run that begins there: a clean start)."""
    full = _leg(doc)
    before = [h for h in full["hours"] if h[0] < a]
    leg = _cut(full, a, b)
    leg["fl0"] = before[-1][1] if before else 0.0
    leg["carried"] = bool(before) and abs(leg["fl0"]) > 1e-9
    return leg


def _joint_leg(legs: list) -> dict:
    """The SUM of legs on one account, on the union of their hours: a leg carries its last floating and margin over an hour it has no row for
    (margins add up: different symbols never net each other). Cycles are pooled."""
    eps = sorted({h[0] for lg in legs for h in lg["hours"]})
    ptr, fl, mg, hours = [0] * len(legs), [0.0] * len(legs), [0.0] * len(legs), []
    for e in eps:
        for i, lg in enumerate(legs):
            hs = lg["hours"]
            while ptr[i] < len(hs) and hs[ptr[i]][0] <= e:
                fl[i], mg[i] = hs[ptr[i]][1], hs[ptr[i]][2]
                ptr[i] += 1
        hours.append((e, sum(fl), sum(mg)))
    return {"hours": hours, "cycles": sorted(c for lg in legs for c in lg["cycles"]), "fl0": sum(lg.get("fl0", 0.0) for lg in legs),
            "carried": any(lg.get("carried") for lg in legs)}


def _row_of(leg: dict, years: float) -> dict:
    m = measure(leg)
    inc = m["income"] - leg.get("fl0", 0.0)                     # liquidation income of the window: closed + terminal floating - the floating carried in
    return {"income": inc, "floor": m["floor"], "trades": m["trades"], "carried": leg.get("carried", False),
            "yearly": (inc / years) / m["floor"] if m["floor"] > 0 else None}


def _pct(vals: list, x: float) -> float:
    """Share of `vals` below x, ties counting half: where the chosen subset stands among all subsets of its size."""
    return 100.0 * (sum(1 for v in vals if v < x) + 0.5 * sum(1 for v in vals if v == x)) / len(vals) if vals else float("nan")


def portfolio_era(docs: dict, ks=(3, 4)) -> dict | None:
    """One era of the portfolio view: {sym: document} -> per-leg rows on the COMMON window of the era, the joint row of all legs, and the joint
    row of EVERY subset of each size in ks (the random-subset control, exact instead of sampled). None when the common window is under three years."""
    import itertools
    a = max(_ep(d["window"][0]) for d in docs.values())
    b = min(_ep(d["window"][1]) for d in docs.values())
    years = (b - a) / _YEAR
    if years < 3.0 or len(docs) < 3:
        return None
    legs = {s: _window_leg(d, a, b) for s, d in docs.items()}
    names = sorted(legs)
    out = {"a": a, "b": b, "years": years, "rows": {s: _row_of(legs[s], years) for s in names}, "all": _row_of(_joint_leg([legs[s] for s in names]), years),
           "subsets": {}}
    for k in ks:
        if 2 <= k < len(names):
            out["subsets"][k] = {c: _row_of(_joint_leg([legs[s] for s in c]), years) for c in itertools.combinations(names, k)}
    return out


def common_runs(era: str, symbols: list, log=print) -> list:
    """Run, one after another, the clean-started common-window run of every leg whose own era window began before the common start (a leg that starts
    at or after it is clean already). Already saved runs are skipped; a leg whose tape window is not signed yet is named and skipped. Returns the paths."""
    import t485_reserve as T
    d0, d1 = COMMON_ERA[era]
    out = []
    for sym in symbols:
        pick = _era_pick(era_docs(sym, False)).get(era)
        if pick is not None and pick["window"][0] >= d0:
            log("[T-508] %s: окно эры начинается %s, не раньше общего %s - чистый старт уже есть" % (sym, pick["window"][0], d0))
            continue
        path = T.hist_path(sym, d0, d1, sub="common")
        if T.resume(path, T.doc_identity(sym), log=log):                  # dw-11 M5: by content (champion, empty patch), not by name
            log("[T-508] %s: общее окно %s..%s уже посчитано" % (sym, d0, d1))
            out.append(path)
            continue
        try:
            out.append(T.run_history(sym, d0, d1, log=log, sub="common"))
        except SystemExit as e:
            log("[T-508] %s: общее окно %s..%s НЕ посчитано: %s" % (sym, d0, d1, str(e)[:200]))
    return out


def portfolio_report(symbols: list, ks=(3, 4)) -> str:
    """Portfolio view by era: the joint piggy floor of the pairs on one account on the common window of the era against the sum of their own floors
    (the diversification), the joint yearly income/floor, every subset of size ks (exact random-subset control), and the subset chosen by ANOTHER era's
    yearly ratio judged against that distribution (T-508 item 6: does the choice of legs transfer between eras)."""
    picks = {s: _era_pick(era_docs(s, True)) for s in symbols}
    eras = {}
    L = ["T-508 PORTFOLIO: THE FLOOR OF SEVERAL PAIRS ON ONE ACCOUNT AGAINST THE SUM OF THEIR OWN FLOORS (piggy bank; one window per era = the common part of the legs' windows)",
         "ПРОИСХОЖДЕНИЕ: scripts/t508_floor_levers.py --portfolio, %s, прогоны logs/t485_hist и карточки T215 control; пары: %s; %s" % (
             dt.datetime.now().strftime("%Y-%m-%d %H:%M"), ", ".join(symbols), _book_note()), ""]
    for e in ERAS:
        docs = {s: picks[s][e] for s in symbols if e in picks[s]}
        for s in list(docs):
            cd = _common_doc(s, e) if docs[s]["window"][0] < COMMON_ERA.get(e, ("0000-00-00",))[0] else None
            if cd is not None:
                docs[s] = cd                                                    # a clean start from the common date replaces a run that began earlier
        r = portfolio_era(docs, ks) if docs else None
        if r is None:
            L += ["ЭПОХА %s: ног %d, общее окно короче трёх лет или ног меньше трёх - не считается" % (e, len(docs)), ""]
            continue
        eras[e] = r
        L.append("ЭПОХА %s, общее окно %s..%s (%.1f лет), ног %d" % (e, dt.datetime.fromtimestamp(r["a"], dt.timezone.utc).strftime("%Y-%m-%d"),
                                                                 dt.datetime.fromtimestamp(r["b"], dt.timezone.utc).strftime("%Y-%m-%d"), r["years"], len(r["rows"])))
        L.append("  %-8s %10s %10s %8s %8s  %s" % ("нога", "доход", "пол", "год д/п", "циклов", "старт окна"))
        for s, x in r["rows"].items():
            L.append("  %-8s %10.0f %10.0f %8s %8d  %s" % (s, x["income"], x["floor"], "-" if x["yearly"] is None else "%.2f" % x["yearly"], x["trades"],
                                                          "с позицией с прошлого старта (прогон начался раньше окна)" if x["carried"] else "чистый"))
        sm = sum(x["floor"] for x in r["rows"].values())
        al = r["all"]
        L.append("  ПОРТФЕЛЬ ВСЕХ %d: доход %.0f, пол %.0f, год д/п %s, сделок %d; сумма собственных полов %.0f, разнос (сумма полов / общий пол) x%.2f; "
                 "средний год д/п ног %.2f" % (len(r["rows"]), al["income"], al["floor"], "-" if al["yearly"] is None else "%.2f" % al["yearly"], al["trades"], sm,
                                              sm / al["floor"] if al["floor"] else float("nan"),
                                              sum((x["yearly"] or 0.0) for x in r["rows"].values()) / len(r["rows"])))
        for k, subs in r["subsets"].items():
            ys = sorted((x["yearly"] or -1e9, c) for c, x in subs.items())
            L.append("  подмножества по %d (их %d, все перебраны): год д/п min %.2f, медиана %.2f, max %.2f; лучшее %s (%.2f), худшее %s (%.2f)" % (
                k, len(ys), ys[0][0], ys[len(ys) // 2][0], ys[-1][0], "+".join(ys[-1][1]), ys[-1][0], "+".join(ys[0][1]), ys[0][0]))
        L.append("")
    L.append("ПЕРЕНОС ОТБОРА НОГ МЕЖДУ ЭПОХАМИ: берутся k ног с лучшим годовым д/п в эпохе ОТКУДА (из ног, что есть в обеих эпохах) и судятся в эпохе КУДА среди всех подмножеств "
             "того же размера из тех же ног; перевес - разница с медианой подмножеств, перцентиль - сколько подмножеств хуже выбранного")
    for ea in ERAS:
        for eb in ERAS:
            if ea == eb or ea not in eras or eb not in eras:
                continue
            common = [s for s in eras[ea]["rows"] if s in eras[eb]["rows"] and eras[ea]["rows"][s]["yearly"] is not None]
            for k in ks:
                if k not in eras[eb]["subsets"] or len(common) <= k:
                    continue
                pick = tuple(sorted(sorted(common, key=lambda s: -eras[ea]["rows"][s]["yearly"])[:k]))
                pool = {c: x for c, x in eras[eb]["subsets"][k].items() if set(c) <= set(common)}
                if pick not in pool:
                    continue
                vals = [x["yearly"] if x["yearly"] is not None else -1e9 for x in pool.values()]
                med = sorted(vals)[len(vals) // 2]
                got = pool[pick]["yearly"]
                L.append("  %-5s -> %-5s k=%d: выбраны %s, год д/п в эпохе куда %.2f, медиана %d подмножеств %.2f, перевес %+.2f, перцентиль %.0f" % (
                    ea, eb, k, "+".join(pick), got if got is not None else float("nan"), len(vals), med, (got if got is not None else float("nan")) - med,
                    _pct(vals, got if got is not None else -1e9)))
    L += ["", "ЧИТАТЬ ТАК: общий пол - наименьший капитал, с которым копилка переживает СУММУ ног на одном счёте (часы объединены по времени, плавающий и маржа складываются); "
              "разнос больше единицы - ноги не падают вместе. Нога 'с позицией с прошлого старта' - её прогон начался раньше общего окна, и окно начинается с уже открытых циклов "
              "(доход окна = закрытые + плавающий на конце - плавающий на входе); чистый старт у всех даст перепрогон ног с общей даты - ДОЛГ T-508. Подмножества перебраны целиком, "
              "поэтому 'случайный поднабор' здесь точное распределение, а не выборка."]
    return "\n".join(L) + "\n"


def all_reports(symbols: list, outdir: str, log=print) -> list:
    """Every T-508 report of the pairs' eras in one go - the files a FINDINGS entry cites: the structure table (lab view and the Alfa book), the
    eras table, the pairs table, the paired-by-year verdicts, the portfolio and the predictions. One failing report does not stop the others."""
    os.makedirs(outdir, exist_ok=True)
    out = []

    def put(name, fn, view=None):
        try:
            with _book(view):
                text = fn()
        except (SystemExit, Exception) as e:                            # noqa: BLE001 - a report that fails is named, the rest still run
            log("[T-508] %s НЕ ПОСТРОЕН: %r" % (name, e))
            return
        path = os.path.join(outdir, name)
        with io.open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        log("[T-508] %s" % path)
        out.append(path)

    def structure():
        rows = [era_row(d) for s in symbols for d in load_docs(s)]
        return render(rows) if rows else "нет прогонов с кривыми по сторонам в %s\n" % HIST_DIR
    put("T508_structure_duka.txt", structure)
    put("T508_structure_duka_alfa.txt", structure, "alfa")
    put("T508_eras_duka.txt", lambda: eras_report(symbols, True))
    put("T508_pairs_duka.txt", lambda: pairs_report(symbols))
    put("T508_paired_years.txt", lambda: paired_report(symbols))
    put("T508_portfolio_duka.txt", lambda: portfolio_report(symbols))
    put("T508_verdicts.txt", lambda: verdicts_report(symbols))
    return out


def leg_summary(doc: dict) -> tuple:
    """(hours, cycles, sum of cycle profits, worst floating) of the summed leg: what must not move when a window is re-run on code
    that changes nothing for the champion (T-501 touches only cycles with mid-cycle pieces)."""
    hrs, cyc = doc["leg"]["hours"], doc["leg"]["cycles"]
    return (len(hrs), len(cyc), round(sum(c[1] for c in cyc), 2), round(min((h[1] for h in hrs), default=0.0), 2))


def rerun_history(symbols: list, log=None) -> list:
    """Re-run every saved window of the pairs on the CURRENT code so that the file also carries the per-side curves (runs saved before
    30.09 have only the sum). The old and the new summed leg are compared window by window and the verdict is printed: a window whose
    numbers moved is a finding (the engine or the tape changed), not a formatting matter. Returns [(symbol, window, same)].

    The re-run is written BESIDE the old file (t485_reserve.run_history never overwrites, dw-11 L11, 02.10.2026) and replaces it only on "СОВПАЛО"; on
    "РАЗОШЛОСЬ" both documents stay - the old one is the evidence of the divergence (until dw-11 it was overwritten by the re-run it disagreed with)."""
    import t485_reserve as T
    log = log or (lambda m: print(m, flush=True))
    res = []
    for sym in symbols:
        for p in sorted(glob.glob(os.path.join(HIST_DIR, "%s_*.json.gz" % sym))):
            with gzip.open(p, "rt", encoding="utf-8") as f:
                old = json.load(f)
            d0, d1 = old["window"]
            before = leg_summary(old)
            out = T.run_history(sym, d0, d1, log=log)
            with gzip.open(out, "rt", encoding="utf-8") as f:
                after = leg_summary(json.load(f))
            same = before == after
            if out != p:
                if same:
                    os.replace(out, p)
                else:
                    log("[T-508] %s %s..%s: старый документ оставлен как улика %s, новый лежит рядом %s" % (sym, d0, d1, os.path.basename(p), os.path.basename(out)))
            log("[T-508] %s %s..%s: до %s, после %s -> %s" % (sym, d0, d1, before, after, "СОВПАЛО" if same else "РАЗОШЛОСЬ"))
            res.append((sym, (d0, d1), same))
    return res


def _book_stop_out_checks() -> list:
    """T-607: the failed checks (named) of the BOOK view's stop-out. A synthetic leg: a profit take of 500 at hour 5 (the piggy bank withdraws it at once; a monthly or accumulating machine would
    keep it as a cushion), then a floating of -1000 at hours 10-12 under a constant margin of 2000. The machine dies at the dip when 100 x (capital - 1000) / 2000 < stop-out, so the floor is
    1000 + 2000 x stop-out / 100: 2000 at 50, 2620 at 81, 1000 at 0. The book terms are injected into the module cache (no baseline file is read) and restored.
    A second leg pins the CYCLES the machine gets (the reader of T-607, 19.10: a mutant that dropped them or doubled their profits survived): a loss of -500 at hour 4 (it stays on the account), a profit of +200 at hour 8 (it is
    below the deposit, so nothing leaves), a floating of -300 at hours 20-22 under a margin of 1000. The machine dies at the dip when 100 x (capital - 300 - 300) / 1000 < stop-out: floor 600 + 10 x stop-out, i.e. 1100 at 50, 1410 at 81,
    1415 at 81.5, 1250 at 65, 600 at 0; without the cycles 300 + 10 x stop-out, without the profit 800 + ..., without the loss 300 + ..., with every cycle doubled 1810 at 81 (only the profit one 1310)."""
    bad = []

    def check(name, cond):
        if not cond:
            bad.append(name)
    global BOOK
    t0 = _ep("2012-03-05")
    H = 3600
    n = 48
    leg = {"hours": [(t0 + i * H, -1000.0 if 10 <= i <= 12 else 0.0, 2000.0) for i in range(n)], "cycles": [(t0 + 5 * H, 500.0)]}
    old_book, old_terms = BOOK, dict(_TERMS)
    try:
        floors = {}
        for name, book, so in (("lab", None, None), ("robo", "robo", 50.0), ("alfa", "alfa", 81.0), ("free", "alfa", 0.0)):
            BOOK = book
            _TERMS.clear()
            if so is not None:
                _TERMS[book] = {"stop_out": so, "x_over_c": 1.0}
            floors[name] = measure(leg)["floor"]
        check("the lab view is the machine at 50: floor 2000", 2000.0 <= floors["lab"] <= 2001.0)
        check("the robo view (stop-out 50) is the lab's floor", abs(floors["robo"] - floors["lab"]) < 1e-9)
        check("the alfa view runs the machine at 81: floor 2620, not the lab's 50", 2620.0 <= floors["alfa"] <= 2621.0 and floors["alfa"] - floors["lab"] > 500.0)
        check("a stop-out of 0 is a value, not 'not set': floor 1000", 1000.0 <= floors["free"] <= 1001.0)
        leg2 = {"hours": [(t0 + i * H, -300.0 if 20 <= i <= 22 else 0.0, 1000.0) for i in range(n)], "cycles": [(t0 + 4 * H, -500.0), (t0 + 8 * H, 200.0)]}
        f2 = {}
        for name, book, so in (("lab", None, None), ("alfa", "alfa", 81.0), ("alfa_frac", "alfa", 81.5), ("robo_moved", "robo", 65.0), ("free", "alfa", 0.0)):
            BOOK = book
            _TERMS.clear()
            if so is not None:
                _TERMS[book] = {"stop_out": so, "x_over_c": 1.0}
            f2[name] = measure(leg2)["floor"]
        check("a loss cycle then a profit cycle reach the machine with their profits: lab floor 1100", 1100.0 <= f2["lab"] <= 1101.0)
        check("the same cycles at the alfa level 81: floor 1410", 1410.0 <= f2["alfa"] <= 1411.0)
        check("the level is not truncated to an integer: 81.5 gives 1415", 1415.0 <= f2["alfa_frac"] <= 1416.0)
        check("the level is the book's whatever the book: robo moved to 65 gives 1250", 1250.0 <= f2["robo_moved"] <= 1251.0)
        check("a stop-out of 0 on the cycle leg: floor 600", 600.0 <= f2["free"] <= 601.0)
        BOOK = ""
        check("an empty book name is the lab view", measure(leg)["floor"] == floors["lab"])
        BOOK = "alfa"
        _TERMS.clear()
        _TERMS["alfa"] = {"stop_out": 81.0, "x_over_c": 1.0}
        m_ = measure({"hours": [], "cycles": []})
        check("a leg without hours has no floor in any view", m_["floor"] == 0.0)
        # the terms are read once per process and refused, not defaulted, when the baseline is missing
        import t268_mutual_aid as M0
        real_terms, calls = M0.broker_terms, []

        def fake_terms(b, path=None):
            calls.append(b)
            if b == "ghost":
                raise SystemExit("no baseline")
            return {"stop_out": 81.0, "x_over_c": 1.0}
        M0.broker_terms = fake_terms
        try:
            BOOK = "alfa"
            _TERMS.clear()
            a1, a2 = _book_stop_out(), _book_stop_out()
            check("the book's terms are read once and cached", a1 == a2 == 81.0 and calls == ["alfa"])
            BOOK = "ghost"
            try:
                _book_stop_out()
                refused = False
            except SystemExit:
                refused = True
            check("a book without a baseline is refused, never a silent 50", refused)
        finally:
            M0.broker_terms = real_terms
    finally:
        BOOK = old_book
        _TERMS.clear()
        _TERMS.update(old_terms)
    check("the module switch and the terms cache are restored", BOOK == old_book and _TERMS == old_terms)
    return bad


def _close_stamp_checks() -> list:
    """T-651: a closed cycle is booked at the START of the curve hour that contains its close (named checks: a mutant is killed by a check of its own).
    The leg below tells the three rules apart by the piggy floor: basket A (buy) floats -1000 on the rows 00:00..09:00 and closes at 10:37 with -1000;
    basket B (sell) floats -500 on the row 10:00 only. Margin 5 a side on every row (10 together), stop-out 50 percent (5 of equity needed).
      hour rule   (A booked at row 10:00): row 10:00 = capital - 1000 - 500 -> floor ~ 1505
      date rule   (A booked at 00:00):     rows 00..09 = capital - 1000 - 1000 -> floor ~ 2005 (the old, too early)
      second rule (A booked at row 11:00): row 10:00 = capital - 500, rows 00..09 = capital - 1000 -> floor ~ 1005 (one row late)"""
    bad = []

    def check(name, ok):
        if not ok:
            bad.append(name)
    t0 = _ep("2010-03-01")
    check("a time inside an hour is floored to the hour start", _close_ep("2010-03-01T10:37:12.276000000") == t0 + 10 * HOUR)
    check("the space-separated form reads the same", _close_ep("2010-03-01 10:37:12") == t0 + 10 * HOUR)
    check("a close exactly on the hour stays on it", _close_ep("2010-03-01T11:00:00") == t0 + 11 * HOUR)
    check("a date alone is its midnight", _close_ep("2010-03-01") == t0)
    check("an epoch number is floored too", _close_ep(t0 + 10 * HOUR + 2232) == t0 + 10 * HOUR)
    n = 24
    ep = [t0 + i * HOUR for i in range(n)]
    lf = [-1000.0 if i < 10 else 0.0 for i in range(n)]
    sf = [-500.0 if i == 10 else 0.0 for i in range(n)]
    raw = [{"direction": 1, "closed": True, "profit": -1000.0, "open_time": "2010-02-28T22:00:00", "close_time": "2010-03-01T10:37:12.276000000"}]
    doc = {"symbol": "STAMP", "window": ["2010-03-01", "2010-03-02"], "arm": "control", "cycles_raw": raw,
           "leg": {"hours": [(ep[i], lf[i] + sf[i], 10.0) for i in range(n)], "cycles": [(t0 + 10 * HOUR + 2232, -1000.0)]},
           "sides": {"long": {"hour_epoch": ep, "floating_close": lf, "floating_min": lf, "margin_close": [5.0] * n},
                     "short": {"hour_epoch": ep, "floating_close": sf, "floating_min": sf, "margin_close": [5.0] * n}}}
    lg = _leg(doc)
    check("_leg books the cycle at the hour of its close", lg["cycles"] == [(t0 + 10 * HOUR, -1000.0)])
    check("_leg_w books it at the same hour", _leg_w(doc, 1.0, 1.0)["cycles"] == [(t0 + 10 * HOUR, -1000.0)])
    f = measure(lg)["floor"]
    check("the piggy floor is the hour rule's ~1505 (date rule 2005, second rule 1005), got %.1f" % f, abs(f - 1505.0) < 1.0)
    nos = dict(doc)
    nos.pop("sides")
    check("a run without per-side curves books its leg cycles by the same hour rule", _leg(nos)["cycles"] == [(t0 + 10 * HOUR, -1000.0)])
    check("side_facts counts the cycle inside its window", side_facts(doc, t0, t0 + 86400)["long"]["closed_income"] == -1000.0)
    return bad


def self_test() -> int:
    import tempfile
    d = tempfile.mkdtemp(prefix="t508_")
    t0 = _ep("2010-01-01")
    H = 3600
    n = 24 * 60
    # long side: flat, then a deep dip at hour 500; short side: small dip; cycles: long loses, short earns
    long_fl = [0.0] * n
    short_fl = [0.0] * n
    for i in range(500, 510):
        long_fl[i] = -800.0
    for i in range(900, 905):
        short_fl[i] = -50.0
    doc = {"symbol": "TST", "window": ["2010-01-01", "2011-01-01"], "arm": "control",
           "leg": {"hours": [(t0 + i * H, long_fl[i] + short_fl[i], 10.0) for i in range(n)], "cycles": []},
           "sides": {"long": {"hour_epoch": [t0 + i * H for i in range(n)], "floating_close": long_fl, "floating_min": long_fl,
                              "margin_close": [5.0] * n},
                     "short": {"hour_epoch": [t0 + i * H for i in range(n)], "floating_close": short_fl, "floating_min": short_fl,
                               "margin_close": [5.0] * n}},
           "cycles_raw": [{"direction": 1, "closed": True, "profit": -100.0, "close_time": "2010-06-01T00:00:00"},
                          {"direction": -1, "closed": True, "profit": 900.0, "close_time": "2010-07-01T00:00:00"},
                          {"direction": -1, "closed": True, "profit": 300.0, "close_time": "2010-09-01T00:00:00"}]}
    r = era_row(doc)
    assert r["sides"]["floor_side"] == "long" and r["sides"]["weak_side"] == "long", r["sides"]
    assert abs(r["income"] - 1100.0) < 1e-6 and r["floor"] > 0 and r["worst"] == 800.0, r
    # with the long side off the floor is set by the short dip and the income is the short side's alone
    eb = r["est_nobuy"]
    assert abs(eb["income"] - 1200.0) < 1e-6 and eb["floor"] < r["floor"], (eb, r["floor"])
    assert r["yearly"] is not None and eb["yearly"] > r["yearly"], (r["yearly"], eb["yearly"])
    txt = render([r])
    assert "TST" in txt and "ПРОИСХОЖДЕНИЕ" in txt
    # a run without per-side curves (saved before 30.09) is skipped by the loader
    hp = os.path.join(d, "TST_2010-01-01_2011-01-01.json.gz")
    with gzip.open(hp, "wt", encoding="utf-8") as f:
        json.dump({"symbol": "TST", "window": ["2010-01-01", "2011-01-01"], "leg": {"hours": [[1, 0.0, 0.0]], "cycles": []}}, f)
    global HIST_DIR
    old, HIST_DIR = HIST_DIR, d
    try:
        assert load_docs("TST", need_sides=True) == [] and len(load_docs("TST")) == 1
    finally:
        HIST_DIR = old
    fr = frontier(doc)
    bw = fr[0]
    assert bw[0] == 0.0 and bw[1] == 1.0, fr[:3]         # the long side loses and holds the floor: off
    base = next(x for x in fr if x[0] == 1.0 and x[1] == 1.0)
    assert abs(base[2] - r["income"]) < 1e-6 and abs(base[3] - r["floor"]) < 1e-6, (base, r["income"], r["floor"])   # (1, 1) is the run itself
    assert leg_summary(doc) == (n, 3, 1100.0, -800.0) or leg_summary(doc)[:2] == (n, 0), leg_summary(doc)
    # the eras of the pairs view: ours, mid (to 2021+), early (from before 2012, three years at least); a short window is no era
    assert _era_of({"window": ["2022-06-01", "2026-07-15"], "tape": "наша"}) == "ours"
    assert _era_of({"window": ["2015-01-20", "2022-05-01"]}) == "mid" and _era_of({"window": ["2009-07-20", "2016-01-10"]}) == "early"
    assert _era_of({"window": ["2008-02-01", "2009-05-10"]}) is None and _era_of({"window": ["2013-07-01", "2015-12-01"]}) is None
    # the trades column: the closed cycles of the leg, and of the leg with a side off
    assert r["trades"] == 3 and r["est_nobuy"]["trades"] == 2 and r["est_nosell"]["trades"] == 1, (r["trades"], r["est_nobuy"], r["est_nosell"])
    # the prediction checks on synthetic facts (no runs needed): (a) three of three, (b) the ratio band, (v) floor multiples, (g) the same side in both
    # eras, (d) the rank transfer, (e) the target and the leverage
    def fx(floor, income, fside, wside, nobuy=None, nosell=None, dirs=None, yearly=None):
        return {"symbol": "X", "window": ["2008-02-01", "2015-02-01"], "tape": "duka", "years": 7.0, "income": income, "floor": floor,
                "yearly": (income / 7.0) / floor if yearly is None else yearly, "trades": 10, "floor_side": fside, "weak_side": wside,
                "est": {"nobuy": nobuy, "nosell": nosell}, "dirs": dirs or {}}
    est = lambda fl, inc: {"income": inc, "floor": fl, "yearly": (inc / 7.0) / fl, "trades": 5}           # noqa: E731
    Tt = {"AAA": {e: fx(1000.0, 4000.0, "long" if e != "mid" else "short", "short", nosell=est(400.0, 3800.0)) for e in ERAS},
          "BBB": {"early": fx(1000.0, 4000.0, "long", "long"), "mid": fx(1000.0, 4000.0, "long", "short"), "ours": fx(100.0, 400.0, "long", "short")}}
    ca = check_a(Tt)
    assert [(x["symbol"], x["weak_const"], x["floor_const"]) for x in ca["rows"]] == [("AAA", True, False), ("BBB", False, True)], ca
    cb = check_b({"early": fx(1000.0, 4000.0, "short", "short", nosell=est(450.0, 3900.0)), "mid": fx(1000.0, 4000.0, "long", "short", nosell=est(900.0, 4000.0))})
    assert cb["rows"][0]["ok"] and not cb["rows"][1]["ok"] and not cb["ok"] and cb["rows"][0]["src"] == "оценка", cb
    cb2 = check_b({"early": fx(1000.0, 4000.0, "short", "short"), "mid": fx(1000.0, 4000.0, "short", "short")},
                  {"early": {"income": 4100.0, "floor": 500.0}, "mid": {"income": 3900.0, "floor": 480.0}})
    assert cb2["ok"] and cb2["rows"][0]["src"] == "измерено", cb2                                           # a measured arm beats the estimate
    cv = check_v(Tt)
    assert {x["symbol"]: round(x["max"], 1) for x in cv["rows"]} == {"AAA": 1.0, "BBB": 10.0}, cv           # AAA: equal floors everywhere; BBB: ours is 10 times lower
    assert (cv["heavy_n"], cv["rest_n"], cv["rest_hit"]) == (0, 2, 1), cv
    cg = check_g(Tt)
    row = next(x for x in cg["rows"] if x["symbol"] == "AAA")
    assert row["stable"] == ["short"] and not row["floor_is_weak"], row                                    # the cut holds in both eras, but the floor side moves between eras
    Tg = {"AAA": {e: fx(1000.0, 4000.0, "short", "short", nosell=est(400.0, 3800.0)) for e in ERAS}}
    rg = check_g(Tg)["rows"][0]
    assert rg["stable"] == ["short"] and rg["floor_is_weak"], rg                                           # floor /2.5 at income -5%, the same side, floor side = weak side
    Tg["AAA"]["mid"]["est"]["nosell"] = est(900.0, 3800.0)
    assert check_g(Tg)["rows"][0]["stable"] == [], "a cut in one era only is not stable"
    Td = {s: {"early": fx(1000.0, 1000.0 * (i + 1) * 7.0, "long", "long"), "mid": fx(1000.0, 1000.0 * (i + 1) * 7.0, "long", "long"),
              "ours": fx(1000.0, 1000.0 * (6 - i) * 7.0, "long", "long")} for i, s in enumerate(("P1", "P2", "P3", "P4", "P5"))}
    cd = check_d(Td)
    by = {(x["from"], x["to"]): x for x in cd["rows"]}
    assert by[("early", "mid")]["allowed"] is True and by[("early", "ours")]["allowed"] is False, by           # same order carries, the reversed one does not
    assert check_d({"P1": Td["P1"]})["rows"][0]["allowed"] is None                                          # fewer than four pairs: no measure
    Te = {"AAA": {"early": fx(1000.0, 4000.0, "long", "short", dirs={(1.0, 0.5): 0.9, (1.0, 1.0): 0.57}),
                  "mid": fx(1000.0, 4000.0, "long", "short", dirs={(1.0, 0.5): 0.85, (1.0, 1.0): 0.57})}}
    Tr = {"AAA": {e: fx(1000.0, 4000.0, "long", "short") for e in DUKA_ERAS}}
    Ta = {"AAA": {e: fx(2000.0, 3000.0, "long", "short") for e in DUKA_ERAS}}
    ce = check_e(Te, Tr, Ta)
    assert ce["below"] == ["AAA"] and ce["lever"] == [("AAA", [(1.0, 0.5)])], ce                            # the base is below the target, one direction lifts both eras
    assert ce["alfa"][0]["margin"] and ce["alfa"][0]["half"], ce["alfa"]                                   # floor x2 at 1:40 and the yearly ratio more than halved
    # the whole report renders on synthetic eras (one pair: every prediction says 'не проверяемо' instead of inventing a count)

    def mkdoc(year, window, tape=None, dip=500, sym="TST"):
        t1 = _ep("%d-01-01" % year)
        nn = 24 * 40                                           # short curves: the report runs the machine ten times per era
        ep1 = [t1 + i * H for i in range(nn)]
        lf, sf = [0.0] * nn, [0.0] * nn
        for i in range(dip, dip + 10):
            lf[i] = -800.0
        for i in range(700, 705):
            sf[i] = -50.0
        raw = [{"direction": 1, "closed": True, "profit": -100.0, "close_time": "%d-06-01T00:00:00" % year},
               {"direction": -1, "closed": True, "profit": 900.0, "close_time": "%d-07-01T00:00:00" % year},
               {"direction": -1, "closed": True, "profit": 300.0, "close_time": "%d-09-01T00:00:00" % year}]
        return {"symbol": sym, "window": window, "arm": "control", "tape": tape or "duka",
                "leg": {"hours": [(ep1[i], lf[i] + sf[i], 10.0) for i in range(nn)], "cycles": [(_ep(c["close_time"]), c["profit"]) for c in raw]},
                "sides": {"long": {"hour_epoch": ep1, "floating_close": lf, "floating_min": lf, "margin_close": [5.0] * nn},
                          "short": {"hour_epoch": ep1, "floating_close": sf, "floating_min": sf, "margin_close": [5.0] * nn}}, "cycles_raw": raw}
    syn = [mkdoc(2010, ["2008-02-01", "2015-02-01"]), mkdoc(2016, ["2014-04-01", "2022-05-01"]), mkdoc(2023, ["2022-06-01", "2026-07-15"], "наша")]
    global era_docs
    real_era_docs, era_docs = era_docs, (lambda sym, with_cards=True: list(syn))
    try:
        txt = verdicts_report(["TST"])
    finally:
        era_docs = real_era_docs
    for tag in ("(а)", "(б)", "(в)", "(г)", "(д)", "(е)", "КТО ДЕРЖИТ ЦЕЛЬ"):
        assert tag in txt, tag
    hb = hold_table({"P": {e: fx(1000.0, 8000.0 * 7, "long", "short", dirs={(1.0, 1.0): 8.0, (0.0, 1.0): 9.0}) for e in ERAS},
                     "Q": {"early": fx(1000.0, 8000.0 * 7, "long", "short", dirs={(1.0, 1.0): 8.0, (0.0, 1.0): 9.0}),
                           "mid": fx(1000.0, 10.0, "long", "short", dirs={(1.0, 1.0): 0.01, (0.0, 1.0): 0.9}), "ours": fx(1000.0, 10.0, "long", "short")}})
    assert hb["base_both"] == ["P"] and hb["best_both"] == ["P", "Q"] and hb["same_both"] == ["P", "Q"], hb
    assert "НЕ ПРОВЕРЯЕМО" in txt and "ПРОИСХОЖДЕНИЕ" in txt, txt[:400]
    # the portfolio view: the union of hours with carry-forward, a carried-in floating, and the diversification of legs whose dips do not coincide
    ja = {"hours": [(0, -1.0, 1.0), (3600, -2.0, 1.0), (7200, -3.0, 1.0)], "cycles": [(10, 5.0)]}
    jb = {"hours": [(3600, -10.0, 2.0), (10800, -20.0, 2.0)], "cycles": [(5, 1.0)]}
    jj = _joint_leg([ja, jb])
    assert jj["hours"] == [(0, -1.0, 1.0), (3600, -12.0, 3.0), (7200, -13.0, 3.0), (10800, -23.0, 3.0)] and jj["cycles"] == [(5, 1.0), (10, 5.0)], jj
    wl = _window_leg(syn[0], _ep("2010-01-01") + 100 * H, _ep("2010-01-01") + 600 * H)
    assert wl["carried"] is False and wl["fl0"] == 0.0 and len(wl["hours"]) == 500, (wl["fl0"], len(wl["hours"]))      # nothing open before hour 100
    wl2 = _window_leg(syn[0], _ep("2010-01-01") + 505 * H, _ep("2010-01-01") + 800 * H)
    assert wl2["carried"] is True and wl2["fl0"] == -800.0, wl2["fl0"]                                                # inside the dip: the window starts with it carried in
    four = {s: [mkdoc(2010, ["2008-02-01", "2015-02-01"], dip=d_, sym=s), mkdoc(2016, ["2014-04-01", "2022-05-01"], dip=d_, sym=s),
                mkdoc(2023, ["2022-06-01", "2026-07-15"], "наша", dip=d_, sym=s)] for s, d_ in (("A", 100), ("B", 250), ("C", 400), ("D", 550))}
    pe = portfolio_era({s: v[0] for s, v in four.items()}, ks=(3,))
    sm = sum(x["floor"] for x in pe["rows"].values())
    assert pe["all"]["floor"] > 0 and sm / pe["all"]["floor"] > 2.0, (sm, pe["all"]["floor"])                        # four dips at different hours: the floors do not add up
    assert len(pe["subsets"][3]) == 4 and all(abs(x["income"] - 3300.0) < 1e-6 for x in pe["subsets"][3].values()), pe["subsets"][3]     # the income of a subset is the sum of its legs'
    real_era_docs, era_docs = era_docs, (lambda sym, with_cards=True: list(four[sym]))
    try:
        ptxt = portfolio_report(["A", "B", "C", "D"], ks=(3,))
    finally:
        era_docs = real_era_docs
    assert "ПОРТФЕЛЬ ВСЕХ 4" in ptxt and "перцентиль" in ptxt and "ЭПОХА early" in ptxt, ptxt[:600]
    assert portfolio_era({"A": four["A"][0]}) is None                                                                   # fewer than three legs: not a portfolio

    # the paired calendar-year verdict: the buy side loses every year and holds the floor, the sell side earns - so switching buy off wins every year,
    # and switching the OTHER side off (the control arm) loses every year
    def mkyears(window):
        t1, t2 = _ep(window[0]), _ep(window[1])
        ep2 = list(range(t1, t2, 24 * H))
        lf, sf2 = [0.0] * len(ep2), [0.0] * len(ep2)
        raw = []
        for i, e in enumerate(ep2):
            if dt.datetime.fromtimestamp(e, dt.timezone.utc).month == 6 and dt.datetime.fromtimestamp(e, dt.timezone.utc).day < 11:
                lf[i] = -500.0
        for y in range(int(window[0][:4]), int(window[1][:4])):
            raw += [{"direction": 1, "closed": True, "profit": -50.0, "close_time": "%d-03-01T00:00:00" % y},
                    {"direction": -1, "closed": True, "profit": 100.0, "close_time": "%d-09-01T00:00:00" % y}]
        return {"symbol": "YRS", "window": window, "arm": "control", "tape": "duka",
                "leg": {"hours": [(ep2[i], lf[i], 10.0) for i in range(len(ep2))], "cycles": [(_ep(c["close_time"]), c["profit"]) for c in raw]},
                "sides": {"long": {"hour_epoch": ep2, "floating_close": lf, "floating_min": lf, "margin_close": [5.0] * len(ep2)},
                          "short": {"hour_epoch": ep2, "floating_close": sf2, "floating_min": sf2, "margin_close": [5.0] * len(ep2)}}, "cycles_raw": raw}
    ydoc = [mkyears(["2010-01-01", "2013-01-01"]), mkyears(["2018-01-01", "2021-01-01"])]
    assert [y for y, _s, _e in _year_slices(ydoc[0])] == [2010, 2011, 2012]
    py = paired_years(ydoc[1], "long")
    assert len(py) == 3 and all(x["won"] for x in py), py                                                              # buy off: +100 a year on a tiny floor
    assert all(x["lost"] for x in paired_years(ydoc[1], "short")), "the control arm (sell off) earns -50 a year: it must lose"
    real_era_docs, era_docs = era_docs, (lambda sym, with_cards=True: list(ydoc))
    try:
        ptxt2 = paired_report(["YRS"])
    finally:
        era_docs = real_era_docs
    assert "выиграла 3, зависит от среза 0, проиграла 0" in ptxt2 and "проиграла 3" in ptxt2 and "ИТОГО" in ptxt2, ptxt2[:900]
    # the common window: a saved clean-started run replaces a run that began earlier; none saved -> None
    old_hd, HIST_DIR = HIST_DIR, tempfile.mkdtemp(prefix="t508_common_")
    try:
        assert _common_doc("TST", "early") is None and _common_doc("TST", "ours") is None
        os.makedirs(os.path.join(HIST_DIR, "common"))
        with gzip.open(os.path.join(HIST_DIR, "common", "TST_%s_%s.json.gz" % COMMON_ERA["early"]), "wt", encoding="utf-8") as f:
            json.dump({"symbol": "TST", "window": list(COMMON_ERA["early"]), "leg": {"hours": [[1, 0.0, 0.0]], "cycles": []}, "sides": {"long": {}, "short": {}}}, f)
        cdoc = _common_doc("TST", "early")
        assert cdoc is not None and cdoc["window"] == list(COMMON_ERA["early"]) and cdoc["tape"] == "duka", cdoc
        assert load_docs("TST") == [], "the common directory must never be read as history"
    finally:
        HIST_DIR = old_hd
    # --all writes the seven files and survives a failing report
    import tempfile as _tf
    real = {k: globals()[k] for k in ("eras_report", "pairs_report", "paired_report", "portfolio_report", "verdicts_report", "load_docs")}
    globals().update(eras_report=lambda sy, wc=True: "eras", pairs_report=lambda sy: "pairs", paired_report=lambda sy: "paired", load_docs=lambda *a_, **k_: [],
                     portfolio_report=lambda sy: (_ for _ in ()).throw(SystemExit("no legs")), verdicts_report=lambda sy: "verdicts")
    try:
        od = _tf.mkdtemp(prefix="t508_all_")
        made = all_reports(["X"], od, log=lambda m: None)
    finally:
        globals().update(real)
    assert sorted(os.path.basename(x) for x in made) == ["T508_eras_duka.txt", "T508_paired_years.txt", "T508_pairs_duka.txt", "T508_structure_duka.txt",
                                                        "T508_structure_duka_alfa.txt", "T508_verdicts.txt"], made              # the portfolio failed and is named, not silent
    # T-607: the BOOK view's stop-out reaches the machine (named checks: a mutant is killed by a check of its own)
    bad = _book_stop_out_checks() + _close_stamp_checks()            # T-651: the hour booking of a closed cycle
    if bad:
        print("t508_floor_levers self-test: FAILED")
        for b_ in bad:
            print("  - " + b_)
        return 1
    print("t508_floor_levers self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--structure", action="store_true")
    ap.add_argument("--symbols", default="NZDUSD,EURCAD,GBPCAD,NZDCHF,GBPCHF,USDJPY,USDCAD")
    ap.add_argument("--arm", nargs=4, metavar=("SYMBOL", "ARM", "FROM", "TO"), help="run ONE lever arm (nobuy|nosell) on the window")
    ap.add_argument("--rerun-hist", default="", metavar="SYMBOLS", help="re-run the saved windows of these pairs (comma list) with per-side curves")
    ap.add_argument("--eras", action="store_true", help="pair x era x direction table, rank pre-check and rules judged forward and backward")
    ap.add_argument("--pairs", action="store_true", help="pair x era (early, mid, ours) base and best direction, rank transfer of the pairs between eras")
    ap.add_argument("--verdicts", action="store_true", help="the predictions (a)-(e) of T-508 (predict_0930) checked against the pairs' eras, each with its verdict")
    ap.add_argument("--paired", action="store_true", help="a side-off rule of another era judged by calendar year against the base of the same year (paired, both edge readings)")
    ap.add_argument("--common-runs", default="", choices=["", "early", "mid"], metavar="ERA",
                    help="run the clean-started common-window run of every leg of --symbols whose era window began earlier (saved in logs/t485_hist/common)")
    ap.add_argument("--all", action="store_true", help="every T-508 report of the pairs' eras into --write DIR (default docs/reports), one failing report does not stop the rest")
    ap.add_argument("--ks", default="3,4", help="with --portfolio: the sizes of the subsets to enumerate (comma list; empty = only the joint of all legs)")
    ap.add_argument("--portfolio", action="store_true", help="several pairs on ONE account by era: joint floor against the sum of own floors, every subset, selection transfer")
    ap.add_argument("--cards", action="store_true", help="read the T215 champion control cards (our tape 2022-2026) instead of the Dukascopy runs")
    ap.add_argument("--book", default="", choices=["", "robo", "alfa"],
                    help="the view of a broker book: its leverage, hedge rule and stop-out on the saved margin (default: the lab's view)")
    ap.add_argument("--write", default="")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    global BOOK
    BOOK = a.book or None
    if BOOK:
        _margin(0.0, 0.0)                      # load the book's terms now: a missing probe refuses here, not in the middle of the table
    if a.common_runs:
        common_runs(a.common_runs, [x.strip().upper() for x in a.symbols.split(",") if x.strip()])
        return 0
    if a.all:
        syms = [x.strip().upper() for x in a.symbols.split(",") if x.strip()]
        made = all_reports(syms, a.write or os.path.join(ROOT, "docs", "reports"))
        return 0 if len(made) == 7 else 5
    if a.verdicts or a.portfolio or a.paired:
        syms = [x.strip().upper() for x in a.symbols.split(",") if x.strip()]
        text = (verdicts_report(syms) if a.verdicts else portfolio_report(syms, tuple(int(x) for x in a.ks.split(",") if x.strip())) if a.portfolio
                else paired_report(syms))
        print(text)
        if a.write:
            with io.open(a.write, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
        return 0
    if a.pairs:
        text = pairs_report([x.strip().upper() for x in a.symbols.split(",") if x.strip()])
        print(text)
        if a.write:
            with io.open(a.write, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
        return 0
    if a.eras:
        text = eras_report([x.strip().upper() for x in a.symbols.split(",") if x.strip()], with_cards=True)
        print(text)
        if a.write:
            with io.open(a.write, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
        return 0
    if a.rerun_hist:
        res = rerun_history([x.strip().upper() for x in a.rerun_hist.split(",") if x.strip()])
        return 0 if all(r[2] for r in res) else 3
    if a.arm:
        sym, arm, d0, d1 = a.arm
        if arm not in ARMS:
            raise SystemExit("[T-508] рука %r неизвестна (%s)" % (arm, ", ".join(sorted(ARMS))))
        import t485_reserve as T
        T.run_history(sym.upper(), d0, d1, config_patch=ARMS[arm], arm=arm)
        return 0
    if a.structure:
        rows = []
        syms = [s_.strip().upper() for s_ in a.symbols.split(",") if s_.strip()]
        if a.cards:
            for doc in load_card_docs(set(syms) if a.symbols != ap.get_default("symbols") else None):
                rows.append(era_row(doc))
        else:
            for sym in syms:
                for doc in load_docs(sym):
                    rows.append(era_row(doc))
        text = render(rows) if rows else "нет прогонов с кривыми по сторонам в %s (прогнать якоря: scripts/t485_anchor_pipeline.py --run)\n" % HIST_DIR
        print(text)
        if a.write:
            with io.open(a.write, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
