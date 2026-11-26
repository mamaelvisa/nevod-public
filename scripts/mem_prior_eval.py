# -*- coding: utf-8 -*-
"""Насколько занижает ПРИОР памяти на воркер, и чем его можно заменить (T-003).

ЗАЧЕМ. Тикет ставил `--mem-per-worker-mb 5161` при факте около 8400, и
14.08 это увело FARMNODE в своп. Цепь такая:

    walk_forward._window_gb -> fleet_policy.worker_gb_for_window(ticks)
        -> ticket["remote_mem_per_worker_mb"]
        -> admission (зажим леджера) И batch_runner (пол живой модели)

То есть приор считается ОДНОЙ формулой от числа тиков. Её собственная шапка
в fleet_policy.py это признаёт: «расход НЕ определяется одним числом тиков.
Худший замер выборки - 8318 МБ на окне в 13M тиков (золото), где обе формулы
обещают 1.3-1.7 ГБ».

Живые контуры действительно меряют факт и правят оценку вверх. Но у
batch_runner приор служит ПОЛОМ, а первый настоящий пик на тяжёлом окне
приходит через 10-30 минут - и всё это время допуск работает по заниженному
числу. Ровно в это окно машина и уходит в своп.

ЧТО СЧИТАЕТ ЭТОТ СКРИПТ. Прогоняет по РЕАЛЬНОЙ истории замеров проекта
(те же `[mem-calibration]` строки, что кормят CalibrationStore) три приора и
сравнивает их с фактическим пиком:

    формула      worker_gb_for_window(ticks) - что стоит сейчас
    история      высокий процентиль замеров ТОГО ЖЕ символа на сопоставимом
                 масштабе окна, leave-one-out
    гибрид       max(формула, история) - формула как страховка там, где
                 истории нет

Судим по ДОЛЕ ЗАНИЖЕНИЙ ГЛУБЖЕ 10%, а не по средней ошибке: приёмка T-003
сформулирована именно так, и по делу - перезаклад стоит ширины фермы, а
занижение стоит свопа, и это несимметрично.

    python -X utf8 scripts/mem_prior_eval.py
    python -X utf8 scripts/mem_prior_eval.py --symbol XAUUSD --percentile 95
"""
from __future__ import annotations

import argparse
import os
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.fleet_policy import worker_gb_for_window  # noqa: E402
from python_bridge.loadtest.mem_calibration import (  # noqa: E402
    load_from_logs_cached)

# Окна считаются «сопоставимого масштаба», если число тиков отличается не
# более чем во столько раз. То же значение, что у CalibrationStore's
# max_scale_ratio, и по той же причине: память на тик НЕ инвариантна к
# масштабу окна, и заимствовать отношение через большой разрыв нельзя.
SCALE_RATIO = 3.0
MIN_HISTORY = 3

# ЗАГРЯЗНЕНИЕ КОРПУСА, найдено 15.08 этим же скриптом и проверено по сырым
# логам. В драйвере, который гонит НЕСКОЛЬКО испытаний В ОДНОМ ПРОЦЕССЕ,
# peak_memory_mb - это high-water mark ПРОЦЕССА, а не испытания: значение
# монотонно не убывает через весь лог и повторяется у разных символов с
# разным числом тиков. В logs/pilot_community_sets.log ровно так: 1540.9
# у EURCAD и EURGBP, 1942.0 у четырёх символов, 8317.6 у пяти (от 12.7M до
# 35.9M тиков). Такая запись приписывает лёгкому символу след тяжёлого.
#
# Масштаб проверен по всем 1428 логам: затронут ОДИН файл, 20 строк из
# 27 453 (0.1%). Но именно в них лежит худшее значение всего корпуса, и
# докстринг fleet_policy.worker_gb_for_window цитирует его как «худший замер
# выборки - 8318 МБ на окне в 13M тиков (золото)». Отсев меняет вывод о
# формуле на противоположный - см. --keep-shared-peaks, чтобы увидеть разницу.
SHARED_PEAK_POISON = (1540.9, 1942.0, 8317.6)


def history_prior_mb(records, symbol: str, ticks: int, percentile: float,
                     exclude_idx: int | None = None) -> float | None:
    """Высокий процентиль ИЗМЕРЕННЫХ пиков того же символа и масштаба.

    leave-one-out: сама оцениваемая точка исключается, иначе приор «знал бы
    ответ» и оценка была бы враньём в свою пользу.
    """
    peaks = []
    for i, r in enumerate(records):
        if i == exclude_idx or r.symbol != symbol or r.tick_count <= 0:
            continue
        ratio = r.tick_count / ticks if ticks else 0.0
        if not (1.0 / SCALE_RATIO) <= ratio <= SCALE_RATIO:
            continue
        peaks.append(r.peak_memory_mb)
    if len(peaks) < MIN_HISTORY:
        return None
    peaks.sort()
    k = min(len(peaks) - 1, max(0, int(round(percentile / 100.0 * (len(peaks) - 1)))))
    return peaks[k]


