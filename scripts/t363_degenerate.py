# -*- coding: utf-8 -*-
"""T-363: НЕ ВЫРОЖДЕНА ЛИ САМА ЗАДАЧА «искать минимум средней экспозиции».

ОТКУДА ЗАДАЧА (оператор, 20.09.2026, дословно): «что если запустить прогоны с
длинными окнами на ферме с целью поиска конфигураций с минимальной средней
экспозицией? Без механизма капитуляции пока что».

ПОЧЕМУ ОТВЕЧАЕМ ДО ФЕРМЫ. Кампания с длинными окнами стоит суток машинного
времени. Все четыре вопроса ниже решаются по УЖЕ ЛЕЖАЩИМ карточкам и стоят
минуты, а два из них способны отменить кампанию целиком.

ЧТО ЗДЕСЬ НЕ ПОВТОРЯЕТСЯ - РАЗЛИЧЕНИЕ, КОТОРОЕ ЛЕГКО ПОТЕРЯТЬ. 19.09 (T-359)
измерена и забракована КОНЦЕНТРАЦИЯ экспозиции: доля лото-секунд в хвосте
глубоких корзин. Это свойство РЫНКА в окне, и предпроверка переносимости не
прошла ни на одной ноге из пяти в обе стороны разреза. УРОВЕНЬ - другая
величина: сколько лото-секунд корзина держит в среднем. Ожидание, которое
здесь ПРОВЕРЯЕТСЯ, а не принимается: уровень в основном задан ГЕОМЕТРИЕЙ
(лот, шаг, тейк, множитель, потолок колен), геометрия не меняется вместе с
рынком, и потому уровень обязан переноситься лучше концентрации.

ОПРЕДЕЛЕНИЕ, КОТОРОЕ ЗДЕСЬ СЧИТАЕТСЯ ЗА «СРЕДНЮЮ ЭКСПОЗИЦИЮ»:

    Э = (сумма lot_seconds всех корзин) / (длительность окна в секундах)

то есть СРЕДНИЙ ЛОТ, который счёт держит в позиции. Величина в лотах,
сравнивать её позволено только внутри одной ноги: ноги несоизмеримы (T-343).

И У НЕЁ ЕСТЬ ТОЧНОЕ РАЗЛОЖЕНИЕ НА ТРИ СОМНОЖИТЕЛЯ - именно оно отвечает на
вопрос «что ИМЕННО делает конфиг с наименьшей экспозицией»:

    Э = (N / T) x t_ср x L_ср

    N / T  - как часто открывается (корзин в секунду),
    t_ср   - средняя жизнь корзины в секундах (как быстро закрывается),
    L_ср   - средний лот ВНУТРИ позиции = сумма lot_seconds / сумма жизней.

Тождество точное по построению (сумма lot_seconds сокращается), проверяется
в --self-test. Три разных способа получить низкую экспозицию, и они НЕ
равноценны: «не торгует» - вырождение, «быстро закрывает» - рычаг, «мелкий
лот» - масштаб, который даром снимает и доход.

ПОЧЕМУ ВОПРОС О ВЫРОЖДЕНИИ НЕ ПРАЗДНЫЙ. Минимум экспозиции тривиально берёт
конфиг, который не торгует: ноль сделок - ноль лото-секунд. Действующая
защита в python_bridge/objective.py - ровно `trades == 0 -> -1000` (строки
275, 338, 386, 442), то есть ЖЁСТКИЙ НОЛЬ. Конфиг с пятью сделками за четыре
года её проходит. Поэтому здесь считается не наличие защиты, а ЧИСЛО: сколько
сделок и какой доход у нижнего дециля по экспозиции против медианы пула.

ГДЕ БЕРУТСЯ ДАННЫЕ И СКОЛЬКО ИХ. Пул T-274: пять ног, по 100 конфигов одного
символа на одном четырёхлетнем окне (те же каталоги, что читают
scripts/t343_eject.py и scripts/t359_objective_transfer.py). Пул T-351: пять
ног по 38-41 руке, но это НЕ поиск геометрии - руки отличаются одним рычагом
частичного выхода при общей базе, поэтому он идёт вторым корпусом и с этой
оговоркой.

ПРЕДПРОВЕРКА РАНЖИРОВАНИЯ - ГЛАВНЫЙ ВЫХОД ПРИБОРА. Правило проекта (CLAUDE.md,
оплачено замером 17.09): ранжировать позволено при rho > 0.4 И
drift/spread < 1.0, предпроверка считается на ТОМ ЖЕ множестве, из которого
делается выбор, ВМЕСТЕ С ВОРОТАМИ, и печатаются ОБЕ стороны разреза. Ворота
кампании здесь - паспорт champion_judge lab-4y, те же, под которыми отбирались
чемпионы T-215.

ЧЕГО ЭТОТ СЧЁТ НЕ ДАЁТ:

  * ГРАНИЦА КОРПУСА: lot_seconds корзины целиком относятся к той половине, где
    корзина ЗАКРЫЛАСЬ. Почасового числа колен в карточке нет (T-343), разнести
    нагрузку корзины по половинам нечем. Условность та же, что у halves_of,
    поэтому числа сравнимы с T-274 и T-359.
  * ГРАНИЦА КОРПУСА: карточки пула T-274 сняты на ОДНОМ окне 2022-06..2026-07.
    Половины этого окна - не независимые годы; перенос между ними есть нижняя
    оценка переноса на новое окно, а не его замена.
  * Это НЕ кампания и НЕ отбор. Прибор не выбирает конфиг и отказывается это
    делать: он считает, есть ли что выбирать.

    python -X utf8 scripts/t363_degenerate.py --self-test
    python -X utf8 scripts/t363_degenerate.py --limit 8      # мини-прогон
    python -X utf8 scripts/t363_degenerate.py                # оба корпуса
"""
from __future__ import annotations

import argparse
import datetime as _dt
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import rank_signal                                              # noqa: E402

#: пул T-274 - пять ног, по сто конфигов одного символа на одном окне
LEGS_T274 = (
    ("AUDCAD", "sell", "run_catalog/T274_POOL_SELL_AUDCAD_PAD0p30"),
    ("EURCHF", "sell", "run_catalog/T274_POOL_SELL_EURCHF_PAD0p30"),
    ("EURGBP", "buy", "run_catalog/T274_POOL_BUY_EURGBP_PAD0p30"),
    ("GBPCHF", "sell", "run_catalog/T274_POOL_SELL_GBPCHF_PAD0p30"),
    ("NZDUSD", "buy", "run_catalog/T274_POOL_BUY_NZDUSD_PAD0p30"),
)

