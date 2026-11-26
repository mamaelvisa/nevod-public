# -*- coding: utf-8 -*-
"""T-331: предложение книги оператору - состав, депозит, ожидаемый вывод, риск.

ЗАЧЕМ. Два дня измерений дали куски ответа, но ни один из них не отвечает на вопрос,
который оператор задаёт с самого начала: ЧТО торговать и при КАКОМ депозите. Куски
такие, и все они измерены, а не выбраны по вкусу:

  * книга - 16 ног профиля robo (T-330);
  * правило состава - отбор по ДОХОДУ ноги с запретом ног, у которых признак
    "вторая глубина к первой" выше q75 своей книги (T-329 x T-328). Отбор по доходу
    бил случайный состав того же размера в 7 клетках турнира из 9; запрет снизил
    смертность с 3 клеток из 9 до 1 и в спасённых клетках дал БОЛЬШЕ денег;
  * судья - машина вывода t268: выводится СВОБОДНАЯ маржа, а не эквити;
  * отбор идёт по ПЕРВОЙ половине ленты, деньги считаются на ВТОРОЙ.

ЧЕГО ЭТОТ ПРИБОР НЕ ДЕЛАЕТ, и это написано в самом отчёте, а не в оговорке:
  * он не обещает выживания. 17.09 измерено: запас маржи на обучающей половине НЕ
    предсказывает смерть на чужой (выше медианы запаса умерло 8 составов из 28, ниже
    медианы - 7 из 28). Поэтому в таблице стоит факт выживания на второй половине, а
    не прогноз;
  * он считает СВЕДЕНИЕМ независимых ног, а не общим счётом. На месячном окне обе
    модели по закрытым деньгам сходятся в пределах 0.55% депозита, но на тесном
    депозите общий счёт ликвидировался там, где сведение показывало запас. Годовой
    прогон общего счёта - долг T-278.

    python -X utf8 scripts/t331_book_offer.py --profile robo
    python -X utf8 scripts/t331_book_offer.py --self-test
"""
import argparse
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

#: доли пола полного состава, на которых считается предложение
SHARES = (0.3, 0.5, 0.7, 1.0)


def halves(legs):
    """Границы половин - те же, что режет t286.holdout и турнир T-329."""
    lo = min(v["hours"][0][0] for v in legs.values())
    hi = max(v["hours"][-1][0] for v in legs.values()) + 3600
    return lo, lo + (hi - lo) // 2, hi


def slice_legs(legs, lo, hi):
    out = {}
    for s, v in legs.items():
        hrs = [h for h in v["hours"] if lo <= h[0] < hi]
        cyc = [c for c in v["cycles"] if lo <= c[0] < hi]
        if hrs:
            out[s] = {"hours": hrs, "cycles": cyc, "plank": v.get("plank")}
    return out


def banned_legs(profile: str, lo: int, mid: int):
    """Запрет по признаку качества пола, СЧИТАННЫЙ ТОЛЬКО ПО ПЕРВОЙ ПОЛОВИНЕ."""
    try:
        import t328_lift_filter as f328
        signs = f328.signs_on_train(profile, lo, mid)
        banned, thr = f328.rule_no_lift(signs)
        return tuple(banned), float(thr)
    except Exception as exc:                                   # noqa: BLE001
        print("[T-331] признак пола не посчитан (%s) - запрет пуст"
              % type(exc).__name__, flush=True)
        return (), 0.0


def pick(tr, budget, banned, cap: float = 0.0):
    """Правило: по ДОХОДУ ноги, мимо запрещённых, пока совместный пол влезает.

    CAP (доля депозита) - ВТОРОЙ предохранитель, добавленный 17.09 по замеру: состав
    на доле 0.5 убивала ОДНА нога, GBPCHF, чей одиночный пол 17 395 при депозите
    15 841. Признак качества пола её не ловит - патология другая, не глубина
    повторов, а РАЗМЕР. При cap > 0 нога не берётся, если её ОДИНОЧНЫЙ пол больше
    cap * депозит. Ноль выключает предохранитель.
    """
    import t268_mutual_aid as m
    order = sorted((s for s in tr if s not in banned),
                   key=lambda s: -sum(c[1] for c in tr[s]["cycles"]))
    chosen = []
    for s in order:
        if cap > 0.0 and m.joint_capital({s: tr[s]}) > cap * budget:
            continue
        if m.joint_capital({k: tr[k] for k in chosen + [s]}) <= budget:
            chosen.append(s)
    return chosen


