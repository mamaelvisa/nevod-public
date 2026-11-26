# -*- coding: utf-8 -*-
"""T-011: насколько врёт СТАТИЧЕСКАЯ конверсия кросс-пары на быстром пути.

ЗАЧЕМ ОТДЕЛЬНЫЙ СКРИПТ. ENGINE_PARITY §8.1 и задача T-011 носили оценку
"+/-3.5%", снятую ОДИН раз на GBPJPY за январь 2025 (2026-07-19). Оценка
устарела дважды: код supervisor_worker уже нёс более поздний замер (CHFJPY_s1,
647.56 из 756.15 разрыва - 86%), а сама величина ЗАВИСИТ ОТ ОКНА и потому не
может быть одним числом. Считать её руками означало бы, что следующий замер
снова несравним с этим.

ЧТО ОН МЕРИТ. Быстрый путь (`run_interleaved_fast` через
supervisor_worker) считает деньги кросс-пары по `spec.usd_per_unit_per_lot` -
снимку tick_value/tick_size на момент СНЯТИЯ СПЕКИ. Подразумеваемый им курс
равен `contract_size / usd_per_unit_per_lot`. Настоящий курс окна берётся из
нашей же тиковой ленты USD-котируемой пары. Ошибка В ДЕНЬГАХ:

    деньги_движка / деньги_истинные - 1  =  курс_окна / курс_спеки - 1

Знак важен: курс спеки ВЫШЕ курса окна означает, что движок ЗАНИЖАЕТ прибыль
(и просадку, и всё, чем судят гарды).

ЧЕГО ОН НЕ МЕРИТ. Дрейф ВНУТРИ окна: сравнивается со средним курсом окна, а не
с потиковым. Точный путь (`conversion_mode="portfolio"`, ENGINE_PARITY §8.3)
считает потиково и стоит около 2.4x времени - этот скрипт отвечает, СТОИТ ли
он того на конкретном окне.

    python -X utf8 scripts/t011_cross_conversion_error.py
    python -X utf8 scripts/t011_cross_conversion_error.py --from 2023-01-01 --to 2023-06-01
    python -X utf8 scripts/t011_cross_conversion_error.py --symbols GBPJPY,EURCHF
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, "tick_cache")

#: валюта прибыли -> (пара, обратная ли котировка). Нужны ЕДИНИЦЫ ВАЛЮТЫ
#: ПРИБЫЛИ ЗА 1 USD. USDJPY/USDCHF/USDCAD дают это напрямую; GBPUSD и
#: компания котируются наоборот (USD за единицу), поэтому берётся 1/цена.
#: Без обратных пар из 24 кросс-символов кэша измерялись бы только 11.
QUOTE_PAIR = {
    "JPY": ("USDJPY", False), "CHF": ("USDCHF", False), "CAD": ("USDCAD", False),
    "GBP": ("GBPUSD", True), "AUD": ("AUDUSD", True),
    "NZD": ("NZDUSD", True), "EUR": ("EURUSD", True),
}
_RANGE = re.compile(r"_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})_")


def load_specs() -> dict:
    out = {}
    for p in glob.glob(os.path.join(CACHE, "*", "spec.json")):
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        out[d["symbol"]] = d
    return out


def implied_spec_rate(spec: dict) -> float:
    """Курс, ЗАШИТЫЙ в спеку: единиц валюты прибыли за 1 USD."""
    upl = spec["tick_value"] / spec["tick_size"]
    return spec["contract_size"] / upl


def tape_covering(symbol: str, lo: str, hi: str) -> str | None:
    """Лента, ПОКРЫВАЮЩАЯ окно - выбор по датам в имени.

    Не по размеру файла: самая большая лента USDJPY в кэше покрывает
    2022-2023 и на окне 2025 года пуста. Выбор по размеру дал ноль тиков и
    молча выкинул иеновые пары из первой редакции этого замера.
    """
    best = None
    for f in glob.glob(os.path.join(CACHE, f"{symbol}_*.parquet")):
        if "rates" in os.path.basename(f):
            continue
        m = _RANGE.search(os.path.basename(f))
        if not m or not (m.group(1) <= lo and m.group(2) >= hi):
            continue
        if best is None or os.path.getsize(f) < os.path.getsize(best):
            best = f          # самая узкая из покрывающих - дешевле читать
    return best


def window_rate(quote: str, lo: str, hi: str, _cache={}) -> float | None:
    key = (quote, lo, hi)
    if key in _cache:
        return _cache[key]
    import pandas as pd
    pair, inverse = QUOTE_PAIR[quote]
    tape = tape_covering(pair, lo, hi)
    if tape is None:
        _cache[key] = None
        return None
    df = pd.read_parquet(tape, columns=["time", "bid"])
    df = df[(df.time >= pd.Timestamp(lo)) & (df.time < pd.Timestamp(hi))]
    if not len(df):
        _cache[key] = None
        return None
    # среднее берётся по УЖЕ перевёрнутой цене, а не переворачивается после:
    # 1/mean(x) не равно mean(1/x), и на месячном окне это заметная разница
    series = (1.0 / df.bid) if inverse else df.bid
    _cache[key] = float(series.mean())
    return _cache[key]


def measure(lo: str, hi: str, symbols=None) -> list[dict]:
    specs = load_specs()
    rows = []
    for sym in sorted(specs):
        if symbols and sym not in symbols:
            continue
        spec = specs[sym]
        quote = spec.get("currency_profit")
        if quote == "USD":
            continue                      # точен по построению, не приближение
        if quote not in QUOTE_PAIR:
            rows.append({"symbol": sym, "quote": quote, "error_pct": None,
                         "note": "нет пары для пересчёта в USD"})
            continue
        rate = window_rate(quote, lo, hi)
        if rate is None:
            rows.append({"symbol": sym, "quote": quote, "error_pct": None,
                         "note": f"нет ленты {QUOTE_PAIR[quote][0]}, покрывающей окно"})
            continue
        r_spec = implied_spec_rate(spec)
        rows.append({"symbol": sym, "quote": quote, "spec_rate": r_spec,
                     "window_rate": rate, "fetched_at": spec["fetched_at"][:10],
                     # деньги движка / деньги истинные - 1
                     "error_pct": (rate / r_spec - 1.0) * 100.0, "note": ""})
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--from", dest="lo", default="2025-01-01")
    ap.add_argument("--to", dest="hi", default="2025-06-01")
    ap.add_argument("--symbols", help="через запятую; по умолчанию все кросс-пары кэша")
    a = ap.parse_args(argv)
    syms = set(a.symbols.split(",")) if a.symbols else None

    rows = measure(a.lo, a.hi, syms)
    print(f"T-011: ошибка СТАТИЧЕСКОЙ конверсии на окне {a.lo}..{a.hi}")
    print("(деньги быстрого пути против истинных; минус = движок ЗАНИЖАЕТ)\n")
    print(f"  {'пара':<9}{'вал':<5}{'спека':>9}{'окно':>9}{'ошибка,%':>10}  снята")
    measured = [r for r in rows if r["error_pct"] is not None]
    for r in rows:
        if r["error_pct"] is None:
            print(f"  {r['symbol']:<9}{r['quote']:<5}{'':>28}  {r['note']}")
            continue
        print(f"  {r['symbol']:<9}{r['quote']:<5}{r['spec_rate']:>9.3f}"
              f"{r['window_rate']:>9.3f}{r['error_pct']:>+10.2f}  {r['fetched_at']}")
    if not measured:
        print("\nНЕЧЕГО МЕРИТЬ: ни одной ленты, покрывающей окно.")
        return 1
    worst = max(measured, key=lambda r: abs(r["error_pct"]))
    print(f"\n  худшая: {worst['symbol']} {worst['error_pct']:+.2f}%"
          f"   символов измерено: {len(measured)}")
    print("  Точный путь - conversion_mode=\"portfolio\" (ENGINE_PARITY §8.3),"
          " около 2.4x времени.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
