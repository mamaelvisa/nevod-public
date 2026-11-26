# -*- coding: utf-8 -*-
"""T-270 пункт 2: НАСКОЛЬКО упали доход и доходность на капитал на дорогой книге.

ЗАЧЕМ ОТДЕЛЬНЫМ ПРИБОРОМ, А НЕ ПРАВКОЙ t295_profile_pair. Тот отвечает на пункт 3 -
переносится ли ПОРЯДОК ног, - и его опубликованные 0.92 и 0.95 стоят на его мере
(net_profit против equity_max_drawdown). Здесь мера ДРУГАЯ: доход к КАПИТАЛУ, а капитал
считается из часовых кривых по правилу стоп-аута. Числа обязаны разойтись с пунктом 3,
и это надо печатать строкой, а не замолчать.

ТРИ РЕШЕНИЯ, ПРИНЯТЫЕ ПОСЛЕ ВРАЖДЕБНОГО РАЗБОРА ЗАМЫСЛА (три скептика забраковали
первую редакцию):

* ДОХОД ПЕЧАТАЕТСЯ ДВУМЯ КРАЙНОСТЯМИ. net_profit_liquidation (всё закрыто по рынку) и
  net_profit (висяки не закрыты) - разные ответы на "сколько заработано", и если вердикт
  по ним разный, вердикта нет. Рядом идёт open_cycle_floating: это и есть их разница.
* КАПИТАЛ - СВОЙ У КАЖДОГО ПРОФИЛЯ И СЧИТАЕТСЯ ОКНО ЗА ОКНОМ. Брать планку базы
  запрещено: на другой книге у ноги другой пол, значит другая планка. Капитал берётся
  ОДНОЙ функцией capital_floor.floor_estimate по правилу so50 и печатается РАЗЛОЖЕННЫМ -
  пол плавающей и пик маржи отдельно. Без разложения EURCHF читается как провал
  доходности, хотя весь провал сидит в марже, то есть в плече.
* АЛЬФА СЧИТАЕТСЯ ДВАЖДЫ. Родное плечо 1:40 - это ЦЕНА БРОКЕРА; та же карточка с маржой,
  пересчитанной на 1:500, - ЦЕНА КНИГИ. Без второй строки колонка "падение доходности у
  альфы" есть замер ПЛЕЧА, опубликованный под задачей про издержки.

ДЕЛЕНИЕ НА ГОДЫ - ЯВНОЕ. На 24-месячном окне забыть его значит завысить доходность
ровно вдвое; прибор t269 именно так и подписывает "в год" без деления, и поэтому в
источники не взят.

    python -X utf8 scripts/t270_yield_pair.py --base robo --test cent
    python -X utf8 scripts/t270_yield_pair.py --base robo --test alfa
    python -X utf8 scripts/t270_yield_pair.py --self-test
"""
import argparse
import datetime as dt
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
OUT = os.path.join(ROOT, "docs", "reports", "T270_yield_pair.txt")
LEGS = ("AUDCAD", "AUDNZD", "EURCAD", "EURCHF", "EURGBP",
        "EURUSD", "GBPCHF", "GBPUSD", "NZDUSD", "USDCAD")
#: плечи профилей. BrokerA - единственная с 1:40, и ради неё весь второй расчёт.
LEVERAGE = {"robo": 500.0, "cent": 500.0, "alfa": 40.0}


def years_of(window) -> float:
    """Длина окна в годах. Явная, потому что её забывают: на 24 месяцах пропуск
    деления завышает доходность ровно вдвое."""
    try:
        a = dt.date.fromisoformat(str(window[0]))
        b = dt.date.fromisoformat(str(window[1]))
    except (ValueError, TypeError, IndexError):
        return 0.0
    return max(1e-9, (b - a).days / 365.25)


def row_of(card, lev_to=None):
    """Одна строка замера по карточке. lev_to - пересчитать маржу на чужое плечо."""
    import t215_plank
    import capital_floor
    pl = card.get("payload") or {}
    m = pl.get("metrics") or {}
    flo, mar = t215_plank.combined_curves(pl)
    if not flo:
        return None
    if lev_to:
        lev_from = float(card.get("worker_flags") and _lev_from_flags(card) or 0.0)
        if lev_from > 0:
            k = lev_from / float(lev_to)
            mar = [x * k for x in (mar or [])] or None
    est = capital_floor.floor_estimate(flo, margin=mar, reserve_rule="so50")
    yrs = years_of(card.get("window") or [])
    inc_liq = float(m.get("net_profit_liquidation", m.get("net_profit") or 0.0) or 0.0)
    inc_cls = float(m.get("net_profit") or 0.0)
    cap = float(est.floor or 0.0)
    return {"inc_liq": inc_liq, "inc_cls": inc_cls,
            "hang": float(m.get("open_cycle_floating") or 0.0),
            "trades": int(m.get("trades") or 0),
            "floor": abs(float(est.fmin or 0.0)),
            "margin_pk": float(est.margin_peak or 0.0),
            "cap": cap, "yrs": yrs,
            "roc": (100.0 * inc_liq / yrs / cap) if (cap > 0 and yrs > 0) else float("nan")}


