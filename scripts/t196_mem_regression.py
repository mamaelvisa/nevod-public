#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-196 п.3: бьёт ли АФФИННАЯ модель пика по тикам нынешний оценщик памяти.

ВОПРОС. Нынешняя калибровка (mem_calibration.CalibrationStore) считает
отношение peak/ticks у соседей и умножает его на тики запроса. У такой модели
НЕТ СВОБОДНОГО ЧЛЕНА, а у настоящего расхода есть постоянная часть - импорт,
пул, буферы, - которая не зависит от длины окна. Модель без базы обязана врать
в обе стороны в зависимости от того, длиннее запрос соседей или короче, и
именно это T-196 и намерил на двух окнах: est/peak 1.96 на 8.9M тиков и 0.60
на 24.5M.

ПОЧЕМУ НЕ ПОВТОРЯЕМ ЗАМЕР НА ДВУХ ОКНАХ. Два окна - это анекдот, а не проверка
модели: приёмка T-196 просит попадание в 0.9-1.3, и в такой коридор можно
попасть случайно. Здесь судится ВЕСЬ корпус собственных калибровок проекта
(139 595 строк после T-050), и метрика берётся та же, которой уже пользуется
scripts/mem_calibration_error.py, - медиана отношения И ДОЛЯ ЗАНИЖЕНИЙ. Доля
занижений тут главная: одно занижение загоняет ферму в своп (T-003, 14.08), а
завышение стоит лишь ширины.

ЧЕСТНОСТЬ ОЦЕНКИ. Модель обучается на ПОЛОВИНЕ корпуса и судится на другой
половине. Подгонка и проверка на одних и тех же строках показала бы победу
всегда - это не измерение, а тавтология. Деление по run_id (хеш), а не
случайное по строкам: строки одного прогона зависимы, и случайное деление
протащило бы соседа испытания в обучение.

ЗАПАС БЕРЁТСЯ ИЗ ОСТАТКОВ, А НЕ ИЗ ГОЛОВЫ. Аффинная модель предсказывает
СРЕДНЕЕ, а планировщику нужен потолок: множитель берётся как квантиль
отношения факт/предсказание на обучающей половине под заданную долю занижений.

    python -X utf8 scripts/t196_mem_regression.py
    python -X utf8 scripts/t196_mem_regression.py --target-under 0.10
    python -X utf8 scripts/t196_mem_regression.py --self-test
