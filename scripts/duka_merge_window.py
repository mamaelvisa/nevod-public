# -*- coding: utf-8 -*-
"""СКЛЕЙКА ПОМЕСЯЧНОЙ ЧУЖОЙ ЛЕНТЫ В ОДНО ОКНО (T-414, 22.09.2026).

ЗАЧЕМ ЭТО ОТДЕЛЬНЫЙ ШАГ, А НЕ ПОБОЧНЫЙ ЭФФЕКТ ЗАГРУЗКИ. Качали по месяцу -
так требовал порядок оператора: скачали, проверили, положили, дальше. Но
движок ищет в кэше ОДИН файл, ПОКРЫВАЮЩИЙ запрошенное окно
(tick_cache._find_covering_window), и пятьдесят месячных кусков для него не
существуют вовсе: он не найдёт ничего и пойдёт качать окно заново - уже из
MT5, то есть с ленты нашего брокера, и подменит опыт молча. Поэтому склейка
обязательна, и она же единственное место, где чужая лента становится
пригодной для прогона.

ШВЫ ЛЕЧАТСЯ САМИ, И ЭТО НЕ СЛУЧАЙНОСТЬ. Фид отдаёт часы в UTC, а лента
кладётся в серверное время брокера (сдвиг +2 зимой, +3 летом применяется при
разборе). Значит последние 2-3 часа UTC каждого месяца попадают в СЛЕДУЮЩИЙ
месяц по времени брокера и лежат в файле ПРЕДЫДУЩЕГО. Каждый месячный файл
из-за этого имеет дыру в голове ровно на сдвиг (в логе загрузки они видны как
"HEAD of the requested window, 3.0 trading hours missing") и хвост за своей
границей. При склейке хвост одного закрывает голову другого; проверено
арифметикой ниже: 2022-07-01 02:59:59 в файле июня, 2022-07-01 03:00:00 в
файле июля - ни нахлёста, ни разрыва.

ЧТО СКРИПТ ОТКАЗЫВАЕТСЯ ДЕЛАТЬ. Если месяцы не покрывают окно целиком, или
два файла налегают друг на друга, или время где-то идёт назад - склейки не
будет. Тихо срастить такое значит получить ленту, которая выглядит как
четырёхлетняя, а на деле дырявая: именно этот класс ошибки проект оплатил
"молчаливым нулём" в T-411.

ЗАПУСК:
    python -X utf8 scripts/duka_merge_window.py --self-test
    set NEVOD_TICK_CACHE_DIR=...\\tick_cache_duka
    python -X utf8 scripts/duka_merge_window.py EURUSD 2022-06-01 2026-07-15
"""
import argparse
import datetime as dt
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

#: Сколько тиков за раз держим в памяти при переливании. Лента EURUSD за
#: четыре года это 106.8 млн тиков; целиком в pandas она весит около 2.5 ГБ,
#: и на машине оператора это половина всего, что есть. Потоковая запись по
#: пачкам стоит столько же по времени и ничего не занимает.
BATCH = 2_000_000

_NAME_RE = re.compile(
    r"^(.+)_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})_[0-9a-f]{16}\.parquet$")


def month_entries(symbol, date_from, date_to, cache_dir):
    """[(начало, конец, путь)] месячных кусков внутри окна, по порядку.

    Берём только куски СТРОГО внутри [date_from, date_to) - склеенное окно,
    если оно уже лежит рядом, само себя в исходники не возьмёт.

    И ТОЛЬКО РОВНО ОДИН КАЛЕНДАРНЫЙ МЕСЯЦ (29.09, T-485): кэш истории держит внутри
    любого диапазона ещё и прежние склейки, и нарезки прогонов (T-470 оставил их
    около шестисот: 2014-11-20..2015-06-05, 2014-01-01..2015-01-22), и склейка шва
    GBPCHF 2013-06..2016-01 отказала на их нахлёстах с месячными. Исходник склейки -
    закачка, то есть месячные файлы; всё прочее - производное от них.
    """
    out = []
    if not os.path.isdir(cache_dir):
        return out
    for name in sorted(os.listdir(cache_dir)):
        m = _NAME_RE.match(name)
        if not m or m.group(1) != symbol:
            continue
        a = dt.datetime.strptime(m.group(2), "%Y-%m-%d")
        b = dt.datetime.strptime(m.group(3), "%Y-%m-%d")
        if a < date_from or b > date_to:
            continue
        whole_month = a.day == 1 and b.day == 1 and (b.year * 12 + b.month) - (a.year * 12 + a.month) == 1
        # the LAST piece of a mid-month window is a download too: the fetcher writes [1st .. d_to) for it (cloud review 29.09:
        # the calendar-month filter dropped it and the docstring's own example, ..2026-07-15, refused)
        last_partial = a.day == 1 and b == date_to and (a.year, a.month) == (b.year, b.month) and b > a
        if not (whole_month or last_partial):
            continue                      # склейка или нарезка прогона, не закачка
        if (a, b) == (date_from, date_to):
            continue                      # это и есть результат склейки
        out.append((a, b, os.path.join(cache_dir, name)))
    out.sort(key=lambda e: (e[0], e[1]))
    return out


