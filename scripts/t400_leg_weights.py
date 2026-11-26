# -*- coding: utf-8 -*-
"""T-400: РЫЧАГ, КОТОРЫЙ ПОКУПАЕТ ДОХОД ДЕШЕВЛЕ ЛОТА - МЕЖДУ НОГАМИ, НЕ ВНУТРИ.

ВОПРОС ОПЕРАТОРА, заданный 21.09: "есть ли геометрический рычаг, покупающий
доход ДЕШЕВЛЕ лота". Внутри одной ноги ответ уже измерен и он ОТРИЦАТЕЛЬНЫЙ:
T-328 на 13 ногах дал лот x2 -> доход x1.990, пол x2.025, сдвиг отношения
-1.4%. Лот покупает доход РОВНО по цене капитала, и ни одна из 57 семей
рычагов корпуса этого не изменила (T-391: закон ровно один, и это подъём лота).

НО ЭТО БЫЛ ОТВЕТ ПРО ОДНУ НОГУ. Между ногами арифметика ДРУГАЯ, и это видно
до всякого счёта:

    доход корзины   = СУММА  w_i * доход_i               - ЛИНЕЙНА по весам
    пол корзины     = МАКСИМУМ ПО ЧАСАМ от суммы кривых  - ВЫПУКЛ по весам

Линейная функция, делённая на выпуклую, не обязана быть постоянной вдоль
весов - в отличие от случая одной ноги, где обе половины растут в одну и ту
же меру. Ноги проваливаются в РАЗНЫЕ часы, и поэтому у смеси есть внутренний
оптимум, которого нет у одиночки. Это не гипотеза о рынке, это свойство
максимума суммы: он меньше суммы максимумов всегда, когда максимумы не
совпадают по времени.

КАК СЧИТАЕТСЯ. Задача ставится точно и решается точно, а не подбором:

    максимизировать   СУММА w_i * доход_i
    при               1.25 * (F + 0.5 * M) <= 1
                      F >= -СУММА w_i * плавающая_i(t)   для каждого часа t
                      M >=  СУММА w_i * маржа_i(t)       для каждого часа t
                      0 <= w_i <= WMAX

Обе половины дроби однородны по весам первой степени, поэтому максимум
отношения равен максимуму числителя при фиксированном знаменателе - и вся
задача становится линейной программой. Решает HiGHS.

ГЛАВНАЯ ОГОВОРКА, И ОНА ДОЛГ, А НЕ ГРАНИЦА КОРПУСА. Умножение часовой кривой
на w - ПРИБЛИЖЕНИЕ настоящего прогона с лотом x w. Насколько оно верно, у нас
измерено ровно в двух точках: T-328 дал на удвоении доход x1.990 (вместо
2.000) и пол x2.025 (вместо 2.000), то есть ошибка приближения 0.5% по доходу
и 1.3% по полу на удвоение. Поэтому веса ограничены полосой [0, 3]: за
пределами x3 у нас нет НИ ОДНОГО измерения, что кривая вообще так
масштабируется. И поэтому же вердикт этой программы - ЭКРАН, а не приговор:
победивший вектор весов обязан быть подтверждён настоящим прогоном.

ЗАПУСК:
    python -X utf8 scripts/t400_leg_weights.py --self-test
    python -X utf8 scripts/t400_leg_weights.py
    python -X utf8 scripts/t400_leg_weights.py --wmax 3.0 --perms 400
"""
import argparse
import io
import json
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T400_leg_weights.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T400_leg_weights.json")

WMAX = 3.0          # за x3 нет ни одного измерения масштабируемости кривой
LOT_STEP = 0.01     # брокерский шаг лота: веса округляются на него
RESERVE_MULT = 1.25
MARGIN_W = 0.5      # правило so50
RNG_SEED = 20260921


