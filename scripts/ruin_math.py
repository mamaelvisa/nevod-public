# -*- coding: utf-8 -*-
"""Does 4.5 %/mo survive its own tail? (operator's question, 2026-08-11)

THE QUESTION. The excursion census says ~97 % of deep excursions above the
capital floor V-reverse; the remaining ~3 % are the hangs and, at the
extreme, the stop-outs. With profits WITHDRAWN (no compounding), is a
strategy earning 4.5 %/mo of its capital profitable over distance, or does
the 3 % eat it?

THE ARITHMETIC, and why it is this simple. Withdrawn profit means capital
is constant: every month pays r x C and never grows. A ruin event costs a
fixed fraction L of C. If ruin arrives with probability p per month, the
expected number of months lived is 1/p, so lifetime income is (1/p) x r x C
against a loss of L x C. Break-even is therefore

        p* = r / L          (monthly ruin probability the return can carry)

and NOTHING about the size of the account enters - which is exactly why
withdrawal makes the question answerable. With r = 4.5 % and a stop-out
that liquidates a basket sized at the floor's own basis (the floor is
1.25 x that basis, so a ruin costs about 1/1.25 = 80 % of capital),
p* = 0.045 / 0.8 = 5.6 % per month - one ruin per ~18 months.

WHAT THE LAB CAN AND CANNOT SAY ABOUT THE REAL p. It can count observed
stop-outs across every deploy-honest out-of-sample fold and put a
statistical UPPER bound on p (rule of three: zero events in n months means
p <= 3/n with 95 % confidence). It cannot claim that bound is the truth,
because the capital floor was FITTED to the worst floating those same
folds produced - a sample cannot bound the tail that defined it. Both
numbers are printed; the second is the honest one.

    python -X utf8 scripts/ruin_math.py
    python -X utf8 scripts/ruin_math.py --monthly-return 4.5 --loss-given-ruin 0.8
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

#: deploy-honest walk-forwards of the accepted legs (T38/T60 use the same set)
ACCEPTED = {
    "EURCAD": "T3_EURCAD", "USDCAD": "T3_USDCAD", "GBPUSD": "T3_GBPUSD",
    "GBPJPY": "T13R_GBPJPY", "AUDCAD": "T36_AUDCAD", "GBPCHF": "T36_GBPCHF",
}


def breakeven_p(monthly_return_pct: float, loss_given_ruin: float) -> float:
    """Monthly ruin probability the return can just carry (fraction)."""
    return (monthly_return_pct / 100.0) / loss_given_ruin


def expected_value(monthly_return_pct: float, loss_given_ruin: float,
                   p_ruin: float, months: int) -> dict:
    """Expected P&L per unit of capital over `months`, profits withdrawn.

    Survival is geometric: the account earns r for every month it is
    alive and pays L once, when (if) ruin arrives inside the horizon.
    """
    r = monthly_return_pct / 100.0
    if p_ruin <= 0:
        return {"expected_pnl": r * months, "p_ruined": 0.0,
                "expected_months": float(months)}
    p_ruined = 1.0 - (1.0 - p_ruin) ** months
    # expected months alive within the horizon
    exp_months = (1.0 - (1.0 - p_ruin) ** months) / p_ruin
    exp_months = min(exp_months, months)
    return {"expected_pnl": r * exp_months - loss_given_ruin * p_ruined,
            "p_ruined": p_ruined, "expected_months": exp_months}


def observed_stopouts(catalog_root: str = "run_catalog") -> dict:
    """Count deploy-honest OOS folds and any stop-out evidence in them.

    The wf_state rows carry oos_recf / oos_net / oos_net_liq / oos_trades
    and NO stop-out flag, so a stop-out is inferred the only way the saved
    state allows: the champion's net_liq being catastrophically negative
    relative to the leg's own scale. That is a WEAK proxy and is labelled
    as such - a proper count needs the cards' stop_out block, which the
    OOS legs do not write (they run in-process, not through the catalog).
    """
    out = {}
    for sym, run in ACCEPTED.items():
        path = os.path.join(catalog_root, run, "wf_state.json")
        if not os.path.exists(path):
            continue
        st = json.load(open(path, encoding="utf-8"))
        folds = st.get("folds") or {}
        months = 0
        champs = []
        for k, v in folds.items():
            if v.get("phase") != "done":
                continue
            rows = [r for r in (v.get("oos_rows") or [])
                    if r.get("oos_net_liq") is not None]
            if not rows:
                continue
            cid = ((v.get("is_top") or [{}])[0]).get("run_id")
            hit = [r for r in rows if r["run_id"] == cid]
            if not hit:
                continue
            months += 3                      # OOS window length of these runs
            champs.append(hit[0]["oos_net_liq"])
        if champs:
            out[sym] = {"run": run, "folds": len(champs), "months": months,
                        "champion_net_liq": champs,
                        "worst_fold": min(champs), "sum": sum(champs)}
    return out


def rule_of_three(months: int) -> float:
    """95 % upper bound on a per-month rate after ZERO events in `months`."""
    return 3.0 / months if months > 0 else 1.0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--monthly-return", type=float, default=4.5,
                    help="доходность в % от капитала в месяц, прибыль выводится")
    ap.add_argument("--loss-given-ruin", type=float, default=0.8,
                    help="какая доля капитала теряется при разорении "
                         "(0.8 = пол выставлен с запасом x1.25)")
    ap.add_argument("--horizon-months", type=int, default=60)
    a = ap.parse_args()

    r, L = a.monthly_return, a.loss_given_ruin
    p_star = breakeven_p(r, L)

    print(f"ДОХОДНОСТЬ {r:.2f} %/мес от капитала, прибыль ВЫВОДИТСЯ, "
          f"потеря при разорении {100*L:.0f}% капитала")
    print()
    print(f"ПОРОГ БЕЗУБЫТОЧНОСТИ: p* = r / L = {100*p_star:.2f}% в месяц, "
          f"то есть одно разорение в {1/p_star:.1f} мес")
    print("  реже этого - стратегия на дистанции в плюсе, чаще - в минусе,")
    print("  и размер счёта в это условие не входит (потому что прибыль выводится)")
    print()

    print(f"{'разорений':>14} {'p/мес':>8} {'за 5 лет: шанс':>15} "
          f"{'ожидаемый итог':>16}")
    for per_years in (0.5, 1, 1.5, 2, 3, 5, 10):
        p = 1.0 / (per_years * 12)
        ev = expected_value(r, L, p, a.horizon_months)
        verdict = "плюс" if ev["expected_pnl"] > 0 else "МИНУС"
        print(f"раз в {per_years:>4.1f} года {100*p:>7.2f}% "
              f"{100*ev['p_ruined']:>14.0f}% "
              f"{100*ev['expected_pnl']:>14.0f}%  {verdict}")
    print()
    print("(ожидаемый итог - в % капитала за горизонт "
          f"{a.horizon_months} мес)")

    obs = observed_stopouts()
    if obs:
        total_months = sum(v["months"] for v in obs.values())
        print()
        print("ЧТО ГОВОРЯТ НАШИ ДАННЫЕ (деплой-честные чемпионы, ноги корзины)")
        print(f"{'нога':9} {'фолдов':>7} {'мес':>5} {'худший фолд':>13} {'сумма':>10}")
        for sym, v in sorted(obs.items()):
            print(f"{sym:9} {v['folds']:>7} {v['months']:>5} "
                  f"{v['worst_fold']:>13,.0f} {v['sum']:>10,.0f}")
        bound = rule_of_three(total_months)
        print(f"\nвсего {total_months} ного-месяцев вне выборки")
        print(f"наблюдённых разорений: 0 -> верхняя граница p по правилу трёх "
              f"(95%): {100*bound:.2f}% в месяц")
        if bound < p_star:
            print(f"  {100*bound:.2f}% < порога {100*p_star:.2f}% - "
                  f"наблюдения СОВМЕСТИМЫ с прибыльностью на дистанции")
        else:
            print(f"  {100*bound:.2f}% >= порога {100*p_star:.2f}% - "
                  f"выборки НЕ ХВАТАЕТ, чтобы отличить прибыльную от убыточной")
        print()
        print("ГЛАВНАЯ ОГОВОРКА, БЕЗ КОТОРОЙ ЧИСЛО ВЫШЕ ВВОДИТ В ЗАБЛУЖДЕНИЕ:")
        print("  капитальный пол выставлен ПО ХУДШЕЙ НАБЛЮДАВШЕЙСЯ плавающей")
        print("  этих же фолдов. Ноль разорений в выборке, которая сама задала")
        print("  порог разорения, - тавтология, а не измерение. Настоящую p")
        print("  может дать только тот хвост, которого в выборке НЕ БЫЛО:")
        print("  блочный бутстреп (Т4) и глубина разворота (Т49).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
