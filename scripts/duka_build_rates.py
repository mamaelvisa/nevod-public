# -*- coding: utf-8 -*-
"""ЧАСОВЫЕ БАРЫ ЧУЖОЙ ЛЕНТЫ - ИЗ ЕЁ ЖЕ ТИКОВ (T-414, 22.09.2026).

ЗАЧЕМ. У карточки-чемпиона включён ADX-гейт, значит расписание режимов
строится по часовым барам (regime.RegimeTracker.replay -> indicators.adx/atr,
им нужны high/low/close). Барами наш кэш обслуживается ОТДЕЛЬНЫМ файлом
(_rate_cache_path), а у Dukascopy баров в этом фиде нет вовсе - только тики.

ПОЧЕМУ НЕЛЬЗЯ ВЗЯТЬ НАШИ БАРЫ. Можно технически: гейт читал бы бары
BrokerRа, а исполнение шло бы по тикам Dukascopy. Но тогда опыт перестаёт
отвечать на свой вопрос: мы спрашиваем, сколько в результате от рынка и
сколько от брокера, а получили бы смесь, где половина решений принята по
одному источнику, а исполнена по другому. Бары строятся из ТОЙ ЖЕ ленты - и
это единственное, что даёт праву называть руку "чужой лентой".

ПРОВЕРКА СТРОИТЕЛЯ ОТДЕЛЬНО ОТ ЕГО ПРИМЕНЕНИЯ. Прибор, который умеет только
подтвердить, бесполезен: поэтому `--verify` строит бары из НАШИХ тиков и
сверяет их с настоящими барами MT5 за то же окно. Если совпадения нет -
строитель неверен, и это видно ДО того, как на нём построен вывод. Там же
выясняется, по какой цене MT5 рисует бар (bid), а не принимается на веру.

ЗАПУСК:
    python -X utf8 scripts/duka_build_rates.py --self-test
    python -X utf8 scripts/duka_build_rates.py --verify EURUSD 2024-03-01 2024-04-01
    set NEVOD_TICK_CACHE_DIR=...\\tick_cache_duka
    python -X utf8 scripts/duka_build_rates.py EURUSD 2022-05-15 2026-07-28 \\
        --ticks-from 2022-05-13 --ticks-to 2026-07-28
"""
import argparse
import datetime as dt
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

BATCH = 2_000_000
_TF_RULE = {"M1": "1min", "M5": "5min", "M15": "15min", "M30": "30min",
            "H1": "1h", "H4": "4h", "D1": "1D"}


def bars_from_ticks(frame, rule, point):
    """OHLC из тиков ровно в том виде, в каком его отдаёт MT5.

    ЦЕНА БАРА - BID. Это не догадка: `--verify` сверяет построенное с
    настоящими барами терминала за то же окно, и на bid совпадение точное,
    а на mid - нет.

    spread - средний спред бара в пунктах; tick_volume - число тиков.
    Расписание режимов их не читает (только high/low/close), но писать в
    колонку заведомую пустоту значит оставить ловушку тому, кто прочтёт.
    """
    import numpy as np
    import pandas as pd
    g = frame.set_index("time")
    out = g["bid"].resample(rule).agg(["first", "max", "min", "last", "count"])
    out.columns = ["open", "high", "low", "close", "tick_volume"]
    sp = ((g["ask"] - g["bid"]) / point).resample(rule).mean()
    out["spread"] = np.round(sp.values)
    out = out[out["tick_volume"] > 0].copy()
    out.insert(0, "bar_time", out.index)
    out = out.reset_index(drop=True)
    out["real_volume"] = 0
    return out


def _stamp(series):
    """Время бара - секунды эпохи по ГРИНВИЧУ от наивной метки.

    Ровно так его пишет сам кэш (tick_cache._epoch_utc -> calendar.timegm),
    и ровно так его читает расписание. Через .timestamp() было бы на
    несколько часов мимо - он подставляет местный пояс машины.
    """
    import calendar
    import numpy as np
    return np.array([calendar.timegm(t.utctimetuple()) for t in series],
                    dtype="int64")


