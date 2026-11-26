# -*- coding: utf-8 -*-
"""T-413: ПАНЕЛЬ КВАРТАЛ-НА-СИМВОЛ - МНОГО ПРИЗНАКОВ ПРОТИВ ОДНОЙ МИШЕНИ.

ВОПРОС ОПЕРАТОРА 22.09: "намайнить сразу много гипотетических признаков и
искать те, которые работают на обеих половинах".

ХОД ВЕРНЫЙ, НО УЗКОЕ МЕСТО НЕ В ПРИЗНАКАХ. Порог, который обязан взять
лучший из K признаков при 23 символах: лучший из 30 - это |rho| 0.669, из
тысячи - 0.863. Сильнейшее наблюдение проекта против медианы кампании -
0.454. Майнить можно сколько угодно; корпус запрещает вывод арифметически.

СДВИГАЕТ УЗКОЕ МЕСТО ЕДИНИЦА НАБЛЮДЕНИЯ. У каждого символа шестнадцать
кварталов. Признак в квартале q против исхода в КВАРТАЛЕ q+1 даёт n около
330 вместо 23, порог для лучшего из тысячи падает до 0.21, а тест
становится ОПЕРЕЖАЮЩИМ.

И ГЛАВНОЕ, ЧТО ПАНЕЛЬ ДАЁТ ДАРОМ: вычитание среднего ПО СИМВОЛУ убивает
разом все ловушки 21.09 - пипсовую условность, уровень цены, признак иены,
качество ноги. Остаётся вопрос "меняется ли доход символа, когда меняется
его лента", и он про рынок, а не про соглашения котировки.

ЧТО ЗАФИКСИРОВАНО ДО СЧЁТА (docs/tasks.yaml, T-413):
  * нуль БЛОЧНЫЙ - переставляются символы целиком;
  * признак из ПРОШЛОГО, исход из БУДУЩЕГО, ни одного современного;
  * отложенный последний год не трогается до конца;
  * множественность - нуль на ЛУЧШИЙ, плюс эффективная размерность;
  * в пространство признаков подсажены ЗАВЕДОМО ПУСТЫЕ.

ЗАПУСК:
    python -X utf8 scripts/t413_panel_mine.py --self-test
    python -X utf8 scripts/t413_panel_mine.py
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
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T413_panel_mine.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T413_panel_mine.json")

HOLDOUT_QUARTERS = 4        # ПРЕДЗАЯВЛЕНО: последний год не трогаем
LOOKBACK_DAYS = 90          # лента, на которой считается признак
MIN_CELLS_PER_SYM = 6
PERMS = 5000
SEED = 20260922
PLACEBO_N = 6               # заведомо пустых признаков в пространстве


# ------------------------------------------------------------- признаки --
def mine(close, high, low, rng=None) -> dict:
    """Много признаков одного отрезка ленты. Все БЕЗРАЗМЕРНЫЕ.

    Безразмерность не косметика: 21.09 выяснилось, что решающий тест
    T-409 проходила чистая условность котировки (пипс и уровень цены).
    Здесь каждый признак - отношение, поэтому пипс сокращается по
    построению и эта дверь закрыта заранее.
    """
    import numpy as np
    out = {}
    c = np.asarray(close, dtype=float)
    h = np.asarray(high, dtype=float)
    l = np.asarray(low, dtype=float)
    if len(c) < 30 or np.any(c <= 0):
        return {}
    r = np.diff(np.log(c))
    if len(r) < 25 or np.std(r) == 0:
        return {}
    sd = float(np.std(r))
    span = float(np.max(h) - np.min(l))
    mean_c = float(np.mean(c))

    # --- размах и волатильность (в долях цены, не в пипсах)
    out["vol"] = sd
    out["range_med"] = float(np.median(h - l) / mean_c)
    out["range_max"] = float(np.max(h - l) / mean_c)
    out["span_rel"] = span / mean_c
    out["vol_of_vol"] = float(np.std(np.abs(r)) / (np.mean(np.abs(r)) or 1.0))
    out["mad_over_sd"] = float(np.mean(np.abs(r)) / sd)

    # --- путь против смещения: сколько лента прошла на единицу ухода
    out["path_span"] = float(np.sum(h - l) / span) if span > 0 else float("nan")
    out["path_net"] = float(np.sum(np.abs(r)) / max(abs(float(np.sum(r))), 1e-9))
    out["path_net"] = min(out["path_net"], 1e4)
    out["trendiness"] = float(abs(np.sum(r)) / np.sum(np.abs(r)))

    # --- память
    for lag in (1, 2, 3, 5):
        if len(r) > lag + 3:
            out["ac%d" % lag] = float(np.corrcoef(r[:-lag], r[lag:])[0, 1])
    for k in (2, 5, 10):
        m = len(r) // k * k
        if m >= 4 * k:
            agg = r[:m].reshape(-1, k).sum(axis=1)
            out["vr%d" % k] = float(np.var(agg) / (k * np.var(r)))

    # --- форма распределения
    z = (r - np.mean(r)) / sd
    out["skew"] = float(np.mean(z ** 3))
    out["kurt"] = float(np.mean(z ** 4))
    out["tail2"] = float(np.mean(np.abs(z) > 2.0))
    out["tail3"] = float(np.mean(np.abs(z) > 3.0))
    out["zero_share"] = float(np.mean(np.abs(r) < 0.2 * sd))

    # --- внутридневное против междневного
    tr = np.maximum(h[1:] - l[1:], np.abs(h[1:] - c[:-1]))
    tr = np.maximum(tr, np.abs(l[1:] - c[:-1]))
    out["gap_share"] = float(np.mean(np.abs(c[1:] - c[:-1]) /
                                     np.maximum(tr, 1e-12)))
    out["inside"] = float(np.mean((h[1:] <= h[:-1]) & (l[1:] >= l[:-1])))
    out["close_pos"] = float(np.mean((c[1:] - l[1:]) /
                                     np.maximum(h[1:] - l[1:], 1e-12)))

    # --- серии
    sgn = np.sign(r)
    runs, cur = [], 1
    for i in range(1, len(sgn)):
        if sgn[i] == sgn[i - 1] and sgn[i] != 0:
            cur += 1
        else:
            runs.append(cur)
            cur = 1
    runs.append(cur)
    out["run_mean"] = float(np.mean(runs))
    out["run_max"] = float(np.max(runs))
    out["up_share"] = float(np.mean(r > 0))

    # --- просадка самой цены внутри отрезка
    peak = np.maximum.accumulate(c)
    out["price_dd"] = float(np.max((peak - c) / peak))
    out["price_dd_dur"] = float(np.mean(c < peak))

    # --- масштабирование размаха: грубый показатель Хёрста
    parts = []
    for k in (2, 4):
        m = len(c) // k * k
        seg = c[:m].reshape(k, -1)
        parts.append(float(np.mean(seg.max(axis=1) - seg.min(axis=1))))
    if span > 0 and parts[0] > 0 and parts[1] > 0:
        out["hurst2"] = float(np.log(span / parts[0]) / np.log(2.0))
        out["hurst4"] = float(np.log(span / parts[1]) / np.log(4.0))

    # --- ЗАВЕДОМО ПУСТЫЕ признаки: тот же разброс, никакого смысла
    if rng is not None:
        for i in range(PLACEBO_N):
            out["PLACEBO%d" % i] = rng.gauss(0.0, 1.0)
    return out


# ------------------------------------------------------------- панель --
def quarters(lo: dt.date, hi: dt.date):
    """[(начало, конец)] по кварталам, полностью внутри [lo, hi]."""
    out = []
    y, q = lo.year, (lo.month - 1) // 3
    while True:
        a = dt.date(y + q // 4, (q % 4) * 3 + 1, 1)
        nq = q + 1
        b = dt.date(y + nq // 4, (nq % 4) * 3 + 1, 1)
        if b > hi:
            break
        if a >= lo:
            out.append((a, b))
        q = nq
    return out


def leg_panel(leg, qs, lookback=LOOKBACK_DAYS, rng=None):
    """[(квартал, признаки ДО квартала, исход В квартале)] для одной ноги."""
    import numpy as np
    import t396_tape_predicts as TP
    import t411_ledger_floor as L

    sym = leg["symbol"]
    d = TP.daily(sym)
    if d is None:
        return []
    dates = [x.date() if hasattr(x, "date") else x for x in d.index]
    c_all = d["close"].values
    h_all = d["high"].values
    l_all = d["low"].values

    flo, mar = leg["flo"], leg["mar"]
    hours = np.array(sorted(set(flo) | set(mar)), dtype=np.int64)
    F = np.array([flo.get(int(x), 0.0) for x in hours], dtype=float)
    M = np.array([mar.get(int(x), 0.0) for x in hours], dtype=float)
    cyc = leg["cycles"] or []
    own_worst = float(np.min(F)) if len(F) else 0.0
    if own_worst >= 0:
        return []

    prof = []
    for x in cyc:
        t = L.close_epoch(x)
        p = x.get("profit")
        if t and p is not None:
            prof.append((t, float(p)))
    prof.sort()

    out = []
    for a, b in qs:
        # ПРИЗНАК: лента, кончающаяся СТРОГО ДО начала квартала
        keep = [i for i, x in enumerate(dates)
                if a - dt.timedelta(days=lookback) <= x < a]
        if len(keep) < 40:
            continue
        f = mine(c_all[keep], h_all[keep], l_all[keep], rng=rng)
        if not f:
            continue
        # ИСХОД: закрытая прибыль квартала в долях СВОЕЙ худшей плавающей
        ta = int(dt.datetime(a.year, a.month, a.day).timestamp())
        tb = int(dt.datetime(b.year, b.month, b.day).timestamp())
        got = sum(p for t, p in prof if ta <= t < tb)
        hrs = (hours >= ta) & (hours < tb)
        if hrs.sum() < 200:
            continue
        out.append({"symbol": sym, "q": a.isoformat(),
                    "feat": f, "y": float(got / abs(own_worst))})
    return out


def build(verbose=True):
    import t399_gross_summary as G
    legs, cards, head = G.load_legs(verbose=verbose)
    book, window, deposit, notes = head
    lo = dt.date.fromisoformat(str(window[0])[:10])
    hi = dt.date.fromisoformat(str(window[1])[:10])
    qs = quarters(lo, hi)
    rng = random.Random(SEED)
    rows = []
    for l in legs:
        if l["banned"]:
            continue
        rows.extend(leg_panel(l, qs, rng=rng))
    return rows, qs, book, window, cards


# --------------------------------------------------------------- счёт --
def demean_by_symbol(rows, key):
    """Значения признака за вычетом среднего ПО СИМВОЛУ.

    Это и есть та бесплатная вещь, ради которой панель: всё, что постоянно
    внутри символа - пипс, уровень цены, иена, качество ноги - уходит в
    среднее и больше не может выиграть тест.
    """
    import numpy as np
    by = {}
    for r in rows:
        v = r["feat"].get(key)
        if v is not None and v == v:
            by.setdefault(r["symbol"], []).append(v)
    mu = {s: float(np.mean(v)) for s, v in by.items() if len(v) >= 3}
    out = []
    for r in rows:
        v = r["feat"].get(key)
        if v is None or v != v or r["symbol"] not in mu:
            continue
        out.append((r["symbol"], v - mu[r["symbol"]], r["y"]))
    return out


def demean_y_by_symbol(triples):
    """И мишень тоже центрируется по символу - иначе сравнение половинчато."""
    import numpy as np
    by = {}
    for s, x, y in triples:
        by.setdefault(s, []).append(y)
    mu = {s: float(np.mean(v)) for s, v in by.items()}
    return [(s, x, y - mu[s]) for s, x, y in triples]


def block_null(triples, perms=PERMS, seed=SEED):
    """Блочный нуль: переставляются СИМВОЛЫ целиком, а не строки.

    Кварталы одного символа не независимы. Перестановка строк считала бы
    330 клеток за 330 наблюдений и выдала бы p много меньше честного.
    Здесь у символа берётся ВЕКТОР признака другого символа - ломается
    привязка, а внутренняя структура обоих рядов цела.
    """
    import numpy as np
    import t396_tape_predicts as TP
    bysym = {}
    for s, x, y in triples:
        bysym.setdefault(s, []).append((x, y))
    syms = sorted(bysym)
    if len(syms) < 6:
        return float("nan"), float("nan"), []

    def stat(mapping):
        xs, ys = [], []
        for s in syms:
            src = bysym[mapping.get(s, s)]
            dst = bysym[s]
            n = min(len(src), len(dst))
            for i in range(n):
                xs.append(src[i][0])
                ys.append(dst[i][1])
        return TP.spearman(xs, ys) if len(xs) > 10 else float("nan")

    obs = stat({})
    rng = random.Random(seed)
    null = []
    for _ in range(perms):
        sh = syms[:]
        rng.shuffle(sh)
        v = stat(dict(zip(syms, sh)))
        if v == v:
            null.append(abs(v))
    return obs, (sum(1 for v in null if v >= abs(obs)) + 1.0) / (len(null) + 1.0), null


def effective_dim(rows, keys):
    """Эффективная размерность пространства признаков.

    Сотня коллинеарных признаков - это не сотня попыток. Считается по
    собственным числам корреляционной матрицы: exp(энтропия долей).
    """
    import numpy as np
    M = []
    for k in keys:
        col = [r["feat"].get(k) for r in rows]
        if any(v is None or v != v for v in col):
            continue
        M.append(col)
    if len(M) < 3:
        return float("nan")
    A = np.array(M, dtype=float)
    A = (A - A.mean(axis=1, keepdims=True))
    sd = A.std(axis=1, keepdims=True)
    sd[sd == 0] = 1.0
    A = A / sd
    C = np.corrcoef(A)
    C = np.nan_to_num(C, nan=0.0)
    ev = np.linalg.eigvalsh(C)
    ev = np.clip(ev, 1e-12, None)
    p = ev / ev.sum()
    return float(np.exp(-np.sum(p * np.log(p))))


def best_block_null(rows, keys, perms=2000, seed=SEED, within=True):
    """Нуль на ЛУЧШИЙ ИЗ ВСЕХ признаков, блочный по символам.

    Множественность закрывается не поправкой на глаз, а тем, что под нулём
    считается ТА ЖЕ величина - максимум по всем признакам. Иначе сотня
    попыток превращается в сотню шансов на красивое число.
    """
    import numpy as np
    import t396_tape_predicts as TP
    cols = {}
    for k in keys:
        tr = demean_by_symbol(rows, k)
        if within:
            tr = demean_y_by_symbol(tr)
        if len(tr) < 40:
            continue
        by = {}
        for s, x, y in tr:
            by.setdefault(s, []).append((x, y))
        if len(by) >= 6:
            cols[k] = by
    if not cols:
        return {}
    syms = sorted({s for by in cols.values() for s in by})

    def one(by, mapping):
        xs, ys = [], []
        for s in syms:
            src = by.get(mapping.get(s, s))
            dst = by.get(s)
            if not src or not dst:
                continue
            n = min(len(src), len(dst))
            for i in range(n):
                xs.append(src[i][0])
                ys.append(dst[i][1])
        return TP.spearman(xs, ys) if len(xs) > 20 else float("nan")

    obs = {k: one(by, {}) for k, by in cols.items()}
    obs = {k: v for k, v in obs.items() if v == v}
    if not obs:
        return {}
    best_k = max(obs, key=lambda k: abs(obs[k]))
    best_v = abs(obs[best_k])
    rng = random.Random(seed)
    null = []
    for _ in range(perms):
        sh = syms[:]
        rng.shuffle(sh)
        m = dict(zip(syms, sh))
        mx = 0.0
        for by in cols.values():
            v = one(by, m)
            if v == v and abs(v) > mx:
                mx = abs(v)
        null.append(mx)
    hits = sum(1 for v in null if v >= best_v)
    return {"per_feature": obs, "best": best_k, "best_abs": best_v,
            "p_best": (hits + 1.0) / (len(null) + 1.0),
            "null_median": float(np.median(null)),
            "null_q95": float(np.percentile(null, 95)),
            "perms": len(null), "n_features": len(cols)}


def rho_on(rows, key, within=True):
    """Ранговая связь признака с исходом на данном наборе клеток."""
    import t396_tape_predicts as TP
    tr = demean_by_symbol(rows, key)
    if within:
        tr = demean_y_by_symbol(tr)
    if len(tr) < 30:
        return float("nan"), 0
    return TP.spearman([x for _, x, _ in tr], [y for _, _, y in tr]), len(tr)


def run(perms=2000, verbose=True) -> tuple:
    """table:ok - таблица про то, предсказывает ли лента КВАРТАЛА доход
    СЛЕДУЮЩЕГО квартала; контрольной руки нет по построению, контроль -
    блочный нуль по символам, подсаженные пустые признаки и отложенный год."""
    import numpy as np
    import costbook
    import provenance

    rows, qs, book, window, cards = build(verbose=verbose)
    if len(rows) < 60:
        raise SystemExit("[t413] клеток мало: %d" % len(rows))
    allq = sorted({r["q"] for r in rows})
    hold_q = set(allq[-HOLDOUT_QUARTERS:])
    train = [r for r in rows if r["q"] not in hold_q]
    hold = [r for r in rows if r["q"] in hold_q]
    keys = sorted({k for r in rows for k in r["feat"]})
    real_keys = [k for k in keys if not k.startswith("PLACEBO")]
    fake_keys = [k for k in keys if k.startswith("PLACEBO")]

    L = []
    A = L.append
    A("T-413: ПАНЕЛЬ КВАРТАЛ-НА-СИМВОЛ - МНОГО ПРИЗНАКОВ ПРОТИВ ОДНОЙ МИШЕНИ")
    A("=" * 100)
    A(provenance.stamp(
        profile=str(book),
        units={"клеток": len(rows), "обучающих": len(train),
               "отложенных": len(hold),
               "символов": len({r["symbol"] for r in rows}),
               "признаков": len(real_keys), "пустых": len(fake_keys),
               "перестановок": perms},
        window="%s..%s" % (window[0], window[1]),
        source="дневные ленты тикового кэша + циклы паспортных карточек"))
    A(costbook.header_line(cards))
    A("")
    A("ЗАЧЕМ ПАНЕЛЬ. При 23 символах порог для лучшего из тридцати признаков")
    A("равен |rho| 0.669, для лучшего из тысячи - 0.863; сильнейшее, что")
    A("проект видел, это 0.454. Единица наблюдения тут (символ, квартал),")
    A("клеток %d вместо 23, и порог падает на порядок." % len(rows))
    A("")
    A("И ГЛАВНОЕ, ЧТО ПАНЕЛЬ ДАЁТ ДАРОМ: вычитание среднего ПО СИМВОЛУ")
    A("убирает всё, что внутри символа постоянно - пипс, уровень цены,")
    A("признак иены, качество ноги. Именно на этом сгорел T-409.")
    A("")
    A("ПРИЗНАК СЧИТАЕТСЯ ПО ЛЕНТЕ ЗА %d ДНЕЙ ДО НАЧАЛА КВАРТАЛА, исход - в"
      % LOOKBACK_DAYS)
    A("самом квартале. Ни одного современного признака.")
    A("")
    A("ОТЛОЖЕНО: последние %d квартала (%s) - в отборе НЕ участвуют."
      % (HOLDOUT_QUARTERS, ", ".join(sorted(hold_q))))
    A("")

    ed = effective_dim(train, real_keys)
    A("ЭФФЕКТИВНАЯ РАЗМЕРНОСТЬ ПРОСТРАНСТВА ПРИЗНАКОВ")
    A("-" * 100)
    A("   признаков %d, эффективных измерений %.1f. Сотня коллинеарных"
      % (len(real_keys), ed))
    A("   признаков - это не сотня попыток, и поправку надо брать по")
    A("   второму числу, а не по первому.")
    A("")

    A("ОБУЧАЮЩАЯ ПАНЕЛЬ: ЛУЧШИЕ ПРИЗНАКИ ВНУТРИ СИМВОЛА")
    A("-" * 100)
    res = best_block_null(train, keys, perms=perms)
    if not res:
        raise SystemExit("[t413] нуль не посчитался")
    per = res["per_feature"]
    order = sorted(per, key=lambda k: -abs(per[k]))
    A("   %-14s %9s %9s %8s" % ("признак", "внутри", "сырое", "клеток"))
    for k in order[:14]:
        raw, n = rho_on(train, k, within=False)
        mark = "  <<< ПУСТОЙ" if k.startswith("PLACEBO") else ""
        A("   %-14s %+9.3f %+9.3f %8d%s" % (k, per[k], raw, n, mark))
    A("")
    A("   ЛУЧШИЙ: %s, |rho| %.3f. Блочный нуль НА ЛУЧШИЙ ИЗ %d признаков"
      % (res["best"], res["best_abs"], res["n_features"]))
    A("   (%d перестановок СИМВОЛОВ целиком): медиана нуля %.3f, 95-я"
      % (res["perms"], res["null_median"]))
    A("   квантиль %.3f, p = %.4f" % (res["null_q95"], res["p_best"]))
    A("")

    A("ПЛАЦЕБО В САМОМ ПРОСТРАНСТВЕ: ГДЕ СТОЯТ ЗАВЕДОМО ПУСТЫЕ")
    A("-" * 100)
    ranks = {k: i + 1 for i, k in enumerate(order)}
    fr = sorted(ranks[k] for k in fake_keys if k in ranks)
    A("   пустых признаков %d, их места в порядке: %s"
      % (len(fake_keys), ", ".join(str(x) for x in fr) or "нет"))
    A("   лучшее место пустого: %s из %d"
      % (min(fr) if fr else "-", len(order)))
    if fr and min(fr) <= 3:
        A("   ПУСТОЙ ПРИЗНАК В ТРОЙКЕ ЛУЧШИХ. Отбор не работает, и дальше")
        A("   читать нечего: любое место в этой таблице занимает шум.")
    A("")

    A("ОТЛОЖЕННЫЙ ГОД: ТО ЖЕ ПРАВИЛО НА ДАННЫХ, КОТОРЫХ ОНО НЕ ВИДЕЛО")
    A("-" * 100)
    A("   Правило отбора названо ДО открытия холдаута: берётся признак с")
    A("   наибольшим |rho| внутри символа на обучающей панели.")
    A("")
    hb, nb = rho_on(hold, res["best"], within=True)
    tb = per[res["best"]]
    A("   %-14s %12s %12s %10s" % ("признак", "обучение", "холдаут", "клеток"))
    A("   %-14s %+12.3f %+12.3f %10d" % (res["best"], tb, hb, nb))
    for k in order[1:4]:
        h2, n2 = rho_on(hold, k, within=True)
        A("   %-14s %+12.3f %+12.3f %10d" % (k, per[k], h2, n2))
    A("")
    keep = (hb == hb and tb != 0 and hb * tb > 0 and abs(hb) >= 0.5 * abs(tb))
    A("ВЕРДИКТ")
    A("-" * 100)
    if fr and min(fr) <= 3:
        A("   ОТБОР НЕ РАБОТАЕТ: пустой признак вошёл в тройку лучших.")
        A("   Ни один результат этой таблицы заявлять нельзя.")
    elif res["p_best"] > 0.05:
        A("   НА ОБУЧАЮЩЕЙ ПАНЕЛИ НЕТ НИЧЕГО: лучший из %d признаков даёт"
          % res["n_features"])
        A("   |rho| %.3f при p %.4f на блочном нуле. Холдаут открывать"
          % (res["best_abs"], res["p_best"]))
        A("   незачем - отбирать нечего.")
        A("   И ЭТО САМ ПО СЕБЕ ОТВЕТ НА ВОПРОС ОПЕРАТОРА: майнить признаки")
        A("   бесполезно не потому, что их мало, а потому, что связи нет")
        A("   даже там, где корпус позволяет её увидеть.")
    elif keep:
        A("   ЭДЖ. Признак %s держит знак и не меньше половины величины на"
          % res["best"])
        A("   отложенном годе: обучение %+.3f, холдаут %+.3f. Это первое"
          % (tb, hb))
        A("   опережающее правило проекта, пережившее холдаут.")
        A("   СЛЕДУЮЩИЙ ШАГ - прогон движком с этим признаком как воротами.")
    else:
        A("   НАШЛОСЬ НА ОБУЧЕНИИ, НЕ ПЕРЕЖИЛО ХОЛДАУТ. Лучший признак %s"
          % res["best"])
        A("   даёт %+.3f на обучении при p %.4f и %+.3f на отложенном годе."
          % (tb, res["p_best"], hb))
        A("   Предсказание (2) этой задачи сбылось: ставка была именно на")
        A("   это. Правило отбора из такого признака НЕ выводится.")
    A("")
    A("   ГРАНИЦА КОРПУСА: кварталов %d, символов %d. Блочный нуль считает"
      % (len(allq), len({r["symbol"] for r in rows})))
    A("      независимыми СИМВОЛЫ, и их по-прежнему два десятка - панель")
    A("      даёт точность оценки, но не независимость.")
    A("   ГРАНИЦА КОРПУСА: исход - закрытая прибыль квартала в долях своей")
    A("      худшей плавающей. Это не доход/пол кампании, а доход ОДНОГО")
    A("      отобранного конфига; на другой конфигурации числа будут иные.")

    out = {"book": book, "window": list(window), "cells": len(rows),
           "train": len(train), "hold": len(hold),
           "holdout_quarters": sorted(hold_q),
           "effective_dim": ed, "best": res["best"],
           "best_abs": res["best_abs"], "p_best": res["p_best"],
           "per_feature": per, "placebo_ranks": fr,
           "holdout_rho": hb, "train_rho": tb, "survives": bool(keep)}
    return NL.join(L) + NL, out


def self_test() -> int:
    import numpy as np

    # 1. КВАРТАЛЫ РЕЖУТСЯ РОВНО И ЦЕЛИКОМ ВНУТРИ ОКНА
    qs = quarters(dt.date(2022, 6, 1), dt.date(2023, 7, 1))
    assert qs[0] == (dt.date(2022, 7, 1), dt.date(2022, 10, 1)), qs[0]
    assert qs[-1] == (dt.date(2023, 4, 1), dt.date(2023, 7, 1)), qs[-1]
    assert len(qs) == 4, qs

    # 2. ПРИЗНАКИ БЕЗРАЗМЕРНЫ. Умножь всю ленту на сто - ни один признак
    #    не должен сдвинуться. Ради этого и закрыта дверь, в которую вошла
    #    условность котировки в T-409.
    rng = np.random.RandomState(3)
    c = 100.0 * np.exp(np.cumsum(rng.normal(0, 0.005, 200)))
    h = c * (1.0 + np.abs(rng.normal(0, 0.002, 200)))
    l = c * (1.0 - np.abs(rng.normal(0, 0.002, 200)))
    a = mine(c, h, l)
    b = mine(c * 100.0, h * 100.0, l * 100.0)
    assert a and b and set(a) == set(b)
    for k in a:
        assert abs(a[k] - b[k]) < 1e-6, (k, a[k], b[k])

    # 3. ВЫЧИТАНИЕ СРЕДНЕГО ПО СИМВОЛУ УБИВАЕТ МЕЖСИМВОЛЬНЫЙ СДВИГ.
    #    Два символа, у каждого признак и мишень СВЯЗАНЫ ВНУТРИ, но уровни
    #    разные и разнонаправленные: сырая связь около нуля, внутренняя -
    #    единица. Это и есть то, ради чего панель.
    rows = []
    for s, base_x, base_y in (("A", 0.0, 10.0), ("B", 100.0, 0.0)):
        for i in range(5):
            rows.append({"symbol": s, "q": "q%d" % i,
                         "feat": {"f": base_x + i}, "y": base_y + i})
    import t396_tape_predicts as TP
    raw = TP.spearman([r["feat"]["f"] for r in rows], [r["y"] for r in rows])
    tr = demean_y_by_symbol(demean_by_symbol(rows, "f"))
    inside = TP.spearman([x for _, x, _ in tr], [y for _, _, y in tr])
    assert abs(inside - 1.0) < 1e-9, inside
    assert abs(raw) < abs(inside), (raw, inside)

    # 4. БЛОЧНЫЙ НУЛЬ ПЕРЕСТАВЛЯЕТ СИМВОЛЫ, А НЕ СТРОКИ: на данных БЕЗ связи
    #    он обязан давать большой p, иначе он не нуль, а генератор находок.
    rng2 = np.random.RandomState(7)
    rows2 = []
    for j in range(12):
        s = "S%02d" % j
        for i in range(12):
            rows2.append({"symbol": s, "q": "q%02d" % i,
                          "feat": {"f": float(rng2.normal())},
                          "y": float(rng2.normal())})
    tr2 = demean_y_by_symbol(demean_by_symbol(rows2, "f"))
    obs, p, _ = block_null(tr2, perms=300, seed=5)
    assert p > 0.05, (obs, p)

    # 5. ЭФФЕКТИВНАЯ РАЗМЕРНОСТЬ: три КОПИИ одного признака - это один
    #    признак, а три независимых - три.
    same = [{"symbol": "A", "q": str(i),
             "feat": {"a": float(i), "b": float(i), "c": float(i)}, "y": 0.0}
            for i in range(30)]
    assert effective_dim(same, ["a", "b", "c"]) < 1.2
    ind = [{"symbol": "A", "q": str(i),
            "feat": {"a": float(rng2.normal()), "b": float(rng2.normal()),
                     "c": float(rng2.normal())}, "y": 0.0}
           for i in range(400)]
    assert effective_dim(ind, ["a", "b", "c"]) > 2.5

    print("self-test: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--perms", type=int, default=2000)
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    txt, js = run(perms=a.perms, verbose=not a.quiet)
    with io.open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(txt)
    with io.open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(js, f, ensure_ascii=False, indent=1, default=str)
    sys.stdout.write(txt)
    sys.stdout.write("%s-> %s%s" % (NL, OUT_TXT, NL))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
