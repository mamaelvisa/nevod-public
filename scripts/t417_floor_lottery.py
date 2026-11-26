# -*- coding: utf-8 -*-
"""T-417: ПОЛ - ЭТО ОДНО СОБЫТИЕ ИЛИ СВОЙСТВО КОНФИГА?

ОТКУДА ВОПРОС. Пол ведёт себя не как свойство конфига: на развёртке тейка
22-23.09 он скакал 1469 -> 1214 -> 1282 -> 1262 -> 1104 на СОСЕДНИХ пипсах,
а у двух чемпионов один пипс отделяет его от семикратного взрыва. Пол - это
максимум просадки, то есть ОДНА порядковая статистика, часто одно событие.
Если так, то доход/пол на треть отбирает по вопросу "случился ли у этого
конфига худший день окна", и это объясняло бы сразу и антисигнал
ранжирования геометрии, и смену знака у всех признаков панели T-413.

ПОЧЕМУ ЭТО СЧИТАЕТСЯ БЕЗ ЕДИНОГО ПРОГОНА. Карточки несут hourly_curves -
почасовые floating_min/max/close по каждой стороне. Проверено на чемпионе
EURUSD: пол, восстановленный из ОДНИХ кривых, равен 1152.86 против 1147.10
с реализованной частью и 1149.44 в поле карточки
initial_equity_drawdown_max. То есть реализованная часть на пол не влияет
(полпроцента), а часовое разрешение стоит около 5% против тикового
equity_max_drawdown 1213.68 - и это единственная плата за отказ от прогонов.

СОБЫТИЕ, А НЕ ДЕНЬ. Первая версия считала долю худшего ДНЯ и получила
бессмыслицу: у EURUSD 26, 27, 28 и 29 сентября 2022 дают 95-100% пола
каждый - это один эпизод, разрезанный полуночью. Поэтому концентрация
считается по ЭПИЗОДАМ просадки, а день остаётся только для названия даты.

ЗАПУСК:
    python -X utf8 scripts/t417_floor_lottery.py --self-test
    python -X utf8 scripts/t417_floor_lottery.py --champions
    python -X utf8 scripts/t417_floor_lottery.py --transfer
"""
# netprofit:ok - о деньгах не судит вовсе, считает знаменатель.
# table:ok - таблица ОПИСАТЕЛЬНАЯ: устройство пола по ногам, не сравнение рук.
# rank:ok - ранжирование здесь ИЗМЕРЯЕТСЯ прибором rank_signal, а не делается.
import argparse
import glob
import gzip
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

CHAMPS = os.path.join(ROOT, "docs", "reports", "T215_passport_champions.json")
POOL = os.path.join(ROOT, "run_catalog", "T215_PASSPORT_EURUSD")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T417_floor_lottery.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T417_floor_lottery.json")
BANNED = ("CADJPY",)
TOP_K = 5          # сколько худших эпизодов берёт устойчивый знаменатель


def pick_run(card, window=("2022-06-01", "2026-07-15")):
    """Тот прогон карточки, по которому вообще можно судить о поле.

    НАЙДЕНО 23.09 (T-430). В карточке чемпиона лежат НЕСКОЛЬКО прогонов
    одного окна и депозита, и отличаются они РЕЖИМОМ ЛЕДЖЕРА. У NZDCAD рука
    withdraw дала просадку 12557.73 против 6888.35 у базовой, доход 1940.76
    против 18111.86, сделок 268 против 632 и СТОП-АУТ. Прибор, бравший
    просто последний прогон с кривой, брал то одну руку, то другую - отсюда
    "пол карточки расходится с полом кривой вдвое у двух ног".

    И ХУЖЕ ТОГО: hourly_curves у ВСЕХ прогонов одного окна БАЙТ В БАЙТ
    одинаковы (sha 29ed9c749645 у прогонов с 632 и с 268 сделками). То есть
    кривая не принадлежит своему прогону: она пишется один раз на карточку
    и окно. Читать кривую из руки withdraw и думать, что видишь её
    траекторию, нельзя.

    Поэтому выбор ЯВНЫЙ: нужное окно, базовый леджер (без вывода прибыли и
    без подметания), без стоп-аута. При нескольких подходящих берётся
    первый - они между собой одинаковы по построению.
    """
    for tr in card.get("test_runs") or []:
        if tr.get("error") or not tr.get("hourly_curves"):
            continue
        per = tr.get("period") or []
        if len(per) != 2 or tuple(per) != tuple(window):
            continue
        if tr.get("ledger_mode") not in (None, "none"):
            continue
        if tr.get("ledger_sweep") not in (None, False, "none"):
            continue
        so = tr.get("stop_out") or {}
        if isinstance(so, dict) and so.get("combined_equity_usd") is not None:
            continue
        return tr
    return None