# ------------------------------------------------------------- матрица --
def build_matrix(legs: list, names: list):
    """(часы, F, M, доход) - numpy-матрицы нога x час.

    Один общий сетчатый индекс часов на все ноги: час, в который нога молчит,
    честно считается нулём, а не выбрасывается. Выбросить его значило бы
    сложить просадку одной ноги с несуществующим часом другой.
    """
    import numpy as np
    sel = [l for l in legs if l["symbol"] in set(names)]
    sel.sort(key=lambda l: names.index(l["symbol"]))
    # СЕТКА ПО ОБЪЕДИНЕНИЮ ОБЕИХ КРИВЫХ. Час, где плавающая пуста, а маржа
    # есть (и наоборот), существует: hourly_of кладёт значение в свой словарь
    # независимо. Строить индекс по одной кривой значит уронить прибор на
    # чужом часе - что он и сделал 21.09 на 1654300800.
    hours = sorted({h for l in sel for h in l["flo"]}
                   | {h for l in sel for h in l["mar"]})
    idx = {h: i for i, h in enumerate(hours)}
    F = np.zeros((len(sel), len(hours)), dtype=np.float64)
    M = np.zeros((len(sel), len(hours)), dtype=np.float64)
    for r, l in enumerate(sel):
        for h, v in l["flo"].items():
            F[r, idx[h]] = v
        for h, v in l["mar"].items():
            M[r, idx[h]] = v
    return np.asarray(hours), F, M, sel


def slice_matrix(hours, F, M, lo, hi):
    import numpy as np
    m = np.ones(len(hours), dtype=bool)
    if lo is not None:
        m &= hours >= lo
    if hi is not None:
        m &= hours < hi
    return hours[m], F[:, m], M[:, m]


def eval_weights(w, F, M, inc):
    """(доход, пол, доход/пол) при весах w. Точно те же формулы, что в LP."""
    import numpy as np
    w = np.asarray(w, dtype=np.float64)
    tot = float(w @ inc)
    fmin = float(np.min(w @ F)) if F.size else 0.0
    peak = float(np.max(w @ M)) if M.size else 0.0
    floor = RESERVE_MULT * (abs(min(0.0, fmin)) + MARGIN_W * peak)
    return tot, floor, (tot / floor if floor > 0 else float("nan"))


# ------------------------------------------------------------------ LP --
def solve_weights(F, M, inc, wmax=WMAX):
    """Точный оптимум доход/пол по весам. None, если LP не сошлась.

    Переменные: [w_0..w_{n-1}, F_slack, M_slack]. Минимизируем -доход при
    нормировке пола в единицу; отношение однородно, поэтому ответ не зависит
    от того, какой именно константой нормирован пол.
    """
    import numpy as np
    from scipy.optimize import linprog
    n, T = F.shape
    nv = n + 2
    c = np.zeros(nv)
    c[:n] = -inc

    rows, rhs = [], []
    # F_slack >= -(w @ F)[t]  <=>  (w @ F)[t] + F_slack >= 0  <=>  -F^T w - F_slack <= 0
    A1 = np.zeros((T, nv))
    A1[:, :n] = -F.T
    A1[:, n] = -1.0
    rows.append(A1)
    rhs.append(np.zeros(T))
    # M_slack >= (w @ M)[t]   <=>  M^T w - M_slack <= 0
    A2 = np.zeros((T, nv))
    A2[:, :n] = M.T
    A2[:, n + 1] = -1.0
    rows.append(A2)
    rhs.append(np.zeros(T))
    # нормировка пола: 1.25 * (F_slack + 0.5 * M_slack) <= 1
    A3 = np.zeros((1, nv))
    A3[0, n] = RESERVE_MULT
    A3[0, n + 1] = RESERVE_MULT * MARGIN_W
    rows.append(A3)
    rhs.append(np.array([1.0]))

    A = np.vstack(rows)
    b = np.concatenate(rhs)
    # F_slack и M_slack неотрицательны: пол не бывает отрицательным
    bounds = [(0.0, None)] * n + [(0.0, None), (0.0, None)]
    r = linprog(c, A_ub=A, b_ub=b, bounds=bounds, method="highs")
    if not r.success:
        return None
    w = np.asarray(r.x[:n])
    # нормируем так, чтобы САМАЯ КРУПНАЯ нога стояла на wmax: отношение
    # доход/пол однородно, а читать веса надо в лотах, не в долях единицы
    top = float(np.max(w)) if w.size else 0.0
    if top <= 0:
        return None
    return w * (wmax / top)


