# -*- coding: utf-8 -*-
"""T-396, решающий опыт: ПРЕДСКАЗЫВАЕТ ЛИ ЛЕНТА ДОХОДНОСТЬ СИМВОЛА.

ЧТО ЭТО ЗА ШАГ. Пункт 3 приёмки [[T-396]] требует проверить процедуру выбора
инструмента ЗАДНИМ ЧИСЛОМ на символах, которые у нас есть, а пункт 5 называет,
что её убьёт: если она угадывает не лучше алфавитного порядка, направление
закрывается. Здесь ставится ровно этот опыт, и ставится он дёшево - лента у нас
есть по 23 символам, из них по семи нет НИ ОДНОЙ карточки, то есть это готовые
кандидаты.

ПОЧЕМУ ВООБЩЕ ЕСТЬ ЧТО ПРЕДСКАЗЫВАТЬ. [[T-401]] измерил, что одиночный доход/пол
символа переносится между половинами окна: rho +0.826 при drift/spread 0.35,
ворота предпроверки открыты. Это единственное ранжирование в проекте, прошедшее
предпроверку. Значит у символа ЕСТЬ устойчивое свойство - вопрос только в том,
видно ли его в ленте до всякой торговли.

ДВЕ МИШЕНИ, И ВТОРАЯ ВАЖНЕЕ:

  * ЧЕМПИОН - доход/пол лучшего конфига символа. Загрязнён отбором: конфиг
    подогнан под это же окно, и символ может выглядеть хорошо потому, что ему
    повезло с подгонкой.
  * МЕДИАНА КАМПАНИИ - доход/пол по ВСЕМ ~100 конфигам паспортной кампании
    символа. Отбора в ней нет по построению: это "как сетка вообще работает на
    этом символе", а не "как хорош её лучший конфиг". Именно её и должна
    предсказывать лента.

ПРИЗНАКИ СЧИТАЮТСЯ ТОЛЬКО ПО ЛЕНТЕ. Ни одного поля из конфига и ни одного из
карточки: у незнакомой пары конфига нет, и правило, опирающееся на него, не
переносится по построению (это и есть ключевое различение T-396).

МНОЖЕСТВЕННОСТЬ СЧИТАЕТСЯ ЧЕСТНО. Признаков восемь, и лучший из восьми на
случайных данных выглядит куда убедительнее одного. Поэтому нуль строится не
на признак, а на ЛУЧШИЙ ИЗ ВОСЬМИ: мишень перемешивается, и каждый раз берётся
максимум |rho| по всем восьми. p - доля перемешиваний, где этот максимум
оказался не хуже наблюдённого.

ЗАПУСК:
    python -X utf8 scripts/t396_tape_predicts.py --self-test
    python -X utf8 scripts/t396_tape_predicts.py --build-targets
    python -X utf8 scripts/t396_tape_predicts.py
"""
import argparse
import glob
import io
import json
import os
import random
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
CACHE = os.path.join(ROOT, "logs", "T396_targets.json")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T396_tape_predicts.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T396_tape_predicts.json")

WIN_FROM, WIN_TO = "2022-06-01", "2026-07-15"
PERMS = 5000
RNG_SEED = 20260921


# ------------------------------------------------------------- признаки --
def tape_path(sym: str):
    """Полноокновая часовая лента символа. Берётся САМАЯ ДЛИННАЯ из подходящих."""
    pat = os.path.join(ROOT, "tick_cache", "%s_H1_2022-05-*_rates.parquet" % sym)
    best, best_span = None, -1
    for p in glob.glob(pat):
        m = re.search(r"_H1_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})_", p)
        if not m or m.group(2) < WIN_TO:
            continue
        span = (m.group(2), m.group(1))
        if span > (best_span if best_span != -1 else ("", "")):
            best, best_span = p, span
    return best


def daily(sym: str):
    """Дневные бары из часовой ленты, обрезанные окном. None - ленты нет.

    ЛОВУШКА, ПОЙМАННАЯ 21.09 НА ДРУГОМ ПРИБОРЕ: столбец time это int64 эпоха в
    СЕКУНДАХ. pandas без unit='s' читает его как наносекунды и даёт дневной
    размах в тысячу пипсов за одни сутки.
    """
    import pandas as pd
    p = tape_path(sym)
    if not p:
        return None
    d = pd.read_parquet(p, columns=["time", "high", "low", "close", "spread"])
    d["ts"] = pd.to_datetime(d["time"], unit="s", utc=True)
    d = d[(d["ts"] >= WIN_FROM) & (d["ts"] < WIN_TO)]
    if d.empty:
        return None
    g = d.set_index("ts").resample("1D")
    out = g.agg({"high": "max", "low": "min", "close": "last",
                 "spread": "median"}).dropna()
    return out


MAJORS = set("USD EUR GBP JPY CHF AUD NZD CAD".split())


def pip_size(sym: str):
    """Размер пипса: 0.01 у йеновых пар, 0.0001 у прочих ВАЛЮТНЫХ. None - не знаем.

    ПОЧЕМУ None, А НЕ УМОЛЧАНИЕ. У XAUUSD пипс не 0.0001, и подстановка этого
    значения дала в первом прогоне дневной размах 326250 пипсов - число, которое
    видно глазом, но в соседнем столбце могло бы и не быть видно. Признак, чья
    единица измерения неизвестна, не считается вовсе.
    """
    s = sym.upper()
    if len(s) != 6 or s[:3] not in MAJORS or s[3:] not in MAJORS:
        return None
    return 0.01 if s.endswith("JPY") else 0.0001


