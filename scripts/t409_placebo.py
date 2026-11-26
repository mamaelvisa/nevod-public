# -*- coding: utf-8 -*-
"""T-409, ПЛАЦЕБО: проходит ли решающий тест величина БЕЗ ВСЯКОЙ ЛЕНТЫ.

ЗАЧЕМ. [[T-409]] объявил, что досягаемость ленты объясняет фатальность
корзины (7 глубин из 7, p 0.0001 на перестановке ярлыка символа).
Состязательная проверка 21.09.2026 выдвинула возражение, которое бьёт не в
число, а в САМ ТЕСТ: досягаемость меряется в ПИПСАХ, а пипс - не свойство
рынка, а условность котировки. Тогда тест может проходить ЛЮБОЙ символьный
скаляр с похожим порядком - в том числе такой, в котором про ленту нет
ничего.

ЧТО СЧИТАЕТСЯ. Батарея ПЛАЦЕБО прогоняется через НЕИЗМЕНЁННЫЙ тест B и
через тот же нуль:
  * usd_per_pip  - сколько долларов стоит пипс на лоте. Чистая переводная
    константа котируемой валюты: у всех иеновых одна, у всех CAD-котируемых
    другая. Ленты в ней НОЛЬ;
  * price_level  - средняя цена символа. Тоже не лента;
  * inv_pip      - 1/pip_size: две группы, 100 и 10000;
  * is_JPY       - двоичный признак "пара с иеной";
  * random       - случайное число на символ, фиксированное семя.
И рядом настоящие признаки: 1/досягаемость в ПИПСАХ и 1/досягаемость в
ДОЛЯХ ЦЕНЫ (безразмерная).

КАК ЧИТАТЬ. Если плацебо БЕЗ ленты берёт те же 7 глубин из 7 с тем же p,
то тест B не отличает ленту от условности котировки, и вывод T-409 о
досягаемости снимается - не смягчается, а снимается.

ЗАПУСК:
    python -X utf8 scripts/t409_placebo.py --self-test
    python -X utf8 scripts/t409_placebo.py
"""
import argparse
import io
import json
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T409_placebo.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T409_placebo.json")
SEED = 20260921


def price_level(symbol: str):
    """Средняя цена закрытия символа за окно - ни разу не лента."""
    import numpy as np
    import t396_tape_predicts as TP
    d = TP.daily(symbol)
    if d is None or len(d) < 100:
        return None
    return float(np.mean(d["close"].values))


def usd_per_pip(symbol: str, price: float, pip: float):
    """Цена пипса на лоте в долларах - переводная константа котируемой валюты.

    Для XXXUSD это ровно 10 (100000 x 0.0001). Для XXXJPY это
    100000 x 0.01 / курс USDJPY, и так далее. Точность тут не нужна:
    величина нужна как ПЛАЦЕБО, а не как деньги, и важно лишь, что она
    задана котируемой валютой и ничего не знает о движении.
    """
    quote = symbol[3:6].upper()
    if quote == "USD":
        return 100000.0 * pip
    # для кросса берём уровень цены самого символа как грубый пересчёт:
    # он постоянен внутри котируемой валюты с точностью до уровня курса
    return 100000.0 * pip / max(price, 1e-9) * 1.0


def build(cells_path: str):
    """Строки клеток с настоящими признаками и с плацебо."""
    import t396_tape_predicts as TP
    import t409_reach_vs_target as T9

    data = json.load(io.open(cells_path, encoding="utf-8"))
    cells = data["cells"]
    syms = sorted({k.split("|")[0] for k in cells})
    rng = random.Random(SEED)
    info = {}
    for s in syms:
        pip = TP.pip_size(s)
        pl = price_level(s)
        reach = T9.reach_pips(s)
        if pip is None or pl is None or not reach:
            continue
        info[s] = {
            "pip": pip, "price": pl, "reach_pips": reach,
            "reach_rel": reach * pip / pl,
            "usd_per_pip": usd_per_pip(s, pl, pip),
            "inv_pip": 1.0 / pip,
            "is_jpy": 1.0 if "JPY" in s else 0.0,
            "rand": rng.random(),
        }
    rows = []
    for k, v in cells.items():
        s, side, dep = k.split("|")
        if s not in info:
            continue
        i = info[s]
        rows.append({
            "symbol": s, "side": side, "depth": int(dep), "n": v["n"],
            "rate": v["rate"],
            # НАСТОЯЩИЕ
            "inv_reach_pips": 1.0 / i["reach_pips"],
            "inv_reach_rel": 1.0 / i["reach_rel"],
            # ПЛАЦЕБО
            "usd_per_pip": i["usd_per_pip"],
            "pip_over_price": i["pip"] / i["price"],
            "price_level": i["price"],
            "inv_pip": i["inv_pip"],
            "is_jpy": i["is_jpy"],
            "rand": i["rand"],
        })
    return data.get("book"), rows, info


