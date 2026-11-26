# -*- coding: utf-8 -*-
"""T-382: СОБЫТИЙНЫЙ КАЛЕНДАРЬ ПРОТИВ ФАТАЛЬНОСТИ КОРЗИНЫ, ПАРНЫМ ПОДБОРОМ.

ЗАКАЗ ОПЕРАТОРА 20.09: "или окажется таковой у тикера, или окажется событиями
после заседания ФРС, ролловера, новогодних праздников, новости и слухи и т.д.
Давай эту тему выскребем до дна".

КАЛЕНДАРЬ НЕ ДОБЫВАЕТСЯ - ОН УЖЕ ПОСТРОЕН. python_bridge/news_windows.py несёт
выверенные даты заседаний FOMC / BOE / BOJ / ECB / BOC / SNB / RBA, правило NFP
и карту SYMBOL_BANKS (какой символ каким банком меряется). T-205 сделал на этом
таблицу опасных дней (docs/reports/T205_news_matrix.txt) и приколотил к ней два
приёма, которые здесь ВОСПРОИЗВОДЯТСЯ БЕЗ ИЗМЕНЕНИЙ:

  * ПРИЧИННОЕ ОКНО ФИКСИРОВАНО ЗАРАНЕЕ - дни 0, +1, +2 от ближайшего события.
    Подбирать смещение по исходу нельзя: первая редакция таблицы T-205 честно
    объявила эффектом день -7 и была за это переписана;
  * НУЛЕВОЙ КОНТРОЛЬ ДО СОБЫТИЯ - дни -7..-1, где причинно ничего быть не может.

ЧЕМ ЭТА ЗАДАЧА ОТЛИЧАЕТСЯ ОТ T-205. T-205 мерил СВИНГИ ЦЕНЫ, здесь меряется
СУДЬБА КОРЗИНЫ. Это разные величины: совпадение знаков было бы приятно, но
несовпадение не есть противоречие, и выдавать одно за другое нельзя.

КОНСТРУКЦИЯ - ПАРНЫЙ ПОДБОР, и она обязательна. Без пар мы переоткроем
"глубокие корзины хуже" (T-368: условная вероятность уйти глубже растёт с
глубиной 0.28 -> 0.72). Поэтому каждой ФАТАЛЬНОЙ корзине подбирается
НЕФАТАЛЬНАЯ той же глубины, той же стороны, того же символа И ТОЙ ЖЕ КАРТОЧКИ
(один конфиг, одна кампания, одна лента). Карточка в ключе - не педантизм:
T-366 показал, что смерти сгруппированы по кампаниям (xau_news_pause 11,
side_lot 8, xau_seasonal 6), и подбор поперёк кампаний сравнил бы кампании.

ОПРЕДЕЛЕНИЕ ФАТАЛЬНОЙ ДАНО ДО СЧЁТА И НЕ МЕНЯЕТСЯ: корзина, ПРОЖИВШАЯ СВЫШЕ
720 ЧАСОВ. Из трёх разрешённых вариантов выбран именно он, и вот почему два
других здесь не годятся:
  * "не закрыта на конец окна" механически привязана к дате рождения (такая
    корзина рождается в конце окна ВСЕГДА) - для календарного признака это
    встроенный артефакт, а не мера;
  * "предшествовавшая стоп-ауту" даёт 45 наблюдений на весь архив (T-366), и
    они сгруппированы по трём кампаниям - на календарь этого не хватит.
ПРАВАЯ ЦЕНЗУРА при таком определении обязана быть снята явно: корзина,
рождённая позже чем за 720 ч до конца своего окна, ФИЗИЧЕСКИ не может стать
фатальной, поэтому она выбрасывается целиком - и из случаев, и из контролей.
Это структурное правило, а не отбор по исходу.

НУЛЬ СТРОИТСЯ СДВИГОМ КАЛЕНДАРЯ, а не монетой. Монета для признаков-сумм уже
оказалась неверным эталоном (перестановочный нуль кассы 82.8%, а не 50%).
Здесь нуль честнее и дешевле: сдвинуть ВСЕ даты событий на k дней, k кратно
СЕМИ (чтобы дни недели остались на месте и мерилось именно выравнивание по
дате, а не будни), и пересчитать ту же парную статистику. Реальное число
сравнивается с распределением 56 сдвинутых.

  python -X utf8 scripts/t382_event_calendar.py --self-test
  python -X utf8 scripts/t382_event_calendar.py --per-dir 2 --out-stem T382_mini
  python -X utf8 scripts/t382_event_calendar.py --per-dir 8
"""
from __future__ import annotations

import argparse
import collections
import io
import json
import os
import random
import sys
import time
from datetime import date, datetime

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from python_bridge import news_windows                    # noqa: E402
from python_bridge.catalog import cardfile                # noqa: E402

CAT = os.path.join(ROOT, "run_catalog")
REPORTS = os.path.join(ROOT, "docs", "reports")

FATAL_HOURS = 720.0          # определение фатальной, дано до счёта
SPAN = 7                     # ширина профиля T-205
CAUSAL = (0, 1, 2)           # причинное окно T-205, НЕ подбирается
PRE = (-7, -6, -5, -4, -3, -2, -1)   # нулевой контроль T-205
SHIFT_STEP = 7               # сдвиги кратны неделе: будни остаются на месте
SHIFT_MIN_W, SHIFT_MAX_W = 3, 52     # |k| от 21 до 364 дней
# СДВИГ, ЛЁГШИЙ ОБРАТНО НА СЕБЯ, - НЕ НУЛЬ, А КОПИЯ СИГНАЛА. Поймано
# самопроверкой 20.09: в подсунутом сигнале (лечение = причинное окно, исход
# сделан детерминированным) 73 процента сдвигов, кратных неделе, вернули долю
# 1.000, то есть "нуль" воспроизвёл подделку. Причина структурная: заседания
# идут раз в шесть недель, NFP раз в месяц, и сдвиг на 28, 42, 84 дня кладёт
# календарь почти сам на себя. Поэтому каждый сдвиг проверяется на СОВПАДЕНИЕ
# с настоящим окном (мера Жаккара) и при перекрытии выше порога выбрасывается.
# Порог НЕ назначается числом, а СЧИТАЕТСЯ из ширины самих признаков: при
# независимости доля Жаккара равна pa*pb/(pa+pb-pa*pb). Сдвиг берётся в нуль
# только если наблюдаемое совпадение не превышает ожидаемое больше чем в
# JACCARD_TOL раз. Так порог сам подстраивается под ширину окна (у отдельного
# банка p около 0.05, у объединения 0.21), а магического числа в коде нет.
JACCARD_TOL = 1.15


# --------------------------------------------------------------------------
# КАЛЕНДАРЬ
# --------------------------------------------------------------------------
def calendars_for(symbol: str) -> dict:
    """{имя: (дни события datetime64[D], валидное начало, валидный конец)}.

    ГРАНИЦА ПОКРЫТИЯ СПРАШИВАЕТСЯ У МОДУЛЯ ПО ИМЕНИ, а не перечисляется: у
    BOJ она 2026-08-01, у RBA 2026-01-01, у SNB 2026-07-01. За границей
    календарь НЕ "без событий" - он НЕИЗВЕСТЕН, и корзина оттуда выбрасывается,
    а не зачисляется в фон (ровно та ошибка, от которой предостерегает шапка
    news_windows.py).
    """
    want = list(news_windows.SYMBOL_BANKS.get(symbol, ("FOMC",))) + ["NFP"]
    out = {}
    for name in want:
        if name == "NFP":
            days = [np.datetime64(d) for d in news_windows.nfp_dates(2021, 2027)]
            end = news_windows.FOMC_COVERAGE_END       # правило-то вечное, но
            # честный конец берём как у ФРС: дальше NFP считать можно, однако
            # сравнивать с банковскими календарями надо на одном отрезке.
        else:
            dates = news_windows.BANK_DATES.get(name)
            if dates is None:
                continue
            days = [np.datetime64(d) for d in dates]
            end = getattr(news_windows, name + "_COVERAGE_END", None)
            if end is None:
                continue
        ev = np.sort(np.array(days, dtype="datetime64[D]").astype(np.int64))
        # валидное начало: за SPAN дней до первого события календаря, иначе
        # корзина из "до начала списка" получит фон по незнанию
        start = int(ev[0]) - SPAN
        stop = int(np.datetime64(end.isoformat(), "D").astype(np.int64))
        out[name] = (ev, start, stop)
    return out


