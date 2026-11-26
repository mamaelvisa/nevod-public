# -*- coding: utf-8 -*-
"""Лучшая Корзина Проекта для режима копилки: депозит, доход, просадка, ФВ, Шарп.

ЧТО ЗДЕСЬ СЧИТАЕТСЯ И ПОЧЕМУ ИМЕННО ТАК.

Оператор просит корзину для режима «копилка»: деньги вложили, торгуем, КАЖДЫЙ тейк
сразу уходит в копилку, и накопления денег на счёте сверх внесённого не бывает
(оператор 24.09, T-457). Это не то же самое, что корзина с максимальным итогом:
невыведенной прибыли на счёте нет, подушкой маржи ей служить нечем, и всякая схема,
которая выигрывала за счёт накопления, здесь теряет своё преимущество. Вся
арифметика идёт через t268_mutual_aid.withdrawal_machine и считает ТОЛЬКО вынутый
кэш.

ПОПРАВКА 24.09 (T-457). Первая редакция этого прибора (24.09, утро) считала машиной с
выводом РАЗ В 30 ДНЕЙ и только свободной маржи: между выплатами и в засухи прибыль
копилась на счёте и работала подушкой. Оператор: это было рассуждение, а не правило.
Отчёты той редакции остаются как были - это улика того, что было отправлено; новые
числа лежат рядом с суффиксом .piggy.

КОРЗИНА ВЫБИРАЕТСЯ ПРАВИЛОМ, А НЕ ПЕРЕБОРОМ ПОДМНОЖЕСТВ. Перебор 2^16 подмножеств с
выбором лучшего - это ровно тот винерский проклятый отбор, который конституция
запрещает: верхушка большого перебора есть самая удачливая ошибка измерения. Правило
пре-регистрировано ниже и применяется как есть.

ПРАВИЛО (записано ДО прогона):
  1. Вселенная - ноги планки профиля минус отстранённые (load_legs делает это сам).
  2. Ранг ноги - её СОБСТВЕННАЯ доходность на капитал за год: одиночная машина вывода
     на своём одиночном капитале, yield_pct. Ранжировать НОГУ по доходу за длинное
     окно конституция разрешает явно, но разрешение не освобождает от проверки:
     rho меряется на половинах окна в ОБЕ стороны и печатается до таблицы.
  3. Диверсификация: одна валюта не больше чем в CURRENCY_CAP ногах. Это структурный
     признак, а не деньги, и отбором по исходу не является.
  4. Ширина не больше WIDTH. WIDTH выбран НЕ по исходу: 12 - ширина марафона стартов
     (t276_withdraw_shift), единственная ширина, для которой у проекта вообще есть
     распределение по дням рождения. Стартов со всеми 16 ногами в корпусе НОЛЬ.

ПЯТЬ ВЕЛИЧИН, КОТОРЫЕ ПРОСИЛ ОПЕРАТОР, И ЧТО В НИХ ВЛОЖЕНО.
  * ДЕПОЗИТ - joint_capital: модуль худшего часа суммы плавающих кривых плюс половина
    пиковой маржи, с запасом 1.25. Та же формула, что у планки. Капитал калиброван на
    окне, СОДЕРЖАЩЕМ кризис (05.08.2024 внутри), как требует конституция.
  * ОЖИДАЕМЫЙ ДОХОД - выведенный кэш за год и он же в процентах депозита. Рядом всегда
    печатается доля пустых месяцев: машина стабильных денег это НЕ высокая медиана, а
    приемлемый p10 при короткой засухе.
  * МАКСИМАЛЬНАЯ ПРОСАДКА - по пути эквити счёта (баланс плюс плавающее) против своего
    бегущего пика, и путь начинается с ВНЕСЁННОГО. В копилке баланс не выше депозита
    никогда, поэтому просадка ниже внесённого - это худшая сумма плавающих плюс ещё не
    покрытые убыточные циклы, то самое, что владелец видит на счёте.
    Отдельно считается просадка ПОЛНОГО СОСТОЯНИЯ (счёт плюс уже вынутый кэш): она
    меньше, потому что вынутые деньги не падают, и путать их нельзя.
  * ФАКТОР ВОССТАНОВЛЕНИЯ - вынутый кэш делить на просадку счёта в деньгах.
  * ШАРП - ДВА, и они отвечают на разные вопросы. Шарп выплат берётся по месячным
    выплатам, делённым на депозит: выплата не бывает отрицательной, поэтому эта
    величина меряет не риск, а РОВНОСТЬ ручья, и пустой месяц роняет её честно.
    Шарп состояния берётся по месячным приростам полного состояния и у него есть
    отрицательные месяцы - это классическая мера, которую обычно и имеют в виду.

ПРОВЕРКИ, БЕЗ КОТОРЫХ ТАБЛИЦА НЕ ЧИТАЕТСЯ:
  * рука БЕЗ ОТБОРА (все ноги планки) - показывает, что купил сам отбор;
  * СЛУЧАЙНЫЙ КОНТРОЛЬ той же ширины - единственное, что отделяет «правило помогло» от
    «помогла диверсификация сама по себе». Конституция считает его частью опыта.
"""
import argparse
import io
import json
import math
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import costbook                                                   # noqa: E402
from provenance import stamp                                      # noqa: E402

#: одна валюта не больше чем в стольких ногах - против корзины, которая на деле
#: одна ставка. Константа пре-регистрирована, по исходу не двигается.
CURRENCY_CAP = 3
#: ширина марафона стартов: стартов со всеми 16 ногами в корпусе ноль
WIDTH = 12
#: сколько случайных подмножеств в контроле
CONTROL_DRAWS = 40
#: зерно контроля - чтобы таблица воспроизводилась дословно
SEED = 450
#: ПЕРИОД ОТЧЁТА о выплатах (не расписание вывода: в копилке вывод на каждом тейке)
EVERY_DAYS = 30.0


def rule_label() -> str:
    """Строка правила денег для шапки - общая с машиной вывода."""
    from t268_mutual_aid import rule_label as _rl
    return _rl(EVERY_DAYS)
SEC_MONTH = 30.0 * 86400.0


# --------------------------------------------------------------------------- ноги

def currencies(sym: str):
    """('EUR', 'USD') из 'EURUSD'. Структурный признак, денег не касается."""
    s = str(sym).upper()
    return (s[:3], s[3:6])


def slice_legs(legs: dict, t0=None, t1=None) -> dict:
    """Те же ноги, но только часы и корзины внутри [t0, t1). Для проверки ранга."""
    out = {}
    for s, v in legs.items():
        hours = [h for h in v["hours"]
                 if (t0 is None or h[0] >= t0) and (t1 is None or h[0] < t1)]
        cyc = [c for c in v["cycles"]
               if (t0 is None or c[0] >= t0) and (t1 is None or c[0] < t1)]
        if not hours:
            continue
        out[s] = {"hours": hours, "cycles": cyc, "plank": v["plank"]}
    return out


def window_of(legs: dict):
    """(первый час, последний час) по всем ногам."""
    es = [h[0] for v in legs.values() for h in v["hours"]]
    return (min(es), max(es)) if es else (0, 0)


# ------------------------------------------------------------------- арифметика

def drawdown(series):
    """Максимальная просадка ряда против его бегущего пика.

    Возвращает (просадка в деньгах, просадка в долях пика, индекс пика, индекс дна).
    Ряд, который только растёт, даёт ноль - и это не ошибка, а ответ."""
    if not series:
        return (0.0, 0.0, 0, 0)
    peak, pi = float(series[0]), 0
    best, bp, bt, from_peak = 0.0, 0, 0, float(series[0])
    for i, x in enumerate(series):
        x = float(x)
        if x > peak:
            peak, pi = x, i
        d = peak - x
        if d > best:
            # ДОЛЯ БЕРЁТСЯ ОТ ТОГО ПИКА, С КОТОРОГО ПАДАЛИ, а не от последнего пика
            # ряда: на растущем ряду последний пик выше, и просадка читалась бы
            # мельче, чем была. Поймано самопроверкой 24.09 (0.231 вместо 0.25).
            best, bp, bt, from_peak = d, pi, i, peak
    frac = (best / from_peak) if from_peak > 0 else 0.0
    return (best, frac, bp, bt)


def sharpe(rets, periods: int = 12):
    """Шарп по ряду периодных доходностей при нулевой безрисковой ставке.

    Ряд короче двух точек или с нулевым разбросом ответа не имеет - возвращается
    None, а не бесконечность: бесконечный Шарп в таблице читается как рекорд."""
    xs = [float(x) for x in (rets or [])]
    if len(xs) < 2:
        return None
    m = sum(xs) / len(xs)
    var = sum((x - m) ** 2 for x in xs) / (len(xs) - 1)
    sd = math.sqrt(var)
    if sd <= 0.0:
        return None
    return (m / sd) * math.sqrt(periods)