FEATURES = [
    ("1/досягаемость, ПИПСЫ", "inv_reach_pips", "смесь"),
    ("1/досягаемость, ДОЛИ ЦЕНЫ", "inv_reach_rel", "ЛЕНТА"),
    ("пипс/цена (условность)", "pip_over_price", "УСЛОВНОСТЬ"),
    ("доллар на пипс", "usd_per_pip", "УСЛОВНОСТЬ"),
    ("уровень цены", "price_level", "УСЛОВНОСТЬ"),
    ("признак иены", "is_jpy", "ПЛАЦЕБО"),
    ("случайное число", "rand", "ПЛАЦЕБО"),
]

#: ТОЖДЕСТВО, НА КОТОРОМ ДЕРЖИТСЯ ВЕСЬ РАЗБОР
#:     досягаемость_пипс = досягаемость_доля_цены x (цена / pip_size)
#: значит
#:     1 / досягаемость_пипс = (pip_size / цена) / досягаемость_доля_цены
#: Левая часть - то, чем T-409 объяснял фатальность. Правая распадается на
#: УСЛОВНОСТЬ КОТИРОВКИ (pip_size/цена: сколько знаков в котировке и каков
#: уровень курса - про рынок там ноль) и на ЛЕНТУ (относительная экскурсия).
#: Поэтому "доллар на пипс" - НЕ независимое плацебо, а СОМНОЖИТЕЛЬ
#: проверяемой величины: контроль, который входит в регрессор множителем,
#: контролем не является. Настоящие плацебо здесь только два - признак иены
#: и случайное число.


def by_depth(rows, key):
    """[(глубина, клеток, rho)] внутри каждой глубины."""
    import t396_tape_predicts as TP
    out = []
    for dep in sorted({r["depth"] for r in rows}):
        sub = [r for r in rows if r["depth"] == dep]
        if len(sub) < 6:
            continue
        out.append((dep, len(sub),
                    TP.spearman([r[key] for r in sub],
                                [r["rate"] for r in sub])))
    return out


def symbol_null(rows, key, perms=20000, seed=SEED):
    """Тот же нуль, что в T-409: перестановка ЯРЛЫКА СИМВОЛА."""
    import numpy as np
    import t396_tape_predicts as TP
    syms = sorted({r["symbol"] for r in rows})
    val = {r["symbol"]: r[key] for r in rows}

    def mean_abs(mapping):
        got = []
        for dep in sorted({r["depth"] for r in rows}):
            sub = [r for r in rows if r["depth"] == dep]
            if len(sub) < 6:
                continue
            x = [val[mapping.get(r["symbol"], r["symbol"])] for r in sub]
            v = TP.spearman(x, [r["rate"] for r in sub])
            if v == v:
                got.append(abs(v))
        return float(np.mean(got)) if got else float("nan")

    obs = mean_abs({})
    rng = random.Random(seed)
    null = []
    for _ in range(perms):
        sh = syms[:]
        rng.shuffle(sh)
        m = mean_abs(dict(zip(syms, sh)))
        if m == m:
            null.append(m)
    hits = sum(1 for x in null if x >= obs)
    return obs, (hits + 1.0) / (len(null) + 1.0)


