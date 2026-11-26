# -*- coding: utf-8 -*-
"""T-481: ПОЛ ДВИЖКА ПОСЛЕ ОБРЕЗАННОГО СТОП-АУТА - ОДИН И ТОТ ЖЕ ПРОГОН С ОБРЕЗКОЙ И БЕЗ.

ОТКУДА. Разбор кода для словаря метрик (T-321, 28.09) нашёл чтением: после обрезанного стоп-аута поток эквити
берёт баланс из обрезанных циклов, а плавающее - из сырых движков на каждом тике; корзина, открытая на пробое,
записана убытком в момент пробоя и дальше продолжает висеть плавающим. Если так, пол движка (equity_max_drawdown)
у каждого стоп-аутного прогона стандартного рецепта (--truncate-at-stop-out) считает убыток пробоя дважды.

ЗАМЕР, А НЕ ЧТЕНИЕ. Одна умершая карточка переписи T-366 (T58_EURUSD fold0_IS 4bb33e1c, 2022-06..2023-12,
депозит 10 000, рецепт карточки) прогоняется дважды: truncate_at_stop_out True и False. Настоящая просадка на
пробое - депозит минус эквити пробоя (у леджера конфискации пик эквити не выше депозита). Вердикт:
  * ДВОЙНОЙ СЧЁТ - пол с обрезкой больше пола без обрезки или больше полутора настоящих просадок пробоя;
  * ЧИСТО - пол с обрезкой в пределах 5% от настоящей просадки пробоя.

    python -X utf8 scripts/t481_truncation_floor.py --self-test
    python -X utf8 scripts/t481_truncation_floor.py            # два прогона, около трёх минут
"""
# table:ok - замер одного дефекта движка на одной карточке, рук нет
import argparse
import json
import os
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

CARD = os.path.join(ROOT, "run_catalog", "T58_EURUSD", "fold0_IS", "EURUSD_NA_NA_NA_BS_4bb33e1c.json.gz")
SYMBOL, D0, D1, DEPOSIT = "EURUSD", datetime(2022, 6, 1), datetime(2023, 12, 1), 10000.0
OUT = os.path.join(ROOT, "docs", "reports", "T481_truncation_floor.txt")


def judge(trunc: dict, full: dict, deposit: float) -> dict:
    """trunc/full: equity_max_drawdown and the breach equity of the same card with and without truncation."""
    real = deposit - float(trunc["so_equity"])
    ft, ff = float(trunc["equity_max_drawdown"]), float(full["equity_max_drawdown"])
    if ft > ff or ft > 1.5 * real:
        verdict = "ДВОЙНОЙ СЧЁТ"
    elif abs(ft - real) <= 0.05 * real:
        verdict = "ЧИСТО"
    else:
        verdict = "НЕЯСНО"
    return {"real_at_breach": real, "floor_trunc": ft, "floor_full": ff, "x_real": ft / real if real else None,
            "x_full": ft / ff if ff else None, "verdict": verdict}


def run() -> dict:
    from python_bridge.catalog import cardfile
    from python_bridge.loadtest.supervisor_worker import run_one_trial
    import farm_repro_check as FR
    card = cardfile.read_json(CARD)
    cfg, _src = FR.resolve_config(card, CARD)
    out = {}
    for trunc in (True, False):
        t0 = time.time()
        r = run_one_trial(cfg, SYMBOL, D0, D1, reference_deposit=DEPOSIT, grace_period_days=21, check_stop_out=True,
                          truncate_at_stop_out=trunc, account_leverage=500, use_ledger_sweep=True, enable_swap=True,
                          enable_commission=True, delay_min_ms=0, delay_max_ms=0)
        m, so = r["metrics"], r.get("stop_out") or {}
        out["trunc" if trunc else "full"] = {
            "equity_max_drawdown": m.get("equity_max_drawdown"), "net_profit": m.get("net_profit"),
            "net_profit_liquidation": m.get("net_profit_liquidation"), "trades": m.get("trades"),
            "so_time": str(so.get("time")), "so_equity": so.get("combined_equity_usd"),
            "stopped": (so.get("outcome") or {}).get("stopped_out"), "seconds": round(time.time() - t0, 1)}
        print("[T-481] truncate=%s: %s" % (trunc, out["trunc" if trunc else "full"]), flush=True)
    return out


def render(res: dict, j: dict) -> str:
    import provenance
    t, f = res["trunc"], res["full"]
    L = ["T-481: ПОЛ ДВИЖКА ПОСЛЕ ОБРЕЗАННОГО СТОП-АУТА - ОДИН ПРОГОН С ОБРЕЗКОЙ И БЕЗ",
         provenance.stamp(profile="рецепт карточки: своп+комиссия, стоп-аут 50%, леджер конфискации, плечо 1:500",
                          units={"депозит": int(DEPOSIT), "прогонов": 2},
                          window="%s..%s" % (D0.date(), D1.date()), source=os.path.relpath(CARD, ROOT)), "",
         "  %-22s %14s %14s" % ("", "с обрезкой", "без обрезки"),
         "  %-22s %14.0f %14.0f" % ("пол движка", t["equity_max_drawdown"], f["equity_max_drawdown"]),
         "  %-22s %14.0f %14.0f" % ("доход закрытый", t["net_profit"], f["net_profit"]),
         "  %-22s %14.0f %14.0f" % ("доход ликвидации", t["net_profit_liquidation"], f["net_profit_liquidation"]),
         "  %-22s %14s %14s" % ("сделок", t["trades"], f["trades"]),
         "  %-22s %14s %14s" % ("стоп-аут", t["so_time"][:16], f["so_time"][:16]), "",
         "НАСТОЯЩАЯ ПРОСАДКА НА ПРОБОЕ: депозит %.0f минус эквити пробоя %.2f = %.0f" % (
             DEPOSIT, float(t["so_equity"]), j["real_at_breach"]),
         "ПОЛ С ОБРЕЗКОЙ: в %.2f раза больше настоящей просадки и в %.2f раза больше пола БЕЗ обрезки" % (
             j["x_real"], j["x_full"]),
         "ВЕРДИКТ: %s" % j["verdict"]]
    return "\n".join(L) + "\n"


def self_test() -> int:
    t = {"equity_max_drawdown": 25737.35, "so_equity": 133.75}
    assert judge(t, {"equity_max_drawdown": 16270.16}, 10000.0)["verdict"] == "ДВОЙНОЙ СЧЁТ"
    assert judge({"equity_max_drawdown": 9900.0, "so_equity": 133.75}, {"equity_max_drawdown": 16270.16},
                 10000.0)["verdict"] == "ЧИСТО"
    j = judge(t, {"equity_max_drawdown": 16270.16}, 10000.0)
    assert abs(j["real_at_breach"] - 9866.25) < 1e-6 and 2.6 < j["x_real"] < 2.61, j
    print("t481_truncation_floor self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    res = run()
    j = judge(res["trunc"], res["full"], DEPOSIT)
    text = render(res, j)
    open(OUT, "w", encoding="utf-8").write(text)
    json.dump({"runs": res, "judge": j}, open(OUT.replace(".txt", ".json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1, default=str)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
