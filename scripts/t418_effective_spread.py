# -*- coding: utf-8 -*-
"""T-418: ЭФФЕКТИВНЫЙ СПРЕД - СКОЛЬКО ПЛАТИТ СЕТКА, А НЕ СКОЛЬКО СТОИТ ЛЕНТА.

ЗАЧЕМ. Весь проект считает стоимость спреда по ленте: средний спред символа
за окно. Но сетка торгует НЕ В СЛУЧАЙНУЮ МИНУТУ. Она добирает колено, когда
цена побежала, и закрывает корзину, когда тейк догнало движением - то есть
её ордера падают ровно в те минуты, когда спред раздвинут. Если так, то
средний спред ленты - не та цена, которую мы платим, и все оценки издержек,
построенные на нём, занижены на неизвестный множитель.

ЧТО СЧИТАЕТСЯ. Три числа спреда на одном и том же символе и окне:
  ПО ВРЕМЕНИ  - простое среднее по минутам ленты (так мерил проект);
  ПО ТИКАМ    - среднее, взвешенное числом тиков в минуте (ближе к рынку);
  ПО СОБЫТИЯМ - среднее по тем минутам, в которые у чемпиона РЕАЛЬНО
                открылась или закрылась корзина, с кратностью: минута с
                тремя ордерами входит трижды, потому что платим трижды.
И отдельно - размах минуты события против размаха средней минуты: это
механизм, а не следствие. Спред раздвинут ТАМ, ГДЕ ЦЕНА ХОДИТ.

ПОЧЕМУ ЭТО НЕ ПЕРЕОТКРЫТИЕ ПРОСКАЛЬЗЫВАНИЯ (T-416). Проскальзывание - это
разница между ценой намерения и ценой исполнения на ОДНОМ тике. Здесь тик
ровно тот, что был: платится честный спред честного тика, просто тик выбран
не случайно. Два разных вычета из одной выручки.

ЧТО ЭТО МЕНЯЕТ И ЧТО НЕ МЕНЯЕТ. Движок НЕ ошибается: он читает bid/ask с
ленты и платит то, что там стоит. Ошибается АРИФМЕТИКА ВОКРУГ него - всякая
фраза вида "спред символа 0.23 пипса, значит издержка такая-то". Множитель
отсюда - поправка именно к таким оценкам.

ЗАПУСК:
    python -X utf8 scripts/t418_effective_spread.py --self-test
    python -X utf8 scripts/t418_effective_spread.py --collect      # прогоны
    python -X utf8 scripts/t418_effective_spread.py                # отчёт
"""
# netprofit:ok - о доходе прогона не судит, считает цену исполнения.
# table:ok - таблица ОПИСАТЕЛЬНАЯ: перепись спреда по символам, не вердикт рук.
# rank:ok - ранжирования нет: символы не отбираются, строки только сортируются.
import argparse
import gzip
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

MIN_DIR = os.path.join(ROOT, "docs", "reports", "T426_minutes")
MIN_DIR_DUKA = os.path.join(ROOT, "docs", "reports", "T426_minutes_duka")
CYC_DIR = os.path.join(ROOT, "docs", "reports", "T418_cycles")
CYC_DIR_DUKA = os.path.join(ROOT, "docs", "reports", "T418_cycles_duka")
T414 = os.path.join(ROOT, "docs", "reports", "T414_tape_swap.json.cycles.gz")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T418_effective_spread.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T418_effective_spread.json")
D_FROM, D_TO = "2022-06-01", "2026-07-15"
DEPOSIT = 90000.0
OURS = os.path.join(ROOT, "tick_cache")


def event_minutes(cycles):
    """[метка минуты] по одному входу на КАЖДОЕ событие ордера.

    Кратность намеренная: минута, в которую случились три события, входит
    трижды - потому что спред в ней платится трижды. Усреднение по
    УНИКАЛЬНЫМ минутам ответило бы на другой вопрос ("в каких минутах мы
    бываем"), а платим мы за события.

    Открытие есть у каждой корзины; закрытие - только у закрытой. Висяк на
    конце окна закрытия не имел, и приписать ему минуту значило бы выдумать
    сделку.
    """
    import numpy as np
    out = []
    for c in cycles or []:
        ot = c.get("open_time")
        if ot:
            out.append(("open", ot))
        if c.get("closed") and c.get("close_time"):
            out.append(("close", c["close_time"]))
    if not out:
        return np.array([], dtype="datetime64[m]"), np.array([], dtype=object)
    kinds = np.array([k for k, _ in out], dtype=object)
    mins = np.array([t for _, t in out], dtype="datetime64[m]")
    return mins, kinds


def weighted(vals, w):
    """Среднее, взвешенное весами. Пустое - None, а не ноль: ноль спреда
    означал бы бесплатную торговлю и занизил бы издержку молча."""
    import numpy as np
    v = np.asarray(vals, dtype=float)
    ww = np.asarray(w, dtype=float)
    s = float(ww.sum())
    if not len(v) or s <= 0:
        return None
    return float((v * ww).sum() / s)


