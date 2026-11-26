# -*- coding: utf-8 -*-
"""T-121: ЯРУСНЫЙ ТЕЙК - ось, замороженная на дефолте и смотрящая не туда.

ЧТО ИЗМЕРЯЕТСЯ. Тейк у этого движка есть ФУНКЦИЯ числа колен
(`tiers.tp_pips`), и у советника тоже: S_/B_TakeProffit_Level1, _Level1Corr,
_Level1_5, _Level1_5Corr, _Level2, _Level2FixPips. То есть это НЕ nevod-only
рычаг - он экспортируется в .set и остаётся проверяемым на MT5.

Но перебора не было ни разу. Замер 21.08 по 1201 карточке (2402 стороны):
`take_proffit_level1` = 6 в 100% сторон, `take_proffit_level1_corr` = +1.0 в
100% (min = max = медиана), level2 и level3 = 0 в 100%. Это дефолты датакласса
(config.py:919-922), а не выбор поиска. Следствие: у КАЖДОГО отобранного
конфига тейк РАСТЁТ с глубиной - у AUDUSD_7c0a3368 это 19 пипсов на коленах
1-5 и 29 на пятнадцатом. Самым редким и самым опасным корзинам выставлена
самая ДАЛЬНЯЯ цель, и никто этого не выбирал.

ТРИ ПЛЕЧА НА ОДНОЙ ЛЕСТНИЦЕ, потому что вопрос именно про тейк:

  * база      - corr = +1, как стоит сегодня: тейк растёт с глубиной;
  * flat      - corr = 0: тейк ПОСТОЯНЕН по глубине;
  * noloss8   - ярус 3 включён с колена 8, фикс 3 пипса (ниже нельзя:
                config.py:1855 требует >= take_profit_control_noloss_fixpips,
                и это валидация OnInit настоящего советника).

ПОЧЕМУ НЕ НУЖЕН НОВЫЙ ДВИЖОК. `config_ab.py` задаёт плечо ЛЮБЫМИ полями
конфига (`имя=поле:значение,...`), и он же считает базу - в его `runs.json`
лежат 18 строк "base" рядом с 18 строками плеча, одним прогоном и одним
ядром. Значит вся задача - два плеча на десяти конфигах и ни одной новой
строки в движке.

ПРИГОВОР ВЫНОСИТ ЗНАК, А НЕ СУММА. Хвост alpha ~1.35: сумма по кварталам -
один розыгрыш хвоста, поэтому она здесь справочная колонка, а решают доля
положительных конфигов, медиана действовавшего квартала и leave-one-out.

    python -X utf8 scripts/t121_tp_tiers.py --plan
    python -X utf8 scripts/t121_tp_tiers.py --workers 2
    python -X utf8 scripts/t121_tp_tiers.py --report
"""
from __future__ import annotations

import argparse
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

#: Та же десятка, что у T-102, и НАРОЧНО та же: конфиги отобраны правилом
#: pick_ceiling_configs (упоры в собственный потолок), их перепись кварталов
#: уже посчитана, и ответ будет сравним с отсечкой лестницы, а не про другую
#: популяцию. Копия списка здесь сознательная - t102 держит свой как ВЫВОД
#: правила от 17.08, и связывать две задачи импортом значило бы, что правка
#: одной молча меняет выборку другой.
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

#: Колено, с которого включается ярус 3. Обязано быть СТРОГО больше
#: take_proffit_level1 (6) и не больше max_open_orders (у всей десятки 15) -
#: иначе cfg.validate() откажет, повторяя валидацию OnInit советника
#: (config.py:1850). Восьмёрка выбрана как первое колено ЗА пределом яруса 1,
#: где корзина уже глубокая, но ещё не у потолка.
LEVEL3_KNEE = 8

#: Пол дальнего тейка. Ниже трёх поставить нельзя - config.py:1855.
LEVEL3_FIX_PIPS = 3

