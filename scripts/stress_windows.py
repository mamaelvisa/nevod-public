# -*- coding: utf-8 -*-
"""Опасные окна ПО ДАННЫМ, а не по памяти о новостях.

ЗАЧЕМ. joint_tail_census показал (08.08.2026), что окно 2024-06..2024-09
забрало 4 ноги корзины из 5 и -11483, а у CADJPY один этот квартал (-8836)
перечеркнул девять остальных (+4768). Пока такое окно опознаётся задним
числом и по названию события, оно бесполезно: набор, отобранный на девяти
спокойных кварталах, будет выглядеть отличным ровно до десятого.

Вопрос, на который отвечает этот инструмент: можно ли было узнать заранее,
что квартал опасен, НЕ зная его результата? Если да, «пережил ли набор
опасные окна» становится воротами приёмки, а не задним умом.

ЧТО СЧИТАЕТСЯ, по H1-барам из кэша (тики для этого не нужны, а стоят на
порядки дороже). Для каждой пары символ-квартал:
    ВОЛА        среднеквадратичная часовая доходность, годовая, в процентах;
    ХОД         наибольшее движение цены в одну сторону внутри квартала
                (для сетки это и есть смертельная величина: не дёрганье, а
                НАПРАВЛЕННЫЙ уход, против которого набирается мартингейл);
    ГЭП         наибольший разрыв между закрытием и следующим открытием.
Затем каждая величина переводится в РАНГ внутри своего символа: сравнивать
надо квартал с кварталами того же инструмента, а не золото с евро.

ПРОВЕРКА, а не декларация: сопоставляем ранг опасности с фактическим
результатом OOS из wf_state. Если убыточные кварталы систематически стоят
в верхних рангах, признак работает; если нет - инструмент честно об этом
скажет, и гипотеза закрыта отрицательно.

  python -X utf8 scripts/stress_windows.py
  python -X utf8 scripts/stress_windows.py --symbols GBPUSD CADJPY
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
CACHE = os.path.join(ROOT, "tick_cache")
CATALOG = os.path.join(ROOT, "run_catalog")


def _h1_paths(symbol: str) -> list[str]:
    """H1-файлы символа от самого широкого к узкому.

    Список, а не один файл: самый широкий может оказаться битым (в кэше
    такой нашёлся - GBPUSD_H1_2022-05-15_2026-07-21), и тогда молчаливое
    возвращение None выкинуло бы символ из анализа целиком. Один
    повреждённый файл не должен стирать историю, которая рядом цела.
    """
    out = []
    for p in glob.glob(os.path.join(CACHE, f"{symbol}_H1_*_rates.parquet")):
        m = re.search(r"_H1_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})_", p)
        if not m:
            continue
        span = (int(m.group(2)[:4]) * 12 + int(m.group(2)[5:7])) - \
               (int(m.group(1)[:4]) * 12 + int(m.group(1)[5:7]))
        out.append((span, p))
    return [p for _, p in sorted(out, reverse=True)]


def _load_h1(symbol: str):
    """H1-бары символа, или None. Битый parquet НЕ роняет разбор и не
    выкидывает символ: он называется вслух, и берётся следующий по ширине.
    Повреждение в кэше - находка, которую надо чинить (tick_doctor), а не
    повод потерять символ."""
    import pandas as pd
    df = None
    for p in _h1_paths(symbol):
        try:
            df = pd.read_parquet(p, columns=["time", "open", "high", "low", "close"])
            break
        except Exception as e:                               # noqa: BLE001
            print(f"   ПОВРЕЖДЁН: {os.path.basename(p)} - {str(e)[:60]}")
            continue
    if df is None or df.empty:
        return None
    df["dt"] = pd.to_datetime(df["time"], unit="s", utc=True)
    df = df.sort_values("dt").reset_index(drop=True)
    df["ret"] = df["close"].pct_change()
    # разрыв между сессиями: закрытие -> следующее открытие
    df["gap"] = (df["open"] - df["close"].shift(1)).abs() / df["close"].shift(1)
    return df


def measure(df, start: str, end: str) -> dict | None:
    """Опасность ОДНОГО окна - ровно того, на котором считался фолд.

    Окна walk-forward НЕ календарные кварталы: они начинаются 1 декабря,
    марта, июня и сентября. Разница не косметическая - разворот керри-трейда
    по иене (повышение ставки 31.07.2024, риск-офф 05.08) лежит в окне
    «июнь-август», а календарный разбор отнёс бы его к апрелю-июню, то есть
    приписал бы опасность СОСЕДНЕМУ окну и дал заведомо ложный вывод.
    """
    import numpy as np
    import pandas as pd
    g = df[(df["dt"] >= pd.Timestamp(start, tz="UTC")) &
           (df["dt"] < pd.Timestamp(end, tz="UTC"))]
    if len(g) < 200:
        return None
    r = g["ret"].dropna()
    c = g["close"].to_numpy()
    # НАПРАВЛЕННЫЙ ход: худший заход от максимума вниз и от минимума вверх.
    # Сетка умирает не от размаха, а от того, что цена уходит и не
    # возвращается - против такого ухода и набирается мартингейл.
    run_dn = float((1 - c / np.maximum.accumulate(c)).max() * 100)
    run_up = float((c / np.minimum.accumulate(c) - 1).max() * 100)
    return {
        "vol": float(r.std() * math.sqrt(24 * 252) * 100) if len(r) > 10 else 0.0,
        "run": max(run_dn, run_up),
        "gap": float(g["gap"].max() * 100) if g["gap"].notna().any() else 0.0,
    }


def rolling_windows(df, anchor: str, months: int = 3) -> list[tuple[str, str]]:
    """Окна той же длины, шага И ФАЗЫ, что у фолдов.

    Фаза - не мелочь. Фолды идут с 1 декабря, марта, июня и сентября; сетка,
    начатая от первого бара в кэше (1 мая), даёт окна, ни одно из которых не
    совпадает с фолдом, и сопоставлять становится нечего. Поэтому сетка
    строится ОТ реального начала фолда назад и вперёд.
    """
    import pandas as pd
    if df is None or df.empty:
        return []
    lo, hi = df["dt"].iloc[0], df["dt"].iloc[-1]
    cur = pd.Timestamp(anchor, tz="UTC")
    while cur > lo:                                  # отступаем до начала данных
        cur -= pd.DateOffset(months=months)
    out = []
    while cur < hi:
        nxt = cur + pd.DateOffset(months=months)
        if cur >= lo:
            out.append((str(cur.date()), str(nxt.date())))
        cur = nxt
    return out


def oos_results() -> dict[tuple[str, str, str], float]:
    """(символ, начало окна, конец окна) -> СРЕДНИЙ net_liq чемпиона.

    Средний, а не суммарный. По одному символу и окну бывает несколько
    прогонов (T13_CADJPY и T13R_CADJPY, WF_*_KOPILKA и WF_*_WIDE), и первая
    версия их СКЛАДЫВАЛА - отчего худшее окно показывало -17957 при том, что
    худший настоящий фолд в данных -8836. Сумма прогонов одного инструмента
    не портфель, а один и тот же инструмент, посчитанный дважды: она раздувает
    величины и даёт лишний вес символам, которые мы просто чаще гоняли.
    Среднее отвечает на нужный вопрос - «каков типичный результат этого
    символа в этом окне».
    """
    acc: dict[tuple[str, str, str], list] = {}
    for p in glob.glob(os.path.join(CATALOG, "*", "wf_state.json")):
        name = os.path.basename(os.path.dirname(p))
        m = re.search(r"_([A-Z]{6})$", name)
        if not m:
            continue
        sym = m.group(1)
        try:
            raw = open(p, "rb").read()
            if not raw.strip(b"\x00 \t\r\n"):
                continue
            d = json.loads(raw.decode("utf-8"))
        except Exception:                                    # noqa: BLE001
            continue
        for v in (d.get("folds") or {}).values():
            oos, rows = v.get("oos") or [], v.get("oos_rows") or []
            if len(oos) != 2 or not rows:
                continue
            top = (v.get("is_top") or [{}])[0].get("run_id")
            r = next((x for x in rows if x.get("run_id") == top), None) or rows[0]
            val = r.get("oos_net_liq")
            if val is None:
                continue
            k = (sym, oos[0][:10], oos[1][:10])
            acc.setdefault(k, []).append(float(val))
    return {k: sum(v) / len(v) for k, v in acc.items()}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", nargs="*", default=None)
    a = ap.parse_args()

    res = oos_results()
    syms = a.symbols or sorted({s for s, _, _ in res})
    if not syms:
        raise SystemExit("нет завершённых прогонов, не с чем сопоставлять")

    total = []
    for sym in syms:
        print(f"\n=== {sym} ===")
        df = _load_h1(sym)
        if df is None:
            print("   нет пригодной H1-истории в кэше")
            continue
        # Ранг считается среди ВСЕХ окон той же длины, а не только тех, на
        # которых был фолд: иначе «самый опасный» означало бы лишь «самый
        # опасный из немногих, что мы успели посчитать».
        starts = sorted(s for sy, s, _ in res if sy == sym)
        if not starts:
            print("   нет завершённых фолдов по этому символу")
            continue
        wins = {}
        for s, e in rolling_windows(df, anchor=starts[0]):
            m = measure(df, s, e)
            if m:
                wins[(s, e)] = m
        if not wins:
            print("   слишком мало баров")
            continue
        order = sorted(wins, key=lambda k: wins[k]["run"], reverse=True)
        rank = {k: i + 1 for i, k in enumerate(order)}

        print(f"{'окно':<24} {'вола %':>8} {'ход %':>8} {'гэп %':>7} "
              f"{'ранг':>5} {'OOS net_liq':>12}")
        for k in sorted(wins):
            v = wins[k]
            got = res.get((sym, k[0], k[1]))
            s = f"{got:+12.0f}" if got is not None else f"{'-':>12}"
            mark = ""
            if got is not None:
                total.append((rank[k], got, len(wins), sym, k))
                if got < 0 and rank[k] <= max(2, len(wins) // 4):
                    mark = "  <-- убыток В ОПАСНОМ окне"
            print(f"{k[0]}..{k[1]:<12} {v['vol']:>8.1f} {v['run']:>8.2f} "
                  f"{v['gap']:>7.3f} {rank[k]:>5} {s}{mark}")

    print("\n" + "=" * 66)
    if not total:
        print("не нашлось кварталов, где есть и цена, и результат.")
        return 0

    losers = [(r, n) for r, g, n, _, _ in total if g < 0]
    winners = [(r, n) for r, g, n, _, _ in total if g >= 0]
    if not losers or not winners:
        print("все кварталы одного знака - сравнивать не с чем.")
        return 0

    # нормированный ранг: 0 = самый опасный, 1 = самый спокойный
    lz = sum(( r - 1) / (n - 1) for r, n in losers) / len(losers)
    wz = sum((r - 1) / (n - 1) for r, n in winners) / len(winners)
    print(f"убыточных окон: {len(losers)}, прибыльных: {len(winners)}")
    print(f"средний нормированный ранг опасности (0 = опаснейший):")
    print(f"   у УБЫТОЧНЫХ   {lz:.2f}")
    print(f"   у ПРИБЫЛЬНЫХ  {wz:.2f}")

    # ПЕРЕСТАНОВОЧНЫЙ ТЕСТ. Шесть убыточных окон против двадцати девяти -
    # это мало, и разница средних такого размера легко возникает случайно.
    # В этом проекте уже дважды объявляли эффект, оказавшийся шумом отбора,
    # поэтому число без p-значения тут просто не считается результатом.
    # Перемешиваем ВНУТРИ СИМВОЛА, а не в общей куче. Одно и то же
    # календарное окно попадает в выборку по разу на каждый символ, а
    # joint_tail_census только что показал, что в опасном окне ноги уходят
    # в минус ВМЕСТЕ. Значит наблюдения не обмениваемы между символами, и
    # наивная перестановка занизила бы p, приняв одно событие за пять.
    # Стратифицированный вариант рвёт только связку «опасность-результат»
    # внутри символа и сохраняет межсимвольную зависимость нетронутой.
    import random
    by_sym: dict[str, list[tuple[float, float]]] = {}
    for r, g, n, sym, _k in total:
        by_sym.setdefault(sym, []).append(((r - 1) / (n - 1), g))
    obs = wz - lz
    rnd = random.Random(20260808)
    TRIALS = 20000
    ge = 0
    for _ in range(TRIALS):
        ls, ws = [], []
        for vals in by_sym.values():
            ranks = [z for z, _ in vals]
            rnd.shuffle(ranks)
            for z, (_, g) in zip(ranks, vals):
                (ls if g < 0 else ws).append(z)
        if not ls or not ws:
            continue
        if (sum(ws) / len(ws) - sum(ls) / len(ls)) >= obs:
            ge += 1
    p = (ge + 1) / (TRIALS + 1)
    print(f"\nперестановочный тест, стратифицированный по символу "
          f"({TRIALS} перемешиваний): p = {p:.3f}")

    # РАЗМЕР ЭФФЕКТА. p-значение отвечает «эффект есть?», а решение
    # принимают по «насколько он велик?». Эти два вопроса путают постоянно:
    # признак может быть безупречно значимым и при этом двигать деньги на
    # величину, ради которой не стоит городить ворота приёмки.
    thirds = sorted(total, key=lambda t: (t[0] - 1) / (t[2] - 1))
    k = max(1, len(thirds) // 3)
    dang = [g for _r, g, _n, _s, _k in thirds[:k]]
    calm = [g for _r, g, _n, _s, _k in thirds[-k:]]
    print(f"\nРАЗМЕР ЭФФЕКТА (треть самых опасных окон против трети самых спокойных):")
    print(f"   опасные  n={len(dang):<3} средний net_liq {sum(dang) / len(dang):+9.0f}"
          f"   сумма {sum(dang):+9.0f}   худший {min(dang):+8.0f}")
    print(f"   спокойные n={len(calm):<3} средний net_liq {sum(calm) / len(calm):+9.0f}"
          f"   сумма {sum(calm):+9.0f}   худший {min(calm):+8.0f}")
    d_bad = sum(1 for g in dang if g < 0)
    c_bad = sum(1 for g in calm if g < 0)
    print(f"   убыточных окон: в опасной трети {d_bad}/{len(dang)}, "
          f"в спокойной {c_bad}/{len(calm)}")
    if p >= 0.05:
        print("НЕ ЗНАЧИМО. Разница такого размера возникает случайно чаще чем")
        print("в 5% случаев - на этих данных признак в ворота приёмки ставить")
        print("НЕЛЬЗЯ, сколь бы правдоподобно он ни выглядел. Нужны ещё")
        print("завершённые фолды, особенно убыточные.")
        return 0
    print()
    if lz < wz - 0.10:
        print("ПРИЗНАК РАБОТАЕТ: убыточные кварталы систематически стоят ближе")
        print("к опасному краю по НАПРАВЛЕННОМУ ходу цены, и этот ход известен")
        print("до всякого прогона движка. Значит «пережил ли набор опасные")
        print("окна» можно спрашивать ЗАРАНЕЕ - это ворота приёмки, а не")
        print("задний ум.")
    elif lz > wz + 0.10:
        print("ПРИЗНАК ПЕРЕВЁРНУТ: убытки приходят в СПОКОЙНЫХ кварталах.")
        print("Это тоже содержательно - значит губит не движение цены, и")
        print("искать причину надо в другом (боковик, свопы, стоимость сетки).")
    else:
        print("ПРИЗНАКА НЕТ: направленный ход цены не отделяет убыточные")
        print("кварталы от прибыльных. Гипотеза «опасность окна видна заранее")
        print("по цене» на этих данных НЕ подтверждается - и в ворота приёмки")
        print("этот признак ставить нельзя.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