def shifted(ev: np.ndarray, v0: int, v1: int, sh: int) -> np.ndarray:
    """КРУГОВОЙ сдвиг календаря внутри его же отрезка годности.

    Обычный сдвиг тащил бы за собой и границы годности, а с ними - состав
    корзин: при сдвиге на год из счёта выпадал бы целый год ленты, и доли
    разных сдвигов стали бы несравнимы. Круговой сдвиг сохраняет И число
    событий, И плотность, И состав корзин; ломается только выравнивание,
    ради чего нуль и строится. Шов один - на краю отрезка.
    """
    if not sh:
        return ev
    span = v1 - v0 + 1
    if span <= 1:
        return ev
    return np.sort(v0 + (ev - v0 + sh) % span)


def day_offsets(days: np.ndarray, event_days: np.ndarray) -> np.ndarray:
    """Знаковое смещение (в днях) до БЛИЖАЙШЕГО события; вне +-SPAN -> SPAN+1.

    Правило то же, что в scripts/news_profile.day_offsets, включая разрешение
    НИЧЬИ: там события перебираются по возрастанию и заменяют текущее только
    при СТРОГО меньшем модуле, то есть равноудалённая пара достаётся РАННЕМУ
    событию (смещение положительное). Здесь то же самое сделано через
    searchsorted, потому что цикл по событиям на 56 сдвигах x 19 символов x 8
    календарей стоил минут, а прибор зовут в цикле.
    """
    d = (days if days.dtype == np.int64
         else days.astype("datetime64[D]").astype(np.int64))
    ev = np.sort(event_days if event_days.dtype == np.int64
                 else event_days.astype("datetime64[D]").astype(np.int64))
    out = np.full(len(d), SPAN + 1, dtype=np.int64)
    if len(d) == 0 or len(ev) == 0:
        return out
    i = np.searchsorted(ev, d, side="left")
    lo = np.clip(i - 1, 0, len(ev) - 1)
    hi = np.clip(i, 0, len(ev) - 1)
    d_lo, d_hi = d - ev[lo], d - ev[hi]          # d_lo >= 0 >= d_hi обычно
    take_lo = np.abs(d_lo) <= np.abs(d_hi)       # ничья -> раннее событие
    off = np.where(take_lo, d_lo, d_hi)
    near = np.abs(off) <= SPAN
    out[near] = off[near]
    return out


def in_set(off: np.ndarray, wanted) -> np.ndarray:
    m = np.zeros(len(off), dtype=bool)
    for w in wanted:
        m |= (off == w)
    return m


# --------------------------------------------------------------------------
# СБОР ПАР ИЗ КАРТОЧЕК
# --------------------------------------------------------------------------
def cycles_of(card: dict) -> list:
    tr = ((card.get("test_runs") or [{}])[0]) or {}
    pay = card.get("payload") or {}
    return (card.get("cycles") or pay.get("cycles") or tr.get("cycles") or [])


def period_of(card: dict):
    tr = ((card.get("test_runs") or [{}])[0]) or {}
    pay = card.get("payload") or {}
    per = tr.get("period") or pay.get("period")
    if per and len(per) == 2 and per[0] and per[1]:
        return str(per[0]), str(per[1])
    if pay.get("date_from") and pay.get("date_to"):
        return str(pay["date_from"]), str(pay["date_to"])
    return None


def symbol_of(card: dict) -> str:
    pay = card.get("payload") or {}
    return str(card.get("symbol") or pay.get("symbol") or "?")


def _ts(s) -> "np.datetime64 | None":
    if not s:
        return None
    try:
        return np.datetime64(str(s)[:19])
    except Exception:                                   # noqa: BLE001
        return None


class Bulk:
    """Все корзины в компактном виде - ради РУКИ D, где глубина не условие.

    Парный подбор по глубине (основная конструкция задачи) закрывает ровно тот
    канал, о котором говорил оператор: "событие открывает лестницу глубоко".
    Сравнивая корзины ОДНОЙ глубины, мы этот канал обусловливаем прочь, и
    "признака нет" читалось бы шире, чем измерено. Поэтому рядом держится
    вторая постановка: страта только (карточка, сторона), лечение - рождение в
    причинном окне, исход - глубина И фатальность. Для неё нужен день рождения
    КАЖДОЙ корзины, поэтому они складываются сюда: int32-день, int16-глубина,
    флаг, номер символа и номер страты. Девять миллионов корзин это ~90 МБ.
    """

    def __init__(self):
        self.chunks = []
        self.cur = ([], [], [], [], [])
        self.strata_ix = {}
        self.sym_ix = {}

    def add(self, day: int, depth: int, fatal: bool, sym: str, skey) -> None:
        si = self.sym_ix.setdefault(sym, len(self.sym_ix))
        st = self.strata_ix.setdefault(skey, len(self.strata_ix))
        c = self.cur
        c[0].append(day); c[1].append(depth); c[2].append(fatal)
        c[3].append(si); c[4].append(st)

    def flush(self) -> None:
        if not self.cur[0]:
            return
        self.chunks.append((np.array(self.cur[0], dtype=np.int32),
                            np.array(self.cur[1], dtype=np.int16),
                            np.array(self.cur[2], dtype=bool),
                            np.array(self.cur[3], dtype=np.int16),
                            np.array(self.cur[4], dtype=np.int32)))
        self.cur = ([], [], [], [], [])

    def arrays(self) -> dict:
        self.flush()
        if not self.chunks:
            return {}
        cat = [np.concatenate([c[i] for c in self.chunks]) for i in range(5)]
        syms = [s for s, _ in sorted(self.sym_ix.items(), key=lambda kv: kv[1])]
        return {"day": cat[0], "depth": cat[1], "fatal": cat[2],
                "sym_id": cat[3], "stratum": cat[4], "sym_list": syms,
                "n_strata": len(self.strata_ix)}


def fill_strata(card: dict, strata: dict, match: str, card_key: str,
                stat, bulk: "Bulk | None" = None) -> None:
    """Разложить корзины ОДНОЙ карточки по стратам (символ, сторона, глубина).

    Ключ страты несёт КАРТОЧКУ при match="card" (один конфиг, одна кампания,
    одна лента) и только кампанию при match="campaign". Цензура справа
    снимается здесь, до разбиения, и попадает отдельной строкой в покрытие.
    """
    per = period_of(card)
    cy = cycles_of(card)
    if not per or not cy:
        return
    t1 = _ts(per[1])
    if t1 is None:
        return
    cut = t1 - np.timedelta64(int(FATAL_HOURS * 3600), "s")
    sym = symbol_of(card)
    for c in cy:
        stat["cycles"] += 1
        ot = _ts(c.get("open_time"))
        if ot is None:
            stat["no_time"] += 1
            continue
        if ot > cut:
            stat["censored"] += 1                        # цензура справа
            continue
        lh = c.get("lifetime_hours")
        et = _ts(c.get("close_time"))
        if lh is None:
            lh = (t1 - ot).astype("timedelta64[s]").astype(np.int64) / 3600.0
        lh = float(lh)
        if et is None:
            et = ot + np.timedelta64(int(lh * 3600), "s")
        fatal = lh > FATAL_HOURS
        stat["fatal" if fatal else "alive"] += 1
        side = int(c.get("direction") or 0)
        depth = int(c.get("levels") or 0)
        key = (card_key if match == "card" else "", sym, side, depth)
        strata.setdefault(key, ([], []))[1 if fatal else 0].append((ot, et))
        if bulk is not None:
            bulk.add(int(ot.astype("datetime64[D]").astype(np.int64)),
                     depth, fatal, sym, (card_key, side))


