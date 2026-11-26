# -*- coding: utf-8 -*-
"""T64: A/B по ФОРМЕ ЛЕСТНИЦЫ - дальнобойность, число колен, мартингейл.

ОТКУДА ВОПРОС (12.08.2026). Анатомия висяка fold7 дала три числа, которые
вместе объясняют катастрофу лучше любой теории:

  * лестница из 15 колен растянута на ~40 USD цены;
  * золото за квартал ушло на 713 USD от точки открытия корзины;
  * самый глубокий откат за тот же квартал - 495 USD.

То есть корзина выпустила все колена за 61 час и дальше просто держала
позицию. И даже предельный мартингейл её бы не спас: если ВЕСЬ объём
положить на последнее колено, безубыток поднимется лишь к верху лестницы,
и для закрытия всё равно нужен откат 673 USD при случившихся 495. Тейк тут
ни при чём - он отсчитывается ОТ безубытка.

Значит рычаг не в тейке и не в распределении лотов, а в ДАЛЬНОБОЙНОСТИ
лестницы (шаг x число колен) - и в том, работает ли мартингейл вообще:
потолок лота у нас КОЭФФИЦИЕНТ (4.07 x 0.02 = 0.0814), он упирается с 4-го
колена, и 11 колен из 15 несут одинаковый объём.

ЧТО МЕРЯЕМ. Каждое плечо - это форма лестницы, а не отдельная догадка.
Судим не на fold7 (подгонка под известный провал), а на ВСЕХ реальных
кварталах, которые покрывает кэш: доля кварталов с висяком, доход,
капитальный пол и главное - ДОХОД НА ДОЛЛАР ПОЛА.

РАЗМЕН, КОТОРЫЙ И ЕСТЬ ПРЕДМЕТ: плотная сетка зарабатывает (много циклов
закрывается), дальнобойная выживает (безубыток в пределах реального
отката), и один капитал не покупает оба сразу. Ожидание: доход упадёт,
доля висяков упадёт сильнее, пол упадёт - или не упадёт, и тогда идея
мертва.

    python -X utf8 scripts/ladder_ab.py run_catalog/T42_XAUUSD_1M/fold7_IS \\
        73730c78 XAUUSD --deposit 1000000 --workers 2
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

#: Плечи. ("mul", k) умножает поле, ("set", v) ставит значение.
#: Пиповые оси трогаем ОБЕ стороны одинаково: вопрос про форму лестницы,
#: а не про асимметрию сторон (её отдельно ловит Т62).
ARMS = {
    "base": {},
    # дальнобойность через ШАГ: те же 15 колен, но каждое дальше
    "step_x4": {"grid_step_base_pips": ("mul", 4), "grid_add_pips_base": ("mul", 4)},
    "step_x10": {"grid_step_base_pips": ("mul", 10), "grid_add_pips_base": ("mul", 10)},
    # дальнобойность через ЧИСЛО КОЛЕН: ось max_open_orders у нас
    # bounds-only, никогда не сэмплировалась и стоит константой 15
    "levels_40": {"max_open_orders_base": ("set", 40)},
    # МАРТИНГЕЙЛ РАСКОВАН: потолок лота - коэффициент, поднимаем его в 10
    # раз, чтобы поздние колена реально тянули безубыток к цене
    "mart_x10": {"max_lot_base": ("mul", 10)},
    # то и другое: лестница, дотягивающаяся до реального отката
    "reach_max": {"grid_step_base_pips": ("mul", 4), "grid_add_pips_base": ("mul", 4),
                  "max_open_orders_base": ("set", 40)},
}

SIDES = ("buy", "sell")


def apply_arm(cfg: dict, spec: dict) -> dict:
    """Копия конфига с изменёнными полями обеих сторон."""
    out = dict(cfg)
    for base, (how, val) in spec.items():
        for side in SIDES:
            f = f"{base}_{side}"
            if f not in out:
                continue
            cur = out[f]
            if how == "mul":
                out[f] = type(cur)(round(cur * val)) if isinstance(cur, int) \
                    else cur * val
            else:
                out[f] = type(cur)(val)
    return out


def ladder_reach_usd(cfg: dict, side: str, symbol: str) -> float:
    """Насколько далеко лестница дотягивается по цене, в единицах цены.

    ОБЁРТКА над единственной реализацией - scripts/reach_requirement.py::
    ladder_reach, которая идёт через формулу ярусов самого движка. Здесь
    лежала вторая копия, `n*step + add*(n-1)*n/2`, и она врала дважды:

      * ИГНОРИРОВАЛА grid_level - колено, с которого прибавка вообще
        начинается. На run_catalog/T80_DEPTH_V2_VC0/EURCAD_0075de69.json
        (grid_level_base_buy=6) первые пять колен идут ровным шагом 23, а
        упрощённая формула начисляет прибавку с колена 2: 1605 пипс против
        ярусных 1001, то есть +60.3%. Второй ярус у этой карточки начинается
        на колене 15 из 15 и почти ничего не вносит - чинить «начиная со
        второго яруса» значило бы оставить всю ошибку на месте;
      * ПРИНИМАЛА pip УМОЛЧАНИЕМ 0.01 - это пип ЗОЛОТА, а оба вызова здесь
        шли без него. Скрипт берёт символ аргументом и в выборке T80 работает
        по EURCAD, где пип 0.0001. Значит печатавшаяся «дальность в долларах»
        была завышена в СТО раз на любом FX-прогоне. Поэтому символ теперь
        ОБЯЗАТЕЛЬНЫЙ параметр, а не умолчание: молчаливое умолчание и есть
        механизм этой ошибки, и сохранять его ради совместимости сигнатуры
        значило бы сохранить сам дефект.

    ВЕРХНЯЯ оценка по-прежнему: живое расписание домножает шаг на vol_ratio.
    """
    from reach_requirement import ladder_reach
    n = int(cfg.get(f"max_open_orders_base_{side}") or 15)
    return ladder_reach(cfg, symbol, side, [n])[n]


def total_lots(cfg: dict, side: str) -> float:
    """Суммарный объём полной лестницы с учётом ПОТОЛКА-КОЭФФИЦИЕНТА."""
    lots = float(cfg.get(f"lots_base_{side}") or 0.01)
    mult = float(cfg.get(f"multi_lots_factor_base_{side}") or 1.0)
    cap = float(cfg.get(f"max_lot_base_{side}") or 1e9) * lots
    n = int(cfg.get(f"max_open_orders_base_{side}") or 15)
    return sum(min(lots * (mult ** k), cap) for k in range(n))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("catalog_dir")
    ap.add_argument("run_id")
    ap.add_argument("symbol")
    ap.add_argument("--deposit", type=float, default=1000000.0)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--arms", default=",".join(a for a in ARMS if a != "base"),
                    help="какие плечи считать (base уже меряет quarter_census)")
    ap.add_argument("--months", type=int, default=3)
    ap.add_argument("--out", default=None)
    ap.add_argument("--plan-only", action="store_true",
                    help="показать геометрию плеч и выйти - дёшево и полезно")
    a = ap.parse_args()

    # ИМЕННО обычный импорт, а не importlib под искусственным именем:
    # рабочие процессы пула переимпортируют модуль по ИМЕНИ, и синтетическое
    # "quarter_census_for_ab" у них не существует - первый же запуск упал на
    # PicklingError. Файл при этом не меняется, живой переписи это не мешает.
    import quarter_census as qc

    from hang_side import load_config
    base_cfg = load_config(a.catalog_dir, a.run_id)

    wanted = ["base"] + [x.strip() for x in a.arms.split(",")
                         if x.strip() and x.strip() != "base"]
    unknown = [x for x in wanted if x not in ARMS]
    if unknown:
        print(f"неизвестные плечи: {unknown}; известны: {list(ARMS)}")
        return 2

    print(f"{'плечо':12} {'шаг buy/sell':>16} {'колен':>6} "
          f"{'дальность sell':>15} {'объём лестницы':>15}")
    plans = {}
    for name in wanted:
        cfg = apply_arm(base_cfg, ARMS[name])
        plans[name] = cfg
        print(f"{name:12} "
              f"{cfg.get('grid_step_base_pips_buy'):>7}/"
              f"{cfg.get('grid_step_base_pips_sell'):<8} "
              f"{cfg.get('max_open_orders_base_sell'):>6} "
              f"{ladder_reach_usd(cfg, 'sell', a.symbol):>14.0f} "
              f"{total_lots(cfg, 'sell'):>14.2f}")
    print()
    print("для сравнения: за квартал fold7 золото ушло на 713 $, "
          "самый глубокий откат 495 $")
    if a.plan_only:
        return 0

    lo, hi = qc.cached_span(a.symbol, os.path.join(ROOT, "tick_cache"))
    wins = qc.quarters(lo, hi, a.months)
    out_dir = a.out or os.path.join(ROOT, "run_catalog", "T64_LADDER_AB")
    os.makedirs(out_dir, exist_ok=True)
    print(f"\nкварталов на плечо: {len(wins)} ({lo}..{hi}); "
          f"плеч к счёту: {len(wanted) - 1} (base берём из переписи Т4b)")

    import multiprocessing as mp
    results = {}
    state_path = os.path.join(out_dir, "arms.json")
    if os.path.exists(state_path):
        try:
            results = json.load(open(state_path, encoding="utf-8"))
        except Exception:                                   # noqa: BLE001
            results = {}

    for name in wanted:
        if name == "base":
            continue
        done = {tuple(r["window"]) for r in results.get(name, [])}
        jobs = [(plans[name], a.symbol, w[0], w[1], a.deposit)
                for w in wins if tuple(w) not in done]
        if not jobs:
            print(f"[{name}] уже посчитано")
            continue
        print(f"\n[{name}] считаю {len(jobs)} кварталов "
              f"(дальность {ladder_reach_usd(plans[name], 'sell', a.symbol):.4g})",
              flush=True)
        rows = results.setdefault(name, [])
        t0 = time.time()
        with mp.Pool(processes=max(1, a.workers)) as pool:
            for i, r in enumerate(pool.imap_unordered(qc._one, jobs), 1):
                rows.append(r)
                with open(state_path, "w", encoding="utf-8") as f:
                    json.dump(results, f, ensure_ascii=False, indent=1)
                mark = ("ОШИБКА " + str(r.get("error"))[:60]) if r.get("error") else \
                    (f"net_liq {r['net_profit_liquidation']:>11,.0f} | "
                     f"висяк {r['hang']:>11,.0f}")
                print(f"  {r['window'][0]}: {mark} [{i}/{len(jobs)}]", flush=True)
        print(f"[{name}] готово за {(time.time() - t0)/60:.0f} мин", flush=True)

    print(f"\nсырые результаты -> {state_path}")
    print("сводку по плечам строить scripts/ladder_ab_report.py (следующий шаг)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
