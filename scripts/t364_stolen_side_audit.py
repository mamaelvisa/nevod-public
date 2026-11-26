# -*- coding: utf-8 -*-
"""T-364 AUDIT: hostile recheck of scripts/t364_stolen_side.py.

WHY A SEPARATE INSTRUMENT AND NOT A PATCH. The audited instrument reproduces
every money number it prints - I re-derived them from the cards with my own
reader and got -212433.52 / +35385.08 / -247818.60 / -849377.95 to the cent.
What it does NOT do is ask four questions whose answers change what the numbers
MEAN, and each of them is cheap enough that leaving it out is a choice:

  1. WHICH CONDITION OF THE CLASS IS LOAD-BEARING. "UKRADENA" is announced as a
     STRUCTURAL sign ("hang >= 720 h"). Drop that condition entirely and the
     class is still 166 of 500; drop "the longest basket loses money" and it is
     still 166. What actually selects the class is "one side in the red, the
     other in the black" - a MONEY sign computed on the judged window. The
     census is flat at 166 for every threshold from 24 h to 720 h.

  2. WHAT THE FIVE LEGS SAY SEPARATELY. The headline sums 166 cards across five
     symbols. Per leg the freeing of the victim is +101878 on AUDCAD and
     NEGATIVE on the other four (-10612 / -8981 / -24735 / -22165). The paired
     verdict the constitution demands - won/lost - is 1 leg of 5, and 62 cards
     of 166. The report gives the sum only.

  3. IS THE COMPARATOR UNDER THE SAME RULE AS THE ARMS. The rule is declared
     management, applied to everybody - but the champion is judged UNREPAIRED
     while the candidates are judged repaired (and a repaired floor is lighter
     by construction: removing hours can only raise a minimum). Apply the rule
     to the champion too and the count after the fix is 19, not 12.

  4. THE PASSPORT GATE. Two of the six HARD criteria of profile lab-4y need
     nothing but the card: no_dead_side (no basket older than 180 days, nothing
     open older than 180 days at the cut) and both_legs. They are read off
     scripts/champion_judge.py and re-implemented here. 165 of the 166 class
     cards fail; all 28 configs that "beat the champion before the fix" fail,
     their longest baskets running 255..998 days against a 180-day ceiling.

Nothing here runs the engine or the farm: cards and arithmetic only.

    python -X utf8 scripts/t364_stolen_side_audit.py --self-test
    python -X utf8 scripts/t364_stolen_side_audit.py --limit 5
    python -X utf8 scripts/t364_stolen_side_audit.py
"""
from __future__ import annotations

import argparse
import glob
import gzip
import io
import json
import os
import sys
from collections import defaultdict
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

LEGS = (("AUDCAD", "T215_PASSPORT_AUDCAD", "90ca23f6"),
        ("EURCHF", "T215_PASSPORT_EURCHF", "53e6ae2f"),
        ("EURGBP", "T215_PASSPORT_EURGBP_s7", "91c989d4"),
        ("GBPCHF", "T215_PASSPORT_GBPCHF", "ac949a15"),
        ("NZDUSD", "T215_PASSPORT_NZDUSD", "b9557d17"))

HANG_H = 720.0
#: scripts/champion_judge.py POLICY["lab-4y"]["MAX_BASKET_DAYS"]
MAX_BASKET_DAYS = 180


# --------------------------------------------------------------- reading ----

def read_card(path: str) -> dict:
    op = gzip.open if path.endswith(".gz") else io.open
    with op(path, "rt", encoding="utf-8") as fh:
        return json.load(fh)


def card_facts(doc: dict) -> dict:
    """Money by side, longest basket, floor. net_profit_liquidation, never net_profit."""
    tr = (doc.get("test_runs") or [{}])[0]
    cyc = tr.get("cycles") or []
    hc = tr.get("hourly_curves") or {}
    f = {"run_id": str(doc.get("run_id") or "")[:8],
         "income": float(tr.get("net_profit_liquidation") or 0.0),
         "income_closed": float(tr.get("net_profit") or 0.0),
         "trades": int(tr.get("trades") or 0),
         "period": tuple(tr.get("period") or ()),
         "cycles": cyc, "sides": {}}
    for name, want, key in (("buy", 1, "long"), ("sell", -1, "short")):
        rows = [(float(c.get("lifetime_hours") or 0.0), float(c.get("profit") or 0.0))
                for c in cyc if int(c.get("direction") or 0) == want]
        fmin = [x for x in ((hc.get(key) or {}).get("floating_min") or []) if x is not None]
        d = {"n": len(rows), "profit": sum(r[1] for r in rows),
             "maxh": max((r[0] for r in rows), default=0.0),
             "floor": min(fmin) if fmin else 0.0}
        d["long_profit"] = max(rows, key=lambda r: r[0])[1] if rows else 0.0
        f["sides"][name] = d
    f["floor"] = abs(f["sides"]["buy"]["floor"] + f["sides"]["sell"]["floor"])
    f["ipf"] = f["income"] / f["floor"] if f["floor"] else None
    return f


