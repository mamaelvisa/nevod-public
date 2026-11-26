# -*- coding: utf-8 -*-
"""T-091: спросить у САМОГО советника, что у него выходит для уровня тейка.

ЗАЧЕМ. На золоте тестер ставит тейк корзины ровно на ОДИН ПУНКТ выше, чем
считает питон, и так на каждой одноордерной корзине штормового окна (79
пунктов от входа против 78). Всё, чем кормится формула, измерено и совпадает:
обе стороны идут по take_proffit = 74 пункта из строки расписания, вход у них
общий, комиссия брокера - 0.001% нотионала, книжимые в целых центах,
bit_multiplier при двух знаках равен 1, to_points не усекает. С этими числами
уровень садится на 4364.725 - РОВНО половину пункта, - и стороны падают по
разные её стороны.

ПОЧЕМУ НЕ ОБОЙТИСЬ АРИФМЕТИКОЙ. Проверено 17.08: четыре разных порядка
операций (через to_points, раздельным делением на лот и контракт, в
приведённой форме и со сложением пунктов первыми) дают в питоне ОДНО И ТО ЖЕ
значение 4364.724999999999. Значит расходится не порядок, а ВХОД - и какой
именно, из лога не видно. Отсюда пробник: он открывает позицию спорного
размера и печатает всё, чем советник в этот момент располагает, с полной
точностью.

Печатается заодно, что NormalizeDouble делает с ТОЧНОЙ серединой: питоновский
round() банковский, и если MQL округляет половину «от нуля», стороны обязаны
расходиться на пункт всякий раз, когда уровень попадает на x.xx5.

    python -X utf8 scripts/t091_tp_probe.py
    python -X utf8 scripts/t091_tp_probe.py --lot 0.02 --tp-pips 74 \
        --date-from 2026-01-05 --date-to 2026-01-07
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.optimize_supervisor_config import run_backtest_pass  # noqa: E402

# Спорная корзина штормового окна: вход 4363.94, тестер поставил тейк 4364.73,
# питон 4364.72. Числа стоят здесь, чтобы вывод сразу говорил, попал пробник
# в ту же арифметику или нет.
DISPUTED = {"open": 4363.94, "tester_tp": 4364.73, "python_tp": 4364.72,
            "time": "2026.01.05 01:11:30"}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--symbol", default="XAUUSD")
    ap.add_argument("--date-from", default="2026-01-05")
    ap.add_argument("--date-to", default="2026-01-07")
    ap.add_argument("--lot", type=float, default=0.02)
    ap.add_argument("--tp-pips", type=int, default=74)
    ap.add_argument("--timeout-sec", type=int, default=900)
    a = ap.parse_args()

    d1 = datetime.strptime(a.date_from, "%Y-%m-%d")
    d2 = datetime.strptime(a.date_to, "%Y-%m-%d")
    print(f"пробник тейка: {a.symbol} {a.date_from}..{a.date_to}, "
          f"лот {a.lot}, тейк {a.tp_pips} пунктов")
    result = run_backtest_pass(
        int(time.time()), "tp_probe", a.symbol, "H1", d1, d2,
        replay_file_name="", raw_tester_inputs="",
        deposit=10000.0, leverage=500, model=4, timeout_sec=a.timeout_sec,
        global_inputs={"Lot": a.lot, "TpPips": a.tp_pips},
    )

    if not result or "open_price" not in result:
        print("ПРОБНИК НЕ ОТДАЛ ЧИСЕЛ - вот что вернулось:")
        print(json.dumps(result, ensure_ascii=False, indent=1)[:1200])
        return 1

    def g(k, default=None):
        return result.get(k, default)

    print()
    print("=== ЧТО СОВЕТНИК ВИДИТ ===")
    for k in ("symbol", "time", "digits", "point", "tick_value", "tick_size",
              "contract", "lots", "open_price", "bid", "ask",
              "commission", "swap", "mt5_profit"):
        print(f"   {k:<14} {g(k)}")

    print()
    print("=== ЦЕПОЧКИ ===")
    print("   A - прибыль взята У MT5 (POSITION_PROFIT)")
    print("   B - прибыль посчитана как (bid-вход) x контракт x лот, как в питоне")
    print("   C - приведённая форма: вход + тейк - комиссия/(лот x контракт)")
    for chain in ("A", "B", "C"):
        raw = g(f"{chain}_tp_raw")
        norm = g(f"{chain}_tp_normalized")
        print(f"   {chain}: сырое {raw}   после NormalizeDouble {norm}")

    print()
    print("=== ЧТО NormalizeDouble ДЕЛАЕТ С ТОЧНОЙ СЕРЕДИНОЙ ===")
    for k in ("tie_4364_725", "tie_4364_735", "tie_0_125", "tie_0_135"):
        py = {"tie_4364_725": round(4364.725, 2), "tie_4364_735": round(4364.735, 2),
              "tie_0_125": round(0.125, 2), "tie_0_135": round(0.135, 2)}[k]
        mql = g(k)
        mark = "" if mql == py else "   <- РАСХОДЯТСЯ"
        print(f"   {k:<14} MQL {mql}   питон {py}{mark}")

    print()
    print("=== СВЕРКА СО СПОРНОЙ КОРЗИНОЙ ===")
    comm = g("commission")
    lots, contract = g("lots"), g("contract")
    if comm is not None and lots and contract:
        term_points = abs(float(comm)) / (float(lots) * float(contract)) / float(g("point"))
        print(f"   костовый член: {term_points:.3f} пункта "
              f"(нужно {(DISPUTED['tester_tp'] - DISPUTED['open']) / 0.01 - a.tp_pips:.0f}, "
              f"чтобы получить тестерские {DISPUTED['tester_tp']})")
    print(f"   у тестера на реальной корзине было {DISPUTED['tester_tp']}, "
          f"у питона {DISPUTED['python_tp']} (вход {DISPUTED['open']}, "
          f"{DISPUTED['time']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