def pairs_from_strata(strata: dict, rng: random.Random, stat) -> list:
    """Пары (случай, контроль) внутри страты, подбор БЕЗ ВОЗВРАТА."""
    out = []
    for (_k, sym, side, depth), (ctrl, case) in strata.items():
        if not case:
            continue
        if not ctrl:
            stat["unmatched"] += len(case)
            continue
        pool = list(ctrl)
        rng.shuffle(pool)
        for i, (fo, fe) in enumerate(case):
            if i >= len(pool):
                stat["unmatched"] += len(case) - i
                break                                    # без возврата
            co, ce = pool[i]
            out.append((sym, depth, side, fo, fe, co, ce))
            stat["matched"] += 1
    return out


def pairs_from_card(card: dict, rng: random.Random, match: str = "card",
                    card_key: str = "") -> list:
    """Пары из ОДНОЙ карточки - форма, которой пользуется самопроверка."""
    strata, stat = {}, collections.Counter()
    fill_strata(card, strata, match, card_key, stat)
    return pairs_from_strata(strata, rng, stat)


def sample_paths(per_dir: int, seed: int, limit: int = 0) -> list:
    """До per_dir карточек из КАЖДОЙ папки каталога, отбор сеяным ГСЧ.

    Почему по папкам, а не равномерно по файлам: кампании крайне неравны по
    размеру (V9_GBPJPY_CONS несёт 2629 карточек), и равномерный отбор отдал бы
    корпус трём кампаниям и одному окну. Правило отбора СТРУКТУРНОЕ и объявлено
    заранее - оно не смотрит ни на один исход.
    """
    rng = random.Random(seed)
    by_dir = collections.defaultdict(list)
    for dp, _dn, fns in os.walk(CAT):
        for f in fns:
            if f.endswith(".json") or f.endswith(".json.gz"):
                by_dir[dp].append(os.path.join(dp, f))
    paths = []
    for dp in sorted(by_dir):
        fs = sorted(by_dir[dp])
        rng.shuffle(fs)
        paths.extend(fs[:per_dir] if per_dir > 0 else fs)
    if limit and limit < len(paths):
        # РЕЖЕМ ПОСЛЕ ПЕРЕМЕШИВАНИЯ, а не по алфавиту: срез отсортированного
        # списка отдал бы весь мини-прогон первым двум десяткам кампаний, что
        # и случилось на первом мини 20.09 (26 кампаний из 2644).
        rng.shuffle(paths)
        paths = paths[:limit]
    paths.sort()
    return paths


def harvest(paths: list, seed: int = 11, progress_every: int = 4000,
            quiet: bool = False) -> dict:
    """Обход ПАПКА ЗА ПАПКОЙ; обе стратификации строятся за ОДНО чтение.

    Две руки подбора сразу, потому что диск читается один раз, а вопрос
    "не держится ли вывод на том, что пара берётся из той же карточки"
    иначе стоил бы второго обхода архива:
      * card     - пара из ТОЙ ЖЕ карточки (основная; конфиг и кампания
                   зафиксированы вместе с символом, стороной и глубиной);
      * campaign - пара из любой карточки ТОЙ ЖЕ кампании (пар больше,
                   но конфиг уже не зафиксирован).
    """
    rng = random.Random(seed)
    t0 = time.time()
    rows = {"card": [], "campaign": []}
    stat = {"card": collections.Counter(), "campaign": collections.Counter()}
    read, broken, no_cy = 0, 0, 0
    syms, dirs, periods = collections.Counter(), collections.Counter(), collections.Counter()
    bulk = Bulk()
    by_dir = collections.OrderedDict()
    for p in paths:
        by_dir.setdefault(os.path.dirname(p), []).append(p)
    done = 0
    for dp, group in by_dir.items():
        strata = {"card": {}, "campaign": {}}
        for p in group:
            try:
                card = cardfile.read_json(p)
            except Exception:                            # noqa: BLE001
                broken += 1
                continue
            read += 1
            if not isinstance(card, dict) or not cycles_of(card):
                no_cy += 1
                continue
            per = period_of(card)
            if per:
                periods[per] += 1
            syms[symbol_of(card)] += 1
            dirs[os.path.basename(dp)] += 1
            key = os.path.relpath(p, CAT)
            for m in ("card", "campaign"):
                fill_strata(card, strata[m], m, key, stat[m],
                            bulk=bulk if m == "card" else None)
        for m in ("card", "campaign"):
            rows[m].extend(pairs_from_strata(strata[m], random.Random(seed + len(rows[m])), stat[m]))
        bulk.flush()
        done += len(group)
        if not quiet and progress_every and done % progress_every < len(group):
            print("[t382] %d/%d карточек, пар %d, сек %.0f"
                  % (done, len(paths), len(rows["card"]), time.time() - t0), flush=True)
    out = {"rows": rows["card"], "rows_campaign": rows["campaign"],
           "bulk": bulk.arrays(),
           "read": read, "broken": broken, "no_cycles": no_cy,
           "symbols": syms, "dirs": dirs, "periods": periods,
           "seconds": time.time() - t0, "asked": len(paths)}
    for m in ("card", "campaign"):
        s = stat[m]
        pref = "" if m == "card" else "camp_"
        out.update({pref + "cycles": s["cycles"], pref + "censored": s["censored"],
                    pref + "fatal": s["fatal"], pref + "alive": s["alive"],
                    pref + "matched": s["matched"], pref + "unmatched": s["unmatched"],
                    pref + "no_time": s["no_time"]})
    return out


# --------------------------------------------------------------------------
# ПАРНЫЙ СЧЁТ
# --------------------------------------------------------------------------
def paired_counts(f_case: np.ndarray, f_ctrl: np.ndarray, keep: np.ndarray) -> dict:
    """Счёт пар: выиграла (признак у случая, нет у контроля), проиграла, ничья."""
    fc, fk = f_case[keep], f_ctrl[keep]
    win = int((fc & ~fk).sum())
    loss = int((~fc & fk).sum())
    tie = int(len(fc) - win - loss)
    disc = win + loss
    return {"pairs": int(len(fc)), "win": win, "loss": loss, "tie": tie,
            "disc": disc, "share": (win / disc) if disc else float("nan"),
            "prev_case": float(fc.mean()) if len(fc) else float("nan"),
            "prev_ctrl": float(fk.mean()) if len(fk) else float("nan")}


def feature(times: np.ndarray, sym_ids: np.ndarray, sym_list: list,
            cals: dict, window, shift_days: int = 0,
            only: "str | None" = None) -> tuple:
    """(признак, применимость) для массива меток времени.

    Признак: метка попала в `window` (дни от ближайшего события) хотя бы по
    одному календарю символа. Применимость: ВСЕ учитываемые календари символа
    покрывают эту дату; иначе корзина выбрасывается, а не зачисляется в фон.
    """
    days = times.astype("datetime64[D]").astype(np.int64)
    flag = np.zeros(len(times), dtype=bool)
    ok = np.zeros(len(times), dtype=bool)
    sh = int(shift_days)
    for sid, sym in enumerate(sym_list):
        m = sym_ids == sid
        if not m.any():
            continue
        cal = cals.get(sym) or {}
        names = [n for n in cal if (only is None or n == only)]
        if not names:
            continue
        d = days[m]
        sub_ok = np.ones(len(d), dtype=bool)
        sub_fl = np.zeros(len(d), dtype=bool)
        for n in names:
            ev, v0, v1 = cal[n]
            sub_ok &= (d >= v0) & (d <= v1)      # годность НЕ сдвигается
            sub_fl |= in_set(day_offsets(d, shifted(ev, v0, v1, sh)), window)
        flag[m] = sub_fl
        ok[m] = sub_ok
    return flag, ok