def curves(test_run, closed="carry", with_live=False):
    """(часы эпохи, плавающий итог по обеим сторонам) из карточки; with_live=True добавляет
    третьим булев массив "час живой" (были тики), closed="zero" - ПРЕЖНЕЕ чтение закрытого
    часа как нуля (только как контроль: так читали до 01.10.2026).

    None в кривой значит "в этот час НЕТ ТИКОВ" (рынок закрыт: каждые выходные и
    праздники, 30% часов), а НЕ "корзины не было": стоящая корзина живёт через
    выходные. До 01.10.2026 (T-513) здесь читали None как ноль, и на каждом
    открытии недели вся стоящая просадка пересчитывалась как новый ущерб
    (T-429: "37% пола в один час" - это был пересчёт). Живой час читается по
    floating_min - худшее внутри часа, потому что пол это именно худшая точка,
    а не её сглаживание.

    ONE STATISTIC ON BOTH KINDS OF HOUR (dw-11 M3, 02.10.2026). From T-513 until
    dw-11 a closed hour carried the last live hour's floating_CLOSE while live
    hours carried floating_MIN, so the first live hour after a closed stretch
    booked (close_fri - min_mon) as fresh damage - a step a live-to-live
    transition (min to min) never books: on a stationary curve (every live hour
    min -10, close -6) all 28.0 of the damage landed in hour 0 of the week.
    A closed hour now carries the last live hour's floating_MIN, the same
    statistic as the live hours; the stationary curve then books 0.0. The floor
    (max drawdown) cannot move: a carried value equals one already seen.
    floating_close is still read only to know nothing; it is kept in the input.
    """
    import numpy as np
    hc = (test_run or {}).get("hourly_curves") or {}
    if "long" not in hc or "short" not in hc:
        return None, None
    h = np.asarray(hc["long"]["hour_epoch"], dtype="int64")
    if list(hc["short"]["hour_epoch"]) != list(hc["long"]["hour_epoch"]):
        return None, None

    def side(s):
        mins = hc[s]["floating_min"]
        out, hold, live = [], 0.0, []
        for i, x in enumerate(mins):
            if x is not None:
                hold = float(x)                  # dw-11 M3: carry the MIN, the statistic live hours use
                out.append(float(x))
                live.append(True)
            else:
                out.append(hold if closed == "carry" else 0.0)
                live.append(False)
        return np.array(out), np.array(live, dtype=bool)
    fl_, live_l = side("long")
    fs_, live_s = side("short")
    if with_live:
        return h, fl_ + fs_, live_l | live_s
    return h, fl_ + fs_


def drawdown(flo):
    """Просадка почасово, от ДЕПОЗИТА (ноль плавающего), а не от пика плавающего.

    The curve is the floating of open baskets, not equity: a floating profit is
    never banked (the basket closes and its TP leaves the account: the piggy-bank
    money rule of 2026-09-25), so the running peak of equity that starts at 0
    stays at 0. Taking the running max of the FLOATING curve let one profitable
    hour lift the peak above zero for good: dd never returned to 0 and every later
    dip merged into one episode (T-505, rv-shared-5 H4: +2 once, then dips 10 and 8 -> ONE episode 12).
    """
    import numpy as np
    return np.maximum(-np.asarray(flo, dtype=np.float64), 0.0)


