# -*- coding: utf-8 -*-
"""T-534: THE LOCK AS AN UPPER BOUND - WHAT A FRICTIONLESS HEDGE LOCK WOULD DO TO THE FLOOR, READ OFF THE SAVED PER-SIDE CURVES.

WHY. The forums' standard answer to a deep grid is the LOCK (MQL5: Open lock, Hedging Locking, Drawdown Reduction EA, the zone recovery, ExitFromLock): when the drawdown reaches a level, open the
opposite position of the whole open volume - the floating loss stops moving, nothing is realised - and take it off when the price is back at the lock price. Every exit the repo has tested REALISES the
loss (age, money, the heavy side, partial exits) and lost; the lock was never tried (T-530 dn-03 P1). A real lock needs a new engine mode, but its UPPER BOUND is a pure function of the curves:
while a side's floating loss is below -D the lock sits and the side's floating stays at -D (the opposite leg gains what the basket loses; new knees are hedged as they come); when the floating
climbs back above -D the lock is lifted at the lock price and the curve is the basket's own again. Closed cycles do not change (they close at their TP after the lock is lifted), the margin
column is left alone, and NOTHING of the friction is charged: spread of the lock leg, swap on the locked volume, the hedged-margin rule. So the numbers below can only be too good; if even they do
not lower the floor the engine mode is not worth building, and if they do the next step is the friction.

ARMS. mode 'side': the floating of EACH side is clamped from below at -D. mode 'leg': the SUM of the two sides is clamped at -D. D = k x the control floor of the same cell, k = 0.25 and 0.5.
CELLS. nine champions x early (2010-05-20..2014-12-01) and mid (2015-01-20..2022-05-01), the T-508 common windows, clean start; the portfolio of nine on one account (piggy bank).

    python -X utf8 scripts/t534_lock_bound.py --report --write docs/reports/T534_lock_bound.txt
    python -X utf8 scripts/t534_lock_bound.py --self-test
"""
# table:ok - the rows are a bound on a lever read off saved curves; numerator, denominator and trades stand in every row, the verdict is paired against the control of the same cell
from __future__ import annotations

import argparse
import io
import os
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
TIE = 0.02


def lock_leg(doc: dict, D: float, mode: str = "side") -> dict:
    """The leg ({hours: [(epoch, floating, margin)], cycles: [(epoch, profit)]}) of the run with the lock at depth D (account currency, D >= 0): mode 'side' clamps the floating of each side from
    below at -D, mode 'leg' clamps their sum. Built exactly like t508_floor_levers._leg (carried floating and margin of closed hours), only the floating column differs."""
    if D < 0:
        raise ValueError("глубина замка D = %r: не может быть отрицательной" % D)
    if mode not in MODES:
        raise ValueError("режим %r: бывает side или leg" % mode)
    import closed_hours as CH
    import t354_short_ladder as S
    import t508_floor_levers as T
    sd = doc["sides"]
    ep = sd["long"]["hour_epoch"] or sd["short"]["hour_epoch"] or []
    car = {k: S.carry_floating(sd[k]["floating_close"]) for k in ("long", "short")}
    mc = {k: CH.carried(sd[k]["margin_close"]) for k in ("long", "short")}

    def at(arr, i):
        return arr[i] if i < len(arr) else 0.0
    hours = []
    for i, e in enumerate(ep):
        f = [at(car["long"], i), at(car["short"], i)]
        fl = sum(max(v, -D) for v in f) if mode == "side" else max(sum(f), -D)
        hours.append((int(e), fl, T._margin(at(mc["long"], i), at(mc["short"], i))))
    cycles = sorted((T._close_ep(c["close_time"]), float(c["profit"])) for c in (doc.get("cycles_raw") or [])      # T-651: the hour of the close, as _leg
                    if c.get("closed") and c.get("profit") is not None and c.get("direction") in (1, -1) and c.get("close_time"))
    return {"hours": hours, "cycles": cycles}