def round_to_lots(w, step=LOT_STEP, base=1.0):
    """Округление весов на брокерский шаг лота. Вес меньше шага - НОЛЬ.

    Это не косметика: вес 0.004 означает лот 0.004, которого у брокера нет,
    и нога с таким весом либо не откроется вовсе, либо откроется минимальным
    лотом - то есть втрое больше, чем считала программа.
    """
    import numpy as np
    q = np.round(np.asarray(w) / step) * step
    q[q < step] = 0.0
    return q


# -------------------------------------------------------------- контроль --
def random_weights_control(F, M, inc, perms, seed, wmax, ref_dp):
    """Случайные веса в той же полосе. Без них "оптимум лучше равных" ничего
    не значит: может оказаться, что лучше равных ЛЮБАЯ неровная смесь."""
    import numpy as np
    rng = random.Random(seed)
    n = F.shape[0]
    dps = []
    for _ in range(perms):
        w = np.array([rng.uniform(0.0, wmax) for _ in range(n)])
        if w.max() <= 0:
            continue
        dps.append(eval_weights(w, F, M, inc)[2])
    if not dps:
        return {}
    dps = [d for d in dps if d == d]
    beat = sum(1 for d in dps if d >= ref_dp)
    return {"n": len(dps), "med": _med(dps), "p90": _q(dps, 0.90),
            "max": max(dps), "beat": beat,
            "p": (beat + 1.0) / (len(dps) + 1.0)}


def _med(xs):
    xs = sorted(xs)
    k = len(xs) // 2
    return xs[k] if len(xs) % 2 else 0.5 * (xs[k - 1] + xs[k])


def _q(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(len(xs) * p))]


def leg_count_curve(F, M, inc, sizes, perms, seed):
    """Медиана доход/пол СЛУЧАЙНЫХ составов каждого размера.

    ЗАЧЕМ ОТДЕЛЬНО ОТ ОПТИМУМА. Оптимум весов - это ОТБОР, и он обязан
    доказывать перенос на чужой половине. А ЧИСЛО НОГ отбором не является
    вовсе: состав берётся случайный, и никакой винеровской курсы тут быть не
    может по построению. Поэтому кривая "доход/пол против числа ног" - это
    не находка, которую надо защищать, а структурный факт, и он одинаково
    верен на любой половине.
    """
    import numpy as np
    rng = random.Random(seed)
    n = F.shape[0]
    out = {}
    for k in sizes:
        if k > n:
            continue
        dps = []
        for _ in range(perms):
            w = np.zeros(n)
            for i in rng.sample(range(n), k):
                w[i] = 1.0
            dps.append(eval_weights(w, F, M, inc)[2])
        dps = [d for d in dps if d == d]
        if dps:
            out[k] = {"med": _med(dps), "p10": _q(dps, 0.10),
                      "p90": _q(dps, 0.90), "n": len(dps)}
    return out


def common_crisis(hours, F, sel, lo, hi, window_h=24):
    """Сколько ног проваливаются В ТОТ ЖЕ ЧАС, что и корзина целиком.

    ЗАЧЕМ. Диверсификация покупает капитал ровно настолько, насколько провалы
    ног НЕ совпадают: максимум суммы меньше суммы максимумов только при
    несовпадении. Если в окне есть общий шок, в который тонут все сразу,
    максимум суммы РАВЕН сумме максимумов, и добавление ног не покупает
    ничего. Эта функция мерит именно долю совпадающих - то есть объясняет
    кривую по числу ног, а не оставляет её читателю.
    """
    import numpy as np
    import datetime as dt
    hs, Fs = slice_matrix(hours, F, F, lo, hi)[0], slice_matrix(hours, F, F, lo, hi)[1]
    if Fs.size == 0:
        return {}
    tot = Fs.sum(axis=0)
    j = int(np.argmin(tot))
    worst_h = int(hs[j])
    near = 0
    own = []
    for r in range(Fs.shape[0]):
        k = int(np.argmin(Fs[r]))
        own.append(int(hs[k]))
        if abs(int(hs[k]) - worst_h) <= window_h * 3600:
            near += 1
    return {"worst_hour": dt.datetime.utcfromtimestamp(worst_h).strftime("%Y-%m-%d %H:%M"),
            "worst_sum": float(tot[j]), "legs": Fs.shape[0], "near": near,
            "share": near / float(Fs.shape[0]),
            "sum_of_solo": float(sum(-Fs[r].min() for r in range(Fs.shape[0]))),
            "joint": float(-tot[j])}


