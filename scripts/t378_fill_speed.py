# -*- coding: utf-8 -*-
"""T-378: СКОРОСТЬ НАБОРА ЛЕСТНИЦЫ ИЗ КАРТОЧЕК - БЕЗ ЕДИНОГО ПРОГОНА.

ОТКУДА ЗАДАЧА (оператор, 20.09.2026, дословно): "что если поискать эдж в
изучении времени жизни каждого колена? Есть ли зависимость между скоростью
открытия следующего колена (или колен) и происходящим после? Я осознаю что это
ретроспекция и порочный поиск будущего в данных прошлого, но это не отменяет
того, что мы можем попробовать нащупать факт резкой коррекции".

ЧТО РАЗВОДИТСЯ СРАЗУ. Самокритика оператора верна наполовину. Времена открытия
колен НАБЛЮДАЕМЫ В МОМЕНТ СОБЫТИЯ - бот знает их мгновенно, поэтому правило,
читающее их, есть УПРАВЛЕНИЕ, а не отбор, и запрет ранжирования (T-359) на него
не распространяется. Порочен ровно один шаг - выбор ПОРОГА по известному
исходу, - и лечится он предпроверкой на половинах окна в обе стороны
(scripts/rank_signal.py). Но в этом приборе есть ВТОРАЯ, более узкая порочность,
которой в заказе не было и которую прибор обязан назвать сам: величина, которую
он строит, считается В МОМЕНТ ЗАКРЫТИЯ корзины и по её ИТОГОВОЙ глубине. Она
описывает корзину, а не предсказывает её. См. раздел ГРАНИЦА в отчёте.

ДАННЫЕ. В карточке у цикла есть только уровень КОРЗИНЫ: close_reason,
close_time, closed, direction, levels, lifetime_hours, lot_seconds, open_time,
profit. ВРЕМЁН ОТКРЫТИЯ ОТДЕЛЬНЫХ КОЛЕН НЕТ, и вычислить их по ленте нельзя:
якорь следующего шага - ФАКТИЧЕСКАЯ цена исполнения предыдущего ордера
(_deepest_price, tick_core.py:2569), проскок накапливается (T-306, 15.09).

ТОЖДЕСТВО, НА КОТОРОМ СТОИТ ПРИБОР. Движок кладёт в lot_seconds сумму по ЖИВЫМ
ордерам корзины: SUM_k lot_k * (T - t_k) (tick_core.py:1796-1798), а в
lifetime_hours - (T - t_1). Лестница лотов конфига считается ТЕМ ЖЕ кодом, что
в движке (scripts/t363_geometry.ladder). Тогда для корзины глубины L

    C_L  = SUM_{k=1..L} lot_k              полный лот корзины
    w_k  = lot_k / C_L                     доля колена в лоте
    f    = lot_seconds / (C_L * (T - t_1)) = SUM_k w_k * (T - t_k)/(T - t_1)

    ЛАГ:  D = (1 - f) * lifetime_hours     = SUM_k w_k * (t_k - t_1)

f - ДОЛЯ ЗАПОЛНЕНИЯ, безразмерная, обязана лежать в (w_1, 1]; у корзины в одно
колено она РОВНО единица. D - лото-взвешенное среднее ОПОЗДАНИЕ колена от
первого, в часах: это и есть искомая "скорость набора", и, в отличие от f, она
НЕ содержит времени висения после набора. Обе величины - тождества, а не модели.

ЧТО D НЕ ЕСТЬ. Полный размах набора T_fill = t_L - t_1 из D не восстанавливается
однозначно, но зажимается между двух границ (обе - тождества):

    D / (1 - w_1)  <=  T_fill  <=  D / w_L

ПРОВЕРКИ ВМЕНЯЕМОСТИ, КОТОРЫЕ ПРИБОР ДЕЛАЕТ НАД САМИМ СОБОЙ (--self-test ловит
каждую подсунутой поломкой):
  * f == 1 РОВНО при L == 1 (иначе лестница или единицы времени неверны);
  * f <= 1 (нарушение = лестница НЕДОсчитана: гэповая ветка op_stop ставит
    колено с увеличенным лотом gap_lot_koef, T-363 видел превышение до 1.37);
  * f > w_1 (нарушение = лестница ПЕРЕсчитана: например у корзины был откус
    fuse/bite - levels считает откушенные колена, а lot_seconds их время нет).

    python -X utf8 scripts/t378_fill_speed.py --extract
    python -X utf8 scripts/t378_fill_speed.py --report
    python -X utf8 scripts/t378_fill_speed.py --self-test
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

#: пулы T-274: сто РАЗНЫХ конфигов одного символа на одном четырёхлетнем окне
POOLS = (
    ("AUDCAD", "run_catalog/T274_POOL_SELL_AUDCAD_PAD0p30"),
    ("EURCHF", "run_catalog/T274_POOL_SELL_EURCHF_PAD0p30"),
    ("EURGBP", "run_catalog/T274_POOL_BUY_EURGBP_PAD0p30"),
    ("GBPCHF", "run_catalog/T274_POOL_SELL_GBPCHF_PAD0p30"),
    ("NZDUSD", "run_catalog/T274_POOL_BUY_NZDUSD_PAD0p30"),
)

CACHE = os.path.join(ROOT, "docs", "reports", "T378_fill_speed.json")
NPZ = os.path.join(ROOT, "docs", "reports", "T378_fill_speed.npz")
REPORT = os.path.join(ROOT, "docs", "reports", "T378_fill_speed.txt")
KNEES = os.path.join(ROOT, "docs", "reports", "T378_knees.npz")
KNEE_CACHE = os.path.join(ROOT, "docs", "reports", "T378_knees.json")
KNEE_REPORT = os.path.join(ROOT, "docs", "reports", "T378_knees.txt")

HANG_H = 720.0          # висяк: жизнь свыше 30 суток (определение проекта)
EPS = 1e-9


# ----------------------------------------------------------------- тождества --

def fill_of(lot_seconds: float, lifetime_hours: float, cum_lot: float) -> float:
    """f = lot_seconds / (C_L * lifetime_s). Единицы: СЕКУНДЫ в знаменателе."""
    den = cum_lot * lifetime_hours * 3600.0
    return (lot_seconds / den) if den > 0 else float("nan")


def lag_of(fill: float, lifetime_hours: float) -> float:
    """D = (1 - f) * lifetime, часы: лото-взвешенное опоздание колена."""
    return (1.0 - fill) * lifetime_hours


def span_bracket(lag_h: float, w1: float, wl: float):
    """Зажим полного размаха набора t_L - t_1 (обе границы - тождества)."""
    lo = lag_h / (1.0 - w1) if (1.0 - w1) > 0 else float("nan")
    hi = lag_h / wl if wl > 0 else float("nan")
    return lo, hi


def sanity(rows) -> dict:
    """Счёт нарушений трёх обязательных свойств доли заполнения.

    rows: последовательность (fill, levels, w1). Возвращает счётчики - НЕ
    правит и не сглаживает ничего: нарушение это сообщение о неверной лестнице.
    """
    n = over = under = one_bad = nan = 0
    worst_over = 0.0
    worst_under = 1.0
    for f, lv, w1 in rows:
        n += 1
        if f != f:
            nan += 1
            continue
        if f > 1.0 + 1e-9:
            over += 1
            worst_over = max(worst_over, f)
        if f <= w1 - 1e-9:
            under += 1
            worst_under = min(worst_under, f / w1 if w1 else 1.0)
        if int(lv) == 1 and abs(f - 1.0) > 1e-6:
            one_bad += 1
    return {"n": n, "over1": over, "under_w1": under, "L1_not_one": one_bad,
            "nan": nan, "worst_over": round(worst_over, 4),
            "worst_under_ratio": round(worst_under, 4)}


# -------------------------------------------------------------- чтение карточек --

def ladder_of(cfg: dict, side: str):
    """Лестница конфига стороны: (lots[], cum[]) - код движка, без прогона."""
    import t363_geometry as G
    lad = G.ladder(G.eng_of(cfg, side))
    lots = lad["lots"]
    cum, s = [], 0.0
    for x in lots:
        s += x
        cum.append(s)
    return lots, cum


def extract(limit_cards: int = 0) -> dict:
    """Все корзины пулов T-274 -> компактные массивы. Только чтение."""
    import numpy as np
    from python_bridge.catalog import cardfile

    cols = {k: [] for k in ("leg", "cfg", "lev", "life", "ls", "prof",
                            "open_ep", "close_ep", "fill", "lag", "w1", "wl")}
    legs, consts = [], {"guard_bite": set(), "gap_control": set(),
                        "max_open": set(), "close_reason": {}}
    cards_read = 0
    for symbol, rel in POOLS:
        d = os.path.join(ROOT, rel)
        paths = cardfile.card_paths(d)
        if limit_cards:
            paths = paths[:limit_cards]
        for ci, p in enumerate(paths):
            card = cardfile.read_json(p)
            cfg = card.get("config") or {}
            pl = card.get("payload") or {}
            cyc = pl.get("cycles") or []
            consts["guard_bite"].add(cfg.get("guard_bite_by_drawdown_percent"))
            consts["gap_control"].add(cfg.get("gap_control"))
            cards_read += 1
            for side, want in (("buy", 1), ("sell", -1)):
                lots, cum = ladder_of(cfg, side)
                if not cum:
                    continue
                consts["max_open"].add(len(cum))
                leg = "%s %s" % (symbol, side)
                if leg not in legs:
                    legs.append(leg)
                li = legs.index(leg)
                for c in cyc:
                    if int(c.get("direction") or 0) != want:
                        continue
                    r = c.get("close_reason") or "-"
                    consts["close_reason"][r] = consts["close_reason"].get(r, 0) + 1
                    if not c.get("closed"):
                        continue
                    lv = int(c.get("levels") or 0)
                    lt = float(c.get("lifetime_hours") or 0.0)
                    ls = c.get("lot_seconds")
                    if lv < 1 or lv > len(cum) or lt <= 0 or ls is None:
                        continue
                    f = fill_of(float(ls), lt, cum[lv - 1])
                    cols["leg"].append(li)
                    cols["cfg"].append(ci)
                    cols["lev"].append(lv)
                    cols["life"].append(lt)
                    cols["ls"].append(float(ls))
                    cols["prof"].append(float(c.get("profit") or 0.0))
                    cols["open_ep"].append(_epoch(c.get("open_time")))
                    cols["close_ep"].append(_epoch(c.get("close_time")))
                    cols["fill"].append(f)
                    cols["lag"].append(lag_of(f, lt))
                    cols["w1"].append(lots[0] / cum[lv - 1])
                    cols["wl"].append(lots[lv - 1] / cum[lv - 1])
        print("  %s: карточек %d, корзин всего %d"
              % (symbol, len(paths), len(cols["leg"])), flush=True)

    arr = {k: np.asarray(v, dtype=("int32" if k in ("leg", "cfg", "lev") else "float64"))
           for k, v in cols.items()}
    np.savez_compressed(NPZ, legs=np.asarray(legs), **arr)
    meta = {"cards": cards_read, "baskets": int(arr["leg"].size),
            "legs": legs,
            "guard_bite": sorted(str(x) for x in consts["guard_bite"]),
            "gap_control": sorted(str(x) for x in consts["gap_control"]),
            "max_open_orders": sorted(consts["max_open"]),
            "close_reason": consts["close_reason"]}
    with open(CACHE, "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=1)
    print("сохранено: %s (%d корзин)" % (NPZ, arr["leg"].size))
    return meta


def _epoch(iso) -> float:
    import numpy as np
    if not iso:
        return float("nan")
    return float(np.array([iso], dtype="datetime64[ns]")
                 .astype("datetime64[s]").astype("int64")[0])


# ------------------------------------------- ЧАСОВАЯ ГЛУБИНА ИЗ КРИВОЙ МАРЖИ --
#
# ПОЧЕМУ ЭТА ПОЛОВИНА ПРИБОРА ВООБЩЕ ЕСТЬ. Доля заполнения f считается В МОМЕНТ
# ЗАКРЫТИЯ и по ИТОГОВОЙ глубине - ею нельзя предсказывать глубину, потому что
# она сама из неё сделана. Но в карточке есть hourly_curves[side].margin_close:
# маржа стороны на закрытии каждого часа. Внутри символа она пропорциональна
# ОТКРЫТОМУ ЛОТУ стороны (T-363 мерил: corr(log) = 0.9999), а открытый лот у
# сеточной корзины принимает ровно значения лестницы C_1 < C_2 < ... Значит
# глубина восстанавливается ПОЧАСОВО, а с ней - времена достижения колен,
# наблюдаемые В МОМЕНТ СОБЫТИЯ. Это уже управление, а не отбор.
#
# ЧТО ЗДЕСЬ МОЖЕТ СЛОМАТЬСЯ И КАК ЭТО ПРОВЕРЯЕТСЯ. Коэффициент "маржа на лот"
# плывёт с курсом за четыре года, поэтому он не константа, а интерполяция по
# часам, проведённым внутри корзин глубины 1 (их десятки тысяч). Проверка не
# гипотетическая: восстановленная МАКСИМАЛЬНАЯ глубина корзины сверяется с
# полем levels той же карточки, и доля совпадений печатается в отчёте.

def hourly_depth(pl: dict, cfg: dict, side: str, want: int, cum):
    """Времена достижения колен для каждой корзины стороны, по часам.

    Возвращает список строк (одна на пару корзина-колено) и счётчик сверки
    восстановленной максимальной глубины с полем levels.
    """
    import numpy as np
    key = "long" if want == 1 else "short"
    hc = (pl.get("hourly_curves") or {}).get(key) or {}
    hep = np.asarray(hc.get("hour_epoch") or [], dtype=float)
    if hep.size == 0:
        return [], {"n": 0, "exact": 0, "low": 0, "high": 0}
    mg = np.asarray([np.nan if v is None else float(v)
                     for v in (hc.get("margin_close") or [])], dtype=float)
    cyc = [c for c in (pl.get("cycles") or [])
           if int(c.get("direction") or 0) == want and c.get("closed")]
    if not cyc:
        return [], {"n": 0, "exact": 0, "low": 0, "high": 0}
    o = np.array([_epoch(c.get("open_time")) for c in cyc])
    cl = np.array([_epoch(c.get("close_time")) for c in cyc])
    lv = np.array([int(c.get("levels") or 0) for c in cyc])
    order = np.argsort(o)
    o, cl, lv = o[order], cl[order], lv[order]
    cyc = [cyc[i] for i in order]

    idx = np.searchsorted(o, hep, side="right") - 1
    okc = idx >= 0
    ii = np.clip(idx, 0, len(cl) - 1)
    inside = okc & (hep < cl[ii]) & np.isfinite(mg)
    # КАЛИБРОВКА: часы внутри корзин глубины 1 дают маржу на лот в это время
    m1 = inside & (lv[ii] == 1)
    if m1.sum() < 20:
        return [], {"n": 0, "exact": 0, "low": 0, "high": 0}
    c_h = np.interp(hep, hep[m1], mg[m1] / cum[0])
    with np.errstate(all="ignore"):
        lr = np.log(np.maximum(mg / np.maximum(c_h, 1e-12), 1e-9))
    lc = np.log(np.asarray(cum, dtype=float))
    depth = np.abs(lr[:, None] - lc[None, :]).argmin(axis=1) + 1

    rows = []
    tally = {"n": 0, "exact": 0, "low": 0, "high": 0}
    for j, c0 in enumerate(cyc):
        h = np.nonzero(inside & (ii == j))[0]
        if h.size == 0:
            continue
        # ИСТИННАЯ глубина корзины не убывает: бегущий максимум чинит шум и
        # ничего не выдумывает - вниз маржа внутри корзины не ходит.
        dep = np.maximum.accumulate(depth[h])
        rec, act = int(dep.max()), int(lv[j])
        tally["n"] += 1
        tally["exact"] += int(rec == act)
        tally["low"] += int(rec < act)
        tally["high"] += int(rec > act)
        # час записан меткой НАЧАЛА, а маржа снята на его ЗАКРЫТИИ
        t_h = (hep[h] + 3600.0 - o[j]) / 3600.0
        # СОБЫТИЕ - ЧАСОВОЕ ЗАКРЫТИЕ, А НЕ КОЛЕНО, и это не придирка, а
        # починка собственной поломки. Если за один час глубина прыгнула с 2
        # на 5, то у "колен" 3 и 4 исход "ушла глубже" ИСТИНЕН ПО ПОСТРОЕНИЮ:
        # колено 5 уже открыто в тот же час. Первая редакция прибора считала
        # их наравне с прочими и получала +0.084 к вероятности уйти глубже.
        # Поэтому строка выпускается ТОЛЬКО на глубину, ФАКТИЧЕСКИ ВИДНУЮ на
        # закрытии часа (вершину прыжка), а промежуточные не выпускаются.
        prev_k, prev_v = 0, int(dep[0])
        for k in range(1, len(dep)):
            v, v0 = int(dep[k]), int(dep[k - 1])
            if v == v0:
                continue
            if v > act:                     # вершина выше поля levels - шум
                break
            rows.append((v, float(t_h[k]), float(t_h[k] - t_h[prev_k]),
                         v - v0, act, float(lv[j]),
                         float(c0.get("lifetime_hours") or 0.0),
                         float(c0.get("profit") or 0.0),
                         float(cl[j]), float(o[j]), 0))
            prev_k, prev_v = k, v
        # ДЫРА, КОТОРУЮ НЕЛЬЗЯ ЗАМОЛЧАТЬ: последние колена могли открыться и
        # закрыться внутри ОДНОГО последнего часа - часового закрытия на них
        # не пришлось. Это ровно БЫСТРЫЕ события с исходом "глубже НЕ ушла",
        # и их пропуск завышает сигнал. Строка выпускается с меткой imp=1,
        # отчёт считает вердикт и с ней, и без неё.
        if prev_v < act:
            lifetime = float(c0.get("lifetime_hours") or 0.0)
            rows.append((act, lifetime, lifetime - float(t_h[prev_k]),
                         act - prev_v, act, float(lv[j]), lifetime,
                         float(c0.get("profit") or 0.0),
                         float(cl[j]), float(o[j]), 1))
    return rows, tally


def extract_knees(limit_cards: int = 0) -> dict:
    """Одна строка на пару (корзина, достигнутое колено). Только чтение."""
    import numpy as np
    from python_bridge.catalog import cardfile
    cols = {k: [] for k in ("leg", "cfg", "d", "age", "dt", "jump", "final",
                            "life", "prof", "close_ep", "open_ep", "imp")}
    legs, tal = [], {"n": 0, "exact": 0, "low": 0, "high": 0}
    per_leg = {}
    for symbol, rel in POOLS:
        paths = cardfile.card_paths(os.path.join(ROOT, rel))
        if limit_cards:
            paths = paths[:limit_cards]
        for ci, p in enumerate(paths):
            card = cardfile.read_json(p)
            cfg, pl = card.get("config") or {}, card.get("payload") or {}
            for side, want in (("buy", 1), ("sell", -1)):
                _, cum = ladder_of(cfg, side)
                if not cum:
                    continue
                leg = "%s %s" % (symbol, side)
                if leg not in legs:
                    legs.append(leg)
                    per_leg[leg] = {"n": 0, "exact": 0, "low": 0, "high": 0}
                li = legs.index(leg)
                rows, t = hourly_depth(pl, cfg, side, want, cum)
                for k in t:
                    tal[k] += t[k]
                    per_leg[leg][k] += t[k]
                for r in rows:
                    cols["leg"].append(li)
                    cols["cfg"].append(ci)
                    cols["d"].append(r[0])
                    cols["age"].append(r[1])
                    cols["dt"].append(r[2])
                    cols["jump"].append(r[3])
                    cols["final"].append(r[4])
                    cols["life"].append(r[6])
                    cols["prof"].append(r[7])
                    cols["close_ep"].append(r[8])
                    cols["open_ep"].append(r[9])
                    cols["imp"].append(r[10])
        print("  %s: карточек %d, событий колен %d"
              % (symbol, len(paths), len(cols["leg"])), flush=True)
    arr = {k: np.asarray(v, dtype=("int32" if k in ("leg", "cfg", "d", "final", "jump", "imp")
                                   else "float64")) for k, v in cols.items()}
    np.savez_compressed(KNEES, legs=np.asarray(legs), **arr)
    meta = {"events": int(arr["leg"].size), "tally": tal,
            "per_leg": per_leg, "legs": legs}
    with open(KNEE_CACHE, "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=1)
    print("сверка восстановленной глубины с levels: точно %d из %d (%.1f%%), "
          "ниже %d, выше %d"
          % (tal["exact"], tal["n"], 100.0 * tal["exact"] / max(1, tal["n"]),
             tal["low"], tal["high"]))
    return meta


# ------------------------------------------- ЧАСОВОЙ СРЕЗ БЕЗ ЦЕНЗУРИРОВАНИЯ --
#
# ТРЕТЬЯ РЕДАКЦИЯ, И ПРИЧИНА У НЕЁ ОДНА. Событие "приход на колено" ОТБИРАЕТСЯ
# тем, что случилось дальше: если сразу после прихода корзина закрылась или
# ушла глубже ВНУТРИ того же часа, часового закрытия на этот приход не
# пришлось, и событие в выборку не попало. Оба исхода цензурируются, но
# достроить по карточке можно только ОДИН из них (итоговую глубину мы знаем,
# промежуточную - нет). Отсюда две таблицы раздела 2 с разным ЗНАКОМ: одна
# теряет быстрые-и-закрывшиеся, другая добавляет их и не добавляет
# быстрых-и-ушедших-глубже.
#
# ЦЕНЗУРИРОВАНИЯ НЕТ, если выборка - КАЖДОЕ ЧАСОВОЕ ЗАКРЫТИЕ внутри корзины, а
# не только те, на которых глубина выросла. Состояние на закрытии часа
# наблюдаемо целиком (глубина, сколько колен пришло за этот час, сколько часов
# стоим на месте), исход строго в будущем, и попадание в выборку от исхода не
# зависит: час либо был, либо нет. Это и есть та выборка, на которой решение
# принимал бы живой бот.
#
# Строк здесь 30+ миллионов, поэтому наружу выходят не строки, а счётчики.

KB = ("колен 0", "колено 1", "колен >=2")
DWB = ("стоим 1ч", "2-6ч", "7-24ч", ">24ч")
HOURS_CACHE = os.path.join(ROOT, "docs", "reports", "T378_hours.json")
HOUR_REPORT = os.path.join(ROOT, "docs", "reports", "T378_hours.txt")
DMAX = 16


def extract_hours(limit_cards: int = 0) -> dict:
    """Счётчики по ВСЕМ часовым закрытиям внутри корзин. Только чтение."""
    import numpy as np
    from python_bridge.catalog import cardfile
    shape_k = (10, 2, DMAX, 3)
    shape_w = (10, 2, DMAX, 4)
    n_k = np.zeros(shape_k, dtype="int64")
    dp_k = np.zeros(shape_k, dtype="int64")
    rest_k = np.zeros(shape_k, dtype="float64")
    n_w = np.zeros(shape_w, dtype="int64")
    dp_w = np.zeros(shape_w, dtype="int64")
    n_e = np.zeros(shape_k, dtype="int64")
    dp_e = np.zeros(shape_k, dtype="int64")
    n_we = np.zeros(shape_w, dtype="int64")
    dp_we = np.zeros(shape_w, dtype="int64")
    legs = []
    for symbol, rel in POOLS:
        paths = cardfile.card_paths(os.path.join(ROOT, rel))
        if limit_cards:
            paths = paths[:limit_cards]
        for p in paths:
            card = cardfile.read_json(p)
            cfg, pl = card.get("config") or {}, card.get("payload") or {}
            for side, want in (("buy", 1), ("sell", -1)):
                _, cum = ladder_of(cfg, side)
                if not cum:
                    continue
                leg = "%s %s" % (symbol, side)
                if leg not in legs:
                    legs.append(leg)
                li = legs.index(leg)
                for dep, act, t_h, life, half, exact in _hour_states(
                        pl, cfg, want, cum):
                    if dep.size == 0:
                        continue
                    k = np.diff(np.concatenate(([1], dep)))
                    kb = np.where(k <= 0, 0, np.where(k == 1, 1, 2))
                    # индекс последнего часа, когда глубина менялась
                    ix = np.maximum.accumulate(
                        np.where(k != 0, np.arange(dep.size), -1))
                    base = np.where(ix >= 0, t_h[np.maximum(ix, 0)], 0.0)
                    dwell = t_h - base
                    wb = np.where(dwell <= 1.0, 0,
                                  np.where(dwell <= 6.0, 1,
                                           np.where(dwell <= 24.0, 2, 3)))
                    dd = np.clip(dep, 0, DMAX - 1)
                    de = (act > dep).astype("int64")
                    np.add.at(n_k, (li, half, dd, kb), 1)
                    np.add.at(dp_k, (li, half, dd, kb), de)
                    np.add.at(rest_k, (li, half, dd, kb), life - t_h)
                    np.add.at(n_w, (li, half, dd, wb), 1)
                    np.add.at(dp_w, (li, half, dd, wb), de)
                    if exact:
                        np.add.at(n_e, (li, half, dd, kb), 1)
                        np.add.at(dp_e, (li, half, dd, kb), de)
                        np.add.at(n_we, (li, half, dd, wb), 1)
                        np.add.at(dp_we, (li, half, dd, wb), de)
        print("  %s: карточек %d" % (symbol, len(paths)), flush=True)
    meta = {"legs": legs, "n_k": n_k.tolist(), "dp_k": dp_k.tolist(),
            "rest_k": rest_k.tolist(), "n_w": n_w.tolist(),
            "dp_w": dp_w.tolist(), "n_e": n_e.tolist(),
            "dp_e": dp_e.tolist(), "n_we": n_we.tolist(),
            "dp_we": dp_we.tolist(), "hours": int(n_k.sum())}
    with open(HOURS_CACHE, "w", encoding="utf-8") as fh:
        json.dump(meta, fh)
    print("часовых закрытий внутри корзин: %d" % meta["hours"])
    return meta


def _hour_states(pl, cfg, want, cum):
    """(глубина по часам, итоговая глубина, часы от открытия, жизнь, половина)."""
    import numpy as np
    key = "long" if want == 1 else "short"
    hc = (pl.get("hourly_curves") or {}).get(key) or {}
    hep = np.asarray(hc.get("hour_epoch") or [], dtype=float)
    if hep.size == 0:
        return
    mg = np.asarray([np.nan if v is None else float(v)
                     for v in (hc.get("margin_close") or [])], dtype=float)
    cyc = [c for c in (pl.get("cycles") or [])
           if int(c.get("direction") or 0) == want and c.get("closed")]
    if not cyc:
        return
    o = np.array([_epoch(c.get("open_time")) for c in cyc])
    cl = np.array([_epoch(c.get("close_time")) for c in cyc])
    lv = np.array([int(c.get("levels") or 0) for c in cyc])
    order = np.argsort(o)
    o, cl, lv = o[order], cl[order], lv[order]
    cyc = [cyc[i] for i in order]
    mid = 0.5 * (hep[0] + hep[-1])
    idx = np.searchsorted(o, hep, side="right") - 1
    okc = idx >= 0
    ii = np.clip(idx, 0, len(cl) - 1)
    inside = okc & (hep < cl[ii]) & np.isfinite(mg)
    m1 = inside & (lv[ii] == 1)
    if m1.sum() < 20:
        return
    c_h = np.interp(hep, hep[m1], mg[m1] / cum[0])
    with np.errstate(all="ignore"):
        lr = np.log(np.maximum(mg / np.maximum(c_h, 1e-12), 1e-9))
    depth = np.abs(lr[:, None] - np.log(np.asarray(cum, dtype=float))[None, :]
                   ).argmin(axis=1) + 1
    for j, c0 in enumerate(cyc):
        h = np.nonzero(inside & (ii == j))[0]
        if h.size == 0:
            continue
        raw = np.maximum.accumulate(depth[h])
        dep = np.minimum(raw, int(lv[j]))
        t_h = (hep[h] + 3600.0 - o[j]) / 3600.0
        # СТРОГИЙ НАБОР: восстановленная траектория сошлась с полем levels
        # РОВНО. Иначе классификатор мог перечитать глубину, бегущий максимум
        # это закрепил, и получился ФАЛЬШИВЫЙ каскад с исходом "глубже не
        # ушла" по построению - ровно тот знак, который мы и меряем.
        yield (dep, int(lv[j]), t_h,
               float(c0.get("lifetime_hours") or 0.0),
               0 if o[j] < mid else 1, int(raw.max()) == int(lv[j]))


def hour_report() -> int:
    """table:ok - таблица парная по ногам, столбец наблюдений на месте.

    rank:ok - ни одного отбора: порог "колен за час" дан разрешением кривой.
    """
    import numpy as np
    m = json.load(open(HOURS_CACHE, encoding="utf-8"))
    legs = m["legs"]
    n_k = np.asarray(m["n_k"])
    dp_k = np.asarray(m["dp_k"])
    rest_k = np.asarray(m["rest_k"])
    n_w = np.asarray(m["n_w"])
    dp_w = np.asarray(m["dp_w"])
    L = []
    P = L.append
    P("T-378: ЧАСОВОЙ СРЕЗ - ВЫБОРКА, КОТОРУЮ НЕЛЬЗЯ ОТЦЕНЗУРИРОВАТЬ")
    P("=" * 78)
    P("")
    P("Наблюдение = ОДНО часовое закрытие внутри живой корзины, всего %d."
      % int(n_k.sum()))
    P("Состояние на нём наблюдаемо целиком: глубина, сколько колен пришло за")
    P("этот час, сколько часов сторона стоит на месте. Исход - ушла ли корзина")
    P("глубже ПОСЛЕ. Попадание в выборку от исхода не зависит, и этим срез")
    P("отличается от 'событий прихода': те отбирались тем, что случилось")
    P("дальше, и давали противоположный знак в зависимости от способа счёта.")
    P("")
    P("1. ВЕРДИКТ: КОЛЕН ЗА ЧАС ПРОТИВ ГЛУБИНЫ (контроль)")
    P("-" * 78)
    P("%4s %11s %9s %9s %11s %9s %11s %9s %11s"
      % ("d", "часов", "контроль", "колен 0", "P|0", "колено 1", "P|1",
         "колен>=2", "P|>=2"))
    for dd in range(2, 12):
        n = n_k[:, :, dd, :].sum(axis=(0, 1))
        dpv = dp_k[:, :, dd, :].sum(axis=(0, 1))
        if n.sum() < 500 or n[2] < 50:
            continue
        P("%4d %11d %9.3f %9d %11.3f %9d %11.3f %9d %11.3f"
          % (dd, int(n.sum()), float(dpv.sum()) / float(n.sum()),
             int(n[0]), dpv[0] / max(1, n[0]),
             int(n[1]), dpv[1] / max(1, n[1]),
             int(n[2]), dpv[2] / max(1, n[2])))
    P("")
    P("2. ПАРНЫЙ СЧЁТ ПО НОГАМ: 'колен >= 2 за час' против 'колено 1'")
    P("-" * 78)
    P("%4s %10s %10s %10s %10s %12s %14s"
      % ("d", "часов>=2", "часов=1", "выиграла", "проиграла", "вничью",
         "медиана сдв"))
    for dd in range(2, 11):
        w = l_ = tie = 0
        sh = []
        na = nb = 0
        for li in range(len(legs)):
            n = n_k[li, :, dd, :].sum(axis=0)
            dpv = dp_k[li, :, dd, :].sum(axis=0)
            if n[2] < 30 or n[1] < 30:
                continue
            pa, pb = dpv[2] / n[2], dpv[1] / n[1]
            na += int(n[2])
            nb += int(n[1])
            sh.append(pa - pb)
            if abs(pa - pb) < 0.02:
                tie += 1
            elif pa > pb:
                w += 1
            else:
                l_ += 1
        if sh:
            P("%4d %10d %10d %10d %10d %12d %14.3f"
              % (dd, na, nb, w, l_, tie, float(np.median(sh))))
    P("")
    P("3. ЗНАК ПРАВИЛА НА ОБЕИХ ПОЛОВИНАХ ОКНА")
    P("-" * 78)
    P("%4s %8s %12s %12s %14s" % ("d", "ног", "плюс на A", "плюс на B",
                                  "знак совпал"))
    for dd in range(2, 11):
        aa, bb = [], []
        for li in range(len(legs)):
            v = []
            okl = True
            for hf in (0, 1):
                n, dpv = n_k[li, hf, dd, :], dp_k[li, hf, dd, :]
                if n[2] < 25 or n[1] < 25:
                    okl = False
                    break
                v.append(dpv[2] / n[2] - dpv[1] / n[1])
            if okl:
                aa.append(v[0])
                bb.append(v[1])
        if len(aa) >= 4:
            P("%4d %8d %12d %12d %14d"
              % (dd, len(aa), sum(1 for x in aa if x > 0),
                 sum(1 for y in bb if y > 0),
                 sum(1 for x, y in zip(aa, bb) if (x > 0) == (y > 0))))
    P("")
    P("3b. СТРОГИЙ НАБОР: ТОЛЬКО КОРЗИНЫ, ГДЕ ТРАЕКТОРИЯ СОШЛАСЬ С КАРТОЧКОЙ")
    P("-" * 78)
    P("Опасность, которую этот срез снимает: если классификатор ПЕРЕЧИТАЛ")
    P("глубину на одном шумном часе, бегущий максимум это закрепил - вышел бы")
    P("фальшивый каскад с исходом 'глубже не ушла' ПО ПОСТРОЕНИЮ, то есть ровно")
    P("тот знак, который мы меряем. Здесь остаются только корзины, у которых")
    P("восстановленная максимальная глубина совпала с levels РОВНО.")
    n_e = np.asarray(m["n_e"])
    dp_e = np.asarray(m["dp_e"])
    P("часов в строгом наборе %d из %d (%.1f%%)"
      % (int(n_e.sum()), int(n_k.sum()), 100.0 * n_e.sum() / max(1, n_k.sum())))
    P("%4s %11s %9s %11s %11s %11s %10s"
      % ("d", "часов", "контроль", "P|0", "P|1", "P|>=2", "сдвиг >=2/1"))
    for dd in range(2, 12):
        n = n_e[:, :, dd, :].sum(axis=(0, 1))
        dpv = dp_e[:, :, dd, :].sum(axis=(0, 1))
        if n.sum() < 500 or n[2] < 50:
            continue
        P("%4d %11d %9.3f %11.3f %11.3f %11.3f %+10.3f"
          % (dd, int(n.sum()), float(dpv.sum()) / float(n.sum()),
             dpv[0] / max(1, n[0]), dpv[1] / max(1, n[1]),
             dpv[2] / max(1, n[2]),
             dpv[2] / max(1, n[2]) - dpv[1] / max(1, n[1])))
    P("")
    P("%4s %10s %10s %10s %10s %12s %14s"
      % ("d", "часов>=2", "часов=1", "выиграла", "проиграла", "вничью",
         "медиана сдв"))
    for dd in range(2, 11):
        w = l_ = tie = 0
        sh = []
        na = nb = 0
        for li in range(len(legs)):
            n = n_e[li, :, dd, :].sum(axis=0)
            dpv = dp_e[li, :, dd, :].sum(axis=0)
            if n[2] < 30 or n[1] < 30:
                continue
            pa, pb = dpv[2] / n[2], dpv[1] / n[1]
            na += int(n[2])
            nb += int(n[1])
            sh.append(pa - pb)
            if abs(pa - pb) < 0.02:
                tie += 1
            elif pa > pb:
                w += 1
            else:
                l_ += 1
        if sh:
            P("%4d %10d %10d %10d %10d %12d %14.3f"
              % (dd, na, nb, w, l_, tie, float(np.median(sh))))
    P("")
    P("4. ВТОРОЙ ПРИЗНАК: СКОЛЬКО ЧАСОВ СТОРОНА СТОИТ НА МЕСТЕ")
    P("-" * 78)
    P("%4s %11s %9s %11s %11s %11s %11s"
      % ("d", "часов", "контроль", "P|1ч", "P|2-6ч", "P|7-24ч", "P|>24ч"))
    for dd in range(2, 12):
        n = n_w[:, :, dd, :].sum(axis=(0, 1))
        dpv = dp_w[:, :, dd, :].sum(axis=(0, 1))
        if n.sum() < 500:
            continue
        P("%4d %11d %9.3f %11.3f %11.3f %11.3f %11.3f"
          % (dd, int(n.sum()), float(dpv.sum()) / float(n.sum()),
             dpv[0] / max(1, n[0]), dpv[1] / max(1, n[1]),
             dpv[2] / max(1, n[2]), dpv[3] / max(1, n[3])))
    P("")
    P("4b. ВЫДЕРЖКА НА СТРОГОМ НАБОРЕ, С ПАРНЫМ СЧЁТОМ ПО НОГАМ")
    P("-" * 78)
    n_we = np.asarray(m["n_we"])
    dp_we = np.asarray(m["dp_we"])
    P("%4s %11s %9s %11s %11s %11s %11s %10s"
      % ("d", "часов", "контроль", "P|1ч", "P|2-6ч", "P|7-24ч", "P|>24ч",
         "1ч - >24ч"))
    for dd in range(2, 12):
        n = n_we[:, :, dd, :].sum(axis=(0, 1))
        dpv = dp_we[:, :, dd, :].sum(axis=(0, 1))
        if n.sum() < 500 or min(n) < 50:
            continue
        P("%4d %11d %9.3f %11.3f %11.3f %11.3f %11.3f %+10.3f"
          % (dd, int(n.sum()), float(dpv.sum()) / float(n.sum()),
             dpv[0] / n[0], dpv[1] / n[1], dpv[2] / n[2], dpv[3] / n[3],
             dpv[0] / n[0] - dpv[3] / n[3]))
    P("")
    P("%4s %10s %10s %10s %10s %12s %12s %12s"
      % ("d", "часов 1ч", "часов>24ч", "выиграла", "проиграла", "вничью",
         "плюс на A", "плюс на B"))
    for dd in range(2, 12):
        w = l_ = tie = 0
        na = nb = 0
        pa_h = [0, 0]
        for li in range(len(legs)):
            n = n_we[li, :, dd, :].sum(axis=0)
            dpv = dp_we[li, :, dd, :].sum(axis=0)
            if n[0] < 30 or n[3] < 30:
                continue
            pa, pb = dpv[0] / n[0], dpv[3] / n[3]
            na += int(n[0])
            nb += int(n[3])
            if abs(pa - pb) < 0.02:
                tie += 1
            elif pa > pb:
                w += 1
            else:
                l_ += 1
            for hf in (0, 1):
                nn, dd2 = n_we[li, hf, dd, :], dp_we[li, hf, dd, :]
                if nn[0] >= 25 and nn[3] >= 25:
                    pa_h[hf] += int(dd2[0] / nn[0] > dd2[3] / nn[3])
        if w + l_ + tie:
            P("%4d %10d %10d %10d %10d %12d %12d %12d"
              % (dd, na, nb, w, l_, tie, pa_h[0], pa_h[1]))
    P("")
    P("5. СКОЛЬКО ЖИТЬ ОСТАЛОСЬ (среднее, часы)")
    P("-" * 78)
    P("%4s %11s %11s %11s %11s"
      % ("d", "часов", "ост|колен 0", "ост|колено 1", "ост|колен>=2"))
    for dd in range(2, 12):
        n = n_k[:, :, dd, :].sum(axis=(0, 1))
        r = rest_k[:, :, dd, :].sum(axis=(0, 1))
        if n.sum() < 500 or n[2] < 50:
            continue
        P("%4d %11d %11.1f %11.1f %11.1f"
          % (dd, int(n.sum()), r[0] / max(1, n[0]), r[1] / max(1, n[1]),
             r[2] / max(1, n[2])))
    P("")
    txt = "\n".join(L) + "\n"
    with open(HOUR_REPORT, "w", encoding="utf-8") as fh:
        fh.write(txt)
    print(txt)
    return 0


# ------------------------------------------------------------------ самотест --

def self_test() -> int:
    """Каждая проверка ловит ПОДСУНУТУЮ поломку, а не просто считает."""
    bad = 0

    def ok(cond, what):
        nonlocal bad
        if not cond:
            bad += 1
            print("  ПРОВАЛ: %s" % what)
        else:
            print("  ok: %s" % what)

    # 1. ТОЖДЕСТВО на синтетической корзине с ИЗВЕСТНЫМИ временами колен.
    lots = [0.01, 0.02, 0.04, 0.08]
    t = [0.0, 3.0, 5.0, 9.0]          # часы от открытия корзины
    T = 20.0                          # закрытие, часы
    cum = sum(lots)
    ls = sum(l * (T - tk) * 3600.0 for l, tk in zip(lots, t))
    f = fill_of(ls, T, cum)
    want_f = sum(l * (T - tk) for l, tk in zip(lots, t)) / (cum * T)
    ok(abs(f - want_f) < 1e-12, "f совпал с тождеством (%.9f)" % f)
    want_D = sum(l * tk for l, tk in zip(lots, t)) / cum
    ok(abs(lag_of(f, T) - want_D) < 1e-9,
       "D = лото-взвешенное опоздание (%.6f ч)" % want_D)

    # 2. КОРЗИНА В ОДНО КОЛЕНО - РОВНО единица.
    ok(abs(fill_of(0.01 * 7.0 * 3600.0, 7.0, 0.01) - 1.0) < 1e-12,
       "L=1 даёт f == 1 ровно")

    # 3. ПОДСУНУТАЯ ПОЛОМКА A: лестница НЕДОсчитана (забыли последнее колено) -
    #    sanity обязан закричать про f > 1.
    f_bad = fill_of(ls, T, sum(lots[:-1]))
    s = sanity([(f_bad, len(lots), lots[0] / cum)])
    ok(s["over1"] == 1, "поймана недосчитанная лестница (f = %.3f > 1)" % f_bad)

    # 4. ПОДСУНУТАЯ ПОЛОМКА B: часы вместо секунд в знаменателе - f вырастает
    #    в 3600 раз, проверка обязана сработать.
    f_h = ls / (cum * T)
    ok(sanity([(f_h, len(lots), lots[0] / cum)])["over1"] == 1,
       "поймана подмена секунд часами (f = %.1f)" % f_h)

    # 5. ПОДСУНУТАЯ ПОЛОМКА C: лестница ПЕРЕсчитана (корзине приписали лишнее
    #    колено, как при откусе fuse) - f проваливается ниже w_1.
    cum_big = cum + 0.64
    f_lo = fill_of(lots[0] * T * 3600.0, T, cum_big)   # жило только 1-е колено
    s = sanity([(f_lo, 5, lots[0] / cum_big)])
    ok(s["under_w1"] == 0 and abs(f_lo - lots[0] / cum_big) < 1e-12,
       "граница w_1 достижима ровно (f = w_1 = %.5f)" % f_lo)
    s = sanity([(f_lo * 0.5, 5, lots[0] / cum_big)])
    ok(s["under_w1"] == 1, "поймана пересчитанная лестница (f < w_1)")

    # 6. ПОДСУНУТАЯ ПОЛОМКА D: L=1, но f не единица.
    ok(sanity([(0.8, 1, 1.0)])["L1_not_one"] == 1, "поймано L=1 с f != 1")

    # 7. ЗАЖИМ размаха накрывает истину.
    lo, hi = span_bracket(want_D, lots[0] / cum, lots[-1] / cum)
    ok(lo <= t[-1] + 1e-9 <= hi, "зажим накрыл t_L = %.1f ч (%.2f..%.2f)"
       % (t[-1], lo, hi))
    lo2, hi2 = span_bracket(want_D * 0.1, lots[0] / cum, lots[-1] / cum)
    ok(not (lo2 <= t[-1] <= hi2), "зажим НЕ накрывает при испорченном D")

    # 8. ЛЕСТНИЦА ИЗ ДВИЖКА жива и монотонна.
    try:
        import t363_geometry as G
        eng = {k: 0 for k in (
            "grid_level", "grid_level2", "grid_level3", "grid_stop",
            "grid_value", "grid_level2_add_pips", "grid_level3_add_pips",
            "multi_lots_level1", "multi_lots_level2", "multi_lots_level3",
            "multi_lots_level2_corr", "multi_lots_level3_corr", "mult4",
            "mult4_add", "mult_stop", "take_proffit_level1",
            "take_proffit_level1_corr", "take_proffit_level2",
            "take_proffit_level2_corr", "take_proffit_level3",
            "take_proffit_level3_fix_pips")}
        eng.update({"lots": 0.01, "max_lot": 10.0, "max_open_orders": 5,
                    "multi_lots_factor": 1.6, "grid_step": 20.0,
                    "multi_lots_level1": 2,
                    "take_proffit": 10.0, "tp_type": "tp_level",
                    "mult_type": "last_order"})
        lad = G.ladder(eng)
        ok(len(lad["lots"]) == 5 and lad["lots"][0] == 0.01
           and lad["lots"][1] > lad["lots"][0],
           "лестница движка отвечает (%s)" % lad["lots"])
    except Exception as exc:                                  # pragma: no cover
        ok(False, "лестница движка упала: %r" % exc)

    print("самотест: %s" % ("ПРОВАЛОВ %d" % bad if bad else "всё зелено"))
    return 1 if bad else 0


# -------------------------------------------------------------------- отчёт --

def _q(v, p):
    import numpy as np
    return float(np.quantile(v, p)) if len(v) else float("nan")


def report() -> int:
    import numpy as np
    z = np.load(NPZ, allow_pickle=False)
    legs = [str(x) for x in z["legs"]]
    meta = json.load(open(CACHE, encoding="utf-8"))
    leg, cfg, lev = z["leg"], z["cfg"], z["lev"]
    life, fill, lag = z["life"], z["fill"], z["lag"]
    prof, w1, wl = z["prof"], z["w1"], z["wl"]
    open_ep, close_ep = z["open_ep"], z["close_ep"]
    L = []
    P = L.append

    P("T-378: СКОРОСТЬ НАБОРА ЛЕСТНИЦЫ, СЧИТАННАЯ ИЗ КАРТОЧЕК")
    P("=" * 78)
    P("")
    P("КОРПУС: карточек %d, корзин %d, ног %d, окно 2022-06-01..2026-07-01."
      % (meta["cards"], meta["baskets"], len(legs)))
    P("Пулы T-274: пять символов, по 100 конфигов на каждом, обе стороны.")
    P("Ни одного прогона: всё посчитано из полей карточки и лестницы конфига.")
    P("guard_bite_by_drawdown_percent в пуле: %s; gap_control: %s; потолок колен: %s."
      % (",".join(meta["guard_bite"]), ",".join(meta["gap_control"]),
         ",".join(str(x) for x in meta["max_open_orders"])))
    P("close_reason: %s" % ", ".join("%s %d" % (k, v) for k, v in
                                     sorted(meta["close_reason"].items(),
                                            key=lambda kv: -kv[1])))
    P("")

    # --- 1. ВМЕНЯЕМОСТЬ -----------------------------------------------------
    s = sanity(zip(fill.tolist(), lev.tolist(), w1.tolist()))
    P("1. ВМЕНЯЕМОСТЬ ДОЛИ ЗАПОЛНЕНИЯ (проверка прибора, а не предмета)")
    P("-" * 78)
    P("корзин проверено      %d" % s["n"])
    P("f > 1 (лестница мала) %d  (%.4f%%), худшая f = %s"
      % (s["over1"], 100.0 * s["over1"] / max(1, s["n"]), s["worst_over"]))
    P("f <= w_1 (лестница велика) %d  (%.4f%%)"
      % (s["under_w1"], 100.0 * s["under_w1"] / max(1, s["n"])))
    P("L=1, но f != 1        %d" % s["L1_not_one"])
    one = fill[lev == 1]
    P("у корзин в одно колено f лежит в [%.15f, %.15f] - это РОВНО единица"
      % (float(one.min()), float(one.max())))
    P("")
    P("ОТКУДА ВЫЛЕЗШИЕ ЗА ЕДИНИЦУ. Их НЕ выбрасывали и не сглаживали. Две")
    P("напрашивавшиеся причины ИЗМЕРЕНЫ И ОТВЕРГНУТЫ на этом же корпусе:")
    P("  * гэповый коэффициент лота gap_lot_koef во всех 500 конфигах равен")
    P("    0.50, то есть на гэпе лестница ставится МЕНЬШЕ обычной и поднять")
    P("    f выше единицы не может;")
    P("  * minlot_fallback_count во всех 500 карточках равен нулю, подъёма")
    P("    лота до минимального у брокера не было ни разу.")
    P("Остаётся ОДИН кандидат, и он именно кандидат, а не замер: во всех 500")
    P("конфигах gap_last_order_koef равен 2.0 - ПОСЛЕДНИЙ ордер гэповой")
    P("лестницы ставится двойным лотом. Поле постоянно по всему пулу, поэтому")
    P("этим корпусом его роль проверить НЕЛЬЗЯ (граница корпуса); проверка -")
    P("один прогон одного конфига с выгрузкой ордеров корзины.")
    P("")

    # --- 2. РАСПРЕДЕЛЕНИЕ ПО ГЛУБИНЕ ----------------------------------------
    P("2. РАСПРЕДЕЛЕНИЕ ПО ГЛУБИНЕ КОРЗИНЫ (все ноги вместе)")
    P("-" * 78)
    P("%4s %9s %7s %7s %7s | %9s %9s %9s | %7s"
      % ("L", "корзин", "f.25", "f.50", "f.75", "D.25 ч", "D.50 ч", "D.75 ч",
         "жизнь ч"))
    for d in range(1, 16):
        m = lev == d
        if m.sum() < 20:
            continue
        P("%4d %9d %7.3f %7.3f %7.3f | %9.2f %9.2f %9.2f | %7.1f"
          % (d, int(m.sum()), _q(fill[m], .25), _q(fill[m], .5), _q(fill[m], .75),
             _q(lag[m], .25), _q(lag[m], .5), _q(lag[m], .75), _q(life[m], .5)))
    P("")
    P("ДВУГОРБОСТЬ: доля корзин глубины L, набравших лестницу быстрее часа,")
    P("против доли набиравших дольше суток (лаг D, лото-взвешенное опоздание).")
    P("%4s %9s %9s %9s %9s %9s"
      % ("L", "D<0.1ч", "0.1-1ч", "1-6ч", "6-24ч", "D>24ч"))
    for d in range(2, 13):
        m = lev == d
        if m.sum() < 20:
            continue
        g = lag[m]
        n = float(g.size)
        P("%4d %8.1f%% %8.1f%% %8.1f%% %8.1f%% %8.1f%%"
          % (d, 100 * (g < .1).mean(), 100 * ((g >= .1) & (g < 1)).mean(),
             100 * ((g >= 1) & (g < 6)).mean(), 100 * ((g >= 6) & (g < 24)).mean(),
             100 * (g >= 24).mean()))
    P("")

    # --- 3. ЧТО ВООБЩЕ МОЖЕТ БЫТЬ ИСХОДОМ -----------------------------------
    P("3. ЧТО В ЭТОМ КОРПУСЕ ВООБЩЕ ЕСТЬ ИСХОД")
    P("-" * 78)
    rows = []
    for li in range(len(legs)):
        for d in (1, 2, 3, 5):
            m = (leg == li) & (lev == d) & (cfg == 0)
            if m.sum() < 10:
                continue
            pr = prof[m]
            rows.append((legs[li], d, int(m.sum()), float(pr.min()),
                         float(pr.max()),
                         float(np.std(pr) / (abs(np.mean(pr)) + EPS))))
    P("прибыль корзины внутри ОДНОГО конфига и ОДНОЙ глубины (конфиг #0):")
    P("%-14s %3s %7s %12s %12s %9s"
      % ("нога", "L", "корзин", "мин", "макс", "cv"))
    for r in rows[:14]:
        P("%-14s %3d %7d %12.4f %12.4f %9.4f" % r)
    P("")
    P("СЛЕДСТВИЕ: при close_reason == tp прибыль корзины задана ГЛУБИНОЙ и")
    P("конфигом. Значит единственный денежный исход, который вообще можно")
    P("предсказывать на этом корпусе, - ГЛУБИНА (и время, которое она стоит).")
    P("")

    # --- 4. ЛЕЖИТ ЛИ В ДОЛЕ СИГНАЛ ПРО ГЛУБИНУ ------------------------------
    P("4. СВЯЗЬ С ИСХОДОМ: ЧЕСТНАЯ ПОПЫТКА И ЕЁ ПРОВАЛ")
    P("-" * 78)
    P("Вопрос заказа: у корзин ОДНОЙ глубины предсказывает ли скорость набора")
    P("уход ещё глубже. У ЗАКРЫТОЙ корзины итоговая глубина И ЕСТЬ её глубина,")
    P("поэтому вопрос ставится так: среди корзин, ДОШЕДШИХ до колена L, чем")
    P("отличаются те, кто остановился на L, от тех, кто пошёл дальше.")
    P("")
    P("%-14s %3s %8s %8s %9s %9s %9s"
      % ("нога", "L", "стоп n", "дальше n", "D стоп", "D дальше", "отнош"))
    stop_deep = []
    for li in range(len(legs)):
        for d in (2, 3, 4, 5):
            a = (leg == li) & (lev == d)
            b = (leg == li) & (lev > d)
            if a.sum() < 50 or b.sum() < 50:
                continue
            da, db = float(np.median(lag[a])), float(np.median(lag[b]))
            stop_deep.append((legs[li], d, int(a.sum()), int(b.sum()), da, db))
            P("%-14s %3d %8d %8d %9.2f %9.2f %9.2f"
              % (legs[li], d, int(a.sum()), int(b.sum()), da, db,
                 db / da if da else float("nan")))
    P("")
    P("ЭТУ ТАБЛИЦУ НЕЛЬЗЯ ЧИТАТЬ КАК СИГНАЛ, и вот арифметика почему. D у")
    P("правой колонки считается по ДРУГОЙ лестнице: у корзины глубины M > L в")
    P("сумму входят колена L+1..M, которые ОТКРЫЛИСЬ ПОЗЖЕ и несут наибольший")
    P("лот. Разница колонок есть механическое следствие разной глубины, а не")
    P("измерение скорости первых L колен. Отдельного слагаемого по первым L")
    P("коленам в lot_seconds нет: поле одно на корзину.")
    P("")

    # --- 5. УТЕЧКА ----------------------------------------------------------
    P("5. СКОЛЬКО В ДОЛЕ ЗАПОЛНЕНИЯ СОБСТВЕННО СКОРОСТИ")
    P("-" * 78)
    P("f смешивает 'как быстро набралась лестница' и 'сколько висела после'.")
    P("Зажим размаха набора T_fill = t_L - t_1 (оба конца - тождества):")
    P("   D/(1-w_1) <= T_fill <= D/w_L")
    P("%4s %9s %9s %9s %9s %9s"
      % ("L", "корзин", "w_1", "w_L", "низ ч", "верх ч"))
    for d in range(2, 10):
        m = lev == d
        if m.sum() < 20:
            continue
        lo, hi = span_bracket(np.median(lag[m]), float(np.median(w1[m])),
                              float(np.median(wl[m])))
        P("%4d %9d %9.3f %9.3f %9.2f %9.2f"
          % (d, int(m.sum()), float(np.median(w1[m])), float(np.median(wl[m])),
             lo, hi))
    P("")
    ratio = []
    for d in range(2, 10):
        m = lev == d
        if m.sum() < 20:
            continue
        ratio.append(float(np.median(wl[m])) and
                     (1.0 - float(np.median(w1[m]))) / float(np.median(wl[m])))
    if ratio:
        P("ширина зажима (верх/низ): от %.2f до %.2f раз - то есть размах набора"
          % (min(ratio), max(ratio)))
        P("известен с точностью до множителя, а не до числа.")
    P("")

    txt = "\n".join(L) + "\n"
    with open(REPORT, "w", encoding="utf-8") as fh:
        fh.write(txt)
    print(txt)
    return 0


def _rate(mask, deeper):
    import numpy as np
    n = int(mask.sum())
    return n, (float(deeper[mask].mean()) if n else float("nan"))


def knee_report() -> int:
    """Сигнал в НАБЛЮДАЕМОЙ скорости набора: каскад против одиночного колена.

    rank:ok - здесь ничего не ОТБИРАЕТСЯ и ни один порог не подобран по
    исходу. Порог "два колена за один час" задан разрешением самой кривой
    (часовой отсчёт), а не подгонкой; переносимость меряется на ОБЕИХ
    половинах окна и печатается как часть вердикта, а не приложением.
    """
    import numpy as np
    import rank_signal
    z = np.load(KNEES, allow_pickle=False)
    legs = [str(x) for x in z["legs"]]
    meta = json.load(open(KNEE_CACHE, encoding="utf-8"))
    leg, d, jump, imp = z["leg"], z["d"], z["jump"], z["imp"]
    age, dt, final = z["age"], z["dt"], z["final"]
    life, prof, open_ep = z["life"], z["prof"], z["open_ep"]
    deeper = (final > d)
    casc = jump >= 2
    real = imp == 0
    rest = life - age
    t = meta["tally"]
    L = []
    P = L.append

    P("T-378: НАБЛЮДАЕМАЯ СКОРОСТЬ НАБОРА - ЕСТЬ ЛИ В НЕЙ СИГНАЛ")
    P("=" * 78)
    P("")
    P("ЧТО ЗДЕСЬ СОБЫТИЕ. Часовое ЗАКРЫТИЕ, на котором глубина стороны выросла.")
    P("Признак снят В ЭТОТ МОМЕНТ и будущего не знает: jump - сколько колен")
    P("открылось за последний час, dt - сколько часов сторона простояла на")
    P("прежней глубине. Исход строго ПОСЛЕ: ушла ли корзина глубже, сколько")
    P("ещё прожила, сколько принесла. Глубина берётся из кривой маржи, исход -")
    P("из поля levels той же карточки.")
    P("")
    P("ПЕРВАЯ РЕДАКЦИЯ ЭТОГО ПРИБОРА БЫЛА НЕВЕРНА, и это надо знать, читая")
    P("числа. Она выпускала строку на КАЖДОЕ колено, включая промежуточные")
    P("колена одного часа: если за час глубина прыгнула с 2 на 5, у колен 3 и 4")
    P("исход 'ушла глубже' истинен ПО ПОСТРОЕНИЮ. Та редакция давала прибавку")
    P("+0.084 к вероятности уйти глубже на d=3 и счёт по ногам 9:0. Ниже -")
    P("числа ПОСЛЕ починки; расхождение и есть цена ошибки прибора.")
    P("")
    P("СВЕРКА ПРИБОРА (не предмета): восстановленная по марже максимальная")
    P("глубина против поля levels - точно %d из %d (%.1f%%), ниже %d (%.1f%%),"
      % (t["exact"], t["n"], 100.0 * t["exact"] / max(1, t["n"]),
         t["low"], 100.0 * t["low"] / max(1, t["n"])))
    P("выше %d (%.1f%%). События: всего %d, из них достроенных (последние"
      % (t["high"], 100.0 * t["high"] / max(1, t["n"]), int(d.size)))
    P("колена внутри закрывающего часа, часового закрытия на них не пришлось)")
    P("%d (%.1f%%). Вердикт печатается и С НИМИ, и БЕЗ НИХ."
      % (int((~real).sum()), 100.0 * float((~real).mean())))
    P("")

    P("1. КАК РАСПРЕДЕЛЕНА СКОРОСТЬ (только наблюдённые события)")
    P("-" * 78)
    P("%4s %9s %9s %9s %9s %9s %9s"
      % ("d", "событий", "jump=1", "jump=2", "jump>=3", "dt=1ч", "dt>24ч"))
    for dd in range(2, 10):
        m = (d == dd) & real
        if m.sum() < 50:
            continue
        P("%4d %9d %8.1f%% %8.1f%% %8.1f%% %8.1f%% %8.1f%%"
          % (dd, int(m.sum()), 100 * (jump[m] == 1).mean(),
             100 * (jump[m] == 2).mean(), 100 * (jump[m] >= 3).mean(),
             100 * (dt[m] <= 1.0).mean(), 100 * (dt[m] > 24.0).mean()))
    P("")

    P("2. ВЕРДИКТ: КАСКАД (>= 2 колен за час) ПРОТИВ ОДИНОЧНОГО КОЛЕНА")
    P("-" * 78)
    P("Контроль - САМА ГЛУБИНА: доля ушедших глубже среди ВСЕХ событий этой")
    P("глубины (известный признак, 0.28 -> 0.72 по T-368). Признак обязан её")
    P("сдвинуть, иначе он не даёт ничего.")
    P("%4s %9s %9s %8s %9s %8s %9s %9s"
      % ("d", "событий", "контроль", "каскад", "P|каск", "один", "P|один",
         "сдвиг"))
    for dd in range(2, 10):
        m = (d == dd) & real
        na, pa = _rate(m & casc, deeper)
        nb, pb = _rate(m & ~casc, deeper)
        if na < 30 or nb < 30:
            continue
        P("%4d %9d %9.3f %8d %9.3f %8d %9.3f %+9.3f"
          % (dd, int(m.sum()), float(deeper[m].mean()), na, pa, nb, pb, pa - pb))
    P("")
    P("ТО ЖЕ С ДОСТРОЕННЫМИ СОБЫТИЯМИ (верхняя честная оценка утечки):")
    P("%4s %9s %9s %8s %9s %8s %9s %9s"
      % ("d", "событий", "контроль", "каскад", "P|каск", "один", "P|один",
         "сдвиг"))
    for dd in range(2, 10):
        m = (d == dd)
        na, pa = _rate(m & casc, deeper)
        nb, pb = _rate(m & ~casc, deeper)
        if na < 30 or nb < 30:
            continue
        P("%4d %9d %9.3f %8d %9.3f %8d %9.3f %+9.3f"
          % (dd, int(m.sum()), float(deeper[m].mean()), na, pa, nb, pb, pa - pb))
    P("")

    P("3. ПАРНЫЙ СЧЁТ ПО НОГАМ (только наблюдённые события)")
    P("-" * 78)
    P("%-14s %4s %8s %9s %8s %9s %9s"
      % ("нога", "d", "каскад", "P|каск", "один", "P|один", "сдвиг"))
    tally = {}
    for dd in (2, 3, 4, 5, 6):
        w = l_ = tie = 0
        for li in range(len(legs)):
            m = (d == dd) & (leg == li) & real
            na, pa = _rate(m & casc, deeper)
            nb, pb = _rate(m & ~casc, deeper)
            if na < 30 or nb < 30:
                continue
            if dd in (3, 5):
                P("%-14s %4d %8d %9.3f %8d %9.3f %+9.3f"
                  % (legs[li], dd, na, pa, nb, pb, pa - pb))
            if abs(pa - pb) < 0.02:
                tie += 1
            elif pa > pb:
                w += 1
            else:
                l_ += 1
        tally[dd] = (w, l_, tie)
    P("")
    P("СЧЁТ по ногам, гипотеза 'каскад чаще уходит глубже':")
    for dd in sorted(tally):
        w, l_, tie = tally[dd]
        P("  d=%d: выиграла %d, проиграла %d, вничью %d (из %d ног со счётом)"
          % (dd, w, l_, tie, w + l_ + tie))
    P("")

    P("4. ПЕРЕНОСИМОСТЬ: ЗНАК КАК ПРАВИЛО И ВЕЛИЧИНА КАК СПИСОК")
    P("-" * 78)
    P("Половины окна по времени ОТКРЫТИЯ корзины; обе стороны разреза.")
    mid = float(np.median(open_ep))
    P("%4s %8s %10s %10s %12s %14s"
      % ("d", "ног", "плюс на A", "плюс на B", "знак совпал", "медиана |сдвиг|"))
    rows = []
    for dd in (2, 3, 4, 5):
        aa, bb = [], []
        for li in range(len(legs)):
            m = (d == dd) & (leg == li) & real
            vals, ok = [], True
            for h in (m & (open_ep < mid), m & (open_ep >= mid)):
                na, pa = _rate(h & casc, deeper)
                nb, pb = _rate(h & ~casc, deeper)
                if na < 25 or nb < 25:
                    ok = False
                    break
                vals.append(pa - pb)
            if ok:
                aa.append(vals[0])
                bb.append(vals[1])
        if len(aa) >= 4:
            agree = sum(1 for x, y in zip(aa, bb) if (x > 0) == (y > 0))
            P("%4d %8d %10d %10d %12d %14.3f"
              % (dd, len(aa), sum(1 for x in aa if x > 0),
                 sum(1 for y in bb if y > 0), agree,
                 float(np.median([abs(x) for x in aa + bb]))))
            rows.append(rank_signal.signal(aa, bb, "d=%d A->B" % dd))
            rows.append(rank_signal.signal(bb, aa, "d=%d B->A" % dd))
    P("")
    P("ЗНАК - это ПРАВИЛО (оно либо держится на обеих половинах, либо нет).")
    P("ВЕЛИЧИНА по ногам - это СПИСОК, и он проверяется предпроверкой ранга:")
    P("")
    if rows:
        P(rank_signal.render(rows))
    else:
        P("наблюдений на половину не хватило - переносимость НЕ ИЗМЕРЕНА")
    P("")

    P("5. ЦЕНА СИГНАЛА В ДЕНЬГАХ И ВО ВРЕМЕНИ")
    P("-" * 78)
    P("Прибыль корзины растёт с глубиной механически (лот больше), поэтому")
    P("столбцы прибыли считаются ВНУТРИ конечной глубины: корзины, которые")
    P("на этом колене и остановились.")
    P("%4s %9s %11s %11s %11s %11s %9s %9s"
      % ("d", "событий", "глуб|каск", "глуб|один", "приб|каск", "приб|один",
         "ост|каск", "ост|один"))
    for dd in range(2, 8):
        m = (d == dd) & real
        a, b = m & casc, m & ~casc
        if a.sum() < 30 or b.sum() < 30:
            continue
        sa, sb = a & (final == dd), b & (final == dd)
        P("%4d %9d %11.2f %11.2f %11.3f %11.3f %9.1f %9.1f"
          % (dd, int(m.sum()), float(final[a].mean()), float(final[b].mean()),
             float(np.median(prof[sa])) if sa.sum() else float("nan"),
             float(np.median(prof[sb])) if sb.sum() else float("nan"),
             float(np.median(rest[a])), float(np.median(rest[b]))))
    P("")

    P("6. ВТОРОЙ НАБЛЮДАЕМЫЙ ПРИЗНАК: ВЫДЕРЖКА НА ПРЕЖНЕЙ ГЛУБИНЕ")
    P("-" * 78)
    P("dt <= 1 ч значит 'сторона простояла на прежнем колене один час и")
    P("пошла дальше'. Это НЕ каскад: колено одно, но пришло быстро.")
    P("%4s %9s %9s %8s %9s %8s %9s %9s"
      % ("d", "событий", "контроль", "dt<=1ч", "P|быстр", "dt>1ч", "P|медл",
         "сдвиг"))
    q = jump == 1                      # чистая выдержка, без каскадов
    for dd in range(2, 9):
        m = (d == dd) & real & q
        na, pa = _rate(m & (dt <= 1.0), deeper)
        nb, pb = _rate(m & (dt > 1.0), deeper)
        if na < 30 or nb < 30:
            continue
        P("%4d %9d %9.3f %8d %9.3f %8d %9.3f %+9.3f"
          % (dd, int(m.sum()), float(deeper[m].mean()), na, pa, nb, pb, pa - pb))
    P("")

    P("7. ТРЕТИЙ ПРИЗНАК: ВОЗРАСТ КОРЗИНЫ В МОМЕНТ ПРИХОДА НА КОЛЕНО")
    P("-" * 78)
    P("Разрез по МЕДИАНЕ возраста внутри пары (нога, глубина). Медиана взята")
    P("по самому признаку и исхода не видела - это не подобранный порог. Здесь")
    P("наблюдений столько же, сколько событий, поэтому проверка мощная.")
    P("%4s %9s %9s %10s %10s %10s %10s"
      % ("d", "событий", "контроль", "медиана ч", "P|молодая", "P|старая",
         "сдвиг"))
    sign_a, sign_b = {}, {}
    for dd in range(2, 9):
        na = nb = 0
        pa_n = pb_n = 0.0
        med_all = []
        wl = [0, 0, 0]
        for li in range(len(legs)):
            m = (d == dd) & (leg == li) & real
            if m.sum() < 60:
                continue
            med = float(np.median(age[m]))
            med_all.append(med)
            y, o_ = m & (age <= med), m & (age > med)
            if y.sum() < 20 or o_.sum() < 20:
                continue
            py, po = float(deeper[y].mean()), float(deeper[o_].mean())
            na += int(y.sum())
            nb += int(o_.sum())
            pa_n += py * int(y.sum())
            pb_n += po * int(o_.sum())
            if abs(py - po) < 0.02:
                wl[2] += 1
            elif py > po:
                wl[0] += 1
            else:
                wl[1] += 1
            for half, store in ((open_ep < mid, sign_a), (open_ep >= mid, sign_b)):
                yy, oo = y & half, o_ & half
                if yy.sum() >= 20 and oo.sum() >= 20:
                    store.setdefault(dd, []).append(
                        float(deeper[yy].mean()) - float(deeper[oo].mean()))
        if na and nb:
            P("%4d %9d %9.3f %10.1f %10.3f %10.3f %+10.3f"
              % (dd, na + nb,
                 float(deeper[(d == dd) & real].mean()),
                 float(np.median(med_all)), pa_n / na, pb_n / nb,
                 pa_n / na - pb_n / nb))
            P("       счёт по ногам: выиграла %d, проиграла %d, вничью %d"
              % (wl[0], wl[1], wl[2]))
    P("")
    P("ЗНАК ЭТОГО ПРАВИЛА НА ОБЕИХ ПОЛОВИНАХ ОКНА:")
    P("%4s %8s %12s %12s %12s" % ("d", "ног", "плюс на A", "плюс на B",
                                  "знак совпал"))
    for dd in sorted(set(sign_a) & set(sign_b)):
        a_, b_ = sign_a[dd], sign_b[dd]
        n = min(len(a_), len(b_))
        if n < 4:
            continue
        P("%4d %8d %12d %12d %12d"
          % (dd, n, sum(1 for x in a_[:n] if x > 0),
             sum(1 for y in b_[:n] if y > 0),
             sum(1 for x, y in zip(a_[:n], b_[:n]) if (x > 0) == (y > 0))))
    P("")

    P("8. ПОЧЕМУ ДВЕ ТАБЛИЦЫ РАЗДЕЛА 2 РАСХОДЯТСЯ В ЗНАКЕ - МЕХАНИЗМ")
    P("-" * 78)
    P("Разница между ними - события в ПОСЛЕДНЕМ, НЕПОЛНОМ часе жизни корзины:")
    P("часового закрытия на них не пришлось. У них исход 'глубже НЕ ушла' по")
    P("построению, и если бы каскады попадали в этот час не чаще одиночных")
    P("колен, обе таблицы совпали бы. Они не совпадают, и вот доля каскадов:")
    P("%4s %12s %12s %14s %14s"
      % ("d", "набл. каск", "дострой каск", "доля|набл", "доля|дострой"))
    for dd in range(3, 10):
        mo, mi = (d == dd) & real, (d == dd) & (~real)
        if mo.sum() < 100 or mi.sum() < 30:
            continue
        P("%4d %12d %12d %13.1f%% %13.1f%%"
          % (dd, int((mo & casc).sum()), int((mi & casc).sum()),
             100.0 * float(casc[mo].mean()), 100.0 * float(casc[mi].mean())))
    P("")
    P("ПРЯМАЯ ПРОВЕРКА МЕХАНИЗМА БЕЗ ЕДИНОГО ДОСТРОЕННОГО СОБЫТИЯ: доля")
    P("НАБЛЮДЁННЫХ приходов, после которых корзина закрылась в ближайшие")
    P("сутки. Если каскад подтягивает линию безубытка к цене, закрытие после")
    P("него обязано наступать раньше - и это видно без всякой достройки.")
    P("%4s %9s %12s %12s %12s %12s"
      % ("d", "событий", "закр<24ч|к", "закр<24ч|о", "ост ч|каск", "ост ч|один"))
    soon = (life - age) < 24.0
    for dd in range(3, 10):
        m = (d == dd) & real
        a, b = m & casc, m & ~casc
        if a.sum() < 30 or b.sum() < 30:
            continue
        P("%4d %9d %11.1f%% %11.1f%% %12.1f %12.1f"
          % (dd, int(m.sum()), 100.0 * float(soon[a].mean()),
             100.0 * float(soon[b].mean()),
             float(np.median(rest[a])), float(np.median(rest[b]))))
    P("")
    P("9. ПОЛНЫЙ ПАРНЫЙ СЧЁТ ПО НОГАМ НА ПОЛНОМ НАБОРЕ СОБЫТИЙ")
    P("-" * 78)
    P("Наблюдённые ПЛЮС достроенные - полная популяция приходов на колено.")
    P("%4s %9s %10s %10s %10s %10s %10s"
      % ("d", "событий", "выиграла", "проиграла", "вничью", "медиана сдв",
         "мин..макс"))
    for dd in range(3, 9):
        w = l_ = tie = 0
        sh = []
        tot = 0
        for li in range(len(legs)):
            m = (d == dd) & (leg == li)
            na, pa = _rate(m & casc, deeper)
            nb, pb = _rate(m & ~casc, deeper)
            if na < 30 or nb < 30:
                continue
            tot += na + nb
            sh.append(pa - pb)
            if abs(pa - pb) < 0.02:
                tie += 1
            elif pa > pb:
                w += 1
            else:
                l_ += 1
        if sh:
            P("%4d %9d %10d %10d %10d %10.3f %10s"
              % (dd, tot, w, l_, tie, float(np.median(sh)),
                 "%.2f..%.2f" % (min(sh), max(sh))))
    P("")

    txt = "\n".join(L) + "\n"
    with open(KNEE_REPORT, "w", encoding="utf-8") as fh:
        fh.write(txt)
    print(txt)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--extract", action="store_true")
    ap.add_argument("--knees", action="store_true")
    ap.add_argument("--hours", action="store_true")
    ap.add_argument("--hour-report", action="store_true")
    ap.add_argument("--knee-report", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--limit-cards", type=int, default=0)
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.extract:
        extract(a.limit_cards)
    if a.knees:
        extract_knees(a.limit_cards)
    if a.hours:
        extract_hours(a.limit_cards)
    if a.hour_report:
        return hour_report()
    if a.knee_report:
        return knee_report()
    if a.report:
        return report()
    if not (a.extract or a.report or a.knees or a.knee_report
            or a.hours or a.hour_report):
        ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