# ----------------------------------------------------------------- class ----

def class_of(f: dict, hang_h: float = HANG_H, use_hang: bool = True,
             use_longneg: bool = True, use_vneg: bool = True,
             use_earner: bool = True) -> str:
    """The audited definition, with each condition switchable - that is the point.

    Turning a condition off and watching the class size NOT move is how an inert
    condition is caught. Here two of the four are inert on this corpus.
    """
    b, s = f["sides"]["buy"], f["sides"]["sell"]
    if b["n"] == 0 or s["n"] == 0:
        return "ОДНОСТОР"
    for V, E in ((b, s), (s, b)):
        ok = (V["maxh"] >= hang_h) if use_hang else True
        if use_longneg:
            ok = ok and V["long_profit"] < 0
        if use_vneg:
            ok = ok and V["profit"] < 0
        if use_earner:
            ok = ok and E["profit"] > 0
        if ok:
            return "УКРАДЕНА"
    if max(b["maxh"], s["maxh"]) >= hang_h:
        return "ВИСЯК+"
    return "ЧИСТО"


def victim_of(f: dict):
    b, s = f["sides"]["buy"], f["sides"]["sell"]
    if b["n"] == 0 or s["n"] == 0:
        return None
    for V, E, vn in ((b, s, "buy"), (s, b, "sell")):
        if V["maxh"] >= HANG_H and V["long_profit"] < 0 and V["profit"] < 0 and E["profit"] > 0:
            return vn
    return None


# ------------------------------------------------------------ passport ----

def crit_no_dead_side(cycles: list, w1: str, max_days: int = MAX_BASKET_DAYS) -> tuple:
    """scripts/champion_judge.py crit_no_dead_side, re-implemented.

    A basket older than max_days IS the dead side the passport refuses, and an
    UNCLOSED basket is aged to the end of the window.
    """
    longest = max((float(c.get("lifetime_hours") or 0) / 24.0 for c in cycles), default=0.0)
    ages = []
    if w1:
        for c in cycles:
            if not (c.get("closed") and c.get("close_time")) and c.get("open_time"):
                ages.append((datetime.strptime(w1, "%Y-%m-%d")
                             - datetime.strptime(str(c["open_time"])[:10], "%Y-%m-%d")).days)
    term = max(ages) if ages else 0
    return (longest <= max_days and term <= max_days), longest, term


def crit_both_legs(cycles: list) -> bool:
    """scripts/champion_judge.py crit_both_legs: each side trades in every year."""
    years = defaultdict(lambda: {1: 0, -1: 0})
    for c in cycles:
        y = str(c.get("open_time") or "")[:4]
        if y and c.get("direction") in (1, -1):
            years[y][c["direction"]] += 1
    dead = [(y, s) for y, d in years.items() for s in (1, -1) if d[s] == 0]
    return bool(years) and not dead


def gate_ok(f: dict) -> bool:
    w1 = str(f["period"][1])[:10] if len(f["period"]) > 1 else ""
    return crit_no_dead_side(f["cycles"], w1)[0] and crit_both_legs(f["cycles"])


# ------------------------------------------------------------- collect ----

def collect(limit: int = 0, root: str = ROOT) -> dict:
    out = {}
    for sym, cat, champ in LEGS:
        paths = sorted(glob.glob(os.path.join(root, "run_catalog", cat, "*.json.gz")))
        paths = [p for p in paths if not os.path.basename(p).startswith("_")]
        if limit:
            head = [p for p in paths if champ in os.path.basename(p)]
            paths = head + [p for p in paths if p not in head][:limit]
        fs = []
        for p in paths:
            try:
                f = card_facts(read_card(p))
            except (OSError, ValueError, KeyError):
                continue
            w1 = str(f["period"][1])[:10] if len(f["period"]) > 1 else ""
            ok, longest, _term = crit_no_dead_side(f["cycles"], w1)
            f["gate"] = ok and crit_both_legs(f["cycles"])
            f["longest_d"] = longest
            f["cycles"] = []                      # the heavy part is done with
            f["class"] = class_of(f)
            f["victim"] = victim_of(f)
            f["champion"] = (f["run_id"] == champ)
            fs.append(f)
        out[sym] = fs
        print("  %s: %d карточек" % (sym, len(fs)), file=sys.stderr, flush=True)
    return out


