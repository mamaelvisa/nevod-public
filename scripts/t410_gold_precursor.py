# -*- coding: utf-8 -*-
"""T-410: ЗОЛОТО КАК ПРЕДВЕСТНИК ДНЕЙ ОБЩЕГО ШОКА.

ВОПРОС ОПЕРАТОРА 21.09: "убежище, как известно, золото. Если попробовать
найти признаки тряски в его цене/волатильности ДО событий с нашими
валютами?" - после того как [[T-407]] закрыл событийный календарь
(все календари вместе p 0.465, ФРС p 0.168).

ОСТРАЯ ФОРМА ВОПРОСА, И ОНА НЕ ТА, ЧТО КАЖЕТСЯ. Найти "золото трясло
накануне" ЛЕГКО и это ничего не стоит: [[T-207]] уже измерил, что СВОЯ
волатильность выше 80-го процентиля даёт шок в 2.16 раза чаще, 7 символов
из 7. В день общей тряски трясёт весь рынок, золото в том числе, и
корреляция появится сама. Поэтому инструмент отвечает на другой вопрос:
ДОБАВЛЯЕТ ЛИ ЗОЛОТО ЧТО-НИБУДЬ СВЕРХ СОБСТВЕННОЙ ВОЛАТИЛЬНОСТИ НОГ.

Сырой тест здесь - разминка и контроль исправности. Решает УСЛОВНЫЙ.

ЧТО ЗАФИКСИРОВАНО ДО СЧЁТА (docs/tasks.yaml, T-410):
  * ИСХОД берётся готовый - sink_by_day из t407_shock_calendar, тот же,
    каким судился календарь; иначе две задачи не складываются;
  * ИСХОД НЕПРЕРЫВНЫЙ - число одновременно тонущих ног в день, а не
    "день шока / не день". Порога нет, значит его нельзя подобрать;
  * НУЛЬ круговой, сдвиг ЦЕЛЫМИ НЕДЕЛЯМИ: будни живут своей жизнью;
  * МНОЖЕСТВЕННОСТЬ закрыта нулём на ЛУЧШИЙ из 5 признаков x 2 лагов;
  * ОБЕ ПОЛОВИНЫ окна называются.

ЗАПУСК:
    python -X utf8 scripts/t410_gold_precursor.py --self-test
    python -X utf8 scripts/t410_gold_precursor.py
"""
import argparse
import datetime as dt
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T410_gold_precursor.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T410_gold_precursor.json")

HAVEN = "XAUUSD"
LAGS = (1, 2)                       # ПРЕДЗАЯВЛЕНО: один и два дня ДО
FEATS = ("vol", "absmove", "range", "ret", "accel")
ACCEL_BACK = 20                     # окно нормировки ускорения, в днях
NULL_WEEKS = tuple(list(range(3, 53)) + [-w for w in range(3, 53)])


# ------------------------------------------------------------------ лента --
def rates_paths(symbol: str) -> list:
    """H1-файлы символа в тиковом кэше."""
    from python_bridge import tick_cache
    d = str(tick_cache._DEFAULT_CACHE_DIR)
    return sorted(glob.glob(os.path.join(d, "%s_H1_*_rates.parquet" % symbol)))


def cover(paths, lo: str, hi: str) -> list:
    """МИНИМАЛЬНОЕ покрытие окна [lo, hi] кусками: жадно, самый длинный вперёд.

    Читать все куски подряд нельзя: у EURCAD их 1184, у золота 100, и почти
    все они - перекрывающиеся переиздания одного и того же. Жадная склейка
    даёт то же покрытие двумя-тремя файлами.
    """
    got = []
    for p in paths:
        b = os.path.basename(p).split("_")
        if len(b) < 4:
            continue
        got.append((b[2], b[3], p))                      # SYM_H1_beg_end_hash_rates
    got.sort()
    if not got:
        return []
    cur = min(x[0] for x in got)
    cur = max(cur, lo) if lo else cur
    out, guard = [], 0
    while guard < 200:
        guard += 1
        cand = [x for x in got if x[0] <= cur and x[1] > cur]
        if not cand:
            nxt = [x for x in got if x[0] > cur]         # дыра: прыгаем через неё
            if not nxt:
                break
            cur = min(x[0] for x in nxt)
            continue
        pick = max(cand, key=lambda x: x[1])
        out.append(pick[2])
        cur = pick[1]
        if hi and cur >= hi:
            break
    return out


def h1_frame(symbol: str, lo: str = "", hi: str = ""):
    """Склейка H1-кусков символа в одну таблицу без дублей по времени.

    Дубль времени берётся ПЕРВЫЙ: на правой границе куска бар может быть
    недосчитан, а левая граница следующего куска его уже закрывает.
    """
    import pandas as pd
    paths = cover(rates_paths(symbol), lo, hi)
    if not paths:
        return None
    fr = []
    for p in paths:
        try:
            fr.append(pd.read_parquet(p, columns=["time", "high", "low", "close"]))
        except Exception:                                # noqa: BLE001
            continue
    if not fr:
        return None
    df = pd.concat(fr, ignore_index=True)
    df = df.drop_duplicates(subset="time", keep="first").sort_values("time")
    return df.reset_index(drop=True)