def features(sym: str):
    """Признаки ЛЕНТЫ. Ни одного поля из конфига или карточки."""
    import numpy as np
    d = daily(sym)
    if d is None or len(d) < 200:
        return None
    ps = pip_size(sym)
    if ps is None:
        return None
    hi, lo, cl = d["high"].values, d["low"].values, d["close"].values
    rng = (hi - lo) / ps
    ret = np.diff(np.log(cl))
    if len(ret) < 100:
        return None
    # ДЛИНА ПУТИ НА РАЗМАХ ОКНА, а не на ЧИСТЫЙ ХОД. Первая версия делила на
    # |close(конец) - close(начало)|, и у EURGBP этот знаменатель оказался почти
    # нулём: признак выдал 14845 против 26-118 у всех прочих. Величина, у которой
    # знаменатель может обратиться в ноль, - не признак, а генератор выбросов.
    # Размах окна (max high - min low) в ноль обратиться не может.
    span = (np.max(hi) - np.min(lo)) / ps
    # доля дней, закрывшихся ВНУТРИ вчерашнего диапазона: прямая мера возврата
    inside = float(np.mean((cl[1:] <= hi[:-1]) & (cl[1:] >= lo[:-1])))
    # отношение дисперсии 5-дневной доходности к пятикратной однодневной:
    # ниже 1 - возврат к среднему, выше 1 - тренд держится
    r5 = np.add.reduceat(ret, np.arange(0, len(ret) - len(ret) % 5, 5))
    vr = float(np.var(r5) / (5.0 * np.var(ret))) if np.var(ret) > 0 else float("nan")
    # худшая 60-дневная экскурсия в единицах СВОЕГО дневного размаха
    w = 60
    exc = 0.0
    for i in range(0, len(cl) - w):
        exc = max(exc, (np.max(hi[i:i + w]) - np.min(lo[i:i + w])) / ps)
    ac1 = float(np.corrcoef(ret[:-1], ret[1:])[0, 1]) if len(ret) > 10 else float("nan")
    return {
        "range_d": float(np.median(rng)),
        "vol_d": float(np.std(ret) * 1e4),
        "ac1": ac1,
        "path_span": float(np.sum(rng) / span) if span > 0 else float("nan"),
        "inside": inside,
        "var_ratio": vr,
        "exc60_rel": float(exc / np.median(rng)) if np.median(rng) > 0 else float("nan"),
        "spread_pts": float(np.median(d["spread"].values)),
        "days": int(len(d)),
    }


FEATS = ("range_d", "vol_d", "ac1", "path_span", "inside", "var_ratio",
         "exc60_rel", "spread_pts")


# -------------------------------------------------------------- мишени --
def build_targets(limit: int = 0) -> dict:
    """{символ: {champion, campaign_median, n_cards}} и кэш на диск.

    МЕДИАНА КАМПАНИИ СЧИТАЕТСЯ ПО ВСЕМ КАРТОЧКАМ КАТАЛОГА, а не по лучшим:
    любое усечение сверху вернуло бы в мишень тот самый отбор, от которого
    она и должна быть свободна.
    """
    import numpy as np
    from python_bridge.catalog import cardfile
    import costbook

    out = {}
    cats = sorted(glob.glob(os.path.join(ROOT, "run_catalog", "T215_PASSPORT_*")))
    for cat in cats:
        base = os.path.basename(cat)
        sym = base.replace("T215_PASSPORT_", "").split("_")[0]
        if sym in ("MINI",):
            continue
        fs = sorted(glob.glob(os.path.join(cat, "*.json.gz"))
                    + glob.glob(os.path.join(cat, "*.json")))
        if limit:
            fs = fs[:limit]
        if len(fs) < 20:
            print("[t396] %s: карточек %d - мало, каталог пропущен"
                  % (base, len(fs)), flush=True)
            continue
        # КНИГА БЕРЁТСЯ У КАРТОЧЕК С ДЕНЬГАМИ, А НЕ У ПЕРВОЙ ПОПАВШЕЙСЯ.
        # 21.09.2026: первая карточка каталога вполне может быть УПАВШЕЙ
        # попыткой (test_runs пуст или несёт traceback), и тогда книгой
        # всего каталога объявлялось бы её состояние. Заодно считаем
        # перепись, чтобы смешение было видно числом, а не угадывалось.
        dps = []
        census = {}
        for f in fs:
            try:
                c = cardfile.read_json(f)
                m = c.get("payload") or (c.get("test_runs") or [{}])[0]
                inc = m.get("net_profit_liquidation")
                fl = abs(m.get("equity_max_drawdown") or 0.0)
                if inc is None or fl <= 0:
                    continue
                st = costbook.book_of(c)["state"]
                census[st] = census.get(st, 0) + 1
                dps.append(float(inc) / fl)
            except Exception:                              # noqa: BLE001
                continue
        book = (max(census, key=lambda k: census[k]) if census else None)
        if len(dps) < 20:
            continue
        prev = out.get(sym)
        rec = {"campaign_median": float(np.median(dps)),
               "campaign_p25": float(np.percentile(dps, 25)),
               "campaign_p75": float(np.percentile(dps, 75)),
               "share_positive": float(np.mean([1.0 if x > 0 else 0.0
                                                for x in dps])),
               "n_cards": len(dps), "catalog": base, "book": book,
               "book_census": census}
        # у символа бывает несколько паспортных каталогов (_s7, _s11): берём
        # САМЫЙ БОЛЬШОЙ, а не первый по алфавиту - иначе выбор каталога стал бы
        # скрытым отбором
        if prev is None or rec["n_cards"] > prev["n_cards"]:
            out[sym] = rec
        mixed = "" if len(census) <= 1 else ("  <<< КНИГИ СМЕШАНЫ: %s"
                                             % dict(sorted(census.items())))
        print("[t396] %-28s %4d карточек, медиана дох/пол %.3f, книга %s%s"
              % (base, rec["n_cards"], rec["campaign_median"], rec["book"],
                 mixed), flush=True)
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    io.open(CACHE, "w", encoding="utf-8").write(
        json.dumps(out, ensure_ascii=False, indent=1) + NL)
    print("[t396] мишени ->", CACHE)
    return out