def monthly_marks(track):
    """Те же месячные вёдра, что у monthly_wealth, но с ЭПОХОЙ правого края.

    Нужна, чтобы у худшего месяца была ДАТА: "худший месяц -7.8%" без даты не
    проверяем ничем, а с датой сразу видно, совпал ли он с известным событием."""
    if not track:
        return []
    t0 = track[0][0]
    out, cur, last = [], 0, None
    for e, eq, _bal, cash in track:
        k = int((e - t0) // SEC_MONTH)
        if k != cur and last is not None:
            out.append(last)
            cur = k
        last = (e, float(eq) + float(cash))
    if last is not None:
        out.append(last)
    return out


def monthly_wealth(track):
    """Помесячные точки полного состояния (эквити плюс уже вынутый кэш).

    Берётся ПОСЛЕДНЯЯ точка каждого месячного ведра. Вёдра нарезаются от первого
    часа ровными тридцатидневками - тем же шагом, каким машина платит, чтобы
    месяц Шарпа и месяц выплаты были одним и тем же месяцем."""
    if not track:
        return []
    t0 = track[0][0]
    out, cur, last = [], 0, None
    for e, eq, _bal, cash in track:
        k = int((e - t0) // SEC_MONTH)
        if k != cur and last is not None:
            out.append(last)
            cur = k
        last = float(eq) + float(cash)
    if last is not None:
        out.append(last)
    return out


def returns_of(levels):
    """Доходности по ряду уровней. Нулевой или отрицательный уровень обрывает ряд."""
    out = []
    for i in range(1, len(levels)):
        prev = levels[i - 1]
        if prev <= 0:
            continue
        out.append((levels[i] - prev) / prev)
    return out


def recovery(cash, dd):
    """Фактор восстановления. Нулевая просадка ответа не имеет - None, не бесконечность."""
    return (float(cash) / float(dd)) if dd and dd > 0 else None


# ---------------------------------------------------------------------- оценка

def evaluate(legs: dict, subset=None, name: str = "", capital=None) -> dict:
    """Полная выкладка по корзине: депозит, кэш, просадки, ФВ, два Шарпа.

    capital - НЕОБЯЗАТЕЛЬНАЯ подмена депозита: та же корзина, но денег больше или
    меньше, чем требует формула пола. Нужна для лестницы капитала. Знаменатель p*
    при этом остаётся БАЗОВЫМ полом, потому что запас над полом эту величину не
    двигает (T-234), и подменять её означало бы обещать матери улучшение, которого
    измерение не показывает."""
    from t268_mutual_aid import joint_capital, withdrawal_machine
    sub = {s: legs[s] for s in (subset if subset is not None else legs) if s in legs}
    if not sub:
        return {"name": name, "legs": 0, "empty": True}
    base = joint_capital(sub)
    cap = float(capital) if capital else base
    track = []
    wm = withdrawal_machine(sub, cap, cushion=0.0, every_days=EVERY_DAYS, track=track)
    eq_path = [p[1] for p in track]
    w_path = [p[1] + p[3] for p in track]
    # СЧЁТ НАЧИНАЕТСЯ С ВНЕСЁННОГО: до первой сделки на нём ровно депозит. В копилке
    # эквити поднимается выше депозита только плавающим плюсом, и если окно (или срез
    # окна при сдвиге старта) открывается висяком, бегущий пик ряда без этой точки
    # стоял бы НИЖЕ внесённого, а просадка от пика читалась бы меньше просадки от
    # внесённого. Поймано самопроверкой 24.09 (T-457): 280 против 740.
    dd, dd_frac, _pi, ti = drawdown([cap] + eq_path)
    ti = max(0, ti - 1)
    wdd, wdd_frac, _wpi, _wti = drawdown([cap] + w_path)
    # ВЫПЛАТЫ как доходность депозита: ровность ручья, а не риск
    pays = payout_series(track)
    sh_pay = sharpe([p / cap for p in pays]) if cap else None
    marks = monthly_marks(track)
    w_rets = returns_of([v for _e, v in marks])
    sh_w = sharpe(w_rets)
    # ДАТА ХУДШЕГО МЕСЯЦА: доходность i-я считается между отметками i и i+1,
    # поэтому месяц заканчивается отметкой i+1.
    w_at = None
    if w_rets:
        k = min(range(len(w_rets)), key=lambda i: w_rets[i])
        if k + 1 < len(marks):
            import datetime as _dt
            w_at = _dt.datetime.utcfromtimestamp(marks[k + 1][0]).strftime("%Y-%m-%d")
    cycles = sum(len(v["cycles"]) for v in sub.values())
    return {
        "name": name, "legs": len(sub), "symbols": sorted(sub),
        "deposit": cap, "cash": wm["cash"], "cash_per_year": wm["cash_per_year"],
        "yield_pct": wm["yield_pct"], "years": wm["years"],
        "dd_money": dd, "dd_pct_peak": 100.0 * dd_frac,
        "dd_pct_deposit": (100.0 * dd / cap) if cap else 0.0,
        "dd_at": (track[ti][0] if track and ti < len(track) else None),
        "eq_peak": (max(eq_path) if eq_path else 0.0),
        "eq_trough": (min(eq_path) if eq_path else 0.0),
        # ПРОСАДКА ОТ ВНЕСЁННОГО - главная из трёх для владельца копилки: "сколько от
        # моих денег осталось на счёте". В копилке это худшая сумма плавающих плюс ещё
        # не покрытые убыточные циклы; прибыли на счёте, которая бы её смягчала, нет.
        # Это БУМАЖНЫЙ минус открытых позиций, пока их не закрыли, - см. "balance_min".
        "below_deposit_money": max(0.0, cap - (min(eq_path) if eq_path else cap)),
        "below_deposit_pct": (100.0 * max(0.0, cap - (min(eq_path) if eq_path else cap))
                             / cap) if cap else 0.0,
        # p* - НЕ ВЕРОЯТНОСТЬ, А ЧАСТОТА: насколько часто может случаться провал
        # РАЗМЕРОМ В ПОЛ, чтобы доход его ещё окупал (T-234). Знаменатель - пол плюс
        # половина пиковой маржи, то есть депозит без надбавки 1.25, поэтому запас
        # над полом эту величину НЕ двигает: капитал в дроби сокращается.
        "base_capital": base, "capital_mult": (cap / base) if base else 1.0,
        "p_star_month": ((wm["cash_per_year"] / 12.0) / (base / 1.25)) if base else None,
        # ХУДШИЙ МЕСЯЦ СЧИТАЕТСЯ ПО ПОЛНОМУ СОСТОЯНИЮ ПО РЫНКУ, а не по закрытым
        # корзинам: разнесение корзины по месяцу ОТКРЫТИЯ и оценка висяка ценой конца
        # прогона уже один раз превращали 48 прибыльных месяцев из 50 в 44, а худший
        # -5.8% в -19.2%. Здесь этой подмены нет - ряд снят с почасового эквити.
        "worst_month_pct": (100.0 * min(w_rets)) if w_rets else None,
        "worst_month_at": w_at,
        "best_month_pct": (100.0 * max(w_rets)) if w_rets else None,
        "months_negative": sum(1 for x in w_rets if x < 0),
        "months_total": len(w_rets),
        "wealth_dd_money": wdd, "wealth_dd_pct": 100.0 * wdd_frac,
        "recovery": recovery(wm["cash"], dd),
        "sharpe_pay": sh_pay, "sharpe_wealth": sh_w,
        "dry_share": wm["dry_share"], "longest_dry": wm["longest_dry"],
        "payouts": wm["payouts"], "paid": wm["paid"],
        "pay_median": wm["pay_median"], "pay_min": wm["pay_min"],
        "pay_max": wm["pay_max"],
        "worst_level": wm["worst_level"], "alive": wm["alive"],
        "dead_at": wm["dead_at"], "cycles": cycles,
        # КАКИМ ПРАВИЛОМ ДЕНЕГ ПОСЧИТАНО - отчёт обязан говорить это сам (T-457)
        "mode": wm.get("mode"), "loss_cycles": wm.get("loss_cycles"),
        "loss_sum": wm.get("loss_sum"),
        # ДНО СЧЁТА С ДАТОЙ И ВЫНУТЫМ К ТОМУ ЧАСУ: без них "просадка ниже внесённого"
        # читается как потерянные деньги (оператор, 24.09)
        "trough_at": (track[min(range(len(track)), key=lambda i: track[i][1])][0]
                      if track else None),
        "cash_at_trough": (track[min(range(len(track)), key=lambda i: track[i][1])][3]
                           if track else None),
        # НИЖЕ ВНЕСЁННОГО ЗАФИКСИРОВАНО - минимальный БАЛАНС: если он равен депозиту,
        # весь минус был бумажным (ни один цикл не закрылся так, чтобы задеть депозит)
        "balance_min": (min(p[2] for p in track) if track else cap),
        "balance_min_at": (min(track, key=lambda p: p[2])[0] if track else None),
        "balance_at_trough": (track[min(range(len(track)), key=lambda i: track[i][1])][2]
                              if track else None),
    }


def payout_series(track):
    """Ряд МЕСЯЧНЫХ ВЫПЛАТ из уже посчитанного трека.

    Выплата месяца - прирост колонки кэша за это месячное ведро. Вёдра нарезаются
    тем же шагом EVERY_DAYS, каким платит машина, поэтому ведро и платёж это один
    и тот же месяц. Пустой месяц попадает в ряд НУЛЁМ, а не выпадает: доля пустых
    месяцев и есть регулярность дохода, и терять её нельзя (T-268)."""
    if not track:
        return []
    t0 = track[0][0]
    out, cur, seen = [], 0, 0.0
    for e, _eq, _bal, cash in track:
        k = int((e - t0) // SEC_MONTH)
        while k > cur:
            out.append(cash - seen)
            seen = cash
            cur += 1
    tail = track[-1][3] - seen
    if tail > 0:
        out.append(tail)
    return out


# ------------------------------------------------------------------- правило

def standalone_table(legs: dict) -> list:
    """Одиночная доходность каждой ноги: (символ, %/год, кэш/год, капитал)."""
    from t268_mutual_aid import joint_capital, withdrawal_machine
    rows = []
    for s in sorted(legs):
        one = {s: legs[s]}
        cap = joint_capital(one)
        if cap <= 0:
            continue
        wm = withdrawal_machine(one, cap, cushion=0.0, every_days=EVERY_DAYS)
        rows.append((s, wm["yield_pct"], wm["cash_per_year"], cap))
    return rows


def order_of(rows: list) -> list:
    """Порядок ног по одиночной доходности на капитал, от большей к меньшей."""
    # rank:ok - ранжируется НОГА по доходу за длинное окно, что конституция
    # разрешает прямо; перенос порядка меряется precheck() на половинах окна в
    # обе стороны и печатается до таблицы, а не подразумевается.
    return [r[0] for r in sorted(rows, key=lambda r: (-r[1], r[0]))]


def pick(order: list, width: int = WIDTH, cap: int = CURRENCY_CAP) -> list:
    """Правило отбора: идти по рангу и брать, пока валютный потолок позволяет."""
    used, out = {}, []
    for s in order:
        if len(out) >= width:
            break
        a, b = currencies(s)
        if used.get(a, 0) >= cap or used.get(b, 0) >= cap:
            continue
        used[a] = used.get(a, 0) + 1
        used[b] = used.get(b, 0) + 1
        out.append(s)
    return out


#: признаки ноги, которые можно мерить на окне, и куда у них "лучше".
#: Деньги и структура намеренно стоят в одном списке: вопрос не в том, какой
#: признак приятнее, а в том, какой ПЕРЕНОСИТСЯ с половины на половину.
METRICS = (
    ("%/год",       "yield_pct",       +1),
    ("кэш/год",     "cash_per_year",   +1),
    ("пусто %",     "dry_share",       -1),
    ("засуха, мес", "longest_dry",     -1),
    ("уровень",     "worst_level",     +1),
    ("депозит",     "deposit",         -1),
    ("просадка %",  "dd_pct_deposit",  -1),
    ("медиана/деп", "pay_share",       +1),
    ("корзин/год",  "cycles_per_year", +1),
)


def leg_profiles(legs: dict) -> dict:
    """Полная выкладка по КАЖДОЙ ноге в одиночку. Основа и для ранга, и для фильтров."""
    out = {}
    for sym in sorted(legs):
        ev = evaluate(legs, [sym], sym)
        if ev.get("empty") or not ev.get("deposit"):
            continue
        ev["pay_share"] = ev["pay_median"] / ev["deposit"]
        ev["cycles_per_year"] = ev["cycles"] / max(1e-9, ev["years"])
        out[sym] = ev
    return out


def transfer(legs: dict) -> list:
    """ПЕРЕНОСИТСЯ ЛИ ПРИЗНАК С ПОЛОВИНЫ НА ПОЛОВИНУ - для каждого признака сразу.

    Смысл в том, что выбирать корзину можно только по тому, что доживает до
    следующего окна. Признак считается пригодным, если ворота проходят ОБЕ стороны
    раскола: rho сам по себе симметричен, а цена переноса относительно разброса -
    нет, и односторонняя проверка тут обманывает.

    ВЫБОР ПРИЗНАКА ПО ЭТОЙ ТАБЛИЦЕ - НЕ ОТБОР ПО ИСХОДУ: здесь нет ни доллара
    результата корзины, только устойчивость порядка. Конституция ровно это и велит
    сделать ДО ранжирования."""
    import rank_signal
    t0, t1 = window_of(legs)
    mid = t0 + (t1 - t0) // 2
    A = leg_profiles(slice_legs(legs, t0, mid))
    B = leg_profiles(slice_legs(legs, mid, t1))
    common = sorted(set(A) & set(B))
    rows = []
    for title, key, sign in METRICS:
        a = [float(A[s][key]) for s in common]
        b = [float(B[s][key]) for s in common]
        fwd = rank_signal.signal(a, b, title)
        bwd = rank_signal.signal(b, a, title)
        rows.append({"title": title, "key": key, "sign": sign, "n": len(common),
                     "rho": fwd.get("rho"),
                     "ratio_fwd": fwd.get("ratio"), "ratio_back": bwd.get("ratio"),
                     "allowed": bool(fwd.get("allowed") and bwd.get("allowed")),
                     "verdict": fwd.get("verdict")})
    return sorted(rows, key=lambda r: -(r["rho"] if r["rho"] is not None else -9))


def render_transfer(rows: list) -> list:
    L = ["ЧТО ВООБЩЕ ПЕРЕНОСИТСЯ С ПОЛОВИНЫ НА ПОЛОВИНУ (ворота: rho > 0.4 и цена",
         "переноса меньше разброса В ОБЕ СТОРОНЫ). Выбирать корзину можно только по",
         "тому, что доживает до следующего окна:"]
    L.append("  %-14s %7s  %10s  %10s  %s" % ("признак", "rho", "цена A->B",
                                              "цена B->A", "вердикт"))
    for r in rows:
        L.append("  %-14s %+7.3f  %10s  %10s  %s"
                 % (r["title"], r["rho"] if r["rho"] is not None else 0.0,
                    _f(r["ratio_fwd"], "%.2f"), _f(r["ratio_back"], "%.2f"),
                    "ПРИГОДЕН" if r["allowed"] else r["verdict"]))
    return L


#: правило матери. Константы пре-регистрированы и по исходу не двигаются.
MOTHER_WIDTH = 8          # уже, чем правило дохода: меньше ног - понятнее корзина
MOTHER_CCAP = 2           # одна валюта не больше чем в двух ногах
MOTHER_DOM = 0.35         # ни одна нога не требует больше трети капитала корзины


def dominance_trim(chosen: list, caps: dict, share: float = MOTHER_DOM,
                   floor_legs: int = 3) -> list:
    """Выбросить ногу, которая одна задаёт депозит корзины, и повторять до предела.

    Зачем: T-399 поймал случай, где одиночный пол USDJPY доходил до 0.64..0.98
    совместного пола ВСЕЙ корзины. Такая корзина только выглядит корзиной: платит за
    риск одной ноги, а доход делит на всех. Признак структурный и, что важно,
    ПЕРЕНОСИТСЯ: депозит ноги идёт по половинам с rho +0.835.

    Детерминировано и без перебора: выбрасывается всегда самая дорогая, пока её доля
    выше порога либо пока ног не осталось floor_legs."""
    cur = list(chosen)
    while len(cur) > floor_legs:
        tot = sum(caps[s] for s in cur) or 1.0
        worst = max(cur, key=lambda x: caps[x])
        if caps[worst] / tot <= share:
            break
        cur.remove(worst)
    return cur


def coinflip_legs(path: str = None) -> set:
    """Ноги, у которых чемпион выбран МОНЕТКОЙ - отрыв от второго места мал.

    Признак СТРУКТУРНЫЙ и вычисляется до всякого результата корзины: он смотрит
    только на расстояние между первым и вторым местом в реестре. Основание -
    T-452 и T-455: порядок по критерию income/floor между половинами окна не
    переносится, значит там, где чемпион почти вровень со вторым, выбор сделан
    метрикой без сигнала. Нога, выбранная монеткой, в корзине, которую советуют
    матери, неуместна независимо от того, что она показала на этом окне."""
    import t452_criterion_shape as C
    p = path or os.path.join(ROOT, C.CHAMPIONS)
    try:
        gaps = C.champion_gaps(p)
    except (OSError, ValueError):
        return set()
    return {s2 for s2, g in gaps.items() if g.get("coinflip")}


def mother_pick(profiles: dict, width: int = MOTHER_WIDTH, ccap: int = MOTHER_CCAP,
                share: float = MOTHER_DOM, drop: set = None,
                backfill: bool = True) -> list:
    """КОРЗИНА, КОТОРУЮ СОВЕТУЮТ МАТЕРИ. Правило целиком из того, что переносится.

    1. Ранг - КЭШ ЗА ГОД, а не доход на капитал. Это не вкусовщина: кэш за год идёт
       по половинам с rho +0.938, а доход на капитал - с +0.229, то есть выбирать
       "эффективные по капиталу" ноги нельзя, хотя и числитель, и знаменатель по
       отдельности переносятся прочно.
    2. Валютный потолок 2 - вдвое строже, чем у правила дохода. Матери нужна корзина,
       а не одна ставка, разложенная на восемь тикеров.
    3. Потолок доминирования - ни одна нога не требует больше трети капитала.
    4. Ширина 8 - корзина, которую можно окинуть взглядом.
    """
    # rank:ok - ранжирование по кэшу за год, чья переносимость ИЗМЕРЕНА на половинах
    # окна в обе стороны (rho +0.938, цена переноса 0.17 и 0.18 против разброса);
    # конституция разрешает ранг НОГИ по доходу за длинное окно, а ворота пройдены.
    src = profiles
    if drop and backfill:
        # ВОРОТА ДО ОТБОРА: правило не видит отсеянных вовсе и добирает следующих
        src = {k: v for k, v in profiles.items() if k not in drop}
    order = [s for s, _v in sorted(src.items(),
                                   key=lambda kv: (-kv[1]["cash_per_year"], kv[0]))]
    chosen = pick(order, width=width, cap=ccap)
    caps = {s: profiles[s]["deposit"] for s in profiles}
    out = dominance_trim(chosen, caps, share=share)
    if drop and not backfill:
        # ВОРОТА ПОСЛЕ ОТБОРА: отсеянная нога уходит БЕЗ замены, остальные не
        # двигаются. Это другое правило, а не вариант того же, и меряется отдельно.
        out = [x for x in out if x not in drop]
    return out


def start_shift(legs: dict, subset: list, deposit: float, step_days: int = 60,
                min_years: float = 2.0) -> dict:
    """А ЕСЛИ НАЧАТЬ НЕ В ТОТ ДЕНЬ. Тот же депозит, разные дни рождения корзины.

    Для копилки это не украшение: депозит назначается ОДИН раз и по всему окну, а
    живут с ним начиная с какого-то одного дня. Если часть дней рождения убивает
    корзину или оставляет её без выплат - это и есть настоящий риск, а не средняя
    доходность по окну.

    Депозит НЕ пересчитывается под каждый старт нарочно: пересчёт отвечал бы на
    вопрос "сколько надо было бы знать заранее", а нас интересует "хватит ли того,
    что мы советуем"."""
    from t268_mutual_aid import withdrawal_machine
    t0, t1 = window_of(legs)
    sub = {s: legs[s] for s in subset if s in legs}
    out, cur = [], t0
    step = int(step_days * 86400)
    while (t1 - cur) / (365.25 * 86400) >= min_years:
        part = slice_legs(sub, cur, None)
        if not part:
            break
        track = []
        wm = withdrawal_machine(part, deposit, cushion=0.0, every_days=EVERY_DAYS,
                                track=track)
        dd, _fr, _pi, _ti = drawdown([p[1] for p in track])
        out.append({"start": cur, "yield_pct": wm["yield_pct"],
                    "cash_per_year": wm["cash_per_year"], "alive": bool(wm["alive"]),
                    "worst_level": wm["worst_level"], "dry_share": wm["dry_share"],
                    "dd_money": dd, "years": wm["years"]})
        cur += step
    ys = [r["yield_pct"] for r in out]
    return {"starts": out, "n": len(out),
            "dead": sum(1 for r in out if not r["alive"]),
            "p10": quantile(ys, 0.1), "median": quantile(ys, 0.5),
            "p90": quantile(ys, 0.9),
            "worst_dd": max([r["dd_money"] for r in out] or [0.0]),
            "worst_dry": max([r["dry_share"] for r in out] or [0.0]),
            "min_level": min([r["worst_level"] for r in out] or [0.0])}


def _track_of(legs: dict, subset: list) -> list:
    """Почасовой путь корзины на её же совместном капитале. Только для самопроверки."""
    from t268_mutual_aid import joint_capital, withdrawal_machine
    sub = {x: legs[x] for x in subset if x in legs}
    track = []
    withdrawal_machine(sub, joint_capital(sub), cushion=0.0, every_days=EVERY_DAYS,
                       track=track)
    return track


def ladder(legs: dict, subset: list, mults=(1.0, 1.5, 2.0, 3.0)) -> list:
    """ТА ЖЕ КОРЗИНА, РАЗНЫЙ КАПИТАЛ. Чем платят за то, чтобы счёт не терял себя.

    Плавающая кривая от капитала не зависит (пока нет стоп-аута), а доход в деньгах
    почти не зависит - значит просадка В ДЕНЬГАХ почти постоянна, её ДОЛЯ падает как
    1/m, и доходность падает так же. Величина, которая НЕ улучшается ни на копейку -
    p*: в её знаменателе стоит пол, а не капитал (T-234). Это и есть честная цена
    спокойствия: она покупает расстояние до нуля, но не экономику."""
    from t268_mutual_aid import joint_capital, withdrawal_machine
    sub = {s2: legs[s2] for s2 in subset if s2 in legs}
    base = joint_capital(sub)
    out = []
    for m in mults:
        cap = base * float(m)
        track = []
        wm = withdrawal_machine(sub, cap, cushion=0.0, every_days=EVERY_DAYS,
                                track=track)
        eqp = [p[1] for p in track]
        dd, _f2, _p2, _t2 = drawdown(eqp)
        trough = min(eqp) if eqp else cap
        out.append({"mult": m, "deposit": cap, "cash_per_year": wm["cash_per_year"],
                    "yield_pct": wm["yield_pct"], "dd_money": dd,
                    "eq_trough": trough,
                    "below_deposit_pct": 100.0 * max(0.0, cap - trough) / cap,
                    "dry_share": wm["dry_share"], "longest_dry": wm["longest_dry"],
                    "worst_level": wm["worst_level"], "alive": bool(wm["alive"]),
                    "recovery": recovery(wm["cash"], dd),
                    # ЗНАМЕНАТЕЛЬ - БАЗОВЫЙ ПОЛ, А НЕ УВЕЛИЧЕННЫЙ КАПИТАЛ. Иначе
                    # лестница показывала бы, что запас улучшает p*, а T-234 мерил
                    # обратное: капитал в дроби сокращается, и резерв над полом
                    # частоту окупаемого провала не двигает вовсе.
                    "p_star_month": (wm["cash_per_year"] / 12.0) / (base / 1.25)})
    return out


def render_ladder(rows: list) -> list:
    L = ["ТА ЖЕ КОРЗИНА ПРИ РАЗНОМ КАПИТАЛЕ (плавающая кривая от капитала не зависит,",
         "поэтому просадка в ДЕНЬГАХ почти постоянна, а её доля и доходность падают",
         "как 1/m; p* не двигается вообще - в его знаменателе пол, а не капитал):",
         "  %6s %10s %10s %8s %11s %9s %8s %8s"
         % ("капитал", "депозит", "кэш/год", "%/год", "ниже внесён.", "p* 1 раз в",
            "пусто %", "уровень")]
    for r in rows:
        L.append("  %5.1fx %10.0f %10.0f %8.1f %10.1f%% %7.1f мес %8.0f %8.0f%s"
                 % (r["mult"], r["deposit"], r["cash_per_year"], r["yield_pct"],
                    r["below_deposit_pct"],
                    (1.0 / r["p_star_month"]) if r["p_star_month"] else 0.0,
                    r["dry_share"], r["worst_level"],
                    "" if r["alive"] else "  МЁРТВ"))
    return L


def binding_hour(legs: dict, subset, events=()) -> dict:
    """ЧАС, КОТОРЫЙ ЗАДАЁТ ДЕПОЗИТ, И КТО В НЁМ ВИНОВАТ.

    joint_capital берёт худший час СУММЫ плавающих кривых и пик суммы маржи. Пока
    это одно число, читатель достраивает историю сам - обычно "депозит задан
    кризисом". Проверять это надо, а не достраивать: у корзины матери связывающим
    оказался НЕ кризис 05.08.2024, а 28.09.2023, и кризис дотянул лишь до 74%.

    Разложение по ногам в этот час отвечает на следующий вопрос сразу: чей риск
    оплачивает депозит. Это не то же самое, что "кто больше зарабатывает".

    events - пары (имя, дата ГГГГ-ММ-ДД) или (имя, с, по): для каждого считается
    худший час ВНУТРИ события и его доля от связывающего."""
    import datetime as dt
    sub = {x: legs[x] for x in (subset if subset is not None else legs) if x in legs}
    idx = {x: {e: (fl, mg) for e, fl, mg in v["hours"]} for x, v in sub.items()}
    all_e = sorted({e for v in idx.values() for e in v})
    rows = []
    for e in all_e:
        fl = sum(idx[x][e][0] for x in idx if e in idx[x])
        mg = sum(idx[x][e][1] for x in idx if e in idx[x])
        rows.append((e, fl, mg))
    if not rows:
        return {}
    worst = min(rows, key=lambda r: r[1])
    peak = max(rows, key=lambda r: r[2])
    by_leg = {}
    for x in sorted(sub):
        v = idx[x].get(worst[0])
        by_leg[x] = {"floating": (v[0] if v else 0.0), "margin": (v[1] if v else 0.0),
                     "share_pct": (100.0 * (v[0] if v else 0.0) / worst[1])
                                  if worst[1] else 0.0}
    out = {"at": dt.datetime.utcfromtimestamp(worst[0]).strftime("%Y-%m-%d %H:%M"),
           "floating": worst[1],
           "margin_peak": peak[2],
           "margin_peak_at": dt.datetime.utcfromtimestamp(peak[0]).strftime("%Y-%m-%d"),
           "deposit": (abs(worst[1]) + peak[2] / 2.0) * 1.25,
           "by_leg": by_leg, "events": {}}
    for ev in events:
        name, lo = ev[0], ev[1]
        hi = ev[2] if len(ev) > 2 else lo
        inside = [r for r in rows
                  if lo <= dt.datetime.utcfromtimestamp(r[0]).strftime("%Y-%m-%d") <= hi]
        if not inside:
            continue
        w = min(inside, key=lambda r: r[1])
        out["events"][name] = {
            "at": dt.datetime.utcfromtimestamp(w[0]).strftime("%Y-%m-%d %H:%M"),
            "floating": w[1],
            "share_of_binding_pct": (100.0 * w[1] / worst[1]) if worst[1] else 0.0}
    return out


def render_binding(b: dict) -> list:
    if not b:
        return []
    L = ["ЧАС, КОТОРЫЙ ЗАДАЁТ ДЕПОЗИТ (его берёт формула пола, а не среднее):",
         "  связывающий час %s, сумма плавающих %.0f" % (b["at"], b["floating"]),
         "  пик суммарной маржи %.0f (%s)" % (b["margin_peak"], b["margin_peak_at"]),
         "  депозит = (|%.0f| + %.0f/2) x 1.25 = %.0f"
         % (b["floating"], b["margin_peak"], b["deposit"]),
         "  ЧЕЙ РИСК ОПЛАЧИВАЕТ ДЕПОЗИТ - разложение того самого часа:"]
    for sym in sorted(b["by_leg"], key=lambda x: b["by_leg"][x]["floating"]):
        v = b["by_leg"][sym]
        L.append("    %-8s плавающее %9.0f  маржа %7.0f  доля %5.1f%%"
                 % (sym, v["floating"], v["margin"], v["share_pct"]))
    if b["events"]:
        L.append("  ИЗВЕСТНЫЕ СОБЫТИЯ РЯДОМ - дотянули ли они до связывающего часа:")
        for name, v in sorted(b["events"].items()):
            L.append("    %-22s %s  %.0f  это %.0f%% от связывающего"
                     % (name, v["at"], v["floating"], v["share_of_binding_pct"]))
    return L


def precheck(legs: dict) -> list:
    """Переносится ли порядок ног между половинами окна. ОБЕ стороны, как велит правило."""
    import rank_signal
    t0, t1 = window_of(legs)
    mid = t0 + (t1 - t0) // 2
    a_rows = dict((s, y) for s, y, _c, _k in standalone_table(slice_legs(legs, t0, mid)))
    b_rows = dict((s, y) for s, y, _c, _k in standalone_table(slice_legs(legs, mid, t1)))
    common = sorted(set(a_rows) & set(b_rows))
    a = [a_rows[s] for s in common]
    b = [b_rows[s] for s in common]
    out = [rank_signal.signal(a, b, "ноги: первая половина -> вторая"),
           rank_signal.signal(b, a, "ноги: вторая половина -> первая")]
    for r in out:
        r["symbols"] = common
    return out


def halves(legs: dict, width: int = WIDTH, cap: int = CURRENCY_CAP,
           draws: int = CONTROL_DRAWS, seed: int = SEED, picker=None) -> list:
    """ПРАВИЛО ВЫБИРАЕТ НА ОДНОЙ ПОЛОВИНЕ, А СУДИТСЯ НА ДРУГОЙ, и так в обе стороны.

    Зачем это отдельно от главной таблицы: там ранг считается на ВСЁМ окне, и корзина
    судится на том же окне - её число внутривыборочно по построению. Копилку же
    выбирают сегодня под завтрашние деньги, поэтому честный вопрос один: помогает ли
    правило на половине, которой оно не видело.

    Сравнение идёт с двумя соперниками на ТОЙ ЖЕ половине: со всеми ногами (отбора нет,
    строить нечего) и со случайными подмножествами той же ширины. Конституция требует
    ещё и назвать, в какой половине лежит кризис: капитал калибруется худшим событием,
    и половина без кризиса просит втрое меньше денег, чем с ним."""
    t0, t1 = window_of(legs)
    mid = t0 + (t1 - t0) // 2
    A, B = slice_legs(legs, t0, mid), slice_legs(legs, mid, t1)
    out = []
    for sel, jud, tag in ((A, B, "первая -> вторая"), (B, A, "вторая -> первая")):
        if picker is None:
            order = order_of(standalone_table(sel))
            chosen = pick(order, width=width, cap=cap)
        else:
            prof = leg_profiles(sel)
            order = [x for x, _ in sorted(prof.items(),
                                          key=lambda kv: (-kv[1]["cash_per_year"],
                                                          kv[0]))]
            chosen = picker(prof)
        # THE DEPOSIT IS SIZED ON THE SELECTION HALF (T-505, rv-shared-5 H3). Sizing
        # it with joint_capital of the judged half let the capital see the worst
        # hour it was about to be judged on: an out-of-sample death was impossible
        # by construction and yield_pct was in-sample in its denominator. Arm, base
        # and the random controls all get the capital known before the judged half,
        # as t286.holdout does.
        arm = evaluate(jud, chosen, "правило, %s" % tag,
                       capital=_capital_on(sel, chosen))
        base = evaluate(jud, None, "все ноги, %s" % tag,
                        capital=_capital_on(sel, None))
        ctl = control(jud, len(chosen), draws=draws, seed=seed, size_on=sel)
        ys = [c["yield_pct"] for c in ctl if not c.get("empty")]
        beat = sum(1 for y in ys if arm["yield_pct"] > y)
        out.append({"tag": tag, "chosen": chosen, "order": order,
                    "arm": arm, "base": base, "control": ctl,
                    "beat": beat, "of": len(ys),
                    "ctl_p10": quantile(ys, 0.1), "ctl_median": quantile(ys, 0.5),
                    "ctl_p90": quantile(ys, 0.9),
                    "ctl_dead": sum(1 for c in ctl
                                    if not c.get("empty") and not c.get("alive"))})
    return out


def _capital_on(legs: dict, subset=None):
    """joint_capital of the subset on THESE legs (the selection half), or None.

    None (no legs of the subset on this half, or a zero capital) leaves
    evaluate() to size the deposit itself, which is the old in-sample figure;
    the caller sees it as capital_mult == 1.0."""
    from t268_mutual_aid import joint_capital
    sub = {s: legs[s] for s in (subset if subset is not None else legs) if s in legs}
    if not sub:
        return None
    cap = joint_capital(sub)
    return cap if cap and cap > 0 else None


def control(legs: dict, size: int, draws: int = CONTROL_DRAWS, seed: int = SEED,
            size_on=None) -> list:
    """Случайные подмножества той же ширины. Часть опыта, а не приложение к нему.

    size_on: legs of the SELECTION half; when given, each draw's deposit is sized
    there, exactly like the arm it is compared with (T-505)."""
    rnd = random.Random(seed)
    syms = sorted(legs)
    seen, out = set(), []
    for i in range(draws):
        for _ in range(50):
            pickset = tuple(sorted(rnd.sample(syms, min(size, len(syms)))))
            if pickset not in seen:
                break
        if pickset in seen:
            continue
        seen.add(pickset)
        cap = _capital_on(size_on, list(pickset)) if size_on is not None else None
        out.append(evaluate(legs, list(pickset), "случайная %d" % (i + 1), capital=cap))
    return out


def quantile(values, p):
    """Квантиль по ближайшему рангу. Пустой ряд ответа не имеет."""
    xs = sorted(float(x) for x in values if x is not None)
    if not xs:
        return None
    k = int(round((len(xs) - 1) * p))
    return xs[max(0, min(len(xs) - 1, k))]


# ------------------------------------------------------------------- печать

def _f(x, fmt="%.1f"):
    return "-" if x is None else fmt % x


def render_halves(hv: list) -> list:
    """Суд на чужой половине. Строки, а не таблица: сравниваются три соперника."""
    L = ["СУД НА ЧУЖОЙ ПОЛОВИНЕ (правило выбирает на одной, судится на другой):"]
    for h in hv:
        a, b = h["arm"], h["base"]
        L.append("  %s  выбрано %d: %s" % (h["tag"], len(h["chosen"]),
                                           ", ".join(h["chosen"])))
        for who, r in (("правило ", a), ("все ноги", b)):
            L.append("    %s   %%/год %6.1f  депозит %8.0f  просадка %5.1f%% деп"
                     "  Шарп вып %s  уровень %.0f%s"
                     % (who, r["yield_pct"], r["deposit"], r["dd_pct_deposit"],
                        _f(r["sharpe_pay"], "%.2f"), r["worst_level"],
                        "" if r["alive"] else "  МЁРТВ"))
        L.append("    случайные  %%/год p10 %s  медиана %s  p90 %s"
                 "   правило обыграло %d из %d, погибших %d"
                 % (_f(h["ctl_p10"]), _f(h["ctl_median"]), _f(h["ctl_p90"]),
                    h["beat"], h["of"], h["ctl_dead"]))
    return L


def render(arms: list, ctl: list, checks: list, header: str, note: str = "",
           hv: list = None) -> str:
    """Таблица рук. Колонка корзин обязательна: равный доход втрое большим числом
    сделок равным не является."""
    L = []
    L.append(header)
    L.append("")
    L.append("РАНГ ПЕРЕД ОТБОРОМ (обе стороны раскола, как велит правило):")
    for c in checks:
        L.append("  %-36s кандидатов %2d  rho %+0.3f  drift/spread %s -> %s"
                 % (c.get("name", "-"), c.get("n", 0), c.get("rho", 0.0),
                    _f(c.get("ratio"), "%.2f"), c.get("verdict", "-")))
    L.append("")
    cols = ("рука", "ног", "депозит", "кэш/год", "%/год", "ниже внес.", "% пика",
            "ФВ", "Шарп вып", "Шарп сост", "пусто %", "уровень", "корзин")
    w = (26, 4, 10, 10, 7, 10, 7, 6, 9, 10, 8, 8, 8)
    L.append("  ".join(c.ljust(n) for c, n in zip(cols, w)))
    L.append("  ".join("-" * n for n in w))
    for a in arms:
        if a.get("empty"):
            continue
        cells = (a["name"], "%d" % a["legs"], "%.0f" % a["deposit"],
                 "%.0f" % a["cash_per_year"], "%.1f" % a["yield_pct"],
                 "%.0f" % a["below_deposit_money"], "%.1f" % a["dd_pct_peak"],
                 _f(a["recovery"], "%.2f"), _f(a["sharpe_pay"], "%.2f"),
                 _f(a["sharpe_wealth"], "%.2f"), "%.0f" % a["dry_share"],
                 ("%.0f" % a["worst_level"]) + ("" if a["alive"] else " МЁРТВ"),
                 "%d" % a["cycles"])
        L.append("  ".join(str(c).ljust(n) for c, n in zip(cells, w)))
    if ctl:
        ys = [c["yield_pct"] for c in ctl if not c.get("empty")]
        sp = [c["sharpe_pay"] for c in ctl if not c.get("empty")]
        sw = [c["sharpe_wealth"] for c in ctl if not c.get("empty")]
        dd = [c["dd_pct_deposit"] for c in ctl if not c.get("empty")]
        dead = sum(1 for c in ctl if not c.get("empty") and not c.get("alive"))
        L.append("")
        L.append("СЛУЧАЙНЫЙ КОНТРОЛЬ, %d подмножеств той же ширины:" % len(ctl))
        L.append("  %%/год        p10 %s  медиана %s  p90 %s"
                 % (_f(quantile(ys, 0.1)), _f(quantile(ys, 0.5)), _f(quantile(ys, 0.9))))
        L.append("  просадка %%   p10 %s  медиана %s  p90 %s"
                 % (_f(quantile(dd, 0.1)), _f(quantile(dd, 0.5)), _f(quantile(dd, 0.9))))
        L.append("  Шарп выплат  p10 %s  медиана %s  p90 %s"
                 % (_f(quantile(sp, 0.1), "%.2f"), _f(quantile(sp, 0.5), "%.2f"),
                    _f(quantile(sp, 0.9), "%.2f")))
        L.append("  Шарп сост.   p10 %s  медиана %s  p90 %s"
                 % (_f(quantile(sw, 0.1), "%.2f"), _f(quantile(sw, 0.5), "%.2f"),
                    _f(quantile(sw, 0.9), "%.2f")))
        L.append("  погибших подмножеств: %d из %d" % (dead, len(ctl)))
    if hv:
        L.append("")
        L.extend(render_halves(hv))
    if note:
        L.append("")
        L.append(note)
    return "\n".join(L)


# ---------------------------------------------------------------- самопроверка

def _synth():
    """Синтетические ноги: ровные часы, редкие закрытия. Для проверки арифметики."""
    legs = {}
    base = 1600000000
    for i, s in enumerate(("EURUSD", "EURCAD", "GBPUSD", "AUDNZD", "USDJPY")):
        hours, cyc = [], []
        for h in range(24 * 200):
            e = base + h * 3600
            fl = -50.0 - 20.0 * ((h + i * 7) % 11)
            hours.append((e, fl, 400.0 + 10.0 * i))
            if h % (24 * 10) == 0 and h:
                cyc.append((e, 60.0 + 5.0 * i))
        legs[s] = {"hours": hours, "cycles": cyc,
                   "plank": {"capital_so50": 1000.0 + i, "floor_curve": -100.0 - i}}
    return legs


def self_test() -> int:
    # 1. валюты режутся структурно
    assert currencies("EURUSD") == ("EUR", "USD")
    assert currencies("audnzd") == ("AUD", "NZD")
    # 2. правило чтит валютный потолок
    order = ["EURUSD", "EURCAD", "EURCHF", "EURGBP", "EURJPY", "AUDNZD"]
    got = pick(order, width=10, cap=3)
    assert got == ["EURUSD", "EURCAD", "EURCHF", "AUDNZD"], got
    # 3. правило чтит ширину и сохраняет порядок ранга
    got2 = pick(order, width=2, cap=9)
    assert got2 == ["EURUSD", "EURCAD"], got2
    # 4. просадка: растущий ряд даёт ноль, падение даёт величину и место
    assert drawdown([1.0, 2.0, 3.0])[0] == 0.0
    dd, frac, pi, ti = drawdown([100.0, 120.0, 90.0, 130.0])
    assert abs(dd - 30.0) < 1e-9 and pi == 1 and ti == 2, (dd, pi, ti)
    assert abs(frac - 0.25) < 1e-9, frac
    assert drawdown([])[0] == 0.0
    # 5. Шарп: нулевой разброс и короткий ряд ответа не имеют
    assert sharpe([0.01] * 5) is None
    assert sharpe([0.01]) is None
    s2 = sharpe([0.0, 0.02])
    assert s2 is not None and abs(s2 - (0.01 / 0.01414213562) * math.sqrt(12)) < 1e-6, s2
    # 6. доходности пропускают нулевой уровень, а не делят на него
    assert returns_of([0.0, 5.0, 10.0]) == [1.0]
    # 7. фактор восстановления при нулевой просадке - None, не бесконечность
    assert recovery(100.0, 0.0) is None and abs(recovery(100.0, 50.0) - 2.0) < 1e-9
    # 8. квантиль по ближайшему рангу
    assert quantile([1, 2, 3, 4, 5], 0.5) == 3 and quantile([], 0.5) is None
    # 9. нарезка окна режет и часы, и корзины, и не теряет планку
    legs = _synth()
    t0, t1 = window_of(legs)
    half = slice_legs(legs, t0, t0 + (t1 - t0) // 2)
    assert set(half) == set(legs)
    assert all(h[0] < t0 + (t1 - t0) // 2 for v in half.values() for h in v["hours"])
    assert all(len(v["hours"]) < len(legs[s]["hours"]) for s, v in half.items())
    assert half["EURUSD"]["plank"]["capital_so50"] == 1000.0
    # 10. полная выкладка связна: депозит положителен, корзины сосчитаны, ФВ согласован
    ev = evaluate(legs, name="синтетика")
    assert ev["legs"] == 5 and ev["deposit"] > 0, ev
    assert ev["cycles"] == sum(len(v["cycles"]) for v in legs.values()), ev["cycles"]
    assert ev["dd_money"] >= 0.0 and 0.0 <= ev["dry_share"] <= 100.0, ev
    if ev["recovery"] is not None:
        assert abs(ev["recovery"] - ev["cash"] / ev["dd_money"]) < 1e-6, ev
    # 11. подмножество не богаче целого по числу ног и считается тем же кодом
    sub = evaluate(legs, ["EURUSD", "GBPUSD"], "пара")
    assert sub["legs"] == 2 and sub["deposit"] > 0, sub
    assert sub["symbols"] == ["EURUSD", "GBPUSD"], sub
    # 12. состояние не падает от вывода: просадка состояния не больше просадки счёта
    #     плюс сам вынутый кэш - грубая, но ловящая путаницу двух рядов связь
    assert ev["wealth_dd_money"] <= ev["dd_money"] + ev["cash"] + 1e-6, ev
    # 13. ряд выплат: сумма месяцев равна всему вынутому кэшу, пустые месяцы в ряду
    tr = []
    from t268_mutual_aid import joint_capital, withdrawal_machine
    cap5 = joint_capital(legs)
    wm5 = withdrawal_machine(legs, cap5, every_days=EVERY_DAYS, track=tr)
    ps = payout_series(tr)
    assert abs(sum(ps) - wm5["cash"]) < 1e-6, (sum(ps), wm5["cash"])
    assert len(ps) >= wm5["paid"], (len(ps), wm5["paid"])
    assert all(p >= -1e-9 for p in ps), [p for p in ps if p < 0][:3]
    # 14. контроль не повторяет подмножеств и воспроизводится зерном
    c1 = control(legs, 2, draws=4, seed=1)
    c2 = control(legs, 2, draws=4, seed=1)
    assert [x["symbols"] for x in c1] == [x["symbols"] for x in c2]
    assert len({tuple(x["symbols"]) for x in c1}) == len(c1)
    # 15. суд на половинах: обе стороны, выбор строится НЕ на судящей половине
    hv = halves(legs, width=3, cap=9, draws=2, seed=7)
    assert len(hv) == 2 and {h["tag"] for h in hv} == {"первая -> вторая",
                                                       "вторая -> первая"}, hv
    for h in hv:
        assert 0 < len(h["chosen"]) <= 3, h["chosen"]
        assert h["arm"]["legs"] == len(h["chosen"]), h
        assert h["base"]["legs"] >= h["arm"]["legs"], h
        assert h["of"] == len([c for c in h["control"] if not c.get("empty")]), h
    # 16. потолок доминирования: самая дорогая нога выбрасывается, и не ниже предела
    caps = {"A": 100.0, "B": 10.0, "C": 10.0, "D": 10.0}
    assert dominance_trim(["A", "B", "C", "D"], caps, share=0.35) == ["B", "C", "D"]
    assert dominance_trim(["A", "B"], caps, share=0.35, floor_legs=2) == ["A", "B"]
    even = {"A": 10.0, "B": 10.0, "C": 10.0}
    assert dominance_trim(["A", "B", "C"], even, share=0.35) == ["A", "B", "C"]
    # 17. ворота монетки: с добором меняют состав, без добора только укорачивают
    p0 = leg_profiles(legs)
    full = mother_pick(p0, width=3, ccap=9, share=1.0)
    drop = {full[1]} if len(full) > 1 else set()
    no_fill = mother_pick(p0, width=3, ccap=9, share=1.0, drop=drop, backfill=False)
    assert no_fill == [x for x in full if x not in drop], (full, no_fill)
    assert len(no_fill) == len(full) - 1, (full, no_fill)
    with_fill = mother_pick(p0, width=3, ccap=9, share=1.0, drop=drop, backfill=True)
    assert len(with_fill) == len(full), (full, with_fill)
    assert drop.isdisjoint(with_fill), (drop, with_fill)
    assert mother_pick(p0, width=3, ccap=9, share=1.0, drop=set()) == full
    # 18. правило матери: ранг по кэшу, валютный потолок 2, ширина соблюдена
    prof = leg_profiles(legs)
    mom = mother_pick(prof, width=4, ccap=2, share=1.0)
    assert 0 < len(mom) <= 4, mom
    seen = {}
    for sym in mom:
        for cc in currencies(sym):
            seen[cc] = seen.get(cc, 0) + 1
    assert max(seen.values()) <= 2, (mom, seen)
    top = max(prof, key=lambda x: prof[x]["cash_per_year"])
    assert mom[0] == top, (mom, top)
    # 18. сдвиг старта: депозит НЕ меняется, стартов больше одного, итоги связны
    dep = evaluate(legs, mom)["deposit"]
    sh = start_shift(legs, mom, dep, step_days=30, min_years=0.2)
    assert sh["n"] >= 2, sh
    assert all(r["years"] > 0 for r in sh["starts"]), sh
    assert sh["starts"][0]["years"] >= sh["starts"][-1]["years"], sh
    assert 0 <= sh["dead"] <= sh["n"], sh
    # 19. просадка от внесённого и p*: определения не подменяются
    ev2 = evaluate(legs, mom)
    assert ev2["below_deposit_money"] <= ev2["dd_money"] + 1e-6, ev2
    assert abs(ev2["below_deposit_money"]
               - max(0.0, ev2["deposit"] - ev2["eq_trough"])) < 1e-6, ev2
    assert abs(ev2["p_star_month"]
               - (ev2["cash_per_year"] / 12.0) / (ev2["deposit"] / 1.25)) < 1e-9, ev2
    # 19b. КОПИЛКА (T-457): отчёт знает своё правило, баланс не выше внесённого,
    #      и просадка от пика не меньше просадки от внесённого - путь начат с депозита
    assert ev2["mode"] == "tp", ev2
    assert ev2["balance_min"] <= ev2["deposit"] + 1e-9, ev2
    assert ev2["dd_money"] + 1e-6 >= ev2["below_deposit_money"], ev2
    assert ev2["trough_at"] is not None and ev2["cash_at_trough"] >= 0.0, ev2
    # 20. лестница капитала: доходность падает, p* НЕ двигается, просадка в деньгах
    #     держится - ровно то, что утверждает T-234 про запас над полом
    lad = ladder(legs, mom, mults=(1.0, 2.0))
    assert abs(lad[1]["deposit"] / lad[0]["deposit"] - 2.0) < 1e-9, lad
    assert lad[1]["yield_pct"] < lad[0]["yield_pct"], lad
    assert lad[1]["below_deposit_pct"] < lad[0]["below_deposit_pct"], lad
    assert abs(lad[1]["p_star_month"] / lad[0]["p_star_month"] - 1.0) < 0.15, lad
    txt2 = chr(10).join(render_ladder(lad))
    assert "p* 1 раз в" in txt2, txt2
    # 21. худший месяц берётся с почасового эквити и связан с Шарпом состояния
    assert ev2["months_total"] == len(returns_of(monthly_wealth(
        _track_of(legs, mom)))), ev2
    assert ev2["worst_month_pct"] <= ev2["best_month_pct"], ev2
    # у худшего месяца обязана быть ДАТА, и она внутри окна корзины
    assert ev2["worst_month_at"] is not None, ev2
    _t0, _t1 = window_of(legs)
    import datetime as _d
    assert (_d.datetime.utcfromtimestamp(_t0).strftime("%Y-%m-%d")
            <= ev2["worst_month_at"]
            <= _d.datetime.utcfromtimestamp(_t1).strftime("%Y-%m-%d")), ev2
    # отметки и уровни идут парой: столько же вёдер, те же значения
    _tr = _track_of(legs, mom)
    assert [v for _e, v in monthly_marks(_tr)] == monthly_wealth(_tr)
    assert 0 <= ev2["months_negative"] <= ev2["months_total"], ev2
    # 22. связывающий час: депозит из него воспроизводится, доли складываются в 100
    b = binding_hour(legs, mom, events=(("контроль", "2020-09-13", "2020-09-20"),))
    assert b and b["floating"] < 0, b
    assert abs(b["deposit"] - evaluate(legs, mom)["deposit"]) < 1e-6, b
    assert abs(sum(v["share_pct"] for v in b["by_leg"].values()) - 100.0) < 1e-6, b
    assert set(b["by_leg"]) == set(mom), b
    # событие, которого нет в окне, просто не печатается, а не роняет прибор
    b2 = binding_hour(legs, mom, events=(("нет такого", "1999-01-01"),))
    assert b2["events"] == {}, b2
    btxt = chr(10).join(render_binding(b))
    assert "ЧЕЙ РИСК ОПЛАЧИВАЕТ ДЕПОЗИТ" in btxt and "связывающий час" in btxt
    assert render_binding({}) == []
    # 23. подмена капитала: депозит меняется, p* НЕ меняется, просадка в долях падает
    hi = evaluate(legs, mom, capital=ev2["deposit"] * 2.0)
    assert abs(hi["deposit"] / ev2["deposit"] - 2.0) < 1e-9, hi
    assert abs(hi["p_star_month"] - ev2["p_star_month"]) < 1e-9, (hi, ev2)
    assert abs(hi["capital_mult"] - 2.0) < 1e-9, hi
    assert hi["below_deposit_pct"] < ev2["below_deposit_pct"], (hi, ev2)
    # 24. таблица несёт колонку корзин и обе стороны раскола
    txt = render([ev, sub], c1, [{"name": "a", "n": 5, "rho": 0.5, "ratio": 0.3,
                                  "verdict": "ранг пригоден"}], "шапка")
    assert "корзин" in txt and "СЛУЧАЙНЫЙ КОНТРОЛЬ" in txt and "шапка" in txt
    print("самопроверка t450_best_basket: OK")
    return 0


# ---------------------------------------------------------------------- главный


def _plank_source(profile: str) -> str:
    """The stamp's source: THIS profile's plank and cards (T-476 added robofast - the stamp
    used to name the robo plank whatever the profile)."""
    from t268_mutual_aid import PROFILES
    plank = PROFILES.get(profile, PROFILES["robo"])[0].replace(os.sep, "/")
    return "%s + run_catalog/T215_%s_*" % (plank, profile.upper())

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profile", default="robo")
    ap.add_argument("--width", type=int, default=WIDTH)
    ap.add_argument("--cap", type=int, default=CURRENCY_CAP)
    ap.add_argument("--draws", type=int, default=CONTROL_DRAWS)
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports",
                                                  "T450_best_basket.txt"))
    ap.add_argument("--gate", choices=("нет", "без-добора", "с-добором"),
                    default="нет",
                    help="ворота монетки: отсеять ноги, чей чемпион выбран вровень")
    ap.add_argument("--recommend", type=float, default=0.0,
                    help="пять величин корзины матери на капитале x MULT")
    ap.add_argument("--equal-capital", type=float, default=0.0,
                    help="три варианта ворот монетки на одном капитале (T-457)")
    ap.add_argument("--mother", action="store_true",
                    help="корзина по правилу матери: только переносимые признаки")
    ap.add_argument("--linear", action="store_true",
                    help="T-456: та же U-кривая семейства доход - lambda x пол, но на НОГАХ")
    ap.add_argument("--transfer", action="store_true",
                    help="только таблица переноса признаков между половинами")
    ap.add_argument("--compare-legs", default="",
                    help="с --mother: прежняя корзина (через запятую) как рука на ТОМ ЖЕ окне (T-451)")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()

    from t268_mutual_aid import load_legs, PROFILES
    import glob as _glob
    from python_bridge.catalog import cardfile

    legs = load_legs(profile=a.profile)
    print("ног в планке: %d - %s" % (len(legs), ", ".join(sorted(legs))), flush=True)
    if a.linear:
        return _linear_legs_main(a, legs)
    if a.transfer:
        print(chr(10).join(render_transfer(transfer(legs))))
        return 0
    if a.equal_capital:
        arms = equal_capital(legs, a.equal_capital)
        txt = chr(10).join(render_equal_capital(arms, a.equal_capital))
        print(txt)
        out = a.out.replace("T450_best_basket", "T450_equal_capital")
        io.open(out, "w", encoding="utf-8", newline=chr(10)).write(txt + chr(10))
        io.open(out[:-4] + ".json", "w", encoding="utf-8", newline=chr(10)).write(
            json.dumps({"capital": a.equal_capital, "arms": arms}, ensure_ascii=False,
                       indent=1, default=str))
        print("записано: %s" % out)
        return 0
    if a.recommend:
        return _recommend_main(a, legs)
    if a.mother:
        return _mother_main(a, legs)
    t0, t1 = window_of(legs)
    import datetime as dt
    win = "%s..%s" % (dt.datetime.utcfromtimestamp(t0).strftime("%Y-%m-%d"),
                      dt.datetime.utcfromtimestamp(t1).strftime("%Y-%m-%d"))

    _plank, mask = PROFILES.get(a.profile, PROFILES["robo"])
    cards = []
    for p in sorted(sum((_glob.glob(os.path.join(ROOT, mask + x))
                         for x in ("", ".gz")), [])):
        try:
            d = cardfile.read_json(p)
        except (OSError, ValueError):
            continue
        if d.get("symbol") in legs:
            cards.append(d)

    print("[1/5] ранг ног меряется на половинах окна", flush=True)
    checks = precheck(legs)
    for c in checks:
        print("  %s: rho %+0.3f -> %s" % (c["name"], c.get("rho", 0.0),
                                          c["verdict"]), flush=True)

    print("[2/5] одиночная доходность каждой ноги", flush=True)
    rows = standalone_table(legs)
    order = order_of(rows)
    chosen = pick(order, width=a.width, cap=a.cap)
    print("  правило выбрало %d: %s" % (len(chosen), ", ".join(chosen)), flush=True)

    print("[3/5] руки", flush=True)
    arms = [evaluate(legs, chosen, "правило (ранг+валюты)"),
            evaluate(legs, None, "все ноги, без отбора")]
    for cap_alt in (2, 4):
        if cap_alt == a.cap:
            continue
        alt = pick(order, width=a.width, cap=cap_alt)
        arms.append(evaluate(legs, alt, "устойчивость: потолок %d" % cap_alt))
    arms.append(evaluate(legs, order[:a.width], "ранг без валютного потолка"))

    print("[4/5] случайный контроль, %d подмножеств" % a.draws, flush=True)
    ctl = control(legs, len(chosen), draws=a.draws)

    print("[5/5] суд на чужой половине, обе стороны", flush=True)
    hv = halves(legs, width=a.width, cap=a.cap, draws=a.draws)

    head = "\n".join([
        "ЛУЧШАЯ КОРЗИНА ПРОЕКТА ДЛЯ РЕЖИМА КОПИЛКИ (T-450)",
        stamp(profile=a.profile, window=win,
              units={"деньги": "USD", "вывод": rule_label(),
                     "стоп-аут": "50%"},
              source=_plank_source(a.profile)),
        costbook.header_line(cards=cards),
        "ПРАВИЛО ПРЕ-РЕГИСТРИРОВАНО: ранг по одиночной доходности, валютный потолок %d,"
        " ширина не больше %d. Подмножества НЕ перебирались." % (a.cap, a.width),
    ])
    note = "\n".join([
        "ЧИТАТЬ ТАК. Просадка - по эквити СЧЁТА против бегущего пика: в режиме вывода",
        "баланс держится у депозита, поэтому это почти чистая плавающая просадка, то",
        "есть ровно то, что владелец видит на счёте. Просадка полного состояния (счёт",
        "плюс вынутое) меньше и в колонку не вынесена намеренно - путать их нельзя.",
        "Шарп выплат меряет РОВНОСТЬ ручья, а не риск: выплата не бывает отрицательной,",
        "и пустой месяц роняет его честно. Шарп состояния - классический, с",
        "отрицательными месяцами. Доля пустых месяцев стоит рядом всегда.",
    ])
    txt = render(arms, ctl, checks, head, note, hv=hv)
    io.open(a.out, "w", encoding="utf-8", newline="\n").write(txt + "\n")
    js = a.out[:-4] + ".json" if a.out.endswith(".txt") else a.out + ".json"
    io.open(js, "w", encoding="utf-8", newline="\n").write(json.dumps({
        "profile": a.profile, "window": win, "rule": {"cap": a.cap, "width": a.width},
        "precheck": checks, "standalone": rows, "order": order, "chosen": chosen,
        "arms": arms, "control": ctl, "halves": hv}, ensure_ascii=False, indent=1))
    print(txt)
    print("\nзаписано: %s" % a.out)
    return 0


def _linear_legs_main(a, legs) -> int:
    """T-456: семейство доход - lambda x пол на НОГАХ, теми же функциями, что на
    конфигах. Прибор не дублируется намеренно: две копии одной арифметики - это
    две копии её будущих ошибок."""
    import datetime as dt
    import t452_criterion_shape as C
    t0, t1 = window_of(legs)
    mid = t0 + (t1 - t0) // 2
    win = "%s..%s" % (dt.datetime.utcfromtimestamp(t0).strftime("%Y-%m-%d"),
                      dt.datetime.utcfromtimestamp(t1).strftime("%Y-%m-%d"))
    print("[1/2] выкладка по ногам на первой половине", flush=True)
    A = leg_profiles(slice_legs(legs, t0, mid))
    print("[2/2] на второй половине", flush=True)
    B = leg_profiles(slice_legs(legs, mid, t1))
    common = sorted(set(A) & set(B))
    # СТРОКИ ТОГО ЖЕ ВИДА, что у конфигов: доход половины и её требуемый капитал.
    rows = [{"card": s2,
             "income_a": A[s2]["cash_per_year"], "income_b": B[s2]["cash_per_year"],
             "floor_a": A[s2]["deposit"], "floor_b": B[s2]["deposit"],
             "ratio_a": C.ratio(A[s2]["cash_per_year"], A[s2]["deposit"]),
             "ratio_b": C.ratio(B[s2]["cash_per_year"], B[s2]["deposit"])}
            for s2 in common]
    lam = C.meaning_lambda(rows)
    cur = C.linear_transfer(rows, "ноги")
    frac = C.transfer(rows, "ноги")
    head = chr(10).join([
        "ТА ЖЕ U-КРИВАЯ, НО НА НОГАХ (T-456)",
        stamp(profile=a.profile, window=win, units={"деньги": "USD"},
              source=_plank_source(a.profile)),
        costbook.header_line(counts={"ПЛАТНАЯ": len(legs)}),
        "ЛЯМБДА СО СМЫСЛОМ ПОСЧИТАНА ИЗ ВСЕЛЕННОЙ НОГ, а не взята от конфигов.",
        "",
    ])
    txt = head + C.render_linear({"ноги": cur}, {"ноги": frac}, {"ноги": lam})
    out = a.out.replace("T450_best_basket", "T456_linear_legs")
    for _ in range(10):
        try:
            io.open(out, "w", encoding="utf-8", newline=chr(10)).write(txt + chr(10))
            break
        except OSError:
            import time as _t
            _t.sleep(3)
    io.open(out[:-4] + ".json", "w", encoding="utf-8", newline=chr(10)).write(
        json.dumps({"window": win, "symbols": common, "meaning_lambda": lam,
                    "linear": cur, "quantities": frac, "rows": rows},
                   ensure_ascii=False, indent=1))
    print(txt)
    print(chr(10) + "записано: " + out)
    return 0


def equal_capital(legs: dict, capital: float) -> list:
    """ТРИ ВАРИАНТА ВОРОТ МОНЕТКИ ПРИ ОДНОМ И ТОМ ЖЕ КАПИТАЛЕ.

    Сравнение, которое 24.09 утром ушло оператору числами из разовой прикидки
    ("при равном капитале 18 223: 140.7% при 57.8% против 118.0% при 38.3%"), теперь
    прибор: без ворот, ворота с добором, ворота без добора - все на капитале capital,
    чтобы сравнивались корзины, а не суммы денег (T-457)."""
    prof = leg_profiles(legs)
    drop = coinflip_legs()
    arms = []
    for name, dr, fill in (("правило как есть", set(), True),
                           ("ворота с добором", drop, True),
                           ("ворота без добора", drop, False)):
        mom = mother_pick(prof, drop=dr, backfill=fill)
        arms.append(evaluate(legs, mom, name, capital=capital))
    return arms


def render_equal_capital(arms: list, capital: float) -> list:
    L = ["ВОРОТА МОНЕТКИ ПРИ РАВНОМ КАПИТАЛЕ %.0f (T-450, пересчёт T-457)" % capital,
         "правило денег: %s" % rule_label(), "",
         "%-20s %-40s %8s %9s %9s %6s %7s" % ("вариант", "состав", "%/год",
                                             "ниже вн.", "% деп", "ФВ", "уровень")]
    for r in arms:
        L.append("%-20s %-40s %8.1f %9.0f %9.1f %6.2f %7.0f" % (
            r["name"], ", ".join(r["symbols"]), r["yield_pct"], r["below_deposit_money"],
            r["below_deposit_pct"], r["recovery"] or 0.0, r["worst_level"]))
    return L


def _recommend_main(a, legs) -> int:
    """ПЯТЬ ВЕЛИЧИН НА РЕКОМЕНДУЕМОМ КАПИТАЛЕ. Состав тот же, денег больше.

    Отдельным ходом, потому что решение "сколько денег" отделено от решения "какие
    ноги": состав выбирает правило и судит чужая половина, а множитель капитала
    покупает расстояние до нуля и ничего больше - p* его не чувствует."""
    import datetime as dt
    t0, t1 = window_of(legs)
    win = "%s..%s" % (dt.datetime.utcfromtimestamp(t0).strftime("%Y-%m-%d"),
                      dt.datetime.utcfromtimestamp(t1).strftime("%Y-%m-%d"))
    prof = leg_profiles(legs)
    drop = coinflip_legs() if a.gate != "нет" else set()
    mom = mother_pick(prof, drop=drop, backfill=(a.gate == "с-добором"))
    if drop:
        print("  ворота монетки отсеяли: %s" % ", ".join(sorted(drop & set(prof))),
              flush=True)
    base = evaluate(legs, mom, "капитал по формуле пола")
    arms = [base, evaluate(legs, mom, "капитал x%.1f" % a.recommend,
                           capital=base["deposit"] * a.recommend)]
    sh = [start_shift(legs, mom, r["deposit"]) for r in arms]
    L = ["ПЯТЬ ВЕЛИЧИН КОРЗИНЫ МАТЕРИ НА ДВУХ УРОВНЯХ КАПИТАЛА (T-450)",
         stamp(profile=a.profile, window=win,
               units={"деньги": "USD", "вывод": rule_label(),
                      "стоп-аут": "50%"},
               source=_plank_source(a.profile)),
         costbook.header_line(counts={"ПЛАТНАЯ": len(legs)}),
         "СОСТАВ (%d): %s" % (len(mom), ", ".join(mom)),
         ("ВОРОТА МОНЕТКИ: %s. Отсеяны ноги, чей чемпион стоит вровень со вторым"
          " местом, - выбор там сделан метрикой без переносимого сигнала"
          " (T-452). Признак структурный и от результата корзины не зависит."
          % a.gate) if drop else "ВОРОТА МОНЕТКИ: не применялись.",
         ("  отсеяны: %s" % ", ".join(sorted(drop & set(prof)))) if drop else "",
         ""]
    for r, h in zip(arms, sh):
        L.append("%s" % r["name"].upper())
        L.append("  1. ДЕПОЗИТ                      %10.0f" % r["deposit"])
        L.append("  2. ОЖИДАЕМЫЙ ДОХОД              %10.0f в год = %.1f%%/год"
                 % (r["cash_per_year"], r["yield_pct"]))
        L.append("     медиана выплаты %.0f, минимум %.0f, пустых месяцев %.0f%%,"
                 " засуха до %d месяцев"
                 % (r["pay_median"], r["pay_min"], r["dry_share"], r["longest_dry"]))
        L.append("  3. МАКСИМАЛЬНАЯ ПРОСАДКА        %10.0f ниже внесённого = %.1f%%"
                 % (r["below_deposit_money"], r["below_deposit_pct"]))
        L.append("     она же от бегущего пика %.0f (%.1f%%), состояния %.0f (%.1f%%)"
                 % (r["dd_money"], r["dd_pct_peak"], r["wealth_dd_money"],
                    r["wealth_dd_pct"]))
        # ДНО С ДАТОЙ И ВЫНУТЫМ К ТОМУ ЧАСУ, и сколько из минуса ЗАФИКСИРОВАНО:
        # без этой строки "просадка ниже внесённого" читается как потерянные деньги
        # (вопрос оператора 24.09)
        if r.get("trough_at") is not None:
            import datetime as _dt
            _f16 = lambda e: _dt.datetime.utcfromtimestamp(e).strftime("%Y-%m-%d %H:%M")
            L.append("     дно %s: к этому часу уже выведено %.0f; из минуса зафиксировано"
                     " %.0f, остальное - бумажный минус открытых позиций"
                     % (_f16(r["trough_at"]), r["cash_at_trough"] or 0.0,
                        max(0.0, r["deposit"] - (r.get("balance_at_trough") or r["deposit"]))))
            L.append("     худший зафиксированный минус за окно (баланс ниже внесённого):"
                     " %.0f, %s; убыточных циклов %d на сумму %.0f"
                     % (max(0.0, r["deposit"] - r["balance_min"]),
                        _f16(r["balance_min_at"]) if r.get("balance_min_at") else "-",
                        r.get("loss_cycles") or 0, r.get("loss_sum") or 0.0))
        L.append("  4. ФАКТОР ВОССТАНОВЛЕНИЯ        %10.2f (вынутый кэш делить на"
                 " просадку от пика)" % (r["recovery"] or 0.0))
        L.append("  5. ШАРП выплат %.2f, состояния %.2f; худший месяц %.1f%%"
                 " (кончился %s), отрицательных %d из %d"
                 % (r["sharpe_pay"] or 0.0, r["sharpe_wealth"] or 0.0,
                    r["worst_month_pct"] or 0.0, r["worst_month_at"] or "-",
                    r["months_negative"], r["months_total"]))
        L.append("     худший уровень маржи %.0f%% при стоп-ауте 50%%;"
                 " p* окупает провал в пол раз в %.1f месяца"
                 % (r["worst_level"], 1.0 / r["p_star_month"]))
        L.append("     дни рождения: стартов %d, погибших %d, %%/год p10 %s"
                 " медиана %s p90 %s"
                 % (h["n"], h["dead"], _f(h["p10"]), _f(h["median"]), _f(h["p90"])))
        L.append("")
    L.extend(render_binding(binding_hour(
        legs, mom, events=(("иена, 05.08.2024", "2024-08-01", "2024-08-10"),
                           ("ковид-март 2020", "2020-03-01", "2020-03-31")))))
    txt = chr(10).join(L)
    tag = {"нет": "", "без-добора": "_gate", "с-добором": "_gate_fill"}[a.gate]
    out = a.out.replace("T450_best_basket", "T450_mother_capital" + tag)
    for _ in range(10):
        try:
            io.open(out, "w", encoding="utf-8", newline=chr(10)).write(txt + chr(10))
            break
        except OSError:
            time.sleep(3)
    io.open(out[:-4] + ".json", "w", encoding="utf-8", newline=chr(10)).write(
        json.dumps({"window": win, "chosen": mom, "arms": arms,
                    "start_shift": sh}, ensure_ascii=False, indent=1))
    print(txt)
    print("записано: " + out)
    return 0


def _mother_main(a, legs) -> int:
    """Корзина матери: собрать, посчитать пять величин, судить чужой половиной и
    сдвигом дня рождения, и напечатать границы рядом с числами."""
    import datetime as dt
    t0, t1 = window_of(legs)
    win = "%s..%s" % (dt.datetime.utcfromtimestamp(t0).strftime("%Y-%m-%d"),
                      dt.datetime.utcfromtimestamp(t1).strftime("%Y-%m-%d"))

    print("[1/6] что переносится между половинами окна", flush=True)
    tr = transfer(legs)

    print("[2/6] выкладка по каждой ноге в одиночку", flush=True)
    prof = leg_profiles(legs)

    print("[3/6] правило матери", flush=True)
    mom = mother_pick(prof)
    print("  выбрано %d: %s" % (len(mom), ", ".join(mom)), flush=True)

    print("[4/6] руки и случайный контроль", flush=True)
    arms = [evaluate(legs, mom, "КОРЗИНА МАТЕРИ"),
            evaluate(legs, None, "все ноги, без отбора")]
    # T-451: an earlier basket judged on THIS universe's window, so a changed
    # composition is compared with the old one on the same hours, not on its own
    if getattr(a, "compare_legs", ""):
        old = [x.strip().upper() for x in a.compare_legs.split(",") if x.strip()]
        missing = [x for x in old if x not in legs]
        if missing:
            raise SystemExit("--compare-legs: нет в планке %s" % ", ".join(missing))
        arms.append(evaluate(legs, old, "прежняя корзина: " + ",".join(old)))
    rows = standalone_table(legs)
    inc = pick(order_of(rows), width=len(mom), cap=MOTHER_CCAP)
    arms.append(evaluate(legs, inc, "ранг по %/год, та же ширина"))
    ctl = control(legs, len(mom), draws=a.draws)

    print("[5/6] суд на чужой половине: правило матери и соперник той же ширины",
          flush=True)
    hv = halves(legs, draws=a.draws, picker=mother_pick)
    # СОПЕРНИК СТРОИТСЯ НА ТОЙ ЖЕ ПОЛОВИНЕ И В ТОЙ ЖЕ ФОРМЕ. Судить правило матери
    # против правила дохода ДРУГОЙ ширины значило бы сравнивать два разных решения
    # сразу - сколько ног и по чему их ранжировать.
    hv_inc = halves(legs, width=len(mom), cap=MOTHER_CCAP, draws=a.draws)

    print("[6/6] сдвиг дня рождения при ТОМ ЖЕ депозите", flush=True)
    dep = arms[0]["deposit"]
    lad = ladder(legs, mom)
    sh = start_shift(legs, mom, dep)

    ys = [c["yield_pct"] for c in ctl if not c.get("empty")]
    beat = sum(1 for y in ys if arms[0]["yield_pct"] > y)

    L = ["КОРЗИНА, КОТОРУЮ Я БЫ СОВЕТОВАЛ МАТЕРИ (T-450, режим копилки)",
         stamp(profile=a.profile, window=win,
               units={"деньги": "USD", "вывод": rule_label(),
                      "стоп-аут": "50%"},
               source=_plank_source(a.profile)),
         costbook.header_line(counts={"ПЛАТНАЯ": len(legs)}),
         "ПРАВИЛО ПРЕ-РЕГИСТРИРОВАНО: ранг по КЭШУ ЗА ГОД, валютный потолок %d,"
         " потолок доминирования %.0f%%, ширина не больше %d."
         % (MOTHER_CCAP, 100.0 * MOTHER_DOM, MOTHER_WIDTH),
         ""]
    L.extend(render_transfer(tr))
    L.append("")
    L.append("СОСТАВ: %d ног - %s" % (len(mom), ", ".join(mom)))
    L.append("  %-8s %10s %10s %8s %9s %8s" % ("нога", "депозит", "кэш/год",
                                               "%/год", "пусто %", "корзин"))
    for sym in mom:
        p = prof[sym]
        L.append("  %-8s %10.0f %10.0f %8.1f %9.0f %8d"
                 % (sym, p["deposit"], p["cash_per_year"], p["yield_pct"],
                    p["dry_share"], p["cycles"]))
    own = sum(prof[x]["deposit"] for x in mom)
    L.append("  сумма одиночных депозитов %.0f против совместного %.0f:"
             " диверсификация экономит %.1f%%"
             % (own, arms[0]["deposit"], 100.0 * (1.0 - arms[0]["deposit"] / own)))
    L.append("  самая дорогая нога требует %.1f%% суммы одиночных депозитов"
             % (100.0 * max(prof[x]["deposit"] for x in mom) / own))
    # T-399 ловил случай, где ОДИНОЧНЫЙ пол одной ноги доходил до 0.64..0.98
    # СОВМЕСТНОГО пола всей корзины. Печатается прямо, а не прячется за первой долей.
    hog = max(mom, key=lambda x: prof[x]["deposit"])
    L.append("  а против СОВМЕСТНОГО депозита та же нога (%s) весит %.1f%%:"
             " диверсификация экономит столько, что любая нога в одиночку"
             " просит больше половины корзины"
             % (hog, 100.0 * prof[hog]["deposit"] / arms[0]["deposit"]))
    a0 = arms[0]
    L.append("  ХУДШИЙ МЕСЯЦ полного состояния %.1f%%, лучший %.1f%%,"
             " отрицательных месяцев %d из %d"
             % (a0["worst_month_pct"] or 0.0, a0["best_month_pct"] or 0.0,
                a0["months_negative"], a0["months_total"]))
    L.append("  p*: доход окупает провал размером В ПОЛ один раз в %.1f месяца"
             % (1.0 / a0["p_star_month"] if a0["p_star_month"] else 0.0))
    L.append("")
    dropped = sorted(set(legs) - set(mom))
    L.append("ВЫБРОШЕНЫ ПРАВИЛОМ: %s" % (", ".join(dropped) if dropped else "никто"))
    L.append("")
    L.append(render(arms, ctl, [], "ПЯТЬ ВЕЛИЧИН РЯДОМ С СОПЕРНИКАМИ", hv=hv))
    L.append("")
    L.append("КОРЗИНА МАТЕРИ ПРОТИВ СЛУЧАЙНЫХ ТОЙ ЖЕ ШИРИНЫ: обыграла %d из %d"
             % (beat, len(ys)))
    L.append("")
    L.append("ТОТ ЖЕ СУД ДЛЯ СОПЕРНИКА - РАНГ ПО ДОХОДУ НА КАПИТАЛ, та же ширина и тот")
    L.append("же валютный потолок. Разница между этими двумя блоками и есть цена")
    L.append("признака, по которому ранжируют:")
    L.extend(render_halves(hv_inc)[1:])
    L.append("")
    L.extend(render_ladder(lad))
    L.append("")
    L.append("А ЕСЛИ НАЧАТЬ НЕ В ТОТ ДЕНЬ (тот же депозит %.0f, шаг 60 дней,"
             " горизонт не меньше 2 лет):" % dep)
    L.append("  стартов %d, погибших %d, худший уровень маржи %.0f%% при стоп-ауте 50%%"
             % (sh["n"], sh["dead"], sh["min_level"]))
    L.append("  %%/год     p10 %s   медиана %s   p90 %s"
             % (_f(sh["p10"]), _f(sh["median"]), _f(sh["p90"])))
    L.append("  худшая просадка по стартам %.0f, худшая доля пустых месяцев %.0f%%"
             % (sh["worst_dd"], sh["worst_dry"]))
    txt = chr(10).join(L)
    out = a.out.replace("T450_best_basket", "T450_mother_basket")
    io.open(out, "w", encoding="utf-8", newline=chr(10)).write(txt + chr(10))
    js = out[:-4] + ".json"
    io.open(js, "w", encoding="utf-8", newline=chr(10)).write(json.dumps(
        {"profile": a.profile, "window": win, "transfer": tr,
         "rule": {"width": MOTHER_WIDTH, "ccap": MOTHER_CCAP, "dom": MOTHER_DOM},
         "chosen": mom, "profiles": prof, "arms": arms, "control": ctl,
         "halves": hv, "halves_income": hv_inc, "ladder": lad, "start_shift": sh,
         "beat": beat, "of": len(ys)},
        ensure_ascii=False, indent=1))
    print(txt)
    print(chr(10) + "записано: " + out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
