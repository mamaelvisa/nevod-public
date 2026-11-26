# -*- coding: utf-8 -*-
"""ГДЕ У ЧЕМПИОНА НА САМОМ ДЕЛЕ ЛЕЖИТ ЭКСПОЗИЦИЯ: взвод считается из данных.

ЗАЧЕМ ЗАВЕДЁН, И ЭТО ОПЛАЧЕНО МИНИ-ПРОГОНОМ 19.09. Кампания T-351 была
нарисована со взводом {8, 12, потолок минус один}, потому что потолок колен в
конфиге равен 15, а перепись лестницы (T351_ladder_census) намерила плоский
хвост на 52.6-66.0% лестницы. Мини-прогон на двух руках вернул руку рычага БИТ
В БИТ равной контролю: 6601 против 6601, 5486 циклов против 5486. Рычаг не
взвёлся НИ РАЗУ.

Причина найдена счётом по карточке: чемпион AUDCAD за четыре года и 5931 корзину
не заходит глубже ДЕСЯТИ колен при потолке пятнадцать. Взвод на 14 и на 12 мёртв
структурно, взвод на 8 достаётся семнадцати корзинам из 5931.

ЧЕМ Я ОШИБСЯ, ИМЕННО. Перепись лестницы считала ГЕОМЕТРИЮ: на каком колене
мартингейл упирается в лотовый кап. Она считалась по пулу T-343/T-274 - пятистам
карточкам ШИРОКОГО поиска, где корзин глубиной от десяти колен набралось 1064
штуки. Чемпион - ОДИН конфиг, и он куда смирнее пула. Я взял распределение
глубины у одной популяции и применил к другой, а признаком взвода сделал потолок
конфига - величину, которой корзина не достигает.

ЧТО СЧИТАЕТ ПРИБОР. По карточке чемпиона - накопленную СНИЗУ ВВЕРХ долю
лото-секунд (это и есть плата за пересиживание: своп берётся за лот-ночи) и долю
дохода по глубине корзины. Взвод выбирается ПРАВИЛОМ, а не списком:

    k_X = самая БОЛЬШАЯ глубина k, при которой корзины глубиной от k несут
          не меньше X процентов всех лото-секунд ноги.

Правило публикуется, список - нет: при смене чемпиона или окна имена уровней
меняются, и пересчитывать их надо в момент решения, а не брать из отчёта
(правило "публикуй правила, а не списки", оплачено 17.09).

ПОЧЕМУ ЭТО НЕ РАНЖИРОВАНИЕ ПО ДЕНЬГАМ и не требует предварительной проверки:
выбор идёт по ЛОТО-СЕКУНДАМ, то есть по структурному признаку корзины, а не по
её доходу на окне судейства. Доход печатается рядом ДЛЯ ЧТЕНИЯ и в выбор не
входит.

    python -X utf8 scripts/t351_depth_census.py
    python -X utf8 scripts/t351_depth_census.py --symbol AUDCAD --arms
    python -X utf8 scripts/t351_depth_census.py --self-test
"""
from __future__ import annotations

import argparse
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

LEGS = ("AUDCAD", "EURCHF", "EURGBP", "GBPCHF", "NZDUSD")
# доли экспозиции, по которым берутся точки взвода. Три точки, а не пять:
# глубже k25 корзин уже единицы, мельче k75 рычаг перестаёт быть спасательным
# и становится обычным правилом выхода, которое T-343 уже измерил и отверг.
ARM_SHARES = (0.25, 0.50, 0.75)


def cycles_of(card: dict) -> list:
    tr = ((card.get("test_runs") or [{}])[0]) or {}
    return (tr.get("cycles") or (card.get("payload") or {}).get("cycles")
            or card.get("cycles") or [])