def offer(profile: str = "robo", shares=SHARES, cap: float = 0.0,
          flip: bool = False) -> dict:
    """flip=True меняет половины местами: отбор на ВТОРОЙ, деньги на ПЕРВОЙ.

    ЗАЧЕМ. Полоса смерти найдена на одном разрезе ленты. Если она свойство КОРПУСА,
    она останется и при обратном разрезе; если она свойство той половины, на которой
    шёл отбор, - исчезнет или переедет. Проверка бесплатна: кривые уже посчитаны.
    """
    import t268_mutual_aid as m
    legs = m.load_legs(profile=profile)
    lo, mid, hi = halves(legs)
    tr, te = slice_legs(legs, lo, mid), slice_legs(legs, mid, hi)
    if flip:
        tr, te = te, tr
    syms = sorted(set(tr) & set(te))
    tr = {s: tr[s] for s in syms}
    te = {s: te[s] for s in syms}
    full_floor = m.joint_capital(tr)
    # ПРЕДПРОВЕРКА РАНЖИРОВАНИЯ СТОИТ ДО ОТБОРА, А НЕ ПОСЛЕ (правило 17.09). Мы
    # ранжируем ноги по доходу - значит обязаны показать, что этот порядок вообще
    # переносится. Замер: rho +0.95 на robo, +0.89 на cent, +0.83 на alfa при цене
    # переноса впятеро меньше разброса, то есть ранг пригоден. Тот же прибор
    # запрещает ранжировать ГЕОМЕТРИЮ (T-274: rho от -0.55 до +0.72, 4 ноги из 5).
    import rank_signal as RS
    sig = RS.signal([sum(c[1] for c in tr[x]["cycles"]) for x in syms],
                    [sum(c[1] for c in te[x]["cycles"]) for x in syms],
                    "доход ноги/%s" % profile)
    print("[T-331] предпроверка ранга: %s" % sig["verdict"], flush=True)
    # ПРИЗНАК СЧИТАЕТСЯ ПО ТОЙ ЖЕ ПОЛОВИНЕ, ЧТО И ОТБОР - иначе запрет знал бы
    # будущее, и обратный разрез перестал бы быть проверкой.
    banned, thr = banned_legs(profile, mid, hi) if flip else banned_legs(profile, lo, mid)
    rows = []
    for share in shares:
        budget = full_floor * float(share)
        chosen = pick(tr, budget, banned, cap)
        if not chosen:
            continue
        sub = {s: te[s] for s in chosen}
        w = m.withdrawal_machine(sub, budget)
        rows.append({"share": float(share), "deposit": round(budget, 0),
                     "legs": chosen, "n": len(chosen),
                     "cash_per_year": w["cash_per_year"], "yield_pct": w["yield_pct"],
                     "dry_share": w["dry_share"], "longest_dry": w["longest_dry"],
                     "payouts": w["payouts"], "worst_level": w["worst_level"],
                     "alive": bool(w["alive"]), "pay_median": w["pay_median"]})
    return {"profile": profile, "book": syms, "full_floor": round(full_floor, 0),
            "banned": list(banned), "threshold": thr, "cap": cap, "flip": bool(flip),
            "rank_signal": sig, "rows": rows}


def explain_death(profile: str, share: float) -> dict:
    """КТО ИМЕННО УБИЛ СОСТАВ: снимаем по одной ноге и смотрим, оживает ли корзина.

    Вопрос не праздный: таблица предложения показала, что умирает СЕРЕДИНА долей, а
    не край, и объяснение "правило набирает другой состав" верно, но не называет
    ВИНОВНИКА. Снятие по одной - самый прямой вопрос, и он стоит секунды, потому что
    кривые уже посчитаны.

    ДЕПОЗИТ НЕ МЕНЯЕТСЯ ПРИ СНЯТИИ. Иначе сравнивались бы разные ставки: освободить
    пол и тут же уменьшить депозит - это другой опыт (он измерен в T-286).
    """
    import t268_mutual_aid as m
    legs = m.load_legs(profile=profile)
    lo, mid, hi = halves(legs)
    tr, te = slice_legs(legs, lo, mid), slice_legs(legs, mid, hi)
    syms = sorted(set(tr) & set(te))
    tr = {s: tr[s] for s in syms}
    te = {s: te[s] for s in syms}
    budget = m.joint_capital(tr) * float(share)
    banned, _thr = banned_legs(profile, lo, mid)
    chosen = pick(tr, budget, banned)
    base = m.withdrawal_machine({s: te[s] for s in chosen}, budget)
    out = {"share": share, "deposit": round(budget, 0), "legs": chosen,
           "base": {"cash_per_year": base["cash_per_year"],
                    "worst_level": base["worst_level"], "alive": bool(base["alive"])},
           "drop": []}
    for s in chosen:
        rest = [x for x in chosen if x != s]
        if not rest:
            continue
        w = m.withdrawal_machine({k: te[k] for k in rest}, budget)
        out["drop"].append({"dropped": s, "cash_per_year": w["cash_per_year"],
                            "worst_level": w["worst_level"], "alive": bool(w["alive"])})
    out["drop"].sort(key=lambda r: -r["cash_per_year"])
    return out


