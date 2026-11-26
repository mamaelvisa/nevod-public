# -*- coding: utf-8 -*-
"""T-534 STEP 2: THE LOCK WITH ITS FRICTION - swap on the hedge leg and spread on the hedge volume, read off the same saved per-side curves.

WHY. Step 1 (scripts/t534_lock_bound.py) priced the lock WITHOUT friction and found a floor 20-49% lower in every cell. Its footer listed what it did not charge; this step charges the two
items that scale with the lock's duration and size. (1) SWAP of the hedge leg while it stands. The lock of a hung buy side is a SELL of the same volume, the lock of a hung sell side is a BUY, so
the incremental swap is the OPPOSITE direction's swap of the pair (a hung buy normally earns a credit; its hedge pays the debit). (2) SPREAD on the hedge volume: one round trip every time hedge
volume is added (the lock opens, a new knee is hedged as it comes), the closing half is charged up front.
What is NOT a friction here (checked 03.10): "new cycles of the locked side do not run" - a side has ONE open cycle at a time (0 overlapping starts in thousands of cycles), so while a side hangs
deeper than -D the control starts no new cycle on it either, and the lock lifted at the point where the hedge's profit is zero (the control's floating is back at -D) realises nothing.
NOT charged yet: execution delay, stops_level distance, margin of the hedge (the bound leaves the saved margin alone: neutral at Alfa, lower at Robo by the hedged-margin rule, but ADDITIVE in
the lab's own view), the HISTORICAL swap rates (T-537: the spec is today's, the hedge's rate differential was smaller in 2010-2021).

THE HEDGE VOLUME is read off the margin of the side (the saved margin column is at the lab's 1:500, proportional to lots): swap per day per unit of hedged MARGIN = points x point x 500 / P, where P
is the pair's price (quote per base; the median H1 close of the era), spread per round trip per unit of margin = spread price x 500 / P. Both follow from margin = lots x contract x base-USD / 500
and swap = points x point x lots x contract x quote-USD with base-USD / quote-USD = P.
TWO FRAMES (a bracket, not a forecast): 'opt' - the swap is only the broker's markup, -(swap_long + swap_short)/2 points per lot per day (the rate differential cancels between the two legs of a
lock), spread 0.7 pip; 'pess' - the swap of the hedge's own direction by today's Robo specification, spread 3 pips. The truth of 2010-2021 lies between them (T-537 narrows it).
MODES. 'side' - each side is hedged separately when ITS floating is below -D; 'leg' - the net exposure of the pair (long margin minus short margin) is hedged when the SUM is below -D; 'account'
(portfolio only) - the net exposure of every pair is hedged while the JOINT floating is below -D. D = k x the control floor of the same cell (the portfolio's own for 'account'), k = 0.25 and 0.5.

    python -X utf8 scripts/t534_friction.py --mini                 # one cell, the accounting identity and the friction totals
    python -X utf8 scripts/t534_friction.py --report --write docs/reports/T534_friction.txt
    python -X utf8 scripts/t534_friction.py --self-test
"""
# table:ok - the rows are a bound with friction read off saved curves; numerator, denominator and trades stand in every row, the verdict is paired against the control of the same cell
from __future__ import annotations

import argparse
import io
import json
import os
import statistics
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

LEGS9 = ("USDJPY", "NZDCHF", "GBPCAD", "EURCAD", "USDCAD", "NZDUSD", "GBPCHF", "AUDCAD", "GBPNZD")
ERAS = ("early", "mid")
KS = (0.25, 0.5)
MODES = ("side", "leg")
LEV = 500.0                      # the lab's leverage: the saved margin is at 1:500 (t508_floor_levers.LAB_LEVERAGE)
DAY = 86400
SCEN = {"opt": {"swap": "markup", "spread_pips": 0.7}, "pess": {"swap": "spec", "spread_pips": 3.0}}
PRICE_CACHE = os.path.join(ROOT, "logs", "t534", "prices.json")


def pip_of(sym: str) -> float:
    return 0.01 if sym.endswith("JPY") else 0.0001


def read_closes(sym: str, cache: str, a: int, b: int) -> dict:
    """{hour_epoch: close} of every saved H1 bar file of the symbol in the cache, restricted to [a, b)."""
    import glob
    import pyarrow.parquet as pq
    out = {}
    for f in glob.glob(os.path.join(cache, "%s_H1_*_rates.parquet" % sym)):
        t = pq.read_table(f, columns=["time", "close"])
        for tm, c in zip(t["time"].to_pylist(), t["close"].to_pylist()):
            if a <= tm < b and c:
                out[tm] = c
    return out