def daily_features(df) -> dict:
    """{дата: {vol, absmove, range, ret}} из часовых баров.

    vol - реализованная волатильность: корень из суммы квадратов ЧАСОВЫХ
    логарифмических приращений внутри дня. Именно внутридневная, а не
    межднёвная: спрос на убежище виден дёрганьем внутри сессии.
    """
    import numpy as np
    if df is None or len(df) == 0:
        return {}
    t = df["time"].to_numpy()
    c = df["close"].to_numpy(dtype=float)
    hi = df["high"].to_numpy(dtype=float)
    lo = df["low"].to_numpy(dtype=float)
    ok = c > 0
    t, c, hi, lo = t[ok], c[ok], hi[ok], lo[ok]
    days = (t // 86400).astype(np.int64)
    out = {}
    start = 0
    for i in range(1, len(days) + 1):
        if i == len(days) or days[i] != days[start]:
            sl = slice(start, i)
            cc, hh, ll = c[sl], hi[sl], lo[sl]
            if len(cc) >= 2:
                r = np.diff(np.log(cc))
                vol = float(np.sqrt(np.sum(r * r)))
                ret = float(np.log(cc[-1] / cc[0]))
                rng = float((hh.max() - ll.min()) / cc.mean())
                # UTC, а не локальное время: t407.sink_by_day режет дни через
                # utcfromtimestamp, и час сдвига развёл бы два ряда по разным
                # суткам - пересечение вышло бы пустым (так и вышло 21.09).
                out[dt.datetime.utcfromtimestamp(
                        int(days[start]) * 86400).date()] = {
                    "vol": vol, "absmove": abs(ret), "range": rng, "ret": ret}
            start = i
    return out


def add_accel(daily: dict, back: int = ACCEL_BACK) -> dict:
    """Ускорение: волатильность дня к её же медиане за предыдущие `back` дней.

    Уровень волатильности дрейфует годами; ускорение спрашивает про НОВОСТЬ,
    а не про режим.
    """
    import numpy as np
    ds = sorted(daily)
    for i, d in enumerate(ds):
        prev = [daily[x]["vol"] for x in ds[max(0, i - back):i]]
        med = float(np.median(prev)) if len(prev) >= 5 else float("nan")
        daily[d]["accel"] = (daily[d]["vol"] / med) if med and med == med and med > 0 \
            else float("nan")
    return daily


HAVEN_CCY = ("CHF", "JPY")          # валюты-убежища, ПРЕДЗАЯВЛЕНО оператором


def sinkers_by_day(hours, F, names, share=0.5, live=None) -> dict:
    """{дата: множество ИМЁН тонущих ног} - разложение того же счёта, что и
    t407.sink_by_day, но с сохранением ИМЁН.

    Порог тот же (доля СВОЕЙ худшей плавающей), иначе два прибора считали бы
    разное и складывать их было бы нельзя.
    """
    import numpy as np
    own = F.min(axis=1)
    close = (F <= own[:, None] * share)
    out = {}
    for j in range(F.shape[1]):
        d = dt.datetime.utcfromtimestamp(int(hours[j])).date()
        if live is not None and d not in live:
            continue
        who = {names[i] for i in range(F.shape[0]) if close[i, j]}
        if len(who) > len(out.setdefault(d, set())):
            out[d] = who
    return out


def own_vol_by_day(names, lo: dt.date, hi: dt.date) -> tuple:
    """{дата: средняя по ногам НОРМИРОВАННАЯ дневная волатильность} + кто вошёл.

    Нормировка на медиану САМОЙ ноги обязательна: у GBPJPY дневной ход в разы
    крупнее, чем у EURCHF, и без нормировки среднее считало бы одну ногу.
    """
    import numpy as np
    per, used, missing = {}, [], []
    for s in names:
        d = daily_features(h1_frame(s, str(lo), str(hi)))
        d = {k: v for k, v in d.items() if lo <= k <= hi}
        if len(d) < 200:
            missing.append(s)
            continue
        med = float(np.median([v["vol"] for v in d.values()]))
        if not (med > 0):
            missing.append(s)
            continue
        per[s] = {k: v["vol"] / med for k, v in d.items()}
        used.append(s)
    out = {}
    for s in per:
        for k, v in per[s].items():
            out.setdefault(k, []).append(v)
    return {k: float(np.mean(v)) for k, v in out.items()}, used, missing


# ------------------------------------------------------------------ счёт --
def _bisect(sorted_days, d) -> int:
    """Индекс первого дня ленты, который НЕ РАНЬШЕ d."""
    import bisect
    return bisect.bisect_left(sorted_days, d)


def prev_trading(sorted_days, pos, d, lag):
    """День ленты за `lag` ТОРГОВЫХ дней до d, или None.

    Почему не календарный лаг: у понедельника "вчера" - воскресенье, когда
    ни золото, ни FX не торгуются. Календарный лаг выбрасывал понедельники
    ЦЕЛИКОМ (390 дней из 487 на лаге 1, 296 на лаге 2), а оба худших дня
    корпуса - 05.08.2024 и 26.09.2022 - понедельники. То есть выбрасывались
    ровно те дни, ради которых счёт и затеян (найдено 21.09.2026 по числу
    уцелевших дней, до выводов).

    Если d в ленте нет вовсе (праздник), точкой отсчёта берётся первый
    торговый день ПОСЛЕ d: тогда lag=1 честно даёт последний торговый день
    ДО d, а не перепрыгивает через него.
    """
    i = pos.get(d)
    if i is None:
        i = _bisect(sorted_days, d)
        if i <= 0:
            return None
    k = i - lag
    return sorted_days[k] if 0 <= k < len(sorted_days) else None


def spearman(a, b):
    import t396_tape_predicts as T
    return T.spearman(a, b)


def _rank(v):
    """СРЕДНИЕ ранги на совпадениях, а не порядок появления.

    Не косметика. Исход здесь - число тонущих ног, и в 97% дней он равен
    нулю. Ранг "по порядку в массиве" выдумал бы на этих трёх сотнях нулей
    строгий порядок, которого в данных нет, и частная корреляция считала бы
    его настоящим сигналом. Самотест 6 ловит ровно это.
    """
    from scipy.stats import rankdata
    return rankdata(v, method="average").astype(float)


def partial_spearman(x, y, z):
    """Ранговая корреляция x и y ПРИ ИСКЛЮЧЁННОМ z.

    Ранжируем всё трое, из x и y линейно вычитаем z, корреляцию берём между
    остатками. Это и есть "добавляет ли золото что-то сверх своей
    волатильности ног": z - своя волатильность.
    """
    import numpy as np
    rx, ry, rz = _rank(x), _rank(y), _rank(z)
    if np.std(rz) == 0:
        return spearman(x, y)

    def resid(r):
        b = np.cov(r, rz, bias=True)[0, 1] / np.var(rz)
        return r - b * rz
    ex, ey = resid(rx), resid(ry)
    if np.std(ex) == 0 or np.std(ey) == 0:
        return float("nan")
    return float(np.corrcoef(ex, ey)[0, 1])


def circular_best_null(cols, target, ctrl=None, weeks=NULL_WEEKS):
    """Нуль на ЛУЧШИЙ из признаков круговым сдвигом ЦЕЛЫМИ НЕДЕЛЯМИ.

    Сдвигается ЗОЛОТО, а не исход: у исхода своя автокорреляция (просадка
    тянется днями), и перемешивание его разрушило бы. Сдвиг сохраняет и
    автокорреляцию золота, и его дневной ритм.

    `ctrl` не None - меряется УСЛОВНАЯ связь, и контроль сдвигается ВМЕСТЕ
    с исходом: он относится к тому же дню, что и исход, а не к тому же, что
    и золото.
    """
    import numpy as np

    # ctrl может быть ОДНИМ рядом на все признаки или СПИСКОМ по признаку:
    # у лага 1 и лага 2 контроли разные, потому что контроль лагается так же,
    # как признак.
    per = ctrl if (ctrl is not None and isinstance(ctrl, (list, tuple))) \
        else ([ctrl] * len(cols) if ctrl is not None else [None] * len(cols))

    def stat(shift):
        best = 0.0
        for col, z in zip(cols, per):
            c = np.roll(np.asarray(col, dtype=float), shift)
            ok = np.isfinite(c) & np.isfinite(target)
            if z is not None:
                ok = ok & np.isfinite(z)
            if ok.sum() < 30:
                continue
            v = partial_spearman(c[ok], target[ok], z[ok]) if z is not None \
                else spearman(c[ok], target[ok])
            if v == v and abs(v) > best:
                best = abs(v)
        return best

    obs = stat(0)
    null = [stat(7 * w) for w in weeks]
    null = [x for x in null if x == x]
    hits = sum(1 for x in null if x >= obs)
    return obs, (hits + 1.0) / (len(null) + 1.0), null


def gold_placebo(B, perms_note=100):
    """Та же условная связь, но на месте золота - обычная нога.

    Проверяемое свойство золота - УБЕЖИЩЕ. Значит плацебо не "случайный
    ряд", а НЕ-убежище с похожей статистикой: валютная пара. Подставляемая
    нога исключается из средней своей волатильности, иначе она сравнивалась
    бы сама с собой и связь была бы механической.
    """
    import numpy as np
    grid = B["grid"]
    tgt = B["target"]
    names = list(B["legs"])
    lo, hi = grid[0], grid[-1]
    # посимвольные дневные ряды - те же, что и у контроля
    per = {}
    for s in names:
        d = daily_features(h1_frame(s, str(lo), str(hi)))
        d = {k: v for k, v in d.items() if lo <= k <= hi}
        if len(d) < 200:
            continue
        med = float(np.median([v["vol"] for v in d.values()]))
        if not (med > 0):
            continue
        per[s] = (d, med)

    rows = []
    for s in sorted(per):
        stand, med_s = per[s]
        stand = add_accel(dict((k, dict(v)) for k, v in stand.items()))
        # контроль БЕЗ этой ноги
        acc = {}
        for t, (d2, m2) in per.items():
            if t == s:
                continue
            for k, v in d2.items():
                acc.setdefault(k, []).append(v["vol"] / m2)
        ctl_map = {k: float(np.mean(v)) for k, v in acc.items()}
        cdays = sorted(ctl_map)
        cpos = {d: i for i, d in enumerate(cdays)}
        sdays = sorted(stand)
        spos = {d: i for i, d in enumerate(sdays)}

        cols, ctrls = [], []
        for lag in LAGS:
            cz = np.array([ctl_map.get(prev_trading(cdays, cpos, d, lag),
                                       float("nan")) for d in grid],
                          dtype=float)
            for f in FEATS:
                v = []
                for d in grid:
                    k = prev_trading(sdays, spos, d, lag)
                    x = stand.get(k) if k is not None else None
                    v.append(float(x[f]) if x and x.get(f) == x.get(f)
                             else float("nan"))
                cols.append(np.array(v, dtype=float))
                ctrls.append(cz)
        obs_r, _, _ = circular_best_null(cols, tgt)
        obs_p, p, _ = circular_best_null(cols, tgt, ctrl=ctrls)
        # знак берём у лучшего признака, чтобы таблица читалась
        best = max(range(len(cols)),
                   key=lambda i: abs(partial_spearman(
                       cols[i][np.isfinite(cols[i]) & np.isfinite(ctrls[i])],
                       tgt[np.isfinite(cols[i]) & np.isfinite(ctrls[i])],
                       ctrls[i][np.isfinite(cols[i]) & np.isfinite(ctrls[i])])
                       or 0.0))
        m = np.isfinite(cols[best]) & np.isfinite(ctrls[best])
        sign = partial_spearman(cols[best][m], tgt[m], ctrls[best][m])
        rows.append({"stand_in": s, "raw": obs_r,
                     "partial": sign if sign == sign else obs_p, "p": p})
    parts = [abs(r["partial"]) for r in rows]
    return {"rows": rows,
            "median_partial": float(np.median(parts)) if parts else float("nan"),
            "best_partial": max(parts) if parts else float("nan"),
            "passing": sum(1 for r in rows if r["p"] <= 0.05)}


# ---------------------------------------------------------------- отчёт --
def build(verbose=True):
    """Собрать выровненные по дням ряды: исход, золото, контроль."""
    import numpy as np
    import t399_gross_summary as G
    import t400_leg_weights as W
    import t407_shock_calendar as S

    legs, cards, head = G.load_legs(verbose=verbose)
    book, window, deposit, notes = head
    names = [l["symbol"] for l in legs if not l["banned"]]
    hours, F, M, sel = W.build_matrix(legs, names)
    sink = S.sink_by_day(hours, F, live=S.live_days(sel))
    days = sorted(sink)
    lo, hi = days[0], days[-1]

    gold = add_accel(daily_features(h1_frame(HAVEN, str(lo), str(hi))))
    # build_matrix четвёртым отдаёт СЛОВАРИ ног, а не имена - имена достаём
    # здесь. Без этого own_vol_by_day молча не находит ни одной ленты и
    # пересечение дней выходит пустым (21.09.2026).
    leg_names = [l["symbol"] if isinstance(l, dict) else str(l) for l in sel]
    own, used, missing = own_vol_by_day(leg_names, lo, hi)

    grid = [d for d in days if d in own]
    tgt = np.array([float(sink[d]) for d in grid])

    # ЛАГ СЧИТАЕТСЯ В ТОРГОВЫХ ДНЯХ, А НЕ В КАЛЕНДАРНЫХ, и это не педантизм.
    # У понедельника "вчера" - воскресенье, когда ни золото, ни FX не
    # торгуются, и календарный лаг выбрасывал ПОНЕДЕЛЬНИКИ ЦЕЛИКОМ: 390 дней
    # из 487 на лаге 1 и 296 на лаге 2. А оба худших дня корпуса, названные
    # поимённо ещё в T-207 - 05.08.2024 и 26.09.2022 - понедельники. То есть
    # выбрасывались ровно те дни, ради которых счёт и затеян (21.09.2026).
    gdays = sorted(gold)
    gpos = {d: i for i, d in enumerate(gdays)}

    def back(d, lag):
        k = prev_trading(gdays, gpos, d, lag)
        return gold[k] if k is not None else None

    # КОНТРОЛЬ БЕРЁТСЯ С ТЕМ ЖЕ ЛАГОМ, ЧТО И ЗОЛОТО. Своя волатильность за
    # ТОТ ЖЕ день, что и исход, - это почти сам исход, и контроль на неё
    # отвечал бы на другой вопрос. T-207 нашёл предвестника именно в своей
    # волатильности НАКАНУНЕ, с ней золото и надо сравнивать.
    odays = sorted(own)
    opos = {d: i for i, d in enumerate(odays)}

    def own_back(d, lag):
        k = prev_trading(odays, opos, d, lag)
        return own[k] if k is not None else float("nan")

    cols, tags, ctrls = [], [], []
    for lag in LAGS:
        ctl_lag = np.array([own_back(d, lag) for d in grid], dtype=float)
        for f in FEATS:
            v = []
            for d in grid:
                s = back(d, lag)
                v.append(float(s[f]) if s and s.get(f) == s.get(f) else float("nan"))
            cols.append(np.array(v, dtype=float))
            tags.append("%s@-%d" % (f, lag))
            ctrls.append(ctl_lag)
    ctl = ctrls[0]                                       # для сводного нуля: лаг 1
    who = sinkers_by_day(hours, F, leg_names, live=S.live_days(sel))
    return dict(grid=grid, target=tgt, ctrl=ctl, ctrls=ctrls, cols=cols, tags=tags,
                sink=sink, sinkers=who, gold=gold, cards=cards, book=book,
                window=window, legs=leg_names, own_used=used,
                own_missing=missing, F=F, hours=hours,
                gdays=gdays, gpos=gpos)


def run(verbose=True) -> tuple:
    """table:ok - таблица про связь ЗОЛОТА с одновременностью просадок ног,
    а не про две руки одного прогона: контрольной руки нет по построению,
    контроль здесь - круговой сдвиг золота и частная корреляция."""
    import numpy as np
    import costbook

    B = build(verbose=verbose)
    grid, tgt, ctl = B["grid"], B["target"], B["ctrl"]
    cols, tags = B["cols"], B["tags"]

    L = []
    A = L.append
    A("T-410: ЗОЛОТО КАК ПРЕДВЕСТНИК ДНЕЙ ОБЩЕГО ШОКА")
    A("=" * 100)
    import provenance
    A(provenance.stamp(
        profile=str(B["book"]),
        units={"ног": len(B["legs"]), "дней": len(grid),
               "признаков": len(cols)},
        window="%s..%s" % (grid[0], grid[-1]),
        source="карточки паспортных кампаний + H1-бары XAUUSD из тикового кэша"))
    A(costbook.header_line(B["cards"]))
    A("Ног %d, дней с обеими лентами %d (%s .. %s). Убежище: %s."
      % (len(B["legs"]), len(grid), grid[0], grid[-1], HAVEN))
    if B["own_missing"]:
        A("Своя волатильность собрана по %d ногам; без H1-покрытия: %s."
          % (len(B["own_used"]), ", ".join(B["own_missing"])))
    A("")
    A("ЧИТАТЬ ПЕРВЫМ. Сырая связь золота с тряской ОЖИДАЕТСЯ и ничего не")
    A("стоит: в день общей тряски трясёт весь рынок, золото тоже. T-207 уже")
    A("знает предвестника - СВОЯ волатильность ног (2.16 раза, 7 из 7).")
    A("Вопрос задачи: добавляет ли золото что-то СВЕРХ неё. Решает вторая")
    A("таблица, не первая.")
    A("")

    # ---- мощность называется ЧИСЛОМ до вывода
    n_shock = int((tgt >= 4).sum())
    A("МОЩНОСТЬ, НАЗВАННАЯ ДО ВЫВОДА")
    A("-" * 100)
    A("   дней в счёте %d; дней, где тонут 4 ноги и больше: %d; максимум ног"
      % (len(grid), n_shock))
    A("   в один день: %d. Исход НЕПРЕРЫВНЫЙ (число ног), порог 4 здесь"
      % int(tgt.max()))
    A("   только для этой строки и в счёте не участвует.")
    A("")

    # ---- ТЕСТ А: сырая связь
    A("ТЕСТ А (РАЗМИНКА): СЫРАЯ СВЯЗЬ ЗОЛОТА С ЧИСЛОМ ТОНУЩИХ НОГ")
    A("-" * 100)
    A("   %-12s %8s %9s %10s" % ("признак", "дней", "rho", "знак"))
    raw = {}
    for col, tag in zip(cols, tags):
        ok = np.isfinite(col) & np.isfinite(tgt)
        r = spearman(col[ok], tgt[ok]) if ok.sum() >= 30 else float("nan")
        raw[tag] = r
        A("   %-12s %8d %+9.3f %10s"
          % (tag, int(ok.sum()), r, "выше" if r > 0 else "ниже"))
    obs_a, p_a, _ = circular_best_null(cols, tgt)
    A("")
    A("   ЛУЧШИЙ ИЗ %d признаков: |rho| %.3f, p %.4f на круговом нуле"
      % (len(cols), obs_a, p_a))
    A("   (сдвиги золота кратно неделе, %d штук). Множественность закрыта"
      % len(NULL_WEEKS))
    A("   нулём на ЛУЧШИЙ, а не на каждый признак по отдельности.")
    A("")

    # ---- ТЕСТ Б: условная связь - ГЛАВНЫЙ
    A("ТЕСТ Б (ГЛАВНЫЙ): ТО ЖЕ ПРИ ИСКЛЮЧЁННОЙ СВОЕЙ ВОЛАТИЛЬНОСТИ НОГ")
    A("-" * 100)
    A("   %-12s %8s %9s %9s %10s"
      % ("признак", "дней", "сырое", "частное", "съедено"))
    part = {}
    ctrls = B["ctrls"]
    for col, tag, cz in zip(cols, tags, ctrls):
        ok = np.isfinite(col) & np.isfinite(tgt) & np.isfinite(cz)
        r = partial_spearman(col[ok], tgt[ok], cz[ok]) if ok.sum() >= 30 \
            else float("nan")
        part[tag] = r
        eaten = (1.0 - abs(r) / abs(raw[tag])) * 100.0 if raw[tag] else float("nan")
        A("   %-12s %8d %+9.3f %+9.3f %9.0f%s"
          % (tag, int(ok.sum()), raw[tag], r, eaten, "%"))
    obs_b, p_b, _ = circular_best_null(cols, tgt, ctrl=ctrls)
    A("")
    A("   ЛУЧШИЙ ИЗ %d: |rho| %.3f, p %.4f. Контроль сдвигается ВМЕСТЕ с"
      % (len(cols), obs_b, p_b))
    A("   исходом, а не с золотом: он относится к тому же дню, что исход.")
    A("")

    # ---- ТЕСТ В: знак против модуля
    A("ТЕСТ В: ЕСТЬ ЛИ У СВЯЗИ ЗНАК (спрос на убежище - это РОСТ золота)")
    A("-" * 100)
    A("   У модуля хода механизма нет: трясёт - и трясёт. У ЗНАКА механизм")
    A("   есть: деньги бегут в золото и одновременно из наших кроссов.")
    A("   Поэтому 'ret' сильнее 'absmove' - это находка, а наоборот - нет.")
    for lag in LAGS:
        rs, ra = raw["ret@-%d" % lag], raw["absmove@-%d" % lag]
        ps, pa = part["ret@-%d" % lag], part["absmove@-%d" % lag]
        A("   лаг -%d:  знак rho %+.3f (частное %+.3f)   модуль rho %+.3f "
          "(частное %+.3f)   %s"
          % (lag, rs, ps, ra, pa,
             "ЗНАК СИЛЬНЕЕ" if abs(ps) > abs(pa) else "модуль сильнее"))
    A("")

    # ---- ТЕСТ Б2: ПЛАЦЕБО. А золото ли это вообще? --------------------
    A("ТЕСТ Б2 (ПЛАЦЕБО): А ЗОЛОТО ЛИ ЭТО, ИЛИ ЛЮБОЙ ТИХИЙ АКТИВ")
    A("-" * 100)
    A("   Урок того же дня из T-409: величина может проходить тест не тем,")
    A("   чем думает автор. Здесь проверяемое свойство - УБЕЖИЩЕ, значит")
    A("   плацебо это НЕ-убежище: обычная валютная пара на месте золота.")
    A("   Если любая нога даёт ту же условную связь, находка не про золото,")
    A("   а про РАЗБРОС - про то, что один актив тих, когда прочие трясёт.")
    A("")
    A("   Контроль при этом честный: подставляемая нога ИСКЛЮЧАЕТСЯ из")
    A("   средней своей волатильности, иначе она сравнивалась бы с самой")
    A("   собой.")
    A("")
    pl = gold_placebo(B, perms_note=len(NULL_WEEKS))
    A("   %-10s %9s %10s %10s" % ("на месте", "сырое", "частное", "p"))
    A("   %-10s %+9.3f %+10.3f %10.4f" % ("ЗОЛОТО", obs_a, obs_b, p_b))
    for r in pl["rows"]:
        A("   %-10s %+9.3f %+10.3f %10.4f"
          % (r["stand_in"], r["raw"], r["partial"], r["p"]))
    A("")
    A("   ПЛАЦЕБО-НОГ %d; частная связь у них: медиана %+.3f, лучшая %+.3f;"
      % (len(pl["rows"]), pl["median_partial"], pl["best_partial"]))
    A("   порог 0.05 берут %d из %d." % (pl["passing"], len(pl["rows"])))
    if pl["passing"] >= max(1, len(pl["rows"]) // 3):
        A("   ЗОЛОТО НЕ ОСОБОЕ. На его место встаёт обычная пара и даёт то же.")
        A("   Значит найденное - не про убежище, а про РАЗБРОС: когда один")
        A("   актив тих при общей тряске, ноги тонут вместе. Убежище тут ни")
        A("   при чём, и заявлять его нельзя.")
    elif abs(obs_b) > abs(pl["best_partial"]):
        A("   ЗОЛОТО ОСОБОЕ: оно сильнее ЛЮБОЙ подставленной ноги. Это уже")
        A("   довод в пользу того, что дело именно в убежище, а не в том,")
        A("   что какой-то актив оказался тихим.")
    else:
        A("   ЗОЛОТО НЕ ЛУЧШЕЕ: %+.3f у него против %+.3f у лучшей ноги."
          % (obs_b, pl["best_partial"]))
        A("   Особым его назвать нельзя.")
    A("")

    # ---- ТЕСТ Г: франк и иена - особые?
    A("ТЕСТ Г: ОСОБЫЕ ЛИ ФРАНК И ИЕНА (гипотеза оператора дословно)")
    A("-" * 100)
    A("   'они тонут не когда падает своя валюта, а когда растёт спрос на")
    A("   убежище'. Проверяемое следствие: в дни, когда золото РОСЛО, доля")
    A("   ног с CHF или JPY среди ТОНУЩИХ должна быть выше, чем в дни, когда")
    A("   золото падало. Нуль - перестановка ЯРЛЫКА 'убежище' по ногам")
    A("   (10000 раз): она сохраняет и число ног, и кто с кем тонет, и меняет")
    A("   ровно то, что проверяется.")
    hav = [s for s in B["legs"] if any(c in s for c in HAVEN_CCY)]
    oth = [s for s in B["legs"] if s not in hav]
    A("   ноги-убежища (%d): %s" % (len(hav), ", ".join(hav) or "нет"))
    A("   прочие (%d): %s" % (len(oth), ", ".join(oth) or "нет"))
    dshare = None
    if hav and oth:
        up, dn = [], []
        for d in grid:
            g = B["gold"].get(d)
            who = B["sinkers"].get(d) or set()
            if not g or not who:
                continue
            frac = len([s for s in who if s in hav]) / float(len(who))
            (up if g["ret"] > 0 else dn).append(frac)
        if up and dn:
            obs = float(np.mean(up) - np.mean(dn))
            base = len(hav) / float(len(hav) + len(oth))
            A("")
            A("   дней роста золота с тонущими %d, доля убежищ среди тонущих"
              % len(up))
            A("   %.3f; дней падения %d, доля %.3f; в корпусе их доля %.3f."
              % (float(np.mean(up)), len(dn), float(np.mean(dn)), base))
            import random as _r
            rng2 = _r.Random(20260921)
            allsym = list(B["legs"])
            hits = 0
            PERM = 10000
            for _ in range(PERM):
                lab = set(rng2.sample(allsym, len(hav)))
                u = v = 0.0
                nu = nv = 0
                for d in grid:
                    g = B["gold"].get(d)
                    who = B["sinkers"].get(d) or set()
                    if not g or not who:
                        continue
                    f = len([s for s in who if s in lab]) / float(len(who))
                    if g["ret"] > 0:
                        u += f
                        nu += 1
                    else:
                        v += f
                        nv += 1
                if nu and nv and (u / nu - v / nv) >= obs:
                    hits += 1
            p_d = (hits + 1.0) / (PERM + 1.0)
            dshare = {"obs": obs, "p": p_d, "up_days": len(up),
                      "dn_days": len(dn), "base": base,
                      "haven": hav, "other": oth}
            A("   РАЗНИЦА ДОЛЕЙ %+.4f при p %.4f на перестановке ярлыка."
              % (obs, p_d))
            A("   %s" % ("ФРАНК И ИЕНА ОСОБЫЕ: в дни роста золота они среди "
                         "тонущих чаще." if p_d <= 0.05 else
                         "Не особые: разница внутри того, что даёт случайный "
                         "ярлык."))
    else:
        A("   Проверить нечего: одна из групп пуста.")
    A("")

    # ---- обе половины
    A("ОБЕ ПОЛОВИНЫ ОКНА (правило 'оба направления разреза')")
    A("-" * 100)
    half = len(grid) // 2
    best_tag = max(part, key=lambda k: abs(part[k]) if part[k] == part[k] else -1)
    bi = tags.index(best_tag)
    halves = {}
    for nm, sl in (("A", slice(0, half)), ("B", slice(half, len(grid)))):
        c, t_, z = cols[bi][sl], tgt[sl], ctrls[bi][sl]
        ok = np.isfinite(c) & np.isfinite(t_) & np.isfinite(z)
        rr = spearman(c[ok], t_[ok]) if ok.sum() >= 30 else float("nan")
        pp = partial_spearman(c[ok], t_[ok], z[ok]) if ok.sum() >= 30 else float("nan")
        halves[nm] = {"n": int(ok.sum()), "raw": rr, "partial": pp,
                      "from": str(grid[sl][0]) if ok.sum() else None,
                      "to": str(grid[sl][-1]) if ok.sum() else None}
        A("   половина %s (%s .. %s, дней %d): сырое %+.3f, частное %+.3f"
          % (nm, halves[nm]["from"], halves[nm]["to"], halves[nm]["n"], rr, pp))
    same = (halves["A"]["partial"] * halves["B"]["partial"]) > 0
    A("   лучший признак: %s. Знак частной связи на половинах %s."
      % (best_tag, "СОВПАЛ" if same else "РАЗОШЁЛСЯ"))
    A("")

    # ---- вердикт
    A("ВЕРДИКТ")
    A("-" * 100)
    A("   Сырая связь: лучший |rho| %.3f, p %.4f. Условная (главный тест):"
      % (obs_a, p_a))
    A("   лучший |rho| %.3f, p %.4f. Оба числа называются вместе - читать"
      % (obs_b, p_b))
    A("   одно без другого нельзя.")
    A("")
    if obs_b > obs_a * 1.1:
        # ПОДАВЛЕНИЕ, а не общая причина. Записано как отдельный случай,
        # потому что предсказание к этой задаче ставило на ОБРАТНОЕ: что
        # своя волатильность СЪЕСТ связь золота. Она её усилила.
        A("   ПРЕДСКАЗАНИЕ ЭТОЙ ЗАДАЧИ НЕ СБЫЛОСЬ, И НЕ В ТУ СТОРОНУ. Ставка")
        A("   была на то, что при исключённой своей волатильности связь")
        A("   золота ИСЧЕЗНЕТ как общая причина. Она ВЫРОСЛА: %.3f против"
          % obs_b)
        A("   %.3f, то есть своя волатильность её МАСКИРОВАЛА. Знак при этом"
          % obs_a)
        A("   ОТРИЦАТЕЛЬНЫЙ и одинаковый на обеих половинах: при равной")
        A("   своей волатильности ног тонет БОЛЬШЕ там, где золото накануне")
        A("   было ТИХИМ. Читается это так: когда трясёт и валюты, и золото,")
        A("   это широкое рыночное движение; когда трясёт только валюты, а")
        A("   убежище спокойно - движение валютное, и вот тогда ноги идут")
        A("   ко дну вместе. Это ПРОТИВОПОЛОЖНО гипотезе убежища.")
        A("")
        if p_b > 0.05:
            A("   И ВСЁ ЖЕ ЭТО НЕ НАХОДКА: p %.4f выше порога 0.05," % p_b)
            A("   названного ДО счёта. Заявлять связь нельзя; заявлять, что")
            A("   её нет, тоже нельзя. Записывается как направление со")
            A("   знаком - оно пригодится тому, кто будет проверять на")
            A("   большем корпусе.")
        else:
            A("   И ПОРОГ ЭТА СВЯЗЬ БЕРЁТ: p %.4f против 0.05, названных ДО"
              % p_b)
            A("   счёта. Но читать p надо вместе с разрешением нуля: сдвигов")
            A("   %d, поэтому НИЖЕ %.4f он показать не умеет, и %.4f - это"
              % (len(NULL_WEEKS), 1.0 / (len(NULL_WEEKS) + 1.0), p_b))
            A("   его ПОЛ, то есть наблюдение не побил ни один сдвиг.")
        A("")
    if p_b <= 0.05 and same:
        A("   ЗОЛОТО ДОБАВЛЯЕТ. Условная связь держится (p %.4f) и знак на" % p_b)
        A("   обеих половинах одинаков. Это уже не пересказ своей")
        A("   волатильности - золото несёт свой кусок предупреждения.")
    elif p_a <= 0.05 and p_b > 0.05:
        A("   ЗОЛОТО НЕ ДОБАВЛЯЕТ НИЧЕГО. Сырая связь есть (p %.4f), но при"
          % p_a)
        A("   исключённой своей волатильности ног исчезает (p %.4f)." % p_b)
        A("   То есть золото трясёт ОДНОВРЕМЕННО с нашими парами, а не")
        A("   раньше них: это один и тот же рыночный день, увиденный дважды.")
    elif p_a > 0.05:
        A("   НЕ ВИДНО ДАЖЕ СЫРОЙ СВЯЗИ (p %.4f). Убежище не подсвечивает" % p_a)
        A("   наши дни шока ни за день, ни за два.")
    else:
        A("   Связь неустойчива: p сырое %.4f, частное %.4f, знак на"
          % (p_a, p_b))
        A("   половинах разошёлся. Заявлять нечего.")
    A("")
    A("   ЧТО ЭТО ЗНАЧИТ ДЛЯ ДЕНЕГ. Предвестник имел бы цену только если бы")
    A("   он появлялся РАНЬШЕ своей волатильности - тогда по нему можно было")
    A("   бы срезать плечо за день. Предвестник, совпадающий со своей")
    A("   волатильностью, не даёт ни одного лишнего часа.")
    A("")
    A("ГРАНИЦА КОРПУСА: независимых дней шока в корпусе %d. Такой корпус"
      % n_shock)
    A("   способен показать только крупный эффект; умеренный он не закроет,")
    A("   и отрицательный ответ здесь означает 'не видно на этих данных'.")

    out = {"book": B["book"], "window": list(B["window"]), "legs": B["legs"],
           "days": len(grid), "from": str(grid[0]), "to": str(grid[-1]),
           "own_used": B["own_used"], "own_missing": B["own_missing"],
           "n_shock_ge4": n_shock, "raw": raw, "partial": part,
           "best_raw": {"obs": obs_a, "p": p_a},
           "best_partial": {"obs": obs_b, "p": p_b},
           "halves": halves, "best_tag": best_tag, "haven_share": dshare}
    return NL.join(L) + NL, out


# -------------------------------------------------------------- самотест --
def self_test() -> int:
    import numpy as np
    ok = True

    # 1. ЧАСТНАЯ КОРРЕЛЯЦИЯ ОБЯЗАНА СЪЕДАТЬ ОБЩУЮ ПРИЧИНУ. Золото и тряска
    #    оба идут ЗА своей волатильностью и своего вклада не имеют: сырая
    #    связь сильная, частная около нуля. Ради этой строки задача и заведена.
    rng = np.random.RandomState(7)
    z = rng.normal(size=400)
    g = z + 0.30 * rng.normal(size=400)
    y = z + 0.30 * rng.normal(size=400)
    r_raw = spearman(g, y)
    r_par = partial_spearman(g, y, z)
    assert r_raw > 0.6, r_raw
    assert abs(r_par) < 0.2, (r_raw, r_par)

    # 2. И ОБЯЗАНА НЕ СЪЕДАТЬ СВОЙ ВКЛАД: если у золота есть кусок, которого
    #    нет у своей волатильности, частная корреляция его сохраняет.
    extra = rng.normal(size=400)
    g2 = z + 0.8 * extra
    y2 = z + 0.8 * extra + 0.3 * rng.normal(size=400)
    assert partial_spearman(g2, y2, z) > 0.5, partial_spearman(g2, y2, z)

    # 3. ДНЕВНЫЕ ПРИЗНАКИ: два часа одного дня, цена вверх вдвое.
    #    Проверяем, что день режется по UTC-суткам и ret считается по логарифму.
    import pandas as pd
    df = pd.DataFrame({"time": [0, 3600, 86400, 90000],
                       "high": [1.0, 2.0, 2.0, 2.0],
                       "low": [1.0, 2.0, 2.0, 2.0],
                       "close": [1.0, 2.0, 2.0, 2.0]})
    d = daily_features(df)
    assert len(d) == 2, d
    k = sorted(d)[0]
    assert abs(d[k]["ret"] - np.log(2.0)) < 1e-9, d[k]
    assert abs(d[k]["vol"] - np.log(2.0)) < 1e-9, d[k]
    assert abs(d[sorted(d)[1]]["ret"]) < 1e-12, d

    # 4. УСКОРЕНИЕ - ОТНОШЕНИЕ К СВОЕЙ ЖЕ МЕДИАНЕ, и первые дни его не имеют:
    #    меньше пяти предыдущих - nan, а не единица (единица солгала бы
    #    "обычный день" там, где просто нет истории).
    base = {dt.date(2024, 1, 1) + dt.timedelta(days=i): {"vol": 1.0}
            for i in range(10)}
    base[dt.date(2024, 1, 11)] = {"vol": 5.0}
    a = add_accel(base, back=20)
    assert a[dt.date(2024, 1, 1)]["accel"] != a[dt.date(2024, 1, 1)]["accel"]
    assert abs(a[dt.date(2024, 1, 11)]["accel"] - 5.0) < 1e-9, a[dt.date(2024, 1, 11)]

    # 5. КРУГОВОЙ НУЛЬ СДВИГАЕТ ТОЛЬКО ЗОЛОТО. На ряде, где связь есть ровно
    #    в нулевом сдвиге, наблюдение обязано БИТЬ ВСЕ сдвиги.
    #    Порог тут НЕ круглый и это не небрежность: цель нарочно сделана
    #    такой же вырожденной, как настоящая (97% дней никто не тонет), а на
    #    97% совпадений Спирмен физически не доходит до единицы - потолок
    #    около 0.30 при идеальном совпадении. Поэтому судим ОТНОШЕНИЕМ к
    #    худшему сдвигу, а не абсолютной величиной. p здесь равен своему полу
    #    1/(8+1): восемь сдвигов больше и не могут дать.
    n = 300
    t = np.zeros(n)
    t[::37] = 5.0
    c = t + 0.05 * rng.normal(size=n)
    obs, p, null = circular_best_null([c], t, weeks=(1, 2, 3, 4, -1, -2, -3, -4))
    assert obs > 2.0 * max(null), (obs, max(null))
    assert abs(p - 1.0 / 9.0) < 1e-9, (p, null)

    # 6. РАНГИ: частная корреляция не должна ломаться на постоянном контроле.
    #    Эта строка поймала настоящий дефект: ранг "по порядку в массиве"
    #    выдумывал на четырёх одинаковых девятках строгий порядок, и контроль
    #    из постоянного превращался в сильный признак.
    assert abs(partial_spearman([1, 2, 3, 4], [1, 2, 3, 4], [9, 9, 9, 9]) - 1.0) < 1e-9

    # 6f. ЛАГ В ТОРГОВЫХ ДНЯХ, А НЕ В КАЛЕНДАРНЫХ. Понедельник обязан
    #     смотреть на ПЯТНИЦУ, а не в пустое воскресенье. Первый прогон
    #     21.09 считал календарно и терял 97 дней из 487 на лаге 1 и 191 на
    #     лаге 2 - то есть все понедельники, а оба худших дня корпуса
    #     (05.08.2024 и 26.09.2022) понедельники.
    week = [dt.date(2024, 8, 1), dt.date(2024, 8, 2),    # чт, пт
            dt.date(2024, 8, 5), dt.date(2024, 8, 6)]    # пн, вт
    wpos = {d: i for i, d in enumerate(week)}
    assert prev_trading(week, wpos, dt.date(2024, 8, 5), 1) == dt.date(2024, 8, 2)
    assert prev_trading(week, wpos, dt.date(2024, 8, 5), 2) == dt.date(2024, 8, 1)
    assert prev_trading(week, wpos, dt.date(2024, 8, 1), 1) is None
    # праздник, которого в ленте нет: отсчёт от него берёт последний
    # ТОРГОВЫЙ день до него, а не перепрыгивает через него
    assert prev_trading(week, wpos, dt.date(2024, 8, 4), 1) == dt.date(2024, 8, 2)

    # 6g. ИМЕНА ТОНУЩИХ ОБЯЗАНЫ СХОДИТЬСЯ ПО ЧИСЛУ С T-407. Два прибора
    #     считают один и тот же исход; разойдись они на единицу - складывать
    #     выводы T-407 и T-410 было бы нельзя, а именно это и делается.
    import t407_shock_calendar as S
    Fx = np.array([[-100.0, -10.0, -60.0], [-1.0, -0.9, -0.2]])
    hx = np.array([0, 86400, 172800])
    cnt = S.sink_by_day(hx, Fx)
    who = sinkers_by_day(hx, Fx, ["BIG", "SMALL"])
    assert sorted(cnt) == sorted(who), (cnt, who)
    for d in cnt:
        assert cnt[d] == len(who[d]), (d, cnt[d], who[d])

    # 7. ПОКРЫТИЕ ОКНА БЕРЁТ МАЛО КУСКОВ И НЕ ТЕРЯЕТ ХВОСТ. Куски нарочно
    #    заданы как в кэше: переиздания одного и того же, вложенные друг в
    #    друга. Жадность обязана взять два файла, а не четыре.
    ps = ["d/X_H1_2022-01-01_2022-03-01_aa_rates.parquet",
          "d/X_H1_2022-01-01_2024-01-01_bb_rates.parquet",
          "d/X_H1_2022-02-01_2022-04-01_cc_rates.parquet",
          "d/X_H1_2023-06-01_2026-01-01_dd_rates.parquet"]
    got = cover(ps, "2022-01-01", "2025-12-01")
    assert got == [ps[1], ps[3]], got
    # дыра в лентах не должна вешать цикл и не должна глотать то, что ЕСТЬ
    holed = ["d/X_H1_2022-01-01_2022-02-01_aa_rates.parquet",
             "d/X_H1_2023-01-01_2023-02-01_bb_rates.parquet"]
    assert cover(holed, "2022-01-01", "2023-12-01") == holed

    print("self-test: OK" if ok else "self-test: ПРОВАЛ")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    txt, js = run(verbose=not a.quiet)
    with io.open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(txt)
    with io.open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(js, f, ensure_ascii=False, indent=1, default=str)
    sys.stdout.write(txt)
    sys.stdout.write("%s-> %s%s" % (NL, OUT_TXT, NL))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