ARMS = [
    ("flat",
     "take_proffit_level1_corr_base_buy:0,"
     "take_proffit_level1_corr_base_sell:0,"
     "vol_candle_max_size:0"),
    ("noloss%d" % LEVEL3_KNEE,
     f"take_proffit_level3_base_buy:{LEVEL3_KNEE},"
     f"take_proffit_level3_base_sell:{LEVEL3_KNEE},"
     f"take_proffit_level3_fix_pips_base_buy:{LEVEL3_FIX_PIPS},"
     f"take_proffit_level3_fix_pips_base_sell:{LEVEL3_FIX_PIPS},"
     "vol_candle_max_size:0"),
]

#: БАЗА СЧИТАЕТСЯ ВМЕСТЕ С ПЛЕЧАМИ, готовая перепись НЕ подставляется.
#:
#: Проверено на готовом файле T-102: `runs.json` несёт 18 строк "base" и 18
#: строк плеча, посчитанных ОДНИМ прогоном. Значит `config_ab` строит базу
#: сам, и внешняя перепись здесь не нужна - а вместе с ней исчезает главный
#: способ испортить этот опыт молча. Эталон детерминизма пересдан 18.08;
#: подставь сюда перепись 17.08 - и разность померила бы апгрейд ядра, а не
#: ярус тейка, ничем себя не выдав. Лишние часы счёта дешевле такой ошибки.


def ab_dir(symbol: str, run_id: str) -> str:
    return os.path.join(ROOT, "run_catalog", f"T121_TP_{symbol}_{run_id}")


def card_dir_for(run_id: str, hint: str) -> str | None:
    import glob
    for base in (hint, "run_catalog"):
        hits = glob.glob(os.path.join(ROOT, base, f"*{run_id}*.json"))
        if hits:
            return os.path.join(ROOT, base)
    return None


def need_arms(symbol: str, run_id: str) -> list:
    """Каких плеч ещё нет. Готовое не пересчитывается - но и не подставляется
    из чужой метки: смесь ядер здесь была бы невидима."""
    p = os.path.join(ab_dir(symbol, run_id), "runs.json")
    done = set()
    if os.path.exists(p):
        try:
            with open(p, encoding="utf-8") as fh:
                for r in json.load(fh):
                    if not r.get("error"):
                        done.add(r.get("arm"))
        except (OSError, ValueError):
            done = set()
    return [name for name, _ in ARMS if name not in done]


def plan() -> list:
    todo = []
    for symbol, run_id, hint, at_cap in CONFIGS:
        todo.append({"symbol": symbol, "run_id": run_id, "at_cap": at_cap,
                     "arms": need_arms(symbol, run_id),
                     "card_dir": card_dir_for(run_id, hint)})
    return todo


def _run(argv: list, log_path: str) -> int:
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    with open(log_path, "a", encoding="utf-8") as fh:
        fh.write("\n$ " + " ".join(argv) + "\n")
        fh.flush()
        return subprocess.run(argv, cwd=ROOT, stdout=fh,
                              stderr=subprocess.STDOUT).returncode


