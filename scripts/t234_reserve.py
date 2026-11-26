# -*- coding: utf-8 -*-
"""T-234 p.1-2: reserve above the floor and ruin arithmetic for the real-money legs.
ZERO runs - everything comes from the plank JSON (scripts/t215_plank.py).

P.1 - three reserve rules per leg, and what each does to %/year of the plank:
  A. share of the floor:            reserve = 0.5 x floor (and 1.0 x floor)
  B. multiple of the worst quarter: reserve = 4 x |worst losing quarter| (0 if none lost)
  C. the cbm2 insurance, priced:    cbm2 removes hangs on carry (T-169: 7/8 fewer) but
     costs income - measured -39.6% AUDCAD, -48.6% EURUSD (robo, T-234 p.3), the same
     on Alfa (7/7 lost). Its price is income given up per year; the equivalent reserve
     is that money kept in the account instead.
P.2 - ruin arithmetic WITH withdrawal (memory nevod-ruin-arithmetic): p* = r / L, where
  r = monthly income as a share of capital, L = share of capital a stop-out costs
  ((floor + margin/2) / capital, ~0.8 at so50). A hang once per N quarters is a
  monthly ruin probability 1/(3N); the leg carries it when 1/(3N) < p*. Five-year
  expectation in capital units: 60 r - 60 L / (3N).

    python -X utf8 scripts/t234_reserve.py --profile realmoney
    python -X utf8 scripts/t234_reserve.py --profile robo
    python -X utf8 scripts/t234_reserve.py --self-test
"""
import argparse
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLANK = {"realmoney": os.path.join(ROOT, "docs", "reports", "T215_plank_realmoney.json"),
         "robo": os.path.join(ROOT, "docs", "reports", "T215_plank_robo.json")}
REPORT = os.path.join(ROOT, "docs", "reports", "T234_reserve_{profile}.txt")
CBM2_LOSS = {"AUDCAD": 0.396, "EURUSD": 0.486}      # measured shares of income lost (T-234 p.3)
CBM2_LOSS_DEFAULT = 0.44                              # median of the measured pair
HANG_N = (8, 16, 26)                                  # one hang per N quarters


def rules(leg: dict) -> dict:
    floor = float(leg["floor_curve"])
    margin = float(leg.get("margin_peak") or 0.0)
    cap = float(leg["capital_so50"])
    inc = float(leg["income_per_year"])
    wq = leg.get("worst_quarter") or [None, 0.0]
    worst_q_loss = max(0.0, -float(wq[1] or 0.0))
    share = CBM2_LOSS.get(leg["symbol"], CBM2_LOSS_DEFAULT)
    out = {"symbol": leg["symbol"], "floor": floor, "margin": margin, "capital": cap, "income_year": inc,
           "pct_year": 100.0 * inc / cap if cap else 0.0, "worst_quarter": wq, "cbm2_share": share, "arms": {}}
    arms = [("A 0.5xпол", 0.5 * floor, inc), ("A 1.0xпол", 1.0 * floor, inc),
            ("B 4xхуд.кв", 4.0 * worst_q_loss, inc),
            ("C cbm2", inc * share, inc * (1.0 - share))]
    for name, reserve, inc2 in arms:
        cap2 = cap + (reserve if not name.startswith("C") else 0.0)
        out["arms"][name] = {"reserve": reserve, "capital": cap2, "income_year": inc2,
                             "pct_year": 100.0 * inc2 / cap2 if cap2 else 0.0}
    return out


def ruin(leg: dict, capital: float = None, income_year: float = None) -> dict:
    floor = float(leg["floor_curve"])
    margin = float(leg.get("margin_peak") or 0.0)
    cap = float(capital if capital is not None else leg["capital_so50"])
    inc = float(income_year if income_year is not None else leg["income_per_year"])
    r = inc / 12.0 / cap if cap else 0.0
    L = min(1.0, (floor + margin / 2.0) / cap) if cap else 1.0
    p_star = r / L if L else 0.0
    per_n = {}
    for n in HANG_N:
        p = 1.0 / (3.0 * n)
        per_n[n] = {"p_month": p, "carried": p < p_star, "ev5_pct": 100.0 * (60.0 * r - 60.0 * L * p)}
    months = (1.0 / p_star) if p_star > 0 else float("inf")
    return {"r_month": r, "L": L, "p_star": p_star, "breakeven_months": months, "per_n": per_n}


