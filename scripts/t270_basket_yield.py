# -*- coding: utf-8 -*-
"""T-270 пункт 2, ПО КОРЗИНЕ: доход и доходность на капитал корзины против robo.

ЗАЧЕМ ОТДЕЛЬНО ОТ ПОНОГОВОЙ ТАБЛИЦЫ. Капитал корзины - НЕ сумма капиталов ног:
полы не совпадают во времени, и совместный пол меньше суммы. Сложить поноговые
числа значило бы потерять скидку несовпадения, ради которой корзину и держат.
Поэтому пол считается по СУММЕ плавающих кривых по часам (t290_joint_floor), а не
по сумме минимумов.

ЧТО СЧИТАЕТСЯ НА КАЖДОМ ОКНЕ И КАЖДОМ ПРОФИЛЕ:
  доход корзины   = сумма ликвидационных доходов ног В ЭТОМ ЖЕ окне;
  пол корзины     = минимум по времени от суммы плавающих кривых ног;
  капитал         = правило so50 от совместной кривой (та же функция, что у ног);
  доходность      = доход / длину окна В ГОДАХ / капитал.
Вердикт - ПАРНЫЙ счёт по окнам, как и у ног. Медианы справочны.

ГРАНИЦА, НАЗВАННАЯ ПРЯМО: маржа здесь не складывается по часам, а берётся суммой
пиков ног - это ВЕРХНЯЯ оценка требования по марже. Для robo и cent маржа мала
против пола (3% капитала), и завышение несущественно; у alfa маржа весит 27%, и
там верхняя оценка означает, что капитал корзины alfa скорее завышен, чем занижен.
Сказано, чтобы число читали с этой поправкой, а не как точное.

    python -X utf8 scripts/t270_basket_yield.py
    python -X utf8 scripts/t270_basket_yield.py --self-test
"""
import argparse
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
OUT = os.path.join(ROOT, "docs", "reports", "T270_basket_yield.txt")


def window_rows(profile, months, legs, only=None):
    """{имя окна: {нога: (payload, карточка)}} - только окна, где есть ВСЕ ноги."""
    from python_bridge.catalog import cardfile
    import t260_daily_runner as dr
    import glob
    per = {}
    for s in legs:
        cat = dr.catalog_dir(s, profile, months)
        for p in sorted(glob.glob(os.path.join(cat, "d*.json"))
                        + glob.glob(os.path.join(cat, "d*.json.gz"))):
            name = os.path.basename(p).split(".")[0]
            if only and name not in only:
                continue
            try:
                card = cardfile.read_json(p)
            except (OSError, ValueError):
                continue
            per.setdefault(name, {})[s] = card
    return {k: v for k, v in per.items() if len(v) == len(legs)}


def basket_row(cards: dict):
    """Одна строка корзины по окну: доход, совместный пол, капитал, доходность."""
    import t215_plank
    import capital_floor
    import t270_yield_pair as yp
    curves, margins, inc, trades, yrs = [], 0.0, 0.0, 0, 0.0
    for leg, card in cards.items():
        pl = card.get("payload") or {}
        m = pl.get("metrics") or {}
        flo, mar = t215_plank.combined_curves(pl)
        if not flo:
            return None
        curves.append(list(flo))
        margins += max([0.0] + [float(x) for x in (mar or []) if x is not None])
        inc += float(m.get("net_profit_liquidation", m.get("net_profit") or 0.0) or 0.0)
        trades += int(m.get("trades") or 0)
        yrs = max(yrs, yp.years_of(card.get("window") or []))
    n = min(len(c) for c in curves)
    joint = [sum(c[i] for c in curves) for i in range(n)]
    est = capital_floor.floor_estimate(joint, margin=[margins] * n, reserve_rule="so50")
    cap = float(est.floor or 0.0)
    return {"inc": inc, "floor": abs(float(est.fmin or 0.0)), "margin": margins,
            "cap": cap, "trades": trades, "yrs": yrs,
            "roc": (100.0 * inc / yrs / cap) if (cap > 0 and yrs > 0) else float("nan")}