def drop_shared_peaks(records):
    """Убрать замеры, где peak - это high-water mark ПРОЦЕССА, а не испытания.

    Признак структурный, а не список чисел: один и тот же пик С ТОЧНОСТЬЮ ДО
    ДЕСЯТОЙ МЕГАБАЙТА у РАЗНЫХ СИМВОЛОВ невозможен как независимое измерение.
    Именно РАЗНЫХ символов, и это проверено на данных: внутри одного символа
    повтор пика законен (тот же конфиг на том же окне, посчитанный дважды,
    честно даёт то же число - у золота обе записи 8317.6 стоят на одном и том
    же окне 35.9M тиков и по одному символу неразличимы). Подпись общего
    процесса видна только поперёк символов.

    Список SHARED_PEAK_POISON оставлен рядом как то, что было найдено
    поимённо, но фильтр ищет признак сам - чтобы новый такой лог отсеялся без
    правки константы.
    """
    bypeak = {}
    for r in records:
        bypeak.setdefault(round(r.peak_memory_mb, 1), set()).add(r.symbol)
    return [r for r in records
            if len(bypeak[round(r.peak_memory_mb, 1)]) <= 1]


def evaluate(records, percentile: float, symbol_filter: str | None = None) -> dict:
    rows = {}
    for i, r in enumerate(records):
        if symbol_filter and r.symbol != symbol_filter:
            continue
        if r.peak_memory_mb <= 0 or r.tick_count <= 0:
            continue
        formula = worker_gb_for_window(r.tick_count) * 1024.0
        hist = history_prior_mb(records, r.symbol, r.tick_count, percentile, i)
        hybrid = max(formula, hist) if hist is not None else formula
        rows.setdefault(r.symbol, []).append({
            "peak": r.peak_memory_mb,
            "формула": formula,
            "история": hist,
            "гибрид": hybrid,
        })
    return rows


def _stats(vals, key):
    """Доля занижений глубже 10% и худшее отношение приор/факт."""
    pairs = [(v[key], v["peak"]) for v in vals if v.get(key) is not None]
    if not pairs:
        return None
    ratios = [p / a for p, a in pairs]
    return {
        "N": len(ratios),
        "медиана": statistics.median(ratios),
        "заниж>10%": sum(1 for x in ratios if x < 0.90) / len(ratios),
        "худшее": min(ratios),
        "перезаклад медиана": statistics.median([x for x in ratios if x >= 1.0] or [float("nan")]),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--symbol", default=None, help="считать только по этому символу")
    ap.add_argument("--percentile", type=float, default=90.0,
                    help="процентиль исторических пиков для приора (по умолчанию 90)")
    ap.add_argument("--min-n", type=int, default=5,
                    help="символы с меньшим числом замеров не печатать")
    ap.add_argument("--keep-shared-peaks", action="store_true",
                    help="НЕ отсеивать замеры, где пик общий у разных окон "
                         "(показать, как выглядел корпус до находки 15.08)")
    a = ap.parse_args(argv)

    store = load_from_logs_cached("**/*.log", "run_catalog/*/*.json")
    records = store.records
    print(f"замеров в истории: {len(records)}")
    if not records:
        print("истории нет - сравнивать не с чем")
        return 2
    if not a.keep_shared_peaks:
        before = len(records)
        records = drop_shared_peaks(records)
        if before != len(records):
            print(f"отсеяно замеров с ОБЩИМ пиком у разных окон: "
                  f"{before - len(records)} - это high-water mark процесса, "
                  f"а не испытания (--keep-shared-peaks покажет их)")

    rows = evaluate(records, a.percentile, a.symbol)
    print(f"\nприор истории = p{a.percentile:.0f} замеров того же символа "
          f"в пределах масштаба x{SCALE_RATIO:.0f}, leave-one-out\n")
    head = (f"{'символ':9} {'N':>5} | "
            f"{'формула: заниж>10%':>19} {'худшее':>8} | "
            f"{'история: заниж>10%':>19} {'худшее':>8} | "
            f"{'гибрид: заниж>10%':>18} {'худшее':>8}")
    print(head)
    print("-" * len(head))
    totals = {k: [] for k in ("формула", "история", "гибрид")}
    for sym, vals in sorted(rows.items(), key=lambda kv: -len(kv[1])):
        if len(vals) < a.min_n:
            continue
        line = f"{sym:9} {len(vals):>5} |"
        for key in ("формула", "история", "гибрид"):
            s = _stats(vals, key)
            if s is None:
                line += f" {'нет истории':>19} {'-':>8} |"
                continue
            line += f" {100 * s['заниж>10%']:>18.1f}% {s['худшее']:>8.2f} |"
            totals[key].extend([(v[key], v["peak"]) for v in vals
                                if v.get(key) is not None])
        print(line.rstrip("|"))

    print("\nПО ВСЕЙ ВЫБОРКЕ:")
    for key in ("формула", "история", "гибрид"):
        pairs = totals[key]
        if not pairs:
            continue
        ratios = [p / act for p, act in pairs]
        under = sum(1 for x in ratios if x < 0.90) / len(ratios)
        over = statistics.median(ratios)
        print(f"  {key:9} N={len(ratios):>5}  занижений глубже 10%: "
              f"{100 * under:>5.1f}%  медиана приор/факт {over:>5.2f}  "
              f"худшее {min(ratios):.2f}")
    print("\nЧитать так: занижение стоит СВОПА (часы простоя фермы), перезаклад "
          "стоит ШИРИНЫ.\nОни несимметричны, поэтому приёмка T-003 названа по "
          "доле занижений, а не по средней ошибке.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