"""
from __future__ import annotations

import argparse
import os
import sys
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

DEFAULT_GLOBS = ["run_catalog/_queue/**/*.log", "logs/**/*.log"]


def quantile(xs: list, q: float) -> float:
    if not xs:
        return float("nan")
    s = sorted(xs)
    i = min(int(len(s) * q), len(s) - 1)
    return s[i]


def fit_affine(pts: list) -> tuple:
    """(a, b) методом наименьших квадратов для peak = a + b * ticks.

    Отказывается (возвращает None), когда тики почти не разбросаны: на узком
    диапазоне наклон неустойчив, и подогнанная база уедет куда угодно. Это тот
    же класс отказа, что scale-guard в mem_calibration - честное «нет
    подходящего опыта» вместо хорошо одетой догадки."""
    pts = [(t, p) for t, p in pts if t > 0 and p > 0]
    if len(pts) < 8:
        return None
    ts = [t for t, _ in pts]
    if max(ts) < 1.5 * min(ts):
        return None
    n = float(len(pts))
    st = sum(ts)
    sp = sum(p for _, p in pts)
    stt = sum(t * t for t in ts)
    stp = sum(t * p for t, p in pts)
    den = n * stt - st * st
    if den <= 0:
        return None
    b = (n * stp - st * sp) / den
    a = (sp - b * st) / n
    return a, b


def split_by_run(records: list) -> tuple:
    """Деление по прогону, а не по строке: строки одного run_id зависимы."""
    tr, te = [], []
    for r in records:
        key = getattr(r, "run_id", "") or ""
        (tr if zlib.crc32(key.encode("utf-8")) % 2 == 0 else te).append(r)
    return tr, te


def judge(pairs: list) -> dict:
    """pairs = [(оценка, факт)]. Медиана отношения и ДОЛЯ ЗАНИЖЕНИЙ."""
    rs = [e / p for e, p in pairs if p > 0]
    if not rs:
        return {}
    under = sum(1 for e, p in pairs if p > 0 and e < p) / float(len(rs))
    return {"n": len(rs), "медиана": quantile(rs, 0.5),
            "среднее": sum(rs) / len(rs), "занижений": under,
            "p10": quantile(rs, 0.10), "p90": quantile(rs, 0.90)}


def _row(name: str, s: dict) -> str:
    if not s:
        return "  %-32s (нечего судить)" % name
    return ("  %-32s строк %7d  медиана %5.2f  среднее %5.2f  "
            "занижений %5.1f%%  p10 %4.2f  p90 %5.2f"
            % (name, s["n"], s["медиана"], s["среднее"],
               s["занижений"] * 100.0, s["p10"], s["p90"]))


def run(globs: list, target_under: float) -> int:
    from mem_calibration_error import load
    recs = [r for r in load(globs)
            if r.peak_mb and r.peak_mb > 0 and r.tick_count and r.tick_count > 0]
    if not recs:
        print("ОТКАЗ: ни одной строки калибровки - судить не из чего")
        return 2
    print("=" * 72)
    print("T-196 п.3: АФФИННАЯ МОДЕЛЬ ПИКА ПРОТИВ НЫНЕШНЕГО ОЦЕНЩИКА")
    print("=" * 72)
    by_side = {}
    for r in recs:
        by_side.setdefault(r.where or "(до T-050)", []).append(r)

    for side in sorted(by_side):
        rows = by_side[side]
        tr, te = split_by_run(rows)
        print("\n-- %s: строк %d (обучение %d, проверка %d) --"
              % (side, len(rows), len(tr), len(te)))
        if len(tr) < 20 or len(te) < 20:
            print("  половин не хватает - пропускаю")
            continue
        cur = [(r.est_mb, r.peak_mb) for r in te if r.est_mb and r.est_mb > 0]
        print(_row("НЫНЕШНИЙ оценщик (из лога)", judge(cur)))
        ab = fit_affine([(r.tick_count, r.peak_mb) for r in tr])
        if ab is None:
            print("  аффинная модель ОТКАЗАЛАСЬ: разброс тиков слишком узок")
            continue
        a, b = ab
        print("  подгонка на обучении: пик = %.0f + %.1f МБ на млн тиков"
              % (a, b * 1e6))
        raw = [(a + b * r.tick_count, r.peak_mb) for r in te]
        print(_row("аффинная, БЕЗ запаса", judge(raw)))
        # запас из остатков обучения под заданную долю занижений
        res = [r.peak_mb / (a + b * r.tick_count) for r in tr
               if (a + b * r.tick_count) > 0]
        k = quantile(res, 1.0 - target_under)
        safe = [(k * (a + b * r.tick_count), r.peak_mb) for r in te]
        print("  множитель запаса из остатков обучения: x%.2f "
              "(квантиль %.0f%% отношения факт/предсказание)"
              % (k, (1.0 - target_under) * 100))
        print(_row("аффинная + запас (ПРЕДЛОЖЕНИЕ)", judge(safe)))
        cs, ss = judge(cur), judge(safe)
        if cs and ss:
            print("  ВЕРДИКТ ПО СТОРОНЕ: занижений %.1f%% -> %.1f%%, "
                  "медиана %.2f -> %.2f (ближе к 1.0 - %s)"
                  % (cs["занижений"] * 100, ss["занижений"] * 100,
                     cs["медиана"], ss["медиана"],
                     "предложение" if abs(ss["медиана"] - 1) < abs(cs["медиана"] - 1)
                     else "нынешний"))
    print("\nЧИТАТЬ ТАК: занижение загоняет машину в своп, завышение стоит только")
    print("ширины. Поэтому доля занижений - главный столбец, а медиана - второй.")
    return 0


def self_test() -> int:
    class R:
        def __init__(self, rid, t, p, e=None, w="remote"):
            self.run_id, self.tick_count, self.peak_mb = rid, t, p
            self.est_mb, self.where = e, w
    # истина с БАЗОЙ: пик = 400 + 50 МБ на млн тиков
    pts = [(t * 1_000_000, 400.0 + 50.0 * t) for t in (2, 4, 6, 8, 10, 14, 20, 25)]
    a, b = fit_affine(pts)
    assert abs(a - 400.0) < 1.0 and abs(b * 1e6 - 50.0) < 0.5, (a, b * 1e6)
    # МОДЕЛЬ БЕЗ БАЗЫ ВРЁТ В ОБЕ СТОРОНЫ - И ЭТА ПРОВЕРКА ПОЙМАЛА АВТОРА.
    # Направление ровно обратное тому, что кажется: отношение, снятое на
    # эталонном окне, ЗАНИЖАЕТ на окне КОРОЧЕ эталона (база не успевает
    # амортизироваться) и ЗАВЫШАЕТ на окне ДЛИННЕЕ. Значит пара чисел из
    # T-196 (est/peak 1.96 на 8.9M и 0.60 на 24.5M - завышение на коротком,
    # занижение на длинном) отсутствием базы НЕ объясняется: та пара - след
    # ПЛОСКОЙ оценки против растущего пика, а не модели без свободного члена.
    # Поэтому вердикт здесь берётся из корпуса, а не из механизма.
    ratio = (400.0 + 50.0 * 10) / 10.0        # отношение, снятое на 10M тиков
    assert ratio * 2 < 400.0 + 50.0 * 2, "на окне КОРОЧЕ эталона обязана ЗАНИЖАТЬ"
    assert ratio * 25 > 400.0 + 50.0 * 25, "на окне ДЛИННЕЕ эталона обязана ЗАВЫШАТЬ"
    # узкий разброс тиков - ОТКАЗ, а не шаткий наклон
    assert fit_affine([(1_000_000 + i, 500.0 + i) for i in range(20)]) is None
    # мало точек - тоже отказ
    assert fit_affine([(i * 1e6, 100.0 * i) for i in range(1, 5)]) is None
    # деление по прогону: строки одного run_id не разъезжаются по половинам
    recs = [R("run%d" % (i // 3), i * 1e6, 100.0 * i) for i in range(30)]
    tr, te = split_by_run(recs)
    assert len(tr) + len(te) == 30 and tr and te
    seen = {}
    for r in tr:
        seen[r.run_id] = "tr"
    for r in te:
        assert seen.get(r.run_id) != "tr", "прогон разъехался по половинам"
    # судья: занижение считается по ФАКТУ выше оценки
    j = judge([(80.0, 100.0), (120.0, 100.0), (100.0, 100.0), (50.0, 100.0)])
    assert j["n"] == 4 and abs(j["занижений"] - 0.5) < 1e-9, j
    assert abs(quantile([1, 2, 3, 4], 0.5) - 3) < 1e-9
    print("самопроверка t196_mem_regression: OK (аффинная подгонка достаёт базу "
          "400 и наклон 50; модель без базы доказано врёт в обе стороны; узкий "
          "разброс и малая выборка ОТКАЗЫВАЮТ; половины делятся по прогону, не "
          "по строке; занижение считается по факту выше оценки)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--logs", action="append", default=None)
    ap.add_argument("--target-under", type=float, default=0.10,
                    help="какую долю занижений считать допустимой (запас "
                         "берётся из остатков под неё)")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    return run(a.logs or DEFAULT_GLOBS, a.target_under)


if __name__ == "__main__":
    raise SystemExit(main())