def pair(base: dict, test: dict) -> dict:
    import t295_profile_pair as pp
    keys = sorted(set(base) & set(test))
    if not keys:
        return {}
    won = sum(1 for k in keys if test[k]["roc"] > base[k]["roc"])
    lost = sum(1 for k in keys if test[k]["roc"] < base[k]["roc"])
    def med(side, f):
        return pp.med([f(side[k]) for k in keys])
    return {"pairs": len(keys), "won": won, "lost": lost, "tied": len(keys) - won - lost,
            "inc_b": med(base, lambda r: r["inc"]), "inc_t": med(test, lambda r: r["inc"]),
            "flo_b": med(base, lambda r: r["floor"]), "flo_t": med(test, lambda r: r["floor"]),
            "cap_b": med(base, lambda r: r["cap"]), "cap_t": med(test, lambda r: r["cap"]),
            "roc_b": med(base, lambda r: r["roc"]), "roc_t": med(test, lambda r: r["roc"]),
            "trd_b": med(base, lambda r: r["trades"]), "trd_t": med(test, lambda r: r["trades"]),
            "neg_b": sum(1 for k in keys if base[k]["inc"] < 0),
            "neg_t": sum(1 for k in keys if test[k]["inc"] < 0)}


def render(rows, legs, skipped=()) -> str:
    import t270_yield_pair as yp
    L = ["ИЗДЕРЖКИ ВНУТРЬ, ПУНКТ 2: КОРЗИНА из %d ног против robo" % len(legs),
         "Пол корзины - минимум по времени от СУММЫ плавающих кривых, а не сумма",
         "минимумов: полы ног не совпадают, и сумма потеряла бы скидку несовпадения.",
         "Маржа взята суммой пиков - это ВЕРХНЯЯ оценка; у alfa она весит 27% капитала,",
         "значит капитал альфовской корзины скорее завышен, чем занижен.",
         "table:ok - разложение одного отношения на числитель и знаменатель, обе",
         "половины в таблице рядом.",
         ""]
    hdr = ("%-6s %5s %10s %10s %8s %10s %10s %8s %8s %8s %8s %11s"
           % ("книга", "окон", "дох.баз", "дох.тест", "d дох%", "кап.баз", "кап.тест",
              "d кап%", "год.баз", "год.тест", "d год%", "счёт окон"))
    L += [hdr, "-" * len(hdr)]
    for name, r in rows:
        L.append("%-6s %5d %10.0f %10.0f %7.1f%% %10.0f %10.0f %7.1f%% %7.1f%% %7.1f%% %7.1f%% %4d/%4d/%2d"
                 % (name, r["pairs"], r["inc_b"], r["inc_t"], yp.pct(r["inc_b"], r["inc_t"]),
                    r["cap_b"], r["cap_t"], yp.pct(r["cap_b"], r["cap_t"]),
                    r["roc_b"], r["roc_t"], yp.pct(r["roc_b"], r["roc_t"]),
                    r["won"], r["lost"], r["tied"]))
    L += ["-" * len(hdr), ""]
    L.append("ЗНАМЕНАТЕЛЬ РАЗЛОЖЕН:")
    h2 = "%-6s %12s %12s %9s %10s %10s" % ("книга", "пол.баз", "пол.тест", "d пол%",
                                           "сдел.баз", "сдел.тест")
    L += [h2, "-" * len(h2)]
    for name, r in rows:
        L.append("%-6s %12.0f %12.0f %8.1f%% %10.0f %10.0f"
                 % (name, r["flo_b"], r["flo_t"], yp.pct(r["flo_b"], r["flo_t"]),
                    r["trd_b"], r["trd_t"]))
    L += ["-" * len(h2), ""]
    L.append("УБЫТОЧНЫЕ ОКНА КОРЗИНЫ - СЧЁТОМ:")
    for name, r in rows:
        L.append("  %-6s база %d из %d, тест %d из %d"
                 % (name, r["neg_b"], r["pairs"], r["neg_t"], r["pairs"]))
    # ОТСУТСТВИЕ КНИГИ В ТАБЛИЦЕ НАЗЫВАЕТСЯ ВСЛУХ. Молча пропавшая строка читается
    # как "посчитали и ничего не нашли", а на деле у книги нет карточек хотя бы на
    # одну ногу состава, и корзина в этот день собралась бы из другого набора.
    if skipped:
        L += ["",
              "КНИГИ БЕЗ ЕДИНОГО ПОЛНОГО ОКНА (нет карточек хотя бы на одну ногу из %d):"
              % len(legs)]
        for name, why in skipped:
            L.append("  %-6s %s" % (name, why))
    return NL.join(L) + NL


