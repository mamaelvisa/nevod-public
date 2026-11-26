# -*- coding: utf-8 -*-
"""T-485 п.3: DOES THE MOMENT OF THE ALARM TELL A SALVAGEABLE ACCOUNT FROM A HOPELESS ONE - BEFORE RULE (в) IS USED.

Rule (в) of item 2 pours only into an account that is salvageable by a sign READABLE AT THE ALARM, and cuts
otherwise. The sign the task names is T-409's: the retracement the deepest open basket needs to reach its target,
over the tape's monthly reach (D = R / reach; D > 1 - the target stands farther than the tape usually goes in a
month). The labels are T-366's: of the control accounts that died, those whose floating at the window's end is smaller
than 0.1 of the deposit would have recovered by themselves (16 of 94 on 28.09), the rest would not.

THE CHECK. D at the hour the 70% line was crossed (the g70 arm's firing hour - the same hour on the control path, the
two are one path until then), recovered against not recovered:
  * the separation - AUC, the chance that a random recovered account has a LOWER D than a random hopeless one
    (0.5 - no signal);
  * on BOTH halves of the accounts split by the alarm date, and a threshold chosen on one half judged on the other,
    in both directions (a rule read off one half is a rule only if the other half obeys it);
  * the accounts the table cannot price (a symbol outside T-409's pools, a depth beyond its cells) are counted, not
    dropped silently.
Without a signal on both halves rule (в) is not taken (T-485 accept item 3), and the report says so.

    python -X utf8 scripts/t485_salvage.py --self-test
    python -X utf8 scripts/t485_salvage.py
"""
# table:ok - a separation check of one sign against labels, no arms and no money verdict
# rank:ok - no candidate is selected: the threshold is judged on the half it was not chosen on, both directions
from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

RESCUE = os.path.join(ROOT, "docs", "reports", "T366_rescue.json")
REACH = os.path.join(ROOT, "docs", "reports", "T409_reach_mechanism.json")
RECOVERED_SHARE = 0.1               # T-366 п.6: the floating at the window's end smaller than 0.1 of the deposit
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T485_salvage.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T485_salvage.json")


def _ts(x) -> int | None:
    if x is None:
        return None
    if isinstance(x, (int, float)):
        return int(x)
    s = str(x)[:19].replace("T", " ")
    return int(dt.datetime.strptime(s, "%Y-%m-%d %H:%M:%S").replace(tzinfo=dt.timezone.utc).timestamp())


def _side(direction) -> str:
    """The cycles carry the side as 1 / -1 (29.09 first run: all 92 unpriced on that alone), older ones as text."""
    if isinstance(direction, (int, float)):
        return "buy" if direction > 0 else "sell"
    return str(direction or "").lower()


def open_basket_at(cycles: list, t: int) -> tuple:
    """(side, levels) of the DEEPEST basket open at t - the one whose need decides the account's fate."""
    best = None
    for c in cycles:
        a, b = _ts(c.get("open_time")), _ts(c.get("close_time"))
        if a is None or a > t or (c.get("closed") and b is not None and b <= t):
            continue
        n = int(c.get("levels") or 0)
        if best is None or n > best[1]:
            best = (_side(c.get("direction")), n)
    return best or (None, 0)


def retrace_pips(floating: float, margin: float, price: float, leverage: float, pip: float):
    """Pips the hanging side needs to come back to its breakeven, from the account's own numbers at the alarm.
    Beyond the ladder's cap no knee opens, the side is a fixed lot, and for ANY currency pair
      margin = lots x contract x base_usd / leverage,   pip value = lots x contract x pip x quote_usd,
    so lots x pip value = margin x leverage x pip / price and the retracement is |floating| x price / (margin x
    leverage x pip). No ladder geometry, no conversion table: both numbers are in the card's hourly curves."""
    if not margin or margin <= 0 or not price or not pip:
        return None
    return abs(float(floating)) * float(price) / (float(margin) * float(leverage) * float(pip))


def side_at(hourly_curves: dict, t: int) -> tuple:
    """(side, floating, margin) of the side that hangs deeper at the last hour not after t."""
    best = None
    for side, key in (("buy", "long"), ("sell", "short")):
        c = hourly_curves.get(key) or {}
        ep = c.get("hour_epoch") or []
        i = None
        for j, e in enumerate(ep):
            if e > t:
                break
            i = j
        if i is None:
            continue
        fl = float((c.get("floating_close") or [0.0])[i] or 0.0)
        mg = float((c.get("margin_close") or [0.0])[i] or 0.0)
        if best is None or fl < best[1]:
            best = (side, fl, mg)
    return best or (None, 0.0, 0.0)


