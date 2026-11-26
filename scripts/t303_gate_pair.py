# -*- coding: utf-8 -*-
"""T-303: узкие ворота спреда против широких на ОДНИХ стартах и одним кодом.

ЗАЧЕМ. Свидетельство оператора 15.09, дословно: "фильтр спреда не показал эджа и мы
его задрали". Свидетельство - не замер, и запись замера в проекте не нашлась. Корпус
посчитан с max_spread 50 пипсов, что движок домножает на bit_mult 10, то есть граница
500 пунктов; авторская была 50 пунктов. Обе руки посчитаны заново одним кодом, потому
что первая попытка сравнила узкие ворота с КОРПУСОМ, у которого поля пада нет вовсе, и
дала -5 сделок; пересчёт обеих рук дал +3. Знак противоположный - сравнивать можно
только с однородной базой.

ГЛАВНОЕ ЧИСЛО ЗДЕСЬ НЕ МЕДИАНА, А ЧИСЛО ИЗМЕНИВШИХСЯ ОКОН. Ворота опрашиваются только
когда сторона рассматривает вход, и одно срабатывание глушит сторону на 60 с. Если при
пороге в десять раз ниже карточки СОВПАДАЮТ, значит ворота не срабатывают ни разу, и
это ответ, который не требует никакой статистики. Если различаются - тогда и только
тогда имеет смысл парный счёт побед.

table:ok - здесь ЕСТЬ конструкция "рука против контроля" (широкие ворота - контроль),
парный счёт по окнам на месте, доход и пол разложены по отдельности, колонка сделок
есть. Таблица на одно окно (verdict_table.render) тут не подходит: окон 161, и вердикт
даёт их счёт, а не одна строка.

    python -X utf8 scripts/t303_gate_pair.py
    python -X utf8 scripts/t303_gate_pair.py --symbol AUDNZD --wide 50 --narrow 5
    python -X utf8 scripts/t303_gate_pair.py --self-test
"""
import argparse
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
OUT = os.path.join(ROOT, "docs", "reports", "T303_gate_pair.txt")
#: множитель разрядности: на 3- и 5-значных котировках порог в пипсах x10 = пункты
BIT_MULT = 10


def arm(symbol, profile, months, max_spread):
    """(каталог, {старт: (доход, пол, сделки, циклы)}, отпечатки) одной руки.

    ОТПЕЧАТКИ СОБИРАЮТСЯ ВСЕГДА, А НЕ ПО ПРОСЬБЕ: 15.09 первая попытка этого же
    сравнения взяла контролем корпус, у которого поля пада НЕТ ВОВСЕ, и дала -5
    сделок; пересчёт обеих рук одним кодом дал +3. Знак противоположный. Однородность
    - не то, что помнят, а то, что проверяют перед каждым сравнением.
    """
    from python_bridge.catalog import cardfile
    import t260_daily_runner as dr
    cat = dr.catalog_dir(symbol, profile, months, max_spread=max_spread)
    out, marks = {}, {"pad": set(), "core": set()}
    skipped = 0
    for p in (glob.glob(os.path.join(cat, "d*.json"))
              + glob.glob(os.path.join(cat, "d*.json.gz"))):
        name = os.path.basename(p).split(".")[0]
        try:
            card = cardfile.read_json(p)
        except (OSError, ValueError):
            continue
        pl = card.get("payload") or {}
        m = pl.get("metrics") or {}
        # ОТСУТСТВИЕ ПОЛЯ - ЭТО "НЕ ДОКУМЕНТИРОВАНО", А НЕ "НОЛЬ", и метка обязана их
        # различать, иначе корпус без пада притворится корпусом с падом 0.
        marks["pad"].add(pl["spread_pad_pips"] if "spread_pad_pips" in pl else "ПОЛЯ НЕТ")
        marks["core"].add((pl.get("provenance") or {}).get("core_sha256") or "НЕТ")
        # ЛИКВИДАЦИОННЫЙ ДОХОД, А НЕ ЗАКРЫТЫЙ (T-315, 15.09.2026). objective.py:14-21
        # прямым текстом зовёт net_profit НЕ ТОЙ величиной: это прибыль ЗАКРЫТЫХ корзин,
        # висящая в неё не входит вовсе, и конфиг, спрятавший убыток в незакрытую
        # корзину, выглядит лучше того, кто убыток зафиксировал. Цена подмены на этом
        # самом замере: у контроля сумма по 163 окнам 29 312 по закрытому доходу и
        # МИНУС 213 102 по ликвидационному, убыточных окон 21 против 120. Знак вердикта
        # уцелел, все величины - нет.
        # ОТСУТСТВИЕ ПОЛЯ - НЕ НОЛЬ: карточка без него пропускается, иначе старый корпус
        # притворится корпусом с нулевым висяком.
        if m.get("net_profit_liquidation") is None:
            continue
        out[name] = (float(m["net_profit_liquidation"]),
                     abs(float(m.get("equity_max_drawdown") or 0.0)),
                     int(m.get("trades") or 0),
                     int(m.get("cycles") or 0),
                     float(m.get("net_profit") or 0.0))
    return cat, out, marks