def self_test() -> int:
    # СОВМЕСТНЫЙ ПОЛ МЕНЬШЕ СУММЫ ОДИНОЧНЫХ - ради этого прибор и написан
    import capital_floor
    a = [0.0, -100.0, 0.0, 0.0]
    b = [0.0, 0.0, -100.0, 0.0]
    joint = [a[i] + b[i] for i in range(4)]
    assert abs(min(joint)) == 100.0, joint
    assert abs(min(a)) + abs(min(b)) == 200.0, "сумма одиночных вдвое больше"
    # ПАРНЫЙ СЧЁТ ПО ОБЩИМ ОКНАМ
    base = {"d1": {"roc": 10.0, "inc": 100.0, "floor": 8.0, "cap": 10.0, "trades": 5},
            "d2": {"roc": 20.0, "inc": 200.0, "floor": 8.0, "cap": 10.0, "trades": 5}}
    test = {"d1": {"roc": 9.0, "inc": 90.0, "floor": 9.0, "cap": 10.0, "trades": 6},
            "d3": {"roc": 1.0, "inc": 1.0, "floor": 1.0, "cap": 1.0, "trades": 1}}
    r = pair(base, test)
    assert r["pairs"] == 1 and r["lost"] == 1, r
    assert pair({}, test) == {}
    # УБЫТОЧНЫЕ ОКНА СЧИТАЮТСЯ ШТУКАМИ
    assert pair({"d1": dict(base["d1"], inc=-1.0)}, {"d1": test["d1"]})["neg_b"] == 1
    txt = render([("cent", dict(r, inc_b=1.0, inc_t=1.0, flo_b=1.0, flo_t=1.0,
                                cap_b=1.0, cap_t=1.0, roc_b=1.0, roc_t=1.0,
                                trd_b=1.0, trd_t=1.0))], ["A", "B"])
    assert "КОРЗИНА из 2 ног" in txt and "ВЕРХНЯЯ оценка" in txt, txt
    assert "table:ok" in txt and "СЧЁТОМ" in txt, txt
    # ПРОПАВШАЯ КНИГА НАЗЫВАЕТСЯ ВСЛУХ, иначе её отсутствие читается как результат
    txt2 = render([], ["A", "B"], [("alfa", "нет каталога карточек: B")])
    assert "КНИГИ БЕЗ ЕДИНОГО ПОЛНОГО ОКНА" in txt2 and "alfa" in txt2, txt2
    print("самопроверка t270_basket_yield: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--months", type=int, default=24)
    ap.add_argument("--legs", default=None)
    ap.add_argument("--profiles", default="cent,alfa",
                    help="тестовые книги через запятую; база всегда robo")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    import t270_yield_pair as yp
    legs = ([s.strip().upper() for s in a.legs.split(",") if s.strip()]
            if a.legs else list(yp.LEGS))
    import t260_daily_runner as dr
    profs = ["robo"] + [x.strip() for x in a.profiles.split(",") if x.strip()]
    per = {}
    for prof in profs:
        print("читаю корзину профиля %s..." % prof, flush=True)
        wins = window_rows(prof, a.months, legs)
        per[prof] = {}
        for name, cards in wins.items():
            r = basket_row(cards)
            if r:
                per[prof][name] = r
        print("  окон с полным составом: %d" % len(per[prof]), flush=True)
    rows = [(name, pair(per["robo"], per[name])) for name in profs[1:]]
    skipped = []
    for name, r in rows:
        if not r:
            miss = [s for s in legs if not os.path.isdir(dr.catalog_dir(s, name, a.months))]
            skipped.append((name, "нет каталога карточек: %s"
                            % (", ".join(miss) if miss else "общих окон с robo нет")))
    rows = [(n, r) for n, r in rows if r]
    txt = render(rows, legs, skipped)
    io.open(a.out, "w", encoding="utf-8", newline=NL).write(txt)
    io.open(os.path.splitext(a.out)[0] + ".json", "w", encoding="utf-8",
            newline=NL).write(json.dumps({"legs": legs, "months": a.months,
                                          "rows": dict(rows)}, ensure_ascii=False,
                                         indent=1, default=str))
    print(txt, end="")
    print("отчёт:", os.path.relpath(a.out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
