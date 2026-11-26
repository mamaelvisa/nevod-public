#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-199: какие клетки камикадзе ВЫРОЖДЕНЫ - арифметикой маржи, без прогонов.

ЗАЧЕМ. Осей у камикадзе десять, полный перебор - 435 тысяч карточек, то
есть 189 суток фермы. Первое, что надо сделать с таким пространством, -
СРЕЗАТЬ его даром, а не считать. Часть клеток вырождена не эмпирически, а
арифметически: лестница физически не доживает до колена, на котором
множитель начинает действовать, и клетка меряет маржинальный предел, а не
свою геометрию. Это видно из формулы, а не из прогона.

ДВА ЖИВЫХ ПРИМЕРА, которые и заставили написать прибор (замеры 02.09):
  * плечо 40, депозит пол/30..пол/10: второе колено EURGBP стоит 109
    долларов маржи при депозите 34-102 - лестница ОДНОКОЛЕННАЯ, это
    одиночная ставка, а не сетка. Шесть прогонов молотили по 25-45 минут
    CPU каждый и не дали ни одной карточки;
  * депозит 34, мульты 12/18/25/30: результат ПОБАЙТНО одинаковый (45
    эпох, 287 ч, EV -21.1) - маржа обрубает на одном и том же колене, и
    ось мульта мертва.

АРИФМЕТИКА. Лот колена k (нумерация с 1, множитель включается с колена
`start` и замирает после `stop`):
    lot(k) = lots * mult ^ (clamp(k, start, stop) - start + 1),  k >= start
             lots                                                k <  start
Маржа открытой лестницы к колену K (все колена живы одновременно):
    margin(K) = contract * sum(lot(k), k=1..K) / leverage
Стоп-аут наступает, когда свободная маржа исчерпана; предел по построению:
    K* = max{K : margin(K) <= deposit}
K* - ВЕРХНЯЯ оценка глубины (плавающий убыток её только уменьшает), то есть
клетка с K* < 3 не может показать ничего про форму лестницы ни при каком
рынке. Считается мгновенно и режет сетку до счёта.

    python -X utf8 scripts/kmk_feasible.py --symbol EURGBP --card <path>
    python -X utf8 scripts/kmk_feasible.py --self-test