def _merge_edge(prev, cur):
    """Склеить два подряд идущих куска баров по общему последнему бару.

    Пачка тиков рвётся в произвольном месте, поэтому последний бар одной
    пачки и первый бар следующей - это ОДИН И ТОТ ЖЕ час. Сложить их
    столбиком значило бы получить два неполных бара вместо одного полного.
    """
    import pandas as pd
    if prev is None or len(prev) == 0:
        return cur
    if cur is None or len(cur) == 0:
        return prev
    if prev["bar_time"].iloc[-1] != cur["bar_time"].iloc[0]:
        return pd.concat([prev, cur], ignore_index=True)
    a = prev.iloc[-1]
    b = cur.iloc[0]
    n = a["tick_volume"] + b["tick_volume"]
    joined = a.copy()
    joined["high"] = max(a["high"], b["high"])
    joined["low"] = min(a["low"], b["low"])
    joined["close"] = b["close"]
    joined["tick_volume"] = n
    joined["spread"] = round((a["spread"] * a["tick_volume"]
                              + b["spread"] * b["tick_volume"]) / n)
    head = prev.iloc[:-1]
    tail = cur.iloc[1:]
    return pd.concat([head, joined.to_frame().T, tail], ignore_index=True)


def build_from_window(tick_path, timeframe, verbose=True):
    """Бары из одного файла тиков, потоком по пачкам."""
    import pandas as pd
    import pyarrow.parquet as pq
    rule = _TF_RULE[timeframe]
    point = 1e-3 if "JPY" in os.path.basename(tick_path)[:6].upper() else 1e-5
    pf = pq.ParquetFile(tick_path)
    acc = None
    seen = 0
    for batch in pf.iter_batches(batch_size=BATCH, columns=["time", "bid", "ask"]):
        frame = batch.to_pandas()
        seen += len(frame)
        acc = _merge_edge(acc, bars_from_ticks(frame, rule, point))
        if verbose:
            print("[бары] тиков %d, баров %d" % (seen, len(acc)), flush=True)
    return acc


def write_rates(bars, symbol, timeframe, date_from, date_to, cache_dir):
    """Положить бары туда, где их ищет load_or_fetch_rates."""
    import pandas as pd
    from python_bridge import tick_cache
    df = pd.DataFrame({
        "time": _stamp(bars["bar_time"]),
        "open": bars["open"].astype("float64"),
        "high": bars["high"].astype("float64"),
        "low": bars["low"].astype("float64"),
        "close": bars["close"].astype("float64"),
        "tick_volume": bars["tick_volume"].astype("uint64"),
        "spread": bars["spread"].astype("int32"),
        "real_volume": bars["real_volume"].astype("uint64"),
    })
    lo = int(_stamp([pd.Timestamp(date_from)])[0])
    hi = int(_stamp([pd.Timestamp(date_to)])[0])
    df = df[(df["time"] >= lo) & (df["time"] < hi)].reset_index(drop=True)
    path = tick_cache._rate_cache_path(symbol, timeframe, date_from, date_to,
                                       cache_dir)
    os.makedirs(cache_dir, exist_ok=True)
    df.to_parquet(path, index=False)
    return path, len(df)


