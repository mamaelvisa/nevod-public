# -*- coding: utf-8 -*-
"""T-399: ГРОСС-ИТОГ. Сводная таблица готовых корзин для трейдера/аналитика.

ЗАКАЗ ОПЕРАТОРА 21.09: "сделай сводную таблицу с предложением готовых корзин,
размером требуемого депозита, фонда спасения в кошельке, основными трейдерскими
метриками (recf и т.п.), доходностью по месяцам - так, чтобы эту таблицу можно
было положить на стол трейдеру/аналитику".

ИСТОЧНИК - И ПОЧЕМУ ИМЕННО ОН. Реестр чемпионов run_catalog/T215_CHAMPIONS/
champions.json: 17 ног, каждая - четырёхлетний паспортный прогон на ПЛАТНОЙ
ленте (спред, своп, комиссия). Это важнее всего остального в этом файле: 79%
архива посчитано БЕЗ СПРЕДА (T-356), и любая таблица, которую кладут на стол
трейдеру, обязана стоять на платных карточках. Книга проверяется по самим
карточкам через costbook и печатается в шапке; при смешении книг прибор ПАДАЕТ,
а не оговаривается.

ЧТО ЗДЕСЬ ЧЕСТНО, А ЧТО НЕТ - читать до чисел.

  1. СОСТАВ КОРЗИНЫ ОТБИРАЕТСЯ НА ОДНОЙ ПОЛОВИНЕ ОКНА, А СУДИТСЯ НА ДРУГОЙ.
     Иначе это отбор на том же окне, на котором потом печатаются проценты, и
     таблица врёт ровно на величину везения. Печатаются ОБЕ половины в обе
     стороны (правило "REPORT BOTH DIRECTIONS OF THE SPLIT"), и рядом -
     цифра по всему окну с явной пометкой "в выборке".

  2. СЛУЧАЙНЫЙ СОСТАВ ТОГО ЖЕ РАЗМЕРА - ЧАСТЬ ОПЫТА, А НЕ УКРАШЕНИЕ. Без него
     нельзя отличить "правило отбора помогло" от "корзина из чего угодно
     работает". Считается медиана по 200 случайным составам с фиксированным
     зерном.

  3. ДЕПОЗИТ - ЭТО СОВМЕСТНЫЙ ПОЛ ПО ЧАСОВЫМ КРИВЫМ, А НЕ СУММА ПОЛОВ НОГ.
     Сумма полов честна только если все ноги проваливаются в один час; они
     проваливаются не в один. Обе величины печатаются рядом, и их отношение и
     есть цена диверсификации в деньгах.

  4. ПОЛ - ЭТО НАЗНАЧЕННОЕ ОГРАНИЧЕНИЕ, А НЕ ОЦЕНКА. Доктрина проекта прямая:
     при тяжёлом хвосте частоты и квантили оценивать МОЖНО, а требование
     капитала - это максимум, и его не оценивают, а ОГРАНИЧИВАЮТ. Множитель
     1.25 - соглашение оператора от 11.08, подогнанное под ранее
     опубликованное число; ни одного замера под ним нет, и это надо знать,
     цитируя любой депозит отсюда.
     И СРАЗУ ПОПРАВКА К ХОДОВОЙ ЦИТАТЕ. alpha ~1.35 - это ЗОЛОТО (16484
     захода). У НАШИХ ног хвост эпизодов пола измерен отдельно на 13 ногах и
     он заметно легче: медиана 3.03, максимум 4.13, минимум 1.41 - и этот
     минимум ровно один, CADJPY, отстранённая оператором; без неё полоса
     2.26..4.13. То есть дисперсия у ног СУЩЕСТВУЕТ. Переносить золотой alpha
     на ноги было проверено и запрещено: под Парето(1.35) вероятность увидеть
     все 13 отношений худший/второй ниже 1.70 равна 0.00016.
     И САМА alpha ЧИТАЕТСЯ КАК ПОРЯДОК ВЕЛИЧИНЫ: ошибка Хилла на 8-30 точках
     равна 0.40..1.15, поэтому "раз в 34 года" в таблицу как срок не кладут.

ЗАПУСК:
    python -X utf8 scripts/t399_gross_summary.py --self-test
    python -X utf8 scripts/t399_gross_summary.py
    python -X utf8 scripts/t399_gross_summary.py --sizes 3,6,12 --perms 200
"""
import argparse
import datetime as dt
import io
import json
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
REG = os.path.join(ROOT, "run_catalog", "T215_CHAMPIONS", "champions.json")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T399_gross_summary.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T399_gross_summary.json")

#: НОГИ, ЗАПРЕЩЁННЫЕ ОПЕРАТОРОМ. Это не мнение прибора - это решения оператора,
#: и они жёстко зашиты, чтобы запрещённый символ не всплыл в предложении корзины
#: из-за того, что кто-то забыл про запрет.
BANNED = {
    "CADJPY": "запрещена оператором в кампаниях",
    "XAUUSD": "снята с вооружения",
    "XAGUSD": "исключена оператором",
}

RESERVE_RULE = "so50"
RESERVE_MULT = 1.25
RNG_SEED = 20260921
DEFAULT_SIZES = (3, 6, 12)
DEFAULT_PERMS = 200


# ----------------------------------------------------------------- чтение --
def _metrics(card: dict) -> tuple:
    """(метрики, кривые). У карточек ТРИ расклада, и молча перепутать их легко:

      payload.*              - метрики и кривые лежат рядом;
      payload.metrics.*      - метрики ВЛОЖЕНЫ, кривые остались в payload
                               (так устроены T215_ROBO_*/control.json);
      test_runs[0].*         - payload вообще нет (так устроены T215_PASSPORT_*).

    Возврат пары вместо одного словаря - не педантизм: во втором раскладе
    метрики и кривые живут в РАЗНЫХ узлах, и функция, которая возвращала бы
    один словарь, тихо теряла бы либо деньги, либо пол.
    """
    pl = card.get("payload")
    if isinstance(pl, dict) and pl:
        if "net_profit_liquidation" in pl:
            return pl, pl
        nested = pl.get("metrics")
        if isinstance(nested, dict) and "net_profit_liquidation" in nested:
            cur = nested if nested.get("hourly_curves") else pl
            return nested, cur
    runs = card.get("test_runs") or []
    if runs and isinstance(runs[0], dict):
        return runs[0], runs[0]
    raise ValueError("карточка без известного расклада метрик")


def _money_check(sym: str, m: dict) -> None:
    """Тождества денег. Расхождение - падение, не оговорка."""
    npl = m.get("net_profit_liquidation")
    npc = m.get("net_profit")
    fl = m.get("open_cycle_floating") or 0.0
    if npl is None or npc is None:
        raise ValueError("%s: нет net_profit_liquidation или net_profit" % sym)
    if abs((npc + fl) - npl) > max(0.5, 1e-6 * abs(npl)):
        raise ValueError("%s: net_profit %.2f + плавающая %.2f не равно "
                         "ликвидации %.2f" % (sym, npc, fl, npl))
    sp = m.get("sub_periods") or []
    if sp:
        s = sum((e.get("net_profit_liquidation") or 0.0) for e in sp)
        if abs(s - npl) > max(1.0, 1e-4 * abs(npl)):
            raise ValueError("%s: сумма подпериодов %.2f не сходится с общим "
                             "%.2f" % (sym, s, npl))


