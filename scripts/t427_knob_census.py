# -*- coding: utf-8 -*-
"""T-427, ШАГ 1: ПЕРЕПИСЬ РУЧЕК - ЧТО КОРПУС НИКОГДА НЕ ВАРЬИРОВАЛ.

ЗАЧЕМ. В карточке 190 полей, 186 формально тюнингуемых, а у всех 22
чемпионов одинаковы 162 из 190. То есть поиск мог трогать 158 ручек и не
тронул ни одной: они стоят на унаследованных умолчаниях автора советника.
Про такую ручку неизвестно, что она не работает; про неё неизвестно ничего.

ЧТО СЧИТАЕТСЯ. По ВСЕМ карточкам корпуса, а не по чемпионам: сколько
различных значений приняла каждая ручка, в скольких каталогах она вообще
шевелилась, и какое значение у неё стоит, когда она не шевелится.

ПОЧЕМУ ЭТО НЕ ОТБОР И НЕ ОПТИМИЗАЦИЯ. Перепись не называет лучших значений
и не ранжирует карточки - она отвечает ровно на вопрос "что мы никогда не
проверяли". Ранжирования нет, значит нет и проклятия победителя.

ЗАПУСК:
    python -X utf8 scripts/t427_knob_census.py --self-test
    python -X utf8 scripts/t427_knob_census.py
"""
# table:ok - таблица ОПИСАТЕЛЬНАЯ: перепись полей корпуса, не вердикт рук.
# rank:ok - ранжирования нет вовсе: поля сортируются по РАЗНООБРАЗИЮ, а не
#           по деньгам, и победителя никто не назначает.
import argparse
import collections
import fnmatch
import glob
import gzip
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

OUT_TXT = os.path.join(ROOT, "docs", "reports", "T427_knob_census.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T427_knob_census.json")

#: Сколько разных значений считать "шевелилась". Единица - не шевелилась
#: вовсе; два - шевелилась, но, возможно, двумя руками A/B, а не поиском.
MOVED = 2


def key_of(v):
    """Значение как ключ сравнения: float 33.0 и int 33 это одно значение,
    а не два. Иначе перепись насчитала бы разнообразие там, где его нет."""
    if isinstance(v, bool):
        return ("b", v)
    if isinstance(v, (int, float)):
        f = float(v)
        return ("n", int(f) if f == int(f) else f)
    if v is None:
        return ("z", None)
    return ("s", str(v))


def scan(patterns=None, verbose=True):
    """{поле: Counter значений}, плюс в скольких каталогах поле шевелилось."""
    vals = collections.defaultdict(collections.Counter)
    moved_in = collections.Counter()
    seen = cats = 0
    for d in sorted(os.scandir(os.path.join(ROOT, "run_catalog")),
                    key=lambda e: e.name):
        if not d.is_dir():
            continue
        if patterns and not any(fnmatch.fnmatch(d.name, p) for p in patterns):
            continue
        cats += 1
        local = collections.defaultdict(set)
        for p in glob.glob(os.path.join(d.path, "*.json*")):
            try:
                op = (gzip.open(p, "rt", encoding="utf-8") if p.endswith(".gz")
                      else open(p, encoding="utf-8"))
                with op as fh:
                    c = json.load(fh)
            except Exception:                                # noqa: BLE001
                continue
            if not isinstance(c, dict):
                continue
            cfg = c.get("config") or {}
            if not isinstance(cfg, dict) or not cfg:
                continue
            seen += 1
            for k, v in cfg.items():
                kk = key_of(v)
                vals[k][kk] += 1
                local[k].add(kk)
        for k, s in local.items():
            if len(s) >= MOVED:
                moved_in[k] += 1
        if verbose and cats % 150 == 0:
            print("[ручки] каталогов %d, карточек %d, полей %d"
                  % (cats, seen, len(vals)), flush=True)
    return vals, moved_in, seen, cats