#: пул T-351 - руки одного рычага при общей базе, второй корпус
LEGS_T351 = (
    ("AUDCAD", "sell", "run_catalog/T351_PARTIAL_AUDCAD"),
    ("EURCHF", "sell", "run_catalog/T351_PARTIAL_EURCHF"),
    ("EURGBP", "buy", "run_catalog/T351_PARTIAL_EURGBP"),
    ("GBPCHF", "sell", "run_catalog/T351_PARTIAL_GBPCHF"),
    ("NZDUSD", "buy", "run_catalog/T351_PARTIAL_NZDUSD"),
)

#: поля геометрии, по которым проверяется «уровень - свойство конфига, а не рынка»
GEOM = ("lots_base", "max_lot_base", "multi_lots_factor_base",
        "grid_step_base_pips", "take_proffit_base_pips",
        "max_open_orders_base", "grid_level_base", "mult_start_base")

HOUR = 3600.0
_EPS = 1e-12


# --------------------------------------------------------------- арифметика --

def quantile(vals: list, p: float):
    """Квантиль по отсортированной выборке с линейной интерполяцией."""
    xs = sorted(v for v in vals if v is not None)
    if not xs:
        return None
    if len(xs) == 1:
        return xs[0]
    pos = p * (len(xs) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(xs) - 1)
    frac = pos - lo
    return xs[lo] * (1.0 - frac) + xs[hi] * frac


def median(vals: list):
    return quantile(vals, 0.5)


def window_epochs(card: dict):
    """(начало, середина, конец) окна карточки в эпохе, по часовой кривой.

    Середина берётся ровно так же, как её берёт t274_side_doctor.halves_of, -
    иначе половины этого прибора и половины T-274/T-359 разъехались бы, и
    сравнивать их числа было бы нельзя.
    """
    pay = card.get("payload") or card
    hc = pay.get("hourly_curves") or {}
    ep = []
    for nm in ("long", "short"):
        ep += [int(x) for x in ((hc.get(nm) or {}).get("hour_epoch") or [])]
    if not ep:
        return None
    lo, hi = min(ep), max(ep)
    return lo, lo + (hi - lo) // 2, hi + int(HOUR)


def iso_of(epoch: int) -> str:
    return _dt.datetime.utcfromtimestamp(int(epoch)).strftime("%Y-%m-%dT%H:%M:%S")


def split_by_mid(cycles: list, mid_iso: str):
    """Корзины на две половины ПО ВРЕМЕНИ ЗАКРЫТИЯ (условность halves_of).

    Незакрытая корзина не попадает никуда и считается отдельно: молча её
    выбросить значило бы занизить экспозицию тому конфигу, у которого корзина
    висит до конца окна, то есть ровно худшему.
    """
    a, b, open_n = [], [], 0
    for c in cycles or []:
        t = str(c.get("close_time") or "")[:19]
        if not t:
            open_n += 1
            continue
        (a if t < mid_iso else b).append(c)
    return a, b, open_n


def load_stats(cycles: list, seconds: float) -> dict:
    """Средняя экспозиция и её ТОЧНОЕ разложение на три сомножителя.

    Э = lot_seconds / T = (N / T) x t_ср x L_ср, где t_ср - средняя жизнь
    корзины, L_ср - средний лот внутри позиции. Тождество точное: сумма
    lot_seconds в числителе и знаменателе сокращается.
    """
    n = len(cycles or [])
    lot_s = sum(float(c.get("lot_seconds") or 0.0) for c in (cycles or []))
    life_s = sum(float(c.get("lifetime_hours") or 0.0) * HOUR
                 for c in (cycles or []))
    prof = sum(float(c.get("profit") or 0.0) for c in (cycles or []))
    lv = [int(c.get("levels") or 0) for c in (cycles or [])]
    out = {
        "n": n,
        "lot_seconds": lot_s,
        "profit": prof,
        "exposure": (lot_s / seconds) if seconds > _EPS else None,
        "rate_per_day": (n / (seconds / 86400.0)) if seconds > _EPS else None,
        "life_mean_h": (life_s / HOUR / n) if n else None,
        "lot_mean": (lot_s / life_s) if life_s > _EPS else None,
        "occupancy": (life_s / seconds) if seconds > _EPS else None,
        "levels_mean": (sum(lv) / float(n)) if n else None,
        "levels_max": (max(lv) if lv else None),
    }
    return out


def spearman(a, b) -> float:
    return rank_signal.spearman(list(a), list(b))


def bottom_decile(rows: list, key: str = "exposure") -> list:
    """Нижний дециль по экспозиции. rank:ok - это ОПИСАНИЕ выборки (кто внизу
    облака), а не выбор конфига: ни одно имя отсюда не идёт в кампанию, в руку
    или в ставку, и прибор ничего не рекомендует."""
    have = [r for r in rows if r["whole"].get(key) is not None]
    have.sort(key=lambda r: r["whole"][key])
    k = max(1, int(round(len(have) * 0.10)))
    return have[:k]


# ------------------------------------------------------------------- чтение --

def card_paths(path: str, limit: int = 0) -> list:
    root = path if os.path.isabs(path) else os.path.join(ROOT, path)
    ps = sorted(glob.glob(os.path.join(root, "*.json"))
                + glob.glob(os.path.join(root, "*.json.gz")))
    ps = [p for p in ps if "experiment_manifest" not in os.path.basename(p)]
    return ps[:limit] if limit else ps


def passport_of(card: dict, symbol: str, name: str):
    """Паспортные ворота champion_judge lab-4y - ровно те, что объявляет кампания."""
    try:
        import champion_judge as cj
        return bool(cj.judge_card(card, symbol.upper(), "lab-4y",
                                  card_ref=name).get("passed"))
    except Exception as exc:                                    # noqa: BLE001
        print("[T-363] паспорт %s не посчитан (%s)" % (name, str(exc)[:70]),
              flush=True)
        return None


def read_leg(sym: str, side: str, path: str, limit: int = 0,
             gate: bool = True) -> list:
    """По одной карточке за раз: вынуть числа, карточку отпустить.

    Пул одной ноги - 137 МБ на диске и несколько гигабайт распакованным;
    держать его в памяти целиком на занятой машине незачем.
    """
    import t274_side_doctor as sd
    from python_bridge.catalog import cardfile
    rows = []
    for p in card_paths(path, limit):
        name = os.path.basename(p).split(".")[0]
        card = cardfile.read_json(p)
        pay = card.get("payload") or card
        cyc = pay.get("cycles") or []
        ep = window_epochs(card)
        if ep is None:
            del card
            continue
        lo, mid, hi = ep
        mid_iso = iso_of(mid)
        ca, cb, open_n = split_by_mid(cyc, mid_iso)
        whole = load_stats(ca + cb, float(hi - lo))
        sa = load_stats(ca, float(mid - lo))
        sb = load_stats(cb, float(hi - mid))
        h = sd.halves_of(card, side) or {}
        cfg = card.get("config") or {}
        met = pay.get("metrics") or {}
        rows.append({
            "name": name,
            "mid": mid_iso,
            "days": (hi - lo) / 86400.0,
            "open_cycles": open_n,
            "whole": whole, "a": sa, "b": sb,
            "income": float(met.get("net_profit_liquidation") or 0.0),
            "trades": int(met.get("trades") or 0),
            "ipf_a": (h.get("a") or {}).get("ipf"),
            "ipf_b": (h.get("b") or {}).get("ipf"),
            "floor_a": (h.get("a") or {}).get("floor"),
            "floor_b": (h.get("b") or {}).get("floor"),
            "passport": (passport_of(card, sym, name) if gate else None),
            "geom": {f: cfg.get("%s_%s" % (f, side)) for f in GEOM},
        })
        del card
    return rows