def _lev_from_flags(card) -> float:
    """Плечо, которым карточка ПОСЧИТАНА - из её же флагов, а не из таблицы профилей."""
    fl = [str(x) for x in (card.get("worker_flags") or [])]
    for i, x in enumerate(fl):
        if x == "--account-leverage" and i + 1 < len(fl):
            try:
                return float(fl[i + 1])
            except ValueError:
                return 0.0
    return 0.0


def collect(profile, months, legs, lev_to=None) -> dict:
    """{нога: {имя карточки: строка}} - только то, что читается."""
    from python_bridge.catalog import cardfile
    import t260_daily_runner as dr
    out = {}
    for s in legs:
        cat = dr.catalog_dir(s, profile, months)
        per = {}
        for p in sorted(glob.glob(os.path.join(cat, "d*.json"))
                        + glob.glob(os.path.join(cat, "d*.json.gz"))):
            try:
                r = row_of(cardfile.read_json(p), lev_to)
            except (OSError, ValueError, KeyError):
                continue
            if r:
                per[os.path.basename(p).split(".")[0]] = r
        if per:
            out[s] = per
    return out


def pair_leg(base: dict, test: dict) -> dict:
    """Парный счёт по ОБЩИМ окнам. Вердикт - счёт побед, медианы справочны."""
    import t295_profile_pair as pp
    keys = sorted(set(base) & set(test))
    if not keys:
        return {}
    won = sum(1 for k in keys if test[k]["roc"] > base[k]["roc"])
    lost = sum(1 for k in keys if test[k]["roc"] < base[k]["roc"])
    def med(f):
        return pp.med([f(base[k], test[k]) for k in keys])
    neg_b = sum(1 for k in keys if base[k]["inc_liq"] < 0)
    neg_t = sum(1 for k in keys if test[k]["inc_liq"] < 0)
    return {"pairs": len(keys), "won": won, "lost": lost,
            "tied": len(keys) - won - lost,
            "inc_b": med(lambda b, t: b["inc_liq"]), "inc_t": med(lambda b, t: t["inc_liq"]),
            "cls_b": med(lambda b, t: b["inc_cls"]), "cls_t": med(lambda b, t: t["inc_cls"]),
            "cap_b": med(lambda b, t: b["cap"]), "cap_t": med(lambda b, t: t["cap"]),
            "flo_b": med(lambda b, t: b["floor"]), "flo_t": med(lambda b, t: t["floor"]),
            "mar_b": med(lambda b, t: b["margin_pk"]), "mar_t": med(lambda b, t: t["margin_pk"]),
            "roc_b": med(lambda b, t: b["roc"]), "roc_t": med(lambda b, t: t["roc"]),
            "trd_b": med(lambda b, t: b["trades"]), "trd_t": med(lambda b, t: t["trades"]),
            "neg_b": neg_b, "neg_t": neg_t}


def pct(a, b):
    return 100.0 * (b - a) / abs(a) if a else float("nan")