def episodes(dd):
    """[(индекс начала, индекс конца, глубина)] эпизодов просадки.

    Эпизод - максимальный отрезок, где просадка НЕ НОЛЬ. Именно он, а не
    календарный день: у EURUSD худшая просадка идёт с 26 по 29 сентября
    2022, и деление по суткам превратило бы одно событие в четыре по 95%
    от пола каждое.
    """
    import numpy as np
    out = []
    on = dd > 0
    if not on.any():
        return out
    idx = np.flatnonzero(np.diff(on.astype(np.int8)))
    starts = list(idx[::2] + 1) if not on[0] else [0] + list(idx[1::2] + 1)
    ends = list(idx[1::2] + 1) if not on[0] else list(idx[::2] + 1)
    if len(ends) < len(starts):
        ends.append(len(dd))
    for a, b in zip(starts, ends):
        seg = dd[a:b]
        if len(seg):
            out.append((int(a), int(b), float(seg.max())))
    out.sort(key=lambda e: -e[2])
    return out


def concentration(dd, eps=None):
    """Устройство пола: {пол, доля худшего эпизода, пол без него,
    устойчивый знаменатель, сколько эпизодов}.

    "Пол без худшего эпизода" - это и есть leave-one-out: если он падает
    вдвое, пол был одним событием, и мера качества конфига была лотереей.

    eps - готовый список эпизодов (half_floors отдаёт сюда эпизоды своей
    половины); без него эпизоды берутся из dd.

    top_share (dw-11 L9, 02.10.2026) is the worst episode's depth over the SUM
    of all episode depths; until dw-11 it was the constant 1.0 (dead field).
    """
    if eps is None:
        eps = episodes(dd)
    if not eps:
        return {"floor": 0.0, "top_share": 0.0, "floor_wo_top": 0.0,
                "robust": 0.0, "n_episodes": 0}
    depths = sorted((e[2] for e in eps), reverse=True)
    floor = depths[0]
    second = depths[1] if len(depths) > 1 else 0.0
    k = min(TOP_K, len(depths))
    total = sum(depths)
    return {"floor": floor, "top_share": (floor / total) if total > 0 else 0.0,
            "floor_wo_top": second,
            "share_of_second": (second / floor) if floor else 0.0,
            "robust": sum(depths[:k]) / k, "n_episodes": len(depths)}


def half_floors(h, flo, split=None):
    """Пол на первой и второй половине окна - для проверки переноса ранга.

    Половины режутся ПО ВРЕМЕНИ, а не по числу часов: окно с дырой иначе
    разъехалось бы.

    A STRADDLING EPISODE BELONGS TO NEITHER HALF - IT IS PURGED (T-525, dw-12 A-F4, 02.10.2026).
    Drawdown is measured from the deposit, so an episode (an open basket) that straddles
    the split is one event. dw-11 M4 had first seen it counted in BOTH halves (12
    candidates with one straddling dip each gave rho +1.00, ranking "allowed", from one
    event counted twice) and repaired it by giving the episode, with its full depth, to
    the half where it STARTS - which put depth reached inside half B into the selection
    half A (A 500 against B 2: the selection metric looked at the judging half). The
    definition now: episodes are found on the WHOLE curve and a half keeps only the
    episodes that lie ENTIRELY inside it; a straddler is dropped from both (the purge of
    time-series cross-validation) and counted. Each half's dict carries "straddling"
    (how many episodes were purged, the same number in both) and "straddling_depth" (the
    deepest of them - reported, never used in a metric). A half with fewer than 10
    hours is None, as before.
    """
    import numpy as np
    h = np.asarray(h)
    if split is None:
        split = (int(h[0]) + int(h[-1])) // 2
    a = h < split
    dd = drawdown(flo)
    eps = episodes(dd)
    out = []
    cross = [e for e in eps if h[e[0]] < split <= h[e[1] - 1]]
    for m, mine in ((a, lambda e: h[e[1] - 1] < split), (~a, lambda e: h[e[0]] >= split)):
        if m.sum() < 10:
            out.append(None)
            continue
        own = [e for e in eps if mine(e)]
        c = concentration(None, eps=own)
        c["straddling"] = len(cross)
        c["straddling_depth"] = max((e[2] for e in cross), default=0.0)
        out.append(c)
    return out, split