def d_value(table: dict, sym: str, side: str, n: int):
    """R / reach of the cell (side, depth) of the symbol's pool; None when the table cannot price it."""
    row = (table.get("data") or {}).get(sym)
    if not row or side not in (row.get("reach") or {}):
        return None
    cell = (row.get("cells") or {}).get("%s|%d" % (side, n))
    reach = row["reach"][side]
    if not cell or not reach:
        return None
    return float(cell["R"]) / float(reach)


def auc(pos: list, neg: list):
    """P(a random pos value < a random neg value), ties half - the Mann-Whitney separation."""
    if not pos or not neg:
        return None
    s = 0.0
    for p in pos:
        for q in neg:
            s += 1.0 if p < q else (0.5 if p == q else 0.0)
    return s / (len(pos) * len(neg))


def balanced_accuracy(pts: list, d0: float):
    """pts: [(D, recovered)]; the rule 'recovered iff D < d0' scored as the mean of the two recalls."""
    rec = [d for d, r in pts if r]
    hop = [d for d, r in pts if not r]
    if not rec or not hop:
        return None
    return 0.5 * (sum(1 for d in rec if d < d0) / len(rec) + sum(1 for d in hop if d >= d0) / len(hop))


def best_threshold(pts: list):
    cands = sorted({d for d, _r in pts})
    scored = [(balanced_accuracy(pts, d0), d0) for d0 in cands + [max(cands) + 1e-9]] if cands else []
    scored = [x for x in scored if x[0] is not None]
    return max(scored) if scored else (None, None)


def collect(rows: list, table: dict, card_of, price_at, reach_of) -> dict:
    """{points: [...], unpriced: [...]} over the dead controls with a fired g70 alarm. The sign is DIRECT: the
    retracement the hanging side needs at the alarm (retrace_pips from the card's own floating and margin) over the
    tape's monthly reach of that side (T-409's table, or its reach() for a symbol outside the pools). 29.09 first
    run: every alarm sits at the ladder's cap (15 knees at 90 of 92, 13 at two), where the pool table has no cell."""
    pts, unpriced = [], []
    for r in rows:
        ctl, g70 = r["arms"].get("ctl") or {}, r["arms"].get("g70") or {}
        if ctl.get("alive", True) or not g70.get("fired_at"):
            continue
        t = int(g70["fired_at"])
        rec = abs(float(ctl.get("f_end") or 0.0)) < RECOVERED_SHARE * float(r["deposit"])
        card = card_of(r["path"])
        run = (card.get("test_runs") or [{}])[0] or {}
        flags = run.get("worker_flags") or []
        lev = float(flags[flags.index("--account-leverage") + 1]) if "--account-leverage" in flags else 500.0
        side_c, n = open_basket_at(run.get("cycles") or [], t)
        side, fl, mg = side_at(run.get("hourly_curves") or {}, t)
        price, pip = price_at(r["symbol"], t)
        rp = retrace_pips(fl, mg, price, lev, pip) if side else None
        rch = reach_of(r["symbol"], side) if side else None
        d = (rp / rch) if (rp is not None and rch) else None
        row = {"symbol": r["symbol"], "path": r["path"], "alarm": t, "side": side, "depth": n, "side_cycles": side_c,
               "floating": fl, "margin": mg, "price": price, "leverage": lev, "retrace_pips": rp, "reach": rch,
               "D": d, "recovered": rec}
        (pts if d is not None else unpriced).append(row)
    return {"points": pts, "unpriced": unpriced}


def judge(points: list) -> dict:
    pts = sorted(points, key=lambda x: x["alarm"])
    half = len(pts) // 2
    halves = (pts[:half], pts[half:])
    out = {"n": len(pts), "recovered": sum(1 for p in pts if p["recovered"]),
           "auc_all": auc([p["D"] for p in pts if p["recovered"]], [p["D"] for p in pts if not p["recovered"]]),
           "halves": []}
    for i, h in enumerate(halves):
        other = halves[1 - i]
        acc_own, d0 = best_threshold([(p["D"], p["recovered"]) for p in h])
        out["halves"].append({
            "from": dt.datetime.fromtimestamp(h[0]["alarm"], dt.timezone.utc).strftime("%Y-%m-%d") if h else "-",
            "to": dt.datetime.fromtimestamp(h[-1]["alarm"], dt.timezone.utc).strftime("%Y-%m-%d") if h else "-",
            "n": len(h), "recovered": sum(1 for p in h if p["recovered"]),
            "auc": auc([p["D"] for p in h if p["recovered"]], [p["D"] for p in h if not p["recovered"]]),
            "threshold": d0, "acc_own": acc_own,
            "acc_other": balanced_accuracy([(p["D"], p["recovered"]) for p in other], d0) if d0 is not None else None})
    aucs = [h["auc"] for h in out["halves"]]
    others = [h["acc_other"] for h in out["halves"]]
    out["signal"] = bool(all(a is not None and a >= 0.7 for a in aucs)
                         and all(o is not None and o >= 0.65 for o in others))
    return out