def hourly_of(m: dict) -> tuple:
    """({час: плавающая обеих сторон}, {час: маржа обеих сторон}).

    Час - эпоха в СЕКУНДАХ с шагом 3600 (проверено: 1654041600 это
    2022-06-01T00:00Z). Плавающая берётся по floating_min: пол есть минимум, и
    занижать его средним внутри часа прибор не имеет права.
    """
    hc = m.get("hourly_curves") or {}
    flo, mar = {}, {}
    for side in ("long", "short"):
        s = hc.get(side) or {}
        hours = s.get("hour_epoch") or []
        fmin = s.get("floating_min") or []
        mcl = s.get("margin_close") or []
        for i, h in enumerate(hours):
            h = int(h)
            v = fmin[i] if i < len(fmin) else None
            if v is not None:
                flo[h] = flo.get(h, 0.0) + float(v)
            g = mcl[i] if i < len(mcl) else None
            if g is not None:
                mar[h] = mar.get(h, 0.0) + float(g)
    return flo, mar


def monthly_of(m: dict) -> dict:
    """{'ГГГГ-ММ': ликвидация месяца} ПО ПОДПЕРИОДАМ КАРТОЧКИ.

    ВНИМАНИЕ, И ЭТО НЕ ПРИДИРКА. Движок относит корзину к месяцу по ВРЕМЕНИ
    ОТКРЫТИЯ (python_bridge/report.py:413), а плавающую незакрытого висяка -
    к месяцу его РОЖДЕНИЯ и по цене КОНЦА ВСЕГО ПРОГОНА. У паспортного GBPJPY
    корзина, открытая 16.05.2023 и не закрытая никогда, отдаёт весь свой минус
    маю 2023 - через 38 месяцев после его окончания.

    Поэтому этот ряд годится для СУММЫ (она сходится с общей ликвидацией до
    копейки) и НЕ годится для разговора о риске по месяцам. Для второго есть
    nav_monthly ниже. Обе версии печатаются рядом - разница между ними и есть
    самая полезная строка таблицы.
    """
    out = {}
    for e in (m.get("sub_periods") or []):
        per = e.get("period") or []
        if len(per) != 2:
            continue
        out[str(per[0])[:7]] = out.get(str(per[0])[:7], 0.0) + float(
            e.get("net_profit_liquidation") or 0.0)
    return out


def cycles_of(card: dict, m: dict):
    """СПИСОК циклов. В раскладе payload.metrics поле cycles внутри метрик -
    это ЧИСЛО, а список лежит этажом выше: обратиться не туда значит получить
    TypeError в лучшем случае и нулевой ряд в худшем."""
    c = m.get("cycles")
    if isinstance(c, list):
        return c
    c = (card.get("payload") or {}).get("cycles")
    return c if isinstance(c, list) else []


def nav_monthly(cycles: list, cur: dict, months: list, last_hour=None) -> dict:
    """{'ГГГГ-ММ': изменение NAV за месяц} - КАЛЕНДАРНАЯ ПЕРЕОЦЕНКА.

    NAV(t) = закрытая прибыль нарастающим до t + плавающая на конец часа t.
    Это ровно то, что трейдер видит в терминале на последнем числе месяца, и
    ровно то, чего НЕТ в подпериодах карточки.

    ОГОВОРКА, ИЗМЕРЕННАЯ, А НЕ ПРЕДПОЛОЖЕННАЯ: floating_close часовой кривой
    НЕ НЕСЁТ СВОПА. Расхождение с open_cycle_floating карточки на 17 ногах:
    от 0.0 до 295.5 (USDJPY, это 19% его висяка). Значит NAV занижает глубину
    ДОЛГОГО висяка, и занижает тем сильнее, чем дольше тот висит.
    """
    fc = {}
    for side in ("long", "short"):
        s = (cur.get("hourly_curves") or {}).get(side) or {}
        he = s.get("hour_epoch") or []
        vals = s.get("floating_close") or []
        for i, h in enumerate(he):
            v = vals[i] if i < len(vals) else None
            if v is not None:
                fc[int(h)] = fc.get(int(h), 0.0) + float(v)

    # конец каждого месяца: последний ЧАС кривой внутри него
    ends = {}
    for h in fc:
        key = dt.datetime.utcfromtimestamp(h).strftime("%Y-%m")
        if h > ends.get(key, -1):
            ends[key] = h
    if last_hour is not None:
        ends = {k: min(v, last_hour) for k, v in ends.items()
                if month_epoch(k) <= last_hour}

    # закрытая прибыль нарастающим по времени ЗАКРЫТИЯ
    done = sorted(((str(c.get("close_time")), float(c.get("profit") or 0.0))
                   for c in cycles if c.get("closed") and c.get("close_time")),
                  key=lambda t: t[0])
    out, prev, k, run = {}, 0.0, 0, 0.0
    for key in months:
        h = ends.get(key)
        if h is None:
            continue
        stamp = dt.datetime.utcfromtimestamp(h).isoformat()
        while k < len(done) and done[k][0] <= stamp:
            run += done[k][1]
            k += 1
        nav = run + fc.get(h, 0.0)
        out[key] = nav - prev
        prev = nav
    return out


def _window_of(card: dict, m: dict) -> tuple:
    per = m.get("period") or card.get("window") or []
    if len(per) == 2:
        return (str(per[0])[:10], str(per[1])[:10])
    pl = card.get("payload") or {}
    if pl.get("date_from") and pl.get("date_to"):
        return (str(pl["date_from"])[:10], str(pl["date_to"])[:10])
    return ()


def _candidates(rec: dict) -> list:
    """Где искать ДЕНЕЖНУЮ карточку чемпиона, в порядке доверия.

    НАЙДЕНО 21.09 И ЭТО НЕ МЕЛОЧЬ. Поле catalog в реестре называет КАМПАНИЮ,
    в которой конфиг был ОТОБРАН, а не прогон, из которого взяты деньги. У
    пятнадцати ног это одно и то же (T215_PASSPORT_*), а у EURCAD и NZDCAD
    catalog указывает на V9_*_CONS - пятимесячный отбор на ленте БЕЗ СПРЕДА,
    тогда как score в реестре посчитан по четырёхлетнему ПЛАТНОМУ прогону
    T215_ROBO_*. Читать деньги из каталога отбора значит взять пять месяцев
    вместо четырёх лет и бесплатную ленту вместо платной.
    """
    return [(rec["catalog"], "*%s*" % rec["run_id"]),
            ("T215_ROBO_%s__p%s" % (rec["symbol"], rec["run_id"]), "control*"),
            ("T215_PASSPORT_%s" % rec["symbol"], "*%s*" % rec["run_id"])]