def depth_profile(cycles: list) -> dict:
    """По глубине: сколько корзин, сколько дохода, сколько лото-секунд."""
    prof = {}
    for c in cycles:
        lv = int(c.get("levels") or 0)
        if lv <= 0:
            continue
        n, p, s, h = prof.get(lv, (0, 0.0, 0.0, []))
        prof[lv] = (n + 1,
                    p + float(c.get("profit") or 0.0),
                    s + float(c.get("lot_seconds") or 0.0),
                    h + [float(c.get("lifetime_hours") or 0.0)])
    return prof


def arms_from_profile(prof: dict, shares=ARM_SHARES) -> list:
    """Точки взвода по ПРАВИЛУ: самая большая глубина, от которой корзины несут
    не меньше доли X всех лото-секунд.

    Возвращает возрастающий список без повторов: если две доли дают один
    уровень, точка одна - платить фермой за одинаковые руки незачем.
    """
    if not prof:
        return []
    total = sum(v[2] for v in prof.values())
    if total <= 0:
        return []
    out = []
    for x in shares:
        best = None
        for k in sorted(prof):
            tail = sum(v[2] for lv, v in prof.items() if lv >= k)
            if tail >= x * total:
                best = k
        # взвод ниже двух колен бессмысленен: снимать нечего
        if best is not None and best >= 3 and best not in out:
            out.append(best)
    return sorted(out)


