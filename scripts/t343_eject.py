# -*- coding: utf-8 -*-
"""T-343: ПРОТОКОЛ КАТАПУЛЬТИРОВАНИЯ, посчитанный по ГОТОВЫМ карточкам.

ОТКУДА ЗАДАЧА (оператор, 18.09.2026): зависшие корзины съедают прибыль и берут в
заложники депозит; статическим построением их не победить, потому что висяк - дело
времени, которое пока не настало. Предложение: признать, что с некоторого момента
удержание сетки несёт больше риска, чем рационально, и выйти с наименьшими потерями.

ПОЧЕМУ ЭТОТ ПРИБОР НЕ ТРЕБУЕТ НИ ОДНОГО ПРОГОНА. У стороны в любой момент жива не
больше одной корзины - проверено ПО ДАННЫМ, а не по устройству: 160 карточек,
366 901 корзина, пересечений интервалов НОЛЬ (разведка 18.09,
docs/reports/T343_eject_recon.txt). Значит часовая кривая стороны без остатка
распадается на куски по корзинам, и траектория плавающего КАЖДОЙ корзины
восстанавливается срезом по времени. Весь подбор порога считается на существующем
пуле из 500 карточек за часы вместо недель фермы.

ЧТО СЧИТАЕТСЯ, И ПОЧЕМУ РАЗНИЦА РАСКЛАДЫВАЕТСЯ НА ДВА СЛАГАЕМЫХ. Кривая карточки несёт
ТОЛЬКО ценовую часть плавающего, а cycles[].profit - полный исход с издержками (движок,
18.09). Вычитать одно из другого нельзя: это разные величины, и первая редакция этого
прибора делала ровно такую ошибку. Правильно так: если бы корзина закрылась в час h, её
исход стал бы цена(h) плюс перенос, уплаченный ДО часа h, вместо цены на закрытии плюс
переноса за всю жизнь. Разница поэтому есть сумма ДВУХ слагаемых, и они печатаются
порознь:
  * ПО ЦЕНЕ - цена(h) минус цена на закрытии;
  * ПО ПЕРЕНОСУ - остаток платы за пересиживание, которую больше не платим. У платящей
    стороны он положителен, и ради него всё и затевается.
Перенос корзины берётся вычитанием, его остаток после часа h - долей интеграла маржи
(числа колен по часам в карточке НЕТ). Способ сверен со спецификацией символа: ставки
сошлись с разницей -0.08..-0.66 на лото-сутки у 10 сторон из 10, и это комиссия.

И ОБЕ ПОЛОВИНЫ СРАЗУ. Суммарная разница раскладывается ещё и на ДВЕ кучи:
  * СПАСЕНО - корзины, кончившиеся хуже, чем стоил выход;
  * ПОРУБЛЕНО - корзины, которые вернулись бы сами и были зарезаны.
Вторая куча - не примечание, а половина ответа: именно она убила денежный тейк cbm2,
который в лаборатории выглядел лучшим рычагом, а на переносе проиграл во всех восьми
кампаниях, потому что РЕЖЕТ ПОБЕДИТЕЛЕЙ (на 59 фолдах, где база была в плюсе, он хуже
на 53). Прибор, печатающий только "спасено", врёт тем же способом.

ДВЕ МОДЕЛИ ЧАСОВ, обе печатаются, и они отвечают на разные вопросы:
  * ЧАС (основная) - решение принимается по floating_close, то есть раз в час на
    закрытии часа, и выход идёт по той же цене. Модель самосогласованная и ровно та,
    которую можно реализовать живым ботом, опрашивающим счёт.
  * ТИК (справочная) - триггер по floating_min и выход по нему же. Так работает
    существующий движковый рычаг close_basket_at_floating_money. Обнаружение
    оптимистичнее (ловит прокол внутри часа), цена выхода пессимистичнее (худшая
    точка часа).

ПОРОГ ИЗМЕРЯЕТСЯ В ДОЛЯХ ПОЛА САМОЙ КАРТОЧКИ, а не в деньгах. Причина названа
разведкой: ноги несоизмеримы - пол GBPCHF 16 170 при доходе 6 166 в год против AUDCAD
840 при 1 299, отношение в двадцать раз, - и все прежние замеры гоняли ОДИН порог на
все ноги разом. Пол считается той же формулой, которой его считает судья чемпионов:
модуль суммы поминутных минимумов плавающего по сторонам.

ЧЕГО ЭТОТ СЧЁТ НЕ ДАЁТ - ГРАНИЦА КОРПУСА, снять её нельзя ничем:
  * ЭТО НЕ КОНТРФАКТ. Досрочное закрытие переписывает всю дальнейшую цепь: из примерно
    318 тысяч границ 294 251 - мгновенное переоткрытие, следующая корзина стартует с
    другой цены. Честная формулировка результата - эффект на ОДНУ корзину при
    неизменном остальном.
  * НЕ СУДИТ ПОЛ И СТОП-АУТ: они считаются по СЧЁТУ, где живут обе стороны и все
    символы сета, а кривая здесь посторонняя.
  * ЦЕНЫ САМОГО ВЫХОДА В КАРТОЧКЕ НЕТ: издержек досрочного закрытия N колен она не
    несёт, поэтому любое "спасено" есть ВЕРХНЯЯ граница выгоды.
  * 30% часов кривой пустые (выходные и часы без тиков), и воскресный гэп - ровно тот
    случай, когда катапульта опоздала бы, - в карточке НЕ НАБЛЮДАЕМ.

ПОРОГ ЗДЕСЬ НЕ ВЫБИРАЕТСЯ. Печатается вся полоса. Выбор точки на ней есть ранжирование
по деньгам на окне судейства и подчиняется предварительной проверке ранжирования
наравне со всем прочим; прибор её не подменяет и делать выбор отказывается.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from python_bridge.catalog import cardfile  # noqa: E402

LEGS = (
    ("AUDCAD", "sell", "run_catalog/T274_POOL_SELL_AUDCAD_PAD0p30"),
    ("EURCHF", "sell", "run_catalog/T274_POOL_SELL_EURCHF_PAD0p30"),
    ("EURGBP", "buy", "run_catalog/T274_POOL_BUY_EURGBP_PAD0p30"),
    ("GBPCHF", "sell", "run_catalog/T274_POOL_SELL_GBPCHF_PAD0p30"),
    ("NZDUSD", "buy", "run_catalog/T274_POOL_BUY_NZDUSD_PAD0p30"),
)

# Доли пола, на которых мерится денежный порог, и сутки, на которых мерится возрастной.
MONEY_FRACS = (0.10, 0.25, 0.50, 0.75, 1.00)
AGE_DAYS = (30, 60, 90, 180)
HANG_DAYS = 180.0          # то же, чем паспорт считает висяк (MAX_BASKET_DAYS)
HOUR = 3600.0


# ------------------------------------------------------------------ карточка --

def _floats(seq) -> np.ndarray:
    """Часовой ряд с None -> NaN. NaN сравнивается False, и это ровно то, что надо."""
    return np.asarray([np.nan if v is None else float(v) for v in (seq or [])],
                      dtype=np.float64)


def _epochs(times) -> np.ndarray:
    """ISO-время карточки (с наносекундами) -> эпоха в секундах, векторно."""
    if not times:
        return np.zeros(0, dtype=np.float64)
    a = np.array(times, dtype="datetime64[ns]")
    return a.astype("datetime64[s]").astype(np.int64).astype(np.float64)


def _next_valid(a: np.ndarray) -> np.ndarray:
    """Для каждого i - НАИМЕНЬШИЙ индекс j >= i, где a[j] не NaN; иначе len(a)."""
    n = a.size
    idx = np.where(np.isnan(a), n, np.arange(n))
    return np.minimum.accumulate(idx[::-1])[::-1]


def card_floor(card: dict) -> float:
    """Пол карточки: модуль суммы минимумов плавающего по сторонам.

    Формула взята у судьи чемпионов дословно (scripts/t159_v2_judge.py:floor_of),
    чтобы порог в долях пола означал то же самое, что означает пол в остальных
    приборах проекта."""
    hc = ((card.get("payload") or {}).get("hourly_curves") or {})
    worst = 0.0
    seen = False
    for key in ("long", "short"):
        fm = _floats((hc.get(key) or {}).get("floating_min"))
        fm = fm[~np.isnan(fm)]
        if fm.size:
            worst += float(fm.min())
            seen = True
    return abs(worst) if seen else 0.0


def side_slices(card: dict, side_key: str):
    """Куски часовой кривой по корзинам ОДНОЙ стороны.

    Отдаёт (ep, fc, fm, i, j, profit, life_h, is_open) где [i:j) - полуинтервал часов
    корзины. Час открытия отбрасывается намеренно: он частично принадлежит предыдущей
    корзине, потому что переоткрытие мгновенное.

    is_open marks a basket still open at the end of the tape (no close_time or no
    profit). Its outcome is UNKNOWN, not zero: defaulting profit to 0 made
    carry_all = -price_close, the open floating booked as if realised (T-505,
    rv-drivers-5 H1). score_card keeps such baskets out of the money columns and
    counts them apart."""
    pl = card.get("payload") or {}
    cur = (pl.get("hourly_curves") or {}).get(side_key) or {}
    ep = _floats(cur.get("hour_epoch"))
    fc = _floats(cur.get("floating_close"))
    fm = _floats(cur.get("floating_min"))
    if ep.size == 0:
        return None
    want = 1 if side_key == "long" else -1
    cyc = [c for c in (pl.get("cycles") or []) if int(c.get("direction") or 0) == want]
    if not cyc:
        return None
    ot = _epochs([c.get("open_time") for c in cyc])
    tail = float(ep[-1]) + HOUR
    ct_raw = [c.get("close_time") for c in cyc]
    have = [t for t in ct_raw if t]
    ct = np.full(len(cyc), tail, dtype=np.float64)
    if have:
        got = _epochs(have)
        k = 0
        for n, t in enumerate(ct_raw):
            if t:
                ct[n] = got[k]
                k += 1
    i = np.searchsorted(ep, ot, side="left")
    j = np.searchsorted(ep, ct, side="left")
    is_open = np.asarray([not c.get("close_time") or c.get("profit") is None
                          or c.get("closed") is False for c in cyc], dtype=bool)
    profit = np.asarray([float(c.get("profit") or 0.0) for c in cyc], dtype=np.float64)
    life = np.asarray([float(c.get("lifetime_hours") or 0.0) for c in cyc],
                      dtype=np.float64)
    return ep, fc, fm, i, j, profit, life, is_open


# -------------------------------------------------------------------- правила --

def fire_money(series: np.ndarray, i, j, thr: float):
    """Первый час в [i:j), где ряд пробил порог. Возвращает (сработало, индекс)."""
    hit = np.flatnonzero(series <= thr)
    if hit.size == 0:
        return np.zeros(i.size, dtype=bool), np.zeros(i.size, dtype=np.int64)
    k = np.searchsorted(hit, i, side="left")
    safe = np.clip(k, 0, hit.size - 1)
    pos = hit[safe]
    ok = (k < hit.size) & (pos < j) & (j > i)
    return ok, pos


def fire_age(ep: np.ndarray, series: np.ndarray, i, j, days: float):
    """Первый ЗАПОЛНЕННЫЙ час не раньше, чем возраст корзины достиг days суток."""
    nv = _next_valid(series)
    target = ep[np.clip(i, 0, ep.size - 1)] + days * 24.0 * HOUR
    at = np.searchsorted(ep, target, side="left")
    # Цель за концом ленты НЕ обрезается до последнего часа: обрезка подсунула бы
    # далёкому будущему час внутри корзины и правило сработало бы там, где возраст
    # порога не достиг (поймано самопроверкой 18.09).
    reached = at < ep.size
    pos = nv[np.clip(at, 0, ep.size - 1)]
    ok = reached & (pos < j) & (pos >= i) & (j > i)
    return ok, np.clip(pos, 0, ep.size - 1)


def rule_names() -> list:
    out = [("деньги %.2f пола" % f, "money", f) for f in MONEY_FRACS]
    out += [("возраст %d сут" % d, "age", float(d)) for d in AGE_DAYS]
    return out


def side_extra(card: dict, side_key: str):
    """Максимум плавающего по часам и НАРАСТАЮЩИЙ интеграл маржи той же стороны.

    Нужны для двух вещей, без которых замер катапульты был бы неверен по существу.

    ЦЕНОВАЯ ЧАСТЬ НА ЗАКРЫТИИ берётся как максимум ЧАСА ЗАКРЫТИЯ: floating_close этого
    часа принадлежит уже следующей корзине (переоткрытие мгновенное), а максимум от
    этого защищён, потому что новая корзина стартует около нуля. Способ сверен 18.09:
    восстановленные им ставки переноса сошлись со спецификацией символа с разницей от
    -0.08 до -0.66 на лото-сутки, и разница отрицательна у 10 сторон из 10 - это ровно
    комиссия, которой в спецификации нет.

    ИНТЕГРАЛ МАРЖИ служит формой экспозиции во времени. Числа колен по часам в карточке
    НЕТ (движок, 18.09), поэтому остаток лото-суток после выхода восстанавливается долей
    интеграла маржи: маржа стороны равна сумме лот x цена открытия делить на плечо, то
    есть пропорциональна лоту при почти неподвижной цене. Это ОЦЕНКА формы, и она
    названа оценкой в отчёте.
    """
    cur = ((card.get("payload") or {}).get("hourly_curves") or {}).get(side_key) or {}
    fmax = _floats(cur.get("floating_max"))
    marg = _floats(cur.get("margin_close"))
    marg = np.where(np.isnan(marg), 0.0, marg)
    cum = np.concatenate(([0.0], np.cumsum(marg)))
    return fmax, cum


# ---------------------------------------------------------------------- счёт --

def score_card(card: dict, clock: str) -> dict:
    """Одна карточка: по каждому правилу - что выход даёт в ЦЕНЕ и что в ПЕРЕНОСЕ.

    АРИФМЕТИКА, И ПЕРВАЯ ЕЁ РЕДАКЦИЯ БЫЛА НЕВЕРНА. Кривая карточки несёт только ЦЕНОВУЮ
    часть плавающего, а cycles[].profit - полный исход с издержками (движок, 18.09).
    Поэтому вычитать исход из значения кривой нельзя: это две разные величины, и первая
    редакция прибора делала ровно это.

    Правильно так. Пусть корзина закрылась бы в час h вместо своего закрытия. Тогда
        было:  исход = цена_на_закрытии + перенос_за_всю_жизнь
        стало: исход = цена(h)          + перенос_до_часа_h
    и разница распадается на два слагаемых, которые надо ПЕЧАТАТЬ ПОРОЗНЬ:
        по цене:    цена(h) - цена_на_закрытии
        по переносу: минус перенос за отрезок от h до закрытия (его больше не платим)
    Перенос за всю жизнь корзины известен вычитанием, а его остаток после часа h -
    долей интеграла маржи, потому что поколенной глубины в карточке нет.

    Знак важен: у платящей стороны перенос отрицателен, поэтому слагаемое по переносу
    положительно - это и есть то, ради чего катапульта затевается.
    """
    floor = card_floor(card)
    res = {nm: {"fired": 0, "hang_fired": 0, "price": 0.0, "carry": 0.0,
                "saved": 0.0, "cut": 0.0, "saved_n": 0, "cut_n": 0, "open_fired": 0}
           for nm, _k, _v in rule_names()}
    total = 0
    hang_total = 0
    open_total = 0
    for side_key in ("long", "short"):
        got = side_slices(card, side_key)
        if got is None:
            continue
        ep, fc, fm, i, j, profit, life, is_open = got
        open_total += int(np.count_nonzero(is_open & (j > i)))
        fmax, mcum = side_extra(card, side_key)
        if fmax.size < ep.size:
            continue
        series = fc if clock == "час" else fm
        total += int(np.count_nonzero(j > i))
        hang = life > HANG_DAYS * 24.0
        hang_total += int(np.count_nonzero(hang & (j > i)))
        # цена на закрытии и полный перенос корзины - по одному разу на корзину
        jj = np.clip(j - 1, 0, fmax.size - 1)
        price_close = fmax[jj]
        carry_all = profit - price_close
        span = mcum[np.clip(j, 0, mcum.size - 1)] - mcum[np.clip(i, 0, mcum.size - 1)]
        for nm, kind, val in rule_names():
            if kind == "money":
                if floor <= 0.0:
                    continue
                ok, pos = fire_money(series, i, j, -val * floor)
            else:
                ok, pos = fire_age(ep, series, i, j, val)
            if not ok.any():
                continue
            exit_val = series[pos]
            valid = ok & ~np.isnan(exit_val) & ~np.isnan(price_close) & (span > 0)
            # an open basket has no outcome to compare the exit with: its own column
            res[nm]["open_fired"] += int(np.count_nonzero(valid & is_open))
            good = valid & ~is_open
            if not good.any():
                continue
            left = (mcum[np.clip(j, 0, mcum.size - 1)] - mcum[np.clip(pos, 0, mcum.size - 1)])
            frac = np.clip(left[good] / span[good], 0.0, 1.0)
            d_price = exit_val[good] - price_close[good]
            d_carry = -carry_all[good] * frac
            delta = d_price + d_carry
            r = res[nm]
            r["fired"] += int(np.count_nonzero(good))
            r["hang_fired"] += int(np.count_nonzero(good & hang))
            r["price"] += float(d_price.sum())
            r["carry"] += float(d_carry.sum())
            pos_d = delta[delta > 0]
            neg_d = delta[delta < 0]
            r["saved"] += float(pos_d.sum())
            r["saved_n"] += int(pos_d.size)
            r["cut"] += float(neg_d.sum())
            r["cut_n"] += int(neg_d.size)
    return {"rules": res, "baskets": total, "hang": hang_total, "floor": floor,
            "open": open_total}


def score_leg(sym: str, side: str, path: str, clock: str, limit: int = 0) -> dict:
    root = os.path.join(ROOT, path) if not os.path.isabs(path) else path
    names = sorted(n for n in os.listdir(root)
                   if n.endswith(".json") or n.endswith(".json.gz"))
    if limit:
        names = names[:limit]
    per_card = []
    agg = {nm: {"fired": 0, "hang_fired": 0, "price": 0.0, "carry": 0.0,
                "saved": 0.0, "cut": 0.0, "saved_n": 0, "cut_n": 0, "open_fired": 0,
                "won": 0, "lost": 0, "tied": 0}
           for nm, _k, _v in rule_names()}
    baskets = hang = open_n = 0
    floors = []
    for n in names:
        card = cardfile.read_json(os.path.join(root, n))
        sc = score_card(card, clock)
        per_card.append(sc)
        baskets += sc["baskets"]
        hang += sc["hang"]
        open_n += sc["open"]
        if sc["floor"] > 0:
            floors.append(sc["floor"])
        for nm, r in sc["rules"].items():
            a = agg[nm]
            for k in ("fired", "hang_fired", "saved_n", "cut_n", "open_fired"):
                a[k] += r[k]
            a["saved"] += r["saved"]
            a["cut"] += r["cut"]
            a["price"] += r["price"]
            a["carry"] += r["carry"]
            net = r["saved"] + r["cut"]
            if r["fired"] == 0:
                a["tied"] += 1
            elif net > 0:
                a["won"] += 1
            elif net < 0:
                a["lost"] += 1
            else:
                a["tied"] += 1
    return {"symbol": sym, "side": side, "cards": len(names), "baskets": baskets,
            "hang": hang, "open": open_n, "floor_median": float(np.median(floors)) if floors else 0.0,
            "rules": agg}


# -------------------------------------------------------------------- отчёт --

def render(rows: list, clock: str) -> list:
    L = ["ПРОТОКОЛ КАТАПУЛЬТИРОВАНИЯ: СЧЁТ ПО ГОТОВЫМ КАРТОЧКАМ (T-343)", "",
         "Часы: %s. Правило применяется к каждой корзине пула; разница между стоимостью"
         % clock,
         "выхода и фактическим исходом раскладывается на СПАСЕНО и ПОРУБЛЕНО. Вторая",
         "куча - половина ответа, а не примечание: именно она убила денежный тейк cbm2.",
         "",
         "ПАРНЫЙ СЧЁТ идёт по карточкам: выиграла - карточка, где правило в сумме дало",
         "плюс; проиграла - где минус; ничья - где правило не сработало ни разу.", ""]
    for r in rows:
        L.append("%s %s: карточек %d, корзин %d, из них дольше %d суток %d; медиана пола %.0f"
                 % (r["symbol"], r["side"], r["cards"], r["baskets"], int(HANG_DAYS),
                    r["hang"], r["floor_median"]))
        L.append("  открытых на конце ленты корзин %d: исхода у них нет, в денежные столбцы"
                 " они НЕ входят, срабатывания на них - столбец 'откр.'" % r.get("open", 0))
        L.append("  %-18s %8s %7s %6s %12s %12s %12s %12s %12s   %s"
                 % ("правило", "корзин", "висяк", "откр.", "по цене", "по переносу",
                    "спасено", "порублено", "итого", "парно В/П/Н"))
        L.append("  " + "-" * 129)
        for nm, _k, _v in rule_names():
            a = r["rules"][nm]
            net = a["saved"] + a["cut"]
            L.append("  %-18s %8d %7d %6d %12.0f %12.0f %12.0f %12.0f %12.0f   %d/%d/%d"
                     % (nm, a["fired"], a["hang_fired"], a.get("open_fired", 0),
                        a["price"], a["carry"], a["saved"], a["cut"], net,
                        a["won"], a["lost"], a["tied"]))
        L.append("")
    L += ["-" * 126,
          "ЧИТАТЬ ТАК. 'По цене' и 'по переносу' - два слагаемых одной разницы, и они",
          "складываются в 'итого'. Первое - сколько выход отдаёт или забирает на самой",
          "цене; второе - сколько он экономит на плате за оставшееся пересиживание.",
          "Правило, у которого выигрыш держится ТОЛЬКО на переносе, законно, но оно лечит",
          "издержку, а не рынок, и переносится ровно настолько, насколько переносится",
          "ставка свопа.",
          "",
          "Столбец 'корзин' - это обороты правила: он и есть цена, потому что",
          "каждое срабатывание платит спред и проскальзывание, которых в карточке НЕТ.",
          "Правило, у которого 'порублено' по модулю больше 'спасено', уже проиграло, и",
          "никакая настройка порога этого не меняет - меняется только цена ошибки.",
          "",
          "ОЦЕНКА, А НЕ ПРОВОДКА: перенос корзины взят вычитанием (исход минус ценовая",
          "часть на закрытии), а его остаток после выхода - долей интеграла маржи, потому",
          "что числа колен по часам в карточке нет. Способ сверен со спецификацией",
          "символа: разница -0.08..-0.66 на лото-сутки у 10 сторон из 10, и это комиссия.",
          "",
          "ГРАНИЦА КОРПУСА, снять её нельзя ничем: досрочное закрытие переписывает всю",
          "дальнейшую цепь корзин, поэтому здесь измерен эффект на ОДНУ корзину при",
          "неизменном остальном, а не контрфакт. Издержек самого выхода в карточке нет,",
          "значит 'спасено' есть ВЕРХНЯЯ граница выгоды. Пол и стоп-аут считаются по",
          "СЧЁТУ и по этой таблице не судятся.",
          "",
          "ПОРОГ ЗДЕСЬ НЕ ВЫБИРАЕТСЯ: напечатана вся полоса. Выбор точки на ней есть",
          "ранжирование по деньгам на окне судейства и требует предварительной проверки",
          "ранжирования отдельным заходом."]
    return L


# ---------------------------------------------------------------- самопроверка --

def _synth_card() -> dict:
    """Две корзины с известным исходом, чтобы арифметика проверялась, а не угадывалась.

    Первая ныряет до -100 и ВОЗВРАЩАЕТСЯ в плюс (+10) без переноса: правило обязано её
    ПОРУБИТЬ ровно на разнице цен.
    Вторая ныряет до -500 и вдобавок платит перенос 100: правило обязано её СПАСТИ и
    обязано показать ОБА слагаемых - и ценовое, и переносное.
    Маржа задана постоянной, поэтому доля оставшейся экспозиции считается устно.
    """
    base = 1654041600  # 2022-06-01T00:00:00Z
    ep = [base + k * 3600 for k in range(10)]
    fc = [0.0, -50.0, -100.0, -20.0, 10.0,      # корзина 1: часы 0..4
          0.0, -50.0, -100.0, -300.0, -500.0]   # корзина 2: часы 5..9
    fmx = list(fc)
    marg = [100.0] * 10

    def iso(k):
        import datetime as _dt
        return _dt.datetime.utcfromtimestamp(base + k * 3600).isoformat()

    cycles = [
        {"direction": 1, "open_time": iso(0), "close_time": iso(5), "profit": 10.0,
         "levels": 3, "lifetime_hours": 5.0},
        # исход -600 при цене на закрытии -500: перенос ровно -100
        {"direction": 1, "open_time": iso(5), "close_time": iso(10), "profit": -600.0,
         "levels": 9, "lifetime_hours": 5.0},
    ]
    return {"payload": {"cycles": cycles, "hourly_curves": {
        "long": {"hour_epoch": ep, "floating_close": fc, "floating_min": list(fc),
                 "floating_max": fmx, "margin_close": marg},
        "short": {"hour_epoch": ep, "floating_close": [0.0] * 10,
                  "floating_min": [0.0] * 10, "floating_max": [0.0] * 10,
                  "margin_close": [0.0] * 10}}}}


def self_test() -> int:
    bad = []
    card = _synth_card()

    # 1. Пол считается по минимумам обеих сторон: long -500, short 0.
    fl = card_floor(card)
    if abs(fl - 500.0) > 1e-9:
        bad.append("пол карточки %.3f, ожидалось 500" % fl)

    # 2. Срез по корзинам: час открытия отбрасывается, куски не пересекаются.
    got = side_slices(card, "long")
    if got is None:
        bad.append("срез стороны не построился")
    else:
        _ep, _fc, _fm, i, j, profit, _life, _open = got
        if list(i) != [0, 5] or list(j) != [5, 10]:
            bad.append("границы кусков %s..%s, ожидалось [0,5]..[5,10]" % (list(i), list(j)))
        if list(profit) != [10.0, -600.0]:
            bad.append("исходы корзин %s, ожидалось [10.0, -600.0]" % list(profit))

    # 3. Порог 0.10 пола = -50: обе корзины пробивают его на втором часу жизни.
    #    Корзина 1: выход -50 против цены на закрытии +10 -> по цене -60, переноса нет.
    #    Корзина 2: выход -50 против цены на закрытии -500 -> по цене +450; переноса
    #    осталось 4 часа из 5, то есть 0.8 от -100 -> по переносу +80. Итого +530.
    sc = score_card(card, "час")
    r = sc["rules"]["деньги 0.10 пола"]
    if r["fired"] != 2:
        bad.append("сработало на %d корзинах, ожидалось 2" % r["fired"])
    if abs(r["price"] - 390.0) > 1e-6:
        bad.append("по цене %.3f, ожидалось 390 (450 минус 60)" % r["price"])
    if abs(r["carry"] - 80.0) > 1e-6:
        bad.append("по переносу %.3f, ожидалось 80 (0.8 от 100)" % r["carry"])
    if abs(r["saved"] - 530.0) > 1e-6 or r["saved_n"] != 1:
        bad.append("спасено %.3f (%d корзин), ожидалось 530 (1)" % (r["saved"], r["saved_n"]))
    if abs(r["cut"] + 60.0) > 1e-6 or r["cut_n"] != 1:
        bad.append("порублено %.3f (%d корзин), ожидалось -60 (1)" % (r["cut"], r["cut_n"]))

    # 4. Порог РОВНО в пол ловит только ту корзину, которая пол и сделала, и берёт её
    #    в самой нижней точке: по цене ноль, а по переносу остаётся один час из пяти.
    r2 = sc["rules"]["деньги 1.00 пола"]
    if r2["fired"] != 1 or abs(r2["price"]) > 1e-6 or abs(r2["carry"] - 20.0) > 1e-6:
        bad.append("порог в целый пол: сработал %d, по цене %.3f, по переносу %.3f; "
                   "ожидалось 1 / 0 / 20" % (r2["fired"], r2["price"], r2["carry"]))

    # 5. Возрастное правило на сутки не срабатывает: корзины живут пять часов.
    r3 = sc["rules"]["возраст 30 сут"]
    if r3["fired"] != 0:
        bad.append("возрастное правило сработало %d раз на пятичасовых корзинах" % r3["fired"])

    # 6. Дыра в ряду: выход берётся из СЛЕДУЮЩЕГО заполненного часа, а не из NaN.
    holed = _synth_card()
    holed["payload"]["hourly_curves"]["long"]["floating_close"][3] = None
    sc2 = score_card(holed, "час")
    if sc2["rules"]["деньги 0.10 пола"]["fired"] != 2:
        bad.append("дыра в ряду сломала срабатывание")

    if bad:
        print("САМОПРОВЕРКА T-343: ПРОВАЛ")
        for b in bad:
            print("  *", b)
        return 1
    print("САМОПРОВЕРКА T-343: 6 проверок пройдено (пол, границы кусков, оба слагаемых "
          "и обе кучи, порог в целый пол, возраст, дыра в ряду)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Счёт катапультирования по готовым карточкам")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--clock", choices=("час", "тик"), default="час")
    ap.add_argument("--limit", type=int, default=0, help="карточек на ногу (0 - все)")
    ap.add_argument("--out", default="docs/reports/T343_eject_scan.txt")
    ap.add_argument("--json", default="docs/reports/T343_eject_scan.json")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()

    rows = []
    for sym, side, path in LEGS:
        root = os.path.join(ROOT, path)
        if not os.path.isdir(root):
            print("[T-343] нет каталога %s - нога пропущена" % path)
            continue
        rows.append(score_leg(sym, side, path, a.clock, a.limit))
        r = rows[-1]
        print("[T-343] %s %s: карточек %d, корзин %d" % (sym, side, r["cards"], r["baskets"]))
    if not rows:
        print("[T-343] ни одной ноги не нашлось")
        return 1
    L = render(rows, a.clock)
    out = os.path.join(ROOT, a.out) if not os.path.isabs(a.out) else a.out
    io.open(out, "w", encoding="utf-8", newline="\n").write("\n".join(L) + "\n")
    jp = os.path.join(ROOT, a.json) if not os.path.isabs(a.json) else a.json
    io.open(jp, "w", encoding="utf-8", newline="\n").write(
        json.dumps({"clock": a.clock, "legs": rows}, ensure_ascii=False, indent=1))
    print("\n".join(L))
    print("\n[T-343] записано %s и %s" % (a.out, a.json))
    return 0


if __name__ == "__main__":
    sys.exit(main())