def render_death(d: dict) -> str:
    """table:ok - таблица ОПИСАТЕЛЬНАЯ: одна корзина без одной ноги, а не две руки
    одного прогона. Деньги и уровень маржи разложены, состав назван целиком."""
    L = ["КТО УБИЛ СОСТАВ (T-331), доля %.0f%%, депозит %.0f" % (
        100 * d["share"], d["deposit"]),
        "состав: %s" % ", ".join(d["legs"]),
        "база: вывод %.0f в год, уровень %.0f%%, %s" % (
            d["base"]["cash_per_year"], d["base"]["worst_level"],
            "жива" if d["base"]["alive"] else "МЁРТВА"),
        "",
        "%-10s %13s %10s %8s" % ("снята нога", "вывод в год", "уровень", "жива"),
        "-" * 46]
    for r in d["drop"]:
        L.append("%-10s %13.0f %9.0f%% %8s" % (
            r["dropped"], r["cash_per_year"], r["worst_level"],
            "да" if r["alive"] else "НЕТ"))
    L += ["-" * 46, ""]
    saved = [r for r in d["drop"] if r["alive"]]
    if not d["base"]["alive"]:
        L.append("ОЖИВЛЯЕТ СНЯТИЕ: %s" % (
            ", ".join("%s (вывод %.0f)" % (r["dropped"], r["cash_per_year"])
                      for r in saved) or "НИКАКОЕ - виновата не одна нога"))
    L += ["",
          "ДЕПОЗИТ ПРИ СНЯТИИ НЕ МЕНЯЛСЯ: освободить пол и тут же уменьшить депозит -",
          "это другой опыт, и он уже измерен (T-286: снятие само по себе проигрывает",
          "всегда, деньги даёт повторное вложение освободившегося пола)."]
    return chr(10).join(L) + chr(10)


def survival_deposit(profile: str = "robo", cap: float = 0.0,
                     flip: bool = False, lo_mult: float = 0.05,
                     hi_mult: float = 3.0, steps: int = 18) -> dict:
    """МИНИМАЛЬНЫЙ ДЕПОЗИТ, ПРИ КОТОРОМ СОСТАВ ПЕРЕЖИВАЕТ ЧУЖУЮ ПОЛОВИНУ.

    ЗАЧЕМ ИМЕННО ЭТО ЧИСЛО. 17.09 выяснилось, что "полоса разоряющих депозитов" -
    это один час одного дня (2024-08-05). Значит вопрос "какая доля пола безопасна"
    поставлен неверно: безопасность покупается не долей, а способностью пережить
    СОБЫТИЕ. Двоичный поиск по депозиту отвечает прямо и стоит секунды.

    СОСТАВ ФИКСИРОВАН на всём поиске - тот, что правило набирает при ПОЛНОМ поле.
    Иначе менялись бы разом две вещи (деньги и состав), и число не значило бы ничего.
    """
    import t268_mutual_aid as m
    legs = m.load_legs(profile=profile)
    lo, mid, hi = halves(legs)
    tr, te = slice_legs(legs, lo, mid), slice_legs(legs, mid, hi)
    if flip:
        tr, te = te, tr
    syms = sorted(set(tr) & set(te))
    tr = {s: tr[s] for s in syms}
    te = {s: te[s] for s in syms}
    full = m.joint_capital(tr)
    banned, _thr = banned_legs(profile, mid, hi) if flip else banned_legs(profile, lo, mid)
    chosen = pick(tr, full, banned, cap)
    sub = {s: te[s] for s in chosen}
    a, b = full * lo_mult, full * hi_mult
    if m.withdrawal_machine(sub, b)["alive"] is False:
        return {"profile": profile, "legs": chosen, "full_floor": round(full, 0),
                "min_deposit": None, "note": "не выживает даже при %.0f" % b}
    if m.withdrawal_machine(sub, a)["alive"]:
        return {"profile": profile, "legs": chosen, "full_floor": round(full, 0),
                "min_deposit": round(a, 0), "ratio": round(a / full, 3),
                "note": "выживает уже при нижней границе поиска"}
    for _ in range(int(steps)):
        mid_dep = 0.5 * (a + b)
        if m.withdrawal_machine(sub, mid_dep)["alive"]:
            b = mid_dep
        else:
            a = mid_dep
    w = m.withdrawal_machine(sub, b)
    return {"profile": profile, "legs": chosen, "n": len(chosen),
            "full_floor": round(full, 0), "min_deposit": round(b, 0),
            "ratio": round(b / full, 3), "cash_per_year": w["cash_per_year"],
            "yield_pct": w["yield_pct"], "worst_level": w["worst_level"],
            "cap": cap, "flip": bool(flip)}