def render(rows, base_name, test_name, tag="") -> str:
    L = ["ИЗДЕРЖКИ ВНУТРЬ, ПУНКТ 2: доход и ДОХОДНОСТЬ НА КАПИТАЛ, %s против %s%s"
         % (test_name.upper(), base_name.upper(), tag),
         "Капитал - свой у каждого профиля, окно за окном, правило so50; доходность",
         "делится на длину окна В ГОДАХ явно. Доход печатается ДВУМЯ крайностями:",
         "ликвидационный (всё закрыто) и закрытый (висяки не тронуты).",
         "table:ok - здесь не изучается рычаг: это разложение ОДНОГО отношения на",
         "числитель и знаменатель, и обе половины стоят в таблице рядом.",
         ""]
    if not rows:
        return NL.join(L + ["общих окон нет - считать нечего"]) + NL
    hdr = ("%-8s %5s %9s %9s %8s %9s %9s %8s %8s %8s %8s %11s"
           % ("нога", "окон", "дох.баз", "дох.тест", "d дох%", "кап.баз", "кап.тест",
              "d кап%", "год.баз", "год.тест", "d год%", "счёт окон"))
    L += [hdr, "-" * len(hdr)]
    for r in rows:
        L.append("%-8s %5d %9.0f %9.0f %7.1f%% %9.0f %9.0f %7.1f%% %7.1f%% %7.1f%% %7.1f%% %4d/%4d/%2d"
                 % (r["leg"], r["pairs"], r["inc_b"], r["inc_t"],
                    pct(r["inc_b"], r["inc_t"]), r["cap_b"], r["cap_t"],
                    pct(r["cap_b"], r["cap_t"]), r["roc_b"], r["roc_t"],
                    pct(r["roc_b"], r["roc_t"]), r["won"], r["lost"], r["tied"]))
    L += ["-" * len(hdr), ""]
    L.append("СЧЁТ ОКОН - выиграл/проиграл/ничья у ТЕСТОВОГО профиля по доходности.")
    L.append("Это вердикт; медианы в колонках справочны.")
    L.append("")
    L.append("ЗНАМЕНАТЕЛЬ РАЗЛОЖЕН - иначе провал доходности читается как провал дохода:")
    h2 = "%-8s %10s %10s %9s %10s %10s %9s %9s %9s" % ("нога", "пол.баз", "пол.тест",
                                                       "d пол%", "маржа.баз", "маржа.тест",
                                                       "d марж%", "сдел.баз", "сдел.тест")
    L += [h2, "-" * len(h2)]
    for r in rows:
        L.append("%-8s %10.0f %10.0f %8.1f%% %10.0f %10.0f %8.1f%% %9.0f %9.0f"
                 % (r["leg"], r["flo_b"], r["flo_t"], pct(r["flo_b"], r["flo_t"]),
                    r["mar_b"], r["mar_t"], pct(r["mar_b"], r["mar_t"]),
                    r["trd_b"], r["trd_t"]))
    L += ["-" * len(h2), ""]
    neg = [r for r in rows if r["neg_b"] or r["neg_t"]]
    L.append("УБЫТОЧНЫЕ ОКНА - СЧЁТОМ, А НЕ ДОЛЕЙ (доля от перекрывающихся окон льстит):")
    if not neg:
        L.append("  НИ ОДНОГО убыточного окна ни у базы, ни у теста - мера мёртвая на этом")
        L.append("  корпусе, и это измеренный ноль, а не догадка.")
    else:
        for r in neg:
            L.append("  %-8s база %d из %d, тест %d из %d"
                     % (r["leg"], r["neg_b"], r["pairs"], r["neg_t"], r["pairs"]))
    L.append("")
    L.append("ОБЕ КРАЙНОСТИ ДОХОДА (если расходятся - вердикта по доходу нет):")
    h3 = "%-8s %11s %11s %11s %11s" % ("нога", "ликв.баз", "закр.баз", "ликв.тест", "закр.тест")
    L += [h3, "-" * len(h3)]
    for r in rows:
        L.append("%-8s %11.0f %11.0f %11.0f %11.0f"
                 % (r["leg"], r["inc_b"], r["cls_b"], r["inc_t"], r["cls_t"]))
    L.append("-" * len(h3))
    return NL.join(L) + NL


