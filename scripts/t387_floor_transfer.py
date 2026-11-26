# -*- coding: utf-8 -*-
"""T-387: ПЕРЕНОСИТСЯ ЛИ ПОЛ - и законно ли делить на него.

ВОПРОС, И ОН ПРО ГЛАВНУЮ ЦЕЛЕВУЮ ФУНКЦИЮ ПРОЕКТА. Мы судим рычаги по
доход/пол. У этой дроби ЧИСЛИТЕЛЬ есть СУММА по тысячам корзин, а
ЗНАМЕНАТЕЛЬ есть МАКСИМУМ, то есть ОДНО событие окна. Про числитель
измерено, что он переносится (отбор ноги по доходу: rho +0.95 / +0.89 /
+0.83 по трём книгам, 17.09). Про знаменатель не измерено НИЧЕГО. Если
пол между окнами не переносится, то ранжирование по доход/пол есть
ранжирование, которым правит шум знаменателя - та же болезнь, что у
обрыва лестницы 20.09 (обрыв оказался жизнью ОДНОЙ корзины), только
сидит она не в очередном пороге, а в судье, которым мерено всё.

ЧТО УЖЕ ИЗВЕСТНО И ЧЕМУ ЭТОТ ПРИБОР НЕ ПРОТИВОРЕЧИТ. T-269 (10.09)
показал, что пол ОДНОЙ ноги не выброс: худший эпизод опережает второй
на 1-70% (медиана 13%), к 90% своего худшего каждая нога подходила от 2
до 10 раз. Это ДРУГОЙ вопрос. T-269 спрашивал "случаен ли пол одной
ноги внутри своего окна"; здесь спрашивается "переносится ли ПОРЯДОК
кандидатов по полу на чужое окно" - а сравниваем мы именно порядок.
Нога может стабильно сидеть у своего предела, и при этом разница
между двумя руками рычага может целиком состоять из шума.

КОРПУС, И ОН НЕОБЫЧНО БОЛЬШОЙ ДЛЯ ЭТОГО ПРОЕКТА. 44 каталога кампаний
V6-V9 несут ~110 000 карточек, и КАЖДАЯ карточка хранит почасовые
кривые (4070 часов, одно и то же окно 2025-01-02..2025-06-20 у всех) и
список корзин с временем закрытия. Значит и пол, и доход считаются на
ЛЮБОМ подотрезке окна БЕЗ единого нового прогона, а кандидатов на ногу
около 2500 - против 24 у предпроверки ранга 17.09.

КАК СЧИТАЕТСЯ ДОХОД НА ПОДОТРЕЗКЕ, чтобы это была ликвидация, а не
закрытая прибыль (net_profit врал на -213102 против +29312). Первая
попытка 21.09 брала плавающую с почасовой кривой и не сошлась на 55%
карточек - разбор показал ПОЧЕМУ, и это стоит записать: floating_close
почасовой кривой НЕ НЕСЁТ СВОПА, а поле profit открытой корзины несёт.
На корзине, висевшей 70 дней на 15 коленах, разрыв равен 900 при
плавающей 1607 - то есть больше половины. Точные тождества другие, и
они сходятся на каждой карточке:
    сумма profit ЗАКРЫТЫХ корзин      == net_profit
    сумма profit ОТКРЫТЫХ корзин      == open_cycle_floating
    net_profit + open_cycle_floating  == net_profit_liquidation
Поэтому доход отрезка есть сумма profit корзин, ЗАКРЫВШИХСЯ в нём, а
корзины, не закрытые к концу окна, кладутся в последний отрезок своей
ликвидационной ценой. Разложение ТОЧНОЕ: сумма по отрезкам равна
net_profit_liquidation до копейки, и это проверяется на каждой карточке.
ЦЕНА ЭТОЙ ТОЧНОСТИ НАЗВАНА: корзина, открытая в первой четверти и
закрытая в третьей, целиком лежит в третьей. Поэтому считается и вторая
разметка (--mark), где доход отрезка есть закрытое в нём плюс приращение
плавающей по кривой; она размазывает деньги по времени, но врёт на своп.
Вердикт, зависящий от разметки, называется вслух.

ПРОВЕРКИ, КОТОРЫЕ ЗДЕСЬ ВСТРОЕНЫ (заказ оператора 21.09 - "добавь
больше проверок, чтобы не делать неполных выводов"):
  1  СВЕРКА ДЕНЕГ - тождество ликвидации на каждой карточке.
  2  РАВНАЯ ДЛИНА - у максимума нет инварианта к длине окна: более
     длинный отрезок даёт больший пол ПО ПОСТРОЕНИЮ. Отрезки режутся
     по индексу часа и различаются не более чем на 1 час.
  3  ПОЛОЖИТЕЛЬНЫЙ КОНТРОЛЬ - число корзин. Величина почти
     механическая, её rho ОБЯЗАНА быть высокой. Низкая - сломан прибор,
     а не корпус, и читать остальное нельзя.
  4  ПЛАЦЕБО - час суток худшего часа. Обязан не переноситься.
     Переносится - значит мы меряем календарь, а не конфиг.
  5  ПЕРЕСТАНОВОЧНЫЙ НУЛЬ - перемешивание второй половины ВНУТРИ ноги.
     Монета тут не годится: rho у 2500 кандидатов и у 6 рук - разные
     величины (урок 20.09, где нуль для суммы был 82.8%, а не 50%).
  6  ШЕСТЬ ПАР ЧЕТВЕРТЕЙ вместо одного разреза. Одна точка разреза -
     это и есть подгонка под одно событие; окно режется на 4 равные
     четверти и меряются все 6 пар.
  7  ТРИ ОПРЕДЕЛЕНИЯ ПОЛА - so50 (проектное), margin_full, и голая
     худшая плавающая. Вердикт, зависящий от определения, называется.
  8  ПУЛ СЫРОЙ ПРОТИВ ВНУТРИНОЖНОГО - пол GBPCHF в 20 раз больше пола
     AUDCAD, и сырой пул по 19 символам даст высокую rho, которой правит
     ТИКЕР, а не конфиг (та же ловушка, что вскрыл T-380). Печатаются
     обе, и разрыв между ними есть размер ловушки.
  9  ПОЛ ПРОТИВ ЭКСПОЗИЦИИ - пол может переноситься ЧЕРЕЗ размер лота:
     у большого лота большой пол в обеих половинах, и перенос тогда
     тривиален и бесполезен. Считается и rho нормированного пола
     (пол на единицу лото-часов).
 10  ВОРОТА ПРОЕКТА - rank_signal.signal с порогами rho > 0.4 и
     drift/spread < 1.0, теми же, которыми лаборатория уже пользуется.

ЧТО УБЬЁТ ВЫВОД, названо ДО счёта: если rho пола окажется НЕ НИЖЕ rho
дохода на большинстве ног и пар четвертей, то знаменатель не шумнее
числителя, деление законно, и вся линия "судить по доходу" закрыта -
остаётся масштабировать лот.

    python -X utf8 scripts/t387_floor_transfer.py --self-test
    python -X utf8 scripts/t387_floor_transfer.py --family V9 --per-leg 400
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import io
import json
import math
import os
import random
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from python_bridge.catalog import cardfile          # noqa: E402
from scripts import rank_signal                     # noqa: E402
from scripts.capital_floor import floor_estimate    # noqa: E402

#: CADJPY изгнан оператором из кампаний; в архиве он есть, но в счёт не идёт
BANNED = ("CADJPY", "XAUUSD", "XAGUSD")

#: определения пола, которые проверяются рядом (проверка 7)
FLOOR_RULES = ("so50", "margin_full", "bare")

#: сколько перестановок в нуле (проверка 5)
N_PERM = 2000


# ---------------------------------------------------------------- чтение --
def _iso(s):
    """'2025-01-02T11:11:18.830000000' -> epoch seconds. Наносекунды режем."""
    if not s:
        return None
    s = str(s)
    if "." in s:
        head, frac = s.split(".", 1)
        s = head + "." + frac[:6]
    try:
        return dt.datetime.fromisoformat(s).replace(tzinfo=dt.timezone.utc).timestamp()
    except ValueError:
        return None


def _payload(card):
    """Два расклада карточек: payload.* и test_runs[0].* (во втором payload НЕТ)."""
    pay = card.get("payload")
    if isinstance(pay, dict) and pay:
        return pay
    tr = card.get("test_runs") or []
    return tr[0] if tr and isinstance(tr[0], dict) else {}


def read_one(path):
    """Одна карточка -> сырьё для срезов, или None если карточка не годится."""
    try:
        card = cardfile.read_json(path)
    except Exception:
        return None
    pay = _payload(card)
    hc = pay.get("hourly_curves") or {}
    lo, sh = hc.get("long") or {}, hc.get("short") or {}
    he = lo.get("hour_epoch") or sh.get("hour_epoch")
    if not he:
        return None
    n = len(he)

    def col(side, name):
        v = side.get(name)
        if not v or len(v) != n:
            return np.zeros(n, dtype=np.float64)
        return np.asarray([0.0 if x is None else float(x) for x in v], dtype=np.float64)

    # СОВМЕСТНАЯ кривая: стороны складываются почасно. Сумма поминутных
    # минимумов глубже истинного минимума суммы (стороны не обязаны
    # доходить до дна в один час) - то есть оценка в безопасную сторону,
    # и это сказано, а не спрятано (так же делает floor_ab.py).
    fmin = col(lo, "floating_min") + col(sh, "floating_min")
    fcls = col(lo, "floating_close") + col(sh, "floating_close")
    marg = col(lo, "margin_close") + col(sh, "margin_close")

    cyc = pay.get("cycles")
    cyc = cyc if isinstance(cyc, list) else []
    rows = []
    for c in cyc:
        if not isinstance(c, dict):
            continue
        rows.append((_iso(c.get("open_time")), _iso(c.get("close_time")),
                     float(c.get("profit") or 0.0), bool(c.get("closed")),
                     float(c.get("lot_seconds") or 0.0)))
    return {
        "path": path,
        "symbol": card.get("symbol") or pay.get("symbol") or "",
        "key": card.get("key") or card.get("run_id") or os.path.basename(path),
        "epoch": np.asarray(he, dtype=np.int64),
        "fmin": fmin, "fclose": fcls, "margin": marg,
        "cycles": rows,
        "liq_total": float(pay.get("net_profit_liquidation") or 0.0),
        "net": float(pay.get("net_profit") or 0.0),
        "ocf": float(pay.get("open_cycle_floating") or 0.0),
        "n_cycles": len(rows),
    }


def money_check(r):
    """ПРОВЕРКА 1, три тождества сразу. Возвращает имя нарушенного или ''."""
    tol = max(0.05, 1e-5 * abs(r["liq_total"]))
    closed = sum(p for _, _, p, c, _ in r["cycles"] if c)
    opened = sum(p for _, _, p, c, _ in r["cycles"] if not c)
    if abs(closed - r["net"]) > tol:
        return "закрытые != net_profit"
    if abs(opened - r["ocf"]) > tol:
        return "открытые != open_cycle_floating"
    if abs(r["net"] + r["ocf"] - r["liq_total"]) > tol:
        return "net + open != ликвидация"
    return ""


# ----------------------------------------------------------------- срезы --
def cut_points(n, k):
    """k равных по ЧИСЛУ ЧАСОВ отрезков (проверка 2). Возвращает границы."""
    return [round(i * n / k) for i in range(k + 1)]


def slice_metrics(rec, i0, i1, rule="so50", mark=False, is_last=False):
    """Пол, доход-ликвидация, экспозиция и служебное на отрезке [i0, i1).

    mark=False (точная разметка): деньги корзины целиком идут в отрезок, где
        она ЗАКРЫЛАСЬ; незакрытые к концу окна - в последний отрезок своей
        ликвидационной ценой (поле profit, оно несёт своп).
    mark=True (разметка по рынку): закрытое в отрезке плюс приращение
        плавающей по кривой. Размазывает деньги по времени, но floating_close
        НЕ НЕСЁТ СВОПА и на долгих корзинах врёт (замер 21.09: 900 из 1607).
    """
    ep, fmin, marg = rec["epoch"], rec["fmin"], rec["margin"]
    seg_f, seg_m = fmin[i0:i1], marg[i0:i1]
    if seg_f.size == 0:
        return None
    if rule == "bare":
        floor = abs(min(0.0, float(np.nanmin(seg_f)))) * 1.25
    else:
        floor = float(floor_estimate(seg_f, margin=seg_m, reserve_rule=rule).floor)

    t0 = float(ep[i0])
    t1 = float(ep[i1 - 1]) + 3600.0
    t_end = float(ep[-1]) + 3600.0
    closed = 0.0
    n_closed = 0
    open_here = 0.0
    lot_hours = 0.0
    for otm, ctm, prof, is_closed, lot_sec in rec["cycles"]:
        if is_closed and ctm is not None and t0 <= ctm < t1:
            closed += prof
            n_closed += 1
        if (not is_closed) and is_last:
            # незакрытая корзина: её ликвидационная цена идёт в последний отрезок
            open_here += prof
        # экспозиция: лото-часы размазываются по времени жизни корзины
        if otm is None or lot_sec <= 0:
            continue
        end = ctm if ctm is not None else t_end
        if end <= otm:
            continue
        ov = min(end, t1) - max(otm, t0)
        if ov > 0:
            lot_hours += lot_sec * (ov / (end - otm)) / 3600.0

    if mark:
        fl_right = float(rec["fclose"][i1 - 1])
        fl_left = float(rec["fclose"][i0 - 1]) if i0 > 0 else 0.0
        liq = closed + fl_right - fl_left
    else:
        liq = closed + open_here

    wi = int(np.nanargmin(seg_f)) if np.isfinite(seg_f).any() else 0
    worst_hour = int(dt.datetime.utcfromtimestamp(int(ep[i0 + wi])).hour)
    return {"floor": floor, "liq": liq, "closed": closed, "n_closed": n_closed,
            "lot_hours": lot_hours, "worst_hour": worst_hour,
            "hours": int(i1 - i0)}


# -------------------------------------------------------------- проверки --
def perm_count(n):
    """Число перестановок под размер выборки: у 2500 кандидатов нуль узок,
    у шести рук - широк, и тратить на них одинаково смысла нет."""
    if n >= 200:
        return 600
    if n >= 60:
        return 1200
    return N_PERM


def perm_p(a, b, rho_obs, n_perm=None, seed=20260921):
    """Перестановочный нуль: перемешиваем b, смотрим долю |rho| >= |rho_obs|."""
    if len(a) < 4:
        return float("nan"), float("nan")
    if n_perm is None:
        n_perm = perm_count(len(a))
    rnd = random.Random(seed)
    idx = list(range(len(b)))
    hits, null = 0, []
    for _ in range(n_perm):
        rnd.shuffle(idx)
        r = rank_signal.spearman(a, [b[i] for i in idx])
        null.append(abs(r))
        if abs(r) >= abs(rho_obs) - 1e-12:
            hits += 1
    null.sort()
    return (hits + 1) / (n_perm + 1), null[int(0.95 * len(null))]


def med(vals):
    """Медиана, устойчивая к None и NaN.

    rank_signal.signal возвращает ratio = None, когда разброс между
    кандидатами нулевой - делить не на что. 21.09 это уронило отрисовку
    ПОСЛЕ 25 минут счёта, и дважды: первый раз правка не записалась (патч
    упал на соседнем якоре), а проверял я тогда не тот файл. Отсюда второе
    правило: числа ложатся на диск ДО отрисовки, и отрисовку можно позвать
    отдельно ключом --from-json, не считая заново.
    """
    v = [float(x) for x in vals
         if x is not None and not (isinstance(x, float) and math.isnan(x))]
    return float(np.median(v)) if v else float("nan")


def metric_row(name, a, b, extra=""):
    """Одна строка вердикта: ворота проекта + перестановочный нуль."""
    s = rank_signal.signal(a, b, name=name)
    p, n95 = perm_p(a, b, s["rho"])
    s["p_perm"] = p
    s["null95"] = n95
    s["extra"] = extra
    return s


# ---------------------------------------------------------------- вердикт --
def judge_leg(recs, k_cut, rule, mark=False):
    """Все пары четвертей одной ноги, все метрики. recs - карточки одной ноги."""
    n = min(len(r["epoch"]) for r in recs)
    cuts = cut_points(n, k_cut)
    hours = [cuts[i + 1] - cuts[i] for i in range(k_cut)]
    assert max(hours) - min(hours) <= 1, "проверка 2: отрезки не равны по часам"

    per = []          # per[i][j] = метрики карточки j на отрезке i
    for i in range(k_cut):
        row = []
        for r in recs:
            m = slice_metrics(r, cuts[i], cuts[i + 1], rule=rule,
                              mark=mark, is_last=(i == k_cut - 1))
            row.append(m)
        per.append(row)

    # ПРОВЕРКА 1-бис: точная разметка обязана складываться в ликвидацию
    exact_bad = 0
    if not mark:
        for j, r in enumerate(recs):
            s = sum(per[i][j]["liq"] for i in range(k_cut) if per[i][j])
            if abs(s - r["liq_total"]) > max(0.05, 1e-5 * abs(r["liq_total"])):
                exact_bad += 1

    out = {"hours": hours, "n_cand": len(recs), "pairs": [], "exact_bad": exact_bad}
    for i in range(k_cut):
        for j in range(i + 1, k_cut):
            A, B = per[i], per[j]
            if any(x is None for x in A + B):
                continue
            rows = []
            fa = [x["floor"] for x in A]
            fb = [x["floor"] for x in B]
            ia = [x["liq"] for x in A]
            ib = [x["liq"] for x in B]
            rows.append(metric_row("доход", ia, ib))
            rows.append(metric_row("пол", fa, fb))
            ra = [ia[t] / fa[t] if fa[t] > 0 else 0.0 for t in range(len(A))]
            rb = [ib[t] / fb[t] if fb[t] > 0 else 0.0 for t in range(len(B))]
            rows.append(metric_row("доход/пол", ra, rb))
            # проверка 9: пол, очищенный от размера лота
            na = [fa[t] / A[t]["lot_hours"] if A[t]["lot_hours"] > 0 else 0.0
                  for t in range(len(A))]
            nb = [fb[t] / B[t]["lot_hours"] if B[t]["lot_hours"] > 0 else 0.0
                  for t in range(len(B))]
            rows.append(metric_row("пол/экспозиция", na, nb))
            # проверка 3: положительный контроль
            rows.append(metric_row("корзин (контроль+)",
                                   [x["n_closed"] for x in A],
                                   [x["n_closed"] for x in B]))
            # проверка 4: плацебо
            rows.append(metric_row("час дна (плацебо)",
                                   [x["worst_hour"] for x in A],
                                   [x["worst_hour"] for x in B]))
            out["pairs"].append({"i": i, "j": j, "rows": rows})
    out["per"] = per
    return out


# ------------------------------------------------------------------ сбор --
def collect(family, per_leg, legs_filter, quiet=False):
    """Карточки по ногам. Выборка детерминированная - шагом по отсортированному списку."""
    dirs = sorted(d for d in os.listdir(os.path.join(ROOT, "run_catalog"))
                  if d.startswith(family + "_")
                  and os.path.isdir(os.path.join(ROOT, "run_catalog", d)))
    by_leg = {}
    bad_money = 0
    bad_why = {}
    total_seen = 0
    for d in dirs:
        sym = d.split("_")[1]
        if sym in BANNED:
            continue
        if legs_filter and sym not in legs_filter:
            continue
        fs = [f for f in sorted(glob.glob(os.path.join(ROOT, "run_catalog", d, "*.json*")))
              if "_manifest" not in f]
        if not fs:
            continue
        step = max(1, len(fs) // per_leg)
        take = fs[::step][:per_leg]
        got = []
        for f in take:
            total_seen += 1
            r = read_one(f)
            if r is None or not r["cycles"]:
                continue
            why = money_check(r)        # ПРОВЕРКА 1: три тождества
            if why:
                bad_money += 1
                bad_why[why] = bad_why.get(why, 0) + 1
                continue
            got.append(r)
        if got:
            by_leg.setdefault(sym, []).extend(got)
            if not quiet:
                print("[t387] %-22s карточек %4d" % (d, len(got)), flush=True)
    return by_leg, bad_money, total_seen, bad_why


# ----------------------------------------------------------------- отчёт --
def pool_check8(res_by_leg):
    """ПРОВЕРКА 8, ловушка тикера: сырой пул против внутриножных рангов.

    Считается вместе с числами, а не при печати: пул нужен и в JSON, иначе
    отрисовка из файла его восстановить не может.
    """
    out = {}
    for n in ("доход", "пол", "доход/пол"):
        raw_a, raw_b, rk_a, rk_b = [], [], [], []
        for sym in sorted(res_by_leg):
            r = res_by_leg[sym]
            if not r["pairs"]:
                continue
            i, j = r["pairs"][0]["i"], r["pairs"][0]["j"]
            A_, B_ = r["per"][i], r["per"][j]
            if any(x is None for x in A_ + B_):
                continue
            if n == "доход":
                va = [x["liq"] for x in A_]
                vb = [x["liq"] for x in B_]
            elif n == "пол":
                va = [x["floor"] for x in A_]
                vb = [x["floor"] for x in B_]
            else:
                va = [x["liq"] / x["floor"] if x["floor"] > 0 else 0.0 for x in A_]
                vb = [x["liq"] / x["floor"] if x["floor"] > 0 else 0.0 for x in B_]
            raw_a += va
            raw_b += vb
            rk_a += rank_signal._rank(va)
            rk_b += rank_signal._rank(vb)
        if len(raw_a) > 3:
            out[n] = {"raw": rank_signal.spearman(raw_a, raw_b),
                      "within": rank_signal.spearman(rk_a, rk_b),
                      "n": len(raw_a)}
    return out


def render(by_leg, res_by_leg, rule, bad_money, total_seen, bad_why, mark,
           pool=None):
    L = []
    A = L.append
    A("T-387 ПЕРЕНОСИТСЯ ЛИ ПОЛ - и законно ли делить на него")
    A("определение пола: %s; разметка дохода: %s; окно каждой ноги режется на"
      % (rule, "по рынку (--mark)" if mark else "точная (по закрытию)"))
    A("4 равные четверти, меряются все 6 пар; кандидаты - конфиги кампании на ноге")
    A("")
    A("ПРОВЕРКА 1 (сверка денег, три тождества): прочитано %d карточек," % total_seen)
    A("   выброшено %d. Разбивка по нарушенному тождеству:" % bad_money)
    for k, v in sorted(bad_why.items(), key=lambda x: -x[1]):
        A("      %-42s %d" % (k, v))
    if not bad_why:
        A("      (ни одного нарушения)")
    tot_ex = sum(r.get("exact_bad", 0) for r in res_by_leg.values())
    A("   ПРОВЕРКА 1-бис (сумма по четвертям == ликвидация): расхождений %d" % tot_ex)
    A("")

    # --- сводная: медиана rho по парам четвертей, по ногам --------------
    names = ["доход", "пол", "доход/пол", "пол/экспозиция",
             "корзин (контроль+)", "час дна (плацебо)"]
    A("ГЛАВНАЯ ТАБЛИЦА: медиана rho по 6 парам четвертей, внутри ноги")
    A("   нога      канд " + "".join("%18s" % n[:17] for n in names))
    agg = {n: [] for n in names}
    for sym in sorted(res_by_leg):
        r = res_by_leg[sym]
        cells = []
        for n in names:
            vals = [row["rho"] for p in r["pairs"] for row in p["rows"] if row["name"] == n]
            m = med(vals)
            agg[n].append(m)
            cells.append("%18.3f" % m)
        A("   %-9s %5d %s" % (sym, r["n_cand"], "".join(cells)))
    A("   %-9s %5s %s" % ("МЕДИАНА", "", "".join(
        "%18.3f" % med(agg[n]) for n in names)))
    A("")
    A("ЧИТАТЬ ТАК: сравниваются ДВА первых столбца. Если rho пола НЕ НИЖЕ rho")
    A("дохода - знаменатель не шумнее числителя, деление законно, и линия")
    A("'судить по доходу' закрыта. Это условие названо ДО счёта.")
    A("КОНТРОЛЬ+ обязан быть высоким (величина механическая), ПЛАЦЕБО обязано")
    A("быть около нуля. Нарушение любого из двух - сломан прибор, а не корпус.")
    A("")

    # --- ворота проекта и нуль ------------------------------------------
    A("ВОРОТА ПРОЕКТА (rank_signal: rho > %.1f И drift/spread < %.1f) и"
      % (rank_signal.RHO_MIN, rank_signal.RATIO_MAX))
    A("ПЕРЕСТАНОВОЧНЫЙ НУЛЬ, по одной строке на ногу (медиана по парам):")
    A("   нога      метрика              rho   drift/spread  ворота   p(перест)  нуль95")
    for sym in sorted(res_by_leg):
        r = res_by_leg[sym]
        for n in names:
            rows = [row for p in r["pairs"] for row in p["rows"] if row["name"] == n]
            if not rows:
                continue
            rho = med([x["rho"] for x in rows])
            rat = med([x["ratio"] for x in rows])
            pp = med([x["p_perm"] for x in rows])
            n95 = med([x["null95"] for x in rows])
            ok_gate = (rho > rank_signal.RHO_MIN
                       and not math.isnan(rat) and rat < rank_signal.RATIO_MAX)
            gate = "ДА " if ok_gate else "нет"
            A("   %-9s %-18s %7.3f   %10.3f   %s   %9.4f  %6.3f"
              % (sym, n, rho, rat, gate, pp, n95))
    A("")

    # --- проверка 8: сырой пул против внутриножного ---------------------
    A("ПРОВЕРКА 8 (ловушка тикера): пул по всем ногам СЫРЫМИ значениями")
    A("против пула ВНУТРИНОЖНЫМИ РАНГАМИ. Пол GBPCHF в 20 раз больше пола")
    A("AUDCAD, и сырой пул мерил бы ТИКЕР, а не конфиг. Разрыв - размер ловушки:")
    A("   %-22s %11s %14s %9s %8s" % ("метрика", "сырой пул", "внутриножный",
                                      "разрыв", "точек"))
    for n, v in (pool or {}).items():
        A("   %-22s %11.3f %14.3f %+9.3f %8d"
          % (n, v["raw"], v["within"], v["raw"] - v["within"], v["n"]))
    if not pool:
        A("   (пул не посчитан)")
    A("")
    return "\n".join(L)


# ------------------------------------------------------------- самотест --
def self_test() -> int:
    """Подсаженные поломки: прибор ОБЯЗАН их увидеть."""
    ok = True
    n = 400
    rnd = np.random.default_rng(7)

    # синтетическая карточка: кривая с известным минимумом на известном часе
    def make(seed, floor_a, floor_b):
        g = np.random.default_rng(seed)
        f = -np.abs(g.normal(0, 1, n))
        f[n // 4] = -floor_a          # дно первой половины
        f[3 * n // 4] = -floor_b      # дно второй половины
        ep = np.arange(n, dtype=np.int64) * 3600 + 1735689600
        return {"path": "synth", "symbol": "SYN", "key": "k%d" % seed,
                "epoch": ep, "fmin": f, "fclose": np.zeros(n),
                "margin": np.zeros(n) + 10.0,
                "cycles": [(float(ep[0]), float(ep[10]), 1.0, True, 3600.0)],
                "liq_total": 1.0, "n_cycles": 1}

    # 1. равная длина отрезков
    c = cut_points(4070, 4)
    h = [c[i + 1] - c[i] for i in range(4)]
    if max(h) - min(h) > 1:
        print("САМОТЕСТ 1 ПРОВАЛ: отрезки не равны", h)
        ok = False

    # 2. пол берётся ИМЕННО на отрезке, а не на всём окне
    r = make(1, 50.0, 5.0)
    m0 = slice_metrics(r, 0, n // 2, rule="bare")
    m1 = slice_metrics(r, n // 2, n, rule="bare")
    if not (abs(m0["floor"] - 50.0 * 1.25) < 1e-6 and abs(m1["floor"] - 5.0 * 1.25) < 1e-6):
        print("САМОТЕСТ 2 ПРОВАЛ: пол отрезка", m0["floor"], m1["floor"])
        ok = False

    # 3. ПОДСАЖЕННАЯ ПОЛОМКА: если бы пол считался на всём окне, обе
    #    половины были бы равны; прибор обязан их различать
    if abs(m0["floor"] - m1["floor"]) < 1e-6:
        print("САМОТЕСТ 3 ПРОВАЛ: половины неразличимы - пол считается не на отрезке")
        ok = False

    # 4. три определения пола дают РАЗНЫЕ числа (иначе margin не доехал)
    a = slice_metrics(r, 0, n // 2, rule="so50")["floor"]
    b = slice_metrics(r, 0, n // 2, rule="margin_full")["floor"]
    if not (b > a > 0):
        print("САМОТЕСТ 4 ПРОВАЛ: margin_full не строго выше so50", a, b)
        ok = False

    # 5. перестановочный нуль: на СЛУЧАЙНЫХ парах p обязана быть большой,
    #    на ТОЖДЕСТВЕННЫХ - маленькой
    xs = list(rnd.normal(0, 1, 40))
    ys = list(rnd.normal(0, 1, 40))
    p_rand, _ = perm_p(xs, ys, rank_signal.spearman(xs, ys), n_perm=400)
    p_same, _ = perm_p(xs, xs, 1.0, n_perm=400)
    if not (p_rand > 0.05):
        print("САМОТЕСТ 5a ПРОВАЛ: нуль ловит сигнал там, где его нет, p =", p_rand)
        ok = False
    if not (p_same < 0.01):
        print("САМОТЕСТ 5b ПРОВАЛ: нуль не видит тождества, p =", p_same)
        ok = False

    # 6. ТОЧНАЯ разметка: деньги целиком в отрезке закрытия, незакрытая
    #    корзина - в последнем отрезке, сумма по отрезкам == ликвидация
    r2 = make(2, 10.0, 10.0)
    ep2 = r2["epoch"]
    r2["cycles"] = [
        (float(ep2[0]), float(ep2[10]), 1.0, True, 3600.0),          # в 1-й четверти
        (float(ep2[5]), float(ep2[3 * n // 4 + 5]), 4.0, True, 3600.0),  # закрылась в 4-й
        (float(ep2[20]), None, -9.0, False, 3600.0),                 # висит до конца
    ]
    r2["net"], r2["ocf"], r2["liq_total"] = 5.0, -9.0, -4.0
    parts = [slice_metrics(r2, c0, c1, rule="bare", is_last=(k == 3))
             for k, (c0, c1) in enumerate(zip(cut_points(n, 4)[:-1], cut_points(n, 4)[1:]))]
    got = [round(x["liq"], 6) for x in parts]
    if got != [1.0, 0.0, 0.0, -5.0]:
        print("САМОТЕСТ 6a ПРОВАЛ: точная разметка по четвертям", got)
        ok = False
    if abs(sum(got) - r2["liq_total"]) > 1e-9:
        print("САМОТЕСТ 6b ПРОВАЛ: сумма по четвертям != ликвидация", sum(got))
        ok = False

    # 6c. разметка ПО РЫНКУ обязана давать ДРУГОЕ число - иначе флаг мёртв
    r2["fclose"] = np.zeros(n) + 7.0
    mk = slice_metrics(r2, 0, n // 2, rule="bare", mark=True)
    if abs(mk["liq"] - (1.0 + 7.0)) > 1e-9:
        print("САМОТЕСТ 6c ПРОВАЛ: рыночная разметка", mk["liq"])
        ok = False

    # 7. ПОДСАЖЕННЫЕ ПОЛОМКИ в сверке денег: каждое из трёх тождеств
    #    обязано ловиться по отдельности
    good = make(3, 1.0, 1.0)
    good["cycles"] = [(float(good["epoch"][0]), float(good["epoch"][9]), 3.0, True, 1.0),
                      (float(good["epoch"][5]), None, -2.0, False, 1.0)]
    good["net"], good["ocf"], good["liq_total"] = 3.0, -2.0, 1.0
    if money_check(good) != "":
        print("САМОТЕСТ 7a ПРОВАЛ: честная карточка забракована:", money_check(good))
        ok = False
    for field, want in (("net", "закрытые"), ("ocf", "открытые"), ("liq_total", "net + open")):
        broke = dict(good)
        broke[field] = good[field] + 100.0
        why = money_check(broke)
        if not why.startswith(want):
            print("САМОТЕСТ 7b ПРОВАЛ: поломка в %s не поймана (%r)" % (field, why))
            ok = False

    # 8. ПОДСАЖЕННАЯ ПОЛОМКА ПЕЧАТИ. Дважды за 21.09 отрисовка падала на
    #    ratio = None (нулевой разброс между кандидатами), и оба раза это
    #    было ПОСЛЕ счёта. Медиана обязана переживать None и NaN.
    if not math.isnan(med([1.0, None, 3.0])):
        if abs(med([1.0, None, 3.0]) - 2.0) > 1e-9:
            print("САМОТЕСТ 8 ПРОВАЛ: med не пережил None", med([1.0, None, 3.0]))
            ok = False
    else:
        print("САМОТЕСТ 8 ПРОВАЛ: med вернул nan при живых числах")
        ok = False
    if not math.isnan(med([None, None])):
        print("САМОТЕСТ 8b ПРОВАЛ: med из одних None обязан быть nan")
        ok = False
    if not math.isnan(med([])):
        print("САМОТЕСТ 8c ПРОВАЛ: med пустого обязан быть nan")
        ok = False

    print("САМОТЕСТ T-387:", "ПРОЙДЕН" if ok else "ПРОВАЛЕН")
    return 0 if ok else 1


# ------------------------------------------------------------------ main --
def render_json(path: str) -> str:
    """ОТРИСОВКА ИЗ ЧИСЕЛ НА ДИСКЕ, без единого чтения карточек.

    Смысл не в удобстве: дефект печати дважды за день уносил счёт, и пока
    печать сидит внутри счёта, она этот счёт заложница. Здесь она читает
    тот же JSON, что читал бы человек.
    """
    data = json.load(io.open(path, encoding="utf-8"))
    names = ["доход", "пол", "доход/пол", "пол/экспозиция",
             "корзин (контроль+)", "час дна (плацебо)"]
    L = []
    A = L.append
    for rule, R in data.items():
        legs = {k: v for k, v in R.items() if not k.startswith("_")}
        A("=" * 104)
        A("T-387 ПЕРЕНОСИТСЯ ЛИ ПОЛ. Определение пола: %s." % rule)
        A("Окно каждой ноги режется на 4 равные по ЧИСЛУ ЧАСОВ четверти,")
        A("меряются ВСЕ 6 пар; кандидаты - конфиги кампании на одной ноге.")
        A("")
        A("   %-9s %5s%s" % ("нога", "канд", "".join("%19s" % n[:18] for n in names)))
        agg = {n: [] for n in names}
        for sym in sorted(legs):
            cells = []
            for n in names:
                v = [row["rho"] for p in legs[sym]["pairs"]
                     for row in p["rows"] if row["name"] == n]
                m = med(v)
                agg[n].append(m)
                cells.append("%19.3f" % m)
            A("   %-9s %5d%s" % (sym, legs[sym]["n_cand"], "".join(cells)))
        A("   %-9s %5s%s" % ("МЕДИАНА", "", "".join("%19.3f" % med(agg[n])
                                                    for n in names)))
        A("")
        A("ЧИТАТЬ ТАК: сравниваются ДВА первых столбца. Условие названо ДО счёта -")
        A("если rho пола НЕ НИЖЕ rho дохода, знаменатель не шумнее числителя и")
        A("деление законно. КОНТРОЛЬ+ обязан быть высоким, ПЛАЦЕБО - около СВОЕГО")
        A("перестановочного нуля, а не около нуля вообще.")
        A("")
        A("ВОРОТА ПРОЕКТА (rho > %.1f И drift/spread < %.1f) и нуль, медиана по парам:"
          % (rank_signal.RHO_MIN, rank_signal.RATIO_MAX))
        A("   %-20s %8s %13s %8s %10s %8s %s"
          % ("метрика", "rho", "drift/spread", "ворота", "p(перест)", "нуль95",
             "ног прошло"))
        for n in names:
            rr, rt, pp, nn, ok = [], [], [], [], 0
            for sym in sorted(legs):
                rows = [row for p in legs[sym]["pairs"]
                        for row in p["rows"] if row["name"] == n]
                if not rows:
                    continue
                rho = med([x["rho"] for x in rows])
                rat = med([x["ratio"] for x in rows])
                rr.append(rho)
                rt.append(rat)
                pp.append(med([x["p_perm"] for x in rows]))
                nn.append(med([x["null95"] for x in rows]))
                if rho > rank_signal.RHO_MIN and not math.isnan(rat) \
                        and rat < rank_signal.RATIO_MAX:
                    ok += 1
            A("   %-20s %8.3f %13.3f %8s %10.4f %8.3f %d из %d"
              % (n, med(rr), med(rt), "ДА" if ok > len(rr) / 2 else "нет",
                 med(pp), med(nn), ok, len(rr)))
        pool = R.get("_pool8") or {}
        if pool:
            A("")
            A("ПРОВЕРКА 8 (ловушка тикера): сырой пул против внутриножных рангов.")
            if R.get("_pool8_note"):
                A("   ВЫБОРКА ЗДЕСЬ ДРУГАЯ: %s - таблица выше считана на 300" % R["_pool8_note"])
                A("   карточках на ногу, эта проверка на меньшей. Сравнивать столбцы")
                A("   между таблицами нельзя, внутри этой - можно.")
            A("   %-22s %11s %14s %9s %8s" % ("метрика", "сырой пул",
                                              "внутриножный", "разрыв", "точек"))
            for n, v in pool.items():
                A("   %-22s %11.3f %14.3f %+9.3f %8d"
                  % (n, v["raw"], v["within"], v["raw"] - v["within"], v["n"]))
        A("")
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--family", default="V9", help="префикс каталогов кампаний")
    ap.add_argument("--per-leg", type=int, default=400)
    ap.add_argument("--legs", default="", help="через запятую, пусто - все")
    ap.add_argument("--cuts", type=int, default=4)
    ap.add_argument("--rule", default="so50", choices=FLOOR_RULES)
    ap.add_argument("--mark", action="store_true",
                    help="разметка дохода по рынку вместо точной (см. шапку)")
    ap.add_argument("--all-rules", action="store_true",
                    help="проверка 7: посчитать всеми тремя определениями пола")
    ap.add_argument("--out", default="docs/reports/T387_floor_transfer.txt")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--from-json", default="",
                    help="отрисовать уже посчитанные числа, не читая карточек")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.from_json:
        text = render_json(os.path.join(ROOT, a.from_json))
        out = os.path.join(ROOT, a.out)
        io.open(out, "w", encoding="utf-8").write(text + "\n")
        print(text)
        print("[t387] ->", out)
        return 0

    legs = [s.strip().upper() for s in a.legs.split(",") if s.strip()]
    print("[t387] собираю карточки семейства %s (до %d на ногу)" % (a.family, a.per_leg),
          flush=True)
    by_leg, bad_money, seen, bad_why = collect(a.family, a.per_leg, legs)
    print("[t387] ног %d, карточек всего %d, выброшено по сверке денег %d"
          % (len(by_leg), sum(len(v) for v in by_leg.values()), bad_money), flush=True)
    if not by_leg:
        print("[t387] нечего считать")
        return 1

    rules = list(FLOOR_RULES) if a.all_rules else [a.rule]
    out = os.path.join(ROOT, a.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)

    # СЧЁТ ЦЕЛИКОМ, ПОТОМ ДИСК, ПОТОМ ПЕЧАТЬ. Порядок именно такой, потому
    # что 21.09 дефект печати (ratio = None при нулевом разбросе) унёс 25
    # минут счёта: числа обязаны лечь на диск раньше, чем их кто-то
    # попробует отформатировать.
    all_res = {}
    payload = {}
    for rule in rules:
        res = {}
        for sym in sorted(by_leg):
            print("[t387] считаю %s (%s)" % (sym, rule), flush=True)
            res[sym] = judge_leg(by_leg[sym], a.cuts, rule, mark=a.mark)
        all_res[rule] = res
        payload[rule] = {
            sym: {"n_cand": r["n_cand"], "hours": r["hours"],
                  "exact_bad": r.get("exact_bad", 0),
                  "pairs": [{"i": p["i"], "j": p["j"],
                             "rows": [{k: v for k, v in row.items() if k != "extra"}
                                      for row in p["rows"]]}
                            for p in r["pairs"]]}
            for sym, r in res.items()}
        io.open(out.replace(".txt", ".json"), "w", encoding="utf-8").write(
            json.dumps(payload, ensure_ascii=False, indent=1))
        print("[t387] числа правила %s легли на диск" % rule, flush=True)

    for rule in rules:
        payload[rule]["_pool8"] = pool_check8(all_res[rule])
    io.open(out.replace(".txt", ".json"), "w", encoding="utf-8").write(
        json.dumps(payload, ensure_ascii=False, indent=1))

    texts = []
    for rule in rules:
        try:
            texts.append(render(by_leg, all_res[rule], rule, bad_money, seen,
                                bad_why, a.mark, payload[rule].get("_pool8")))
        except Exception as e:                       # печать не смеет ронять счёт
            texts.append("T-387 ОТРИСОВКА ПРАВИЛА %s УПАЛА: %r. Числа целы: %s"
                         % (rule, e, out.replace(".txt", ".json")))
            print("[t387] отрисовка %s упала: %r" % (rule, e), flush=True)
    text = "\n\n".join(texts)
    io.open(out, "w", encoding="utf-8").write(text + "\n")
    print(text)
    print("[t387] ->", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
