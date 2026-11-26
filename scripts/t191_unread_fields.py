#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-191: раскопка полей, которые пишутся в каждую карточку и не читались
НИ РАЗУ - ответ на вопрос оператора «что проскользнуло мимо внимания».

ЧТО ЛЕЖИТ НЕПРОЧИТАННЫМ в каждой из ~113 тысяч карточек: by_hour_of_day и
by_day_of_week (куда по времени падает прибыль и убыток), seismo
(концентрация дохода по месяцам, доля часов в висяке, глубина маскированного
висяка), levels_distribution (гистограмма глубины лестницы),
lifetime_hours_by_direction (возраст корзин по сторонам). Всё это движок
считает с первого дня - и ни один прибор не агрегировал.

ТРИ ВОПРОСА ЭТОГО ЗОНДА (по чистым карточкам семьи финалиста, V9_*_CONS):

1. ВРЕМЯ УБЫТКА. Есть ли час суток / день недели, куда системно падает
   убыток закрытий? Если да - фильтр торговых часов (рычаг, который уже
   есть у EA) становится кандидатом в A/B. Считается ДОЛЯ отрицательной
   суммы по часу от всей отрицательной суммы карточки, агрегат - медиана
   долей по карточкам (не сумма сумм: карточки разного масштаба).

2. ВОЗРАСТ КОРЗИН. Какая доля ПРИБЫЛЬНЫХ по итогу карточек несёт корзину
   старше 7/14/30 суток? Это прямое продолжение T-190 (незакрытая корзина -
   опережающий признак): если и у прибыльных карточек хвост возрастов
   толстый, порог «пора» надо ставить не по факту незакрытия, а по возрасту.

3. КОНЦЕНТРАЦИЯ ДОХОДА (seismo.months_hhi / max_month_share). Доход,
   собранный одним месяцем, - кандидат в предикторы НЕпереноса ещё на IS,
   до всякого OOS. Зонд печатает распределение и долю карточек, где один
   месяц несёт больше половины дохода.