def at_events(frame, mins):
    """Позиции строк переписи для названных минут; ненайденные отброшены.

    Минута, для которой в ленте нет строки, ОТБРАСЫВАЕТСЯ, а не заменяется
    средним: подстановка среднего тянула бы ответ ровно к тому числу,
    которое мы проверяем.
    """
    import numpy as np
    key = frame["minute"].values.astype("datetime64[m]")
    if not len(key) or not len(mins):
        return np.array([], dtype=int), np.array([], dtype=int)
    pos = np.searchsorted(key, mins)
    pos_c = np.clip(pos, 0, len(key) - 1)
    ok = (pos < len(key)) & (key[pos_c] == mins)
    return np.nonzero(ok)[0], pos_c[ok]


def measure(frame, cycles):
    """Три спреда и два размаха по одному символу."""
    import numpy as np
    sp = frame["sp"].values.astype(float)
    n = frame["n"].values.astype(float)
    rng = frame["range"].values.astype(float)
    mins, kinds = event_minutes(cycles)
    idx, pos = at_events(frame, mins)
    res = {
        "minutes": int(len(sp)),
        "events": int(len(mins)),
        "events_hit": int(len(idx)),
        "sp_time": float(sp.mean()) if len(sp) else None,
        "sp_tick": weighted(sp, n),
        "rng_time": float(rng.mean()) if len(rng) else None,
    }
    if not len(idx):
        return res
    res["sp_event"] = float(sp[pos].mean())
    res["rng_event"] = float(rng[pos].mean())
    k = kinds[idx]
    for tag in ("open", "close"):
        m = (k == tag)
        if m.any():
            res["sp_" + tag] = float(sp[pos[m]].mean())
            res["n_" + tag] = int(m.sum())
    for a, b in (("time", "sp_time"), ("tick", "sp_tick")):
        if res.get(b):
            res["ratio_" + a] = res["sp_event"] / res[b]
    if res.get("rng_time"):
        res["ratio_range"] = res["rng_event"] / res["rng_time"]
    return res