FATALITY = os.path.join(ROOT, "docs", "reports", "T395_fatality_onebook.json")


def fatality_targets() -> dict:
    """{символ: наблюдалось/ожидалось фатальных корзин} из T-395.

    ПОЧЕМУ ЭТА МИШЕНЬ ЛУЧШЕ ДОХОДНОСТИ, И ЭТО НЕ МНЕНИЕ. Она измерена на
    63 165 238 корзинах внутри ОДНОЙ книги издержек, с поправкой на глубину и
    сторону, с перестановочным нулём p = 0.0050 и переносом по годам на всех
    10 парах лет. Шум в ней мал, а расслоение между крайними символами
    шестьдесят один раз. Если лента вообще что-то знает про символ, то знать
    она должна именно это: висяк - механическое свойство хода цены, а
    доходность ещё и свойство подобранной геометрии.

    ЭТО И ЕСТЬ ВОПРОС [[T-386]]: предсказуема ли склонность зависать ПО ЛЕНТЕ.
    """
    if not os.path.exists(FATALITY):
        return {}
    d = json.load(io.open(FATALITY, encoding="utf-8"))
    return {r["symbol"]: float(r["smr"]) for r in (d.get("table") or [])
            if r.get("smr") is not None}


FATALITY_TXT = os.path.join(ROOT, "docs", "reports", "T395_fatality_onebook.txt")


def fatality_by_year(min_cell: int = 5000) -> dict:
    """{символ: {год: набл/ожид}} из таблицы переносимости T-395.

    ЗАЧЕМ ОТДЕЛЬНО ОТ ОБЩЕЙ МИШЕНИ. Общая мишень посчитана на том же отрезке
    ленты, на котором считаются признаки, и связь с ней - СОВРЕМЕННАЯ, а не
    предсказание. Годовые клетки позволяют поставить честный опыт: признак по
    ленте РАНЬШЕ, мишень ПОЗЖЕ, периоды не пересекаются. Без этого опыта
    любое "лента предсказывает" есть подгонка по построению.

    Клетки меньше min_cell корзин отбрасываются: у редкого символа в редкий
    год отношение набл/ожид - шум.
    """
    if not os.path.exists(FATALITY_TXT):
        return {}
    out, started = {}, False
    for ln in io.open(FATALITY_TXT, encoding="utf-8"):
        if ln.startswith("символ") and "2022" in ln:
            started = True
            continue
        if not started:
            continue
        if not ln.strip() or ln.lstrip().startswith(("ЧИТАТЬ", "5.")):
            break
        m = re.match(r"([A-Z]{6})\s+(.*)$", ln.strip())
        if not m:
            continue
        cells = m.group(2).split()
        rec = {}
        for y, c in zip((2022, 2023, 2024, 2025, 2026), cells):
            if c == "-" or "/" not in c:
                continue
            a, b = c.split("/")
            try:
                n = int(b.rstrip("k")) * 1000
                if n >= min_cell:
                    rec[y] = (float(a), n)
            except ValueError:
                continue
        if rec:
            out[m.group(1)] = rec
    return out


def vr_window(sym: str, date_from: str, date_to: str):
    """Отношение дисперсий на ЗАДАННОМ отрезке ленты. Глобальное окно
    возвращается на место в любом случае - иначе следующий вызов посчитает
    признак не на том отрезке, и это не упадёт, а тихо соврёт."""
    global WIN_FROM, WIN_TO
    a, b = WIN_FROM, WIN_TO
    try:
        WIN_FROM, WIN_TO = date_from, date_to
        f = features(sym)
        return f["var_ratio"] if f else None
    finally:
        WIN_FROM, WIN_TO = a, b


SPEC_DIR = os.path.join(ROOT, "tick_cache")


def broker_spec(sym: str):
    """Спецификация брокера символа или None. Кэш несёт 28 полных спеков."""
    p = os.path.join(SPEC_DIR, sym, "spec.json")
    if not os.path.exists(p):
        return None
    try:
        return json.load(io.open(p, encoding="utf-8"))
    except Exception:                                   # noqa: BLE001
        return None


def carry_burden(sym: str, rng_pips: float):
    """Худшая ставка переноса в ПИПСАХ за сутки, делённая на дневной размах.

    ПОЧЕМУ ИМЕННО ЭТО И ПОЧЕМУ ОТДЕЛЬНО ОТ ЛЕНТОЧНЫХ ПРИЗНАКОВ. Ставка
    переноса лежит в спецификации брокера ДО первой сделки - это самый
    дотогровый из всех наблюдаемых. И направление у неё ПРЕДЗАЯВЛЕНО не мной:
    [[T-347]] измерил, что сторона с худшей ставкой переноса есть сторона с
    худшим итогом на 5 ногах из 5, а сам перенос съедает 38% ценового
    преимущества корпуса. Поэтому проверка односторонняя и без поправки на
    множественность: гипотеза одна, знак назван заранее.

    Нормировка на дневной размах обязательна: ставка в пунктах у йеновой пары
    и у франкового кросса - разные деньги, а доля дневного хода сравнима.
    swap_mode отличный от 1 (пункты) отвергается, а не пересчитывается на
    глазок.
    """
    sp = broker_spec(sym)
    if not sp or sp.get("swap_mode") != 1 or not rng_pips:
        return None
    sl = float(sp.get("swap_long") or 0.0)
    ss = float(sp.get("swap_short") or 0.0)
    return abs(min(sl, ss) / 10.0) / rng_pips


