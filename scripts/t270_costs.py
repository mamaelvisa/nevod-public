# -*- coding: utf-8 -*-
"""T-270: во что обходятся ИЗДЕРЖКИ - та же корзина на книге, которая существует.

ЗАЧЕМ. Вся большая кампания - 36% годовых на планках, 76% на долях корзины, 106% у
отобранного состава, порядок ног, число прочности - посчитана на профиле robo, где лента
сама себе стакан (пад 0.3-0.4 пипса). У цента пад 1.1-1.6, у Альфы шире. Безубыток этой
стратегии x1.58 ДАЖЕ ПРИ НУЛЕВЫХ издержках. Значит сегодняшние числа - не деньги, а
верхняя граница, и выбирать состав по ним значит выбирать ноги по книге, которой нет.

ГЛАВНЫЙ ВОПРОС ЭТАПА - НЕ «НАСКОЛЬКО МЕНЬШЕ», А «ТОТ ЖЕ ЛИ ПОРЯДОК». Если издержки
режут всем поровну, порядок ног сохраняется, и весь отбор, сделанный на robo, остаётся в
силе - тогда дневной марафон на центе НЕ нужен, и это экономия суток фермы. Если порядок
перетасовался, марафон ставится, и предсказание пишется до прогона.

ПОЧЕМУ ПОРЯДОК МОЖЕТ ПОЕХАТЬ. Пад платится за КАЖДУЮ заливку, а не за цикл, поэтому
дорожает не доход, а густота лестницы: у EURCAD шаг колена 4 пипса при паде 1.2, у
EURUSD шаг 47. Нога с частой лестницей платит в разы больше за тот же ход цены.

    python -X utf8 scripts/t270_costs.py
    python -X utf8 scripts/t270_costs.py --self-test
"""
import argparse
import glob
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))


#: профиль -> префикс каталога. У альфы он ИСТОРИЧЕСКИЙ («T215_REALMONEY»), и это
#: единственное место, где имя профиля не совпадает с именем каталога: искать
#: «T215_ALFA_*» значит не найти ничего и решить, что прогонов нет (11.09).
PREFIX = {"robo": "T215_ROBO", "cent": "T215_CENT", "alfa": "T215_REALMONEY"}

#: пад каждого профиля в пипсах, как его считает t215_realmoney.pad_pips():
#: robo - только слиппедж, цент и альфа - разница с их книгой плюс слиппедж
PAD_HINT = {"robo": "0.3 (слиппедж)", "cent": "1.1-1.6", "alfa": "1.9-4.2"}


def card_of(symbol: str, profile: str):
    from python_bridge.catalog import cardfile
    pref = PREFIX.get(profile.lower(), "T215_%s" % profile.upper())
    pat = os.path.join(ROOT, "run_catalog", "%s_%s__p*" % (pref, symbol),
                       "realmoney.json")
    hits = sorted(glob.glob(pat) + glob.glob(pat + ".gz"))
    return cardfile.read_json(hits[0]) if hits else None


def numbers(card: dict) -> dict:
    """Доход, пол, число циклов и шаг лестницы - всё, чем судят ногу."""
    if not card:
        return {}
    pay = card.get("payload") or {}
    m = pay.get("metrics") or {}
    hc = pay.get("hourly_curves") or {}

    def side(name):
        return (hc.get(name) or {}).get("floating_min") or []
    a, b = side("long"), side("short")
    # zip ОБРЕЗАЕТ по короткой стороне: у ноги с мёртвой стороной вторая кривая пуста,
    # и пол молча вышел бы НУЛЁМ. Дополняем нулями до длины большей стороны - тот же
    # класс, что и None в часовой кривой марафона (поймано самопроверкой 11.09).
    n = max(len(a), len(b))
    pairs = [((a[i] if i < len(a) and a[i] is not None else 0.0) +  # closed:ok extremes only (the floor is a minimum over the hours of one leg): a closed hour repeats its live predecessor (T-525)
              (b[i] if i < len(b) and b[i] is not None else 0.0)) for i in range(n)]
    cfg = card.get("config") or {}
    steps = [cfg.get("grid_step_base_pips_buy"), cfg.get("grid_step_base_pips_sell")]
    steps = [float(x) for x in steps if x]
    return {"income": float(m.get("net_profit_liquidation") or m.get("net_profit") or 0.0),
            "floor": abs(min([0.0] + pairs)),
            "cycles": int(m.get("cycles") or 0),
            "step": (sum(steps) / len(steps)) if steps else 0.0}