def _selftest() -> int:
    import pandas as pd

    def fr(spreads, counts, ranges=None, start="2024-03-01 00:00"):
        mm = pd.date_range(start, periods=len(spreads), freq="min")
        return pd.DataFrame({"minute": mm, "sp": spreads, "n": counts,
                             "range": ranges if ranges is not None
                             else [1.0] * len(spreads)})

    # 1. РАВНОМЕРНЫЕ СОБЫТИЯ ДАЮТ ОТНОШЕНИЕ РОВНО ЕДИНИЦУ. Если бы прибор
    #    не умел выдать единицу на контроле, любое число выше единицы было
    #    бы его собственным смещением, а не свойством сетки.
    f = fr([1.0, 2.0, 3.0, 4.0], [10, 10, 10, 10])
    cyc = [{"open_time": "2024-03-01T00:00:00", "closed": True,
            "close_time": "2024-03-01T00:01:00"},
           {"open_time": "2024-03-01T00:02:00", "closed": True,
            "close_time": "2024-03-01T00:03:00"}]
    r = measure(f, cyc)
    assert r["events"] == 4 and r["events_hit"] == 4, r
    assert abs(r["ratio_time"] - 1.0) < 1e-9, r

    # 2. СОБЫТИЯ В ДОРОГИХ МИНУТАХ ПОДНИМАЮТ ОТНОШЕНИЕ ВЫШЕ ЕДИНИЦЫ.
    cyc2 = [{"open_time": "2024-03-01T00:03:00", "closed": True,
             "close_time": "2024-03-01T00:03:00"}]
    r2 = measure(f, cyc2)
    assert abs(r2["sp_event"] - 4.0) < 1e-9, r2
    assert abs(r2["ratio_time"] - 1.6) < 1e-9, r2

    # 3. КРАТНОСТЬ МИНУТЫ СОХРАНЯЕТСЯ: три события в одной минуте это три
    #    платежа. Схлопывание в уникальные минуты ответило бы на другой
    #    вопрос и занизило бы вес дорогих минут.
    cyc3 = [{"open_time": "2024-03-01T00:03:00", "closed": False},
            {"open_time": "2024-03-01T00:03:30", "closed": False},
            {"open_time": "2024-03-01T00:00:00", "closed": False}]
    r3 = measure(f, cyc3)
    assert r3["events"] == 3, r3
    assert abs(r3["sp_event"] - (4.0 + 4.0 + 1.0) / 3) < 1e-9, r3

    # 4. ВИСЯК НЕ ДАЁТ ЗАКРЫТИЯ. Приписать ему минуту значило бы выдумать
    #    сделку, которой не было.
    mins, kinds = event_minutes([{"open_time": "2024-03-01T00:00:00",
                                  "closed": False,
                                  "close_time": "2024-03-01T00:01:00"}])
    assert len(mins) == 1 and kinds[0] == "open", (mins, kinds)

    # 5. ВЗВЕШИВАНИЕ ПО ТИКАМ - ЭТО ДРУГОЕ ЧИСЛО, и прибор обязан их
    #    различать: плотная дешёвая минута тянет тиковое среднее вниз.
    f5 = fr([1.0, 5.0], [90, 10])
    r5 = measure(f5, [{"open_time": "2024-03-01T00:00:00", "closed": False}])
    assert abs(r5["sp_time"] - 3.0) < 1e-9, r5
    assert abs(r5["sp_tick"] - 1.4) < 1e-9, r5

    # 6. МИНУТА, КОТОРОЙ НЕТ В ЛЕНТЕ, ОТБРАСЫВАЕТСЯ, а не подставляется
    #    средним; счётчик попаданий обязан это показать.
    r6 = measure(f, [{"open_time": "2025-01-01T00:00:00", "closed": False}])
    assert r6["events"] == 1 and r6["events_hit"] == 0, r6
    assert "sp_event" not in r6, r6

    # 7. МЕТКА РЕЖЕТСЯ ДО МИНУТЫ ВНИЗ, а не округляется: событие в 00:03:59
    #    платит спред минуты 00:03, а не следующей.
    r7 = measure(f, [{"open_time": "2024-03-01T00:03:59.9", "closed": False}])
    assert abs(r7["sp_event"] - 4.0) < 1e-9, r7

    # 8. ОТКРЫТИЯ И ЗАКРЫТИЯ РАЗДЕЛЯЮТСЯ, иначе нельзя проверить, платит ли
    #    добор колена дороже, чем выход по тейку.
    r8 = measure(f, [{"open_time": "2024-03-01T00:03:00", "closed": True,
                      "close_time": "2024-03-01T00:00:00"}])
    assert abs(r8["sp_open"] - 4.0) < 1e-9 and abs(r8["sp_close"] - 1.0) < 1e-9, r8

    # 9. ПУСТОЙ СПИСОК КОРЗИН НЕ РОНЯЕТ И НЕ ВЫДУМЫВАЕТ ЧИСЛО.
    r9 = measure(f, [])
    assert r9["events"] == 0 and "ratio_time" not in r9, r9
    assert weighted([], []) is None and weighted([1.0], [0.0]) is None

    # 10a. СОСРЕДОТОЧЕННОСТЬ СЧЁТА СЧИТАЕТСЯ ОТ СУММЫ, А НЕ ОТ ЧИСЛА.
    #      Ровное распределение обязано дать долю, равную доле событий -
    #      иначе мера показывает перекос там, где его нет.
    import numpy as np
    flat = np.ones(100)
    c = concentration(flat, quantiles=(10,))
    assert abs(c["top"][10]["share"] - 0.10) < 1e-9, c

    #      А один огромный платёж обязан дать почти всё.
    spike = np.concatenate([np.ones(99), [10000.0]])
    c2 = concentration(spike, quantiles=(1,))
    assert c2["top"][1]["share"] > 0.98, c2
    assert concentration([]) is None
    assert concentration([0.0, 0.0]) is None

    # 10b. ПОРОГ СЧИТАЕТ И СОБЫТИЯ, И ДЕНЬГИ - одно без другого обманчиво:
    #      "отрезали 8% событий" звучит дёшево, пока не сказано, что это
    #      две трети счёта.
    cap = above_cap([0.1] * 90 + [5.0] * 10, 1.0)
    assert cap["n"] == 10, cap
    assert abs(cap["share_events"] - 0.10) < 1e-9, cap
    assert abs(cap["share_cost"] - 50.0 / 59.0) < 1e-9, cap
    assert above_cap([], 1.0) is None

    # 10. ТИКОВАЯ ТОЧНОСТЬ БЕРЁТ ПОСЛЕДНИЙ ТИК НЕ ПОЗЖЕ МЕТКИ. Взять
    #     следующий значило бы подглядеть в будущее на величину спреда.
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        q = os.path.join(tmp, "t.parquet")
        tt = pd.to_datetime(["2024-03-01 10:00:00", "2024-03-01 10:00:10",
                             "2024-03-01 10:00:20"])
        pd.DataFrame({"time": tt, "bid": [1.1000, 1.1000, 1.1000],
                      "ask": [1.1001, 1.1005, 1.1002]}).to_parquet(q, index=False)
        ev = np.array(["2024-03-01T10:00:15", "2024-03-01T10:00:20",
                       "2024-03-01T10:00:09"],
                      dtype="datetime64[ns]").astype("int64")
        _, got = tick_exact(q, 0.0001, ev)
        # отсортовано по времени: 10:00:09 -> тик 10:00:00 (1 пипс),
        # 10:00:15 -> тик 10:00:10 (5), 10:00:20 -> ровно этот тик (2)
        assert abs(got[0] - 1.0) < 1e-6, got
        assert abs(got[1] - 5.0) < 1e-6, got
        assert abs(got[2] - 2.0) < 1e-6, got

        # 11. СОБЫТИЕ РАНЬШЕ НАЧАЛА ЛЕНТЫ ОСТАЁТСЯ nan, а не берёт первый
        #     тик: подставить котировку, которой не было, значит выдумать её.
        ev2 = np.array(["2024-02-01T00:00:00"],
                       dtype="datetime64[ns]").astype("int64")
        _, g2 = tick_exact(q, 0.0001, ev2)
        assert np.isnan(g2[0]), g2

        # 12. ГРАНИЦА ПАЧКИ НЕ ТЕРЯЕТ СОБЫТИЕ. Событие между последним тиком
        #     одной пачки и первым тиком следующей обязано взять последний
        #     тик ПРЕДЫДУЩЕЙ - это тот самый класс, на котором уже один раз
        #     погорела склейка лент (события сваливались в хвост).
        ev3 = np.array(["2024-03-01T10:00:05"],
                       dtype="datetime64[ns]").astype("int64")
        _, g3 = tick_exact(q, 0.0001, ev3, batch=1)
        assert abs(g3[0] - 1.0) < 1e-6, g3
        ev4 = np.array(["2024-03-01T10:00:15", "2024-03-01T10:00:25"],
                       dtype="datetime64[ns]").astype("int64")
        _, g4 = tick_exact(q, 0.0001, ev4, batch=1)
        assert abs(g4[0] - 5.0) < 1e-6 and abs(g4[1] - 2.0) < 1e-6, g4

    print("t418_effective_spread: 14 самопроверок пройдено")
    return 0