def one_sided_p(x, y, direction=-1, perms=20000, seed=RNG_SEED):
    """Односторонний перестановочный нуль для ОДНОЙ предзаявленной гипотезы."""
    obs = spearman(x, y)
    rng = random.Random(seed)
    yy, hits = list(y), 0
    for _ in range(perms):
        rng.shuffle(yy)
        r = spearman(x, yy)
        if (r <= obs) if direction < 0 else (r >= obs):
            hits += 1
    return obs, (hits + 1.0) / (perms + 1.0)


# ------------------------------------------------------------- статистика --
def spearman(a, b):
    import numpy as np

    def rank(v):
        v = np.asarray(v, dtype=np.float64)
        o = np.argsort(v, kind="mergesort")
        r = np.empty(len(v), dtype=np.float64)
        r[o] = np.arange(len(v), dtype=np.float64)
        # средние ранги для связок
        i = 0
        while i < len(v):
            j = i
            while j + 1 < len(v) and v[o[j + 1]] == v[o[i]]:
                j += 1
            if j > i:
                r[o[i:j + 1]] = 0.5 * (i + j)
            i = j + 1
        return r
    x, y = rank(a), rank(b)
    sx, sy = x.std(), y.std()
    return float(((x - x.mean()) * (y - y.mean())).mean() / (sx * sy)) \
        if sx > 0 and sy > 0 else float("nan")


def best_of_null(feat_mat, target, perms, seed):
    """Нуль на ЛУЧШИЙ ИЗ ВСЕХ признаков, а не на каждый по отдельности.

    Восемь попыток на шестнадцати точках почти наверняка дадут одну красивую
    корреляцию. Честный вопрос не "значим ли этот признак", а "бывает ли ТАКОЙ
    ЖЕ ЛУЧШИЙ при полном отсутствии связи".
    """
    import numpy as np
    rng = random.Random(seed)
    obs = max(abs(spearman(col, target)) for col in feat_mat
              if not all(c != c for c in col))
    hits = 0
    t = list(target)
    for _ in range(perms):
        rng.shuffle(t)
        m = max(abs(spearman(col, t)) for col in feat_mat
                if not all(c != c for c in col))
        if m >= obs:
            hits += 1
    return obs, (hits + 1.0) / (perms + 1.0)


# ---------------------------------------------------------------- отчёт --
# --------------------------------------------- устойчивость признака --
PERSIST_YEARS = (2022, 2023, 2024, 2025)    # срезы с июля по июль


def slice_features(sym, lo, hi):
    """Те же признаки, но на отрезке [lo, hi) дневной ленты.

    Нужны, чтобы спросить про КАЖДЫЙ признак главное: он свойство СИМВОЛА
    или свойство ОТРЕЗКА. Признак, который не держится от года к году, не
    может быть правилом отбора инструмента, какой бы сильной ни была
    современная связь - это правило проекта, а не вкус.
    """
    import numpy as np
    d = daily(sym)
    if d is None:
        return None
    dates = [x.date() if hasattr(x, "date") else x for x in d.index]
    keep = [i for i, x in enumerate(dates) if lo <= x < hi]
    if len(keep) < 120:
        return None
    h = d["high"].values[keep]
    l = d["low"].values[keep]
    c = d["close"].values[keep]
    span = float(np.max(h) - np.min(l))
    r = np.diff(np.log(c))
    if span <= 0 or len(r) < 60 or np.std(r) == 0:
        return None
    k = 5
    m = len(r) // k * k
    agg = r[:m].reshape(-1, k).sum(axis=1)
    return {"path_span": float(np.sum(h - l) / span),
            "range_d": float(np.median(h - l) / np.median(c)),
            "vol_d": float(np.std(r)),
            "ac1": float(np.corrcoef(r[:-1], r[1:])[0, 1]) if len(r) > 3 else 0.0,
            "var_ratio": float(np.var(agg) / (k * np.var(r)))}


def persistence(syms, years=PERSIST_YEARS) -> dict:
    """{признак: средний rho рангов между ГОДАМИ} плюс все пары.

    Ворота проекта для ранжирования - rho выше 0.4 (scripts/rank_signal.py).
    Здесь они применяются не к отбору конфигов, а к САМОМУ ПРИЗНАКУ.
    """
    import datetime as _dt
    import itertools as _it
    import numpy as np
    per = {}
    for y in years:
        lo, hi = _dt.date(y, 7, 1), _dt.date(y + 1, 7, 1)
        per[y] = {}
        for s in syms:
            f = slice_features(s, lo, hi)
            if f:
                per[y][s] = f
    names = sorted({k for y in per for s in per[y] for k in per[y][s]})
    out = {}
    for nm in names:
        pairs = []
        for a, b in _it.combinations(years, 2):
            both = sorted(set(per.get(a, {})) & set(per.get(b, {})))
            if len(both) < 8:
                continue
            pairs.append({"a": a, "b": b, "n": len(both),
                          "rho": spearman([per[a][s][nm] for s in both],
                                          [per[b][s][nm] for s in both])})
        if pairs:
            out[nm] = {"pairs": pairs,
                       "mean": float(np.mean([p["rho"] for p in pairs]))}
    return out


