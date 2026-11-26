# -*- coding: utf-8 -*-
"""T-102: отсечка лестницы на НЕСКОЛЬКИХ конфигах, а не на одном.

ЗАЧЕМ. 17.08 отсечка (T-022) пересужена оценками, законными при alpha ~1.35, и
денежная половина её результата не устоялa: у GBPUSD медиана действовавшего
квартала -130.07, а снятие ОДНОГО окна 2022-06-01 переворачивает +1 125.25 в
-758.13 (docs/FINDINGS.md). Но выборка была по ОДНОМУ конфигу на инструмент,
то есть знаковый тест шёл по кварталам ОДНОЙ геометрии - 15-19 упоров одной
лестницы, а не независимые испытания рычага. Этот прогон меняет именно это.

ЧТО ДЕЛАЕТСЯ, по конфигу:
  1. перепись по всем реальным кварталам кэша (scripts/quarter_census.py) -
     это база; она же даёт список окон;
  2. плечо k13 (scripts/config_ab.py) - отсечка на 13-м колене с обеих сторон.
Оба шага при БОЕВОМ фильтре vol_candle_max_size=0 и депозите 10000 - иначе
база и плечо разошлись бы настройкой, а не механизмом (эта ловушка стоила
проекту вечера, см. docs/FINDINGS.md).

ПРИГОВОР ВЫНОСИТСЯ ПО ЗНАКУ ПО КОНФИГАМ, а не по сумме по кварталам: сумма при
нашем хвосте - один розыгрыш, это уже записано. Отчёт печатает по каждому
конфигу то, что печатает scripts/ab_stability.py, и сводку «на скольких
конфигах из N знак положителен».

ВОСПРОИЗВОДИМОСТЬ И ПОВТОРНЫЙ ЗАПУСК. Готовые каталоги пропускаются, так что
прогон можно прервать и продолжить - у config_ab и quarter_census своё
состояние в runs.json/quarters.json.

    python -X utf8 scripts/t102_cutoff_sweep.py --plan
    python -X utf8 scripts/t102_cutoff_sweep.py --report
    python -X utf8 scripts/t102_cutoff_sweep.py --workers 2
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

PY = [sys.executable, "-X", "utf8"]
DEPOSIT = "10000"
ARM = ("k13=close_basket_at_level_base_buy:13,"
       "close_basket_at_level_base_sell:13,vol_candle_max_size:0")

# ВЫБОР ЗАФИКСИРОВАН ЗДЕСЬ, а не считается на лету - иначе прогон, повторённый
# через неделю на подросшем каталоге, взял бы другие конфиги и молча ответил бы
# на другой вопрос. Правило отбора и его воспроизведение -
# scripts/pick_ceiling_configs.py; эти строки - его вывод от 17.08.2026 при
# --top 6 по каталогам PARETO3_AUDUSD, PARETO2_AUDUSD, PARETO_AUDUSD_RECF_LIQ,
# PARETO_SGB_GBPUSD, T025_FX_VC0. Первый в каждой паре - конфиг T-022, он уже
# посчитан и служит стыком со старым замером.
# (символ, run_id, каталог карточки, упоров у потолка)
CONFIGS = [
    ("AUDUSD", "7c0a3368", "run_catalog/T022_PICK_VC0", 15),
    ("AUDUSD", "9dfdd010", "run_catalog/PARETO3_AUDUSD", 14),
    ("AUDUSD", "13e93eed", "run_catalog/PARETO_AUDUSD_RECF_LIQ", 12),
    ("AUDUSD", "2f43f7b2", "run_catalog/PARETO2_AUDUSD", 12),
    ("AUDUSD", "e7410651", "run_catalog/PARETO3_AUDUSD", 12),
    ("GBPUSD", "be76e259", "run_catalog/T025_FX_VC0", 13),
    ("GBPUSD", "629814ed", "run_catalog/PARETO_SGB_GBPUSD", 12),
    ("GBPUSD", "dbd3f158", "run_catalog/PARETO_SGB_GBPUSD", 12),
    ("GBPUSD", "0359d09e", "run_catalog/PARETO_SGB_GBPUSD", 11),
    ("GBPUSD", "0890be95", "run_catalog/PARETO_SGB_GBPUSD", 10),
]

# ПЛЕЧИ ДВУХ ПЕРВЫХ КОНФИГОВ УЖЕ ПОСЧИТАНЫ 16.08 - это A/B задачи T-022, и
# пересчитывать их незачем: 17.08 плечо AUDUSD воспроизведено заново в
# run_catalog/T102_MINI_AUDUSD_d10k и совпало с ним ВО ВСЕХ 18 кварталах до
# цента (сумма 912.55). Пересчёт стоил бы 34 прогона и не ответил бы ни на
# что нового.
LEGACY_AB = {
    ("AUDUSD", "7c0a3368"): "run_catalog/T022_AB_AUDUSD_v2",
    ("GBPUSD", "be76e259"): "run_catalog/T022_AB_GBPUSD_v2",
}


# МЕТКА ПЕРЕСДАЧИ (T-102 re-take, 20.08.2026). Эталон детерминизма пересдан
# 18.08, и все каталоги от 17.08 посчитаны ПРЕЖНИМ ядром. Досчитывать в них
# нельзя: драйвер пропускает готовое, и получилась бы выборка на двух движках.
# Метка меняет И перепись, И плечо - база обязана быть с того же ядра, что и
# плечо, иначе разность мерит апгрейд, а не отсечку.
TAG = ""


def census_dir(run_id: str) -> str:
    return os.path.join(ROOT, "run_catalog",
                        f"T4B_QUARTER_CENSUS{TAG}_{run_id}")


def ab_dir(symbol: str, run_id: str) -> str:
    return os.path.join(ROOT, "run_catalog", f"T102{TAG}_AB_{symbol}_{run_id}")


def card_dir_for(run_id: str, hint: str) -> str | None:
    """Каталог, в котором лежит карточка. hint проверяется первым."""
    for d in [hint] + sorted(os.listdir(os.path.join(ROOT, "run_catalog"))):
        d = d if os.path.sep in d or "/" in d else os.path.join("run_catalog", d)
        full = os.path.join(ROOT, d)
        if not os.path.isdir(full):
            continue
        if glob.glob(os.path.join(full, "**", f"*{run_id}*.json"), recursive=True):
            return d
    return None


def _run(argv: list, log_path: str) -> int:
    with open(log_path, "a", encoding="utf-8") as fh:
        fh.write("\n$ " + " ".join(argv) + "\n")
        fh.flush()
        p = subprocess.run(argv, cwd=ROOT, stdout=fh, stderr=subprocess.STDOUT)
    return p.returncode


def need_census(run_id: str) -> bool:
    p = os.path.join(census_dir(run_id), "quarters.json")
    if not os.path.exists(p):
        return True
    try:
        with open(p, encoding="utf-8") as fh:
            rows = json.load(fh)["rows"]
    except (OSError, ValueError, KeyError):
        return True
    return not [r for r in rows if r.get("error") is None]


def arm_path(symbol: str, run_id: str) -> str:
    p = os.path.join(ab_dir(symbol, run_id), "runs.json")
    if not os.path.exists(p) and (symbol, run_id) in LEGACY_AB:
        return os.path.join(ROOT, LEGACY_AB[(symbol, run_id)], "runs.json")
    return p


def need_arm(symbol: str, run_id: str) -> bool:
    p = arm_path(symbol, run_id)
    if not os.path.exists(p):
        return True
    try:
        with open(p, encoding="utf-8") as fh:
            rows = json.load(fh)
    except (OSError, ValueError):
        return True
    return not [r for r in rows if r.get("arm") == "k13" and not r.get("error")]


def plan() -> list:
    todo = []
    for symbol, run_id, hint, at_cap in CONFIGS:
        todo.append({"symbol": symbol, "run_id": run_id, "hint": hint,
                     "at_cap": at_cap, "census": need_census(run_id),
                     "arm": need_arm(symbol, run_id),
                     "card_dir": card_dir_for(run_id, hint)})
    return todo


def report() -> int:
    import ab_stability as ABS
    rows_ok, pos_sum, pos_med = [], 0, 0
    print("T-102: ОТСЕЧКА k13 НА НЕСКОЛЬКИХ КОНФИГАХ")
    print("=" * 78)
    print("Приговор по ЗНАКУ ПО КОНФИГАМ. Сумма по кварталам при alpha ~1.35 -")
    print("один розыгрыш хвоста, поэтому она здесь справочная колонка.")
    print(f"  {'символ':<8}{'run_id':<10}{'упоров':>7}{'сумма':>10}{'медиана':>10}"
          f"{'+/-':>8}{'p':>7}{'без лучш.':>11}{'висяк б->п':>12}")
    for symbol, run_id, _hint, at_cap in CONFIGS:
        p = arm_path(symbol, run_id)
        if not os.path.exists(p):
            print(f"  {symbol:<8}{run_id:<10}{at_cap:>7}   НЕ ПОСЧИТАН")
            continue
        _name, rows = ABS.load(p)
        res = ABS.judge(rows)
        arm = next((a for a in res["arms"] if a["arm"] == "k13"), None)
        if arm is None:
            print(f"  {symbol:<8}{run_id:<10}{at_cap:>7}   ПЛЕЧА k13 НЕТ")
            continue
        rows_ok.append((symbol, run_id, arm))
        pos_sum += 1 if arm["sum"] > 0 else 0
        pos_med += 1 if arm["median"] > 0 else 0
        print(f"  {symbol:<8}{run_id:<10}{at_cap:>7}{arm['sum']:>10,.0f}"
              f"{arm['median']:>10,.0f}{arm['pos']:>4}/{arm['neg']:<3}"
              f"{arm['p_sign']:>7.3f}{arm['loo']:>11,.0f}"
              f"{res['base_hangs']:>7} ->{arm['hangs']:>3}")
    n = len(rows_ok)
    print()
    if not n:
        print("  посчитанных конфигов нет - судить нечем")
        return 1
    print(f"  ЗНАК ПО КОНФИГАМ: сумма положительна у {pos_sum} из {n}, "
          f"медиана действовавшего квартала положительна у {pos_med} из {n}")
    print(f"  двусторонний биномиальный по СУММЕ:    p = "
          f"{ABS.binom_two_sided(pos_sum, n):.3f}")
    print(f"  он же по МЕДИАНЕ:                      p = "
          f"{ABS.binom_two_sided(pos_med, n):.3f}")
    print()
    print("  Медиана - более честная колонка: сумма одного конфига может быть")
    print("  положительна из-за одного квартала, и у GBPUSD 17.08 так и было.")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--plan", action="store_true", help="что осталось посчитать")
    ap.add_argument("--report", action="store_true", help="только отчёт")
    ap.add_argument("--only", default=None, help="run_id: посчитать один конфиг")
    ap.add_argument("--tag", default="", metavar="МЕТКА",
                    help="суффикс каталогов для ПЕРЕСДАЧИ на другом ядре, "
                         "например R2; пустая метка - каталоги 17.08")
    a = ap.parse_args(argv)
    global TAG
    TAG = ("_" + a.tag.strip("_")) if a.tag else ""
    if TAG:
        # ЛЕГАСИ-ПОДСТАНОВКА ОТКЛЮЧАЕТСЯ ВМЕСТЕ С МЕТКОЙ: плечи 17.08 посчитаны
        # прежним ядром, и подставить их в пересдачу значило бы получить ровно
        # ту смесь движков, ради ухода от которой пересдача и делается.
        LEGACY_AB.clear()

    if a.report:
        return report()

    todo = plan()
    if a.only:
        todo = [t for t in todo if t["run_id"] == a.only]
        if not todo:
            raise SystemExit(f"нет такого конфига: {a.only}")
    missing = [t for t in todo if t["card_dir"] is None]
    if missing:
        raise SystemExit("карточки не найдены: "
                         + ", ".join(t["run_id"] for t in missing))
    left = sum(t["census"] + t["arm"] for t in todo)
    print(f"конфигов {len(todo)}, шагов к счёту {left}", flush=True)
    for t in todo:
        print(f"  {t['symbol']} {t['run_id']}: перепись "
              f"{'НУЖНА' if t['census'] else 'есть'}, плечо "
              f"{'НУЖНО' if t['arm'] else 'есть'} "
              f"(карточка в {t['card_dir']})", flush=True)
    if a.plan:
        return 0

    log_path = os.path.join(ROOT, "logs", "t102_cutoff_sweep.log")
    t_start = time.time()
    step = 0
    for t in todo:
        sym, rid, cdir = t["symbol"], t["run_id"], t["card_dir"]
        if t["census"]:
            step += 1
            print(f"[{step}/{left}] перепись {sym} {rid} "
                  f"(прошло {(time.time() - t_start) / 60:.0f} мин)", flush=True)
            rc = _run(PY + ["scripts/quarter_census.py", cdir, rid, sym,
                            "--deposit", DEPOSIT, "--workers", str(a.workers),
                            "--set", "vol_candle_max_size=0"], log_path)
            if rc != 0:
                print(f"    ОТКАЗ переписи, код {rc} - конфиг пропущен", flush=True)
                continue
        if t["arm"]:
            step += 1
            print(f"[{step}/{left}] плечо k13 {sym} {rid} "
                  f"(прошло {(time.time() - t_start) / 60:.0f} мин)", flush=True)
            rc = _run(PY + ["scripts/config_ab.py", cdir, rid, sym,
                            "--deposit", DEPOSIT, "--workers", str(a.workers),
                            "--arms", ARM, "--out", ab_dir(sym, rid)], log_path)
            if rc != 0:
                print(f"    ОТКАЗ плеча, код {rc}", flush=True)
    print(f"\nсчёт кончен, {(time.time() - t_start) / 60:.0f} мин\n", flush=True)
    return report()


if __name__ == "__main__":
    sys.exit(main())