def episodes(doc: dict, D: float, a: int | None = None, b: int | None = None) -> dict:
    """The lock as a CALENDAR: per side the maximal runs of hours in which the side's floating is below -D (the lock sits), within [a, b) when given. {"hours", "any_hours", "sides": {long|short:
    {episodes, locked_hours, longest_hours, open_at_end}}}. A lock that sits for months is a deferral, not a cure: the bound above is free only while the price comes back."""
    import t354_short_ladder as S
    sd = doc["sides"]
    ep = sd["long"]["hour_epoch"] or sd["short"]["hour_epoch"] or []
    car = {k: S.carry_floating(sd[k]["floating_close"]) for k in ("long", "short")}
    idx = [i for i, e in enumerate(ep) if (a is None or e >= a) and (b is None or e < b)]
    out, any_h = {}, 0
    flags = {k: [(car[k][i] if i < len(car[k]) else 0.0) < -D for i in idx] for k in ("long", "short")}
    for k in ("long", "short"):
        runs, cur = [], 0
        for on in flags[k]:
            if on:
                cur += 1
            elif cur:
                runs.append(cur)
                cur = 0
        open_end = cur > 0
        if cur:
            runs.append(cur)
        out[k] = {"episodes": len(runs), "locked_hours": sum(runs), "longest_hours": max(runs) if runs else 0, "open_at_end": open_end}
    any_h = sum(1 for x, y in zip(flags["long"], flags["short"]) if x or y)
    return {"hours": len(idx), "any_hours": any_h, "sides": out}


def numbers(leg: dict, a: int, b: int) -> dict:
    import t508_floor_levers as T
    m = T.measure(T._cut(leg, a, b))
    years = (b - a) / T._YEAR
    return {"income": m["income"], "floor": m["floor"], "trades": m["trades"], "yearly": (m["income"] / years) / m["floor"] if m["floor"] > 0 else None}


def cell(doc: dict, ks=KS, modes=MODES) -> dict:
    """{'control': numbers, (mode, k): numbers + dfloor, dincome} for one document on its own window (the control leg is the T-508 one, built by _leg)."""
    import t508_floor_levers as T
    a, b = T._ep(doc["window"][0]), T._ep(doc["window"][1])
    ctl = numbers(T._leg(doc), a, b)
    out = {"control": ctl}
    for mode in modes:
        for k in ks:
            n = numbers(lock_leg(doc, k * ctl["floor"], mode), a, b)
            n["dfloor"] = n["floor"] / ctl["floor"] - 1.0 if ctl["floor"] > 0 else None
            n["dincome"] = (n["income"] - ctl["income"]) / abs(ctl["income"]) if abs(ctl["income"]) > 1e-9 else None
            out[(mode, k)] = n
    return out


def verdict(c: float | None, a: float | None, tie: float = TIE) -> str:
    if c is None or a is None:
        return "-"
    if abs(a - c) <= max(0.002, tie * abs(c)):
        return "ничья"
    return "выше" if a > c else "ниже"


