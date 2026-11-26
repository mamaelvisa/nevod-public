# -*- coding: utf-8 -*-
"""Danger profile around macro events (user 2026-08-02: how WIDE should a
news pause be? Their manual prior: stop 2-3 days before FOMC and as long
after — tiny sample, needs a base).

Layer-1 evidence (statistical, no backtests): pool ALL events in the
covered calendar (FOMC 2022-06..2026-01, NFP monthly) and profile, by
signed day-offset from the event:
  - daily realized range (% of price) — the raw turbulence measure;
  - adverse-swing START rate (0.5%-zigzag) per day;
  - monster (>2%) swing-start rate per day.
Baseline = days farther than +-7d from any modeled event. The profile's
elevated-offset span IS the empirically supported pause width; the causal
cost side (missed profit vs saved blowups) is Layer 2 — the pause-width
backtest sweep (scripts/xau_news_pause.py, TODO).

  python -X utf8 scripts/news_profile.py [--symbol XAUUSD]
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from python_bridge import adverse_runs, news_windows, tick_cache  # noqa: E402

D_FROM = datetime(2022, 6, 1)
# ЧЕСТНЫЙ КОНЕЦ КАЛЕНДАРЯ БЕРЁТСЯ ИЗ МОДУЛЯ, А НЕ ИЗ КОНСТАНТЫ. Раньше здесь
# стояло 2026-01-31 - дата, верная в день написания и протухшая 03.08, когда
# news_windows получил выверенный официальный календарь ФРС до декабря 2026.
# Прибор молча резал события по старой границе и терял их. Число, списанное с
# другого источника, обязано БРАТЬСЯ у него, а не копироваться.
D_CUT = datetime(news_windows.FOMC_COVERAGE_END.year,
                 news_windows.FOMC_COVERAGE_END.month,
                 news_windows.FOMC_COVERAGE_END.day)
SPAN = 7                        # profile +-SPAN days


def day_offsets(days: np.ndarray, event_days: np.ndarray, with_which=False):
    """Signed offset (in days) from each day to the NEAREST event day,
    clipped outside +-SPAN to SPAN+1 (baseline bucket). With with_which,
    also returns WHICH event each day was attributed to - needed for the
    concentration column (see below)."""
    out = np.full(len(days), SPAN + 1, dtype=np.int64)
    which = np.full(len(days), -1, dtype=np.int64)
    for i, ev in enumerate(event_days):
        d = (days - ev).astype("timedelta64[D]").astype(np.int64)
        pick = np.abs(d) < np.abs(out)
        out[pick] = d[pick]
        which[pick] = i
    return (out, which) if with_which else out


def profile(symbol: str, d_to: datetime, events: str = "auto") -> list:
    """Профиль опасности символа по каждому запрошенному календарю.

    Возвращает [(label, n_events, base, rows)], где base это
    (med_rng, swings_per_day, monsters_per_day) на ФОНОВЫХ днях, а rows -
    список словарей по смещениям. Вынесено из main() 03.09, чтобы сводная
    таблица по символам собиралась ВЫЗОВОМ, а не разбором печати этого же
    прибора: парсить собственный вывод значит завести второй формат, который
    разойдётся с первым при первой же правке колонок.
    """
    times, high, low = adverse_runs.load_minute_series(symbol, D_FROM, d_to)
    keep = times <= np.datetime64(min(D_CUT, d_to))
    times, high, low = times[keep], high[keep], low[keep]

    days = times.astype("datetime64[D]")
    keys = days.view("i8")
    starts = np.flatnonzero(np.r_[True, keys[1:] != keys[:-1]])
    day_list = days[starts]
    d_high = np.maximum.reduceat(high, starts)
    d_low = np.minimum.reduceat(low, starts)
    d_rng = (d_high - d_low) / ((d_high + d_low) / 2) * 100.0

    swings = adverse_runs.zigzag(times, np.log(high), np.log(low), 0.005)
    sw_days = np.array([s.start_time for s in swings]).astype("datetime64[D]")
    sw_ext = np.array([(np.exp(s.extent) - 1) * 100 for s in swings])

    # ГРАНИЦА КАЛЕНДАРЯ У КАЖДОГО БАНКА СВОЯ, И СПРАШИВАТЬ ЕЁ НАДО У МОДУЛЯ
    # ПО ИМЕНИ. Один и тот же класс ошибки поймал этот файл ТРИЖДЫ за сутки:
    # сперва одна дата стояла строкой ДВАЖДЫ (правка первой копии подняла NFP
    # с 44 событий до 55, а FOMC остался на 30, пока не нашлась вторая); потом
    # список границ был захардкожен на три банка, календарей стало семь - и
    # матрица упала KeyError на ДВЕНАДЦАТИ символах из четырнадцати.
    # Отсюда правило: не перечислять то, что можно спросить.
    ends = {k: getattr(news_windows, k + "_COVERAGE_END")
            for k in news_windows.BANK_DATES
            if hasattr(news_windows, k + "_COVERAGE_END")}
    if events == "auto":
        want = list(news_windows.SYMBOL_BANKS.get(symbol, ("FOMC",))) + ["NFP"]
    else:
        want = [x.strip().upper() for x in events.split(",") if x.strip()]
    series = []
    for name in want:
        if name == "NFP":
            cut = min(D_CUT, d_to)
            series.append(("NFP", [str(d) for d in news_windows.nfp_dates(2022, 2026)
                                   if D_FROM <= datetime(d.year, d.month, d.day) <= cut]))
            continue
        dates = news_windows.BANK_DATES.get(name)
        if dates is None:
            print(f"[news_profile] неизвестный календарь {name!r} - пропускаю")
            continue
        e = ends[name]
        cut = min(datetime(e.year, e.month, e.day), d_to)
        series.append((name, [d for d in dates
                              if D_FROM <= datetime.strptime(d, "%Y-%m-%d") <= cut]))

    out = []
    for label, ev_iso in series:
        ev_days = np.array(ev_iso, dtype="datetime64[D]")
        off_day = day_offsets(day_list, ev_days)
        off_sw, which_sw = day_offsets(sw_days, ev_days, with_which=True)

        base_mask = off_day > SPAN
        base_rng = float(np.median(d_rng[base_mask]))
        base_days = int(base_mask.sum())
        base_sw = float((off_sw > SPAN).sum() / max(base_days, 1))
        base_mon = float(((off_sw > SPAN) & (sw_ext > 2)).sum() / max(base_days, 1))

        rows = []
        for off in range(-SPAN, SPAN + 1):
            m = off_day == off
            n = int(m.sum())
            if n == 0:
                continue
            mon_mask = (off_sw == off) & (sw_ext > 2)
            ev_ids = which_sw[mon_mask]
            if len(ev_ids):
                counts = np.bincount(ev_ids[ev_ids >= 0])
                mon_ev = int((counts > 0).sum())
                top = 100.0 * counts.max() / len(ev_ids)
            else:
                mon_ev, top = 0, 0.0
            rows.append({"off": off, "n": n,
                         "rng": float(np.median(d_rng[m])),
                         "sw": float((off_sw == off).sum() / n),
                         "mon": float(mon_mask.sum() / n),
                         "mon_ev": mon_ev, "top": top})
        out.append((label, len(ev_days), (base_rng, base_sw, base_mon), rows))
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--symbol", default="XAUUSD")
    # КОНЕЦ ЛЕНТЫ - АРГУМЕНТ, А НЕ КОНСТАНТА. Жёсткое 2026-07-28 роняло прибор
    # на КАЖДОМ символе, чей кэш кончается раньше (GBPJPY: 2026-07-15) -
    # CacheMiss вместо профиля, то есть вопрос "а как на кроссах" не мог быть
    # задан вовсе.
    ap.add_argument("--to", default="2026-07-28",
                    help="конец ленты, ГГГГ-ММ-ДД (по умолчанию 2026-07-28)")
    # T-205: РЕГИОНАЛЬНЫЕ ЦБ. До 03.09 прибор знал только ФРС и NFP, то есть
    # вопрос "а Банк Англии для GBPJPY" нельзя было задать вовсе. `auto`
    # берёт банки символа из news_windows.SYMBOL_BANKS плюс NFP.
    ap.add_argument("--events", default="auto",
                    help="FOMC,NFP,BOE,BOJ через запятую, либо auto")
    args = ap.parse_args()

    d_to = datetime.strptime(args.to, "%Y-%m-%d")
    for label, n_ev, base, rows in profile(args.symbol, d_to, args.events):
        base_rng, base_sw, base_mon = base
        print()
        print(f"=== {label}: {n_ev} events | baseline: median day-range "
              f"{base_rng:.2f}%, swings/day {base_sw:.2f}, monsters/day {base_mon:.3f} ===")
        # КОЛОНКИ КОНЦЕНТРАЦИИ (03.09) - БЕЗ НИХ ТАБЛИЦА ВРЁТ ЧИТАТЕЛЮ.
        # Смещение +5 показывало чудовищные свинги x6.27 у GBPJPY, x4.87 у
        # GBPCHF и x2.52 у CADJPY - выглядело как календарный эффект сильнее
        # самого заседания. На деле это ДВА кризисных понедельника, случайно
        # легших на +5: 26.09.2022 (обвал фунта после мини-бюджета) и
        # 05.08.2024 (раскрутка иеновой керри-торговли). У GBPJPY вклад дали
        # 4 заседания из 33, у GBPCHF - ОДНО. При хвосте alpha~1.35 горстка
        # эпизодов рисует любой подъём, и в таблице это ничем не выдавало
        # себя. `mon_ev` - сколько РАЗНЫХ событий дали хоть один чудовищный
        # свинг на этом смещении; `top%` - доля свингов от одного крупнейшего
        # события. mon_ev 1-2 или top% выше ~50 значит "эпизод", а не эффект.
        print(f"{'offset_d':>8} {'ndays':>6} {'med_rng%':>9} {'rng_lift':>8} "
              f"{'swings/d':>9} {'sw_lift':>8} {'mon/d':>7} {'mon_lift':>8} "
              f"{'mon_ev':>7} {'top%':>6}")
        for r in rows:
            print(f"{r['off']:>8} {r['n']:>6} {r['rng']:>9.2f} "
                  f"{r['rng'] / base_rng:>8.2f} {r['sw']:>9.2f} "
                  f"{r['sw'] / base_sw if base_sw else float('nan'):>8.2f} "
                  f"{r['mon']:>7.3f} "
                  f"{r['mon'] / base_mon if base_mon else float('nan'):>8.2f} "
                  f"{r['mon_ev']:>7} {r['top']:>5.0f}%")


if __name__ == "__main__":
    main()
