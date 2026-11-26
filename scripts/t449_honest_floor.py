# -*- coding: utf-8 -*-
"""T-449: честный шумовой пол - и почему часть ног его вовсе не меряет.

ЗАЧЕМ ОТДЕЛЬНЫЙ ФАЙЛ. Разбор читает JSON, который пишет t431_noise_floor.py, и
ничего не считает заново. Править сам t431 нельзя, пока он идёт: на Windows
дочерние процессы пула переимпортируют главный модуль, и правка на лету убивает
живой прогон (эта цена уже была заплачена однажды - восемь драйверов).

ЧТО ЗДЕСЬ ИЗМЕРЯЕТСЯ СВЕРХ ТОГО, ЧТО ПЕЧАТАЛ T-431. Старый пол мерился надбавкой
против пада РОВНО ноль, а T-448 показал, что это не шум, а переход между двумя
мирами исполнения: движок при точном нуле пропускает весь конвейер пада. Честный
замер ставит ОБЕ руки внутрь конвейера (база 1e-9, двойник 2e-9), и тогда
обнаруживается вещь, которой старый замер не мог показать:

    У ЧАСТИ НОГ ДВОЙНИК СОВПАДАЕТ С БАЗОЙ БИТ В БИТ - тот же доход, тот же пол, то
    же число сделок. Там возмущение НЕ СРАБОТАЛО, и шумовой пол не "равен нулю", а
    НЕ ИЗМЕРЕН. Считать такую ногу нулём в медиане значит занижать линейку, которой
    судят все парные таблицы проекта.

ПОЧЕМУ ТАК ПОЛУЧАЕТСЯ. Надбавка в одну миллиардную пипса двигает каждую цену
примерно на 5e-14 - меньше, чем расстояние до ближайшей границы решения у
большинства баров. Если за всё окно ни одно сравнение не перешло границу, обе руки
идут по одной и той же траектории. Значит шумовой пол меряет НЕ статистическую
ошибку, а БЛИЗОСТЬ ПРОГОНА К ГРАНИЦАМ РЕШЕНИЙ, и у ног она разная.

ПОЭТОМУ МЕДИАН ДВЕ, И ОБЕ ПЕЧАТАЮТСЯ. По всем ногам - и по тем, где возмущение
действительно сработало. Пользоваться надо второй.

ЗАПУСК:
    python -X utf8 scripts/t449_honest_floor.py
    python -X utf8 scripts/t449_honest_floor.py --self-test
"""
import argparse
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from provenance import stamp                                      # noqa: E402

OLD = os.path.join("docs", "reports", "T431_noise_floor.json")
HONEST = OLD + ".honest"


def arms(rec: dict):
    """(база, двойник) одной ноги или (None, None), если запись не дописана."""
    b, t = rec.get("base") or {}, rec.get("twin") or {}
    if not b or not t:
        return (None, None)
    return (b, t)


def identical(b: dict, t: dict) -> bool:
    """Совпали ли руки БИТ В БИТ. Число сделок входит в сравнение намеренно:
    равный доход при разном числе сделок это совпадение, а не тождество."""
    return (b.get("income") == t.get("income")
            and b.get("floor") == t.get("floor")
            and b.get("trades") == t.get("trades"))


def shift(b: dict, t: dict, key: str):
    """Сдвиг руки в процентах. Нулевая база ответа не имеет."""
    x, y = b.get(key), t.get(key)
    if x is None or y is None or not x:
        return None
    return 100.0 * (y - x) / abs(x)


def rows_of(doc: dict) -> dict:
    """{нога: {доход, пол, сдвиги, тождество}} по дописанным записям."""
    out = {}
    for sym, rec in sorted((doc or {}).items()):
        b, t = arms(rec)
        if b is None:
            continue
        out[sym] = {"income": b.get("income"), "floor": b.get("floor"),
                    "trades": b.get("trades"),
                    "income_shift": shift(b, t, "income"),
                    "floor_shift": shift(b, t, "floor"),
                    "identical": identical(b, t),
                    "base_pad": rec.get("base_pad")}
    return out