def render_survival(d: dict) -> str:
    """table:ok - это одно число с пояснением, а не таблица сравнения рук."""
    L = ["МИНИМАЛЬНЫЙ ДЕПОЗИТ, ПЕРЕЖИВАЮЩИЙ ЧУЖУЮ ПОЛОВИНУ (T-331), профиль %s"
         % d["profile"],
         "состав фиксирован на всём поиске: %d ног при полном поле" % (d.get("n") or 0),
         "предохранитель по размеру: %s" % ("нет" if not d.get("cap")
                                            else "%.2f" % d["cap"]),
         ""]
    if not d.get("min_deposit"):
        L.append(d.get("note") or "не найден")
        return chr(10).join(L) + chr(10)
    L += ["пол полного состава по своей половине: %.0f" % d["full_floor"],
          "МИНИМАЛЬНЫЙ ВЫЖИВАЮЩИЙ ДЕПОЗИТ: %.0f, то есть %.2f от пола"
          % (d["min_deposit"], d.get("ratio") or 0),
          "на нём: вывод %.0f в год (%.0f%% годовых), худший уровень маржи %.0f%%"
          % (d.get("cash_per_year") or 0, d.get("yield_pct") or 0,
             d.get("worst_level") or 0),
          "",
          "состав: %s" % ", ".join(d.get("legs") or []),
          "",
          "ЧИТАТЬ ТАК: это минимум, переживший ОДНО наблюдённое событие (2024-08-05).",
          "Не запас прочности на будущее: события крупнее в корпусе не встречалось, и",
          "хвост такого распределения не оценивается по одному наблюдению."]
    return chr(10).join(L) + chr(10)