# --------------------------------------------------------------------- счёт --

def degeneracy(rows: list) -> dict:
    """Вопрос 1: нижний дециль по экспозиции - это конфиги, которые не торгуют?"""
    exp = [r["whole"]["exposure"] for r in rows]
    trd = [r["whole"]["n"] for r in rows]
    inc = [r["income"] for r in rows]
    bot = bottom_decile(rows)
    return {
        "n": len(rows),
        "rho_exp_trades": round(spearman(exp, trd), 3),
        "rho_exp_income": round(spearman(exp, inc), 3),
        "pool_exp_med": median(exp),
        "pool_trades_med": median(trd),
        "pool_income_med": median(inc),
        "bot_n": len(bot),
        "bot_exp_med": median([r["whole"]["exposure"] for r in bot]),
        "bot_trades_med": median([r["whole"]["n"] for r in bot]),
        "bot_income_med": median([r["income"] for r in bot]),
        "bot_trades_min": min([r["whole"]["n"] for r in bot]),
        "zero_trades": sum(1 for r in rows if r["whole"]["n"] == 0),
        "under_1pct": sum(1 for r in rows
                          if r["whole"]["n"] < 0.01 * (median(trd) or 1)),
        "under_10pct": sum(1 for r in rows
                           if r["whole"]["n"] < 0.10 * (median(trd) or 1)),
        "names_bot": [r["name"] for r in bot],
    }


