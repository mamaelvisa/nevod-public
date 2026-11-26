# -*- coding: utf-8 -*-
"""T-378: ЧАСОВОЕ ПРАВИЛО СКОРОСТИ - ПЕРЕСЧЁТ С ДВУМЯ ПОПРАВКАМИ.

ЗАЧЕМ ВТОРОЙ ПРИБОР ПРИ ЖИВОМ ПЕРВОМ. scripts/t378_fill_speed.py считает ту же
часовую половину, но его самопроверка покрывает ТОЛЬКО тождества доли
заполнения; часовой путь (восстановление глубины по марже, калибровка, строгий
набор) не покрыт ни одной подсунутой поломкой. Оба дефекта, найденные потом
руками, живут именно там:

  * ГРАНИЦА ЧАСА. Час приписывается корзине по своему НАЧАЛУ (hep < close), а
    margin_close снят на его КОНЦЕ. Последний час корзины поэтому несёт маржу,
    измеренную уже ПОСЛЕ закрытия, и попадает в том числе в КАЛИБРОВОЧНЫЙ набор
    (часы внутри корзин глубины 1). Требование "час целиком внутри корзины"
    поднимает согласие восстановленной траектории с полем levels с 89.3% до
    97.5% ценой 1.7% часов.
  * СМЕШЕНИЕ КОНФИГОВ. Парный счёт по НОГЕ считает 100 разных геометрий одной
    ленты за одну повторность. Широкий шаг сетки и удлиняет выдержку, и снижает
    шанс углубиться, поэтому связь возникает без всякой структуры времени.
    Здесь сдвиг считается ВНУТРИ конфиг-ноги (веса Мантеля-Хензеля) и рядом
    печатается объединённый - разница между ними и есть цена смешения.

ЧТО ЭТО ЗА ВЕЛИЧИНА. Наблюдение - ОДНО часовое закрытие внутри живой корзины.
В этот момент боту наблюдаемы: глубина, сколько колен пришло за час, сколько
часов сторона стоит на прежней глубине. Исход - ушла ли корзина глубже ПОСЛЕ.
Попадание в выборку от исхода не зависит. Это УПРАВЛЕНИЕ, а не отбор: порог
задан разрешением кривой (час), а не подобран по исходу.

КОНТРОЛЬ, КОТОРЫЙ ОБЯЗАН БЫТЬ ПОБИТ, - сама ГЛУБИНА. Печатается в двух видах:
часовой (доля часов на глубине d, после которых корзина ушла глубже) и НА ОДИН
ПРИХОД (доля корзин, дошедших до d и ушедших дальше, из одного поля levels).

    python -X utf8 scripts/t378_hours_check.py --self-test
    python -X utf8 scripts/t378_hours_check.py --run [--cards N]
    python -X utf8 scripts/t378_hours_check.py --report
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

POOLS = (
    ("AUDCAD", "run_catalog/T274_POOL_SELL_AUDCAD_PAD0p30"),
    ("EURCHF", "run_catalog/T274_POOL_SELL_EURCHF_PAD0p30"),
    ("EURGBP", "run_catalog/T274_POOL_BUY_EURGBP_PAD0p30"),
    ("GBPCHF", "run_catalog/T274_POOL_SELL_GBPCHF_PAD0p30"),
    ("NZDUSD", "run_catalog/T274_POOL_BUY_NZDUSD_PAD0p30"),
)
CACHE = os.path.join(ROOT, "docs", "reports", "T378_hours_check.json")
REPORT = os.path.join(ROOT, "docs", "reports", "T378_hours_check.txt")
DMAX = 16
MIN_CALIB = 20          # часов глубины 1, ниже которого сторона не судится


# --------------------------------------------------------------- тождества --

def epoch(iso) -> float:
    import numpy as np
    if not iso:
        return float("nan")
    return float(np.array([iso], dtype="datetime64[ns]")
                 .astype("datetime64[s]").astype("int64")[0])


def ladder_cum(cfg: dict, side: str):
    """Накопленный лот лестницы конфига - ТЕМ ЖЕ кодом, что в движке."""
    import t363_geometry as G
    lots = G.ladder(G.eng_of(cfg, side))["lots"]
    cum, s = [], 0.0
    for x in lots:
        s += x
        cum.append(s)
    return cum


def reconstruct(hep, mg, opens, closes, levels, cum,
                strict=True, calib_scale=1.0):
    """Почасовая глубина стороны из кривой маржи.

    strict=True - час засчитывается корзине, только если он ЦЕЛИКОМ внутри неё
    (hep + 3600 <= close). strict=False воспроизводит дефект границы.
    calib_scale != 1 - ПОДСУНУТАЯ поломка калибровки.
    Возвращает (список (dep, act, t_h, i_cycle), tally).
    """
    import numpy as np
    hep = np.asarray(hep, dtype=float)
    mg = np.asarray(mg, dtype=float)
    o = np.asarray(opens, dtype=float)
    cl = np.asarray(closes, dtype=float)
    lv = np.asarray(levels, dtype=int)
    tally = {"n": 0, "exact": 0, "low": 0, "high": 0, "hours": 0}
    if hep.size == 0 or o.size == 0:
        return [], tally
    order = np.argsort(o)
    o, cl, lv = o[order], cl[order], lv[order]
    idx = np.searchsorted(o, hep, side="right") - 1
    okc = idx >= 0
    ii = np.clip(idx, 0, len(cl) - 1)
    end_ok = (hep + 3600.0 <= cl[ii]) if strict else (hep < cl[ii])
    inside = okc & end_ok & np.isfinite(mg)
    m1 = inside & (lv[ii] == 1)
    if m1.sum() < MIN_CALIB:
        return [], tally
    c_h = np.interp(hep, hep[m1], mg[m1] / cum[0]) * calib_scale
    with np.errstate(all="ignore"):
        lr = np.log(np.maximum(mg / np.maximum(c_h, 1e-12), 1e-9))
    depth = np.abs(lr[:, None] - np.log(np.asarray(cum, float))[None, :]
                   ).argmin(axis=1) + 1
    out = []
    for j in range(len(o)):
        h = np.nonzero(inside & (ii == j))[0]
        if h.size == 0:
            continue
        raw = np.maximum.accumulate(depth[h])
        act = int(lv[j])
        tally["n"] += 1
        tally["hours"] += int(h.size)
        tally["exact"] += int(int(raw.max()) == act)
        tally["low"] += int(int(raw.max()) < act)
        tally["high"] += int(int(raw.max()) > act)
        if int(raw.max()) != act:
            continue                      # строгий набор: траектория не сошлась
        out.append((np.minimum(raw, act), act,
                    (hep[h] + 3600.0 - o[j]) / 3600.0, j))
    return out, tally


def arms(dep, t_h, act):
    """Наблюдаемые в момент часового закрытия признаки и исход.

    dwell - часов на прежней глубине; knee - колен пришло за этот час;
    deeper - ушла ли корзина глубже ПОСЛЕ (строго будущее).
    """
    import numpy as np
    dep = np.asarray(dep, dtype=int)
    t_h = np.asarray(t_h, dtype=float)
    k = np.diff(np.concatenate(([1], dep)))
    ix = np.maximum.accumulate(np.where(k != 0, np.arange(dep.size), -1))
    base = np.where(ix >= 0, t_h[np.maximum(ix, 0)], 0.0)
    dwell = t_h - base
    knee = np.where(k <= 0, 0, np.where(k == 1, 1, 2))
    deeper = (act > dep).astype(int)
    return dwell, knee, deeper


def mh_shift(cells, min_arm=5, pair_min=30):
    """Сдвиг между двумя руками, стратифицированный по КОНФИГУ.

    cells: {ключ страты: ((n_hi, deeper_hi), (n_lo, deeper_lo))}.
    Возвращает словарь: объединённый сдвиг, стратифицированный (веса
    Мантеля-Хензеля), число страт и парный счёт по стратам.
    """
    num = den = 0.0
    nhi = dhi = nlo = dlo = 0
    strata = w = l = t = 0
    for (n0, d0), (n1, d1) in cells.values():
        nhi += n0
        dhi += d0
        nlo += n1
        dlo += d1
        if n0 < min_arm or n1 < min_arm:
            continue
        strata += 1
        wt = n0 * n1 / float(n0 + n1)
        num += wt * (d0 / n0 - d1 / n1)
        den += wt
        if n0 >= pair_min and n1 >= pair_min:
            diff = d0 / n0 - d1 / n1
            w += int(diff > 0)
            l += int(diff < 0)
            t += int(diff == 0)
    phi = dhi / nhi if nhi else float("nan")
    plo = dlo / nlo if nlo else float("nan")
    return {"pooled": (phi - plo) if (nhi and nlo) else float("nan"),
            "mh": (num / den if den else float("nan")),
            "strata": strata, "win": w, "lose": l, "tie": t,
            "n_hi": nhi, "n_lo": nlo, "p_hi": phi, "p_lo": plo}


# ------------------------------------------------------------------- сбор --

def run(limit_cards: int = 0) -> dict:
    import numpy as np
    from python_bridge.catalog import cardfile

    acc = collections.defaultdict(lambda: [0, 0])     # выдержка
    accK = collections.defaultdict(lambda: [0, 0])    # колен за час
    reach = collections.Counter()                     # контроль НА ПРИХОД
    tot = collections.Counter()
    legs = []
    for symbol, rel in POOLS:
        paths = cardfile.card_paths(os.path.join(ROOT, rel))
        if limit_cards:
            paths = paths[:limit_cards]
        for ci, p in enumerate(paths):
            card = cardfile.read_json(p)
            cfg, pl = card.get("config") or {}, card.get("payload") or {}
            cyc_all = pl.get("cycles") or []
            for side, want in (("buy", 1), ("sell", -1)):
                cum = ladder_cum(cfg, side)
                if not cum:
                    continue
                leg = "%s %s" % (symbol, side)
                if leg not in legs:
                    legs.append(leg)
                li = legs.index(leg)
                cyc = [c for c in cyc_all
                       if int(c.get("direction") or 0) == want and c.get("closed")]
                if not cyc:
                    continue
                for c in cyc:
                    lv = int(c.get("levels") or 0)
                    for d in range(1, min(lv, DMAX - 1) + 1):
                        reach[d] += 1
                        if lv > d:
                            reach[(d, "deeper")] += 1
                key = "long" if want == 1 else "short"
                hc = (pl.get("hourly_curves") or {}).get(key) or {}
                hep = hc.get("hour_epoch") or []
                mg = [float("nan") if v is None else float(v)
                      for v in (hc.get("margin_close") or [])]
                if not hep:
                    continue
                mid = 0.5 * (hep[0] + hep[-1])
                rows, tally = reconstruct(
                    hep, mg,
                    [epoch(c.get("open_time")) for c in cyc],
                    [epoch(c.get("close_time")) for c in cyc],
                    [int(c.get("levels") or 0) for c in cyc], cum)
                for k, v in tally.items():
                    tot[k] += v
                opens = sorted(epoch(c.get("open_time")) for c in cyc)
                for dep, act, t_h, j in rows:
                    dwell, knee, deeper = arms(dep, t_h, act)
                    half = 0 if opens[j] < mid else 1
                    dd = np.clip(np.asarray(dep), 0, DMAX - 1)
                    a_dw = np.where(dwell <= 1.0, 0,
                                    np.where(dwell > 24.0, 1, -1))
                    for store, lab in ((acc, a_dw), (accK, knee)):
                        for a in np.unique(lab):
                            if a < 0:
                                continue
                            m = lab == a
                            for d in np.unique(dd[m]):
                                sel = m & (dd == d)
                                cell = store[(li, ci, int(d), half, int(a))]
                                cell[0] += int(sel.sum())
                                cell[1] += int(deeper[sel].sum())
        print("  %s: карточек %d" % (symbol, len(paths)), flush=True)
    meta = {"legs": legs, "tally": dict(tot), "cards": limit_cards or 100,
            "reach": {str(k): v for k, v in reach.items()},
            "acc": [[list(k), v] for k, v in acc.items()],
            "accK": [[list(k), v] for k, v in accK.items()]}
    with open(CACHE, "w", encoding="utf-8") as fh:
        json.dump(meta, fh)
    print("часов внутри корзин: %d, корзин %d, строгих %d"
          % (tot["hours"], tot["n"], tot["exact"]))
    return meta


# ----------------------------------------------------------------- отчёт --

def _cells(rows, depth, half, a_hi, a_lo):
    out = collections.defaultdict(lambda: [[0, 0], [0, 0]])
    for (li, ci, d, h, a), (n, dp) in rows:
        if d != depth or a not in (a_hi, a_lo):
            continue
        if half is not None and h != half:
            continue
        slot = out[(li, ci)][0 if a == a_hi else 1]
        slot[0] += n
        slot[1] += dp
    return {k: (tuple(v[0]), tuple(v[1])) for k, v in out.items()}


def _leg_count(rows, depth, half, a_hi, a_lo, min_arm=20):
    per = collections.defaultdict(lambda: [[0, 0], [0, 0]])
    for (li, ci, d, h, a), (n, dp) in rows:
        if d != depth or a not in (a_hi, a_lo):
            continue
        if half is not None and h != half:
            continue
        slot = per[li][0 if a == a_hi else 1]
        slot[0] += n
        slot[1] += dp
    plus = tot = 0
    for (n0, d0), (n1, d1) in per.values():
        if n0 < min_arm or n1 < min_arm:
            continue
        tot += 1
        plus += int(d0 / n0 > d1 / n1)
    return plus, tot


def report() -> int:
    meta = json.load(open(CACHE, encoding="utf-8"))
    rows_w = [(tuple(k), v) for k, v in meta["acc"]]
    rows_k = [(tuple(k), v) for k, v in meta["accK"]]
    reach = meta["reach"]
    t = meta["tally"]
    L = []
    P = L.append
    P("T-378: ЧАСОВОЕ ПРАВИЛО СКОРОСТИ, ПЕРЕСЧЁТ С ДВУМЯ ПОПРАВКАМИ")
    P("=" * 78)
    P("карточек в пуле %d x 5 символов, ног %d" % (meta["cards"], len(meta["legs"])))
    P("час засчитывается корзине, только если лежит в ней ЦЕЛИКОМ;")
    P("строка выпускается только для корзин, у которых восстановленная")
    P("траектория сошлась с полем levels РОВНО.")
    P("корзин с часами %d, сошлось %d (%.1f%%), ниже %d (%.1f%%), выше %d (%.1f%%)"
      % (t["n"], t["exact"], 100.0 * t["exact"] / max(t["n"], 1),
         t["low"], 100.0 * t["low"] / max(t["n"], 1),
         t["high"], 100.0 * t["high"] / max(t["n"], 1)))
    P("часовых закрытий внутри корзин: %d" % t["hours"])
    P("")
    P("0. КОНТРОЛЬ НА ОДИН ПРИХОД (из поля levels, без всякой маржи)")
    P("-" * 78)
    P("   d   дошло до d   ушло глубже        P")
    for d in range(1, 13):
        n = reach.get(str(d), 0)
        dp = reach.get("(%d, 'deeper')" % d, 0)
        if n:
            P("  %2d   %10d   %11d    %.3f" % (d, n, dp, dp / n))
    P("")
    for a_hi, a_lo, name, deps in (
            (0, 1, "A. ВЫДЕРЖКА: 'стоим час' против 'стоим больше суток'",
             (2, 3, 4, 5, 6, 7, 8, 9, 10, 11)),
            (2, 1, "B. КАСКАД: 'колен >= 2 за час' против 'ровно одно колено'",
             (3, 4, 5, 6, 7)),
            (1, 0, "C. ДВИЖЕНИЕ: 'колено за этот час' против 'ничего за час'",
             (2, 3, 4, 5, 6, 7, 8, 9, 10))):
        rows = rows_w if a_hi == 0 else rows_k
        P(name)
        P("-" * 78)
        P("   d     n рука   n контр  P рука  P контр  объедин  ВНУТРИ КОНФ"
          "  страт  пары п:пр   ног+")
        for d in deps:
            c = _cells(rows, d, None, a_hi, a_lo)
            r = mh_shift(c)
            plus, legs_n = _leg_count(rows, d, None, a_hi, a_lo)
            if not r["n_hi"] or not r["n_lo"]:
                continue
            P("  %2d  %8d  %8d   %.3f    %.3f   %+.3f       %+.3f   %4d"
              "  %4d:%-4d  %2d/%-2d"
              % (d, r["n_hi"], r["n_lo"], r["p_hi"], r["p_lo"], r["pooled"],
                 r["mh"], r["strata"], r["win"], r["lose"], plus, legs_n))
        P("")
        P("   ОБЕ СТОРОНЫ РАЗРЕЗА (половина A / половина B), внутри конфига:")
        P("   d   MH A     MH B    ног+ A  ног+ B     n A      n B")
        for d in deps:
            line = []
            for half in (0, 1):
                c = _cells(rows, d, half, a_hi, a_lo)
                r = mh_shift(c)
                plus, legs_n = _leg_count(rows, d, half, a_hi, a_lo)
                line.append((r["mh"], plus, legs_n, r["n_hi"]))
            if not line[0][3] and not line[1][3]:
                continue
            P("  %2d  %+.3f   %+.3f     %d/%-2d    %d/%-2d   %7d  %7d"
              % (d, line[0][0], line[1][0], line[0][1], line[0][2],
                 line[1][1], line[1][2], line[0][3], line[1][3]))
        P("")
    P("ЧИТАТЬ ТАК: 'объедин' считает 100 геометрий одной ленты за одну")
    P("повторность, 'ВНУТРИ КОНФ' - веса Мантеля-Хензеля по конфиг-ноге;")
    P("разница между ними есть цена межконфигового смешения. Независимых")
    P("наблюдений здесь пять лент, а не миллионы часов.")
    txt = "\n".join(L) + "\n"
    with open(REPORT, "w", encoding="utf-8") as fh:
        fh.write(txt)
    print(txt)
    return 0


# ------------------------------------------------------------ самопроверка --

def self_test() -> int:
    """Каждая проверка ловит ПОДСУНУТУЮ поломку, а не просто считает."""
    import numpy as np
    bad = 0

    def ok(cond, what):
        nonlocal bad
        if not cond:
            bad += 1
            print("  ПРОВАЛ: %s" % what)
        else:
            print("  ok: %s" % what)

    cum = [0.01, 0.03, 0.07, 0.15]
    H = 3600.0
    PER_LOT = 100.0

    # СИНТЕТИЧЕСКАЯ СТОРОНА С ИЗВЕСТНОЙ ИСТИНОЙ: (открытие, закрытие, лаги
    # колен от открытия) в часах. Корзина B закрывается СЕРЕДИНОЙ часа, а
    # внутри того же часа открывается и углубляется C - ровно тот случай, на
    # котором ломается приписывание часа по его НАЧАЛУ.
    B = [(0.0, 8.5, [2.0, 5.0]),          # levels 3
         (9.0, 20.3, []),                  # levels 1, закрылась в середине часа
         (20.5, 60.0, [0.2, 0.3]),         # levels 3, углубилась в тот же час
         (60.5, 100.0, [])]                # levels 1, калибровочный хвост
    levels = [1 + len(k) for _, _, k in B]
    opens = [o * H for o, _, _ in B]
    closes = [c * H for _, c, _ in B]

    def depth_at(t_h):
        for o, c, kn in B:
            if o <= t_h < c:
                return 1 + sum(1 for k in kn if o + k <= t_h)
        return None

    hep = np.arange(0.0, 100.0) * H
    mg = np.array([(PER_LOT * cum[depth_at(i + 1.0) - 1])
                   if depth_at(i + 1.0) else np.nan
                   for i in range(100)])

    # 1. ИСТИНА: строгий час восстанавливает известную траекторию точно.
    rows, tally = reconstruct(hep, mg, opens, closes, levels, cum)
    ok(tally["n"] == 4 and tally["exact"] == 4,
       "строгий час: траектория сошлась с levels у всех (%d из %d)"
       % (tally["exact"], tally["n"]))
    def traj(rows_, j):
        for dep, act, t_h, jj in rows_:
            if jj == j:
                return [int(x) for x in dep]
        return None

    ok(traj(rows, 0) == [1, 2, 2, 2, 3, 3, 3, 3],
       "глубины корзины 1 по часам восстановлены (%s)" % traj(rows, 0))
    ok(traj(rows, 2) == [3] * 38,
       "корзина 3 углубилась в свой первый час и это видно (первые %s)"
       % (traj(rows, 2) or [])[:4])

    # 2. ПОДСУНУТАЯ ПОЛОМКА A - ГРАНИЦА ЧАСА. Тот же материал, но час
    #    приписывается корзине по своему НАЧАЛУ: час 20..21 достаётся корзине
    #    2 (levels 1), хотя маржа на его конце уже от корзины 3 глубины 3.
    #    ЛОВИТСЯ НЕ СВЕРКОЙ С levels, А ТРАЕКТОРИЕЙ: отравленная калибровка
    #    занижает начало корзины 3, а её МАКСИМУМ потом всё равно сходится -
    #    то есть сверка максимума с полем levels такую поломку ПРОПУСКАЕТ, и
    #    это отдельное утверждение о слабости той сверки.
    r_l, t_l = reconstruct(hep, mg, opens, closes, levels, cum, strict=False)
    ok(traj(r_l, 2) is not None and traj(r_l, 2)[0] == 1,
       "поймана граница часа: дефектное приписывание занижает старт корзины 3 "
       "(%s)" % (traj(r_l, 2) or [])[:4])
    ok(t_l["exact"] == t_l["n"],
       "и сверка максимума с levels её НЕ ловит (%d из %d) - поэтому проверка "
       "идёт по траектории" % (t_l["exact"], t_l["n"]))

    # 3. ПОДСУНУТАЯ ПОЛОМКА B - КАЛИБРОВКА уехала на ступень лестницы.
    r_b, t_b = reconstruct(hep, mg, opens, closes, levels, cum,
                           calib_scale=cum[1] / cum[0])
    ok(t_b["exact"] < t_b["n"],
       "поймана уехавшая калибровка (сошлось %d из %d)"
       % (t_b["exact"], t_b["n"]))

    # 4. ПРИЗНАКИ И ИСХОД на известной траектории.
    dep = np.array([1, 1, 1, 2, 2, 4, 4])
    t_h = np.arange(1.0, 8.0)
    dwell, knee, deeper = arms(dep, t_h, 4)
    ok(list(knee) == [0, 0, 0, 1, 0, 2, 0],
       "колен за час: одиночное и каскад различены (%s)" % list(knee))
    ok(list(dwell) == [1.0, 2.0, 3.0, 0.0, 1.0, 0.0, 1.0],
       "выдержка на прежней глубине, от открытия корзины (%s)" % list(dwell))
    ok(list(deeper) == [1, 1, 1, 1, 1, 0, 0],
       "исход 'ушла глубже' строго в будущем (%s)" % list(deeper))

    # 5. ПОДСУНУТАЯ ПОЛОМКА C - исход подглядывает: 'глубже' объявлено по
    #    бегущему максимуму, а не по итогу. Тогда час прихода сам себе исход.
    peek = (np.maximum.accumulate(dep) > np.concatenate(([1], dep[:-1]))).astype(int)
    ok(list(peek) != list(deeper),
       "подглядывающий исход отличается от честного - поломка различима")

    # 6. ПОДСУНУТАЯ ПОЛОМКА D - СМЕШЕНИЕ КОНФИГОВ (парадокс Симпсона).
    #    В каждой страте рука проигрывает, объединённо - выигрывает.
    #    Рука проигрывает В КАЖДОЙ страте по 0.100, но сидит в страте с
    #    высокой базой - объединённый счёт выдаёт ей +0.391.
    cells = {
        "wide": ((100, 20), (1000, 300)),      # 0.200 против 0.300
        "tight": ((1000, 800), (100, 90)),     # 0.800 против 0.900
    }
    r = mh_shift(cells, pair_min=50)
    ok(r["pooled"] > 0 > r["mh"],
       "стратификация ловит смешение: объединённо %+.3f, внутри страт %+.3f"
       % (r["pooled"], r["mh"]))
    ok(r["strata"] == 2 and r["lose"] == 2 and r["win"] == 0,
       "парный счёт по стратам считает проигрыши (%d:%d из %d)"
       % (r["win"], r["lose"], r["strata"]))

    # 7. ПОДСУНУТАЯ ПОЛОМКА E - стратифицированная оценка ПОДМЕНЕНА объединённой.
    def mh_broken(cells):
        nhi = sum(c[0][0] for c in cells.values())
        dhi = sum(c[0][1] for c in cells.values())
        nlo = sum(c[1][0] for c in cells.values())
        dlo = sum(c[1][1] for c in cells.values())
        return dhi / nhi - dlo / nlo
    ok(abs(mh_broken(cells) - r["mh"]) > 0.05,
       "подмена стратифицированной оценки объединённой различима (%+.3f против %+.3f)"
       % (mh_broken(cells), r["mh"]))

    # 8. ВЫРОЖДЕННАЯ страта не входит в счёт.
    thin = dict(cells)
    thin["thin"] = ((2, 2), (3, 0))
    r2 = mh_shift(thin, pair_min=50)
    ok(r2["strata"] == 2, "страта в 2 наблюдения отброшена (страт %d)"
       % r2["strata"])

    print("самотест: %s" % ("ПРОВАЛОВ %d" % bad if bad else "всё зелено"))
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--cards", type=int, default=0)
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.run:
        run(a.cards)
    if a.report:
        return report()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