def missing_legs(cyc_dir=None):
    """Чемпионы, чьих корзин в наборе НЕТ, и сколько их.

    ЗАЧЕМ ОТДЕЛЬНОЙ ФУНКЦИЕЙ. Приборы, считающие по корзинам, печатают
    "ног N" - и молча считают по тем, что нашлись. 24.09 выяснилось, что
    AUDNZD не собирается вовсе: тиков этой ноги в кэше нет ни за одно
    окно. Разница между "судили 21 ногу" и "судили 20 из 21" - это
    разница между таблицей и таблицей с дыркой, и читатель обязан видеть
    её в отчёте, а не выводить вычитанием.
    """
    import glob as _g
    from t414_cliff_map import champions
    have = {os.path.basename(x)[:-8]
            for x in _g.glob(os.path.join(cyc_dir or CYC_DIR, "*.json.gz"))}
    all_ = [c["symbol"] for c in champions()]
    return sorted(set(all_) - have), len(all_)


def legs_line(cyc_dir=None):
    """Строка для отчёта: сколько ног судится и кого нет."""
    miss, total = missing_legs(cyc_dir)
    if not miss:
        return "НОГ В СУДЕ: %d из %d - все." % (total, total)
    return ("НОГ В СУДЕ: %d из %d. НЕТ КОРЗИН У: %s"
            % (total - len(miss), total, ", ".join(miss)))


def save(sym, cycles, cyc_dir=None):
    """Ужатая запись корзин. НАПРАВЛЕНИЕ ХРАНИТСЯ ОБЯЗАТЕЛЬНО (поправка
    23.09): без него нельзя взвесить событие лотом, потому что лестница
    лотов у сторон разная - у этой карточки множитель 1.19 на buy против
    2.02 на sell. Первый пересчёт без направления посчитал все 940 корзин
    продажными и завысил счёт с 978.3 до 997.7."""
    cyc_dir = cyc_dir or CYC_DIR
    os.makedirs(cyc_dir, exist_ok=True)
    # ПРИБЫЛЬ И ВРЕМЯ ЖИЗНИ ХРАНЯТСЯ ТОЖЕ (поправка 23.09): без них нельзя
    # определить "фатальную" корзину ДЕНЬГАМИ вместо 720 часов (T-437), а
    # старое определение по времени оказалось плохим прокси - 48.6%
    # фатальных корзин закрылись В ПЛЮС.
    # ПРИЧИНА ЗАКРЫТИЯ ХРАНИТСЯ ТОЖЕ (поправка 24.09). T-437 показал, что у
    # sell на четвёртом колене закрывается в МИНУС 37.2% корзин при
    # фатальности по времени 0.6%. Сетка по замыслу не закрывается в
    # убыток - значит эти корзины закрыл кто-то другой (стоп-аут, дневное
    # закрытие, гард, укус, частичный выход или ct при отрицательном
    # ярусном тейке), и без этого поля вопрос "почему" не имеет ответа.
    slim = [{"open_time": c.get("open_time"), "close_time": c.get("close_time"),
             "closed": bool(c.get("closed")), "levels": c.get("levels"),
             "direction": c.get("direction"), "profit": c.get("profit"),
             "lifetime_hours": c.get("lifetime_hours"),
             "close_reason": c.get("close_reason"),
             # ЛОТ-СЕКУНДЫ (поправка 24.09). T-435 нашёл, что sell тяжелее
             # у 14 ног из 20, а перекос ленты предсказывает сторону хуже
             # монетки - значит асимметрия не в ленте. Следующая гипотеза
             # видна прямо в списке тяжёлых: AUDJPY, AUDCHF, EURCHF,
             # GBPCHF, USDJPY - это пары, где sell платит отрицательный
             # своп. Своп платится за ЛОТ-НОЧИ, и мерить его нечем, пока
             # запись корзины не несёт лот-секунд (T-172 завёл поле ровно
             # за этим).
             "lot_seconds": c.get("lot_seconds")}
            for c in cycles or []]
    with gzip.open(os.path.join(cyc_dir, "%s.json.gz" % sym), "wt",
                   encoding="utf-8") as f:
        json.dump(slim, f, ensure_ascii=False)
    return len(slim)


def load_cycles(sym, cyc_dir=None):
    p = os.path.join(cyc_dir or CYC_DIR, "%s.json.gz" % sym)
    if not os.path.exists(p):
        return None
    with gzip.open(p, "rt", encoding="utf-8") as f:
        return json.load(f)