Прогонов НОЛЬ. Зонд отбирает кандидатов; вердикт любому рычагу - парный A/B.
"""
import argparse
import io
import json
import os
import statistics as st

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday",
        "Saturday", "Sunday")


def clean_cards(catalog: str, cap: int = 4000):
    n = 0
    for e in os.scandir(catalog):
        if not (e.is_file() and e.name.endswith(".json")
                and not e.name.startswith("_")):
            continue
        try:
            c = json.load(io.open(e.path, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(c, dict):
            continue
        tr = (c.get("test_runs") or [None])[0]
        if not isinstance(tr, dict) or tr.get("error") \
                or tr.get("pruned_reason") or not tr.get("trades"):
            continue
        n += 1
        if n > cap:
            return
        yield tr


def neg_share_by_bucket(bucket_map: dict) -> dict:
    """Доля отрицательной суммы ведра от всей отрицательной суммы карточки."""
    total_neg = sum(min(0.0, float((v or {}).get("sum") or 0.0))
                    for v in bucket_map.values())
    if total_neg >= 0.0 or not total_neg:
        return {}
    out = {}
    for k, v in bucket_map.items():
        s = min(0.0, float((v or {}).get("sum") or 0.0))
        if s < 0:
            out[str(k)] = s / total_neg      # доля, 0..1
    return out


def probe(catalogs: list):
    day_shares = {d: [] for d in DAYS}
    hour_shares = {}
    ages_profit = []          # (макс возраст корзины в часах, карточка в плюсе?)
    hhi = []
    max_month = []
    n_cards = 0
    for cat in catalogs:
        if not os.path.isdir(cat):
            continue
        for tr in clean_cards(cat):
            n_cards += 1
            byd = tr.get("by_day_of_week")
            if isinstance(byd, dict):
                for d, sh in neg_share_by_bucket(byd).items():
                    if d in day_shares:
                        day_shares[d].append(sh)
            byh = tr.get("by_hour_of_day")
            if isinstance(byh, dict):
                for h, sh in neg_share_by_bucket(byh).items():
                    hour_shares.setdefault(int(h), []).append(sh)
            lt = tr.get("lifetime_hours_by_direction")
            if isinstance(lt, dict):
                mx = max(float((lt.get(s) or {}).get("max_hours") or 0.0)
                         for s in ("buy", "sell"))
                money = float(tr.get("net_profit_liquidation") or 0.0)
                ages_profit.append((mx, money > 0))
            sm = tr.get("seismo")
            if isinstance(sm, dict):
                if sm.get("months_hhi") is not None:
                    hhi.append(float(sm["months_hhi"]))
                if sm.get("max_month_share") is not None:
                    max_month.append(float(sm["max_month_share"]))
    return {"n": n_cards, "day": day_shares, "hour": hour_shares,
            "ages": ages_profit, "hhi": hhi, "max_month": max_month}


def report(r) -> int:
    print("РАСКОПКА НЕПРОЧИТАННЫХ ПОЛЕЙ (T-191), чистых карточек: %d" % r["n"])
    print("=" * 74)
    print()
    print("1. КУДА ПАДАЕТ УБЫТОК ПО ДНЯМ (медиана доли отрицательной суммы дня")
    print("   от всего минуса карточки; ровная доля была бы ~0.20 на будний):")
    for d in DAYS:
        xs = r["day"][d]
        if len(xs) < 30:
            continue
        print("   %-10s медиана %5.2f  p90 %5.2f  (карточек %d)"
              % (d, st.median(xs), sorted(xs)[int(0.9 * len(xs))], len(xs)))
    print()
    print("2. ЧАСЫ С НАИБОЛЬШЕЙ МЕДИАННОЙ ДОЛЕЙ МИНУСА (топ-5, ровная ~0.04):")
    rows = [(h, st.median(xs), len(xs)) for h, xs in r["hour"].items()
            if len(xs) >= 30]
    for h, med, n in sorted(rows, key=lambda x: -x[1])[:5]:
        print("   час %02d  медиана доли %5.2f  (карточек %d)" % (h, med, n))
    print()
    ages = r["ages"]
    if ages:
        print("3. ВОЗРАСТ КОРЗИН ПРОТИВ ИТОГА КАРТОЧКИ (продолжение T-190):")
        for days_thr in (7, 14, 30):
            thr = days_thr * 24.0
            old = [(mx, p) for mx, p in ages if mx > thr]
            if not old:
                continue
            prof = sum(1 for _, p in old if p)
            base_prof = sum(1 for _, p in ages if p)
            print("   корзина старше %2d сут: %5d карточек, из них в плюсе "
                  "%3.0f%% (по всем чистым %3.0f%%)"
                  % (days_thr, len(old), 100.0 * prof / len(old),
                     100.0 * base_prof / len(ages)))
    print()
    if r["max_month"]:
        mm = r["max_month"]
        conc = sum(1 for x in mm if x > 0.5)
        print("4. КОНЦЕНТРАЦИЯ ДОХОДА: у %.0f%% карточек ОДИН месяц несёт"
              % (100.0 * conc / len(mm)))
        print("   больше половины дохода (медиана max_month_share %.2f,"
              % st.median(mm))
        print("   медиана months_hhi %.2f). Кандидат в IS-предикторы"
              % (st.median(r["hhi"]) if r["hhi"] else -1))
        print("   непереноса - проверяется на уже отсуженных чемпионах.")
    return 0


def self_test() -> int:
    # доля минуса: положительные вёдра не входят, доли суммируются в 1
    m = {"Monday": {"sum": -50.0}, "Tuesday": {"sum": 100.0},
         "Friday": {"sum": -150.0}}
    sh = neg_share_by_bucket(m)
    assert abs(sh["Friday"] - 0.75) < 1e-9 and abs(sh["Monday"] - 0.25) < 1e-9
    assert "Tuesday" not in sh
    # карточка без минуса вообще - пустой ответ, не деление на ноль
    assert neg_share_by_bucket({"Monday": {"sum": 5.0}}) == {}
    assert neg_share_by_bucket({}) == {}
    # ведро без sum не роняет
    assert neg_share_by_bucket({"Monday": None, "Friday": {"sum": -1.0}}) \
        == {"Friday": 1.0}
    print("самопроверка t191_unread_fields: OK (плюсовые вёдра вне доли, "
          "карточка без минуса не делит на ноль, пустое ведро не роняет)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--catalogs", nargs="*",
                    default=[os.path.join(ROOT, "run_catalog",
                                          "V9_%s_CONS" % s)
                             for s in ("AUDCAD", "CADCHF", "EURCAD", "EURUSD",
                                       "GBPCHF", "GBPJPY", "GBPUSD",
                                       "NZDCAD")])
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    return report(probe(a.catalogs))


if __name__ == "__main__":
    raise SystemExit(main())