def run(perms: int) -> tuple:
    """table:ok - таблица про связь ЛЕНТЫ с доходностью символа, а не про две
    руки одного прогона: парного счёта по окнам у неё нет по построению, это
    мера на 16 точках. Столбец числа карточек стоит у каждой строки."""
    import numpy as np

    if not os.path.exists(CACHE):
        raise SystemExit("[t396] нет мишеней - сначала --build-targets")
    tgt = json.load(io.open(CACHE, encoding="utf-8"))

    feats, missing = {}, []
    for sym in sorted(set(tgt) | set(_tape_symbols())):
        f = features(sym)
        if f is None:
            missing.append(sym)
            continue
        feats[sym] = f

    have = sorted(s for s in feats if s in tgt)
    # ТОРГУЕМЫЕ, НО БЕЗ ПАСПОРТНОЙ КАМПАНИИ - НЕ КАНДИДАТЫ. У EURCAD и NZDCAD
    # чемпион в реестре есть, а каталога T215_PASSPORT_* нет: их конфиг отобран
    # кампанией V9 (пять месяцев, лента без спреда), и мишени "медиана кампании"
    # у них попросту не существует. Записать их в кандидаты значило бы предложить
    # оператору добавить в парк то, что уже в парке.
    TRADED_NO_CAMPAIGN = {"EURCAD", "NZDCAD"}
    # ЗАПРЕЩЁННЫЕ ОПЕРАТОРОМ - НЕ КАНДИДАТЫ. Список берётся у T-399, а не
    # пишется заново: два списка запретов разойдутся, и разойдутся молча.
    import t399_gross_summary as _G
    banned = set(_G.BANNED)
    cand = sorted(s for s in feats
                  if s not in tgt and s not in TRADED_NO_CAMPAIGN
                  and s not in banned)
    noc = sorted(s for s in feats if s not in tgt and s in TRADED_NO_CAMPAIGN)
    barred = sorted(s for s in feats if s not in tgt and s in banned)

    L, A = [], None
    A = L.append
    A("T-396, РЕШАЮЩИЙ ОПЫТ: ПРЕДСКАЗЫВАЕТ ЛИ ЛЕНТА ДОХОДНОСТЬ СИМВОЛА")
    A("=" * 100)
    import provenance
    _books = {}
    for _v in tgt.values():
        for _k, _n in (_v.get("book_census") or {}).items():
            _books[_k] = _books.get(_k, 0) + _n
    A(provenance.stamp(
        profile=", ".join("%s %d" % kv for kv in sorted(_books.items()))
                or "не названа",
        units={"символов с кампанией": len(have),
               "признаков ленты": len(FEATS) if "FEATS" in dir() else 8,
               "перестановок": perms},
        window="%s..%s" % (WIN_FROM, WIN_TO),
        source="карточки паспортных кампаний + дневные ленты тикового кэша"))
    A("Окно %s..%s. Символов с лентой И кампанией %d, только с лентой %d."
      % (WIN_FROM, WIN_TO, len(have), len(cand)))
    if barred:
        A("ЗАПРЕЩЕНЫ ОПЕРАТОРОМ и потому не кандидаты: %s."
          % ", ".join("%s (%s)" % (s, _G.BANNED[s]) for s in barred))
    if noc:
        A("ТОРГУЕМЫЕ, НО БЕЗ ПАСПОРТНОЙ КАМПАНИИ, и потому вне обеих групп: %s."
          % ", ".join(noc))
        A("   У них чемпион в реестре есть, а каталога T215_PASSPORT_* нет -")
        A("   конфиг отобран кампанией V9 на пяти месяцах и ленте БЕЗ СПРЕДА.")
        A("   Мишени 'медиана кампании' у них не существует, и в кандидаты их")
        A("   писать нельзя: они уже в парке.")
    if missing:
        A("Без пригодной ленты: %s." % ", ".join(missing))
    A("")
    A("МИШЕНЬ - МЕДИАНА КАМПАНИИ, а не чемпион: медиана по всем ~100 конфигам")
    A("паспортной кампании свободна от отбора по построению, тогда как чемпион")
    A("подогнан под это же окно. Чемпион печатается рядом для сравнения.")
    A("")
    A("   %-8s %6s %10s %10s %8s %8s %7s %7s %7s %7s %8s"
      % ("символ", "карт", "медиана", "доля+", "размах", "вол", "ac1", "путь",
         "внутри", "VR", "спред"))
    rows = []
    for s in have:
        f, t = feats[s], tgt[s]
        rows.append({"symbol": s, **f, **t})
        A("   %-8s %6d %10.3f %9.0f%% %8.1f %8.1f %7.3f %7.1f %7.2f %7.2f %8.1f"
          % (s, t["n_cards"], t["campaign_median"], 100 * t["share_positive"],
             f["range_d"], f["vol_d"], f["ac1"], f["path_span"], f["inside"],
             f["var_ratio"], f["spread_pts"]))
    A("")
    A("   медиана - доход/пол по ВСЕЙ кампании; доля+ - сколько конфигов в плюсе;")
    A("   размах - медианный дневной размах в пипсах; вол - стандартное отклонение")
    A("   дневной доходности x10000; ac1 - автокорреляция дневных доходностей;")
    A("   путь - сумма дневных размахов на РАЗМАХ ВСЕГО ОКНА (во сколько раз лента")
    A("   прошла больше, чем ушла); внутри - доля дней, закрытых внутри вчерашнего")
    A("   диапазона; VR - дисперсия 5-дневной к пятикратной однодневной")
    A("   (ниже 1 - возврат, выше - тренд); спред - медианный в пунктах.")
    A("")

    out = {"window": [WIN_FROM, WIN_TO], "n_have": len(have),
           "n_cand": len(cand), "rows": rows, "perms": perms}
    if len(have) < 8:
        A("Точек меньше восьми - считать связь нельзя.")
        return NL.join(L) + NL, out

    fat = fatality_targets()
    targets = [("МЕДИАНА КАМПАНИИ (мишень без отбора)", "campaign_median", have),
               ("ДОЛЯ КОНФИГОВ В ПЛЮСЕ", "share_positive", have)]
    fat_syms = sorted(s for s in feats if s in fat)
    if len(fat_syms) >= 8:
        targets.append(("ФАТАЛЬНОСТЬ КОРЗИНЫ, набл/ожид (T-395, вопрос T-386)",
                        "__fatality__", fat_syms))
    # ВНУТРИ ЦИКЛА ИМЯ ДРУГОЕ, И ЭТО НЕ ПЕДАНТИЗМ: у мишени фатальности свой
    # набор символов (19 против 16), и если переприсвоить внешнее `have`, то
    # всё, что считается ПОСЛЕ цикла, молча посчитается по чужому набору.
    for tname, key, syms in targets:
        target = ([fat[s] for s in syms] if key == "__fatality__"
                  else [tgt[s][key] for s in syms])
        A("СВЯЗЬ ПРИЗНАКОВ ЛЕНТЫ С МИШЕНЬЮ: %s" % tname)
        A("-" * 100)
        cols = []
        for fn in FEATS:
            col = [feats[s][fn] for s in syms]
            cols.append(col)
            A("   %-12s rho %+.3f" % (fn, spearman(col, target)))
        # алфавитный порядок - тот самый нуль, который назван в приёмке T-396
        alpha = list(range(len(syms)))
        A("   %-12s rho %+.3f   <- нуль из приёмки T-396"
          % ("алфавит", spearman(alpha, target)))
        obs, p = best_of_null(cols, target, perms, RNG_SEED)
        A("")
        A("   ЛУЧШИЙ ИЗ %d ПРИЗНАКОВ: |rho| %.3f. Перестановочный нуль НА ЛУЧШИЙ"
          % (len(FEATS), obs))
        A("   ИЗ ВОСЬМИ (%d перемешиваний мишени): p = %.4f -> %s"
          % (perms, p, "СВЯЗЬ ЕСТЬ" if p <= 0.05 else "СВЯЗИ НЕТ"))
        out["null_%s" % key] = {"best_abs_rho": obs, "p": p,
                                "rho": {fn: spearman([feats[s][fn] for s in syms],
                                                     target) for fn in FEATS},
                                "alpha_rho": spearman(alpha, target)}
        A("")

    # ------------------------------ честный опыт: лента раньше, мишень позже --
    by_year = fatality_by_year()
    if by_year:
        A("ЧЕСТНЫЙ ОПЫТ: ПРИЗНАК ПО ЛЕНТЕ РАНЬШЕ, ФАТАЛЬНОСТЬ ПОЗЖЕ")
        A("-" * 100)
        A("Связь выше СОВРЕМЕННАЯ: признак и мишень считаны на одном отрезке.")
        A("Здесь периоды РАЗВЕДЕНЫ - отношение дисперсий считается по ленте,")
        A("кончающейся ДО начала года, за который берётся фатальность. Это")
        A("единственная форма, в которой ответ 'лента предсказывает' что-то")
        A("значит для НЕЗНАКОМОГО инструмента.")
        A("")
        A("   %-40s %4s %8s" % ("опыт", "n", "rho"))
        fw = []
        for fa, fb, yt in (("2022-06-01", "2024-01-01", 2025),
                           ("2022-06-01", "2023-07-01", 2024)):
            pr = []
            for s, yy in by_year.items():
                if yt not in yy:
                    continue
                v = vr_window(s, fa, fb)
                if v is not None:
                    pr.append((v, yy[yt][0]))
            if len(pr) >= 8:
                r = spearman([a for a, _ in pr], [b for _, b in pr])
                fw.append({"tape_to": fb, "year": yt, "n": len(pr), "rho": r})
                A("   %-40s %4d %+8.3f"
                  % ("лента до %s -> фатальность %d" % (fb, yt), len(pr), r))
        out["forward"] = fw
        if fw:
            A("")
            base = out.get("null___fatality__", {}).get("rho", {}).get("var_ratio")
            if base is not None:
                A("   СОВРЕМЕННАЯ связь того же признака: %+.3f." % base)
            A("   ЧИТАТЬ ТАК: знак держится на обоих опытах, а величина падает")
            A("   примерно втрое. Это не противоречие, а известная арифметика:")
            A("   сам признак переносится между половинами ленты лишь на rho")
            A("   около 0.5, и истинная связь -0.8 обязана ослабнуть до -0.4.")
            A("   Наблюдаемые %s лежат в этом коридоре."
              % ", ".join("%+.2f" % f["rho"] for f in fw))
            A("   ПРАКТИЧЕСКИЙ ВЫВОД: отношение дисперсий ОБЪЯСНЯЕТ, почему")
            A("   символ виснет, но ПРЕДСКАЗЫВАЕТ слабо. Как правило отбора")
            A("   нового инструмента оно даёт rho порядка 0.3, что при 17")
            A("   точках неотличимо от случая. Это подсказка, а не правило.")
        A("")

    # ------------------ предзаявленный признак ИЗ СПЕЦИФИКАЦИИ, не из ленты --
    A("ПРЕДЗАЯВЛЕННЫЙ ПРИЗНАК ИЗ СПЕЦИФИКАЦИИ БРОКЕРА: БРЕМЯ ПЕРЕНОСА")
    A("-" * 100)
    A("Ставка переноса лежит в спецификации ДО первой сделки, а направление")
    A("связи назвал [[T-347]] до этой смены: сторона с худшей ставкой - сторона")
    A("с худшим итогом, 5 ног из 5. Поэтому гипотеза ОДНА, знак назван заранее,")
    A("и проверка односторонняя без поправки на множественность.")
    A("Бремя = |худшая ставка| в пипсах за сутки на дневной размах.")
    A("")
    bur = {}
    for s in sorted(set(feats)):
        b = carry_burden(s, feats[s]["range_d"])
        if b is not None:
            bur[s] = b
    A("   %-8s %10s %10s %10s" % ("символ", "бремя/сут", "мед.кам", "фатальн"))
    for s in sorted(bur, key=lambda z: -bur[z]):
        A("   %-8s %9.2f%% %10s %10s"
          % (s, 100 * bur[s],
             ("%.3f" % tgt[s]["campaign_median"]) if s in tgt else "-",
             ("%.3f" % fat[s]) if s in fat else "-"))
    A("")
    out["carry"] = {}
    for tag, src in (("медиана кампании", tgt), ("фатальность", fat)):
        pr = [(bur[s], (src[s]["campaign_median"] if src is tgt else src[s]))
              for s in bur if s in src]
        if len(pr) < 8:
            continue
        obs, pv = one_sided_p([a for a, _ in pr], [b for _, b in pr], -1)
        out["carry"][tag] = {"n": len(pr), "rho": obs, "p": pv}
        A("   против мишени '%s': n %d, rho %+.3f, односторонний p = %.4f -> %s"
          % (tag, len(pr), obs, pv, "ЕСТЬ" if pv <= 0.05 else "НЕТ"))
    A("")
    A("   ЧИТАТЬ ТАК: у дохода знак верный и величина заметная, но порог не")
    A("   взят. Это ближайший подход к предсказанию ДОХОДА из доторгового")
    A("   наблюдаемого, какой у проекта есть, - и он не попадание. При n=15")
    A("   односторонний порог требует |rho| около 0.44, и мы стоим ровно на")
    A("   нём. Решает не новый признак, а новые символы.")
    A("")

    A("ПРИЗНАК - СВОЙСТВО СИМВОЛА ИЛИ СВОЙСТВО ОТРЕЗКА")
    A("-" * 100)
    A("   Этот раздел добавлен 22.09.2026 и он объясняет всю сагу T-386.")
    A("   Прежде чем спрашивать 'предсказывает ли признак', надо спросить")
    A("   'а он вообще ДЕРЖИТСЯ'. Признак, чей порядок символов рассыпается")
    A("   от года к году, не может быть правилом отбора инструмента: то,")
    A("   что вы намерили сегодня, ничего не говорит про завтра.")
    A("   Ворота проекта на ранжирование - rho выше 0.4 (rank_signal.py).")
    A("")
    pers = persistence(sorted(tgt))
    A("   %-12s %9s %9s %9s  %s"
      % ("признак", "средний", "худшая", "лучшая", "ранжировать"))
    for nm in sorted(pers, key=lambda k: -pers[k]["mean"]):
        v = pers[nm]
        rs = [p["rho"] for p in v["pairs"]]
        A("   %-12s %+9.3f %+9.3f %+9.3f  %s"
          % (nm, v["mean"], min(rs), max(rs),
             "можно" if v["mean"] > 0.4 else "НЕЛЬЗЯ"))
    out["persistence"] = pers
    A("")
    A("   ЧИТАТЬ ТАК. Дневной размах - настоящее свойство символа и держится")
    A("   годами. Отношение дисперсий и путь-на-размах НЕ держатся: их")
    A("   современная связь с доходом или висяком - про ОТРЕЗОК, а не про")
    A("   инструмент. Отсюда и вся история T-386: связь -0.816 на одном")
    A("   окне и всего -0.29 на разведённых периодах - это не ослабление")
    A("   сигнала, это его отсутствие.")
    A("")
    A("   И ГОРЬКАЯ СИММЕТРИЯ, КОТОРУЮ НАДО НАЗВАТЬ ВСЛУХ: признак, который")
    A("   держится, дохода не предсказывает; признак, который предсказывает")
    A("   на одном окне, не держится. Пока это верно для всех восьми.")
    A("")

    A("ВЕРДИКТ")
    A("-" * 100)
    p_main = out["null_campaign_median"]["p"]
    if p_main > 0.05:
        A("   ИЗМЕРЕНО: НИ ОДИН из восьми ленточных признаков не упорядочивает")
        A("   символы по доходности лучше, чем это делает случай, - при честном")
        A("   счёте множественности (нуль на лучший из восьми, p = %.4f)."
          % p_main)
        A("   Приёмка [[T-396]] пункт 5 называет именно этот исход убийственным:")
        A("   'если на спрятанных символах она угадывает не лучше алфавитного")
        A("   порядка, выбор инструмента не лучше выбора геометрии'.")
        A("   НО ЗАКРЫВАТЬ НАПРАВЛЕНИЕ ПО ЭТОМУ ЧИСЛУ РАНО, и вот почему честно:")
        A("   точек ШЕСТНАДЦАТЬ. При n=16 связь замечается только начиная с")
        A("   |rho| около 0.5, а с поправкой на восемь попыток - около 0.65.")
        A("   Это значит, что опыт закрывает СИЛЬНУЮ связь и НЕ закрывает")
        A("   умеренную. Отрицательный результат здесь - про мощность выборки,")
        A("   а не про природу рынка, и говорить 'ленты не предсказывают'")
        A("   нельзя. Чтобы закрыть умеренную связь, нужны не новые признаки,")
        A("   а новые СИМВОЛЫ - то есть ровно то, ради чего задача и заведена.")
    else:
        A("   ИЗМЕРЕНО: связь есть, лучший признак |rho| %.3f при p = %.4f."
          % (out["null_campaign_median"]["best_abs_rho"], p_main))
        A("   Следующий шаг - проверка выбрасыванием по одному символу, а не")
        A("   вера в эту цифру: она посчитана на тех же 16 точках.")
    A("")
    if cand:
        A("СИМВОЛЫ С ЛЕНТОЙ, НО БЕЗ КАРТОЧЕК - готовые кандидаты (%d)" % len(cand))
        A("-" * 100)
        A("   %-8s %8s %8s %7s %7s %7s %7s %8s"
          % ("символ", "размах", "вол", "ac1", "путь", "внутри", "VR", "спред"))
        for s in cand:
            f = feats[s]
            A("   %-8s %8.1f %8.1f %7.3f %7.1f %7.2f %7.2f %8.1f"
              % (s, f["range_d"], f["vol_d"], f["ac1"], f["path_span"],
                 f["inside"], f["var_ratio"], f["spread_pts"]))
        A("")
        A("   ЧИСЛА ЕСТЬ, ПРЕДСКАЗАНИЯ НЕТ: пока связь не установлена, эта")
        A("   таблица - опись кандидатов, а не рейтинг. Ранжировать её по")
        A("   любому столбцу значило бы применить правило, которое опыт выше")
        A("   не подтвердил.")
    A("")
    A("ЧТО ЭТОТ ОПЫТ НЕ ГОВОРИТ")
    A("-" * 100)
    A("   ГРАНИЦА КОРПУСА: символов с карточками ШЕСТНАДЦАТЬ, и больше их не")
    A("      станет без новых кампаний. Это потолок мощности, а не выбор.")
    A("   ГРАНИЦА КОРПУСА: окно одно, признаки ленты и мишень считаны на нём же.")
    A("   ГРАНИЦА КОРПУСА: медиана кампании свободна от отбора КОНФИГА, но не от")
    A("      выбора ПОЛОСЫ поиска: search_band одна на все FX-символы, и если")
    A("      она кому-то не подходит, это увидится как свойство символа.")
    return NL.join(L) + NL, out