def _pool_rows(catalog=POOL, window=("2022-06-01", "2026-07-15")):
    """[(run_id, часы, плавающий)] по карточкам пула с кривыми."""
    rows = []
    for p in sorted(glob.glob(os.path.join(catalog, "*.json.gz"))):
        with gzip.open(p, "rt", encoding="utf-8") as f:
            c = json.load(f)
        best = pick_run(c, window)
        if best is None:
            continue
        h, flo = curves(best)
        if h is None:
            continue
        rows.append((str(c.get("run_id")), h, flo))
    return rows


def _selftest_pick() -> None:
    """T-430: выбор прогона обязан ОТВЕРГАТЬ руку вывода прибыли."""
    W = ("2022-06-01", "2026-07-15")
    base = {"period": list(W), "hourly_curves": {"long": {}, "short": {}},
            "ledger_mode": "none", "ledger_sweep": False,
            "equity_max_drawdown": -6888.35}
    wd = {"period": list(W), "hourly_curves": {"long": {}, "short": {}},
          "ledger_mode": "withdraw", "ledger_sweep": True,
          "stop_out": {"combined_equity_usd": 33.5},
          "equity_max_drawdown": -12557.73}
    # рука вывода идёт ПОСЛЕ базовой - ровно так и было в карточке NZDCAD,
    # и "последний с кривой" брал именно её.
    got = pick_run({"test_runs": [base, wd]}, W)
    assert got is base, got
    assert pick_run({"test_runs": [wd, base]}, W) is base
    # одна только рука вывода - не годится вовсе, лучше пусто, чем вдвое.
    assert pick_run({"test_runs": [wd]}, W) is None
    # чужое окно не берётся, даже если это единственная рука.
    other = dict(base, period=["2025-01-01", "2025-06-01"])
    assert pick_run({"test_runs": [other]}, W) is None
    # прогон без кривой не годится: судить не по чему.
    assert pick_run({"test_runs": [dict(base, hourly_curves=None)]}, W) is None