def render(profile: str, legs: list) -> str:
    L = ["РЕЗЕРВ СВЕРХ ПОЛА И АРИФМЕТИКА РАЗОРЕНИЯ (T-234 п.1-2, профиль %s, прогонов ноль)" % profile,
         "капитал ноги = so50 планки; %/год = доход/год / капитал; правило C не добавляет капитал, а режет доход",
         ""]
    L.append("П.1 ТРИ ПРАВИЛА РЕЗЕРВА (резерв $ / капитал $ / %/год)")
    L.append("%-7s %8s %6s | %22s | %22s | %22s | %22s" % ("символ", "капитал", "%/год", "A 0.5xпол", "A 1.0xпол", "B 4xхуд.кв", "C cbm2 (цена)"))
    for leg in legs:
        R = rules(leg)
        cells = []
        for name in ("A 0.5xпол", "A 1.0xпол", "B 4xхуд.кв", "C cbm2"):
            a = R["arms"][name]
            cells.append("%6.0f %7.0f %6.1f" % (a["reserve"], a["capital"], a["pct_year"]))
        L.append("%-7s %8.0f %6.1f | %s" % (R["symbol"], R["capital"], R["pct_year"], " | ".join(cells)))
    L.append("")
    L.append("П.2 РАЗОРЕНИЕ С ОТВОДОМ ПРИБЫЛИ: p* = r/L (r = доход/мес / капитал, L = (пол + маржа/2) / капитал)")
    L.append("%-7s %7s %5s %7s %10s | %s" % ("символ", "r/мес", "L", "p*/мес", "разор./мес", "висяк раз в N кв: 8 / 16 / 26 -> несёт? EV 5 лет %"))
    for leg in legs:
        base = ruin(leg)
        cells = []
        for n in HANG_N:
            q = base["per_n"][n]
            cells.append("%s %+.0f%%" % ("да" if q["carried"] else "НЕТ", q["ev5_pct"]))
        L.append("%-7s %6.1f%% %5.2f %6.1f%% %10s | %s" % (
            leg["symbol"], 100 * base["r_month"], base["L"], 100 * base["p_star"],
            ("1 на %.0f" % base["breakeven_months"]) if base["breakeven_months"] != float("inf") else "-",
            "   ".join(cells)))
    L.append("")
    L.append("П.2 С РЕЗЕРВОМ A 0.5xпол (тот же висяк, капитал больше: L ниже, r ниже)")
    L.append("%-7s %7s %5s %7s | %s" % ("символ", "r/мес", "L", "p*/мес", "N = 8 / 16 / 26"))
    for leg in legs:
        R = rules(leg)["arms"]["A 0.5xпол"]
        b = ruin(leg, R["capital"], R["income_year"])
        cells = ["%s %+.0f%%" % ("да" if b["per_n"][n]["carried"] else "НЕТ", b["per_n"][n]["ev5_pct"]) for n in HANG_N]
        L.append("%-7s %6.1f%% %5.2f %6.1f%% | %s" % (leg["symbol"], 100 * b["r_month"], b["L"], 100 * b["p_star"], "   ".join(cells)))
    L.append("")
    L.append("ЧИТАТЬ ТАК: p* - частота разорения, которую доход ещё несёт; висяк раз в N кварталов =")
    L.append("1/(3N) в месяц: N=8 -> 4.2%, 16 -> 2.1%, 26 -> 1.3%. Нога с p* ниже 1.3% не несёт даже редкого")
    L.append("висяка; резерв двигает p* через L и r в разные стороны, и итог смотрят по строке.")
    return "\n".join(L) + "\n"


def load(profile: str) -> list:
    legs = json.load(io.open(PLANK[profile], encoding="utf-8"))
    return [l for l in legs if isinstance(l, dict) and l.get("capital_so50")]


def self_test() -> int:
    leg = {"symbol": "TEST", "floor_curve": 1000.0, "margin_peak": 500.0, "capital_so50": 1562.5,
           "income_per_year": 750.0, "worst_quarter": ["2024-Q1", -100.0]}
    R = rules(leg)
    assert abs(R["pct_year"] - 48.0) < 1e-6
    assert R["arms"]["A 0.5xпол"]["reserve"] == 500.0 and abs(R["arms"]["A 0.5xпол"]["capital"] - 2062.5) < 1e-6
    assert R["arms"]["B 4xхуд.кв"]["reserve"] == 400.0
    assert R["arms"]["C cbm2"]["capital"] == 1562.5 and abs(R["arms"]["C cbm2"]["income_year"] - 750.0 * 0.56) < 1e-6
    b = ruin(leg)
    assert abs(b["L"] - 0.8) < 1e-6 and abs(b["r_month"] - 0.04) < 1e-6 and abs(b["p_star"] - 0.05) < 1e-6
    assert b["per_n"][8]["carried"] and b["per_n"][26]["carried"]
    assert abs(b["per_n"][8]["ev5_pct"] - 100 * (2.4 - 60 * 0.8 / 24)) < 1e-6
    poor = ruin({"symbol": "P", "floor_curve": 1000.0, "margin_peak": 500.0, "capital_so50": 1562.5,
                 "income_per_year": 150.0})
    assert not poor["per_n"][26]["carried"]              # p* = 1.0% < 1.3%
    txt = render("test", [leg])
    assert "TEST" in txt and "p* = r/L" in txt
    print("самопроверка t234_reserve: OK (три правила резерва, p* = r/L, N = 8/16/26)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profile", default="realmoney", choices=sorted(PLANK))
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    legs = load(a.profile)
    txt = render(a.profile, legs)
    out = REPORT.format(profile=a.profile)
    io.open(out, "w", encoding="utf-8", newline="\n").write(txt)
    json.dump({l["symbol"]: {"rules": rules(l), "ruin": ruin(l)} for l in legs},
              io.open(out[:-4] + ".json", "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
    print(txt, end="")
    print("отчёт:", os.path.relpath(out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