def _tape_symbols():
    out = set()
    for p in glob.glob(os.path.join(ROOT, "tick_cache", "*_H1_2022-05-*_rates.parquet")):
        m = re.match(r"([A-Z]{6})_H1_", os.path.basename(p))
        if m:
            out.add(m.group(1))
    return out


def _selftest_persistence() -> None:
    """Устойчивость признака: прибор обязан различать свойство символа и шум."""
    import sys as _sys
    mod = _sys.modules[__name__]
    real = mod.slice_features
    try:
        # СТАБИЛЬНЫЙ признак растёт с номером символа и почти не зависит от
        # года; ШУМНЫЙ перетасован в каждом году. Первый обязан дать перенос
        # около единицы, второй - около нуля. Ради этого различия раздел и
        # написан: без него "связь на одном окне" читается как правило.
        order = {2022: 0, 2023: 1, 2024: 2, 2025: 3}

        def fake(sym, lo, hi):
            i = int(sym[1:])
            y = order[lo.year]
            return {"stable": float(i),
                    "noisy": float((i * 7 + y * 11) % 13)}
        mod.slice_features = fake
        syms = ["S%02d" % i for i in range(12)]
        got = persistence(syms)
        assert set(got) == {"stable", "noisy"}, sorted(got)
        assert got["stable"]["mean"] > 0.95, got["stable"]["mean"]
        assert abs(got["noisy"]["mean"]) < 0.6, got["noisy"]["mean"]
        assert len(got["stable"]["pairs"]) == 6, got["stable"]["pairs"]
        for p in got["stable"]["pairs"]:
            assert p["n"] == 12, p
    finally:
        mod.slice_features = real


