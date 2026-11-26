# -*- coding: utf-8 -*-
"""T-329: свод девяти клеток турнира критериев в ОДИН вердикт.

ЗАЧЕМ. Турнир печатает клетку за клеткой - книга x доля депозита, девять отчётов.
Читать их глазами уже пробовали: 16.09 так родился вывод "правила не лучше жребия",
который оказался артефактом одноразмерного контроля. Свод обязан быть прибором, а не
чтением: он сам считает, в каких клетках правила вообще РАЗЛИЧАЮТСЯ, и судит только там.

ЧТО СЧИТАЕТСЯ:
  1. РАЗЛИЧАЮЩАЯ КЛЕТКА - та, где разброс выведенных денег между правилами больше 1%
     от лучшего. В остальных клетках депозит либо вмещает всё, либо режет всех
     одинаково, и такая клетка не голосует НИ ЗА КОГО;
  2. ПАРНЫЙ СЧЁТ против опорного правила (по умолчанию income - самое простое из
     возможных: бери по доходу, пока влезает). Выиграл / проиграл / вничью по клеткам,
     и это и есть вердикт - медианы справочны;
  3. ЖРЕБИЙ: в скольких клетках правило проиграло МЕДИАНЕ случайных составов своего
     размера, и сколько случайных составов било его в среднем;
  4. СМЕРТЬ: состав, выигравший деньгами и умерший, проиграл. Смерти считаются
     отдельным столбцом и снимают правило с зачёта.

    python -X utf8 scripts/t329_digest.py --prefix T329f
    python -X utf8 scripts/t329_digest.py --self-test
"""
import argparse
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

#: ниже этого разброса клетка считается неразличающей (доля от лучшего результата)
SPREAD_EPS = 0.01


def cells(prefix: str, root: str = ROOT) -> list:
    """Клетки турнира с диска: [{profile, share, rows, control_per_rule, ...}]."""
    out = []
    for p in sorted(glob.glob(os.path.join(root, "docs", "reports",
                                           "%s_criteria_*_s*.json" % prefix))):
        try:
            d = json.load(io.open(p, encoding="utf-8"))
        except Exception:                                      # noqa: BLE001
            continue
        if not d.get("rows"):
            continue
        d["path"] = os.path.basename(p)
        out.append(d)
    return out


def distinguishes(cell: dict) -> bool:
    """Клетка голосует, только если правила дали РАЗНЫЕ деньги.

    Полный состав ('all') из счёта исключён намеренно: он контроль, а не правило, и
    его ноль в девяти клетках из девяти перекосил бы разброс в каждой клетке.
    """
    v = [r["cash_per_year"] for r in cell["rows"] if r["rule"] != "all"]
    if not v:
        return False
    hi = max(v)
    return hi > 0 and (hi - min(v)) > SPREAD_EPS * hi


def tally(cs: list, ref: str = "income") -> dict:
    """Парный счёт по клеткам: каждое правило против опорного, плюс жребий и смерти."""
    names = []
    for c in cs:
        for r in c["rows"]:
            if r["rule"] not in names:
                names.append(r["rule"])
    out = {}
    for n in names:
        out[n] = {"rule": n, "cells": 0, "won": 0, "lost": 0, "tied": 0,
                  "dead": 0, "under_lot": 0, "lot_cells": 0, "beaten": 0,
                  "draws": 0, "cash": [], "trades": [], "legs": []}
    for c in cs:
        if not distinguishes(c):
            continue
        by = {r["rule"]: r for r in c["rows"]}
        base = by.get(ref)
        for n, r in by.items():
            t = out[n]
            t["cells"] += 1
            t["cash"].append(r["cash_per_year"])
            t["trades"].append(r.get("trades") or 0)
            t["legs"].append(len(r.get("legs") or []))
            if not r.get("alive"):
                t["dead"] += 1
            if base is not None and n != ref:
                d = r["cash_per_year"] - base["cash_per_year"]
                lim = SPREAD_EPS * max(1.0, abs(base["cash_per_year"]))
                t["won" if d > lim else ("lost" if d < -lim else "tied")] += 1
            ctl = (c.get("control_per_rule") or {}).get(n)
            if ctl:
                t["lot_cells"] += 1
                t["beaten"] += int(ctl.get("better") or 0)
                t["draws"] += int(ctl.get("draws") or 0)
                if r["cash_per_year"] < ctl.get("median", 0):
                    t["under_lot"] += 1
    return out