def resonant(a: np.ndarray, b: np.ndarray, tol: float = JACCARD_TOL) -> bool:
    """Лёг ли сдвинутый признак обратно на настоящий сильнее, чем по случаю."""
    u = int((a | b).sum())
    if not u:
        return False
    obs = int((a & b).sum()) / u
    pa, pb = float(a.mean()), float(b.mean())
    den = pa + pb - pa * pb
    if den <= 0:
        return False
    return obs > tol * (pa * pb / den)


def shift_null(times_case, times_ctrl, sym_ids, sym_list, cals, window,
               only=None, extra_keep=None) -> dict:
    """Распределение парной статистики при СДВИНУТОМ календаре.

    Сдвиг, чей признак лёг обратно на настоящий сильнее случайного,
    в нуль НЕ берётся - см. комментарий у константы.
    """
    f0c, _ = feature(times_case, sym_ids, sym_list, cals, window, 0, only)
    f0k, _ = feature(times_ctrl, sym_ids, sym_list, cals, window, 0, only)
    ref = np.concatenate([f0c, f0k])
    shares, dropped = [], 0
    for w in range(SHIFT_MIN_W, SHIFT_MAX_W + 1):
        for sgn in (-1, 1):
            k = sgn * w * SHIFT_STEP
            fc, okc = feature(times_case, sym_ids, sym_list, cals, window, k, only)
            fk, okk = feature(times_ctrl, sym_ids, sym_list, cals, window, k, only)
            if resonant(np.concatenate([fc, fk]), ref):
                dropped += 1
                continue
            keep = okc & okk
            if extra_keep is not None:
                keep = keep & extra_keep
            r = paired_counts(fc, fk, keep)
            if r["disc"]:
                shares.append(r["share"])
    out = _band(shares)
    out["dropped_resonant"] = dropped
    return out


def percentile_of(value: float, sample: list) -> float:
    a = np.array([x for x in (sample or []) if x == x], dtype=float)
    if not len(a) or value != value:
        return float("nan")
    return float(100.0 * (a < value).mean())


def _band(shares: list) -> dict:
    a = np.array([x for x in (shares or []) if x == x], dtype=float)
    if not len(a):
        return {"n": 0}
    return {"n": int(len(a)), "mean": float(a.mean()),
            "sd": float(a.std(ddof=1)) if len(a) > 1 else 0.0,
            "lo": float(np.percentile(a, 2.5)), "hi": float(np.percentile(a, 97.5)),
            "min": float(a.min()), "max": float(a.max()), "shares": a.tolist()}


