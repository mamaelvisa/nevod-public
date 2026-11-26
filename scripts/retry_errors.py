# -*- coding: utf-8 -*-
"""ВЫЧИСТИТЬ ОТКАЗАВШИЕ РУКИ ИЗ ФАЙЛА РЕЗУЛЬТАТОВ, ЧТОБЫ ПРИБОР ИХ ПЕРЕСЧИТАЛ.

ЗАЧЕМ. Лабораторные приборы копят результат в json и пропускают уже
посчитанное - это правильно, иначе перезапуск стоил бы всей ночи. Но
ОТКАЗ они пишут в тот же файл ({"error": ...}), и при перезапуске он
выглядит как посчитанное. Нога, упавшая один раз по случайной причине,
молча выпадает из таблицы навсегда.

ПОЧЕМУ ЭТО НЕ ТЕОРИЯ. 23.09 в прогоне про ворота волатильности GBPAUD
отказал с FileNotFoundError при четырёх тяжёлых процессах на машине; на
повторе то же самое прошло. Без вычистки нога осталась бы "посчитанной с
ошибкой" и таблица врала бы про полноту - ровно тот класс, за который
заведён T-430.

ЧТО ДЕЛАЕТ. Проходит json вида {символ: {рука: {...}}} и удаляет ТОЛЬКО те
руки, у которых есть ключ error. Всё остальное не трогает.

ЗАПУСК:
    python -X utf8 scripts/retry_errors.py --self-test
    python -X utf8 scripts/retry_errors.py docs/reports/T426_gate_run.json
"""
import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def strip(data):
    """(очищенные данные, сколько рук удалено, список имён).

    Удаляется ИМЕННО рука с ошибкой, а не весь символ: база у него может
    быть посчитана, и стирать её значило бы платить за неё второй раз.
    """
    removed = []
    if not isinstance(data, dict):
        return data, 0, removed
    for sym, arms in list(data.items()):
        if not isinstance(arms, dict):
            continue
        for arm, val in list(arms.items()):
            if isinstance(val, dict) and "error" in val:
                del arms[arm]
                removed.append("%s/%s" % (sym, arm))
    return data, len(removed), removed


def _selftest() -> int:
    d = {"EURUSD": {"off": {"income": 1.0}, "on": {"error": "boom"}},
         "GBPAUD": {"off": {"error": "FileNotFound"}},
         "AUDCAD": {"off": {"income": 2.0}}}
    out, n, names = strip(d)

    # 1. УДАЛЯЕТСЯ ТОЛЬКО РУКА С ОШИБКОЙ, а не весь символ: база могла
    #    считаться полчаса, и терять её значит платить дважды.
    assert n == 2, (n, names)
    assert out["EURUSD"]["off"] == {"income": 1.0}
    assert "on" not in out["EURUSD"]
    assert out["GBPAUD"] == {}
    assert out["AUDCAD"]["off"] == {"income": 2.0}

    # 2. ИМЕНА УДАЛЁННОГО ВОЗВРАЩАЮТСЯ: тихая вычистка - это тот же
    #    молчаливый пропуск, только на шаг раньше.
    assert sorted(names) == ["EURUSD/on", "GBPAUD/off"], names

    # 3. ПОВТОРНЫЙ ПРОХОД НИЧЕГО НЕ МЕНЯЕТ.
    out2, n2, _ = strip(out)
    assert n2 == 0, n2

    # 4. ЧУЖАЯ ФОРМА НЕ РОНЯЕТ.
    assert strip([])[1] == 0
    assert strip({"x": 5})[1] == 0

    print("retry_errors: 4 самопроверки пройдено")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("paths", nargs="*")
    a = ap.parse_args()
    if a.self_test:
        return _selftest()
    total = 0
    for rel in a.paths:
        p = rel if os.path.isabs(rel) else os.path.join(ROOT, rel)
        if not os.path.exists(p):
            print("[повтор] нет файла: %s" % rel)
            continue
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        d, n, names = strip(d)
        if n:
            for _ in range(8):
                try:
                    with open(p, "w", encoding="utf-8", newline="\n") as f:
                        json.dump(d, f, ensure_ascii=False, indent=1)
                    break
                except OSError:
                    time.sleep(2)
        total += n
        print("[повтор] %s: снято отказавших рук %d%s"
              % (rel, n, (" (" + ", ".join(names) + ")") if names else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