def homogeneous(mb, mt) -> list:
    """Чем руки различаются ПОМИМО изучаемого. Пусто - значит сравнение законно."""
    bad = []
    for key, human in (("pad", "пад спреда"), ("core", "отпечаток ядра")):
        both = mb[key] | mt[key]
        if len(both) > 1:
            bad.append("%s различается: контроль %s, рука %s"
                       % (human, sorted(map(str, mb[key])), sorted(map(str, mt[key]))))
    return bad


def moved(base, test) -> dict:
    """Сколько общих окон ВООБЩЕ изменились, и по какому полю.

    Совпадение по всем четырём полям означает, что ворота не срабатывали: движок
    прошёл ту же ленту тем же путём. Это сильнее любого счёта побед, потому что не
    требует предположений о распределении.
    """
    keys = sorted(set(base) & set(test))
    same = [k for k in keys if base[k] == test[k]]
    by = {"доход": 0, "пол": 0, "сделки": 0, "циклы": 0}
    for k in keys:
        for i, f in enumerate(("доход", "пол", "сделки", "циклы")):
            if base[k][i] != test[k][i]:
                by[f] += 1
    return {"pairs": len(keys), "same": len(same),
            "moved": len(keys) - len(same), "by": by}


def verdict(base, test) -> dict:
    """Парный счёт по окнам плюс разложение. Медианы справочны."""
    import t295_profile_pair as pp
    keys = sorted(set(base) & set(test))
    if not keys:
        return {}
    def ratio(r):
        return r[0] / r[1] if r[1] > 0 else float("nan")
    won = sum(1 for k in keys if ratio(test[k]) > ratio(base[k]))
    lost = sum(1 for k in keys if ratio(test[k]) < ratio(base[k]))
    col = lambda side, i: pp.med([side[k][i] for k in keys])
    return {"pairs": len(keys), "won": won, "lost": lost,
            "tied": len(keys) - won - lost,
            "inc_b": col(base, 0), "inc_t": col(test, 0),
            "flo_b": col(base, 1), "flo_t": col(test, 1),
            "trd_b": col(base, 2), "trd_t": col(test, 2),
            "cyc_b": col(base, 3), "cyc_t": col(test, 3),
            "sum_trd_b": sum(base[k][2] for k in keys),
            "sum_trd_t": sum(test[k][2] for k in keys),
            "neg_b": sum(1 for k in keys if base[k][0] < 0),
            "neg_t": sum(1 for k in keys if test[k][0] < 0),
            # ЗАКРЫТЫЙ ДОХОД ПЕЧАТАЕТСЯ РЯДОМ, А НЕ ВМЕСТО: расхождение двух величин и
            # есть то, что пряталось. Судим по ликвидационному, показываем оба.
            "cinc_b": col(base, 4), "cinc_t": col(test, 4),
            "cneg_b": sum(1 for k in keys if base[k][4] < 0),
            "cneg_t": sum(1 for k in keys if test[k][4] < 0)}


def pct(a, b):
    return 100.0 * (b - a) / abs(a) if a else float("nan")


