# -*- coding: utf-8 -*-
"""T-329: ПО КАКОМУ КРИТЕРИЮ СОБИРАТЬ СОСТАВ - турнир шести правил на половинах.

ВОПРОС ОПЕРАТОРА 16.09, после того как замер T-290 показал странное: состав с ЛУЧШЕЙ
диверсификацией (совместный пол 72% от суммы одиночных против 81%) проиграл по деньгам
на вложенный капитал. Значит "берём ноги, которые не проваливаются вместе" - не
критерий. А какой критерий?

ЧТО УЖЕ ИЗМЕРЕНО И ПОЧЕМУ ОТБРАСЫВАЕТСЯ:
  ОДИНОЧНОЕ доход/пол - порядок не тот: смена цели на корзинную переставила все 12 мест
    (T-272, ранговая корреляция 0.59, совпало 0 из 12).
  ДОХОД - лидер по доходу GBPCHF девятый по отношению (T-290).
  ДИВЕРСИФИКАЦИЯ - T-290 п.4: четвёрка лучше по доле (72% против 81%) и хуже по деньгам
    на четверть.
  ВКЛАД в доходность корзины (T-272) - считается СНЯТИЕМ ноги, а состав собирается
    ДОБАВЛЕНИЕМ; на честном суде T-271 отбор по нему не переносится (медиана 76 -> 75).

ЧТО ПРЕДЛАГАЕТСЯ ПРОВЕРИТЬ И ОТКУДА ЭТО ВЗЯЛОСЬ. Величина, которая в T-290 объяснила
результат ЗАДНИМ ЧИСЛОМ: ПРЕДЕЛЬНЫЙ доход на ПРЕДЕЛЬНЫЙ совместный пол. NZDCAD принесла
9 728 дохода и 6 138 прироста пола, то есть 1.58 против 3.05 у корзины без неё - и
именно поэтому не окупилась. Правило из этого: добавлять ногу, пока её предельное
отношение выше текущего отношения корзины. Здесь оно проверяется ВПЕРЁД, на второй
половине ленты, а не задним числом.

СУД ЧЕСТНЫЙ И ОДИНАКОВЫЙ ДЛЯ ВСЕХ: состав выбирается на ПЕРВОЙ половине, деньги
считаются на ВТОРОЙ, капитал у всех составов ОДИН (пол полного состава по первой
половине) - иначе сравнивались бы размеры ставки, а не правила отбора (T-286).
Лот не трогается: один опыт - один рычаг.

КОНТРОЛЬ ОБЯЗАТЕЛЕН. Случайные составы того же размера, 20 жеребьёвок. Без него нельзя
отличить "правило работает" от "любой состав такого размера работает" - этот урок
оплачен T-328, где признак сперва выглядел решающим, а на 12 ногах дал корреляцию
-0.13.

table:ok - здесь сравниваются ПРАВИЛА ОТБОРА по выведенным деньгам и выживанию на одной
и той же второй половине; парность обеспечена общим окном и общим капиталом, сделки в
колонке, доход ликвидационный (машина вывода считает баланс плюс плавающая).

    python -X utf8 scripts/t329_composition_criteria.py --profile robo
    python -X utf8 scripts/t329_composition_criteria.py --self-test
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

DRAWS = 20
SEED = 20260916


def halves(legs):
    """Границы половин - те же, что режет t286.holdout, чтобы суды были сравнимы."""
    lo = min(v["hours"][0][0] for v in legs.values())
    hi = max(v["hours"][-1][0] for v in legs.values()) + 3600
    return lo, lo + (hi - lo) // 2, hi


def slice_legs(legs, lo, hi):
    out = {}
    for s, v in legs.items():
        h = [(e, fl, mg) for e, fl, mg in v["hours"] if lo <= e < hi]
        if not h:
            continue
        out[s] = {"hours": h, "cycles": [(t, p) for t, p in v["cycles"] if lo <= t < hi]}
    return out


def income(legs, syms):
    """Закрытый доход состава за срез."""
    return sum(p for s in syms for _t, p in legs[s]["cycles"])


def rank_precheck(tr, te, syms, mode: str = "warn") -> dict:
    """ЕСТЬ ЛИ СИГНАЛ В САМОМ РАНЖИРОВАНИИ НОГ - спрашивается ДО отбора.

    ЗАЧЕМ ИМЕННО ЗДЕСЬ (17.09.2026). В тот же день измерено, что отбор лучшего по
    одной половине ленты для НАСТРОЕК несёт антисигнал: медиана случайно взятых
    кандидатов била медиану отобранных как лучшие на трёх ногах из пяти. Все правила
    этого модуля - marginal, value, ratio_top, solo, income - устроены ровно как
    "отбери лучшее по первой половине", и разница между ними и провалившимся отбором
    настроек ровно одна: здесь ранжируется СВОЙСТВО НОГИ, а не подогнанная настройка.
    Разницу нельзя держать в голове - её решает одно число, и стоит оно нуля машинного
    времени, потому что доходы половин уже посчитаны.

    Мера берётся по ОДИНОЧНОМУ доходу ноги: именно он стоит ключом сортировки во всех
    правилах. Замер 17.09 дал rho +0.95 (robo), +0.89 (cent), +0.83 (alfa) - ранг ноги
    переносится, и потому турнир имеет смысл; если на новой книге rho провалится, это
    видно ДО того, как состав будет предложен оператору.
    """
    import rank_signal
    a = [income(tr, [s]) for s in syms]
    b = [income(te, [s]) for s in syms]
    return rank_signal.check(a, b, "доход ноги", mode=mode)


_FLOOR_CACHE = {}


def floor_of(legs, syms):
    """Совместный пол состава, с памятью: один и тот же набор спрашивают десятки раз.

    Без памяти поиск с обменами не помещается в вечер: joint_capital идёт по всем
    часам всех ног, а жадность плюс обмены спрашивают сотни наборов.
    """
    import t268_mutual_aid as m
    if not syms:
        return 0.0
    key = (id(legs), frozenset(syms))
    v = _FLOOR_CACHE.get(key)
    if v is None:
        v = m.joint_capital({s: legs[s] for s in syms})
        _FLOOR_CACHE[key] = v
    return v


def solo_floor(legs, s):
    return floor_of(legs, [s])


# --- ПРАВИЛА ОТБОРА -----------------------------------------------------------------
# Каждое получает СРЕЗ ПЕРВОЙ ПОЛОВИНЫ и возвращает список ног. Ни одно не смеет
# смотреть во вторую половину - это и есть суть честного суда.

def pick_marginal(tr, budget):
    """ЖАДНО ПО ПРЕДЕЛЬНОМУ ДОХОДУ НА ПРЕДЕЛЬНЫЙ ПОЛ, пока состав ВЛЕЗАЕТ В ДЕПОЗИТ.

    ПОЧЕМУ ПОРОГ - ДЕПОЗИТ, А НЕ ОТНОШЕНИЕ (поправка 16.09, поймана мини-прогоном).
    Первая редакция останавливалась, когда предельное отношение падало ниже среднего по
    корзине. Это правило математически вырождено: предельные отношения идут по убыванию,
    значит оно обрывается на второй ноге ВСЕГДА и максимизирует доходность, а не деньги.
    Максимум доходности - это одна лучшая нога, то есть та самая вырожденная ветка
    "торговать меньше", за которую уже заплачено T-311.
    Настоящая задача оператора другая: депозит ФИКСИРОВАН и не вмещает всё. Значит это
    ранец: нога стоит ПРЕДЕЛЬНОГО пола и приносит доход, бюджет - депозит. Жадность по
    доходу на предельный пол и есть стандартное приближение ранца.
    Пол пересчитывается ПО СОВМЕСТНОЙ кривой на каждом шаге: вычитать нельзя, скидка
    несовпадения зависит от состава (T-290: 72% у четвёрки против 81% у тройки).
    """
    left = sorted(tr)
    chosen, cur_inc, cur_floor = [], 0.0, 0.0
    steps = []
    while left:
        best = None
        for s in left:
            f = floor_of(tr, chosen + [s])
            di = income(tr, [s])
            df = f - cur_floor
            if df <= 0:
                continue
            r = di / df
            if best is None or r > best[0]:
                best = (r, s, f, di, df)
        if best is None:
            break
        r, s, f, di, df = best
        cur_ratio = (cur_inc / cur_floor) if cur_floor else float("inf")
        if f > budget:
            # НЕ ВЛЕЗАЕТ - но, может быть, влезет ДРУГАЯ, менее доходная нога. Жадность
            # по отношению не обязана идти по возрастанию пола, поэтому перебираем
            # оставшихся и берём лучшую из ВЛЕЗАЮЩИХ, а не обрываемся на первой дорогой.
            alt = None
            for s2 in left:
                f2 = floor_of(tr, chosen + [s2])
                if f2 > budget:
                    continue
                di2, df2 = income(tr, [s2]), f2 - cur_floor
                if df2 <= 0:
                    continue
                r2 = di2 / df2
                if alt is None or r2 > alt[0]:
                    alt = (r2, s2, f2, di2, df2)
            if alt is None:
                steps.append({"sym": s, "marginal": r, "basket": cur_ratio,
                              "taken": False, "why": "не влезает в депозит"})
                break
            r, s, f, di, df = alt
        chosen.append(s)
        left.remove(s)
        cur_inc, cur_floor = cur_inc + di, f
        steps.append({"sym": s, "marginal": r, "basket": cur_ratio, "taken": True,
                      "floor": f})
    return chosen, steps


def take_while_fits(tr, order, budget):
    """Берём ноги из ПОРЯДКА, пока совместный пол влезает в депозит.

    Так каждое правило сводится к одному и тому же: порядок плюс общий бюджет. Иначе
    правила отличались бы ещё и числом ног, и сравнение мерило бы две вещи разом.
    Нога, которая не влезла, НЕ обрывает перебор: следующая может быть дешевле.
    """
    chosen = []
    for s in order:
        f = floor_of(tr, chosen + [s])
        if f <= budget:
            chosen.append(s)
    return chosen


def pick_value(tr, budget):
    """ЖАДНО ПО ДОХОДУ, пока влезает: прямое приближение ранца по ЦЕННОСТИ.

    ПОЧЕМУ ЭТО ПРАВИЛО ВООБЩЕ ПОЯВИЛОСЬ (16.09). Жадность по ОТНОШЕНИЮ проиграла и
    простым правилам, и медиане жребия: при доле 0.5 на robo двенадцать случайных
    составов из девятнадцати вывели больше. Диагноз виден на alfa: отношение
    награждает "дёшево" наравне с "продуктивно", и на НЕТЕСНОМ бюджете это покупает
    бесполезные ноги - правило взяло EURGBP (доход 44, "не торгует, а стоит" по T-290)
    вместо дорогой, но продуктивной EURCAD. В ранце жадность по отношению верна лишь
    когда бюджет ЖМЁТ; когда не жмёт - берут по ценности.
    """
    return take_while_fits(tr, sorted(tr, key=lambda s: -income(tr, [s])), budget)


def pick_ratio_top(tr, budget):
    """ОТНОШЕНИЕ, НО ТОЛЬКО СРЕДИ ПРОДУКТИВНЫХ - прицельный ремонт моего правила.

    Если диагноз верен ("отношение покупает дешёвую пустышку"), то запрет на ноги с
    доходом ниже медианы обязан его вылечить. Если не вылечит - диагноз неверен, и это
    отдельный ответ, а не неудача.
    """
    inc = {s: income(tr, [s]) for s in tr}
    med = sorted(inc.values())[len(inc) // 2] if inc else 0.0
    good = {s: v for s, v in tr.items() if inc[s] >= med}
    if not good:
        return []
    chosen, _ = pick_marginal(good, budget)
    return chosen


def pick_swap(tr, budget, passes=2):
    """ЦЕННОСТЬ ПЛЮС ОБМЕНЫ: прямая оптимизация того, что мерят, на ПЕРВОЙ половине.

    Старт - жадность по ценности, дальше одиночные обмены (убрать одну ногу, добавить
    другую), пока растут ВЫВЕДЕННЫЕ ДЕНЬГИ на обучающей половине при том же депозите.
    Это самое сильное, что можно сделать, не подглядывая во вторую половину, - и
    поэтому же самый прямой тест на подгонку: если правило, оптимизирующее ровно ту
    величину, которую судят, не переносится, то дело не в критерии.
    """
    import t268_mutual_aid as m

    def cash(syms):
        if not syms:
            return 0.0
        if floor_of(tr, syms) > budget:
            return -1.0
        return m.withdrawal_machine({s: tr[s] for s in syms}, budget)["cash_per_year"]

    cur = pick_value(tr, budget)
    best = cash(cur)
    for _p in range(passes):
        moved = False
        for out in list(cur):
            for inn in sorted(set(tr) - set(cur)):
                cand = sorted(set(cur) - {out} | {inn})
                c = cash(cand)
                if c > best:
                    cur, best, moved = cand, c, True
        if not moved:
            break
    return cur


def pick_contrib(tr, n):
    """По ВКЛАДУ в доходность корзины (цель T-272): берём n лучших."""
    def yld(d):
        if not d:
            return 0.0
        f = floor_of(tr, d)
        return (income(tr, d) / f) if f else 0.0
    base = yld(sorted(tr))
    sc = {s: base - yld([x for x in sorted(tr) if x != s]) for s in tr}
    return sorted(sc, key=lambda s: -sc[s])[:n]


def pick_solo(tr, n):
    """По ОДИНОЧНОМУ доход/пол - прежняя цель."""
    sc = {}
    for s in tr:
        f = solo_floor(tr, s)
        sc[s] = (income(tr, [s]) / f) if f else 0.0
    return sorted(sc, key=lambda s: -sc[s])[:n]


def pick_income(tr, n):
    """По ОДИНОЧНОМУ доходу - контроль 'лидер по доходу'."""
    return sorted(tr, key=lambda s: -income(tr, [s]))[:n]


def pick_diversify(tr, n):
    """ЖАДНО ПО ДИВЕРСИФИКАЦИИ: наименьшая доля совместного пола от суммы одиночных.

    Это правило, которое T-290 заподозрил в негодности; здесь оно судится наравне.
    """
    chosen = [max(tr, key=lambda s: income(tr, [s]))]
    while len(chosen) < n:
        best = None
        for s in sorted(set(tr) - set(chosen)):
            cand = chosen + [s]
            solo = sum(solo_floor(tr, x) for x in cand)
            share = (floor_of(tr, cand) / solo) if solo else 1.0
            if best is None or share < best[0]:
                best = (share, s)
        if best is None:
            break
        chosen.append(best[1])
    return chosen


def judge(te, syms, capital):
    """Вторая половина: выведенные деньги, выживание, сделки - при ОДНОМ капитале."""
    import t268_mutual_aid as m
    if not syms:
        return {"cash_per_year": 0.0, "alive": False, "worst_level": 0.0, "trades": 0,
                "floor_te": 0.0}
    d = {s: te[s] for s in syms if s in te}
    w = m.withdrawal_machine(d, capital)
    return {"cash_per_year": w["cash_per_year"], "alive": bool(w["alive"]),
            "worst_level": w["worst_level"],
            "trades": sum(len(te[s]["cycles"]) for s in d),
            "floor_te": floor_of(te, sorted(d))}


def self_test():
    # ЖАДНОЕ ПРАВИЛО ОБЯЗАНО ОСТАНОВИТЬСЯ, когда предельное отношение падает ниже
    # отношения корзины - иначе это не правило, а "взять всех".
    H = [(i * 3600, -100.0, 10.0) for i in range(24)]
    tr = {
        "GOOD": {"hours": [(e, fl, mg) for e, fl, mg in H],
                 "cycles": [(3600, 500.0)]},
        "BAD": {"hours": [(e, fl * 5, mg) for e, fl, mg in H],
                "cycles": [(3600, 50.0)]},
    }
    big = floor_of(tr, sorted(tr)) * 10
    chosen, steps = pick_marginal(tr, big)
    assert "GOOD" in chosen, chosen
    # ПРИ ЩЕДРОМ ДЕПОЗИТЕ берутся обе - это ранец, а не максимизация доходности
    assert "BAD" in chosen, ("при щедром депозите обязаны влезть обе", chosen)
    assert chosen.index("GOOD") < chosen.index("BAD"), ("порядок не по отношению", chosen)
    # ПРИ ТЕСНОМ ДЕПОЗИТЕ берётся только лучшая по отношению
    tight = floor_of(tr, ["GOOD"]) * 1.05
    ch2, st2 = pick_marginal(tr, tight)
    assert ch2 == ["GOOD"], (ch2, st2)
    assert any(not s.get("taken") for s in st2), "отказ по депозиту не записан"
    # ПОРЯДОК ПЛЮС БЮДЖЕТ: нога, не влезшая, не обрывает перебор
    assert take_while_fits(tr, ["BAD", "GOOD"], tight) == ["GOOD"], "перебор оборвался"
    # ПЕРВАЯ НОГА ПРИНИМАЕТСЯ ВСЕГДА: корзины ещё нет, сравнивать не с чем
    one = {"A": {"hours": H, "cycles": [(3600, 1.0)]}}
    ch, _ = pick_marginal(one, floor_of(one, ["A"]) * 2)
    assert ch == ["A"], ch
    # ОТБОР ПО ДОХОДУ И ПО ОДИНОЧНОМУ ОТНОШЕНИЮ - РАЗНЫЕ ПОРЯДКИ, иначе турнир пуст
    tr2 = dict(tr)
    tr2["RICH"] = {"hours": [(e, fl * 20, mg) for e, fl, mg in H],
                   "cycles": [(3600, 900.0)]}
    assert pick_income(tr2, 1) == ["RICH"], pick_income(tr2, 1)
    assert pick_solo(tr2, 1) == ["GOOD"], pick_solo(tr2, 1)
    # СРЕЗ ПОЛОВИН НЕ ТЕРЯЕТ НОГУ И НЕ ПУСКАЕТ ВТОРУЮ ПОЛОВИНУ В ПЕРВУЮ
    lo, mid, hi = halves(tr)
    a, b = slice_legs(tr, lo, mid), slice_legs(tr, mid, hi)
    assert set(a) == set(tr) and all(h[0] < mid for h in a["GOOD"]["hours"])
    assert all(h[0] >= mid for h in b["GOOD"]["hours"])
    # ЦЕННОСТЬ БЕРЁТ БОГАТУЮ ПЕРВОЙ, а отношение - выгодную; на этом наборе это
    # РАЗНЫЕ ноги, иначе новое правило было бы переименованием старого.
    assert pick_value(tr2, big)[0] == "RICH", pick_value(tr2, big)
    assert pick_marginal(tr2, big)[0][0] == "GOOD", pick_marginal(tr2, big)[0]
    # ПРИЦЕЛЬНЫЙ РЕМОНТ: ноги с доходом ниже медианы в отбор не попадают вовсе
    top = pick_ratio_top(tr2, big)
    assert "BAD" not in top, ("пустышка прошла фильтр продуктивности", top)
    # ОБМЕНЫ НЕ ВЫЛЕЗАЮТ ЗА ДЕПОЗИТ И НЕ ХУЖЕ СТАРТА на обучающей половине
    import t268_mutual_aid as _m
    sw = pick_swap(tr2, big)
    assert floor_of(tr2, sw) <= big, ("обмены вылезли за депозит", sw)
    c_sw = _m.withdrawal_machine({s: tr2[s] for s in sw}, big)["cash_per_year"]
    v = pick_value(tr2, big)
    c_v = _m.withdrawal_machine({s: tr2[s] for s in v}, big)["cash_per_year"]
    assert c_sw >= c_v - 1e-9, ("обмены ухудшили старт", c_sw, c_v)
    # ПАМЯТЬ ПОЛА НЕ ВРЁТ: тот же набор - то же число, порядок ног не важен
    a1 = floor_of(tr2, ["GOOD", "RICH"])
    a2 = floor_of(tr2, ["RICH", "GOOD"])
    assert abs(a1 - a2) < 1e-9, (a1, a2)
    print("самопроверка t329_composition_criteria: OK")
    return 0


def render(profile, rows, ctrl, capital, n_marg, per_rule=None):
    L = ["T-329: ПО КАКОМУ КРИТЕРИЮ СОБИРАТЬ СОСТАВ, профиль %s" % profile,
         "состав выбран на ПЕРВОЙ половине, деньги сочтены на ВТОРОЙ, капитал у всех",
         "один и тот же: %.0f (пол полного состава по первой половине)" % capital,
         "",
         "%-12s %4s %11s %7s %9s %10s %7s  %s" % ("правило", "ног", "выведено",
                                                  "дожила", "уровень", "он же обуч",
                                                  "сделок", "состав"),
         "-" * 110]
    for r in rows:
        L.append("%-12s %4d %11.0f %7s %8.0f%% %9.0f%% %7d  %s" % (
            r["rule"], len(r["legs"]), r["cash_per_year"],
            "да" if r["alive"] else "НЕТ", r["worst_level"],
            r.get("worst_level_tr", 0.0), r["trades"],
            ", ".join(r["legs"])[:34]))
    L += ["-" * 104, ""]
    if ctrl:
        alive = sum(1 for c in ctrl if c["alive"])
        cs = sorted(c["cash_per_year"] for c in ctrl)
        med = cs[len(cs) // 2]
        best = cs[-1]
        marg = next((r for r in rows if r["rule"] == "marginal"), None)
        L += ["КОНТРОЛЬ: %d СЛУЧАЙНЫХ СОСТАВОВ ТОГО ЖЕ РАЗМЕРА (%d ног)" % (len(ctrl), n_marg),
              "  дожили %d из %d; выведено медиана %.0f, лучший %.0f, худший %.0f"
              % (alive, len(ctrl), med, best, cs[0])]
        if marg:
            better = sum(1 for c in ctrl if c["cash_per_year"] > marg["cash_per_year"])
            L += ["  ПРАВИЛО ПРОТИВ ЖРЕБИЯ: случайных составов ЛУЧШЕ правила %d из %d"
                  % (better, len(ctrl)),
                  "  (если половина и больше - правило не отличается от жребия, и это"
                  "  ответ, а не неудача замера)"]
    if per_rule:
        L += ["", "КОНТРОЛЬ У КАЖДОГО ПРАВИЛА СВОЙ - жребий ТОГО ЖЕ РАЗМЕРА:",
              "%-11s %4s %10s %10s %10s %9s" % ("правило", "ног", "правило",
                                                "жребий мед", "жребий луч",
                                                "жребий лучше")]
        for name in sorted(per_rule, key=lambda x: -per_rule[x]["mine"]):
            c = per_rule[name]
            L.append("%-11s %4d %10.0f %10.0f %10.0f   %2d из %-2d%s" % (
                name, c["n"], c["mine"], c["median"], c["best"], c["better"],
                c["draws"], "" if c["mine_alive"] else "   (правило УМЕРЛО)"))
        L.append("  жребий выживает: " + ", ".join(
            "%s %d из %d" % (k, per_rule[k]["alive"], per_rule[k]["draws"])
            for k in sorted(per_rule)))
    L += ["",
          "ЧИТАТЬ ТАК: капитал у всех ОДИН, поэтому колонка 'выведено' сравнима прямо.",
          "Правило имеет смысл, только если оно бьёт и полный состав, и медиану жребия;",
          "победа над одним из двух ничего не решает."]
    return chr(10).join(L) + chr(10)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profile", default="robo", choices=("robo", "cent", "alfa"))
    ap.add_argument("--draws", type=int, default=DRAWS)
    ap.add_argument("--budget-share", type=float, default=0.5,
                    help="депозит опыта как доля пола ПОЛНОГО состава; смысл отбора "
                         "появляется только когда депозит НЕ вмещает всё")
    ap.add_argument("--with-swap", action="store_true",
                    help="вернуть правило обмена: выключено, потому что в девяти "
                         "клетках оно не сдвинуло состав ни разу, а стоит дороже всех")
    ap.add_argument("--out", default="")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    import t268_mutual_aid as m
    legs = m.load_legs(profile=a.profile)
    lo, mid, hi = halves(legs)
    tr, te = slice_legs(legs, lo, mid), slice_legs(legs, mid, hi)
    allsyms = sorted(set(tr) & set(te))
    tr = {s: tr[s] for s in allsyms}
    te = {s: te[s] for s in allsyms}
    capital = floor_of(tr, allsyms)
    print("[T-329] %s: ног %d, капитал по первой половине %.0f"
          % (a.profile, len(allsyms), capital), flush=True)
    # ПЕРВЫМ ДЕЛОМ - ПРИГОДНОСТЬ РАНЖИРОВАНИЯ, и только потом турнир правил.
    rank_precheck(tr, te, allsyms)

    budget = capital * a.budget_share
    print("[T-329] депозит опыта %.0f (%.0f%% от пола полного состава)"
          % (budget, 100.0 * a.budget_share), flush=True)
    marg, steps = pick_marginal(tr, budget)
    nall = len(allsyms)
    # ЗАПРЕТ ПО ПРИЗНАКУ КАЧЕСТВА ПОЛА - ПЕРЕНОС РЫЧАГА, А НЕ ПОВТОР ЗАМЕРА. T-328
    # измерил признак "вторая глубина к первой" как предохранитель для ЛОТА: ногу выше
    # q75 своей книги поднимать нельзя. Здесь тот же признак пробуется на ДРУГОМ рычаге
    # - на составе: не брать такую ногу вовсе. Перенос не очевиден и потому меряется:
    # у лота и у состава разные механизмы смерти, и признак мог быть верен для одного.
    # Признак считается ТОЛЬКО по первой половине - той же, на которой идёт отбор.
    banned, thr = (), 0.0
    try:
        import t328_lift_filter as f328
        signs = f328.signs_on_train(a.profile, lo, mid)
        banned, thr = f328.rule_no_lift(signs)
    except Exception as exc:                                   # noqa: BLE001
        print("[T-329] признак пола не посчитан (%s: %s) - правило income_safe выпадает"
              % (type(exc).__name__, str(exc)[:90]), flush=True)
    safe = [s for s in allsyms if s not in banned]
    print("[T-329] запрет по признаку пола (порог %.2f): %s"
          % (thr, ", ".join(banned) or "никого"), flush=True)
    rules = [("marginal", marg),
             ("value", pick_value(tr, budget)),
             ("ratio_top", pick_ratio_top(tr, budget)),
             ("contrib", take_while_fits(tr, pick_contrib(tr, nall), budget)),
             ("solo", take_while_fits(tr, pick_solo(tr, nall), budget)),
             ("income", take_while_fits(tr, pick_income(tr, nall), budget)),
             ("income_safe", take_while_fits(
                 tr, [x for x in pick_income(tr, nall) if x in safe], budget)),
             ("diversify", take_while_fits(tr, pick_diversify(tr, nall), budget)),
             ("all", allsyms)]
    # SWAP ВЫКЛЮЧЕН ЗАМЕРОМ, А НЕ ВКУСОМ. В девяти клетках предыдущего турнира
    # (три книги x три доли) обмен не сдвинул стартовый состав НИ РАЗУ, оставаясь при
    # этом самым дорогим правилом: два прохода по всем парам "внутри/снаружи", и
    # каждая проверка - пересчёт joint_capital, который не аддитивен. Вернуть можно
    # флагом --with-swap; тогда правило встаёт на своё прежнее место в списке.
    if a.with_swap:
        rules.insert(3, ("swap", pick_swap(tr, budget)))
    rows = []
    import t268_mutual_aid as _m
    for name, syms in rules:
        r = judge(te, sorted(syms), budget)
        r["floor_tr"] = floor_of(tr, sorted(syms))
        r["fits"] = r["floor_tr"] <= budget
        # УРОВЕНЬ МАРЖИ НА ОБУЧАЮЩЕЙ ПОЛОВИНЕ - единственный сигнал выживания, который
        # доступен ДО суда. Вопрос, ради которого он здесь: можно ли было предвидеть
        # смерть состава, не заглядывая во вторую половину. Если нельзя - значит
        # выживание нельзя отобрать, и остаётся только не тратить весь депозит.
        if syms:
            w = _m.withdrawal_machine({s: tr[s] for s in sorted(syms) if s in tr}, budget)
            r["worst_level_tr"] = w["worst_level"]
            r["alive_tr"] = bool(w["alive"])
        else:
            r["worst_level_tr"], r["alive_tr"] = 0.0, False
        r["rule"], r["legs"] = name, sorted(syms)
        rows.append(r)
        print("[T-329] %-10s ног %2d -> выведено %.0f, дожила %s"
              % (name, len(syms), r["cash_per_year"], "да" if r["alive"] else "НЕТ"),
              flush=True)
    # КОНТРОЛЬ У КАЖДОГО ПРАВИЛА СВОЙ (поправка 16.09, поймана на первом расширенном
    # прогоне). Первая редакция тянула жребий ОДНОГО размера - размера моего правила, -
    # а правила выбирают РАЗНОЕ число ног: сравнение с таким жребием честно ровно для
    # одного из них, а для остальных мерит заодно и размер состава.
    rnd = random.Random(SEED)
    per_rule = {}
    for name, syms in rules:
        if name == "all":
            continue
        k = len(syms)
        if not k:
            continue
        draws = []
        for _i in range(a.draws):
            for _try in range(300):
                pick = rnd.sample(allsyms, k)
                if floor_of(tr, sorted(pick)) <= budget:
                    break
            else:
                continue
            c = judge(te, sorted(pick), budget)
            c["legs"] = sorted(pick)
            draws.append(c)
        if draws:
            cs = sorted(x["cash_per_year"] for x in draws)
            mine = next(r["cash_per_year"] for r in rows if r["rule"] == name)
            alive_me = next(r["alive"] for r in rows if r["rule"] == name)
            per_rule[name] = {
                "n": k, "draws": len(draws),
                "median": cs[len(cs) // 2], "best": cs[-1],
                "alive": sum(1 for x in draws if x["alive"]),
                "better": sum(1 for x in draws if x["cash_per_year"] > mine),
                "mine": mine, "mine_alive": alive_me}
    ctrl = []
    n = len(marg) or 1
    for _i in range(a.draws):
        # СЛУЧАЙНЫЙ СОСТАВ ТОГО ЖЕ РАЗМЕРА И ТОЖЕ ВЛЕЗАЮЩИЙ В ДЕПОЗИТ: иначе жребий
        # судился бы в других условиях, чем правила, и контроль ничего не значил бы.
        for _try in range(200):
            pick = rnd.sample(allsyms, n)
            if floor_of(tr, sorted(pick)) <= budget:
                break
        else:
            continue
        c = judge(te, sorted(pick), budget)
        c["legs"] = sorted(pick)
        ctrl.append(c)
    txt = render(a.profile, rows, ctrl, budget, n, per_rule)
    print(txt, end="")
    out = a.out or os.path.join(ROOT, "docs", "reports",
                                "T329_composition_criteria_%s.txt" % a.profile)
    io.open(out, "w", encoding="utf-8", newline=chr(10)).write(txt)
    io.open(os.path.splitext(out)[0] + ".json", "w", encoding="utf-8",
            newline=chr(10)).write(json.dumps(
                {"profile": a.profile, "capital_full": capital, "budget": budget,
                 "budget_share": a.budget_share, "rows": rows,
                 "banned_by_floor_sign": list(banned), "floor_sign_threshold": thr,
                 "control": ctrl, "control_per_rule": per_rule,
                 "marginal_steps": steps},
                ensure_ascii=False, indent=1))
    print("[T-329] отчёт:", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