"""
import argparse
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)
sys.path.insert(0, ROOT)

MIN_USEFUL_KNEES = 3          # меньше - клетка меряет маржу, а не геометрию


def normalize_lot(x: float) -> float:
    """Округление к шагу объёма 0.01, half-away-from-zero - как в движке
    (tick_core.py:622-625). Компаундинг идёт по НЕокруглённому, округляется
    результат каждого колена."""
    import math
    return math.floor(x * 100 + 0.5) / 100.0


def ladder_lots(lots: float, mult: float, start: int, max_lot: float = 0.0,
                max_knees: int = 15) -> list:
    """Лоты колен 1..max_knees. Формула сверена с движком И с MQL-исходником
    советника (calc_lot.mqh:31-69, 152-154, 186-221; порт lot_tiers.py:46-97):

        lot(k) = normalize( min( lots * mult^n, max_lot * lots ) )
        n = max(0, k - max(start, 2) + 1)

    Три вещи, которые тут легко переврать, и все три переврали в первой
    редакции этого прибора (02.09, разбор через core-digger):
      * множитель действует НА колене start с показателем 1 - lot(start) =
        lots * mult, а не lots. Ошибка на единицу в показателе при мульте 25
        даёт промах в 25 раз;
      * start = 1 ведёт себя как start = 2 (произведение начинается со
        второго колена), отсюда max(start, 2); start = 0 отключает ярус;
      * mult_stop НЕ ЗАМОРАЖИВАЕТ ЛОТ. Он клампит аргумент фактора, а
        умножение продолжается: без ярусов level2/3 он на лот не влияет
        ВООБЩЕ. Единственный настоящий потолок лестницы - max_lot
        (коэффициент к базовому лоту), и он применяется ДО округления.
        Вырожденный случай, который стоит ловить отдельно: mult_stop <
        start убивает мартингейл целиком (фактор всюду 1, лот плоский) -
        конфиг легален и молча плоский."""
    out = []
    eff_start = max(int(start), 2) if start else 0
    cap = (max_lot * lots) if max_lot else None
    for k in range(1, max_knees + 1):
        n = 0 if not eff_start else max(0, k - eff_start + 1)
        raw = lots * (mult ** n)
        if cap is not None:
            raw = min(raw, cap)
        out.append(normalize_lot(raw))
    return out


def max_knees_by_margin(deposit: float, lots: float, mult: float, start: int,
                        contract: float, leverage: int, max_lot: float = 0.0,
                        max_knees: int = 15) -> int:
    """K* - до какого колена лестница доживает по МАРЖЕ (верхняя оценка:
    плавающий убыток её только уменьшает)."""
    cum = 0.0
    for i, lot in enumerate(ladder_lots(lots, mult, start, max_lot, max_knees), 1):
        cum += lot
        if cum * contract / leverage > deposit:
            return i - 1
    return max_knees


def feasible(cell: dict, contract: float = 100_000.0) -> dict:
    lots = cell.get("lots", 0.01)
    start = cell.get("start", 4)
    k = max_knees_by_margin(cell["deposit"], lots, cell["mult"], start,
                            contract, cell["leverage"], cell.get("max_lot", 0.0))
    why = ""
    stop = cell.get("stop")
    if stop and start and stop < max(int(start), 2):
        why = ("mult_stop %d < start %d: мартингейл ВЫКЛЮЧЕН целиком "
               "(фактор всюду 1, лот плоский)" % (stop, start))
    elif k < MIN_USEFUL_KNEES:
        why = "лестница доживает до %d колена - меряет маржу, не форму" % k
    ml = cell.get("max_lot", 0.0)
    if ml and normalize_lot(ml * lots) == 0.0:
        why = ("max_lot %g x лот %g округляется в НОЛЬ - сторона не торгует "
               "(T-180)" % (ml, lots))
    return {**cell, "knees": k, "ok": not why, "why": why}


def survey(symbol: str, card_path: str, deposits, mults, leverages,
           starts, stops, lots_axis) -> int:
    cfg = cardfile.read_json(card_path).get("config") or {}
    champ_start = int(cfg.get("mult_start_base_buy") or 4)
    from python_bridge import symbol_spec
    spec = symbol_spec.load(symbol)
    contract = float(spec.usd_per_unit_per_lot)
    cells = []
    for d in deposits:
        for m in mults:
            for lv in leverages:
                for st in (starts or [champ_start]):
                    for sp in (stops or [0]):
                        for lo in (lots_axis or [0.01]):
                            cells.append(feasible(
                                {"deposit": d, "mult": m, "leverage": lv,
                                 "start": st, "stop": sp, "lots": lo},
                                contract))
    ok = [c for c in cells if c["ok"]]
    print("%s: контракт %.0f, клеток %d, ЖИВЫХ %d (%.0f%%), вырожденных %d"
          % (symbol, contract, len(cells), len(ok),
             100.0 * len(ok) / max(1, len(cells)), len(cells) - len(ok)))
    print()
    print("%8s %6s %5s %6s %5s %6s %6s" %
          ("депозит", "мульт", "плечо", "start", "stop", "лот", "колен"))
    for c in cells:
        mark = "" if c["ok"] else "  ВЫРОЖДЕНА"
        print("%8.0f %6g %5d %6d %5d %6g %6d%s" %
              (c["deposit"], c["mult"], c["leverage"], c["start"], c["stop"],
               c["lots"], c["knees"], mark))
    print()
    print("Клетки без пометки стоят прогона; вырожденные не покажут ничего "
          "про форму лестницы ни при каком рынке - их считать незачем.")
    return 0


def self_test() -> int:
    # ФОРМУЛА, сверенная с движком и MQL: множитель действует НА колене start
    # с показателем 1, до start лот плоский
    lots = ladder_lots(0.01, 10.0, start=3, max_knees=5)
    assert lots[:2] == [0.01, 0.01], lots
    assert abs(lots[2] - 0.1) < 1e-9, lots      # колено 3 = lots * mult^1
    assert abs(lots[3] - 1.0) < 1e-9, lots      # колено 4 = lots * mult^2
    assert abs(lots[4] - 10.0) < 1e-9, lots
    # start=1 ведёт себя как start=2 (произведение начинается со второго)
    assert ladder_lots(0.01, 2.0, 1, max_knees=3) == \
        ladder_lots(0.01, 2.0, 2, max_knees=3)
    # start=0 отключает ярус - лот плоский навсегда
    assert ladder_lots(0.01, 25.0, 0, max_knees=4) == [0.01] * 4
    # max_lot - НАСТОЯЩИЙ потолок (коэффициент к базовому лоту), до округления
    capped = ladder_lots(0.01, 10.0, 2, max_lot=50.0, max_knees=5)
    assert max(capped) == 0.5, capped           # 50 x 0.01 = 0.5
    # округление к 0.01 half-away-from-zero
    assert normalize_lot(0.004) == 0.0 and normalize_lot(0.005) == 0.01
    # маржа: контракт 100k, плечо 40, депозит 100 - колено 2 при мульте 25
    # стоит 0.25 лота = 625 долларов, не проходит
    assert max_knees_by_margin(100.0, 0.01, 25.0, 2, 100_000.0, 40) == 1
    # то же плечо 500: колено 2 = 50 долларов проходит, колено 3 = 15625 нет
    assert max_knees_by_margin(100.0, 0.01, 25.0, 2, 100_000.0, 500) == 2
    # потолок лота спасает глубину там, где мартингейл её съедал
    free = max_knees_by_margin(1000.0, 0.01, 25.0, 2, 100_000.0, 500)
    capped_k = max_knees_by_margin(1000.0, 0.01, 25.0, 2, 100_000.0, 500,
                                   max_lot=25.0)
    assert capped_k > free, (free, capped_k)
    # ВЫРОЖДЕННОСТИ, каждая со своей причиной
    assert feasible({"deposit": 100.0, "mult": 25.0, "leverage": 40,
                     "start": 2})["ok"] is False
    assert feasible({"deposit": 10000.0, "mult": 2.0, "leverage": 500,
                     "start": 4})["ok"] is True
    # mult_stop < start убивает мартингейл целиком (легальный плоский конфиг)
    flat = feasible({"deposit": 10000.0, "mult": 25.0, "leverage": 500,
                     "start": 4, "stop": 3})
    assert not flat["ok"] and "ВЫКЛЮЧЕН" in flat["why"], flat
    # кап меньше единицы округляется в ноль - сторона не торгует (T-180)
    dead = feasible({"deposit": 10000.0, "mult": 2.0, "leverage": 500,
                     "start": 4, "max_lot": 0.28})
    assert not dead["ok"] and "НОЛЬ" in dead["why"], dead
    print("самопроверка kmk_feasible: OK (показатель на колене start, "
          "start<=1 как 2, max_lot - настоящий потолок, mult_stop не "
          "замораживает лот, кап в ноль, маржа режет глубину)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--symbol", default="EURGBP")
    ap.add_argument("--card", default="")
    ap.add_argument("--deposits", default="10000,5000,2500,1200,600,300")
    ap.add_argument("--mults", default="4,8,12,18,25,30,40")
    ap.add_argument("--leverages", default="500,40")
    ap.add_argument("--starts", default="")
    ap.add_argument("--stops", default="")
    ap.add_argument("--lots", default="")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    card = a.card
    if not card:
        import glob
        rows = json.load(io.open(os.path.join(
            ROOT, "run_catalog", "T187_CHAMPIONS", "champions.json"),
            encoding="utf-8"))
        r = [x for x in rows if x["catalog"] == "V9_%s_CONS" % a.symbol][0]
        card = [p for p in cardfile.card_paths(
            ROOT, "run_catalog", r["catalog"])
            if r["run_id"][:8] in os.path.basename(p)][0]
    f = lambda s, cast: [cast(x) for x in s.split(",")] if s else []
    return survey(a.symbol, card, f(a.deposits, float), f(a.mults, float),
                  f(a.leverages, int), f(a.starts, int), f(a.stops, int),
                  f(a.lots, float))


if __name__ == "__main__":
    raise SystemExit(main())