def run(perms: int = 20000) -> tuple:
    """table:ok - таблица про то, отличает ли решающий тест ЛЕНТУ от
    условности котировки; контрольной руки нет по построению, контроль здесь
    и есть плацебо."""
    import numpy as np
    import provenance
    import t396_tape_predicts as TP2
    from t409_reach_vs_target import partial_rho

    cache = os.path.join(ROOT, "logs", "T409_cells.json")
    if not os.path.exists(cache):
        raise SystemExit("[плацебо] нет клеток - сначала t409 --build")
    book, rows, info = build(cache)
    syms = sorted(info)

    L = []
    A = L.append
    A("T-409, ПЛАЦЕБО: ОТЛИЧАЕТ ЛИ РЕШАЮЩИЙ ТЕСТ ЛЕНТУ ОТ УСЛОВНОСТИ")
    A("=" * 100)
    A(provenance.stamp(
        profile=str(book),
        units={"клеток": len(rows), "символов": len(syms),
               "перестановок": perms},
        source="logs/T409_cells.json (те же клетки, что судил T-409)"))
    A("")
    A("ПОВОД. Состязательная проверка 21.09 возразила не числу, а САМОМУ")
    A("ТЕСТУ: досягаемость меряется в ПИПСАХ, а пипс это условность")
    A("котировки, не свойство рынка. Если тест проходит любая величина с")
    A("похожим порядком символов, он не про ленту.")
    A("")
    A("ЧТО ТАКОЕ ПЛАЦЕБО ЗДЕСЬ: величина, в которой про движение цены нет")
    A("НИЧЕГО. Доллар на пипс задан котируемой валютой, 1/pip_size - числом")
    A("знаков котировки, признак иены - буквами в имени, случайное число -")
    A("семенем. Ни одна из них не может предсказывать висяк по существу.")
    A("")
    A("   %-28s %-9s %7s %9s %9s"
      % ("величина", "вид", "побед", "ср |rho|", "p"))
    res = []
    for name, key, kind in FEATURES:
        per = by_depth(rows, key)
        wins = sum(1 for _, _, r in per if abs(r) >= 0.3)
        obs, p = symbol_null(rows, key, perms=perms)
        res.append({"name": name, "key": key, "kind": kind,
                    "per_depth": per, "strong": wins, "obs": obs, "p": p})
        A("   %-28s %-9s %3d/%-3d %9.3f %9.4f"
          % (name, kind, wins, len(per), obs, p))
    A("")
    A("   'побед' - на скольких глубинах |rho| не ниже 0.3; 'ср |rho|' и p -")
    A("   та же величина и тот же нуль, что в решающем тесте T-409.")
    A("")

    A("ПО ГЛУБИНАМ, ЧТОБЫ БЫЛО ВИДНО ФОРМУ")
    A("-" * 100)
    deps = [d for d, _, _ in res[0]["per_depth"]]
    A("   %-28s %s" % ("величина", "  ".join("%6d" % d for d in deps)))
    for r in res:
        A("   %-28s %s"
          % (r["name"], "  ".join("%+6.3f" % v for _, _, v in r["per_depth"])))
    A("")

    A("СИМВОЛЬНАЯ ТАБЛИЦА: ВИДНО, ЧТО ПЛАЦЕБО И ЛЕНТА ИДУТ РЯДОМ")
    A("-" * 100)
    A("   %-8s %10s %12s %12s %10s %8s"
      % ("символ", "пипс", "досяг,пипс", "досяг,доля", "долл/пипс", "иена"))
    for s in sorted(syms, key=lambda x: -info[x]["reach_pips"]):
        i = info[s]
        A("   %-8s %10.5f %12.0f %12.5f %10.2f %8s"
          % (s, i["pip"], i["reach_pips"], i["reach_rel"], i["usd_per_pip"],
             "да" if i["is_jpy"] else ""))
    import t396_tape_predicts as TP
    A("")
    A("   rho(досягаемость в пипсах, доллар на пипс) = %+.3f"
      % TP.spearman([info[s]["reach_pips"] for s in syms],
                    [info[s]["usd_per_pip"] for s in syms]))
    A("   rho(досягаемость в пипсах, досягаемость в долях цены) = %+.3f"
      % TP.spearman([info[s]["reach_pips"] for s in syms],
                    [info[s]["reach_rel"] for s in syms]))
    A("")

    A("РЕШАЮЩАЯ ПАРА ЧИСЕЛ: ЧТО ОСТАЁТСЯ У ЛЕНТЫ БЕЗ УСЛОВНОСТИ")
    A("-" * 100)
    A("   Контроль, входящий в регрессор МНОЖИТЕЛЕМ, контролем не является,")
    A("   поэтому спрашивать надо иначе: что остаётся у БЕЗРАЗМЕРНОЙ ленты")
    A("   при закреплённой условности котировки - и наоборот.")
    A("")
    A("   %-7s %6s %14s %14s"
      % ("глуб", "клеток", "лента|условн", "условн|лента"))
    par = []
    for dep in sorted({r["depth"] for r in rows}):
        sub = [r for r in rows if r["depth"] == dep]
        if len(sub) < 6:
            continue
        f = [r["rate"] for r in sub]
        tape = [r["inv_reach_rel"] for r in sub]
        conv = [r["pip_over_price"] for r in sub]
        a1 = partial_rho(tape, f, conv)
        b1 = partial_rho(conv, f, tape)
        par.append({"depth": dep, "tape_given_conv": a1, "conv_given_tape": b1})
        A("   %-7d %6d %+14.3f %+14.3f" % (dep, len(sub), a1, b1))
    mt = float(np.mean([abs(x["tape_given_conv"]) for x in par]))
    mc = float(np.mean([abs(x["conv_given_tape"]) for x in par]))
    A("")
    A("   средний |rho|: лента при закреплённой условности %.3f," % mt)
    A("   условность при закреплённой ленте %.3f." % mc)
    A("")

    A("ВНУТРИ ОДНОЙ КОТИРУЕМОЙ ВАЛЮТЫ, ГДЕ УСЛОВНОСТЬ НЕ ДВИГАЕТСЯ")
    A("-" * 100)
    A("   Это самый честный срез: внутри блока pip_size и уровень цены почти")
    A("   постоянны, значит различает только лента.")
    blocks = {}
    for r in rows:
        blocks.setdefault(r["symbol"][3:6], set()).add(r["symbol"])
    A("   блоки: %s"
      % ", ".join("%s %d" % (k, len(v)) for k, v in sorted(blocks.items())))
    A("")
    A("   %-7s %8s %14s %14s"
      % ("глуб", "клеток", "1/дос пипсы", "1/дос доли"))
    within = []
    for dep in sorted({r["depth"] for r in rows}):
        acc_p, acc_r, nn = [], [], 0
        for q, names in sorted(blocks.items()):
            sub = [r for r in rows if r["depth"] == dep and r["symbol"] in names]
            if len({r["symbol"] for r in sub}) < 3:
                continue
            f = [r["rate"] for r in sub]
            acc_p.append(TP2.spearman([r["inv_reach_pips"] for r in sub], f))
            acc_r.append(TP2.spearman([r["inv_reach_rel"] for r in sub], f))
            nn += len(sub)
        if not acc_p:
            continue
        vp = float(np.mean([x for x in acc_p if x == x]))
        vr = float(np.mean([x for x in acc_r if x == x]))
        within.append({"depth": dep, "cells": nn, "pips": vp, "rel": vr})
        A("   %-7d %8d %+14.3f %+14.3f" % (dep, nn, vp, vr))
    A("")

    A("ВЕРДИКТ")
    A("-" * 100)
    # СРАВНИВАТЬ НАДО С УСЛОВНОСТЬЮ, А НЕ ТОЛЬКО СО СЛУЧАЙНЫМ ЧИСЛОМ.
    # Первая версия вердикта смотрела лишь на строки вида ПЛАЦЕБО и
    # объявляла возражение снятым, пока строки УСЛОВНОСТЬ - в которых про
    # ленту ровно столько же, то есть ничего, - стояли выше настоящей
    # безразмерной ленты. Поправлено 21.09.2026.
    pl = [r for r in res if r["kind"] in ("ПЛАЦЕБО", "УСЛОВНОСТЬ")]
    rnd = next(r for r in res if r["key"] == "rand")
    real_pips = next(r for r in res if r["key"] == "inv_reach_pips")
    real_rel = next(r for r in res if r["key"] == "inv_reach_rel")
    best_pl = max(pl, key=lambda r: r["obs"])
    A("   Случайное число - контроль самого теста: %.3f при p %.4f."
      % (rnd["obs"], rnd["p"]))
    A("   %s Значит тест не проходит вообще всё подряд, и это важно знать"
      % ("Оно теста НЕ проходит." if rnd["p"] > 0.05 else
         "Оно теста ПРОХОДИТ - тогда тест не значит ничего."))
    A("   до того, как читать остальные строки.")
    A("")
    if best_pl["obs"] >= 0.8 * real_rel["obs"] and best_pl["p"] <= 0.05:
        A("   ТЕСТ НЕ ОТЛИЧАЕТ ЛЕНТУ ОТ УСЛОВНОСТИ КОТИРОВКИ. Величина '%s',"
          % best_pl["name"])
        A("   в которой про движение цены нет НИЧЕГО, даёт средний |rho| %.3f"
          % best_pl["obs"])
        A("   при p %.4f - против %.3f у БЕЗРАЗМЕРНОЙ ленты и %.3f у"
          % (best_pl["p"], real_rel["obs"], real_pips["obs"]))
        A("   досягаемости в пипсах, которая их смешивает.")
        A("")
        A("   ЗНАЧИТ ВЫВОД T-409 О ДОСЯГАЕМОСТИ СНИМАЕТСЯ. Не смягчается")
        A("   оговоркой, а снимается: решающий тест той задачи меряет не то,")
        A("   что она утверждала. Он упорядочивает символы ЛЮБЫМ скаляром,")
        A("   идущим в том же порядке, а порядок этот задан котируемой")
        A("   валютой.")
        A("")
        A("   ЧТО С БЕЗРАЗМЕРНОЙ ДОСЯГАЕМОСТЬЮ: средний |rho| %.3f при"
          % real_rel["obs"])
        A("   p %.4f. Это и есть настоящая величина ленты - без пипса."
          % real_rel["p"])
    else:
        A("   ПЛАЦЕБО НЕ ПРОХОДИТ: лучшее из них даёт %.3f при p %.4f против"
          % (best_pl["obs"], best_pl["p"]))
        A("   %.3f у досягаемости. Значит тест B что-то про ленту всё же"
          % real_pips["obs"])
        A("   меряет, и возражение снято числом.")
    A("")
    A("   ГРАНИЦА КОРПУСА: символов %d, и они делятся на блоки по котируемой"
      % len(syms))
    A("   валюте. Перестановка ярлыка считает их %d независимыми единицами,"
      % len(syms))
    A("   а блоков меньше - поэтому даже этот нуль щедр.")

    out = {"book": book, "cells": len(rows), "symbols": syms,
           "features": res, "partials": par, "within_block": within,
           "mean_tape_given_conv": mt, "mean_conv_given_tape": mc,
           "info": {s: info[s] for s in syms}}
    return NL.join(L) + NL, out


