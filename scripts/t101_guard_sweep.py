#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-101: денежный гард против отсечки лестницы на выборке T-102.

ЗАЧЕМ. T-101 требует судить кандидата в ЧАСТОТНОЙ координате против отсечки
k13 и называть цену медианой квартала. Денежный гард счёта - кандидат того же
класса «действует всегда», и на золоте он отсечку бил. Здесь он проверяется на
той же выборке, на которой мерили отсечку (T-102: 10 конфигов, 18 кварталов).

ДВА УСЛОВИЯ, БЕЗ КОТОРЫХ ЗАМЕР НЕДЕЙСТВИТЕЛЕН:
 * --interleaved ОБЯЗАТЕЛЕН: на пер-стороннем пути гардов счёта НЕ СУЩЕСТВУЕТ,
   и плечо молча вернуло бы базу (ловушка Т76 - 16 прогонов, все равны базе);
 * поэтому и k13, и БАЗА гоняются здесь же, тем же путём. Числа T-102 сняты
   пер-сторонним драйвером и с гардом несравнимы.

УРОВНИ ГАРДА взяты в единицах СОБСТВЕННОЙ плавающей выборки, а не депозита:
на этой популяции худшая плавающая базы медианно -1402, у k13 -723. Золотые
«2000 при депозите 1 млн» - это 0.2% счёта, здесь дало бы $20, то есть отказ
от торговли. Мини-прогон 22.08 показал, что на 700 висяки НЕ исчезают: все
уцелевшие мелкие (-194..-534), гард до них не доходит. Отсюда лестница
уровней вниз - 700, 350, 150.

РЕЗЮМИРУЕМ: у каждого конфига своё runs.json, готовые пары (плечо, окно)
пропускаются. Прогон можно рвать и продолжать.

    python -X utf8 scripts/t101_guard_sweep.py --plan
    python -X utf8 scripts/t101_guard_sweep.py
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = [sys.executable, "-X", "utf8"]
DEPOSIT = "10000"
VC0 = "vol_candle_max_size:0"

ARMS = [
    f"base_il={VC0}",
    f"k13=close_basket_at_level_base_buy:13,close_basket_at_level_base_sell:13,{VC0}",
    f"g700=guard_close_all_by_drawdown_money:700,{VC0}",
    f"g350=guard_close_all_by_drawdown_money:350,{VC0}",
    f"g150=guard_close_all_by_drawdown_money:150,{VC0}",
]

# Та же десятка, что у T-102 (scripts/t102_cutoff_sweep.py) - иначе ответ
# пришёл бы на другой вопрос. Порядок ЧЕРЕДУЕТ символы: если времени хватит не
# на всех, доведёнными окажутся оба инструмента, а не один.
CONFIGS = [
    ("AUDUSD", "7c0a3368", "run_catalog/T022_PICK_VC0"),
    ("GBPUSD", "be76e259", "run_catalog/T025_FX_VC0"),
    ("AUDUSD", "9dfdd010", "run_catalog/PARETO3_AUDUSD"),
    ("GBPUSD", "629814ed", "run_catalog/PARETO_SGB_GBPUSD"),
    ("AUDUSD", "13e93eed", "run_catalog/PARETO_AUDUSD_RECF_LIQ"),
    ("GBPUSD", "dbd3f158", "run_catalog/PARETO_SGB_GBPUSD"),
    ("AUDUSD", "2f43f7b2", "run_catalog/PARETO2_AUDUSD"),
    ("GBPUSD", "0359d09e", "run_catalog/PARETO_SGB_GBPUSD"),
    ("AUDUSD", "e7410651", "run_catalog/PARETO3_AUDUSD"),
    ("GBPUSD", "0890be95", "run_catalog/PARETO_SGB_GBPUSD"),
]


def out_dir(run_id: str) -> str:
    # первый конфиг уже считается в каталоге мини-прогона - не терять его
    return ("run_catalog/T101_GUARD_MINI" if run_id == "7c0a3368"
            else f"run_catalog/T101_GUARD_{run_id}")


def done_count(run_id: str) -> int:
    p = os.path.join(ROOT, out_dir(run_id), "runs.json")
    try:
        return len(json.load(open(p, encoding="utf-8")))
    except Exception:                                    # noqa: BLE001
        return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--workers", default="2",
                    help="локальный пул; потолок здесь ДИСК, а не ядра")
    a = ap.parse_args()

    total = len(CONFIGS) * len(ARMS) * 18
    if a.plan:
        print(f"конфигов {len(CONFIGS)}, плеч {len(ARMS)}, кварталов 18 -> "
              f"{total} прогонов")
        for sym, rid, cat in CONFIGS:
            print(f"  {sym} {rid}  готово {done_count(rid):3d}/90  {out_dir(rid)}")
        return 0

    t0 = time.time()
    for i, (sym, rid, cat) in enumerate(CONFIGS, 1):
        cens = os.path.join(ROOT, "run_catalog",
                            f"T4B_QUARTER_CENSUS_{rid}", "quarters.json")
        if not os.path.exists(cens):
            print(f"[{i}/{len(CONFIGS)}] {sym} {rid}: ПЕРЕПИСИ НЕТ, пропускаю",
                  flush=True)
            continue
        print(f"\n[{i}/{len(CONFIGS)}] {sym} {rid}: готово "
              f"{done_count(rid)}/90, прошло {(time.time() - t0) / 3600:.1f} ч",
              flush=True)
        subprocess.run(PY + ["scripts/config_ab.py", cat, rid, sym,
                             "--deposit", DEPOSIT, "--workers", a.workers,
                             "--interleaved", "--arms", *ARMS,
                             "--out", out_dir(rid)], cwd=ROOT)
    print(f"\nСВИП ЗАВЕРШЁН, всего {(time.time() - t0) / 3600:.1f} ч", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
