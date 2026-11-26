# -*- coding: utf-8 -*-
"""T-118: ПАРНОЕ сравнение старой и новой целевой функции на одном символе.

ЗАЧЕМ ОТДЕЛЬНЫЙ СКРИПТ, А НЕ ДВЕ КОМАНДЫ РУКАМИ. Сравнение честно ровно
настолько, насколько совпадают ВСЕ прочие поля: окна, число испытаний, зерно,
депозит, перебор лестницы, направление. Набранные руками две команды
расходятся ровно в том поле, про которое потом никто не вспомнит - и
получается сравнение двух разных опытов. Здесь оба плеча строятся из ОДНОГО
списка аргументов, и отличается у них ровно одно значение.

ЧТО УЖЕ ИЗМЕРЕНО ЭТИМ СПОСОБОМ (21.08, EURCAD, шесть фолдов):

    wf_efficiency_median   0.180 (новая)  против  0.374 (старая)
    прибыльных OOS-фолдов    5 из 6       против    6 из 6
    champion_sum           4369.07        против  7215.12
    ensemble_worst          -951.10       против   +534.74

Против шумового пола T-072 (0.21-0.34 на шести фолдах) новая метрика НИЖЕ
пола, старая ВЫШЕ. То есть смена целевой функции 15.08 - регрессия.

ОГОВОРКА, РАДИ КОТОРОЙ СКРИПТ И НАПИСАН: это был ОДИН символ и ОДНА реплика.
Знак может быть свойством EURCAD, а не метрики. Прогон на втором символе -
единственное, что отличает «измерено» от «показалось».

ПОСЛЕДОВАТЕЛЬНО, А НЕ ПАРАЛЛЕЛЬНО. Очередь односслотовая, и два драйвера
walk-forward, запущенные разом, будут чередовать свои фолды в ней, растягивая
оба. Второе плечо стартует после первого.

    python -X utf8 scripts/t118_paired_objective.py AUDUSD
    python -X utf8 scripts/t118_paired_objective.py AUDUSD --plan
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = [sys.executable, "-X", "utf8", "-u"]

#: Метрика ДО 15.08. Новое плечо не называет метрику вовсе - оно берёт
#: умолчание супервизора, то есть ровно то, чем лаборатория судит сегодня.
OLD_OBJECTIVE = "equity_recovery_factor"

#: Общие поля обоих плеч. Разойтись им нельзя: сравнение держится на том, что
#: отличается РОВНО одно значение. Числа те же, что у прогона EURCAD 16.08,
#: чтобы новый символ был сравним и с ним.
COMMON = ["--is-months", "18", "--oos-months", "6", "--top", "5",
          "--n-trials", "250", "--deposit", "10000", "--seed", "42"]

DATE_FROM = "2022-01-01"
DATE_TO = "2026-07-01"


#: МИНИ - ПРОВЕРКА ПРОТОКОЛА, А НЕ ЗАМЕР, и перепутать их нельзя: один фолд,
#: восемь испытаний, отдельные каталоги с суффиксом _MINI. Проверяется ровно
#: то, что в этом скрипте НОВОГО: доезжает ли флаг метрики до тикета, идут ли
#: плечи последовательно, не пропускается ли второе молча.
MINI = ["--is-months", "18", "--oos-months", "6", "--top", "2",
        "--n-trials", "8", "--deposit", "10000", "--seed", "42"]
MINI_TO = "2024-01-01"


def arms(symbol: str, mini: bool = False) -> list:
    sfx = "_MINI" if mini else ""
    return [
        ("new", os.path.join("run_catalog", f"WF_{symbol}_NEWOBJ{sfx}"), []),
        ("old", os.path.join("run_catalog", f"WF_{symbol}_OLDOBJ{sfx}"),
         ["--objective", OLD_OBJECTIVE]),
    ]


def argv_for(symbol: str, out_dir: str, extra: list,
             mini: bool = False) -> list:
    return PY + [os.path.join("scripts", "walk_forward.py"), symbol,
                 DATE_FROM, MINI_TO if mini else DATE_TO,
                 "--out-dir", out_dir] + (MINI if mini else COMMON) + extra


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("symbol")
    ap.add_argument("--plan", action="store_true",
                    help="показать команды и выйти, ничего не считая")
    ap.add_argument("--mini", action="store_true",
                    help="ПРОВЕРКА ПРОТОКОЛА: один фолд, 8 испытаний, "
                         "отдельные каталоги _MINI. Не замер")
    a = ap.parse_args(argv)
    sym = a.symbol.upper()

    plan = [(name, out, argv_for(sym, out, extra, a.mini))
            for name, out, extra in arms(sym, a.mini)]
    for name, out, cmd in plan:
        print(f"[{name}] {' '.join(cmd)}", flush=True)
    if a.plan:
        return 0

    t0 = time.time()
    for name, out, cmd in plan:
        done = os.path.join(ROOT, out, "wf_state.json")
        if os.path.exists(done):
            # ГОТОВОЕ НЕ ПЕРЕСЧИТЫВАЕТСЯ, но и НЕ ПОДСТАВЛЯЕТСЯ молча: если
            # каталог уже есть, скрипт говорит об этом вслух. Подставить
            # чужой прогон в парное сравнение - это ровно тот способ
            # получить разницу между ядрами вместо разницы между метриками.
            print(f"[{name}] каталог {out} УЖЕ ЕСТЬ - плечо пропущено. "
                  f"Если оно от другого ядра или других полей, удалите его "
                  f"вручную: сравнение этого не проверяет.", flush=True)
            continue
        log = os.path.join(ROOT, "logs", f"t118_{sym}_{name}.log")
        print(f"[{name}] старт, лог {log} "
              f"(прошло {(time.time() - t0) / 60:.0f} мин)", flush=True)
        with open(log, "a", encoding="utf-8") as fh:
            rc = subprocess.run(cmd, cwd=ROOT, stdout=fh,
                                stderr=subprocess.STDOUT).returncode
        print(f"[{name}] код возврата {rc}, "
              f"прошло {(time.time() - t0) / 60:.0f} мин", flush=True)
        if rc != 0:
            print(f"[{name}] ОТКАЗ - второе плечо не запускается: половина "
                  f"пары бесполезна, а машина нужна другим.", flush=True)
            return rc

    print(f"\nоба плеча готовы, {(time.time() - t0) / 60:.0f} мин", flush=True)
    for name, out, _cmd in plan:
        print(f"  {name}: {out}/wf_state.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