def rows(symbols=None, base: str = "robo", test: str = "cent") -> list:
    from t268_mutual_aid import load_legs
    lg = load_legs()
    out = []
    for sym in sorted(symbols or lg):
        b, t = numbers(card_of(sym, base)), numbers(card_of(sym, test))
        if not b or not t:
            out.append({"symbol": sym, "missing": (not b and base) or test})
            continue
        r = {"symbol": sym, "base": b, "test": t,
             "d_income": (100.0 * (t["income"] - b["income"]) / b["income"]) if b["income"] else 0.0,
             "d_floor": (100.0 * (t["floor"] - b["floor"]) / b["floor"]) if b["floor"] else 0.0,
             "d_cycles": (100.0 * (t["cycles"] - b["cycles"]) / b["cycles"]) if b["cycles"] else 0.0,
             "step": b["step"]}
        plank = float((lg.get(sym, {}).get("plank") or {}).get("capital_so50") or 0.0)
        r["yield_base"] = (100.0 * b["income"] / plank / 4.15) if plank else 0.0
        r["yield_test"] = (100.0 * t["income"] / plank / 4.15) if plank else 0.0
        # ДОХОД/ПОЛ - вот чем судят ногу, и он ловит ОБА конца сразу: издержки режут
        # числитель и поднимают знаменатель. Считать доходность по планке БАЗЫ нельзя:
        # на другом профиле у ноги другой пол, а значит другая планка.
        r["ipf_base"] = (b["income"] / b["floor"]) if b["floor"] else 0.0
        r["ipf_test"] = (t["income"] / t["floor"]) if t["floor"] else 0.0
        r["d_ipf"] = (100.0 * (r["ipf_test"] - r["ipf_base"]) / r["ipf_base"])             if r["ipf_base"] else 0.0
        out.append(r)
    return out


def spearman(a: list, b: list) -> float:
    """Ранговая корреляция без scipy: порядки, потом Пирсон по рангам."""
    n = len(a)
    if n < 3:
        return 0.0
    ra = {v: i for i, v in enumerate(sorted(a))}
    rb = {v: i for i, v in enumerate(sorted(b))}
    xs = [ra[v] for v in a]
    ys = [rb[v] for v in b]
    mx, my = sum(xs) / n, sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den = (sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys)) ** 0.5
    return (num / den) if den else 0.0


