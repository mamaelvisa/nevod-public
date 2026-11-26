# -*- coding: utf-8 -*-
"""ВЫЧИСТИТЬ КОРЗИНЫ, СОБРАННЫЕ ДО РАСШИРЕНИЯ ЗАПИСИ.

ЗАЧЕМ. Запись корзины в t418_effective_spread.save() 23.09 расширена до
profit и lifetime_hours - без них не считаются ни T-437 (фатальность
деньгами), ни T-439 (подвешенность итога). Ноги, собранные раньше, этих
полей не несут, а --collect пропускает уже собранное и потому их не
обновит. Здесь они УДАЛЯЮТСЯ, чтобы следующий --collect собрал их заново.

ПОЧЕМУ ОТДЕЛЬНЫМ СКРИПТОМ, А НЕ СТРОКОЙ В ОЧЕРЕДИ. Строка в очереди была
одноразовой и падала на первом же битом файле, унося с собой весь шаг.
Здесь битый файл - это ПРИЧИНА удалить, а не причина упасть.

ЗАПУСК:
    python -X utf8 scripts/t418_cycles_prune.py --self-test
    python -X utf8 scripts/t418_cycles_prune.py            # показать
    python -X utf8 scripts/t418_cycles_prune.py --apply    # удалить
"""
import argparse
import glob
import gzip
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

#: Поля, без которых файл корзин считается устаревшим. ЗНАЧЕНИЕ обязано
#: быть непустым.
NEEDED = ("profit", "lifetime_hours")
#: ...а эти обязаны лишь ПРИСУТСТВОВАТЬ. close_reason законно пуст у
#: открытой корзины, и требовать от него значения значило бы сносить
#: файл вечно: снесли, пересобрали, снова сочли устаревшим.
NEEDED_KEYS = ("close_reason", "lot_seconds")


def verdict(path):
    """('годен'|'устарел'|'бит', причина). Битый файл подлежит удалению:
    пересобрать дешевле, чем гадать, что в нём уцелело."""
    try:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            d = json.load(f)
    except Exception as e:                                   # noqa: BLE001
        return "бит", repr(e)[:80]
    if not isinstance(d, list) or not d:
        return "бит", "не список корзин или пусто"
    missing = [k for k in NEEDED if d[0].get(k) is None]
    missing += [k for k in NEEDED_KEYS if k not in d[0]]
    if missing:
        return "устарел", "нет полей: " + ", ".join(missing)
    return "годен", ""


def scan(cyc_dir):
    out = []
    for p in sorted(glob.glob(os.path.join(cyc_dir, "*.json.gz"))):
        v, why = verdict(p)
        out.append((p, v, why))
    return out


def _selftest() -> int:
    import tempfile
    d = tempfile.mkdtemp()

    def put(name, obj, raw=None):
        p = os.path.join(d, name + ".json.gz")
        if raw is not None:
            with open(p, "wb") as f:
                f.write(raw)
        else:
            with gzip.open(p, "wt", encoding="utf-8") as f:
                json.dump(obj, f)
        return p

    # 1. ПОЛНАЯ ЗАПИСЬ ГОДНА.
    good = put("AAA", [{"profit": 1.0, "lifetime_hours": 3.0,
                        "close_reason": "tp", "lot_seconds": 12.0}])
    assert verdict(good)[0] == "годен", verdict(good)

    # 2. СТАРАЯ ЗАПИСЬ ОПОЗНАЁТСЯ ПО ОТСУТСТВУЮЩИМ ПОЛЯМ, и причина
    #    называет их поимённо - иначе непонятно, что чинить.
    old = put("BBB", [{"open_time": "x"}])
    v, why = verdict(old)
    assert v == "устарел" and "profit" in why and "lifetime_hours" in why, why

    # 3. ОДНОГО ПОЛЯ ТОЖЕ МАЛО: половина расширения - это не расширение.
    half = put("CCC", [{"profit": 1.0}])
    assert verdict(half)[0] == "устарел", verdict(half)

    # 3b. ПУСТОЕ ЗНАЧЕНИЕ У КЛЮЧА ИЗ NEEDED_KEYS - ЭТО НОРМА, А НЕ
    #     УСТАРЕВАНИЕ: close_reason законно пуст у открытой корзины.
    #     Требование значения загнало бы прибор в вечный пересбор.
    okn = put("FFF", [{"profit": 1.0, "lifetime_hours": 2.0,
                       "close_reason": None, "lot_seconds": None}])
    assert verdict(okn)[0] == "годен", verdict(okn)
    #     а вот ОТСУТСТВИЕ ключа - устаревание.
    nokey = put("GGG", [{"profit": 1.0, "lifetime_hours": 2.0}])
    assert verdict(nokey)[0] == "устарел", verdict(nokey)

    # 4. БИТЫЙ ФАЙЛ - ПРИЧИНА УДАЛИТЬ, А НЕ УПАСТЬ. Ровно на этом падала
    #    одноразовая строка в очереди.
    bad = put("DDD", None, raw=b"\x1f\x8b not a gzip really")
    assert verdict(bad)[0] == "бит", verdict(bad)

    # 5. ПУСТОЙ СПИСОК - ТОЖЕ БИТЫЙ: нога без корзин не отличима от
    #    сорванного сбора, и пересобрать дешевле, чем гадать.
    empty = put("EEE", [])
    assert verdict(empty)[0] == "бит", verdict(empty)

    # 6. ПЕРЕПИСЬ ВИДИТ ВСЕ ФАЙЛЫ И НЕ ТЕРЯЕТ НИ ОДНОГО.
    rows = scan(d)
    assert len(rows) == 7, rows
    assert sum(1 for _, v, _ in rows if v == "годен") == 2, rows

    print("t418_cycles_prune: 7 самопроверок пройдено")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return _selftest()
    from t418_effective_spread import CYC_DIR
    rows = scan(CYC_DIR)
    kill = [r for r in rows if r[1] != "годен"]
    for p, v, why in rows:
        print("%-9s %-40s %s" % (v, os.path.basename(p), why))
    print("всего %d, под снос %d" % (len(rows), len(kill)))
    if not a.apply:
        print("это показ; удалить - тот же вызов с --apply")
        return 0
    for p, _, _ in kill:
        os.remove(p)
    print("удалено %d - следующий --collect соберёт их заново" % len(kill))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
