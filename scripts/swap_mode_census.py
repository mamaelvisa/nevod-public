# -*- coding: utf-8 -*-
"""Отказывает, если в кэше появилась спецификация с режимом свопа, которого
движок не считает (T-023 / ENGINE_PARITY §8.5).

ЗАЧЕМ. `python_bridge/engine/costs.py` считает своп по формуле ПУНКТОВ
безусловно: lot * points_per_day * point_size * contract_size * nights. Это
верно для режима 1 (SYMBOL_SWAP_MODE_POINTS) и неверно для всех остальных.
У CFD на индексы, нефть и акции режим обычно ПРОЦЕНТНЫЙ, и подстановка
процента в формулу пунктов даёт правдоподобное, но бессмысленное число - без
единого исключения, без предупреждения, без падения.

ПОЧЕМУ ЭТО НЕ ВИДНО СЕГОДНЯ - И ЭТО ИЗМЕРЕНО, А НЕ ПРЕДПОЛОЖЕНО. Перепись
16.08.2026: 59 спецификаций в tick_cache, у ВСЕХ swap_mode = 1. То есть
дефект существует и не проявляется, потому что ни одного не-FX символа в
проекте пока нет. Ровно тот же рисунок, что у stops_level = 0 на EURUSD,
который прятал реальные отказы брокера до GBPJPY.

ПОЧЕМУ ПРОВЕРКА ЖИВЁТ ЗДЕСЬ, А НЕ В ДВИЖКЕ. Настоящее место отказа -
`SymbolSpec.swap_settings()`: единственная воронка из спецификации в модель
издержек. Правка там - это python_bridge, а он правится только когда на
машине нет живых воркеров (хук live_code_guard). Пока гард ядра не поставлен,
эта перепись - его дежурный: она не даёт не-FX символу появиться в кэше
незамеченным. Когда гард появится, ЭТУ проверку не удалять: она отвечает на
другой вопрос ("что уже лежит в кэше"), а не на "чем сейчас считают".

    python -X utf8 scripts/swap_mode_census.py            # тихо, если чисто
    python -X utf8 scripts/swap_mode_census.py --list     # печатать перепись
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ENUM_SYMBOL_SWAP_MODE, как его называет сам MT5. Имена нужны в сообщении:
# "swap_mode=5" человеку не говорит ничего, "INTEREST_CURRENT" говорит всё.
SWAP_MODES = {
    0: "DISABLED (свопы не начисляются)",
    1: "POINTS (в пунктах) - ЕДИНСТВЕННЫЙ, который движок считает",
    2: "SYMBOL_CURRENCY (деньгами в валюте символа)",
    3: "MARGIN_CURRENCY (деньгами в валюте маржи)",
    4: "DEPOSIT_CURRENCY (деньгами в валюте депозита)",
    5: "INTEREST_CURRENT (годовой процент от текущей цены)",
    6: "INTEREST_OPEN (годовой процент от цены открытия)",
    7: "REOPEN_CURRENT (переоткрытие по текущей цене)",
    8: "REOPEN_BID (переоткрытие по bid)",
}

MODELLED = {1}


def census(cache_dir: str) -> list[tuple[str, int, str]]:
    """[(символ, swap_mode, путь)] по всем spec.json кэша, в порядке имени."""
    rows = []
    for path in sorted(glob.glob(os.path.join(cache_dir, "*", "spec.json"))):
        try:
            with open(path, encoding="utf-8") as fh:
                doc = json.load(fh)
        except (OSError, ValueError) as exc:
            # Битая спека - это тоже находка, а не повод промолчать: молчание
            # в этом проекте неотличимо от работы.
            rows.append((os.path.basename(os.path.dirname(path)), -1,
                         f"{path}: не читается ({exc})"))
            continue
        symbol = doc.get("symbol") or os.path.basename(os.path.dirname(path))
        # `is None`, а не `or`: swap_mode = 0 - валидное значение и ложно в
        # питоне. Отсутствие поля и режим DISABLED - разные вещи.
        mode = doc.get("swap_mode")
        rows.append((symbol, -1 if mode is None else int(mode), path))
    return rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cache-dir", default=os.path.join(ROOT, "tick_cache"))
    ap.add_argument("--list", action="store_true", help="печатать всю перепись")
    args = ap.parse_args(argv)

    if not os.path.isdir(args.cache_dir):
        # Машина без кэша (свежий клон, ферма) - не повод краснеть.
        if args.list:
            print(f"кэша нет: {args.cache_dir}")
        return 0

    rows = census(args.cache_dir)
    if args.list:
        print(f"{'символ':<14}{'swap_mode':>10}  режим")
        for symbol, mode, _ in rows:
            print(f"{symbol:<14}{mode:>10}  {SWAP_MODES.get(mode, 'НЕИЗВЕСТНЫЙ')}")
        print(f"\nвсего спецификаций: {len(rows)}")

    bad = [(s, m, p) for s, m, p in rows if m not in MODELLED]
    if not bad:
        return 0

    print("ОТКАЗ: в кэше есть символ, чей режим свопа движок не считает.")
    print("costs.py применяет формулу ПУНКТОВ безусловно; для любого другого")
    print("режима она даёт правдоподобное и бессмысленное число.")
    print()
    for symbol, mode, path in bad:
        name = SWAP_MODES.get(mode, "НЕТ ПОЛЯ swap_mode или значение вне ENUM")
        print(f"  {symbol}: swap_mode={mode} - {name}")
        print(f"      {path}")
    print()
    print("Что делать: либо не считать по этому символу вовсе, либо закрыть")
    print("T-023 (ветвление по swap_mode + сверка процентной ветки с реальным")
    print("проходом MT5). Подробности - ENGINE_PARITY.md §8.5.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