def _selftest() -> int:
    _selftest_pick()
    import numpy as np

    # 1. ЭПИЗОД - ЭТО ОТРЕЗОК НЕНУЛЕВОЙ ПРОСАДКИ, А НЕ ДЕНЬ. Две ямы,
    #    разделённые возвратом к максимуму, это два эпизода; одна яма
    #    длиной в четверо суток - один.
    dd = np.array([0., 1., 2., 1., 0., 0., 3., 1., 0.])
    eps = episodes(dd)
    assert len(eps) == 2, eps
    assert [round(e[2], 6) for e in eps] == [3.0, 2.0], eps

    # 2. ПРОСАДКА СЧИТАЕТСЯ ОТ НУЛЯ (депозита): плавающий плюс не банкуется,
    #    и час в плюсе не поднимает пик, от которого меряются следующие ямы.
    flo = np.array([0., 5., 3., -7., 2.])
    assert list(drawdown(flo)) == [0., 0., 0., 7., 0.]

    # 3. LEAVE-ONE-OUT: пол без худшего эпизода это ВТОРОЙ по глубине, и
    #    падение вдвое означает, что пол был одним событием.
    c = concentration(np.array([0., 10., 0., 2., 0.]))
    assert c["floor"] == 10.0 and c["floor_wo_top"] == 2.0, c
    assert abs(c["share_of_second"] - 0.2) < 1e-9, c

    # 4. УСТОЙЧИВЫЙ ЗНАМЕНАТЕЛЬ - СРЕДНЕЕ ПЯТИ ХУДШИХ, и при одном эпизоде
    #    он равен полу (делить не на что).
    c1 = concentration(np.array([0., 4., 0.]))
    assert c1["robust"] == 4.0 and c1["n_episodes"] == 1, c1
    dd2 = np.zeros(21)
    for i, v in enumerate([10., 8., 6., 4., 2., 1.]):
        dd2[1 + 3 * i] = v
    c2 = concentration(dd2)
    assert c2["n_episodes"] == 6, c2
    assert abs(c2["robust"] - 6.0) < 1e-9, c2      # (10+8+6+4+2)/5

    # 5. ПУСТАЯ ПРОСАДКА - НОЛЬ, А НЕ ОШИБКА.
    c3 = concentration(np.zeros(5))
    assert c3["n_episodes"] == 0 and c3["floor"] == 0.0

    # 6. ПОЛОВИНЫ РЕЖУТСЯ ПО ВРЕМЕНИ. Неравномерная сетка часов не должна
    #    давать перекос по числу точек.
    h = np.array([0, 1, 2, 100, 101], dtype="int64")
    f = np.array([0., -1., 0., 0., -5.])
    (ca, cb), split = half_floors(h, f)
    assert split == 50, split

    # 7. ЗАКРЫТЫЙ ЧАС (None) НЕСЁТ СТОЯЩИЙ ПЛАВАЮЩИЙ, А НЕ НОЛЬ (T-513). Корзина
    #    стоит через выходные; прочитанная как ноль, она "восставала" на каждом
    #    открытии недели, и вся стоящая просадка шла в приросты ущерба.
    #    dw-11 M3: the carried value is the last live MIN (the statistic live hours
    #    use), not the close - the close/min mix booked (9 - 6) at the reopen where a
    #    min-to-min reading books 9 - 8.
    run7 = {"hourly_curves": {
        "long": {"hour_epoch": [0, 3600, 7200, 10800, 14400, 18000],
                 "floating_min": [-5.0, -8.0, None, None, -9.0, 0.0],
                 "floating_close": [-4.0, -6.0, None, None, -9.0, 0.0]},
        "short": {"hour_epoch": [0, 3600, 7200, 10800, 14400, 18000],
                  "floating_min": [0.0, 0.0, None, None, 0.0, 0.0],
                  "floating_close": [0.0, 0.0, None, None, 0.0, 0.0]}}}
    h7, f7 = curves(run7)
    assert list(f7) == [-5.0, -8.0, -8.0, -8.0, -9.0, 0.0], f7
    dd7 = drawdown(f7)
    inc7 = np.diff(dd7, prepend=0.0)
    assert abs(float(inc7[inc7 > 0].sum()) - 9.0) < 1e-9, inc7           # 5 + 3 + (9 - 8); the close carry gave 11, zeros gave 17

    print("t417_floor_lottery: 8 самопроверок пройдено")
    return 0


def champions_report():
    import numpy as np
    with open(CHAMPS, encoding="utf-8") as f:
        reg = json.load(f)
    rows = []
    for c in reg:
        if c["symbol"] in BANNED:
            continue
        cat = os.path.join(ROOT, "run_catalog", c["catalog"])
        hit = None
        for p in glob.glob(os.path.join(cat, "*%s*" % c["run_id"][:8])):
            try:
                op = (gzip.open(p, "rt", encoding="utf-8") if p.endswith(".gz")
                      else open(p, encoding="utf-8"))
                with op as fh:
                    hit = json.load(fh)
                break
            except Exception:                                # noqa: BLE001
                continue
        if not hit:
            continue
        best = pick_run(hit)
        if best is None:
            continue
        h, flo = curves(best)
        if h is None:
            continue
        dd = drawdown(flo)
        con = concentration(dd)
        import pandas as pd
        i = int(dd.argmax())
        rows.append({"symbol": c["symbol"], "run_id": c["run_id"],
                     "card_floor": abs(float(best.get("equity_max_drawdown") or 0.0)),
                     "card_initial": abs(float(best.get("initial_equity_drawdown_max") or 0.0)),
                     "worst_day": str(pd.Timestamp(int(h[i]), unit="s").date()),
                     **con})
    return rows