def seed_from_t414():
    """Разовый перенос: корзины EURUSD на обеих лентах уже посчитаны в T-414
    тем же чемпионом и тем же окном - повторять прогон незачем.

    ЧУЖАЯ ЛЕНТА СУДИТСЯ СВОИМИ КОРЗИНАМИ. На ней чемпион открылся в ДРУГИЕ
    моменты (968 корзин против 940), и подставить туда наши метки значило бы
    измерить, что чужая лента стоила бы в наши минуты - вопрос, которого
    никто не задавал.
    """
    got = False
    if not os.path.exists(T414):
        return False
    with gzip.open(T414, "rt", encoding="utf-8") as f:
        d = json.load(f)
    for arm, cdir in (("наша лента", CYC_DIR), ("чужая лента", CYC_DIR_DUKA)):
        if load_cycles("EURUSD", cdir) is None and d.get(arm):
            save("EURUSD", d[arm], cdir)
            got = True
    return got


def tick_exact(path, pip, ev_ns, batch=4_000_000):
    """Спред ТОГО САМОГО тика, что стоял в момент ордера, потоком по файлу.

    ЗАЧЕМ ОТДЕЛЬНО ОТ МИНУТ. Минутное среднее - это оценка снизу или сверху,
    неизвестно какая: ордер падает в ту часть минуты, где цена дёрнулась, и
    спред там может быть шире среднего по минуте. Пока это не измерено на
    тиках, под выводом висит оговорка, а оговорка - мусор под ковром.

    Берётся ПОСЛЕДНИЙ тик НЕ ПОЗЖЕ метки: движок исполняет по текущей
    котировке, а не по следующей. События раньше начала ленты остаются nan -
    подставить им первый тик значило бы выдумать котировку.
    """
    import numpy as np
    import pyarrow.parquet as pq
    ev = np.sort(np.asarray(ev_ns, dtype="int64"))
    out = np.full(ev.shape, np.nan, dtype=float)
    ei = 0
    prev = np.nan
    pf = pq.ParquetFile(path)
    for b in pf.iter_batches(batch_size=batch, columns=["time", "bid", "ask"]):
        t = b.column("time").to_numpy(zero_copy_only=False).astype("datetime64[ns]").astype("int64")
        sp = ((b.column("ask").to_numpy(zero_copy_only=False)
               - b.column("bid").to_numpy(zero_copy_only=False)) / pip)
        if not len(t):
            continue
        while ei < len(ev) and ev[ei] < t[0]:
            out[ei] = prev
            ei += 1
        j = ei + int(np.searchsorted(ev[ei:], t[-1], side="right"))
        if j > ei:
            k = np.searchsorted(t, ev[ei:j], side="right") - 1
            out[ei:j] = sp[k]
            ei = j
        prev = float(sp[-1])
        if ei >= len(ev):
            break
    while ei < len(ev):
        out[ei] = prev
        ei += 1
    return ev, out


def collect(symbols=None):
    """Корзины чемпионов - прогоном, по одному, с сохранением на диск."""
    from python_bridge.catalog.store import RunCatalog
    from run_fixed_pass import run_fixed_pass
    from t414_cliff_map import champions
    if seed_from_t414():
        print("[спред] EURUSD взят из T-414 без прогона", flush=True)
    chs = [c for c in champions()
           if symbols is None or c["symbol"] in set(symbols)]
    for i, ch in enumerate(chs, 1):
        sym = ch["symbol"]
        if load_cycles(sym) is not None:
            continue
        # ПЕРЕПИСЬ МИНУТ НУЖНА ЗАМЕРУ СПРЕДА, А НЕ СБОРУ КОРЗИН. Раньше её
        # отсутствие пропускало ногу целиком, и с 23.09 это стало дорого:
        # корзины кормят уже четыре прибора (T-434, T-435, T-437, T-439), и
        # AUDNZD молча выпадал из всех. Отсутствие названо вслух, но сбор
        # идёт: отчёт по спреду и так строится по файлам переписи (rows()),
        # поэтому нога без переписи в него просто не попадёт.
        if not os.path.exists(os.path.join(MIN_DIR, "%s.parquet" % sym)):
            print("[спред] %-8s переписи минут нет - корзины собираю, в счёт "
                  "за спред нога не войдёт" % sym, flush=True)
        t0 = time.time()
        sink = {}
        try:
            run_fixed_pass(RunCatalog(os.path.join(ROOT, "run_catalog",
                                                   ch["catalog"])),
                           ch["run_id"], sym, DEPOSIT, "none",
                           date_from=D_FROM, date_to=D_TO, save=False,
                           require_cache=True, cache_dir=OURS, sink=sink)
        except Exception as e:                                   # noqa: BLE001
            print("[спред] %-8s ОТКАЗ %r" % (sym, e), flush=True)
            continue
        n = save(sym, sink.get("cycles"))
        print("[спред] %2d/%d %-8s корзин %5d (%.0f с)"
              % (i, len(chs), sym, n, time.time() - t0), flush=True)
    return 0