def render(rs: list, base: str, test: str) -> str:
    from provenance import stamp
    good = [r for r in rs if not r.get("missing")]
    L = ["ЦЕНА ИЗДЕРЖЕК: %s (пад %s) против %s (пад %s) на одной ленте (T-270)" % (
             test.upper(), PAD_HINT.get(test, "?"), base.upper(), PAD_HINT.get(base, "?")),
         "главный вопрос - не «насколько меньше», а «тот же ли ПОРЯДОК ног»",
         stamp(profile="%s против %s" % (test, base),
               units={"ног сравнено": len(good), "ног всего": len(rs)},
               source="четырёхлетние карточки T215"),
         "",
         "%-8s %11s %11s %8s %8s %8s %8s %8s %8s" % (
             "нога", "доход %s" % base, "доход %s" % test, "дельта",
             "циклы", "пол", "д/пол %s" % base, "д/пол %s" % test, "дельта")]
    for r in rs:
        if r.get("missing"):
            L.append("%-8s  нет карточки профиля %s" % (r["symbol"], r["missing"]))
            continue
        L.append("%-8s %11.0f %11.0f %+7.1f%% %+7.1f%% %+7.1f%% %8.2f %8.2f %+7.1f%%" % (
            r["symbol"], r["base"]["income"], r["test"]["income"],
            r["d_income"], r["d_cycles"], r["d_floor"],
            r["ipf_base"], r["ipf_test"], r["d_ipf"]))
    if len(good) >= 3:
        rho = spearman([r["base"]["income"] for r in good],
                       [r["test"]["income"] for r in good])
        ry = spearman([r["ipf_base"] for r in good], [r["ipf_test"] for r in good])
        order_b = [r["symbol"] for r in sorted(good, key=lambda x: -x["ipf_base"])] # rank:ok - порядок ног и есть ИЗМЕРЯЕМЫЙ предмет: он сверяется с порядком под другой книгой издержек, и мера переноса (spearman) считается двумя строками выше
        order_t = [r["symbol"] for r in sorted(good, key=lambda x: -x["ipf_test"])] # rank:ok - вторая половина той же сверки порядков
        same = sum(1 for i, s in enumerate(order_b) if order_t[i] == s)
        ds = sorted(r["d_income"] for r in good)
        L += ["",
              "падение дохода: медиана %+.1f%%, от %+.1f%% до %+.1f%%" % (
                  ds[len(ds) // 2], ds[0], ds[-1]),
              "падение доход/пол: медиана %+.1f%%, от %+.1f%% до %+.1f%%" % (
                  sorted(r["d_ipf"] for r in good)[len(good) // 2],
                  min(r["d_ipf"] for r in good), max(r["d_ipf"] for r in good)),
              "ранговая корреляция дохода %.2f, доход/пол %.2f" % (rho, ry),
              "мест совпало: %d из %d" % (same, len(good)),
              "порядок %s" % ("СОХРАНИЛСЯ - отбор, сделанный на %s, остаётся в силе, "
                              "дневной марафон на %s НЕ нужен" % (base, test)
                              if ry >= 0.8 and same >= len(good) * 0.6 else
                              "ПОЕХАЛ - отбор надо перепроверять на этом профиле"),
              "",
              "ЧИТАТЬ ТАК: издержки бьют С ДВУХ КОНЦОВ - режут доход и ПОДНИМАЮТ пол,",
              "потому что корзина дольше не доходит до тейка и висит глубже. Поэтому",
              "судить надо по доход/пол, а не по доходу: он один ловит оба конца. И",
              "доходность на капитал по планке БАЗЫ считать нельзя - на другом профиле у",
              "ноги другой пол, а значит другая планка."]
    return chr(10).join(L) + chr(10)


def self_test() -> int:
    assert abs(spearman([1, 2, 3], [1, 2, 3]) - 1.0) < 1e-9
    assert abs(spearman([1, 2, 3], [3, 2, 1]) + 1.0) < 1e-9
    assert spearman([1, 2], [2, 1]) == 0.0, "на двух точках ранг не считаем"
    c = {"payload": {"metrics": {"net_profit_liquidation": 1000.0, "cycles": 100},
                     "hourly_curves": {"long": {"floating_min": [0.0, -50.0]},
                                       "short": {"floating_min": [0.0, -20.0]}}},
         "config": {"grid_step_base_pips_buy": 4, "grid_step_base_pips_sell": 30}}
    n = numbers(c)
    assert n["income"] == 1000.0 and n["floor"] == 70.0 and n["step"] == 17.0, n
    assert numbers(None) == {}
    # ПРОПУСК в кривой не считается нулём молча: пол берётся по сумме сторон
    c2 = {"payload": {"metrics": {}, "hourly_curves": {"long": {"floating_min": [None, -5.0]}}}}
    assert numbers(c2)["floor"] == 5.0
    rs = [{"symbol": "A", "base": {"income": 100.0, "floor": 10.0, "cycles": 10, "step": 4},
           "test": {"income": 50.0, "floor": 11.0, "cycles": 9, "step": 4},
           "d_income": -50.0, "d_floor": 10.0, "d_cycles": -10.0, "step": 4.0,
           "yield_base": 20.0, "yield_test": 10.0, "ipf_base": 10.0, "ipf_test": 4.5, "d_ipf": -55.0},
          {"symbol": "B", "base": {"income": 200.0, "floor": 10.0, "cycles": 10, "step": 40},
           "test": {"income": 190.0, "floor": 10.0, "cycles": 10, "step": 40},
           "d_income": -5.0, "d_floor": 0.0, "d_cycles": 0.0, "step": 40.0,
           "yield_base": 40.0, "yield_test": 38.0, "ipf_base": 20.0, "ipf_test": 19.0, "d_ipf": -5.0},
          {"symbol": "C", "base": {"income": 300.0, "floor": 10.0, "cycles": 10, "step": 20},
           "test": {"income": 280.0, "floor": 10.0, "cycles": 10, "step": 20},
           "d_income": -6.7, "d_floor": 0.0, "d_cycles": 0.0, "step": 20.0,
           "yield_base": 60.0, "yield_test": 56.0, "ipf_base": 30.0, "ipf_test": 28.0, "d_ipf": -6.7}]
    txt = render(rs, "robo", "cent")
    assert "СОХРАНИЛСЯ" in txt, txt
    # ПОРЯДОК ПОЕХАЛ - должно быть сказано прямо
    rs2 = [dict(rs[0], ipf_test=99.0), dict(rs[1], ipf_test=1.0), dict(rs[2], ipf_test=50.0)]
    assert "ПОЕХАЛ" in render(rs2, "robo", "cent")
    assert "нет карточки" in render([{"symbol": "X", "missing": "cent"}], "robo", "cent")
    print("самопроверка t270_costs: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", default="robo")
    ap.add_argument("--test", default="cent")
    ap.add_argument("--symbols", default="")
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports", "T270_costs.txt"))
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    syms = [x.strip().upper() for x in a.symbols.split(",") if x.strip()] or None
    rs = rows(syms, a.base, a.test)
    if not rs:
        print("ног не нашлось")
        return 1
    txt = render(rs, a.base, a.test)
    print(txt, end="")
    io.open(a.out, "w", encoding="utf-8", newline=chr(10)).write(txt)
    print("отчёт:", os.path.relpath(a.out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
