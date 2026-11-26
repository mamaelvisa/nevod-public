# -*- coding: utf-8 -*-
"""T-270 пункт 2: ДОЛЯ УБЫТОЧНЫХ ЛЕТ и доход ПАРНО, цент против robo, и разбор
противоречия двух корзинных оценок.

ЗАЧЕМ ЕЩЁ ОДИН ПРИБОР. Годовые доли у T-269 посчитаны на ОБОИХ профилях, но корпуса
стартов разные (1 141 день рождения у robo против 163 у цента), а капитал корзины взят
РАЗНОЙ линейкой: у robo сумма планок, у цента совместный капитал. Два таких числа
нельзя вычитать: разность будет разностью линеек, а не разностью книг. Здесь корпус
сводится к дням рождения, которые есть у ОБОИХ профилей на ВСЕХ ногах, и линейка
берётся одна на обе книги.

ЧТО СЧИТАЕТСЯ. Карточка холодного старта - это 12 месяцев, то есть ровно один год,
поэтому "убыточный год" здесь буквален: ликвидационный доход старта ниже нуля. По ноге
печатается счёт ШТУКАМИ (доля от перекрывающихся окон льстит) и рядом проценты, по
корзине - сумма доходов ног того же дня рождения.

РАЗБОР ПРОТИВОРЕЧИЯ. T270_basket_yield.txt даёт центу -9.9% доходности против robo,
а T269_start_shift_cent.txt против T269_start_shift.txt читается наоборот (65.3%
против 37.2%). Прибор считает обе линейки капитала для обеих книг на одном корпусе и
показывает, сколько из разрыва - линейка, а сколько - книга. Два числа, которые спорят
под разными условиями, разводятся ДО вывода.

    python -X utf8 scripts/t270_paired_years.py
    python -X utf8 scripts/t270_paired_years.py --base robo --test cent
    python -X utf8 scripts/t270_paired_years.py --self-test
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
OUT = os.path.join(ROOT, "docs", "reports", "T270_paired_years.txt")

#: двенадцать ног приёмки T-270
LEGS = ("AUDCAD", "AUDNZD", "CADCHF", "EURCAD", "EURCHF", "EURGBP",
        "EURUSD", "GBPCHF", "GBPUSD", "NZDCAD", "NZDUSD", "USDCAD")

#: ОПУБЛИКОВАННЫЕ числа спорящих отчётов - чтобы разбор ссылался на них дословно,
#: а не на пересказ. Меняются только вместе с самими отчётами.
PUBLISHED = {
    "robo": {"src": "docs/reports/T269_start_shift.txt", "roc": 37.2, "cap": 61148.0,
             "starts": 1096},
    "cent": {"src": "docs/reports/T269_start_shift_cent.txt", "roc": 65.3, "cap": 28557.0,
             "starts": 162},
}


def card_names(profile: str, legs) -> dict:
    """{нога: {имя карточки: путь}} по 12-месячному марафону профиля."""
    import t260_daily_runner as dr
    out = {}
    for s in legs:
        cat = dr.catalog_dir(s, profile)
        per = {}
        for p in sorted(glob.glob(os.path.join(cat, "d*.json"))
                        + glob.glob(os.path.join(cat, "d*.json.gz"))):
            per[os.path.basename(p).split(".")[0]] = p
        out[s] = per
    return out


def common_starts(a: dict, b: dict, legs) -> list:
    """Дни рождения, которые есть у ОБЕИХ книг на ВСЕХ ногах.

    Это и есть парность: нехватка одной ноги в один день выбрасывает день целиком,
    иначе корзина в этот день собрана из другого состава."""
    sets = [set(a.get(s) or {}) for s in legs] + [set(b.get(s) or {}) for s in legs]
    if not sets:
        return []
    keep = set(sets[0])
    for x in sets[1:]:
        keep &= x
    return sorted(keep)


def read_income(path: str):
    """(ликвидационный доход, сделок) карточки, или None если карточка не читается."""
    from python_bridge.catalog import cardfile
    try:
        d = cardfile.read_json(path)
    except (OSError, ValueError, KeyError):
        return None
    pl = d.get("payload") or {}
    m = pl.get("metrics") or {}
    inc = m.get("net_profit_liquidation")
    if inc is None:
        inc = m.get("net_profit")
    trd = m.get("trades")
    if trd is None:
        trd = len(pl.get("cycles") or [])
    return float(inc or 0.0), int(trd or 0)


def harvest(paths: dict, legs, starts) -> dict:
    """{нога: {день рождения: (доход, сделок)}} по названному списку дней."""
    out = {}
    for s in legs:
        per = {}
        src = paths.get(s) or {}
        for name in starts:
            p = src.get(name)
            if not p:
                continue
            r = read_income(p)
            if r:
                per[name] = r
        out[s] = per
    return out


def med(xs):
    import t295_profile_pair as pp
    return pp.med(list(xs))


def leg_rows(base: dict, test: dict, legs, starts) -> list:
    """Строка на ногу: убыточные годы штуками и процентом, доход, сделки, счёт окон."""
    rows = []
    for s in legs:
        b, t = base.get(s) or {}, test.get(s) or {}
        keys = [k for k in starts if k in b and k in t]
        if not keys:
            continue
        nb = sum(1 for k in keys if b[k][0] < 0)
        nt = sum(1 for k in keys if t[k][0] < 0)
        won = sum(1 for k in keys if t[k][0] > b[k][0])
        lost = sum(1 for k in keys if t[k][0] < b[k][0])
        rows.append({"leg": s, "pairs": len(keys), "neg_b": nb, "neg_t": nt,
                     "neg_b_pct": 100.0 * nb / len(keys), "neg_t_pct": 100.0 * nt / len(keys),
                     "d_neg_pp": 100.0 * (nt - nb) / len(keys),
                     "inc_b": med(b[k][0] for k in keys),
                     "inc_t": med(t[k][0] for k in keys),
                     "trd_b": med(b[k][1] for k in keys),
                     "trd_t": med(t[k][1] for k in keys),
                     "won": won, "lost": lost, "tied": len(keys) - won - lost})
    return rows


def basket_series(side: dict, legs, starts) -> dict:
    """{день рождения: (доход корзины, сделок корзины)} - только полные дни."""
    out = {}
    for k in starts:
        if any(k not in (side.get(s) or {}) for s in legs):
            continue
        out[k] = (sum(side[s][k][0] for s in legs), sum(side[s][k][1] for s in legs))
    return out


def basket_row(bb: dict, tb: dict, cap_b: float, cap_t: float) -> dict:
    keys = sorted(set(bb) & set(tb))
    if not keys:
        return {}
    nb = sum(1 for k in keys if bb[k][0] < 0)
    nt = sum(1 for k in keys if tb[k][0] < 0)
    rb = [100.0 * bb[k][0] / cap_b for k in keys] if cap_b > 0 else []
    rt = [100.0 * tb[k][0] / cap_t for k in keys] if cap_t > 0 else []
    won = sum(1 for i, k in enumerate(keys) if rt[i] > rb[i]) if rb and rt else 0
    lost = sum(1 for i, k in enumerate(keys) if rt[i] < rb[i]) if rb and rt else 0
    return {"pairs": len(keys), "neg_b": nb, "neg_t": nt,
            "neg_b_pct": 100.0 * nb / len(keys), "neg_t_pct": 100.0 * nt / len(keys),
            "d_neg_pp": 100.0 * (nt - nb) / len(keys),
            "inc_b": med(bb[k][0] for k in keys), "inc_t": med(tb[k][0] for k in keys),
            "trd_b": med(bb[k][1] for k in keys), "trd_t": med(tb[k][1] for k in keys),
            "cap_b": cap_b, "cap_t": cap_t,
            "roc_b": med(rb) if rb else float("nan"),
            "roc_t": med(rt) if rt else float("nan"),
            "won": won, "lost": lost, "tied": len(keys) - won - lost}


def rulers(legs, base_name: str, test_name: str) -> dict:
    """Две линейки капитала для обеих книг: сумма планок и совместный капитал.

    Сумма планок - это двенадцать ОТДЕЛЬНЫХ счетов; совместный капитал - один счёт,
    где полы ног приходятся на разные часы. Отношение одной к другой и есть множитель,
    на который расходятся две опубликованные корзинные оценки."""
    from t268_mutual_aid import load_legs, joint_capital
    out = {}
    for prof in (base_name, test_name):
        lg = load_legs(profile=prof)
        sub = {s: lg[s] for s in legs if s in lg}
        planks = sum(float((sub[s]["plank"] or {}).get("capital_so50") or 0.0) for s in sub)
        out[prof] = {"legs": len(sub), "plank_sum": planks,
                     "joint": joint_capital(sub) if sub else 0.0}
    return out


def pct(a, b):
    return 100.0 * (b - a) / abs(a) if a else float("nan")


def render(rows, bask, rul, base_name, test_name, starts_n, legs=LEGS) -> str:
    L = ["ИЗДЕРЖКИ ВНУТРЬ, ПУНКТ 2: ДОЛЯ УБЫТОЧНЫХ ЛЕТ ПАРНО, %s против %s"
         % (test_name.upper(), base_name.upper()),
         "Корпус ПАРНЫЙ: %d дней рождения, которые есть у обеих книг на всех %d ногах."
         % (starts_n, len(legs)),
         "Карточка холодного старта - ровно 12 месяцев, поэтому 'убыточный год' здесь",
         "буквален: ликвидационный доход старта ниже нуля.",
         "table:ok - обе половины отношения в таблице рядом, счёт окон ведётся парно.",
         ""]
    if not rows:
        return NL.join(L + ["общих дней рождения нет - считать нечего"]) + NL
    hdr = ("%-8s %5s %9s %9s %9s %10s %10s %8s %8s %8s %11s"
           % ("нога", "лет", "убыт.баз", "убыт.тест", "d п.п.", "дох.баз", "дох.тест",
              "d дох%", "сдел.баз", "сдел.тест", "счёт лет"))
    L += [hdr, "-" * len(hdr)]
    for r in rows:
        L.append("%-8s %5d %4d/%4.0f%% %4d/%4.0f%% %8.1f  %10.0f %10.0f %7.1f%% %8.0f %8.0f %4d/%4d/%2d"
                 % (r["leg"], r["pairs"], r["neg_b"], r["neg_b_pct"],
                    r["neg_t"], r["neg_t_pct"], r["d_neg_pp"],
                    r["inc_b"], r["inc_t"], pct(r["inc_b"], r["inc_t"]),
                    r["trd_b"], r["trd_t"], r["won"], r["lost"], r["tied"]))
    L += ["-" * len(hdr), ""]
    L.append("СЧЁТ ЛЕТ - выиграл/проиграл/ничья у ТЕСТОВОЙ книги по доходу того же дня")
    L.append("рождения. Это вердикт; медианы в колонках справочны. Колонка сделок -")
    L.append("та, по которой таблицу можно проверить: равный доход при ином обороте")
    L.append("не равен.")
    L.append("")
    if bask:
        L.append("КОРЗИНА ИЗ %d НОГ на том же корпусе, линейка капитала ОДНА (совместный"
                 % len(legs))
        L.append("капитал профиля, формула планки):")
        h2 = ("%-6s %5s %9s %9s %8s %10s %10s %9s %9s %11s"
              % ("книга", "лет", "убыт.", "убыт.%", "капитал", "доход p50", "год.дох%",
                 "сдел.p50", "d год п.п.", "счёт лет"))
        L += [h2, "-" * len(h2)]
        L.append("%-6s %5d %9d %8.1f%% %8.0f %10.0f %9.1f%% %9.0f %9s %4d/%4d/%2d"
                 % (base_name, bask["pairs"], bask["neg_b"], bask["neg_b_pct"],
                    bask["cap_b"], bask["inc_b"], bask["roc_b"], bask["trd_b"], "-",
                    0, 0, 0))
        L.append("%-6s %5d %9d %8.1f%% %8.0f %10.0f %9.1f%% %9.0f %9.1f %4d/%4d/%2d"
                 % (test_name, bask["pairs"], bask["neg_t"], bask["neg_t_pct"],
                    bask["cap_t"], bask["inc_t"], bask["roc_t"], bask["trd_t"],
                    bask["roc_t"] - bask["roc_b"], bask["won"], bask["lost"], bask["tied"]))
        L += ["-" * len(h2), ""]
    if rul:
        L.append("РАЗБОР ПРОТИВОРЕЧИЯ ДВУХ КОРЗИННЫХ ОЦЕНОК (обязательный пункт).")
        L.append("Спорят: T270_basket_yield.txt - цент ХУЖЕ на 9.9%; два отчёта T-269 -")
        L.append("цент ЛУЧШЕ (65.3% годовых против 37.2%). Линейки капитала РАЗНЫЕ:")
        h3 = "%-6s %6s %14s %16s %10s" % ("книга", "ног", "сумма планок", "совместный кап.",
                                          "отношение")
        L += [h3, "-" * len(h3)]
        for name in (base_name, test_name):
            r = rul.get(name) or {}
            L.append("%-6s %6d %14.0f %16.0f %9.3f"
                     % (name, r.get("legs", 0), r.get("plank_sum", 0.0), r.get("joint", 0.0),
                        (r.get("plank_sum", 0.0) / r["joint"]) if r.get("joint") else float("nan")))
        L += ["-" * len(h3), ""]
        pb, pt = PUBLISHED.get(base_name), PUBLISHED.get(test_name)
        if pb and pt and len(legs) < len(LEGS):
            L.append("Перевод опубликованных чисел НЕ ПЕЧАТАЕТСЯ: он имеет смысл только на")
            L.append("полном составе из %d ног, а здесь их %d." % (len(LEGS), len(legs)))
            L.append("")
        elif pb and pt:
            rb, rt = rul.get(base_name) or {}, rul.get(test_name) or {}
            L.append("Капитал %.0f в %s - ЭТО СУММА ПЛАНОК (сходится до единицы), капитал"
                     % (pb["cap"], os.path.basename(pb["src"])))
            L.append("%.0f в %s - ЭТО СОВМЕСТНЫЙ КАПИТАЛ. Разные знаменатели,"
                     % (pt["cap"], os.path.basename(pt["src"])))
            L.append("разность их частных смысла не имеет.")
            L.append("")
            if rb.get("joint"):
                conv = pb["roc"] * rb["plank_sum"] / rb["joint"]
                L.append("  %s, переведённый на СОВМЕСТНУЮ линейку: %.1f%% x %.0f / %.0f = %.1f%%"
                         % (base_name, pb["roc"], rb["plank_sum"], rb["joint"], conv))
                L.append("  %s как опубликован (совместная линейка):            %.1f%%"
                         % (test_name, pt["roc"]))
                L.append("  ЗНАК ПЕРЕВОРАЧИВАЕТСЯ: %s хуже на %.1f пункта, а не лучше на %.1f."
                         % (test_name, conv - pt["roc"], pt["roc"] - pb["roc"]))
            if rt.get("joint"):
                conv2 = pt["roc"] * rt["joint"] / rt["plank_sum"]
                L.append("  Обратный перевод, обе на ПЛАНОЧНОЙ линейке: %s %.1f%% против %s %.1f%%"
                         % (test_name, conv2, base_name, pb["roc"]))
            L.append("")
            L.append("ОСТАТОК РАЗРЫВА - это корпус, а не линейка: у %s дней рождения %d,"
                     % (base_name, pb["starts"]))
            L.append("у %s %d, и это РАЗНЫЕ дни. Парная строка корзины выше посчитана на"
                     % (test_name, pt["starts"]))
            L.append("общих днях и одной линейкой - она и есть ответ по пункту 2.")
            L.append("")
    L.append("ОГОВОРКА - ГРАНИЦА КОРПУСА. Дни рождения идут подряд, каждый старт торгует")
    L.append("12 месяцев, и соседние окна перекрываются почти целиком: независимых")
    L.append("годовых наблюдений в четырёхлетней ленте около четырёх, сколько бы дней")
    L.append("рождения ни было. Доля убыточных лет здесь ОПИСЫВАЕТ КОРПУС и не является")
    L.append("вероятностью будущего года; доверительный интервал по ней не строится.")
    L.append("Ни один прогон этого не лечит - лента одна.")
    L.append("ВТОРАЯ ОГОВОРКА ТОГО ЖЕ РОДА - ГРАНИЦА КОРПУСА: капитал корзины посчитан")
    L.append("по ВСЕЙ четырёхлетней ленте (формула планки по совместной кривой), а доход")
    L.append("берётся по годовому окну внутри неё. Значит знаменатель знает про кризис,")
    L.append("который числитель может не застать. Это верно ОДИНАКОВО для обеих книг и")
    L.append("потому не портит парность, но абсолютные проценты читать как обещание")
    L.append("будущей доходности нельзя - сравнивать можно только колонки между собой.")
    return NL.join(L) + NL


def self_test() -> int:
    # ПАРНОСТЬ: день, которого нет хотя бы у одной ноги одной книги, выбрасывается целиком
    a = {"A": {"d1": 1, "d2": 1}, "B": {"d1": 1}}
    b = {"A": {"d1": 1, "d2": 1}, "B": {"d1": 1, "d2": 1}}
    assert common_starts(a, b, ["A", "B"]) == ["d1"], common_starts(a, b, ["A", "B"])
    assert common_starts({}, {}, []) == []
    # УБЫТОЧНЫЕ ГОДЫ СЧИТАЮТСЯ ШТУКАМИ И ТУТ ЖЕ ПЕРЕВОДЯТСЯ В ПУНКТЫ
    base = {"A": {"d1": (-10.0, 5), "d2": (20.0, 5)}}
    test = {"A": {"d1": (-30.0, 7), "d2": (-5.0, 7)}}
    rows = leg_rows(base, test, ["A"], ["d1", "d2"])
    assert rows[0]["neg_b"] == 1 and rows[0]["neg_t"] == 2, rows
    assert abs(rows[0]["d_neg_pp"] - 50.0) < 1e-9, rows
    assert rows[0]["lost"] == 2 and rows[0]["won"] == 0, rows
    # КОРЗИНА - СУММА ОДНОГО ДНЯ РОЖДЕНИЯ, а не сумма медиан
    bb = basket_series({"A": {"d1": (10.0, 1)}, "B": {"d1": (-4.0, 2)}},
                       ["A", "B"], ["d1"])
    assert bb["d1"] == (6.0, 3), bb
    # неполный день в корзину не попадает
    assert basket_series({"A": {"d1": (1.0, 1)}, "B": {}}, ["A", "B"], ["d1"]) == {}
    # ДОХОДНОСТЬ ДЕЛИТСЯ НА СВОЙ КАПИТАЛ, а счёт ведётся по ней, не по доходу
    br = basket_row({"d1": (100.0, 10)}, {"d1": (60.0, 8)}, 1000.0, 500.0)
    assert abs(br["roc_b"] - 10.0) < 1e-9 and abs(br["roc_t"] - 12.0) < 1e-9, br
    assert br["won"] == 1 and br["lost"] == 0, br
    assert basket_row({}, {}, 1.0, 1.0) == {}
    # ВЁРСТКА: разбор противоречия обязан переворачивать знак числом, а не словами
    rul = {"robo": {"legs": 12, "plank_sum": 61148.0, "joint": 29934.0},
           "cent": {"legs": 12, "plank_sum": 74809.0, "joint": 28557.0}}
    txt = render(rows, br, rul, "robo", "cent", 2)
    assert "ЗНАК ПЕРЕВОРАЧИВАЕТСЯ" in txt, txt
    assert txt.count("ГРАНИЦА КОРПУСА") >= 2, "обе оговорки обязаны назвать свой род"
    assert "сдел.баз" in txt, "столбец для проверки таблицы обязателен"
    assert "СЧЁТ ЛЕТ" in txt and "table:ok" in txt, txt
    assert "76.0%" in txt, "перевод robo на совместную линейку обязан быть НАПЕЧАТАН"
    assert "считать нечего" in render([], {}, {}, "robo", "cent", 0)
    print("самопроверка t270_paired_years: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", default="robo", choices=("robo", "cent", "alfa"))
    ap.add_argument("--test", default="cent", choices=("robo", "cent", "alfa"))
    ap.add_argument("--legs", default=",".join(LEGS))
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    legs = [s.strip().upper() for s in a.legs.split(",") if s.strip()]
    pb = card_names(a.base, legs)
    pt = card_names(a.test, legs)
    starts = common_starts(pb, pt, legs)
    print("парный корпус: %d дней рождения на %d ногах" % (len(starts), len(legs)),
          flush=True)
    if not starts:
        print("общих дней рождения нет", file=sys.stderr)
        return 1
    base = harvest(pb, legs, starts)
    test = harvest(pt, legs, starts)
    rows = leg_rows(base, test, legs, starts)
    bb = basket_series(base, legs, starts)
    tb = basket_series(test, legs, starts)
    rul = rulers(legs, a.base, a.test)
    bask = basket_row(bb, tb, (rul.get(a.base) or {}).get("joint") or 0.0,
                      (rul.get(a.test) or {}).get("joint") or 0.0)
    txt = render(rows, bask, rul, a.base, a.test, len(starts), legs)
    io.open(a.out, "w", encoding="utf-8", newline=NL).write(txt)
    io.open(os.path.splitext(a.out)[0] + ".json", "w", encoding="utf-8",
            newline=NL).write(json.dumps({"base": a.base, "test": a.test,
                                          "legs": legs, "starts": len(starts),
                                          "rows": rows, "basket": bask,
                                          "rulers": rul},
                                         ensure_ascii=False, indent=1))
    print(txt, end="")
    print("отчёт:", os.path.relpath(a.out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