def judge(cells: dict, port: dict | None) -> list:
    """predict_1003a against the numbers (arm: mode 'side', k = 0.5; cells = {(sym, era): cell()}, port = portfolio result of the mid era or None)."""
    arm = ("side", 0.5)
    rows = [(k, c) for k, c in cells.items() if arm in c]
    n = len(rows)
    drops = [c[arm]["dfloor"] for _, c in rows if c[arm]["dfloor"] is not None]
    l1 = sum(1 for d in drops if d <= -0.20)
    med = sorted(drops)[len(drops) // 2] if drops else None
    l2 = sum(1 for _, c in rows if c[arm]["dincome"] is not None and c[arm]["dincome"] > 0.05)
    pos = [(c[arm]["yearly"] - c["control"]["yearly"]) / c["control"]["yearly"] for _, c in rows if c["control"]["yearly"] is not None and c["control"]["yearly"] > 0.01 and c[arm]["yearly"] is not None]
    medimp = sorted(pos)[len(pos) // 2] if pos else None
    higher = sum(1 for _, c in rows if verdict(c["control"]["yearly"], c[arm]["yearly"]) == "выше")
    out = [("l1 при k = 0.5 рукой 'сторона' пол падает не менее чем на 20% в не менее чем 14 ячейках из 18", "СБЫЛОСЬ" if l1 >= 14 else "ПРОМАХ", "%d из %d, медиана %s" % (l1, n, "-" if med is None else "%+.0f%%" % (100 * med))),
           ("l2 доход растёт более чем на 5% не более чем в 6 ячейках из 18", "СБЫЛОСЬ" if l2 <= 6 else "ПРОМАХ", "%d из %d" % (l2, n)),
           ("l3 медианное улучшение годового отношения не менее +40% (по ячейкам с положительным контролем) и выше контроля вне ничьей не менее чем в 15 ячейках", "СБЫЛОСЬ" if medimp is not None and medimp >= 0.4 and higher >= 15 else "ПРОМАХ",
            "медиана %s по %d ячейкам, выше в %d из %d" % ("-" if medimp is None else "%+.0f%%" % (100 * medimp), len(pos), higher, n))]
    if port is not None:
        d = port["side"][0.5]["floor"] / port["control"]["floor"] - 1.0
        out.append(("l4 совместный пол девяти на mid при k = 0.5 падает не менее чем на 25%", "СБЫЛОСЬ" if d <= -0.25 else "ПРОМАХ", "%+.0f%% (контроль %.0f, замок %.0f)" % (100 * d, port["control"]["floor"], port["side"][0.5]["floor"])))
    else:
        out.append(("l4 совместный пол девяти на mid при k = 0.5 падает не менее чем на 25%", "НЕ СЧИТАЛОСЬ", "нет всех девяти ног на mid"))
    killed = (med is not None and med > -0.10) or higher < 10
    out.append(("УБИВАЕТ: медианное падение пола при k = 0.5 меньше 10% либо отношение выше в менее чем 10 ячейках из 18", "СРАБОТАЛО" if killed else "не сработало", "медиана %s, выше в %d" % ("-" if med is None else "%+.0f%%" % (100 * med), higher)))
    return out


def portfolio(docs: dict) -> dict | None:
    """The nine legs on ONE account (piggy bank): control, and every leg locked at k x its OWN control floor ('side' arm), plus the ACCOUNT lock: the joint floating clamped at -k x the joint floor."""
    import t508_floor_levers as T
    if len(docs) < 3:
        return None
    a = max(T._ep(d["window"][0]) for d in docs.values())
    b = min(T._ep(d["window"][1]) for d in docs.values())
    years = (b - a) / T._YEAR
    if years < 3.0:
        return None
    ctl_legs = {s: T._cut(T._leg(d), a, b) for s, d in docs.items()}
    ctl = T._row_of(T._joint_leg(list(ctl_legs.values())), years)
    out = {"control": ctl, "years": years, "n": len(docs), "side": {}, "leg": {}, "account": {}}
    own = {s: T.measure(ctl_legs[s])["floor"] for s in docs}
    for mode in MODES:
        for k in KS:
            legs = [T._cut(lock_leg(docs[s], k * own[s], mode), a, b) for s in docs]
            out[mode][k] = T._row_of(T._joint_leg(legs), years)
    jl = T._joint_leg(list(ctl_legs.values()))
    for k in KS:
        D = k * ctl["floor"]
        hs = [(e, max(f, -D), m) for e, f, m in jl["hours"]]
        out["account"][k] = T._row_of({"hours": hs, "cycles": jl["cycles"], "fl0": 0.0, "carried": False}, years)
    return out


def report(loader=None) -> str:
    import t508_floor_levers as T
    from t532_swap_arm import control_doc
    loader = loader or control_doc
    L = ["T-534 ЗАМОК КАК ВЕРХНЯЯ ГРАНИЦА: что сделал бы замок без трения с полом и годовым отношением (scripts/t534_lock_bound.py --report, %s)" % time.strftime("%Y-%m-%d %H:%M"),
         "ПРОИСХОЖДЕНИЕ: кривые сторон девяти чемпионов на общих окнах T-508 (early 2010-05-20..2014-12-01, mid 2015-01-20..2022-05-01, Dukascopy, чистый счёт); замок: плавающее зажато снизу на -D, D = k x пол контроля "
         "ячейки; рука 'сторона' - у каждой стороны отдельно, 'нога' - у суммы сторон. БЕЗ ТРЕНИЯ: спред и своп замковой ноги, маржа хеджа не считаются, закрытые циклы те же - числа могут быть только слишком хороши. "
         "Ничья - в пределах %.0f%% годового отношения контроля." % (100 * TIE), ""]
    cells, docs_by_era, lockwin = {}, {e: {} for e in ERAS}, {}
    for era in ERAS:
        L.append("ЭПОХА %s, окно %s..%s" % (era, T.COMMON_ERA[era][0], T.COMMON_ERA[era][1]))
        L.append("  %-8s %-14s %9s %9s %7s %7s | %9s %9s  %s" % ("нога", "рука", "доход", "пол", "год", "сделок", "d доход", "d пол", "против контроля"))
        for sym in LEGS9:
            doc = loader(sym, era)
            if doc is None or not doc.get("sides"):
                L.append("  %-8s нет документа" % sym)
                continue
            docs_by_era[era][sym] = doc
            c = cell(doc)
            cells[(sym, era)] = c
            f = lambda n: "-" if n["yearly"] is None else "%.2f" % n["yearly"]                   # noqa: E731
            ct = c["control"]
            L.append("  %-8s %-14s %9.0f %9.0f %7s %7d |" % (sym, "контроль", ct["income"], ct["floor"], f(ct), ct["trades"]))
            for mode in MODES:
                for k in KS:
                    n = c[(mode, k)]
                    L.append("  %-8s %-14s %9.0f %9.0f %7s %7d | %9s %9s  %s" % ("", "%s k=%.2f" % (mode, k), n["income"], n["floor"], f(n), n["trades"],
                                                                               "-" if n["dincome"] is None else "%+.0f%%" % (100 * n["dincome"]), "-" if n["dfloor"] is None else "%+.0f%%" % (100 * n["dfloor"]),
                                                                               verdict(ct["yearly"], n["yearly"])))
            a_, b_ = T._ep(doc["window"][0]), T._ep(doc["window"][1])
            tl = []
            for k in KS:
                e = episodes(doc, k * ct["floor"], a_, b_)
                sd_ = e["sides"]
                tl.append("k=%.2f: эпизодов %d, часов с замком %.1f%%, самый долгий %.0f сут, на конец окна %d стор." % (
                    k, sd_["long"]["episodes"] + sd_["short"]["episodes"], 100.0 * e["any_hours"] / max(1, e["hours"]),
                    max(sd_["long"]["longest_hours"], sd_["short"]["longest_hours"]) / 24.0, int(sd_["long"]["open_at_end"]) + int(sd_["short"]["open_at_end"])))
                lockwin[(sym, era, k)] = e
            L.append("  %-8s %-14s %s" % ("", "замок во времени", "; ".join(tl)))
        L.append("")
    L.append("ПОРТФЕЛЬ ДЕВЯТИ НА ОДНОМ СЧЁТЕ (копилка): контроль против замка у каждой ноги ('сторона', 'нога') и против замка на весь счёт ('счёт': совместное плавающее зажато на -k x совместный пол контроля)")
    port = {}
    for era in ERAS:
        p = portfolio(docs_by_era[era]) if len(docs_by_era[era]) == len(LEGS9) else None
        port[era] = p
        if p is None:
            L.append("  %s: не все девять ног" % era)
            continue
        ct = p["control"]
        L.append("  ЭПОХА %s (%.1f лет): контроль доход %.0f, пол %.0f, год %.2f, сделок %d" % (era, p["years"], ct["income"], ct["floor"], ct["yearly"] or 0.0, ct["trades"]))
        cj = T._joint_leg([T._cut(T._leg(d), max(T._ep(x["window"][0]) for x in docs_by_era[era].values()), min(T._ep(x["window"][1]) for x in docs_by_era[era].values())) for d in docs_by_era[era].values()])
        mj = T.measure(cj)
        L.append("      доход закрытых циклов контроля %.0f (%.0f в год), терминальное плавающее %.0f: числитель считается ЗАКРЫТЫМИ циклами, а замок лечит знаменатель и висяк на конец окна" % (mj["closed"], mj["closed"] / p["years"], mj["terminal"]))
        for arm in ("side", "leg", "account"):
            for k in KS:
                r = p[arm][k]
                L.append("      %-8s k=%.2f: доход %.0f (%+.0f), пол %.0f (%+.0f%%), год %s, сделок %d" % (arm, k, r["income"], r["income"] - ct["income"], r["floor"], 100 * (r["floor"] / ct["floor"] - 1.0),
                                                                                                      "-" if r["yearly"] is None else "%.2f" % r["yearly"], r["trades"]))
    L.append("")
    L.append("ПРЕДСКАЗАНИЯ T-534 (predict_1003a, записаны до счёта) ПРОТИВ ЧИСЕЛ:")
    for what, verdict_, num in judge(cells, port.get("mid")):
        L.append("   (%s) - %s: %s" % (what, verdict_, num))
    L.append("ЧИТАТЬ ТАК: это ВЕРХНЯЯ граница пользы замка. Она не считает: спред при снятии замка, своп на замковой ноге (платят оба конца), маржу хеджа (на Альфе множитель 1.0), риск, что цена не вернётся к цене "
             "замка (замок висит, пока цена не вернётся, а новые циклы стороны в замке не идут), и того, что вход замка и снятие замка в реальности происходят с задержкой. Если граница не снижает пол - режим ядра не нужен; "
             "если снижает сильно - следующий шаг учёт трения на тиках.")
    return "\n".join(L) + "\n"


def self_test() -> int:
    import t508_floor_levers as T

    def mkdoc(long_f, short_f, cycles, w0="2020-01-01", w1="2020-01-02"):
        n = len(long_f)
        ep = [T._ep(w0) + 3600 * i for i in range(n)]
        side = lambda f: {"hour_epoch": ep, "floating_close": list(f), "floating_min": list(f), "margin_close": [1.0] * n}      # noqa: E731
        return {"symbol": "TST", "window": [w0, w1], "sides": {"long": side(long_f), "short": side(short_f)}, "cycles_raw": cycles,
                "leg": {"hours": [(e, a + b, 2.0) for e, a, b in zip(ep, long_f, short_f)], "cycles": []}}
    cyc = [{"direction": 1, "closed": True, "profit": 20.0, "close_time": "2020-01-01T05:00:00"}]
    doc = mkdoc([0.0, -10.0, -50.0, -80.0, -30.0, 0.0], [0.0, 0.0, -5.0, -5.0, 0.0, 0.0], cyc)
    ctl = T._leg(doc)
    # D very large: the control, hour by hour; D = 0: no floating loss at all; 'side' clamps each side, 'leg' the sum
    assert lock_leg(doc, 1e18, "side")["hours"] == ctl["hours"] and lock_leg(doc, 1e18, "leg")["hours"] == ctl["hours"]
    assert [h[1] for h in lock_leg(doc, 0.0, "side")["hours"]] == [0.0] * 6
    assert [h[1] for h in lock_leg(doc, 20.0, "side")["hours"]] == [0.0, -10.0, -25.0, -25.0, -20.0, 0.0], [h[1] for h in lock_leg(doc, 20.0, "side")["hours"]]
    assert [h[1] for h in lock_leg(doc, 20.0, "leg")["hours"]] == [0.0, -10.0, -20.0, -20.0, -20.0, 0.0]
    assert lock_leg(doc, 20.0, "side")["cycles"] == ctl["cycles"] == [(T._ep("2020-01-01") + 5 * 3600, 20.0)]      # T-651: booked at the hour of the close (05:00), as _leg
    # the margin column is untouched, a bad D or mode is refused
    assert [h[2] for h in lock_leg(doc, 20.0, "side")["hours"]] == [h[2] for h in ctl["hours"]]
    for bad in ((-1.0, "side"), (5.0, "both")):
        try:
            lock_leg(doc, *bad)
            raise AssertionError("must refuse %r" % (bad,))
        except ValueError:
            pass
    # monotone: a shallower lock never needs more capital, never earns less than the control, and the control is the shallowest bound
    a, b = T._ep(doc["window"][0]), T._ep(doc["window"][1])
    n_ctl = numbers(ctl, a, b)
    n10, n40 = numbers(lock_leg(doc, 10.0, "side"), a, b), numbers(lock_leg(doc, 40.0, "side"), a, b)
    assert n10["floor"] <= n40["floor"] <= n_ctl["floor"] + 1e-9 and n10["income"] >= n40["income"] - 1e-9 >= n_ctl["income"] - 1e-9 - 1e-9, (n10, n40, n_ctl)
    assert n10["trades"] == n_ctl["trades"] == 1
    # cell(): the control reproduced by the 'infinite' arm is the cell's own control; dfloor of a real lock is negative here
    c = cell(doc)
    exp = numbers(lock_leg(doc, 0.5 * c["control"]["floor"], "side"), a, b)                      # the cell's arm IS the lock at k x the control floor
    assert abs(c[("side", 0.5)]["floor"] - exp["floor"]) < 1e-9 and abs(c[("side", 0.5)]["income"] - exp["income"]) < 1e-9 and exp["floor"] < c["control"]["floor"], (c, exp)
    assert abs(c[("side", 0.5)]["dfloor"]) < 1.0 and c[("side", 0.25)]["floor"] <= c[("side", 0.5)]["floor"] + 1e-9 and c[("leg", 0.5)]["floor"] <= c["control"]["floor"] + 1e-9
    # verdict words and the judge on synthetic cells
    assert verdict(1.0, 1.015) == "ничья" and verdict(1.0, 1.5) == "выше" and verdict(1.0, 0.5) == "ниже" and verdict(None, 1.0) == "-"
    def fake(ctl_y, arm_y, dfl, dinc):
        return {"control": {"yearly": ctl_y}, ("side", 0.5): {"yearly": arm_y, "dfloor": dfl, "dincome": dinc}}
    good = {("S%d" % i, "mid"): fake(0.1, 0.2, -0.4, 0.01) for i in range(18)}
    pg = {"control": {"floor": 100.0}, "side": {0.5: {"floor": 60.0}}}
    assert [v for _, v, _ in judge(good, pg)] == ["СБЫЛОСЬ", "СБЫЛОСЬ", "СБЫЛОСЬ", "СБЫЛОСЬ", "не сработало"], judge(good, pg)
    bad_cells = {("S%d" % i, "mid"): fake(0.1, 0.1, -0.02, 0.2) for i in range(18)}
    assert [v for _, v, _ in judge(bad_cells, {"control": {"floor": 100.0}, "side": {0.5: {"floor": 95.0}}})] == ["ПРОМАХ", "ПРОМАХ", "ПРОМАХ", "ПРОМАХ", "СРАБОТАЛО"]
    assert judge(good, None)[3][1] == "НЕ СЧИТАЛОСЬ"
    # the lock as a calendar: runs of hours below -D per side, the window cut, an open lock at the end, no lock at a very deep D
    e = episodes(doc, 20.0)
    assert e["hours"] == 6 and e["any_hours"] == 3 and e["sides"]["long"] == {"episodes": 1, "locked_hours": 3, "longest_hours": 3, "open_at_end": False} and e["sides"]["short"]["episodes"] == 0, e
    doc2 = mkdoc([0.0, -50.0, 0.0, -50.0, -60.0, -70.0], [0.0] * 6, cyc)
    assert episodes(doc2, 20.0)["sides"]["long"] == {"episodes": 2, "locked_hours": 4, "longest_hours": 3, "open_at_end": True}
    assert episodes(doc, 100.0)["sides"]["long"]["episodes"] == 0 and episodes(doc, 100.0)["any_hours"] == 0
    assert episodes(doc, 20.0, a=T._ep(doc["window"][0]) + 3 * 3600)["hours"] == 3 and episodes(doc, 20.0, a=T._ep(doc["window"][0]) + 3 * 3600)["sides"]["long"]["locked_hours"] == 2
    print("t534_lock_bound self-test: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--write", default=None)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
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