def median(values):
    """Медиана по модулю. Пустой ряд ответа не имеет."""
    xs = sorted(abs(float(v)) for v in values if v is not None)
    if not xs:
        return None
    n = len(xs)
    return xs[n // 2] if n % 2 else 0.5 * (xs[n // 2 - 1] + xs[n // 2])


def medians(rows: dict) -> dict:
    """ДВЕ медианы: по всем ногам и по тем, где возмущение сработало."""
    live = {s: r for s, r in rows.items() if not r["identical"]}
    return {"all_n": len(rows), "live_n": len(live),
            "mute_n": len(rows) - len(live),
            "income_all": median([r["income_shift"] for r in rows.values()]),
            "income_live": median([r["income_shift"] for r in live.values()]),
            "floor_all": median([r["floor_shift"] for r in rows.values()]),
            "floor_live": median([r["floor_shift"] for r in live.values()])}


def sign_check(rows: dict) -> dict:
    """ЧЕСТНОСТЬ МЕРЫ ПРОВЕРЯЕТСЯ ЗНАКОМ (приёмка T-449, пункт 4): двойник обязан
    стоять выше базы примерно у половины ног, иначе возмущение не нулевое, а
    направленное. Немые ноги в счёт не идут - у них знака нет."""
    live = [r["income_shift"] for r in rows.values()
            if not r["identical"] and r["income_shift"] is not None]
    up = sum(1 for x in live if x > 0)
    return {"n": len(live), "up": up, "down": len(live) - up,
            "share_up_pct": (100.0 * up / len(live)) if live else None}


def compare(old: dict, new: dict) -> list:
    """Старый пол против честного, поногово - как требует приёмка, пункт 2."""
    out = []
    for sym in sorted(new):
        o = old.get(sym)
        out.append({"symbol": sym,
                    "old_income_shift": o["income_shift"] if o else None,
                    "old_floor_shift": o["floor_shift"] if o else None,
                    "old_floor": o["floor"] if o else None,
                    "new_income_shift": new[sym]["income_shift"],
                    "new_floor_shift": new[sym]["floor_shift"],
                    "new_floor": new[sym]["floor"],
                    "identical": new[sym]["identical"]})
    return out


def _f(x, fmt="%.2f"):
    return "-" if x is None else fmt % x


def render(old: dict, new: dict, header: str) -> str:
    L = [header, ""]
    cmp_rows = compare(old, new)
    L.append("СТАРЫЙ ПОЛ (база пад РОВНО ноль) ПРОТИВ ЧЕСТНОГО (обе руки в конвейере)")
    L.append("  %-8s %10s %9s %9s | %10s %9s %9s  %s"
             % ("нога", "стар.пол", "дох.сдв", "пол сдв",
                "честн.пол", "дох.сдв", "пол сдв", "возмущение"))
    for r in cmp_rows:
        L.append("  %-8s %10s %8s%% %8s%% | %10s %8s%% %8s%%  %s"
                 % (r["symbol"], _f(r["old_floor"], "%.0f"),
                    _f(r["old_income_shift"]), _f(r["old_floor_shift"]),
                    _f(r["new_floor"], "%.0f"),
                    _f(r["new_income_shift"]), _f(r["new_floor_shift"]),
                    "НЕ СРАБОТАЛО" if r["identical"] else "сработало"))
    m = medians(new)
    L.append("")
    L.append("ДВЕ МЕДИАНЫ, И ПОЛЬЗОВАТЬСЯ НАДО ВТОРОЙ:")
    L.append("  по ВСЕМ ногам (%d):            доход %s%%, пол %s%%"
             % (m["all_n"], _f(m["income_all"]), _f(m["floor_all"])))
    L.append("  по ногам, где возмущение СРАБОТАЛО (%d): доход %s%%, пол %s%%"
             % (m["live_n"], _f(m["income_live"]), _f(m["floor_live"])))
    L.append("  немых ног %d: у них двойник совпал с базой БИТ В БИТ, и шумовой пол"
             " там не равен нулю - он НЕ ИЗМЕРЕН." % m["mute_n"])
    sc = sign_check(new)
    L.append("")
    L.append("ЧЕСТНОСТЬ МЕРЫ ПО ЗНАКУ (приёмка, пункт 4): из %d ног с живым"
             " возмущением двойник ВЫШЕ базы у %d, ниже у %d - %s%% вверх."
             % (sc["n"], sc["up"], sc["down"], _f(sc["share_up_pct"], "%.0f")))
    L.append("  Возмущение считается ненаправленным, если доля близка к половине.")
    return "\n".join(L)


# ---------------------------------------------------------------- самопроверка

def self_test() -> int:
    doc = {
        "SAME": {"base": {"income": 100.0, "floor": 50.0, "trades": 10},
                 "twin": {"income": 100.0, "floor": 50.0, "trades": 10},
                 "base_pad": 1e-9},
        "UP": {"base": {"income": 100.0, "floor": 50.0, "trades": 10},
               "twin": {"income": 102.0, "floor": 51.0, "trades": 11},
               "base_pad": 1e-9},
        "DOWN": {"base": {"income": 100.0, "floor": 50.0, "trades": 10},
                 "twin": {"income": 96.0, "floor": 50.0, "trades": 9},
                 "base_pad": 1e-9},
        "HALF": {"base": {"income": 100.0, "floor": 50.0, "trades": 10}},
    }
    rows = rows_of(doc)
    # 1. недописанная запись пропускается, а не считается нулём
    assert set(rows) == {"SAME", "UP", "DOWN"}, rows
    # 2. тождество распознаётся, и число сделок в него входит
    assert rows["SAME"]["identical"] is True
    assert rows["UP"]["identical"] is False
    tricky = rows_of({"X": {"base": {"income": 1.0, "floor": 2.0, "trades": 5},
                            "twin": {"income": 1.0, "floor": 2.0, "trades": 7}}})
    assert tricky["X"]["identical"] is False, "равный доход при разных сделках"
    # 3. сдвиги считаются по модулю базы и знак сохраняют
    assert abs(rows["UP"]["income_shift"] - 2.0) < 1e-9, rows["UP"]
    assert abs(rows["DOWN"]["income_shift"] + 4.0) < 1e-9, rows["DOWN"]
    assert rows["SAME"]["income_shift"] == 0.0
    # 4. ДВЕ МЕДИАНЫ РАЗНЫЕ, и живая ОБЯЗАНА быть не меньше общей, когда есть немые
    m = medians(rows)
    assert m["all_n"] == 3 and m["live_n"] == 2 and m["mute_n"] == 1, m
    assert abs(m["income_all"] - 2.0) < 1e-9, m       # модули 0, 2, 4 -> медиана 2
    assert abs(m["income_live"] - 3.0) < 1e-9, m      # модули 2, 4 -> медиана 3
    assert m["income_live"] > m["income_all"], m
    # 5. проверка знака считает только живые ноги
    sc = sign_check(rows)
    assert sc["n"] == 2 and sc["up"] == 1 and sc["down"] == 1, sc
    assert abs(sc["share_up_pct"] - 50.0) < 1e-9, sc
    # 6. медиана по модулю, а не по знаку - иначе плюс и минус гасят друг друга
    assert abs(median([-5.0, 5.0]) - 5.0) < 1e-9
    assert median([]) is None and median([None]) is None
    # 7. сравнение не теряет ног, которых нет в старом файле
    cmp_rows = compare({}, rows)
    assert len(cmp_rows) == 3 and cmp_rows[0]["old_floor"] is None, cmp_rows[0]
    # 8. таблица называет немые ноги словами, а не молчит о них
    txt = render({}, rows, "шапка")
    assert "НЕ ИЗМЕРЕН" in txt and "НЕ СРАБОТАЛО" in txt and "шапка" in txt
    assert "ДВЕ МЕДИАНЫ" in txt
    print("самопроверка t449_honest_floor: OK")
    return 0


# --------------------------------------------------------------------- главный

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--old", default=os.path.join(ROOT, OLD))
    ap.add_argument("--honest", default=os.path.join(ROOT, HONEST))
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports",
                                                  "T449_honest_floor.txt"))
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()

    old = rows_of(json.load(io.open(a.old, encoding="utf-8")))
    new = rows_of(json.load(io.open(a.honest, encoding="utf-8")))
    pads = sorted({r["base_pad"] for r in new.values() if r["base_pad"] is not None})
    head = "\n".join([
        "ЧЕСТНЫЙ ШУМОВОЙ ПОЛ: ОБЕ РУКИ ВНУТРИ КОНВЕЙЕРА (T-449)",
        stamp(profile="robo",
              units={"пад базы": (pads[0] if pads else "не назван"),
                     "пад двойника": "вдвое больше базы"},
              source="docs/reports/T431_noise_floor.json.honest"),
        "СТАРЫЙ ПОЛ МЕРИЛ ПЕРЕХОД ЧЕРЕЗ НОЛЬ, А НЕ ШУМ: при паде РОВНО ноль движок"
        " пропускает весь конвейер пада (T-448).",
        "У ЧАСТИ НОГ ДВОЙНИК СОВПАДАЕТ С БАЗОЙ БИТ В БИТ - там пол НЕ ИЗМЕРЕН, а не"
        " равен нулю.",
    ])
    txt = render(old, new, head)
    io.open(a.out, "w", encoding="utf-8", newline="\n").write(txt + "\n")
    io.open(a.out[:-4] + ".json", "w", encoding="utf-8", newline="\n").write(
        json.dumps({"rows": new, "medians": medians(new),
                    "sign_check": sign_check(new), "compare": compare(old, new)},
                   ensure_ascii=False, indent=1))
    print(txt)
    print("\nзаписано: %s" % a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