def ticks_report(symbols, min_dir=MIN_DIR, cyc_dir=None, cache=OURS):
    """Тиковая сверка: то же число, посчитанное без минутного усреднения."""
    import datetime as dt
    import numpy as np
    import pandas as pd
    from python_bridge import tick_cache
    from t426_minute_census import pip_size
    lo = dt.datetime.strptime(D_FROM, "%Y-%m-%d")
    hi = dt.datetime.strptime(D_TO, "%Y-%m-%d")
    out = []
    for sym in symbols:
        cyc = load_cycles(sym, cyc_dir)
        mp = os.path.join(min_dir, "%s.parquet" % sym)
        if cyc is None or not os.path.exists(mp):
            continue
        path = tick_cache._find_covering_window(sym, lo, hi, cache)
        if path is None:
            print("[тики] %s: нет окна, пропуск" % sym, flush=True)
            continue
        ev = []
        for c in cyc:
            if c.get("open_time"):
                ev.append(c["open_time"])
            if c.get("closed") and c.get("close_time"):
                ev.append(c["close_time"])
        ns = np.array(ev, dtype="datetime64[ns]").astype("int64")
        t0 = time.time()
        _, got = tick_exact(path, pip_size(sym), ns)
        ok = ~np.isnan(got)
        fr = pd.read_parquet(mp, columns=["minute", "sp", "n", "range"])
        m = measure(fr, cyc)
        row = {"symbol": sym, "n": int(ok.sum()),
               "sp_tickexact": float(got[ok].mean()) if ok.any() else None,
               "sp_event_minute": m.get("sp_event"), "sp_time": m.get("sp_time"),
               "secs": time.time() - t0}
        if row["sp_tickexact"] and row["sp_time"]:
            row["ratio_time"] = row["sp_tickexact"] / row["sp_time"]
        if row["sp_tickexact"] and row["sp_event_minute"]:
            row["ratio_minute"] = row["sp_tickexact"] / row["sp_event_minute"]
        out.append(row)
        print("[тики] %-8s событий %5d, по тикам %.4f, по минутам события "
              "%.4f, по времени %.4f (%.0f с)"
              % (sym, row["n"], row["sp_tickexact"] or float("nan"),
                 row["sp_event_minute"] or float("nan"), row["sp_time"],
                 row["secs"]), flush=True)
    return out


def concentration(vals, quantiles=(1, 2, 5, 10, 20)):
    """Какую долю СЧЁТА несут верхние проценты событий.

    ЗАЧЕМ ЭТО ОТДЕЛЬНО ОТ СРЕДНЕГО. Среднее 0.3371 при медиане 0.1000
    означает, что распределение перекошено, и вопрос "сколько мы платим"
    распадается на два разных: сколько платит рядовой ордер (0.1 пипса) и
    сколько платят редкие. Ответ на второй и есть предмет ворот спреда -
    ручки, которая стоит у всех чемпионов на 50 пипсах, то есть выключена,
    и не измерена ни разу.
    """
    import numpy as np
    a_ = np.asarray(vals, dtype=float)
    a_ = a_[~np.isnan(a_)]
    if not a_.size:
        return None
    tot = float(a_.sum())
    if tot <= 0:
        return None
    srt = np.sort(a_)[::-1]
    out = {"n": int(a_.size), "total": tot, "mean": float(a_.mean()),
           "median": float(np.median(a_)), "max": float(a_.max()), "top": {}}
    for q in quantiles:
        k = max(1, int(a_.size * q / 100))
        out["top"][q] = {"k": k, "share": float(srt[:k].sum() / tot),
                         "mean": float(srt[:k].mean())}
    return out


def above_cap(vals, cap):
    """Сколько событий и какая доля счёта лежит ВЫШЕ порога спреда.

    Это верхняя граница того, что могли бы срезать ворота спреда, и ровно
    верхняя: ворота не вычёркивают издержку, они НЕ ПУСКАЮТ ордер, а
    непущенный ордер меняет всю дальнейшую траекторию. Доход тут не
    считается вовсе.
    """
    import numpy as np
    a_ = np.asarray(vals, dtype=float)
    a_ = a_[~np.isnan(a_)]
    tot = float(a_.sum())
    if not a_.size or tot <= 0:
        return None
    over = a_[a_ > cap]
    return {"cap": cap, "n": int(over.size),
            "share_events": float(over.size / a_.size),
            "share_cost": float(over.sum() / tot)}