# ----------------------------------------------------------------- отчёт --
def run(perms: int, wmax: float) -> tuple:
    """table:ok - таблица про ВЕСА одной корзины, а не про две руки одного
    прогона: контроль здесь случайный вектор весов, а не контрольная рука, и
    парного счёта по окнам у неё нет по построению. Столбец сделок есть."""
    import numpy as np
    import costbook
    import t399_gross_summary as G

    legs, cards, head = G.load_legs(verbose=False)
    book, window, deposit, notes = head
    names = [l["symbol"] for l in legs if not l["banned"]]
    all_months = sorted({k for l in legs for k in l["monthly"]})
    # ONE window cut shared with t399: hi_all is the month AFTER the last one,
    # so half B's curves keep the last month whose income inc_slice credits
    # (T-505, rv-shared-2 F04: that month's hours used to drop out).
    lo_all, hi_all, mid = G.window_bounds(all_months)

    hours, F, M, sel = build_matrix(legs, names)
    inc_month = np.array([[l["monthly"].get(k, 0.0) for k in all_months]
                          for l in sel])

    def inc_slice(lo, hi):
        keep = [i for i, k in enumerate(all_months)
                if (lo is None or G.month_epoch(k) >= lo)
                and (hi is None or G.month_epoch(k) < hi)]
        return inc_month[:, keep].sum(axis=1)

    L = []
    A = L.append
    A("T-400: ПОКУПАЕТ ЛИ ДОХОД ДЕШЕВЛЕ ЛОТА РАСПРЕДЕЛЕНИЕ ЛОТА МЕЖДУ НОГАМИ")
    A("=" * 100)
    A(costbook.header_line(cards))
    A("Окно %s..%s, ног %d, часов в сетке %d, полоса весов [0, %.1f]."
      % (window[0], window[1], len(sel), len(hours), wmax))
    A("")
    A("ЗАЧЕМ. Внутри ОДНОЙ ноги лот покупает доход ровно по цене капитала:")
    A("T-328 на 13 ногах дал лот x2 -> доход x1.990, пол x2.025, сдвиг")
    A("отношения -1.4%. МЕЖДУ ногами арифметика другая: доход линеен по весам,")
    A("а совместный пол - максимум по часам от суммы кривых, то есть ВЫПУКЛ.")
    A("Максимум суммы меньше суммы максимумов всегда, когда провалы ног не")
    A("совпадают по времени. Значит внутренний оптимум весов обязан")
    A("существовать - вопрос только в том, ПЕРЕНОСИТСЯ ли он на чужую половину.")
    A("")

    out = {"book": book, "window": list(window), "legs": names, "wmax": wmax,
           "halves": {}}
    verdicts = []
    for tag, s_lo, s_hi, j_lo, j_hi in (("A -> B", lo_all, mid, mid, hi_all),
                                        ("B -> A", mid, hi_all, lo_all, mid)):
        hs, Fs, Ms = slice_matrix(hours, F, M, s_lo, s_hi)
        hj, Fj, Mj = slice_matrix(hours, F, M, j_lo, j_hi)
        inc_s, inc_j = inc_slice(s_lo, s_hi), inc_slice(j_lo, j_hi)

        w = solve_weights(Fs, Ms, inc_s, wmax)
        if w is None:
            A("   %s: линейная программа не сошлась" % tag)
            continue
        wq = round_to_lots(w)
        one = np.ones(len(sel))

        # ОТБОРОЧНАЯ половина: чего оптимум стоит ТАМ, где его нашли
        d_sel_opt = eval_weights(wq, Fs, Ms, inc_s)
        d_sel_one = eval_weights(one, Fs, Ms, inc_s)
        # СУДЕБНАЯ половина: единственное честное число
        d_opt = eval_weights(wq, Fj, Mj, inc_j)
        d_one = eval_weights(one, Fj, Mj, inc_j)
        # РАЗДЕЛЕНИЕ ДВУХ ЭФФЕКТОВ, без которого вывод не читается. LP делает
        # сразу две вещи: выбрасывает плохие ноги и перекашивает веса между
        # оставшимися. Первое - это отбор ноги по доходу, он уже разрешён и
        # измерен. Новое здесь ТОЛЬКО второе. Поэтому рядом с оптимумом
        # считается РАВНОВЕСНАЯ корзина ИЗ ТЕХ ЖЕ НОГ: разница между ней и
        # оптимумом и есть цена самих весов.
        sup = (wq > 0).astype(float)
        d_sup = eval_weights(sup, Fj, Mj, inc_j)
        ctl = random_weights_control(Fj, Mj, inc_j, perms, RNG_SEED, wmax,
                                     d_opt[2])

        gain_in = 100.0 * (d_sel_opt[2] / d_sel_one[2] - 1.0)
        gain_out = 100.0 * (d_opt[2] / d_one[2] - 1.0)
        gain_w = 100.0 * (d_opt[2] / d_sup[2] - 1.0)
        A("   ОТБОР НА ПОЛОВИНЕ %s" % tag.split(" ")[0])
        A("      веса (лотовый множитель к паспортному лоту):")
        for i, l in enumerate(sel):
            if wq[i] > 0:
                A("         %-8s %.2f" % (l["symbol"], wq[i]))
        dropped = [sel[i]["symbol"] for i in range(len(sel)) if wq[i] <= 0]
        if dropped:
            A("         ВЫБРОШЕНЫ СОВСЕМ: %s" % ", ".join(dropped))
        A("      НА СВОЕЙ половине (в выборке, читать как потолок):")
        A("         оптимум доход %.0f пол %.0f дох/пол %.3f против равных "
          "%.0f / %.0f / %.3f -> %+.1f%%"
          % (d_sel_opt[0], d_sel_opt[1], d_sel_opt[2],
             d_sel_one[0], d_sel_one[1], d_sel_one[2], gain_in))
        A("      НА ЧУЖОЙ половине (единственное честное число):")
        A("         оптимум доход %.0f пол %.0f дох/пол %.3f против равных "
          "%.0f / %.0f / %.3f -> %+.1f%%"
          % (d_opt[0], d_opt[1], d_opt[2],
             d_one[0], d_one[1], d_one[2], gain_out))
        A("      РАЗДЕЛЕНИЕ ЭФФЕКТОВ на чужой половине: та же корзина с")
        A("      РАВНЫМИ весами даёт дох/пол %.3f. Значит из %+.1f%% общей"
          % (d_sup[2], gain_out))
        A("      прибавки на ОТБОР НОГ приходится %+.1f%%, а на сами ВЕСА"
          % (100.0 * (d_sup[2] / d_one[2] - 1.0)))
        A("      %+.1f%% - и новое здесь только второе." % gain_w)
        if ctl:
            A("      случайные веса в той же полосе, %d штук: медиана %.3f, "
              "90%% %.3f, лучший %.3f" % (ctl["n"], ctl["med"], ctl["p90"],
                                          ctl["max"]))
            A("      СЛУЧАЙНЫХ ВЕКТОРОВ, БЬЮЩИХ ОПТИМУМ: %d из %d, p = %.3f"
              % (ctl["beat"], ctl["n"], ctl["p"]))
        A("")
        verdicts.append({"out": gain_out, "weights": gain_w})
        out["halves"][tag] = {
            "weights": {sel[i]["symbol"]: float(wq[i]) for i in range(len(sel))},
            "in_sample": {"income": d_sel_opt[0], "floor": d_sel_opt[1],
                          "dp": d_sel_opt[2], "dp_equal": d_sel_one[2],
                          "gain_pct": gain_in},
            "out_sample": {"income": d_opt[0], "floor": d_opt[1],
                           "dp": d_opt[2], "dp_equal": d_one[2],
                           "dp_same_legs_equal": d_sup[2],
                           "gain_pct": gain_out, "gain_weights_pct": gain_w,
                           "gain_selection_pct":
                               100.0 * (d_sup[2] / d_one[2] - 1.0)},
            "control": ctl}

    # ------------------------------------------------ кривая по числу ног --
    A("ЧИСЛО НОГ ПРОТИВ ВЕСОВ: что покупается БЕЗ всякого отбора")
    A("-" * 100)
    A("Состав здесь СЛУЧАЙНЫЙ, и это не небрежность, а суть: число ног -")
    A("не отбор, поэтому доказывать перенос ему не надо. Медиана доход/пол")
    A("по %d случайным составам каждого размера, на обеих половинах отдельно."
      % perms)
    A("")
    KS = tuple(k for k in (1, 2, 3, 4, 6, 8, 10, 12, 14, 16) if k <= len(sel))
    A("   %-10s %s" % ("половина", "".join("%9s" % ("%d ног" % k) for k in KS)))
    curves = {}
    for tag, lo, hi in (("A", lo_all, mid), ("B", mid, hi_all)):
        _h, Fx, Mx = slice_matrix(hours, F, M, lo, hi)
        cur = leg_count_curve(Fx, Mx, inc_slice(lo, hi), KS, perms, RNG_SEED)
        curves[tag] = cur
        A("   %-10s %s" % (tag, "".join("%9.3f" % cur[k]["med"]
                                        if k in cur else "%9s" % "-"
                                        for k in KS)))
    out["leg_count_curve"] = curves
    A("")
    sat = {}
    for tag in ("A", "B"):
        c = curves.get(tag) or {}
        if 1 in c and max(c) in c:
            top = max(c, key=lambda k: c[k]["med"])
            A("   половина %s: от 1 ноги %.3f до лучшего размера %d ног %.3f -"
              % (tag, c[1]["med"], top, c[top]["med"]))
            A("      это x%.2f капитальной отдачи, купленные ОДНИМ только"
              % (c[top]["med"] / c[1]["med"] if c[1]["med"] else float("nan")))
            A("      сложением ног, без всякого выбора состава и весов.")
            # ГДЕ КРИВАЯ ВСТАЁТ. Берём ПЕРВЫЙ размер, чья медиана попадает в
            # 2% от максимума по всей кривой. Наивный вариант "первый, после
            # которого не выросло" ломается о шум: на половине B медиана трёх
            # ног случайно ниже медианы двух, и детектор объявлял потолок в
            # двух ногах при явном плато на четырёх.
            ks = sorted(c)
            best = max(c[k]["med"] for k in ks)
            stop = next(k for k in ks if c[k]["med"] >= best * 0.98)
            sat[tag] = stop
            A("      КРИВАЯ ВСТАЁТ НА %d НОГАХ: дальше медиана не растёт."
              % stop)
    A("")
    A("   ПОЧЕМУ ПОЛОВИНЫ ОТВЕЧАЮТ ПО-РАЗНОМУ - ЭТО ИЗМЕРЕНО, А НЕ ОБЪЯСНЕНО")
    A("   СЛОВАМИ. Диверсификация покупает капитал ровно настолько, насколько")
    A("   провалы ног НЕ совпадают по времени. Считаем, сколько ног тонут в")
    A("   тот же день, что и вся корзина:")
    out["common_crisis"] = {}
    for tag, lo, hi in (("A", lo_all, mid), ("B", mid, hi_all)):
        cc = common_crisis(hours, F, sel, lo, hi)
        if not cc:
            continue
        out["common_crisis"][tag] = cc
        A("      половина %s: худший час корзины %s, в сутках от него лежит"
          % (tag, cc["worst_hour"]))
        A("         худший час %d ног из %d (%.0f%%); совместный пол %.0f"
          % (cc["near"], cc["legs"], 100 * cc["share"], cc["joint"]))
        A("         против суммы одиночных %.0f, то есть доля %.2f"
          % (cc["sum_of_solo"], cc["joint"] / cc["sum_of_solo"]
             if cc["sum_of_solo"] else float("nan")))
    if len(sat) == 2 and sat.get("A") != sat.get("B"):
        A("")
        A("   ВЫВОД ЭТОГО РАЗДЕЛА, и он важнее оптимума весов: ПОТОЛОК")
        A("   ДИВЕРСИФИКАЦИИ РАЗНЫЙ НА ДВУХ ПОЛОВИНАХ (%d ног против %d)."
          % (sat["A"], sat["B"]))
        A("   Складывать ноги имеет смысл ровно до тех пор, пока в окне нет")
        A("   общего шока. Как только он есть, максимум суммы становится")
        A("   близок к сумме максимумов, и следующая нога не покупает")
        A("   капитальной отдачи - она только добавляет оборот и издержки.")
        A("   ДЛЯ ПЛАНИРОВАНИЯ БРАТЬ НАДО МЕНЬШЕЕ ИЗ ДВУХ: окно без кризиса")
        A("   завышает пользу от числа ног, а кризисы приходят.")
    A("")
    A("ВЕРДИКТ")
    A("-" * 100)
    if len(verdicts) == 2:
        A("   Полная прибавка к доход/пол НА ЧУЖОЙ половине: %s."
          % ", ".join("%+.1f%%" % v["out"] for v in verdicts))
        A("   Из неё на САМИ ВЕСА (при том же наборе ног): %s."
          % ", ".join("%+.1f%%" % v["weights"] for v in verdicts))
        ws = [v["weights"] for v in verdicts]
        if all(x > 0 for x in ws):
            A("   ЗНАК СОВПАЛ НА ОБЕИХ СТОРОНАХ РАСКОЛА, и он ПОЛОЖИТЕЛЕН.")
            A("   ИЗМЕРЕНО: распределение лота между ногами покупает доход")
            A("   дешевле, чем подъём лота внутри ноги. Внутри ноги сдвиг")
            A("   отношения -1.4% (T-328), здесь он положителен на обеих")
            A("   половинах - и это не геометрический рычаг, а портфельный.")
        elif all(x <= 0 for x in ws):
            A("   ЗНАК СОВПАЛ И ОН ОТРИЦАТЕЛЕН. ИЗМЕРЕНО: оптимум весов НЕ")
            A("   переносится. Выпуклость пола существует, но оптимум садится")
            A("   на худший час ОТБОРОЧНОЙ половины, а на чужой половине")
            A("   худший час другой - это винеровское проклятие в чистом виде.")
        else:
            A("   ЗНАК РАЗОШЁЛСЯ по сторонам раскола - вывода нет, и это сам")
            A("   по себе ответ: две половины одного окна дают разный ответ.")
    A("")
    A("   ДОЛГ (владелец T-400): умножение часовой кривой на вес есть")
    A("   ПРИБЛИЖЕНИЕ настоящего прогона с лотом x вес. Измерено оно в двух")
    A("   точках (T-328, удвоение): ошибка 0.5% по доходу и 1.3% по полу.")
    A("   Победивший вектор весов обязан быть подтверждён настоящим прогоном,")
    A("   и до этого прогона вердикт - ЭКРАН, а не приговор.")
    A("   ГРАНИЦА КОРПУСА: полоса весов [0, %.1f] - за x3 у нас нет ни одного"
      % wmax)
    A("   измерения, что кривая вообще так масштабируется.")
    return NL.join(L) + NL, out