def era_price(sym: str, era: str, reader=read_closes, cache_path: str | None = PRICE_CACHE) -> float:
    """The median H1 close of the pair over the era's window (quote per base), cached in logs/t534/prices.json."""
    import t536_range_table as R
    cached = {}
    if cache_path and os.path.exists(cache_path):
        with io.open(cache_path, encoding="utf-8") as f:
            cached = json.load(f)
    key = "%s_%s" % (sym, era)
    if key in cached:
        return float(cached[key])
    d0, d1, tape = R.ERAS[era]
    closes = reader(sym, R.CACHES[tape], R.ep(d0), R.ep(d1))
    if len(closes) < 1000:
        raise ValueError("%s %s: only %d H1 closes, no price" % (sym, era, len(closes)))
    p = float(statistics.median(closes.values()))
    if cache_path:
        os.makedirs(os.path.dirname(cache_path), exist_ok=True)
        cached[key] = p
        with io.open(cache_path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(cached, f, ensure_ascii=False, indent=1, sort_keys=True)
    return p


def pair_terms(sym: str, scen: str, price: float, spec=None) -> dict:
    """The friction terms of one pair as FRACTIONS OF THE HEDGE'S MARGIN: {"swap_day": {+1: rate of a BUY hedge, -1: rate of a SELL hedge} (per day, negative = the hedge pays),
    "spread": cost per round trip (positive)}."""
    if spec is None:
        from python_bridge import symbol_spec as SS
        spec = SS.load(sym)
    sc = SCEN[scen]
    k = spec.point * LEV / price                                  # per day per point per unit of margin
    if sc["swap"] == "spec":
        pts = {+1: spec.swap_long, -1: spec.swap_short}
    else:                                                          # markup only: the rate differential cancels between the legs of a lock, the broker's markup does not
        m = max(0.0, -(spec.swap_long + spec.swap_short) / 2.0)
        pts = {+1: -m, -1: -m}
    return {"swap_day": {d: pts[d] * k for d in (+1, -1)}, "spread": sc["spread_pips"] * pip_of(sym) * LEV / price}


def terms_for(sc: str, sym: str, price: float, spec, ep: list, terms_of=None, era=None) -> dict:
    """The friction terms of scenario `sc` for one pair: `terms_of(sc, sym, era, ep)` (T-537: the swap of the years, per-hour arrays aligned with `ep`) answers for the scenarios it knows and returns None for
    the rest, which get pair_terms (the two constant frames)."""
    if terms_of is not None:
        t = terms_of(sc, sym, era, ep)
        if t is not None:
            return t
    return pair_terms(sym, sc, price, spec)


def hedge_slots(doc: dict, D: float, mode: str, trigger=None):
    """(hour epochs, slots): per slot, per hour (direction, hedge margin) - margin 0.0 where no hedge stands. 'side': one slot per side, locked while the side's carried floating is below -D (a hung
    BUY side is hedged by a SELL, direction -1). 'leg': one slot, the net margin, while the SUM is below -D. 'account': like 'leg' but locked in the hours whose epoch is in `trigger`."""
    if mode not in ("side", "leg", "account"):
        raise ValueError("режим %r: бывает side, leg или account" % mode)
    if mode == "account" and trigger is None:
        raise ValueError("account: нужен набор часов замка (trigger)")
    import closed_hours as CH
    import t354_short_ladder as S
    sd = doc["sides"]
    ep = list(sd["long"]["hour_epoch"] or sd["short"]["hour_epoch"] or [])
    car = {k: S.carry_floating(sd[k]["floating_close"]) for k in ("long", "short")}
    mc = {k: CH.carried(sd[k]["margin_close"]) for k in ("long", "short")}

    def at(arr, i):
        return arr[i] if i < len(arr) else 0.0
    if mode == "side":
        slots = [[(-1, at(mc["long"], i)) if at(car["long"], i) < -D else (-1, 0.0) for i in range(len(ep))],
                 [(+1, at(mc["short"], i)) if at(car["short"], i) < -D else (+1, 0.0) for i in range(len(ep))]]
        return ep, slots
    slot = []
    for i, e in enumerate(ep):
        on = (at(car["long"], i) + at(car["short"], i)) < -D if mode == "leg" else e in trigger
        net = at(mc["long"], i) - at(mc["short"], i)
        slot.append(((-1 if net > 0 else +1), abs(net)) if on and net != 0.0 else (-1, 0.0))
    return ep, [slot]


def friction_entries(ep: list, slots: list, terms: dict, a: int | None = None, b: int | None = None):
    """([(epoch, cash)], totals): the realised friction, one entry per UTC day that has any (cash < 0 = a cost), stamped with the day's last hour. Swap accrues pro rata per hour
    (rate per day / 24 x hedge margin); spread is charged on every ADDED hedge margin (a new hedge, a new knee, a direction flip) as one round trip. Hours outside [a, b) are skipped."""
    day = {}
    tot_swap = tot_spread = 0.0
    hours = 0
    arr = terms.get("swap_arr")              # T-537: {+1: rate per hour, -1: ...} aligned with `ep` - the swap of the YEARS instead of one constant rate
    for slot in slots:
        pd_, pm = 0, 0.0
        for i, e in enumerate(ep):
            if (a is not None and e < a) or (b is not None and e >= b):
                pd_, pm = 0, 0.0
                continue
            d, m = slot[i]
            if m > 0.0:
                sw = m * (arr[d][i] if arr is not None else terms["swap_day"][d]) / 24.0
                add = max(0.0, m - pm) if d == pd_ else m
                sp = -add * terms["spread"]
                hours += 1
                if sw or sp:
                    rec = day.setdefault(e // DAY, [e, 0.0])
                    rec[0] = max(rec[0], e)
                    rec[1] += sw + sp
                    tot_swap += sw
                    tot_spread += sp
                pd_, pm = d, m
            else:
                pd_, pm = 0, 0.0
    entries = sorted((rec[0], rec[1]) for rec in day.values())
    return entries, {"swap": tot_swap, "spread": tot_spread, "hours": hours}


def cell(doc: dict, sym: str, era: str, price: float, spec=None, ks=KS, modes=MODES, scens=tuple(SCEN), terms_of=None) -> dict:
    """{'control': numbers, (mode, k, 'bound'|scen): numbers + dfloor, dincome (+ swap, spread, hedged_hours)} of one document on its own window. 'bound' is step 1's frictionless arm."""
    import t508_floor_levers as T
    import t534_lock_bound as B
    a, b = T._ep(doc["window"][0]), T._ep(doc["window"][1])
    ctl = B.numbers(T._leg(doc), a, b)
    out = {"control": ctl}
    ep_doc = list(doc["sides"]["long"]["hour_epoch"] or doc["sides"]["short"]["hour_epoch"] or [])
    terms = {sc: terms_for(sc, sym, price, spec, ep_doc, terms_of, era) for sc in scens}

    def rel(n):
        n["dfloor"] = n["floor"] / ctl["floor"] - 1.0 if ctl["floor"] > 0 else None
        n["dincome"] = (n["income"] - ctl["income"]) / abs(ctl["income"]) if abs(ctl["income"]) > 1e-9 else None
        return n
    for mode in modes:
        for k in ks:
            D = k * ctl["floor"]
            base = B.lock_leg(doc, D, mode)
            bn = rel(B.numbers(base, a, b))
            out[(mode, k, "bound")] = bn
            ep, slots = hedge_slots(doc, D, mode)
            for sc in scens:
                entries, tot = friction_entries(ep, slots, terms[sc], a, b)
                n = B.numbers({"hours": base["hours"], "cycles": sorted(base["cycles"] + entries)}, a, b)
                n["trades"] = bn["trades"]
                n.update(swap=tot["swap"], spread=tot["spread"], hedged_hours=tot["hours"])
                out[(mode, k, sc)] = rel(n)
    return out


def portfolio(docs: dict, price_of, spec_of=None, ks=KS, scens=tuple(SCEN), terms_of=None, era=None) -> dict | None:
    """The nine legs on ONE account (piggy bank) with friction: 'side' (every leg locked at k x its OWN control floor, each side hedged on its own) and 'account' (the joint floating clamped at -k x
    the joint control floor, the net exposure of every pair hedged meanwhile). {'control', 'years', 'n', 'side': {(k, scen|'bound'): row}, 'account': {...}} with swap and spread totals in the rows."""
    import t508_floor_levers as T
    import t534_lock_bound as B
    if len(docs) < 3:
        return None
    a = max(T._ep(d["window"][0]) for d in docs.values())
    b = min(T._ep(d["window"][1]) for d in docs.values())
    years = (b - a) / T._YEAR
    if years < 3.0:
        return None
    ctl_legs = {s: T._cut(T._leg(d), a, b) for s, d in docs.items()}
    jl = T._joint_leg(list(ctl_legs.values()))
    ctl = T._row_of(jl, years)
    own = {s: T.measure(ctl_legs[s])["floor"] for s in docs}
    out = {"control": ctl, "years": years, "n": len(docs), "side": {}, "account": {}}
    eps = {s: list(d["sides"]["long"]["hour_epoch"] or d["sides"]["short"]["hour_epoch"] or []) for s, d in docs.items()}
    terms = {sc: {s: terms_for(sc, s, price_of(s), spec_of(s) if spec_of else None, eps[s], terms_of, era) for s in docs} for sc in scens}
    for k in ks:
        bound_legs = [T._cut(B.lock_leg(docs[s], k * own[s], "side"), a, b) for s in docs]
        out["side"][(k, "bound")] = dict(T._row_of(T._joint_leg(bound_legs), years), swap=0.0, spread=0.0)
        D = k * ctl["floor"]
        hs = [(e, max(f, -D), m) for e, f, m in jl["hours"]]
        out["account"][(k, "bound")] = dict(T._row_of({"hours": hs, "cycles": jl["cycles"], "fl0": 0.0, "carried": False}, years), swap=0.0, spread=0.0)
        locked = {e for e, f, m in jl["hours"] if f < -D}
        for sc in scens:
            legs, ts, tp = [], 0.0, 0.0
            for s, d in docs.items():
                ep, slots = hedge_slots(d, k * own[s], "side")
                ent, t = friction_entries(ep, slots, terms[sc][s], a, b)
                bl = T._cut(B.lock_leg(d, k * own[s], "side"), a, b)
                legs.append({"hours": bl["hours"], "cycles": sorted(bl["cycles"] + ent)})
                ts, tp = ts + t["swap"], tp + t["spread"]
            row = T._row_of(T._joint_leg(legs), years)
            row["trades"] = ctl["trades"]
            out["side"][(k, sc)] = dict(row, swap=ts, spread=tp)
            ent_all, ts, tp = [], 0.0, 0.0
            for s, d in docs.items():
                ep, slots = hedge_slots(d, 0.0, "account", trigger=locked)
                ent, t = friction_entries(ep, slots, terms[sc][s], a, b)
                ent_all += ent
                ts, tp = ts + t["swap"], tp + t["spread"]
            row = T._row_of({"hours": hs, "cycles": sorted(jl["cycles"] + ent_all), "fl0": 0.0, "carried": False}, years)
            row["trades"] = ctl["trades"]
            out["account"][(k, sc)] = dict(row, swap=ts, spread=tp)
    return out


def judge(cells: dict, port: dict | None) -> list:
    """predict_1003f against the numbers (cells = {(sym, era): cell()}, port = {era: portfolio()})."""
    import t534_lock_bound as B
    rows = list(cells.values())
    n = len(rows)

    def dfl(c, sc):
        return c[("side", 0.25, sc)]["dfloor"]

    def higher(sc):
        return sum(1 for c in rows if B.verdict(c["control"]["yearly"], c[("side", 0.25, sc)]["yearly"]) == "выше")
    f1n = sum(1 for c in rows if dfl(c, "opt") is not None and dfl(c, "opt") <= -0.25)
    h_opt, h_pess = higher("opt"), higher("pess")
    drops = sorted(dfl(c, "opt") for c in rows if dfl(c, "opt") is not None)
    med = drops[len(drops) // 2] if drops else None
    out = [("f1 opt, сторона, k=0.25: пол ниже контроля не менее чем на 25% в не менее чем 15 ячейках из 18", "СБЫЛОСЬ" if f1n >= 15 else "ПРОМАХ", "%d из %d" % (f1n, n)),
           ("f2 opt: годовое отношение выше контроля в не менее чем 12 ячейках из 18", "СБЫЛОСЬ" if h_opt >= 12 else "ПРОМАХ", "%d из %d" % (h_opt, n)),
           ("f3 pess: годовое отношение выше контроля не более чем в 9 ячейках из 18", "СБЫЛОСЬ" if h_pess <= 9 else "ПРОМАХ", "%d из %d" % (h_pess, n))]

    def acc(era, sc):
        p = (port or {}).get(era)
        return None if p is None else p["account"][(0.25, sc)]["yearly"]
    mo, mp, eo, ep_ = acc("mid", "opt"), acc("mid", "pess"), acc("early", "opt"), acc("early", "pess")
    if None in (mo, mp, eo, ep_):
        out.append(("f4 портфель девяти, замок на весь счёт k=0.25: opt mid от 0.00 до 0.11, pess mid ниже 0.05, opt early не ниже 0.50, pess early ниже 0.50", "НЕ СЧИТАЛОСЬ", "нет всех девяти ног в какой-то эпохе"))
    else:
        ok = 0.0 <= mo <= 0.11 and mp < 0.05 and eo >= 0.50 and ep_ < 0.50
        out.append(("f4 портфель девяти, замок на весь счёт k=0.25: opt mid от 0.00 до 0.11, pess mid ниже 0.05, opt early не ниже 0.50, pess early ниже 0.50", "СБЫЛОСЬ" if ok else "ПРОМАХ",
                    "opt mid %.2f, pess mid %.2f, opt early %.2f, pess early %.2f" % (mo, mp, eo, ep_)))
    killed = h_opt < 9 or (med is not None and med > -0.20)
    out.append(("УБИВАЕТ: при opt годовое отношение выше контроля менее чем в 9 ячейках из 18 либо медианное падение пола меньше 20%", "СРАБОТАЛО" if killed else "не сработало",
                "выше в %d, медиана падения пола %s" % (h_opt, "-" if med is None else "%+.0f%%" % (100 * med))))
    out.append(("ВЫВОД ПО СТАВКАМ: сбылись и f2, и f3 - польза зависит от ставок свопа, решение до T-537", "ДА" if (h_opt >= 12 and h_pess <= 9) else "нет", "opt выше в %d, pess выше в %d" % (h_opt, h_pess)))
    return out


def _fmt_y(n) -> str:
    return "-" if n.get("yearly") is None else "%.2f" % n["yearly"]


def report(loader=None, price_of=None, spec_of=None) -> str:
    import t508_floor_levers as T
    import t534_lock_bound as B
    from t532_swap_arm import control_doc
    loader = loader or control_doc
    L = ["T-534 ЗАМОК С ТРЕНИЕМ: своп встречной ноги и спред на её объёме (scripts/t534_friction.py --report, %s)" % time.strftime("%Y-%m-%d %H:%M"),
         "ПРОИСХОЖДЕНИЕ: те же кривые сторон девяти чемпионов на общих окнах T-508 (early 2010-05-20..2014-12-01, mid 2015-01-20..2022-05-01, Dukascopy, чистый счёт), что в отчёте T534_lock_bound.txt; "
         "замок: плавающее зажато снизу на -D, D = k x пол контроля ячейки. Объём встречной ноги - по марже стороны (плечо 500), цена пары - медиана закрытий H1 эпохи.",
         "РАМКИ: opt - своп только как наценка брокера (-(своп_лонг + своп_шорт)/2 пунктов на лот в сутки, разница ставок между ногами замка сокращается), спред 0.7 пункта; pess - своп встречной ноги "
         "по нынешней спецификации Робо, спред 3 пункта. Истина 2010-2021 между ними (T-537 сузит). 'граница' - шаг 1 без трения. Ничья - в пределах %.0f%% годового отношения контроля." % (100 * B.TIE),
         "ЧТО НЕ ТРЕНИЕ: 'новые циклы стороны в замке не идут' - у стороны ОДИН открытый цикл (0 пересекающихся стартов в документах), контроль тоже не начинает новый на висящей стороне; замок, снятый "
         "там, где прибыль встречной ноги равна нулю, ничего не реализует. Тождество прибора: доход с трением = доход границы + своп + спред (проверено в каждой строке, расхождение печатается).", ""]
    price_of = price_of or (lambda sym, era: era_price(sym, era))
    cells, docs_by_era = {}, {e: {} for e in ERAS}
    worst_id = 0.0
    for era in ERAS:
        L.append("ЭПОХА %s, окно %s..%s" % (era, T.COMMON_ERA[era][0], T.COMMON_ERA[era][1]))
        L.append("  %-8s %-22s %9s %9s %6s %7s | %9s %9s %9s %9s  %s" % ("нога", "рука", "доход", "пол", "год", "сделок", "d пол", "своп", "спред", "ч.замка", "против контроля"))
        for sym in LEGS9:
            doc = loader(sym, era)
            if doc is None or not doc.get("sides"):
                L.append("  %-8s нет документа" % sym)
                continue
            docs_by_era[era][sym] = doc
            spec = spec_of(sym) if spec_of else None
            c = cell(doc, sym, era, price_of(sym, era), spec)
            cells[(sym, era)] = c
            ct = c["control"]
            L.append("  %-8s %-22s %9.0f %9.0f %6s %7d |" % (sym, "контроль", ct["income"], ct["floor"], _fmt_y(ct), ct["trades"]))
            for mode in MODES:
                for k in KS:
                    bn = c[(mode, k, "bound")]
                    L.append("  %-8s %-22s %9.0f %9.0f %6s %7d | %9s %9s %9s %9s  %s" % ("", "%s k=%.2f граница" % (mode, k), bn["income"], bn["floor"], _fmt_y(bn), bn["trades"],
                                                                                    "-" if bn["dfloor"] is None else "%+.0f%%" % (100 * bn["dfloor"]), "-", "-", "-", B.verdict(ct["yearly"], bn["yearly"])))
                    for sc in SCEN:
                        n = c[(mode, k, sc)]
                        ident = n["income"] - (bn["income"] + n["swap"] + n["spread"])
                        worst_id = max(worst_id, abs(ident))
                        L.append("  %-8s %-22s %9.0f %9.0f %6s %7d | %9s %9.0f %9.0f %9d  %s" % ("", "%s k=%.2f %s" % (mode, k, sc), n["income"], n["floor"], _fmt_y(n), n["trades"],
                                                                                           "-" if n["dfloor"] is None else "%+.0f%%" % (100 * n["dfloor"]), n["swap"], n["spread"], n["hedged_hours"],
                                                                                           B.verdict(ct["yearly"], n["yearly"])))
        L.append("")
    L.append("СВОДКА ПО ЯЧЕЙКАМ (рука 'сторона', 18 ячеек; выше = годовое отношение выше контроля вне ничьей)")
    for k in KS:
        for sc in ("bound",) + tuple(SCEN):
            rows = list(cells.values())
            if not rows:
                continue
            hi = sum(1 for c in rows if B.verdict(c["control"]["yearly"], c[("side", k, sc)]["yearly"]) == "выше")
            lo = sum(1 for c in rows if B.verdict(c["control"]["yearly"], c[("side", k, sc)]["yearly"]) == "ниже")
            ds = sorted(c[("side", k, sc)]["dfloor"] for c in rows if c[("side", k, sc)]["dfloor"] is not None)
            L.append("  k=%.2f %-6s выше %2d, ниже %2d, медиана падения пола %s" % (k, sc, hi, lo, "-" if not ds else "%+.0f%%" % (100 * ds[len(ds) // 2])))
    L.append("")
    L.append("ПОРТФЕЛЬ ДЕВЯТИ НА ОДНОМ СЧЁТЕ (копилка): замок у каждой ноги ('сторона') и на весь счёт ('счёт'), граница и две рамки трения")
    port = {}
    for era in ERAS:
        p = portfolio(docs_by_era[era], lambda s, era=era: price_of(s, era), spec_of) if len(docs_by_era[era]) == len(LEGS9) else None
        port[era] = p
        if p is None:
            L.append("  %s: не все девять ног" % era)
            continue
        ct = p["control"]
        L.append("  ЭПОХА %s (%.1f лет): контроль доход %.0f, пол %.0f, год %.2f, сделок %d" % (era, p["years"], ct["income"], ct["floor"], ct["yearly"] or 0.0, ct["trades"]))
        for arm, tag in (("side", "сторона"), ("account", "счёт")):
            for k in KS:
                for sc in ("bound",) + tuple(SCEN):
                    r = p[arm][(k, sc)]
                    ident = r["income"] - (p[arm][(k, "bound")]["income"] + r["swap"] + r["spread"])
                    worst_id = max(worst_id, abs(ident))
                    L.append("      %-8s k=%.2f %-6s: доход %9.0f, пол %9.0f (%+.0f%%), год %s, сделок %d, своп %9.0f, спред %9.0f" % (
                        tag, k, sc, r["income"], r["floor"], 100 * (r["floor"] / ct["floor"] - 1.0), _fmt_y(r), r["trades"], r["swap"], r["spread"]))
    L.append("")
    L.append("ПРЕДСКАЗАНИЯ T-534 (predict_1003f, записаны до счёта) ПРОТИВ ЧИСЕЛ:")
    for what, verdict_, num in judge(cells, port):
        L.append("   (%s) - %s: %s" % (what, verdict_, num))
    L.append("ПРОВЕРКА ТОЖДЕСТВА: наибольшее расхождение 'доход с трением - (доход границы + своп + спред)' по всем строкам = %.6f (должно быть около нуля)." % worst_id)
    L.append("ЧИТАТЬ ТАК: это граница с ДВУМЯ из трения; она всё ещё не считает задержку исполнения, дистанцию stops_level, маржу встречной ноги (аддитивную в лабораторном виде) и исторические ставки (T-537). "
             "Объём ноги - по марже стороны, цена - медиана эпохи: порядок величины, не бухгалтерия. Если при opt годовое отношение выше контроля мало - замок мёртв и при самой мягкой рамке; если при opt выше, а при pess нет - "
             "польза целиком зависит от ставок свопа тех лет (T-537).")
    return "\n".join(L) + "\n"


def mini(sym: str = "USDJPY", era: str = "mid", price_of=None) -> int:
    """One cell with its identity: the changed path (friction) must FIRE (non-zero swap and spread, income below the bound by exactly their sum), and a zero-rate arm must equal the bound."""
    from t532_swap_arm import control_doc
    doc = control_doc(sym, era)
    if doc is None:
        print("нет документа %s %s" % (sym, era))
        return 1
    price = (price_of or era_price)(sym, era)
    c = cell(doc, sym, era, price)
    ct = c["control"]
    print("мини-ячейка %s %s: цена %.4f, контроль доход %.0f пол %.0f год %s сделок %d" % (sym, era, price, ct["income"], ct["floor"], _fmt_y(ct), ct["trades"]))
    fired, worst = 0, 0.0
    for mode in MODES:
        for k in KS:
            bn = c[(mode, k, "bound")]
            for sc in SCEN:
                n = c[(mode, k, sc)]
                ident = n["income"] - (bn["income"] + n["swap"] + n["spread"])
                worst = max(worst, abs(ident))
                fired += 1 if (n["swap"] != 0.0 and n["spread"] != 0.0) else 0
                print("  %-4s k=%.2f %-4s: граница доход %9.0f пол %9.0f | с трением доход %9.0f пол %9.0f (своп %9.0f, спред %9.0f, часов %5d), тождество %.6f" % (
                    mode, k, sc, bn["income"], bn["floor"], n["income"], n["floor"], n["swap"], n["spread"], n["hedged_hours"], ident))
    zero = {"swap_day": {1: 0.0, -1: 0.0}, "spread": 0.0}
    import t508_floor_levers as T
    import t534_lock_bound as B
    a, b = T._ep(doc["window"][0]), T._ep(doc["window"][1])
    D = 0.25 * ct["floor"]
    base = B.lock_leg(doc, D, "side")
    ep, slots = hedge_slots(doc, D, "side")
    ent, tot = friction_entries(ep, slots, zero, a, b)
    same = not ent and tot["swap"] == 0.0 and tot["spread"] == 0.0
    print("нулевые ставки: записей трения %d, итог %.1f (должно быть 0 записей)" % (len(ent), tot["swap"] + tot["spread"]))
    ok = fired == len(MODES) * len(KS) * len(SCEN) and worst < 1e-6 and same
    print("мини-прогон: %s (путь сработал в %d из %d рук, наибольшее расхождение тождества %.6f)" % ("ПУТЬ СРАБОТАЛ" if ok else "ПУТЬ НЕ СРАБОТАЛ", fired, len(MODES) * len(KS) * len(SCEN), worst))
    return 0 if ok else 2


def self_test() -> int:
    import t508_floor_levers as T
    import t534_lock_bound as B

    class Spec:
        def __init__(self, point=1e-5, swap_long=-10.0, swap_short=2.85):
            self.point, self.swap_long, self.swap_short = point, swap_long, swap_short

    def mkdoc(long_f, short_f, long_m, short_m, cycles=(), w0="2020-01-01", w1="2020-01-04"):
        n = len(long_f)
        ep = [T._ep(w0) + 3600 * i for i in range(n)]
        side = lambda f, m: {"hour_epoch": ep, "floating_close": list(f), "floating_min": list(f), "margin_close": list(m)}      # noqa: E731
        return {"symbol": "TST", "window": [w0, w1], "sides": {"long": side(long_f, long_m), "short": side(short_f, short_m)}, "cycles_raw": list(cycles)}
    zero = {"swap_day": {1: 0.0, -1: 0.0}, "spread": 0.0}
    # pair_terms: the swap per day per unit of margin = points x point x 500 / price; the markup frame is symmetric and never positive; the spread is pips x pip x 500 / price (a JPY pip is 0.01)
    sp = Spec()
    t_spec, t_opt = pair_terms("EURUSD", "pess", 1.1, sp), pair_terms("EURUSD", "opt", 1.1, sp)
    assert abs(t_spec["swap_day"][1] - (-10.0 * 1e-5 * 500 / 1.1)) < 1e-12 and abs(t_spec["swap_day"][-1] - (2.85 * 1e-5 * 500 / 1.1)) < 1e-12, t_spec
    assert abs(t_opt["swap_day"][1] - (-3.575 * 1e-5 * 500 / 1.1)) < 1e-12 and t_opt["swap_day"][1] == t_opt["swap_day"][-1], t_opt
    assert abs(t_opt["spread"] - 0.7 * 1e-4 * 500 / 1.1) < 1e-12 and abs(t_spec["spread"] - 3.0 * 1e-4 * 500 / 1.1) < 1e-12
    assert abs(pair_terms("USDJPY", "opt", 110.0, Spec(point=1e-3))["spread"] - 0.7 * 0.01 * 500 / 110.0) < 1e-12
    assert pair_terms("EURUSD", "opt", 1.1, Spec(swap_long=3.0, swap_short=2.0))["swap_day"][1] == 0.0          # a credit on both legs is not a cost in the markup frame
    # the hedge: a hung BUY side (long) is hedged by a SELL (-1) with its own margin, a hung SELL side by a BUY (+1); not locked -> margin 0
    doc = mkdoc([-100.0] * 48, [0.0] * 48, [100.0] * 48, [0.0] * 48)
    ep, slots = hedge_slots(doc, 10.0, "side")
    assert slots[0][0] == (-1, 100.0) and slots[1][0] == (+1, 0.0) and len(slots) == 2 and len(ep) == 48
    assert hedge_slots(doc, 1e9, "side")[1][0][0] == (-1, 0.0)
    doc_s = mkdoc([0.0] * 48, [-100.0] * 48, [0.0] * 48, [100.0] * 48)
    assert hedge_slots(doc_s, 10.0, "side")[1][1][0] == (+1, 100.0)
    # swap: 48 hours of margin 100 at -0.01 per day = 2 days x -1.0, one entry per UTC day, stamped with the day's last hour
    terms = {"swap_day": {1: 0.5, -1: -0.01}, "spread": 0.0}
    ent, tot = friction_entries(ep, slots, terms)
    assert abs(tot["swap"] - (-2.0)) < 1e-9 and tot["spread"] == 0.0 and tot["hours"] == 48, tot
    assert [(e, round(c, 9)) for e, c in ent] == [(ep[23], -1.0), (ep[47], -1.0)], ent
    # the direction decides the rate: the hung SELL side is hedged by a BUY and earns +0.5 per day per margin (a credit)
    _, tot_s = friction_entries(*hedge_slots(doc_s, 10.0, "side"), terms)
    assert abs(tot_s["swap"] - 100.0) < 1e-9, tot_s
    # spread: charged on ADDED hedge margin only - open at 100, a knee to 150, off, open again at 80: (100 + 50 + 80) x 0.01 = 2.3
    lf = [0.0] * 10 + [-50.0] * 10 + [-60.0] * 10 + [0.0] * 10 + [-50.0] * 8
    lm = [0.0] * 10 + [100.0] * 10 + [150.0] * 10 + [0.0] * 10 + [80.0] * 8
    doc2 = mkdoc(lf, [0.0] * len(lf), lm, [0.0] * len(lf))
    ep2, sl2 = hedge_slots(doc2, 20.0, "side")
    _, tot2 = friction_entries(ep2, sl2, {"swap_day": {1: 0.0, -1: 0.0}, "spread": 0.01})
    assert abs(tot2["spread"] - (-2.3)) < 1e-9 and tot2["swap"] == 0.0, tot2
    # no lock, no friction; zero rates, no entries; hours outside [a, b) are skipped
    assert friction_entries(*hedge_slots(doc, 1e9, "side"), terms)[0] == []
    assert friction_entries(ep, slots, zero)[0] == [] or all(c == 0.0 for _, c in friction_entries(ep, slots, zero)[0])
    e_cut, t_cut = friction_entries(ep, slots, terms, a=ep[24])
    assert abs(t_cut["swap"] - (-1.0)) < 1e-9 and len(e_cut) == 1
    e_end, t_end = friction_entries(ep, slots, terms, b=ep[24])                                  # the window END is exclusive too: the second day is out
    assert abs(t_end["swap"] - (-1.0)) < 1e-9 and len(e_end) == 1 and e_end[0][0] == ep[23], (e_end, t_end)
    # 'leg': the NET margin is hedged while the SUM is below -D, direction opposite to the bigger side, a flip charges the whole new hedge
    doc3 = mkdoc([-60.0, -60.0, -60.0, -60.0], [-60.0, -60.0, -60.0, -60.0], [10.0, 10.0, 10.0, 10.0], [4.0, 4.0, 12.0, 10.0])
    _, sl3 = hedge_slots(doc3, 50.0, "leg")
    assert sl3[0] == [(-1, 6.0), (-1, 6.0), (+1, 2.0), (-1, 0.0)], sl3[0]
    _, tot3 = friction_entries(*hedge_slots(doc3, 50.0, "leg"), {"swap_day": {1: 0.0, -1: 0.0}, "spread": 1.0})
    assert abs(tot3["spread"] - (-(6.0 + 2.0))) < 1e-9, tot3                    # open 6, nothing added at hour 2 -> flip: 2 new, hour 3 net 0 so off
    # 'account': the same net hedge, but only in the hours of the trigger set
    doc4 = mkdoc([-1.0] * 4, [0.0] * 4, [10.0] * 4, [4.0] * 4)
    ep4 = doc4["sides"]["long"]["hour_epoch"]
    _, sl4 = hedge_slots(doc4, 0.0, "account", trigger={ep4[1], ep4[2]})
    assert sl4[0] == [(-1, 0.0), (-1, 6.0), (-1, 6.0), (-1, 0.0)], sl4
    for bad in (("side", "x"), ("bogus", None)):
        try:
            hedge_slots(doc4, 0.0, bad[0], trigger=bad[1]) if bad[0] == "bogus" else hedge_slots(doc4, 0.0, "account")
            raise AssertionError("must refuse %r" % (bad,))
        except ValueError:
            pass
    # the cell: zero friction reproduces the bound, the identity income(friction) = income(bound) + swap + spread holds, trades stay the bound's, the floor never rises above the bound's by more than the friction
    cyc = [{"direction": 1, "closed": True, "profit": 20.0, "close_time": "2020-01-02T05:00:00"}]
    lf5 = [0.0] * 6 + [-400.0] * 30 + [-10.0] * 6 + [0.0] * 6
    lm5 = [10.0] * 6 + [300.0] * 30 + [20.0] * 6 + [10.0] * 6
    doc5 = mkdoc(lf5, [0.0] * len(lf5), lm5, [5.0] * len(lf5), cyc)
    c = cell(doc5, "EURUSD", "mid", 1.1, Spec(swap_long=-10.0, swap_short=-30.0), ks=(0.25,), modes=("side",))      # a hung buy is hedged by a sell: spec -30 against the markup -20
    bn = c[("side", 0.25, "bound")]
    for sc in SCEN:
        n = c[("side", 0.25, sc)]
        assert abs(n["income"] - (bn["income"] + n["swap"] + n["spread"])) < 1e-6, (sc, n, bn)
        assert n["trades"] == bn["trades"] == 1 and n["swap"] <= 0.0 and n["spread"] < 0.0 and n["hedged_hours"] == 30, n
    assert c[("side", 0.25, "pess")]["income"] < c[("side", 0.25, "opt")]["income"] < bn["income"], c            # the pessimistic frame costs more than the optimistic one
    a_, b_ = T._ep(doc5["window"][0]), T._ep(doc5["window"][1])
    base = B.lock_leg(doc5, 0.25 * c["control"]["floor"], "side")
    ep5, sl5 = hedge_slots(doc5, 0.25 * c["control"]["floor"], "side")
    ent5, _t5 = friction_entries(ep5, sl5, zero, a_, b_)
    assert ent5 == [] and B.numbers(base, a_, b_)["income"] == bn["income"], "нулевые ставки обязаны дать границу"
    # T-537 hook: a per-hour swap array (the years' rates) is used hour by hour; a scenario the hook does not know falls back to the constant frames; an array equal to a constant frame gives that frame's numbers
    import numpy as np
    arr_terms = {"swap_arr": {1: np.full(48, 0.5), -1: np.array([-0.01] * 24 + [-0.02] * 24)}, "spread": 0.0}
    e_arr, t_arr = friction_entries(ep, slots, arr_terms)
    assert abs(t_arr["swap"] - (-3.0)) < 1e-9 and [(e, round(c, 9)) for e, c in e_arr] == [(ep[23], -1.0), (ep[47], -2.0)], (t_arr, e_arr)
    tf = terms_for("opt", "EURUSD", 1.1, Spec(), ep, terms_of=lambda sc, sym, era, ep_: arr_terms if sc == "era" else None)
    assert tf == pair_terms("EURUSD", "opt", 1.1, Spec()) and terms_for("era", "EURUSD", 1.1, Spec(), ep, terms_of=lambda sc, sym, era, ep_: arr_terms if sc == "era" else None) is arr_terms
    sp_c = Spec(swap_long=-10.0, swap_short=-30.0)
    t_opt_c = pair_terms("EURUSD", "opt", 1.1, sp_c)
    hook = lambda sc, sym, era, ep_: ({"swap_arr": {d: np.full(len(ep_), t_opt_c["swap_day"][d]) for d in (1, -1)}, "spread": t_opt_c["spread"]} if sc == "era" else None)      # noqa: E731
    c_h = cell(doc5, "EURUSD", "mid", 1.1, sp_c, ks=(0.25,), modes=("side",), scens=("opt", "era"), terms_of=hook)
    assert abs(c_h[("side", 0.25, "era")]["income"] - c_h[("side", 0.25, "opt")]["income"]) < 1e-9 and abs(c_h[("side", 0.25, "era")]["floor"] - c_h[("side", 0.25, "opt")]["floor"]) < 1e-9, c_h
    # judge on synthetic cells: a clear win in opt and a loss in pess is the 'depends on the rates' verdict
    def fake(ctl_y, opt_y, pess_y, dfl):
        return {"control": {"yearly": ctl_y}, ("side", 0.25, "opt"): {"yearly": opt_y, "dfloor": dfl}, ("side", 0.25, "pess"): {"yearly": pess_y, "dfloor": dfl}}
    cells_ok = {("S%d" % i, "mid"): fake(0.1, 0.3, 0.05, -0.5) for i in range(18)}
    pt = {era: {"account": {(0.25, "opt"): {"yearly": 0.05 if era == "mid" else 0.6}, (0.25, "pess"): {"yearly": 0.02 if era == "mid" else 0.3}}} for era in ERAS}
    got = [v for _, v, _ in judge(cells_ok, pt)]
    assert got == ["СБЫЛОСЬ", "СБЫЛОСЬ", "СБЫЛОСЬ", "СБЫЛОСЬ", "не сработало", "ДА"], got
    cells_bad = {("S%d" % i, "mid"): fake(0.1, 0.05, 0.02, -0.1) for i in range(18)}
    got = [v for _, v, _ in judge(cells_bad, pt)]
    assert got[0] == "ПРОМАХ" and got[1] == "ПРОМАХ" and got[4] == "СРАБОТАЛО" and got[5] == "нет", got
    assert judge(cells_ok, None)[3][1] == "НЕ СЧИТАЛОСЬ"
    # the f2 boundary: exactly 11 cells above the control is a miss, 12 holds (f3 and the kill have their own boundaries: 9 and 8)
    def cut(k_above, pess_above):
        cs = {}
        for i in range(18):
            cs[("S%d" % i, "mid")] = fake(0.1, 0.3 if i < k_above else 0.05, 0.3 if i < pess_above else 0.05, -0.5)
        return cs
    assert judge(cut(11, 0), pt)[1][1] == "ПРОМАХ" and judge(cut(12, 0), pt)[1][1] == "СБЫЛОСЬ"
    assert judge(cut(18, 9), pt)[2][1] == "СБЫЛОСЬ" and judge(cut(18, 10), pt)[2][1] == "ПРОМАХ"
    assert judge(cut(8, 0), pt)[4][1] == "СРАБОТАЛО" and judge(cut(9, 0), pt)[4][1] == "не сработало"
    # the price cache: the median of the closes, computed once and then read back
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        cp = os.path.join(td, "p.json")
        calls = []

        def rd(sym, cache, a, b):
            calls.append(sym)
            return {i: 1.0 + (i % 3) * 0.1 for i in range(1500)}
        p1 = era_price("EURUSD", "mid", rd, cp)
        p2 = era_price("EURUSD", "mid", rd, cp)
        assert abs(p1 - 1.1) < 1e-9 and p1 == p2 and len(calls) == 1, (p1, p2, calls)
        try:
            era_price("EURUSD", "early", lambda *x: {1: 1.0}, cp)
            raise AssertionError("must refuse a price from a handful of bars")
        except ValueError:
            pass
    print("t534_friction self-test: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--sym", default="USDJPY")
    ap.add_argument("--era", default="mid", choices=ERAS)
    ap.add_argument("--write", default=None)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.mini:
        return mini(a.sym, a.era)
    if a.report:
        text = report()
        if a.write:
            with io.open(a.write, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            print("отчёт: %s" % a.write)
        else:
            sys.stdout.write(text)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