def tail_report(symbols, cyc_dir=None, cache=OURS, caps=(0.5, 1.0, 2.0, 3.0)):
    """Насколько счёт за спред сосредоточен в редких событиях, по тиками."""
    import datetime as dt
    import numpy as np
    import provenance
    from python_bridge import tick_cache
    from t426_minute_census import pip_size
    lo = dt.datetime.strptime(D_FROM, "%Y-%m-%d")
    hi = dt.datetime.strptime(D_TO, "%Y-%m-%d")
    L = ["T-418: ГДЕ СОСРЕДОТОЧЕН СЧЁТ ЗА СПРЕД"]
    L.append(provenance.stamp(
        profile="спред ТОГО тика, что стоял в момент события ордера",
        units={"ног": len(symbols), "спред": "пипсы"},
        window="%s..%s" % (D_FROM, D_TO),
        source="лента tick_cache (наша); корзины - прогон чемпиона T215"))
    L.append("")
    L.append("СОБЫТИЯ - ОТКРЫТИЯ И ЗАКРЫТИЯ КОРЗИН. Доборы колен в записи")
    L.append("корзины отметок времени не имеют, и в счёт не вошли (долг T-418).")
    L.append("СЧЁТ НИЖЕ - В ПИПСАХ БЕЗ ВЕСА ЛОТА, И ЭТО ЗАНИЖЕНИЕ, А НЕ")
    L.append("оговорка. Пересчёт EURUSD с лестницей лотов карточки даёт 978.3")
    L.append("единицы базового лота против 633.5 без веса - в 1.54 раза")
    L.append("больше, потому что закрытие гасит ВСЮ накопленную позицию")
    L.append("(средний вес закрытия 2.34 базового лота против 1.00 у")
    L.append("открытия). В деньгах 97.8 доллара против 63, то есть 2.09%")
    L.append("четырёхлетнего дохода, а не 1.3-1.7%.")
    L.append("")
    out = []
    for sym in symbols:
        cyc = load_cycles(sym, cyc_dir)
        if cyc is None:
            continue
        path = tick_cache._find_covering_window(sym, lo, hi, cache)
        if path is None:
            continue
        ev, kinds = [], []
        for c in cyc:
            if c.get("open_time"):
                ev.append(c["open_time"])
                kinds.append("open")
            if c.get("closed") and c.get("close_time"):
                ev.append(c["close_time"])
                kinds.append("close")
        ns = np.array(ev, dtype="datetime64[ns]").astype("int64")
        order = np.argsort(ns, kind="stable")
        ks = np.array(kinds, dtype=object)[order]
        _, got = tick_exact(path, pip_size(sym), ns)
        con = concentration(got)
        if not con:
            continue
        L.append("%s: событий %d, счёт %.1f пипса, средний %.4f, медиана "
                 "%.4f, максимум %.2f"
                 % (sym, con["n"], con["total"], con["mean"], con["median"],
                    con["max"]))
        for q in sorted(con["top"]):
            t = con["top"][q]
            L.append("   верхние %2d%% событий (%4d шт) несут %5.1f%% счёта, "
                     "их средний спред %6.3f"
                     % (q, t["k"], 100.0 * t["share"], t["mean"]))
        for cap in caps:
            c2 = above_cap(got, cap)
            if c2:
                L.append("   выше %.1f пипса: %4d событий (%4.1f%%), это "
                         "%5.1f%% счёта" % (cap, c2["n"],
                                            100.0 * c2["share_events"],
                                            100.0 * c2["share_cost"]))
        for tag in ("open", "close"):
            m = (ks == tag) & ~np.isnan(got)
            if m.any():
                cc = concentration(got[m], quantiles=(5,))
                L.append("   %-6s n %4d, средний %.4f, верхние 5%% несут "
                         "%.1f%% своей половины"
                         % (tag, cc["n"], cc["mean"],
                            100.0 * cc["top"][5]["share"]))
        out.append({"symbol": sym, "concentration": con})
        L.append("")
    L.append("ЧИТАТЬ ТАК: это ВЕРХНЯЯ ГРАНИЦА того, что могли бы срезать")
    L.append("ворота спреда (max_spread стоит 50 пипсов, то есть выключены,")
    L.append("и не измерены ни разу). Ворота не вычёркивают издержку - они")
    L.append("НЕ ПУСКАЮТ ордер, а непущенный ордер меняет всю траекторию.")
    L.append("МАСШТАБ ДЕНЕГ ОСТУЖАЕТ: по измеренному наклону (218-239")
    L.append("долларов на пипс надбавки ко ВСЕМ ордерам) весь счёт в 633")
    L.append("пипса у EURUSD стоит около 60-80 долларов из 4684, то есть")
    L.append("1.3-1.7% дохода. Хвост - половина от этого. Сосредоточенность")
    L.append("велика, приз мал; судить можно только парным прогоном.")
    return "\n".join(L) + "\n", out


def rows(min_dir=MIN_DIR, cyc_dir=None):
    import glob
    import pandas as pd
    out = []
    for p in sorted(glob.glob(os.path.join(min_dir, "*.parquet"))):
        sym = os.path.basename(p)[:-8]
        cyc = load_cycles(sym, cyc_dir)
        if cyc is None:
            continue
        fr = pd.read_parquet(p, columns=["minute", "sp", "n", "range"])
        r = measure(fr, cyc)
        r["symbol"] = sym
        out.append(r)
    return out