def render(rows: list) -> str:
    L = ["ГДЕ У ЧЕМПИОНА ЛЕЖИТ ЭКСПОЗИЦИЯ: ГЛУБИНА КОРЗИНЫ ПРОТИВ ЛОТО-СЕКУНД", "",
         "Лото-секунды - это то, за что платится перенос (своп берётся за лот-ночи),",
         "поэтому именно они, а не доход, говорят, где сидит плата за пересиживание.",
         "Взвод выбирается ПРАВИЛОМ: самая большая глубина, от которой корзины несут",
         "не меньше 25 / 50 / 75 процентов всех лото-секунд ноги.", ""]
    for sym, cap, prof, arms in rows:
        if not prof:
            L.append("%s: карточка без циклов" % sym)
            continue
        total_s = sum(v[2] for v in prof.values())
        total_p = sum(v[1] for v in prof.values())
        n_all = sum(v[0] for v in prof.values())
        mx = max(prof)
        L += ["", "=== %s: корзин %d, потолок колен %d, глубже всего %d, итог %.0f ==="
              % (sym, n_all, cap, mx, total_p),
              "  от колена   корзин   доля экспозиции   доля дохода   медиана часов"]
        for k in sorted(prof):
            tail_n = sum(v[0] for lv, v in prof.items() if lv >= k)
            tail_s = sum(v[2] for lv, v in prof.items() if lv >= k)
            tail_p = sum(v[1] for lv, v in prof.items() if lv >= k)
            hrs = sorted(h for lv, v in prof.items() if lv >= k for h in v[3])
            med = hrs[len(hrs) // 2] if hrs else 0.0
            mark = "  <== взвод" if k in arms else ""
            L.append("  %9d %8d %16.1f%% %13.1f%% %14.0f%s"
                     % (k, tail_n, 100.0 * tail_s / total_s if total_s else 0.0,
                        100.0 * tail_p / total_p if total_p else 0.0, med, mark))
        L.append("  ТОЧКИ ВЗВОДА ПО ПРАВИЛУ: %s"
                 % (", ".join(str(a) for a in arms) if arms else "нет - экспозиция ровная"))
    L += ["", "-" * 74,
          "ГРАНИЦА: считается по карточке ДЕЙСТВУЮЩЕГО чемпиона и по ЕГО окну. Другой",
          "конфиг на том же символе даёт другое распределение глубины - именно на этой",
          "подмене и сгорел первый заход кампании: точки взвода были взяты у пула из",
          "пятисот карточек широкого поиска, а применены к одному смирному чемпиону.",
          "",
          "ГРАНИЦА: levels в карточке - глубина НА МОМЕНТ ЗАКРЫТИЯ. Для лестницы, которая",
          "только доливает, это и есть максимум; для прогона с откусом или частичным",
          "выходом - нет, там снятые колена остаются в счёте, и число читается иначе."]
    return chr(10).join(L) + chr(10)


def collect(symbols) -> list:
    from champions import champion_card
    from python_bridge.catalog import cardfile
    rows = []
    for sym in symbols:
        try:
            card = cardfile.read_json(champion_card(sym))
        except Exception as e:
            print("[t351census] %s: карточки чемпиона нет (%s)" % (sym, e))
            continue
        cfg = card.get("config") or {}
        cap = max(int(cfg.get("max_open_orders_base_buy") or 0),
                  int(cfg.get("max_open_orders_base_sell") or 0))
        prof = depth_profile(cycles_of(card))
        rows.append((sym, cap, prof, arms_from_profile(prof)))
    return rows


def self_test() -> int:
    bad = []
    # лестница, где вся экспозиция в глубоких корзинах: 100 мелких по 1 лото-сек
    # и 2 глубокие по 400 - правило обязано показать на глубокие
    cyc = [{"levels": 2, "profit": 1.0, "lot_seconds": 1.0, "lifetime_hours": 1.0}
           for _ in range(100)]
    cyc += [{"levels": 9, "profit": -5.0, "lot_seconds": 400.0, "lifetime_hours": 700.0}
            for _ in range(2)]
    prof = depth_profile(cyc)
    arms = arms_from_profile(prof)
    if arms != [9]:
        bad.append("правило дало взвод %s, а вся экспозиция на девятом колене" % arms)
    # 2. ровная экспозиция: правило обязано показать на МЕЛКИЙ конец, а не молчать
    flat = depth_profile([{"levels": lv, "profit": 1.0, "lot_seconds": 10.0,
                           "lifetime_hours": 1.0} for lv in range(1, 11) for _ in range(5)])
    a2 = arms_from_profile(flat)
    if not a2 or max(a2) >= 10:
        bad.append("на ровной экспозиции правило дало %s" % a2)
    # 3. ПУСТОЙ ВХОД НЕ ОБЯЗАН ПАДАТЬ - иначе прибор ломается на первой же ноге
    #    без карточки, а таких в реестре хватает
    if arms_from_profile({}) != [] or depth_profile([]) != {}:
        bad.append("пустой вход не отдал пустоту")
    # 4. НУЛЕВЫЕ лото-секунды (легаси-карточка до T-172) не должны дать взвод:
    #    иначе прибор молча выберет уровень по отсутствующему признаку
    legacy = depth_profile([{"levels": lv, "profit": 1.0, "lot_seconds": 0.0,
                             "lifetime_hours": 1.0} for lv in range(1, 12)])
    if arms_from_profile(legacy) != []:
        bad.append("на карточке БЕЗ лото-секунд правило всё равно выбрало взвод")
    # 5. повторы схлопываются: три доли на одной ступени дают одну руку
    one = depth_profile([{"levels": 7, "profit": 1.0, "lot_seconds": 100.0,
                          "lifetime_hours": 1.0}])
    if len(arms_from_profile(one)) != 1:
        bad.append("одна ступень дала %s рук" % len(arms_from_profile(one)))
    if bad:
        print("САМОПРОВЕРКА t351_depth_census: ПРОВАЛ")
        for b in bad:
            print("  *", b)
        return 1
    print("САМОПРОВЕРКА t351_depth_census: OK (правило видит глубокую экспозицию, "
          "не падает на пустом, молчит без лото-секунд, схлопывает повторы)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--symbol", action="append")
    ap.add_argument("--arms", action="store_true", help="только точки взвода, одной строкой")
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports",
                                                  "T351_depth_census.txt"))
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    rows = collect(a.symbol or list(LEGS))
    if a.arms:
        for sym, _cap, _prof, arms in rows:
            print("%s %s" % (sym, " ".join(str(x) for x in arms)))
        return 0
    txt = render(rows)
    io.open(a.out, "w", encoding="utf-8", newline=chr(10)).write(txt)
    print(txt, end="")
    print("записано: %s" % os.path.relpath(a.out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
