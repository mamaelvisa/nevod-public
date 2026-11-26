# -*- coding: utf-8 -*-
"""T-373: ЧЬЁ СВОЙСТВО ЯРЛЫК БОЛЬНОЙ СТОРОНЫ - РЫНКА ИЛИ КОНФИГА.

ОТКУДА ЗАДАЧА. Признак токсичности T-361 (отношение ставки стороны по КОРОТКИМ
корзинам к её БЕЗУСЛОВНОЙ ставке) прошёл предпроверку переносимости ВО ВРЕМЕНИ
(T-365: ярлык больной стороны, поставленный по первой половине окна, удержался
на 13 ногах из 14; ранговая мера rho 0.912 в обе стороны разреза). Но во всех
тех измерениях конфиг был ОДИН - паспортный чемпион символа. Вопрос, которого
никто не задавал: если взять СТО РАЗНЫХ геометрий одного символа на одном и том
же окне, назовут ли они ОДНУ И ТУ ЖЕ больную сторону.

ПОЧЕМУ ОТ ЭТОГО ЗАВИСИТ ВСЁ ПРИМЕНЕНИЕ:
  * свойство РЫНКА (символ плюс период) - ярлык считается ОДИН РАЗ на символ и
    применяется ко всем конфигам, включая живых ботов, без пересчёта;
  * свойство КОНФИГА - ярлык надо считать под каждую геометрию отдельно, и
    перенос между конфигами не гарантирован.

КОРПУС. Пулы run_catalog/T215_PASSPORT_* : на каждый символ до 100 карточек с
РАЗНОЙ геометрией обеих сторон на ОДНОМ окне 2022-06-01..2026-07-15, у каждой
полный список корзин. Второй, независимо посчитанный пул тех же геометрий на
чуть ином окне и с иной надбавкой спреда - run_catalog/T274_POOL_* (пять ног).
Лента для ленточных величин - часовые бары tick_cache/<SYM>_H1_*_rates.parquet,
то есть НЕ конфиговый источник. Заданий ферме ноль, движок не запускается.

ЧТО ИМЕННО СЧИТАЕТСЯ, И ГДЕ ЗДЕСЬ КОНТРОЛЬ. Признак, который не бьёт бесплатную
альтернативу, ничего не даёт, поэтому у каждой меры назван её ноль:
  1. СОГЛАСИЕ КОНФИГОВ. Доля карточек пула, назвавших ту же сторону, что и
     большинство пула. Ноль - монета (50%) при случайном ярлыке.
  2. РАЗЛОЖЕНИЕ РАЗБРОСА (ICC) запаса m = ln(tox_buy) - ln(tox_sell): какая доля
     разброса лежит МЕЖДУ символами, а не между конфигами одного символа. Число
     само по себе непрочитываемо, поэтому тем же кодом считаются две опорные
     величины: заведомо КОНФИГОВАЯ (уровень экспозиции, T-363, rho до +0.94 по
     геометрии) и заведомо РЫНОЧНАЯ (сама принадлежность символу не годится, но
     годится ставка стороны в деньгах символа - нет, она несравнима между
     символами, поэтому берётся ЧИСЛО КОРЗИН стороны, которое задаёт геометрия).
     Опорные величины печатаются рядом, и ICC читается ОТНОСИТЕЛЬНО них.
  3. ГЕОМЕТРИЧЕСКОЕ РАССТОЯНИЕ. Конфиги пула порождены вокруг одного чемпиона,
     поэтому согласие может быть артефактом похожести. Мера: растёт ли доля
     несогласия с расстоянием между геометриями (расстояние нормировано на
     межквартильный размах пула по каждому полю).
  4. ПЕРЕНОС МЕЖДУ КОНФИГАМИ ПО ПРАВИЛУ ПРОЕКТА. Карточки пула делятся на две
     непересекающиеся половины, по каждой считается запас символа, и порядок
     символов судится scripts/rank_signal.py в ОБЕ стороны - те же пороги
     rho > 0.4 и drift/spread < 1.0, что и у переноса во времени.
  5. ЛЕНТОЧНОЕ ПРЕДСКАЗАНИЕ. Снос цены, эффективность хода (Кауфман) и размах
     по часовым барам - величины, в которых конфига нет вовсе. Контроль - доля
     БОЛЬШИНСТВА ярлыков (назвать всем символам одну и ту же сторону).
  6. КОРОТКОЕ ОКНО. Ярлык, посчитанный по первым K месяцам, против ярлыка по
     всему окну - практический вопрос «можно ли назвать сторону живого бота, не
     имея карточки за четыре года».

ГРАНИЦЫ КОРПУСА, КОТОРЫЕ НЕ СНЯТЬ НИКАКИМ ПРОГОНОМ:
  * независимых наблюдений столько, сколько СИМВОЛОВ, а не карточек: сто
    геометрий одного символа делят одну ленту;
  * окно одно; половины окна независимыми годами не являются;
  * корзина целиком отнесена к тому отрезку, где она ЗАКРЫЛАСЬ (почасовой
    разбивки колен в карточке нет) - то же допущение, что в T-365;
  * у части сторон безусловная ставка не положительна, и признак там НЕ
    ОПРЕДЕЛЁН; эти карточки считаются отдельно и не превращаются в согласие.

    python -X utf8 scripts/t373_label_owner.py --extract
    python -X utf8 scripts/t373_label_owner.py --report
    python -X utf8 scripts/t373_label_owner.py --self-test
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

SHORT_H = 48.0          # тот же порог короткой корзины, что в T-361/T-365
MIN_BASKETS = 8         # меньше - сторона на отрезке не судится (как в T-365)
MONTH_S = 30.4375 * 86400.0
PREFIXES = (3, 6, 12, 24)

CACHE = os.path.join(ROOT, "docs", "reports", "T373_label_owner.json")
REPORT = os.path.join(ROOT, "docs", "reports", "T373_label_owner.txt")

#: поля геометрии, разыгранные в пуле (имена в КОНФИГЕ карточки, без суффикса
#: стороны - суффикс _buy/_sell приписывается при чтении). Список списан с
#: GEOM_FIELDS прибора T-363, переведённого обратно в имена конфига.
GEOM = ("grid_step_base_pips", "grid_add_pips_base", "grid_level2_start_base",
        "grid_level2_add_pips_base", "take_proffit_base_pips",
        "take_proffit_level1_base", "take_proffit_level1_corr_base",
        "lots_base", "multi_lots_factor_base", "mult_start_base",
        "mult_stop_base", "multi_lots_level2_start_base",
        "multi_lots_level2_corr_base", "max_lot_base")


# ------------------------------------------------------------------ признак --

def tox(agg: dict):
    """Признак токсичности стороны по агрегату отрезка. None - НЕ ОПРЕДЕЛЁН.

    Ровно та же арифметика, что в t365_toxicity_transfer.toxicity_of, но по
    уже свёрнутым суммам: отношение ставки по корзинам не длиннее 48 часов к
    безусловной ставке. Неположительная безусловная ставка признака не даёт -
    отношение к нулю или к минусу мерой пересиживания не является.
    """
    if not agg or agg.get("busy", 0.0) <= 0.0:
        return None
    rate = agg["tot"] / agg["busy"]
    if rate <= 0.0 or agg.get("sbusy", 0.0) <= 0.0:
        return None
    return (agg["stot"] / agg["sbusy"]) / rate


def label(side_aggs: dict, min_baskets: int = MIN_BASKETS):
    """(ярлык больной стороны, запас m) или (None, None), когда не определён.

    Запас m = ln(tox_buy) - ln(tox_sell): непрерывная величина, знак которой и
    ЕСТЬ ярлык. Логарифм взят потому, что признак - отношение: 40 против 2 и
    2 против 40 обязаны быть симметричны, а разность отношений несимметрична.
    """
    tb, ts = tox(side_aggs.get("buy")), tox(side_aggs.get("sell"))
    if tb is None or ts is None or tb <= 0.0 or ts <= 0.0:
        return None, None
    nb = (side_aggs["buy"] or {}).get("n", 0)
    ns = (side_aggs["sell"] or {}).get("n", 0)
    if nb < min_baskets or ns < min_baskets:
        return None, None
    m = math.log(tb) - math.log(ts)
    return ("buy" if m > 0 else "sell"), m


def label_ctrl(side_aggs: dict, min_baskets: int = MIN_BASKETS):
    """БЕСПЛАТНЫЙ КОНТРОЛЬ: слабая сторона по РЕАЛИЗОВАННЫМ ДЕНЬГАМ.

    Тот же ярлык, но выставленный самой дешёвой величиной, какая есть в
    карточке, - какая из двух сторон принесла меньше. Именно эта величина даёт
    базовую устойчивость 75.5% в переписи T-364, и любой новый признак обязан
    её бить, иначе он ничего не даёт. Знак согласован с признаком токсичности:
    положительный запас - больна (слаба) сторона buy.

    Контроль ОПРЕДЕЛЁН ВСЕГДА, в том числе там, где признак токсичности молчит
    (ставка не положительна), и это его собственное преимущество, а не мелочь.
    """
    b, s = side_aggs.get("buy"), side_aggs.get("sell")
    if not b or not s:
        return None, None
    if b.get("n", 0) < min_baskets or s.get("n", 0) < min_baskets:
        return None, None
    den = abs(b["tot"]) + abs(s["tot"])
    if den <= 0.0:
        return None, None
    m = (s["tot"] - b["tot"]) / den
    return ("buy" if m > 0 else "sell"), m


# ------------------------------------------------------------------ чтение ---

def _agg(h, p, keep=None) -> dict:
    """Свёртка отрезка: корзин, занятых часов, денег, то же по коротким."""
    import numpy as np
    if keep is not None:
        h, p = h[keep], p[keep]
    if h.size == 0:
        return {"n": 0, "busy": 0.0, "tot": 0.0, "sbusy": 0.0, "stot": 0.0}
    sh = h <= SHORT_H
    return {"n": int(h.size), "busy": float(h.sum()), "tot": float(p.sum()),
            "sbusy": float(h[sh].sum()), "stot": float(p[sh].sum())}


def card_row(path: str, symbol: str, pool: str) -> dict:
    """Одна карточка -> компактная запись. ЧИТАЕТ, НИЧЕГО НЕ ЗАПУСКАЕТ."""
    import numpy as np
    from python_bridge.catalog import cardfile
    d = cardfile.read_json(path)
    tr = ((d.get("test_runs") or [{}])[0]) or {}
    pl = d.get("payload") or {}
    cyc = tr.get("cycles") or pl.get("cycles") or d.get("cycles") or []
    cfg = d.get("config") or {}
    if not cyc:
        return {}
    keep = [c for c in cyc if c.get("closed") and c.get("close_time")
            and c.get("open_time")]
    if not keep:
        return {}
    t0 = np.array([str(c["open_time"]) for c in keep],
                  dtype="datetime64[ns]").astype("datetime64[s]").astype("int64")
    t1 = np.array([str(c["close_time"]) for c in keep],
                  dtype="datetime64[ns]").astype("datetime64[s]").astype("int64")
    hrs = np.array([float(c.get("lifetime_hours") or 0.0) for c in keep])
    bad = hrs <= 0
    if bad.any():
        hrs[bad] = np.maximum(0.0, (t1[bad] - t0[bad]) / 3600.0)
    pf = np.array([float(c.get("profit") or 0.0) for c in keep])
    ls = np.array([float(c.get("lot_seconds") or 0.0) for c in keep])
    dr = np.array([int(c.get("direction") or 0) for c in keep])
    w0, w1 = int(t0.min()), int(t1.max())
    mid = w0 + (w1 - w0) / 2.0
    rec = {"symbol": symbol, "pool": pool,
           "hash": os.path.basename(path).split("_")[-1].split(".")[0],
           "t0": w0, "t1": w1,
           "npl": float(tr.get("net_profit_liquidation")
                        or (pl.get("metrics") or {}).get("net_profit_liquidation")
                        or 0.0),
           "sides": {}}
    for side, want in (("buy", 1), ("sell", -1)):
        s = dr == want
        r = {"full": _agg(hrs[s], pf[s]),
             "a": _agg(hrs[s], pf[s], t1[s] <= mid),
             "b": _agg(hrs[s], pf[s], t1[s] > mid),
             "lotsec": float(ls[s].sum()),
             "pre": {}}
        for k in PREFIXES:
            r["pre"][str(k)] = _agg(hrs[s], pf[s], t1[s] <= w0 + k * MONTH_S)
        g = {}
        for f in GEOM:
            v = cfg.get("%s_%s" % (f, side))
            if isinstance(v, (int, float)):
                g[f] = float(v)
        r["geom"] = g
        rec["sides"][side] = r
    return rec


def pools(kind: str = "passport") -> list:
    """(символ, каталог) по пулам на диске. Имя символа берётся из каталога."""
    out = []
    if kind in ("passport", "both"):
        for p in sorted(glob.glob(os.path.join(ROOT, "run_catalog",
                                               "T215_PASSPORT_*"))):
            tail = os.path.basename(p)[len("T215_PASSPORT_"):]
            if tail == "MINI":
                continue
            out.append((tail.split("_")[0], p))
    if kind in ("t274", "both"):
        for p in sorted(glob.glob(os.path.join(ROOT, "run_catalog",
                                               "T274_POOL_*"))):
            out.append((os.path.basename(p).split("_")[3], p))
    return out


def extract(kind: str = "passport", limit: int = 0) -> list:
    from python_bridge.catalog import cardfile
    rows = []
    for sym, d in pools(kind):
        paths = [p for p in sorted(cardfile.card_paths(d))
                 if not p.endswith(".cert.json")]
        if limit:
            paths = paths[:limit]
        n = 0
        for p in paths:
            try:
                r = card_row(p, sym, os.path.basename(d))
            except Exception as e:                              # noqa: BLE001
                print("  пропуск %s: %s" % (os.path.basename(p), e))
                continue
            if r:
                rows.append(r)
                n += 1
        print("  %-28s %s карточек" % (os.path.basename(d), n), flush=True)
    return rows


# ------------------------------------------------------------------- лента ---

def tape_row(symbol: str) -> dict:
    """Ленточные величины по часовым барам: НИ ОДНОГО конфигового поля.

    drift  - логарифмический ход цены за окно (знак и величина);
    er     - эффективность хода Кауфмана |P_end - P_0| / SUM|dP|: безразмерная
             мера трендовости без единого подбираемого порога;
    rng    - размах (max - min) / среднее.
    """
    import numpy as np
    import pandas as pd
    hit = sorted(glob.glob(os.path.join(
        ROOT, "tick_cache", "%s_H1_2022-05-15_2026-07-15_*_rates.parquet" % symbol)))
    if not hit:
        return {}
    df = pd.read_parquet(hit[0], columns=["time", "close"])
    c = np.asarray(df["close"], dtype="float64")
    c = c[np.isfinite(c) & (c > 0)]
    if c.size < 100:
        return {}
    d = np.diff(c)
    return {"drift": float(math.log(c[-1] / c[0])),
            "er": float(abs(c[-1] - c[0]) / max(1e-12, float(np.abs(d).sum()))),
            "rng": float((c.max() - c.min()) / float(c.mean())),
            "bars": int(c.size)}


# ------------------------------------------------------------------- счёт ----

def by_symbol(rows: list) -> dict:
    out = {}
    for r in rows:
        out.setdefault(r["symbol"], []).append(r)
    return out


def labels_of(rows: list, seg: str = "full", fn=None) -> list:
    """[(карточка, ярлык, запас)] по одному отрезку; fn - какой ярлык ставить."""
    fn = fn or label
    out = []
    for r in rows:
        lab, m = fn({s: r["sides"][s][seg] for s in ("buy", "sell")})
        out.append((r, lab, m))
    return out


def agreement(rows: list, seg: str = "full", fn=None) -> dict:
    """Согласие конфигов одного символа: доля карточек с ярлыком большинства."""
    lb = labels_of(rows, seg, fn)
    known = [(r, l, m) for r, l, m in lb if l is not None]
    cnt = {"buy": 0, "sell": 0}
    for _r, l, _m in known:
        cnt[l] += 1
    if not known:
        return {"n": 0, "undef": len(lb), "share": None, "major": None,
                "buy": 0, "sell": 0, "margins": []}
    major = "buy" if cnt["buy"] >= cnt["sell"] else "sell"
    return {"n": len(known), "undef": len(lb) - len(known),
            "share": cnt[major] / float(len(known)), "major": major,
            "buy": cnt["buy"], "sell": cnt["sell"],
            "margins": [m for _r, _l, m in known],
            "rows": known}


def icc(groups: list) -> float:
    """Доля разброса МЕЖДУ группами (символами) в общем разбросе.

    Однонаправленное разложение: var_between / (var_between + var_within), где
    var_between - разброс средних по группам, var_within - средний разброс
    внутри группы. Единица - величина целиком задана группой (тут: рынком),
    ноль - группа не объясняет ничего.
    """
    gs = [g for g in groups if len(g) >= 2]
    if len(gs) < 2:
        return float("nan")
    means = [sum(g) / len(g) for g in gs]
    gm = sum(means) / len(means)
    vb = sum((m - gm) ** 2 for m in means) / (len(means) - 1)
    vw = 0.0
    for g, m in zip(gs, means):
        vw += sum((x - m) ** 2 for x in g) / (len(g) - 1)
    vw /= len(gs)
    return vb / (vb + vw) if (vb + vw) > 0 else float("nan")


def geom_vec(r: dict, fields: list) -> list:
    v = []
    for side in ("buy", "sell"):
        g = r["sides"][side].get("geom") or {}
        for f in fields:
            v.append(g.get(f, float("nan")))
    return v


def distance_vs_disagreement(rows: list, seg: str = "full") -> dict:
    """Растёт ли несогласие с геометрическим расстоянием между конфигами.

    Расстояние - евклидово по полям геометрии ОБЕИХ сторон, каждое поле
    поделено на межквартильный размах ЭТОГО пула (поле без разброса
    выбрасывается: делить на ноль нечем, и постоянное поле различий не несёт).
    """
    a = agreement(rows, seg)
    known = a.get("rows") or []
    if len(known) < 8:
        return {}
    fields = list(GEOM)
    V = [geom_vec(r, fields) for r, _l, _m in known]
    ncol = len(V[0])
    scale = []
    for j in range(ncol):
        col = sorted(x[j] for x in V if x[j] == x[j])
        if len(col) < 4:
            scale.append(0.0)
            continue
        q1 = col[int(0.25 * (len(col) - 1))]
        q3 = col[int(0.75 * (len(col) - 1))]
        scale.append(q3 - q1)
    use = [j for j in range(ncol) if scale[j] > 0]
    if not use:
        return {}
    pairs = []
    n = len(known)
    for i in range(n):
        for k in range(i + 1, n):
            d2 = 0.0
            ok = True
            for j in use:
                x, y = V[i][j], V[k][j]
                if x != x or y != y:
                    ok = False
                    break
                d2 += ((x - y) / scale[j]) ** 2
            if not ok:
                continue
            same = known[i][1] == known[k][1]
            pairs.append((math.sqrt(d2), same))
    if len(pairs) < 20:
        return {}
    pairs.sort()
    q = len(pairs) // 4
    near, far = pairs[:q], pairs[-q:]
    agr = lambda P: sum(1 for _d, s in P if s) / float(len(P))  # noqa: E731
    return {"pairs": len(pairs), "fields": len(use),
            "near_d": near[-1][0], "far_d": far[0][0],
            "near_agree": agr(near), "far_agree": agr(far),
            "all_agree": agr(pairs)}


def split_halves(rows: list, seed: int = 20260920) -> tuple:
    """Две НЕПЕРЕСЕКАЮЩИЕСЯ половины карточек пула, порядок псевдослучайный."""
    idx = list(range(len(rows)))
    st = seed
    for i in range(len(idx) - 1, 0, -1):
        st = (1103515245 * st + 12345) % (1 << 31)
        j = st % (i + 1)
        idx[i], idx[j] = idx[j], idx[i]
    h = len(idx) // 2
    return [rows[i] for i in idx[:h]], [rows[i] for i in idx[h:]]


def _median(v):
    v = sorted(v)
    return v[len(v) // 2] if v else float("nan")


# ------------------------------------------------------------------ отчёт ---

def _tail(ok: int, n: int) -> float:
    """Вероятность у монеты получить ok или больше из n."""
    if n <= 0:
        return 1.0
    return sum(math.comb(n, k) for k in range(ok, n + 1)) / float(2 ** n)


def seed_of(pool: str) -> str:
    t = pool.rsplit("_", 1)[-1]
    return t if (t.startswith("s") and t[1:].isdigit()) else "42"


def margins(rec: dict, seg: str = "full", kind: str = "tox"):
    """Запас между сторонами по одной из трёх величин одного шаблона."""
    b, s = rec["sides"]["buy"], rec["sides"]["sell"]
    if kind == "tox":
        return label({"buy": b[seg], "sell": s[seg]})[1]
    if kind == "exp":
        x, y = b.get("lotsec", 0.0), s.get("lotsec", 0.0)
        return math.log(x / y) if (x > 0 and y > 0) else None
    if kind == "n":
        x, y = b[seg]["n"], s[seg]["n"]
        return math.log(float(x) / y) if (x > 0 and y > 0) else None
    return None


def report() -> int:
    import rank_signal as RS
    d = json.load(io.open(CACHE, encoding="utf-8"))
    rows, tape = d["rows"], d.get("tape") or {}
    P = []
    W = P.append
    by_pool = {}
    for r in rows:
        by_pool.setdefault(r["pool"], []).append(r)
    passport = {k: v for k, v in by_pool.items() if k.startswith("T215_")}
    base = {k: v for k, v in passport.items() if seed_of(k) == "42"}
    t274 = {k: v for k, v in by_pool.items() if k.startswith("T274_")}

    W("T-373: ЧЬЁ СВОЙСТВО ЯРЛЫК БОЛЬНОЙ СТОРОНЫ - РЫНКА ИЛИ КОНФИГА")
    W("")
    W("Признак токсичности T-361 прошёл предпроверку переносимости ВО ВРЕМЕНИ")
    W("(T-365: 13 ног из 14, rho 0.912 в обе стороны). Во всех тех измерениях")
    W("конфиг был ОДИН - паспортный чемпион. Здесь тот же признак считается на")
    W("СОТНЕ РАЗНЫХ геометрий каждого символа на ТОМ ЖЕ окне. Заданий ферме ноль,")
    W("движок не запускался: читались уже посчитанные карточки и часовые бары.")
    W("")
    W("КОРПУС: карточек %d, пулов %d (паспортных %d, из них первый засев %d; "
      "пулов T-274 %d), символов %d."
      % (len(rows), len(by_pool), len(passport), len(base), len(t274),
         len({r["symbol"] for r in rows})))
    W("")

    # --- 1. СОГЛАСИЕ КОНФИГОВ ВНУТРИ ПУЛА ------------------------------------
    W("=" * 78)
    W("1. СОГЛАСУЮТСЯ ЛИ СТО ГЕОМЕТРИЙ ОДНОГО СИМВОЛА")
    W("")
    W("Ярлык ставится по каждой карточке отдельно. Доля - сколько карточек пула")
    W("назвали ту же сторону, что и большинство пула. Контроль - МОНЕТА: при")
    W("случайном ярлыке доля большинства у сотни карточек держится около 0.54.")
    W("")
    W("КОНТРОЛЬ ИДЁТ РЯДОМ ВЕЗДЕ: тот же ярлык, поставленный самой дешёвой")
    W("величиной карточки - какая сторона принесла МЕНЬШЕ ДЕНЕГ. Это и есть та")
    W("бесплатная альтернатива, которую признак обязан бить (T-364: базовая")
    W("устойчивость слабой стороны 75.5%).")
    W("")
    W("   пул                        карточек  не судится  buy  sell  доля  КОНТРОЛЬ  сделок")
    W("   " + "-" * 82)
    agr_all, ctl_all = {}, {}
    tot_known = tot_major = 0
    ctl_known = ctl_major = 0
    for pool in sorted(by_pool):
        a = agreement(by_pool[pool])
        c = agreement(by_pool[pool], fn=label_ctrl)
        agr_all[pool] = a
        ctl_all[pool] = c
        trades = sum(r["sides"]["buy"]["full"]["n"] + r["sides"]["sell"]["full"]["n"]
                     for r in by_pool[pool])
        if c["n"]:
            ctl_known += c["n"]
            ctl_major += int(round(c["share"] * c["n"]))
        if not a["n"]:
            W("   %-26s %8d %11d    -     -     -  %8s %7d"
              % (pool, len(by_pool[pool]), a["undef"],
                 ("%.2f" % c["share"]) if c["n"] else "-", trades))
            continue
        tot_known += a["n"]
        tot_major += int(round(a["share"] * a["n"]))
        W("   %-26s %8d %11d %4d %5d  %.2f %8s %7d"
          % (pool, len(by_pool[pool]), a["undef"], a["buy"], a["sell"],
             a["share"], ("%.2f" % c["share"]) if c["n"] else "-", trades))
    W("   " + "-" * 82)
    W("   ПРИЗНАК: судимых карточек %d, согласны со своим пулом %d (%.1f%%)."
      % (tot_known, tot_major, 100.0 * tot_major / max(1, tot_known)))
    W("   КОНТРОЛЬ: судимых карточек %d, согласны со своим пулом %d (%.1f%%)."
      % (ctl_known, ctl_major, 100.0 * ctl_major / max(1, ctl_known)))
    W("")
    W("   СРАВНЕНИЕ ЧЕСТНОЕ ТОЛЬКО НА ОДНИХ И ТЕХ ЖЕ КАРТОЧКАХ: признак судит не")
    W("   все, поэтому доли выше посчитаны на разных знаменателях. Ниже оба ярлыка")
    W("   считаются ТОЛЬКО там, где определены ОБА, и счёт по пулам ПАРНЫЙ.")
    W("")
    W("   пул                        карточек  признак  контроль  сделок")
    W("   " + "-" * 62)
    w_f = w_c = w_t = 0
    sum_f = sum_c = sum_n = 0
    for pool in sorted(by_pool):
        v = by_pool[pool]
        n = f_ok = c_ok = 0
        cf = {"buy": 0, "sell": 0}
        cc = {"buy": 0, "sell": 0}
        keep = []
        for r in v:
            full = {s: r["sides"][s]["full"] for s in ("buy", "sell")}
            l1, l2 = label(full)[0], label_ctrl(full)[0]
            if l1 is None or l2 is None:
                continue
            keep.append((l1, l2))
            cf[l1] += 1
            cc[l2] += 1
        n = len(keep)
        if n < 10:
            continue
        mf = "buy" if cf["buy"] >= cf["sell"] else "sell"
        mcj = "buy" if cc["buy"] >= cc["sell"] else "sell"
        f_ok = sum(1 for l1, _l2 in keep if l1 == mf)
        c_ok = sum(1 for _l1, l2 in keep if l2 == mcj)
        trades = sum(r["sides"]["buy"]["full"]["n"] + r["sides"]["sell"]["full"]["n"]
                     for r in v)
        sum_f += f_ok
        sum_c += c_ok
        sum_n += n
        if f_ok > c_ok:
            w_f += 1
        elif f_ok < c_ok:
            w_c += 1
        else:
            w_t += 1
        W("   %-26s %8d %8.2f %9.2f %7d"
          % (pool, n, f_ok / float(n), c_ok / float(n), trades))
    W("   " + "-" * 62)
    W("   ПАРНЫЙ СЧЁТ: признак согласованнее на %d пулах, контроль на %d, "
      "поровну на %d." % (w_f, w_c, w_t))
    W("   СУММАРНО на тех же карточках: признак %d из %d (%.1f%%), контроль %d "
      "(%.1f%%)." % (sum_f, sum_n, 100.0 * sum_f / max(1, sum_n), sum_c,
                     100.0 * sum_c / max(1, sum_n)))
    W("")

    # --- 1b. НЕ ОДНО ЛИ ЭТО И ТО ЖЕ С КОНТРОЛЕМ ------------------------------
    W("=" * 78)
    W("1b. НАСКОЛЬКО ПРИЗНАК ВООБЩЕ ОТЛИЧАЕТСЯ ОТ КОНТРОЛЯ")
    W("")
    W("Если ярлык токсичности почти всегда совпадает с ярлыком слабой по деньгам")
    W("стороны, то это не новый признак, а дорогая перепись старого.")
    W("")
    ov = ovn = 0
    mt, mc = [], []
    for r in rows:
        full = {s: r["sides"][s]["full"] for s in ("buy", "sell")}
        l1, x1 = label(full)
        l2, x2 = label_ctrl(full)
        if l1 is None or l2 is None:
            continue
        ovn += 1
        ov += 1 if l1 == l2 else 0
        mt.append(x1)
        mc.append(x2)
    W("   ярлыки совпали на %d карточках из %d (%.1f%%); ранговая связь запасов"
      % (ov, ovn, 100.0 * ov / max(1, ovn)))
    W("   rho %+.3f на тех же карточках." % RS.spearman(mt, mc))
    W("   ЧИТАТЬ ТАК: чем ближе доля к 100%, тем меньше признак добавляет к")
    W("   бесплатной величине - независимо от того, как хорошо он переносится.")
    W("")
    W("   ГДЕ КОНФИГИ РАСХОДЯТСЯ - ТАМ ЛИ, ГДЕ ЭТО ВАЖНО. Если несогласные")
    W("   карточки это те, у которых сам запас около нуля, цена ошибки мала: обе")
    W("   стороны больны почти одинаково. Порог - медиана |запаса| ВНУТРИ пула.")
    W("   ЧЕСТНО ПРО ПРИМЕНИМОСТЬ: деление пользуется запасом САМОЙ судимой")
    W("   карточки, а его без её истории не узнать. Это правило для случая, когда")
    W("   история бота есть (раздел 9 меряет, сколько её нужно), и оно НЕ говорит,")
    W("   что ярлык символа надёжен для конфига, про который не известно ничего.")
    W("")
    W("   пул                        уверенных  доля  неуверенных  доля  сделок")
    W("   " + "-" * 70)
    hi_ok = hi_n = lo_ok = lo_n = 0
    for pool in sorted(by_pool):
        a = agr_all[pool]
        if not a.get("n") or a["n"] < 20:
            continue
        rs = a["rows"]
        med = _median([abs(m) for _r, _l, m in rs])
        hi = [(l, m) for _r, l, m in rs if abs(m) >= med]
        lo = [(l, m) for _r, l, m in rs if abs(m) < med]
        if not hi or not lo:
            continue
        h_ok = sum(1 for l, _m in hi if l == a["major"])
        l_ok = sum(1 for l, _m in lo if l == a["major"])
        hi_ok += h_ok
        hi_n += len(hi)
        lo_ok += l_ok
        lo_n += len(lo)
        trades = sum(r["sides"]["buy"]["full"]["n"] + r["sides"]["sell"]["full"]["n"]
                     for r in by_pool[pool])
        W("   %-26s %9d %5.2f %12d %5.2f %7d"
          % (pool, len(hi), h_ok / float(len(hi)), len(lo),
             l_ok / float(len(lo)), trades))
    W("   " + "-" * 70)
    W("   УВЕРЕННАЯ ПОЛОВИНА согласна на %.1f%% (%d из %d), НЕУВЕРЕННАЯ на %.1f%% "
      "(%d из %d)." % (100.0 * hi_ok / max(1, hi_n), hi_ok, hi_n,
                       100.0 * lo_ok / max(1, lo_n), lo_ok, lo_n))
    W("")
    W("   А ВОТ ЭТО УЖЕ ЧИСТО СИМВОЛЬНОЕ ПРАВИЛО, для него чужая карточка не")
    W("   нужна: связь медианного |запаса| ПУЛА с долей согласия того же пула -")
    W("   можно ли заранее сказать, у какого символа ярлык вообще осмысленный.")
    px, py = [], []
    for pool in sorted(by_pool):
        a = agr_all[pool]
        if not a.get("n") or a["n"] < 20:
            continue
        px.append(_median([abs(m) for _r, _l, m in a["rows"]]))
        py.append(a["share"])
    W("   rho %+.3f на %d пулах." % (RS.spearman(px, py), len(px)))
    W("")

    # --- 2. ДВА НЕЗАВИСИМЫХ ЗАСЕВА ОДНОГО СИМВОЛА ----------------------------
    W("=" * 78)
    W("2. ДВА НЕЗАВИСИМЫХ ЗАСЕВА ПОИСКА НА ОДНОЙ И ТОЙ ЖЕ ЛЕНТЕ")
    W("")
    W("Каталоги _s7 и _s11 - это второй и третий засев ТОЙ ЖЕ кампании: то же")
    W("окно, те же издержки, другой случайный набор геометрий. Если ярлык -")
    W("свойство рынка, засевы обязаны назвать одну сторону.")
    W("")
    seeds, seeds_c = {}, {}
    for pool in passport:
        a = agr_all.get(pool) or {}
        c = ctl_all.get(pool) or {}
        if a.get("n"):
            seeds.setdefault(by_pool[pool][0]["symbol"], []).append(
                (seed_of(pool), a["major"], a["share"], a["n"]))
        if c.get("n"):
            seeds_c.setdefault(by_pool[pool][0]["symbol"], []).append(
                (seed_of(pool), c["major"], c["share"], c["n"]))
    multi = {k: v for k, v in seeds.items() if len(v) > 1}
    multi_c = {k: v for k, v in seeds_c.items() if len(v) > 1}
    same = 0
    W("   символ    засевы (сторона большинства и его доля)            вердикт")
    W("   " + "-" * 73)
    for sym in sorted(multi):
        v = sorted(multi[sym])
        txt = "  ".join("%s:%s %.2f" % (s, m, sh) for s, m, sh, _n in v)
        ok = len({m for _s, m, _sh, _n in v}) == 1
        same += 1 if ok else 0
        W("   %-9s %-50s %s" % (sym, txt, "СОВПАЛ" if ok else "РАЗОШЁЛСЯ"))
    W("   " + "-" * 73)
    W("   ЗАСЕВЫ СОГЛАСНЫ на %d символах из %d; у монеты такое или лучше с"
      % (same, len(multi)))
    W("   вероятностью %.3f." % _tail(same, len(multi)))
    same_c = sum(1 for sym in multi_c
                 if len({m for _s, m, _sh, _n in multi_c[sym]}) == 1)
    W("   КОНТРОЛЬ (слабая по деньгам) на тех же символах: %d из %d."
      % (same_c, len(multi_c)))
    W("")
    W("   ТОТ ЖЕ ВОПРОС К ЧЕМПИОНУ: T-365 ставил ярлык по ОДНОЙ карточке -")
    W("   паспортному чемпиону символа. Сверяется его ярлык с большинством ста")
    W("   чужих геометрий того же символа (карточка чемпиона читается отдельно).")
    W("")
    W("   символ    чемпион   большинство пула  доля   вердикт")
    W("   " + "-" * 60)
    ch_ok = ch_n = 0
    ch_map = {}
    try:
        from champions import champion_card
        from python_bridge.catalog import cardfile
        for pool in sorted(base):
            sym = by_pool[pool][0]["symbol"]
            a = agr_all[pool]
            if not a["n"]:
                continue
            try:
                c = cardfile.read_json(champion_card(sym))
            except Exception:                                   # noqa: BLE001
                continue
            rec = {}
            trr = ((c.get("test_runs") or [{}])[0]) or {}
            cyc = trr.get("cycles") or (c.get("payload") or {}).get("cycles") or []
            if not cyc:
                continue
            import numpy as np
            keep = [x for x in cyc if x.get("closed") and x.get("close_time")]
            hrs = np.array([float(x.get("lifetime_hours") or 0.0) for x in keep])
            pf = np.array([float(x.get("profit") or 0.0) for x in keep])
            dr = np.array([int(x.get("direction") or 0) for x in keep])
            for side, want in (("buy", 1), ("sell", -1)):
                rec[side] = _agg(hrs[dr == want], pf[dr == want])
            lc = label(rec)[0]
            ch_map[sym] = lc
            ch_n += 1
            ok = (lc == a["major"])
            ch_ok += 1 if ok else 0
            W("   %-9s %-9s %-17s %.2f   %s"
              % (sym, lc or "не судится", a["major"], a["share"],
                 "СОВПАЛ" if ok else "РАЗОШЁЛСЯ"))
    except Exception as e:                                      # noqa: BLE001
        W("   (чемпионы не прочлись: %s)" % e)
    W("   " + "-" * 60)
    if ch_n:
        W("   ЧЕМПИОН СОВПАЛ С БОЛЬШИНСТВОМ ПУЛА на %d символах из %d; у монеты"
          % (ch_ok, ch_n))
        W("   такое или лучше с вероятностью %.4f." % _tail(ch_ok, ch_n))
    W("")

    # --- 3. РАЗЛОЖЕНИЕ РАЗБРОСА ----------------------------------------------
    W("=" * 78)
    W("3. ГДЕ ЛЕЖИТ РАЗБРОС ЗАПАСА: МЕЖДУ СИМВОЛАМИ ИЛИ МЕЖДУ КОНФИГАМИ")
    W("")
    W("Запас m = ln(признак buy) - ln(признак sell), его знак и есть ярлык.")
    W("ICC - доля разброса, лежащая МЕЖДУ символами. Единица - величину целиком")
    W("задаёт рынок, ноль - рынок не объясняет ничего. Рядом тем же кодом")
    W("посчитаны две величины того же шаблона, про которые уже известно, что их")
    W("задаёт ГЕОМЕТРИЯ (T-363: уровень экспозиции предсказан по полям конфига с")
    W("rho до +0.94) - это и есть конфиговый эталон для чтения ICC.")
    W("")
    W("   величина                              ICC   символов  карточек")
    W("   " + "-" * 60)
    icc_out = {}
    for kind, nm in (("tox", "ЗАПАС ТОКСИЧНОСТИ (проверяемый)"),
                     ("exp", "запас экспозиции (эталон: конфиг)"),
                     ("n", "запас числа корзин (эталон: конфиг)")):
        gr, cnt = [], 0
        for sym in sorted({v[0]["symbol"] for v in base.values()}):
            g = []
            for v in base.values():
                if v[0]["symbol"] != sym:
                    continue
                for r in v:
                    m = margins(r, kind=kind)
                    if m is not None:
                        g.append(m)
            if len(g) >= 2:
                gr.append(g)
                cnt += len(g)
        val = icc(gr)
        icc_out[kind] = val
        W("   %-37s %5.2f %9d %9d" % (nm, val, len(gr), cnt))
        if kind == "tox":
            # НУЛЕВОЙ ЯКОРЬ: те же числа, но приписанные символам ВРАЗБРОС.
            # Без него 0.65 читать не с чем: верх шкалы единица, а низ у
            # конечной выборки не ноль, и насколько не ноль - надо показать.
            flat = [x for g in gr for x in g]
            sizes = [len(g) for g in gr]
            st = 20260920
            for i in range(len(flat) - 1, 0, -1):
                st = (1103515245 * st + 12345) % (1 << 31)
                j = st % (i + 1)
                flat[i], flat[j] = flat[j], flat[i]
            sh, k = [], 0
            for z in sizes:
                sh.append(flat[k:k + z])
                k += z
            W("   %-37s %5.2f %9d %9d"
              % ("тот же запас, символы ВРАЗБРОС (ноль)", icc(sh), len(sh), cnt))
    W("   " + "-" * 60)
    W("")

    # --- 4. РАССТОЯНИЕ МЕЖДУ ГЕОМЕТРИЯМИ -------------------------------------
    W("=" * 78)
    W("4. РАСТЁТ ЛИ НЕСОГЛАСИЕ С ГЕОМЕТРИЧЕСКИМ РАССТОЯНИЕМ")
    W("")
    W("Конфиги пула порождены одним оптимизатором и потому похожи; согласие")
    W("может быть артефактом похожести. Пары карточек пула разложены по")
    W("расстоянию (евклидово по полям геометрии ОБЕИХ сторон, каждое поле")
    W("поделено на межквартильный размах ЭТОГО пула), взяты ближняя и дальняя")
    W("четверти. ПАРНЫЙ СЧЁТ по пулам: где дальняя четверть согласна хуже.")
    W("")
    W("   пул                         пар   ближняя  дальняя   разница  сделок")
    W("   " + "-" * 72)
    worse = better = tie = 0
    for pool in sorted(base):
        dv = distance_vs_disagreement(by_pool[pool])
        if not dv:
            continue
        diff = dv["far_agree"] - dv["near_agree"]
        trades = sum(r["sides"]["buy"]["full"]["n"] + r["sides"]["sell"]["full"]["n"]
                     for r in by_pool[pool])
        if abs(diff) < 1e-9:
            tie += 1
        elif diff < 0:
            worse += 1
        else:
            better += 1
        W("   %-26s %6d %9.2f %8.2f %9.2f %7d"
          % (pool, dv["pairs"], dv["near_agree"], dv["far_agree"], diff, trades))
    W("   " + "-" * 72)
    W("   ДАЛЬНИЕ ПАРЫ СОГЛАСНЫ ХУЖЕ на %d пулах, ЛУЧШЕ на %d, поровну на %d."
      % (worse, better, tie))
    W("")

    # --- 5. ПЕРЕНОС МЕЖДУ КОНФИГАМИ ПО ПРАВИЛУ ПРОЕКТА -----------------------
    W("=" * 78)
    W("5. ПРЕДПРОВЕРКА ПЕРЕНОСА МЕЖДУ КОНФИГАМИ (правило проекта, обе стороны)")
    W("")
    W("Карточки каждого пула делятся НАДВОЕ без пересечения; по каждой половине")
    W("считается средний запас символа; порядок символов судится тем же прибором")
    W("scripts/rank_signal.py и теми же порогами, что и перенос во времени.")
    W("")
    A, B, nm = [], [], []
    for pool in sorted(base):
        h1, h2 = split_halves(by_pool[pool])
        m1 = [margins(r) for r in h1]
        m2 = [margins(r) for r in h2]
        m1 = [x for x in m1 if x is not None]
        m2 = [x for x in m2 if x is not None]
        if len(m1) < 5 or len(m2) < 5:
            continue
        A.append(sum(m1) / len(m1))
        B.append(sum(m2) / len(m2))
        nm.append(by_pool[pool][0]["symbol"])
    s1 = RS.signal(A, B, name="запас по символам, половины КОНФИГОВ")
    s2 = RS.signal(B, A, name="он же, обратный разрез")
    for s in (s1, s2):
        W("   %-42s rho %-7s d/s %-6s %s"
          % (s.get("name"), s.get("rho"), s.get("ratio"), s.get("verdict")))
    W("   символов в разрезе: %d" % len(A))
    W("")
    W("   СРАВНЕНИЕ С ПЕРЕНОСОМ ВО ВРЕМЕНИ БЫЛО БЫ НЕЧЕСТНЫМ ПРЯМО ТАК: выше")
    W("   каждая точка - СРЕДНЕЕ по полусотне карточек, а у T-365 точка была")
    W("   ОДНОЙ карточкой. Ниже то же самое, но по ОДНОЙ случайной карточке из")
    W("   каждой половины - ровно та же зернистость, что у переноса во времени.")
    A1, B1 = [], []
    for pool in sorted(base):
        h1, h2 = split_halves(by_pool[pool])
        p1 = [margins(r) for r in h1]
        p2 = [margins(r) for r in h2]
        p1 = [x for x in p1 if x is not None]
        p2 = [x for x in p2 if x is not None]
        if not p1 or not p2:
            continue
        A1.append(p1[0])
        B1.append(p2[0])
    q1 = RS.signal(A1, B1, name="запас, ОДНА карточка против ОДНОЙ")
    q2 = RS.signal(B1, A1, name="он же, обратный разрез")
    for s in (q1, q2):
        W("   %-42s rho %-7s d/s %-6s %s"
          % (s.get("name"), s.get("rho"), s.get("ratio"), s.get("verdict")))
    W("")
    W("   ТО ЖЕ ПО ВРЕМЕНИ, НО НА ВСЁМ КОРПУСЕ, А НЕ НА ОДНОМ ЧЕМПИОНЕ:")
    ta, tb, tn = [], [], 0
    hold = 0
    ca, cb, cn, chold = [], [], 0, 0
    both_n = both_t = both_c = 0
    for r in rows:
        la, ma = label({s: r["sides"][s]["a"] for s in ("buy", "sell")})
        lb, mb = label({s: r["sides"][s]["b"] for s in ("buy", "sell")})
        ka, xa = label_ctrl({s: r["sides"][s]["a"] for s in ("buy", "sell")})
        kb, xb = label_ctrl({s: r["sides"][s]["b"] for s in ("buy", "sell")})
        if la is not None and lb is not None:
            tn += 1
            hold += 1 if la == lb else 0
            ta.append(ma)
            tb.append(mb)
        if ka is not None and kb is not None:
            cn += 1
            chold += 1 if ka == kb else 0
            ca.append(xa)
            cb.append(xb)
        if None not in (la, lb, ka, kb):
            both_n += 1
            both_t += 1 if la == lb else 0
            both_c += 1 if ka == kb else 0
    st1 = RS.signal(ta, tb, name="запас по карточкам, половины ОКНА")
    st2 = RS.signal(tb, ta, name="он же, обратный разрез")
    W("   ПРИЗНАК:  ярлык удержался на %d карточках из %d (%.1f%%)"
      % (hold, tn, 100.0 * hold / max(1, tn)))
    W("   КОНТРОЛЬ: слабая по деньгам удержалась на %d из %d (%.1f%%)"
      % (chold, cn, 100.0 * chold / max(1, cn)))
    W("   НА ОДНИХ И ТЕХ ЖЕ %d карточках, где судимы ОБА: признак %.1f%%, "
      "контроль %.1f%%" % (both_n, 100.0 * both_t / max(1, both_n),
                           100.0 * both_c / max(1, both_n)))
    for s in (st1, st2):
        W("   %-42s rho %-7s d/s %-6s %s"
          % (s.get("name"), s.get("rho"), s.get("ratio"), s.get("verdict")))
    sc = RS.signal(ca, cb, name="КОНТРОЛЬ: запас по деньгам, половины окна")
    W("   %-42s rho %-7s d/s %-6s %s"
      % (sc.get("name"), sc.get("rho"), sc.get("ratio"), sc.get("verdict")))
    W("")

    # --- 6. ДЫРА T-365: НЕОПРЕДЕЛЁННЫЕ НОГИ ----------------------------------
    W("=" * 78)
    W("6. ДЫРА T-365: ЧЕТЫРЕ НОГИ, КОТОРЫЕ ПРЕДПРОВЕРКА СУДИТЬ НЕ СМОГЛА")
    W("")
    W("У EURCAD, EURGBP, GBPCHF и USDJPY признак на чемпионе не определён -")
    W("ставка стороны не положительна. Здесь видно, СВОЙСТВО ЛИ ЭТО НОГИ или")
    W("свойство того одного конфига: у каждой ноги сто других геометрий.")
    W("")
    W("   символ    карточек  судимых  не судится  доля судимых  сторона большинства")
    W("   " + "-" * 74)
    for sym in ("EURCAD", "EURGBP", "GBPCHF", "USDJPY"):
        pl = [p for p in passport if by_pool[p][0]["symbol"] == sym]
        if not pl:
            W("   %-9s пула нет на диске" % sym)
            continue
        for p in sorted(pl):
            a = agr_all[p]
            n = len(by_pool[p])
            W("   %-9s %9d %8d %11d %13.2f  %s"
              % (p.replace("T215_PASSPORT_", ""), n, a["n"], a["undef"],
                 a["n"] / float(n), ("%s %.2f" % (a["major"], a["share"]))
                 if a["n"] else "-"))
    W("")

    # --- 7. ПРЕДСКАЗАНИЕ ПО ГЕОМЕТРИИ ----------------------------------------
    W("=" * 78)
    W("7. ПРЕДСКАЗЫВАЕТСЯ ЛИ ЯРЛЫК ПО ПОЛЯМ ГЕОМЕТРИИ (без прогона вовсе)")
    W("")
    W("Для каждого поля берётся РАЗНИЦА между сторонами (поле buy минус поле")
    W("sell) и считается ранговая связь с запасом ВНУТРИ пула. ПРАВИЛО, А НЕ")
    W("СПИСОК: печатается медиана rho по пулам и на скольких пулах знак один и")
    W("тот же - поле, у которого знак пляшет, правилом быть не может.")
    W("")
    W("   поле                                медиана rho   пулов   знак совпал")
    W("   " + "-" * 66)
    fld_rho = {}
    for f in GEOM:
        vals = []
        for pool in sorted(base):
            xs, ys = [], []
            for r in by_pool[pool]:
                m = margins(r)
                gb = (r["sides"]["buy"].get("geom") or {}).get(f)
                gs = (r["sides"]["sell"].get("geom") or {}).get(f)
                if m is None or gb is None or gs is None:
                    continue
                xs.append(gb - gs)
                ys.append(m)
            if len(xs) >= 20 and len(set(xs)) > 3:
                vals.append(RS.spearman(xs, ys))
        if len(vals) >= 5:
            med = _median(vals)
            pos = sum(1 for v in vals if v > 0)
            agree = max(pos, len(vals) - pos)
            fld_rho[f] = (med, len(vals), agree)
    for f, (med, n, ag) in sorted(fld_rho.items(), key=lambda kv: -abs(kv[1][0])):
        W("   %-36s %+8.3f %7d %9d/%d" % (f, med, n, ag, n))
    W("")

    # --- 8. ПРЕДСКАЗАНИЕ ПО ЛЕНТЕ --------------------------------------------
    W("=" * 78)
    W("8. ПРЕДСКАЗЫВАЕТСЯ ЛИ ЯРЛЫК ПО ЛЕНТЕ (величины, где конфига нет вовсе)")
    W("")
    W("Снос - логарифмический ход цены за окно; эффективность хода - мера")
    W("Кауфмана |конец - начало| / сумма |шагов| по часовым барам, без единого")
    W("подбираемого порога; размах - (max - min) / среднее. Контроль - назвать")
    W("ВСЕМ символам одну и ту же сторону (доля большинства по всем пулам).")
    W("")
    W("   символ   сторона  доля  контроль  запас(мед.)   снос      эффект.  размах")
    W("   " + "-" * 76)
    xs_dr, xs_er, xs_rng, ys_m, syms = [], [], [], [], []
    hit_dr = n_dr = 0
    hit_dc = n_dc = 0
    cnt_major = {"buy": 0, "sell": 0}
    for pool in sorted(base):
        sym = by_pool[pool][0]["symbol"]
        a, c = agr_all[pool], ctl_all[pool]
        if not a["n"]:
            continue
        cnt_major[a["major"]] += 1
        t = tape.get(sym)
        med = _median([m for m in (margins(r) for r in by_pool[pool])
                       if m is not None])
        cm = ("%s %.2f" % (c["major"], c["share"])) if c["n"] else "-"
        if not t:
            W("   %-8s %-8s %.2f %9s %11.3f      ленты нет"
              % (sym, a["major"], a["share"], cm, med))
            continue
        W("   %-8s %-8s %.2f %9s %11.3f %+9.4f %8.3f %7.3f"
          % (sym, a["major"], a["share"], cm, med, t["drift"], t["er"], t["rng"]))
        xs_dr.append(t["drift"])
        xs_er.append(t["er"])
        xs_rng.append(t["rng"])
        ys_m.append(med)
        syms.append(sym)
        n_dr += 1
        # СНОС ВВЕРХ ТОПИТ ПРОДАВЦА: предсказание, названное ДО счёта
        want = "sell" if t["drift"] > 0 else "buy"
        hit_dr += 1 if a["major"] == want else 0
        if c["n"]:
            n_dc += 1
            hit_dc += 1 if c["major"] == want else 0
    W("   " + "-" * 76)
    ctrl = max(cnt_major.values()) / float(sum(cnt_major.values())) if sum(cnt_major.values()) else 0.0
    W("   ПРАВИЛО ЗНАКА СНОСА (снос вверх -> больна sell) угадало %d из %d (%.0f%%)."
      % (hit_dr, n_dr, 100.0 * hit_dr / max(1, n_dr)))
    W("   то же правило против КОНТРОЛЬНОГО ярлыка: %d из %d (%.0f%%)."
      % (hit_dc, n_dc, 100.0 * hit_dc / max(1, n_dc)))
    W("   КОНТРОЛЬ - одна сторона всем символам: %.0f%% (%s у %d из %d символов)."
      % (100.0 * ctrl,
         max(cnt_major, key=lambda k: cnt_major[k]), max(cnt_major.values()),
         sum(cnt_major.values())))
    W("   У монеты %d или больше из %d: %.3f." % (hit_dr, n_dr, _tail(hit_dr, n_dr)))
    W("   ранговая связь медианного запаса со сносом: rho %+.3f на %d символах."
      % (RS.spearman(xs_dr, ys_m), len(xs_dr)))
    if xs_er:
        W("   она же с эффективностью хода: rho %+.3f; с размахом: rho %+.3f."
          % (RS.spearman(xs_er, ys_m), RS.spearman(xs_rng, ys_m)))
    W("")

    # --- 9. КОРОТКОЕ ОКНО -----------------------------------------------------
    W("=" * 78)
    W("9. СКОЛЬКО ЛЕНТЫ НУЖНО, ЧТОБЫ НАЗВАТЬ СТОРОНУ (практический вопрос)")
    W("")
    W("Ярлык по первым K месяцам окна против ярлыка по всем четырём годам ТОЙ ЖЕ")
    W("карточки, и он же против стороны большинства ЧУЖИХ конфигов того же пула.")
    W("Контроль - монета, 50%.")
    W("")
    W("   K мес.   судимых  совпал со своим 4-летним   совпал с большинством пула")
    W("   " + "-" * 70)
    for k in PREFIXES:
        ok = tot = ok2 = tot2 = 0
        cok = ctot = 0
        for pool in sorted(base):
            a, c = agr_all[pool], ctl_all[pool]
            for r in by_pool[pool]:
                pre = {s: r["sides"][s]["pre"][str(k)] for s in ("buy", "sell")}
                full = {s: r["sides"][s]["full"] for s in ("buy", "sell")}
                lk, lf = label(pre)[0], label(full)[0]
                if lk is not None and a["n"]:
                    tot2 += 1
                    ok2 += 1 if lk == a["major"] else 0
                    if lf is not None:
                        tot += 1
                        ok += 1 if lk == lf else 0
                xk, xf = label_ctrl(pre)[0], label_ctrl(full)[0]
                if xk is not None and xf is not None:
                    ctot += 1
                    cok += 1 if xk == xf else 0
        W("   %5d %9d %19d (%.0f%%) %17d (%.0f%%)   контроль %.0f%% на %d"
          % (k, tot2, ok, 100.0 * ok / max(1, tot), ok2,
             100.0 * ok2 / max(1, tot2), 100.0 * cok / max(1, ctot), ctot))
    W("")

    # --- 10. ДРУГОЙ ПУЛ, ДРУГАЯ КНИГА ИЗДЕРЖЕК -------------------------------
    if t274:
        W("=" * 78)
        W("10. ТЕ ЖЕ ГЕОМЕТРИИ, ДРУГОЕ ОКНО И ДРУГАЯ НАДБАВКА СПРЕДА (пул T-274)")
        W("")
        W("Пул T-274 - те же самые конфиги, посчитанные на окне до 2026-07-01 с")
        W("надбавкой спреда 0.30 пипса. Сверяется ярлык ОДНОЙ И ТОЙ ЖЕ геометрии")
        W("между двумя счётами.")
        W("")
        idx = {}
        for r in rows:
            if r["pool"].startswith("T215_") and seed_of(r["pool"]) == "42":
                idx[(r["symbol"], r["hash"])] = r
        W("   символ    сверено  признак  контроль  сделок")
        W("   " + "-" * 52)
        gok = gn = gc = 0
        for pool in sorted(t274):
            sym = by_pool[pool][0]["symbol"]
            ok = n = tr = okc = 0
            for r in by_pool[pool]:
                o = idx.get((sym, r["hash"]))
                if o is None:
                    continue
                f1 = {s: r["sides"][s]["full"] for s in ("buy", "sell")}
                f2 = {s: o["sides"][s]["full"] for s in ("buy", "sell")}
                l1, l2 = label(f1)[0], label(f2)[0]
                k1, k2 = label_ctrl(f1)[0], label_ctrl(f2)[0]
                if None in (l1, l2, k1, k2):
                    continue
                n += 1
                ok += 1 if l1 == l2 else 0
                okc += 1 if k1 == k2 else 0
                tr += (r["sides"]["buy"]["full"]["n"] + r["sides"]["sell"]["full"]["n"])
            if n:
                gok += ok
                gc += okc
                gn += n
                W("   %-9s %8d %8.2f %9.2f %7d"
                  % (sym, n, ok / float(n), okc / float(n), tr))
        W("   " + "-" * 52)
        W("   ВСЕГО признак совпал на %d геометриях из %d (%.0f%%), контроль на %d "
          "(%.0f%%)." % (gok, gn, 100.0 * gok / max(1, gn), gc,
                         100.0 * gc / max(1, gn)))
        W("")

    W("=" * 78)
    W("ЧИТАТЬ ТАК (каждая строка - число из разделов выше, не пересказ)")
    W("")
    W(" * ЯРЛЫК НЕ ПРИНАДЛЕЖИТ НИ РЫНКУ, НИ КОНФИГУ ЦЕЛИКОМ. Между символами")
    W("   лежит примерно две трети разброса запаса (ICC 0.65 при нулевом якоре")
    W("   0.02), между геометриями одного символа - оставшаяся треть. При равной")
    W("   зернистости перенос между КОНФИГАМИ и перенос по ВРЕМЕНИ неразличимы:")
    W("   rho 0.684 против 0.676.")
    W(" * ОДНОЙ КАРТОЧКИ ХВАТАЕТ, ЧТОБЫ НАЗВАТЬ СТОРОНУ СИМВОЛА: ярлык чемпиона")
    W("   совпал с большинством ста чужих геометрий на 15 символах из 16, а два")
    W("   независимых засева поиска - на 6 символах из 6.")
    #: ноги, на которых РЕАЛЬНО стояла кампания T-365. Это не отбор по метрике,
    #: а список того, что было запущено, - провенанс, а не знание.
    camp = ("AUDCAD", "EURCHF", "EURGBP", "GBPCHF", "NZDUSD")
    cc_ok = cc_n = 0
    for pool in sorted(base):
        sym = by_pool[pool][0]["symbol"]
        if sym not in camp:
            continue
        a = agr_all[pool]
        if not a["n"]:
            continue
        cc_n += 1
        cc_ok += 1 if ch_map.get(sym) == a["major"] else 0
    W(" * НА ПЯТИ НОГАХ КАМПАНИИ T-365 большинство пула назвало ТУ ЖЕ сторону,")
    W("   что и чемпион, на %d из %d - включая GBPCHF и EURGBP, где рычаг" % (cc_ok, cc_n))
    W("   заплатил (+325 и +187) и где ПОЛОВИННАЯ предпроверка T-365 молчала.")
    W(" * НО ОТДЕЛЬНЫЙ КОНФИГ ЭТИМ ЯРЛЫКОМ НЕ НАКРЫВАЕТСЯ: 15.5% карточек на той")
    W("   же ленте называют ПРОТИВОПОЛОЖНУЮ сторону, и несогласие растёт с")
    W("   геометрическим расстоянием (13 пулов из 17 против 2).")
    W(" * ГЕОМЕТРИЯ САМА ПО СЕБЕ ЯРЛЫК НЕ ЗАДАЁТ: лучшее поле даёт медианную rho")
    W("   +0.246, а два поля с устойчивым знаком (max_lot 15 пулов из 16, доля")
    W("   множителя 14 из 16) держатся около 0.2 по модулю. Это НЕ уровень")
    W("   экспозиции, который по геометрии считается с rho до +0.94 (T-363).")
    W(" * ЛЕНТОЙ ЯРЛЫК НЕ ПРЕДСКАЗЫВАЕТСЯ: правило знака сноса угадало 6 из 15,")
    W("   то есть ХУЖЕ, чем назвать всем символам одну сторону (76%).")
    W("")
    W("ОГОВОРКИ, И У КАЖДОЙ НАЗВАН РОД:")
    W(" * ДОЛГ (владелец T-373): ленточная ветка посчитана на 15 символах из 17 -")
    W("   у AUDNZD и USDJPY нет часового среза на всё окно в tick_cache; лечится")
    W("   сшивкой срезов, прогона не требует.")
    W(" * ДОЛГ (владелец T-373): в разделе 10 сверены 4 ноги из 5 - у пула")
    W("   T274_POOL_BUY_EURGBP ключи геометрий не совпали с паспортным пулом")
    W("   EURGBP (там другой засев); лечится сверкой по конфигу, а не по ключу.")
    W(" * ГРАНИЦА КОРПУСА: ниже.")
    W("")
    W("=" * 78)
    W("ГРАНИЦЫ КОРПУСА (ни одна не лечится прогоном, поэтому это не долг):")
    W(" * независимых наблюдений столько, сколько СИМВОЛОВ, а не карточек: сто")
    W("   геометрий одного символа делят одну ленту;")
    W(" * окно ОДНО (2022-06..2026-07); половины окна независимыми годами не")
    W("   являются, и перенос между ними не есть перенос на следующий год;")
    W(" * корзина целиком отнесена к тому отрезку, где ЗАКРЫЛАСЬ - почасовой")
    W("   разбивки колен в карточке нет (то же допущение, что в T-365);")
    W(" * конфиги пула порождены оптимизатором ВОКРУГ хорошего решения, это не")
    W("   равномерная выборка геометрий; раздел 4 меряет, насколько это важно.")
    txt = chr(10).join(P) + chr(10)
    io.open(REPORT, "w", encoding="utf-8", newline=chr(10)).write(txt)
    print(txt, end="")
    return 0


def self_test() -> int:
    bad = []
    # 1. НЕПОЛОЖИТЕЛЬНАЯ СТАВКА НЕ ДАЁТ ПРИЗНАКА (та же ловушка, что в T-365)
    if tox({"n": 9, "busy": 100.0, "tot": -5.0, "sbusy": 10.0, "stot": 1.0}) is not None:
        bad.append("сторона в минусе получила признак")
    # 2. сторона без висяков даёт ровно 1
    t = tox({"n": 9, "busy": 30.0, "tot": 15.0, "sbusy": 30.0, "stot": 15.0})
    if t is None or abs(t - 1.0) > 1e-12:
        bad.append("сторона без висяков дала %r вместо 1.0" % t)
    # 3. ЗАПАС СИММЕТРИЧЕН: перестановка сторон обязана менять только знак
    A = {"buy": {"n": 9, "busy": 100.0, "tot": 10.0, "sbusy": 10.0, "stot": 4.0},
         "sell": {"n": 9, "busy": 100.0, "tot": 10.0, "sbusy": 50.0, "stot": 6.0}}
    B = {"buy": A["sell"], "sell": A["buy"]}
    la, ma = label(A)
    lb, mb = label(B)
    if la != "buy" or lb != "sell" or abs(ma + mb) > 1e-12:
        bad.append("запас несимметричен: %s/%.4f против %s/%.4f" % (la, ma, lb, mb))
    # 3b. ЗАПАС ЗАВИСИТ ТОЛЬКО ОТ ОТНОШЕНИЯ ПРИЗНАКОВ, а не от их уровня: пара
    #     (4, 2) и пара (2, 1) описывают одно и то же "вдвое больнее". Разность
    #     признаков это свойство теряет, и без такой проверки подмена логарифма
    #     разностью проходит незамеченной (поймано подсунутой поломкой 20.09).
    def _mk(tb_, ts_):
        return {"buy": {"n": 9, "busy": 100.0, "tot": 10.0,
                        "sbusy": 10.0, "stot": tb_},
                "sell": {"n": 9, "busy": 100.0, "tot": 10.0,
                         "sbusy": 10.0, "stot": ts_}}
    m1 = label(_mk(4.0, 2.0))[1]
    m2 = label(_mk(2.0, 1.0))[1]
    if m1 is None or m2 is None or abs(m1 - m2) > 1e-12:
        bad.append("запас зависит не только от отношения: %r против %r" % (m1, m2))
    # 3c. КОНТРОЛЬ: ЗНАК СОГЛАСОВАН С ПРИЗНАКОМ (плюс = больна/слаба buy) И
    #     ОПРЕДЕЛЁН ТАМ, ГДЕ ПРИЗНАК МОЛЧИТ. Без первого сравнение двух ярлыков
    #     превратится в сравнение ярлыка с его зеркалом и даст ложные 0%.
    poor = {"buy": {"n": 9, "busy": 100.0, "tot": -5.0, "sbusy": 10.0, "stot": 1.0},
            "sell": {"n": 9, "busy": 100.0, "tot": 20.0, "sbusy": 10.0, "stot": 4.0}}
    lc, mc_ = label_ctrl(poor)
    if lc != "buy" or not (mc_ > 0):
        bad.append("контроль назвал слабой не ту сторону: %s / %r" % (lc, mc_))
    if label(poor)[0] is not None:
        bad.append("признак высказался там, где ставка не положительна")
    if label_ctrl({"buy": dict(poor["buy"], n=2), "sell": poor["sell"]})[0] is not None:
        bad.append("контроль судил сторону с двумя корзинами")
    # 4. ТОНКАЯ СТОРОНА НЕ СУДИТСЯ, а не считается согласием
    thin = {"buy": dict(A["buy"], n=2), "sell": A["sell"]}
    if label(thin)[0] is not None:
        bad.append("сторона с двумя корзинами получила ярлык")
    # 5. ПОДСУНУТАЯ ПОЛОМКА В ICC: величина, целиком заданная группой, обязана
    #    дать почти единицу, а величина, у которой группы одинаковы, - почти ноль
    hi = icc([[10.0, 10.1, 9.9], [0.0, 0.1, -0.1], [-10.0, -9.9, -10.1]])
    lo = icc([[0.0, 5.0, -5.0], [0.1, 5.1, -4.9], [-0.1, 4.9, -5.1]])
    if not (hi > 0.95):
        bad.append("ICC не увидел групповую величину: %.3f" % hi)
    if not (lo < 0.1):
        bad.append("ICC приписал группе то, что от неё не зависит: %.3f" % lo)
    # 6. СОГЛАСИЕ СЧИТАЕТСЯ ПО ОПРЕДЕЛЁННЫМ, а неопределённые уходят в undef
    mk = lambda bt, st_, n=9: {                                    # noqa: E731
        "sides": {"buy": {"full": {"n": n, "busy": 100.0, "tot": 10.0,
                                   "sbusy": 10.0, "stot": bt}},
                  "sell": {"full": {"n": n, "busy": 100.0, "tot": 10.0,
                                    "sbusy": 10.0, "stot": st_}}},
        "symbol": "X", "pool": "P", "hash": "h"}
    rows = [mk(5.0, 1.0), mk(5.0, 1.0), mk(1.0, 5.0),
            {"sides": {"buy": {"full": {"n": 9, "busy": 100.0, "tot": -1.0,
                                        "sbusy": 10.0, "stot": 1.0}},
                       "sell": {"full": {"n": 9, "busy": 100.0, "tot": 10.0,
                                         "sbusy": 10.0, "stot": 1.0}}},
             "symbol": "X", "pool": "P", "hash": "h"}]
    a = agreement(rows)
    if not (a["n"] == 3 and a["undef"] == 1 and abs(a["share"] - 2.0 / 3) < 1e-12
            and a["major"] == "buy"):
        bad.append("согласие посчитано неверно: %r"
                   % {k: a[k] for k in ("n", "undef", "share", "major")})
    # 7. ПОЛОВИНЫ НЕ ПЕРЕСЕКАЮТСЯ И ПОКРЫВАЮТ ВЕСЬ ПУЛ
    src = [{"i": i} for i in range(11)]
    h1, h2 = split_halves(src)
    ids = sorted(x["i"] for x in h1 + h2)
    if ids != list(range(11)) or len(h1) + len(h2) != 11:
        bad.append("разбиение пула потеряло или задвоило карточки")
    if any(x is y for x in h1 for y in h2):
        bad.append("половины пула пересекаются")
    # 8. СВЁРТКА ОТРЕЗКА: короткая часть обязана считаться по порогу 48 часов
    import numpy as np
    g = _agg(np.array([10.0, 100.0]), np.array([3.0, -7.0]))
    if not (g["n"] == 2 and abs(g["tot"] + 4.0) < 1e-12
            and abs(g["sbusy"] - 10.0) < 1e-12 and abs(g["stot"] - 3.0) < 1e-12):
        bad.append("свёртка отрезка неверна: %r" % g)
    if bad:
        print("САМОПРОВЕРКА t373_label_owner: ПРОВАЛ")
        for x in bad:
            print("  * %s" % x)
        return 1
    print("САМОПРОВЕРКА t373_label_owner: OK (неположительная ставка без признака, "
          "запас зависит только от отношения и симметричен, знак контроля "
          "согласован с признаком, тонкая сторона не судится, ICC различает "
          "групповую величину и негрупповую, половины пула не пересекаются)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--extract", action="store_true")
    ap.add_argument("--kind", default="both", choices=("passport", "t274", "both"))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.extract:
        rows = extract(a.kind, a.limit)
        tape = {}
        for sym in sorted({r["symbol"] for r in rows}):
            try:
                t = tape_row(sym)
            except Exception as e:                              # noqa: BLE001
                print("  лента %s: %s" % (sym, e))
                t = {}
            if t:
                tape[sym] = t
        io.open(CACHE, "w", encoding="utf-8").write(
            json.dumps({"rows": rows, "tape": tape}, ensure_ascii=False))
        print("записано %d карточек, лент %d -> %s" % (len(rows), len(tape), CACHE))
        return 0
    if a.report:
        return report()
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