def _med(v: list) -> float:
    return sorted(v)[len(v) // 2] if v else 0.0


def render(cs: list, t: dict, ref: str = "income") -> str:
    """table:ok - счёт ПАРНЫЙ по клеткам (выиграл/проиграл/вничью против опорного),
    столбец сделок на месте, а деньги не сводятся в одну медиану без парного счёта."""
    good = [c for c in cs if distinguishes(c)]
    L = ["T-329: СВОД ТУРНИРА КРИТЕРИЕВ - девять клеток в один вердикт",
         "клеток всего %d, РАЗЛИЧАЮЩИХ %d: в остальных депозит режет всех одинаково"
         % (len(cs), len(good)),
         "опорное правило (с ним идёт парный счёт): %s" % ref,
         ""]
    if good:
        L.append("различающие клетки: " + ", ".join(
            "%s/%.0f%%" % (c["profile"], 100 * c["budget_share"]) for c in good))
    L += ["",
          "%-11s %6s %5s %5s %5s %6s %7s %8s %8s %7s" % (
              "правило", "клеток", "выиг", "проиг", "ничья", "умерло",
              "ниже жр", "жребий", "медиана", "сделок"),
          "-" * 88]
    for n in sorted(t, key=lambda k: (-(t[k]["won"] - t[k]["lost"]), t[k]["dead"])):
        r = t[n]
        if not r["cells"]:
            continue
        share = ("%d из %d" % (r["beaten"], r["draws"])) if r["draws"] else "-"
        L.append("%-11s %6d %5d %5d %5d %6d %7s %8s %8.0f %7.0f" % (
            n, r["cells"], r["won"], r["lost"], r["tied"], r["dead"],
            "%d из %d" % (r["under_lot"], r["lot_cells"]) if r["lot_cells"] else "-",
            share, _med(r["cash"]), _med(r["trades"])))
    L += ["-" * 88, "",
          "СТОЛБЦЫ: 'выиг/проиг/ничья' - парный счёт против опорного правила по клеткам;",
          "'умерло' - в скольких клетках состав правила не дожил (стоп-аут);",
          "'ниже жр' - в скольких клетках правило хуже МЕДИАНЫ жребия своего размера;",
          "'жребий' - сколько случайных составов било правило, всего по всем клеткам."]
    live = [n for n in t if t[n]["cells"] and not t[n]["dead"] and not t[n]["under_lot"]
            and n != "all"]
    L += ["",
          "НИ РАЗУ НЕ УМЕРЛИ И НИ РАЗУ НЕ ХУЖЕ МЕДИАНЫ ЖРЕБИЯ: %s"
          % (", ".join(sorted(live)) or "никто")]
    allr = t.get("all")
    if allr and allr["cells"]:
        L.append("ПОЛНЫЙ СОСТАВ ('взять всё'): умер в %d клетках из %d"
                 % (allr["dead"], allr["cells"]))
    return chr(10).join(L) + chr(10)


def self_test() -> int:
    # НЕРАЗЛИЧАЮЩАЯ КЛЕТКА НЕ ГОЛОСУЕТ: одинаковые деньги у всех правил
    flat = {"profile": "x", "budget_share": 0.5,
            "rows": [{"rule": "a", "cash_per_year": 100.0, "alive": True, "trades": 5,
                      "legs": ["A"]},
                     {"rule": "income", "cash_per_year": 100.0, "alive": True,
                      "trades": 5, "legs": ["A"]},
                     {"rule": "all", "cash_per_year": 0.0, "alive": False, "trades": 9,
                      "legs": ["A", "B"]}]}
    assert not distinguishes(flat)
    sharp = {"profile": "y", "budget_share": 0.3,
             "rows": [{"rule": "a", "cash_per_year": 200.0, "alive": True, "trades": 7,
                       "legs": ["A"]},
                      {"rule": "income", "cash_per_year": 100.0, "alive": True,
                       "trades": 5, "legs": ["B"]},
                      {"rule": "all", "cash_per_year": 0.0, "alive": False, "trades": 9,
                       "legs": ["A", "B"]}],
             "control_per_rule": {"a": {"median": 150.0, "better": 3, "draws": 20},
                                  "income": {"median": 120.0, "better": 14, "draws": 20}}}
    assert distinguishes(sharp)
    t = tally([flat, sharp])
    assert t["a"]["cells"] == 1 and t["a"]["won"] == 1 and t["a"]["lost"] == 0, t["a"]
    # ОПОРНОЕ ПРАВИЛО НИЖЕ МЕДИАНЫ ЖРЕБИЯ - это обязано быть видно
    assert t["income"]["under_lot"] == 1, t["income"]
    assert t["a"]["under_lot"] == 0, t["a"]
    assert t["all"]["dead"] == 1, t["all"]
    txt = render([flat, sharp], t)
    assert "РАЗЛИЧАЮЩИХ 1" in txt, txt
    assert "умер в 1 клетках из 1" in txt, txt
    assert "сделок" in txt
    # ЖИВЫМ СЧИТАЕТСЯ ТОЛЬКО ТОТ, КТО НЕ УМЕР И НЕ ХУЖЕ ЖРЕБИЯ
    assert "НИ РАЗУ НЕ ХУЖЕ МЕДИАНЫ ЖРЕБИЯ: a" in txt, txt
    print("самопроверка t329_digest: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--prefix", default="T329f")
    ap.add_argument("--ref", default="income")
    ap.add_argument("--out", default="")
    ap.add_argument("--root", default=ROOT,
                    help="корень, под которым лежат docs/reports/<prefix>_criteria_*.json "
                         "(T-457: старый прогон кладётся вне docs/reports)")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    cs = cells(a.prefix, root=a.root)
    if not cs:
        print("клеток с префиксом %s нет" % a.prefix)
        return 1
    t = tally(cs, a.ref)
    txt = render(cs, t, a.ref)
    print(txt, end="")
    out = a.out or os.path.join(ROOT, "docs", "reports", "%s_digest.txt" % a.prefix)
    io.open(out, "w", encoding="utf-8", newline=chr(10)).write(txt)
    io.open(os.path.splitext(out)[0] + ".json", "w", encoding="utf-8",
            newline=chr(10)).write(json.dumps(
                {"prefix": a.prefix, "ref": a.ref, "cells": len(cs),
                 "distinguishing": [c["path"] for c in cs if distinguishes(c)],
                 "tally": t}, ensure_ascii=False, indent=1))
    print("свод:", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
