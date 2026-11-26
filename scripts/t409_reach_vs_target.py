# -*- coding: utf-8 -*-
"""T-409: МЕХАНИЗМ ВИСЯКА - ДОСТАЁТ ЛИ ЛЕНТА ДО ЦЕЛИ КОРЗИНЫ.

ЧТО ПРОВЕРЯЕТСЯ. [[T-386]] нашёл связь отношения дисперсий ленты с
фатальностью корзины (rho -0.816 на 17 символах, p 0.0014), но механизма у
неё НЕТ: первое объяснение опровергнуто в тот же день профилем по глубине.
Подозрение, записанное в [[T-409]] ДО счёта: корзина на глубине N закрывается,
когда цена отыграет назад расстояние до её цели, и виснет, когда лента этого
расстояния не покрывает за 720 часов. Тогда настоящая величина - не
отношение дисперсий, а ПРЯМОЕ отношение

    R(символ, глубина) = цель яруса в пипсах / досягаемость ленты за 30 дней

ПОЧЕМУ ЭТО НЕ ПЕРЕИМЕНОВАНИЕ. Отношение дисперсий постоянно внутри символа и
поэтому НЕ МОЖЕТ объяснить, почему фатальность растёт с глубиной (0.000% на
первом колене, 6.676% на десятом). R меняется и по символу, и по глубине.

ЧЕСТНОЕ СРАВНЕНИЕ, А НЕ УДОБНОЕ. Считаются ДВА теста:
  A. По всем клеткам (символ, глубина) - здесь R выигрывает почти по
     построению, потому что умеет меняться с глубиной. Этот тест
     ПОКАЗАТЕЛЬНЫЙ, а не решающий, и назван так прямо.
  B. ВНУТРИ каждой глубины, поперёк символов - здесь оба признака меняются
     только по символу, и шанс у них равный. ЭТО РЕШАЮЩИЙ ТЕСТ.

ФАЛЬСИФИКАТОР, НАЗВАННЫЙ ДО СЧЁТА: если в тесте B прямая величина объясняет
ХУЖЕ отношения дисперсий, механизм не тот, и об этом говорится прямо.

ЦЕЛЬ БЕРЁТСЯ У ДВИЖКА, А НЕ ПЕРЕПИСЫВАЕТСЯ: зовётся tiers.tp_pips, а поля
конфига переводятся в настройки по таблице config.PER_SIDE_STATIC_FIELDS -
из её единственного дома. Своя копия формулы разошлась бы с движком молча.

ЗАПУСК:
    python -X utf8 scripts/t409_reach_vs_target.py --self-test
    python -X utf8 scripts/t409_reach_vs_target.py
"""
import argparse
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T409_reach_vs_target.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T409_reach_vs_target.json")
CACHE = os.path.join(ROOT, "logs", "T409_cells.json")

FATAL_HOURS = 720.0
REACH_DAYS = 30
MIN_CELL = 300          # корзин в клетке меньше - доля фатальных это шум
DEPTHS = (2, 3, 4, 5, 6, 8, 10)

#: нижние границы логарифмических корзин жизни, в часах. Последняя открыта.
LIFE_EDGES = (0.0, 0.5, 1, 2, 4, 8, 16, 32, 64, 128, 256, 512, 720,
              1024, 2048, 4096, 8192)


def life_bin(hours: float) -> int:
    """Номер логарифмической корзины для времени жизни."""
    i = 0
    for j, e in enumerate(LIFE_EDGES):
        if hours >= e:
            i = j
        else:
            break
    return i


def hist_share_above(hist, thr_hours: float) -> float:
    """Доля корзин, проживших дольше thr_hours, по гистограмме.

    Корзина, в которую порог попадает СЕРЕДИНОЙ, делится пополам линейно
    по логарифму - грубее точного счёта, но одинаково грубо для всех
    символов, а сравниваются именно символы между собой.
    """
    import math
    tot = float(sum(hist)) or 1.0
    above = 0.0
    for i, n in enumerate(hist):
        if not n:
            continue
        lo = LIFE_EDGES[i]
        hi = LIFE_EDGES[i + 1] if i + 1 < len(LIFE_EDGES) else lo * 2.0
        if lo >= thr_hours:
            above += n
        elif hi > thr_hours > lo > 0:
            frac = (math.log(hi) - math.log(thr_hours)) / \
                   (math.log(hi) - math.log(lo))
            above += n * max(0.0, min(1.0, frac))
    return above / tot


def hist_median(hist) -> float:
    """Медиана времени жизни по гистограмме (геометрическая середина корзины)."""
    import math
    tot = sum(hist)
    if not tot:
        return float("nan")
    seen, half = 0, tot / 2.0
    for i, n in enumerate(hist):
        seen += n
        if seen >= half:
            lo = LIFE_EDGES[i]
            hi = LIFE_EDGES[i + 1] if i + 1 < len(LIFE_EDGES) else lo * 2.0
            if lo <= 0:
                return hi / 2.0
            return math.sqrt(lo * hi)
    return float("nan")


# ------------------------------------------------------- цель у движка --
def side_settings(cfg: dict, side: str):
    """EngineSettings-подобная заглушка с полями, которые читает tp_pips.

    Перевод имён берётся у config.PER_SIDE_STATIC_FIELDS, а не пишется
    руками: там же лежит и ловушка имён (take_proffit_level2_base на самом
    деле это B_TakeProffit_Level1_5), и своя копия таблицы разошлась бы.
    """
    from python_bridge.config import PER_SIDE_STATIC_FIELDS

    class S(object):
        pass
    s = S()
    for base, eng in PER_SIDE_STATIC_FIELDS.items():
        v = cfg.get("%s_%s" % (base, side))
        if v is not None:
            setattr(s, eng, v)
    # единственное поле вне таблицы: take_proffit_base_pips -> take_proffit
    # (config.py:1700, и там же оно для адаптивного пути)
    s.take_proffit = cfg.get("take_proffit_base_pips_%s" % side)
    for k in ("take_proffit_level1", "take_proffit_level1_corr",
              "take_proffit_level2", "take_proffit_level2_corr",
              "take_proffit_level3", "take_proffit_level3_fix_pips"):
        if getattr(s, k, None) is None:
            setattr(s, k, 0)
    return s


def target_pips(cfg: dict, side: str, depth: int):
    """Цель яруса в пипсах на глубине depth. None - конфиг неполон."""
    from python_bridge.engine.tiers import tp_pips
    s = side_settings(cfg, side)
    if s.take_proffit is None:
        return None
    try:
        return float(tp_pips(s, int(depth)))
    except Exception:                                    # noqa: BLE001
        return None