def _f(x, fmt="%.2f"):
    return "-" if x is None else fmt % x


def render(res: dict, extra: dict) -> str:
    import provenance
    L = ["T-485 П.3: РАЗЛИЧАЕТ ЛИ МОМЕНТ ТРЕВОГИ СПАСАЕМЫЙ СЧЁТ И БЕЗНАДЁЖНЫЙ - ДО ТОГО, КАК БРАТЬ ПРАВИЛО (в)",
         provenance.stamp(profile="признак T-409 (нужный откат / досягаемость ленты) в час пересечения черты 70%",
                          units={"умерших контролей": extra["dead"], "с оценкой": res["n"]}, window="окна T-366",
                          source="docs/reports/T366_rescue.json, docs/reports/T409_reach_mechanism.json"), "",
         "Метка - T-366: умерший контроль, чей плавающий к концу окна мельче 0.1 депозита, выплыл бы сам. Признак D -",
         "откат, нужный висящей стороне до безубытка в час тревоги (|плавающий| x цена / (маржа x плечо x пункт) - за",
         "упором лестницы сторона есть фиксированный лот), делённый на месячную досягаемость ленты той же стороны",
         "(таблица T-409, для символа вне её пулов - её же reach()). AUC - шанс, что у выплывшего D меньше, чем у",
         "безнадёжного (0.5 - сигнала нет).",
         "Порог выбран на одной половине (по дате тревоги) и судится на другой, в обе стороны. Сигнал - AUC не ниже 0.70",
         "на обеих половинах И перенесённый порог держит сбалансированную точность не ниже 0.65 на чужой половине.", "",
         "умерших контролей с тревогой: %d; с оценкой D: %d (выплыли бы %d); без оценки: %d (%s)" % (
             extra["dead"], res["n"], res["recovered"], len(extra["unpriced"]),
             ", ".join(sorted({"%s %s|%s" % (u["symbol"], u["side"], u["depth"]) for u in extra["unpriced"]}))[:300]
             or "-"),
         "AUC по всем: %s" % _f(res["auc_all"]),
         "ГЛУБИНА САМОЙ ГЛУБОКОЙ КОРЗИНЫ В ЧАС ТРЕВОГИ: %s" % ", ".join(
             "%d колен - %d" % (k, v) for k, v in sorted(extra["depths"].items(), reverse=True)),
         "Таблица T-409 кончается на 12 коленах (DEPTHS 2..12), поэтому признак считается прямо из чисел счёта.", ""]
    L.append("  %-24s %4s %8s %6s %10s %12s %12s" % ("половина", "n", "выплыли", "AUC", "порог D", "точн. своя",
                                                    "точн. чужая"))
    for h in res["halves"]:
        L.append("  %-24s %4d %8d %6s %10s %12s %12s" % (
            "%s..%s" % (h["from"], h["to"]), h["n"], h["recovered"], _f(h["auc"]), _f(h["threshold"], "%.3f"),
            _f(h["acc_own"]), _f(h["acc_other"])))
    L.append("")
    L.append("ВЕРДИКТ: %s" % ("СИГНАЛ ЕСТЬ на обеих половинах - правило (в) можно брать в опыт п.2"
                              if res["signal"] else
                              "СИГНАЛА НЕТ - правило (в) по этому признаку не берётся (T-485 п.3), остаются (а) и (б)"))
    return "\n".join(L) + "\n"