def self_test() -> int:
    # ГОДЫ СЧИТАЮТСЯ ЯВНО: 24-месячное окно это ~2 года, и забыть деление значит
    # завысить доходность вдвое - ровно так подписывает t269
    assert abs(years_of(["2022-06-01", "2024-06-01"]) - 2.0) < 0.02
    assert abs(years_of(["2024-06-01", "2025-06-01"]) - 1.0) < 0.02
    assert years_of(["не дата", "x"]) == 0.0
    # ПЛЕЧО БЕРЁТСЯ ИЗ ФЛАГОВ КАРТОЧКИ, а не из таблицы профилей: карточка знает,
    # чем её посчитали, а таблица знает, чем СОБИРАЛИСЬ
    assert _lev_from_flags({"worker_flags": ["--account-leverage", "40"]}) == 40.0
    assert _lev_from_flags({"worker_flags": ["--account-leverage"]}) == 0.0
    assert _lev_from_flags({}) == 0.0
    # ПАРНЫЙ СЧЁТ ИДЁТ ПО ОБЩИМ ОКНАМ, чужие молча отбрасываются
    b = {"d1": {"roc": 10.0, "inc_liq": 100.0, "inc_cls": 100.0, "cap": 10.0,
                "floor": 8.0, "margin_pk": 2.0, "trades": 5, "yrs": 2.0},
         "d2": {"roc": 20.0, "inc_liq": 200.0, "inc_cls": 200.0, "cap": 10.0,
                "floor": 8.0, "margin_pk": 2.0, "trades": 5, "yrs": 2.0}}
    t = {"d1": {"roc": 9.0, "inc_liq": 90.0, "inc_cls": 90.0, "cap": 10.0,
                "floor": 8.0, "margin_pk": 2.0, "trades": 6, "yrs": 2.0},
         "d3": {"roc": 1.0, "inc_liq": 1.0, "inc_cls": 1.0, "cap": 1.0,
                "floor": 1.0, "margin_pk": 0.0, "trades": 1, "yrs": 2.0}}
    r = pair_leg(b, t)
    assert r["pairs"] == 1 and r["lost"] == 1 and r["won"] == 0, r
    assert pair_leg({}, t) == {}
    # УБЫТОЧНЫЕ ОКНА СЧИТАЮТСЯ ШТУКАМИ
    bneg = {"d1": dict(b["d1"], inc_liq=-5.0)}
    assert pair_leg(bneg, {"d1": t["d1"]})["neg_b"] == 1
    # ВЁРСТКА: счёт окон есть, разложение есть, обе крайности есть
    rows = [{"leg": "A", "pairs": 10, "won": 3, "lost": 7, "tied": 0,
             "inc_b": 100.0, "inc_t": 90.0, "cls_b": 100.0, "cls_t": 90.0,
             "cap_b": 10.0, "cap_t": 12.0, "flo_b": 8.0, "flo_t": 9.0,
             "mar_b": 2.0, "mar_t": 3.0, "roc_b": 5.0, "roc_t": 3.75,
             "trd_b": 5.0, "trd_t": 6.0, "neg_b": 0, "neg_t": 0}]
    txt = render(rows, "robo", "alfa")
    assert "СЧЁТ ОКОН" in txt and "ЗНАМЕНАТЕЛЬ РАЗЛОЖЕН" in txt, txt
    assert "ОБЕ КРАЙНОСТИ" in txt and "table:ok" in txt, txt
    assert "измеренный ноль" in txt, "мёртвая мера обязана называться измеренным нулём"
    assert "считать нечего" in render([], "robo", "alfa")
    print("самопроверка t270_yield_pair: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", default="robo", choices=("robo", "cent", "alfa"))
    ap.add_argument("--test", default="cent", choices=("robo", "cent", "alfa"))
    ap.add_argument("--months", type=int, default=24)
    ap.add_argument("--legs", default=",".join(LEGS))
    ap.add_argument("--relever", action="store_true",
                    help="пересчитать маржу ТЕСТА на плечо базы: отделяет цену книги "
                         "от цены плеча")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    legs = [s.strip().upper() for s in a.legs.split(",") if s.strip()]
    import corpus_costs
    import t260_daily_runner as dr
    dirs = [dr.catalog_dir(s, prof, a.months) for prof in (a.base, a.test) for s in legs]
    dirs = [d for d in dirs if os.path.isdir(d)]
    try:
        corpus_costs.require_uniform(dirs)
    except corpus_costs.MixedCosts as e:
        print(str(e), file=sys.stderr)
        return 2
    lev_to = LEVERAGE[a.base] if a.relever else None
    print("читаю корпуса: %s и %s, ног %d%s"
          % (a.base, a.test, len(legs), ", маржа теста на плечо базы" if lev_to else ""),
          flush=True)
    base = collect(a.base, a.months, legs)
    test = collect(a.test, a.months, legs, lev_to=lev_to)
    rows = []
    for s in legs:
        if s not in base or s not in test:
            continue
        r = pair_leg(base[s], test[s])
        if r:
            r["leg"] = s
            rows.append(r)
    tag = " (маржа теста пересчитана на плечо базы)" if lev_to else ""
    txt = render(rows, a.base, a.test, tag)
    io.open(a.out, "w", encoding="utf-8", newline=NL).write(txt)
    io.open(os.path.splitext(a.out)[0] + ".json", "w", encoding="utf-8",
            newline=NL).write(json.dumps(
                {"base": a.base, "test": a.test, "months": a.months,
                 "relever": bool(lev_to), "rows": rows}, ensure_ascii=False, indent=1))
    print(txt, end="")
    print("отчёт:", os.path.relpath(a.out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