def render(d: dict) -> str:
    """table:ok - таблица ОПИСАТЕЛЬНАЯ (одно правило на разных депозитах), а не
    сравнение двух рук; парного счёта у неё не бывает по построению. Столбец сделок
    заменён столбцом ВЫПЛАТ: предложение меряется выплатами, а не оборотом."""
    L = ["ПРЕДЛОЖЕНИЕ КНИГИ (T-331), профиль %s" % d["profile"],
         ("состав выбран по ВТОРОЙ половине ленты, деньги сочтены на ПЕРВОЙ "
          "(ОБРАТНЫЙ разрез)") if d.get("flip") else
         "состав выбран по ПЕРВОЙ половине ленты, деньги сочтены на ВТОРОЙ",
         "книга %d ног; пол полного состава по первой половине %s" % (
             len(d["book"]), "{:,.0f}".format(d["full_floor"]).replace(",", " ")),
         "запрет по признаку качества пола (порог %.2f): %s" % (
             d["threshold"], ", ".join(d["banned"]) or "никого"),
         "ПРЕДПРОВЕРКА РАНГА (шаг перед отбором): %s" % (
             ("rho %+.3f, drift/spread %s -> %s" % (
                 (d.get("rank_signal") or {}).get("rho", 0.0),
                 (d.get("rank_signal") or {}).get("ratio"),
                 (d.get("rank_signal") or {}).get("verdict", "-")))
             if d.get("rank_signal") else "не считана"),
         "",
         "%8s %10s %4s %11s %8s %8s %7s %8s %7s" % (
             "доля", "депозит", "ног", "вывод в год", "годовых", "пустых",
             "засуха", "уровень", "жива"),
         "-" * 82]
    for r in d["rows"]:
        L.append("%7.0f%% %10.0f %4d %11.0f %7.0f%% %7.0f%% %7d %7.0f%% %7s" % (
            100 * r["share"], r["deposit"], r["n"], r["cash_per_year"],
            r["yield_pct"], r["dry_share"], r["longest_dry"], r["worst_level"],
            "да" if r["alive"] else "НЕТ"))
    L += ["-" * 82, ""]
    for r in d["rows"]:
        L.append("%3.0f%%: %s" % (100 * r["share"], ", ".join(r["legs"])))
    dead = [r for r in d["rows"] if not r["alive"]]
    alive = [r for r in d["rows"] if r["alive"]]
    L += [""]
    if dead and alive:
        L += ["ГЛАВНОЕ ПРЕДУПРЕЖДЕНИЕ: ЗАВИСИМОСТЬ НЕ МОНОТОННА. Умерли доли %s, а"
              % ", ".join("%.0f%%" % (100 * r["share"]) for r in dead),
              "большие доли живы. Значит 'положить больше денег' само по себе не",
              "делает корзину безопаснее: меняется не только запас, но и СОСТАВ,",
              "который правило набирает под этот депозит.", ""]
    L += ["ЧТО ЗНАЧИТ СТОЛБЕЦ 'ГОДОВЫХ': это ВЫВЕДЕННЫЕ деньги за год к депозиту, на",
          "бэктесте и на модели сведения. Это не доходность счёта и не обещание: в",
          "числителе снятая СВОБОДНАЯ маржа, в знаменателе депозит, который эту",
          "маржу и связывал. Проскальзывания перезапуска, простоев и переобучения",
          "здесь нет вовсе.",
          "",
          "ЧТО ЗДЕСЬ НЕ ОБЕЩАНО. Выживание не предсказывается: 17.09 измерено, что",
          "запас маржи на обучающей половине не отличает выживших от умерших (выше",
          "медианы запаса умерло 8 составов из 28, ниже - 7 из 28). Столбец 'жива' -",
          "это ФАКТ на второй половине, а не прогноз на будущее.",
          "",
          "СЧЁТ ВЕДЁТСЯ СВЕДЕНИЕМ независимых ног. На месячном окне сведение и",
          "настоящий общий счёт по ЗАКРЫТЫМ деньгам сходятся в пределах 0.55%",
          "депозита, но на тесном депозите общий счёт ликвидировался там, где",
          "сведение показывало запас. Годовой прогон общего счёта - долг T-278."]
    return chr(10).join(L) + chr(10)