def load_legs(verbose: bool = True) -> tuple:
    """(ноги, карточки, шапка). Падает при смешении книг или окон."""
    import costbook
    from python_bridge.catalog import cardfile

    reg = json.load(io.open(REG, encoding="utf-8"))
    legs, cards, books, windows, deposits, notes = [], [], set(), set(), set(), []
    for rec in reg:
        sym, chosen = rec["symbol"], None
        for cat_name, pat in _candidates(rec):
            cat = os.path.join(ROOT, "run_catalog", cat_name)
            path = cardfile.find_card(cat, pat)
            if not path:
                continue
            card = cardfile.read_json(path)
            try:
                m, cur = _metrics(card)
            except ValueError:
                continue
            book = costbook.book_of(card)["state"]
            win = _window_of(card, m)
            if book != "ПЛАТНАЯ" or not win:
                notes.append("%s: %s отвергнут (книга %s, окно %s)"
                             % (sym, cat_name, book, win or "-"))
                continue
            chosen = (cat_name, card, m, cur, book, win)
            break
        if chosen is None:
            if verbose:
                print("[t399] %s: платой четырёхлетней карточки НЕТ - нога вне "
                      "таблицы" % sym, flush=True)
            continue
        cat_name, card, m, cur, book, win = chosen
        _money_check(sym, m)
        flo, mar = hourly_of(cur)
        if not flo:
            if verbose:
                print("[t399] %s: нет часовых кривых - нога вне таблицы" % sym,
                      flush=True)
            continue
        books.add(book)
        windows.add(win)
        if m.get("deposit"):
            deposits.add(float(m["deposit"]))
        legs.append({
            "symbol": sym, "catalog": cat_name, "reg_catalog": rec["catalog"],
            "run_id": rec["run_id"], "score": rec.get("score"), "m": m,
            "cur": cur, "cycles": cycles_of(card, m),
            "flo": flo, "mar": mar, "monthly": monthly_of(m), "book": book,
            "banned": BANNED.get(sym, ""),
            "moved": cat_name != rec["catalog"],
            "last_hour": max(flo),
        })
        cards.append(card)
    if len(books) != 1:
        raise SystemExit("[t399] КНИГИ СМЕШАНЫ: %s. Считать по такому корпусу "
                         "нельзя - деньги из разных миров." % sorted(books))
    # ОКНО. Начало обязано совпадать до дня: разное начало сдвигает и деньги,
    # и пол. Конец допускается разным на неделю - лента одного символа может
    # обрываться на пару дней раньше, и последний месяц окна всё равно неполный.
    # Допуск НЕ молчаливый: расхождение печатается в шапке отчёта.
    starts = {w[0] for w in windows}
    if len(starts) != 1:
        raise SystemExit("[t399] НАЧАЛА ОКОН РАЗНЫЕ: %s" % sorted(starts))
    ends = sorted({w[1] for w in windows})
    if len(ends) > 1:
        d0 = dt.date.fromisoformat(ends[0])
        d1 = dt.date.fromisoformat(ends[-1])
        if (d1 - d0).days > 7:
            raise SystemExit("[t399] КОНЦЫ ОКОН РАСХОДЯТСЯ НА %d ДНЕЙ: %s"
                             % ((d1 - d0).days, ends))
        notes.append("концы окон расходятся на %d дн: %s"
                     % ((d1 - d0).days, ", ".join(ends)))
    if len(deposits) > 1:
        raise SystemExit("[t399] ДЕПОЗИТЫ ПРОГОНА РАЗНЫЕ: %s" % sorted(deposits))
    dep = sorted(deposits)[0] if deposits else float("nan")
    win = (sorted(starts)[0], ends[-1])
    return legs, cards, (sorted(books)[0], win, dep, notes)


# -------------------------------------------------------------------- пол --
def floor_of(flo: dict, mar: dict, lo=None, hi=None):
    """Пол капитала по часовой кривой в окне [lo, hi) эпох-секунд."""
    from capital_floor import floor_estimate
    hours = sorted(h for h in flo
                   if (lo is None or h >= lo) and (hi is None or h < hi))
    if not hours:
        return None
    curve = [flo.get(h, 0.0) for h in hours]
    marg = [mar.get(h, 0.0) for h in hours]
    return floor_estimate(curve, margin=marg, reserve_rule=RESERVE_RULE,
                          reserve_mult=RESERVE_MULT, n_obs=len(hours),
                          obs_kind="часам одного прогона")


def joint_curves(legs: list, names: list) -> tuple:
    """Сложенные по ногам часовые кривые: ({час: плавающая}, {час: маржа})."""
    sel = [l for l in legs if l["symbol"] in set(names)]
    flo, mar = {}, {}
    for l in sel:
        for h, v in l["flo"].items():
            flo[h] = flo.get(h, 0.0) + v
        for h, v in l["mar"].items():
            mar[h] = mar.get(h, 0.0) + v
    return flo, mar


def income_in(l: dict, lo=None, hi=None) -> float:
    """Доход ноги в окне по КАЛЕНДАРНЫМ месяцам (подпериоды сходятся с общим)."""
    tot = 0.0
    for key, v in l["monthly"].items():
        t = month_epoch(key)
        if (lo is None or t >= lo) and (hi is None or t < hi):
            tot += v
    return tot


def month_epoch(key: str) -> int:
    y, mo = int(key[:4]), int(key[5:7])
    return int(dt.datetime(y, mo, 1, tzinfo=dt.timezone.utc).timestamp())