def transfer_report():
    """Переносится ли ПОРЯДОК конфигов по знаменателю между половинами."""
    from rank_signal import signal
    rows = _pool_rows()
    a_max, b_max, a_rob, b_rob = [], [], [], []
    kept = straddling = dropped = 0
    for rid, h, flo in rows:
        (ca, cb), _ = half_floors(h, flo)
        if ca:
            straddling += ca["straddling"]
        if not ca or not cb or not ca["floor"] or not cb["floor"]:
            # after the purge a half may have no episode of its own (a candidate whose only episode straddles the split): named, not dropped silently
            dropped += 1
            continue
        kept += 1
        a_max.append(ca["floor"]); b_max.append(cb["floor"])
        a_rob.append(ca["robust"]); b_rob.append(cb["robust"])
    out = []
    if kept >= 5:
        out.append(("пол = максимум", signal(a_max, b_max, "пол = максимум")))
        out.append(("пол = среднее %d худших" % TOP_K,
                    signal(a_rob, b_rob, "пол = среднее %d худших" % TOP_K)))
    return kept, out, straddling, dropped


#: the points of the window (as a fraction of its time span) at which the floor transfer is read; the midpoint alone is one draw of which event falls into which half
SPLIT_FRACS = (0.25, 0.33, 0.40, 0.50, 0.60, 0.67, 0.75)


def transfer_splits(rows=None, fracs=SPLIT_FRACS) -> list:
    """The transfer of the floor ranking between the two parts of the window at SEVERAL split points, straddling episodes purged from both parts (T-525, dw-12 A-F4).

    Why not the midpoint alone: on 02.10 the verdict of the midpoint changed three times with the definition of a half (both halves count a straddler: max rho +0.56 and robust +0.78
    ranked; the straddler goes to the half where it starts: +0.03 and +0.37, neither; the straddler is purged: +0.15 and +0.66), because every candidate of the pool carries one
    open basket across the middle and one event decides the floor on both sides. Returns [(fraction, split epoch, kept, dropped, purged episodes, {"max": signal, "robust": signal})];
    "dropped" are the candidates left without an episode of their own in one of the parts, named and not hidden."""
    from rank_signal import signal
    rows = rows if rows is not None else _pool_rows()
    if not rows:
        return []
    t0 = min(int(h[0]) for _r, h, _f in rows)
    t1 = max(int(h[-1]) for _r, h, _f in rows)
    out = []
    for frac in fracs:
        split = int(t0 + frac * (t1 - t0))
        am, bm, ar, br = [], [], [], []
        kept = dropped = cross = 0
        for _rid, h, flo in rows:
            (ca, cb), _ = half_floors(h, flo, split=split)
            if ca:
                cross += ca["straddling"]
            if not ca or not cb or not ca["floor"] or not cb["floor"]:
                dropped += 1
                continue
            kept += 1
            am.append(ca["floor"]); bm.append(cb["floor"])
            ar.append(ca["robust"]); br.append(cb["robust"])
        sig = {}
        if kept >= 5:
            sig["max"] = signal(am, bm, "пол = максимум")
            sig["robust"] = signal(ar, br, "пол = среднее %d худших" % TOP_K)
        out.append((frac, split, kept, dropped, cross, sig))
    return out