def tiling_problems(entries, date_from, date_to):
    """Чем куски НЕ покрывают окно. Пустой список - покрывают ровно."""
    bad = []
    if not entries:
        return ["кусков не найдено вовсе"]
    if entries[0][0] != date_from:
        bad.append("окно начинается %s, первый кусок с %s"
                   % (date_from.date(), entries[0][0].date()))
    if entries[-1][1] != date_to:
        bad.append("окно кончается %s, последний кусок по %s"
                   % (date_to.date(), entries[-1][1].date()))
    for prev, cur in zip(entries, entries[1:]):
        if cur[0] < prev[1]:
            bad.append("нахлёст: %s..%s и %s..%s"
                       % (prev[0].date(), prev[1].date(),
                          cur[0].date(), cur[1].date()))
        elif cur[0] > prev[1]:
            bad.append("разрыв: после %s сразу %s"
                       % (prev[1].date(), cur[0].date()))
    return bad


def first_tick(path):
    """Время первого тика файла - без чтения файла целиком."""
    import pyarrow.parquet as pq
    for batch in pq.ParquetFile(path).iter_batches(batch_size=1, columns=["time"]):
        return batch.column("time")[0].as_py()
    return None


def merge(symbol, date_from, date_to, cache_dir, verbose=True):
    """Слить месячные куски в одно окно кэша. Возвращает сводку."""
    import pyarrow as pa
    import pyarrow.parquet as pq
    from python_bridge import tick_cache

    entries = month_entries(symbol, date_from, date_to, cache_dir)
    bad = tiling_problems(entries, date_from, date_to)
    if bad:
        raise SystemExit("[склейка] ОТКАЗ, куски не покрывают окно:\n  "
                         + "\n  ".join(bad))

    out_path = tick_cache._cache_path(symbol, date_from, date_to, cache_dir)
    tmp_path = out_path + ".building"
    lo = pa.scalar(date_from, type=pa.timestamp("ns"))

    # ХВОСТ КУСКА РЕЖЕТСЯ ПО ПЕРВОМУ ТИКУ СЛЕДУЮЩЕГО, А НЕ ПО СВОЕЙ ГРАНИЦЕ.
    # Из-за сдвига часов кусок всегда переливается за свой конец на 2-3 часа.
    # Пока у следующего куска головы нет, этот перелив её и закрывает - на
    # этом держалась вся склейка пятидесяти месяцев. Но после ПОЧИНКИ у
    # следующего куска голова своя, и тот же перелив становится нахлёстом:
    # один и тот же тик лёг бы дважды, а время пошло бы назад (поймано
    # отказом 22.09 на стыке 2022-06-01). Оба случая закрывает одно правило:
    # резать там, где начинается следующий.
    cuts = []
    for i, (_a, b_, _p) in enumerate(entries):
        nxt = first_tick(entries[i + 1][2]) if i + 1 < len(entries) else None
        edge = date_to if nxt is None else min(date_to, nxt)
        cuts.append(pa.scalar(edge, type=pa.timestamp("ns")))

    writer, total, dropped = None, 0, 0
    last = None
    try:
        for (a, b, path), cut in zip(entries, cuts):
            pf = pq.ParquetFile(path)
            for batch in pf.iter_batches(batch_size=BATCH,
                                         columns=["time", "bid", "ask"]):
                t = batch.column("time")
                import pyarrow.compute as pc
                keep = pc.and_(pc.greater_equal(t, lo), pc.less(t, cut))
                dropped += len(t) - pc.sum(pc.cast(keep, pa.int64())).as_py()
                batch = batch.filter(keep)
                if batch.num_rows == 0:
                    continue
                first = batch.column("time")[0].as_py()
                if last is not None and first < last:
                    raise SystemExit(
                        "[склейка] ОТКАЗ: время идёт назад на стыке %s -> %s"
                        % (last, first))
                last = batch.column("time")[batch.num_rows - 1].as_py()
                if writer is None:
                    writer = pq.ParquetWriter(tmp_path, batch.schema)
                writer.write_batch(batch)
                total += batch.num_rows
            if verbose:
                print("[склейка] %s %s..%s: всего %d тиков"
                      % (symbol, a.date(), b.date(), total), flush=True)
    finally:
        if writer is not None:
            writer.close()
    if total == 0:
        raise SystemExit("[склейка] ОТКАЗ: в окне не осталось ни одного тика")
    os.replace(tmp_path, out_path)

    # СТАРЫЕ БОКОВЫЕ ФАЙЛЫ ОБЯЗАНЫ УМЕРЕТЬ ВМЕСТЕ СО СТАРЫМ ОКНОМ: memmap-
    # сайдкар от прошлой склейки продолжал бы молча отдавать прежние тики.
    for suffix, _ in tick_cache._SIDECARS:
        try:
            os.remove(out_path + suffix)
        except OSError:
            pass

    import pandas as pd
    times = pq.read_table(out_path, columns=["time"])["time"].to_pandas().values
    gaps = tick_cache.detect_gaps(times, date_from=date_from, date_to=date_to)
    quality = tick_cache._quality_from_gaps(symbol, gaps, date_from, date_to)
    # Лента уже лежит в СЕРВЕРНОМ времени брокера: сдвиг применён при
    # разборе часа (fetch_dukascopy_ticks.decode_hour), а не оставлен на
    # импорт. Ноль тут значит "от часов брокера не отличается", и это
    # единственное осмысленное значение для окна, накрывающего оба
    # перевода часов - +2 и +3 одновременно правдой быть не могут.
    quality["source_utc_offset_hours"] = 0.0
    quality["source"] = "dukascopy, склеено из %d месячных кусков" % len(entries)
    tick_cache._write_quality(out_path, quality)

    span = None
    if len(times):
        span = (str(pd.Timestamp(times[0])), str(pd.Timestamp(times[-1])))
    return {"path": out_path, "ticks": total, "months": len(entries),
            "dropped_outside": int(dropped), "gaps": len(gaps),
            "bad_data_percent": quality["bad_data_percent"], "span": span}