def render(rs, extra=None):
    import provenance
    import statistics as st
    L = ["T-418: ЭФФЕКТИВНЫЙ СПРЕД - СКОЛЬКО ПЛАТИТ СЕТКА ПРОТИВ ЦЕНЫ ЛЕНТЫ"]
    L.append(provenance.stamp(
        profile="перепись минут T-426 + минуты ордеров чемпиона, "
                "кратность событий сохранена",
        units={"ног": len(rs), "спред": "пипсы"},
        window="%s..%s" % (D_FROM, D_TO),
        source="лента tick_cache (наша); корзины - прогон чемпиона T215"))
    L.append("")
    L.append("ПО ВРЕМЕНИ  - простое среднее по минутам (так мерил проект).")
    L.append("ПО ТИКАМ    - взвешенное числом тиков в минуте.")
    L.append("ПО СОБЫТИЯМ - среднее по минутам, в которые ордер РЕАЛЬНО был.")
    L.append("")
    L.append("%-8s %8s %8s %8s %8s %8s %8s %8s %8s"
             % ("символ", "событий", "время", "тики", "события", "/время",
                "/тики", "откр", "закр"))
    a_t, a_k, a_r = [], [], []
    for r in sorted(rs, key=lambda z: -(z.get("ratio_time") or 0)):
        if "sp_event" not in r:
            continue
        a_t.append(r["ratio_time"])
        a_k.append(r["ratio_tick"])
        a_r.append(r.get("ratio_range") or float("nan"))
        L.append("%-8s %8d %8.4f %8.4f %8.4f %8.3f %8.3f %8.4f %8.4f"
                 % (r["symbol"], r["events_hit"], r["sp_time"], r["sp_tick"],
                    r["sp_event"], r["ratio_time"], r["ratio_tick"],
                    r.get("sp_open") or float("nan"),
                    r.get("sp_close") or float("nan")))
    if a_t:
        L.append("")
        L.append("МЕДИАНА ОТНОШЕНИЙ: к времени %.3f, к тикам %.3f"
                 % (st.median(a_t), st.median(a_k)))
        L.append("ВЫШЕ ЕДИНИЦЫ у %d ног из %d"
                 % (sum(1 for x in a_t if x > 1.0), len(a_t)))
        good = [x for x in a_r if x == x]
        if good:
            L.append("РАЗМАХ МИНУТЫ СОБЫТИЯ / СРЕДНЕЙ: медиана %.2f - это"
                     % st.median(good))
            L.append("механизм, а не следствие: спред раздвинут там, где")
            L.append("цена ходит.")
    L.append("")
    dif = [r for r in rs if "sp_open" in r and "sp_close" in r]
    if dif:
        wider = sum(1 for r in dif if r["sp_open"] > r["sp_close"])
        L.append("ОТКРЫТИЯ ДОРОЖЕ ЗАКРЫТИЙ у %d ног из %d. Ожидание было, что"
                 % (wider, len(dif)))
        L.append("добор колена ловит рывок, а выход по тейку - спокойный")
        L.append("рынок; равенство означает, что тейк догоняет движением.")
    if extra:
        L.append("")
        L += extra
    L.append("")
    L.append("ЧИТАТЬ ТАК: движок не ошибается - он платит спред того тика,")
    L.append("который был. Занижена АРИФМЕТИКА ВОКРУГ него: всякая оценка")
    L.append("вида 'спред символа такой-то, значит издержка такая-то'")
    L.append("умножается на это отношение.")
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--collect", action="store_true")
    ap.add_argument("--ticks", action="store_true")
    ap.add_argument("--tail", action="store_true")
    ap.add_argument("--duka", action="store_true",
                    help="то же самое, но на ЧУЖОЙ ленте её же корзинами")
    ap.add_argument("--symbols", nargs="*", default=None)
    a = ap.parse_args()
    if a.self_test:
        return _selftest()
    if a.collect:
        return collect(a.symbols)
    if a.tail:
        seed_from_t414()
        import glob as _g
        syms = a.symbols or sorted(
            os.path.basename(x)[:-8] for x in _g.glob(
                os.path.join(CYC_DIR, "*.json.gz")))
        text, res = tail_report(syms)
        with open(os.path.join(ROOT, "docs", "reports", "T418_tail.txt"),
                  "w", encoding="utf-8") as f:
            f.write(text)
        print(text)
        return 0
    if a.ticks:
        seed_from_t414()
        import glob as _g
        syms = a.symbols or sorted(
            os.path.basename(x)[:-8] for x in _g.glob(
                os.path.join(CYC_DIR_DUKA if a.duka else CYC_DIR,
                             "*.json.gz")))
        syms = [x[:-5] if x.endswith(".json") else x for x in syms]
        if a.duka:
            res = ticks_report(syms, MIN_DIR_DUKA, CYC_DIR_DUKA,
                               os.path.join(ROOT, "tick_cache_duka"))
        else:
            res = ticks_report(syms)
        with open(os.path.join(ROOT, "docs", "reports",
                               "T418_tick_exact%s.json"
                               % ("_duka" if a.duka else "")), "w",
                  encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=1)
        return 0
    seed_from_t414()
    rs = rows()
    extra = []
    if os.path.isdir(MIN_DIR_DUKA):
        for r in rows(MIN_DIR_DUKA, CYC_DIR_DUKA):
            if "sp_event" in r:
                extra.append("ЧУЖАЯ ЛЕНТА %s: по времени %.4f, по тикам %.4f, "
                             "по событиям %.4f (отношение %.3f)"
                             % (r["symbol"], r["sp_time"], r["sp_tick"],
                                r["sp_event"], r["ratio_time"]))
    text = render(rs, extra)
    with open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(text)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(rs, f, ensure_ascii=False, indent=1)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