def self_test() -> int:
    legs = {"A": {"hours": [(i * 3600, -1.0, 2.0) for i in range(100)],
                  "cycles": [(i * 3600, 1.0) for i in range(1, 50)], "plank": {}},
            "B": {"hours": [(i * 3600, -2.0, 3.0) for i in range(100)],
                  "cycles": [(i * 3600, 5.0) for i in range(1, 50)], "plank": {}}}
    lo, mid, hi = halves(legs)
    assert lo == 0 and hi == 99 * 3600 + 3600, (lo, hi)
    tr = slice_legs(legs, lo, mid)
    assert set(tr) == {"A", "B"} and len(tr["A"]["hours"]) == 50, len(tr["A"]["hours"])
    # ПРАВИЛО БЕРЁТ ПО ДОХОДУ И ОБХОДИТ ЗАПРЕЩЁННЫХ
    got = pick(tr, 10 ** 9, banned=())
    assert got[0] == "B", got          # у B доход больше
    # ПРЕДОХРАНИТЕЛЬ ПО РАЗМЕРУ НЕ ПУСКАЕТ НОГУ С БОЛЬШИМ ОДИНОЧНЫМ ПОЛОМ
    big = pick(tr, 10 ** 9, banned=(), cap=1e-12)
    assert big == [], big
    got2 = pick(tr, 10 ** 9, banned=("B",))
    assert got2 == ["A"], got2
    # БЮДЖЕТ НОЛЬ - НИКОГО
    assert pick(tr, 0.0, ()) == []
    txt = render({"profile": "x", "book": ["A", "B"], "full_floor": 100.0,
                  "banned": ["B"], "threshold": 0.9,
                  "rows": [{"share": 0.5, "deposit": 50.0, "legs": ["A"], "n": 1,
                            "cash_per_year": 10.0, "yield_pct": 20.0,
                            "dry_share": 16.0, "longest_dry": 2, "payouts": 5,
                            "worst_level": 300.0, "alive": True, "pay_median": 2.0}]})
    assert "ПРЕДЛОЖЕНИЕ КНИГИ" in txt and "не обещано" in txt.lower(), txt
    assert "ГОДОВЫХ" in txt, txt
    # НЕМОНОТОННОСТЬ ПЕЧАТАЕТСЯ, ТОЛЬКО ЕСЛИ ОНА ЕСТЬ
    t2 = render({"profile": "x", "book": ["A"], "full_floor": 100.0, "banned": [],
                 "threshold": 0.9,
                 "rows": [{"share": 0.5, "deposit": 50.0, "legs": ["A"], "n": 1,
                           "cash_per_year": 1.0, "yield_pct": 2.0, "dry_share": 1.0,
                           "longest_dry": 0, "payouts": 1, "worst_level": 10.0,
                           "alive": False, "pay_median": 1.0},
                          {"share": 1.0, "deposit": 100.0, "legs": ["A"], "n": 1,
                           "cash_per_year": 9.0, "yield_pct": 9.0, "dry_share": 1.0,
                           "longest_dry": 0, "payouts": 1, "worst_level": 300.0,
                           "alive": True, "pay_median": 1.0}]})
    assert "НЕ МОНОТОННА" in t2, t2
    assert "НЕ МОНОТОННА" not in txt, txt
    td = render_death({"share": 0.5, "deposit": 100.0, "legs": ["A", "B"],
                       "base": {"cash_per_year": 1.0, "worst_level": 10.0,
                                "alive": False},
                       "drop": [{"dropped": "B", "cash_per_year": 9.0,
                                 "worst_level": 300.0, "alive": True},
                                {"dropped": "A", "cash_per_year": 0.5,
                                 "worst_level": 9.0, "alive": False}]})
    assert "ОЖИВЛЯЕТ СНЯТИЕ: B" in td, td
    assert "выплат" in txt.lower() or "вывод" in txt.lower()
    print("самопроверка t331_book_offer: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profile", default="robo", choices=("robo", "cent", "alfa"))
    ap.add_argument("--shares", default=",".join(str(x) for x in SHARES))
    ap.add_argument("--flip", action="store_true",
                    help="обратный разрез: отбор на ВТОРОЙ половине, деньги на ПЕРВОЙ")
    ap.add_argument("--cap", type=float, default=0.0,
                    help="предохранитель по РАЗМЕРУ: доля депозита, выше которой "
                         "одиночный пол ноги не пускает её в состав")
    ap.add_argument("--survival", action="store_true",
                    help="минимальный депозит, переживающий чужую половину")
    ap.add_argument("--explain-death", type=float, default=0.0,
                    help="кто убил состав на этой доле: снятие по одной ноге")
    ap.add_argument("--out", default="")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.survival:
        d = survival_deposit(a.profile, a.cap, a.flip)
        txt = render_survival(d)
        print(txt, end="")
        out = a.out or os.path.join(ROOT, "docs", "reports",
                                    "T331_survival_%s.txt" % a.profile)
        io.open(out, "w", encoding="utf-8", newline=chr(10)).write(txt)
        io.open(os.path.splitext(out)[0] + ".json", "w", encoding="utf-8",
                newline=chr(10)).write(json.dumps(d, ensure_ascii=False, indent=1))
        print("отчёт:", out)
        return 0
    if a.explain_death:
        d = explain_death(a.profile, a.explain_death)
        txt = render_death(d)
        print(txt, end="")
        out = a.out or os.path.join(
            ROOT, "docs", "reports",
            "T331_death_%s_s%s.txt" % (a.profile, ("%.2f" % a.explain_death)))
        io.open(out, "w", encoding="utf-8", newline=chr(10)).write(txt)
        io.open(os.path.splitext(out)[0] + ".json", "w", encoding="utf-8",
                newline=chr(10)).write(json.dumps(d, ensure_ascii=False, indent=1))
        print("отчёт:", out)
        return 0
    shares = [float(x) for x in a.shares.split(",") if x.strip()]
    d = offer(a.profile, shares, a.cap, a.flip)
    txt = render(d)
    print(txt, end="")
    out = a.out or os.path.join(
        ROOT, "docs", "reports",
        "T331_book_offer_%s%s%s.txt" % (
            a.profile, "" if not a.cap else "_cap%02d" % int(a.cap * 100),
            "_flip" if a.flip else ""))
    io.open(out, "w", encoding="utf-8", newline=chr(10)).write(txt)
    io.open(os.path.splitext(out)[0] + ".json", "w", encoding="utf-8",
            newline=chr(10)).write(json.dumps(d, ensure_ascii=False, indent=1))
    print("отчёт:", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