def _selftest() -> int:
    d = dt.datetime
    # 1. ОТБОР КУСКОВ: чужой символ, окно целиком и куски за границей - мимо.
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        names = [
            "EURUSD_2022-06-01_2022-07-01_" + "a" * 16 + ".parquet",
            "EURUSD_2022-07-01_2022-08-01_" + "b" * 16 + ".parquet",
            "EURUSD_2022-06-01_2022-08-01_" + "c" * 16 + ".parquet",  # само окно
            "GBPCHF_2022-06-01_2022-07-01_" + "d" * 16 + ".parquet",  # чужой
            "EURUSD_2022-05-01_2022-06-01_" + "e" * 16 + ".parquet",  # до окна
            "EURUSD_2022-06-10_2022-07-22_" + "f" * 16 + ".parquet",  # нарезка прогона внутри
            "EURUSD_2022-06-01_2022-07-22_" + "0" * 16 + ".parquet",  # прежняя склейка внутри
        ]
        for n in names:
            with open(os.path.join(tmp, n), "w") as f:
                f.write("x")
        got = month_entries("EURUSD", d(2022, 6, 1), d(2022, 8, 1), tmp)
        assert len(got) == 2, got
        assert [g[0].month for g in got] == [6, 7], got
        # the partial LAST month of a mid-month window is a piece (29.09), a mid-month piece inside the window is still not
        open(os.path.join(tmp, "EURUSD_2022-08-01_2022-08-15_" + "1" * 16 + ".parquet"), "w").write("x")
        got2 = month_entries("EURUSD", d(2022, 6, 1), d(2022, 8, 15), tmp)
        assert [g[0].month for g in got2] == [6, 7, 8] and got2[-1][1] == d(2022, 8, 15), got2
        assert len(month_entries("EURUSD", d(2022, 6, 1), d(2022, 8, 20), tmp)) == 2       # the piece ends before the window

    # 2. ПОКРЫТИЕ: ровная плитка проблем не имеет.
    tiles = [(d(2022, 6, 1), d(2022, 7, 1), "a"),
             (d(2022, 7, 1), d(2022, 8, 1), "b")]
    assert tiling_problems(tiles, d(2022, 6, 1), d(2022, 8, 1)) == []

    # 3. ДЫРА В СЕРЕДИНЕ ВИДНА. Это тот самый случай, ради которого скрипт
    #    отказывается работать: без проверки лента выглядела бы четырёхлетней.
    holed = [(d(2022, 6, 1), d(2022, 7, 1), "a"),
             (d(2022, 8, 1), d(2022, 9, 1), "b")]
    p = tiling_problems(holed, d(2022, 6, 1), d(2022, 9, 1))
    assert any("разрыв" in x for x in p), p

    # 4. НАХЛЁСТ ВИДЕН ОТДЕЛЬНО ОТ ДЫРЫ.
    over = [(d(2022, 6, 1), d(2022, 8, 1), "a"),
            (d(2022, 7, 1), d(2022, 9, 1), "b")]
    p = tiling_problems(over, d(2022, 6, 1), d(2022, 9, 1))
    assert any("нахлёст" in x for x in p), p

    # 5. КРАЯ ОКНА ПРОВЕРЯЮТСЯ ОБА, И ПО ОТДЕЛЬНОСТИ.
    p = tiling_problems(tiles, d(2022, 5, 1), d(2022, 8, 1))
    assert any("начинается" in x for x in p) and not any("кончается" in x
                                                         for x in p), p
    p = tiling_problems(tiles, d(2022, 6, 1), d(2022, 9, 1))
    assert any("кончается" in x for x in p), p

    # 6. ПУСТОЙ НАБОР - ЭТО ПРОБЛЕМА, А НЕ "ВСЁ ХОРОШО". Пустой список
    #    проблем означал бы разрешение склеить ничто.
    assert tiling_problems([], d(2022, 6, 1), d(2022, 7, 1)) != []

    # 7. НАХЛЁСТ ПЕРЕЛИВА СРЕЗАЕТСЯ, А ПЕРЕЛИВ БЕЗ НАХЛЁСТА СОХРАНЯЕТСЯ.
    #    Это ровно два случая одного шва, и второй - тот, на котором
    #    держалась склейка пятидесяти месяцев.
    import pandas as pd
    import pyarrow.parquet as pq
    with tempfile.TemporaryDirectory() as tmp:
        def put(a_, b_, times):
            from python_bridge import tick_cache
            pth = tick_cache._cache_path("EURUSD", a_, b_, tmp)
            pd.DataFrame({"time": pd.to_datetime(times),
                          "bid": [1.0] * len(times),
                          "ask": [1.1] * len(times)}).to_parquet(pth, index=False)

        # A переливается в 01:00 и 02:00 июня; у B своя голова с 01:00.
        put(d(2022, 5, 1), d(2022, 6, 1),
            ["2022-05-31 23:00", "2022-06-01 01:00", "2022-06-01 02:00"])
        put(d(2022, 6, 1), d(2022, 7, 1),
            ["2022-06-01 01:00", "2022-06-01 02:00", "2022-06-10 12:00"])
        r = merge("EURUSD", d(2022, 5, 1), d(2022, 7, 1), tmp, verbose=False)
        got = list(pq.read_table(r["path"], columns=["time"])["time"].to_pylist())
        assert got == sorted(got), got
        assert len(got) == 4, got             # 3+3 минус 2 срезанных
        assert r["ticks"] == 4, r

    with tempfile.TemporaryDirectory() as tmp:
        def put2(a_, b_, times):
            from python_bridge import tick_cache
            pth = tick_cache._cache_path("EURUSD", a_, b_, tmp)
            pd.DataFrame({"time": pd.to_datetime(times),
                          "bid": [1.0] * len(times),
                          "ask": [1.1] * len(times)}).to_parquet(pth, index=False)

        # тот же перелив, но у B головы НЕТ - перелив обязан выжить
        put2(d(2022, 5, 1), d(2022, 6, 1),
             ["2022-05-31 23:00", "2022-06-01 01:00", "2022-06-01 02:00"])
        put2(d(2022, 6, 1), d(2022, 7, 1), ["2022-06-10 12:00"])
        r = merge("EURUSD", d(2022, 5, 1), d(2022, 7, 1), tmp, verbose=False)
        got = list(pq.read_table(r["path"], columns=["time"])["time"].to_pylist())
        assert len(got) == 4, got
        assert got == sorted(got), got

    print("duka_merge_window: 7 самопроверок пройдено")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("symbol", nargs="?")
    ap.add_argument("date_from", nargs="?")
    ap.add_argument("date_to", nargs="?")
    ap.add_argument("--cache-dir", default=None)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return _selftest()
    if not (a.symbol and a.date_from and a.date_to):
        ap.error("нужны symbol date_from date_to")
    cache = a.cache_dir or os.environ.get("NEVOD_TICK_CACHE_DIR")
    if not cache:
        raise SystemExit(
            "[склейка] ОТКАЗ: не задан NEVOD_TICK_CACHE_DIR. Чужая лента "
            "носит то же имя символа, что наша, и легла бы поверх ленты "
            "BrokerRа, на которой измерен весь корпус.")
    res = merge(a.symbol, dt.datetime.strptime(a.date_from, "%Y-%m-%d"),
                dt.datetime.strptime(a.date_to, "%Y-%m-%d"), cache)
    print()
    print("[склейка] ГОТОВО: %s" % os.path.basename(res["path"]))
    print("   тиков %d из %d месяцев, отброшено за окном %d"
          % (res["ticks"], res["months"], res["dropped_outside"]))
    print("   лента с %s по %s" % res["span"])
    print("   дыр %d, плохих данных %.3f%s"
          % (res["gaps"], res["bad_data_percent"], "%"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