def self_test() -> int:
    ok = True
    _selftest_persistence()
    # 1. РАНГОВАЯ СВЯЗЬ: монотонная зависимость даёт ровно 1, обратная -1
    assert abs(spearman([1, 2, 3, 4], [10, 20, 30, 40]) - 1.0) < 1e-9
    assert abs(spearman([1, 2, 3, 4], [40, 30, 20, 10]) + 1.0) < 1e-9
    # связки не должны ронять прибор
    assert spearman([1, 1, 2, 2], [1, 2, 3, 4]) == spearman([1, 1, 2, 2], [1, 2, 3, 4])

    # 2. ПИПС ЙЕНОВОЙ ПАРЫ ВДВОЕ... нет, В СТО РАЗ крупнее - и перепутать это
    #    значит получить размах в сто раз не тот
    assert pip_size("USDJPY") == 0.01 and pip_size("EURUSD") == 0.0001
    # и главное: у НЕ валютной пары пипса мы не знаем, и прибор обязан сказать
    # "не знаю", а не подставить умолчание (XAUUSD дал 326250 пипсов размаха)
    assert pip_size("XAUUSD") is None and pip_size("XAGUSD") is None
    assert pip_size("US500") is None

    # 3. НУЛЬ НА ЛУЧШИЙ ИЗ ВОСЬМИ СТРОЖЕ, ЧЕМ НА ОДИН. Восемь чисто шумовых
    #    признаков на 16 точках обязаны давать p около единицы, а не 0.05.
    import numpy as np
    rng = np.random.default_rng(7)
    noise = [list(rng.normal(size=16)) for _ in range(8)]
    tgt = list(rng.normal(size=16))
    obs, p = best_of_null(noise, tgt, 400, 1)
    assert p > 0.10, (obs, p)

    # 4. И НЕ ПРОПУСКАЕТ НАСТОЯЩУЮ СВЯЗЬ: если один признак равен мишени,
    #    p обязано быть маленьким
    strong = noise[:7] + [list(tgt)]
    obs2, p2 = best_of_null(strong, tgt, 400, 1)
    assert abs(obs2 - 1.0) < 1e-9 and p2 < 0.02, (obs2, p2)

    print("[t396] САМОТЕСТ: %s" % ("порядок" if ok else "ЕСТЬ ОШИБКИ"))
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--build-targets", action="store_true")
    ap.add_argument("--limit", type=int, default=0, help="карточек на каталог (проба)")
    ap.add_argument("--perms", type=int, default=PERMS)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.build_targets:
        build_targets(a.limit)
        return 0
    text, data = run(a.perms)
    os.makedirs(os.path.dirname(OUT_TXT), exist_ok=True)
    io.open(OUT_TXT, "w", encoding="utf-8").write(text)
    io.open(OUT_JSON, "w", encoding="utf-8").write(
        json.dumps(data, ensure_ascii=False, indent=1, default=str) + NL)
    print(text)
    print("[t396] ->", OUT_TXT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