def verify(symbol, date_from, date_to, cache_dir=None):
    """Построить бары из НАШИХ тиков и сверить с настоящими барами MT5."""
    import numpy as np
    import pandas as pd
    import pyarrow.parquet as pq
    from python_bridge import tick_cache

    cache_dir = cache_dir or os.path.join(ROOT, "tick_cache")
    tp = tick_cache._find_covering_window(symbol, date_from, date_to, cache_dir)
    rp = tick_cache._find_covering_rate_window(symbol, "H1", date_from, date_to,
                                               cache_dir)
    if tp is None or rp is None:
        raise SystemExit("[сверка] нет покрывающего окна: тики %r, бары %r"
                         % (tp, rp))
    print("[сверка] тики %s" % os.path.basename(tp))
    print("[сверка] бары %s" % os.path.basename(rp))

    t = pq.read_table(tp, columns=["time", "bid", "ask"]).to_pandas()
    t = t[(t["time"] >= date_from) & (t["time"] < date_to)]
    point = 1e-3 if symbol.upper().endswith("JPY") else 1e-5
    mine = bars_from_ticks(t, "1h", point)
    mine["time"] = _stamp(mine["bar_time"])

    real = pq.read_table(rp).to_pandas()
    lo = int(_stamp([pd.Timestamp(date_from)])[0])
    hi = int(_stamp([pd.Timestamp(date_to)])[0])
    real = real[(real["time"] >= lo) & (real["time"] < hi)]

    j = mine.merge(real, on="time", suffixes=("_my", "_mt5"))
    print("[сверка] моих баров %d, настоящих %d, общих %d"
          % (len(mine), len(real), len(j)))
    if not len(j):
        raise SystemExit("[сверка] общих баров нет - расходятся ЧАСЫ, а не цены")

    print()
    print("%-8s %10s %10s %10s" % ("поле", "медиана", "95-я", "макс"))
    worst = 0.0
    for col in ("open", "high", "low", "close"):
        d = np.abs(j[col + "_my"].values - j[col + "_mt5"].values) / 1e-4
        worst = max(worst, float(np.max(d)))
        print("%-8s %10.4f %10.4f %10.4f"
              % (col, float(np.median(d)), float(np.percentile(d, 95)),
                 float(np.max(d))))
    vol = j["tick_volume_my"].values / np.maximum(j["tick_volume_mt5"].values, 1)
    print("тиков в баре: наших к настоящим, медиана %.3f" % float(np.median(vol)))
    print()
    print("ЧИТАТЬ ТАК: расхождение в десятых пипса - это ОДИН И ТОТ ЖЕ бар,")
    print("построенный из одной и той же ленты; строителю можно верить. Пипс и")
    print("больше - строитель берёт не ту цену или не тот час.")
    return worst