def render(data: dict) -> str:
    L = ["T-364 AUDIT: враждебная перепроверка t364_stolen_side", ""]
    allf = [f for fs in data.values() for f in fs]

    def n_of(**kw):
        return sum(1 for f in allf if class_of(f, **kw) == "УКРАДЕНА")

    L += ["1. КАКОЕ УСЛОВИЕ КЛАССА РАБОТАЕТ (класс объявлен структурным)",
          "   все четыре условия                       : %d" % n_of(),
          "   без условия 'висяк >= 720 ч'             : %d" % n_of(use_hang=False),
          "   без условия 'долгая корзина убыточна'    : %d" % n_of(use_longneg=False),
          "   без условия 'другая сторона в плюсе'     : %d" % n_of(use_earner=False),
          "   без условия 'сторона в минусе'           : %d" % n_of(use_vneg=False),
          "   порог висяка 24 ч / 720 ч / 4320 ч       : %d / %d / %d"
          % (n_of(hang_h=24.0), n_of(hang_h=720.0), n_of(hang_h=4320.0)), ""]
    L += ["2. ВОРОТА ПАСПОРТА (lab-4y: no_dead_side 180 дн + both_legs), по карточке",
          "   нога       пул     класс   чемпион: самая долгая корзина"]
    for sym, cat, champ in LEGS:
        fs = data.get(sym) or []
        cl = [f for f in fs if f["class"] == "УКРАДЕНА"]
        ch = [f for f in fs if f["champion"]]
        L.append("   %-7s %3d/%-4d %3d/%-4d %s"
                 % (sym, sum(1 for f in fs if f["gate"]), len(fs),
                    sum(1 for f in cl if f["gate"]), len(cl),
                    ("%.0f дн, ворота %s" % (ch[0]["longest_d"], "ДА" if ch[0]["gate"] else "НЕТ"))
                    if ch else "чемпион не найден"))
    cl = [f for f in allf if f["class"] == "УКРАДЕНА"]
    nc = [f for f in allf if f["class"] != "УКРАДЕНА"]
    L += ["   ИТОГО: класс %d из %d проходят ворота, остальной корпус %d из %d"
          % (sum(1 for f in cl if f["gate"]), len(cl),
             sum(1 for f in nc if f["gate"]), len(nc)), ""]
    L += ["3. КТО БЬЁТ ЧЕМПИОНА ПО ДОХОД/ПОЛ ДО ПОЧИНКИ - С ВОРОТАМИ И БЕЗ",
          "   нога     класс бьёт  из них в воротах  весь пул бьёт  соперников в воротах"]
    for sym, cat, champ in LEGS:
        fs = data.get(sym) or []
        ch = [f for f in fs if f["champion"]]
        if not ch or ch[0]["ipf"] is None:
            continue
        cip = ch[0]["ipf"]
        cls = [f for f in fs if f["class"] == "УКРАДЕНА" and f["ipf"] is not None]
        beat = [f for f in cls if f["ipf"] > cip]
        adm = [f for f in fs if f["gate"] and not f["champion"]]
        L.append("   %-7s %10d %17d %14d %21d"
                 % (sym, len(beat), sum(1 for f in beat if f["gate"]),
                    sum(1 for f in fs if f["ipf"] is not None and f["ipf"] > cip), len(adm)))
    L.append("")
    return "\n".join(L)


# ----------------------------------------------------------- self-test ----

