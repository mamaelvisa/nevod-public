# -*- coding: utf-8 -*-
"""T-328: кому НЕЛЬЗЯ поднимать лот - фильтр подъёма по признакам качества пола.

ОТКУДА ЗАДАЧА. T-286 16.09 нашёл рычаг и тут же его обрыв: вложение освободившегося
пола в часть ног даёт на честном суде +13..+23% выведенных денег, но на robo подъём
ОДНОЙ ноги (EURCHF) уводит корзину в стоп-аут 05.08.2024 - выведено 0 вместо 27 103 в
год. С запретом поднимать эту ногу та же корзина при тех же деньгах доживает и даёт
+15.5%. Значит решает не сумма, а СПИСОК, и вопрос ровно один: отличима ли такая нога
ЗАРАНЕЕ.

ПРАВИЛО ОБЪЯВЛЕНО ДО ПРОГОНА И НЕ ПОДБИРАЕТСЯ. Не поднимать лот ноге, у которой
признак T-319 "вторая глубина к первой" выше q75 своей книги. Смысл признака: у такой
ноги ГЛУБОКИЙ ПОЛ ПОВТОРЯЕТСЯ, то есть худший час не единственное наблюдение. Порог
берётся из квантилей самого корпуса, а не из головы.

ПРИЗНАКИ СЧИТАЮТСЯ ТОЛЬКО ПО ПЕРВОЙ ПОЛОВИНЕ ЛЕНТЫ - той же, на которой выбираются
состав и подъёмы. Иначе фильтр знает будущее, и весь суд превращается в описание
корпуса.

КОНТРОЛЬ ОБЯЗАТЕЛЕН, И БЕЗ НЕГО РЕЗУЛЬТАТ НИЧЕГО НЕ ЗНАЧИТ. То же правило со
СЛУЧАЙНЫМ списком запрета ТОЙ ЖЕ ДЛИНЫ, десять жеребьёвок. Если случайный запрет
спасает так же часто, признак ни при чём - спасает само сокращение числа подъёмов, и
тогда нужен не признак, а потолок числа подъёмов.

table:ok - таблица здесь про ВЫЖИВАНИЕ и выведенные деньги корзины на половинах, а не
про карточку прогона; разложение дохода и пола живёт в отчётах T-286, на которые эта
задача опирается.

    python -X utf8 scripts/t328_lift_filter.py --profile robo
    python -X utf8 scripts/t328_lift_filter.py --self-test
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

SHARES = (0.25, 0.5, 0.75, 1.0)
DRAWS = 10
SEED = 20260916
SIGN = "вторая_к_первой"
QUANT = 0.75

# Ноги с отрицательным ВКЛАДОМ на полной ленте - те же списки, что в T-286.
DROP = {"robo": ("EURCHF", "GBPCHF", "CADCHF"),
        "cent": ("EURCHF", "CADCHF", "AUDNZD"),
        "alfa": ("EURCHF", "GBPCHF")}


def halves(legs):
    """Границы половин ленты - ТОЧНО так же, как их режет t286.holdout."""
    lo = min(v["hours"][0][0] for v in legs.values())
    hi = max(v["hours"][-1][0] for v in legs.values()) + 3600
    return lo, lo + (hi - lo) // 2, hi


def signs_on_train(profile, lo, mid):
    """Признак T-319 у каждой ноги, посчитанный ТОЛЬКО по первой половине."""
    import t319_floor_quality as q
    rich = q.load_rich(profile=profile)
    out = {}
    for s, leg in rich.items():
        hrs = [h for h in (leg.get("hours") or []) if lo <= h[0] < mid]
        if not hrs:
            continue
        # КЛЮЧ ЦИКЛА - "close" (проверено у load_rich 16.09, а не угадано); незакрытый
        # цикл судится по открытию, иначе висяк второй половины попал бы в первую.
        cyc = []
        for c in (leg.get("cycles") or []):
            t = c.get("close") if c.get("closed") else c.get("open")
            if t is None or lo <= t < mid:
                cyc.append(c)
        out[s] = q.quality({"hours": hrs, "cycles": cyc})
    return out


def rule_no_lift(signs, quant=QUANT, sign=SIGN):
    """Список запрета по объявленному правилу плюс сам порог - для отчёта."""
    import t319_floor_quality as q
    vals = [v[sign] for v in signs.values()]
    if not vals:
        return (), 0.0
    thr = q.quantile(sorted(vals), quant)
    return tuple(sorted(s for s, v in signs.items() if v[sign] > thr)), thr


def one_run(legs, cut, share, no_lift):
    """Честный суд T-286 с заданным запретом; возвращает деньги и выживание."""
    import t286_basket_trim as t286
    h = t286.holdout(legs, share=share, no_lift=tuple(no_lift))
    return {"share": share, "no_lift": sorted(no_lift),
            "lifted": h["lifted"], "cut": list(h["cut"]),
            "delta_pct": h["delta_pct"],
            "alive": bool(h["b"]["alive"]),
            "cash_a": h["a"]["cash_per_year"], "cash_b": h["b"]["cash_per_year"],
            "worst_level_b": h["b"]["worst_level"]}


def control_draws(legs, cut, share, n_ban, pool, draws=DRAWS, seed=SEED):
    """Случайный запрет ТОЙ ЖЕ длины - без него признак не отличить от урезания."""
    rnd = random.Random(seed + int(share * 100))
    out = []
    pool = sorted(pool)
    if n_ban <= 0 or n_ban > len(pool):
        return out
    for _i in range(draws):
        out.append(one_run(legs, cut, share, tuple(rnd.sample(pool, n_ban))))
    return out


def render(profile, thr, banned, signs, rows, ctrl):
    L = ["T-328: ФИЛЬТР ПОДЪЁМА ЛОТА ПО ПРИЗНАКУ КАЧЕСТВА ПОЛА, профиль %s" % profile,
         "правило объявлено ДО прогона: не поднимать ногу, у которой '%s' выше q%d"
         % (SIGN, int(QUANT * 100)),
         "признак посчитан ТОЛЬКО по первой половине ленты; порог %.3f" % thr,
         "",
         "ПРИЗНАК ПО НОГАМ (первая половина):",
         "  " + ", ".join("%s %.2f%s" % (s, signs[s][SIGN], "*" if s in banned else "")
                          for s in sorted(signs, key=lambda x: -signs[x][SIGN])),
         "  звёздочкой помечены те, кому правило ЗАПРЕЩАЕТ подъём: %d из %d"
         % (len(banned), len(signs)),
         "",
         "%-7s %-9s %9s %7s %9s  %s" % ("доля", "запрет", "деньги,%", "дожила",
                                        "уровень", "лот поднят"),
         "-" * 86]
    for r in rows:
        L.append("%-7.0f%% %-9s %+9.1f %7s %9.0f%%  %s" % (
            r["share"] * 100, "по правилу" if r["no_lift"] else "нет",
            r["delta_pct"], "да" if r["alive"] else "НЕТ", r["worst_level_b"],
            ", ".join(r["lifted"]) or "никому"))
    L += ["-" * 86, "",
          "КОНТРОЛЬ: СЛУЧАЙНЫЙ ЗАПРЕТ ТОЙ ЖЕ ДЛИНЫ, %d жеребьёвок на долю" % DRAWS,
          "%-7s %10s %10s %12s %12s" % ("доля", "правило", "выжило", "медиана,%",
                                        "лучшая,%"),
          "-" * 58]
    for r in rows:
        c = ctrl.get(r["share"]) or []
        if not c:
            continue
        alive = sum(1 for x in c if x["alive"])
        ds = sorted(x["delta_pct"] for x in c)
        med = ds[len(ds) // 2] if ds else 0.0
        L.append("%-7.0f%% %10s %6d из %-2d %12.1f %12.1f" % (
            r["share"] * 100, "да" if r["alive"] else "НЕТ", alive, len(c), med,
            ds[-1] if ds else 0.0))
    L += ["-" * 58, "",
          "ЧИТАТЬ ТАК. Правило имеет смысл, только если оно спасает ТАМ, где случайный",
          "запрет той же длины НЕ спасает. Если случайные списки выживают так же часто,",
          "признак ни при чём: спасает само сокращение числа подъёмов, и тогда рычаг",
          "надо строить как ПОТОЛОК числа подъёмов, а не как фильтр по признаку."]
    return chr(10).join(L) + chr(10)


def self_test():
    import t319_floor_quality as q
    # ПОРОГ БЕРЁТСЯ ИЗ КОРПУСА, А НЕ ИЗ ГОЛОВЫ, и запрещает ВЕРХНИЙ хвост
    signs = {"A": {SIGN: 0.10}, "B": {SIGN: 0.50}, "C": {SIGN: 0.90},
             "D": {SIGN: 0.99}}
    banned, thr = rule_no_lift(signs)
    assert abs(thr - q.quantile(sorted(v[SIGN] for v in signs.values()), 0.75)) < 1e-12
    assert "D" in banned and "A" not in banned, (banned, thr)
    # ПУСТОЙ КОРПУС НЕ ПАДАЕТ И НЕ ЗАПРЕЩАЕТ НИКОМУ
    assert rule_no_lift({}) == ((), 0.0)
    # ГРАНИЦЫ ПОЛОВИН СОВПАДАЮТ С ТЕМИ, ЧТО РЕЖЕТ t286.holdout - иначе признак
    # считался бы на другой половине, чем выбирается состав, и суд стал бы ложью.
    legs = {"X": {"hours": [(0, -1.0, 1.0), (3600, -2.0, 1.0), (7200, -1.0, 1.0)],
                  "cycles": [(1800, 1.0)]}}
    lo, mid, hi = halves(legs)
    assert lo == 0 and hi == 7200 + 3600 and mid == lo + (hi - lo) // 2, (lo, mid, hi)
    # КОНТРОЛЬ НЕ ДЕЛАЕТСЯ, КОГДА ДЕЛАТЬ НЕЧЕГО: длина запрета больше пула
    assert control_draws({}, (), 0.5, 5, ["A", "B"]) == []
    assert control_draws({}, (), 0.5, 0, ["A", "B"]) == []
    print("самопроверка t328_lift_filter: OK")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profile", default="robo", choices=("robo", "cent", "alfa"))
    ap.add_argument("--shares", default=",".join(str(x) for x in SHARES))
    ap.add_argument("--draws", type=int, default=DRAWS)
    ap.add_argument("--out", default="")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    import t268_mutual_aid as m
    legs = m.load_legs(profile=a.profile)
    lo, mid, _hi = halves(legs)
    signs = signs_on_train(a.profile, lo, mid)
    banned, thr = rule_no_lift(signs)
    cut = DROP.get(a.profile, ())
    shares = [float(x) for x in a.shares.split(",")]
    rows, ctrl = [], {}
    for sh in shares:
        r = one_run(legs, cut, sh, banned)
        rows.append(r)
        print("[T-328] доля %.0f%%: деньги %+.1f%%, дожила %s, поднято %d"
              % (sh * 100, r["delta_pct"], "да" if r["alive"] else "НЕТ",
                 len(r["lifted"])), flush=True)
        pool = [s for s in signs if s not in cut]
        ctrl[sh] = control_draws(legs, cut, sh, len(banned), pool, draws=a.draws)
    txt = render(a.profile, thr, banned, signs, rows, ctrl)
    print(txt, end="")
    out = a.out or os.path.join(ROOT, "docs", "reports",
                                "T328_lift_filter_%s.txt" % a.profile)
    io.open(out, "w", encoding="utf-8", newline=chr(10)).write(txt)
    io.open(os.path.splitext(out)[0] + ".json", "w", encoding="utf-8",
            newline=chr(10)).write(json.dumps(
                {"profile": a.profile, "threshold": thr, "banned": list(banned),
                 "signs": {s: signs[s][SIGN] for s in signs},
                 "rows": rows, "control": {str(k): v for k, v in ctrl.items()}},
                ensure_ascii=False, indent=1))
    print("[T-328] отчёт:", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