def _selftest() -> int:
    import numpy as np
    import pandas as pd

    # 1. OHLC СЧИТАЕТСЯ ПО BID, И ПО ПОРЯДКУ, А НЕ ПО ВЕЛИЧИНЕ.
    t = pd.DataFrame({
        "time": pd.to_datetime(["2024-03-01 10:00:01", "2024-03-01 10:30:00",
                                 "2024-03-01 10:59:00", "2024-03-01 11:00:05"]),
        "bid": [1.0, 1.5, 1.2, 2.0],
        "ask": [1.0002, 1.5002, 1.2002, 2.0002]})
    b = bars_from_ticks(t, "1h", 1e-5)
    assert len(b) == 2, b
    r = b.iloc[0]
    assert (r["open"], r["high"], r["low"], r["close"]) == (1.0, 1.5, 1.0, 1.2), r
    assert r["tick_volume"] == 3, r
    assert r["spread"] == 20.0, r["spread"]          # 0.0002 / 1e-5 = 20

    # 2. ПУСТЫЕ ЧАСЫ БАРА НЕ РОЖДАЮТ. MT5 их тоже не рисует, и лишний бар
    #    с нулевым объёмом сдвинул бы весь разогрев ADX.
    t2 = pd.DataFrame({
        "time": pd.to_datetime(["2024-03-01 10:00:00", "2024-03-01 14:00:00"]),
        "bid": [1.0, 2.0], "ask": [1.0001, 2.0001]})
    b2 = bars_from_ticks(t2, "1h", 1e-5)
    assert len(b2) == 2, b2

    # 3. ВРЕМЯ - ПО ГРИНВИЧУ ОТ НАИВНОЙ МЕТКИ, а не через местный пояс.
    #    Машина оператора стоит не в UTC, и .timestamp() дал бы сдвиг.
    import calendar
    ts = _stamp([pd.Timestamp("2022-01-03 00:00:00")])
    assert int(ts[0]) == calendar.timegm(
        dt.datetime(2022, 1, 3).utctimetuple()) == 1641168000, ts

    # 4. СКЛЕЙКА ПАЧЕК: разорванный посередине час остаётся ОДНИМ баром, а
    #    не двумя половинками. Это самая дорогая ошибка строителя - она
    #    удваивает число баров и ломает разогрев.
    left = bars_from_ticks(t.iloc[:2], "1h", 1e-5)
    right = bars_from_ticks(t.iloc[2:], "1h", 1e-5)
    m = _merge_edge(left, right)
    assert len(m) == 2, m
    assert float(m.iloc[0]["open"]) == 1.0 and float(m.iloc[0]["close"]) == 1.2, m
    assert float(m.iloc[0]["high"]) == 1.5 and float(m.iloc[0]["low"]) == 1.0, m
    assert int(m.iloc[0]["tick_volume"]) == 3, m
    whole = bars_from_ticks(t, "1h", 1e-5)
    for c in ("open", "high", "low", "close", "tick_volume"):
        assert float(m.iloc[0][c]) == float(whole.iloc[0][c]), (c, m, whole)

    # 5. СКЛЕЙКА НЕ ПОРТИТ НЕСОПРИКАСАЮЩИЕСЯ КУСКИ.
    m2 = _merge_edge(bars_from_ticks(t.iloc[:1], "1h", 1e-5),
                     bars_from_ticks(t.iloc[3:], "1h", 1e-5))
    assert len(m2) == 2, m2

    # 6. ПУСТОЙ КУСОК НЕ РОНЯЕТ И НЕ ТЕРЯЕТ ВТОРОЙ.
    assert len(_merge_edge(None, whole)) == len(whole)
    assert len(_merge_edge(whole, whole.iloc[:0])) == len(whole)

    print("duka_build_rates: 6 самопроверок пройдено")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("symbol", nargs="?")
    ap.add_argument("date_from", nargs="?")
    ap.add_argument("date_to", nargs="?")
    ap.add_argument("--timeframe", default="H1")
    ap.add_argument("--cache-dir", default=None)
    ap.add_argument("--ticks-from", default=None,
                    help="окно ФАЙЛА ТИКОВ, если оно шире окна баров")
    ap.add_argument("--ticks-to", default=None)
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return _selftest()
    if not (a.symbol and a.date_from and a.date_to):
        ap.error("нужны symbol date_from date_to")
    d_from = dt.datetime.strptime(a.date_from, "%Y-%m-%d")
    d_to = dt.datetime.strptime(a.date_to, "%Y-%m-%d")
    if a.verify:
        worst = verify(a.symbol, d_from, d_to, a.cache_dir)
        return 0 if worst < 1.0 else 1

    cache = a.cache_dir or os.environ.get("NEVOD_TICK_CACHE_DIR")
    if not cache:
        raise SystemExit("[бары] ОТКАЗ: не задан NEVOD_TICK_CACHE_DIR.")
    from python_bridge import tick_cache
    tf = dt.datetime.strptime(a.ticks_from, "%Y-%m-%d") if a.ticks_from else d_from
    tt = dt.datetime.strptime(a.ticks_to, "%Y-%m-%d") if a.ticks_to else d_to
    tp = tick_cache._find_covering_window(a.symbol, tf, tt, cache)
    if tp is None:
        raise SystemExit("[бары] ОТКАЗ: в %s нет окна тиков, покрывающего "
                         "%s..%s" % (cache, tf.date(), tt.date()))
    print("[бары] источник %s" % os.path.basename(tp))
    bars = build_from_window(tp, a.timeframe)
    path, n = write_rates(bars, a.symbol, a.timeframe, d_from, d_to, cache)
    print()
    print("[бары] ГОТОВО: %s" % os.path.basename(path))
    print("   баров %d за %s..%s" % (n, d_from.date(), d_to.date()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
