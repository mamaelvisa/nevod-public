# -*- coding: utf-8 -*-
"""ПОПУТНЫЙ ОРДЕР У НИЖНЕГО КОЛЕНА: ТОЖДЕСТВО, ЧАСТОТА, ЦЕНА (T-368, ветка 1).

ЗАЧЕМ. Оператор 20.09: "открывать ордер не в противоположном направлении, а по
нему". У корзины, дошедшей до колена n, рядом с нижним коленом открывается ЕЩЁ
ОДИН независимый ордер в ТУ ЖЕ сторону крупным лотом. Встречная форма закрыта
тождеством (T-306): встречный ордер полным лотом, додержанный до закрытия
корзины, тождествен закрытию корзины сейчас. Здесь считается зеркальная.

ЧТО СЧИТАЕТ ПРИБОР - ТРИ СЛОЯ, И НИ ОДИН НЕ ЗАМЕНЯЕТ ДРУГОЙ.

1. ТОЖДЕСТВО (--identity). Корзина buy, лоты l_i по ценам p_i, весь лот W,
   безубыток A = sum(p_i*l_i)/W, нижнее колено P_h, закрытие на цене C.
     деньги корзины        = W*(C - A)                       (= W*tp при C=A+tp)
     встречный лотом H     = -H*(C - P_h)
     ПОПУТНЫЙ лотом w      = +w*(C - P_h)
   При H=w=W и C=A+tp: встречный итог -W*(A - P_h) - тейк сократился ПОЛНОСТЬЮ;
   попутный итог +W*(A - P_h) + 2*W*tp. Прибавка попутного +W*(A + tp - P_h)
   ровно противоположна прибавке встречного. ТЕЙК У ПОПУТНОГО НЕ СОКРАЩАЕТСЯ:
   он входит в прибавку, и это единственная несимметрия пары.

2. ГЕОМЕТРИЯ (G(n,j)). Прибавка попутного зависит ТОЛЬКО от того, где корзина
   закроется, а закрывается она на своём безубытке плюс ярусный тейк, и
   безубыток УЕЗЖАЕТ ВНИЗ с каждым новым коленом. Если после колена n корзина
   добавила ещё j колен, попутный ордер берёт
     G(n,j) = (dist_n - distA(n+j)) + tp(n+j)   пипсов на лот,
   где dist - расстояние вниз от колена 1, distA - лотовзвешенное среднее.
   G(n,0) = d(n) + tp(n) > 0; G убывает с j и становится ОТРИЦАТЕЛЬНОЙ, как
   только безубыток уехал ниже колена n больше, чем на тейк. Лестница строится
   тем же переходом конфиг -> движковые поля, что у воркера (t357_knee_geometry).

3. ЧАСТОТА (по карточкам). P(j | корзина дошла до n) берётся из cycles[]
   карточки чемпиона: levels у цикла - это его МАКСИМАЛЬНАЯ достигнутая
   глубина. Отсюда прибавка к доходу по каждой ноге - суммой по КОРЗИНАМ, а не
   средним, и прибавка к полу: попутный ордер несёт свою плавающую
   X*(dist_m - dist_n0) в самой глубокой точке той же корзины.

ЧЕГО ПРИБОР НЕ ДЕЛАЕТ И НЕ МОЖЕТ (названо, а не спрятано):
  * момент колена n он берёт НОМИНАЛЬНЫЙ (шаг за шагом от колена 1). Движок
    якорит следующий шаг на ФАКТИЧЕСКОЙ цене заполнения (tick_core:2569), и
    проскок накапливается - номинальная лестница систематически мельче
    движковой. Это смещение НЕ измерено нигде; здесь оно входит в оценку
    одинаково в обе руки (и в базу, и в попутный ордер), потому что обе
    считаются на ОДНОЙ лестнице;
  * ворота свободной маржи в карточном пути выключены
    (supervisor_worker.py:155), поэтому попутный ордер в модели открывается
    бесплатно. Прибор считает требуемую маржу ОТДЕЛЬНО и печатает её;
  * пол ноги здесь - максимум плавающей ОДНОЙ корзины по номинальной
    лестнице, а судейский пол это |сумма по сторонам минимумов часовой
    плавающей| (t159_v2_judge.floor_of). Прибор печатает ОБА и их отношение.

Запуск:
    python -X utf8 scripts/t368_alongside.py --self-test
    python -X utf8 scripts/t368_alongside.py --identity
    python -X utf8 scripts/t368_alongside.py --legs
    python -X utf8 scripts/t368_alongside.py --legs --n0 6 --json out.json
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

SPREAD_FILE = os.path.join(ROOT, "docs", "reports", "T215_tape_spreads.json")
N0_GRID = (3, 4, 5, 6, 7, 8)


# ---------------------------------------------------------------------------
# 1. тождество
# ---------------------------------------------------------------------------

def basket_money(orders, close_price, is_buy=True):
    """Деньги корзины в лото-ценовых единицах: sum(lot*(close-open)) для buy."""
    s = 1.0 if is_buy else -1.0
    return sum(l * s * (close_price - p) for p, l in orders)


def breakeven(orders):
    W = sum(l for _, l in orders)
    return sum(p * l for p, l in orders) / W, W


def counter_increment(close_price, deepest_price, lot, is_buy=True):
    """Прибавка ВСТРЕЧНОГО ордера (sell при buy-корзине), открытого на нижнем
    колене и додержанного до закрытия корзины."""
    s = 1.0 if is_buy else -1.0
    return -lot * s * (close_price - deepest_price)


def co_increment(close_price, deepest_price, lot, is_buy=True):
    """Прибавка ПОПУТНОГО ордера при тех же условиях."""
    s = 1.0 if is_buy else -1.0
    return lot * s * (close_price - deepest_price)


def identity_check(trials=2000, seed=368, breakeven_fn=breakeven):
    """Численная проверка обоих тождеств на случайных корзинах.

    breakeven_fn подменяется самопроверкой на заведомо сломанный (среднее без
    веса по лоту) - тогда проверка ОБЯЗАНА покраснеть.
    """
    rnd = random.Random(seed)
    worst_counter = 0.0
    worst_mirror = 0.0
    worst_tpfree = 0.0
    for _ in range(int(trials)):
        n = rnd.randint(2, 12)
        p0 = rnd.uniform(0.5, 2.0)
        step = rnd.uniform(1e-4, 5e-3)
        mult = rnd.uniform(1.0, 2.5)
        lot = rnd.uniform(0.01, 0.1)
        orders, price = [], p0
        for i in range(n):
            orders.append((price, lot * mult ** i))
            price -= step * (1.0 + 0.1 * i)
        A, W = breakeven_fn(orders)
        P_h = orders[-1][0]
        tp = rnd.uniform(1e-4, 3e-3)
        C = A + tp
        base = basket_money(orders, C)
        # (1) встречный полным лотом: итог = -W*(A - P_h), тейка нет
        tot_counter = base + counter_increment(C, P_h, W)
        worst_counter = max(worst_counter, abs(tot_counter - (-W * (A - P_h))))
        # (1a) тот же итог при ДРУГОМ тейке - тейк обязан сократиться
        tp2 = tp * rnd.uniform(0.2, 5.0)
        C2 = A + tp2
        tot_counter2 = basket_money(orders, C2) + counter_increment(C2, P_h, W)
        worst_tpfree = max(worst_tpfree, abs(tot_counter2 - tot_counter))
        # (2) попутный полным лотом: итог = +W*(A - P_h) + 2*W*tp,
        #     прибавка ровно зеркальна встречной
        tot_co = base + co_increment(C, P_h, W)
        worst_mirror = max(worst_mirror,
                           abs(tot_co - (W * (A - P_h) + 2.0 * W * tp)))
        worst_mirror = max(worst_mirror,
                           abs(co_increment(C, P_h, W) + counter_increment(C, P_h, W)))
    return {"counter_total": worst_counter, "tp_free": worst_tpfree,
            "mirror": worst_mirror}


def _bad_breakeven(orders):
    """ПОДСУНУТАЯ ПОЛОМКА для самопроверки: среднее цен без веса по лоту."""
    W = sum(l for _, l in orders)
    return sum(p for p, _ in orders) / len(orders), W


# ---------------------------------------------------------------------------
# 2. геометрия
# ---------------------------------------------------------------------------

def leg_ladder(card_config, symbol, side, depth):
    import t357_knee_geometry as kg
    cfg, st = kg.build_settings(card_config, symbol, side)
    base_lot = float(getattr(cfg, "lots_base_%s" % side))
    cap = float(getattr(cfg, "max_lot_base_%s" % side))
    rows = kg.ladder(st, base_lot, cap, depth)
    return cfg, st, rows


def dist_breakeven(rows, upto):
    """Лотовзвешенное расстояние безубытка от колена 1 при глубине upto."""
    sub = rows[:upto]
    W = sum(r["lot"] for r in sub)
    return sum(r["lot"] * r["dist_pips"] for r in sub) / W, W


def co_gain_pips(st, rows, n0, m):
    """G(n0, m-n0) в пипсах на лот: сколько берёт попутный ордер, открытый на
    колене n0, если корзина закрылась, дойдя до глубины m."""
    import t357_knee_geometry as kg
    distA, _ = dist_breakeven(rows, m)
    return (rows[n0 - 1]["dist_pips"] - distA) + float(kg.tp_at(st, m))


def basket_float_pips(rows, m, extra_pips=0.0):
    """Плавающая корзины (лото-пипсы) при цене на уровне колена m (+extra)."""
    mkt = rows[m - 1]["dist_pips"] + float(extra_pips)
    return sum(r["lot"] * (mkt - r["dist_pips"]) for r in rows[:m])


# ---------------------------------------------------------------------------
# 3. частота по карточкам
# ---------------------------------------------------------------------------

def depth_counts(cycles, direction):
    """{глубина: [закрытых, незакрытых]} по циклам одной стороны."""
    out = {}
    for c in cycles:
        if int(c.get("direction", 0)) != direction:
            continue
        lv = int(c.get("levels") or 0)
        if lv <= 0:
            continue
        slot = out.setdefault(lv, [0, 0])
        slot[0 if c.get("closed") else 1] += 1
    return out


def hazard_rows(counts):
    """h(n) = P(дойдёт до n+1 | дошла до n), по всем циклам стороны."""
    if not counts:
        return []
    mx = max(counts)
    tot = {n: sum(sum(v) for k, v in counts.items() if k >= n) for n in range(1, mx + 1)}
    rows = []
    for n in range(1, mx + 1):
        at = tot[n]
        if not at:
            continue
        deeper = tot.get(n + 1, 0)
        rows.append({"n": n, "reached": at, "closed_here": at - deeper,
                     "hazard": deeper / at if at else 0.0})
    return rows


# ---------------------------------------------------------------------------
# 4. сборка по ноге
# ---------------------------------------------------------------------------

def load_spreads():
    try:
        with open(SPREAD_FILE, encoding="utf-8") as fh:
            return {k: float(v.get("median_pips") or 0.0) for k, v in json.load(fh).items()}
    except Exception:                                            # noqa: BLE001
        return {}


def judge_floor_sides(tr):
    """Судейский пол по сторонам: минимум часовой плавающей каждой стороны."""
    hc = tr.get("hourly_curves") or {}
    out = {}
    for key, d in (("long", 1), ("short", -1)):
        fm = [x for x in ((hc.get(key) or {}).get("floating_min") or []) if x is not None]
        out[d] = abs(min(fm)) if fm else 0.0
    return out


def leg_measure(symbol, n0, lot_rule="W", spreads=None, max_depth=40):
    """Одна нога целиком: доход, пол, сделки - в руке и в базе."""
    """Одна нога (символ, обе стороны) при фиксированной глубине взвода n0."""
    from champions import champion_card
    from python_bridge.catalog import cardfile
    from python_bridge import symbol_spec, tick_cache

    card = cardfile.read_json(champion_card(symbol))
    cfg_dict = card.get("config") or {}
    tr = ((card.get("test_runs") or [{}])[0]) or {}
    cycles = tr.get("cycles") or []
    pip = float(tick_cache.load_pip_size(symbol))
    usd_pip = float(symbol_spec.load(symbol).usd_per_unit_per_lot) * pip
    spread = float((spreads or {}).get(symbol, 0.0))
    jf = judge_floor_sides(tr)

    res = {"symbol": symbol, "n0": n0,
           "income_base": float(tr.get("net_profit_liquidation") or 0.0),
           "trades_base": int(tr.get("trades") or 0),
           "judge_floor": sum(jf.values()), "usd_per_pip_per_lot": usd_pip,
           "spread_pips": spread, "sides": []}
    add_income = 0.0
    add_trades = 0
    floor_before = 0.0
    floor_after = 0.0
    for side, direction in (("buy", 1), ("sell", -1)):
        cfg, st, rows = leg_ladder(cfg_dict, symbol, side, max_depth)
        counts = depth_counts(cycles, direction)
        if not counts:
            continue
        W_n0 = sum(r["lot"] for r in rows[:n0])
        w = W_n0 if lot_rule == "W" else float(rows[n0 - 1]["lot"])
        fired = won = lost = 0
        gain_usd = 0.0
        worst_float_base = 0.0
        worst_float_arm = 0.0
        per_depth = []
        for m in sorted(counts):
            n_closed, n_open = counts[m]
            n_all = n_closed + n_open
            fl = basket_float_pips(rows, m) * usd_pip
            worst_float_base = max(worst_float_base, fl)
            if m >= n0:
                g = co_gain_pips(st, rows, n0, m) - spread
                # незакрытая корзина: попутный помечается по той же цене, по
                # которой корзина стоит на конце ленты - оценка, не замер
                g_open = -(rows[m - 1]["dist_pips"] - rows[n0 - 1]["dist_pips"]) - spread
                gain_usd += w * usd_pip * (g * n_closed + g_open * n_open)
                fired += n_all
                if g > 0:
                    won += n_closed
                else:
                    lost += n_closed
                fl_arm = fl + w * (rows[m - 1]["dist_pips"] - rows[n0 - 1]["dist_pips"]) * usd_pip
                per_depth.append({"m": m, "baskets": n_all, "open": n_open,
                                  "gain_pips": g, "usd": w * usd_pip * g})
            else:
                fl_arm = fl
            worst_float_arm = max(worst_float_arm, fl_arm)
        floor_before += worst_float_base
        floor_after += worst_float_arm
        add_income += gain_usd
        add_trades += fired
        res["sides"].append({
            "side": side, "w_lot": w, "W_at_n0": W_n0,
            "baskets_fired": fired, "won": won, "lost": lost,
            "gain_usd": gain_usd,
            "worst_float_base": worst_float_base, "worst_float_arm": worst_float_arm,
            "hazard": hazard_rows(counts), "per_depth": per_depth,
            "cap_depth": next((r["level"] for r in rows
                               if r["lot"] >= float(getattr(cfg, "max_lot_base_%s" % side))
                               * float(getattr(cfg, "lots_base_%s" % side)) - 1e-12), None),
        })
    # своп попутного ордера - ВЕРХНЯЯ ГРАНИЦА (полная жизнь взведённых корзин),
    # считается тем же price_rows, чтобы формула была одна на прибор
    swap_up = 0.0
    try:
        for pr in price_rows(symbol, n0, spreads=spreads):
            swap_up += pr["swap_usd_trigger"] * pr["events"]
    except Exception:                                            # noqa: BLE001
        swap_up = 0.0
    res["swap_upper"] = swap_up
    res["income_add_swap"] = add_income + swap_up
    res["income_arm"] = res["income_base"] + add_income
    res["income_add"] = add_income
    res["trades_arm"] = res["trades_base"] + add_trades
    res["floor_nominal_base"] = floor_before
    res["floor_nominal_arm"] = floor_after
    # ПОЛ РУКИ - ИЗМЕРЕННЫЙ, а не перенесённый: час минимума часовой плавающей
    # известен, корзина этого часа известна, расстояние цены решается обратной
    # задачей из самой плавающей (floor_coupling). Перенос по номинальной
    # лестнице остаётся рядом отдельным числом floor_k для сверки.
    k = (floor_after / floor_before) if floor_before else 1.0
    try:
        fc = floor_coupling(symbol, n0)
        res["floor_arm_est"] = fc["floor_arm"]
        res["floor_measured"] = True
        res["floor_unresolved"] = sum(1 for s in fc["sides"]
                                      if "нет согласованного" in s["note"])
    except Exception:                                            # noqa: BLE001
        res["floor_arm_est"] = res["judge_floor"] * k
        res["floor_measured"] = False
        res["floor_unresolved"] = None
    res["ratio_base"] = (res["income_base"] / res["judge_floor"]) if res["judge_floor"] else None
    res["ratio_arm"] = (res["income_arm"] / res["floor_arm_est"]) if res["floor_arm_est"] else None
    res["floor_k"] = k
    return res


# ---------------------------------------------------------------------------
# 5. печать
# ---------------------------------------------------------------------------

def render_legs(rows, n0):
    """table:ok - таблица не того рода, что судит verdict_table.render.

    Там много РУК против ОДНОГО контроля на одной ноге, и пол берётся из
    equity_max_drawdown прогона. Здесь строка - это НОГА, у каждой свой
    контроль (её же чемпион), пара строится внутри строки, а пола прогона нет
    вовсе: рука не прогонялась, её доход и пол ВЫЧИСЛЕНЫ на карточке контроля.
    Три обязательных свойства вердиктной таблицы соблюдены и здесь: счёт
    ПАРНЫЙ (по ногам, выиграл/проиграл), доход/пол РАЗЛОЖЕН на обе половины
    (d доход и пол базы/руки стоят отдельными колонками), и есть колонка
    СДЕЛОК - по одной на каждый взвод.
    """
    L = []
    L.append("ПОПУТНЫЙ ОРДЕР У КОЛЕНА n0=%d, ЛОТ = ВЕСЬ ЛОТ КОРЗИНЫ НА ЭТОЙ ГЛУБИНЕ" % n0)
    L.append("=" * 104)
    L.append("%-8s %9s %9s %9s %7s %8s %8s %7s %7s %8s" %
             ("нога", "доход", "d доход", "d со сво", "сделок", "пол база",
              "пол рука", "дох/пол", "то же", "кор+/-"))
    L.append("%-8s %9s %9s %9s %7s %8s %8s %7s %7s %8s" %
             ("", "база", "попутный", "пом(верх)", "+", "", "", "база", "рука", ""))
    L.append("-" * 104)
    wins = losses = ties = 0
    for r in rows:
        fired = sum(s["baskets_fired"] for s in r["sides"])
        won = sum(s["won"] for s in r["sides"])
        lost = sum(s["lost"] for s in r["sides"])
        rb = r["ratio_base"]
        ra = ((r["income_base"] + r["income_add_swap"]) / r["floor_arm_est"]
              if r["floor_arm_est"] else None)
        if rb is None or ra is None:
            mark = "?"
        elif ra > rb * 1.0001:
            mark = "+"; wins += 1
        elif ra < rb * 0.9999:
            mark = "-"; losses += 1
        else:
            mark = "="; ties += 1
        L.append("%-8s %9.0f %+9.0f %+9.0f %7d %8.0f %8.0f %7.2f %7.2f %4d/%-4d %s" %
                 (r["symbol"], r["income_base"], r["income_add"],
                  r["income_add_swap"], r["trades_arm"] - r["trades_base"],
                  r["judge_floor"], r["floor_arm_est"], rb or 0.0, ra or 0.0,
                  won, lost, mark))
    L.append("-" * 104)
    L.append("ПАРНЫЙ СЧЁТ по доход/пол: выиграл %d, проиграл %d, вничью %d из %d ног"
             % (wins, losses, ties, len(rows)))
    return "\n".join(L)


def price_rows(symbol, n0, spreads=None, max_depth=40, own_frac=0.5):
    """ЦЕНА ВЕТКИ на одну ногу: ожидание попутного против ожидания ТОГО ЖЕ
    ЛОТА, добавленного КОЛЕНОМ (пол у них одинаков - тот же лот по той же
    цене), потолок убытка на упоре лестницы и требуемая частота.

    EV_level считается НИЖНЕЙ границей: добавочный лот всегда закрывается
    вместе с корзиной на её ярусном тейке, а то, что корзина при этом
    закрывается РАНЬШЕ (безубыток подвинулся к рынку), здесь не зачтено -
    и это в пользу колена, не против него.
    """
    from champions import champion_card
    from python_bridge.catalog import cardfile
    from python_bridge import symbol_spec, tick_cache
    import t357_knee_geometry as kg

    card = cardfile.read_json(champion_card(symbol))
    cfg_dict = card.get("config") or {}
    tr = ((card.get("test_runs") or [{}])[0]) or {}
    cycles = tr.get("cycles") or []
    pip = float(tick_cache.load_pip_size(symbol))
    usd_pip = float(symbol_spec.load(symbol).usd_per_unit_per_lot) * pip
    spread = float((spreads or {}).get(symbol, 0.0))
    out = []
    for side, direction in (("buy", 1), ("sell", -1)):
        cfg, st, rows = leg_ladder(cfg_dict, symbol, side, max_depth)
        counts = depth_counts(cycles, direction)
        deep = sorted(k for k in counts if k >= n0)
        tot = sum(sum(counts[m]) for m in deep)
        if not tot:
            continue
        W = sum(r["lot"] for r in rows[:n0])
        ev_co = ev_lv = 0.0
        loss_branch = 0.0
        loss_w = 0.0
        p0 = 0.0
        for m in deep:
            p = sum(counts[m]) / tot
            g = co_gain_pips(st, rows, n0, m) - spread
            ev_co += p * g
            ev_lv += p * (float(kg.tp_at(st, m)) - spread)
            if m == n0:
                p0 = p
            if g < 0:
                loss_branch += p * g
                loss_w += p
        ceil_depth = int(getattr(cfg, "max_open_orders_base_%s" % side) or max_depth)
        ceil_depth = max(ceil_depth, n0)
        ceil_depth = min(ceil_depth, max_depth)
        g_ceiling = co_gain_pips(st, rows, n0, ceil_depth) - spread
        g_best = co_gain_pips(st, rows, n0, n0) - spread

        def _fmult(m):
            """Во сколько раз попутный ордер увеличивает плавающую ЭТОЙ корзины
            при цене на уровне колена m. С глубиной множитель ПАДАЕТ: мартингейл
            добавляет лот, а попутный ордер - нет."""
            b = basket_float_pips(rows, m)
            if b <= 0:
                return None
            return (b + W * (rows[m - 1]["dist_pips"] - rows[n0 - 1]["dist_pips"])) / b
        # СВОЯ ЦЕЛЬ (ветка 1б). Цель g < G(n0,0) берётся на ВСЕХ путях, где
        # корзина закрывается на своей глубине (такой путь проходит g по
        # дороге), и ещё на части более глубоких - на тех, где цена отскочила
        # на g и только потом пошла ниже. Отскок внутри шага карточка не
        # несёт, поэтому считаются ГРАНИЦЫ: нижняя - ни одного спасения,
        # верхняя - спасены все.
        g_own = own_frac * g_best
        own_lo = g_own * p0 + loss_branch + sum(
            (sum(counts[m]) / tot) * (co_gain_pips(st, rows, n0, m) - spread)
            for m in deep if m > n0 and (co_gain_pips(st, rows, n0, m) - spread) >= 0)
        own_hi = g_own
        # СВОП - ВЕРХНЯЯ ГРАНИЦА. Попутный ордер висит не дольше самой корзины,
        # поэтому берётся ПОЛНАЯ жизнь взведённых корзин: своп по формуле движка
        # (costs.swap_usd) lot * points_per_day * point * contract, ночей
        # примерно дни x 9/7 (среда тройная). Это ОЦЕНКА сверху, и она
        # печатается рядом с ожиданием, а не спрятана.
        spec = symbol_spec.load(symbol)
        pts = float(spec.swap_long if side == "buy" else spec.swap_short)
        # ПУНКТ, А НЕ ПИПС: своп у брокера задан в ПУНКТАХ в день, а pip у
        # пятизначного символа это 10 пунктов. Через usd_per_unit_per_lot
        # (доллары на единицу цены на лот) пересчёт однозначен.
        usd_night_lot = pts * float(spec.point) * float(spec.usd_per_unit_per_lot)
        lives = [float(c.get("lifetime_hours") or 0.0) for c in cycles
                 if int(c.get("direction", 0)) == direction
                 and int(c.get("levels") or 0) >= n0]
        mean_hours = (sum(lives) / len(lives)) if lives else 0.0
        swap_usd_trigger = W * usd_night_lot * (mean_hours / 24.0) * (9.0 / 7.0)
        m_seen = max(counts)
        f_seen = _fmult(max(m_seen, n0))
        f_ceil = _fmult(ceil_depth)
        out.append({
            "symbol": symbol, "side": side, "n0": n0, "events": tot,
            "W_lot": W, "usd_per_pip_per_lot": usd_pip,
            "ev_co_pips": ev_co, "ev_level_pips": ev_lv,
            "ev_co_usd": ev_co * W * usd_pip, "ev_level_usd": ev_lv * W * usd_pip,
            "p_close_here": p0, "g_best_pips": g_best, "g_ceiling_pips": g_ceiling,
            "ceil_depth": ceil_depth,
            "loss_branch_pips": loss_branch, "p_loss": loss_w,
            "wins_per_ceiling": (-g_ceiling / g_best) if g_best > 0 else None,
            "mean_hours": mean_hours, "swap_usd_trigger": swap_usd_trigger,
            "swap_pts_per_day": pts,
            "own_g_pips": g_own, "own_lo_pips": own_lo, "own_hi_pips": own_hi,
            "max_depth_seen": m_seen, "float_mult_seen": f_seen,
            "float_mult_ceiling": f_ceil,
        })
    return out


def _epoch(ts):
    import numpy as np
    return int(np.datetime64(str(ts)[:26], "s").astype("int64"))


def solve_market_dist(rows, float_pips, max_depth_known, ceiling=None):
    """Обратная задача: на каком расстоянии от колена 1 стояла цена, если
    плавающая корзины равна float_pips лото-пипсов.

    Перебираются глубины k: при цене между коленом k и k+1 открыты ровно k
    колен, и плавающая линейна по x. Возвращается (x, k) первого согласованного
    решения - то есть такого, где найденный x действительно лежит между
    коленом k и коленом k+1. Решения нет -> None (значит, час свёл вместе
    больше одной корзины, и приписывать его одной нельзя).
    """
    for k in range(1, max_depth_known + 1):
        W = sum(r["lot"] for r in rows[:k])
        num = float_pips + sum(r["lot"] * r["dist_pips"] for r in rows[:k])
        x = num / W
        lo = rows[k - 1]["dist_pips"]
        # на УПОРЕ лестницы колена k+1 не существует, и цена уходит сколь
        # угодно глубоко - верхняя граница снимается только там
        at_ceiling = (ceiling is not None and k >= int(ceiling))
        hi = float("inf") if at_ceiling else (
            rows[k]["dist_pips"] if k < len(rows) else float("inf"))
        if lo - 1e-9 <= x <= hi + 1e-9:
            return x, k
    return None


def dist_for_float(rows, k, loss_lotpips):
    """Обратная задача при ИЗВЕСТНОМ числе открытых колен k: расстояние цены от
    колена 1, при котором плавающая корзины равна loss_lotpips лото-пипсов.
    Отрицательный loss = корзина в плюсе, цена выше безубытка - формула та же.
    """
    sub = rows[:k]
    W = sum(r["lot"] for r in sub)
    return (loss_lotpips + sum(r["lot"] * r["dist_pips"] for r in sub)) / W


def floor_coupling(symbol, n0, max_depth=40):
    """ПОЛ - ИЗ ИЗМЕРЕННОЙ ЧАСОВОЙ ПЛАВАЮЩЕЙ, А НЕ ИЗ НОМИНАЛЬНОЙ ЛЕСТНИЦЫ.

    Судейский пол это |сумма по сторонам минимумов часовой плавающей|. Час
    минимума известен (hour_epoch), корзина, стоявшая в этот час, - тоже
    (open_time/close_time циклов). Расстояние цены в этот час решается обратной
    задачей из САМОЙ плавающей. Отсюда прибавка попутного ордера к полу -
    не перенос, а арифметика на измеренном числе.
    """
    from champions import champion_card
    from python_bridge.catalog import cardfile
    from python_bridge import symbol_spec, tick_cache

    card = cardfile.read_json(champion_card(symbol))
    tr = ((card.get("test_runs") or [{}])[0]) or {}
    cycles = tr.get("cycles") or []
    hc = tr.get("hourly_curves") or {}
    pip = float(tick_cache.load_pip_size(symbol))
    usd_pip = float(symbol_spec.load(symbol).usd_per_unit_per_lot) * pip
    out = {"symbol": symbol, "n0": n0, "sides": [], "floor_base": 0.0, "floor_arm": 0.0}
    for side, direction, key in (("buy", 1, "long"), ("sell", -1, "short")):
        cur = hc.get(key) or {}
        fm = cur.get("floating_min") or []
        he = cur.get("hour_epoch") or []
        if not fm or len(fm) != len(he):
            continue
        idx = min(range(len(fm)), key=lambda i: (fm[i] if fm[i] is not None else 0.0))  # closed:ok argmin of the worst floating: a closed hour is never the worst hour (T-525)
        worst = abs(min(0.0, float(fm[idx] or 0.0)))
        t = int(he[idx])
        cfg, st, rows = leg_ladder(card.get("config") or {}, symbol, side, max_depth)
        live = [c for c in cycles if int(c.get("direction", 0)) == direction
                and _epoch(c["open_time"]) <= t + 3600
                and (not c.get("closed") or _epoch(c["close_time"]) >= t)]
        depth_known = max([int(c.get("levels") or 1) for c in live], default=1)
        ceiling = int(getattr(cfg, "max_open_orders_base_%s" % side) or 0) or None
        sol = solve_market_dist(rows, worst / usd_pip,
                                min(depth_known, max_depth - 1), ceiling)
        extra = 0.0
        note = "нет согласованного решения"
        if sol:
            x, k = sol
            note = "цена на %.0f пипсов ниже колена 1, открыто колен %d" % (x, k)
            if k >= n0:
                W = sum(r["lot"] for r in rows[:n0])
                extra = W * (x - rows[n0 - 1]["dist_pips"]) * usd_pip
            else:
                note += "; попутного в этот час НЕТ (взвод глубже)"
        out["sides"].append({"side": side, "worst_usd": worst, "cycles_live": len(live),
                             "depth_known": depth_known, "extra_usd": extra, "note": note})
        out["floor_base"] += worst
        out["floor_arm"] += worst + extra
    return out


def render_floor(rows, n0):
    L = ["ПОЛ ПО ИЗМЕРЕННОЙ ЧАСОВОЙ ПЛАВАЮЩЕЙ, ВЗВОД n0=%d" % n0, "=" * 96,
         "%-8s %5s %10s %8s %9s %9s  %s" %
         ("нога", "стор", "пол стор", "корзин", "глубина", "d пол", "час минимума")]
    L.append("-" * 96)
    for r in rows:
        for s in r["sides"]:
            L.append("%-8s %5s %10.0f %8d %9d %9.0f  %s" %
                     (r["symbol"], s["side"], s["worst_usd"], s["cycles_live"],
                      s["depth_known"], s["extra_usd"], s["note"]))
    fb = sum(r["floor_base"] for r in rows)
    fa = sum(r["floor_arm"] for r in rows)
    L.append("-" * 96)
    L.append("ПОЛ ВСЕГО: %.0f -> %.0f (+%.1f%%)" % (fb, fa, 100 * (fa - fb) / fb if fb else 0.0))
    return "\n".join(L)


G_FRACS = (0.25, 0.5, 0.75, 1.0)


def bounce_rows(symbol, n0, spreads=None, max_depth=40, fracs=G_FRACS):
    """ВЕТКА 1б СВОЕЙ ЦЕЛЬЮ - ПО ЧАСОВЫМ КРИВЫМ, БЕЗ ЕДИНОГО ПРОГОНА.

    Карточка несёт floating_min И floating_max по часам. У сетки на стороне
    в каждый момент живёт ОДНА корзина, поэтому часовая плавающая стороны -
    это плавающая этой корзины, и обратная задача (solve_market_dist) даёт по
    каждому часу, где стояла цена и сколько колен было открыто.

    Отсюда прямо считается то, чего нет ни в одном другом месте проекта:
      * час, в который корзина впервые дошла до колена n0 (взвод);
      * лучший ОТСКОК вверх после взвода - из floating_max;
      * час худшей плавающей корзины.
    Если цель g взята ДО худшего часа, попутный ордер к полу не прибавляет
    ничего - в этом вся разница между веткой 1а и 1б.

    Разрешение ЧАСОВОЕ: отскок внутри часа не виден, поэтому доля попаданий -
    НИЖНЯЯ граница (внутричасовой отскок мог задеть цель и не попасть в
    максимум часа... точнее, максимум часа его как раз ловит, а вот ПОРЯДОК
    событий внутри часа - нет). Порядок "цель раньше худшего часа" при
    совпадении часа считается НЕ в пользу руки.
    """
    from champions import champion_card
    from python_bridge.catalog import cardfile
    from python_bridge import symbol_spec, tick_cache
    import bisect

    card = cardfile.read_json(champion_card(symbol))
    tr = ((card.get("test_runs") or [{}])[0]) or {}
    cycles = tr.get("cycles") or []
    hc = tr.get("hourly_curves") or {}
    pip = float(tick_cache.load_pip_size(symbol))
    usd_pip = float(symbol_spec.load(symbol).usd_per_unit_per_lot) * pip
    spread = float((spreads or {}).get(symbol, 0.0))
    out = []
    for side, direction, key in (("buy", 1, "long"), ("sell", -1, "short")):
        cur = hc.get(key) or {}
        he = cur.get("hour_epoch") or []
        fmin = cur.get("floating_min") or []
        fmax = cur.get("floating_max") or []
        if not he or len(he) != len(fmin) or len(he) != len(fmax):
            continue
        cfg, st, rows = leg_ladder(card.get("config") or {}, symbol, side, max_depth)
        ceiling = int(getattr(cfg, "max_open_orders_base_%s" % side) or 0) or None
        W = sum(r["lot"] for r in rows[:n0])
        g_best = co_gain_pips(st, rows, n0, n0) - spread
        fired = [c for c in cycles if int(c.get("direction", 0)) == direction
                 and int(c.get("levels") or 0) >= n0]
        stat = {f: {"hit": 0, "hit_before_worst": 0, "pnl": 0.0, "hours": 0.0}
                for f in fracs}
        spec = symbol_spec.load(symbol)
        pts = float(spec.swap_long if side == "buy" else spec.swap_short)
        usd_night_lot = pts * float(spec.point) * float(spec.usd_per_unit_per_lot)
        n_used = 0
        # ПОЛ СТАВИТ ОДНА КОРЗИНА, а не средняя: глобальный минимум часовой
        # плавающей стороны лежит внутри ровно одного цикла, и только для НЕГО
        # вопрос "успел ли попутный выйти по своей цели до худшего часа" решает,
        # вырастет пол или нет.
        gi = min(range(len(fmin)), key=lambda i: (fmin[i] if fmin[i] is not None else 0.0))  # closed:ok argmin of the worst floating: a closed hour is never the worst hour (T-525)
        floor_relief = {f: None for f in fracs}
        for c in fired:
            t0, t1 = _epoch(c["open_time"]), (_epoch(c["close_time"])
                                              if c.get("closed") else he[-1])
            i0 = bisect.bisect_left(he, t0)
            i1 = bisect.bisect_right(he, t1)
            if i1 <= i0:
                continue
            armed = None
            worst_i = None
            worst_v = 0.0
            best_up = None                      # лучший отскок выше колена n0
            best_up_i = None
            k_seen = 1
            for i in range(i0, i1):
                lo = fmin[i]
                if lo is None:
                    continue
                if lo < worst_v:
                    worst_v, worst_i = lo, i
                sol = solve_market_dist(rows, abs(min(0.0, float(lo))) / usd_pip,
                                        int(c.get("levels") or 1), ceiling)
                if not sol:
                    continue
                x, k = sol
                # КОЛЕНА НЕ ЗАКРЫВАЮТСЯ ПООДИНОЧКЕ: число открытых колен внутри
                # корзины только РАСТЁТ, до её levels. Без этого маленький убыток
                # решается на мелком k, цена выходит высоко, и появляется мнимый
                # отскок (поймано 20.09: доля попаданий 1.00 на всех целях).
                k = max(k, k_seen)
                k_seen = k
                if armed is None and k >= n0:
                    armed = i
                if armed is not None and i >= armed:
                    hi = fmax[i]
                    if hi is None:
                        continue
                    # ПРИ ТОМ ЖЕ ЧИСЛЕ КОЛЕН k, что дал минимум этого часа:
                    # плавающая ПОЛОЖИТЕЛЬНА, когда цена выше безубытка, и
                    # искать k заново нельзя - пустой убыток решается на k=1 и
                    # выдаёт мнимый отскок до колена 1 (поймано 20.09).
                    xh = dist_for_float(rows, k, -float(hi) / usd_pip)
                    up = rows[n0 - 1]["dist_pips"] - xh
                    if best_up is None or up > best_up:
                        best_up, best_up_i = up, i
            if armed is None:
                continue
            n_used += 1
            m = int(c.get("levels") or n0)
            g_hold = co_gain_pips(st, rows, n0, m) - spread
            owns_floor = i0 <= gi < i1
            for f in fracs:
                g = f * g_best
                hit = (best_up is not None) and (best_up - spread >= g)
                if owns_floor:
                    floor_relief[f] = bool(hit and best_up_i is not None
                                           and best_up_i < gi)
                if hit:
                    stat[f]["hit"] += 1
                    stat[f]["pnl"] += g
                    stat[f]["hours"] += max(0, (best_up_i or armed) - armed)
                    if worst_i is not None and best_up_i is not None and best_up_i < worst_i:
                        stat[f]["hit_before_worst"] += 1
                else:
                    stat[f]["pnl"] += g_hold
                    stat[f]["hours"] += max(0, i1 - 1 - armed)
        if not n_used:
            continue
        out.append({"symbol": symbol, "side": side, "n0": n0, "used": n_used,
                    "W_lot": W, "usd_per_pip_per_lot": usd_pip,
                    "g_best_pips": g_best,
                    "arms": [{"frac": f, "g_pips": f * g_best,
                              "hit_rate": stat[f]["hit"] / n_used,
                              "free_floor_rate": stat[f]["hit_before_worst"] / n_used,
                              "ev_pips": stat[f]["pnl"] / n_used,
                              "ev_usd": stat[f]["pnl"] / n_used * W * usd_pip,
                              "floor_relief": floor_relief[f],
                              "mean_hours": stat[f]["hours"] / n_used,
                              "swap_usd": (W * usd_night_lot
                                           * (stat[f]["hours"] / n_used / 24.0)
                                           * (9.0 / 7.0))}
                             for f in fracs]})
    return out


def render_bounce(rows, n0):
    L = ["ВЕТКА 1б: СВОЯ ЦЕЛЬ, ИЗМЕРЕННАЯ ПО ЧАСОВЫМ КРИВЫМ (n0=%d)" % n0, "=" * 100,
         "%-8s %5s %6s %8s %7s %8s %8s %9s" %
         ("нога", "стор", "корзин", "цель", "доля", "взято", "EV пипсы", "пол даром")]
    L.append("%-8s %5s %6s %8s %7s %8s %8s %9s" %
             ("", "", "", "пипсы", "G(n,0)", "часто", "на лот", "доля"))
    L.append("-" * 100)
    agg = {}
    for r in rows:
        for a in r["arms"]:
            s = agg.setdefault(a["frac"], {"ev": 0.0, "hit": 0.0, "free": 0.0, "n": 0, "usd": 0.0})
            s["ev"] += a["ev_pips"] * r["used"]
            s["usd"] += a["ev_usd"] * r["used"]
            s["hit"] += a["hit_rate"] * r["used"]
            s["free"] += a["free_floor_rate"] * r["used"]
            s["n"] += r["used"]
            L.append("%-8s %5s %6d %8.1f %7.2f %8.2f %8.1f %9.2f" %
                     (r["symbol"], r["side"], r["used"], a["g_pips"], a["frac"],
                      a["hit_rate"], a["ev_pips"], a["free_floor_rate"]))
    L.append("-" * 100)
    rel = {}
    for r in rows:
        for a in r["arms"]:
            d = rel.setdefault(a["frac"], [0, 0])
            if a["floor_relief"] is not None:
                d[1] += 1
                d[0] += 1 if a["floor_relief"] else 0
    for f in sorted(agg):
        s = agg[f]
        L.append("ЦЕЛЬ %.2f x G(n,0): взято в %.0f%% взводов, EV %.1f пипсов на лот, "
                 "деньги %.0f, взято ДО худшего часа в %.0f%% (там пол не растёт)"
                 % (f, 100 * s["hit"] / s["n"], s["ev"] / s["n"], s["usd"], 100 * s["free"] / s["n"]))
        L.append("    а у корзины, КОТОРАЯ СТАВИТ ПОЛ, цель сработала до худшего "
                 "часа на %d ногах-сторонах из %d" % (rel[f][0], rel[f][1]))
    return "\n".join(L)


def render_price(rows, n0):
    L = ["ЦЕНА ВЕТКИ НА ОДИН ВЗВОД (n0=%d), ПИПСЫ НА ЛОТ И ДОЛЛАРЫ НА ВЗВОД" % n0,
         "=" * 112,
         "%-8s %5s %7s %7s %8s %8s %8s %8s %8s %8s %7s" %
         ("нога", "стор", "взводов", "P(j=0)", "EV поп", "EV коленo", "$ поп",
          "$ колено", "G упор", "нужно", "xпол")]
    L.append("%-8s %5s %7s %7s %8s %8s %8s %8s %8s %8s %7s" %
             ("", "", "", "", "пипсы", "пипсы", "на взвод", "на взвод",
              "пипсы", "побед", "упор"))
    L.append("-" * 112)
    co_better = lv_better = 0
    for r in rows:
        if r["ev_co_pips"] > r["ev_level_pips"]:
            co_better += 1
        else:
            lv_better += 1
        L.append("%-8s %5s %7d %7.2f %8.1f %8.1f %8.0f %8.0f %8.1f %7s %7s" %
                 (r["symbol"], r["side"], r["events"], r["p_close_here"],
                  r["ev_co_pips"], r["ev_level_pips"], r["ev_co_usd"],
                  r["ev_level_usd"], r["g_ceiling_pips"],
                  ("%.1f" % r["wins_per_ceiling"]) if r["wins_per_ceiling"] else "-",
                  ("%.2f" % r["float_mult_ceiling"]) if r["float_mult_ceiling"] else "-"))
    L.append("-" * 112)
    L.append("ПАРНЫЙ СЧЁТ попутный ордер против ТОГО ЖЕ ЛОТА КОЛЕНОМ (пол у них "
             "одинаков): попутный лучше на %d ногах-сторонах из %d"
             % (co_better, co_better + lv_better))
    return "\n".join(L)


def render_geometry(symbol, side, n0, max_depth=16):
    from champions import champion_card
    from python_bridge.catalog import cardfile
    from python_bridge import symbol_spec, tick_cache
    card = cardfile.read_json(champion_card(symbol))
    cfg, st, rows = leg_ladder(card.get("config") or {}, symbol, side, max_depth)
    tr = ((card.get("test_runs") or [{}])[0]) or {}
    counts = depth_counts(tr.get("cycles") or [], 1 if side == "buy" else -1)
    pip = float(tick_cache.load_pip_size(symbol))
    usd_pip = float(symbol_spec.load(symbol).usd_per_unit_per_lot) * pip
    W = sum(r["lot"] for r in rows[:n0])
    L = ["ГЕОМЕТРИЯ ПОПУТНОГО: %s %s, взвод на колене %d, лот %.2f (весь лот корзины)"
         % (symbol, side, n0, W),
         "%4s %8s %8s %10s %10s %10s" % ("j", "глубина", "корзин", "G пипсов", "G долларов", "P(j|n0)")]
    tot = sum(sum(v) for k, v in counts.items() if k >= n0)
    ev = 0.0
    for m in sorted(k for k in counts if k >= n0):
        g = co_gain_pips(st, rows, n0, m)
        p = sum(counts[m]) / tot if tot else 0.0
        ev += p * g
        L.append("%4d %8d %8d %10.1f %10.0f %10.3f" %
                 (m - n0, m, sum(counts[m]), g, g * W * usd_pip, p))
    L.append("ожидание: %.1f пипсов на лот = %.0f долларов на взвод; взводов %d"
             % (ev, ev * W * usd_pip, tot))
    return "\n".join(L)


# ---------------------------------------------------------------------------
# 6. самопроверка
# ---------------------------------------------------------------------------

def self_test() -> int:
    ok = True

    def check(name, cond, extra=""):
        nonlocal ok
        print("  %-52s %s %s" % (name, "OK" if cond else "СЛОМАНО", extra))
        ok = ok and bool(cond)

    print("[t368] самопроверка")
    d = identity_check(trials=500)
    check("тождество встречного (итог = -W*(A-P_h))", d["counter_total"] < 1e-10,
          "%.2e" % d["counter_total"])
    check("тейк во встречном сокращается полностью", d["tp_free"] < 1e-10,
          "%.2e" % d["tp_free"])
    check("попутный зеркален встречному по прибавке", d["mirror"] < 1e-10,
          "%.2e" % d["mirror"])

    # ПОДСУНУТАЯ ПОЛОМКА: безубыток без веса по лоту. Проверка обязана её поймать.
    bad = identity_check(trials=500, breakeven_fn=_bad_breakeven)
    check("поломка безубытка ЛОВИТСЯ", bad["counter_total"] > 1e-6,
          "невязка %.3e" % bad["counter_total"])

    # геометрия на синтетической лестнице с известным ответом:
    # три равных лота с шагом 10 пипсов -> безубыток на 10 пипсов выше нижнего
    rows = [{"level": 1, "lot": 0.01, "dist_pips": 0.0},
            {"level": 2, "lot": 0.01, "dist_pips": 10.0},
            {"level": 3, "lot": 0.01, "dist_pips": 20.0}]
    distA, W = dist_breakeven(rows, 3)
    check("безубыток равных лотов = среднее расстояние", abs(distA - 10.0) < 1e-9,
          "%.3f" % distA)
    check("плавающая на нижнем колене = 30 лото-пипсов",
          abs(basket_float_pips(rows, 3) - 0.3) < 1e-9,
          "%.4f" % basket_float_pips(rows, 3))

    class _St:
        pass
    import t357_knee_geometry as kg
    real_tp = kg.tp_at
    try:
        kg.tp_at = lambda st, n: 5          # плоский тейк 5 пипсов
        g0 = co_gain_pips(_St(), rows, 3, 3)
        check("G(n,0) = d(n) + tp", abs(g0 - (10.0 + 5.0)) < 1e-9, "%.3f" % g0)
        g_bad = co_gain_pips(_St(), rows, 1, 3)
        # попутный с колена 1: безубыток на 10 ниже колена 1, тейк 5 -> -5
        check("G отрицателен, когда безубыток уехал ниже взвода",
              abs(g_bad - (-5.0)) < 1e-9, "%.3f" % g_bad)
    finally:
        kg.tp_at = real_tp

    # частоты
    cyc = [{"direction": 1, "levels": 1, "closed": True}] * 10 + \
          [{"direction": 1, "levels": 3, "closed": True}] * 4 + \
          [{"direction": 1, "levels": 5, "closed": False}] * 1 + \
          [{"direction": -1, "levels": 9, "closed": True}] * 3
    c = depth_counts(cyc, 1)
    check("счёт глубин по стороне", c == {1: [10, 0], 3: [4, 0], 5: [0, 1]}, str(c))
    hz = {r["n"]: r["hazard"] for r in hazard_rows(c)}
    check("hazard(1) = 5/15", abs(hz[1] - 5 / 15) < 1e-9, str(hz[1]))
    check("hazard(4) = 1/1 (между глубинами дырок нет)", abs(hz[4] - 1.0) < 1e-9, str(hz[4]))

    # обратная задача: при равных лотах и известном k убыток 30 лото-пипсов на
    # трёх коленах ставит цену ровно на нижнее колено (20 пипсов), а прибыль
    # 0 ставит её на безубыток (10 пипсов)
    check("обратная задача: убыток -> нижнее колено",
          abs(dist_for_float(rows, 3, 0.3) - 20.0) < 1e-9,
          "%.3f" % dist_for_float(rows, 3, 0.3))
    check("обратная задача: ноль -> безубыток",
          abs(dist_for_float(rows, 3, 0.0) - 10.0) < 1e-9,
          "%.3f" % dist_for_float(rows, 3, 0.0))
    check("обратная задача: плюс -> ВЫШЕ безубытка",
          dist_for_float(rows, 3, -0.3) < 10.0,
          "%.3f" % dist_for_float(rows, 3, -0.3))

    # своп: пункт, а не пипс. У пятизначного символа pip = 10 пунктов, и
    # перепутать их значит ошибиться в десять раз - что и случилось 20.09.
    from python_bridge import symbol_spec as _ss
    sp = _ss.load("AUDCAD")
    one_pt = 1.0 * float(sp.point) * float(sp.usd_per_unit_per_lot)
    check("своп 1 пункт/сутки = 0.1 пипса на лот", abs(one_pt - 0.7108) < 0.01,
          "%.4f USD" % one_pt)
    check("пипс на лот у AUDCAD ~ 7.1 USD",
          abs(float(sp.usd_per_unit_per_lot) * 1e-4 - 7.1077) < 0.01,
          "%.4f USD" % (float(sp.usd_per_unit_per_lot) * 1e-4))

    print("[t368] ИТОГ: %s" % ("всё сходится" if ok else "ЕСТЬ ПОЛОМКА"))
    return 0 if ok else 1


# ---------------------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--identity", action="store_true")
    ap.add_argument("--legs", action="store_true")
    ap.add_argument("--price", action="store_true")
    ap.add_argument("--floor", action="store_true")
    ap.add_argument("--bounce", action="store_true")
    ap.add_argument("--geometry", metavar="SYMBOL")
    ap.add_argument("--side", default="buy")
    ap.add_argument("--n0", type=int, default=6)
    ap.add_argument("--grid", action="store_true", help="пройти n0 по сетке")
    ap.add_argument("--symbols", default="")
    ap.add_argument("--json", default="")
    a = ap.parse_args(argv)

    if a.self_test:
        return self_test()
    if a.identity:
        d = identity_check()
        print("максимальная невязка на 2000 случайных корзинах:")
        for k, v in d.items():
            print("  %-16s %.3e" % (k, v))
        return 0
    if a.geometry:
        print(render_geometry(a.geometry, a.side, a.n0))
        return 0
    if a.bounce:
        from champions import all_effective
        syms = ([s.strip().upper() for s in a.symbols.split(",") if s.strip()]
                or [e["symbol"] for e in all_effective()])
        spreads = load_spreads()
        rows = []
        for s in syms:
            try:
                rows.extend(bounce_rows(s, a.n0, spreads=spreads))
            except Exception as exc:                              # noqa: BLE001
                print("[t368] %s пропущен: %s" % (s, exc))
        print(render_bounce(rows, a.n0))
        if a.json:
            with open(a.json, "w", encoding="utf-8") as fh:
                json.dump(rows, fh, ensure_ascii=False, indent=1)
            print("[t368] json -> %s" % a.json)
        return 0
    if a.floor:
        from champions import all_effective
        syms = ([s.strip().upper() for s in a.symbols.split(",") if s.strip()]
                or [e["symbol"] for e in all_effective()])
        rows = []
        for s in syms:
            try:
                rows.append(floor_coupling(s, a.n0))
            except Exception as exc:                              # noqa: BLE001
                print("[t368] %s пропущен: %s" % (s, exc))
        print(render_floor(rows, a.n0))
        if a.json:
            with open(a.json, "w", encoding="utf-8") as fh:
                json.dump(rows, fh, ensure_ascii=False, indent=1)
            print("[t368] json -> %s" % a.json)
        return 0
    if a.price:
        from champions import all_effective
        syms = ([s.strip().upper() for s in a.symbols.split(",") if s.strip()]
                or [e["symbol"] for e in all_effective()])
        spreads = load_spreads()
        rows = []
        for s in syms:
            try:
                rows.extend(price_rows(s, a.n0, spreads=spreads))
            except Exception as exc:                              # noqa: BLE001
                print("[t368] %s пропущен: %s" % (s, exc))
        print(render_price(rows, a.n0))
        if a.json:
            with open(a.json, "w", encoding="utf-8") as fh:
                json.dump(rows, fh, ensure_ascii=False, indent=1)
            print("[t368] json -> %s" % a.json)
        return 0
    if a.legs:
        from champions import all_effective
        syms = ([s.strip().upper() for s in a.symbols.split(",") if s.strip()]
                or [e["symbol"] for e in all_effective()])
        spreads = load_spreads()
        out = {}
        grid = N0_GRID if a.grid else (a.n0,)
        for n0 in grid:
            rows = []
            for s in syms:
                try:
                    rows.append(leg_measure(s, n0, spreads=spreads))
                except Exception as exc:                          # noqa: BLE001
                    print("[t368] %s пропущен: %s" % (s, exc))
            print(render_legs(rows, n0))
            print()
            out[str(n0)] = rows
        if a.json:
            with open(a.json, "w", encoding="utf-8") as fh:
                json.dump(out, fh, ensure_ascii=False, indent=1)
            print("[t368] json -> %s" % a.json)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