def render_splits(table: list) -> list:
    """The lines of the split table for the report."""
    import datetime as _dt
    L = ["ПЕРЕНОС ПО ТОЧКАМ РАЗДЕЛА ОКНА (переходящий эпизод исключён из обеих частей; ранжировать можно при rho > 0.4 И drift/spread < 1.0)",
         "%6s %-10s %6s %8s %9s | %-30s | %-30s" % ("доля", "дата", "в выв.", "без эпиз.", "исключ.", "пол = максимум: rho, d/s", "среднее %d худших: rho, d/s" % TOP_K)]
    for frac, split, kept, dropped, cross, sig in table:
        def cell(k):
            s = sig.get(k)
            if not s:
                return "(мало кандидатов)"
            ds = (s["drift"] / s["spread"]) if s.get("spread") else float("inf")
            ok = s["rho"] is not None and s["rho"] > 0.4 and ds < 1.0
            return "%+.2f, %.2f  %s" % (s["rho"], ds, "ПРИГОДЕН" if ok else "нельзя")
        day = _dt.datetime.fromtimestamp(split, _dt.timezone.utc).strftime("%Y-%m-%d")
        L.append("%6.2f %-10s %6d %8d %9d | %-30s | %-30s" % (frac, day, kept, dropped, cross, cell("max"), cell("robust")))
    return L


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--champions", action="store_true")
    ap.add_argument("--transfer", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return _selftest()

    import provenance
    import statistics as st
    L = ["T-417: ПОЛ - ОДНО СОБЫТИЕ ИЛИ СВОЙСТВО КОНФИГА"]
    data = {}
    do_all = not (a.champions or a.transfer)

    if a.champions or do_all:
        rows = champions_report()
        data["champions"] = rows
        L.append(provenance.stamp(
            profile="без прогонов: почасовые кривые из карточек, floating_min",
            units={"ног": len(rows), "устойчивый знаменатель": "среднее %d худших"
                   % TOP_K},
            window="окно карточки",
            source="чемпионы T215; метод сверен с initial_equity_drawdown_max"))
        L.append("")
        L.append("%-8s %10s %10s %10s %9s %8s %7s  %s"
                 % ("символ", "пол карт", "пол крив", "без худшего", "доля 2-го",
                    "устойч", "эпизод", "худший день"))
        shares = []
        for r in sorted(rows, key=lambda z: z["symbol"]):
            shares.append(r["share_of_second"])
            L.append("%-8s %10.0f %10.0f %10.0f %9.2f %8.0f %7d  %s"
                     % (r["symbol"], r["card_floor"], r["floor"],
                        r["floor_wo_top"], r["share_of_second"], r["robust"],
                        r["n_episodes"], r["worst_day"]))
        if shares:
            L.append("")
            L.append("ДОЛЯ ВТОРОГО ЭПИЗОДА ОТ ПОЛА: медиана %.2f, минимум %.2f, "
                     "максимум %.2f" % (st.median(shares), min(shares), max(shares)))
            hard = [r["symbol"] for r in rows if r["share_of_second"] < 0.5]
            L.append("ПОЛ - ОДНО СОБЫТИЕ (второй эпизод меньше половины) у %d ног "
                     "из %d: %s" % (len(hard), len(rows), ", ".join(sorted(hard))))
        L.append("")

    if a.transfer or do_all:
        kept, sets, straddling, dropped = transfer_report()
        data["transfer_n"] = kept
        data["transfer_straddling"] = straddling
        data["transfer_dropped"] = dropped
        L.append("ПЕРЕНОС ПОРЯДКА ПО ЗНАМЕНАТЕЛЮ МЕЖДУ ПОЛОВИНАМИ ОКНА")
        L.append("кандидатов в выводе: %d" % kept)
        L.append("эпизод, переходящий через середину, ИСКЛЮЧЁН из обеих половин (T-525, dw-12 A-F4: иначе глубина, достигнутая в "
                 "судящей половине, попадает в отбирающую); исключено эпизодов: %d; кандидатов без собственного эпизода в одной "
                 "из половин после исключения (в вывод не вошли): %d" % (straddling, dropped))
        if sets:
            from rank_signal import render
            L.append(render([s for _, s in sets]))
            data["transfer"] = {n: {k: v for k, v in s.items()
                                    if isinstance(v, (int, float, str, bool))}
                                for n, s in sets}
        else:
            L.append("кандидатов не хватило на вывод")
        L.append("")
        table = transfer_splits()
        if table:
            L += render_splits(table)
            data["transfer_splits"] = [{"frac": f, "split": sp, "kept": k, "dropped": d, "purged": c,
                                        **{n: {kk: vv for kk, vv in sg.items() if isinstance(vv, (int, float, str, bool))} for n, sg in s.items()}}
                                       for f, sp, k, d, c, s in table]
            L.append("")

    L.append("ЧИТАТЬ ТАК: если второй эпизод сильно мельче первого, пол это ОДНО")
    L.append("событие, и доход/пол мерит не качество конфига, а то, случилось ли")
    L.append("это событие с ним. Если устойчивый знаменатель переносится между")
    L.append("половинами лучше максимума - менять надо знаменатель, и это")
    L.append("бесплатно.")
    text = "\n".join(L) + "\n"
    with open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(text)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