def month_after(key: str) -> str:
    """'YYYY-MM' of the calendar month that follows key."""
    y, mo = int(key[:4]), int(key[5:7])
    return "%04d-%02d" % (y + mo // 12, mo % 12 + 1)


def window_bounds(all_months: list) -> tuple:
    """(lo_all, hi_all, t_mid) in epoch seconds for a sorted month list.

    hi_all is the first second of the month AFTER the last one: every
    consumer keeps hours and months `< hi`, and the old `month_epoch(last) + 1`
    cut the whole last month out of the half-B floor while income_in still
    credited that month's money (T-505, rv-shared-1 H10). Shared with
    t400_leg_weights so both instruments cut the window in one place.
    """
    lo_all = month_epoch(all_months[0])
    hi_all = month_epoch(month_after(all_months[-1]))
    t_mid = month_epoch(all_months[len(all_months) // 2])
    return lo_all, hi_all, t_mid


def selection_verdict(sig: list, n_cells: int) -> str:
    """'none' | 'one_side' | 'both' for significant cells keyed 'N:side'.

    'both' needs significance on BOTH sides of the split explicitly: three
    significant cells of six, all on one side, used to fall through to "the
    rule WORKS" (T-505, rv-shared-1 H9). n_cells is kept for the caller's
    wording; the verdict itself depends only on the sides.
    """
    if not sig:
        return "none"
    sides = {k.split(":", 1)[1] for k in sig}
    return "both" if len(sides) >= 2 else "one_side"


def trades_in(l: dict, lo=None, hi=None) -> int:
    n = 0
    for e in (l["m"].get("sub_periods") or []):
        per = e.get("period") or []
        if len(per) != 2:
            continue
        t = month_epoch(str(per[0])[:7])
        if (lo is None or t >= lo) and (hi is None or t < hi):
            n += int(e.get("trades") or 0)
    return n


# --------------------------------------------------------- фонд спасения --
def worst_episode_cost(flo: dict, mar: dict, pad_hours: int = 24 * 14) -> dict:
    """Во сколько обошёлся ОДИН худший эпизод окна.

    ИЗМЕРЯЕМАЯ ВЕЛИЧИНА, А НЕ ПРАВИЛО ИЗ ГОЛОВЫ: считаем пол по всему окну,
    затем вырезаем окрестность худшего часа (плюс-минус pad_hours) и считаем
    пол заново. Разница и есть вклад единственного события. Она отвечает на
    вопрос, который трейдер задаёт первым: "а если такое повторится ещё раз".

    ЧЕГО ЭТО НЕ ПОКРЫВАЕТ: событие БОЛЬШЕ виденного. Хвост экскурсий с alpha
    ~1.35 не даёт конечной дисперсии, и никакая выборка его сверху не закрывает.
    """
    full = floor_of(flo, mar)
    if full is None:
        return {}
    worst_h = min(flo, key=lambda h: flo[h])
    keep = {h: v for h, v in flo.items() if abs(h - worst_h) > pad_hours * 3600}
    keepm = {h: v for h, v in mar.items() if h in keep}
    if not keep:
        return {}
    wo = floor_of(keep, keepm)
    return {
        "floor_full": full.floor,
        "floor_without_worst": wo.floor if wo else float("nan"),
        "rescue": full.floor - (wo.floor if wo else 0.0),
        "worst_hour": dt.datetime.utcfromtimestamp(worst_h).strftime("%Y-%m-%d %H:%M"),
        "worst_floating": flo[worst_h],
        "hours_cut": len(flo) - len(keep),
    }


# ---------------------------------------------------------------- корзины --
def basket_stats(legs: list, names: list, lo=None, hi=None) -> dict:
    flo, mar = joint_curves(legs, names)
    fe = floor_of(flo, mar, lo, hi)
    if fe is None:
        return {}
    solo = 0.0
    for l in legs:
        if l["symbol"] not in set(names):
            continue
        f1 = floor_of(l["flo"], l["mar"], lo, hi)
        solo += f1.floor if f1 else 0.0
    inc = sum(income_in(l, lo, hi) for l in legs if l["symbol"] in set(names))
    tr = sum(trades_in(l, lo, hi) for l in legs if l["symbol"] in set(names))
    return {"legs": list(names), "n": len(names), "income": inc,
            "floor": fe.floor, "floor_solo_sum": solo,
            "diversification": (fe.floor / solo) if solo else float("nan"),
            "worst_floating": fe.fmin, "margin_peak": fe.margin_peak,
            "dp": inc / fe.floor if fe.floor else float("nan"), "trades": tr}


def solo_hogs(legs: list, names: list, joint: float, lo=None, hi=None,
              share: float = 0.6) -> list:
    """Ноги, чей ОДИНОЧНЫЙ пол больше доли share от совместного.

    ИЗМЕРЕННЫЙ ПРЕДОХРАНИТЕЛЬ, А НЕ ОСТОРОЖНОСТЬ. В T-331 три мёртвых состава
    из четырёх легли в один и тот же час 2024-08-05, и убийцей была ОДНА нога:
    GBPCHF с одиночным полом 17395 при депозите 15841. Снятие ног, чей
    одиночный пол больше 0.6 депозита, убрало смерти целиком - 0 из 4 вместо
    1 из 4, - а доля 0.5 дала 25169 вместо 566 при уровне маржи 654% вместо
    17%. Опасна не нога, а нога БЕЗ КОМПАНИИ: она одна задаёт весь пол, и
    остальные её не страхуют.
    """
    out = []
    for l in legs:
        if l["symbol"] not in set(names):
            continue
        f = floor_of(l["flo"], l["mar"], lo, hi)
        if f is None or joint <= 0:
            continue
        r = f.floor / joint
        if r > share:
            out.append((l["symbol"], f.floor, r))
    return sorted(out, key=lambda t: -t[2])


def months_between(lo, hi, all_months: list) -> list:
    return [k for k in all_months
            if (lo is None or month_epoch(k) >= lo)
            and (hi is None or month_epoch(k) < hi)]


def basket_monthly(legs: list, names: list, months: list) -> list:
    sel = [l for l in legs if l["symbol"] in set(names)]
    return [sum(l["monthly"].get(k, 0.0) for l in sel) for k in months]


def pick_by_rule(legs: list, n: int, lo, hi) -> list:
    """Отбор ног по доход/пол на ОТБОРОЧНОЙ половине.

    Ранжирование ноги по её доходу на длинном окне - ровно тот случай, который
    конституция разрешает и который измерен (rho +0.95/+0.89/+0.83 по трём
    книгам). Ранжирование геометрии внутри кампании - запрещённый случай, и его
    здесь нет: геометрия у каждой ноги уже зафиксирована паспортом.
    """
    rows = []
    for l in legs:
        if l["banned"]:
            continue
        fe = floor_of(l["flo"], l["mar"], lo, hi)
        if fe is None or fe.floor <= 0:
            continue
        rows.append((income_in(l, lo, hi) / fe.floor, l["symbol"]))
    rows.sort(key=lambda t: -t[0])
    return [s for _, s in rows[:n]]


def random_control(legs: list, n: int, lo, hi, perms: int, seed: int,
                   rule_dp=None) -> dict:
    """Случайные составы того же размера. Контроль, а не украшение.

    Возвращает не только медиану, но и ДОЛЮ случайных составов, которые бьют
    состав правила. Это и есть p-значение отбора: "правило лучше медианы" -
    утверждение ни о чём, когда разброс случайных составов шире разницы.
    """
    pool = [l["symbol"] for l in legs if not l["banned"]]
    if len(pool) < n:
        return {}
    rng = random.Random(seed)
    dps, floors, incs = [], [], []
    for _ in range(perms):
        names = rng.sample(pool, n)
        st = basket_stats(legs, names, lo, hi)
        if not st:
            continue
        dps.append(st["dp"])
        floors.append(st["floor"])
        incs.append(st["income"])
    if not dps:
        return {}
    out = {"dp_med": _med(dps), "dp_p10": _q(dps, 0.10), "dp_p90": _q(dps, 0.90),
           "floor_med": _med(floors), "income_med": _med(incs), "perms": len(dps)}
    if rule_dp is not None and rule_dp == rule_dp:
        beat = sum(1 for v in dps if v >= rule_dp)
        out["beat_rule"] = beat
        out["p_rule"] = (beat + 1.0) / (len(dps) + 1.0)
    return out


def _med(xs):
    xs = sorted(x for x in xs if x == x)
    if not xs:
        return float("nan")
    k = len(xs) // 2
    return xs[k] if len(xs) % 2 else 0.5 * (xs[k - 1] + xs[k])


def _q(xs, p):
    xs = sorted(x for x in xs if x == x)
    if not xs:
        return float("nan")
    return xs[min(len(xs) - 1, int(len(xs) * p))]


# ----------------------------------------------------------------- печать --
def render(legs: list, cards: list, head: tuple, sizes: tuple,
           perms: int) -> tuple:
    """table:ok - это НЕ парная вердиктная таблица рычага, а портфельная сводка:
    контроля-руки у неё нет по построению, сравнивается состав со случайным
    составом того же размера, и столбец сделок в ней есть."""
    import costbook

    book, window, deposit, notes = head
    all_months = sorted({k for l in legs for k in l["monthly"]})
    lo_all, hi_all, t_mid = window_bounds(all_months)
    years = len(all_months) / 12.0

    L, A = [], None
    A = L.append
    A("ГРОСС-ИТОГ: ГОТОВЫЕ КОРЗИНЫ, ДЕПОЗИТ, ФОНД СПАСЕНИЯ, МЕТРИКИ, МЕСЯЦЫ")
    A("=" * 100)
    A("Задача T-399, собрано 21.09.2026 по заказу оператора.")
    A("")
    # ПОПРАВКИ ПОВЕРХ, А НЕ ВМЕСТО. Тело отчёта ниже НЕ переписано: три
    # измерения, сделанные ПОСЛЕ его выдачи оператору, уточняют его, и
    # честный способ это показать - поставить их перед телом, а не
    # подправить числа внутри так, будто они всегда были такими.
    A("!" * 100)
    A("ПОПРАВКИ, СДЕЛАННЫЕ ПОСЛЕ ВЫДАЧИ ЭТОГО ОТЧЁТА. Тело ниже не переписано.")
    A("!" * 100)
    A("")
    A("1. ДИВЕРСИФИКАЦИЯ В РАЗДЕЛЕ 2 ПОСЧИТАНА ПО ЭТОМУ ОКНУ, А ПЛАНИРОВАТЬ")
    A("   НАДО ПО КРИЗИСНОМУ (T-402, 165 окон по 12 мес). Экономия капитала")
    A("   расслаивается НАЦЕЛО по одному часу 05.08.2024: окна, его")
    A("   содержащие, дают экономию 24-33% и потолок ЧЕТЫРЕ ноги; окна без")
    A("   него - 52-65% и потолок шестнадцать. Распределения не")
    A("   пересекаются. Цифры 16-62% в разделе 2 - смесь двух режимов; для")
    A("   капитального планирования берите первый.")
    A("")
    A("2. ОТБИРАТЬ НОГИ ПО ИХ РОЛИ В ПОРТФЕЛЕ НЕЛЬЗЯ (T-401). Предельная цена")
    A("   ноги (пол корзины минус пол без неё) крайне неравномерна - шесть ног")
    A("   несут 92-100% своего одиночного пола, десять несут 2-11%, - но её")
    A("   ПОРЯДОК между половинами окна есть шум: rho -0.012 при drift/spread")
    A("   1.70, ворота предпроверки закрыты. Для сравнения, ОДИНОЧНЫЙ доход/пол")
    A("   на тех же ногах даёт rho +0.826 и ворота открыты. Ногу отбирают по")
    A("   её собственному доходу, диверсификацию берут какой дадут.")
    A("")
    A("3. ПРАВИЛО ПОЛА so50 ЗАЩИЩАЕТ НЕ ТО, ЧТО ОБЕЩАЕТ (T-403). Его описание")
    A("   говорит, что в худший час эквити садится ровно на линию стоп-аута")
    A("   50%. Измерено: при капитале, равном полу, худший уровень маржи 385%,")
    A("   393% и 443% на корзинах из 3, 6 и 12 ног. При плече 1:500 маржа")
    A("   составляет 7-10% от плавающей просадки, и пол на деле есть просто")
    A("   1.25 x |худшая плавающая|. Число в разделе 3 верное, обоснование")
    A("   у него другое: он бережёт эквити от нуля, а не от брокера.")
    A("")
    A("4. ПОКАЗАННЫЙ ДОХОД ДЕЙСТВИТЕЛЬНО СНИМАЕТСЯ (T-403, проверено, не")
    A("   предположено): машина вывода по правилу свободной маржи даёт")
    A("   отношение кэша к ликвидационному доходу 1.01-1.02. НО пустых")
    A("   месяцев 12% у тройки, 22% у шестёрки, 34% у двенадцати ног, и")
    A("   самая длинная засуха 2-3 месяца. Сумма растёт с числом ног,")
    A("   регулярность падает.")
    A("")
    A("!" * 100)
    A("")
    A(costbook.header_line(cards))
    A("Окно: %s .. %s (%d календарных месяцев, %.2f года). Депозит прогона %s."
      % (window[0], window[1], len(all_months), years,
         ("%.0f" % deposit) if deposit == deposit else "не указан"))
    A("Ног в реестре чемпионов: %d, из них допущено к корзинам %d."
      % (len(legs), sum(1 for l in legs if not l["banned"])))
    for l in legs:
        if l["banned"]:
            A("   НЕ ДОПУЩЕНА: %s - %s." % (l["symbol"], l["banned"]))
    moved = [l for l in legs if l.get("moved")]
    if moved:
        A("")
        A("   ДЕФЕКТ РЕЕСТРА, НАЙДЕН ЭТИМ ПРИБОРОМ И ОБОЙДЁН: у %d ног поле"
          % len(moved))
        A("   catalog называет КАМПАНИЮ ОТБОРА, а не прогон, из которого взяты")
        A("   деньги. Читать деньги оттуда буквально значит взять пять месяцев")
        A("   вместо четырёх лет и бесплатную ленту вместо платной:")
        for l in moved:
            A("      %-7s реестр говорит %-16s деньги взяты из %s"
              % (l["symbol"], l["reg_catalog"], l["catalog"]))
    A("")
    A("КАК ЧИТАТЬ ПОЛ. Пол = (|худшая плавающая| + 0.5 x пик маржи) x 1.25,")
    A("правило so50: в худший час эквити садится ровно на линию стоп-аута 50%.")
    A("Это НИЖНЯЯ оценка по одной реализованной траектории, не гарантия.")
    A("")

    # ------------------------------------------------------- 1. ноги ------
    A("1. НОГИ ПООТДЕЛЬНОСТИ (весь период, книга платная)")
    A("-" * 100)
    A("   %-8s %9s %9s %7s %8s %7s %6s %7s %7s %6s %5s"
      % ("нога", "доход", "пол", "дох/пол", "%год", "сделок", "PF", "winr",
         "recf", "мес+", "худш"))
    rows = []
    for l in sorted(legs, key=lambda x: x["symbol"]):
        fe = floor_of(l["flo"], l["mar"])
        m = l["m"]
        inc = float(m.get("net_profit_liquidation") or 0.0)
        mvals = [l["monthly"][k] for k in all_months if k in l["monthly"]]
        pos = sum(1 for v in mvals if v > 0)
        worst = min(mvals) if mvals else float("nan")
        pf = m.get("profit_factor")
        rows.append({
            "symbol": l["symbol"], "banned": l["banned"], "income": inc,
            "floor": fe.floor, "dp": inc / fe.floor,
            "annual_pct": 100.0 * (inc / fe.floor) / years,
            "trades": int(m.get("trades") or 0),
            "profit_factor": pf, "win_rate": m.get("win_rate"),
            "recf_equity": m.get("equity_recovery_factor"),
            "months_pos": pos, "months": len(mvals), "worst_month": worst,
            "worst_floating": fe.fmin, "margin_peak": fe.margin_peak,
            "equity_max_dd": m.get("equity_max_drawdown"),
            "sharpe": m.get("sharpe_ratio"), "cycles": m.get("cycles_count"),
        })
        A("   %-8s %9.0f %9.0f %7.3f %7.1f%% %7d %6s %6s%% %7s %4d/%-2d %5.0f%s"
          % (l["symbol"], inc, fe.floor, inc / fe.floor,
             100.0 * (inc / fe.floor) / years, int(m.get("trades") or 0),
             ("%.1f" % pf) if isinstance(pf, (int, float)) else "-",
             ("%.1f" % (100 * m["win_rate"])) if m.get("win_rate") else "-",
             ("%.2f" % m["equity_recovery_factor"])
             if m.get("equity_recovery_factor") else "-",
             pos, len(mvals), worst,
             "  ЗАПРЕЩЕНА" if l["banned"] else ""))
    A("")
    A("   дох/пол - доход за всё окно на доллар требуемого капитала;")
    A("   %год - он же в годовых на тот же капитал; PF - profit factor;")
    A("   recf - доход / максимальная просадка эквити (рекавери-фактор);")
    A("   мес+ - месяцев в плюсе из всех; худш - худший месяц в долларах.")
    A("")

    # -------------------------------------------- 2. предложение корзин ---
    A("2. ПРЕДЛАГАЕМЫЕ КОРЗИНЫ")
    A("-" * 100)
    A("Состав отбирается ПРАВИЛОМ на одной половине окна (top-N по доход/пол)")
    A("и судится на ДРУГОЙ. Обе стороны раскола печатаются. Рядом - медиана")
    A("%d СЛУЧАЙНЫХ составов того же размера: без неё нельзя отличить" % perms)
    A("'правило отбора помогло' от 'корзина из чего угодно работает'.")
    A("")
    halves = (("A -> B", lo_all, t_mid, t_mid, hi_all),
              ("B -> A", t_mid, hi_all, lo_all, t_mid))
    baskets = {}
    for n in sizes:
        A("   КОРЗИНА ИЗ %d НОГ" % n)
        for tag, s_lo, s_hi, j_lo, j_hi in halves:
            names = pick_by_rule(legs, n, s_lo, s_hi)
            st = basket_stats(legs, names, j_lo, j_hi)
            if not st:
                continue
            ctl = random_control(legs, n, j_lo, j_hi, perms, RNG_SEED + n,
                                 rule_dp=st["dp"])
            mo = months_between(j_lo, j_hi, all_months)
            yrs = len(mo) / 12.0
            A("      отбор на %s: %s" % (tag.split(" ")[0], "+".join(names)))
            A("         суд на чужой половине (%d мес): доход %.0f, пол %.0f, "
              "дох/пол %.3f (%.1f%% год), сделок %d"
              % (len(mo), st["income"], st["floor"], st["dp"],
                 100.0 * st["dp"] / yrs, st["trades"]))
            if ctl:
                A("         случайный состав того же размера, медиана по %d: "
                  "дох/пол %.3f (коридор %.3f..%.3f)"
                  % (ctl["perms"], ctl["dp_med"], ctl["dp_p10"], ctl["dp_p90"]))
                if "p_rule" in ctl:
                    A("         СЛУЧАЙНЫХ СОСТАВОВ, БЬЮЩИХ ПРАВИЛО: %d из %d, "
                      "p = %.3f -> %s"
                      % (ctl["beat_rule"], ctl["perms"], ctl["p_rule"],
                         "отбор состава ЗНАЧИМ" if ctl["p_rule"] <= 0.05
                         else "отбор состава НЕ ЗНАЧИМ, разброс шире разницы"))
            A("         пол совместный %.0f против суммы одиночных %.0f "
              "(диверсификация сберегает %.1f%%)"
              % (st["floor"], st["floor_solo_sum"],
                 100.0 * (1.0 - st["diversification"])))
            bad = solo_hogs(legs, names, st["floor"], j_lo, j_hi)
            if bad:
                A("         ПРЕДОХРАНИТЕЛЬ СРАБОТАЛ: %s"
                  % "; ".join("%s несёт одиночный пол %.0f = %.2f депозита"
                              % (s, f, r) for s, f, r in bad))
            else:
                A("         предохранитель 0.6: чисто, ни одна нога не несёт "
                  "больше 0.6 совместного пола")
            baskets["%d:%s" % (n, tag)] = {"stats": st, "control": ctl,
                                           "months": len(mo), "side": tag,
                                           "n": n}
        # весь период, в выборке
        names = pick_by_rule(legs, n, None, None)
        st = basket_stats(legs, names, None, None)
        if st:
            A("      ВЕСЬ ПЕРИОД, В ВЫБОРКЕ (состав выбран на нём же - читать "
              "как потолок, не как прогноз):")
            A("         %s" % "+".join(names))
            A("         доход %.0f, пол %.0f, дох/пол %.3f (%.1f%% год), "
              "сделок %d" % (st["income"], st["floor"], st["dp"],
                             100.0 * st["dp"] / years, st["trades"]))
            baskets["%d:ALL" % n] = {"stats": st, "control": None,
                                     "months": len(all_months)}
        A("")

    # ВЕРДИКТ ПО ОТБОРУ СОСТАВА, сведённый в одну строку. Шесть клеток:
    # три размера на две стороны раскола. Правило "REPORT BOTH DIRECTIONS"
    # существует ровно для этого случая - когда значимость есть с одной
    # стороны и нет с другой, вывода нет, а есть направление раскола.
    cells = [(k, v) for k, v in baskets.items() if v.get("control")
             and "p_rule" in (v["control"] or {})]
    if cells:
        sig = [k for k, v in cells if v["control"]["p_rule"] <= 0.05]
        A("   ВЕРДИКТ ПО ОТБОРУ СОСТАВА (сведено по всем клеткам)")
        A("   Клеток всего %d (размеров %d x стороны раскола 2). Отбор оказался"
          % (len(cells), len(sizes)))
        A("   значимым в %d из них: %s." % (len(sig), ", ".join(sig) or "нет"))
        sides = {k.split(":")[1] for k in sig}
        verdict = selection_verdict(sig, len(cells))
        if verdict == "none":
            A("   ЧИТАТЬ ТАК: правило отбора состава по доход/пол не бьёт")
            A("   случайный состав того же размера. Корзину можно набирать")
            A("   почти любую - лишь бы ноги были из допущенных.")
        elif verdict == "one_side":
            A("   ЧИТАТЬ ТАК: значимость есть ТОЛЬКО с одной стороны раскола")
            A("   (%s), и это не свойство правила, а свойство половины окна."
              % sides.pop())
            A("   Правило отбора состава НЕ УСТАНОВЛЕНО. Считать его рабочим")
            A("   значило бы поверить одной половине из двух.")
        else:
            A("   ЧИТАТЬ ТАК: значимость держится на обеих сторонах раскола -")
            A("   правило отбора состава РАБОТАЕТ.")
        A("")
        A("   А ВОТ ЧТО ДЕРЖИТСЯ ВЕЗДЕ - ДИВЕРСИФИКАЦИЯ. Совместный пол ниже")
        A("   суммы одиночных во ВСЕХ %d клетках, экономия от %.1f%% до %.1f%%."
          % (len(cells),
             100.0 * min(1.0 - v["stats"]["diversification"] for _, v in cells),
             100.0 * max(1.0 - v["stats"]["diversification"] for _, v in cells)))
        A("   Это не отбор и не везение: максимум суммы меньше суммы")
        A("   максимумов всегда, когда провалы ног не совпадают по времени.")
        A("   Единственный рычаг этой таблицы, который не надо доказывать")
        A("   заново на каждой половине.")
        A("")

    # ------------------------------------------- 3. депозит и спасение ----
    A("3. ДЕПОЗИТ И ФОНД СПАСЕНИЯ")
    A("-" * 100)
    A("Фонд спасения считается ИЗМЕРЕНИЕМ, а не правилом из головы: сколько")
    A("к требуемому капиталу добавил ОДИН худший эпизод окна. Вырезаем")
    A("окрестность худшего часа (плюс-минус 14 дней) и пересчитываем пол.")
    A("Разница - цена одного такого события. Если оно повторится, эти деньги")
    A("должны лежать ВНЕ счёта, иначе второй раз счёт его не переживёт.")
    A("")
    A("   %-13s %9s %9s %9s %7s %10s %8s  %s"
      % ("корзина", "пол", "без худш", "спасение", "доля", "НА СЧЁТ+", "%год",
         "худший час"))
    rescue = {}
    for n in sizes:
        names = pick_by_rule(legs, n, None, None)
        flo, mar = joint_curves(legs, names)
        w = worst_episode_cost(flo, mar)
        if not w:
            continue
        st = basket_stats(legs, names, None, None)
        total = w["floor_full"] + w["rescue"]
        ann = 100.0 * (st["income"] / total) / years if total else float("nan")
        rescue["%d" % n] = dict(w, legs=names, total=total, annual_pct=ann,
                                income=st["income"])
        A("   %-13s %9.0f %9.0f %9.0f %6.1f%% %10.0f %7.1f%%  %s"
          % ("из %d ног" % n, w["floor_full"], w["floor_without_worst"],
             w["rescue"], 100.0 * w["rescue"] / w["floor_full"], total, ann,
             w["worst_hour"]))
    A("")
    A("   НА СЧЁТ+ - пол плюс фонд спасения: это и есть сумма, которую надо")
    A("   держать под корзиной. %год - годовая доходность НА НЕЁ, а не на пол:")
    A("   доходность на голый пол считать нельзя, на голом поле счёт в худший")
    A("   час стоит ровно на линии стоп-аута.")
    A("")
    # ЛЕСТНИЦА ДЕПОЗИТА. Одно число "требуемый депозит" читается как приговор,
    # а на деле это ВЫБОР между доходностью и тишиной, и выбор делает трейдер.
    n_lad = sizes[len(sizes) // 2]
    lad = rescue.get("%d" % n_lad)
    if lad:
        A("   ЛЕСТНИЦА ДЕПОЗИТА для корзины из %d ног: что покупает каждый"
          % n_lad)
        A("   доллар сверх минимума. Доход тот же, меняется только знаменатель.")
        A("   %-22s %10s %9s %s" % ("сколько положить", "сумма", "%год",
                                    "запас над худшим часом"))
        base = lad["floor_full"]
        for mult, word in ((1.0, "только пол - НЕЛЬЗЯ"),
                           (lad["total"] / base, "пол плюс фонд"),
                           (1.5, "полтора пола"),
                           (2.0, "два пола"),
                           (3.0, "три пола")):
            s = base * mult
            A("   %-22s %10.0f %8.1f%% %+.0f (%.2f пола)"
              % (word, s, 100.0 * (lad["income"] / s) / years,
                 s - base, mult))
        A("   'только пол' помечен как нельзя не из осторожности: по")
        A("   построению правила so50 в худший час эквити садится РОВНО на")
        A("   линию стоп-аута 50%, то есть один пункт хуже виденного - и счёт")
        A("   закрывают принудительно.")
        A("")
    A("   ЧЕГО ЭТОТ ФОНД НЕ ПОКРЫВАЕТ, названо прямо: событие БОЛЬШЕ виденного.")
    A("   Максимум по выборке не есть оценка максимума: он растёт с длиной")
    A("   окна. Поэтому фонд спасения - это цена ПОВТОРА худшего, а не")
    A("   страховка от худшего, чем было.")
    A("   НАСКОЛЬКО ТЯЖЁЛ ХВОСТ У НАШИХ НОГ, измерено на них самих (T-269,")
    A("   13 ног): alpha медиана 3.03, максимум 4.13, минимум 1.41 - и этот")
    A("   минимум ровно один, CADJPY, которая отстранена; без неё 2.26..4.13.")
    A("   Дисперсия СУЩЕСТВУЕТ. Золотое alpha ~1.35 к ногам НЕ относится, и")
    A("   перенос его проверен и отвергнут (p = 0.00016). Худший эпизод")
    A("   опережает второй по медиане всего на 13%, ни у одной ноги не вдвое.")
    A("   Сама alpha - порядок величины: ошибка Хилла на 8-30 точках 0.4-1.2.")
    A("   МНОЖИТЕЛЬ 1.25 - СОГЛАШЕНИЕ, А НЕ ЗАМЕР: решение оператора 11.08,")
    A("   подогнанное под ранее опубликованное число. Под ним нет ни одного")
    A("   измерения, и цитировать депозит отсюда надо вместе с этим фактом.")
    A("   ВТОРАЯ ЛОВУШКА СЛОВА ДЕПОЗИТ: в проекте живут ДВА множителя над той")
    A("   же базой so50 - x1.25 (здесь, называется ПОЛОМ) и x4.0 (t292_basket")
    A("   _pick, называется ДЕПОЗИТОМ). Они расходятся в 3.2 раза.")
    A("   И ГЛАВНОЕ ПРО РЕЗЕРВ, тоже измеренное: деньги, отложенные СВЕРХ пола")
    A("   НА СЧЁТЕ, арифметику разорения не меняют вовсе - p* = r/L, и обе")
    A("   величины делятся на один и тот же капитал. Резерв 0.5 пола срезал")
    A("   16-20% годовых у каждой ноги и не купил ничего, кроме тишины.")
    A("")

    # ----------------------------------------------- 4. месяцы -----------
    A("4. ДОХОДНОСТЬ ПО МЕСЯЦАМ")
    A("-" * 100)
    n_main = sizes[len(sizes) // 2]
    names = pick_by_rule(legs, n_main, None, None)
    st = basket_stats(legs, names, None, None)
    rsc = rescue.get("%d" % n_main) or {}
    dep = rsc.get("total") or st["floor"]
    sel_legs = [l for l in legs if l["symbol"] in set(names)]
    # ОБЩИЙ ПОСЛЕДНИЙ ЧАС. Кривые ног кончаются вразнобой: часть на
    # 2026-07-15, часть на 2026-07-27. Не обрезав, мы бы сложили месяц одних
    # ног с половиной месяца других.
    cut = min(l["last_hour"] for l in sel_legs)
    nav = {}
    for l in sel_legs:
        one = nav_monthly(l["cycles"], l["cur"], all_months, last_hour=cut)
        for k, v in one.items():
            nav[k] = nav.get(k, 0.0) + v
    vals = basket_monthly(legs, names, all_months)
    navs = [nav.get(k, 0.0) for k in all_months]
    A("Корзина из %d ног (%s)." % (n_main, "+".join(names)))
    A("Проценты - от суммы НА СЧЁТ+ = %.0f (пол %.0f плюс фонд спасения %.0f)."
      % (dep, st["floor"], dep - st["floor"]))
    A("Общий последний час всех ног: %s (кривые кончаются вразнобой, ряд"
      % dt.datetime.utcfromtimestamp(cut).strftime("%Y-%m-%d %H:%M"))
    A("обрезан по самой короткой).")
    A("")
    years_seen = sorted({k[:4] for k in all_months})
    # ХУДШАЯ ПЛАВАЮЩАЯ ВНУТРИ МЕСЯЦА. Закрытая месячная кривая - главный обман
    # сеточной торговли: она копит мелкие плюсы и прячет риск в неснятой
    # плавающей. Месяц может закрыться в плюс, простояв в минусе на треть
    # депозита. Считается по тем же часовым кривым, что и пол.
    jflo, _jmar = joint_curves(legs, names)
    dip = {}
    for h, v in jflo.items():
        key = dt.datetime.utcfromtimestamp(h).strftime("%Y-%m")
        if v < dip.get(key, 0.0):
            dip[key] = v
    A("   %-6s %-9s %s %9s" % ("год", "", "".join("%7s" % ("%02d" % mm)
                                                  for mm in range(1, 13)), "ИТОГ"))
    monthly_out = {}
    for y in years_seen:
        c1, c2, c3, t1, t2 = [], [], [], 0.0, 0.0
        for mm in range(1, 13):
            key = "%s-%02d" % (y, mm)
            if key in all_months:
                v = vals[all_months.index(key)]
                n = nav.get(key, 0.0)
                t1 += v
                t2 += n
                c1.append("%7.1f" % (100.0 * v / dep))
                c2.append("%7.1f" % (100.0 * n / dep))
                c3.append("%7.1f" % (100.0 * dip.get(key, 0.0) / dep))
                monthly_out[key] = {"by_open": v, "nav": n,
                                    "worst_floating": dip.get(key, 0.0)}
            else:
                c1.append("%7s" % ".")
                c2.append("%7s" % ".")
                c3.append("%7s" % ".")
        A("   %-6s %-9s %s %8.1f%%" % (y, "по открыт", "".join(c1),
                                       100.0 * t1 / dep))
        A("   %-6s %-9s %s %8.1f%%" % ("", "ПЕРЕОЦЕНКА", "".join(c2),
                                       100.0 * t2 / dep))
        A("   %-6s %-9s %s" % ("", "худш.плав", "".join(c3)))
    A("")
    A("   ТРИ СТРОКИ НА ГОД, И ЧИТАТЬ НАДО ВТОРУЮ И ТРЕТЬЮ.")
    A("   'по открыт' - как месяц считает САМА КАРТОЧКА: корзина относится к")
    A("      месяцу ОТКРЫТИЯ, а плавающая висяка - к месяцу его рождения по")
    A("      цене конца всего прогона. Сумма сходится с общей ликвидацией до")
    A("      копейки, но про риск по месяцам этот ряд врёт в свою пользу.")
    A("   'ПЕРЕОЦЕНКА' - календарная переоценка: закрытое нарастающим плюс")
    A("      плавающая на конец месяца. Это ровно то, что трейдер увидит в")
    A("      терминале последним числом. ЭТО ГЛАВНАЯ СТРОКА ТАБЛИЦЫ.")
    A("   'худш.плав' - самая глубокая просадка ВНУТРИ месяца.")
    A("")
    pos1 = sum(1 for v in vals if v > 0)
    pos2 = sum(1 for v in navs if v > 0)
    A("   ЧЕГО СТОИТ РАЗНИЦА ДВУХ СПОСОБОВ, числом:")
    A("      месяцев в плюсе: по открытию %d из %d, по переоценке %d из %d"
      % (pos1, len(vals), pos2, len(navs)))
    A("      худший месяц:    по открытию %.1f%%, по переоценке %.1f%%"
      % (100.0 * min(vals) / dep, 100.0 * min(navs) / dep))
    A("      сумма за окно:   по открытию %.0f, по переоценке %.0f "
      "(расхождение %.1f%%)"
      % (sum(vals), sum(navs),
         100.0 * abs(sum(navs) - sum(vals)) / abs(sum(vals) or 1.0)))
    A("   Расхождение сумм - это своп на висяках: floating_close часовой")
    A("   кривой его не несёт (измерено: от 0.0 до 295.5 на ногу), плюс")
    A("   обрезка по общему последнему часу.")
    A("")
    A("   ДАЛЬШЕ ВСЁ СЧИТАЕТСЯ ПО ПЕРЕОЦЕНКЕ - по строке, которая видна в")
    A("   терминале, а не по атрибуции карточки.")
    vals = navs
    pos = sum(1 for v in vals if v > 0)
    A("   Месяцев в плюсе %d из %d (%.0f%%). Худший месяц %.1f%%, лучший %.1f%%."
      % (pos, len(vals), 100.0 * pos / len(vals),
         100.0 * min(vals) / dep, 100.0 * max(vals) / dep))
    A("   Медиана месяца %.2f%%, средний месяц %.2f%%."
      % (100.0 * _med(vals) / dep, 100.0 * (sum(vals) / len(vals)) / dep))
    # САМАЯ ДЛИННАЯ ПОЛОСА УБЫТКОВ И ПРОСАДКА ПО МЕСЯЧНОЙ КРИВОЙ. Трейдеру
    # важнее не худший месяц, а сколько месяцев подряд счёт не растёт: это
    # то, что он будет терпеть, глядя в терминал.
    run = best = 0
    for v in vals:
        run = run + 1 if v <= 0 else 0
        best = max(best, run)
    eq, peak, mdd = 0.0, 0.0, 0.0
    for v in vals:
        eq += v
        peak = max(peak, eq)
        mdd = max(mdd, peak - eq)
    A("   Самая длинная полоса месяцев без прибыли: %d. Просадка МЕСЯЧНОЙ"
      % best)
    A("   кривой (от пика к дну по месяцам) %.0f, это %.1f%% от суммы на счёте."
      % (mdd, 100.0 * mdd / dep))
    A("   ВНИМАНИЕ: это просадка ЗАКРЫТОЙ кривой по месяцам, она МЕНЬШЕ")
    A("   внутримесячной плавающей - пол капитала выше неё и считается")
    A("   отдельно, по часам.")
    A("")

    # ---------------------------------------------- 5. оговорки ----------
    A("5. ЧЕГО ЭТА ТАБЛИЦА НЕ ГОВОРИТ")
    A("-" * 100)
    A("   ГРАНИЦА КОРПУСА: окно одно, и независимых кризисов в нём столько,")
    A("      сколько есть. Пол откалиброван по худшему часу ОДНОЙ траектории.")
    A("   ГРАНИЦА КОРПУСА: бэктест не знает проскальзывания перезапуска, отказа")
    A("      брокера и разрыва связи. Проскальзывание живого круга измерено и")
    A("      почти нулевое (медиана -0.000 пипса, T-398), но это про исполнение,")
    A("      а не про отказ.")
    A("   ГРАНИЦА КОРПУСА: совместный пол считается по ЧАСОВОЙ сетке, внутри")
    A("      часа совпадение просадок предполагается. Это консервативно.")
    A("   ГРАНИЦА КОРПУСА: геометрия каждой ноги отобрана кампанией на этом же")
    A("      окне. Отбор СОСТАВА здесь честный (половина на половину), отбор")
    A("      ГЕОМЕТРИИ ноги - нет, и вылечить это может только новое окно.")
    A("")
    return NL.join(L) + NL, {"legs": rows, "baskets": baskets,
                             "rescue": rescue, "monthly": monthly_out,
                             "book": book, "window": list(window),
                             "deposit": deposit, "months": all_months,
                             "years": years}


# --------------------------------------------------------------- самотест --
def self_test() -> int:
    ok = True

    # 1. месяц -> эпоха и обратно
    assert month_epoch("2022-06") == 1654041600, month_epoch("2022-06")

    # 2. hourly_of складывает ОБЕ стороны, а не берёт одну
    m = {"hourly_curves": {
        "long": {"hour_epoch": [0, 3600], "floating_min": [-10.0, -5.0],
                 "margin_close": [100.0, 50.0]},
        "short": {"hour_epoch": [0, 3600], "floating_min": [-1.0, -2.0],
                  "margin_close": [10.0, 20.0]}}}
    flo, mar = hourly_of(m)
    assert flo == {0: -11.0, 3600: -7.0}, flo
    assert mar == {0: 110.0, 3600: 70.0}, mar

    # 3. пол по правилу so50: (11 + 0.5*110) * 1.25 = 82.5
    fe = floor_of(flo, mar)
    assert abs(fe.floor - 82.5) < 1e-9, fe.floor

    # 4. совместный пол НЕ БОЛЬШЕ суммы одиночных - иначе арифметика сломана
    a = {"symbol": "A", "flo": {0: -10.0, 3600: 0.0}, "mar": {0: 0.0, 3600: 0.0},
         "monthly": {}, "m": {}, "banned": ""}
    b = {"symbol": "B", "flo": {0: 0.0, 3600: -10.0}, "mar": {0: 0.0, 3600: 0.0},
         "monthly": {}, "m": {}, "banned": ""}
    jf, jm = joint_curves([a, b], ["A", "B"])
    joint = floor_of(jf, jm).floor
    solo = floor_of(a["flo"], a["mar"]).floor + floor_of(b["flo"], b["mar"]).floor
    assert joint < solo, (joint, solo)
    assert abs(joint - 12.5) < 1e-9, joint     # худший час даёт -10, не -20

    # 5. тождество денег ловит расхождение
    try:
        _money_check("X", {"net_profit_liquidation": 100.0, "net_profit": 50.0,
                           "open_cycle_floating": 0.0})
        ok = False
        print("[t399] САМОТЕСТ: тождество денег не сработало")
    except ValueError:
        pass

    # 6. сумма подпериодов проверяется
    try:
        _money_check("X", {"net_profit_liquidation": 100.0, "net_profit": 100.0,
                           "open_cycle_floating": 0.0,
                           "sub_periods": [{"net_profit_liquidation": 1.0}]})
        ok = False
        print("[t399] САМОТЕСТ: сумма подпериодов не проверена")
    except ValueError:
        pass

    # 7. запрещённые ноги не попадают в отбор
    banned = dict(a, symbol="CADJPY", banned="запрещена")
    got = pick_by_rule([banned], 1, None, None)
    assert got == [], got

    # 8. фонд спасения: вырезав худший эпизод, пол обязан УПАСТЬ
    flo2 = {i * 3600: (-1000.0 if i == 500 else -10.0) for i in range(1000)}
    mar2 = {h: 0.0 for h in flo2}
    w = worst_episode_cost(flo2, mar2)
    assert w["floor_full"] > w["floor_without_worst"], w
    assert abs(w["rescue"] - (1000.0 - 10.0) * 1.25) < 1e-6, w

    print("[t399] САМОТЕСТ: %s" % ("порядок" if ok else "ЕСТЬ ОШИБКИ"))
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sizes", default=",".join(str(x) for x in DEFAULT_SIZES))
    ap.add_argument("--perms", type=int, default=DEFAULT_PERMS)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()

    legs, cards, head = load_legs()
    sizes = tuple(int(x) for x in a.sizes.split(",") if x.strip())
    text, data = render(legs, cards, head, sizes, a.perms)
    os.makedirs(os.path.dirname(OUT_TXT), exist_ok=True)
    io.open(OUT_TXT, "w", encoding="utf-8").write(text)
    io.open(OUT_JSON, "w", encoding="utf-8").write(
        json.dumps(data, ensure_ascii=False, indent=1, default=str) + NL)
    print(text)
    print("[t399] ->", OUT_TXT)
    print("[t399] ->", OUT_JSON)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