def report() -> int:
    import ab_stability as ABS
    print("T-121: ЯРУСНЫЙ ТЕЙК - ПЛОСКИЙ И БЕЗУБЫТОЧНЫЙ НА ГЛУБИНЕ")
    print("=" * 78)
    print("База - corr = +1, как стоит в дефолте: тейк РАСТЁТ с глубиной.")
    print("Приговор по ЗНАКУ ПО КОНФИГАМ; сумма при alpha ~1.35 справочная.")
    print()
    any_rows = False
    for arm_name, _ in ARMS:
        rows_ok, pos_sum, pos_med = [], 0, 0
        print(f"  ПЛЕЧО {arm_name}")
        print(f"  {'символ':<8}{'run_id':<10}{'сумма':>10}{'медиана':>10}"
              f"{'+/-':>8}{'p':>7}{'без лучш.':>11}{'висяк б->п':>12}")
        for symbol, run_id, _hint, _cap in CONFIGS:
            p = os.path.join(ab_dir(symbol, run_id), "runs.json")
            if not os.path.exists(p):
                print(f"  {symbol:<8}{run_id:<10}   НЕ ПОСЧИТАН")
                continue
            _n, rows = ABS.load(p)
            res = ABS.judge(rows)
            arm = next((a for a in res["arms"] if a["arm"] == arm_name), None)
            if arm is None:
                print(f"  {symbol:<8}{run_id:<10}   ПЛЕЧА НЕТ")
                continue
            any_rows = True
            rows_ok.append(arm)
            pos_sum += 1 if arm["sum"] > 0 else 0
            pos_med += 1 if arm["median"] > 0 else 0
            print(f"  {symbol:<8}{run_id:<10}{arm['sum']:>10,.0f}"
                  f"{arm['median']:>10,.0f}{arm['pos']:>4}/{arm['neg']:<3}"
                  f"{arm['p_sign']:>7.3f}{arm['loo']:>11,.0f}"
                  f"{res['base_hangs']:>7} ->{arm['hangs']:>3}")
        n = len(rows_ok)
        if n:
            print(f"    сумма положительна у {pos_sum} из {n}, медиана - у "
                  f"{pos_med} из {n}")
            print(f"    двусторонний биномиальный по сумме p = "
                  f"{ABS.binom_two_sided(pos_sum, n):.3f}, по медиане p = "
                  f"{ABS.binom_two_sided(pos_med, n):.3f}")
        print()
    if not any_rows:
        print("  посчитанных плеч нет - судить нечем")
        return 1
    print("  ГЛУБИНА ЗАКРЫТИЯ считается отдельно, по карточкам плеча:")
    print("  без неё плечо noloss нельзя отличить от 'стало быстрее' по одной")
    print("  лишь прибыли - см. критерий задачи.")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--only", default=None)
    a = ap.parse_args(argv)

    if a.report:
        return report()

    todo = plan()
    if a.only:
        todo = [t for t in todo if t["run_id"] == a.only]
        if not todo:
            raise SystemExit(f"нет такого конфига: {a.only}")

    missing_cards = [t for t in todo if t["card_dir"] is None]
    if missing_cards:
        raise SystemExit("карточки не найдены: "
                         + ", ".join(t["run_id"] for t in missing_cards))
    left = sum(len(t["arms"]) for t in todo)
    print(f"конфигов {len(todo)}, плеч к счёту {left}", flush=True)
    for t in todo:
        print(f"  {t['symbol']} {t['run_id']}: плечи "
              f"{t['arms'] or 'все посчитаны'} (база считается вместе с ними)",
              flush=True)
    if a.plan:
        return 0

    log_path = os.path.join(ROOT, "logs", "t121_tp_tiers.log")
    t0 = time.time()
    step = 0
    for t in todo:
        if not t["arms"]:
            continue
        specs = [f"{name}={body}" for name, body in ARMS
                 if name in t["arms"]]
        step += len(specs)
        print(f"[{step}/{left}] плечи {specs and [s.split('=')[0] for s in specs]} "
              f"{t['symbol']} {t['run_id']} "
              f"(прошло {(time.time() - t0) / 60:.0f} мин)", flush=True)
        rc = _run(PY + ["scripts/config_ab.py", t["card_dir"], t["run_id"],
                        t["symbol"], "--deposit", DEPOSIT,
                        "--workers", str(a.workers),
                        "--arms", *specs,
                        "--out", ab_dir(t["symbol"], t["run_id"])], log_path)
        if rc != 0:
            print(f"    ОТКАЗ, код {rc} - конфиг пропущен", flush=True)
    print(f"\nсчёт кончен, {(time.time() - t0) / 60:.0f} мин\n", flush=True)
    return report()


if __name__ == "__main__":
    sys.exit(main())