def render(sym, profile, wide, narrow, mv, v) -> str:
    L = ["ВОРОТА СПРЕДА: узкие против широких, %s, профиль %s" % (sym, profile),
         "контроль - широкие %g пипса (%d пунктов), рука - узкие %g (%d пунктов)"
         % (wide, wide * BIT_MULT, narrow, narrow * BIT_MULT),
         "table:ok - контроль есть, счёт парный по окнам, доход и пол разложены,",
         "колонка сделок на месте; таблица на одно окно тут не годится - окон %d."
         % mv["pairs"], ""]
    L += ["ПЕРВЫЙ ВОПРОС - ИЗМЕНИЛОСЬ ЛИ ХОТЬ ЧТО-НИБУДЬ:",
          "  общих окон          %d" % mv["pairs"],
          "  совпали ПОЛНОСТЬЮ   %d" % mv["same"],
          "  различаются         %d" % mv["moved"]]
    for f in ("доход", "пол", "сделки", "циклы"):
        L.append("    по полю %-8s %d" % (f, mv["by"][f]))
    if mv["moved"] == 0:
        L += ["", "ВОРОТА НЕ СРАБОТАЛИ НИ РАЗУ: при пороге в десять раз ниже движок",
              "прошёл ленту тем же путём во всех %d окнах. Счёт побед ниже - тождество,"
              % mv["pairs"], "а не результат."]
    L.append("")
    if not v:
        return NL.join(L) + NL
    hdr = ("%-10s %10s %10s %8s %10s %10s %8s %8s %8s %11s"
           % ("величина", "контроль", "узкие", "d %", "пол.контр", "пол.узк",
              "d пол%", "сдел.к", "сдел.у", "счёт окон"))
    L += [hdr, "-" * len(hdr)]
    L.append("%-10s %10.0f %10.0f %7.1f%% %10.0f %10.0f %7.1f%% %8.0f %8.0f %4d/%4d/%3d"
             % ("медианы", v["inc_b"], v["inc_t"], pct(v["inc_b"], v["inc_t"]),
                v["flo_b"], v["flo_t"], pct(v["flo_b"], v["flo_t"]),
                v["trd_b"], v["trd_t"], v["won"], v["lost"], v["tied"]))
    L += ["-" * len(hdr), "",
          "СДЕЛОК ВСЕГО ПО КОРПУСУ: контроль %d, узкие %d (%+d)"
          % (v["sum_trd_b"], v["sum_trd_t"], v["sum_trd_t"] - v["sum_trd_b"]),
          "УБЫТОЧНЫХ ОКОН ПО ЛИКВИДАЦИОННОМУ доходу: контроль %d из %d, узкие %d"
          % (v["neg_b"], v["pairs"], v["neg_t"]),
          "УБЫТОЧНЫХ ОКОН ПО ЗАКРЫТОМУ доходу:        контроль %d из %d, узкие %d"
          % (v["cneg_b"], v["pairs"], v["cneg_t"]),
          "медиана ЗАКРЫТОГО дохода: контроль %.0f, узкие %.0f - разрыв с"
          % (v["cinc_b"], v["cinc_t"]),
          "ликвидационным и есть висящая корзина, которую закрытый доход не видит."]
    return NL.join(L) + NL