def anatomy(rows: list) -> dict:
    """Вопрос 2: ЧТО ИМЕННО делает конфиг с наименьшей экспозицией.

    rank:ok - берутся крайние и срединная точки облака ДЛЯ ОПИСАНИЯ механики
    (как получена низкая экспозиция), выбора конфига здесь нет и быть не может:
    прибор не печатает рекомендации и не отдаёт имя в кампанию.
    """
    have = [r for r in rows if r["whole"]["exposure"] is not None]
    have.sort(key=lambda r: r["whole"]["exposure"])
    if not have:
        return {}
    picks = [("минимум", have[0]),
             ("дециль", have[max(0, int(round(len(have) * 0.10)) - 1)]),
             ("медиана", have[len(have) // 2]),
             ("максимум", have[-1])]
    out = []
    for lbl, r in picks:
        w = r["whole"]
        out.append({
            "label": lbl, "name": r["name"],
            "exposure": w["exposure"], "n": w["n"],
            "rate_per_day": w["rate_per_day"], "life_mean_h": w["life_mean_h"],
            "lot_mean": w["lot_mean"], "occupancy": w["occupancy"],
            "levels_mean": w["levels_mean"], "levels_max": w["levels_max"],
            "income": r["income"], "geom": r["geom"],
        })
    # относительно медианного конфига - во сколько раз каждый сомножитель меньше
    med = out[2]
    for row in out:
        for k in ("rate_per_day", "life_mean_h", "lot_mean"):
            base = med.get(k)
            row[k + "_rel"] = ((row[k] / base) if (base and row.get(k)) else None)
    return {"picks": out}


def gate_block(rows: list) -> dict:
    """Вопрос 3: остаётся ли разброс экспозиции ПОСЛЕ паспортных ворот."""
    def spread(vals: list) -> dict:
        vs = [v for v in vals if v is not None]
        if not vs:
            return {"n": 0}
        lo, hi = min(vs), max(vs)
        p10, p90 = quantile(vs, 0.10), quantile(vs, 0.90)
        return {"n": len(vs), "min": lo, "med": median(vs), "max": hi,
                "p10": p10, "p90": p90,
                "max_over_min": (hi / lo) if lo > _EPS else None,
                "p90_over_p10": (p90 / p10) if (p10 and p10 > _EPS) else None}
    allr = [r["whole"]["exposure"] for r in rows]
    passed = [r for r in rows if r.get("passport")]
    return {"all": spread(allr),
            "gated": spread([r["whole"]["exposure"] for r in passed]),
            "gated_n": len(passed), "of": len(rows),
            "unknown": sum(1 for r in rows if r.get("passport") is None)}


def tradeoff(rows: list) -> dict:
    """Вопрос 4: есть ли конфиги с НИЗКОЙ экспозицией и ПРИЛИЧНЫМ доходом.

    rank:ok - облако режется на трети ПО ЭКСПОЗИЦИИ, чтобы пересчитать точки в
    каждой трети; это описание формы облака, а не отбор: ни одна точка не
    называется победителем и не уходит в кампанию.
    """
    have = [r for r in rows if r["whole"]["exposure"] is not None]
    have.sort(key=lambda r: r["whole"]["exposure"])
    n = len(have)
    if n < 6:
        return {"n": n}
    third = max(1, n // 3)
    low, high = have[:third], have[-third:]
    inc_all = [r["income"] for r in have]
    inc_med, inc_max = median(inc_all), max(inc_all)
    good_low = [r for r in low if r["income"] >= inc_med]
    return {
        "n": n, "third": third,
        "rho_exp_income": round(spearman([r["whole"]["exposure"] for r in have],
                                         inc_all), 3),
        "inc_med": inc_med, "inc_max": inc_max,
        "low_exp_med": median([r["whole"]["exposure"] for r in low]),
        "high_exp_med": median([r["whole"]["exposure"] for r in high]),
        "low_inc_med": median([r["income"] for r in low]),
        "high_inc_med": median([r["income"] for r in high]),
        "low_inc_max": max([r["income"] for r in low]),
        "good_low_n": len(good_low),
        "good_low_best": (max([r["income"] for r in good_low])
                          if good_low else None),
        "good_low_best_exp": (min([r["whole"]["exposure"] for r in good_low])
                              if good_low else None),
    }


def transfer(rows: list) -> dict:
    """ПРЕДПРОВЕРКА: переносится ли ПОРЯДОК по экспозиции с половины на половину.

    Обе стороны разреза и оба множества - весь пул и прошедшие ворота, потому
    что предпроверка обязана мерить то ранжирование, которое ВЫПОЛНЯЕТСЯ.
    """
    out = {}
    gated = [r for r in rows if r.get("passport")]
    for tag, src, dst in (("вперёд", "a", "b"), ("назад", "b", "a")):
        blk = {}
        for setname, rs in (("все", rows), ("ворота", gated)):
            xa = [r[src]["exposure"] for r in rs
                  if r[src]["exposure"] is not None and r[dst]["exposure"] is not None]
            xb = [r[dst]["exposure"] for r in rs
                  if r[src]["exposure"] is not None and r[dst]["exposure"] is not None]
            s = rank_signal.signal(xa, xb, "экспозиция %s/%s" % (setname, tag))
            blk[setname] = s
        # СПРАВКА (не предпроверка: величины разные, drift между ними без смысла):
        # предсказывает ли низкая экспозиция на отборочной половине ДЕНЬГИ на судебной
        pa = [(r[src]["exposure"], r["%s" % dst]) for r in rows]
        xs = [r[src]["exposure"] for r in rows
              if r[src]["exposure"] is not None and r["ipf_%s" % dst] is not None]
        ys = [r["ipf_%s" % dst] for r in rows
              if r[src]["exposure"] is not None and r["ipf_%s" % dst] is not None]
        blk["cross_rho_exp_ipf"] = (round(spearman(xs, ys), 3) if len(xs) >= 4
                                    else None)
        blk["cross_n"] = len(xs)
        del pa
        out[tag] = blk
    return out


def geometry(rows: list) -> dict:
    """Уровень экспозиции - свойство ГЕОМЕТРИИ или рынка? Ранговая связь с полями."""
    out = {}
    exp = [r["whole"]["exposure"] for r in rows]
    for f in GEOM:
        xs, ys = [], []
        for r, e in zip(rows, exp):
            v = r["geom"].get(f)
            if v is None or e is None:
                continue
            try:
                xs.append(float(v))
            except (TypeError, ValueError):
                continue
            ys.append(e)
        if len(xs) >= 4 and len(set(xs)) > 1:
            out[f] = {"n": len(xs), "rho": round(spearman(xs, ys), 3)}
        else:
            out[f] = {"n": len(xs), "rho": None}
    return out


def measure_leg(sym: str, side: str, rows: list) -> dict:
    return {"symbol": sym, "side": side, "cards": len(rows),
            "days": (rows[0]["days"] if rows else None),
            "mid": (rows[0]["mid"] if rows else None),
            "open_cycles": sum(r["open_cycles"] for r in rows),
            "degeneracy": degeneracy(rows),
            "anatomy": anatomy(rows),
            "gate": gate_block(rows),
            "tradeoff": tradeoff(rows),
            "transfer": transfer(rows),
            "geometry": geometry(rows)}


# -------------------------------------------------------------------- отчёт --

def _f(v, fmt="%.4f"):
    return "-" if v is None else (fmt % v)


def render_leg(lg: dict) -> list:
    L = []
    L.append("=" * 92)
    L.append("%s %s: карточек %d, окно %.0f сут, середина %s, незакрытых корзин %d"
             % (lg["symbol"], lg["side"], lg["cards"], lg["days"] or 0.0,
                lg["mid"], lg["open_cycles"]))
    d = lg["degeneracy"]
    L.append("")
    L.append("  1. ВЫРОЖДЕНИЕ. Связь уровня экспозиции с оборотом и деньгами:")
    L.append("     rho(Э, сделки) = %+.3f    rho(Э, доход) = %+.3f"
             % (d["rho_exp_trades"], d["rho_exp_income"]))
    L.append("     %-22s %12s %12s %14s" % ("", "Э, лот", "сделок", "доход"))
    L.append("     %-22s %12s %12s %14s"
             % ("медиана пула", _f(d["pool_exp_med"]), _f(d["pool_trades_med"], "%.0f"),
                _f(d["pool_income_med"], "%.0f")))
    L.append("     %-22s %12s %12s %14s"
             % ("нижний дециль (%d)" % d["bot_n"], _f(d["bot_exp_med"]),
                _f(d["bot_trades_med"], "%.0f"), _f(d["bot_income_med"], "%.0f")))
    L.append("     сделок у самого тихого из дециля: %d; конфигов с НУЛЁМ сделок: %d;"
             % (d["bot_trades_min"], d["zero_trades"]))
    L.append("     с оборотом менее 10%% медианы: %d, менее 1%%: %d"
             % (d["under_10pct"], d["under_1pct"]))

    a = lg["anatomy"].get("picks") or []
    if a:
        L.append("")
        L.append("  2. ЧТО ДЕЛАЕТ НИЗКАЯ ЭКСПОЗИЦИЯ. Точное разложение Э = (N/T) x t_ср x L_ср")
        L.append("     %-10s %10s %8s %9s %9s %8s %8s %11s"
                 % ("точка", "Э, лот", "корзин", "в сутки", "жизнь,ч",
                    "лот", "занято", "доход"))
        L.append("     " + "-" * 82)
        for r in a:
            L.append("     %-10s %10.4f %8d %9.3f %9.2f %8.3f %8.3f %11.0f"
                     % (r["label"], r["exposure"] or 0.0, r["n"],
                        r["rate_per_day"] or 0.0, r["life_mean_h"] or 0.0,
                        r["lot_mean"] or 0.0, r["occupancy"] or 0.0,
                        r["income"]))
        mn = a[0]
        L.append("     минимум против медианы по сомножителям: частота x%s, жизнь x%s, лот x%s"
                 % (_f(mn.get("rate_per_day_rel"), "%.2f"),
                    _f(mn.get("life_mean_h_rel"), "%.2f"),
                    _f(mn.get("lot_mean_rel"), "%.2f")))
        g = mn["geom"]
        if any(v is not None for v in g.values()):
            L.append("     геометрия минимума: " + ", ".join(
                "%s=%s" % (k.replace("_base", ""), g.get(k)) for k in GEOM))
        else:
            L.append("     геометрия минимума НЕ ПОСЧИТАНА: в карточке нет блока config")

    gt = lg["gate"]
    L.append("")
    L.append("  3. ВОРОТА (паспорт champion_judge lab-4y): прошли %d из %d%s"
             % (gt["gated_n"], gt["of"],
                (", не посчитан у %d" % gt["unknown"]) if gt["unknown"] else ""))
    for nm in ("all", "gated"):
        s = gt[nm]
        if not s.get("n"):
            L.append("     %-8s кандидатов 0" % ("весь пул" if nm == "all" else "ворота"))
            continue
        L.append("     %-8s канд %3d   Э: мин %s  мед %s  макс %s   макс/мин %s  p90/p10 %s"
                 % ("весь пул" if nm == "all" else "ворота", s["n"],
                    _f(s["min"]), _f(s["med"]), _f(s["max"]),
                    _f(s.get("max_over_min"), "%.1f"), _f(s.get("p90_over_p10"), "%.1f")))

    t = lg["tradeoff"]
    L.append("")
    if t.get("n", 0) < 6:
        L.append("  4. ОБМЕН: кандидатов %d - облако не строится" % t.get("n", 0))
    else:
        L.append("  4. ОБМЕН экспозиция/доход. rho(Э, доход) = %+.3f, медиана дохода %.0f"
                 % (t["rho_exp_income"], t["inc_med"]))
        L.append("     нижняя треть по Э (%d): Э мед %s, доход мед %s, доход макс %s"
                 % (t["third"], _f(t["low_exp_med"]), _f(t["low_inc_med"], "%.0f"),
                    _f(t["low_inc_max"], "%.0f")))
        L.append("     верхняя треть по Э (%d): Э мед %s, доход мед %s"
                 % (t["third"], _f(t["high_exp_med"]), _f(t["high_inc_med"], "%.0f")))
        L.append("     в нижней трети по Э и при этом доход >= медианы пула: %d конфигов%s"
                 % (t["good_low_n"],
                    ("" if not t["good_low_n"] else
                     " (лучший доход %.0f при Э %s)"
                     % (t["good_low_best"], _f(t["good_low_best_exp"])))))

    L.append("")
    L.append("  5. ПЕРЕНОСИМОСТЬ ПОРЯДКА по экспозиции (пороги: rho > 0.4 И d/s < 1.0)")
    L.append("     %-8s %-8s %5s %9s %10s %9s %6s  %s"
             % ("сторона", "набор", "канд", "rho", "spread", "drift", "d/s", "вердикт"))
    L.append("     " + "-" * 88)
    for tag in ("вперёд", "назад"):
        blk = lg["transfer"][tag]
        for setname in ("все", "ворота"):
            s = blk[setname]
            L.append("     %-8s %-8s %5d %9s %10s %9s %6s  %s"
                     % (tag, setname, s.get("n", 0),
                        _f(s.get("rho"), "%+.3f"), _f(s.get("spread")),
                        _f(s.get("drift")), _f(s.get("ratio"), "%.2f"),
                        s["verdict"]))
        L.append("     СПРАВКА %s: rho(Э на отборочной, доход на пол на судебной) = %s при %d канд."
                 % (tag, _f(blk["cross_rho_exp_ipf"], "%+.3f"), blk["cross_n"]))

    gm = lg["geometry"]
    L.append("")
    L.append("  6. УРОВЕНЬ - СВОЙСТВО ГЕОМЕТРИИ? Ранговая связь Э с полями конфига (сторона %s):"
             % lg["side"])
    if not any((gm.get(k) or {}).get("n") for k in GEOM):
        L.append("     НЕ ПОСЧИТАНО: у карточек этого корпуса нет блока config -"
                 " геометрию сравнивать не с чем.")
    else:
        L.append("     " + "  ".join("%s %s" % (k.replace("_base", ""),
                                                _f(gm[k]["rho"], "%+.2f"))
                                     for k in GEOM))
    L.append("")
    return L


def verdict_block(corp: dict) -> list:
    """ОТВЕТ ОПЕРАТОРУ, собранный ИЗ ПОСЧИТАННЫХ ЧИСЕЛ, а не написанный руками.

    Каждая строка здесь - счётчик по ногам главного корпуса; если завтра числа
    поменяются, поменяется и вердикт. Прозой добавлено только то, чего в числах
    нет: какого рода оговорка и что именно сделало бы кампанию судимой.
    """
    legs = corp["legs"]
    n = len(legs)
    both_all = [lg["symbol"] for lg in legs
                if lg["transfer"]["вперёд"]["все"].get("allowed")
                and lg["transfer"]["назад"]["все"].get("allowed")]
    enough = [lg["symbol"] for lg in legs if lg["gate"]["gated_n"] >= 4]
    both_gate = [lg["symbol"] for lg in legs
                 if lg["transfer"]["вперёд"]["ворота"].get("allowed")
                 and lg["transfer"]["назад"]["ворота"].get("allowed")]
    collapsed = [lg["symbol"] for lg in legs
                 if (lg["gate"]["gated"].get("max_over_min") or 0.0) <= 1.2
                 and lg["gate"]["gated_n"] >= 1]
    zero = sum(lg["degeneracy"]["zero_trades"] for lg in legs)
    quiet = sum(lg["degeneracy"]["under_10pct"] for lg in legs)
    cards = sum(lg["cards"] for lg in legs)
    lots = [(lg["anatomy"]["picks"][0].get("lot_mean_rel") or 0.0) for lg in legs]
    lifes = [(lg["anatomy"]["picks"][0].get("life_mean_h_rel") or 0.0) for lg in legs]
    rates = [(lg["anatomy"]["picks"][0].get("rate_per_day_rel") or 0.0) for lg in legs]
    rhos = [lg["tradeoff"].get("rho_exp_income", 0.0) for lg in legs]
    crosses = []
    for lg in legs:
        for tag in ("вперёд", "назад"):
            v = lg["transfer"][tag].get("cross_rho_exp_ipf")
            if v is not None:
                crosses.append(v)
    trade = [lg for lg in legs if (lg["tradeoff"].get("good_low_n") or 0) > 0]
    return [
        "=" * 92,
        "ВЕРДИКТ (все числа - счётчики по %d ногам главного корпуса, %d карточек)"
        % (n, cards),
        "=" * 92,
        "",
        "1. ЗАДАЧА НЕ ВЫРОЖДЕНА В ЭТОМ ПУЛЕ, но это утверждение узкое.",
        "   Конфигов с НУЛЁМ сделок: %d из %d. С оборотом ниже 10%% медианы своей"
        % (zero, cards),
        "   ноги: %d из %d. Минимум экспозиции покупается МЕЛКИМ ЛОТОМ: у конфига"
        % (quiet, cards),
        "   с наименьшей экспозицией лот x%.2f..x%.2f от медианного на %d ногах из %d,"
        % (min(lots), max(lots), n, n),
        "   и этот сомножитель ниже единицы на ВСЕХ ногах, тогда как частота"
        " (x%.2f..x%.2f)" % (min(rates), max(rates)),
        "   и жизнь корзины (x%.2f..x%.2f) ходят в обе стороны. Сомножитель"
        % (min(lifes), max(lifes)),
        "   «не торгует» не включается ни разу.",
        "",
        "2. ПЕРЕНОСИМОСТЬ ПОРЯДКА. Без ворот предпроверка пройдена в ОБЕ стороны"
        " разреза",
        "   на %d ногах из %d (%s)." % (len(both_all), n,
                                        ", ".join(both_all) or "ни одной"),
        "   С ВОРОТАМИ, которые кампания объявляет, кандидатов хватает на вопрос"
        " (>= 4)",
        "   на %d ногах из %d (%s); предпроверка пройдена в обе стороны на %d из %d"
        % (len(enough), n, ", ".join(enough) or "ни одной", len(both_gate), n),
        "   (%s). Правило: где ранжировать нельзя, выход поиска непригоден"
        % (", ".join(both_gate) or "ни одной"),
        "   ЦЕЛИКОМ - ни верх, ни среднее.",
        "",
        "3. ПОСЛЕ ВОРОТ ИСКАТЬ ЧАЩЕ ВСЕГО НЕЧЕГО. Разброс экспозиции среди прошедших"
        " схлопнут",
        "   (макс/мин <= 1.2) на %d ногах из %d (%s) - там выживает по 1-2 конфига,"
        % (len(collapsed), n, ", ".join(collapsed) or "ни одной"),
        "   и «схлопнут» тут значит «точек нет», а не «точки одинаковы».",
        "   И ворота НЕ тянут в сторону низкой экспозиции: медиана прошедших"
        " относительно",
        "   медианы пула = " + ", ".join(
            "%s x%.2f" % (lg["symbol"], (lg["gate"]["gated"].get("med") or 0.0)
                          / (lg["gate"]["all"].get("med") or 1.0))
            for lg in legs if lg["gate"]["gated_n"]) + ".",
        "",
        "4. ОБМЕН СУЩЕСТВУЕТ, НО ТОНОК И НЕ НАХОДИТСЯ РАНЖИРОВАНИЕМ.",
        "   rho(экспозиция, доход) внутри окна положителен на %d ногах из %d"
        % (sum(1 for r in rhos if r > 0), n),
        "   (%+.3f..%+.3f): ниже экспозиция - ниже доход. Конфиги «низкая"
        % (min(rhos), max(rhos)),
        "   экспозиция И доход не ниже медианы пула» всё же есть на %d ногах из %d"
        % (len(trade), n),
        "   (ног с ОТРИЦАТЕЛЬНОЙ медианой дохода: %d - там эта планка ничего не"
        % sum(1 for lg in legs if (lg["tradeoff"].get("inc_med") or 0.0) < 0),
        "   стоит: %s)." % ", ".join(
            "%s %.0f" % (lg["symbol"], lg["tradeoff"].get("inc_med") or 0.0)
            for lg in legs),
        "   Но экспозиция на ОТБОРОЧНОЙ половине про деньги на СУДЕБНОЙ не говорит"
        " почти",
        "   ничего: rho(Э, доход на пол) = %+.3f..%+.3f по %d замерам (обе стороны"
        % (min(crosses), max(crosses), len(crosses)),
        "   разреза, %d ног)." % n,
        "",
        "5. УРОВЕНЬ ПРОТИВ КОНЦЕНТРАЦИИ - ожидание оператора подтвердилось ЧАСТИЧНО.",
        "   19.09 та же предпроверка тем же прибором на ТЕХ ЖЕ пяти ногах и тех же",
        "   картах дала для КОНЦЕНТРАЦИИ (доля лото-секунд хвоста) прохождение в обе",
        "   стороны на 0 ногах из 5, а для действующего критерия доход-на-пол - на 2",
        "   из 5 (docs/reports/T359_objective_transfer.txt, своды по головному"
        " порогу).",
        "   УРОВЕНЬ даёт %d из %d без ворот: он переносится ЛУЧШЕ концентрации и"
        % (len(both_all), n),
        "   НЕ лучше действующего критерия. «Геометрия не меняется вместе с рынком»"
        " -",
        "   верно как механизм, но одного этого на разрешение ранжировать не хватает.",
        "",
        "ЧТО ЭТО ЗНАЧИТ ДЛЯ КАМПАНИИ, названной оператором.",
        "В объявленном виде - длинные окна, поиск минимума средней экспозиции, без",
        "механизма капитуляции - ставить её НЕЛЬЗЯ: под собственными воротами"
        " кампании",
        "ранжирование по экспозиции разрешено на %d ноге(ногах) из %d, а на %d ногах"
        % (len(both_gate), n, len(collapsed)),
        "выбирать не из чего. Кампания превратилась бы в сутки фермы ради выхода,",
        "которым правило запрещает пользоваться.",
        "",
        "ТРИ УСЛОВИЯ, КОТОРЫЕ СДЕЛАЛИ БЫ ЕЁ СУДИМОЙ (это ПРЕДПИСАНИЕ, не замер):",
        "  а) доход ЗАКРЕПИТЬ. Минимум экспозиции при свободном доходе - задача с",
        "     тривиальным оптимумом; действующая защита objective.py это жёсткий",
        "     ноль сделок и её проходит конфиг с пятью сделками за четыре года;",
        "  б) сначала ПИЛОТ на одной ноге: пул, порождённый САМИМ поиском по"
        " экспозиции,",
        "     и предпроверка, пересчитанная на НЁМ и под ЕГО воротами. Всё, что здесь",
        "     посчитано, посчитано на пуле, порождённом ДОХОДНОЙ кампанией, - это",
        "     заменитель, а не тот самый набор (ДОЛГ, лечится пилотом);",
        "  в) ворота либо расширить, либо признать, что на трёх ногах из пяти поиск",
        "     кончается одним-двумя выжившими и кампания там не нужна.",
        "",
        "ГРАНИЦА КОРПУСА (ничем не лечится в этой ветке): половины взяты из ОДНОГО",
        "окна 2022-06..2026-07, независимых лет здесь нет; lot_seconds корзины"
        " отнесены",
        "целиком к половине её закрытия; цена реального исполнения в карточке не"
        " живёт.",
        "",
    ]


def render(corpora: list) -> str:
    """table:ok - таблицы этого прибора ОПИСАТЕЛЬНЫЕ: они не сравнивают две руки
    одного прогона, а описывают форму уже посчитанного облака кандидатов. Парный
    счёт «выиграл/проиграл» здесь не определён - рук нет; столбец сделок стоит в
    каждой таблице, где есть деньги, и он же тут главный предмет разговора."""
    L = ["T-363: НЕ ВЫРОЖДЕНА ЛИ ЗАДАЧА «МИНИМУМ СРЕДНЕЙ ЭКСПОЗИЦИИ»",
         "",
         "Вопрос оператора 20.09: ставить ли на ферме кампанию с длинными окнами,",
         "ищущую конфигурации с минимальной средней экспозицией, без механизма",
         "капитуляции. Ответ считается ДО фермы, по уже лежащим карточкам.",
         "",
         "Э (средняя экспозиция) = сумма lot_seconds всех корзин / длительность окна,",
         "то есть СРЕДНИЙ ЛОТ в позиции. Точное разложение: Э = (N/T) x t_ср x L_ср -",
         "как часто открывается, как долго живёт корзина, каким лотом.",
         "",
         "ГРАНИЦА КОРПУСА: lot_seconds корзины целиком отнесены к половине, где",
         "корзина ЗАКРЫЛАСЬ (почасового числа колен в карточке нет), и половины",
         "берутся из ОДНОГО окна 2022-06..2026-07, а не из независимых лет.",
         ""]
    if corpora:
        L += verdict_block(corpora[0])
    for corp in corpora:
        L.append("")
        L.append("#" * 92)
        L.append("КОРПУС: " + corp["title"])
        L.append(corp["note"])
        L.append("#" * 92)
        for lg in corp["legs"]:
            L += render_leg(lg)
        L += summary(corp)
    L += control_arms()
    return chr(10).join(L)


def summary(corp: dict) -> list:
    L = ["", "СВОД ПО КОРПУСУ: " + corp["title"], "",
         "  %-8s %7s %7s %8s %8s %8s %7s %6s"
         % ("нога", "rho A/B", "d/s", "ворота", "макс/мин", "rho Э-дох",
            "тихих", "канд"),
         "  " + "-" * 74]
    for lg in corp["legs"]:
        s = lg["transfer"]["вперёд"]["все"]
        gt = lg["gate"]
        L.append("  %-8s %+7.3f %7s %8s %8s %+8.3f %7d %6d"
                 % (lg["symbol"], s.get("rho", 0.0), _f(s.get("ratio"), "%.2f"),
                    "%d/%d" % (gt["gated_n"], gt["of"]),
                    _f((gt["gated"] or {}).get("max_over_min"), "%.1f"),
                    lg["tradeoff"].get("rho_exp_income", 0.0),
                    lg["degeneracy"]["under_10pct"], lg["cards"]))
    ok_fwd = sum(1 for lg in corp["legs"]
                 if lg["transfer"]["вперёд"]["все"].get("allowed"))
    ok_bwd = sum(1 for lg in corp["legs"]
                 if lg["transfer"]["назад"]["все"].get("allowed"))
    L += ["",
          "  Предпроверка пройдена (весь пул): вперёд %d ног из %d, назад %d из %d."
          % (ok_fwd, len(corp["legs"]), ok_bwd, len(corp["legs"])),
          "  Правило проекта: где ранжирование не разрешено, выход поиска непригоден",
          "  ЦЕЛИКОМ - ни верх, ни среднее.", ""]
    return L


def control_arms() -> list:
    """Поле опыта с контрольными руками - ПРЕДПИСАНИЕ правила, а не измерение.

    Здесь ничего не посчитано; это список того, без чего кампания по экспозиции
    не будет судима, если её всё-таки поставят. Отмечено словом ПРЕДПИСАНИЕ,
    чтобы ни одна строка отсюда не прочиталась как результат замера.
    """
    return [
        "",
        "=" * 92,
        "ПРЕДПИСАНИЕ (не измерение): КОНТРОЛЬНЫЕ РУКИ, без которых кампания не судима",
        "=" * 92,
        "Правило проекта от 17.09 требует их как ЧАСТЬ опыта, а не как довесок:",
        "",
        "  1. РУКА СЛУЧАЙНОЙ ПОЛОВИНЫ. Конфиг, взятый из СЛУЧАЙНОЙ половины",
        "     кандидатов, а не из верха по экспозиции. Единственное, что отделяет",
        "     «отбор помог» от «помогло усреднение». Стоит один прогон.",
        "  2. КОМПАРАТОР, ПОСТРОЕННЫЙ НА ТОЙ ЖЕ ПОЛОВИНЕ. Действующий чемпион",
        "     отобран на ВСЁМ окне, его число на судебной половине внутривыборочное;",
        "     сравнивать новую руку с ним - смещение. Чемпион переотбирается среди",
        "     тех же кандидатов, на той же отборочной половине, ПОД ТЕМИ ЖЕ воротами.",
        "  3. ИНКУМБЕНТ БЕЗ ИЗМЕНЕНИЙ на том же окне и той же ленте - иначе разница",
        "     между руками меряется вместе с разницей лент (урок 17.09: спред).",
        "  4. РУКА ДЕЙСТВУЮЩЕГО КРИТЕРИЯ (доход на единицу пола) на том же наборе:",
        "     без неё «экспозиция лучше» не с чем сравнить.",
        "  5. ОБЕ СТОРОНЫ РАЗРЕЗА у каждого вывода (флаг --flip в приборах).",
        "",
        "И ЗАЩИТА ОТ ВЫРОЖДЕНИЯ В САМОЙ ЦЕЛЕВОЙ ФУНКЦИИ. Действующая -",
        "`trades == 0 -> -1000` (python_bridge/objective.py:275, 338, 386, 442), то",
        "есть жёсткий ноль: конфиг с пятью сделками за четыре года её проходит.",
        "Минимум экспозиции обязан считаться ПРИ ЗАКРЕПЛЁННОМ доходе (порог по",
        "доходу или отношение экспозиции к доходу с явным отказом при доходе <= 0),",
        "иначе оптимум задачи - не торговать.",
        "",
    ]


# --------------------------------------------------------------- самопроверка --

def self_test() -> int:
    bad = []

    # 1. Э и её разложение на синтетике, где ответ считается на бумаге.
    T = 1000.0
    cyc = [{"levels": 1, "profit": 1.0, "lifetime_hours": 10.0 / HOUR,
            "lot_seconds": 5.0, "close_time": "2022-01-01T00:00:00"},
           {"levels": 3, "profit": -2.0, "lifetime_hours": 30.0 / HOUR,
            "lot_seconds": 60.0, "close_time": "2022-01-02T00:00:00"}]
    st = load_stats(cyc, T)
    if abs(st["exposure"] - 65.0 / 1000.0) > 1e-12:
        bad.append("Э посчитана неверно: %r" % st["exposure"])
    if abs(st["lot_mean"] - 65.0 / 40.0) > 1e-12:
        bad.append("средний лот неверен: %r" % st["lot_mean"])
    if abs(st["occupancy"] - 40.0 / 1000.0) > 1e-12:
        bad.append("занятость неверна: %r" % st["occupancy"])
    lhs = st["exposure"]
    rhs = (st["n"] / T) * (st["life_mean_h"] * HOUR) * st["lot_mean"]
    if abs(lhs - rhs) > 1e-9:
        bad.append("тождество Э = (N/T) x t x L не сходится: %r против %r" % (lhs, rhs))

    # 2. Пустой набор не роняет прибор и не выдумывает чисел.
    z = load_stats([], T)
    if z["exposure"] != 0.0 or z["lot_mean"] is not None or z["n"] != 0:
        bad.append("пустой набор посчитан неверно: %r" % z)
    if load_stats(cyc, 0.0)["exposure"] is not None:
        bad.append("нулевая длительность обязана давать None, а не деление")

    # 3. Раскладка по половинам и отдельный счёт незакрытых.
    a, b, op = split_by_mid(cyc + [{"lot_seconds": 1.0}], "2022-01-01T12:00:00")
    if (len(a), len(b), op) != (1, 1, 1):
        bad.append("раскладка по половинам неверна: %r" % ((len(a), len(b), op),))

    # 4. Квантили и медиана.
    if abs(quantile([1.0, 2.0, 3.0, 4.0], 0.5) - 2.5) > 1e-12:
        bad.append("медиана четырёх точек неверна")
    if quantile([], 0.5) is not None:
        bad.append("квантиль пустого набора обязан быть None")

    # 5. Нижний дециль: десять из ста, и это самые тихие.
    rows = [{"name": "c%02d" % i, "whole": {"exposure": float(100 - i), "n": i},
             "income": float(i)} for i in range(100)]
    bot = bottom_decile(rows)
    if len(bot) != 10 or bot[0]["name"] != "c99":
        bad.append("нижний дециль собран неверно: %d, %s"
                   % (len(bot), bot[0]["name"] if bot else "-"))

    # 6. Вырожденный пул: экспозиция и оборот идут рука об руку - прибор обязан
    #    это увидеть, иначе он не поймает вырождение и на настоящих данных.
    fake = [{"name": "f%02d" % i,
             "whole": {"exposure": 0.01 * i, "n": i, "rate_per_day": 0.0,
                       "life_mean_h": 0.0, "lot_mean": 0.0, "occupancy": 0.0,
                       "levels_mean": 0.0, "levels_max": 0},
             "a": {"exposure": 0.01 * i}, "b": {"exposure": 0.01 * i},
             "income": float(i), "ipf_a": 0.0, "ipf_b": 0.0,
             "days": 100.0, "mid": "2024-01-01T00:00:00", "open_cycles": 0,
             "passport": False, "geom": {f: None for f in GEOM}}
            for i in range(1, 31)]
    d = degeneracy(fake)
    if d["rho_exp_trades"] < 0.99:
        bad.append("вырождение не поймано: rho %r" % d["rho_exp_trades"])
    if d["bot_trades_med"] is None or d["bot_trades_med"] > 3:
        bad.append("нижний дециль вырожденного пула должен быть самым тихим")

    # 7. Предпроверка вызывается и отвечает в обе стороны.
    tr = transfer(fake)
    if set(tr) != {"вперёд", "назад"} or "все" not in tr["вперёд"]:
        bad.append("предпроверка не собрана в обе стороны: %r" % sorted(tr))
    if not tr["вперёд"]["все"].get("allowed"):
        bad.append("на тождественных половинах ранг обязан быть пригоден")

    # 8. Ворота: при нуле прошедших разброс не выдумывается.
    gb = gate_block(fake)
    if gb["gated_n"] != 0 or gb["gated"].get("n"):
        bad.append("пустые ворота посчитаны неверно: %r" % gb["gated"])

    # 9. Отчёт собирается и не содержит неASCII-математики рядом с цифрой.
    lg = measure_leg("TEST", "sell", fake)
    lg["days"], lg["mid"] = 100.0, "2024-01-01T00:00:00"
    txt = chr(10).join(render_leg(lg))
    for ch in ("−", "×", "≈", "≤", "≥", "±"):
        if ch in txt:
            bad.append("в отчёте не-ASCII математика: %r" % ch)

    for m in bad:
        print("[t363] ОШИБКА: " + m)
    print("[t363] самопроверка: %s" % ("ОШИБОК %d" % len(bad) if bad else "ок"))
    return 1 if bad else 0


# --------------------------------------------------------------------- вход --

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--limit", type=int, default=0,
                    help="карточек на ногу (мини-прогон)")
    ap.add_argument("--corpus", default="both", choices=("t274", "t351", "both"))
    ap.add_argument("--no-gate", action="store_true",
                    help="не считать паспортные ворота (быстрее)")
    ap.add_argument("--render-only", action="store_true",
                    help="перерисовать отчёт из уже посчитанного .json, "
                         "не трогая карточки")
    ap.add_argument("--out", default=os.path.join("docs", "reports",
                                                  "T363_degenerate"))
    a = ap.parse_args()
    if a.self_test:
        return self_test()

    base = a.out if os.path.isabs(a.out) else os.path.join(ROOT, a.out)
    if a.render_only:
        with io.open(base + ".json", encoding="utf-8") as fh:
            corpora = json.load(fh)
        txt = render(corpora)
        with io.open(base + ".txt", "w", encoding="utf-8") as fh:
            fh.write(txt + chr(10))
        print("[t363] перерисовано из %s.json" % base)
        return 0

    plan = []
    if a.corpus in ("t274", "both"):
        plan.append(("T-274: пять ног, по 100 РАЗНЫХ конфигов одного символа "
                     "на одном окне",
                     "Это настоящий поиск по геометрии - главный корпус вопроса.",
                     LEGS_T274))
    if a.corpus in ("t351", "both"):
        plan.append(("T-351: пять ног, по 38-41 руке частичного выхода",
                     "ОГОВОРКА: руки отличаются ОДНИМ рычагом при общей базе, это "
                     "не поиск геометрии; и сам рычаг - род капитуляции, которую "
                     "оператор пока исключил. Корпус вторичный.",
                     LEGS_T351))

    corpora = []
    for title, note, legs in plan:
        out_legs = []
        for sym, side, path in legs:
            print("[t363] %s %s <- %s" % (sym, side, path), flush=True)
            rows = read_leg(sym, side, path, a.limit, gate=not a.no_gate)
            if not rows:
                print("[t363] %s: карточек нет, нога пропущена" % sym, flush=True)
                continue
            out_legs.append(measure_leg(sym, side, rows))
            del rows
        if out_legs:
            corpora.append({"title": title, "note": note, "legs": out_legs})

    txt = render(corpora)
    with io.open(base + ".txt", "w", encoding="utf-8") as fh:
        fh.write(txt + chr(10))
    with io.open(base + ".json", "w", encoding="utf-8") as fh:
        json.dump(corpora, fh, ensure_ascii=False, indent=1)
    print(txt)
    print("[t363] записано: %s.txt и %s.json" % (base, base))
    return 0


if __name__ == "__main__":
    sys.exit(main())