def self_test() -> int:
    bad = []
    # 1. ВОРОТА: 200-дневная корзина обязана валить карточку, 170-дневная - нет.
    #    Подсунутая поломка: старить только ЗАКРЫТЫЕ корзины - тогда висящая на
    #    срезе пять лет проходит ворота.
    cyc_ok = [{"direction": 1, "open_time": "2022-06-01", "close_time": "2022-11-01",
               "closed": True, "lifetime_hours": 170 * 24.0},
              {"direction": -1, "open_time": "2022-07-01", "close_time": "2022-08-01",
               "closed": True, "lifetime_hours": 24.0}]
    if not crit_no_dead_side(cyc_ok, "2026-07-15")[0]:
        bad.append("ворота отказали корзине короче 180 дней")
    cyc_long = list(cyc_ok) + [{"direction": 1, "open_time": "2023-01-01",
                                "close_time": "2023-09-01", "closed": True,
                                "lifetime_hours": 200 * 24.0}]
    if crit_no_dead_side(cyc_long, "2026-07-15")[0]:
        bad.append("ворота пропустили корзину 200 дней")
    cyc_open = list(cyc_ok) + [{"direction": -1, "open_time": "2025-12-19",
                                "close_time": None, "closed": False,
                                "lifetime_hours": 5000.0}]
    ok, _longest, term = crit_no_dead_side(cyc_open, "2026-07-15")
    if ok or term < 180:
        bad.append("ворота не состарили НЕзакрытую корзину до конца окна: %d дн" % term)
    # 2. both_legs: год без одной стороны обязан валить.
    if crit_both_legs([{"direction": 1, "open_time": "2022-01-01"}]):
        bad.append("both_legs пропустил год с одной стороной")
    if not crit_both_legs([{"direction": 1, "open_time": "2022-01-01"},
                           {"direction": -1, "open_time": "2022-02-01"}]):
        bad.append("both_legs отказал году с обеими сторонами")

    # 3. ИНЕРТНОЕ УСЛОВИЕ КЛАССА. Это и есть поломка, которую самопроверка
    #    самого прибора НЕ ловит: убери условие "другая сторона в плюсе" - и
    #    класс обязан ВЫРАСТИ. Если он не вырос, переключатель мёртв и весь
    #    раздел 1 отчёта был бы враньём.
    def mk(bp, bh, blp, sp, sh, slp):
        def side(p, h, lp):
            return {"n": 3, "profit": p, "maxh": h, "long_profit": lp, "floor": -10.0}
        return {"sides": {"buy": side(bp, bh, blp), "sell": side(sp, sh, slp)}}
    both_red = mk(-100.0, 10.0, -1.0, -80.0, 2000.0, -70.0)
    if class_of(both_red) == "УКРАДЕНА":
        bad.append("обе стороны в минусе объявлены украденной стороной")
    if class_of(both_red, use_earner=False) != "УКРАДЕНА":
        bad.append("переключатель условия 'другая сторона в плюсе' не работает")
    stolen = mk(+100.0, 10.0, +1.0, -80.0, 2000.0, -70.0)
    if class_of(stolen) != "УКРАДЕНА" or victim_of(stolen) != "sell":
        bad.append("украденная сторона не узнана")
    if class_of(stolen, hang_h=4320.0) == "УКРАДЕНА":
        bad.append("порог висяка не действует: 2000 ч прошли порог 4320 ч")

    # 4. ДЕНЬГИ. Берётся net_profit_liquidation. Подсунутая поломка - net_profit:
    #    на карточке с незакрытым висяком эти числа расходятся на его стоимость.
    doc = {"run_id": "deadbeef", "test_runs": [{
        "net_profit_liquidation": -187.34, "net_profit": 7174.69, "trades": 3,
        "period": ["2022-06-01", "2026-07-15"],
        "hourly_curves": {"long": {"floating_min": [-1.0]},
                          "short": {"floating_min": [-2.0]}},
        "cycles": [{"direction": 1, "open_time": "2022-06-01T00:00:00",
                    "close_time": "2022-06-02T00:00:00", "closed": True,
                    "lifetime_hours": 24.0, "profit": 7174.69},
                   {"direction": -1, "open_time": "2025-12-19T00:00:00",
                    "close_time": None, "closed": False,
                    "lifetime_hours": 5000.0, "profit": -7362.03}]}]}
    ff = card_facts(doc)
    if abs(ff["income"] - (-187.34)) > 1e-9:
        bad.append("доход взят не из net_profit_liquidation: %s" % ff["income"])
    if abs(ff["sides"]["buy"]["profit"] + ff["sides"]["sell"]["profit"] - ff["income"]) > 1e-6:
        bad.append("разложение по сторонам не сходится с ликвидационным доходом")
    if abs(ff["floor"] - 3.0) > 1e-9:
        bad.append("пол посчитан неверно: %s вместо 3.0" % ff["floor"])
    if gate_ok(ff) is not False:
        bad.append("карточка с пятитысячечасовым висяком прошла ворота")

    if bad:
        print("САМОПРОВЕРКА t364_stolen_side_audit: ПРОВАЛ")
        for b in bad:
            print("  *", b)
        return 1
    print("САМОПРОВЕРКА t364_stolen_side_audit: OK (ворота no_dead_side старят "
          "НЕзакрытую корзину, both_legs, переключатели условий класса ловят "
          "инертное условие, доход из net_profit_liquidation, пол, разложение)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports",
                                                  "T364_stolen_side_audit.txt"))
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    data = collect(limit=a.limit)
    txt = render(data)
    io.open(a.out, "w", encoding="utf-8").write(txt + "\n")
    print(txt)
    print("\nотчёт: %s" % a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