def self_test() -> int:
    # ТОЖДЕСТВО ОПОЗНАЁТСЯ КАК ТОЖДЕСТВО, А НЕ КАК НИЧЬЯ
    # ПЯТЫЙ ЭЛЕМЕНТ - ЗАКРЫТЫЙ доход, он печатается рядом с ликвидационным (T-315).
    # Взят НАМЕРЕННО другим: расхождение двух величин и есть то, что пряталось.
    a = {"d1": (10.0, 5.0, 3, 1, 40.0), "d2": (20.0, 4.0, 4, 2, 50.0)}
    mv = moved(a, dict(a))
    assert mv == {"pairs": 2, "same": 2, "moved": 0,
                  "by": {"доход": 0, "пол": 0, "сделки": 0, "циклы": 0}}, mv
    # РАЗЛИЧИЕ НАЗЫВАЕТСЯ ПОЛЕМ, А НЕ ОБЩИМ СЛОВОМ
    b = {"d1": (10.0, 5.0, 4, 1, 40.0), "d2": (21.0, 4.0, 4, 2, 50.0)}
    mv = moved(a, b)
    assert mv["moved"] == 2 and mv["by"]["сделки"] == 1 and mv["by"]["доход"] == 1, mv
    # ОКНА БЕЗ ПАРЫ НЕ СЧИТАЮТСЯ ВОВСЕ
    assert moved(a, {"d3": (1.0, 1.0, 1, 1, 1.0)})["pairs"] == 0
    assert verdict(a, {"d3": (1.0, 1.0, 1, 1, 1.0)}) == {}
    # ВЕРДИКТ ПАРНЫЙ И ПО ОТНОШЕНИЮ, А НЕ ПО ДОХОДУ: рука с бОльшим доходом и втрое
    # бОльшим полом обязана ПРОИГРАТЬ - ровно ради этого правило и написано
    v = verdict({"d1": (10.0, 5.0, 3, 1, 0.0)}, {"d1": (12.0, 30.0, 3, 1, 0.0)})
    assert v["lost"] == 1 and v["won"] == 0, v
    v = verdict(a, b)
    assert v["pairs"] == 2 and v["sum_trd_t"] - v["sum_trd_b"] == 1, v
    # НУЛЕВОЙ ПОЛ НЕ РОНЯЕТ ПРИБОР (окно без просадки бывает)
    assert verdict({"d1": (1.0, 0.0, 1, 1, 0.0)},
                   {"d1": (2.0, 0.0, 1, 1, 0.0)})["pairs"] == 1
    txt = render("AUDNZD", "robo", 50.0, 5.0, moved(a, dict(a)), verdict(a, dict(a)))
    assert "НЕ СРАБОТАЛИ НИ РАЗУ" in txt and "table:ok" in txt, txt
    assert "500 пунктов" in txt and "50 пунктов" in txt, txt
    txt2 = render("AUDNZD", "robo", 50.0, 5.0, moved(a, b), verdict(a, b))
    assert "НЕ СРАБОТАЛИ НИ РАЗУ" not in txt2, txt2
    # ОБЕ ВЕЛИЧИНЫ ВИДНЫ В ОТЧЁТЕ, И СУДИМ МЫ ПО ЛИКВИДАЦИОННОЙ (T-315)
    assert "ПО ЛИКВИДАЦИОННОМУ" in txt2 and "ПО ЗАКРЫТОМУ" in txt2, txt2
    vv = verdict(a, b)
    assert vv["inc_b"] != vv["cinc_b"], "закрытый доход обязан печататься отдельно"
    # ОДНОРОДНОСТЬ ПРОВЕРЯЕТСЯ, А НЕ ПОМНИТСЯ (15.09: сравнение с корпусом без пада
    # дало -5 сделок, пересчёт обеих рук одним кодом дал +3 - знак наоборот)
    ok = {"pad": {0.3}, "core": {"abc"}}
    assert homogeneous(ok, {"pad": {0.3}, "core": {"abc"}}) == []
    assert homogeneous(ok, {"pad": {1.6}, "core": {"abc"}}), "разный пад обязан отказать"
    assert homogeneous(ok, {"pad": {0.3}, "core": {"zzz"}}), "разное ядро обязано отказать"
    # И ГЛАВНОЕ: ОТСУТСТВИЕ ПОЛЯ - НЕ НОЛЬ. Корпус без пометки не смеет сойти за
    # корпус с падом 0 - именно на этом сравнение и сломалось.
    assert homogeneous(ok, {"pad": {"ПОЛЯ НЕТ"}, "core": {"abc"}}), "корпус без пада"
    assert homogeneous({"pad": {0.0}, "core": {"abc"}},
                       {"pad": {"ПОЛЯ НЕТ"}, "core": {"abc"}}), "ноль это не отсутствие"
    print("самопроверка t303_gate_pair: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--symbol", default="AUDNZD")
    ap.add_argument("--profile", default="robo")
    ap.add_argument("--months", type=int, default=12)
    ap.add_argument("--wide", type=float, default=50.0)
    ap.add_argument("--narrow", type=float, default=5.0)
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    cb, base, mb = arm(a.symbol, a.profile, a.months, a.wide)
    ct, test, mt = arm(a.symbol, a.profile, a.months, a.narrow)
    print("контроль %s: карточек %d" % (os.path.basename(cb), len(base)))
    print("рука     %s: карточек %d" % (os.path.basename(ct), len(test)))
    if not base or not test:
        print("одна из рук пуста - сравнивать нечего")
        return 2
    diff = homogeneous(mb, mt)
    if diff:
        print("ОТКАЗ СРАВНИВАТЬ: руки различаются НЕ ТОЛЬКО воротами.")
        for d in diff:
            print("  " + d)
        print("Сравнение с неоднородной базой уже дало сегодня знак наоборот.")
        return 3
    print("однородность: пад %s, ядро %s - различаются только ворота"
          % (sorted(map(str, mb["pad"]))[0], sorted(map(str, mb["core"]))[0][:12]))
    mv, v = moved(base, test), verdict(base, test)
    txt = render(a.symbol, a.profile, a.wide, a.narrow, mv, v)
    io.open(a.out, "w", encoding="utf-8", newline=NL).write(txt)
    io.open(os.path.splitext(a.out)[0] + ".json", "w", encoding="utf-8",
            newline=NL).write(json.dumps({"symbol": a.symbol, "profile": a.profile,
                                          "wide": a.wide, "narrow": a.narrow,
                                          "moved": mv, "verdict": v},
                                         ensure_ascii=False, indent=1))
    print(txt, end="")
    print("отчёт:", os.path.relpath(a.out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