# --------------------------------------------------------------------------
# АНАЛИЗ
# --------------------------------------------------------------------------
def analyse(rows: list) -> dict:
    sym_list = sorted({r[0] for r in rows})
    sidx = {s: i for i, s in enumerate(sym_list)}
    sym_ids = np.array([sidx[r[0]] for r in rows], dtype=np.int64)
    depth = np.array([r[1] for r in rows], dtype=np.int64)
    side = np.array([r[2] for r in rows], dtype=np.int64)
    f_open = np.array([r[3] for r in rows], dtype="datetime64[s]")
    f_end = np.array([r[4] for r in rows], dtype="datetime64[s]")
    c_open = np.array([r[5] for r in rows], dtype="datetime64[s]")
    c_end = np.array([r[6] for r in rows], dtype="datetime64[s]")
    cals = {s: calendars_for(s) for s in sym_list}

    res = {"n_pairs": len(rows), "symbols": sym_list,
           "depth_median": int(np.median(depth)) if len(depth) else 0,
           "side_buy": int((side > 0).sum()), "side_sell": int((side < 0).sum())}

    def one(tag, tcase, tctrl, window, only=None):
        fc, okc = feature(tcase, sym_ids, sym_list, cals, window, 0, only)
        fk, okk = feature(tctrl, sym_ids, sym_list, cals, window, 0, only)
        keep = okc & okk
        r = paired_counts(fc, fk, keep)
        r["null"] = shift_null(tcase, tctrl, sym_ids, sym_list, cals, window, only)
        r["pct_in_null"] = percentile_of(r["share"], r["null"].get("shares") or [])
        r["tag"] = tag
        return r

    res["birth_causal"] = one("рождение / окно 0..+2", f_open, c_open, CAUSAL)
    res["birth_pre"] = one("рождение / контроль -7..-1", f_open, c_open, PRE)
    res["death_causal"] = one("смерть / окно 0..+2", f_end, c_end, CAUSAL)
    res["death_pre"] = one("смерть / контроль -7..-1", f_end, c_end, PRE)

    # по календарям отдельно (рождение)
    per_cal = {}
    all_names = sorted({n for s in sym_list for n in cals[s]})
    for n in all_names:
        per_cal[n] = one("рождение / %s" % n, f_open, c_open, CAUSAL, only=n)
    res["per_calendar"] = per_cal

    # переносимость по годам (год РОЖДЕНИЯ фатальной корзины)
    years = f_open.astype("datetime64[Y]").astype(int) + 1970
    by_year = {}
    for y in sorted(set(years.tolist())):
        m = years == y
        if m.sum() < 30:
            by_year[int(y)] = {"pairs": int(m.sum()), "skip": "мало пар"}
            continue
        fc, okc = feature(f_open, sym_ids, sym_list, cals, CAUSAL)
        fk, okk = feature(c_open, sym_ids, sym_list, cals, CAUSAL)
        keep = okc & okk & m
        r = paired_counts(fc, fk, keep)
        r["null"] = shift_null(f_open, c_open, sym_ids, sym_list, cals, CAUSAL,
                               extra_keep=m)
        r["pct_in_null"] = percentile_of(r["share"], r["null"].get("shares") or [])
        by_year[int(y)] = r
    res["by_year"] = by_year

    # обе стороны разреза по времени: ранняя половина корпуса против поздней
    order = np.argsort(f_open.astype("int64"))
    half = np.zeros(len(rows), dtype=bool)
    half[order[: len(order) // 2]] = True
    halves = {}
    for name, m in (("ранняя половина", half), ("поздняя половина", ~half)):
        fc, okc = feature(f_open, sym_ids, sym_list, cals, CAUSAL)
        fk, okk = feature(c_open, sym_ids, sym_list, cals, CAUSAL)
        r = paired_counts(fc, fk, okc & okk & m)
        r["null"] = shift_null(f_open, c_open, sym_ids, sym_list, cals, CAUSAL,
                               extra_keep=m)
        r["pct_in_null"] = percentile_of(r["share"], r["null"].get("shares") or [])
        halves[name] = r
    res["halves"] = halves

    # РЕГУЛЯРНОСТИ (п.3 приёмки T-382): среда и ролловер. Нуль здесь другой -
    # сдвиги кратные неделе будни НЕ меняют, поэтому берутся повороты на 1..6
    # дней. Полный свод по часам и дням недели принадлежит T-380.
    def weekday(ts):
        return (ts.astype("datetime64[D]").astype("int64") + 4) % 7   # 0=Пн

    wd_c, wd_k = weekday(f_open), weekday(c_open)
    allk = np.ones(len(rows), dtype=bool)
    wed = paired_counts(wd_c == 2, wd_k == 2, allk)
    # нуль среды - ОСТАЛЬНЫЕ БУДНИ (Пн, Вт, Чт, Пт). Суббота и воскресенье в
    # нуль не входят: корзин там нет, доля выходит неопределённой.
    rot = []
    for target in (0, 1, 3, 4):
        rot.append(paired_counts(wd_c == target, wd_k == target, allk)["share"])
    wed["null"] = _band(rot)
    wed["pct_in_null"] = percentile_of(wed["share"], rot)
    wed["tag"] = "рождение в среду (тройной своп)"
    res["wednesday"] = wed

    hour_c = (f_open.astype("datetime64[s]").astype("int64") // 3600) % 24
    hour_k = (c_open.astype("datetime64[s]").astype("int64") // 3600) % 24
    roll = paired_counts((hour_c == 23) | (hour_c == 0), (hour_k == 23) | (hour_k == 0), allk)
    rot2 = []
    for k in range(1, 24):
        rot2.append(paired_counts(((hour_c + k) % 24 == 23) | ((hour_c + k) % 24 == 0),
                                  ((hour_k + k) % 24 == 23) | ((hour_k + k) % 24 == 0),
                                  allk)["share"])
    roll["null"] = _band(rot2)
    roll["pct_in_null"] = percentile_of(roll["share"], rot2)
    roll["tag"] = "рождение в час ролловера (23:00-00:59 сервера)"
    res["rollover"] = roll
    return res


# --------------------------------------------------------------------------
# ПЕЧАТЬ
# --------------------------------------------------------------------------
def _line(r: dict) -> str:
    n = r.get("null") or {}
    band = ("нуль %.3f [%.3f..%.3f] на %2d сдвигах"
            % (n.get("mean", float("nan")), n.get("min", float("nan")),
               n.get("max", float("nan")), n.get("n", 0))
            if n.get("n") else "нуль не построен          ")
    pct = r.get("pct_in_null")
    return ("%-40s пар %6d  признак у фат. %s / у пары %s  спорных %5d  "
            "за %5d  против %5d  доля %s  %s  перцентиль %s"
            % (r.get("tag", ""), r["pairs"],
               ("%.3f" % r["prev_case"]) if r["prev_case"] == r["prev_case"] else "  -  ",
               ("%.3f" % r["prev_ctrl"]) if r["prev_ctrl"] == r["prev_ctrl"] else "  -  ",
               r["disc"], r["win"], r["loss"],
               ("%.3f" % r["share"]) if r["disc"] else "  -  ", band,
               ("%5.1f" % pct) if (pct is not None and pct == pct) else "  -  "))


def render(h: dict, a: dict) -> str:
    L = ["T-382: СОБЫТИЙНЫЙ КАЛЕНДАРЬ ПРОТИВ ФАТАЛЬНОСТИ КОРЗИНЫ", "",
         "ОПРЕДЕЛЕНИЕ, ДАННОЕ ДО СЧЁТА И НЕ МЕНЯВШЕЕСЯ: ФАТАЛЬНАЯ корзина - это",
         "корзина, прожившая свыше %d часов. Корзины, рождённые позже чем за %d ч" % (int(FATAL_HOURS), int(FATAL_HOURS)),
         "до конца своего окна, выброшены целиком: они не могли стать фатальными.",
         "",
         "ПАРА: та же карточка, тот же символ, та же сторона, та же глубина.",
         "Карточка в ключе потому, что смерти в архиве сгруппированы по кампаниям",
         "(T-366), и подбор поперёк кампаний сравнил бы кампании, а не корзины.",
         "",
         "ПРИЧИННОЕ ОКНО ВЗЯТО ИЗ T-205 (дни 0, +1, +2) И НЕ ПОДБИРАЛОСЬ. Рядом",
         "стоит нулевой контроль T-205 - дни -7..-1 до события.",
         "",
         "ПОКРЫТИЕ (а не заявление):",
         "  карточек запрошено %d, ПРОЧИТАНО %d, без циклов %d, не разобралось %d"
         % (h["asked"], h["read"], h["no_cycles"], h["broken"]),
         "  корзин в прочитанных карточках %d, секунд %.0f" % (h["cycles"], h["seconds"]),
         "  выброшено правой цензурой (рождены в последние %d ч окна) %d"
         % (int(FATAL_HOURS), h["censored"]),
         "  осталось: фатальных %d, нефатальных %d" % (h["fatal"], h["alive"]),
         "  фатальных с парой %d, БЕЗ пары %d (страта без единой нефатальной)"
         % (h["matched"], h["unmatched"]),
         "  пар построено %d (это и есть объём счёта)" % a["n_pairs"],
         "  символов %d, кампаний %d, различных окон %d"
         % (len(h["symbols"]), len(h["dirs"]), len(h["periods"])),
         "  сторон: buy %d, sell %d; медианная глубина пары %d"
         % (a["side_buy"], a["side_sell"], a["depth_median"]),
         ""]
    L += ["ГЛАВНАЯ ТАБЛИЦА. 'за' - пар, где ФАТАЛЬНАЯ в окне, а её пара нет;",
          "'против' - наоборот. Ничьи отброшены (обе в окне или обе вне).",
          "'признак у фат. / у пары' - доля помеченных, то есть ширина самого",
          "признака: если она близка к 1, окно покрывает почти весь календарь и",
          "спорных пар просто не остаётся.",
          "Нуль - КРУГОВЫЕ сдвиги календаря внутри его же отрезка годности, на",
          "3..52 недели в обе стороны (кратно неделе, чтобы будни остались на",
          "месте). Сдвиг, лёгший обратно на настоящее окно сильнее случайного,",
          "в нуль НЕ берётся - заседания идут раз в шесть недель, и сдвиг на 42",
          "дня кладёт календарь почти сам на себя. Отсюда 'на N сдвигах': это",
          "сколько из ста кандидатов уцелело после отсева резонансов.", ""]
    for k in ("birth_causal", "birth_pre", "death_causal", "death_pre"):
        L.append(_line(a[k]))
    L += ["", "ПО КАЛЕНДАРЯМ ОТДЕЛЬНО (только рождение):", ""]
    for n in sorted(a["per_calendar"]):
        L.append(_line(a["per_calendar"][n]))
    L += ["", "ПЕРЕНОСИМОСТЬ ПО ГОДАМ (год рождения фатальной корзины):", ""]
    for y in sorted(a["by_year"]):
        r = a["by_year"][y]
        if r.get("skip"):
            L.append("%-42s пар %6d  %s" % (y, r["pairs"], r["skip"]))
        else:
            r2 = dict(r); r2["tag"] = str(y)
            L.append(_line(r2))
    L += ["", "ОБЕ СТОРОНЫ РАЗРЕЗА ПО ВРЕМЕНИ:", ""]
    for name in ("ранняя половина", "поздняя половина"):
        r2 = dict(a["halves"][name]); r2["tag"] = name
        L.append(_line(r2))
    L += ["", "РЕГУЛЯРНОСТИ (нуль другой - повороты, а не сдвиги):", ""]
    L.append(_line(a["wednesday"]))
    L.append(_line(a["rollover"]))
    L += ["", "ЧТО ЗНАЧИТ ДОЛЯ. 0.500 - признак не отличает фатальную от её пары.",
          "Перцентиль - место реального числа среди сдвинутых календарей: 97.5 и",
          "выше значит, что настоящее выравнивание по датам сильнее подделок."]
    return "\n".join(L) + "\n" + render_verdict(a)


# --------------------------------------------------------------------------
# РУКА D: ОТ ПРИЗНАКА К ИСХОДУ, ГЛУБИНА НЕ ОБУСЛОВЛЕНА
# --------------------------------------------------------------------------
def treat_flags(b: dict, cals_int: dict, window, shift_days: int = 0,
                masks: "dict | None" = None) -> tuple:
    """Лечение = рождение в окне; применимость = календари символа покрывают.

    Всё в ЦЕЛЫХ днях от эпохи: девять миллионов корзин x 113 сдвигов - место,
    где перевод в datetime64 на каждом вызове стоит минут.
    """
    d_all = b["day"].astype(np.int64)
    flag = np.zeros(len(d_all), dtype=bool)
    ok = np.zeros(len(d_all), dtype=bool)
    sh = int(shift_days)
    for sid, sym in enumerate(b["sym_list"]):
        m = masks[sid] if masks else (b["sym_id"] == sid)
        cal = cals_int.get(sym) or {}
        if not cal or not m.any():
            continue
        d = d_all[m]
        sub_ok = np.ones(len(d), dtype=bool)
        sub_fl = np.zeros(len(d), dtype=bool)
        for _n, (ev, v0, v1) in cal.items():
            sub_ok &= (d >= v0) & (d <= v1)      # годность НЕ сдвигается
            sub_fl |= in_set(day_offsets(d, shifted(ev, v0, v1, sh)), window)
        flag[m] = sub_fl
        ok[m] = sub_ok
    return flag, ok


def arm_d_once(b: dict, cals: dict, window, shift_days: int = 0,
               masks=None, fat=None, dep=None) -> dict:
    """Голосование СТРАТАМИ (карточка, сторона): у леченых доля фатальных и
    средняя глубина выше, чем у нелеченых той же страты?"""
    fl, ok = treat_flags(b, cals, window, shift_days, masks)
    st = b["stratum"]
    n_st = int(b["n_strata"])
    if fat is None:
        fat = b["fatal"].astype(np.float64)
    if dep is None:
        dep = b["depth"].astype(np.float64)
    out = {}
    m_t, m_u = ok & fl, ok & (~fl)
    n_t = np.bincount(st[m_t], minlength=n_st)
    n_u = np.bincount(st[m_u], minlength=n_st)
    both = (n_t > 0) & (n_u > 0)
    for name, val in (("fatal", fat), ("depth", dep)):
        s_t = np.bincount(st[m_t], weights=val[m_t], minlength=n_st)
        s_u = np.bincount(st[m_u], weights=val[m_u], minlength=n_st)
        with np.errstate(invalid="ignore", divide="ignore"):
            r_t = np.where(both, s_t / np.maximum(n_t, 1), np.nan)
            r_u = np.where(both, s_u / np.maximum(n_u, 1), np.nan)
        win = int(np.nansum((r_t > r_u) & both))
        loss = int(np.nansum((r_t < r_u) & both))
        tie = int(both.sum()) - win - loss
        disc = win + loss
        out[name] = {"pairs": int(both.sum()), "win": win, "loss": loss,
                     "tie": tie, "disc": disc,
                     "share": (win / disc) if disc else float("nan"),
                     "prev_case": float(np.nanmean(r_t[both])) if both.any() else float("nan"),
                     "prev_ctrl": float(np.nanmean(r_u[both])) if both.any() else float("nan")}
    out["n_treated"] = int(m_t.sum())
    out["n_untreated"] = int(m_u.sum())
    return out


def arm_d(b: dict, window, tag: str) -> dict:
    cals = {s: calendars_for(s) for s in b["sym_list"]}
    masks = [b["sym_id"] == sid for sid in range(len(b["sym_list"]))]
    fat = b["fatal"].astype(np.float64)
    dep = b["depth"].astype(np.float64)
    ref, _ = treat_flags(b, cals, window, 0, masks)
    real = arm_d_once(b, cals, window, 0, masks, fat, dep)
    nulls = {"fatal": [], "depth": []}
    dropped = 0
    for w in range(SHIFT_MIN_W, SHIFT_MAX_W + 1):
        for sgn in (-1, 1):
            k = sgn * w * SHIFT_STEP
            fl, _ok = treat_flags(b, cals, window, k, masks)
            if resonant(fl, ref):
                dropped += 1
                continue
            r = arm_d_once(b, cals, window, k, masks, fat, dep)
            for nm in ("fatal", "depth"):
                if r[nm]["disc"]:
                    nulls[nm].append(r[nm]["share"])
    for k in ("fatal", "depth"):
        real[k]["null"] = _band(nulls[k])
        real[k]["null"]["dropped_resonant"] = dropped
        real[k]["pct_in_null"] = percentile_of(real[k]["share"], nulls[k])
        real[k]["tag"] = "%s / %s" % (tag, "фатальность" if k == "fatal" else "глубина")
    return real


#: планка объявлена ДО того, как увидены строки: признак считается найденным
#: только при выполнении ВСЕХ четырёх условий сразу.
PCT_GATE = 97.5
MIN_DISC = 100


def verdict(a: dict) -> tuple:
    """Механический вердикт по объявленному заранее правилу.

    1. перцентиль реальной доли в нуле сдвигов >= 97.5 (рождение, окно 0..+2);
    2. нулевой контроль T-205 (дни -7..-1) планку НЕ берёт - иначе метод пару
       не разрешает, ровно как в матрице T-205;
    3. знак держится на ОБЕИХ половинах разреза по времени (доля > 0.5);
    4. доля > 0.5 не меньше чем в трёх годах с >= 30 парами.
    Мало спорных пар (< %d) - вердикт "не измеримо этими данными".
    """ % MIN_DISC
    b, p = a["birth_causal"], a["birth_pre"]
    checks = []
    checks.append(("перцентиль рождения >= %.1f" % PCT_GATE,
                   b.get("pct_in_null", float("nan")) >= PCT_GATE))
    checks.append(("контроль -7..-1 планку НЕ берёт",
                   not (p.get("pct_in_null", 0.0) >= PCT_GATE)))
    hv = a["halves"]
    checks.append(("знак держится на обеих половинах",
                   all((hv[k]["share"] > 0.5) for k in hv if hv[k]["disc"])))
    ys = [y for y, r in a["by_year"].items() if not r.get("skip") and r["disc"]]
    good = sum(1 for y in ys if a["by_year"][y]["share"] > 0.5)
    checks.append(("лет с долей > 0.5 не меньше трёх (их %d из %d)" % (good, len(ys)),
                   good >= 3))
    if b["disc"] < MIN_DISC:
        word = "НЕ ИЗМЕРИМО ЭТИМИ ДАННЫМИ: спорных пар %d < %d" % (b["disc"], MIN_DISC)
    elif all(ok for _n, ok in checks):
        word = "ПРИЗНАК ЕСТЬ и бьёт контроль"
    else:
        word = "ПРИЗНАКА НЕТ: " + "; ".join(n for n, ok in checks if not ok)
    return word, checks


def render_verdict(a: dict) -> str:
    word, checks = verdict(a)
    L = ["", "ВЕРДИКТ ПО ПРАВИЛУ, ОБЪЯВЛЕННОМУ ДО СЧЁТА:", ""]
    for n, ok in checks:
        L.append("   [%s] %s" % ("да " if ok else "НЕТ", n))
    L += ["", "   " + word, ""]
    return "\n".join(L) + "\n"


def render_arm_d(d: dict, d_pre: dict) -> str:
    L = ["", "=" * 78,
         "РУКА D: ОТ ПРИЗНАКА К ИСХОДУ, ГЛУБИНА НЕ ОБУСЛОВЛЕНА",
         "=" * 78,
         "Зачем она, и это не украшение. Парный подбор выше держит ГЛУБИНУ",
         "постоянной - а гипотеза оператора ровно в том, что событие открывает",
         "лестницу ГЛУБОКО. Сравнивая корзины одной глубины, мы этот канал",
         "закрываем, и 'признака нет' без этой руки читалось бы шире, чем",
         "измерено. Здесь страта - только (карточка, сторона); лечение -",
         "рождение в окне; исход - доля фатальных И средняя глубина. Голосует",
         "СТРАТА, а не корзина: у каждой карточки-стороны один голос.",
         "",
         "  корзин под лечением %d, вне лечения %d, страт с обеими группами %d"
         % (d["n_treated"], d["n_untreated"], d["fatal"]["pairs"]), ""]
    for r in (d["fatal"], d["depth"], d_pre["fatal"], d_pre["depth"]):
        L.append(_line(r))
    L += ["", "'признак у фат. / у пары' здесь читается иначе: это СРЕДНЕЕ ПО СТРАТАМ",
          "значение исхода у леченых и у нелеченых (доля фатальных либо число",
          "колен). Доля - счёт страт, где у леченых исход выше."]
    return "\n".join(L) + "\n"


def render_arm(h: dict, a: dict) -> str:
    """Вторая рука подбора: пара берётся из ЛЮБОЙ карточки той же кампании."""
    L = ["", "=" * 78,
         "ВТОРАЯ РУКА ПОДБОРА: ПАРА ИЗ ЛЮБОЙ КАРТОЧКИ ТОЙ ЖЕ КАМПАНИИ",
         "=" * 78,
         "Зачем она. Основная рука держит конфиг неизменным и за это платит",
         "парами: фатальная корзина, у которой в СВОЕЙ карточке нет ни одной",
         "нефатальной той же глубины и стороны, выпадает. Здесь конфиг отпущен,",
         "символ/сторона/глубина/кампания по-прежнему держатся. Если знак",
         "меняется между руками - вывод держался на конфиге, а не на календаре.",
         "",
         "  фатальных с парой %d, без пары %d, пар построено %d"
         % (h["camp_matched"], h["camp_unmatched"], a["n_pairs"]), ""]
    for k in ("birth_causal", "birth_pre", "death_causal", "death_pre"):
        L.append(_line(a[k]))
    L += ["", "по календарям (рождение):", ""]
    for n in sorted(a["per_calendar"]):
        L.append(_line(a["per_calendar"][n]))
    L += ["", "по годам:", ""]
    for y in sorted(a["by_year"]):
        r = a["by_year"][y]
        if r.get("skip"):
            L.append("%-40s пар %6d  %s" % (y, r["pairs"], r["skip"]))
        else:
            r2 = dict(r); r2["tag"] = str(y)
            L.append(_line(r2))
    L += ["", "регулярности:", "", _line(a["wednesday"]), _line(a["rollover"])]
    return "\n".join(L) + "\n"


# --------------------------------------------------------------------------
# САМОПРОВЕРКА
# --------------------------------------------------------------------------
def _fake_card(sym, t0, t1, cycles):
    return {"symbol": sym, "test_runs": [{"period": [t0, t1], "cycles": cycles}]}


def _cyc(open_iso, hours, direction=1, levels=5):
    o = np.datetime64(open_iso)
    return {"direction": direction, "levels": levels, "open_time": str(o),
            "close_time": str(o + np.timedelta64(int(hours * 3600), "s")),
            "lifetime_hours": hours, "profit": -1.0, "closed": True}


def self_test() -> int:
    bad = []

    # 1. смещение считается ровно как в T-205
    ev = np.array(["2025-03-19"], dtype="datetime64[D]")
    days = np.array(["2025-03-19", "2025-03-20", "2025-03-21", "2025-03-22",
                     "2025-03-12", "2025-02-01"], dtype="datetime64[D]")
    got = day_offsets(days, ev).tolist()
    if got != [0, 1, 2, 3, -7, SPAN + 1]:
        bad.append("day_offsets: %r" % (got,))
    m = in_set(np.array(got), CAUSAL).tolist()
    if m != [True, True, True, False, False, False]:
        bad.append("причинное окно не 0..+2: %r" % (m,))

    # 2. ЦЕНЗУРА СПРАВА действительно снимается
    cyc = [_cyc("2025-01-05T00:00:00", 100.0), _cyc("2025-05-20T00:00:00", 100.0)]
    got = pairs_from_card(_fake_card("EURUSD", "2025-01-01", "2025-06-01", cyc),
                          random.Random(1), card_key="a")
    if got:
        bad.append("пара построена там, где контроль один и тот же/цензурирован")
    # рождённая за 10 дней до конца окна обязана исчезнуть из страты
    cyc2 = [_cyc("2025-01-05T00:00:00", 1000.0), _cyc("2025-01-07T00:00:00", 100.0),
            _cyc("2025-05-22T00:00:00", 100.0)]
    pr = pairs_from_card(_fake_card("EURUSD", "2025-01-01", "2025-06-01", cyc2),
                         random.Random(1), card_key="a")
    if len(pr) != 1 or str(pr[0][5])[:10] != "2025-01-07":
        bad.append("цензура справа не сняла корзину из последних 720 ч: %r" % (pr,))

    # 3. СТРАТЫ ЧИСТЫ: контроль другой глубины/стороны не берётся
    cyc3 = [_cyc("2025-01-05T00:00:00", 1000.0, 1, 5),
            _cyc("2025-01-07T00:00:00", 100.0, 1, 6),
            _cyc("2025-01-09T00:00:00", 100.0, -1, 5)]
    pr = pairs_from_card(_fake_card("EURUSD", "2025-01-01", "2025-06-01", cyc3),
                         random.Random(1), card_key="a")
    if pr:
        bad.append("страта протекла: пара собрана поперёк глубины/стороны: %r" % (pr,))

    # 3b. ПОДБОР БЕЗ ВОЗВРАТА: два случая на один контроль дают ОДНУ пару
    cyc4 = [_cyc("2025-01-05T00:00:00", 1000.0, 1, 5),
            _cyc("2025-01-06T00:00:00", 1000.0, 1, 5),
            _cyc("2025-01-07T00:00:00", 100.0, 1, 5)]
    pr = pairs_from_card(_fake_card("EURUSD", "2025-01-01", "2025-06-01", cyc4),
                         random.Random(1), card_key="a")
    if len(pr) != 1:
        bad.append("контроль использован повторно: пар %d вместо 1" % len(pr))

    # 4. ПОДСУНУТАЯ ПОЛОМКА: сигнал, который прибор ОБЯЗАН увидеть.
    #    фатальные рождаются ВНУТРИ причинного окна, контроли - строго в фоне
    #    (фон вычисляется тем же прибором, поэтому подделка честная и сильная).
    grid = np.arange(np.datetime64("2023-01-02"), np.datetime64("2025-06-01"),
                     np.timedelta64(1, "D"))
    ids = np.zeros(len(grid), dtype=np.int64)
    cals_e = {"EURUSD": calendars_for("EURUSD")}
    fl, ok = feature(grid.astype("datetime64[s]"), ids, ["EURUSD"], cals_e, CAUSAL)
    hot = grid[fl & ok]
    cold = grid[(~fl) & ok]
    rng0 = random.Random(3)
    rows = []
    for i in range(300):
        f = hot[rng0.randrange(len(hot))]
        c = cold[rng0.randrange(len(cold))]
        rows.append(("EURUSD", 5, 1, np.datetime64(str(f) + "T09:00:00"),
                     np.datetime64(str(f) + "T09:00:00") + np.timedelta64(800 * 3600, "s"),
                     np.datetime64(str(c) + "T09:00:00"),
                     np.datetime64(str(c) + "T09:00:00") + np.timedelta64(100 * 3600, "s")))
    a = analyse(rows)
    if a["birth_causal"]["share"] < 0.99 or a["birth_causal"]["disc"] < 200:
        bad.append("подсунутый сигнал НЕ найден: %r"
                   % ({k: a["birth_causal"][k] for k in ("disc", "share")},))
    if a["birth_causal"]["pct_in_null"] < 99.0:
        bad.append("нуль сдвигов не отделил подсунутый сигнал: перцентиль %.1f"
                   % a["birth_causal"]["pct_in_null"])
    nl = a["birth_causal"]["null"]
    if nl.get("n", 0) < 25 or nl.get("mean", 1.0) > 0.85:
        bad.append("нуль сдвигов выродился: n=%s, среднее=%s"
                   % (nl.get("n"), nl.get("mean")))
    # отсев резонансов ОБЯЗАН сработать: у шестинедельного цикла заседаний и
    # месячного NFP сдвиги кратные неделе ложатся сами на себя десятками
    if not nl.get("dropped_resonant"):
        bad.append("отсев резонансных сдвигов не сработал ни разу")

    # 5. ОБРАТНАЯ ПОЛОМКА: если календарь ни при чём, доля обязана сесть к нулю
    rng = random.Random(5)
    rows2 = []
    for _ in range(600):
        f = np.datetime64("2023-01-01") + np.timedelta64(rng.randrange(700), "D")
        c = np.datetime64("2023-01-01") + np.timedelta64(rng.randrange(700), "D")
        rows2.append(("EURUSD", 5, 1, np.datetime64(str(f) + "T09:00:00"),
                      np.datetime64(str(f) + "T09:00:00") + np.timedelta64(800 * 3600, "s"),
                      np.datetime64(str(c) + "T09:00:00"),
                      np.datetime64(str(c) + "T09:00:00") + np.timedelta64(100 * 3600, "s")))
    a2 = analyse(rows2)
    nl2 = a2["birth_causal"]["null"]
    if not nl2.get("n"):
        bad.append("нуль на шуме не построен вовсе (сдвиг ничего не двигает?)")
    elif not (nl2["min"] <= a2["birth_causal"]["share"] <= nl2["max"]):
        bad.append("шум объявлен сигналом: доля %.3f вне полосы нуля [%.3f..%.3f]"
                   % (a2["birth_causal"]["share"], nl2["min"], nl2["max"]))

    # 5b. РУКА D ловит ПОДСУНУТЫЙ СИГНАЛ и не находит его в шуме.
    #     Двадцать страт; в каждой корзины, рождённые в окне, сделаны фатальными
    #     и глубокими, остальные - нет. Прибор обязан увидеть обе половины.
    bulk = Bulk()
    cal_e = {"EURUSD": calendars_for("EURUSD")}
    gridi = np.arange(np.datetime64("2023-01-02"), np.datetime64("2025-06-01"),
                      np.timedelta64(1, "D"))
    flg, okg = feature(gridi.astype("datetime64[s]"),
                       np.zeros(len(gridi), dtype=np.int64), ["EURUSD"],
                       cal_e, CAUSAL)
    rngd = random.Random(17)
    for st in range(20):
        # страты РАЗНЫЕ (каждая видит свою случайную часть дней) - иначе
        # двадцать одинаковых страт голосуют одинаково, и нуль вырождается
        # в 0/1 вместо распределения
        for g, f, o in zip(gridi, flg, okg):
            if not o or rngd.random() > 0.4:
                continue
            day = int(g.astype("datetime64[D]").astype(np.int64))
            # исход ШУМНЫЙ, а не тождественный признаку: детерминированная
            # подделка делает знак во всех стратах одинаковым и нуль вырождается
            fat_i = bool(f) if rngd.random() < 0.85 else (not f)
            bulk.add(day, 12 if fat_i else 4, fat_i, "EURUSD", ("card%d" % st, 1))
    bd = bulk.arrays()
    rd = arm_d(bd, CAUSAL, "self")
    if rd["fatal"]["share"] < 0.99 or rd["fatal"]["pct_in_null"] < 99.0:
        bad.append("рука D не увидела подсунутую фатальность: доля %.3f, перцентиль %.1f"
                   % (rd["fatal"]["share"], rd["fatal"]["pct_in_null"]))
    if rd["depth"]["share"] < 0.99 or rd["depth"]["pct_in_null"] < 99.0:
        bad.append("рука D не увидела подсунутую глубину: доля %.3f, перцентиль %.1f"
                   % (rd["depth"]["share"], rd["depth"]["pct_in_null"]))
    if rd["fatal"]["pairs"] != 20:
        bad.append("рука D потеряла страты: %d вместо 20" % rd["fatal"]["pairs"])

    # 6. ГРАНИЦА ПОКРЫТИЯ КАЛЕНДАРЯ УВАЖАЕТСЯ: дата за концом списка RBA
    #    (2026-01-01) не должна считаться фоном - пара обязана выпасть.
    late = np.datetime64("2026-03-02T09:00:00")
    rows3 = [("AUDCAD", 5, 1, late, late + np.timedelta64(800 * 3600, "s"),
              np.datetime64("2026-03-10T09:00:00"),
              np.datetime64("2026-03-10T09:00:00") + np.timedelta64(100 * 3600, "s"))]
    a3 = analyse(rows3)
    if a3["birth_causal"]["pairs"] != 0:
        bad.append("пара за границей покрытия RBA зачтена в фон")

    for b in bad:
        print("SELFTEST FAIL: " + b)
    print("t382_event_calendar self-test: %s" % ("OK" if not bad else "FAIL"))
    return 1 if bad else 0


# --------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--per-dir", type=int, default=8,
                    help="сколько карточек брать из каждой папки каталога")
    ap.add_argument("--limit", type=int, default=0, help="потолок числа карточек")
    ap.add_argument("--seed", type=int, default=20260920)
    ap.add_argument("--no-campaign-arm", action="store_true",
                    help="не считать вторую руку подбора (быстрее)")
    ap.add_argument("--cache", default="",
                    help="файл .npz: пары кладутся туда и берутся оттуда, "
                         "чтобы новый разрез не стоил повторного обхода архива")
    ap.add_argument("--out-stem", default="T382_event_calendar")
    a = ap.parse_args()
    if a.self_test:
        return self_test()

    h = None
    if a.cache and os.path.exists(a.cache):
        z = np.load(a.cache, allow_pickle=True)
        h = {k: (z[k].item() if z[k].shape == () else z[k].tolist())
             for k in z.files}
        h["rows"] = [tuple(r) for r in h["rows"]]
        h["rows_campaign"] = [tuple(r) for r in h["rows_campaign"]]
        print("[t382] пары взяты из кэша %s (%d)" % (a.cache, len(h["rows"])), flush=True)
    if h is None:
        paths = sample_paths(a.per_dir, a.seed, a.limit)
        print("[t382] карточек к чтению: %d" % len(paths), flush=True)
        h = harvest(paths, seed=a.seed)
        if a.cache:
            np.savez_compressed(a.cache, **{
                k: np.array(v, dtype=object) if k.startswith("rows") else np.array(v, dtype=object)
                for k, v in h.items()})
            print("[t382] кэш записан: %s" % a.cache, flush=True)
    if not h["rows"]:
        print("пар не построено - нечего судить")
        return 1
    print("[t382] чтение закончено, считаю основную руку (%d пар)"
          % len(h["rows"]), flush=True)
    an = analyse(h["rows"])
    txt = render(h, an)
    an2 = None
    if not a.no_campaign_arm and h["rows_campaign"]:
        print("[t382] вторая рука (%d пар)" % len(h["rows_campaign"]), flush=True)
        an2 = analyse(h["rows_campaign"])
        txt += render_arm(h, an2)
    ad = None
    if h.get("bulk"):
        print("[t382] рука D (%d корзин)" % len(h["bulk"]["day"]), flush=True)
        ad = arm_d(h["bulk"], CAUSAL, "окно 0..+2")
        ad_pre = arm_d(h["bulk"], PRE, "контроль -7..-1")
        txt += render_arm_d(ad, ad_pre)
        ad = {"causal": ad, "pre": ad_pre}
    print(txt)
    os.makedirs(REPORTS, exist_ok=True)
    with io.open(os.path.join(REPORTS, a.out_stem + ".txt"), "w", encoding="utf-8") as f:
        f.write(txt)
    dump = {k: v for k, v in an.items() if k != "symbols"}
    dump["symbols"] = an["symbols"]
    if an2 is not None:
        dump["campaign_arm"] = an2
    if ad is not None:
        dump["arm_d"] = ad
    dump["coverage"] = {"asked": h["asked"], "read": h["read"], "broken": h["broken"],
                        "no_cycles": h["no_cycles"], "cycles": h["cycles"],
                        "censored": h["censored"], "fatal": h["fatal"],
                        "alive": h["alive"], "matched": h["matched"],
                        "unmatched": h["unmatched"],
                        "camp_matched": h["camp_matched"],
                        "camp_unmatched": h["camp_unmatched"],
                        "seconds": h["seconds"],
                        "by_symbol": dict(h["symbols"]),
                        "n_campaigns": len(h["dirs"]),
                        "n_windows": len(h["periods"])}
    with io.open(os.path.join(REPORTS, a.out_stem + ".json"), "w", encoding="utf-8") as f:
        json.dump(dump, f, ensure_ascii=False, indent=1, default=str)
    print("записано: docs/reports/%s.txt и .json" % a.out_stem)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