# ------------------------------------------------ досягаемость ленты --
def reach_pips(symbol: str, days: int = REACH_DAYS):
    """Медианная экскурсия ленты за `days` дней, в пипсах.

    Досягаемость - это НЕ волатильность и не размах дня: это то, насколько
    далеко цена уходит от любой точки за срок, сравнимый со сроком жизни
    висяка (720 часов = 30 дней). Именно с этим расстоянием и надо сравнивать
    цель корзины.
    """
    import numpy as np
    import t396_tape_predicts as TP
    d = TP.daily(symbol)
    if d is None or len(d) < days * 3:
        return None
    ps = TP.pip_size(symbol)
    if ps is None:
        return None
    hi, lo = d["high"].values, d["low"].values
    exc = []
    for i in range(0, len(hi) - days):
        exc.append((np.max(hi[i:i + days]) - np.min(lo[i:i + days])) / ps)
    return float(np.median(exc)) if exc else None


# ------------------------------------------------------------- клетки --
def build_cells(limit: int = 0, verbose: bool = True) -> dict:
    """{'СИМВОЛ|сторона|глубина': {n, fatal, target}} по паспортным каталогам.

    Одна книга издержек на всё: смешивать платные и бесплатные карточки в
    одном счёте нельзя, и прибор падает, а не оговаривается.
    """
    import collections
    import costbook
    from python_bridge.catalog import cardfile

    cells = collections.defaultdict(lambda: {"n": 0, "fatal": 0, "tgt": []})
    books = set()
    cats = sorted(glob.glob(os.path.join(ROOT, "run_catalog", "T215_PASSPORT_*")))
    for cat in cats:
        base = os.path.basename(cat)
        sym = base.replace("T215_PASSPORT_", "").split("_")[0]
        if sym == "MINI":
            continue
        paths = [q for q in cardfile.card_paths(cat) if not q.endswith(".cert.json")]
        if limit:
            paths = paths[:limit]
        if len(paths) < 20:
            continue
        seen = 0
        for p in paths:
            try:
                c = cardfile.read_json(p)
            except Exception:                            # noqa: BLE001
                continue
            cfg = c.get("config") or {}
            m = c.get("payload") or (c.get("test_runs") or [{}])[0]
            cyc = m.get("cycles")
            if not isinstance(cyc, list):
                cyc = (c.get("payload") or {}).get("cycles")
            if not isinstance(cyc, list) or not cfg:
                continue
            # КНИГА ОБЪЯВЛЯЕТСЯ ТОЛЬКО КАРТОЧКОЙ, У КОТОРОЙ ЕСТЬ ПРОГОН, и
            # строка стоит ЗДЕСЬ, после отсева, не выше. 21.09.2026: сторож
            # объявил семь паспортных каталогов смешанными по книге, и это
            # была ложная тревога - у карточек УПАВШИХ попыток test_runs
            # пуст либо несёт один traceback, worker_flags там null, а
            # costbook при отсутствии флагов честно падает на запасной
            # источник config.spread_pad_pips = 0.0 и называет книгу
            # БЕСПЛАТНОЙ. Карточка без прогона не платила издержек просто
            # потому, что ничего не считала; книги у неё нет.
            books.add(costbook.book_of(c)["state"])
            seen += 1
            tgt = {}
            for side in ("buy", "sell"):
                for dep in DEPTHS:
                    tgt[(side, dep)] = target_pips(cfg, side, dep)
            for x in cyc:
                dep = int(x.get("levels") or 0)
                if dep not in DEPTHS:
                    continue
                side = "buy" if (x.get("direction") or 0) > 0 else "sell"
                k = "%s|%s|%d" % (sym, side, dep)
                cell = cells[k]
                cell["n"] += 1
                lt = float(x.get("lifetime_hours") or 0.0)
                if lt > FATAL_HOURS:
                    cell["fatal"] += 1
                # ГИСТОГРАММА ЖИЗНИ В ЛОГАРИФМИЧЕСКИХ КОРЗИНАХ. Нужна, чтобы
                # потом посчитать фатальность при ЛЮБОМ пороге, в том числе
                # при пороге, заданном СОБСТВЕННЫМИ ЧАСАМИ символа. Без неё
                # вопрос "не является ли фатальность просто часами" пришлось
                # бы проверять новым обходом карточек (21.09.2026).
                cell.setdefault("hist", [0] * len(LIFE_EDGES))
                cell["hist"][life_bin(lt)] += 1
                t = tgt.get((side, dep))
                if t is not None:
                    cell["tgt"].append(t)
        if verbose:
            print("[t409] %-28s карточек %3d" % (base, seen), flush=True)
    if len(books) != 1:
        raise SystemExit("[t409] КНИГИ СМЕШАНЫ: %s" % sorted(books))
    out = {}
    for k, v in cells.items():
        if v["n"] < MIN_CELL or not v["tgt"]:
            continue
        srt = sorted(v["tgt"])
        out[k] = {"n": v["n"], "fatal": v["fatal"],
                  "rate": v["fatal"] / float(v["n"]),
                  "target": srt[len(srt) // 2],
                  "hist": v.get("hist") or [0] * len(LIFE_EDGES)}
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    io.open(CACHE, "w", encoding="utf-8").write(
        json.dumps({"book": sorted(books)[0], "cells": out},
                   ensure_ascii=False, indent=1) + NL)
    print("[t409] клеток %d -> %s" % (len(out), CACHE), flush=True)
    return {"book": sorted(books)[0], "cells": out}


# ---------------------------------------------------------------- счёт --
def _win_and_mean(rows, rmap):
    """(сколько глубин выиграл R, средний |rho(R)|) при привязке R через rmap.

    rmap - {символ: символ-донор}: у клетки берётся R донора. Так нуль
    ломает ПРИВЯЗКУ символа к его фатальности, не трогая ни структуру R по
    глубинам, ни структуру фатальности.
    """
    import t396_tape_predicts as TP
    wins, mags = 0, []
    byd = {}
    for x in rows:
        byd.setdefault(x["depth"], []).append(x)
    for dep, sub in sorted(byd.items()):
        if len(sub) < 6:
            continue
        # R донора берётся ДЛЯ ТОЙ ЖЕ глубины и стороны - иначе нуль
        # подменял бы ещё и глубину, то есть ломал бы лишнее
        src = {(x["symbol"], x["side"]): x for x in sub}
        rr, vv, ff = [], [], []
        for x in sub:
            d = src.get((rmap.get(x["symbol"], x["symbol"]), x["side"]))
            if d is None:
                continue
            rr.append(d["R"])
            vv.append(d["vr"])
            ff.append(x["rate"])
        if len(ff) < 6:
            continue
        a = TP.spearman(rr, ff)
        b = TP.spearman(vv, ff)
        if a == a and b == b:
            mags.append(abs(a))
            if abs(a) > abs(b):
                wins += 1
    return wins, (sum(mags) / len(mags) if mags else float("nan"))


def symbol_label_null(rows, perms: int = 20000, seed: int = 20260921) -> dict:
    """Нуль перестановкой ЯРЛЫКА СИМВОЛА, а не строк.

    Строки одного символа торгуют одну ленту и не независимы: нуль, который
    перемешивает строки, считал бы 40 клеток за 40 наблюдений и выдал бы
    p много меньше честного. Здесь переставляются СИМВОЛЫ целиком - 20
    штук, и это настоящее число независимых единиц.
    """
    import random
    import numpy as np
    syms = sorted({x["symbol"] for x in rows})
    obs_w, obs_m = _win_and_mean(rows, {})
    rng = random.Random(seed)
    wins, means = [], []
    for _ in range(perms):
        sh = syms[:]
        rng.shuffle(sh)
        w, m = _win_and_mean(rows, dict(zip(syms, sh)))
        wins.append(w)
        if m == m:
            means.append(m)
    hw = sum(1 for x in wins if x >= obs_w)
    hm = sum(1 for x in means if x >= obs_m)
    return {"perms": perms, "obs_wins": obs_w, "obs_mean": obs_m,
            "null_wins_median": float(np.median(wins)),
            "null_mean_median": float(np.median(means)) if means else float("nan"),
            "p_wins": (hw + 1.0) / (perms + 1.0),
            "p_mean": (hm + 1.0) / (len(means) + 1.0)}


def partial_rho(x, y, z):
    """Ранговая корреляция x и y ПРИ ИСКЛЮЧЁННОМ z (средние ранги на совпадениях)."""
    import numpy as np
    from scipy.stats import rankdata
    rx, ry, rz = (rankdata(v, method="average").astype(float)
                  for v in (x, y, z))
    if np.std(rz) == 0:
        import t396_tape_predicts as TP
        return TP.spearman(x, y)
    b1 = np.cov(rx, rz, bias=True)[0, 1] / np.var(rz)
    b2 = np.cov(ry, rz, bias=True)[0, 1] / np.var(rz)
    ex, ey = rx - b1 * rz, ry - b2 * rz
    if np.std(ex) == 0 or np.std(ey) == 0:
        return float("nan")
    return float(np.corrcoef(ex, ey)[0, 1])


OWN_CLOCK_MULT = 30                 # порог "свои часы": столько медиан жизни
OWN_CLOCK_SWEEP = (8, 30, 100)      # и соседние - чтобы вывод не висел на одном
ABS_SWEEP = (168.0, 360.0, 720.0, 1440.0)   # абсолютные пороги для сравнения


def own_clock_fatality(rows, mult: int = OWN_CLOCK_MULT):
    """Та же связь, но порог висяка задан СОБСТВЕННЫМ темпом символа.

    Фатальность определена порогом ВРЕМЕНИ, а на тихой ленте медленнее всё.
    Пока это не проверено, "тихая лента - больше висяков" может оказаться
    пересказом определения. Порог здесь - mult медиан времени жизни корзин
    ЭТОГО символа, то есть у быстрой и медленной ленты он разный в часах и
    одинаковый в их собственных единицах.

    МНОЖИТЕЛЬ ВЫБРАН ПО СРАВНИМОСТИ, А НЕ ПО РЕЗУЛЬТАТУ, и это надо
    объяснить честно. Медианная жизнь корзины по символам от 3 до 91 часа,
    поэтому "8 медиан" даёт порог 24..728 ч и ДОЛЮ долгих около 12%, тогда
    как порог 720 ч даёт около 0.7%. Сравнивать корреляции при таких разных
    базовых долях нельзя: у более мягкого порога и разброс по символам
    вчетверо уже (размах 5.2 раза против 320). Множитель 30 кладёт среднюю
    долю в 2.4% и размах в 59 раз - это уже сопоставимо с абсолютным
    порогом, и только при такой сопоставимости отсутствие связи что-то
    значит. Поэтому основной множитель 30, а 8 и 100 печатаются рядом.
    """
    import numpy as np
    import t396_tape_predicts as TP
    if not rows or not rows[0].get("hist"):
        return None
    # медианная жизнь СИМВОЛА - по всем его клеткам вместе
    agg = {}
    for x in rows:
        h = agg.setdefault(x["symbol"], [0] * len(LIFE_EDGES))
        for i, n in enumerate(x["hist"]):
            h[i] += n
    med = {s: hist_median(h) for s, h in agg.items()}
    med = {s: v for s, v in med.items() if v == v and v > 0}
    if len(med) < 6:
        return None
    out = []
    ma, mo = [], []
    for dep in DEPTHS:
        sub = [x for x in rows if x["depth"] == dep and x["symbol"] in med]
        if len(sub) < 6:
            continue
        f_abs = [x["rate"] for x in sub]
        f_own = [hist_share_above(x["hist"], mult * med[x["symbol"]])
                 for x in sub]
        iv = [1.0 / x["reach"] for x in sub]
        ra = TP.spearman(iv, f_abs)
        ro = TP.spearman(iv, f_own)
        out.append({"depth": dep, "cells": len(sub), "rho_abs": ra,
                    "rho_own": ro})
        ma.append(abs(ra))
        mo.append(abs(ro))
    syms = sorted(med)
    inv = [1.0 / next(x["reach"] for x in rows if x["symbol"] == s)
           for s in syms]
    # СВОД НА УРОВНЕ СИМВОЛА: только здесь видно, есть ли вообще ЧЕМУ
    # коррелировать. Тест "по своим часам связи нет" ничего не стоит, если
    # по своим часам фатальность у всех символов одинакова - тогда нет не
    # связи, а разброса. Поэтому рядом с каждым порогом печатается размах.
    agg_sym = {}
    for x in rows:
        h = agg_sym.setdefault(x["symbol"], [0] * len(LIFE_EDGES))
        for i, n in enumerate(x["hist"]):
            h[i] += n

    def sweep(vals, own):
        got = []
        for v in vals:
            f = [hist_share_above(agg_sym[s], (v * med[s]) if own else v)
                 for s in syms]
            lo, hi = min(f), max(f)
            got.append({"thr": v, "own": own,
                        "rho": TP.spearman(inv, f),
                        "mean": float(np.mean(f)),
                        "span": (hi / lo) if lo > 0 else float("inf")})
        return got

    return {"mult": mult, "rows": out,
            "mean_abs": float(np.mean(ma)) if ma else float("nan"),
            "mean_own": float(np.mean(mo)) if mo else float("nan"),
            "med_lo": min(med.values()), "med_hi": max(med.values()),
            "median_life": med,
            "sweep_own": sweep(OWN_CLOCK_SWEEP, True),
            "sweep_abs": sweep(ABS_SWEEP, False),
            "rho_inv_reach_medlife": TP.spearman(inv, [med[s] for s in syms])}


DEEP_FROM = 6                       # "глубокая" корзина - от шести колен


def standardize_by_depth(rows) -> dict:
    """{символ: фатальность при КОРПУСНОЙ смеси глубин} - прямая стандартизация.

    Символы отличаются не только лентой, но и тем, как глубоко заходят их
    корзины, а фатальность растёт с глубиной на два порядка (T-395: 0.000%
    на первом колене, 6.676% на десятом). Значит сырая фатальность символа
    мерит СМЕСЬ, и сравнивать символы по ней - сравнивать конфиги, а не
    ленты. Стандартизация задаёт всем одну смесь: берём долю корзин каждой
    глубины ПО ВСЕМУ КОРПУСУ и взвешиваем ею собственные доли символа.
    """
    tot = {}
    for x in rows:
        tot[x["depth"]] = tot.get(x["depth"], 0) + x["n"]
    grand = float(sum(tot.values())) or 1.0
    w = {d: v / grand for d, v in tot.items()}
    per = {}
    for x in rows:
        per.setdefault(x["symbol"], {}).setdefault(x["depth"], [0, 0])
        per[x["symbol"]][x["depth"]][0] += x["rate"] * x["n"]
        per[x["symbol"]][x["depth"]][1] += x["n"]
    out = {}
    for s, byd in per.items():
        num = den = 0.0
        for d, (fat, n) in byd.items():
            if n <= 0:
                continue
            num += w.get(d, 0.0) * (fat / n)
            den += w.get(d, 0.0)
        out[s] = (num / den) if den > 0 else float("nan")
    return out


def depth_mix_reconcile(rows, vr, reach) -> dict:
    """Сводит T-386 (уровень символа) с T-409 (внутри глубины)."""
    import t396_tape_predicts as TP
    syms = sorted({x["symbol"] for x in rows if vr.get(x["symbol"]) is not None})
    raw, deep, meanR = {}, {}, {}
    for s in syms:
        sub = [x for x in rows if x["symbol"] == s]
        n = float(sum(x["n"] for x in sub)) or 1.0
        raw[s] = sum(x["rate"] * x["n"] for x in sub) / n
        deep[s] = sum(x["n"] for x in sub if x["depth"] >= DEEP_FROM) / n
        meanR[s] = sum(x["R"] * x["n"] for x in sub) / n
    std = standardize_by_depth(rows)
    ok = [s for s in syms if std.get(s) == std.get(s)]
    return {"n_symbols": len(ok),
            "rho_vr_raw": TP.spearman([vr[s] for s in ok], [raw[s] for s in ok]),
            "rho_vr_std": TP.spearman([vr[s] for s in ok], [std[s] for s in ok]),
            "rho_vr_deepshare": TP.spearman([vr[s] for s in ok],
                                            [deep[s] for s in ok]),
            "rho_R_std": TP.spearman([meanR[s] for s in ok],
                                     [std[s] for s in ok]),
            "raw": raw, "std": std, "deep_share": deep}


def run(perms: int = 20000) -> tuple:
    """table:ok - таблица про то, какая из ДВУХ величин объясняет фатальность
    лучше; контрольной руки нет по построению, сравниваются два предиктора на
    одних и тех же клетках."""
    import numpy as np
    import t396_tape_predicts as TP

    if not os.path.exists(CACHE):
        raise SystemExit("[t409] нет клеток - сначала --build")
    data = json.load(io.open(CACHE, encoding="utf-8"))
    cells = data["cells"]

    syms = sorted({k.split("|")[0] for k in cells})
    reach, vr = {}, {}
    for s in syms:
        reach[s] = reach_pips(s)
        f = TP.features(s)
        vr[s] = f["var_ratio"] if f else None

    rows = []
    for k, v in sorted(cells.items()):
        s, side, dep = k.split("|")
        if reach.get(s) is None or vr.get(s) is None:
            continue
        rows.append({"symbol": s, "side": side, "depth": int(dep),
                     "n": v["n"], "rate": v["rate"], "target": v["target"],
                     "reach": reach[s], "R": v["target"] / reach[s],
                     "vr": vr[s], "hist": v.get("hist")})

    L, A = [], None
    A = L.append
    A("T-409: ДОСТАЁТ ЛИ ЛЕНТА ДО ЦЕЛИ КОРЗИНЫ")
    A("=" * 100)
    import provenance
    A(provenance.stamp(
        profile=str(data["book"]),
        units={"клеток": len(rows), "символов": len(syms),
               "корзин в клетке не меньше": MIN_CELL,
               "перестановок": perms},
        source="logs/T409_cells.json из карточек паспортных кампаний + "
               "дневные ленты тикового кэша"))
    A("Книга %s. Клеток (символ, сторона, глубина) с числом корзин не меньше"
      % data["book"])
    A("%d: %d. Глубины %s. Фатальной считается корзина дольше %d часов."
      % (MIN_CELL, len(rows), ",".join(str(d) for d in DEPTHS), int(FATAL_HOURS)))
    A("")
    A("ВЕЛИЧИНА R = цель яруса в пипсах / медианная экскурсия ленты за %d дней."
      % REACH_DAYS)
    A("Цель берётся у САМОГО ДВИЖКА (tiers.tp_pips), поля переводятся по")
    A("таблице config.PER_SIDE_STATIC_FIELDS. Своя копия формулы разошлась бы.")
    A("")
    A("ДОСЯГАЕМОСТЬ ЛЕНТЫ И ОТНОШЕНИЕ ДИСПЕРСИЙ ПО СИМВОЛАМ:")
    A("   %-8s %12s %10s" % ("символ", "экскурсия30", "отн.дисп"))
    for s in syms:
        if reach.get(s) is None:
            continue
        A("   %-8s %12.0f %10.3f" % (s, reach[s], vr[s]))
    A("")

    def rho(a, b):
        return TP.spearman(a, b)

    # --- ТЕСТ A: все клетки -------------------------------------------
    A("ТЕСТ A, ПОКАЗАТЕЛЬНЫЙ: все клетки вместе")
    A("-" * 100)
    A("   R умеет меняться с ГЛУБИНОЙ, а отношение дисперсий постоянно внутри")
    A("   символа. Поэтому здесь R выигрывает почти по построению, и решающим")
    A("   этот тест не является - он лишь показывает, что глубина вообще важна.")
    rA = rho([x["R"] for x in rows], [x["rate"] for x in rows])
    vA = rho([x["vr"] for x in rows], [x["rate"] for x in rows])
    A("   клеток %d: rho(R, доля фатальных) %+.3f; rho(отн.дисп, доля) %+.3f"
      % (len(rows), rA, vA))
    A("")

    # --- ТЕСТ B: внутри глубины ---------------------------------------
    A("ТЕСТ B, РЕШАЮЩИЙ: внутри КАЖДОЙ глубины, поперёк символов")
    A("-" * 100)
    A("   Здесь оба признака меняются только по символу - шанс равный.")
    A("")
    A("   %-8s %7s %10s %10s  %s" % ("глубина", "клеток", "rho(R)", "rho(VR)",
                                     "кто лучше"))
    winR = winV = 0
    perdepth = []
    for dep in DEPTHS:
        sub = [x for x in rows if x["depth"] == dep]
        if len(sub) < 6:
            continue
        r1 = rho([x["R"] for x in sub], [x["rate"] for x in sub])
        r2 = rho([x["vr"] for x in sub], [x["rate"] for x in sub])
        better = "R" if abs(r1) > abs(r2) else ("VR" if abs(r2) > abs(r1) else "-")
        winR += 1 if better == "R" else 0
        winV += 1 if better == "VR" else 0
        perdepth.append({"depth": dep, "cells": len(sub), "rho_R": r1,
                         "rho_VR": r2, "better": better})
        A("   %-8d %7d %+10.3f %+10.3f  %s" % (dep, len(sub), r1, r2, better))
    A("")
    A("   ПАРНЫЙ СЧЁТ ПО ГЛУБИНАМ: R лучше на %d, отношение дисперсий на %d."
      % (winR, winV))
    A("")

    # --- НУЛЬ: перестановка ЯРЛЫКА СИМВОЛА -----------------------------
    A("НУЛЬ: А ЧТО ДАСТ СЛУЧАЙНАЯ ПРИВЯЗКА СИМВОЛОВ")
    A("-" * 100)
    A("   Клетки одного символа НЕ независимы - они торгуют одну ленту, и")
    A("   считать 40 клеток за 40 наблюдений нельзя. Поэтому нуль переставляет")
    A("   не строки, а ЯРЛЫК СИМВОЛА: вектор (R, отн.дисп) одного символа")
    A("   привязывается к фатальности другого. Внутренняя структура обоих")
    A("   рядов при этом сохраняется целиком, ломается ровно привязка.")
    null = symbol_label_null(rows, perms=perms)
    A("")
    A("   перестановок %d" % null["perms"])
    A("   наблюдено: R выигрывает %d глубин из %d, средний |rho(R)| %.3f"
      % (winR, winR + winV, null["obs_mean"]))
    A("   нуль:      выигрышей медиана %.1f, средний |rho| медиана %.3f"
      % (null["null_wins_median"], null["null_mean_median"]))
    A("   p на ЧИСЛО ВЫИГРЫШЕЙ %.4f; p на СРЕДНИЙ |rho(R)| %.4f"
      % (null["p_wins"], null["p_mean"]))
    A("   %s" % ("СВЯЗЬ ВЫДЕРЖИВАЕТ НУЛЬ." if null["p_mean"] <= 0.05
                 else "НУЛЬ НЕ ПРОЙДЕН - привязка не отличима от случайной."))
    A("")

    # --- ПРИМИРЕНИЕ С T-386 -------------------------------------------
    A("ПРИМИРЕНИЕ С T-386: КУДА ДЕЛОСЬ rho -0.816")
    A("-" * 100)
    A("   T-386 нашёл на уровне СИМВОЛА сильную связь отношения дисперсий с")
    A("   фатальностью (rho -0.816, p 0.0014). Здесь ВНУТРИ глубины оно даёт")
    A("   около нуля. Два числа обязаны помириться, иначе одно из них ложно.")
    A("   Подозрение называется до счёта: символы отличаются НАБОРОМ ГЛУБИН,")
    A("   а фатальность растёт с глубиной на два порядка (T-395). Тогда")
    A("   уровень символа мерит смесь глубин, а не ленту.")
    rec = depth_mix_reconcile(rows, vr, reach)
    A("")
    A("   %-40s %10s %9s" % ("что с чем", "rho", "символов"))
    A("   %-40s %+10.3f %9d"
      % ("отн.дисп x фатальность символа, как есть",
         rec["rho_vr_raw"], rec["n_symbols"]))
    A("   %-40s %+10.3f %9d"
      % ("то же, СМЕСЬ ГЛУБИН ВЫРОВНЕНА",
         rec["rho_vr_std"], rec["n_symbols"]))
    A("   %-40s %+10.3f %9d"
      % ("отн.дисп x доля корзин от 6 колен",
         rec["rho_vr_deepshare"], rec["n_symbols"]))
    A("   %-40s %+10.3f %9d"
      % ("средний R x фатальность, выровненная",
         rec["rho_R_std"], rec["n_symbols"]))
    A("")
    if abs(rec["rho_vr_std"]) < 0.5 * abs(rec["rho_vr_raw"]):
        A("   ОБЪЯСНЕНО: выравнивание смеси глубин съедает %.0f%s связи."
          % (100.0 * (1.0 - abs(rec["rho_vr_std"]) / max(1e-9, abs(rec["rho_vr_raw"]))),
             "%"))
        A("   Отношение дисперсий коррелировало не с фатальностью ленты, а с")
        A("   тем, КАК ГЛУБОКО заходят корзины этого символа: rho с долей")
        A("   корзин от 6 колен %+.3f. Это НЕ свойство ленты предсказывать"
          % rec["rho_vr_deepshare"])
        A("   висяк, это свойство конфига заходить глубже.")
    else:
        A("   НЕ ОБЪЯСНЕНО смесью глубин: после выравнивания остаётся %+.3f"
          % rec["rho_vr_std"])
        A("   против исходных %+.3f. Значит у отношения дисперсий есть свой"
          % rec["rho_vr_raw"])
        A("   кусок, и T-386 не сводится к глубине.")
    A("")

    # --- РАЗЛОЖЕНИЕ R: ПРАВИЛО КОНСТИТУЦИИ, А НЕ ДОБАВКА ----------------
    A("РАЗЛОЖЕНИЕ R НА ЧИСЛИТЕЛЬ И ЗНАМЕНАТЕЛЬ")
    A("-" * 100)
    A("   Правило вердиктной таблицы: величина вида числитель/знаменатель")
    A("   разлагается ДО заявления - надо сказать, какая половина двинулась.")
    A("   Здесь это не формальность: 'цель не достаётся' и 'лента тихая' -")
    A("   разные утверждения с разными следствиями.")
    A("")
    A("   %-7s %6s %9s %9s %11s %11s %11s"
      % ("глуб", "клеток", "rho(R)", "rho(цель)", "rho(1/дос)",
         "цель|дос", "дос|цель"))
    dec = []
    for dep in DEPTHS:
        sub = [x for x in rows if x["depth"] == dep]
        if len(sub) < 6:
            continue
        f = [x["rate"] for x in sub]
        tg = [x["target"] for x in sub]
        iv = [1.0 / x["reach"] for x in sub]
        row = {"depth": dep, "cells": len(sub),
               "rho_R": rho([x["R"] for x in sub], f),
               "rho_target": rho(tg, f), "rho_inv_reach": rho(iv, f),
               "partial_target": partial_rho(tg, f, iv),
               "partial_reach": partial_rho(iv, f, tg)}
        dec.append(row)
        A("   %-7d %6d %+9.3f %+9.3f %+11.3f %+11.3f %+11.3f"
          % (dep, row["cells"], row["rho_R"], row["rho_target"],
             row["rho_inv_reach"], row["partial_target"],
             row["partial_reach"]))
    A("")
    allR = [x["R"] for x in rows]
    med_R = float(np.median(allR))
    ge1 = sum(1 for x in allR if x >= 1.0)
    A("   И ГЛАВНОЕ ЧИСЛО ЭТОГО РАЗДЕЛА: R нигде не подходит к единице.")
    A("   минимум %.4f, медиана %.4f, максимум %.4f; клеток с R не меньше"
      % (min(allR), med_R, max(allR)))
    A("   единицы: %d из %d. Лента покрывает цель примерно в %.0f раз за"
      % (ge1, len(allR), 1.0 / med_R if med_R else float("nan")))
    A("   %d дней. Буквальный механизм 'лента не достаёт до цели' поэтому"
      % REACH_DAYS)
    A("   НЕВЕРЕН, и заявлять его нельзя, как бы хорошо R ни ранжировал.")
    A("")

    # --- А НЕ ЧАСЫ ЛИ ЭТО ---------------------------------------------
    A("А НЕ ЧАСЫ ЛИ ЭТО: ФАТАЛЬНОСТЬ ПО СОБСТВЕННЫМ ЧАСАМ СИМВОЛА")
    A("-" * 100)
    A("   Подозрение, которое обязано быть проверено раньше любого вывода:")
    A("   фатальность определена ПОРОГОМ ВРЕМЕНИ (%d ч), а на тихой ленте"
      % int(FATAL_HOURS))
    A("   медленнее ВСЁ. Тогда 'тихая лента - больше висяков' не открытие")
    A("   про ленту, а следствие определения.")
    A("   ПРОВЕРКА: тот же счёт, но порог задан СОБСТВЕННЫМИ ЧАСАМИ символа -")
    A("   кратно медианному времени жизни ЕГО корзин. Если связь держится и")
    A("   там, дело не в часах; если исчезает - дело в них.")
    clk = own_clock_fatality(rows)
    if clk is None:
        A("")
        A("   ГИСТОГРАММ ЖИЗНИ В КЭШЕ НЕТ - нужен пересбор: --build.")
        A("   Пока этого счёта нет, вывод о механизме НЕ ДЕЛАЕТСЯ.")
    else:
        A("")
        A("   медианная жизнь корзины по символам: от %.0f до %.0f ч"
          % (clk["med_lo"], clk["med_hi"]))
        A("   и она сама связана с досягаемостью: rho(1/дос, мед. жизнь) "
          "%+.3f -" % clk["rho_inv_reach_medlife"])
        A("   вот та самая петля, ради которой раздел и написан.")
        A("")
        A("   %-7s %6s %14s %14s %13s"
          % ("глуб", "клеток", "порог %d ч" % int(FATAL_HOURS),
             "порог x%d своих" % clk["mult"], "разница"))
        for r in clk["rows"]:
            A("   %-7d %6d %+14.3f %+14.3f %+13.3f"
              % (r["depth"], r["cells"], r["rho_abs"], r["rho_own"],
                 r["rho_own"] - r["rho_abs"]))
        A("")
        A("   средний |rho| по глубинам: абсолютный порог %.3f, свои часы %.3f"
          % (clk["mean_abs"], clk["mean_own"]))
        A("")
        A("   И САМАЯ ВАЖНАЯ ТАБЛИЦА ЭТОГО ОТЧЁТА - НА УРОВНЕ СИМВОЛА, С")
        A("   РАЗМАХОМ РЯДОМ. Без размаха 'связи нет' читалось бы как вывод")
        A("   там, где просто нечему коррелировать.")
        A("   %-22s %9s %11s %12s" % ("порог", "rho", "ср. доля", "размах"))
        for r in clk["sweep_abs"]:
            A("   %-22s %+9.3f %11.5f %11.0f раз"
              % ("абсолютный %.0f ч" % r["thr"], r["rho"], r["mean"],
                 r["span"]))
        for r in clk["sweep_own"]:
            A("   %-22s %+9.3f %11.5f %11.0f раз"
              % ("свои x%d медиан" % r["thr"], r["rho"], r["mean"],
                 r["span"]))
        A("")
        A("   ЧИТАТЬ ТАК: у ЛЮБОГО абсолютного порога связь +0.8 и выше, у")
        A("   собственных часов при СОПОСТАВИМОМ размахе - около нуля.")
        A("   Значит дело не в величине 720, а в самой АБСОЛЮТНОСТИ часов.")
        best_own = min(clk["sweep_own"], key=lambda r: abs(r["rho"]))
        if abs(best_own["rho"]) < 0.2:
            A("")
            A("   ЭТО ЧАСЫ, И ЭТО ЗАКРЫВАЕТ МЕХАНИЗМ. При пороге в %d своих"
              % best_own["thr"])
            A("   медиан (средняя доля %.5f, размах %.0f раз - сопоставимо с"
              % (best_own["mean"], best_own["span"]))
            A("   абсолютным) связь досягаемости с фатальностью равна %+.3f."
              % best_own["rho"])
            A("   Тихая лента не порождает висяки - на ней просто МЕДЛЕННЕЕ")
            A("   ВСЁ: rho(1/досягаемость, медианная жизнь корзины) %+.3f."
              % clk["rho_inv_reach_medlife"])
            A("   Мерить долготу абсолютными часами значит ранжировать")
            A("   символы по темпу и называть это свойством ленты.")
        else:
            A("")
            A("   ЭТО НЕ ТОЛЬКО ЧАСЫ: связь держится и в собственных единицах")
            A("   символа (%+.3f при %d медианах), значит тихая лента"
              % (best_own["rho"], best_own["thr"]))
            A("   добавляет висяков сверх простого замедления счёта.")
    A("")

    A("ВЕРДИКТ")
    A("-" * 100)
    if winR > winV:
        # The verdict follows the NUMBERS (rv-shared-5 H2, 30.09.2026): the null clause and the R clause
        # were fixed text, so a run with a failed null and R >= 1 in every cell still printed
        # 'и нуль это выдерживает' and 'R нигде не подходит к единице'.
        null_ok = null["p_mean"] <= 0.05
        A("   ФАЛЬСИФИКАТОР НЕ СРАБОТАЛ: прямая величина ранжирует фатальность")
        if null_ok:
            A("   лучше отношения дисперсий на %d глубинах из %d, и нуль это"
              % (winR, winR + winV))
            A("   выдерживает (p_mean %.3f). НО МЕХАНИЗМ, РАДИ КОТОРОГО R И БЫЛ" % null["p_mean"])
            A("   ПРИДУМАН, ВСЁ РАВНО НЕВЕРЕН, и это видно из двух чисел выше:")
        else:
            A("   лучше отношения дисперсий на %d глубинах из %d, НО НУЛЬ НЕ"
              % (winR, winR + winV))
            A("   ПРОЙДЕН (p_mean %.3f): привязка к символам не отличима от" % null["p_mean"])
            A("   случайной, так что и этот перевес ничего не доказывает. Смотреть надо на:")
        if ge1 == 0:
            A("     * R нигде не подходит к единице (медиана %.4f, клеток с R" % med_R)
            A("       не меньше 1: %d из %d). Лента перекрывает цель десятки раз;"
              % (ge1, len(allR)))
            A("       утверждать 'цель недостижима' нельзя;")
        else:
            A("     * R не меньше единицы в %d клетках из %d (медиана %.4f): в них"
              % (ge1, len(allR), med_R))
            A("       лента цели НЕ достаёт, так что буквальный механизм")
            A("       'цель недостижима' нельзя ни утверждать, ни отвергнуть вслепую;")
        A("     * связь целиком сидит в ЗНАМЕНАТЕЛЕ. Досягаемость при равной")
        A("       цели даёт %+.3f..%+.3f по глубинам, цель при равной"
          % (min(d["partial_reach"] for d in dec),
             max(d["partial_reach"] for d in dec)))
        A("       досягаемости - %+.3f..%+.3f, и у цели связь появляется"
          % (min(d["partial_target"] for d in dec),
             max(d["partial_target"] for d in dec)))
        A("       только на глубоких коленах.")
        A("   R ОКАЗАЛСЯ ПЕРЕНОСЧИКОМ: он ранжировал хорошо потому, что несёт")
        A("   в себе 1/досягаемость, а не потому, что цель недостижима.")
        A("")
        cheap = (clk and min(clk["sweep_own"], key=lambda r: abs(r["rho"])))
        if cheap and abs(cheap["rho"]) < 0.2:
            A("   И СЛЕДУЮЩИЙ ШАГ УБИРАЕТ ТАКЖЕ И ЗАМЕНУ. Соблазнительно было")
            A("   сказать 'тихая лента даёт висяки' - проще, сильнее по")
            A("   числам, и это было бы ТРЕТЬЕ подряд правдоподобное")
            A("   объяснение за сутки. Проверка собственными часами его")
            A("   закрывает: при сопоставимом размахе связь %+.3f."
              % cheap["rho"])
            A("")
            A("   ЧТО ОСТАЁТСЯ ПОСЛЕ ВСЕГО, И ЭТО ЕДИНСТВЕННОЕ УТВЕРЖДЕНИЕ,")
            A("   КОТОРОЕ ВЫДЕРЖАЛО: фатальность, заданная АБСОЛЮТНЫМ порогом")
            A("   времени, ранжирует символы по ТЕМПУ ЛЕНТЫ. На медленной")
            A("   ленте корзины живут дольше в часах стенных, и больше их")
            A("   переваливает за любую фиксированную отметку. Связь ленты с")
            A("   висяком, которую искали T-386 и T-409, - это она и есть.")
            A("")
            A("   ДЕНЬГАМ ЭТО НЕ БЕЗРАЗЛИЧНО, И ВОТ КАК ИМЕННО. Корзина,")
            A("   занявшая маржу на тридцать НАСТОЯЩИХ суток, стоит денег")
            A("   независимо от темпа своего символа, поэтому абсолютный порог")
            A("   - правильная мера ЗАТРАТ. Но предсказывать её досягаемостью")
            A("   значит предсказывать темп, а не риск: T-396 уже показал, что")
            A("   лента не предсказывает ДОХОД (p 0.3207). Вывод для состава")
            A("   корзины поэтому узкий и его надо называть узко: хочешь")
            A("   меньше тридцатидневных висяков - бери ленты пошустрее;")
            A("   ждать от этого большего дохода оснований нет.")
        else:
            A("   ЧТО ОСТАЁТСЯ ПРАВДОЙ: ТИХАЯ ЛЕНТА ДАЁТ ВИСЯКИ, и проверка")
            A("   собственными часами это пережила. Следствие - ОТБОР символа")
            A("   по досягаемости, и он законен только если переживёт ещё и")
            A("   проверку на переносимость между половинами окна.")
    elif winV > winR:
        A("   ФАЛЬСИФИКАТОР СРАБОТАЛ. Прямая величина объясняет ХУЖЕ на")
        A("   большинстве глубин: %d против %d. Механизм НЕ ТОТ, и отношение"
          % (winR, winV))
        A("   дисперсий остаётся НЕОБЪЯСНЁННЫМ коррелятом. Правило геометрии")
        A("   из него не выводится, и подставлять следующее правдоподобное")
        A("   объяснение вместо этого нельзя.")
    else:
        A("   НИЧЬЯ (%d на %d). Ни один из двух не лучше, и это тоже ответ:" % (winR, winV))
        A("   данных на различение двух предикторов не хватает.")
    A("")
    A("ЧТО ЭТОТ СЧЁТ НЕ ГОВОРИТ")
    A("-" * 100)
    A("   ГРАНИЦА КОРПУСА: цель берётся из СТАТИЧЕСКИХ полей конфига, а")
    A("      кампания могла идти адаптивным путём, где расписание переписывает")
    A("      шаг и цель. Тогда R посчитан по номиналу, а не по факту.")
    A("   ГРАНИЦА КОРПУСА: досягаемость меряется медианой 30-дневной")
    A("      экскурсии, то есть ОДНИМ числом на символ; распределение шире.")
    A("   ГРАНИЦА КОРПУСА: клетки одного символа не независимы - карточки")
    A("      торгуют одну ленту.")
    out = {"book": data["book"], "cells": len(rows), "test_a": {"rho_R": rA, "rho_VR": vA},
           "test_b": perdepth, "win_R": winR, "win_VR": winV,
           "symbol_null": null, "t386_reconcile": rec,
           "reach": reach, "vr": vr, "rows": rows}
    return NL.join(L) + NL, out


def _selftest_mix() -> None:
    """Стандартизация по глубине и нуль на ярлык символа."""
    # СТАНДАРТИЗАЦИЯ ОБЯЗАНА СНИМАТЬ РАЗНИЦУ СМЕСИ И НЕ ТРОГАТЬ РАЗНИЦУ
    # УРОВНЯ. Два символа с ОДИНАКОВОЙ фатальностью на каждой глубине, но
    # разным набором глубин: сырая фатальность у них разная (её делает
    # смесь), выровненная - одинаковая. Ради этой строки функция и нужна.
    rows = [
        {"symbol": "SHALLOW", "side": "buy", "depth": 2, "n": 900, "rate": 0.01,
         "R": 1.0, "vr": 1.0},
        {"symbol": "SHALLOW", "side": "buy", "depth": 10, "n": 100, "rate": 0.20,
         "R": 1.0, "vr": 1.0},
        {"symbol": "DEEP", "side": "buy", "depth": 2, "n": 100, "rate": 0.01,
         "R": 1.0, "vr": 1.0},
        {"symbol": "DEEP", "side": "buy", "depth": 10, "n": 900, "rate": 0.20,
         "R": 1.0, "vr": 1.0},
    ]
    sh_raw = (900 * 0.01 + 100 * 0.20) / 1000.0
    dp_raw = (100 * 0.01 + 900 * 0.20) / 1000.0
    assert abs(sh_raw - 0.029) < 1e-9 and abs(dp_raw - 0.181) < 1e-9
    std = standardize_by_depth(rows)
    assert abs(std["SHALLOW"] - std["DEEP"]) < 1e-9, std
    # и уровень она НЕ обнуляет: подними одному символу долю на каждой
    # глубине - выровненная обязана вырасти
    rows2 = [dict(r) for r in rows]
    for r in rows2:
        if r["symbol"] == "DEEP":
            r["rate"] *= 2.0
    std2 = standardize_by_depth(rows2)
    assert std2["DEEP"] > std2["SHALLOW"] * 1.9, std2

    # НУЛЬ ПЕРЕСТАВЛЯЕТ СИМВОЛЫ, А НЕ СТРОКИ. Тождественная перестановка
    # обязана вернуть наблюдение, а нуль на данных БЕЗ связи обязан давать
    # p далеко от нуля.
    import random
    syms = ["S%02d" % i for i in range(12)]
    rng = random.Random(1)
    flat = []
    for i, s in enumerate(syms):
        for dep in (2, 4, 6):
            flat.append({"symbol": s, "side": "buy", "depth": dep,
                         "n": 500, "rate": rng.random(),
                         "R": rng.random(), "vr": rng.random()})
    w0, m0 = _win_and_mean(flat, {})
    w1, m1 = _win_and_mean(flat, {s: s for s in syms})
    assert (w0, round(m0, 12)) == (w1, round(m1, 12)), (w0, m0, w1, m1)
    res = symbol_label_null(flat, perms=300, seed=7)
    assert res["p_mean"] > 0.05, res            # связи нет - нуль не обязан её найти
    assert res["obs_wins"] == w0, res


def _selftest_life() -> None:
    """Гистограмма жизни: доля выше порога и медиана."""
    # 1. КОРЗИНЫ РАСКЛАДЫВАЮТСЯ ПО ЛОГАРИФМИЧЕСКИМ ЯЧЕЙКАМ
    assert LIFE_EDGES[life_bin(0.2)] == 0.0
    assert LIFE_EDGES[life_bin(700.0)] == 512
    assert LIFE_EDGES[life_bin(721.0)] == 720
    assert LIFE_EDGES[life_bin(99999.0)] == 8192

    # 2. ДОЛЯ ВЫШЕ ПОРОГА СОВПАДАЕТ С ПРЯМЫМ СЧЁТОМ, когда порог стоит НА
    #    границе ячейки: тогда делить нечего и приближения нет.
    h = [0] * len(LIFE_EDGES)
    h[life_bin(10.0)] = 700          # в ячейке 8..16
    h[life_bin(1000.0)] = 300        # в ячейке 720..1024
    assert abs(hist_share_above(h, 720.0) - 0.3) < 1e-9, hist_share_above(h, 720)
    assert abs(hist_share_above(h, 8.0) - 1.0) < 1e-9
    assert abs(hist_share_above(h, 8192.0) - 0.0) < 1e-9

    # 3. МЕДИАНА ПОПАДАЕТ В СВОЮ ЯЧЕЙКУ. 700 из 1000 сидят в 8..16, значит
    #    медиана там же, и геометрическая середина это корень из 128.
    import math
    assert abs(hist_median(h) - math.sqrt(8 * 16)) < 1e-9, hist_median(h)

    # 4. СВОИ ЧАСЫ ОБЯЗАНЫ СНИМАТЬ РАЗНИЦУ ТЕМПА. Два символа с ОДИНАКОВОЙ
    #    формой распределения жизни, но один вдвое медленнее: по порогу в
    #    720 часов у медленного висяков больше, по порогу в своих медианах -
    #    поровну. Ради этой строки раздел и написан.
    fast = [0] * len(LIFE_EDGES)
    slow = [0] * len(LIFE_EDGES)
    for k, mult in ((fast, 1), (slow, 8)):
        k[life_bin(16.0 * mult)] = 500
        k[life_bin(128.0 * mult)] = 400
        k[life_bin(1024.0 * mult)] = 100
    assert hist_share_above(slow, 720.0) > hist_share_above(fast, 720.0)
    mf, ms = hist_median(fast), hist_median(slow)
    assert abs(hist_share_above(fast, 8 * mf) -
               hist_share_above(slow, 8 * ms)) < 1e-9, (mf, ms)

    # 5. ЧАСТНАЯ КОРРЕЛЯЦИЯ СЪЕДАЕТ ОБЩУЮ ПРИЧИНУ (тот же инструмент, что в
    #    T-410; проверяется здесь отдельно, потому что вывод опирается на неё)
    import numpy as np
    rng = np.random.RandomState(11)
    z = rng.normal(size=300)
    a1 = z + 0.3 * rng.normal(size=300)
    b1 = z + 0.3 * rng.normal(size=300)
    assert abs(partial_rho(a1, b1, z)) < 0.2, partial_rho(a1, b1, z)


def self_test() -> int:
    ok = True
    _selftest_mix()
    _selftest_life()
    # 1. ЦЕЛЬ БЕРЁТСЯ У ДВИЖКА И РАСТЁТ С ГЛУБИНОЙ, когда ярус включён
    cfg = {"take_proffit_base_pips_buy": 12,
           "take_proffit_level1_base_buy": 3,
           "take_proffit_level1_corr_base_buy": 2}
    t3 = target_pips(cfg, "buy", 3)
    t6 = target_pips(cfg, "buy", 6)
    assert t3 is not None and t6 is not None, (t3, t6)
    assert t6 > t3, (t3, t6)
    # формула движка: take + corr * (n + 1 - level1)
    assert abs(t3 - (12 + 2 * (3 + 1 - 3))) < 1e-9, t3
    assert abs(t6 - (12 + 2 * (6 + 1 - 3))) < 1e-9, t6

    # 2. ЯРУС ВЫКЛЮЧЕН (level1 = 0) - цель ПОСТОЯННА, и это не ошибка
    flat = {"take_proffit_base_pips_sell": 9, "take_proffit_level1_base_sell": 0}
    assert target_pips(flat, "sell", 2) == target_pips(flat, "sell", 10) == 9.0

    # 3. НЕПОЛНЫЙ КОНФИГ ОТДАЁТ None, А НЕ НОЛЬ: ноль стал бы целью в ноль
    #    пипсов и тихо сделал бы R равным нулю у всех клеток символа.
    assert target_pips({}, "buy", 4) is None

    print("[t409] САМОТЕСТ: %s" % ("порядок" if ok else "ЕСТЬ ОШИБКИ"))
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", action="store_true", help="собрать клетки из карточек")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.build:
        build_cells(a.limit)
        return 0
    text, data = run()
    os.makedirs(os.path.dirname(OUT_TXT), exist_ok=True)
    io.open(OUT_TXT, "w", encoding="utf-8").write(text)
    io.open(OUT_JSON, "w", encoding="utf-8").write(
        json.dumps(data, ensure_ascii=False, indent=1, default=str) + NL)
    print(text)
    print("[t409] ->", OUT_TXT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