def _selftest() -> int:
    # 1. ЧИСЛО И ЕГО ДРОБНЫЙ ДВОЙНИК - ОДНО ЗНАЧЕНИЕ. Иначе поле, записанное
    #    где-то как 33, а где-то как 33.0, выглядело бы варьируемым.
    assert key_of(33) == key_of(33.0)
    assert key_of(0.5) != key_of(0)

    # 2. ЛОГИЧЕСКОЕ НЕ ПУТАЕТСЯ С ЧИСЛОМ: False и 0 в конфиге разные вещи.
    assert key_of(False) != key_of(0)
    assert key_of(True) != key_of(1)

    # 3. ПУСТОТА - ОТДЕЛЬНОЕ ЗНАЧЕНИЕ, а не ноль и не строка.
    assert key_of(None) != key_of(0)
    assert key_of(None) != key_of("")

    # 4. СТРОКИ СРАВНИВАЮТСЯ КАК СТРОКИ.
    assert key_of("tp_avg") != key_of("tp_level_without_loss")

    print("t427_knob_census: 4 самопроверки пройдено")
    return 0


def render(vals, moved_in, seen, cats):
    import provenance
    rows = []
    for k, c in vals.items():
        n = len(c)
        top, top_n = c.most_common(1)[0]
        rows.append({"field": k, "distinct": n, "cards": sum(c.values()),
                     "moved_in_catalogs": int(moved_in.get(k, 0)),
                     "top_value": str(top[1]), "top_share":
                     top_n / max(sum(c.values()), 1)})
    frozen = [r for r in rows if r["distinct"] == 1]
    never = [r for r in rows if r["moved_in_catalogs"] == 0]
    L = ["T-427: ПЕРЕПИСЬ РУЧЕК - ЧТО КОРПУС НИКОГДА НЕ ВАРЬИРОВАЛ"]
    L.append(provenance.stamp(
        profile="перебор полей конфига по всем карточкам, прогонов нет",
        units={"карточек": seen, "каталогов": cats, "полей": len(rows)},
        window="весь корпус run_catalog",
        source="config каждой карточки; значения сравниваются по смыслу, "
               "33 и 33.0 - одно"))
    L.append("")
    L.append("полей всего:                        %d" % len(rows))
    L.append("ОДНО значение на весь корпус:       %d" % len(frozen))
    L.append("НЕ шевелились НИ В ОДНОМ каталоге:  %d" % len(never))
    L.append("")
    L.append("ЗАМОРОЖЕННЫЕ НАГЛУХО (одно значение на %d карточек)" % seen)
    for r in sorted(frozen, key=lambda z: z["field"]):
        L.append("  %-44s = %s" % (r["field"], r["top_value"]))
    L.append("")
    L.append("ПОЧТИ ЗАМОРОЖЕННЫЕ: шевелились, но меньше чем в пяти каталогах")
    near = [r for r in rows if 0 < r["moved_in_catalogs"] < 5]
    for r in sorted(near, key=lambda z: (z["moved_in_catalogs"], z["field"])):
        L.append("  %-44s значений %3d, каталогов %2d, чаще всего %s (%.0f%%)"
                 % (r["field"], r["distinct"], r["moved_in_catalogs"],
                    r["top_value"], 100 * r["top_share"]))
    L.append("")
    L.append("ЖИВЫЕ: шевелились не меньше чем в пяти каталогах")
    live = [r for r in rows if r["moved_in_catalogs"] >= 5]
    for r in sorted(live, key=lambda z: -z["moved_in_catalogs"])[:40]:
        L.append("  %-44s значений %4d, каталогов %3d"
                 % (r["field"], r["distinct"], r["moved_in_catalogs"]))
    if len(live) > 40:
        L.append("  ... и ещё %d" % (len(live) - 40))
    L.append("")
    L.append("ЧИТАТЬ ТАК: поле из первого списка НИКОГДА не проверялось этим")
    L.append("корпусом. Это не значит, что оно не работает - это значит, что")
    L.append("про него не известно ничего, и любой вывод, который на него")
    L.append("опирается, опирается на умолчание автора советника.")
    return "\n".join(L) + "\n", {"frozen": [r["field"] for r in frozen],
                                 "never_moved": [r["field"] for r in never],
                                 "rows": rows, "cards": seen, "catalogs": cats}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--catalogs", nargs="*", default=None)
    a = ap.parse_args()
    if a.self_test:
        return _selftest()
    vals, moved, seen, cats = scan(a.catalogs)
    text, data = render(vals, moved, seen, cats)
    with open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(text)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