# --------------------------------------------------------------- самотест --
def self_test() -> int:
    import numpy as np
    ok = True

    # 1. НЕРАВНЫЕ ВЕСА ВЫИГРЫВАЮТ, когда ноги различаются ЭФФЕКТИВНОСТЬЮ:
    #    у первой провал вдесятеро мельче при вдесятеро большем доходе.
    F = np.array([[-1.0, 0.0], [0.0, -10.0]])
    M = np.zeros((2, 2))
    inc = np.array([100.0, 10.0])
    w = solve_weights(F, M, inc, wmax=3.0)
    assert w is not None
    assert w[0] > w[1], w
    dp_opt = eval_weights(w, F, M, inc)[2]
    dp_one = eval_weights(np.ones(2), F, M, inc)[2]
    assert dp_opt > dp_one, (dp_opt, dp_one)

    # 1b. ПРИБОР НЕ ВЫДУМЫВАЕТ ПРИБАВКУ. Две ноги, одинаковые во всём, кроме
    #     ЧАСА провала: равные веса тут и есть оптимум, потому что вторая нога
    #     добирается бесплатно ровно до глубины первой. Утверждение "разные
    #     часы провала сами по себе дают выигрыш" ЛОЖНО, и тест это сторожит.
    Fe = np.array([[-10.0, 0.0], [0.0, -10.0]])
    ie = np.array([100.0, 100.0])
    we = solve_weights(Fe, np.zeros((2, 2)), ie, wmax=3.0)
    assert abs(eval_weights(we, Fe, np.zeros((2, 2)), ie)[2]
               - eval_weights(np.ones(2), Fe, np.zeros((2, 2)), ie)[2]) < 1e-9

    # 2. ОДНА НОГА: оптимизировать нечего, отношение обязано быть ПОСТОЯННЫМ
    #    по весу - ровно тот случай, который T-328 измерил на прогонах.
    F1 = np.array([[-10.0, -4.0]])
    M1 = np.array([[20.0, 5.0]])
    i1 = np.array([50.0])
    a = eval_weights([1.0], F1, M1, i1)[2]
    b = eval_weights([2.7], F1, M1, i1)[2]
    assert abs(a - b) < 1e-12, (a, b)

    # 3. СОВПАДАЮЩИЕ ПРОВАЛЫ: выгоды от смеси быть НЕ ДОЛЖНО, и прибор обязан
    #    это показать, а не выдумать прибавку.
    F2 = np.array([[-10.0, 0.0], [-10.0, 0.0]])
    M2 = np.zeros((2, 2))
    i2 = np.array([100.0, 100.0])
    w2 = solve_weights(F2, M2, i2, wmax=3.0)
    assert abs(eval_weights(w2, F2, M2, i2)[2]
               - eval_weights(np.ones(2), F2, M2, i2)[2]) < 1e-9

    # 4. МАРЖА ВХОДИТ В ПОЛ с весом 0.5 и множителем 1.25
    F3 = np.array([[-8.0]])
    M3 = np.array([[40.0]])
    _, fl, _ = eval_weights([1.0], F3, M3, np.array([1.0]))
    assert abs(fl - (8.0 + 0.5 * 40.0) * 1.25) < 1e-9, fl

    # 5. ОКРУГЛЕНИЕ НА ШАГ ЛОТА: вес меньше шага обязан стать нулём, а не
    #    лотом, которого у брокера нет
    q = round_to_lots(np.array([0.004, 0.0149, 1.2345]))
    assert q[0] == 0.0 and abs(q[1] - 0.01) < 1e-12 and abs(q[2] - 1.23) < 1e-12, q

    print("[t400] САМОТЕСТ: %s" % ("порядок" if ok else "ЕСТЬ ОШИБКИ"))
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--perms", type=int, default=400)
    ap.add_argument("--wmax", type=float, default=WMAX)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    text, data = run(a.perms, a.wmax)
    os.makedirs(os.path.dirname(OUT_TXT), exist_ok=True)
    io.open(OUT_TXT, "w", encoding="utf-8").write(text)
    io.open(OUT_JSON, "w", encoding="utf-8").write(
        json.dumps(data, ensure_ascii=False, indent=1, default=str) + NL)
    print(text)
    print("[t400] ->", OUT_TXT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