def self_test() -> int:
    day = 86400
    cyc = [{"open_time": "2023-01-01 00:00:00", "close_time": "2023-03-01 00:00:00", "closed": True,
            "direction": "buy", "levels": 7},
           {"open_time": "2023-01-10 00:00:00", "close_time": "2023-01-12 00:00:00", "closed": True,
            "direction": "sell", "levels": 2},
           {"open_time": "2023-02-01 00:00:00", "close_time": None, "closed": False, "direction": "sell", "levels": 3}]
    t = _ts("2023-02-10 00:00:00")
    assert open_basket_at(cyc, t) == ("buy", 7), open_basket_at(cyc, t)            # deepest open, closed ones out
    assert open_basket_at([dict(cyc[0], direction=-1)], t) == ("sell", 7)          # numeric side
    assert open_basket_at(cyc, _ts("2023-03-05 00:00:00")) == ("sell", 3)
    # NZDUSD-like: 1 lot at 0.6, leverage 500 -> margin 120 $; 50 pips against -> floating -500 $ -> 50 pips back
    assert abs(retrace_pips(-500.0, 120.0, 0.6, 500.0, 0.0001) - 50.0) < 1e-9
    # JPY cross: pip 0.01, price 150, 1 lot -> margin 100000 x base_usd / 500; with base_usd = 1: 200 $,
    # pip value = 1000 JPY = 1000/150 $; 30 pips against -> 200 $ -> back 30 pips
    assert abs(retrace_pips(-200.0, 200.0, 150.0, 500.0, 0.01) - 30.0) < 1e-6
    assert retrace_pips(-100.0, 0.0, 1.0, 500.0, 0.0001) is None
    hc = {"long": {"hour_epoch": [10, 20, 30], "floating_close": [-1.0, -50.0, -60.0], "margin_close": [1, 2, 3]},
          "short": {"hour_epoch": [10, 20, 30], "floating_close": [-5.0, -10.0, -900.0], "margin_close": [4, 5, 6]}}
    assert side_at(hc, 25) == ("buy", -50.0, 2.0) and side_at(hc, 30) == ("sell", -900.0, 6.0)
    table = {"data": {"XXXYYY": {"reach": {"buy": 100.0, "sell": 80.0},
                                 "cells": {"buy|7": {"R": 150.0}, "sell|3": {"R": 40.0}}}}}
    assert d_value(table, "XXXYYY", "buy", 7) == 1.5 and d_value(table, "XXXYYY", "buy", 9) is None
    assert d_value(table, "ZZZ", "buy", 7) is None
    assert auc([0.2, 0.3], [0.9, 1.1]) == 1.0 and auc([1.0], [1.0]) == 0.5 and auc([], [1.0]) is None
    # a perfect sign on both halves is a signal; a sign flipped on the second half is not
    good = [{"alarm": i * day, "D": (0.3 if i % 4 == 0 else 1.5), "recovered": i % 4 == 0} for i in range(40)]
    assert judge(good)["signal"], judge(good)
    flip = [dict(p) for p in good]
    for p in flip[20:]:
        p["D"] = 1.5 if p["recovered"] else 0.3
    assert not judge(flip)["signal"], judge(flip)
    print("t485_salvage self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    import numpy as np
    from python_bridge import tick_cache
    from python_bridge.catalog import cardfile
    import t409_reach_mechanism as T409
    rows = json.load(io.open(RESCUE, encoding="utf-8"))
    table = json.load(io.open(REACH, encoding="utf-8"))
    bars, reaches = {}, {}

    def card_of(path):
        return cardfile.read_json(os.path.join(ROOT, path) if not os.path.isabs(path) else path)

    def price_at(sym, t):
        if sym not in bars:
            b = tick_cache.load_or_fetch_rates(sym, "H1", dt.datetime(2022, 6, 1), dt.datetime(2026, 7, 15),
                                               require_cache=True)
            bars[sym] = (np.asarray(b["time"], dtype="int64"), np.asarray(b["close"], dtype="float64"),
                         float(tick_cache.load_pip_size(sym)))
        tt, cc, pip = bars[sym]
        i = int(np.searchsorted(tt, t, side="right")) - 1
        return (float(cc[i]) if i >= 0 else None), pip

    def reach_of(sym, side):
        row = (table.get("data") or {}).get(sym)
        if row and side in (row.get("reach") or {}):
            return float(row["reach"][side])
        if sym not in reaches:
            reaches[sym] = T409.reach(sym)
        return reaches[sym].get(side)
    got = collect(rows, table, card_of, price_at, reach_of)
    res = judge(got["points"])
    dead = sum(1 for r in rows if not (r["arms"].get("ctl") or {}).get("alive", True)
               and (r["arms"].get("g70") or {}).get("fired_at"))
    depths = {}
    for p in got["points"] + got["unpriced"]:
        depths[p["depth"]] = depths.get(p["depth"], 0) + 1
    text = render(res, {"dead": dead, "unpriced": got["unpriced"], "depths": depths})
    io.open(OUT_TXT, "w", encoding="utf-8").write(text)
    io.open(OUT_JSON, "w", encoding="utf-8").write(json.dumps(dict(res, points=got["points"],
                                                                 unpriced=got["unpriced"]),
                                                            ensure_ascii=False, indent=1, default=str))
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