def self_test() -> int:
    import numpy as np
    # 1. ПЛАЦЕБО, ПОСТОЯННОЕ ВНУТРИ СИМВОЛА, ОБЯЗАНО ПРОХОДИТЬ ТЕСТ, ЕСЛИ
    #    ФАТАЛЬНОСТЬ ТОЖЕ ПОСТОЯННА ВНУТРИ СИМВОЛА. Это и есть суть
    #    возражения: тест меряет порядок символов, а не природу величины.
    rows = []
    for i, s in enumerate(["S%02d" % k for k in range(12)]):
        for dep in (2, 4, 6, 8):
            rows.append({"symbol": s, "depth": dep, "rate": i / 12.0,
                         "fake": float(i), "rand": 0.5})
    per = by_depth(rows, "fake")
    assert all(abs(r - 1.0) < 1e-9 for _, _, r in per), per
    obs, p = symbol_null(rows, "fake", perms=500, seed=1)
    assert abs(obs - 1.0) < 1e-9, obs
    assert p <= 0.05, p

    # 2. ПОСТОЯННАЯ ВЕЛИЧИНА НИЧЕГО НЕ РАНЖИРУЕТ
    per2 = by_depth(rows, "rand")
    assert all(r != r or abs(r) < 1e-9 for _, _, r in per2), per2

    # 3. ДОЛЛАР НА ПИПС ПОСТОЯНЕН ВНУТРИ КОТИРУЕМОЙ ВАЛЮТЫ: у пар с USD в
    #    знаменателе он ровно 10, что и делает его чистым плацебо.
    assert abs(usd_per_pip("EURUSD", 1.08, 0.0001) - 10.0) < 1e-9
    assert abs(usd_per_pip("GBPUSD", 1.27, 0.0001) - 10.0) < 1e-9
    a = usd_per_pip("USDJPY", 150.0, 0.01)
    b = usd_per_pip("CADJPY", 110.0, 0.01)
    assert a > 0 and b > 0 and a != b

    print("self-test: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--perms", type=int, default=20000)
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    txt, js = run(perms=a.perms)
    with io.open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(txt)
    with io.open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(js, f, ensure_ascii=False, indent=1, default=str)
    sys.stdout.write(txt)
    sys.stdout.write("%s-> %s%s" % (NL, OUT_TXT, NL))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
