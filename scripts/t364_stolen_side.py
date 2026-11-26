# -*- coding: utf-8 -*-
"""T-364: ЕСТЬ ЛИ ЭДЖ В КОНФИГАХ С УКРАДЕННОЙ СТОРОНОЙ.

ВОПРОС ОПЕРАТОРА 20.09 дословно: "я не раз сталкивался с сетами, которые хорошо
зарабатывают свободной стороной, при этом у них на другой стороне фатальный/
тотальный висяк, который крадет все плюсы и результаты... почему бы не поискать
эдж в таких ситуациях, опираясь на данные об экспозиции: но скорее всего такие
конфиги нами уже отметены в свете других целевых функций, поэтому когда мы
начинаем накидывать методику на чемпионов, то работать не с чем".

ЗДЕСЬ ПРОВЕРЯЮТСЯ ОБЕ ПОЛОВИНЫ ЕГО УТВЕРЖДЕНИЯ, И ПОРОЗНЬ:
  (1) ЕСТЬ ЛИ КЛАСС в корпусе и вымела ли его кампания - перепись 500 карточек
      ПУЛА, из которого чемпион и выбирался, против самих пяти чемпионов;
  (2) СТОИТ ЛИ ЧТО-НИБУДЬ ЕГО ПОЧИНКА - оценка освобождения по логике T-361,
      и поднимается ли починенный конфиг ВЫШЕ чемпиона своей ноги.

ПОЧЕМУ ИМЕННО ПАСПОРТНЫЕ КАТАЛОГИ, А НЕ ВЕСЬ run_catalog. Карточки разных
кампаний имеют разные окна, символы, депозиты и книги издержек - складывать их
нельзя. T215_PASSPORT_<SYM> это 100 РАЗНЫХ конфигов одной ноги, посчитанных на
ОДНОМ окне 2022-06-01..2026-07-15, с ОДНИМ депозитом 90 000 и ОДНИМИ флагами
(своп и комиссия включены), и ДЕЙСТВУЮЩИЙ ЧЕМПИОН ЛЕЖИТ В ЭТОМ ЖЕ КАТАЛОГЕ.
То есть сравнение "починенный кандидат против чемпиона" идёт на одном окне,
одной книге и одном депозите без единой поправки. Однородность не принимается
на веру: `homogeneity()` сверяет период, депозит и флаги у всех ста карточек и
кричит при расхождении.

ЧТО ТАКОЕ "УКРАДЕННАЯ СТОРОНА" - ОПРЕДЕЛЕНИЕ СТРУКТУРНОЕ, И ЭТО ВАЖНО.
Признак считается по ФОРМЕ следа, а не по деньгам ранга: сторона-жертва V имеет
корзину жизнью >= HANG_H часов, эта корзина сама по себе убыточна, и сторона V в
итоге в минусе, тогда как сторона-кормилец E в плюсе. Это ОПИСАНИЕ КЛАССА, а не
отбор лучшего: порога по доходу здесь нет, и верх списка не берётся.

ЧИСЛИТЕЛЬ И ЗНАМЕНАТЕЛЬ ЧИНЯТСЯ ПОРОЗНЬ, И ВТОРОЕ - НОВОЕ ПРОТИВ T-361.
  ЧИСЛИТЕЛЬ: вилка двух ставок замещения из t361_toxic_exposure.judge_side -
    осторожная (безусловная ставка стороны) и оптимистичная (по коротким
    корзинам). Импортируется, а не переписывается.
  ЗНАМЕНАТЕЛЬ: пол проекта есть |min(floating_min) по buy + min(...) по sell|
    (та же свёртка, что в scripts/t159_v2_judge.floor_of, которой выбирают
    чемпиона). Закрыв корзину в возрасте T, мы вырезаем часы (t0+T, t1] - и
    самая глубокая просадка стороны часто лежит именно там. ПОЛ ПОДАЁТСЯ ОДНИМ
    ЧИСЛОМ, А НЕ ВИЛКОЙ, и это исправление прошлой редакции, оплаченное
    прогоном: она считала "осторожную" ставку квантилью замещающих корзин и
    получила её РАВНОЙ оптимистичной в 166 строках из 166, до копейки.
    Совпадение оказалось теоремой - см. quantile_bet_binds().

ГРАНИЦА КОРПУСА, НАЗВАННАЯ ДОСЛОВНО ЗА T-361: это НЕ контрфакт, а его оценка.
Закрыв корзину раньше, мы меняем траекторию (20.09 измерено: даже включение
комиссии расходит след со ВТОРОЙ корзины окна), и освобождённая сторона не
повторит те же сделки. Прогон бы это снял, но ферма занята, а вопрос "стоит ли
вообще ставить прогон" решается арифметикой по лежащим карточкам.

ПОРОГ ОДИН НА ВСЕХ - ЭТО УПРАВЛЕНИЕ, А НЕ ОТБОР. Правило "закрыть всё, что
дожило до T" применяется ко ВСЕМ конфигам класса и к ОБЕИМ сторонам одинаково.
Выбор ЛУЧШЕГО порога для каждого конфига по его же исходу был бы отбором по
подогнанной величине и здесь не делается; полоса порогов печатается целиком,
а заголовочное утверждение берётся на одном пороге.

    python -X utf8 scripts/t364_stolen_side.py --self-test
    python -X utf8 scripts/t364_stolen_side.py --limit 8      # мини-прогон
    python -X utf8 scripts/t364_stolen_side.py                # все пять ног
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from t361_toxic_exposure import curve_at, judge_side, overlap_hours  # noqa: E402

#: нога -> каталог ПУЛА, в котором лежит и сам чемпион (одно окно, одна книга,
#: один депозит). Каталоги названы поимённо, а не глобом: у EURGBP паспорт
#: пересчитывался (суффикс _s7), и глоб взял бы обе версии разом.
LEGS = (
    ("AUDCAD", "T215_PASSPORT_AUDCAD"),
    ("EURCHF", "T215_PASSPORT_EURCHF"),
    ("EURGBP", "T215_PASSPORT_EURGBP_s7"),
    ("GBPCHF", "T215_PASSPORT_GBPCHF"),
    ("NZDUSD", "T215_PASSPORT_NZDUSD"),
)

#: полоса порогов правила, та же что в T-361 плюс месячные отметки: класс задан
#: ДЛИННЫМИ висяками, и на сутках у него резать нечего
THRESHOLDS = (24.0, 168.0, 720.0, 2160.0, 4320.0)

#: висяк, от которого класс считается "фатальным": 720 ч = 30 суток
HANG_H = 720.0

#: заголовочный порог правила - один на всех (управление, не отбор)
HEAD_T = 720.0


# ------------------------------------------------------------- чтение ----

def _epoch(s) -> int:
    import numpy as np
    return int(np.datetime64(str(s)).astype("datetime64[s]").astype("int64"))


def side_rows(cycles: list, want: int) -> tuple:
    """Кортежи (t0, t1, часы, деньги, колена) стороны - формат judge_side из T-361.

    НЕЗАКРЫТАЯ КОРЗИНА ВХОДИТ СЮДА НАРАВНЕ С ЗАКРЫТОЙ, И БЕЗ ЭТОГО ВСЯ РАБОТА
    ОТВЕЧАЛА БЫ НА ДРУГОЙ ВОПРОС. T-361 читал только закрытые - там спрашивали
    про порог возраста, и это было законно. Здесь спрашивают ровно про тот
    случай, когда висяк ДО КОНЦА ОКНА НЕ ЗАКРЫЛСЯ: у AUDCAD 05c04ec7 sell висит
    с 2025-12-19 до конца окна, 5000 часов, 15 колен, и его -7342 превращают
    +7175 закрытых в -187 ликвидационных. Отбросив его, прибор объявил бы
    ФЛАГМАН КЛАССА чистой карточкой.

    Проверено на карточке, а не принято на веру: у НЕзакрытой корзины поле
    profit несёт ЛИКВИДАЦИОННУЮ стоимость (сумма profit по ВСЕМ корзинам даёт
    net_profit_liquidation до копейки), поэтому деньги стороны, сложенные
    здесь, это деньги правила проекта, а не net_profit.
    """
    out, n_open = [], 0
    for c in cycles:
        if int(c.get("direction") or 0) != want:
            continue
        try:
            t0 = _epoch(c["open_time"])
        except Exception:                                      # noqa: BLE001
            continue
        h = float(c.get("lifetime_hours") or 0.0)
        if c.get("closed") and c.get("close_time"):
            try:
                t1 = _epoch(c["close_time"])
            except Exception:                                  # noqa: BLE001
                continue
            h = h or max(0.0, (t1 - t0) / 3600.0)
        else:
            # НЕзакрытая: конец её жизни есть конец окна, и он записан в
            # lifetime_hours. Без часов корзину считать нечем - пропускаем.
            if h <= 0.0:
                continue
            t1 = t0 + int(h * 3600)
            n_open += 1
        out.append((t0, t1, h, float(c.get("profit") or 0.0), int(c.get("levels") or 0)))
    out.sort()
    return out, n_open


def curves_of(tr: dict, key: str) -> tuple:
    """(hour stamps, floating_close, floating_min) of one side ("long"/"short").

    THE SIDE'S VALUE IS floating_close, NOT floating_max (T-520, dw05-n1: the copy of
    the defect rv-shared-2 F05 fixed in t361_toxic_exposure.curves_of). floating_max is
    the BEST tick of the hour; reading it as "the value at T" made every hour its most
    optimistic tick and biased the count towards closing. floating_close is the value
    at the END of the hour and hour_epoch labels the hour's START, so each value is
    stamped at hour_epoch + 3600 - the same convention judge_side expects from t361.
    No close series means no curve (the judge defers), never a fallback to the best tick.
    floating_min stays as the floor input (it is the worst point of the hour, which is
    what a floor is)."""
    hc = tr.get("hourly_curves") or {}
    cur = hc.get(key) or {}
    fmin = cur.get("floating_min") or []
    val = cur.get("floating_close") or []
    if not val:
        return [], [], fmin
    return [int(e) + 3600 for e in (cur.get("hour_epoch") or [])], val, fmin


# --------------------------------------------------------------- пол ----

def side_floor(fmin: list) -> float:
    """min(floating_min) стороны - слагаемое пола проекта (t159_v2_judge.floor_of)."""
    vals = [x for x in fmin if x is not None]
    return min(vals) if vals else 0.0


def floor_of_sides(fmin_long: list, fmin_short: list) -> float:
    """|сумма минимумов по сторонам| - ТА ЖЕ свёртка, которой выбирают чемпиона."""
    return abs(side_floor(fmin_long) + side_floor(fmin_short))


def basket_depths(ep: list, fmin: list, rows: list) -> list:
    """Глубина каждой корзины: минимум floating_min на её часах.

    Законно ровно потому, что у стороны жива не больше одной корзины (инвариант
    переподтверждён на 656 500 корзинах, пересечений ноль). Возвращает список
    (часы жизни, глубина) - он и есть распределение, из которого берётся
    замещающая корзина в осторожной ставке пола.
    """
    import numpy as np
    if not ep or not fmin:
        return []
    arr = np.asarray(ep, dtype="int64")
    out = []
    for (t0, t1, h, _p, _lv) in rows:
        i = int(np.searchsorted(arr, t0, side="left"))
        j = int(np.searchsorted(arr, t1, side="right"))
        seg = [x for x in fmin[i:j] if x is not None]
        out.append((h, min(seg) if seg else 0.0))
    return out


def floor_after(ep: list, fmin: list, rows: list, T: float) -> float:
    """Минимум стороны, когда часы (t0+T, t1] всех долгих корзин ВЫРЕЗАНЫ.

    Это оптимистичная ставка знаменателя: освобождённые часы не приносят НИЧЕГО.
    """
    import numpy as np
    if not ep or not fmin:
        return 0.0
    arr = np.asarray(ep, dtype="int64")
    keep = [x is not None for x in fmin]
    for (t0, t1, h, _p, _lv) in rows:
        if h <= T:
            continue
        cut = t0 + int(T * 3600)
        i = int(np.searchsorted(arr, cut, side="right"))
        j = int(np.searchsorted(arr, t1, side="right"))
        for k in range(i, j):
            if 0 <= k < len(keep):
                keep[k] = False
    vals = [fmin[k] for k in range(len(fmin)) if keep[k]]
    return min(vals) if vals else 0.0


def capped_depths(ep: list, fmin: list, rows: list, T: float) -> list:
    """Глубина каждой корзины ПОД ПРАВИЛОМ: минимум floating_min на [t0, t0+T]."""
    import numpy as np
    if not ep or not fmin:
        return []
    arr = np.asarray(ep, dtype="int64")
    out = []
    for (t0, t1, _h, _p, _lv) in rows:
        end = min(t1, t0 + int(T * 3600))
        i = int(np.searchsorted(arr, t0, side="left"))
        j = int(np.searchsorted(arr, end, side="right"))
        seg = [x for x in fmin[i:j] if x is not None]
        out.append(min(seg) if seg else 0.0)
    return out


def quantile_bet_binds(ep: list, fmin: list, rows: list, T: float) -> bool:
    """Может ли КВАНТИЛЬНАЯ ставка пола вообще что-нибудь изменить. ОТВЕТ: НЕТ.

    ЗАЧЕМ ЭТА ФУНКЦИЯ СУЩЕСТВУЕТ - ОНА ХОРОНИТ ЦЕЛУЮ РЕДАКЦИЮ ПРИБОРА. Первая
    редакция подавала пол ВИЛКОЙ двух ставок: оптимистичная - освобождённые часы
    пусты; осторожная - в них поместится k замещающих корзин, и худшая из k
    берётся квантилью эмпирического распределения глубин. Прогон на 500
    карточках дал осторожный пол, РАВНЫЙ оптимистичному в 166 строках из 166 - до
    последней копейки. Правило проекта на такой случай однозначно: два числа,
    совпавшие до единицы при РАЗНЫХ условиях, есть подозрение, а не
    подтверждение.

    Подозрение оказалось теоремой, и вот она. Пол стороны после правила есть
    минимум floating_min по ВЫЖИВШИМ часам. Выжившие часы содержат ЦЕЛИКОМ
    каждую корзину, укороченную правилом до T. Значит пол <= глубины ЛЮБОЙ такой
    корзины, а квантиль распределения этих глубин - одна из них или их минимум.
    Квантиль не может быть НИЖЕ минимума, а пол уже равен минимуму. Ставка
    вырождена: не осторожна, а тождественна.

    Вывод, который из этого следует и который в отчёте назван прямо: пола у нас
    ОДИН, а не вилка, и глубже эмпирического минимума окна арифметика по этому
    же окну не заглянет НИКОГДА - для этого нужен хвост, а хвост здесь
    выдумывать нельзя (у эксцессий индекс хвоста ~1.35, дисперсии нет).
    """
    opt = floor_after(ep, fmin, rows, T)
    caps = capped_depths(ep, fmin, rows, T)
    return bool(caps) and min(caps) < opt - 1e-9


# ------------------------------------------------------------ карточка ----

def card_facts(doc: dict) -> dict:
    """Всё, что нужно про карточку: деньги, пол, стороны, висяки, кривые."""
    tr = (doc.get("test_runs") or [{}])[0]
    cyc = tr.get("cycles") or []
    f = {"run_id": str(doc.get("run_id") or "")[:8],
         "income": float(tr.get("net_profit_liquidation") or 0.0),
         "income_closed": float(tr.get("net_profit") or 0.0),
         "trades": int(tr.get("trades") or 0),
         "cycles": len(cyc),
         "period": tuple(tr.get("period") or ()),
         "deposit": tr.get("deposit"),
         "flags": tuple(tr.get("worker_flags") or ()),
         "sides": {}}
    fmins = {}
    for side, want, key in (("buy", 1, "long"), ("sell", -1, "short")):
        ep, fclose, fmin = curves_of(tr, key)
        rows, n_open = side_rows(cyc, want)
        fmins[side] = fmin
        d = {"n": len(rows), "n_open": n_open, "profit": sum(r[3] for r in rows),
             "rows": rows, "ep": ep, "fclose": fclose, "fmin": fmin,
             "floor": side_floor(fmin)}
        if rows:
            longest = max(rows, key=lambda r: r[2])             # rank:ok - самая ДОЛГАЯ корзина, порядок по времени, не по деньгам
            span = (max(r[1] for r in rows) - min(r[0] for r in rows)) / 3600.0
            d.update({"maxh": longest[2], "long_profit": longest[3],
                      "long_levels": longest[4], "span": span,
                      "overlap": overlap_hours(rows),
                      "busy": sum(r[2] for r in rows),
                      "hangs": sum(1 for r in rows if r[2] >= HANG_H),
                      "hang_hours": sum(r[2] for r in rows if r[2] >= HANG_H),
                      "hang_profit": sum(r[3] for r in rows if r[2] >= HANG_H)})
        else:
            d.update({"maxh": 0.0, "long_profit": 0.0, "long_levels": 0, "span": 0.0,
                      "overlap": 0.0,
                      "busy": 0.0, "hangs": 0, "hang_hours": 0.0, "hang_profit": 0.0})
        f["sides"][side] = d
    f["floor"] = floor_of_sides(fmins["buy"], fmins["sell"])
    f["ipf"] = f["income"] / f["floor"] if f["floor"] else None
    # СВЕРКА РАЗЛОЖЕНИЯ С ЗАГОЛОВОЧНЫМ ЧИСЛОМ КАРТОЧКИ. Сумма денег по сторонам
    # обязана дать net_profit_liquidation: если корзины потерялись (например,
    # незакрытые), расхождение вылезет здесь, а не в выводе.
    f["decomp_err"] = (f["sides"]["buy"]["profit"] + f["sides"]["sell"]["profit"]
                       - f["income"])
    return f


def classify(f: dict, hang_h: float = HANG_H) -> dict:
    """Класс "украденная сторона" - структурный признак, не ранг по деньгам.

    Возвращает {"class": ..., "victim": ..., "earner": ...}. Классы:
      УКРАДЕНА  - у V висяк >= hang_h, сам висяк убыточен, V в минусе, E в плюсе;
      ВИСЯК+    - висяк >= hang_h есть, но сторона с ним В ПЛЮСЕ (висяк
                  окупился) - ровно то встречное объяснение, которое убило бы идею;
      ЧИСТО     - висяков такой длины нет вовсе.
    """
    b, s = f["sides"]["buy"], f["sides"]["sell"]
    if b["n"] == 0 or s["n"] == 0:
        return {"class": "ОДНОСТОР", "victim": None, "earner": None}
    for V, E, vn, en in ((b, s, "buy", "sell"), (s, b, "sell", "buy")):
        if V["maxh"] >= hang_h and V["long_profit"] < 0 and V["profit"] < 0 and E["profit"] > 0:
            return {"class": "УКРАДЕНА", "victim": vn, "earner": en}
    if max(b["maxh"], s["maxh"]) >= hang_h:
        hv = "buy" if b["maxh"] >= s["maxh"] else "sell"        # rank:ok - какая сторона ДОЛЬШЕ висела, время, не метрика
        return {"class": "ВИСЯК+", "victim": hv, "earner": "sell" if hv == "buy" else "buy"}
    return {"class": "ЧИСТО", "victim": None, "earner": None}


def repair(f: dict, T: float) -> dict:
    """Оценка освобождения при пороге T: числитель и знаменатель ПОРОЗНЬ.

    Правило применяется к ОБЕИМ сторонам одинаково - это УПРАВЛЕНИЕ.
    Отдельно возвращается разложение ПО СТОРОНАМ (`by_side`): без него нельзя
    ответить на встречный довод оператора - не платит ли освобождение жертвы
    тем, что то же правило режет висяки КОРМИЛЬЦА, у которого они и есть
    источник дохода (у чемпиона GBPCHF buy закрытие висяков стоит -6866..-20688).
    """
    d_lo = d_hi = 0.0
    freed = 0.0
    new_min = {}
    add_baskets = 0.0
    add_orders = 0.0
    forced = 0.0
    by_side = {}
    for side in ("buy", "sell"):
        d = f["sides"][side]
        rows, ep, fclose, fmin = d["rows"], d["ep"], d["fclose"], d["fmin"]
        if not rows:
            new_min[side] = d["floor"]
            by_side[side] = {"d_lo": 0.0, "d_hi": 0.0, "freed": 0.0, "n_closed": 0}
            continue
        a = judge_side(rows, ep, fclose, thresholds=(T,))
        lo = hi = 0.0
        n_closed = 0
        if a and a.get("bands"):
            _T, _hit, n_closed, _kept, fr, lo, hi = a["bands"][0]
            d_lo += lo
            d_hi += hi
            freed += fr
        else:
            fr = 0.0
        by_side[side] = {"d_lo": lo, "d_hi": hi, "freed": fr, "n_closed": n_closed}
        # ПОЛ ПОСЛЕ ПРАВИЛА - ОДНО ЧИСЛО, А НЕ ВИЛКА, и почему именно так,
        # разобрано в quantile_bet_binds(): квантильная ставка вырождена, она
        # совпала с этой в 166 строках из 166.
        new_min[side] = floor_after(ep, fmin, rows, T)
        # ОБОРОТ, КОТОРЫЙ ПРАВИЛО ПОКУПАЕТ. Освобождённые часы не пустуют: в них
        # встанут новые корзины типичной для стороны длины (жизнь считается ПОД
        # ПРАВИЛОМ, то есть обрезанной по T - иначе медиана берётся у мира без
        # правила). Часть из них сама доживёт до T и будет закрыта принудительно,
        # с убытком - правило воспроизводит само себя.
        lives = sorted(min(r[2], T) for r in rows)
        med_life = lives[len(lives) // 2] if lives else 0.0
        k = (fr / med_life) if med_life > 0 else 0.0
        if med_life > 0:
            add_baskets += k
            short = [r for r in rows if r[2] <= T]
            lv = sorted(r[4] for r in short) if short else [1]
            add_orders += k * max(1, lv[len(lv) // 2])
            share = sum(1 for r in rows if r[2] > T) / float(len(rows))
            forced += k * share
    return {"T": T, "d_lo": d_lo, "d_hi": d_hi, "freed": freed,
            "floor": abs(new_min["buy"] + new_min["sell"]),
            "add_baskets": add_baskets, "add_orders": add_orders,
            "new_forced": forced, "by_side": by_side}


def homogeneity(facts: list) -> list:
    """Расхождения окна, депозита и флагов внутри каталога - сравнивать нельзя молча."""
    bad = []
    for key in ("period", "deposit", "flags"):
        vals = {f.get(key) for f in facts}
        if len(vals) <= 1:
            continue
        if key == "flags":
            # НАЗВАТЬ, ЧЕМ ИМЕННО РАЗНЫЕ. "2 разных значения" - это сигнал
            # тревоги без адреса: читатель не может решить, мешает ли различие
            # сравнению (--spread-pad мешает) или нет (--delay-min-ms нулевой).
            # И первый же прогон показал, что чаще всего различие - вовсе не в
            # книге издержек, а в МОЛЧАЩЕЙ карточке (T-346: у 84.4% корпуса поля
            # нет вовсе). Молчащие считаются отдельно и по именам.
            mute = [f for f in facts if not f.get("flags")]
            spoken = {f["flags"] for f in facts if f.get("flags")}
            if mute:
                bad.append("flags: %d карточек МОЛЧАТ о флагах (%s), остальные %d "
                           "однородны" % (len(mute),
                                          ", ".join("%s доход %.0f" % (m.get("run_id", "?"), m.get("income", 0.0))
                                                    for m in mute[:3]),
                                          len(facts) - len(mute)))
            if len(spoken) > 1:
                sets = [set(v) for v in spoken]
                common = set.intersection(*sets)
                diff = sorted({x for st in sets for x in st} - common)
                bad.append("flags: %d РАЗНЫХ непустых набора, различие в %s"
                           % (len(spoken), " ".join(diff) if diff else "порядке"))
        else:
            bad.append("%s: %d разных значений (%s)"
                       % (key, len(vals), "; ".join(str(v) for v in sorted(map(str, vals)))[:160]))
    return bad


# -------------------------------------------------------------- отчёт ----

def collect(legs=LEGS, limit: int = 0, root: str = ROOT, threshold: float = HEAD_T) -> dict:
    from champions import effective
    from python_bridge.catalog import cardfile
    out = {}
    for sym, cat in legs:
        paths = cardfile.card_paths(os.path.join(root, "run_catalog", cat))
        paths = [p for p in paths if not os.path.basename(p).startswith("_")]
        champ_id = ""
        try:
            champ_id = effective(sym).get("run_id") or ""
        except Exception:                                       # noqa: BLE001
            pass
        if limit:
            # МИНИ-ПРОГОН ВСЁ РАВНО ЧИТАЕТ ЧЕМПИОНА. Первая редакция резала список
            # с начала, чемпион в срез не попадал, и раздел "потолок идеи" печатал
            # доход чемпионов НОЛЬ и отношение 0.0% - число, выглядящее как ответ.
            head = [p for p in paths if champ_id and champ_id in os.path.basename(p)]
            paths = head + [p for p in paths if p not in head][:limit]
        facts = []
        for p in paths:
            try:
                f = card_facts(cardfile.read_json(p))
            except (OSError, ValueError, KeyError):
                continue
            f["cls"] = classify(f)
            f["is_champion"] = (f["run_id"] == champ_id)
            # ПОЧИНКА СЧИТАЕТСЯ ЗДЕСЬ, ПОКА КРИВЫЕ В РУКАХ, И КРИВЫЕ СРАЗУ
            # ОТПУСКАЮТСЯ. Держать их у всех пятисот карточек - это гигабайты
            # на машине, где СЕЙЧАС считает чужой процесс (прецедент 19.09:
            # агенты отобрали ядра и чужой прогон умер на таймауте).
            # Починка считается не только у класса УКРАДЕНА, но и у ВИСЯК+:
            # без неё нечем ответить на встречный довод оператора ЧИСЛОМ - во
            # что обходится то же правило там, где висяк и есть источник дохода.
            f["rep"] = (repair(f, threshold)
                        if f["cls"]["class"] in ("УКРАДЕНА", "ВИСЯК+") else None)
            # ПОЛОСА ПОРОГОВ ЦЕЛИКОМ - чтобы заголовочный порог был НАЗНАЧЕН
            # заранее, а не выбран по тому, где вышло красивее. Выбор лучшего T
            # по исходу самого конфига и был бы отбором по подогнанной величине.
            f["band"] = ({T: {k: v for k, v in repair(f, T).items() if k != "by_side"}
                          for T in THRESHOLDS}
                         if f["cls"]["class"] == "УКРАДЕНА" else None)
            for side in ("buy", "sell"):
                for heavy in ("rows", "ep", "fclose", "fmin"):
                    f["sides"][side][heavy] = []
            facts.append(f)
        out[sym] = {"catalog": cat, "champion": champ_id, "facts": facts,
                    "homogeneity": homogeneity(facts), "threshold": threshold}
        print("  %s: %d карточек, класса УКРАДЕНА %d"
              % (sym, len(facts), sum(1 for f in facts if f["cls"]["class"] == "УКРАДЕНА")),
              file=sys.stderr, flush=True)
    return out


def _slim(f: dict, rep: dict | None = None) -> dict:
    """Карточка без тяжёлых массивов - для JSON-улики."""
    r = {k: f[k] for k in ("run_id", "income", "income_closed", "trades", "cycles",
                           "floor", "ipf", "is_champion")}
    r["class"] = f["cls"]["class"]
    r["victim"] = f["cls"]["victim"]
    for side in ("buy", "sell"):
        d = f["sides"][side]
        r[side] = {k: d[k] for k in ("n", "profit", "maxh", "long_profit",
                                     "long_levels", "floor", "hangs",
                                     "hang_hours", "hang_profit", "busy", "span")}
    if rep:
        r["repair"] = {k: rep[k] for k in ("T", "d_lo", "d_hi", "freed",
                                           "floor", "add_baskets",
                                           "add_orders", "new_forced")}
    return r


def self_test() -> int:                                          # noqa: C901
    bad = []
    H = 3600
    # 1. ПОЛ - ровно та свёртка, которой проект выбирает чемпиона. Сверяется не
    #    с моей же формулой, а с ЧУЖОЙ функцией из t159_v2_judge.
    tr = {"hourly_curves": {"long": {"floating_min": [-5.0, -9.0, None]},
                            "short": {"floating_min": [-1.0, -4.0]}}}
    mine = floor_of_sides(tr["hourly_curves"]["long"]["floating_min"],
                          tr["hourly_curves"]["short"]["floating_min"])
    try:
        from t159_v2_judge import floor_of as theirs
        if abs(mine - (theirs(tr) or 0.0)) > 1e-9:
            bad.append("пол разошёлся с t159_v2_judge: %s против %s" % (mine, theirs(tr)))
    except Exception as e:                                       # noqa: BLE001
        bad.append("не удалось сверить пол с t159_v2_judge: %s" % e)
    if abs(mine - 13.0) > 1e-9:
        bad.append("пол посчитан неверно: %s вместо 13.0" % mine)

    # 2. ВЫРЕЗАНИЕ ЧАСОВ - главная новая деталь, и она обязана УБИРАТЬ глубину,
    #    которая лежит за порогом, и НЕ УБИРАТЬ ту, что до него.
    ep = [i * H for i in range(11)]
    fmin = [0.0, -1.0, -2.0, -100.0, -100.0, -100.0, -100.0, -100.0, -100.0, -100.0, 0.0]
    rows = [(0, 10 * H, 10.0, -50.0, 5)]
    if abs(floor_after(ep, fmin, rows, 10.0) - (-100.0)) > 1e-9:
        bad.append("порог выше жизни корзины всё равно что-то вырезал")
    got = floor_after(ep, fmin, rows, 2.0)
    if abs(got - (-2.0)) > 1e-9:
        bad.append("вырезание не убрало глубину за порогом: %s вместо -2.0" % got)
    # подсунутая поломка, которую прибор обязан ловить: если вырезать НЕ ТОТ конец
    # (часы ДО порога), останется -100 и пол не изменится
    if got == -100.0:
        bad.append("вырезан не тот конец интервала")

    # 3. ТЕОРЕМА О ВЫРОЖДЕННОЙ СТАВКЕ ПОЛА. Здесь похоронена целая редакция
    #    прибора, и проверка обязана не дать ей воскреснуть: квантильная ставка
    #    пола НЕ МОЖЕТ связать, потому что пол по выжившим часам уже равен
    #    минимуму покорзинных глубин под правилом. Подсунутая поломка -
    #    измерить глубину корзины по ПОЛНОЙ жизни вместо обрезанной по T: тогда
    #    "осторожная" ставка вдруг оказывается глубже пола, и проверка краснеет.
    epq = [i * H for i in range(21)]
    fq = [0.0, -1.0, -2.0, -3.0, -4.0, -300.0, -300.0, -300.0, -300.0, -300.0,
          0.0, -7.0, -9.0, -2.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]
    rq = [(0, 10 * H, 10.0, -250.0, 9), (11 * H, 14 * H, 3.0, +5.0, 2)]
    if quantile_bet_binds(epq, fq, rq, 4.0):
        bad.append("квантильная ставка пола связала - теорема о вырождении нарушена")
    caps = capped_depths(epq, fq, rq, 4.0)
    if abs(min(caps) - floor_after(epq, fq, rq, 4.0)) > 1e-9:
        bad.append("минимум обрезанных глубин не равен полу по выжившим часам: %s против %s"
                   % (min(caps), floor_after(epq, fq, rq, 4.0)))
    # и обратная сторона той же теоремы: глубина ПОЛНОЙ жизни обязана быть
    # глубже обрезанной, иначе обрезание ничего не режет и тест беззубый
    full = basket_depths(epq, fq, rq)
    if not (full[0][1] < caps[0] - 1e-9):
        bad.append("обрезание по T не изменило глубину корзины: %s против %s"
                   % (full[0][1], caps[0]))

    # 4. КЛАСС. Украденная сторона узнаётся; сторона с ОКУПИВШИМСЯ висяком - НЕТ
    #    (встречное объяснение обязано отделяться, иначе весь счёт про другое).
    def mk(bp, bh, blp, sp, sh, slp):
        def side(p, h, lp):
            return {"n": 3, "profit": p, "maxh": h, "long_profit": lp,
                    "long_levels": 5, "floor": -10.0, "rows": [], "ep": [], "fclose": [],
                    "fmin": [], "span": 1.0, "busy": 1.0, "hangs": 1,
                    "hang_hours": h, "hang_profit": lp}
        return {"sides": {"buy": side(bp, bh, blp), "sell": side(sp, sh, slp)}}
    c = classify(mk(+100.0, 10.0, +1.0, -80.0, 2000.0, -70.0))
    if c["class"] != "УКРАДЕНА" or c["victim"] != "sell":
        bad.append("украденная сторона не узнана: %s" % c)
    c = classify(mk(+100.0, 2000.0, +900.0, +10.0, 10.0, +1.0))
    if c["class"] != "ВИСЯК+":
        bad.append("окупившийся висяк объявлен украденной стороной: %s" % c)
    c = classify(mk(+100.0, 10.0, +1.0, +10.0, 10.0, +1.0))
    if c["class"] != "ЧИСТО":
        bad.append("карточка без висяков не признана чистой: %s" % c)

    # 5. ОДНОРОДНОСТЬ каталога: разные окна обязаны кричать
    if not homogeneity([{"period": ("a", "b"), "deposit": 1, "flags": ()},
                        {"period": ("a", "c"), "deposit": 1, "flags": ()}]):
        bad.append("разные окна в одном каталоге не замечены")
    if homogeneity([{"period": ("a", "b"), "deposit": 1, "flags": ()}]):
        bad.append("однородный каталог объявлен разнородным")

    # 6. СКВОЗНОЙ СЧЁТ: корзина, которая висит и кончает убытком, обязана дать
    #    правилу ПЛЮС в числителе И облегчение знаменателя.
    ep2 = [i * H for i in range(400)]
    fclose2 = [0.0] * 400
    fmin2 = [0.0] * 400
    for i in range(30, 300):
        fmin2[i] = -500.0
    rows2 = [(0, 300 * H, 300.0, -400.0, 8), (300 * H, 310 * H, 10.0, +20.0, 2)]
    f = {"income": -380.0, "trades": 10, "cycles": 2, "floor": 500.0,
         "sides": {"buy": {"n": 2, "profit": -380.0, "rows": rows2, "ep": ep2,
                           "fclose": fclose2, "fmin": fmin2, "floor": -500.0},
                   "sell": {"n": 0, "profit": 0.0, "rows": [], "ep": [], "fclose": [],
                            "fmin": [], "floor": 0.0}}}
    rep = repair(f, 24.0)
    if not (rep["d_lo"] > 0 and rep["d_hi"] > 0):
        bad.append("висяк с итогом -400 не дал плюса правилу: lo=%.1f hi=%.1f"
                   % (rep["d_lo"], rep["d_hi"]))
    if not (rep["floor"] < 500.0):
        bad.append("пол не облегчился вырезанием глубины висяка: %.1f" % rep["floor"])
    if "floor_con" in rep or "floor_opt" in rep:
        bad.append("вернулась вырожденная вилка пола - см. quantile_bet_binds()")
    if not (rep["add_baskets"] > 0 and rep["new_forced"] >= 0):
        bad.append("оборот правила не посчитан: %s" % rep)

    # 7. НЕЗАКРЫТАЯ КОРЗИНА - главная поправка этой редакции, и самопроверка
    #    обязана ловить её пропажу. Подсунутая поломка: вернуть только закрытые.
    cyc = [{"direction": 1, "levels": 2, "open_time": "2022-06-01T00:00:00",
            "close_time": "2022-06-02T00:00:00", "lifetime_hours": 24.0,
            "profit": 10.0, "closed": True},
           {"direction": 1, "levels": 15, "open_time": "2025-12-19T00:00:00",
            "close_time": None, "lifetime_hours": 5000.0,
            "profit": -7342.49, "closed": False}]
    rws, nop = side_rows(cyc, 1)
    if len(rws) != 2 or nop != 1:
        bad.append("незакрытая корзина потеряна: строк %d, открытых %d" % (len(rws), nop))
    elif abs(sum(r[3] for r in rws) - (-7332.49)) > 1e-6:
        bad.append("деньги стороны не сходятся с ликвидационными: %s" % sum(r[3] for r in rws))
    elif abs(rws[1][2] - 5000.0) > 1e-9 or rws[1][1] <= rws[1][0]:
        bad.append("у незакрытой корзины не восстановлен конец жизни: %s" % (rws[1],))
    # незакрытая без часов жизни считать нечем - её честнее пропустить, чем
    # подставить ноль и получить корзину нулевой длины в занятости стороны
    rws2, nop2 = side_rows([{"direction": 1, "levels": 3, "open_time": "2022-06-01T00:00:00",
                             "close_time": None, "lifetime_hours": 0.0,
                             "profit": -5.0, "closed": False}], 1)
    if rws2 or nop2:
        bad.append("незакрытая корзина без часов жизни всё-таки посчитана")

    # 8. СВЕРКА РАЗЛОЖЕНИЯ: сумма денег по сторонам = net_profit_liquidation.
    #    Подсунутая поломка здесь - именно пропуск незакрытой корзины: без неё
    #    расхождение равно её ликвидационной стоимости, и проверка краснеет.
    doc = {"run_id": "deadbeef00", "test_runs": [{
        "net_profit_liquidation": -187.34, "net_profit": 7174.69, "trades": 3,
        "period": ["2022-06-01", "2026-07-15"], "deposit": 90000.0,
        "worker_flags": ["--enable-swap"],
        "hourly_curves": {"long": {"hour_epoch": [0], "floating_min": [-1.0],
                                   "floating_close": [0.0]},
                          "short": {"hour_epoch": [0], "floating_min": [-2.0],
                                    "floating_close": [0.0]}},
        "cycles": [
            {"direction": 1, "levels": 1, "open_time": "2022-06-01T00:00:00",
             "close_time": "2022-06-02T00:00:00", "lifetime_hours": 24.0,
             "profit": 7174.69, "closed": True},
            {"direction": -1, "levels": 15, "open_time": "2025-12-19T00:00:00",
             "close_time": None, "lifetime_hours": 5000.0,
             "profit": -7362.03, "closed": False}]}]}
    ff = card_facts(doc)
    if abs(ff["decomp_err"]) > 1e-6:
        bad.append("разложение по сторонам не сошлось с net_profit_liquidation: %.4f"
                   % ff["decomp_err"])
    if abs(ff["income"] - (-187.34)) > 1e-9:
        bad.append("доход взят не из net_profit_liquidation: %s" % ff["income"])
    cc = classify(ff)
    if cc["class"] != "УКРАДЕНА" or cc["victim"] != "sell":
        bad.append("флагман класса (незакрытый висяк на sell) не опознан: %s" % cc)

    if bad:
        print("САМОПРОВЕРКА t364_stolen_side: ПРОВАЛ")
        for b in bad:
            print("  *", b)
        return 1
    print("САМОПРОВЕРКА t364_stolen_side: OK (пол сверен с t159_v2_judge, вырезание "
          "часов за порогом, окупившийся "
          "висяк отделён от украденной стороны, однородность каталога, сквозной счёт, "
          "НЕЗАКРЫТАЯ корзина в счёте, разложение сходится с net_profit_liquidation, "
          "теорема о вырожденной ставке пола)")
    return 0


# -------------------------------------------------------------- печать ----

def cls_all_band(data: dict) -> list:
    """Карточки класса УКРАДЕНА по всем ногам - один список, один смысл."""
    return [f for d in data.values() for f in d["facts"]
            if f["cls"]["class"] == "УКРАДЕНА"]


def render(data: dict, head_t: float = HEAD_T) -> tuple:
    # table:ok - это таблица ОЦЕНКИ по лежащим карточкам, а не результат прогона:
    # пол здесь кривая floating_min (свёртка выбора чемпиона), а не
    # equity_max_drawdown, которого ждёт verdict_table. Парность, разложение на
    # числитель и знаменатель и колонка сделок соблюдены ниже вручную.
    import provenance
    L = ["T-364: ЕСТЬ ЛИ ЭДЖ В КОНФИГАХ С УКРАДЕННОЙ СТОРОНОЙ",
         provenance.stamp(profile="карточки паспортных пулов T215_PASSPORT_*, окно 2022-06-01..2026-07-15",
                          units={"значение стороны": "floating_close на конце часа (метка hour_epoch + 3600), не floating_max (T-520, dw05-n1)"},
                          source="scripts/t364_stolen_side.py"),
         "",
         "Вопрос оператора: сет хорошо зарабатывает свободной стороной, а на другой",
         "стороне фатальный висяк крадёт весь результат - поискать ли там эдж по",
         "данным об экспозиции, или такие конфиги уже отметены другими целевыми",
         "функциями и работать не с чем.", "",
         "КОРПУС: 5 паспортных пулов по 100 конфигов, окно 2022-06-01..2026-07-15,",
         "депозит 90 000, своп и комиссия включены. ДЕЙСТВУЮЩИЙ ЧЕМПИОН ЛЕЖИТ В ТОМ",
         "ЖЕ ПУЛЕ, поэтому сравнение идёт на одном окне, книге и депозите.",
         "ПОЛ = |min(floating_min) buy + min(floating_min) sell| - та свёртка,",
         "которой проект и выбирает чемпиона. ДОХОД = net_profit_liquidation.", ""]
    ev = {"legs": {}, "head_threshold": head_t}

    # ---- 1. перепись класса
    L += ["=" * 94,
          "1. ЕСТЬ ЛИ КЛАСС В ПУЛЕ, ИЗ КОТОРОГО ВЫБИРАЛИ ЧЕМПИОНА",
          "   УКРАДЕНА - у стороны висяк >= %.0f ч, сам висяк убыточен, сторона в минусе," % HANG_H,
          "   а другая в плюсе. ВИСЯК+ - висяк такой же длины есть, но сторона с ним В ПЛЮСЕ.",
          "=" * 94,
          "%-8s %6s %9s %8s %8s %9s   %s" % ("нога", "карт", "УКРАДЕНА", "ВИСЯК+",
                                             "ЧИСТО", "медиана", "класс чемпиона"),
          "%-8s %6s %9s %8s %8s %9s" % ("", "", "", "", "", "макс.ч"),
          "-" * 94]
    tot = {"УКРАДЕНА": 0, "ВИСЯК+": 0, "ЧИСТО": 0, "ОДНОСТОР": 0, "n": 0}
    for sym, d in data.items():
        facts = d["facts"]
        cnt = {"УКРАДЕНА": 0, "ВИСЯК+": 0, "ЧИСТО": 0, "ОДНОСТОР": 0}
        for f in facts:
            cnt[f["cls"]["class"]] = cnt.get(f["cls"]["class"], 0) + 1
        mh = sorted(max(f["sides"]["buy"]["maxh"], f["sides"]["sell"]["maxh"]) for f in facts)
        ch = [f for f in facts if f["is_champion"]]
        L.append("%-8s %6d %9d %8d %8d %9.0f   %s" % (
            sym, len(facts), cnt["УКРАДЕНА"], cnt["ВИСЯК+"], cnt["ЧИСТО"],
            mh[len(mh) // 2] if mh else 0.0,
            (ch[0]["cls"]["class"] + " (висяк %.0f ч)" % max(ch[0]["sides"]["buy"]["maxh"],
                                                             ch[0]["sides"]["sell"]["maxh"]))
            if ch else "чемпион не найден в пуле"))
        for k in cnt:
            tot[k] = tot.get(k, 0) + cnt[k]
        tot["n"] += len(facts)
        if d["homogeneity"]:
            L.append("   !! каталог неоднороден: %s" % "; ".join(d["homogeneity"]))
    allf = [f for d in data.values() for f in d["facts"]]
    worst = max((abs(f.get("decomp_err") or 0.0) for f in allf), default=0.0)
    ov = max((max(f["sides"]["buy"].get("overlap", 0.0),
                  f["sides"]["sell"].get("overlap", 0.0)) for f in allf), default=0.0)
    n_open = sum(f["sides"]["buy"]["n_open"] + f["sides"]["sell"]["n_open"] for f in allf)
    L += ["-" * 94,
          "%-8s %6d %9d %8d %8d" % ("ВСЕГО", tot["n"], tot["УКРАДЕНА"],
                                    tot["ВИСЯК+"], tot["ЧИСТО"]),
          "",
          "ДВЕ СВЕРКИ НА СВОИХ ДАННЫХ, А НЕ ПО ССЫЛКЕ:",
          "  * деньги по сторонам складываются в net_profit_liquidation карточки:",
          "    худшее расхождение на %d карточках %.6f - разложение полное, НЕзакрытые"
          % (len(allf), worst),
          "    корзины (их тут %d) посчитаны, а не потеряны;" % n_open,
          "  * у стороны жива не больше ОДНОЙ корзины: худшее наложение %.2f ч." % ov,
          ""]
    ev["census"] = tot
    ev["invariants"] = {"worst_decomp_err": worst, "worst_overlap_h": ov,
                        "open_baskets": n_open, "cards": len(allf)}

    # ---- 2. встречное объяснение
    L += ["=" * 94,
          "2. ВСТРЕЧНОЕ ОБЪЯСНЕНИЕ, КОТОРОЕ УБИЛО БЫ ИДЕЮ:",
          "   не та ли это сторона, что в хорошие времена и несёт доход?",
          "   Считается по ВСЕМ карточкам пула: совпадает ли сторона с самым долгим",
          "   висяком со стороной, несущей больший доход, и чем кончает сам висяк.",
          "=" * 94,
          "%-8s %8s %10s %10s %12s %12s" % ("нога", "карт", "висяк=", "висяк сам", "деньги висяков", "их доля"),
          "%-8s %8s %10s %10s %12s %12s" % ("", "", "кормилец", "в плюсе", "по ноге", "в доходе"),
          "-" * 94]
    g_same = g_pos = g_n = 0
    for sym, d in data.items():
        facts = d["facts"]
        same = pos = 0
        hang_money = inc_money = 0.0
        for f in facts:
            b, s = f["sides"]["buy"], f["sides"]["sell"]
            hv = "buy" if b["maxh"] >= s["maxh"] else "sell"    # rank:ok - дольше висела, время
            ea = "buy" if b["profit"] >= s["profit"] else "sell"  # rank:ok - описание, не отбор кандидата
            same += int(hv == ea)
            pos += int(f["sides"][hv]["long_profit"] > 0)
            hang_money += b["hang_profit"] + s["hang_profit"]
            inc_money += f["income"]
        # доля печатается ТОЛЬКО на положительной базе: 812% от суммы доходов,
        # где половина доходов отрицательна, - это не доля, а мусор
        share = ("%.0f%%" % (100.0 * hang_money / inc_money)) if inc_money > 0 else "-"
        L.append("%-8s %8d %10s %10s %12.0f %11s" % (
            sym, len(facts), "%d/%d" % (same, len(facts)), "%d/%d" % (pos, len(facts)),
            hang_money, share))
        g_same += same
        g_pos += pos
        g_n += len(facts)
    L += ["-" * 94,
          "ИТОГ: сторона с самым долгим висяком ЕСТЬ сторона-кормилец у %d карточек из %d (%.0f%%);"
          % (g_same, g_n, 100.0 * g_same / g_n if g_n else 0.0),
          "      сам висяк кончает В ПЛЮСЕ у %d из %d (%.0f%%)."
          % (g_pos, g_n, 100.0 * g_pos / g_n if g_n else 0.0), ""]
    ev["counter"] = {"hang_is_earner": g_same, "hang_profitable": g_pos, "n": g_n}

    # ---- 3. починка класса и суд против чемпиона
    L += ["=" * 94,
          "3. ПОЧИНКА КЛАССА И СУД ПРОТИВ ЧЕМПИОНА СВОЕЙ НОГИ",
          "   Правило одно на всех: закрыть ЛЮБУЮ корзину, дожившую до %.0f ч, на ОБЕИХ" % head_t,
          "   сторонах. Это УПРАВЛЕНИЕ (одинаково ко всем), а не отбор.",
          "   ДОХОД чинится вилкой T-361 (осторожно = безусловная ставка стороны,",
          "   оптимистично = ставка по коротким корзинам). ПОЛ - ОДНО ЧИСЛО: минимум",
          "   floating_min по часам, ПЕРЕЖИВШИМ правило. Вилки у знаменателя нет, и это",
          "   не упрощение: квантильная ставка замещения вырождена (теорема в",
          "   quantile_bet_binds), она совпала с этой в 166 строках из 166 до копейки.",
          "=" * 94]
    ev["repaired"] = {}
    tot_lo = tot_hi = 0.0
    n_beat_lo = n_beat_hi = n_cls = n_beat_base = 0
    # ПАРНЫЙ СЧЁТ ВЕДЁТСЯ ПО ЧИСЛИТЕЛЮ И ЗНАМЕНАТЕЛЮ ОТДЕЛЬНО, И ЭТО НЕ
    # ФОРМАЛЬНОСТЬ. Первая редакция судила только по отношению доход/пол и
    # объявляла НЕСРАВНИМОЙ любую карточку с отрицательным доходом - то есть
    # ровно тот класс, ради которого вся работа: у украденной стороны доход в
    # минусе почти всегда, и счёт получался "0 из 0". Доход и пол сравнимы
    # ВСЕГДА, отношение - только при положительном доходе на обоих концах.
    pair_inc = [0, 0, 0]                                         # выигр / ничья / проигр
    pair_flr = [0, 0, 0]
    pair_lo = [0, 0, 0, 0]                                       # выигр / ничья / проигр / несравнимо
    pair_hi = [0, 0, 0, 0]
    n_sign_flip = 0                                              # доход из минуса в плюс
    side_lo = {"victim": 0.0, "earner": 0.0}
    side_hi = {"victim": 0.0, "earner": 0.0}
    for sym, d in data.items():
        facts = d["facts"]
        ch = [f for f in facts if f["is_champion"]]
        cls = [f for f in facts if f["cls"]["class"] == "УКРАДЕНА"]
        L += ["", "--- %s: класс УКРАДЕНА - %d конфигов из %d ---" % (sym, len(cls), len(facts))]
        if ch:
            c = ch[0]
            L.append("    ЧЕМПИОН %-9s доход %+9.0f  пол %9.0f  доход/пол %+7.3f  сделок %6d"
                     % (c["run_id"], c["income"], c["floor"], c["ipf"] or 0.0, c["trades"]))
        if not cls:
            L.append("    класса нет - чинить нечего")
            ev["repaired"][sym] = []
            continue
        L += ["",
              "    %-9s %8s %8s %7s %6s | %8s %7s | %8s %7s | %8s | %7s %8s %8s %7s"
              % ("конфиг", "доход", "пол", "дох/пол", "сделок",
                 "ДОХ ост", "дох/пол", "ДОХ опт", "дох/пол", "ПОЛ",
                 "оборот", "дЖЕРТВА", "дКОРМИЛ", "бьёт?"),
              "    " + "-" * 120]
        rows_ev = []
        for f in cls:
            rep = f.get("rep") or repair(f, head_t)
            inc_lo, inc_hi = f["income"] + rep["d_lo"], f["income"] + rep["d_hi"]
            # ПОЛ ОДИН НА ОБЕ РУКИ - см. quantile_bet_binds(): второй ставки
            # у знаменателя не существует, она вырождена.
            fl = rep["floor"] or 1.0
            ipf_lo, ipf_hi = inc_lo / fl, inc_hi / fl
            cip = (ch[0]["ipf"] if ch else None) or 0.0
            base = f["ipf"] or 0.0
            # ОТРИЦАТЕЛЬНЫЙ ДОХОД ДЕЛАЕТ ОТНОШЕНИЕ НЕСРАВНИМЫМ, и это не придирка:
            # при доходе -4207 УМЕНЬШЕНИЕ пола УХУДШАЕТ доход/пол (-0.864 -> -1.059),
            # то есть починка читается как вред ровно там, где она помогла. Такие
            # строки считаются отдельно и в парный счёт по отношению не идут.
            cmp_lo = (f["income"] > 0 and inc_lo > 0)
            cmp_hi = (f["income"] > 0 and inc_hi > 0)
            # СУД ПРОТИВ ЧЕМПИОНА - ДРУГОЕ УСЛОВИЕ, ЧЕМ ПАРНЫЙ СЧЁТ С СОБОЙ.
            # Здесь сравниваются ПОЧИНЕННАЯ рука и чемпион, и отношение
            # осмысленно, как только положителен доход ПОЧИНЕННОЙ руки; каков
            # был доход ДО починки, к этому сравнению отношения не имеет.
            # Требовать здесь f["income"] > 0 значило бы выкинуть из суда ровно
            # тот класс, ради которого работа и делается.
            beat_lo = bool(inc_lo > 0 and ipf_lo > cip)
            beat_hi = bool(inc_hi > 0 and ipf_hi > cip)
            # И ТОТ ЖЕ СУД ДО ПОЧИНКИ. Без него "12 из 166 бьют чемпиона" читается
            # как заслуга правила, а это ровно тот вопрос, ради которого работа и
            # делается: СКОЛЬКО БИЛО БЫ БЕЗ НЕГО. Условие буквально то же.
            n_beat_base_l = int(bool(f["income"] > 0 and base > cip))
            # ПАРНЫЙ СЧЁТ: починенный против СЕБЯ ЖЕ нечиненного, окно то же
            for arm, ok, pair in ((ipf_lo, cmp_lo, pair_lo), (ipf_hi, cmp_hi, pair_hi)):
                if not ok:
                    pair[3] += 1
                    continue
                pair[0 if arm > base else (2 if arm < base else 1)] += 1
            # ЧИСЛИТЕЛЬ И ЗНАМЕНАТЕЛЬ ПОРОЗНЬ - осторожной ставкой, она нижняя.
            pair_inc[0 if inc_lo > f["income"] else (2 if inc_lo < f["income"] else 1)] += 1
            fl_base = f["floor"]
            pair_flr[0 if fl < fl_base else (2 if fl > fl_base else 1)] += 1
            n_sign_flip += int(f["income"] <= 0 < inc_lo)
            turn = (f["trades"] + rep["add_orders"]) / f["trades"] if f["trades"] else 0.0
            vs = rep["by_side"].get(f["cls"]["victim"] or "", {})
            es = rep["by_side"].get(f["cls"]["earner"] or "", {})
            L.append("    %-9s %8.0f %8.0f %7.3f %6d | %8.0f %7s | %8.0f %7s | %8.0f | %6.1fx %8.0f %8.0f %7s"
                     % (f["run_id"], f["income"], f["floor"], base, f["trades"],
                        inc_lo, ("%.3f" % ipf_lo) if inc_lo > 0 else "минус",
                        inc_hi, ("%.3f" % ipf_hi) if inc_hi > 0 else "минус", fl,
                        turn, vs.get("d_lo", 0.0), es.get("d_lo", 0.0),
                        "ДА/ДА" if (beat_lo and beat_hi) else ("-/ДА" if beat_hi else "нет")))
            side_lo["victim"] += vs.get("d_lo", 0.0)
            side_lo["earner"] += es.get("d_lo", 0.0)
            side_hi["victim"] += vs.get("d_hi", 0.0)
            side_hi["earner"] += es.get("d_hi", 0.0)
            tot_lo += rep["d_lo"]
            tot_hi += rep["d_hi"]
            n_cls += 1
            n_beat_lo += int(beat_lo)
            n_beat_hi += int(beat_hi)
            n_beat_base += n_beat_base_l
            rows_ev.append(_slim(f, rep))
        ev["repaired"][sym] = rows_ev
    L += ["", "=" * 94,
          "ПАРНЫЙ СЧЁТ: ПОЧИНЕННЫЙ ПРОТИВ СЕБЯ ЖЕ НЕЧИНЕНОГО, ОКНО ТО ЖЕ",
          "Числитель и знаменатель порознь (осторожная ставка - нижняя из вилки):",
          "   ДОХОД  выиграл %d / ничья %d / проиграл %d из %d"
          % (pair_inc[0], pair_inc[1], pair_inc[2], n_cls),
          "   ПОЛ    выиграл %d / ничья %d / проиграл %d из %d (выигрыш = пол стал ЛЕГЧЕ)"
          % (pair_flr[0], pair_flr[1], pair_flr[2], n_cls),
          "   ДОХОД ИЗ МИНУСА В ПЛЮС: %d из %d" % (n_sign_flip, n_cls),
          "Отношение доход/пол - только там, где доход положителен на ОБОИХ концах:",
          "   осторожно    выиграл %d / ничья %d / проиграл %d / несравнимо (доход в минусе) %d"
          % (pair_lo[0], pair_lo[1], pair_lo[2], pair_lo[3]),
          "   оптимистично выиграл %d / ничья %d / проиграл %d / несравнимо %d"
          % (pair_hi[0], pair_hi[1], pair_hi[2], pair_hi[3]),
          "",
          "И ГЛАВНЫЙ ВОПРОС - БЬЁТ ЛИ ПОЧИНЕННЫЙ ЧЕМПИОНА СВОЕЙ НОГИ ПО ДОХОД/ПОЛ:",
          "   ДО ПОЧИНКИ били %d из %d" % (n_beat_base, n_cls),
          "   ПОСЛЕ  осторожно %d из %d, оптимистично %d из %d."
          % (n_beat_lo, n_cls, n_beat_hi, n_cls),
          "   ЧИТАТЬ ЭТУ СТРОКУ ПЕРВОЙ. Если после починки чемпиона бьёт МЕНЬШЕ",
          "   конфигов, чем до неё, то правило не открывает эдж, а закрывает его:",
          "   починка отняла у %d конфигов то, что у них уже было." % max(0, n_beat_base - n_beat_lo),
          "   Если починенный ДОГОНЯЕТ чемпиона, но не обгоняет - эджа нет, есть",
          "   догоняние, и называть это надо так.",
          "   ОГОВОРКА, И ЕЁ РОД НАЗВАН - НЕ ИЗМЕРЕНО (владелец T-364): чемпион",
          "   выбран ПОД ВОРОТАМИ ПАСПОРТА, а эти %d конфигов через ворота не"
          % n_beat_base,
          "   проводились. Сравнение без ворот даёт сопернику множество выбора,",
          "   которого у кампании не было (CLAUDE.md, «ворота - связывающее",
          "   ограничение»), поэтому счёт ДО ПОЧИНКИ есть ВЕРХНЯЯ граница.",
          "",
          "РАЗЛОЖЕНИЕ ПО СТОРОНАМ - встречный довод оператора проверен прямо:",
          "   осторожно    жертва %+.0f, кормилец %+.0f (итог %+.0f)"
          % (side_lo["victim"], side_lo["earner"], tot_lo),
          "   оптимистично жертва %+.0f, кормилец %+.0f (итог %+.0f)"
          % (side_hi["victim"], side_hi["earner"], tot_hi),
          "   Правило одно на всех, поэтому оно режет висяки и у КОРМИЛЬЦА. Если",
          "   вклад кормильца отрицателен - висяки там и есть источник дохода, и",
          "   освобождение жертвы оплачивается из кармана кормильца.", ""]

    # ---- 3b. ТО ЖЕ ПРАВИЛО НА КЛАССЕ ВИСЯК+ - цена встречного объяснения
    plus = [f for d in data.values() for f in d["facts"]
            if f["cls"]["class"] == "ВИСЯК+" and f.get("rep")]
    if plus:
        p_lo = sum(f["rep"]["d_lo"] for f in plus)
        p_hi = sum(f["rep"]["d_hi"] for f in plus)
        hurt = sum(1 for f in plus if f["rep"]["d_lo"] < 0)
        hurt_hi = sum(1 for f in plus if f["rep"]["d_hi"] < 0)
        L += ["=" * 94,
              "3b. ЦЕНА ВСТРЕЧНОГО ОБЪЯСНЕНИЯ: ТО ЖЕ ПРАВИЛО НА КЛАССЕ ВИСЯК+",
              "    Это карточки, где висяк той же длины ОКУПИЛСЯ. Если правило и там",
              "    в плюсе - висяк вообще лишний; если в минусе - оператор прав, что",
              "    у части конфигов пересиживание И ЕСТЬ источник дохода.",
              "=" * 94,
              "    карточек класса ВИСЯК+ с посчитанной починкой: %d" % len(plus),
              "    правило стоит: осторожно %+.0f, оптимистично %+.0f за окно" % (p_lo, p_hi),
              "    ВРЕДИТ (выигрыш < 0): осторожно %d из %d, оптимистично %d из %d"
              % (hurt, len(plus), hurt_hi, len(plus)), ""]
        ev["hang_plus"] = {"n": len(plus), "sum_d_lo": p_lo, "sum_d_hi": p_hi,
                           "hurt_lo": hurt, "hurt_hi": hurt_hi}
    ev["verdict"] = {"pair_lo": pair_lo, "pair_hi": pair_hi,
                     "pair_income": pair_inc, "pair_floor": pair_flr,
                     "sign_flips": n_sign_flip,
                     "beat_base": n_beat_base,
                     "beat_lo": n_beat_lo, "beat_hi": n_beat_hi, "n": n_cls,
                     "sum_d_lo": tot_lo, "sum_d_hi": tot_hi,
                     "side_lo": side_lo, "side_hi": side_hi}

    # ---- 3c. ПОЛОСА ПОРОГОВ ЦЕЛИКОМ
    band_rows = [f for f in cls_all_band(data) if f.get("band")]
    if band_rows:
        L += ["=" * 94,
              "3c. ПОЛОСА ПОРОГОВ ЦЕЛИКОМ ПО КЛАССУ УКРАДЕНА (%d конфигов)" % len(band_rows),
              "    Заголовочный порог %.0f ч НАЗНАЧЕН заранее. Полоса печатается вся,"
              % head_t,
              "    чтобы видно было: выбери мы порог по тому, где вышло лучше, это был",
              "    бы отбор по подогнанной величине, а не управление.",
              "=" * 94,
              "    %7s %12s %12s %12s %10s %10s" % ("порог,ч", "ДОХОД ост", "ДОХОД опт",
                                                    "ПОЛ", "освоб.ч", "новых"),
              "    %7s %12s %12s %12s %10s %10s" % ("", "", "", "", "", "упоров"),
              "    " + "-" * 72]
        band_ev = {}
        for T in THRESHOLDS:
            s_lo = sum(f["band"][T]["d_lo"] for f in band_rows)
            s_hi = sum(f["band"][T]["d_hi"] for f in band_rows)
            fl = sum(f["band"][T]["floor"] for f in band_rows)
            fr = sum(f["band"][T]["freed"] for f in band_rows)
            nf = sum(f["band"][T]["new_forced"] for f in band_rows)
            L.append("    %7.0f %12.0f %12.0f %12.0f %10.0f %10.0f"
                     % (T, s_lo, s_hi, fl, fr, nf))
            band_ev[int(T)] = {"d_lo": s_lo, "d_hi": s_hi, "floor": fl,
                               "freed": fr, "new_forced": nf}
        base_fl = sum(f["floor"] for f in band_rows)
        L += ["    " + "-" * 72,
              "    для сравнения: пол класса БЕЗ правила %.0f" % base_fl, ""]
        ev["band"] = band_ev

    # ---- 4. потолок идеи
    champs = [f for d in data.values() for f in d["facts"] if f["is_champion"]]
    ch_income = sum(f["income"] for f in champs)
    cls_all = [f for d in data.values() for f in d["facts"]
               if f["cls"]["class"] == "УКРАДЕНА"]
    cls_inc = sum(f["income"] for f in cls_all)
    best_lo = max((f["income"] + (f.get("rep") or {}).get("d_lo", 0.0) for f in cls_all),
                  default=0.0)
    best_hi = max((f["income"] + (f.get("rep") or {}).get("d_hi", 0.0) for f in cls_all),
                  default=0.0)
    ch_best = max((f["income"] for f in champs), default=0.0)
    def _med(v):
        v = sorted(v)
        return v[len(v) // 2] if v else 0.0
    turns = [(f["trades"] + (f.get("rep") or {}).get("add_orders", 0.0)) / f["trades"]
             for f in cls_all if f["trades"]]
    forced = [(f.get("rep") or {}).get("new_forced", 0.0) for f in cls_all]
    per_cfg_victim = (side_lo["victim"] / len(cls_all)) if cls_all else 0.0
    per_cfg_champ = (ch_income / len(champs)) if champs else 0.0
    L += ["=" * 94,
          "4. ПОТОЛОК ИДЕИ В ДЕНЬГАХ - ДАЖЕ В САМОМ БЛАГОПРИЯТНОМ СЛУЧАЕ",
          "=" * 94,
          "   НА ОДИН КОНФИГ, а не суммой по классу - иначе 166 чужих конфигов",
          "   сравниваются с пятью чемпионами и число раздувается на ровном месте:",
          "     освобождение ЖЕРТВЫ (осторожно) %+.0f на конфиг за 4.1 года;"
          % per_cfg_victim,
          "     чемпион своей ноги приносит %+.0f на конфиг за то же окно;"
          % per_cfg_champ,
          "     это %.1f%% от дохода чемпиона - И ЭТО ВЕРХНЯЯ ОЦЕНКА ЭТОЙ ПОЛОВИНЫ,"
          % (100.0 * per_cfg_victim / per_cfg_champ if per_cfg_champ else 0.0),
          "     потому что «жертва» опознана ПО ИСХОДУ ВСЕГО ОКНА, то есть с полным",
          "     знанием будущего; в момент решения такого знания нет.",
          "   ЦЕНА, КОТОРУЮ ЭТО СТОИТ: оборот медианно %.1fx (больше 2x у %d конфигов"
          % (_med(turns), sum(1 for x in turns if x > 2.0)),
          "   из %d), и правило само плодит упоры - %.0f новых принудительных закрытий"
          % (len(turns), _med(forced)),
          "   на конфиг медианно. Оборот в карточках НЕ ОПЛАЧЕН: проскальзывание и",
          "   комиссия растут с ним линейно (T-155).",
          "",
          "   Освобождение по всему найденному классу (%d конфигов): осторожно %+.0f,"
          % (n_cls, tot_lo),
          "   оптимистично %+.0f за окно 2022-06..2026-07 (4.1 года)." % tot_hi,
          "   Класс до починки приносит %+.0f, после починки %+.0f .. %+.0f."
          % (cls_inc, cls_inc + tot_lo, cls_inc + tot_hi),
          "   %d действующих чемпионов за то же окно приносят %+.0f (лучший %+.0f)."
          % (len(champs), ch_income, ch_best),
          "   Освобождение против дохода чемпионов: осторожно %.1f%%, оптимистично %.1f%%."
          % (100.0 * tot_lo / ch_income if ch_income else 0.0,
             100.0 * tot_hi / ch_income if ch_income else 0.0),
          "   ЛУЧШИЙ ПОЧИНЕННЫЙ КОНФИГ КЛАССА даёт %+.0f (оптимистично %+.0f) против"
          % (best_lo, best_hi),
          "   лучшего чемпиона %+.0f - то есть %.2fx .. %.2fx."
          % (ch_best, (best_lo / ch_best) if ch_best else 0.0,
             (best_hi / ch_best) if ch_best else 0.0),
          "   ЧИТАТЬ ТАК: это деньги НЕ чемпионов, а чужих конфигов класса; чтобы их",
          "   получить, конфиг класса надо сперва ПОСТАВИТЬ ВМЕСТО чемпиона, то есть",
          "   отдать доход чемпиона взамен. Складывать одно с другим нельзя.", ""]
    ev["ceiling"] = {"champion_income": ch_income, "champion_best": ch_best,
                     "class_income": cls_inc, "best_repaired_lo": best_lo,
                     "best_repaired_hi": best_hi,
                     "sum_d_lo": tot_lo, "sum_d_hi": tot_hi}

    # ---- 5. как это ИСКАТЬ, если бы эдж был - управление против отбора
    L += ["=" * 94,
          "5. ЧТО ЗДЕСЬ УПРАВЛЕНИЕ, А ЧТО БЫЛО БЫ ОТБОРОМ",
          "=" * 94,
          "   УПРАВЛЕНИЕ (правило, применяемое ко ВСЕМ одинаково, предпроверка",
          "   переносимости не требуется): «закрыть любую корзину, дожившую до T часов»",
          "   при T, назначенном заранее и одном на все конфиги и обе стороны. Именно",
          "   это здесь и посчитано.",
          "   ОТБОРОМ (запрещён без предпроверки scripts/rank_signal.py, пороги",
          "   rho > 0.4 И drift/spread < 1.0, в обе стороны разреза) было бы:",
          "     * выбрать КОНФИГ по тому, сколько ему принесла починка на этом же окне;",
          "     * выбрать СВОЙ порог T каждому конфигу по его же исходу;",
          "     * взять верх списка по признаку токсичности T-361 - он посчитан по",
          "       ДЕНЬГАМ окна и потому подогнан;",
          "     * опубликовать СПИСОК ИМЁН найденного класса как знание: состав класса",
          "       пересчитывается в момент решения, а не запоминается.",
          "   СТРУКТУРНЫЙ ПРИЗНАК, который ранжировать МОЖНО и который здесь и",
          "   использован как описание: возраст корзины, число колен, занятость",
          "   стороны, наличие незакрытой корзины на конец окна - это форма следа,",
          "   а не выбранная по деньгам величина.", ""]

    L += ["-" * 94,
          "ГРАНИЦА КОРПУСА (не лечится прогоном): пять ног, одно окно, одна книга.",
          "ГРАНИЦА КОРПУСА: это ОЦЕНКА контрфакта, а не контрфакт. Закрыв корзину",
          "раньше, мы меняем траекторию - освобождённая сторона не повторит те же",
          "сделки. Точную цифру даст только прогон.",
          "СМЕЩЕНИЕ ЧИСЛИТЕЛЯ НАЗВАНО (наследуется от T-361 и оно ПРОТИВ гипотезы):",
          "перенос к моменту T прорастает по времени, а лот растёт с глубиной, значит",
          "к раннему моменту начислено меньше - прибор завышает уже уплаченное.",
          "СМЕЩЕНИЕ ЗНАМЕНАТЕЛЯ НАЗВАНО И ОНО ЗА ГИПОТЕЗУ: даже осторожная ставка пола",
          "не знает, что освобождённая сторона откроет корзину В ДРУГОЙ МОМЕНТ рынка."]
    return chr(10).join(L) + chr(10), ev


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--limit", type=int, default=0, help="карточек на ногу (мини-прогон)")
    ap.add_argument("--symbol", action="append")
    ap.add_argument("--threshold", type=float, default=HEAD_T)
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports", "T364_stolen_side.txt"))
    ap.add_argument("--json", default=os.path.join(ROOT, "docs", "reports", "T364_stolen_side.json"))
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    legs = tuple(x for x in LEGS if not a.symbol or x[0] in {s.upper() for s in a.symbol})
    data = collect(legs, limit=a.limit, threshold=a.threshold)
    txt, ev = render(data, head_t=a.threshold)
    io.open(a.out, "w", encoding="utf-8", newline=chr(10)).write(txt)
    io.open(a.json, "w", encoding="utf-8", newline=chr(10)).write(
        json.dumps(ev, ensure_ascii=False, indent=1))
    print(txt, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
